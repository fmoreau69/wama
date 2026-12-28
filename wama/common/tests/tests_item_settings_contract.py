"""The settings route of an ELEMENT (`<app>:update_settings`) — ONE contract, every app.

Generalised on 2026-09-26 (`WAMA_VERIFICATION §8`, contract 1): the behaviour was tested app by
app (reader, enhancer, transcriber, converter), and `ItemEditRouteConventionTest` only checks the
route's name and path. Here, for EVERY app of the catalogue whose route takes an element id, with
a witness element built from its model and fields chosen from its schema — no app named:

  * the ⚙ modal's FormData AND the inspector's JSON both write the posted setting;
  * a post touches only what it carries;
  * a value the schema cannot apply (outside the choices, not a number…) is turned down by its
    name — 400, nothing written (2026-12-04, Fabien : it was replaced by the default, or ignored,
    without a word) ; one the element already HOLDS is never judged again.
"""
import json

from django.db import models
from django.test import SimpleTestCase, TestCase
from django.urls import NoReverseMatch, reverse

from wama.common.tests.tests_queue_delete_contract import _instance


def _surfaces():
    """(app, element model, schema) for every app whose `update_settings` takes an element id."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.sandbox import twins_with_copied_views
    from wama.common.utils.param_schema import schema_for_app
    from wama.common.utils.preview_registry import PreviewRegistry
    copied = twins_with_copied_views()
    out = []
    for app, spec in APP_CATALOG.items():
        if app in copied or (spec or {}).get('sandbox'):
            continue      # sandbox twin: compared to its source, never measured on its own
        try:
            reverse(f'{app}:update_settings', args=[1])
        except NoReverseMatch:
            continue          # no route, or a route without an element id (a GLOBAL settings route)
        model = PreviewRegistry.get_model(app)
        schema = schema_for_app(app)
        if model is not None and schema:
            out.append((app, model, schema))
    return out


def _held_values(model, p):
    """TWO values a setting that keeps SEVERAL can hold at once, of its own type (2026-12-26: any
    setting of one value, not the model select alone) — None when the contract knows none (a
    number: its grid is the setting's own)."""
    if p.get('options_source') == 'catalog':
        source = model._meta.app_label
        return [f'{source}:contract-a', f'{source}:contract-b']
    if p.get('type') == 'toggle':
        return [True, False]
    choices = [c[0] if isinstance(c, (list, tuple)) else c for c in (p.get('choices') or ())]
    choices = [value for value in choices if value not in ('', None)]
    return choices[:2] if len(choices) >= 2 else None


def _choice_fields(model, schema):
    """The schema's ELEMENT settings that are model fields with a closed list of choices — in a
    text column, or in the JSON column of a setting that keeps several values (its list last)."""
    fields = {f.name: f for f in model._meta.concrete_fields}
    out = []
    for p in schema:
        f = fields.get(p.get('name'))
        if f is None or 'item' not in (p.get('contexts') or ()) or p.get('type') == 'hidden':
            continue
        values = [c[0] for c in (f.choices or ()) if c[0] not in ('', None)]
        several = bool(p.get('several')) and isinstance(f, models.JSONField)
        if len(values) >= 2 and (isinstance(f, models.CharField) or several):
            out.append((f.name, values + ([_held_values(model, p)] if several else [])))
    return out


def _writable_fields(model, schema):
    """Element settings the contract can WRITE: closed lists first, then toggles and free text —
    so an app whose selects draw their options from a catalogue is still measured."""
    fields = {f.name: f for f in model._meta.concrete_fields}
    out = list(_choice_fields(model, schema))
    for p in schema:
        f = fields.get(p.get('name'))
        if f is None or 'item' not in (p.get('contexts') or ()) or f.choices:
            continue
        several = bool(p.get('several')) and isinstance(f, models.JSONField)
        if p.get('type') == 'toggle' and (isinstance(f, models.BooleanField) or several):
            # A switch that keeps several values (2026-12-26) holds BOTH its states, its list last.
            out.append((f.name, [True, False] + ([_held_values(model, p)] if several else [])))
        elif p.get('type') in ('text', 'textarea') and isinstance(f, (models.CharField,
                                                                        models.TextField)):
            out.append((f.name, ['wama contract a', 'wama contract b']))
        elif p.get('type') == 'multiselect' and isinstance(f, models.JSONField):
            # A LIST of choices (2026-11-19): the modal posts it as the JSON of its hidden field.
            out.append((f.name, [['wama contract a'], ['wama contract b', 'wama contract c']]))
        elif (p.get('type') == 'mapping' and p.get('numeric_values')
              and isinstance(f, models.JSONField)):
            # NUMBERS per key (2026-11-25, a blur threshold per class): bounded by the setting.
            low = float(p.get('min') or 0)
            out.append((f.name, [{'wama contract a': round(low + 0.2, 3)},
                                 {'wama contract b': round(low + 0.1, 3), 'wama contract c': 1.0}]))
        elif p.get('type') == 'select' and p.get('several') and isinstance(f, models.JSONField):
            # SEVERAL values of a single choice (2026-12-21) : a list in place of the value ;
            # `["auto"]`, the auto with several models (2026-12-23).
            source = model._meta.app_label
            out.append((f.name, [['auto'], [f'{source}:contract-a', f'{source}:contract-b']]))
        elif p.get('type') == 'intent' and isinstance(f, models.IntegerField):
            # The speed/quality SLIDER (2026-12-11) : posted by the panel with a card or a batch
            # selected — a route that keeps it out of its fields threw it away without a word.
            out.append((f.name, [20, 80]))
        elif p.get('type') == 'interval' and isinstance(f, models.JSONField):
            # A SPAN between two bounds (2026-11-28, the depth plane to blur) : inside the
            # setting's own bounds.
            low, high = float(p.get('min') or 0), float(p.get('max') or 100)
            quarter = round((high - low) / 4)
            # A setting with VARIANTS (2026-12-01) carries its unit in its value — that of the
            # declaration here.
            unit = {'unit': p.get('unit') or ''} if p.get('variants') else {}
            out.append((f.name, [{'low': low + quarter, 'high': high - quarter, **unit},
                                 {'low': low, 'high': low + quarter, **unit}]))
    return out


def _bad_value(p):
    """What no setting of this type can read — None for a type that takes any text."""
    from wama.common.utils.param_schema import NUMERIC_TYPES, choice_values
    if p.get('type') in ('select', 'radio'):
        return 'not-a-choice' if choice_values(p) else None
    if p.get('type') in NUMERIC_TYPES:
        return 'beaucoup'
    return {'toggle': 'perhaps', 'date': 'yesterday', 'mapping': 'not json',
            'interval': 'not json'}.get(p.get('type'))


def _judged_fields(model, schema):
    """Every element setting the door judges, with a value it cannot apply."""
    columns = {f.name for f in model._meta.concrete_fields}
    return [(p['name'], _bad_value(p)) for p in schema
            if p.get('name') in columns and 'item' in (p.get('contexts') or ())
            and _bad_value(p) is not None]


def _choice_texts(model, schema):
    """The settings of a closed list kept in a text column — which can hold a withdrawn choice."""
    return [name for name, bad in _judged_fields(model, schema)
            if bad == 'not-a-choice' and isinstance(model._meta.get_field(name),
                                                    (models.CharField, models.JSONField))]


def _posted(value):
    """A value as the ⚙ modal's FormData carries it."""
    if isinstance(value, (list, dict)):
        return json.dumps(value)
    return ('true' if value else 'false') if isinstance(value, bool) else value


class ItemSettingsRouteContractTest(TestCase):

    def _login_for(self, app):
        # The nightly net's rule, written ONCE (a twin, or an app born from a manifest).
        from wama.common.services.nightly_tests import get_test_dev_user, get_test_user
        from wama.common.services.ui_smoke import _uses_dev_account
        user = get_test_dev_user() if _uses_dev_account(app) else get_test_user()
        self.client.force_login(user)
        return user

    def test_the_fleet_is_measured(self):
        """Non-vacuity: without the apps, the sub-tests would guard nothing."""
        surfaces = _surfaces()
        self.assertGreaterEqual(len(surfaces), 10, [a for a, *_ in surfaces])
        unmeasured = [a for a, m, s in surfaces if not _writable_fields(m, s)]
        self.assertEqual([], unmeasured, 'apps whose settings route this contract cannot write')

    def test_form_data_and_json_both_write_only_what_they_post(self):
        """EVERY writable setting of every app — not only the first one (2026-10-19): measured on
        `fields[0]` alone, the contract left the composer's « Partition complète » toggle
        unwritten by its route for three days (the ⚙ modal showed it back off)."""
        for app, model, schema in _surfaces():
            fields = _writable_fields(model, schema)
            for index, (name, values) in enumerate(fields):
                other = fields[index - 1] if len(fields) > 1 else None
                with self.subTest(app=app, setting=name):
                    self._check_written(app, model, name, values, other)

    def _check_written(self, app, model, name, values, other):
        user = self._login_for(app)
        item = _instance(model, user)
        url = reverse(f'{app}:update_settings', args=[item.pk])
        other_before = getattr(item, other[0]) if other else None

        target = next(v for v in values if v != getattr(item, name))
        r = self.client.post(url, {name: _posted(target)})         # the ⚙ modal
        self.assertEqual(200, r.status_code, r.content[:300])
        item.refresh_from_db()
        self.assertEqual(getattr(item, name), target, 'FormData not written')

        target = next(v for v in values if v != getattr(item, name))
        r = self.client.post(url, json.dumps({name: target}),     # the inspector
                             content_type='application/json')
        self.assertEqual(200, r.status_code, r.content[:300])
        item.refresh_from_db()
        self.assertEqual(getattr(item, name), target, 'JSON not written')
        if other:
            self.assertEqual(getattr(item, other[0]), other_before,
                             f'`{other[0]}` changed although it was not posted')

    def test_a_setting_saved_is_a_gesture_of_its_card_and_undone_the_card_is_whole_again(self):
        """2026-12-27, Fabien : « l'ajout des infos de date et d'utilisateur qui modifie dans ce qu'on retient dans
        l'historique des gestes ». Every setting of every app: one gesture, by whom and from where; undone, EVERY
        column the app's own writer had moved is back, not the setting alone; done again, likewise."""
        from wama.common.models import CardGesture
        from wama.common.services import card_history, setting_changes
        from wama.common.services.revisions import RUN_FIELDS
        for app, model, schema in _surfaces():
            for name, values in _writable_fields(model, schema):
                with self.subTest(app=app, setting=name):
                    user = self._login_for(app)
                    item = _instance(model, user)
                    columns = setting_changes._fields(model)
                    self.assertEqual(set(), set(RUN_FIELDS) & set(columns), 'the run of a card is no setting')

                    def held():
                        item.refresh_from_db()
                        return {n: setting_changes._value(item, f) for n, f in columns.items()}

                    before = held()
                    target = next(v for v in values if v != getattr(item, name))
                    self.client.post(reverse(f'{app}:update_settings', args=[item.pk]), {name: _posted(target)})
                    after = held()
                    (row,) = CardGesture.objects.filter(app=model._meta.app_label, object_id=str(item.pk),
                                                        object_type=model.__name__)
                    self.assertEqual((setting_changes.TARGET, user.pk, 'settings'), (row.target, row.user_id, row.place))
                    self.assertEqual({n for n in before if before[n] != after[n]}, set(row.gesture['values']))
                    self.assertTrue(card_history.step(item, redo=False, user=user)['settings_changed'])
                    self.assertEqual(before, held(), 'undone')
                    card_history.step(item, redo=True, user=user)
                    self.assertEqual(after, held(), 'done again')

    def test_an_option_of_a_generated_app_is_undone_alone(self):
        """2026-12-28 : a generated app keeps all its settings in one column. Another option changed since — by the original
        a version follows, by someone else — neither stops the undo of this one, nor is undone with it."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.services import setting_changes
        pair = setting_changes._pair('options', {'a': 1, 'b': 2}, {'a': 5, 'b': 2, 'c': 3})
        self.assertEqual([{'a': 1}, {'a': 5, 'c': 3}], pair, 'what it changed, and that alone')
        now = {'a': 5, 'b': 9, 'c': 3}
        self.assertEqual({'a': 1, 'b': 9}, setting_changes._step('options', pair, now, undo=True))
        self.assertEqual(now, setting_changes._step('options', pair, {'a': 1, 'b': 9}, undo=False))
        # A gesture recorded before that day holds the whole column.
        whole = [{'a': 1, 'b': 2}, {'a': 5, 'b': 2}]
        self.assertEqual({'a': 1, 'b': 9}, setting_changes._step('options', whole, {'a': 5, 'b': 9}, undo=True))
        for held, moved in ((pair, {**now, 'a': 7}), (pair, {'b': 9, 'c': 3})):
            with self.assertRaises(ValueError):
                setting_changes._step('options', held, moved, undo=True)
        with mock.patch.object(setting_changes, '_fields', return_value={'options': None}), \
                mock.patch.object(setting_changes, '_value', side_effect=lambda item, field: item.options):
            told = [setting_changes.applies(SimpleNamespace(options=options), {'values': {'options': pair}}, undo=True)
                    for options in (now, {**now, 'a': 7})]
        self.assertEqual([True, False], told)
        # Any other column holding a dictionary is one value.
        self.assertEqual([{'a': 1}, {'a': 2}], setting_changes._pair('zones', {'a': 1}, {'a': 2}))
        with self.assertRaises(ValueError):
            setting_changes._step('zones', [{'a': 1}, {'a': 2}], {'a': 2, 'b': 1}, undo=True)

    def test_a_cursor_left_empty_and_filled_with_what_it_stood_for_is_no_change(self):
        """2026-12-27, seen in the browser : a panel posts all it shows, so on a card whose quality cursor is EMPTY
        (535 of the 538 of the transcriber) any setting, or ⚙ saved untouched, said « — → 50 » by whoever opened it,
        and staled a result nothing had changed."""
        from wama.common.services.process_runs import JOB_STALE, JOB_SUCCESS
        from wama.common.models import CardGesture
        from wama.common.services import process_runs, setting_changes
        from wama.common.services.process_pipeline import pipeline_of
        from wama.common.utils.auto_model import intent_field_for, quality_intent_of
        measured, staled = set(), set()
        for app, model, schema in _surfaces():
            name = intent_field_for(app)
            if name not in dict(_writable_fields(model, schema)) or not model._meta.get_field(name).null:
                continue
            with self.subTest(app=app):
                user = self._login_for(app)
                item = _instance(model, user, **{name: None, 'status': JOB_SUCCESS})
                pipeline = pipeline_of(item)
                watching = [s for s in (pipeline.steps_to_run(item) if pipeline else ()) if name in pipeline.watched_of(s)]
                for spec in watching:
                    process_runs.start(item, spec.key, settings_snapshot=pipeline.snapshot(spec, item))
                    process_runs.succeed(item, spec.key)
                gestures = CardGesture.objects.filter(app=model._meta.app_label, object_id=str(item.pk),
                                                      object_type=model.__name__)

                def post(value):
                    self.assertEqual(200, self.client.post(reverse(f'{app}:update_settings', args=[item.pk]),
                                                           {name: value}).status_code)
                    item.refresh_from_db()
                    if pipeline is not None:
                        pipeline_of(item).refresh(item)
                    self.assertEqual(value, getattr(item, name), 'written all the same')
                    return process_runs.lines(item).filter(status=JOB_STALE).exists(), gestures.count()

                stood = quality_intent_of(item, app)
                self.assertEqual((False, 0), post(stood))
                stale, told = post(stood - 20)
                self.assertEqual((bool(watching), 1), (stale, told), 'counter-proof : a cursor MOVED')
                # Filled in the same save as a real change : that change alone is said.
                said = lambda value: [c['name'] for c in setting_changes.what_changed(item, {'values': {name: [None, value]}})]
                self.assertEqual(([], [name]), (said(stood), said(stood - 20)))
                measured.add(app)
                staled |= {app} if watching else set()
        self.assertGreaterEqual(len(measured), 5, measured)
        self.assertTrue(staled)

    def test_an_older_save_that_arrives_last_does_not_win(self):
        """2026-12-27 : leaving the page behind a slow server, the last setting can overtake the one before. Each
        save carries its rank in the page (`WamaApp.sendLine`); every settings route reads it."""
        measured = {'item': set(), 'batch': set()}
        for app, model, schema in _surfaces():
            postable = _batch_postable(schema)
            fields = [(n, v) for n, v in _writable_fields(model, schema) if len(v) > 1 and v[0] != v[1]]
            name, (first, second) = min(((n, v[:2]) for n, v in fields), key=lambda one: one[0] not in postable)
            route = next((r for a, _m, _s, r in _batch_surfaces() if a == app), None)
            for kind in ('item', 'batch') if route and name in postable else ('item',):
                with self.subTest(app=app, kind=kind):
                    user = self._login_for(app)
                    if kind == 'item':
                        item = _instance(model, user)
                        url = reverse(f'{app}:update_settings', args=[item.pk])
                    else:
                        from wama.common.tests.tests_queue_delete_contract import _lot_de
                        lot, (item, _other) = _lot_de(model, user, 2)
                        url = reverse(route, args=[lot.pk])

                    def post(value, order=''):
                        return self.client.post(url, {name: _posted(value)},
                                                **({'HTTP_X_WAMA_ORDER': order} if order else {}))

                    def held():
                        item.refresh_from_db()
                        return getattr(item, name)

                    post(first, 'pageaaaa.5')
                    self.assertEqual(first, held())
                    measured[kind].add(app)
                    self.assertEqual(200, post(second, 'pageaaaa.7').status_code)
                    self.assertTrue(post(first, 'pageaaaa.6').json()['superseded'])
                    self.assertEqual(second, held())
                    # Counter-proofs : a later one, another page, an unmarked one are all written.
                    post(first, 'pageaaaa.8')
                    self.assertEqual(first, held())
                    post(second, 'pagebbbb.1')
                    self.assertEqual(second, held())
                    post(first)
                    self.assertEqual(first, held())
        self.assertEqual({app for app, _m, _s in _surfaces()}, measured['item'])
        self.assertEqual({app for app, _m, _s, _r in _batch_surfaces()}, measured['batch'])

    def test_the_settings_of_the_account_keep_the_order_too(self):
        from django.http import JsonResponse
        from django.test import RequestFactory
        from wama.common.utils import user_settings
        from wama.common.utils.settings_order import in_order
        user = self._login_for('converter')
        params = [{'name': 'witness', 'type': 'number', 'default': 1, 'min': 0, 'max': 9, 'contexts': ['panel'],
                   'dom_id': 'witness'}]
        _read, save = user_settings.make_panel_settings_views('order_witness', params)

        def post(view, value, order):
            request = RequestFactory().post('/x/save/', json.dumps({'witness': value}),
                                            content_type='application/json', HTTP_X_WAMA_ORDER=order)
            request.user = user
            return view(request)

        post(save, 5, 'pageaaaa.2')
        self.assertTrue(json.loads(post(save, 3, 'pageaaaa.1').content)['superseded'])
        self.assertEqual(5, user_settings.read_panel_settings(user, 'order_witness', params)['witness'])
        # A save turned down wrote nothing : the one before it still counts.
        answers = iter([400, 201])
        view = in_order(lambda request: JsonResponse({}, status=next(answers)))
        self.assertEqual([400, 201], [post(view, 0, f'pagecccc.{rank}').status_code for rank in (2, 1)])

    def test_the_page_shows_a_card_holding_several_values(self):
        """What the route writes, the app page renders (2026-12-23, livrable 5): a card holding a
        LIST of models (the trial plan) made the transcriber's page answer 500 — its lot meta
        hashed the values in a `set` (`views._common`). Seen by the browser gesture of the ⚙ menu;
        kept here for every app whose element keeps a list, none named. Since 2026-12-26 ANY setting
        of one value can keep several: the list is of the setting's own type (`_held_values`), and
        the card reads it back as written."""
        measured = set()
        for app, model, schema in _surfaces():
            for p in schema:
                listed = _held_values(model, p)
                if not (p.get('several') and 'item' in (p.get('contexts') or ())) or listed is None:
                    continue
                with self.subTest(app=app, setting=p['name']):
                    user = self._login_for(app)
                    item = _instance(model, user)
                    r = self.client.post(reverse(f'{app}:update_settings', args=[item.pk]),
                                         {p['name']: _posted(listed)})
                    self.assertEqual(200, r.status_code, r.content[:300])
                    item.refresh_from_db()
                    self.assertEqual(listed, getattr(item, p['name']), 'the list is not held as posted')
                    page = self.client.get(reverse(f'{app}:index'))
                    self.assertEqual(200, page.status_code)
                    measured.add(app)
        self.assertTrue(measured, 'no element keeps several values: the contract would guard nothing')

    def test_a_value_the_schema_cannot_apply_is_named_and_nothing_is_written(self):
        measured = set()
        for app, model, schema in _surfaces():
            good = _writable_fields(model, schema)
            labels = {p['name']: p.get('label') or p['name'] for p in schema}
            for name, bad in _judged_fields(model, schema):
                with self.subTest(app=app, setting=name):
                    item = _instance(model, self._login_for(app))
                    before = _settings_of(item, model, schema)
                    # A good value posted WITH it is not written either : all or nothing.
                    other = next(((n, v) for n, values in good if n != name
                                  for v in values if v != getattr(item, n)), None)
                    r = self.client.post(reverse(f'{app}:update_settings', args=[item.pk]),
                                         {**({other[0]: _posted(other[1])} if other else {}), name: bad})
                    self.assertEqual(400, r.status_code, r.content[:300])
                    self.assertIn(labels[name], r.json()['error'])
                    self.assertEqual(before, _settings_of(item, model, schema))
                    measured.add(app)
        self.assertGreaterEqual(len(measured), 10, sorted(measured))

    def test_a_value_the_element_already_holds_is_never_judged(self):
        """The ⚙ posts all it shows : measured on 2026-12-03, 33 real cards held a value the schema
        turns down (a withdrawn choice, the exact length of a song) — they must still be saved."""
        measured = []
        for app, model, schema in _surfaces():
            for name in _choice_texts(model, schema):
                with self.subTest(app=app, setting=name):
                    item = _instance(model, self._login_for(app))
                    model.objects.filter(pk=item.pk).update(**{name: 'old'})
                    r = self.client.post(reverse(f'{app}:update_settings', args=[item.pk]), {name: 'old'})
                    self.assertEqual(200, r.status_code, r.content[:300])
                    measured.append(app)
        self.assertGreaterEqual(len(set(measured)), 5, sorted(set(measured)))

    def test_what_a_schema_proposes_always_passes_the_door(self):
        """Every default and every choice of every declared schema, twins included : a form left as
        it opens is never turned down."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import (_pget, catalog_options, declared_param_schemas,
                                                    offered_values, schema_refusals)
        seen, grouped = 0, 0
        for app in APP_CATALOG:
            for name, schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).items():
                for p in schema:
                    # A catalogue select's list too (2026-12-15) : the door judges its declared
                    # domain, and must never turn down a model the select lists.
                    listed = [value for value, _label in catalog_options(p)]
                    for value in [_pget(p, 'default'), *offered_values(p), *listed]:
                        with self.subTest(app=app, schema=name, setting=_pget(p, 'name'), value=value):
                            self.assertEqual({}, schema_refusals([p], {_pget(p, 'name'): value}))
                        seen += 1
                    # Counter-proof on the GROUPED choices (2026-12-04) : a format nobody offers was taken.
                    if _pget(p, 'option_groups') and not _pget(p, 'choices'):
                        with self.subTest(app=app, schema=name, setting=_pget(p, 'name')):
                            self.assertIn(_pget(p, 'name'), schema_refusals([p], {_pget(p, 'name'): 'no_such_value'}))
                        grouped += 1
        self.assertGreater(seen, 200)
        self.assertGreater(grouped, 0, 'no grouped choice read')

    def test_a_catalogue_model_of_another_task_is_turned_down(self):
        """A catalogue select has no list the door can read (`offered_values` is empty) : a model of
        ANOTHER task reached the glue, which had the route install it before failing (revérification
        of 2026-12-15). The door judges the DOMAIN the select declares — a model of its task passes,
        an unknown key is left to the launch."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import _pget, declared_param_schemas, schema_refusals
        from wama.model_manager.models import AIModel, ModelTask, canonical_task
        judged = set()
        for app in APP_CATALOG:
            for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
                for p in schema:
                    query = _pget(p, 'options_query') or {}
                    if _pget(p, 'options_source') != 'catalog' or not query.get('task'):
                        continue
                    tasks = [canonical_task(t.strip()) for t in str(query['task']).split(',')]
                    other = next(t for t in ModelTask.values if t not in tasks)
                    source = query.get('source') or 'contract'
                    name = _pget(p, 'name')
                    row = dict(source=source, name='x',
                               model_type=str(query.get('model_type') or 'other').split(',')[0])
                    modalities = [query['modality']] if query.get('modality') else []
                    inside, outside = (f'{source}:in-{app}-{name}', f'{source}:out-{app}-{name}')
                    for key, task in ((inside, tasks[0]), (outside, other)):
                        AIModel.objects.update_or_create(
                            model_key=key, defaults=dict(
                                row, capabilities={'task': task, 'modalities': modalities}))
                    with self.subTest(app=app, setting=name):
                        self.assertEqual({}, schema_refusals([p], {name: inside}))
                        self.assertIn(name, schema_refusals([p], {name: outside}))
                        self.assertEqual({}, schema_refusals([p], {name: f'{source}:unknown'}))
                    judged.add(app)
        self.assertGreaterEqual(len(judged), 5, sorted(judged))

    def test_several_values_pass_only_where_a_list_is_kept(self):
        """Several values of a single choice (2026-12-21, `WAMA_QUALITE §10.12.1`) pass the door
        where the setting keeps a list (`Param.several`, deduced from a JSON column) — elsewhere they
        are turned down by name, never cut down to one of them in silence.

        2026-12-23 (livrable 5, the ⚙ menu): « auto » in a list — the auto with SEVERAL models —
        passes wherever a list is kept. The Anonymizer, which declined it the same day
        (`Param.several_auto`), now COMBINES it in the card (`Param.auto_combines`, the Anonymizer on
        the common cascade): a combining setting must take `["auto"]` alone. `several_auto`, left
        without any declarant, was retired the same evening (`REMOVAL_LEDGER R320`)."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.utils.param_schema import (_pget, declared_param_schemas, offered_values,
                                                    schema_refusals)
        kept, refused, combining = set(), 0, set()
        for app in APP_CATALOG:
            for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
                for p in schema:
                    if _pget(p, 'type') != 'select':
                        continue
                    name = _pget(p, 'name')
                    offered = [v for v in offered_values(p) if v not in ('', None)]
                    values = offered[:2] if len(offered) >= 2 else ['auto', f'{app}:contract-b']
                    with self.subTest(app=app, setting=name):
                        refusals = schema_refusals([p], {name: values})
                        if not _pget(p, 'several'):
                            self.assertIn("qu'une valeur", refusals.get(name, ''))
                            refused += 1
                            continue
                        kept.add(app)
                        self.assertEqual({}, refusals)
                        self.assertEqual({}, schema_refusals([p], {name: ['auto', *values]}),
                                         'the auto with several models, among checked models')
                        if _pget(p, 'auto_combines'):
                            self.assertEqual({}, schema_refusals([p], {name: ['auto']}))
                            combining.add(app)
        self.assertTrue(kept, 'no setting keeps several values: the contract would guard nothing')
        self.assertTrue(combining, 'no setting combines its auto: the option would guard nothing')
        self.assertGreater(refused, 20)


