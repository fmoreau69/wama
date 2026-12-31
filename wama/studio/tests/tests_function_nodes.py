"""D13 — le nœud `function` du kind `pipeline`, de bout en bout (2026-09-09).

`WAMA_DATA_WORLD §9undecies.2` (tranchée le 24/08) : UN seul kind `pipeline`, étendu d'un
nœud `function` ; la différence app / fonction se traite dans l'EXÉCUTEUR. Ces tests attestent
les trois lieux où la décision devait être codée — le validateur du kind, le lancement, le
dispatch de `run_pipeline_task` — et le fait que la facette estimateur VOYAGE avec la donnée
d'un nœud à l'autre (c'est ce que `fuse_estimates` lit).

Le test qui compte est `LExecuteurDispatcheSurLeKindTest.test_une_chaine_de_fonctions_pures_
s_execute_en_process_et_range_sa_sortie` : sans lui, D13 serait « codée » dans le schéma
seulement, c'est-à-dire nulle part.
"""
import math
import os
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, RequestFactory


def _csv_trace(path, n=40):
    """Ligne droite à cap 37°, 1 fixe/s, sans bruit : le cap filtré doit converger vers 37."""
    lat0, lon0, m_lat = 45.7578, 4.8320, 111_320.0
    m_lon = m_lat * math.cos(math.radians(lat0))
    h = math.radians(37.0)
    with open(path, 'w', encoding='utf-8') as fh:
        fh.write('time,lat,lon\n')
        for i in range(n):
            e, n_ = 3.0 * i * math.sin(h), 3.0 * i * math.cos(h)
            fh.write(f'{float(i)},{lat0 + n_ / m_lat:.8f},{lon0 + e / m_lon:.8f}\n')


