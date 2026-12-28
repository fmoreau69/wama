"""DEMANDER un accès sur une card reçue, et la PASTILLE de partage (2026-10-03, décision de Fabien).

`WAMA_COLLABORATION §3bis` : le destinataire voit son niveau (coché) et demande un niveau supérieur ;
le propriétaire est prévenu dans WAMA et répond : la PROPRIÉTÉ cède la card (« Transférer à… »), la
collaboration ouvre l'originale, la MODIFICATION donne à chacun sa version (2026-12-28). La demande et le droit sont la même ligne (`ObjectGrant`).
"""
import shutil
import tempfile

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

User = get_user_model()


class AccessRequestTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from wama.common.services.sharing import partager
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        self.owner = User.objects.create_user('access_owner', password='x')
        self.requester = User.objects.create_user('access_requester', password='x')
        self.lot, (self.card,) = _lot_de(Description, self.owner, 1)
        partager(self.owner, self.card, 'public')

    def _request(self, level='own', user=None):
        from wama.common.services.access_requests import request_access
        return request_access(user or self.requester, self.card, level, surface='describer')

    def test_an_ownership_request_notifies_the_owner_and_is_not_duplicated(self):
        from wama.common.models import Notification, ObjectGrant
        grant = self._request()
        self.assertEqual(ObjectGrant.STATE_REQUESTED, grant.state)
        note = Notification.objects.get(recipient=self.owner, kind='access_request')
        self.assertEqual(f'/common/requests/{grant.pk}/', note.url)
        self.assertEqual(grant.pk, self._request().pk, 'une demande en attente a été recréée')
        self.assertEqual(1, Notification.objects.filter(recipient=self.owner).count())

    def test_a_mode_declared_unavailable_cannot_be_requested(self):
        from unittest import mock
        from wama.common.services import sharing
        from wama.common.services.access_requests import AccessRequestRefused
        closed = tuple({**m, 'available': m['key'] != 'fork'} for m in sharing.SHARE_MODES)
        with mock.patch.object(sharing, 'SHARE_MODES', closed), self.assertRaises(AccessRequestRefused):
            self._request('fork')

    def test_only_a_received_card_can_be_requested(self):
        from wama.common.services.access_requests import AccessRequestRefused
        from wama.common.services.sharing import partager
        with self.assertRaises(AccessRequestRefused):
            self._request(user=self.owner)                     # la sienne
        partager(self.owner, self.card, 'private')
        with self.assertRaises(AccessRequestRefused):
            self._request()                                    # plus visible

    def test_accepting_ownership_hands_the_card_over(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import answer
        grant = self._request()
        report = answer(self.owner, grant, True)
        self.card.refresh_from_db()
        grant.refresh_from_db()
        self.assertEqual(self.requester.pk, self.card.user_id, 'la card n’a pas changé de main')
        self.assertEqual(ObjectGrant.STATE_GRANTED, grant.state)
        self.assertEqual(self.owner.pk, grant.granted_by_id)
        self.assertEqual(self.requester.username, report.get('to'))

    def test_the_former_owner_still_sees_the_request_he_accepted(self):
        # Mesuré par le geste navigateur le 2026-10-03 : accepter cède la card, et la page de la
        # demande répondait alors 404 à celui qui venait d'accepter.
        from wama.common.services.access_requests import answer
        grant = self._request()
        answer(self.owner, grant, True)
        self.client.force_login(self.owner)
        page = self.client.get(f'/common/requests/{grant.pk}/')
        self.assertEqual(200, page.status_code)
        self.assertIn('Accordé', page.content.decode())

    def test_refusing_tells_the_requester_and_keeps_the_card(self):
        from wama.common.models import Notification, ObjectGrant
        from wama.common.services.access_requests import answer
        grant = self._request()
        answer(self.owner, grant, False)
        self.card.refresh_from_db()
        grant.refresh_from_db()
        self.assertEqual(self.owner.pk, self.card.user_id)
        self.assertEqual(ObjectGrant.STATE_REFUSED, grant.state)
        self.assertTrue(Notification.objects.filter(recipient=self.requester,
                                                    kind='access_request_refused').exists())

    def test_only_the_owner_answers_and_only_once(self):
        from wama.common.services.access_requests import AccessRequestRefused, answer
        grant = self._request()
        with self.assertRaises(AccessRequestRefused):
            answer(self.requester, grant, True)
        answer(self.owner, grant, False)
        with self.assertRaises(AccessRequestRefused):
            answer(self.owner, grant, True)

    def test_the_request_page_is_seen_by_the_two_parties_only(self):
        grant = self._request()
        third = User.objects.create_user('access_third', password='x')
        for user, status in ((self.owner, 200), (self.requester, 200), (third, 404)):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                self.assertEqual(status, self.client.get(f'/common/requests/{grant.pk}/').status_code)
        self.client.force_login(self.owner)
        html = self.client.get(f'/common/requests/{grant.pk}/').content.decode()
        self.assertIn('data-request-answer="1"', html, 'le propriétaire n’a pas de quoi répondre')

    def test_the_access_menu_shows_the_current_mode_and_the_wider_ones(self):
        self.client.force_login(self.requester)
        data = self.client.get('/common/api/access/', {'surface': 'describer', 'pk': self.card.pk,
                                                       'nature': 'element'}).json()
        self.assertEqual('read', data['mode'])
        self.assertEqual({'read': True, 'fork': True, 'collaborate': True},
                         {m['key']: m['available'] for m in data['modes']})
        self._request()
        data = self.client.get('/common/api/access/', {'surface': 'describer', 'pk': self.card.pk,
                                                       'nature': 'element'}).json()
        self.assertIn('own', data['pending'], 'la demande en attente n’est pas dite')

    def test_recent_notifications_return_only_the_new_unread_ones(self):
        from wama.common.utils.notifications import notify_in_app
        self.client.force_login(self.owner)
        first = self.client.get('/common/api/notifications/recent/').json()
        self.assertEqual([], first['items'], 'sans point de départ, rien n’est à montrer')
        notify_in_app([self.owner], 'test', 'Nouvelle')
        later = self.client.get('/common/api/notifications/recent/',
                                {'after': first['last_id']}).json()
        self.assertEqual(['Nouvelle'], [i['title'] for i in later['items']])
        self.assertEqual(1, later['unread'])


class CollaborationTest(TestCase):
    """La COLLABORATION (2026-10-03, E1-E5 tranchées par Fabien) : accordée à une PERSONNE sur
    demande acceptée, à l'ENTRÉE (le lot) ; elle ouvre l'édition (réglages, lancement, arrêt,
    correction), jamais la suppression ni le partage (E2) ; un retrait a effet immédiat (E5)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from wama.common.services.sharing import partager
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        self.owner = User.objects.create_user('collab_owner', password='x')
        self.collaborator = User.objects.create_user('collab_member', password='x')
        self.reader = User.objects.create_user('collab_reader', password='x')
        self.lot, (self.card,) = _lot_de(Description, self.owner, 1)
        partager(self.owner, self.card, 'public')

    def _grant(self):
        from wama.common.services.access_requests import answer, request_access
        grant = request_access(self.collaborator, self.card, 'collaborate', surface='describer')
        answer(self.owner, grant, True)
        grant.refresh_from_db()
        return grant

    def test_a_collaboration_is_given_to_the_entry_and_announced(self):
        from wama.common.models import Notification, ObjectGrant
        grant = self._grant()
        self.assertEqual((self.lot._meta.label, self.lot.pk), (grant.object_type, grant.object_id),
                         'la collaboration ne vise pas l’entrée (le lot)')
        self.assertEqual(ObjectGrant.STATE_GRANTED, grant.state)
        self.assertTrue(Notification.objects.filter(recipient=self.collaborator,
                                                    kind='access_granted').exists())

    def test_edit_is_open_to_the_collaborator_only_and_closes_on_revoke(self):
        from django.http import Http404
        from wama.common.services.access_requests import revoke
        from wama.common.utils.scoping import editable_or_404
        from wama.describer.models import Description
        grant = self._grant()
        self.assertEqual(self.card.pk, editable_or_404(Description, self.collaborator, pk=self.card.pk).pk)
        with self.assertRaises(Http404):
            editable_or_404(Description, self.reader, pk=self.card.pk)   # simple lecteur
        revoke(self.owner, grant)
        with self.assertRaises(Http404):
            editable_or_404(Description, self.collaborator, pk=self.card.pk)

    def test_start_lock_accepts_the_collaborator_and_turns_a_reader_away(self):
        from wama.common.utils.process_control import begin_processing
        from wama.describer.models import Description
        self._grant()
        self.assertEqual((None, 'not_found'),
                         begin_processing(Description, self.card.pk, user=self.reader))
        item, err = begin_processing(Description, self.card.pk, user=self.collaborator)
        self.assertIsNone(err)
        self.assertEqual(self.owner.pk, item.user_id, 'la tâche n’est plus celle de la card (E3)')

    def test_the_end_of_processing_is_announced_to_the_collaborator(self):
        from wama.common.models import Notification
        from wama.common.utils.notifications import notify_job_collaborators
        self._grant()
        self.assertEqual(1, notify_job_collaborators(self.card, 'Describer', 'témoin', True))
        self.assertTrue(Notification.objects.filter(recipient=self.collaborator, kind='job_done').exists())

    def test_the_owner_label_counts_collaborators_and_the_collaborator_sees_the_mode(self):
        from wama.common.services.reception import entry_arrangement, lines_for
        from wama.describer.models import BatchDescription
        self._grant()
        self.lot.refresh_from_db()
        self.assertIn('1 collaborateur', entry_arrangement(self.owner, self.lot, {})['share_label'])
        theirs = entry_arrangement(self.collaborator, self.lot, lines_for(self.collaborator, BatchDescription))
        self.assertEqual('collaborate', theirs['share_mode'])
        self.assertIn('Collaboration', theirs['share_label'])

    def test_the_soft_lock_tells_who_else_is_editing(self):
        from wama.common.services import edit_lock
        self._grant()
        self.assertFalse(edit_lock.acquire(self.owner, self.card)['held_by_other'])
        other = edit_lock.acquire(self.collaborator, self.card)
        self.assertTrue(other['held_by_other'])
        self.assertEqual('collab_owner', other['name'])
        edit_lock.release(self.owner, self.card)
        self.assertFalse(edit_lock.acquire(self.collaborator, self.card)['held_by_other'])

    def test_the_shares_page_lists_both_sides_and_revokes(self):
        grant = self._grant()
        self.client.force_login(self.owner)
        html = self.client.get('/common/shares/').content.decode()
        self.assertIn(f'data-revoke="{grant.pk}"', html, 'le propriétaire ne peut pas retirer le droit')
        # A share in force is withdrawn with its recipient's consent (2026-12-23 au soir) — unless
        # they never used it: then at once, and they are told (light sharing, 2026-12-24,
        # `share_removal.used_by` ; both paths kept by `tests_person_sharing`).
        answer = self.client.post(f'/common/api/grants/{grant.pk}/revoke/').json()
        self.assertEqual((True, False), (answer['done'], answer['requested']))
        self.client.force_login(self.reader)
        self.assertIn('collab_owner', self.client.get('/common/shares/').content.decode())


    def test_the_shares_page_says_what_the_others_changed_never_oneself(self):
        """2026-12-27, Fabien : « rappeler ces informations des modifications apportées par les autres utilisateurs
        sur la card de partage avec le détail au volet droit »."""
        from django.contrib.auth.models import Group
        from django.urls import reverse
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.common.services.sharing import shares_overview
        from wama.common.tests.tests_item_settings_contract import _posted, _writable_fields
        from wama.common.utils.param_schema import schema_for_app
        self._grant()
        role, _ = Group.objects.get_or_create(name=GROUP_PREFIX + 'recherche')      # the app opens to it
        for user in (self.owner, self.collaborator):
            user.groups.add(role)
        name, values = _writable_fields(type(self.card), schema_for_app('describer'))[0]

        def change(user):
            self.card.refresh_from_db()
            self.client.force_login(user)
            target = next(v for v in values if v != getattr(self.card, name))
            url = reverse('describer:update_settings', args=[self.card.pk])
            self.assertEqual(200, self.client.post(url, {name: _posted(target)}).status_code)

        from datetime import timedelta
        from django.utils import timezone
        from wama.common.models import CardGesture
        # A gesture from BEFORE the share (a copied card carries those of its origin) is no common work.
        CardGesture.objects.create(app='describer', object_type=type(self.card).__name__, object_id=str(self.card.pk),
                                   seq=1, acted=1, target='settings', user=self.collaborator, gesture={})
        CardGesture.objects.update(created_at=timezone.now() - timedelta(days=9))
        change(self.owner)
        (mine,) = shares_overview(self.owner)['shared']
        self.assertNotIn('changes', mine, 'nobody else touched it')
        change(self.collaborator)
        (mine,) = shares_overview(self.owner)['shared']
        self.assertEqual((1, 'collab_member'), (mine['changes']['count'], mine['changes']['by']))
        self.assertIn('→', mine['changes']['said'])
        self.assertIn(f'/{self.card.pk}', mine['preview_url'], 'the detail : the history of that card, in the panel')
        theirs = [r for r in shares_overview(self.collaborator)['received'] if r['pk'] == mine['pk']][0]
        self.assertEqual('collab_owner', theirs['changes']['by'])
        self.client.force_login(self.owner)
        page = self.client.get('/common/shares/')
        self.assertContains(page, 'data-others-changes', 1)
        self.assertContains(page, 'modifié par <b>collab_member</b>')


class CollaborationAcrossTheFleetTest(TestCase):
    """Sur CHAQUE app : un collaborateur enregistre les réglages d'une card (route de convention
    `update_settings`) ; un simple lecteur ne le peut pas ; personne d'autre que le propriétaire ne
    supprime (E2). Les réglages d'un collaborateur sont tracés au journal (E4)."""

    def test_settings_open_to_collaborators_delete_stays_with_the_owner(self):
        from django.urls import NoReverseMatch, reverse
        from wama.common.models import ObjectGrant, RunOutcome
        from wama.common.services.access_requests import entry_of
        from wama.common.services.sharing import partager
        from wama.common.tests.tests_queue_delete_contract import (SuppressionDansChaqueAppTest,
                                                                   _lot_de, _surfaces)
        from wama.common.utils.preview_registry import PreviewRegistry
        owner = User.objects.create_user('fleet_collab_owner', password='x')
        checked = 0
        for surface, delete_route, card_route in _surfaces():
            model = PreviewRegistry.get_model(surface)
            try:
                settings_url = reverse(card_route.replace('card_html', 'update_settings'), args=[0])
            except NoReverseMatch:
                continue
            with self.subTest(surface=surface):
                account = SuppressionDansChaqueAppTest._compte_pour(self, surface)
                _lot, (card,) = _lot_de(model, owner, 1)
                partager(owner, card, 'public')
                url = settings_url.replace('/0/', f'/{card.pk}/')
                as_reader = self.client.post(url, {}).status_code
                if as_reader == 501:
                    continue           # route non générée (trou de glu d'une jumelle) : rien à mesurer
                self.assertEqual(404, as_reader, 'un simple lecteur enregistre les réglages')
                entry = entry_of(card)
                ObjectGrant.objects.create(object_type=entry._meta.label, object_id=entry.pk,
                                           beneficiary=account, level='collaborate', state='granted')
                as_collaborator = self.client.post(url, {}).status_code
                self.assertNotEqual(404, as_collaborator,
                                    'le collaborateur ne peut pas enregistrer les réglages')
                # Un POST vide peut être REFUSÉ (400) : le journal ne note que ce qui a abouti.
                if as_collaborator < 400:
                    self.assertTrue(RunOutcome.objects.filter(signal='regle', user=account,
                                                              object_id=card.pk).exists(),
                                    'les réglages du collaborateur ne sont pas tracés (E4)')
                self.assertEqual(404, self.client.post(reverse(delete_route, args=[card.pk])).status_code,
                                 'le collaborateur supprime la card (E2)')
                checked += 1
        # Plancher = les DIX apps versionnées (les jumelles sont gitignorées) : l'anonymizer, la
        # dixième, a pris la route de convention le 2026-10-31 (`REMOVAL_LEDGER R192`) — avant, ses
        # réglages de collaborateur n'étaient pas tracés, et ce test le sautait sans rien dire.
        self.assertGreaterEqual(checked, 10, f'trop peu d’apps mesurées : {checked}')


