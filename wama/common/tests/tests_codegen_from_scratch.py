"""Creating an app FROM SCRATCH out of a hand-written manifest — the route « app de zéro »
(`WAMA_APP_GENERATION_ROUTE.md §10.5`, priority set by Fabien on 2026-09-30; test case: the
Writer, `manifests/app_drafts/writer.json`).

The generators were written against EXISTING apps (a twin copies its source, then swaps files
for generated ones). Creating from scratch has no source to lean on: whatever the manifest
declares must be projected, or the app is born broken.
"""
import ast
import copy
import json
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase

DRAFT = Path(settings.BASE_DIR) / 'manifests' / 'app_drafts' / 'writer.json'


def _class_fields(src: str, class_name: str) -> set:
    """Names assigned in the body of `class_name` in rendered source — the evaluated shape,
    not a substring (repository idiom, cf. `tests_process_states`)."""
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {t.id for stmt in node.body if isinstance(stmt, ast.Assign)
                    for t in stmt.targets if isinstance(t, ast.Name)}
    return set()


class ApplyingAGlueTest(SimpleTestCase):
    """`app_sandbox glue` — the « validate → apply » gesture the route lacked for an app's glue
    (it existed for models and backends). Held here: a hole is replaced, a written glue is never
    overwritten, and a result that does not compile is refused."""

    SOURCE = ('def _process_x(item, ctx):\n'
              '    """TROU DE GLU [manifest-gen app:demo] — process x."""\n'
              "    raise NotImplementedError('x')\n\n\n"
              'def other():\n    return 1\n')

    def test_the_hole_is_replaced_and_the_rest_kept(self):
        from wama.common.management.commands.app_sandbox import replace_glue_hole
        out = replace_glue_hole(self.SOURCE, '_process_x',
                                "def _process_x(item, ctx):\n    return {'fields': {}}\n")
        self.assertNotIn('TROU DE GLU', out)
        self.assertIn("return {'fields': {}}", out)
        self.assertIn('def other():', out)

    def test_a_written_glue_is_never_overwritten(self):
        from wama.common.management.commands.app_sandbox import replace_glue_hole
        written = replace_glue_hole(self.SOURCE, '_process_x', 'def _process_x(item, ctx):\n    return {}\n')
        with self.assertRaises(ValueError):
            replace_glue_hole(written, '_process_x', 'def _process_x(item, ctx):\n    return None\n')

    def test_a_glue_that_does_not_compile_is_refused(self):
        from wama.common.management.commands.app_sandbox import replace_glue_hole
        with self.assertRaises(ValueError):
            replace_glue_hole(self.SOURCE, '_process_x', 'def _process_x(item, ctx:\n    pass\n')


class ManifestBornAppJoinsTheCatalogTest(SimpleTestCase):
    """An app created from scratch has no source to clone: its catalog entry is computed at
    creation (Django loaded) and stored in the registry; the boot-time injection only reads it —
    `sandbox.py` stays pure."""

    def test_a_born_app_is_read_afresh_once_this_process_rewrote_its_models(self):
        """2026-12-01 : `substitute translator_01 'models+…,views+templates'` rendered the views from
        the models the PROCESS had loaded — a removed column (`work_file`) was still listed for ⧉
        to clear. After a `models` substitution of a born app, the next ones introspect it in a
        subprocess, like its creation."""
        from unittest import mock
        from django.core.management.base import CommandError
        from wama.common.management.commands import app_sandbox as S
        entry = {'label': 'demo_01', 'generated_from': '',
                 'from_manifest': 'manifests/app_drafts/writer.json'}
        fresh, stale = {'models': [{'name': 'Fresh'}]}, {'models': [{'name': 'Stale'}]}
        with mock.patch.object(S, '_introspected_data', return_value=(fresh, '')), \
                mock.patch('wama.common.manifests.builtin.app._data', return_value=stale):
            self.assertEqual(stale, S._born_manifest('demo_01', entry)[0]['body']['data'])
            self.assertEqual(fresh, S._born_manifest('demo_01', entry, fresh=True)[0]['body']['data'])
        # The substitution asks for the fresh reading once its models were rewritten here.
        asked = []

        def _record(label, entry, fresh=False):
            asked.append(fresh)
            raise CommandError('stop')
        command = S.Command()
        with mock.patch.object(S, 'load_registry', return_value=[entry]), \
                mock.patch.object(S, '_born_manifest', _record):
            for rewritten in (set(), {'demo_01'}):
                command._rewritten_models = rewritten
                with self.assertRaises(CommandError):
                    command._substitute('demo_01', 'views')
        self.assertEqual([False, True], asked)

    def test_the_stored_entry_is_injected_marked_as_sandbox(self):
        from unittest import mock

        from wama.common import sandbox
        entry = {'label': 'writer_01', 'generated_from': '',
                 'from_manifest': 'manifests/app_drafts/writer.json',
                 'catalog': {'label': 'Writer', 'url_name': 'writer_01:index',
                             'input_types': ['prompt'], 'has_batch': True},
                 'created': '2026-09-30T20:00:00+00:00'}
        catalog = {'converter': {'label': 'Converter'}}
        with mock.patch.object(sandbox, 'load_registry', return_value=[entry]), \
                mock.patch.object(sandbox, 'sandbox_labels', return_value=['writer_01']):
            sandbox.inject_sandbox_catalog(catalog)
        born = catalog.get('writer_01')
        self.assertIsNotNone(born, 'the manifest-born app is missing from the catalog')
        self.assertTrue(born['sandbox'])
        self.assertIn('BAC À SABLE', born['label'])
        self.assertEqual('writer_01:index', born['url_name'])
        self.assertEqual('manifests/app_drafts/writer.json', born['from_manifest'])
        self.assertEqual(['converter', 'writer_01'], sorted(catalog))
        self.assertEqual(['converter'], sandbox.non_sandbox_apps(catalog),
                         'a sandbox app must stay out of the conformity grid')


