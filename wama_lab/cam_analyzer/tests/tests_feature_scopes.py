"""Le scope d'une bascule ⚑ se MESURE à qui la lit (2026-10-13).

Le panneau « Comparer » rangeait les bascules par scope (par FAMILLE de levier depuis le
2026-12-19, le scope restant une marque sur chaque ligne), et le
tracking ne se dit périmé que pour les bascules qu'il a retenues (`compute_snapshot`). Un scope
faux trompe donc deux fois. Constat du jour : trois bascules rangées « affichage immédiat »
(correction FOV, bras de levier, filtre reflets) étaient lues par le tracking — les changer ne le
périmait pas ; et sept bascules « à relancer » déplaçaient la navette au clic.

Règle tenue ici :
- `live` : lue par la page, jamais par un calcul ;
- `hybrid` : lue par la page ET par un calcul ;
- `compute` : lue par un calcul, pas par le rendu de la page (exceptions déclarées).
"""
import re
from pathlib import Path

from django.test import SimpleTestCase

from wama_lab.cam_analyzer.utils.features import FEATURES

APP = Path(__file__).resolve().parents[1]
PAGE_JS = APP / 'static' / 'cam_analyzer' / 'js' / 'index.js'

# La page lit ces bascules de calcul sans rien dessiner avec.
PAGE_READS_WITHOUT_RENDERING = {
    'depth_estimation': 'choisit seulement si la passe GPU « Profondeur » part avec son étage',
}


def _server_sources():
    for path in APP.rglob('*.py'):
        rel = path.relative_to(APP).as_posix()
        if rel.startswith(('tests/', 'migrations/')) or path.name.startswith('tests') \
                or rel == 'utils/features.py':
            continue
        yield path.read_text(encoding='utf-8')


SERVER = '\n'.join(_server_sources())
PAGE = PAGE_JS.read_text(encoding='utf-8')
# `feature: 'map_buildings'` : les couches de zone lisent `camFeat[feature]`
ZONE_LAYER_KEYS = set(re.findall(r"makeZoneLayer\(\s*'(\w+)'", PAGE))


# ── Qui LIT une bascule, passe par passe (2026-10-13) ────────────────────────────────────────
#: aucune passe ne la lit (déclarée pour un chantier, pas implémentée)
READ_BY_NO_PASS = set()
#: le graphe la voit lue par la passe, et ce n'est pas vrai — ou pas voulu
MEASURED_NOT_DECLARED = {
    ('lane_map_recalage', 'lane_map_recalage'): 'effective_gps_track(lane_map=False) : sa propre correction',
    ('ortho_correction', 'ortho_recalage'): "effective_gps_track(ortho=False) : la mesure ne lit pas sa correction",
    ('ortho_correction', 'ortho_correction'): 'idem, `ortho=False`',
    ('lane_map_recalage', 'marking_control'): "effective_gps_track(lane_map=False) : le contrôle des "
                                              "caméras joue lui-même la pose recalée et celle qui ne l'est pas",
    ('ortho_correction', 'marking_control'): 'idem, `lane_map=False` coupe aussi l’ortho',
    ('gps_latency', 'yolo_detect'): "l'analyse recalcule les FENÊTRES (passe « Fenêtres », déclarée)",
    ('gps_latency', 'yolopv2_lanes'): 'idem',
    ('sam3_homography', 'yolo_detect'): "distances géométriques de l'analyse (geometry_enabled) : "
                                        'ne pas relancer des heures de GPU pour une bascule (dit dans sa description)',
    ('sam3_homography', 'yolopv2_lanes'): 'idem',
    ('split_reused_track_ids', 'yolo_detect'): "l'analyse écrit les mêmes sorties que « Évènements de voie », "
                                               '« Distance / vitesse / TTC » et « Segments », déclarées : elles se '
                                               'rejouent sans relancer des heures de GPU',
    ('split_reused_track_ids', 'yolopv2_lanes'): 'idem',
    ('mount_lever_arm', 'object_dimensions'): "`camera_geometry` lue en entier ; la mesure se fait dans le "
                                              "repère de la caméra, où le bras de levier n'entre pas (sous ⚑ "
                                              "ground_relief il ne sert qu'à dire OÙ lire l'altitude)",
    ('measured_camera_yaw', 'object_dimensions'): "idem, l'orientation de montage n'entre pas dans le repère "
                                                  "de la caméra",
    ('visual_heading', 'visual_yaw'): "la passe refait la trace filtrée que lisent les suivantes ; sa mesure, elle, "
                                      'ne dépend pas de la bascule — et le tracking refait cette trace de toute façon',
    ('imu_command', 'visual_yaw'): 'idem',
    ('gps_latency', 'visual_yaw'): 'idem (la trace refaite est lue au retard près)',
    **{(key, 'object_dimensions'): "la pose ne sert qu'à lire l'altitude du sol, sous ⚑ ground_relief seule : un "
                                   'recalage change le LIEU lu, pas la projection — non mesuré'
       for key in ('antenna_lever', 'gps_latency', 'ortho_correction', 'shuttle_filter', 'lane_map_recalage')},
}
#: la passe la lit, et le graphe ne peut pas le voir
DECLARED_NOT_MEASURED = {
    ('gps_latency', 'intersection_windows'): 'passe synchrone, sans tâche Celery où partir',
}
# Le corps du tracking : les Indicateurs et la fin d'analyse l'ENCHAÎNENT, ils ne le lisent pas.
TRACKING_BODY = {'global_tracking': {'compute_global_tracking_task', '_run_global_tracking'}}
SWITCH_READERS = {'enabled', '_feat_on', 'is_enabled', '_is_enabled'}


