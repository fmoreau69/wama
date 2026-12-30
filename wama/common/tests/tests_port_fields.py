"""WHERE THE VALUE OF A PORT IS KEPT — one reader, `common/utils/port_fields` (2026-11-24).

Fabien : « une façon universelle, parfaitement alignée et pérenne » for the column of a port. Six
places copied the link port → field each for itself (the ingest target, the panel's spec, the lot
lines' `_LINE_FIELDS` / `COVER_FIELDS`, page JS, the extractor's « first FileField », the preview's
`file_field`) and three ports a card offers had none. The contract :
every port a card offers has the field that keeps its value, read by ONE reader ; a field the
element model lists exists ; the copies that remain say what the reader says.

The ports come from the models' capabilities : the test reads them in the VERSIONED corpus
(`manifests/models/`), the catalogue the base is projected from — the test base has none.
"""
import json
from collections import defaultdict
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.test import SimpleTestCase, TestCase

#: (app, port) whose value no field keeps, with the reason — a list that can only shrink.
#: Emptied 2026-11-24 : the anonymizer's instruction is carried by its setting
#: (`ports_carried_elsewhere`), and a twin's catalogue entry is a copy of its source's
#: (`sandbox.py`, `copy.deepcopy(app_catalog[src])`), so `anonymizer_01` carries it too.
GAPS = {}
#: Twins whose `ready()` does not register the listing yet : it is projected by the extractor
#: (`inspector.port_fields`) and replayed by `apps_gen` in the twin's generated `apps.py` — every
#: twin's `apps.py` is generated, half of their `models.py` are copies (measured 2026-11-24). Can
#: only shrink.
#: Emptied 2026-11-24 : `anonymizer_01` regenerated (`app_sandbox substitute anonymizer_01 apps`)
#: once its source's new fields were committed.
TWINS_AWAITING_PROJECTION = set()
#: (app, field) a panel or a preview names that is the value of no port — with the reason. Can only
#: shrink.
NOT_A_PORT = {
    ('imager_01', 'prompt_file'): 'its source retired it on 2026-12-16 (REMOVAL_LEDGER R305) ; the twin '
                                  'loses it at its regeneration (`models`), after the relaunch',
}
#: 2026-12-16 : the imager's own entry is gone with its field (Fabien's decision, R305).
#: Settled 2026-12-01 : `translator_01`'s `source_document` is the value of its port `work_text`
#: (`inspector.port_fields` of its draft) ; the homonym column `work_file` is gone.


def _corpus_capabilities() -> dict:
    """`{source app: [capabilities]}` of the versioned model manifests."""
    found = defaultdict(list)
    for path in (Path(settings.BASE_DIR) / 'manifests' / 'models').glob('*.json'):
        body = json.loads(path.read_text(encoding='utf-8')).get('body') or {}
        source = (body.get('identity') or {}).get('source')
        if source and isinstance(body.get('capabilities'), dict):
            found[source].append(body['capabilities'])
    return found


class _CardPorts:
    """Each (app, domain, element model, ports its card offers) of the catalogue."""

    @classmethod
    def rows(cls):
        from wama.common import app_registry
        from wama.common.utils import app_modes
        from wama.common.utils.detail_registry import DetailRegistry
        corpus = _corpus_capabilities()
        with mock.patch.object(app_registry, 'app_model_capabilities',
                               lambda app_id: list(corpus.get(app_id, []))):
            for app in sorted(app_registry.APP_CATALOG):
                carried = app_registry.app_ports_carried_elsewhere(app)
                domains = [d.get('id') for d in app_modes.get_domains(app)] or [None]
                for domain in domains:
                    surface = (app_modes.domain_surface(app, domain) if domain else '') or app
                    model = (DetailRegistry.get(surface) or DetailRegistry.get(app) or {}).get('model')
                    if model is None:
                        continue
                    ports = (app_registry.studio_node_ports(app) or {}).get('inputs') or []
                    if domain:
                        ports = app_registry.ports_for_domain(app, domain, ports)
                    yield app, domain, model, [p for p in ports if p.get('id') not in carried], carried


class APortThePipelineWritesCanComeFromItsInputsTest(SimpleTestCase):
    """2026-12-16 (Fabien : « on dépose soit un audio, soit un texte, jamais les 2 ») : a REQUIRED
    port whose field a process of the app's pipeline writes (`ProcessSpec.outputs`) is exchangeable
    with that process's inputs in the card's obligation (`entry_form` needs) — the avatarizer's Voice
    writes the audio its Animation requires, from the text. The obligation said « audio required »,
    the text alternative was hand-written in the page.

    Read on BOTH surfaces : the Studio's form (`studio_node_ports`) and the CARD's
    (`input_slots(...).entry`, what `data-wama-needs` carries) — the card re-reads `one_of` on the
    models' union, and a rule set on the Studio's form only left it « audio required » (seen the
    day it was written, by a fresh-context review)."""

    def test_a_required_port_a_process_writes_shares_its_need_with_the_process_inputs(self):
        from wama.common.app_registry import entry_form
        from wama.common.services.process_pipeline import app_pipeline
        from wama.common.templatetags.wama_actions import input_slots
        from wama.common.utils.port_fields import port_field
        measured = 0
        for app, domain, model, ports, _carried in _CardPorts.rows():
            pipeline = app_pipeline(app)
            if pipeline is None:
                continue
            ids = {p['id'] for p in ports}
            surfaces = {'studio': entry_form(ports)['needs'],
                        'card': input_slots(app, domain).entry['needs']}
            for port in ports:
                if not port.get('required'):
                    continue
                for source in (pipeline.producing_inputs(port_field(model, port['id'])) & ids) - {port['id']}:
                    measured += 1
                    for surface, needs in surfaces.items():
                        with self.subTest(app=app, domain=domain, port=port['id'], source=source,
                                          surface=surface):
                            self.assertTrue(any({port['id'], source} <= set(group)
                                                for group in needs), needs)
        self.assertGreater(measured, 0, 'no pipeline produces a required port : the guard read nothing')


class EveryPortOfACardHasItsFieldTest(SimpleTestCase):

    def test_every_port_a_card_offers_has_the_field_that_keeps_its_value(self):
        from wama.common.utils.port_fields import canonical_port, port_field, table_ports
        missing, seen, resolved_twins = [], 0, set()
        unresolved_twins = set()
        for app, domain, model, ports, _carried in _CardPorts.rows():
            for port in ports:
                seen += 1
                pid = port['id']
                # Kept by a column, or DECLARED to live in the common inputs table (`table=`) —
                # under its name, or under the name it was renamed to (`aliases`).
                if (port_field(model, pid) or canonical_port(model, pid) in table_ports(model)
                        or (app, pid) in GAPS):
                    continue
                if app in TWINS_AWAITING_PROJECTION:
                    unresolved_twins.add(app)
                    continue
                missing.append(f'{app}/{domain}: {pid} ({model.__name__})')
        # The real apps alone offer about twenty ports (twins are not versioned : a fresh clone has
        # none) — the threshold only proves the catalogue is read.
        self.assertGreater(seen, 10, 'the ports of the catalogue are read')
        self.assertEqual([], missing, 'a port whose value no field keeps : list it on the element '
                                      'app (`register_port_fields` in its ready()), or name the column after the port')
        # Twins are not versioned (`.gitignore`, `wama/*_NN/`) : only a twin PRESENT is judged.
        from wama.common.app_registry import APP_CATALOG
        self.assertEqual(set(), (TWINS_AWAITING_PROJECTION & set(APP_CATALOG)) - unresolved_twins,
                         'these twins carry the listing now : remove them from the exemption')

    def test_an_exemption_is_still_needed(self):
        from wama.common.utils.port_fields import canonical_port, port_field, table_ports
        from wama.common.app_registry import APP_CATALOG
        needed = set()
        for app, _domain, model, ports, _carried in _CardPorts.rows():
            needed |= {(app, p['id']) for p in ports
                       if not port_field(model, p['id'])
                       and canonical_port(model, p['id']) not in table_ports(model)}
        present = {gap for gap in GAPS if gap[0] in APP_CATALOG}   # a twin may be absent (not versioned)
        self.assertEqual(set(), present - needed, 'these gaps are closed : remove them')