class DeclaredResultFieldsAreGeneratedTest(SimpleTestCase):
    """A result field DECLARED by the manifest (`backend_result`, `detail_spec`, `preview`) is
    projected by the from-scratch skeleton — it is not a glue hole. Measured on 2026-09-30: the
    skeleton left them all to « TROU DE GLU » while `apps_gen` registered the preview on
    `output_file`, a field the generated model did not have."""

    def test_the_writer_draft_gets_its_declared_result_fields(self):
        from wama.common.manifests.codegen.models_gen import render_models
        manifest = json.loads(DRAFT.read_text(encoding='utf-8'))
        src, reason = render_models(manifest)
        self.assertIsNotNone(src, reason)
        fields = _class_fields(src, 'WriterDocument')
        self.assertIn('output_file', fields, 'the previewed output file is missing')
        # The « fond » is no longer a text column: since 2026-10-05 it is the FILE written by the
        # `write` process (`draft_file`, AnAppWithSeveralProcessesIsGeneratedTest).
        self.assertIn('draft_file', fields, 'the « fond » written by `write` is missing')
        self.assertEqual(1, src.count('reference_document = '),
                         'the input field must not come back as a result field')
        compile(src, 'models.py', 'exec')

    def test_the_skeleton_gives_the_card_gear_its_settings_like_the_introspected_path(self):
        """The ⚙ of the card reads `gear_data` (brick `card_gear`) — emitted by the introspected
        path since 2026-10-31, NOT by this skeleton until 2026-11-06 : the cards of writer_01 and
        translator_01, born from a manifest, carried no setting (`card_gear` red). Counter-check :
        a draft without a settings schema gets no such property (it would import nothing)."""
        import copy
        from wama.common.manifests.codegen.models_gen import render_models
        manifest = json.loads(DRAFT.read_text(encoding='utf-8'))
        src, reason = render_models(manifest)
        self.assertIsNotNone(src, reason)
        item = src[src.index('class WriterDocument('):src.index('class WriterBatch(')]
        self.assertIn('def gear_data(self):', item, 'the item has no ⚙ settings')
        # The schema of the element's DOMAIN (`element_schema`, the main one without a domain —
        # 2026-11-18 : a second-domain card of anonymizer_01 carried the main schema's settings).
        self.assertIn('return gear_data(self, element_schema(self)', item)
        compile(src, 'models.py', 'exec')
        bare = copy.deepcopy(manifest)
        bare['body']['params'] = {}
        bare['body']['processing']['model_spec']['item']['params_fields'] = []
        src, reason = render_models(bare)
        self.assertIsNotNone(src, reason)
        self.assertNotIn('def gear_data(self):', src)

    def test_the_skeleton_batch_keeps_the_manual_queue_order_like_the_sources(self):
        """The manual order of the queue lives on the BATCH (`QueueOrderMixin.queue_index`, written
        by `queue_manipulation`) — the ten sources carry it, the skeleton did not until 2026-11-06 :
        a drag and drop on an app born from a manifest wrote a missing column."""
        from wama.common.manifests.codegen.models_gen import render_models
        src, reason = render_models(json.loads(DRAFT.read_text(encoding='utf-8')))
        self.assertIsNotNone(src, reason)
        self.assertIn('class WriterBatch(BatchMixin, QueueOrderMixin, ScopedVisibility):', src)
        imported = {a.name for n in ast.walk(ast.parse(src)) if isinstance(n, ast.ImportFrom)
                    and n.module == 'wama.common.models' for a in n.names}
        self.assertIn('QueueOrderMixin', imported, 'the mixin is used but not imported')

    def test_the_status_column_fits_every_state_it_lists(self):
        """Measured on the first real creation from scratch (the Editor, now the Writer, 2026-09-30): the skeleton
        froze `max_length=16` while the common vocabulary has `AWAITING_RESOURCES` (18) —
        `makemigrations` refused the app (fields.E009). Reading the choices never showed it."""
        from wama.common.manifests.codegen.models_gen import render_models
        src, reason = render_models(json.loads(DRAFT.read_text(encoding='utf-8')))
        self.assertIsNotNone(src, reason)
        tree = ast.parse(src)
        states = next(ast.literal_eval(n.value) for n in ast.walk(tree)
                      if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'STATUS_CHOICES')
        call = next(n.value for n in ast.walk(tree)
                    if isinstance(n, ast.Assign) and getattr(n.targets[0], 'id', '') == 'status'
                    and isinstance(n.value, ast.Call))
        max_length = next(ast.literal_eval(k.value) for k in call.keywords if k.arg == 'max_length')
        self.assertGreaterEqual(max_length, max(len(v) for v, _ in states))

    def test_every_draft_keeps_each_port_in_one_column_and_its_declared_text_cache(self):
        """On every app draft (`manifests/app_drafts/`) : the skeleton gives a port the column its
        app DECLARES (`inspector.port_fields`), never a second one named after the port, none for a
        port of the common table ; and the text cache the panel declares (`detail_spec.source_text`
        that names no port) is a column. Measured 2026-12-01 on the Translator : its text to
        translate (`work_text`) lives in `source_document`, yet a homonym column `work_file` was
        generated beside it ; its typed text, no longer a setting, had lost its cache column."""
        from wama.common.manifests.codegen.models_gen import render_models
        judged = 0
        for path in sorted((Path(settings.BASE_DIR) / 'manifests' / 'app_drafts').glob('*.json')):
            manifest = json.loads(path.read_text(encoding='utf-8'))
            body = manifest.get('body') or {}
            item = ((body.get('processing') or {}).get('model_spec') or {}).get('item') or {}
            if manifest.get('manifest_kind') != 'app' or not item.get('name'):
                continue
            src, reason = render_models(manifest)
            self.assertIsNotNone(src, f'{path.name}: {reason}')
            fields = _class_fields(src, item['name'])
            insp = body.get('inspector') or {}
            listed = (insp.get('port_fields') or {}).get(item['name']) or {}
            tabled = set((insp.get('port_table') or {}).get(item['name']) or [])
            ports = {p.get('id') for p in (body.get('ports') or {}).get('inputs') or []}
            with self.subTest(draft=path.name):
                for port, field in listed.items():
                    self.assertIn(field, fields, f'the declared column of {port}')
                    self.assertNotIn(port, fields, f'a second column named after {port}')
                self.assertFalse(tabled & fields, 'a port of the common table got a column')
                cache = (insp.get('detail_spec') or {}).get('source_text')
                if isinstance(cache, str) and cache not in ports:
                    self.assertIn(cache, fields, 'the declared text cache of the entry')
            judged += 1
        self.assertGreaterEqual(judged, 2, 'the drafts are read (Writer, Translator)')

    def test_both_generation_paths_give_a_real_app_its_declared_result_fields(self):
        """Regenerating an app and creating it from scratch must give the SAME app: for every
        real app, the skeleton (data removed) emits each declared result field that the real
        item model actually has."""
        from django.apps import apps as django_apps

        from wama.common.app_registry import APP_CATALOG
        from wama.common.manifests.codegen.models_gen import (declared_preview_field,
                                                               declared_result_fields,
                                                               render_models)
        from wama.common.manifests.ingest import extract
        from wama.common.sandbox import non_sandbox_apps
        measured = 0
        for app in non_sandbox_apps(APP_CATALOG):
            manifest = extract('app', app)
            body = (manifest or {}).get('body') or {}
            spec = ((body.get('processing') or {}).get('model_spec') or {}).get('item') or {}
            if not spec.get('name'):
                continue
            try:
                model = django_apps.get_model(app, spec['name'])
            except LookupError:
                continue
            real = {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}
            expected = {n for n, _k in declared_result_fields(
                body, spec.get('input_field') or '') if n in real}
            # The preview file is registered as is by `apps_gen`: it must exist too — whether it
            # is a result or an INPUT (the avatarizer's avatar, the imager's reference image).
            if declared_preview_field(body) in real:
                expected.add(declared_preview_field(body))
            if not expected:
                continue
            scratch = copy.deepcopy(manifest)
            scratch['body'].pop('data', None)
            src, reason = render_models(scratch)
            if src is None:          # a skeleton refusal is another test's business
                continue
            with self.subTest(app=app):
                measured += 1
                missing = expected - _class_fields(src, spec['name'])
                self.assertFalse(missing, f'{app}: declared result fields not generated {missing}')
        self.assertGreaterEqual(measured, 3, 'too few apps measured to say anything')


