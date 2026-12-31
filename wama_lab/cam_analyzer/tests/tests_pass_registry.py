"""Le registre des passes (`pass_tracking.PASSES`) — déclaration UNIQUE du pipeline (2026-09-07).

Le registre porte le graphe ET, depuis le 2026-10-04, les libellés du panneau (`Pass.label`, le
champ du `ProcessSpec` commun) : `AnalysisPass.PassType`, qui les portait à côté de lui — et qu'un
test devait tenir aligné —, est retiré avec la table. Les passes sont des lignes `ProcessRun`.

    python manage.py test wama_lab.cam_analyzer.tests.tests_pass_registry
"""
import unittest

from wama.common.models import JOB_SUCCESS as SUCCESS
from wama_lab.cam_analyzer.utils import pass_tracking as pt


class RegistreTest(unittest.TestCase):

    def test_every_pass_carries_its_panel_label(self):
        """Repris mot pour mot de l'ex-`AnalysisPass.PassType` : le panneau n'a plus d'autre source."""
        for p in pt.PASSES:
            with self.subTest(passe=p.key):
                self.assertTrue(p.label and p.label != p.key)
        self.assertEqual(pt._BY_KEY['global_tracking'].label, 'Tracking 360° (gids + trajectoires)')
        self.assertEqual(pt._BY_KEY['intersection_windows'].label, "Fenêtres d'intersection")

    def test_cles_uniques_et_etages_connus(self):
        self.assertEqual(len(set(pt.ORDER)), len(pt.ORDER))
        for p in pt.PASSES:
            with self.subTest(passe=p.key):
                self.assertIn(p.stage, ('analyse', 'calcul'))

    def test_toute_dependance_designe_une_passe_du_registre(self):
        for p in pt.PASSES:
            for d in p.depends_on:
                with self.subTest(passe=p.key, amont=d):
                    self.assertIn(d, pt._BY_KEY)

    def test_un_calcul_ne_depend_jamais_d_un_calcul_seul_sans_analyse_en_amont(self):
        """Un étage CALCUL dérive des données : remonter ses amonts doit toujours atteindre
        l'analyse (sinon la passe calculerait à partir de rien)."""
        def _racines(k, vus=None):
            vus = vus or set()
            for d in pt._DEPENDS_ON.get(k, []):
                if d not in vus:
                    vus.add(d); _racines(d, vus)
            return vus
        for p in pt.PASSES:
            if p.stage != 'calcul':
                continue
            with self.subTest(passe=p.key):
                self.assertTrue(any(pt._STAGE[r] == 'analyse' for r in _racines(p.key)))

    def test_les_derives_portent_les_MEMES_noms_pour_les_consommateurs_existants(self):
        # recompute_stale, get_passes_status et views lisent ces dicts par leur nom historique.
        self.assertEqual(set(pt._WATCHED), set(pt.ORDER))
        self.assertEqual(set(pt._STAGE), set(pt.ORDER))
        self.assertEqual(set(pt._DEPENDS_ON), set(pt.ORDER))
        self.assertEqual(pt._PER_CAMERA_PASSES, {'yolo_detect', 'yolopv2_lanes', 'sam3_markings',
                                                 'anonymize_detect', 'anonymize_blur',
                                                 'object_contours'})   # 2026-12-18, une ligne par caméra

    def test_les_valeurs_d_avant_le_registre_sont_CONSERVEES(self):
        """Empreinte des six dicts tels qu'ils étaient écrits à la main (relevé 2026-09-07) :
        le registre les REMPLACE, il ne doit pas les changer — sauf les deux dépendances
        ajoutées (depth ← yolo_detect, depth_calc ← depth), absentes à tort avant."""
        self.assertEqual(pt._WATCHED['yolo_detect'], ['model_path', 'iou_threshold', 'tracker'])
        # + les deux cadences le 2026-12-24 (Fabien : une cadence réglée au profil après la passe la périme)
        self.assertEqual(pt._WATCHED['sam3_markings'],
                         ['sam3_markings_enabled', 'sam3_markings_prompts', 'sam3_as_road_fallback', 'sam3_fps'])
        self.assertEqual(pt._WATCHED['temporal_segments'], ['target_classes', 'confidence'])
        self.assertEqual(pt._DEPENDS_ON['indicators'], ['global_tracking', 'distance'])
        self.assertEqual(pt._DEPENDS_ON['conflicts'], ['lane_events', 'distance'])
        self.assertEqual(pt._DEPENDS_ON['sam3_markings'], ['extraction', 'intersection_windows'])
        self.assertEqual(pt._STAGE['depth'], 'analyse')
        self.assertEqual(pt._STAGE['depth_calc'], 'calcul')
        self.assertEqual(pt._DEPENDS_ON['depth'], ['yolo_detect'])
        self.assertEqual(pt._DEPENDS_ON['depth_calc'], ['depth'])