class TheListingNamesRealFieldsTest(SimpleTestCase):

    def test_no_listed_port_or_field_is_a_phantom(self):
        from django.apps import apps
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import port_field_map
        wrong, listed = [], 0
        for model in apps.get_models():
            mapping = port_field_map(model)
            names = {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}
            for port, field in mapping.items():
                listed += 1
                # `work` : the generic work port of an app no model declares inputs for.
                if port not in INPUT_TYPES and port != 'work':
                    wrong.append(f'{model._meta.label}: port « {port} » is no input token')
                if field not in names:
                    wrong.append(f'{model._meta.label}: « {field} » is no field of the model')
        # The ports DECLARED in the common inputs table, and the old column a port left (`legacy`).
        from wama.common.utils.port_fields import registered_legacy, registered_table
        for label, ports in registered_table().items():
            model = apps.get_model(label)
            names = {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}
            for port in ports:
                if port not in INPUT_TYPES:
                    wrong.append(f'{label}: table port « {port} » is no input token')
                if port_field_map(model).get(port):
                    wrong.append(f'{label}: « {port} » is listed in a column AND in the table')
                # The DECLARED old column (raw : `legacy_field` hides a phantom by design).
                old = (registered_legacy().get(label) or {}).get(port)
                if old and old not in names:
                    wrong.append(f'{label}: legacy « {old} » of « {port} » is no field of the model')
        # The OLD NAMES of a renamed port (`aliases`, 2026-11-26) : both are input tokens, and the
        # port they name is KEPT — listed in a column, or in the common table (the avatarizer's
        # text to say, 2026-11-29) ; an alias reads that port's value, never a column of its own.
        from wama.common.utils.port_fields import registered_aliases, table_ports
        for label, aliases in registered_aliases().items():
            model = apps.get_model(label)
            for old, port in aliases.items():
                if old not in INPUT_TYPES or port not in INPUT_TYPES:
                    wrong.append(f'{label}: alias « {old} » → « {port} » names no input token')
                if not port_field_map(model).get(port) and port not in table_ports(model):
                    wrong.append(f'{label}: alias « {old} » names « {port} », a port nothing keeps')
                if port_field_map(model).get(old):
                    wrong.append(f'{label}: « {old} » is listed in a column AND as an alias')
        # The declared CACHE of a content (`caches`, 2026-12-01) : a text content token that the model
        # keeps, and a field of the model.
        from wama.common.app_registry import is_content_token
        from wama.common.utils.port_fields import registered_caches
        for label, caches in registered_caches().items():
            model = apps.get_model(label)
            names = {f.name for f in model._meta.get_fields() if getattr(f, 'concrete', False)}
            for port, field in caches.items():
                if not is_content_token(port):
                    wrong.append(f'{label}: cache of « {port} », which is no text content token')
                if not port_field_map(model).get(port) and port not in table_ports(model):
                    wrong.append(f'{label}: cache of « {port} », a port nothing keeps')
                if field not in names:
                    wrong.append(f'{label}: cache « {field} » is no field of the model')
        self.assertGreater(listed, 10)
        self.assertEqual([], wrong)

    def test_a_renamed_port_is_read_under_its_old_name(self):
        """`aliases` (2026-11-26) : while the catalogue still says the old name, the same column
        answers it — the field, and the value (no sharing, no choice by nature). No app declares
        one since 2026-11-28 (the synthesizer's `work_file` → `work_text` is retired, its catalogue
        and corpus say the new name) : the rule is judged on a declaration POSED here — the first
        listed port that has a column of its own —, and on every real one a rename brings."""
        from django.apps import apps
        from wama.common.utils import port_fields
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import port_field, port_value, ports_sharing
        posed_on, kept = next(
            (label, port) for label, mapping in sorted(port_fields.registered().items())
            for port in mapping
            if port_field(apps.get_model(label), port)
            and len(ports_sharing(apps.get_model(label), port_field(apps.get_model(label), port))) == 1)
        taken = ({f.name for f in apps.get_model(posed_on)._meta.get_fields()}
                 | set(port_fields.registered()[posed_on]))
        former = next(token for token in sorted(INPUT_TYPES) if token not in taken)
        self.assertEqual('', port_field(apps.get_model(posed_on), former),
                         'outside a declaration, the former name reads nothing')
        checked = 0
        with mock.patch.dict(port_fields._ALIASES, {posed_on: {former: kept}}):
            self.assertEqual({former: kept}, port_fields.registered_aliases()[posed_on])
            for label, aliases in port_fields.registered_aliases().items():
                model = apps.get_model(label)
                for old, port in aliases.items():
                    field = port_field(model, port)
                    self.assertEqual(field, port_field(model, old))
                    if not field:
                        continue      # a port of the common table : judged with the table, below
                    element = model()
                    setattr(element, field, 'users/1/texte.docx')
                    self.assertEqual(str(port_value(element, port)), str(port_value(element, old)))
                    self.assertTrue(port_value(element, old))
                    checked += 1
        self.assertGreater(checked, 0)

class TheCopiesThatRemainAgreeTest(SimpleTestCase):
    """Until each copy reads the reader, it must say what the reader says."""

    def test_the_lot_lines_the_ingest_and_the_panel_name_the_field_of_the_reader(self):
        import importlib
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.port_fields import port_field
        disagree, compared = [], 0
        for app, _domain, model, ports, carried in _CardPorts.rows():
            if app in TWINS_AWAITING_PROJECTION:
                continue
            try:
                # A twin's COPIED views may still carry the lot lines' table : it must agree.
                views = importlib.import_module(f'wama.{app}.views')
            except ImportError:
                views = None
            if views is not None and DetailRegistry.get(app) and DetailRegistry.get(app).get('model') is model:
                for name in ('_LINE_FIELDS', 'COVER_FIELDS'):
                    for port, field in (getattr(views, name, None) or {}).items():
                        compared += 1
                        if port_field(model, port) != field:
                            disagree.append(f'{app}.views.{name}: {port} → {field}, '
                                            f'reader → {port_field(model, port) or "∅"}')
            all_ports = [p['id'] for p in ports] + list(carried)
            fields = {port_field(model, p) for p in all_ports} - {''}
            target = (getattr(model, 'WAMA_INGEST', None) or {}).get('target')
            if target:
                compared += 1
                if target not in fields:
                    disagree.append(f'{model._meta.label}.WAMA_INGEST target « {target} » is the '
                                    f'value of no port ({sorted(fields)})')
            text = ((DetailRegistry.get(app) or {}).get('spec') or {}).get('source_text')
            if isinstance(text, str) and 'prompt' in all_ports:
                if (DetailRegistry.get(app) or {}).get('model') is model:
                    compared += 1
                    # A typed CONTENT (or the old name of one : the avatarizer's `prompt`,
                    # renamed `work_text` on 2026-11-29) keeps a document, not a text column : the
                    # panel names its CACHE, which must be a text column of the element.
                    from wama.common.utils.port_fields import (canonical_port, typed_content_cache,
                                                               typed_content_port)
                    expected = (typed_content_cache(model)
                                if canonical_port(model, 'prompt') == typed_content_port(model)
                                else port_field(model, 'prompt'))
                    if expected != text:
                        disagree.append(f'{app} panel source_text « {text} », reader → '
                                        f'{expected or "∅"}')
            # The panel's INPUT files (`source_file`) are a display CHOICE (an order), not a copy of
            # the link : each still names the field of a port of this element — a port of the card,
            # or one the app lists (a port opened by the models its select offers, `options_ports`,
            # is not in the versioned corpus). ⚠ The preview's `file_field` is NOT checked : it may
            # show the RESULT (writer_01, translator_01 : `output_file`, measured 2026-11-24).
            from wama.common.utils import app_modes
            from wama.common.utils.port_fields import port_field_map
            surface = (app_modes.domain_surface(app, _domain) if _domain else '') or app
            if (DetailRegistry.get(surface) or {}).get('model') is not model:
                continue
            spec = (DetailRegistry.get(surface) or {}).get('spec') or {}
            shown = spec.get('source_file')
            shown = [shown] if isinstance(shown, str) else [f for f in shown or [] if isinstance(f, str)]
            listed = set(port_field_map(model).values())
            from wama.common.utils.port_fields import table_ports
            for field in shown:
                compared += 1
                # A field of a port, or a PORT that lives in the common inputs table (by its name).
                if (field not in fields | listed | set(table_ports(model))
                        and (app, field) not in NOT_A_PORT):
                    disagree.append(f'{surface} panel source_file « {field} » is the field of no '
                                    f'port ({sorted(fields | listed)})')
        self.assertGreater(compared, 10)
        self.assertEqual([], disagree)


