"""DELETING AN ACCOUNT, with choices (`accounts.closure`, 2026-12-29).

What the account shared goes to those who received it, the rest follows the administrator's choice, and
nothing disappears without having been said. The contract is tested on the FAMILIES as they are declared
(journal sources, registries, scoped models) : a new app, a new catalogue enters without a line here."""
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse

from wama.accounts import closure
from wama.accounts.permissions import set_account_tier
from wama.common.models import (Manifest, MemoryItem, Notification, ObjectGrant, Project, PromptSkill,
                                Pronunciation, ScopedVisibility, owner_field_of)
from wama.common.registries import CARRIED, MIXED, REGISTRIES
from wama.common.services.access_requests import answer_any
from wama.common.services.sharing import share_with_person
from wama.common.tasks import close_account_task, share_answer_deadlines_task
from wama.common.tests.tests_person_sharing import _batch, _job, _job_model, _use

User = get_user_model()


class EveryFamilyIsCoveredTest(SimpleTestCase):

    def test_no_family_with_an_owner_escapes_the_deletion_of_an_account(self):
        """A scoped model is a work element, its lot, or a declared family — else its rows would go by cascade."""
        from wama.common.utils.batch_common import batch_model_for
        elements = set(closure.element_models())
        covered = elements | {batch_model_for(m) for m in elements}
        covered |= {apps.get_model(r.owner_model) for r in REGISTRIES.values() if r.provenance in CARRIED}
        covered.add(apps.get_model('common.RagChunk'))            # the pieces of a RagDocument, not elements
        missed = [m._meta.label for m in apps.get_models() if issubclass(m, ScopedVisibility) and m not in covered]
        self.assertEqual([], missed)


