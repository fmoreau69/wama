"""Les SCÈNES 3D déclarées (`common/scenes.py`) — le registre, les droits, les contrats des scènes
des licences et des modèles, et le bouton que reçoit la page d'un registre qui déclare sa scène.

Ce que ces tests tiennent, et qu'aucun navigateur ne verrait seul : une déclaration incohérente
(une couche au rôle inconnu, un facteur d'une famille inconnue) est refusée À LA DÉCLARATION ; les
pages des scènes passent par la garde des Registres ; les faits viennent de leur brique — la
qualification des licences, le catalogue VISIBLE du demandeur, propositions exclues.
"""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from wama.accounts.closure import element_models
from wama.accounts.models import UserProfile
from wama.common.models import Manifest, OrgUnit, Project, ProjectMembership, owner_field_of
from wama.common.registries import CARRIED, OWNED, REGISTRIES, TO_CARRY, family_rows
from wama.common.services import entry_scene
from wama.common.services.access_requests import promotion_family
from wama.common.services.sharing import instance_registries, instance_registry, offered_scopes
from wama.common.scenes import SCENES, Scene, register_scene, scene_for_registry, scene_spec

User = get_user_model()


def _admin(username):
    from wama.accounts.permissions import set_account_tier
    user = User.objects.create_user(username, password='x')
    set_account_tier(user, 'admin')
    return user


class SceneRegistryTest(TestCase):

    def test_the_three_scenes_are_declared_by_their_domains(self):
        self.assertEqual(SCENES['users'].page_url_name, 'accounts:user-constellation')
        self.assertEqual(scene_for_registry('licenses').key, 'licenses')
        self.assertEqual(scene_for_registry('models').key, 'models')
        self.assertIsNone(scene_for_registry('docs'))

    def test_an_inconsistent_declaration_is_refused_when_declared(self):
        base = dict(key='bad', page_title='x', kicker='x', data='x:y')
        cases = (
            dict(layers=({'key': 'l', 'role': 'colour'},)),
            dict(factors=({'key': 'f', 'kind': 'semantic'},)),
            dict(permission='staff'),
            dict(group_kinds={'k': {'layer': 'absent'}}),
            dict(data=''),
        )
        for extra in cases:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                register_scene(Scene(**{**base, **extra}))
        self.assertNotIn('bad', SCENES)

    def test_the_served_declaration_hides_the_server_side_fields(self):
        spec = scene_spec(SCENES['licenses'])
        for private in ('data', 'permission', 'page_url_name', 'data_url_name', 'back_url_name'):
            self.assertNotIn(private, spec)
        self.assertEqual(spec['key'], 'licenses')
        self.assertTrue(spec['factors'])


class ScenePagesTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.admin = _admin('scene_admin')

    def test_the_scene_pages_are_read_under_the_registries_right(self):
        from wama.accounts.permissions import app_id_for_path
        self.assertEqual(app_id_for_path('/common/scenes/licenses/'), 'registries')
        self.assertEqual(app_id_for_path('/common/scenes/models/data/'), 'registries')

    def test_an_anonymous_visitor_is_sent_to_the_login(self):
        from django.conf import settings
        for name in ('common:scene', 'common:scene_data'):
            response = self.client.get(reverse(name, args=['licenses']))
            self.assertEqual(response.status_code, 302, name)
            self.assertTrue(response.url.startswith(str(settings.LOGIN_URL)) or '/login' in response.url,
                            response.url)

    def test_a_scene_reserved_to_administrators_refuses_a_member(self):
        # La garde DÉCLARÉE par la scène est celle des pages d'administration (`admin_required`).
        member = User.objects.create_user('scene_member', password='x')
        register_scene(Scene(key='admin_only', page_title='x', kicker='x', data='x:y', permission='admin'))
        try:
            self.client.force_login(member)
            response = self.client.get(reverse('common:scene_data', args=['admin_only']))
            self.assertEqual(response.status_code, 302)
            self.assertNotIn('/scenes/', response.url)
        finally:
            SCENES.pop('admin_only', None)

    def test_a_scene_page_carries_its_declaration_and_the_address_of_its_data(self):
        self.client.force_login(self.admin)
        for key in ('licenses', 'models'):
            html = self.client.get(reverse('common:scene', args=[key])).content.decode()
            self.assertIn(f'id="wc-{key}-spec"', html)
            self.assertIn(reverse('common:scene_data', args=[key]), html)
            self.assertIn('data-generic', html)                 # pas d'adaptateur : le contrat direct
            self.assertIn("from 'wama/constellation'", html)
            data = self.client.get(reverse('common:scene_data', args=[key])).json()
            for part in ('nodes', 'groups', 'links', 'colorings'):
                self.assertIn(part, data, key)

    def test_a_scene_that_keeps_its_own_address_is_sent_there(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse('common:scene', args=['users']))
        self.assertRedirects(response, reverse('accounts:user-constellation'), fetch_redirect_response=False)
        self.assertEqual(self.client.get(reverse('common:scene', args=['nothing'])).status_code, 404)

    def test_a_registry_page_receives_the_button_of_its_scene(self):
        self.client.force_login(self.admin)
        scene_url = reverse('common:scene', args=['licenses'])
        self.assertIn(f'href="{scene_url}"', self.client.get(reverse('common:licenses_catalog')).content.decode())
        self.assertIn(f'href="{reverse("common:scene", args=["models"])}"',
                      self.client.get(reverse('model_manager:index')).content.decode())
        # Un registre sans scène à lui n'a que la vue d'ensemble, ouverte sur lui.
        page = self.client.get(reverse('common:docs_catalog')).content.decode()
        self.assertNotIn('</i>Constellation</a>', page)
        overview = reverse('common:scene', args=['entries'])
        self.assertIn(f'href="{overview}?focus=docs"', page)
        self.assertIn(f'href="{overview}"', self.client.get(reverse('common:registries')).content.decode())
        self.assertNotIn('wc-weights', self.client.get(overview).content.decode(), 'no slider without a factor')


