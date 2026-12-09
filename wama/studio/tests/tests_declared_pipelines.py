"""Ouvrir au studio un pipeline DÉCLARÉ par une app (ROUTE §10.6 2.2, 2026-09-29).

« Tout ce qui s'exécute dans une file doit pouvoir s'ouvrir au studio » : le kind `pipeline`
savait traduire un graphe canvas en manifeste (`graph_to_body`), pas l'inverse, et le studio ne
listait que les pipelines de la base. 1ᵉʳ cas : les passes du cam_analyzer (complet + 2 étages).
"""
import json
from types import SimpleNamespace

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
