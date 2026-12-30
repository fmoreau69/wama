"""Essais de bascules ⚑ sans rien écrire (`utils/flag_campaign.py`, commande `cam_flag_campaign`) — 2026-12-29."""
import copy
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama_lab.cam_analyzer.models import AnalysisProfile, AnalysisSession, CameraView, DetectionFrame
from wama_lab.cam_analyzer.utils import flag_campaign as campaign
from wama_lab.cam_analyzer.utils.features import FEATURE_FAMILIES, FEATURES


def _result(case='a=1', positions=1000, inputs='same', **blocks):
    """Un essai rangé : 20 blocs à 10 %, sauf les mesures données."""
    flat = {judge: [[b, 10, 100] for b in range(20)] for judge in campaign.JUDGES}
    return {'case': case, 'changes': {}, 'relearned': False, 'inputs': inputs, 'stored_upstream': [], 'info': {'positions': positions},
            'blocks': {**flat, **{k: [[b, n(b) if callable(n) else n, 100] for b in range(20)]
                                  for k, n in blocks.items()}}}


class CampaignRulesTest(SimpleTestCase):
    def test_every_toggle_the_tracking_reads_is_tried_or_set_aside_by_name(self):
        read = {f.key for f in FEATURES if 'global_tracking' in f.processes}
        aside = set(campaign.FROZEN) | set(campaign.AFTER_TRACKER)
        self.assertEqual(aside - read, set(), 'mise à part sans objet')
        self.assertEqual(set(campaign.candidates()), read - aside)
        self.assertEqual(set(campaign.RELEARN_FAMILIES) - {f.key for f in FEATURE_FAMILIES}, set())

    def test_a_case_is_named_by_its_changes_and_reads_back(self):
        changes = campaign.parse_changes('parked_off_road=0, far_object_height=1')
        self.assertEqual(changes, {'parked_off_road': False, 'far_object_height': True})
        self.assertEqual(campaign.case_name(changes), 'far_object_height=1+parked_off_road=0')
        self.assertEqual((campaign.case_name({}), campaign.parse_changes('')), ('base', {}))
        for wrong in ('unknown_toggle=1', 'parked_off_road', 'parked_off_road=2'):
            with self.assertRaises(ValueError):
                campaign.parse_changes(wrong)

    def test_what_a_case_leaves_from_the_old_value_is_said(self):
        self.assertEqual(campaign.stored_upstream({'parked_off_road': False}), [])
        self.assertIn('lane_map_recalage', campaign.stored_upstream({'gps_latency': False}))
        self.assertTrue(campaign.relearns({'range_correction': False}))
        self.assertFalse(campaign.relearns({'parked_off_road': False}))
        from wama_lab.cam_analyzer.utils.pass_tracking import TRACKING_SIDE_INPUTS
        self.assertLessEqual(set(TRACKING_SIDE_INPUTS), set(campaign.UPSTREAM_PASSES))

    def test_the_witness_changes_no_toggle_and_a_frozen_one_is_never_tried(self):
        witness = campaign.parse_changes('relearn=1')
        self.assertEqual((witness, campaign.case_name(witness)), ({campaign.WITNESS: True}, 'relearn=1'))
        self.assertTrue(campaign.relearns(witness))
        self.assertNotIn(campaign.WITNESS, {f.key for f in FEATURES})
        for key in campaign.FROZEN:
            with self.assertRaises(ValueError):
                campaign.replay(mock.Mock(), {key: False})

    def test_a_gain_must_hold_on_both_halves_and_cost_nothing(self):
        base = _result('base')
        decide = lambda **kw: campaign.compare(base, _result(**kw))['decision']
        self.assertEqual(decide(), 'even')
        self.assertEqual(decide(off_road=5), 'gain')
        self.assertEqual(decide(off_road=15), 'loss')
        self.assertEqual(decide(off_road=5, double_objects=15), 'mixed')
        self.assertEqual(decide(off_road=lambda b: 5 if b < 10 else 10), 'even', 'gagné sur une moitié seulement')
        self.assertEqual(decide(off_road=5, positions=800), 'population', 'des objets perdus ne sont pas un gain')

    def test_a_tiny_or_diluted_change_is_not_a_result(self):
        tenth = {'crossing_gap': lambda b: 9.9}
        self.assertEqual(campaign.compare(_result('base'), _result(**tenth))['decision'], 'even', 'sûr, mais 1 %')
        # deux fois plus d'objets, autant de défauts : la part baisse, rien n'est réparé
        diluted = _result()
        diluted['blocks']['mixed_objects'] = [[b, 10, 200] for b in range(20)]
        row = campaign.compare(_result('base'), diluted)
        self.assertEqual((row['decision'], row['judges']['mixed_objects']['verdict']), ('even', 'same'))
        self.assertLess(row['judges']['mixed_objects']['change'], 0)
        # une moyenne en mètres n'a pas de « nombre de défauts » : elle se juge telle quelle
        spread = _result()
        spread['blocks']['camera_gap'] = [[b, 10, 200] for b in range(20)]
        self.assertEqual(campaign.compare(_result('base'), spread)['gains'], ['camera_gap'])

    def test_a_share_that_rises_because_good_positions_left_is_a_loss(self):
        """Autant de défauts sur moins de bonnes positions : l'inverse d'un gain dilué n'est pas « égal »."""
        fewer = _result()
        fewer['blocks']['off_road'] = [[b, 10, 80] for b in range(20)]
        self.assertEqual(campaign.compare(_result('base'), fewer)['losses'], ['off_road'])

    def test_what_was_not_measured_is_not_called_even(self):
        short = [_result(name) for name in ('base', 'a=1')]
        for side in short:
            side['blocks'] = {judge: rows[:5] for judge, rows in side['blocks'].items()}
        row = campaign.compare(*short)
        self.assertEqual((row['decision'], row['unmeasured']), ('unmeasured', list(campaign.JUDGES)))
        partial = _result()
        partial['blocks']['crossing_gap'] = []
        row = campaign.compare(_result('base'), partial)
        self.assertEqual((row['decision'], row['unmeasured']), ('even', ['crossing_gap']))

    def test_the_command_judges_a_geometry_toggle_against_the_witness(self):
        import io
        import os
        import tempfile
        from wama_lab.cam_analyzer.management.commands.cam_flag_campaign import Command
        cases = {'base': _result('base'), 'relearn=1': _result('relearn=1', off_road=5), 'g=1': _result('g=1', off_road=5),
                 'p=1': _result('p=1', off_road=5)}
        cases['relearn=1'].update(changes={campaign.WITNESS: True}, relearned=True)
        cases['g=1'].update(changes={'g': True}, relearned=True)
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch.object(campaign, 'inputs_signature', return_value='same'):
            for name, case in cases.items():
                with open(os.path.join(folder, f'{name}.json'), 'w') as f:
                    json.dump(case, f)
            Command(stdout=io.StringIO())._report(campaign, None, folder)
            with open(os.path.join(folder, 'report.json'), encoding='utf-8') as f:
                rows = {r['case']: (r['reference'], r['decision']) for r in json.load(f)}
        self.assertEqual(rows, {'relearn=1': ('base', 'gain'), 'g=1': ('relearn', 'even'), 'p=1': ('base', 'gain')},
                         'le gain de g est tout entier celui du réapprentissage')

    def test_a_recomputed_ground_plane_is_said(self):
        tilted = _result()
        tilted['info']['pitch_deg'] = {'left': 22.5}
        self.assertTrue(campaign.compare(_result('base'), tilted)['ground_recomputed'])
        self.assertFalse(campaign.compare(_result('base'), _result())['ground_recomputed'])

    def test_two_cases_of_different_inputs_are_not_compared(self):
        with self.assertRaises(ValueError):
            campaign.compare(_result('base'), _result(inputs='other'))
        # deux SESSIONS (une copie contre son originale) : demandé par son nom, et jugé sur le même tableau
        judged = campaign.compare(_result('base'), _result(inputs='other', off_road=5), same_inputs=False)
        self.assertEqual(judged['decision'], 'gain')

    def test_the_observations_are_counted_in_their_block(self):
        evidence = {'moving': [(10.0, 'front', 12.0, 4.0), (20.0, 'front', 12.0, 1.0), (130.0, 'rear', 12.0, 1.0),
                               (131.0, 'rear', 60.0, 9.0)],
                    'ray': [(10.0, 'front', 12.0, None), (11.0, 'front', 12.0, -5.0)], 'pairs': [], 'continuity': []}
        blocks = campaign.judge_blocks(evidence, [('gps', 3, 'front', 4.0, 9.0), ('lane', 3, 'front', 4.0, 1.5),
                                                  ('lane', 3, 'front', 30.0, 7.0)])
        self.assertEqual(blocks['off_road'], {0: (1.0, 2), 1: (0.0, 1)}, 'au-delà de 40 m, rien n\'est jugé')
        self.assertEqual(blocks['ray_off_road'], {0: (1.0, 1)})
        self.assertEqual(blocks['crossing_gap'], {3: (1.5, 1)})
        self.assertEqual(set(blocks), set(campaign.JUDGES))


