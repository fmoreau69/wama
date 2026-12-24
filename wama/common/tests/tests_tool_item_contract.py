"""Which element a tool step created or started — the meta-app contract, read (2026-10-06).

The channel gateway posts the end of a task in the thread it was asked from. It finds that
thread in the persisted tool steps, by the contract every queue app already follows:
  - a creation returns the UNIFORM key `item_id` (`STUDIO_VISION §2`) ;
  - a start names its element by its main argument (`primary_arg_name`, as the Studio calls it) ;
  - an element is designated by its FAMILY — the detail-adapter key (`DetailRegistry`), which
    tells apart the two models of the enhancer (`enhancer`, `audio_enhancer`).

⭐ What these tests found on their first run : `add_to_audio_enhancer` did not return `item_id`
— the « 10/10 » of `STUDIO_VISION` counted the ten apps, not the audio branch — and the four
historical creators (`create_image`, `synthesize_text`, `compose_music`, `convert_file`), still
offered to the model, only got the key through their canonical aliases. A measure without a
guard ages ; this one is now a test, DERIVED from the tool registry : a new creator is covered
without anyone listing it here.
"""
import ast
import inspect
import textwrap
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase, TestCase

from wama import tool_api
from wama.common.utils.detail_registry import DetailRegistry


def _creators():
    """Every tool that CREATES a queue element : the `add_to_*` of a family, and what they wrap —
    the creator DERIVED from the card (`tool_api._card_creator`, every app since 2026-11-26) is read
    through its body, `_deposit_on_card`."""
    found = {}
    for name, fn in tool_api.TOOL_REGISTRY.items():
        if tool_api.tool_role(name) == 'add' and tool_api.tool_family(name):
            fn = inspect.unwrap(fn)
            # The code OF the creator `_card_creator` builds — exactly : `_register_card_creators`
            # holds the same words, a function written there passed for derived (counter-proof).
            derived = (getattr(getattr(fn, '__code__', None), 'co_qualname', '')
                       == '_card_creator.<locals>.creator')
            found[name] = tool_api._deposit_on_card if derived else fn
    return found


