"""Raccords visuels des pistes (2026-12-31) — la passe, sa règle, et ce que le tracking 360° en lit."""
import os
import tempfile
from types import SimpleNamespace
from unittest import mock

import numpy as np
from django.test import SimpleTestCase, TestCase

from wama_lab.cam_analyzer.utils import track_links as tl


def car(track_id, x, y=100.0, size=40.0, **more):
    return {'track_id': track_id, 'bbox': [x, y, x + size, y + size], 'class_name': 'car', 'confidence': 0.6, **more}


def views(red, shape):
    """Une signature jouet : la couleur et la forme, chacune un vecteur normé."""
    return tl._unit(np.array([red, 1 - red], float)), tl._unit(np.array([shape, 1 - shape], float))


class CameraLinksTest(SimpleTestCase):
    """Quelles pistes d'une caméra se raccordent."""
    FPS = 12.0

    def _links(self, frames, looks=None):
        pieces = tl.camera_pieces(frames, self.FPS)
        asked = {}

        def sign(wanted):
            asked.update(wanted)
            return {(piece, end): (looks or {}).get(pieces[piece]['track_id'], views(1, 1))
                    for rows in wanted.values() for piece, end, _box in rows}
        root, report = tl.camera_links(pieces, self.FPS, sign)
        return {p['track_id']: pieces[r]['track_id'] for p, r in zip(pieces, root)}, report, asked

    def _cut(self, gap, second_x=None):
        """La piste 1 avance de 2 px par image ; la 2 commence `gap` images après sa fin, là où elle allait."""
        x = 100 + 2 * (9 + gap) if second_x is None else second_x
        return ([(f, [car(1, 100 + 2 * f)]) for f in range(10)]
                + [(9 + gap + k, [car(2, x + 2 * k)]) for k in range(10)])

    def test_an_overlapping_restart_is_joined_without_looking_at_it(self):
        joined, report, asked = self._links(self._cut(1), {1: views(1, 1), 2: views(0, 0)})
        self.assertEqual((joined[2], report['adjacent'], asked), (1, 1, {}))

    def test_after_a_hole_only_a_look_alike_is_joined(self):
        self.assertEqual(self._links(self._cut(20))[0][2], 1)
        self.assertEqual(self._links(self._cut(20), {1: views(1, 1), 2: views(0, 0)})[0][2], 2)

    def test_neither_too_late_nor_elsewhere_nor_another_kind(self):
        self.assertEqual(self._links(self._cut(36))[0][2], 1, '3 s tout juste')
        self.assertEqual(self._links(self._cut(37))[0][2], 2, 'plus de 3 s')
        self.assertEqual(self._links(self._cut(20, second_x=300))[0][2], 2, 'la piste allait ailleurs')
        frames = [(f, [{**d, 'class_name': 'person'} if d['track_id'] == 2 else d for d in ds]) for f, ds in self._cut(20)]
        self.assertEqual(self._links(frames)[0][2], 2, 'un piéton ne continue pas une voiture')

    def test_a_view_that_cannot_be_read_joins_nothing(self):
        pieces = tl.camera_pieces(self._cut(20), self.FPS)
        root, report = tl.camera_links(pieces, self.FPS, lambda wanted: {})
        self.assertEqual((root, report['unsigned']), ([0, 1], 1))

    def test_a_number_used_again_later_is_another_object(self):
        frames = self._cut(1) + [(500 + k, [car(1, 100)]) for k in range(5)]
        self.assertEqual(len(tl.camera_pieces(frames, self.FPS)), 3)

    def test_the_rule_needs_both_the_colour_and_the_shape(self):
        self.assertTrue(tl.looks_alike(0.95, 0.85))
        self.assertFalse(tl.looks_alike(0.60, 0.85))
        self.assertFalse(tl.looks_alike(0.95, 0.40))


