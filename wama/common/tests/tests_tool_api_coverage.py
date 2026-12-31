"""THE ASSISTANT'S API FOLLOWS EVERY FUNCTIONAL ADDITION (2026-11-02, Fabien's decision : « l'API doit
être complétée systématiquement à chaque ajout fonctionnel »).

The tool registry (`tool_api.TOOL_REGISTRY`) is THE API : the assistant, the REST API v1, the MCP
server and the Studio runner all derive from it. Until now the guards that held it named the ten
apps by hand (`EveryTriadIsDeclaredTest`, `tests_tool_api_twins`) : an app added afterwards — the
Translator, born from a manifest without its `tool_api` facet — had no tool, and no test said so.
Measured the same day : the Translator had none, and two gestures of EVERY card (⏹ stop, ⚙
settings) had none either.

What is held, DERIVED from what WAMA declares, never from a list of names :
  1. every app of the catalogue (real, twin, born from a manifest) has its triad ;
  2. every gesture the common view factories give a card (`make_item_views`) or a batch
     (`make_batch_views`) maps to the tool that does it — a NEW gesture fails until it is mapped ;
     a gesture without a tool is a declared budget that can only shrink ;
  3. ⏹ and ⚙ through their tools, by the app's own view, under the app guard ;
  4. the tools decide a sandbox app as its page does — one rule (2026-11-02, Fabien's decision) ;
  5. every ACTION ROUTE of WAMA (a path with an `api/` segment) maps to the tool that does it — a
     route without a tool is a declared budget that can only shrink (2026-11-08, Fabien : « si les
     API existent, l'assistant doit pouvoir les utiliser ». Measured that day : 252 such routes,
     the guards above saw none of them ; the format routes of the model manager had no tool) ;
  6. each tool of the model manager posts THE view of its button, with the method it accepts, and
     asks the user's agreement where the page does (2026-11-09 : the whole page, 46 routes) ;
  7. what the model reads of every tool is a whole sentence (2026-11-09 : 44 of 144 were cut) ;
  8. every gesture of the CARD MENU (`queue_dnd_attrs`) maps to its tool — a budget that can only
     shrink (2026-11-18 : « Programmer… » had none, and no guard looked at the menu) ;
  9. every tool has an ORIGIN (registry `tools`) : transverse, or kept by a gate WAMA declares.
The recipe to complete the API is the skill `/api-outils`.
"""
import ast
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama import tool_api as T

#: Apps of the catalogue that have NO tool, each with its reason. Can only SHRINK : an app added to
#: the catalogue never enters it — it gets its triad (`/api-outils`). EMPTY since 2026-11-02.
APPS_WITHOUT_TOOLS = {}

#: Each gesture of the common view factories → the tool that does it (`{app}` : the app's triad),
#: or None when no tool does it yet. Read against the factories themselves (AST) : a gesture they
#: gain without a line here fails `test_every_gesture_of_the_factories_is_mapped`.
GESTURE_TOOLS = {
    'item': {
        'start': 'start_{app}', 'start_all': 'start_{app}', 'clear_all': 'clear_my_queue',
        'stop': 'stop_item', 'delete': 'delete_item', 'duplicate': 'duplicate_item',
        'download': 'get_item_result', 'update_settings': 'update_item_settings',
    },
    # A BATCH : the gestures of its mother card (2026-11-02) — the three ways of setting a whole
    # batch (write, promote one item, realign on the reference) are one tool with one mode each.
    'batch': {
        'batch_start': 'launch_batch', 'batch_update': 'update_batch_settings',
        'batch_promote': 'update_batch_settings', 'batch_realign': 'update_batch_settings',
        'batch_duplicate': 'duplicate_batch', 'batch_delete': 'delete_batch',
        'batch_download': 'get_batch_result', 'batch_status': 'get_batch_state',
    },
}
#: Gestures without a tool. The value of the measure ; LOWER it in the commit that adds a tool.
#: 8 → 0 on 2026-11-02 : the batch tools.
GESTURES_WITHOUT_TOOL_BUDGET = 0

FACTORIES = {'item': ('wama/common/utils/item_views.py', 'make_item_views'),
             'batch': ('wama/common/utils/batch_views.py', 'make_batch_views')}

#: Each gesture of the CARD MENU (`wama_actions.queue_dnd_attrs` — the attribute that carries its
#: route) → the tool that does it, or None (2026-11-18, `WAMA_HARNESS §9` « Plan du 2026-11-18 »,
#: D1). The guard of the action routes only sees paths with an `api/` segment : « Programmer… »
#: (`schedule/`) and the queue gestures were outside every guard. Read against the menu itself,
#: rendered for every app of the catalogue and each of its domains.
CARD_MENU_TOOLS = {
    'data-schedule-url': 'schedule_items',
    'data-selection-processes': 'start_process_on_items',
    'data-dnd-reorder-url': 'reorder_batch_items', 'data-dnd-reorder-queue-url': 'reorder_my_queue',
    'data-dnd-move-url': 'move_item_to_batch', 'data-dnd-remove-url': 'remove_item_from_batch',
    'data-dnd-merge-url': 'merge_items_into_batch',
    'data-result-reference-url': 'set_item_result_file',
    'data-result-import-url': 'set_item_result_file',
    'data-card-active-url': 'set_card_active',
    'data-card-versions-url': 'set_item_versions',
    'data-binders-url': 'file_in_binder', 'data-card-protection-url': 'set_item_protection',
}
#: Card-menu gestures without a tool. The value of the measure ; LOWER it in the commit that adds a
#: tool. 7 on 2026-11-18, when the menu entered the guard : the queue gestures (reorder, move to /
#: out of a batch, merge) and the two result ports (reference, existing result). 7 → 0 on
#: 2026-12-01 (`WAMA_HARNESS §9` T2) : each has its tool.
CARD_MENU_WITHOUT_TOOL_BUDGET = 0


def card_menu_gestures() -> set:
    """The gestures the card menu emits, for every app of the catalogue and each of its domains :
    its attributes that carry a route (`…-url`) or the processes of a selection."""
    import re

    from wama.common.app_registry import APP_CATALOG
    from wama.common.templatetags.wama_actions import queue_dnd_attrs
    from wama.common.utils.app_modes import get_domains
    found = set()
    for app in APP_CATALOG:
        for domain in [None] + [d.get('id') for d in get_domains(app)]:
            html = str(queue_dnd_attrs(app, domain) if domain else queue_dnd_attrs(app))
            found |= {name for name in re.findall(r'(data-[a-z-]+)="', html)
                      if name.endswith('-url') or name == 'data-selection-processes'}
    return found

#: The route → tool declaration and its reader live with the registry (`tool_api.ROUTE_TOOLS`,
#: `action_routes`, 2026-11-16) : the catalogue page and the conformity grid read them too.
from wama.tool_api import ROUTE_TOOLS, action_routes  # noqa: E402

#: Action routes without a tool. The value of the measure ; LOWER it in the commit that adds a tool.
#: Measured on 2026-11-08 when this guard was written : 208 (221 action routes, 13 mapped ; the
#: twins' routes folded onto their source's). Some of them are already done by an existing tool and
#: only lack their line here — map them first. 208 → 162 on 2026-11-09 : the whole model manager.
#: 162 → 152 on 2026-11-16 : the sorting (`WAMA_LLM.md` « fil web n° 46 », point 6) — ten routes an
#: existing tool already did ; the 152 left are sorted there (to extend, to write, the screen's own).
#: 152 → 148 the same day : `list_media_assets` and `list_user_files` extended to what the page reads.
#: 148 → 144 on 2026-11-17 : the option sources of the converter, the imager and the avatarizer.
#: 144 → 145 on 2026-12-01 : `common:memories_reject`, the twin of `memories_approve` — a gesture of
#: the account on « Mes souvenirs », deliberately without a tool like it : the assistant is told
#: THAT a memory waits, never what it says (`WAMA_MEMORY §6`, E1), so it cannot name one to reject.
#: 145 → 143 the same day : the two result ports of the card menu (`set_item_result_file`, T2).
#: 143 → 138 the same day : composing a studio pipeline (D2 / T1) — the palette, a pipeline's
#: graph (saved, declared), saving.
#: 138 → 132 on 2026-12-07 : the File Manager's gestures on a file (`manage_user_file`) and its
#: « Informations » window (`inspect_user_file`).
#: 132 → 123 the same day : the media library — an asset edited or deleted, the prompt keywords,
#: the external banks (search, import).
#: 123 → 117 on 2026-12-15 : the unused files — the « Inutilisés » tab, what a removal frees, and the
#: delete / keep / renew gestures.
#: 117 → 116 on 2026-12-16 : `filemanager:api_remount_shares` RETIRED (`REMOVAL_LEDGER R302`) — it
#: had lost its only caller ; the start script and the administrators' « Exploitation » page run
#: `manage.py remount_shares`, the assistant through `dev_run_operation`. 116 → 115 the same day :
#: the card a file is the result of (`common:api_item_for_path`) is read by `inspect_user_file`.
#: 115 → 97 the same day : the 18 routes only a page's script calls leave the count
#: (`tool_api.PAGE_ONLY_ROUTES`, Fabien : « si elles n'ont d'intérêt qu'en coulisse »).
#: Three of them had NO caller at all : retired the same evening (R307), 15 left — unchanged.
#: 97 → 96 on 2026-12-22 : « Partager… » of an item or a batch (`common:api_partage` → `share_item`).
#: 96 → 95 on 2026-12-23 : « retirer » one share (`common:api_grant_revoke` → `share_item(unshare=…)`,
#: both through `share_removal.request_unshare`).
#: 95 → 94 on 2026-12-25 : « Retirer » a document of the RAG (`common:rag_retirer` →
#: `remove_from_rag`), offered when a removal takes what a RAG document was drawn from.
#: 94 → 92 on 2026-12-29 : the name of a batch (`common:api_batch_label` → `rename_batch`) and what its
#: items keep for themselves (`common:api_batch_own_settings`, said by `get_batch_state`). The visitor's
#: conversation, born the same day, is the assistant's own channel (`ASSISTANT_CHANNEL_ROUTES`).
ROUTES_WITHOUT_TOOL_BUDGET = 92