class EntrySceneTest(TestCase):
    """What enters WAMA (`entry_scene`): read from the registries, so a new one is there without a line."""

    @classmethod
    def setUpTestData(cls):
        cls.admin = _admin('entry_admin')
        # Une portée ne s'offre qu'avec une cible : il a une unité et un projet.
        OrgUnit.objects.create(code='ENT', name='ent')
        UserProfile.objects.update_or_create(user=cls.admin, defaults={'org_entity_code': 'ENT'})
        ProjectMembership.objects.create(project=Project.objects.create(name='entry', owner=cls.admin), user=cls.admin)
        cls.admin = User.objects.get(pk=cls.admin.pk)
        cls.scene = entry_scene.entry_scene(cls.admin)
        cls.nodes = {n['id']: n for n in cls.scene['nodes']}
        cls.open = {c['from']: {s['level'] for s in c['steps'] if s['on']} for c in cls.scene['climbs']}

    def test_every_registry_is_a_star_and_climbs_only_if_an_account_brings_something(self):
        for registry in REGISTRIES.values():
            with self.subTest(registry=registry.key):
                self.assertIn(registry.key, self.nodes)
                self.assertEqual(registry.provenance in (*CARRIED, TO_CARRY), registry.key in self.open)

    def test_a_family_climbs_exactly_where_the_sharing_window_would_let_it(self):
        scopes = {'project', 'unit', 'public'}
        for registry in REGISTRIES.values():
            if registry.provenance not in CARRIED:
                continue
            with self.subTest(registry=registry.key):
                opened = self.open[registry.key]
                self.assertEqual(registry.key in instance_registries(), 'person' in opened)
                expected = ({s['valeur'] for s in offered_scopes(self.admin, family_rows(registry).model)} & scopes
                            if registry.share_modes else {level for level, _how in registry.own_levels} & scopes)
                self.assertEqual(expected, opened & scopes)
                model = family_rows(registry).model
                kind = {'manifest_kind': registry.manifest_kind} if model is Manifest else {}
                row = model(**kind)
                promoted = promotion_family(row) if owner_field_of(type(row)) == 'owner' else None
                self.assertEqual(promoted is not None, 'system' in opened)

    def test_what_a_registry_leaves_out_is_missing_and_what_it_decided_is_said_apart(self):
        for registry in REGISTRIES.values():
            with self.subTest(registry=registry.key):
                node, decided = self.nodes[registry.key], dict(registry.decided)
                missing = [*registry.missing, *(n for n in (
                    '' if registry.url_name else 'page',
                    'protection' if registry.provenance in CARRIED and not (registry.protection or 'protection' in decided) else '',
                    'share' if registry.provenance in CARRIED and not (registry.share_modes or 'share' in decided) else '') if n)]
                self.assertEqual(len(missing), len(node['ring']))
                self.assertEqual(bool(missing), node['cats']['gap'] == 'gap')
                self.assertEqual(len(registry.protection), len(node['sats']))
                self.assertEqual(list(decided.values()), self._told(node, 'Ce qui est décidé'))

    @staticmethod
    def _told(node, title):
        return [i['text'] for s in node['detail']['sections'] if s['title'] == title for i in s['items']]

    def test_a_level_still_to_build_is_closed_and_says_so(self):
        planned = [(r.key, level, why) for r in REGISTRIES.values() for level, why in r.planned_levels]
        self.assertTrue(planned, 'nothing planned: the test would measure nothing')
        names = {key: name for key, name, _sub in entry_scene.LEVELS}
        for key, level, why in planned:
            with self.subTest(registry=key, level=level):
                self.assertNotIn(level, self.open[key])
                rows = next(s for s in self.nodes[key]['detail']['sections'] if s['title'] == 'Jusqu’où il va')['rows']
                self.assertIn([names[level], why], rows)

    def test_a_work_model_says_its_decision_and_whether_it_can_change_hands(self):
        """A session of the Lab is not shared BY DECISION, an execution of the Studio is a gap: same absence, two answers."""
        from wama.accounts.closure import movable
        told = {}
        for node in self.nodes.values():
            for app in self._told(node, 'Où'):
                told.setdefault(app, []).append(node)
        from wama.common.app_registry import app_identity
        for model in element_models():
            if instance_registry(model) is not None or movable(model):
                continue
            with self.subTest(model=model._meta.label):
                node = next(n for n in told[app_identity(model._meta.app_label)['label']] if not n['sats'])
                gaps = ' '.join(self._told(node, 'Ce qui manque'))
                why = getattr(model, 'UNSHARED_BY_DECISION', '')
                self.assertEqual([why] if why else [], self._told(node, 'Ce qui est décidé'))
                self.assertEqual(bool(why), 'Ne se partage pas' not in gaps)
                self.assertIn('Ne passe pas à un autre compte', gaps)
                self.assertNotIn('suit le choix', ' '.join(self._told(node, 'Si son compte est supprimé')).lower())

    def test_the_work_of_every_app_is_there_too(self):
        from wama.common.app_registry import app_identity
        told = {item['text'] for n in self.nodes.values() for s in n['detail']['sections'] if s['title'] == 'Où' for item in s['items']}
        for model in element_models():
            if instance_registry(model) is None:
                self.assertIn(app_identity(model._meta.app_label)['label'], told)
        self.assertIn('projects', self.open)

    def test_a_family_to_carry_names_real_levels(self):
        levels = {key for key, *_ in entry_scene.LEVELS}
        for registry in REGISTRIES.values():
            self.assertLessEqual({level for level, _how in registry.own_levels}, levels, registry.key)

    def test_a_sandbox_app_is_not_named_to_who_may_not_open_it(self):
        def named(user):
            return {i['text'] for n in entry_scene.entry_scene(user)['nodes'] for s in n['detail']['sections']
                    if s['title'] == 'Où' for i in s['items']}
        plain = User.objects.create_user('entry_simple')
        with mock.patch('wama.accounts.app_access.sandbox_owners', return_value={'converter': ('someone',)}):
            self.assertEqual({'Converter'}, named(self.admin) - named(plain))

    def test_what_becomes_of_a_shared_element_is_told_only_where_it_is_true(self):
        for key, node in self.nodes.items():
            closing = next((s for s in node['detail']['sections'] if s['title'].startswith('Si son compte')), {})
            registry = REGISTRIES.get(key)
            if registry is not None and registry.provenance == OWNED or key == 'projects':
                self.assertNotIn('note', closing, key)

    def test_a_page_is_offered_only_to_who_may_open_it(self):
        visitor = entry_scene.entry_scene(User.objects.create_user('entry_plain'))
        with mock.patch('wama.accounts.permissions.can_open_page', return_value=False):
            self.assertFalse([n for n in entry_scene.entry_scene(None)['nodes'] if n['detail'].get('url')])
        self.assertEqual(len(visitor['nodes']), len(self.nodes))
        self.assertTrue([n for n in self.nodes.values() if n['detail'].get('url')])


class LicenseSceneTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        from wama.common.models import Library
        from wama.model_manager.models import AIModel
        Library.objects.create(key='lib-a', name='Lib A', license='MIT License', author='A')
        Library.objects.create(key='lib-b', name='Lib B', license='mit')
        AIModel.objects.create(model_key='imager:nc', name='NC', model_type='diffusion', source='imager',
                               license='cc-by-nc-4.0')

    def test_one_star_per_licence_grouped_by_family_sized_by_what_it_covers(self):
        from unittest import mock

        from wama.common.services import datasets
        from wama.common.services.license_scene import license_scene
        # Le monde du test : ses seules lignes — les jeux du corpus versionné (deux sous MIT depuis
        # le 2026-12-04) y entreraient sinon et changeraient la taille attendue.
        with mock.patch.object(datasets, 'manifests', return_value={}):
            data = license_scene(None)
        nodes = {n['id']: n for n in data['nodes']}
        mit, nc = nodes['lic:mit'], nodes['lic:cc-by-nc-4.0']
        # « MIT License » et « mit » sont UNE licence : la normalisation de l'audit, pas une copie.
        self.assertEqual(mit['size'], 2)
        self.assertEqual(len(mit['sats']), 2)
        self.assertEqual(mit['groups'], ['fam:0'])
        self.assertEqual(nc['groups'], ['fam:3'])
        self.assertEqual((mit['attrs']['rank'], nc['attrs']['rank']), (0, 3))
        families = {g['id'] for g in data['groups']}
        self.assertEqual(families, {'fam:0', 'fam:3'})           # seules les familles présentes
        for n in data['nodes']:
            for gid in n.get('groups', []):
                self.assertIn(gid, families)
        # Une app relie ce que sa composition traverse : chaque lien part d'une app, vers une licence.
        for link in data['links']:
            self.assertTrue(link['from'].startswith('app:') and link['to'].startswith('lic:'), link)
            self.assertIn(link['to'], nodes)


class ModelSceneTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        from wama.model_manager.models import AIModel
        cls.dev = User.objects.create_user('scene_dev', password='x')
        cls.other = User.objects.create_user('scene_other', password='x')
        AIModel.objects.create(model_key='imager:big', name='Big', model_type='diffusion', source='imager',
                               vram_gb=12, is_downloaded=True, backend_ref='diffusers',
                               capabilities={'task': 'text-to-image', 'modalities': ['image']})
        AIModel.objects.create(model_key='albert:chat', name='Chat', model_type='llm', source='albert',
                               execution='cloud')
        AIModel.objects.create(model_key='imager:proposed', name='Proposed', model_type='diffusion',
                               source='imager', is_proposed=True)
        AIModel.objects.create(model_key='imager:private', name='Private', model_type='diffusion',
                               source='imager', owner=cls.other, visibility='private')

    def test_the_scene_shows_the_catalogue_its_reader_sees(self):
        from wama.model_manager.services.model_scene import model_scene
        nodes = {n['id']: n for n in model_scene(self.dev)['nodes']}
        self.assertIn('imager:big', nodes)
        self.assertNotIn('imager:proposed', nodes)           # les propositions ont leur file
        self.assertNotIn('imager:private', nodes)            # le modèle privé d'un autre
        self.assertIn('imager:private', {n['id'] for n in model_scene(self.other)['nodes']})

    def test_a_local_model_is_sized_by_its_vram_and_a_remote_one_waits_in_its_layer(self):
        from wama.model_manager.services.model_scene import model_scene
        data = model_scene(self.dev)
        nodes = {n['id']: n for n in data['nodes']}
        big, chat = nodes['imager:big'], nodes['albert:chat']
        self.assertEqual((big['size'], big['layer']), (12, None))
        self.assertEqual((chat['size'], chat['layer']), (0, 'cloud'))
        self.assertEqual(big['sets'], {'tasks': ['text-to-image'], 'modalities': ['image']})
        self.assertEqual(big['attrs']['engine'], 'diffusers')
        self.assertEqual(big['cats']['state'], 'installed')
        groups = {g['id'] for g in data['groups']}
        for n in data['nodes']:
            for gid in n['groups']:
                self.assertIn(gid, groups)
        # La couche des distants existe, éteinte au départ.
        cloud = next(l for l in SCENES['models'].layers if l['key'] == 'cloud')
        self.assertEqual((cloud['role'], cloud['on']), ('nodes', False))

    def test_every_model_type_is_coloured_by_its_theme_token(self):
        """La couleur d'un type est le jeton du THÈME lu par sa valeur — le même que le badge de la
        gestion des modèles —, pour TOUS les types de l'enum, `nlp` compris (2026-11-08 : dix alias
        de scène recopiés, le onzième oublié)."""
        from wama.common.scenes import layer_token, page_context
        from wama.model_manager.models import ModelType
        from wama.model_manager.services.model_scene import model_scene
        data = model_scene(self.dev)
        self.assertEqual({t: f'--wama-mm-type-{t}' for t in ModelType.values},
                         data['colorings']['type']['palette'])
        self.assertEqual({'--wama-mm-type-diffusion', '--wama-mm-type-llm'},
                         {g['color'] for g in data['groups'] if g['kind'] == 'type'})
        # Une pastille de couche nomme la palette de la scène, ou un jeton du thème entier.
        self.assertEqual(('--wc-share', '--wama-mm-type-vision', ''),
                         (layer_token('share'), layer_token('--wama-mm-type-vision'), layer_token('')))
        types = next(l for l in page_context(SCENES['models'], embed=False)['scene_layers']
                     if l['key'] == 'types')
        self.assertEqual('--wama-mm-type-vision', types['dot_token'])