class OwnVersionAcrossTheFleetTest(TestCase):
    """The « Modification » mode (2026-12-28, `services/forks.py`) on EVERY app: the first accepted change of the
    recipient goes to a card of their own, the original keeps every value, and a gesture that is refused or changes
    nothing leaves no version behind. Deleting the original stays with its owner."""

    def test_the_first_change_goes_to_a_card_of_their_own(self):
        from django.urls import NoReverseMatch, reverse
        from wama.common.models import LineageLink, ObjectGrant
        from wama.common.services.forks import HEADER, held
        from wama.common.tests.tests_item_settings_contract import _posted, _writable_fields
        from wama.common.tests.tests_queue_delete_contract import (SuppressionDansChaqueAppTest, _lot_de,
                                                                   _surfaces)
        from wama.common.utils.param_schema import schema_for_app
        from wama.common.utils.preview_registry import PreviewRegistry
        owner = User.objects.create_user('fleet_fork_owner', password='x')
        checked = 0
        for surface, delete_route, card_route in _surfaces():
            model = PreviewRegistry.get_model(surface)
            try:
                settings_url = reverse(card_route.replace('card_html', 'update_settings'), args=[0])
            except NoReverseMatch:
                continue
            with self.subTest(surface=surface):
                account = SuppressionDansChaqueAppTest._compte_pour(self, surface)
                _lot, (card,) = _lot_de(model, owner, 1)
                ObjectGrant.objects.create(object_type=model._meta.label, object_id=card.pk,
                                           beneficiary=account, level='fork', state='granted')
                url = settings_url.replace('/0/', f'/{card.pk}/')
                nothing = self.client.post(url, {})
                if nothing.status_code == 501:
                    continue                   # route not generated (a twin's gap): nothing to measure
                self.assertNotEqual(404, nothing.status_code, 'the recipient cannot change the card')
                self.assertIsNone(held(account, card), 'a version was born of a post that changes nothing')
                fields = _writable_fields(model, schema_for_app(surface))
                card.refresh_from_db()
                before = {f.attname: getattr(card, f.attname) for f in model._meta.concrete_fields}
                answer = name = target = None
                for name, values in fields:
                    target = next(v for v in values if v != getattr(card, name))
                    answer = self.client.post(url, {name: _posted(target)})
                    if held(account, card) is not None:
                        break
                own = held(account, card)
                self.assertIsNotNone(own, f'no version born ({answer.status_code} on {name})')
                self.assertEqual(target, getattr(own, name))
                self.assertEqual(f'{surface}:{card.pk}:{own.pk}', answer.headers.get(HEADER))
                card.refresh_from_db()
                self.assertEqual(before, {f.attname: getattr(card, f.attname)
                                          for f in model._meta.concrete_fields}, 'the original has moved')
                self.assertEqual(1, LineageLink.objects.filter(
                    relation='fork', source_object_id=str(card.pk), source_object_type=model.__name__).count())
                # The same address again: the version they have, not another one.
                self.client.post(url, {name: _posted(target)})
                self.assertEqual(own.pk, held(account, card).pk)
                self.assertEqual(404, self.client.post(reverse(delete_route, args=[card.pk])).status_code)
                checked += 1
        self.assertGreaterEqual(checked, 10, f'too few apps measured: {checked}')


