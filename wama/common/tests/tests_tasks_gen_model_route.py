"""`tasks_gen`, flavour MODEL (2026-10-08): an app whose schema picks a catalogue model BY TASK
gets its task body COMPOSED on the common launch door — no launch glue left to write. The body is
rendered from the reader's live manifest, then RUN against a real card with a fake engine: a
generated body that merely compiles proves nothing."""
import types
from typing import Optional
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.common.backends.ocr_base import OCRBackend
from wama.common.manifests.codegen.tasks_gen import model_route, render_tasks


def _seed_ocr_models():
    """The reader's OCR models as the catalogue declares them: their task, and the PORT they read
    (`inputs_required`). The card's ports DERIVE from them — an empty test catalogue gives the
    app only the generic fallback port `work`, which no contract takes (measured)."""
    from wama.model_manager.models import AIModel
    for key in ('reader:olmocr', 'reader:doctr', 'ollama:glm-ocr:latest'):
        AIModel.objects.create(model_key=key, name=key, model_type='ocr', source=key.split(':')[0],
                               vram_gb=1.0, is_available=True, is_downloaded=True,
                               is_proposed=False,
                               capabilities={'task': 'ocr', 'inputs_required': ['work_file']})


def _reader_manifest():
    """A COPY: the manifest holds the very objects of the app's schema (`PARAMS_JSON`), and the
    cases below mutate what they get — the first one poisoned the next ones before this copy
    (measured)."""
    import copy
    from wama.common.manifests.ingest import extract
    return copy.deepcopy(extract('app', 'reader'))


class _FakeOCR(OCRBackend):
    ENGINE = 'fake-ocr-engine'

    def load(self, model: Optional[str] = None) -> bool:
        return True

    @property
    def is_loaded(self) -> bool:
        return True

    def unload(self) -> None:
        pass

    def run(self, work_file, mode='auto', language='', progress_callback=None, on_partial=None):
        self.seen = {'work_file': work_file, 'mode': mode, 'language': language}
        if on_partial:
            on_partial('partial')
        return 'extracted text'


class _Ctx:
    def __init__(self):
        self.lines = []
        self.ensured = []

    def progress(self, *a, **k):
        pass

    def console(self, line, *a, **k):
        self.lines.append(line)

    def ensure_model(self, key):
        self.ensured.append(key)
        return key


def _load_generated(source: str):
    """The rendered file as a module of the reader's package (its relative imports resolve), the
    Celery decorator neutralised: the real task keeps its name in the registry."""
    module = types.ModuleType('wama.reader.generated_probe')
    module.__package__ = 'wama.reader'
    with mock.patch('celery.shared_task', lambda *a, **k: (lambda f: f)):
        exec(compile(source, '<generated tasks.py>', 'exec'), module.__dict__)
    return module


class TheRouteIsReadFromTheManifestTest(TestCase):
    """The extraction reads the database (model spec, catalogue): a `SimpleTestCase` gets a
    partial manifest — and the negative cases below would then pass VACUOUSLY. Hence `setUp`."""

    def setUp(self):
        _seed_ocr_models()
        self.assertIsNotNone(model_route(_reader_manifest()),
                             'the intact manifest must yield the route, or the cases prove nothing')

    def test_the_reader_states_everything_the_flavour_needs(self):
        route = model_route(_reader_manifest())
        self.assertEqual({'param': 'backend', 'task': 'ocr', 'domain': {'task': 'ocr'},
                          'port': 'work_file', 'input_field': 'input_file',
                          'result_field': 'result_text'},
                         {k: route[k] for k in ('param', 'task', 'domain', 'port', 'input_field',
                                                'result_field')})

    def test_a_work_port_the_contract_does_not_take_stays_a_hole(self):
        # The file reaches the contract under its PORT name: a port the OCR method does not name
        # would be swallowed or refused — no body rather than a body that loses its input.
        manifest = _reader_manifest()
        next(p for p in manifest['body']['ports']['inputs']
             if p.get('group') == 'travail')['id'] = 'work_audio'
        self.assertIsNone(model_route(manifest))

    def test_a_domain_over_several_tasks_is_not_one_body(self):
        manifest = _reader_manifest()
        schema = manifest['body']['params']['schemas'][manifest['body']['params']['primary']]
        select = next(p for p in schema if p.get('options_source') == 'catalog')
        select['options_query'] = {'task': 'upscale,denoise'}
        self.assertIsNone(model_route(manifest))

    def test_a_task_whose_contract_does_not_take_the_port_stays_a_hole(self):
        # `text-to-image` : `generate(params, …)` — no `work_file` in its signature.
        manifest = _reader_manifest()
        schema = manifest['body']['params']['schemas'][manifest['body']['params']['primary']]
        next(p for p in schema if p.get('options_source') == 'catalog')['options_query'] = {
            'task': 'text-to-image'}
        self.assertIsNone(model_route(manifest))

    def test_without_a_text_result_declared_there_is_no_body(self):
        manifest = _reader_manifest()
        manifest['body'].get('inspector', {}).get('detail_spec', {}).pop('result_text', None)
        manifest['body']['processing'].pop('backend_result', None)
        self.assertIsNone(model_route(manifest))


class TheComposedBodyRunsTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('gen_model_route', password='x')
        _seed_ocr_models()
        source, reason = render_tasks(_reader_manifest())
        self.assertIsNone(reason)
        self.source = source
        self.module = _load_generated(source)

    def _item(self, backend):
        from wama.reader.models import ReadingItem
        return ReadingItem.objects.create(user=self.user, backend=backend, mode='printed',
                                          language='fr', input_file='reader/x/input/scan.png')

    def test_the_lifecycle_task_is_composed_not_a_hole(self):
        # The PROCESS body only: the file also carries the holes of the functions other
        # declarations name by string (each process `eta`, 2026-10-19) — glue, not this body.
        from wama.common.tests.tests_codegen_lot import _function_source
        body = _function_source(self.source, '_process_read_document_task')
        self.assertIn('backend_instance_for_key', body)
        self.assertNotIn('NotImplementedError', body)

    def test_the_chosen_key_runs_through_the_door_with_the_card_settings(self):
        engine = _FakeOCR()
        item = self._item('ollama:glm-ocr:latest')
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        return_value=engine) as door, \
                mock.patch('wama.common.utils.preview_utils.publish_partial_text') as partial:
            ctx = _Ctx()
            result = self.module._process_read_document_task(item, ctx)
        self.assertEqual(['ollama:glm-ocr:latest'], ctx.ensured, 'the route is asked before the door')
        self.assertEqual('ollama:glm-ocr:latest', door.call_args.args[0])
        self.assertEqual(self.user, door.call_args.kwargs['user'])
        self.assertTrue(engine.seen['work_file'].endswith('scan.png'))
        self.assertEqual(('printed', 'fr'), (engine.seen['mode'], engine.seen['language']))
        self.assertEqual({'fields': {'result_text': 'extracted text'},
                          'models': ['ollama:glm-ocr:latest']}, result)
        partial.assert_called_once_with('reader', item.pk, 'partial')

    def test_auto_draws_in_the_declared_domain(self):
        engine = _FakeOCR()
        seen = {}

        def fake(requested, **kw):
            seen.update(requested=requested, app_id=kw.get('app_id'), spec=kw.get('spec'),
                        field=kw.get('field'), ctx=kw.get('ctx'))
            return 'reader:doctr'
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        return_value=engine) as door, \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice', fake), \
                mock.patch('wama.common.utils.preview_utils.publish_partial_text'):
            ctx = _Ctx()
            result = self.module._process_read_document_task(self._item('auto'), ctx)
        # The domain of the select the body uses, not the app's first select (`catalog_domain`) ;
        # and that select NAMED, with the launch context (2026-12-07) : its declared refinements and
        # the family detected at launch reach the draw — `spec=` alone set them aside.
        self.assertEqual({'requested': 'auto', 'app_id': 'reader', 'spec': {'task': 'ocr'},
                          'field': 'backend', 'ctx': ctx}, seen)
        self.assertEqual('reader:doctr', door.call_args.args[0])
        self.assertEqual(['reader:doctr'], result['models'])

    def test_a_catalogue_that_answers_nothing_stops_with_the_reason(self):
        with mock.patch('wama.common.utils.auto_model.resolve_model_choice', return_value=None):
            with self.assertRaisesRegex(RuntimeError, 'ocr'):
                self.module._process_read_document_task(self._item('auto'), _Ctx())

    def test_a_drawn_model_that_fails_leaves_the_place_to_the_next_a_chosen_one_never(self):
        class _Broken(_FakeOCR):
            def run(self, work_file, mode='auto', language='', progress_callback=None, on_partial=None):
                raise RuntimeError('broken page')
        engines = {'reader:doctr': _Broken(), 'ollama:glm-ocr:latest': _FakeOCR()}

        def fake(requested, exclude=(), **kw):
            return next((k for k in engines if k not in exclude), None)
        with mock.patch('wama.common.backends.manager.backend_instance_for_key',
                        side_effect=lambda key, **kw: engines[key]), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice', fake), \
                mock.patch('wama.common.utils.preview_utils.publish_partial_text'):
            result = self.module._process_read_document_task(self._item('auto'), _Ctx())
            self.assertEqual(['ollama:glm-ocr:latest'], result['models'])
            with self.assertRaisesRegex(RuntimeError, 'broken page'):
                self.module._process_read_document_task(self._item('reader:doctr'), _Ctx())