class ReplayTest(TestCase):
    """Le VRAI tracker sur une petite session : la navette avance vers l'est, deux voitures devant elle (dont les boîtes
    glissent : immobiles à l'image, le filtre des reflets les écarterait)."""

    @classmethod
    def setUpTestData(cls):
        user = get_user_model().objects.create_user('cam_campaign', password='x')
        cls.session = AnalysisSession.objects.create(
            user=user, name='essai', profile=AnalysisProfile.objects.create(user=user, name='p'),
            # les deux premières rangent leur résultat DANS la session : un essai ne doit pas l'enregistrer
            config={'features': {'shuttle_filter': True, 'auto_ground_calib': True, 'gps_latency': False,
                                 'stable_learned_measures': True}},
            gps_track=[{'ts': i * 0.5, 'lat': 43.62, 'lon': 7.07 + i * 3e-5, 'speed_kmh': 17.0, 'heading': 90.0}
                       for i in range(60)])
        front = CameraView.objects.create(session=cls.session, position='front', video_file='x/front.mp4',
                                          fps=12.0, width=384, height=248, duration=30.0)
        DetectionFrame.objects.bulk_create([DetectionFrame(
            camera=front, frame_number=i, timestamp=i / 12.0, detections=[
                {'bbox': [170 - i * 0.5, 110, 210 - i * 0.5, 140 + i * 0.1], 'class_name': 'car', 'confidence': 0.9, 'track_id': 1, 'distance_m': 14.0},
                {'bbox': [230 + i * 0.3, 112, 280 + i * 0.3, 150 + i * 0.1], 'class_name': 'car', 'confidence': 0.9, 'track_id': 2, 'distance_m': 9.0}])
            for i in range(240)])

    def _stored(self):
        self.session.refresh_from_db()
        return json.dumps([self.session.config, self.session.results_summary, str(self.session.updated_at),
                           list(DetectionFrame.objects.filter(camera__session=self.session).order_by('pk')
                                .values_list('detections', flat=True))], sort_keys=True)

    def _load(self):
        return AnalysisSession.objects.get(pk=self.session.pk)

    def test_a_case_writes_nothing_and_measures_what_the_pass_would(self):
        from wama_lab.cam_analyzer import tasks
        before = self._stored()
        found = campaign.replay(self._load(), {})
        self.assertEqual(self._stored(), before)
        self.assertGreater(found['info']['tracks'], 0)
        json.dumps(found, default=float)
        with mock.patch.object(tasks, '_console'):
            stored = tasks._run_global_tracking(self._load())
        self.assertEqual((found['info']['tracks'], found['info']['parked']),
                         (stored['tracks'], len(stored['stationary_gids'])))
        self.assertNotEqual(self._stored(), before, 'la passe, elle, écrit')

    def test_a_geometry_toggle_learns_again_before_it_is_judged(self):
        from wama_lab.cam_analyzer.utils import multicam_tracker as mt
        served = []
        real = mt.annotate_global_tracks

        def spy(session, **kwargs):
            served.append((copy.deepcopy(session.config), kwargs))
            return {**real(session, **kwargs), 'range_bias': {'front': {'objects': 9, 'ground': [], 'box': []}}}
        session = self._load()
        session.config['range_bias'] = {'front': {'objects': 1}}
        with mock.patch.object(mt, 'annotate_global_tracks', spy):
            campaign.replay(session, {'range_correction': True})
            self.assertEqual(len(served), 2)
            self.assertNotIn('range_bias', served[0][0], 'apprise sous un autre réglage : pas servie')
            self.assertEqual(served[1][0]['range_bias']['front']['objects'], 9, 'apprise au premier, servie au second')
            self.assertTrue(all(kw['persist'] is False and config['features']['range_correction']
                                for config, kw in served))
            served.clear()
            campaign.replay(self._load(), {'parked_off_road': False})
        self.assertEqual(len(served), 1)

    def test_the_crossings_are_judged_with_the_measures_of_the_judged_run(self):
        from wama_lab.cam_analyzer.utils import multicam_tracker as mt, ortho_markings
        real, seen = mt.annotate_global_tracks, []
        learned = lambda session, **kw: {**real(session, **kw), 'offset_pitch': {'front': {'pitch_deg': 99.0}}}
        session = self._load()
        session.config['features']['stable_learned_measures'] = False
        session.config['offset_pitch'] = {'front': {'pitch_deg': 12.0}}
        with mock.patch.object(mt, 'annotate_global_tracks', learned), \
                mock.patch.object(ortho_markings, 'camera_marking_control',
                                  lambda s, evidence: seen.append(s.config['offset_pitch']['front']['pitch_deg'])):
            campaign.replay(session, {})
        self.assertEqual(seen, [12.0], 'pas celles que ce calcul laisse au suivant')

    def test_the_inputs_signature_follows_what_the_cases_read(self):
        session = self._load()
        first = campaign.inputs_signature(session)
        session.results_summary = {**(session.results_summary or {}), 'off_road': {'x': 1}}
        self.assertEqual(campaign.inputs_signature(session), first, 'une sortie du tracking n\'est pas une entrée')
        session.results_summary['visual_yaw'] = {'fx_px': 256.0}
        self.assertNotEqual(campaign.inputs_signature(session), first)
        for field, value in (('gps_time_offset', 1.5), ('gps_time_scale', 0.96), ('imu_track', [{'ts': 0}])):
            session = self._load()
            setattr(session, field, value)
            self.assertNotEqual(campaign.inputs_signature(session), first, field)
        DetectionFrame.objects.filter(camera__session=self.session).first().delete()
        self.assertNotEqual(campaign.inputs_signature(self._load()), first, 'une image de moins')
