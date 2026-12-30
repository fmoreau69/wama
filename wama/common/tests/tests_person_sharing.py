"""PARTAGE À UNE PERSONNE + PRÉVENIR CELUI QUI REÇOIT (N1) — 2026-10-06.

Question de Fabien : *« on ne peut pas partager à un utilisateur seul »*. Exact : `ScopedVisibility`
n'offre que privé / unité / projet / public. La réponse était dessinée (`WAMA_COLLABORATION §2.1`,
§4.3, §4.5) : une ligne `ObjectGrant` à la personne, lue par `scoped_visible_q` EN EXTENSION de ses
portées. Ces tests éprouvent que la personne VOIT (par le filtre des vraies vues), que personne
d'autre ne voit, que le retrait défait ce que le partage a fait — aux deux niveaux, élément et
lot —, et que le destinataire est prévenu.
"""
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

from wama.common.models import (Notification, ObjectGrant, OrgUnit, Project, ProjectMembership,
                                ScopedVisibility)
from wama.common.services.share_removal import request_unshare
from wama.common.services.sharing import (RefusDePartage, partager, persons_of, share_with_person,
                                          shares_overview)

User = get_user_model()


def _use(person, obj):
    """`person` se SERT de `obj` (un téléchargement, au journal des faits `RunOutcome`) : c'est ce
    qui fait DEMANDER son accord avant de le lui reprendre (2026-12-23, `share_removal.used_by`) ;
    sans usage, le partage se retire aussitôt."""
    from wama.common.models import RunOutcome
    RunOutcome.objects.create(app=obj._meta.app_label, object_type=type(obj).__name__,
                              object_id=obj.pk, user=person, signal='telecharge')


def _consent_to_unshare(person) -> int:
    """`person` accepte les demandes de retrait d'un partage qui l'attendent ; rend leur nombre."""
    from wama.common.services.access_requests import answer_any
    rows = list(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_UNSHARE, beneficiary=person,
                                           state=ObjectGrant.STATE_OFFERED))
    for row in rows:
        answer_any(person, row, True)
    return len(rows)


def _unshare_with_consent(owner, target, person) -> dict:
    """« Retirer » le partage de `person` sur `target` — le geste du propriétaire, puis l'ACCORD de
    la personne (2026-12-23, décision de Fabien : « l'accord aussi pour Retirer le partage »)."""
    from wama.common.services.access_requests import answer_any
    _use(person, target)
    report = request_unshare(owner, target, _job_model(), persons=[person])
    row = ObjectGrant.objects.get(level=ObjectGrant.LEVEL_UNSHARE, beneficiary=person,
                                  state=ObjectGrant.STATE_OFFERED, object_id=target.pk,
                                  object_type=target._meta.label)
    answer_any(person, row, True)
    return report


def _batch(user, total=1):
    from wama.converter.models import ConversionBatch
    return ConversionBatch.objects.create(user=user, total=total)


def _job(user, batch=None, name='witness.png'):
    from wama.converter.models import ConversionJob
    return ConversionJob.objects.create(user=user, input_filename=name, batch=batch)


def _job_model():
    from wama.converter.models import ConversionJob
    return ConversionJob


class _WitnessedStop:
    """Le temps du bloc, la fabrique rend `watched` (une copie de la déclaration du converter qui
    porte un témoin d'`on_stop`) ; rend le témoin. La déclaration est figée : on ne peut pas
    remplacer son crochet en place."""

    def __init__(self, item_views, watched, witness):
        from unittest import mock
        real = item_views.declaration_for
        self.patch = mock.patch.object(
            item_views, 'declaration_for',
            side_effect=lambda model: watched if model is _job_model() else real(model))
        self.witness = witness

    def __enter__(self):
        self.patch.__enter__()
        return self.witness

    def __exit__(self, *exc):
        return self.patch.__exit__(*exc)


def _sees(user, obj) -> bool:
    return type(obj).objects.visible_to(user).filter(pk=obj.pk).exists()


class SharingWithAPersonTest(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user('ps_owner', password='x', email='owner@ex.org')
        self.bob = User.objects.create_user('ps_bob', password='x', email='bob@ex.org')
        self.third = User.objects.create_user('ps_third', password='x')

    def test_a_private_element_shared_with_a_person_is_visible_to_them_only(self):
        batch = _batch(self.owner)
        job = _job(self.owner, batch=batch)
        self.assertFalse(_sees(self.bob, job))
        share_with_person(self.owner, job, _job_model(), self.bob)
        job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, job.visibility,
                         "un partage nominatif ne touche pas la portée")
        self.assertTrue(_sees(self.bob, job))
        self.assertTrue(_sees(self.bob, batch), "sans son lot, la card n'est pas dans la file")
        self.assertFalse(_sees(self.third, job))
        self.assertFalse(_sees(self.third, batch))

    def test_sharing_a_whole_batch_with_a_person_covers_its_elements(self):
        batch = _batch(self.owner, total=2)
        jobs = [_job(self.owner, batch=batch, name=f'{i}.png') for i in range(2)]
        share_with_person(self.owner, batch, _job_model(), self.bob, nature='lot')
        self.assertTrue(_sees(self.bob, batch))
        self.assertTrue(all(_sees(self.bob, j) for j in jobs), "un lot partagé ne s'affiche pas vide")

    def test_the_recipient_is_notified(self):
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob)
        note = Notification.objects.get(recipient=self.bob, kind='share_received')
        self.assertIn('ps_owner', note.title)
        self.assertEqual(str(job.pk), note.object_id)
        self.assertFalse(Notification.objects.filter(recipient=self.third).exists())

    def test_collaboration_is_given_only_by_its_mode(self):
        from wama.common.utils.scoping import can_edit
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob, 'read')
        self.assertFalse(can_edit(self.bob, job))
        share_with_person(self.owner, job, _job_model(), self.bob, 'collaborate')
        self.assertTrue(can_edit(self.bob, job))
        self.assertTrue(_sees(self.bob, job))

    def test_changing_the_mode_keeps_the_previous_line_as_memory(self):
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob, 'read')
        share_with_person(self.owner, job, _job_model(), self.bob, 'collaborate')
        lines = ObjectGrant.objects.filter(object_type=job._meta.label, object_id=job.pk,
                                           beneficiary=self.bob)
        self.assertEqual({('read', 'revoked'), ('collaborate', 'granted')},
                         set(lines.values_list('level', 'state')))
        self.assertEqual(['collaborate'], [p['mode']['key'] for p in persons_of(job)])

    def test_sharing_twice_in_the_same_mode_changes_nothing_the_second_time(self):
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob)
        share_with_person(self.owner, job, _job_model(), self.bob)
        self.assertEqual(1, ObjectGrant.objects.filter(object_type=job._meta.label,
                                                       object_id=job.pk).count())

    def test_a_pending_request_becomes_the_grant(self):
        """La demande ET le droit sont la même ligne (§4.3)."""
        job = _job(self.owner)
        request = ObjectGrant.objects.create(object_type=job._meta.label, object_id=job.pk,
                                             beneficiary=self.bob, level='collaborate')
        share_with_person(self.owner, job, _job_model(), self.bob, 'collaborate')
        request.refresh_from_db()
        self.assertEqual(ObjectGrant.STATE_GRANTED, request.state)
        self.assertEqual(self.owner, request.granted_by)

    def test_refusals(self):
        job = _job(self.owner)
        with self.assertRaises(RefusDePartage):
            share_with_person(self.third, job, _job_model(), self.bob)       # pas le propriétaire
        with self.assertRaises(RefusDePartage):
            share_with_person(self.owner, job, _job_model(), self.owner)     # soi-même
        with self.assertRaises(RefusDePartage):
            share_with_person(self.owner, job, _job_model(), self.bob, 'own')    # pas un mode
        self.assertFalse(_sees(self.bob, job))

    def test_an_expired_line_no_longer_shows_the_element(self):
        from datetime import timedelta
        from django.utils import timezone
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob)
        ObjectGrant.objects.filter(beneficiary=self.bob).update(
            expires_at=timezone.now() - timedelta(minutes=1))
        self.assertFalse(_sees(self.bob, job))


class UnsharingAPersonTest(TestCase):

    def setUp(self):
        self.owner = User.objects.create_user('pu_owner', password='x')
        self.bob = User.objects.create_user('pu_bob', password='x')

    def test_unsharing_is_asked_then_hides_the_element_and_its_batch_and_names_who_agreed(self):
        """2026-12-23 : retirer un partage en vigueur se DEMANDE ; il reste en place jusqu'à l'accord."""
        batch = _batch(self.owner)
        job = _job(self.owner, batch=batch)
        share_with_person(self.owner, job, _job_model(), self.bob)
        _use(self.bob, job)
        report = request_unshare(self.owner, job, _job_model(), persons=[self.bob])
        self.assertTrue(report['unshare_requested'])
        self.assertEqual(0, report['withdrawn'])
        self.assertTrue(_sees(self.bob, job), "rien ne se retire avant son accord")
        self.assertTrue(Notification.objects.filter(recipient=self.bob,
                                                    kind='removal_requested').exists())
        self.assertTrue([p for p in persons_of(job) if p['unshare_pending']])
        from wama.common.services.access_requests import answer_any
        answer_any(self.bob, ObjectGrant.objects.get(level=ObjectGrant.LEVEL_UNSHARE), True)
        self.assertFalse(_sees(self.bob, job))
        self.assertFalse(_sees(self.bob, batch), "le lot couvert part avec l'élément")
        note = Notification.objects.get(recipient=self.owner, kind='removal_answered')
        self.assertIn('pu_bob', note.title)
        self.assertIn('accepté', note.title)

    def test_an_offer_not_yet_answered_is_withdrawn_at_once(self):
        job = _job(self.owner)
        ObjectGrant.objects.create(object_type=job._meta.label, object_id=job.pk, beneficiary=self.bob,
                                   level='read', offered=True, state=ObjectGrant.STATE_OFFERED,
                                   granted_by=self.owner)
        report = request_unshare(self.owner, job, _job_model(), persons=[self.bob])
        self.assertEqual(1, report['withdrawn'])
        self.assertFalse(report['unshare_requested'])
        self.assertFalse(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_UNSHARE).exists())

    def test_a_refusal_goes_to_an_administrator_who_decides_and_is_named(self):
        from wama.common.services.access_requests import answer_any
        admin = User.objects.create_superuser('pu_admin', password='x')
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob)
        _use(self.bob, job)
        request_unshare(self.owner, job, _job_model(), persons=[self.bob])
        row = ObjectGrant.objects.get(level=ObjectGrant.LEVEL_UNSHARE)
        answer_any(self.bob, row, False)
        row.refresh_from_db()
        self.assertEqual(ObjectGrant.STATE_REQUESTED, row.state)
        self.assertIsNotNone(row.answered_at, "le passage à l'arbitre est daté : son délai en part")
        self.assertTrue(_sees(self.bob, job))
        answer_any(admin, row, True)
        self.assertFalse(_sees(self.bob, job))
        told = Notification.objects.get(recipient=self.bob, kind='access_revoked')
        self.assertIn('pu_admin', told.body)
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind='removal_answered',
                                                    title__contains='pu_admin').exists())

    def test_the_batch_stays_while_another_element_is_still_shared(self):
        batch = _batch(self.owner, total=2)
        first, second = _job(self.owner, batch=batch, name='1.png'), _job(self.owner, batch=batch,
                                                                        name='2.png')
        share_with_person(self.owner, first, _job_model(), self.bob)
        share_with_person(self.owner, second, _job_model(), self.bob)
        _unshare_with_consent(self.owner, first, self.bob)
        self.assertFalse(_sees(self.bob, first))
        self.assertTrue(_sees(self.bob, second))
        self.assertTrue(_sees(self.bob, batch))

    def test_revoking_the_batch_line_revokes_its_elements(self):
        """Le geste de « Mes partages » (une ligne par entrée) : il défait les deux niveaux."""
        from wama.common.services.access_requests import revoke
        batch = _batch(self.owner, total=2)
        jobs = [_job(self.owner, batch=batch, name=f'{i}.png') for i in range(2)]
        share_with_person(self.owner, batch, _job_model(), self.bob, nature='lot',
                          surface='converter')
        line = ObjectGrant.objects.get(object_type=batch._meta.label, object_id=batch.pk)
        revoke(self.owner, line)
        self.assertFalse(any(_sees(self.bob, j) for j in jobs))

    def test_only_the_owner_unshares(self):
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob)
        with self.assertRaises(RefusDePartage):
            request_unshare(self.bob, job, _job_model(), persons=[self.bob])
        self.assertTrue(_sees(self.bob, job))


class ProjectMembersAreNotifiedTest(TestCase):
    """N1 pour une PORTÉE : les membres d'un projet sont prévenus ; une unité, non (§5.2)."""

    def setUp(self):
        self.owner = User.objects.create_user('pn_owner', password='x')
        self.member = User.objects.create_user('pn_member', password='x')
        self.project = Project.objects.create(code='PN_T', name='Projet témoin')
        for u in (self.owner, self.member):
            ProjectMembership.objects.create(project=self.project, user=u)

    def test_members_are_notified_once_when_the_element_enters_the_project(self):
        job = _job(self.owner)
        partager(self.owner, job, ScopedVisibility.VIS_PROJECT, project_id=self.project.id)
        partager(self.owner, job, ScopedVisibility.VIS_PROJECT, project_id=self.project.id)
        self.assertEqual(1, Notification.objects.filter(recipient=self.member,
                                                        kind='share_received').count())
        self.assertFalse(Notification.objects.filter(recipient=self.owner,
                                                     kind='share_received').exists())

    def test_a_unit_share_notifies_nobody(self):
        unit = OrgUnit.objects.create(code='PN_U', name='Labo PN', unit_type='labo')
        profile = self.owner.profile
        profile.org_entity_code = 'PN_U'
        profile.save(update_fields=['org_entity_code'])
        partager(self.owner, _job(self.owner), ScopedVisibility.VIS_UNIT, org_unit_id=unit.id)
        self.assertFalse(Notification.objects.filter(kind='share_received').exists())


