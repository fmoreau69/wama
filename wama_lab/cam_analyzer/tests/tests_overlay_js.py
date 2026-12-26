"""L'overlay des caméras ne se FIGE plus hors des fenêtres SAM3 — gardes exécutées dans V8.

Défaut mesuré au navigateur le 2026-09-28 (session P97, parcours analysé en entier) :
`sam3Interpolated` évinçait une keyframe trop ancienne APRÈS son test « ni avant ni après »,
puis lisait `kf2.timestamp` sur null. Le try/finally de la boucle d'animation (2026-07-20) la
faisait survivre, mais le canvas n'était plus ni effacé ni redessiné : l'overlay restait sur la
dernière image réussie pendant que la vidéo avançait, dès la sortie d'une fenêtre d'intersection.

Les fonctions sont EXTRAITES du fichier servi (`staticfiles/`) — le module est un IIFE qui touche
au DOM, on n'exécute que ce qu'on teste. Même patron que `common/tests/tests_wama_params_options.py`.
⚠ `py_mini_racer` n'est installé que dans venv_win : ces tests SKIPPENT sous venv_linux.
"""
import json
import random
from pathlib import Path

from django.conf import settings
from django.test import SimpleTestCase

SERVED_JS = Path(settings.BASE_DIR) / 'staticfiles/cam_analyzer/js/index.js'
FUNCTIONS = ('_sam3Of', '_sam3BBox', 'firstFrameAtOrAfter', 'sam3Interpolated', 'withSam3Interp',
             'drawOverlayAt')


def extract_function(src, name):
    """Le texte de `function <name>(…) { … }`, accolades appariées."""
    start = src.index(f'function {name}(')
    depth, i = 0, src.index('{', start)
    for j in range(i, len(src)):
        if src[j] == '{':
            depth += 1
        elif src[j] == '}':
            depth -= 1
            if depth == 0:
                return src[start:j + 1]
    raise ValueError(name)


# Référence NAÏVE : l'ancien balayage depuis la 1re image, avec l'ordre des tests CORRIGÉ.
# La version dichotomique doit rendre exactement la même chose.
NAIVE_KEYFRAMES = """
function naiveKeyframes(frames, t) {
  let kf1 = null, kf2 = null;
  for (let i = 0; i < frames.length; i++) {
    const fr = frames[i];
    if (fr.timestamp > t + 1.2) break;
    if (fr.timestamp <= t + 0.02 && _sam3Of(fr).length) kf1 = fr;
    else if (fr.timestamp > t + 0.02 && !kf2 && _sam3Of(fr).length && fr.timestamp <= t + 1.2) { kf2 = fr; break; }
  }
  if (kf1 && t - kf1.timestamp > 1.2) kf1 = null;
  return [kf1 ? kf1.timestamp : null, kf2 ? kf2.timestamp : null];
}
"""


class OverlayJsTestBase(SimpleTestCase):
    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter le module')
        src = SERVED_JS.read_text(encoding='utf-8')
        self.ctx = MiniRacer()
        self.ctx.eval('var camFeat = {}; var calls = []; var warns = [];'
                      'var console = {warn: (...a) => warns.push(String(a[0]))};'
                      'function clearCanvas(pos) { calls.push("clear:" + pos); }'
                      'function drawDetections(pos) { calls.push("draw:" + pos); }'
                      'function findClosestFrame(frames, t) { return frames[0] || null; }'
                      # l'aperçu du seuil de floutage (2026-10-26), tracé PAR-DESSUS l'overlay
                      'function drawAnonPreview(pos) {}'
                      'const _overlayErrorWarned = {};')
        for name in FUNCTIONS:
            self.ctx.eval(extract_function(src, name))

    @staticmethod
    def frames(sam3_times, until=60.0, fps=12.0):
        """Des images régulières ; une keyframe SAM3 aux instants donnés (les fenêtres)."""
        keys = {round(t * fps) for t in sam3_times}
        out = []
        for n in range(int(until * fps)):
            dets = [{'type': 'yolo', 'bbox': [0, 0, 10, 10]}]
            if n in keys:
                dets.append({'type': 'sam3_marking', 'label': 'crossing', 'bbox': [1, 1, 5, 5]})
            out.append({'timestamp': n / fps, 'detections': dets})
        return out