class SignaturesTest(SimpleTestCase):

    def test_the_colour_is_read_at_the_centre_of_the_box(self):
        red, blue = np.zeros((2, tl.VIEW_PX, tl.VIEW_PX, 3), np.uint8)
        red[..., 2], blue[..., 0] = 200, 200
        framed = blue.copy()
        framed[24:104, 20:108] = red[24:104, 20:108]
        same, other = (float(tl.colour_signature(v) @ tl.colour_signature(red)) for v in (framed, blue))
        self.assertGreater(same, 0.999)
        self.assertLess(other, 0.7)

    def test_the_ends_are_read_on_the_right_images_and_a_tiny_box_is_left_out(self):
        import cv2
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, 'v.avi')
            out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*'MJPG'), 12, (160, 120))
            for f in range(90):
                out.write(np.full((120, 160, 3), 2 * f, np.uint8))
            out.release()
            seen = []

            def encode(batch):
                seen.extend(int(np.median(v)) for v in batch)
                return np.ones((len(batch), 2))
            signed = tl._signed_ends(path, {5: [(0, 1, [10, 10, 60, 60])], 80: [(1, 0, [10, 10, 60, 60]), (2, 0, [1, 1, 4, 4])],
                                            7: [(1, 1, [0, 0, 50, 50])]}, encode)
            self.assertEqual(set(signed), {(0, 1), (1, 0), (1, 1)})
            for got, frame in zip(seen, (5, 7, 80)):
                self.assertAlmostEqual(got, 2 * frame, delta=3)
            with self.assertRaises(InterruptedError):
                tl._signed_ends(path, {5: [(0, 1, [10, 10, 60, 60])]}, encode, cancelled=lambda: True)

    def test_the_encoder_gives_the_layer_before_the_classes(self):
        import torch

        class Head(torch.nn.Module):
            def __init__(self):
                super().__init__()
                self.linear = torch.nn.Linear(3, 5)

            def forward(self, x):
                return self.linear(x.mean((2, 3)))
        net = torch.nn.Module()
        net.model = torch.nn.Sequential(Head())
        net.forward = net.model.forward
        view = np.zeros((tl.VIEW_PX, tl.VIEW_PX, 3), np.uint8)
        view[..., 2] = 255                                                       # rouge, en BGR
        np.testing.assert_allclose(tl.classifier_encoder(SimpleNamespace(model=net))([view]), [[1, 0, 0]], atol=1e-6)