def _calls(src: str, name: str) -> list:
    """Calls to `name` in rendered source, as AST nodes (the evaluated shape, not a substring)."""
    return [n for n in ast.walk(ast.parse(src))
            if isinstance(n, ast.Call) and getattr(n.func, 'id', None) == name]


class AnAppWithSeveralProcessesIsGeneratedTest(SimpleTestCase):
    """An app with several processes is generated on the composer pattern (decision n°11, ROUTE
    §10.6, common position of 2026-10-05): each process a `FunctionSpec binding: app`, the
    registry declared by `register_app_pipeline`, one glue hole per process. The pipeline is found
    by the app KEY (`pipeline_decl`), never by a facet of the `app` manifest. Test case: the
    Writer — writing the content, then laying it out."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.manifest = json.loads(DRAFT.read_text(encoding='utf-8'))

    def test_the_declared_pipeline_is_read_by_the_app_key(self):
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
        pipeline, functions = declared_pipeline('writer')
        specs = process_specs(pipeline)
        self.assertEqual(['write', 'layout'], [s['key'] for s in specs])
        self.assertEqual(['write'], specs[1]['depends_on'], 'the dependency comes from the link')
        self.assertEqual(['draft_file'], specs[0]['outputs'])
        self.assertEqual({'writer.write', 'writer.layout'}, set(functions))

    def test_function_specs_states_one_function_and_one_process_per_node(self):
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        src, reason = render_function_specs(self.manifest)
        self.assertIsNotNone(src, reason)
        self.assertEqual(['write', 'layout'],
                         [c.args[0].value for c in _calls(src, 'ProcessSpec')])
        self.assertEqual(2, len(_calls(src, 'FunctionSpec')))
        self.assertEqual(1, len(_calls(src, 'register_app_pipeline')))

    def test_every_setting_says_what_it_makes_stale_and_is_never_copied_into_watched(self):
        """The rule `tests_process_watched` holds for real apps (`Param.stales`, 2026-10-05),
        applied to an app BORN from a manifest — that guard skips sandbox twins, so the draft is
        held here: each element setting names the processes it makes stale (or `[]`), a stale
        names a declared process, and the generated `ProcessSpec.watched` keeps only the fields
        OFF the schema."""
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.pipeline_decl import (declared_pipeline,
                                                                 process_specs, schema_stales)
        from wama.common.utils.output_formats import OUTPUT_PARAM_NAMES
        keys = {s['key'] for s in process_specs(declared_pipeline('writer')[0])}
        settings_ = {p['name']: p for schema in self.manifest['body']['params']['schemas'].values()
                     for p in schema if 'item' in (p.get('contexts') or ())}
        for name, p in settings_.items():
            with self.subTest(setting=name):
                self.assertTrue(p.get('stales') is not None or name in OUTPUT_PARAM_NAMES,
                                'declare `stales` (or `[]` for a display setting)')
        self.assertLessEqual(set(schema_stales(self.manifest)), keys)
        src, reason = render_function_specs(self.manifest)
        self.assertIsNotNone(src, reason)
        for call in _calls(src, 'ProcessSpec'):
            watched = next((ast.literal_eval(k.value) for k in call.keywords if k.arg == 'watched'), ())
            self.assertEqual([], [w for w in watched if w in settings_], call.args[0].value)

    def test_an_app_without_a_declared_pipeline_gets_no_function_specs(self):
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        src, _reason = render_function_specs({**self.manifest, 'key': 'no_such_app'})
        self.assertIsNone(src)

    def test_the_task_plays_the_pipeline_with_one_hole_per_process(self):
        from wama.common.manifests.codegen.tasks_gen import render_tasks
        src, reason = render_tasks(self.manifest)
        self.assertIsNotNone(src, reason)
        tree = ast.parse(src)
        functions = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
        self.assertIn('process', [a.arg for a in functions['write_document_task'].args.args],
                      'the ▶ of ONE process needs the bounded launch')
        for key in ('write', 'layout'):
            self.assertIn(f'_process_write_document_task_{key}', functions)
        run = _calls(src, 'run_item_task')[0]
        self.assertEqual({'pipeline', 'processes', 'only'} - {k.arg for k in run.keywords}, set())

    def test_the_model_gets_the_step_outputs_and_every_file_port(self):
        from wama.common.manifests.codegen.models_gen import render_models
        src, reason = render_models(self.manifest)
        self.assertIsNotNone(src, reason)
        fields = _class_fields(src, 'WriterDocument')
        self.assertIn('draft_file', fields, 'the output of `write` is a FILE of the card')
        self.assertIn('reference_layout', fields, 'the second reference port must be stored')

    def test_the_secondary_port_is_received_under_its_name(self):
        from wama.common.manifests.codegen.views_gen import _donnees
        manifest = copy.deepcopy(self.manifest)
        manifest['body']['data'] = {'models': [{'name': 'WriterDocument', 'fields': [
            {'name': n, 'class': 'django.db.models.FileField'}
            for n in ('reference_document', 'reference_layout', 'draft_file', 'output_file')]}]}
        self.assertEqual(['reference_layout', 'context_document'], _donnees(manifest)['secondary_ports'])

    def test_the_common_output_process_is_declared_by_its_brick(self):
        """The « Sortie » process of a real app (the composer) is the common one: declared by
        `output_spec`, never copied field by field into a `ProcessSpec`."""
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.services.output_process import OUTPUT_KEY
        composer = json.loads((Path(settings.BASE_DIR) / 'manifests' / 'apps' / 'composer.json')
                              .read_text(encoding='utf-8'))
        src, reason = render_function_specs(composer)
        self.assertIsNotNone(src, reason)
        self.assertEqual(1, len(_calls(src, 'output_spec')))
        self.assertNotIn(OUTPUT_KEY, [c.args[0].value for c in _calls(src, 'ProcessSpec')])


class DeclaredRevisionKeepingIsGeneratedTest(SimpleTestCase):
    """`processing.revisions` (2026-10-13, `WAMA_COLLABORATION §7.2`) : the app KEEPS the files of
    its last revisions. The model gets the common list from its mixin — never a column written by
    the generator — and `ready()` declares the count and the list to retention, which is how the
    removal of a card, the purge and the reference index see the kept files. Nothing of the kind
    for an app that does not declare it."""

    @staticmethod
    def _bases(src, class_name):
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.ClassDef) and node.name == class_name:
                return [getattr(b, 'id', '') for b in node.bases]
        return []

    def _render(self, keeps, fields=None):
        from wama.common.manifests.codegen.apps_gen import render_apps
        from wama.common.manifests.codegen.models_gen import render_models
        manifest = json.loads(DRAFT.read_text(encoding='utf-8'))
        proc = manifest['body']['processing']
        if keeps:
            proc['revisions'] = {'fields': fields} if fields else {}
        else:
            proc.pop('revisions', None)
        models_src, reason = render_models(manifest)
        self.assertIsNotNone(models_src, reason)
        apps_src, reason = render_apps(manifest)
        self.assertIsNotNone(apps_src, reason)
        return models_src, apps_src

    def test_a_keeping_app_gets_the_mixin_and_the_declarations(self):
        """How many versions are kept is a limit of the ACCOUNT (2026-12-02): the app only says that
        it keeps them — an empty `processing.revisions` is enough, and no number is generated."""
        models_src, apps_src = self._render(True)
        self.assertIn('KeptOutputsMixin', self._bases(models_src, 'WriterDocument'))
        self.assertNotIn('kept_outputs', _class_fields(models_src, 'WriterDocument'),
                         'the list comes from the mixin, not from a generated column')
        calls = {(c.func.id if isinstance(c.func, ast.Name) else '') for c in ast.walk(ast.parse(apps_src))
                 if isinstance(c, ast.Call)}
        self.assertTrue({'keep_outputs', 'register_retention_model'} <= calls, calls)
        self.assertNotIn('keep=', apps_src)
        compile(models_src, 'models.py', 'exec')
        compile(apps_src, 'apps.py', 'exec')

    def test_an_app_that_does_not_declare_it_gets_nothing(self):
        models_src, apps_src = self._render(False)
        # The list of kept versions is every card's (2026-12-03) ; only the automatic copy is declared.
        self.assertIn('KeptOutputsMixin', models_src)
        self.assertNotIn('keep_outputs', apps_src)
        self.assertNotIn('register_retention_model', apps_src)

    def test_the_kept_fields_are_replayed(self):
        """The composer keeps its scores, not its render (`keep_outputs(fields=…)`) : a twin that
        kept everything would copy ~100 MB of audio per revision (2026-11-01)."""
        _models_src, apps_src = self._render(True, ['score_a', 'score_b'])
        call = next(c for c in ast.walk(ast.parse(apps_src))
                    if isinstance(c, ast.Call) and getattr(c.func, 'id', '') == 'keep_outputs')
        fields = next(k.value for k in call.keywords if k.arg == 'fields')
        self.assertEqual(('score_a', 'score_b'), ast.literal_eval(fields))

    def test_the_files_a_version_points_at_are_replayed(self):
        """`processing.linked_files` (2026-12-04): what `link_files` says goes to the manifest and comes back
        the same, for an app that keeps its versions or not."""
        from wama.common.manifests.codegen.apps_gen import render_apps
        from wama.common.services.revisions import _LINKED, linked_declaration
        manifest = json.loads(DRAFT.read_text(encoding='utf-8'))
        linked = {'index_file': {'files': 'wama.x.tasks.paths', 'restored': 'wama.x.tasks.back'},
                  'other_file': {'files': 'wama.x.tasks.others'}}
        manifest['body']['processing']['linked_files'] = linked
        apps_src, reason = render_apps(manifest)
        self.assertIsNotNone(apps_src, reason)
        calls = [c for c in ast.walk(ast.parse(apps_src))
                 if isinstance(c, ast.Call) and getattr(c.func, 'id', '') == 'link_files']
        replayed = {ast.literal_eval(c.args[1]): {k.arg: ast.literal_eval(k.value) for k in c.keywords}
                    for c in calls}
        self.assertEqual(linked, replayed)
        self.assertTrue(_LINKED, 'no app declares any: nothing is measured')
        from wama.common.app_registry import APP_CATALOG
        from wama.common.manifests.builtin.app import _processing
        for app in [a for a in _LINKED if a in APP_CATALOG]:
            with self.subTest(app=app):
                self.assertEqual(linked_declaration(app), _processing(APP_CATALOG[app], app).get('linked_files'))


class KeptRevisionsAreExtractedTest(SimpleTestCase):
    """An app that keeps its versions declares it in its `ready()` (`revisions.keep_outputs`) ; the
    extraction carries that declaration to `processing.revisions`, which `models_gen` and
    `apps_gen` replay. Measured on 2026-11-01 : the composer's manifest did not carry it, so
    `composer_01` had the list (copied model) without its declaration to retention."""

    def test_every_keeping_app_carries_its_declaration_to_its_manifest(self):
        from wama.common.app_registry import APP_CATALOG
        from wama.common.manifests.builtin.app import _processing
        from wama.common.services.revisions import _KEEPING, kept_declaration
        keeping = [app for app in _KEEPING if not (APP_CATALOG.get(app) or {}).get('generated_from')
                   and not (APP_CATALOG.get(app) or {}).get('sandbox') and app in APP_CATALOG]
        self.assertIn('composer', keeping, 'the composer keeps its scores (composer/apps.py)')
        for app in keeping:
            with self.subTest(app=app):
                extracted = _processing(APP_CATALOG[app], app).get('revisions')
                self.assertIsNotNone(extracted, 'the manifest does not carry the kept versions')
                self.assertEqual(kept_declaration(app), extracted)
                self.assertTrue(extracted.get('fields') or app != 'composer',
                                'the composer keeps only some of its outputs')


class ABornAppRegeneratesItsModelLikeAtItsCreationTest(SimpleTestCase):
    """`app_sandbox substitute <born> models` rendered the model from the INTROSPECTED `data`
    facet (2026-10-13) : nothing the manifest gained could reach the model, the model's glue was
    lost and the related names were suffixed twice. A born app's model renders like at its
    creation — the skeleton, from the manifest ; a twin of an existing app keeps its `data`."""

    def test_the_introspected_data_is_left_out_of_a_born_model_only(self):
        from wama.common.management.commands.app_sandbox import render_payload
        manifest = {'key': 'writer', 'body': {'data': {'models': [{'name': 'X'}]}, 'processing': {}}}
        self.assertNotIn('data', render_payload(manifest, 'models', born=True)['body'])
        self.assertIn('data', manifest['body'], 'the manifest given is never mutated')
        self.assertIn('data', render_payload(manifest, 'views', born=True)['body'])
        self.assertIn('data', render_payload(manifest, 'models', born=False)['body'])


def _without_input(manifest):
    """The same draft, declaring no input port at all."""
    bare = copy.deepcopy(manifest)
    body = bare['body']
    body['ports']['inputs'] = []
    for domain in body['modes']['domains']:
        domain.update(accepts=[], inputs=[])
    body['identity']['input_extensions'] = []
    body['inspector'].pop('port_fields', None)
    body['inspector'].get('detail_spec', {}).pop('source_file', None)
    body['processing']['model_spec']['item'].pop('input_field', None)
    return bare


class ACardThatKeepsItsFilesIsGeneratedTest(SimpleTestCase):
    """A domain that KEEPS the files of its work port (`keeps_files`, 2026-12-28 : one take, one file per
    source), read on every such draft, no app named : a single file column would keep the first and lose the
    others in silence."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from wama.common.manifests.codegen.models_gen import kept_work_port
        drafts = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(
            (Path(settings.BASE_DIR) / 'manifests' / 'app_drafts').glob('*.json'))]
        cls.drafts = [(m, kept_work_port(m['body'])) for m in drafts
                      if m.get('manifest_kind') == 'app' and kept_work_port(m['body'])]

    def test_every_file_goes_to_the_common_table_and_none_to_a_column(self):
        from wama.common.manifests.codegen.models_gen import render_models
        from wama.common.manifests.codegen.views_gen import render_views
        self.assertTrue(self.drafts, 'no draft keeps its files : the guard would be empty')
        for manifest, port in self.drafts:
            with self.subTest(app=manifest['key']):
                models, reason = render_models(manifest)
                self.assertIsNone(reason)
                item = next(n for n in ast.parse(models).body if isinstance(n, ast.ClassDef)
                            and n.name == manifest['body']['processing']['model_spec']['item']['name'])
                columns = {n.targets[0].id for n in item.body if isinstance(n, ast.Assign)}
                self.assertFalse(columns & {'input_file', port}, 'a column holds one file')
                self.assertIn('input_file', {n.name for n in item.body if isinstance(n, ast.FunctionDef)},
                              'the common readers still find the first file')
                born = AnAppWhoseSettingsSufficeIsGeneratedTest._born(self, manifest)
                views, reason = render_views(born)
                self.assertIsNone(reason)
                self.assertIn(f"store_port_inputs(item, '{port}', received)", views)
                self.assertIn(f"store_port_inputs(obj, '{port}', [designate(", views, 'a lot line too')
                self.assertNotIn("'input_file': f.value", views)

    def test_its_page_receives_them_under_the_declared_port(self):
        """An app without a model gets a generic `work` port : its files would be kept under a name the
        card's process never reads."""
        from wama.common.app_registry import APP_CATALOG, studio_node_ports
        from wama.common.utils import app_modes
        from wama.common.utils.gathered_files import gathering
        for manifest, port in self.drafts:
            body = manifest['body']
            types = tuple(body['ports']['inputs'][0]['types'])
            with self.subTest(app=manifest['key']), \
                    mock.patch.dict(APP_CATALOG, {'kept_probe': {'input_types': types, 'output_types': types}}), \
                    mock.patch.object(app_modes, 'get_app_modes', return_value=body['modes']):
                ports = [p for p in studio_node_ports('kept_probe')['inputs'] if p['group'] == 'travail']
                self.assertEqual([port], [p['id'] for p in ports])
                self.assertEqual('kept', gathering('kept_probe', ports[0]).get('how'))