def factory_gestures(path: str, function: str) -> set:
    """The keys of the dict a view factory RETURNS — its gestures, read in its source."""
    tree = ast.parse((Path(settings.BASE_DIR) / path).read_text(encoding='utf-8'))
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == function:
            returned = [n.value for n in node.body if isinstance(n, ast.Return)]
            value = returned[-1] if returned else None
            if isinstance(value, ast.Name):      # `views = {...}` … `return views`
                value = next((n.value for n in node.body if isinstance(n, ast.Assign)
                              and any(getattr(t, 'id', None) == value.id for t in n.targets)), None)
            if isinstance(value, ast.Dict):
                return {k.value for k in value.keys if isinstance(k, ast.Constant)}
    raise AssertionError(f'{path} : {function} ne rend plus un dict de vues')


class EveryAppHasItsToolsTest(SimpleTestCase):

    def test_every_app_of_the_catalogue_has_its_triad(self):
        from wama.common.app_registry import APP_CATALOG
        measured = T.triad_coverage()
        self.assertEqual(set(APP_CATALOG), set(measured))
        missing = {app: absent for app, absent in measured.items()
                   if absent and app not in APPS_WITHOUT_TOOLS}
        self.assertEqual({}, missing, "une app sans ses outils : la compléter (skill /api-outils)")

    def test_an_exemption_is_still_needed(self):
        for app in APPS_WITHOUT_TOOLS:
            with self.subTest(app=app):
                self.assertNotIn(f'add_to_{app}', T.TOOL_REGISTRY,
                                 f'{app} a ses outils : la retirer de APPS_WITHOUT_TOOLS')


class EveryGestureHasItsToolTest(SimpleTestCase):

    def test_every_gesture_of_the_factories_is_mapped(self):
        for kind, (path, function) in FACTORIES.items():
            with self.subTest(factory=function):
                self.assertEqual(factory_gestures(path, function), set(GESTURE_TOOLS[kind]),
                                 'un geste neuf de la fabrique : lui donner son outil (/api-outils)')

    def test_every_mapped_tool_exists(self):
        for kind, gestures in GESTURE_TOOLS.items():
            for gesture, tool in gestures.items():
                if tool is None:
                    continue
                with self.subTest(gesture=gesture):
                    self.assertIn(tool.format(app='reader'), T.TOOL_REGISTRY)

    def test_the_budget_of_gestures_without_tool_is_exact(self):
        """It FAILS when it keeps a margin too : a margin is a permission to add a gesture
        without its tool."""
        without = [g for gestures in GESTURE_TOOLS.values() for g, t in gestures.items() if t is None]
        self.assertEqual(GESTURES_WITHOUT_TOOL_BUDGET, len(without), without)

    def test_the_new_card_and_batch_tools_are_cross_app_and_state_their_effect(self):
        effects = {'stop_item': 'write', 'update_item_settings': 'write', 'launch_batch': 'write',
                   'rename_batch': 'write',
                   'update_batch_settings': 'write', 'duplicate_batch': 'write',
                   'delete_batch': 'destroy', 'get_batch_state': 'read', 'get_batch_result': 'read'}
        for name, effect in effects.items():
            with self.subTest(tool=name):
                self.assertIsNone(T.app_id_for_tool(name), 'transverse : gardé dans son corps')
                self.assertIsNone(T.tool_role(name), 'never taken for a triad tool')
                self.assertEqual(effect, T.effect_of(name)['effect'])


class EveryCardMenuGestureHasItsToolTest(SimpleTestCase):

    def test_every_gesture_of_the_card_menu_is_mapped(self):
        self.assertEqual(set(CARD_MENU_TOOLS), card_menu_gestures(),
                         'un geste neuf du menu de la card : lui donner son outil (/api-outils)')

    def test_every_mapped_card_menu_tool_exists(self):
        for gesture, tool in CARD_MENU_TOOLS.items():
            if tool is not None:
                with self.subTest(gesture=gesture):
                    self.assertIn(tool, T.TOOL_REGISTRY)

    def test_the_budget_of_card_menu_gestures_without_tool_is_exact(self):
        without = sorted(g for g, t in CARD_MENU_TOOLS.items() if t is None)
        self.assertEqual(CARD_MENU_WITHOUT_TOOL_BUDGET, len(without), without)


class EveryToolHasItsOriginTest(SimpleTestCase):
    """The registry « Outils de l'assistant » (`tools`, 2026-11-18) names every tool by its effect
    and its ORIGIN, read in what WAMA already holds — the catalogue (`sandbox.app_origin` : an app of
    WAMA, a twin, an app born from a manifest) and the identity of the apps outside it
    (`app_identity` : a surface or a pageless tool)."""

    def test_every_tool_is_transverse_or_kept_by_a_known_app(self):
        from wama.common.fact_tags import entries
        unknown = sorted(name for name, e in entries('tools').items() if not e['origin'])
        self.assertEqual([], unknown, "une famille que rien ne nomme : un verbe transverse à nom de "
                                      "triade (TOOL_APP_OVERRIDE à None), ou une surface à "
                                      "enregistrer (`register_surface`)")

    def test_the_origin_is_read_in_the_catalogue_and_the_gates(self):
        from wama.common import registries_builtin as R
        catalogue = {'real_app': {}, 'real_app_01': {'sandbox': True, 'generated_from': 'real_app'},
                     'born_01': {'sandbox': True, 'generated_from': '', 'from_manifest': 'm.json'}}
        with mock.patch.dict('wama.common.app_registry.APP_CATALOG', catalogue, clear=True):
            self.assertEqual(['wama', 'twin', 'born', 'surface', 'transverse', ''],
                             [R.tool_origin(f) for f in ('real_app', 'real_app_01', 'born_01',
                                                         'registries', 'transverse', 'nowhere')])

    def test_the_versioned_fact_leaves_the_sandbox_out_and_says_so(self):
        from wama.common.management.commands.doc_facts import _fait_outils
        tools = {'a': {'origin': 'transverse'}, 'b': {'origin': 'wama'},
                 'c': {'origin': 'twin'}, 'd': {'origin': 'born'}}
        described = {n: {'description': 'x', 'args': {}} for n in tools}
        with mock.patch('wama.common.fact_tags.entries', return_value=tools), \
                mock.patch.object(T, 'tool_descriptions', return_value=described):
            fact = _fait_outils()
        self.assertIn('hors bac à sable : **2**', fact)
        self.assertIn('jumelles du bac à sable', fact)
        self.assertIn("apps nées d'un manifeste", fact)


class EveryToolAnnouncesItsSurfaceSettingsTest(SimpleTestCase):
    """A tool announces the settings of the domains it SERVES — never those of another domain
    (2026-11-18 : the audio tool of the enhancer announced and took five IMAGE settings). The app's
    ONE creator (2026-11-25) announces the settings of every domain it SERVES
    (`tool_api.creator_domains` : those a file arrives in, and since 2026-12-24 those the call
    names — the video of the imager, announced and judged on the IMAGE schema until then) ; since
    D1 (2026-12-14) the app's ONE start and status tools serve each element model through
    `domain`, and announce nothing beyond their signature."""

    def test_a_creator_announces_the_settings_of_every_domain_it_receives_and_only_them(self):
        import inspect

        from wama.common.utils.app_modes import arrival_domains, domain_schema
        described = T.tool_descriptions()
        seen, named_only = [], 0
        for name in T.TOOL_REGISTRY:
            app = T.app_id_for_tool(name)
            if T.tool_role(name) != 'add' or not app or len(T.creator_domains(name, app)) < 2:
                continue
            served = {p['name'] if isinstance(p, dict) else p.name
                      for d in T.creator_domains(name, app) for p in domain_schema(app, d)}
            signature = set(inspect.signature(T.TOOL_REGISTRY[name]).parameters)
            with self.subTest(tool=name):
                self.assertEqual(set(), served - set(described[name]['args']))
                self.assertEqual(set(), set(described[name]['args']) - served - signature)
            seen.append(name)
            named_only += bool(set(T.creator_domains(name, app)) - set(arrival_domains(app)))
        self.assertIn('add_to_enhancer', seen)
        self.assertGreater(named_only, 0, 'non-vacuity : a domain no file designates, served by name')

    def test_an_app_tool_serving_several_element_models_takes_the_domain_and_nothing_else(self):
        import inspect

        from wama.common.utils.app_modes import surface_app
        described = T.tool_descriptions()
        families = {}
        for key in T.TRIAD_SPECS:
            families.setdefault(surface_app(key), set()).add(key)
        seen = 0
        for app, keys in families.items():
            if len(keys) < 2:
                continue
            for name in (f'start_{app}', f'get_{app}_status'):
                signature = set(inspect.signature(T.TOOL_REGISTRY[name]).parameters)
                with self.subTest(tool=name):
                    self.assertIn('domain', signature)
                    self.assertEqual(set(), set(described[name]['args']) - signature)
                seen += 1
            self.assertFalse([k for k in keys if k != app and f'start_{k}' in T.TOOL_REGISTRY],
                             'a domain has no start tool of its own')
        self.assertGreater(seen, 0, 'no app with two element models : the guard would run empty')