class ClosingAnAccountTest(TestCase):

    def setUp(self):
        self.admin = User.objects.create_user('cl_admin', password='x')
        set_account_tier(self.admin, 'admin')
        self.leaver, self.reader, self.heir = (User.objects.create_user(name, password='x')
                                               for name in ('cl_leaver', 'cl_reader', 'cl_heir'))
        patch = mock.patch('wama.accounts.permissions.administrators', return_value=[self.admin])
        patch.start()
        self.addCleanup(patch.stop)
        self.lot = _batch(self.leaver)
        self.private = _job(self.leaver, batch=self.lot)

    def _shared(self):
        lot = _batch(self.leaver)
        job = _job(self.leaver, batch=lot)
        share_with_person(self.leaver, job, _job_model(), self.reader, 'read')
        return job

    def _close(self, *choice, **options):
        with mock.patch.object(closure, '_launch'):
            closure.close(self.admin, self.leaver, *choice, **options)
        return self._advance()

    def _advance(self):
        with self.captureOnCommitCallbacks(execute=True):
            return close_account_task(self.leaver.pk)

    def _exists(self, obj) -> bool:
        return type(obj)._default_manager.filter(pk=obj.pk).exists()

    def _gone(self) -> bool:
        return not User.objects.filter(username='cl_leaver').exists()

    def _offer(self):
        return ObjectGrant.objects.get(level=ObjectGrant.LEVEL_OWN, offered=True, state=ObjectGrant.STATE_OFFERED)

    def _file(self, name='kept.txt', account=None) -> Path:
        path = Path(settings.MEDIA_ROOT) / 'users' / str((account or self.leaver).pk) / 'converter' / 'input' / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'x')
        self.addCleanup(lambda: path.exists() and path.unlink())
        return path

    # ── The choices ──────────────────────────────────────────────────────────────────────────

    def test_an_account_that_shared_nothing_goes_with_its_elements_and_its_files(self):
        path = self._file()
        report = self._close()
        self.assertTrue(report['deleted'])
        self.assertTrue(self._gone())
        self.assertFalse(self._exists(self.private))
        self.assertFalse(path.exists())
        self.assertFalse(closure.home_of(self.leaver.pk).exists())
        self.assertTrue(Notification.objects.filter(recipient=self.admin, kind=closure.CLOSED_KIND).exists())

    def test_what_it_shared_waits_for_an_heir_then_the_account_goes(self):
        job = self._shared()
        report = self._close()
        self.assertEqual((1, 1, False), (report['gone'], report['waiting'], report['deleted']))
        self.leaver.refresh_from_db()
        self.assertFalse(self.leaver.is_active, 'closed at once')
        self.assertFalse(self._exists(self.private), 'what nobody shared does not wait')
        answer_any(self.reader, self._offer(), True)
        share_answer_deadlines_task()
        self.assertTrue(self._gone(), 'the night ends it')
        job.refresh_from_db()
        self.assertEqual(self.reader.pk, job.user_id)

    def test_what_is_transferred_belongs_to_the_named_person_with_its_file(self):
        path = self._file()
        _job_model().objects.filter(pk=self.private.pk).update(
            input_file=path.relative_to(settings.MEDIA_ROOT).as_posix())
        self.assertTrue(self._close(closure.TRANSFER, 'cl_heir')['deleted'])
        self.private.refresh_from_db()
        self.assertEqual(self.heir.pk, self.private.user_id)
        self.assertIn(f'users/{self.heir.pk}/', self.private.input_file.name)
        moved = Path(settings.MEDIA_ROOT) / self.private.input_file.name
        self.assertTrue(moved.exists())
        moved.unlink()

    def test_a_file_that_another_account_uses_stays(self):
        path, free = self._file('used.txt'), self._file('free.txt')
        other = _job(self.reader, batch=_batch(self.reader))
        _job_model().objects.filter(pk=other.pk).update(input_file=path.relative_to(settings.MEDIA_ROOT).as_posix())
        self.assertTrue(self._close()['deleted'])
        self.assertTrue(path.exists())
        self.assertFalse(free.exists())
        self.assertIn('1 fichier(s) restent', Notification.objects.get(kind=closure.CLOSED_KIND).body)

    # ── What nobody can take over ─────────────────────────────────────────────────────────────

    def test_what_nobody_takes_keeps_the_account_until_an_administrator_chooses(self):
        job = self._shared()
        self._close()
        for person in (self.reader, self.admin):                  # everybody asked says no
            for offer in ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN, beneficiary=person,
                                                    state=ObjectGrant.STATE_OFFERED):
                answer_any(person, offer, False)
        report = self._advance()
        self.assertEqual({'nobody': 1}, report['left'])
        self.assertTrue(self._exists(job))
        self.assertFalse(self._gone())
        self.assertEqual(1, Notification.objects.filter(recipient=self.admin, kind=closure.BLOCKED_KIND).count())
        self._advance()
        self.assertEqual(1, Notification.objects.filter(recipient=self.admin, kind=closure.BLOCKED_KIND).count(),
                         'told once, not every night')
        (left,) = closure.inventory(self.leaver)['left']
        self.assertEqual(1, left['count'])
        self.assertTrue(self._close(force=True)['deleted'])
        self.assertFalse(self._exists(job))
        self.assertIn('le compte de son propriétaire est supprimé', Notification.objects.get(
            recipient=self.reader, kind='access_revoked').body)

    def test_a_named_person_receives_what_nobody_took(self):
        job = self._shared()
        with mock.patch('wama.common.services.card_transfer._stages', return_value=[]):
            self.assertTrue(self._close(closure.TRANSFER, 'cl_heir')['deleted'])
        job.refresh_from_db()
        self.assertEqual(self.heir.pk, job.user_id)
        self.assertTrue(ObjectGrant.in_force().filter(object_id=job.pk, beneficiary=self.reader).exists(),
                        'the reader keeps it')

    def test_a_protected_or_personal_element_is_not_transferred_without_being_told(self):
        from wama.common.services.protection import set_level
        set_level(self.leaver, self.private, 'locked')
        said = {'protected': '', 'person': "la voix d'une personne"}
        for reason, subject in said.items():
            with self.subTest(reason=reason), mock.patch.object(
                    _job_model(), 'share_consent_subject', lambda job, subject=subject: subject, create=True):
                report = self._close(closure.TRANSFER, 'cl_heir')
                self.assertEqual({reason: 1}, report['left'])
                self.assertTrue(self._exists(self.private))
        self.assertTrue(self._close(closure.TRANSFER, 'cl_heir', force=True)['deleted'])
        self.assertFalse(self._exists(self.private))

    def test_a_lot_is_not_held_back_by_one_of_its_cards(self):
        from wama.common.services.protection import set_level
        sister = _job(self.leaver, batch=self.lot)
        set_level(self.leaver, self.private, 'locked')
        self.assertEqual({'protected': 1}, self._close(closure.TRANSFER, 'cl_heir')['left'])
        sister.refresh_from_db()
        self.private.refresh_from_db()
        self.assertEqual((self.heir.pk, self.leaver.pk), (sister.user_id, self.private.user_id))

    def test_a_lab_session_is_never_transferred_nor_erased_in_silence(self):
        from wama_lab.cam_analyzer.models import AnalysisSession
        session = AnalysisSession.objects.create(user=self.leaver, name='witness')
        self.assertEqual({'unmovable': 1}, self._close(closure.TRANSFER, 'cl_heir')['left'])
        self.assertTrue(self._exists(session))
        self.assertTrue(self._close()['deleted'], 'chosen : erased')
        self.assertFalse(self._exists(session))

    def test_an_element_that_fails_stays_and_does_not_stop_the_others(self):
        other = _job(self.leaver, batch=_batch(self.leaver))
        real = closure._remove

        def broken(account, entry):
            if entry.target == self.lot:
                raise OSError('disk')
            return real(account, entry)
        with mock.patch.object(closure, '_remove', side_effect=broken), self.assertLogs(closure.logger, 'ERROR'):
            report = self._close()
        self.assertEqual({'failed': 1}, report['left'])
        self.assertEqual((True, False), (self._exists(self.private), self._exists(other)))
        self.assertFalse(self._gone())

    def _two_shared_cards(self):
        """A lot of two shared cards, one of which carries a person's voice : it cannot change hands."""
        lot = _batch(self.leaver)
        voice, plain = _job(self.leaver, batch=lot), _job(self.leaver, batch=lot)
        for job in (voice, plain):
            share_with_person(self.leaver, job, _job_model(), self.reader, 'read')
        patch = mock.patch.object(_job_model(), 'share_consent_subject',
                                  lambda job: "la voix d'une personne" if job.pk == voice.pk else '', create=True)
        patch.start()
        self.addCleanup(patch.stop)
        return voice, plain

    def test_one_card_that_cannot_be_ceded_holds_back_itself_alone(self):
        voice, plain = self._two_shared_cards()
        report = self._close()
        self.assertEqual(({'person': 1}, 1), (report['left'], report['waiting']))
        answer_any(self.reader, self._offer(), True)
        plain.refresh_from_db()
        self.assertEqual(self.reader.pk, plain.user_id)
        self.assertTrue(self._exists(voice))

    def test_erasing_too_erases_only_what_cannot_be_ceded(self):
        voice, plain = self._two_shared_cards()
        self.assertEqual(1, self._close(force=True)['waiting'])
        self.assertEqual((False, True), (self._exists(voice), self._exists(plain)))

    def test_erasing_too_never_makes_up_for_a_recipient_who_left_or_a_failure(self):
        with mock.patch.object(closure, '_launch'):
            closure.close(self.admin, self.leaver, closure.TRANSFER, 'cl_heir', force=True)
        User.objects.filter(pk=self.heir.pk).update(is_active=False)
        self.assertEqual({'recipient': 1}, self._advance()['left'])
        User.objects.filter(pk=self.heir.pk).update(is_active=True)
        with mock.patch('wama.common.services.card_transfer._hand_over_files', side_effect=OSError('disk')), \
                self.assertLogs(closure.logger, 'ERROR'):
            self.assertEqual({'failed': 1}, self._advance()['left'])
        self.assertTrue(self._exists(self.private))

    def test_a_lab_analysis_still_running_is_waited_for(self):
        from wama_lab.cam_analyzer.models import AnalysisSession
        session = AnalysisSession.objects.create(user=self.leaver, name='witness', status='processing')
        with mock.patch('wama.common.services.share_removal._stop_first', return_value=False):
            self.assertEqual({'running': 1}, self._close(force=True)['left'])
            self.assertTrue(self._exists(session))
            with mock.patch.object(closure, 'RUN_AT_MOST', timedelta(0)):          # its worker died : no longer waited for
                self.assertTrue(self._advance()['deleted'])

    def test_a_failure_puts_the_file_back_where_its_card_says(self):
        path = self._file()
        name = path.relative_to(settings.MEDIA_ROOT).as_posix()
        _job_model().objects.filter(pk=self.private.pk).update(input_file=name)
        with mock.patch('wama.common.services.card_transfer._record_consents', side_effect=OSError('late')), \
                self.assertLogs(closure.logger, 'ERROR'):
            self.assertEqual({'failed': 1}, self._close(closure.TRANSFER, 'cl_heir')['left'])
        self.private.refresh_from_db()
        self.assertEqual((self.leaver.pk, name), (self.private.user_id, self.private.input_file.name))
        self.assertTrue(path.exists())

    def test_an_erasure_that_was_asked_for_is_answered_first(self):
        """Given to an heir, what its owner wanted erased everywhere would live on."""
        from wama.common.services.share_removal import request_erasure
        job = self._shared()
        _use(self.reader, job)                                     # so an administrator has to answer
        request_erasure(self.leaver, job.batch, _job_model())
        self.assertEqual(1, self._close()['waiting'])
        self.assertFalse(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN).exists(), 'offered to nobody')
        answer_any(self.admin, ObjectGrant.objects.get(level=ObjectGrant.LEVEL_ERASE), True)
        self.assertFalse(self._exists(job))
        self.assertTrue(self._advance()['deleted'])

    def test_an_account_whose_line_resists_is_said_to_the_administrator(self):
        with mock.patch.object(closure, '_leave', side_effect=RuntimeError('row')), self.assertLogs(closure.logger, 'ERROR'):
            self.assertEqual({'failed': 1}, self._close()['left'])
        self.assertTrue(Notification.objects.filter(recipient=self.admin, kind=closure.BLOCKED_KIND).exists())

    def test_django_s_own_site_does_not_delete_an_account(self):
        self.admin.is_staff = self.admin.is_superuser = True
        self.admin.save()
        self.client.force_login(self.admin)
        self.assertEqual(200, self.client.get(reverse('admin:auth_user_change', args=[self.leaver.pk])).status_code)
        self.assertEqual(403, self.client.post(reverse('admin:auth_user_delete', args=[self.leaver.pk]),
                                               {'post': 'yes'}).status_code)
        self.assertFalse(self._gone())

    # ── While it works ───────────────────────────────────────────────────────────────────────

    def test_the_choice_in_force_is_read_again_for_every_element(self):
        """The administrator changes their mind while the task is at work."""
        _job(self.leaver, batch=_batch(self.leaver))
        real, seen = closure._settle, []

        def changing(account, entry, plan, heir):
            seen.append(plan['choice'])
            outcome = real(account, entry, plan, heir)
            closure._keep(account, {**closure.plan_of(account), 'choice': closure.TRANSFER, 'recipient': self.heir.pk})
            return outcome
        with mock.patch.object(closure, '_settle', side_effect=changing):
            self._close()
        self.assertEqual([closure.ERASE, closure.TRANSFER], seen)

    def test_an_account_reopened_during_the_work_is_not_deleted(self):
        real = closure._settle

        def reopened(*args):
            outcome = real(*args)
            User.objects.filter(pk=self.leaver.pk).update(is_active=True)
            return outcome
        with mock.patch.object(closure, '_settle', side_effect=reopened):
            self.assertFalse(self._close()['deleted'])
        self.assertFalse(self._gone())

    # ── What belongs to the others ───────────────────────────────────────────────────────────

    def test_the_named_person_is_told_once_and_no_longer_receives_what_is_theirs(self):
        job = self._shared()
        share_with_person(self.leaver, job, _job_model(), self.heir, 'read')
        with mock.patch('wama.common.services.card_transfer._stages', return_value=[]):
            self.assertTrue(self._close(closure.TRANSFER, 'cl_heir')['deleted'])
        self.assertIn('2 élément(s)', Notification.objects.get(recipient=self.heir, kind='card_transferred').title)
        self.assertFalse(ObjectGrant.in_force().filter(object_id=job.pk, beneficiary=self.heir).exists())
        self.assertEqual({self.reader.pk}, set(Notification.objects.filter(
            kind='ownership_changed').values_list('recipient_id', flat=True)))

    def test_what_was_offered_to_it_goes_to_the_next_person(self):
        from wama.common.services.card_transfer import relinquish_element
        job = _job(self.reader, batch=_batch(self.reader))
        for person, mode in ((self.leaver, 'collaborate'), (self.heir, 'read')):
            share_with_person(self.reader, job, _job_model(), person, mode)
        relinquish_element(job)
        self.assertEqual(self.leaver.pk, self._offer().beneficiary_id)
        self.assertTrue(self._close()['deleted'])
        self.assertEqual(self.heir.pk, self._offer().beneficiary_id)

    def test_a_removal_for_all_that_waited_only_for_it_is_settled(self):
        from wama.common.services.share_removal import request_removal
        lot = _batch(self.reader)
        job = _job(self.reader, batch=lot)
        share_with_person(self.reader, job, _job_model(), self.leaver, 'read')
        _use(self.leaver, job)
        request_removal(self.reader, lot, _job_model())
        self.assertTrue(self._exists(job), 'its answer is awaited')
        self.assertTrue(self._close()['deleted'])
        self.assertFalse(self._exists(job))

    def test_the_lines_of_a_card_it_gave_follow_the_card(self):
        from wama.common.models import ElementInput, InputProvenance
        from wama.common.services.process_runs import address
        kept, gone = self.private, _job(self.leaver, batch=_batch(self.leaver))
        for job in (kept, gone):
            InputProvenance.objects.create(app=job._meta.app_label, object_type=type(job).__name__, object_id=job.pk,
                                           field='input_file', kind='url', ref='https://x.test/a', user=self.leaver)
            ElementInput.objects.create(**address(job), port='reference', user=self.leaver)
        _job_model().objects.filter(pk=kept.pk).update(user=self.heir)
        type(self.lot).objects.filter(pk=self.lot.pk).update(user=self.heir)
        self.assertTrue(self._close()['deleted'])
        self.assertEqual([(kept.pk, self.heir.pk)], list(InputProvenance.objects.filter(
            object_id__in=[kept.pk, gone.pk], app=kept._meta.app_label).values_list('object_id', 'user_id')))
        self.assertEqual(self.heir.pk, ElementInput.objects.get(**address(kept)).user_id)

    def test_a_file_cited_inside_the_graph_of_a_pipeline_stays(self):
        from wama.studio.models import StudioPipeline
        path = self._file('cited.txt')
        StudioPipeline.objects.create(user=self.reader, name='cl', graph={'nodes': [
            {'params': {'file': path.relative_to(settings.MEDIA_ROOT).as_posix()}}]})
        self.assertTrue(self._close()['deleted'])
        self.assertTrue(path.exists())

    def test_a_file_that_resists_is_not_said_to_be_used_by_others(self):
        self._file()
        with mock.patch.object(Path, 'unlink', side_effect=OSError('held')), self.assertLogs(closure.logger, 'WARNING'):
            self.assertTrue(self._close()['deleted'])
        said = Notification.objects.get(kind=closure.CLOSED_KIND).body
        self.assertIn("n'ont pas pu être supprimés", said)
        self.assertNotIn('restent sur le disque', said)

    # ── Catalogue rows and what is personal ──────────────────────────────────────────────────

    def _rows(self):
        return [PromptSkill.objects.create(owner=self.leaver, name='cl-skill'),
                Manifest.objects.create(manifest_kind='function', key='cl_function', name='cl', owner=self.leaver)]

    def test_no_private_row_ever_becomes_a_system_one(self):
        rows = self._rows()
        self.assertTrue(self._close()['deleted'])
        self.assertEqual([False, False], [self._exists(row) for row in rows])

    def test_a_row_changes_author_like_a_card_and_its_name_is_numbered_when_taken(self):
        rows = self._rows()
        PromptSkill.objects.create(owner=self.heir, name='cl-skill')
        self.assertTrue(self._close(closure.TRANSFER, 'cl_heir')['deleted'])
        for row in rows:
            row.refresh_from_db()
            self.assertEqual(self.heir.pk, getattr(row, f'{owner_field_of(type(row))}_id'))
        self.assertEqual('cl-skill-2', rows[0].name)

    def test_a_row_the_recipient_already_has_stays_until_chosen(self):
        for owner in (self.leaver, self.heir):
            Pronunciation.objects.create(owner=owner, term='WAMA', language='fr', spelling='ouama')
        self.assertEqual({'twin': 1}, self._close(closure.TRANSFER, 'cl_heir')['left'])

    def test_a_shared_row_is_offered_to_those_who_received_it(self):
        skill = self._rows()[0]
        share_with_person(self.leaver, skill, None, self.reader, 'read')
        self.assertEqual(1, self._close()['waiting'])
        answer_any(self.reader, self._offer(), True)
        self.assertTrue(self._advance()['deleted'])
        skill.refresh_from_db()
        self.assertEqual(self.reader.pk, skill.owner_id)

    def test_an_installed_model_is_uninstalled_first(self):
        """Its row alone removed, the synchronisation would bring its weights back as everybody's."""
        from wama.model_manager.models import AIModel
        row = AIModel.objects.create(model_key='cl:model', name='cl', source='cl', model_type='llm',
                                     is_downloaded=True, visibility='private', **{owner_field_of(AIModel): self.leaver})
        self.assertEqual({'installed': 1}, self._close(force=True)['left'])
        AIModel.objects.filter(pk=row.pk).update(visibility='public')             # shared, and nobody takes it
        with mock.patch('wama.common.services.card_transfer._stages', return_value=[]):
            self.assertEqual({'installed': 1}, self._advance()['left'])
        self.assertTrue(self._exists(row))
        AIModel.objects.filter(pk=row.pk).update(is_downloaded=False, visibility='private')
        self.assertTrue(self._advance()['deleted'])
        self.assertFalse(self._exists(row))

    def test_a_shared_personal_row_is_counted_and_its_reader_told(self):
        from wama.common.models import Binder
        binder = Binder.objects.create(user=self.leaver, name='cl-binder')
        ObjectGrant.objects.create(object_type=binder._meta.label, object_id=binder.pk, beneficiary=self.reader,
                                   level=ObjectGrant.LEVEL_READ, granted_by=self.leaver,
                                   state=ObjectGrant.STATE_GRANTED)
        self.assertEqual([1], [line['shared'] for line in closure.inventory(self.leaver)['personal']])
        self.assertTrue(self._close()['deleted'])
        self.assertTrue(Notification.objects.filter(recipient=self.reader, kind='access_revoked').exists())

    def test_every_catalogue_family_is_read_by_its_registry(self):
        found = {type(row) for row in closure.catalogue_rows(self.leaver)}
        self.assertEqual(set(), found)
        self._rows()
        self.assertEqual({PromptSkill, Manifest}, {type(row) for row in closure.catalogue_rows(self.leaver)})
        self.assertIn('skills', [r.key for r in closure._families(MIXED)])

    def test_its_memories_leave_with_it_and_its_project_stays(self):
        memory = MemoryItem.objects.create(user=self.leaver, content='x', kind=MemoryItem._meta.get_field('kind').choices[0][0])
        project = Project.objects.create(code='CLP', name='clp', owner=self.leaver)
        self.assertTrue(self._close(closure.TRANSFER, 'cl_heir')['deleted'])
        self.assertFalse(self._exists(memory))
        project.refresh_from_db()
        self.assertIsNone(project.owner_id)

    # ── The gesture ──────────────────────────────────────────────────────────────────────────

    def test_reopening_the_account_stops_everything(self):
        from wama.accounts.moderation import STATE_CLOSING, account_state, activate_accounts, pending_login
        job = self._shared()
        self._close()
        self.leaver.refresh_from_db()
        pending_login(self.leaver)                                 # the person came back : it is still closing
        self.assertEqual(STATE_CLOSING, account_state(self.leaver))
        activate_accounts([self.leaver])
        self.assertEqual({}, closure.plan_of(self.leaver))
        self.assertFalse(ObjectGrant.objects.filter(level=ObjectGrant.LEVEL_OWN,
                                                    state=ObjectGrant.STATE_OFFERED).exists())
        self.assertEqual({}, self._advance())
        job.refresh_from_db()
        self.assertEqual(self.leaver.pk, job.user_id)
        self.assertTrue(Notification.objects.filter(recipient=self.reader, kind='ownership_expired').exists())
        self._close()
        self.assertEqual(self.reader.pk, self._offer().beneficiary_id, 'closed again, the same person is asked again')

    def test_what_the_person_had_given_up_before_stays_offered_when_the_account_reopens(self):
        from wama.common.services.card_transfer import relinquish_element
        relinquish_element(self._shared())
        self._close()
        closure.cancel(self.leaver)
        self.assertEqual(self.reader.pk, self._offer().beneficiary_id)
        self._close()
        with mock.patch('wama.common.services.card_transfer._stages', return_value=[('admins', [self.admin])]):
            answer_any(self.reader, self._offer(), False)          # it moved on to the next while closing
        closure.cancel(self.leaver)
        self.assertEqual(self.admin.pk, self._offer().beneficiary_id)

    def test_who_cannot_be_deleted_and_who_cannot_delete(self):
        guest, _ = User.objects.get_or_create(username='anonymous')
        for admin, account, recipient in ((self.admin, self.admin, ''), (self.admin, guest, ''),
                                          (self.reader, self.leaver, ''), (self.admin, self.leaver, 'cl_leaver'),
                                          (self.admin, self.leaver, 'nobody_here')):
            with self.subTest(admin=admin.username, account=account.username, recipient=recipient):
                with self.assertRaises(closure.ClosureRefused):
                    closure.close(admin, account, closure.TRANSFER if recipient else closure.ERASE, recipient)
        self.leaver.refresh_from_db()
        self.assertTrue(self.leaver.is_active)

    def test_the_page_counts_without_naming_and_the_gesture_goes_through_the_choices(self):
        self._shared()
        self.client.force_login(self.admin)
        answer = self.client.get(reverse('accounts:user-contents', args=[self.leaver.pk]))
        data = answer.json()
        self.assertEqual((2, 1), (data['total'], data['shared']))
        self.assertNotIn('witness.png', answer.content.decode())
        with mock.patch.object(closure, '_launch') as launched, self.captureOnCommitCallbacks(execute=True):
            said = self.client.post(reverse('accounts:user-delete', args=[self.leaver.pk]),
                                    {'choice': 'transfer', 'recipient': 'cl_heir'}).json()
        self.assertTrue(said['success'], said)
        launched.assert_called_once_with(self.leaver.pk)
        plan = closure.plan_of(self.leaver)
        self.assertEqual(('transfer', self.heir.pk, False), (plan['choice'], plan['recipient'], plan['force']))
        self.client.force_login(self.reader)
        for name in ('user-contents', 'user-delete'):
            self.assertNotEqual(200, self.client.get(reverse(f'accounts:{name}', args=[self.leaver.pk])).status_code)

    def test_the_assistant_asks_first_and_never_names_an_element(self):
        from wama import tool_api
        self.assertIn('error', tool_api.get_account_contents(self.reader, 'cl_leaver'))
        self.assertIn('error', tool_api.delete_account(self.reader, 'cl_leaver', confirm=True))
        self.assertNotIn('witness', str(tool_api.get_account_contents(self.admin, 'cl_leaver')))
        asked = tool_api.delete_account(self.admin, 'cl_leaver')
        self.assertTrue(asked['awaiting_confirmation'])
        self.assertEqual({}, closure.plan_of(self.leaver))
        with mock.patch.object(closure, '_launch'):
            self.assertTrue(tool_api.delete_account(self.admin, 'cl_leaver', confirm=True)['started'])
        self.assertEqual('erase', closure.plan_of(self.leaver)['choice'])

    def test_a_running_element_is_stopped_before_it_goes(self):
        _job_model().objects.filter(pk=self.private.pk).update(status='RUNNING', task_id='cl-task')
        with mock.patch('celery.app.control.Control.revoke') as revoked:
            self.assertTrue(self._close()['deleted'])
        self.assertEqual(['cl-task'], [call.args[0] for call in revoked.call_args_list])
        self.assertFalse(self._exists(self.private))


