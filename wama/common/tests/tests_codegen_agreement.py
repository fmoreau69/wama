"""The GENERATED files of an app agree with each other (2026-10-20, step 3 of the app porting).

The twins regenerated on 2026-10-20 came back to their witness for reasons the generator owned, not
the apps (`PROJECT_STATUS §PALIER 2026-10-20 soir`, gaps ①–④):
  ① the transcriber's tasks reach the common skeleton through a module function — read as « not a
    lifecycle task », nothing was generated and the generated views imported a missing module;
  ② a route alias served by a FACTORY view (`download_all = _pv[…]`) was renamed only when written
    as a `def`: the anonymizer's `download_all_media` route had no view;
  ③ `function_specs` refused an app with two lifecycle tasks (reader, enhancer) instead of reading
    the task its processes DECLARE (`impl`), and did not emit the result readers it declares in its
    own module (describer, reader);
  ④ the views dispatched the FIRST declared task, not the lifecycle one (synthesizer:
    `download_voice_refs_task`, absent from the generated `tasks.py`).
And the three of 2026-11-10 (`reader_01` regenerated, `ROUTE §11 #47`):
  ⑤ the manifest extracted from an existing app had no `surfaces` facet — `surfaces.py` stayed
    COPIED, and the copy imported glue the generated files do not emit;
  ⑥ a hook a declaration NAMES in another generated module (`function_specs`) had no glue hole;
  ⑦ the introspected `models.py` lost the name of the spine (`__str__`, `filename`) the skeleton
    renders, and the literal constants of the source module (`SCORE_TITLE_MAX`).
Each test renders from the LIVE manifest of the real apps, as `app_sandbox substitute` does.
"""
import ast
import re
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

from wama.common.app_registry import APP_CATALOG


def _generated_apps() -> list:
    """The real apps a twin is generated from: a package with views and a task module."""
    base = Path(settings.BASE_DIR) / 'wama'
    return sorted(a for a, spec in APP_CATALOG.items()
                  if not spec.get('sandbox') and (base / a / 'views.py').is_file()
                  and any((base / a / f).is_file() for f in ('tasks.py', 'workers.py')))


def _defined(source: str) -> set:
    """Module-level names a generated file defines (functions, classes, assignments)."""
    names = set()
    for node in ast.parse(source).body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names |= {n.id for t in node.targets for n in ast.walk(t) if isinstance(n, ast.Name)}
    return names


_MANIFESTS = {}


