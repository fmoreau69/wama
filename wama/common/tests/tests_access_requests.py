"""DEMANDER un accès sur une card reçue, et la PASTILLE de partage (2026-10-03, décision de Fabien).

`WAMA_COLLABORATION §3bis` : le destinataire voit son niveau (coché) et demande un niveau supérieur ;
le propriétaire est prévenu dans WAMA et répond : la PROPRIÉTÉ cède la card (« Transférer à… »), la
collaboration ouvre l'originale, la MODIFICATION donne à chacun sa version (2026-12-28). La demande et le droit sont la même ligne (`ObjectGrant`).
"""
import shutil
import tempfile
from unittest import mock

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
        # Everyone present is told to everyone (2026-12-31) — the first to come sees the second.
        self.assertEqual([self.collaborator.username], [p['name'] for p in edit_lock.others(self.card, self.owner)])
        self.assertEqual(f'u{self.collaborator.pk}', edit_lock.others(self.card, self.owner)[0]['key'])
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


def fork_follow_link(own):
    from wama.common.services.forks import _links
    return _links(type(own), [own.pk], side='derived').get()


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
        # The other versions follow in a task (`fork_follow._followed_by_versions`) : here, at once.
        from wama.common.tasks import follow_original_task
        at_once = mock.patch.object(follow_original_task, 'delay', side_effect=follow_original_task.run)
        at_once.start()
        self.addCleanup(at_once.stop)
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
        from wama.common.models import ItemRevision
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

    # ── What they have not changed keeps following the original (`services/fork_follow.py`) ─────────────

    def _born(self, card=None, person=None):
        from wama.common.services.forks import take
        card, person = card or self.card, person or self.anna
        self._share(card, person)
        return take(person, card)

    def _by(self, user, card, **values):
        """A settings gesture through the route, what waits for the end of the transaction included."""
        with self.captureOnCommitCallbacks(execute=True):
            self._change(user, card, **values)

    def _names(self):
        from wama.common.tests.tests_item_settings_contract import _writable_fields
        from wama.common.utils.param_schema import schema_for_app
        found = _writable_fields(self.model, schema_for_app('describer'))
        self.assertGreater(len(found), 1, 'two settings are needed')
        return found[:2]

    def _said(self, own):
        from wama.common.services import lineage
        return next(line['text'] for line in lineage.of_card(own, own.user)['origins'] if line['relation'] == 'fork')

    def test_a_setting_they_have_not_changed_follows_and_theirs_stays(self):
        (one, ones), (two, twos) = self._names()
        own = self._born()
        self.assertIn('suit l\'originale', self._said(own))
        mine = next(v for v in ones if v != getattr(self.card, one))
        self._by(self.anna, own, **{one: mine})
        for name, values in ((one, ones), (two, twos)):
            self.card.refresh_from_db()
            self._by(self.owner, self.card, **{name: next(v for v in values if v not in (getattr(self.card, name), mine))
                                               if len(values) > 2 or name == two else getattr(self.card, name)})
        own.refresh_from_db(), self.card.refresh_from_db()
        self.assertEqual((mine, getattr(self.card, two)), (getattr(own, one), getattr(own, two)))
        self.assertIn('sauf', self._said(own))

    def test_the_old_value_chosen_on_purpose_stays_theirs_and_undone_it_follows_again(self):
        from wama.common.services import card_history
        name, values = max(self._names(), key=lambda found: len(set(found[1])))
        own, old = self._born(), getattr(self.card, name)
        new = next(v for v in values if v != old)
        self._by(self.owner, self.card, **{name: new})
        own.refresh_from_db()
        self.assertEqual(new, getattr(own, name))
        self.assertEqual({}, card_history.counts(own), 'what came down is not theirs to undo')
        self._by(self.anna, own, **{name: old})                  # on purpose
        own.refresh_from_db()
        from wama.common.services import fork_follow
        fork_follow.catch_up(fork_follow_link(own).pk)
        own.refresh_from_db()
        self.assertEqual(old, getattr(own, name))
        # The original has moved on since : undone — even while their version runs —, their value gives way to today's,
        # not to the one it replaced.
        last = next(v for v in values if v not in (old, new))
        self.card.refresh_from_db()
        self._by(self.owner, self.card, **{name: last})
        own.refresh_from_db()
        self.assertEqual(old, getattr(own, name))
        self.model.objects.filter(pk=own.pk).update(status='RUNNING')
        with self.captureOnCommitCallbacks(execute=True):
            card_history.step(own, user=self.anna)
        own.refresh_from_db()
        self.assertEqual(new, getattr(own, name))
        self.model.objects.filter(pk=own.pk).update(status='SUCCESS')
        self._follow(self.card)
        own.refresh_from_db()
        self.assertEqual(last, getattr(own, name))

    def _finish(self, card, text, user):
        """What a run leaves : the result, its line, its record, then the skeleton's word."""
        from wama.common.services import fork_follow, process_runs, revisions
        with self.captureOnCommitCallbacks(execute=True):
            self.model.objects.filter(pk=card.pk).update(status='SUCCESS', result_text=text)
            card.refresh_from_db()
            process_runs.lines(card).delete()
            process_runs.succeed(card, 'main', output_ref='')
            process_runs.lines(card).update(task_id=f't-{text}')
            revisions.record_revision('describer', card, user=user, settings={})
            fork_follow.changed(card)

    def test_a_result_follows_until_they_have_run_their_own(self):
        from wama.common.services import process_runs, revisions
        from wama.common.models import ItemRevision
        own = self._born()
        self._finish(self.card, 'second', self.owner)
        own.refresh_from_db()
        self.assertEqual(('second', 'SUCCESS'), (own.result_text, own.status))
        self.assertEqual([''], list(process_runs.lines(own).values_list('task_id', flat=True)))
        ItemRevision.objects.filter(**revisions._target("describer", own)).update(number=7)   # her records are numbered apart
        revisions.keep_version('describer', own, user=self.anna)
        own.refresh_from_db()
        self.assertNotIn('sauf', self._said(own), 'keeping a version of it changes nothing in it')
        number = revisions.current_revision('describer', own).number
        self._by(self.owner, self.card)                           # a setting : no result, so no record more
        self.assertEqual(number, revisions.current_revision('describer', own).number)
        self._finish(own, 'mine', self.anna)
        self._finish(self.card, 'third', self.owner)
        own.refresh_from_db()
        self.assertEqual('mine', own.result_text)
        self.assertIn('le résultat', self._said(own))

    def test_a_result_being_made_waits_on_either_side(self):
        own = self._born()
        self.model.objects.filter(pk=own.pk).update(status='RUNNING')
        self._finish(self.card, 'second', self.owner)
        first, second = own.input_file.name, self._file(self.card, 'input_file', 'second.txt')
        self.model.objects.filter(pk=self.card.pk).update(input_file=second)
        self._follow(self.card)
        own.refresh_from_db()
        self.assertEqual(('RUNNING', 'a finished description', first), (own.status, own.result_text, own.input_file.name))
        # Stopped before its run had begun : what waited comes down.
        from wama.common.services import process_runs
        from wama.common.utils.process_control import _mark_reconciled, stop_instance
        with self.captureOnCommitCallbacks(execute=True):
            stop_instance(own)
        own.refresh_from_db()
        self.assertEqual(('SUCCESS', 'second', second), (own.status, own.result_text, own.input_file.name))
        # A run of theirs that had begun, and died : the inputs come down, the result stays theirs.
        run = process_runs.lines(own).first()
        type(run).objects.filter(pk=run.pk).update(task_id='theirs')
        self.model.objects.filter(pk=own.pk).update(status='RUNNING')
        third = self._file(self.card, 'input_file', 'third.txt')
        self.model.objects.filter(pk=self.card.pk).update(input_file=third)
        self._finish(self.card, 'third', self.owner)
        own.refresh_from_db()
        with self.captureOnCommitCallbacks(execute=True):
            _mark_reconciled(own, 'status', 'task_id', 'FAILURE', 'error_message', 'dead')
        own.refresh_from_db()
        self.assertEqual(('FAILURE', 'second', third), (own.status, own.result_text, own.input_file.name))
        self.assertIn('le résultat', self._said(own))
        type(run).objects.filter(pk=run.pk).update(task_id='')
        self.model.objects.filter(pk=own.pk).update(status='SUCCESS', result_text='second', error_message='')
        self._finish(self.card, 'second', self.owner)
        self.model.objects.filter(pk=self.card.pk).update(status='RUNNING', result_text='')
        self._follow(self.card)
        own.refresh_from_db()
        self.assertEqual(('SUCCESS', 'second'), (own.status, own.result_text))

    def _follow(self, card):
        from wama.common.services import fork_follow
        with self.captureOnCommitCallbacks(execute=True):
            fork_follow.changed(card)

    def test_an_input_replaced_at_the_original_comes_down_unless_theirs_is_another(self):
        from wama.common.models import ReleasedFile
        own, theirs = self._born(), self._born(person=self.bilal)
        kept = self._file(theirs, 'input_file', 'theirs.txt')
        self.model.objects.filter(pk=theirs.pk).update(input_file=kept)
        first = self.card.input_file.name
        second = self._file(self.card, 'input_file', 'second.txt')
        self.model.objects.filter(pk=self.card.pk).update(input_file=second)
        # A reference is an input too : the result is measured again, and a step back to its launch is no longer stale.
        with mock.patch('wama.common.services.result_evaluation.evaluate') as measured, \
                mock.patch('wama.common.services.process_pipeline.settle_card') as settled:
            self._follow(self.card)
        self.assertEqual(([own.pk], [own.pk]), ([call.args[1].pk for call in measured.call_args_list],
                                                [call.args[0].pk for call in settled.call_args_list]))
        own.refresh_from_db(), theirs.refresh_from_db()
        self.assertEqual((second, kept), (own.input_file.name, theirs.input_file.name))
        self.assertEqual([self.owner.pk], list(ReleasedFile.objects.filter(path=first).values_list('user_id', flat=True)))
        # A file that cannot be read is not taken ; it comes down at the next change.
        self.model.objects.filter(pk=self.card.pk).update(input_file=f'users/{self.owner.pk}/describer/input/later.txt')
        self._follow(self.card)
        own.refresh_from_db()
        self.assertEqual(second, own.input_file.name)
        later = self._file(self.card, 'input_file', 'later.txt')
        self._follow(self.card)
        own.refresh_from_db(), theirs.refresh_from_db()
        self.assertEqual((later, kept), (own.input_file.name, theirs.input_file.name), 'theirs, change after change')

    def test_a_copy_that_fails_is_tried_again_and_leaves_nothing_behind(self):
        from wama.common.services import card_pipelines
        from wama.common.utils import port_fields
        from wama.common.utils.media_paths import designate
        own = self._born()
        name = self._file(self.model(), 'input_file', 'a.md')
        with mock.patch.object(port_fields, 'copy_inputs', return_value=0), self.captureOnCommitCallbacks(execute=True):
            port_fields.store_port_inputs(self.card, 'context_document', [designate(name, self.owner, 'describer')])
        self.assertEqual([], list(port_fields.input_rows(own, 'context_document')))
        self._follow(self.card)
        self.assertEqual([name], [row.file.name for row in port_fields.input_rows(own, 'context_document')])
        self.assertIsNone(card_pipelines.added(own))
        # A file of the owner's connected folder is copied, or waits ; no other file of theirs is touched.
        from wama.common.utils import media_paths, queue_duplication
        own.refresh_from_db()
        first, second = own.input_file.name, self._file(self.card, 'input_file', 'far.txt')
        self.model.objects.filter(pk=self.card.pk).update(input_file=second)
        mine, copied = self._file(own, 'result_file', 'mine.txt'), []
        self.model.objects.filter(pk=own.pk).update(result_file=mine)

        def copy(source, app, person, *, field=None, **_kwargs):
            copied.append(field)
            return source, 'copied.txt'
        far = mock.patch.object(queue_duplication, '_not_in_media', lambda rel: rel in (second, name, mine))
        with far, mock.patch.object(media_paths, 'copy_into_app_input', side_effect=OSError('full')):
            self._follow(self.card)
        own.refresh_from_db()
        self.assertEqual(first, own.input_file.name)
        with far, mock.patch.object(media_paths, 'copy_into_app_input', copy):
            self._follow(self.card)
        own.refresh_from_db()
        self.assertEqual(('copied.txt', ['input_file']), (own.input_file.name, copied))

    def _versions(self, original, surface, *persons):
        """The version of `original` — a card of any app — of each person."""
        from wama.common.services.forks import take
        from wama.common.services.sharing import share_with_person
        for person in persons:
            share_with_person(self.owner, original, type(original), person, 'fork', surface=surface)
        return [take(person, original) for person in persons]

    def test_a_correction_finished_brings_its_lines_whatever_the_text(self):
        """« Finish » rewrites the lines and the state of the correction ; the text was already saved."""
        from wama.transcriber.models import Transcript
        original = Transcript.objects.create(user=self.owner, status='SUCCESS', text='one two')
        original.segments.create(text='one too', start_time=0, end_time=1)
        own, theirs = self._versions(original, 'transcriber', self.anna, self.bilal)
        self.assertEqual(['one too'], [line.text for line in own.segments.all()])
        theirs.segments.update(text='their words')
        original.segments.update(text='one two')
        self._follow(original)
        self.assertEqual((['one two'], ['their words']), tuple([line.text for line in card.segments.all()]
                                                               for card in (own, theirs)))
        Transcript.objects.filter(pk=original.pk).update(correction_status='done')
        self._follow(original)
        own.refresh_from_db()
        self.assertEqual('done', own.correction_status)

    def test_a_result_imported_at_the_original_comes_down(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from wama.common.services import fork_follow
        from wama.common.services.result_evaluation import attach_reference, attach_result, detach_reference
        from wama.transcriber.models import Transcript
        original = Transcript.objects.create(user=self.owner, status='PENDING')
        (own,) = self._versions(original, 'transcriber', self.anna)
        srt = b'1\n00:00:00,000 --> 00:00:01,000\nthe cat sleeps\n'
        with self.captureOnCommitCallbacks(execute=True):
            attach_result('transcriber', original, SimpleUploadedFile('other.srt', srt))
        own.refresh_from_db()
        self.assertEqual(('SUCCESS', 1), (own.status, own.segments.count()))
        self.assertIn('the cat sleeps', own.text)
        for write in (lambda: attach_reference('transcriber', [original], SimpleUploadedFile('ref.srt', srt)),
                      lambda: detach_reference('transcriber', [original])):
            with mock.patch.object(fork_follow, 'changed') as told:
                write()
            self.assertIn(original.pk, [call.args[0].pk for call in told.call_args_list])

    def test_a_typed_text_undone_follows_again_with_its_file(self):
        from wama.common.services import card_history
        from wama.common.utils.batch_views import columns_snapshot, settings_saved
        from wama.common.utils.port_fields import card_inputs, store_typed_content, typed_content_cache
        from wama.composer.models import ComposerGeneration
        cache = typed_content_cache(ComposerGeneration)
        original = ComposerGeneration.objects.create(user=self.owner, status='PENDING', **{cache: 'as born'})
        store_typed_content(original, 'as born')
        (own,) = self._versions(original, 'composer', self.anna)

        def write(user, card, text):
            card.refresh_from_db()
            before = columns_snapshot(card)
            setattr(card, cache, text)
            with self.captureOnCommitCallbacks(execute=True):
                card.save(update_fields=[cache])
                settings_saved(card, [cache], before=before, user=user, place='settings')

        def files(card):
            return [row['path'] if isinstance(row, dict) else row for row in card_inputs(card)]
        write(self.anna, own, 'her words')
        write(self.owner, original, 'his words')
        own.refresh_from_db(), original.refresh_from_db()
        self.assertEqual(('her words', 'his words'), (getattr(own, cache), getattr(original, cache)))
        with self.captureOnCommitCallbacks(execute=True):
            card_history.step(own, user=self.anna)
        own.refresh_from_db()
        self.assertEqual(('his words', files(original)), (getattr(own, cache), files(own)))

    def test_an_option_the_original_did_not_have_yet_can_be_theirs(self):
        """A generated app keeps its settings in one column : an option absent at birth is in no photo."""
        from wama.common.services import fork_follow
        own = self._born()
        got = fork_follow_link(own).received
        present = fork_follow._settings(self.card)
        with mock.patch.object(fork_follow, '_setting_names', return_value={'late'}), \
                mock.patch.object(fork_follow, '_settings', side_effect=lambda card: {
                    **present, 'late': 'hers' if card.pk == own.pk else 'default'}):
            self.assertEqual({'late'}, fork_follow._own(self.card, own, got)['settings'])

    def test_steps_added_to_the_original_come_down_and_theirs_stay(self):
        from wama.common.models import PipelineExtension
        from wama.common.services.process_runs import address
        own, theirs = self._born(), self._born(person=self.bilal)

        def lay(card, key):
            PipelineExtension.objects.update_or_create(**address(card), defaults={'body': {'nodes': [{'id': key}]}})

        def held(card):
            return [row.body['nodes'][0]['id'] for row in PipelineExtension.objects.filter(**address(card))]
        lay(theirs, 'mine'), lay(self.card, 'more')
        self._follow(self.card)
        self.assertEqual((['more'], ['mine']), (held(own), held(theirs)))
        self.assertIn('les étapes ajoutées', self._said(theirs))
        PipelineExtension.objects.filter(**address(self.card)).delete()
        self._follow(self.card)
        self.assertEqual(([], ['mine']), (held(own), held(theirs)))

    def test_the_origin_of_an_input_of_theirs_is_not_the_original_s(self):
        from wama.common.models import InputProvenance
        from wama.common.utils.media_paths import designate
        from wama.common.utils.port_fields import store_port_inputs
        own = self._born()
        store_port_inputs(own, 'context_document', [designate(
            self._file(self.model(), 'input_file', 'mine.md'), self.owner, 'describer')])
        at = {'app': 'describer', 'object_type': self.model.__name__, 'field': 'context_document'}
        InputProvenance.objects.filter(object_id=own.pk, **at).delete()
        InputProvenance.objects.update_or_create(object_id=self.card.pk, **at, defaults={
            'kind': 'app', 'ref': 'a/b.md', 'user': self.owner})
        self.model.objects.filter(pk=self.card.pk).update(input_file=self._file(self.card, 'input_file', 'second.txt'))
        self._follow(self.card)
        self.assertFalse(InputProvenance.objects.filter(object_id=own.pk, **at).exists())

    def test_a_file_that_changes_name_is_still_the_one_received(self):
        import os
        from wama.common.utils.file_references import repoint
        own, first = self._born(), self.card.input_file.name
        renamed = first.replace(os.path.basename(first), 'renamed.txt')
        os.rename(os.path.join(self.tmp, first), os.path.join(self.tmp, renamed))
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        with CaptureQueriesContext(connection) as asked:
            repoint(first, renamed)
        said = [query['sql'] for query in asked.captured_queries]
        locked = next(i for i, sql in enumerate(said) if 'lineagelink' in sql and 'FOR UPDATE' in sql)
        written = next(i for i, sql in enumerate(said) if sql.startswith('UPDATE "describer_description"'))
        self.assertLess(locked, written, 'the link is locked before the cards, as a descent does')
        second = self._file(self.card, 'input_file', 'second.txt')
        self.model.objects.filter(pk=self.card.pk).update(input_file=second)
        self._follow(self.card)
        own.refresh_from_db()
        self.assertEqual(second, own.input_file.name)

    def test_a_curve_comes_down_with_its_history_and_theirs_stays(self):
        from wama.common.models import SettingTrack
        from wama.common.services import card_history
        from wama.common.services.process_runs import address
        own, theirs = self._born(), self._born(person=self.bilal)

        def lay(card, value):
            SettingTrack.objects.update_or_create(**address(card), name='max_length', defaults={
                'keys': [{'time': 0, 'value': value}], 'history': {}})
            card_history.record(card, 'setting:max_length', {'keys': [{'time': 0, 'value': value}]}, user=card.user)
        lay(theirs, 5)
        lay(self.card, 9)
        self._follow(self.card)
        held = {card.pk: SettingTrack.objects.get(**address(card), name='max_length').keys[0]['value']
                for card in (own, theirs)}
        self.assertEqual({own.pk: 9, theirs.pk: 5}, held)
        (row,) = card_history._rows(own).filter(target='setting:max_length')
        self.assertEqual((card_history.ORIGINAL, self.owner.pk, 'frozen'), (row.place, row.user_id, str(row.state).lower()))
        SettingTrack.objects.filter(**address(self.card)).delete()
        self._follow(self.card)
        self.assertEqual({theirs.pk}, {int(pk) for pk in SettingTrack.objects.filter(
            app='describer').values_list('object_id', flat=True)})

    def test_withdrawn_it_stands_alone_and_given_back_it_catches_up(self):
        from wama.common.models import ObjectGrant
        (_o, _v), (name, values) = self._names()
        own, old = self._born(), getattr(self.card, name)
        new = next(v for v in values if v != old)
        ObjectGrant.objects.filter(beneficiary=self.anna).delete()
        self._by(self.owner, self.card, **{name: new})
        own.refresh_from_db()
        self.assertEqual(old, getattr(own, name))
        self.assertIn('ne suit plus', self._said(own))
        with self.captureOnCommitCallbacks(execute=True):
            self._share(self.card, self.anna)
        own.refresh_from_db()
        self.assertEqual(new, getattr(own, name))
        # Asked for and accepted, or given by a binder : the same.
        from wama.common.services.access_requests import answer, request_access

        def asked():
            self._share(self.card, self.anna, 'read')
            answer(self.owner, request_access(self.anna, self.card, 'fork', surface='describer'), True)
        for give in (asked, lambda: self._share_binder(self._binder(self.owner, ('element', self.card)), self.anna, 'fork')):
            with self.subTest(give=give.__name__):
                ObjectGrant.objects.filter(beneficiary=self.anna).delete()
                own.refresh_from_db()
                new = next(v for v in values if v != getattr(own, name))
                self.card.refresh_from_db()
                self._by(self.owner, self.card, **{name: new})
                with self.captureOnCommitCallbacks(execute=True):
                    give()
                own.refresh_from_db()
                self.assertEqual(new, getattr(own, name))
        # Given to somebody else, it is no longer the version of who made it.
        self.model.objects.filter(pk=own.pk).update(user=self.bilal)
        self.card.refresh_from_db()
        self._by(self.owner, self.card, **{name: next(v for v in values if v != new)})
        own.refresh_from_db()
        self.assertEqual(new, getattr(own, name))
        self.card.delete()
        own.refresh_from_db()
        self.assertEqual((new, 'a finished description'), (getattr(own, name), own.result_text))

    def test_a_version_of_a_version_follows_and_nothing_goes_up(self):
        from wama.common.services.forks import take
        from wama.common.services.sharing import share_with_person
        (_o, _v), (name, values) = self._names()
        own, old = self._born(), getattr(self.card, name)
        share_with_person(self.anna, own, self.model, self.bilal, 'fork', surface='describer')
        below = take(self.bilal, own)
        new = next(v for v in values if v != old)
        self._by(self.bilal, below, **{name: new})
        self.card.refresh_from_db(), own.refresh_from_db()
        self.assertEqual((old, old), (getattr(self.card, name), getattr(own, name)))
        (other, others), _two = self._names()
        changed = next(v for v in others if v != getattr(self.card, other))
        self._by(self.owner, self.card, **{other: changed})
        second = self._file(self.card, 'input_file', 'second.txt')
        self.model.objects.filter(pk=self.card.pk).update(input_file=second)
        self._follow(self.card)
        below.refresh_from_db()
        self.assertEqual((changed, new, second), (getattr(below, other), getattr(below, name), below.input_file.name))

    def test_what_describes_the_file_comes_with_it_and_a_name_they_gave_stays(self):
        own, theirs = self._born(), self._born(person=self.bilal)
        self.model.objects.filter(pk=theirs.pk).update(filename='renamed by them')
        second = self._file(self.card, 'input_file', 'second.txt')
        self.model.objects.filter(pk=self.card.pk).update(input_file=second, filename='second.txt', visibility='public')
        self._follow(self.card)
        own.refresh_from_db(), theirs.refresh_from_db()
        self.assertEqual(('second.txt', 'renamed by them'), (own.filename, theirs.filename))
        self.assertEqual('private', own.visibility, 'a public original makes nobody else\'s card public')

    def test_a_hand_correction_follows_and_theirs_makes_the_result_theirs(self):
        from wama.anonymizer.models import Media
        from wama.common.services.forks import take
        from wama.common.services.sharing import share_with_person
        original = Media.objects.create(user=self.owner, status='SUCCESS')
        owns = []
        for person in (self.anna, self.bilal):
            share_with_person(self.owner, original, Media, person, 'fork', surface='anonymizer')
            owns.append(take(person, original))
        mine = {'removed': [{'i': 0, 'box': [1.0, 1.0, 2.0, 2.0]}]}
        added = {'added': [{'i': 0, 'box': [3.0, 3.0, 4.0, 4.0], 'label': 'face'}]}
        Media.objects.filter(pk=owns[1].pk).update(detection_corrections=mine)
        Media.objects.filter(pk=original.pk).update(detection_corrections=added)
        original.refresh_from_db()
        self._follow(original)
        for card in owns:
            card.refresh_from_db()
        self.assertEqual([added, mine], [card.detection_corrections for card in owns])

    def test_the_files_of_a_result_follow_and_the_replaced_one_goes(self):
        import os
        from wama.common.models import Notification, ReleasedFile
        from wama.common.services import fork_follow
        from wama.common.services.forks import take
        from wama.common.services.sharing import share_with_person
        from wama.common.utils.queue_duplication import set_aside_shared
        from wama.imager.models import ImageGeneration

        def drawn(name):
            rel = f'users/{self.owner.pk}/imager/output/image/{name}'
            os.makedirs(os.path.dirname(os.path.join(self.tmp, rel)), exist_ok=True)
            with open(os.path.join(self.tmp, rel), 'w') as out:
                out.write(name)
            return rel
        original = ImageGeneration.objects.create(user=self.owner, prompt='x', status='SUCCESS',
                                                  generated_images=[drawn('x.png')])
        share_with_person(self.owner, original, ImageGeneration, self.anna, 'fork', surface='imager')
        own = take(self.anna, original)
        set_aside_shared(original, ['generated_images'])            # what the skeleton does before a run rewrites
        own.refresh_from_db()
        (aside,) = own.generated_images
        self.assertIn('/revisions/', aside)
        fork_follow.changed(original)
        self.assertFalse(fork_follow._own(original, own, fork_follow_link(own).received)['result'],
                         'set aside by the original : not a change of theirs')
        second = drawn('x.png')
        ImageGeneration.objects.filter(pk=original.pk).update(generated_images=[second], prompt='y')
        original.refresh_from_db()
        ReleasedFile.objects.all().delete(), Notification.objects.all().delete()
        from wama.common.services import revisions
        revisions.record_revision('imager', original, user=self.owner, settings={})
        self._follow(original)
        own.refresh_from_db()
        self.assertEqual(([second], 'y'), (own.generated_images, own.prompt))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, aside)), 'nothing points at it any more')
        self.assertEqual((0, 0), (ReleasedFile.objects.count(), Notification.objects.count()), 'and nobody is told')
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, second)))

    def test_what_follows_never_takes_the_place_of_the_versions_they_kept(self):
        from wama.common.models import ItemRevision
        from wama.common.services import revisions
        own = self._born()
        revisions.record_revision('describer', own, user=self.anna, settings={})
        self.model.objects.filter(pk=own.pk).update(versions_enabled=True)
        from wama.common.services import fork_follow
        from wama.common.services.forks import _links
        own.refresh_from_db()
        _links(self.model, [own.pk], side='derived').update(received=None)
        fork_follow.photograph(self.card, own)
        self._finish(self.card, 'second', self.owner)
        own.refresh_from_db()
        self.assertEqual('second', own.result_text)
        self.assertEqual([], [row.number for row in ItemRevision.objects.filter(app='describer', object_id=own.pk)
                              if row.kept])

    def test_the_marks_laid_on_a_file_follow_it_and_theirs_make_it_theirs(self):
        from wama.common.utils.media_marks import card_uses
        from wama.common.utils.port_fields import port_edits, store_port_edits
        self._file(self.card, 'input_file', 'in.wav')
        self.card.save()
        own, theirs = self._born(), self._born(person=self.bilal)
        (use,) = [found for found in card_uses(self.card) if found['port']]
        port = use['port']
        store_port_edits(theirs, port, 'segments', [{'gesture': 'cut', 'at': 1}])
        with self.captureOnCommitCallbacks(execute=True):
            store_port_edits(self.card, port, 'segments', [{'gesture': 'cut', 'at': 7}])
        self.assertEqual(([{'gesture': 'cut', 'at': 7}], [{'gesture': 'cut', 'at': 1}]),
                         tuple(port_edits(card, port, 0)['segments'] for card in (own, theirs)))
        first, second = self.card.input_file.name, self._file(self.card, 'input_file', 'second.wav')
        self.model.objects.filter(pk=self.card.pk).update(input_file=second)
        self._follow(self.card)
        own.refresh_from_db(), theirs.refresh_from_db()
        self.assertEqual((second, first), (own.input_file.name, theirs.input_file.name))

    def test_a_cut_of_the_original_never_lands_on_another_file(self):
        from wama.common.services import fork_follow, fork_review
        from wama.common.utils.media_marks import card_uses
        from wama.common.utils.port_fields import port_edits, store_port_edits
        first = self._file(self.card, 'input_file', 'in.wav')
        self.card.save()
        own = self._born()
        (use,) = [found for found in card_uses(self.card) if found['port']]
        hers = self._file(self.model(), 'input_file', 'hers.wav')
        self.model.objects.filter(pk=own.pk).update(input_file=hers)
        with self.captureOnCommitCallbacks(execute=True):
            store_port_edits(self.card, use['port'], 'segments', [{'gesture': 'cut', 'at': 7}])
        own.refresh_from_db()
        self.assertEqual((hers, {}), (own.input_file.name, port_edits(own, use['port'], 0)))
        link = fork_follow_link(own)
        self.assertIn('vos coupes et vos marques', fork_review._kept_first(
            self.card, fork_review._hers(self.card, own, link))[1], 'taking her file leaves the cuts of the owner behind')
        # Back to the file of the original : the cut that waited comes with it.
        self.model.objects.filter(pk=own.pk).update(input_file=first)
        fork_follow.catch_up(link.pk)
        own.refresh_from_db()
        self.assertEqual([{'gesture': 'cut', 'at': 7}], port_edits(own, use['port'], 0).get('segments'))

    def test_an_option_left_at_its_default_is_no_choice_of_theirs(self):
        """A generated app keeps its settings as options : one the original never had stands for its default, before and
        after the original sets it ; one emptied on purpose is laid as such."""
        from wama.common.services import fork_follow, setting_changes
        own = self._born()
        got, options = fork_follow_link(own).received, {self.card.pk: {}, own.pk: {'depth': 3}}
        real, names, schema = fork_follow._settings, fork_follow._setting_names, setting_changes._schema
        with mock.patch.object(fork_follow, '_settings', side_effect=lambda c: {**real(c), **options[c.pk]}), \
                mock.patch.object(fork_follow, '_setting_names', side_effect=lambda c: names(c) | set(options[c.pk])), \
                mock.patch.object(setting_changes, '_schema', side_effect=lambda c: {**schema(c), 'depth': {'default': 3}}):
            theirs = lambda: 'depth' in fork_follow._own(self.card, own, got)['settings']  # noqa: E731
            self.assertFalse(theirs())
            options[self.card.pk] = {'depth': 5}
            self.assertFalse(theirs(), 'the default sent along with another setting')
            options[own.pk] = {'depth': 7}
            self.assertTrue(theirs())
            options.update({self.card.pk: {}, own.pk: {'depth': None}})
            self.assertTrue(theirs())
            with mock.patch.object(self.model, 'save'), mock.patch('wama.common.utils.batch_views.settings_saved'):
                self.assertEqual(['depth'], fork_follow._descend_settings(own, self.card, {'settings': set()}, place='x'))

    def test_files_attached_to_a_port_of_the_table_follow(self):
        from wama.common.utils.media_paths import designate
        from wama.common.utils.port_fields import input_rows, store_port_inputs
        own = self._born()
        names = [self._file(self.model(), 'input_file', name) for name in ('a.md', 'b.md')]
        with self.captureOnCommitCallbacks(execute=True):
            store_port_inputs(self.card, 'context_document',
                              [designate(name, self.owner, 'describer') for name in names])
        self.assertEqual(names, [row.file.name for row in input_rows(own, 'context_document')])
        self.assertEqual({self.anna.pk}, {row.user_id for row in input_rows(own, 'context_document')})
        store_port_inputs(own, 'context_document', [])                       # theirs from now on : none
        with self.captureOnCommitCallbacks(execute=True):
            store_port_inputs(self.card, 'context_document', [designate(names[0], self.owner, 'describer')])
        self.assertEqual([], list(input_rows(own, 'context_document')))

    # ── Looking at the versions of the others, comparing, taking one back (`services/fork_review.py`) ────

    def _get(self, user, name, card, query=''):
        from django.urls import reverse
        self.client.force_login(user)
        return self.client.get(reverse(name, args=['describer'] * name.startswith('common:') + [card.pk]) + query)

    def _output(self, version):
        """A result file of that person, in their own folder."""
        import os
        rel = f'users/{version.user_id}/describer/output/mine.txt'
        os.makedirs(os.path.dirname(os.path.join(self.tmp, rel)), exist_ok=True)
        with open(os.path.join(self.tmp, rel), 'w') as out:
            out.write('x')
        self.model.objects.filter(pk=version.pk).update(result_file=rel)
        return rel

    def _people(self, user, card):
        answer = self._get(user, 'common:unified_detail', card)
        self.assertEqual(200, answer.status_code)
        return {row['pk']: row for row in (answer.json().get('versions') or {}).get('people', [])}

    def test_who_works_on_a_card_reads_the_versions_of_the_others_and_nobody_else(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.access_requests import revoke
        anna, bilal = self._born(), self._born(person=self.bilal)
        reader = User.objects.create_user('fork_reader', password='x')
        reader.groups.add(*self.anna.groups.all())
        self._share(self.card, reader, 'read')
        reads = lambda user, card: [self._get(user, f'common:{route}', card).status_code  # noqa: E731
                                    for route in ('unified_preview', 'unified_detail')]
        for user, card, code in ((self.owner, anna, 200), (self.bilal, anna, 200), (self.anna, bilal, 200),
                                 (reader, self.card, 200), (reader, anna, 403)):
            with self.subTest(user=user.username, card=card.pk):
                self.assertEqual([code, code], reads(user, card))
        self.assertEqual([200, 404], [self._get(user, 'describer:download', anna).status_code for user in (self.owner, reader)])
        self.assertEqual([{anna.pk, bilal.pk}, {self.card.pk, bilal.pk}, {self.card.pk, anna.pk}, set()], [
            set(self._people(user, card)) for user, card in (
                (self.owner, self.card), (self.anna, anna), (self.bilal, bilal), (reader, self.card))])
        self.assertEqual(['L\'originale de fork_owner', 'Version de fork_bilal'],
                         [row['label'] for row in self._people(self.anna, anna).values()])
        # Read, and nothing else : in no queue, never changed, never doubled into another version.
        self.assertNotIn(anna.pk, self._shown(self.owner) | self._shown(self.bilal))
        self._change(self.bilal, anna, status=404)
        self._change(self.owner, anna, status=404)
        # The share withdrawn closes both ways.
        revoke(self.owner, ObjectGrant.objects.get(beneficiary=self.anna, object_id=self.card.pk))
        self.assertEqual([[403, 403]] * 3, [reads(self.owner, anna), reads(self.bilal, anna), reads(self.anna, bilal)])
        self.assertEqual([{bilal.pk}, set()], [set(self._people(self.owner, self.card)), set(self._people(self.anna, anna))])

    def test_a_file_of_a_version_opens_to_who_may_read_the_version(self):
        from wama.common.utils.media_paths import readable_by
        own = self._born()
        mine = self._output(own)
        self._share(self.card, self.bilal, 'read')
        self.assertEqual([True, False], [readable_by(mine, user) for user in (self.owner, self.bilal)])
        self._share(self.card, self.bilal)
        self.assertTrue(readable_by(mine, self.bilal))

    def test_two_cards_are_compared_as_they_are_set_and_only_around_one_original(self):
        own = self._born()
        _one, (name, values) = self._names()
        for card, user in ((self.card, self.owner), (own, self.anna)):    # their last run knew nothing of what is set after it
            self._finish(card, 'a finished description', user)
        self._by(self.anna, own, **{name: next(v for v in values if v != getattr(self.card, name))})
        for user, card, other in ((self.owner, self.card, own), (self.anna, own, self.card)):
            seen = self._get(user, 'common:api_card_versions_compare', card, f'?with={other.pk}').json()
            self.assertEqual([f'card-{self.card.pk}', f'card-{own.pk}'], [seen[s]['number'] for s in ('first', 'second')])
            self.assertEqual((1, True), (len(seen['changes']), seen['same']), seen['changes'])
        self.assertEqual(404, self._get(self.owner, 'common:api_card_versions_compare', self.card,
                                        f'?with={self.cards[1].pk}').status_code)
        self.assertEqual(403, self._get(self.bilal, 'common:api_card_versions_compare', self.card,
                                        f'?with={own.pk}').status_code)

    def _take(self, user, original, version, **fields):
        from django.urls import reverse
        self.client.force_login(user)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(reverse('common:api_card_version_take', args=['describer', original.pk]),
                                    {'version': version.pk, **fields})

    def test_the_owner_takes_a_version_back_and_the_others_follow(self):
        from wama.common.models import Notification
        from wama.common.services import card_history, revisions
        anna, bilal = self._born(), self._born(person=self.bilal)
        _one, (name, values) = self._names()
        old, new = getattr(self.card, name), next(v for v in values if v != getattr(self.card, name))
        self._by(self.anna, anna, **{name: new})
        self._finish(anna, 'by anna', self.anna)
        mine = self._output(anna)
        self.assertEqual([404, 404], [self._take(user, self.card, anna).status_code for user in (self.anna, self.bilal)])
        self.assertEqual(200, self._take(self.owner, self.card, anna, keep_present='true').status_code)
        for card in (self.card, anna, bilal):
            card.refresh_from_db()
        self.assertEqual([(new, 'by anna')] * 3, [(getattr(c, name), c.result_text) for c in (self.card, anna, bilal)])
        self.assertTrue(self.card.result_file.name.startswith(f'users/{self.owner.pk}/'), self.card.result_file.name)
        self.assertEqual(mine, anna.result_file.name)
        self.assertEqual(['a finished description'], [
            revisions.item_at('describer', self.card, row['number']).result_text
            for row in revisions.version_rows('describer', self.card) if not row['current']])
        self.assertNotIn('sauf', self._said(anna), 'nothing of hers is left apart')
        self.assertEqual(['by anna'], [revisions.item_at('describer', anna, row['number']).result_text
                                       for row in revisions.version_rows('describer', anna)], 'and hers is kept at her place')
        self.assertTrue(Notification.objects.filter(recipient=self.anna, title__contains='a repris votre version').exists())
        # A gesture of the owner, which they undo ; and a second time there is nothing to take, nor offered.
        self.assertEqual({'settings': {'undo': 1, 'redo': 0}}, card_history.counts(self.card))
        said = Notification.objects.count()
        self.assertEqual({anna.pk: '', bilal.pk: ''}, {pk: row['take'] for pk, row in self._people(self.owner, self.card).items()})
        self.assertEqual(409, self._take(self.owner, self.card, anna).status_code)
        self.assertEqual(said, Notification.objects.count())
        with self.captureOnCommitCallbacks(execute=True):
            card_history.step(self.card, user=self.owner)
        self.card.refresh_from_db()
        self.assertEqual(old, getattr(self.card, name))

    def test_the_next_result_of_the_original_never_erases_the_work_that_was_taken(self):
        import os
        from wama.common.services import revisions
        own, other = self._born(), self._born(person=self.bilal)
        self._finish(own, 'by anna', self.anna)
        mine = self._output(own)
        self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        other.refresh_from_db()
        self.assertEqual('by anna', other.result_text, 'a result alone reaches the others too')
        self._finish(self.card, 'the next one', self.owner)
        own.refresh_from_db()
        self.assertEqual('the next one', own.result_text)
        self.assertTrue(os.path.isfile(os.path.join(self.tmp, mine)))
        (kept,) = [row for row in revisions.version_rows('describer', own) if not row['current']]
        shown = revisions.item_at('describer', own, kept['number'])
        self.assertEqual(('by anna', mine), (shown.result_text, shown.result_file.name))

    def test_taken_again_only_what_changed_since_goes_and_a_failed_run_is_not_offered(self):
        own = self._born()
        (name, values), _two = self._names()
        self._finish(own, 'by anna', self.anna)
        self.model.objects.filter(pk=own.pk).update(input_file=self._output(own))      # an input of theirs, and a result
        self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        self.card.refresh_from_db(), own.refresh_from_db()
        self.assertIn(f'users/{self.owner.pk}/', self.card.input_file.name)
        first = (self.card.result_file.name, self.card.input_file.name)
        new = next(v for v in values if v != getattr(self.card, name))
        self._by(self.anna, own, **{name: new})
        self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        self.card.refresh_from_db()
        self.assertEqual((new, *first), (getattr(self.card, name), self.card.result_file.name, self.card.input_file.name))
        self._finish(own, 'half', self.anna)
        self.model.objects.filter(pk=own.pk).update(status='FAILURE')
        self.assertEqual('', self._people(self.owner, self.card)[own.pk]['take'])
        self.assertEqual(409, self._take(self.owner, self.card, own).status_code)

    def test_what_no_version_keeps_is_said_before_taking(self):
        own = self._born()
        self.assertEqual((False, []), tuple(self._people(self.owner, self.card)[own.pk][k] for k in ('keeps', 'unkept')))
        other = self._born(person=self.bilal)
        self.model.objects.filter(pk=own.pk).update(input_file=self._output(own), result_file='')
        row = self._people(self.owner, self.card)[own.pk]
        self.assertEqual((True, ["votre fichier d'entrée"]), (row['keeps'], row['unkept']))
        self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        self.card.refresh_from_db(), other.refresh_from_db()
        self.assertIn('/mine', self.card.input_file.name)
        self.assertEqual(self.card.input_file.name, other.input_file.name, 'an input alone reaches the others too')

    def test_a_version_is_not_taken_while_either_card_runs_nor_by_halves(self):
        own = self._born()
        (name, values), _two = self._names()
        old = getattr(self.card, name)
        self._by(self.anna, own, **{name: next(v for v in values if v != old)})
        for card in (self.card, own):
            self.model.objects.filter(pk=card.pk).update(status='RUNNING')
            self.assertEqual(409, self._take(self.owner, self.card, own).status_code)
            self.model.objects.filter(pk=card.pk).update(status='SUCCESS')
        first = self.card.input_file.name
        self.model.objects.filter(pk=own.pk).update(input_file=f'users/{self.anna.pk}/describer/input/gone.txt')
        self.assertEqual(409, self._take(self.owner, self.card, own).status_code)
        self.card.refresh_from_db()
        self.assertEqual((old, first), (getattr(self.card, name), self.card.input_file.name))

    def test_settings_taken_without_a_result_leave_the_result_of_the_original(self):
        own = self._born()
        (name, values), _two = self._names()
        new = next(v for v in values if v != getattr(self.card, name))
        self._by(self.anna, own, **{name: new})
        self.model.objects.filter(pk=own.pk).update(status='FAILURE', result_text='')
        self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        self.card.refresh_from_db(), own.refresh_from_db()
        self.assertEqual((new, 'a finished description', 'SUCCESS'),
                         (getattr(self.card, name), self.card.result_text, self.card.status))
        self.assertEqual('FAILURE', own.status, 'what was not taken stays as it was')

    def test_what_did_not_come_down_yet_is_not_said_received_by_a_take_back(self):
        """A change of the original still waiting (its task has not run, its folder is cut) stays to come : noted as received,
        the old value would pass for a choice of the person, and the next take-back would undo the owner's change."""
        from wama.common.services import fork_follow, fork_review
        own = self._born()
        (name, values), (other, others) = self._names()
        new = next(v for v in values if v != getattr(self.card, name))
        changed = next(v for v in others if v != getattr(self.card, other))
        self._by(self.anna, own, **{name: new})
        with mock.patch.object(fork_follow, '_caught_up'):
            self._by(self.owner, self.card, **{other: changed})
            self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        link = fork_follow_link(own)
        self.assertEqual(set(), fork_review._hers(self.card, own, link)['settings'])
        fork_follow.catch_up(link.pk)
        self.card.refresh_from_db(), own.refresh_from_db()
        self.assertEqual([(new, changed)] * 2, [(getattr(c, name), getattr(c, other)) for c in (self.card, own)])

    def test_a_take_back_first_brings_down_what_was_late(self):
        from wama.common.services import fork_follow
        own = self._born()
        (name, values), (other, others) = self._names()
        self._by(self.anna, own, **{name: next(v for v in values if v != getattr(self.card, name))})
        changed = next(v for v in others if v != getattr(self.card, other))
        with mock.patch.object(fork_follow, '_caught_up'):
            self._by(self.owner, self.card, **{other: changed})
        self.model.objects.filter(pk=own.pk).update(status='SUCCESS')
        with mock.patch.object(fork_follow, 'changed'):
            self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        own.refresh_from_db()
        self.assertEqual(changed, getattr(own, other))

    def test_a_take_back_that_fails_or_is_not_hers_erases_no_kept_version(self):
        """The limit of versions of an account erases files : never before the gesture is recorded, and never the versions of
        the person because someone else took theirs back."""
        import os
        from wama.common.services import fork_review, revisions
        own = self._born()
        files = {}
        for card, who in ((self.card, self.owner), (own, self.anna)):
            self._finish(card, f'first of {who.username}', who)
            files[card.pk] = os.path.join(self.tmp, self._output(card))
            card.refresh_from_db()
            revisions.keep_version('describer', card, user=who)
            second = files[card.pk].replace('mine.txt', 'second.txt')
            with open(second, 'w') as out:
                out.write('y')
            self.model.objects.filter(pk=card.pk).update(result_file=os.path.relpath(second, self.tmp))
            self._finish(card, f'second of {who.username}', who)
        with mock.patch.object(revisions, 'kept_versions_limit', return_value=1):
            with mock.patch.object(fork_review, '_laid', side_effect=OSError('disk full')):
                self.assertEqual(409, self._take(self.owner, self.card, own, keep_present='true').status_code)
            self.assertEqual([True, True], [os.path.isfile(path) for path in files.values()])
            self.assertEqual(200, self._take(self.owner, self.card, own, keep_present='true').status_code)
            self._finish(self.card, 'one more of the owner', self.owner)        # it comes down to her : no gesture of hers either
            own.refresh_from_db()
            self.assertEqual('one more of the owner', own.result_text)
        self.assertEqual({self.card.pk: False, own.pk: True}, {pk: os.path.isfile(path) for pk, path in files.items()},
                         'the limit of the owner applies to the owner, once done')

    def test_a_setting_taken_leaves_the_facts_of_the_file_of_the_original(self):
        from wama.common.services import fork_follow
        own = self._born()
        (name, values), _two = self._names()
        self._by(self.anna, own, **{name: next(v for v in values if v != getattr(self.card, name))})
        with mock.patch.object(fork_follow, '_descend_facts', wraps=fork_follow._descend_facts) as facts:
            self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
            self.assertFalse([call for call in facts.call_args_list if call.args[0].pk == own.pk])
            self._finish(own, 'by anna', self.anna)
            self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
            self.assertTrue([call for call in facts.call_args_list if call.args[0].pk == own.pk])

    def test_a_result_whose_file_is_gone_is_not_taken(self):
        import os
        own = self._born()
        self._finish(own, 'by anna', self.anna)
        os.remove(os.path.join(self.tmp, self._output(own)))
        self.assertEqual(409, self._take(self.owner, self.card, own, keep_present='true').status_code)
        self.card.refresh_from_db()
        self.assertEqual('a finished description', self.card.result_text)

    def test_what_a_version_does_not_keep_whole_stays_to_the_person_and_is_not_offered_again(self):
        from wama.common.models import Notification
        from wama.common.services import fork_review
        own = self._born()
        self._finish(own, 'by anna', self.anna)
        self._output(own)           # copied home under another name : the names alone would call it different for ever
        with mock.patch.object(fork_review, '_whole', return_value=False):
            self.assertEqual(200, self._take(self.owner, self.card, own).status_code)
        self.assertEqual('', self._people(self.owner, self.card)[own.pk]['take'])
        self.assertIn('reste le vôtre', Notification.objects.filter(recipient=self.anna).order_by('-pk').first().body)
        self._finish(self.card, 'the next one', self.owner)
        own.refresh_from_db()
        self.assertEqual('by anna', own.result_text)
        self.assertTrue(self._people(self.owner, self.card)[own.pk]['take'], 'the original changed : it is offered again')

    def test_the_columns_no_version_keeps_are_seen(self):
        from django.apps import apps
        from wama.common.services import fork_review
        from wama.common.tests.tests_item_settings_contract import _instance
        media = _instance(apps.get_model('anonymizer', 'Media'), self.owner)
        self.assertTrue(fork_review._whole('anonymizer', media))
        media.detection_corrections = {'1': ['by hand']}
        self.assertFalse(fork_review._whole('anonymizer', media))

    def test_in_every_app_a_version_is_read_compared_and_taken_back(self):
        """The contract, for all the apps : what a person set in their version becomes the original's, where the original
        had something else ; and nothing of the card's own place (its batch, its owner) goes with it."""
        from wama.common.services import fork_review
        from wama.common.tests.tests_item_settings_contract import _instance, _surfaces, _writable_fields
        from wama.common.utils.batch_views import columns_snapshot, settings_saved
        from wama.common.utils.scoping import can_view
        seen = 0
        for app, model, schema in _surfaces():
            fields = _writable_fields(model, schema)
            if not fields or not hasattr(model, 'user'):
                continue
            name, values = fields[0]
            with self.subTest(app=app, setting=name):
                original = _instance(model, self.owner)
                (own,) = self._versions(original, app, self.anna)
                self.assertTrue(can_view(own, self.owner))
                self.assertFalse(can_view(own, self.bilal))
                if hasattr(own, 'batch_row_index'):
                    model._base_manager.filter(pk=own.pk).update(batch_row_index=7)
                before = columns_snapshot(own)
                setattr(own, name, next(v for v in values if v != getattr(original, name)))
                own.save(update_fields=[name])
                settings_saved(own, [name], before=before, user=self.anna)
                self.assertEqual([own.pk, original.pk], [c.pk for c, _l in fork_review.facing(self.owner, own, original)][::-1])
                fork_review.take_back(self.owner, original, own.pk)
                fresh = model._base_manager.get(pk=original.pk)
                self.assertEqual(getattr(own, name), getattr(fresh, name))
                place = lambda card: [getattr(card, name, None) for name in ('batch_id', 'batch_row_index')]  # noqa: E731
                self.assertEqual((self.owner.pk, place(original)), (fresh.user_id, place(fresh)))
                self.assertEqual('', next(row['take'] for row in fork_review.rows(app, fresh, self.owner)))
                seen += 1
        self.assertGreaterEqual(seen, 9)

    def test_the_assistant_lists_compares_and_takes_the_versions_of_the_others(self):
        from wama.tool_api import execute_tool
        own = self._born()
        (name, values), _two = self._names()
        new = next(v for v in values if v != getattr(self.card, name))
        self._by(self.anna, own, **{name: new})
        at = {'app': 'describer', 'pk': self.card.pk}
        (row,) = execute_tool('list_item_versions', at, self.owner)['people']
        self.assertEqual((own.pk, True), (row['id'], row['can_take']))
        self.assertEqual([False], [r['can_take'] for r in execute_tool(
            'list_item_versions', {**at, 'pk': own.pk}, self.anna)['people']])
        self.assertEqual(1, len(execute_tool('compare_item_versions', {**at, 'other': own.pk}, self.owner)['changes']))
        self.assertNotIn('error', execute_tool('get_item_detail', {**at, 'pk': own.pk}, self.owner))
        self.assertIn('error', execute_tool('get_item_detail', {**at, 'pk': own.pk}, self.bilal))
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(own.pk, execute_tool('take_person_version', {**at, 'version_id': own.pk}, self.owner)['taken'])
        self.card.refresh_from_db()
        self.assertEqual(new, getattr(self.card, name))

    def test_only_the_first_version_follows_while_the_owner_waits(self):
        from wama.common import tasks
        from wama.common.services import fork_follow
        people = [self._born(), self._born(person=self.bilal)]
        links = [fork_follow_link(own).pk for own in people]
        with mock.patch.object(fork_follow, '_caught_up') as here, \
                mock.patch.object(tasks.follow_original_task, 'delay') as sent:
            self._follow(self.card)
            self.assertEqual(([mock.call(links[0])], [mock.call(links[1:])]), (here.call_args_list, sent.call_args_list))
            here.reset_mock()
            sent.side_effect = OSError('no broker')
            self._follow(self.card)
            self.assertEqual([mock.call(link) for link in links], here.call_args_list, 'none is forgotten')
            here.reset_mock()
            tasks.follow_original_task(links[1:])
            self.assertEqual([mock.call(links[1])], here.call_args_list)

    def test_an_open_page_learns_which_of_its_cards_moved(self):
        from django.core.cache import cache
        from django.urls import reverse
        cache.clear()
        own = self._born()

        def asked(user, since=None):
            self.client.force_login(user)
            return self.client.get(reverse('common:api_notifications_recent'),
                                   {} if since is None else {'moved': since}).json()['moved']
        opened = asked(self.anna)
        self.assertEqual([], opened['cards'])
        self._by(self.owner, self.card)
        there = [{'surface': 'describer', 'pk': own.pk}]
        self.assertEqual((there, []), (asked(self.anna, opened['at'])['cards'], asked(self.owner, opened['at'])['cards']))
        self.assertEqual([], asked(self.anna, opened['at'] + 3600)['cards'])
        # The first call of a page : since it was asked for, what came down while it loaded counts too.
        first = lambda age: self.client.get(reverse('common:api_notifications_recent'), {'age': age}).json()['moved']  # noqa: E731
        self.assertEqual((there, []), (first(30)['cards'], first(-30)['cards']))
        # What they change themselves is no news to them.
        cache.clear()
        self._by(self.anna, own)
        self.assertEqual([], asked(self.anna, opened['at'])['cards'])

    def test_every_way_of_writing_a_card_tells_its_versions(self):
        from django.urls import reverse
        from wama.common import surface_views, surfaces
        from wama.common.services import card_pipelines, fork_follow, revisions, setting_tracks
        from wama.common.utils import item_views
        from wama.common.utils.media_marks import card_uses
        from wama.common.utils.media_paths import designate
        from wama.common.utils.port_fields import store_port_edits, store_port_inputs
        card = self.card
        self._file(card, 'input_file', 'in.wav')
        card.save()
        port = next(use['port'] for use in card_uses(card) if use['port'])
        page = next(found for found in surfaces.surfaces_of('describer') if 'result_text' in found.fields)
        (name, values), _two = self._names()

        def start():
            self.model.objects.filter(pk=card.pk).update(status='PENDING')
            card.refresh_from_db()
            with mock.patch('wama.common.utils.item_views._launch', return_value=mock.Mock(id='t')):
                item_views.start_queue(item_views.declaration_for(self.model), self.owner,
                                       apply_settings=lambda item, laid: [setattr(item, k, v) for k, v in laid.items()],
                                       settings={name: next(v for v in values if v != getattr(card, name))})

        def route():
            self.client.force_login(self.owner)
            self.client.post(reverse('describer:update_settings', args=[card.pk]), self._another(card))
        ways = {
            'a settings route': route,
            'a page of edition': lambda: surface_views.write_edited(page, card, 'result_text', 'by hand', self.owner),
            'a correction kept as a record': lambda: revisions.record_revision(
                'describer', card, user=self.owner, settings={}, origin='manual'),
            'a curve': lambda: setting_tracks._save(card, 'max_length', [{'time': 0, 'value': 500}]),
            'a curve taken away': lambda: setting_tracks._save(card, 'max_length', []),
            'the curves of a version taken back': lambda: setting_tracks.restore(card, {}),
            'an input': lambda: store_port_inputs(card, port, [designate(card.input_file.name, self.owner, 'describer')]),
            'attached files': lambda: store_port_inputs(card, 'context_document', []),
            'marks': lambda: store_port_edits(card, port, 'segments', [{'gesture': 'cut', 'at': 1}]),
            'the queue launched with settings': start,
            'steps added to its pipeline': lambda: card_pipelines.set_added(card, None),
            '« finished » on a text already written': lambda: surface_views.write_edited(
                page, card, 'result_text', type(card).objects.get(pk=card.pk).result_text, self.owner, finished=True),
        }
        for way, write in ways.items():
            with self.subTest(way=way), mock.patch.object(fork_follow, 'changed') as told:
                write()
                self.assertIn(card.pk, [call.args[0].pk for call in told.call_args_list])

    def test_every_card_model_can_be_photographed_and_follows_itself(self):
        """The contract, for all the apps : a card describes its state, and a version that has just received
        everything has nothing of its own and nothing left to receive."""
        from wama.common.services import fork_follow
        from wama.common.utils.detail_registry import DetailRegistry
        seen = set()
        for surface in DetailRegistry.registered_apps():
            model = DetailRegistry.get(surface)['model']
            if model in seen or not hasattr(model, 'status'):
                continue
            seen.add(model)
            with self.subTest(surface=surface):
                card, twin = (model(user=self.owner, pk=pk) for pk in (900001, 900002))
                photo = fork_follow._photo(card, twin)
                own = fork_follow._own(card, twin, photo)
                self.assertEqual((set(), set(), set(), set(), False, False), tuple(own.values()))
        self.assertGreater(len(seen), 9)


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
