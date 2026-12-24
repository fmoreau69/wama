"""The `detections` document on disk (`common/utils/detections.py`) and the blur that reads it
(`blur_utils.blur_detections`) — born on 2026-10-04 when the anonymizer's detection became a
process of its own (Fabien : « on sépare détection/segmentation et floutage »).

What is held : the document round-trips (sparse, ordered, merged per frame across models) ; a
segmentation mask survives as polygons ; the gaps of a TRACK are interpolated between two known
detections only, within the ceiling, never beyond the last one ; the drawing and the blur touch
the detected zone and nothing else ; a media is re-rendered frame by frame.
"""
import os
import shutil
import tempfile

import cv2
import numpy as np
from unittest import mock

from django.test import SimpleTestCase

from wama.common.tests.helpers import frame_times, media_streams, video_with_sound
from wama.common.utils import detections as dets
from wama.common.utils.blur_utils import blur_detections


def _stripes(size=64):
    image = np.zeros((size, size, 3), dtype=np.uint8)
    image[:, ::4] = 255
    return image


class TheDocumentTest(SimpleTestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_it_round_trips_sparse_ordered_and_merged_per_frame(self):
        doc = dets.new_document(media='video', width=64, height=48, fps=25, frame_count=100,
                                engine='yolo', models=['faces.pt', 'plates.pt'], classes=['face'])
        dets.add(doc, 7, [dets.detection(box=[1.4, 2.6, 30, 40], label='face', conf=0.91234,
                                         track='m0:3')])
        dets.add(doc, 2, [dets.detection(box=[5, 5, 20, 20], label='plate', conf=0.5)])
        dets.add(doc, 7, [dets.detection(box=[40, 4, 60, 20], label='plate', conf=0.7,
                                         track='m1:1')])           # a 2nd model, same frame
        dets.add(doc, 9, [])                                         # an empty frame costs nothing
        path = dets.write(os.path.join(self.folder, 'x', 'doc.json'), doc)
        back = dets.read(path)
        self.assertEqual([2, 7], [f['i'] for f in back['frames']])
        self.assertEqual(3, dets.count(back))
        first = back['frames'][1]['d'][0]
        self.assertEqual(([1, 3, 30, 40], 0.912, 'm0:3'), (first['box'], first['conf'], first['track']))
        self.assertNotIn('_index', back, 'the working index is not written')
        self.assertEqual(('video', 25.0, 100), (back['media'], back['fps'], back['frame_count']))

    def test_a_file_that_is_not_a_document_is_refused(self):
        path = os.path.join(self.folder, 'other.json')
        with open(path, 'w', encoding='utf-8') as out:
            out.write('{"kind": "something else"}')
        with self.assertRaises(ValueError):
            dets.read(path)


class GeometryTest(SimpleTestCase):

    def test_a_mask_survives_as_polygons(self):
        mask = np.zeros((40, 40), dtype=np.uint8)
        cv2.circle(mask, (20, 20), 10, 255, -1)
        polygons = dets.mask_to_polygons(mask)
        self.assertEqual(1, len(polygons))
        back = dets.polygons_to_mask(polygons, (40, 40))
        overlap = np.logical_and(mask > 0, back > 0).sum() / (mask > 0).sum()
        self.assertGreater(overlap, 0.9)
        self.assertEqual([], dets.mask_to_polygons(np.zeros((10, 10))), 'empty mask : nothing')
        x1, y1, x2, y2 = dets.box_of_polygons(polygons)
        self.assertTrue(9 <= x1 <= 11 and 29 <= x2 <= 31 and 9 <= y1 <= 11 and 29 <= y2 <= 31)

    def test_a_thin_piece_is_kept_and_a_crumb_is_not(self):
        """2026-12-04 : a piece one or two pixels wide has a contour without area, and stayed sharp."""
        for shape in ((slice(5, 35), slice(20, 21)), (slice(5, 35), slice(20, 22)), (slice(20, 21), slice(5, 35))):
            mask = np.zeros((40, 40), np.uint8)
            mask[shape] = 1
            with self.subTest(shape=shape):
                self.assertTrue(np.array_equal(mask > 0, dets.polygons_to_mask(dets.mask_to_polygons(mask), mask.shape) > 0))
                moved = dets.mask_to_polygons(mask[2:, 3:], offset=(3, 2))
                self.assertTrue(np.array_equal(mask > 0, dets.polygons_to_mask(moved, mask.shape) > 0), 'read in its box only')
        crumb = np.zeros((40, 40), np.uint8)
        crumb[5:7, 5:7] = 1
        self.assertEqual([], dets.mask_to_polygons(crumb))

    def test_a_segmentation_result_gives_the_contour_of_each_object_in_image_pixels(self):
        """2026-12-18 : the anonymizer and the cam_analyzer read the same brick. The mask is read in the box
        (offset back to image pixels) ; a mask not at the image size (no `retina_masks`) gives None — the
        caller keeps the box."""
        masks = np.zeros((2, 60, 80), np.uint8)
        cv2.rectangle(masks[0], (10, 20), (30, 40), 1, -1)
        cv2.rectangle(masks[1], (50, 5), (70, 15), 1, -1)
        first = dets.result_mask_polygons(masks, 0, [10, 20, 30, 40], (60, 80))
        self.assertEqual([10, 20, 30, 40], dets.box_of_polygons(first))
        second = dets.result_mask_polygons(masks, 1, [50, 5, 70, 15], (60, 80))
        self.assertEqual([50, 5, 70, 15], dets.box_of_polygons(second), 'its own mask, not the first one')
        self.assertIsNone(dets.result_mask_polygons(masks, 0, [10, 20, 30, 40], (120, 160)))
        self.assertIsNone(dets.result_mask_polygons(None, 0, [10, 20, 30, 40], (60, 80)))
        self.assertIsNone(dets.result_mask_polygons(masks, 5, [10, 20, 30, 40], (60, 80)))

    def test_contours_found_again_are_attached_to_the_stored_detections_without_moving_them(self):
        """2026-12-18 : detections stored without their contours receive them from a second pass on the
        same image — same class, best overlap, each contour once ; the stored box stays."""
        stored = [{'box': [0, 0, 10, 10], 'label': 'car'},
                  {'box': [20, 0, 30, 10], 'label': 'car'},
                  {'box': [40, 0, 50, 10], 'label': 'person'},
                  {'type': 'road_mask', 'polygon': [[0, 0], [1, 1], [0, 1]]}]
        square = [[[21, 1], [29, 1], [29, 9], [21, 9]]]
        found = [([21, 1, 29, 9], 'car', square),
                 ([1, 0, 10, 10], 'car', [[[1, 0], [10, 0], [10, 10]]]),
                 ([40, 0, 50, 10], 'car', [[[40, 0], [50, 0], [50, 10]]])]   # wrong class
        attached = dets.attach_polygons(stored, found)
        self.assertEqual(2, len(attached))
        self.assertEqual(square, stored[1]['polygons'])
        self.assertEqual([20, 0, 30, 10], stored[1]['box'], 'the stored box stays')
        self.assertIn('polygons', stored[0])
        self.assertNotIn('polygons', stored[2], 'another class is another object')
        self.assertNotIn('polygons', stored[3])
        self.assertEqual([], dets.attach_polygons([{'box': [0, 0, 10, 10], 'label': 'car'}],
                                                  [([60, 60, 70, 70], 'car', square)]), 'too far : nothing')
        other_keys = [{'bbox': [20, 0, 30, 10], 'class_name': 'car'}]
        self.assertEqual(1, len(dets.attach_polygons(other_keys, found, box_key='bbox', label_key='class_name')),
                         'a storage with its own keys names them')

    def test_a_box_is_brought_back_inside_the_image_or_dropped(self):
        self.assertEqual([0, 0, 30, 20], dets.valid_box([-5, -5, 30, 20], (40, 40)))
        self.assertIsNone(dets.valid_box([10, 10, 12, 30], (40, 40)), 'thinner than 5 px')
        self.assertIsNone(dets.valid_box(None, (40, 40)))


class InterpolationTest(SimpleTestCase):

    def _doc(self, *seen):
        doc = dets.new_document(media='video', width=100, height=100, fps=30)
        for index, box, track in seen:
            dets.add(doc, index, [dets.detection(box=box, label='face', track=track)])
        return doc

    def test_a_gap_of_a_track_is_filled_between_two_known_detections(self):
        doc = self._doc((0, [0, 0, 10, 10], 'm0:1'), (4, [40, 0, 50, 10], 'm0:1'))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        self.assertEqual([0, 1, 2, 3, 4], sorted(frames))
        middle = frames[2][0]
        self.assertEqual(([20, 0, 30, 10], True), (middle['box'], middle['interpolated']))
        self.assertNotIn('interpolated', frames[0][0])

    def test_nothing_is_deduced_beyond_the_setting_or_after_the_last(self):
        doc = self._doc((0, [0, 0, 10, 10], 'm0:1'), (10, [40, 0, 50, 10], 'm0:1'))
        self.assertEqual([0, 10], sorted(dets.by_frame(doc, interpolate=True, max_gap=5)),
                         'a 9-frame gap is above the setting')
        self.assertEqual(list(range(11)), sorted(dets.by_frame(doc, interpolate=True, max_gap=9)))
        self.assertEqual([0, 10], sorted(dets.by_frame(doc)), 'off : only what was seen')

    def test_detections_WITHOUT_a_track_are_linked_by_their_place(self):
        """Card #1026 (2026-10-05) : the tracker gives an id to CONFIRMED objects only — 82
        detections out of 533 had none, and their gaps were never filled."""
        doc = self._doc((20, [0, 0, 10, 10], None), (23, [3, 0, 13, 10], None))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        self.assertEqual([20, 21, 22, 23], sorted(frames))
        self.assertEqual([1, 0, 11, 10], frames[21][0]['box'])

    def test_a_small_fast_object_is_followed_but_a_far_jump_is_not(self):
        """8-px faces moving 6 px per frame no longer overlap after three frames : the allowed
        shift grows with the frames elapsed. A face that appears elsewhere is another face."""
        doc = self._doc((0, [100, 100, 108, 108], None), (3, [119, 95, 127, 103], None),
                        (6, [300, 20, 308, 28], None))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        self.assertEqual([0, 1, 2, 3, 6], sorted(frames))

    def test_the_closest_candidate_is_the_successor(self):
        doc = self._doc((0, [0, 0, 10, 10], None),
                        (2, [30, 0, 40, 10], None), (2, [4, 0, 14, 10], None))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        self.assertEqual([2, 0, 12, 10], frames[1][0]['box'])

    def test_two_tracks_never_mix(self):
        doc = self._doc((0, [0, 0, 10, 10], 'm0:1'), (2, [90, 90, 99, 99], 'm1:1'),
                        (4, [40, 0, 50, 10], 'm0:1'))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        deduced = [d for f in frames.values() for d in f if d.get('interpolated')]
        self.assertTrue(all(d['track'] == 'm0:1' for d in deduced))

    def test_an_object_slowing_down_in_a_gap_keeps_its_arrival_speed_first(self):
        # Arrives at 10 px per frame, leaves at 2 : the curve of the common gap filler (the one
        # of the cam_analyzer's ghosts) slows down along the gap, a straight line would not.
        doc = self._doc((0, [0, 0, 10, 10], None), (1, [10, 0, 20, 10], None),
                        (5, [34, 0, 44, 10], None), (6, [36, 0, 46, 10], None))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        self.assertEqual([[19, 0, 29, 10], [26, 0, 36, 10], [31, 0, 41, 10]],
                         [frames[i][0]['box'] for i in (2, 3, 4)],
                         'straight line : [16…], [22…], [28…]')

    def _moving(self, frame_count=10):
        doc = dets.new_document(media='video', width=100, height=100, fps=30,
                                frame_count=frame_count)
        dets.add(doc, 4, [dets.detection(box=[20, 0, 30, 10], label='face')])
        dets.add(doc, 5, [dets.detection(box=[30, 0, 40, 10], label='face')])
        return doc

    def test_an_object_is_prolonged_before_its_first_and_after_its_last_detection(self):
        frames = dets.by_frame(self._moving(), max_extrapolation=2)
        self.assertEqual({2: [0, 0, 10, 10], 3: [10, 0, 20, 10], 6: [40, 0, 50, 10],
                          7: [50, 0, 60, 10]},
                         {i: f[0]['box'] for i, f in frames.items() if i not in (4, 5)},
                         'at its own speed, backward and forward ; no interpolation asked')
        prolonged = frames[7][0]
        self.assertEqual((True, True), (prolonged['interpolated'], prolonged['extrapolated']),
                         'deduced : the blur brings it back into the image')

    def test_prolonging_stops_at_the_ends_of_the_video_and_zero_means_never(self):
        self.assertEqual({}, dets.by_frame(dets.new_document(media='video', width=9, height=9, fps=5), max_extrapolation=3),
                         'nothing kept : nothing to prolong, the blur does not stop on it')
        frames = dets.by_frame(self._moving(frame_count=7), max_extrapolation=10)
        self.assertEqual([0, 1, 2, 3, 4, 5, 6], sorted(frames))
        self.assertEqual([4, 5], sorted(dets.by_frame(self._moving(), max_extrapolation=0)))

    def test_a_lone_detection_is_held_still_and_a_gap_end_is_not_doubled(self):
        doc = self._doc((3, [40, 40, 50, 50], None))      # length unknown : no bound after
        frames = dets.by_frame(doc, max_extrapolation=1)
        self.assertEqual([[40, 40, 50, 50]] * 2, [frames[2][0]['box'], frames[4][0]['box']])
        # Inside a FILLED gap nothing is prolonged : only the two ends of the object are.
        doc = self._doc((0, [0, 0, 10, 10], None), (4, [12, 0, 22, 10], None))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5, max_extrapolation=1)
        self.assertEqual([1, 1, 1, 1], [len(frames[i]) for i in (1, 2, 3, 5)])

    def test_a_jittery_arrival_is_read_over_several_frames_not_the_last_one(self):
        # The centre moves 10, 5, then 15 px : 10 per frame over the three, 15 on the last link
        # alone — a speed that would make the curve bulge, hence a straight line.
        doc = self._doc((0, [0, 0, 10, 10], None), (1, [10, 0, 20, 10], None),
                        (2, [15, 0, 25, 10], None), (3, [30, 0, 40, 10], None),
                        (7, [54, 0, 64, 10], None), (8, [56, 0, 66, 10], None))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        self.assertEqual([39, 0, 49, 10], frames[4][0]['box'], 'last link only : [36…]')

    def test_the_setting_is_the_limit_with_no_hidden_ceiling(self):
        """Until 2026-10-05 the setting was capped at half a second without a word : 50 frames
        meant 7 at 15 frames per second (card #1026)."""
        self.assertEqual(50, dets.max_gap_for(15, 50))
        self.assertEqual(0, dets.max_gap_for(30, None))


class SegmentedShapesOverGapsTest(SimpleTestCase):
    """Card #1034 (SAM3, 2026-10-05) : no track, flickering objects — the gaps linked two
    different plates up to 26 sizes apart, and every deduced detection was a RECTANGLE."""

    def _doc(self, *seen):
        doc = dets.new_document(media='video', width=400, height=100, fps=25)
        for index, box, polygons in seen:
            dets.add(doc, index, [dets.detection(box=box, label='plate', polygons=polygons)])
        return doc

    def test_a_deduced_detection_keeps_the_shape_of_the_nearest_seen_one(self):
        # 3 px per frame : the shape moves with the box, taken from the NEAREST seen frame.
        triangle = [[[0, 0], [10, 0], [5, 10]]]
        moved = [[[12, 0], [22, 0], [17, 10]]]
        doc = self._doc((0, [0, 0, 10, 10], triangle), (4, [12, 0, 22, 10], moved))
        frames = dets.by_frame(doc, interpolate=True, max_gap=5, max_extrapolation=1)
        self.assertEqual([[[3, 0], [13, 0], [8, 10]]], frames[1][0]['polygons'], 'from frame 0')
        self.assertEqual([[[9, 0], [19, 0], [14, 10]]], frames[3][0]['polygons'], 'from frame 4')
        self.assertEqual([[[15, 0], [25, 0], [20, 10]]], frames[5][0]['polygons'],
                         'prolonged : the shape too')

    def test_an_object_that_vanishes_is_not_linked_to_another_one_far_away(self):
        # 20 frames later : the old tolerance (one size per missing frame) accepted 20.5 sizes.
        doc = self._doc((0, [0, 0, 10, 10], None), (1, [0, 0, 10, 10], None),
                        (21, [170, 0, 180, 10], None))
        frames = dets.by_frame(doc, interpolate=True, max_gap=25)
        self.assertEqual([0, 1, 21], sorted(frames), 'a plate 17 sizes away is another plate')

    def test_two_sizes_far_apart_are_not_the_same_object(self):
        doc = self._doc((0, [0, 0, 10, 10], None), (2, [2, 0, 32, 30], None))
        self.assertEqual([0, 2], sorted(dets.by_frame(doc, interpolate=True, max_gap=5)))