class Sam3InterpolationOutsideWindowsTest(OverlayJsTestBase):
    def test_no_keyframe_left_after_a_window_returns_null_instead_of_raising(self):
        # SAM3 jusqu'à 10 s (dans la fenêtre), puis plus rien : à 20 s, la dernière keyframe a
        # 10 s — c'est le cas qui levait `kf2.timestamp` sur null.
        self.ctx.eval('var F = %s;' % json.dumps(self.frames([i * 0.5 for i in range(21)])))
        self.assertIsNone(self.ctx.eval('sam3Interpolated(F, 20.0)'))

    def test_detections_pass_through_unchanged_outside_windows(self):
        self.ctx.eval('var F = %s;' % json.dumps(self.frames([i * 0.5 for i in range(21)])))
        out = json.loads(self.ctx.eval('JSON.stringify(withSam3Interp(F, 20.0, [{type: "yolo"}]))'))
        self.assertEqual(out, [{'type': 'yolo'}])

    def test_counterproof_a_recent_keyframe_still_fades_out(self):
        # Contre-épreuve : 0,3 s après la dernière keyframe, le fondu de sortie est toujours là.
        self.ctx.eval('var F = %s;' % json.dumps(self.frames([i * 0.5 for i in range(21)])))
        out = json.loads(self.ctx.eval('JSON.stringify(sam3Interpolated(F, 10.3))'))
        self.assertEqual(len(out), 1)
        self.assertLess(out[0]['_alpha'], 1.0)


class Sam3KeyframeSearchEquivalenceTest(OverlayJsTestBase):
    def test_bisection_start_finds_the_same_keyframes_as_a_full_scan(self):
        # Keyframes par grappes (fenêtres) et trous longs : on compare, instant par instant, les
        # keyframes retenues par `sam3Interpolated` (via son effet : null ou non) et par un
        # balayage complet — sur des instants tirés partout, bords de fenêtres compris.
        rng = random.Random(20260928)
        keys = [t for w0 in (5.0, 22.0, 41.0) for t in [w0 + k * 0.5 for k in range(12)]]
        self.ctx.eval('var F = %s;' % json.dumps(self.frames(keys)))
        self.ctx.eval(extract_function(NAIVE_KEYFRAMES, 'naiveKeyframes'))
        instants = [rng.uniform(0, 60) for _ in range(300)] + [k + d for k in keys for d in (-1.21, -0.3, 0.02, 1.19)]
        for t in instants:
            naive = self.ctx.eval('JSON.stringify(naiveKeyframes(F, %r))' % t)
            got = self.ctx.eval('sam3Interpolated(F, %r) === null' % t)
            self.assertEqual(got, naive == '[null,null]', f't={t:.3f} naïf={naive}')


class OverlayNeverFreezesTest(OverlayJsTestBase):
    def test_a_rendering_error_clears_the_canvas_and_warns_once(self):
        self.ctx.eval('drawDetections = function () { throw new Error("rendu cassé"); };')
        data = {'frames': [{'timestamp': 0, 'detections': [{'type': 'yolo'}]}], 'width': 10, 'height': 10}
        for _ in range(3):
            self.ctx.eval('drawOverlayAt("front", %s, 0)' % json.dumps(data))
        self.assertEqual(json.loads(self.ctx.eval('JSON.stringify(calls)')), ['clear:front'] * 3)
        self.assertEqual(len(json.loads(self.ctx.eval('JSON.stringify(warns)'))), 1)

    def test_counterproof_a_healthy_frame_is_drawn(self):
        data = {'frames': [{'timestamp': 0, 'detections': [{'type': 'yolo'}]}], 'width': 10, 'height': 10}
        self.ctx.eval('drawOverlayAt("rear", %s, 0)' % json.dumps(data))
        self.assertEqual(json.loads(self.ctx.eval('JSON.stringify(calls)')), ['draw:rear'])

    def test_the_blur_preview_is_drawn_over_the_overlay_never_under(self):
        self.ctx.eval('drawAnonPreview = function (pos) { calls.push("preview:" + pos); };')
        data = {'frames': [{'timestamp': 0, 'detections': [{'type': 'yolo'}]}], 'width': 10, 'height': 10}
        self.ctx.eval('drawOverlayAt("rear", %s, 0)' % json.dumps(data))
        self.ctx.eval('drawOverlayAt("left", %s, 0)' % json.dumps({'frames': [], 'width': 10, 'height': 10}))
        self.assertEqual(json.loads(self.ctx.eval('JSON.stringify(calls)')),
                         ['draw:rear', 'preview:rear', 'clear:left', 'preview:left'])