class ScopeShareIsDatedTest(TestCase):
    """« Depuis quand » pour une PORTÉE aussi (Fabien, 2026-10-06 : *« autant rester homogène »*) :
    une ligne sans bénéficiaire, mémoire datée — jamais lue pour décider qui voit."""

    def setUp(self):
        self.owner = User.objects.create_user('sd_owner', password='x')
        self.bob = User.objects.create_user('sd_bob', password='x')

    def _lines(self, obj):
        return ObjectGrant.objects.filter(object_type=obj._meta.label, object_id=obj.pk,
                                          beneficiary__isnull=True)

    def test_a_scope_share_is_dated_and_reapplying_it_keeps_the_date(self):
        from wama.common.services.sharing import scope_since
        job = _job(self.owner)
        self.assertIsNone(scope_since(job))
        partager(self.owner, job, ScopedVisibility.VIS_PUBLIC)
        first = scope_since(job)
        self.assertIsNotNone(first)
        partager(self.owner, job, ScopedVisibility.VIS_PUBLIC)
        self.assertEqual(first, scope_since(job))
        self.assertEqual(1, self._lines(job).count())

    def test_changing_the_scope_or_going_private_keeps_the_memory(self):
        from wama.common.services.sharing import scope_since
        project = Project.objects.create(code='SD_P', name='Projet SD')
        ProjectMembership.objects.create(project=project, user=self.owner)
        job = _job(self.owner)
        partager(self.owner, job, ScopedVisibility.VIS_PUBLIC)
        partager(self.owner, job, ScopedVisibility.VIS_PROJECT, project_id=project.id)
        partager(self.owner, job, ScopedVisibility.VIS_PRIVATE)
        self.assertIsNone(scope_since(job))
        self.assertEqual([('public', 'revoked'), ('project', 'revoked')],
                         list(self._lines(job).order_by('created_at')
                              .values_list('visibility', 'state')))

    def test_a_batch_share_dates_the_batch_and_its_elements(self):
        from wama.common.services.sharing import partager_lot, scope_since
        batch = _batch(self.owner, total=2)
        jobs = [_job(self.owner, batch=batch, name=f'{i}.png') for i in range(2)]
        partager_lot(self.owner, batch, _job_model(), ScopedVisibility.VIS_PUBLIC)
        for obj in [batch, *jobs]:
            obj.refresh_from_db()
            self.assertIsNotNone(scope_since(obj))

    def test_a_scope_line_is_neither_a_person_nor_a_right(self):
        job = _job(self.owner)
        partager(self.owner, job, ScopedVisibility.VIS_PUBLIC)
        self.assertEqual([], persons_of(job))
        partager(self.owner, job, ScopedVisibility.VIS_PRIVATE)
        self.assertFalse(_sees(self.bob, job), "la ligne de portée ne fait voir à personne")

    def test_a_share_older_than_the_dating_has_no_invented_date(self):
        from wama.common.services.sharing import scope_since
        job = _job(self.owner)
        type(job).objects.filter(pk=job.pk).update(visibility=ScopedVisibility.VIS_PUBLIC)
        job.refresh_from_db()
        self.assertIsNone(scope_since(job))


class PersonSharingSurfacesTest(TestCase):
    """La route, la page « Partages » et la pastille de la card."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import GROUP_PREFIX
        self.owner = User.objects.create_user('pv_owner', password='x')
        self.bob = User.objects.create_user('pv_bob', password='x', email='pv_bob@ex.org')
        for role in ('communication', 'recherche', 'ingenierie', 'administratif'):
            g, _ = Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')
            self.owner.groups.add(g)
        self.client.force_login(self.owner)

    def test_the_route_shares_with_a_person_named_by_email_and_revokes(self):
        job = _job(self.owner, batch=_batch(self.owner))
        url = reverse('common:api_partage', args=['converter', 'element', job.id])
        rep = self.client.post(url, {'person': 'PV_BOB@ex.org', 'mode': 'read'})
        self.assertEqual(200, rep.status_code, rep.content[:300])
        self.assertEqual(['pv_bob'], [p['name'] for p in rep.json()['persons']])
        self.assertTrue(_sees(self.bob, job))
        self.assertEqual(['pv_bob'], [p['name'] for p in self.client.get(url).json()['etat']['persons']])
        # « retirer » DEMANDE l'accord (2026-12-23 au soir) de qui s'en est servi : la pastille dit
        # « retrait demandé ».
        _use(self.bob, job)
        rep = self.client.post(url, {'revoke_person': self.bob.pk}).json()
        self.assertTrue(rep['unshare_requested'])
        self.assertEqual([True], [p['unshare_pending'] for p in rep['persons']])
        self.assertTrue(_sees(self.bob, job))
        self.assertEqual(1, _consent_to_unshare(self.bob))
        self.assertFalse(_sees(self.bob, job))

    def test_the_route_rejects_an_unknown_person_with_a_reason(self):
        job = _job(self.owner)
        url = reverse('common:api_partage', args=['converter', 'element', job.id])
        rep = self.client.post(url, {'person': 'nobody-here'})
        self.assertEqual(400, rep.status_code)
        self.assertIn('aucun compte', rep.json()['reason'])

    def test_unsharing_everything_from_the_shares_page_removes_the_persons_too(self):
        job = _job(self.owner, batch=_batch(self.owner))
        share_with_person(self.owner, job, _job_model(), self.bob)
        _use(self.bob, job)
        url = reverse('common:api_partage', args=['converter', 'element', job.id])
        rep = self.client.post(url, {'visibility': 'private', 'unshare_persons': '1'})
        self.assertEqual(200, rep.status_code, rep.content[:300])
        self.assertTrue(rep.json()['unshare_requested'])
        self.assertTrue(_sees(self.bob, job), 'nothing is withdrawn before consent')
        _consent_to_unshare(self.bob)
        self.assertFalse(_sees(self.bob, job))

    def test_the_shares_page_lists_a_private_element_shared_with_a_person(self):
        job = _job(self.owner, batch=_batch(self.owner))
        share_with_person(self.owner, job, _job_model(), self.bob)
        mine = shares_overview(self.owner)['shared']
        self.assertEqual(1, len(mine))
        self.assertEqual(['pv_bob'], [p['name'] for p in mine[0]['persons']])
        received = shares_overview(self.bob)['received']
        self.assertEqual(['read'], [r['mode']['key'] for r in received])
        page = self.client.get(reverse('common:shares'))
        self.assertContains(page, 'pv_bob')

    def test_the_shares_page_is_a_registry_page_and_a_shared_element_opens_its_card_detail(self):
        """Alignée le 2026-10-20 sur les pages du compte et des registres : la barre COMMUNE
        (recherche, facettes, tri), une grille inspectée, et pour un ÉLÉMENT le crochet de sa
        card (`DetailRegistry.preview_url`) — son aperçu et son détail sont ceux de la file. Le
        volet déclare ce que la page remplit, rien par défaut."""
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.volet import volet
        job = _job(self.owner)                       # sans lot : l'entrée est l'ÉLÉMENT
        share_with_person(self.owner, job, _job_model(), self.bob)
        self.client.force_login(self.bob)
        page = self.client.get(reverse('common:shares'))
        self.assertContains(page, 'data-wama-inspecte=".wama-cat-card"')
        self.assertContains(page, 'data-f-role="sort"')
        self.assertContains(page, 'data-f-sens="Partagé avec moi"')
        (entry,) = shares_overview(self.bob)['received']
        self.assertEqual(('element', job.pk), (entry['nature'], entry['pk']))
        hook = DetailRegistry.preview_url('converter', job.pk)
        self.assertTrue(hook)
        self.assertContains(page, f'data-preview-url="{hook}"')
        self.assertEqual(volet(actions=False), page.context['volet'])

    def test_a_received_card_has_its_detail_like_its_preview_and_a_stranger_has_neither(self):
        """Le DÉTAIL commun suit la règle de l'aperçu (`scoping.can_view`) : il refusait tout
        non-propriétaire, si bien qu'une card reçue n'avait pas son détail au volet (relevé le
        2026-10-20 sur la page « Partages »)."""
        from django.contrib.auth import get_user_model
        job = _job(self.owner)
        share_with_person(self.owner, job, _job_model(), self.bob)
        detail = reverse('common:unified_detail', args=['converter', job.pk])
        preview = reverse('common:unified_preview', args=['converter', job.pk])
        self.client.force_login(self.bob)
        self.assertEqual((200, 200), (self.client.get(detail).status_code,
                                      self.client.get(preview).status_code))
        stranger = get_user_model().objects.create_user('pv_stranger', password='x')
        self.client.force_login(stranger)
        self.assertEqual((403, 403), (self.client.get(detail).status_code,
                                      self.client.get(preview).status_code))

    def test_the_shares_page_and_the_modal_say_since_when_for_a_scope(self):
        from django.utils import timezone
        job = _job(self.owner, batch=_batch(self.owner))
        url = reverse('common:api_partage', args=['converter', 'element', job.id])
        self.client.post(url, {'visibility': 'public'})
        self.assertIsNotNone(self.client.get(url).json()['etat']['scope_since'])
        today = timezone.localtime().strftime('%d/%m/%Y')
        self.assertContains(self.client.get(reverse('common:shares')), f'depuis le {today}')

    def test_the_owner_card_says_it_is_shared(self):
        from wama.common.services.reception import entry_arrangement
        batch = _batch(self.owner)
        _job(self.owner, batch=batch)
        self.assertEqual({}, entry_arrangement(self.owner, batch, {}))
        share_with_person(self.owner, batch, _job_model(), self.bob, nature='lot')
        label = entry_arrangement(self.owner, batch, {})['share_label']
        self.assertIn('Partagée', label)
        self.assertIn('1 personne', label)
        received = entry_arrangement(self.bob, batch, {})
        self.assertEqual('pv_owner', received['received_from'])


class CatalogueRowsShareLikeCardsTest(TestCase):
    """D1 de la cartographie du 2026-12-07 (`WAMA_COLLABORATION §4.8`) : une ligne d'auteur d'un
    registre porté, dont le propriétaire s'appelle `owner` (un skill), se partage par LA modale
    commune — portée ou personne nommée —, comme une card ; la personne la voit au catalogue, est
    prévenue avec le nom de la famille, et la retrouve dans « Mes partages », une fois."""

    def setUp(self):
        from wama.common.services.user_skills import create
        self.owner = User.objects.create_user('cs_owner', password='x')
        self.bob = User.objects.create_user('cs_bob', password='x', email='cs_bob@ex.org')
        self.skill = create(self.owner, 'cs-witness', 'Write in a warm tone.')
        self.url = reverse('common:api_partage', args=['skills', 'element', self.skill.pk])

    def _bob_sees(self):
        from wama.common.services.user_skills import visible_skills
        return visible_skills(self.bob).filter(pk=self.skill.pk).exists()

    def test_a_skill_is_shared_with_a_person_through_the_common_modal(self):
        self.client.force_login(self.owner)
        answer = self.client.get(self.url)
        self.assertEqual(200, answer.status_code, answer.content[:300])
        self.assertTrue(answer.json()['portees'])
        self.assertEqual(['read'], [m['key'] for m in answer.json()['modes']])
        self.assertFalse(self._bob_sees())
        answer = self.client.post(self.url, {'person': 'cs_bob', 'mode': 'read'})
        self.assertEqual(200, answer.status_code, answer.content[:300])
        self.assertTrue(self._bob_sees())
        note = Notification.objects.get(recipient=self.bob, kind='share_received')
        self.assertIn('« Skills »', note.body, 'the family and its page, never « votre file »')
        shared = [s for s in shares_overview(self.owner)['shared'] if s['pk'] == self.skill.pk]
        self.assertEqual(1, len(shared), 'one line in « Mes partages », not one per reading')
        self.assertEqual((True, ['cs_bob']), (shared[0]['page'], [p['name'] for p in shared[0]['persons']]))
        (received,) = [r for r in shares_overview(self.bob)['received'] if r['pk'] == self.skill.pk]
        self.assertEqual('cs_owner', received['owner'])
        _use(self.bob, self.skill)
        answer = self.client.post(self.url, {'revoke_person': self.bob.pk})
        self.assertTrue(answer.json()['unshare_requested'])
        self.assertTrue(self._bob_sees(), 'nothing is withdrawn before consent')
        _consent_to_unshare(self.bob)
        self.assertFalse(self._bob_sees())

    def test_only_its_author_reaches_the_modal_and_the_page_opens_it(self):
        self.client.force_login(self.bob)
        self.assertEqual(404, self.client.get(self.url).status_code)
        with self.assertRaises(RefusDePartage):
            share_with_person(self.bob, self.skill, type(self.skill), self.owner)
        self.client.force_login(self.owner)
        page = self.client.get(reverse('common:skills_catalog')).content.decode()
        self.assertRegex(page, rf'data-wama-share="skills"\s+data-pk="{self.skill.pk}"')
        self.assertNotIn('data-role="scope"', page, 'no list of scopes beside the modal')


class RelinquishingASharedElementTest(TestCase):
    """SE DESSAISIR d'un élément partagé (2026-12-23, marche M1 de `WAMA_COLLABORATION §4.8`) —
    *« un élément partagé, supprimé par l'utilisateur qui l'a partagé, doit continuer à vivre chez
    l'utilisateur qui a reçu le partage »* (Fabien). Supprimer ne retire que l'accès du
    propriétaire ; la propriété est PROPOSÉE à un héritier, dans l'ordre décidé (collaborateurs
    avant lecteurs, puis l'ordre de partage ; le niveau d'abord quand l'élément est partagé à un
    niveau ; les administrateurs en dernier), qui l'accepte ou la refuse ; le silence passe au
    suivant après le délai, jamais un accord. Personne → l'élément revient à son propriétaire."""

    def setUp(self):
        from unittest import mock
        self.owner = User.objects.create_user('rq_owner', password='x')
        self.reader = User.objects.create_user('rq_reader', password='x')
        self.collaborator = User.objects.create_user('rq_collab', password='x')
        self.admin = User.objects.create_user('rq_admin', password='x')
        # Les administrateurs de la base de test ne sont pas ceux du témoin : la cascade lit LA
        # liste commune (`accounts.permissions.administrators`), réduite ici à un compte connu.
        patch = mock.patch('wama.accounts.permissions.administrators', return_value=[self.admin])
        patch.start()
        self.addCleanup(patch.stop)
        self.batch = _batch(self.owner)
        self.job = _job(self.owner, batch=self.batch)
        share_with_person(self.owner, self.job, _job_model(), self.reader, 'read')
        share_with_person(self.owner, self.job, _job_model(), self.collaborator, 'collaborate')

    def _offers(self, **filters):
        return ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN, offered=True, **filters)

    def test_the_removal_of_a_card_asks_those_who_received_it_not_those_of_its_former_sister(self):
        """Their lot still carries the share of the card that left it."""
        from wama.common.services.share_removal import request_removal, request_removal_of_element
        sister = _job(self.owner, batch=self.batch)
        other = User.objects.create_user('rq_other', password='x')
        share_with_person(self.owner, sister, _job_model(), other, 'read')
        _use(other, sister)
        _use(self.reader, self.job)
        self._relinquish()
        # Both ways in : the page asks for the LOT (`sharing.entry_of`), the service for the card.
        answer = request_removal(self.owner, self.batch, _job_model())
        self.assertEqual([], answer['withdrawn_now'], 'nor is anyone told a card they never had is withdrawn')
        self.assertEqual({other.pk}, set(ObjectGrant.objects.filter(
            level=ObjectGrant.LEVEL_REMOVE, offered=True).values_list('beneficiary_id', flat=True)))
        ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_REMOVE).delete()
        # A line gone stale another way (a card dragged out of its lot) names nobody either.
        ObjectGrant.objects.create(object_type=self.batch._meta.label, object_id=self.batch.pk, level='read',
                                   beneficiary=self.reader, state=ObjectGrant.STATE_GRANTED, granted_by=self.owner)
        answer = request_removal_of_element(_job_model().objects.get(pk=sister.pk))
        self.assertEqual([], answer['withdrawn_now'])
        self.assertEqual({other.pk}, set(ObjectGrant.objects.filter(
            level=ObjectGrant.LEVEL_REMOVE, offered=True).values_list('beneficiary_id', flat=True)))

    def test_a_lot_shared_otherwise_while_it_waited_comes_back_instead_of_going_to_the_next(self):
        """Its next heir would have received the card that was never shared with them."""
        from wama.common.services.access_requests import answer_any
        sister = _job(self.owner, batch=self.batch)
        for person, mode in ((self.reader, 'read'), (self.collaborator, 'collaborate')):
            share_with_person(self.owner, sister, _job_model(), person, mode)
        from wama.common.services.card_transfer import relinquish_lot
        relinquish_lot(self.batch, _job_model())
        late = User.objects.create_user('rq_late', password='x')
        share_with_person(self.owner, sister, _job_model(), late, 'collaborate')
        offer = self._offers(state=ObjectGrant.STATE_OFFERED).get()
        self.assertEqual(self.batch.pk, offer.object_id)
        answer_any(offer.beneficiary, offer, False)
        self.assertFalse(self._offers(state=ObjectGrant.STATE_OFFERED).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind='ownership_returned').exists())

    def test_a_removal_for_everyone_that_was_refused_says_the_private_cards_are_gone(self):
        from wama.common.services.share_removal import _settle
        private = _job(self.owner, batch=self.batch)
        _settle(self.owner, self.batch, _job_model())
        self.assertEqual([self.job.pk], list(_job_model().objects.filter(
            pk__in=[self.job.pk, private.pk]).values_list('pk', flat=True)))
        self.assertIn('Les autres sont supprimées',
                      Notification.objects.get(recipient=self.owner, kind='removal_kept').body)

    def _relinquish(self):
        from wama.common.utils.item_views import discard_element
        return discard_element(self.job)

    def _owner_lists_it(self) -> bool:
        return type(self.batch).objects.visible_to(self.owner).filter(pk=self.batch.pk).exists()

    def test_deleting_a_shared_card_leaves_it_to_those_who_received_it(self):
        report = self._relinquish()
        self.assertTrue(report['relinquished'])
        self.assertEqual(['rq_collab'], report['heirs'], 'the collaborator comes before the reader')
        self.assertTrue(_job_model().objects.filter(pk=self.job.pk).exists(), 'nothing is removed')
        self.assertFalse(self._owner_lists_it(), "it left its owner's queue")
        self.assertTrue(_sees(self.reader, self.job), 'it lives on for those who received it')
        (offer,) = self._offers(state=ObjectGrant.STATE_OFFERED)
        self.assertEqual((self.batch._meta.label, self.collaborator.pk),
                         (offer.object_type, offer.beneficiary_id),
                         'a card alone in its lot is offered with its lot, the entry of the queue')
        note = Notification.objects.get(recipient=self.collaborator, kind='ownership_offered')
        self.assertIn('rq_owner se dessaisit', note.title)
        again = self._relinquish()
        self.assertTrue(again.get('already'), 'the gesture does not repeat itself')
        self.assertEqual(1, self._offers().count())

    def test_the_heir_who_accepts_becomes_the_owner_and_the_other_shares_stay(self):
        from wama.common.services.access_requests import answer_any
        self._relinquish()
        offer = self._offers(state=ObjectGrant.STATE_OFFERED).get()
        answer_any(self.collaborator, offer, True)
        self.job.refresh_from_db()
        self.batch.refresh_from_db()
        self.assertEqual((self.collaborator.pk, self.collaborator.pk),
                         (self.batch.user_id, self.job.user_id))
        self.assertTrue(_sees(self.reader, self.job), 'the other shares are kept')
        self.assertFalse(_sees(self.owner, self.job), 'the former owner no longer sees it')
        self.assertFalse(ObjectGrant.in_force().filter(
            beneficiary=self.collaborator, level__in=ObjectGrant.VISIBLE_LEVELS).exists(),
            'the heir owns it: his own share is closed')
        self.assertTrue(Notification.objects.filter(recipient=self.owner,
                                                    kind='ownership_taken').exists())
        self.assertEqual(ObjectGrant.STATE_GRANTED,
                         self._offers().get(pk=offer.pk).state, 'the trace of the cession stays')

    def test_each_refusal_passes_to_the_next_and_at_the_end_it_comes_back(self):
        from wama.common.services.access_requests import answer_any
        self._relinquish()
        for heir in (self.collaborator, self.reader, self.admin):
            offer = self._offers(state=ObjectGrant.STATE_OFFERED).get()
            self.assertEqual(heir.pk, offer.beneficiary_id)
            answer_any(heir, offer, False)
        self.assertFalse(self._offers(state=ObjectGrant.STATE_OFFERED).exists())
        self.assertTrue(self._owner_lists_it(), 'nobody took it: it is back in its queue')
        self.assertTrue(Notification.objects.filter(recipient=self.owner,
                                                    kind='ownership_returned').exists())
        self.assertEqual(self.owner.pk, _job_model().objects.get(pk=self.job.pk).user_id)

    def test_a_level_share_asks_the_level_first_then_the_persons_who_received_it(self):
        """Précision de Fabien du 2026-12-23 au soir : le niveau a la priorité, mais ne parle pas
        pour ses membres quand il REFUSE — celui qui l'avait reçu personnellement suit (jusque-là,
        un membre couvert par le niveau n'était jamais sollicité)."""
        from wama.common.services.card_transfer import _stages
        self.assertEqual([('person', [self.collaborator]), ('person', [self.reader]),
                          ('admins', [self.admin])], _stages(self.owner, self.batch))
        partager(self.owner, self.job, 'public')
        self.batch.refresh_from_db()
        self.assertEqual([('level', [self.admin]), ('person', [self.collaborator]),
                          ('person', [self.reader])], _stages(self.owner, self.batch),
                         'the level holds the priority; the persons follow it, members included')
        from wama.common.services.access_requests import answer_any
        self._relinquish()
        answer_any(self.admin, self._offers(state=ObjectGrant.STATE_OFFERED).get(), True)
        self.job.refresh_from_db()
        self.assertEqual((self.admin.pk, ScopedVisibility.VIS_PUBLIC),
                         (self.job.user_id, self.job.visibility),
                         'taken over, it keeps its level share: it lives on where it was shared')
        self.assertEqual({self.reader.pk, self.collaborator.pk}, set(Notification.objects.filter(
            kind='ownership_changed').values_list('recipient_id', flat=True)),
            'those who keep it are told it changed hands')

    def test_when_the_level_says_no_a_member_who_received_it_is_asked(self):
        from wama.common.services.access_requests import answer_any
        partager(self.owner, self.job, 'public')
        self.batch.refresh_from_db()
        self._relinquish()
        answer_any(self.admin, self._offers(state=ObjectGrant.STATE_OFFERED).get(), False)
        self.assertEqual(self.collaborator.pk,
                         self._offers(state=ObjectGrant.STATE_OFFERED).get().beneficiary_id)

    def test_the_heir_inherits_the_shares_but_neither_their_names_nor_the_power_to_withdraw_them(self):
        """Décision de Fabien du 2026-12-23 : un seul propriétaire, les partages se TRANSMETTENT —
        l'héritier ne voit pas qui les a reçus, et ne les retire qu'avec leur accord (M2)."""
        from wama.common.services.access_requests import AccessRequestRefused, answer_any, revoke
        partager(self.owner, self.job, 'public')
        self.batch.refresh_from_db()
        self._relinquish()
        answer_any(self.admin, self._offers(state=ObjectGrant.STATE_OFFERED).get(), True)
        self.batch.refresh_from_db()
        self.job.refresh_from_db()
        self.assertEqual(self.admin.pk, self.job.user_id)
        rows = persons_of(self.job)
        self.assertEqual({(True, None)}, {(r['transmitted'], r['user_id']) for r in rows})
        self.assertNotIn('rq_reader', ' '.join(r['name'] for r in rows), 'their names stay hidden')
        # Retirer un partage transmis se DEMANDE, comme tout partage en vigueur depuis le 2026-12-23
        # au soir : rien n'est retiré avant l'accord de qui l'a reçu (et s'en est servi).
        _use(self.reader, self.job)
        asked = request_unshare(self.admin, self.job, _job_model(), persons=[self.reader])
        self.assertTrue(asked['unshare_requested'])
        self.assertNotIn('rq_reader', asked['message'] + ' '.join(asked['parties']),
                         'the request does not name them either')
        line = ObjectGrant.in_force().get(object_type=self.job._meta.label,
                                          object_id=self.job.pk, beneficiary=self.reader)
        with self.assertRaisesRegex(AccessRequestRefused, 'transmis'):
            revoke(self.admin, line)
        with self.assertRaisesRegex(RefusDePartage, 'transmis'):
            partager(self.admin, self.job, 'private')
        self.assertTrue(_sees(self.reader, self.job))
        partager(self.admin, self.job, 'public')        # la reposer telle quelle reste permis
        # Contre-épreuve : un partage que l'héritier fait LUI-MÊME se montre, et se retire avec
        # l'accord de qui l'a reçu.
        third = User.objects.create_user('rq_third', password='x')
        share_with_person(self.admin, self.job, _job_model(), third, 'read')
        self.assertIn('rq_third', [r['name'] for r in persons_of(self.job)])
        _unshare_with_consent(self.admin, self.job, third)
        # L'élément reste PUBLIC : c'est son droit personnel qui part.
        self.assertFalse(ObjectGrant.in_force().filter(beneficiary=third,
                                                       level__in=ObjectGrant.VISIBLE_LEVELS).exists())

    def test_silence_is_reminded_once_then_passes_to_the_next_never_an_agreement(self):
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.services.card_transfer import answer_deadlines
        self._relinquish()
        offer = self._offers(state=ObjectGrant.STATE_OFFERED).get()
        ObjectGrant.objects.filter(pk=offer.pk).update(created_at=timezone.now() - timedelta(days=16))
        self.assertEqual(1, answer_deadlines()['reminded'])
        self.assertEqual(0, answer_deadlines()['reminded'], 'reminded once')
        ObjectGrant.objects.filter(pk=offer.pk).update(created_at=timezone.now() - timedelta(days=31))
        self.assertEqual({'reminded': 0, 'expired': 1, 'given_back': 0, 'removal_reminded': 0,
                          'removal_escalated': 0, 'removal_kept_by_level': 0,
                          'arbitration_reminded': 0, 'arbitration_expired': 0,
                          'erasure_reminded': 0, 'erasure_done': 0,
                          'shares_expired': 0}, answer_deadlines())
        self.assertEqual(ObjectGrant.STATE_REVOKED, self._offers().get(pk=offer.pk).state,
                         'the silence is never an agreement')
        self.assertEqual(self.reader.pk,
                         self._offers(state=ObjectGrant.STATE_OFFERED).get().beneficiary_id)
        self.assertEqual(self.owner.pk, _job_model().objects.get(pk=self.job.pk).user_id)

    def test_a_card_carrying_a_person_does_not_change_hands_silently(self):
        from unittest import mock
        with mock.patch('wama.common.services.card_transfer.consent_subject',
                        return_value='une voix'), self.assertRaises(RefusDePartage):
            self._relinquish()
        self.assertFalse(self._offers().exists())
        self.assertTrue(self._owner_lists_it(), 'refused: nothing moved')

    def test_an_unshared_card_is_removed_as_before(self):
        from wama.common.utils.item_views import discard_element
        job = _job(self.owner)
        self.assertIsNone(discard_element(job))
        self.assertFalse(_job_model().objects.filter(pk=job.pk).exists())

    def test_the_window_does_not_name_whom_a_transmitted_share_reached(self):
        """The heir does not learn who received what he took over (2026-12-23) ; the window of its
        removal named them (relecture du 2026-12-27)."""
        from wama.common.services.access_requests import answer_any
        from wama.common.services.card_transfer import removal_notice
        self.assertIn('rq_reader', removal_notice(self.owner, [self.job], _job_model())['text'])
        self._relinquish()
        answer_any(self.collaborator, self._offers(state=ObjectGrant.STATE_OFFERED).get(), True)
        self.job.refresh_from_db()
        said = removal_notice(self.collaborator, [self.job], _job_model())['text']
        self.assertNotIn('rq_reader', said)
        self.assertIn("une personne qui l'a reçu", said)

    def test_a_card_of_a_lot_of_several_leaves_its_lot_and_the_owners_queue(self):
        from wama.common.services.card_transfer import relinquished_element_ids
        from wama.common.utils.batch_common import batch_of
        sister = _job(self.owner, batch=self.batch, name='sister.png')
        report = self._relinquish()
        self.job.refresh_from_db()
        self.assertTrue(report['relinquished'])
        self.assertIsNone(batch_of(self.job), 'the card alone is offered, out of its lot')
        self.assertEqual(self.batch.pk, batch_of(sister).pk)
        self.assertEqual({self.job.pk}, relinquished_element_ids(self.owner, _job_model()))
        from wama.common.utils.batch_common import auto_wrap_orphans
        from wama.common.utils.item_views import ItemStart
        self.assertEqual([], auto_wrap_orphans(self.owner, work_model=_job_model(),
                                               batch_model=type(self.batch)),
                         'an orphan it relinquished is not wrapped back into its queue')
        self.assertEqual({sister.pk}, set(ItemStart(_job_model(), 'converter').queue(self.owner)
                                          .values_list('pk', flat=True)),
                         '« start all » and « clear all » no longer reach it')

    def test_a_running_shared_card_does_not_change_hands(self):
        _job_model().objects.filter(pk=self.job.pk).update(status='RUNNING')
        with self.assertRaises(RefusDePartage):
            self._relinquish()
        self.assertFalse(self._offers().exists())