class ServedLinksTest(SimpleTestCase):
    """Ce que le tracking lit, et quand il ne lit rien."""
    ROWS = {'front': np.array([[1, 0, 9, 0, 100, 100, 140, 140], [2, 29, 38, 0, 158, 100, 198, 140]], float)}

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = self.settings(MEDIA_ROOT=folder.name)
        override.enable()
        self.addCleanup(override.disable)
        self.session = SimpleNamespace(id='links', user_id=1, results_summary={}, config={}, profile=None)

    def _links(self, second_box=(158, 100, 198, 140)):
        links = tl.TrackLinks(self.ROWS)
        links.recognise({'front': {0: [car(1, 100)], 29: [{**car(2, 0), 'bbox': list(second_box)}]}})
        return links

    def test_two_joined_tracks_share_one_chain_and_the_others_keep_their_number(self):
        links = self._links()
        first = links.key('front', 1, 0)
        self.assertEqual(first, links.key('front', 2, 29))
        self.assertEqual(first, links.key('front', 2, 33))
        self.assertEqual(links.key('front', 7, 3), 7)
        self.assertEqual(links.key('left', 1, 0), 1)
        self.assertEqual(links.key('front', 1, 400), 1, 'numéro repris plus loin')
        self.assertEqual(links.report(), {'expected': 2, 'recognised': 2})

    def test_links_of_a_former_detection_are_not_applied(self):
        links = self._links(second_box=(10, 10, 50, 50))
        self.assertEqual((links.key('front', 2, 29), links.key('front', 2, 30)), (2, 2))
        self.assertEqual(links.report()['recognised'], 1)

    def test_nothing_is_served_without_the_toggle_or_without_the_pass(self):
        on = {'visual_track_links': True}
        self.assertIsNone(tl.session_links(self.session, on), 'passe jamais jouée')
        os.makedirs(os.path.dirname(tl.links_path(self.session)))
        np.savez_compressed(tl.links_path(self.session), digest=np.array('abc'), **self.ROWS)
        self.assertIsNone(tl.session_links(self.session, {}))
        self.assertEqual(tl.session_links(self.session, on).expected, 2)
        self.assertEqual(tl.links_digest(self.session), 'abc')

    def test_a_trial_without_links_is_no_trial(self):
        from wama_lab.cam_analyzer.utils.flag_campaign import replay
        with self.assertRaisesMessage(ValueError, 'aucun raccord rangé'):
            replay(self.session, {'visual_track_links': True})

    def test_the_pass_stores_only_joined_tracks_and_a_failure_keeps_the_former_file(self):
        frames = CameraLinksTest()._cut(20) + [(300 + k, [car(5, 10)]) for k in range(5)]
        camera = SimpleNamespace(position='front', fps=12.0, video_file=SimpleNamespace(path='v.avi'))
        self.session.cameras = SimpleNamespace(all=lambda: SimpleNamespace(order_by=lambda _k: [camera]))
        rows = mock.MagicMock()
        rows.filter.return_value.order_by.return_value.values_list.return_value.iterator.side_effect = lambda chunk_size: iter(frames)
        signs = {(piece, end): views(1, 1) for piece in range(3) for end in (0, 1)}
        with mock.patch('wama_lab.cam_analyzer.models.DetectionFrame.objects', rows):
            with mock.patch.object(tl, '_signed_ends', lambda *a: signs):
                report = tl.link_session(self.session, encode=None)
            self.assertEqual(report['cameras']['front']['links'], 1)
            links = tl.session_links(self.session, {'visual_track_links': True})
            self.assertEqual(links.expected, 2, 'la piste 5, seule, ne se range pas')
            links.recognise({'front': dict(frames)})
            self.assertEqual(links.key('front', 1, 0), links.key('front', 2, 29))
            with mock.patch.object(tl, '_signed_ends', side_effect=RuntimeError('vidéo illisible')), \
                    self.assertRaises(RuntimeError):
                tl.link_session(self.session, encode=None)
        self.assertEqual(tl.links_digest(self.session), report['digest'])


class TrackingReadsTheLinksTest(SimpleTestCase):

    def test_every_chain_of_the_tracking_goes_through_the_links(self):
        """Une chaîne lue par son numéro brut, à un seul endroit, couperait ce que les autres raccordent."""
        from pathlib import Path
        from wama_lab.cam_analyzer.utils import multicam_tracker as mt
        source = Path(mt.__file__).read_text(encoding='utf-8')
        self.assertEqual(source.count('_chain_key('), 4, 'la définition et ses trois lecteurs')
        self.assertNotIn("(pos, d.get('track_id')) if", source)
        # `_links` nomme plus bas les recollements : le même nom effaçait le rapport des raccords (vu au rejeu du 31/12)
        self.assertEqual(source.count('_visual_links = '), 1)
        self.assertIn("continuity['links'] = _visual_links.report()", source)

    def test_the_toggle_is_born_off_and_the_pass_only_starts_when_named(self):
        from wama_lab.cam_analyzer.utils import pass_tracking as pt
        from wama_lab.cam_analyzer.utils.features import FEATURES, with_legacy
        self.assertFalse({f.key: f for f in FEATURES}['visual_track_links'].default)
        self.assertIs(with_legacy('global_tracking', {'range_correction': True}).get('visual_track_links'), False)
        self.assertTrue({p.key: p for p in pt.PASSES}['visual_track_links'].on_demand)
        self.assertIn('visual_track_links', pt.READ_UNDER_THEIR_TOGGLE)