class MarkingFamilyLayersTest(SimpleTestCase):
    """Road markings are a FAMILY of objects (2026-12-26): their shape, their name and their confidence
    follow the « Affichage » panel like any other object — the shape is the « Contours » layer, drawn
    until then whatever was chosen. By default the page draws exactly what it drew before."""

    MARKING = {'type': 'sam3_marking', 'label': 'my own prompt', 'confidence': 0.874, 'bbox': [0, 0, 5, 5],
               'polygon': [[0, 0], [5, 0], [5, 5]]}
    ROAD = {'type': 'road_mask', 'polygon': [[0, 0], [9, 0], [9, 9]]}

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter le module')
        src = SERVED_JS.read_text(encoding='utf-8')
        self.ctx = MiniRacer()
        # The REAL common module decides what is shown (the layer's choice, a family's departure).
        self.ctx.eval('var window = {};' + (Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-overlay-layers.js')
                      .read_text(encoding='utf-8'))
        self.ctx.eval('''var texts = [], shapes = 0;
            var pen = {clearRect: () => {}, beginPath: () => {}, moveTo: () => {}, lineTo: () => {}, closePath: () => {},
                       stroke: () => { shapes += 1; }, fill: () => {}, fillRect: () => {}, setLineDash: () => {},
                       measureText: () => ({width: 1}), fillText: t => texts.push(t)};
            var document = {getElementById: () => ({getContext: () => pen, currentTime: 1})};
            var fitOverlay = () => ({drawW: 9, drawH: 9, offsetX: 0, offsetY: 0, scaleX: 1, scaleY: 1});
            var showLaneVideo = false, lastRoadMask = {};''')
        self.ctx.eval("const MARKING_FAMILY = 'road_marking';")
        for name in ('layerOn', 'markingLabel', 'sam3MarkingRgb', 'drawDetections'):
            self.ctx.eval(extract_function(src, name))

    def drawn(self, detections, on=None, marking=None):
        self.ctx.eval('texts = []; shapes = 0; window.WamaOverlayLayers.configure(%s);' % json.dumps(
            {'on': on or {}, 'family_set': {'road_marking': marking} if marking else {}}))
        self.ctx.eval('drawDetections("front", %s, 9, 9)' % json.dumps(detections))
        return json.loads(self.ctx.eval('JSON.stringify([shapes, texts])'))

    def test_a_marking_follows_the_choice_made_for_its_family_whatever_its_label(self):
        self.assertEqual([2, ['my own prompt 87%']], self.drawn([self.ROAD, self.MARKING]), 'as before, by default')
        self.assertEqual([1, ['87%']],
                         self.drawn([self.ROAD, self.MARKING], marking={'contours': False, 'labels': False}),
                         'the marking loses its shape and its name ; the road keeps its own')
        self.assertEqual([2, []], self.drawn([self.ROAD, self.MARKING], marking={'labels': False, 'confidence': False}))

    def test_the_road_area_follows_the_contours_layer_and_the_page_names_a_declared_family(self):
        without = {'contours': False}
        self.assertEqual([0, ['my own prompt 87%']], self.drawn([self.ROAD, self.MARKING], on=without))
        self.assertEqual([1, ['my own prompt 87%']],
                         self.drawn([self.ROAD, self.MARKING], on=without, marking={'contours': True}))
        # The gap between two frames repeats the last road area: hidden with it.
        self.assertEqual([0, []], self.drawn([], on=without))
        self.assertEqual([1, []], self.drawn([]))
        from wama.common.services.model_coverage import OBJECT_FAMILIES, object_family
        self.assertIn("const MARKING_FAMILY = 'road_marking';", SERVED_JS.read_text(encoding='utf-8'))
        self.assertIn('road_marking', [family.key for family in OBJECT_FAMILIES])
        from wama.common.surfaces import BRICKS, load_all
        load_all()
        self.assertIn('contours', BRICKS['cam_analyzer_player'].layers, 'the panel offers the layer the page reads')
        self.assertEqual({'road_marking'}, {object_family(name) for name in
                                            ('stop_line', 'crossing', 'crosswalk', 'shark_teeth', 'lane_line')})


class GpsErrorLayerTest(SimpleTestCase):
    """Couche « Erreur GPS » (2026-12-19, Fabien : séparer l'erreur d'une caméra de celle de la pose) :
    à l'instant lu, le fixe GPS brut et la position que lui donne le recalage par la voie, interpolés
    entre les fixes qui l'encadrent, et leur écart ; rien quand aucune correction n'est appariée."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter le module')
        self.ctx = MiniRacer()
        self.ctx.eval('let gpsErrorIndex = {rows: null, track: null, byTs: null, fixes: null};')
        self.ctx.eval(extract_function(SERVED_JS.read_text(encoding='utf-8'), 'gpsErrorAt'))
        self.ctx.eval('var track = [{ts: 0, lat: 45, lon: 5}, {ts: 1, lat: 45.0001, lon: 5}, {ts: 2, lat: null}];'
                      'var rows = [{ts: 0, de_m: 3, dn_m: 0, anchored: true},'
                      '            {ts: 1, de_m: 3, dn_m: 4, anchored: false}];')

    def at(self, t, rows='rows'):
        return json.loads(self.ctx.eval('JSON.stringify(gpsErrorAt(track, %s, %s))' % (rows, t)))

    def test_the_raw_fix_the_lane_position_and_their_gap_at_the_instant(self):
        got = self.at(0.25)
        self.assertAlmostEqual(45.000025, got['raw'][0], places=9)
        self.assertAlmostEqual(10 ** 0.5, got['error_m'], places=9)              # (3, 1) m
        self.assertAlmostEqual(1 / 111320, got['corrected'][0] - got['raw'][0], places=12)
        self.assertTrue(got['anchored'])
        self.assertFalse(self.at(0.75)['anchored'], "plus près d'un instant sans ancre de voie")
        self.assertAlmostEqual(5.0, self.at(5)['error_m'], places=9)            # au-delà : le dernier fixe

    def test_nothing_without_a_matched_correction(self):
        self.assertIsNone(self.at(0.5, rows='[]'))
        self.assertIsNone(self.at(0.5, rows='[{ts: 7, de_m: 1, dn_m: 1}]'))


class PassTooltipLinesTest(SimpleTestCase):
    """L'info-bulle d'une passe du panneau montre le résumé LISIBLE que la passe range elle-même
    (`output_summary['lines']`, 2026-12-20 : le contrôle des caméras y met ses écarts par portée)."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter le module')
        self.ctx = MiniRacer()
        self.ctx.eval('const passStatusLabel = (p) => p.status;')
        self.ctx.eval(extract_function(SERVED_JS.read_text(encoding='utf-8'), '_formatPassTooltip'))

    def tip(self, summary):
        return self.ctx.eval('_formatPassTooltip(%s)' % json.dumps({'status': 'SUCCESS',
                                                                    'output_summary': summary}))

    def test_the_lines_a_pass_writes_follow_its_state(self):
        tip = self.tip({'cameras': ['front', 'right'],
                        'lines': ['front (calibre), GPS sans recalage : 8-12 m 2.11',
                                  'right, recalée par la voie : 8-12 m 0.6']})
        self.assertEqual(tip.split('\n'), ['État : SUCCESS', 'Caméras : front, right',
                                           'front (calibre), GPS sans recalage : 8-12 m 2.11',
                                           'right, recalée par la voie : 8-12 m 0.6'])
        self.assertEqual(self.tip({'lines': 'pas une liste'}), 'État : SUCCESS')


class UnifiedTrackMeasuresTest(SimpleTestCase):
    """⚑ track_speed_unified (2026-12-19, Fabien: one distance and one speed per object, whatever the
    camera): the labels read the object's WORLD position (the one of the top view) and its smoothed
    velocity, measured from the shuttle's drawn outline; an object without a world position keeps its
    camera's measure, and the toggle off changes nothing."""

    def setUp(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8 pour exécuter le module')
        src = SERVED_JS.read_text(encoding='utf-8')
        self.ctx = MiniRacer()
        # The shuttle on the first fix, heading east, 5 m/s; the world frame's origin is that fix.
        self.ctx.eval('const EGO_LENGTH_M = 4.75, EGO_WIDTH_M = 2.11; var camFeat = {};'
                      'var stationaryAnchors = {}; var gpsTimeScale = 1; const playheadT = () => 3;'
                      'var cachedGpsTrack = [{lat: 45, lon: 5}];'
                      'function findGpsAtTime(t) { return {lat: 45, heading: 90,'
                      '  lon: 5 + 5 * t / (111320 * Math.cos(45 * Math.PI / 180))}; }')
        for name in ('trackMeasures', 'latLonToWorld', 'shuttleStateAt', 'unifiedMeasuresOf',
                     'measureValues'):
            self.ctx.eval(extract_function(src, name))
        self.ctx.eval('const UNIFIED_MIN_APPROACH_MPS = 0.5; let shuttleStateMemo = {t: null, state: null};')

    def values(self, det):
        return json.loads(self.ctx.eval('JSON.stringify(measureValues(%s, 2))' % json.dumps(det)))

    def test_one_value_per_object_from_its_world_position_and_velocity(self):
        # 15 m east of the shuttle at t = 3 s, i.e. straight AHEAD (heading east): 15 - 4.45 m of body.
        ahead = {'distance_m': 7, 'relative_speed_kmh': 3, 'ttc_s': 9, 'global_track_id': 4,
                 'world_en': [15 + 15, 0], 'world_vel': [-5, 0]}
        self.assertEqual({'distance_m': 7 * 2, 'relative_speed_kmh': 3 * 2, 'ttc_s': 9}, self.values(ahead),
                         'toggle off: the measure of the camera, scaled')
        self.ctx.eval('camFeat.track_speed_unified = true;')
        got = self.values(ahead)
        self.assertAlmostEqual(10.55, got['distance_m'], places=6)
        self.assertAlmostEqual(36.0, got['relative_speed_kmh'], places=6)   # 5 + 5 m/s closing
        self.assertAlmostEqual(1.055, got['ttc_s'], places=6)
        # Beside the shuttle (2 m north = to its LEFT), moving with it: 2 - 1.055 m, no closing speed.
        beside = {'global_track_id': 5, 'world_en': [15 + 2, 2], 'world_vel': [5, 0]}
        got = self.values(beside)
        self.assertAlmostEqual(0.945, got['distance_m'], places=6)
        self.assertAlmostEqual(0.0, got['relative_speed_kmh'], places=6)
        self.assertIsNone(got['ttc_s'])

    def test_a_parked_object_takes_its_anchor_and_one_without_world_position_keeps_its_camera(self):
        self.ctx.eval('camFeat.track_speed_unified = true;'
                      'stationaryAnchors = {7: [45, 5 + 25 / (111320 * Math.cos(45 * Math.PI / 180))]};')
        parked = self.values({'global_track_id': 7, 'distance_m': 3, 'world_en': [0, 0]})
        self.assertAlmostEqual(25 - 15 - 4.45, parked['distance_m'], places=6)
        self.assertAlmostEqual(18.0, parked['relative_speed_kmh'], places=6)   # the shuttle's own speed
        self.assertEqual({'distance_m': 8, 'relative_speed_kmh': None, 'ttc_s': None},
                         self.values({'distance_m': 4, 'track_id': 2}))
