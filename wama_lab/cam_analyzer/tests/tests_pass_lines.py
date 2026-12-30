"""Les passes du Lab SONT des lignes d'exécution communes (`common.ProcessRun`) — 2026-10-04.

`AnalysisPass` a été le modèle de `ProcessRun` (ROUTE §10.6 4.1) ; les passes y sont passées en
trois étapes (écriture en double, historique repris puis lecteurs basculés, table retirée). Ce
fichier tient ce qui en reste à garantir, en base de test : chaque geste d'une passe écrit SA
ligne (une par passe × caméra), le panneau la lit dans le vocabulaire commun, la péremption se
décide ligne par ligne, et la session emporte ses lignes quand on la duplique ou la supprime.
(Il s'appelait `tests_process_runs_mirror` à l'étape 1, quand il comparait les deux tables.)
"""
import json
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from wama.common.models import (JOB_FAILURE, JOB_PENDING, JOB_RUNNING, JOB_STALE, JOB_SUCCESS,
                                ProcessRun)
from wama.common.services import process_runs
from wama_lab.cam_analyzer.models import AnalysisProfile, AnalysisSession, CameraView
from wama_lab.cam_analyzer.utils import pass_tracking as pt


@override_settings(CACHES={'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}})
class PassLinesTest(TestCase):

    def setUp(self):
        cache.clear()
        self.user = get_user_model().objects.create_user('pass_lines_test', password='x')
        self.profile = AnalysisProfile.objects.create(user=self.user, name='p', model_path='yolo11n.pt')
        self.session = AnalysisSession.objects.create(user=self.user, profile=self.profile)
        self.front = CameraView.objects.create(session=self.session, position='front',
                                               video_file='cam_analyzer/test/front.mp4')

    def line(self, pass_type, camera=None):
        return process_runs.line(self.session, pass_type, pt.instance_key(camera))

    def panel(self, pass_type):
        return [(r['camera'], r['status']) for r in pt.get_passes_status(self.session)
                if r['pass_type'] == pass_type]

    def test_a_per_camera_pass_writes_its_line_with_the_camera_as_instance_key(self):
        pt.mark_started(self.session, 'yolo_detect', self.profile, camera=self.front)
        run = self.line('yolo_detect', self.front)
        self.assertEqual((run.instance_key, run.status, run.process_key),
                         ('front', JOB_RUNNING, 'cam_analyzer.yolo_detect'))
        self.assertEqual(run.settings_snapshot['model_path'], 'yolo11n.pt')
        pt.mark_completed(self.session, 'yolo_detect', output_summary={'frames': 12}, camera=self.front)
        run = self.line('yolo_detect', self.front)
        self.assertEqual((run.status, run.output_summary['frames']), (JOB_SUCCESS, 12))
        self.assertIsNotNone(run.duration_s)

    def test_a_session_pass_has_an_empty_instance_key_and_keeps_its_error(self):
        pt.mark_started(self.session, 'global_tracking', self.profile)
        pt.mark_failed(self.session, 'global_tracking', 'plus de GPS')
        run = self.line('global_tracking')
        self.assertEqual((run.instance_key, run.status, run.error_message), ('', JOB_FAILURE, 'plus de GPS'))

    def test_a_relaunched_pass_keeps_the_previous_duration_and_its_size_for_the_eta(self):
        """Le panneau annonce la durée d'une passe EN COURS d'après sa dernière exécution, mise à
        l'échelle de la taille (`row_eta_seconds`) : les deux doivent survivre au relancement."""
        pt.mark_started(self.session, 'extraction', self.profile)
        pt.mark_completed(self.session, 'extraction', output_summary={'eta_size_s': 600.0})
        ProcessRun.objects.filter(node_id='extraction').update(duration_s=40.0)
        pt.mark_started(self.session, 'extraction', self.profile)
        self.assertEqual(self.line('extraction').output_summary,
                         {'previous_duration_s': 40.0, 'eta_size_s': 600.0})

    def test_staleness_and_its_cascade_reach_the_lines(self):
        pt.mark_started(self.session, 'extraction', self.profile)
        pt.mark_completed(self.session, 'extraction')
        for key in ('yolo_detect', 'yolopv2_lanes'):
            pt.mark_started(self.session, key, self.profile, camera=self.front)
            pt.mark_completed(self.session, key, camera=self.front)
        pt.mark_started(self.session, 'lane_events', self.profile)
        pt.mark_completed(self.session, 'lane_events')
        self.profile.model_path = 'yolo11x.pt'          # réglage SURVEILLÉ par yolo_detect
        self.profile.save()
        self.session.refresh_from_db()
        self.assertGreaterEqual(pt.recompute_stale(self.session), 2)
        self.assertEqual(self.line('yolo_detect', self.front).status, JOB_STALE)
        self.assertEqual(self.line('lane_events').status, JOB_STALE, "la cascade vers l'aval")
        self.assertEqual(self.line('extraction').status, JOB_SUCCESS, "l'amont n'est pas touché")

    def test_staleness_is_decided_per_camera_line(self):
        """L'avant détecté avec l'ancien modèle est périmé, l'arrière relancé avec le nouveau ne l'est
        pas — ligne par ligne (la 1ʳᵉ version de l'étape 1 périmait toutes les caméras d'un coup)."""
        rear = CameraView.objects.create(session=self.session, position='rear',
                                         video_file='cam_analyzer/test/rear.mp4')
        pt.mark_started(self.session, 'extraction', self.profile)
        pt.mark_completed(self.session, 'extraction')
        pt.mark_started(self.session, 'yolo_detect', self.profile, camera=self.front)
        pt.mark_completed(self.session, 'yolo_detect', camera=self.front)
        self.profile.model_path = 'yolo11x.pt'
        self.profile.save()
        pt.mark_started(self.session, 'yolo_detect', self.profile, camera=rear)
        pt.mark_completed(self.session, 'yolo_detect', camera=rear)
        self.session.refresh_from_db()
        pt.recompute_stale(self.session)
        self.assertEqual((self.line('yolo_detect', self.front).status, self.line('yolo_detect', rear).status),
                         (JOB_STALE, JOB_SUCCESS))

    def test_an_interrupted_calculation_and_a_cancelled_sam3_close_their_lines(self):
        pt.mark_started(self.session, 'distance', self.profile)
        self.assertEqual(pt.reconcile_interrupted_calc_passes(self.session), 1)   # aucune chaîne
        self.assertEqual((self.line('distance').status, self.line('distance').error_message),
                         (JOB_FAILURE, pt.INTERRUPTED_MESSAGE))
        pt.mark_started(self.session, 'sam3_markings', self.profile, camera=self.front)
        self.assertEqual(pt.fail_running(self.session, 'sam3_markings', 'annulée'), 1)
        self.assertEqual(self.line('sam3_markings', self.front).status, JOB_FAILURE)

    def test_the_panel_speaks_the_common_vocabulary_with_the_registry_labels(self):
        """Le panneau montre l'état de la ligne commune tel quel (`JOB_*`), une passe jamais jouée
        en `PENDING` — comme la bande des process d'une card (`AppPipeline.card_rows`) —, et le
        libellé du registre."""
        pt.mark_started(self.session, 'yolo_detect', self.profile, camera=self.front)
        pt.mark_completed(self.session, 'yolo_detect', camera=self.front)
        self.assertEqual(self.panel('yolo_detect'), [('front', JOB_SUCCESS)])
        ProcessRun.objects.filter(node_id='yolo_detect').update(status=JOB_STALE)
        self.assertEqual(self.panel('yolo_detect'), [('front', JOB_STALE)])
        self.assertEqual(self.panel('extraction'), [(None, JOB_PENDING)])
        labels = {r['pass_type']: r['label'] for r in pt.get_passes_status(self.session)}
        self.assertEqual(labels['global_tracking'], 'Tracking 360° (gids + trajectoires)')

    def test_complete_the_missing_passes_relaunches_pending_stale_and_failed_lines(self):
        """« Compléter les passes » (`run_passes` sans liste) relance ce qui n'est pas à jour : jamais
        joué (`PENDING`), périmé, en échec — rien de ce qui est en succès."""
        from wama_lab.cam_analyzer import views
        pt.mark_started(self.session, 'extraction', self.profile)
        pt.mark_completed(self.session, 'extraction')
        pt.mark_started(self.session, 'global_tracking', self.profile)
        pt.mark_failed(self.session, 'global_tracking', 'boom')
        req = RequestFactory().post('/x/', data='{}', content_type='application/json')
        req.user = self.user
        with mock.patch.object(pt, 'reconcile_interrupted_calc_passes'), \
                mock.patch.object(pt, 'launch_session_passes',
                                  return_value={'launched': [], 'queued': []}) as launch, \
                mock.patch.object(views, '_pause_live'), \
                mock.patch('wama_lab.cam_analyzer.utils.window_recompute.recompute_intersection_windows'), \
                mock.patch.object(views.DetectionFrame.objects, 'filter') as frames:
            frames.return_value.exists.return_value = True
            views.run_passes(req, self.session.id)
        asked = set(launch.call_args.args[1])
        self.assertIn('global_tracking', asked, 'en échec')
        self.assertIn('conflicts', asked, 'jamais jouée')
        self.assertNotIn('extraction', asked, 'en succès')

    def test_the_sam3_cameras_follow_the_profile_and_adding_one_leaves_the_others_done(self):
        """Caméras SAM3 déclarées au profil (2026-12-19, contrôle de la caméra droite par ses
        marquages) : le panneau en montre une ligne chacune, une caméra ajoutée arrive EN ATTENTE
        sans périmer celle qui est faite, et seule elle est à jouer. La ligne de session d'avant le
        suivi par caméra ne vaut que pour l'avant."""
        CameraView.objects.create(session=self.session, position='right',
                                  video_file='cam_analyzer/test/right.mp4')
        self.assertEqual(pt.sam3_positions(self.profile), ['front'])
        for upstream in ('extraction', 'intersection_windows'):    # sinon l'avant serait périmé par eux
            pt.mark_started(self.session, upstream, self.profile)
            pt.mark_completed(self.session, upstream)
        pt.mark_started(self.session, 'sam3_markings', self.profile, camera=self.front)
        pt.mark_completed(self.session, 'sam3_markings', camera=self.front)
        self.profile.sam3_positions = ['right', 'front', 'roof']
        self.profile.save()
        self.session.refresh_from_db()
        self.assertEqual(pt.sam3_positions(self.profile), ['front', 'right'])
        pt.recompute_stale(self.session)
        self.assertEqual(self.panel('sam3_markings'), [('front', JOB_SUCCESS), ('right', JOB_PENDING)])
        self.assertEqual(pt.cameras_to_run(self.session, 'sam3_markings', ['front', 'right']), ['right'])
        pt.mark_started(self.session, 'sam3_markings', self.profile, camera=self.session.cameras.get(position='right'))
        pt.mark_completed(self.session, 'sam3_markings', camera=self.session.cameras.get(position='right'))
        self.assertEqual(pt.cameras_to_run(self.session, 'sam3_markings', ['front', 'right']),
                         ['front', 'right'], 'rien à compléter : une relance nommée refait tout')
        ProcessRun.objects.filter(node_id='sam3_markings').delete()
        pt.mark_started(self.session, 'sam3_markings', self.profile)       # ligne de SESSION (historique)
        pt.mark_completed(self.session, 'sam3_markings')
        self.assertEqual(self.panel('sam3_markings'), [('front', JOB_SUCCESS), ('right', JOB_PENDING)])

    def test_the_sam3_frame_check_tries_given_prompts_and_keeps_the_profile_ones_otherwise(self):
        """Le test SAM3 d'UNE image (2026-12-20, référence lointaine de la caméra droite) essaie des
        invites données sans toucher au profil ; sans elles, celles du profil, comme avant."""
        import os
        from django.conf import settings
        from wama_lab.cam_analyzer import tasks
        path = os.path.join(settings.MEDIA_ROOT, self.front.video_file.name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            open(path, 'wb').close()
            self.addCleanup(os.remove, path)
        self.profile.sam3_markings_prompts = [{'label': 'crossing', 'prompt': 'zebra crossing'}]
        self.profile.save()
        video = mock.MagicMock()
        video.read.return_value = (True, object())
        sam3 = mock.MagicMock()
        sam3.analyze_frame.return_value = [{'type': 'sam3_marking', 'label': 'building', 'confidence': 0.8}]
        tried = [{'label': 'building', 'prompt': 'building'}]

        def play(**kw):
            with mock.patch('wama_lab.cam_analyzer.utils.sam3_road_analyzer.SAM3RoadAnalyzer',
                            return_value=sam3) as cls, \
                    mock.patch.object(tasks.cv2, 'VideoCapture', return_value=video), \
                    mock.patch.object(tasks, '_free_memory_before_sam3'):
                tasks.sam3_test_frame_task.run(str(self.session.id), 'front', 5, **kw)
            return cls.call_args.kwargs['marking_prompts'], cache.get(f'sam3_test_{self.session.id}')

        used, result = play(prompts=tried)
        self.assertEqual(used, tried)
        self.assertEqual((result['status'], result['prompts'], result['count']), ('done', ['building'], 1))
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.sam3_markings_prompts, [{'label': 'crossing', 'prompt': 'zebra crossing'}])
        used, result = play()
        self.assertEqual(used, [{'label': 'crossing', 'prompt': 'zebra crossing'}])
        self.assertEqual(result['prompts'], ['zebra crossing'])

    def test_the_sam3_task_runs_only_the_cameras_to_do_and_calibrates_from_the_front_only(self):
        """La tâche joue les caméras en attente (la droite ajoutée), pas celle qui est faite ; les
        marquages d'une autre caméra que l'avant ne calibrent rien — ils servent à la contrôler."""
        import os
        from django.conf import settings
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.models import DetectionFrame
        right = CameraView.objects.create(session=self.session, position='right',
                                          video_file='cam_analyzer/test/right.mp4')
        made = []
        for cam in (self.front, right):
            path = os.path.join(settings.MEDIA_ROOT, cam.video_file.name)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if not os.path.exists(path):
                open(path, 'wb').close()
                made.append(path)
        self.addCleanup(lambda: [os.remove(p) for p in made if os.path.exists(p)])
        self.profile.sam3_markings_enabled = True
        self.profile.sam3_markings_prompts = [{'label': 'crossing', 'prompt': 'zebra crossing'}]
        self.profile.sam3_positions = ['front', 'right']
        self.profile.save()
        self.session.intersection_windows = [{'t_enter': 0.0, 't_exit': 10.0}]
        self.session.save()
        pt.mark_started(self.session, 'sam3_markings', self.profile, camera=self.front)
        pt.mark_completed(self.session, 'sam3_markings', camera=self.front)

        class Video:
            def __init__(self, path):
                self.left = 4

            def isOpened(self):
                return True

            def get(self, prop):
                return 4 if prop == tasks.cv2.CAP_PROP_FRAME_COUNT else 2.0

            def grab(self):
                self.left -= 1
                return self.left >= 0

            def retrieve(self):
                return True, object()

            def release(self):
                pass

        sam3 = mock.MagicMock(arbitrated={}, shared_image=False)

        def analyze(frame):
            # l'analyseur CUMULE ses arbitrages sur toutes les caméras (`SAM3RoadAnalyzer.arbitrated`)
            sam3.arbitrated[('crossing', 'stop_line')] = sam3.arbitrated.get(('crossing', 'stop_line'), 0) + 1
            return [{'type': 'sam3_marking', 'label': 'crossing'}]
        sam3.analyze_frame.side_effect = analyze

        def play():
            with mock.patch('wama_lab.cam_analyzer.utils.sam3_road_analyzer.SAM3RoadAnalyzer',
                            return_value=sam3), \
                    mock.patch.object(tasks.cv2, 'VideoCapture', Video), \
                    mock.patch('wama.common.utils.prompt_enrichment.enrich_on_demand',
                               side_effect=lambda text, **k: text), \
                    mock.patch.object(tasks, 'close_old_connections'), \
                    mock.patch.object(tasks, '_free_memory_before_sam3'), \
                    mock.patch.object(tasks, 'set_session_progress'), \
                    mock.patch.object(tasks, '_console'), \
                    mock.patch.object(tasks, '_auto_calibrate_from_crossings', return_value=None) as cal:
                out = tasks.analyze_sam3_only_task.run(str(self.session.id))
            return out, [c.args[1].position for c in cal.call_args_list]

        out, calibrated = play()
        self.assertEqual(out.get('created'), 4, out)
        self.assertEqual(set(DetectionFrame.objects.filter(camera__session=self.session)
                             .values_list('camera__position', flat=True)), {'right'})
        self.assertEqual(calibrated, [], 'la droite ne calibre rien')
        self.assertEqual(self.line('sam3_markings', right).status, JOB_SUCCESS)
        out, calibrated = play()                       # tout est fait : la relance refait les deux
        self.assertEqual(calibrated, ['front'])
        # chaque caméra garde SES arbitrages, pas le cumul des caméras jouées avant elle (A/B par caméra)
        self.assertEqual({'crossing > stop_line': 4}, self.line('sam3_markings', self.front).output_summary['arbitrated'])
        self.assertEqual({'crossing > stop_line': 4}, self.line('sam3_markings', right).output_summary['arbitrated'])
        # L'agrégation des marquages en monde (recalage ortho, ⚑ world_markings) ne lit que la
        # caméra qui calibre, même quand la droite porte des marquages.
        from wama_lab.cam_analyzer.utils import marking_world
        track = [{'lat': 45.0 + i * 1e-5, 'lon': 5.0, 'ts': float(i), 'heading': 0.0} for i in range(10)]
        self.session.intersection_windows = [{'t_enter': 0.0, 't_exit': 10.0, 'lat': 45.0, 'lon': 5.0}]
        geometry = {p: {'yaw': 0.0} for p in ('front', 'rear', 'left', 'right')}
        with mock.patch('wama_lab.cam_analyzer.utils.ego_pose.effective_gps_track', return_value=track), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.camera_geometry',
                           return_value=geometry), \
                mock.patch.object(marking_world, '_projector_for', return_value=(None, False)) as read:
            marking_world.aggregate_markings(self.session)
        self.assertEqual([c.args[0].position for c in read.call_args_list], ['front'])
        self.assertEqual(DetectionFrame.objects.filter(camera=self.front).count(), 4)

    def test_one_sam3_run_resamples_the_zones_of_the_lines_that_ask_with_every_line(self):
        """Reprise par ligne (2026-12-24) : une seule tâche, la lecture de base (fenêtres, cadence générale) puis
        la reprise des zones « détectée » de la ligne qui la demande, une image sur N de la SOURCE ; une image
        reprise interroge toutes les lignes ; le résumé dit ce qui a été repris, et l'A/B de l'encodage partagé
        (⚑ sam3_shared_encoding) y est rangé. Vidéo à 12 img/s, cadence SAM3 2 img/s (une image sur 6)."""
        import os
        from django.conf import settings
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.models import DetectionFrame
        path = os.path.join(settings.MEDIA_ROOT, self.front.video_file.name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            open(path, 'wb').close()
            self.addCleanup(os.remove, path)
        self.profile.sam3_markings_enabled = True
        self.profile.sam3_markings_prompts = [
            {'label': 'crossing', 'prompt': 'zebra crossing', 'resample_step': 1, 'resample_zones': ['detected']},
            {'label': 'stop_line', 'prompt': 'stop line'}]
        self.profile.sam3_fps = 2.0
        self.profile.save()
        self.session.intersection_windows = [{'t_enter': 0.0, 't_exit': 1.0}]
        self.session.save()

        class Video:
            def __init__(self, path):
                self.at = -1

            def isOpened(self):
                return True

            def get(self, prop):
                return 36 if prop == tasks.cv2.CAP_PROP_FRAME_COUNT else 12.0

            def grab(self):
                self.at += 1
                return self.at < 36

            def retrieve(self):
                return True, self.at

            def release(self):
                pass

        seen = []

        def analyze(frame):
            seen.append(frame)
            found = [{'type': 'sam3_marking', 'label': 'stop_line'}]
            return found + ([{'type': 'sam3_marking', 'label': 'crossing'}] if frame == 0 else [])
        sam3 = mock.MagicMock(arbitrated={}, shared_image=True)
        sam3.analyze_frame.side_effect = analyze
        sam3.compare_encoding.return_value = {'identical': True, 'score_diff': 0.0, 'noise_identical': True,
                                              'noise_score_diff': 0.0, 'separate_s': 0.3, 'shared_s': 0.1}
        self._play_sam3(sam3, Video)
        # base : 0, 6, 12 (fenêtre 0-1 s) ; le passage trouvé à 0 s ouvre la zone ±0,5 s → 1 à 5, toutes
        self.assertEqual(seen, [0, 6, 12, 1, 2, 3, 4, 5])
        summary = self.line('sam3_markings', self.front).output_summary
        self.assertEqual(summary['resampled'], 5)
        self.assertEqual(summary['resample'], [{'label': 'crossing', 'step': 1, 'zones': ['detected'],
                                                'spans': 1, 'span_s': 1.0}])
        self.assertEqual(summary['shared_encoding'],
                         {'frames': 8, 'identical': 8, 'score_diff': 0.0, 'noise_identical': 8,
                          'noise_score_diff': 0.0, 'separate_s': 2.4, 'shared_s': 0.8, 'kept': True})
        # une image reprise porte TOUTES les lignes (la ligne d'arrêt aussi)
        frame3 = DetectionFrame.objects.get(camera=self.front, frame_number=3)
        self.assertEqual([d['label'] for d in frame3.detections], ['stop_line'])
        self.assertAlmostEqual(frame3.timestamp, 0.25, places=3)

        # REPLI : le partage diffère plus que le rejeu de l'ancienne forme → la caméra finit à l'ancienne
        sam3.compare_encoding.return_value = {'identical': False, 'score_diff': 0.02, 'noise_identical': True,
                                              'noise_score_diff': 0.0, 'separate_s': 0.3, 'shared_s': 0.1}
        flags = []
        sam3.analyze_frame.side_effect = lambda frame: flags.append(sam3.shared_image) or []
        with mock.patch.object(tasks, 'SHARED_ENCODING_CHECK_FRAMES', 2):
            self._play_sam3(sam3, Video)
        # pendant le contrôle, les images écrites le sont à la forme de RÉFÉRENCE (revérification du
        # 2026-12-26) ; écarté, le partage ne sert plus du tout
        self.assertEqual(flags[:3], [False, False, False])
        self.assertIs(False, self.line('sam3_markings', self.front).output_summary['shared_encoding']['kept'])
        self.assertIs(True, sam3.shared_image, 'la caméra suivante refait son propre contrôle')

        # RETENU : le partage ne sert qu'APRÈS le contrôle
        sam3.compare_encoding.return_value = {'identical': True, 'score_diff': 0.0, 'noise_identical': True,
                                              'noise_score_diff': 0.0, 'separate_s': 0.3, 'shared_s': 0.1}
        flags.clear()
        with mock.patch.object(tasks, 'SHARED_ENCODING_CHECK_FRAMES', 2):
            self._play_sam3(sam3, Video)
        self.assertEqual(flags[:3], [False, False, True])
        self.assertIs(True, self.line('sam3_markings', self.front).output_summary['shared_encoding']['kept'])

        # un A/B qui échoue à chaque essai ne retient pas le partage (et ne se retente pas indéfiniment)
        sam3.compare_encoding.reset_mock()
        sam3.compare_encoding.side_effect = RuntimeError('a/b')
        flags.clear()
        with mock.patch.object(tasks, 'SHARED_ENCODING_CHECK_FRAMES', 2):
            self._play_sam3(sam3, Video)
        self.assertEqual(sam3.compare_encoding.call_count, 2)
        self.assertEqual(flags[:3], [False, False, False])
        self.assertIs(False, self.line('sam3_markings', self.front).output_summary['shared_encoding']['kept'])

    def _sam3_video_fixture(self, frames, unreadable=()):
        """Une vidéo simulée de `frames` images à 12 img/s ; les rangs de `unreadable` ne se décodent pas."""
        import os
        from django.conf import settings
        from wama_lab.cam_analyzer import tasks
        path = os.path.join(settings.MEDIA_ROOT, self.front.video_file.name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not os.path.exists(path):
            open(path, 'wb').close()
            self.addCleanup(os.remove, path)
        self.profile.sam3_markings_enabled = True
        self.profile.sam3_markings_prompts = [{'label': 'stop_line', 'prompt': 'stop line'}]
        self.profile.sam3_fps = 2.0
        self.profile.save()
        self.session.intersection_windows = [{'t_enter': 0.0, 't_exit': 1.0}]
        self.session.save()

        class Video:
            def __init__(self, path):
                self.at = -1

            def isOpened(self):
                return True

            def get(self, prop):
                return frames if prop == tasks.cv2.CAP_PROP_FRAME_COUNT else 12.0

            def grab(self):
                self.at += 1
                return self.at < frames

            def retrieve(self):
                return (self.at not in unreadable), self.at

            def release(self):
                pass
        return Video

    def test_an_unreadable_frame_is_skipped_without_stopping_the_camera(self):
        """Revérification du 2026-12-26 : la lecture commune s'arrêtait à la première image qui ne se décode
        pas ; la passe SAM3 la saute, comme sa boucle d'avant (`continue`), et lit la suite."""
        Video = self._sam3_video_fixture(36, unreadable={6})
        seen = []
        sam3 = mock.MagicMock(arbitrated={}, shared_image=False)
        sam3.analyze_frame.side_effect = lambda frame: seen.append(frame) or []
        self._play_sam3(sam3, Video)
        self.assertEqual(seen, [0, 12])
        self.assertEqual(self.line('sam3_markings', self.front).status, JOB_SUCCESS)

    def test_a_cancel_is_seen_between_windows_not_only_on_analysed_frames(self):
        """Revérification du 2026-12-26 : ⏹ vu toutes les 200 images LUES, comme la boucle d'avant la lecture
        commune — après la dernière fenêtre, aucune image n'est plus analysée."""
        from wama_lab.cam_analyzer import tasks
        Video = self._sam3_video_fixture(400)
        seen = []
        sam3 = mock.MagicMock(arbitrated={}, shared_image=False)
        sam3.analyze_frame.side_effect = lambda frame: seen.append(frame) or []
        with mock.patch.object(tasks, '_is_cancelled', side_effect=lambda user_id: len(seen) >= 3), \
                mock.patch('wama_lab.cam_analyzer.utils.pass_tracking.abort_session_chain'):
            out = self._play_sam3(sam3, Video)
        self.assertEqual(seen, [0, 6, 12])
        self.assertEqual(out, {'cancelled': str(self.session.id)})
        self.assertNotEqual(self.line('sam3_markings', self.front).status, JOB_SUCCESS)

    def _play_sam3(self, sam3, video):
        from wama_lab.cam_analyzer import tasks
        with mock.patch('wama_lab.cam_analyzer.utils.sam3_road_analyzer.SAM3RoadAnalyzer', return_value=sam3), \
                mock.patch.object(tasks.cv2, 'VideoCapture', video), \
                mock.patch('wama.common.utils.prompt_enrichment.enrich_on_demand',
                           side_effect=lambda text, **k: text), \
                mock.patch.object(tasks, 'close_old_connections'), \
                mock.patch.object(tasks, '_free_memory_before_sam3'), \
                mock.patch.object(tasks, 'set_session_progress'), \
                mock.patch.object(tasks, '_console'), \
                mock.patch.object(tasks, '_auto_calibrate_from_crossings', return_value=None):
            return tasks.analyze_sam3_only_task.run(str(self.session.id))

    def test_the_filtered_track_follows_the_rotation_as_soon_as_it_is_measured(self):
        """2026-12-29 — les passes d'amont lisent la trace filtrée, qui intègre la rotation vue : refaite au seul
        tracking, elle leur arrivait avec un calcul de retard. Et sur une session neuve (2026-12-30), elle est
        d'abord calculée : la mesure en prend la vitesse, et le premier « ▶ Calculs » échouait."""
        from wama_lab.cam_analyzer import tasks
        from wama_lab.cam_analyzer.utils import ego_pose, visual_yaw
        seen = []
        measured = ({'fx_px': 256.0, 'rows': [[1.0, 0.5]]},
                    {'pairs': 1, 'lost_share': 0.0, 'rotation_total_abs_deg': 0.5, 'fx_px': 256.0})
        done = [[1.0, 0.5]]
        for on, stored, expected in ((True, {}, [None, done]), (False, {}, []),
                                     (True, {'shuttle_filter': {'track': [{'ts': 0.0}]}}, [done])):
            self.session.config = {'features': {'shuttle_filter': on}}
            self.session.results_summary = stored
            self.session.save()
            seen.clear()
            with mock.patch.object(visual_yaw, 'compute_visual_yaw', return_value=measured), \
                    mock.patch.object(tasks, '_console'), \
                    mock.patch.object(tasks, 'close_old_connections'), \
                    mock.patch.object(ego_pose, 'compute_shuttle_filter',
                                      lambda s: seen.append((s.results_summary.get('visual_yaw') or {}).get('rows'))):
                self.assertNotIn('error', tasks.compute_visual_yaw_task.run(str(self.session.id)))
            self.assertEqual(seen, expected)

    def test_a_copied_session_owns_a_row_for_every_row_of_the_original(self):
        """La copie sert à comparer des réglages (2026-12-29) : une table oubliée fausse la comparaison sans
        rien dire — la liste écrite à la main oubliait les cartes de profondeur. Les tables se lisent sur les
        modèles ; une table neuve sans ligne dans ce témoin fait échouer le test tant qu'il ne l'exerce pas."""
        import os
        import shutil
        from django.conf import settings
        from wama_lab.cam_analyzer import models as m
        from wama_lab.cam_analyzer.utils.session_copy import (copied_tables, copy_output_files, copy_session,
                                                              output_folders)
        self.session.config = {'features': {'shuttle_filter': True}, 'ground_calib': {'front': {'pitch_deg': 13.05}}}
        self.session.results_summary = {'visual_yaw': {'rows': [[1.5, 0.25]]}}
        self.session.save()
        rear = CameraView.objects.create(session=self.session, position='rear', video_file='cam_analyzer/test/rear.mp4')
        depth_path = os.path.join(m.depth_output_dir(self.front), '00000007.npz')
        original_map = os.path.join(settings.MEDIA_ROOT, depth_path)
        self.addCleanup(shutil.rmtree, os.path.dirname(original_map), ignore_errors=True)
        with open(original_map, 'wb') as f:
            f.write(b'original')
        m.DepthFrame.objects.create(camera=self.front, frame_number=7, focal_px=256.0, depth_path=depth_path)
        for camera in (self.front, rear):
            m.DetectionFrame.objects.create(camera=camera, frame_number=7, timestamp=0.5,
                                            detections=[{'bbox': [1, 2, 3.25, 4], 'class_name': 'car', 'é': None}])
        m.LaneEvent.objects.create(camera=rear, track_id=3, lane_id=1, t_enter=1.0, t_exit=2.0)
        m.ConflictEvent.objects.create(session=self.session, camera=rear, track_id=3, t_start=1.0, t_end=2.0)
        m.TemporalSegment.objects.create(session=self.session, camera=None, start_time=1.0, end_time=2.0)
        m.TemporalSegment.objects.create(session=self.session, camera=rear, start_time=3.0, end_time=4.0)

        def rows(session, model, fields):
            session_field, camera_field = fields
            own = model.objects.filter(**({'session': session} if session_field else {'camera__session': session}))
            skipped = {'id', 'session', 'depth_path'}
            return [{f.name: (r.camera and r.camera.position) if f.name == 'camera' else getattr(r, f.name)
                     for f in model._meta.concrete_fields if f.name not in skipped} for r in own.order_by('pk')]
        tables = copied_tables()
        before = {model: rows(self.session, model, fields) for model, fields in tables.items()}
        self.assertEqual([model.__name__ for model, got in before.items() if not got], [], 'table sans témoin')
        config, summary = json.dumps(self.session.config), json.dumps(self.session.results_summary)
        # ses sorties sur le disque (vidéos anonymisées, tableaux) : oubliées par la copie jusqu'au 2026-12-30
        for folder in output_folders(self.session):
            os.makedirs(folder)
            self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
            with open(os.path.join(folder, 'out.bin'), 'wb') as f:
                f.write(folder.encode())

        new = copy_session(self.session, name='essai')
        for theirs, mine in zip(output_folders(self.session), output_folders(new)):
            self.addCleanup(shutil.rmtree, mine, ignore_errors=True)
            self.assertNotEqual(theirs, mine)
            with open(os.path.join(mine, 'out.bin'), 'rb') as f:
                self.assertEqual(f.read(), theirs.encode())
            with open(os.path.join(mine, 'out.bin'), 'wb') as f:
                f.write(b'copy')
        self.assertEqual(copy_output_files(self.session, new), 0, 'un fichier à elle n\'est jamais remplacé')
        self.assertEqual((new.name, new.config, new.results_summary),
                         ('essai', self.session.config, self.session.results_summary))
        for model, fields in tables.items():
            self.assertEqual(rows(new, model, fields), before[model], model.__name__)
            self.assertEqual(rows(self.session, model, fields), before[model], f'original : {model.__name__}')
        # sa vidéo annotée aussi, même quand les deux noms sont les mêmes jusqu'au 30e caractère
        from wama_lab.cam_analyzer.tasks import annotated_video_name
        self.session.name = new.name = 'x' * 40
        self.assertNotEqual(annotated_video_name(self.session, 'front'), annotated_video_name(new, 'front'))
        # les cartes de profondeur sont des fichiers À ELLE : leur passe les réécrit en place
        mine = m.DepthFrame.objects.get(camera__session=new)
        self.addCleanup(shutil.rmtree, os.path.dirname(mine.abs_path), ignore_errors=True)
        self.assertNotEqual(mine.depth_path, depth_path)
        with open(mine.abs_path, 'wb') as f:
            f.write(b'copy')
        with open(original_map, 'rb') as f:
            self.assertEqual(f.read(), b'original')
        # régler la copie ne touche pas l'original
        new.config['features']['shuttle_filter'] = False
        new.save()
        self.session.refresh_from_db()
        self.assertEqual((json.dumps(self.session.config), json.dumps(self.session.results_summary)), (config, summary))

    def test_duplicating_a_session_copies_its_lines_and_deleting_it_forgets_them(self):
        from wama_lab.cam_analyzer import views
        from wama_lab.cam_analyzer.utils.session_copy import duplicate_profile
        pt.mark_started(self.session, 'extraction', self.profile)
        pt.mark_completed(self.session, 'extraction')
        rf = RequestFactory()
        req = rf.post('/x/')
        req.user = self.user
        new_id = json.loads(views.duplicate_session(req, self.session.id).content)['id']
        new = AnalysisSession.objects.get(pk=new_id)
        self.assertEqual(process_runs.line(new, 'extraction').status, JOB_SUCCESS)
        # son PROFIL est une copie (2026-12-24) : mêmes réglages, régler l'un ne touche pas l'autre
        self.assertNotEqual(new.profile_id, self.profile.id)
        self.assertEqual(new.profile.name, f'{self.profile.name} (copie)')
        self.assertEqual(new.profile.sam3_fps, self.profile.sam3_fps)
        new.profile.sam3_fps = self.profile.sam3_fps + 1
        new.profile.save()
        self.profile.refresh_from_db()
        self.assertNotEqual(self.profile.sam3_fps, new.profile.sam3_fps)
        self.assertEqual(duplicate_profile(self.profile).name, f'{self.profile.name} (copie 2)')
        req = rf.post('/x/')
        req.user = self.user
        with mock.patch.object(views, '_console'):
            views.delete_session(req, new.id)
        self.assertFalse(ProcessRun.objects.filter(object_id=str(new_id)).exists())
        self.assertTrue(process_runs.lines(self.session).exists(), "l'original garde les siennes")

    def test_the_camera_control_measures_each_camera_on_both_shuttle_tracks_through_its_pass(self):
        """Passe « Contrôle des caméras » (2026-12-20) : chaque caméra à passages SAM3 confrontée aux
        passages de l'orthophoto. Navette immobile vers le nord ; chaque caméra voit son passage à
        10 m. Le passage de l'avant est 1 m plus loin ; celui de la droite 3 m plus loin, mais à 1 m
        avec la pose recalée de 2 m vers l'est. La passe range le résultat, le résumé lisible et l'état."""
        from wama_lab.cam_analyzer.models import DetectionFrame
        from wama_lab.cam_analyzer.utils import ortho_markings
        right = CameraView.objects.create(session=self.session, position='right',
                                          video_file='cam_analyzer/test/right.mp4')
        m_lon = 111320.0 * 0.7071067811865476

        def square(e0, e1, n0, n1):
            return {'poly_latlon': [[45.0 + n / 111320.0, 5.0 + e / m_lon]
                                    for e, n in ((e0, n0), (e1, n0), (e1, n1), (e0, n1))]}
        self.session.intersection_windows = [{'t_enter': 0.0, 't_exit': 10.0, 'lat': 45.0, 'lon': 5.0}]
        self.session.results_summary = {
            'ortho_markings': {'0': [square(-5, 5, 11, 15), square(13, 17, -5, 5)]},
            'lane_map_recalage': {'track': [{'ts': float(t), 'de_m': 2.0, 'dn_m': 0.0} for t in range(11)]}}
        self.session.save()
        for cam in (self.front, right):
            DetectionFrame.objects.create(camera=cam, frame_number=1, timestamp=5.0, detections=[
                {'type': 'sam3_marking', 'label': 'crossing', 'polygon': [[10, 200], [60, 200], [60, 150]]}])
        gp = mock.Mock()
        gp.project.return_value = (0.0, 10.0)                 # 10 m devant la caméra
        control = self._play_marking_control(gp)

        def near_band(pos, track_name):
            band = control['cameras'][pos]['tracks'][track_name][2]   # 8-12 m
            return band['n'] > 0, band['gap_p50_m'], band['radial_p50_m']
        self.assertEqual(near_band('front', 'gps'), (True, 1.0, 1.0))
        self.assertEqual(near_band('front', 'lane'), (True, 1.0, 1.0))
        self.assertEqual(near_band('right', 'gps'), (True, 3.0, 3.0))
        self.assertEqual(near_band('right', 'lane'), (True, 1.0, 1.0))
        self.assertEqual((True, False), (control['cameras']['front']['calibrates'],
                                         control['cameras']['right']['calibrates']))
        line = self.line('marking_control')
        self.assertEqual(line.status, JOB_SUCCESS)
        self.assertEqual(line.output_summary['cameras'], ['front', 'right'])
        self.assertIn('right, recalée par la voie : 8-12 m 1.0', line.output_summary['lines'])
        self.assertEqual(ortho_markings.CONTROL_MAX_RANGE_M, 40.0)

    def _play_marking_control(self, gp):
        """La passe « Contrôle des caméras » jouée sur la session de `setUp` (+ une caméra droite créée par
        l'appelant) : navette immobile vers le nord en (45°, 5°), caméras sans montage, projecteur `gp`."""
        from wama_lab.cam_analyzer import tasks
        track = [{'lat': 45.0, 'lon': 5.0, 'ts': float(t), 'heading': 0.0} for t in range(11)]
        geometry = {'front': {'yaw': 0.0, 'mount': (0.0, 0.0)}, 'right': {'yaw': 90.0, 'mount': (0.0, 0.0)}}
        with mock.patch('wama_lab.cam_analyzer.utils.ego_pose.effective_gps_track', return_value=track), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.camera_geometry',
                           return_value=geometry), \
                mock.patch('wama_lab.cam_analyzer.utils.prediction_adapter.antenna_offset',
                           return_value=(0.0, 0.0)), \
                mock.patch('wama_lab.cam_analyzer.utils.multicam_tracker.session_ground_projectors',
                           side_effect=lambda session, geo, measured_pitch, **kw: {p: (gp, None) for p in geo}), \
                mock.patch.object(tasks, 'close_old_connections'), \
                mock.patch.object(tasks, '_console'):
            tasks.compute_marking_control_task.run(str(self.session.id))
        self.session.refresh_from_db()
        return self.session.results_summary['marking_control']

    def test_the_camera_control_reads_the_shuttle_along_the_road_where_a_crossing_is_abeam(self):
        """La même passe lit la position de la navette LE LONG de la route (2026-12-21). La caméra droite
        voit, sur trois images, une bande de 4 m au niveau de la navette (de 2 m derrière à 2 m devant,
        à 3 m sur le côté) ; l'orthophoto place ce passage 1 m plus loin : la navette est dessinée 1 m en
        arrière, sous les deux poses (le recalage par la voie ne déplace qu'en travers). L'avant voit la
        même bande de face, 0,5 m le long de la route dans un passage de 4 m : trop court pour dire où,
        l'image est écartée."""
        from wama_lab.cam_analyzer.models import DetectionFrame
        right = CameraView.objects.create(session=self.session, position='right',
                                          video_file='cam_analyzer/test/right.mp4')
        m_lon = 111320.0 * 0.7071067811865476
        band = {'poly_latlon': [[45.0 + n / 111320.0, 5.0 + e / m_lon]
                                for e, n in ((-6, -1), (6, -1), (6, 3), (-6, 3))]}
        self.session.intersection_windows = [{'t_enter': 0.0, 't_exit': 10.0, 'lat': 45.0, 'lon': 5.0}]
        self.session.results_summary = {
            'ortho_markings': {'0': [band]},
            'lane_map_recalage': {'track': [{'ts': float(t), 'de_m': 2.0, 'dn_m': 0.0} for t in range(11)]}}
        self.session.save()
        stripe = [[60, 60], [140, 60], [140, 70], [60, 70]]   # u → 2 m derrière / devant, v → 3-3,5 m
        for cam in (self.front, right):
            for i, ts in enumerate((4.0, 5.0, 6.0)):
                DetectionFrame.objects.create(camera=cam, frame_number=i + 1, timestamp=ts, detections=[
                    {'type': 'sam3_marking', 'label': 'crossing', 'polygon': stripe}])
        gp = mock.Mock()
        gp.project.side_effect = lambda u, v: ((u - 100.0) / 20.0, v / 20.0)
        control = self._play_marking_control(gp)
        for track_name in ('gps', 'lane'):
            along = control['pose_along'][track_name]
            # trois images à une seconde d'intervalle = trois blocs (le temps de l'image les forme, « a + b »
            # du 2026-12-22) ; la bande vue à m = 0 ne laisse aucune part à la caméra
            # `t_p50` : l'instant (temps GPS) de l'image du milieu — l'ancre d'une correction de la pose
            # (⚑ abeam_anchors, 2026-12-23)
            self.assertEqual(along['passes'], [{'pass': '0', 'frames': 3, 'blocks': 3, 'offset_m': 1.0,
                                                'sigma_frames_m': 0.0, 'sigma_camera_m': 0.0, 'sigma_m': 0.0,
                                                'ci95_m': [1.0, 1.0], 'abs_m_p50': 0.0,
                                                't_p50': along['observations'][1][2], 'cameras': ['right']}])
            self.assertEqual(along['rejected'], {'no_match': 0, 'ambiguous': 0, 'at_search_edge': 0,
                                                 'wide_plateau': 3},
                             "l'avant : une bande trop courte pour dire où — comptée sous SA cause")
            self.assertEqual([row[:2] + row[3:] for row in along['observations']],
                             [['0', 'right', 1.0, 0.0, 0.4]] * 3)
        lines = self.line('marking_control').output_summary['lines']
        self.assertIn("navette le long de la route, GPS sans recalage : 1 passages au niveau d'un passage "
                      "piéton, écart médian 1.0 m (de 1.0 à 1.0 ; > 0 = dessinée en arrière), σ d'un passage "
                      "(médiane) 0.0 m, sur 1 passages", lines)


class LandmarkSchemaTest(SimpleTestCase):
    """Le schéma « Un repère sûr dit où est vraiment la navette » du rapport (2026-12-21) montre ce que la
    brique de la mesure calcule sur la scène qu'il dessine — jamais un nombre écrit à la main."""

    def test_the_landmark_schema_shows_what_the_measure_brick_computes_on_it(self):
        from wama.common.tests.tests_app_about import _report_module
        cam = _report_module('cam_analyzer_schemas')
        result = cam.landmark_alignment_of_the_scene()
        self.assertEqual(cam.POSE_ERROR, result['shift_m'], 'the slide drawn is the error drawn')
        drawing = cam.schema_landmark()[0]
        self.assertIn(f"glissement mesuré : {cam.num(result['shift_m'])} m", drawing)
        self.assertIn(f"plateau {cam.num(result['plateau_m'])} m", drawing)

    def test_the_export_schemas_show_what_the_export_computation_returns_on_their_scene(self):
        """Rapport des exports (2026-12-22) : l'insertion et le dépassement dessinés sont ceux que
        `insertion_rows` / `overtaking_rows` rendent sur la scène — ses colonnes, pas des nombres écrits."""
        from wama.common.tests.tests_app_about import _report_module
        cam = _report_module('cam_analyzer_schemas')
        row, _shuttle, _car = cam.insertion_of_the_scene()
        self.assertTrue(row['inserted'] and row['before_shuttle'])
        self.assertLess(row['t0_s'], row['t1_s'])
        self.assertLess(row['t1_s'], row['t2_s'])
        insertion = cam.schema_insertion()[0]
        for key in ('t0_s', 't1_s', 't2_s', 'd1_m', 'pet_s'):
            self.assertIn(cam.num(row[key]), insertion, key)
        self.assertIn(f"+{cam.num(row['gap_to_shuttle_at_t1_m'])} m", insertion)
        ttc, _first, _second = cam.ttc_of_the_scene()
        self.assertIn(f"contact dans {cam.num(ttc)} s", cam.schema_insertion()[1])
        row, _shuttle, _car = cam.overtake_of_the_scene()
        self.assertEqual(('vehicle_overtakes_shuttle', 'left', True), (row['direction'], row['side'], row['cut_in']))
        overtake = cam.schema_overtake()[0]
        self.assertIn(f"écart {cam.num(row['lateral_gap_min_m'])} m", overtake)
        self.assertIn(f"à {cam.num(row['cut_in_gap_m'])} m de son avant", overtake)