class RemovingASharedElementForAllTest(TestCase):
    """RETIRER POUR TOUS un élément partagé (2026-12-23, marche M2 de `WAMA_COLLABORATION §4.8`) :
    une demande par partage, chacun consent SÉPARÉMENT — le niveau par un administrateur (ses
    responsables, marche M3), chaque personne hors du niveau elle-même ; un refus ou le silence d'une
    personne passe à un administrateur, le niveau qui refuse ou se tait le garde. Plus rien
    n'attend : supprimé s'il ne reste chez personne, sinon son propriétaire s'en dessaisit (M1)."""

    def setUp(self):
        from unittest import mock
        self.owner = User.objects.create_user('rm_owner', password='x')
        self.reader = User.objects.create_user('rm_reader', password='x')
        self.collaborator = User.objects.create_user('rm_collab', password='x')
        self.admin = User.objects.create_user('rm_admin', password='x', is_staff=True,
                                              is_superuser=True)
        patch = mock.patch('wama.accounts.permissions.administrators', return_value=[self.admin])
        patch.start()
        self.addCleanup(patch.stop)
        self.batch = _batch(self.owner)
        self.job = _job(self.owner, batch=self.batch)
        share_with_person(self.owner, self.job, _job_model(), self.reader, 'read')
        share_with_person(self.owner, self.job, _job_model(), self.collaborator, 'collaborate')
        _use(self.reader, self.job)
        _use(self.collaborator, self.job)

    def _request(self):
        from wama.common.services.share_removal import request_removal_of_element
        return request_removal_of_element(self.job)

    def _rows(self, **filters):
        return ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_REMOVE, offered=True, **filters)

    def _row_of(self, person):
        return self._rows(beneficiary=person).get()

    def _answer(self, user, person, accept):
        from wama.common.services.access_requests import answer_any
        return answer_any(user, self._row_of(person), accept)

    def _exists(self) -> bool:
        return _job_model().objects.filter(pk=self.job.pk).exists()

    def test_each_person_is_asked_and_it_leaves_the_owners_queue_meanwhile(self):
        report = self._request()
        self.assertEqual(['rm_reader', 'rm_collab'], report['parties'])
        self.assertEqual({self.reader.pk, self.collaborator.pk},
                         set(self._rows(state=ObjectGrant.STATE_OFFERED)
                             .values_list('beneficiary_id', flat=True)))
        self.assertEqual(2, Notification.objects.filter(kind='removal_requested').count())
        self.assertFalse(type(self.batch).objects.visible_to(self.owner).filter(
            pk=self.batch.pk).exclude(pk__in=ObjectGrant.relinquished_ids(
                self.owner, type(self.batch))).exists(), "it left its owner's queue")
        self.assertTrue(_sees(self.reader, self.job), 'nothing is withdrawn before consent')
        self.assertTrue(self._request().get('already'), 'the gesture does not repeat itself')
        self.assertEqual(2, self._rows().count())

    def test_when_every_share_consents_it_is_removed(self):
        self._request()
        self._answer(self.reader, self.reader, True)
        self.assertTrue(self._exists(), 'one share still waits')
        self.assertFalse(_sees(self.reader, self.job), 'withdrawn from the one who consented')
        self._answer(self.collaborator, self.collaborator, True)
        self.assertFalse(self._exists())
        self.assertFalse(type(self.batch).objects.filter(pk=self.batch.pk).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind='removal_done').exists())

    def test_a_person_who_says_no_goes_to_an_administrator_and_what_is_kept_is_relinquished(self):
        from wama.common.services.access_requests import AccessRequestRefused
        self._request()
        self._answer(self.collaborator, self.collaborator, False)
        self.assertEqual(ObjectGrant.STATE_REQUESTED, self._row_of(self.collaborator).state)
        self.assertTrue(Notification.objects.filter(recipient=self.admin,
                                                    kind='removal_arbitration').exists())
        for intruder in (self.owner, self.collaborator, self.reader):
            with self.assertRaises(AccessRequestRefused):
                self._answer(intruder, self.collaborator, True)
        self._answer(self.admin, self.collaborator, False)      # l'administrateur le lui laisse
        self.assertEqual(ObjectGrant.STATE_REFUSED, self._row_of(self.collaborator).state)
        self.assertTrue(Notification.objects.filter(recipient=self.collaborator, kind='removal_answered',
                                                    body__contains='rm_admin').exists(),
                        'the person who keeps it is told who decided')
        self._answer(self.reader, self.reader, True)
        self.assertTrue(self._exists(), 'kept by the collaborator')
        self.assertTrue(_sees(self.collaborator, self.job))
        self.assertFalse(_sees(self.reader, self.job))
        cession = ObjectGrant.objects.get(level=ObjectGrant.LEVEL_OWN, state=ObjectGrant.STATE_OFFERED)
        self.assertEqual(self.collaborator.pk, cession.beneficiary_id, 'its owner relinquishes it (M1)')
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind='removal_kept').exists())

    def test_an_administrator_who_grants_the_removal_withdraws_it_and_tells_the_person(self):
        self._request()
        self._answer(self.collaborator, self.collaborator, False)
        self._answer(self.admin, self.collaborator, True)
        self.assertFalse(_sees(self.collaborator, self.job))
        self.assertTrue(Notification.objects.filter(recipient=self.collaborator,
                                                    kind='access_revoked').exists())

    def test_an_administrator_never_arbitrates_a_removal_aimed_at_themselves(self):
        from wama.common.services.access_requests import AccessRequestRefused
        from wama.common.services.notification_panel import notification_actions as actions_for
        other = User.objects.create_user('rm_other_admin', password='x', is_staff=True,
                                         is_superuser=True)
        share_with_person(self.owner, self.job, _job_model(), other, 'read')
        _use(other, self.job)
        self._request()
        self._answer(other, other, False)                   # il refuse : l'arbitrage s'ouvre
        with self.assertRaises(AccessRequestRefused):
            self._answer(other, other, True)                # mais il ne tranche pas son litige
        note = Notification.objects.filter(kind='removal_arbitration').first()
        self.assertEqual([], actions_for(note, other) if note else [])
        self._answer(self.admin, other, True)               # un autre administrateur, oui
        self.assertFalse(_sees(other, self.job))

    def test_a_level_consents_for_its_members_and_its_scope_is_taken_back(self):
        partager(self.owner, self.job, 'public')
        report = self._request()
        self.assertEqual(1, len(report['parties']), 'the level speaks for the members it covers')
        self.assertEqual([self.admin.pk], list(self._rows().values_list('beneficiary_id', flat=True)))
        self._answer(self.admin, self.admin, True)
        self.assertFalse(self._exists(), 'nobody keeps it: removed')
        self.assertFalse(ObjectGrant.in_force().filter(beneficiary=self.reader,
                                                       level__in=ObjectGrant.VISIBLE_LEVELS).exists())

    def test_a_level_that_says_no_keeps_it_and_the_level_is_offered_to_take_it_over(self):
        partager(self.owner, self.job, 'public')
        self._request()
        self._answer(self.admin, self.admin, False)
        self.assertEqual(ObjectGrant.STATE_REFUSED, self._row_of(self.admin).state)
        self.job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PUBLIC, self.job.visibility)
        self.assertTrue(_sees(self.reader, self.job))
        self.assertEqual(self.admin.pk, ObjectGrant.objects.get(
            level=ObjectGrant.LEVEL_OWN, state=ObjectGrant.STATE_OFFERED).beneficiary_id)

    def test_silence_is_reminded_once_then_a_person_goes_to_arbitration_and_a_level_keeps_it(self):
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.services.card_transfer import answer_deadlines
        self._request()
        rows = self._rows()
        rows.update(created_at=timezone.now() - timedelta(days=16))
        self.assertEqual(2, answer_deadlines()['removal_reminded'])
        self.assertEqual(0, answer_deadlines()['removal_reminded'], 'reminded once')
        rows.update(created_at=timezone.now() - timedelta(days=31))
        self.assertEqual(2, answer_deadlines()['removal_escalated'])
        self.assertEqual({ObjectGrant.STATE_REQUESTED}, set(self._rows().values_list('state', flat=True)),
                         'the silence is never an agreement')
        self.assertTrue(_sees(self.reader, self.job))
        # Un niveau qui se tait garde l'élément.
        other = _job(self.owner, name='level.png')
        partager(self.owner, other, 'public')
        from wama.common.services.share_removal import request_removal_of_element
        request_removal_of_element(other)
        ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_REMOVE, beneficiary=self.admin).update(
            created_at=timezone.now() - timedelta(days=31))
        self.assertEqual(1, answer_deadlines()['removal_kept_by_level'])
        other.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PUBLIC, other.visibility)

    def test_nothing_is_asked_when_it_cannot_be(self):
        from wama.common.services.share_removal import request_removal
        with self.assertRaises(RefusDePartage):
            request_removal(self.reader, self.batch, _job_model())        # pas le propriétaire
        alone = _job(self.owner, name='alone.png')
        with self.assertRaises(RefusDePartage):
            request_removal(self.owner, alone, _job_model())               # partagé à personne
        _job_model().objects.filter(pk=self.job.pk).update(status='RUNNING')
        with self.assertRaises(RefusDePartage):
            self._request()
        self.assertFalse(self._rows().exists())

    def test_the_route_of_the_shares_page_asks_it(self):
        self.client.force_login(self.owner)
        url = reverse('common:api_partage', args=['converter', 'lot', self.batch.pk])
        answer = self.client.post(url, {'remove_for_all': '1'}).json()
        self.assertTrue(answer['ok'] and answer['removal_requested'])
        self.assertEqual(2, self._rows().count())
        self.client.force_login(self.reader)
        page = self.client.get(reverse('common:access_request', args=[self._row_of(self.reader).pk]))
        self.assertContains(page, 'Retirer « ')
        self.assertContains(page, 'data-request-answer="1"')

    def test_the_bell_offers_the_answer_then_the_arbitration(self):
        from wama.common.services.notification_panel import notification_actions as actions_for
        self._request()
        note = Notification.objects.get(recipient=self.reader, kind='removal_requested')
        self.assertEqual(['Retrait accepté', 'Retrait refusé'],
                         [a['done'] for a in actions_for(note, self.reader)])
        self._answer(self.reader, self.reader, False)
        arbitration = Notification.objects.get(recipient=self.admin, kind='removal_arbitration')
        self.assertEqual(['Retrait accordé', 'Retrait refusé'],
                         [a['done'] for a in actions_for(arbitration, self.admin)])
        self.assertEqual([], actions_for(arbitration, self.reader), 'only an administrator decides')
        page = reverse('common:access_request', args=[self._row_of(self.reader).pk])
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(page), 'data-request-answer="1"')
        self.client.force_login(self.reader)
        answer = self.client.get(page)
        self.assertContains(answer, "attend la décision d'un administrateur")
        self.assertNotContains(answer, 'data-request-answer="1"')

    def test_the_retention_purge_relinquishes_a_shared_element_instead_of_erasing_it(self):
        from datetime import timedelta
        from unittest import mock
        from django.utils import timezone
        from wama.common.services.retention import purge_expired_media
        alone = _job(self.owner, name='alone.png')
        _job_model().objects.filter(pk__in=[self.job.pk, alone.pk]).update(
            created_at=timezone.now() - timedelta(days=40))
        with mock.patch('wama.common.services.retention._users_with_retention',
                        return_value={self.owner.pk: 30}):
            summary = purge_expired_media()
        self.assertTrue(self._exists(), 'shared: it lives on for those who received it')
        self.assertEqual(1, summary.get('relinquished'))
        self.assertTrue(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN,
                                                   state=ObjectGrant.STATE_OFFERED).exists())
        self.assertFalse(_job_model().objects.filter(pk=alone.pk).exists(), 'unshared: erased')