class AnAppWhoseSettingsSufficeIsGeneratedTest(SimpleTestCase):
    """An app whose settings are enough to make an element (`entry_form`, `settings_suffice`) is born whole.
    Read on every such draft, no app named, in BOTH shapes : its input OPTIONAL (2026-12-28 — a photo, or
    nothing) and no input at all (`settings_only`, 2026-12-26 — the same draft without its port) : no invented
    input column, a view that never demands a file, a lot of settings, a card that asks for nothing, a task
    without a glue hole."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.drafts = []
        for path in sorted((Path(settings.BASE_DIR) / 'manifests' / 'app_drafts').glob('*.json')):
            manifest = json.loads(path.read_text(encoding='utf-8'))
            if manifest.get('manifest_kind') != 'app' or not cls._entry(manifest)['settings_suffice']:
                continue
            if cls._entry(manifest)['settings_only']:
                cls.drafts.append((path.name, manifest))
            else:
                cls.drafts += [(f'{path.name}, optional input', manifest),
                               (f'{path.name}, no input', _without_input(manifest))]

    @staticmethod
    def _entry(manifest):
        from wama.common.manifests.codegen.views_gen import card_entry
        return card_entry(manifest['body'])

    def setUp(self):
        self.assertEqual({True, False}, {self._entry(m)['settings_only'] for _n, m in self.drafts},
                         'both shapes are read')

    def _item(self, manifest):
        return manifest['body']['processing']['model_spec']['item']['name']

    def _born(self, manifest):
        """The manifest with the models its app has once born (`body.data`, what the views read)."""
        from wama.common.manifests.codegen.models_gen import render_models
        spec = manifest['body']['processing']['model_spec']
        tree = ast.parse(render_models(manifest)[0])
        models = [{'name': node.name, 'fields': [
            {'name': n.targets[0].id, 'class': 'django.db.models.' + n.value.func.attr,
             **({'to': ast.literal_eval(n.value.args[0])} if n.value.func.attr == 'ForeignKey'
                and isinstance(n.value.args[0], ast.Constant) else {})}
            for n in node.body if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
            and getattr(getattr(n.value.func, 'value', None), 'id', '') == 'models']}
            for node in tree.body if isinstance(node, ast.ClassDef)
            and node.name in (spec['item']['name'], spec['batch']['name'], spec['batch']['link_name'])]
        born = copy.deepcopy(manifest)
        born['body']['data'] = {'models': models}
        return born

    def test_the_element_holds_its_settings_and_its_result_never_an_invented_input(self):
        from wama.common.manifests.codegen.models_gen import render_models
        for name, manifest in self.drafts:
            with self.subTest(draft=name):
                src, reason = render_models(manifest)
                self.assertIsNotNone(src, reason)
                compile(src, 'models.py', 'exec')
                fields = _class_fields(src, self._item(manifest))
                declared = {p['name'] for s in manifest['body']['params']['schemas'].values() for p in s}
                self.assertLessEqual(declared, fields)
                item = next(m for m in self._born(manifest)['body']['data']['models']
                            if m['name'] == self._item(manifest))
                files = {f['name'] for f in item['fields'] if f['class'].endswith('.FileField')}
                asked = set() if self._entry(manifest)['settings_only'] else {'input_file'}
                self.assertEqual({manifest['body']['processing']['backend_result']['field']} | asked, files)
                name_body = src.split('def filename')[1].split('@property')[0]
                self.assertIn('verbose_name', name_body, 'an element without a file has a name')
                self.assertEqual(bool(asked), 'self.input_file' in name_body)

    def test_the_views_take_settings_alone_and_a_lot_line_is_a_line_of_settings(self):
        from wama.common.manifests.codegen.views_gen import render_views
        for name, manifest in self.drafts:
            with self.subTest(draft=name):
                src, reason = render_views(self._born(manifest))
                self.assertIsNotNone(src, reason)
                bodies = {n.name: ast.unparse(n) for n in ast.parse(src).body if isinstance(n, ast.FunctionDef)}
                self.assertIn('status=400', bodies['upload'], 'a refused file is answered, never dropped')
                if self._entry(manifest)['settings_only']:
                    self.assertIn('request.FILES', bodies['upload'])
                    self.assertNotIn('received_port', src)
                else:
                    self.assertIn('if f is None and received.refusal:', bodies['upload'],
                                  'nothing given is an element of its settings')
                    self.assertIn('attach_line_inputs(item, *given)', bodies['batch_create'])
                self.assertIn('settings_batch_parser', bodies['batch_create'])
                self.assertIn('batch_settings_preview_response', bodies['batch_preview'])
                self.assertIn('settings_template_response', bodies['batch_template'])

    def test_the_models_of_its_select_open_its_optional_port(self):
        """An app born of a manifest has no model of its own : unless its select says that ITS models open the
        ports (`options_ports`), the card and the Studio node fall back on a port that no longer says
        « optional » — the node then asked for the photo (2026-12-28)."""
        for name, manifest in self.drafts:
            if self._entry(manifest)['settings_only']:
                continue
            selects = [p for s in manifest['body']['params']['schemas'].values() for p in s if p.get('options_query')]
            with self.subTest(draft=name):
                self.assertTrue(selects and all(p.get('options_ports') for p in selects), selects)

    def test_the_page_asks_for_nothing(self):
        from wama.common.manifests.codegen.templates_gen import render_index
        for name, manifest in self.drafts:
            with self.subTest(draft=name):
                rendered, reason = render_index(self._born(manifest))
                self.assertIsNotNone(rendered, reason)
                page = next(v for k, v in rendered.items() if k.endswith('index.html'))
                self.assertNotIn('prompt_input_id', page)
                self.assertNotIn("prompt:", page.split('WamaApp.addToQueue(')[1].split('});')[0])

    def test_its_only_process_is_played_whole_with_nothing_left_to_write(self):
        """The task contract of its model says what the backend takes : nothing to glue by hand."""
        from wama.common.manifests.codegen.tasks_gen import render_tasks
        for name, manifest in self.drafts:
            with self.subTest(draft=name):
                src, reason = render_tasks(manifest)
                self.assertIsNotNone(src, reason)
                self.assertNotIn('TROU DE GLU', src)
                self.assertNotIn('NotImplementedError', src)
                self.assertIn('user_file_name(name)', src, 'a typed name may hold a slash : « AC/DC »')
                self.assertEqual(not self._entry(manifest)['settings_only'], 'entry_refusal(' in src,
                                 'a named model that cannot read what is given is refused before any work')