class TheListingTravelsThroughTheManifestTest(SimpleTestCase):
    """Schema-driven to the twin : the listing of an app is a facet of its manifest
    (`inspector.port_fields`), which the generator replays in the `ready()` it writes — the file
    every twin has generated (`apps.py`), whatever its `models.py`."""

    DRAFT = Path(settings.BASE_DIR) / 'manifests' / 'app_drafts' / 'writer.json'

    def _manifest(self, mapping, model=None):
        manifest = json.loads(self.DRAFT.read_text(encoding='utf-8'))
        item = manifest['body']['processing']['item_model']
        manifest['body'].setdefault('inspector', {})['port_fields'] = {model or item: mapping}
        return manifest, item

    def test_every_listing_goes_to_the_manifest_of_its_app(self):
        from django.apps import apps
        from wama.common.manifests.builtin.app import _inspector
        from wama.common.utils.port_fields import registered
        seen = 0
        for label, mapping in registered().items():
            app, model = label.split('.')[0], apps.get_model(label).__name__
            with self.subTest(model=label):
                # An app that lists only ports of the common table maps no column (the Writer).
                self.assertEqual(mapping, (_inspector(app).get('port_fields') or {}).get(model) or {})
                seen += 1
        self.assertGreater(seen, 5)
        self.assertNotIn('port_fields', _inspector('no_such_app'))

    def test_the_generator_replays_it_in_the_ready_of_the_app(self):
        import ast
        from wama.common.manifests.codegen.apps_gen import render_apps
        mapping = {'work_image': 'avatar_upload', 'work_object3d': 'avatar_upload'}
        manifest, item = self._manifest(mapping)
        source, reason = render_apps(manifest)
        self.assertIsNotNone(source, reason)
        calls = [n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
                 and getattr(n.func, 'id', '') == 'register_port_fields']
        self.assertEqual(1, len(calls))
        self.assertEqual(item, calls[0].args[0].id)
        self.assertEqual(mapping, ast.literal_eval(calls[0].args[1]), 'literals only')
        draft = json.loads(self.DRAFT.read_text(encoding='utf-8'))
        (draft['body'].get('inspector') or {}).pop('port_table', None)
        plain, _reason = render_apps(draft)
        self.assertNotIn('register_port_fields', plain, 'nothing for an app that lists nothing')
        stranger, why = render_apps(self._manifest(mapping, model='Stranger')[0])
        self.assertIsNone(stranger)
        self.assertIn('inspector.port_fields', why)

    def test_the_declared_cache_of_a_content_travels_too(self):
        """`caches=` (2026-12-01, the composer's lyrics beside its description) : extracted from
        the app's declaration (`inspector.port_caches`) and replayed by the generator."""
        import ast
        from django.apps import apps
        from wama.common.manifests.builtin.app import _inspector
        from wama.common.manifests.codegen.apps_gen import render_apps
        from wama.common.utils.port_fields import registered_caches
        declared = registered_caches()
        self.assertTrue(declared, 'an app declares the cache of its content (the composer)')
        for label, caches in declared.items():
            app, model = label.split('.')[0], apps.get_model(label).__name__
            self.assertEqual(caches, (_inspector(app).get('port_caches') or {}).get(model))
        manifest, item = self._manifest({})
        manifest['body']['inspector']['port_table'] = {item: ['work_text']}
        manifest['body']['inspector']['port_caches'] = {item: {'work_text': 'prompt'}}
        source, reason = render_apps(manifest)
        self.assertIsNotNone(source, reason)
        call = next(n for n in ast.walk(ast.parse(source)) if isinstance(n, ast.Call)
                    and getattr(n.func, 'id', '') == 'register_port_fields')
        self.assertEqual({'work_text': 'prompt'},
                         ast.literal_eval(next(k.value for k in call.keywords if k.arg == 'caches')))

    def test_the_input_column_of_a_twin_is_the_field_of_a_port(self):
        """The extractor named the twin's input column after the FIRST FileField : the imager's
        `prompt_file`, the former lot-file field, where its twin then put the working image. It is
        now the field of the card's main work port, read by the reader (2026-11-24)."""
        from wama.common import app_registry
        from wama.common.manifests.builtin.app import _model_spec
        from wama.common.utils.port_fields import port_field
        corpus = _corpus_capabilities()
        checked = 0
        with mock.patch.object(app_registry, 'app_model_capabilities',
                               lambda app_id: list(corpus.get(app_id, []))):
            for app, _domain, model, ports, _carried in _CardPorts.rows():
                entry = app_registry.APP_CATALOG.get(app) or {}
                if entry.get('generated_from') or entry.get('sandbox'):
                    continue
                files = {f.name for f in model._meta.fields if f.get_internal_type() == 'FileField'}
                port_files = {port_field(model, p['id']) for p in ports} & files
                if not port_files:
                    continue
                spec = _model_spec(app) or {}
                if (spec.get('item') or {}).get('name') != model.__name__:
                    continue          # the element of another surface : its own spec
                with self.subTest(app=app):
                    self.assertIn(spec['item'].get('input_field'), port_files)
                checked += 1
        self.assertGreater(checked, 5)

    def test_a_value_that_would_leave_its_place_in_the_code_is_turned_down(self):
        from wama.common.manifests.codegen.source_safety import source_safety_errors
        self.assertEqual([], source_safety_errors(
            {'inspector': {'port_fields': {'Item': {'work_file': 'input_file'}}}}))
        hostile = "x'); import os  #"
        for facet in ({'Item': {'work_file': hostile}}, {'Item': {hostile: 'input_file'}},
                      {hostile: {'work_file': 'input_file'}}):
            with self.subTest(facet=facet):
                self.assertTrue(source_safety_errors({'inspector': {'port_fields': facet}}))


class AGeneratedCopyKeepsWhatTheUserGaveTest(TestCase):
    """`ROUTE §10.6`, layer 2, point 4.6 : the generator counted as OUTPUTS the inputs kept in a
    field with an inherited name — a twin's ⧉ emptied the voice, the score or the avatar the user had
    given (measured on synthesizer_01, composer_01, avatarizer_01, 2026-11-24). The views it renders
    from an app's manifest never clear the field of a port."""

    def test_the_views_generated_for_an_app_never_clear_the_field_of_a_port(self):
        import re
        from wama.common.app_registry import APP_CATALOG
        from wama.common.management.commands.app_sandbox import render_payload
        from wama.common.manifests.codegen.views_gen import render_views
        from wama.common.manifests.ingest import extract
        from wama.common.utils.port_fields import registered
        checked = 0
        for label, mapping in sorted(registered().items()):
            app = label.split('.')[0]
            entry = APP_CATALOG.get(app) or {}
            if entry.get('generated_from') or entry.get('sandbox'):
                continue
            source, _reason = render_views(render_payload(extract('app', app), 'views', False))
            if not source:
                continue
            cleared = {field for group in re.findall(r"output_fields=\[([^\]]*)\]", source)
                       for field in re.findall(r"'(\w+)'", group)}
            with self.subTest(app=app):
                self.assertEqual(set(), cleared & set(mapping.values()),
                                 'a copy would clear a file the user gave')
            checked += 1
        self.assertGreater(checked, 3)

    def test_the_text_typed_on_the_generated_add_view_goes_to_the_field_of_its_port(self):
        """The add view generated for a twin wrote the typed text to no field when the app keeps
        its text port in a column of another name (`text_content`) : « Rien à ajouter » for
        avatarizer_01 and synthesizer_01, the reds that started the reader (2026-11-23). The text
        goes to the column of the port the card TYPES in (`principal_text_port` : the instruction,
        else the text content) ; a content kept in a FILE column (the synthesizer's `.txt`,
        2026-11-26) goes to the field the panel's spec declares for the text of the entry
        (`source_text`) — where the Studio puts a linked text too (`graph_flow`)."""
        from django.apps import apps
        from wama.common.app_registry import APP_CATALOG, principal_text_port
        from wama.common.management.commands.app_sandbox import render_payload
        from wama.common.manifests.codegen.views_gen import _donnees
        from wama.common.manifests.ingest import extract
        from wama.common.utils.port_fields import (canonical_port, port_field, registered,
                                                   typed_content_cache, typed_content_port)
        checked = 0
        for label in sorted(registered()):
            app = label.split('.')[0]
            entry = APP_CATALOG.get(app) or {}
            if entry.get('generated_from') or entry.get('sandbox'):
                continue
            manifest = extract('app', app)
            body = (manifest or {}).get('body') or {}
            typed = principal_text_port((body.get('ports') or {}).get('inputs') or [])
            model = apps.get_model(label)
            # A typed CONTENT has no text column of its own — its value is a document, in a file
            # column (the synthesizer) or in the common table (the avatarizer, 2026-11-29) : the
            # typed text goes to its cache.
            content = bool(typed) and canonical_port(model, typed) == typed_content_port(model)
            column = (typed_content_cache(model) if content
                      else (port_field(model, typed) if typed else ''))
            if not column or column == typed:
                continue        # no typed text, or a column named after its port
            d = _donnees(render_payload(manifest, 'views', False))
            if d.get('_raison') or not d['entry'].get('adds'):
                continue
            with self.subTest(app=app):
                self.assertTrue(column)
                self.assertEqual(column, d['entry']['prompt_field'])
            checked += 1
        self.assertGreater(checked, 0, 'an app keeps its typed text in a column of another name')

class AFieldSharedByTwoPortsTest(SimpleTestCase):
    """A field that keeps two ports (one avatar : a photo OR a 3D object) gives each port the file
    of ITS nature — read by the translation the model draw already uses. A listed column
    (`port_value`) and the OLD column of ports that left for the table (`legacy`, read as a
    fallback until the relaunch migration copies it — the avatarizer's avatar, 2026-11-25) follow
    the same rule."""

    def test_each_port_gets_only_the_file_of_its_nature(self):
        from django.apps import apps
        from wama.common.app_registry import _CAT_OF
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import (_LEGACY, _label, port_field_map, port_files,
                                                   port_value, ports_sharing)
        extension = {}
        for ext, category in _CAT_OF.items():
            extension.setdefault(category, ext)
        checked = 0
        for model in apps.get_models():
            legacy = _LEGACY.get(_label(model)) or {}
            groups = [(field, ports_sharing(model, field), port_value)
                      for field in set(port_field_map(model).values())]
            groups += [(field, [p for p, f in legacy.items() if f == field],
                        lambda element, port: (port_files(element, port) or [None])[0])
                       for field in set(legacy.values())]
            for field, sharing, read in groups:
                if len(sharing) < 2:
                    continue
                for port in sharing:
                    nature = (INPUT_TYPES.get(port) or {}).get('accept')
                    if not nature or nature not in extension:
                        continue
                    element = model(**{field: f'input/sample.{extension[nature]}'})
                    got = {p: bool(read(element, p)) for p in sharing}
                    self.assertEqual({p: p == port for p in sharing}, got,
                                     f'{model._meta.label}.{field} holding a {nature} file')
                    checked += 1
        self.assertGreater(checked, 1, 'a shared field exists today (the avatar) and is read')


class _CardWithAPortWithoutColumn:
    """A REAL element model of the catalogue and a file token of the vocabulary that no field of it
    keeps — chosen from the declarations, never named."""

    @staticmethod
    def pick():
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.port_fields import port_field
        for app in sorted(a for a, s in APP_CATALOG.items()
                          if not s.get('sandbox') and not s.get('generated_from')):
            model = (DetailRegistry.get(app) or {}).get('model')
            if model is None or not any(f.name == 'user' for f in model._meta.concrete_fields):
                continue
            for token, spec in sorted(INPUT_TYPES.items()):
                if spec.get('kind') == 'file' and not port_field(model, token):
                    return app, model, token
        raise AssertionError('no element model with a port without column')