class OrdreTopologiqueTest(unittest.TestCase):

    def test_tout_amont_precede_son_aval_sur_l_etage_calcul_entier(self):
        ordre = pt.topological_order(pt.stage_keys('calcul'))
        pos = {k: i for i, k in enumerate(ordre)}
        for k in ordre:
            for d in pt._DEPENDS_ON[k]:
                if d in pos:
                    with self.subTest(passe=k, amont=d):
                        self.assertLess(pos[d], pos[k])

    def test_le_cas_qui_a_motive_la_chaine(self):
        """`conflicts` ne doit JAMAIS partir avant `distance` ni `lane_events`."""
        ordre = pt.topological_order({'conflicts', 'distance', 'lane_events'})
        self.assertEqual(ordre, ['lane_events', 'distance', 'conflicts'])

    def test_les_amonts_absents_de_la_demande_ne_sont_pas_ajoutes(self):
        self.assertEqual(pt.topological_order({'indicators'}), ['indicators'])

    def test_a_egalite_l_ordre_de_declaration_est_conserve(self):
        self.assertEqual(pt.topological_order(pt.stage_keys('analyse')), pt.stage_keys('analyse'))

    def test_the_computation_stage_keeps_its_declared_order_through_the_common_sort(self):
        """The recalages are placed BEFORE the tracking by their position alone (no declared
        dependency — it would stale the tracking of every session that never played them). The
        common sort the registry delegates to since 2026-10-03 must keep that promise."""
        order = pt.topological_order(pt.stage_keys('calcul'))
        self.assertEqual(order, pt.stage_keys('calcul'))
        for before in ('lane_map_recalage', 'camera_intrinsics', 'ortho_correction'):
            self.assertLess(order.index(before), order.index('global_tracking'))
        # le contrôle des caméras est la mesure que lit la correction ortho sous ⚑ abeam_anchors
        # (2026-12-23) : jouée d'abord, par sa seule position aussi
        self.assertLess(order.index('marking_control'), order.index('ortho_correction'))
        # chaque mesure d'amont après celle qu'elle lit (2026-12-29)
        chain = ['camera_intrinsics', 'visual_yaw', 'depth_calc', 'lane_map_recalage', 'marking_control',
                 'ortho_correction', 'ground_relief', 'object_dimensions', 'global_tracking']
        self.assertEqual([k for k in order if k in chain], chain)