class OwnVersionTest(TestCase):
    """What a person's own version is (`services/forks.py`): born in the original's state, files pointed at, put in
    its place in the queue, one per person; the original comes back when it goes."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        setting = override_settings(MEDIA_ROOT=self.tmp)
        setting.enable()
        self.addCleanup(setting.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import GROUP_PREFIX
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        self.model = Description
        self.owner = User.objects.create_user('fork_owner', password='x')
        self.anna = User.objects.create_user('fork_anna', password='x')
        self.bilal = User.objects.create_user('fork_bilal', password='x')
        role, _ = Group.objects.get_or_create(name=GROUP_PREFIX + 'recherche')
        for user in (self.owner, self.anna, self.bilal):
            user.groups.add(role)
        self.lot, self.cards = _lot_de(Description, self.owner, 3)
        self.card = self.cards[0]
        self._file(self.card, 'input_file', 'in.txt')
        self.card.result_text = 'a finished description'
        self.card.status = 'SUCCESS'
        self.card.save()

    def _file(self, card, field, name):
        import os
        rel = f'users/{self.owner.pk}/describer/input/{name}'
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as out:
            out.write('x')
        setattr(card, field, rel)
        return rel

    def _share(self, target, person, level='fork', nature='element'):
        from wama.common.services.sharing import share_with_person
        return share_with_person(self.owner, target, self.model, person, level, nature=nature, surface='describer')

    def _queue(self, user):
        from wama.common.utils.batch_common import build_batches_list
        from wama.describer.models import BatchDescription
        return build_batches_list(user, batch_model=BatchDescription, work_attr='description')

    def _shown(self, user):
        return {item.elem.pk for entry in self._queue(user) for item in entry['items']}

    def _change(self, user, card, status=200, **values):
        from django.urls import reverse
        self.client.force_login(user)
        answer = self.client.post(reverse('describer:update_settings', args=[card.pk]),
                                  values or self._another(card))
        self.assertEqual(status, answer.status_code, answer.content[:300])
        return answer

    def _another(self, card):
        from wama.common.tests.tests_item_settings_contract import _writable_fields
        from wama.common.utils.param_schema import schema_for_app
        name, values = _writable_fields(self.model, schema_for_app('describer'))[0]
        return {name: next(v for v in values if v != getattr(card, name))}

    def _binder(self, user, *coords, name='box'):
        from wama.common.services import binders
        box = binders.create(user, name)
        binders.file(user, box.pk, [('describer', nature, obj.pk) for nature, obj in coords])
        return box

    def _share_binder(self, box, person, level):
        from wama.common.models import Binder
        from wama.common.services.sharing import share_with_person
        return share_with_person(self.owner, box, Binder, person, level, surface='binders')

    def _access(self, user, card=None):
        from wama.common.services.access_requests import access_state
        return access_state(user, card or self.card)['mode']

    def test_a_shared_binder_never_lowers_a_right_given_directly(self):
        from wama.common.models import Binder
        from wama.common.services.share_removal import request_unshare
        for level in ('fork', 'collaborate'):
            with self.subTest(level=level):
                card = self.cards[('fork', 'collaborate').index(level)]
                self._share(card, self.anna, level)
                box = self._binder(self.owner, ('element', card), name=level)
                for person in (self.anna, self.bilal):
                    self._share_binder(box, person, 'read')
                self.assertEqual([level, 'read'], [self._access(self.anna, card), self._access(self.bilal, card)])
                self._change(self.bilal, card, status=404)
                self._change(self.anna, card)
                # The binder withdrawn takes back what it gave, and only that.
                request_unshare(self.owner, box, Binder, persons=[self.anna, self.bilal])
                self.assertEqual(level, self._access(self.anna, card))
                self.assertNotIn(card.pk, self._shown(self.bilal))

    def test_a_binder_shared_for_modification_gives_each_person_a_version(self):
        from wama.common.services.forks import held
        box = self._binder(self.owner, ('element', self.card))
        for person in (self.anna, self.bilal):
            self._share_binder(box, person, 'fork')
            self._change(person, self.card)
        own = {held(person, self.card).pk for person in (self.anna, self.bilal)}
        self.assertEqual(2, len(own - {self.card.pk}))
        # What enters the binder later follows, its sisters of the same lot stay out.
        from wama.common.services import binders
        binders.file(self.owner, box.pk, [('describer', 'element', self.cards[1].pk)])
        self.assertEqual('fork', self._access(self.anna, self.cards[1]))
        self.assertNotIn(self.cards[2].pk, self._shown(self.anna))

    def test_a_wider_right_from_a_binder_shows_the_original_beside_the_version(self):
        from wama.common.models import Binder
        from wama.common.services.forks import held
        from wama.common.services.share_removal import answer_removal, request_unshare, unshare_pending
        self._share(self.card, self.anna)
        self._change(self.anna, self.card)
        own = held(self.anna, self.card)
        box = self._binder(self.owner, ('element', self.card))
        self._share_binder(box, self.anna, 'collaborate')
        self.assertEqual({own.pk, self.card.pk}, self._shown(self.anna))
        from wama.common.services.forks import fork_grant
        self.assertIsNone(fork_grant(self.anna, self.card), 'who collaborates changes the original')
        # Her version says she has used it : it is only taken back with her agreement, like any share.
        request_unshare(self.owner, box, Binder, persons=[self.anna])
        self.assertEqual('collaborate', self._access(self.anna))
        (asked,) = unshare_pending(box)
        answer_removal(self.anna, asked, True)
        self.assertEqual(('fork', {own.pk}), (self._access(self.anna), self._shown(self.anna)))

    def test_it_enters_the_private_binders_that_hold_the_original_and_no_shared_one(self):
        from wama.common.models import Binder
        from wama.common.services.forks import held
        from wama.common.services.sharing import share_with_person
        self._share(self.lot, self.anna, nature='lot')
        by_card = self._binder(self.anna, ('element', self.card), name='card')
        by_lot = self._binder(self.anna, ('lot', self.lot), name='lot')
        shared = self._binder(self.anna, ('element', self.card), name='shared')
        share_with_person(self.anna, shared, Binder, self.bilal, 'read', surface='binders')
        self._change(self.anna, self.card)
        own = held(self.anna, self.card)
        self.assertEqual([True, True, False], [
            box.entries.filter(family='describer', nature='element', element_id=str(own.pk)).exists()
            for box in (by_card, by_lot, shared)])
        self.assertNotIn(own.pk, self._shown(self.bilal))
        # Left out of the shared one, and said : a queue filtered by it no longer shows either card.
        from wama.common.models import Notification
        (said,) = Notification.objects.filter(recipient=self.anna, kind='own_version')
        self.assertIn('« shared »', said.title)
        self.assertIn(self.bilal.username, said.body.replace('1 personne', self.bilal.username))

    def test_a_start_on_the_original_leaves_no_trace_and_no_cancelled_schedule_on_it(self):
        from unittest import mock
        from django.urls import reverse
        from wama.common.models import RunOutcome
        from wama.common.services.forks import HEADER, held
        self._share(self.card, self.anna)
        RunOutcome.objects.create(app='describer', object_type='Description', object_id=self.card.pk,
                                  user=self.owner, signal='produit', model_keys=[], detail={})
        self.client.force_login(self.anna)
        with mock.patch('wama.common.utils.item_views._launch', return_value=mock.Mock(id='t-9')), \
                mock.patch('wama.common.services.scheduled_actions.cancel_for_item') as cancelled:
            answer = self.client.post(reverse('describer:start', args=[self.card.pk]))
        self.assertEqual(200, answer.status_code, answer.content[:300])
        own = held(self.anna, self.card)
        self.assertEqual([own.pk], [int(call.args[1]) for call in cancelled.call_args_list])
        self.assertEqual(['produit'], list(RunOutcome.objects.filter(
            app='describer', object_id=self.card.pk).values_list('signal', flat=True)))
        # The task that could not be sent : their version exists, the page is told.
        with mock.patch('wama.common.utils.item_views._launch', side_effect=OSError('no broker')):
            self._share(self.cards[1], self.anna)
            answer = self.client.post(reverse('describer:start', args=[self.cards[1].pk]))
        self.assertEqual(503, answer.status_code)
        self.assertEqual(f'describer:{self.cards[1].pk}:{held(self.anna, self.cards[1]).pk}', answer[HEADER])

    def test_the_assistant_marks_their_version_and_reads_the_true_refusal(self):
        from unittest import mock
        from wama import tool_api
        from wama.common.history_views import history_panel
        from wama.common.services.forks import ForkRefused, held
        self._share(self.card, self.anna)
        with mock.patch('wama.common.services.card_history.totals', return_value={'total': 1, 'undo': 1, 'redo': 0}):
            self.assertEqual([True, False], [history_panel('describer', self.card, user)['editable']
                                             for user in (self.anna, self.bilal)])
        with mock.patch('wama.common.services.forks.take', side_effect=ForkRefused('folder out of reach')):
            self.assertIn('folder out of reach', tool_api.TOOL_REGISTRY["start_describer"](self.anna, self.card.pk)['error'])
        with mock.patch('wama.common.utils.media_marks.edit_card_track', return_value={}) as edited:
            tool = next(f for f in tool_api.TOOL_REGISTRY.values() if f.__name__ == "edit_item_marks")
            answer = tool(self.anna, 'describer', self.card.pk, 'x', 'mask', mark=0)
        self.assertNotIn('error', answer)
        self.assertEqual(held(self.anna, self.card).pk, edited.call_args.args[0].pk)

    def test_the_last_version_frees_the_file_for_its_owner(self):
        from pathlib import Path
        from wama.common.models import ReleasedFile
        from wama.common.services import lineage
        from wama.common.services.forks import take
        from wama.common.utils.queue_duplication import release_card_files
        from wama.common.utils.work_dir import purge_job_dir
        self._share(self.card, self.anna)
        own, name = take(self.anna, self.card), self.card.input_file.name
        said = [next(line['text'] for line in lineage.of_card(own, user)['origins'] if line['relation'] == 'fork')
                for user in (self.anna, self.owner)]
        self.assertTrue(said[0].startswith('Votre version d'), said)
        self.assertTrue(said[1].startswith('Version d'), said)
        folder = Path(self.tmp) / 'users' / str(self.owner.pk) / 'describer' / 'output' / 'job_7'
        folder.mkdir(parents=True)
        (folder / 'out.txt').write_text('x')
        self.model.objects.filter(pk=own.pk).update(result_file=(folder / 'out.txt').relative_to(self.tmp).as_posix())
        self.assertEqual(0, purge_job_dir(folder.parent, 7, card=self.card))
        self.assertTrue(folder.is_dir())
        release_card_files(self.card)
        self.card.delete()
        self.assertFalse(ReleasedFile.objects.filter(path=name).exists(), 'their version still uses it')
        own.refresh_from_db()
        release_card_files(own)
        self.assertEqual([self.owner.pk], list(ReleasedFile.objects.filter(path=name).values_list('user_id', flat=True)))

    def test_whatever_takes_the_last_version_away_frees_the_file_for_its_owner(self):
        import os
        from wama.common.models import ReleasedFile
        from wama.common.services.card_transfer import _hand_over_files
        from wama.common.services.forks import take
        from wama.common.services.retention import purge_element
        from wama.common.services.revisions import _discard
        from wama.common.utils.queue_duplication import safe_delete_file
        gestures = {'expired': purge_element, 'relaunched': lambda own: safe_delete_file(own, 'input_file'),
                    'given': lambda own: _hand_over_files([own], self.bilal)}
        for card, (gesture, run) in zip(self.cards, gestures.items()):
            with self.subTest(gesture=gesture):
                name = self._file(card, 'input_file', f'{gesture}.txt')
                card.save()
                self._share(card, self.anna)
                own = take(self.anna, card)
                run(own) if gesture == 'relaunched' else None      # the original still there : nothing is freed
                self.assertFalse(ReleasedFile.objects.filter(path=name).exists())
                card.delete()
                run(own)
                self.assertEqual([self.owner.pk],
                                 list(ReleasedFile.objects.filter(path=name).values_list('user_id', flat=True)))
                self.assertTrue(os.path.isfile(os.path.join(self.tmp, name)), 'freed, never erased')
        kept = self._file(self.card, 'input_file', 'kept.txt')
        stranger = self.model(user=self.anna, input_file=kept)
        stranger.save()
        self.assertFalse(_discard(stranger, kept, 'input_file'))
        self.assertTrue(ReleasedFile.objects.filter(path=kept, user=self.owner).exists())

    def test_what_a_step_is_about_to_rewrite_is_first_copied_at_the_person_s(self):
        import os
        from types import SimpleNamespace
        from unittest import mock
        from wama.common.models import ProcessRun, ReleasedFile
        from wama.common.services import process_runs
        from wama.common.services.forks import take
        from wama.common.services.output_process import output_step
        from wama.common.utils.task_skeleton import _bring_outputs_home
        from wama.imager.models import ImageGeneration
        rel = f'users/{self.owner.pk}/imager/output/image/x.png'
        path = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(path))
        from PIL import Image
        Image.new('RGB', (8, 8), 'red').save(path)
        with open(path, 'rb') as read:
            before = read.read()
        original = ImageGeneration.objects.create(user=self.owner, prompt='x', status='SUCCESS', generated_images=[rel])
        process_runs.succeed(original, 'generate', output_ref=rel)
        from wama.common.services.sharing import share_with_person
        share_with_person(self.owner, original, ImageGeneration, self.anna, 'fork', surface='imager')
        own = take(self.anna, original)
        self.assertEqual([rel], own.generated_images, 'only read, it points')
        step = output_step('generated_images', domain='image', app_id='imager', format_of=lambda *_a: 'webp')
        ctx = SimpleNamespace(progress=lambda *_a: None, console=lambda *_a: None, reset_progress=lambda: None)
        from wama.imager.function_specs import PIPELINE
        _bring_outputs_home(own, PIPELINE.spec('output'))              # what the skeleton does before that very step
        with mock.patch('shutil.copy2', side_effect=OSError('disk full')), self.assertRaises(OSError):
            step(own, ctx)
        done = step(own, ctx)['fields']
        (mine,) = own.generated_images
        self.assertTrue(mine.startswith(f'users/{self.anna.pk}/imager/'), mine)
        self.assertEqual([mine], list(ProcessRun.objects.filter(object_id=str(own.pk), app='imager', node_id='generate')
                                      .values_list('output_ref', flat=True)), 'not a lost output : it does not replay')
        self.assertTrue(all(f'users/{self.anna.pk}/' in str(name).replace(os.sep, '/') for name in done['generated_images']))
        original.refresh_from_db()
        self.assertEqual([rel], original.generated_images)
        with open(path, 'rb') as read:
            self.assertEqual(before, read.read(), 'the original keeps its file, byte for byte')
        self.assertEqual(['x.png'], os.listdir(os.path.dirname(path)))
        self.assertFalse(ReleasedFile.objects.filter(path=rel).exists())
        # The other way round : the original replays its output, the version that points at it keeps what it shows.
        other = take(self.bilal, original) if share_with_person(
            self.owner, original, ImageGeneration, self.bilal, 'fork', surface='imager') else None
        step(original, ctx)
        self.assertEqual([rel], other.generated_images)
        with open(path, 'rb') as read:
            self.assertEqual(before, read.read())
        # … and wherever the owner's file lives : put away in their library, it is still theirs.
        library = f'users/{self.owner.pk}/media_library/image/x.png'
        os.makedirs(os.path.dirname(os.path.join(self.tmp, library)))
        os.replace(path, os.path.join(self.tmp, library))
        ImageGeneration.objects.filter(pk=other.pk).update(generated_images=[library])
        other.refresh_from_db()
        step(other, ctx)
        self.assertEqual(['x.png'], os.listdir(os.path.join(self.tmp, os.path.dirname(library))))
        with open(os.path.join(self.tmp, library), 'rb') as read:
            self.assertEqual(before, read.read())

    def test_two_versions_given_together_free_the_file_they_share(self):
        from wama.common.models import ReleasedFile
        from wama.common.services.card_transfer import _hand_over_files
        from wama.common.services.forks import take
        shared = self.card.input_file.name
        self.model.objects.filter(pk=self.cards[1].pk).update(input_file=shared)
        owns = []
        for card in self.cards[:2]:
            card.refresh_from_db()
            self._share(card, self.anna)
            owns.append(take(self.anna, card))
            card.delete()
        _hand_over_files(owns, self.bilal)
        self.assertEqual([self.owner.pk], list(ReleasedFile.objects.filter(path=shared).values_list('user_id', flat=True)))

    def test_a_birth_that_fails_leaves_no_copy(self):
        import glob
        import os
        from unittest import mock
        from wama.common.services.forks import take
        self._share(self.card, self.anna)
        with mock.patch('wama.common.utils.queue_duplication._not_in_media', return_value=True), \
                mock.patch('wama.common.services.forks._carry_results', side_effect=RuntimeError('broken')), \
                self.assertRaises(RuntimeError):
            take(self.anna, self.card)
        left = glob.glob(os.path.join(self.tmp, f'users/{self.anna.pk}', '**', '*.txt'), recursive=True)
        self.assertEqual([], left)

    def test_a_refused_gesture_leaves_no_copy_of_a_connected_file(self):
        import os
        from unittest import mock
        from wama.common.services.forks import writing
        self._share(self.card, self.anna)
        with mock.patch('wama.common.utils.queue_duplication._not_in_media', return_value=True):
            with self.assertRaises(ValueError), writing(self.anna, self.card) as own:
                copied = os.path.join(self.tmp, own.input_file.name)
                self.assertTrue(os.path.isfile(copied) and f'users/{self.anna.pk}/' in copied)
                raise ValueError('refused')
            self.assertFalse(os.path.exists(copied))
            with writing(self.anna, self.card) as own:
                pass
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, own.input_file.name)), 'accepted : it keeps its copy')

    def test_a_version_that_cannot_be_born_says_why_whatever_the_gesture(self):
        import json
        from unittest import mock
        from django.urls import reverse
        from wama.common.services.forks import ForkRefused, held
        self._share(self.card, self.anna)
        self.client.force_login(self.anna)
        marks = reverse('common:api_marks_edit', args=['describer', self.card.pk])
        with mock.patch('wama.common.services.forks.take', side_effect=ForkRefused('folder out of reach')):
            answers = [self.client.post(marks, json.dumps({'track': 'x', 'gesture': 'mask'}), 'application/json'),
                       self.client.post(reverse('describer:start', args=[self.card.pk])),
                       self._change(self.anna, self.card, status=400)]
        for answer in answers:
            self.assertEqual((400, True), (answer.status_code, 'folder out of reach' in answer.content.decode()))
        # Born, then the start fails : the assistant is told where to go on.
        from wama.tool_api import execute_tool
        with mock.patch('wama.common.utils.item_views._launch', side_effect=OSError('no broker')):
            said = execute_tool('start_describer', {'description_id': self.card.pk}, self.anna)
        self.assertIn("non envoyée", said["error"])
        self.assertEqual(held(self.anna, self.card).pk, said['own_version'])
        self.assertIn("n'a pas abouti", said['own_version_note'])

    def test_without_its_link_a_version_is_not_born(self):
        from unittest import mock
        from wama.common.services.forks import take
        self._share(self.card, self.anna)
        with mock.patch('wama.common.services.lineage.card_born', side_effect=RuntimeError('no link')), \
                self.assertRaises(RuntimeError):
            take(self.anna, self.card)
        self.assertFalse(self.model.objects.filter(user=self.anna).exists())

    def test_it_is_born_with_the_result_and_points_at_the_files(self):
        from wama.common.models import Notification
        from wama.common.services.forks import held
        from wama.common.utils.media_paths import readable_by
        self._share(self.card, self.anna)
        self._change(self.anna, self.card)
        own = held(self.anna, self.card)
        self.assertEqual((self.anna.pk, 'a finished description', 'SUCCESS'),
                         (own.user_id, own.result_text, own.status))
        self.assertEqual(self.card.input_file.name, own.input_file.name, 'the file was copied')
        self.assertEqual(1, Notification.objects.filter(recipient=self.owner, kind='own_version').count())
        # The share withdrawn, their version still reads its file.
        from wama.common.models import ObjectGrant
        ObjectGrant.objects.filter(beneficiary=self.anna).delete()
        self.assertTrue(readable_by(own.input_file.name, self.anna))
        self.assertFalse(readable_by(own.input_file.name, self.bilal))

    def test_the_trace_of_what_made_the_result_is_born_with_it(self):
        from wama.common.models import ProcessRun
        from wama.common.services import process_runs, revisions
        from wama.common.services.forks import take
        for node, status in (('main', 'SUCCESS'), ('summary', 'RUNNING')):
            ProcessRun.objects.create(**process_runs.address(self.card), node_id=node, process_key='describer',
                                      status=status, model_key='some-model', task_id='t-1')
        revisions.record_revision('describer', self.card, user=self.owner, settings={'max_length': 42})
        self._share(self.card, self.anna)
        own = take(self.anna, self.card)
        self.assertEqual([('main', 'SUCCESS', 'some-model', '')], list(
            process_runs.lines(own).values_list('node_id', 'status', 'model_key', 'task_id')))
        self.assertEqual({'max_length': 42}, revisions.current_revision('describer', own).settings)
        self.assertEqual(2, process_runs.lines(self.card).count())

    def test_an_entry_without_a_lot_leaves_and_a_lot_of_the_same_number_stays(self):
        from unittest import mock
        from wama.common.services import reception
        self._share(self.card, self.anna)
        with mock.patch.object(reception, 'received_mode', return_value=(
                {'key': 'fork', 'icon': '', 'label': 'Modification'}, set(), set(), {self.card.pk, self.lot.pk})):
            self.assertIsNone(reception.entry_arrangement(self.anna, self.card, {}))
            self.assertIsNotNone(reception.entry_arrangement(self.anna, self.lot, {}))

    def test_a_gesture_refused_while_writing_takes_its_version_away(self):
        from wama.common.services.forks import held, told, writing
        self._share(self.card, self.anna)
        with told() as cards:
            with self.assertRaises(ValueError), writing(self.anna, self.card) as own:
                self.assertNotEqual(self.card.pk, own.pk)
                raise ValueError('refused')
            self.assertEqual(([], None), (cards, held(self.anna, self.card)))
            with writing(self.anna, self.card) as own:
                pass
            self.assertEqual([('describer', self.card.pk, own.pk)], cards)

    def test_a_running_original_gives_its_settings_not_a_result(self):
        from wama.common.services.forks import take
        self.model.objects.filter(pk=self.card.pk).update(status='RUNNING', task_id='t-1')
        self._share(self.card, self.anna)
        own = take(self.anna, self.card)
        self.assertEqual(('PENDING', ''), (own.status, own.result_text or ''))
        self.assertFalse(own.task_id)
        self.assertEqual(self.card.input_file.name, own.input_file.name)

    def test_each_person_has_one_and_the_queue_shows_it_in_place_of_the_original(self):
        from wama.common.services.forks import forks_of, held
        for person in (self.anna, self.bilal):
            self._share(self.card, person)
            self.assertEqual({self.card.pk}, self._shown(person))
            self._change(person, self.card)
        mine, theirs = held(self.anna, self.card), held(self.bilal, self.card)
        self.assertNotEqual(mine.pk, theirs.pk)
        self.assertEqual({mine.pk}, self._shown(self.anna))
        self.assertEqual({theirs.pk}, self._shown(self.bilal))
        self.assertEqual({c.pk for c in self.cards}, self._shown(self.owner), 'the owner sees their three cards')
        self.assertEqual({self.card.pk: mine.pk}, forks_of(self.anna, self.model, [c.pk for c in self.cards]))
        from wama.common.services.forks import take
        self.assertEqual(mine.pk, take(self.anna, self.card).pk, 'a second request makes no second version')
        mine.delete()                                          # the original comes back by itself
        self.assertEqual({self.card.pk}, self._shown(self.anna))

    def test_a_lot_shared_for_modification_keeps_the_cards_not_yet_changed(self):
        from wama.common.services.forks import held
        self._share(self.lot, self.anna, nature='lot')
        (entry,) = self._queue(self.anna)
        self.assertEqual(('fork', set()), (entry['share_mode'], entry['fork_cards']))
        self._change(self.anna, self.card)
        own = held(self.anna, self.card)
        self.assertEqual({own.pk, self.cards[1].pk, self.cards[2].pk}, self._shown(self.anna))
        received = next(e for e in self._queue(self.anna) if e.get('received_from'))
        self.assertEqual('fork', received['share_mode'])

    def test_a_card_for_modification_in_a_lot_for_reading_is_the_only_one_unlocked(self):
        self._share(self.lot, self.anna, 'read', nature='lot')
        self._share(self.card, self.anna)
        (entry,) = self._queue(self.anna)
        self.assertEqual(('read', {self.card.pk}, set()),
                         (entry['share_mode'], entry['fork_cards'], entry['worked_cards']))
        self.assertIn('Modification sur 1 card', entry['share_label'])
        self._change(self.anna, self.cards[1], status=404)

    def test_a_refused_change_or_an_impossible_start_leaves_no_version(self):
        from unittest import mock
        from wama.common.services.forks import held
        from wama.common.utils import item_views
        self._share(self.card, self.anna)
        self._change(self.anna, self.card, status=400, max_length='not a number')
        declaration = item_views.declaration_for(self.model)
        import dataclasses
        closed = dataclasses.replace(declaration, startable=lambda card: False)
        self.assertEqual(400, item_views.start_one_item(closed, self.card.pk, user=self.anna)[2][0])
        with mock.patch('wama.common.services.forks.take') as born:
            item_views.start_one_item(declaration, self.cards[1].pk, user=self.anna)
        born.assert_not_called()
        self.assertIsNone(held(self.anna, self.card))

    def test_the_start_button_runs_their_version_and_leaves_the_original(self):
        from wama.common.services.forks import held
        from wama.common.utils import item_views
        self._share(self.card, self.anna)
        started, _extra, refusal = item_views.start_one_item(item_views.declaration_for(self.model),
                                                             self.card.pk, user=self.anna)
        self.assertIsNone(refusal)
        self.card.refresh_from_db()
        self.assertEqual(('SUCCESS', 'a finished description'), (self.card.status, self.card.result_text))
        self.assertEqual(held(self.anna, self.card).pk, started.pk)

    def test_a_withdrawn_right_closes_the_original_and_leaves_their_version(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.forks import held
        self._share(self.card, self.anna)
        self._change(self.anna, self.card)
        own = held(self.anna, self.card)
        ObjectGrant.objects.filter(beneficiary=self.anna).delete()
        self._change(self.anna, self.card, status=404)
        self._change(self.anna, own)
        # Withdrawn between the reading and the writing : read again when writing.
        from django.http import Http404
        from wama.common.services.forks import writable
        with self.assertRaises(Http404):
            writable(self.anna, self.cards[1])

    def test_the_version_can_be_asked_for_and_reading_alone_does_not_give_one(self):
        from wama.common.services.forks import held
        self.client.force_login(self.anna)
        asked = {'surface': 'describer', 'pk': self.card.pk}
        self._share(self.card, self.anna, 'read')
        self.assertEqual(404, self.client.post('/common/api/own-version/', asked).status_code)
        self._share(self.card, self.anna)
        first = self.client.post('/common/api/own-version/', asked).json()
        self.assertEqual(held(self.anna, self.card).pk, first['own'])
        self.assertEqual(first['own'], self.client.post('/common/api/own-version/', asked).json()['own'])
        self.client.force_login(self.owner)
        self.assertEqual(409, self.client.post('/common/api/own-version/', asked).status_code)

    def test_the_assistant_is_told_which_card_its_change_went_to(self):
        from wama.common.services.forks import held
        from wama.tool_api import execute_tool
        self._share(self.card, self.anna)
        answer = execute_tool('update_item_settings', {
            'app': 'describer', 'pk': self.card.pk,
            'settings': self._another(self.card)}, self.anna)
        own = held(self.anna, self.card)
        self.assertIsNotNone(own, answer)
        self.assertEqual(own.pk, answer.get('own_version'), answer)

    def test_the_mode_is_asked_for_granted_and_said_on_both_sides(self):
        from wama.common.services.access_requests import AccessRequestRefused, access_state, answer, request_access
        self._share(self.card, self.anna, 'read')
        grant = request_access(self.anna, self.card, 'fork', surface='describer')
        answer(self.owner, grant, True)
        self._change(self.anna, self.card)
        state = access_state(self.anna, self.card)
        self.assertEqual('fork', state['mode'])
        self.assertEqual(['fork', 'collaborate'], [m['key'] for m in state['modes']], 'a mode they already have')
        with self.assertRaises(AccessRequestRefused):
            request_access(self.anna, self.card, 'fork', surface='describer')
        (mine,) = self._queue(self.owner)
        self.assertIn('Modification', mine['share_label'])


class GestureLogAppNameTest(TestCase):
    """Le journal des gestes (`RunOutcome`, middleware) reconnaît une app dont `app_name` est POINTÉ.

    Sonde du 2026-10-03 : reader, composer et transcriber déclarent `app_name = 'wama.reader'` ; le
    middleware cherchait ce nom tel quel au registre de détail et ne captait RIEN pour elles
    (téléchargement, suppression, relance) — depuis la création du middleware, sans rien dire."""

    def test_every_queue_app_route_resolves_to_a_name_the_registry_knows(self):
        from django.urls import resolve, reverse
        from wama.common.middleware import app_of
        from wama.common.tests.tests_queue_delete_contract import _surfaces
        from wama.common.utils.detail_registry import DetailRegistry
        for surface, delete_route, _card in _surfaces():
            with self.subTest(surface=surface):
                match = resolve(reverse(delete_route, args=[1]))
                self.assertIsNotNone(DetailRegistry.get(app_of(match)),
                                     f'{match.app_name!r} / {match.namespace!r} : app inconnue du journal')

    def test_a_dotted_app_name_is_read_on_its_namespace(self):
        from types import SimpleNamespace
        from wama.common.middleware import app_of
        self.assertEqual('reader', app_of(SimpleNamespace(app_name='wama.reader', namespace='reader')))


class ShareLabelTest(TestCase):
    """La PASTILLE du niveau de partage, des deux côtés (`reception.entry_arrangement`)."""

    def test_both_sides_carry_the_share_label_and_a_private_entry_none(self):
        from wama.common.services.reception import entry_arrangement, lines_for
        from wama.common.services.sharing import partager
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import BatchDescription, Description
        owner = User.objects.create_user('label_owner', password='x')
        other = User.objects.create_user('label_other', password='x')
        lot, (card,) = _lot_de(Description, owner, 1)
        self.assertEqual({}, entry_arrangement(owner, lot, {}), 'une entrée privée porte une pastille')
        partager(owner, card, 'public')
        lot.refresh_from_db()
        mine = entry_arrangement(owner, lot, {})
        self.assertEqual('Partagée · Public · 👁 Lecture seule', mine['share_label'])
        theirs = entry_arrangement(other, lot, lines_for(other, BatchDescription))
        self.assertTrue(theirs['share_label'].startswith('Reçue de label_owner'))
        self.assertTrue(theirs['share_label'].endswith('👁 Lecture seule'))

    def test_the_share_modal_receives_the_declared_modes(self):
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.describer.models import Description
        owner = User.objects.create_user('label_modal', password='x')
        _lot, (card,) = _lot_de(Description, owner, 1)
        self.client.force_login(owner)
        data = self.client.get(f'/common/api/partage/describer/element/{card.pk}/').json()
        self.assertEqual(['read', 'fork', 'collaborate'], [m['key'] for m in data['modes']])