class BlurShapeTest(SimpleTestCase):
    """The blur of SEGMENTED detections (`blur_shapes`, 2026-10-05) : the whole image was blurred
    for each detection, and the finishes were ignored on a shape."""

    SQUARE = [[[20, 20], [40, 20], [40, 40], [20, 40]]]

    def _blur(self, shapes=None, **finish):
        from wama.common.utils.blur_utils import blur_shapes
        return blur_shapes(_stripes(), shapes or [self.SQUARE], blur_ratio=9, **finish)

    def test_two_neighbour_shapes_are_blurred_at_once_not_one_over_the_other(self):
        left = [[[4, 4], [20, 4], [20, 20], [4, 20]]]
        right = [[[24, 4], [40, 4], [40, 20], [24, 20]]]
        image = _stripes()
        mask = dets.polygons_to_mask(left + right, image.shape) > 0
        out = self._blur([left, right])
        self.assertTrue((out[mask] == cv2.GaussianBlur(image, (9, 9), 0)[mask]).all(),
                        'both exactly as one blur of the image — no cascade')

    def test_without_finishes_it_is_the_whole_image_blur_inside_the_shape(self):
        image = _stripes()
        mask = dets.polygons_to_mask(self.SQUARE, image.shape) > 0
        expected = image.copy()
        expected[mask] = cv2.GaussianBlur(image, (9, 9), 0)[mask]
        self.assertTrue((self._blur() == expected).all(), 'cropped = whole image, to the pixel')

    def test_enlargement_and_edges_widen_the_blurred_zone(self):
        untouched = _stripes()
        plain = (self._blur() != untouched).any(axis=2)
        for finish in ({'roi_enlargement': 2.0}, {'rounded_edges': 4}):
            wider = (self._blur(**finish) != untouched).any(axis=2)
            self.assertGreater(wider.sum(), plain.sum(), finish)
            self.assertTrue(wider[plain].all(), f'{finish} : never less than the shape')

    def test_a_reduction_narrows_the_blurred_zone_of_a_shape_and_of_a_box(self):
        """2026-10-06 (Fabien) : l'agrandissement RÉDUIT aussi (0,75–1,25)."""
        from wama.common.utils.blur_utils import blur_detection
        untouched = _stripes()
        plain = (self._blur() != untouched).any(axis=2).sum()
        narrow = (self._blur(roi_enlargement=0.75) != untouched).any(axis=2).sum()
        self.assertLess(narrow, plain, 'a shape')
        box = [20, 20, 40, 40]
        whole = (blur_detection(_stripes(), box, 'plate', 9, 0, 0, 1.0) != untouched).any(axis=2).sum()
        less = (blur_detection(_stripes(), box, 'plate', 9, 0, 0, 0.75) != untouched).any(axis=2).sum()
        self.assertLess(less, whole, 'a box')

    def test_a_shape_is_enlarged_like_a_box_around_its_centre_even_at_the_edge(self):
        """2026-10-06 (revérification « rien réinventé ») : la forme s'agrandit par le geste du
        rectangle (`Bounds.scale`), NON borné à l'image — la forme garde ses proportions, ce qui
        déborde de l'image n'est simplement pas dessiné."""
        from wama.common.utils.bounds import Bounds
        scaled = Bounds(0, 20, 20, 40).scale(None, 4.0)
        self.assertEqual((-10, 10, 30, 50), (scaled.x_min, scaled.y_min, scaled.x_max, scaled.y_max))
        edge = [[[0, 20], [20, 20], [20, 40], [0, 40]]]
        untouched = _stripes()
        wide = (self._blur([edge], roi_enlargement=4.0) != untouched).any(axis=2)
        columns, rows = np.where(wide.any(axis=0))[0], np.where(wide.any(axis=1))[0]
        self.assertEqual((0, 30), (columns.min(), columns.max()), 'twice as wide, from its centre')
        self.assertEqual((10, 50), (rows.min(), rows.max()), 'twice as tall, from its centre')

    def test_the_progressive_blur_fades_outward_and_keeps_the_shape_fully_blurred(self):
        image = _stripes()
        mask = dets.polygons_to_mask(self.SQUARE, image.shape) > 0
        soft = self._blur(progressive_blur=9)
        self.assertTrue((soft[mask] == cv2.GaussianBlur(image, (9, 9), 0)[mask]).all(),
                        'the shape itself : fully blurred')
        outside = (soft != image).any(axis=2) & ~mask
        self.assertTrue(outside.any(), 'the fade spreads outside the shape')


class BlurInsideTest(SimpleTestCase):
    """The blur whose finishes stay INSIDE the zone (`blur_box_inside`, 2026-10-29) : strength
    relative to the object, the detected box always fully blurred, the rounding and the fade living
    in the margin that the enlargement makes — nothing outside the zone."""

    BOX = [24, 24, 40, 40]

    def _blur(self, image=None, box=None, **finish):
        from wama.common.utils.blur_utils import blur_box_inside
        options = dict(intensity=50, rounded_edges=0, progressive_blur=100, roi_enlargement=1.44)
        options.update(finish)
        return blur_box_inside(_stripes() if image is None else image, box or self.BOX, **options)

    def test_nothing_changes_outside_the_zone(self):
        untouched = _stripes()
        changed = (self._blur() != untouched).any(axis=2)
        rows, columns = np.where(changed.any(axis=1))[0], np.where(changed.any(axis=0))[0]
        # ×1,44 en aire = +10 % du côté par bord : 1,6 px autour d'une boîte de 16
        self.assertGreaterEqual(rows.min(), 22)
        self.assertLessEqual(rows.max(), 41)
        self.assertGreaterEqual(columns.min(), 22)
        self.assertLessEqual(columns.max(), 41)

    def test_the_detected_box_is_fully_blurred_even_with_round_corners_and_no_margin(self):
        image = _stripes()
        for finish in ({}, {'rounded_edges': 6, 'roi_enlargement': 1.0}):
            out = self._blur(**finish)
            box = out[24:40, 24:40, 0].astype(float)
            self.assertLess(float(np.std(box)), 0.25 * float(np.std(image[24:40, 24:40, 0])), finish)

    def test_the_strength_follows_the_object_not_the_image(self):
        """Même objet à deux résolutions : le même flou relatif — le noyau fixe en pixels rasait
        la petite version en aplat et laissait la grande trop nette."""
        def residual(scale):
            image = np.zeros((128 * scale, 128 * scale, 3), np.uint8)
            for start in range(0, 128 * scale, 16 * scale):
                image[:, start:start + 8 * scale] = 255
            box = [32 * scale, 32 * scale, 96 * scale, 96 * scale]
            before = float(np.std(image[box[1]:box[3], box[0]:box[2], 0]))
            out = self._blur(image.copy(), box, intensity=5)     # floute EN PLACE
            return float(np.std(out[box[1]:box[3], box[0]:box[2], 0])) / before
        # mesuré : 0,409 aux deux échelles ; un flou fixe de 2 px rendrait 0,67 et 0,90
        self.assertAlmostEqual(residual(1), residual(3), delta=0.05)

    def test_the_fade_softens_the_margin_and_a_zero_fade_leaves_a_hard_edge(self):
        image = _stripes()
        soft = self._blur(progressive_blur=100, roi_enlargement=2.0)
        hard = self._blur(progressive_blur=0, roi_enlargement=2.0)
        margin = (slice(19, 23), slice(26, 38))     # la marge au-dessus de la boîte
        self.assertLess(float(np.abs(soft[margin].astype(float) - image[margin]).mean()),
                        float(np.abs(hard[margin].astype(float) - image[margin]).mean()))

    def test_every_class_gets_the_same_finishes(self):
        from wama.common.utils.blur_utils import blur_detections_inside
        options = dict(intensity=50, rounded_edges=3, progressive_blur=100, roi_enlargement=1.44)
        face = blur_detections_inside(_stripes(), [dets.detection(box=self.BOX, label='face')], **options)
        plate = blur_detections_inside(_stripes(), [dets.detection(box=self.BOX, label='license_plate')],
                                       **options)
        self.assertTrue((face == plate).all())