class EveryPanelSettingHasAPlaceOnTheElementTest(SimpleTestCase):
    """2026-12-10 (Fabien : « quand je règle la qualité dans le volet droit d'une card sélectionnée
    ou du lot, quand je recharge la page, le réglage est perdu »). With a card or a batch selected,
    the right panel posts EVERY one of its settings to that card's route (`wama-inspector.js`,
    `save()`) — and the route writes only what the element can keep. The transcriber's and the
    reader's speed/quality slider had no column : posted, answered 200, thrown away without a word.
    A panel setting is a column of the element, or goes to its declared container (`options`) ;
    that the ROUTE writes the column is `ItemSettingsRouteContractTest`'s (`_writable_fields`, the
    slider included)."""

    def test_the_fleet_is_measured(self):
        self.assertGreaterEqual(len(_surfaces()), 8)

    def test_no_panel_setting_is_thrown_away_by_the_element_route(self):
        for app, model, schema in _surfaces():
            columns = {f.name for f in model._meta.concrete_fields}
            if 'options' in columns:
                continue                  # the generated idiom : the container keeps the rest
            lost = [p['name'] for p in schema
                    if 'panel' in (p.get('contexts') or ()) and p['name'] not in columns]
            self.assertEqual([], lost, f'{app} : panel settings no element column keeps')