class AlignedOnTheCommonEngineTest(unittest.TestCase):
    """2026-10-03 (ROUTE §10.6 step ③) — the registry that was the MODEL of the common pipeline
    engine now USES it: a pass is a `ProcessSpec`, the sort and the stale rule are the common ones."""

    def test_a_pass_is_a_common_process_spec_and_the_registry_a_valid_common_pipeline(self):
        from wama.common.services.process_pipeline import AppPipeline, ProcessSpec
        self.assertTrue(all(isinstance(p, ProcessSpec) for p in pt.PASSES))
        pipeline = AppPipeline('cam_analyzer', pt.PASSES, label='Cam Analyzer')
        self.assertEqual([spec.key for spec in pipeline.ordered()], list(pt.ORDER))

    def _stale(self, profile, rows):
        """Rejoue `recompute_stale` sur des LIGNES COMMUNES (`Row` : passe → nœud, caméra → clé
        d'instance) ; rend le nombre de lignes périmées et l'état de chaque ligne après coup."""
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.models import JOB_STALE
        lines = [SimpleNamespace(node_id=r.pass_type, instance_key=r.camera or '',
                                 status=r.status, settings_snapshot=r.parameters) for r in rows]
        staled = []
        runs = SimpleNamespace(lines=lambda session: lines)
        with mock.patch.object(pt, '_common_runs', return_value=runs), \
                mock.patch.object(pt, '_stale_common_lines',
                                  side_effect=lambda session, pairs: staled.extend(pairs)):
            flipped = pt.recompute_stale(SimpleNamespace(profile=profile))
        states = {}
        for r in rows:
            gone = (r.pass_type, r.camera or '') in staled and r.status == SUCCESS
            states[(r.pass_type, r.camera)] = JOB_STALE if gone else r.status
        return flipped, states

    def test_the_stale_rule_is_the_common_one_with_one_node_per_camera_row(self):
        from types import SimpleNamespace as Row
        from wama.common.models import JOB_FAILURE, JOB_RUNNING, JOB_STALE
        profile = Row(model_path='new.pt', iou_threshold=0.5, tracker='bytetrack')
        kept = {'model_path': 'new.pt', 'iou_threshold': 0.5, 'tracker': 'bytetrack'}
        rows = [
            Row(pass_type='extraction', camera=None, status=SUCCESS, parameters={}),
            Row(pass_type='yolo_detect', camera='front', status=SUCCESS,
                parameters={**kept, 'model_path': 'old.pt'}),
            Row(pass_type='yolo_detect', camera='rear', status=SUCCESS, parameters=dict(kept)),
            Row(pass_type='yolopv2_lanes', camera='front', status=SUCCESS,
                parameters={'road_model_path': None}),
            Row(pass_type='lane_events', camera=None, status=SUCCESS, parameters={}),
            Row(pass_type='intersection_windows', camera=None, status=JOB_FAILURE,
                parameters={'intersections': None}),
            Row(pass_type='temporal_segments', camera=None, status=SUCCESS,
                parameters={'target_classes': None, 'confidence': None}),
            Row(pass_type='conflicts', camera=None, status=SUCCESS, parameters={}),
            Row(pass_type='depth', camera=None, status=JOB_RUNNING, parameters={}),
        ]
        flipped, states = self._stale(profile, rows)
        self.assertEqual(3, flipped)
        # 1. a watched setting changed — for THAT camera only ;
        self.assertEqual((JOB_STALE, SUCCESS),
                         (states[('yolo_detect', 'front')], states[('yolo_detect', 'rear')]))
        # 2. an upstream by camera counts as available while ONE of its rows succeeded ;
        self.assertEqual(SUCCESS, states[('lane_events', None)])
        # 3. cascade: an upstream in failure, or never played (`distance`), stales its downstream ;
        self.assertEqual(JOB_STALE, states[('temporal_segments', None)])
        self.assertEqual(JOB_STALE, states[('conflicts', None)])
        # 4. what did not return a result is never « stale ».
        self.assertEqual((JOB_FAILURE, JOB_RUNNING),
                         (states[('intersection_windows', None)], states[('depth', None)]))

    def test_nothing_is_stale_when_nothing_changed(self):
        from types import SimpleNamespace as Row
        profile = Row(model_path='m.pt', iou_threshold=0.5, tracker='t')
        rows = [Row(pass_type='extraction', camera=None, status=SUCCESS, parameters={}),
                Row(pass_type='yolo_detect', camera='front', status=SUCCESS,
                    parameters={'model_path': 'm.pt', 'iou_threshold': 0.5, 'tracker': 't'})]
        self.assertEqual(0, self._stale(profile, rows)[0])