class TheWindowSaysWhatWillHappenTest(SimpleTestCase):

    def test_the_sentences_are_counts_in_plain_words(self):
        from py_mini_racer import MiniRacer
        source = (Path(settings.BASE_DIR) / 'wama/accounts/static/accounts/js/account-closure.js').read_text(encoding='utf-8')
        engine = MiniRacer()
        engine.eval('var window = this;' + source)
        said = engine.eval("""WamaAccountClosure.describe({total: 3, shared: 1, held: 0, projects: 2, files: 4, size_mb: 1.5,
            families: [{label: 'Converter', total: 3, shared: 1}], personal: [{label: 'Discussions', total: 5}]})
            .map(function (line) { return line.text; }).join('\\n')""")
        for part in ('Converter : 3 (dont 1 partagé)', '1 élément est partagé', 'Discussions (5)',
                     '2 projets restent', '4 (1.5 Mo)'):
            self.assertIn(part, said)
        self.assertNotIn('en cours', said)
        closing = engine.eval("""WamaAccountClosure.describe({closing: true, total: 1, waiting: 1,
            left: [{count: 2, reason: 'sont partagés'}]}).map(function (line) { return line.text; }).join('\\n')""")
        for part in ('en cours', '1 élément partagé attend', '2 éléments : sont partagés'):
            self.assertIn(part, closing)
