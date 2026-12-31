"""PROTECTION d'un élément (`ROADMAP §16.4bis`, décisions de Fabien du 2026-12-28) — ce qui vaut pour lui,
d'où que cela vienne : lui-même, ce qui le contient, ce dont il est tiré ; et ce que cela interdit.

Contrats testés UNE fois, au commun : le converter sert de témoin de card, les familles se lisent aux
registres."""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.common.models import (Binder, BinderEntry, ElementProtection, LineageLink, ObjectGrant, Project,
                                ProjectMembership)
from wama.common.services import lineage, protection
from wama.common.services.protection import LOCKED, SENSITIVE, ProtectionRefused, level_of, set_level

User = get_user_model()


def _lot(user, total=1):
    from wama.converter.models import ConversionBatch
    return ConversionBatch.objects.create(user=user, total=total)


def _card(user, lot=None, name='witness.png'):
    from wama.converter.models import ConversionJob
    return ConversionJob.objects.create(user=user, input_filename=name, batch=lot)


def _copy_of(card, user):
    copy = _card(user, name='copy.png')
    lineage.record(copy, relation=LineageLink.RELATION_COPY, source=card, user=user)
    return copy


class _People(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_user('prot_owner', password='x')
        cls.other = User.objects.create_user('prot_other', password='x')


class WhatProtectsAnElementTest(_People):
    def test_an_unmarked_wama_costs_one_query(self):
        cards = [_card(self.owner) for _ in range(5)]
        with self.assertNumQueries(1):
            self.assertEqual({}, protection.levels_of(cards))

    def test_the_strictest_of_the_card_and_its_lot_wins(self):
        lot = _lot(self.owner, 2)
        marked, plain = _card(self.owner, lot), _card(self.owner, lot)
        set_level(self.owner, lot, LOCKED)
        set_level(self.owner, marked, SENSITIVE)
        self.assertEqual({str(marked.pk): SENSITIVE, str(plain.pk): LOCKED},
                         protection.levels_of([marked, plain]))

    def test_a_binder_and_the_binder_above_it_protect_what_they_hold(self):
        above, below = (Binder.objects.create(user=self.owner, name=n) for n in ('above', 'below'))
        BinderEntry.objects.create(binder=above, family='binders', element_id=str(below.pk))
        lot = _lot(self.owner)
        card = _card(self.owner, lot)
        BinderEntry.objects.create(binder=below, family='converter', nature='lot', element_id=str(lot.pk))
        set_level(self.owner, above, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(card))

    def test_filing_someone_elses_card_does_not_protect_it_at_theirs(self):
        card = _card(self.owner)
        binder = Binder.objects.create(user=self.other, name='mine')
        BinderEntry.objects.create(binder=binder, family='converter', element_id=str(card.pk))
        set_level(self.other, binder, LOCKED)
        self.assertEqual('', level_of(card))

    def test_a_project_protects_what_is_shared_with_it(self):
        project = Project.objects.create(code='prot-p', name='P', owner=self.owner)
        card = _card(self.owner)
        type(card).objects.filter(pk=card.pk).update(visibility='project', scope_project=project)
        card.refresh_from_db()
        set_level(self.owner, project, LOCKED)
        self.assertEqual(LOCKED, level_of(card))

    def test_it_follows_the_data_across_generations_and_outlives_the_source(self):
        source = _card(self.owner)
        child = _copy_of(source, self.owner)
        grandchild = _copy_of(child, self.other)
        set_level(self.owner, source, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(grandchild))
        source.delete()
        child.delete()
        self.assertEqual(SENSITIVE, level_of(grandchild), 'une source supprimée protège encore')

    def test_what_was_drawn_from_a_protected_lot_stays_protected_when_the_lot_goes(self):
        lot = _lot(self.owner)
        copy = _copy_of(_card(self.owner, lot), self.owner)
        set_level(self.owner, lot, LOCKED)
        lot.delete()
        self.assertEqual(LOCKED, level_of(copy))

    def test_a_card_fed_by_a_protected_asset_is_protected_even_once_the_asset_is_gone(self):
        from wama.media_library.models import UserAsset
        asset = UserAsset.objects.create(user=self.owner, name='voice', asset_type='voice',
                                         file='users/1/media_library/voice.wav')
        card = _card(self.owner)
        lineage.record(card, relation=LineageLink.RELATION_INPUT, path=asset.file.name,
                       gesture='input.asset', user=self.owner)
        set_level(self.owner, asset, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(card))
        asset.delete()
        self.assertEqual(SENSITIVE, level_of(card))

    def test_a_result_already_cleared_stays_so_when_the_copy_in_between_goes(self):
        source = _card(self.owner)
        child = _copy_of(source, self.owner)
        cleared, raw = _copy_of(child, self.owner), _copy_of(child, self.owner)
        set_level(self.owner, source, SENSITIVE)
        set_level(self.owner, cleared, '')
        child.delete()
        self.assertEqual(['', SENSITIVE], [level_of(cleared), level_of(raw)])

    def test_a_loop_of_links_ends(self):
        one, two = _card(self.owner), _card(self.owner)
        for derived, source in ((one, two), (two, one)):
            lineage.record(derived, relation=LineageLink.RELATION_COPY, source=source, user=self.owner)
        set_level(self.owner, one, LOCKED)
        self.assertEqual([LOCKED, LOCKED], [level_of(one), level_of(two)])
        self.assertEqual(2, len(protection.levels_of([one, two])), 'lus ensemble comme un par un')

    def test_the_cost_does_not_grow_with_the_queue(self):
        lot = _lot(self.owner, 40)
        cards = [_card(self.owner, lot) for _ in range(40)]
        set_level(self.owner, cards[0], LOCKED)
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def cost(items):
            fresh = list(type(lot.items.first()).objects.filter(pk__in=[c.pk for c in items]))
            with CaptureQueriesContext(connection, ) as seen:
                protection.levels_of(fresh)
            return len(seen)
        self.assertEqual(cost(cards[:2]), cost(cards))


class LiftingAProtectionTest(_People):
    def test_only_the_owner_sets_and_lifts(self):
        card = _card(self.owner)
        with self.assertRaises(ProtectionRefused):
            set_level(self.other, card, LOCKED)
        set_level(self.owner, card, LOCKED)
        with self.assertRaises(ProtectionRefused):
            set_level(self.other, card, '')
        set_level(self.owner, card, '')
        self.assertEqual('', level_of(card))
        self.assertFalse(ElementProtection.objects.exists(), 'une marque levée ne laisse pas de ligne')

    def test_what_a_container_gives_is_lifted_on_the_container_only(self):
        lot = _lot(self.owner)
        card = _card(self.owner, lot)
        set_level(self.owner, lot, SENSITIVE)
        with self.assertRaisesMessage(ProtectionRefused, 'ce qui le contient'):
            set_level(self.owner, card, LOCKED)
        self.assertEqual(SENSITIVE, level_of(card))

    def test_the_owner_of_the_source_lifts_it_for_one_result(self):
        source = _card(self.owner)
        blurred, raw = _copy_of(source, self.owner), _copy_of(source, self.owner)
        set_level(self.owner, source, SENSITIVE)
        set_level(self.owner, blurred, '')
        self.assertEqual(['', SENSITIVE], [level_of(blurred), level_of(raw)])
        self.assertEqual('', level_of(_copy_of(blurred, self.owner)), 'ce qui en est tiré suit la levée')

    def test_the_heir_of_a_protected_element_can_accept_it_and_the_protection_follows(self):
        """2026-12-29 : its owner had let it go, the heir was asked for the OWNER's agreement — nobody could accept."""
        from wama.common.services.access_requests import answer_any
        from wama.common.services.protection import level_of
        from wama.common.services.sharing import share_with_person
        from wama.common.tests.tests_person_sharing import _batch, _job, _job_model
        from wama.common.utils.item_views import discard_element
        owner, reader = (User.objects.create_user(name, password='x') for name in ('prot_leaving', 'prot_next'))
        job = _job(owner, batch=_batch(owner))
        share_with_person(owner, job, _job_model(), reader, 'read')
        set_level(owner, job, 'locked')
        discard_element(job)
        answer_any(reader, ObjectGrant.objects.get(level=ObjectGrant.LEVEL_OWN, state=ObjectGrant.STATE_OFFERED), True)
        job.refresh_from_db()
        self.assertEqual((reader.pk, 'locked'), (job.user_id, level_of(job)))

    def test_what_is_drawn_from_another_s_protected_element_is_not_offered_to_an_heir(self):
        """The heir could never accept it : refused at once, in plain words, rather than an offer without issue."""
        from wama.common.services.sharing import RefusDePartage, share_with_person
        from wama.common.tests.tests_person_sharing import _batch, _job, _job_model
        from wama.common.utils.item_views import discard_element
        source = _job(self.owner, batch=_batch(self.owner))
        copy = _copy_of(source, self.other)
        reader = User.objects.create_user('prot_would_be_heir', password='x')
        share_with_person(self.other, copy, _job_model(), reader, 'read')
        set_level(self.owner, source, LOCKED)
        with self.assertRaisesMessage(RefusDePartage, "tiré d'un élément protégé qui n'est pas à vous"):
            discard_element(copy)
        self.assertFalse(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN).exists())

    def test_someone_elses_source_is_not_lifted_by_who_drew_from_it(self):
        source = _card(self.owner)
        mine = _copy_of(source, self.other)
        set_level(self.owner, source, SENSITIVE)
        with self.assertRaisesMessage(ProtectionRefused, 'Demander à la lever'):
            set_level(self.other, mine, '')
        set_level(self.other, mine, SENSITIVE)
        set_level(self.owner, source, '')
        self.assertEqual(SENSITIVE, level_of(mine), 'sa propre marque tient sans la source')

    def test_leaving_a_protected_container_lifts_nothing(self):
        from wama.common.services import binders
        from wama.common.services.card_transfer import lots_follow
        lot, apart = _lot(self.owner, 2), _lot(self.owner)
        card = _card(self.owner, lot)
        _card(self.owner, lot)
        set_level(self.owner, lot, LOCKED)
        with lots_follow([card], self.owner):
            card.batch = apart
            card.save(update_fields=['batch'])
        self.assertEqual(LOCKED, level_of(card))

        filed = _card(self.owner)
        binder = binders.create(self.owner, 'sensitive')
        coords = [('converter', 'element', str(filed.pk))]
        binders.file(self.owner, binder.pk, coords)
        set_level(self.owner, binder, SENSITIVE)
        binders.unfile(self.owner, binder.pk, coords)
        self.assertEqual(SENSITIVE, level_of(filed))

    def test_deleting_a_binder_leaves_its_protection_on_what_it_held(self):
        from wama.common.services import binders
        above = binders.create(self.owner, 'above')
        below = binders.create(self.owner, 'below', parent=above.pk)
        card = _card(self.owner)
        binders.file(self.owner, below.pk, [('converter', 'element', str(card.pk))])
        set_level(self.owner, above, LOCKED)
        binders.delete(self.owner, below.pk)
        self.assertEqual(LOCKED, level_of(card))

    def test_leaving_a_protected_project_lifts_nothing(self):
        from wama.common.models import ProjectMembership
        from wama.common.services.sharing import partager
        project = Project.objects.create(code='prot-q', name='Q', owner=self.owner)
        ProjectMembership.objects.create(project=project, user=self.owner)
        card = _card(self.owner)
        partager(self.owner, card, 'project', project_id=project.pk)
        set_level(self.owner, project, LOCKED)
        partager(self.owner, card, 'private')
        card.refresh_from_db()
        self.assertEqual(LOCKED, level_of(card))