#: Texts an app refuses to empty — the INPUT of the work itself, kept when posted empty. The gap :
#: the refusal is silent (the ⚙ answers 200 and keeps the text) ; it should be SAID, which needs a
#: « required » setting the schema does not declare yet (consigned 2026-11-25, `MODES_QUEUE_UX`).
#: A list that can only go down ; an entry no longer needed fails the test.
DECLARED_GAPS = {
    ('avatarizer', 'text_content'): "the text a « pipeline » job speaks (`_apply_job_settings`)",
    ('composer', 'prompt'): 'the description the music is generated from (`_apply_generation_settings`)',
}


class EmptyAndNeutralSettingsTest(TestCase):
    """The EMPTY value and the NEUTRAL choice (2026-11-25, decision of Fabien : « quand le choix est
    sur auto ou que la qualité est inchangée, c'est un choix… mais ce n'est pas vide ») — measured
    the day before : in the imager's ⚙, « Aucun » upscaling and an emptied negative prompt were
    never saved, and the twins lost the per-app lists that rescued the others."""

    _login_for = ItemSettingsRouteContractTest._login_for

    def test_no_choice_of_an_app_offers_the_empty_value(self):
        """A choice that changes nothing has its value (`param_schema.neutral_choices`) : empty,
        the ⚙ reads it as « not given »."""
        from wama.common.utils.param_schema import choice_values
        for app, _model, schema in _surfaces():
            empty = [p['name'] for p in schema if p.get('type') in ('select', 'radio')
                     and '' in choice_values(p)]
            with self.subTest(app=app):
                self.assertEqual([], empty, 'a choice whose value is EMPTY')

    def test_an_emptied_text_and_a_neutral_choice_are_written(self):
        from wama.common.utils.param_schema import choice_values, neutral_choices
        measured, gaps_seen = 0, set()
        for app, model, schema in _surfaces():
            columns = {f.name: f for f in model._meta.concrete_fields}
            for p in schema:
                f = columns.get(p.get('name'))
                if f is None or 'item' not in (p.get('contexts') or ()) or f.choices:
                    continue
                if p.get('type') in ('text', 'textarea') and isinstance(f, (models.CharField,
                                                                              models.TextField)):
                    before, posted = 'kept', ''     # short : a language column holds 16 characters
                elif p.get('type') == 'select' and isinstance(f, models.CharField):
                    values = choice_values(p)
                    neutral = next((v for v in values if v in neutral_choices()), None)
                    other = next((v for v in values if v != neutral and len(v) <= f.max_length), None)
                    if neutral is None or other is None:
                        continue
                    before, posted = other, neutral
                else:
                    continue
                with self.subTest(app=app, setting=p['name']):
                    user = self._login_for(app)
                    item = _instance(model, user)
                    type(item).objects.filter(pk=item.pk).update(**{p['name']: before})
                    r = self.client.post(reverse(f'{app}:update_settings', args=[item.pk]),
                                         {p['name']: posted})
                    self.assertEqual(200, r.status_code, r.content[:300])
                    item.refresh_from_db()
                    written = (getattr(item, p['name']) or '') == posted
                    if (app, p['name']) in DECLARED_GAPS:
                        gaps_seen.add((app, p['name']))
                        self.assertFalse(written, 'a listed gap is closed : remove it from DECLARED_GAPS')
                    else:
                        self.assertTrue(written, f"`{p['name']}` : {posted!r} not written")
                    measured += 1
        self.assertGreater(measured, 10, 'non-vacuity : the texts and neutral choices of the fleet')
        self.assertEqual(set(DECLARED_GAPS), gaps_seen, 'a listed gap is no longer measured')