class LevelManagersAndUnshareTest(TestCase):
    """M3 et « Retirer le partage » au NIVEAU (2026-12-23 au soir, `WAMA_COLLABORATION §4.8`) : les
    responsables d'une unité (ou de sa plus proche parente) répondent au nom du niveau, à défaut les
    administrateurs ; retirer la portée se demande au niveau ; un propriétaire responsable parle pour
    lui ; un arbitrage a son délai, au-delà duquel l'accès reste."""

    def setUp(self):
        from unittest import mock
        self.lab = OrgUnit.objects.create(code='LM_LAB', name='Labo LM', unit_type='labo')
        self.team = OrgUnit.objects.create(code='LM_TEAM', name='Équipe LM', unit_type='equipe',
                                           parent=self.lab)
        self.owner = User.objects.create_user('lm_owner', password='x')
        self.head = User.objects.create_user('lm_head', password='x')
        self.reader = User.objects.create_user('lm_reader', password='x')
        self.admin = User.objects.create_user('lm_admin', password='x', is_staff=True,
                                              is_superuser=True)
        patch = mock.patch('wama.accounts.permissions.administrators', return_value=[self.admin])
        patch.start()
        self.addCleanup(patch.stop)
        for user in (self.owner, self.head, self.reader):
            profile = user.profile
            profile.org_entity_code = 'LM_TEAM'
            profile.save(update_fields=['org_entity_code'])
        self.job = _job(self.owner)
        partager(self.owner, self.job, ScopedVisibility.VIS_UNIT, org_unit_id=self.team.id)
        self.job.refresh_from_db()

    def _manage(self, user, *codes):
        from wama.accounts.permissions import set_managed_units
        return set_managed_units(user, list(codes))

    def _rows(self, **filters):
        return ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_UNSHARE, offered=True, **filters)

    def test_the_nearest_unit_with_a_manager_answers_otherwise_the_administrators(self):
        from wama.accounts.permissions import level_managers, unit_managers
        self.assertEqual(([self.admin], False), level_managers(self.job), 'no manager: administrators')
        self._manage(self.head, 'LM_LAB')
        self.assertEqual([self.head], unit_managers(self.team), 'the lab answers for its team')
        self.assertEqual(([self.head], True), level_managers(self.job))
        with self.assertRaises(ValueError):
            self._manage(self.head, 'NO_SUCH_UNIT')
        self.assertEqual(['LM_LAB'], self.head.profile.__class__.objects.get(
            user=self.head).managed_unit_codes, 'an unknown unit writes nothing')

    def test_withdrawing_the_level_is_asked_to_its_manager_and_members_keep_their_own_share(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import pending_state, request_unshare
        self._manage(self.head, 'LM_LAB')
        share_with_person(self.owner, self.job, _job_model(), self.reader)
        report = request_unshare(self.owner, self.job, _job_model(), persons=[], level=True)
        self.assertTrue(report['unshare_requested'])
        row = self._rows().get()
        self.assertEqual((self.head.pk, ScopedVisibility.VIS_UNIT), (row.beneficiary_id, row.visibility))
        self.assertEqual("Retrait du partage au niveau demandé", pending_state(self.job)['label'])
        self.job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_UNIT, self.job.visibility, 'nothing before consent')
        answer_any(self.head, row, True)
        self.job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, self.job.visibility)
        self.assertTrue(_sees(self.reader, self.job), 'his personal share is asked apart')
        self.assertTrue(_job_model().objects.filter(pk=self.job.pk).exists(), 'nothing is deleted')
        note = Notification.objects.get(recipient=self.owner, kind='removal_answered')
        self.assertIn('lm_head', note.title)

    def test_an_owner_who_manages_the_level_speaks_for_it(self):
        from wama.common.services.share_removal import request_unshare
        self._manage(self.owner, 'LM_TEAM')
        report = request_unshare(self.owner, self.job, _job_model(), persons=[], level=True)
        self.assertEqual((1, False), (report['withdrawn'], report['unshare_requested']))
        self.job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, self.job.visibility)
        self.assertFalse(self._rows().exists())

    def test_narrowing_the_scope_asks_the_level_widening_does_not(self):
        from wama.common.services.share_removal import drops_level
        self.assertFalse(drops_level(self.job, ScopedVisibility.VIS_UNIT, self.team.id))
        self.assertFalse(drops_level(self.job, ScopedVisibility.VIS_UNIT, self.lab.id), 'a parent covers it')
        self.assertFalse(drops_level(self.job, ScopedVisibility.VIS_PUBLIC))
        self.assertTrue(drops_level(self.job, ScopedVisibility.VIS_PRIVATE))
        other = OrgUnit.objects.create(code='LM_OTHER', name='Autre', unit_type='labo')
        self.assertTrue(drops_level(self.job, ScopedVisibility.VIS_UNIT, other.id))
        self.client.force_login(self.owner)
        url = reverse('common:api_partage', args=['converter', 'element', self.job.pk])
        # D'un niveau à un AUTRE : refusé en le disant, rien n'est demandé ni changé — la nouvelle
        # portée ne peut attendre l'accord de l'ancienne.
        moved = self.client.post(url, {'visibility': ScopedVisibility.VIS_UNIT, 'org_unit_id': other.id})
        self.assertEqual(400, moved.status_code)
        self.assertIn('Retirer le partage', moved.json()['reason'])
        self.assertFalse(self._rows().exists())
        answer = self.client.post(url, {'visibility': 'private'}).json()
        self.assertTrue(answer['ok'] and answer['unshare_requested'])
        self.job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_UNIT, self.job.visibility, 'the level consents first')

    def test_a_scope_widened_meanwhile_is_not_taken_back_by_the_old_answer(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import request_unshare
        self._manage(self.head, 'LM_LAB')
        request_unshare(self.owner, self.job, _job_model(), persons=[], level=True)
        partager(self.owner, self.job, ScopedVisibility.VIS_PUBLIC)   # élargi pendant l'attente
        answer = answer_any(self.head, self._rows().get(), True)
        self.assertTrue(answer.get('stale'), answer)
        self.job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PUBLIC, self.job.visibility,
                         'the answer was about the unit, not the new scope')

    def test_an_arbitration_is_reminded_then_expires_and_the_access_stays(self):
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.services.access_requests import answer_any
        from wama.common.services.card_transfer import answer_deadlines
        from wama.common.services.share_removal import request_unshare
        share_with_person(self.owner, self.job, _job_model(), self.reader)
        _use(self.reader, self.job)
        request_unshare(self.owner, self.job, _job_model(), persons=[self.reader])
        row = self._rows(beneficiary=self.reader).get()
        answer_any(self.reader, row, False)
        self._rows(pk=row.pk).update(answered_at=timezone.now() - timedelta(days=16))
        self.assertEqual(1, answer_deadlines()['arbitration_reminded'])
        self.assertEqual(0, answer_deadlines()['arbitration_reminded'], 'reminded once')
        self._rows(pk=row.pk).update(answered_at=timezone.now() - timedelta(days=31))
        self.assertEqual(1, answer_deadlines()['arbitration_expired'])
        row.refresh_from_db()
        self.assertEqual(ObjectGrant.STATE_REFUSED, row.state, 'the silence is never an agreement')
        self.assertTrue(_sees(self.reader, self.job))
        self.assertTrue(Notification.objects.filter(recipient=self.reader, kind='removal_answered',
                                                    title__contains='aucun administrateur').exists())

    def test_the_shares_page_shows_what_is_pending_on_an_element(self):
        from wama.common.services.share_removal import request_removal_of_element, request_unshare
        share_with_person(self.owner, self.job, _job_model(), self.reader)
        _use(self.reader, self.job)
        request_unshare(self.owner, self.job, _job_model(), persons=[self.reader])
        self.assertTrue([p for p in persons_of(self.job) if p['unshare_pending']])
        self.client.force_login(self.owner)
        page = self.client.get(reverse('common:shares'))
        self.assertContains(page, '<span data-unshare-pending>')
        self.assertContains(page, 'Supprimer pour tous…')
        ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_UNSHARE).delete()
        request_removal_of_element(self.job)
        page = self.client.get(reverse('common:shares'))
        self.assertContains(page, '<span class="wama-cat-chip tone-purple" data-pending-state>')
        self.assertContains(page, 'Retrait pour tous en attente')
        self.assertNotContains(page, 'Supprimer pour tous…', msg_prefix='not offered twice')

    def test_the_accounts_page_and_the_assistant_set_the_managed_units(self):
        from wama import tool_api
        self.client.force_login(self.admin)
        url = reverse('accounts:user-update-identity', args=[self.head.pk])
        self.assertTrue(self.client.post(url, {'managed_units_shown': '1',
                                               'managed_units': ['LM_LAB']}).json()['success'])
        self.assertEqual(['LM_LAB'], type(self.head.profile).objects.get(user=self.head).managed_unit_codes)
        self.assertEqual(400, self.client.post(url, {'managed_units_shown': '1',
                                                     'managed_units': ['NOPE']}).status_code)
        self.client.post(url, {'first_name': 'Lea'})            # sans le champ : rien ne change
        self.assertEqual(['LM_LAB'], type(self.head.profile).objects.get(user=self.head).managed_unit_codes)
        said = tool_api.set_account_managed_units(self.admin, 'lm_head', ['LM_TEAM'])
        self.assertEqual(['LM_TEAM'], said['managed_units'])
        self.assertIn('error', tool_api.set_account_managed_units(self.reader, 'lm_head', []))