class PipelineManifesteTest(unittest.TestCase):
    """D13 ③ (2026-09-09) : le registre `PASSES` EST un manifeste `pipeline` à nœuds `function`."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from wama.common.catalog.function_catalog import load_all, FUNCTION_CATALOG
        load_all()
        cls.catalogue = FUNCTION_CATALOG

    def test_chaque_passe_est_une_fonction_du_catalogue(self):
        """Une passe sans `FunctionSpec` ne peut pas devenir un nœud : elle serait invisible du
        pipeline exporté. `extraction`, `intersection_windows`, `depth_calc` ont été déclarées
        pour cette raison, et `prediction` renommée `indicators` (un nom pour trois objets)."""
        for p in pt.PASSES:
            with self.subTest(passe=p.key):
                self.assertIn(p.function_key, self.catalogue)

    def test_le_manifeste_pipeline_du_registre_s_extrait_et_est_VALIDE(self):
        from wama.common.manifests.ingest import extract, validate
        m = extract('pipeline', 'cam_analyzer')
        self.assertIsNotNone(m, "registre non inscrit (register_pipeline_source)")
        self.assertEqual(m['manifest_kind'], 'pipeline')
        self.assertEqual(list(validate(m) or []), [])
        body = m['body']
        self.assertEqual([n['id'] for n in body['nodes']], list(pt.ORDER))
        self.assertTrue(all(n['kind'] == 'function' and n['app'] is None for n in body['nodes']))
        self.assertEqual({n['function'] for n in body['nodes']}, {p.function_key for p in pt.PASSES})
        liens = {(l['from'], l['to']) for l in body['links']}
        self.assertEqual(liens, {(d, p.key) for p in pt.PASSES for d in p.depends_on})
        self.assertEqual(body['layout'], {}, "un registre n'a pas de présentation")

    def test_le_pipeline_est_ENUMERE_par_la_commande_d_export(self):
        """⚠ Défaut SILENCIEUX si personne ne garde ceci : `manifest_export --kind pipeline`
        énumère `registered_pipeline_keys()`, qui dépend de `load_all()` ayant importé le
        module déclarant de l'app. Si l'inscription disparaît (module renommé, `ready()`
        modifié, import cassé et avalé), la commande exporte **zéro** manifeste — et
        `--check` répond « corpus à jour » sur un corpus qui a perdu son pipeline.
        Rien ne lèverait : ni la commande, ni le contrôle, ni la suite.
        """
        from wama.common.manifests.builtin.pipeline import registered_pipeline_keys
        from wama.common.management.commands.manifest_export import _pipeline_keys
        self.assertIn('cam_analyzer', registered_pipeline_keys())
        self.assertIn('cam_analyzer', _pipeline_keys(),
                      "la commande d'export ne voit pas le pipeline : le corpus le perdrait "
                      "en silence")

    def test_le_manifeste_EXPORTE_est_celui_du_corpus(self):
        """Le fichier versionné doit être ce que le registre rend AUJOURD'HUI — sinon le
        corpus décrit un pipeline qui n'existe plus, et `--check` ne le dit qu'à l'export."""
        import json
        from pathlib import Path
        from django.conf import settings
        from wama.common.manifests.ingest import extract
        chemin = Path(settings.BASE_DIR) / 'manifests' / 'pipelines' / 'cam_analyzer.json'
        self.assertTrue(chemin.exists(), "le pipeline n'est pas au corpus")
        corpus = json.loads(chemin.read_text(encoding='utf-8'))
        vivant = extract('pipeline', 'cam_analyzer')
        self.assertEqual([n['id'] for n in corpus['body']['nodes']],
                         [n['id'] for n in vivant['body']['nodes']])
        self.assertEqual(corpus['body']['links'], vivant['body']['links'])

    def test_la_forme_canvas_du_registre_se_charge_dans_le_studio(self):
        """« UNE représentation, DEUX éditeurs » : le graphe est exactement celui que
        `wama-studio.js` sérialise (nodes id/app/params/process + links from/to/to_port). La
        DÉCLARATION de la passe vit sous `process`, jamais dans `params` (D1, 2026-10-18)."""
        g = pt.pipeline_graph()
        self.assertEqual(set(g), {'nodes', 'links'})
        for n in g['nodes']:
            self.assertTrue(n['app'].startswith('function:cam_analyzer.'))
            self.assertEqual(set(n['process']), {'stage', 'per_camera', 'gpu', 'watched', 'task'})
            self.assertEqual({}, n['params'])


class DispatchTest(unittest.TestCase):

    def test_chaque_task_declaree_existe_dans_tasks(self):
        import importlib
        tasks = importlib.import_module('wama_lab.cam_analyzer.tasks')
        for p in pt.PASSES:
            if p.task:
                with self.subTest(passe=p.key):
                    fn = getattr(tasks, p.task, None)
                    self.assertIsNotNone(fn, f"{p.task} absent de tasks.py")
                    self.assertTrue(hasattr(fn, 'si'), "doit être une tâche Celery (signature .si)")

    def test_a_pass_node_launches_the_task_its_button_dispatches(self):
        """Le nœud `function` d'une passe lance la tâche que son ▶ envoie (`dispatch_table`) :
        `global_tracking` pointait `_run_global_tracking(session)`, qui prend l'OBJET session — le
        nœud du pipeline exporté échouait au Studio (2026-12-16)."""
        from wama.common.catalog.function_catalog import FUNCTION_CATALOG, load_all
        load_all()
        dispatched = pt.dispatch_table()
        for p in pt.PASSES:
            if p.key in dispatched:
                with self.subTest(passe=p.key):
                    self.assertEqual(FUNCTION_CATALOG[p.function_key].impl,
                                     f'cam_analyzer.tasks:{p.task}')

    def test_les_passes_sans_task_sont_celles_portees_ailleurs(self):
        sans = {p.key for p in pt.PASSES if not p.task}
        # extraction = panneau RTMaps ; intersection_windows = synchrone (recompute_intersection_
        # windows) ; yolo/yolopv2 = process_session_task SEUL. ⚠ lane_events et distance ont bien
        # une tâche dédiée : enchaînées dans process_session_task quand YOLO tourne, elles se
        # relancent SEULES sinon (sans repayer YOLO) — 1ʳᵉ rédaction de ce test les excluait à tort.
        self.assertEqual(sans, {'extraction', 'intersection_windows', 'yolo_detect', 'yolopv2_lanes'})


if __name__ == '__main__':
    unittest.main(verbosity=2)
