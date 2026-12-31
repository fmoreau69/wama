"""A PUBLISHED app (`common/services/published_apps`, 2026-12-30) : a finished app alone at its own address, its layout and
theme frozen « uniquement pour les utilisateurs », its author unlocking it (Fabien). A new module : no existing one holds an
address that serves another app's page.

What is held : who opens it, and what sharing it opens ; what its page shows of WAMA ; what is frozen and what the author
changes in place ; what an account's own settings never reach. Everything through the declarations (`APP_CATALOG`, the
surfaces, the registry) : one app of the catalogue stands for all.
"""
import json
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.shortcuts import resolve_url
from django.test import RequestFactory, TestCase
from django.urls import reverse

from wama.accounts import app_access
from wama.accounts.models import UserProfile
from wama.accounts.permissions import accessible, accessible_apps
from wama.common import themes
from wama.common.models import PublishedApp
from wama.common.services import published_apps as service
from wama.common.utils import card_layout, volet

#: An app of WAMA that a plain account's trade does not open.
APP = 'reader'
#: What the author gives the page : one panel docked, which the declared layout never does.
DOCKED = {'docked': {'bottom': [['actions']]}}


def _account(name, tier='utilisateur'):
    user = get_user_model().objects.create_user(name, password='x')
    UserProfile.objects.update_or_create(user=user, defaults={'account_tier': tier})
    return get_user_model().objects.get(pk=user.pk)


class _Published(TestCase):

    def setUp(self):
        self.author, self.person = _account('pub_author', 'admin'), _account('pub_person')
        self.other = _account('pub_other')
        self.home = service.home_of(APP)
        self.page = volet.layout_home(APP, self.author)['page']
        self._arrange(self.author, DOCKED)
        self.row = service.publish(self.author, APP, 'Lecture du labo')
        self.address = service.address(self.row)

    def _arrange(self, user, layout, page=APP):
        volet.keep_layout(user, volet.layout_home(page, user), layout)

    def _share(self, scope='', person=None):
        from wama.common.services.sharing import share_with_person
        if person is None:
            service.share(self.author, self.row.pk, scope)
        else:
            share_with_person(self.author, self.row, PublishedApp, person)

    def _open(self, user, address=None, **query):
        self.client.force_login(user)
        return self.client.get(address or self.address, query)


class WhoOpensItTest(_Published):

    def test_it_is_born_private_and_sharing_it_opens_the_app_whatever_the_trade(self):
        self.assertEqual(404, self._open(self.person).status_code)
        self.assertFalse(accessible(self.person, 'app', APP))
        self._share(person=self.person)
        self.assertEqual(200, self._open(self.person).status_code)
        self.assertTrue(accessible(self.person, 'app', APP))
        self.assertEqual([APP], accessible_apps(self.person, [APP, 'imager']))
        self.assertEqual({APP: 'read'}, app_access.granted_apps(self.person), 'to use it, never to change it')
        self.assertFalse(app_access.can_fork(self.person, APP))
        self.assertEqual(404, self._open(self.other).status_code, 'someone else : nothing said of it')

    def test_who_has_the_app_only_published_finds_it_at_its_address(self):
        self._share(person=self.person)
        self.assertRedirects(self._open(self.person, self.home, tab='x'), f'{self.address}?tab=x',
                             fetch_redirect_response=False)
        self.assertEqual(200, self._open(self.author, self.home).status_code, 'the app itself, for who has it in WAMA')
        app_access.grant_access(self.author, APP, self.person)
        self.assertEqual(200, self._open(self.person, self.home).status_code, 'the app itself shared too')

    def test_without_an_account_one_signs_in_first(self):
        self._share('public')
        answer = self.client.get(self.address)
        self.assertRedirects(answer, f'{resolve_url(settings.LOGIN_URL)}?next={self.address}', fetch_redirect_response=False)
        self.assertEqual(200, self._open(self.other).status_code)

    def test_an_author_who_may_no_longer_share_the_app_closes_it(self):
        self._share('public')
        UserProfile.objects.filter(user=self.author).update(account_tier='utilisateur')
        self.assertEqual(404, self._open(self.person).status_code)
        self.assertFalse(accessible(self.person, 'app', APP))

    def test_only_who_may_share_the_app_publishes_it(self):
        developer = _account('pub_developer', 'developpeur')
        for user in (self.person, developer):
            with self.subTest(user=user.username), self.assertRaises(service.PublicationRefused):
                service.publish(user, APP)
            self.assertEqual([], service.publishable(user))
        self.assertIn(APP, [row['app'] for row in service.publishable(self.author)])

    def test_two_publications_of_the_same_name_have_two_addresses(self):
        again = service.publish(self.author, APP, 'Lecture du labo')
        self.assertNotEqual(self.row.slug, again.slug)