class LighterSharingTest(TestCase):
    """L'ÉTAPE 1 DU PARTAGE ALLÉGÉ (Fabien, 2026-12-23 au soir : « autant commencer le plus léger
    possible quitte à ajouter des demandes de confirmations plus tard ») — l'accord ne se demande
    que pour reprendre à une personne ce qu'elle a UTILISÉ ; un administrateur ne se demande jamais
    son accord ; un niveau sans responsable se tranche par UN administrateur, le premier qui répond ;
    un arbitrage par dossier ; « Annuler la demande » ; un mode qui change se dit comme un
    changement ; l'échéance d'un partage (`WAMA_COLLABORATION §4.8`)."""

    def setUp(self):
        from unittest import mock
        self.owner = User.objects.create_user('ls_owner', password='x')
        self.bob = User.objects.create_user('ls_bob', password='x')
        self.eve = User.objects.create_user('ls_eve', password='x')
        self.admin = User.objects.create_user('ls_admin', password='x', email='ls_admin@ex.org',
                                              is_staff=True, is_superuser=True)
        self.second = User.objects.create_user('ls_admin2', password='x', email='ls_admin2@ex.org',
                                               is_staff=True, is_superuser=True)
        patch = mock.patch('wama.accounts.permissions.administrators',
                           return_value=[self.admin, self.second])
        patch.start()
        self.addCleanup(patch.stop)
        self.batch = _batch(self.owner)
        self.job = _job(self.owner, batch=self.batch)

    def _unshare_rows(self, **filters):
        return ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_UNSHARE, offered=True, **filters)

    def _removal_rows(self, **filters):
        return ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_REMOVE, offered=True, **filters)

    def _share_and_use(self, *persons):
        for person in persons:
            share_with_person(self.owner, self.job, _job_model(), person)
            _use(person, self.job)

    def test_a_person_who_never_used_it_loses_it_at_once_and_is_told(self):
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        report = request_unshare(self.owner, self.job, _job_model(), persons=[self.bob])
        self.assertEqual((1, False), (report['withdrawn'], report['unshare_requested']))
        self.assertIn('ls_bob', report['message'])
        self.assertFalse(_sees(self.bob, self.job))
        self.assertFalse(self._unshare_rows().exists(), 'nothing is asked')
        self.assertIn('pas servi', Notification.objects.get(recipient=self.bob, kind='access_revoked').body)
        # Contre-épreuve : qui s'en est servi est DEMANDÉ, et le garde jusqu'à son accord.
        self._share_and_use(self.eve)
        self.assertTrue(request_unshare(self.owner, self.job, _job_model(),
                                        persons=[self.eve])['unshare_requested'])
        self.assertTrue(_sees(self.eve, self.job))

    def test_removing_for_all_what_nobody_used_removes_it_at_once(self):
        from wama.common.services.share_removal import request_removal_of_element
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        report = request_removal_of_element(self.job)
        self.assertEqual([], report['requested'])
        self.assertFalse(self._removal_rows().exists())
        self.assertFalse(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.bob, kind='access_revoked').exists())

    def test_an_administrator_owner_withdraws_a_level_without_asking(self):
        job = _job(self.admin, name='admin.png')
        partager(self.admin, job, 'public')
        report = request_unshare(self.admin, job, _job_model(), persons=[], level=True)
        self.assertEqual((1, False), (report['withdrawn'], report['unshare_requested']))
        self.assertIn('vous êtes administrateur', report['message'])
        job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, job.visibility)
        self.assertFalse(self._unshare_rows().exists())

    def test_a_level_without_managers_is_answered_by_the_first_administrator_for_all(self):
        from django.core import mail
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import LEVEL_ADMIN_KIND
        partager(self.owner, self.job, 'public')
        mail.outbox.clear()
        self.assertTrue(request_unshare(self.owner, self.job, _job_model(), persons=[],
                                        level=True)['unshare_requested'])
        rows = self._unshare_rows(state=ObjectGrant.STATE_OFFERED)
        self.assertEqual({self.admin.pk, self.second.pk}, set(rows.values_list('beneficiary_id', flat=True)))
        self.assertEqual(2, Notification.objects.filter(kind=LEVEL_ADMIN_KIND).count())
        self.assertEqual([], [m.to for m in mail.outbox], 'in WAMA only: its family sends no e-mail')
        answer_any(self.admin, rows.get(beneficiary=self.admin), True)
        self.job.refresh_from_db()
        self.assertEqual(ScopedVisibility.VIS_PRIVATE, self.job.visibility)
        self.assertEqual(ObjectGrant.STATE_REVOKED, self._unshare_rows().get(beneficiary=self.second).state,
                         'the first who answers decides for all')
        self.assertFalse(Notification.objects.filter(recipient=self.second, kind=LEVEL_ADMIN_KIND,
                                                     read_at__isnull=True).exists(),
                         'the question no longer waits for the other administrator')

    def test_one_arbitration_per_case_decided_once_for_all(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import ARBITRATION_KIND, request_removal_of_element
        self._share_and_use(self.bob, self.eve)
        request_removal_of_element(self.job)
        for person in (self.bob, self.eve):
            answer_any(person, self._removal_rows().get(beneficiary=person), False)
        self.assertEqual(1, Notification.objects.filter(recipient=self.admin, kind=ARBITRATION_KIND).count(),
                         'one arbitration per case, not one per person')
        answer = answer_any(self.admin, self._removal_rows().get(beneficiary=self.bob), True)
        self.assertEqual(2, answer['decided'])
        self.assertFalse(self._removal_rows(state=ObjectGrant.STATE_REQUESTED).exists())
        self.assertFalse(Notification.objects.filter(kind=ARBITRATION_KIND, read_at__isnull=True).exists(),
                         'the dossier is closed for the other administrator too')
        self.assertFalse(_job_model().objects.filter(pk=self.job.pk).exists())

    def test_the_author_cancels_a_removal_and_those_asked_are_told(self):
        from wama.common.services.share_removal import (cancel_request, pending_state,
                                                        request_removal_of_element)
        self._share_and_use(self.bob, self.eve)
        request_removal_of_element(self.job)
        self.assertTrue(pending_state(self.batch)['cancellable'])
        with self.assertRaises(RefusDePartage):
            cancel_request(self.bob, self.batch, _job_model())          # pas son auteur
        self.assertEqual(2, cancel_request(self.owner, self.batch, _job_model())['cancelled'])
        self.assertFalse(self._removal_rows(state__in=(ObjectGrant.STATE_OFFERED,
                                                       ObjectGrant.STATE_REQUESTED)).exists())
        self.assertEqual({self.bob.pk, self.eve.pk}, set(Notification.objects.filter(
            kind='removal_cancelled').values_list('recipient_id', flat=True)))
        self.assertFalse(Notification.objects.filter(kind='removal_requested', read_at__isnull=True).exists(),
                         'the question no longer waits')
        self.assertTrue(_sees(self.bob, self.job))
        self.assertEqual(('', False), (pending_state(self.batch)['label'],
                                       pending_state(self.batch)['cancellable']))
        with self.assertRaises(RefusDePartage):
            cancel_request(self.owner, self.batch, _job_model())        # plus rien n'attend

    def test_the_route_cancels_the_request_made_to_one_person(self):
        self._share_and_use(self.bob, self.eve)
        request_unshare(self.owner, self.job, _job_model(), persons=[self.bob, self.eve])
        self.client.force_login(self.owner)
        url = reverse('common:api_partage', args=['converter', 'element', self.job.pk])
        line = ObjectGrant.in_force().get(object_type=self.job._meta.label, object_id=self.job.pk,
                                          beneficiary=self.bob, level='read')
        answer = self.client.post(url, {'cancel_request': '1', 'cancel_grant': line.pk}).json()
        self.assertEqual((True, 1), (answer['ok'], answer['cancelled']))
        self.assertEqual(ObjectGrant.STATE_REVOKED, self._unshare_rows().get(beneficiary=self.bob).state)
        self.assertEqual(ObjectGrant.STATE_OFFERED, self._unshare_rows().get(beneficiary=self.eve).state,
                         "the other person's request still waits")
        self.assertEqual(400, self.client.post(url, {'cancel_request': '1',
                                                     'cancel_grant': line.pk}).status_code,
                         'nothing waits for this person any more: refused, saying why')

    def test_a_mode_change_is_told_as_a_change(self):
        share_with_person(self.owner, self.job, _job_model(), self.bob, 'collaborate')
        share_with_person(self.owner, self.job, _job_model(), self.bob, 'read')
        titles = list(Notification.objects.filter(recipient=self.bob, kind='share_received')
                      .order_by('pk').values_list('title', flat=True))
        self.assertEqual(2, len(titles))
        self.assertIn('vous partage', titles[0])
        self.assertIn('change votre accès', titles[1])

    def test_a_share_ends_at_its_date_and_both_are_told_once(self):
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.services.card_transfer import answer_deadlines
        from wama.common.services.sharing import share_until
        with self.assertRaises(RefusDePartage):
            share_until('31/12/2026')
        with self.assertRaises(RefusDePartage):
            share_with_person(self.owner, self.job, _job_model(), self.bob,
                              until=share_until('2000-01-01'))
        day = (timezone.localdate() + timedelta(days=3)).isoformat()
        report = share_with_person(self.owner, self.job, _job_model(), self.bob, until=share_until(day))
        self.assertTrue(report['until'])
        self.assertIn('jusqu', Notification.objects.get(recipient=self.bob, kind='share_received').body)
        self.assertEqual(1, len([p for p in persons_of(self.job) if p['until']]))
        self.assertEqual(0, answer_deadlines()['shares_expired'])
        lines = ObjectGrant.objects.filter(beneficiary=self.bob, state=ObjectGrant.STATE_GRANTED)
        n = lines.count()
        lines.update(expires_at=timezone.now() - timedelta(minutes=1))
        self.assertEqual(n, answer_deadlines()['shares_expired'])
        self.assertFalse(_sees(self.bob, self.job))
        self.assertEqual(1, Notification.objects.filter(recipient=self.bob, kind='share_expired').count(),
                         'one share, one notification — whatever the lines it covers')
        self.assertEqual(1, Notification.objects.filter(recipient=self.owner, kind='share_expired').count())
        self.assertEqual(0, answer_deadlines()['shares_expired'], 'told once')


class GdprErasureTest(TestCase):
    """L'EFFACEMENT RGPD par le propriétaire (2026-12-24, décisions de Fabien : « le propriétaire
    efface partout », « un administrateur » valide) — ni accord des destinataires, ni héritier ; la
    card, ses fichiers et les documents du RAG tirés d'elle partent de chez tout le monde, chacun
    prévenu ; aussitôt quand personne d'autre ne s'en est servi ou que son propriétaire est
    administrateur ; un mois sans décision, il se fait (`share_removal.request_erasure`)."""

    def setUp(self):
        from unittest import mock

        from django.core.files.base import ContentFile
        self.owner = User.objects.create_user('ge_owner', password='x')
        self.bob = User.objects.create_user('ge_bob', password='x')
        self.eve = User.objects.create_user('ge_eve', password='x')
        self.admin = User.objects.create_user('ge_admin', password='x', email='ge_admin@ex.org',
                                              is_staff=True, is_superuser=True)
        self.second = User.objects.create_user('ge_admin2', password='x', email='ge_admin2@ex.org',
                                               is_staff=True, is_superuser=True)
        patch = mock.patch('wama.accounts.permissions.administrators',
                           return_value=[self.admin, self.second])
        patch.start()
        self.addCleanup(patch.stop)
        self.batch = _batch(self.owner)
        self.job = _job(self.owner, batch=self.batch)
        self.job.input_file.save('witness.png', ContentFile(b'gdpr'), save=True)

    def _erase_rows(self, **filters):
        return ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_ERASE, **filters)

    def _hidden(self) -> bool:
        """L'entrée a-t-elle quitté la file de son propriétaire ?"""
        return self.batch.pk in {int(r['object_id']) for r in ObjectGrant.relinquished_ids(
            self.owner, type(self.batch))}

    def _index(self, person):
        """`person` a indexé la card dans son RAG (`add_item_to_rag` : `<app>:<pk>`)."""
        from wama.common.models import RagChunk, RagDocument
        source = f'converter:{self.job.pk}'
        RagDocument.objects.create(user=person, source_id=source)
        RagChunk.objects.create(content='texte', content_hash=f'ge{person.pk}', source_kind='doc',
                                source_id=source, user=person, ordinal=person.pk)

    def _rag_left(self):
        from wama.common.models import RagChunk, RagDocument
        source = f'converter:{self.job.pk}'
        return (RagDocument.objects.filter(source_id=source).count(),
                RagChunk.objects.filter(source_id=source).count())

    def _erase(self, user=None):
        from wama.common.services.share_removal import request_erasure
        return request_erasure(user or self.owner, self.batch, _job_model())      # son entrée de file

    def _file(self):
        import os
        from django.conf import settings
        return os.path.join(settings.MEDIA_ROOT, self.job.input_file.name)

    def test_what_nobody_else_used_is_erased_at_once_everywhere_with_its_file_and_rag(self):
        import os

        from wama.common.models import RagChunk, RagDocument
        from wama.common.utils.notifications import notify_in_app
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        self._index(self.owner)
        self._index(self.bob)
        # Son FICHIER versé au RAG pour lui-même (`add_file_to_rag`) : le texte vit dans le fragment.
        RagDocument.objects.create(user=self.owner, source_id='file:ge:witness',
                                   source_ref=self.job.input_file.name)
        RagChunk.objects.create(content='texte du fichier', content_hash='gefile', source_kind='doc',
                                source_id='file:ge:witness', source_ref=self.job.input_file.name,
                                user=self.owner, ordinal=0)
        notify_in_app([self.owner], 'job_done', 'witness.png terminé', app='converter', item=self.job)
        # Une JUMELLE porte les mêmes noms de classes et des clés qui se recouvrent : la sienne reste.
        twin = Notification.objects.create(recipient=self.owner, kind='job_done', title='jumelle',
                                           app='converter_01', object_type=type(self.job).__name__,
                                           object_id=str(self.job.pk))
        path = self._file()
        self.assertTrue(os.path.isfile(path))
        report = self._erase()
        self.assertEqual((True, 1, 3, 1), (report['erased'], report['persons'],
                                           report['rag_documents'], report['files']))
        self.assertFalse(RagChunk.objects.filter(source_id='file:ge:witness').exists(),
                         'its file indexed for itself keeps no text in the RAG')
        self.assertFalse(Notification.objects.filter(object_type=type(self.job).__name__,
                                                     object_id=str(self.job.pk)).exclude(
                                                         pk=twin.pk).exists(),
                         'no notification names it any more: the morning digest would cite it')
        self.assertTrue(Notification.objects.filter(pk=twin.pk).exists(), "a twin app's is not its own")
        self.assertFalse(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertFalse(os.path.isfile(path), 'its file is deleted, not only released')
        self.assertEqual((0, 0), self._rag_left(), "everyone's RAG documents drawn from it go")
        self.assertIn('RGPD', Notification.objects.get(recipient=self.bob, kind='access_revoked').body)
        self.assertTrue(Notification.objects.filter(recipient=self.owner, kind='erasure_done').exists())
        self.assertFalse(self._erase_rows().exists(), 'nothing was asked')
        self.assertTrue(ObjectGrant.objects.filter(beneficiary=self.bob, level='read').exists(),
                        'the dated trace of its shares stays, without content')

    def _keep(self, person=None):
        """`person` (le propriétaire) a gardé au RAG, au dépôt, le texte du fichier de la card —
        l'origine que `port_fields.store_received_ports` écrit (`kept_text_origin`). Rend le
        `source_id` du document."""
        import os

        from django.conf import settings
        from django.core.files.base import ContentFile

        from wama.common.memory.index import add_document_text_to_rag, kept_text_origin
        from wama.common.models import RagDocument
        self.job.input_file.save('rgpd_notes.txt',
                                 ContentFile('le protocole des essais, à effacer'.encode()), save=True)
        add_document_text_to_rag(person or self.owner,
                                 os.path.join(settings.MEDIA_ROOT, self.job.input_file.name),
                                 'rgpd_notes.txt',
                                 origin=kept_text_origin(self.job, self.job.input_file.name))
        kept = RagDocument.objects.get(user=person or self.owner, source_ref='rgpd_notes.txt')
        self.assertTrue(kept.source_id.startswith('adhoc:'), kept.source_id)
        return kept.source_id

    def test_the_text_its_owner_kept_in_the_rag_goes_with_it(self):
        """Q1 de `WAMA_MEMORY §7ter` (décision de Fabien du 2026-12-25) : le texte d'un de ses
        fichiers gardé par « Garder aussi dans mon RAG » est une copie mot pour mot de la donnée
        effacée — il part aussi. Le reste du RAG de son propriétaire reste. Depuis le 2026-12-26 il
        se retrouve par sa FILIATION (le lien que le dépôt écrit), plus en relisant le fichier."""
        from wama.common.memory.index import add_to_rag
        from wama.common.models import RagDocument
        kept = self._keep()
        add_to_rag(self.owner, 'un autre document, sans lien', source_ref='ailleurs')
        report = self._erase()
        self.assertTrue(report['erased'], report)
        self.assertFalse(RagDocument.objects.filter(source_id=kept).exists(),
                         'the text kept from its file outlives the erasure')
        self.assertTrue(RagDocument.objects.filter(user=self.owner, source_ref='ailleurs').exists(),
                        'nothing else leaves')

    def test_the_text_its_depositor_kept_goes_even_after_a_cession(self):
        """(a) de `WAMA_MEMORY §7ter`, tranché par la filiation (décision de Fabien du 2026-12-26) :
        la card cédée, celui qui la reçoit l'efface — le texte que son DÉPOSANT avait gardé part
        aussi, de son RAG à lui. Le lien va de la card au document, quel que soit son propriétaire."""
        from wama.common.models import LineageLink, RagDocument
        from wama.common.services.card_transfer import transfer_card
        from wama.common.services.share_removal import request_erasure
        kept = self._keep()
        transfer_card(self.owner, self.job, self.bob, consent=True)
        self.job.refresh_from_db()
        self.assertEqual(self.bob.pk, self.job.user_id)
        report = request_erasure(self.bob, self.job, _job_model())
        self.assertTrue(report['erased'], report)
        self.assertFalse(RagDocument.objects.filter(user=self.owner, source_id=kept).exists(),
                         "the depositor's kept text outlives the erasure of the card he gave")
        self.assertFalse(LineageLink.objects.filter(source_object_id=str(self.job.pk)).exists())

    def test_a_text_also_added_apart_stays_when_its_card_is_erased(self):
        """(b) de `WAMA_MEMORY §7ter` : le même texte TÉLÉVERSÉ à part sur « Mon RAG » est le même
        document (son identifiant est son texte), tiré de deux gestes. L'effacement de la card retire
        SON origine ; le document reste, porté par l'autre — il part avec sa dernière origine."""
        import os

        from django.conf import settings

        from wama.common.memory.index import add_document_text_to_rag
        from wama.common.models import LineageLink, RagDocument
        kept = self._keep()
        add_document_text_to_rag(self.owner, os.path.join(settings.MEDIA_ROOT,
                                                          self.job.input_file.name),
                                 'rgpd_notes.txt', origin={'gesture': 'rag.upload'})
        document = RagDocument.objects.get(user=self.owner, source_id=kept)
        self.assertEqual(2, LineageLink.objects.filter(derived_object_id=str(document.pk)).count())
        self.assertTrue(self._erase()['erased'])
        self.assertTrue(RagDocument.objects.filter(pk=document.pk).exists(),
                        'the text added apart left with the card')
        [left] = LineageLink.objects.filter(derived_object_id=str(document.pk))
        self.assertEqual(('', 'rag.upload'), (left.source_object_id, left.gesture))

    def test_a_used_element_waits_for_one_administrator_then_goes_everywhere(self):
        from wama.common.services.access_requests import AccessRequestRefused, answer_any
        from wama.common.services.share_removal import ERASURE_KIND, pending_state
        for person in (self.bob, self.eve):
            share_with_person(self.owner, self.job, _job_model(), person)
            _use(person, self.job)
        report = self._erase()
        self.assertEqual((True, False), (report['erasure_requested'], report['erased']))
        [row] = self._erase_rows(state=ObjectGrant.STATE_REQUESTED)
        self.assertIsNone(row.beneficiary_id, 'nobody who received it is asked')
        self.assertTrue(self._hidden(), "it leaves its owner's file while it waits")
        self.assertTrue(pending_state(self.batch)['cancellable'])
        self.assertTrue(_sees(self.bob, self.job), 'nothing is erased before the validation')
        self.assertEqual({self.admin.pk, self.second.pk}, set(Notification.objects.filter(
            kind=ERASURE_KIND).values_list('recipient_id', flat=True)))
        self.assertTrue(self._erase()['already'])
        with self.assertRaises(AccessRequestRefused):
            answer_any(self.owner, row, True)                  # pas son auteur
        report = answer_any(self.admin, row, True)
        self.assertTrue(report['erased'])
        self.assertFalse(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertEqual({self.bob.pk, self.eve.pk}, set(Notification.objects.filter(
            kind='access_revoked').values_list('recipient_id', flat=True)))
        self.assertIn('ge_admin', Notification.objects.get(recipient=self.owner, kind='erasure_done').body)
        self.assertFalse(Notification.objects.filter(kind=ERASURE_KIND, read_at__isnull=True).exists(),
                         'the first who answers decides: nothing waits for the other one')

    def test_an_administrator_declining_gives_it_back_to_its_owner(self):
        from wama.common.services.access_requests import AccessRequestRefused, answer_any
        from wama.common.services.share_removal import pending_state
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        self._erase()
        with self.assertRaises(AccessRequestRefused):
            answer_any(self.second, self._erase_rows().get(), False, reason='  ')   # RGPD art. 12.4
        answer_any(self.second, self._erase_rows().get(), False, reason='Pièce d\'une enquête en cours')
        self.assertEqual("Pièce d'une enquête en cours", self._erase_rows().get().reason)
        self.assertIn("Motif : Pièce d'une enquête en cours", Notification.objects.get(
            recipient=self.owner, kind='erasure_refused').body)
        self.assertTrue(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertTrue(_sees(self.bob, self.job))
        self.assertFalse(self._hidden())
        self.assertIn('ge_admin2', Notification.objects.get(recipient=self.owner,
                                                            kind='erasure_refused').title)
        self.assertEqual('', pending_state(self.batch)['label'])
        # L'arbitre qui vient de refuser relit sa demande et son motif — sans plus de boutons
        # (relecture du 2026-12-24 : la page lui répondait 404 juste après son geste).
        self.client.force_login(self.second)
        page = self.client.get(reverse('common:access_request', args=[self._erase_rows().get().pk]))
        self.assertContains(page, "enquête en cours")
        self.assertNotContains(page, 'data-request-answer="0"')

    def test_the_owner_cancels_the_erasure_and_the_administrators_have_nothing_left(self):
        from wama.common.services.share_removal import ERASURE_KIND, cancel_request
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        self._erase()
        self.assertIn('rien n\'est effacé', cancel_request(self.owner, self.batch, _job_model())['message'])
        self.assertEqual(ObjectGrant.STATE_REVOKED, self._erase_rows().get().state)
        self.assertFalse(Notification.objects.filter(kind=ERASURE_KIND, read_at__isnull=True).exists())
        self.assertFalse(self._hidden())

    def test_a_month_without_decision_reminds_once_then_erases(self):
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.services.share_removal import ERASURE_REMINDER_KIND, removal_deadlines
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        self._erase()
        now = timezone.now()
        self.assertEqual(0, removal_deadlines(now)['erasure_done'])
        self.assertEqual(1, removal_deadlines(now + timedelta(days=16))['erasure_reminded'])
        self.assertEqual(0, removal_deadlines(now + timedelta(days=17))['erasure_reminded'], 'once')
        self.assertEqual(2, Notification.objects.filter(kind=ERASURE_REMINDER_KIND).count())
        self.assertEqual(1, removal_deadlines(now + timedelta(days=31))['erasure_done'])
        self.assertFalse(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertIn('délai', Notification.objects.get(recipient=self.owner, kind='erasure_done').body)

    def test_only_the_owner_asks_and_an_administrator_owner_erases_at_once(self):
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        with self.assertRaises(RefusDePartage):
            self._erase(self.bob)
        job = _job(self.admin, name='admin.png')
        share_with_person(self.admin, job, _job_model(), self.bob)
        _use(self.bob, job)
        from wama.common.services.share_removal import request_erasure
        self.assertTrue(request_erasure(self.admin, job, _job_model())['erased'])
        self.assertFalse(_job_model().objects.filter(pk=job.pk).exists())

    def test_the_night_pass_never_overrides_an_administrator_who_just_answered(self):
        """Relecture du 2026-12-24 : la ligne lue par le passage est relue SOUS VERROU — un refus
        arrivé entre-temps n'est jamais écrasé par un effacement à l'échéance."""
        from wama.common.services.share_removal import _expire_erasure
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        self._erase()
        seen_by_the_pass = self._erase_rows().get()                   # lue « requested »
        ObjectGrant.objects.filter(pk=seen_by_the_pass.pk).update(state=ObjectGrant.STATE_REFUSED)
        self.assertFalse(_expire_erasure(seen_by_the_pass, self.batch))
        self.assertTrue(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertEqual(ObjectGrant.STATE_REFUSED, self._erase_rows().get().state)

    def test_a_failed_erasure_leaves_the_request_open_and_the_element_whole(self):
        from unittest import mock

        from wama.common.services.access_requests import answer_any
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        self._erase()
        with mock.patch('wama.common.utils.batch_views.discard_entry', side_effect=RuntimeError('x')):
            with self.assertRaises(RuntimeError):
                answer_any(self.admin, self._erase_rows().get(), True)
        self.assertEqual(ObjectGrant.STATE_REQUESTED, self._erase_rows().get().state,
                         'never « granted » on an element that is still there')
        self.assertTrue(_sees(self.bob, self.job))

    def test_an_element_no_longer_shared_is_erased_at_once_and_says_why(self):
        _use(self.bob, self.job)                                      # servi, puis plus partagé
        report = self._erase()
        self.assertTrue(report['erased'])
        self.assertIn("il n'est plus partagé", report['message'])

    def test_without_an_administrator_the_request_waits_for_its_deadline(self):
        from unittest import mock

        from wama.common.services.share_removal import erasure_pending
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        with mock.patch('wama.accounts.permissions.administrators', return_value=[]):
            report = self._erase()
        self.assertFalse(report['erased'])
        self.assertIn('Aucun administrateur', report['message'])
        self.assertTrue(erasure_pending(self.batch), "the owner's right does not need a third party")

    def _copy(self, source, holder):
        """`holder` a reçu `source` et le DUPLIQUE (« Dupliquer » une card reçue) : sa copie, ses
        fichiers recopiés chez lui avec leur provenance."""
        from wama.common.utils.queue_duplication import duplicate_instance
        return duplicate_instance(source, reset_fields={'status': 'PENDING'}, for_user=holder)

    def test_the_copies_others_made_go_with_it_when_asked_and_their_holders_are_told(self):
        """Décision de Fabien du 2026-12-24 : une case au geste, cochée par défaut ; une copie compte
        comme un usage par autrui — un administrateur valide. Les copies de copies aussi."""
        from wama.common.services.access_requests import _label, answer_any
        from wama.common.services.share_removal import erasure_copies
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        bob_copy = self._copy(self.job, self.bob)
        share_with_person(self.bob, bob_copy, _job_model(), self.eve)
        eve_copy = self._copy(bob_copy, self.eve)
        self.assertEqual(2, erasure_copies(self.owner, self.batch, _job_model()))
        self.assertEqual(0, erasure_copies(self.bob, self.batch, _job_model()), 'only its owner asks')
        # Les noms tels que chacun les connaît AVANT l'effacement (celui du lot compte ses cards).
        told = f"« {_label(bob_copy)} », votre copie de « {_label(self.batch)} », a été effacée"
        report = self._erase()
        self.assertEqual((False, 2), (report['erased'], report['copies']),
                         'nobody used it, but copies were made: an administrator validates')
        self.assertTrue(self._erase_rows().get().with_copies)
        self.client.force_login(self.admin)                 # l'arbitre lit combien partiraient
        page = self.client.get(reverse('common:access_request', args=[self._erase_rows().get().pk]))
        self.assertContains(page, '2 copie(s), effacées avec lui')
        report = answer_any(self.admin, self._erase_rows().get(), True)
        self.assertEqual(2, report['copies'])
        for copy in (self.job, bob_copy, eve_copy):
            self.assertFalse(_job_model().objects.filter(pk=copy.pk).exists(), copy.pk)
        # Le titre la nomme comme son titulaire la connaît, puis son original (relecture du 2026-12-24).
        self.assertTrue(Notification.objects.filter(recipient=self.bob, kind='access_revoked',
                                                    title=told).exists(),
                        list(Notification.objects.filter(recipient=self.bob).values_list('title',
                                                                                         flat=True)))
        # Une copie jamais lancée (PENDING, l'état d'une card neuve) n'avait rien en cours : on ne
        # dit pas à son titulaire qu'un traitement a été arrêté (seconde relecture du 2026-12-24).
        self.assertNotIn('arrêté', Notification.objects.get(recipient=self.bob, title=told).body)
        self.assertIn("2 copie(s)", Notification.objects.get(recipient=self.owner,
                                                             kind='erasure_done').body)

    def _versions(self):
        """Eve's own version (« Modification »), and Bob's version of hers : both point at the original's file."""
        from wama.common.services.forks import take
        share_with_person(self.owner, self.job, _job_model(), self.eve, 'fork')
        hers = take(self.eve, self.job)
        share_with_person(self.eve, hers, _job_model(), self.bob, 'fork')
        his = take(self.bob, hers)
        self.assertEqual({self.job.input_file.name}, {hers.input_file.name, his.input_file.name})
        return hers, his

    def test_the_versions_of_others_do_not_hold_the_file_of_what_is_erased(self):
        import os

        from wama.common.models import RagChunk
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import erasure_copies
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        copy = self._copy(self.job, self.bob)                 # found by its file, which the versions point at
        path, versions = self._file(), self._versions()
        RagChunk.objects.create(content='texte du fichier', content_hash='geforks', source_kind='doc',
                                source_id='file:ge:forks', source_ref=self.job.input_file.name,
                                user=self.owner, ordinal=0)
        self.assertEqual(3, erasure_copies(self.owner, self.batch, _job_model()))
        self.assertFalse(self._erase()['erased'], 'others work on their version : an administrator validates')
        report = answer_any(self.admin, self._erase_rows().get(), True)
        self.assertEqual((3, 1), (report['copies'], report['files']))
        self.assertFalse(_job_model().objects.filter(pk__in=[self.job.pk, copy.pk, *(v.pk for v in versions)]).exists())
        self.assertFalse(os.path.isfile(path), 'erased everywhere means the file too')
        self.assertFalse(RagChunk.objects.filter(source_id='file:ge:forks').exists())

    def test_the_duplicate_of_a_version_goes_too_and_does_not_hold_the_file(self):
        import os

        from wama.common.services.access_requests import answer_any
        path, (hers, _his) = self._file(), self._versions()
        double = self._copy(hers, self.eve)              # her own card: the duplicate points at the same file
        self.assertEqual(self.job.input_file.name, double.input_file.name)
        self._erase()
        report = answer_any(self.admin, self._erase_rows().get(), True)
        self.assertEqual((3, 0, 1), (report['copies'], report.get('copies_left', 0), report['files']))
        self.assertFalse(_job_model().objects.filter(pk=double.pk).exists())
        self.assertFalse(os.path.isfile(path))

    def test_unchecked_the_versions_receive_their_file_and_the_owner_s_goes(self):
        import os

        from django.conf import settings

        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import request_erasure
        from wama.common.models import RagChunk
        path, versions = self._file(), self._versions()
        for person in (self.owner, self.eve):
            RagChunk.objects.create(content='texte du fichier', content_hash=f'gekept{person.pk}', source_kind='doc',
                                    source_id=f'file:ge:{person.pk}', source_ref=self.job.input_file.name,
                                    user=person, ordinal=0)
        request_erasure(self.owner, self.batch, _job_model(), copies=False)
        answer_any(self.admin, self._erase_rows().get(), True)
        self.assertFalse(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertFalse(os.path.isfile(path), 'nothing of the owner stays')
        for own in versions:
            own.refresh_from_db()
            self.assertTrue(own.input_file.name.startswith(f'users/{own.user_id}/'), own.input_file.name)
            self.assertTrue(os.path.isfile(os.path.join(settings.MEDIA_ROOT, own.input_file.name)))
        self.assertFalse(RagChunk.objects.filter(source_id=f'file:ge:{self.owner.pk}').exists())
        self.assertEqual(versions[0].input_file.name,
                         RagChunk.objects.get(source_id=f'file:ge:{self.eve.pk}').source_ref, 'what she indexed follows')

    def test_a_copy_whose_entry_lives_in_the_port_table_is_found_too(self):
        """Décision de Fabien du 2026-12-24 : la recopie d'une entrée de la TABLE des ports chez le
        titulaire d'une copie garde l'adresse de l'original (`port_fields.copy_inputs`), sous la
        forme qu'écrit le dépôt (`port_provenance_field` : le jeton du port) — elle était
        introuvable, faute de provenance."""
        from django.core.files.base import ContentFile

        from wama.common.models import ElementInput, InputProvenance
        from wama.common.services.access_requests import answer_any
        from wama.common.services.process_runs import address
        from wama.common.services.share_removal import erasure_copies
        from wama.common.utils.port_fields import input_rows, port_provenance_field
        from wama.common.utils.provenance import provenance_of
        entry = ElementInput(**address(self.job), port='context_document', rank=0,
                             original_name='notes.txt', user_id=self.owner.pk)
        entry.file.save('notes.txt', ContentFile(b'contexte'), save=True)
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        bob_copy = self._copy(self.job, self.bob)
        [copied] = input_rows(bob_copy)
        self.assertNotEqual(entry.file.name, copied.file.name, 'recopied at its holder')
        field = port_provenance_field('context_document', 0)
        self.assertEqual('context_document', field, "the deposit's form: the port token")
        trace = provenance_of(bob_copy, field)
        self.assertEqual(('app', entry.file.name), (trace.kind, trace.ref))
        # Seule l'entrée de port la relie à l'original : la trace de sa colonne n'y est plus.
        InputProvenance.objects.filter(object_id=bob_copy.pk).exclude(field=field).delete()
        self.assertEqual(1, erasure_copies(self.owner, self.batch, _job_model()))
        self._erase()
        answer_any(self.admin, self._erase_rows().get(), True)
        self.assertFalse(_job_model().objects.filter(pk=bob_copy.pk).exists())

    def test_a_copy_whose_port_entry_was_replaced_no_longer_counts_as_a_copy(self):
        """Relecture du 2026-12-24 : le dépôt réécrit un port sans oublier sa trace — une copie dont
        l'entrée a été remplacée (ici, vidée : `store_by_nature` vide les ports qu'il ne garde pas)
        désignait encore le fichier de l'original, et l'effacement l'aurait emportée."""
        from django.core.files.base import ContentFile

        from wama.common.models import ElementInput, InputProvenance
        from wama.common.services.process_runs import address
        from wama.common.services.share_removal import erasure_copies
        from wama.common.utils.port_fields import store_port_inputs
        entry = ElementInput(**address(self.job), port='context_document', rank=0,
                             original_name='notes.txt', user_id=self.owner.pk)
        entry.file.save('notes.txt', ContentFile(b'contexte'), save=True)
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        bob_copy = self._copy(self.job, self.bob)
        InputProvenance.objects.filter(object_id=bob_copy.pk).exclude(
            field='context_document').delete()
        self.assertEqual(1, erasure_copies(self.owner, self.batch, _job_model()))
        store_port_inputs(bob_copy, 'context_document', [])
        self.assertEqual(0, erasure_copies(self.owner, self.batch, _job_model()),
                         'its entry no longer comes from the original')

    def test_a_running_copy_is_stopped_before_it_goes_and_its_holder_is_told(self):
        """Relecture du 2026-12-24 : une copie EN COURS s'effaçait sans que sa tâche s'arrête ni que
        son titulaire le lise."""
        from unittest import mock

        from wama.common.models import JOB_RUNNING
        from wama.common.services.access_requests import answer_any
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        bob_copy = self._copy(self.job, self.bob)
        _job_model().objects.filter(pk=bob_copy.pk).update(status=JOB_RUNNING, task_id='ge-task')
        self._erase()
        progress, on_stop, card_left = self._stop_watchers(bob_copy)
        with mock.patch('celery.current_app.control.revoke') as revoke, on_stop as stopped, \
                card_left as left:
            with self.captureOnCommitCallbacks(execute=True):
                answer_any(self.admin, self._erase_rows().get(), True)
        revoke.assert_called_once_with('ge-task', terminate=True, signal='SIGTERM')
        self.assertFalse(_job_model().objects.filter(pk=bob_copy.pk).exists())
        self.assertIn('Son traitement en cours a été arrêté', Notification.objects.get(
            recipient=self.bob, kind='access_revoked', title__contains='votre copie').body)
        # Le geste ⏹ entier (restes du 2026-12-25 : seul l'arrêt était éprouvé dans l'effacement) :
        # sa progression oubliée, l'`on_stop` de son app, l'issue dite à son lot.
        self.assertIsNone(cache.get(progress), 'the progress of the stopped copy is forgotten')
        self.assertEqual([bob_copy.pk], [c.args[0].pk for c in stopped.call_args_list])
        self.assertIn(bob_copy.pk, [c.args[0].pk for c in left.call_args_list])
        # Said as a STOP (third fresh review, 2026-12-26) : the end of pass it closes starts nothing again.
        self.assertTrue(all(c.kwargs.get('stopped') for c in left.call_args_list
                            if c.args[0].pk == bob_copy.pk), left.call_args_list)

    def _stop_watchers(self, card):
        """La progression de `card` posée au cache, et deux témoins du geste ⏹ (`stop_element`) :
        l'`on_stop` de son app (la déclaration de la fabrique, figée, remplacée par une copie qui
        porte un témoin) et l'issue dite à son lot (`batch_plan.card_left`)."""
        import dataclasses
        from unittest import mock

        from wama.common.utils import item_views
        declaration = item_views.declaration_for(_job_model())
        key = declaration.progress_cache_key(card.pk)
        cache.set(key, 40, 60)
        witness = mock.Mock()
        watched = dataclasses.replace(declaration, on_stop=witness)
        return (key, _WitnessedStop(item_views, watched, witness),
                mock.patch('wama.common.services.batch_plan.card_left'))

    def test_a_running_copy_that_resists_keeps_its_task(self):
        """Relecture du 2026-12-24 : l'arrêt partait DANS la transaction de l'effacement — une copie
        qui résiste revenait « en cours » avec une tâche déjà tuée. La tâche n'est tuée qu'à la
        validation (`stop_instance`)."""
        from unittest import mock

        from wama.common.models import JOB_RUNNING
        from wama.common.services import share_removal
        from wama.common.services.access_requests import answer_any
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        bob_copy = self._copy(self.job, self.bob)
        _job_model().objects.filter(pk=bob_copy.pk).update(status=JOB_RUNNING, task_id='kept-task')
        self._erase()
        real = share_removal.erase

        def flaky(owner, entry, element_model, **kwargs):
            if kwargs.get('origin'):
                raise RuntimeError('copie verrouillée')
            return real(owner, entry, element_model, **kwargs)
        progress, on_stop, card_left = self._stop_watchers(bob_copy)
        with mock.patch('celery.current_app.control.revoke') as revoke, \
                mock.patch.object(share_removal, 'erase', flaky), on_stop as stopped, \
                card_left as left:
            with self.captureOnCommitCallbacks(execute=True):
                answer_any(self.admin, self._erase_rows().get(), True)
        revoke.assert_not_called()
        kept = _job_model().objects.get(pk=bob_copy.pk)
        self.assertEqual((JOB_RUNNING, 'kept-task'), (kept.status, kept.task_id))
        # Restes du 2026-12-25 : rien du geste ⏹ ne part pour une copie qui reste « en cours » —
        # ni sa progression, ni l'`on_stop` de son app, ni l'issue qui réveillerait son lot.
        self.assertEqual(40, cache.get(progress), 'the progress of a copy that resists is kept')
        stopped.assert_not_called()
        self.assertNotIn(bob_copy.pk, [c.args[0].pk for c in left.call_args_list])

    def test_a_copy_that_resists_is_told_to_the_owner(self):
        from unittest import mock

        from wama.common.services import share_removal
        from wama.common.services.access_requests import answer_any
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        bob_copy = self._copy(self.job, self.bob)
        self._erase()
        real = share_removal.erase

        def flaky(owner, entry, element_model, **kwargs):
            if kwargs.get('origin'):
                raise RuntimeError('copie verrouillée')
            return real(owner, entry, element_model, **kwargs)
        with mock.patch.object(share_removal, 'erase', flaky):
            report = answer_any(self.admin, self._erase_rows().get(), True)
        self.assertEqual((0, 1), (report['copies'], report['copies_left']))
        self.assertTrue(_job_model().objects.filter(pk=bob_copy.pk).exists())
        self.assertIn("1 copie(s) n'ont pas pu être effacées",
                      Notification.objects.get(recipient=self.owner, kind='erasure_done').body)

    def test_unchecked_the_copies_stay_with_who_made_them(self):
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import request_erasure
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        bob_copy = self._copy(self.job, self.bob)
        self.assertFalse(request_erasure(self.owner, self.batch, _job_model(), copies=False)['erased'])
        self.assertFalse(self._erase_rows().get().with_copies)
        answer_any(self.admin, self._erase_rows().get(), True)
        self.assertFalse(_job_model().objects.filter(pk=self.job.pk).exists())
        self.assertTrue(_job_model().objects.filter(pk=bob_copy.pk).exists(), 'his copy stays his')

    def test_only_the_files_the_erasure_frees_lead_to_copies_and_never_the_erasers_own(self):
        """Relecture du 2026-12-24 : la recherche partait de TOUS les fichiers de l'élément. Le
        propriétaire qui duplique sa card garde le MÊME fichier : la copie qu'un autre fait de ce
        double (qui reste) n'est pas une copie de ce qu'il efface. Et une copie revenue chez lui
        (il duplique la copie qu'un autre lui partage) est la sienne, à tout étage."""
        from wama.common.services.share_removal import erasure_copies
        own_double = self._copy(self.job, self.owner)                 # même fichier, partagé
        own_double.batch = _batch(self.owner)                         # rangé hors du lot effacé
        own_double.save(update_fields=['batch'])
        self.assertEqual(self.job.input_file.name, own_double.input_file.name)
        share_with_person(self.owner, own_double, _job_model(), self.bob)
        from_double = self._copy(own_double, self.bob)
        self.assertEqual(0, erasure_copies(self.owner, self.batch, _job_model()),
                         'the file stays with the double: nothing is copied from what is erased')
        self.assertTrue(self._erase()['erased'])
        for kept in (own_double, from_double):
            self.assertTrue(_job_model().objects.filter(pk=kept.pk).exists(), kept.pk)

    def test_a_copy_without_any_file_is_found_by_its_lineage(self):
        """La filiation (`ROUTE §10.7.17` marche ④, 2026-12-27) : une card sans fichier d'entrée n'a pas
        de provenance, sa copie chez un autre restait introuvable. La copie qu'un autre a faite d'un DOUBLE
        que le propriétaire garde reste la sienne ; une card qui a un fichier se lit par lui seul."""
        from django.core.files.base import ContentFile
        from wama.common.models import InputProvenance, LineageLink
        from wama.common.services import lineage
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import erasure_copies
        _job_model().objects.filter(pk=self.job.pk).update(input_file='')
        self.job.refresh_from_db()
        double = self._copy(self.job, self.owner)
        double.batch = _batch(self.owner)
        double.save(update_fields=['batch'])
        bob_copy, from_double = self._copy(self.job, self.bob), self._copy(double, self.bob)
        eve_copy = self._copy(bob_copy, self.eve)
        self.assertFalse(InputProvenance.objects.filter(object_id=bob_copy.pk).exists(), 'no file')
        self.assertEqual(2, erasure_copies(self.owner, self.batch, _job_model()), "Bob's and Eve's")
        self._erase()
        answer_any(self.admin, self._erase_rows().get(), True)
        left = set(_job_model().objects.values_list('pk', flat=True))
        self.assertEqual({double.pk, from_double.pk}, left & {double.pk, from_double.pk, bob_copy.pk,
                                                              eve_copy.pk, self.job.pk})
        # L'ENTRÉE d'une card d'un autre est le résultat de celle-ci : le lien suffit, et part avec elle.
        lot = _batch(self.owner)
        source = _job(self.owner, batch=lot)
        source.input_file.save('again.png', ContentFile(b'again'), save=True)
        fed = _job(self.bob)
        lineage.record(fed, relation=LineageLink.RELATION_INPUT, source=source, path='users/x/out.wav')
        self.assertEqual(1, erasure_copies(self.owner, lot, _job_model()))

    def test_what_the_owner_made_from_it_stays_and_is_told_before_and_after(self):
        """Marche ④ : retirer une source ne retire pas ce que son propriétaire en a tiré — la page et
        l'assistant le DISENT avant le geste, l'avis d'effacement après. Rien tiré : rien n'est dit."""
        from wama.common.services.lineage import _label
        from wama.tool_api import execute_tool
        self.client.force_login(self.owner)
        url = reverse('common:api_partage', args=['converter', 'lot', self.batch.pk])
        self.assertEqual('', self.client.get(url).json()['kept'])
        double = self._copy(self.job, self.owner)
        double.batch = _batch(self.owner)
        double.save(update_fields=['batch'])
        again = self._copy(double, self.owner)                  # issu de ce qui en est issu
        again.batch = double.batch
        again.save(update_fields=['batch'])
        self._copy(self.job, self.bob)                          # à un autre : compté parmi les copies
        said = self.client.get(url).json()['kept']
        self.assertTrue(said.startswith('2 élément(s) que vous en avez tiré(s) restent à vous'), said)
        self.assertIn(_label(double), said)
        self.assertEqual(said, execute_tool('share_item', {'app': 'converter', 'pk': self.batch.pk,
                                                           'batch': True}, self.owner)['kept'])
        self.assertEqual('', self._kept_of(self.bob), 'only its owner is told')
        from wama.common.services.share_removal import request_erasure
        self.assertTrue(request_erasure(self.owner, self.batch, _job_model(), copies=False)['erased'])
        self.assertEqual(2, _job_model().objects.filter(pk__in=[double.pk, again.pk]).count())
        self.assertIn(said, Notification.objects.get(recipient=self.owner, kind='erasure_done').body)

    def _made_from_it(self):
        """Un double du propriétaire, un asset tiré du double, une card sans lien avec eux."""
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        from wama.media_library.models import UserAsset
        double = self._copy(self.job, self.owner)
        double.batch = _batch(self.owner)
        double.save(update_fields=['batch'])
        asset = UserAsset.objects.create(user=self.owner, name='ge tiré', asset_type='document', file='')
        lineage.record(asset, source=double, relation=LineageLink.RELATION_ASSET, user=self.owner)
        return double, asset, _job(self.owner, batch=_batch(self.owner))

    def _left(self, *objects):
        return [type(o).objects.filter(pk=o.pk).exists() for o in objects]

    def test_what_the_owner_made_from_it_is_erased_too_when_ticked(self):
        """2026-12-27 (Fabien) : the box of « Effacer partout », unticked by default. What the owner
        drew goes with its element, nothing else, in ONE notice that counts it."""
        double, asset, other = self._made_from_it()
        self.client.force_login(self.owner)
        url = reverse('common:api_partage', args=['converter', 'lot', self.batch.pk])
        self.assertEqual(2, len(self.client.get(url).json()['drawn']), 'the box names them')
        answer = self.client.post(url, {'erase': '1', 'drawn': '1'}).json()
        self.assertTrue(answer['erased'], answer)
        self.assertEqual([False, False, False, True], self._left(self.job, double, asset, other))
        notice = Notification.objects.get(recipient=self.owner, kind='erasure_done')
        self.assertIn('2 élément(s) que vous en aviez tirés', notice.body)
        self.assertNotIn('restent à vous', notice.body)

    def test_the_box_left_alone_keeps_what_the_owner_made(self):
        double, asset, _other = self._made_from_it()
        self.client.force_login(self.owner)
        url = reverse('common:api_partage', args=['converter', 'lot', self.batch.pk])
        for body in ({'erase': '1', 'drawn': '0'},):
            self.assertTrue(self.client.post(url, body).json()['erased'])
        self.assertEqual([False, True, True], self._left(self.job, double, asset))

    def test_only_its_owner_reads_what_was_drawn(self):
        from wama.common.services.share_removal import erasure_drawn
        self._made_from_it()
        self._copy(self.job, self.bob)              # his own : he is not offered the erasure of the item
        self.assertEqual(2, len(erasure_drawn(self.owner, self.batch, _job_model())))
        self.assertEqual([], erasure_drawn(self.bob, self.batch, _job_model()))

    def test_a_drawn_element_another_person_used_waits_for_an_administrator(self):
        """The element itself was never shared : what was drawn from it was, and served — erasing it
        everywhere takes it back from somebody, an administrator decides ; the box is kept on the
        request, applied when accepted."""
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import request_erasure
        double, asset, _other = self._made_from_it()
        share_with_person(self.owner, double, _job_model(), self.bob)
        _use(self.bob, double)
        answer = request_erasure(self.owner, self.batch, _job_model(), copies=False, drawn=True)
        self.assertEqual((True, False, 2),
                         (answer['erasure_requested'], answer['erased'], answer['drawn']))
        self.assertEqual([True, True, True], self._left(self.job, double, asset))
        row = self._erase_rows().get()
        self.assertTrue(row.with_drawn)
        self.client.force_login(self.admin)
        page = self.client.get(reverse('common:access_request', args=[row.pk])).content.decode()
        self.assertIn('data-request-drawn', page, 'the administrator reads what goes')
        answer_any(self.admin, row, True)
        self.assertEqual([False, False, False], self._left(self.job, double, asset))

    def test_a_request_left_a_month_applies_the_box_it_was_made_with(self):
        from wama.common.services.share_removal import _expire_erasure, request_erasure
        for ticked in (True, False):
            with self.subTest(ticked=ticked):
                self.batch = _batch(self.owner)
                self.job = _job(self.owner, batch=self.batch)
                double, asset, _other = self._made_from_it()
                share_with_person(self.owner, self.job, _job_model(), self.bob)
                _use(self.bob, self.job)
                request_erasure(self.owner, self.batch, _job_model(), copies=False, drawn=ticked)
                row = self._erase_rows(object_id=self.batch.pk).get()
                self.assertEqual(ticked, row.with_drawn)
                _expire_erasure(row, self.batch)
                self.assertEqual([False, not ticked, not ticked], self._left(self.job, double, asset))

    def test_what_was_made_after_the_request_is_not_erased_and_is_said(self):
        """A request may wait a month : it erases what its window named, not what was born since."""
        from wama.common.models import LineageLink
        from wama.common.services import lineage
        from wama.common.services.access_requests import answer_any
        from wama.common.services.share_removal import request_erasure
        from wama.media_library.models import UserAsset
        double, asset, _other = self._made_from_it()
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        request_erasure(self.owner, self.batch, _job_model(), copies=False, drawn=True)
        late = UserAsset.objects.create(user=self.owner, name='ge tardif', asset_type='document', file='')
        lineage.record(late, source=self.job, relation=LineageLink.RELATION_ASSET, user=self.owner)
        late_card = _job(self.owner)
        lineage.record(late_card, source=self.job, relation=LineageLink.RELATION_COPY, user=self.owner)
        row = self._erase_rows().get()
        self.client.force_login(self.admin)
        page = self.client.get(reverse('common:access_request', args=[row.pk])).content.decode()
        self.assertIn('2 élément(s), effacés avec lui', page, 'the administrator reads how many')
        from unittest import mock

        from wama.common import views
        from wama.common.services import share_removal
        with mock.patch.object(share_removal, 'copies_by_others', return_value=[]) as counted:
            row.with_copies = True
            views._erasure_copies_pending(row, self.batch)
        self.assertNotIn(late_card, counted.call_args[0][0])
        self.assertIn(double, counted.call_args[0][0])
        answer_any(self.admin, row, True)
        self.assertEqual([False, False, False, True, True],
                         self._left(self.job, double, asset, late, late_card))
        self.assertIn('ge tardif', Notification.objects.get(recipient=self.owner, kind='erasure_done').body)

    def test_what_resists_is_said_and_stops_nothing_else(self):
        from unittest import mock

        from wama.common.services.share_removal import request_erasure
        double, asset, _other = self._made_from_it()
        with mock.patch('wama.media_library.services.delete_asset', side_effect=RuntimeError('busy')):
            answer = request_erasure(self.owner, self.batch, _job_model(), drawn=True)
        self.assertTrue(answer['erased'])
        self.assertEqual([False, False, True], self._left(self.job, double, asset))
        self.assertIn("n'ont pas pu être effacés", answer['message'])
        self.assertIn('ge tiré', answer['message'])

    def test_the_assistant_erases_what_was_drawn_only_when_asked(self):
        from wama.tool_api import execute_tool
        double, asset, _other = self._made_from_it()
        ask = {'app': 'converter', 'pk': self.batch.pk, 'batch': True}
        self.assertEqual(2, len(execute_tool('share_item', ask, self.owner)['drawn']))
        done = execute_tool('share_item', {**ask, 'erase': True, 'erase_drawn': True, 'confirm': True},
                            self.owner)
        self.assertNotIn('error', done)
        self.assertEqual([False, False, False], self._left(self.job, double, asset))

    def _kept_of(self, person):
        from wama.common.services.share_removal import erasure_kept
        return erasure_kept(person, self.batch, _job_model())

    def test_a_copy_that_came_back_to_the_eraser_stays_theirs(self):
        from wama.common.services.share_removal import erasure_copies
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        bob_copy = self._copy(self.job, self.bob)
        share_with_person(self.bob, bob_copy, _job_model(), self.owner)
        back = self._copy(bob_copy, self.owner)
        self.assertEqual(1, erasure_copies(self.owner, self.batch, _job_model()), "only Bob's")
        from wama.common.services.access_requests import answer_any
        self._erase()
        answer_any(self.admin, self._erase_rows().get(), True)
        self.assertFalse(_job_model().objects.filter(pk=bob_copy.pk).exists())
        self.assertTrue(_job_model().objects.filter(pk=back.pk).exists(), 'the eraser keeps theirs')

    def test_the_share_route_and_the_assistant_ask_the_same_erasure(self):
        from wama.tool_api import execute_tool
        share_with_person(self.owner, self.job, _job_model(), self.bob)
        _use(self.bob, self.job)
        self.client.force_login(self.owner)
        url = reverse('common:api_partage', args=['converter', 'lot', self.batch.pk])
        self.assertEqual(0, self.client.get(url).json()['copies'], 'the page counts the copies first')
        answer = self.client.post(url, {'erase': '1'}).json()
        self.assertEqual((True, True, False), (answer['ok'], answer['erasure_requested'],
                                               answer['erased']))
        self.assertTrue(self.client.post(url, {'erase': '1'}).json()['already'])
        unconfirmed = execute_tool('share_item', {'app': 'converter', 'pk': self.batch.pk,
                                                  'batch': True, 'erase': True}, self.owner)
        self.assertNotIn('erased', unconfirmed, 'the assistant asks the user first')
        from wama.tool_api import needs_approval
        self.assertTrue(needs_approval('share_item', {'erase': True}, self.owner),
                        'an erasure waits for the approval of the loop too')
        done = execute_tool('share_item', {'app': 'converter', 'pk': self.batch.pk, 'batch': True,
                                           'erase': True, 'confirm': True}, self.owner)
        self.assertTrue(done.get('already'), done)


class PeopleSuggestionTest(TestCase):
    """La COMPLÉTION des personnes (2026-10-07) : nom et identifiant, JAMAIS l'adresse e-mail
    (décision de Fabien) ; des personnes seulement ; sans saisie, les personnes proches."""

    def setUp(self):
        self.me = User.objects.create_user('ps_me', password='x', email='me@ex.org')
        self.claire = User.objects.create_user('cdupont', password='x', email='claire.dupont@ex.org',
                                               first_name='Claire', last_name='Dupont')
        self.paul = User.objects.create_user('pmartin', password='x', email='paul@ex.org',
                                             first_name='Paul', last_name='Martin')

    def _names(self, query=''):
        from wama.common.services.card_transfer import suggest_recipients
        return [p['username'] for p in suggest_recipients(self.me, query)]

    def test_a_person_is_found_by_name_or_identifier(self):
        self.assertEqual(['cdupont'], self._names('dupo'))
        self.assertEqual(['cdupont'], self._names('claire dup'))
        self.assertEqual(['pmartin'], self._names('pmar'))

    def test_a_name_is_found_without_its_accents_and_never_leaves_for_the_translator(self):
        from unittest import mock
        User.objects.create_user('hlg', password='x', first_name='Hélène', last_name='Legrand')
        with mock.patch('wama.common.utils.translator.TranslatorService.translate') as translate:
            for typed in ('helene', 'HÉLÈNE', 'legrand hel'):
                with self.subTest(typed=typed):
                    self.assertEqual(['hlg'], self._names(typed))
        translate.assert_not_called()

    def test_the_email_is_never_searched(self):
        self.assertEqual([], self._names('claire.dupont@'))
        self.assertEqual([], self._names('ex.org'))

    def test_only_active_persons_other_than_oneself_are_proposed(self):
        User.objects.create_user('wama_test_dupont', password='x')                 # compte de test
        User.objects.create_user('wama_visitor_dupont1', password='x')             # visiteur
        User.objects.create_user('dupont_parti', password='x', is_active=False)    # inactif
        User.objects.create_user('ps_me_dupont', password='x')
        self.assertEqual(['cdupont', 'ps_me_dupont'], sorted(self._names('dupont')))
        self.assertNotIn('ps_me', self._names('ps_me'))

    def test_one_letter_proposes_nothing(self):
        self.assertEqual([], self._names('d'))

    def test_without_typing_the_close_people_come_first(self):
        share_with_person(self.me, _job(self.me), _job_model(), self.paul)
        project = Project.objects.create(code='PS_P', name='Projet PS')
        for u in (self.me, self.claire):
            ProjectMembership.objects.create(project=project, user=u)
        self.assertEqual(['pmartin', 'cdupont'], self._names(''))

    def test_a_visitor_identity_cannot_receive_anything(self):
        from wama.common.services.card_transfer import find_recipient
        User.objects.create_user('wama_visitor_abc', password='x')
        with self.assertRaises(RefusDePartage):
            find_recipient('wama_visitor_abc', self.me)

    def test_the_route_answers_the_connected_user(self):
        self.client.force_login(self.me)
        rep = self.client.get(reverse('common:api_people'), {'q': 'mart'})
        self.assertEqual(200, rep.status_code)
        self.assertEqual([{'username': 'pmartin', 'name': 'Paul Martin'}], rep.json()['people'])