def measured_readers():
    """{bascule: {passes dont la tâche atteint une lecture de la bascule}} — graphe d'appels PAR
    NOM sur les modules du cam_analyzer (surestime plutôt qu'il ne rate : un homonyme ajoute)."""
    import ast
    from collections import defaultdict
    from wama_lab.cam_analyzer.utils.pass_tracking import PASSES
    keys = {f.key for f in FEATURES if f.scope != 'live'}
    defs = defaultdict(list)
    for path in APP.rglob('*.py'):
        rel = path.relative_to(APP).as_posix()
        if rel.startswith(('tests/', 'migrations/', 'archive/')) or path.name.startswith('tests') \
                or rel == 'utils/features.py':
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs[node.name].append(node)

    def called(node):
        return {n for c in ast.walk(node) if isinstance(c, ast.Call)
                for n in [getattr(c.func, 'id', None) or getattr(c.func, 'attr', None)] if n in defs}

    def reads(node):
        out = set()
        for c in ast.walk(node):
            if not isinstance(c, ast.Call):
                continue
            name = getattr(c.func, 'id', None) or getattr(c.func, 'attr', None)
            consts = [a.value for a in c.args if isinstance(a, ast.Constant) and a.value in keys]
            if name == 'get' and c.args and isinstance(c.args[0], ast.Constant) and c.args[0].value in keys:
                out.add(c.args[0].value)
            elif name in SWITCH_READERS:
                out.update(consts)
        return out

    graph = {n: set().union(*(called(d) for d in ds)) for n, ds in defs.items()}
    direct = {n: set().union(*(reads(d) for d in ds)) for n, ds in defs.items()}
    tasks = {p.key: p.task or ('process_session_task' if p.key in DETECTION_CHAIN else '')
             for p in PASSES}
    scope_readers = {p.key: p.scope_readers for p in PASSES}
    entries = {t for t in tasks.values() if t} | {'_run_global_tracking'}
    out = defaultdict(set)
    for key, task in tasks.items():
        if not task:
            continue
        own = TRACKING_BODY.get(key, set()) | {task}
        # les fonctions qui ne choisissent que les images traitées, DÉCLARÉES au registre (`Pass.scope_readers`)
        cut = set(scope_readers.get(key, ()))
        seen, todo = set(), [task]
        while todo:
            n = todo.pop()
            if n in seen or n in cut or (n in entries and n not in own):
                continue
            seen.add(n)
            todo.extend(graph.get(n, ()))
            for k in direct.get(n, ()):
                out[k].add(key)
    return out


#: passes portées par `process_session_task` (détection et ses suites internes)
DETECTION_CHAIN = ('yolo_detect', 'yolopv2_lanes', 'lane_events', 'distance')


def read_by_server(key):
    return re.search(r"""['"]%s['"]""" % key, SERVER) is not None


def read_by_page(key):
    return (re.search(r"camFeat(\.%s\b|\[\s*'%s'\s*\])" % (key, key), PAGE) is not None
            or key in ZONE_LAYER_KEYS)