class AloneAtItsAddressTest(_Published):

    def test_its_page_carries_nothing_of_the_frame_of_wama(self):
        self._share(person=self.person)
        page = self._open(self.person).content.decode()
        # Son nom et son app sont ceux de l'app, pas de l'adresse où elle se lit.
        self.assertIn(f'window.WAMA_CURRENT_APP = "{APP}"', page)
        for mark in ('class="top_nav"', 'id="filemanager-sidebar"', 'id="systemStats"', 'wamaPublishedBar'):
            self.assertNotIn(mark, page)
        self.assertIn('data-hides="header left"', page)
        self.assertIn('Lecture du labo — application développée dans WAMA', page)
        witness = self._open(self.author, self.home).content.decode()
        for mark in ('class="top_nav"', 'id="filemanager-sidebar"', 'id="systemStats"'):
            self.assertIn(mark, witness, 'the same page in WAMA')

    def test_the_other_pages_of_the_app_stay_in_it_until_one_goes_back_to_wama(self):
        self._open(self.author)
        for app, stays in ((APP, True), ('imager', False)):
            with self.subTest(app=app):
                request = RequestFactory().get('/common/surface/x/y/1/')
                request.user, request.session = self.author, self.client.session
                request.resolver_match = mock.Mock(view_name='common:surface', kwargs={'app': app})
                self.assertEqual(stays, service.current(request) is not None)
        elsewhere = reverse('common:published_apps_catalog')
        self.client.get(elsewhere, headers={'sec-fetch-mode': 'cors'})
        self.assertIn(service.SESSION_KEY, self.client.session, 'what a page asks for behind the scenes leaves nothing')
        self.client.get(elsewhere, headers={'sec-fetch-mode': 'navigate'})
        self.assertNotIn(service.SESSION_KEY, self.client.session)


class FrozenForItsUsersTest(_Published):

    def _config(self, user, **query):
        return self._open(user, **query).context['panel_layout']()

    def test_its_layout_is_the_authors_and_nothing_of_it_is_arranged_or_kept(self):
        self._share(person=self.person)
        config = self._config(self.person)
        self.assertEqual({'bottom': [['actions']]}, config['layout']['docked'])
        self.assertEqual({'locked': 'none', 'open': 'none'}, config['layout']['arranging'])
        self.assertEqual(('', '', None), (config['url'], config['key'], config['propose']))

    def test_what_an_account_arranges_in_wama_never_reaches_it(self):
        self._arrange(self.author, {'docked': {'bottom': [['settings']]}})
        self.assertEqual({'bottom': [['actions']]}, self._config(self.author)['layout']['docked'])
        service.retake(self.author, self.row.pk)
        self.assertEqual({'bottom': [['settings']]}, self._config(self.author)['layout']['docked'])

    def test_every_edit_page_is_frozen_the_same_way(self):
        from wama.common.surfaces import SURFACES, load_all
        load_all()
        self.assertTrue(SURFACES)
        shown = service.Shown(self.row)
        for surface in SURFACES.values():
            with self.subTest(surface=surface.id):
                config = shown.page_config(surface.id, surface, shown.layout(surface.id, surface))
                self.assertEqual({'locked': 'none', 'open': 'none'}, config['layout']['arranging'])
                self.assertEqual('', config['url'])

    def test_its_theme_is_the_one_it_was_given_not_the_viewers(self):
        self._share(person=self.person)
        dark, light = 'custom-dark', 'custom-light'
        service.set_theme(self.author, self.row.pk, dark)
        themes.save_theme_choice(self.person, light)
        page = self._open(self.person)
        self.assertEqual(dark, page.context['theme_choice'])
        self.assertIn(f'data-wama-theme="{dark}"', page.context['theme_generated_css'])
        self.assertEqual(light, themes.theme_choice(self.person), 'their own is untouched')
        with self.assertRaises(service.PublicationRefused):
            service.set_theme(self.author, self.row.pk, 'nowhere')

    def test_its_cards_are_those_of_the_author(self):
        self._share(person=self.person)
        UserProfile.objects.filter(user=self.author).update(card_design='v2')
        service.retake(get_user_model().objects.get(pk=self.author.pk), self.row.pk)
        state = self._open(self.person).context['card_state']
        self.assertEqual('v2', state['design'])
        self.assertEqual({'resize': False, 'move': False, 'all': False}, state['config']['may'])