class _Made:
    """An engine of a created-file contract : it says what it received."""

    def __init__(self, employed=None):
        self.employed = employed

    def make(self, output_path, name='', age=None, seed=None, resolution=None, work_image=None):
        self.seen = {k: v for k, v in locals().items() if k not in ('self', 'output_path') and v is not None}
        return {'path': output_path, **({'employed': self.employed} if self.employed else {})}


class TheBodyThatCreatesAFileRunsTest(TestCase):
    """The same flavour for an app whose settings suffice (`created_file_lines`), its input OPTIONAL and its
    select over SEVERAL tasks (2026-12-28) : read on every draft of that shape, no app named, then RUN with
    fake engines — one model reads the settings, the other the photo."""

    BY_SETTINGS, BY_FILE = 'zz:settings', 'zz:photo'

    def setUp(self):
        import copy
        import json
        from pathlib import Path

        from django.conf import settings

        from wama.model_manager.models import AIModel
        self.drafts = []
        for path in sorted((Path(settings.BASE_DIR) / 'manifests' / 'app_drafts').glob('*.json')):
            manifest = json.loads(path.read_text(encoding='utf-8'))
            route = model_route(manifest) if manifest.get('manifest_kind') == 'app' else None
            if route and route.get('files') and len(route['tasks']) > 1:
                self.drafts.append((path.stem, copy.deepcopy(manifest), route))
        self.assertTrue(self.drafts, 'a draft with an optional input over several tasks is read')
        _name, _manifest, route = self.drafts[0]
        self.port = next(iter(route['files']))
        for key, task, inputs, params in ((self.BY_SETTINGS, route['tasks'][0], [], ['seed', 'age']),
                                          (self.BY_FILE, route['tasks'][1], [self.port], ['resolution'])):
            AIModel.objects.create(model_key=key, name=key, model_type='vision', source='zz', vram_gb=0.0,
                                   is_available=True, is_downloaded=True, is_proposed=False,
                                   capabilities={'task': task, 'inputs_required': inputs, 'params': params})

    def _run(self, choice, photo=None, drawn=None, engine=None):
        import sys
        name, manifest, route = self.drafts[0]
        source, reason = render_tasks(manifest)
        self.assertIsNotNone(source, reason)
        package = types.ModuleType('generated_probe')
        params = types.ModuleType('generated_probe.params')
        setattr(params, route['schema'], manifest['body']['params']['schemas'][route['schema']])
        holder = types.ModuleType('generated_probe.models')
        setattr(holder, manifest['body']['processing']['item_model'], object)
        module = types.ModuleType('generated_probe.tasks')
        module.__package__ = 'generated_probe'
        given = {route['param']: choice, 'name': '', 'age': 40, 'resolution': 128, 'seed': 7}
        item = types.SimpleNamespace(user=None, **given)
        engine = engine or _Made()
        self.draw = {}

        def draw(requested, **kw):
            self.draw = kw
            return drawn or requested
        ctx = _Ctx()
        ctx.app_id = name
        ctx.output_place = lambda ext, source_name='', **kw: (f'out/{source_name}', f'/tmp/{source_name}')
        with mock.patch.dict(sys.modules, {'generated_probe': package, 'generated_probe.params': params,
                                           'generated_probe.models': holder}), \
                mock.patch('celery.shared_task', lambda *a, **k: (lambda f: f)), \
                mock.patch('wama.common.utils.batch_views.own_name', return_value=''), \
                mock.patch('wama.common.utils.port_fields.port_files',
                           side_effect=lambda _i, _p: [types.SimpleNamespace(path=photo)] if photo else []), \
                mock.patch('wama.common.backends.manager.backend_instance_for_key',
                           return_value=engine) as self.door, \
                mock.patch('wama.common.backends.manager._work_method', return_value='make'), \
                mock.patch('wama.common.utils.generated_media.mark_as_synthetic') as self.mark, \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice', draw):
            exec(compile(source, '<generated tasks.py>', 'exec'), module.__dict__)
            process = next(v for k, v in module.__dict__.items() if k.startswith('_process_'))
            self.ctx = ctx
            return process(item, ctx), engine

    def test_each_model_receives_what_it_reads_under_its_own_task(self):
        tasks = self.drafts[0][2]['tasks']
        made, engine = self._run(self.BY_SETTINGS)
        self.assertEqual(({'name': '', 'age': 40, 'seed': 7}, tasks[0]),
                         (engine.seen, self.door.call_args.kwargs['task']))
        self.assertNotIn('resolution', made['employed'], 'a setting this model does not read is not said played')
        made, engine = self._run(self.BY_FILE, photo='/x/chaise.png')
        self.assertEqual((128, '/x/chaise.png', tasks[1]),
                         (engine.seen['resolution'], engine.seen[self.port], self.door.call_args.kwargs['task']))
        self.assertNotIn('age', engine.seen)
        self.assertEqual('out/chaise.glb', made['output_ref'], 'without a typed name, the one of the photo')

    def test_auto_draws_by_what_the_element_gives(self):
        for photo, given in ((None, []), ('/x/chaise.png', [self.port])):
            self._run('auto', photo=photo, drawn=self.BY_FILE if photo else self.BY_SETTINGS)
            self.assertEqual((given, given), (self.draw['available_inputs'], self.draw['consumes']))

    def test_a_named_model_that_cannot_play_the_element_is_refused_before_any_work(self):
        for key, photo, said in ((self.BY_SETTINGS, '/x/chaise.png', 'ne lit pas'),
                                 (self.BY_FILE, None, "n'est pas donnée")):
            engine = _Made()
            with self.assertRaisesRegex(ValueError, said):
                self._run(key, photo=photo, engine=engine)
            self.assertFalse(hasattr(engine, 'seen'))
            self.assertEqual([], self.ctx.ensured, 'nothing is installed for a refusal')

    def test_what_the_engine_really_played_wins_over_what_was_asked(self):
        made, _engine = self._run(self.BY_FILE, photo='/x/a.png', engine=_Made({'resolution': 96}))
        self.assertEqual(96, made['employed']['resolution'])
        self.assertEqual(96, self.mark.call_args.kwargs['settings']['resolution'])

    def test_a_file_no_contract_reads_or_two_formats_leave_a_hole(self):
        import copy
        manifest = copy.deepcopy(self.drafts[0][1])
        manifest['body']['ports']['inputs'][0]['id'] = 'work_audio'
        self.assertIsNone(model_route(manifest))
        with mock.patch('wama.common.backends.image_to_3d_base.ImageTo3DBackend.OUTPUT_FORMAT', 'obj'):
            self.assertIsNone(model_route(self.drafts[0][1]))


class TheNatureFlavourIsUntouchedTest(TestCase):
    """Counter-check: an app that routes by NATURE (`ROUTES`) keeps its B1 body."""

    def test_the_converter_body_still_routes_by_nature(self):
        from wama.common.manifests.ingest import extract
        from wama.common.tests.tests_codegen_lot import _as_single_process
        # Since 2026-10-13 the converter carries a pipeline, whose glues are not composed: the B1
        # body is held on its former single-process form, as `tests_codegen_lot` does.
        with _as_single_process('converter'):
            source, _ = render_tasks(extract('app', 'converter'))
        self.assertIn('route_for_nature', source)
        self.assertNotIn('backend_instance_for_key', source)