class EveryActionRouteHasItsToolTest(SimpleTestCase):

    def test_every_mapped_route_exists_and_so_does_its_tool(self):
        routes = action_routes()
        for route, tool in ROUTE_TOOLS.items():
            with self.subTest(route=route):
                self.assertIn(route, routes, 'route renommée ou retirée : corriger ROUTE_TOOLS')
                # A route may be served by a DEVELOPMENT tool (`dev_*`, the separate surface).
                from wama.common.services import dev_tools, mcp_client
                if mcp_client.is_dev_tool(tool):
                    self.assertIn(tool, dev_tools.DEV_TOOLS)
                else:
                    self.assertIn(tool, T.TOOL_REGISTRY)

    def test_the_budget_of_routes_without_tool_is_exact(self):
        """It FAILS when it keeps a margin too : a margin is a permission to add a route without
        its tool. A new route gets its tool (`/api-outils`) and its line in ROUTE_TOOLS."""
        without = sorted(set(action_routes()) - set(ROUTE_TOOLS))
        self.assertEqual(ROUTES_WITHOUT_TOOL_BUDGET, len(without), without)

    def test_a_route_only_the_page_calls_exists_says_why_and_has_no_tool(self):
        """`PAGE_ONLY_ROUTES` (2026-12-16) leaves the budget only for a route that exists : a
        renamed or retired route would keep the declaration alive and hide its successor."""
        page_only = dict(T.PAGE_ONLY_ROUTES)
        with mock.patch.dict(T.PAGE_ONLY_ROUTES, clear=True):
            every_route = action_routes()
        self.assertTrue(page_only)
        for route, reason in page_only.items():
            with self.subTest(route=route):
                self.assertIn(route, every_route, 'route renommée ou retirée : corriger PAGE_ONLY_ROUTES')
                self.assertNotIn(route, action_routes())
                self.assertNotIn(route, ROUTE_TOOLS, 'une route servie par un outil compte avec lui')
                self.assertTrue(reason.strip())

    def test_the_format_tools_share_the_page_bodies_and_stay_with_developers(self):
        """The routes and the tools read ONE body each (`format_converter`), and a simple user is
        refused by the tools as by the routes (`is_admin_or_dev`)."""
        from wama.model_manager.services import format_converter as F
        with mock.patch.object(F, 'convert_and_backup', return_value={'success': True}) as body, \
                mock.patch.object(T, '_unknown_model_key', return_value=None):
            dev = mock.Mock()
            with mock.patch('wama.accounts.permissions.can_manage_registries', return_value=True):
                self.assertEqual({'success': True}, T.convert_model_format(dev, 'reader:x', 'onnx'))
            body.assert_called_once_with('reader:x', 'onnx', backup_after=True,
                                         delete_source_after_backup=False)
        with mock.patch('wama.accounts.permissions.can_manage_registries', return_value=False):
            for call in (lambda u: T.get_model_formats(u), lambda u: T.convert_model_format(u, 'k')):
                self.assertEqual('forbidden', call(mock.Mock())['error'])
        for name, effect in (('get_model_formats', 'read'), ('convert_model_format', 'write')):
            self.assertEqual(effect, T.effect_of(name)['effect'])


class FormatToolsRefuseAnUnknownKeyTest(TestCase):

    def test_an_unknown_key_is_refused_before_any_disk_discovery(self):
        """A key the catalogue does not carry is refused at once : the resolution's fallback is the
        full disk discovery (2.5 min measured on 2026-11-08 for a mistyped key)."""
        from wama.model_manager.services import format_converter as F
        with mock.patch('wama.accounts.permissions.can_manage_registries', return_value=True), \
                mock.patch.object(F, 'resolve_weight_file') as resolve:
            for call in (lambda: T.get_model_formats(mock.Mock(), 'nope:none'),
                         lambda: T.convert_model_format(mock.Mock(), 'nope:none', 'onnx')):
                self.assertIn('Aucun modèle', call()['error'])
            resolve.assert_not_called()


def _account(username, tier='utilisateur', role=''):
    """An account that PASSES the app guard, never bypasses it : the imager asks for the
    `communication` role (same reason as `tests_tool_api_lectures._utilisateur`)."""
    from django.contrib.auth.models import Group

    from wama.accounts.models import UserProfile
    from wama.accounts.permissions import GROUP_PREFIX
    user = get_user_model().objects.create_user(username, password='x')
    profile, _ = UserProfile.objects.get_or_create(user=user)
    profile.account_tier = tier
    profile.save()
    if role:
        user.groups.add(Group.objects.get_or_create(name=GROUP_PREFIX + role)[0])
    return get_user_model().objects.get(pk=user.pk)


class EveryAnnouncedToolCanRunTest(TestCase):
    """What is ANNOUNCED is what the gate lets the account run (2026-11-18, `WAMA_HARNESS §9`, B0):
    one reading (`permissions.accessible_tools`) for the assistant's turn, the MCP server and
    `/api/v1/tools/`. An administrator has every tool ; an account, the apps it may open. The turn's
    text list announced every tool to everyone while its native list was already filtered."""

    @classmethod
    def setUpTestData(cls):
        cls.plain = _account('announce_plain')
        cls.admin = get_user_model().objects.create_superuser('announce_admin', password='x')

    def test_the_list_is_the_gate_decision_tool_by_tool(self):
        from wama.accounts.permissions import accessible_tools, tool_accessible
        for user in (self.plain, self.admin):
            with self.subTest(user=user.username):
                self.assertEqual([n for n in T.TOOL_REGISTRY if tool_accessible(user, n)],
                                 accessible_tools(user, T.TOOL_REGISTRY))
        self.assertEqual(list(T.TOOL_REGISTRY), accessible_tools(self.admin, T.TOOL_REGISTRY))

    def test_a_tool_that_opens_on_a_level_refusal_says_whom_it_is_reserved_to(self):
        """2026-12-30: a tool refused by its first line was announced to everyone. The mark (`reserved_to`) is what the
        announcement reads; this one compares it with the refusals the code opens on, both ways."""
        import ast
        import inspect

        from wama.accounts.permissions import RESERVED_TO, accessible_tools
        refusals = {'_account_admin_refusal': 'administrator', '_registry_management_refusal': 'registries',
                    'subscription_allowed': 'developer'}
        source, opened = inspect.getsource(T), {}
        for fn in ast.parse(source).body:
            if isinstance(fn, ast.FunctionDef) and fn.name in T.TOOL_REGISTRY:
                for test in (node.test for node in fn.body[:6] if isinstance(node, ast.If)):
                    called = {getattr(n.func, 'id', '') for n in ast.walk(test) if isinstance(n, ast.Call)}
                    opened.update({fn.name: refusals[name] for name in called & set(refusals)})
        self.assertGreater(len(opened), 20)
        self.assertEqual(opened, {name: tool.wama_reserved_to for name, tool in T.TOOL_REGISTRY.items()
                                  if hasattr(tool, 'wama_reserved_to')})
        self.assertLessEqual(set(opened.values()), set(RESERVED_TO))
        self.assertFalse(set(opened) & set(accessible_tools(self.plain, T.TOOL_REGISTRY)))
        for name in opened:
            with self.subTest(tool=name):
                self.assertEqual('forbidden', T.execute_tool(name, {}, self.plain)['error'])

    def _system_prompt(self, user):
        from wama.common.services import assistant_engine
        seen = {}

        def fake_llm(messages, llm_model, provider, user=None, **kwargs):
            seen['system'] = messages[0]['content']
            return 'ok', {'input_tokens': 0, 'output_tokens': 0}

        with mock.patch.object(assistant_engine, '_llm_call', side_effect=fake_llm):
            assistant_engine.run_assistant_turn(user, 'bonjour')
        return seen['system']

    def test_the_turn_announces_what_the_account_can_run(self):
        """Read against the gate, never against an app's name : what it refuses a plain account is
        never announced to it, everything else is ; an administrator is announced every tool."""
        from wama.accounts.permissions import tool_accessible
        refused = [n for n in T.TOOL_REGISTRY if not tool_accessible(self.plain, n)]
        self.assertTrue(refused, 'aucun outil refusé au compte simple : la garde tournerait à vide')
        for user in (self.plain, self.admin):
            prompt = self._system_prompt(user)
            for name in T.TOOL_REGISTRY:
                with self.subTest(user=user.username, tool=name):
                    expected = user is self.admin or name not in refused
                    self.assertEqual(expected, f'- {name}(' in prompt)