class AskingToLiftTest(_People):
    """2026-12-29 (Fabien) : what someone ELSE holds is asked of them ; when that account no longer exists, an
    administrator takes over."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.admin = User.objects.create_user('prot_admin', password='x', is_superuser=True)
        cls.second = User.objects.create_user('prot_admin_2', password='x', is_superuser=True)

    def _drawn(self, level=SENSITIVE):
        """`(la source protégée de owner, la copie de other)`."""
        source = _card(self.owner)
        mine = _copy_of(source, self.other)
        set_level(self.owner, source, level)
        return source, mine

    @staticmethod
    def _lines(item):
        from wama.common.models import ObjectGrant
        return list(ObjectGrant.objects.filter(level='unprotect', object_id=item.pk).order_by('pk'))

    @staticmethod
    def _told(person):
        from wama.common.models import Notification
        return list(Notification.objects.filter(recipient=person, kind__startswith='protection')
                    .order_by('pk').values_list('kind', flat=True))

    @staticmethod
    def _unread(*people):
        from wama.common.models import Notification
        return [Notification.objects.filter(recipient=person, read_at__isnull=True, kind__in=(
            'protection_requested', 'protection_arbitration')).count() for person in people]

    def test_the_line_carries_the_level_of_the_model(self):
        from wama.common.models import ObjectGrant
        from wama.common.services.protection_requests import LEVEL
        self.assertEqual(ObjectGrant.LEVEL_UNPROTECT, LEVEL)

    def test_the_owner_of_the_source_lifts_it_for_this_element_only(self):
        from wama.common.services.access_requests import AccessRequestRefused, answer_any
        from wama.common.services.protection_requests import ask
        source, mine = self._drawn()
        beside = _copy_of(source, self.other)
        done = ask(self.other, mine)
        self.assertEqual((0, 1, SENSITIVE), (done['lifted'], done['asked'], done['level']), 'asking lifts nothing')
        self.assertTrue(done['ask']['waiting'])
        ask(self.other, mine)
        (line,) = self._lines(mine)
        self.assertEqual(['protection_requested'], self._told(self.owner), 'asked once')
        for stranger in (self.other, self.admin):
            with self.assertRaises(AccessRequestRefused):
                answer_any(stranger, line, True)
        self.assertEqual(SENSITIVE, level_of(mine))
        answer_any(self.owner, line, True)
        self.assertEqual(['', SENSITIVE, SENSITIVE], [level_of(e) for e in (mine, beside, source)])
        self.assertEqual(['protection_answered'], self._told(self.other))
        with self.assertRaises(AccessRequestRefused):
            answer_any(self.owner, line, False)

    def test_a_no_and_a_silence_keep_it(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.card_transfer import answer_deadlines
        from wama.common.services.protection_requests import ask
        _source, mine = self._drawn()
        ask(self.other, mine)
        answer_deadlines()
        self.assertEqual('offered', self._lines(mine)[0].state)
        answer_any(self.owner, self._lines(mine)[0], False)
        self.assertEqual(SENSITIVE, level_of(mine))
        self.assertEqual(['protection_answered'], self._told(self.other))
        ask(self.other, mine)
        self.assertEqual(['refused', 'offered'], [line.state for line in self._lines(mine)], 'it may be asked again')

    def test_once_the_account_is_gone_an_administrator_decides(self):
        from wama.common.services.access_requests import AccessRequestRefused, answer_any
        from wama.common.services.protection_requests import ask
        source, mine = self._drawn()
        source.delete()
        self.assertEqual(self.owner.pk, ElementProtection.objects.get().set_by_id)
        ask(self.other, mine)
        self.assertEqual(self.owner.pk, self._lines(mine)[0].beneficiary_id, 'the element is gone, not the account')
        self.owner.delete()
        self.assertEqual(SENSITIVE, level_of(mine), 'an account that goes frees nothing')
        self.assertFalse(protection.describe(mine, self.other)['ask']['waiting'], 'the request went with the account')
        ask(self.other, mine)
        (line,) = self._lines(mine)
        self.assertEqual((None, 'requested'), (line.beneficiary_id, line.state))
        self.assertEqual(['protection_arbitration'], self._told(self.admin))
        with self.assertRaises(AccessRequestRefused):
            answer_any(self.other, line, True)
        answer_any(self.admin, line, True)
        self.assertEqual([0, 0], self._unread(self.admin, self.second), 'one answer is enough')
        line.refresh_from_db()
        self.assertEqual(('', 'granted', self.admin.pk), (level_of(mine), line.state, line.beneficiary_id))

    def test_an_administrator_needs_the_owner_while_there_is_one(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.protection_requests import ask
        card = _card(self.owner)
        set_level(self.owner, card, LOCKED)
        with self.assertRaises(ProtectionRefused):
            set_level(self.admin, card, '')
        self.assertFalse(protection.describe(card, self.admin)['ask']['direct'])
        ask(self.admin, card)
        self.assertEqual(LOCKED, level_of(card))
        answer_any(self.owner, self._lines(card)[0], True)
        self.assertEqual('', level_of(card))
        self.assertFalse(ElementProtection.objects.exists())

    def test_an_administrator_alone_lifts_what_nobody_holds_any_more(self):
        """Its own element at once ; the element of a living person with that person's agreement."""
        from wama.common.services.access_requests import answer_any
        from wama.common.services.protection_requests import ask
        source = _card(self.owner)
        own, theirs = _copy_of(source, self.admin), _copy_of(source, self.other)
        set_level(self.owner, source, LOCKED)
        source.delete()
        self.owner.delete()
        self.assertTrue(protection.describe(own, self.admin)['ask']['direct'])
        done = ask(self.admin, own)
        self.assertEqual((1, 0, ''), (done['lifted'], done['asked'], done['level']))
        self.assertEqual([], self._lines(own))
        ask(self.admin, theirs)
        self.assertEqual(LOCKED, level_of(theirs))
        (line,) = self._lines(theirs)
        self.assertEqual(self.other.pk, line.beneficiary_id)
        answer_any(self.other, line, True)
        self.assertEqual('', level_of(theirs))

    def test_each_holder_lifts_what_is_theirs(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.protection_requests import ask
        first, mine = self._drawn(LOCKED)
        second = _card(self.second)
        lineage.record(mine, relation=LineageLink.RELATION_COPY, source=second, user=self.other)
        set_level(self.second, second, SENSITIVE)
        self.assertEqual(2, ask(self.other, mine)['asked'])
        lines = {line.beneficiary_id: line for line in self._lines(mine)}
        answer_any(self.second, lines[self.second.pk], True)
        self.assertEqual(LOCKED, level_of(mine))
        answer_any(self.owner, lines[self.owner.pk], True)
        self.assertEqual('', level_of(mine))

    def test_who_has_nothing_to_ask_is_told_why(self):
        from wama.common.services.protection_requests import ask
        source, mine = self._drawn()
        lot = _lot(self.owner)
        inside = _card(self.owner, lot)
        set_level(self.owner, lot, LOCKED)
        for who, item, said in ((self.other, source, "Seul le propriétaire"), (self.owner, source, 'vous-même'),
                                (self.owner, _card(self.owner), "n'est pas protégé"),
                                (self.admin, inside, 'ce qui le contient')):
            with self.subTest(said=said), self.assertRaisesMessage(ProtectionRefused, said):
                ask(who, item)
        self.assertEqual([None, None], [protection.describe(source, who)['ask'] for who in (self.other, self.owner)])

    def test_what_the_container_of_another_holds_is_settled_with_them(self):
        """Sending the owner of a card to a binder that would send them back is a dead end."""
        from wama.common.services.protection_requests import ask
        lot = _lot(self.second)
        theirs = _card(self.owner, lot)
        set_level(self.second, lot, LOCKED)
        with self.assertRaisesMessage(ProtectionRefused, "seul son propriétaire peut l'y lever"):
            ask(self.owner, theirs)
        with self.assertRaisesMessage(ProtectionRefused, 'demandez-la là'):
            ask(self.admin, theirs)
        # A project nobody owns any more : its administrators only.
        from wama.common.services.sharing import partager
        project = Project.objects.create(code='prot-orph', name='O', owner=self.second)
        ProjectMembership.objects.create(project=project, user=self.owner)
        filed = _card(self.owner)
        partager(self.owner, filed, 'project', project_id=project.pk)
        set_level(self.second, project, LOCKED)
        Project.objects.filter(pk=project.pk).update(owner=None)
        with self.assertRaisesMessage(ProtectionRefused, "seul un administrateur peut l'y lever"):
            ask(self.owner, filed)

    def test_lifting_at_the_source_closes_what_was_asked(self):
        from wama.common.services.protection_requests import ask
        source, mine = self._drawn()
        ask(self.other, mine)
        self._committed(set_level, self.owner, source, LOCKED)
        self.assertEqual(('offered', [1]), (self._lines(mine)[0].state, self._unread(self.owner)), 'still held')
        self._committed(set_level, self.owner, source, '')
        self.assertEqual(('revoked', [0]), (self._lines(mine)[0].state, self._unread(self.owner)))
        self.assertEqual(['protection_answered'], self._told(self.other), 'the one who asked is told')

    def _committed(self, gesture, *args):
        """`gesture`, then what it leaves for after the commit (a TestCase never commits)."""
        from django.core.cache import cache
        from django.db import connection

        from wama.common.services.protection import READING_LIST_ASKED
        from wama.common.tasks import write_protected_files_task
        connection.run_on_commit = []
        self.addCleanup(cache.delete, READING_LIST_ASKED)
        with mock.patch.object(write_protected_files_task, 'delay'), \
                self.captureOnCommitCallbacks(execute=True) as calls:
            gesture(*args)
        return calls

    def test_one_yes_closes_what_someone_else_had_asked_for_the_same_element(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.protection_requests import ask
        _source, mine = self._drawn()
        ask(self.other, mine)
        ask(self.admin, mine)
        first, second = self._lines(mine)
        self._committed(answer_any, self.owner, first, True)
        second.refresh_from_db()
        self.assertEqual(('', 'revoked', [0]), (level_of(mine), second.state, self._unread(self.owner)))

    def test_lifting_it_oneself_on_the_copy_closes_the_request_too(self):
        from wama.common.services.protection_requests import ask
        source = _card(self.owner)
        mine = _copy_of(source, self.owner)
        set_level(self.owner, source, SENSITIVE)
        ask(self.admin, mine)
        self._committed(set_level, self.owner, mine, '')
        self.assertEqual(('', 'revoked'), (level_of(mine), self._lines(mine)[0].state))

    def test_a_request_the_asked_account_can_no_longer_answer_is_told_as_such(self):
        from wama.common.models import Notification
        from wama.common.services.protection_requests import ask
        source, mine = self._drawn()
        ask(self.other, mine)
        type(source).objects.filter(pk=source.pk).update(user=self.second)
        source.refresh_from_db()
        self._committed(set_level, self.second, source, LOCKED)
        self.assertEqual((LOCKED, 'revoked'), (level_of(mine), self._lines(mine)[0].state))
        (told,) = Notification.objects.filter(recipient=self.other, kind='protection_answered')
        self.assertIn('toujours protégé', told.body)

    def test_what_is_left_is_said_as_it_is(self):
        """Only the asker's own lock remains: telling them to ask again would lead to a refusal."""
        from wama.common.models import Notification
        from wama.common.services.protection_requests import ask
        source = _card(self.owner)
        mine = _copy_of(source, self.other)
        set_level(self.other, mine, LOCKED)
        set_level(self.owner, source, SENSITIVE)
        ask(self.other, mine)
        self._committed(set_level, self.owner, source, '')
        (told,) = Notification.objects.filter(recipient=self.other, kind='protection_answered')
        self.assertIn('par ailleurs', told.body)
        self.assertNotIn('redemander', told.body)

    def test_one_unreadable_request_does_not_stop_the_others(self):
        from wama.common.services import protection_requests
        source, mine = self._drawn()
        beside = _copy_of(source, self.other)
        for element in (mine, beside):
            protection_requests.ask(self.other, element)
        read = protection_requests._still_asked

        def unreadable(grant, item):
            if item.pk == beside.pk:
                raise RuntimeError('a table is missing')
            return read(grant, item)
        with mock.patch.object(protection_requests, '_still_asked', unreadable):
            self._committed(set_level, self.owner, source, '')
        self.assertEqual(['revoked', 'offered'], [self._lines(e)[0].state for e in (mine, beside)])

    def test_a_project_left_by_its_owner_and_lead_is_in_the_hands_of_an_administrator(self):
        """Fabien, 2026-12-29: what comes from a deleted account must never stay blocked ; and as long as someone
        holds it, the administrator asks — a project is read by every administrator (`projects.listed`)."""
        from wama.common.services.protection import elements_of
        from wama.common.services.protection_requests import ask
        gone = User.objects.create_user('prot_gone', password='x')
        project = Project.objects.create(code='prot-gone', name='G', owner=gone, lead=gone)
        ProjectMembership.objects.create(project=project, user=self.other, role='viewer')
        set_level(gone, project, LOCKED)
        where = [('projects', 'element', str(project.pk))]
        stranger = User.objects.create_user('prot_passer', password='x')
        self.assertFalse(elements_of(stranger, where), 'it is not everybody\'s')
        self.assertTrue(elements_of(self.admin, where))
        with self.assertRaises(ProtectionRefused):
            set_level(self.admin, project, '')
        self.assertEqual((0, 1), tuple(ask(self.admin, project)[k] for k in ('lifted', 'asked')))
        self.assertEqual(gone.pk, self._lines(project)[0].beneficiary_id)
        gone.delete()
        self.assertTrue(elements_of(self.admin, where))
        project.refresh_from_db()
        with self.assertRaises(ProtectionRefused):
            ask(self.other, project)
        self.assertEqual(1, ask(self.admin, project)['lifted'])
        self.assertEqual('', level_of(project))

    def test_an_answered_request_is_read_by_everyone_it_was_sent_to(self):
        from wama.common.services.access_requests import answer_any, request_page_url
        from wama.common.services.protection_requests import ask
        source, mine = self._drawn()
        source.delete()
        User.objects.filter(pk=self.owner.pk).delete()
        ask(self.other, mine)
        (line,) = self._lines(mine)
        answer_any(self.admin, line, True)
        def reads(person, status):
            self.client.force_login(person)
            self.assertEqual(status, self.client.get(request_page_url(line)).status_code, person.username)
        for person, status in ((self.second, 200), (self.admin, 200), (self.other, 200),
                               (User.objects.create_user('prot_stranger', password='x'), 404)):
            reads(person, status)
        with mock.patch('wama.common.services.protection_requests._is_admin', return_value=False):
            reads(self.second, 404)                    # an administrator no more

    def test_what_a_closed_request_says_is_what_is_left_to_do(self):
        """Another request still waits ; the element changed hands (its level is no longer the asker's business)."""
        from wama.common.models import Notification
        from wama.common.services.protection_requests import _tell_settled, ask
        source, mine = self._drawn()
        ask(self.other, mine)
        (line,) = self._lines(mine)

        def said():
            _tell_settled(line, mine)
            return Notification.objects.filter(recipient=self.other, kind='protection_answered').latest('pk').body
        self.assertIn('attend encore', said())
        type(line).objects.filter(pk=line.pk).update(state='revoked')
        self.assertIn('redemander', said())
        type(mine).objects.filter(pk=mine.pk).update(user=self.second)
        mine.refresh_from_db()
        body = said()
        self.assertIn("n'est plus à vous", body)
        self.assertNotIn('Sensible', body)

    def test_a_whole_selection_is_swept_once_and_a_failure_undoes_nothing(self):
        from django.db import transaction

        from wama.common.services import protection_requests
        first, second = _card(self.owner), _card(self.owner)

        def both():
            with transaction.atomic():
                set_level(self.owner, first, LOCKED)
                set_level(self.owner, second, LOCKED)
        swept = [call for call in self._committed(both) if call is protection_requests.close_settled]
        self.assertEqual(1, len(swept))
        source, mine = self._drawn()
        protection_requests.ask(self.other, mine)
        with mock.patch.object(protection_requests, '_marks_of', side_effect=RuntimeError) as read:
            self._committed(set_level, self.owner, first, '')
        self.assertTrue(read.called)
        self.assertEqual('', level_of(first))

    def test_a_request_outlived_by_the_facts_lifts_nothing(self):
        from wama.common.services.access_requests import AccessRequestRefused, answer_any
        from wama.common.services.protection_requests import ask
        _source, mine = self._drawn()
        ask(self.other, mine)
        type(mine).objects.filter(pk=mine.pk).update(user=self.second)
        with self.assertRaisesMessage(AccessRequestRefused, "n'a plus d'objet"):
            answer_any(self.owner, self._lines(mine)[0], True)
        self.assertEqual((SENSITIVE, 'revoked'), (level_of(mine), self._lines(mine)[0].state))

    def test_a_program_without_a_person_lifts_nothing_this_way_either(self):
        from wama.common.services import protection_context
        from wama.common.services.access_requests import AccessRequestRefused, answer_any
        from wama.common.services.protection_requests import ask
        source, mine = self._drawn()
        own = _copy_of(source, self.admin)
        ask(self.other, mine)
        with protection_context.without_a_person(), self.assertRaises(AccessRequestRefused):
            answer_any(self.owner, self._lines(mine)[0], True)
        source.delete()
        self.owner.delete()
        with protection_context.without_a_person(), self.assertRaises(ProtectionRefused):
            ask(self.admin, own)
        self.assertEqual([SENSITIVE] * 2, [level_of(mine), level_of(own)])

    def test_every_surface_carries_it(self):
        """The menu, the page of the request, the bell, « Mes partages », the supervision, the assistant."""
        from wama import tool_api
        from wama.common import supervision
        from wama.common.models import Notification
        from wama.common.services.notification_panel import notification_actions
        from wama.common.services.sharing import pending_requests
        source, mine = self._drawn()
        self.client.force_login(self.other)
        coord = ['converter', 'element', str(mine.pk)]

        def post(action, payload):
            return self.client.post(f'/common/api/protection/{action}/', data=payload, content_type='application/json')

        self.assertEqual('Demander à la lever',
                         post('read', {'elements': [coord], 'detail': True}).json()['ask']['label'])
        self.assertEqual(1, post('ask', {'elements': [coord]}).json()['asked'])
        (line,) = self._lines(mine)
        page = f'/common/requests/{line.pk}/'
        self.assertNotContains(self.client.get(page), 'data-request-answer="1"')
        self.assertEqual(1, len(pending_requests(self.other)[1]))
        self.assertIn('lever la protection', pending_requests(self.owner)[0][0]['verb'])
        note = Notification.objects.get(recipient=self.owner, kind='protection_requested')
        self.assertEqual(['Accepter', 'Refuser'], [a['label'] for a in notification_actions(note, self.owner)])
        self.client.force_login(self.admin)
        self.assertEqual(404, self.client.get(page).status_code, 'nobody else reads it')
        self.client.force_login(self.owner)
        shown = self.client.get(page)
        self.assertContains(shown, 'data-request-answer="1"')
        self.assertContains(shown, source.input_filename)
        self.assertTrue(self.client.post(page + 'answer/', {'accept': '1'}).json()['done'])
        self.assertEqual('', level_of(mine))

        source.delete()
        again = _copy_of(mine, self.other)
        lost = _card(self.owner)
        lineage.record(again, relation=LineageLink.RELATION_COPY, source=lost, user=self.other)
        set_level(self.owner, lost, LOCKED)
        lost.delete()
        self.owner.delete()
        args = {'family': 'converter', 'id': str(again.pk)}
        self.assertIsNotNone(tool_api.held_args('request_protection_lift', args, self.other), 'it waits for a yes')
        self.assertEqual({'asked': 1, 'lifted': 0, 'level': LOCKED, 'label': 'Verrouillée'},
                         tool_api.request_protection_lift(self.other, **args))
        (line,) = self._lines(again)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(f'/common/requests/{line.pk}/'), 'data-request-answer="1"')
        note = Notification.objects.get(recipient=self.admin, kind='protection_arbitration')
        self.assertEqual(['Lever', 'Garder'], [a['label'] for a in notification_actions(note, self.admin)])
        self.assertIsNone(supervision.decidable_row(self.other, 'protection', str(line.pk), True)[0])
        self.assertTrue(supervision.decide(self.admin, 'protection', str(line.pk), True)['done'])
        self.assertEqual('', level_of(again))


class WhatCanBeProtectedTest(_People):
    def test_every_card_and_lot_carries_both_levels(self):
        from wama.common.utils.batch_common import batch_model_for
        from wama.common.utils.preview_registry import PreviewRegistry
        for surface in PreviewRegistry.list_registered():
            model = PreviewRegistry.get_model(surface)
            for held in filter(None, (model, batch_model_for(model))):
                with self.subTest(surface=surface, model=held.__name__):
                    self.assertEqual((LOCKED, SENSITIVE), protection.offered_levels(held))

    def test_every_shareable_family_says_what_it_offers(self):
        """Une famille qui se partage sans dire sa protection passerait à côté du verrou. Restent sans
        protection : un agencement, un thème et une app publiée — ni donnée, ni savoir-faire."""
        from wama.common.services.sharing import instance_registries
        silent = {key for key, r in instance_registries().items() if not r.protection}
        self.assertEqual({'page_layouts', 'themes', 'published_apps'}, silent)

    def test_know_how_has_the_lock_only(self):
        from wama.common.models import PromptSkill
        self.assertEqual((LOCKED,), protection.offered_levels(PromptSkill))

    def test_describe_names_where_it_comes_from(self):
        lot = _lot(self.owner)
        card = _card(self.owner, lot)
        copy = _copy_of(card, self.other)
        set_level(self.owner, lot, SENSITIVE)
        said = protection.describe(card, self.owner)
        self.assertEqual((SENSITIVE, '', True), (said['level'], said['own'], said['can_set']))
        self.assertTrue(said['from'][0]['holds'])
        theirs = protection.describe(copy, self.other)
        self.assertEqual("un élément d'un autre compte", theirs['from'][0]['name'])
        self.assertFalse(protection.describe(card, self.other)['can_set'])


class HowFarModelsGoTest(_People):
    """Le plafond d'hébergement, à l'admission : UN lieu pour toutes les apps (`cloud_models`)."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.owner.profile.cloud_policy = 'cloud_allowed'
        cls.owner.profile.cloud_hosting_max = 'third_party_all'
        cls.owner.profile.save()

    def _sources(self):
        """Une source déclarée par hébergement : jamais un fournisseur nommé dans un contrat."""
        from wama.common import external_sources
        by_hosting = {}
        for source in external_sources.all_sources():
            if source.hosting:
                by_hosting.setdefault(source.hosting, source.key)
        return by_hosting

    def _card(self, level):
        card = _card(self.owner)
        if level:
            set_level(self.owner, card, level)
        return card

    def test_sensitive_data_stop_at_the_sovereign_and_never_raise_a_lower_account(self):
        from wama.common.services.protection_context import scope
        from wama.model_manager.services.cloud_models import data_reuse_accepted, hosting_ceiling
        with scope(self._card(SENSITIVE)):
            self.assertEqual('sovereign', hosting_ceiling(self.owner))
            self.assertFalse(data_reuse_accepted(self.owner))
            self.owner.profile.cloud_hosting_max = 'private'
            self.assertEqual('private', hosting_ceiling(self.owner))
            self.owner.profile.cloud_hosting_max = 'third_party_all'
        with scope(self._card(LOCKED)):
            self.assertEqual('third_party_all', hosting_ceiling(self.owner))
        self.assertEqual('third_party_all', hosting_ceiling(self.owner), 'la portée finit avec le travail')

    def test_a_call_beyond_the_sovereign_is_refused_by_name_with_or_without_an_account(self):
        from wama.common.services.protection_context import scope
        from wama.common.utils.llm_utils import llm_chat
        from wama.model_manager.services.cloud_models import CloudAccessRefused, cloud_access, cloud_refusal
        by_hosting = self._sources()
        beyond, within = by_hosting['third_party'], by_hosting['sovereign']
        with scope(self._card(SENSITIVE)):
            for user in (self.owner, None):
                with self.subTest(user=user):
                    self.assertIn('Données sensibles', cloud_refusal(user, beyond))
                    self.assertEqual('', cloud_refusal(user, within))
                    with self.assertRaisesMessage(CloudAccessRefused, 'Données sensibles'):
                        cloud_access(user, beyond)
            answer, error = llm_chat([{'role': 'user', 'content': 'x'}], provider=beyond, model='m', api_key='k')
            self.assertIsNone(answer)
            self.assertIn('Données sensibles', error)

    def test_an_automatic_draw_never_gives_a_protected_element_to_claude(self):
        from wama.common.services.protection_context import drawable, scope
        keys = {'anthropic:claude-x', 'openrouter:anthropic/claude-y', 'other:z'}
        self.assertEqual(keys, drawable(keys))
        with scope(self._card(LOCKED)):
            self.assertEqual({'other:z'}, drawable(keys))

    def test_every_draw_for_an_element_is_made_within_its_protection(self):
        from unittest import mock

        from wama.common.services import protection_context
        from wama.common.utils import auto_model
        held = []
        with mock.patch.object(auto_model, '_draw_choice',
                               side_effect=lambda *a, **k: held.append(protection_context.current())):
            auto_model.resolve_model_choice('auto', app_id='converter', item=self._card(SENSITIVE))
        self.assertEqual([SENSITIVE], held)
        self.assertEqual('', protection_context.current())

    def test_a_task_a_request_and_what_they_open_keep_their_own_scope(self):
        from wama.common.services.protection_context import close_task, current, note, open_task, scope
        with scope():
            note(self._card(LOCKED))
            open_task(eager=True)
            self.assertEqual(LOCKED, current(), "une tâche jouée sur place hérite de son appelant")
            note(self._card(SENSITIVE))
            close_task()
            self.assertEqual(LOCKED, current())
            open_task()
            self.assertEqual('', current(), "une tâche d'un worker ne tient rien de la précédente")
            close_task()

    def test_a_sub_agent_that_reads_binds_the_whole_turn(self):
        import contextvars

        from wama.common.services.protection_context import current, note, scope
        card = self._card(SENSITIVE)
        with scope():
            contextvars.copy_context().run(note, card)
            self.assertEqual(SENSITIVE, current())

    def test_a_recall_withholds_what_its_reader_may_not_read(self):
        from wama.common.memory.store import recall
        from wama.common.models import MemoryItem
        from wama.common.services.protection_context import current, scope
        for text in ('le protocole ouvert', 'le protocole secret'):
            MemoryItem.objects.create(user=self.owner, kind='fact', content=text, approved_at='2026-01-01T00:00Z')
        secret = MemoryItem.objects.get(content__endswith='secret')
        set_level(self.owner, secret, LOCKED)

        def found(reader):
            with scope(reader=reader):
                hits = recall('protocole', user=self.owner, semantic=False)
                return {h.obj.content for h in hits}, current()
        self.assertEqual(({'le protocole ouvert'}, ''), found('third_party'))
        both = {'le protocole ouvert', 'le protocole secret'}
        self.assertEqual((both, LOCKED), found('sovereign'))
        self.assertEqual((both, LOCKED), found(''))

    def test_a_joined_document_brings_its_own_protection(self):
        import tempfile
        from pathlib import Path
        from unittest import mock

        from wama.common.services.protection_context import current, scope
        from wama.common.utils.reference_comprehension import comprehend_files
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, 'note.txt')
            path.write_text('contenu', encoding='utf-8')
            with scope(), mock.patch('wama.common.services.protection.level_of_path', return_value=SENSITIVE):
                comprehend_files([str(path)])
                self.assertEqual(SENSITIVE, current())


class SharingAProtectedElementTest(_People):
    """Décision de Fabien du 2026-12-28 : « verrouillé devient non partageable sauf geste explicite »."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.project = Project.objects.create(code='prot-s', name='S', owner=cls.owner)
        ProjectMembership.objects.create(project=cls.project, user=cls.owner, role='viewer')

    def _to_person(self, obj, **more):
        from wama.common.services.sharing import share_with_person
        return share_with_person(self.owner, obj, more.pop('model', type(obj)), self.other, 'read', **more)

    def _sees(self, *rows):
        from wama.common.utils.scoping import can_view
        return [can_view(type(r).objects.get(pk=r.pk), self.other) for r in rows]

    def test_sharing_it_asks_naming_the_lock_and_writes_nothing_before(self):
        from wama.common.services.sharing import ConsentRequired, partager
        card = _card(self.owner)
        set_level(self.owner, card, LOCKED)
        gestures = {'person': lambda **more: self._to_person(card, surface='converter', **more),
                    'project': lambda **more: partager(self.owner, card, 'project', project_id=self.project.pk, **more)}
        for name, gesture in gestures.items():
            with self.subTest(name), self.assertRaises(ConsentRequired) as caught:
                gesture()
            self.assertIn('Verrouillée', str(caught.exception.statement))
        card.refresh_from_db()
        self.assertEqual(('private', [False]), (card.visibility, self._sees(card)))
        gestures['person'](consent=True)
        self.assertEqual([True], self._sees(card))
        self.assertEqual(LOCKED, level_of(card), 'partager ne lève rien')

    def test_a_locked_project_takes_a_member_by_the_gesture_of_the_one_who_protects_it(self):
        from wama.common.services import projects
        from wama.common.services.protection_context import without_a_person
        project = projects.create(self.owner, 'prot-members')
        lead = User.objects.create_user('prot-lead', password='x')
        ProjectMembership.objects.create(project=project, user=lead, role='lead')

        def add(user, **more):
            return projects.set_member(user, project.code, self.other.username, **more)
        with self.assertRaises(projects.ProjectRefused) as plain:
            add(lead)
        self.assertNotIn('protégé', str(plain.exception), 'nothing to say of a project nobody marked')
        set_level(self.owner, project, LOCKED)
        with self.assertRaises(projects.ProjectRefused) as asked:
            add(self.owner)
        self.assertTrue(asked.exception.confirm)
        self.assertIn('Verrouillée', str(asked.exception))
        with self.assertRaisesRegex(projects.ProjectRefused, 'seul son propriétaire'):
            add(lead, agreed=True)
        with without_a_person(), self.assertRaisesRegex(projects.ProjectRefused, 'programme extérieur'):
            add(self.owner, agreed=True)
        self.assertFalse(project.memberships.filter(user=self.other).exists())
        self.assertTrue(add(self.owner, agreed=True)['added'])
        self.assertTrue(add(lead, role='viewer', agreed=True)['changed'], 'a role opens nothing more')

    def test_a_shared_lot_names_what_it_holds_that_is_protected(self):
        from wama.common.services.sharing import ConsentRequired, partager_lot
        lot = _lot(self.owner, 2)
        cards = [_card(self.owner, lot), _card(self.owner, lot)]
        set_level(self.owner, cards[1], SENSITIVE)

        def share(**more):
            return partager_lot(self.owner, lot, type(cards[0]), 'project', project_id=self.project.pk, **more)
        with self.assertRaises(ConsentRequired) as caught:
            share()
        self.assertIn('1 élément', str(caught.exception.statement))
        share(consent=True)

    def _box(self, *cards):
        box = Binder.objects.create(user=self.owner, name='shared')
        for card in cards:
            BinderEntry.objects.create(binder=box, family='converter', element_id=str(card.pk))
        return box

    def test_a_shared_binder_never_carries_a_protected_element_along(self):
        from wama.common.services import binders
        plain, locked, late = (_card(self.owner) for _ in range(3))
        for card in (locked, late):
            set_level(self.owner, card, LOCKED)
        box = self._box(plain, locked)
        self._to_person(box, surface='binders')
        self.assertEqual([True, False], self._sees(plain, locked))
        done = binders.file(self.owner, box.pk, [('converter', 'element', str(late.pk))])
        self.assertEqual((1, 1, [False]), (done['added'], done['not_shared'], self._sees(late)))

    def test_a_binder_shared_with_a_project_leaves_it_out_too(self):
        from wama.common.services.sharing import partager
        plain, locked = _card(self.owner), _card(self.owner)
        set_level(self.owner, locked, SENSITIVE)
        partager(self.owner, self._box(plain, locked), 'project', project_id=self.project.pk)
        for card in (plain, locked):
            card.refresh_from_db()
        self.assertEqual(['project', 'private'], [plain.visibility, locked.visibility])

    def test_what_was_shared_before_stays_shared(self):
        card = _card(self.owner)
        box = self._box(card)
        self._to_person(box, surface='binders')
        set_level(self.owner, card, LOCKED)
        from wama.common.services import binder_sharing
        binder_sharing.follow(box, self.other)
        self.assertEqual([True], self._sees(card))
        self.assertEqual(LOCKED, level_of(card), 'la protection vaut pour tous ceux qui la reçoivent')

    def test_a_locked_binder_shared_on_purpose_carries_what_only_it_protects(self):
        from wama.common.services.sharing import ConsentRequired
        plain, own = _card(self.owner), _card(self.owner)
        box = self._box(plain, own)
        set_level(self.owner, own, LOCKED)
        set_level(self.owner, box, LOCKED)
        with self.assertRaises(ConsentRequired):
            self._to_person(box, surface='binders')
        self._to_person(box, surface='binders', consent=True)
        self.assertEqual([True, False], self._sees(plain, own))

    def test_giving_it_away_asks_and_the_protection_goes_with_it(self):
        from wama.common.services.card_transfer import TransferConsentRequired, transfer_card
        card, held = _card(self.owner), _card(self.owner)
        set_level(self.owner, card, SENSITIVE)
        set_level(self.owner, self._box(held), LOCKED)
        with self.assertRaises(TransferConsentRequired) as caught:
            transfer_card(self.owner, card, self.other)
        self.assertIn('Données sensibles', str(caught.exception.statement))
        for given, level in ((card, SENSITIVE), (held, LOCKED)):
            transfer_card(self.owner, given, self.other, consent=True)
            given.refresh_from_db()
            self.assertEqual((self.other.pk, level), (given.user_id, level_of(given)))

    def test_no_administrator_opens_it_nor_makes_it_everyones(self):
        from wama.accounts.permissions import set_account_tier
        from wama.common.models import MemoryItem, PromptSkill
        from wama.common.services.access_requests import AccessRequestRefused, request_promotion
        from wama.common.services.sharing import RefusDePartage, moderate_scope
        set_account_tier(self.other, 'admin')
        item = MemoryItem.objects.create(user=self.owner, kind='fact', content='secret')
        skill = PromptSkill.objects.create(owner=self.owner, name='prot-skill', text='x')
        for row in (item, skill):
            set_level(self.owner, row, LOCKED)
        with self.assertRaisesRegex(RefusDePartage, 'protégé'):
            moderate_scope(self.other, item, 'public')
        with self.assertRaisesRegex(AccessRequestRefused, 'protection'):
            request_promotion(self.owner, skill)

    def test_a_recalled_document_of_the_rag_brings_its_protection(self):
        from wama.common.memory.store import recall
        from wama.common.models import RagChunk, RagDocument
        from wama.common.services.protection_context import current, scope
        document = RagDocument.objects.create(user=self.owner, source_id='file:abc', source_ref='note.txt')
        RagChunk.objects.create(user=self.owner, source_kind='doc', source_id='file:abc', content='le protocole')
        set_level(self.owner, document, SENSITIVE)
        for reader, seen in (('third_party', 0), ('sovereign', 1)):
            with self.subTest(reader), scope(reader=reader):
                self.assertEqual(seen, len(recall('protocole', user=self.owner, semantic=False)))
                self.assertEqual(SENSITIVE if seen else '', current())


class WhatAModelReadsTest(_People):
    """La lecture par les outils (`services/protected_reading`), au point d'exécution unique."""

    @classmethod
    def setUpTestData(cls):
        from wama.common.models import Conversation, ConversationTurn
        super().setUpTestData()
        cls.owner.is_superuser = cls.owner.is_staff = True
        cls.owner.save()
        cls.card, cls.plain = _card(cls.owner, name='private-visit.png'), _card(cls.owner, name='holiday.png')
        cls.thread = Conversation.objects.create(user=cls.owner, surface='web', thread_key='p', title='Un sujet intime')
        ConversationTurn.objects.create(conversation=cls.thread, role='user', content='le contenu confidentiel du fil')

    def _run(self, tool, reader='third_party', **args):
        import json

        from wama.common.services.protection_context import scope
        from wama.tool_api import execute_tool
        with scope(reader=reader) as held:
            result = execute_tool(tool, args, self.owner)
        return result, json.dumps(result, default=str, ensure_ascii=False), held

    def test_a_list_hides_the_protected_row_and_shows_the_others(self):
        for level in (LOCKED, SENSITIVE):
            with self.subTest(level=level):
                set_level(self.owner, self.card, level)
                _result, text, held = self._run('list_my_items', app='converter')
                self.assertNotIn('private-visit', text)
                self.assertIn('holiday', text)
                self.assertIn('protégé', text)
                self.assertEqual('', held.level, 'ce qui n\'a pas été montré ne borne pas la suite')

    def test_a_local_or_sovereign_model_reads_it_and_the_work_is_bound_from_then_on(self):
        set_level(self.owner, self.card, SENSITIVE)
        for reader in ('', 'sovereign'):
            with self.subTest(reader=reader):
                _result, text, held = self._run('get_item_detail', reader, app='converter', pk=self.card.pk)
                self.assertNotIn('error', text)
                self.assertEqual(SENSITIVE, held.level)

    def test_asked_by_name_sensitive_data_are_refused_and_a_lock_asks_the_user(self):
        for tool, target, args in (
                ('get_item_detail', self.card, {'app': 'converter', 'pk': self.card.pk}),
                ('read_discussion', self.thread, {'discussion_id': self.thread.pk})):
            for level, asks in ((SENSITIVE, False), (LOCKED, True)):
                with self.subTest(tool=tool, level=level):
                    set_level(self.owner, target, level)
                    result, text, held = self._run(tool, **args)
                    self.assertIn('error', result)
                    self.assertEqual(asks, bool(result.get('awaiting_confirmation')))
                    self.assertNotIn('confidentiel', text)
                    self.assertEqual('', held.level)

    def test_the_agreement_opens_a_lock_for_that_reading_and_never_sensitive_data(self):
        from wama.common.services import pending_actions
        action = {'tool': 'read_discussion', 'args': {'discussion_id': self.thread.pk}, 'relay': False,
                  'summary': '', 'reader': 'third_party', 'reads': True}
        for level, opens in ((LOCKED, True), (SENSITIVE, False)):
            with self.subTest(level=level):
                set_level(self.owner, self.thread, level)
                self.assertEqual(opens, 'confidentiel' in str(pending_actions._run(self.owner, action)))
        set_level(self.owner, self.thread, LOCKED)
        self.assertNotIn('confidentiel', str(pending_actions._run(self.owner, {**action, 'reads': False})))

    def test_a_reading_that_waits_for_the_agreement_keeps_who_reads(self):
        from django.core.cache import cache

        from wama.common.services import pending_actions
        from wama.common.services.protection_context import scope
        set_level(self.owner, self.thread, LOCKED)
        with scope(reader='third_party'), mock.patch.object(cache, 'add', wraps=cache.add) as kept:
            asked = pending_actions.gate(
                self.owner, 'read_discussion', {'discussion_id': self.thread.pk},
                lambda args: self._run('read_discussion', **args)[0], turn='t-prot')
        self.assertNotIn('confidentiel', str(asked))
        self.assertIn("'reads': True", str(kept.call_args_list))
        self.assertIn("'reader': 'third_party'", str(kept.call_args_list))

    def test_a_file_is_read_from_the_disk_under_the_protection_of_its_owner(self):
        from wama.common.services.protected_reading import guarded
        from wama.common.services.protection_context import scope
        from wama.media_library.models import UserAsset
        asset = UserAsset.objects.create(user=self.owner, name='n', asset_type='document', file='users/1/media_library/n.txt')
        set_level(self.owner, asset, SENSITIVE)
        read = mock.Mock(return_value={'text': 'x'})
        with scope(reader='third_party'):
            self.assertIn('error', guarded('any', {'path': asset.file.name}, read, changes=False))
        read.assert_not_called()

    def test_a_gesture_is_done_and_its_result_not_shown(self):
        from wama.common.services.protected_reading import guarded
        from wama.common.services.protection_context import scope
        set_level(self.owner, self.card, SENSITIVE)

        def rename():
            type(self.card).objects.get(pk=self.card.pk)
            return {'success': True, 'id': self.card.pk, 'said': 'private-visit.png renommée'}
        with scope(reader='third_party'):
            done = guarded('any', {'pk': self.card.pk}, rename, changes=True)
        self.assertTrue(done['success'])
        self.assertNotIn('private-visit', str(done))

    def test_after_it_was_read_nothing_is_written_to_the_web(self):
        from wama.common.services.protection_context import scope
        from wama.tool_api import execute_tool
        for level in (LOCKED, SENSITIVE):
            with self.subTest(level=level), mock.patch('wama.common.utils.web_search.search_web') as search:
                set_level(self.owner, self.card, level)
                with scope(self.card):
                    self.assertIn('error', execute_tool('search_web', {'query': 'x'}, self.owner))
                search.assert_not_called()

    def test_a_sub_agent_never_reads_more_than_the_turn_that_calls_it(self):
        from wama.common.services import protection_context as context

        @context.keeps_reader
        def nested():
            context.read_by(context.reader(), '')
            return context.reader()
        with context.scope(reader='third_party'):
            self.assertEqual('third_party', nested())
        self.assertEqual('', context.reader())


class WhereADiscussionGoesTest(_People):
    def _turn(self, surface, answer=None, **more):
        from wama.common.services import assistant_engine
        with mock.patch.object(assistant_engine, 'run_assistant_turn',
                               side_effect=answer or (lambda *a, **k: {'response': 'ok', 'tool_steps': []})) as asked:
            return assistant_engine.conversation_turn(self.owner, 'bonjour', surface=surface, **more), asked

    def test_what_a_turn_read_protects_its_discussion_from_then_on(self):
        from wama.common.models import Conversation
        from wama.common.services.protection_context import note
        card = _card(self.owner)
        set_level(self.owner, card, SENSITIVE)

        def reads(*_args, **_kwargs):
            note(card)
            return {'response': 'lu', 'tool_steps': []}
        self._turn('web', reads)
        thread = Conversation.objects.get(user=self.owner)
        self.assertEqual(SENSITIVE, level_of(thread))
        self.assertEqual([card.input_filename], [
            row['name'] for row in protection.describe(thread, self.owner)['from']])

    def test_a_sensitive_discussion_does_not_go_on_outside(self):
        from wama.common.models import Conversation
        from wama.common.services.assistant_engine import PROTECTED_ELSEWHERE
        self._turn('discord')
        set_level(self.owner, Conversation.objects.get(user=self.owner), SENSITIVE)
        said, asked = self._turn('discord')
        self.assertEqual(PROTECTED_ELSEWHERE, said['response'])
        asked.assert_not_called()

    def test_who_reads_is_the_model_and_the_place_it_is_said(self):
        from wama.common.services.protection_context import reader
        seen = {}
        for surface in ('web', 'discord'):
            self._turn(surface, lambda *a, _s=surface, **k: seen.update({_s: reader()}) or {'response': ''})
        self.assertEqual({'web': '', 'discord': 'third_party'}, seen)

    def test_a_memory_drawn_from_it_keeps_its_protection(self):
        from wama.common.memory.store import remember
        from wama.common.models import Conversation
        from wama.common.services.protection_context import scope
        thread = Conversation.objects.create(user=self.owner, surface='web', thread_key='m')
        set_level(self.owner, thread, SENSITIVE)
        with scope(thread):
            kept = remember('un fait tiré du fil', kind='fact', provenance='assistant', user=self.owner, embed=False)
        self.assertEqual(SENSITIVE, level_of(kept))


class WhatLeavesWamaTest(_People):
    def test_a_mail_and_a_channel_do_not_name_it(self):
        from wama.common.models import Notification
        from wama.common.services.job_follow_ups import notice_text
        from wama.common.utils import notifications
        card = _card(self.owner, name='private-visit.png')
        for level in ('', LOCKED):
            with self.subTest(level=level), mock.patch.object(notifications, 'notify_job', return_value=False) as mail:
                set_level(self.owner, card, level)
                notifications.notify_job_end(card, 'converter', 'Converter', 'private-visit.png', True,
                                             detail='private-visit fini')
                note = Notification.objects.latest('pk')
                self.assertEqual(not level, 'private-visit' in str(mail.call_args))
                self.assertEqual(not level, 'private-visit' in notice_text(note))
                self.assertEqual(not level, 'private-visit' in notifications.digest_text(self.owner, [note]))
                self.assertIn('private-visit', note.title, 'dans WAMA, il garde son nom')

    def test_its_files_do_not_go_out_on_a_channel_nor_by_a_token(self):
        from wama.gateway import core
        from wama.media_library.models import UserAsset
        asset = UserAsset.objects.create(user=self.owner, name='n', asset_type='image', file='users/1/media_library/n.png')
        set_level(self.owner, asset, LOCKED)
        with mock.patch.object(core, '_produced_files', return_value=([asset.file.name, 'other.png'], [])):
            reply = core._reply_with_outputs('fini', [])
        self.assertEqual(['other.png'], [str(f).rsplit('/', 1)[-1] for f in reply.files])
        self.assertIn('protégé', reply.text)

    def test_its_outputs_are_not_put_in_a_connected_folder_and_the_owner_is_told(self):
        from pathlib import Path

        from wama.common.services import light_inputs, output_placement
        card = _card(self.owner)
        found = (Path('/x'), Path('mounts/1/a.png'), mock.Mock())
        for level in ('', LOCKED):
            set_level(self.owner, card, level)
            with (self.subTest(level=level), mock.patch.object(output_placement, 'destination_of', return_value=found),
                  mock.patch.object(output_placement, '_reachable', return_value=False) as reach,
                  mock.patch.object(light_inputs, 'lighten')):
                done = output_placement.place(card)
                self.assertEqual(not level, reach.called)
                self.assertEqual(bool(level), 'protégé' in done['error'])


class TheProtectionInThePageTest(_People):
    def _post(self, action, payload, user=None):
        self.client.force_login(user or self.owner)
        return self.client.post(f'/common/api/protection/{action}/', data=payload, content_type='application/json')

    def test_every_kind_of_element_is_set_read_and_lifted_by_its_address(self):
        from wama.common.models import Conversation
        lot = _lot(self.owner)
        project = Project.objects.create(code='prot-v', name='V', owner=self.owner)
        for coord in (['converter', 'element', str(_card(self.owner).pk)], ['converter', 'lot', str(lot.pk)],
                      ['binders', 'element', str(Binder.objects.create(user=self.owner, name='b').pk)],
                      ['projects', 'element', str(project.pk)],
                      ['discussions', 'element', str(Conversation.objects.create(
                          user=self.owner, surface='web', thread_key='v', title='T').pk)]):
            with self.subTest(coord=coord):
                done = self._post('set', {'elements': [coord], 'level': SENSITIVE})
                self.assertEqual((200, SENSITIVE), (done.status_code, done.json().get('level')), done.content)
                self.assertEqual([[*coord, SENSITIVE, 'Données sensibles']],
                                 self._post('read', {'elements': [coord]}).json()['protected'])
                detail = self._post('read', {'elements': [coord], 'detail': True}).json()
                self.assertTrue(detail['can_set'])
                self.assertEqual([LOCKED, SENSITIVE], [o['level'] for o in detail['offered']])
                lifted = self._post('set', {'elements': [coord], 'level': ''})
                self.assertEqual((200, ''), (lifted.status_code, lifted.json().get('level')), lifted.content)
                self.assertEqual([], self._post('read', {'elements': [coord]}).json()['protected'])

    def test_a_selection_is_all_or_nothing_and_a_stranger_sets_nothing(self):
        mine, theirs = _card(self.owner), _card(self.other)
        coords = [['converter', 'element', str(c.pk)] for c in (mine, theirs)]
        self.assertEqual(404, self._post('set', {'elements': coords, 'level': LOCKED}).status_code)
        self.assertEqual(404, self._post('set', {'elements': coords[:1], 'level': LOCKED}, self.other).status_code)
        self.assertFalse(ElementProtection.objects.exists())

    def test_the_tool_does_the_same_and_waits_for_an_agreement_to_lower_it(self):
        from wama import tool_api
        card = _card(self.owner)
        args = {'family': 'converter', 'ids': [card.pk], 'level': SENSITIVE}
        self.assertIsNone(tool_api.held_args('set_item_protection', args, self.owner))
        self.assertEqual({'level': SENSITIVE, 'count': 1}, tool_api.set_item_protection(self.owner, **args))
        self.assertEqual(SENSITIVE, tool_api.read_item_protection(self.owner, 'converter', card.pk)['level'])
        for level in ('', LOCKED):
            self.assertIsNotNone(tool_api.held_args('set_item_protection', {**args, 'level': level}, self.owner))

    def test_the_panel_says_it_and_where_it_comes_from(self):
        lot = _lot(self.owner)
        card = _card(self.owner, lot)
        self.client.force_login(self.owner)
        url = f'/common/detail/converter/{card.pk}/'
        self.assertNotIn('protection', self.client.get(url).json())
        set_level(self.owner, lot, LOCKED)
        shown = self.client.get(url).json()['protection']
        self.assertEqual('Verrouillée', shown['label'])
        self.assertEqual(1, len(shown['from']))

    def test_the_menu_greys_what_sensitive_data_close_and_says_why(self):
        from wama.common.services import protection_context
        served = [('albert:a', 'A'), ('openrouter:b', 'B')]
        info = [{'id': k, 'execution': 'cloud'} for k, _n in served]
        opened = lambda *a, **k: [k for k, _n in served if not protection_context.current() or k.startswith('albert')]
        self.client.force_login(self.owner)
        with (mock.patch('wama.model_manager.services.get_registry_models', return_value=(served, info)),
              mock.patch('wama.common.utils.auto_model.cloud_keys_for', side_effect=opened)):
            for level, greyed in (('', []), (SENSITIVE, ['openrouter:b'])):
                with self.subTest(level=level):
                    answer = self.client.get('/model-manager/api/models/options/',
                                             {'task': 'llm', 'cloud': '1', 'protection': level}).json()
                    options = [o for g in answer['groups'] for o in g['options'] if isinstance(o, dict)]
                    self.assertEqual(greyed, [o['value'] for o in options if o.get('disabled')])
                    self.assertTrue(all('souverain' in o['title'] for o in options if o.get('disabled')))


class WhatASessionReadsFromTheDiskTest(_People):
    """Le crochet de lecture (`.claude/hooks/protected_files.py`) et la liste que WAMA lui écrit."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.card = _card(cls.owner)
        type(cls.card).objects.filter(pk=cls.card.pk).update(input_file='converter/9/input/Ma Photo.png')
        cls.card.refresh_from_db()

    @staticmethod
    def _hook():
        import importlib.util
        from pathlib import Path

        from django.conf import settings
        path = Path(settings.BASE_DIR) / '.claude' / 'hooks' / 'protected_files.py'
        spec = importlib.util.spec_from_file_location('protected_files_hook', path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    def _listed(self):
        import json
        import tempfile
        from pathlib import Path

        from wama.common.services.protected_files import write_list
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'list.json'
            count = write_list(target)
            return count, json.loads(target.read_text(encoding='utf-8')), target.read_text(encoding='utf-8')

    def test_the_list_names_nobody_and_is_empty_without_a_mark(self):
        self.assertEqual((0, {}), (self._listed()[0], self._listed()[1]['files']))
        set_level(self.owner, self.card, LOCKED)
        count, _listed, text = self._listed()
        self.assertEqual(1, count)
        self.assertNotIn('Photo', text)

    def test_every_way_of_reading_it_is_held(self):
        hook = self._hook()
        calls = [
            {'file_path': r'D:\WAMA\web-app-for-media-automation\media\converter\9\input\Ma Photo.png'},
            {'file_path': '/mnt/d/WAMA/web-app-for-media-automation/media/converter/9/input/ma photo.PNG'},
            {'command': 'python x.py "media/converter/9/input/Ma Photo.png" --out y'},
            {'command': 'python x.py media/converter/9/input/Ma Photo.png'},
        ]
        around = [{'path': 'media/converter/9'}, {'pattern': 'media/converter/9/**/*.png'}, {'path': 'media'},
                  {'command': 'ls media/converter/9/input'}]
        for level, decision in ((LOCKED, 'ask'), (SENSITIVE, 'deny')):
            set_level(self.owner, self.card, level)
            listed = self._listed()[1]
            for call in calls:
                with self.subTest(level=level, call=call):
                    self.assertEqual(decision, (hook.decide(call, listed) or ('',))[0])
            for call in around:
                with self.subTest(level=level, around=call):
                    self.assertEqual('ask', (hook.decide(call, listed) or ('',))[0])

    def test_everything_else_passes(self):
        set_level(self.owner, self.card, SENSITIVE)
        hook, listed = self._hook(), self._listed()[1]
        for call in ({'file_path': 'media/converter/8/input/other.png'}, {'file_path': 'wama/common/models.py'},
                     {'command': 'git status'}, {'path': 'wama/media_library'}, {'pattern': 'MEDIA_ROOT'}):
            with self.subTest(call=call):
                self.assertIsNone(hook.decide(call, listed))

    def test_without_a_list_a_file_of_the_users_is_asked_for_and_a_worktree_reads_the_main_one(self):
        import json
        import os
        import tempfile
        from pathlib import Path
        hook = self._hook()
        self.assertEqual('ask', hook.decide({'path': 'media/users/1/x.png'}, None)[0])
        self.assertIsNone(hook.decide({'file_path': 'wama/common/models.py'}, None))
        with tempfile.TemporaryDirectory() as folder:
            main, tree = Path(folder) / 'main', Path(folder) / 'tree'
            (main / 'logs').mkdir(parents=True)
            tree.mkdir()
            (main / 'logs' / 'protected_files.json').write_text(json.dumps({'files': {'a': LOCKED}, 'folders': []}))
            (tree / '.git').write_text(f'gitdir: {main}/.git/worktrees/tree')
            with mock.patch.dict(os.environ, {'CLAUDE_PROJECT_DIR': str(tree)}):
                self.assertEqual({'a': LOCKED}, (hook.read_list() or {}).get('files'))

    def test_a_command_that_only_mentions_the_folder_goes_through(self):
        hook = self._hook()
        rel, plain = 'users/1/enhancer/input/mon fichier.wav', 'users/1/enhancer/input/seul.wav'
        listed = {'files': {hook.fingerprint(rel): SENSITIVE, hook.fingerprint(plain): SENSITIVE},
                  'folders': {hook.fingerprint(f) for f in ('users', 'users/1', 'users/1/enhancer', 'users/1/enhancer/input')}}
        for command, wanted in (('grep -rn "media/" wama/', None), ('git commit -m "range media/ autrement" -- a.py', None),
                                ('cat media/users/2/other.wav', None), ('ls wama/static/media_icons', None),
                                ('grep -r secret media/', 'ask'), ('ls media/users/1', 'ask'), ('ls media/*', 'ask'),
                                (f'cat media/users/2/ok.txt media/{plain}', 'deny'),
                                (f'cp media/users/2/ok.txt /tmp/a; cat media/{plain}', 'deny'),
                                (f'ls media/users/2/ && cat media/{plain}', 'deny'),
                                (f'cat media/{plain}|wc', 'deny'), (f'cat media/{plain};ls', 'deny'),
                                (f'echo $(cat media/{plain})', 'deny'), (f'cat <media/{plain}', 'deny'),
                                ('cat media/users/1/enhancer/input/../input/seul.wav', 'deny'),
                                ('cat media/users/1/enhancer/input/seu?.wav', 'ask'),
                                ('cat media/users/2/*.wav', None),
                                ('cat media/users/1/enhancer/input/mon\\ fichier.wav', 'deny'),
                                ('pushd media; cat "users/1/enhancer/input/mon fichier.wav"', 'deny')):
            with self.subTest(command=command):
                answer = hook.decide({'command': command}, listed)
                self.assertEqual(wanted, answer and answer[0])
        self.assertIsNone(hook.decide({'file_path': 'wama/static/media/logo.svg'}, None))

    def test_it_is_declared_for_every_tool_that_opens_a_file(self):
        import json
        from pathlib import Path

        from django.conf import settings
        declared = json.loads((Path(settings.BASE_DIR) / '.claude' / 'settings.json').read_text(encoding='utf-8'))
        (tools,) = [entry['matcher'].split('|') for entry in declared['hooks']['PreToolUse']
                    if any('protected_files.py' in hook['command'] for hook in entry['hooks'])]
        self.assertLessEqual({'Read', 'Grep', 'Glob', 'Bash', 'PowerShell'}, set(tools))

    def test_setting_a_level_rewrites_the_list_at_once(self):
        from wama.common.tasks import write_protected_files_task
        with mock.patch.object(write_protected_files_task, 'delay') as sent, self.captureOnCommitCallbacks(execute=True):
            set_level(self.owner, self.card, LOCKED)
        sent.assert_called_once_with()

    def test_the_database_tool_leaves_out_its_rows_and_what_they_hold(self):
        from wama.common.models import Conversation, ConversationTurn
        from wama.common.services.dev_inspect import dev_db_query
        from wama.common.services.protection_context import scope
        self.owner.is_superuser = self.owner.is_staff = True
        self.owner.save()
        thread = Conversation.objects.create(user=self.owner, surface='web', thread_key='db', title='T')
        ConversationTurn.objects.create(conversation=thread, role='user', content='contenu du fil')
        set_level(self.owner, thread, SENSITIVE)
        for reader, seen in (('third_party', 0), ('sovereign', 1)):
            for table, wanted in (('common.Conversation', {'filter': f'id={thread.pk}', 'fields': 'title'}),
                                  ('common.ConversationTurn', {'fields': 'content'})):
                with self.subTest(reader=reader, table=table), scope(reader=reader) as held:
                    self.assertEqual(seen, dev_db_query(self.owner, table, **wanted)['count'])
                    self.assertEqual(SENSITIVE if seen else '', held.level)


class WhatAFreshReadingFoundTest(_People):
    """Les chemins qu'une relecture à neuf a trouvés ouverts (2026-12-29)."""

    @classmethod
    def setUpTestData(cls):
        from wama.common.models import Conversation, ConversationTurn
        super().setUpTestData()
        cls.owner.is_superuser = cls.owner.is_staff = True
        cls.owner.save()
        cls.thread = Conversation.objects.create(user=cls.owner, surface='web', thread_key='f', title='T')
        ConversationTurn.objects.create(conversation=cls.thread, role='user', content='contenu du fil')

    def test_the_development_surface_never_shows_it(self):
        from wama.common.services import dev_tools
        asked = {'table': 'common.ConversationTurn', 'fields': 'content'}
        self.assertEqual(1, dev_tools.call(self.owner, 'dev_db_query', asked)['count'])
        for level in (LOCKED, SENSITIVE):
            with self.subTest(level=level):
                set_level(self.owner, self.thread, level)
                self.assertEqual(0, dev_tools.call(self.owner, 'dev_db_query', asked)['count'])

    def test_what_it_says_is_not_handed_to_another_agent(self):
        from wama.common.services import claude_code, mcp_client
        from wama.common.services.protection_context import agreed, scope
        from wama.tool_api import execute_tool
        tools = [{'name': 'dev_read_code', 'read_only': True}, {'name': 'dev_claude_code', 'read_only': False}]
        for level in (LOCKED, SENSITIVE):
            set_level(self.owner, self.thread, level)
            with (self.subTest(level=level), scope(self.thread), mock.patch.object(mcp_client, 'dev_tools_for', return_value=tools),
                  mock.patch.object(mcp_client, '_run') as sent, mock.patch.object(mcp_client, 'result_dict', return_value={'ok': 1}),
                  mock.patch.object(claude_code, 'subscription_allowed') as asked):
                for answer in (mcp_client.call_dev_tool(self.owner, 'dev_claude_code', {'task': 'x'}),
                               execute_tool('ask_claude_code', {'task': 'x'}, self.owner)):
                    self.assertIn('error', answer)
                    self.assertEqual(level == LOCKED, bool(answer.get('awaiting_confirmation')))
                sent.assert_not_called()
                asked.assert_not_called()
                self.assertEqual({'ok': 1}, mcp_client.call_dev_tool(self.owner, 'dev_read_code', {}))
                with agreed():
                    self.assertEqual(level == LOCKED, mcp_client.call_dev_tool(self.owner, 'dev_claude_code', {}) == {'ok': 1})

    def test_every_model_that_can_be_protected_is_traced_and_keeps_it_when_it_goes(self):
        from django.apps import apps
        from django.db.models.signals import pre_delete

        from wama.common.models import TracedRow
        from wama.common.services.protection import _at_removal, offered_levels
        protectable = [m for m in apps.get_models() if offered_levels(m)]
        self.assertGreater(len(protectable), 20)
        self.assertEqual([], [m._meta.label for m in protectable if not issubclass(m, TracedRow)])
        heard = [m._meta.label for m in protectable if _at_removal in pre_delete._live_receivers(m)[0]]
        self.assertEqual(sorted(m._meta.label for m in protectable), sorted(heard))

    def test_no_other_table_loses_its_direct_deletion(self):
        from django.db.models.signals import pre_delete

        from wama.common.models import Notification
        from wama.common.services.protection import _at_removal
        self.assertNotIn(_at_removal, pre_delete._live_receivers(Notification)[0])

    def test_a_dataset_is_hidden_from_a_list_like_any_row(self):
        from wama.common.models import Manifest
        from wama.common.services.protection_context import scope
        from wama.tool_api import execute_tool
        row = Manifest.objects.create(manifest_kind='dataset', key='private-cohort', name='Private cohort',
                                      owner=self.owner, body={})
        for level in ('', SENSITIVE):
            set_level(self.owner, row, level)
            with self.subTest(level=level), scope(reader='third_party'):
                self.assertEqual(not level, 'rivate cohort' in str(execute_tool('list_datasets', {}, self.owner)))

    def test_a_notification_about_it_does_not_name_it_to_a_distant_model(self):
        from wama.common.services.protection_context import scope
        from wama.common.utils.notifications import notify_in_app
        from wama.tool_api import execute_tool
        card = _card(self.owner, name='private-visit.png')
        notify_in_app([self.owner], 'job_failed', 'private-visit.png a échoué', 'détail intime', app='converter', item=card)
        set_level(self.owner, card, SENSITIVE)
        for reader in ('', 'third_party'):
            with self.subTest(reader=reader), scope(reader=reader):
                text = str(execute_tool('list_my_notifications', {}, self.owner))
                self.assertEqual(not reader, 'private-visit' in text)
                self.assertEqual(not reader, 'intime' in text)

    def test_a_locked_discussion_of_the_page_does_not_go_on_a_channel(self):
        from wama.common.models import Conversation
        from wama.common.services import assistant_engine, conversation_store
        born_there = Conversation.objects.create(user=self.owner, surface='discord', thread_key='d')
        for thread, goes_on in ((self.thread, False), (born_there, True)):
            set_level(self.owner, thread, LOCKED)
            with (self.subTest(born=thread.surface), mock.patch.object(conversation_store, 'thread', return_value=thread),
                  mock.patch.object(assistant_engine, 'run_assistant_turn', return_value={'response': '', 'tool_steps': []}) as asked):
                assistant_engine.conversation_turn(self.owner, 'suite', surface='discord')
                self.assertEqual(goes_on, asked.called)

    def test_copying_the_locked_card_of_another_gives_no_right_to_pass_it_on(self):
        from wama.common.services import card_transfer, sharing
        from wama.converter.models import ConversionJob
        third = User.objects.create_user('prot_third', password='x')
        source = _card(self.owner)
        copy = _copy_of(source, self.other)
        set_level(self.owner, source, LOCKED)
        for gesture in (lambda: sharing.share_with_person(self.other, copy, ConversionJob, third, consent=True),
                        lambda: card_transfer._consent(self.other, [copy], third, True)):
            with self.assertRaises(sharing.RefusDePartage) as said:
                gesture()
            self.assertIn("n'est pas à vous", str(said.exception))
        mine = _copy_of(source, self.owner)
        sharing.share_with_person(self.owner, mine, ConversionJob, third, consent=True)

    def test_a_lifted_lock_does_not_lift_what_is_marked_higher_later(self):
        source = _card(self.owner)
        result = _copy_of(source, self.owner)
        set_level(self.owner, source, LOCKED)
        set_level(self.owner, result, '')
        self.assertEqual('', level_of(result))
        set_level(self.owner, source, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(result))

    def test_a_text_written_into_an_existing_card_brings_its_protection(self):
        from wama import tool_api
        from wama.common.services.protection_context import scope
        from wama.common.utils.read_trace import rows_saved
        long_text = 'un texte assez long, rédigé par le modèle depuis la discussion'
        lot = _lot(self.owner)
        set_level(self.owner, self.thread, SENSITIVE)
        for argument, wanted in (('mp4', ''), (long_text, SENSITIVE)):
            card = _card(self.owner, lot)
            with self.subTest(argument=argument[:10]), scope(self.thread), rows_saved() as saved:
                type(card).objects.get(pk=card.pk).save()
                lot.save()
                tool_api._tie_written('update_item_settings', {'settings': {'x': argument}}, {}, saved, self.owner)
            self.assertEqual(wanted, level_of(card))
        self.assertEqual('', level_of(lot), 'un contenant ne devient pas une donnée')


class WhatTheSecondReadingFoundTest(_People):
    """Ce qu'une seconde relecture à neuf a trouvé (2026-12-29)."""

    def _home_file(self, app='converter', name='secret.png'):
        return f'users/{self.owner.pk}/{app}/input/{name}'

    def _asset(self, path, owner=None):
        from wama.media_library.models import UserAsset
        return UserAsset.objects.create(user=owner or self.owner, name='photo', asset_type='image', file=path)

    def _drawn_from(self, path, owner=None):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        card = _card(owner or self.owner)
        lineage.record(card, relation=LineageLink.RELATION_INPUT, path=path)
        return card

    def test_a_picture_looked_at_does_not_travel_beside_a_refusal(self):
        from wama import tool_api
        from wama.common.services.protection_context import scope
        card, attached = _card(self.owner), ['an earlier picture']

        def look(user, item_id):
            type(card).objects.get(pk=item_id)
            tool_api._attached_pictures.get().append('the picture')
            return {'picture': 'shown'}
        with mock.patch.dict(tool_api.TOOL_REGISTRY, {'get_item_preview': look}):
            for level, reader in (('', 'third_party'), (SENSITIVE, ''), (LOCKED, 'third_party'), (SENSITIVE, 'third_party')):
                set_level(self.owner, card, level)
                del attached[1:]
                with self.subTest(level=level, reader=reader), scope(reader=reader), tool_api.pictures_shown(attached):
                    tool_api.execute_tool('get_item_preview', {'item_id': card.pk}, self.owner)
                self.assertEqual(2 if not (level and reader) else 1, len(attached))

    def test_a_card_made_from_the_asset_of_a_protected_card_is_protected(self):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        source = _card(self.owner)
        asset = self._asset(self._home_file())
        lineage.record(asset, relation=LineageLink.RELATION_ASSET, source=source)
        set_level(self.owner, source, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(self._drawn_from(asset.file.name)))

    def test_a_card_made_from_the_input_of_a_protected_card_is_protected_even_once_it_is_gone(self):
        path = self._home_file()
        source = _card(self.owner)
        type(source).objects.filter(pk=source.pk).update(input_file=path)
        source.refresh_from_db()
        drawn = self._drawn_from(path)
        set_level(self.owner, source, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(drawn))
        source.delete()
        self.assertEqual(SENSITIVE, level_of(drawn))

    def test_the_copy_of_a_recipient_does_not_protect_the_original(self):
        path = self._home_file()
        copy, source = _card(self.other), _card(self.owner)
        type(source).objects.filter(pk__in=[source.pk, copy.pk]).update(input_file=path)
        drawn = self._drawn_from(path)
        set_level(self.other, copy, SENSITIVE)
        self.assertEqual('', level_of(drawn))

    def test_a_program_without_a_person_neither_lifts_nor_passes_on(self):
        from wama.common.services import card_transfer, mcp_server, sharing
        from wama.common.services.protection_context import without_a_person
        from wama.converter.models import ConversionJob
        card = _card(self.owner)
        set_level(self.owner, card, LOCKED)
        answer = mcp_server.call(self.owner, 'set_item_protection', {'family': 'converter', 'ids': [card.pk], 'level': ''})
        self.assertIn('dans WAMA', answer['error'])
        self.assertEqual(LOCKED, level_of(card))
        with without_a_person():
            for gesture in (lambda: sharing.share_with_person(self.owner, card, ConversionJob, self.other, consent=True),
                            lambda: card_transfer._consent(self.owner, [card], self.other, True)):
                with self.assertRaises(sharing.RefusDePartage):
                    gesture()
            set_level(self.owner, card, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(card), 'protéger davantage reste possible')

    def test_a_protection_kept_from_a_gone_source_survives_a_change_of_inputs(self):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        asset = self._asset(self._home_file('media_library'))
        set_level(self.owner, asset, SENSITIVE)
        drawn = self._drawn_from(asset.file.name)
        asset.delete()
        lineage.replace_sources(drawn, LineageLink.RELATION_INPUT, {('users/1/converter/input/other.png', 'input.app')})
        self.assertEqual(SENSITIVE, level_of(drawn))

    def test_the_copy_of_a_freed_card_is_free(self):
        from wama.common.services import lineage
        path = self._home_file('media_library')
        asset = self._asset(path)
        set_level(self.owner, asset, SENSITIVE)
        freed = self._drawn_from(path)
        set_level(self.owner, freed, '')
        copy = self._drawn_from(path)
        self.assertEqual(SENSITIVE, level_of(copy))
        lineage.card_born(copy, freed, user=self.owner)
        self.assertEqual('', level_of(copy))

    def test_filing_an_element_of_the_system_protects_it_for_nobody_else(self):
        from wama.common.models import Binder, BinderEntry, Manifest
        system = Manifest.objects.create(manifest_kind='dataset', key='system-set', name='System set')
        binder = Binder.objects.create(user=self.other, name='Mine')
        BinderEntry.objects.create(binder=binder, family='datasets', element_id=str(system.pk))
        set_level(self.other, binder, LOCKED)
        self.assertEqual('', level_of(system))

    def test_leaving_one_binder_marks_only_what_that_binder_protected(self):
        from wama.common.models import Binder, BinderEntry, ElementProtection
        from wama.common.services import binders
        card = _card(self.owner)
        held, plain = (Binder.objects.create(user=self.owner, name=n) for n in ('Held', 'Plain'))
        for binder in (held, plain):
            BinderEntry.objects.create(binder=binder, family='converter', element_id=str(card.pk))
        set_level(self.owner, held, LOCKED)
        coords = [('converter', 'element', str(card.pk))]
        binders.unfile(self.owner, plain.pk, coords)
        self.assertFalse(ElementProtection.objects.filter(object_type='ConversionJob', object_id=str(card.pk)).exists())
        binders.unfile(self.owner, held.pk, coords)
        self.assertEqual(LOCKED, level_of(card))

    def test_a_number_that_is_not_an_id_asks_for_nobody(self):
        from wama.common.services.protected_reading import _asks_for, _Item
        card, lot = _card(self.owner), _lot(self.owner)
        for obj, args, wanted in ((card, {'limit': card.pk}, False), (card, {'item_id': card.pk}, True),
                                  (card, {'ids': [card.pk]}, True), (card, {'batch_id': card.pk}, False),
                                  (lot, {'batch_id': lot.pk}, True), (lot, {'item_id': lot.pk}, False)):
            with self.subTest(args=args):
                self.assertEqual(wanted, _asks_for(args, _Item(obj, LOCKED)))

    def test_a_gesture_on_a_file_it_was_not_shown_leaves_the_turn_free(self):
        from wama.common.services import protected_reading
        from wama.common.services.protection_context import current, scope
        path = self._home_file('media_library')
        set_level(self.owner, self._asset(path), SENSITIVE)
        for reader, wanted in (('third_party', ''), ('', SENSITIVE)):
            with self.subTest(reader=reader), scope(reader=reader):
                protected_reading.guarded('add_to_converter', {'file_path': path}, lambda: {'item_id': 0}, changes=True)
                self.assertEqual(wanted, current())

    def test_the_reading_list_holds_the_files_that_no_field_carries(self):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        from wama.common.services.protected_files import protected_paths
        card, rendered = _card(self.owner), f'users/{self.owner.pk}/temp/rendered.txt'
        lineage.record(None, relation=LineageLink.RELATION_OUTPUT, source=card, derived_path=rendered)
        self.assertNotIn(rendered, protected_paths())
        set_level(self.owner, card, LOCKED)
        self.assertEqual(LOCKED, protected_paths().get(rendered))

    def test_a_path_written_otherwise_is_the_same_file(self):
        import os

        from django.conf import settings

        from wama.common.services.protection import level_of_path
        path = self._home_file('media_library', 'Secret.png')
        full = os.path.join(settings.MEDIA_ROOT, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, 'wb') as handle:
            handle.write(b'x')
        self.addCleanup(os.remove, full)
        set_level(self.owner, self._asset(path), SENSITIVE)
        folder = os.path.dirname(path)
        for written in (path, f'{folder}//Secret.png', f'{folder}/../input/Secret.png', path.replace('/', '\\')):
            with self.subTest(written=written):
                self.assertEqual(SENSITIVE, level_of_path(written))

    def test_a_notification_and_a_line_two_keys_away_stay_hidden_from_the_development_surface(self):
        from wama.common.services import dev_tools
        from wama.common.utils.notifications import notify_in_app
        type(self.owner).objects.filter(pk=self.owner.pk).update(is_superuser=True, is_staff=True)
        self.owner.refresh_from_db()
        card = _card(self.owner)
        notify_in_app([self.owner], 'job_failed', 'nom intime', 'détail', app='converter', item=card)
        asked = {'table': 'common.Notification', 'fields': 'title'}
        self.assertEqual(1, dev_tools.call(self.owner, 'dev_db_query', asked)['count'])
        set_level(self.owner, card, LOCKED)
        self.assertEqual(0, dev_tools.call(self.owner, 'dev_db_query', asked)['count'])

    def test_the_mark_of_a_gone_element_is_kept_only_for_what_was_drawn_from_it(self):
        from wama.common.models import ElementProtection
        from wama.common.services.protection import forget_the_dead
        alone, source = _card(self.owner), _card(self.owner)
        result = _copy_of(source, self.owner)
        for card in (alone, source):
            set_level(self.owner, card, LOCKED)
        keys = [str(alone.pk), str(source.pk)]
        alone.delete()
        source.delete()
        self.assertEqual(1, forget_the_dead())
        self.assertEqual([keys[1]], list(ElementProtection.objects.values_list('object_id', flat=True)))
        self.assertEqual(LOCKED, level_of(result))

    def test_a_studio_function_hands_its_protection_on(self):
        from wama.common.services.protection import level_of_path
        from wama.studio.tasks import _note_drawn_file
        path, drawn = self._home_file('media_library'), f'users/{self.owner.pk}/studio/output/x.png'
        set_level(self.owner, self._asset(path), SENSITIVE)
        _note_drawn_file(drawn, {'image': path}, 'cut_out', self.owner)
        self.assertEqual(SENSITIVE, level_of_path(drawn))

    # ── Une troisième relecture, le même jour ──

    def _fed(self, path, owner=None, **fields):
        card = _card(owner or self.owner)
        type(card).objects.filter(pk=card.pk).update(input_file=path, **fields)
        card.refresh_from_db()
        return card

    def test_a_second_card_on_the_same_file_is_protected_and_stays_so(self):
        path = self._home_file()
        source, second = self._fed(path), self._fed(path)
        set_level(self.owner, source, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(second))
        source.delete()
        self.assertEqual(SENSITIVE, level_of(second))

    def test_the_second_card_does_not_protect_the_first(self):
        path = self._home_file()
        source, second = self._fed(path), self._fed(path)
        set_level(self.owner, second, SENSITIVE)
        self.assertEqual('', level_of(source))

    def test_a_result_belongs_to_the_card_that_made_it_even_when_an_older_one_reads_it(self):
        path = f'users/{self.owner.pk}/converter/output/made.png'
        older = self._fed(path)
        maker = self._fed('', output_file=path)
        set_level(self.owner, maker, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(older))
        set_level(self.owner, maker, '')
        set_level(self.owner, older, SENSITIVE)
        self.assertEqual('', level_of(maker))

    def test_a_card_that_takes_up_a_freed_file_keeps_its_protection(self):
        from django.utils import timezone

        from wama.common.models import LineageLink, ReleasedFile
        from wama.common.services import lineage
        path = self._home_file()
        source = self._fed(path)
        set_level(self.owner, source, SENSITIVE)
        lineage.record(None, relation=LineageLink.RELATION_RELEASED, source=source, derived_path=path)
        note = ReleasedFile.objects.create(path=path, user=self.owner, released_at=timezone.now())
        source.delete()
        taken = self._fed(path)
        self.assertEqual(SENSITIVE, level_of(taken))
        note.delete()
        self.assertEqual(SENSITIVE, level_of(taken))

    def test_the_card_of_another_account_does_not_protect_the_file_of_its_owner(self):
        from wama.common.services.protection import level_of_path
        path = self._home_file()
        card, copy = self._fed(path), self._fed(path, owner=self.other)
        set_level(self.other, copy, SENSITIVE)
        self.assertEqual('', level_of_path(path))
        set_level(self.owner, card, LOCKED)
        self.assertEqual(LOCKED, level_of_path(path))

    def test_the_reading_list_reads_every_bearer_of_a_file(self):
        from wama.common.services.protected_files import protected_paths
        path = self._home_file()
        first, second, third = (self._fed(path, owner=o) for o in (self.other, self.owner, self.other))
        for card in (first, second, third):
            with self.subTest(card=card.pk):
                set_level(card.user, card, SENSITIVE)
                self.assertEqual(SENSITIVE, protected_paths().get(path))
                set_level(card.user, card, '')

    def test_a_memory_follows_a_discussion_protected_after_it(self):
        from wama.common.memory.store import remember
        from wama.common.models import Conversation, MemoryItem
        thread = Conversation.objects.create(user=self.owner, surface='web', thread_key='late')
        memory = remember('Un souvenir du fil', kind=MemoryItem.KIND_EPISODIC, provenance=MemoryItem.PROV_ASSISTANT,
                          user=self.owner, source_app='assistant', source_object_type='conversation',
                          source_object_id=thread.pk, embed=False)
        self.assertEqual('', level_of(memory))
        set_level(self.owner, thread, SENSITIVE)
        self.assertEqual(SENSITIVE, level_of(memory))

    def test_a_replaced_input_still_protects_what_it_already_gave(self):
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        asset = self._asset(self._home_file('media_library'))
        set_level(self.owner, asset, SENSITIVE)
        done, waiting = self._drawn_from(asset.file.name), self._drawn_from(asset.file.name)
        type(done).objects.filter(pk=done.pk).update(output_file=f'users/{self.owner.pk}/converter/output/r.png', status='SUCCESS')
        done.refresh_from_db()
        for card in (done, waiting):
            lineage.replace_sources(card, LineageLink.RELATION_INPUT, {('users/1/temp/other.png', 'input.temp')})
        self.assertEqual((SENSITIVE, ''), (level_of(done), level_of(waiting)))

    def test_an_error_raised_over_a_protected_work_is_not_quoted(self):
        from wama.common.services import protected_reading
        from wama.common.services.protection_context import scope
        card = _card(self.owner, name='nom intime.png')

        def breaks():
            type(card).objects.get(pk=card.pk)
            raise FileNotFoundError('nom intime.png')
        with scope(reader='third_party'), self.assertRaises(FileNotFoundError):
            protected_reading.guarded('describe', {}, breaks, changes=False)
        set_level(self.owner, card, SENSITIVE)
        with scope(reader='third_party'):
            answer = protected_reading.guarded('describe', {}, breaks, changes=False)
        self.assertNotIn('intime', str(answer))
        self.assertTrue(answer['error'])

    def test_the_yes_of_a_program_in_the_chat_of_the_api_is_nobodys(self):
        from rest_framework.authtoken.models import Token
        from rest_framework.test import APIClient

        from wama.common.services.protection_context import a_person_decides, agreed, may_read, scope
        seen = []

        def turn(*args, **kwargs):
            with scope(reader='third_party'), agreed():
                seen.append((a_person_decides(), may_read(LOCKED)))
            return {'response': 'ok'}
        for token, wanted in ((None, (True, True)), (Token.objects.create(user=self.owner), (False, False))):
            client = APIClient()
            client.force_authenticate(self.owner, token=token)
            for more, brick in (({}, 'conversation_turn'), ({'history': []}, 'run_assistant_turn')):
                with self.subTest(token=bool(token), brick=brick), \
                        mock.patch(f'wama.common.services.assistant_engine.{brick}', turn):
                    client.post('/api/v1/assistant/chat/', {'message': 'oui', **more}, format='json')
                    self.assertEqual(wanted, seen.pop())