class _Rendered(SimpleTestCase):
    """The live manifests, extracted ONCE for the module (an extraction costs seconds)."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from wama.common.manifests.ingest import extract
        if not _MANIFESTS:
            _MANIFESTS.update({a: extract('app', a) for a in _generated_apps()})
        cls.manifests = _MANIFESTS


class LifecycleThroughAModuleFunctionTest(SimpleTestCase):
    """①: a task that reaches `run_item_task` through a function of its module is a lifecycle task;
    an attribute call of the same name (`backend.transcribe(...)`) is not that function."""

    SOURCE = '''
from wama.common.utils.task_skeleton import run_item_task

def _run(task, pk):
    run_item_task(task, app_id='x', model=None, item_id=pk, glue=None)

@shared_task(bind=True)
def work(self, pk):
    _run(self, pk)

def _span(backend):
    return backend.work()

def _passes(parts):
    return [work(offset) for work, offset in parts]

@shared_task(bind=True)
def listen(self, pk):
    return _span(None) or _passes([])
'''

    def test_the_skeleton_reached_through_a_helper_counts(self):
        from wama.common.manifests.codegen.tasks_gen import _functions_reaching_skeleton
        reaching = _functions_reaching_skeleton(ast.parse(self.SOURCE))
        self.assertIn('work', reaching)
        self.assertNotIn('listen', reaching, 'neither an attribute call nor a local name is the module function')

    def test_the_transcriber_tasks_are_read_as_they_run(self):
        from wama.common.manifests.codegen.tasks_gen import app_tasks
        lifecycle = {t['function']: t['lifecycle'] for t in app_tasks('transcriber')}
        self.assertTrue(lifecycle['transcribe'])
        self.assertTrue(lifecycle['transcribe_without_preprocessing'])
        self.assertFalse(lifecycle['live_write_task'])


class ViewsDispatchAGeneratedTaskTest(_Rendered):
    """①④: the task the generated views import is one the generated `tasks.py` defines."""

    def test_every_app_imports_a_task_its_generated_tasks_define(self):
        from wama.common.manifests.codegen.tasks_gen import render_tasks
        from wama.common.manifests.codegen.views_gen import render_views
        wrong = {}
        for app, manifest in self.manifests.items():
            views, _ = render_views(manifest)
            tasks, _ = render_tasks(manifest)
            if views is None:
                continue
            imported = re.findall(r'^from \.tasks import (\w+)', views, re.M)
            defined = _defined(tasks) if tasks else set()
            missing = [t for t in imported if t not in defined]
            if missing or not tasks:
                wrong[app] = missing or 'no generated tasks.py'
        self.assertEqual({}, wrong)

    def test_the_synthesizer_dispatches_its_synthesis_not_its_download(self):
        from wama.common.manifests.codegen.views_gen import render_views
        views, _ = render_views(self.manifests['synthesizer'])
        self.assertIn('from .tasks import synthesize_voice', views)
        self.assertNotIn('download_voice_refs_task', views)


class RoutesHaveTheirViewsTest(_Rendered):
    """②: every view the generated `urls.py` routes to is defined by the generated views."""

    def test_no_generated_route_lacks_its_view(self):
        from wama.common.manifests.codegen.urls_gen import render_urls
        from wama.common.manifests.codegen.views_gen import render_views
        wrong = {}
        for app, manifest in self.manifests.items():
            urls, _ = render_urls(manifest)
            views, _ = render_views(manifest)
            if urls is None or views is None:
                continue
            missing = sorted(set(re.findall(r'views\.(\w+)', urls)) - _defined(views))
            if missing:
                wrong[app] = missing
        self.assertEqual({}, wrong)

    def test_an_alias_of_a_factory_view_is_its_own_name(self):
        from wama.common.manifests.codegen.views_gen import render_views
        views, _ = render_views(self.manifests['anonymizer'])
        self.assertRegex(views, r"(?m)^download_all_media = _pv\['download_all'\]")


class TheGeneratedUploadReceivesADesignationTest(_Rendered):
    """A DESIGNATED file (library tile, drag from the tree) reaches the generated `upload` view as
    it reaches the sources' (`received_inputs`, `tests_import_contract.UploadViewsReceive…`) :
    reading `request.FILES` alone answered « Aucun fichier fourni » to the twins' tree drop
    (2026-11-18, both entry forms — the create form had it, the attach form did)."""

    def test_every_generated_upload_reads_the_common_receiver(self):
        from wama.common.manifests.codegen.views_gen import render_views
        wrong = {}
        for app, manifest in self.manifests.items():
            views, _ = render_views(manifest)
            if views is None or '\ndef upload(request):' not in views:
                continue
            body = views.split('\ndef upload(request):', 1)[1].split('\n@', 1)[0]
            # The common receivers : `received_inputs`, or the bricks that read a PORT through it
            # (`received_work` / `received_port`, 2026-11-26 — the contract of the card's derived
            # add tool).
            receives = any(f'{brick}(request, user,' in body
                           for brick in ('received_inputs', 'received_work', 'received_port'))
            if not receives or "request.FILES.get('file')" in body:
                wrong[app] = body[:120]
        self.assertEqual({}, wrong)

    def test_the_work_port_is_received_under_the_name_the_card_posts_it(self):
        """The card posts each port under its PORT id (`addToQueue(ports: 'card')`, and the
        assistant's tool for a born app, `designation_field(port['id'])`) ; the column is another
        name (`work_audio` → `audio_input`). Read under the column, a file attached on the card never
        arrived : « Rien à ajouter » on avatarizer_01 and synthesizer_01, measured on 2026-11-23."""
        from wama.common.manifests.codegen.views_gen import _donnees, render_views
        wrong, seen = {}, []
        for app, manifest in self.manifests.items():
            views, _ = render_views(manifest)
            work_port = ((_donnees(manifest).get('entry') or {}).get('work_port') or '')
            if views is None or not work_port:
                continue
            # The view of the card's « Ajouter » : its route name varies (`upload`, `create`), its
            # refusal does not — the attach and mixed forms are the ones that say it.
            for name, body in re.findall(r'\ndef (\w+)\(request\):(.*?)(?=\n(?:@|def |\w+ = ))',
                                         views, re.S):
                if 'Rien à ajouter' not in body:
                    continue
                seen.append(app)
                # The main port under its EXACT id : `received_port(request, user, '<app>', '<port>'…)`
                # (2026-11-26), or the former `received_inputs(…, field='<port>')`.
                first = (re.search(r"received_port\(request, user, '\w+', '(\w+)'", body)
                         or re.search(r"received_inputs\(request, user, '\w+', field='(\w+)'\)", body))
                if not first or first.group(1) != work_port:
                    wrong[f'{app}.{name}'] = (work_port, first.group(1) if first else None)
        self.assertTrue(seen, 'no generated « Ajouter » view of the attach or mixed form was rendered')
        self.assertEqual({}, wrong)


class TheGeneratedUploadKeepsEveryPortThatGoesWithTheInputTest(_Rendered):
    """Whatever the entry form, the view the card posts to stores every port that ACCOMPANIES the
    input (a reference voice, a context) — by the common gesture of the hand-written views
    (`port_fields.store_received_ports`). The « deposit creates » form received the work file alone :
    a context joined on `describer_01` was lost without a word (2026-12-03)."""

    def test_every_reference_port_is_stored_by_the_common_gesture(self):
        from wama.common.manifests.codegen.views_gen import _donnees, render_views
        wrong, seen = {}, 0
        for app, manifest in self.manifests.items():
            views, _ = render_views(manifest)
            if views is None or 'def upload(request):' not in views:
                continue
            stored = {port for ports in re.findall(
                r"store_received_ports\(\s*request, user, item, '\w+', ports=(\([^)]*\))", views)
                for port in re.findall(r"'(\w+)'", ports)}
            data = _donnees(manifest)
            main = (data.get('entry') or {}).get('work_port') or ''
            expected = {p['id'] for p in manifest['body']['ports']['inputs']
                        if p.get('group') == 'reference' and p['id'] != main
                        and data['secondary_fields'].get(p['id']) is not None}
            seen += len(expected)
            if expected - stored:
                wrong[app] = sorted(expected - stored)
        self.assertGreater(seen, 2, 'reference ports are declared')
        self.assertEqual({}, wrong)


class TheGeneratedProcessKeepsTheCardinalityOfItsPortsTest(_Rendered):
    def test_a_port_holding_several_files_is_declared_so(self):
        from wama.common.catalog.function_catalog import PortSpec
        from wama.common.manifests.codegen.function_specs_gen import _port
        for cardinality in ('one', 'many'):
            port = PortSpec('context_document', 'document', optional=True, cardinality=cardinality,
                            group='reference', description='x')
            made = eval(_port(port.port_dict('input')), {'PortSpec': PortSpec})
            self.assertEqual(port, made)


class TheBatchTemplateExampleIsAWorkInputTest(_Rendered):
    """The example line of a generated batch template has the nature of the app's WORK input, never
    of a reference (2026-11-27) : sorted over ALL natures, the synthesizer's example was an `.mp3` —
    its reference VOICE, `audio` before `document` — and the nightly gesture filled its lot with a
    .wav, kept as the text to say ; the twin's viewer opened without its input face."""

    def test_the_example_extension_is_of_a_work_port_nature(self):
        from wama.common.manifests.codegen.views_gen import _donnees
        wrong, seen = {}, 0
        for app, manifest in self.manifests.items():
            ports = ((manifest.get('body') or {}).get('ports') or {}).get('inputs') or []
            work = {t for p in ports if (p.get('group') or 'travail') == 'travail'
                    for t in p.get('types') or []}
            first = (_donnees(manifest).get('types_entree') or ('',))[0]
            if not work or not first:
                continue
            seen += 1
            if first not in work:
                wrong[app] = (first, sorted(work))
        self.assertGreater(seen, 3, 'the batch templates of the apps are rendered')
        self.assertEqual({}, wrong)


class ARouteNeverCallsAStubOfAGeneratedGestureTest(_Rendered):
    """A route whose name belongs to a gesture the generator WROTE (`urls_gen.ROUTE_ALIASES`, its
    canonical name or an alias) calls that body, never a 501 stub : the imager's `create/` route
    calls `create_generation`, and the body was generated under `create` only — add, attached lot
    and batch file of `imager_01` all ended on the stub (2026-11-19)."""

    def test_no_route_of_a_generated_gesture_lands_on_a_stub(self):
        from wama.common.manifests.codegen.urls_gen import ROUTE_ALIASES, render_urls
        from wama.common.manifests.codegen.views_gen import render_views
        wrong = {}
        for app, manifest in self.manifests.items():
            urls, _ = render_urls(manifest)
            views, _ = render_views(manifest)
            if urls is None or views is None:
                continue
            stubs = set(re.findall(r'^def (\w+)\([^)]*\):\n(?:\s+"""[^\n]*\n)?\s+return JsonResponse\('
                                   r"\{'error': '\[manifest-gen[^']*endpoint non g",
                                   views, re.M))
            real = _defined(views) - stubs
            for view, route_name in re.findall(r"views\.(\w+),\s*name='(\w+)'", urls):
                family = next(({c, *alts} for c, alts in ROUTE_ALIASES.items()
                               if route_name == c or route_name in alts), None)
                if family and family & real and view in stubs:
                    wrong.setdefault(app, []).append(f'{route_name} → {view}')
        self.assertEqual({}, wrong)


class EveryModelKeepsItsIngestDeclarationTest(_Rendered):
    """Each model of a source that declares `WAMA_INGEST` keeps it in the generated `models.py` —
    the element of a domain with its own routes included (2026-11-19 : `enhancer_01` lost the audio
    ingest, and a URL pasted on its audio card was dropped as « URL non prise en charge »)."""

    def test_the_generated_models_carry_every_ingest_of_the_source(self):
        from django.apps import apps
        from wama.common.manifests.codegen.models_gen import render_models
        wrong, seen = {}, 0
        for app, manifest in self.manifests.items():
            src, _ = render_models(manifest)
            if not src:
                continue
            for model in apps.get_app_config(app).get_models():
                if not getattr(model, 'WAMA_INGEST', None):
                    continue
                seen += 1
                block = src.split(f'\nclass {model.__name__}(', 1)
                body = block[1].split('\nclass ', 1)[0] if len(block) == 2 else ''
                if f"'mode': {model.WAMA_INGEST.get('mode')!r}" not in body:
                    wrong.setdefault(app, []).append(model.__name__)
        self.assertEqual({}, wrong)
        self.assertGreater(seen, 10, 'the fleet declares an ingest on more models than apps')


class ABatchCarriesThePanelOfItsCardTest(_Rendered):
    """A batch file (or a pasted URL, the same path) posted from a card carries that card's PANEL,
    as a deposit does (`extraFields`) and as the real pages do (`formDataBuilder`) ; the generated
    batch view reads it — settings AND the domain the element is born in (2026-11-19 : a URL on the
    video card of `imager_01` was born image)."""

    def test_every_batch_instance_posts_its_panel_and_every_batch_view_reads_it(self):
        from wama.common.manifests.codegen.templates_gen import render_index
        from wama.common.manifests.codegen.views_gen import render_views
        wrong = {}
        for app, manifest in self.manifests.items():
            page, _ = render_index(manifest)
            views, _ = render_views(manifest)
            if page is None or views is None:
                continue
            if isinstance(page, dict):
                page = '\n'.join(str(v) for v in page.values())
            instances = page.split('= WamaBatchImport({')[1:]
            if any('formDataBuilder' not in i.split('});', 1)[0] for i in instances):
                wrong.setdefault(app, []).append('a batch instance without its panel')
            # Each CALL (a whole line, never cut at the first parenthesis of an argument), not the
            # definition.
            calls = [line for line in views.splitlines()
                     if '_element_settings(user, ' in line and not line.lstrip().startswith('def ')]
            if any('request.POST' not in c and '_posted' not in c and 'post' not in c for c in calls):
                wrong.setdefault(app, []).append('a batch view that ignores the posted panel')
            # A page with several domains : the batch posts its card's DOMAIN, the view reads it
            # first, and the element is born with that domain's field (2026-11-19).
            if '\ndef _birth_domain(' in views:
                if "fd.append('domain', dom)" not in page:
                    wrong.setdefault(app, []).append('a batch that does not post its domain')
                if "post.get('domain')" not in views or 'domain_birth_field(' not in views:
                    wrong.setdefault(app, []).append('a view that ignores the posted domain')
        self.assertEqual({}, wrong)


class TheGeneratedCardReadsWhatTheViewsSetTest(_Rendered):
    """The generated card titles itself with `elem.input_filename` and names its output with
    `elem.output_filename`; on a real model both are @property glue the generated model loses
    (describer_01, 2026-10-20) — the generated views set them, as they set `gear_data`."""

    def test_every_app_sets_both_names_on_its_elements(self):
        from wama.common.manifests.codegen.views_gen import render_views
        missing = {}
        for app, manifest in self.manifests.items():
            views, _ = render_views(manifest)
            if views is None:
                continue
            names = [n for n in ('input_filename', 'output_filename')
                     if f"_set_unless_property(item, '{n}'" not in views]
            # The input name follows the COMMON rule of an element's readable name.
            if 'element_label(item)' not in views:
                names.append('element_label')
            if names:
                missing[app] = names
        self.assertEqual({}, missing)


class GeneratedModelsNeverImportThemselvesTest(_Rendered):
    """A callable field `default` of the app's own module was serialized as
    `wama.<app>.models.<fn>`: the generated models imported themselves (anonymizer_01, `check` KO,
    2026-10-20) and the function the migrations name existed nowhere."""

    def test_no_generated_models_imports_its_own_module(self):
        from wama.common.manifests.codegen.models_gen import render_models
        from wama.common.management.commands.app_sandbox import render_payload
        wrong = {}
        for app, manifest in self.manifests.items():
            source, _ = render_models(render_payload(manifest, 'models', False))
            if source and (f'wama.{app}.models' in source):
                wrong[app] = 'imports itself'
            elif source:
                compile(source, f'{app}/models.py', 'exec')
        self.assertEqual({}, wrong)

    def test_the_own_default_returns_what_the_source_returns(self):
        from wama.anonymizer.models import default_classes2blur
        from wama.common.manifests.codegen.models_gen import render_models
        from wama.common.management.commands.app_sandbox import render_payload
        source, _ = render_models(render_payload(self.manifests['anonymizer'], 'models', False))
        node = next(n for n in ast.parse(source).body
                    if isinstance(n, ast.FunctionDef) and n.name == 'default_classes2blur')
        space = {}
        exec(compile(ast.Module(body=[node], type_ignores=[]), 'models', 'exec'), space)
        self.assertEqual(default_classes2blur(), space['default_classes2blur']())
        self.assertIn('default=default_classes2blur', source)


class OwnDefaultRenderedAsLiteralTest(SimpleTestCase):
    """The re-emitted `default` writes what a LITERAL can write — the rule of `params_gen._literal`:
    an enum member returned by the source comes out as its value, never as an unknown name."""

    def test_an_enum_member_is_written_as_its_value(self):
        import sys
        import types
        from django.db import models
        from wama.common.manifests.codegen.models_gen import _own_default

        class Kind(models.TextChoices):
            AUTO = 'auto', 'Auto'

        module = types.ModuleType('wama_test_own_default')
        module.default_kinds = lambda: [Kind.AUTO]
        sys.modules['wama_test_own_default'] = module
        self.addCleanup(sys.modules.pop, 'wama_test_own_default', None)
        source = _own_default('wama_test_own_default', 'default_kinds', '[mark]')
        self.assertIn("return ['auto']", source)
        self.assertNotIn('TROU DE GLU', source)


class FunctionSpecsReadTheDeclaredTaskTest(_Rendered):
    """③: the pipeline is carried by the task its processes declare, and the result readers the
    pipeline declares in `function_specs` are generated as glue holes."""

    def test_each_app_with_a_pipeline_gets_its_function_specs(self):
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
        refused = {}
        for app, manifest in self.manifests.items():
            pipeline, _ = declared_pipeline(app)
            if not pipeline or len(process_specs(pipeline)) < 2:
                continue
            source, reason = render_function_specs(manifest)
            if source is None:
                refused[app] = reason
        self.assertEqual({}, refused)

    def test_what_reserves_a_process_to_a_domain_is_rendered(self):
        """⑦ (a), 2026-11-14: `process.domains` of the manifest is rendered on the line of ITS
        process — the generated twin of a several-domain app offered every process to every card.
        Same for the steps that IMPOSE a process when switched on (`required_by_steps`,
        2026-11-18) : a twin without them would not level before denoising. And for the inputs a
        process receives AS THE CARD CUT THEM (`cut_inputs`, 2026-11-29) : a twin without them
        would process the whole file under a card that masks a part of it. And for the SETTING
        that tells the states of the derived cards a process composes (`composes_derived`,
        2026-12-02) : a twin without it would not offer « Désactiver » on its parts. And for the
        settings a process plays IN TIME (`over_time`, 2026-12-06) : a twin without them would
        offer no keyframes, or play the card value under a track. And for the process that FUSES
        the variations of the card (`fuses_variations`, 2026-12-21) : a twin without it would let
        each variation play the steps after the fusion, and its source never fuse. And for the
        process DETACHED from a downstream one (`split_from`, 2026-12-21, the imager's « Consigne ») :
        a twin without it would replay every card rendered before the process existed."""
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
        for field in ('domains', 'required_by_steps', 'cut_inputs', 'composes_derived', 'over_time',
                      'fuses_variations', 'split_from'):
            measured = 0
            for app, manifest in self.manifests.items():
                pipeline, _ = declared_pipeline(app)
                specs = process_specs(pipeline) if pipeline else []
                if not any(s[field] for s in specs):
                    continue
                source, _ = render_function_specs(manifest)
                block = source.split('PIPELINE = register_app_pipeline')[1]
                entries = [line for line in block.splitlines()
                           if line.strip().startswith(('ProcessSpec(', 'output_spec('))]
                self.assertEqual(len(specs), len(entries), app)
                for spec, line in zip(specs, entries):
                    with self.subTest(field=field, app=app, process=spec['key']):
                        measured += bool(spec[field])
                        if spec[field]:
                            written = (spec[field] if isinstance(spec[field], (str, dict, bool))
                                       else tuple(spec[field]))
                            self.assertIn(f"{field}={written!r}", line)
                        else:
                            self.assertNotIn(f'{field}=', line)
            self.assertTrue(measured, f'no manifest declares `{field}`: nothing measured')

    def test_what_a_process_takes_from_a_selection_is_rendered_and_has_its_glue(self):
        """2026-11-16 (the remix of chosen stems) : `process.from_selection` of the manifest is
        rendered on the line of ITS process, and the function it names gets its glue hole in the
        generated task module — a twin would otherwise offer a right click that points nowhere."""
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
        from wama.common.manifests.codegen.tasks_gen import declared_glue, split_declared_path
        measured = 0
        for app, manifest in self.manifests.items():
            pipeline, _ = declared_pipeline(app)
            specs = process_specs(pipeline) if pipeline else []
            chosen = [s for s in specs if s['from_selection']]
            if not chosen:
                continue
            source, _ = render_function_specs(manifest)
            glue = dict(declared_glue(manifest, specs))
            for spec in chosen:
                with self.subTest(app=app, process=spec['key']):
                    measured += 1
                    line = next(l for l in source.splitlines()
                                if l.strip().startswith(f"ProcessSpec({spec['key']!r}"))
                    self.assertIn('from_selection=', line)
                    self.assertEqual('from_selection',
                                     glue.get(split_declared_path(spec['from_selection'])[1]))
        self.assertTrue(measured, 'no manifest takes a process from a selection: nothing measured')

    def test_the_reader_pipeline_is_carried_by_its_declared_task(self):
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        source, _ = render_function_specs(self.manifests['reader'])
        self.assertIn("_IMPL = f'{_APP}.tasks:read_document_task'", source)

    def test_the_results_declared_in_the_module_are_defined_there(self):
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
        from wama.common.manifests.codegen.tasks_gen import split_declared_path
        for app in ('describer', 'reader'):
            source, _ = render_function_specs(self.manifests[app])
            declared = {split_declared_path(s['result'])[1]
                        for s in process_specs(declared_pipeline(app)[0])
                        if split_declared_path(s['result'])[0] == f'{app}.function_specs'}
            self.assertTrue(declared, app)
            self.assertEqual(set(), declared - _defined(source), app)
            for name in declared:
                self.assertIn('TROU DE GLU', source.split(f'def {name}(')[1].split('def ')[0])


def _surface(manifest: dict, key: str) -> dict:
    return next(s for s in manifest['body']['surfaces'] if s['key'] == key)


class TheSurfacesOfAnExistingAppAreExtractedTest(_Rendered):
    """⑤: the surfaces of an existing app are EXTRACTED, their code hooks by dotted path — the
    app's own become glue holes of the generated `surfaces.py`, the common ones are imported."""

    def test_the_reader_surfaces_are_extracted_with_their_hooks_by_path(self):
        surfaces = self.manifests['reader']['body']['surfaces']
        self.assertEqual(['score', 'text'], [s['key'] for s in surfaces])
        self.assertEqual('wama.reader.surfaces._score_available',
                         _surface(self.manifests['reader'], 'score')['available'])
        self.assertEqual('wama.common.surfaces.validate_text',
                         _surface(self.manifests['reader'], 'text')['validate'])
        self.assertNotIn('model', surfaces[0], 'the item model is the one of `processing`')
        # What a slot DECLARES only (revérification du 2026-12-20) : its height kind and refusals are
        # read from the brick registry for the page — a manifest carrying them changed nothing.
        from wama.common.surfaces import SLOT_FIELDS
        for app in ('anonymizer', 'reader'):
            for surface in self.manifests[app]['body']['surfaces']:
                for slot in surface['slots']:
                    self.assertEqual(set(), set(slot) - set(SLOT_FIELDS), (app, surface['key'], slot['id']))

    def test_the_reader_surfaces_render_with_their_holes_and_common_imports(self):
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        source, reason = render_surfaces(self.manifests['reader'])
        self.assertIsNone(reason)
        compile(source, 'reader/surfaces.py', 'exec')
        self.assertIn('from wama.common.surfaces import validate_text', source)
        for hole in ('_score_available', '_text_available'):
            self.assertIn('TROU DE GLU', source.split(f'def {hole}(item):')[1].split('register_surface')[0])
            self.assertIn(f'available={hole}', source)
        self.assertNotIn('holds_score', source, 'the glue of the source is never copied')

    def test_a_surface_renders_its_heights_in_the_rows_of_the_day_whatever_row_its_manifest_says(self):
        """The rows went from 46 to 11.5 px on 2026-12-21 (`surfaces.row_factor`) : the manifest
        exported that day says its row (`row_height`) ; a manifest written before says none, its
        heights are in rows of 46 px and render at the SAME height ; a row the day's does not divide
        is refused, never guessed. Rendered from the reader's manifest, the slots are the real app's."""
        import copy
        import re

        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        from wama.common.surfaces import surfaces_of
        real = sorted((s.id, s.x, s.y, s.w, s.h) for found in surfaces_of('reader') for s in found.slots)

        def rendered(manifest):
            source, reason = render_surfaces(manifest)
            self.assertIsNone(reason)
            return sorted((i, int(x), int(y), int(w), int(h)) for i, x, y, w, h in re.findall(
                r"BrickSlot\('(\w+)', '\w+', (\d+), (\d+), (\d+), (\d+)", source))

        today = self.manifests['reader']
        self.assertTrue(all(s.get('row_height') == 11.5 for s in today['body']['surfaces']))
        self.assertEqual(real, rendered(today))
        before = copy.deepcopy(today)
        for surface in before['body']['surfaces']:
            surface.pop('row_height')
            for slot in surface['slots']:
                slot['y'], slot['h'] = slot['y'] // 4, slot['h'] // 4
        self.assertEqual(real, rendered(before))
        # A slot that folds to its title says so in the generated page (2026-12-23) ; the others say nothing.
        folded = copy.deepcopy(today)
        folded['body']['surfaces'][0]['slots'][0]['collapsed'] = True
        folded['body']['surfaces'][0]['slots'][1]['collapsed'] = False
        source = render_surfaces(folded)[0]
        self.assertEqual((1, 1), (source.count('collapsed=True'), source.count('collapsed=False')))
        self.assertNotIn('collapsed=', render_surfaces(today)[0])
        before['body']['surfaces'][0]['row_height'] = 20
        self.assertIn('rangée inconnue', render_surfaces(before)[1])

    def test_an_anonymous_hook_is_named_never_guessed(self):
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        review = _surface(self.manifests['anonymizer'], 'review')
        self.assertIn('context.classes', review['_unsupported'])
        self.assertEqual(['detections'], review['documents'], 'its data are extracted all the same')
        # A hook passed as an anonymous function has no path either — named, never a bogus path.
        correct = _surface(self.manifests['transcriber'], 'correct')
        self.assertIn('edit_state', correct['_unsupported'])
        self.assertNotIn('edit_state', correct)
        self.assertEqual('wama.transcriber.surfaces._segments', correct['value'],
                         'a module function gets its path')
        self.assertIn('fonction anonyme', render_surfaces(self.manifests['anonymizer'])[1])

    def test_the_other_data_of_a_surface_are_rendered_with_the_type_of_their_field(self):
        """Read on the `Surface` dataclass, never listed again: a tuple field comes out a tuple."""
        import copy
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        manifest = copy.deepcopy(self.manifests['reader'])
        _surface(manifest, 'score').update(texts=['rendered'], finish='Terminer',
                                           routes={'retime': 'retime_segments'})
        source, reason = render_surfaces(manifest)
        self.assertIsNone(reason)
        for expected in ("texts=('rendered',)", "finish='Terminer'", "routes={'retime': 'retime_segments'}"):
            self.assertIn(expected, source)

    def test_what_the_template_does_not_render_is_refused_with_its_reason(self):
        import copy
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        cases = {'available': ('wama.composer.surfaces._score_available', "hors de l'app et du commun"),
                 'value': ('wama.reader.surfaces._value', 'non généré(s) par ce gabarit')}
        for hook, (path, expected) in cases.items():
            with self.subTest(hook=hook):
                manifest = copy.deepcopy(self.manifests['reader'])
                _surface(manifest, 'score')[hook] = path
                self.assertIn(expected, render_surfaces(manifest)[1])

    def test_a_data_field_is_rendered_only_with_its_validation_path(self):
        import copy
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        manifest = copy.deepcopy(self.manifests['reader'])
        del _surface(manifest, 'text')['validate']
        self.assertIn("« result_text » n'est la sortie d'aucun process", render_surfaces(manifest)[1])


class AHookNamedInAnotherModuleGetsItsHoleThereTest(_Rendered):
    """⑥: a surface hook declared in the app's `function_specs` is imported RELATIVELY by the
    generated `surfaces.py` (a twin reads its own) and becomes a glue hole of `function_specs`."""

    def test_the_hook_is_imported_and_defined_where_it_is_named(self):
        import copy
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        manifest = copy.deepcopy(self.manifests['reader'])
        _surface(manifest, 'score')['available'] = 'wama.reader.function_specs.can_edit_score'
        surfaces, _ = render_surfaces(manifest)
        self.assertIn('from .function_specs import can_edit_score', surfaces)
        specs, _ = render_function_specs(manifest)
        self.assertIn('can_edit_score', _defined(specs))
        self.assertIn('TROU DE GLU', specs.split('def can_edit_score(item):')[1].split('def ')[0])


class WhatAStringNamesIsDefinedByItsGeneratedModuleTest(_Rendered):
    """Every function a manifest names by a dotted string — the `derive` of an ingest, the `eta`,
    `result` or `from_selection` of a process, a surface hook — is DEFINED by the generated module
    it names, whichever it is: tasks, function_specs, surfaces or views (2026-11-29: the ingest of
    one app names a function of its VIEWS; the generated views did not carry it, the copied model
    of the twin pointed nowhere and every regeneration of its views went back to the copy)."""

    def test_each_generated_module_defines_the_functions_named_in_it(self):
        from wama.common.manifests.codegen.function_specs_gen import render_function_specs
        from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
        from wama.common.manifests.codegen.surfaces_gen import render_surfaces
        from wama.common.manifests.codegen.tasks_gen import declared_glue, render_tasks
        from wama.common.manifests.codegen.views_gen import render_views
        # `None`: the task modules of the app, the copied ones the generated `tasks.py` replaces.
        renderers = {'tasks': (render_tasks, None),
                     'function_specs': (render_function_specs, {'function_specs'}),
                     'surfaces': (render_surfaces, {'surfaces'}),
                     'views': (render_views, {'views'})}
        missing, measured = {}, set()
        for app, manifest in self.manifests.items():
            pipeline, _ = declared_pipeline(app)
            specs = process_specs(pipeline) if pipeline else []
            for module, (render, modules) in renderers.items():
                names = {name for name, _role in declared_glue(manifest, specs, modules)}
                source = render(manifest)[0] if names else None
                if not source:
                    continue
                measured.add(module)
                lost = names - _defined(source)
                if lost:
                    missing[f'{app}.{module}'] = sorted(lost)
        self.assertEqual({}, missing)
        self.assertEqual(set(renderers), measured,
                         'a generated module no manifest names a function in: nothing measured there')


class TheModelSpineIsNamedOnBothPathsTest(_Rendered):
    """⑦: the introspected `models.py` names its item like the skeleton does, and re-emits the
    literal constants of the source module."""

    def _item(self, app):
        from wama.common.manifests.codegen.models_gen import render_models
        from wama.common.management.commands.app_sandbox import render_payload
        manifest = self.manifests[app]
        source, _ = render_models(render_payload(manifest, 'models', False))
        name = manifest['body']['processing']['model_spec']['item']['name']
        item = next(n for n in ast.parse(source).body if isinstance(n, ast.ClassDef) and n.name == name)
        return source, {n.name for n in item.body if isinstance(n, ast.FunctionDef)}

    def test_the_item_has_its_name_and_a_filename_field_is_never_shadowed(self):
        _source, methods = self._item('reader')
        self.assertLessEqual({'__str__', 'filename'}, methods)
        _source, methods = self._item('describer')
        self.assertIn('__str__', methods)
        self.assertNotIn('filename', methods, 'the describer stores its file name in a field')

    def test_the_literal_constants_of_the_source_module_are_rendered(self):
        from wama.reader.models import SCORE_TITLE_MAX
        source, _ = self._item('reader')
        self.assertIn(f'SCORE_TITLE_MAX = {SCORE_TITLE_MAX!r}', source)

    def test_only_module_level_literal_constants_are_rendered(self):
        import importlib
        import sys
        import tempfile
        from wama.common.manifests.codegen.models_gen import _own_constants
        import shutil
        folder = tempfile.mkdtemp(prefix='wama-own-constants-')
        self.addCleanup(shutil.rmtree, folder, True)
        Path(folder, 'wama_test_constants.py').write_text(
            'from os import SEEK_END as IMPORTED\n'
            'LIMIT = 200\n'
            'FIELDS = ("a", "b")\n'
            'MARKER = object()\n'
            '_PRIVATE = 1\n'
            'lower = 2\n'
            'try:\n'
            '    GUARDED = 4\n'
            'except ImportError:\n'
            '    GUARDED = 5\n'
            'class Item:\n'
            '    INNER = 3\n', encoding='utf-8')
        sys.path.insert(0, folder)
        self.addCleanup(sys.path.remove, folder)
        self.addCleanup(sys.modules.pop, 'wama_test_constants', None)
        importlib.invalidate_caches()
        self.assertEqual("LIMIT = 200\nFIELDS = ('a', 'b')\nGUARDED = 4",
                         _own_constants('wama_test_constants'),
                         'a constant set in a head block counts once, with the value of the module')