class StopAndSettingsToolsTest(TestCase):
    """⏹ and ⚙ by the app's own view — the imager's, as the factory serves it to the ten apps."""

    def setUp(self):
        from wama.imager.models import ImageGeneration
        self.me = _account('coverage_me', role='communication')
        self.other = _account('coverage_other', role='communication')
        self.mine = ImageGeneration.objects.create(user=self.me, prompt='a cat')
        self.theirs = ImageGeneration.objects.create(user=self.other, prompt='a dog')

    def test_stop_marks_a_waiting_item_stopped_and_keeps_it(self):
        out = T.execute_tool('stop_item', {'app': 'imager', 'pk': self.mine.pk}, self.me)
        self.assertNotIn('error', out, out)
        self.mine.refresh_from_db()
        self.assertEqual((True, self.mine.status), (out['stopped'], out['status']))
        self.assertNotEqual('PENDING', self.mine.status)

    def test_settings_are_written_through_the_form_and_only_what_changes(self):
        out = T.execute_tool('update_item_settings',
                             {'app': 'imager', 'pk': self.mine.pk, 'settings': {'steps': '12'}},
                             self.me)
        self.assertNotIn('error', out, out)
        self.mine.refresh_from_db()
        self.assertEqual((12, ['steps']), (self.mine.steps, out['updated']))

    def test_a_composed_setting_arrives_whole(self):
        """2026-12-04 : a list became a repeated field of the form — « face and plate » asked, only the
        last one was left — and a table kept its keys. Every value is ONE field."""
        import json

        from django.http import QueryDict

        from wama.anonymizer.models import Media
        media = Media.objects.create(user=self.me, file='users/1/x.jpg', classes2blur=['person'])
        asked = ['face', 'plate']
        out = T.update_item_settings(self.me, 'anonymizer', media.pk, settings={'classes2blur': asked})
        self.assertNotIn('error', out, out)
        media.refresh_from_db()
        self.assertEqual(asked, media.classes2blur)
        form = QueryDict(mutable=True)
        form.update(T._form_settings({'table': {'a': 1}, 'plain': 3, 'absent': None}))
        self.assertEqual(({'a': 1}, '3', False),
                         (json.loads(form['table']), str(form['plain']), 'absent' in form))

    def test_a_json_text_is_read_as_the_settings_object(self):
        out = T.update_item_settings(self.me, 'imager', self.mine.pk, settings='{"steps": 9}')
        self.assertNotIn('error', out, out)
        self.mine.refresh_from_db()
        self.assertEqual(9, self.mine.steps)

    def test_another_users_item_is_neither_stopped_nor_changed(self):
        T.stop_item(self.me, 'imager', self.theirs.pk)
        T.update_item_settings(self.me, 'imager', self.theirs.pk, settings={'steps': 3})
        self.theirs.refresh_from_db()
        self.assertEqual(('PENDING', None), (self.theirs.status, self.theirs.steps))

    def test_no_settings_and_an_anonymous_caller_are_refused(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.update_item_settings(self.me, 'imager', self.mine.pk))
        self.assertIn('error', T.stop_item(AnonymousUser(), 'imager', self.mine.pk))