class LeKindPipelineAccepteUnNoeudFonctionTest(SimpleTestCase):
    def test_le_validateur_connait_le_kind_function_et_exige_sa_cle(self):
        from wama.common.manifests.builtin.pipeline import validate_pipeline_body
        ok = {'nodes': [{'id': 'a', 'kind': 'function', 'function': 'ego_track_filter'}], 'links': []}
        self.assertEqual(validate_pipeline_body(ok), [])
        sans_cle = {'nodes': [{'id': 'a', 'kind': 'function'}], 'links': []}
        errs = validate_pipeline_body(sans_cle)
        self.assertTrue(any("'function'" in e for e in errs), errs)
        inconnu = {'nodes': [{'id': 'a', 'kind': 'data_process', 'app': 'x'}], 'links': []}
        self.assertTrue(any('invalide' in e for e in validate_pipeline_body(inconnu)))

    def test_la_forme_canvas_se_traduit_en_kind_function_au_manifeste(self):
        """`function:<clé>` est une convention de PALETTE ; elle ne franchit pas le manifeste."""
        from wama.common.manifests.builtin.pipeline import graph_to_body, node_kind, function_key
        graph = {'nodes': [{'id': 'n1', 'app': 'dataset_input', 'x': 1, 'y': 2},
                           {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {'sigma_m': '1'}},
                           {'id': 'n3', 'app': 'studio_output'}],
                 'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}, {'from': 'n2', 'to': 'n3'}]}
        body = graph_to_body(graph)
        kinds = [n['kind'] for n in body['nodes']]
        self.assertEqual(kinds, ['source', 'function', 'sink'])
        fn = body['nodes'][1]
        self.assertEqual((fn['function'], fn['app'], fn['params']), ('ego_track_filter', None, {'sigma_m': '1'}))
        self.assertEqual(body['layout'], {'n1': {'x': 1, 'y': 2}})
        # les deux formes se relisent par les MÊMES lecteurs
        self.assertEqual(node_kind(fn), 'function')
        self.assertEqual(function_key(fn), 'ego_track_filter')
        self.assertEqual(function_key(graph['nodes'][1]), 'ego_track_filter')
        self.assertEqual(node_kind({'app': 'imager'}), 'app')


class LeLancementAccepteUnNoeudFonctionTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('studio_fn', password='x')

    def _launch(self, graph):
        from wama.studio.services.launch import launch_graph
        with mock.patch('wama.studio.tasks.run_pipeline_task.delay') as delay:
            delay.return_value = mock.Mock(id='fake-task')
            return launch_graph(self.user, graph)

    def test_un_graphe_de_fonctions_seules_est_lancable(self):
        """Avant D13 : « Aucun nœud-app exécutable » — une fonction du catalogue n'était rien."""
        run, err = self._launch({
            'nodes': [{'id': 'n1', 'app': 'dataset_input', 'params': {}},
                      {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {}}],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertIsNone(err)
        self.assertEqual(run.task_id, 'fake-task')

    def test_une_fonction_inconnue_connectee_est_refusee_avant_dispatch(self):
        run, err = self._launch({
            'nodes': [{'id': 'n1', 'app': 'dataset_input'}, {'id': 'n2', 'app': 'function:nexiste.pas'}],
            'links': [{'from': 'n1', 'to': 'n2'}]})
        self.assertIsNone(run)
        self.assertIn('non exécutable', err)


class LExecuteurDispatcheSurLeKindTest(TestCase):
    def setUp(self):
        from django.conf import settings
        self.user = get_user_model().objects.create_user('studio_exec', password='x')
        # Dans l'espace du COMPTE (2026-10-20) : « Jeu de données » lit son fichier par la règle de
        # la désignation (`media_paths.check_designation`) — il ne lisait que l'existence, donc
        # n'importe quel fichier sous MEDIA_ROOT, celui d'un autre compte compris.
        rel = os.path.join('users', str(self.user.pk), 'temp', 'trace.csv')
        abs_path = os.path.join(settings.MEDIA_ROOT, rel)
        os.makedirs(os.path.dirname(abs_path), exist_ok=True)
        _csv_trace(abs_path)
        self.rel = rel.replace(os.sep, '/')

    def _run(self, graph):
        from wama.studio.models import StudioRun
        from wama.studio.tasks import run_pipeline_task
        run = StudioRun.objects.create(user=self.user, graph=graph)
        run_pipeline_task(run.pk)      # appel DIRECT (in-process), comme le scénario nocturne
        run.refresh_from_db()
        return run

    def test_une_chaine_de_fonctions_pures_s_execute_en_process_et_range_sa_sortie(self):
        """dataset_input → ego_track_filter (pure) → fuse_estimates (pure, lit la facette que
        l'exécuteur a posée) → Sortie (CSV en médiathèque). Aucune file Celery : un nœud
        fonction pure est une transformation SYNCHRONE."""
        from wama.media_library.models import UserAsset
        run = self._run({
            'nodes': [
                {'id': 'n1', 'app': 'dataset_input',
                 'params': {'asset_path': self.rel, 'data_type': 'geo_track'}},
                {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {'sigma_m': '1.0'}},
                {'id': 'n3', 'app': 'function:fuse_estimates', 'params': {}},
                {'id': 'n4', 'app': 'studio_output', 'params': {'asset_name': 'cap-fusionne'}},
            ],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'},
                      {'from': 'n2', 'to': 'n3', 'to_port': 'estimates'},
                      {'from': 'n3', 'to': 'n4', 'to_port': 'work'}]})
        self.assertEqual(run.status, 'SUCCESS', run.error_message)
        etats = run.node_states
        # LIGNES D'EXÉCUTION (ROUTE §10.6 4.1) : les deux nœuds qui SONT des process (fonctions)
        # ont leur ligne `ProcessRun`, adressée par le run ; l'entrée et la sortie n'en ont pas.
        from wama.common.services import process_runs
        lines = {r.node_id: (r.process_kind, r.process_key, r.status) for r in process_runs.lines(run)}
        self.assertEqual(lines, {'n2': ('function', 'ego_track_filter', 'SUCCESS'),
                                 'n3': ('function', 'fuse_estimates', 'SUCCESS')})
        self.assertTrue(etats['n2']['output'].startswith('geo_track · 40 ligne(s)'), etats['n2'])
        self.assertIn('heading_f', etats['n2']['output'])
        self.assertTrue(etats['n3']['output'].startswith('timeseries · '), etats['n3'])
        self.assertIn('heading_sigma', etats['n3']['output'])
        asset = UserAsset.objects.get(user=self.user, name='cap-fusionne')
        self.assertEqual(asset.asset_type, 'document')
        with open(asset.file.path, encoding='utf-8') as fh:
            header = fh.readline().strip()
            rows = [l.split(',') for l in fh.read().strip().splitlines()]
        self.assertEqual(header, 'time,heading,heading_sigma,n_sources')
        caps = [float(r[1]) for r in rows[5:]]
        self.assertTrue(all(abs(c - 37.0) < 1.0 for c in caps), caps[:5])
        self.assertTrue(all(float(r[2]) == 3.0 for r in rows), "σ = celle déclarée sur le port (held, 3°)")
        try:
            asset.file.delete(save=False)
        except Exception:
            pass
        asset.delete()

    def test_a_node_that_waits_for_its_cpu_place_says_it_on_the_canvas_and_on_its_line(self):
        """2026-12-25 : the same wait as on a card (`process_runs.follow_wait`)."""
        from wama.common.services import process_runs
        from wama.common.services import resource_governor as gov
        from wama.studio.models import StudioRun
        takes, seen = iter([None, '0']), []

        def look(seconds):
            run = StudioRun.objects.latest('pk')
            seen.append((run.node_states['n2']['status'], process_runs.line(run, 'n2').status))

        with mock.patch.object(gov, '_redis', return_value=mock.Mock()), \
                mock.patch.object(gov, '_cpu_try_take', side_effect=lambda *args: next(takes)), \
                mock.patch.object(gov, '_cpu_give_back'), \
                mock.patch('time.sleep', side_effect=look):
            run = self._run({
                'nodes': [{'id': 'n1', 'app': 'dataset_input',
                           'params': {'asset_path': self.rel, 'data_type': 'geo_track'}},
                          {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {}}],
                'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertEqual('SUCCESS', run.status, run.error_message)
        self.assertEqual([('AWAITING_RESOURCES', 'AWAITING_RESOURCES')], seen)
        self.assertEqual('SUCCESS', process_runs.line(run, 'n2').status)

    def test_the_executor_passes_the_account_that_runs_whatever_the_graph_says(self):
        """Relecture à neuf du 2026-12-15 : `setdefault` laissait un `user_id` gardé dans un nœud (un
        graphe d'avant, un graphe bâti par l'assistant) choisir pour quel compte la tâche écrit. Le
        graphe TOURNE ici — la garde lisait le texte source (`inspect.getsource`) jusqu'à la
        revérification du même soir."""
        from wama.studio.tasks import EXECUTOR_ARG
        other = get_user_model().objects.create_user('studio_exec_other', password='x')
        received = []
        with mock.patch('wama.studio.tasks._run_app_function',
                        side_effect=lambda spec, params, *a, **k: received.append(params) or 'ok'):
            run = self._run({'nodes': [{'id': 'n1', 'app': 'function:studio.image_to_3d',
                                        'params': {EXECUTOR_ARG: other.pk}}], 'links': []})
        self.assertEqual(run.status, 'SUCCESS', run.error_message)
        (params,) = received
        self.assertEqual(self.user.pk, params[EXECUTOR_ARG])

    def test_a_task_receives_what_it_takes_and_only_what_its_node_offers(self):
        """2026-12-30 : the passes of the Lab, which take no account, were sent one (`TypeError`) ; and a setting written by
        hand in the graph reached any optional argument of the task — an absolute path of the disk."""
        import inspect

        from wama.common.catalog import function_catalog as fc
        from wama.common.services.process_pipeline import process_of_function
        from wama.studio.services.node_params import node_schema
        from wama.studio.tasks import EXECUTOR_ARG, _impl_callable
        fc.load_all()
        tried, hidden = 0, 0
        for key, spec in list(fc.FUNCTION_CATALOG.items()):
            if spec.binding != fc.Binding.APP or not spec.impl or process_of_function(key)[1] is not None:
                continue
            try:
                task = _impl_callable(spec.impl)
            except ValueError:
                continue
            if not hasattr(task, 'apply_async'):
                continue
            takes = set(inspect.signature(task.run).parameters)
            asked = {p['name'] for p in node_schema(f'function:{key}')['params']}
            ports = {port.key for port in spec.inputs}
            by_hand = takes - asked - ports - {EXECUTOR_ARG}
            sent = []
            done = mock.Mock(id='t', result='ok', ready=lambda: True, failed=lambda: False)
            with self.subTest(function=key), mock.patch.object(
                    type(task._get_current_object()), 'apply_async', lambda _task, kwargs=None, **_k: sent.append(kwargs) or done):
                run = self._run({'nodes': [{'id': 'n1', 'app': f'function:{key}', 'params': {
                    **{name: '/etc/hostname' for name in by_hand}, **{name: 'x' for name in ports},
                    **{name: 'x' for name in (asked & takes) - set(spec.defaults())}}}], 'links': []})
                self.assertEqual('SUCCESS', run.status, run.error_message)
                self.assertEqual((set(), set()), (set(sent[0]) - takes, set(sent[0]) & by_hand))
                self.assertEqual(EXECUTOR_ARG in takes, sent[0].get(EXECUTOR_ARG) == self.user.pk)
            tried, hidden = tried + 1, hidden + len(by_hand)
        self.assertGreater(tried, 10)
        self.assertGreater(hidden, 0, 'the witness : some task has an argument its node does not offer')

    def test_un_lien_SANS_to_port_alimente_le_PREMIER_port(self):
        """Le repli de `to_port`, et il a deux raisons d'exister — donc de se garder.

        1. Les graphes SAUVEGARDÉS AVANT le 2026-09-09 portent le RÔLE du port dans `to_port`
           (`travail`), pas son id : pour une fonction, aucun port ne s'appellerait ainsi.
        2. Un lien tracé sur un nœud à une seule entrée n'a rien à désambiguïser.
        Dans les deux cas la donnée doit entrer par le premier port, jamais se perdre en
        silence — c'est ce silence que ce test interdit.
        """
        for etiquette, lien in (('absent', {}), ('rôle hérité', {'to_port': 'travail'})):
            with self.subTest(to_port=etiquette):
                run = self._run({
                    'nodes': [{'id': 'n1', 'app': 'dataset_input',
                               'params': {'asset_path': self.rel, 'data_type': 'geo_track'}},
                              {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {}}],
                    'links': [dict({'from': 'n1', 'to': 'n2'}, **lien)]})
                self.assertEqual(run.status, 'SUCCESS', run.error_message)
                self.assertIn('heading_f', run.node_states['n2']['output'])

    def test_un_port_requis_non_alimente_NOMME_le_port_et_son_type(self):
        """`gps_map_match` a deux entrées dont une `reference` REQUISE (le référentiel
        routier). Sans elle, l'appel lèverait un `TypeError` illisible dans la tâche ; le
        message doit dire quel créneau manque et ce qu'il attend."""
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'dataset_input',
                       'params': {'asset_path': self.rel, 'data_type': 'geo_track'}},
                      {'id': 'n2', 'app': 'function:gps_map_match', 'params': {}}],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertEqual(run.status, 'FAILURE')
        self.assertIn('road_map', run.error_message)
        self.assertIn('road_map', run.error_message)      # le port
        self.assertIn('non alimenté', run.error_message)
        # Le nœud FAUTIF le dit, au canvas comme sur sa ligne d'exécution (il restait « en cours »).
        from wama.common.services import process_runs
        self.assertEqual(run.node_states['n2']['status'], 'FAILURE')
        self.assertEqual([(r.node_id, r.status) for r in process_runs.lines(run)],
                         [('n2', 'FAILURE')])

    def test_un_parametre_de_noeud_INCONVERTIBLE_est_refuse_par_son_nom(self):
        """Les params de nœud arrivent du formulaire en CHAÎNES. La coercition suit le
        `ParamSpec` ; ce qui ne se convertit pas doit être nommé, pas propagé jusqu'à un
        `ValueError` anonyme au fond d'une fonction numérique."""
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'dataset_input',
                       'params': {'asset_path': self.rel, 'data_type': 'geo_track'}},
                      {'id': 'n2', 'app': 'function:ego_track_filter',
                       'params': {'sigma_m': 'beaucoup'}}],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertEqual(run.status, 'FAILURE')
        self.assertIn('sigma_m', run.error_message)

    def test_un_parametre_VIDE_laisse_le_defaut_de_la_fonction(self):
        """Un champ de formulaire non renseigné arrive à '' — il ne doit pas écraser le défaut
        déclaré (même règle que le runner générique d'app)."""
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'dataset_input',
                       'params': {'asset_path': self.rel, 'data_type': 'geo_track'}},
                      {'id': 'n2', 'app': 'function:ego_track_filter',
                       'params': {'sigma_m': '', 'inconnu_de_la_fonction': '3'}}],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertEqual(run.status, 'SUCCESS', run.error_message)

    def test_un_amont_non_type_est_refuse_avec_un_message_qui_nomme_la_porte(self):
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'text_input', 'params': {'text': 'bonjour'}},
                      {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {}}],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertEqual(run.status, 'FAILURE')
        self.assertIn('Jeu de données', run.error_message)

    def test_la_source_JEU_DE_DONNEES_refuse_en_NOMMANT_ce_qui_manque(self):
        """Les trois refus de `dataset_input` — la surface que l'utilisateur touche en premier.

        Elle est la seule PORTE d'entrée d'une donnée typée dans un pipeline : ses messages
        sont ce qu'on lit quand un graphe ne part pas. Un refus muet ou générique s'y paierait
        à chaque essai. ⚠ Le type est DIT par l'utilisateur, jamais deviné d'une extension
        (card d'entrée de `WAMA_DATA_FUNCTION_CARDS §5`) : un type inconnu doit donc être
        refusé sur le vocabulaire, pas silencieusement ramené à `table`. Depuis le 2026-10-12, ce
        refus-là est celui de la PORTE commune des réglages (`checked_values` : le type est un
        choix de son schéma) — il nomme le réglage et la valeur.
        """
        cas = [
            ({}, 'choisissez'),                                              # rien de choisi
            ({'asset_path': 'nexiste/pas.csv'}, 'introuvable'),               # chemin mort
            ({'asset_path': self.rel, 'data_type': 'trajectoire'}, "data_type : 'trajectoire'"),
        ]
        for params, attendu in cas:
            with self.subTest(params=params):
                run = self._run({'nodes': [{'id': 'n1', 'app': 'dataset_input', 'params': params}],
                                 'links': []})
                self.assertEqual(run.status, 'FAILURE')
                self.assertIn(attendu, run.error_message)
                self.assertIn('Jeu de données', run.error_message,
                              "le message doit nommer le NŒUD, pas seulement la cause")

    def test_une_fonction_app_bound_est_un_job_qui_exige_ses_arguments(self):
        """`app`-bound → `impl` + poll. Sans `session_id`, rien ne part en file : l'erreur
        nomme l'argument requis, lu par introspection de la tâche."""
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'function:cam_analyzer.distance', 'params': {}}],
            'links': []})
        self.assertEqual(run.status, 'FAILURE')
        self.assertIn('session_id', run.error_message)


