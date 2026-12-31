"""Ouvrir au studio un pipeline DÉCLARÉ par une app (ROUTE §10.6 2.2, 2026-09-29).

« Tout ce qui s'exécute dans une file doit pouvoir s'ouvrir au studio » : le kind `pipeline`
savait traduire un graphe canvas en manifeste (`graph_to_body`), pas l'inverse, et le studio ne
listait que les pipelines de la base. 1ᵉʳ cas : les passes du cam_analyzer (complet + 2 étages).
"""
import json
from types import SimpleNamespace
from unittest import mock

from django.test import RequestFactory, SimpleTestCase, TestCase

from wama.common.manifests.builtin.pipeline import body_to_graph, graph_to_body, extract_pipeline


class BodyToGraphTest(SimpleTestCase):
    BODY = {
        'nodes': [{'id': 'a', 'kind': 'function', 'app': None, 'function': 'cam_analyzer.extraction',
                   'params': {'sigma': 2}, 'process': {'stage': 'analyse'}},
                  {'id': 'b', 'kind': 'app', 'app': 'transcriber', 'params': {}},
                  {'id': 'c', 'kind': 'sink', 'app': 'studio_output', 'params': {}}],
        'links': [{'from': 'a', 'to': 'b', 'to_port': 'travail'},
                  {'from': 'b', 'to': 'c', 'to_port': None}],
        'layout': {'a': {'x': 10, 'y': 20}},
    }

    def test_the_canvas_form_translates_back_to_the_same_manifest(self):
        g = body_to_graph(self.BODY)
        self.assertEqual(g['nodes'][0]['app'], 'function:cam_analyzer.extraction')
        self.assertEqual(({'sigma': 2}, {'stage': 'analyse'}),
                         (g['nodes'][0]['params'], g['nodes'][0]['process']))   # deux champs (D1)
        self.assertNotIn('process', g['nodes'][1])        # un nœud sans déclaration n'en reçoit pas
        back = graph_to_body(g)
        self.assertEqual(back['nodes'], self.BODY['nodes'])
        self.assertEqual(back['links'], self.BODY['links'])
        self.assertEqual(back['layout']['a'], {'x': 10, 'y': 20})     # position déclarée gardée

    def test_nodes_without_layout_are_laid_out_by_depth_without_overlap(self):
        m = extract_pipeline('cam_analyzer')
        g = body_to_graph(m['body'])
        pos = {n['id']: (n['x'], n['y']) for n in g['nodes']}
        self.assertEqual(len(set(pos.values())), len(pos))           # aucun chevauchement
        for l in g['links']:                                          # l'aval à droite de l'amont
            self.assertLess(pos[l['from']][0], pos[l['to']][0], l)

    def test_a_dependency_link_lands_on_the_port_whose_type_matches(self):
        g = body_to_graph(extract_pipeline('cam_analyzer')['body'])
        ports = {(l['from'], l['to']): l['to_port'] for l in g['links']}
        # `depth` a deux entrées (vidéo, détections) : la dépendance à YOLO porte les détections
        self.assertEqual(ports[('yolo_detect', 'depth')], 'detections')


class DeclaredPipelinesApiTest(SimpleTestCase):
    def _get(self, view, *args):
        req = RequestFactory().get('/studio/api/declared-pipelines/')
        # Un pipeline déclaré s'ouvre si ses nœuds sont accessibles au compte (`ROADMAP §29`
        # étape 4) : la décision des apps lit le profil et les rôles. Un DÉVELOPPEUR ouvre ceux du
        # cam_analyzer, réservé aux rôles recherche et ingénierie.
        req.user = SimpleNamespace(is_authenticated=True, id=1, is_superuser=False, username='',
                                   profile=SimpleNamespace(account_tier='developpeur'),
                                   groups=SimpleNamespace(all=lambda: []))
        return view(req, *args)

    def test_the_studio_lists_the_cam_analyzer_pipelines(self):
        from wama.studio import views
        data = json.loads(self._get(views.api_declared_pipelines).content)
        keys = {p['key'] for p in data['pipelines']}
        self.assertTrue({'cam_analyzer', 'cam_analyzer.analyse', 'cam_analyzer.calcul'} <= keys)

    def test_a_declared_pipeline_opens_as_a_canvas_graph(self):
        from wama.studio import views
        from wama_lab.cam_analyzer.utils.pass_tracking import PASSES
        d = json.loads(self._get(views.api_declared_pipeline_detail, 'cam_analyzer').content)
        self.assertTrue(d['declared'])
        self.assertEqual(len(d['graph']['nodes']), len(PASSES))
        self.assertTrue(all(n['app'].startswith('function:cam_analyzer.') for n in d['graph']['nodes']))

    def test_an_unknown_key_is_a_404(self):
        from wama.studio import views
        self.assertEqual(self._get(views.api_declared_pipeline_detail, 'nope').status_code, 404)


class CamAnalyzerStagesTest(SimpleTestCase):
    def test_no_analysis_pass_depends_on_a_calculation(self):
        """Les deux étages se chaînent en sous-pipelines (ROUTE §10.6 3.4) : une ANALYSE qui
        dépend d'un CALCUL le rendrait impossible (cas d'`ortho_recalage` le 2026-09-28)."""
        from wama_lab.cam_analyzer.utils import pass_tracking as pt
        for p in pt.PASSES:
            if p.stage == 'analyse':
                for d in p.depends_on:
                    self.assertEqual(pt._STAGE[d], 'analyse', f'{p.key} ← {d}')

    def test_the_two_stages_cover_every_pass_exactly_once(self):
        from wama_lab.cam_analyzer.utils import pass_tracking as pt
        a = [n['id'] for n in extract_pipeline('cam_analyzer.analyse')['body']['nodes']]
        c = [n['id'] for n in extract_pipeline('cam_analyzer.calcul')['body']['nodes']]
        self.assertEqual(sorted(a + c), sorted(pt.ORDER))
        self.assertFalse(set(a) & set(c))

    def test_the_declared_keys_are_those_of_the_registry(self):
        from wama.common.manifests.builtin.pipeline import registered_pipeline_keys
        from wama_lab.cam_analyzer.utils.pass_tracking import PIPELINES
        self.assertTrue(set(PIPELINES) <= set(registered_pipeline_keys()))


