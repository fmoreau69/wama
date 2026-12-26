"""Detection by an ENSEMBLE of models (2026-10-10) — held without any model loaded.

A frame detector writes only `detect_frames` : the common loop keeps the asked classes above
its threshold and builds the document ; documents of several detectors are joined ; ultralytics
models go through `Anonymize`, any other through its own backend ; the coverage adds models per
class and ranks them by their MEASURED miss rate when the whole lot is measured. (The recall
bench's container counts are tested with the bench, `model_manager/tests/tests_bench_boxes.py`.)
"""
import os
import shutil
import tempfile
from unittest import mock

import cv2
import numpy as np
from django.test import SimpleTestCase, TestCase

from wama.common.utils import detections as dets


def _doc(engine, models, frames, tag=None):
    doc = dets.new_document(media='video', width=64, height=48, fps=10, frame_count=5,
                            engine=engine, models=models, classes=['plate'])
    for index, found in frames.items():
        dets.add(doc, index, found)
    if tag:
        doc['tag'] = tag
    return doc


class MergeTest(SimpleTestCase):

    def test_frames_of_several_documents_are_joined_and_their_models_listed(self):
        a = _doc('yolo', ['faces.pt'], {0: [dets.detection(box=[1, 1, 9, 9], label='face')]})
        b = _doc('egoblur', ['anonymizer:egoblur-lp-gen1'],
                 {0: [dets.detection(box=[20, 20, 30, 25], label='license_plate')],
                  3: [dets.detection(box=[2, 2, 8, 8], label='license_plate')]})
        union = dets.merge([a, b])
        self.assertEqual(('yolo+egoblur', 'multi-model'), (union['engine'], union['tag']))
        self.assertEqual(['faces.pt', 'anonymizer:egoblur-lp-gen1'], union['models'])
        by_frame = {f['i']: [d['label'] for d in f['d']] for f in union['frames']}
        self.assertEqual({0: ['face', 'license_plate'], 3: ['license_plate']}, by_frame)

    def test_the_union_of_two_cadences_is_read_at_the_widest_step(self):
        a = _doc('yolo', ['faces.pt'], {0: [dets.detection(box=[1, 1, 9, 9], label='face')]})
        b = _doc('locate_anything', ['huggingface:nvidia/LocateAnything-3B'],
                 {0: [dets.detection(box=[20, 20, 30, 25], label='logo')]})
        b['decimation'] = 10
        self.assertEqual(10, dets.merge([a, b])['decimation'])
        self.assertNotIn('decimation', dets.merge([a, _doc('yolo', ['p.pt'], {})]))

    def test_a_single_document_is_returned_as_is(self):
        a = _doc('yolo', ['x.pt'], {}, tag='yolo11n')
        self.assertIs(a, dets.merge([a]))


class _FakeDetector:
    """Built lazily : the base class lives behind the backend package import."""

    @staticmethod
    def make(results, batch=1):
        from wama.common.backends.detection_base import FrameDetectionBackend

        class Fake(FrameDetectionBackend):
            ENGINE = 'fake'
            name = 'fake'
            BATCH_SIZE = batch
            calls = []

            def load(self, model=None):
                self._on = True
                return True

            @property
            def is_loaded(self):
                return getattr(self, '_on', False)

            def unload(self):
                self._on = False

            def detect_frames(self, images, threshold):
                Fake.calls.append(len(images))
                return [results(len(Fake.calls) - 1, k) for k in range(len(images))]
        return Fake()


