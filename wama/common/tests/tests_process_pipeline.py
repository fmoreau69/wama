"""A card that carries SEVERAL processes — `WAMA_APP_GENERATION_ROUTE §10.6`, step P3 stage B.

What is held here, and why each point:

  * an app writes its processes down the way the cam_analyzer writes its passes (a registry in
    code that becomes a `pipeline` manifest with `function` nodes) — the form is the one the
    studio already opens, so nothing new has to learn to read it ;
  * a launch replays ONLY what is no longer valid, plus everything downstream of it — that is
    the whole point of several processes: a setting of the last one must not replay the first ;
  * « no longer valid » has the three causes of point 4.3: a watched setting changed, the output
    of an upstream process was replaced, an upstream process is itself stale ;
  * a card whose processes are all valid, relaunched, replays everything — the user asks for
    another result — even though the launcher already removed the previous output ;
  * the task skeleton runs the retained processes one after the other in ONE task and keeps one
    execution line per process ; a failure closes the line of the process that failed and leaves
    the ones before it valid.
"""
import json
import os
import shutil
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.models import (JOB_FAILURE, JOB_PENDING, JOB_RUNNING, JOB_STALE, JOB_SUCCESS,
                                ProcessRun)
from wama.common.services import process_runs
from wama.common.services.process_pipeline import (APP_PIPELINES, UPSTREAM_KEY, AppPipeline,
                                                   ProcessSpec, register_app_pipeline)
from wama.common.tests.tests_queue_delete_contract import _instance
from wama.common.tests.tests_task_skeleton_contract import _adopters, _task


class _Element:
    """Stand-in element: the lines address it by (app, type, pk) and read its settings."""

    class _meta:
        app_label = 'demo_pipeline'
        object_name = 'Element'
        label_lower = 'demo_pipeline.element'
        concrete_fields = ()

    _next = 0

    def __init__(self, **settings):
        type(self)._next += 1
        self.pk = type(self)._next
        self.prompt, self.duration, self.given_score = 'a calm piano', 30, ''
        self.__dict__.update(settings)


def _two_steps(**plan_options):
    return AppPipeline('demo_pipeline', (
        ProcessSpec('plan', watched=('prompt',), **plan_options),
        ProcessSpec('render', depends_on=('plan',), watched=('prompt', 'duration'), share=3),
    ), label='Demo')


def _keys(steps):
    return [spec.key for spec in steps]


class WhatAProcessRequiresFromItsModelTest(TestCase):
    """`ProcessSpec.needs` (2026-11-05, Fabien : « quelle capacité du modèle rend ce réglage
    utile ? ») — what a process requires from the model of the card, as DATA : a `show_if`
    condition judged on the catalogue line (`model_capabilities.catalog_capabilities`), the same
    data the page reads to hide its settings. The element is still judged by `applies`."""

    def setUp(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='demo:singer', name='Singer', source='demo',
                               capabilities={'task': 'text-to-music', 'supports_vocals': True})
        AIModel.objects.create(model_key='demo:noise', name='Noise', source='demo',
                               capabilities={'task': 'text-to-audio'})

    def _pipeline(self, **lyrics):
        return AppPipeline('demo_pipeline', (
            ProcessSpec('render'),
            ProcessSpec('lyrics', depends_on=('render',), needs='supports_vocals', **lyrics),
        ), label='Demo')

    def test_a_model_without_the_capability_does_not_serve_the_process(self):
        pipeline = self._pipeline()
        self.assertEqual(['render', 'lyrics'], _keys(pipeline.applicable(_Element(), 'demo:singer')))
        self.assertEqual(['render'], _keys(pipeline.applicable(_Element(), 'demo:noise')),
                         'an ABSENT capability is not satisfied : the catalogue is exhaustive')
        self.assertEqual(['render'], _keys(pipeline.applicable(_Element(), 'demo:unknown')))

    def test_under_auto_nothing_is_guessed(self):
        pipeline = self._pipeline()
        self.assertTrue(pipeline.model_serves(pipeline.spec('lyrics'), 'auto:text-to-music'))
        self.assertTrue(pipeline.model_serves(pipeline.spec('lyrics'), None))

    def test_the_element_is_still_judged_by_applies(self):
        """Counter-proof : the capability does not replace what is judged on the element."""
        pipeline = self._pipeline(applies=lambda item, model_key: not getattr(item, 'lyrics', ''))
        self.assertEqual(['render'], _keys(pipeline.applicable(_Element(lyrics='la la'), 'demo:singer')))
        self.assertEqual(['render', 'lyrics'], _keys(pipeline.applicable(_Element(lyrics=''), 'demo:singer')))

    def test_the_page_receives_what_each_process_requires_and_the_field_that_chooses_the_model(self):
        import json as _json
        from django.test import RequestFactory
        from wama.accounts.context_processors import user_role
        from wama.common.services import process_pipeline as pp
        request = RequestFactory().get('/composer/')
        request.user = get_user_model().objects.create_user('needs_page', password='x')
        processes = {p['key']: p for p in _json.loads(user_role(request)['current_app_processes_json'])}
        self.assertEqual({'needs': 'supports_vocals', 'model_field': 'model'},
                         {k: processes['rendered_lyrics'][k] for k in ('needs', 'model_field')})
        self.assertNotIn('needs', processes['render'], 'a process without requirement says nothing')
        self.assertEqual(pp.app_pipeline('composer').spec('rendered_parts').needs,
                         processes['rendered_parts']['needs'])


class WritingAPipelineDownTest(SimpleTestCase):

    def test_an_upstream_that_is_not_in_the_pipeline_is_refused(self):
        with self.assertRaisesMessage(ValueError, 'master'):
            AppPipeline('demo', (ProcessSpec('render', depends_on=('master',)),), label='x')

    def test_a_key_written_twice_is_refused(self):
        with self.assertRaises(ValueError):
            AppPipeline('demo', (ProcessSpec('render'), ProcessSpec('render')), label='x')

    def test_a_cycle_is_refused_when_the_pipeline_is_written_not_when_it_runs(self):
        with self.assertRaisesMessage(ValueError, 'cycle'):
            AppPipeline('demo', (ProcessSpec('a', depends_on=('b',)),
                                 ProcessSpec('b', depends_on=('a',))), label='x')

    def test_an_unknown_degree_is_refused(self):
        with self.assertRaises(ValueError):
            AppPipeline('demo', (ProcessSpec('render', degree='sometimes'),), label='x')

    def test_a_process_reserved_to_a_domain_takes_place_for_it_alone(self):
        """`ProcessSpec.domains` (2026-11-14) is DATA: judged by the common pipeline on the domain
        of the element, checked against the domains the app declares, written to the manifest."""
        declared = [{'id': 'photo'}, {'id': 'paper'}]
        with mock.patch('wama.common.utils.app_modes.get_domains', return_value=declared):
            pipeline = AppPipeline('demo', (ProcessSpec('scan', domains=('paper',)),
                                            ProcessSpec('store')), label='x')
            with self.assertRaisesMessage(ValueError, 'nowhere'):
                AppPipeline('demo', (ProcessSpec('scan', domains=('nowhere',)),), label='x')
        for domain, expected in (('paper', True), ('photo', False)):
            with self.subTest(domain=domain), mock.patch(
                    'wama.common.utils.app_modes.element_domain_or_first', return_value=domain):
                self.assertEqual(expected, AppPipeline.applies(pipeline.spec('scan'), object()))
                self.assertTrue(AppPipeline.applies(pipeline.spec('store'), object()),
                                'counter-check: a process without a reserve always takes place')
        nodes = pipeline.graph()['nodes']
        self.assertEqual(['paper'], nodes[0]['process']['domains'])
        self.assertNotIn('domains', nodes[1]['process'])

    def test_the_order_is_the_order_of_the_graph_whatever_the_writing_order(self):
        pipeline = AppPipeline('demo', (ProcessSpec('render', depends_on=('plan',)),
                                        ProcessSpec('plan')), label='x')
        self.assertEqual(['plan', 'render'], _keys(pipeline.ordered()))
        self.assertEqual(['render'], _keys(pipeline.ordered({'render'})))

    def test_the_graph_is_the_canvas_form_and_makes_a_valid_manifest_body(self):
        """Same form as the cam_analyzer registry: a process = a `function` node, a dependency =
        a link. That is what lets the studio open the pipeline of an app."""
        from wama.common.manifests.builtin.pipeline import (body_to_graph, graph_to_body,
                                                            validate_pipeline_body)
        pipeline = _two_steps()
        graph = pipeline.graph()
        self.assertEqual(['function:demo_pipeline.plan', 'function:demo_pipeline.render'],
                         [node['app'] for node in graph['nodes']])
        self.assertEqual([{'from': 'plan', 'to': 'render', 'to_port': None}], graph['links'])
        # The DECLARATION travels under `process`; `params` (the user's values) stays empty (D1).
        self.assertEqual(['prompt', 'duration'], graph['nodes'][1]['process']['watched'])
        self.assertEqual({}, graph['nodes'][1]['params'])
        body = graph_to_body(graph)
        self.assertEqual(graph['nodes'][1]['process'], body['nodes'][1]['process'])
        self.assertEqual([], validate_pipeline_body(body))
        self.assertEqual(['demo_pipeline.plan', 'demo_pipeline.render'],
                         [node['function'] for node in body['nodes']])
        self.assertEqual(['plan', 'render'], [n['id'] for n in body_to_graph(body)['nodes']])

    def test_a_function_key_can_be_named_when_it_is_not_the_default_one(self):
        pipeline = AppPipeline('demo', (ProcessSpec('render', function='demo.rendering'),),
                               label='x')
        self.assertEqual('demo.rendering', pipeline.function_key(pipeline.spec('render')))

    def test_registering_makes_the_pipeline_a_manifest_source_under_the_app_key(self):
        from wama.common.manifests.builtin.pipeline import PIPELINE_SOURCES
        self.addCleanup(APP_PIPELINES.pop, 'demo_registered', None)
        self.addCleanup(PIPELINE_SOURCES.pop, 'demo_registered', None)
        pipeline = register_app_pipeline('demo_registered', (ProcessSpec('render'),), label='Demo')
        self.assertIs(APP_PIPELINES['demo_registered'], pipeline)
        with mock.patch('wama.common.app_registry.app_world', return_value='media'):
            manifest = PIPELINE_SOURCES['demo_registered']()
        self.assertEqual(('pipeline', 'demo_registered', 'media'),
                         (manifest['manifest_kind'], manifest['key'], manifest['world']))
        self.assertIn('1 process', manifest['name'])


class ACardExtendedPipelineTest(SimpleTestCase):
    """`AppPipeline.extended` (ROUTE §10.6 3.2bis, 2026-10-29) : the pipeline of a card ADJUSTED by
    the user — the declared one, plus the processes the Studio graph adds. Nothing declared is
    rebuilt from the graph (its conditions are code), nothing is removed (rule 1), and a process
    is added downstream or as a branch, never before or between declared ones (rule 2)."""

    ADDED = 'demo_card_pipeline.measure'
    STEP = 'demo_card_other.step'

    def setUp(self):
        from wama.common.catalog.function_catalog import (FUNCTION_CATALOG, Binding, FunctionSpec,
                                                          PortSpec)
        FUNCTION_CATALOG[self.ADDED] = FunctionSpec(
            key=self.ADDED, name='measure', description='', category='indicator',
            inputs=[PortSpec('audio', 'audio')], outputs=[PortSpec('value', 'scalar')])
        FUNCTION_CATALOG[self.STEP] = FunctionSpec(
            key=self.STEP, name='step', description='', category='transform',
            binding=Binding.APP, app='demo_card_other')
        APP_PIPELINES['demo_card_other'] = AppPipeline(
            'demo_card_other', (ProcessSpec('step'),), label='Other')
        self.addCleanup(FUNCTION_CATALOG.pop, self.ADDED, None)
        self.addCleanup(FUNCTION_CATALOG.pop, self.STEP, None)
        self.addCleanup(APP_PIPELINES.pop, 'demo_card_other', None)
        self.pipeline = _two_steps(degree='optional', toggle='with_plan',
                                   applies=lambda item, model: model != 'no-plan')

    def _graph(self, *nodes, links=()):
        """The declared graph, plus `nodes` (id, function, process declaration) and `links`."""
        graph = self.pipeline.graph()
        graph['nodes'] += [{'id': key, 'app': f'function:{function}', 'params': {},
                            'process': dict(declared)} for key, function, declared in nodes]
        graph['links'] += [{'from': up, 'to': down, 'to_port': None} for up, down in links]
        return graph

    def test_a_graph_that_adds_nothing_gives_the_declared_pipeline_itself(self):
        self.assertIs(self.pipeline, self.pipeline.extended(self.pipeline.graph()))

    def test_a_process_added_downstream_leaves_the_declared_ones_as_they_are(self):
        card_pipeline = self.pipeline.extended(self._graph(('measure', self.ADDED, {}),
                                                    links=[('render', 'measure')]))
        self.assertIsNot(self.pipeline, card_pipeline)
        self.assertIs(self.pipeline, card_pipeline.base)
        self.assertEqual(frozenset({'measure'}), card_pipeline.added)
        self.assertEqual(['plan', 'render', 'measure'], _keys(card_pipeline.ordered()))
        # The declared specs are the SAME objects: their conditions are code, never rebuilt.
        for key in ('plan', 'render'):
            self.assertIs(self.pipeline.spec(key), card_pipeline.spec(key))
        added = card_pipeline.spec('measure')
        self.assertEqual((self.ADDED, ('render',), 'required'),
                         (added.function, added.depends_on, added.degree))
        # What takes place for an element follows the declared conditions, plus the addition.
        element = _Element(with_plan=True)
        self.assertEqual(['render'], _keys(self.pipeline.applicable(element, 'no-plan')))
        self.assertEqual(['render', 'measure'], _keys(card_pipeline.applicable(element, 'no-plan')))

    def test_a_branch_from_a_declared_process_is_allowed(self):
        card_pipeline = self.pipeline.extended(self._graph(
            ('measure', self.ADDED, {'degree': 'optional', 'label': 'Mesure'}),
            links=[('plan', 'measure')]))
        self.assertEqual((('plan',), 'optional', 'Mesure'),
                         (card_pipeline.spec('measure').depends_on, card_pipeline.spec('measure').degree,
                          card_pipeline.spec('measure').label))
        self.assertEqual(('plan',), card_pipeline.spec('render').depends_on)

    def test_a_declared_process_is_never_removed_not_even_an_optional_one(self):
        for removed in ('plan', 'render'):
            with self.subTest(removed=removed):
                graph = self.pipeline.graph()
                graph['nodes'] = [n for n in graph['nodes'] if n['id'] != removed]
                graph['links'] = [l for l in graph['links'] if removed not in (l['from'], l['to'])]
                with self.assertRaisesMessage(ValueError, f'ne se retire pas (un optionnel se '
                                                          f'décoche) — {removed}'):
                    self.pipeline.extended(graph)

    def test_nothing_is_added_before_or_between_declared_processes(self):
        before = self._graph(('measure', self.ADDED, {}), links=[('measure', 'plan')])
        between = self._graph(('measure', self.ADDED, {}),
                              links=[('plan', 'measure'), ('measure', 'render')])
        for name, graph in (('before', before), ('between', between)):
            with self.subTest(name), self.assertRaisesMessage(ValueError, 'jamais avant ni entre'):
                self.pipeline.extended(graph)

    def test_a_declared_process_keeps_its_function(self):
        graph = self.pipeline.graph()
        graph['nodes'][1]['app'] = f'function:{self.ADDED}'
        with self.assertRaisesMessage(ValueError, 'sa fonction ne se remplace pas'):
            self.pipeline.extended(graph)

    def test_an_added_process_is_a_function_of_the_catalogue(self):
        with self.assertRaisesMessage(ValueError, "« demo_card_pipeline.nowhere » n'est pas au catalogue"):
            self.pipeline.extended(self._graph(('measure', 'demo_card_pipeline.nowhere', {}),
                                              links=[('render', 'measure')]))

    def test_an_added_process_is_not_the_step_of_another_app(self):
        with self.assertRaisesMessage(ValueError, 'étape de card de demo_card_other'):
            self.pipeline.extended(self._graph(('step', self.STEP, {}),
                                              links=[('render', 'step')]))

    def test_an_added_process_carries_no_field_of_the_card(self):
        for name, value in (('toggle', 'with_measure'), ('outputs', ['measured']),
                            ('upstream_switch', 'reads'), ('card_model', True),
                            ('required_by_steps', ['render'])):
            with self.subTest(name), self.assertRaisesMessage(ValueError, name):
                self.pipeline.extended(self._graph(('measure', self.ADDED, {name: value}),
                                                  links=[('render', 'measure')]))

    def test_only_processes_compose_a_card(self):
        graph = self.pipeline.graph()
        graph['nodes'].append({'id': 'sink', 'app': 'transcriber', 'params': {}})
        with self.assertRaisesMessage(ValueError, 'seuls des process'):
            self.pipeline.extended(graph)

    def test_two_nodes_with_one_identifier_are_refused(self):
        graph = self._graph(('render', self.ADDED, {}))
        with self.assertRaisesMessage(ValueError, "id 'render' dupliqué"):
            self.pipeline.extended(graph)

    def test_extending_an_extended_pipeline_starts_again_from_the_declared_one(self):
        graph = self._graph(('measure', self.ADDED, {}), links=[('render', 'measure')])
        card_pipeline = self.pipeline.extended(graph)
        self.assertIs(self.pipeline, card_pipeline.extended(self.pipeline.graph()))
        self.assertIs(self.pipeline, card_pipeline.extended(graph).base)

    def test_a_link_to_an_unknown_node_is_refused(self):
        graph = self._graph(('measure', self.ADDED, {}), links=[('render', 'nowhere')])
        with self.assertRaisesMessage(ValueError, "nœud inconnu 'nowhere'"):
            self.pipeline.extended(graph)

    def test_a_cycle_between_added_processes_is_refused_when_built(self):
        graph = self._graph(('measure', self.ADDED, {}), ('again', self.ADDED, {}),
                            links=[('render', 'measure'), ('measure', 'again'),
                                   ('again', 'measure')])
        with self.assertRaisesMessage(ValueError, 'cycle'):
            self.pipeline.extended(graph)

    def test_the_settings_of_an_added_process_are_kept_and_given_back_by_its_graph(self):
        """Marche 2-3 (2026-11-11) : the `params` of an added node are what the common glue gives
        the function — kept on the card pipeline, and given back by `graph()`, so that re-extending
        the card's own graph changes nothing."""
        graph = self._graph(('measure', self.ADDED, {}), links=[('render', 'measure')])
        graph['nodes'][-1]['params'] = {'factor': 2}
        card_pipeline = self.pipeline.extended(graph)
        self.assertEqual({'measure': {'factor': 2}}, card_pipeline.added_params)
        again = self.pipeline.extended(card_pipeline.graph())
        self.assertEqual(({'measure'}, {'factor': 2}),
                         (set(again.added), again.added_params['measure']))
        self.assertEqual({}, self.pipeline.added_params, 'the declared pipeline adds nothing')

    # ── A META-PROCESS : one `pipeline` node per module (validated by Fabien on 2026-11-10) ────
    def _module(self, *members, links=()):
        """A saved pipeline the card may reference : `resolve(key) -> (name, canvas graph)`."""
        sub = {'nodes': [{'id': mid, 'app': app, 'params': dict(params)}
                         for mid, app, params in members],
               'links': [{'from': up, 'to': down, 'to_port': None} for up, down in links]}

        def resolve(key):
            if key != '7':
                raise ValueError(f'pipeline {key} introuvable')
            return 'Module', sub
        return resolve

    def _with_module(self, **params):
        graph = self.pipeline.graph()
        graph['nodes'].append({'id': 'module', 'app': 'pipeline:7', 'params': dict(params)})
        graph['links'].append({'from': 'render', 'to': 'module', 'to_port': None})
        return graph

    def test_a_module_is_ONE_added_process_whose_members_are_catalogue_functions(self):
        resolve = self._module(('cut', f'function:{self.ADDED}', {'threshold': 1}),
                               ('count', f'function:{self.ADDED}', {}),
                               links=[('cut', 'count')])
        card_pipeline = self.pipeline.extended(self._with_module(cut={'threshold': 3}), resolve)
        module = card_pipeline.spec('module')
        self.assertEqual((('render',), '7', 'pipeline:7'),
                         (module.depends_on, module.pipeline, card_pipeline.function_key(module)))
        self.assertEqual(['plan', 'render', 'module'], _keys(card_pipeline.ordered()))
        deployed = card_pipeline.metas['module']
        self.assertEqual(['module/cut', 'module/count'], [n['id'] for n in deployed['nodes']])
        self.assertEqual({'threshold': 3}, deployed['nodes'][0]['params'],
                         'the node keeps only what it OVERRIDES, laid over the referenced one')
        # Its graph gives back the `pipeline` node and its override : the same card pipeline.
        again = self.pipeline.extended(card_pipeline.graph(), resolve)
        self.assertEqual(('7', {'cut': {'threshold': 3}}),
                         (again.spec('module').pipeline, again.added_params['module']))

    def test_a_module_is_read_for_the_account_of_the_card(self):
        with self.assertRaisesMessage(ValueError, 'aucun compte'):
            self.pipeline.extended(self._with_module())
        with self.assertRaisesMessage(ValueError, 'introuvable'):
            self.pipeline.extended(
                {**self._with_module(), 'nodes': self._with_module()['nodes'][:-1]
                 + [{'id': 'module', 'app': 'pipeline:8', 'params': {}}]},
                self._module(('cut', f'function:{self.ADDED}', {})))

    def test_a_module_composes_functions_only_under_the_rules_of_an_added_process(self):
        cases = {
            'ne compose que des fonctions': self._module(('in', 'dataset_input', {})),
            'module › module/step': self._module(('step', f'function:{self.STEP}', {})),
            "n'est pas au catalogue": self._module(('x', 'function:demo_card_pipeline.nowhere',
                                                    {})),
        }
        for message, resolve in cases.items():
            with self.subTest(message), self.assertRaisesMessage(ValueError, message):
                self.pipeline.extended(self._with_module(), resolve)


class WhatALaunchReplaysTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _output(self, name, text='X:1'):
        (Path(self.tmp) / name).write_text(text, encoding='utf-8')
        return name

    def _played(self, pipeline, item, key, output=''):
        """Plays one process the way the skeleton does: snapshot at the start, output at the end."""
        spec = pipeline.spec(key)
        process_runs.start(item, key, settings_snapshot=pipeline.snapshot(spec, item))
        process_runs.succeed(item, key, output_ref=output)

    def _both_played(self, pipeline, item):
        self._played(pipeline, item, 'plan', self._output(f'score{item.pk}.abc'))
        self._played(pipeline, item, 'render', self._output(f'audio{item.pk}.wav', 'RIFF'))

    def test_a_card_that_never_ran_plays_every_process_in_order(self):
        pipeline, item = _two_steps(), _Element()
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item)))
        self.assertEqual(JOB_PENDING, pipeline.card_state(item))

    def test_a_process_that_does_not_apply_to_this_element_is_not_played(self):
        pipeline = _two_steps(applies=lambda item, model_key: model_key == 'writes-scores')
        item = _Element()
        self.assertEqual(['render'], _keys(pipeline.steps_to_run(item, 'plays-only')))
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item, 'writes-scores')))

    def test_a_failed_last_process_is_replayed_alone(self):
        pipeline, item = _two_steps(), _Element()
        self._played(pipeline, item, 'plan', self._output('score.abc'))
        process_runs.start(item, 'render')
        process_runs.fail(item, 'render', 'out of memory')
        self.assertEqual(['render'], _keys(pipeline.steps_to_run(item)))
        self.assertTrue(pipeline.resumes_from(item, 'plan'))
        self.assertEqual(JOB_FAILURE, pipeline.card_state(item))

    def test_a_setting_of_the_last_process_does_not_replay_the_first(self):
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        self.assertEqual(JOB_SUCCESS, pipeline.card_state(item))
        item.duration = 60
        self.assertEqual({'render'}, pipeline.refresh(item))
        self.assertEqual(JOB_STALE, pipeline.card_state(item))
        self.assertEqual(['render'], _keys(pipeline.steps_to_run(item)))
        self.assertEqual(JOB_SUCCESS, process_runs.line(item, 'plan').status)

    def _with_an_engine(self, before, model_key=''):
        """Two steps, the second reads a MODEL select (`engine`) ; both played under `before`."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('plan', watched=('prompt',)),
            ProcessSpec('render', depends_on=('plan',), watched=('prompt', 'engine')),
        ), label='Demo')
        item = _Element(engine=before)
        self._both_played(pipeline, item)
        if model_key:
            process_runs.succeed(item, 'render', model_key=model_key,
                                 output_ref=process_runs.line(item, 'render').output_ref)
        return pipeline, item

    def _drawing(self, drawn):
        selects = mock.patch.object(AppPipeline, 'model_settings',
                                    lambda self, spec: ('engine',) if spec.key == 'render' else ())
        draw = mock.patch('wama.common.utils.auto_model.launch_key', return_value=drawn)
        selects.start()
        self.addCleanup(selects.stop)
        self.addCleanup(draw.stop)
        return draw.start()

    def test_a_model_select_put_back_on_auto_that_draws_the_same_model_stales_nothing(self):
        """Decision of 2026-11-19 (lot 904 : the ⚙ of the lot wrote « auto » over the model of
        seven cards and staled their separation) : the RESOLVED model is compared, not the written
        value. The photo then takes today's value — one draw, not one per reading."""
        pipeline, item = self._with_an_engine('demo:big')
        draw = self._drawing('demo:big')
        item.engine = 'auto'
        self.assertEqual(set(), pipeline.refresh(item))
        self.assertEqual(set(), pipeline.refresh(item))
        self.assertEqual(1, draw.call_count)
        # A READING : the draw of a launch WITHOUT its relief « cloud when saturated », which
        # depends on the card of the instant and is said on the console (fresh-eyes review).
        self.assertEqual({'relieve': False}, draw.call_args.kwargs)
        self.assertEqual('auto', process_runs.line(item, 'render').settings_snapshot['engine'])
        self.assertEqual(JOB_SUCCESS, pipeline.card_state(item))

    def test_counter_proof_auto_that_draws_another_model_or_says_nothing_stales_the_step(self):
        for drawn in ('demo:small', 'auto', '', 'other:big'):
            with self.subTest(drawn=drawn):
                pipeline, item = self._with_an_engine('demo:big')
                self._drawing(drawn)
                item.engine = 'auto'
                self.assertEqual({'render'}, pipeline.refresh(item))
                self.assertEqual('demo:big',
                                 process_runs.line(item, 'render').settings_snapshot['engine'])

    def test_a_bare_key_is_read_by_the_common_split_a_tag_is_not_a_source(self):
        """Fresh-eyes review of 2026-12-24 : « name:tag » written bare by a select with a `source`
        is the whole key of the same model (`model_keys.split_key`) ; two whole keys of two
        sources are never « the same »."""
        known = mock.patch('wama.common.utils.model_keys._known_sources', return_value={'demo', 'other'})
        known.start()
        self.addCleanup(known.stop)
        for drawn, staled in (('big:q4', set()), ('other:big:q4', {'render'}), ('big:q8', {'render'})):
            with self.subTest(drawn=drawn):
                pipeline, item = self._with_an_engine('demo:big:q4')
                self._drawing(drawn)
                item.engine = 'auto'
                self.assertEqual(staled, pipeline.refresh(item))

    def test_naming_the_model_auto_had_drawn_stales_nothing_naming_another_does(self):
        pipeline, item = self._with_an_engine('auto', model_key='demo:big')
        draw = self._drawing('demo:small')
        item.engine = 'demo:big'
        self.assertEqual(set(), pipeline.refresh(item), 'the line employed that very model')
        draw.assert_not_called()
        item.engine = 'demo:small'
        self.assertEqual({'render'}, pipeline.refresh(item))

    def test_an_usage_nothing_reads_stales_nothing(self):
        """2026-12-28 : the usage only ranks an « auto » draw. Always on screen since it also proposes the
        fidelity, it must not ask to redo a transcription made by a model the card NAMES."""
        field = [{'name': 'engine', 'options_resolution': {'usage': 'usage'}}]
        for engine, staled in (('demo:big', set()), (['demo:big', 'demo:small'], set()),
                               ('auto', {'render'}), (['auto'], {'render'})):
            with self.subTest(engine=engine), \
                    mock.patch('wama.common.utils.auto_model.catalog_fields', return_value=field):
                pipeline = AppPipeline('demo_pipeline', (
                    ProcessSpec('plan', watched=('prompt',)),
                    ProcessSpec('render', depends_on=('plan',), watched=('engine', 'usage'))), label='Demo')
                item = _Element(engine=engine, usage='auto')
                self._both_played(pipeline, item)
                item.usage = 'interview'
                self.assertEqual(staled, pipeline.refresh(item))

    def test_another_setting_that_moved_is_never_settled_by_the_model_rule(self):
        pipeline, item = self._with_an_engine('demo:big')
        self._drawing('demo:big')
        item.engine, item.prompt = 'auto', 'a fast drum solo'
        self.assertEqual({'plan', 'render'}, pipeline.refresh(item))

    def test_a_setting_of_the_first_process_replays_everything_downstream(self):
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        item.prompt = 'a fast drum solo'
        self.assertEqual({'plan', 'render'}, pipeline.refresh(item))
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item)))
        self.assertFalse(pipeline.resumes_from(item, 'plan'))

    def test_an_upstream_output_that_was_replaced_makes_the_downstream_stale(self):
        """The third cause of point 4.3: nobody changed a setting, somebody rewrote the score."""
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        self.assertIn(UPSTREAM_KEY, process_runs.line(item, 'render').settings_snapshot)
        self.assertEqual(set(), pipeline.refresh(item), 'nothing changed, nothing is stale')
        self._output(f'score{item.pk}.abc', 'X:1 corrected by hand')
        self.assertEqual({'render'}, pipeline.refresh(item))
        self.assertEqual(['render'], _keys(pipeline.steps_to_run(item)))

    def test_the_cut_of_an_input_stales_the_process_that_receives_it_and_no_other(self):
        """2026-11-29 (`ROUTE §10.7.14 ⑱`) : a process that states it receives a port AS THE CARD
        CUT IT (`cut_inputs`) keeps that cut in its photo — masking a segment stales it, lifting
        the mask finds the photo of before. A process that states nothing reads the whole file :
        the cut is none of its business. A card that masks nothing keeps the photo it had."""
        from wama.common.services.process_pipeline import CUT_KEY, receives_cut
        pipeline = _two_steps(cut_inputs=('work',))
        item, cut = _Element(), {}
        self.assertEqual(['work'], pipeline.graph()['nodes'][0]['process']['cut_inputs'])
        self.assertNotIn('cut_inputs', pipeline.graph()['nodes'][1]['process'], 'written when stated')
        with mock.patch('wama.common.utils.media_marks.port_cuts',
                        side_effect=lambda card: dict(cut)) as read:
            self._both_played(pipeline, item)
            self.assertNotIn(CUT_KEY, process_runs.line(item, 'plan').settings_snapshot)
            cut.update(work=[[3.0, 7.0]], voice=[[0.0, 1.0]])
            self.assertEqual({'work': [[3.0, 7.0]]}, pipeline.cut_of(pipeline.spec('plan'), item),
                             'the ports the process states, and no other')
            self.assertEqual({'plan', 'render'}, pipeline.refresh(item),
                             'the cut changed : the process is stale, and what follows it')
            self._both_played(pipeline, item)
            self.assertEqual({'work': [[3.0, 7.0]]},
                             process_runs.line(item, 'plan').settings_snapshot[CUT_KEY])
            self.assertNotIn(CUT_KEY, process_runs.line(item, 'render').settings_snapshot)
            self.assertEqual(set(), pipeline.refresh(item))
            cut['work'] = [[3.0, 5.0]]
            self.assertEqual({'plan', 'render'}, pipeline.refresh(item))
            self._both_played(pipeline, item)
            cut['work.2'], cut['voice.2'] = [[1.0, 2.0]], [[1.0, 2.0]]      # the second file of a port that keeps several
            self.assertEqual(['work', 'work.2'], sorted(pipeline.cut_of(pipeline.spec('plan'), item)))
            self.assertEqual({'plan', 'render'}, pipeline.refresh(item))
            asked = read.call_count
            self.assertEqual({}, pipeline.cut_of(pipeline.spec('render'), item))
            self.assertEqual(asked, read.call_count, 'a process that states nothing reads nothing')
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipeline):
            self.assertEqual((True, False), (receives_cut(item, 'work'), receives_cut(item, 'voice')))

    def test_an_upstream_output_gone_then_restored_identical_stales_nothing(self):
        """2026-10-27 : `media/` lost then restored — an absent file has no fingerprint, it is not
        a change ; only a DIFFERENT fingerprint stales. The lost output is replayed, not staled."""
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        score = Path(self.tmp) / f'score{item.pk}.abc'
        score.unlink()
        self.assertEqual(set(), pipeline.refresh(item), 'a missing file is not a new fingerprint')
        self.assertEqual(JOB_SUCCESS, pipeline.card_state(item))
        from django.template.loader import render_to_string
        rows = pipeline.card_rows(item)
        self.assertEqual({'plan': True, 'render': False}, {r['key']: r['lost'] for r in rows},
                         'the band says which output is lost, and only that one')
        html = render_to_string('common/_card_processes.html', {'processes': rows, 'card_id': 7})
        self.assertEqual(1, html.count('>sortie perdue<'), html)
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item, only='render')),
                         'the lost score is replayed before its downstream')
        self._output(score.name)
        self.assertEqual(set(), pipeline.refresh(item), 'restored identical: still up to date')
        self.assertFalse(any(r['lost'] for r in pipeline.card_rows(item)))
        self._output(score.name, 'X:1 another score')
        self.assertEqual({'render'}, pipeline.refresh(item))

    def test_a_valid_card_relaunched_replays_everything(self):
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item)))
        self.assertFalse(pipeline.resumes_from(item, 'plan'))

    def test_it_still_replays_everything_once_the_launcher_removed_the_last_output(self):
        """The launcher resets the card BEFORE the task asks what to play (`begin_processing`):
        reading the missing file first would turn a full relaunch into a resume of the last
        process."""
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        (Path(self.tmp) / f'audio{item.pk}.wav').unlink()
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item)))

    def test_a_result_whose_file_is_gone_is_not_resumed_from(self):
        pipeline, item = _two_steps(), _Element()
        self._played(pipeline, item, 'plan', self._output('score.abc'))
        process_runs.start(item, 'render')
        process_runs.fail(item, 'render', 'boom')
        (Path(self.tmp) / 'score.abc').unlink()
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item)))

    def test_one_process_alone_takes_its_stale_upstreams_and_never_its_downstream(self):
        """▶ par process (P5) : the asked process always runs ; an upstream still valid is
        resumed from, a stale one is replayed first ; the downstream is left alone — it will
        turn stale by itself once its upstream output changed."""
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        self.assertEqual(['render'], _keys(pipeline.steps_to_run(item, only='render')))
        self.assertEqual(['plan'], _keys(pipeline.steps_to_run(item, only='plan')),
                         'the downstream render must not be dragged along')
        item.prompt = 'a fast drum solo'           # plan stale → render asked alone replays it first
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item, only='render')))

    def test_a_launch_from_chosen_cards_takes_its_stale_upstream_as_it_is(self):
        """2026-12-24 (card #1632, Fabien : « ce n'est pas pour relancer la séparation ») : a step
        started from a SELECTION of the cards its upstream rendered (`keep_upstreams`) resumes
        from that upstream even stale — replaying it would render other cards than the chosen
        ones. An upstream whose output is gone, or that never rendered, is still played."""
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        item.prompt = 'a fast drum solo'
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item, only='render')))
        self.assertEqual(['render'],
                         _keys(pipeline.steps_to_run(item, only='render', keep_upstreams=True)))
        (Path(self.tmp) / f'score{item.pk}.abc').unlink()
        self.assertEqual(['plan', 'render'],
                         _keys(pipeline.steps_to_run(item, only='render', keep_upstreams=True)),
                         'a lost output is replayed, chosen or not')
        never = _Element()
        self.assertEqual(['plan', 'render'],
                         _keys(pipeline.steps_to_run(never, only='render', keep_upstreams=True)),
                         'an upstream that never rendered is played')

    def test_a_step_rendered_on_a_kept_upstream_stays_up_to_date_until_it_is_replayed(self):
        """Decision of Fabien, 2026-12-24 (« il faut la tenir à jour ») : a step launched « do not
        replay » on a stale upstream was shown STALE at the very next reading of the card. Its line
        keeps which upstreams were taken as they were (`KEPT_KEY`) and stays up to date while they
        stay stale ; replayed, they stale it by what they render — and the agreement is over."""
        from wama.common.services.process_pipeline import KEPT_KEY
        # the render watches nothing the plan watches : only its upstream can stale it here
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('plan', watched=('prompt',)),
            ProcessSpec('render', depends_on=('plan',), watched=('duration',), share=3)), label='Demo')
        item = _Element()
        self._both_played(pipeline, item)
        item.prompt = 'a fast drum solo'
        self.assertEqual({'plan', 'render'}, pipeline.refresh(item))
        render = pipeline.spec('render')
        self.assertEqual(['plan'], list(pipeline.kept_upstreams(render, item)))

        def render_on_the_kept_plan(**summary):
            process_runs.start(item, 'render', settings_snapshot=pipeline.snapshot(render, item))
            process_runs.succeed(item, 'render', output_summary=summary,
                                 output_ref=self._output(f'audio{item.pk}.wav', 'RIFF'))
        render_on_the_kept_plan()
        self.assertEqual({'render'}, pipeline.refresh(item),
                         'counter-proof : without the mark of the line the staleness spreads')
        render_on_the_kept_plan(**{KEPT_KEY: pipeline.kept_upstreams(render, item)})
        self.assertEqual(set(), pipeline.refresh(item))
        states = {row['key']: row['status'] for row in pipeline.card_rows(item)}
        self.assertEqual({'plan': JOB_STALE, 'render': JOB_SUCCESS}, states,
                         'the band of the card says it : the upstream stale, the step up to date')
        self.assertEqual(JOB_STALE, pipeline.card_state(item), 'the card still has a stale step')
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item)),
                         'the ▶ of the card replays the stale upstream and what follows it')
        item.duration = 60
        self.assertEqual({'render'}, pipeline.refresh(item), 'its own setting : stale as ever')
        item.duration = 30
        render_on_the_kept_plan(**{KEPT_KEY: pipeline.kept_upstreams(render, item)})
        self.assertEqual(set(), pipeline.refresh(item))
        # the plan replayed, same output : up to date. Stale AGAIN later, the agreement is over — it
        # was given for the RUN that was kept (`_run_mark`), not for the step. Staled here outside
        # this reading, as an edit of a surface does (`surface_views`, the step it reruns) : nothing
        # but the run tells the two apart
        self._played(pipeline, item, 'plan', self._output(f'score{item.pk}.abc'))
        self.assertEqual(set(), pipeline.refresh(item))
        self.assertEqual(JOB_SUCCESS, pipeline.card_state(item))
        process_runs.mark_stale(item, ['plan'])
        self.assertEqual({'render'}, pipeline.refresh(item), 'another run than the one kept')
        # a launch of the line forgets the mark (`process_runs.start`)
        render_on_the_kept_plan()
        self.assertNotIn(KEPT_KEY, process_runs.line(item, 'render').output_summary)
        self.assertEqual({'render'}, pipeline.refresh(item))
        missing = _Element()
        self._both_played(pipeline, missing)
        missing.prompt = 'a fast drum solo'
        (Path(self.tmp) / f'score{missing.pk}.abc').unlink()
        pipeline.refresh(missing)
        self.assertEqual({}, pipeline.kept_upstreams(render, missing), 'a lost output is not kept')

    def _stale_upstream_that_lasted(self, seconds):
        pipeline, item = _two_steps(), _Element()
        self._both_played(pipeline, item)
        line = process_runs.line(item, 'plan')
        line.duration_s = seconds
        line.save(update_fields=['duration_s'])
        item.prompt = 'a fast drum solo'
        return pipeline, item

    @override_settings(WAMA_UPSTREAM_ASK_SECONDS=10)
    def test_replaying_a_costly_stale_upstream_is_a_question_asked_before(self):
        """Decision of 2026-11-19 (b) : « un amont COÛTEUX n'est jamais rejoué en silence […] le
        geste le DEMANDE avant, jamais après ». The pipeline says the question — the stale
        upstreams the ▶ of a step would replay though they rendered and their output is still
        there — when one of them lasted at least the threshold of « Seuils et limites »."""
        pipeline, item = self._stale_upstream_that_lasted(456)
        question = pipeline.upstream_question(item, 'render')
        self.assertEqual(('render', ['plan'], [456]),
                         (question['process'], [u['key'] for u in question['upstreams']],
                          [u['duration_s'] for u in question['upstreams']]))
        self.assertIn('« plan » (environ 7 min 36', question['text'])
        self.assertIn('Ne pas la rejouer', question['keep_label'])
        self.assertEqual(['plan', 'render'], _keys(pipeline.steps_to_run(item, only='render')),
                         'reading the question launches and settles nothing')
        never_measured, item = self._stale_upstream_that_lasted(None)
        self.assertIn('jamais mesurée', never_measured.upstream_question(item, 'render')['text'])

    @override_settings(WAMA_UPSTREAM_ASK_SECONDS=10)
    def test_counter_proof_nothing_is_asked_when_there_is_nothing_to_decide(self):
        pipeline, item = self._stale_upstream_that_lasted(3)
        self.assertEqual({}, pipeline.upstream_question(item, 'render'), 'a cheap upstream replays')
        with override_settings(WAMA_UPSTREAM_ASK_SECONDS=0):
            self.assertTrue(pipeline.upstream_question(item, 'render'), '0 = always ask')
        pipeline, item = self._stale_upstream_that_lasted(456)
        self.assertEqual({}, pipeline.upstream_question(item, 'plan'), 'the step itself, no upstream')
        self.assertEqual({}, pipeline.upstream_question(item, 'mix'), 'an unknown step asks nothing')
        (Path(self.tmp) / f'score{item.pk}.abc').unlink()
        self.assertEqual({}, pipeline.upstream_question(item, 'render'),
                         'a lost output is replayed whatever the answer : no question')
        fresh, item = _two_steps(), _Element()
        self._both_played(fresh, item)
        self.assertEqual({}, fresh.upstream_question(item, 'render'), 'nothing stale')

    def test_a_process_asked_alone_must_exist_and_apply(self):
        pipeline, item = _two_steps(applies=lambda item, model_key: False), _Element()
        with self.assertRaisesMessage(ValueError, 'plan'):
            pipeline.steps_to_run(item, only='plan')
        with self.assertRaisesMessage(ValueError, 'master'):
            pipeline.steps_to_run(item, only='master')

    def test_resetting_the_outputs_of_one_process_leaves_the_others(self):
        """Relaunching the score alone must not take the audio away."""
        class _File:
            def __init__(self, name):
                self.name = name
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('plan', outputs=('score_file',)),
            ProcessSpec('render', depends_on=('plan',), outputs=('audio_file',)),
        ), label='Demo')
        item = _Element(score_file=_File('s.abc'), audio_file=_File('a.wav'))
        with mock.patch('wama.common.utils.queue_duplication.safe_delete_file',
                        return_value=True) as deleted:
            self.assertEqual(['score_file'], pipeline.reset_outputs(item, ['plan']))
        deleted.assert_called_once_with(item, 'score_file')
        self.assertIsNone(item.score_file)
        self.assertEqual('a.wav', item.audio_file.name)

    def test_an_upstream_that_never_ran_makes_nobody_stale(self):
        """A process that did not apply (no line) is not a missing upstream."""
        pipeline, item = _two_steps(applies=lambda item, model_key: False), _Element()
        self._played(pipeline, item, 'render', self._output('audio.wav', 'RIFF'))
        self.assertEqual(set(), pipeline.refresh(item))
        self.assertEqual(JOB_SUCCESS, pipeline.card_state(item))

    def test_the_line_of_a_single_process_card_is_not_one_of_the_pipeline(self):
        pipeline, item = _two_steps(), _Element()
        process_runs.start(item)
        process_runs.succeed(item)
        self.assertEqual({}, pipeline.rows(item))
        self.assertEqual(JOB_PENDING, pipeline.card_state(item))

    def test_a_file_setting_is_compared_by_its_path(self):
        """The snapshot is read back from JSON: a file field must be written as its path, or a
        card would be stale the moment it is read."""
        class _File:
            """Like a `FieldFile`: its text form is its path."""

            def __init__(self, name):
                self.name = name

            def __str__(self):
                return self.name
        pipeline = AppPipeline('demo_pipeline', (ProcessSpec('render', watched=('given_score',)),),
                               label='x')
        item = _Element(given_score=_File('users/1/in.abc'))
        self._played(pipeline, item, 'render')
        self.assertEqual({'given_score': 'users/1/in.abc'},
                         process_runs.line(item, 'render').settings_snapshot)
        self.assertEqual(set(), pipeline.refresh(item))
        item.given_score = _File('users/1/other.abc')
        self.assertEqual({'render'}, pipeline.refresh(item))


class AnUpstreamThatNoLongerTakesPlaceTest(WhatALaunchReplaysTest):
    """2026-10-21 — measured before the fix: an upstream that stops taking place for the element
    (the leveling unticked, the cover audio removed) kept its line, made stale by the setting that
    removed it — and its downstream, replayed without it, was stale again at every read (`refresh`
    → {'render'} after the relaunch, the card « stale » for ever). A line counts as long as the
    ELEMENT asks for its process (`still_counts`) ; the downstream that read it is stale ONCE."""

    def _prepared(self):
        return AppPipeline('demo_pipeline', (
            ProcessSpec('prep', watched=('level',), applies=lambda item, mk: bool(item.level)),
            ProcessSpec('render', depends_on=('prep',), watched=('prompt',)),
        ), label='Demo', model_of=lambda item: 'any')

    def test_the_downstream_is_stale_once_and_valid_again_once_replayed_without_it(self):
        pipeline, item = self._prepared(), _Element(level=True)
        self._played(pipeline, item, 'prep', self._output(f'prep{item.pk}.wav', 'RIFF1'))
        self._played(pipeline, item, 'render', self._output(f'out{item.pk}.txt', 'A'))
        item.level = False
        self.assertEqual({'render'}, pipeline.refresh(item), 'it was rendered from the prep')
        self.assertEqual(['render'], _keys(pipeline.steps_to_run(item, 'any')))
        self._played(pipeline, item, 'render', self._output(f'out{item.pk}.txt', 'B'))
        self.assertEqual(set(), pipeline.refresh(item))
        self.assertEqual(JOB_SUCCESS, pipeline.card_state(item))
        # Since 2026-11-07 (Fabien: « toujours afficher toutes les étapes », greyed) the strip still
        # SHOWS the process the element no longer plays — as « sans objet », with its reason.
        rows = {row['key']: row for row in pipeline.card_rows(item, 'any')}
        self.assertEqual(['prep', 'render'], list(rows))
        self.assertEqual(('na', 'Sans objet pour cette card'), (rows['prep']['state'],
                                                                 rows['prep']['reason']))
        self.assertEqual('active', rows['render']['state'])

    def test_under_a_model_not_drawn_yet_only_the_switch_judges(self):
        """« auto » before the draw : `requested_model` is None — the line is not guessed away."""
        pipeline, item = self._prepared(), _Element(level=True)
        self._played(pipeline, item, 'prep', self._output(f'prep{item.pk}.wav', 'RIFF1'))
        self.assertTrue(pipeline.still_counts(pipeline.spec('prep'), _Element(level=False), None))

    def test_what_is_installed_does_not_judge_a_result(self):
        """Uninstalling a model does not change the card: its results stand."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('prep', available=lambda: False),
            ProcessSpec('render', depends_on=('prep',)),
        ), label='Demo')
        self.assertTrue(pipeline.still_counts(pipeline.spec('prep'), _Element(), 'any'))
        self.assertFalse(pipeline.takes_place(pipeline.spec('prep'), _Element(), 'any'))


class WhatADownstreamReadsTest(SimpleTestCase):
    """`AppPipeline.output_of` / `upstream_output` (2026-10-21) : a downstream reads the output of
    its upstream by ONE gesture — the file, while its process takes place — and the data follows
    the declared links: the nearest upstream that rendered the asked type, the one before it when
    it rendered nothing (its process failed), the card's input when none did."""

    class _File:
        def __init__(self, name):
            self.name = name

    def _chain(self):
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('level', applies=lambda item, mk: item.level, outputs=('leveled',)),
            ProcessSpec('denoise', depends_on=('level',), degree='optional', toggle='denoise_on',
                        outputs=('denoised',)),
            ProcessSpec('transcribe', depends_on=('level', 'denoise')),
            ProcessSpec('speakers', depends_on=('transcribe',)),
        ), label='Demo')
        types = {'level': 'audio', 'denoise': 'audio', 'transcribe': 'document'}
        patcher = mock.patch.object(AppPipeline, 'output_type',
                                    lambda self, spec: types.get(spec.key, ''))
        patcher.start()
        self.addCleanup(patcher.stop)
        return pipeline

    def test_the_nearest_upstream_that_rendered_the_type_is_read(self):
        pipeline = self._chain()
        item = _Element(level=True, denoise_on=True, leveled=self._File('l.wav'),
                        denoised=self._File('d.wav'))
        self.assertEqual('d.wav', pipeline.upstream_output(item, 'transcribe', 'audio'))
        self.assertEqual('d.wav', pipeline.upstream_output(item, 'speakers', 'audio'),
                         'through the transcription, which renders no audio')
        item.denoised = None                      # the denoising failed: its field stayed empty
        self.assertEqual('l.wav', pipeline.upstream_output(item, 'transcribe', 'audio'))

    def test_an_upstream_that_does_not_take_place_is_never_read_even_with_its_old_file(self):
        pipeline = self._chain()
        item = _Element(level=False, denoise_on=False, leveled=self._File('old.wav'),
                        denoised=None)
        self.assertEqual('', pipeline.output_of(item, 'level'))
        self.assertEqual('', pipeline.upstream_output(item, 'transcribe', 'audio'),
                         'the card input, then')

    def test_an_upstream_that_renders_many_is_never_read_as_one_file(self):
        """2026-11-18 : the separated stems are SEVERAL audios (`cardinality='many'`) — their
        output field is their index. A remix that rendered nothing must not hand that index to the
        render as its audio (`renders_many`)."""
        from wama.common.catalog.function_catalog import PortSpec
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('split', outputs=('index',)),
            ProcessSpec('mix', depends_on=('split',), outputs=('mixed',)),
            ProcessSpec('render', depends_on=('mix',)),
        ), label='Demo')
        outputs = {'split': [PortSpec('stems', 'audio', cardinality='many')],
                   'mix': [PortSpec('remix', 'audio')]}
        patcher = mock.patch.object(AppPipeline, '_ports',
                                    lambda self, spec: ([], outputs.get(spec.key, [])))
        patcher.start()
        self.addCleanup(patcher.stop)
        item = _Element(index=self._File('stems.json'), mixed=None)
        self.assertEqual('', pipeline.upstream_output(item, 'render', 'audio'),
                         'the index of the stems is no audio')
        item.mixed = self._File('mix.wav')
        self.assertEqual('mix.wav', pipeline.upstream_output(item, 'render', 'audio'))


class AProcessSplitFromItsDownstreamTest(WhatALaunchReplaysTest):
    """`ProcessSpec.split_from` (2026-10-21, the leveling taken out of the transcription) : a
    downstream line rendered BEFORE the split did the work itself — its photo still holds the
    settings of the split process. It stands for it while they did not change: an old card is
    not transcribed again for a changed kind of summary."""

    def _split(self):
        return AppPipeline('demo_pipeline', (
            ProcessSpec('prep', watched=('level',), split_from='render'),
            ProcessSpec('render', depends_on=('prep',), watched=('prompt',)),
            ProcessSpec('summary', depends_on=('render',), watched=('kind',)),
        ), label='Demo')

    def _old_card(self, pipeline):
        item = _Element(level=True, kind='short')
        before = AppPipeline('demo_pipeline', (
            ProcessSpec('render', watched=('prompt', 'level')),
            ProcessSpec('summary', depends_on=('render',), watched=('kind',)),
        ), label='Demo')
        self._played(before, item, 'render', self._output(f'out{item.pk}.txt', 'A'))
        self._played(before, item, 'summary', self._output(f'sum{item.pk}.txt', 'S'))
        return item

    def test_the_old_line_stands_for_the_split_process(self):
        pipeline = self._split()
        item = self._old_card(pipeline)
        self.assertEqual(set(), pipeline.refresh(item))
        item.kind = 'long'
        self.assertEqual(['summary'], _keys(pipeline.steps_to_run(item, 'any')),
                         'the old render did the prep itself: neither is replayed')
        rows = {row['key']: row for row in pipeline.card_rows(item, 'any')}
        self.assertEqual(JOB_SUCCESS, rows['prep']['status'])
        self.assertIn('« render »', rows['prep']['output_label'], 'the strip says where it was done')

    def test_a_changed_setting_of_the_split_process_stales_the_old_line(self):
        pipeline = self._split()
        item = self._old_card(pipeline)
        item.level = False
        self.assertEqual({'render', 'summary'}, pipeline.refresh(item))
        self.assertEqual(['prep', 'render', 'summary'], _keys(pipeline.steps_to_run(item, 'any')))

    def test_a_setting_added_with_the_split_does_not_undo_the_old_line(self):
        """2026-12-21 (the « Consigne » taken out of the Imager's generation, with a NEW translator
        select) : the old render's photo has no translator — it did not exist. A split setting that
        the origin never watched does not void the line; one it watched still does."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('prep', watched=('level', 'translator'), split_from='render'),
            ProcessSpec('render', depends_on=('prep',), watched=('prompt',)),
            ProcessSpec('summary', depends_on=('render',), watched=('kind',)),
        ), label='Demo')
        item = self._old_card(pipeline)
        item.translator = 'auto'
        self.assertEqual(set(), pipeline.refresh(item))
        item.kind = 'long'
        self.assertEqual(['summary'], _keys(pipeline.steps_to_run(item, 'any')))
        rows = {row['key']: row for row in pipeline.card_rows(item, 'any')}
        self.assertEqual(JOB_SUCCESS, rows['prep']['status'])
        item.level = False
        self.assertIn('render', pipeline.refresh(item), 'a setting the origin watched still voids it')

    def test_a_replayed_step_never_reads_an_output_the_old_line_did_not_keep(self):
        """2026-12-30 (57 real cards of the Transcriber) : the old line did the prep in itself and
        kept no file. A summary alone leaves it be ; a render to replay needs that file, so the
        prep is played for good — by a whole launch as by the ▶ of the render."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('prep', watched=('level',), split_from='render', outputs=('prepared',)),
            ProcessSpec('render', depends_on=('prep',), watched=('prompt',)),
            ProcessSpec('summary', depends_on=('render',), watched=('kind',)),
        ), label='Demo')
        item = self._old_card(pipeline)
        item.kind = 'long'
        self.assertEqual(['summary'], _keys(pipeline.steps_to_run(item, 'any')))
        self.assertEqual(['prep', 'render'], _keys(pipeline.steps_to_run(item, 'any', only='render')))
        with mock.patch.object(process_runs, 'output_lost',
                               side_effect=lambda row: row is not None and row.node_id == 'render'):
            self.assertEqual(['prep', 'render', 'summary'], _keys(pipeline.steps_to_run(item, 'any')))
            item.prepared = 'kept.wav'
            self.assertEqual(['render', 'summary'], _keys(pipeline.steps_to_run(item, 'any')),
                             'a file the card holds is read, not made again')

    def test_a_line_rendered_after_the_split_holds_nothing(self):
        pipeline, item = self._split(), _Element(level=True, kind='short')
        self._played(pipeline, item, 'render', self._output(f'out{item.pk}.txt', 'A'))
        self.assertEqual(['prep', 'render', 'summary'], _keys(pipeline.steps_to_run(item, 'any')))

    def test_the_split_process_must_be_an_upstream_of_its_origin(self):
        with self.assertRaisesMessage(ValueError, 'split_from'):
            AppPipeline('demo', (ProcessSpec('prep', split_from='render'),
                                 ProcessSpec('render')), label='x')


class AResultOlderThanThePipelineTest(TestCase):
    """2026-10-13 — Fabien's transcript #739 (28/09) predates the transcriber pipeline (03/10): no
    line, so nothing was « up to date » and the ▶ of « Locuteurs » re-listened to the whole audio.
    A SUCCESSFUL element proves its `required` processes rendered: the first read of the element
    (a queue page, `preload`) or its launch (`begin_processing`) BACKFILLS them a line ; an
    `optional` one, unknown, stays to be played. Common to every app with a pipeline."""

    def _pipeline(self):
        return AppPipeline('demo_pipeline', (
            ProcessSpec('transcribe', watched=('prompt',)),
            ProcessSpec('diarize', depends_on=('transcribe',), degree='optional',
                        toggle='wants_speakers'),
        ), label='Demo')

    def test_the_required_process_is_backfilled_and_the_option_alone_is_played(self):
        from wama.common.services import process_pipeline
        pipeline = self._pipeline()
        item = _Element(status=JOB_SUCCESS, wants_speakers=True)
        self.assertEqual(['transcribe', 'diarize'], _keys(pipeline.steps_to_run(item)),
                         'without the backfill, everything is replayed — the defect')
        with mock.patch.dict(APP_PIPELINES, {'demo_pipeline': pipeline}):
            process_pipeline.preload([item])
        process_pipeline.release(item)
        self.assertEqual(JOB_SUCCESS, process_runs.line(item, 'transcribe').status)
        self.assertIsNone(process_runs.line(item, 'diarize'), 'an optional was invented')
        self.assertEqual(['diarize'], _keys(pipeline.steps_to_run(item, only='diarize')))
        self.assertEqual(['diarize'], _keys(pipeline.steps_to_run(item)))

    def test_nothing_is_backfilled_for_an_element_not_successful_or_already_tracked(self):
        pipeline = self._pipeline()
        self.assertEqual({}, pipeline.backfill_prior_runs(_Element(status=JOB_PENDING)))
        self.assertEqual({}, pipeline.backfill_prior_runs(_Element(status=JOB_RUNNING)))
        tracked = _Element(status=JOB_SUCCESS)
        process_runs.fail(tracked, 'transcribe', 'out of memory')
        self.assertEqual({}, pipeline.backfill_prior_runs(tracked))
        self.assertEqual(JOB_FAILURE, process_runs.line(tracked, 'transcribe').status)

    def test_a_setting_changed_after_the_backfill_makes_it_stale(self):
        pipeline = self._pipeline()
        item = _Element(status=JOB_SUCCESS)
        pipeline.backfill_prior_runs(item)
        item.prompt = 'another language'
        self.assertEqual(['transcribe'], _keys(pipeline.steps_to_run(item)))

    def test_a_launch_backfills_a_card_no_page_has_read(self):
        """2026-10-14 — the backfill only ran on a page read: a ▶ from the assistant or a
        scheduled action, on a card never displayed since, replayed everything. The launch
        (`begin_processing`, every app) backfills before RUNNING, while the element is still
        successful."""
        from wama.common.utils.process_control import begin_processing
        item = _Element(status=JOB_SUCCESS, task_id='', save=lambda: None)

        class _Model:
            # `concrete_fields` : le lanceur les lit (motif d'échec effacé, 2026-12-16).
            _meta = mock.Mock(label_lower='demo.element', concrete_fields=[])

            class objects:
                @staticmethod
                def select_for_update():
                    return mock.Mock(get=lambda pk: item)

        with mock.patch.dict(APP_PIPELINES, {'demo_pipeline': self._pipeline()}):
            obj, err = begin_processing(_Model, item.pk)
        self.assertIsNone(err)
        self.assertEqual('RUNNING', obj.status)
        self.assertEqual(JOB_SUCCESS, process_runs.line(item, 'transcribe').status)
        self.assertEqual({'backfilled': True}, process_runs.line(item, 'transcribe').output_summary)


class WhatTheCardShowsTest(TestCase):
    """P5 — the card shows its processes and ONE state, read through the adapter
    (`shown_state`), never `item.status` alone: a stale render under a « successful » element
    is what the lines know and the element does not."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('plan', label='Partition', watched=('prompt',),
                        applies=lambda item, model_key: model_key == 'writes-scores'),
            ProcessSpec('render', label='Rendu', depends_on=('plan',), watched=('duration',)),
        ), label='Demo')

    def _played(self, item, key, output=''):
        spec = self.pipeline.spec(key)
        process_runs.start(item, key, settings_snapshot=self.pipeline.snapshot(spec, item),
                           model_key='family:m')
        process_runs.succeed(item, key, output_ref=output, output_summary={'label': key + '.out'})

    def test_an_element_in_flight_is_shown_as_the_element_says(self):
        item = _Element(status=JOB_RUNNING)
        self.assertEqual(JOB_RUNNING, self.pipeline.shown_state(item))
        item.status = 'AWAITING_RESOURCES'
        self.assertEqual('AWAITING_RESOURCES', self.pipeline.shown_state(item))

    def test_without_any_line_the_element_alone_is_shown(self):
        item = _Element(status=JOB_PENDING)
        self.assertEqual(JOB_PENDING, self.pipeline.shown_state(item))
        # Since 2026-11-07 every step is shown (Fabien: « toujours afficher toutes les étapes »):
        # the model unknown, the plan — which applies to one model only — is there, « sans
        # objet », and only the render can be launched.
        rows = {r['key']: r['state'] for r in self.pipeline.card_rows(item)}
        self.assertEqual({'plan': 'na', 'render': 'active'}, rows)

    def _changed(self, item, **values):
        """The settings of `item` moved after its steps were played."""
        item.__dict__.update(values)
        self.pipeline.refresh(item)
        return {r['key']: r for r in self.pipeline.card_rows(item)}

    def test_a_stale_step_says_which_setting_changed_and_from_what(self):
        """2026-12-27, Fabien : « indiquer les anciens réglages appliqués à un sous-process périmé […] un petit texte
        minimaliste au bon endroit ». Who and when come from the history alone : without it, nothing is invented."""
        from django.template.loader import render_to_string
        item = _Element(status=JOB_SUCCESS)
        self._played(item, 'plan')
        self._played(item, 'render')
        schema = {'prompt': {'name': 'prompt', 'label': 'Consigne'}, 'duration': {'name': 'duration', 'label': 'Durée'}}
        with mock.patch('wama.common.services.setting_changes._schema', return_value=schema):
            self.assertEqual({'plan': {}, 'render': {}},
                             {r['key']: r['why'] or {} for r in self.pipeline.card_rows(item)}, 'nothing is stale')
            rows = self._changed(item, duration=45)
            self.assertEqual({}, rows['plan']['why'] or {})
            self.assertEqual(('Durée : 30 → 45', ''), (rows['render']['why']['short'], rows['render']['why']['detail']))
            html = render_to_string('common/_card_processes.html', {'processes': list(rows.values()), 'card_id': 7})
            self.assertIn('>Durée : 30 → 45</small>', html)
            rows = self._changed(item, duration=30, prompt='a loud piano')
            self.assertIn('Consigne', rows['plan']['why']['short'])
            self.assertEqual('à cause de « Partition »', rows['render']['why']['short'])
            # The step above is turned off : it accuses nobody any more, and its ABSENCE is what is said.
            item.duration = 30
            with mock.patch.object(AppPipeline, 'still_counts', lambda self, spec, *a, **k: spec.key != 'plan'):
                rows = {r['key']: r for r in self.pipeline.card_rows(item)}
            self.assertEqual('« Partition » n’en fait plus partie', rows['render']['why']['short'])

    def test_a_setting_without_effect_is_said_only_when_it_is_the_one_cause(self):
        """2026-12-27, a voice seed on a card that speaks from a file : the ⚙ hides it, the step went stale and was mute."""
        from wama.common.services.setting_changes import causes_of
        item = _Element(status=JOB_SUCCESS)
        item.__dict__['text_content'] = ''
        schema = {'seed': {'name': 'seed', 'label': 'Graine', 'show_if': 'text_content'},
                  'duration': {'name': 'duration', 'label': 'Durée'}}
        said = lambda taken, now: [c['name'] for c in causes_of(item, taken, now, schema=schema)]
        self.assertEqual(['seed'], said({'seed': 1, 'duration': 30}, {'seed': 2, 'duration': 30}))
        self.assertEqual(['duration'], said({'seed': 1, 'duration': 30}, {'seed': 2, 'duration': 45}))

    def test_a_page_reads_the_changes_of_its_cards_once_and_only_when_a_step_is_stale(self):
        from wama.common.services import setting_changes
        cards = [_Element(status=JOB_SUCCESS) for _ in range(3)]
        for rank, card in enumerate(cards):
            card.pk = card.id = 9000 + rank
            self._played(card, 'render')
        schema = {'duration': {'name': 'duration', 'label': 'Durée'}}
        with mock.patch.object(setting_changes, '_schema', return_value=schema), \
                mock.patch.object(setting_changes, '_changes_by_item', return_value={}) as read:
            setting_changes.preload(cards)
            for card in cards:
                self.pipeline.card_rows(card)
            self.assertEqual(0, read.call_count)
            for card in cards:
                self._changed(card, duration=45)
            self.assertEqual(1, read.call_count)

    def test_a_setting_back_to_its_launch_value_makes_its_step_up_to_date_again(self):
        """2026-12-27 : by hand or by Ctrl+Z, the result on the card IS the one of these settings."""
        item = _Element(status=JOB_SUCCESS)
        self._played(item, 'plan')
        self._played(item, 'render')
        self.assertEqual(JOB_STALE, self._changed(item, prompt='a loud piano', duration=45)['render']['status'])
        item.prompt = 'a calm piano'
        self.assertEqual({'plan'}, self.pipeline.settle_back(item), 'the render still has another duration')
        item.duration, item.status = 30, JOB_RUNNING
        self.assertEqual(set(), self.pipeline.settle_back(item), 'not while the card runs')
        item.status = JOB_SUCCESS
        with mock.patch('wama.common.services.card_history.edited_fields', return_value={'duration'}):
            self.assertEqual(set(), self.pipeline.settle_back(item), 'a file rewritten in place keeps its path')
        self.assertEqual({'render'}, self.pipeline.settle_back(item))
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_SUCCESS},
                         {r['key']: r['status'] for r in self.pipeline.card_rows(item)})

    def test_each_row_says_what_its_process_watches_for_its_own_gear(self):
        """⚙ par process (P5) : the gear of a row shows the settings the process WATCHES — read
        from the declaration, never a list written in a template."""
        item = _Element(status=JOB_SUCCESS)
        self._played(item, 'plan')
        self._played(item, 'render')
        rows = {r['key']: r['watched'] for r in self.pipeline.card_rows(item)}
        self.assertEqual({'plan': ['prompt'], 'render': ['duration']}, rows)

    def test_a_useless_step_leaves_the_flow_and_folds_at_the_end_of_the_strip(self):
        """2026-11-08, Fabien précise sa décision du 07/11 : « une étape inutile n'a pas lieu
        d'apparaître et il faut gérer ça dynamiquement en fonction des entrées/modèles ». Useless =
        no object because of the ELEMENT (or the designated model), nothing produced : out of the
        columns, folded in « + n sans objet ». Counter-proofs : a step the user switched off stays
        in the flow (he switches it back on) ; the same useless step that already HAS a line stays
        too (its result exists)."""
        from django.template.loader import render_to_string
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('cover', label='Lecture du cover', degree='optional',
                        applies=lambda item, model_key: bool(getattr(item, 'audio', ''))),
            ProcessSpec('render', label='Rendu', depends_on=('cover',)),
            ProcessSpec('summary', label='Résumé', depends_on=('render',), degree='optional',
                        toggle='wants_summary'),
        ), label='Demo')
        item = _Element(status=JOB_PENDING, audio='', wants_summary=False)
        rows = pipeline.card_rows(item)
        self.assertEqual([('render', False, 0), ('summary', False, 1), ('cover', True, None)],
                         [(r['key'], r['hidden'], r['column']) for r in rows],
                         'the columns count only what is shown ; the folded one comes last')
        html = render_to_string('common/_card_processes.html', {'processes': rows, 'card_id': 7})
        flow, folded = html.split('data-processes-folded')
        self.assertNotIn('data-process="cover"', flow)
        self.assertIn('data-process="summary"', flow, 'switched off by the user : still shown')
        self.assertIn('+ 1 sans objet', folded)
        self.assertIn('data-process="cover"', folded)
        process_runs.start(item, 'cover')
        process_runs.succeed(item, 'cover')
        self.assertFalse(next(r for r in pipeline.card_rows(item) if r['key'] == 'cover')['hidden'],
                         'a step that produced something is never folded')

    def test_the_settings_of_a_step_the_element_excludes_leave_the_card(self):
        """2026-11-17, Fabien : « une card de piste séparée propose encore la séparation et la
        fusion alors qu'elle n'a plus qu'une piste […] on retire les réglages qui sont impossibles
        pour elle ». A step the ELEMENT excludes gives its settings and its switch away
        (`inapplicable_settings`) — read from the strip rows the card already carries, or judged
        here ; its folded line has neither checkbox nor gear ; the card's gear names them
        (`card_gear` → `data-inapplicable`). Only on a DERIVED card, whose nature is fixed : the
        same exclusion on another card follows its CONTENT (an input not downloaded yet), which may
        change. Counter-proofs : that non-derived card keeps everything ; a setting another step
        still reads stays ; a step merely switched off keeps its settings."""
        from django.template.loader import render_to_string
        from wama.common.services.process_pipeline import inapplicable_settings
        from wama.common.utils.card_gear import gear_data
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('cover', label='Lecture du cover', degree='optional', toggle='wants_cover',
                        watched=('cover_model', 'shared'),
                        applies=lambda item, model_key: bool(getattr(item, 'audio', ''))),
            ProcessSpec('render', label='Rendu', watched=('shared',)),
        ), label='Demo')
        content = _Element(status=JOB_PENDING, audio='', wants_cover=True)
        self.assertEqual((), inapplicable_settings(content, pipeline=pipeline),
                         'not derived : the exclusion follows a content that may change')
        self.assertFalse(any(r['excluded'] for r in pipeline.card_rows(content)))
        bare = _Element(status=JOB_PENDING, audio='', wants_cover=True, derived_role='drums')
        self.assertEqual(('cover_model', 'wants_cover'), inapplicable_settings(bare, pipeline=pipeline))
        rows = pipeline.card_rows(bare)
        self.assertEqual(('cover_model', 'wants_cover'), inapplicable_settings(bare, rows),
                         'the same answer from the strip rows')
        html = render_to_string('common/_card_processes.html', {
            'processes': rows, 'card_id': 7, 'settings_url': '/demo/settings/7/'})
        folded = html.split('data-processes-folded')[1]
        self.assertNotIn('data-toggle-field="wants_cover"', folded, 'no switch for an excluded step')
        self.assertNotIn('data-process="cover" data-only', folded, 'no gear for an excluded step')
        bare.processes = rows
        params = [{'name': n, 'contexts': ['item']} for n in ('wants_cover', 'cover_model', 'shared')]
        self.assertEqual('cover_model wants_cover', gear_data(bare, params)['inapplicable'])
        with_audio = _Element(status=JOB_PENDING, audio='a.wav', wants_cover=False, derived_role='drums')
        self.assertEqual((), inapplicable_settings(with_audio, pipeline=pipeline),
                         'switched off is not excluded : its settings stay')
        with_audio.processes = pipeline.card_rows(with_audio)
        self.assertNotIn('inapplicable', gear_data(with_audio, params))

    def test_the_panel_reads_what_no_step_reads_and_the_models_the_steps_kept(self):
        """2026-11-23 (Fabien : the panel lists every setting of the schema ; « auto:text-to-music
        […] n'est pas le modèle mais la tâche. Il faut peut-être donner les 2 infos »).
        `unread_settings` : the settings only steps that do NOT take place read — switched off or
        without object —, wider than `inapplicable_settings` (a switched-off step keeps its settings
        in the gear ; the panel does not show them). `employed_models` : the models the lines of
        the steps reading a selector kept, in graph order, an « auto » line naming none."""
        from wama.common.services.process_pipeline import employed_models, unread_settings
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('cover', label='Lecture du cover', degree='optional', toggle='wants_cover',
                        watched=('cover_model', 'shared')),
            ProcessSpec('plan', label='Partition', watched=('model',)),
            ProcessSpec('render', label='Rendu', depends_on=('plan',), watched=('model', 'shared')),
        ), label='Demo')
        item = _Element(status=JOB_PENDING, wants_cover=False)
        self.assertEqual(('cover_model', 'wants_cover'), unread_settings(item, pipeline=pipeline),
                         '`shared` is still read by the render')
        item.wants_cover = True
        self.assertEqual((), unread_settings(item, pipeline=pipeline))
        self.assertEqual([], employed_models(item, 'model', pipeline=pipeline), 'nothing ran yet')
        for key, model in (('cover', 'lab:listener'), ('plan', 'auto'), ('render', 'lab:player')):
            process_runs.start(item, key, model_key=model)
            process_runs.succeed(item, key)
        self.assertEqual(['lab:player'], employed_models(item, 'model', pipeline=pipeline),
                         'an « auto » line names no model ; the cover does not read this selector')
        self.assertEqual(['lab:listener'], employed_models(item, 'cover_model', pipeline=pipeline))
        self.assertEqual(['lab:listener', 'lab:player'], employed_models(item, 'shared', pipeline=pipeline),
                         'graph order')

    def test_the_line_keeps_what_was_applied_where_the_card_leaves_it_to_the_model(self):
        """2026-12-04 : « empty » stays on the card ; the LINE keeps the value — what the glue says it
        passed, else what the catalogue says of the employed model. Measured on EVERY declared step of
        every app, on the settings whose empty value is a choice (`EMPTY_IS_NONE_TYPES`)."""
        from wama.common.services.process_pipeline import (APP_PIPELINES, app_pipeline, applied_settings,
                                                           employed_settings)
        from wama.common.utils.param_schema import (EMPTY_IS_NONE_TYPES, _pget, cap_bindings,
                                                    declared_param_schemas)
        caps = {'recommended_temperature': 0.7, 'recommended_top_p': 0.9, 'recommended_steps': 12,
                'recommended_guidance': 4.5}
        expected = {'temperature': 0.7, 'top_p': 0.9, 'steps': 12, 'guidance_scale': 4.5}
        app_pipeline('')                                    # loads the declarations
        measured = set()
        for app, pipeline in APP_PIPELINES.items():
            params = {_pget(p, 'name'): p
                      for s in ((declared_param_schemas(app) or {}).get('schemas') or {}).values() for p in s}
            for spec in pipeline.ordered():
                names = [n for n in pipeline.watched_of(spec)
                         if n in params and _pget(params[n], 'type') in EMPTY_IS_NONE_TYPES]
                selectors = {cf['field'] for n in names for cf in cap_bindings(params[n])}
                if not names:
                    continue
                with self.subTest(app=app, step=spec.key), mock.patch(
                        'wama.common.utils.model_capabilities.catalog_capabilities', return_value=caps):
                    blank = SimpleNamespace(**{n: None for n in names}, **{f: 'auto' for f in selectors})
                    said = {n: 5 for n in names if _pget(params[n], 'type') == 'seed'}
                    found = applied_settings(spec, blank, pipeline, ['lab:any'], said)
                    own = {n: next(v for k, v in expected.items() if n.endswith(k))
                           for n in names if n not in said}
                    # Two selectors, both « auto » : nothing tells whose model this is, nothing is said.
                    self.assertEqual({**(own if len(selectors) == 1 else {}), **said}, found)
                    self.assertEqual(said, applied_settings(spec, blank, pipeline, ['auto'], said),
                                     'no employed model, no value')
                    chosen = SimpleNamespace(**{n: 0 for n in names}, **{f: 'auto' for f in selectors})
                    self.assertEqual({}, applied_settings(spec, chosen, pipeline, ['lab:any'], said),
                                     'a set value stays on the card alone')
                    measured.add(app)
        self.assertGreaterEqual(len(measured), 6)

        pipeline = AppPipeline('demo_pipeline', (ProcessSpec('plan', label='Plan'),
                                                 ProcessSpec('render', label='Rendu', depends_on=('plan',))),
                               label='Demo')
        item = _Element(status=JOB_PENDING)
        self.assertEqual({}, employed_settings(item, pipeline=pipeline), 'nothing ran yet')
        for key, value in (('plan', 1), ('render', 2)):
            process_runs.start(item, key)
            process_runs.succeed(item, key, output_summary={process_runs.EMPLOYED_KEY: {'seed': value}})
        self.assertEqual({'seed': 2}, employed_settings(item, pipeline=pipeline), 'the last step in the graph')
        process_runs.start(item, 'render')
        self.assertEqual({'seed': 1}, employed_settings(item, pipeline=pipeline),
                         'a new launch forgets what the previous one applied')

    def test_a_step_employs_the_cards_model_when_it_watches_its_selector(self):
        """2026-12-01 (card #176 : the CARD's model on every line, levelling included). A step
        employs the card's model when it declares so (`card_model`) or watches the model selector
        — the `engine` field of the app's detail spec, the very read of `employed_models` ; an app
        without a declared selector keeps the rule before (every step). Measured on every real
        pipeline : a pipeline with a selector has at least one step that reads it."""
        from wama.common.services.process_pipeline import APP_PIPELINES, _load_declarations
        from wama.common.utils.detail_registry import DetailRegistry
        _load_declarations()
        for app, pipeline in APP_PIPELINES.items():
            field = ((DetailRegistry.get(app) or {}).get('spec') or {}).get('engine')
            for spec in pipeline.specs:
                expected = (spec.card_model or not isinstance(field, str)
                            or field in pipeline.watched_of(spec))
                self.assertEqual(expected, pipeline.employs_card_model(spec), f'{app}.{spec.key}')
            if isinstance(field, str):
                self.assertTrue(any(pipeline.employs_card_model(s) for s in pipeline.specs),
                                f'{app} : no step employs the model its card selects')
        selector = {'spec': {'engine': 'model'}}
        pipeline = AppPipeline('demo', (ProcessSpec('level'), ProcessSpec('read', watched=('model',)),
                                        ProcessSpec('speak', card_model=True)), label='Demo')
        with mock.patch('wama.common.utils.detail_registry.DetailRegistry.get', return_value=selector):
            self.assertEqual([False, True, True], [pipeline.employs_card_model(s) for s in pipeline.specs])
        with mock.patch('wama.common.utils.detail_registry.DetailRegistry.get', return_value=None):
            self.assertTrue(pipeline.employs_card_model(pipeline.specs[0]), 'no selector : the rule before')

    def test_a_switch_toward_steps_the_card_excludes_leaves_it_too(self):
        """2026-11-18, Fabien : « la refusion n'est à proposer que sur la card qui permet la
        refusion. Pas les cards de stems ». The switch that makes a step READ the output of its
        upstreams (`upstream_switch`) has no object when those upstreams are all excluded by the
        element — even though its own step reads it. Counter-proof : on the origin it stays."""
        from wama.common.services.process_pipeline import inapplicable_settings
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('mix', label='Refusion', degree='optional', toggle='wants_mix',
                        applies=lambda item, model_key: not getattr(item, 'derived_role', '')),
            ProcessSpec('render', label='Rendu', depends_on=('mix',), watched=('from_mix',),
                        upstream_switch='from_mix', switched_types=('audio',)),
        ), label='Demo')
        types = {'mix': 'audio'}
        patcher = mock.patch.object(AppPipeline, 'output_type',
                                    lambda self, spec: types.get(spec.key, ''))
        patcher.start()
        self.addCleanup(patcher.stop)
        stem = _Element(status=JOB_PENDING, wants_mix=True, from_mix=True, derived_role='drums')
        self.assertEqual(('wants_mix', 'from_mix'), inapplicable_settings(stem, pipeline=pipeline))
        self.assertIn('from_mix', inapplicable_settings(stem, pipeline.card_rows(stem), pipeline=pipeline),
                      'the same answer from the strip rows')
        origin = _Element(status=JOB_PENDING, wants_mix=True, from_mix=True, derived_role='')
        self.assertEqual((), inapplicable_settings(origin, pipeline=pipeline))

    def test_the_strip_names_the_model_each_step_used(self):
        """2026-11-17, Fabien : « je vois seulement Moteur / Modèle auto:text-to-music […] je devrais
        connaître le modèle utilisé par chaque sous-process ». A step that ran says the model it
        USED, by its catalogue name (`card_chips.catalog_name`), next to its name ; its key stays
        on hover. Counter-proofs : a step not run yet names none ; a key the catalogue does not
        know is shown as is, never dropped."""
        from unittest import mock
        from django.template.loader import render_to_string
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('separate', label='Pistes séparées'),
            ProcessSpec('render', label='Rendu', depends_on=('separate',)),
        ), label='Demo')
        item = _Element(status=JOB_PENDING)
        process_runs.start(item, 'separate', model_key='demucs:htdemucs_6s')
        process_runs.succeed(item, 'separate')
        names = {'demucs:htdemucs_6s': 'Demucs v4 — 6 stems'}
        with mock.patch('wama.common.utils.card_chips.catalog_name',
                        side_effect=lambda key: names.get(key, '')):
            rows = {r['key']: r for r in pipeline.card_rows(item)}
            self.assertEqual(('Demucs v4 — 6 stems', ''),
                             (rows['separate']['model_name'], rows['render']['model_name']))
            html = render_to_string('common/_card_processes.html', {'processes': list(rows.values())})
            self.assertRegex(html, r'data-model="demucs:htdemucs_6s"[^>]*>· Demucs v4 — 6 stems<')
            names.clear()
            rows = {r['key']: r for r in pipeline.card_rows(item)}
            self.assertEqual('demucs:htdemucs_6s', rows['separate']['model_name'])

    def test_the_gear_of_a_step_also_shows_what_it_writes_without_staling_it(self):
        """2026-11-08, Fabien : « la modale d'écrire les paroles devrait contenir le champ paroles et
        le bouton de génération ». What a step WRITES (`ProcessSpec.writes`) joins its gear — on the
        card (`settings` → `data-only`) and on the Studio node (`step_settings`) — but not what it
        watches : changing the lyrics does not stale the step that wrote them (counter-proof)."""
        from django.template.loader import render_to_string
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('write', label='Paroles écrites', watched=('prompt',), writes=('lyrics',)),
            ProcessSpec('render', label='Rendu', depends_on=('write',), watched=('duration',)),
        ), label='Demo')
        self.assertEqual(('prompt', 'lyrics'), pipeline.step_settings(pipeline.spec('write')))
        self.assertNotIn('lyrics', pipeline.watched_of(pipeline.spec('write')))
        item = _Element(status=JOB_PENDING, prompt='la mer', lyrics='')
        rows = {r['key']: r for r in pipeline.card_rows(item)}
        self.assertEqual(['prompt', 'lyrics'], rows['write']['settings'])
        self.assertEqual(['duration'], rows['render']['settings'], 'nothing written : the watched ones')
        html = render_to_string('common/_card_processes.html', {'processes': list(rows.values()),
                                                                'card_id': 7})
        self.assertRegex(html, r'data-process="write" data-only="prompt,lyrics"')
        self.assertIn('lyrics', [p for p in pipeline.graph()['nodes']
                                 if p['id'] == 'write'][0]['process']['writes'])

    def test_the_scope_of_a_step_gear_holds_its_switch_but_a_switch_alone_makes_no_gear(self):
        """2026-12-20 : the gear of a step is scoped to its settings AND its switch (`gear_settings`
        → `data-only`) — every other command is carried, not shown (`carried_names`). A step whose
        only setting is its switch gets no gear : the band already holds its checkbox."""
        from django.template.loader import render_to_string
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('render', label='Rendu', watched=('duration',)),
            ProcessSpec('summary', label='Résumé', depends_on=('render',), degree='optional',
                        toggle='wants_summary', watched=('summary_type',)),
            ProcessSpec('level', label='Niveau', depends_on=('render',), degree='optional',
                        toggle='wants_level'),
        ), label='Demo')
        self.assertEqual(('summary_type', 'wants_summary'), pipeline.gear_settings(pipeline.spec('summary')))
        self.assertEqual(('duration',), pipeline.gear_settings(pipeline.spec('render')))
        item = _Element(status=JOB_PENDING, wants_summary=True, wants_level=True)
        rows = list(pipeline.card_rows(item))
        html = render_to_string('common/_card_processes.html', {'processes': rows, 'card_id': 7})
        self.assertRegex(html, r'data-process="summary" data-only="summary_type,wants_summary"')
        self.assertNotRegex(html, r'data-process="level" data-only=', 'a switch alone : no gear')

    # ── the switch of an optional process (3.2) and non-file outputs ───────────────────────────
    def _with_an_option(self):
        return AppPipeline('demo_pipeline', (
            ProcessSpec('render', label='Rendu', watched=('duration',)),
            ProcessSpec('summary', label='Résumé', depends_on=('render',), degree='optional',
                        toggle='wants_summary'),
        ), label='Demo')

    def test_a_required_process_may_carry_a_switch_and_stays_required_when_on(self):
        """2026-11-07 (Fabien: « rendu facultatif »): a REQUIRED process may carry a switch —
        required when on (its failure fails the card), ignored off. Declared `optional`, a failed
        render would have left the card « to be completed » instead of saying it failed."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('render', label='Rendu', toggle='wants_it'),), label='Demo')
        item = _Element(status=JOB_PENDING, wants_it=True)
        process_runs.start(item, 'render')
        process_runs.fail(item, 'render', 'out of memory')
        self.assertEqual(JOB_FAILURE, pipeline.card_state(item))
        item.wants_it = False
        self.assertEqual([], _keys(pipeline.applicable(item)))
        self.assertEqual('off', pipeline.card_rows(item)[0]['state'])

    def test_what_the_model_imposes_needs_a_switch_to_impose(self):
        with self.assertRaises(ValueError) as refused:
            AppPipeline('demo_pipeline', (ProcessSpec('score', degree='optional',
                                                      required_by='follows_a_score'),), label='Demo')
        self.assertIn('required_by', str(refused.exception))

    # ── a step another step IMPOSES when switched on (`required_by_steps`, 2026-11-18) ──────────
    def _with_an_imposed_step(self):
        """The transcriber's shape: the cleaning never hears unprepared input, so switching it on
        imposes the preparation — whose OWN switch stays the user's."""
        return AppPipeline('demo_pipeline', (
            ProcessSpec('prepare', label='Préparation', degree='optional', toggle='wants_prepare',
                        required_by_steps=('clean',)),
            ProcessSpec('clean', label='Nettoyage', depends_on=('prepare',), degree='optional',
                        toggle='wants_clean'),
            ProcessSpec('render', label='Rendu', depends_on=('prepare', 'clean')),
        ), label='Demo')

    def test_a_step_another_step_imposes_takes_place_whatever_its_switch_and_says_why(self):
        """2026-11-18 (Fabien, on the transcriber's leveling : « il a un toggle, mais il est dans
        l'accordéon […] on aligne ») : the rule « the denoising levels first » lived in the
        `applies` of the leveling, which then judged a choice of the user — its switch was not
        declared, and switched off it was said « sans objet ». Declared, the switch is the step's ;
        the imposing step checks and locks it, and the strip says by which step."""
        from django.template.loader import render_to_string
        pipeline = self._with_an_imposed_step()
        item = _Element(status=JOB_PENDING, wants_prepare=False, wants_clean=True)
        self.assertEqual(['prepare', 'clean', 'render'], _keys(pipeline.applicable(item)))
        prepare = {r['key']: r for r in pipeline.card_rows(item)}['prepare']
        self.assertEqual(('active', True, True, "Imposée par l'étape « Nettoyage »"),
                         (prepare['state'], prepare['enabled'], prepare['imposed'],
                          prepare['imposed_by']))
        html = render_to_string('common/_card_processes.html', {
            'processes': pipeline.card_rows(item), 'card_id': 7, 'settings_url': '/demo/settings/7/'})
        self.assertRegex(html, r'data-toggle-field="wants_prepare"[^>]*checked disabled '
                               r'title="« Préparation » — Imposée par l&#x27;étape « Nettoyage »"')
        item.wants_clean = False
        self.assertEqual(['render'], _keys(pipeline.applicable(item)))
        prepare = {r['key']: r for r in pipeline.card_rows(item)}['prepare']
        self.assertEqual(('off', False, ''), (prepare['state'], prepare['imposed'], prepare['imposed_by']),
                         'its own switch, unchecked : « off », never « sans objet »')
        item.wants_prepare = True
        self.assertEqual(['prepare', 'render'], _keys(pipeline.applicable(item)),
                         'the user switches it on alone')

    def test_a_step_imposed_in_part_of_a_trial_plan_is_played_by_the_variations(self):
        """2026-12-26 (several values of a pre-processing switch, « with AND without »): the step
        another one imposes takes place only in the variations where that one is switched on. Played
        by the source, its output would be LENT to the variations « without » — so it varies with
        the imposing switch, unless its own switch already turns it on everywhere."""
        from wama.common.services.batch_plan import variation_steps
        pipeline = self._with_an_imposed_step()
        item = _Element(status=JOB_PENDING, wants_prepare=False, wants_clean=[True, False])
        with mock.patch('wama.common.utils.derived_cards.several_settings',
                        return_value={'wants_clean': [True, False]}):
            self.assertEqual({'prepare', 'clean', 'render'}, variation_steps(pipeline, item))
            item.wants_prepare = True
            self.assertEqual({'clean', 'render'}, variation_steps(pipeline, item),
                             'switched on by itself: common upstream, played once by the source')
        with mock.patch('wama.common.utils.derived_cards.several_settings', return_value={}):
            self.assertEqual(set(), variation_steps(pipeline, item), 'no list held: no trial plan')

    def test_two_combinations_that_do_the_same_make_one_variation(self):
        """2026-12-26: the trial plan is the PRODUCT of the lists, read through the rules of the
        pipeline (`derived_cards.effective_combination`) — a switch is worth what its step will do
        (imposed: on), a setting only switched-off steps read distinguishes nothing. Two variations
        doing the same would count twice in the best version."""
        from wama.common.utils import derived_cards as d
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('prepare', label='Préparation', degree='optional', toggle='wants_prepare',
                        required_by_steps=('clean',)),
            ProcessSpec('clean', label='Nettoyage', depends_on=('prepare',), degree='optional',
                        toggle='wants_clean', watched=('cleaner',)),
            ProcessSpec('render', label='Rendu', depends_on=('prepare', 'clean')),
        ), label='Demo')
        schema = [{'name': 'wants_prepare', 'type': 'toggle', 'several': True},
                  {'name': 'wants_clean', 'type': 'toggle', 'several': True},
                  {'name': 'cleaner', 'type': 'select', 'several': True}]
        source = _Element(status=JOB_PENDING, wants_prepare=[True, False],
                          wants_clean=[True, False], cleaner=['a', 'b'])
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=pipeline):
            self.assertEqual(
                ({'wants_prepare': True, 'wants_clean': True, 'cleaner': 'b'}, set()),
                d.effective_combination(source, {'wants_prepare': False, 'wants_clean': True,
                                                 'cleaner': 'b'}, None, {'cleaner': 'a'}))
            parts = d.variation_parts(source, schema)
        self.assertEqual(
            [{'wants_prepare': True, 'wants_clean': True, 'cleaner': 'a'},
             {'wants_prepare': True, 'wants_clean': True, 'cleaner': 'b'},
             {'wants_prepare': True, 'wants_clean': False, 'cleaner': 'a'},
             {'wants_prepare': False, 'wants_clean': False, 'cleaner': 'a'}],
            [values for _role, values in parts])
        self.assertEqual('variation:&wants_prepare=True&wants_clean=False', parts[2][0],
                         'a setting nothing reads is not said by the role')
        self.assertEqual([True, False], [source.wants_prepare, source.wants_clean][0],
                         'the source keeps its lists: the combinations are judged on a copy')
        # Counter-proof: without the rules of a pipeline, the whole product.
        with mock.patch('wama.common.services.process_pipeline.pipeline_of', return_value=None):
            self.assertEqual(8, len(d.variation_parts(source, schema)))

    def test_what_a_step_imposes_is_declared_on_the_graph_and_read_back(self):
        """Exported to the `pipeline` manifest and read back by the generator's reader
        (`pipeline_decl.process_specs`) : a regenerated twin imposes the same step."""
        from wama.common.manifests.codegen.pipeline_decl import process_specs
        graph = self._with_an_imposed_step().graph()
        declared = {n['id']: n['process'].get('required_by_steps') for n in graph['nodes']}
        self.assertEqual({'prepare': ['clean'], 'clean': None, 'render': None}, declared)
        self.assertEqual({'prepare': ['clean'], 'clean': [], 'render': []},
                         {s['key']: s['required_by_steps'] for s in process_specs({'body': graph})})

    def test_a_step_imposed_by_steps_is_refused_without_switches_or_downstream_imposers(self):
        cases = {
            'no switch to impose': (
                ProcessSpec('prepare', degree='optional', required_by_steps=('clean',)),
                ProcessSpec('clean', depends_on=('prepare',), degree='optional', toggle='c')),
            'an imposer without switch': (
                ProcessSpec('prepare', degree='optional', toggle='p', required_by_steps=('clean',)),
                ProcessSpec('clean', depends_on=('prepare',))),
            'an imposer that does not read it': (
                ProcessSpec('prepare', degree='optional', toggle='p', required_by_steps=('clean',)),
                ProcessSpec('clean', degree='optional', toggle='c')),
            'an unknown imposer': (
                ProcessSpec('prepare', degree='optional', toggle='p', required_by_steps=('nowhere',)),),
        }
        for name, specs in cases.items():
            with self.subTest(name), self.assertRaisesMessage(ValueError, 'required_by_steps'):
                AppPipeline('demo_pipeline', specs, label='Demo')

    def test_a_step_imposes_only_what_it_reads_and_starves_with_it(self):
        """2026-11-18, Fabien : « le cover peut se faire à partir de l'audio d'entrée ou de la
        refusion […] si on utilise l'audio d'entrée la refusion n'est pas imposée ». The read
        switch of the render (`upstream_switch`) routes its AUDIO only (`switched_types`) : off,
        it still reads its score ; it imposes the remix only while it reads it ; and the remix
        starved of its stems starves it — never the card's input in silence."""
        from wama.common.catalog.function_catalog import PortSpec
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('split', label='Pistes', degree='optional', toggle='wants_split'),
            ProcessSpec('mix', label='Refusion', depends_on=('split',), degree='optional',
                        toggle='wants_mix', required_by_steps=('render',)),
            ProcessSpec('score', label='Partition', degree='optional', toggle='wants_score'),
            ProcessSpec('render', label='Rendu', depends_on=('mix', 'score'), toggle='wants_render',
                        upstream_switch='from_mix', switched_types=('audio',)),
        ), label='Demo')
        types = {'split': 'audio', 'mix': 'audio', 'score': 'score'}
        inputs = {'mix': [PortSpec('stems', 'audio', cardinality='many')]}
        for name, fake in (('output_type', lambda self, spec: types.get(spec.key, '')),
                           ('_ports', lambda self, spec: (inputs.get(spec.key, []), []))):
            patcher = mock.patch.object(AppPipeline, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)
        item = _Element(status=JOB_PENDING, wants_split=True, wants_mix=False, wants_score=True,
                        wants_render=True, from_mix=False)
        render, mix = pipeline.spec('render'), pipeline.spec('mix')
        self.assertEqual(('score',), pipeline.read_upstreams(render, item),
                         'the input audio : the score is still read')
        self.assertIsNone(pipeline.imposing_step(mix, item), 'the input audio imposes nothing')
        self.assertEqual(('from_mix',), pipeline.reading_switches(render, 'mix'),
                         'what the page must see checked before it locks the remix')
        self.assertEqual((), pipeline.reading_switches(render, 'score'), 'always read')
        item.from_mix = True
        self.assertEqual(('mix', 'score'), pipeline.read_upstreams(render, item))
        self.assertEqual('render', pipeline.imposing_step(mix, item).key)
        self.assertFalse(pipeline.starved(render, item))
        item.wants_split = False                 # no stems : the remix is starved, the render too
        self.assertTrue(pipeline.starved(mix, item))
        self.assertTrue(pipeline.starved(render, item), 'never the card input in silence')
        item.from_mix = False
        self.assertFalse(pipeline.starved(render, item), 'the input audio needs no stems')

    def test_switched_types_need_a_read_switch(self):
        with self.assertRaisesMessage(ValueError, 'switched_types'):
            AppPipeline('demo_pipeline', (ProcessSpec('render', switched_types=('audio',)),),
                        label='Demo')

    def test_an_option_switched_off_does_not_take_place_and_no_longer_weighs_on_the_card(self):
        """Rule 4.4: « les optional désactivés sont ignorés ». A failed summary keeps the card
        « to be completed » ; switching the summary OFF makes the card successful again, and the
        row stays in the strip — unchecked — so that it can be switched back on."""
        pipeline = self._with_an_option()
        item = _Element(status=JOB_SUCCESS, wants_summary=True)
        process_runs.start(item, 'render', settings_snapshot=pipeline.snapshot(pipeline.spec('render'), item))
        process_runs.succeed(item, 'render')
        process_runs.start(item, 'summary')
        process_runs.fail(item, 'summary', 'model down')
        self.assertEqual(['render', 'summary'], _keys(pipeline.applicable(item)))
        self.assertEqual(JOB_PENDING, pipeline.card_state(item))
        item.wants_summary = False
        self.assertEqual(['render'], _keys(pipeline.applicable(item)))
        self.assertEqual(JOB_SUCCESS, pipeline.card_state(item))
        self.assertEqual(JOB_SUCCESS, pipeline.shown_state(item))
        rows = {r['key']: (r['toggle'], r['enabled']) for r in pipeline.card_rows(item)}
        self.assertEqual({'render': ('', True), 'summary': ('wants_summary', False)}, rows)

    def test_the_strip_gives_an_option_its_checkbox_and_dims_it_when_off(self):
        from django.template.loader import render_to_string
        pipeline = self._with_an_option()
        item = _Element(status=JOB_SUCCESS, wants_summary=False)
        for key in ('render', 'summary'):
            process_runs.start(item, key)
            process_runs.succeed(item, key)
        html = render_to_string('common/_card_processes.html', {
            'processes': pipeline.card_rows(item), 'card_id': 7, 'settings_url': '/demo/settings/7/'})
        self.assertRegex(html, r'wcv3-proc--off"[^>]*data-process="summary"')
        self.assertRegex(html, r'wcv3-proc-toggle"[^>]*data-toggle-field="wants_summary"'
                               r'[^>]*data-settings-url="/demo/settings/7/"')
        self.assertNotRegex(html, r'wcv3-proc-toggle"[^>]*\bchecked\b')
        self.assertNotRegex(html, r'wcv3-proc-run"[^>]*data-process="summary"',
                            'a process switched off has no ▶')
        self.assertRegex(html, r'wcv3-proc-run"[^>]*data-process="render"')

    # ── branches: the strip lays the graph out as the studio does (one column per depth) ───────
    def _branching(self):
        """The composer's shape: two roots, one of them a side output, and two processes that
        read the render. `full` is declared AFTER `render`: the strip still puts it beside the
        other root."""
        return AppPipeline('demo_pipeline', (
            ProcessSpec('score', label='Partition'),
            ProcessSpec('render', label='Rendu', depends_on=('score',)),
            ProcessSpec('full', label='Partition complète'),
            ProcessSpec('output', label='Sortie', depends_on=('render',)),
            ProcessSpec('render_score', label='Partition de sortie', depends_on=('render',)),
        ), label='Demo')

    def test_processes_of_the_same_depth_share_a_column_and_a_side_output_says_so(self):
        pipeline = self._branching()
        item = _Element(status=JOB_SUCCESS)
        for key in ('score', 'render', 'full', 'output', 'render_score'):
            process_runs.start(item, key)
            process_runs.succeed(item, key)
        rows = pipeline.card_rows(item)
        self.assertEqual([('score', 0), ('full', 0), ('render', 1), ('output', 2),
                          ('render_score', 2)], [(r['key'], r['column']) for r in rows])
        by_key = {r['key']: r for r in rows}
        self.assertEqual(['Rendu'], by_key['render_score']['after'])
        self.assertEqual([], by_key['full']['after'])
        self.assertEqual({'full'}, {r['key'] for r in rows if r['branch_end']},
                         'only a process that feeds nothing while a column follows is a side '
                         'output — the last column ends every chain')

        from django.template.loader import render_to_string
        html = render_to_string('common/_card_processes.html', {'processes': rows, 'card_id': 7})
        self.assertEqual(3, html.count('class="wcv3-proc-col'))
        self.assertEqual(2, html.count('wcv3-proc-col--branches'))
        self.assertEqual(2, html.count('wcv3-proc-sep'), 'arrows go between columns only')
        self.assertRegex(html, r'data-process="full"[^>]*title="[^"]*branche')
        self.assertEqual(1, html.count('wcv3-proc-branch"'))

    def test_a_chain_without_branches_keeps_one_line(self):
        pipeline = self._with_an_option()
        item = _Element(status=JOB_SUCCESS, wants_summary=True)
        for key in ('render', 'summary'):
            process_runs.start(item, key)
            process_runs.succeed(item, key)
        from django.template.loader import render_to_string
        html = render_to_string('common/_card_processes.html',
                                {'processes': pipeline.card_rows(item), 'card_id': 7})
        self.assertNotIn('wcv3-proc-col--branches', html)
        self.assertNotIn('wcv3-proc-branch"', html)
        self.assertEqual(1, html.count('wcv3-proc-sep'))

    def test_under_auto_a_process_that_needs_no_model_shows_with_its_checkbox(self):
        """2026-10-26, Fabien : the composer's « Partition de sortie » was in the settings, not
        on the card. Under « auto » the model is unknown, so a never-played process whose taking
        place DEPENDS on the model (`applies`) stays hidden — nothing is guessed —, but one that
        declares no `applies` takes place whatever the draw : it shows, an optional one with its
        checkbox, so that it can be switched on from the card."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('score', label='Partition',
                        applies=lambda item, model_key: model_key == 'writes-scores'),
            ProcessSpec('render', label='Rendu', depends_on=('score',)),
            ProcessSpec('output', label='Sortie', depends_on=('render',)),
            ProcessSpec('render_score', label='Partition de sortie', depends_on=('render',),
                        degree='optional', toggle='wants_it'),
        ), label='Demo')
        item = _Element(status=JOB_SUCCESS, wants_it=False)
        for key in ('render', 'output'):
            process_runs.start(item, key)
            process_runs.succeed(item, key)
        rows = {r['key']: r for r in pipeline.card_rows(item)}
        # Since 2026-11-07 every step shows; since 2026-11-08 one with no object FOLDS at the end
        # (Fabien : « une étape inutile n'a pas lieu d'apparaître ») — this `applies` reads the
        # model, which a real app declares as a `needs` (then it would be « dépend du tirage »).
        self.assertEqual(['render', 'output', 'render_score', 'score'], list(rows))
        self.assertEqual(('na', True), (rows['score']['state'], rows['score']['hidden']))
        self.assertFalse(rows['render_score']['hidden'], 'switched off by the user : in the flow')
        self.assertEqual(('wants_it', False, 'off'), (rows['render_score']['toggle'],
                                                      rows['render_score']['enabled'],
                                                      rows['render_score']['state']))

    def test_under_auto_an_option_the_element_allows_shows_before_any_launch(self):
        """2026-11-07, Fabien: « la partition complète activée ne s'affiche pas sur la card ». An
        optional process with a switch whose `applies` judges the ELEMENT (an input audio is there)
        is the user's choice: under « auto » it is ACTIVE when checked, OFF when not, before
        anything ran — so it can be launched alone. One the element rules out (no input audio) is
        « sans objet » with its reason — folded at the end since 2026-11-08, its reason kept, and
        so even when checked : the element decides before the switch."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('score', label='Partition',
                        applies=lambda item, model_key: model_key == 'writes-scores'),
            ProcessSpec('parts', label='Partition complète', degree='optional', toggle='wants_parts',
                        applies=lambda item, model_key: bool(item.has_audio)),
            ProcessSpec('render', label='Rendu', depends_on=('score',)),
        ), label='Demo')
        for wants, state in ((True, 'active'), (False, 'off')):
            rows = {r['key']: r for r in pipeline.card_rows(
                _Element(status=JOB_PENDING, wants_parts=wants, has_audio=True))}
            self.assertEqual(['parts', 'render', 'score'], list(rows), 'the useless one folds last')
            self.assertEqual(('wants_parts', wants, state), (rows['parts']['toggle'],
                                                             rows['parts']['enabled'],
                                                             rows['parts']['state']))
        rows = {r['key']: r for r in pipeline.card_rows(
            _Element(status=JOB_PENDING, wants_parts=True, has_audio=False))}
        self.assertEqual(('na', 'Sans objet pour cette card', True),
                         (rows['parts']['state'], rows['parts']['reason'], rows['parts']['hidden']),
                         'an option the element rules out is folded, with its reason')

    def test_a_cut_switch_starves_only_what_reads_a_link_from_it_in_every_real_app(self):
        """`starved` (2026-11-07, « rendu facultatif ») measured on the REAL pipelines : switching
        ONE switch off, only the steps that read nothing but a LINK from the cut step stop — the
        composer's output, output score and output lyrics without the render. A step that
        transforms an entry of the card (the anonymizer's reading of scanned pages, the
        transcriber's audio preparation) starves nothing : its downstream reads the original.
        Measured the same day, before the precision : cutting the OCR dropped the text detection.
        A new switch that starves something makes this fail — look at it, then write it here."""
        from types import SimpleNamespace
        from wama.common.services.process_pipeline import _load_declarations
        from wama.common.sandbox import sandbox_labels
        _load_declarations()
        twins = set(sandbox_labels())
        found = {}
        for app, pipeline in sorted(APP_PIPELINES.items()):
            if app in twins or app.startswith('demo'):
                continue
            base = {s.toggle: True for s in pipeline.specs if s.toggle}
            base.update({s.upstream_switch: True for s in pipeline.specs if s.upstream_switch})
            for toggle in sorted(t for t in base if any(s.toggle == t for s in pipeline.specs)):
                item = SimpleNamespace(**{**base, toggle: False})
                starved = [s.key for s in pipeline.specs if pipeline.starved(s, item, None)]
                if starved:
                    found[(app, toggle)] = starved
        # 2026-11-16 : the remix reads the stems' index, a LINK from the separation — no stems, no
        # remix. 2026-11-18 : with every read switch ON (`cover_from_remix` among them), the reduced
        # score and the render IMPOSE the remix they read — starved with it, and so is what reads
        # the render : never the card's input in silence.
        self.assertEqual({('composer', 'generate_audio'): ['output', 'rendered_score', 'rendered_parts',
                                                            'rendered_lyrics'],
                          ('composer', 'separate_stems'): ['remix', 'extract_score', 'render', 'output',
                                                           'rendered_score', 'rendered_parts',
                                                           'rendered_lyrics']}, found)

    def test_a_cut_step_that_transforms_a_card_entry_starves_nothing(self):
        """The precision itself, on a fictitious pipeline : the upstream TAKES the `work_file` it
        hands on (it transforms the card's entry) — cut, its downstream reads the original."""
        from wama.common.catalog.function_catalog import (FUNCTION_CATALOG, Binding, FunctionSpec,
                                                          PortSpec)
        keys = ('demo_starve.ocr', 'demo_starve.detect', 'demo_starve.render', 'demo_starve.out')
        for key, inputs, outputs in (
                (keys[0], [PortSpec('work_file', 'document')], [PortSpec('read', 'document')]),
                (keys[1], [PortSpec('work_file', 'document')], [PortSpec('found', 'detections')]),
                (keys[2], [PortSpec('prompt', 'prompt')], [PortSpec('audio', 'audio')]),
                (keys[3], [PortSpec('native', 'audio')], [PortSpec('result', 'audio')])):
            FUNCTION_CATALOG[key] = FunctionSpec(
                key=key, name=key, description='', category='transform', binding=Binding.APP,
                app='demo_starve', inputs=inputs, outputs=outputs)
        self.addCleanup(lambda: [FUNCTION_CATALOG.pop(k, None) for k in keys])
        pipeline = AppPipeline('demo_starve', (
            ProcessSpec('ocr', function=keys[0], degree='optional', toggle='wants_ocr'),
            ProcessSpec('detect', function=keys[1], depends_on=('ocr',)),
            ProcessSpec('render', function=keys[2], toggle='wants_render'),
            ProcessSpec('out', function=keys[3], depends_on=('render',)),
        ), label='Demo')
        item = _Element(wants_ocr=False, wants_render=False)
        self.assertFalse(pipeline.starved(pipeline.spec('detect'), item))
        self.assertTrue(pipeline.starved(pipeline.spec('out'), item))
        self.assertEqual(['detect'], _keys(pipeline.applicable(item, 'any')))

    def test_each_cause_of_a_step_that_does_not_take_place_is_said(self):
        """The reasons the strip gives (`AppPipeline.REASONS`): nothing installed, its input cut
        by the user, the model, the draw still to come — never a hidden step."""
        from unittest import mock
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('extract', label='Extraction', available=lambda: False),
            ProcessSpec('render', label='Rendu', toggle='wants_render'),
            ProcessSpec('lyrics', label='Paroles', degree='optional', needs='supports_vocals'),
        ), label='Demo')
        item = _Element(status=JOB_PENDING, wants_render=True)
        with mock.patch.object(AppPipeline, 'model_serves', return_value=False):
            rows = {r['key']: (r['state'], r['reason']) for r in pipeline.card_rows(item, 'demo:noise')}
        self.assertEqual({'extract': ('na', AppPipeline.REASONS['unavailable']),
                          'render': ('active', ''),
                          'lyrics': ('na', AppPipeline.REASONS['model'])}, rows)
        rows = {r['key']: (r['state'], r['reason']) for r in pipeline.card_rows(item, None)}
        self.assertEqual(('active', AppPipeline.REASONS['draw']), rows['lyrics'],
                         'under « auto » nothing is guessed: the reason says it')

    def test_a_process_that_does_not_take_place_folds_and_the_chain_closes_up(self):
        """A → B → C with B absent for this card: 2026-11-07 showed B « sans objet » in the chain ;
        since 2026-11-08 (Fabien : « une étape inutile n'a pas lieu d'apparaître ») it FOLDS at the
        end, out of the columns — C follows A, read THROUGH B (`after`) —, still carried, with its
        state."""
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('first', label='A'),
            ProcessSpec('middle', label='B', depends_on=('first',),
                        applies=lambda item, model_key: False),
            ProcessSpec('last', label='C', depends_on=('middle',)),
        ), label='Demo')
        item = _Element(status=JOB_SUCCESS)
        for key in ('first', 'last'):
            process_runs.start(item, key)
            process_runs.succeed(item, key)
        rows = pipeline.card_rows(item, 'any')
        self.assertEqual([('first', 0, [], 'active'), ('last', 1, ['A'], 'active'),
                          ('middle', None, [], 'na')],
                         [(r['key'], r['column'], r['after'], r['state']) for r in rows])

    def test_an_output_that_is_not_a_file_makes_its_downstream_stale_when_it_changes(self):
        """A transcription is text in the base, not a file: its glue DECLARES a fingerprint
        (`output_fingerprint`), kept on the line — replaced, the downstream goes stale."""
        pipeline = self._with_an_option()
        item = _Element(status=JOB_SUCCESS, wants_summary=True)
        process_runs.start(item, 'render',
                           settings_snapshot=pipeline.snapshot(pipeline.spec('render'), item))
        process_runs.succeed(item, 'render', output_summary={'fingerprint': 'text-v1'})
        process_runs.start(item, 'summary',
                           settings_snapshot=pipeline.snapshot(pipeline.spec('summary'), item))
        process_runs.succeed(item, 'summary')
        self.assertEqual(set(), pipeline.refresh(item))
        process_runs.succeed(item, 'render', output_summary={'fingerprint': 'text-v2'})
        self.assertEqual({'summary'}, pipeline.refresh(item))

    def test_a_page_of_cards_reads_its_lines_in_one_query(self):
        """Measured on 2026-10-03: the strip cost six queries PER CARD (the lines were read again
        by `refresh`, `card_rows` and `shown_state`). A page preloads the lines of all its cards
        at once ; a card asked alone reads them once and leaves nothing on the instance."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from wama.common.services.process_pipeline import PRELOADED, card_view, preload
        APP_PIPELINES['demo_pipeline'] = self.pipeline
        self.addCleanup(APP_PIPELINES.pop, 'demo_pipeline', None)
        from wama.common.utils import card_chips
        card_chips._CATALOGUE_MEMO.clear()
        cards = [_Element(status=JOB_SUCCESS) for _ in range(3)]
        for card in cards:
            self._played(card, 'plan')
            self._played(card, 'render')
        with CaptureQueriesContext(connection) as page:
            preload(cards)
            views = [card_view(card, preloaded=True) for card in cards]
        # Three queries for the whole page : the lines, what the cards ADD to their pipeline
        # (`card_pipelines`, 2026-11-11), and the NAMES of the models their steps used (2026-11-17,
        # `card_chips.catalog_names`) — never one per card.
        self.assertEqual(3, len(page), [q['sql'][:80] for q in page])
        self.assertTrue(all(view[1] == JOB_SUCCESS and len(view[0]) == 2 for view in views))
        alone = _Element(status=JOB_SUCCESS)
        self._played(alone, 'render')
        with CaptureQueriesContext(connection) as single:
            card_view(alone)
        self.assertEqual(2, len(single))
        self.assertFalse(hasattr(alone, PRELOADED), 'nothing read stays on a kept instance')

    def test_a_fresh_process_loads_the_declarations_before_saying_there_is_no_pipeline(self):
        """Lived on 2026-10-03, 500 on the live composer page: a web process that had imported
        no `function_specs` yet read an EMPTY registry as « this app has no pipeline ». An
        unknown app makes the registry load the declarations of the installed apps, once."""
        from wama.common.services import process_pipeline
        item = _Element(status=JOB_SUCCESS)
        APP_PIPELINES.pop('demo_pipeline', None)

        def register_now():
            APP_PIPELINES['demo_pipeline'] = self.pipeline

        self.addCleanup(APP_PIPELINES.pop, 'demo_pipeline', None)
        with mock.patch.object(process_pipeline, '_declarations_loaded', False), \
                mock.patch('wama.common.catalog.function_catalog.load_all',
                           side_effect=register_now) as loaded:
            self.assertIs(process_pipeline.pipeline_of(item), self.pipeline)
            process_pipeline.pipeline_of(item)
        self.assertEqual(1, loaded.call_count, 'loaded once per process, not at every card')

    def test_the_common_decoration_sets_the_view_only_for_an_app_with_a_pipeline(self):
        """`decorate` is the single attachment point of the GENERATED apps (5.2) : nothing
        without a declared pipeline (the card reads `status`), the three attributes with one."""
        from wama.common.services.process_pipeline import card_view, decorate
        item = _Element(status=JOB_SUCCESS)
        APP_PIPELINES.pop('demo_pipeline', None)
        self.assertIsNone(card_view(item))
        self.assertIsNone(decorate(item))
        self.assertFalse(hasattr(item, 'shown_state'))
        APP_PIPELINES['demo_pipeline'] = self.pipeline
        self.addCleanup(APP_PIPELINES.pop, 'demo_pipeline', None)
        self._played(item, 'plan')
        self._played(item, 'render')
        rows, state, label = decorate(item)
        self.assertEqual((['plan', 'render'], JOB_SUCCESS), ([r['key'] for r in rows], state))
        self.assertEqual((item.processes, item.shown_state, item.shown_state_label),
                         (rows, state, label))
        self.assertTrue(label)

    def test_the_card_shows_the_notices_of_its_successful_lines_without_another_query(self):
        """2026-10-29: what a process SAID about its result (`output_summary['notices']`) becomes a
        warning badge — once even if two processes say it, never from a failed line, and read on
        the lines a page already loaded (no query per card)."""
        from wama.common.services.process_pipeline import decorate, preload
        APP_PIPELINES['demo_pipeline'] = self.pipeline
        self.addCleanup(APP_PIPELINES.pop, 'demo_pipeline', None)
        notice = {'key': 'ocr_loop_cut', 'label': 'Lecture coupée', 'icon': 'fa-scissors',
                  'title': 'cut'}
        item = _Element(status=JOB_SUCCESS)
        self._played(item, 'plan')
        self._played(item, 'render')
        for key in ('plan', 'render'):
            process_runs.succeed(item, key, output_summary={'notices': [notice]})
        preload([item])
        with self.assertNumQueries(0):
            decorate(item, preloaded=True)
        self.assertEqual([{'label': 'Lecture coupée', 'icon': 'fa-scissors', 'title': 'cut',
                           'variant': 'warning'}], item.notice_chips)
        process_runs.fail(item, 'render', 'boom')
        process_runs.succeed(item, 'plan', output_summary={'notices': []})
        decorate(item)
        self.assertEqual([], item.notice_chips, 'a failed line says nothing of its old result')

    def test_a_detections_output_gives_its_labels_to_a_setting_and_its_counts_to_the_strip(self):
        """2026-11-19 (Fabien : see on the card what was found ; choose what to blur among the
        intermediate result, without detecting again). Read from the DECLARED output type, for any
        app : a `multiselect` setting whose `options_from` names the output port receives its
        labels for THIS element, and the strip lists what the detection found, most first."""
        from types import SimpleNamespace
        from wama.common.catalog.function_catalog import PortSpec
        from wama.common.services.process_pipeline import item_schema_choices
        from wama.common.utils import detections as dets
        doc = dets.new_document(media='image', width=10, height=10)
        dets.add(doc, 0, [dets.detection(box=[1, 1, 4, 4], label='face'),
                          dets.detection(box=[5, 5, 9, 9], label='logo'),
                          dets.detection(box=[1, 5, 4, 9], label='face')])
        dets.write(os.path.join(self.tmp, 'found.json'), doc)
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('plan', label='Détection', outputs=('found_file',)),), label='Demo')
        APP_PIPELINES['demo_pipeline'] = pipeline
        self.addCleanup(APP_PIPELINES.pop, 'demo_pipeline', None)
        item = _Element(status=JOB_SUCCESS, found_file=SimpleNamespace(name='found.json'))
        schema = [{'name': 'skip', 'type': 'multiselect',
                   'options_from': {'port': 'detections', 'property': 'labels'}},
                  {'name': 'other', 'type': 'text'}]
        with mock.patch.object(AppPipeline, '_ports',
                               return_value=([], [PortSpec('detections', 'detections')])):
            served = item_schema_choices(schema, item)
            self.assertEqual([['face', 'Visage'], ['logo', 'logo']], served[0]['choices'])
            self.assertNotIn('choices', schema[0], 'the declared schema is untouched')
            self.assertIs(schema[1], served[1])
            self.assertEqual([], pipeline.output_property(item, 'another_port', 'labels'))
            # 2026-12-07 : the OBJECTS at their place, for the box of the image axes (`places_from`).
            placed = [{'name': 'across', 'type': 'interval', 'image_axis': 'x',
                       'places_from': {'port': 'detections', 'property': 'object_places'}}]
            self.assertEqual([[25.0, 25.0, None], [70.0, 70.0, None], [25.0, 70.0, None]],
                             item_schema_choices(placed, item)[0]['places'])
            self.assertNotIn('places', placed[0], 'the declared schema is untouched')
            # 2026-12-01 : a VARIANT of the declaration chosen by a property of the same output,
            # resolved BEFORE the choices (here the variant changes their source).
            varying = [{'name': 'span', 'type': 'interval', 'unit': 'm',
                        'options_from': {'port': 'detections', 'property': 'colors'},
                        'variants_from': {'port': 'detections', 'property': 'labels'},
                        'variants': {'face': {'unit': '%', 'options_from': {
                            'port': 'detections', 'property': 'labels'}}}}]
            resolved = item_schema_choices(varying, item)[0]
            self.assertEqual(('%', 'm', [['face', 'Visage'], ['logo', 'logo']]),
                             (resolved['unit'], resolved['base_unit'], resolved['choices']),
                             'the declaration\'s unit travels with the variant')
            self.assertEqual('m', varying[0]['unit'], 'the declared schema is untouched')
            item.found_file = SimpleNamespace(name='')
            self.assertEqual([], item_schema_choices(schema, item)[0]['choices'],
                             'nothing rendered yet : no choice, the field says so')
            self.assertEqual('m', item_schema_choices(varying, item)[0]['unit'],
                             'no output yet : the declaration itself')
            self.assertEqual([], item_schema_choices(placed, item)[0]['places'], 'no output yet : no object')
        self.assertEqual({'face': 2, 'logo': 1}, process_runs.found_by_label('detections', 'found.json'))
        self.assertIsNone(process_runs.found_by_label('video', 'found.json'), 'another type')
        process_runs.start(item, 'plan')
        process_runs.succeed(item, 'plan', output_summary={process_runs.FOUND_KEY: {'logo': 1, 'face': 2}})
        self.assertEqual([{'label': 'Visage', 'count': 2}, {'label': 'logo', 'count': 1}],
                         pipeline.card_rows(item)[0]['found'])
        process_runs.fail(item, 'plan', 'boom')
        self.assertEqual([], pipeline.card_rows(item)[0]['found'], 'a failed line found nothing')

    def test_a_declared_blur_threshold_counts_only_what_will_be_blurred(self):
        """2026-11-25 (Fabien : the strip and the choices of « Ce qu'on floute » count only what
        is above the threshold) : the app DECLARES its thresholds (a numeric mapping whose
        `options_from` says `role: threshold`, its common one in `default_field`) ; the strip and
        the choices read them on the element — the steps kept with the line, no document read."""
        from types import SimpleNamespace
        from wama.common.catalog.function_catalog import PortSpec
        from wama.common.services import process_pipeline as pp
        from wama.common.utils import detections as dets
        doc = dets.new_document(media='image', width=10, height=10)
        dets.add(doc, 0, [dets.detection(box=[1, 1, 4, 4], label='face', conf=0.9),
                          dets.detection(box=[5, 5, 9, 9], label='logo', conf=0.2),
                          dets.detection(box=[1, 5, 4, 9], label='face', conf=0.3)])
        dets.write(os.path.join(self.tmp, 'found.json'), doc)
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('plan', label='Détection', outputs=('found_file',)),), label='Demo')
        APP_PIPELINES['demo_pipeline'] = pipeline
        self.addCleanup(APP_PIPELINES.pop, 'demo_pipeline', None)
        item = _Element(status=JOB_SUCCESS, found_file=SimpleNamespace(name='found.json'),
                        threshold=0.5, own={'logo': 0.15})
        schema = [{'name': 'skip', 'type': 'multiselect',
                   'options_from': {'port': 'detections', 'property': 'labels'}}]
        process_runs.start(item, 'plan')
        process_runs.succeed(item, 'plan', output_summary=process_runs.found_summary('detections', 'found.json'))
        with mock.patch.object(AppPipeline, '_ports', return_value=([], [PortSpec('detections', 'detections')])):
            self.assertEqual([{'label': 'Visage', 'count': 2}, {'label': 'logo', 'count': 1}],
                             pipeline.card_rows(item)[0]['found'], 'nothing declared : all is counted')
            with mock.patch.object(pp, 'declared_thresholds', return_value=('own', 'threshold', {})):
                self.assertEqual([{'label': 'Visage', 'count': 1}, {'label': 'logo', 'count': 1}],
                                 pipeline.card_rows(item)[0]['found'])
                self.assertEqual([['face', 'Visage · 1'], ['logo', 'logo · 1']],
                                 pp.item_schema_choices(schema, item)[0]['choices'])
                item.own = {}
                self.assertEqual([['face', 'Visage · 1'], ['logo', 'logo · 0']],
                                 pp.item_schema_choices(schema, item)[0]['choices'],
                                 'a class with nothing above stays offered, its threshold can go down')
                item.own = {'face': 'beaucoup', 'logo': 0.95}
                self.assertEqual((0.5, {'logo': 0.95}), pp.item_thresholds('demo_pipeline', item),
                                 'an unreadable value follows the common threshold, the others stay')
            # 2026-11-26 : a MEASURED threshold of a class (`key_defaults`) holds where the card
            # has no value of its own — under it, the own value wins.
            with mock.patch.object(pp, 'declared_thresholds',
                                   return_value=('own', 'threshold', {'face': 0.25, 'logo': 0.9})):
                item.own = {'logo': 0.15}
                self.assertEqual((0.5, {'face': 0.25, 'logo': 0.15}),
                                 pp.item_thresholds('demo_pipeline', item))
                self.assertEqual([{'label': 'Visage', 'count': 2}, {'label': 'logo', 'count': 1}],
                                 pipeline.card_rows(item)[0]['found'],
                                 'the measured face threshold, not the common one, counts the faces')

    def test_the_requested_model_is_declared_once_and_read_by_the_card(self):
        """Each app told the strip, the progress view and the ▶ of a process which model the
        card asks for (2026-10-04). It is declared ONCE (`model_of`) ; `card_view` reads it when
        no key is passed, an explicit key still wins, a declaration that raises says « unknown »."""
        from wama.common.services.process_pipeline import card_view, decorate_cards
        declared = AppPipeline('demo_pipeline', self.pipeline.specs, label='Demo',
                               model_of=lambda item: item.model)
        APP_PIPELINES['demo_pipeline'] = declared
        self.addCleanup(APP_PIPELINES.pop, 'demo_pipeline', None)
        scored = _Element(status=JOB_SUCCESS, model='writes-scores')
        plain = _Element(status=JOB_SUCCESS, model='plain')
        # Every step shows (2026-11-07) : the declared model decides which are ACTIVE.
        states = lambda view: [(r['key'], r['state']) for r in view[0]]  # noqa: E731
        self.assertEqual([('plan', 'active'), ('render', 'active')], states(card_view(scored)))
        # The step the model does not serve folds at the end (2026-11-08).
        self.assertEqual([('render', 'active'), ('plan', 'na')], states(card_view(plain)))
        self.assertEqual([('plan', 'active'), ('render', 'active')],
                         states(card_view(plain, 'writes-scores')))
        self.assertIsNone(declared.requested_model(_Element(status=JOB_SUCCESS)),
                          'no `model` on the element : unknown, never an error')
        seen = []
        cards = decorate_cards([scored, None, plain],
                               lambda item, preloaded: seen.append((item.pk, preloaded)))
        self.assertEqual([(scored.pk, True), (plain.pk, True)], seen)
        self.assertEqual([scored, plain], cards)
        self.assertEqual([('render', 'active'), ('plan', 'na')],
                         [(r['key'], r['state']) for r in decorate_cards([plain])[0].processes])

    def test_a_stale_render_is_shown_under_a_successful_element(self):
        item = _Element(status=JOB_SUCCESS)
        (Path(self.tmp) / 'score.abc').write_text('X:1', encoding='utf-8')
        self._played(item, 'plan', 'score.abc')
        self._played(item, 'render')
        self.assertEqual(JOB_SUCCESS, self.pipeline.shown_state(item))
        item.duration = 60
        self.assertEqual(JOB_STALE, self.pipeline.shown_state(item))
        rows = self.pipeline.card_rows(item)
        self.assertEqual([('plan', 'Partition', JOB_SUCCESS), ('render', 'Rendu', JOB_STALE)],
                         [(r['key'], r['label'], r['status']) for r in rows])
        self.assertEqual('plan.out', rows[0]['output_label'])
        self.assertEqual('family:m', rows[0]['model_key'])

    def test_the_rows_show_what_ran_and_what_the_named_model_will_run(self):
        item = _Element(status=JOB_PENDING)
        self.assertEqual([('render', 'active'), ('plan', 'na')],
                         [(r['key'], r['state']) for r in self.pipeline.card_rows(item, 'plays-only')])
        self.assertEqual([('plan', 'active'), ('render', 'active')],
                         [(r['key'], r['state'])
                          for r in self.pipeline.card_rows(item, 'writes-scores')])
        self.assertTrue(all(r['status'] == JOB_PENDING for r in
                            self.pipeline.card_rows(item, 'writes-scores')))

    def test_the_common_strip_renders_one_line_per_process_and_nothing_without_any(self):
        from django.template.loader import render_to_string
        html = render_to_string('common/_card_processes.html', {'processes': [
            {'key': 'plan', 'label': 'Partition', 'degree': 'required', 'status': JOB_SUCCESS,
             'duration_s': 159.1, 'duration_text': '2 min 39 s', 'model_key': 'family:m',
             'output_label': 'a.abc', 'error': ''},
            {'key': 'render', 'label': 'Rendu', 'degree': 'required', 'status': JOB_STALE,
             'duration_s': 54.0, 'model_key': '', 'output_label': '', 'error': ''}]})
        self.assertIn('data-processes', html)
        self.assertIn('data-process="plan"', html)
        self.assertIn('data-s="STALE"', html)
        self.assertIn('2 min 39 s', html, 'the duration in the units of the common brick')
        self.assertIn('périmé', html)
        unfold = render_to_string('common/_card_unfold.html').strip()     # every card has it, steps or not (2026-12-26)
        self.assertEqual(unfold, render_to_string('common/_card_processes.html',
                                                  {'processes': []}).strip())
        single = render_to_string('common/_card_processes.html', {'processes': [
            {'key': 'render', 'label': 'Rendu', 'degree': 'required', 'status': JOB_SUCCESS,
             'duration_s': 54.0, 'model_key': '', 'output_label': '', 'error': ''}]})
        self.assertEqual(unfold, single.strip(), 'one process is not a pipeline to show')

    def test_the_live_update_says_a_lost_output_like_the_template(self):
        """The JS twin of the band (`WamaApp.updateProcessRows`, during a treatment) applies the
        template's rule: a lost output says « sortie perdue » before its duration (2026-10-27)."""
        import importlib.util
        if importlib.util.find_spec('py_mini_racer') is None:
            self.skipTest('py_mini_racer absent de ce venv')
        from django.conf import settings
        from py_mini_racer import MiniRacer
        from wama.common.tests.tests_cap_from_js import FAKE_DOM
        from wama.common.tests.tests_poller_js import HARNESS
        v8 = MiniRacer()
        v8.eval(FAKE_DOM + HARNESS)
        v8.eval((Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
                 / 'wama-app-base.js').read_text(encoding='utf-8'))
        shown = json.loads(v8.eval('''
            var notes = {plan: fakeNote(), render: fakeNote()};
            var whys = {plan: {dataset: {}, textContent: 'old'}, render: {dataset: {}}};
            var card = {querySelector: function (s) {
              var key = /data-process="([^"]+)"/.exec(s);
              return key ? {querySelector: function (q) {
                return q === '.wcv3-proc-note' ? notes[key[1]] : q === '.wcv3-proc-why' ? whys[key[1]] : {dataset: {}}; }} : null; }};
            window.WamaApp.updateProcessRows(card, [
              {key: 'render', status: 'STALE', why: {short: 'Durée : 30 → 45', detail: 'par X', title: 'tout'}}]);
            var stale = [whys.render.textContent, whys.render.dataset.detail, whys.render.title];
            window.WamaApp.updateProcessRows(card, [
              {key: 'plan', status: 'SUCCESS', duration_s: 12, duration_text: '12 s', lost: true},
              {key: 'render', status: 'SUCCESS', duration_s: 7.4, duration_text: '7 s', lost: false}]);
            JSON.stringify([notes.plan.textContent, notes.plan.classList.contains('text-warning'),
                            notes.render.textContent, notes.render.classList.contains('text-warning'),
                            stale, whys.plan.textContent, whys.render.textContent]);
        '''))
        self.assertEqual(['sortie perdue', True, '7 s', False, ['Durée : 30 → 45', 'par X', 'tout'], '', ''], shown,
                         'the duration as the server wrote it (`duration_text`, 2026-11-19)')


class SkeletonRunsThePipelineTest(TestCase):
    """The retained processes run one after the other in ONE task, one line each."""

    def setUp(self):
        self.app, self.model = _adopters()[0]
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan'), ProcessSpec('render', depends_on=('plan',), share=3),
        ), label='Demo')
        self.calls = []

    def _element(self, name):
        user = get_user_model().objects.create_user(name, password='x')
        item = _instance(self.model, user)
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        return item

    def _run(self, item, **glues):
        from wama.common.utils.task_skeleton import run_item_task

        def default(key):
            def glue(element, ctx):
                self.calls.append((key, ctx.step))
                return {'models': [f'family:{key}'], 'label': f'{key}.out'}
            return glue
        processes = {spec.key: glues.get(spec.key) or default(spec.key)
                     for spec in self.pipeline.specs}
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes,
                          model_key='family:announced')
        return self.model.objects.get(pk=item.pk)

    def _states(self, item):
        return {row.node_id: row.status for row in process_runs.lines(item)}

    def test_both_processes_run_in_order_and_each_has_its_line(self):
        item = self._run(self._element('pipeline_both'))
        self.assertEqual([('plan', 'plan'), ('render', 'render')], self.calls)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_SUCCESS}, self._states(item))
        plan, render = (process_runs.line(item, key) for key in ('plan', 'render'))
        self.assertEqual((f'{self.app}.plan', 'function', 'family:plan'),
                         (plan.process_key, plan.process_kind, plan.model_key))
        self.assertEqual('family:render', render.model_key)
        self.assertEqual('plan.out', plan.output_summary.get('label'))
        self.assertIsNone(process_runs.line(item), 'a pipeline card has no « main » line')

    def test_a_glue_reads_what_the_card_keeps_only_where_the_process_states_so(self):
        """2026-11-29 (`ROUTE §10.7.14 ⑱`) : for a process that states the port in `cut_inputs`,
        `ctx.kept_ranges(port)` gives the ranges the card KEEPS of it (`media_cut.card_kept`),
        said in the console — no file is made, the glue hands them to its engine. The next
        process, that states nothing, gets [] : the whole file. A cut that cannot be received
        fails the process, saying why."""
        from wama.common.utils import media_cut
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan', cut_inputs=('work',)), ProcessSpec('render', depends_on=('plan',)),
        ), label='Demo')
        item = self._element('pipeline_cut_input')
        read = {}
        cut = {'kept': [[0.0, 3.0], [5.0, 7.0]], 'duration': 9.0, 'kept_duration': 5.0}

        def glue(key):
            def run(element, ctx):
                read[key] = ctx.kept_ranges('work')
                return {'label': f'{key}.out'}
            return run

        with mock.patch.object(media_cut, 'card_kept', return_value=cut) as asked, \
                mock.patch('wama.common.utils.port_fields.canonical_port',
                           side_effect=lambda element, port: port), \
                mock.patch('wama.common.utils.task_skeleton.TaskContext.console') as console:
            done = self._run(item, plan=glue('plan'), render=glue('render'))
        self.assertEqual('SUCCESS', done.status)
        self.assertEqual([[0.0, 3.0], [5.0, 7.0]], read['plan'])
        self.assertEqual([], read['render'], 'a process that states nothing reads the whole file')
        self.assertEqual(1, asked.call_count, 'read for the process that states the port only')
        said = [call.args[0] for call in console.call_args_list if 'coupée' in str(call.args[0])]
        self.assertEqual(1, len(said), said)
        self.assertIn('2 plage(s) gardée(s)', said[0])
        # A cut that cannot be received : the process fails, its reason said.
        refused = self._element('pipeline_cut_refused')
        with mock.patch.object(media_cut, 'card_kept',
                               side_effect=media_cut.CutRefused('tout le fichier est masqué')), \
                mock.patch('wama.common.utils.port_fields.canonical_port',
                           side_effect=lambda element, port: port):
            failed = self._run(refused, plan=glue('plan'), render=glue('render'))
        self.assertEqual('FAILURE', failed.status)
        self.assertIn('tout le fichier est masqué', process_runs.line(failed, 'plan').error_message)

    def test_a_notice_is_kept_on_its_line_and_an_empty_list_clears_it(self):
        """The line keeps its summary from one render to the next (`succeed` completes it) : a
        glue's `notices` is written as soon as it is returned, an empty list included."""
        notice = {'key': 'ocr_loop_cut', 'label': 'Lecture coupée'}
        item = self._element('pipeline_notices')

        def saying(*notices):
            return lambda element, ctx: {'label': 'plan.out', 'notices': list(notices)}

        self._run(item, plan=saying(notice))
        self.assertEqual([notice], process_runs.line(item, 'plan').output_summary['notices'])
        self.assertNotIn('notices', process_runs.line(item, 'render').output_summary,
                         'a glue that says nothing writes nothing')
        process_runs.mark_stale(item, ['plan'])
        self._run(item, plan=saying())
        self.assertEqual([], process_runs.line(item, 'plan').output_summary['notices'])

    def test_a_line_that_renders_detections_keeps_what_it_found(self):
        """2026-11-19 : the skeleton reads the DECLARED output type of the process — a detections
        document is counted by label on its line ; another type keeps no count."""
        from django.conf import settings
        from wama.common.utils import detections as dets
        rel = f'found_line_{os.getpid()}.json'
        path = Path(settings.MEDIA_ROOT, rel)
        doc = dets.new_document(media='image', width=10, height=10)
        dets.add(doc, 0, [dets.detection(box=[1, 1, 4, 4], label='face')])
        dets.write(str(path), doc)
        self.addCleanup(path.unlink, missing_ok=True)
        item = self._element('pipeline_found')
        typed = lambda spec: 'detections' if spec.key == 'plan' else 'video'   # noqa: E731
        with mock.patch.object(AppPipeline, 'output_type', side_effect=typed):
            self._run(item, plan=lambda element, ctx: {'label': 'plan.out', 'output_ref': rel},
                      render=lambda element, ctx: {'label': 'render.out', 'output_ref': rel})
        self.assertEqual({'face': 1}, process_runs.line(item, 'plan').output_summary['found'])
        self.assertNotIn('found', process_runs.line(item, 'render').output_summary)

    def test_the_card_reports_every_model_its_processes_employed(self):
        with mock.patch('wama.common.utils.task_skeleton._signal') as signal:
            self._run(self._element('pipeline_models'))
        produced = [call for call in signal.call_args_list if call.args[2] == 'produit']
        self.assertEqual(['family:plan', 'family:render'], produced[0].args[3])

    def test_success_failure_and_version_name_their_models_by_the_rule_of_the_line(self):
        """Third fresh review (2026-12-26) — through the REAL skeleton, a pipeline whose first process
        employs the card model (its glue names nothing) and whose second loads its own : the success
        names both (the card model by its line), the VERSION names the same ; a failure of the second
        names only what it loaded, and keeps the first as `servis` (it served without fault)."""
        employs = mock.patch.object(AppPipeline, 'employs_card_model',
                                    lambda pipeline, spec: spec.key == 'plan')
        quiet = lambda element, ctx: {'label': 'plan.out'}   # noqa: E731

        def own(element, ctx):
            ctx.step_models.append('family:render')
            return {'label': 'render.out'}
        with employs, mock.patch('wama.common.utils.task_skeleton._signal') as signal, \
                mock.patch('wama.common.services.revisions.record_revision') as version:
            self._run(self._element('pipeline_named'), plan=quiet, render=own)
        produced = [call for call in signal.call_args_list if call.args[2] == 'produit']
        self.assertEqual(['family:announced', 'family:render'], produced[0].args[3])
        self.assertEqual(['family:announced', 'family:render'], version.call_args.kwargs['model_keys'],
                         'the version names its models by the rule of the signal')

        def fails(element, ctx):
            ctx.step_models.append('family:render')
            raise RuntimeError('HTTP 503 : surcharge')
        with employs, mock.patch('wama.common.utils.task_skeleton._signal') as signal:
            self._run(self._element('pipeline_named_fails'), plan=quiet, render=fails)
        failed = [call for call in signal.call_args_list if call.args[2] == 'echec']
        self.assertEqual(['family:render'], failed[0].args[3])
        self.assertEqual(['family:announced'], failed[0].args[4].get('servis'))

    def test_a_glue_sees_what_it_watched_at_its_last_render(self):
        """`ctx.snapshot` / `ctx.previous_snapshot` (2026-10-13) : read BEFORE the launch plan sets
        the lines back to pending — what lets the Writer's layout know that only its upstream
        changed, and adjust its result instead of redoing it."""
        seen = []

        def render(element, ctx):
            seen.append((ctx.snapshot, ctx.previous_snapshot))
            return {}
        item = self._run(self._element('pipeline_snapshots'), render=render)
        self.assertIsNone(seen[0][1], 'never rendered : no previous photo')
        self.assertIn('@upstream', seen[0][0], 'the photo carries its upstream fingerprint')
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        self._run(item, render=render)
        self.assertEqual(seen[0][0], seen[1][1], 'the photo of its last render, not the new one')

    def test_a_handed_over_launch_still_sees_the_photo_of_its_last_render(self):
        """The Writer's « Appliquer » on the live (2026-10-14) : the launch plans its lines on the
        default queue, then is handed over to the GPU queue under the SAME task id ; the second
        delivery read the lines after that plan, found no render, and the layout redid it all."""
        seen = []

        def render(element, ctx):
            seen.append(ctx.previous_snapshot)
            return {}
        item = self._run(self._element('pipeline_handed_over'), render=render)
        rendered = dict(process_runs.line(item, 'render').settings_snapshot)
        task_id = _task().request.id
        process_runs.plan(item, [('render', 'render', 'function')], task_id=task_id)
        process_runs.plan(item, [('render', 'render', 'function')], task_id=task_id)
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        self._run(item, render=render)
        self.assertEqual(rendered, seen[-1], 'the second delivery lost the last render')
        # Not a render : a line another launch announced, or one planned over a failure.
        line = process_runs.line(item, 'render')
        self.assertTrue(process_runs.rendered_before(line, task_id))
        process_runs.plan(item, [('render', 'render', 'function')], task_id='another-task')
        self.assertFalse(process_runs.rendered_before(process_runs.line(item, 'render'), task_id))
        # A launch stopped before its turn, then launched again : the line was already PENDING,
        # nothing rendered since — the new launch still sees the last render.
        self.assertTrue(process_runs.rendered_before(process_runs.line(item, 'render'),
                                                     'another-task'))
        ProcessRun.objects.filter(pk=line.pk).update(status=JOB_FAILURE)
        process_runs.plan(item, [('render', 'render', 'function')], task_id=task_id)
        self.assertFalse(process_runs.rendered_before(process_runs.line(item, 'render'), task_id))

    def test_a_failure_closes_the_line_of_the_process_that_failed_only(self):
        def broken(element, ctx):
            raise RuntimeError('render is down')
        item = self._run(self._element('pipeline_fails'), render=broken)
        self.assertEqual('FAILURE', item.status)
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_FAILURE}, self._states(item))
        self.assertIn('render is down', process_runs.line(item, 'render').error_message)

    def test_an_optional_process_that_fails_does_not_fail_the_card(self):
        """Rule 4.4: only a REQUIRED process in failure fails the card. An optional one says it
        on its own line, the card ends in success for the element and « to be completed » for
        the deduced state — what the transcriber used to swallow (summary failed, nothing shown)."""
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan'),
            ProcessSpec('extra', depends_on=('plan',), degree='optional'),
            ProcessSpec('render', depends_on=('plan',)),
        ), label='Demo')

        def broken(element, ctx):
            raise RuntimeError('the summary model is down')
        item = self._run(self._element('pipeline_optional_mid'), extra=broken)
        self.assertEqual([('plan', 'plan'), ('render', 'render')], self.calls,
                         'the processes after the failed option still run')
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual({'plan': JOB_SUCCESS, 'extra': JOB_FAILURE, 'render': JOB_SUCCESS},
                         self._states(item))
        self.assertIn('summary model is down', process_runs.line(item, 'extra').error_message)
        self.assertEqual(JOB_PENDING, self.pipeline.card_state(item), 'the card is to be completed')
        # ▶ again replays ONLY what is missing.
        self.calls.clear()
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        item = self._run(item)
        self.assertEqual([('extra', 'extra')], self.calls)
        self.assertEqual(JOB_SUCCESS, self.pipeline.card_state(item))

    def test_a_pass_of_a_repetition_replays_everything_and_only_a_replayed_model_is_a_new_measure(self):
        """2026-12-05: « repeat N times » measures how much a model moves. A pass that replayed only what
        was missing (a failed summary) would measure the same result twice."""
        from wama.common.utils.process_control import begin_processing
        from wama.common.utils.task_skeleton import ServiceNotReady
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan', card_model=True),
            ProcessSpec('extra', depends_on=('plan',), degree='optional'),
        ), label='Demo')

        def broken(element, ctx):
            raise RuntimeError('the summary model is down')
        item = self._element('pipeline_repetition')
        kept, launches, redelivered, new_task = [], [], [], _task

        def launched():
            if redelivered:
                return redelivered.pop()
            task = new_task()
            launches.append(task)
            task.request.id = f'launch-{len(launches)}'
            task.retry = staticmethod(lambda **kw: RuntimeError('re-delivered'))
            return task

        def waiting(element, ctx):
            raise ServiceNotReady('Installation de « X » en cours', countdown=30, max_attempts=720)
        with mock.patch(f'{__name__}._task', launched), mock.patch('wama.common.utils.task_skeleton._measure_against_reference',
                        side_effect=lambda *a: {'wer': {'value': 0.1}}), \
                mock.patch('wama.common.utils.task_skeleton._revision',
                           side_effect=lambda *a: kept.append(a[-1]['wer'].get('carried', False))), \
                mock.patch('wama.common.services.batch_plan.repetition_issue', return_value=''):
            self._run(item, extra=broken)
            for passes, expected in ((None, ['extra']), ({'number': 1, 'total': 2, 'user': item.user_id},
                                                         ['plan', 'extra'])):
                with self.subTest(passes=passes):
                    process_runs.fail(item, 'extra', 'down again', process_key='extra')
                    self.model.objects.filter(pk=item.pk).update(status='SUCCESS')
                    begin_processing(self.model, item.pk, passes=passes)
                    self.calls.clear()
                    self._run(item)
                    self.assertEqual(expected, [key for key, _step in self.calls])
            # A pass delivered again (a wait, another queue) goes on with its own plan.
            self.model.objects.filter(pk=item.pk).update(status='SUCCESS')
            begin_processing(self.model, item.pk, passes={'number': 2, 'total': 2, 'user': item.user_id})
            self.calls.clear()
            with self.assertRaisesMessage(RuntimeError, 're-delivered'):
                self._run(item, extra=waiting)
            launches[-1].request.retries = 1
            redelivered.append(launches[-1])
            self._run(item)
            self.assertEqual(['plan', 'extra'], [key for key, _step in self.calls])
        self.assertEqual([False, True, False, False], kept, 'the summary alone: the same measure, carried over')

    def test_an_optional_process_that_waits_redelivers_the_task_instead_of_failing(self):
        """2026-10-18 : a glue that installs its model (`ctx.ensure_model`) WAITS — even in an
        optional process, that is not a failure : the task is redelivered, the card keeps going."""
        from wama.common.utils.task_skeleton import ServiceNotReady
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan'),
            ProcessSpec('extra', depends_on=('plan',), degree='optional'),
        ), label='Demo')

        def waiting(element, ctx):
            raise ServiceNotReady('Installation de « X » en cours', countdown=30, max_attempts=720)
        task = _task()
        task.retry = staticmethod(lambda **kw: RuntimeError(f"re-delivered {kw['countdown']}"))
        item = self._element('pipeline_optional_waits')
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                self.assertRaisesMessage(RuntimeError, 're-delivered 30'):
            from wama.common.utils.task_skeleton import run_item_task
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline,
                          processes={'plan': lambda element, ctx: {}, 'extra': waiting})
        item = self.model.objects.get(pk=item.pk)
        self.assertEqual('RUNNING', item.status)
        self.assertNotEqual(JOB_FAILURE, process_runs.line(item, 'extra').status)

    def test_a_glue_installs_its_model_through_the_context(self):
        """`ctx.ensure_model(key)` : the common brick with the card's user, console and redelivery
        — and the key back, to be written in line."""
        seen = []

        def render(element, ctx):
            seen.append(ctx.ensure_model('family:secondary'))
            return {}
        with mock.patch('wama.common.utils.model_readiness.ensure_installed') as ensure:
            item = self._run(self._element('pipeline_ensure_model'), render=render)
        self.assertEqual(['family:secondary'], seen)
        keys = [call.args[0] for call in ensure.call_args_list]
        self.assertEqual(['family:announced', 'family:secondary'], keys,
                         'the card model by the skeleton, then the glue its own')
        last = ensure.call_args_list[-1].kwargs
        self.assertEqual(item.user, last['user'])
        self.assertIs(False, last['redelivered'])
        self.assertTrue(callable(last['console']))

    def test_a_last_optional_process_that_fails_leaves_the_card_named_and_successful(self):
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan'), ProcessSpec('render', depends_on=('plan',), degree='optional'),
        ), label='Demo')

        def broken(element, ctx):
            raise RuntimeError('render is down')
        with mock.patch('wama.common.utils.task_skeleton._notify') as notify:
            item = self._run(self._element('pipeline_optional_last'), render=broken)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_FAILURE}, self._states(item))
        self.assertEqual(('plan.out', True), notify.call_args.args[2:4],
                         'the card keeps the name its last SUCCESSFUL process gave')

    def test_the_relaunch_after_a_failure_does_not_replay_what_succeeded(self):
        def broken(element, ctx):
            raise RuntimeError('render is down')
        item = self._run(self._element('pipeline_resumes'), render=broken)
        self.calls.clear()
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        item = self._run(item)
        self.assertEqual([('render', 'render')], self.calls)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_SUCCESS}, self._states(item))

    def test_each_process_fills_its_own_share_of_the_bar(self):
        """`plan` weighs 1 and `render` 3: half of `plan` is an eighth of the card."""
        if not any(f.name == 'progress' for f in self.model._meta.get_fields()):
            self.skipTest(f'{self.app} has no progress column')
        seen = {}

        def half(key):
            def glue(element, ctx):
                ctx.progress(50)
                seen[key] = self.model.objects.get(pk=element.pk).progress
                return {}
            return glue
        self._run(self._element('pipeline_bar'), plan=half('plan'), render=half('render'))
        self.assertEqual({'plan': 12, 'render': 62}, seen)

    def test_each_process_learns_its_own_duration(self):
        """Point 4.5: the ETA is per PROCESS — the one of `plan` is recorded when `plan` returns,
        under its own key, not when the card ends."""
        def with_eta(key):
            def glue(element, ctx):
                return {'eta': (f'family:{key}', 2.0, 'audio_sec')}
            return glue
        with mock.patch('wama.model_manager.services.eta_estimator.record_run') as record:
            self._run(self._element('pipeline_eta'), plan=with_eta('plan'),
                      render=with_eta('render'))
        self.assertEqual(['family:plan', 'family:render'],
                         [call.args[0] for call in record.call_args_list])

    def test_the_work_of_a_process_is_learned_and_kept_without_the_load_it_lived(self):
        """`record_run` learns the work « hors chargement », and the line keeps what it lived of a
        load (`process_runs.LOAD_KEY`): the max duration of the next launch, and the batch planner,
        read the WORK of the step (`step_eta_seconds(..., model_loaded=True)`), the load being
        learned and judged apart (2026-12-23 — the whole duration was learned as work)."""
        from wama.common.utils import model_loads

        def loads_then_works(element, ctx):
            with model_loads.loading(counted=True):      # chargé PENDANT le travail
                time.sleep(1.2)
            time.sleep(0.3)
            return {'eta': ('family:plan', 2.0, 'audio_sec')}
        with mock.patch('wama.model_manager.services.eta_estimator.record_run') as record:
            item = self._run(self._element('pipeline_work'), plan=loads_then_works)
        work = record.call_args_list[0].kwargs['process_seconds']
        self.assertLess(work, 0.9, 'the load was learned as work')
        row = process_runs.line(item, 'plan')
        lived = row.output_summary[process_runs.LOAD_KEY]
        self.assertTrue(1.1 <= lived < 2.0, lived)
        self.assertAlmostEqual(row.duration_s - lived,
                               process_runs.last_duration(row, work_only=True)[0], places=2)
        self.assertEqual(row.duration_s, process_runs.last_duration(row)[0])
        # Relaunched, the line keeps the previous duration AND what it lived of a load.
        process_runs.start(item, 'plan', process_key='plan')
        again = process_runs.line(item, 'plan')
        self.assertAlmostEqual(row.duration_s - lived,
                               process_runs.last_duration(again, work_only=True)[0], places=2)
        # The model the app DECLARES resident reads the work alone too, not only the one the
        # caller forces (2026-12-23, fresh-context reviewer).
        for declared, work_only in ((True, True), (False, False), (None, False)):
            with mock.patch.object(process_runs, 'process_eta',
                                   return_value=('family:plan', 2.0, 'audio_sec', declared, None)), \
                    mock.patch.object(process_runs, 'last_duration',
                                      wraps=process_runs.last_duration) as read, \
                    mock.patch('wama.model_manager.services.eta_estimator.estimate',
                               return_value=0.0):
                process_runs.step_eta_seconds(None, item, again)
            self.assertEqual({'work_only': work_only}, read.call_args.kwargs, declared)

    def test_the_time_limit_closes_the_line_of_the_process_it_interrupted(self):
        from wama.common.utils.task_skeleton import TaskTimeLimitExceeded

        def too_long(element, ctx):
            raise TaskTimeLimitExceeded(60)
        item = self._run(self._element('pipeline_limit'), render=too_long)
        self.assertEqual('FAILURE', item.status)
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_FAILURE}, self._states(item))
        self.assertIn('semblait bloqué', process_runs.line(item, 'render').error_message)

    def _timed(self, item, expected, loads=None, **glues):
        """A launch under a short rule (factor 2, floor 1 s) where each process is expected to
        last `expected[key]` seconds of work, and a load of its model `loads[key]` seconds."""
        from wama.common.services import resource_governor as gov
        rule = gov.TaskTimeRule(factor=2, floor_s=1.0, fallback_s=60.0)
        asked = []

        def measured(spec, element, row, model_loaded=None, measured_only=False):
            asked.append((model_loaded, measured_only))
            return expected.get(spec.key)
        with mock.patch.object(gov, 'task_time_rule', return_value=rule), \
                mock.patch.object(process_runs, 'step_eta_seconds', side_effect=measured), \
                mock.patch.object(process_runs, 'step_load_seconds',
                                  side_effect=lambda spec, element: (loads or {}).get(spec.key)):
            item = self._run(item, **glues)
        # The guard reads only what was MEASURED, model loaded (revérification 2026-12-23): an a
        # priori has not the order of magnitude of a video. Asserted here: the skeleton reads the
        # estimate under a `try` that would swallow an assertion raised inside.
        self.assertTrue(asked)
        self.assertEqual({(True, True)}, set(asked))
        return item

    def test_each_process_is_stopped_against_what_its_work_should_last(self):
        """2026-12-22 (Fabien: « a max duration computed, not fixed, proportional to the ETA —
        a video generation can take hours; it is there to find a dead task »): the same 2.5 s
        are a stall for a process expected to last 0.1 s (floor: 1 s), not for one expected to
        last 5 s (2 × 5 = 10 s)."""
        import signal
        if not hasattr(signal, 'SIGALRM'):
            self.skipTest('SIGALRM absent (Windows)')

        def slow(element, ctx):
            time.sleep(2.5)
            return {}
        expected = {'plan': 0.1, 'render': 5.0}
        item = self._timed(self._element('limit_long_work'), expected, render=slow)
        self.assertEqual('SUCCESS', item.status)
        item = self._timed(self._element('limit_short_work'), expected, plan=slow)
        self.assertEqual('FAILURE', item.status)
        self.assertEqual(JOB_FAILURE, self._states(item)['plan'])
        said = process_runs.line(item, 'plan').error_message
        self.assertIn('semblait bloqué', said)
        self.assertIn('prévues', said)

    def test_a_model_load_does_not_count_in_the_duration_of_the_process(self):
        """« hors temps de chargement du modèle » : a load made ELSEWHERE (Ollama, a service),
        known once measured (`model_loads.note`), pushes the deadline back."""
        import signal
        if not hasattr(signal, 'SIGALRM'):
            self.skipTest('SIGALRM absent (Windows)')
        from wama.common.utils import model_loads

        def loads_then_works(element, ctx):
            time.sleep(0.7)
            model_loads.note(2.0)
            time.sleep(0.8)
            return {}
        item = self._timed(self._element('limit_load'), {'plan': 0.1, 'render': 0.1},
                           plan=loads_then_works)
        self.assertEqual('SUCCESS', item.status)

    def test_a_model_loading_here_stops_the_clock_and_is_judged_on_its_own_duration(self):
        """A load made HERE (the wrapper of the backends, `model_loads.loading`) stops the clock
        of the work while it lasts — the deadline could fall during a long load otherwise — and is
        itself stopped when it outlasts what loading this model learned to take: a load that never
        ends is a dead task too (revérification 2026-12-23)."""
        import signal
        if not hasattr(signal, 'SIGALRM'):
            self.skipTest('SIGALRM absent (Windows)')
        from wama.common.utils import model_loads

        def works_loads_works(element, ctx):
            time.sleep(0.4)
            with model_loads.loading():
                time.sleep(1.5)
            time.sleep(0.4)
            return {}
        work = {'plan': 0.1, 'render': 0.1}      # floor: 1 s of work each
        item = self._timed(self._element('limit_loading'), work, loads={'plan': 1.0},
                           plan=works_loads_works)
        self.assertEqual('SUCCESS', item.status)  # 0.8 s of work, a load within 2 × 1 s
        item = self._timed(self._element('limit_hung_load'), work, loads={'plan': 0.2},
                           plan=works_loads_works)
        self.assertEqual('FAILURE', item.status)  # a load over its floor of 1 s
        said = process_runs.line(item, 'plan').error_message
        self.assertIn('chargement du modèle durait encore', said)

    def test_between_two_processes_the_clock_falls_back_to_the_floor(self):
        """After each process, the writes of its end do not run on what the process had left
        (revérification 2026-12-23): the guard is re-armed to the floor of the rule."""
        from wama.common.utils import task_skeleton
        armed, real = [], task_skeleton._time_guard.rearm

        def spy(guard, limit_s, *args):
            armed.append(limit_s)
            return real(guard, limit_s, *args)
        with mock.patch.object(task_skeleton._time_guard, 'rearm', spy):
            self._timed(self._element('limit_between'), {'plan': 3.0, 'render': 4.0})
        self.assertEqual([6.0, 1.0, 8.0, 1.0], armed)

    def test_the_stop_of_a_step_is_not_swallowed_by_a_protected_write(self):
        """The stop is not an `Exception` (revérification 2026-12-23): an `except Exception` on
        its way — a glue, `process_runs.safely`, a relay — would have let the step run on without
        any guard."""
        from wama.common.utils.task_skeleton import TaskTimeLimitExceeded
        self.assertFalse(issubclass(TaskTimeLimitExceeded, Exception))

        def swallows(element, ctx):
            try:
                raise TaskTimeLimitExceeded(60)
            except Exception:
                return {}
        item = self._run(self._element('limit_swallowed'), render=swallows)
        self.assertEqual('FAILURE', item.status)

    def test_the_wait_for_the_graphics_card_is_decided_at_the_gpu_process_on_its_line(self):
        """2026-10-14 (Fabien: the governor at the grain of the PROCESS): a process that does not
        use the card plays without waiting; the GPU process that follows waits, and its OWN line
        says so — no « main » line. Until then the wait was decided before the card, and a
        pipeline card wrote no line at all (« nobody knows which process starts first »)."""
        from wama.common.utils.task_skeleton import run_item_task
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan'), ProcessSpec('render', depends_on=('plan',), gpu=True),
        ), label='Demo')

        class Deferred(Exception):
            pass
        task = _task()
        task.retry = staticmethod(lambda **kwargs: Deferred(kwargs))
        item = self._element('pipeline_waits')

        def glue(key):
            def inner(element, ctx):
                self.calls.append(key)
                return {}
            return inner
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.common.services.resource_governor.effective_free_gb',
                           return_value=1.0), \
                mock.patch('wama.common.services.resource_governor.fits_alone',
                           return_value=True), \
                mock.patch('wama.common.services.resource_governor.release_granted',
                           return_value=None), \
                mock.patch('wama.common.services.resource_governor.holders_summary',
                           return_value=''):
            with self.assertRaises(Deferred):
                run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                              pipeline=self.pipeline, vram_needed=8.0,
                              processes={'plan': glue('plan'), 'render': glue('render')})
        item = self.model.objects.get(pk=item.pk)
        self.assertEqual('AWAITING_RESOURCES', item.status)
        self.assertEqual(['plan'], self.calls, 'the process without GPU did not wait')
        self.assertEqual({'plan': JOB_SUCCESS, 'render': 'AWAITING_RESOURCES'}, self._states(item))
        self.assertIsNone(process_runs.line(item), 'still no « main » line')

    def test_the_skeleton_can_be_bounded_to_one_process(self):
        item = self._run(self._element('pipeline_bounded_first'))
        self.calls.clear()
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        from wama.common.utils.task_skeleton import run_item_task

        def glue(key):
            def inner(element, ctx):
                self.calls.append(key)
                return {}
            return inner
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, only='plan',
                          processes={'plan': glue('plan'), 'render': glue('render')})
        self.assertEqual(['plan'], self.calls)
        self.assertEqual('SUCCESS', self.model.objects.get(pk=item.pk).status)
        self.assertEqual(JOB_SUCCESS, process_runs.line(item, 'plan').status)

    def test_a_process_without_its_glue_fails_the_card_and_says_so(self):
        from wama.common.utils.task_skeleton import run_item_task
        item = self._element('pipeline_no_glue')
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes={'render': lambda e, c: {}})
        item = self.model.objects.get(pk=item.pk)
        self.assertEqual('FAILURE', item.status)
        self.assertFalse(process_runs.lines(item).exists(), 'no process started, no line')

    # ── The batch scheduler in the skeleton (`ROUTE §10.6` 4.5, step 2, 2026-12-13) ─────────────

    def test_each_ending_of_a_card_goes_to_the_batch_scheduler_exactly_once(self):
        """Success, failure: the skeleton hands the OUTCOME to `batch_plan.card_issue` once per
        delivery — the call that launches the next pass of a repeated batch (step 5) and wakes the
        cards whose turn has come. In sequential mode no card yields: both steps play in one go."""
        def broken(element, ctx):
            raise RuntimeError('render is down')
        with mock.patch('wama.common.services.batch_plan.card_issue', return_value='') as issue:
            done = self._run(self._element('scheduler_success'))
            failed = self._run(self._element('scheduler_failure'), render=broken)
        self.assertEqual(('SUCCESS', 'FAILURE'), (done.status, failed.status))
        self.assertEqual([(done.pk, 'success'), (failed.pk, 'ended')],
                         [(call.args[0].pk, call.args[2]) for call in issue.call_args_list])

    def test_a_card_that_yields_waits_unfinished_and_its_wake_resumes_its_plan(self):
        """A card YIELDS between two steps when the next one belongs to another batch round: it
        waits (`AWAITING_RESOURCES`, the message said), unfinished — no notification, the next
        line still `PENDING`. Its wake is the message a `task.retry` would send (same task, next
        count), sent once; delivered, it plays the rest of its plan and nothing else."""
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import run_item_task
        task = _task()
        task.name = 'wama.demo.process_item'
        task.request.args, task.request.kwargs = [41], {'only': None}
        item = self._element('scheduler_yields')
        processes = {key: (lambda key: lambda element, ctx: self.calls.append(key) or {})(key)
                     for key in ('plan', 'render')}
        waiting = 'En attente dans le lot : cycle de lot 2 sur 2'
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch.object(batch_plan, 'must_yield',
                                  side_effect=lambda card, app, step, *_: waiting if step == 'render' else ''), \
                mock.patch('celery.current_app.send_task') as send, \
                mock.patch('wama.common.utils.task_skeleton._notify') as notify:
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes)
            card = self.model.objects.get(pk=item.pk)
            self.assertEqual(['plan'], self.calls)
            self.assertEqual('AWAITING_RESOURCES', card.status)
            if any(f.name == 'error_message' for f in self.model._meta.get_fields()):
                self.assertEqual(waiting, card.error_message)
            self.assertEqual({'plan': JOB_SUCCESS, 'render': 'PENDING'}, self._states(card))
            notify.assert_not_called()
            # In sequential mode every round is ready: the card's own issue wakes it at once —
            # ONE message, the retry's, and a second issue sends nothing more.
            (call,) = send.call_args_list
            self.assertEqual(('wama.demo.process_item', [41], {'only': None}),
                             (call.args[0], call.kwargs['args'], call.kwargs['kwargs']))
            self.assertEqual(('tache-contrat', 1), (call.kwargs['task_id'], call.kwargs['retries']))
            batch_plan.card_issue(card, self.app, 'ended')
            self.assertEqual(1, send.call_count)
            # The woken delivery: the next count, the same task — it resumes its plan.
            task.request.retries = 1
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes)
        self.assertEqual(['plan', 'render'], self.calls, 'the plan resumed, nothing replayed')
        card = self.model.objects.get(pk=item.pk)
        self.assertEqual('SUCCESS', card.status)
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_SUCCESS}, self._states(card))
        notify.assert_called_once()

    def test_a_source_plays_its_common_upstream_hands_over_to_its_variations_and_resumes(self):
        """Marche 7, palier 3 (2026-12-21, `WAMA_QUALITE §10.12.1` points 5-6): a card that holds a
        setting in SEVERAL values plays only its common upstream — the steps that vary are its
        variations' (`played_by_variations`) —, draws no model of its own when its model selector
        is one of them, then hands over (`await_variations`) and YIELDS like a card of a lot. Woken,
        it resumes its plan: nothing is replayed, and it ends once its variations have."""
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import run_item_task
        task = _task()
        task.name = 'wama.demo.process_item'
        task.request.args, task.request.kwargs = [43], {'only': None}
        item = self._element('source_of_variations')
        processes = {key: (lambda key: lambda element, ctx: self.calls.append(key) or {})(key)
                     for key in ('plan', 'render')}
        waiting = 'En attente dans le lot de ses variations : 0 sur 2 terminée(s)'
        drawn = mock.Mock(return_value='family:drawn')
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch.object(AppPipeline, 'played_by_variations', return_value={'render'}), \
                mock.patch('wama.common.utils.task_skeleton._models_varied', return_value=True), \
                mock.patch.object(batch_plan, 'await_variations',
                                  side_effect=[waiting, '']) as handed, \
                mock.patch('celery.current_app.send_task'), \
                mock.patch('wama.common.utils.task_skeleton._notify') as notify:
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes, model_key=drawn)
            card = self.model.objects.get(pk=item.pk)
            self.assertEqual(['plan'], self.calls, 'the varying step is left to the variations')
            self.assertEqual('AWAITING_RESOURCES', card.status)
            self.assertEqual({'plan': JOB_SUCCESS}, self._states(card))
            drawn.assert_not_called()
            notify.assert_not_called()
            task.request.retries = 1
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes, model_key=drawn)
        self.assertEqual(['plan'], self.calls, 'woken, nothing replayed')
        self.assertEqual(2, handed.call_count)
        self.assertEqual('SUCCESS', self.model.objects.get(pk=item.pk).status)
        notify.assert_called_once()

    def test_a_source_waits_for_its_variations_at_the_fusion_then_plays_what_follows_it(self):
        """Marche 7, palier 4 (2026-12-21, `ROUTE §10.6` 4.5 : « la fusion se place après le dernier
        process qui varie ; ce qui la suit tourne une fois, sur la source ») : a process that FUSES
        the variations (`fuses_variations`) closes what varies — it and its downstream are the
        source's, never a variation's, even when they depend on a varying step. The source plays
        its common upstream, waits at the FRONTIER of the fusion (not after its whole plan), and,
        woken, fuses then plays the rest."""
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import run_item_task
        self.pipeline = AppPipeline(self.app, (
            ProcessSpec('plan'), ProcessSpec('render', depends_on=('plan',)),
            ProcessSpec('fuse', depends_on=('render',), fuses_variations=True),
            ProcessSpec('report', depends_on=('render', 'fuse')),
        ), label='Demo')
        self.assertEqual({'fuse', 'report'}, self.pipeline.from_fusion())
        task = _task()
        task.name = 'wama.demo.process_item'
        task.request.args, task.request.kwargs = [44], {'only': None}
        item = self._element('source_fuses')
        keys = ('plan', 'render', 'fuse', 'report')
        processes = {key: (lambda key: lambda element, ctx: self.calls.append(key) or {})(key)
                     for key in keys}
        waiting = 'En attente dans le lot de ses variations : 0 sur 2 terminée(s)'
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch.object(AppPipeline, 'played_by_variations', return_value={'render'}), \
                mock.patch.object(batch_plan, 'await_variations',
                                  side_effect=[waiting, '']) as handed, \
                mock.patch('celery.current_app.send_task'), \
                mock.patch('wama.common.utils.task_skeleton._notify') as notify:
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes)
            card = self.model.objects.get(pk=item.pk)
            self.assertEqual(['plan'], self.calls, 'it waits BEFORE fusing')
            self.assertEqual('AWAITING_RESOURCES', card.status)
            self.assertEqual({'plan': JOB_SUCCESS, 'fuse': 'PENDING', 'report': 'PENDING'},
                             self._states(card))
            notify.assert_not_called()
            task.request.retries = 1
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes)
        self.assertEqual(['plan', 'fuse', 'report'], self.calls, 'woken, it fuses then goes on')
        self.assertEqual(2, handed.call_count)
        card = self.model.objects.get(pk=item.pk)
        self.assertEqual('SUCCESS', card.status)
        notify.assert_called_once()
        # Neither the fusion nor what follows it takes place on a VARIATION; the fusion takes place
        # only on a card whose variations play a part of the plan.
        from wama.common.utils.derived_cards import VARIATION_ROLE
        card.derived_role = f'{VARIATION_ROLE}demo'
        with mock.patch.object(AppPipeline, 'played_by_variations', return_value=set()):
            self.assertEqual(['plan', 'render'], [s.key for s in self.pipeline.applicable(card)])
            card.derived_role = ''
            self.assertEqual(['plan', 'render', 'report'],
                             [s.key for s in self.pipeline.applicable(card)])

    def test_the_fusion_is_one_common_step_that_draws_the_function_of_the_data_type(self):
        """2026-12-21 (Fabien : « un mécanisme unifié qui tire les fonctions adaptées selon l'usage
        déclaré », decision of 2026-12-09 : « une étape commune de fusion […] que chaque app décline par
        option ») : the step draws the sub-function REGISTERED for the data type of the result — the
        first one by default, the app's option when it names one ; nothing registered, it says so. And on
        EVERY declared pipeline, a process that fuses the variations has its reading DECLARED (the
        app's `EvaluationSpec.result_segments`) and a function to draw."""
        from wama.common.catalog.data_types import DataType
        from wama.common.services import fusion_process
        from wama.common.services.process_pipeline import APP_PIPELINES, app_pipeline
        from wama.common.services.result_evaluation import evaluation_spec
        with mock.patch.dict(fusion_process._METHODS, {}, clear=True):
            first, second = (lambda versions, order: 'first'), (lambda versions, order: 'second')
            fusion_process.register_fusion('demo_kind', 'vote', first)
            fusion_process.register_fusion('demo_kind', 'union', second)
            self.assertIs(first, fusion_process.fusion_method('demo_kind'))
            self.assertIs(second, fusion_process.fusion_method('demo_kind', 'union'))
            with self.assertRaisesRegex(LookupError, 'inscrites : vote, union'):
                fusion_process.fusion_method('demo_kind', 'rover')
            with self.assertRaisesRegex(LookupError, 'aucune méthode inscrite'):
                fusion_process.fusion_method('other_kind')
        self.assertIn('vote', fusion_process.fusion_methods(DataType.SEGMENTS),
                      'the Data world registers the vote of a timed text')
        self.assertIn('union', fusion_process.fusion_methods(DataType.DETECTIONS),
                      'the substrate registers the union of detections (2026-12-21)')
        app_pipeline('')                                    # loads the declarations
        fusing = {app for app, pipeline in APP_PIPELINES.items()
                  if any(spec.fuses_variations for spec in pipeline.ordered())}
        self.assertTrue(fusing, 'at least one app fuses its variations')
        for app in fusing:
            with self.subTest(app=app):
                # The types it can read, from what the app ALREADY declares : its evaluation (a timed
                # text), or the output port of an upstream of its fusion step (a typed document).
                pipeline = APP_PIPELINES[app]
                spec = evaluation_spec(app)
                kinds = ({DataType.SEGMENTS} if spec is not None and spec.result_segments else set()) | {
                    pipeline.output_type(pipeline.spec(up))
                    for up in pipeline.spec(fusion_process.FUSION_KEY).depends_on}
                readable = [kind for kind in kinds if fusion_process.fusion_methods(kind)]
                self.assertTrue(readable, f'{app} : a type of its result has a fusion function')
                for kind in readable:
                    self.assertTrue(callable(fusion_process._reader(app, kind)))
        with self.assertRaisesRegex(LookupError, 'ne déclare pas comment lire'):
            fusion_process._reader('transcriber', DataType.DETECTIONS)

    def test_a_wake_the_broker_rejects_is_sent_again_at_the_next_issue(self):
        """Revérification de la marche 3b (2026-12-13) : la cession n'est retirée de la mémoire du
        lancement qu'APRÈS l'envoi du réveil — un broker injoignable la laisse, et l'issue suivante
        réveille la card (sa réclamation est rendue)."""
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import open_launch, run_item_task
        task = _task()
        task.name = 'wama.demo.process_item'
        task.request.args, task.request.kwargs = [42], {'only': None}
        item = self._element('scheduler_wake_refused')
        processes = {key: (lambda key: lambda element, ctx: self.calls.append(key) or {})(key)
                     for key in ('plan', 'render')}
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch.object(batch_plan, 'must_yield',
                                  side_effect=lambda card, app, step, *_: 'wait' if step == 'render' else ''), \
                mock.patch('celery.current_app.send_task',
                           side_effect=[ConnectionError('broker down'), None]) as send, \
                mock.patch('wama.common.utils.task_skeleton._notify'):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes)
            card = self.model.objects.get(pk=item.pk)
            self.assertEqual(('AWAITING_RESOURCES', 1), (card.status, send.call_count))
            self.assertIn(batch_plan.YIELDED, open_launch(self.app, card.pk)[1])
            batch_plan.card_issue(card, self.app, 'ended')
            self.assertEqual(2, send.call_count, 'the next issue sends the wake again')
            self.assertNotIn(batch_plan.YIELDED, open_launch(self.app, card.pk)[1])

    def test_a_card_outside_a_worker_never_yields_and_plays_on(self):
        """Without a launch identity (a direct call) the card could never be woken: it plays on."""
        from wama.common.services import batch_plan
        task = _task()
        task.request.id = ''
        with mock.patch.object(batch_plan, 'must_yield', return_value='En attente dans le lot'):
            from wama.common.utils.task_skeleton import run_item_task
            item = self._element('scheduler_no_launch')
            with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
                run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                              pipeline=self.pipeline,
                              processes={'plan': lambda e, c: {}, 'render': lambda e, c: {}})
        self.assertEqual('SUCCESS', self.model.objects.get(pk=item.pk).status)

    def test_a_card_out_of_turn_yields_before_its_first_step_and_its_wake_does_not_ask_again(self):
        """A card that starts while its first step's round is not due (the queue does not know the
        lot's order) yields before playing anything ; woken, it plays : the wake has decided."""
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import run_item_task
        task = _task()
        task.name = 'wama.demo.process_item'
        item = self._element('scheduler_first_step')
        processes = {key: (lambda key: lambda element, ctx: self.calls.append(key) or {})(key)
                     for key in ('plan', 'render')}
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch.object(batch_plan, 'must_yield',
                                  side_effect=lambda card, app, step, *_: 'not yet' if step == 'plan' else ''), \
                mock.patch('celery.current_app.send_task'), \
                mock.patch('wama.common.utils.task_skeleton._notify'):
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes)
            self.assertEqual([], self.calls)
            self.assertEqual('AWAITING_RESOURCES', self.model.objects.get(pk=item.pk).status)
            task.request.retries = 1
            run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.pipeline, processes=processes)
        self.assertEqual(['plan', 'render'], self.calls)
        self.assertEqual('SUCCESS', self.model.objects.get(pk=item.pk).status)

    def test_in_optimized_mode_a_card_waits_until_the_loaded_model_has_served_the_lot(self):
        """`ROUTE §10.6` 4.5, step 3 — two cards whose steps load `family:plan` then
        `family:render`, the OPTIMIZED mode in their launch memory. The first card plays `plan`,
        then YIELDS (the second still needs the loaded model) and its own issue does not wake it ;
        the second plays its two steps without yielding, and its success wakes the first. Real
        lines, real launch memory : only who is in the lot and the model of each step are given."""
        from django.core.cache import cache
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import _launch_key, run_item_task
        first, second = self._element('scheduler_first'), self._element('scheduler_second')
        for card, launch in ((first, 'launch-first'), (second, 'launch-second')):
            self.model.objects.filter(pk=card.pk).update(task_id=launch)
            cache.set(_launch_key(self.app, card.pk),
                      {'task': launch, 'facts': {batch_plan.MODE: batch_plan.OPTIMIZED}}, 600)
        played = []
        processes = {key: (lambda key: lambda element, ctx: played.append((element.pk, key))
                           or {'models': [f'family:{key}']})(key) for key in ('plan', 'render')}
        lot = [first.pk, second.pk]

        def run(card, launch):
            task = _task()
            task.name, task.request.id = 'wama.demo.process_item', launch
            task.request.args, task.request.kwargs = [card.pk], {}
            run_item_task(task, app_id=self.app, model=self.model, item_id=card.pk,
                          pipeline=self.pipeline, processes=processes)

        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.common.services.process_pipeline.pipeline_of',
                           return_value=self.pipeline), \
                mock.patch.object(batch_plan, 'lot_cards', lambda item: list(
                    self.model.objects.filter(pk__in=lot).order_by('pk'))), \
                mock.patch.object(batch_plan, 'step_model',
                                  lambda pipeline, spec, card, facts, **_: f'family:{spec.key}'), \
                mock.patch('celery.current_app.send_task') as send, \
                mock.patch('wama.common.utils.task_skeleton._notify'):
            run(first, 'launch-first')
            self.assertEqual([(first.pk, 'plan')], played)
            self.assertEqual('family:plan', batch_plan.lot_state(first, self.app)[1],
                             'the loaded model is the one the last rendered line EMPLOYED')
            waiting = self.model.objects.get(pk=first.pk)
            self.assertEqual('AWAITING_RESOURCES', waiting.status)
            if any(f.name == 'error_message' for f in self.model._meta.get_fields()):
                self.assertTrue(waiting.error_message.startswith(
                    'En attente dans le lot : cycle de lot 2 sur 2'), waiting.error_message)
            send.assert_not_called()
            run(second, 'launch-second')
            self.assertEqual([(first.pk, 'plan'), (second.pk, 'plan'), (second.pk, 'render')],
                             played, 'the loaded model serves the lot before the next one')
            self.assertEqual('SUCCESS', self.model.objects.get(pk=second.pk).status)
            (call,) = send.call_args_list
            self.assertEqual(('launch-first', [first.pk]),
                             (call.kwargs['task_id'], call.kwargs['args']))


    # ── The modes in the skeleton (marche 4, 2026-12-14) ────────────────────────────────────────

    def test_the_mode_of_a_lot_gesture_travels_to_the_launch_memory_and_no_other_launch_keeps_it(self):
        from wama.common.services import batch_plan
        from wama.common.utils.process_control import begin_processing
        from wama.common.utils.task_skeleton import open_launch
        item = self._element('scheduler_gesture')
        seen = []

        def look(element, ctx):
            seen.append(open_launch(self.app, element.pk)[1])
            return {}
        chosen = batch_plan.gesture(batch_plan.AUTO, SimpleNamespace(pk=item.user_id))
        for gesture in (chosen, None):
            self.model.objects.filter(pk=item.pk).update(status='PENDING')
            begin_processing(self.model, item.pk, batch_mode=gesture)
            with mock.patch.object(batch_plan, 'must_yield', return_value=''):
                self._run(item, plan=look)
        first, second = seen
        self.assertEqual((batch_plan.AUTO, {'id': chosen['id'], 'user': item.user_id}),
                         (first[batch_plan.MODE], first[batch_plan.GESTURE]))
        self.assertNotIn(batch_plan.MODE, second, 'another launch plays sequential')

    def test_an_end_before_the_first_step_is_an_issue_for_the_lot(self):
        """A crash redelivery refused, a delayed report abandoned, a launch superseded before it
        starts : the card leaves its launch without playing — the cards of the lot that yielded
        may be waiting for it."""
        from wama.common.services import batch_plan
        for way in ('crash', 'abandoned', 'superseded'):
            with self.subTest(way=way):
                item = self._element(f'scheduler_early_{way}')
                task = _task()
                patches = [mock.patch.object(batch_plan, 'card_issue', return_value='')]
                if way == 'crash':
                    patches.append(mock.patch('wama.common.utils.process_control.refuse_crash_redelivery',
                                              return_value=True))
                elif way == 'abandoned':
                    task.request.retries = 1
                    self.model.objects.filter(pk=item.pk).update(status='FAILURE')
                else:
                    patches.append(mock.patch('wama.common.utils.task_skeleton._superseded',
                                              return_value=True))
                self.calls.clear()
                from contextlib import ExitStack
                from wama.common.utils.task_skeleton import run_item_task
                with ExitStack() as stack:
                    issue = stack.enter_context(patches[0])
                    for patch in patches[1:]:
                        stack.enter_context(patch)
                    stack.enter_context(mock.patch('wama.common.utils.task_skeleton.close_old_connections'))
                    run_item_task(task, app_id=self.app, model=self.model, item_id=item.pk,
                                  pipeline=self.pipeline,
                                  processes={'plan': lambda e, c: self.calls.append('plan'),
                                             'render': lambda e, c: {}})
                self.assertEqual([], self.calls)
                (call,) = issue.call_args_list
                self.assertEqual((item.pk, self.app, 'ended'), (call.args[0].pk, call.args[1], call.args[2]))

    def test_a_replaced_draw_is_what_the_launch_plays_next(self):
        """`play_model_choice` replaced a failing drawn model (marche 4) : the launch memory keeps
        the replacement, which the next steps read and the batch scheduler groups under."""
        from wama.common.utils.task_skeleton import open_launch
        seen = {}

        def plan(element, ctx):
            ctx.replace_setting_model('llm_model', 'family:second')
            seen['field'] = ctx.setting_model('llm_model')
            seen['facts'] = dict(open_launch(self.app, element.pk)[1])
            return {}
        self._run(self._element('scheduler_replaced'), plan=plan)
        self.assertEqual('family:second', seen['field'])
        self.assertEqual('family:second', seen['facts']['setting_model:llm_model'])

    def test_a_lot_yield_whose_launch_memory_is_lost_is_reconciled_and_no_other_wait(self):
        """A card that YIELDED in its lot waits for a wake kept in its launch memory alone ; lost
        (Redis restarted), nothing would take it up again : the reconciliation fails it, saying so.
        Counter-proofs : its memory still there, or a wait that is not a lot's (a service, kept by
        the broker), are left alone."""
        from django.core.cache import cache
        from wama.common.services import batch_plan
        from wama.common.utils.process_control import reconcile_orphaned_running
        from wama.common.utils.task_skeleton import _launch_key
        if not any(f.name == 'error_message' for f in self.model._meta.get_fields()):
            self.skipTest('the first adopter has no message field')
        task = _task()
        task.name, task.request.id = 'wama.demo.process_item', 'launch-lost'
        task.request.args, task.request.kwargs = [1], {}
        cards = {}
        for name in ('lost', 'kept', 'service'):
            item = self._element(f'scheduler_wait_{name}')
            self.model.objects.filter(pk=item.pk).update(task_id='launch-lost')
            cards[name] = item
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch.object(batch_plan, 'must_yield',
                                  side_effect=lambda card, app, step, *_: (
                                      'En attente dans le lot : cycle de lot 2 sur 2' if step == 'render' else '')), \
                mock.patch('celery.current_app.send_task'), \
                mock.patch('wama.common.utils.task_skeleton._notify'):
            for name in ('lost', 'kept'):
                from wama.common.utils.task_skeleton import run_item_task
                run_item_task(task, app_id=self.app, model=self.model, item_id=cards[name].pk,
                              pipeline=self.pipeline,
                              processes={'plan': lambda e, c: {}, 'render': lambda e, c: {}})
        self.model.objects.filter(pk=cards['service'].pk).update(
            status='AWAITING_RESOURCES', error_message='Installation de « X » en cours')
        cache.delete(_launch_key(self.app, cards['lost'].pk))
        cards = {name: self.model.objects.get(pk=item.pk) for name, item in cards.items()}
        self.assertEqual({'AWAITING_RESOURCES'}, {card.status for card in cards.values()})
        with mock.patch.object(batch_plan, 'card_issue'):
            self.assertEqual(1, reconcile_orphaned_running(
                list(cards.values()), snapshot={'workers': (), 'task_ids': ()},
                error_field='error_message'))
        after = {name: self.model.objects.get(pk=card.pk) for name, card in cards.items()}
        self.assertEqual('FAILURE', after['lost'].status)
        self.assertIn('Attente dans le lot interrompue', after['lost'].error_message)
        self.assertEqual(('AWAITING_RESOURCES', 'AWAITING_RESOURCES'),
                         (after['kept'].status, after['service'].status))


class InputsThePipelineBringsTest(SimpleTestCase):
    """EXTENDED inputs (2026-10-03): an upstream process can make one of the model's inputs out of
    another — the composer's `extract_score` turns the audio of a cover into the score YuE2
    follows. Derived from the declarations (port types of the `FunctionSpec`s, `available`), never
    rewritten by an app. A fictitious pipeline: extract (audio → score), plan (prompt → score),
    render (prompt + score)."""

    KEYS = ('demo_bridge.extract', 'demo_bridge.plan', 'demo_bridge.render', 'demo_bridge.output')

    def setUp(self):
        from wama.common.catalog.function_catalog import (FUNCTION_CATALOG, Binding, FunctionSpec,
                                                          PortSpec)

        def declare(key, inputs, outputs):
            FUNCTION_CATALOG[key] = FunctionSpec(
                key=key, name=key, description='', category='transform', binding=Binding.APP,
                app='demo_bridge', inputs=[PortSpec(k, t, optional=True) for k, t in inputs],
                outputs=[PortSpec(k, t) for k, t in outputs])
        declare(self.KEYS[0], [('work_audio', 'audio')], [('score', 'score')])
        declare(self.KEYS[1], [('prompt', 'prompt')], [('score', 'score')])
        declare(self.KEYS[2], [('prompt', 'prompt'), ('work_score', 'score')], [('audio', 'audio')])
        declare(self.KEYS[3], [('rendered', 'audio')], [('audio', 'audio')])
        self.addCleanup(lambda: [FUNCTION_CATALOG.pop(k, None) for k in self.KEYS])
        self.installed = True

    def _pipeline(self, extract_function='demo_bridge.extract', with_output=False):
        specs = [
            ProcessSpec('extract', function=extract_function, available=lambda: self.installed,
                        applies=lambda item, model: True),
            ProcessSpec('plan', function='demo_bridge.plan'),
            ProcessSpec('render', function='demo_bridge.render', depends_on=('extract', 'plan')),
        ]
        if with_output:
            specs.append(ProcessSpec('output', function='demo_bridge.output',
                                     depends_on=('render',)))
        return AppPipeline('demo_bridge', tuple(specs), label='Demo')

    def test_a_process_downstream_of_the_model_s_one_changes_nothing(self):
        """The composer's `output` process (format, quality) comes after the render: the model's
        process is no longer the last one, and the extended inputs must not move."""
        pipeline = self._pipeline(with_output=True)
        self.assertTrue({'work_audio', 'work_score'} <= pipeline.covering_inputs('work_audio'))
        self.assertEqual({'prompt', 'work_score', 'work_audio'},
                         pipeline.extended_inputs({'prompt', 'work_score'}))

    def test_a_model_that_follows_a_score_takes_the_audio_the_score_is_extracted_from(self):
        pipeline = self._pipeline()
        self.assertEqual({'work_audio', 'work_score'}, pipeline.covering_inputs('work_audio'))
        self.assertEqual({'prompt', 'work_score', 'work_audio'},
                         pipeline.extended_inputs({'prompt', 'work_score'}))

    def test_a_model_without_the_bridged_port_gains_nothing(self):
        self.assertEqual({'prompt'}, self._pipeline().extended_inputs({'prompt'}))

    def test_an_upstream_that_feeds_a_required_input_extends_no_model(self):
        """Every model of the render reads its prompt: an upstream that turns the cover audio into
        words of the prompt (the composer's lyrics of the input, 2026-11-04) says nothing about
        WHICH model takes the audio. Until 2026-11-07 it made every model accept it — the
        bidirectional filter was dead, « auto » drew for a cover a model that ignores the audio."""
        from wama.common.catalog.function_catalog import (FUNCTION_CATALOG, Binding, FunctionSpec,
                                                          PortSpec)
        keys = ('demo_bridge.lyrics', 'demo_bridge.sing')
        for key, inputs, outputs in (
                (keys[0], [PortSpec('work_audio', 'audio')], [PortSpec('lyrics', 'prompt')]),
                (keys[1], [PortSpec('prompt', 'prompt'),
                           PortSpec('work_score', 'score', optional=True)],
                 [PortSpec('audio', 'audio')])):
            FUNCTION_CATALOG[key] = FunctionSpec(
                key=key, name=key, description='', category='transform', binding=Binding.APP,
                app='demo_bridge', inputs=inputs, outputs=outputs)
        self.addCleanup(lambda: [FUNCTION_CATALOG.pop(k, None) for k in keys])
        pipeline = AppPipeline('demo_bridge', (
            ProcessSpec('lyrics', function=keys[0]),
            ProcessSpec('render', function=keys[1], depends_on=('lyrics',)),
        ), label='Demo')
        self.assertEqual({'work_audio'}, pipeline.covering_inputs('work_audio'))
        self.assertEqual({'prompt'}, pipeline.extended_inputs({'prompt'}))

    def test_an_unavailable_upstream_extends_nothing_and_does_not_take_place(self):
        self.installed = False
        pipeline = self._pipeline()
        self.assertEqual({'work_audio'}, pipeline.covering_inputs('work_audio'))
        self.assertNotIn('work_audio', pipeline.extended_inputs({'prompt', 'work_score'}))
        self.assertEqual(['plan', 'render'], _keys(pipeline.applicable(_Element(), 'any')))

    def test_an_availability_that_cannot_be_read_counts_as_no(self):
        def broken():
            raise RuntimeError('catalogue down')
        spec = ProcessSpec('extract', available=broken)
        self.assertFalse(AppPipeline.can_run(spec))

    def test_a_process_whose_function_is_not_declared_yields_the_port_alone(self):
        pipeline = self._pipeline(extract_function='demo_bridge.nowhere')
        self.assertEqual({'work_audio'}, pipeline.covering_inputs('work_audio'))

    def test_availability_never_reaches_the_manifest(self):
        declared = [node['process'] for node in self._pipeline().graph()['nodes']]
        self.assertTrue(all('available' not in p for p in declared), declared)


class ADuplicateStartsWithoutWhatItsProcessesWroteTest(TestCase):
    """`duplicate_instance` + `AppPipeline.produced_fields` (2026-10-21) : a copy SHARES what the
    user gave (the brick's contract) and starts without what the source's processes WROTE — the
    declared output of a process that takes place, or that one of its lines rendered. Every app's
    views copied these lists by hand, twice (card view, batch factory), and they had drifted
    (`parts_score`). A declared output is not always a result: the audio of an avatarizer job is
    `speak`'s output in « pipeline » mode, and the user's own audio in « standalone » mode."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from wama.common.catalog.function_catalog import load_all
        load_all()
        self.user = get_user_model().objects.create_user('duplicate_produced', password='x')

    def _filled(self, model, **fields):
        item = _instance(model, self.user)
        names = [f.name for f in model._meta.concrete_fields
                 if f.get_internal_type() in ('FileField', 'ImageField')]
        model.objects.filter(pk=item.pk).update(
            **{n: f'users/{self.user.pk}/{n}_{item.pk}.bin' for n in names}, **fields)
        item.refresh_from_db()
        return item, names

    def test_every_app_with_a_pipeline_drops_what_it_produced_and_shares_the_rest(self):
        from wama.common.utils.preview_registry import PreviewRegistry
        from wama.common.utils.queue_duplication import duplicate_instance
        produced_somewhere = []
        for app, pipeline in APP_PIPELINES.items():
            model = PreviewRegistry.get_model(app)
            if model is None:
                continue
            with self.subTest(app=app):
                item, names = self._filled(model)
                produced = pipeline.produced_fields(item)
                copy = duplicate_instance(item)
                self.assertEqual([], [n for n in produced if getattr(copy, n)],
                                 'the copy keeps a result of the source')
                self.assertEqual([], [n for n in names if n not in produced
                                      and getattr(copy, n).name != getattr(item, n).name],
                                 'the copy lost something the user gave')
                produced_somewhere += produced
        self.assertTrue(produced_somewhere, 'nothing produced anywhere: the guard measures nothing')

    def test_the_avatar_s_audio_goes_when_spoken_and_stays_when_given(self):
        from wama.avatarizer.models import AvatarJob
        from wama.common.utils.queue_duplication import duplicate_instance
        spoken, _ = self._filled(AvatarJob, mode='pipeline')
        given, _ = self._filled(AvatarJob, mode='standalone')
        self.assertFalse(duplicate_instance(spoken).audio_input, 'the TTS audio is a result')
        self.assertEqual(given.audio_input.name, duplicate_instance(given).audio_input.name,
                         "the user's own audio is an input: the copy keeps it")

    def test_an_old_result_goes_even_when_its_process_no_longer_takes_place(self):
        from wama.common.utils.queue_duplication import duplicate_instance
        from wama.transcriber.models import Transcript
        item, _ = self._filled(Transcript, level_speech=False, preprocess_audio=False)
        process_runs.succeed(item, 'level', output_ref=item.leveled_audio.name)
        self.assertIn('leveled_audio', APP_PIPELINES['transcriber'].produced_fields(item))
        self.assertFalse(duplicate_instance(item).leveled_audio)

    def test_no_duplicate_list_names_a_field_the_pipeline_derives(self):
        """One path: a view's `clear_fields` / `output_fields` names only what no process declares
        (a text, an error message) — never a declared output, which the brick derives. Held on the
        app's views AND on the views the GENERATOR renders from its manifest (the sandbox twins) :
        `views_gen.champs_sortie` derived its own list until 2026-10-22."""
        import ast
        from pathlib import Path
        from django.conf import settings
        from wama.common.manifests.codegen.views_gen import render_views
        from wama.common.manifests.ingest import extract
        from wama.common.sandbox import sandbox_labels
        twins = set(sandbox_labels())
        found, generated = [], 0
        for app, pipeline in APP_PIPELINES.items():
            if app in twins:
                continue
            declared = {f for spec in pipeline.specs for f in spec.outputs}
            views = Path(settings.BASE_DIR) / 'wama' / app / 'views.py'
            if not declared or not views.exists():
                continue
            rendered, _why = render_views(extract('app', app))
            generated += bool(rendered)
            for origin, source in (('app', views.read_text(encoding='utf-8')),
                                   ('généré', rendered or '')):
                for node in ast.walk(ast.parse(source)):
                    if isinstance(node, ast.keyword) and node.arg in ('clear_fields',
                                                                     'output_fields'):
                        try:
                            listed = set(ast.literal_eval(node.value))
                        except ValueError:
                            found.append(f'{app} ({origin}): {node.arg} non littéral '
                                         f'({ast.unparse(node.value)})')
                            continue
                        found += [f'{app} ({origin}): {node.arg} nomme {f}'
                                  for f in sorted(listed & declared)]
        self.assertTrue(generated, 'no generated views: the generator side measures nothing')
        self.assertEqual([], found)


class EveryAppPipelineTest(SimpleTestCase):
    """Generic guard over EVERY pipeline an app registers (`APP_PIPELINES`) — written once, it
    holds for the next app without a test per app. What the cam_analyzer guards for its own
    registry (`tests_pass_registry.PipelineManifesteTest`), held here for the common one."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG, load_all
        load_all()
        cls.catalogue = FUNCTION_CATALOG
        cls.pipelines = dict(APP_PIPELINES)

    def test_the_fleet_is_measured(self):
        self.assertIn('composer', self.pipelines)

    def test_every_domain_of_an_app_that_reserves_processes_has_its_own(self):
        """A pipeline that reserves processes to domains (`ProcessSpec.domains`) leaves no declared
        domain without a process: a card of that domain would have nothing to run."""
        from wama.common.utils.app_modes import get_domains
        measured, empty = 0, []
        for app, pipeline in sorted(self.pipelines.items()):
            if not any(spec.domains for spec in pipeline.specs):
                continue
            measured += 1
            for domain in get_domains(app):
                if not any(not spec.domains or domain['id'] in spec.domains
                           for spec in pipeline.specs):
                    empty.append(f"{app}:{domain['id']}")
        self.assertEqual([], empty)
        self.assertTrue(measured, 'no pipeline reserves a process to a domain: nothing measured')

    def test_a_card_with_a_switch_or_a_check_passes_its_settings_route_to_the_strip(self):
        """The checkbox of an optional process (`ProcessSpec.toggle`) and the « Relancer avec »
        of a short check (`checks`) are only drawn with `settings_url` (`_card_processes.html`).
        2026-10-26 : the composer card did not pass it — its « Partition de sortie » could only
        be switched on in the settings. Every app whose pipeline declares one passes it, from
        every template of its own that includes the strip. A sandbox TWIN carries what the
        generator emitted when it was generated : the generator is held by
        `tests_codegen_templates.EmissionsDuGabaritTest`, the twins follow at their next
        regeneration (the rule of `tests_process_watched`)."""
        import re
        from django.conf import settings
        from wama.common.sandbox import sandbox_labels
        root = Path(settings.BASE_DIR) / 'wama'
        twins = set(sandbox_labels())
        missing, measured = [], 0
        for app, pipeline in sorted(self.pipelines.items()):
            if app in twins or not any(spec.toggle or spec.checks for spec in pipeline.specs):
                continue
            templates = root / app / 'templates'
            for path in (templates.rglob('*.html') if templates.exists() else ()):
                for line in path.read_text(encoding='utf-8').splitlines():
                    if re.search(r"\{%\s*include\s+'common/_card_processes\.html'", line):
                        measured += 1
                        if 'settings_url=' not in line:
                            missing.append(f'{path.relative_to(root)}')
        self.assertGreaterEqual(measured, 4, 'the guard reads no card')
        self.assertEqual([], missing)

    def test_each_process_is_a_function_of_the_catalogue_bound_to_its_app(self):
        from wama.common.catalog.function_catalog import Binding
        for app, pipeline in self.pipelines.items():
            for spec in pipeline.specs:
                with self.subTest(app=app, process=spec.key):
                    function = self.catalogue.get(pipeline.function_key(spec))
                    self.assertIsNotNone(function, 'a process without a FunctionSpec is no node')
                    self.assertEqual((Binding.APP, app), (function.binding, function.app))

    def test_the_manifest_is_valid_and_carries_the_world_the_app_states(self):
        from wama.common.app_registry import app_world
        from wama.common.manifests.ingest import extract, validate
        for app, pipeline in self.pipelines.items():
            with self.subTest(app=app):
                manifest = extract('pipeline', app)
                self.assertIsNotNone(manifest, 'the registry is not a pipeline source')
                self.assertEqual([], list(validate(manifest) or []))
                self.assertEqual(app_world(app), manifest['world'])
                self.assertEqual([spec.key for spec in pipeline.specs],
                                 [node['id'] for node in manifest['body']['nodes']])

    def test_the_exported_manifest_is_the_one_of_the_corpus(self):
        """The versioned file must be what the registry gives TODAY, and the export command must
        see the pipeline — or the corpus loses it silently (`--check` would say « up to date »)."""
        import json
        from django.conf import settings
        from wama.common.management.commands.manifest_export import _pipeline_keys
        from wama.common.manifests.ingest import extract
        from wama.common.sandbox import sandbox_labels
        twins = set(sandbox_labels())
        for app in self.pipelines:
            if app in twins:
                # A sandbox twin is never versioned (`non_sandbox_apps`): the corpus holds real
                # apps. Its pipeline must stay OUT of the export instead.
                self.assertNotIn(app, _pipeline_keys())
                continue
            with self.subTest(app=app):
                self.assertIn(app, _pipeline_keys())
                written = Path(settings.BASE_DIR) / 'manifests' / 'pipelines' / f'{app}.json'
                self.assertTrue(written.exists(), 'the pipeline is not in the corpus')
                corpus = json.loads(written.read_text(encoding='utf-8'))
                live = extract('pipeline', app)
                self.assertEqual(corpus['body'], live['body'])

    def test_opened_in_the_studio_and_saved_unchanged_it_gives_the_card_the_same_pipeline(self):
        """ROUTE §10.6 3.2bis : a card whose pipeline is opened in the studio (the canvas form of
        the manifest) and saved as it is receives the DECLARED pipeline itself — the same object,
        not an equal copy. That is what makes the extended pipeline unable to change a card nobody
        adjusted."""
        from wama.common.manifests.builtin.pipeline import body_to_graph
        from wama.common.manifests.ingest import extract
        for app, pipeline in self.pipelines.items():
            with self.subTest(app=app):
                self.assertIs(pipeline, pipeline.extended(pipeline.graph()))
                opened = body_to_graph(extract('pipeline', app)['body'])
                self.assertIs(pipeline, pipeline.extended(opened))

    def test_it_opens_in_the_studio_and_each_link_lands_on_a_port(self):
        """« One representation, two editors »: the canvas form, with each dependency resolved
        to the input port whose type matches what the upstream process gives."""
        from wama.common.manifests.builtin.pipeline import body_to_graph
        from wama.common.manifests.ingest import extract
        for app, pipeline in self.pipelines.items():
            with self.subTest(app=app):
                graph = body_to_graph(extract('pipeline', app)['body'])
                self.assertEqual([spec.key for spec in pipeline.specs],
                                 [node['id'] for node in graph['nodes']])
                for link in graph['links']:
                    self.assertTrue(link['to_port'], f"{link['from']} -> {link['to']} has no port")

    @staticmethod
    def _common_readers():
        """The COMMON processes whose brick asks for the kept ranges of whatever file it is given."""
        import importlib

        from wama.common.manifests.codegen.pipeline_decl import COMMON_PROCESSES
        return {key for key, said in COMMON_PROCESSES.items() if said.get('renders') and 'ctx.kept_ranges(' in Path(
            importlib.import_module(said['renders'][0]).__file__).read_text(encoding='utf-8')}

    def test_a_common_process_that_reads_the_cut_is_stated_so_wherever_it_is_used(self):
        """2026-12-30 : the montage followed the masks of the card, and its manifest did not say so ; masking a passage after
        a render left it « up to date », and the page said the cut was not received."""
        readers, found = self._common_readers(), 0
        for path in sorted((Path(settings.BASE_DIR) / 'manifests').glob('**/pipelines/*.json')):
            for node in json.loads(path.read_text(encoding='utf-8'))['body'].get('nodes') or ():
                if node.get('id') in readers:
                    with self.subTest(manifest=path.name, process=node['id']):
                        self.assertTrue((node.get('process') or {}).get('cut_inputs'))
                    found += 1
        self.assertTrue(found, 'nothing measured')

    def test_a_process_that_receives_a_cut_input_reads_it_through_the_skeleton(self):
        """2026-11-29 (`ROUTE §10.7.14 ⑱`) : a process that states `cut_inputs` gets the cut only
        if its glue reads the kept ranges of the port through the skeleton (`ctx.kept_ranges`) —
        a glue that does not would process the whole file while the page says the cut is received.
        Each stated port is one the app declares ; a twin follows at its next regeneration."""
        import ast
        import sys
        from wama.common.catalog.function_catalog import resolve_impl
        from wama.common.sandbox import sandbox_labels
        from wama.common.utils.port_fields import registered, registered_table
        twins = set(sandbox_labels())
        ports = {}
        for label, stated in [*registered().items(), *registered_table().items()]:
            ports.setdefault(label.split('.')[0], set()).update(stated)
        measured = 0
        for app, pipeline in sorted(self.pipelines.items()):
            # A common process reads by a variable, in its own module : the test just above holds its manifests.
            stated = sorted({port for spec in pipeline.specs if spec.key not in self._common_readers() for port in spec.cut_inputs})
            if not stated or app in twins:
                continue
            for spec in pipeline.specs:
                for port in spec.cut_inputs:
                    with self.subTest(app=app, process=spec.key, port=port):
                        self.assertIn(port, ports.get(app, set()), 'a port the app does not declare')
            # The module of the app's task : its glues live there.
            task = resolve_impl(self.catalogue[pipeline.function_key(pipeline.specs[0])].impl)
            source = Path(sys.modules[task.__module__].__file__).read_text(encoding='utf-8')
            read = sorted({
                node.args[0].value for node in ast.walk(ast.parse(source))
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == 'kept_ranges' and node.args
                and isinstance(node.args[0], ast.Constant)})
            measured += 1
            self.assertEqual(stated, read, f'{app} : stated in `cut_inputs` vs read by its glue')
        self.assertTrue(measured, 'no pipeline receives a cut input: nothing measured')


# ── ROUTE §10.6 3.2bis, marches 2 et 3 (2026-11-11) — the card CARRIES its pipeline ─────────────

class _MemoryWorkStore:
    """A work store kept in memory — the contract of `function_process.register_work_store`, so
    the substrate is tested without any world. The file is TOUCHED : a line keeps its address,
    and a lost file is a lost output (`process_runs.output_lost`)."""

    extension = '.mem'

    def __init__(self):
        self.tables = {}
        self.bases = {}

    def write(self, path, name, frame, base=None):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).touch()
        self.tables.setdefault(os.path.normpath(str(path)), {})[name] = frame
        self.bases[name] = base
        return {'table': name, 'fingerprint': f"{name}:{frame.df.to_csv(index=False)}"}

    def read(self, path, table):
        return self.tables[os.path.normpath(str(path))][table]


def _card_functions():
    """Two PURE functions of the catalogue (table → table) and one bound to an app — registered
    for the test, removed by the caller."""
    import pandas as pd
    from wama.common.catalog.data_types import TypedFrame
    from wama.common.catalog.function_catalog import (FUNCTION_CATALOG, Binding, FunctionSpec,
                                                      ParamSpec, PortSpec)

    def scaled(frame, factor=2.0):
        return TypedFrame(frame.df.assign(value=frame.df['value'] * factor), 'table')

    def total(frame):
        return TypedFrame(pd.DataFrame({'total': [float(frame.df['value'].sum())]}), 'table')

    specs = {
        'demo_card_glue.scaled': FunctionSpec(
            key='demo_card_glue.scaled', name='scaled', description='', category='transform',
            fn=scaled, inputs=[PortSpec('rows', 'table')], outputs=[PortSpec('rows', 'table')],
            params=[ParamSpec('factor', 'float', default=2.0)]),
        'demo_card_glue.total': FunctionSpec(
            key='demo_card_glue.total', name='total', description='', category='aggregate',
            fn=total, inputs=[PortSpec('rows', 'table')], outputs=[PortSpec('total', 'table')]),
        'demo_card_glue.job': FunctionSpec(
            key='demo_card_glue.job', name='job', description='', category='transform',
            binding=Binding.APP, impl='nowhere:task', inputs=[PortSpec('rows', 'table')]),
    }
    FUNCTION_CATALOG.update(specs)
    return specs


class ACardCarriesItsPipelineTest(TestCase):
    """Marche 2 : what a card ADDS to its declared pipeline is kept on a common table addressed like
    `ProcessRun` (`PipelineExtension`, `card_pipelines`) — only the addition, recomposed with the
    declared pipeline of the MOMENT by `extended` ; `pipeline_of(item)` gives it ; it follows a
    duplication, goes with the card, and an orphan is swept."""

    def setUp(self):
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG
        self.app, self.model = _adopters()[0]
        self.declared = AppPipeline(self.app, (
            ProcessSpec('plan'), ProcessSpec('render', depends_on=('plan',)),
        ), label='Demo')
        from wama.common.services.process_pipeline import _load_declarations
        _load_declarations()      # restored as it is NOW : the fleet stays for the next tests
        patched = mock.patch.dict(APP_PIPELINES, {self.app: self.declared})
        patched.start()
        self.addCleanup(patched.stop)
        for key in _card_functions():
            self.addCleanup(FUNCTION_CATALOG.pop, key, None)
        self.user = get_user_model().objects.create_user('card_pipeline', password='x')

    def _graph(self, factor=3):
        graph = self.declared.graph()
        graph['nodes'].append({'id': 'scaled', 'app': 'function:demo_card_glue.scaled',
                               'params': {'factor': factor}})
        graph['links'].append({'from': 'render', 'to': 'scaled', 'to_port': None})
        return graph

    def _card(self):
        return _instance(self.model, self.user)

    def test_the_card_keeps_only_what_it_adds_and_pipeline_of_gives_it(self):
        from wama.common.models import PipelineExtension
        from wama.common.services import card_pipelines
        from wama.common.services.process_pipeline import pipeline_of
        item = self._card()
        self.assertIs(self.declared, pipeline_of(item), 'nothing added : the declared pipeline')
        card_pipelines.set_added(item, self._graph(), source={'type': 'studio', 'ref': '12'})
        row = PipelineExtension.objects.get(**card_pipelines.address(item))
        self.assertEqual((['scaled'], {'type': 'studio', 'ref': '12'}),
                         ([n['id'] for n in row.body['nodes']], row.source))
        self.assertEqual(['render'], [l['from'] for l in row.body['links']],
                         'a declared process is not copied, only the link that reaches the addition')
        fresh = self.model.objects.get(pk=item.pk)
        card_pipeline = pipeline_of(fresh)
        self.assertIs(self.declared, card_pipeline.base)
        self.assertEqual((['plan', 'render', 'scaled'], {'factor': 3}),
                         (_keys(card_pipeline.ordered()), card_pipeline.added_params['scaled']))
        self.assertIs(card_pipeline, pipeline_of(fresh), 'built once per instance')

    def test_saving_the_declared_pipeline_as_it_is_removes_the_addition(self):
        from wama.common.models import PipelineExtension
        from wama.common.services import card_pipelines
        item = self._card()
        card_pipelines.set_added(item, self._graph())
        self.assertIs(self.declared, card_pipelines.set_added(item, self.declared.graph()))
        self.assertFalse(PipelineExtension.objects.filter(**card_pipelines.address(item)).exists())

    def test_a_refused_addition_is_named_and_nothing_is_kept(self):
        from wama.common.models import PipelineExtension
        from wama.common.services import card_pipelines
        item = self._card()
        graph = self._graph()
        graph['links'].append({'from': 'scaled', 'to': 'plan', 'to_port': None})
        with self.assertRaisesMessage(ValueError, 'jamais avant ni entre'):
            card_pipelines.set_added(item, graph)
        self.assertFalse(PipelineExtension.objects.exists())

    def test_an_addition_that_no_longer_composes_fails_its_launch_by_name(self):
        """An app evolution can make an addition invalid (an added key now declared) : the card is
        read with its declared pipeline, and a launch fails SAYING it (`strict`)."""
        from wama.common.models import PipelineExtension
        from wama.common.services import card_pipelines
        item = self._card()
        PipelineExtension.objects.create(
            **card_pipelines.address(item),
            body={'nodes': [{'id': 'render', 'kind': 'function',
                             'function': 'demo_card_glue.scaled', 'params': {}}], 'links': []})
        self.assertIs(self.declared, card_pipelines.card_pipeline(item, self.declared))
        card_pipelines.release(item)
        with self.assertRaisesMessage(ValueError, 'ne se compose plus'):
            card_pipelines.card_pipeline(item, self.declared, strict=True)

    def test_the_addition_follows_a_duplicate_and_goes_with_the_card(self):
        from wama.common.models import PipelineExtension
        from wama.common.services import card_pipelines
        from wama.common.utils.queue_duplication import duplicate_instance, release_card_files
        item = self._card()
        card_pipelines.set_added(item, self._graph(factor=5))
        copy = duplicate_instance(item)
        self.assertEqual({'factor': 5}, card_pipelines.added(copy)['nodes'][0]['params'])
        release_card_files(item)
        self.assertFalse(PipelineExtension.objects.filter(**card_pipelines.address(item)).exists())
        self.assertTrue(PipelineExtension.objects.filter(**card_pipelines.address(copy)).exists())

    def test_an_orphan_addition_is_swept_with_the_orphan_lines(self):
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.models import PipelineExtension
        from wama.common.services import card_pipelines
        item = self._card()
        card_pipelines.set_added(item, self._graph())
        address = card_pipelines.address(item)
        self.model.objects.filter(pk=item.pk)._raw_delete('default')   # an ordinary deletion takes them along
        PipelineExtension.objects.filter(**address).update(
            updated_at=timezone.now() - timedelta(seconds=process_runs.ORPHAN_GRACE_SECONDS + 60))
        self.assertGreaterEqual(process_runs.forget_orphans(dry_run=True)['orphans'], 1)
        self.assertTrue(PipelineExtension.objects.filter(**address).exists(), 'dry run')
        process_runs.forget_orphans()
        self.assertFalse(PipelineExtension.objects.filter(**address).exists())

    def test_a_page_reads_the_additions_of_all_its_cards_in_one_query(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from wama.common.services import card_pipelines
        from wama.common.services.process_pipeline import pipeline_of, preload
        cards = [self._card() for _ in range(3)]
        card_pipelines.set_added(cards[1], self._graph())
        page = [self.model.objects.get(pk=c.pk) for c in cards]
        with CaptureQueriesContext(connection) as queries:
            preload(page)
            pipelines = [pipeline_of(c) for c in page]
        self.assertEqual(2, len(queries), [q['sql'][:80] for q in queries])
        self.assertEqual([False, True, False], [p is not self.declared for p in pipelines])


def _composing_surfaces() -> list:
    """Every preview surface whose pipeline has a process that COMPOSES the derived cards of a card
    (`ProcessSpec.composes_derived` naming a setting) and whose cards derive from one another —
    `(app, model, setting)`, read from the registries, never named : a generated twin that declares
    it is tried like the app it mirrors."""
    from wama.common.services.process_pipeline import app_pipeline
    from wama.common.utils.preview_utils import PreviewRegistry
    found = []
    for app in sorted(PreviewRegistry.list_registered()):
        model = PreviewRegistry.get_model(app)
        pipeline = app_pipeline(app)
        if model is None or pipeline is None:
            continue
        if not any(f.name == 'derived_from' for f in model._meta.get_fields()):
            continue
        setting = next((s.composes_derived for s in pipeline.specs if s.composes_derived), '')
        if setting:
            found.append((app, model, setting))
    return found


def _on_each_composing_surface(test):
    """Runs the test once per composing surface, each with its own source card and part."""
    import functools

    @functools.wraps(test)
    def run(self):
        for app, model, setting in self.surfaces:
            with self.subTest(app=app):
                self._arrange(app, model, setting)
                test(self)
    return run


class WhatADerivedCardIsTest(SimpleTestCase):
    """2026-12-21 (`WAMA_QUALITE §10.12.1`, Fabien : « Ok pour le rôle variation: ») : the SORT of a
    derived card is read on its role — an extract, a variation, a part — by ONE reading
    (`derived_cards.role_kind`) ; `derived_relation` (a column) was dropped on 2026-12-09. Every role
    the common writers give fits the column and carries no separator of a typed list (turning a
    card off writes it in one, `part_names`)."""

    def test_the_sort_of_a_derived_card_is_read_on_its_role(self):
        from wama.common.utils import derived_cards as d
        self.assertEqual(d.SEGMENT, d.role_kind(d.segment_role(3, 7)))
        self.assertEqual(d.SEGMENT, d.role_kind(d.segments_role([(0, 1), (4, 10)])))
        self.assertEqual(d.VARIATION, d.role_kind(d.variation_role('transcriber:whisper-large-v3')))
        self.assertEqual(d.PART, d.role_kind('drums'), 'a part produced by a process of its source')
        self.assertEqual('', d.role_kind(''), 'a card that derives from nothing')

    def test_a_variation_is_named_by_its_values_and_the_same_values_give_the_same_role(self):
        from wama.common.utils import derived_cards as d
        role = d.variation_role('transcriber:whisper-large-v3', [('vad_mode', 'silero')])
        self.assertEqual('variation:transcriber:whisper-large-v3&vad_mode=silero', role)
        self.assertEqual(role, d.variation_role('transcriber:whisper-large-v3', [('vad_mode', 'silero')]),
                         'its identity : relaunching the source reuses the same card')
        self.assertNotEqual(role, d.variation_role('transcriber:whisper-large-v3', [('vad_mode', 'off')]))

    def test_every_role_fits_its_column_and_carries_no_separator_of_a_typed_list(self):
        from wama.common.utils import derived_cards as d
        long_key = 'huggingface:' + 'linagora/linto_stt_fr_fastconformer_pc' * 3
        roles = [d.segment_role(0, 12345.678), d.segments_role([(i, i + 1) for i in range(40)]),
                 d.variation_role(long_key, [('hotwords', 'a, b; c\nd')]),
                 d.variation_role(long_key + 'x', [('hotwords', 'a, b; c\nd')])]
        for role in roles:
            with self.subTest(role=role):
                self.assertLessEqual(len(role), d.ROLE_MAX)
                self.assertEqual([role], d.part_names(role), 'one name, never split')
        self.assertNotEqual(roles[2], roles[3], 'cut to its column, its values keep it apart')
        self.assertEqual(d.VARIATION, d.role_kind(roles[2]))

    def test_a_variation_says_its_model_by_its_short_name_and_a_part_its_role(self):
        from wama.common.utils import derived_cards as d
        with mock.patch('wama.common.app_about.short_name', return_value='Whisper large v3'):
            self.assertEqual('Whisper large v3 · vad_mode=silero', d.role_label(
                d.variation_role('transcriber:whisper-large-v3', [('vad_mode', 'silero')])))
        self.assertEqual('drums', d.role_label('drums'))
        self.assertEqual('Extrait 0:03 – 0:07', d.role_label(d.segment_role(3, 7)))

    def test_one_variation_per_combination_of_the_values_auto_drawn_into_several_models(self):
        """Palier 2 (2026-12-21): every setting held in SEVERAL values multiplies the variations; the
        catalogue setting that holds « auto » is drawn into several models (`draw_several`)."""
        from wama.common.utils import derived_cards as d
        source = SimpleNamespace(_meta=SimpleNamespace(app_label='app'), user=None,
                                 model=['s:one', 'auto'], mode=['fast', 'slow'], other='kept')
        schema = [{'name': 'model', 'several': True, 'options_source': 'catalog'},
                  {'name': 'mode', 'several': True}, {'name': 'other', 'several': True}]
        with mock.patch('wama.common.utils.auto_model.draw_several',
                        return_value=['s:one', 's:two']) as draw:
            parts = d.variation_parts(source, schema)
        self.assertEqual(['model'], [call.kwargs['field'] for call in draw.call_args_list])
        self.assertEqual([d.variation_role('s:one', [('mode', 'fast')]),
                          d.variation_role('s:one', [('mode', 'slow')]),
                          d.variation_role('s:two', [('mode', 'fast')]),
                          d.variation_role('s:two', [('mode', 'slow')])], [role for role, _ in parts])
        self.assertEqual({'model': 's:two', 'mode': 'slow'}, parts[-1][1])
        source.model, source.mode = 's:one', 'fast'
        self.assertEqual([], d.variation_parts(source, schema), 'one value each: no variation')

    def test_a_setting_that_combines_its_auto_makes_it_one_variation_never_a_draw(self):
        """`Param.auto_combines` (2026-12-23, decisions of Fabien of 09/12 and 23/12 — the
        Anonymizer combines its detectors IN the card): `["auto"]` alone holds nothing several (the
        card plays its combination, no lot) ; mixed with checked models, « auto » is ONE variation
        that keeps `["auto"]`, and nothing is drawn. Counter-check: without the option, it is drawn."""
        from wama.common.utils import derived_cards as d
        schema = [{'name': 'model', 'several': True, 'options_source': 'catalog',
                   'auto_combines': True}]
        source = SimpleNamespace(_meta=SimpleNamespace(app_label='app'), user=None, model=['auto'])
        with mock.patch('wama.common.utils.auto_model.draw_several') as draw:
            self.assertEqual({}, d.several_settings(source, schema))
            self.assertEqual([], d.variation_parts(source, schema), '["auto"] alone: no lot')
            source.model = ['s:one', 'auto']
            parts = d.variation_parts(source, schema)
        draw.assert_not_called()
        self.assertEqual([d.variation_role('s:one'), d.variation_role('auto')],
                         [role for role, _ in parts])
        self.assertEqual({'model': ['auto']}, parts[1][1], 'the combining variation keeps the list')
        self.assertEqual({}, d.several_settings(SimpleNamespace(model=['auto']), schema),
                         'that variation holds nothing several: it never derives variations itself')
        schema[0]['auto_combines'] = False
        with mock.patch('wama.common.utils.auto_model.draw_several', return_value=['s:two']) as draw:
            self.assertEqual({'model': ['auto']}, d.several_settings(
                SimpleNamespace(model=['auto']), schema))
            d.variation_parts(SimpleNamespace(_meta=source._meta, user=None, model=['auto']), schema)
        draw.assert_called_once()

    def test_a_copied_variation_is_marked_and_still_says_its_values(self):
        from wama.common.utils import derived_cards as d
        role = d.variation_role('s:one', [('mode', 'fast')])
        self.assertEqual(role, d.variation_base(f'{role}{d.COPY_MARK}2'))
        self.assertEqual('drums #2', d.variation_base('drums #2'), 'only a variation carries the mark')
        with mock.patch('wama.common.app_about.short_name', return_value='One'):
            self.assertEqual('One · mode=fast (copie 2)', d.role_label(f'{role}{d.COPY_MARK}2'))


class VariationsOfACardTest(TestCase):
    """Palier 2 of marche 7 (2026-12-21, `WAMA_QUALITE §10.12.1` points 3-4, D-c): for EVERY app whose
    element carries `DerivedCardMixin` and a setting that keeps several values — no app named — the
    variations are born from the values, reused on a second derivation, keep what distinguishes them
    from the batch gestures, and ⧉ of a variation gives a new variation of the family."""

    def _surfaces(self, user):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.models import DerivedCardMixin
        from wama.common.utils.derived_cards import element_schema
        from wama.common.utils.param_schema import _pget
        from wama.common.utils.preview_registry import PreviewRegistry
        out = []
        for app in APP_CATALOG:
            model = PreviewRegistry.get_model(app)
            if model is None or not issubclass(model, DerivedCardMixin):
                continue
            item = _instance(model, user)
            names = [_pget(p, 'name') for p in element_schema(item)
                     if _pget(p, 'several') and _pget(p, 'options_source') == 'catalog']
            if names:
                out.append((app, model, item, names[0]))
        return out

    def test_variations_are_born_reused_protected_and_copied_as_variations(self):
        from django.urls import reverse
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.services.process_pipeline import inapplicable_settings
        from wama.common.utils import derived_cards as d
        from wama.common.utils.batch_common import batch_of
        user = get_test_user()
        self.client.force_login(user)
        surfaces = self._surfaces(user)
        self.assertTrue(surfaces, 'no app keeps several values of a model: nothing is guarded')
        for app, model, source, name in surfaces:
            with self.subTest(app=app):
                keys = [f'{app}:contract-a', f'{app}:contract-b']
                model.objects.filter(pk=source.pk).update(**{name: keys})
                source.refresh_from_db()
                cards = d.derive_variations(source)
                self.assertEqual(keys, [getattr(card, name) for card in cards])
                self.assertEqual({d.VARIATION}, {d.role_kind(card.derived_role) for card in cards})
                self.assertEqual([source.pk] * 2, [card.derived_from_id for card in cards])
                again = d.derive_variations(source)
                self.assertEqual([c.pk for c in cards], [c.pk for c in again], 'the same cards')
                self.assertEqual((name,), d.varied_settings(cards[0]))
                self.assertEqual((), inapplicable_settings(cards[0]), 'a variation is not a part')
                # The batch ⚙ of the family does not make the variations alike.
                lot = batch_of(cards[0])
                r = self.client.post(reverse(f'{app}:batch_update', args=[lot.pk]),
                                     {name: f'{app}:contract-c'})
                self.assertEqual(200, r.status_code, r.content[:300])
                self.assertEqual(keys, [model.objects.get(pk=c.pk).__dict__[name] for c in cards])
                # ⧉ of a variation: a new variation of the same family.
                r = self.client.post(reverse(f'{app}:duplicate', args=[cards[0].pk]))
                self.assertEqual(200, r.status_code, r.content[:300])
                copy = model.objects.get(pk=r.json()['duplicated'])
                self.assertEqual((source.pk, f'{cards[0].derived_role}{d.COPY_MARK}2'),
                                 (copy.derived_from_id, copy.derived_role))

    def test_the_source_shows_the_steps_of_its_lot_and_each_card_what_the_source_plays(self):
        """« La card source porte le pipeline entier » (Fabien, 2026-12-23 and 12-29), in every app whose
        card holds several models: the steps its variations play keep their place on the source, framed,
        with the state and the count of the ACTIVE cards and the ▶ of the step on the lot ; the ▶ of
        such a step on the source is refused at the door (the task used to start and the card failed) ;
        a variation folds what the source plays before and after it, read only. A card without several
        values shows none of it."""
        from django.template.loader import render_to_string
        from django.urls import reverse
        from wama.common.services import batch_plan, card_activity, process_runs
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.services.process_pipeline import card_view, decorate_cards, pipeline_of
        from wama.common.utils import derived_cards as d
        from wama.common.utils.batch_common import batch_of
        from wama.common.utils.process_views import start_one_process
        user, framed, before_after = get_test_user(), 0, set()

        def drawn(card):
            return render_to_string('common/_card_processes.html', {
                'processes': card.processes, 'card_id': card.pk, 'settings_url': '/s/', 'elem': card})

        def rendered(pipeline, spec, card):
            photo = pipeline.snapshot(spec, card)
            process_runs.start(card, spec.key, process_key=pipeline.function_key(spec), settings_snapshot=photo)
            process_runs.succeed(card, spec.key, settings_snapshot=photo)

        for app, model, source, name in self._surfaces(user):
            pipeline = pipeline_of(source)
            if pipeline is None:
                continue
            with self.subTest(app=app):
                rows = card_view(source)[0]
                self.assertEqual({None}, {row['on_lot'] for row in rows})
                self.assertFalse({row['fold'] for row in rows} - {'', 'idle'})
                model.objects.filter(pk=source.pk).update(**{name: [f'{app}:contract-a', f'{app}:contract-b']})
                source.refresh_from_db()
                aside = pipeline.played_by_variations(source)
                shown = {row['key']: row for row in card_view(source)[0]}
                self.assertEqual(aside, {key for key, row in shown.items() if row['on_lot']})
                self.assertEqual({'sur le lot'}, {shown[key]['on_lot']['text'] for key in aside})
                self.assertEqual({''}, {shown[key]['on_lot']['url'] for key in aside}, 'no card yet: no ▶')
                # The steps before the lot are often optional: switched on, the source plays them.
                switches = {spec.toggle: True for spec in pipeline.specs
                            if spec.toggle and spec.key not in aside | pipeline.from_fusion()}
                if switches:
                    model.objects.filter(pk=source.pk).update(**switches)
                    source.refresh_from_db()

                cards = d.derive_variations(source)
                played = [spec for spec in pipeline.ordered() if spec.key in aside
                          and pipeline.takes_place(spec, cards[0], pipeline.requested_model(cards[0]))]
                if not played:
                    continue
                common = [spec.key for spec in pipeline.applicable(source)
                          if spec.key not in aside | pipeline.from_fusion()]
                for key in common:
                    rendered(pipeline, pipeline.spec(key), source)
                    for card in cards:
                        self.assertEqual([key], pipeline.lend_outputs(source, card, [key]))
                for spec in played:
                    rendered(pipeline, spec, cards[0])
                source.derived_elements = cards
                decorate_cards([source])
                framed += 1
                shown = {row['key']: row for row in source.processes}
                for spec in played:
                    lot = shown[spec.key]['on_lot']
                    self.assertEqual((1, 2, 'PENDING', 'sur le lot, 1 card sur 2'),
                                     (lot['done'], lot['active'], shown[spec.key]['status'], lot['text']))
                    self.assertEqual(reverse('common:api_process_on_batch', args=[
                        app, batch_of(cards[0]).pk, spec.key]) + f'?of={source.pk}', lot['url'])
                self.assertEqual({row['key']: row['on_lot'] for row in card_view(source)[0]},
                                 {row['key']: row['on_lot'] for row in source.processes},
                                 'the card redrawn alone says what the page said')
                with mock.patch.object(batch_plan, 'variations_of', side_effect=AssertionError('read twice')):
                    html = drawn(source)
                self.assertEqual(html.count('<span'), html.count('</span'), 'a frame left open')
                self.assertGreaterEqual(html.count('data-on-lot'), 1)
                self.assertEqual(len(played), html.count('batch-proc-run'))
                self.assertIn('data-plan-varies="1"', html, 'what varies is marked where the steps are shown')

                asked, _task, refusal = start_one_process(model, source.pk, played[0].key, user=user,
                                                          task_for=lambda item: None)
                self.assertIsNone(asked)
                self.assertEqual(400, refusal[0])
                self.assertIn('lot', refusal[1])

                folds = {row['key']: row['fold'] for row in cards[0].processes}
                self.assertEqual({'upstream'} if common else set(), {folds[key] for key in common})
                self.assertEqual({''}, {folds[spec.key] for spec in played})
                after = {key for key, fold in folds.items() if fold == 'downstream'}
                self.assertLessEqual(after, pipeline.from_fusion())
                before_after |= ({'upstream'} if common else set()) | ({'downstream'} if after else set())
                html = drawn(cards[0])
                self.assertEqual({'jouée par la card source, après le lot'} if after else set(),
                                 {row['reason'] for row in cards[0].processes if row['key'] in after})
                away = html[html.index('data-processes-elsewhere="aval"'):].split('</details>')[0] if after else ''
                self.assertNotIn('sans objet', away.lower(), 'the source plays it: it has its place')
                for side, there in (('amont', common), ('aval', after)):
                    self.assertEqual(bool(there), f'data-processes-elsewhere="{side}"' in html)
                self.assertNotIn(f'data-process="{common[0]}" data-only' if common else 'data-on-lot', html)
                self.assertEqual(bool(common or after), f'data-show-card="{source.pk}"' in html)

                card_activity.set_active(cards[1], False, user=user)
                lot = card_view(model.objects.get(pk=source.pk))[0]
                self.assertEqual({'sur le lot, 1 card sur 1'}, {r['on_lot']['text'] for r in lot if r['on_lot']},
                                 'a deactivated card does not count')
                # A copied lot (⧉) : one source, two lots — the ▶ of the frame reaches the cards it counts,
                # and none of the other cards derived from the source.
                self.client.force_login(user)
                copied = self.client.post(reverse(f'{app}:batch_duplicate', args=[batch_of(cards[0]).pk]))
                self.assertEqual(200, copied.status_code)
                d.derive_cards(source, [('drums', None)], field=None)
                row = next(r['on_lot'] for r in card_view(model.objects.get(pk=source.pk))[0] if r['on_lot'])
                self.assertEqual(('sur le lot, 1 card sur 3', 4), (row['text'], len(row['cards'])))
                with mock.patch('wama.common.utils.process_views.start_on_batch',
                                return_value=({'started': [1], 'skipped': []}, None)) as launched:
                    self.assertEqual(200, self.client.post(row['url']).status_code)
                self.assertEqual({d.VARIATION}, {d.role_kind(c.derived_role) for c in launched.call_args.args[1]})
                self.assertEqual(4, len(launched.call_args.args[1]))
                path = row['url'].split('?')[0]
                foreign = reverse('common:api_process_on_batch', args=[app, 10 ** 8, played[0].key])
                for wrong in (path + '?of=', path + '?of=0', path + '?of=%C2%B2', foreign + f'?of={source.pk}'):
                    self.assertEqual(404, self.client.post(wrong).status_code, wrong)
                self.assertIn(f"lot #{row['lot']} de cette card (source_id {source.pk})", refusal[1],
                              'the refusal names the lot to launch, and for which card')
                with mock.patch('wama.common.utils.process_views.start_on_batch',
                                return_value=({'started': [1], 'skipped': []}, None)) as launched, \
                        mock.patch('wama.tool_api._batch_write_refusal', return_value=None):
                    from wama.tool_api import start_process_on_batch
                    told = start_process_on_batch(user, app, row['lot'], played[0].key, confirm=True, source_id=source.pk)
                self.assertEqual([1], told.get('started'), told)
                self.assertEqual({d.VARIATION}, {d.role_kind(c.derived_role) for c in launched.call_args.args[1]},
                                 'the assistant launches what the page launches')

                for card in batch_plan.variations_of(source):
                    card_activity.set_active(card, False, user=user)
                rows = [r['on_lot'] for r in card_view(model.objects.get(pk=source.pk))[0] if r['on_lot']]
                self.assertEqual({('sur le lot, aucune card active', 0, 'PENDING')},
                                 {(r['text'], r['active'], r['status']) for r in rows})
        self.assertTrue(framed, 'no app frames a step of its lot: nothing is guarded')
        self.assertEqual({'upstream', 'downstream'}, before_after)

    def test_the_queue_of_a_source_reads_no_heavy_column(self):
        """What a model keeps out of its queue (`QUEUE_DEFERRED_FIELDS`, 0,4 s a reading) stays out when a card has
        variations: neither the source, read to know what it carries, nor its cards, counted for its frame."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from django.urls import reverse
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.utils import derived_cards as d
        user, tried = get_test_user(), 0
        self.client.force_login(user)
        for app, model, source, name in self._surfaces(user):
            heavy = getattr(model, 'QUEUE_DEFERRED_FIELDS', ())
            if not heavy:
                continue
            tried += 1
            with self.subTest(app=app):
                model.objects.filter(pk=source.pk).update(**{name: [f'{app}:contract-a', f'{app}:contract-b']})
                source.refresh_from_db()
                d.derive_variations(source)
                self.client.get(reverse(f'{app}:index'))                       # wraps the orphans
                with CaptureQueriesContext(connection) as seen:
                    page = self.client.get(reverse(f'{app}:index'))
                self.assertContains(page, 'data-lot-step')
                self.assertEqual([], [q['sql'][:200] for q in seen.captured_queries for column in heavy
                                      if f'"{model._meta.db_table}"."{column}"' in q['sql']])
        self.assertTrue(tried, 'no queue defers a column: nothing is guarded')

    def test_a_setting_changed_on_the_source_reaches_its_variations(self):
        """Fabien, 2026-12-29: the steps of the lot are set by the ⚙ of the source. A setting that does
        not vary, changed there, never reached the variations already born (`derive_cards` only rewrites
        what varies). The rule of a version that follows its original: the variation that held the former
        value takes the new one, the one that has its own keeps it ; what varies, and a part, stay."""
        from wama.common.services import card_history, fork_follow, revisions
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.utils import derived_cards as d
        from wama.common.utils.batch_views import columns_snapshot, settings_saved
        from wama.common.utils.param_schema import _pget
        user, tried = get_test_user(), 0
        for app, model, source, name in self._surfaces(user):
            settings = [_pget(p, 'name') for p in d.element_schema(source) if not _pget(p, 'several')
                        and type(getattr(source, _pget(p, 'name') or '', None)) in (str, int, float)]
            if not settings:
                continue
            tried += 1
            with self.subTest(app=app):
                setting, keys = settings[0], [f'{app}:contract-a', f'{app}:contract-b']
                model.objects.filter(pk=source.pk).update(**{name: keys})
                source.refresh_from_db()
                followed, own = d.derive_variations(source)
                (part,) = d.derive_cards(source, [('drums', None)], field=None)
                was = getattr(source, setting)
                new, hers = ('n', 'h') if isinstance(was, str) else (was + 1, was + 2)
                before = columns_snapshot(source)
                model.objects.filter(pk=own.pk).update(**{setting: hers})
                setattr(source, setting, new)
                source.save(update_fields=[setting])
                settings_saved(source, [setting], before=before, user=user)

                def read(card, column):
                    return getattr(model.objects.get(pk=card.pk), column)
                self.assertEqual([new, hers, was], [read(card, setting) for card in (followed, own, part)])
                self.assertEqual(keys, [read(followed, name), read(own, name)], 'what varies stays')
                last = card_history._rows(followed).order_by('-acted').first()
                self.assertEqual(card_history.SOURCE, last.place)
                # An OPTION never set before is absent from what was held: it followed nothing (2026-12-29). No app
                # with variations keeps options today (`revisions.OPTIONS_CONTAINER`): the setting is laid by hand.
                own_settings = fork_follow._settings
                with mock.patch.object(fork_follow, '_settings', side_effect=lambda card: {
                        **own_settings(card), **({'never_set': 'x'} if card.pk == source.pk else {})}), \
                        mock.patch('wama.common.utils.batch_views.lay_settings') as laid:
                    snapshot = columns_snapshot(source)
                    d.settings_follow(source, {**snapshot, revisions.OPTIONS_CONTAINER: {}}, user=user)
                    self.assertEqual([{'never_set': 'x'}] * 2, [call.args[1] for call in laid.call_args_list])
                    # A PARTIAL snapshot (« Tout lancer » gives what it laid) says nothing of the rest.
                    laid.reset_mock()
                    d.settings_follow(source, {setting: getattr(source, setting)}, user=user)
                    self.assertEqual([], laid.call_args_list)
        self.assertTrue(tried, 'no app has a setting to change: nothing is guarded')

    def test_a_card_cut_from_another_says_it_and_keeps_one_parent(self):
        """The LINEAGE of cut cards (`ROUTE §10.7.17` step 3, 2026-12-26), in every app whose cards derive
        from one another: a part, a variation and an extract each say what they are to their source ; a
        part has ONE parent (the composition of D12, a partial constraint) ; a copy ⧉ of a part is both a
        copy and a part, and a relaunch of the source reuses the part, never its copy (it took either
        one) ; the copy of a RECEIVED part leaves the family of the other account ; a family born before
        the links says the same thing ; a copied LOT gives its variations their own role."""
        from django.db import IntegrityError, transaction
        from django.urls import reverse
        from wama.common.app_registry import APP_CATALOG
        from wama.common.models import DerivedCardMixin, LineageLink
        from wama.common.services import lineage
        from wama.common.services.nightly_tests import get_test_dev_user, get_test_user
        from wama.common.services.ui_smoke import _uses_dev_account
        from wama.common.utils import derived_cards as d
        from wama.common.utils.batch_common import batch_of
        from wama.common.utils.preview_registry import PreviewRegistry
        from wama.common.utils.queue_duplication import duplicate_instance
        user = get_test_user()
        other = type(user).objects.create_user('lineage_family_reader', password='x')
        tried = 0

        def relations(card):
            return [row['relation'] for row in lineage.of_card(card, user)['origins']]

        for app in APP_CATALOG:
            model = PreviewRegistry.get_model(app)
            if model is None or not issubclass(model, DerivedCardMixin):
                continue
            tried += 1
            with self.subTest(app=app):
                user = get_test_dev_user() if _uses_dev_account(app) else get_test_user()
                self.client.force_login(user)
                source = _instance(model, user)
                part, variation, extract = d.derive_cards(source, [
                    ('drums', None), (d.variation_role('s:one'), None), (d.segment_role(1, 2), None)], field=None)
                self.assertEqual([['part'], ['variation'], ['extract']],
                                 [relations(card) for card in (part, variation, extract)])
                self.assertEqual({part.pk, variation.pk, extract.pk},
                                 {row['pk'] for row in lineage.of_card(source, user)['issued']})
                with self.assertRaises(IntegrityError), transaction.atomic():
                    lineage.record(part, relation=LineageLink.RELATION_PART, source=extract)

                copy = duplicate_instance(part)
                self.assertEqual({'part', 'copy'}, set(relations(copy)))
                (again,) = d.derive_cards(source, [('drums', None)], field=None)
                self.assertEqual(part.pk, again.pk, 'the relaunch took the copy for the part')

                taken = duplicate_instance(part, for_user=other)
                self.assertIsNone(taken.derived_from_id, 'the family of another account')
                self.assertEqual('drums', taken.derived_role)

                r = self.client.post(reverse(f'{app}:batch_duplicate', args=[batch_of(variation).pk]))
                self.assertEqual(200, r.status_code, r.content[:300])
                roles = [role for role in model.objects.filter(derived_from=source).values_list(
                    'derived_role', flat=True) if d.role_kind(role) == d.VARIATION]
                self.assertEqual(len(set(roles)), len(roles), 'two variations under one role')

                self._no_family_across_accounts(model, user, other, d)

                # A family born before the links: `complete` writes them, once — the field is no longer
                # read as lineage (marche ⑤, 2026-12-27).
                LineageLink.objects.all().delete()
                self.assertEqual([[], [], []], [relations(card) for card in (part, variation, extract)])
                missing = lineage.complete()['family']
                self.assertTrue(missing)
                self.assertFalse(LineageLink.objects.exists(), 'counting wrote something')
                self.assertEqual(missing, lineage.complete(apply=True)['family'])
                self.assertEqual({'family': 0, 'input': 0, 'asset': 0}, lineage.complete())
                self.assertEqual([['part'], ['variation'], ['extract']],
                                 [relations(card) for card in (part, variation, extract)])
                self.assertIn(part.pk, {row['pk'] for row in lineage.of_card(source, user)['issued']})
        self.assertTrue(tried, 'no app derives cards: nothing is guarded')

    def _no_family_across_accounts(self, model, user, other, d):
        """A ceded card leaves its family (2026-12-27, `derived_cards.cut_families`): `derive_cards` finds
        the parts of a source whoever owns them — relaunching a ceded source rewrote the parts its
        previous owner kept, and the other way round. Its lineage still says where it comes from; a card
        whose source is already at the new owner keeps it."""
        from wama.common.services import lineage
        from wama.common.services.card_transfer import transfer_card
        source = _instance(model, user)
        kept, ceded = d.derive_cards(source, [('drums', None), ('bass', None)], field=None)
        transfer_card(user, ceded, other, consent=True)
        ceded.refresh_from_db()
        self.assertEqual((other.pk, None), (ceded.user_id, ceded.derived_from_id))
        self.assertEqual(["Partie d'une card d'un autre compte"], [
            row['text'] for row in lineage.of_card(ceded, other)['origins'] if row['relation'] == 'part'])
        (again,) = d.derive_cards(source, [('bass', None)], field=None)
        self.assertNotEqual(ceded.pk, again.pk, 'the relaunch wrote in the card of another account')

        report = transfer_card(user, source, other, consent=True)
        self.assertIn('2 élément(s) que vous en avez tiré(s) restent à vous', report['kept'])
        source.refresh_from_db()
        kept.refresh_from_db()
        self.assertEqual((user.pk, None), (kept.user_id, kept.derived_from_id))
        (theirs,) = d.derive_cards(source, [('drums', None)], field=None)
        self.assertEqual((other.pk, True), (theirs.user_id, theirs.pk != kept.pk))
        model.objects.filter(pk=kept.pk).update(derived_from=source)       # it joins its source
        kept.refresh_from_db()
        transfer_card(user, kept, other, consent=True)
        kept.refresh_from_db()
        self.assertEqual((other.pk, source.pk), (kept.user_id, kept.derived_from_id))

    def test_a_source_hands_over_to_its_variations_which_wake_it_once(self):
        """Palier 3 (2026-12-21, `WAMA_QUALITE §10.12.1` points 5-6): the source does not play the
        steps that vary (`played_by_variations` — the model of the card varies, so every step that
        employs it); `await_variations` derives its variations, LENDS them its common upstream (their
        lines, noted lent, pointing the same files), launches the active ones by the common ▶ and says
        the wait. The issue of the LAST variation wakes the source, once; stopping the source stops
        the variations still running."""
        from wama.common.models import JOB_AWAITING_RESOURCES, JOB_RUNNING, ProcessRun
        from wama.common.services import batch_plan, process_runs
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.services.process_pipeline import pipeline_of
        from wama.common.utils import derived_cards as d
        from wama.common.utils.process_control import stop_instance
        from wama.common.utils.task_skeleton import change_launch, launch_facts
        user = get_test_user()
        for app, model, source, name in self._surfaces(user):
            with self.subTest(app=app):
                model.objects.filter(pk=source.pk).update(
                    **{name: [f'{app}:contract-a', f'{app}:contract-b']},
                    status=JOB_AWAITING_RESOURCES, task_id=f'source-{source.pk}')
                source.refresh_from_db()
                pipeline = pipeline_of(source)
                aside = pipeline.played_by_variations(source)
                self.assertTrue(aside & {s.key for s in pipeline.specs
                                         if pipeline.employs_card_model(s)})
                self.assertFalse(aside & {s.key for s in pipeline.steps_to_run(source)})
                # Palier 4 : the fusion and what follows it are the source's, never a variation's.
                fused = pipeline.from_fusion()
                self.assertFalse(aside & fused)
                # The common upstream: a step that takes place on the source, outside what the
                # variations play and outside the fusion (none for the Anonymizer: its first step,
                # the detection, varies — 2026-12-21).
                common = next((s for s in pipeline.applicable(source)
                               if s.key not in aside | fused), None)
                if common is not None:
                    process_runs.start(source, common.key, process_key=pipeline.function_key(common),
                                       settings_snapshot=pipeline.snapshot(common, source))
                    process_runs.succeed(source, common.key,
                                         settings_snapshot=pipeline.snapshot(common, source))
                launch = source.task_id
                wake = {'name': 'wama.demo.source', 'args': [source.pk], 'kwargs': {},
                        'retries': 1, 'queue': '', 'priority': None}
                change_launch(app, source.pk, launch, lambda kept: kept.update({batch_plan.YIELDED: wake}))
                # The ▶ of each variation sends its task to the test broker (in memory). A fusion
                # line still up to date (a launch before, the variations unchanged) is never lent to
                # a variation : it would write its outputs there (2026-12-21, the Anonymizer's union).
                fused_steps = [s.key for s in pipeline.specs if s.fuses_variations]
                current = pipeline.up_to_date
                with mock.patch.object(pipeline, 'up_to_date', side_effect=lambda item: {
                        **current(item), **dict.fromkeys(fused_steps)}), \
                        mock.patch.object(pipeline, 'lend_outputs',
                                          wraps=pipeline.lend_outputs) as lend:
                    said = batch_plan.await_variations(source, app, pipeline, launch)
                self.assertTrue(lend.called)
                self.assertFalse({key for call in lend.call_args_list for key in call.args[2]} & fused,
                                 'the fusion and what follows it are never lent')
                cards = list(model.objects.filter(derived_from=source).order_by('pk'))
                self.assertTrue(said.startswith(batch_plan.WAITING_PREFIX), said)
                self.assertEqual(sorted(str(c.pk) for c in cards),
                                 sorted(launch_facts(app, source.pk, launch)[batch_plan.VARIATIONS]))
                self.assertEqual({JOB_RUNNING}, {c.status for c in cards}, 'launched by the ▶')
                self.assertEqual(set(), pipeline.played_by_variations(cards[0]))
                self.assertFalse(fused & {s.key for s in pipeline.applicable(cards[0])})
                if common is not None:
                    lent = ProcessRun.objects.get(**process_runs.address(cards[0]), node_id=common.key)
                    self.assertEqual(source.pk, lent.output_summary.get('lent_by'))
                    self.assertNotIn(common.key, {s.key for s in pipeline.steps_to_run(cards[0])})
                with mock.patch('celery.current_app.send_task') as send:
                    # The first variation ends: the source keeps waiting.
                    model.objects.filter(pk=cards[0].pk).update(status='SUCCESS')
                    batch_plan.card_issue(model.objects.get(pk=cards[0].pk), app, 'success')
                    send.assert_not_called()
                    # The last one ends (twice told): ONE wake, the source's.
                    model.objects.filter(pk=cards[1].pk).update(status='FAILURE')
                    batch_plan.card_issue(model.objects.get(pk=cards[1].pk), app, 'ended')
                    batch_plan.card_issue(model.objects.get(pk=cards[1].pk), app, 'ended')
                    (call,) = send.call_args_list
                    self.assertEqual(('wama.demo.source', launch), (call.args[0], call.kwargs['task_id']))
                    self.assertEqual('', batch_plan.await_variations(source, app, pipeline, launch))
                # Stopping a source stops the variations still running.
                model.objects.filter(pk=cards[1].pk).update(status=JOB_RUNNING)
                with mock.patch('celery.current_app.control.revoke'):
                    stop_instance(model.objects.get(pk=source.pk))
                self.assertEqual('FAILURE', model.objects.get(pk=cards[1].pk).status)

    def test_the_first_fusion_takes_the_variations_that_already_rendered(self):
        """2026-12-31 : a former lot turned into a source and its variations (`lot_alignment`) played every transcription
        again at the first ▶ of the source. Until its fusion has rendered, a variation with nothing left to play is taken
        as it is ; one whose settings changed plays ; once fused, a ▶ asks for everything again."""
        from wama.common.services import batch_plan, card_activity, process_runs
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.services.process_pipeline import pipeline_of
        from wama.common.utils import derived_cards as d
        user, judged = get_test_user(), 0
        for app, model, source, name in self._surfaces(user):
            pipeline = pipeline_of(source)
            if not pipeline.from_fusion():
                continue
            judged += 1
            with self.subTest(app=app):
                model.objects.filter(pk=source.pk).update(**{name: [f'{app}:contract-a', f'{app}:contract-b']})
                source.refresh_from_db()
                aside = pipeline.played_by_variations(source)

                def sent():
                    model.objects.filter(derived_from=source).update(status='SUCCESS')
                    with mock.patch('wama.common.utils.item_views.start_one_item', side_effect=lambda _declared, pk, **_: (
                            None, mock.Mock(id='task'), None)):
                        return set(batch_plan._launch_variations(source, app, pipeline, aside))
                first, second = d.derive_variations(source, user=user)
                for card in (first, second):
                    for spec in pipeline.applicable(card):
                        process_runs.start(card, spec.key, settings_snapshot=pipeline.snapshot(spec, card))
                        process_runs.succeed(card, spec.key, settings_snapshot=pipeline.snapshot(spec, card))
                self.assertEqual(set(), sent(), 'both had rendered')
                self.assertEqual('', batch_plan.await_variations(source, app, pipeline, 'first-fusion'),
                                 'none went : the source goes on to its fusion, it waits for nobody')
                # A setting of one changed since : it plays ; turned off, it counts for nothing.
                row = next(r for r in process_runs.lines(second) if r.settings_snapshot)
                changed = {key: 'another value' if key != '@upstream' else value
                           for key, value in row.settings_snapshot.items()}
                process_runs.lines(second).filter(pk=row.pk).update(settings_snapshot=changed)
                self.assertEqual({str(second.pk)}, sent(), 'only the one left to play')
                card_activity.set_active(second, False)
                self.assertEqual(set(), sent())
                card_activity.set_active(second, True)
                for spec in pipeline.applicable(second):
                    process_runs.start(second, spec.key, settings_snapshot=pipeline.snapshot(spec, second))
                    process_runs.succeed(second, spec.key, settings_snapshot=pipeline.snapshot(spec, second))
                fusion = next(s for s in pipeline.specs if s.fuses_variations)
                process_runs.start(source, fusion.key)
                process_runs.succeed(source, fusion.key)
                self.assertEqual({str(first.pk), str(second.pk)}, sent(), 'fused already : asked again, played again')
        self.assertTrue(judged, 'no app fuses its variations : nothing is guarded')

    def test_a_card_carries_its_best_version_until_a_step_upstream_of_the_fusion_plays_again(self):
        """Livrable 4 (2026-12-22) : `result_evaluation.best_versions`, read by the measure (no producer)
        and by the evaluation views (« Meilleure version »), on every real pipeline that fuses — no app
        named. The fusion succeeded : the card carries the best version, and what follows the fusion
        changes nothing ; a step UPSTREAM of it played afterwards (the source back to one model,
        relaunched) : the card carries the result of a model again. A version read on its own lines."""
        import copy
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.models import ProcessRun
        from wama.common.services import process_runs
        from wama.common.services.nightly_tests import get_test_user
        from wama.common.services.process_pipeline import PRELOADED, pipeline_of
        from wama.common.services.result_evaluation import best_versions
        user = get_test_user()
        judged = 0
        for app, model, source, _name in self._surfaces(user):
            pipeline = pipeline_of(source)
            fusing = [s.key for s in pipeline.specs if s.fuses_variations]
            if not fusing:
                continue
            judged += 1
            with self.subTest(app=app):
                beyond = pipeline.from_fusion()
                fused = next(s for s in pipeline.specs if s.fuses_variations)
                same = [s.key for s in pipeline.specs if s.key not in beyond and (
                    (s.result and s.result == fused.result) or set(s.outputs) & set(fused.outputs))]
                self.assertTrue(same, 'no step renders what the fusion renders : nothing would replace it')
                upstream = same[0]
                before = next((s.key for s in pipeline.specs if s.key not in beyond and s.key not in same), None)
                after = next((key for key in beyond if key not in fusing), None)
                now = timezone.now()

                def played(key, minutes):
                    process_runs.start(source, key)
                    process_runs.succeed(source, key)
                    ProcessRun.objects.filter(**process_runs.address(source), node_id=key).update(
                        started_at=now + timedelta(minutes=minutes - .5),
                        finished_at=now + timedelta(minutes=minutes))
                self.assertEqual(set(), best_versions([source]), 'no fusion yet')
                played(upstream, 0)
                played(fusing[0], 1)
                if after:
                    played(after, 2)
                if before:
                    played(before, 2)          # a preparation played alone rewrites no result
                self.assertEqual({source.pk}, best_versions([source]))
                version = copy.copy(source)
                setattr(version, PRELOADED, list(process_runs.lines(source)))
                line = ProcessRun.objects.filter(**process_runs.address(source), node_id=fusing[0])
                line.update(status='STALE')
                self.assertEqual(set(), best_versions([source]), 'a stale fusion is no best version')
                line.update(status='SUCCESS')
                # A launch that only ANNOUNCED its steps has erased nothing : one more model, the source waits.
                process_runs.plan(source, [(key, key, 'app') for key in (upstream, fusing[0])])
                self.assertEqual({source.pk}, best_versions([source]), 'announced is not replaced')
                process_runs.await_resources(source, upstream)
                process_runs.close_open(source)
                self.assertEqual({source.pk}, best_versions([source]), 'stopped before it began')
                rows = ProcessRun.objects.filter(**process_runs.address(source))
                rows.filter(node_id=fusing[0]).update(status='SUCCESS')
                # Back to the model of before : its step is not up to date again, its result is gone.
                rows.filter(node_id=upstream).update(status='STALE')
                with mock.patch.object(process_runs, 'stale_nodes', return_value=set()), \
                        mock.patch.object(type(pipeline), '_live_rows', type(pipeline).rows):
                    self.assertNotIn(upstream, pipeline.settle_back(source))
                    rows.filter(node_id=fusing[0]).update(status='FAILURE')
                    self.assertIn(upstream, pipeline.settle_back(source), 'no fusion : back as before')
                rows.filter(node_id=fusing[0]).update(status='SUCCESS')
                played(upstream, 3)
                self.assertEqual(set(), best_versions([source]), 'a model played again upstream')
                ProcessRun.objects.filter(**process_runs.address(source), node_id=upstream).update(status='STALE')
                self.assertEqual(set(), best_versions([source]), 'a setting touched since does not bring it back')
                process_runs.plan(source, [(upstream, upstream, 'app')])
                self.assertEqual(set(), best_versions([source]), 'nor its next launch, announced')
                process_runs.await_resources(source, upstream)
                process_runs.close_open(source)
                self.assertEqual(set(), best_versions([source]), 'nor that launch stopped')
                self.assertEqual({source.pk}, best_versions([version]), 'a version reads its own lines')
        self.assertTrue(judged, 'no pipeline fuses variations: nothing is guarded')


class ACardTurnedOffTest(TestCase):
    """2026-12-01 (Fabien : « on a qu'à la désactiver »), revu le 2026-12-02 (« un alignement
    complet ») : a derived card turned off keeps its place, its settings and its files ; its state
    IS the setting its source DECLARES for the parts left aside (`ProcessSpec.composes_derived`) —
    one fact, set ahead like any setting (Studio, assistant, lot), written by the card's gesture,
    read on the card. The route and the tool are twins ; the gesture is offered only where a
    process composes."""

    ROLE, OTHER_ROLE = 'witness part', 'other part'

    def setUp(self):
        self.surfaces = _composing_surfaces()
        if not self.surfaces:
            self.skipTest('no surface whose process composes derived cards')

    def _arrange(self, app, model, setting):
        self.app, self.model, self.setting = app, model, setting
        self.user = get_user_model().objects.create_superuser(f'card_off_{app}', password='x')
        self.source = _instance(self.model, self.user)
        self.part = _instance(self.model, self.user)
        self.part.derived_from, self.part.derived_role = self.source, self.ROLE
        self.part.save(update_fields=['derived_from', 'derived_role'])

    def _source(self):
        return self.model.objects.get(pk=self.source.pk)

    def _part(self):
        return self.model.objects.get(pk=self.part.pk)

    @_on_each_composing_surface
    def test_the_state_of_a_part_is_the_setting_its_source_names(self):
        from wama.common.services import card_activity
        part = self._part()
        self.assertTrue(card_activity.is_active(part))
        self.assertTrue(card_activity.set_active(part, False))
        self.assertFalse(card_activity.set_active(self._part(), False), 'already off : unchanged')
        written = getattr(self._source(), self.setting)
        self.assertIn((part.derived_label or self.ROLE).casefold(), written.casefold())
        self.assertFalse(card_activity.is_active(self._part()))
        self.assertTrue(card_activity.set_active(self._part(), True))
        self.assertEqual('', getattr(self._source(), self.setting), 'the last one back : emptied')
        # The SAME fact set AHEAD (the Studio, the assistant, a lot) is read on the card.
        # A TYPED list : comma, semicolon or new line (`derived_cards.part_names`), the role or the
        # label whatever the case (`names_part`) ; turning the card back on keeps the other names.
        self.model.objects.filter(pk=self.source.pk).update(
            **{self.setting: 'Another part;\n' + self.ROLE.upper()})
        self.assertFalse(card_activity.is_active(self._part()), 'its role, whatever the case')
        self.assertTrue(card_activity.set_active(self._part(), True))
        self.assertEqual('Another part', getattr(self._source(), self.setting))
        # The source itself : nothing composes it, and it is in no lot — nothing contains it
        # (2026-12-20 : the lot is the other container).
        with self.assertRaisesMessage(RuntimeError, "n'est dans aucun lot"):
            card_activity.set_active(self._source(), False)

    @_on_each_composing_surface
    def test_keeping_only_a_part_touches_no_other_source_than_its_own(self):
        """Revérification du 2026-12-20 : « Activer seulement la sélection » prenait les autres
        cards dans le LOT ; une part d'une AUTRE source rangée dans le même lot y voyait le
        réglage de sa source écrit — une source que personne n'avait vérifiée. Les autres sont
        celles du MÊME contenant qu'une card choisie."""
        from unittest import mock
        from wama.common.services import card_activity
        other_source = _instance(self.model, self.user)
        stranger = _instance(self.model, self.user)
        stranger.derived_from, stranger.derived_role = other_source, self.OTHER_ROLE
        stranger.save(update_fields=['derived_from', 'derived_role'])
        sibling = _instance(self.model, self.user)
        sibling.derived_from, sibling.derived_role = self.source, self.OTHER_ROLE
        sibling.save(update_fields=['derived_from', 'derived_role'])
        members = [self._part(), self.model.objects.get(pk=sibling.pk),
                   self.model.objects.get(pk=stranger.pk)]
        with mock.patch('wama.common.services.batch_plan.lot_cards', return_value=members):
            card_activity.keep_only([self._part()])
        self.assertIn(self.OTHER_ROLE.casefold(), getattr(self._source(), self.setting).casefold(),
                      'the sibling of the same source goes off')
        self.assertEqual('', getattr(self.model.objects.get(pk=other_source.pk), self.setting) or '',
                         'another source is never written')

    @_on_each_composing_surface
    def test_the_setting_is_reachable_ahead_and_outdates_what_composes(self):
        """The setting is a setting of the app's SCHEMA in every context (panel, card, lot) — the
        Studio's node and the assistant's add tool read the schema — and turning a part off
        outdates the process that composes, like any setting it watches."""
        from wama.common.services import card_activity
        from wama.common.services.process_pipeline import app_pipeline
        from wama.common.utils.param_schema import schema_for_app
        declared = {p['name']: p for p in schema_for_app(self.app)}
        self.assertIn(self.setting, declared)
        self.assertTrue({'panel', 'item', 'batch'} <= set(declared[self.setting].get('contexts') or ()),
                        declared[self.setting].get('contexts'))
        # The two surfaces that say everything BEFORE the parts exist : the Studio's node (its
        # schema, `node_params.node_schema`) and the assistant's add tool (what it keeps of a call,
        # `sanitize_tool_args`) — measured, not deduced from « they read the schema ».
        from wama import tool_api
        from wama.studio.services.node_params import node_schema
        node = node_schema(self.app)
        self.assertIsNotNone(node, 'the Studio offers the app')
        self.assertIn(self.setting, {p['name'] for p in node['params']})
        kept, ignored = tool_api.sanitize_tool_args(f'add_to_{self.app}', {self.setting: 'Witness'})
        self.assertEqual(('Witness', []), (kept.get(self.setting), list(ignored)))
        pipeline = app_pipeline(self.app)
        spec = next(s for s in pipeline.specs if s.composes_derived == self.setting)
        before = pipeline.snapshot(spec, self._source())
        card_activity.set_active(self._part(), False)
        self.assertNotEqual(before, pipeline.snapshot(spec, self._source()), 'outdated')

    def test_the_card_menu_offers_it_where_something_can_contain_a_card(self):
        """Revérification of 2026-12-01 : the gesture was offered on every derived card of every
        app with a preview — it is offered where something CONTAINS a card : a process of the
        app's pipeline that DECLARES it composes its derived cards (`composes_derived`), or — since
        2026-12-20, the activation carried by the lot — a LOT model. Read for every registered
        surface."""
        from wama.common.services.process_pipeline import app_pipeline
        from wama.common.templatetags.wama_actions import _card_active_url
        from wama.common.utils.batch_common import batch_model_for
        from wama.common.utils.preview_utils import PreviewRegistry
        offered = 0
        for app in PreviewRegistry.list_registered():
            pipeline = app_pipeline(app)
            composes = bool(pipeline and any(s.composes_derived for s in pipeline.specs))
            contains = composes or batch_model_for(PreviewRegistry.get_model(app)) is not None
            with self.subTest(app=app):
                self.assertEqual(contains, _card_active_url(app) is not None)
            offered += composes
        self.assertGreaterEqual(offered, 1, 'at least one app composes its derived cards')

    @_on_each_composing_surface
    def test_the_route_and_the_tool_turn_it_off_for_who_may_edit_it(self):
        from django.urls import reverse
        from wama import tool_api
        part = self.part
        url = reverse('common:api_card_active', args=[self.app, part.pk])
        self.client.force_login(self.user)
        said = self.client.post(url, {'active': 'false'}).json()
        self.assertEqual((False, True), (said['active'], said['changed']), said)
        listed = self.client.get(reverse('common:api_card_active', args=[self.app, 0]),
                                 {'ids': f'{part.pk},999999'}).json()
        self.assertEqual([str(part.pk)], listed['inactive'])
        self.assertEqual(400, self.client.post(url, {'active': 'maybe'}).status_code)
        other = get_user_model().objects.create_user(f'card_off_other_{self.app}', password='x')
        self.client.force_login(other)
        self.assertEqual(404, self.client.post(url, {'active': 'true'}).status_code)
        self.assertEqual([], self.client.get(reverse('common:api_card_active', args=[self.app, 0]),
                                             {'ids': str(part.pk)}).json()['inactive'],
                         'a state is read only for the cards one may list')
        done = tool_api.set_card_active(self.user, self.app, part.pk, True)
        self.assertEqual((True, True), (done['active'], done['changed']), done)
        # The gesture WRITES a setting of the SOURCE card : a part one may edit under a source one
        # may not is refused, by the route as by the tool — and nothing is written.
        own = _instance(self.model, other)
        own.derived_from, own.derived_role = self.source, self.OTHER_ROLE
        own.save(update_fields=['derived_from', 'derived_role'])
        own_url = reverse('common:api_card_active', args=[self.app, own.pk])
        self.assertEqual(404, self.client.post(own_url, {'active': 'false'}).status_code)
        # The tool, past the APP's door (this account has none : its refusal would hide the one
        # measured here) — refused on the ELEMENT (`hint`), its own part being editable.
        with mock.patch.object(tool_api, '_refus_app', return_value=None):
            refused = tool_api.set_card_active(other, self.app, own.pk, False)
        self.assertEqual(('forbidden', True), (refused.get('error'), 'hint' in refused), refused)
        self.assertEqual('', getattr(self._source(), self.setting))
        # Nothing composes the source itself : a request without object, not a failure.
        self.client.force_login(self.user)
        self.assertEqual(400, self.client.post(
            reverse('common:api_card_active', args=[self.app, self.source.pk]),
            {'active': 'false'}).status_code)


def _lot_surfaces() -> list:
    """Every preview surface whose cards live in a LOT — `(app, model)`, read from the registries,
    never named."""
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.preview_utils import PreviewRegistry
    return [(app, PreviewRegistry.get_model(app)) for app in sorted(PreviewRegistry.list_registered())
            if PreviewRegistry.get_model(app) is not None
            and batch_model_for(PreviewRegistry.get_model(app)) is not None]


class ALotTakesUpItsFailuresAtTheEndOfItsPassTest(TestCase):
    """2026-12-25, décision 3 de Fabien (« un mécanisme universel, commun servi partout et
    réutilisable dans les lots de tâches d'un utilisateur aussi. A la fin, les échecs sont relancés
    automatiquement avec réglage du nombre de relances […] et l'information donnée à l'utilisateur à
    la fin de la passe. Par défaut, 3 relances maximum ») : once no card of the lot is running, each
    card in a TRANSIENT failure starts again by the common ▶, at most `failed_retries()` times ; a
    failure of another class never does ; what is left is said. Held on every surface of a lot.

    Reverification of the same day : the failure is read for the card's CURRENT launch (the squelette
    writes it, `lancement`) — a card the user STOPPED keeps an old failure and no task : it is never
    started again ; the end of a pass is said once per launch ; what a retry won back is said too.

    Second fresh review : the fact is WRITTEN as the squelette writes it (`run_outcome.record`, which
    files a domain surface under its app — `enhancer.audio` under `enhancer`), every lot surface is
    played ; a relaunch keeps the MODE of the gesture that had launched the card (its note, which the
    end of the launch does not erase) ; a relaunch the ▶ refuses is said with its reason."""

    def _failed(self, app, card, cause, launch):
        from wama.common.services.run_outcome import record
        self.assertTrue(hasattr(card, 'task_id'), 'a card of a lot keeps its launch')
        type(card).objects.filter(pk=card.pk).update(status='FAILURE', task_id=launch)
        record(app, card, 'echec', detail={'erreur': 'e', 'classe': cause, 'lancement': launch})
        return type(card).objects.get(pk=card.pk)

    def _run(self, app, model, outcome_of, calls=3, budget=2, refused=None, outcome='ended'):
        """`calls` ends of pass in a row ; `outcome_of(pk)` : the cause of the RELAUNCH's failure, or
        None for a relaunch that succeeds ; `refused` : what the ▶ answers instead of launching.
        Rend (rounds, said, start)."""
        from unittest import mock

        from django.test import override_settings

        from wama.common.services import batch_plan
        said, launches = [], iter(range(100))

        def started(declared, pk, *, user, batch_mode=None):
            if refused:
                return None, None, refused
            cause = outcome_of(pk)
            card = model.objects.get(pk=pk)
            if cause is None:
                model.objects.filter(pk=pk).update(status='SUCCESS', task_id=f'ok-{next(launches)}')
            else:
                self._failed(app, card, cause, f'again-{next(launches)}')
            return None, None, None
        with override_settings(WAMA_FAILED_RETRIES=budget), \
                mock.patch('wama.accounts.limits.load_rules', return_value={}), \
                mock.patch('wama.common.utils.item_views.start_one_item', side_effect=started) as start, \
                mock.patch.object(batch_plan, '_tell_requester',
                                  side_effect=lambda user, app, card, message, level='error':
                                  said.append((card.pk, message))):
            rounds = [[card.pk for card in batch_plan.retake_failures(self.first, app, outcome)]
                      for _ in range(calls)]
        return rounds, said, start

    def test_only_the_transient_failures_start_again_up_to_the_setting_then_are_said(self):
        from unittest import mock

        from django.core.cache import cache

        from wama.common.services import batch_plan
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        user = get_user_model().objects.create_superuser('lot_retake', password='x')
        for app, model in _lot_surfaces():
            with self.subTest(app=app):
                _lot, (a, b, c, d, e) = _lot_de(model, user, 5)
                model.objects.filter(pk=c.pk).update(status='SUCCESS')
                a, b = self._failed(app, a, 'transient', 'a-1'), self._failed(app, b, 'route', 'b-1')
                # d failed in passing, then the user STOPPED it : its task is gone, its old failure stays.
                self._failed(app, d, 'transient', 'd-1')
                model.objects.filter(pk=d.pk).update(task_id='')
                # e's task ended with no failure written (a place refused for good, a killed worker).
                model.objects.filter(pk=e.pk).update(status='FAILURE', task_id='e-1')
                self.first = a
                cache.clear()
                # The gesture that launched a, noted by the ▶ : the end of its launch leaves it.
                batch_plan.note_gesture(model, a.pk, {'mode': batch_plan.OPTIMIZED, 'id': 'g', 'user': user.pk})
                model.objects.filter(pk=b.pk).update(status='RUNNING')
                with mock.patch('wama.common.utils.item_views.start_one_item') as early:
                    self.assertEqual([], batch_plan.retake_failures(a, app, 'ended'), 'the pass goes on')
                early.assert_not_called()
                model.objects.filter(pk=b.pk).update(status='FAILURE')
                rounds, said, start = self._run(app, model, lambda pk: 'transient', calls=4)
                self.assertEqual([[a.pk], [a.pk], [], []], rounds)
                self.assertEqual([a.pk, a.pk], [call.args[1] for call in start.call_args_list],
                                 'neither the route failure nor the stopped card starts again')
                self.assertEqual(batch_plan.OPTIMIZED,
                                 (start.call_args_list[0].kwargs['batch_mode'] or {}).get('mode'),
                                 'the relaunch keeps the mode of its gesture')
                lasting = {pk: message for pk, message in said if 'Fin de passe' in message}
                self.assertIn('toujours en échec après 2 relances automatiques (panne passagère) : à relancer',
                              lasting[a.pk])
                self.assertIn('non passager, non relancé', lasting[b.pk])
                self.assertIn('arrêtée, non relancée', lasting[d.pk])
                self.assertIn('interrompue sans échec écrit', lasting[e.pk])
                self.assertEqual(4, sum('Fin de passe' in message for _pk, message in said),
                                 'said once : a later end of the lot says nothing again')
                self.assertIsNone(cache.get(batch_plan._retake_key(a)), 'said : the count starts afresh')
                # Fresh-eyes review of 2026-12-26 : a relaunch that fails OTHERWISE is not said to be
                # a passing outage — its last failure is not one, it does not start again by itself.
                self._failed(app, a, 'transient', 'a-9')
                cache.clear()
                rounds, said, _start = self._run(app, model, lambda pk: 'route', calls=2)
                self.assertEqual([[a.pk], []], rounds)
                lasting = {pk: message for pk, message in said if 'Fin de passe' in message}
                self.assertIn('en échec non passager après 1 relance automatique, non relancé', lasting[a.pk])
                self.assertNotIn('panne passagère', lasting[a.pk])

    def test_what_a_retry_won_back_is_said_at_the_end_of_the_pass(self):
        from django.core.cache import cache

        from wama.common.tests.tests_queue_delete_contract import _lot_de
        user = get_user_model().objects.create_superuser('lot_recovered', password='x')
        for app, model in _lot_surfaces():
            with self.subTest(app=app):
                _lot, (a, b) = _lot_de(model, user, 2)
                model.objects.filter(pk=b.pk).update(status='SUCCESS')
                self.first = self._failed(app, a, 'transient', 'a-1')
                cache.clear()
                rounds, said, _start = self._run(app, model, lambda pk: None, calls=3)
                self.assertEqual([[a.pk], [], []], rounds)
                ends = [message for pk, message in said if 'Fin de passe' in message]
                self.assertEqual(['Fin de passe du lot : rattrapée après 1 relance automatique.'], ends)

    def test_a_relaunch_the_start_turns_down_is_said_with_its_reason(self):
        from django.core.cache import cache

        from wama.common.tests.tests_queue_delete_contract import _lot_de
        app, model = _lot_surfaces()[0]
        user = get_user_model().objects.create_superuser('lot_refused', password='x')
        _lot, (a,) = _lot_de(model, user, 1)
        self.first = self._failed(app, a, 'transient', 'a-1')
        cache.clear()
        rounds, said, _start = self._run(app, model, lambda pk: 'transient', calls=2,
                                         refused=(409, 'Déjà en cours'))
        self.assertEqual([[], []], rounds)
        ends = [message for pk, message in said if 'Fin de passe' in message]
        self.assertEqual(['Fin de passe du lot : échec passager, relance refusée : Déjà en cours.'], ends)

    def test_a_pass_ended_by_a_stop_starts_nothing_again_and_says_so(self):
        """Third fresh review : « Tout arrêter » ends the pass (`card_left(stopped=True)`) — a
        transient failure of the lot is not started again behind the user's back ; it is said."""
        from django.core.cache import cache

        from wama.common.services import batch_plan
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        app, model = _lot_surfaces()[0]
        user = get_user_model().objects.create_superuser('lot_stopped', password='x')
        _lot, (a,) = _lot_de(model, user, 1)
        self.first = self._failed(app, a, 'transient', 'a-1')
        cache.clear()
        rounds, said, start = self._run(app, model, lambda pk: 'transient', calls=1,
                                        outcome=batch_plan.STOPPED)
        self.assertEqual([[]], rounds)
        start.assert_not_called()
        ends = [message for pk, message in said if 'Fin de passe' in message]
        self.assertEqual(['Fin de passe du lot : échec passager, non relancé : le lot a été arrêté.'], ends)

    def test_switching_the_mode_of_a_lot_is_what_its_relaunches_follow(self):
        """Third fresh review : `set_mode` rewrites the NOTE of every card of the lot — the end of
        pass reads its mode there, a card already failed included."""
        from django.core.cache import cache

        from wama.common.services import batch_plan
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        app, model = _lot_surfaces()[0]
        user = get_user_model().objects.create_superuser('lot_switched', password='x')
        _lot, (a,) = _lot_de(model, user, 1)
        self.first = self._failed(app, a, 'transient', 'a-1')
        cache.clear()
        batch_plan.note_gesture(model, a.pk, {'mode': batch_plan.OPTIMIZED, 'id': 'g', 'user': user.pk})
        batch_plan.set_mode(a, app, batch_plan.SEQUENTIAL)
        _rounds, _said, start = self._run(app, model, lambda pk: None, calls=1)
        self.assertIsNone(start.call_args.kwargs['batch_mode'], 'sequential : no gesture')


class ALotTurnsItsCardsOffTest(TestCase):
    """2026-12-20 (Fabien : « un fonctionnement général et commun dans tout WAMA, pour toutes les
    cards, même imbriquées » ; l'activation PORTÉE PAR LE LOT) : the rule of `ACardTurnedOffTest`
    widened to the other container of a card. A card of a lot is turned off BY ITS LOT, which keeps
    the cards it leaves aside (`BatchActivity`) — one truth per card : its composing source if it
    has one, else its lot. Held on EVERY surface whose cards live in a lot."""

    def _lot(self, model, n=3):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        self.user = get_user_model().objects.create_superuser(
            f'lot_off_{model._meta.label_lower}'.replace('.', '_')[:60], password='x')
        return _lot_de(model, self.user, n)

    def test_a_card_of_a_lot_is_turned_off_by_its_lot_on_every_surface(self):
        from wama.common.models import BatchActivity
        from wama.common.services import card_activity
        surfaces = _lot_surfaces()
        self.assertGreater(len(surfaces), 5, 'the surfaces whose cards live in a lot')
        for app, model in surfaces:
            with self.subTest(app=app):
                lot, (a, b, c) = self._lot(model)
                self.assertTrue(card_activity.is_active(a))
                self.assertTrue(card_activity.set_active(a, False))
                self.assertFalse(card_activity.set_active(a, False), 'already off : unchanged')
                self.assertEqual({str(a.pk)}, card_activity.inactive_ids([a, b, c]))
                self.assertEqual([b, c], card_activity.active_only([a, b, c]))
                # « Activer seulement la sélection » : the OTHER cards of the lot go off.
                self.assertEqual(1, card_activity.keep_only([b]), 'only c changed : a was off')
                self.assertEqual({str(a.pk), str(c.pk)}, card_activity.inactive_ids([a, b, c]))
                self.assertEqual(2, card_activity.set_many([a, c], True))
                self.assertEqual(set(), card_activity.inactive_ids([a, b, c]))
                from wama.common.services.batch_settings import address
                self.assertFalse(BatchActivity.objects.filter(**address(lot)).exists(),
                                 'the row goes when nothing is left aside')
                card_activity.set_active(b, False)
                where = address(lot)
                lot.delete()       # what the lot's signal does to a lot « clear all » emptied
                self.assertFalse(BatchActivity.objects.filter(**where).exists(),
                                 'the state goes with its lot, whatever deletes it')

    def test_reading_a_queue_s_activation_costs_the_same_for_three_cards_or_six(self):
        """Revérification du 2026-12-20 : `inactive_ids` lisait le lot de chaque card à part
        (deux requêtes par card, jusqu'à 500 cards par lecture du menu). Le lot se charge en masse
        (`batch_common.prefetch_batches`) : le compte ne dépend plus du nombre de cards."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from wama.common.services import card_activity
        for app, model in _lot_surfaces():
            with self.subTest(app=app):
                _lot, cards6 = self._lot(model, 6)
                counts = []
                for cards in (cards6[:3], cards6):
                    fresh = list(model.objects.filter(pk__in=[c.pk for c in cards]))
                    with CaptureQueriesContext(connection) as seen:
                        card_activity.inactive_ids(fresh)
                    counts.append(len(seen))
                self.assertEqual(counts[0], counts[1], counts)

    def test_the_activation_of_derived_cards_reads_their_source_once(self):
        """2026-12-29: the queue counts the ACTIVE cards of every lot filed under a source ; each derived card
        read its source, the lot of the source and its state — three queries a card, at every page."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from wama.common.services import card_activity
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.derived_cards import variation_role
        surfaces = [(app, model) for app, model in _lot_surfaces()
                    if any(f.name == 'derived_from' for f in model._meta.get_fields())]
        self.assertTrue(surfaces)
        for app, model in surfaces:
            with self.subTest(app=app):
                _lot, sources = self._lot(model, 6)
                ids = []
                for source in sources:
                    card = _instance(model, self.user)
                    model.objects.filter(pk=card.pk).update(derived_from=source, derived_role=variation_role('m'))
                    ids.append(card.pk)
                card_activity.set_active(sources[0], False)
                counts = []
                for some in (ids[:3], ids):
                    fresh = list(model.objects.filter(pk__in=some))
                    with CaptureQueriesContext(connection) as seen:
                        self.assertEqual({str(ids[0])}, card_activity.inactive_ids(fresh))
                    counts.append(len(seen))
                self.assertEqual(counts[0], counts[1], counts)

    def test_a_card_in_no_lot_has_nothing_containing_it(self):
        from wama.common.services import card_activity
        from wama.common.tests.tests_queue_delete_contract import _instance
        app, model = _lot_surfaces()[0]
        user = get_user_model().objects.create_user('lot_off_alone', password='x')
        alone = _instance(model, user)
        self.assertTrue(card_activity.is_active(alone))
        with self.assertRaisesMessage(RuntimeError, "n'est dans aucun lot"):
            card_activity.set_active(alone, False)

    def test_what_follows_a_source_turned_off_depends_on_its_kind(self):
        """Fabien, 2026-12-24 : a variation and a part follow their source ; an extract is a medium of
        its own and keeps its state. The gesture SAYS which extracts it leaves active — by the route
        and by the tool. Read on every surface whose cards derive from one another."""
        from django.urls import reverse
        from wama import tool_api
        from wama.common.services import card_activity
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.derived_cards import (PART, SEGMENT, VARIATION, role_kind,
                                                     segment_role, segments_role, variation_role)
        roles = {'nested part': False, variation_role('some-model'): False,
                 segment_role(1, 2): True, segments_role([(1, 2), (4, 5)]): True}
        self.assertEqual([PART, VARIATION, SEGMENT, SEGMENT], [role_kind(r) for r in roles])
        surfaces = [(app, model) for app, model in _lot_surfaces()
                    if any(f.name == 'derived_from' for f in model._meta.get_fields())]
        self.assertTrue(surfaces, 'no surface whose cards derive from one another')
        for app, model in surfaces:
            with self.subTest(app=app):
                _lot, (source, _other, _third) = self._lot(model)
                daughters = {}
                for role in roles:
                    card = _instance(model, self.user)
                    model.objects.filter(pk=card.pk).update(derived_from=source, derived_role=role)
                    daughters[role] = card.pk
                # L'extrait d'une VARIATION : la variation s'éteint avec la source, lui non.
                deep = _instance(model, self.user)
                model.objects.filter(pk=deep.pk).update(derived_role=segment_role(7, 8),
                                                        derived_from=daughters[variation_role('some-model')])
                fresh = lambda: {role: model.objects.get(pk=pk) for role, pk in daughters.items()}
                self.assertEqual(set(), card_activity.inactive_ids(fresh().values()))
                self.client.force_login(self.user)
                said = self.client.post(reverse('common:api_card_active', args=[app, source.pk]),
                                        {'active': 'false'}).json()
                extracts = [daughters[role] for role, stays in roles.items() if stays] + [deep.pk]
                self.assertEqual(extracts, said.get('active_extracts'), said)
                cards = fresh()
                self.assertEqual(roles, {r: card_activity.is_active(c) for r, c in cards.items()})
                self.assertEqual({str(daughters[r]) for r, stays in roles.items() if not stays},
                                 card_activity.inactive_ids(cards.values()))
                self.assertEqual(extracts, tool_api.set_card_active(
                    self.user, app, source.pk, False).get('active_extracts'))
                back = tool_api.set_card_active(self.user, app, source.pk, True)
                self.assertNotIn('active_extracts', back, 'turning on leaves nothing to say')

    def test_a_launch_whose_cards_are_all_off_says_so(self):
        """Fabien, 2026-12-24 : a lot whose cards are all off launches nothing AND says why — the ▶
        of the lot, « Tout lancer » and the assistant."""
        from django.urls import NoReverseMatch, reverse
        from wama import tool_api
        from wama.common.services import card_activity
        asked = 0
        for app, model in _lot_surfaces():
            with self.subTest(app=app):
                lot, cards = self._lot(model)
                card_activity.set_many(cards, False)
                refused = tool_api.launch_batch(self.user, app, lot.pk)
                self.assertIn('désactivées', refused.get('error', ''), refused)
                self.assertNotIn('started', refused)
                try:
                    url = reverse(f'{app}:start_all')
                except NoReverseMatch:
                    continue
                self.client.force_login(self.user)
                said = self.client.post(url).json()
                self.assertEqual([], said.get('started'), said)
                self.assertIn('désactivées', said.get('nothing', ''), said)
                asked += 1
        self.assertGreater(asked, 5, 'the queues asked')

    def test_the_route_and_the_tool_take_a_selection(self):
        from django.urls import reverse
        from wama import tool_api
        from wama.common.services import card_activity
        app, model = _lot_surfaces()[0]
        _lot, (a, b, c) = self._lot(model)
        url = reverse('common:api_card_active', args=[app, 0])
        self.client.force_login(self.user)
        said = self.client.post(url, {'ids': [a.pk, b.pk], 'active': 'false'}).json()
        self.assertEqual((False, 2), (said['active'], said['changed']), said)
        listed = self.client.get(url, {'ids': f'{a.pk},{b.pk},{c.pk}'}).json()
        self.assertEqual(sorted([str(a.pk), str(b.pk)]), listed['inactive'])
        said = self.client.post(url, {'ids': [c.pk], 'only': 'true'}).json()
        self.assertTrue(said['only'], said)
        self.assertEqual(400, self.client.post(url, {'ids': [a.pk]}).status_code,
                         'neither active nor only')
        # The assistant READS the state it writes (revérification du 2026-12-20).
        listed = {row['id']: row['active'] for row in tool_api.list_my_items(self.user, app=app)['items']}
        self.assertEqual((False, False, True), (listed[a.pk], listed[b.pk], listed[c.pk]), listed)
        done = tool_api.set_card_active(self.user, app, ids=[a.pk, b.pk, c.pk], active=True)
        self.assertEqual(set(), card_activity.inactive_ids([a, b, c]), done)
        stranger = get_user_model().objects.create_user('lot_off_stranger', password='x')
        self.client.force_login(stranger)
        self.assertEqual(404, self.client.post(url, {'ids': [a.pk], 'active': 'false'}).status_code)
        self.assertEqual(set(), card_activity.inactive_ids([a]), 'nothing written for a stranger')


class TheOrderOfALotIsReadAndSwitchedTest(TestCase):
    """Marche 6 of the lot scheduler (2026-12-24, `ROUTE §10.6` 4.5) : ONE common route says what a
    running lot is doing (`batch_plan.lot_progress`, recalculated at each reading on the REAL cards
    and pipeline of the surface) and switches its mode (`set_mode`) — the address of the other
    common routes of a lot, no route per app. Held on EVERY surface whose cards live in a lot."""

    def test_every_lot_surface_reads_its_order_and_switches_it(self):
        from django.core.cache import cache
        from django.http import Http404
        from django.test import RequestFactory
        from django.urls import reverse
        from wama.common.services import batch_plan
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.task_skeleton import _launch_key, open_launch
        from wama.common.views import api_batch_order
        stranger = get_user_model().objects.create_user('lot_order_stranger', password='x')
        held = 0
        for app, model in _lot_surfaces():
            if not any(f.name == 'task_id' for f in model._meta.concrete_fields):
                continue
            held += 1
            with self.subTest(app=app):
                owner = get_user_model().objects.create_superuser(f'lot_order_{held}', password='x')
                lot, cards = _lot_de(model, owner, 3)
                key = DetailRegistry.surface_or_label(model)
                for index, card in enumerate(cards[:2]):
                    model.objects.filter(pk=card.pk).update(status='RUNNING', task_id=f'order-{card.pk}')
                    cache.set(_launch_key(key, card.pk), {'task': f'order-{card.pk}', 'facts': {
                        batch_plan.MODE: batch_plan.OPTIMIZED}}, 600)
                url = reverse('common:api_batch_order', args=[app, lot.pk])
                self.client.force_login(owner)
                told = self.client.get(url)
                self.assertEqual(200, told.status_code, told.content[:300])
                told = told.json()
                self.assertEqual((batch_plan.OPTIMIZED, 2, batch_plan.SEQUENTIAL),
                                 (told['mode'], told['open'], told['switch'].get('mode')))
                self.assertIn('modèle après modèle', told['lines'][0]['text'])
                self.assertEqual(400, self.client.post(url, {'mode': 'fastest'}).status_code)
                with mock.patch.object(batch_plan, '_wake_ready') as wake:
                    switched = self.client.post(url, {'mode': batch_plan.SEQUENTIAL})
                self.assertEqual(200, switched.status_code, switched.content[:300])
                switched = switched.json()
                self.assertEqual((True, 2, batch_plan.SEQUENTIAL, batch_plan.OPTIMIZED),
                                 (switched['success'], switched['switched'], switched['mode'],
                                  switched['switch'].get('mode')))
                wake.assert_called_once()
                self.assertEqual([batch_plan.SEQUENTIAL] * 2,
                                 [open_launch(key, card.pk)[1][batch_plan.MODE] for card in cards[:2]])
                for method in ('get', 'post'):
                    request = getattr(RequestFactory(), method)('/', {'mode': batch_plan.OPTIMIZED})
                    request.user = stranger
                    with self.assertRaises(Http404):
                        api_batch_order(request, surface=app, pk=lot.pk)
        self.assertGreater(held, 5, 'the surfaces whose cards live in a lot and carry a launch')


class AnAddedProcessRunsByTheCommonGlueTest(TestCase):
    """Marche 3 : a process the card adds is played by the task skeleton like the others, through
    the COMMON glue (`function_process`) — the function of the catalogue by the Studio's door
    (`run_pure_function`), its typed inputs read from what its upstreams STORED in the card's work
    file, its output stored there : the line keeps its ADDRESS (file, table) and the fingerprint of
    its CONTENT, never a value in WAMA's base. Which world stores is registered
    (`register_work_store`) : here a store in memory."""

    def setUp(self):
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG, FunctionSpec, PortSpec
        from wama.common.services import function_process
        self.app, self.model = _adopters()[0]
        self.load_spec = f'{self.app}.load'
        self._register_load('table')
        self.addCleanup(FUNCTION_CATALOG.pop, self.load_spec, None)
        for key in _card_functions():
            self.addCleanup(FUNCTION_CATALOG.pop, key, None)
        self.declared = AppPipeline(self.app, (ProcessSpec('load'),), label='Demo')
        from wama.common.services.process_pipeline import _load_declarations
        _load_declarations()      # restored as it is NOW : the fleet stays for the next tests
        patched = mock.patch.dict(APP_PIPELINES, {self.app: self.declared})
        patched.start()
        self.addCleanup(patched.stop)
        self.store = _MemoryWorkStore()
        stored = mock.patch.object(function_process, '_STORE', self.store)
        stored.start()
        self.addCleanup(stored.stop)
        self.user = get_user_model().objects.create_user('card_glue', password='x')
        self.load = self._stores_rows

    def _register_load(self, data_type):
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG, FunctionSpec, PortSpec
        FUNCTION_CATALOG[self.load_spec] = FunctionSpec(
            key=self.load_spec, name='load', description='', category='transform',
            outputs=[PortSpec('rows', data_type)])

    def _stores_rows(self, element, ctx):
        """A DECLARED process that stores typed data in the work file — what a source process
        of the Data Analyzer will do ; the contract the added processes read."""
        import pandas as pd
        from django.conf import settings
        from wama.common.catalog.data_types import TypedFrame
        from wama.common.services import function_process
        rel = function_process.work_file(element, self.store.extension)
        self.addCleanup(Path(settings.MEDIA_ROOT, rel).unlink, missing_ok=True)
        done = self.store.write(Path(settings.MEDIA_ROOT, rel), 'load',
                                TypedFrame(pd.DataFrame({'value': [1.0, 2.0, 3.0]}), 'table'))
        return {'output_ref': rel, 'output_table': done['table'],
                'output_fingerprint': done['fingerprint'], 'label': 'load'}

    def _card(self, *added):
        """A card whose pipeline adds `added` : (id, canvas app, params, upstream)."""
        from wama.common.services import card_pipelines
        item = _instance(self.model, self.user)
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        card_pipelines.set_added(item, self._graph(*added))
        return item

    def _graph(self, *added):
        graph = self.declared.graph()
        for key, app, params, upstream in added:
            graph['nodes'].append({'id': key, 'app': app, 'params': params})
            graph['links'].append({'from': upstream, 'to': key, 'to_port': None})
        return graph

    def _stale_after(self, item, *added):
        """What a page sees stale once the card's addition is saved again as `added`."""
        from wama.common.services import card_pipelines
        from wama.common.services.process_pipeline import pipeline_of
        card_pipelines.set_added(item, self._graph(*added))
        fresh = self.model.objects.get(pk=item.pk)
        return pipeline_of(fresh).refresh(fresh)

    def _run(self, item):
        from wama.common.utils.task_skeleton import run_item_task
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=self.app, model=self.model, item_id=item.pk,
                          pipeline=self.declared, processes={'load': self.load})
        return self.model.objects.get(pk=item.pk)

    def _stored(self, row, table):
        from django.conf import settings
        return self.store.read(Path(settings.MEDIA_ROOT, row.output_ref), table)

    def test_the_added_processes_run_after_the_declared_one_and_store_their_output(self):
        item = self._run(self._card(
            ('scaled', 'function:demo_card_glue.scaled', {'factor': 10}, 'load'),
            ('total', 'function:demo_card_glue.total', {}, 'scaled')))
        self.assertEqual('SUCCESS', item.status,
                         {r.node_id: r.error_message for r in process_runs.lines(item)})
        lines = {row.node_id: row for row in process_runs.lines(item)}
        self.assertEqual({'load', 'scaled', 'total'}, set(lines))
        scaled, total = lines['scaled'], lines['total']
        self.assertEqual(('function', 'demo_card_glue.scaled', JOB_SUCCESS, 'scaled'),
                         (scaled.process_kind, scaled.process_key, scaled.status,
                          scaled.output_summary.get('table')))
        self.assertEqual(scaled.output_ref, total.output_ref, 'ONE work file per card')
        self.assertIn(f'users/{self.user.pk}/temp/work/', scaled.output_ref)
        self.assertEqual([60.0], self._stored(total, 'total').df['total'].tolist(),
                         'its setting reached the function, its upstream fed the next one')
        self.assertTrue(scaled.output_summary.get('fingerprint'),
                        'the fingerprint of the CONTENT, not of the shared file')
        self.assertEqual(([1.0, 2.0, 3.0], None),
                         (self.store.bases['scaled'].df['value'].tolist(), self.store.bases['total']),
                         'a function that KEEPS the key (declared category) hands its input table to '
                         'the store as its base — `WAMA_DATA_WORLD §11.8 ⑩.2` point 3 ; an aggregate, '
                         'which changes the key, none')

    def _waits_for_a_place(self, while_waiting):
        """Every calculation of the added process waits one turn for its CPU place ;
        `while_waiting()` is called during that turn."""
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG
        from wama.common.services import resource_governor as gov
        takes = iter([None, '0'])
        patches = [mock.patch.dict(FUNCTION_CATALOG['demo_card_glue.scaled'].cost, {'cpu_bound': True}),
                   mock.patch.object(gov, '_redis', return_value=mock.Mock()),
                   mock.patch.object(gov, '_cpu_try_take', side_effect=lambda *args: next(takes)),
                   mock.patch.object(gov, '_cpu_give_back'),
                   mock.patch('time.sleep', side_effect=lambda seconds: while_waiting())]
        for patched in patches:
            patched.start()
            self.addCleanup(patched.stop)

    def test_a_calculation_that_waits_for_its_place_says_it_on_its_line(self):
        """2026-12-25 : the step's line waits, the card stays « en cours » — the rule of a service
        that is not ready —, then the line resumes and its duration leaves the wait out."""
        item, seen = self._card(('scaled', 'function:demo_card_glue.scaled', {}, 'load')), []

        def look():
            row = process_runs.line(item, 'scaled')
            seen.append((row.status, self.model.objects.get(pk=item.pk).status, row.started_at))

        self._waits_for_a_place(look)
        with mock.patch('wama.common.utils.task_skeleton.TaskContext.console') as console:
            self.assertEqual('SUCCESS', self._run(item).status)
        self.assertEqual([('AWAITING_RESOURCES', 'RUNNING')], [found[:2] for found in seen])
        row = process_runs.line(item, 'scaled')
        self.assertEqual(JOB_SUCCESS, row.status)
        self.assertGreater(row.started_at, seen[0][2], 'the wait is not in its duration')
        told = ' '.join(str(call.args[0]) for call in console.call_args_list)
        self.assertIn('attend son tour', told)
        self.assertIn('reprend', told)

    def test_a_card_stopped_while_it_waits_for_its_place_is_left_as_the_stop_put_it(self):
        item = self._card(('scaled', 'function:demo_card_glue.scaled', {}, 'load'))
        turns = []

        def stop():
            turns.append(self.model.objects.filter(pk=item.pk).update(status='PENDING'))
            self.assertLess(len(turns), 5, 'the wait goes on after the stop')

        self._waits_for_a_place(stop)
        from wama.common.services import resource_governor as gov
        with mock.patch('wama.common.utils.task_skeleton.CURRENT_CHECK_S', 0), \
                mock.patch.object(gov, '_cpu_try_take', return_value=None):
            self.assertEqual('PENDING', self._run(item).status)
        self.assertNotIn('scaled', self.store.bases, 'the calculation never ran')

    def test_a_port_no_upstream_feeds_is_refused_by_name(self):
        """The added process downstream of nothing typed (a media process) : its required port is
        not fed, and the card fails SAYING which port."""
        self._register_load('audio')
        self.load = lambda element, ctx: {'label': 'a media'}
        item = self._run(self._card(('scaled', 'function:demo_card_glue.scaled', {}, 'load')))
        self.assertEqual('FAILURE', item.status)
        self.assertIn('port « rows »', process_runs.line(item, 'scaled').error_message)

    def test_an_added_process_bound_to_an_app_has_no_glue_and_is_refused_by_name(self):
        item = self._run(self._card(('job', 'function:demo_card_glue.job', {}, 'load')))
        self.assertEqual('FAILURE', item.status)
        self.assertIn('process sans glu : job', getattr(item, 'error_message', ''))

    def test_without_a_world_that_stores_typed_data_the_process_is_refused_by_name(self):
        from wama.common.services import function_process
        item = self._card(('scaled', 'function:demo_card_glue.scaled', {}, 'load'))
        self.load = lambda element, ctx: {'label': 'load'}
        with mock.patch.object(function_process, '_STORE', None):
            item = self._run(item)
        self.assertEqual('FAILURE', item.status)
        self.assertIn('aucun monde ne range', process_runs.line(item, 'scaled').error_message)

    def test_a_setting_of_an_added_process_stales_it_and_its_downstream_only(self):
        """Marche 4 : the photo of an added process holds the settings of its NODE — changing one
        stales it and what reads it, never its upstream ; saving the same settings (or the same
        value written differently) stales nothing."""
        added = [('scaled', 'function:demo_card_glue.scaled', {'factor': 10}, 'load'),
                 ('total', 'function:demo_card_glue.total', {}, 'scaled')]
        item = self._run(self._card(*added))
        self.assertEqual('SUCCESS', item.status,
                         {r.node_id: r.error_message for r in process_runs.lines(item)})
        self.assertEqual(set(), self._stale_after(item, *added))
        self.assertEqual(set(), self._stale_after(
            item, ('scaled', 'function:demo_card_glue.scaled', {'factor': '10'}, 'load'), added[1]))
        self.assertEqual({'scaled', 'total'}, self._stale_after(
            item, ('scaled', 'function:demo_card_glue.scaled', {'factor': 4}, 'load'), added[1]))

    def test_a_module_is_stale_when_its_override_or_its_referenced_pipeline_changes(self):
        """A meta-process photographs each member of its DEPLOYED graph : the card's override and a
        change by the author of the referenced pipeline (read at each launch) both stale it."""
        from wama.common.services import card_pipelines
        sub = {'nodes': [{'id': 'scale', 'app': 'function:demo_card_glue.scaled',
                          'params': {'factor': 2}},
                         {'id': 'sum', 'app': 'function:demo_card_glue.total', 'params': {}}],
               'links': [{'from': 'scale', 'to': 'sum', 'to_port': None}]}
        resolve = mock.patch.object(card_pipelines, 'resolver_for',
                                    lambda item: (lambda key: ('Module', sub)))
        resolve.start()
        self.addCleanup(resolve.stop)
        module = ('module', 'pipeline:7', {'scale': {'factor': 5}}, 'load')
        item = self._run(self._card(module))
        self.assertEqual('SUCCESS', item.status,
                         {r.node_id: r.error_message for r in process_runs.lines(item)})
        self.assertEqual(set(), self._stale_after(item, module))
        self.assertEqual({'module'}, self._stale_after(
            item, ('module', 'pipeline:7', {'scale': {'factor': 6}}, 'load')))
        self.model.objects.filter(pk=item.pk).update(status='RUNNING')
        item = self._run(self.model.objects.get(pk=item.pk))
        self.assertEqual(set(), self._stale_after(
            item, ('module', 'pipeline:7', {'scale': {'factor': 6}}, 'load')), 'replayed')
        sub['nodes'][1]['app'] = 'function:demo_card_glue.scaled'
        self.assertEqual({'module'}, self._stale_after(
            item, ('module', 'pipeline:7', {'scale': {'factor': 6}}, 'load')),
            "the author of the referenced pipeline changed a member's function")

    def test_retiring_the_card_releases_its_work_file_and_never_deletes_it(self):
        """The work file is the card's : retiring the card ANNOUNCES it (`released_files`), it
        then lives under the rule of the temporary folder — never a silent deletion."""
        from django.conf import settings
        from wama.common.models import ReleasedFile
        from wama.common.utils.queue_duplication import release_card_files
        item = self._run(self._card(('scaled', 'function:demo_card_glue.scaled', {}, 'load')))
        rel = process_runs.line(item, 'scaled').output_ref
        release_card_files(item)
        self.assertTrue(Path(settings.MEDIA_ROOT, rel).is_file(), 'the file stays')
        (row,) = ReleasedFile.objects.filter(path=rel)
        self.assertIn('fichier de travail', row.origin)

    def test_a_module_plays_its_members_in_order_on_ONE_line(self):
        """A META-PROCESS (one `pipeline` node per module) : its members run in the order of its
        deployed graph, data in memory from one to the next, ONE line of kind `pipeline` whose
        table is the output of its terminal member."""
        from wama.common.services import card_pipelines
        sub = {'nodes': [{'id': 'scale', 'app': 'function:demo_card_glue.scaled',
                          'params': {'factor': 2}},
                         {'id': 'sum', 'app': 'function:demo_card_glue.total', 'params': {}}],
               'links': [{'from': 'scale', 'to': 'sum', 'to_port': None}]}
        with mock.patch.object(card_pipelines, 'resolver_for',
                               lambda item: (lambda key: ('Module', sub))):
            item = self._run(self._card(('module', 'pipeline:7', {'scale': {'factor': 5}},
                                         'load')))
        self.assertEqual('SUCCESS', item.status,
                         {r.node_id: r.error_message for r in process_runs.lines(item)})
        line = process_runs.line(item, 'module')
        self.assertEqual(('pipeline', 'pipeline:7', 'module/sum'),
                         (line.process_kind, line.process_key, line.output_summary.get('table')))
        self.assertEqual([30.0], self._stored(line, 'module/sum').df['total'].tolist(),
                         'the override reached its member : (1 + 2 + 3) × 5')

    def test_a_member_link_that_names_its_port_lands_on_it_as_in_the_studio(self):
        """Inside a module, a link that NAMES its port enters that port — the rule of the Studio's
        executor for the same graph ; two ports of one type would otherwise take the links in
        their order."""
        import pandas as pd
        from wama.common.catalog.data_types import TypedFrame
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG, FunctionSpec, PortSpec
        from wama.common.services import card_pipelines

        def minus(left, right):
            return TypedFrame(pd.DataFrame({'total': [float(left.df['value'].sum()
                                                            - right.df['value'].sum())]}), 'table')
        FUNCTION_CATALOG['demo_card_glue.minus'] = FunctionSpec(
            key='demo_card_glue.minus', name='minus', description='', category='aggregate',
            fn=minus, inputs=[PortSpec('left', 'table'), PortSpec('right', 'table')],
            outputs=[PortSpec('total', 'table')])
        self.addCleanup(FUNCTION_CATALOG.pop, 'demo_card_glue.minus', None)
        sub = {'nodes': [{'id': 'big', 'app': 'function:demo_card_glue.scaled',
                          'params': {'factor': 10}},
                         {'id': 'same', 'app': 'function:demo_card_glue.scaled',
                          'params': {'factor': 1}},
                         {'id': 'diff', 'app': 'function:demo_card_glue.minus', 'params': {}}],
               'links': [{'from': 'big', 'to': 'diff', 'to_port': 'right'},
                         {'from': 'same', 'to': 'diff', 'to_port': 'left'}]}
        with mock.patch.object(card_pipelines, 'resolver_for',
                               lambda item: (lambda key: ('Module', sub))):
            item = self._run(self._card(('module', 'pipeline:8', {}, 'load')))
        self.assertEqual('SUCCESS', item.status,
                         {r.node_id: r.error_message for r in process_runs.lines(item)})
        line = process_runs.line(item, 'module')
        self.assertEqual([6.0 - 60.0], self._stored(line, 'module/diff').df['total'].tolist())


class ThePureFunctionDoorTest(SimpleTestCase):
    """`run_pure_function` is THE door of a pure function — the Studio's executor and the glue of
    a card both go through it : what it decides holds for both."""

    def test_the_estimate_facet_of_the_output_port_travels_with_the_data(self):
        import pandas as pd
        from wama.common.catalog.data_types import TypedFrame
        from wama.common.catalog.function_catalog import FunctionSpec, PortSpec
        from wama.common.services.function_process import run_pure_function
        spec = FunctionSpec(
            key='demo_door.speed', name='speed', description='', category='transform',
            fn=lambda frame: TypedFrame(frame.df, 'table'), inputs=[PortSpec('rows', 'table')],
            outputs=[PortSpec('speed', 'table', estimates='distance', derived_from=['gps'],
                              uncertainty=1.0)])
        frame = TypedFrame(pd.DataFrame({'value': [1.0]}), 'table')
        facet = run_pure_function(spec, {'rows': frame}, {}).meta.get('estimate') or {}
        self.assertEqual(('distance', 'demo_door.speed'), (facet.get('quantity'), facet.get('name')))


class TheBatchPlanTest(SimpleTestCase):
    """`batch_plan` (decisions of Fabien from 2026-12-10 to 2026-12-13, `ROUTE §10.6` 4.5) : the
    plan of a batch says, from the declarations alone, which step is COMMON to the cards and which
    VARIES ; and in which ORDER the batch plays — by batch rounds, a model serving every step that
    falls to it before another replaces it — with what that order saves on the sequential one."""

    @staticmethod
    def _lot(*cards):
        """`[(card, [CardStep…]), …]` from `(card, (step, model), …)` tuples, in pipeline order."""
        from wama.common.services.batch_plan import CardStep
        return [(card, [CardStep(card, key, model, order)
                        for order, (key, model) in enumerate(steps)]) for card, *steps in cards]

    @staticmethod
    def _shape(rounds):
        return [(r.model, [card for card, _steps in r.parts]) for r in rounds]

    def test_the_steps_of_a_card_are_cut_where_the_model_changes(self):
        from wama.common.services.batch_plan import segments
        ((_card, steps),) = self._lot((1, ('level', None), ('transcribe', 'w'), ('align', None),
                                       ('summarize', 'llm'), ('coherence', 'llm')))
        self.assertEqual([('w', ['level', 'transcribe', 'align']), ('llm', ['summarize', 'coherence'])],
                         [(model, [s.step for s in part]) for model, part in segments(steps)],
                         'a step without a known model plays in place ; one model, one run')

    def test_a_model_serves_all_its_steps_in_the_lot_before_another_replaces_it(self):
        from wama.common.services.batch_plan import optimized
        lot = self._lot((1, ('transcribe', 'w'), ('summarize', 'llm')),
                        (2, ('transcribe', 'canary'), ('summarize', 'llm')),
                        (3, ('transcribe', 'w'), ('summarize', 'llm')))
        self.assertEqual([('w', [1, 3]), ('canary', [2]), ('llm', [1, 2, 3])],
                         self._shape(optimized(lot)))
        self.assertEqual([('canary', [2]), ('w', [1, 3]), ('llm', [1, 2, 3])],
                         self._shape(optimized(lot, loaded='canary')),
                         'the model still loaded goes first')

    def test_the_gain_is_what_the_model_switches_of_the_sequential_order_cost(self):
        from wama.common.services.batch_plan import gain
        lot = self._lot((1, ('transcribe', 'w'), ('summarize', 'llm')),
                        (2, ('transcribe', 'canary'), ('summarize', 'llm')),
                        (3, ('transcribe', 'w'), ('summarize', 'llm')))
        got = gain(lot, cost=lambda model: (10.0, 2.0))
        # Sequential : 1 load, then 5 switches (load 10 + unload 2) ; optimized : 1 + 2 switches.
        self.assertEqual((70.0, 34.0, 36.0), (got['sequential_s'], got['optimized_s'], got['gain_s']))
        self.assertAlmostEqual(36 / 70, got['gain_share'])

    def test_a_card_whose_models_are_unknown_keeps_its_place_and_its_order(self):
        """Under « auto » not yet drawn, the plan does not guess : nothing to group, nothing gained."""
        from wama.common.services.batch_plan import gain, optimized, sequential
        lot = self._lot((1, ('transcribe', None)), (2, ('transcribe', None)))
        self.assertEqual(self._shape(sequential(lot)), self._shape(optimized(lot)))
        self.assertEqual(0.0, gain(lot, cost=lambda model: (10.0, 2.0))['gain_s'])

    def test_under_auto_the_scheduler_draws_for_the_launch_what_the_card_will_play(self):
        """Step 3b (2026-12-13) : before grouping, the scheduler DRAWS the model of each step of an
        open card, through the launch memory the card itself will read (`launch_fact`) — its model by
        the resolver the app gives the skeleton, a select by its declared draw. Counter-proof : the
        forecast (no launch, no `app_id`) draws nothing, and an unknown step keeps its place."""
        from wama.common.services import batch_plan
        pipeline, drawn = self._pipeline(), []

        def fact(app, card, name, draw, launch=None):
            drawn.append(name)
            return draw()
        card = _Element(backend='auto', llm_model='auto')
        with mock.patch('wama.common.utils.detail_registry.DetailRegistry.engine_field',
                        return_value='backend'), \
                mock.patch.object(AppPipeline, 'employs_card_model', lambda self, spec: spec.card_model), \
                mock.patch.object(AppPipeline, 'requested_model', lambda self, item: item.backend), \
                mock.patch.object(AppPipeline, 'model_settings',
                                  lambda self, spec: ('llm_model',) if spec.key == 'summarize' else ()), \
                mock.patch('wama.common.utils.task_skeleton.launch_fact', fact), \
                mock.patch('wama.common.utils.auto_model.launch_key',
                           lambda item, app, field: f'family:{field}'):
            forecast = [batch_plan.step_model(pipeline, pipeline.spec(k), card, {})
                        for k in ('transcribe', 'summarize')]
            self.assertEqual(([None, None], []), (forecast, drawn), 'the forecast never draws')
            launched = [batch_plan.step_model(pipeline, pipeline.spec(k), card, {},
                                              app_id='demo_pipeline',
                                              card_model=lambda item: 'family:whisper')
                        for k in ('transcribe', 'summarize')]
        from wama.common.utils.model_keys import catalog_key
        self.assertEqual([catalog_key(k, 'demo_pipeline') for k in ('family:whisper', 'family:llm_model')],
                         launched)
        self.assertEqual([batch_plan._CARD_MODEL, f'{batch_plan._SETTING_MODEL}llm_model'], drawn)

    def test_in_sequential_mode_a_card_never_yields_and_the_lot_is_not_read(self):
        from wama.common.services import batch_plan
        with mock.patch.object(batch_plan, 'launch_facts', return_value={}), \
                mock.patch.object(batch_plan, 'lot_state') as read:
            self.assertEqual('', batch_plan.must_yield(_Element(), 'demo_pipeline', 'render'))
        read.assert_not_called()

    # ── The modes (marche 4, 2026-12-14) ────────────────────────────────────────────────────────

    def test_the_mode_a_gesture_asks_for(self):
        """The ▶ of a lot that names no mode plays AUTO since the choice shows next to it and the
        lot says its order (marche 6, 2026-12-24 ; it was the sequential order until then) — the
        menu marks that same mode as the default, read from `mode_asked`, never written twice."""
        from wama.common.services import batch_plan
        self.assertEqual([batch_plan.AUTO, batch_plan.AUTO, batch_plan.SEQUENTIAL, batch_plan.OPTIMIZED],
                         [batch_plan.mode_asked(v) for v in ('', None, 'sequential', 'optimized')])
        choices = batch_plan.mode_choices()
        self.assertEqual(list(batch_plan.MODES), [c['value'] for c in choices])
        self.assertEqual([batch_plan.AUTO], [c['value'] for c in choices if c['default']])
        self.assertTrue(all(c['label'] and c['hint'] for c in choices))
        with self.assertRaises(ValueError):
            batch_plan.mode_asked('fastest')
        self.assertIsNone(batch_plan.gesture(batch_plan.SEQUENTIAL, None), 'the default : nothing kept')
        one, two = (batch_plan.gesture(batch_plan.AUTO, SimpleNamespace(pk=7)) for _ in range(2))
        self.assertEqual((batch_plan.AUTO, 7), (one['mode'], one['user']))
        self.assertNotEqual(one['id'], two['id'], 'one id per click')

    def test_auto_takes_the_optimized_order_only_when_the_gain_meets_both_thresholds(self):
        from wama.common.services.batch_plan import OPTIMIZED, SEQUENTIAL, auto_decision
        estimate = {'sequential_s': 700.0, 'optimized_s': 340.0, 'gain_s': 360.0,
                    'gain_share': 360 / 700}
        for (share, minutes), expected in (((25, 5), OPTIMIZED), ((60, 5), SEQUENTIAL),
                                           ((25, 7), SEQUENTIAL), ((0, 0), OPTIMIZED)):
            with self.subTest(share=share, minutes=minutes):
                decided = auto_decision(estimate, share, minutes)
                self.assertEqual(expected, decided['mode'])
                self.assertEqual((360.0, share, minutes),
                                 (decided['gain_s'], decided['share_pct'], decided['minutes']),
                                 'the decision says what it weighed')
        self.assertEqual(SEQUENTIAL, auto_decision({'gain_s': 0.0}, 0, 0)['mode'],
                         'no shared model, no gain : both orders are the same')

    def test_auto_is_settled_once_for_the_gesture_and_only_once_all_its_cards_have_left(self):
        """The first card of the gesture that asks before the view has launched them all plays
        sequential, nothing decided ; once they are all launched, the first that asks weighs the
        lot, and every card of the gesture reads that same decision — it enters each launch."""
        from django.core.cache import cache
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import _launch_key, open_launch
        chosen = batch_plan.gesture(batch_plan.AUTO, SimpleNamespace(pk=None))
        cards = [_Element(task_id=f'launch-{n}') for n in range(2)]
        for card in cards:
            cache.set(_launch_key('demo_pipeline', card.pk), {'task': card.task_id, 'facts': {
                batch_plan.MODE: batch_plan.AUTO,
                batch_plan.GESTURE: {'id': chosen['id'], 'user': None}}}, 600)
        estimate = {'sequential_s': 700.0, 'optimized_s': 340.0, 'gain_s': 360.0,
                    'gain_share': 360 / 700}
        with mock.patch.object(batch_plan, 'lot_state', return_value=([], None)) as read, \
                mock.patch.object(batch_plan, 'gain', return_value=estimate), \
                mock.patch.object(batch_plan, 'thresholds', return_value=(25, 5)):
            self.assertEqual(batch_plan.SEQUENTIAL, batch_plan.decide_auto(cards[0], 'demo_pipeline'))
            read.assert_not_called()
            self.assertEqual(batch_plan.AUTO, open_launch('demo_pipeline', cards[0].pk)[1][batch_plan.MODE])
            batch_plan.gesture_sent(chosen)
            self.assertEqual([batch_plan.OPTIMIZED] * 2,
                             [batch_plan.decide_auto(card, 'demo_pipeline') for card in cards])
        self.assertEqual(1, read.call_count, 'weighed once for the gesture')
        for card in cards:
            facts = open_launch('demo_pipeline', card.pk)[1]
            self.assertEqual((batch_plan.OPTIMIZED, 360.0),
                             (facts[batch_plan.MODE], facts[batch_plan.DECISION]['gain_s']))

    def test_switching_a_running_lot_to_sequential_wakes_the_cards_that_yielded(self):
        """« Se défait en un clic » : every OPEN card of the lot takes the mode ; in sequential,
        the turn of every card has come — the wake goes at once."""
        from django.core.cache import cache
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import _launch_key, open_launch
        cards = [_Element(task_id=f'switch-{n}', status=status)
                 for n, status in enumerate(('RUNNING', 'AWAITING_RESOURCES', 'SUCCESS'))]
        for card in cards:
            cache.set(_launch_key('demo_pipeline', card.pk), {'task': card.task_id, 'facts': {
                batch_plan.MODE: batch_plan.OPTIMIZED}}, 600)
        with mock.patch.object(batch_plan, 'lot_cards', return_value=cards), \
                mock.patch.object(batch_plan, '_wake_ready') as wake:
            self.assertEqual(2, batch_plan.set_mode(cards[0], 'demo_pipeline', batch_plan.SEQUENTIAL))
            with self.assertRaises(ValueError):
                batch_plan.set_mode(cards[0], 'demo_pipeline', batch_plan.AUTO)
        self.assertEqual([batch_plan.SEQUENTIAL, batch_plan.SEQUENTIAL, batch_plan.OPTIMIZED],
                         [open_launch('demo_pipeline', c.pk)[1][batch_plan.MODE] for c in cards])
        wake.assert_called_once_with(cards[0], 'demo_pipeline')

    # ── What the lot says (marche 6, 2026-12-24) ────────────────────────────────────────────────

    def _running_lot(self, mode, decision=None, yielded=(1,)):
        """Four cards — running, two waiting, one done — whose launch memory holds `mode`."""
        from django.core.cache import cache
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import _launch_key
        cards = [_Element(task_id=f'told-{mode}-{n}', status=status) for n, status in enumerate(
            ('RUNNING', 'AWAITING_RESOURCES', 'AWAITING_RESOURCES', 'SUCCESS'))]
        for index, card in enumerate(cards[:3]):
            facts = {batch_plan.MODE: mode, **({batch_plan.DECISION: decision} if decision else {}),
                     **({batch_plan.YIELDED: {'name': 'task'}} if index in yielded else {})}
            cache.set(_launch_key('demo_pipeline', card.pk),
                      {'task': card.task_id, 'facts': facts}, 600)
        return cards

    def test_the_lot_says_its_order_its_round_and_the_cards_that_wait(self):
        """What the mother card shows of a running lot is RECALCULATED from the launch memory of its
        cards : the mode and what AUTO weighed, the round being played and what is left after it,
        the cards waiting their round and those waiting a resource. Reading it draws no model
        (`lot_state(draw=False)`) and writes nothing in any launch."""
        from wama.common.services import batch_plan
        from wama.common.utils.task_skeleton import open_launch
        decision = batch_plan.auto_decision({'sequential_s': 2400.0, 'optimized_s': 1680.0,
                                             'gain_s': 720.0, 'gain_share': 0.3}, 25, 5)
        cards = self._running_lot(batch_plan.OPTIMIZED, decision)
        lot = self._lot((cards[0].pk, ('transcribe', 'w')), (cards[1].pk, ('summarize', 'llm')),
                        (cards[2].pk, ('transcribe', 'w'), ('summarize', 'llm')))
        before = [open_launch('demo_pipeline', card.pk) for card in cards]
        with mock.patch.object(batch_plan, 'lot_cards', return_value=cards), \
                mock.patch.object(batch_plan, 'lot_state', return_value=(lot, 'w')) as read, \
                mock.patch.object(batch_plan, '_last_passes', return_value={}):
            told = batch_plan.lot_progress(cards[0], 'demo_pipeline')
        read.assert_called_once_with(cards[0], 'demo_pipeline', draw=False)
        self.assertEqual(before, [open_launch('demo_pipeline', card.pk) for card in cards],
                         'reading the order of a lot changes nothing in its launches')
        self.assertEqual((batch_plan.OPTIMIZED, 3, decision),
                         (told['mode'], told['open'], told['decision']))
        order, current, waits_round, waits_resource = (line['text'] for line in told['lines'])
        self.assertIn('choisi automatiquement : environ 12 min de moins (30 % du lot)', order)
        self.assertEqual('Cycle en cours : w, 2 cards ; encore 1 cycle ensuite.', current)
        self.assertEqual('1 card attend son cycle.', waits_round)
        self.assertTrue(waits_resource.startswith('1 card attend une ressource'), waits_resource)
        self.assertEqual(batch_plan.SEQUENTIAL, told['switch']['mode'], 'undone in one click')

    def test_the_lot_says_why_auto_kept_the_sequential_order_and_offers_the_other(self):
        """AUTO settled on a card is the mode of the lot, whatever the cards that have not reached
        a step boundary still hold ; below the thresholds it says the estimate and the thresholds,
        without gain that grouping would save nothing ; a mode switched by hand says so. The round
        is not read outside the optimized order."""
        from wama.common.services import batch_plan
        low = batch_plan.auto_decision({'gain_s': 120.0, 'gain_share': 0.08}, 25, 5)
        none = batch_plan.auto_decision({'gain_s': 0.0}, 25, 5)
        for decision, said in ((low, 'le gain estimé (2 min, 8 % du lot) reste sous le seuil (25 % et 5 min)'),
                               (none, 'regrouper les modèles ne ferait rien gagner')):
            with self.subTest(said=said):
                cards = self._running_lot(batch_plan.AUTO, decision, yielded=())
                with mock.patch.object(batch_plan, 'lot_cards', return_value=cards), \
                        mock.patch.object(batch_plan, 'lot_state') as read, \
                        mock.patch.object(batch_plan, '_last_passes', return_value={}):
                    told = batch_plan.lot_progress(cards[0], 'demo_pipeline')
                read.assert_not_called()
                self.assertEqual(batch_plan.SEQUENTIAL, told['mode'])
                self.assertIn(said, told['lines'][0]['text'])
                self.assertEqual(batch_plan.OPTIMIZED, told['switch']['mode'])
        optimized = batch_plan.auto_decision({'gain_s': 720.0, 'gain_share': 0.3}, 25, 5)
        cards = self._running_lot(batch_plan.SEQUENTIAL, optimized, yielded=())
        with mock.patch.object(batch_plan, 'lot_cards', return_value=cards), \
                mock.patch.object(batch_plan, '_last_passes', return_value={}):
            told = batch_plan.lot_progress(cards[0], 'demo_pipeline')
        self.assertIn('choisi à la main', told['lines'][0]['text'])
        undecided = self._running_lot(batch_plan.AUTO, yielded=())
        with mock.patch.object(batch_plan, 'lot_cards', return_value=undecided), \
                mock.patch.object(batch_plan, '_last_passes', return_value={}):
            told = batch_plan.lot_progress(undecided[0], 'demo_pipeline')
        self.assertEqual((batch_plan.AUTO, {}), (told['mode'], told['switch']),
                         'nothing to switch while AUTO has not settled')

    def test_a_lot_at_rest_says_nothing_and_offers_no_switch(self):
        from wama.common.services import batch_plan
        cards = [_Element(task_id='', status=status) for status in ('SUCCESS', 'PENDING', 'FAILURE')]
        with mock.patch.object(batch_plan, 'lot_cards', return_value=cards), \
                mock.patch.object(batch_plan, 'lot_state') as read, \
                mock.patch.object(batch_plan, '_last_passes', return_value={}):
            told = batch_plan.lot_progress(cards[0], 'demo_pipeline')
        read.assert_not_called()
        self.assertEqual({'mode': '', 'decision': {}, 'open': 0, 'lines': [], 'switch': {}}, told)

    def test_the_lot_says_the_pass_of_its_repetition_and_the_cards_that_left_it(self):
        """« Passage 2 sur 3 : 2 cards sur 4 l'ont fini » — the pass being played is the one of
        the cards still open, a card is done with it when its last revision counted it under the
        launch it still carries ; a succeeded card whose last revision names a launch it no longer
        carries LEFT the repetition before its end (stopped between two passes, turned off, or its
        next pass could not be sent) : the lot says it, with what to do."""
        from django.core.cache import cache
        from wama.common.services import batch_plan
        from wama.common.utils.process_control import _passes_key
        played = {'id': 'rep', 'total': 3, 'user': None, 'keep': False, 'mode': batch_plan.SEQUENTIAL}
        cards = [_Element(task_id=f'pass-{n}', status=status) for n, status in enumerate(
            ('RUNNING', 'RUNNING', 'SUCCESS', 'SUCCESS', 'SUCCESS'))]
        cards[4].task_id = ''                         # it left : `end_passes` took its launch away
        for card in cards[:2]:
            cache.set(_passes_key(type(card), card.pk), {**played, 'number': 2}, 600)
        last = {cards[2].pk: {**played, 'number': 2, 'launch': cards[2].task_id},
                cards[3].pk: {**played, 'number': 2, 'launch': cards[3].task_id},
                cards[4].pk: {**played, 'number': 1, 'launch': 'pass-4'}}
        with mock.patch.object(batch_plan, 'lot_cards', return_value=cards), \
                mock.patch.object(batch_plan, 'launch_facts', return_value={}), \
                mock.patch.object(batch_plan, '_last_passes', return_value=last) as read:
            told = batch_plan.lot_progress(cards[0], 'demo_pipeline')
        self.assertEqual([c.pk for c in cards[2:]], [c.pk for c in read.call_args.args[1]],
                         'the durable count is read once, for the succeeded cards')
        passes, left = told['lines'][-2:]
        self.assertEqual('Passage 2 sur 3 : 2 cards sur 4 l’ont fini.', passes['text'])
        self.assertEqual(('warning', '1 card a quitté la répétition au passage 1 sur 3 : la relancer '
                                     'pour la reprendre.'), (left['level'], left['text']))

    def _pipeline(self):
        return AppPipeline('demo_pipeline', (
            ProcessSpec('level', watched=('level_target',)),
            ProcessSpec('transcribe', depends_on=('level',), watched=('backend',), card_model=True),
            ProcessSpec('align', depends_on=('transcribe',), card_model=True),
            ProcessSpec('summarize', depends_on=('transcribe',), watched=('summary_style',)),
            ProcessSpec('diarize', depends_on=('level',), toggle='speakers', degree='optional'),
        ), label='Demo')

    def _plan(self, *backends, **settings):
        from wama.common.services.batch_plan import compute
        cards = [_Element(backend=b, speakers=False, **settings) for b in backends]
        values = [{'backend': c.backend, **settings} for c in cards]
        with mock.patch.object(AppPipeline, 'employs_card_model',
                               lambda self, spec: spec.card_model):
            return cards, {s.step: s for s in compute(self._pipeline(), cards, values,
                                                      [c.backend for c in cards])}

    def test_what_no_varying_setting_reaches_is_common_and_the_rest_varies(self):
        _cards, plan = self._plan('whisper', 'canary', level_target=-20)
        self.assertFalse(plan['level'].varies, 'the leveller reads the audio only')
        self.assertEqual(('backend', '@model'), plan['transcribe'].because)
        self.assertEqual(('backend', '@model'), plan['summarize'].because,
                         'downstream of what varies, a process varies too, until a fusion')

    def test_a_tested_preprocessing_setting_makes_everything_after_it_vary(self):
        from wama.common.services.batch_plan import compute
        cards = [_Element(backend='whisper', level_target=t, speakers=False) for t in (-20, -16)]
        values = [{'backend': 'whisper', 'level_target': c.level_target} for c in cards]
        with mock.patch.object(AppPipeline, 'employs_card_model',
                               lambda self, spec: spec.card_model):
            plan = {s.step: s for s in compute(self._pipeline(), cards, values, ['whisper'] * 2)}
        self.assertEqual(('level_target',), plan['transcribe'].because)
        self.assertEqual([('whisper', (cards[0].pk, cards[1].pk))], list(plan['transcribe'].groups),
                         'one model for the whole stage : loaded once')

    def test_the_cards_of_a_model_follow_each_other_and_the_loaded_model_goes_first(self):
        cards, plan = self._plan('whisper', 'canary', 'whisper')
        self.assertEqual([('whisper', (cards[0].pk, cards[2].pk)), ('canary', (cards[1].pk,))],
                         list(plan['transcribe'].groups))
        self.assertEqual('canary', plan['align'].groups[0][0],
                         'the next stage starts with the model left loaded')
        self.assertEqual([(None, tuple(c.pk for c in cards))], list(plan['summarize'].groups),
                         'a process that does not employ the card model names its own at launch')

    def test_nothing_varies_in_a_batch_of_files_with_the_same_settings(self):
        _cards, plan = self._plan('whisper', 'whisper', 'whisper')
        self.assertFalse(any(stage.varies for stage in plan.values()))

    def test_a_step_switched_on_for_some_cards_only_is_a_tested_variation(self):
        """Measured on a real batch (5 cards, levelling ticked on 2) : the toggle is not among
        what the step watches, and the plan called the step common."""
        from wama.common.services.batch_plan import compute
        cards = [_Element(backend='whisper', speakers=on) for on in (True, False)]
        values = [{'backend': 'whisper', 'speakers': c.speakers} for c in cards]
        with mock.patch.object(AppPipeline, 'employs_card_model',
                               lambda self, spec: spec.card_model):
            plan = {s.step: s for s in compute(self._pipeline(), cards, values, ['whisper'] * 2)}
        self.assertEqual(('speakers',), plan['diarize'].because)
        self.assertFalse(plan['transcribe'].varies, 'counter-proof : a sibling branch stays common')

    def test_a_step_another_setting_rules_out_on_some_cards_varies_too(self):
        """The real case of the levelling : it takes place or not by `applies`, not by its toggle."""
        from wama.common.services.batch_plan import PART, compute
        pipeline = AppPipeline('demo_pipeline', (
            ProcessSpec('level', applies=lambda item, model_key: item.prepare),
            ProcessSpec('transcribe', depends_on=('level',), card_model=True),
        ), label='Demo')
        cards = [_Element(prepare=p) for p in (True, False)]
        with mock.patch.object(AppPipeline, 'employs_card_model',
                               lambda self, spec: spec.card_model):
            plan = {s.step: s for s in compute(pipeline, cards, [{}, {}], ['whisper'] * 2)}
        self.assertEqual((PART,), plan['level'].because)
        self.assertEqual((PART,), plan['transcribe'].because, 'what reads it inherits')

    def test_a_process_that_takes_place_for_no_card_has_no_stage(self):
        _cards, plan = self._plan('whisper', 'canary')
        self.assertNotIn('diarize', plan, 'switched off on every card')
        self.assertEqual(['level', 'transcribe', 'align', 'summarize'], list(plan))

    def test_the_summary_names_the_models_of_a_stage_that_varies(self):
        from wama.common.services.batch_plan import summary
        _cards, plan = self._plan('whisper', 'canary', 'whisper')
        self.assertIn('transcribe (whisper ×2, canary)', summary(list(plan.values())))
        self.assertTrue(summary(list(plan.values())).startswith('level → '))