class TrackingWithLinksTest(TestCase):
    """Le VRAI suivi 360° sur une petite scène : une voiture perdue 2,75 s, plus que ce que le suivi franchit seul."""
    GAP = 33

    @staticmethod
    def _parked(track_id, frame, right=4):
        """Une voiture garée à 30 m et `right` m sur la droite, vue par la navette qui s'en approche à 5 m/s."""
        away = 30 - 5 * frame / 12
        x, bottom, height = 192 + 134 * right / away, 124 + 210 * 2.4 / away, 210 * 1.5 / away
        return {**car(track_id, 0), 'distance_m': away, 'bbox': [x - height * .65, bottom - height, x + height * .65, bottom]}

    def setUp(self):
        from django.contrib.auth import get_user_model
        from wama_lab.cam_analyzer.models import AnalysisSession, CameraView, DetectionFrame
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        override = self.settings(MEDIA_ROOT=folder.name)
        override.enable()
        self.addCleanup(override.disable)
        user = get_user_model().objects.create_user('links-scene')
        self.session = AnalysisSession.objects.create(user=user, name='scene', gps_track=[
            {'ts': float(k), 'lat': 43.6 + k * 5 / 111320, 'lon': 7.0, 'heading': 0.0, 'speed': 18.0} for k in range(12)])
        self.camera = CameraView.objects.create(session=self.session, position='front', fps=12.0, width=384, height=248)
        # la seconde piste naît sur une grande boîte peu sûre, que le suivi écarte comme un reflet
        big = {**car(2, 0), 'bbox': [20.0, 10.0, 370.0, 240.0], 'confidence': 0.3}
        start = 11 + self.GAP
        rows = [(f, [self._parked(1, f), self._parked(3, f, right=-8)]) for f in range(12)] + [(start, [big])]
        rows += [(start + k, [self._parked(2, start + k)]) for k in range(1, 12)]
        DetectionFrame.objects.bulk_create([DetectionFrame(camera=self.camera, frame_number=f, timestamp=f / 12, detections=d)
                                            for f, d in rows])
        os.makedirs(os.path.dirname(tl.links_path(self.session)))
        np.savez_compressed(tl.links_path(self.session), digest=np.array('x'), front=np.array(
            [[1, 0, 11, 0, *rows[0][1][0]['bbox']], [2, start, start + 11, 0, *big['bbox']]], float))

    def _identities(self, **flags):
        from wama_lab.cam_analyzer.utils.multicam_tracker import annotate_global_tracks
        self.session.config = {'features': {'stitch_bidirectional': False, **flags}}
        seen = {}
        result = annotate_global_tracks(self.session, persist=False, evidence=seen)
        return {(ob[2], ob[3]) for _t, ob in seen['continuity']}, result['continuity']['links']

    def test_the_joined_tracks_keep_one_identity_and_each_keeps_its_own_number(self):
        alone, report = self._identities()
        self.assertEqual((len({gid for tid, gid in alone if tid in (1, 2)}), report), (2, None))
        joined, report = self._identities(visual_track_links=True)
        self.assertEqual({tid for tid, _gid in joined}, {1, 2, 3}, 'la mesure garde les numéros du détecteur')
        self.assertEqual((len({gid for tid, gid in joined if tid in (1, 2)}), len({gid for _tid, gid in joined})), (1, 2),
                         'une seule identité pour les deux pistes, la voisine garde la sienne')
        self.assertEqual(report, {'expected': 2, 'recognised': 2})

    def test_a_trial_on_the_links_of_a_former_detection_says_so(self):
        from wama_lab.cam_analyzer.utils.flag_campaign import replay
        with np.load(tl.links_path(self.session)) as stored:
            former = stored['front']
        former[:, 4:] += 50
        np.savez_compressed(tl.links_path(self.session), digest=np.array('y'), front=former)
        with self.assertRaisesMessage(ValueError, 'aucun raccord reconnu'):
            replay(self.session, {'visual_track_links': True})