class FeatureScopeMatchesItsReadersTest(SimpleTestCase):
    def test_a_display_switch_is_never_read_by_a_computation(self):
        wrong = [f.key for f in FEATURES if f.scope == 'live' and read_by_server(f.key)]
        self.assertEqual(wrong, [], 'lue par un calcul : scope « hybrid »')

    def test_a_hybrid_switch_is_read_by_the_page_and_by_a_computation(self):
        for f in FEATURES:
            if f.scope != 'hybrid':
                continue
            self.assertTrue(read_by_page(f.key), f'{f.key} : la page ne la lit pas → « compute »')
            self.assertTrue(read_by_server(f.key), f'{f.key} : aucun calcul ne la lit → « live »')

    def test_a_compute_switch_changes_nothing_on_the_page_before_the_recompute(self):
        wrong = [f.key for f in FEATURES if f.scope == 'compute' and read_by_page(f.key)
                 and f.key not in PAGE_READS_WITHOUT_RENDERING]
        self.assertEqual(wrong, [], 'la page la lit : scope « hybrid »')

    def test_declared_exceptions_are_still_needed(self):
        for key in PAGE_READS_WITHOUT_RENDERING:
            self.assertTrue(read_by_page(key), f'{key} : exception devenue inutile, la retirer')

    def test_every_computing_switch_names_the_passes_that_read_it(self):
        from wama_lab.cam_analyzer.utils.pass_tracking import ORDER
        for f in FEATURES:
            if f.scope == 'live':
                self.assertEqual(f.processes, (), f.key)
                continue
            self.assertTrue(set(f.processes) <= set(ORDER), f'{f.key} : passe inconnue')
            if f.key not in READ_BY_NO_PASS:
                self.assertTrue(f.processes, f'{f.key} : aucune passe déclarée')

    def test_the_declared_passes_are_the_measured_readers(self):
        """`processes` = les passes dont la tâche ATTEINT une lecture de la bascule (graphe d'appels
        par nom, lectures `enabled(…)` / `<état>.get(…)`), aux écarts déclarés près."""
        measured = measured_readers()
        for f in FEATURES:
            if f.scope == 'live':
                continue
            got = {p for p in measured.get(f.key, set())
                   if (f.key, p) not in MEASURED_NOT_DECLARED}
            want = {p for p in f.processes if (f.key, p) not in DECLARED_NOT_MEASURED}
            self.assertEqual(want, got, f'{f.key} : déclarées {sorted(want)}, mesurées {sorted(got)}')

    def test_declared_gaps_are_still_needed(self):
        measured = measured_readers()
        for key, p in MEASURED_NOT_DECLARED:
            self.assertIn(p, measured.get(key, set()), f'{key} / {p} : écart devenu inutile')
        for key, p in DECLARED_NOT_MEASURED:
            self.assertNotIn(p, measured.get(key, set()), f'{key} / {p} : écart devenu inutile')

    def test_every_toggle_is_in_one_family_and_the_panel_comes_in_family_order(self):
        """2026-12-19 (Fabien : « regrouper par type de levier, une maîtresse et des sous-bascules »)
        — the panel was grouped by scope; it is grouped by FAMILY, the scope staying a mark on each
        row. Each toggle is in one family and one only; the catalog the page renders comes in the
        order of the families, and the page mounts the common panel rather than writing its own."""
        from wama.common.utils.feature_flags import describe, family_problems
        from wama_lab.cam_analyzer.utils.features import FEATURE_FAMILIES
        self.assertEqual([], family_problems(FEATURE_FAMILIES, FEATURES))
        rows = describe(FEATURES, None, FEATURE_FAMILIES)
        self.assertEqual([k for fam in FEATURE_FAMILIES for k in fam.features], [r['key'] for r in rows])
        self.assertEqual(('shuttle_pose', 'Pose de la navette (GPS)'), (rows[0]['family'], rows[0]['family_label']))
        self.assertIn('WamaFeatureFlags.panel(', PAGE)
        self.assertNotIn("scope: 'live'", PAGE, 'the panel no longer groups by scope')
        # 2026-12-26 : the overlay layers too — the common « Affichage » panel (families of objects,
        # confidence filter), not a bar of icons nor a slider of the page.
        self.assertIn('WamaOverlayLayers.panel(', PAGE)
        self.assertNotIn('overlayLayersBar', PAGE)
        # Its browser gesture is declared to the nightly harness, and reads what it must.
        from wama.common.services import nightly_tests
        from wama_lab.cam_analyzer.nightly_scenarios import display_panel_fault
        self.assertIn('wama_lab.cam_analyzer.nightly_scenarios:register_scenarios', nightly_tests._REGISTRARS)
        good = {'hiddenBefore': True, 'opened': True, 'filter': '0.25', 'start': True, 'checked': True,
                'sections': ['Détection 6/6', 'Mesures 4/4', 'Vue 3/3', 'Filtre'],
                'off': [False, False], 'back': [True, True]}
        self.assertEqual('', display_panel_fault(good))
        for broken in ({'missing': 'overlayDisplayBtn'}, dict(good, opened=False), dict(good, filter=None),
                       dict(good, sections=['Détection']), dict(good, off=[True, True]),
                       dict(good, back=[False, True])):
            self.assertTrue(display_panel_fault(broken), broken)
        broken = FEATURE_FAMILIES[:-1] + (FEATURE_FAMILIES[-1].__class__(
            'map_display', 'Carte', ('map_buildings', 'map_buildings', 'no_such_toggle')),)
        self.assertEqual(['map_buildings : dans deux familles (map_display, map_display)',
                          'map_display : bascule inconnue \'no_such_toggle\'',
                          'map_road_zones : dans aucune famille', 'display_ema : dans aucune famille'],
                         family_problems(broken, FEATURES))
