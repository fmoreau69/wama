"""Les déclarations de capacité du cam_analyzer (`function_specs.py`) — ce que le système
sait des traitements, et qui doit rester vrai quand le code bouge.

Le contrôle générique vit dans `wama.common.tests.tests_catalogues.FunctionCatalogConformiteTest` ;
ici, ce qui est PROPRE à l'app : le rôle `reference` de la trace ego (marche C), et la
correspondance passe ↔ fonction (palier D13 ③, export du registre `PASSES` en pipeline).
"""
from django.test import SimpleTestCase, TestCase


class RoleDesPortsCamAnalyzerTest(SimpleTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from wama.common.catalog.function_catalog import load_all, FUNCTION_CATALOG
        load_all()
        cls.specs = {k: s for k, s in FUNCTION_CATALOG.items() if k.startswith('cam_analyzer.')}

    def test_le_registre_de_l_app_est_peuple(self):
        self.assertGreaterEqual(len(self.specs), 20)

    def test_une_entree_optionnelle_est_une_reference_jamais_du_travail(self):
        """Marche C (`WAMA_DATA_WORLD §9`) : `track`/`road_map` `optional=True` étaient des
        références DE FAIT sans le dire — un port optionnel de travail n'existe pas ici."""
        for cle, spec in self.specs.items():
            for p in spec.inputs:
                if p.optional:
                    with self.subTest(fonction=cle, port=p.key):
                        self.assertEqual(p.group, 'reference')

    def test_la_trace_ego_a_cote_des_detections_est_une_reference(self):
        """La trace SERT à positionner les détections ; elle n'est transformée que par le
        filtre navette, où elle est LA donnée de travail (et le port le dit)."""
        for cle, spec in self.specs.items():
            cles = [p.key for p in spec.inputs]
            if 'track' not in cles:
                continue
            port = next(p for p in spec.inputs if p.key == 'track')
            with self.subTest(fonction=cle):
                if cle == 'cam_analyzer.shuttle_filter':
                    self.assertEqual(port.group, '', "le filtre transforme la trace : travail")
                elif 'detections' in cles or 'depth' in cles or 'markings' in cles:
                    self.assertEqual(port.group, 'reference')


class DetectionKeepsTheContourTest(SimpleTestCase):
    """2026-12-18 (Fabien : « on garde le contour des véhicules ») : la passe de détection DÉCLARE
    `polygons`, et l'extraction le PRODUIT quand le modèle segmente — la boîte reste. Avant, les
    masques étaient calculés puis jetés (limite n°3 de `CHAINE`)."""

    class _T:
        """Un tenseur factice : `.cpu().numpy()` et l'indexation, ce que lit l'extraction."""
        def __init__(self, a):
            import numpy as np
            self.a = np.asarray(a, dtype=float)

        def cpu(self):
            return self

        def numpy(self):
            return self.a

        def __getitem__(self, i):
            return DetectionKeepsTheContourTest._T(self.a[i])

    def _prediction(self, with_masks):
        import numpy as np
        from types import SimpleNamespace as NS
        T = self._T
        box = NS(xyxy=T([[10, 20, 30, 40]]), cls=2, conf=0.9, id=7)
        masks = None
        if with_masks:
            data = np.zeros((1, 60, 80), np.uint8)
            data[0, 20:41, 10:31] = 1
            masks = NS(data=data)
        return NS(boxes=[box], names={2: 'car'}, masks=masks, orig_shape=(60, 80))

    def test_the_contour_is_declared_and_produced_and_the_box_stays(self):
        from wama.common.catalog.function_catalog import load_all, FUNCTION_CATALOG
        from wama.common.utils.detections import box_of_polygons
        from wama_lab.cam_analyzer.tasks import _extract_detections
        load_all()
        spec = FUNCTION_CATALOG['cam_analyzer.yolo_detect']
        self.assertIn('polygons', spec.outputs[0].produced_fields)
        (det,) = _extract_detections(self._prediction(True), 60)
        self.assertEqual([10.0, 20.0, 30.0, 40.0], det['bbox'])
        self.assertEqual([10, 20, 30, 40], box_of_polygons(det['polygons']))
        (plain,) = _extract_detections(self._prediction(False), 60)
        self.assertNotIn('polygons', plain, 'un modèle qui ne segmente pas : la boîte seule')


class ContourPassAttachesWithoutErasingTest(TestCase):
    """Passe « Contours des objets » (2026-12-18) : sur une session détectée SANS contours, le modèle
    repassé sur les seules images détectées accroche le contour à la détection rangée — la boîte, les
    marquages, les positions prédites et tout le reste de l'image restent tels quels."""

    def setUp(self):
        import numpy as np
        from django.contrib.auth import get_user_model
        from wama_lab.cam_analyzer.models import (AnalysisProfile, AnalysisSession, CameraView,
                                                  DetectionFrame)
        user = get_user_model().objects.create_user('object_contours_test', password='x')
        profile = AnalysisProfile.objects.create(user=user, name='p', model_path='yolo26s-seg.pt')
        session = AnalysisSession.objects.create(user=user, profile=profile)
        self.cam = CameraView.objects.create(session=session, position='front',
                                             video_file='cam_analyzer/test/front.mp4')
        self.marking = {'type': 'sam3_marking', 'label': 'crossing', 'polygon': [[0, 0], [5, 0], [5, 5]]}
        self.car = {'class_id': 2, 'class_name': 'car', 'bbox': [10.0, 20.0, 30.0, 40.0], 'track_id': 1,
                    'distance_m': 12.5, 'global_track_id': 7}
        self.ghost = {'class_id': 2, 'class_name': 'car', 'bbox': [50.0, 5.0, 70.0, 15.0], 'predicted': True}
        done = {'class_id': 2, 'class_name': 'car', 'bbox': [0.0, 0.0, 9.0, 9.0], 'polygons': [[[0, 0], [9, 0], [9, 9]]]}
        DetectionFrame.objects.create(camera=self.cam, frame_number=10, timestamp=1.0, processing_time_ms=0,
                                      detections=[self.car, self.marking, self.ghost])
        DetectionFrame.objects.create(camera=self.cam, frame_number=11, timestamp=1.1, processing_time_ms=0,
                                      detections=[done])
        DetectionFrame.objects.create(camera=self.cam, frame_number=12, timestamp=1.2, processing_time_ms=0,
                                      detections=[{'type': 'road_mask', 'polygon': [[0, 0], [1, 0], [1, 1]]}])
        data = np.zeros((2, 60, 80), np.uint8)
        data[0, 21:41, 11:31] = 1
        data[1, 5:16, 50:71] = 1
        from types import SimpleNamespace as NS
        T = DetectionKeepsTheContourTest._T
        self.result = NS(boxes=[NS(xyxy=T([[11, 21, 30, 40]]), cls=2), NS(xyxy=T([[50, 5, 70, 15]]), cls=2)],
                         names={2: 'car'}, masks=NS(data=data), orig_shape=(60, 80))

    def test_the_contour_reaches_the_stored_detection_and_nothing_else_moves(self):
        from unittest import mock
        import numpy as np
        from wama_lab.cam_analyzer.models import DetectionFrame
        from wama_lab.cam_analyzer.utils import object_contours as oc
        cap = mock.MagicMock()
        cap.isOpened.return_value = True
        cap.get.side_effect = lambda prop: {3: 80, 4: 60}.get(prop, 0)
        cap.read.return_value = (True, np.zeros((60, 80, 3), np.uint8))
        model = mock.MagicMock()
        model.predict.return_value = [self.result]
        with mock.patch('cv2.VideoCapture', return_value=cap):
            rep = oc.contours_for_camera(self.cam, model, device='cpu')
        self.assertEqual(1, model.predict.call_count, 'only the frame that has an object without contour')
        self.assertEqual((1, 1, 1), (rep['frames'], rep['objects'], rep['attached']))
        self.assertGreater(rep['contour_bytes'], 0)
        car, marking, ghost = DetectionFrame.objects.get(camera=self.cam, frame_number=10).detections
        self.assertIn('polygons', car)
        self.assertEqual({k: v for k, v in car.items() if k != 'polygons'}, self.car, 'the box and the rest stay')
        self.assertEqual(self.marking, marking)
        self.assertEqual(self.ghost, ghost, 'a predicted position is not a detection of the model')