class TheCommonTableKeepsAPortWithoutColumnTest(TestCase):
    """`ElementInput` (2026-11-25, `INPUT_MODEL_MATCHING §6.13`) : a port that no column keeps
    stores its files there, one rank per file — and every gesture of a card sees them : reading,
    replacing, removing (released, announced), duplicating, transferring, the files index."""

    def setUp(self):
        import shutil
        import tempfile
        from django.contrib.auth import get_user_model
        from django.test import override_settings
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.app, self.model, self.port = _CardWithAPortWithoutColumn.pick()
        self.user = get_user_model().objects.create_user('element_input_owner', password='x')
        from django.db.models.signals import post_save
        with mock.patch.object(post_save, 'send', return_value=[]):   # no ingest, no hook
            self.card = self.model.objects.create(user=self.user)

    def _received(self, name, content=b'witness'):
        from wama.common.utils.media_paths import app_media_dir, designate, get_app_media_path
        folder = get_app_media_path(self.app, self.user.id, 'input')
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(content)
        return designate(f"{app_media_dir(self.app, self.user.id, 'input')}/{name}", self.user,
                         self.app)

    @staticmethod
    def _names(files):
        return [f.name.rsplit('/', 1)[-1] for f in files]

    def test_n_files_are_n_ranks_and_the_reader_returns_them(self):
        from wama.common.utils.port_fields import (input_rows, port_files, port_value,
                                                   store_port_inputs)
        self.assertEqual(2, store_port_inputs(self.card, self.port,
                                              [self._received('a.bin'), self._received('b.bin')]))
        self.assertEqual([0, 1], [r.rank for r in input_rows(self.card, self.port)])
        self.assertEqual(['a.bin', 'b.bin'], self._names(port_files(self.card, self.port)))
        self.assertTrue(port_value(self.card, self.port).name.endswith('a.bin'))

    def test_a_renamed_port_of_the_table_is_stored_and_read_under_its_name(self):
        """`aliases` on a port the TABLE keeps (the avatarizer's text to say, `prompt` →
        `work_text`, 2026-11-29) : stored under the old name, the file lands on the port ; read
        under the old name, the port answers. Judged on an alias POSED here."""
        from wama.common.utils import port_fields
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import (input_rows, port_field, port_files, port_value,
                                                   store_port_inputs, table_ports)
        former = next(t for t in sorted(INPUT_TYPES)
                      if t != self.port and INPUT_TYPES[t].get('kind') == 'file'
                      and not port_field(self.model, t) and t not in table_ports(self.model))
        with mock.patch.dict(port_fields._ALIASES, {self.model._meta.label: {former: self.port}}):
            store_port_inputs(self.card, former, [self._received('renamed.bin')])
            self.assertEqual([self.port], [r.port for r in input_rows(self.card)])
            self.assertEqual(['renamed.bin'], self._names(port_files(self.card, former)))
            self.assertEqual(port_value(self.card, self.port).name,
                             port_value(self.card, former).name)
        self.assertEqual([], port_files(self.card, former), 'outside a declaration, nothing')

    def test_a_port_with_a_column_never_writes_to_the_table(self):
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import input_rows, port_field, store_port_inputs
        kept = next((t for t in sorted(INPUT_TYPES) if INPUT_TYPES[t].get('kind') == 'file'
                     and port_field(self.model, t)
                     and self.model._meta.get_field(port_field(self.model, t)).get_internal_type()
                     == 'FileField'), None)
        if kept is None:
            self.skipTest('this element model keeps no file port in a column')
        store_port_inputs(self.card, kept, [self._received('kept.bin')])
        self.card.refresh_from_db()
        self.assertTrue(getattr(self.card, port_field(self.model, kept)).name.endswith('kept.bin'))
        self.assertEqual([], input_rows(self.card), 'one truth per port : the column')

    def test_replacing_a_port_releases_the_former_file(self):
        from wama.common.models import ReleasedFile
        from wama.common.utils.port_fields import input_rows, store_port_inputs
        store_port_inputs(self.card, self.port, [self._received('old.bin')])
        store_port_inputs(self.card, self.port, [self._received('new.bin')])
        self.assertEqual(['new.bin'], self._names(r.file for r in input_rows(self.card)))
        self.assertTrue(ReleasedFile.objects.filter(user=self.user, path__endswith='old.bin').exists())

    def test_removing_the_card_releases_its_files_and_forgets_its_rows(self):
        from wama.common.models import ElementInput, ReleasedFile
        from wama.common.services.released_files import freed_by
        from wama.common.utils.port_fields import store_port_inputs
        from wama.common.utils.queue_duplication import release_card_files
        store_port_inputs(self.card, self.port, [self._received('gone.bin')])
        self.assertTrue(any(p.endswith('gone.bin') for p in freed_by([self.card])),
                        'the confirmation announces what the gesture frees')
        release_card_files(self.card)
        self.assertFalse(ElementInput.objects.filter(object_id=str(self.card.pk)).exists())
        self.assertTrue(ReleasedFile.objects.filter(user=self.user, path__endswith='gone.bin').exists())

    def test_the_retention_purge_takes_the_files_and_the_rows_of_the_card(self):
        """The purge deletes an expired card WITHOUT its removal gesture (`release_card_files`) :
        its rows and their files go with it, under the purge's own rule (owned, carried by no other
        row) — a file another card still holds stays."""
        import os
        from django.conf import settings
        from wama.common.models import ElementInput
        from wama.common.services.retention import purge_element
        from wama.common.utils.port_fields import input_rows, store_port_inputs
        from wama.common.utils.queue_duplication import duplicate_instance
        store_port_inputs(self.card, self.port, [self._received('expired.bin')])
        kept = duplicate_instance(self.card)                  # the same file, held by a copy
        path = os.path.join(settings.MEDIA_ROOT, input_rows(self.card)[0].file.name)
        purge_element(self.card)
        self.assertEqual(1, ElementInput.objects.filter(file__endswith='expired.bin').count())
        self.assertTrue(os.path.isfile(path), 'still held by the copy')
        purge_element(kept)
        self.assertFalse(ElementInput.objects.filter(file__endswith='expired.bin').exists())
        self.assertFalse(os.path.isfile(path), 'the last holder purged : the file goes')

    def test_the_nightly_harness_clears_the_cards_it_leaves_by_the_same_purge(self):
        """The gestures' harness (`ui_smoke`) clears the cards a scenario leaves : it used
        `QuerySet.delete()`, blind to the table — measured on 2026-11-29, 37 text rows and 24 avatar
        rows without their card. Through the common purge, no row is left, the card's own file goes,
        and a file it only DESIGNATED (the user's library) stays.

        2026-12-24 : the cards it clears are those of a TEST account alone. The ids it receives are « what
        was born during the scenario », taken over EVERY account : two cards a real user had asked for through
        Discord while a scenario ran in the same app were cleared with it, their tasks still queued. The owner
        of this test was any account until then."""
        import os
        from django.conf import settings
        from django.db.models.signals import post_save
        from wama.common.models import ElementInput
        from wama.common.services.ui_smoke import _born_since, _purge_created
        from wama.common.utils.media_paths import designate
        from wama.common.utils.port_fields import input_rows, store_port_inputs
        store_port_inputs(self.card, self.port, [self._received('left.bin')])
        owned = os.path.join(settings.MEDIA_ROOT, input_rows(self.card)[0].file.name)
        self.assertEqual(0, _purge_created(self.model, [self.card.pk]),
                         'born during the scenario under a real account : never the harness\'s to clear')
        self.assertTrue(self.model.objects.filter(pk=self.card.pk).exists() and os.path.isfile(owned))
        # The difference of ids itself (`_born_since`) : what a scenario COUNTS and clears. Two cleanups
        # still deleted the whole difference without `_purge_created` (fresh reviewer, 2026-12-24).
        self.assertEqual(set(), _born_since(self.model, []), 'a real account\'s card is not the scenario\'s')
        testers = mock.patch('wama.common.services.nightly_tests.TEST_USERNAMES', (self.user.username,))
        testers.start()
        self.addCleanup(testers.stop)
        self.assertEqual({self.card.pk}, _born_since(self.model, []))
        self.assertEqual(set(), _born_since(self.model, [self.card.pk]), 'known before the scenario : not born')
        library = f'users/{self.user.id}/media_library/assets/kept.bin'
        os.makedirs(os.path.dirname(os.path.join(settings.MEDIA_ROOT, library)), exist_ok=True)
        with open(os.path.join(settings.MEDIA_ROOT, library), 'wb') as handle:
            handle.write(b'designated')
        with mock.patch.object(post_save, 'send', return_value=[]):
            other = self.model.objects.create(user=self.user)
        store_port_inputs(other, self.port, [designate(library, self.user, self.app)])
        # The media a scenario's lot points at live as long as its cards (2026-12-27) : deleted at creation, they
        # left cards without a file, and 404s on every page of the test account.
        from wama.common.services import nightly_tests, ui_smoke
        source, = ui_smoke._source_resolvable(self.app, 1)[1]
        self.assertRegex(source.name, nightly_tests._MOTIF_TEMOIN, 'the sweep knows it, should the run be cut')
        ui_smoke._LOT_SOURCES.append(source)
        self.assertTrue(source.is_file())
        self.assertEqual(2, _purge_created(self.model, [self.card.pk, other.pk]))
        self.assertEqual((False, []), (source.exists(), ui_smoke._LOT_SOURCES))
        self.assertFalse(ElementInput.objects.filter(
            app=self.card._meta.app_label, object_id__in=[str(self.card.pk), str(other.pk)]).exists(),
            'no row is left without its card')
        self.assertFalse(os.path.isfile(owned), "the card's own file goes")
        self.assertTrue(os.path.isfile(os.path.join(settings.MEDIA_ROOT, library)),
                        "a file the card only designated is never the harness's to delete")

    def test_a_copy_carries_the_same_files_and_the_index_sees_both(self):
        from wama.common.utils.file_references import direct_references
        from wama.common.utils.port_fields import input_rows, store_port_inputs
        from wama.common.utils.queue_duplication import duplicate_instance
        store_port_inputs(self.card, self.port, [self._received('shared.bin')])
        copy = duplicate_instance(self.card)
        self.assertEqual([r.file.name for r in input_rows(self.card)],
                         [r.file.name for r in input_rows(copy)])
        refs = direct_references(input_rows(self.card)[0].file.name)
        self.assertEqual(2, len([r for r in refs if r['label'] == 'common.ElementInput']))

    def test_a_transferred_card_takes_its_files_to_its_new_owner(self):
        from django.contrib.auth import get_user_model
        from wama.common.services.card_transfer import _hand_over_inputs
        from wama.common.utils.media_paths import app_media_dir
        from wama.common.utils.port_fields import input_rows, store_port_inputs
        store_port_inputs(self.card, self.port, [self._received('mine.bin')])
        other = get_user_model().objects.create_user('element_input_heir', password='x')
        _hand_over_inputs(self.card, other)
        row = input_rows(self.card)[0]
        self.assertEqual(other.pk, row.user_id)
        self.assertTrue(row.file.name.startswith(app_media_dir(self.app, other.pk, '')),
                        row.file.name)

    # ── L'EMPLOI (2026-11-29, `ROUTE §10.7.14 ㉑`) : la ligne garde ce que la card FAIT du fichier ──

    MASK = {'gesture': 'mask', 'mark': 0, 'was': {'start': 0.0, 'end': 3.0}}
    SPLIT = {'gesture': 'split', 'mark': 1, 'was': {'start': 3.0, 'end': 7.0}, 'at': 5.0}

    def _column_port(self):
        """A port of this element model that a FILE column keeps, with a file stored on it."""
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import port_field, store_port_inputs
        kept = next((t for t in sorted(INPUT_TYPES) if INPUT_TYPES[t].get('kind') == 'file'
                     and port_field(self.model, t)
                     and self.model._meta.get_field(port_field(self.model, t)).get_internal_type()
                     == 'FileField'), None)
        if kept is None:
            self.skipTest('this element model keeps no file port in a column')
        store_port_inputs(self.card, kept, [self._received('kept.bin')])
        self.card.refresh_from_db()
        return kept

    def test_the_use_of_a_port_keeps_the_gestures_of_the_card_each_list_under_its_track(self):
        """Fabien, 2026-11-28 : the track belongs to the FILE, what a card does of it belongs to
        the USE of the file by that card — kept in the row of its port, each list of gestures
        under the NAME of its track (a file carries several)."""
        from wama.common.utils.port_fields import (input_rows, port_edits, port_files,
                                                   store_port_edits, store_port_inputs)
        self.assertEqual({}, port_edits(self.card, self.port))
        with self.assertRaises(ValueError):
            store_port_edits(self.card, self.port, 'cuts', [self.MASK])   # no file : no gesture
        store_port_inputs(self.card, self.port, [self._received('a.bin'), self._received('b.bin')])
        store_port_edits(self.card, self.port, 'cuts', [self.MASK])
        store_port_edits(self.card, self.port, 'parts', [self.MASK, self.SPLIT])
        store_port_edits(self.card, self.port, 'cuts', [self.SPLIT], rank=1)
        self.assertEqual({'cuts': [self.MASK], 'parts': [self.MASK, self.SPLIT]},
                         port_edits(self.card, self.port))
        self.assertEqual({'cuts': [self.SPLIT]}, port_edits(self.card, self.port, rank=1),
                         'each file of the port has its own use')
        self.assertEqual(['a.bin', 'b.bin'], self._names(port_files(self.card, self.port)))
        self.assertEqual({'parts': [self.MASK, self.SPLIT]},
                         store_port_edits(self.card, self.port, 'cuts', []))
        store_port_edits(self.card, self.port, 'parts', [])
        rows = input_rows(self.card, self.port)
        self.assertEqual([{}, {'file': rows[1].file.name, 'tracks': {'cuts': [self.SPLIT]}}],
                         [r.edits for r in rows], 'a row that keeps a file stays, emptied')

    def test_a_file_put_twice_is_there_twice_each_at_the_rank_of_its_row(self):
        """2026-12-30 : read without its double, a montage lost the shot shown again, and the next one lost its cut."""
        from wama.common.models import ElementInput
        from wama.common.services.process_runs import address
        from wama.common.utils.port_fields import card_inputs, input_rows, ranked_files, store_port_inputs
        store_port_inputs(self.card, self.port, [self._received('a.bin'), self._received('b.bin')])
        first, second = (row.file.name for row in input_rows(self.card, self.port))
        ElementInput.objects.create(**address(self.card), port=self.port, rank=2, file=first, user_id=self.card.user_id)
        with mock.patch('wama.common.utils.port_fields.table_ports', return_value=(self.port,)):
            self.assertEqual([(self.port, 0, first), (self.port, 1, second), (self.port, 2, first)],
                             [(port, rank, value.name) for port, rank, value in ranked_files(self.card)])
            self.assertEqual([first, second], [value.name for _port, value in card_inputs(self.card)])

    def test_a_port_kept_by_a_column_has_a_use_row_without_file_that_no_file_reader_sees(self):
        from wama.common.utils.port_fields import (input_rows, port_edits, port_field, port_files,
                                                   port_value, store_port_edits)
        kept = self._column_port()
        name = getattr(self.card, port_field(self.model, kept)).name
        store_port_edits(self.card, kept, 'cuts', [self.MASK])
        (row,) = input_rows(self.card, kept)
        self.assertEqual(('', {'file': name, 'tracks': {'cuts': [self.MASK]}}),
                         (row.file.name, row.edits))
        self.assertEqual([name], [f.name for f in port_files(self.card, kept)],
                         'the file stays read in its column')
        self.assertEqual(name, port_value(self.card, kept).name)
        self.assertEqual({'cuts': [self.MASK]}, port_edits(self.card, kept))
        store_port_edits(self.card, kept, 'cuts', [])
        self.assertEqual([], input_rows(self.card), 'the last gesture gone, so is the row')

    def test_gestures_made_on_a_file_do_not_outlive_it(self):
        from wama.common.utils.port_fields import (input_rows, port_edits, port_field,
                                                   store_port_edits, store_port_inputs)
        store_port_inputs(self.card, self.port, [self._received('old.bin')])
        store_port_edits(self.card, self.port, 'cuts', [self.MASK])
        store_port_inputs(self.card, self.port, [self._received('new.bin')])
        self.assertEqual({}, port_edits(self.card, self.port))
        kept = self._column_port()
        store_port_edits(self.card, kept, 'cuts', [self.MASK])
        # Replaced by the common gesture : the use row goes with the file it described …
        store_port_inputs(self.card, kept, [self._received('other.bin')])
        self.assertEqual([], input_rows(self.card, kept))
        # … and replaced by any other path (a view that assigns the column) : read as none.
        self.card.refresh_from_db()
        store_port_edits(self.card, kept, 'cuts', [self.MASK])
        field = port_field(self.model, kept)
        type(self.card).objects.filter(pk=self.card.pk).update(**{field: 'users/0/elsewhere.bin'})
        self.card.refresh_from_db()
        self.assertEqual({}, port_edits(self.card, kept))

    def test_a_renamed_file_keeps_its_gestures_and_undoing_still_finds_them(self):
        """2026-12-26: a file renamed in the file manager left the gestures under its former name — the
        cut read as none, and the next undo (`media_marks._adopt`) DELETED them from the history."""
        from types import SimpleNamespace

        from wama.common.services import card_history
        from wama.common.utils.file_references import repoint
        from wama.common.utils.media_marks import _adopt
        from wama.common.utils.port_fields import (input_rows, port_edits, port_field, store_port_edits,
                                                   store_port_inputs)
        store_port_inputs(self.card, self.port, [self._received('a.bin')])
        kept = self._column_port()
        for port, name in ((self.port, input_rows(self.card, self.port)[0].file.name),
                           (kept, getattr(self.card, port_field(self.model, kept)).name)):
            with self.subTest(port=port):
                store_port_edits(self.card, port, 'cuts', [self.MASK])
                card_history.record(self.card, f'{port}.cuts', {'edit': self.MASK, 'file': name},
                                    user=self.user)
                repoint(name, name.replace('.bin', ' renamed.bin'))
                self.card.refresh_from_db()
                self.assertEqual({'cuts': [self.MASK]}, port_edits(self.card, port), 'the cut still holds')
                self.assertEqual(0, _adopt(self.card, f'{port}.cuts', {'port': port, 'rank': 0},
                                           SimpleNamespace(key='cuts')))
                self.assertEqual([self.MASK], [g['edit'] for g in
                                               card_history.done(self.card, f'{port}.cuts')],
                                 'nothing left the history')

    def test_a_use_row_without_file_follows_the_card_through_its_gestures(self):
        """Copied with the card (its gestures with it), forgotten with it, never taken for a file :
        the removal, its announce, the purge and the transfer go on as before."""
        from django.contrib.auth import get_user_model
        from wama.common.models import ElementInput, ReleasedFile
        from wama.common.services.card_transfer import _hand_over_inputs
        from wama.common.services.released_files import freed_by
        from wama.common.services.retention import purge_element
        from wama.common.utils.port_fields import input_rows, port_edits, store_port_edits
        from wama.common.utils.queue_duplication import duplicate_instance, release_card_files
        kept = self._column_port()
        store_port_edits(self.card, kept, 'cuts', [self.MASK])
        copy = duplicate_instance(self.card)
        self.assertEqual({'cuts': [self.MASK]}, port_edits(copy, kept), 'a copy keeps the cut')
        store_port_edits(copy, kept, 'cuts', [self.MASK, self.SPLIT])
        self.assertEqual({'cuts': [self.MASK]}, port_edits(self.card, kept),
                         'two cards cut the same file each their own way')
        self.assertNotIn('', freed_by([self.card]))
        other = get_user_model().objects.create_user('use_row_heir', password='x')
        _hand_over_inputs(copy, other)
        self.assertEqual([other.pk], [r.user_id for r in input_rows(copy)])
        release_card_files(self.card)
        self.assertFalse(ElementInput.objects.filter(object_id=str(self.card.pk)).exists())
        self.assertFalse(ReleasedFile.objects.filter(path='').exists())
        purge_element(copy)
        self.assertFalse(ElementInput.objects.filter(object_id=str(copy.pk)).exists())

    def test_a_port_that_joins_the_table_brings_its_file_into_its_use_row(self):
        """The migration condition (the council, 2026-11-26) : the day a column moves to the table,
        its file enters the use row that already keeps its gestures. The former form of such a
        migration (« create the row when the port has none ») would have skipped it, and the file
        would have gone with the column."""
        from wama.common.models import ElementInput
        from wama.common.services.process_runs import address
        from wama.common.utils.media_paths import app_media_dir
        from wama.common.utils.port_fields import adopt_file, port_edits, port_files
        name = f"{app_media_dir(self.app, self.user.id, 'input')}/moved.bin"
        self._received('moved.bin')
        where = address(self.card)
        ElementInput.objects.create(**where, port=self.port, rank=0, user=self.user,
                                    edits={'file': name, 'tracks': {'cuts': [self.MASK]}})
        self.assertEqual([], port_files(self.card, self.port), 'a use row is not a file')
        self.assertTrue(ElementInput.objects.filter(**where, port=self.port).exists(),
                        'the former test of such a migration : it would have created nothing')
        self.assertTrue(adopt_file(ElementInput, where, self.port, name, user_id=self.user.pk,
                                   original_name='moved.bin'))
        self.assertEqual([name], [f.name for f in port_files(self.card, self.port)])
        self.assertEqual({'cuts': [self.MASK]}, port_edits(self.card, self.port),
                         'the gestures are still those of this file')
        self.assertEqual(1, ElementInput.objects.filter(**where, port=self.port).count())
        self.assertFalse(adopt_file(ElementInput, where, self.port, 'users/0/other.bin',
                                    user_id=self.user.pk), 'a port that holds a file keeps it')
        other = {**where, 'object_id': '0'}
        self.assertTrue(adopt_file(ElementInput, other, self.port, name, user_id=self.user.pk))
        self.assertEqual(name, ElementInput.objects.get(**other, port=self.port).file.name)

    def test_the_generated_add_view_stores_a_port_without_column_in_the_table(self):
        """A model that brings a new nature opens a port that no column keeps : the add view
        generated for a twin receives it and stores it in the table — no migration. Measured on the
        manifest of a REAL app (extracted, as `substitute` does) with such a port added."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.management.commands.app_sandbox import render_payload
        from wama.common.manifests.codegen.views_gen import _donnees, render_views
        from wama.common.manifests.ingest import extract
        for app in sorted(a for a, s in APP_CATALOG.items()
                          if not s.get('sandbox') and not s.get('generated_from')):
            manifest = render_payload(extract('app', app), 'views', False)
            # The add view of the ATTACH / MIXED form receives the secondary ports (a drop that
            # creates the element receives its work port only — a gap of its own, named in
            # `INPUT_MODEL_MATCHING §6.13`).
            if (not manifest or _donnees(manifest).get('_raison')
                    or not _donnees(manifest)['entry'].get('adds')):
                continue
            columns = _donnees(manifest)['champ_noms']
            token = next((t for t in ('reference_voice', 'reference_document', 'reference_file')
                          if t not in columns), None)
            manifest['body'].setdefault('ports', {}).setdefault('inputs', []).append(
                {'id': token, 'group': 'reference', 'types': ['audio']})
            if _donnees(manifest)['secondary_fields'].get(token) != '':
                continue
            source, _reason = render_views(manifest)
            if source:
                self.assertIn('store_received_ports(', source)
                return
        self.fail('no app manifest renders an add view with a port without column')


class APortLeavesItsColumnWithoutLosingAnythingTest(TestCase):
    """An app moves a port from its column to the table (`register_port_fields(…, legacy=)`, the
    avatarizer's avatar, 2026-11-25) : the code that reads the table is served BEFORE the relaunch
    plays the migration that copies the column — so the old column is read as a FALLBACK, emptied
    (its file released) when the port is written to the table, and every reader of declarations
    names the port where it named the column. Model and port chosen from the declarations."""

    def setUp(self):
        import shutil
        import tempfile
        from django.apps import apps
        from django.contrib.auth import get_user_model
        from django.db.models.signals import post_save
        from django.test import override_settings
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.port_fields import registered_legacy
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        legacy = {label: m for label, m in registered_legacy().items()      # a real app, not a twin
                  if not (APP_CATALOG.get(label.split('.')[0]) or {}).get('generated_from')
                  and not (APP_CATALOG.get(label.split('.')[0]) or {}).get('sandbox')}
        if not legacy:
            self.skipTest('no app has moved a port to the table yet')
        label, mapping = sorted(legacy.items())[0]
        self.model = apps.get_model(label)
        self.app = self.model._meta.app_label
        self.port, self.column = sorted(mapping.items())[0]
        self.user = get_user_model().objects.create_user('legacy_port_owner', password='x')
        with mock.patch.object(post_save, 'send', return_value=[]):
            self.card = self.model.objects.create(user=self.user)

    def _file(self, name):
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        folder = get_app_media_path(self.app, self.user.id, 'input')
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(b'witness')
        return f"{app_media_dir(self.app, self.user.id, 'input')}/{name}"

    def _extension(self):
        from wama.common.app_registry import _CAT_OF
        from wama.common.utils.app_modes import INPUT_TYPES
        nature = (INPUT_TYPES.get(self.port) or {}).get('accept')
        return next((ext for ext, cat in _CAT_OF.items() if cat == nature), 'bin')

    def test_the_old_column_is_read_until_the_card_has_a_row(self):
        from wama.common.utils.port_fields import port_field, port_files, port_value
        self.assertEqual('', port_field(self.model, self.port), 'the port has left its column')
        path = self._file(f'old.{self._extension()}')
        self.model.objects.filter(pk=self.card.pk).update(**{self.column: path})
        self.card.refresh_from_db()
        self.assertEqual([path], [f.name for f in port_files(self.card, self.port)])
        self.assertEqual(path, port_value(self.card, self.port).name)

    def test_writing_the_port_empties_the_old_column_and_releases_its_file(self):
        from wama.common.models import ReleasedFile
        from wama.common.utils.media_paths import designate
        from wama.common.utils.port_fields import input_rows, store_port_inputs
        ext = self._extension()
        old = self._file(f'before.{ext}')
        self.model.objects.filter(pk=self.card.pk).update(**{self.column: old})
        self.card.refresh_from_db()
        store_port_inputs(self.card, self.port,
                          [designate(self._file(f'after.{ext}'), self.user, self.app)])
        self.card.refresh_from_db()
        self.assertFalse(getattr(self.card, self.column), 'one place per value : the table')
        self.assertEqual([f'after.{ext}'], [r.file.name.rsplit('/', 1)[-1]
                                            for r in input_rows(self.card, self.port)])
        self.assertTrue(ReleasedFile.objects.filter(user=self.user, path=old).exists(),
                        'the replaced file is released, never dropped silently')

    def test_one_input_disputed_by_ports_goes_to_the_port_of_its_nature_and_empties_the_others(self):
        """`store_by_nature` (the avatar : a photo OR a 3D object) — ports chosen from the table
        declaration, extensions from the vocabulary."""
        from wama.common.app_registry import _CAT_OF
        from wama.common.models import ReleasedFile
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.media_paths import designate
        from wama.common.utils.port_fields import port_files, store_by_nature, table_ports
        ext_of = {}
        for ext, cat in _CAT_OF.items():
            ext_of.setdefault(cat, ext)
        ports = [p for p in table_ports(self.model)
                 if (INPUT_TYPES.get(p) or {}).get('accept') in ext_of]
        if len(ports) < 2:
            self.skipTest('no element declares two table ports of distinct natures')
        first, second = ports[:2]
        exts = [ext_of[INPUT_TYPES[p]['accept']] for p in (first, second)]
        a = self._file(f'one.{exts[0]}')
        self.assertEqual(first, store_by_nature(self.card, ports, designate(a, self.user, self.app)))
        b = self._file(f'two.{exts[1]}')
        self.assertEqual(second, store_by_nature(self.card, ports, designate(b, self.user, self.app)))
        self.assertEqual([], port_files(self.card, first), 'one input : the other port is emptied')
        self.assertEqual([b], [f.name for f in port_files(self.card, second)])
        self.assertTrue(ReleasedFile.objects.filter(user=self.user, path=a).exists())

    def test_the_readers_of_declarations_name_a_port(self):
        """The panel's spec, the preview and the watched settings of a process name the PORT."""
        from wama.common.services.process_runs import snapshot
        from wama.common.utils.detail_registry import spec_value
        from wama.common.utils.media_paths import designate
        from wama.common.utils.port_fields import store_port_inputs
        path = self._file(f'named.{self._extension()}')
        store_port_inputs(self.card, self.port, [designate(path, self.user, self.app)])
        self.assertEqual(path, spec_value(self.card, self.port).name)
        self.assertEqual(path, spec_value(self.card, [self.port, 'no_such_field']).name)
        self.assertEqual({self.port: path}, snapshot(self.card, (self.port,)))
        self.assertIsNone(spec_value(self.card, 'no_such_field'), 'an unknown name stays None')


class ATypedContentIsTheFileOfItsPortTest(TestCase):
    """Decision of 2026-11-26 (`INPUT_MODEL_MATCHING §6.13`) : an instruction stays a value, a TYPED
    CONTENT (the text to say…) becomes a `.txt` kept on its port (`work_text`) — in the column of
    that port (the synthesizer) or in the common table (the avatarizer, 2026-11-29). The text field
    of the element is only its CACHE (`source_text` of the panel's spec) : writing it through a
    setting rewrites the file, the former one released. Element models chosen from what the apps
    list, never named."""

    def setUp(self):
        import shutil
        import tempfile
        from django.apps import apps
        from django.contrib.auth import get_user_model
        from django.test import override_settings
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.port_fields import typed_content_cache, typed_content_port
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('typed_content_owner', password='x')
        self.models = [m for m in apps.get_models()
                       if typed_content_port(m) and typed_content_cache(m)
                       and not (APP_CATALOG.get(m._meta.app_label) or {}).get('generated_from')
                       and not (APP_CATALOG.get(m._meta.app_label) or {}).get('sandbox')]

    def _card(self, model):
        from django.db.models.signals import post_save
        with mock.patch.object(post_save, 'send', return_value=[]):   # no ingest, no hook
            return model.objects.create(user=self.user)

    def test_a_typed_text_becomes_the_txt_of_its_port(self):
        from wama.common.utils.port_fields import (port_field, port_files, store_typed_content,
                                                   typed_content_port, typed_content_text)
        self.assertGreater(len(self.models), 1, 'two apps keep a typed content, one in a column, '
                                                'one in the common table')
        self.assertEqual({True, False}, {bool(port_field(m, typed_content_port(m)))
                                         for m in self.models}, 'a column AND the table are judged')
        for model in self.models:
            with self.subTest(model=model._meta.label):
                card = self._card(model)
                port = typed_content_port(model)
                self.assertFalse(store_typed_content(card, '   '), 'an empty text stores nothing')
                self.assertEqual([], port_files(card, port))
                self.assertTrue(store_typed_content(card, 'Bonjour à tous.'))
                card.refresh_from_db()
                files = port_files(card, port)
                self.assertEqual(1, len(files))
                self.assertTrue(files[0].name.endswith('.txt'), files[0].name)
                self.assertEqual('Bonjour à tous.', typed_content_text(card))

    @staticmethod
    def _typed_only(model):
        """The app takes this content by typing only (no document format of its nature)."""
        from wama.common.app_registry import content_types, typed_only
        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.port_fields import typed_content_port
        port = typed_content_port(model)
        return typed_only({'id': port, 'group': 'travail', 'types': content_types(
            (INPUT_TYPES.get(port) or {}).get('accept'), model._meta.app_label)})

    def test_a_versed_document_is_kept_by_a_process_and_replaced_by_a_typed_correction(self):
        """A content is a FILE, its copy in base a cache (decision of 2026-11-26). Two writers of
        that cache, two rules :
          • a PROCESS (the synthesizer's cleaned text, written back after each run) never turns a
            versed `.pdf` into a `.txt`, and never rewrites a versed `.txt` — it follows only while
            the port has no file (lyrics written by a process become the file) ;
          • a text the USER types in a setting takes the path of a text typed at the card or of a
            versed file (Fabien, 2026-12-02 : « le chemin emprunté doit être le même ») : it becomes
            the file of the port, the document it replaces is RELEASED — and saving without
            changing the text touches nothing."""
        from django.core.files.base import ContentFile
        from wama.common.models import ReleasedFile
        from wama.common.utils.media_paths import ReceivedInput
        from wama.common.utils.port_fields import (content_file_text, follow_typed_content,
                                                   port_files, store_port_inputs,
                                                   store_typed_content, typed_content_cache,
                                                   typed_content_port, typed_content_text)
        versed = [m for m in self.models if not self._typed_only(m)]
        self.assertTrue(versed, 'an app takes its content as a document too (the synthesizer)')
        for model in versed:
            port, cache = typed_content_port(model), typed_content_cache(model)
            with self.subTest(model=model._meta.label, case='a versed pdf'):
                card = self._card(model)
                store_port_inputs(card, port, [ReceivedInput('texte.pdf', ContentFile(b'%PDF-1.4', name='texte.pdf'))])
                card.refresh_from_db()
                kept = port_files(card, port)[0].name
                setattr(card, cache, 'Autre texte.')
                self.assertFalse(follow_typed_content(card, None))
                card.refresh_from_db()
                self.assertEqual(kept, port_files(card, port)[0].name)
                # Typed by the user : the text becomes the file, the document is released.
                setattr(card, cache, 'Autre texte.')
                card.save(update_fields=[cache])
                self.assertTrue(follow_typed_content(card, [cache], typed=True))
                card.refresh_from_db()
                self.assertEqual('Autre texte.', typed_content_text(card))
                self.assertEqual(1, len(port_files(card, port)), 'the file is replaced, not added')
                self.assertTrue(ReleasedFile.objects.filter(user=self.user, path=kept).exists(),
                                'the replaced document is released, never dropped silently')
            with self.subTest(model=model._meta.label, case='saved without a change'):
                card = self._card(model)
                store_port_inputs(card, port, [ReceivedInput('paroles.md', ContentFile(
                    b'# Couplet\nla pluie\n', name='paroles.md'))])
                card.refresh_from_db()
                kept = port_files(card, port)[0].name
                setattr(card, cache, content_file_text(card).replace('\n', '\r\n') + '\r\n')
                self.assertFalse(follow_typed_content(card, [cache], typed=True),
                                 'the same text, with the line ends of a form')
                self.assertEqual(kept, port_files(card, port)[0].name)
            with self.subTest(model=model._meta.label, case='no file, then a kept txt'):
                card = self._card(model)
                setattr(card, cache, 'Premier texte.')
                self.assertTrue(follow_typed_content(card, None), 'no file yet : the text becomes one')
                card.refresh_from_db()
                self.assertEqual('Premier texte.', typed_content_text(card))
                # A derived cache (cleaned, line endings unified…) never rewrites the file.
                setattr(card, cache, 'premier texte')
                self.assertFalse(follow_typed_content(card, None), 'a file present is kept')
                card.refresh_from_db()
                self.assertEqual('Premier texte.', typed_content_text(card))

    def test_a_setting_is_a_typing_only_when_the_schema_offers_it_and_says_it_changed(self):
        """Relevé par le relecteur au contexte neuf (2026-12-02) : la ⚙ d'un LOT écrit « tous les
        champs » (`touched=None`) — prise pour une saisie, elle remplaçait le document versé d'une
        synthèse par son texte nettoyé. Une écriture qui ne dit pas ce qu'elle a changé n'est
        jamais une saisie ; et le cache d'une app dont la ⚙ ne propose pas le texte (le
        synthesizer : un texte DÉRIVÉ de son document) ne se tape jamais dans un réglage."""
        from django.core.files.base import ContentFile
        from wama.common.utils.batch_views import _content_is_a_setting, settings_saved
        from wama.common.utils.media_paths import ReceivedInput
        from wama.common.utils.port_fields import (port_files, store_port_inputs,
                                                   typed_content_cache, typed_content_port)
        offered = derived = 0
        for model in (m for m in self.models if not self._typed_only(m)):
            port, cache = typed_content_port(model), typed_content_cache(model)
            card = self._card(model)
            store_port_inputs(card, port, [ReceivedInput('texte.md', ContentFile(
                b'# Titre\nle texte verse\n', name='texte.md'))])
            setattr(card, cache, 'le texte nettoye')
            card.save(update_fields=[cache])
            card.refresh_from_db()
            kept = port_files(card, port)[0].name
            with self.subTest(model=model._meta.label, case='all fields, none named'):
                settings_saved(card, None)
                card.refresh_from_db()
                self.assertEqual(kept, port_files(card, port)[0].name)
            with self.subTest(model=model._meta.label, case='the cache, named'):
                settings_saved(card, [cache])
                card.refresh_from_db()
                if _content_is_a_setting(card):
                    offered += 1
                    self.assertNotEqual(kept, port_files(card, port)[0].name, 'typed in its ⚙')
                else:
                    derived += 1
                    self.assertEqual(kept, port_files(card, port)[0].name, 'a derived cache')
        self.assertGreater(offered, 0, 'an app offers its content in ⚙ (the lyrics of the composer)')
        self.assertGreater(derived, 0, 'an app keeps a derived cache (the synthesizer)')

    def test_a_process_that_writes_the_cache_takes_the_file_along(self):
        """2026-12-01 : the composer's steps WRITE its lyrics (written by `write_lyrics`, heard by the
        listening steps) — the task skeleton saves the fields a process returns, then the file of the
        content follows them (`task_skeleton._follow_written_content`), like after a setting."""
        from wama.common.utils.port_fields import typed_content_cache, typed_content_text
        from wama.common.utils.task_skeleton import _follow_written_content
        for model in self.models:
            cache = typed_content_cache(model)
            with self.subTest(model=model._meta.label):
                card = self._card(model)
                setattr(card, cache, 'Paroles écrites par un process.')
                card.save(update_fields=[cache])
                _follow_written_content(card, {cache: getattr(card, cache)})
                card.refresh_from_db()
                self.assertEqual('Paroles écrites par un process.', typed_content_text(card))
                _follow_written_content(card, {'status': 'SUCCESS'})   # another field : nothing
                self.assertEqual('Paroles écrites par un process.', typed_content_text(card))

    def test_a_content_beside_an_instruction_names_its_own_cache(self):
        """2026-12-01 : the composer has an instruction (its description, the panel's `source_text`)
        AND a content (its lyrics) — the cache of the content is DECLARED (`register_port_fields(…,
        caches=)`), never the instruction's field ; for every app that keeps a content, the cache is
        a text column of its own."""
        from django.db import models as dj
        from wama.common.utils.port_fields import port_field, typed_content_cache
        both = 0
        for model in self.models:
            cache = typed_content_cache(model)
            with self.subTest(model=model._meta.label):
                self.assertIsInstance(model._meta.get_field(cache), (dj.TextField, dj.CharField))
                instruction = port_field(model, 'prompt')
                if instruction:
                    both += 1
                    self.assertNotEqual(instruction, cache, 'the cache of the content is the instruction')
        self.assertGreater(both, 0, 'an app keeps an instruction beside its content (the composer)')

    def test_without_a_content_the_prompt_is_the_instruction(self):
        """2026-12-04 : the panel of the imager names its prompt as the text of the input — read as the
        cache of a document it does not have, it was no instruction any more: a version taken back left
        it out, « Les entrées » of an archive too."""
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.port_fields import instruction_fields, port_field, typed_content_port
        judged = 0
        for surface in DetailRegistry.registered_apps():
            model = (DetailRegistry.get(surface) or {}).get('model')
            field = port_field(model, 'prompt') if model and not typed_content_port(model) else ''
            if field:
                with self.subTest(surface=surface):
                    judged += 1
                    self.assertEqual(field, instruction_fields(model).get('prompt'))
        self.assertGreater(judged, 0, 'an app takes an instruction and no document')

    def test_writing_the_cache_through_a_setting_rewrites_the_file_and_releases_the_former(self):
        from wama.common.models import ReleasedFile
        from wama.common.utils.port_fields import (follow_typed_content, port_files,
                                                   store_typed_content, typed_content_cache,
                                                   typed_content_port, typed_content_text)
        typed = [m for m in self.models if self._typed_only(m)]
        self.assertTrue(typed, 'an app takes its content by typing only (the avatarizer)')
        for model in typed:
            with self.subTest(model=model._meta.label):
                card = self._card(model)
                port, cache = typed_content_port(model), typed_content_cache(model)
                store_typed_content(card, 'Premier texte.')
                card.refresh_from_db()
                former = port_files(card, port)[0].name
                setattr(card, cache, 'Second texte.')
                card.save(update_fields=[cache])
                other = next(f.name for f in model._meta.concrete_fields if f.name != cache)
                self.assertFalse(follow_typed_content(card, [other]), 'the cache was not written')
                self.assertTrue(follow_typed_content(card, [cache]))
                card.refresh_from_db()
                self.assertEqual('Second texte.', typed_content_text(card))
                self.assertEqual(1, len(port_files(card, port)), 'the file is replaced, not added')
                self.assertTrue(ReleasedFile.objects.filter(user=self.user, path=former).exists(),
                                'the replaced file is released, never dropped silently')
                self.assertFalse(follow_typed_content(card, [cache]), 'the file already says it')
                setattr(card, cache, '')
                self.assertFalse(follow_typed_content(card, None), 'an empty text removes nothing')
                self.assertEqual('Second texte.', typed_content_text(card))

    def test_the_settings_writer_of_an_app_takes_the_file_along(self):
        """The ⚙ of a card, the ⚙ of its lot and a step of the Studio write through the writer the
        app lists (`batch_views.write_element_settings`) : a text typed there reaches the FILE."""
        from wama.common.utils.batch_views import element_declaration, write_element_settings
        from wama.common.utils.port_fields import (store_typed_content, typed_content_cache,
                                                   typed_content_text)
        judged, versed_too = 0, 0
        for model in self.models:
            cache = typed_content_cache(model)
            found = element_declaration(model) or {}
            schema = found.get('schema')
            card = self._card(model)
            schema = schema(card) if callable(schema) else schema
            if cache not in {p.get('name') for p in (schema or []) if isinstance(p, dict)}:
                continue                      # this app never edits its text through a setting
            versed_too += not self._typed_only(model)
            with self.subTest(model=model._meta.label):
                setattr(card, cache, 'Texte de départ.')
                card.save(update_fields=[cache])
                store_typed_content(card, 'Texte de départ.')
                write_element_settings(card, {cache: 'Texte corrigé.'})
                card.refresh_from_db()
                self.assertEqual('Texte corrigé.', getattr(card, cache))
                self.assertEqual('Texte corrigé.', typed_content_text(card))
            judged += 1
        self.assertGreater(judged, 0, 'an app edits its typed content through a setting')
        self.assertGreater(versed_too, 0, 'an app edits in ⚙ a content it also takes as a file '
                                          '(the lyrics of the composer)')

    def test_the_generated_add_view_stores_the_typed_content_on_its_port(self):
        """The generator follows : the add view rendered from the manifest of an app whose card
        types a CONTENT stores it on its port once the element is created."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.management.commands.app_sandbox import render_payload
        from wama.common.manifests.codegen.views_gen import _donnees, render_views
        from wama.common.manifests.ingest import extract
        judged = 0
        for model in self.models:
            app = model._meta.app_label
            if app not in APP_CATALOG:
                continue
            manifest = render_payload(extract('app', app), 'views', False)
            data = _donnees(manifest) if manifest else {'_raison': 'no manifest'}
            if data.get('_raison') or not data['entry'].get('adds'):
                continue
            if not data['entry'].get('content_port'):
                # The card types an INSTRUCTION beside the content (2026-12-01, the composer's
                # description and lyrics) : the content, posted under its port or its declared
                # cache, is stored by the line of the second text.
                from wama.common.utils.port_fields import typed_content_cache
                with self.subTest(app=app, case='instruction beside the content'):
                    source, reason = render_views(manifest)
                    self.assertTrue(source, reason)
                    cache = typed_content_cache(model)
                    self.assertIn(f"kwargs['{cache}'] = posted_port(request, 'work_text', '{cache}')",
                                  source)
                    self.assertIn(f"store_typed_content(item, kwargs['{cache}'])", source)
                judged += 1
                continue
            with self.subTest(app=app):
                self.assertTrue(data['entry'].get('content_port'), 'the card types a content')
                source, reason = render_views(manifest)
                self.assertTrue(source, reason)
                self.assertIn(f"store_typed_content(item, kwargs['{data['entry']['prompt_field']}'])",
                              source)
                # The text is read under its PORT first — what the assistant's and the Studio's add
                # tool posts (`tool_api._deposit_on_card`) — then under its field, what the card
                # posts (2026-12-01 : read under the field alone, synthesizer_01 answered « Rien à
                # ajouter » to a text given by the assistant).
                self.assertIn(f"kwargs['{data['entry']['prompt_field']}'] = posted_port(request, "
                              f"'{data['entry']['content_port']}', '{data['entry']['prompt_field']}')",
                              source)
                # … and under its OLD NAME : while the catalogue still calls it an instruction
                # (`inspector.port_aliases` — the avatarizer's text to say, `prompt` → `work_text`),
                # the typing goes to the same field and the same port.
                content, field = data['entry']['content_port'], data['entry']['prompt_field']
                item = manifest['body']['processing']['item_model']
                for port in manifest['body']['ports']['inputs']:
                    if port.get('id') == content:
                        port.update(id='prompt', group='prompt', types=['prompt'])
                manifest['body'].setdefault('inspector', {}).setdefault(
                    'port_aliases', {})[item] = {'prompt': content}
                renamed = _donnees(manifest)['entry']
                self.assertEqual((content, field), (renamed['content_port'], renamed['prompt_field']))
            judged += 1
        # (Without a catalogue — a test base — a card whose text comes from its MODELS falls back
        # to the generic work port, whose drop creates : the add form is judged where it renders.)
        self.assertGreater(judged, 0)
