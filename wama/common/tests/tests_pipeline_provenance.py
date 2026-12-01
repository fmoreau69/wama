"""À QUI EST un pipeline enregistré — l'étape 4 du chantier PROVENANCE (`ROADMAP §29`, 2026-10-19).

Un pipeline du Studio est un objet de TRAVAIL, comme une card (décision de Fabien) : le mécanisme
commun du partage (`WAMA_COLLABORATION §4.7`), et lui seul.

CE QUE CES GARDES TIENNENT :
  1. il naît privé à son auteur ; LIRE (la liste, le détail, l'assistant) suit sa portée —
     `listable_by` / `visible_or_404` — et l'administrateur n'y voit pas tout ;
  2. SUPPRIMER reste à son auteur (`owned_or_404`) ; enregistrer sous son nom en fait la copie de
     celui qui enregistre ;
  3. le lancement refuse un pipeline enregistré que le compte ne voit pas ; l'assistant lance,
     par son nom, le SIEN d'abord ;
  4. son manifeste lit propriétaire et portée sur la ligne.
"""
from datetime import timedelta
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from wama.accounts.models import UserProfile
from wama.accounts.permissions import GROUP_PREFIX
from wama.studio.models import StudioPipeline

GRAPH = {'nodes': [{'id': 1, 'app': 'function:calc_derivative', 'params': {}}], 'links': []}


def _account(username, tier='utilisateur'):
    user = get_user_model().objects.create_user(username, password='x')
    UserProfile.objects.update_or_create(user=user, defaults={'account_tier': tier})
    user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')[0])
    return get_user_model().objects.get(pk=user.pk)