def _success_returns(fn):
    """The dict literals a function returns, except error answers (`{'error': …}`)."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    returns = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Return) and isinstance(node.value, ast.Dict):
            keys = {k.value for k in node.value.keys if isinstance(k, ast.Constant)}
            if 'error' not in keys:
                returns.append(keys)
    return returns


class EveryCreationReturnsTheUniformKeyTest(SimpleTestCase):

    def test_there_are_creators_to_check(self):
        """Counter-check of the derivation : an empty list would make the next test vacuous."""
        self.assertGreaterEqual(len(_creators()), 10, sorted(_creators()))

    def test_every_creator_returns_item_id_at_the_source(self):
        for name, fn in sorted(_creators().items()):
            with self.subTest(tool=name, source=fn.__name__):
                returns = _success_returns(fn)
                self.assertTrue(returns, f'{fn.__name__}: no literal success return to read')
                for keys in returns:
                    self.assertIn('item_id', keys, f'{fn.__name__} returns {sorted(keys)}')


def _deposit_views():
    """The deposit view of every domain of every app with a creator — the view `_deposit_on_card`
    posts : `served_route(app, 'upload', prefix=…)`, the app and prefix of the domain's surface read
    by `app_modes.surface_routes` (the card's gestures read them there too)."""
    from django.urls import resolve, reverse

    from wama.common.manifests.codegen.urls_gen import served_route
    from wama.common.utils import app_modes
    views = {}
    for app in sorted({app_modes.surface_app(s) for s in tool_api.TRIAD_SPECS}):
        for domain in [d.get('id') for d in app_modes.get_domains(app)] or ['']:
            surface = app_modes.domain_surface(app, domain) if domain else app
            served_app, prefix = app_modes.surface_routes(surface)
            route = served_route(served_app, 'upload', prefix=prefix)
            if route:
                func = resolve(reverse(f'{served_app}:{route}')).func
                # A class view (the anonymizer) : its POST, not Django's `as_view` wrapper.
                cls = getattr(func, 'view_class', None)
                fn = cls.post if cls is not None else inspect.unwrap(func)
                views[f'{fn.__module__}.{fn.__qualname__}'] = fn
    return views


def _keys_that_rename_a_field(fn):
    """(key, field) of every JSON answer key that carries the value of an item field under another
    name, read by AST in the view's own source : the answer gives an expression the view STORED in
    a field — `create(output_format=output_fmt)` then `'output_fmt': output_fmt`,
    `create(input_filename=f.name)` then `'filename': f.name`, `job.x = v` then `'y': v` — or an
    attribute of the created item (`'fmt': job.output_format`). An answer built elsewhere and
    passed whole (`JsonResponse(payload)`) is not read : its keys belong to the code that builds it."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    stored = (ast.Name, ast.Attribute)
    field_of = {}       # the stored expression (source text) → the field it was stored in
    items = set()       # local names bound to the created item
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'create':
            for kw in node.keywords:
                if kw.arg and isinstance(kw.value, stored):
                    field_of[ast.unparse(kw.value)] = kw.arg
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call)                 and getattr(node.value.func, 'attr', '') == 'create':
            items |= {t.id for t in node.targets if isinstance(t, ast.Name)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, stored):
            for target in node.targets:
                if isinstance(target, ast.Attribute) and getattr(target.value, 'id', None) in items:
                    field_of[ast.unparse(node.value)] = target.attr
    renamed = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'JsonResponse'                 and node.args and isinstance(node.args[0], ast.Dict):
            for key, value in zip(node.args[0].keys, node.args[0].values):
                if not isinstance(key, ast.Constant) or not isinstance(value, stored):
                    continue
                field = field_of.get(ast.unparse(value)) or (
                    value.attr if isinstance(value, ast.Attribute)
                    and getattr(value.value, 'id', None) in items else None)
                if field and field not in ('id', 'pk') and key.value != field:
                    renamed.append((key.value, field))
    return renamed


class EveryDepositAnswersAFieldByItsNameTest(SimpleTestCase):
    """2026-12-15 (Fabien : « output_fmt n'est pas du tout explicite. On garde output_format »). The
    creator derived from the card hands the model what the deposit view answers (`_deposit_on_card`,
    `kept`) : the converter's view answered `output_fmt` for its field `output_format`, a name the
    hand-written tool never used. A value of the item is answered under the name of its field."""

    def test_there_are_deposit_views_to_read(self):
        views = _deposit_views()
        self.assertGreaterEqual(len(views), 10, sorted(views))
        # Each is the app's OWN code, never a framework wrapper the reading would see instead.
        self.assertEqual([], sorted(name for name in views if not name.startswith('wama.')
                                    or '<locals>' in name))

    def test_no_deposit_view_answers_a_field_under_another_name(self):
        for name, fn in sorted(_deposit_views().items()):
            with self.subTest(view=name):
                self.assertEqual([], _keys_that_rename_a_field(fn))

    def test_the_reading_sees_a_renamed_field(self):
        """Counter-check of the reading itself, on the very form it was written for."""
        def upload(request):
            output_fmt = 'mp4'
            job = Job.objects.create(output_format=output_fmt,             # noqa: F821
                                     input_filename=request.received.name)
            return JsonResponse({'id': job.id, 'output_fmt': output_fmt,   # noqa: F821
                                 'kind': job.media_type, 'filename': request.received.name,
                                 'name': request.user.username})
        self.assertEqual([('output_fmt', 'output_format'), ('kind', 'media_type'),
                          ('filename', 'input_filename')], _keys_that_rename_a_field(upload))


class EveryFamilyHasItsDetailAndItsStatusTest(SimpleTestCase):

    def test_each_creator_family_names_a_detail_model_and_a_status_tool(self):
        """What the gateway relies on : the family of a creation gives the element's MODEL
        (`DetailRegistry`) and the tool that reads its result (`get_<family>_status`)."""
        for name in sorted(_creators()):
            family = tool_api.tool_family(name)
            with self.subTest(tool=name, family=family):
                self.assertIsNotNone(DetailRegistry.get(family), f'no detail adapter for {family}')
                self.assertIn(f'get_{family}_status', tool_api.TOOL_REGISTRY)

    def test_the_family_tells_apart_two_models_of_one_app(self):
        # D1 (2026-12-14) : ONE tool per app, the domain's key names its own model. A tool name of
        # the old form (`start_audio_enhancer`) is no longer read as a domain (step ⑧, 2026-12-24 ;
        # guarded on the declarations by `tests_domain_declaration`).
        self.assertEqual('enhancer', tool_api.app_id_for_tool('start_enhancer'))
        self.assertEqual('enhancer', tool_api.tool_family('start_enhancer'))
        self.assertNotEqual(DetailRegistry.get('enhancer')['model'],
                            DetailRegistry.get('enhancer.audio')['model'])

    def test_every_surface_a_creator_serves_has_its_detail_and_its_status_tool(self):
        """One creator per app serves EVERY domain of the app (`tool_api.creator_domains` : those a
        file arrives in — 2026-11-25, the enhancer had a second creator for its audio — and those
        the call names, 2026-12-24) — each domain's surface gives the element's model and the
        tool that reads it, twins included (`sandbox.surface_pairs`) — the APP's tools, with the
        domain as argument (D1, 2026-12-14)."""
        from wama.common.utils.app_modes import domain_surface, surface_app
        checked = []
        for name in sorted(_creators()):
            app = tool_api.app_id_for_tool(name)
            for domain in tool_api.creator_domains(name, app):
                surface = domain_surface(app, domain)
                with self.subTest(tool=name, surface=surface):
                    self.assertIsNotNone(DetailRegistry.get(surface), f'no detail adapter for {surface}')
                    self.assertIn(f'start_{surface_app(surface)}', tool_api.TOOL_REGISTRY)
                    self.assertIn(f'get_{surface_app(surface)}_status', tool_api.TOOL_REGISTRY)
                checked.append(surface)
        self.assertIn('enhancer.audio', checked)

    def test_no_surface_of_an_app_has_a_creator_of_its_own(self):
        """`add_to_<surface>` beside `add_to_<app>` was the porting leftover of `ROUTE §11 #42` ⑥ :
        a domain is a level of the app's structure, its file arrives by the app's creator."""
        from wama.common.utils.app_modes import surface_app
        doubles = [name for name in tool_api.TOOL_REGISTRY if tool_api.tool_role(name) == 'add'
                   and surface_app(name[len('add_to_'):]) != name[len('add_to_'):]]
        self.assertEqual([], doubles)

    def test_every_app_creator_is_derived_from_its_card(self):
        """2026-11-26 (Fabien : « parfaitement aligné et schéma-driven, et s'appliquer
        automatiquement à toute nouvelle application ») : the `add_to_<app>` of EVERY app — real,
        twin, born from a manifest — is the creator derived from its card (`_card_creator`), one
        argument per input port. No creator is written by hand, no historical name remains."""
        written = sorted(name for name, fn in _creators().items()
                         if fn is not tool_api._deposit_on_card)
        self.assertEqual([], written)
        for historical in ('create_image', 'synthesize_text', 'compose_music', 'convert_file'):
            self.assertNotIn(historical, tool_api.TOOL_REGISTRY)
        self.assertIsNone(tool_api.tool_family('add_to_media_library'), 'transverse')
        self.assertIsNone(tool_api.tool_family('list_user_files'))


def direct_tool_calls(tree) -> list:
    """`(line, tool, positional count, keyword names, open)` of each call, in one parsed module, to a
    tool of the registry reached through `wama.tool_api` — imported by name (`from wama.tool_api
    import X as Y`) or through the module (`from wama import tool_api as T` ; `T.X(...)`). A call
    with a starred positional (`*args`) is left out : its positional count is not known before it
    runs. A call with `**kwargs` is kept, `open` : what it names and its positionals are still
    checked, only a missing argument may come from the unpacked mapping (the call of
    `asr_eval_corpus` passed `**speakers`, and the first form of this reading left it out)."""
    names, modules = {}, set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == 'wama.tool_api':
            names.update({a.asname or a.name: a.name for a in node.names})
        elif isinstance(node, ast.ImportFrom) and node.module == 'wama':
            modules.update(a.asname or a.name for a in node.names if a.name == 'tool_api')
        elif isinstance(node, ast.Import):
            modules.update(a.asname for a in node.names if a.name == 'wama.tool_api' and a.asname)
    calls = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id in names:
            tool = names[func.id]
        elif (isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name)
              and func.value.id in modules):
            tool = func.attr
        else:
            continue
        if tool not in tool_api.TOOL_REGISTRY:
            continue
        if any(isinstance(a, ast.Starred) for a in node.args):
            continue
        calls.append((node.lineno, tool, len(node.args),
                      [k.arg for k in node.keywords if k.arg is not None],
                      any(k.arg is None for k in node.keywords)))
    return calls


def misfit_tool_calls(calls) -> list:
    """The calls of `direct_tool_calls` that the tool's signature refuses (`inspect.Signature.bind`,
    `bind_partial` for an open call), with the reason Python gives."""
    refused = []
    for line, tool, positional, keywords, open_call in calls:
        signature = inspect.signature(tool_api.TOOL_REGISTRY[tool])
        try:
            (signature.bind_partial if open_call else signature.bind)(
                *([None] * positional), **dict.fromkeys(keywords))
        except TypeError as exc:
            refused.append((line, tool, str(exc)))
    return refused


class EveryCallerFitsTheToolSignatureTest(SimpleTestCase):
    """The code that calls a tool of the assistant DIRECTLY (a command, a service) calls it with
    arguments its signature takes.

    Vécu le 2026-12-15 : `manage.py asr_eval_corpus` posait ses cards par
    `add_to_transcriber(user, <audio>, backend=…)` — la forme du créateur écrit à la main. Depuis le
    2026-11-26 (R250) le créateur est DÉRIVÉ de la card : l'audio arrive par son port
    (`work_audio=`). La commande levait `TypeError` au premier lot, et rien ne l'a vu en trois
    semaines : un outil dont la signature se dérive change de forme sans que ses appelants directs
    le sachent."""

    def test_every_direct_call_binds_to_the_tool_signature(self):
        from wama.common.services.library_index import code_files
        base, refused, seen = Path(settings.BASE_DIR), [], 0
        # WAMA's code files as the library index reads them (no vendored engine, no sandbox twin),
        # minus the tests, which call tools with stand-ins on purpose.
        for path in code_files():
            rel = path.relative_to(base)
            if ('tests' in rel.parts[:-1] or rel.name.startswith('tests')
                    or rel.as_posix() == 'wama/tool_api.py'):
                continue
            text = path.read_text(encoding='utf-8', errors='replace')
            if 'tool_api' not in text:
                continue
            try:
                calls = direct_tool_calls(ast.parse(text))
            except SyntaxError:
                continue
            seen += len(calls)
            refused += [(rel.as_posix(), *r) for r in misfit_tool_calls(calls)]
        self.assertGreater(seen, 0, 'no direct call read : the reading is blind')
        self.assertEqual([], refused)

    def test_counter_proof_the_old_creator_form_is_refused(self):
        tree = ast.parse(textwrap.dedent("""
            from wama.tool_api import add_to_transcriber, start_transcriber
            from wama import tool_api as T
            add_to_transcriber(user, 'a.wav', backend='x')
            add_to_transcriber(user, work_audio='a.wav', backend='x')
            T.start_transcriber(user, 3)
            add_to_transcriber(*args)
            add_to_transcriber(user, 'a.wav', backend='x', **speakers)
            add_to_transcriber(user, work_audio='a.wav', **speakers)
        """))
        calls = direct_tool_calls(tree)
        self.assertEqual(5, len(calls), 'only the call with a starred positional is left out')
        self.assertEqual([(4, 'add_to_transcriber'), (8, 'add_to_transcriber')],
                         sorted(r[:2] for r in misfit_tool_calls(calls)))


class ItemsOfStepTest(SimpleTestCase):

    def test_a_creation_designates_its_item(self):
        self.assertEqual([('anonymizer', 36)], tool_api.items_of_step(
            'add_to_anonymizer', {'work_file': 'x.jpg'}, {'item_id': 36, 'status': 'pending'}))

    def test_a_start_designates_the_element_named_by_its_main_argument(self):
        argument = tool_api.primary_arg_name('start_anonymizer')
        self.assertEqual([('anonymizer', 1036)], tool_api.items_of_step(
            'start_anonymizer', {argument: 1036}, {'status': 'started'}))

    def test_a_start_of_the_whole_queue_designates_each_started_element(self):
        self.assertEqual([('reader', 4), ('reader', 5)], tool_api.items_of_step(
            'start_reader', {}, {'status': 'started', 'count': 2, 'ids': [4, 5]}))

    def test_a_status_an_error_or_a_transverse_tool_designate_nothing(self):
        self.assertEqual([], tool_api.items_of_step(
            'get_anonymizer_status', {}, {'item_id': 1036, 'jobs': [{'id': 1036}]}))
        self.assertEqual([], tool_api.items_of_step(
            'add_to_anonymizer', {}, {'error': 'Valeur hors schéma', 'item_id': 3}))
        self.assertEqual([], tool_api.items_of_step('list_user_files', {}, {'item_id': 3}))

    def test_a_batch_launch_designates_its_child_cards_in_the_surface_it_names(self):
        """2026-11-04: `launch_batch` is generic (its name names no app), so its launched cards
        were found nowhere — no line in the exchange, no end told in the thread. Its result names
        the SURFACE the domain declares, and the child cards' ids."""
        self.assertEqual([('enhancer.audio', 7), ('enhancer.audio', 8)], tool_api.items_of_step(
            'launch_batch', {'app': 'enhancer.audio', 'batch_id': 3},
            {'started': True, 'app': 'enhancer.audio', 'batch_id': 3, 'ids': [7, 8]}))
        # Counter-checks: a refusal, and a start that names no surface (a model install).
        self.assertEqual([], tool_api.items_of_step(
            'launch_batch', {'app': 'enhancer.audio', 'batch_id': 3}, {'error': 'lot introuvable'}))
        from wama.tool_api import batch_of_step
        # The batch itself (2026-11-05): ONE line of the exchange, ONE end in the thread.
        self.assertEqual(('enhancer.audio', 3), batch_of_step(
            'launch_batch', {'started': True, 'app': 'enhancer.audio', 'batch_id': 3, 'ids': [7, 8]}))
        self.assertIsNone(batch_of_step('launch_batch', {'error': 'lot introuvable'}))
        self.assertIsNone(batch_of_step('start_reader', {'started': True, 'app': 'reader', 'batch_id': 1}),
                          'a start of an app names its family: not a batch')
        self.assertEqual([], tool_api.items_of_step(
            'install_model', {'model_key': 'm'}, {'started': True, 'model_key': 'm', 'task_id': 't'}))

    def test_the_family_of_a_creation_is_the_surface_it_returns(self):
        """The app's one creator returns the SURFACE of what it created (`created_surface`) : an
        audio received by the enhancer is followed as an audio element, never as an image."""
        self.assertEqual([('enhancer.audio', 5)], tool_api.items_of_step(
            'add_to_enhancer', {}, {'audio_enhancement_id': 5, 'item_id': 5,
                                    'surface': 'enhancer.audio'}))
        # Counter-check : a surface of ANOTHER app is not believed — the tool's own family stays.
        self.assertEqual([('enhancer', 5)], tool_api.items_of_step(
            'add_to_enhancer', {}, {'item_id': 5, 'surface': 'anonymizer'}))


class OneCreatorForEveryDomainTest(TestCase):
    """The enhancer's two domains by ONE creator, measured by REAL calls : the domain read from
    the file's nature (or named), the settings judged on the schema of the domain that receives."""

    def setUp(self):
        import shutil
        import tempfile
        from pathlib import Path

        from django.contrib.auth import get_user_model
        from django.test import override_settings

        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        setting = override_settings(MEDIA_ROOT=root)
        setting.enable()
        self.addCleanup(setting.disable)
        self.user = get_user_model().objects.create_superuser('one_creator', password='x')
        self.temp = Path(root) / 'users' / str(self.user.pk) / 'temp'
        self.temp.mkdir(parents=True)
        # A file port of the tool, read at its signature (the ports come from the catalogue) : the
        # creator puts the file on the port of the DOMAIN that takes its nature.
        self.port = tool_api.primary_arg_name('add_to_enhancer')

    def _file(self, name, content=b'RIFF\x24\x00\x00\x00WAVEfmt ' + b'\0' * 32):
        (self.temp / name).write_bytes(content)
        return f'users/{self.user.pk}/temp/{name}'

    def test_an_audio_file_is_born_in_the_audio_domain_with_its_item_id(self):
        result = tool_api.execute_tool('add_to_enhancer', {self.port: self._file('voix.wav')},
                                       self.user, model_call=True)
        self.assertNotIn('error', result)
        self.assertEqual(('enhancer.audio', 'audio'), (result['surface'], result['domain']))
        self.assertEqual(result['audio_enhancement_id'], result['item_id'])
        model = DetailRegistry.get('enhancer.audio')['model']
        self.assertTrue(model.objects.filter(pk=result['item_id'], user=self.user).exists())

    def test_an_image_file_is_born_in_the_image_domain(self):
        result = tool_api.execute_tool('add_to_enhancer', {self.port: self._file('photo.png', b'x')},
                                       self.user, model_call=True)
        self.assertNotIn('error', result)
        self.assertEqual(('enhancer', 'image', result['item_id']),
                         (result['surface'], result['media_type'], result['enhancement_id']))

    def test_a_setting_of_the_other_domain_is_turned_down_and_nothing_is_created(self):
        model = DetailRegistry.get('enhancer.audio')['model']
        before = model.objects.count()
        result = tool_api.execute_tool('add_to_enhancer', {self.port: self._file('voix.wav'),
                                                           'upscale_factor': 4},
                                       self.user, model_call=True)
        self.assertIn('upscale_factor', result.get('error', ''))
        self.assertEqual(before, model.objects.count())

    def test_a_value_of_the_receiving_domain_is_judged_on_its_own_schema(self):
        """`output_format` exists in both domains : `png` is offered to an image, never to an
        audio — the announcement is the union, the gate is the receiving domain's."""
        result = tool_api.execute_tool('add_to_enhancer', {self.port: self._file('voix.wav'),
                                                           'output_format': 'png'},
                                       self.user, model_call=True)
        self.assertIn('output_format', result.get('error', ''))
        result = tool_api.execute_tool('add_to_enhancer', {self.port: self._file('voix2.wav'),
                                                           'output_format': 'flac'},
                                       self.user, model_call=True)
        self.assertNotIn('error', result)
        model = DetailRegistry.get('enhancer.audio')['model']
        self.assertEqual('flac', model.objects.get(pk=result['item_id']).output_format)

    def test_a_named_domain_that_does_not_take_the_file_turns_it_down(self):
        result = tool_api.execute_tool('add_to_enhancer', {self.port: self._file('photo.png', b'x'),
                                                           'domain': 'audio'},
                                       self.user, model_call=True)
        self.assertIn('error', result)

    def test_a_twin_creates_in_its_own_audio_domain(self):
        """`enhancer_01` had NO audio creator (the audio tool wrote the app in its body) : its
        retargeted creator now births the element on the twin's model, under the twin's surface,
        followed by the twin's triad. Twins are not versioned : skipped on a fresh clone."""
        if 'add_to_enhancer_01' not in tool_api.TOOL_REGISTRY:
            self.skipTest('no enhancer_01 twin installed')
        result = tool_api.execute_tool('add_to_enhancer_01', {self.port: self._file('voix.wav')},
                                       self.user, model_call=True)
        self.assertNotIn('error', result)
        self.assertEqual('enhancer_01.audio', result['surface'])
        model = DetailRegistry.get('enhancer_01.audio')['model']
        self.assertEqual('enhancer_01', model._meta.app_label)
        self.assertTrue(model.objects.filter(pk=result['item_id']).exists())
        relayed = tool_api.relay_next_step('add_to_enhancer_01', result)
        self.assertEqual('start_enhancer_01', relayed['next_step'])
        self.assertIn("domain='audio'", relayed['next_step_hint'])

    def test_the_next_step_is_the_start_of_the_surface_created(self):
        result = tool_api.relay_next_step('add_to_enhancer', tool_api.execute_tool(
            'add_to_enhancer', {self.port: self._file('voix.wav')}, self.user, model_call=True))
        self.assertEqual('start_enhancer', result['next_step'])
        self.assertIn("domain='audio'", result['next_step_hint'])


class ResultPortsAreLaidByTheCardGestureTest(TestCase):
    """The ports of the RESULT (`app_result_ports` : a reference, a result made elsewhere) do not go
    through the deposit : the card lays them on the CREATED element by their common gesture (its
    « … » menu, `tool_api._RESULT_GESTURES`). The creator derived from the card does the same — the
    deposit view would have ignored them in silence."""

    PORTS = {'inputs': [
        {'id': 'work_audio', 'group': 'travail', 'types': ['audio', 'video'], 'multi': True},
        {'id': 'work_result', 'group': 'travail', 'types': ['document'], 'multi': False}]}

    def test_a_result_port_is_laid_on_the_created_element_by_the_card_gesture(self):
        from unittest import mock
        from django.contrib.auth import get_user_model
        user = get_user_model().objects.create_user('result_ports', password='x')
        with mock.patch('wama.common.app_registry.studio_node_ports', return_value=self.PORTS):
            creator = tool_api._card_creator('transcriber')
        disk = {'users/1/a.wav': '/m/users/1/a.wav', 'users/1/r.txt': '/m/users/1/r.txt'}
        with mock.patch.object(tool_api, '_refus_app', return_value=None), \
                mock.patch('wama.common.app_registry.app_result_ports',
                           return_value=[{'id': 'work_result'}]), \
                mock.patch('wama.common.utils.media_paths.check_designation',
                           side_effect=lambda p, u: p), \
                mock.patch('wama.common.utils.media_paths.designated_file',
                           side_effect=lambda p, u: disk[p]), \
                mock.patch.object(tool_api, '_poster_vue',
                                  return_value=(200, {'id': 5, 'status': 'DRAFT'})) as post, \
                mock.patch.object(tool_api, '_result_gesture', return_value=(None, {})) as gesture:
            out = creator(user, work_audio='users/1/a.wav', work_result='users/1/r.txt')
        self.assertNotIn('error', out, out)
        posted = post.call_args.args[4]
        self.assertIn('work_audio__designated', posted)
        self.assertNotIn('work_result__designated', posted, 'a result port never goes to the deposit')
        self.assertTrue(gesture.called, 'the result port is laid by the card gesture')
        self.assertEqual((user, 'transcriber', 5, 'work_result', 'users/1/r.txt'),
                         gesture.call_args.args)


class ATextPortThatTakesAFileTest(TestCase):
    """A TEXT port that also takes a FILE (its token declares an `accept` : `work_text`, the content,
    typed or as a document) — the rule agreed with the session of the input table (2026-11-26,
    `INPUT_MODEL_MATCHING §6.13`) : an http(s) address is downloaded then posted as a file, a path
    that passes the designation guards is posted as a file, anything else is text. Never a library
    asset by NAME : a typed sentence could match the name of a document."""

    PORTS = {'inputs': [{'id': 'work_text', 'group': 'travail', 'types': ['prompt', 'document'],
                         'multi': False}]}

    def _post(self, value, ports=None):
        from unittest import mock
        from django.contrib.auth import get_user_model
        from wama.common.utils.media_paths import InputRefused
        user = get_user_model().objects.create_user(f'text_port_{abs(hash(value))}', password='x')
        with mock.patch('wama.common.app_registry.studio_node_ports',
                        return_value=ports or self.PORTS):
            creator = tool_api._card_creator('synthesizer')

        def designation(path, _user):
            if path.startswith('users/'):
                return path
            raise InputRefused(f'Fichier introuvable : {path}')

        with mock.patch.object(tool_api, '_refus_app', return_value=None), \
                mock.patch('wama.common.manifests.codegen.urls_gen.served_route', return_value='upload'), \
                mock.patch('wama.common.utils.media_paths.check_designation', side_effect=designation), \
                mock.patch('wama.common.utils.media_paths.designated_file',
                           side_effect=lambda p, u: f'/m/{p}'), \
                mock.patch('wama.common.app_registry.port_takes', return_value=True), \
                mock.patch('wama.media_library.services.resolve_visible_asset',
                           side_effect=AssertionError('no asset by name on a text port')), \
                mock.patch.object(tool_api, '_local_input', return_value='users/1/temp/dl.txt'), \
                mock.patch.object(tool_api, '_poster_vue',
                                  return_value=(200, {'id': 5, 'status': 'PENDING'})) as post:
            out = creator(user, work_text=value)
        self.assertNotIn('error', out, out)
        return post.call_args.args[4]

    def test_a_sentence_is_text(self):
        self.assertEqual({'work_text': 'Bonjour à tous.'}, self._post('Bonjour à tous.'))

    def test_a_readable_path_is_a_file(self):
        self.assertEqual({'work_text__designated': ['users/1/temp/brief.txt']},
                         self._post('users/1/temp/brief.txt'))

    def test_an_address_is_downloaded_then_a_file(self):
        self.assertEqual({'work_text__designated': ['users/1/temp/dl.txt']},
                         self._post('https://example.org/brief.txt'))

    def test_a_name_that_matches_nothing_is_text_never_an_asset(self):
        self.assertEqual({'work_text': 'Discours du jeudi'}, self._post('Discours du jeudi'))

    def test_on_a_port_the_app_takes_by_typing_only_a_path_stays_text(self):
        """2026-11-29 : an app that lists no format of the content's nature (the avatarizer's text
        to say) takes it by typing only — its port has the text type alone
        (`app_registry.typed_only`). A value given there is always text, even a readable path."""
        typed = {'inputs': [{'id': 'work_text', 'group': 'travail', 'types': ['prompt'],
                             'multi': False}]}
        self.assertEqual({'work_text': 'users/1/temp/brief.txt'},
                         self._post('users/1/temp/brief.txt', ports=typed))


class ATextThatNamesARefusedFileIsRefusedTest(TestCase):
    """A value that names an EXISTING file this account may not receive (another account's, outside
    the media) is turned down with its reason, as on a file port — fallen back to text, a card was
    born with the path as its content (found by the session of the input table, 2026-11-26). A
    value that names no file stays text."""

    def test_an_existing_file_refused_by_the_guards_stops_the_call(self):
        from unittest import mock
        from django.contrib.auth import get_user_model
        from wama.common.utils.media_paths import InputRefused
        user = get_user_model().objects.create_user('text_port_theirs', password='x')
        with mock.patch('wama.common.app_registry.studio_node_ports',
                        return_value=ATextPortThatTakesAFileTest.PORTS):
            creator = tool_api._card_creator('synthesizer')
        with mock.patch.object(tool_api, '_refus_app', return_value=None), \
                mock.patch('wama.common.utils.media_paths.check_designation',
                           side_effect=InputRefused('Fichier non accessible : private.txt')), \
                mock.patch.object(tool_api, '_names_an_existing_file', return_value=True), \
                mock.patch.object(tool_api, '_poster_vue') as post:
            out = creator(user, work_text='users/9/synthesizer/input/private.txt')
        self.assertIn('non accessible', out.get('error', ''), out)
        post.assert_not_called()

    def test_what_names_an_existing_file(self):
        import shutil
        import tempfile
        from pathlib import Path
        from django.test import override_settings
        root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, root, True)
        (Path(root) / 'users' / '9').mkdir(parents=True)
        (Path(root) / 'users' / '9' / 'a.txt').write_text('x')
        with override_settings(MEDIA_ROOT=root):
            self.assertTrue(tool_api._names_an_existing_file('users/9/a.txt'))
            self.assertTrue(tool_api._names_an_existing_file('mounts/3/b.txt'), 'a mount path form')
            self.assertFalse(tool_api._names_an_existing_file('users'), 'a folder, a typed word')
            self.assertFalse(tool_api._names_an_existing_file('Bonjour à tous'))
            self.assertFalse(tool_api._names_an_existing_file('users/9/missing.txt'))