class FrameDetectionLoopTest(SimpleTestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.video = os.path.join(self.folder, 'clip.mp4')
        writer = cv2.VideoWriter(self.video, cv2.VideoWriter_fourcc(*'mp4v'), 10, (64, 48))
        for _ in range(5):
            writer.write(np.zeros((48, 64, 3), np.uint8))
        writer.release()

    def test_only_the_asked_classes_above_the_threshold_are_kept_by_batch(self):
        def results(call, k):
            return [dets.detection(box=[1, 1, 9, 9], label='License_Plate', conf=0.9),
                    dets.detection(box=[1, 1, 9, 9], label='car', conf=0.9),
                    dets.detection(box=[1, 1, 9, 9], label='plate', conf=0.1)]
        detector = _FakeDetector.make(results, batch=2)
        done = []
        doc = detector.detect(media_path=self.video, classes2blur=['plate'],
                              detection_threshold=0.25, progress=lambda d, t: done.append(d))
        self.assertEqual([2, 2, 1], type(detector).calls, 'frames go by batches of BATCH_SIZE')
        self.assertEqual([0, 1, 2, 3, 4], [f['i'] for f in doc['frames']])
        self.assertEqual({'License_Plate'}, {d['label'] for f in doc['frames'] for d in f['d']},
                         'the alias is kept, the car and the weak plate are dropped')
        self.assertEqual(('fake', 'video', 5, 'fake'),
                         (doc['engine'], doc['media'], doc['frame_count'], doc['tag']))
        self.assertEqual(5, done[-1])

    def test_a_model_with_its_own_score_scale_is_blurred_at_its_measured_threshold(self):
        """2026-11-26 (`ROADMAP §17quater` 2b) : EgoBlur's 0.1 is YOLO's 0.25. A model that
        declares its measured threshold gets the card's floor at ITS scale, and its scores come
        back at the common scale, that threshold worth the default : the common blur threshold
        blurs what its measured threshold kept — before, a raw 0.1 plate was dropped at 0.25."""
        seen = []

        def results(call, k):
            return [dets.detection(box=[1, 1, 9, 9], label='plate', conf=0.1),
                    dets.detection(box=[20, 1, 29, 9], label='plate', conf=0.05)]
        detector = _FakeDetector.make(results)
        type(detector).own_scale_threshold = lambda self: 0.1
        original = type(detector).detect_frames
        type(detector).detect_frames = lambda self, images, t: seen.append(t) or original(self, images, t)
        doc = detector.detect(media_path=self.video, classes2blur=['plate'],
                              detection_threshold=0.10)
        self.assertAlmostEqual(0.04, seen[0], 6, 'a floor 0.10 reaches the model at its scale')
        self.assertEqual({0.25, 0.125}, {d['conf'] for f in doc['frames'] for d in f['d']})
        self.assertEqual(5, dets.count(dets.confident(doc, 0.25)),
                         'the measured threshold blurs at the default threshold')
        self.assertAlmostEqual(0.3, detector.to_own_score(detector.to_common_score(0.3)), 6)
        plain = _FakeDetector.make(results)
        self.assertEqual(0.3, plain.to_common_score(0.3), 'a common-scale model is left as is')

    def test_a_failing_batch_leaves_its_frames_empty_and_the_media_goes_on(self):
        def results(call, k):
            if call == 1:
                raise RuntimeError('one batch fails')
            return [dets.detection(box=[1, 1, 9, 9], label='plate', conf=0.9)]
        detector = _FakeDetector.make(results, batch=2)
        doc = detector.detect(media_path=self.video, classes2blur=['plate'])
        self.assertEqual([0, 1, 4], [f['i'] for f in doc['frames']])

    def test_a_decimated_video_analyses_one_frame_in_n_and_the_blur_deduces_the_others(self):
        """2026-11-19 (Fabien : a decimation setting, reachable, for every model, adapted per
        model). The card's step wins ; under « auto » (0) a detector's declared rate decides ;
        the document says it, and the blur reads the skipped frames as UNSEEN — filled whatever
        the interpolation settings say (a face blurred one frame in two would flicker)."""
        def results(call, k):
            return [dets.detection(box=[10, 10, 20, 20], label='plate', conf=0.9)]
        detector = _FakeDetector.make(results, batch=1)
        doc = detector.detect(media_path=self.video, classes2blur=['plate'],
                              detection_decimation=2)
        self.assertEqual([0, 2, 4], [f['i'] for f in doc['frames']])
        self.assertEqual(3, len(type(detector).calls), 'skipped frames are never analysed')
        self.assertEqual(2, doc['decimation'])
        filled = dets.by_frame(doc, interpolate=False, max_gap=0)
        self.assertEqual([0, 1, 2, 3, 4], sorted(i for i, found in filled.items() if found))
        self.assertEqual({'license plate': 1}, dets.objects_by_label(doc, window=0),
                         'the skipped frames never split an object')
        type(detector).ANALYSIS_RATE = 5.0                    # 10 fps : one frame in two
        self.assertEqual(2, detector.decimation_for(fps=10, detection_decimation=0))
        self.assertEqual(3, detector.decimation_for(fps=10, detection_decimation=3),
                         "the card's setting wins")
        type(detector).ANALYSIS_RATE = None
        self.assertEqual(1, detector.decimation_for(fps=10), 'no declared rate : every frame')
        plain = _FakeDetector.make(results).detect(media_path=self.video, classes2blur=['plate'])
        self.assertNotIn('decimation', plain, 'every frame analysed : nothing to say')

    def test_under_the_card_cut_only_the_kept_frames_are_analysed_at_their_source_rank(self):
        """2026-12-01 (`ROUTE §10.7.14 ⑱`) : 5 frames at 10 fps (0.0 … 0.4 s), the card keeps
        [0, 0.15] and [0.3, 0.5] — frames 0, 1, 3, 4 are analysed, filed at their rank in the
        SOURCE (the axis of the preview), the document says the kept ranges ; with a decimation
        of 2, frame 2 is masked and 4 stays. The YOLO path reads the same frames (`_kept_results`,
        by chunks of a list — ultralytics streams only a whole file)."""
        from wama.common.backends.anonymize import Anonymize

        def results(call, k):
            return [dets.detection(box=[10, 10, 20, 20], label='plate', conf=0.9)]
        kept = [[0.0, 0.15], [0.3, 0.5]]
        detector = _FakeDetector.make(results, batch=2)
        doc = detector.detect(media_path=self.video, classes2blur=['plate'], kept=kept)
        self.assertEqual([0, 1, 3, 4], [f['i'] for f in doc['frames']])
        self.assertEqual([2, 2], type(detector).calls, 'the masked frame is never analysed')
        self.assertEqual(kept, doc['kept'])
        decimated = _FakeDetector.make(results, batch=1).detect(
            media_path=self.video, classes2blur=['plate'], kept=kept, detection_decimation=2)
        self.assertEqual([0, 4], [f['i'] for f in decimated['frames']])
        self.assertNotIn('kept', _FakeDetector.make(results).detect(
            media_path=self.video, classes2blur=['plate']), 'no cut : nothing to say')

        seen = []

        class _Yolo:
            def predict(self, source, **options):
                seen.append(len(source))
                return [f'result {len(seen)}.{k}' for k in range(len(source))]
        engine = Anonymize.__new__(Anonymize)
        engine.task, engine.ret_mask, engine.KEPT_CHUNK = 'segment', False, 3
        pairs = list(engine._kept_results({'yolo': _Yolo()}, [0], 'cpu', self.video, 1, kept,
                                          64, 0.25))
        self.assertEqual([0, 1, 3, 4], [rank for rank, _result in pairs])
        self.assertEqual([3, 1], seen, 'by chunks of KEPT_CHUNK, the last one shorter')

    def test_an_unreadable_picked_frame_stops_the_reading_unless_it_is_skipped(self):
        """2026-12-26 (revérification) : `media_cut.read_frames`, la lecture commune — une image choisie qui ne
        se décode pas ARRÊTE la lecture par défaut (celle de `kept_frames`, inchangée), et n'est que SAUTÉE sous
        `skip_unreadable` (celle d'une passe qui lisait sa vidéo à la main avant de l'emprunter)."""
        from wama.common.utils.media_cut import read_frames

        class _Capture:
            def __init__(self):
                self.at = -1

            def grab(self):
                self.at += 1
                return self.at < 6

            def retrieve(self):
                return self.at != 2, self.at

        def every(_rank):
            return True
        self.assertEqual([0, 1], [rank for rank, _image, _c in read_frames(_Capture(), every)])
        self.assertEqual([0, 1, 3, 4, 5],
                         [rank for rank, _image, _c in read_frames(_Capture(), every, skip_unreadable=True)])


class CommonTrackingTest(SimpleTestCase):
    """2026-11-26 (`ROADMAP §17quater` 2c) : ONE tracker, after detection, on the union of the
    detectors — the cam_analyzer's tracker and settings, without the image. Nothing is dropped : a
    followed box gets its track, the others stay as they are ; one class at a time."""

    def _doc(self):
        doc = dets.new_document(media='video', width=640, height=480, fps=10, frame_count=10,
                                engine='x', models=[])
        for i in range(10):
            dets.add(doc, i, [
                dets.detection(box=[100 + 3 * i, 100, 140 + 3 * i, 150], label='face', conf=0.9),
                dets.detection(box=[400, 300, 430, 340], label='face', conf=0.15),
                dets.detection(box=[102 + 3 * i, 102, 142 + 3 * i, 152], label='license_plate',
                               conf=0.8, track=f'm1:{i}')])
        return doc

    def test_one_track_per_object_and_nothing_dropped(self):
        from wama.common.utils.detection_tracking import track_document
        doc = self._doc()
        tracked = track_document(doc)
        self.assertEqual(dets.count(doc), dets.count(tracked), 'no box is dropped')
        face = {d.get('track') for f in tracked['frames'] for d in f['d'] if d['conf'] == 0.9}
        weak = {d.get('track') for f in tracked['frames'] for d in f['d'] if d['conf'] == 0.15}
        plate = {d.get('track') for f in tracked['frames'] for d in f['d'] if d['label'] == 'license_plate'}
        self.assertEqual(1, len(face), 'the face is ONE object, its first frame included')
        self.assertNotIn(None, face)
        self.assertEqual({None}, weak, 'a weak box founds no track — it stays, untracked')
        self.assertNotIn('object_conf', tracked['frames'][0]['d'][0],
                         'the tracker gives tracks ; the object confidence is the common rule')
        self.assertEqual(1, len(plate), "the detector's own tracks give way to the common one")
        self.assertNotEqual(face, plate, 'a face never shares a track with a plate')
        self.assertEqual(['m1:0'], [d['track'] for d in doc['frames'][0]['d'] if d.get('track')],
                         'the document itself is left as it was')

    def test_the_detector_set_tracks_after_detection_and_yolo_does_not_track_while_detecting(self):
        """Measured 2026-11-26 on two real videos (#182, #178) : the HEAD path (`.track()`) against
        `.predict()` + the common tracking — 0 blurred box lost, 125 and 659 gained."""
        import inspect

        from wama.common.backends.anonymize import Anonymize
        from wama.common.catalog.data_types import DataType
        from wama.common.services import detection_ensemble
        from wama.common.services.fusion_process import fusion_method
        self.assertNotIn(".track(", inspect.getsource(Anonymize.detect),
                         'a tracker while detecting drops every box it does not follow')
        # 2026-12-21 : the union is THE fusion function of the « detections » type, registered by the
        # substrate ; the set of detectors draws it from the registry, like the « Meilleure version » step.
        self.assertIs(detection_ensemble.union_of_versions,
                      fusion_method(DataType.DETECTIONS, detection_ensemble.UNION))
        self.assertIn('fusion_method(DataType.DETECTIONS, UNION)',
                      inspect.getsource(detection_ensemble.DetectorSet.detect))
        self.assertIn('dets.with_object_conf(track_document(dets.merge(',
                      inspect.getsource(detection_ensemble.union_of_versions))

    def test_an_image_is_returned_as_is(self):
        from wama.common.utils.detection_tracking import track_document
        doc = dets.new_document(media='image', width=10, height=10)
        dets.add(doc, 0, [dets.detection(box=[1, 1, 5, 5], label='face', conf=0.9)])
        self.assertIs(doc, track_document(doc))


class CombinedDetectorsRoutingTest(SimpleTestCase):
    """Ultralytics models go TOGETHER through `Anonymize` ; every other model through ITS
    backend, with its own classes ; the documents are joined."""

    def test_each_model_goes_through_its_own_engine(self):
        from wama.common.services import detection_ensemble
        yolo = mock.Mock()
        yolo.return_value.detect.return_value = _doc(
            'yolo', ['faces.pt'], {0: [dets.detection(box=[1, 1, 9, 9], label='face')]})
        other = mock.Mock()
        other.detect.return_value = _doc(
            'egoblur', ['anonymizer:egoblur-lp-gen1'],
            {1: [dets.detection(box=[2, 2, 9, 9], label='license_plate')]})
        engines = {'anonymizer:yolo:faces.pt': 'ultralytics',
                   'anonymizer:egoblur-lp-gen1': 'torchscript'}
        with mock.patch.object(detection_ensemble, 'engine_of', side_effect=engines.get), \
                mock.patch('wama.common.backends.anonymize.Anonymize', yolo), \
                mock.patch('wama.common.backends.manager.backend_instance_for_key',
                           return_value=other) as door:
            doc = detection_ensemble.detect_with_models(
                [{'model_key': 'anonymizer:yolo:faces.pt', 'path': '/w/faces.pt',
                  'classes': ['face']},
                 {'model_key': 'anonymizer:egoblur-lp-gen1', 'classes': ['plate']}],
                media_path='/in/clip.mp4', classes2blur=['face', 'plate'])
        loaded = yolo.return_value.load_model.call_args.kwargs['models']
        self.assertEqual(['anonymizer:yolo:faces.pt'], [m['model_key'] for m in loaded])
        door.assert_called_once_with('anonymizer:egoblur-lp-gen1', None)
        self.assertEqual(['plate'], other.detect.call_args.kwargs['classes2blur'])
        self.assertEqual([0, 1], [f['i'] for f in doc['frames']])
        self.assertEqual('multi-model', doc['tag'], 'the documents are joined, nothing voted away')

    def test_the_union_of_versions_keeps_everything_and_says_each_count(self):
        """The fusion function of the « detections » type (2026-12-21) : what each version saw stays,
        and the analysis says the count of the union and of each version — an empty version adds none."""
        from wama.common.services.detection_ensemble import union_of_versions
        first = _doc('yolo', ['faces.pt'], {0: [dets.detection(box=[1, 1, 9, 9], label='face')]})
        second = _doc('egoblur', ['lp'], {0: [dets.detection(box=[20, 20, 30, 30], label='plate')],
                                          3: [dets.detection(box=[2, 2, 9, 9], label='plate')]})
        fused = union_of_versions({'a': first, 'b': second, 'c': {}}, ['a', 'b', 'c'])
        self.assertEqual(3, fused['found'])
        self.assertEqual({'a': 1, 'b': 2}, fused['by_version'])
        self.assertEqual({'face', 'plate'}, {d['label'] for f in fused['document']['frames']
                                             for d in f['d']})
        self.assertEqual('3 détection(s) réunie(s)', fused['summary'])


class RouteConceptsTest(SimpleTestCase):
    """2026-11-24 (`ROADMAP §17quater` A.2) — the CONCEPTS of a description go to the dedicated
    detector the caller's coverage finds, the rest to the model that reads a description, which
    receives only that part ; the plan says who looks for each concept. Held with a stub coverage :
    the router decides nothing the coverage does not say."""

    @staticmethod
    def _cover(wanted):
        known = {'face': 'anonymizer:yolo:faces.pt', 'human face': 'anonymizer:yolo:faces.pt',
                 'car': 'anonymizer:yolo:coco.pt'}
        models = [{'model_key': known[w], 'classes': [w]} for w in wanted if w in known]
        return {'models': models, 'unsupported_classes': [w for w in wanted if w not in known]}

    def test_a_covered_concept_goes_to_its_detector_and_the_rest_to_the_open_model(self):
        from wama.common.services.detection_ensemble import route_concepts
        route = route_concepts(['human face', 'logo', 'street sign', 'logo'], cover=self._cover,
                               open_model_key='anonymizer:sam3')
        self.assertEqual(['anonymizer:yolo:faces.pt', 'anonymizer:sam3'],
                         [m['model_key'] for m in route['models']])
        self.assertEqual('logo, street sign', route['models'][1]['prompt'],
                         'the open model gets only what no dedicated detector covers')
        self.assertEqual([('human face', ['anonymizer:yolo:faces.pt']), ('logo', ['anonymizer:sam3']),
                          ('street sign', ['anonymizer:sam3'])],
                         [(s['concept'], s['by']) for s in route['plan']])
        self.assertEqual([], route['unrouted'])

    def test_without_an_open_model_what_nobody_looks_for_is_named(self):
        from wama.common.services.detection_ensemble import route_concepts
        route = route_concepts(['face', 'logo'], cover=self._cover)
        self.assertEqual(['anonymizer:yolo:faces.pt'], [m['model_key'] for m in route['models']])
        self.assertEqual(['logo'], route['unrouted'])
        self.assertEqual([], [s['by'] for s in route['plan'] if s['concept'] == 'logo'][0])
        self.assertEqual({'models': [], 'plan': [], 'unrouted': []},
                         route_concepts([], cover=self._cover))

    def test_a_concept_with_attributes_goes_bare_to_its_detector_and_whole_to_the_open_model(self):
        """2026-11-25 (B) : « red car » — the coverage judges the bare class, the plan keeps the
        colour for the qualification ; the open model reads the whole phrase itself, so its step
        has nothing left to measure."""
        from wama.common.services.detection_ensemble import route_concepts
        route = route_concepts(['red car', 'blue logo', 'small face in the background'],
                               cover=self._cover, open_model_key='anonymizer:sam3')
        self.assertEqual([['car'], ['face'], None], [m['classes'] for m in route['models']])
        self.assertEqual('blue logo', route['models'][2]['prompt'])
        self.assertEqual([{'concept': 'car', 'by': ['anonymizer:yolo:coco.pt'], 'attrs': {'color': 'red'}},
                          {'concept': 'blue logo', 'by': ['anonymizer:sam3']},
                          {'concept': 'face', 'by': ['anonymizer:yolo:faces.pt'],
                           'attrs': {'size': 'small', 'plane': 'background'}}], route['plan'])
        self.assertEqual(['blue logo'], route_concepts(['blue logo'], cover=self._cover)['unrouted'],
                         'what nobody looks for is named as it was asked')

    def test_a_relation_searches_both_objects_and_the_owner_alone_is_not_a_target(self):
        """2026-11-25 (B, relations and rank) : « nearest face of red car » — the face and the car
        are both looked for, each by who covers it ; the step keeps its rank and what it belongs
        to ; an object asked only to relate has its own step, marked `owner`.

        2026-12-24 (« le visage de la petite fille vêtue de rouge », every face of the photo blurred) : an
        owner the OPEN model searches by itself is said `described` — what it returns is its answer, nothing
        is measured after it, and the selection relies on it (`detections._belongs`). An owner a dedicated
        detector searches, measured afterwards or not, is not : the expected plans below held `{'concept':
        'bus'}` alone until then."""
        from wama.common.services.detection_ensemble import route_concepts
        route = route_concepts(['nearest face of red car', 'logo on bus'], cover=self._cover,
                               open_model_key='anonymizer:sam3')
        self.assertEqual('logo, bus', route['models'][-1]['prompt'])
        self.assertEqual([
            {'concept': 'face', 'by': ['anonymizer:yolo:faces.pt'], 'rank': 'nearest',
             'of': {'concept': 'car', 'attrs': {'color': 'red'}}},
            {'concept': 'logo', 'by': ['anonymizer:sam3'], 'of': {'concept': 'bus', 'described': True}},
            {'concept': 'car', 'by': ['anonymizer:yolo:coco.pt'], 'owner': True},
            {'concept': 'bus', 'by': ['anonymizer:sam3'], 'owner': True}], route['plan'])
        girl = route_concepts(['face of little girl wearing red', 'face of car'], cover=self._cover,
                              open_model_key='anonymizer:sam3')['plan']
        self.assertEqual([{'concept': 'little girl wearing red', 'described': True}, {'concept': 'car'}],
                         [step['of'] for step in girl[:2]], 'the phrase the open model reads ; a dedicated class')
        spared = [step for step in route_concepts(['face except face of driver'], cover=self._cover,
                                                  open_model_key='anonymizer:sam3')['plan'] if step.get('except')]
        self.assertTrue(spared and not any((step.get('of') or {}).get('described') for step in spared),
                        'what SPARES is measured, never believed on the answer of the model')
        self.assertNotIn('described', route_concepts(['logo on bus'], cover=self._cover)['plan'][0]['of'],
                         'nobody searches the owner : nothing answers for it')
        both = route_concepts(['face of person', 'person'], cover=self._cover)['plan']
        self.assertFalse(any(step.get('owner') for step in both),
                         'asked for itself too : not an owner only')

    def test_what_is_spared_is_searched_and_has_its_own_step(self):
        """2026-12-03 (« les visages sauf celui du premier plan ») : the models look for the object and
        for what is spared, the plan says which is which ; an attribute spared among objects searched
        as they are is MEASURED on them, not asked again of the model that reads a phrase."""
        from wama.common.services.detection_ensemble import route_concepts
        FACES, SAM3 = ['anonymizer:yolo:faces.pt'], ['anonymizer:sam3']
        route = route_concepts(['logo except blue logo', 'face except face of red car except nearest face', 'car except child'],
                               cover=self._cover, open_model_key='anonymizer:sam3')
        self.assertEqual('logo, child', route['models'][-1]['prompt'])
        self.assertEqual([
            {'concept': 'logo', 'by': SAM3}, {'concept': 'face', 'by': FACES},
            {'concept': 'car', 'by': ['anonymizer:yolo:coco.pt']},
            {'concept': 'logo', 'by': SAM3, 'attrs': {'color': 'blue'}, 'except': True, 'from': 'logo'},
            {'concept': 'face', 'by': FACES, 'of': {'concept': 'car', 'attrs': {'color': 'red'}},
             'except': True, 'from': 'face'},
            {'concept': 'face', 'by': FACES, 'rank': 'nearest', 'except': True, 'from': 'face'},
            {'concept': 'child', 'by': SAM3, 'except': True, 'from': 'car'}], route['plan'][:7])
        alone = route_concepts(['face', 'except face in the background'], cover=self._cover)['plan']
        self.assertEqual({'concept': 'face', 'by': FACES, 'attrs': {'plane': 'background'}, 'except': True}, alone[1])
        for said in (['everything except face'], ['everything except face', 'car'], ['car', 'everything except face']):
            with self.subTest(said=said):              # « tout sauf les visages et les voitures », cut in two
                plan = route_concepts(said, cover=self._cover)['plan']
                self.assertTrue(all(s.get('except') for s in plan), 'nothing named is to be blurred : the caller says no')
                self.assertEqual({'face'} | ({'car'} & set(said)), {s['concept'] for s in plan})
                self.assertEqual({'alone'}, {s['void'] for s in plan if s.get('except')})

    def test_what_spares_is_measured_even_under_one_model_that_reads_descriptions(self):
        """2026-12-03, review : « face of red person » left to that model spared on its word alone ; and
        « my face », whom WAMA does not know, would be answered yes on any face."""
        from wama.common.services.detection_ensemble import route_concepts
        ask = lambda *said: route_concepts(said, cover=lambda wanted: {}, open_model_key='la')   # noqa: E731
        route = ask('face except face of red person', 'small logo except blue logo')
        self.assertEqual('face, small logo, person, logo', route['models'][0]['prompt'])
        spared = [s for s in route['plan'] if s.get('except')]
        self.assertEqual([{'concept': 'person', 'attrs': {'color': 'red'}}, {'color': 'blue'}],
                         [spared[0]['of'], spared[1]['attrs']])
        # What the language model really writes of « sauf le mien / celui de Paul / de mon fils / Marie » (2026-12-04).
        for asked, spared in (('face', 'my face'), ('face', 'face of me'), ('face', 'face of Paul'), ('face', 'face of son'),
                              ('person', 'face of Marie Dupont'), ('person', 'person named Marie Dupont'),
                              ('face', 'face of paul'), ('faces', 'Paul'), ('child', 'paul'), ('badge', 'badge of Marie'),
                              ('person', 'person Marie'), ('license plate', 'license plate of Paul'),
                              ('face', 'face of Guy'), ('person', 'guy'), ('person', 'PAUL'), ('person', 'person McDonald'),
                              ('face', "paul's face"), ('person', 'person called paul'), ('face', 'face of man paul'),
                              ('everyone', 'Paul'), ('document', 'document of Marie'), ('face', 'face of Brown'),
                              ('person', 'person Young'),
                              ('license plate', 'license plate AB-123-CD')):
            with self.subTest(spared=spared):
                somebody = ask(f'{asked} except {spared}')
                self.assertEqual(asked, somebody['models'][0]['prompt'], 'never searched')
                self.assertEqual({'concept': spared, 'by': [], 'except': True, 'from': asked, 'void': 'somebody'},
                                 somebody['plan'][1])
        for said in ('person except person', 'face except human face'):
            self.assertEqual('same', ask(said)['plan'][1]['void'])
        for spared in ('logo except Renault logo', 'face except face of driver', 'person except child', 'Person except Child',
                       'Face except Face in the foreground', 'person except person in T-shirt', 'logo except US logo',
                       'faces except faces of children', 'license plate except license plate of white van',
                       'person except person wearing helmet', 'face except face on poster', 'person except policemen',
                       'person except statue', 'person except person on stage', 'car except Renault car',
                       'person except person on the left', 'person except person in wheelchair'):
            with self.subTest(spared=spared):
                self.assertNotIn('void', ask(spared)['plan'][1])
        for said in (['face', 'except Paul'], ['face', 'car', 'except paul'], ['car', 'face', 'except paul']):
            self.assertEqual('somebody', ask(*said)['plan'][-1]['void'], 'given alone, it goes for each request beside it')
        self.assertNotIn('void', ask('logo', 'except Renault')['plan'][-1], 'a brand, beside a logo')
        for whole in ('the whole image', 'visible object'):
            self.assertEqual(['alone'], [s['void'] for s in ask(f'{whole} except face')['plan']])
        nobody = ask('everything except my face')
        self.assertEqual(([], ['alone']), (nobody['models'], [s['void'] for s in nobody['plan']]), 'understood, and said')
        self.assertEqual({'models': [], 'plan': [], 'unrouted': []}, ask())

    def test_the_open_model_of_a_detector_set_receives_its_own_part(self):
        from wama.common.services import detection_ensemble
        sam3 = mock.Mock()
        sam3.detect.return_value = _doc('sam3', ['sam3'], {})
        with mock.patch.object(detection_ensemble, 'engine_of', return_value='sam3'), \
                mock.patch('wama.common.backends.manager.backend_instance_for_key',
                           return_value=sam3):
            detection_ensemble.detect_with_models(
                [{'model_key': 'anonymizer:sam3', 'classes': None, 'prompt': 'logo'}],
                media_path='/in/clip.mp4', sam3_prompt='human face, logo')
        self.assertEqual('logo', sam3.detect.call_args.kwargs['prompt'])

    def test_a_detector_reads_the_part_it_is_given_before_the_card_prompt(self):
        from wama.common.backends.detection_base import FrameDetectionBackend
        self.assertEqual('logo', FrameDetectionBackend.prompt_of(prompt='logo', sam3_prompt='face'))
        self.assertEqual('face', FrameDetectionBackend.prompt_of(sam3_prompt='face'))
        self.assertEqual('', FrameDetectionBackend.prompt_of(prompt='', sam3_prompt='face'),
                         'an EMPTY given part stays empty : it never falls back to the card')


class CombinedDetectorsCoverageTest(TestCase):
    """`models_per_class` adds models for the covered classes ; within a class that the common
    cascade ranks by its internal measure (the class as a family, 2026-12-23), the lowest
    MEASURED miss rate wins — before the specialisation proxy."""

    def setUp(self):
        from wama.model_manager.models import AIModel
        self.rows = {}
        for key, classes, vram in (('anonymizer:yolo:yolov8m-plates.pt', ['plate'], 0.4),
                                   ('anonymizer:egoblur-lp-gen1', ['license_plate'], 2.0),
                                   ('anonymizer:rtdetr-v2-license-plate', ['license_plate'], 1.0),
                                   ('anonymizer:yolo:faces.pt', ['face'], 0.2)):
            self.rows[key] = AIModel.objects.create(
                model_key=key, name=key.rsplit(':', 1)[-1], model_type='vision',
                source='anonymizer', is_downloaded=True, is_available=True, vram_gb=vram,
                capabilities={'task': 'detect', 'classes': classes})

    def _measure(self, key, miss, ms=None):
        """A measured miss rate ; `ms` also times the model in the COMMON ETA loop (seconds per
        image, catalogue key, this hardware) — where the bench puts it."""
        from wama.common.models import ResultEvaluation
        from wama.common.services.model_coverage import class_measure_detail, miss_metric
        ResultEvaluation.objects.create(
            app='model_manager', object_type='DetectionBench', object_id=self.rows[key].pk,
            model_key=key, metric=miss_metric('plate'), value=miss, direction='lower',
            protocol='containment_v1', reference_sha256='ref', reference_name='plates.json',
            # What the bench writes (2026-12-23): the class as the FAMILY of its items.
            detail={'errors': round(miss * 100), 'reference_length': 100, 'unit': 'object',
                    **class_measure_detail('plate', 'plates.json', round(miss * 100), 100)})
        if ms is not None:
            from wama.model_manager.models import ModelRuntimeStat
            from wama.model_manager.services.eta_estimator import hardware_fingerprint
            ModelRuntimeStat.objects.create(model_key=key, hardware_fingerprint=hardware_fingerprint(),
                                            unit='image', per_unit_ema_seconds=ms / 1000,
                                            samples=1)

    def test_with_learned_speeds_the_intent_trades_recall_for_speed(self):
        self._measure('anonymizer:yolo:yolov8m-plates.pt', 0.87, ms=10)
        self._measure('anonymizer:egoblur-lp-gen1', 0.40, ms=90)
        self._measure('anonymizer:rtdetr-v2-license-plate', 0.60, ms=40)
        self.assertEqual('anonymizer:yolo:yolov8m-plates.pt', self._plates(quality_intent=0)[0],
                         'fast : the fastest model')
        self.assertEqual('anonymizer:rtdetr-v2-license-plate', self._plates(quality_intent=50)[0],
                         'balanced : the common rule of every app (model_selector.intent_choice)')
        self.assertEqual('anonymizer:egoblur-lp-gen1', self._plates(quality_intent=100)[0],
                         'quality : the model that finds the most')
        self.assertEqual(['anonymizer:yolo:yolov8m-plates.pt', 'anonymizer:egoblur-lp-gen1'],
                         self._plates(quality_intent=0, models_per_class=2),
                         'the next ensemble models still come by recall')
        self.assertEqual('anonymizer:egoblur-lp-gen1', self._plates()[0],
                         'no intent given : recall alone, as before')

    def test_the_declared_recall_floor_keeps_a_fast_model_that_finds_nothing_out(self):
        """The fastest plate model finds 13 % : with a floor at 60 % of the best (60 %), speed
        only arbitrates between the two that clear 36 %."""
        self._measure('anonymizer:yolo:yolov8m-plates.pt', 0.87, ms=10)
        self._measure('anonymizer:egoblur-lp-gen1', 0.40, ms=90)
        self._measure('anonymizer:rtdetr-v2-license-plate', 0.60, ms=40)
        self.assertEqual('anonymizer:rtdetr-v2-license-plate',
                         self._plates(quality_intent=0, min_relative_recall=0.6)[0])
        self.assertEqual('anonymizer:egoblur-lp-gen1',
                         self._plates(quality_intent=100, min_relative_recall=0.6)[0])

    def test_a_lot_timed_in_part_keeps_the_recall_order(self):
        self._measure('anonymizer:yolo:yolov8m-plates.pt', 0.87, ms=10)
        self._measure('anonymizer:egoblur-lp-gen1', 0.40)
        self._measure('anonymizer:rtdetr-v2-license-plate', 0.60, ms=40)
        self.assertEqual('anonymizer:egoblur-lp-gen1', self._plates(quality_intent=0)[0])

    def _plates(self, **options):
        from wama.common.services.model_coverage import couvrir_classes
        result = couvrir_classes(['face', 'plate'], source='anonymizer',
                                 strategie='specialisation', **options)
        return [m['model_key'] for m in result['modeles'] if 'plate' in m['classes']]

    def test_one_model_per_class_by_default(self):
        self.assertEqual(1, len(self._plates()))

    def test_the_measured_lot_ranks_the_plate_detectors(self):
        self._measure('anonymizer:yolo:yolov8m-plates.pt', 0.87)
        self._measure('anonymizer:egoblur-lp-gen1', 0.40)
        self._measure('anonymizer:rtdetr-v2-license-plate', 0.60)
        self.assertEqual(['anonymizer:egoblur-lp-gen1', 'anonymizer:rtdetr-v2-license-plate'],
                         self._plates(models_per_class=2, taille_preferee='m'),
                         'the preferred size does not beat a measured recall')

    def test_a_single_measured_model_does_not_rank_its_class(self):
        """The common cascade's rule: a measure ranks from TWO models on the same references."""
        self._measure('anonymizer:egoblur-lp-gen1', 0.40)
        self.assertEqual('anonymizer:yolo:yolov8m-plates.pt',
                         self._plates(taille_preferee='m')[0],
                         'one measured candidate : the old order holds')

    def test_a_class_measured_in_part_ranks_its_measured_models_first(self):
        """2026-12-23 (decision of Fabien: the Anonymizer on the COMMON cascade, the class as a
        family): the internal stage judges the subset it covers — the measured models come first,
        the unmeasured one after (« le modèle non mesuré perd sa place », `WAMA_QUALITE §0`).
        Until then this brick ranked a class only when ALL its candidates were measured."""
        self._measure('anonymizer:egoblur-lp-gen1', 0.40)
        self._measure('anonymizer:rtdetr-v2-license-plate', 0.60)
        self.assertEqual(['anonymizer:egoblur-lp-gen1', 'anonymizer:rtdetr-v2-license-plate',
                          'anonymizer:yolo:yolov8m-plates.pt'],
                         self._plates(models_per_class=3, taille_preferee='m'))

    def test_a_class_is_ranked_by_its_own_items_even_when_the_models_are_measured_on_others(self):
        """The class as a FAMILY (2026-12-23): two plate detectors also measured on FACES. Read
        through the metric name alone (rows written before the migration `model_manager/0038`),
        the lot compares on two scales and the cascade abstains (« UNE échelle ou aucune ») ;
        ranged by class (`class_measure_detail`), the plates are ranked by their plate items."""
        from wama.common.models import ResultEvaluation
        from wama.common.services.model_coverage import (class_measure_detail, measured_recalls,
                                                         miss_metric)
        from wama.model_manager.models import AIModel
        keys = ['anonymizer:egoblur-lp-gen1', 'anonymizer:rtdetr-v2-license-plate']
        pool = list(AIModel.objects.filter(model_key__in=keys))

        def write(ranged):
            ResultEvaluation.objects.filter(model_key__in=keys).delete()
            for key, plate, face in ((keys[0], 0.40, 0.90), (keys[1], 0.60, 0.20)):
                for cls, miss, ref in (('plate', plate, 'plates.json'), ('face', face, 'faces.json')):
                    errors = round(miss * 100)
                    ResultEvaluation.objects.create(
                        app='model_manager', object_type=f'DetectionBench{cls}',
                        object_id=self.rows[key].pk, model_key=key, metric=miss_metric(cls),
                        value=miss, direction='lower', protocol='containment_v1',
                        reference_sha256=ref, reference_name=ref,
                        detail={'errors': errors, 'reference_length': 100, 'unit': 'object',
                                **(class_measure_detail(cls, ref, errors, 100) if ranged else {})})

        write(ranged=False)
        self.assertEqual({}, measured_recalls(pool, 'plate'), 'two scales, no class: it abstains')
        write(ranged=True)
        self.assertEqual({keys[0]: 0.6, keys[1]: 0.4}, measured_recalls(pool, 'plate'))
        self.assertEqual({keys[0]: 0.1, keys[1]: 0.8}, measured_recalls(pool, 'face'))
        # Relecture du 2026-12-23 : measured on FACES alone, rows not ranged — the cascade falls
        # back on the whole measure (one scale), which is not the plates' : the plates stay unranked.
        ResultEvaluation.objects.filter(model_key__in=keys).delete()
        for key, miss in ((keys[0], 0.90), (keys[1], 0.20)):
            ResultEvaluation.objects.create(
                app='model_manager', object_type='DetectionBenchface', object_id=self.rows[key].pk,
                model_key=key, metric=miss_metric('face'), value=miss, direction='lower',
                protocol='containment_v1', reference_sha256='faces.json', reference_name='faces.json',
                detail={'errors': round(miss * 100), 'reference_length': 100, 'unit': 'object'})
        self.assertEqual({}, measured_recalls(pool, 'plate'),
                         'a measure of another class never ranks this one')

    def test_any_spelling_of_the_class_reads_the_same_measure(self):
        from wama.common.services.model_coverage import measured_recalls
        from wama.model_manager.models import AIModel
        self._measure('anonymizer:yolo:yolov8m-plates.pt', 0.87)
        self._measure('anonymizer:egoblur-lp-gen1', 0.40)
        pool = list(AIModel.objects.filter(model_key__in=['anonymizer:egoblur-lp-gen1',
                                                          'anonymizer:yolo:yolov8m-plates.pt']))
        self.assertEqual({'anonymizer:egoblur-lp-gen1': 0.6,
                          'anonymizer:yolo:yolov8m-plates.pt': 0.13},
                         measured_recalls(pool, 'license_plate'), 'any spelling of the class')


class FrameDetectorResolutionTest(TestCase):
    """The two catalogue keys reach their backend by the common door (declared engine ↔
    `ENGINE`, served model)."""

    def test_the_declared_engines_resolve_to_their_backends(self):
        from wama.common.backends.manager import backend_for_key
        from wama.model_manager.models import AIModel
        for key, engine, expected in (
                ('anonymizer:egoblur-lp-gen1', 'torchscript', 'EgoBlurBackend'),
                ('anonymizer:rtdetr-v2-license-plate', 'transformers',
                 'HFObjectDetectionBackend')):
            AIModel.objects.create(model_key=key, name=key, model_type='vision',
                                   source='anonymizer', composition={'runtime': {'engine': engine}},
                                   capabilities={'task': 'detect', 'classes': ['license_plate']})
            with self.subTest(key=key):
                cls = backend_for_key(key)
                self.assertEqual(expected, getattr(cls, '__name__', None))