class _Pipelines(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.author = _account('pprov_author')
        cls.other = _account('pprov_other')
        cls.admin = _account('pprov_admin', 'admin')
        cls.private = StudioPipeline.objects.create(user=cls.author, name='Privé', graph=GRAPH)
        cls.shared = StudioPipeline.objects.create(user=cls.author, name='Partagé', graph=GRAPH,
                                                   visibility='public')


class ReadingFollowsTheScopeTest(_Pipelines):

    def test_a_new_pipeline_is_born_private(self):
        self.assertEqual('private',
                         StudioPipeline.objects.create(user=self.other, name='n', graph=GRAPH)
                         .visibility)

    def test_the_list_shows_ones_own_and_what_is_shared_and_nothing_more(self):
        url = reverse('studio:api_pipelines')
        for user, expected in ((self.author, {'Privé', 'Partagé'}), (self.other, {'Partagé'}),
                               (self.admin, {'Partagé'})):
            self.client.force_login(user)
            names = {p['name'] for p in self.client.get(url).json()['pipelines']}
            self.assertEqual(expected, names, user)

    def test_the_detail_opens_what_the_account_sees(self):
        self.client.force_login(self.other)
        detail = lambda p: reverse('studio:api_pipeline_detail', args=[p.pk])
        self.assertEqual(200, self.client.get(detail(self.shared)).status_code)
        self.assertEqual(404, self.client.get(detail(self.private)).status_code)

    def test_the_assistant_lists_and_runs_by_the_same_scope(self):
        from wama import tool_api
        names = {p['name'] for p in tool_api.list_studio_pipelines(self.other)['pipelines']}
        self.assertEqual({'Partagé'}, names)
        launched = []

        def fake_launch(user, graph, *, pipeline_id=None):
            launched.append(pipeline_id)
            return SimpleNamespace(pk=1), None
        with mock.patch('wama.studio.services.launch.launch_graph', side_effect=fake_launch):
            self.assertIn('error', tool_api.run_studio_pipeline(self.other,
                                                                pipeline_id=self.private.pk))
            mine = StudioPipeline.objects.create(user=self.other, name='Partagé', graph=GRAPH)
            # Le partagé est le plus RÉCENT : seul l'ordre « le sien d'abord » choisit le sien.
            StudioPipeline.objects.filter(pk=self.shared.pk).update(
                updated_at=mine.updated_at + timedelta(minutes=1))
            tool_api.run_studio_pipeline(self.other, pipeline_name='Partagé')
        self.assertEqual([mine.pk], launched)


class OnlyTheAuthorDeletesTest(_Pipelines):

    def test_a_shared_pipeline_is_deleted_by_its_author_only(self):
        url = reverse('studio:api_pipeline_detail', args=[self.shared.pk])
        self.client.force_login(self.other)
        self.assertEqual(404, self.client.delete(url).status_code)
        self.assertTrue(StudioPipeline.objects.filter(pk=self.shared.pk).exists())
        self.client.force_login(self.author)
        self.assertEqual(200, self.client.delete(url).status_code)
        self.assertFalse(StudioPipeline.objects.filter(pk=self.shared.pk).exists())

    def test_saving_under_its_name_makes_ones_own_copy(self):
        self.client.force_login(self.other)
        self.client.post(reverse('studio:api_pipelines'),
                         data={'name': 'Partagé', 'graph': GRAPH}, content_type='application/json')
        self.assertEqual(1, StudioPipeline.objects.filter(user=self.other, name='Partagé').count())
        self.shared.refresh_from_db()
        self.assertEqual(self.author, self.shared.user)


class TheAssistantComposesAPipelineTest(_Pipelines):
    """D2 / T1 (`WAMA_HARNESS §9`, 2026-12-01) : l'assistant compose un pipeline — la palette du
    compte, une ÉBAUCHE vérifiée par la validation du lancement (rien d'écrit), puis l'enregistrement
    sur l'accord de l'utilisateur, par la vue du Studio et sous la même portée. La garde d'app
    (`_refus_app`) est tenue par les gardes de l'API ; on l'ouvre ici pour exercer les vues."""

    def setUp(self):
        patcher = mock.patch('wama.tool_api._refus_app', return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_palette_names_the_nodes_their_ports_and_their_settings(self):
        from wama import tool_api
        palette = tool_api.list_studio_nodes(self.other)
        node = next(n for n in palette['nodes'] if n['key'] == 'function:calc_derivative')
        self.assertEqual('function', node['kind'])
        self.assertIsInstance(node['inputs'], list)
        narrowed = tool_api.list_studio_nodes(self.other, query='calc_derivative')['nodes']
        self.assertEqual(['function:calc_derivative'], [n['key'] for n in narrowed])

    def test_a_draft_is_checked_like_a_run_and_nothing_is_written(self):
        import json
        from wama import tool_api
        before = StudioPipeline.objects.count()
        draft = tool_api.check_studio_pipeline(self.other, json.dumps(GRAPH))
        self.assertTrue(draft['runnable'], draft)
        looped = tool_api.check_studio_pipeline(self.other, {
            'nodes': [{'id': 1, 'app': 'function:calc_derivative'},
                      {'id': 2, 'app': 'function:calc_derivative'}],
            'links': [{'from': 1, 'to': 2}, {'from': 2, 'to': 1}]})
        self.assertFalse(looped['runnable'], looped)
        self.assertTrue(looped.get('refusal'), 'un cycle se dit, il ne fait pas tomber l’ébauche')
        placed = draft['graph']['nodes'][0]
        self.assertIsNotNone(placed.get('x'), 'la disposition est déduite comme au canvas')
        self.assertIsInstance(draft['link_findings'], list)
        broken = tool_api.check_studio_pipeline(
            self.other, {'nodes': GRAPH['nodes'], 'links': [{'from': 1, 'to': 9}]})
        self.assertIn('problems', broken)
        self.assertEqual(before, StudioPipeline.objects.count())

    def test_saving_waits_for_the_users_agreement_then_posts_the_studio_view(self):
        from wama import tool_api
        asked = tool_api.save_studio_pipeline(self.other, 'Dérivée', GRAPH)
        self.assertIn('confirm=true', asked['error'])
        self.assertFalse(StudioPipeline.objects.filter(user=self.other, name='Dérivée').exists())
        saved = tool_api.save_studio_pipeline(self.other, 'Dérivée', GRAPH, confirm=True)
        self.assertTrue(saved['saved'], saved)
        row = StudioPipeline.objects.get(user=self.other, name='Dérivée')
        self.assertEqual((row.pk, 'function:calc_derivative'), (saved['id'], row.graph['nodes'][0]['app']))
        self.assertEqual(row.graph, tool_api.get_studio_pipeline(self.other, pipeline_id=row.pk)['graph'])
        self.assertIn('error', tool_api.get_studio_pipeline(self.other, pipeline_id=self.private.pk))
        self.assertIn('declared', tool_api.list_studio_pipelines(self.other))

    def test_deleting_is_confirmed_and_stays_with_the_author(self):
        from wama import tool_api
        self.assertIn('confirm=true',
                      tool_api.delete_studio_pipeline(self.author, self.shared.pk)['error'])
        self.assertIn('error', tool_api.delete_studio_pipeline(self.other, self.shared.pk,
                                                               confirm=True))
        self.assertTrue(StudioPipeline.objects.filter(pk=self.shared.pk).exists())
        self.assertTrue(tool_api.delete_studio_pipeline(self.author, self.shared.pk,
                                                        confirm=True)['deleted'])
        self.assertFalse(StudioPipeline.objects.filter(pk=self.shared.pk).exists())


class LaunchingAndTheManifestTest(_Pipelines):

    def test_launching_rejects_a_saved_pipeline_the_account_does_not_see(self):
        from wama.studio.services.launch import launch_graph
        run, err = launch_graph(self.other, GRAPH, pipeline_id=self.private.pk)
        self.assertEqual((None, 'Pipeline introuvable'), (run, err))

    def test_the_manifest_reads_owner_and_scope_on_the_row(self):
        from wama.common.manifests.ingest import extract
        private = extract('pipeline', str(self.private.pk))
        self.assertEqual(('pprov_author', 'private'), (private['owner'], private['visibility']))
        self.assertEqual('public', extract('pipeline', str(self.shared.pk))['visibility'])