class DrawAndBlurTest(SimpleTestCase):

    def test_the_blur_follows_the_contour_when_there_is_one(self):
        square = [[[16, 16], [48, 16], [48, 48], [16, 48]]]
        boxed = blur_detections(_stripes(), [dets.detection(box=[0, 0, 64, 64], label='face')],
                                blur_ratio=15, progressive_blur=0)
        shaped = blur_detections(_stripes(), [dets.detection(box=[0, 0, 64, 64], label='face',
                                                             polygons=square)],
                                 blur_ratio=15, progressive_blur=0)
        original = _stripes()
        self.assertFalse((boxed[2:6, 2:6] == original[2:6, 2:6]).all(), 'the box blurs everything')
        self.assertTrue((shaped[2:6, 2:6] == original[2:6, 2:6]).all(), 'the contour does not')
        self.assertFalse((shaped[28:36, 28:36] == original[28:36, 28:36]).all())

    def test_a_mode_covers_the_zone_and_the_inversion_everything_but_it(self):
        """2026-11-25 (`ROADMAP §17quater` C) : pixelate, plain mask, and the inversion — all
        but the selection, the same zone ; an image without object is covered whole."""
        plate = [dets.detection(box=[8, 8, 40, 40], label='plate')]
        original = _stripes()
        inside, outside = (slice(10, 38), slice(10, 38)), (slice(48, 60), slice(48, 60))
        finish = dict(blur_ratio=15, rounded_edges=0, progressive_blur=0)
        masked = blur_detections(_stripes(), plate, mode='mask', **finish)
        self.assertTrue((masked[inside] == 0).all(), 'a plain black mask')
        self.assertTrue((masked[outside] == original[outside]).all(), 'nothing else')
        pixels = blur_detections(_stripes(), plate, mode='pixelate', **finish)
        self.assertEqual(1, len(np.unique(pixels[8:16, 8:16].reshape(-1, 3), axis=0)),
                         'one block of 32 // (15 // 2) = 4 per side : 8 px, one colour')
        self.assertFalse((pixels[inside] == original[inside]).all())
        inverted = blur_detections(_stripes(), plate, mode='mask', invert=True, **finish)
        self.assertTrue((inverted[inside] == original[inside]).all(), 'the selection stays sharp')
        self.assertTrue((inverted[outside] == 0).all(), 'everything else is covered')
        self.assertTrue((blur_detections(_stripes(), [], mode='mask', invert=True, **finish) == 0)
                        .all(), 'no object : the whole image')

    def test_the_pieces_of_an_enlarged_shape_stay_covered(self):
        """Enlarged from the centre of their common box, two pieces move apart from themselves."""
        pieces = [[[10, 5], [40, 5], [40, 12], [10, 12]], [[10, 50], [40, 50], [40, 57], [10, 57]]]
        out = blur_detections(_stripes(), [dets.detection(box=[10, 5, 40, 57], label='person', polygons=pieces)],
                              blur_ratio=15, rounded_edges=0, roi_enlargement=1.6, mode='mask')
        self.assertTrue((out[dets.polygons_to_mask(pieces, out.shape) > 0] == 0).all())

    def test_inverted_what_was_left_out_is_covered_again_over_what_stays_sharp(self):
        """2026-12-04, a fresh reader : giving back the box of a kept person gave back the unticked face it holds."""
        one = lambda box, label, **more: {**dets.detection(box=box, label=label), **more}         # noqa: E731
        person, face, next_to = [10, 4, 50, 60], [20, 8, 34, 22], [40, 4, 62, 60]
        centre = lambda box: ((box[1] + box[3]) // 2, (box[0] + box[2]) // 2)                     # noqa: E731
        around, whole, by_hand = ({'left_out': kind} for kind in ('around', 'whole', 'by_hand'))
        red, blue = ({'attrs': {'color': c, 'color_sure': True}} for c in ('red', 'blue'))
        twin, half = [11, 5, 50, 60], [10, 14, 50, 72]                                # IoU 0.95, then 0.68
        everything = [0, 0, 63, 63]
        cases = [     # name, detections, where it must be sharp, where it must be covered
            ('an unticked face in a kept person', [one(person, 'person'), one(face, 'face', **around)], [(50, 20)], [centre(face)]),
            ('the kept face of an unticked person', [one(person, 'person', **around), one(face, 'face')], [centre(face)], [(50, 20)]),
            ('a neighbour that overlaps', [one(person, 'person'), one(next_to, 'person', **around)], [(30, 20)], [(30, 45)]),
            ('the same one, seen twice', [one(person, 'person'), one(twin, 'person', **around)], [(30, 30)], []),
            ('…at another scale', [one(person, 'person'), one(half, 'person', **around)], [(30, 30)], []),
            ('…two tracks : two people', [one(person, 'person', track=1), one(half, 'person', track=2, **around)], [], [(30, 30)]),
            ('…two colours : two people', [one(person, 'person', **red), one(half, 'person', **blue, **around)], [], [(30, 30)]),
            ('an excepted child around it', [one(face, 'person'), one(person, 'child', **whole)], [], [centre(face), (50, 20)]),
            ('two classes of one object', [one(person, 'car'), one([8, 2, 52, 62], 'truck', **around)], [], [(30, 30)]),
            ('…whichever is larger', [one(person, 'car'), one([12, 6, 48, 58], 'truck', **around)], [], [(30, 30)]),
            ('something unticked behind it all', [one(person, 'car'), one([12, 24, 40, 58], 'walker', **around), one([18, 26, 28, 34], 'face'),
                                                 one(everything, 'bus', **around)], [(10, 20), (30, 23)], [(50, 30), (62, 62)]),
            ('a zone set by hand', [one(person, 'person', manual=True), one(face, 'face', **around)], [centre(face)], []),
            ('…a face taken out of it', [one(person, 'person', manual=True), one(face, 'face', **by_hand)], [(50, 20)], [centre(face)]),
            ('…the smaller zone it replaces', [one(person, 'person', manual=True), one(face, 'person', **by_hand)], [centre(face)], []),
        ]
        for name, found, sharp, covered in cases:
            out = blur_detections(_stripes() + 1, found, blur_ratio=15, rounded_edges=0, mode='mask', invert=True)
            with self.subTest(case=name):
                self.assertEqual([], [p for p in sharp if not (out[p] == (_stripes() + 1)[p]).all()])
                self.assertEqual([], [p for p in covered if (out[p] != 0).any()])

    def test_inverted_the_fade_of_what_is_left_out_hides_too_and_nothing_stains_the_next_zone(self):
        finish = dict(blur_ratio=15, rounded_edges=0, progressive_blur=21, mode='mask', invert=True)
        white = np.full((90, 90, 3), 255, np.uint8)
        kept = dets.detection(box=[5, 5, 85, 85], label='car')
        out = blur_detections(white.copy(), [kept, {**dets.detection(box=[25, 25, 65, 65], label='face'), 'left_out': 'around'}], **finish)
        fade = out[45, 25:45, 0].astype(int)
        self.assertTrue((np.diff(fade) <= 0).all() and len(set(fade)) > 5, f'a fade, not an edge : {fade}')
        # Boxes beyond the image are drawn shifted : what they left on the canvas showed the next zone where it is not.
        finish.update(rounded_edges=30, roi_enlargement=0.5)
        zones = [dets.detection(box=[60, 10, 80, 30], label='car'), dets.detection(box=[5, 60, 20, 80], label='car')]
        alone = np.zeros_like(white)
        for zone in zones:
            blur_detections(alone, [zone], **{**finish, 'mode': white, 'invert': False})
        beyond = {**dets.detection(box=[130, 12, 230, 40], label='face'), 'left_out': 'around'}
        out = blur_detections(white.copy(), [zones[0], beyond, zones[1]], **finish)
        self.assertFalse((out.astype(int) > alone.astype(int) + 3).any())

    def test_inverted_what_was_left_out_is_followed_through_its_gaps(self):
        """The person is kept on 20 images ; the face she holds, unticked, is seen on some and deduced between."""
        doc = dets.new_document(media='video', width=100, height=100, fps=25)
        for index in range(20):
            seen = [dets.detection(box=[0, 0, 50, 90], label='person', track=1)]
            if index in (2, 3, 4, 9, 10):
                seen.append(dets.detection(box=[10, 5, 25, 20], label='face', track=2))
            dets.add(doc, index, seen + [dets.detection(box=[90, 90, 99, 99], label='face', track=3)])
        kept, fill = dets.without_labels(doc, ['face']), dict(interpolate=True, max_gap=10, max_extrapolation=1)
        frames = dets.left_out_over(dets.by_frame(kept, **fill, sharp_from=doc), doc, {}, **fill)
        covers = {i: [d['label'] for d in found if d.get('left_out')] for i, found in frames.items()}
        self.assertEqual([i for i in range(1, 12)], [i for i, found in sorted(covers.items()) if found],
                         'seen, between, and one image on each side ; the far one touches nothing')
        by_hand = dets.apply_corrections(doc, {'removed': [{'i': 3, 'box': [0, 0, 50, 90]}]})
        self.assertEqual({3: ['person']}, {i: [d['label'] for d in found]
                                           for i, found in dets.taken_out_by_hand(doc, by_hand).items() if found})
        self.assertEqual({}, dets.taken_out_by_hand(doc, doc))
        # « The face of the red person » : a person is read to link, she was never left out.
        plan = [{'concept': 'person', 'owner': True, 'by': ['k']}, {'concept': 'face', 'by': ['k'], 'of': {'concept': 'person'}}]
        faces = dets.without_labels(doc, ['person'])
        frames = dets.left_out_over(dets.by_frame(faces, **fill, sharp_from=doc), doc, {}, plan=plan, **fill)
        self.assertEqual([], [d for found in frames.values() for d in found if d.get('left_out')])

    def test_a_deduced_box_outside_the_image_is_skipped(self):
        out = blur_detections(_stripes(), [{'box': [200, 200, 300, 300], 'label': 'face',
                                            'interpolated': True}], blur_ratio=15)
        self.assertTrue((out == _stripes()).all())


class RewriteMediaTest(SimpleTestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_an_image_is_painted_with_its_detections_and_said_to_the_preview(self):
        source = os.path.join(self.folder, 'in.png')
        cv2.imwrite(source, _stripes())
        seen = []
        frames = {0: [dets.detection(box=[8, 8, 40, 40], label='face')]}
        written = dets.rewrite_media(
            source, frames, lambda image, found: blur_detections(image, found, blur_ratio=15),
            os.path.join(self.folder, 'out', 'in_blurred.png'),
            on_frame=lambda i, original, painted, found: seen.append((i, len(found))))
        self.assertTrue(written.endswith('in_blurred.png'))
        out = cv2.imread(written)
        self.assertFalse((out[16:32, 16:32] == _stripes()[16:32, 16:32]).all())
        self.assertTrue((out[50:, 50:] == _stripes()[50:, 50:]).all())
        self.assertEqual([(0, 1)], seen)

    def test_an_image_without_detection_is_written_as_is(self):
        source = os.path.join(self.folder, 'in.png')
        cv2.imwrite(source, _stripes())
        painted = []
        written = dets.rewrite_media(source, {}, lambda image, found: painted.append(1) or image,
                                    os.path.join(self.folder, 'same.png'))
        self.assertEqual([], painted, 'no detection : no paint')
        self.assertTrue((cv2.imread(written) == _stripes()).all())

    def test_an_indexed_paint_receives_frame_zero_for_an_image(self):
        """2026-12-06 (`setting_tracks`) : `indexed=True` hands the frame index to the paint, so a
        setting that varies in time is read at its instant — an image is its frame 0."""
        source = os.path.join(self.folder, 'in.png')
        cv2.imwrite(source, _stripes())
        seen = []
        dets.rewrite_media(source, {0: [dets.detection(box=[8, 8, 40, 40], label='face')]},
                           lambda image, found, index: seen.append(index) or image,
                           os.path.join(self.folder, 'indexed.png'), indexed=True)
        self.assertEqual([0], seen)

    def test_an_unreadable_image_says_so(self):
        source = os.path.join(self.folder, 'broken.png')
        with open(source, 'wb') as out:
            out.write(b'not an image')
        with self.assertRaises(RuntimeError):
            dets.rewrite_media(source, {}, lambda image, found: image,
                              os.path.join(self.folder, 'x.png'))


class RewriteVideoTest(SimpleTestCase):
    """A VIDEO is re-written frame by frame, in ONE encoding into the container of the output
    path (2026-10-28 — it was an MJPEG intermediate, then H.264 into a forced `.mp4`) — only the
    frames that carry detections are painted."""

    def setUp(self):
        import shutil as _shutil
        if not _shutil.which('ffmpeg'):
            self.skipTest('ffmpeg absent')
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.source = os.path.join(self.folder, 'clip.mp4')
        writer = cv2.VideoWriter(self.source, cv2.VideoWriter_fourcc(*'mp4v'), 10, (64, 64))
        for _ in range(10):
            writer.write(_stripes())
        writer.release()

    def test_each_frame_is_painted_with_ITS_detections_in_the_container_asked(self):
        painted, seen = [], []
        frames = {3: [dets.detection(box=[8, 8, 40, 40], label='face')]}

        def paint(image, found):
            painted.append(len(found))
            return blur_detections(image, found, blur_ratio=15)

        written = dets.rewrite_media(
            self.source, frames, paint, os.path.join(self.folder, 'out', 'clip_blurred.mp4'),
            on_frame=lambda i, original, out, found: seen.append(i),
            progress=lambda done, total: None)
        self.assertTrue(written.endswith('clip_blurred.mp4') and os.path.isfile(written))
        self.assertEqual([1], painted, 'only frame 3 carries a detection')
        self.assertEqual(list(range(10)), seen)
        self.assertEqual(['clip_blurred.mp4'], os.listdir(os.path.join(self.folder, 'out')),
                         'no intermediate left behind')
        capture = cv2.VideoCapture(written)
        self.assertEqual(10, int(capture.get(cv2.CAP_PROP_FRAME_COUNT)))
        capture.release()

    def test_an_indexed_paint_receives_the_index_of_each_painted_frame(self):
        """2026-12-06 (`setting_tracks`) : the frame index, at its rank in the source."""
        seen = []
        dets.rewrite_media(self.source, {3: [dets.detection(box=[8, 8, 40, 40], label='face')],
                                         7: [dets.detection(box=[8, 8, 40, 40], label='face')]},
                           lambda image, found, index: seen.append(index) or image,
                           os.path.join(self.folder, 'indexed.mp4'), indexed=True)
        self.assertEqual([3, 7], seen)

    def test_a_container_outside_the_table_comes_out_as_mp4(self):
        written = dets.rewrite_media(self.source, {}, lambda image, found: image,
                                     os.path.join(self.folder, 'clip_blurred.flv'))
        self.assertTrue(written.endswith('clip_blurred.mp4') and os.path.isfile(written))


class RewriteVideoKeepsItsSoundTest(SimpleTestCase):
    """The blurred video keeps the ORIGINAL format and its sound IN PHASE (2026-10-28, Fabien :
    « un fichier vidéo avec un audio doit bien être rendu avec son audio en sortie sans désynchro »).
    Real ffmpeg, real streams : the container of the deposited file, its audio stream COPIED (no
    re-encoding), and an audio as long as the video — a variable frame rate included, which the
    nominal rate read by OpenCV used to stretch or shrink."""

    def setUp(self):
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        self.ffmpeg = get_ffmpeg_exe()
        if not self.ffmpeg:
            self.skipTest('ffmpeg absent')
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def _source(self, name, audio_codec, video_filter=None):
        return video_with_sound(self.folder, name, audio_codec, video_filter)

    _streams = staticmethod(media_streams)

    def _rewrite(self, source, name):
        return dets.rewrite_media(source, {5: [dets.detection(box=[4, 4, 30, 30], label='face')]},
                                  lambda image, found: blur_detections(image, found, blur_ratio=9),
                                  os.path.join(self.folder, 'out', name))

    def _assert_in_phase(self, source, written):
        _, before = self._streams(source)
        _, after = self._streams(written)
        self.assertAlmostEqual(float(before['video']['duration']),
                               float(after['video']['duration']), delta=0.12)
        self.assertAlmostEqual(float(after['video']['duration']),
                               float(after['audio']['duration']), delta=0.12,
                               msg='the sound lasts as long as the picture')

    def test_an_mp4_stays_an_mp4_and_its_aac_audio_is_copied(self):
        source = self._source('talk.mp4', 'aac')
        written = self._rewrite(source, 'talk_blurred.mp4')
        container, streams = self._streams(written)
        self.assertIn('mp4', container)
        self.assertEqual('aac', streams['audio']['codec_name'])
        self._assert_in_phase(source, written)

    def test_a_matroska_keeps_its_container_and_its_opus_audio(self):
        source = self._source('talk.mkv', 'libopus')
        written = self._rewrite(source, 'talk_blurred.mkv')
        container, streams = self._streams(written)
        self.assertIn('matroska', container)
        self.assertEqual('opus', streams['audio']['codec_name'])
        self._assert_in_phase(source, written)

    _frame_times = staticmethod(frame_times)

    def test_a_variable_frame_rate_keeps_EVERY_frame_at_its_time(self):
        """Measured 2026-10-28 : on a variable-rate MATROSKA, OpenCV and `avg_frame_rate` both say
        20 frames/s for 45 frames in 3 s — rewritten at a constant rate, the video lasted 2.25 s
        for 3 s of sound ; an AVERAGE rate fixes the end, not the middle. Each frame is now
        written at ITS time (Fabien : « le son ne doit pas être étiré ») — compared frame by frame."""
        # 3 s of picture and sound : 20 frames/s for 1.5 s, then every other frame (10 frames/s).
        source = self._source('phone.mkv', 'libopus',
                              video_filter="select='lt(n\\,30)+not(mod(n\\,2))'")
        before = self._frame_times(source)
        self.assertEqual(45, len(before))
        capture = cv2.VideoCapture(source)
        nominal = capture.get(cv2.CAP_PROP_FPS)
        capture.release()
        # Counter-proof : a constant rate — the one OpenCV reads — misplaces the middle frames.
        self.assertGreater(max(abs(t - (before[0] + i / nominal)) for i, t in enumerate(before)),
                           0.4, 'the fixture must defeat a constant rate')
        written = self._rewrite(source, 'phone_blurred.mkv')
        after = self._frame_times(written)
        self.assertEqual(len(before), len(after))
        self.assertLess(max(abs(a - b) for a, b in zip(before, after)), 0.002,
                        'every frame at its original time')
        self._assert_in_phase(source, written)

    def test_the_frames_of_an_mp4_keep_their_times_and_the_audio_its_start(self):
        source = self._source('cfr.mp4', 'aac')
        written = self._rewrite(source, 'cfr_blurred.mp4')
        before, after = self._frame_times(source), self._frame_times(written)
        self.assertEqual(len(before), len(after))
        self.assertLess(max(abs(a - b) for a, b in zip(before, after)), 0.002)

    def test_an_audio_the_container_cannot_hold_is_encoded_at_its_own_times(self):
        """A `.mov` carries PCM audio ; rewritten into `.mp4` (a caller asking another container),
        PCM is not accepted as is : it is ENCODED (AAC), never stretched — its length is kept."""
        source = self._source('studio.mov', 'pcm_s16le')
        written = self._rewrite(source, 'studio_blurred.mp4')
        _, before = self._streams(source)
        _, after = self._streams(written)
        self.assertEqual('aac', after['audio']['codec_name'])
        self.assertAlmostEqual(float(before['audio']['duration']),
                               float(after['audio']['duration']), delta=0.05)
        self._assert_in_phase(source, written)

    def test_an_avi_is_written_with_the_mpeg4_codec_of_its_family(self):
        source = self._source('old.avi', 'libmp3lame')
        written = self._rewrite(source, 'old_blurred.avi')
        container, streams = self._streams(written)
        self.assertIn('avi', container)
        self.assertEqual('mpeg4', streams['video']['codec_name'])
        self.assertEqual('mp3', streams['audio']['codec_name'], 'its mp3 audio copied')

    def test_a_video_without_sound_stays_silent_and_does_not_fail(self):
        from wama.common.utils.ffmpeg_utils import test_pattern_video
        path = test_pattern_video(os.path.join(self.folder, 'mute.mp4'), seconds=1)
        written = self._rewrite(path, 'mute_blurred.mp4')
        self.assertNotIn('audio', self._streams(written)[1])


class CorrectionsTest(SimpleTestCase):
    """Human corrections live APART from the detector's document (2026-10-10) and are re-applied
    at every blur : a removal takes the detection it overlaps, even moved a few pixels by a new
    detection run ; an addition enters as manual ; the detector's document is left untouched."""

    def _doc(self):
        doc = dets.new_document(media='image', width=100, height=100)
        dets.add(doc, 0, [dets.detection(box=[10, 10, 30, 30], label='face', conf=0.9),
                          dets.detection(box=[60, 60, 80, 80], label='face', conf=0.4)])
        return doc

    def test_a_removal_survives_a_box_moved_by_a_new_detection(self):
        doc = self._doc()
        fixed = dets.apply_corrections(doc, {'removed': [{'i': 0, 'box': [62, 61, 81, 82]}]})
        self.assertEqual([[10, 10, 30, 30]], [d['box'] for d in fixed['frames'][0]['d']])
        self.assertEqual(2, len(doc['frames'][0]['d']), "the detector's document is untouched")

    def test_an_addition_enters_as_manual_and_a_neighbour_is_not_removed(self):
        fixed = dets.apply_corrections(self._doc(), {
            'added': [{'i': 0, 'box': [40, 5, 50, 15], 'label': 'face'}],
            'removed': [{'i': 0, 'box': [0, 0, 12, 12]}]})       # barely touches the first face
        boxes = {tuple(d['box']): d.get('manual', False) for d in fixed['frames'][0]['d']}
        self.assertEqual({(10, 10, 30, 30): False, (60, 60, 80, 80): False,
                          (40, 5, 50, 15): True}, boxes)
        self.assertEqual({'added': 1, 'removed': 1}, fixed['corrected'])

    def test_no_correction_returns_the_document_itself(self):
        doc = self._doc()
        self.assertIs(doc, dets.apply_corrections(doc, {}))

    def _two_objects(self):
        """A face crossing the frame (tracked, then lost for two frames and tracked anew) beside a
        plate that never moves and carries no track."""
        doc = dets.new_document(media='video', width=400, height=200, fps=25, frame_count=12)
        for i in (0, 1, 2, 5, 6):
            dets.add(doc, i, [dets.detection(box=[10 + 8 * i, 20, 50 + 8 * i, 60], label='face',
                                             track='m0:1' if i < 3 else 'm0:7')])
        for i in range(7):
            dets.add(doc, i, [dets.detection(box=[300, 150, 360, 170], label='plate')])
        return doc

    def test_the_chain_of_an_object_is_the_one_the_interpolation_links(self):
        """2026-11-15 (correcting a video : a gesture on an object holds for the whole sequence) :
        `object_chain` walks the links the interpolation reads — a track, else a plausible place —,
        and crosses at most `max_gap` missing frames."""
        doc = self._two_objects()
        whole = dets.object_chain(doc, 1, [18, 20, 58, 60], max_gap=5)
        self.assertEqual([0, 1, 2, 5, 6], [e['i'] for e in whole], 'the gap is crossed, both ways')
        self.assertEqual({'face'}, {e['label'] for e in whole})
        self.assertEqual([0, 1, 2], [e['i'] for e in dets.object_chain(doc, 1, [18, 20, 58, 60])],
                         'no gap allowed : the object stops where it is lost')
        self.assertEqual(list(range(7)),
                         [e['i'] for e in dets.object_chain(doc, 6, [301, 151, 361, 171], max_gap=5)],
                         'designated by a box moved a few pixels, from its last frame')
        self.assertEqual([], dets.object_chain(doc, 3, [34, 20, 74, 60], max_gap=5),
                         'nothing detected there on that frame')
        self.assertEqual([], dets.object_chain(doc, 1, [200, 20, 240, 60], max_gap=5))

    def test_removing_the_chain_takes_the_object_and_leaves_no_hole_to_fill(self):
        """A removal per frame of the chain : the corrected document has lost the object on every
        frame, so the blur has nothing left of it to interpolate — and the other object is whole."""
        doc = self._two_objects()
        chain = dets.object_chain(doc, 0, [10, 20, 50, 60], max_gap=5)
        fixed = dets.apply_corrections(doc, {'removed': [{'i': e['i'], 'box': e['box']} for e in chain]})
        frames = dets.by_frame(fixed, interpolate=True, max_gap=5)
        self.assertEqual({'plate'}, {d['label'] for found in frames.values() for d in found})
        self.assertEqual(list(range(7)), sorted(frames))

    def test_the_links_of_the_interpolation_did_not_move(self):
        """`_links` was taken out of `by_frame` for the chain : same links, same deduced frames."""
        doc = self._two_objects()
        frames = dets.by_frame(doc, interpolate=True, max_gap=5)
        deduced = {i: [d['label'] for d in found if d.get('interpolated')] for i, found in frames.items()}
        self.assertEqual({3: ['face'], 4: ['face']}, {i: v for i, v in deduced.items() if v})

    def test_a_video_counts_its_objects_not_its_boxes(self):
        """2026-11-19 (the card says what was FOUND) : a face seen on five frames and a plate on
        seven are two objects — the links of the interpolation, a one-second gap crossed by
        default ; an image counts its detections."""
        doc = self._two_objects()
        self.assertEqual({'face': 1, 'license plate': 1}, dets.objects_by_label(doc))
        self.assertEqual({'face': 2, 'license plate': 1}, dets.objects_by_label(doc, window=0),
                         'a gap that is not crossed opens a second object')
        self.assertEqual({'face': 2}, dets.objects_by_label(self._doc()))
        self.assertEqual(['face', 'license plate'], dets.labels(doc))

    def test_skipped_labels_leave_the_other_objects_and_the_document_whole(self):
        """« Ce qu'on floute » : the unchecked labels stay clear, every other detection is kept,
        a frame left empty disappears, and the detector's document is untouched."""
        doc = self._two_objects()
        kept = dets.without_labels(doc, ['face'])
        self.assertEqual({'plate'}, {d['label'] for f in kept['frames'] for d in f['d']})
        self.assertEqual(list(range(7)), sorted(f['i'] for f in kept['frames']))
        self.assertEqual({'face', 'plate'}, {d['label'] for f in doc['frames'] for d in f['d']})
        self.assertIs(doc, dets.without_labels(doc, []), 'nothing skipped : the document itself')
        self.assertEqual([], dets.without_labels(doc, ['face', 'plate'])['frames'])

    def test_a_class_name_and_a_prompt_concept_are_one_label(self):
        """2026-11-24 (A.1) : measured the same day, one app showed `face` (classes) and `human
        face` (description) ; a plate detector writes `License_Plate`, SAM3 `license plate`. The
        card counts, offers and skips them under ONE name — and a name kept before still works."""
        doc = dets.new_document(media='image', width=100, height=100)
        dets.add(doc, 0, [dets.detection(box=[1, 1, 20, 20], label='human face'),
                          dets.detection(box=[30, 30, 50, 50], label='face'),
                          dets.detection(box=[60, 60, 90, 70], label='License_Plate'),
                          dets.detection(box=[60, 75, 90, 85], label='license plate'),
                          dets.detection(box=[5, 80, 25, 95], label='logo')])
        self.assertEqual({'face': 2, 'license plate': 2, 'logo': 1}, dets.objects_by_label(doc))
        self.assertEqual(['face', 'license plate', 'logo'], dets.labels(doc))
        kept = dets.without_labels(doc, ['plate', 'human face'])
        self.assertEqual(['logo'], [d['label'] for f in kept['frames'] for d in f['d']])
        self.assertEqual('logo', dets.common_label('Logo'), 'a name with no alias is only normalised')


class BlurThresholdTest(SimpleTestCase):
    """`confident` / `threshold_of` — the blur threshold, one per class (2026-11-25, carried over
    from the cam_analyzer, whose display blur delegates to it)."""

    def test_detections_under_the_threshold_are_dropped_and_empty_frames_with_them(self):
        doc = {'kind': 'detections', 'frames': [
            {'i': 1, 'd': [{'label': 'plate', 'conf': 0.10}, {'label': 'face', 'conf': 0.60}]},
            {'i': 2, 'd': [{'label': 'plate', 'conf': 0.12}]},
            {'i': 3, 'd': [{'label': 'plate'}]}]}
        kept = dets.confident(doc, 0.25)
        self.assertEqual([f['i'] for f in kept['frames']], [1, 3])
        self.assertEqual(kept['frames'][0]['d'], [{'label': 'face', 'conf': 0.60}])
        self.assertEqual(kept['frames'][1]['d'], [{'label': 'plate'}],
                         'a detection with no confidence is kept')
        self.assertEqual(len(doc['frames']), 3, 'the document read is left untouched')

    def test_a_tracked_object_is_judged_at_its_best_confidence(self):
        """2026-11-26 (`ROADMAP §17quater` 2c) : a sure object stays blurred where its confidence
        drops — the weak box of a followed object carries the object's (`object_conf`) ; an
        untracked weak box is still judged alone."""
        doc = {'frames': [{'i': 1, 'd': [{'label': 'face', 'conf': 0.9, 'track': 'o1', 'object_conf': 0.9}]},
                          {'i': 2, 'd': [{'label': 'face', 'conf': 0.08, 'track': 'o1', 'object_conf': 0.9},
                                         {'label': 'face', 'conf': 0.08}]}]}
        kept = dets.confident(doc, 0.25)
        self.assertEqual([[0.9], [0.08]], [[d['conf'] for d in f['d']] for f in kept['frames']])
        self.assertEqual(['o1'], [d.get('track') for d in kept['frames'][1]['d']])

    def test_the_object_confidence_follows_the_same_object_rule_as_the_found_count(self):
        """2026-11-26 : ONE rule for « the same object » — the one that counts what was found
        (`found_objects`) poses each object's best confidence on its detections, tracked or only
        chained by position ; an object seen once carries none ; an image is left as it is."""
        doc = dets.new_document(media='video', width=100, height=100, fps=10, frame_count=4)
        for i, conf in enumerate((0.08, 0.9, 0.07, 0.06)):
            dets.add(doc, i, [dets.detection(box=[10 + i, 10, 30 + i, 30], label='face', conf=conf)])
        dets.add(doc, 2, [dets.detection(box=[70, 70, 80, 80], label='face', conf=0.3)])
        marked = dets.with_object_conf(doc)
        self.assertEqual([0.9, 0.9, 0.9, 0.9],
                         [d['object_conf'] for f in marked['frames'] for d in f['d'] if d['box'][1] == 10])
        self.assertNotIn('object_conf', marked['frames'][2]['d'][1], 'seen once : judged alone')
        self.assertEqual([('face', 0.9), ('face', 0.3)],
                         sorted(dets.found_objects(doc), key=lambda o: -o[1]))
        self.assertEqual(5, dets.count(dets.confident(marked, 0.25)),
                         'the weak frames of a sure object are kept')
        self.assertNotIn('object_conf', doc['frames'][0]['d'][0], 'the document itself is untouched')
        image = dets.new_document(media='image', width=10, height=10)
        self.assertIs(image, dets.with_object_conf(image))

    def test_a_threshold_of_zero_keeps_everything(self):
        doc = {'frames': [{'i': 1, 'd': [{'conf': 0.0}, {'conf': 0.10}]}]}
        self.assertEqual(dets.confident(doc, 0.0), doc)

    def test_each_class_has_its_own_threshold_under_any_of_its_names(self):
        """Raising plates leaves faces alone ; a detector writes `license_plate`, the setting
        `plate` ; a class without its own threshold takes the common one."""
        doc = {'frames': [{'i': 1, 'd': [{'label': 'license_plate', 'conf': 0.40},
                                         {'label': 'face', 'conf': 0.30},
                                         {'label': 'person', 'conf': 0.30}]}]}
        kept = dets.confident(doc, 0.35, {'plate': 0.50, 'human face': 0.25})
        self.assertEqual([d['label'] for d in kept['frames'][0]['d']], ['face'])
        self.assertEqual(0.5, dets.threshold_of({'label': 'License_Plate'}, 0.35, {'plate': 0.5}))
        self.assertEqual(0.35, dets.threshold_of({'label': 'person'}, 0.35, {'plate': 0.5}))

    def test_counterproof_without_class_thresholds_the_common_one_applies_to_all(self):
        doc = {'frames': [{'i': 1, 'd': [{'label': 'license_plate', 'conf': 0.40},
                                         {'label': 'face', 'conf': 0.30}]}]}
        self.assertEqual([d['label'] for d in dets.confident(doc, 0.35)['frames'][0]['d']],
                         ['license_plate'])

    def test_found_objects_count_at_their_best_confidence(self):
        """The card says what will be BLURRED (2026-11-25) : a video object counts once, at the
        best confidence it had ; the count at a threshold is read from steps of 0.05, without the
        document ; a class with nothing above its threshold disappears."""
        doc = dets.new_document(media='video', width=200, height=200, fps=5.0, frame_count=6)
        for i, conf in enumerate((0.12, 0.62, 0.2)):
            dets.add(doc, i, [dets.detection(box=[10 + i, 10, 40 + i, 40], label='face', conf=conf),
                              dets.detection(box=[120, 120, 160, 140], label='License_Plate', conf=0.18)])
        self.assertEqual([('face', 0.62), ('license plate', 0.18)], dets.found_objects(doc))
        self.assertEqual({'face': 1, 'license plate': 1}, dets.objects_by_label(doc))
        steps = dets.found_confidences(doc)
        self.assertEqual({'face': {'0.60': 1}, 'license plate': {'0.15': 1}}, steps)
        self.assertEqual({'face': 1}, dets.found_above(steps, 0.25))
        self.assertEqual({'face': 1, 'license plate': 1}, dets.found_above(steps, 0.25, {'plate': 0.15}))
        self.assertEqual({}, dets.found_above(steps, 0.65), 'nothing above : nothing found')
        self.assertEqual({'face': 1}, dets.found_above(steps, 0.6), 'a threshold on a step is exact')

    def test_the_floor_of_a_union_is_the_highest_of_its_detectors(self):
        """Under the highest floor one detector kept nothing (SAM3 keeps its own threshold) ; a
        document that does not say its own floor leaves the union without one."""
        a = dict(dets.new_document(media='image', width=10, height=10), conf_floor=0.1)
        b = dict(dets.new_document(media='image', width=10, height=10), conf_floor=0.3)
        self.assertEqual(0.3, dets.floor_of(dets.merge([a, b])))
        self.assertIsNone(dets.floor_of(dets.merge([a, dets.new_document(media='image', width=10, height=10)])))


class AgreementTest(SimpleTestCase):
    """`boxes_at` + `support` — l'accord géométrique entre sorties (M2/M6, 2026-10-16)."""

    def test_a_document_taken_four_times_larger_is_read_at_the_original_width(self):
        doc = dets.new_document(media='image', width=2320, height=1304)
        dets.add(doc, 0, [dets.detection(box=[400, 80, 440, 120], conf=0.8)])
        dets.add(doc, 3, [dets.detection(box=[0, 0, 8, 8])])
        self.assertEqual([([100.0, 20.0, 110.0, 30.0], 0.8)], dets.boxes_at(doc, width=580))
        self.assertEqual([([400, 80, 440, 120], 0.8)], dets.boxes_at(doc))

    def test_the_support_of_an_object_names_every_output_that_saw_it(self):
        groups = dets.support([('a', [10, 10, 20, 20]), ('b', [11, 10, 21, 20]),
                               ('c', [100, 100, 110, 110]), ('b', [10, 11, 20, 21])])
        self.assertEqual([{'a', 'b'}, {'c'}], [g['keys'] for g in groups])

    def test_a_shifted_box_below_the_overlap_opens_another_object(self):
        # Contre-épreuve : un voisin dans une foule n'est pas le même visage.
        groups = dets.support([('a', [10, 10, 20, 20]), ('b', [18, 10, 28, 20])])
        self.assertEqual(2, len(groups))
        self.assertEqual(1, len(dets.support([('a', [10, 10, 20, 20]), ('b', [18, 10, 28, 20])],
                                             iou=0.1)))


class QualificationTest(SimpleTestCase):
    """2026-11-24 (`ROADMAP §17quater` B, decision of Fabien : colour and depth first) : the
    ATTRIBUTES of a detected object — majority colour, size, plane — are deterministic, written in
    the document, read like the labels, and a selection never drops what carries no attribute."""

    def _scene(self):
        image = np.full((200, 300, 3), 128, np.uint8)           # gray background
        image[20:60, 20:80] = (0, 0, 220)                         # a red object (BGR)
        image[100:190, 150:290] = (220, 60, 0)                    # a large blue one
        doc = dets.new_document(media='video', width=300, height=200, fps=2, frame_count=4)
        red = dets.detection(box=[20, 20, 80, 60], label='car', track='m0:1')
        blue = dets.detection(box=[150, 100, 290, 190], label='car', track='m0:2')
        for index in (0, 1):
            dets.add(doc, index, [dict(red), dict(blue)])
        dets.add(doc, 2, [dets.detection(box=[0, 0, 4, 4], label='face')])   # too small to say
        return image, doc

    def test_each_object_gets_its_colour_size_and_plane_and_a_track_keeps_its_plane(self):
        from wama.common.utils import detection_attributes as attributes
        image, doc = self._scene()
        depth = np.full((200, 300), 10.0, np.float32)
        depth[20:60, 20:80] = 2.0                                 # the red object is near
        calls = []

        def depth_of(img):
            calls.append(img.shape)
            return depth

        out = attributes.qualify(doc, ((i, image) for i in (0, 1, 2)), depth=depth_of,
                                 depth_every=2)
        self.assertNotIn('attrs', doc['frames'][0]['d'][0], 'the original is untouched')
        red, blue = out['frames'][1]['d']                          # frame 1 : no depth measured
        self.assertEqual(('red', 'medium'), (red['attrs']['color'], red['attrs']['size']),
                         '40 × 60 px of 300 × 200 : 4 % of the image')
        self.assertEqual(('blue', 'large'), (blue['attrs']['color'], blue['attrs']['size']))
        self.assertEqual(('foreground', 'background'), (red['attrs']['plane'], blue['attrs']['plane']),
                         'a tracked object keeps the plane measured on its track')
        self.assertEqual(2, len(calls), 'the depth runs one frame in `depth_every`')
        tiny = out['frames'][2]['d'][0]['attrs']
        self.assertNotIn('color', tiny, 'too small to say its colour')
        self.assertEqual(['red', 'blue'], dets.colors(out))
        self.assertEqual(['small', 'medium', 'large'], dets.sizes(out), 'the tiny face is small')
        self.assertEqual(['foreground', 'background'], dets.planes(out))
        self.assertEqual(['color', 'size', 'depth'], out['qualified'])
        for frame in doc['frames']:
            for det in frame['d']:
                det.pop('track', None)
        untracked = attributes.qualify(doc, ((i, image) for i in (0, 1, 2)), depth=depth_of,
                                       depth_every=2)
        self.assertEqual(['foreground', 'background'],
                         [d['attrs']['plane'] for d in untracked['frames'][1]['d']],
                         'without a track, the chain of its links carries the plane (SEQ08-01)')

    def test_a_selection_drops_the_unticked_values_and_never_what_carries_none(self):
        from wama.common.services.process_runs import OUTPUT_PROPERTIES
        from wama.common.utils import detection_attributes as attributes
        image, doc = self._scene()
        out = attributes.qualify(doc, ((i, image) for i in (0, 1, 2)))
        kept = dets.without_attributes(out, {'color': ['red'], 'plane': ['background']})
        self.assertEqual({'blue'}, {d['attrs']['color'] for f in kept['frames'] for d in f['d']
                                    if 'color' in d['attrs']})
        self.assertIn('face', dets.labels(kept), 'the object without a colour is kept')
        self.assertEqual([2], [f['i'] for f in kept['frames'] if any(
            d['label'] == 'face' for d in f['d'])])
        self.assertIs(out, dets.without_attributes(out, {'color': []}), 'nothing unticked')
        self.assertEqual(('labels', 'colors', 'sizes', 'depth_meters', 'depth_positions', 'depth_unit',
                          'found_confidences', 'object_places'),
                         OUTPUT_PROPERTIES['detections'],
                         'the attributes are read like the labels (`options_from`)')

    def _depths(self, *depths, metric=True):
        """A two-frame video whose objects (one per depth) carry `attrs.depth` ; None : unmeasured.
        `metric` : the depth model measured in metres (`depth_metric`, set by the qualification)."""
        doc = dets.new_document(media='video', width=400, height=100, fps=2, frame_count=2)
        doc['depth_metric'] = metric
        for index in (0, 1):
            found = []
            for n, depth in enumerate(depths):
                det = dets.detection(box=[n * 50, 10, n * 50 + 40, 60], label='face',
                                     track=f'o{n}')
                if depth is not None:
                    det['attrs'] = {'depth': depth}
                found.append(det)
            dets.add(doc, index, found)
        return doc

    def test_the_objects_are_shown_at_their_distance_in_metres(self):
        """2026-12-01 (Fabien : the span in METRES) : the distance of each object, as the slider
        shows it (two significant digits) ; a depth that is not in metres shows nothing — it cannot
        be bounded in metres."""
        self.assertEqual([2, 5, 10, 30], dets.depth_meters(self._depths(2, 5, 10, 30)))
        self.assertEqual([0.53, 1.3, 12, 57], dets.depth_meters(self._depths(0.534, 1.27, 12.4, 57.3)))
        self.assertEqual([4], dets.depth_meters(self._depths(4, 4)), 'one distance, one mark')
        self.assertEqual([], dets.depth_meters(self._depths(None, None)), 'no depth, no mark')
        self.assertEqual([], dets.depth_meters(self._depths(2, 5, metric=False)),
                         'a depth up to a scale factor is not a distance')

    def test_each_object_is_placed_once_in_the_box_of_the_image_axes(self):
        """`object_places` (2026-12-07, the box width × height × depth) : ONE point per object — its
        centre at its first image, its depth as the span reads it (metres as shown ; positions for a
        model that does not measure in metres) ; an unmeasured object has none ; at most `PLACES_SHOWN`."""
        doc = self._depths(2.0, 12.34, None)
        self.assertEqual([[5.0, 35.0, 2.0], [17.5, 35.0, 12.0], [30.0, 35.0, None]], dets.object_places(doc),
                         'three objects on two images : three points, the depth rounded as the slider shows it')
        relative = self._depths(2.0, 20.0, None, metric=False)
        self.assertEqual([0, 100, None], [place[2] for place in dets.object_places(relative)],
                         'not in metres : the place between the nearest and the farthest')
        crowd = dets.new_document(media='image', width=dets.PLACES_SHOWN + 50, height=10)
        dets.add(crowd, 0, [dets.detection(box=[n, 0, n + 1, 1], label='face') for n in range(dets.PLACES_SHOWN + 50)])
        places = dets.object_places(crowd)
        self.assertEqual(dets.PLACES_SHOWN, len(places))
        self.assertEqual([0.1, 99.7], [places[0][0], places[-1][0]], 'taken across the whole crowd, not its first ones')
        self.assertEqual([], dets.object_places(dets.new_document(media='image', width=10, height=10)))

    def test_a_depth_span_keeps_the_objects_inside_it_and_never_drops_the_unmeasured(self):
        doc = self._depths(2, 5, 10, 30, None)
        labels = lambda d: [[round(x['box'][0] / 50) for x in f['d']] for f in d['frames']]  # noqa: E731
        self.assertIs(doc, dets.within_depth_span(doc, {}), 'no span : everything')
        middle = dets.within_depth_span(doc, {'low': 4, 'high': 12})
        self.assertEqual([[1, 2, 4], [1, 2, 4]], labels(middle),
                         'from 4 to 12 m, and the object nobody measured')
        self.assertEqual(5, len(doc['frames'][0]['d']), 'the original is untouched')
        self.assertEqual([[0, 3, 4], [0, 3, 4]],
                         labels(dets.within_depth_span(doc, {'low': 4, 'high': 12, 'outside': True})),
                         'inverted : what is OUTSIDE the span, the unmeasured one still kept')
        self.assertEqual([[0, 1, 3, 4], [0, 1, 3, 4]],
                         labels(dets.within_depth_span(doc, {'low': 10, 'high': 20, 'outside': True})),
                         "Fabien's example : 10 to 20 m inverted is 0 to 10 m and 20 m to infinity "
                         '(a bound is included as it is shown : 10 m is in the span)')
        unscaled = self._depths(2, 5, 10, 30, metric=False)
        self.assertIs(unscaled, dets.within_depth_span(unscaled, {'low': 4, 'high': 12}),
                      'not in metres : nothing is dropped without proof')

    def test_the_ends_of_the_depth_span_are_open(self):
        """A handle at an END leaves that side open (`DEPTH_SPAN_M`) : at the nearest, from 0 m ;
        at the farthest, to infinity — an object nearer than the track or beyond it is still in."""
        nearest, farthest = dets.DEPTH_SPAN_M
        doc = self._depths(0.3, 5, 300)
        labels = lambda d: [round(x['box'][0] / 50) for x in d['frames'][0]['d']]  # noqa: E731
        self.assertEqual([0, 1], labels(dets.within_depth_span(doc, {'low': nearest, 'high': 10})))
        self.assertEqual([1, 2], labels(dets.within_depth_span(doc, {'low': 2, 'high': farthest})))
        self.assertEqual([2], labels(dets.within_depth_span(doc, {'low': 50, 'high': 200})),
                         'beyond the track is still the farthest end')
        self.assertEqual([0, 2], labels(dets.within_depth_span(
            doc, {'low': 2, 'high': 10, 'outside': True})), 'inverted, both open sides')

    def test_a_model_that_does_not_measure_metres_is_bounded_by_relative_positions(self):
        """2026-12-01 (Fabien's decision (a)) : the unit follows what the model knows — the place
        of each object between the nearest (0) and the farthest (100) of the document, on a
        logarithmic scale too ; the document says which unit holds (`depth_unit`)."""
        unscaled = self._depths(2, 5, 10, 30, None, metric=False)
        self.assertEqual(['%'], dets.depth_unit(unscaled))
        self.assertEqual(['m'], dets.depth_unit(self._depths(2, 5)))
        self.assertEqual([], dets.depth_unit(self._depths(None, None)), 'no depth, no unit')
        self.assertEqual([0, 34, 59, 100], dets.depth_positions(unscaled))
        labels = lambda d: [round(x['box'][0] / 50) for x in d['frames'][0]['d']]  # noqa: E731
        self.assertEqual([1, 2, 4], labels(dets.within_depth_span(unscaled, {'low': 30, 'high': 60,
                                                                             'unit': '%'})))
        self.assertEqual([0, 3, 4], labels(dets.within_depth_span(
            unscaled, {'low': 30, 'high': 60, 'unit': '%', 'outside': True})))
        self.assertEqual([1, 2, 4], labels(dets.within_depth_span(
            self._depths(2, 5, 10, 30, None), {'low': 30, 'high': 60, 'unit': '%'})),
            'positions hold on a metric document too')

    def test_switching_unit_keeps_the_chosen_objects_not_the_numbers(self):
        """Changing the depth model translates the span THROUGH THE OBJECTS of a metric document :
        the same objects stay in it ; an open end stays open ; nothing to translate through, the
        span is kept as it is."""
        metric = self._depths(2, 5, 10, 30, None)
        # The new model places the SAME objects elsewhere (its own scale) : positions 0, 50, 82, 100
        # here, where the metric document puts them at 0, 34, 59, 100.
        other = self._depths(1, 3, 6, 9, None, metric=False)
        labels = lambda d: [round(x['box'][0] / 50) for x in d['frames'][0]['d']]  # noqa: E731
        span = {'low': 4, 'high': 12}
        self.assertEqual([1, 2, 4], labels(dets.within_depth_span(metric, span)))
        relative = dets.convert_depth_span(span, metric, other, '%')
        self.assertEqual('%', relative['unit'])
        self.assertEqual([1, 2, 4], labels(dets.within_depth_span(other, relative)),
                         'the same objects in the new document, whatever its scale')
        back = dets.convert_depth_span(relative, other, metric, 'm')
        self.assertEqual([1, 2, 4], labels(dets.within_depth_span(metric, back)), 'and back')
        self.assertEqual({'low': 0, 'high': 82, 'outside': True, 'unit': '%'},
                         dets.convert_depth_span({'low': 0.5, 'high': 10, 'outside': True}, metric,
                                                 other, '%'),
                         'an open end stays open, the inversion is kept')
        self.assertEqual(100, dets.convert_depth_span({'low': 5, 'high': 100}, metric, other, '%')['high'])
        tiny = dets.convert_depth_span({'low': 0.5, 'high': 0.5}, metric, other, '%')
        self.assertEqual([0, 4], labels(dets.within_depth_span(other, tiny)),
                         'up to 0,5 m (no object inside) never becomes « everything » : at most the '
                         'nearest, by the extent')
        redone = self._depths(2, 5, 10, 30, None)
        for frame in redone['frames']:
            for det in frame['d']:
                det['track'] = 'new-' + det['track']          # detection done again : new objects
        self.assertEqual({'low': 26, 'high': 66, 'unit': '%'},
                         dets.convert_depth_span(span, metric, redone, '%'),
                         'no common object : through the extent of the metric document')
        self.assertEqual({'low': 4, 'high': 12},
                         dets.convert_depth_span(span, self._depths(2, 5, metric=False), other, '%'),
                         'nothing to go through : kept as it is')
        self.assertIs(span, dets.convert_depth_span(span, metric, other, 'm'), 'already in that unit')

    def test_an_object_keeps_its_distance_along_a_video(self):
        """Judged by OBJECT (the median of its measures), like a rank : a noisy measure on one
        frame does not make it blink in and out of the span."""
        doc = self._depths(2, 10, 30)
        doc['frames'][0]['d'][2]['attrs']['depth'] = 12     # one noisy frame for the far object
        doc['frames'][1]['d'][1].pop('attrs')               # the middle one unmeasured on a frame
        kept = dets.within_depth_span(doc, {'low': 5, 'high': 15})
        self.assertEqual([['o1'], ['o1']], [[d['track'] for d in f['d']] for f in kept['frames']])

    def test_a_concept_is_read_with_the_attributes_the_vocabularies_name(self):
        """2026-11-25 (B) : what can be said of an object is what can be asked of it — the same
        vocabularies, no model, no guessed language."""
        from wama.common.utils.detection_attributes import read_concept
        self.assertEqual(('car', {'color': 'red'}), read_concept('red car'))
        self.assertEqual(('face', {'size': 'small', 'plane': 'background'}),
                         read_concept(' Small  face in the background'))
        self.assertEqual(('car', {'size': 'large', 'color': 'gray'}), read_concept('big grey car'))
        self.assertEqual(('license plate', {}), read_concept('license plate'))
        self.assertEqual(('white', {}), read_concept('white'), 'nothing left without it : kept as said')
        self.assertEqual(('red car', {'color': 'blue'}), read_concept('blue red car'),
                         'one value per attribute : the second colour stays in the concept')

    def test_a_request_with_attributes_keeps_only_the_compatible_objects(self):
        from wama.common.utils import detection_attributes as attributes
        image, doc = self._scene()
        out = attributes.qualify(doc, ((i, image) for i in (0, 1, 2)))
        out['plan'] = [{'concept': 'car', 'by': ['k'], 'attrs': {'color': 'red'}},
                       {'concept': 'face', 'by': ['k'], 'attrs': {'color': 'red'}}]
        kept = dets.within_request(out)
        self.assertEqual({'red'}, {d['attrs']['color'] for f in kept['frames'] for d in f['d']
                                   if d['label'] == 'car'})
        self.assertIn('face', dets.labels(kept), 'too small to say its colour : kept')
        self.assertEqual(dets.count(doc), dets.count(dets.within_request(doc, out['plan'])),
                         'not qualified : nothing is dropped')
        self.assertIs(out, dets.within_request(out, out['plan'][:1] + [{'concept': 'car', 'by': []}]),
                      'a car also asked without attribute : every car')
        self.assertIs(out, dets.within_request(out, [{'concept': 'red car', 'by': ['sam3']}]),
                      'a model that reads the phrase measured it itself')

    def test_a_request_reads_its_rank_and_what_the_object_belongs_to(self):
        from wama.common.utils.detection_attributes import read_request
        from wama_data.functions.geometry.shapes import box_centre_inside
        self.assertEqual({'phrase': 'face', 'rank': 'nearest', 'of': 'red person'},
                         read_request('the closest face of the red person'))
        self.assertEqual({'phrase': 'logo', 'of': 'white truck'}, read_request('logo on white truck'))
        self.assertEqual({'phrase': 'license plate'}, read_request('license plate'))
        self.assertEqual({'phrase': 'nearest'}, read_request('nearest'), 'nothing left : as said')
        self.assertEqual({'phrase': 'face of'}, read_request('face of'), 'no owner named')
        self.assertTrue(box_centre_inside([10, 10, 20, 20], [0, 0, 100, 100]))
        self.assertFalse(box_centre_inside([0, 0, 16, 10], [10, 0, 100, 100]), 'centre at x = 8')
        self.assertTrue(box_centre_inside([0, 0, 16, 10], [10, 0, 100, 100], margin=4),
                        'the margin of the recall bench')
        self.assertFalse(box_centre_inside(None, [0, 0, 100, 100]), 'a text span has no box')
        from wama.common.utils.detection_attributes import measures_of
        self.assertEqual({'attributes'}, measures_of({'concept': 'face', 'of': {
            'concept': 'person', 'attrs': {'color': 'red'}}}), "the owner's colour")
        self.assertEqual({'attributes', 'depth'}, measures_of({'concept': 'car', 'rank': 'nearest'}))
        self.assertEqual({'attributes'}, measures_of({'concept': 'car', 'rank': 'largest'}))
        self.assertEqual(set(), measures_of({'concept': 'face', 'of': {'concept': 'person'}}),
                         'a relation without attribute : the boxes suffice')

    def _people(self):
        """Two people (red, blue) each with a face inside, and a face outside anybody."""
        doc = dets.new_document(media='image', width=300, height=200)
        red = dets.detection(box=[0, 0, 100, 200], label='person')
        blue = dets.detection(box=[150, 0, 300, 200], label='person')
        red['attrs'] = {'color': 'red', 'color_sure': True, 'depth': 2.0}
        blue['attrs'] = {'color': 'blue', 'color_sure': True, 'depth': 9.0}
        faces = [dets.detection(box=[30, 10, 60, 40], label='face'),
                 dets.detection(box=[200, 10, 230, 40], label='face'),
                 dets.detection(box=[110, 10, 140, 40], label='face')]
        for face, depth in zip(faces, (2.0, 9.0, 5.0)):
            face['attrs'] = {'depth': depth, 'area': 0.015}
        dets.add(doc, 0, [red, blue] + faces)
        return doc

    def test_a_relation_keeps_what_belongs_to_the_described_owner_and_the_owner_stays_sharp(self):
        doc = self._people()
        plan = [{'concept': 'face', 'by': ['k'], 'of': {'concept': 'person', 'attrs': {'color': 'red'}}},
                {'concept': 'person', 'by': ['k'], 'owner': True}]
        kept = [d['box'] for d in dets.within_request(doc, plan)['frames'][0]['d']]
        self.assertEqual([[30, 10, 60, 40], [110, 10, 140, 40]], kept,
                         "the red person's face, and the face nobody holds ; no person blurred")
        with_people = dets.within_request(doc, plan[:1] + [{'concept': 'person', 'by': ['k']}])
        self.assertIn('person', dets.labels(with_people), 'person asked for itself too : blurred')

    def _family(self, *owners, tracks=(None, None, None)):
        """One image : three faces, and the `owners` a model that reads a description returned
        (`(box, confidence)`) — the first face is inside the box [60, 0, 130, 120]."""
        return ([dets.detection(box=box, label='face', track=track)
                 for box, track in zip(([80, 20, 110, 50], [10, 20, 40, 50], [150, 20, 180, 50]), tracks)]
                + [dets.detection(box=box, label='little girl wearing red', conf=conf) for box, conf in owners])

    def test_a_described_owner_found_for_sure_says_whose_face_it_is_not(self):
        """2026-12-24 — « le visage de la petite fille vêtue de rouge » blurred the five faces of a family
        photo : the owner goes whole to the model that reads a description, which returns the girl ALONE ;
        the other people are never seen, so no measure ever contradicted their faces (`_belongs` : no holder
        seen, the face stays). The plan is the one the router returns (`described`), not a shape written by
        hand ; and the rule is read on the PAINTED image.

        What must not change beside it : an owner found without assurance, or nowhere, proves nothing
        (every face stays blurred, and it is said) ; an owner of a dedicated class (« face of person ») and
        a plan kept from before the mark keep the face nobody holds blurred.

        Read again by a fresh reviewer the same day — what the first writing left SHARP by mistake : an owner
        that holds NONE of the faces (the mask of a garment, her face missed) says nothing of the others' ;
        a zone the user drew by hand is never put aside ; a zone drawn under the owner's name proves nothing ;
        a second owner found without assurance keeps the face it holds blurred."""
        from wama.common.services.detection_ensemble import route_concepts
        cover = lambda concepts: {'models': [{'model_key': 'k', 'name': 'k', 'classes': ['face']}]}   # noqa: E731
        plan = route_concepts(['face of little girl wearing red'], cover=cover, open_model_key='s')['plan']
        self.assertEqual([{'concept': 'face', 'by': ['k'], 'of': {'concept': 'little girl wearing red',
                                                                  'described': True}},
                          {'concept': 'little girl wearing red', 'by': ['s'], 'owner': True}], plan)
        GIRL = [60, 0, 130, 120]

        def blurred(owners, plan=plan):
            doc = dets.new_document(media='image', width=200, height=128)
            dets.add(doc, 0, self._family(*owners))
            return doc, [d['box'][0] for f in dets.within_request(doc, plan)['frames'] for d in f['d']]

        doc, kept = blurred([(GIRL, 0.83)])
        self.assertEqual([80], kept, "the girl's face alone ; the owner is never blurred for itself")
        self.assertEqual([], dets.described_owners_proving_nothing(doc, plan))
        self.assertEqual([80], blurred([(GIRL, 0.5)])[1], 'found for sure from SPARE_CONFIDENCE on')
        painted = blur_detections(_stripes(200)[:128], dets.within_request(doc, plan)['frames'][0]['d'],
                                  blur_ratio=15, progressive_blur=0)
        original = _stripes(200)[:128]
        self.assertFalse((painted[25:45, 85:105] == original[25:45, 85:105]).all(), "the girl's face is covered")
        for name, x in (('the face at her left', 10), ('the face at her right', 150)):
            self.assertTrue((painted[20:50, x:x + 30] == original[20:50, x:x + 30]).all(), f'{name} stays as it was')
        for case, owners in (('found without assurance', [(GIRL, 0.3)]), ('found nowhere', []),
                             ('found for sure, holding no face', [([60, 60, 130, 120], 0.83)])):
            with self.subTest(case=case):
                doc, kept = blurred(owners)
                self.assertEqual([80, 10, 150], kept, 'nothing is proven : nobody is left sharp')
                self.assertEqual(['little girl wearing red'], dets.described_owners_proving_nothing(doc, plan),
                                 'and the blur says so')
        self.assertEqual([80, 10], blurred([(GIRL, 0.83), ([0, 0, 50, 120], 0.3)])[1],
                         'a second owner found without assurance : the face it holds stays blurred')
        doc = dets.new_document(media='image', width=200, height=128)
        dets.add(doc, 0, self._family((GIRL, 0.83)) + [{**dets.detection(box=[150, 70, 180, 100], label='face'),
                                                        'manual': True}])
        self.assertEqual([80, 150], [d['box'][0] for d in dets.within_request(doc, plan)['frames'][0]['d']],
                         'a zone drawn by hand on another face is blurred, whoever holds it')
        doc = dets.new_document(media='image', width=200, height=128)
        dets.add(doc, 0, self._family() + [{**dets.detection(box=GIRL, label='little girl wearing red'),
                                            'manual': True}])
        self.assertEqual(3, len([d for d in dets.within_request(doc, plan)['frames'][0]['d']
                                 if d['label'] == 'face']), "a zone drawn under the owner's name proves nothing")
        self.assertEqual({'little girl wearing red'}, dets.described_owner_labels(plan))
        self.assertEqual(set(), dets.described_owner_labels(dets.without_described(plan)))
        before_the_mark = [dict(plan[0], of={'concept': 'little girl wearing red'}), plan[1]]
        self.assertEqual([80, 10, 150], blurred([(GIRL, 0.83)], before_the_mark)[1],
                         'a plan kept from before the mark : as it was, until the detection is replayed')
        doc = self._people()
        of_person = [{'concept': 'face', 'by': ['k'], 'of': {'concept': 'person'}},
                     {'concept': 'person', 'by': ['k'], 'owner': True}]
        self.assertEqual(3, dets.count(dets.within_request(doc, of_person)),
                         'a dedicated class without the mark : the face nobody holds stays blurred')

    def test_the_face_a_described_owner_holds_once_stays_hers_where_she_is_missed(self):
        """A video : the girl holds her face on the first image ; on the second she is missed, and ANOTHER
        answer to the description is found for sure, holding the face at the left. Her face (the same track)
        stays blurred there — what was hers is not left sharp on a missed image —, the left one on the first
        image too ; the face nobody ever held is sharp on both."""
        plan = [{'concept': 'face', 'by': ['k'], 'of': {'concept': 'little girl wearing red', 'described': True}},
                {'concept': 'little girl wearing red', 'by': ['s'], 'owner': True}]
        doc = dets.new_document(media='video', width=400, height=128, fps=25)
        dets.add(doc, 0, self._family(([60, 0, 130, 120], 0.9), tracks=('hers', 'left', 'right')))
        dets.add(doc, 1, self._family(([0, 0, 50, 120], 0.9), tracks=('hers', 'left', 'right')))
        kept = [(f['i'], d['track']) for f in dets.within_request(doc, plan)['frames'] for d in f['d']]
        self.assertEqual([(0, 'hers'), (0, 'left'), (1, 'hers'), (1, 'left')], kept)
        self.assertEqual({'little girl wearing red': (2, 2)}, dets.described_owner_proof(doc, plan))
        # A third image nobody answers on : nothing says whose the faces are, ALL stay blurred there — and the
        # count says it (fresh reviewer, 2026-12-24 : a video she leaves blurred everyone without a word).
        dets.add(doc, 2, self._family(tracks=('hers', 'left', 'right')))
        kept = [(f['i'], d['track']) for f in dets.within_request(doc, plan)['frames'] for d in f['d']]
        self.assertEqual([(2, 'hers'), (2, 'left'), (2, 'right')], kept[4:])
        self.assertEqual({'little girl wearing red': (2, 3)}, dets.described_owner_proof(doc, plan))
        self.assertEqual([], dets.described_owners_proving_nothing(doc, plan))
        # The owner asked for ITSELF too is still a described owner (`described_owners`), though no longer one
        # that is only read (`described_owner_labels`) : the blur has the same things to say about it.
        asked_too = [plan[0], {'concept': 'little girl wearing red', 'by': ['s']}]
        self.assertEqual(['little girl wearing red'], dets.described_owners(asked_too))
        self.assertEqual(set(), dets.described_owner_labels(asked_too))
        self.assertEqual([], dets.described_owners([{'concept': 'face', 'by': ['k'], 'of': {'concept': 'person'}}]))

    def test_a_rank_keeps_the_first_of_the_image_and_all_when_it_is_not_measured(self):
        doc = self._people()
        nearest = dets.within_request(doc, [{'concept': 'face', 'by': ['k'], 'rank': 'nearest'}])
        self.assertEqual([[30, 10, 60, 40]], [d['box'] for d in nearest['frames'][0]['d']
                                              if d['label'] == 'face'])
        farthest = dets.within_request(doc, [{'concept': 'face', 'by': ['k'], 'rank': 'farthest'}])
        self.assertEqual([[200, 10, 230, 40]], [d['box'] for d in farthest['frames'][0]['d']
                                                if d['label'] == 'face'])
        largest = dets.within_request(doc, [{'concept': 'face', 'by': ['k'], 'rank': 'largest'}])
        self.assertEqual(3, len([d for d in largest['frames'][0]['d'] if d['label'] == 'face']),
                         'all equal : every ex aequo')
        del doc['frames'][0]['d'][2]['attrs']['depth']
        unmeasured = dets.within_request(doc, [{'concept': 'face', 'by': ['k'], 'rank': 'nearest'}])
        self.assertEqual(3, len([d for d in unmeasured['frames'][0]['d'] if d['label'] == 'face']),
                         'one face without depth : nothing is ranked')

    # ── « sauf… » : what a request SPARES (2026-12-03) — in doubt, it is blurred ──────────────

    def test_an_exception_is_read_whatever_the_way_it_is_said(self):
        from wama.common.utils.detection_attributes import read_exceptions
        for said, expected in {
            'face except face in the foreground': ('face', ['face in the foreground']),
            'face except for the nearest face': ('face', ['nearest face']),
            'car except the red one': ('car', ['red car']),
            'car except red': ('car', ['red car']),
            'person except nearest': ('person', ['nearest person']),
            'human face not in the foreground': ('human face', ['human face in the foreground']),
            'face except face of red person except small face':
                ('face', ['face of red person', 'small face']),
            'person except child': ('person', ['child']),
            'car not the red one': ('car', ['red car']), 'logo not on car': ('logo', ['logo on car']),
            'person not wearing helmet': ('person not wearing helmet', []),
            'person not in uniform': ('person not in uniform', []),
            'person besides car': ('person besides car', []), 'a part number': ('a part number', []),
            'except face in the background': ('', ['face in the background']),
            'nearest license plate': ('nearest license plate', []),
            'notebook': ('notebook', []),
        }.items():
            with self.subTest(said=said):
                self.assertEqual(expected, read_exceptions(said))

    def test_everything_but_is_read_in_the_users_own_words(self):
        from wama.common.utils.detection_attributes import resolve_everything
        from wama.common.utils.natural_logic import says
        for said, understood, expected in (
                ('tout sauf les visages et les plaques', 'face, license plate', 'everything except face except license plate'),
                ('floute tout, à part les visages', 'face except face', 'everything except face'),
                ('blur everything but the faces', 'everything except human face', 'everything except human face'),
                ('tout sauf la personne en rouge', 'person except red person', 'everything except red person'),
                ('tout le monde sauf les enfants', 'person except child', 'person except child'),
                ('tous les visages sauf le mien', 'face and plate', 'face and plate')):
            with self.subTest(said=said):
                self.assertEqual(expected, resolve_everything(understood, said))
        # The gesture, a relative clause or a word for the whole picture between « tout » and « sauf ».
        for said, expected in {
                'Tout flouter sauf les visages': True, 'tout doit être flouté, sauf les visages': True,
                "floute toute l'image sauf les visages": True, "l'image entière sauf les visages": True,
                'tout le reste sauf les visages': True,
                'tout (sauf les visages)': True, 'tout  \n sauf les visages': True, 'tout mais pas les visages': True,
                'tout en dehors des visages': True, 'blur everything in the image except faces': True,
                'blur the whole image except faces': True, 'everything must be blurred except faces': True,
                'merci de flouter tout, sauf les visages': True, "floute tout dans l'image sauf les visages": True,
                'rends tout flou sauf les visages': True,
                'everything besides faces': True, 'alles außer Gesichter': True, 'todo menos las caras': True,
                'tutto tranne i volti': True,
                'floute les visages avant tout, sauf celui du fond': False, 'surtout les visages sauf le mien': False,
                'les visages dans toute la vidéo sauf le mien': False, 'the faces in the whole video except mine': False,
                # An object named before « tout », or a negation : not « everything but ».
                "les visages pendant toute la vidéo, sauf celui du fond": False, "les visages, c'est tout. Sauf le mien": False,
                "les visages dans l'image entière sauf le plus proche": False, 'ne floute rien du tout sauf les visages': False,
                "don't blur anything except the faces": False, 'blur all but the nearest face': False,
                'tout ce qui ressemble à un visage sauf le mien': False, 'las caras sobre todo, excepto la mía': False,
                'tout le monde sauf les enfants': False, 'toutes les personnes sauf la plus proche': False,
                'every face but the largest one': False, 'les visages sauf le mien': False}.items():
            with self.subTest(said=said):
                self.assertIs(expected, says(said, 'everything'))

    def test_what_is_already_english_is_never_translated_again(self):
        """Seen on a real video : « car except red car », understood, went through the translation again with the
        language of the profile — « car » came back « because », and SAM3 looked for it."""
        from wama.common.utils import prompt_pipeline
        translate = lambda _self, _routing, text, *_a, **_k: {'ok': True, 'text': f'<{text}>'}      # noqa: E731
        for text, enrich, expected in (
                ('car except red car', False, 'car except red car'), ('person, car', True, 'person, car'),
                ('car, tableau blanc', False, 'car, <tableau blanc>'), ('les voitures', False, '<les voitures>'),
                ('les voitures et les visages', True, '<les voitures et les visages>')):
            with self.subTest(text=text),                     mock.patch('wama.common.utils.translator.TranslatorService.translate_input', translate),                     mock.patch('wama.common.utils.prompt_skills.resolve_skill', return_value=('x', '')):
                self.assertEqual(expected, prompt_pipeline.process_prompt(
                    text, kind='concept', input_lang='fr', enrich=enrich)['prompt'])

    def test_an_exception_the_language_model_lost_is_seen_whatever_the_wording(self):
        from wama.common.utils.detection_attributes import lost_exception
        for said, understood, expected in (
                ('sauf les visages, floute tout', 'face', True), ("floute l'image sauf les visages", 'face', True),
                ('que tout soit noirci sauf les visages', 'face, plate', True),
                ('tout ce qui est visible sauf les visages', 'face', True), ('tout sauf moi', 'everything', True),
                ('tous les visages sauf celui du fond', 'face except face in the background', False),
                ('les visages sauf celui du fond', 'face not in the background', False),
                ('les personnes en dehors du véhicule', 'person outside vehicle', False),
                ('les visages et les plaques', 'face, license plate', False), ('tout sauf les visages', '', False)):
            with self.subTest(said=said, understood=understood):
                self.assertIs(expected, lost_exception(understood, said))

    def _spared_boxes(self, doc, plan):
        """The x of the boxes left sharp among the faces."""
        blurred = {id(d) for f in dets.within_request(doc, plan)['frames'] for d in f['d']}
        return [d['box'][0] for f in doc['frames'] for d in f['d']
                if d['label'] == 'face' and id(d) not in blurred]

    def test_an_exception_spares_only_what_is_proven(self):
        FACES, PEOPLE = {'concept': 'face', 'by': ['k']}, {'concept': 'person', 'by': ['k'], 'owner': True}
        spare = lambda **asked: {'concept': 'face', 'by': ['k'], 'except': True, 'from': 'face', **asked}  # noqa: E731
        of_blue = {'concept': 'person', 'attrs': {'color': 'blue'}}
        doc = self._people()
        self.assertEqual([200], self._spared_boxes(doc, [FACES, spare(of=of_blue), PEOPLE]),
                         'the face of the blue person ; the one nobody holds stays blurred')
        self.assertEqual([30], self._spared_boxes(doc, [FACES, spare(rank='nearest')]))
        self.assertEqual([], self._spared_boxes(doc, [FACES, spare(attrs={'color': 'red'})]),
                         'no colour was read on the faces : nothing is proven')
        self.assertEqual([], self._spared_boxes(doc, [FACES, spare(rank='largest')]),
                         'all equal : nothing says which one')
        self.assertEqual(3, len(dets.within_request(doc, [FACES, spare(rank='nearest')] + [PEOPLE])
                                ['frames'][0]['d']) + 1, 'the people searched to relate are not blurred')
        self.assertEqual([], self._spared_boxes(doc, [{**FACES, 'attrs': {'plane': 'background'}}, spare()]),
                         '« the faces behind except the faces » : it would leave everybody sharp')
        self.assertEqual([30, 200], self._spared_boxes(
            doc, [FACES, spare(rank='nearest'), spare(of=of_blue), PEOPLE]), 'several exceptions add up')
        del doc['frames'][0]['d'][2]['attrs']['depth']
        self.assertEqual([], self._spared_boxes(doc, [FACES, spare(rank='farthest')]),
                         'one face without depth : it could be the one')
        blue = doc['frames'][0]['d'][1]
        del blue['attrs']['color_sure']
        self.assertEqual([], self._spared_boxes(doc, [FACES, spare(of=of_blue), PEOPLE]),
                         'blue, but it may be the wall behind')
        del blue['attrs']['color']
        self.assertEqual([], self._spared_boxes(doc, [FACES, spare(of=of_blue), PEOPLE]),
                         'the colour of the person was not read')

    def test_a_colour_proves_something_only_when_it_is_the_objects(self):
        """Measured on real photos (2026-12-03) : players in white read « green » on 66 % of their box, the
        lawn ; a person in green read « red », the hall behind."""
        from wama.common.utils.detection_attributes import dominant_color
        RED, GREEN, WHITE = (0, 0, 220), (0, 200, 0), (255, 255, 255)
        lawn = np.full((200, 200, 3), GREEN, np.uint8)
        lawn[80:120, 85:115] = WHITE                                           # a player in white on the grass
        seen = dominant_color(lawn, {'box': [70, 70, 130, 130]})
        self.assertEqual(('green', None), (seen['color'], seen.get('color_sure')))
        coat = np.full((200, 200, 3), GREEN, np.uint8)
        coat[70:130, 70:125] = RED
        self.assertTrue(dominant_color(coat, {'box': [70, 70, 130, 130]})['color_sure'], 'red, and not around')
        self.assertIsNone(dominant_color(coat[70:130, 70:125], {'box': [0, 0, 55, 60]}).get('color_sure'),
                          'it fills the picture : nothing to compare with')
        shape = {'box': [70, 70, 130, 130], 'polygons': [[[86, 81], [114, 81], [114, 119], [86, 119]]]}
        on_shape = dominant_color(lawn, shape)
        self.assertEqual(('white', True), (on_shape['color'], on_shape.get('color_sure')), 'its contour says it')

    def test_an_exception_leaves_sharp_every_detection_of_the_object_but_a_drawn_zone(self):
        doc = self._people()
        twin = dets.detection(box=[31, 11, 61, 41], label='face')         # another detector, not measured the same
        twin['attrs'] = {'depth': 2.1, 'area': 0.015}
        drawn = {**dets.detection(box=[29, 9, 59, 39], label='face'), 'manual': True}
        drawn['attrs'] = {'depth': 2.0, 'area': 0.015}
        doc['frames'][0]['d'] += [twin, drawn]
        plan = [{'concept': 'face', 'by': ['k']},
                {'concept': 'face', 'by': ['k'], 'except': True, 'from': 'face', 'rank': 'nearest'}]
        self.assertEqual([30, 31], self._spared_boxes(doc, plan), 'both detections ; the zone drawn by hand stays')

    def test_another_class_spares_only_when_it_is_found_for_sure_at_the_same_place(self):
        plan = [{'concept': 'person', 'by': ['k']}, {'concept': 'child', 'by': ['s'], 'except': True, 'from': 'person'}]
        for conf, sharp in ((0.9, 1), (0.2, 0)):
            doc = self._people()
            doc['frames'][0]['d'].append(dets.detection(box=[2, 0, 98, 198], label='child', conf=conf))
            kept = [d for d in dets.within_request(doc, plan)['frames'][0]['d']]
            with self.subTest(conf=conf):
                self.assertEqual(2 - sharp, len([d for d in kept if d['label'] == 'person']))
                self.assertNotIn('child', {d['label'] for d in kept}, 'searched to spare, never blurred for itself')

    @staticmethod
    def _objects_at(*objects, media='image', **doc):
        """One image : `(label, box, attrs, other keys)`."""
        out = dets.new_document(media=media, width=400, height=200)
        out.update(doc)
        dets.add(out, 0, [{**dets.detection(box=box, label=label), **({'attrs': attrs} if attrs else {}), **more}
                          for label, box, attrs, more in objects])
        return out

    def _sharp(self, doc, plan, label='person'):
        blurred = {id(d) for f in dets.within_request(doc, plan)['frames'] for d in f['d']}
        return [(f['i'], d['box'][0]) for f in doc['frames'] for d in f['d']
                if d['label'] == label and id(d) not in blurred]

    def test_nobody_is_left_sharp_on_a_doubt(self):
        """The review of 2026-12-03 : seven ways to leave somebody sharp without a proof. Each case, and the
        neighbour where the proof is there."""
        A, B = [0, 0, 100, 200], [200, 0, 300, 200]
        RED, BLUE = {'color': 'red', 'color_sure': True}, {'color': 'blue', 'color_sure': True}
        asked = lambda concept, **spare: [                                                      # noqa: E731
            {'concept': concept, 'by': ['k']},
            {'concept': concept, 'by': ['k'], 'except': True, 'from': concept, **spare}]
        child = [{'concept': 'person', 'by': ['k']}, {'concept': 'child', 'by': ['s'], 'except': True, 'from': 'person'}]
        of_child = asked('face', of={'concept': 'child'}) + [{'concept': 'child', 'by': ['s'], 'owner': True}]
        faces = [('face', [30, 10, 60, 40], None, {}), ('face', [230, 10, 260, 40], None, {})]
        red_nearest = asked('person', attrs={'color': 'red'}, rank='nearest')
        near = lambda attrs: self._objects_at(('person', A, {**attrs, 'depth': 1.0}, {}),            # noqa: E731
                                         ('person', B, {**RED, 'depth': 9.0}, {}))
        cases = [
            ('a holder found without assurance', of_child, 'face',
             self._objects_at(*faces, ('child', A, None, {'conf': 0.3})), []),
            ('the holder found for sure', of_child, 'face', self._objects_at(*faces, ('child', A, None, {})), [30]),
            ('a model that does not score its boxes', child, 'person',
             self._objects_at(('person', A, None, {}), ('person', B, None, {}), ('child', A, None, {'scored': False})), []),
            ('an unmeasured exception that spares the whole scene', child, 'person',
             self._objects_at(*[(label, box, None, {}) for box in (A, B) for label in ('person', 'child')]), []),
            ('the nearest may be the red one : the second does not take its place', red_nearest, 'person',
             near({'color': 'red'}), []),
            ('the nearest is blue for sure', red_nearest, 'person', near(BLUE), [200]),
            ('a neighbour of another colour, half covered', asked('person', attrs={'color': 'red'}), 'person',
             self._objects_at(('person', A, RED, {}), ('person', [10, 0, 110, 200], BLUE, {})), [0]),
            ('a neighbour nothing was read on, half covered', asked('person', attrs={'color': 'red'}), 'person',
             self._objects_at(('person', A, RED, {}), ('person', [25, 0, 125, 200], None, {})), [0]),
            ('the same one, seen by two detectors', asked('person', attrs={'color': 'red'}), 'person',
             self._objects_at(('person', A, RED, {}), ('person', [5, 0, 105, 200], None, {})), [0, 5]),
            ('a zone drawn by hand under the name of what is spared', child, 'child',
             self._objects_at(('person', A, None, {}), ('child', B, None, {'manual': True})), []),
        ]
        for name, plan, label, doc, expected in cases:
            with self.subTest(name):
                self.assertEqual(expected, [x for _i, x in self._sharp(doc, plan, label)])

    def test_in_a_video_a_proof_does_not_pass_from_one_person_to_the_next(self):
        RED, BLUE = {'color': 'red', 'color_sure': True}, {'color': 'blue', 'color_sure': True}
        red = [{'concept': 'person', 'by': ['k']},
               {'concept': 'person', 'by': ['k'], 'except': True, 'from': 'person', 'attrs': {'color': 'red'}}]
        video = dets.new_document(media='video', width=300, height=200, fps=25)
        for index in range(10):
            dets.add(video, index, [{**dets.detection(box=[0, 0, 50, 100], label='person', track=1),
                                     'attrs': RED if index < 6 else BLUE}])
        self.assertEqual(list(range(6)), [i for i, _x in self._sharp(video, red)], 'the track changed person')

        # A proof that is simply never SEEN again : nothing denies it, but the track may be somebody else's by now.
        face = {'concept': 'face', 'by': ['k']}
        child = [face, {'concept': 'face', 'by': ['k'], 'except': True, 'from': 'face', 'of': {'concept': 'child'}}]
        for name, plan, label in (('colour', red, 'person'), ('relation', child, 'face')):
            gone = dets.new_document(media='video', width=300, height=200, fps=10)
            for index in range(50):
                seen = index < 30
                one = dets.detection(box=[0, 0, 50, 100], label=label, track=1)
                alone = dets.detection(box=[200, 0, 250, 100], label=label, track=2)
                with_it = [dets.detection(box=[0, 0, 50, 100], label='child', track=3)] if name != 'colour' and seen else []
                dets.add(gone, index, [{**one, **({'attrs': RED} if name == 'colour' and seen else {})}, alone, *with_it])
            with self.subTest(proof=name):
                self.assertEqual([(i, 0) for i in range(40)], self._sharp(gone, plan, label), 'one second after, no more')
        # Once a second at 29.97 images a second is one image out of 30 : one misread image does not make it blink.
        for fps in (29.97, 0):
            sparse = dets.new_document(media='video', width=300, height=200, fps=fps)
            sparse['decimation'] = 30
            for index in range(12):
                dets.add(sparse, index * 30, [{**dets.detection(box=[0, 0, 50, 100], label='person', track=1),
                                               **({'attrs': RED} if index % 4 != 2 else {})},
                                              dets.detection(box=[200, 0, 250, 100], label='person', track=2)])
            self.assertEqual(12, len(self._sharp(sparse, red)))

    def test_a_plane_taken_from_another_image_proves_nothing_on_this_one(self):
        """The depth is measured once a second : between two measures an object takes ITS plane. A track that goes
        to somebody else in the background stayed sharp for ever, the inherited plane proving it on each image."""
        from wama.common.utils import detection_attributes as attributes
        front = [{'concept': 'face', 'by': ['k']},
                 {'concept': 'face', 'by': ['k'], 'except': True, 'from': 'face', 'attrs': {'plane': 'foreground'}}]
        doc = dets.new_document(media='video', width=300, height=200, fps=10)
        for index in range(70):
            dets.add(doc, index, [dets.detection(box=[0, 0, 50, 50], label='face', track=1),
                                  dets.detection(box=[200, 0, 250, 50], label='face', track=2)])
        maps = []

        def depth(_image):
            out = np.full((200, 300), 5.0)
            out[:50, :50] = 2.0 if len(maps) < 4 else 9.0            # in front on images 0 to 30, behind from 40 on
            out[:50, 200:250] = 9.0
            maps.append(out)
            return out
        qualified = attributes.qualify(doc, ((i, np.zeros((200, 300, 3), np.uint8)) for i in range(70)), color=False, size=False,
                               depth=depth, depth_every=10)
        self.assertEqual([(i, 0) for i in range(41)], self._sharp(qualified, front, 'face'))
        # One image out of 4 analysed at 10 images a second : still measured each second, the exception never blinks.
        sparse = dets.new_document(media='video', width=300, height=200, fps=10)
        sparse['decimation'] = 4
        for index in range(0, 80, 4):
            dets.add(sparse, index, [dets.detection(box=[0, 0, 50, 50], label='face', track=1),
                                     dets.detection(box=[200, 0, 250, 50], label='face', track=2)])
        measured = []

        def near_and_far(_image):
            measured.append(1)
            out = np.full((200, 300), 9.0)
            out[:50, :50] = 2.0
            return out
        qualified = attributes.qualify(sparse, ((i, np.zeros((200, 300, 3), np.uint8)) for i in range(0, 80, 4)),
                                       color=False, size=False, depth=near_and_far, depth_every=10)
        self.assertEqual(7, len(measured), 'images 0, 12, 24… 72, not 0, 20, 40, 60')
        self.assertEqual(20, len(self._sharp(qualified, front, 'face')))

        ranked = lambda rank: [{'concept': 'face', 'by': ['k']},                                # noqa: E731
                               {'concept': 'face', 'by': ['k'], 'except': True, 'from': 'face', 'rank': rank}]
        two = dets.new_document(media='video', width=300, height=200, fps=1)
        for index, (x, depth, area) in enumerate(((0, 6.0, 0.0002), (200, 4.0, 0.0002))):
            dets.add(two, index, [{**dets.detection(box=[x, 0, x + 20, 20], label='face', track=index),
                                   'attrs': {'depth': depth, 'area': area}}])
        self.assertEqual([], self._sharp(two, ranked('nearest'), 'face'),
                         'depths that are not metres are not compared from one image to another')
        self.assertEqual([(1, 200)], self._sharp(dict(two, depth_metric=True), ranked('nearest'), 'face'))
        self.assertEqual([], self._sharp(two, ranked('smallest'), 'face'), 'two people, equal, never together')

    def test_in_a_video_the_exception_is_judged_on_the_whole_object(self):
        """The nearest of the VIDEO : when it leaves the picture, the next one is not spared in turn ;
        and an image where a colour is misread leaves nobody sharp."""
        FACES = {'concept': 'face', 'by': ['k']}
        doc = dets.new_document(media='video', width=300, height=200, fps=2)
        doc['depth_metric'] = True
        for index in range(6):
            near = dets.detection(box=[0, 0, 50, 50], label='face', track=1)
            far = dets.detection(box=[100, 0, 150, 50], label='face', track=2)
            near['attrs'] = {'depth': 2.0, 'color': 'red', 'color_sure': True}
            far['attrs'] = {'depth': 5.0, 'color': 'red' if index in (0, 5) else 'blue', 'color_sure': True}
            dets.add(doc, index, [near, far] if index < 4 else [far])
        spare = lambda **asked: {'concept': 'face', 'by': ['k'], 'except': True, 'from': 'face', **asked}  # noqa: E731
        self.assertEqual([0] * 4, self._spared_boxes(doc, [FACES, spare(rank='nearest')]))
        self.assertEqual([0] * 4, self._spared_boxes(doc, [FACES, spare(attrs={'color': 'red'})]))
        self.assertEqual([100] * 6, self._spared_boxes(doc, [FACES, spare(attrs={'color': 'blue'})]),
                         'blue on most of its images : spared on all, without flicker')

    def test_inverted_only_what_is_proven_stays_sharp(self):
        """Fabien, 2026-12-04 : « ne laisser net que ce qui est prouvé ». Under « Inverser » the selection STAYS
        SHARP : an object proves that it answers, an exception takes out whatever MAY answer it."""
        A, B, C = [0, 0, 60, 200], [100, 0, 160, 200], [200, 0, 260, 200]
        RED, BLUE = {'color': 'red', 'color_sure': True}, {'color': 'blue', 'color_sure': True}
        ask = lambda concept='person', **more: {'concept': concept, 'by': ['k'], **more}          # noqa: E731
        spare = lambda **more: ask(**{'except': True, 'from': 'person', **more})                  # noqa: E731
        paul = {'concept': 'Paul', 'by': [], 'except': True, 'from': 'face', 'void': 'somebody'}   # what the router gives
        owner = lambda concept: ask(concept, owner=True)                                          # noqa: E731
        red, of_red = {'color': 'red'}, {'of': {'concept': 'person', 'attrs': {'color': 'red'}}}
        faces = [('face', [10, 10, 40, 40], None, {}), ('face', [110, 10, 140, 40], None, {}),
                 ('face', [210, 10, 240, 40], None, {})]
        people = lambda *attrs: [('person', box, one, {}) for box, one in zip((A, B, C), attrs)]  # noqa: E731
        near = [{'depth': 2.0}, {'depth': 5.0}, None]
        cases = [     # name, plan, objects, what stays sharp : as a request (blurred), inverted (proven)
            ('a bare request has nothing to prove', [ask()], people(RED, BLUE, None), [0, 100, 200], [0, 100, 200]),
            ('a colour', [ask(attrs=red)], people(RED, BLUE, None), [0, 200], [0]),
            ('a colour that may be the wall', [ask(attrs=red)], people(RED, {'color': 'red'}, BLUE), [0, 100], [0]),
            ('two requests add up', [ask(attrs=red), ask(attrs={'color': 'blue'})], people(RED, BLUE, None),
             [0, 100, 200], [0, 100]),
            ('a rank', [ask(rank='nearest')], people(*near[:2]), [0], [0]),
            ('a rank, one of them unmeasured', [ask(rank='nearest')], people(*near), [0, 100, 200], []),
            ('a relation', [ask('face', **of_red), owner('person')], faces + people(RED, BLUE, None), [10, 210], [10]),
            ('a relation, nobody holds it', [ask('face', **of_red), owner('person')], faces + people(RED), [10, 110, 210], [10]),
            ('the only ones there, all held for sure', [ask('face', of={'concept': 'child'}), owner('child')],
             faces[:2] + [('child', A, None, {}), ('child', B, None, {})], [10, 110], [10, 110]),
            ('except a colour', [ask(), spare(attrs=red)], people(RED, BLUE, None), [100, 200], [100]),
            ('except a rank', [ask(), spare(rank='nearest')], people(*near[:2]), [100], [100]),
            ('except a rank, one unmeasured : he may be the one, he who has somebody before him is not',
             [ask(), spare(rank='nearest')], people(*near), [0, 100, 200], [100]),
            ('except a rank, seen by two detectors', [ask(), spare(rank='largest')],
             [('person', A, {'area': 0.2}, {}), ('person', [2, 0, 60, 200], {'area': 0.19}, {}), ('person', B, {'area': 0.1}, {})],
             [100], [100]),
            ('except somebody WAMA does not know', [ask('face'), paul], faces[:2], [10, 110], []),
            ('except a class nobody searched', [ask(), spare(concept='child', by=[])], people(None, None), [0, 100], []),
            ('except another class, found with little assurance', [ask(), spare(concept='child')],
             people(None, None) + [('child', A, None, {'conf': 0.2})], [0, 100], [100]),
            ('except a class that CONTAINS them', [ask('face'), {**spare(concept='child'), 'from': 'face'}],
             faces[:2] + [('child', A, None, {})], [10, 110], [110]),
            ('except the faces of a class that is not there',
             [ask('face'), {**ask('face'), 'except': True, 'from': 'face', 'of': {'concept': 'child'}}, owner('child')],
             faces[:2] + [('child', A, None, {'conf': 0.3})], [10, 110], [110]),
            ('except the faces of somebody in red : whoever holds this one was missed',
             [ask('face'), {**ask('face', **of_red), 'except': True, 'from': 'face'}, owner('person')],
             faces[:2] + [('person', B, BLUE, {})], [10, 110], [110]),
            ('a zone drawn by hand', [ask(attrs=red)], [('person', A, None, {'manual': True})], [0], [0]),
        ]
        for name, plan, objects, as_request, inverted in cases:
            doc = self._objects_at(*objects)
            for sharp, expected in ((False, as_request), (True, inverted)):
                with self.subTest(name, sharp=sharp):
                    kept = [d['box'][0] for f in dets.within_request(doc, plan, sharp=sharp)['frames'] for d in f['d']]
                    self.assertEqual(expected, kept)
        # The settings of the card, the same rule : what was not measured does not stay sharp.
        doc = dict(self._objects_at(*people({**RED, 'depth': 2.0}, {**BLUE, 'depth': 30.0}, None),
                                    ('person', [300, 0, 360, 200], None, {'manual': True})), depth_metric=True)
        boxes = lambda out: [d['box'][0] for f in out['frames'] for d in f['d']]                  # noqa: E731
        self.assertEqual([100, 200, 300], boxes(dets.without_attributes(doc, {'color': ['red']})))
        self.assertEqual([100, 300], boxes(dets.without_attributes(doc, {'color': ['red']}, sharp=True)))
        self.assertEqual([0, 200, 300], boxes(dets.within_depth_span(doc, {'low': 0.5, 'high': 10})))
        self.assertEqual([0, 300], boxes(dets.within_depth_span(doc, {'low': 0.5, 'high': 10}, sharp=True)))
        wall = self._objects_at(*people({'color': 'blue'}))
        self.assertEqual([], dets.without_attributes(wall, {'color': ['red']}, sharp=True)['frames'], 'blue : the wall, maybe')
        unread = self._objects_at(*people(None, None), ('person', C, None, {'manual': True}))
        self.assertEqual([200], boxes(dets.within_depth_span(unread, {'low': 0.5, 'high': 10}, sharp=True)))
        self.assertIs(unread, dets.within_depth_span(unread, {}, sharp=True), 'no span : nothing to prove')

    def test_inverted_in_a_video_a_denied_passage_is_not_deduced_back(self):
        """The track goes to somebody in blue for a while : neither these images nor the ones around them are
        filled by the interpolation, which would show them."""
        RED, BLUE = {'color': 'red', 'color_sure': True}, {'color': 'blue', 'color_sure': True}
        doc = dets.new_document(media='video', width=300, height=200, fps=25)
        for index in [*range(10), *range(12, 16), *range(18, 40)]:
            dets.add(doc, index, [{**dets.detection(box=[0, 0, 50, 100], label='person', track=1),
                                   'attrs': BLUE if 12 <= index < 16 else RED}])
        bare_person = [{'concept': 'person', 'by': ['k']}]
        red = [{'concept': 'person', 'by': ['k'], 'attrs': {'color': 'red'}}]
        chosen = dets.within_request(doc, red, sharp=True)
        self.assertEqual([*range(10), *range(18, 40)], [f['i'] for f in chosen['frames']])
        fill = dict(interpolate=True, max_gap=20)
        self.assertEqual(list(range(40)), sorted(i for i, d in dets.by_frame(chosen, **fill).items() if d))
        images = lambda out: sorted(i for i, d in out.items() if d)                               # noqa: E731
        self.assertEqual([*range(10), *range(18, 40)], images(dets.by_frame(chosen, sharp_from=doc, **fill)))
        # An image the detector missed, the proof on both sides : filled, as always.
        hole = dict(doc, frames=[f for f in doc['frames'] if f['i'] not in (5, 12, 13, 14, 15)])
        chosen = dets.within_request(hole, red, sharp=True)
        self.assertEqual(list(range(40)), images(dets.by_frame(chosen, sharp_from=hole, **fill)))
        # Somebody else at the same place, or a zone the user took out : not shown either.
        crossed = dets.new_document(media='video', width=300, height=200, fps=25)
        for index in range(20):
            dets.add(crossed, index, [{**dets.detection(box=[0, 0, 50, 100], label='person', track=2 if 8 <= index < 12 else 1),
                                       'attrs': BLUE if 8 <= index < 12 else RED}])
        chosen = dets.within_request(crossed, red, sharp=True)
        self.assertEqual([*range(8), *range(12, 20)], images(dets.by_frame(chosen, sharp_from=crossed, **fill)))
        by_hand = dets.apply_corrections(crossed, {'removed': [{'i': i, 'box': [0, 0, 50, 100]} for i in range(14, 17)]})
        chosen = dets.within_request(by_hand, red, sharp=True)
        self.assertEqual([*range(8), 12, 13, 17, 18, 19], images(dets.by_frame(chosen, sharp_from=crossed, **fill)))
        # One image analysed out of 25 : two images read blue are two seconds of somebody else.
        sparse = dets.new_document(media='video', width=300, height=200, fps=25)
        sparse['decimation'] = 25
        for index in range(0, 250, 25):
            dets.add(sparse, index, [{**dets.detection(box=[0, 0, 50, 100], label='person', track=1),
                                      'attrs': BLUE if index in (100, 125) else RED}])
        shown = images(dets.by_frame(dets.within_request(sparse, red, sharp=True), sharp_from=sparse, **fill))
        self.assertEqual([*range(0, 76), *range(150, 226)], shown)
        # A track at 2 m, then at 30 m ; a colour unread on some images ; depths that are not metres.
        moved = dict(dets.new_document(media='video', width=300, height=200, fps=10), depth_metric=True)
        for index in range(0, 100):
            dets.add(moved, index, [{**dets.detection(box=[0, 0, 50, 100], label='person', track=1), 'attrs': {
                'depth': 2.0 if index < 60 else 30.0, **(RED if index % 5 else {'color': 'brown'})}}])
        near = {'low': 0.5, 'high': 10}
        self.assertEqual(50, dets.count(dets.within_depth_span(moved, near, sharp=True)), 'one second before it is seen away')
        self.assertEqual(100, dets.count(dets.within_depth_span(moved, near)), 'the whole object, when it is blurred')
        relative = dets.new_document(media='video', width=300, height=200, fps=25)
        for index in range(4):
            dets.add(relative, index, [{**dets.detection(box=[x, 0, x + 50, 100], label='person', track=x), 'attrs': {'depth': depth}}
                                       for x, depth in ((0, 2.0), (100, 30.0))])
        half = {'low': 0, 'high': 50, 'unit': '%'}
        self.assertEqual([4, 0], [dets.count(dets.within_depth_span(relative, half, sharp=sharp)) for sharp in (False, True)])
        self.assertEqual(0, dets.count(dets.without_attributes(moved, {'color': ['red']}, sharp=True)), 'never on one image')
        # « Except the nearest » : whoever comes first on an image may be meant ; a brief passer-by was never measured.
        people = dets.new_document(media='video', width=300, height=200, fps=25)
        for index in range(66):
            here = [(1, 2.0), (2, 5.0)] if index < 50 else [(3, None)] if index >= 60 else []
            dets.add(people, index, [{**dets.detection(box=[track * 60, 0, track * 60 + 50, 100], label='person', track=track),
                                      **({'attrs': {'depth': depth}} if depth else {})} for track, depth in here])
        nearest = bare_person + [{**bare_person[0], 'except': True, 'from': 'person', 'rank': 'nearest'}]
        for metric, sharp in ((True, {'2'}), (False, set())):       # not metres : nothing says who is the nearest
            kept = dets.within_request(dict(people, depth_metric=metric), nearest, sharp=True)
            self.assertEqual(sharp, {d['track'] for f in kept['frames'] for d in f['d']})
        # Nothing says it is the same one but its place, or it goes on beyond what was seen : not shown.
        bare = [{'concept': 'person', 'by': ['k']}]
        for decimation, seen, as_blur, as_sharp in ((1, (2, 6), range(0, 10), (2, 6)), (4, (4, 8), range(1, 12), range(4, 9))):
            loose = dets.new_document(media='video', width=300, height=200, fps=25)
            loose['frame_count'], loose['decimation'] = 40, decimation
            for index in seen:
                dets.add(loose, index, [dets.detection(box=[0, 0, 50, 100], label='person')])
            kept = dets.within_request(loose, bare, sharp=True)
            with self.subTest(decimation=decimation):
                self.assertEqual(list(as_blur), images(dets.by_frame(kept, max_extrapolation=3, **fill)))
                self.assertEqual(list(as_sharp), images(dets.by_frame(kept, max_extrapolation=3, sharp_from=loose, **fill)))
        # Except the red one : the one it goes to, red on some images, does not stay sharp there.
        spare = [{'concept': 'person', 'by': ['k']},
                 {'concept': 'person', 'by': ['k'], 'except': True, 'from': 'person', 'attrs': {'color': 'blue'}}]
        self.assertEqual([], dets.within_request(doc, spare, sharp=True)['frames'], 'blue on four images : it may be the one')

    def test_a_request_without_exception_never_reaches_the_new_path(self):
        doc = self._people()
        plan = [{'concept': 'face', 'by': ['k'], 'rank': 'nearest'}]
        with mock.patch.object(dets, '_spared', side_effect=AssertionError('reached')):
            dets.within_request(doc, plan)

    def test_a_rank_follows_the_object_not_a_noisy_image(self):
        """With a track, or without (the chain of its links, `object_keys` — SEQ08-01 has none)."""
        asked = [{'concept': 'face', 'by': ['k'], 'rank': 'nearest'}]
        for tracks in ((1, 2), (None, None)):
            doc = dets.new_document(media='video', width=300, height=200, fps=25)
            for index, (depth_a, depth_b) in enumerate(((2.0, 5.0), (2.0, 5.0), (6.0, 3.0))):
                a = dets.detection(box=[0, 0, 50, 50], label='face', track=tracks[0])
                b = dets.detection(box=[100, 0, 150, 50], label='face', track=tracks[1])
                a['attrs'], b['attrs'] = {'depth': depth_a}, {'depth': depth_b}
                dets.add(doc, index, [a, b])
            with self.subTest(tracks=tracks):
                nearest = dets.within_request(doc, asked)
                self.assertEqual([[0], [0], [0]], [[d['box'][0] for d in f['d']]
                                                   for f in nearest['frames']],
                                 'the left face is the nearest by its median, even on the image '
                                 'where it measures farther')
                loose = dets.within_request({**doc, 'frames': doc['frames'][2:]}, asked)
                self.assertEqual([100], [d['box'][0] for d in loose['frames'][0]['d']],
                                 'alone on its image, the measure of the image decides')

class PlaceInTheImageTest(SimpleTestCase):
    """WHERE an object is in the image (2026-12-05, `ROADMAP §17bis`) : its centre — the centre of its
    SURFACE when it has an outline (`shape_centre`) — in % of the image ; a ZONE of the image
    (`within_zone`) and the ranks of place (« the second rightmost person »). Fabien's decisions of the
    same day : judged on the image where the selection is set, then FOLLOWED ; an object that is not
    there, or that only enters the zone later, is not taken."""

    def test_the_centre_of_a_shape_is_the_centre_of_its_surface(self):
        from wama_data.functions.geometry.shapes import shape_centre
        self.assertEqual((15.0, 25.0), shape_centre(None, [10, 20, 20, 30]), 'no outline : the box')
        square = [[0, 0], [10, 0], [10, 10], [0, 10]]
        self.assertEqual((5.0, 5.0), shape_centre([square], [0, 0, 100, 100]), 'the outline wins over the box')
        arm = [[90, 4], [100, 4], [100, 5], [90, 5]]                  # a crumb far on the right, 10 px²
        x, _y = shape_centre([square, arm])
        self.assertAlmostEqual((100 * 5 + 10 * 95) / 110, x, places=6,
                               msg='each piece weighs its area : 13, where the centre of their box is at 50')
        reversed_arm = list(reversed(arm))
        self.assertEqual(shape_centre([square, arm]), shape_centre([square, reversed_arm]),
                         'each piece weighs its area, whatever the way it is drawn')
        self.assertEqual((5.0, 0.0), shape_centre([[[0, 0], [10, 0]]]), 'a line without area : its points')
        self.assertIsNone(shape_centre(None, None))

    def _walkers(self):
        """A video : three people walking from left to right, a fourth one entering at the 3rd image,
        a manual zone ; 1 image per second."""
        doc = dets.new_document(media='video', width=100, height=100, fps=1, frame_count=4)
        for i in range(4):
            found = [dets.detection(box=[x + 20 * i, 40, x + 10 + 20 * i, 60], label='person', track=name)
                     for x, name in ((0, 'a'), (30, 'b'), (60, 'c'))]
            if i >= 2:
                found.append(dets.detection(box=[1, 40, 11, 60], label='person', track='late'))
            dets.add(doc, i, found)
        doc['frames'][0]['d'].append({**dets.detection(box=[0, 0, 5, 5], label='person'), 'manual': True})
        return doc

    def _tracks(self, doc):
        return sorted({d.get('track', 'manual') for f in doc['frames'] for d in f['d']})

    def test_a_zone_takes_the_objects_in_it_on_the_image_where_it_is_set_and_follows_them(self):
        doc = self._walkers()
        right = {'low': 50, 'high': 100, 'time': 0}
        kept = dets.within_zone(doc, right)
        self.assertEqual(['c', 'manual'], self._tracks(kept), 'only « c » is on the right at 0 s')
        self.assertEqual(4, sum(d.get('track') == 'c' for f in kept['frames'] for d in f['d']),
                         'followed on every image, even where it leaves the zone')
        self.assertEqual(['b', 'c', 'manual'], self._tracks(dets.within_zone(doc, {'low': 50, 'high': 100, 'time': 1})),
                         'set at 1 s : « b » has entered by then')
        self.assertEqual(['late', 'manual'], self._tracks(dets.within_zone(doc, {'low': 0, 'high': 20, 'time': 2})),
                         'counter-proof : « late » is there at 2 s, « a » has left')
        self.assertEqual(['a', 'b', 'manual'],
                         self._tracks(dets.within_zone(doc, {'low': 50, 'high': 100, 'time': 0, 'outside': True})),
                         'inverted : outside of the span')
        self.assertEqual(['b', 'manual'], self._tracks(dets.within_zone(doc, {'low': 20, 'high': 60, 'time': 0})),
                         'a closed span')
        self.assertEqual(['manual'], self._tracks(dets.within_zone(doc, {'low': 50, 'high': 100}, {'low': 0, 'high': 30})),
                         'the zone is the rectangle of both spans : nobody is that high')
        self.assertEqual(['manual'], self._tracks(dets.within_zone(doc, {'low': 50, 'high': 100, 'time': 9})),
                         'no image read at 9 s : nobody is taken')
        self.assertIs(doc, dets.within_zone(doc, {}, {}), 'no zone : the document itself')

    def test_without_an_image_each_object_is_judged_on_its_first_image(self):
        doc = self._walkers()
        self.assertEqual(['c', 'manual'], self._tracks(dets.within_zone(doc, {'low': 50, 'high': 100})),
                         '« late » first appears on the left : not taken')
        self.assertEqual(['a', 'late', 'manual'], self._tracks(dets.within_zone(doc, {'low': 0, 'high': 20})))

    def test_a_rank_of_place_is_chosen_on_the_reference_image_then_followed(self):
        doc = self._walkers()
        asked = [{'concept': 'person', 'by': ['k'], 'rank': 'rightmost', 'nth': 2}]
        self.assertEqual(['b', 'manual'], self._tracks(dets.within_request(dict(doc, reference_time=0), asked)),
                         'the second from the right at 0 s, followed')
        self.assertEqual(['b', 'manual'], self._tracks(dets.within_request(doc, asked)),
                         'without an image : each at its first image, « late » first seen on the left')
        self.assertEqual(['a', 'manual'], self._tracks(dets.within_request(
            dict(doc, reference_time=2), [{'concept': 'person', 'by': ['k'], 'rank': 'leftmost', 'nth': 2}])),
            'at 2 s, « late » is the leftmost, « a » the second')
        self.assertEqual(['b', 'c', 'manual'], self._tracks(dets.within_request(
            dict(doc, reference_time=0), [{'concept': 'person', 'by': ['k'], 'rank': 'rightmost', 'count': 2}])),
            'the two rightmost')
        sharp = dets.within_request(dict(doc, reference_time=0), asked, sharp=True)
        self.assertEqual(['b', 'manual'], self._tracks(sharp), 'kept sharp (Inverser) : the same, proven by geometry')
        leftmost = [{'concept': 'person', 'by': ['k'], 'rank': 'leftmost'}]
        self.assertEqual(['a', 'manual'], self._tracks(dets.within_request(doc, leftmost)),
                         'without an image, « a » and « late » overlap on two DIFFERENT images : two people, '
                         'never one — « late » is one pixel to the right')
        self.assertEqual(['late', 'manual'], self._tracks(dets.within_request(doc, [dict(leftmost[0], nth=2)])))

    def test_equal_places_share_their_rank(self):
        """Two people one above the other are as much on the left : both are « the leftmost » (the doubt
        keeps, like equal measures of the other ranks, `_ranked_first`), and the next one is the 2nd."""
        doc = dets.new_document(media='image', width=100, height=100)
        dets.add(doc, 0, [dets.detection(box=[0, 0, 10, 10], label='person'),
                          dets.detection(box=[0, 50, 10, 60], label='person'),
                          dets.detection(box=[50, 0, 60, 10], label='person')])
        ask = {'concept': 'person', 'by': ['k'], 'rank': 'leftmost'}
        boxes = lambda kept: sorted(d['box'][:2] for f in kept['frames'] for d in f['d'])  # noqa: E731
        self.assertEqual([[0, 0], [0, 50]], boxes(dets.within_request(doc, [ask])))
        self.assertEqual([[50, 0]], boxes(dets.within_request(doc, [dict(ask, nth=2)])))

    def test_a_video_without_a_frame_rate_has_no_reference_image(self):
        doc = self._walkers()
        self.assertEqual(1, dets.reference_frame(doc, 1))
        self.assertIsNone(dets.reference_frame(dict(doc, fps=0), 1), 'a time that no frame rate translates')

    def test_two_detectors_seeing_the_same_person_make_one_place(self):
        doc = dets.new_document(media='image', width=100, height=100)
        dets.add(doc, 0, [dets.detection(box=[80, 0, 100, 50], label='person'),
                          dets.detection(box=[81, 0, 100, 50], label='person'),     # its twin
                          dets.detection(box=[40, 0, 60, 50], label='person'),
                          dets.detection(box=[0, 0, 20, 50], label='person')])
        kept = dets.within_request(doc, [{'concept': 'person', 'by': ['k'], 'rank': 'rightmost', 'nth': 2}])
        self.assertEqual([[40, 0, 60, 50]], [d['box'] for d in kept['frames'][0]['d']])

    def test_a_request_reads_the_number_and_the_side_of_a_rank(self):
        from wama.common.utils.detection_attributes import measures_of, read_request
        for said, expected in {
            'the second rightmost person': {'phrase': 'person', 'rank': 'rightmost', 'nth': 2},
            '2nd person from the right': {'phrase': 'person', 'rank': 'rightmost', 'nth': 2},
            'person from the left': {'phrase': 'person', 'rank': 'leftmost'},
            'two nearest cars': {'phrase': 'cars', 'rank': 'nearest', 'count': 2},
            'first topmost face': {'phrase': 'face', 'rank': 'topmost'},
            'two faces': {'phrase': 'two faces'},
            'car from the left lane': {'phrase': 'car from the left lane'},
            # The rank of an OWNER stays with the owner : the face is not ranked.
            'face of the second person from the right': {'phrase': 'face', 'of': 'second person from the right'},
            '² rightmost person': {'phrase': '² rightmost person'},
        }.items():
            with self.subTest(said=said):
                self.assertEqual(expected, read_request(said))
        self.assertEqual(set(), measures_of({'concept': 'person', 'rank': 'rightmost'}),
                         'a place is read on the geometry : nothing to measure')

    def test_a_rank_number_counts_from_the_first(self):
        doc = dets.new_document(media='image', width=300, height=100)
        dets.add(doc, 0, [{**dets.detection(box=[x, 0, x + 10, 10], label='car'), 'attrs': {'depth': depth}}
                          for x, depth in ((0, 5.0), (100, 2.0), (200, 9.0))])
        second = dets.within_request(doc, [{'concept': 'car', 'by': ['k'], 'rank': 'nearest', 'nth': 2}])
        self.assertEqual([0], [d['box'][0] for d in second['frames'][0]['d']])
        self.assertEqual([], dets.within_request(doc, [{'concept': 'car', 'by': ['k'], 'rank': 'nearest',
                                                        'nth': 4}])['frames'], 'no fourth : none')