class LaPaletteServeLesFonctionsTest(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('studio_pal', password='x')

    def test_api_nodes_expose_les_fonctions_avec_la_forme_des_apps_et_la_taxonomie(self):
        from wama.studio.views import api_nodes
        req = RequestFactory().get('/studio/api/nodes/')
        req.user = self.user
        data = api_nodes(req)
        import json
        d = json.loads(data.content)
        node = d['nodes']['function:ego_track_filter']
        self.assertEqual(node['kind'], 'function')
        self.assertEqual(node['binding'], 'pure')
        self.assertEqual([p['id'] for p in node['inputs']], ['track'])
        self.assertEqual(set(node['inputs'][0]) >= {'id', 'label', 'group', 'types', 'multi'}, True)
        self.assertIn('table', node['output']['types'], "super-types servis : geo_track entre dans table")
        self.assertIn('geo_track', d['data_types'])

    def _nodes(self):
        import json
        from wama.studio.views import api_nodes
        req = RequestFactory().get('/studio/api/nodes/')
        req.user = self.user
        return json.loads(api_nodes(req).content)['nodes']

    def test_a_bound_process_follows_the_access_of_its_app(self):
        """A process of an app (`binding=APP`) is shown only to an account that may open the app —
        the same decision as the app node itself (2026-10-05). Before, the Lab passes were offered
        to an account the Lab is closed to."""
        from django.contrib.auth.models import Group
        nodes = self._nodes()
        self.assertNotIn('cam_analyzer', nodes)
        self.assertNotIn('function:cam_analyzer.distance', nodes)
        self.assertIn('function:ego_track_filter', nodes, 'a pure function has no app to follow')
        self.user.groups.add(Group.objects.get_or_create(name='role:recherche')[0])
        nodes = self._nodes()
        self.assertIn('function:cam_analyzer.distance', nodes)
        # Le NOM de l'app qui porte chaque process est servi avec lui, lu à son domicile — l'app
        # du Lab n'a pas de nœud d'app dans la palette, sa clé s'affichait (2026-12-16).
        from wama.common.app_registry import app_identity
        bound = {k: n for k, n in nodes.items() if n.get('kind') == 'function' and n.get('app')}
        self.assertTrue(bound)
        for key, node in bound.items():
            with self.subTest(key):
                self.assertEqual(node['app_label'], app_identity(node['app'])['label'])
                self.assertNotEqual(node['app_label'], node['app'], "le filtre montrait la clé")

    def test_un_port_de_fonction_emporte_sa_DESCRIPTION_jusqu_au_canvas(self):
        """Elle devient l'infobulle du port (smoke du 09/09 : elle n'était rendue nulle part).

        Le libellé reste la CLÉ — c'est le nom du créneau, et c'est lui que `to_port`
        sérialise ; un libellé inventé au passage divergerait du graphe sauvegardé.
        """
        from wama.common.catalog.function_catalog import function_node_ports
        ports = function_node_ports('gps_map_match')
        par_id = {p['id']: p for p in ports['inputs']}
        self.assertEqual(par_id['track']['label'], 'track')
        self.assertIn('Trace GPS', par_id['track']['description'])
        self.assertEqual(par_id['road_map']['group'], 'reference')
        self.assertIn('Polylignes', par_id['road_map']['description'])
        self.assertIn('description', ports['output'])

    def test_les_params_d_un_noeud_fonction_viennent_des_ParamSpec_et_de_la_signature(self):
        from wama.studio.services.node_params import node_schema
        pure = node_schema('function:ego_track_filter')['params']
        self.assertEqual({p['name'] for p in pure}, {'sigma_a', 'sigma_m', 'heading_min_speed_mps'})
        self.assertTrue(all(p['type'] == 'number' for p in pure),
                        'un réglage numérique se rend en NOMBRE, plus en champ texte')
        app = node_schema('function:cam_analyzer.distance')['params']
        # L'argument requis de la tâche, par introspection — nommé « Élément » (2026-12-15, vu au
        # navigateur : il s'affichait sous sa clé).
        self.assertEqual([('session_id', 'Élément')], [(p['name'], p['label']) for p in app])

    def test_a_node_asks_neither_the_account_nor_what_its_ports_receive(self):
        """2026-12-15, seen in the browser on « Image → objet 3D » : the inspector offered two text
        fields « image » and « user_id » — the image comes through the input PORT, the account from
        the executor. Every function node of the catalogue ; counter-proof above : an argument
        nothing feeds (`session_id`) is still asked."""
        from wama.common.catalog import function_catalog as fc
        from wama.common.services.process_pipeline import process_of_function
        from wama.studio.services.node_params import node_schema
        from wama.studio.tasks import EXECUTOR_ARG
        fc.load_all()
        checked = 0
        for key, spec in fc.FUNCTION_CATALOG.items():
            schema = node_schema(f'function:{key}')
            # Une ÉTAPE de card montre la ⚙ de l'étape (réglages de l'app, `step_schema`) : un
            # réglage y porte le nom d'un port (`prompt`) à bon droit.
            if (schema is None or spec.binding != fc.Binding.APP
                    or process_of_function(key)[1] is not None):
                continue
            checked += 1
            names = {p['name'] for p in schema['params']}
            fed = {EXECUTOR_ARG} | {port.key for port in spec.inputs}
            with self.subTest(function=key):
                self.assertEqual(set(), names & fed - set(spec.defaults()))
                # Et chaque champ montre un NOM, pas sa clé (2026-12-15, vu au navigateur : les 29
                # passes du cam_analyzer affichaient `session_id` / `session`).
                self.assertEqual([], [p['name'] for p in schema['params']
                                      if not (p.get('label') or '').strip()
                                      or p['label'] == p['name']])
        self.assertGreater(checked, 3)
        params = node_schema('function:studio.image_to_3d')['params']
        self.assertEqual(['resolution', 'foreground_ratio', 'model'], [p['name'] for p in params])


class ConnectedFolderFilesAreReadTest(TestCase):
    """A file DESIGNATED in a connected folder (`mounts/<id>/…`) is read where it lives (2026-10-22).

    The guard of the designation resolved it (`media_paths.check_designation`), then three readers
    opened `MEDIA_ROOT/<designated path>` — an address that does not exist for a mount: the « Jeu
    de données » source, the Sortie, and the lot file of a Studio entry card. They read through
    `media_paths.designated_file` now. The mount is simulated at its only resolver
    (`user_files.mounted_file`); everything else runs for real."""

    def setUp(self):
        import tempfile
        self.user = get_user_model().objects.create_user('studio_mount', password='x')
        self.folder = tempfile.mkdtemp()
        self.addCleanup(__import__('shutil').rmtree, self.folder, True)
        self.files = {'mounts/9/trace.csv': os.path.join(self.folder, 'trace.csv'),
                      'mounts/9/lot.txt': os.path.join(self.folder, 'lot.txt')}
        _csv_trace(self.files['mounts/9/trace.csv'])
        with open(self.files['mounts/9/lot.txt'], 'w', encoding='utf-8') as fh:
            fh.write('-i a.png\n-i b.png\n-i c.png\n')
        patcher = mock.patch('wama.common.services.user_files.mounted_file',
                             lambda path, user: self.files.get(str(path).lstrip('/')))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _run(self, graph):
        from wama.studio.models import StudioRun
        from wama.studio.tasks import run_pipeline_task
        run = StudioRun.objects.create(user=self.user, graph=graph)
        run_pipeline_task(run.pk)
        run.refresh_from_db()
        return run

    def test_the_dataset_source_reads_a_file_of_a_connected_folder(self):
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'dataset_input',
                       'params': {'asset_path': 'mounts/9/trace.csv', 'data_type': 'geo_track'}},
                      {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {}}],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertEqual(run.status, 'SUCCESS', run.error_message)
        self.assertTrue(run.node_states['n2']['output'].startswith('geo_track · 40 ligne(s)'))

    def test_the_output_stores_a_designated_file_of_a_connected_folder(self):
        from wama.media_library.models import UserAsset
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'media_import',
                       'params': {'entry': {'files': ['mounts/9/trace.csv']}}},
                      {'id': 'n2', 'app': 'studio_output', 'params': {'asset_name': 'from-mount'}}],
            'links': [{'from': 'n1', 'to': 'n2'}]})
        self.assertEqual(run.status, 'SUCCESS', run.error_message)
        asset = UserAsset.objects.get(user=self.user, name='from-mount')
        self.addCleanup(asset.delete)
        self.addCleanup(asset.file.delete, False)
        with open(asset.file.path, encoding='utf-8') as fh:
            self.assertEqual('time,lat,lon', fh.readline().strip())

    def test_the_dataset_source_reads_a_spreadsheet_through_the_data_reader(self):
        """« Jeu de données » lit son fichier par le lecteur tabulaire du monde Data, par le pont
        (`frames.frame_from_table`, 2026-10-22) — son ancien décodeur, `pandas.read_csv`, ne
        lisait qu'un CSV : un tableur était refusé."""
        from openpyxl import Workbook
        path = os.path.join(self.folder, 'trace.xlsx')
        book = Workbook()
        rows = [('time', 'lat', 'lon')] + [(float(i), 45.7578 + 2.4e-5 * i, 4.832 + 2.6e-5 * i)
                                           for i in range(40)]
        for row in rows:
            book.active.append(row)
        book.save(path)
        self.files['mounts/9/trace.xlsx'] = path
        run = self._run({
            'nodes': [{'id': 'n1', 'app': 'dataset_input',
                       'params': {'asset_path': 'mounts/9/trace.xlsx', 'data_type': 'geo_track'}},
                      {'id': 'n2', 'app': 'function:ego_track_filter', 'params': {}}],
            'links': [{'from': 'n1', 'to': 'n2', 'to_port': 'track'}]})
        self.assertEqual(run.status, 'SUCCESS', run.error_message)
        self.assertTrue(run.node_states['n2']['output'].startswith('geo_track · 40 ligne(s)'))

    def test_a_lot_file_of_a_connected_folder_is_read(self):
        from wama.common.app_registry import studio_node_ports
        from wama.studio.services.entries import lot_lines
        ports = (studio_node_ports('describer') or {}).get('inputs') or []
        self.assertEqual(3, len(lot_lines(self.user, 'mounts/9/lot.txt', ports, 'Lot')))
