"""Trois gardes du tracking 360° posées le 2026-09-29 sur les constats de Fabien (6784-6789 s).

- une boîte coupée en BAS n'est pas projetée au sol (son point de contact est hors image) ;
- une boîte couvrant l'image entière est écartée quelle que soit sa confiance (reflet de vitre
  en plein écran à l'arrière, conf 0,66, devenu un fantôme de bus sur la navette) ;
- deux boîtes DISTINCTES d'une même image d'une même caméra sont deux objets (trois voitures
  garées vues à gauche portaient toutes G4712) — un doublon de détection, lui, reste un objet.

2026-12-26 : la grande boîte FAIBLE sans piste (⚑ weak_large_boxes, affichage seul) — la règle
Python, son miroir JS et le masquage qui ne touche jamais une boîte portée par une piste.
"""
import json
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from django.test import SimpleTestCase

from wama_lab.cam_analyzer.utils.artifact_filter import (is_giant_reflection, is_hidden_by_weak_large_boxes,
                                                        is_weak_large_box)
from wama_lab.cam_analyzer.utils.multicam_tracker import box_iou, claims_distinct_box
from wama_lab.cam_analyzer.utils.prediction_adapter import ground_ego


class _Projector:
    image_size = (408, 248)

    @staticmethod
    def project(u, v):
        return (0.5, 3.0)


class GroundEgoEdgeTest(SimpleTestCase):
    def test_a_box_cut_at_the_bottom_is_not_projected(self):
        self.assertIsNone(ground_ego(_Projector(), [100, 122, 187, 246]))      # G4712, 81467

    def test_a_box_cut_on_a_side_is_not_projected(self):
        self.assertIsNone(ground_ego(_Projector(), [0.3, 100, 87, 200]))

    def test_a_whole_box_is_projected(self):
        self.assertEqual(ground_ego(_Projector(), [100, 100, 180, 200]), (0.5, 3.0))


class FullFrameReflectionTest(SimpleTestCase):
    def test_a_full_frame_box_is_rejected_even_when_confident(self):
        det = {'confidence': 0.659, 'bbox': [0, 0, 408, 248], 'class_name': 'bus'}
        self.assertTrue(is_giant_reflection(det, 408, 248))

    def test_a_large_confident_box_below_the_threshold_is_kept(self):
        det = {'confidence': 0.8, 'bbox': [0, 60, 300, 248], 'class_name': 'car'}   # ~56 % de l'image
        self.assertFalse(is_giant_reflection(det, 408, 248))


#: (boîte, confiance, attendu) sur une image 408 × 248 — aire 25 % = 25 296 px²
WEAK_LARGE_CASES = [
    ([100, 100, 408, 248], 0.2, True),    # 45 % de l'image, faible (reflet de vitre gauche, piste 745)
    ([0, 120, 200, 248], 0.34, True),     # 200 × 128 = 25 600 px², juste au-dessus de 25 %
    ([100, 60, 408, 248], 0.35, False),   # confiance au seuil : gardée
    ([0, 0, 150, 160], 0.1, False),       # 23,7 % de l'image : trop petite
    ([100, 60, 408, 248], None, False),   # sans confiance : rien à juger
]