class UnlockedByItsAuthorTest(_Published):

    def _keep(self, user, page, layout, reset=False, order=''):
        self.client.force_login(user)
        url = reverse('common:published_layout', args=[self.row.slug, page])
        return self.client.post(url + ('?reset=1' if reset else ''), json.dumps(layout), content_type='application/json',
                                **({'HTTP_X_WAMA_ORDER': order} if order else {}))

    def test_its_author_finds_the_frame_of_wama_and_the_padlock_back(self):
        page = self._open(self.author, edit=1)
        self.assertIn('class="top_nav"', page.content.decode())
        self.assertIn('wamaPublishedBar', page.content.decode())
        config = page.context['panel_layout']()
        self.assertNotEqual('none', config['layout']['arranging']['open'])
        self.assertEqual(reverse('common:published_layout', args=[self.row.slug, self.page]), config['url'])

    def test_who_receives_it_never_unlocks_it(self):
        self._share(person=self.person)
        page = self._open(self.person, edit=1)
        self.assertNotIn('class="top_nav"', page.content.decode())
        self.assertEqual('', page.context['panel_layout']()['url'])
        self.assertEqual(404, self._keep(self.person, self.page, DOCKED).status_code)
        for act in (lambda: service.retake(self.person, self.row.pk), lambda: service.rename(self.person, self.row.pk, 'x'),
                    lambda: service.set_theme(self.person, self.row.pk, 'custom-dark')):
            with self.assertRaises(service.PublicationRefused):
                act()

    def test_what_is_arranged_there_is_kept_on_it_and_not_on_the_account(self):
        config = self._open(self.author, edit=1).context['panel_layout']()
        moved = {'mark': config['layout']['mark'], 'docked': {'bottom': [['settings']]}}
        kept = self._keep(self.author, self.page, moved).json()
        self.assertTrue(kept['ok'], kept)
        self.assertEqual({'bottom': [['settings']]},
                         self._open(self.author).context['panel_layout']()['layout']['docked'])
        self.assertEqual({'bottom': [['actions']]}, volet.layout_of(self.author, self.page)['docked'])
        self.assertFalse(self._keep(self.author, self.page, moved).json()['ok'], 'prepared on a layout since changed')
        self.assertTrue(self._keep(self.author, self.page, {**moved, 'mark': kept['mark']}).json()['ok'])
        # Left in the middle of two gestures, the page sends the second without the mark the first gave back.
        opened = {'mark': kept['mark']}
        self.assertTrue(self._keep(self.author, self.page, {**opened, 'docked': {'top': [['settings']]}}, order='pageaaaa.1').json()['ok'])
        self.assertTrue(self._keep(self.author, self.page, {**opened, 'docked': {'left': [['settings']]}}, order='pageaaaa.2').json()['ok'])
        self.assertFalse(self._keep(self.author, self.page, {**opened, **moved}, order='pagebbbb.1').json()['ok'], 'another page')
        self.assertEqual(404, self._keep(self.author, 'imager', DOCKED).status_code, 'a page of another app')

    def test_its_cards_are_arranged_there_too(self):
        state = self._open(self.author, edit=1).context['card_state']
        self.assertIn(self.row.slug, state['config']['url'])
        kept = self._keep(self.author, card_layout.CARD_PAGE,
                          {'mark': state['config']['mark'], 'removed': ['card_preview']}).json()
        self.assertEqual(['card_preview'], kept['card']['removed'], kept)
        self.assertIn('card_preview', self._open(self.author).context['card_state']['config']['removed'])
        self.assertEqual('', card_layout.reading(self.author)['arranged'], 'the account keeps its own')
        self.assertEqual([], self._keep(self.author, card_layout.CARD_PAGE, {}, reset=True).json()['card']['removed'])


class OneFamilyLikeTheOthersTest(_Published):

    def test_the_page_shows_what_one_may_do_with_each(self):
        self._share(person=self.person)
        for user, may in ((self.author, True), (self.person, False)):
            with self.subTest(user=user.username):
                page = self._open(user, reverse('common:published_apps_catalog'))
                (row,) = page.context['rows']
                self.assertEqual((may, may, may), (row['can_edit'], row['can_share'], row['can_delete']))
                self.assertEqual(may, 'id="paNew"' in page.content.decode())

    def test_its_own_gestures_and_the_common_ones_go_through_one_door(self):
        self.client.force_login(self.author)

        def send(**body):
            return self.client.post(reverse('common:published_manage'), json.dumps(body), content_type='application/json')
        born = send(action='publish', app=APP, name='Autre').json()['entry']
        self.assertEqual('Autre', PublishedApp.objects.get(pk=born['pk']).name)
        self.assertEqual('Neuve', send(action='rename', pk=born['pk'], name='Neuve').json()['entry']['name'])
        self.assertEqual(400, send(action='promote', pk=born['pk']).status_code, 'never a system element')
        self.assertTrue(send(action='delete', pk=born['pk']).json()['success'])
        self.assertFalse(PublishedApp.objects.filter(pk=born['pk']).exists())
        self.assertEqual(200, self.client.get(self.home).status_code, 'the app itself has not moved')

    def test_the_assistant_publishes_and_changes_it(self):
        from wama import tool_api
        listed = tool_api.execute_tool('manage_published_app', {'action': 'list'}, self.author)
        self.assertEqual([self.row.slug], [row['slug'] for row in listed['published']])
        done = tool_api.execute_tool('manage_published_app', {'action': 'theme', 'publication': self.row.slug,
                                                              'theme': 'custom-dark'}, self.author)
        self.assertTrue(done.get('done'), done)
        self.row.refresh_from_db()
        self.assertEqual('custom-dark', self.row.theme['choice'])
        self.assertIn('error', tool_api.execute_tool('manage_published_app', {'action': 'publish', 'app': APP}, self.person))
