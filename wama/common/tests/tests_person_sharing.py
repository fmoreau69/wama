"""PARTAGE À UNE PERSONNE + PRÉVENIR CELUI QUI REÇOIT (N1) — 2026-10-06.

Question de Fabien : *« on ne peut pas partager à un utilisateur seul »*. Exact : `ScopedVisibility`
n'offre que privé / unité / projet / public. La réponse était dessinée (`WAMA_COLLABORATION §2.1`,
§4.3, §4.5) : une ligne `ObjectGrant` à la personne, lue par `scoped_visible_q` EN EXTENSION de ses
portées. Ces tests éprouvent que la personne VOIT (par le filtre des vraies vues), que personne
d'autre ne voit, que le retrait défait ce que le partage a fait — aux deux niveaux, élément et
lot —, et que le destinataire est prévenu.
"""
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from wama.common.models import (Notification, ObjectGrant, OrgUnit, Project, ProjectMembership,
                                ScopedVisibility)
from wama.common.services.sharing import (RefusDePartage, partager, persons_of, share_with_person,
                                          shares_overview, unshare_person)

User = get_user_model()


def _batch(user, total=1):
    from wama.converter.models import ConversionBatch
    return ConversionBatch.objects.create(user=user, total=total)


def _job(user, batch=None, name='witness.png'):
    from wama.converter.models import ConversionJob
    return ConversionJob.objects.create(user=user, input_filename=name, batch=batch)


def _job_model():
    from wama.converter.models import ConversionJob
    return ConversionJob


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
            share_with_person(self.owner, job, _job_model(), self.bob, 'fork')   # pas construit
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

    def test_unsharing_hides_the_element_and_its_batch_and_notifies(self):
        batch = _batch(self.owner)
        job = _job(self.owner, batch=batch)
        share_with_person(self.owner, job, _job_model(), self.bob)
        self.assertEqual(1, unshare_person(self.owner, job, self.bob))
        self.assertFalse(_sees(self.bob, job))
        self.assertFalse(_sees(self.bob, batch), "le lot couvert part avec l'élément")
        note = Notification.objects.get(recipient=self.bob, kind='access_revoked')
        self.assertIn("n'est plus partagée", note.body)

    def test_the_batch_stays_while_another_element_is_still_shared(self):
        batch = _batch(self.owner, total=2)
        first, second = _job(self.owner, batch=batch, name='1.png'), _job(self.owner, batch=batch,
                                                                        name='2.png')
        share_with_person(self.owner, first, _job_model(), self.bob)
        share_with_person(self.owner, second, _job_model(), self.bob)
        unshare_person(self.owner, first, self.bob)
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
            unshare_person(self.bob, job, self.bob)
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
        rep = self.client.post(url, {'revoke_person': self.bob.pk})
        self.assertEqual([], rep.json()['persons'])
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
        url = reverse('common:api_partage', args=['converter', 'element', job.id])
        rep = self.client.post(url, {'visibility': 'private', 'unshare_persons': '1'})
        self.assertEqual(200, rep.status_code, rep.content[:300])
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
        answer = self.client.post(self.url, {'revoke_person': self.bob.pk})
        self.assertEqual([], answer.json()['persons'])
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

    def test_a_level_share_asks_the_level_first_and_skips_the_persons_it_covers(self):
        from wama.common.services.card_transfer import _stages
        self.assertEqual([('person', [self.collaborator]), ('person', [self.reader]),
                          ('admins', [self.admin])], _stages(self.owner, self.batch))
        partager(self.owner, self.job, 'public')
        self.batch.refresh_from_db()
        self.assertEqual([('level', [self.admin])], _stages(self.owner, self.batch),
                         'the level holds the priority, and it covers both persons')
        from wama.common.services.access_requests import answer_any
        self._relinquish()
        answer_any(self.admin, self._offers(state=ObjectGrant.STATE_OFFERED).get(), True)
        self.job.refresh_from_db()
        self.assertEqual((self.admin.pk, ScopedVisibility.VIS_PUBLIC),
                         (self.job.user_id, self.job.visibility),
                         'taken over, it keeps its level share: it lives on where it was shared')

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
        self.assertEqual({'reminded': 0, 'expired': 1, 'given_back': 0}, answer_deadlines())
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