class BatchToolsTest(TestCase):
    """The gestures of a batch through their tools — by the view the button posts, on a real app
    (the transcriber : its batch is linked by a row model), and on another user's batch : nothing."""

    def setUp(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.common.utils.preview_registry import PreviewRegistry
        self.me = _account('batch_me', role='recherche')
        self.other = _account('batch_other', role='recherche')
        self.model = PreviewRegistry.get_model('transcriber')
        self.batch, self.items = _lot_de(self.model, self.me, 2)
        self.theirs, _ = _lot_de(self.model, self.other, 1)

    def test_state_and_result_read_the_batch(self):
        state = T.execute_tool('get_batch_state', {'app': 'transcriber', 'batch_id': self.batch.pk},
                               self.me)
        self.assertEqual((2, sorted(i.pk for i in self.items)),
                         (state['total'], sorted(r['id'] for r in state['items'])))
        result = T.get_batch_result(self.me, 'transcriber', self.batch.pk)
        self.assertEqual(('', "Aucun résultat à télécharger pour l'instant."),
                         (result['download_url'], result.get('message')))

    def test_the_state_says_what_the_evaluation_line_of_the_mother_card_says(self):
        """2026-12-29 : a batch that compares models had its table on the page and nothing in the tool
        (measured on a real batch of 17 measured cards). Same reading as the queue
        (`batch_common.lot_measures`) : the measure against the reference, else the agreement, never
        both ; nothing at all for a batch that compares nothing."""
        from wama.common.utils import batch_common
        ask = lambda: T.execute_tool('get_batch_state', {'app': 'transcriber', 'batch_id': self.batch.pk},
                                     self.me)
        self.assertEqual(set(), {'evaluation', 'agreement'} & set(ask()))
        table = {'models': [{'model_label': 'A', 'primary_percent': 12.5}], 'comparable': True}
        groups = {'groups': [{'input': f'{n}.wav'} for n in range(T.AGREEMENT_GROUPS_TOLD + 1)]}
        seen = []
        with mock.patch.object(batch_common, '_batch_evaluation',
                               side_effect=lambda works: seen.append({w.pk for w in works}) or table), \
                mock.patch.object(batch_common, '_batch_agreement', return_value=groups):
            state = ask()
        self.assertEqual((table, False), (state['evaluation'], 'agreement' in state))
        self.assertEqual([{i.pk for i in self.items}], seen, 'the cards of THIS batch, all of them')
        with mock.patch.object(batch_common, '_batch_evaluation', return_value=None), \
                mock.patch.object(batch_common, '_batch_agreement', return_value=groups):
            told = ask()['agreement']
        self.assertEqual((T.AGREEMENT_GROUPS_TOLD, T.AGREEMENT_GROUPS_TOLD + 1),
                         (len(told['groups']), told['total']))

    def test_a_batch_is_named_and_takes_back_its_own_title(self):
        from wama.common.services.batch_identity import label_of
        named = T.execute_tool('rename_batch', {'app': 'transcriber', 'batch_id': self.batch.pk,
                                                'label': 'Essais du mardi'}, self.me)
        self.assertEqual(('Essais du mardi', 'Essais du mardi'), (named.get('title'), label_of(self.batch)))
        T.rename_batch(self.me, 'transcriber', self.batch.pk)
        self.assertEqual('', label_of(self.batch))
        self.assertIn('error', T.rename_batch(self.me, 'transcriber', self.theirs.pk, 'mine'))
        self.assertEqual('', label_of(self.theirs))

    def test_the_state_names_the_settings_an_item_keeps_for_itself(self):
        from wama.common.services import batch_settings
        state = lambda: T.get_batch_state(self.me, 'transcriber', self.batch.pk)
        with mock.patch.object(batch_settings, 'own_settings', return_value={}):
            self.assertNotIn('own_settings', state())
        with mock.patch.object(batch_settings, 'own_settings', side_effect=lambda item, *_a: (
                {'language': batch_settings.PERSONAL} if item.pk == self.items[0].pk else {})):
            self.assertEqual([self.items[0].pk], state()['own_settings']['language'][batch_settings.PERSONAL])

    def test_realign_without_reference_says_so_and_one_gesture_at_a_time(self):
        out = T.update_batch_settings(self.me, 'transcriber', self.batch.pk, realign=True)
        self.assertIn('référence', out['error'])
        self.assertIn('error', T.update_batch_settings(self.me, 'transcriber', self.batch.pk))
        self.assertIn('error', T.update_batch_settings(self.me, 'transcriber', self.batch.pk,
                                                       realign=True, promote_from=self.items[0].pk))

    def test_duplicate_then_delete_with_confirmation(self):
        batch_model = type(self.batch)
        copy = T.execute_tool('duplicate_batch', {'app': 'transcriber', 'batch_id': self.batch.pk},
                              self.me)
        self.assertTrue(copy.get('duplicated'), copy)
        self.assertIn('error', T.delete_batch(self.me, 'transcriber', copy['new_id']))
        self.assertTrue(batch_model.objects.filter(pk=copy['new_id']).exists(), 'not confirmed')
        self.assertTrue(T.delete_batch(self.me, 'transcriber', copy['new_id'], confirm=True)['deleted'])
        self.assertFalse(batch_model.objects.filter(pk=copy['new_id']).exists())

    @mock.patch('celery.app.task.Task.apply_async', return_value=mock.Mock(id='no-task'))
    def test_launch_starts_its_items(self, _no_task):
        out = T.launch_batch(self.me, 'transcriber', self.batch.pk)
        self.assertTrue(out.get('started'), out)

    def test_another_users_batch_is_out_of_reach(self):
        for out in (T.get_batch_state(self.me, 'transcriber', self.theirs.pk),
                    T.delete_batch(self.me, 'transcriber', self.theirs.pk, confirm=True),
                    T.launch_batch(self.me, 'transcriber', self.theirs.pk)):
            self.assertIn('error', out)
        self.assertTrue(type(self.theirs).objects.filter(pk=self.theirs.pk).exists())

    def test_an_app_closed_to_the_account_rejects_its_batch_writes(self):
        """The app guard of a batch WRITE (`_batch_write_refusal`) : the view alone would let the
        owner act, whatever the app's policy — a cycle verb is gated in its body."""
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        closed = _account('batch_closed')                        # no role : the transcriber is closed
        batch, _ = _lot_de(self.model, closed, 1)
        self.assertEqual('forbidden', T.delete_batch(closed, 'transcriber', batch.pk,
                                                     confirm=True).get('error'))
        self.assertTrue(type(batch).objects.filter(pk=batch.pk).exists())

    def test_an_app_without_batches_says_so(self):
        self.assertIn('error', T.get_batch_state(self.me, 'nosuchapp', 1))


class SandboxAppsThroughTheToolsTest(TestCase):
    """ONE rule everywhere (Fabien, 2026-11-02 : « une seule règle partout, un dev ne voit que ses
    propres apps, admin toutes ») : the tools decide as the pages do (`accessible`) — the opening of
    an app to a developer (`AccessGrant`) is held by `accounts.tests.tests_app_access`."""

    REGISTRY = [{'label': 'writer_01', 'generated_from': '', 'created_by': 'coverage_dev'},
                {'label': 'reader_01', 'generated_from': 'reader', 'created_by': ''}]

    def setUp(self):
        from wama.accounts.permissions import DEFAULT_APP_ACCESS
        policy = {'roles': ['ingenierie'], 'min_tier': 'developpeur'}
        # The sandbox registry is GITIGNORED : posed here, so HEAD measures the rule, not the tree.
        for patch in (mock.patch.dict(DEFAULT_APP_ACCESS, {'writer_01': policy, 'reader_01': policy}),
                      mock.patch('wama.common.sandbox.load_registry', return_value=self.REGISTRY)):
            patch.start()
            self.addCleanup(patch.stop)
        self.admin = _account('coverage_admin', 'admin')
        self.dev = _account('coverage_dev', 'developpeur')
        self.other_dev = _account('coverage_other_dev', 'developpeur')

    def test_the_tool_gate_decides_as_the_page(self):
        from wama.accounts.permissions import accessible, tool_accessible
        with mock.patch.dict(T.TOOL_APP_OVERRIDE, {'add_to_writer_01': 'writer_01'}):
            for user, opened in ((self.admin, True), (self.dev, True), (self.other_dev, False)):
                with self.subTest(user=user.username):
                    self.assertEqual(opened, tool_accessible(user, 'add_to_writer_01'))
                    self.assertEqual(opened, accessible(user, 'app', 'writer_01'))
        self.assertFalse(accessible(self.dev, 'app', 'reader_01'), 'created by the command line')
        self.assertTrue(accessible(self.admin, 'app', 'reader_01'))

    def test_the_cycle_verbs_apply_it(self):
        self.assertEqual('forbidden', T.delete_item(self.other_dev, 'writer_01', 1).get('error'))
        self.assertEqual('forbidden', T.stop_item(self.other_dev, 'writer_01', 1).get('error'))


# ── The model manager's gestures (2026-11-09) ────────────────────────────────────────────────────

#: Each route of the model manager's page → the tool call that must reach its view. Read against
#: ROUTE_TOOLS both ways : a route mapped to one of these tools without a call here fails.
VIEW_CALLS = {
    'model_manager:api_memory_stats': ('get_memory_state', {}),
    'model_manager:api_memory_detailed': ('get_memory_state', {'view': 'detailed'}),
    'model_manager:api_tracked_models': ('get_memory_state', {'view': 'resident'}),
    'model_manager:api_idle_models': ('get_memory_state', {'view': 'idle'}),
    'model_manager:api_large_objects': ('get_memory_state', {'view': 'large_objects'}),
    'model_manager:api_memory_snapshot': ('get_memory_state', {'view': 'snapshot'}),
    'model_manager:api_debug_stats': ('get_memory_state', {'view': 'raw'}),
    'model_manager:api_cleaner_status': ('get_memory_state', {'view': 'cleaner'}),
    'model_manager:api_services': ('get_memory_state', {'view': 'services'}),
    'model_manager:api_service_control': ('control_service', {'service': 'tts_service', 'action': 'start'}),
    'model_manager:api_disk_space': ('get_disk_space', {}),
    'model_manager:api_check_disk_space': ('get_disk_space', {'required_gb': 12}),
    'model_manager:api_catalog_stats': ('get_model_catalog_state', {}),
    'model_manager:api_sync_logs': ('get_model_catalog_state', {'view': 'sync_logs'}),
    'model_manager:api_diagnose_models': ('get_model_catalog_state', {'view': 'diagnose'}),
    'model_manager:api_models_list': ('get_model_catalog_state', {'view': 'discovered'}),
    'model_manager:api_watcher_status': ('get_model_catalog_state', {'view': 'watcher'}),
    'model_manager:api_backup_status': ('get_backup_state', {}),
    'model_manager:api_backup_list': ('get_backup_state', {'view': 'list'}),
    'model_manager:api_backup_models_progress': ('get_backup_state', {'view': 'models_mirror'}),
    'model_manager:api_backup_media_progress': ('get_backup_state', {'view': 'media_mirror'}),
    'model_manager:api_prospect_assess_progress': ('get_model_evaluation_progress', {}),
    'model_manager:api_sync_benchmarks_progress': ('get_model_evaluation_progress',
                                                   {'kind': 'benchmarks'}),
    'model_manager:api_manifest_proposals': ('list_model_proposals', {}),
    'model_manager:api_model_options': ('list_model_choices', {'task': 'text-to-speech'}),
    'model_manager:api_unload_model': ('free_memory', {'action': 'unload', 'model_key': 'a:b',
                                                       'confirm': True}),
    'model_manager:api_cleanup_idle': ('free_memory', {'action': 'idle'}),
    'model_manager:api_aggressive_cleanup': ('free_memory', {'action': 'all', 'confirm': True}),
    'model_manager:api_clear_gpu': ('free_memory', {'action': 'gpu', 'confirm': True}),
    'model_manager:api_clear_gpu_cache': ('free_memory', {'action': 'gpu_cache'}),
    'model_manager:api_force_gc': ('free_memory', {'action': 'gc'}),
    'model_manager:api_vram_grant': ('free_gpu_for_item', {'app': 'imager', 'item_id': 1,
                                                           'confirm': True}),
    'model_manager:api_cleaner_start': ('control_memory_cleaner', {'action': 'start'}),
    'model_manager:api_cleaner_stop': ('control_memory_cleaner', {'action': 'stop'}),
    'model_manager:api_cleaner_configure': ('control_memory_cleaner',
                                            {'action': 'configure', 'idle_threshold_s': 600}),
    'model_manager:api_watcher_control': ('control_model_watcher', {'action': 'stop'}),
    'model_manager:api_backup_db': ('start_backup', {'target': 'database', 'confirm': True}),
    'model_manager:api_backup_models_start': ('start_backup', {'target': 'models', 'confirm': True}),
    'model_manager:api_backup_media_start': ('start_backup', {'target': 'media', 'confirm': True}),
    'model_manager:api_backup_model': ('start_backup', {'target': 'model', 'model_key': 'a:b',
                                                        'confirm': True}),
    'model_manager:api_sync_models': ('sync_model_catalog', {}),
    'model_manager:api_prospect_assess': ('assess_proposed_models', {'confirm': True}),
    'model_manager:api_sync_benchmarks': ('sync_model_benchmarks', {}),
    'model_manager:api_prospect_reject': ('reject_proposed_model', {'model_key': 'a:b',
                                                                    'confirm': True}),
    'model_manager:api_model_uninstall': ('uninstall_model', {'model_key': 'a:b', 'confirm': True}),
    'model_manager:api_model_measure': ('measure_model', {'model_key': 'a:b', 'dry_run': True}),
}
#: The tools that post a view of the page. The route `api_unload_model_by_id` shares the unload
#: body : the tool posts `api_unload_model`, the page's « Décharger ».
MODEL_MANAGER_VIEW_TOOLS = {tool for tool, _args in VIEW_CALLS.values()}
VIEW_ROUTE_ALIASES = {'model_manager:api_unload_model_by_id': 'model_manager:api_unload_model'}


def allowed_methods(view) -> set:
    """The HTTP methods a view accepts, read from its `require_http_methods` wrapper — the list it
    closes over, reached through the `__wrapped__` chain of the decorators."""
    while view is not None:
        for cell in (getattr(view, '__closure__', None) or ()):
            value = cell.cell_contents
            if isinstance(value, (list, tuple)) and value and all(
                    isinstance(m, str) and m.isupper() for m in value):
                return set(value)
        view = getattr(view, '__wrapped__', None)
    return set()


class EveryToolDescriptionIsAWholeSentenceTest(SimpleTestCase):
    """What the model reads of a tool (the prompt's list, the MCP server) is its docstring's first
    PARAGRAPH (`_doc_summary`). It was the first physical LINE until 2026-11-09 : docstrings wrap at
    100 columns, and 44 tools of 144 showed the model a sentence cut in the middle."""

    def test_each_description_ends_as_a_sentence_and_holds_no_section(self):
        for name, meta in T.tool_descriptions().items():
            text = meta['description']
            with self.subTest(tool=name):
                self.assertTrue(text and text[-1] in '.!?)»`"\'', text[-80:])
                self.assertNotRegex(text, r'\b(Args|Returns):')

    def test_the_summary_stops_at_the_first_blank_line_or_section(self):
        def tool():
            """First line of a sentence
            that goes on.

            Second paragraph.
            """
        def packed():
            """One sentence.
            Args:
                x: y.
            """
        self.assertEqual('First line of a sentence that goes on.', T._doc_summary(tool))
        self.assertEqual('One sentence.', T._doc_summary(packed))


class ModelManagerToolsReachTheirViewTest(SimpleTestCase):
    """Each tool posts THE view of the page's button — the route ROUTE_TOOLS names, with the method
    that view accepts, a JSON body for a POST (the views read `request.body`)."""

    def _reached(self, tool, args):
        calls = []

        def fake_call_view(user, view, args_=(), kwargs=None, **kw):
            calls.append((view, kw))
            return 200, {'success': True}
        with mock.patch.object(T, '_call_view', side_effect=fake_call_view), \
                mock.patch.object(T, '_unknown_model_key', return_value=None), \
                mock.patch.object(T, '_refus_app', return_value=None), \
                mock.patch('wama.accounts.permissions.can_manage_registries', return_value=True), \
                mock.patch('wama.accounts.permissions.is_admin_tier', return_value=True):
            out = getattr(T, tool)(mock.Mock(is_authenticated=True), **args)
        return out, calls

    def test_every_call_reaches_its_route_with_the_method_the_view_accepts(self):
        from django.urls import resolve, reverse
        for route, (tool, args) in VIEW_CALLS.items():
            with self.subTest(route=route):
                self.assertEqual(tool, ROUTE_TOOLS.get(route), 'VIEW_CALLS and ROUTE_TOOLS disagree')
                out, calls = self._reached(tool, args)
                self.assertNotIn('error', out, out)
                self.assertEqual(1, len(calls), calls)
                view, kw = calls[0]
                self.assertIs(resolve(reverse(route)).func, view)
                method = kw.get('method', 'post').upper()
                self.assertIn(method, allowed_methods(view))
                self.assertEqual(method == 'POST', kw.get('json_body'))

    def test_every_route_of_these_tools_has_its_call(self):
        for route, tool in ROUTE_TOOLS.items():
            if tool in MODEL_MANAGER_VIEW_TOOLS:
                with self.subTest(route=route):
                    self.assertIn(VIEW_ROUTE_ALIASES.get(route, route), VIEW_CALLS)

    def test_a_simple_user_is_refused_every_management_tool(self):
        with mock.patch('wama.accounts.permissions.can_manage_registries', return_value=False), \
                mock.patch.object(T, '_call_view') as reached:
            for route, (tool, args) in VIEW_CALLS.items():
                if T.TOOL_APP_OVERRIDE.get(tool) != 'registries':
                    continue
                with self.subTest(tool=tool):
                    self.assertEqual('forbidden', getattr(T, tool)(mock.Mock(), **args).get('error'))
            reached.assert_not_called()

    def test_a_gesture_the_page_confirms_is_refused_without_the_agreement(self):
        for route, (tool, args) in VIEW_CALLS.items():
            if not args.get('confirm'):
                continue
            with self.subTest(route=route):
                out, calls = self._reached(tool, {**args, 'confirm': False})
                self.assertIn('confirm=true', out.get('error', ''))
                self.assertEqual([], calls)

    def test_the_effects_are_declared(self):
        reads = {'get_memory_state', 'get_disk_space', 'get_model_catalog_state', 'get_backup_state',
                 'get_model_evaluation_progress', 'list_model_proposals', 'list_model_choices'}
        destroys = {'reject_proposed_model', 'uninstall_model'}
        for tool in MODEL_MANAGER_VIEW_TOOLS:
            with self.subTest(tool=tool):
                expected = 'read' if tool in reads else 'destroy' if tool in destroys else 'write'
                self.assertEqual(expected, T.effect_of(tool)['effect'])


class ModelManagerToolsOnTheRealViewsTest(TestCase):
    """The tools through the REAL views, their bodies stubbed at the service seam."""

    def setUp(self):
        self.admin = _account('mm_tools_admin', 'admin')
        self.dev = _account('mm_tools_dev', 'developpeur')
        self.user = _account('mm_tools_user')

    def test_a_proposal_is_decided_by_an_administrator_only_and_says_the_rest_of_the_route(self):
        """The common tool (`decide_pending`) through the gesture of the page : the whole report."""
        import wama.common.services.backend_proposals as B
        waiting = [{'file': 'backend_x.json', 'model_key': 'a:b', 'module': 'x', 'checks': {}}]
        step = {'next_step': 'trial', 'human_gesture': 'validate', 'route_remaining': ['trial', 'app']}
        with mock.patch.object(B, 'pending', return_value=waiting), \
                mock.patch.object(B, 'refusals', return_value=[]), \
                mock.patch.object(B, 'reject', return_value=True) as reject, \
                mock.patch.object(B, 'apply', return_value={'applied': True, 'written': 'w',
                                                            'model_key': 'a:b'}) as applied, \
                mock.patch('wama.model_manager.views._integration_next_step', return_value=step):
            told = T.decide_pending(self.dev, 'backend', 'backend_x.json', False)
            self.assertIs(False, told['done'], 'a developer proposes, never decides')
            self.assertIn('un administrateur', told['reason'], 'said before any agreement is asked for')
            asked = T.decide_pending(self.admin, 'backend', 'backend_x.json', True)
            self.assertIn('confirm=true', asked['error'], 'it WRITES a module')
            self.assertTrue(asked['inspect_url'])
            reject.assert_not_called()
            applied.assert_not_called()

            def decide(accept):
                return T.decide_pending(self.admin, 'backend', 'backend_x.json', accept, confirm=True)
            self.assertEqual({'done': True}, decide(False))
            done = decide(True)
            applied.return_value = {'applied': False, 'errors': ['does not compile']}
            failed = decide(True)
        self.assertEqual((True, 'w', step), (done['done'], done['written'], {k: done[k] for k in step}))
        self.assertEqual((False, 'does not compile'), (failed['done'], failed['reason']))
        reject.assert_called_once_with('backend_x.json', self.admin)

    def test_shared_weights_ask_a_second_agreement_with_what_they_carry(self):
        from wama.model_manager.services import model_installer
        sharing = {'ok': False, 'needs_confirmation': True, 'error': 'poids partagés',
                   'sharing': ['reader:x'], 'dependents': []}
        with mock.patch.object(T, '_unknown_model_key', return_value=None), \
                mock.patch.object(model_installer, 'uninstall_model', return_value=sharing) as body:
            out = T.uninstall_model(self.dev, 'reader:y', confirm=True)
        self.assertEqual((True, ['reader:x']), (out['needs_confirmation'], out['sharing']))
        body.assert_called_once_with('reader:y', include_shared=False, via='model_manager',
                                     withdraw=True)

    def test_free_gpu_for_an_item_of_someone_else_is_refused(self):
        from wama.common.services import resource_governor
        from wama.imager.models import ImageGeneration
        owner = _account('mm_tools_owner', role='communication')
        stranger = _account('mm_tools_stranger', role='communication')
        item = ImageGeneration.objects.create(user=owner, prompt='a cat')
        with mock.patch.object(resource_governor, 'grant_release', return_value=True) as grant:
            self.assertIn('error', T.free_gpu_for_item(stranger, 'imager', item.pk, confirm=True))
            grant.assert_not_called()
            out = T.free_gpu_for_item(owner, 'imager', item.pk, confirm=True)
        self.assertTrue(out.get('success'), out)
        grant.assert_called_once_with('imager', item.pk, user_id=owner.pk)

    def test_the_model_choices_are_open_to_any_account_but_not_to_a_visitor(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertIn('error', T.list_model_choices(AnonymousUser(), task='text-to-speech'))
        with mock.patch('wama.model_manager.services.get_registry_models',
                        return_value=([('m', 'M')], [])):
            out = T.list_model_choices(self.user, task='text-to-speech')
        self.assertNotIn('error', out, out)

    def test_the_cleanup_buttons_unload_in_every_process(self):
        """« Clean Idle », « Aggressive » and « Clear GPU » — human gestures — reach the models of
        the workers through the tenants' channel ; from gunicorn they unloaded none (2026-11-09)."""
        from wama.common.services import resource_governor as gov
        idle = [{'model_key': 'reader:ocr', 'vram_gb': 2.0, 'idle_seconds': 900,
                 'idle_minutes': 15, 'jamais_utilise': False, 'owner': 'x'}]
        stats = {'cpu_info': None, 'gpu_info': None, 'system_info': None}
        # The test process never touches the card : CUDA is said absent, the monitor stubbed.
        with mock.patch('torch.cuda.is_available', return_value=False), \
                mock.patch('wama.model_manager.views.SystemMonitor.get_model_manager_stats',
                           return_value=stats), \
                mock.patch.object(gov, 'idle_models', return_value=idle), \
                mock.patch.object(gov, 'resident_models', return_value={'reader:ocr': 2.0}), \
                mock.patch.object(gov, 'unload_resident', return_value=(True, 'ok')) as channel:
            for args in ({'action': 'idle'}, {'action': 'all', 'confirm': True},
                         {'action': 'gpu', 'confirm': True}):
                with self.subTest(**args):
                    channel.reset_mock()
                    self.assertNotIn('error', T.free_memory(self.dev, **args))
                    channel.assert_called_with('reader:ocr')


class EveryCreatorTakesAnAddressTest(TestCase):
    """WHAT A CARD'S DEPOSIT TAKES, ITS TOOL TAKES (2026-11-16). The guards above hold that a tool
    EXISTS for each gesture ; none compared what it ACCEPTS. Measured on the web thread of
    2026-11-14 : eleven item models declare an address input (`WAMA_INGEST`), every creator
    refused one by « Fichier introuvable : <url> », and the assistant concluded WAMA cannot
    download. One rule, in one place : `_local_input` (by `_port_file`, the creator derived from the
    card — `_receive` is retired since 2026-11-26, R250)."""

    URL = 'https://example.org/song.mp3'
    #: Creators that take a file argument and no address, each with its reason. Can only shrink.
    DECLARED_GAPS = {
        'add_to_media_library': "registers a file ALREADY in the user's space as an asset ; an "
                                "address enters the library by its providers' download",
    }

    def test_no_creator_designates_beside_the_deposit_of_its_card(self):
        """By AST : `designate` is called NOWHERE in `tool_api` (2026-11-26). The creator derived from
        the card (`_card_creator`) downloads an address (`_local_input`), checks the designation, and
        posts it to the card's deposit view, which receives it (`media_paths.received_work`) — a
        creator designating by itself would be a second reception beside the card's."""
        tree = ast.parse((Path(settings.BASE_DIR) / 'wama' / 'tool_api.py').read_text(encoding='utf-8'))
        callers = set()
        for function in ast.walk(tree):
            if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for node in ast.walk(function):
                if isinstance(node, ast.Call) and getattr(node.func, 'id', None) == 'designate':
                    callers.add(function.name)
        self.assertEqual(set(), callers)

    def test_every_creator_tells_the_model_what_a_file_may_be_and_that_it_starts_nothing(self):
        """2026-12-15 : the creator derived from the card takes a path, a connected folder's
        `mounts/…`, an address or a library asset's name — the hand-written tools said so on their
        `file_path` argument, the derived one said it only in a docstring the model never reads
        (the role sentence replaces it, `_tool_sentence`). Whatever the app, the model is told."""
        from wama.common.app_registry import holds_several
        described = T.tool_descriptions()
        creators = [name for name in T.TOOL_REGISTRY
                    if getattr(T.TOOL_REGISTRY[name], 'wama_ports', None)]
        self.assertTrue(creators)
        seen_file = seen_text_only = False
        for name in creators:
            ports = T.TOOL_REGISTRY[name].wama_ports
            sentence = described[name]['description']
            with self.subTest(tool=name):
                self.assertIn('start_', sentence)
                file_ports = [p['id'] for p in ports if not T._is_text_port(p)]
                for said in ('mounts/', 'http(s)', 'médiathèque'):
                    # Said for a FILE port, never promised to an app that takes only text.
                    self.assertEqual(bool(file_ports), said in sentence, said)
                for p in ports:
                    self.assertIn(f"`{p['id']}`", sentence)
                    if holds_several(p):
                        self.assertIn('une liste', sentence)
                seen_file |= bool(file_ports)
                seen_text_only |= not file_ports
        self.assertTrue(seen_file and seen_text_only, 'both kinds of creator must be read')

    def test_one_card_keeps_the_files_in_one_call_and_posts_the_choice(self):
        """« Une seule card » (2026-12-28) from the assistant : the switch of the deposit zone, on every
        creator whose card shows it ; without it, one element per file, as before."""
        from wama.common.utils.gathered_files import gathering
        creators = {n: T.TOOL_REGISTRY[n].wama_ports for n in T.TOOL_REGISTRY
                    if getattr(T.TOOL_REGISTRY[n], 'wama_ports', None)}
        offered = [n for n in creators if 'one_card' in T.tool_arg_names(n)]
        self.assertTrue(offered)
        for name, ports in creators.items():
            with self.subTest(tool=name):
                expected = any(gathering(name[len('add_to_'):], p) and not T._is_text_port(p) for p in ports)
                self.assertEqual(expected, name in offered)
        name = offered[0]
        port = next(iter(T.arrival_arguments(name)))
        together = {port: ['a', 'b'], 'one_card': True}
        self.assertIsNone(T._arrival(name, together))
        self.assertEqual(['a', 'b'], together[port])
        self.assertEqual((port, ['a', 'b']), T._arrival(name, {port: ['a', 'b']}))

    def test_a_path_is_left_alone_and_an_address_follows_the_mode_of_its_app(self):
        from wama.common.utils import source_ingest
        user = mock.Mock()
        with mock.patch.object(source_ingest, 'download_to_user',
                               return_value='users/1/temp/song.mp3') as download:
            self.assertEqual('users/1/temp/a.wav', T._local_input('users/1/temp/a.wav', user, 'reader'))
            self.assertIsNone(T._local_input(None, user, 'reader'))
            download.assert_not_called()
            for app, mode in (('transcriber', 'audio'), ('describer', 'smart'), ('converter', 'media')):
                with self.subTest(app=app):
                    self.assertEqual('users/1/temp/song.mp3', T._local_input(f' {self.URL} ', user, app))
                    download.assert_called_with(user, self.URL, mode)
            T._local_input(self.URL, user, 'avatarizer', 'media')
            download.assert_called_with(user, self.URL, 'media')

    def test_a_failed_download_is_turned_down_naming_the_address(self):
        from wama.common.utils import source_ingest
        from wama.common.utils.media_paths import InputRefused
        with mock.patch.object(source_ingest, 'download_to_user', side_effect=RuntimeError('HTTP 403')):
            with self.assertRaises(InputRefused) as refused:
                T._local_input(self.URL, mock.Mock(), 'reader')
        self.assertIn(self.URL, str(refused.exception))
        self.assertIn('HTTP 403', str(refused.exception))
        self.assertNotIn('introuvable', str(refused.exception))

    def _stopped_at_the_address(self, call):
        """The creator, its download replaced by a refusal : it must have ASKED for the address,
        and say the refusal — never « Fichier introuvable »."""
        from wama.common.utils import source_ingest
        with mock.patch.object(source_ingest, 'download_to_user',
                               side_effect=RuntimeError('stopped here')) as download:
            out = call()
        self.assertTrue(download.called, 'the address never reached the download')
        self.assertEqual(self.URL, download.call_args.args[1])
        self.assertIn('stopped here', out.get('error', ''), out)

    def test_every_file_port_of_every_creator_downloads_an_address(self):
        """Derived from the registry : EVERY file port of every `add_to_<app>` (its signature, one
        argument per port of the card — `_card_creator`), the secondary ones too (the melody of the
        composer, the audio of the avatarizer, the result of the transcriber). Since 2026-12-15 the
        address a CARD keeps by URL (`T._card_address`) is not downloaded in the turn — it is born
        as the element's source, the next test holds it ; every other port still downloads."""
        import inspect

        from wama.common.utils.app_modes import INPUT_TYPES
        from wama.common.utils.gathered_files import ONE_CARD_FIELD
        user = _account('address_user', 'admin')
        seen = []
        for name, tool in sorted(T.TOOL_REGISTRY.items()):
            if not name.startswith('add_to_') or name in self.DECLARED_GAPS:
                continue
            ports = [p for p, spec in inspect.signature(tool).parameters.items()
                     if p not in ('user', 'domain', ONE_CARD_FIELD) and spec.kind is spec.KEYWORD_ONLY
                     and (INPUT_TYPES.get(p) or {}).get('kind') != 'text']
            for port in ports:
                if _kept_by_the_card(name, tool, port, self.URL):
                    continue
                seen.append((name, port))
                with self.subTest(tool=name, port=port):
                    self._stopped_at_the_address(lambda: tool(user, **{port: self.URL}))
        self.assertGreaterEqual(len({name for name, _ in seen}), 10, seen)

    def test_an_address_the_card_keeps_is_born_as_the_source_and_downloaded_off_the_turn(self):
        """2026-12-15 (Fabien : « il faut combler le trou pour les adresses ») — derived from the
        registry : for EVERY creator and every port whose card keeps an address (`_card_address`, the
        reading of the card's own declaration `source_ingest.port_url_source`), the element is born
        with the address in the source its model declares (`WAMA_INGEST`), WITHOUT any download in
        the call, and the common ingest is queued for it — the one that records its `url` origin.
        Both forms of card are exercised : the one that CREATES (a one-line lot) and the one that
        JOINS (the declared field, with the other ports)."""
        from wama.common.utils.detail_registry import DetailRegistry
        user = _account('address_source_user', 'admin')
        seen = {True: set(), False: set()}
        skipped = {}
        no_download = AssertionError('téléchargement DANS le tour')
        with _the_tools_world():
            for name, tool in sorted(T.TOOL_REGISTRY.items()):
                if not name.startswith('add_to_') or name in self.DECLARED_GAPS:
                    continue
                for port in [p['id'] for p in getattr(tool, 'wama_ports', None) or ()]:
                    # An address of a nature this port's card takes (the image of a card of images).
                    url, address = next(((u, a) for u in (self.URL, *self.SAMPLES.values())
                                         if (a := _kept_by_the_card(name, tool, port, u))), ('', None))
                    if not address:
                        continue
                    with self.subTest(tool=name, port=port):
                        # The queue is read once the commit callbacks have run (the ingest receiver).
                        with mock.patch('wama.common.utils.source_ingest.download_to_user',
                                        side_effect=no_download), \
                                mock.patch('wama.common.utils.source_ingest._download',
                                           side_effect=no_download), \
                                mock.patch('wama.common.tasks.ingest_source_task.delay') as delay, \
                                self.captureOnCommitCallbacks(execute=True):
                            out = tool(user, **{port: url})
                        if not address['lot'] and str(out.get('error', '')).startswith('Ajout à'):
                            # A card that JOINS may need its other inputs too (the avatarizer's avatar) :
                            # its deposit view says so, and still nothing was downloaded in the call.
                            skipped[name] = out['error']
                            continue
                        self.assertNotIn('error', out, out)
                        self.assertEqual(url, out.get('downloading'), out)
                        model = DetailRegistry.get(out['surface'])['model']
                        element = model.objects.get(pk=out['item_id'])
                        spec = model.WAMA_INGEST
                        self.assertEqual(url, getattr(element, spec.get('source', 'source_url')))
                        self.assertFalse(getattr(element, spec['target']), 'downloaded in the call')
                        delay.assert_any_call(model._meta.app_label, model._meta.model_name, element.pk)
                        seen[address['lot']].add(name)
        self.assertTrue(seen[True] and seen[False],
                        f'both forms of card must be read : {seen} ; skipped : {skipped}')

    # One address per nature `url_nature` reads from the path, and one it cannot read.
    SAMPLES = {'audio': 'https://example.org/a/voice.wav', 'image': 'https://example.org/a/face.png',
               'video': 'https://example.org/a/clip.mp4', 'document': 'https://example.org/a/page.html'}
    UNREAD = 'https://example.org/download?id=3'

    def test_only_the_card_s_principal_port_keeps_an_address_of_its_nature(self):
        """Counter-checks of `_card_address`, derived from the registry (no app named — AGENTS.md,
        « un test est générique ») : on every card, ONE shown port at most keeps an address — the
        PRINCIPAL one, where the card offers the URL (`input_slots`) ; an address of a nature the card
        does not take goes to the sas, where the file's nature is judged ; and an address whose nature
        only the download will tell, given with no domain to an app of SEVERAL cards, goes to the sas
        too — the card never guesses its domain (2026-12-16)."""
        from wama.common.templatetags.wama_actions import input_slots
        from wama.common.utils.app_modes import get_domains
        from wama.common.utils.url_ingest import url_nature
        for nature, url in self.SAMPLES.items():
            self.assertEqual(nature, url_nature(url))
        self.assertEqual('', url_nature(self.UNREAD))
        other_port_left = foreign_nature_left = several_cards = 0
        import wama.common.app_registry as registry

        def types_of(app, domain, port_id):
            return next((p.get('types') for p in registry.card_input_ports(app, domain or None)
                         if p.get('id') == port_id), None) or ()
        with _the_tools_world():
            for name, tool in sorted(T.TOOL_REGISTRY.items()):
                if not name.startswith('add_to_') or name in self.DECLARED_GAPS:
                    continue
                app = name[len('add_to_'):]
                by_id = {p['id']: p for p in getattr(tool, 'wama_ports', None) or ()}
                served = [d.get('id') for d in get_domains(app)]
                keeping = {}
                for port in by_id:
                    for nature, url in self.SAMPLES.items():
                        address = _kept_by_the_card(name, tool, port, url)
                        if address is None:
                            continue
                        shown = {s['id']: s for s in input_slots(app, address['domain'] or None)}
                        principal = next(s for s in shown.values() if s.get('primary'))
                        taken = types_of(app, address['domain'], principal['id'])
                        with self.subTest(tool=name, port=port, nature=nature):
                            self.assertEqual(principal['url'], address['field'])
                            self.assertIn(nature, taken)
                        if port in shown:
                            keeping.setdefault(address['domain'], set()).add(port)
                        for foreign, other in self.SAMPLES.items():
                            if foreign not in taken and foreign not in (by_id[port].get('types') or ()):
                                with self.subTest(tool=name, port=port, foreign=foreign):
                                    self.assertIsNone(_kept_by_the_card(name, tool, port, other))
                                foreign_nature_left += 1
                    if len(served) > 1:
                        several_cards += 1
                        with self.subTest(tool=name, port=port, unread=True):
                            self.assertIsNone(_kept_by_the_card(name, tool, port, self.UNREAD))
                    elif served:
                        # An address whose nature only the download will tell, on a port the card SHOWS
                        # but is not its principal one : the PORT alone decides — never the nature.
                        slots = input_slots(app, served[0])
                        if port in {s['id'] for s in slots} and not any(
                                s['id'] == port and s.get('primary') for s in slots):
                            other_port_left += 1
                            with self.subTest(tool=name, port=port, unread='not principal'):
                                self.assertIsNone(_kept_by_the_card(name, tool, port, self.UNREAD))
                for domain, ports in keeping.items():
                    with self.subTest(tool=name, domain=domain):
                        self.assertEqual(1, len(ports), ports)
        # None of the three rules may hold vacuously.
        self.assertTrue(other_port_left and foreign_nature_left and several_cards,
                        (other_port_left, foreign_nature_left, several_cards))



def _the_tools_world():
    """The card rendered from the ports its creator was BUILT from (`wama_ports`, read at import). The
    test database has no catalogue : read at call time, the card falls back to its generic ports while
    the creator keeps those of the real catalogue — two worlds, compared (measured on 2026-12-16 : the
    avatarizer's card CREATED there, and JOINS with its catalogue). Production reads one world."""
    import wama.common.app_registry as registry
    read_ports = registry.studio_node_ports
    built = {name[len('add_to_'):]: list(getattr(tool, 'wama_ports', None) or ())
             for name, tool in T.TOOL_REGISTRY.items() if name.startswith('add_to_')}

    def same_ports(app, *args, **kwargs):
        found = read_ports(app, *args, **kwargs)
        return dict(found or {}, inputs=built[app]) if app in built else found
    return mock.patch.object(registry, 'studio_node_ports', side_effect=same_ports)

def _kept_by_the_card(name, tool, port, url):
    """What `T._card_address` makes of an address given ALONE to this port of this creator — the
    reading the card makes of its own declaration ; None : the address goes to the sas."""
    from wama.common.utils.app_modes import get_domains
    app = name[len('add_to_'):]
    by_id = {p['id']: p for p in getattr(tool, 'wama_ports', None) or ()}
    if port not in by_id:
        return None
    return T._card_address(app, '', [d.get('id') for d in get_domains(app)], by_id, {port: url})


class TheCoverageIsShownTest(TestCase):
    """THE GRID OF THE API (2026-11-16, Fabien : in the catalogue page, no new page). One measure
    (`tool_api.route_coverage`), three readers : the budget above, the conformity criterion
    `tool_routes` per app, and the block « Outils de l'assistant » of `/apps/`."""

    def test_the_page_measure_is_the_budget_s_measure(self):
        coverage = T.route_coverage()
        routes = action_routes()
        self.assertEqual(len(routes), coverage['total'])
        self.assertEqual(coverage['total'] - coverage['with_tool'], ROUTES_WITHOUT_TOOL_BUDGET)
        listed = sum(len(row['with_tool']) + len(row['without_tool']) for row in coverage['pages'])
        self.assertEqual(coverage['total'], listed, 'a route is counted on one page, once')
        mapped = {row['page']: row for row in coverage['pages']}['model_manager']
        self.assertEqual([], mapped['without_tool'], 'the model manager page is whole (2026-11-09)')

    def test_the_criterion_reads_that_measure_for_every_app_of_the_catalogue(self):
        """Derived from the catalogue : an app without action route is not applicable, an app
        with routes left says which, a twin reads its source."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.services import conformity_checker as C
        pages = {row['page']: row for row in T.route_coverage()['pages']}
        for app, spec in APP_CATALOG.items():
            row = pages.get(spec.get('generated_from') or app)
            state, evidence = C._tool_routes(mock.Mock(app=app))
            with self.subTest(app=app):
                if row is None:
                    self.assertIsNone(state)
                elif row['without_tool']:
                    self.assertIn(state, (False, 'partial'))
                    for name in row['without_tool']:
                        self.assertIn(name, evidence)
                else:
                    self.assertIs(True, state)
        self.assertIn('tool_routes', {c.key for c in C.CRITERIA})

    def test_a_route_given_its_tool_turns_the_criterion_and_the_page_green(self):
        """Counter-proof on the measure itself : the first app that has routes left, each mapped."""
        from wama.common.services import conformity_checker as C
        row = next(r for r in T.route_coverage()['pages'] if r['without_tool'] and ':' not in r['page'])
        added = {f"{row['page']}:{name}": 'open_page' for name in row['without_tool']}
        with mock.patch.dict(T.ROUTE_TOOLS, added):
            self.assertIs(True, C._tool_routes(mock.Mock(app=row['page']))[0])
            again = {r['page']: r for r in T.route_coverage()['pages']}[row['page']]
            self.assertEqual([], again['without_tool'])

    def test_the_catalogue_page_shows_it_to_a_developer_only(self):
        from django.urls import reverse
        coverage = T.route_coverage()
        self.client.force_login(_account('grid_dev', 'developpeur'))
        page = self.client.get(reverse('common:apps_catalog'))
        self.assertEqual(200, page.status_code)
        html = page.content.decode()
        self.assertIn('data-api-coverage-total', html)
        self.assertIn(f"{coverage['with_tool']} sur {coverage['total']}", html)
        for row in coverage['pages']:
            self.assertIn(f'data-api-coverage-page="{row["page"]}"', html)
        # The common gestures are measured BESIDE the routes : an app at « 0 / 1 » read as an app
        # without tools (Fabien, 2026-11-16) — the page says what the table does not count.
        triads = T.triad_coverage()
        complete = sum(not missing for missing in triads.values())
        self.assertIn('data-api-coverage-common', html)
        self.assertIn(f'{complete} apps sur {len(triads)}', html)
        # Beside what the API covers, what the assistant really DOES with it (`tool_trace.usage`).
        self.assertIn('data-tool-usage-total', html)
        self.client.force_login(_account('grid_user'))
        page = self.client.get(reverse('common:apps_catalog')).content.decode()
        self.assertNotIn('data-api-coverage-total', page)
        self.assertNotIn('data-tool-usage', page)

    def test_the_usage_shows_counts_never_an_error_message(self):
        """An error message may name another account's file : the page shows counts, the
        detailed reading (`manage.py tool_usage`) keeps the messages."""
        from django.urls import reverse

        from wama.common.models import Conversation, ConversationTurn
        from wama.common.services.tool_trace import step
        owner = _account('usage_owner')
        thread = Conversation.objects.create(user=owner, surface='web', thread_key='u')
        ConversationTurn.objects.create(conversation=thread, role='assistant', content='',
                                        tool_steps=[step('read_doc', {}, {'error': 'SECRET-PATH'})])
        self.client.force_login(_account('usage_dev', 'developpeur'))
        html = self.client.get(reverse('common:apps_catalog')).content.decode()
        self.assertIn('data-tool-usage-failing="read_doc"', html)
        self.assertNotIn('SECRET-PATH', html)