class WeakLargeBoxTest(SimpleTestCase):
    """2026-12-26 : grandes boîtes faibles (> 25 % de l'image, confiance < 0,35). Mesurées sur
    `4da52df3` : sans piste, 110 fausses sur 111 ; portées par une piste, 18 vrais véhicules sur 89
    — d'où un masquage d'AFFICHAGE qui ne vise que les boîtes sans piste."""

    def test_the_rule_takes_large_weak_boxes_and_leaves_the_rest(self):
        for bbox, conf, want in WEAK_LARGE_CASES:
            det = {'bbox': bbox, 'confidence': conf, 'class_name': 'car'}
            self.assertEqual(want, is_weak_large_box(det, 408, 248), (bbox, conf))
        self.assertFalse(is_weak_large_box({'type': 'sam3_marking', 'bbox': [0, 0, 408, 248],
                                            'confidence': 0.1}, 408, 248))

    def _page(self):
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent de ce venv : pas de V8')
        from wama_lab.cam_analyzer.tests.tests_overlay_js import extract_function
        src = (Path(settings.BASE_DIR) / 'staticfiles/cam_analyzer/js/index.js').read_text(encoding='utf-8')
        ctx = MiniRacer()
        ctx.eval('var camFeat = {};')
        for name in ('isGiantReflection', 'isWeakLargeBox', 'hiddenAsArtifact'):
            ctx.eval(extract_function(src, name))
        return ctx, src

    def test_the_page_rule_is_the_server_rule(self):
        ctx, _ = self._page()
        for bbox, conf, want in WEAK_LARGE_CASES:
            det = {'bbox': bbox, 'confidence': conf, 'class_name': 'car'}
            self.assertEqual(want, ctx.eval('isWeakLargeBox(%s, 408, 248)' % json.dumps(det)), (bbox, conf))

    def test_only_a_box_without_a_track_is_hidden_and_only_under_both_switches(self):
        ctx, _ = self._page()
        # 45 % de l'image : sous le seuil des reflets géants (50 %), que ce palier ne concerne pas
        weak = {'bbox': [100, 100, 408, 248], 'confidence': 0.2, 'class_name': 'car'}
        ctx.eval('camFeat = {};')
        self.assertFalse(ctx.eval('isGiantReflection(%s, 408, 248)' % json.dumps(weak)))

        def hidden(feat, **det):
            ctx.eval('camFeat = %s;' % json.dumps(feat))
            return ctx.eval('hiddenAsArtifact(%s, 408, 248)' % json.dumps({**weak, **det}))

        self.assertFalse(hidden({}), 'bascule éteinte par défaut : rien ne change')
        self.assertTrue(hidden({'weak_large_boxes': True}))
        self.assertFalse(hidden({'weak_large_boxes': True}, track_id=745),
                         'une boîte portée par une piste reste : de vrais véhicules proches en font partie')
        self.assertFalse(hidden({'weak_large_boxes': True}, source='segmentation'))
        self.assertFalse(hidden({'weak_large_boxes': True}, predicted=True))
        self.assertFalse(hidden({'weak_large_boxes': True, 'artifact_filter': False}),
                         'sous-palier du filtre des reflets : rien sans lui')
        self.assertTrue(hidden({}, artifact=True), 'les reflets marqués restent masqués comme avant')
        self.assertFalse(hidden({}, confidence=0.9), 'une grande boîte confiante reste')

    def test_both_drawings_hide_through_the_same_rule(self):
        """L'overlay vidéo et la vue de dessus répétaient chacun la condition : un seul lieu désormais."""
        src = (Path(settings.BASE_DIR) / 'staticfiles/cam_analyzer/js/index.js').read_text(encoding='utf-8')
        self.assertEqual(2, src.count('if (hiddenAsArtifact(det, '))
        self.assertEqual(2, src.count('isGiantReflection(det, '), 'la définition et le seul appel, dans la règle')

    def test_the_reported_count_is_what_the_page_hides_with_the_switch_and_not_without(self):
        """Le premier compte du vrai passage (2026-12-26) disait 4 503 à l'arrière pour 393 : il prenait les
        reflets géants, que la page masquait déjà, et sautait les classes que le tracking ne suit pas."""
        ctx, _ = self._page()
        weak = {'bbox': [100, 100, 408, 248], 'confidence': 0.2, 'class_name': 'car'}
        cases = [weak, {**weak, 'class_name': 'train'}, {**weak, 'bbox': [0, 0, 408, 248]},
                 {**weak, 'track_id': 745}, {**weak, 'source': 'segmentation'}, {**weak, 'predicted': True},
                 {**weak, 'confidence': 0.9}]

        def hidden(feat, det):
            ctx.eval('camFeat = %s;' % json.dumps(feat))
            return ctx.eval('hiddenAsArtifact(%s, 408, 248)' % json.dumps(det))
        counted = [is_hidden_by_weak_large_boxes(d, 408, 248) for d in cases]
        self.assertEqual([hidden({'weak_large_boxes': True}, d) and not hidden({}, d) for d in cases], counted)
        self.assertEqual([True, True, False, False, False, False, False], counted)

    def test_the_tracking_counts_what_the_display_switch_hides(self):
        # le TEXTE des modules (`Path.read_text`) : `inspect.getsource` relit le disque par `linecache`,
        # et une contre-épreuve en mémoire n'y paraissait pas (vert sur la clé retirée, 2026-12-26)
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils import multicam_tracker as mt
        self.assertIn("'untracked_weak_large': dict(_weak_large_untracked)",
                      Path(mt.__file__).read_text(encoding='utf-8'))
        self.assertIn("rs['untracked_weak_large']", Path(tasks.__file__).read_text(encoding='utf-8'))
        src = Path(mt.__file__).read_text(encoding='utf-8')
        self.assertLess(src.index('if is_hidden_by_weak_large_boxes(d, iw, ih):'),
                        src.index("if d.get('class_name') not in CLASS_DIMS:"),
                        'compté AVANT le tri des classes suivies : la page dessine aussi les autres')


class SameCameraExclusionTest(SimpleTestCase):
    def test_two_parked_cars_side_by_side_are_distinct(self):
        self.assertTrue(claims_distinct_box([[142, 51, 322, 129]], [0, 48, 94, 133]))

    def test_a_duplicate_detection_of_one_object_may_share_the_track(self):
        # « truck » et « car » de même contour (81416, caméra avant)
        self.assertFalse(claims_distinct_box([[0.1, 84.1, 41.1, 145.3]], [0.1, 84.0, 41.2, 144.7]))
        self.assertGreater(box_iou([0.1, 84.1, 41.1, 145.3], [0.1, 84.0, 41.2, 144.7]), 0.9)

    def test_an_unclaimed_track_is_free(self):
        self.assertFalse(claims_distinct_box(None, [0, 0, 10, 10]))