class AnOverrideNamesAnExposedSettingTest(TestCase):
    """An override whose field `include` does not list rendered nothing, silently : « Transcrire
    l'audio préparé » had one, and neither the ⚙ modal nor the route knew the setting (2026-10-22).
    `derive_from_model` refuses it — so every app's schema, imported here, has none."""

    def test_an_override_without_its_field_is_refused(self):
        from wama.common.utils.param_schema import derive_from_model
        from wama.transcriber.models import Transcript
        with self.assertRaises(ValueError):
            derive_from_model(Transcript, include=['hotwords'], overrides={'title': {}})
        self.assertEqual(['hotwords'], [p.name for p in derive_from_model(
            Transcript, include=['hotwords'], overrides={'hotwords': {}})])

    def test_every_app_schema_loads(self):
        from wama.common.utils.param_schema import schema_for_app
        for app, _model, schema in _surfaces():
            with self.subTest(app=app):
                self.assertTrue(schema_for_app(app))

    def test_an_image_axis_is_a_span_judged_on_an_image_one_per_axis(self):
        """`Param.image_axis` (2026-12-06, the zone of an image) : only a span (`interval`) bounds a
        place, on a known axis, judged on the image where it is set (`on_image` : the zone is chosen
        there) — and one setting per axis, or the blur, the overlay and the edit page would each read
        their own."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.services.process_runs import OUTPUT_PROPERTIES
        from wama.common.utils.param_schema import IMAGE_AXES, PLANE_AXES, _pget, declared_param_schemas
        seen = 0
        for app in APP_CATALOG:
            per_axis = {}
            for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
                for param in schema:
                    axis = _pget(param, 'image_axis')
                    if not axis:
                        continue
                    name = _pget(param, 'name')
                    with self.subTest(app=app, setting=name):
                        self.assertIn(axis, IMAGE_AXES)
                        self.assertEqual('interval', _pget(param, 'type'))
                        # The PLACE in the image is chosen on an image ; the depth of an object is its own
                        # over all its images (`detections._object_measures`) — 2026-12-07.
                        self.assertEqual(axis in PLANE_AXES, bool(_pget(param, 'on_image')))
                        self.assertIn(per_axis.setdefault(axis, name), (name,), 'one setting per axis')
                        places = _pget(param, 'places_from')
                        if places:
                            self.assertIn(places.get('property'), sum(OUTPUT_PROPERTIES.values(), ()),
                                          'the objects of the box are a property of an output')
                        seen += 1
        self.assertTrue(seen, 'no app declares a zone : the guard measures nothing')


# ── The batch ⚙ — the SAME rules as the element route (2026-10-02) ───────────────────────────

#: Apps whose batch settings view still applies the settings with code of its own, next to the
#: element route — declared with the reason, removed when the app is ported. An exemption that
#: is no longer needed fails the test.
BATCH_SETTINGS_STILL_LOCAL = {}


def _batch_surfaces():
    """(app, element model, schema, batch route) for every measured app that has batches."""
    from wama.common.utils.batch_common import batch_model_for
    out = []
    for app, model, schema in _surfaces():
        if batch_model_for(model) is None:
            continue
        try:
            reverse(f'{app}:batch_update', args=[1])
        except NoReverseMatch:
            out.append((app, model, schema, None))
            continue
        out.append((app, model, schema, f'{app}:batch_update'))
    return out


def _numeric_fields(model, schema):
    """The schema's bounded numeric settings that are model columns — (name, [min, max])."""
    from wama.common.utils.param_schema import NUMERIC_TYPES
    fields = {f.name: f for f in model._meta.concrete_fields}
    out = []
    for p in schema:
        f = fields.get(p.get('name'))
        if f is None or 'item' not in (p.get('contexts') or ()):
            continue
        if p.get('type') == 'intent':
            out.append((f.name, [20, 80]))
        elif (p.get('type') in NUMERIC_TYPES and p.get('min') is not None
              and p.get('max') is not None and p['min'] != p['max']
              and isinstance(f, (models.IntegerField, models.FloatField))):
            out.append((f.name, [p['min'], p['max']]))
    return out