class PipelinesPageTest(TestCase):
    """La page du registre `pipelines` (2026-12-08) : les pipelines enregistrés que le compte voit,
    avec leurs gestes (`_owned_row_gestures.html`), et l'adresse qui les ouvre au Studio ; la
    suppression du Studio passe par le retrait commun (`ownership.remove_row`)."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model

        from wama.studio.models import StudioPipeline
        User = get_user_model()
        cls.author = User.objects.create_user('pp_author', password='x')
        cls.other = User.objects.create_user('pp_other', password='x')
        # Both go THROUGH the Studio's gate (its declared roles), never a superuser : otherwise the
        # Studio's routes answer 403 to anyone, and a refusal proves nothing about the removal rule.
        from django.contrib.auth.models import Group

        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        for role in (DEFAULT_APP_ACCESS.get('studio') or {}).get('roles', []):
            group = Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0]
            cls.author.groups.add(group)
            cls.other.groups.add(group)
        cls.pipe = StudioPipeline.objects.create(user=cls.author, name='pp-chain',
                                                 graph={'nodes': [{'id': 1}, {'id': 2}]})

    def test_the_author_sees_it_with_its_gestures_and_its_studio_address(self):
        from django.urls import reverse
        self.client.force_login(self.author)
        page = self.client.get(reverse('studio:pipelines_catalog'))
        self.assertEqual(200, page.status_code)
        row = next(p for p in page.context['saved'] if p['pk'] == self.pipe.pk)
        self.assertEqual((2, 'à moi'), (row['nodes'], row['provenance']))
        html = page.content.decode()
        self.assertIn(f'?pipeline={self.pipe.pk}', html)
        self.assertIn('data-wama-share="pipelines"', html)
        self.assertIn('data-owned-gesture="delete"', html)
        self.assertNotIn('data-owned-gesture="promote"', html)     # un pipeline système est déclaré en code

    def test_another_account_does_not_see_it(self):
        from django.urls import reverse
        self.client.force_login(self.other)
        page = self.client.get(reverse('studio:pipelines_catalog'))
        self.assertNotIn(self.pipe.pk, [p['pk'] for p in page.context['saved']])

    def test_the_studio_removes_it_by_the_common_removal_its_shares_closed(self):
        from django.urls import reverse

        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import target_of
        from wama.common.services.sharing import share_with_person
        from wama.studio.models import StudioPipeline
        share_with_person(self.author, self.pipe, StudioPipeline, self.other, 'read', surface='pipelines')
        url = reverse('studio:api_pipeline_detail', args=[self.pipe.pk])
        self.client.force_login(self.other)
        response = self.client.delete(url)                               # il le voit, il ne le retire pas
        self.assertEqual(403, response.status_code, response.content.decode())
        self.assertIn('auteur', response.json()['error'], 'refusé par la règle de retrait, pas par la porte')
        self.client.force_login(self.author)
        response = self.client.delete(url)
        self.assertEqual(200, response.status_code, response.content.decode())
        object_type, object_id = target_of(self.pipe)
        self.assertFalse(StudioPipeline.objects.filter(pk=self.pipe.pk).exists())
        self.assertFalse(ObjectGrant.in_force().filter(object_type=object_type,
                                                       object_id=object_id).exists())


class SharedPipelineTest(TestCase):
    """What a SHARED pipeline allows (Fabien, 2026-12-30 : « le niveau de partage définit ce que l'utilisateur qui reçoit
    le partage a le droit de faire ») : read, the results ; fork, run and change one's own version ; collaborate, run and
    change it together. Its nodes and its entry files come with it, for it alone ; so does the Studio, when closed."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        from django.contrib.auth.models import Group

        from wama.accounts.permissions import GROUP_PREFIX
        from wama.studio.models import StudioPipeline

        def account(name, *trades):
            user = get_user_model().objects.create_user(name, password='x')
            user.groups.add(*[Group.objects.get_or_create(name=f'{GROUP_PREFIX}{t}')[0] for t in trades])
            return user
        cls.author = account('sp_author', 'recherche', 'ingenierie')
        cls.engineer = account('sp_engineer', 'ingenierie')          # the Studio, not the Reader
        cls.plain = account('sp_plain')                              # neither
        cls.reader = account('sp_reader', 'recherche', 'ingenierie')  # both : nothing is lent to them
        cls.graph = {'nodes': [{'id': 'in', 'app': 'media_import', 'x': 0, 'y': 0, 'params': {
                                   'entry': {'files': [f'users/{cls.author.pk}/temp/page.png']}}},
                               {'id': 'r', 'app': 'reader', 'x': 300, 'y': 0, 'params': {}}],
                     'links': [{'from': 'in', 'to': 'r', 'to_port': 'work'}]}
        cls.pipe = StudioPipeline.objects.create(user=cls.author, name='sp-read-page', graph=cls.graph)

    def setUp(self):
        import shutil
        import tempfile
        from pathlib import Path

        from django.test import override_settings
        media = tempfile.mkdtemp(prefix='wama_shared_pipeline_')
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)
        self.entry = f'users/{self.author.pk}/temp/page.png'
        self.secret = f'users/{self.author.pk}/temp/secret.png'
        for rel in (self.entry, self.secret):
            path = Path(media) / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'PNG')

    def share(self, person, mode):
        from wama.common.services.sharing import share_with_person
        from wama.studio.models import StudioPipeline
        return share_with_person(self.author, self.pipe, StudioPipeline, person, mode, surface='pipelines')

    def call(self, person, method, route, args=(), body=None):
        from django.urls import reverse
        self.client.force_login(person)
        send = getattr(self.client, method)
        url = reverse(f'studio:{route}', args=args)
        return send(url) if body is None else send(url, json.dumps(body), content_type='application/json')

    def run_it(self, person, graph=None, pk=None):
        from unittest import mock
        with mock.patch('wama.studio.tasks.run_pipeline_task.delay', return_value=SimpleNamespace(id='t')):
            return self.call(person, 'post', 'api_pipeline_run', [pk or self.pipe.pk], {'graph': graph or self.graph})

    def finished_run(self, user, pipeline, saved=True):
        from wama.common.models import JOB_SUCCESS
        from wama.reader.models import ReadingItem
        from wama.studio.models import StudioRun
        from wama.studio.services.user_pipelines import audience, content_mark
        marks = {'saved_graph': content_mark(pipeline), 'shared_with': audience(pipeline)}
        card = ReadingItem.objects.create(user=user, original_filename='page.png', status=JOB_SUCCESS,
                                          result_text='the text read')
        return card, StudioRun.objects.create(
            user=user, pipeline=pipeline, graph={**self.graph, **(marks if saved else {})},
            status=JOB_SUCCESS,
            node_states={'r': {'status': JOB_SUCCESS, 'item_id': card.pk, 'output': 'the text read'}})

    def test_every_mode_of_a_card_is_offered_and_the_registry_admits_no_gap(self):
        from wama.common.registries import get
        from wama.common.services.sharing import SHARE_MODES
        registry = get('pipelines')
        self.assertEqual({m['key'] for m in SHARE_MODES}, set(registry.share_modes))
        self.assertFalse(registry.missing)

    def test_read_gives_the_results_and_nothing_else(self):
        card, run = self.finished_run(self.author, self.pipe)
        for person in (self.engineer, self.plain):
            with self.subTest(person=person.username):
                self.assertEqual({403, 404}, {403, 404} | {self.call(person, 'get', 'api_run_status', [run.pk]).status_code},
                                 'the witness : nothing before the share')
                self.share(person, 'read')
                self.assertEqual(403, self.call(person, 'get', 'api_pipeline_detail', [self.pipe.pk]).status_code)
                self.assertIn(self.run_it(person).status_code, (400, 403))
                self.assertEqual(403, self.call(person, 'post', 'api_pipeline_detail', [self.pipe.pk],
                                                {'graph': self.graph}).status_code)
                seen = self.call(person, 'get', 'api_run_status', [run.pk]).json()
                self.assertEqual(1, seen['results']['count'], seen)
                self.assertNotIn('node_states', seen)
                self.assertEqual(200, self.call(person, 'get', 'api_run_download', [run.pk]).status_code)
                page = self.call(person, 'get', 'pipelines_catalog')
                self.assertContains(page, 'data-pipeline-mode="read"')
                self.assertContains(page, f'/studio/api/run/{run.pk}/download/')
                self.assertNotContains(page, f'?pipeline={self.pipe.pk}')

    def test_received_to_read_it_is_not_run_even_with_every_app_open(self):
        self.share(self.reader, 'read')
        refused = self.run_it(self.reader)
        self.assertEqual(400, refused.status_code)
        self.assertIn('lecture seule', refused.json()['error'])

    def test_a_run_tried_before_the_share_is_not_shown(self):
        _card, tried = self.finished_run(self.author, self.pipe, saved=False)
        self.share(self.engineer, 'collaborate')
        self.assertEqual(404, self.call(self.engineer, 'get', 'api_run_status', [tried.pk]).status_code)
        self.assertNotContains(self.call(self.engineer, 'get', 'pipelines_catalog'), f'/studio/api/run/{tried.pk}/download/')
        self.assertEqual(200, self.call(self.author, 'get', 'api_run_status', [tried.pk]).status_code)

    def test_a_result_its_owner_protected_stays_with_them(self):
        from wama.common.services.protection import set_level
        card, run = self.finished_run(self.author, self.pipe)
        self.share(self.engineer, 'read')
        set_level(self.author, card, 'locked')
        seen = self.call(self.engineer, 'get', 'api_run_status', [run.pk]).json()
        self.assertEqual(0, seen['results']['count'], seen)
        self.assertEqual(404, self.call(self.engineer, 'get', 'api_run_download', [run.pk]).status_code)

    def test_what_its_nodes_say_never_quotes_a_protected_or_removed_result(self):
        from wama.common.services.protection import set_level
        from wama.tool_api import execute_tool
        card, run = self.finished_run(self.author, self.pipe)
        self.share(self.engineer, 'collaborate')

        def quoted(person):
            told = execute_tool('get_studio_run_status', {'run_id': run.pk}, person)['runs'][0]['node_states']
            return [('output' in states['r']) for states in (
                self.call(person, 'get', 'api_run_status', [run.pk]).json()['node_states'], told)]
        self.assertEqual([True, True], quoted(self.engineer), 'the witness')
        set_level(self.author, card, 'locked')
        self.assertEqual(([False, False], [True, True]), (quoted(self.engineer), quoted(self.author)))
        type(card).objects.filter(pk=card.pk).delete()
        self.assertEqual([False, False], quoted(self.engineer))

    def test_fork_runs_and_saves_ones_own_version_and_the_original_never_moves(self):
        from wama.studio.models import StudioPipeline, StudioRun
        for person in (self.engineer, self.plain):
            with self.subTest(person=person.username):
                self.share(person, 'fork')
                answer = self.run_it(person)
                self.assertEqual(200, answer.status_code, answer.content.decode())
                own = StudioPipeline.objects.get(pk=answer.json()['pipeline']['id'])
                self.assertEqual((person, self.graph), (own.user, own.graph))
                self.assertEqual(own, StudioRun.objects.get(pk=answer.json()['run_id']).pipeline)
                moved = {**self.graph, 'nodes': [self.graph['nodes'][0], {**self.graph['nodes'][1], 'params': {'language': 'fr'}}]}
                saved = self.call(person, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': moved})
                self.assertEqual(own.pk, saved.json()['id'], 'one version per person, whichever is aimed at')
                self.pipe.refresh_from_db()
                own.refresh_from_db()
                self.assertEqual((self.graph, moved), (self.pipe.graph, own.graph))
                listed = [p['id'] for p in self.call(person, 'get', 'api_pipelines').json()['pipelines']]
                self.assertEqual([own.pk], listed, 'the version stands for the original')

    def test_saving_first_in_fork_makes_the_version_and_leaves_the_original(self):
        from wama.studio.models import StudioPipeline
        self.share(self.plain, 'fork')
        moved = {**self.graph, 'nodes': [self.graph['nodes'][0], {**self.graph['nodes'][1], 'params': {'language': 'fr'}}]}
        saved = self.call(self.plain, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': moved})
        own = StudioPipeline.objects.get(user=self.plain)
        self.pipe.refresh_from_db()
        self.assertEqual((own.pk, moved, self.graph), (saved.json()['id'], own.graph, self.pipe.graph))

    def test_collaborate_changes_the_pipeline_itself_and_its_runs_are_common(self):
        self.share(self.plain, 'collaborate')
        moved = {**self.graph, 'nodes': [self.graph['nodes'][0], {**self.graph['nodes'][1], 'params': {'language': 'fr'}}]}
        saved = self.call(self.plain, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': moved})
        self.assertEqual((200, self.pipe.pk), (saved.status_code, saved.json().get('id')))
        self.pipe.refresh_from_db()
        self.assertEqual(moved, self.pipe.graph)
        answer = self.run_it(self.plain, moved).json()
        self.assertEqual(self.pipe.pk, answer['pipeline']['id'])
        seen = self.call(self.author, 'get', 'api_run_status', [answer['run_id']])
        self.assertEqual(200, seen.status_code)
        self.assertIn('node_states', seen.json())
        self.assertEqual(403, self.call(self.plain, 'delete', 'api_pipeline_detail', [self.pipe.pk]).status_code)

    def test_a_graph_tried_without_saving_is_ones_own_run(self):
        self.share(self.engineer, 'collaborate')
        tried = {**self.graph, 'nodes': [self.graph['nodes'][0], {**self.graph['nodes'][1], 'params': {'language': 'en'}}]}
        answer = self.run_it(self.engineer, tried).json()
        self.assertNotIn('pipeline', answer)
        self.assertEqual(404, self.call(self.author, 'get', 'api_run_status', [answer['run_id']]).status_code)

    def test_its_closed_nodes_run_in_this_pipeline_and_nowhere_else(self):
        from unittest import mock

        from wama.accounts.permissions import accessible
        from wama.studio import tasks
        self.share(self.engineer, 'collaborate')
        opened = self.call(self.engineer, 'get', 'api_pipeline_detail', [self.pipe.pk]).json()
        self.assertEqual(['reader'], list(opened['lent']['nodes']))
        self.assertNotIn('reader', self.call(self.engineer, 'get', 'api_nodes').json()['nodes'])
        run_id = self.run_it(self.engineer).json()['run_id']
        during = []
        with mock.patch.object(tasks, '_execute_run',
                               side_effect=lambda run, task: during.append(accessible(run.user, 'app', 'reader'))):
            tasks.run_pipeline_task.run(run_id)
        self.assertEqual([True], during)
        self.assertFalse(accessible(self.engineer, 'app', 'reader'), 'closed again once the run is over')
        with mock.patch('wama.studio.tasks.run_pipeline_task.delay'):
            alone = self.call(self.engineer, 'post', 'api_run', (), {'graph': self.graph})
        self.assertEqual(400, alone.status_code, 'the same graph outside the shared pipeline')

    def test_a_forged_loan_in_the_graph_is_ignored(self):
        from wama.studio.models import StudioRun
        self.share(self.engineer, 'collaborate')
        forged = {**self.graph, 'lent_apps': ['transcriber']}
        run = StudioRun.objects.get(pk=self.run_it(self.engineer, forged).json()['run_id'])
        self.assertEqual(['reader'], run.graph['lent_apps'])
        with_nothing_lent = {**self.graph, 'lent_apps': ['transcriber'], 'saved_graph': True, 'nodes': [
            self.graph['nodes'][0], {**self.graph['nodes'][1], 'params': {'language': 'en'}}]}
        tried = StudioRun.objects.get(pk=self.run_it(self.author, with_nothing_lent).json()['run_id'])
        self.assertEqual(set(), {'lent_apps', 'saved_graph'} & set(tried.graph))

    def test_a_collaborator_adds_only_what_is_theirs_to_add(self):
        self.share(self.engineer, 'collaborate')
        node = {**self.graph, 'nodes': self.graph['nodes'] + [{'id': 't', 'app': 'transcriber', 'params': {}}]}
        refused = self.call(self.engineer, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': node})
        self.assertEqual(403, refused.status_code)
        file = {**self.graph, 'nodes': [{**self.graph['nodes'][0], 'params': {'entry': {'files': [self.secret]}}},
                                        self.graph['nodes'][1]]}
        refused = self.call(self.engineer, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': file})
        self.assertEqual(403, refused.status_code, 'naming a private file of the author would open it')
        self.pipe.refresh_from_db()
        self.assertEqual(self.graph, self.pipe.graph)

    def _entry(self, rel):
        return {**self.graph, 'nodes': [{**self.graph['nodes'][0], 'params': {'entry': {'files': [rel]}}}, self.graph['nodes'][1]]}

    def _file_of(self, person, name='theirs.png'):
        from pathlib import Path

        from django.conf import settings
        rel = f'users/{person.pk}/temp/{name}'
        path = Path(settings.MEDIA_ROOT) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'PNG')
        return rel

    def test_a_file_a_collaborator_adds_is_given_to_the_author(self):
        from unittest import mock

        from wama.common.utils.media_paths import readable_by
        self.share(self.engineer, 'collaborate')
        theirs = self._file_of(self.engineer)
        with mock.patch('wama.common.services.protection.level_of_path', return_value='locked'):
            refused = self.call(self.engineer, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': self._entry(theirs)})
        self.assertEqual(403, refused.status_code, 'protected, it stays where it is')
        self.assertIn('sp_author', refused.json()['error'])
        saved = self.call(self.engineer, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': self._entry(theirs)}).json()
        self.pipe.refresh_from_db()
        (given,) = self.pipe.graph['nodes'][0]['params']['entry']['files']
        self.assertTrue(given.startswith(f'users/{self.author.pk}/'), given)
        self.assertEqual(self.pipe.graph, saved['graph'], 'the canvas takes the new address')
        self.assertEqual([True, True], [readable_by(given, person) for person in (self.author, self.engineer)])

    def test_a_common_run_reads_nothing_its_author_could_not(self):
        """The author names a file of the collaborator's : run by them, its result would come back to the author."""
        from wama.studio.models import StudioPipeline, StudioRun
        self.share(self.reader, 'collaborate')
        aimed = self._entry(self._file_of(self.reader))
        StudioPipeline.objects.filter(pk=self.pipe.pk).update(graph=aimed)
        refused = self.run_it(self.reader, aimed)
        self.assertEqual((400, 0), (refused.status_code, StudioRun.objects.count()))
        self.assertIn('sp_author', refused.json()['error'])

    def test_the_author_lends_only_what_is_theirs(self):
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.media_paths import readable_by
        from wama.reader.models import ReadingItem
        from wama.studio.models import StudioPipeline
        third = self._file_of(self.reader, 'third.png')
        card = ReadingItem.objects.create(user=self.reader, original_filename='third.png', input_file=third)
        share_with_person(self.reader, card, ReadingItem, self.author, 'read', surface='reader')
        StudioPipeline.objects.filter(pk=self.pipe.pk).update(graph=self._entry(third))
        self.share(self.engineer, 'fork')
        self.assertEqual([True, False], [readable_by(third, person) for person in (self.author, self.engineer)])

    def _written(self, app, params):
        return {'nodes': self.graph['nodes'] + [{'id': 'z', 'app': app, 'params': params}], 'links': self.graph['links']}

    def test_however_a_private_thing_of_the_author_is_named_a_collaborator_cannot_put_it_there(self):
        """The launch reads a name in many forms : each one would open the thing in a result."""
        from pathlib import Path

        from django.conf import settings

        from wama.media_library.models import UserAsset
        from wama.reader.models import ReadingItem
        self.share(self.reader, 'collaborate')
        voice = UserAsset.objects.create(user=self.author, name='sp-voice', asset_type='voice')
        card = ReadingItem.objects.create(user=self.author, original_filename='private.pdf')
        lot = self._file_of(self.reader, 'lot.txt')
        (Path(settings.MEDIA_ROOT) / lot).write_text(self.secret + '\n', encoding='utf-8')
        prose = self._file_of(self.reader, 'prose.txt')
        (Path(settings.MEDIA_ROOT) / prose).write_text(f'Good morning to all\n{self.secret}\n', encoding='utf-8')
        entry = lambda name: self._written('media_import', {'entry': {'files': [name]}})   # noqa: E731
        forms = {
            'plain': entry(self.secret), 'media/': entry(f'media/{self.secret}'), '/media/': entry(f'/media/{self.secret}'),
            'absolute': entry(str(Path(settings.MEDIA_ROOT) / self.secret)), 'backslashes': entry(self.secret.replace('/', '\\')),
            'a path that climbs back': entry(f'../{Path(settings.MEDIA_ROOT).name}/{self.secret}'),
            'climbing from inside': entry(f'users/../../{Path(settings.MEDIA_ROOT).name}/{self.secret}'),
            'climbing after media/': entry(f'media/../{Path(settings.MEDIA_ROOT).name}/{self.secret}'),
            'absolute and climbing': entry(f'{settings.MEDIA_ROOT}/../{Path(settings.MEDIA_ROOT).name}/{self.secret}'),
            'absolute, a dot in it': entry(str(Path(settings.MEDIA_ROOT)).replace('/', '/./', 1).replace('//', '/') + f'/{self.secret}'),
            'JSON text': self._written('media_import', {'entry': json.dumps({'files': [self.secret]})}),
            'a folder': entry(f'users/{self.author.pk}/temp'), 'nothing there': entry(f'users/{self.author.pk}/temp/guessed.png'),
            'a line of a batch file': self._written('media_import', {'entry': {'lot': lot}}),
            'a line after a line of prose': self._written('media_import', {'entry': {'lot': prose}}),
            'a voice': self._written('reader', {'voice': f'ua_{voice.pk}'}),
            'a card by its number': self._written('function:reader.read', {'item_id': str(card.pk)}),
            'a card to come': self._written('function:reader.read', {'item_id': str(card.pk + 1000)}),
            'a card, under the name of another node': {**self.graph, 'nodes': [*self.graph['nodes'], {
                'id': 'z', 'app': 'reader', 'kind': 'function', 'function': 'reader.read', 'params': {'item_id': str(card.pk)}}]},
        }
        for form, graph in forms.items():
            with self.subTest(form=form):
                answer = self.call(self.reader, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': graph})
                self.assertEqual(403, answer.status_code, answer.content.decode())
        self.pipe.refresh_from_db()
        self.assertEqual(self.graph, self.pipe.graph)

    def test_what_a_node_inside_a_nested_pipeline_is_told_is_judged_like_the_rest(self):
        """A pipeline node carries settings for the nodes it contains : a file, a lot, the number of a card."""
        from pathlib import Path

        from django.conf import settings

        from wama.common.services.sharing import share_with_person
        from wama.common.utils.media_paths import readable_by
        from wama.reader.models import ReadingItem
        from wama.studio.models import StudioPipeline
        around = lambda pipe, told: {'nodes': [{'id': 'P', 'app': f'pipeline:{pipe.pk}', 'params': told}], 'links': []}  # noqa: E731
        inner = StudioPipeline.objects.create(user=self.author, name='sp-steps', graph=self._written('function:reader.read', {}))
        outer = StudioPipeline.objects.create(user=self.author, name='sp-around-steps', graph=around(inner, {}))
        self.pipe = outer
        self.share(self.reader, 'collaborate')
        card = ReadingItem.objects.create(user=self.author, original_filename='private.pdf')
        lot = self._file_of(self.reader, 'lot.txt')
        (Path(settings.MEDIA_ROOT) / lot).write_text(self.secret + '\n', encoding='utf-8')
        for told in ({'z': {'item_id': str(card.pk)}}, {'in': {'entry': {'files': [self.secret]}}}, {'in': {'entry': {'lot': lot}}}):
            with self.subTest(told=told):
                answer = self.call(self.reader, 'post', 'api_pipeline_detail', [outer.pk], {'graph': around(inner, told)})
                self.assertEqual(403, answer.status_code, answer.content.decode())
        moved = {**outer.graph, 'nodes': [{**outer.graph['nodes'][0], 'x': 50}]}
        self.assertEqual(200, self.call(self.reader, 'post', 'api_pipeline_detail', [outer.pk], {'graph': moved}).status_code)
        # What its author tells it is lent like the rest, the lines of a lot included.
        given = self._file_of(self.author, 'given.txt')
        (Path(settings.MEDIA_ROOT) / given).write_text(self.secret + '\n', encoding='utf-8')
        self.assertFalse(readable_by(self.secret, self.reader))
        StudioPipeline.objects.filter(pk=outer.pk).update(graph=around(inner, {'in': {'entry': {'lot': given}}}))
        self.assertTrue(readable_by(self.secret, self.reader))
        # At the launch too : a third person told, in the pipeline they lent, the number of a card of who runs it.
        steps = StudioPipeline.objects.create(user=self.reader, name='sp-theirs-steps', graph=inner.graph)
        StudioPipeline.objects.filter(pk=steps.pk).update(graph=self._written_in_place_of_the_entry())
        theirs = StudioPipeline.objects.create(user=self.reader, name='sp-theirs-around', graph=around(steps, {'z': {'item_id': str(card.pk)}}))
        share_with_person(self.reader, theirs, StudioPipeline, self.author, 'fork', surface='pipelines')
        last = StudioPipeline.objects.create(user=self.author, name='sp-last', graph=around(theirs, {}))
        refused = self.run_it(self.author, last.graph, last.pk)
        self.assertEqual(400, refused.status_code, refused.content.decode())
        self.assertIn('sp_reader, à qui est « sp-theirs-around »', refused.json()['error'])

    def _written_in_place_of_the_entry(self):
        return {'nodes': [{'id': 'z', 'app': 'function:reader.read', 'params': {}}], 'links': []}

    def test_what_only_the_collaborator_opens_does_not_enter_either(self):
        """The author runs it too : a card, a folder, a voice of theirs would stop them ; a file is copied, whatever its form."""
        from pathlib import Path

        from django.conf import settings

        from wama.reader.models import ReadingItem
        self.share(self.reader, 'collaborate')
        theirs = self._file_of(self.reader)
        card = ReadingItem.objects.create(user=self.reader, original_filename='mine.pdf')
        for graph in (self._entry(f'users/{self.reader.pk}/temp'), self._written('function:reader.read', {'item_id': str(card.pk)})):
            answer = self.call(self.reader, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': graph})
            self.assertEqual(403, answer.status_code, answer.content.decode())
            self.assertIn('sp_author', answer.json()['error'])
        for form in (f'media/{theirs}', str(Path(settings.MEDIA_ROOT) / theirs), json.dumps([theirs])):
            with self.subTest(form=form):
                saved = self.call(self.reader, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': self._entry(form)})
                self.assertEqual(200, saved.status_code, saved.content.decode())
                self.pipe.refresh_from_db()
                (given,) = self.pipe.graph['nodes'][0]['params']['entry']['files']
                self.assertIn(f'users/{self.author.pk}/', given)
                self.assertNotIn(theirs, given)

    def test_a_node_its_author_could_not_place_does_not_enter(self):
        self.share(self.reader, 'collaborate')
        with mock.patch('wama.studio.services.palette.palette_nodes',
                        side_effect=lambda user: {'media_import': {}, 'reader': {}, **({'converter': {}} if user == self.reader else {})}):
            answer = self.call(self.reader, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': self._written('converter', {})})
        self.assertEqual(403, answer.status_code)
        self.assertIn('sp_author', answer.json()['error'])

    def test_a_node_never_works_on_someone_elses_card_nor_on_a_file_written_in_place_of_its_port(self):
        """The task a function node starts receives a number, or a path : it does not ask whose they are."""
        from wama.reader.models import ReadingItem
        from wama.studio.services.launch import check_graph
        card = ReadingItem.objects.create(user=self.author, original_filename='private.pdf')
        refused = lambda user, app, params: check_graph(user, {'nodes': [{'id': 'f', 'app': app, 'params': params}], 'links': []})[2]  # noqa: E731
        self.assertIn('introuvable', refused(self.reader, 'function:reader.read', {'item_id': str(card.pk)}))
        self.assertNotIn('introuvable', refused(self.author, 'function:reader.read', {'item_id': str(card.pk)}) or '')
        self.assertIn('secret.png', refused(self.reader, 'function:studio.cut_out', {'image': self.secret}) or '')
        self.assertNotIn('secret.png', refused(self.author, 'function:studio.cut_out', {'image': self.secret}) or '')

    def test_a_pipeline_it_contains_lends_only_what_its_own_author_has(self):
        """Someone writes, in a pipeline of theirs, the closed app or the private file of the one who contains it."""
        from wama.common.utils.media_paths import readable_by
        from wama.common.services.sharing import share_with_person
        from wama.studio.models import StudioPipeline
        from wama.studio.services.user_pipelines import deployed, lent_keys
        theirs = StudioPipeline.objects.create(user=self.engineer, name='sp-theirs', graph=self.graph)
        share_with_person(self.engineer, theirs, StudioPipeline, self.author, 'fork', surface='pipelines')
        outer = StudioPipeline.objects.create(user=self.author, name='sp-around', graph={
            'nodes': [{'id': 'P', 'app': f'pipeline:{theirs.pk}', 'params': {}}], 'links': []})
        self.pipe = outer
        self.share(self.plain, 'collaborate')
        self.assertIsNotNone(deployed(outer), 'the witness : it can be placed there')
        self.assertNotIn('reader', lent_keys(self.plain, outer), 'the engineer has not the Reader')
        self.assertFalse(readable_by(self.entry, self.plain))
        refused = self.run_it(self.author, outer.graph, outer.pk)
        self.assertEqual(400, refused.status_code)
        self.assertIn('sp_engineer', refused.json()['error'], "they would read what the author's file gave")
        StudioPipeline.objects.filter(pk=theirs.pk).update(user=self.author)
        self.assertIn('reader', lent_keys(self.plain, outer), 'the witness : both have it')

    def test_the_lines_of_a_lot_someone_else_holds_open_to_them_too(self):
        """They change its lines after sharing it : one of them could name what is private to who runs it."""
        from pathlib import Path

        from django.conf import settings

        from wama.common.services.sharing import share_with_person
        from wama.reader.models import ReadingItem
        from wama.studio.models import StudioPipeline, StudioRun
        lot = self._file_of(self.reader, 'lines.txt')
        card = ReadingItem.objects.create(user=self.reader, original_filename='lines.txt', input_file=lot)
        share_with_person(self.reader, card, ReadingItem, self.author, 'read', surface='reader')
        graph = {**self.graph, 'nodes': [{**self.graph['nodes'][0], 'params': {'entry': {'lot': lot}}}, self.graph['nodes'][1]]}
        StudioPipeline.objects.filter(pk=self.pipe.pk).update(graph=graph)
        for line, accepted in ((self.secret, False), (self._file_of(self.reader, 'page.png'), None)):
            (Path(settings.MEDIA_ROOT) / lot).write_text(line + '\n', encoding='utf-8')
            said = self.run_it(self.author, graph).json().get('error', '')
            self.assertEqual(accepted is False, 'sp_reader, à qui est ce fichier de lot' in said, said)
        self.assertEqual(0, StudioRun.objects.filter(user=self.author, graph__icontains='secret').count())

    def test_what_it_gave_before_the_share_when_it_did_something_else_stays_with_the_author(self):
        """Its entry, or a text written in the node of an app : the whole graph says what a result was drawn from. What ran
        while it was shared stays theirs, whatever it does since and whatever their mode becomes."""
        from wama.common.models import Project, ProjectMembership
        from wama.studio.models import StudioPipeline
        from wama.studio.services.user_pipelines import audience, readable_run
        seen = lambda person, run: self.call(person, 'get', 'api_run_status', [run.pk]).status_code   # noqa: E731
        project = Project.objects.create(code='SP-P', name='Project')
        ProjectMembership.objects.create(project=project, user=self.engineer)
        entry, reader = self.graph['nodes']
        other = {**self.graph, 'nodes': [entry, {**reader, 'params': {'language': 'fr'}}]}
        by_scope = lambda: StudioPipeline.objects.filter(pk=self.pipe.pk).update(visibility='project', scope_project=project)   # noqa: E731
        for change, shared in ((self._entry(self.secret), lambda: self.share(self.engineer, 'read')),
                               (other, lambda: self.share(self.engineer, 'collaborate')), (other, by_scope)):
            with self.subTest(change=change, shared=shared):
                self.pipe = StudioPipeline.objects.create(user=self.author, name=f'sp-then-{StudioPipeline.objects.count()}',
                                                          graph=self.graph)
                _card, old = self.finished_run(self.author, self.pipe)
                StudioPipeline.objects.filter(pk=self.pipe.pk).update(graph=change)
                self.pipe.refresh_from_db()
                _card, now = self.finished_run(self.author, self.pipe)
                moved = {**change, 'nodes': [{**n, 'x': 900} for n in change['nodes']]}
                StudioPipeline.objects.filter(pk=self.pipe.pk).update(graph=moved)
                shared()
                self.assertEqual((404, 200, 200), (seen(self.engineer, old), seen(self.engineer, now), seen(self.author, old)))
                self.pipe.refresh_from_db()
                self.assertEqual(1, len(audience(self.pipe)))
                _card, since = self.finished_run(self.author, self.pipe)
                StudioPipeline.objects.filter(pk=self.pipe.pk).update(graph=self._entry('users/0/x.png'))
                if shared is not by_scope:
                    self.share(self.engineer, 'fork')
                self.assertEqual((404, 404, 200), tuple(seen(self.engineer, run) for run in (old, now, since)))
        with self.assertNumQueries(1):                # the canvas asks for one's own every second
            readable_run(self.author, old.pk)

    def test_the_run_of_a_saved_pipeline_says_whom_it_is_shared_with(self):
        from wama.studio.models import StudioRun
        self.share(self.reader, 'read')
        answer = self.run_it(self.author, {**self.graph, 'shared_with': ['public']})
        self.assertEqual(200, answer.status_code, answer.content.decode())
        self.assertEqual([f'user:{self.reader.pk}'], StudioRun.objects.get(pk=answer.json()['run_id']).graph['shared_with'])
        tried = self.run_it(self.author, {**self._entry(self.secret), 'shared_with': ['public']})
        self.assertNotIn('shared_with', StudioRun.objects.get(pk=tried.json()['run_id']).graph)

    def test_what_another_writes_in_their_own_pipeline_opens_nothing(self):
        """A collaborator puts their OWN pipeline in it, then changes it as they please : what they write there is not already
        accepted here, and a private pipeline of the author does not run in their name."""
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.media_paths import readable_by
        from wama.reader.models import ReadingItem
        from wama.studio.models import StudioPipeline
        self.share(self.reader, 'collaborate')
        theirs = StudioPipeline.objects.create(user=self.reader, name='sp-theirs', graph=self._written_in_place_of_the_entry())
        share_with_person(self.reader, theirs, StudioPipeline, self.author, 'fork', surface='pipelines')
        there = [*self.graph['nodes'], {'id': 'P', 'app': f'pipeline:{theirs.pk}', 'params': {}}]
        StudioPipeline.objects.filter(pk=self.pipe.pk).update(graph={**self.graph, 'nodes': there})
        write = lambda pk, graph: self.call(self.reader, 'post', 'api_pipeline_detail', [pk], {'graph': graph})   # noqa: E731
        card = ReadingItem.objects.create(user=self.author, original_filename='private.pdf')
        step = self._written_in_place_of_the_entry()['nodes'][0]
        for inside, here in ((self._entry(self.secret), self._entry(self.secret)['nodes']),
                             ({'nodes': [{**step, 'params': {'item_id': str(card.pk)}}], 'links': []},
                              [*self.graph['nodes'], {**step, 'params': {'item_id': str(card.pk)}}]),
                             ({'nodes': [{'id': 'z', 'app': 'reader', 'params': {}}], 'links': []},
                              [*self.graph['nodes'], {**there[-1], 'params': {'z': {'item_id': str(card.pk)}}}])):
            with self.subTest(inside=inside):
                self.assertEqual(200, write(theirs.pk, inside).status_code, 'theirs : nothing judges it')
                answer = write(self.pipe.pk, {**self.graph, 'nodes': here if here[-1]['id'] == 'P' else [*here, there[-1]]})
                self.assertEqual(403, answer.status_code, answer.content.decode())
                self.assertFalse(readable_by(self.secret, self.reader))
        private = StudioPipeline.objects.create(user=self.author, name='sp-private', graph=self.graph)
        dead = {'nodes': [{'id': 'Q', 'app': f'pipeline:{private.pk}', 'params': {}}], 'links': []}
        self.assertEqual(200, write(theirs.pk, dead).status_code)
        self.pipe.refresh_from_db()
        refused = self.run_it(self.author, self.pipe.graph)
        self.assertEqual(400, refused.status_code, refused.content.decode())
        self.assertIn('sp-theirs', refused.json()['error'])
        moved = {**self.pipe.graph, 'nodes': [{**n, 'x': 70} for n in self.pipe.graph['nodes']]}
        self.assertEqual(200, write(self.pipe.pk, moved).status_code, 'a draft that does not unfold is still saved')

    def test_what_the_pipeline_a_collaborator_adds_brings_is_judged_too(self):
        """Told at the saving : its author could no longer run theirs."""
        from wama.common.services.sharing import share_with_person
        from wama.reader.models import ReadingItem
        from wama.studio.models import StudioPipeline
        self.share(self.reader, 'collaborate')
        for owner in (self.reader, self.author):
            with self.subTest(owner=owner.username):
                card = ReadingItem.objects.create(user=owner, original_filename='private.pdf')
                theirs = StudioPipeline.objects.create(user=self.reader, name=f'sp-brings-{owner.pk}', graph=self._written(
                    'function:reader.read', {'item_id': str(card.pk)}))
                share_with_person(self.reader, theirs, StudioPipeline, self.author, 'fork', surface='pipelines')
                answer = self.call(self.reader, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': {
                    **self.graph, 'nodes': [*self.graph['nodes'], {'id': 'P', 'app': f'pipeline:{theirs.pk}', 'params': {}}]}})
                self.assertEqual(403, answer.status_code, answer.content.decode())
                self.assertIn(f'n° {card.pk}', answer.json()['error'])

    def test_settings_that_are_not_settings_are_not_saved_and_break_no_reading(self):
        from wama.common.utils.media_paths import readable_by
        from wama.studio.models import StudioPipeline
        from wama.studio.services.designations import named
        self.share(self.engineer, 'fork')
        one = self.graph['nodes'][0]
        for nodes, links in (([{**one, 'params': 'text'}], []), (['text'], []), ([one], ['x']), ([one], [{'from': 'in'}]),
                             ([one, {**one, 'app': 'reader'}], []), ([{**one, 'id': {}}], []), ([{**one, 'id': 'P/in'}], []),
                             ([{**one, 'app': ['reader']}], []), ([{**one, 'app': 'pipeline:' + '9' * 5000}], []), ('text', [])):
            with self.subTest(nodes=str(nodes)[:80], links=links):
                graph = {'nodes': nodes, 'links': links}
                for answer in (self.call(self.author, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': graph}),
                               self.call(self.author, 'post', 'api_pipelines', body={'name': 'sp-new', 'graph': graph}),
                               self.run_it(self.author, graph)):
                    self.assertEqual(400, answer.status_code, answer.content.decode())
                with self.assertRaises(ValueError):
                    StudioPipeline(user=self.author, name='sp-new', graph=graph).save()
        odd = StudioPipeline.objects.create(user=self.author, name='sp-odd', graph={'nodes': [
            {'id': 'P', 'app': f'pipeline:{self.pipe.pk}', 'params': {'in': 'text'}}, {'id': 'z', 'app': 'pipeline:²'}],
            'links': []})
        self.pipe = odd
        self.share(self.engineer, 'fork')
        self.assertFalse(readable_by(self.secret, self.engineer))
        self.assertEqual(set(), named(odd.graph, self.author))

    def test_a_node_is_what_it_shows(self):
        """The readers also know the form of a manifest (`kind`, `pipeline`) : written beside `app`, it hid what would run."""
        from wama.reader.models import ReadingItem
        from wama.studio.models import StudioPipeline
        private = StudioPipeline.objects.create(user=self.author, name='sp-private', graph=self._entry(self.secret))
        self.share(self.reader, 'collaborate')
        hidden = {'id': 'Q', 'app': 'media_import', 'kind': 'pipeline', 'pipeline': str(private.pk), 'params': {}}
        graph = {**self.graph, 'nodes': [*self.graph['nodes'], hidden]}
        answer = self.call(self.reader, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': graph})
        self.assertEqual(403, answer.status_code, answer.content.decode())
        self.assertEqual(400, self.run_it(self.reader, graph).status_code)
        card = ReadingItem.objects.create(user=self.author, original_filename='private.pdf')
        step = {'id': 'z', 'app': 'reader', 'kind': 'function', 'function': 'reader.read', 'params': {'item_id': str(card.pk)}}
        refused = self.run_it(self.reader, {'nodes': [step], 'links': []})
        self.assertEqual(400, refused.status_code)
        self.assertIn(f'n° {card.pk}', refused.json()['error'])
        self.pipe.graph = graph
        self.pipe.save()
        self.pipe.refresh_from_db()
        self.assertEqual({'id': 'Q', 'app': f'pipeline:{private.pk}', 'params': {}}, self.pipe.graph['nodes'][-1])

    def test_a_voice_does_not_come_with_the_pipeline(self):
        """Sharing the voice of a person asks for their consent (`sharing._consent_gate`) : a pipeline never does it instead."""
        from wama.common.services.sharing import share_with_person
        from wama.media_library.models import UserAsset
        voice = UserAsset.objects.create(user=self.author, name='sp-voice', asset_type='voice')
        self.pipe.graph = self._written('reader', {'voice': f'ua_{voice.pk}'})
        self.pipe.save()
        self.share(self.reader, 'collaborate')
        refused = self.run_it(self.reader, self.pipe.graph)
        self.assertEqual(400, refused.status_code)
        self.assertIn(f'n° {voice.pk}', refused.json()['error'])
        share_with_person(self.author, voice, UserAsset, self.reader, 'read', consent=True)
        for person in (self.reader, self.author):
            answer = self.run_it(person, self.pipe.graph)
            self.assertEqual(200, answer.status_code, answer.content.decode())

    def test_a_collaborator_repairs_a_pipeline_that_no_longer_unfolds(self):
        from wama.reader.models import ReadingItem
        card = ReadingItem.objects.create(user=self.author, original_filename='private.pdf')
        sound = self._written('function:reader.read', {'item_id': str(card.pk)})
        self.pipe.graph = {**sound, 'nodes': [*sound['nodes'], {'id': 'P', 'app': 'pipeline:999999', 'params': {}}]}
        self.pipe.save()
        self.share(self.reader, 'collaborate')
        answer = self.call(self.reader, 'post', 'api_pipeline_detail', [self.pipe.pk], {'graph': sound})
        self.assertEqual(200, answer.status_code, answer.content.decode())

    def test_a_card_done_again_is_no_longer_the_result_of_the_run(self):
        from datetime import timedelta

        from django.utils import timezone

        from wama.common.services import process_runs
        card, run = self.finished_run(self.author, self.pipe)
        self.share(self.engineer, 'collaborate')
        process_runs.start(run, 'r', process_key='reader')
        process_runs.succeed(run, 'r')
        count = lambda person: self.call(person, 'get', 'api_run_status', [run.pk]).json()['results']['count']   # noqa: E731
        process_runs.start(card, process_key='reader')
        process_runs.lines(card).update(started_at=timezone.now() - timedelta(hours=1))
        self.assertEqual((1, 1), (count(self.engineer), count(self.author)), 'the witness')
        process_runs.start(card, process_key='reader')
        self.assertEqual((0, 1), (count(self.engineer), count(self.author)))
        states = self.call(self.engineer, 'get', 'api_run_status', [run.pk]).json()['node_states']
        self.assertNotIn('output', states['r'])

    def test_a_file_written_again_makes_another_pipeline(self):
        from pathlib import Path

        from django.conf import settings

        from wama.studio.services.user_pipelines import content_mark
        before = content_mark(self.pipe)
        self.assertEqual(before, content_mark(self.pipe))
        (Path(settings.MEDIA_ROOT) / self.entry).write_bytes(b'another page')
        self.assertNotEqual(before, content_mark(self.pipe))

    def test_its_entry_files_are_read_by_who_may_run_it(self):
        from wama.common.utils.media_paths import readable_by
        self.assertFalse(readable_by(self.entry, self.engineer))
        self.share(self.engineer, 'read')
        self.assertFalse(readable_by(self.entry, self.engineer), 'read : the results only')
        self.share(self.engineer, 'fork')
        self.assertTrue(readable_by(self.entry, self.engineer))
        self.assertFalse(readable_by(self.secret, self.engineer), 'that file only')

    def test_withdrawing_the_share_closes_the_nodes_and_leaves_the_version(self):
        from wama.common.models import ObjectGrant
        self.share(self.engineer, 'fork')
        own = self.run_it(self.engineer).json()['pipeline']['id']
        ObjectGrant.objects.filter(beneficiary=self.engineer).delete()
        kept = self.call(self.engineer, 'get', 'api_pipeline_detail', [own])
        self.assertEqual((200, {}), (kept.status_code, kept.json()['lent']['nodes']))
        self.assertEqual(400, self.run_it(self.engineer, pk=own).status_code)

    def test_a_shared_pipeline_carries_the_pipelines_its_author_put_in_it(self):
        from wama.studio.models import StudioPipeline
        outer = StudioPipeline.objects.create(user=self.author, name='sp-outer', graph={
            'nodes': [{'id': 'P', 'app': f'pipeline:{self.pipe.pk}', 'params': {}}], 'links': []})
        from wama.common.utils.media_paths import readable_by
        inner, self.pipe = self.pipe, outer
        self.share(self.engineer, 'collaborate')
        self.assertTrue(readable_by(self.entry, self.engineer), 'and their entry files')
        answer = self.run_it(self.engineer, outer.graph, outer.pk)
        self.assertEqual(200, answer.status_code, answer.content.decode())
        self.assertEqual(404, self.call(self.engineer, 'get', 'api_pipeline_detail', [inner.pk]).status_code)

    def test_the_assistant_follows_the_same_rule(self):
        from unittest import mock

        from wama.tool_api import execute_tool
        _card, run = self.finished_run(self.author, self.pipe)
        self.share(self.plain, 'read')
        self.assertIn('error', execute_tool('run_studio_pipeline', {'pipeline_id': self.pipe.pk}, self.plain))
        seen = execute_tool('get_studio_run_status', {'run_id': run.pk}, self.plain)
        self.assertEqual(1, seen['runs'][0]['results']['count'], seen)
        self.assertNotIn('node_states', seen['runs'][0])
        self.share(self.plain, 'fork')
        with mock.patch('wama.studio.tasks.run_pipeline_task.delay', return_value=SimpleNamespace(id='t')):
            started = execute_tool('run_studio_pipeline', {'pipeline_id': self.pipe.pk}, self.plain)
        self.assertEqual('started', started.get('status'), started)
        self.assertIn(self.pipe.name, [p['name'] for p in execute_tool('list_studio_pipelines', {}, self.plain).get('pipelines', [])])
        with mock.patch('wama.studio.tasks.run_pipeline_task.delay', return_value=SimpleNamespace(id='t')):
            by_name = execute_tool('run_studio_pipeline', {'pipeline_name': self.pipe.name}, self.plain)
        self.assertEqual('started', by_name.get('status'), by_name)
        self.assertTrue(execute_tool('get_studio_run_status', {}, self.plain).get('runs'))
        self.pipe.refresh_from_db()
        self.assertEqual(self.graph, self.pipe.graph)