def _batch_postable(schema):
    """Names of the settings the batch ⚙ can POST: those the schema declares for the `batch`
    context — or, when it declares none, the element ones (the batch then reuses the element
    modal: enhancer). A prompt is the text of ONE element: no batch modal carries it."""
    declared = {p['name'] for p in schema if 'batch' in (p.get('contexts') or ())}
    return declared or {p['name'] for p in schema if 'item' in (p.get('contexts') or ())}


def _settings_of(item, model, schema):
    """What the settings routes may write on `item`: its schema settings that are model fields."""
    fields = {f.name for f in model._meta.concrete_fields}
    item.refresh_from_db()
    return {p['name']: getattr(item, p['name']) for p in schema if p.get('name') in fields}


class BatchSettingsFollowTheItemRouteTest(TestCase):
    """The ⚙ of a BATCH writes on every daughter what the element route writes on ONE element.

    Measured on 2026-10-02: in six apps the batch view re-wrote the rules of the element route
    next to it (its own reading of the POST, its own validation, its own derived fields) — two
    codes for one rule, and the batch one had lost validations along the way. The factory now
    calls the app's ONE function (`make_batch_views(apply_settings=…)`), or the common
    declarative path. No app is named here: the same payload goes to both routes and the
    outcomes are compared.
    """

    _login_for = ItemSettingsRouteContractTest._login_for

    def test_the_fleet_is_measured(self):
        surfaces = _batch_surfaces()
        self.assertGreaterEqual(len(surfaces), 10, [a for a, *_ in surfaces])
        routeless = sorted(a for a, _m, _s, route in surfaces if route is None)
        self.assertEqual([], routeless, 'apps with batches but no `<app>:batch_update` route')
        stale = sorted(set(BATCH_SETTINGS_STILL_LOCAL) - {a for a, *_ in surfaces})
        self.assertEqual([], stale, 'exemptions naming no measured app')

    def _both_routes(self, app, model, schema, route, payload):
        """Post `payload` to the element route (one lone element) and to the batch route (two
        daughters). Returns the lone element's settings BEFORE, then (status, settings) of the
        lone element and of each daughter AFTER."""
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        user = self._login_for(app)
        lone = _instance(model, user)
        before = _settings_of(lone, model, schema)
        lot, daughters = _lot_de(model, user, 2)
        r_item = self.client.post(reverse(f'{app}:update_settings', args=[lone.pk]), payload)
        r_lot = self.client.post(reverse(route, args=[lot.pk]), payload)
        return (before, (r_item.status_code, _settings_of(lone, model, schema)),
                [(r_lot.status_code, _settings_of(d, model, schema)) for d in daughters])

    def _compare(self, pick_fields, payload_for, must_write):
        """Every setting the batch ⚙ can post, one at a time, on both routes. Returns the
        measured (app, setting) pairs and the exemptions that are no longer needed.
        `must_write`: a setting the element route does not write is not a measure (skipped) ;
        without it, the element route must TURN DOWN the payload (400, nothing written)."""
        measured, diverging = [], {}
        for app, model, schema, route in _batch_surfaces():
            if route is None:
                continue
            postable = _batch_postable(schema)
            for name, values in pick_fields(model, schema):
                if name not in postable:
                    continue
                before, item_outcome, daughter_outcomes = self._both_routes(
                    app, model, schema, route, payload_for(model, name, values))
                if must_write and item_outcome[1] == before:
                    continue
                if not must_write:
                    self.assertEqual((400, before), item_outcome, f'{app}.{name}')
                measured.append((app, name))
                if any(outcome != item_outcome for outcome in daughter_outcomes):
                    diverging.setdefault(app, []).append(
                        f'{name}: element {item_outcome} / batch {daughter_outcomes[0]}')
        for app in sorted(set(diverging) - set(BATCH_SETTINGS_STILL_LOCAL)):
            with self.subTest(app=app):
                self.fail('the batch does not write what the element route writes — '
                          + ' ; '.join(diverging[app]))
        needless = sorted(a for a in BATCH_SETTINGS_STILL_LOCAL
                          if a not in diverging and any(m[0] == a for m in measured))
        return measured, needless

    def test_a_batch_writes_on_each_daughter_what_the_item_route_writes(self):
        def payload(model, name, values):
            default = model._meta.get_field(name).get_default()
            return {name: _posted(next(v for v in values if v != default))}
        measured, needless = self._compare(
            lambda model, schema: _writable_fields(model, schema) + _numeric_fields(model, schema),
            payload, must_write=True)
        with_batches = {a for a, _m, _s, route in _batch_surfaces() if route}
        self.assertEqual(sorted(with_batches), sorted({app for app, _name in measured}),
                         'apps with batches where NO setting could be compared')
        self.assertEqual([], needless, 'exemptions no longer needed — remove them')

    def test_a_setting_of_the_batch_is_a_gesture_of_each_daughter(self):
        from wama.common.models import CardGesture
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        for app, model, schema, route in _batch_surfaces():
            postable = _batch_postable(schema)
            name, values = next((n, v) for n, v in _writable_fields(model, schema) + _numeric_fields(model, schema)
                                if n in postable)
            with self.subTest(app=app, setting=name):
                user = self._login_for(app)
                lot, daughters = _lot_de(model, user, 2)
                self.client.post(reverse(route, args=[lot.pk]),
                                 {name: _posted(next(v for v in values if v != getattr(daughters[0], name)))})
                rows = CardGesture.objects.filter(app=model._meta.app_label, object_type=model.__name__,
                                                  object_id__in=[str(d.pk) for d in daughters])
                self.assertEqual([('settings', 'batch', user.pk)] * 2,
                                 [(r.target, r.place, r.user_id) for r in rows])

    def test_a_value_the_item_route_turns_down_is_turned_down_by_the_batch(self):
        measured, _needless = self._compare(
            _judged_fields, lambda model, name, bad: {name: bad}, must_write=False)
        with_batches = {a for a, _m, _s, route in _batch_surfaces() if route}
        self.assertEqual(sorted(with_batches), sorted({app for app, _name in measured}))

    def test_what_every_daughter_already_holds_is_never_judged(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        measured = []
        for app, model, schema, route in _batch_surfaces():
            names = [n for n in _choice_texts(model, schema) if n in _batch_postable(schema)]
            if not names or route is None:
                continue
            with self.subTest(app=app, setting=names[0]):
                lot, daughters = _lot_de(model, self._login_for(app), 2)
                held = model.objects.filter(pk__in=[d.pk for d in daughters])
                held.update(**{names[0]: 'old'})
                url = reverse(route, args=[lot.pk])
                self.assertEqual(200, self.client.post(url, {names[0]: 'old'}).status_code)
                # Counter-proof : held by ONE of them only, it is a change for the other.
                model.objects.filter(pk=daughters[0].pk).update(
                    **{names[0]: model._meta.get_field(names[0]).get_default()})
                self.assertEqual(400, self.client.post(url, {names[0]: 'old'}).status_code)
            measured.append(app)
        self.assertGreaterEqual(len(measured), 5, measured)

    def test_every_batch_modal_is_the_common_cycle(self):
        """`WamaParams.batchSettingsModal` (2026-12-04) : one ⚙ of a lot for all — it opens from what the
        daughters share (`fillFromBatch`, MODES_QUEUE_UX §5ter), posts only what is changed, says a refusal
        and starts nothing after it. Nine apps had their own, four swallowed the refusal, one posted to an
        address that did not exist. Read in the sources of the app ; twins excluded, they are regenerated."""
        import re
        from pathlib import Path

        from django.apps import apps as django_apps

        from wama.common.app_registry import APP_CATALOG
        missing = []
        for app, *_rest in _batch_surfaces():
            if (APP_CATALOG.get(app) or {}).get('generated_from'):
                continue
            folder = Path(django_apps.get_app_config(app).path)
            source = '\n'.join(s.read_text(encoding='utf-8', errors='replace')
                               for pattern in ('*.js', '*.html') for s in folder.rglob(pattern))
            own = re.findall(r"""context:\s*'batch'|id="\w*[bB]atchSettingsModal"|fillFromBatch\(""", source)
            if 'WamaParams.batchSettingsModal(' not in source or own:
                missing.append((app, own))
        self.assertEqual([], missing)

    def test_no_app_keeps_a_batch_settings_view_of_its_own(self):
        """The copy must not come back: every `<app>:batch_update` IS the factory's view."""
        from django.urls import resolve
        for app, _model, _schema, route in _batch_surfaces():
            if route is None or app in BATCH_SETTINGS_STILL_LOCAL:
                continue
            with self.subTest(app=app):
                view = resolve(reverse(route, args=[1])).func
                self.assertEqual('wama.common.utils.batch_views', view.__module__,
                                 f'{app}: `{view.__name__}` is written in the app')


# ── Hors requête : l'écrivain de la ⚙, lu par le Studio (2026-10-18) ─────────────────────────

class OutsideTheRequestTheSettingsFollowTheItemRouteTest(TestCase):
    """`batch_views.write_element_settings` pose des réglages sur un élément HORS requête — le Studio
    y écrit ceux d'une ÉTAPE de card avant de la lancer (ROUTE §10.6 3.3bis, D2). Il doit écrire
    ce que la route d'élément écrit, pour chaque app, aucune nommée : c'est le même écrivain, celui
    que la fabrique de lot a reçu de l'app."""

    _login_for = ItemSettingsRouteContractTest._login_for

    def test_every_measured_app_has_a_declared_writer(self):
        from wama.common.utils.batch_views import _SETTINGS_WRITERS
        missing = sorted(app for app, model, _s in _surfaces() if model not in _SETTINGS_WRITERS)
        self.assertEqual([], missing, 'apps dont la fabrique n’a inscrit aucun écrivain')

    def test_the_writer_writes_what_the_item_route_writes(self):
        from wama.common.utils.batch_views import write_element_settings
        measured = []
        for app, model, schema in _surfaces():
            for name, values in _writable_fields(model, schema) + _numeric_fields(model, schema):
                user = self._login_for(app)
                by_route, by_writer = _instance(model, user), _instance(model, user)
                value = next((v for v in values if v != model._meta.get_field(name).get_default()),
                             None)
                if value is None:
                    continue
                self.client.post(reverse(f'{app}:update_settings', args=[by_route.pk]),
                                 {name: _posted(value)})
                write_element_settings(by_writer, {name: _posted(value)})   # une CHAÎNE, comme un nœud
                with self.subTest(app=app, setting=name):
                    self.assertEqual(_settings_of(by_route, model, schema),
                                     _settings_of(by_writer, model, schema))
                measured.append(app)
        self.assertGreaterEqual(len(set(measured)), 10, sorted(set(measured)))


class NumericMappingCoercionTest(SimpleTestCase):
    """`param_schema._coerce_mapping` with `numeric_values` (2026-11-25) : numbers bounded by the
    setting, what is not a number dropped, an empty value is a value (« no own threshold »)."""

    SCHEMA = [{'name': 'levels', 'type': 'mapping', 'numeric_values': True, 'min': 0.1, 'max': 1},
              {'name': 'names', 'type': 'mapping'}]

    def test_numbers_are_bounded_and_the_rest_dropped(self):
        from wama.common.utils.param_schema import coerce_schema_values
        out = coerce_schema_values(self.SCHEMA, {'levels': json.dumps(
            {'a': 1.7, 'b': 'x', ' ': 0.3, 'c': '0.04', 'd': 0.35})})
        self.assertEqual({'a': 1.0, 'c': 0.1, 'd': 0.35}, out['levels'])
        self.assertEqual({}, coerce_schema_values(self.SCHEMA, {'levels': '{}'})['levels'])

    def test_counterproof_a_text_mapping_keeps_its_texts(self):
        from wama.common.utils.param_schema import coerce_schema_values
        self.assertEqual({'S0': 'Ana'}, coerce_schema_values(self.SCHEMA, {'names': {'S0': ' Ana ', 'S1': ''}})['names'])
        self.assertIsNone(coerce_schema_values(self.SCHEMA, {'names': '{}'})['names'])


class SeveralValuesOfAnySettingTest(SimpleTestCase):
    """2026-12-26 (Fabien: « la voie 1 […] l'alignement avec ce qu'on a fait pour les modèles en
    modifiant le type de colonne des réglages pour porter plusieurs valeurs ») — a switch, a fixed
    choice or a number whose column keeps a list holds SEVERAL values like the model does
    (`Param.several`, deduced; `WAMA_QUALITE §10.12.1`): each value in the TYPE of its setting, a list
    of one value is that value, and « auto » means « several models » for a catalogue choice only."""

    SCHEMA = [
        {'name': 'level', 'type': 'toggle', 'several': True},
        {'name': 'gate', 'type': 'select', 'several': True,
         'choices': [('auto', 'Auto'), ('on', 'On'), ('off', 'Off')]},
        {'name': 'engine', 'type': 'select', 'several': True, 'options_source': 'catalog'},
        {'name': 'strength', 'type': 'number', 'several': True, 'min': 0, 'max': 1, 'default': 0.5},
        {'name': 'kernel', 'type': 'number', 'several': True, 'min': 1, 'max': 9, 'step': 2,
         'default': 3},
        {'name': 'plain', 'type': 'toggle'},
    ]

    def _column_stub(self, **columns):
        """A model stand-in for `derive_from_model`: real unbound fields, no table."""
        for name, field in columns.items():
            field.set_attributes_from_name(name)

        class _Meta:
            @staticmethod
            def get_field(name):
                return columns[name]
        return type('Stub', (), {'_meta': _Meta})

    def test_a_setting_holds_several_values_where_its_column_keeps_a_list(self):
        from wama.common.utils.param_schema import SEVERAL_TYPES, derive_from_model
        stub = self._column_stub(
            level=models.JSONField(default=False), gate=models.JSONField(default='auto'),
            strength=models.JSONField(default=0.5), classes=models.JSONField(default=list),
            flat=models.BooleanField(default=False), text=models.CharField(max_length=8))
        derived = {p.name: p for p in derive_from_model(
            stub, include=['level', 'gate', 'strength', 'classes', 'flat', 'text'],
            overrides={'level': {'type': 'toggle'}, 'gate': {'type': 'select'},
                       'strength': {'type': 'number'}, 'classes': {'type': 'multiselect'},
                       'text': {'type': 'select'}})}
        self.assertEqual({'level': True, 'gate': True, 'strength': True, 'classes': False,
                          'flat': False, 'text': False},
                         {name: p.several for name, p in derived.items()})
        self.assertNotIn('multiselect', SEVERAL_TYPES)
        self.assertNotIn('mapping', SEVERAL_TYPES)

    def test_each_value_is_read_in_the_type_of_its_setting(self):
        from wama.common.utils.param_schema import coerce_schema_values
        read = lambda data: coerce_schema_values(self.SCHEMA, data)   # noqa: E731
        self.assertEqual({'level': [True, False]}, read({'level': [True, False]}))
        both = read({'level': '["true", "false"]'})['level']
        self.assertEqual([True, False], both)
        self.assertIs(False, both[1], "« without » is the boolean, never the text 'false'")
        self.assertIs(True, read({'level': ['on', 'true']})['level'], 'twice the same value: one')
        self.assertIs(False, read({'level': '[false]'})['level'], 'a list of one value is that value')
        self.assertIs(True, read({'level': 'true'})['level'], 'a value alone, as before')
        self.assertEqual({'strength': [0.3, 1]}, read({'strength': ['0.3', 7]}),
                         'each number bounded by the setting')
        self.assertEqual({'gate': ['on', 'off']}, read({'gate': ['on', 'off']}))

    def test_auto_means_several_models_for_a_catalogue_choice_only(self):
        from wama.common.utils.param_schema import coerce_schema_values
        self.assertEqual({'engine': ['auto']}, coerce_schema_values(self.SCHEMA, {'engine': ['auto']}))
        self.assertEqual({'gate': 'auto'}, coerce_schema_values(self.SCHEMA, {'gate': ['auto']}),
                         'the « auto » of a fixed choice is a value like another')
        self.assertEqual({'gate': ['auto', 'off']},
                         coerce_schema_values(self.SCHEMA, {'gate': ['auto', 'off']}))

    def test_the_door_judges_each_value_and_names_the_one_it_turns_down(self):
        from wama.common.utils.param_schema import schema_refusals
        self.assertEqual({}, schema_refusals(self.SCHEMA, {
            'level': [True, False], 'gate': ['auto', 'off'], 'strength': [0.2, '0.4'],
            'kernel': [3, 5]}))
        self.assertIn('perhaps', schema_refusals(self.SCHEMA, {'level': ['true', 'perhaps']})['level'])
        self.assertIn('never', schema_refusals(self.SCHEMA, {'gate': ['on', 'never']})['gate'])
        self.assertIn('beaucoup', schema_refusals(self.SCHEMA, {'strength': [0.2, 'beaucoup']})['strength'])
        self.assertIn('4', schema_refusals(self.SCHEMA, {'kernel': [3, 4]})['kernel'],
                      'a number off the grid of its setting, in a list as alone')

    def test_counterproof_a_setting_of_one_value_still_takes_one(self):
        from wama.common.utils.param_schema import coerce_schema_values, schema_refusals
        self.assertIn('plain', schema_refusals(self.SCHEMA, {'plain': [True, False]}))
        self.assertIs(True, coerce_schema_values(self.SCHEMA, {'plain': 'true'})['plain'])

    def test_a_closed_list_judges_each_value_before_the_column_keeps_them(self):
        from wama.common.utils.batch_views import _holds, _within_choices
        choices = [('auto', 'Auto'), ('on', 'On'), ('off', 'Off')]
        kept, text = models.JSONField(choices=choices), models.CharField(max_length=8, choices=choices)
        item = type('Item', (), {'_meta': self._column_stub(gate=kept, mode=text)._meta})()
        self.assertTrue(_within_choices(item, 'gate', ['on', 'off']))
        self.assertFalse(_within_choices(item, 'gate', ['on', 'never']))
        self.assertTrue(_within_choices(item, 'gate', 'on'))
        self.assertTrue(_holds(item, 'gate', ['on', 'off']))
        self.assertFalse(_holds(item, 'mode', ['on', 'off']), 'a text column keeps one value')

    def test_the_nightly_gesture_compares_several_values_as_a_list_not_as_a_text(self):
        """2026-12-28 : the ⚙ shows `["a","b"]`, the card holds `["a", "b"]` — one same setting. The
        gesture `<app>.settings` called it a mismatch as soon as the first card held several models."""
        from wama.common.services.ui_smoke import _same_shown_value
        self.assertTrue(_same_shown_value('["a","b"]', '["a", "b"]'))
        self.assertTrue(_same_shown_value('[true,false]', '[true, false]'))
        self.assertFalse(_same_shown_value('["a","b"]', '["a", "c"]'), 'another value stays a mismatch')
        self.assertFalse(_same_shown_value('["a"]', '["a", "b"]'), 'a value lost on the way stays one')
        self.assertFalse(_same_shown_value('["a"', '["a"]'))


class IntervalCoercionTest(SimpleTestCase):
    """`param_schema._coerce_interval` (2026-11-28, the `interval` type — a slider with two
    handles) : two bounds brought inside the setting's, put back in order ; the whole range is
    « no bound » ; the inversion is kept only where the setting declares it."""

    SCHEMA = [{'name': 'span', 'type': 'interval', 'min': 0, 'max': 100, 'invertible': True},
              {'name': 'plain', 'type': 'interval', 'min': 0, 'max': 100}]

    def _of(self, name, raw):
        from wama.common.utils.param_schema import coerce_schema_values
        return coerce_schema_values(self.SCHEMA, {name: raw})[name]

    def test_the_bounds_are_ordered_and_brought_inside_the_setting(self):
        self.assertEqual({'low': 20, 'high': 60}, self._of('span', json.dumps({'low': 60, 'high': 20})))
        self.assertEqual({'low': 0, 'high': 40.5}, self._of('span', {'low': -5, 'high': '40.5'}))
        self.assertEqual({'low': 30, 'high': 100}, self._of('span', {'low': 30}),
                         'a missing bound is the end of the range')
        self.assertEqual({'low': 30, 'high': 100}, self._of('span', {'low': 30, 'high': 'x'}))

    def test_the_whole_range_is_no_bound_and_garbage_is_nothing(self):
        for raw in ('{}', '', {'low': 0, 'high': 100}, {'low': -3, 'high': 250}, 'not json', '[1, 2]'):
            with self.subTest(raw=raw):
                self.assertEqual({}, self._of('span', raw))

    def test_the_inversion_is_kept_only_where_it_is_declared(self):
        self.assertEqual({'low': 20, 'high': 60, 'outside': True},
                         self._of('span', {'low': 20, 'high': 60, 'outside': True}))
        self.assertEqual({'low': 0, 'high': 100, 'outside': True},
                         self._of('span', {'low': 0, 'high': 100, 'outside': 'true'}),
                         'the whole range INVERTED is a value : nothing is kept')
        self.assertEqual({'low': 20, 'high': 60}, self._of('plain', {'low': 20, 'high': 60, 'outside': True}),
                         'counter-proof : a setting that is not invertible drops it')

    def test_a_span_set_on_an_image_keeps_the_time_of_that_image(self):
        """`Param.on_image` (2026-12-05, the zone of the anonymizer) : a bounded span keeps `time`, the time
        of the image where it was set ; « everything » has no image ; a setting that does not declare it
        drops it."""
        from wama.common.utils.param_schema import coerce_schema_values
        schema = [{'name': 'zone', 'type': 'interval', 'min': 0, 'max': 100, 'on_image': True}]
        of = lambda raw: coerce_schema_values(schema, {'zone': raw})['zone']  # noqa: E731
        self.assertEqual({'low': 20, 'high': 60, 'time': 12.5}, of({'low': 20, 'high': 60, 'time': '12.5'}))
        self.assertEqual({'low': 20, 'high': 60}, of({'low': 20, 'high': 60, 'time': -1}), 'no negative time')
        self.assertEqual({'low': 20, 'high': 60}, of({'low': 20, 'high': 60, 'time': 'x'}))
        self.assertEqual({'low': 20, 'high': 60}, of({'low': 20, 'high': 60, 'time': 'inf'}),
                         'an endless time : the base would refuse it')
        self.assertEqual({}, of({'low': 0, 'high': 100, 'time': 3}), 'the whole range has no image')
        self.assertEqual({'low': 20, 'high': 60}, self._of('plain', {'low': 20, 'high': 60, 'time': 3}),
                         'counter-proof : a setting that does not declare it drops it')

    def test_the_zone_of_an_item_is_read_from_the_declared_axes(self):
        """`process_pipeline.item_zone` (2026-12-06) : the spans the schema DECLARES on an axis of the
        image, as the blur reads them (`declared_zone`) — the bounds of the setting kept, a span that
        bounds nothing left out ; no declaration, no zone."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.services.process_pipeline import declared_zone, item_zone
        schema = [{'name': 'other', 'type': 'range', 'image_axis': 'x'},
                  {'name': 'across', 'type': 'interval', 'min': 0, 'max': 200, 'image_axis': 'x', 'on_image': True},
                  {'name': 'down', 'type': 'interval', 'min': 0, 'max': 100, 'image_axis': 'y', 'on_image': True},
                  {'name': 'depth', 'type': 'interval', 'min': 0, 'max': 100},
                  {'name': 'far', 'type': 'interval', 'min': 0.5, 'max': 100, 'image_axis': 'z'}]
        item = SimpleNamespace(across={'low': 20, 'high': 60, 'outside': True, 'time': 3}, down={},
                               depth={'low': 1, 'high': 2}, far={'low': 2, 'high': 10})
        with mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                        return_value={'schemas': {'item': schema}}):
            self.assertEqual({'x': 'across', 'y': 'down', 'z': 'far'}, declared_zone('any'),
                             'the depth is the third edge of the box (2026-12-07)')
            self.assertEqual({'x': {'low': 20.0, 'high': 60.0, 'outside': True, 'min': 0.0, 'max': 200.0}},
                             item_zone('any', item), 'the zone drawn on the image : its plane only')
        with mock.patch('wama.common.utils.param_schema.declared_param_schemas',
                        return_value={'schemas': {'item': schema[3:4]}}):
            self.assertEqual({}, item_zone('any', item), 'counter-proof : nothing declared on an axis')

    def test_a_setting_with_variants_keeps_the_unit_of_its_value_and_its_bounds(self):
        """2026-12-01 (Fabien's decision (a) : the unit of the depth span follows the model) — a
        setting with VARIANTS carries its unit in its value, coerced with the bounds of THAT unit :
        positions from 0 to 100 are never read as metres, an undeclared unit bounds nothing."""
        from wama.common.utils.param_schema import coerce_schema_values
        schema = [{'name': 'span', 'type': 'interval', 'min': 0.5, 'max': 100, 'unit': 'm',
                   'invertible': True, 'variants': {'%': {'min': 0, 'max': 100, 'unit': '%'}}}]

        def of(raw):
            return coerce_schema_values(schema, {'span': raw})['span']
        self.assertEqual({'low': 0.5, 'high': 20, 'unit': 'm'}, of({'low': 0, 'high': 20, 'unit': 'm'}),
                         'metres : brought inside 0.5–100')
        self.assertEqual({'low': 0, 'high': 20, 'unit': '%'}, of({'low': 0, 'high': 20, 'unit': '%'}),
                         'positions : 0 is a bound of their own')
        self.assertEqual({'low': 10, 'high': 20, 'unit': 'm'}, of({'low': 10, 'high': 20}),
                         'a value without a unit is in the unit of the declaration')
        self.assertEqual({}, of({'low': 10, 'high': 20, 'unit': 'ft'}))
        self.assertEqual({}, of({'low': 0, 'high': 100, 'unit': '%'}), 'the whole range, any unit')
        self.assertEqual({'low': 20, 'high': 60, 'outside': True, 'unit': '%'},
                         of({'low': 20, 'high': 60, 'outside': True, 'unit': '%'}))
