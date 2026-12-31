"""DELETING AN ACCOUNT, with choices (`accounts.closure`, 2026-12-29).

What the account shared goes to those who received it, the rest follows the administrator's choice, and
nothing disappears without having been said. The contract is tested on the FAMILIES as they are declared
(journal sources, registries, scoped models) : a new app, a new catalogue enters without a line here."""
import json
import re
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase
from django.urls import reverse
from django.utils import timezone

from wama.accounts import closure, closure_review
from wama.accounts.models import UserProfile
from wama.accounts.permissions import set_account_tier, set_managed_units
from wama.common import sandbox
from wama.common.models import (Conversation, Manifest, MemoryItem, Notification, ObjectGrant, OrgUnit, Project,
                                PromptSkill, Pronunciation, RagChunk, RagDocument, ScopedVisibility, owner_field_of)
from wama.common.registries import CARRIED, MIXED, REGISTRIES
from wama.common.services.access_requests import answer_any
from wama.common.services.sharing import share_with_person
from wama.common.tasks import close_account_task, share_answer_deadlines_task
from wama.common.tests.tests_person_sharing import _batch, _job, _job_model, _use

User = get_user_model()


class RemovedAppTest(TestCase):

    def test_an_app_removed_since_the_start_holds_nothing_and_the_account_waits_for_the_restart(self):
        """Its code is still loaded, its tables are gone : asking them would stop every closure until WAMA restarts."""
        model = _job_model()
        with mock.patch.object(sandbox, 'LABEL_RE', re.compile(rf'^{model._meta.app_label}$')):
            self.assertEqual(set(), closure.removed_apps())
            self.assertIn(model, closure.element_models())
            tables = closure._tables() - {model._meta.db_table}
            with mock.patch.object(closure, '_tables', return_value=tables):
                self.assertEqual({model._meta.app_label}, closure.removed_apps())
                self.assertNotIn(model, closure.element_models())
        admin, leaver = (User.objects.create_user(name, password='x') for name in ('ra_admin', 'ra_leaver'))
        set_account_tier(admin, 'admin')
        with mock.patch.object(closure, 'removed_apps', return_value={'gone_01'}), mock.patch.object(closure, '_launch'):
            closure.close(admin, leaver, closure.ERASE)
            self.assertEqual({'restart': 1}, closure.advance(User.objects.get(pk=leaver.pk))['left'])
        self.assertTrue(User.objects.filter(pk=leaver.pk).exists())
        self.assertTrue(closure.advance(User.objects.get(pk=leaver.pk))['deleted'], 'once restarted')


class EveryFamilyIsCoveredTest(TestCase):

    def test_no_family_with_an_owner_escapes_the_deletion_of_an_account(self):
        """A scoped model is a work element, its lot, or a declared family — else its rows would go by cascade."""
        from wama.common.utils.batch_common import batch_model_for
        elements = set(closure.element_models())
        covered = elements | {batch_model_for(m) for m in elements}
        covered |= {apps.get_model(r.owner_model) for r in REGISTRIES.values() if r.provenance in CARRIED}
        covered.add(apps.get_model('common.RagChunk'))            # the pieces of a RagDocument, not elements
        missed = [m._meta.label for m in apps.get_models() if issubclass(m, ScopedVisibility) and m not in covered]
        self.assertEqual([], missed)


class ClosingScene(TestCase):
    """An account that leaves, an administrator, a reader, an heir."""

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

    def _close(self, *choice, **options):
        with mock.patch.object(closure, '_launch'):
            closure.close(self.admin, self.leaver, *(choice or (closure.ERASE,)), **options)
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

    def _rows(self):
        return [PromptSkill.objects.create(owner=self.leaver, name='cl-skill'),
                Manifest.objects.create(manifest_kind='function', key='cl_function', name='cl', owner=self.leaver)]


class ClosingAnAccountTest(ClosingScene):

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
        # Its share is gone; the only line left is the memory of the handover (`card_transfer.keep_handover`).
        self.assertEqual([ObjectGrant.LEVEL_OWN], list(ObjectGrant.in_force().filter(
            object_id=job.pk, object_type=job._meta.label, beneficiary=self.heir).values_list('level', flat=True)))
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
            {'id': 'a', 'app': 'text_input', 'params': {'file': path.relative_to(settings.MEDIA_ROOT).as_posix()}}]})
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

    def test_its_memories_leave_with_it_and_a_project_follows_the_choice_only_when_nobody_else_is_in(self):
        from wama.common.models import ProjectMembership
        memory = MemoryItem.objects.create(user=self.leaver, content='x', kind=MemoryItem._meta.get_field('kind').choices[0][0])
        alone, common = (Project.objects.create(code=code, name=code, owner=self.leaver) for code in ('CLP', 'CLQ'))
        ProjectMembership.objects.create(project=common, user=self.reader, role='member')
        found = closure.inventory(self.leaver)
        self.assertEqual((2, 1), (found['projects'], found['projects_alone']))
        self.assertTrue(self._close(closure.TRANSFER, 'cl_heir')['deleted'])
        self.assertFalse(self._exists(memory))
        for project, owner in ((alone, self.heir.pk), (common, None)):
            project.refresh_from_db()
            self.assertEqual((owner, owner), (project.owner_id, project.lead_id))
        self.assertEqual('lead', alone.memberships.get(user=self.heir).role)

    def test_erased_with_the_account_a_project_goes_only_when_nobody_else_is_in(self):
        from wama.common.models import ProjectMembership
        alone, common = (Project.objects.create(code=code, name=code, owner=self.leaver) for code in ('CLP', 'CLQ'))
        ProjectMembership.objects.create(project=common, user=self.reader, role='member')
        self.assertTrue(self._close()['deleted'])
        self.assertEqual([False, True], [self._exists(p) for p in (alone, common)])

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
        self.assertEqual('review', closure.plan_of(self.leaver)['choice'], 'nothing is erased unless it is asked')

    def test_a_running_element_is_stopped_before_it_goes(self):
        _job_model().objects.filter(pk=self.private.pk).update(status='RUNNING', task_id='cl-task')
        with mock.patch('celery.app.control.Control.revoke') as revoked:
            self.assertTrue(self._close()['deleted'])
        self.assertEqual(['cl-task'], [call.args[0] for call in revoked.call_args_list])
        self.assertFalse(self._exists(self.private))


class AnotherPersonReviewsTest(ClosingScene):
    """« Faire examiner » (`closure_review`): nothing moves until a person keeps or rejects each element, on one page."""

    def _review(self, who='cl_admin', **options):
        return self._close(closure.REVIEW, who, **options)

    def _binder(self, name='Essais'):
        from wama.common.services import binders
        row = binders.create(self.leaver, name)
        binders.file(self.leaver, row.pk, [('converter', binders.BATCH, self.lot.pk)])
        return row

    def _responsible(self):
        unit = OrgUnit.objects.create(code='CLU', name='clu')
        UserProfile.objects.update_or_create(user=self.leaver, defaults={'org_entity_code': 'CLU'})
        UserProfile.objects.update_or_create(user=self.heir, defaults={'org_entity_code': 'CLU'})
        set_managed_units(self.heir, ['CLU'])
        for account in (self.leaver, self.heir):
            account.refresh_from_db()
        return unit

    def _memory(self, kind=MemoryItem.KIND_PROCEDURAL, **fields):
        return MemoryItem.objects.create(user=self.leaver, content='convert first, then crop', kind=kind, **fields)

    def _key(self, obj):
        return closure_review._key(obj)

    def _decide(self, objects, keep, scope='', person=None, **options):
        with mock.patch.object(closure, '_launch') as launched, self.captureOnCommitCallbacks(execute=True):
            said = closure_review.decide(person or self.admin, self.leaver.pk, [self._key(o) for o in objects], keep, scope, **options)
        self.launched = launched.called
        return said

    def _tiles(self, person=None):
        return {tile['key']: tile for tile in closure_review.board(person or self.admin, self.leaver.pk)['tiles']}

    def _held(self, *held):
        """`held` protected (`protection.protected_elements`, where every reader asks)."""
        from wama.common.services import protection
        wanted = {(type(o), o.pk) for o in held}
        patch = mock.patch.object(protection, 'protected_elements',
                                  side_effect=lambda found: [(o, 'sensitive') for o in found if (type(o), o.pk) in wanted])
        patch.start()
        self.addCleanup(patch.stop)

    # ── Nothing moves before a decision ───────────────────────────────────────────────

    def test_everything_stays_until_it_is_decided_and_the_reviewer_is_told_once(self):
        skill, manifest = self._rows()
        report = self._review()
        self.assertEqual((3, False, {}), (report['to_review'], report['deleted'], report['left']))
        self.private.refresh_from_db()
        self.assertEqual(self.leaver.pk, self.private.user_id)
        self.assertEqual({self._key(o) for o in (self.lot, skill, manifest)}, set(self._tiles()))
        told = Notification.objects.get(recipient=self.admin, kind='account_review')
        self.assertEqual(closure_review.review_url(self.leaver.pk), told.url)
        self.assertNotIn('witness', told.title + told.body)
        self._advance()
        self.assertEqual(1, Notification.objects.filter(kind='account_review').count())

    def test_kept_is_theirs_rejected_is_erased_and_the_account_goes_when_all_is_decided(self):
        path = self._file('review.txt')
        type(self.private).objects.filter(pk=self.private.pk).update(
            input_file=str(path.relative_to(settings.MEDIA_ROOT)).replace('\\', '/'))
        skill, manifest = self._rows()
        self._review()
        said = self._decide([skill], True)
        self.assertEqual((True, 2, False), (said['results'][0]['done'], said['remaining'], said['finished']))
        self.assertFalse(self.launched)
        skill.refresh_from_db()
        self.assertEqual((self.admin.pk, 'private'), (skill.owner_id, skill.visibility))
        said = self._decide([manifest, self.lot], False)
        self.assertEqual(([True, True], True), ([r['done'] for r in said['results']], said['finished']))
        self.assertEqual([False] * 3, [self._exists(o) for o in (manifest, self.lot, self.private)])
        self.assertTrue(self.launched)
        self.assertTrue(self._advance()['deleted'])
        self.assertFalse(path.exists(), 'its file goes with the account')
        self.assertTrue(self._exists(skill))

    def test_what_is_kept_opens_to_the_chosen_level_in_the_same_gesture(self):
        skill, _manifest = self._rows()
        self._review()
        for obj in (skill, self.lot):
            self.assertIn('public', [c['value'] for c in self._tiles()[self._key(obj)]['scopes']])
        said = self._decide([skill, self.lot], True, 'public')
        self.assertEqual([True, True], [r['done'] for r in said['results']], said)
        for obj in (skill, self.lot, self.private):
            obj.refresh_from_db()
            self.assertEqual('public', obj.visibility)

    def test_a_level_that_is_refused_keeps_nothing(self):
        """Kept without its level, it would be private with the reviewer while they believe it shared."""
        from wama.common.services import sharing
        skill, _manifest = self._rows()
        self._review()
        self.assertIn('offerte', self._decide([skill], True, 'unit:999999')['results'][0]['reason'])
        with mock.patch.object(sharing, 'share_scope', side_effect=sharing.RefusDePartage('no')):
            said = self._decide([skill], True, 'public')['results'][0]
        self.assertEqual((False, 'no'), (said['done'], said['reason']))
        skill.refresh_from_db()
        self.assertEqual(self.leaver.pk, skill.owner_id)

    def test_one_card_of_a_batch_is_decided_alone(self):
        other = _job(self.leaver, batch=self.lot)
        self._review()
        tile = self._tiles()[self._key(self.lot)]
        self.assertEqual({self._key(self.private), self._key(other)}, {card['key'] for card in tile['cards']})
        self.assertTrue(self._decide([other], False)['results'][0]['done'])
        self.assertEqual((False, True), (self._exists(other), self._exists(self.private)))
        self.assertTrue(self._decide([self.private], True)['results'][0]['done'])
        self.private.refresh_from_db()
        self.assertEqual(self.admin.pk, self.private.user_id)

    def test_what_someone_else_decided_in_between_is_not_said_done(self):
        """Two reviewers on the same page: the second learns it, whatever the instant."""
        skill, _manifest = self._rows()
        self._review()
        with mock.patch.object(closure, '_still_theirs', return_value=False):
            said = self._decide([skill], True)['results'][0]
        self.assertEqual((False, closure_review.REFUSALS['gone']), (said['done'], said['reason']))

    def test_reading_the_review_does_not_cost_more_with_each_batch(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        def cost():
            with CaptureQueriesContext(connection) as seen:
                for entry in closure_review.to_review(self.leaver, closure.plan_of(self.leaver)):
                    entry.objects()
            return len(seen)
        self._review()
        before = cost()
        for _n in range(4):
            _job(self.leaver, batch=_batch(self.leaver))
        self.assertEqual(before, cost())

    def test_an_element_already_decided_or_never_left_is_not_touched(self):
        foreign = _job(self.reader, batch=_batch(self.reader))
        self._review()
        self._decide([self.lot], True)
        for obj in (self.lot, foreign):
            with self.assertRaises(closure_review.ReviewRefused) if not closure.plan_of(self.leaver) else mock.MagicMock():
                self.assertFalse(self._decide([obj], False)['results'][0]['done'])
            self.assertTrue(self._exists(obj))

    # ── Every nature of element ───────────────────────────────────────────────────

    def test_every_family_of_its_author_comes_to_the_review(self):
        """A binder, a document, a discussion, a memory: each one is a card to check."""
        binder = self._binder()
        document = RagDocument.objects.create(user=self.leaver, source_id='adhoc:cl', source_ref='note')
        RagChunk.objects.create(user=self.leaver, source_kind='doc', source_id='adhoc:cl', content='texte', content_hash='h')
        talk = Conversation.objects.create(user=self.leaver, surface='discord', thread_key='42', title='direct')
        memory = self._memory()
        unlisted = [Conversation.objects.create(user=self.leaver, surface='api', thread_key='k', title='api'),
                    Conversation.objects.create(user=self.leaver, surface='discord', thread_key='7', title='room', shared=True)]
        self._review()
        tiles = self._tiles()
        kept = (binder, document, talk, memory)
        self.assertEqual({self._key(o) for o in (self.lot, *kept)}, set(tiles))
        self.assertEqual('texte', tiles[self._key(document)]['text'])
        self.assertIn('convert first', tiles[self._key(memory)]['text'])
        self.assertEqual(reverse('common:discussion_read', args=[talk.pk]), tiles[self._key(talk)]['url'])
        said = self._decide((self.lot, *kept), True)
        self.assertEqual([True] * 5, [r['done'] for r in said['results']], said)
        for row in kept:
            row.refresh_from_db()
            self.assertEqual(self.admin.pk, row.user_id)
        self.assertEqual('web', talk.surface, 'a private message becomes a discussion of the web')
        self.assertEqual(1, document.chunks().count())
        from wama.common.services import binders
        self.assertEqual([str(self.lot.pk)], [i['element_id'] for g in binders.contents(self.admin, binder.pk) for i in g['items']])
        self.assertTrue(self._advance()['deleted'])
        self.assertEqual([False, False], [self._exists(row) for row in unlisted])

    def test_memories_not_validated_are_examined_but_not_the_trace_of_a_card_nor_a_forgotten_one(self):
        wanted = [self._memory(), self._memory(MemoryItem.KIND_SEMANTIC, approved_at=timezone.now())]
        self._memory(MemoryItem.KIND_EPISODIC)
        self._memory(valid_to=timezone.now())
        self._review()
        found = {key for key in self._tiles() if key.startswith('common.memoryitem')}
        self.assertEqual({self._key(m) for m in wanted}, found)
        line = next(p for p in closure.inventory(self.leaver)['personal'] if p['becomes'] == 'examined')
        self.assertEqual((4, 2), (line['total'], line['examined']))

    def test_a_memory_kept_is_validated_and_only_an_administrator_opens_it_to_all(self):
        self._responsible()
        first, second = self._memory(), self._memory(MemoryItem.KIND_SEMANTIC)
        self._review()
        theirs = self._tiles(self.heir)[self._key(first)]
        self.assertEqual(([], True), (theirs['scopes'], 'un administrateur' in theirs['note']), 'it would serve them alone: said')
        self.assertEqual('', self._tiles()[self._key(first)]['note'])
        self.assertIn('public', [c['value'] for c in self._tiles()[self._key(first)]['scopes']])
        self.assertTrue(self._decide([first], True, 'public')['results'][0]['done'])
        self.assertTrue(self._decide([second], True, person=self.heir)['results'][0]['done'])
        for memory in (first, second):
            memory.refresh_from_db()
        self.assertEqual((True, 'public'), (first.is_active, first.visibility))
        self.assertEqual((True, 'private', self.heir.pk), (second.is_active, second.visibility, second.user_id))

    def test_a_transfer_never_hands_over_a_memory_and_a_discussion_only_when_asked(self):
        talk = Conversation.objects.create(user=self.leaver, surface='web', thread_key='a', title='a')
        held = Conversation.objects.create(user=self.leaver, surface='web', thread_key='b', title='b')
        self._memory()
        self._held(held)
        def read(**plan):
            return {o.pk for o in closure.personal_rows(self.leaver, plan)}
        self.assertEqual(set(), read(choice=closure.TRANSFER, personal=False))
        self.assertEqual({talk.pk}, read(choice=closure.TRANSFER, personal=True))
        self.assertEqual(set(), read(choice=closure.ERASE, personal=True))
        self.assertEqual(3, len(closure.personal_rows(self.leaver, {'choice': closure.REVIEW})))

    def test_two_first_threads_never_collide(self):
        """The empty key is EVERYONE's first thread."""
        mine = Conversation.objects.create(user=self.admin, surface='web', thread_key='', title='mine')
        first = Conversation.objects.create(user=self.leaver, surface='web', thread_key='', title='first')
        self._review()
        self.assertTrue(self._decide([first], True)['results'][0]['done'])
        first.refresh_from_db()
        self.assertEqual((self.admin.pk, 'web'), (first.user_id, first.surface))
        self.assertNotEqual(mine.thread_key, first.thread_key)

    # ── What cannot be decided, and by whom ───────────────────────────────────────

    def test_what_is_protected_or_shared_is_left_to_an_administrator_and_never_named(self):
        self._responsible()
        skill, manifest = self._rows()
        self._held(skill)
        self._review()
        board = closure_review.board(self.heir, self.leaver.pk)
        self.assertEqual(({self._key(self.lot), self._key(manifest)}, 1), ({t['key'] for t in board['tiles']}, board['reserved']))
        self.assertEqual(closure_review.RESERVED, self._decide([skill], True, person=self.heir)['results'][0]['reason'])
        self.assertEqual([2, 3], [closure_review.waiting(p)[0]['count'] for p in (self.heir, self.admin)])
        self.assertEqual((True, False), (closure_review.readable(self.admin, skill), closure_review.readable(self.heir, skill)))
        self.assertEqual([], self._tiles()[self._key(skill)]['scopes'], 'opened later, with the consent it asks for')
        self.assertTrue(self._decide([skill], True)['results'][0]['done'])
        skill.refresh_from_db()
        self.assertEqual(self.admin.pk, skill.owner_id)

    def test_each_one_is_told_of_what_they_can_decide(self):
        """Everything reserved: the responsible would find an empty page, an administrator is told."""
        self._responsible()
        skill, manifest = self._rows()

        def told(*held):
            Notification.objects.all().delete()
            plan = {**closure.plan_of(self.leaver)}
            plan.pop('told_of', None)
            closure._keep(self.leaver, plan)
            with mock.patch.object(closure_review, '_protected', side_effect=lambda found: {
                    self._key(o) for o in found if o in held}):
                closure_review.recount(self.leaver)
            return {n.recipient.username: n.title.split(' : ')[1].split()[0]
                    for n in Notification.objects.filter(kind='account_review')}
        self._review('cl_heir')
        self.assertEqual({'cl_heir': '3'}, told())
        self.assertEqual({'cl_heir': '2', 'cl_admin': '1'}, told(skill))
        self.assertEqual({'cl_admin': '3'}, told(skill, manifest, self.lot))

    def test_what_comes_back_late_is_announced_once(self):
        """Shared, nobody took it: a month later it waits for an administrator, who had nothing to decide until then."""
        self._responsible()
        self._shared()
        self._review('cl_heir')
        self.assertEqual({'cl_heir'}, {n.recipient.username for n in Notification.objects.filter(kind='account_review')})
        Notification.objects.all().delete()
        with mock.patch('wama.common.services.card_transfer._stages', return_value=[]):
            answer_any(self.reader, self._offer(), False)
            for _night in range(2):
                self._advance()
        self.assertEqual(['cl_admin'], [n.recipient.username for n in Notification.objects.filter(kind='account_review')])

    def test_a_batch_everybody_refused_stays_whole_and_is_offered_to_nobody_again(self):
        lot = _batch(self.leaver)
        cards = [_job(self.leaver, batch=lot) for _n in range(2)]
        for card in cards:
            share_with_person(self.leaver, card, _job_model(), self.reader, 'read')
        self._review()
        offers = ObjectGrant.objects.filter(granted_by=self.leaver, offered=True, level=ObjectGrant.LEVEL_OWN)
        while offer := offers.filter(state=ObjectGrant.STATE_OFFERED).first():
            answer_any(offer.beneficiary, offer, False)
        before = offers.count()
        self._advance()
        self.assertEqual((before, {lot.pk}), (offers.count(), {type(c).objects.get(pk=c.pk).batch_id for c in cards}))
        self.assertTrue(self._tiles()[self._key(lot)]['shared'])
        self.assertTrue(self._decide([lot], False, everywhere=True)['results'][0]['done'])
        self.assertEqual([False, False], [self._exists(c) for c in cards])

    def test_a_program_alone_never_decides_of_a_protected_element(self):
        from wama.common.services import protection_context
        skill, _manifest = self._rows()
        self._held(skill)
        self._review()
        with mock.patch.object(protection_context, 'a_person_decides', return_value=False):
            for keep in (True, False):
                self.assertIn('dans WAMA', self._decide([skill], keep)['results'][0]['reason'])
        self.assertTrue(self._exists(skill))

    def test_the_consent_to_a_protected_element_is_written_in_the_name_of_who_decided(self):
        from wama.common.models import ShareConsent
        skill, _manifest = self._rows()
        self._held(skill)
        self._review()
        before = set(ShareConsent.objects.values_list('pk', flat=True))
        self._decide([skill], True)
        found = ShareConsent.objects.exclude(pk__in=before)
        self.assertEqual([self.admin.pk], [row.user_id for row in found])

    def test_the_voice_or_the_face_of_a_person_is_never_kept_by_another(self):
        skill, _manifest = self._rows()
        from wama.common.services import sharing
        with mock.patch.object(sharing, 'consent_subject', side_effect=lambda o: 'voice' if o == skill else ''):
            self._review()
            self.assertTrue(self._tiles()[self._key(skill)]['cannot_keep'])
            self.assertFalse(self._decide([skill], True)['results'][0]['done'])
            self.assertTrue(self._exists(skill))
            self.assertTrue(self._decide([skill], False)['results'][0]['done'])

    def test_an_installed_model_is_kept_or_uninstalled_never_rejected(self):
        from wama.model_manager.models import AIModel
        row = AIModel.objects.create(model_key='cl:model', name='cl', source='cl', model_type='llm',
                                     is_downloaded=True, visibility='private', **{owner_field_of(AIModel): self.leaver})
        self._review()
        self.assertTrue(self._tiles()[self._key(row)]['cannot_reject'])
        self.assertFalse(self._decide([row], False)['results'][0]['done'])
        self.assertTrue(self._exists(row))

    def test_only_an_administrator_or_a_responsible_of_its_unit_reviews(self):
        with self.assertRaises(closure.ClosureRefused):
            self._review('cl_heir')
        self.leaver.refresh_from_db()
        self.assertTrue(self.leaver.is_active, 'a refusal closes nothing')
        OrgUnit.objects.create(code='CLO', name='clo')
        self._responsible()
        set_managed_units(self.heir, ['CLO'])
        self.assertFalse(closure_review.may_review(self.heir, self.leaver))
        set_managed_units(self.heir, ['CLU'])
        self.assertEqual('cl_heir', closure.inventory(self.leaver, self.admin)['reviewer'])
        self._review('')
        self.assertEqual([self.heir.pk], list(Notification.objects.filter(kind='account_review').values_list('recipient', flat=True)))
        self.assertTrue(self._tiles(self.heir) and self._tiles(self.admin), 'an administrator always has a hand in it')
        for call in (lambda: closure_review.board(self.reader, self.leaver.pk),
                     lambda: self._decide([self.lot], False, person=self.reader)):
            with self.assertRaises(closure_review.ReviewRefused):
                call()
        self.assertTrue(self._exists(self.lot))

    def test_a_reviewer_reads_at_its_address_what_enters_none_of_their_lists(self):
        from wama.common.services import user_discussions
        from wama.common.utils.media_paths import readable_by
        from wama.common.utils.scoping import can_view, listable_by

        def served(person):
            self.client.force_login(person)
            return self.client.get('/media/' + rel).status_code == 200
        self._responsible()
        path = self._file('read.txt')
        rel = str(path.relative_to(settings.MEDIA_ROOT)).replace('\\', '/')
        type(self.private).objects.filter(pk=self.private.pk).update(input_file=rel)
        talk = Conversation.objects.create(user=self.leaver, surface='web', thread_key='a', title='a')
        self.private.refresh_from_db()

        def seen(person):
            self.private.refresh_from_db()
            try:
                user_discussions.readable_row(person, talk.pk)
                talks = True
            except user_discussions.DiscussionRefused:
                talks = False
            return can_view(self.private, person), served(person), talks
        self.assertEqual((False, False, False), seen(self.heir), 'not before the review')
        self._review()
        self.assertEqual((True, True, True), seen(self.heir))
        self.assertEqual((False, False, False), seen(self.reader))
        self.assertFalse(readable_by(rel, self.heir), 'read, never taken into a card of theirs')
        with self.assertRaises(user_discussions.DiscussionRefused):
            user_discussions.export(self.heir, talk.pk)
        self.assertFalse(user_discussions.exportable(self.heir, talk.pk))
        self.assertFalse(listable_by(type(self.private).objects.filter(pk=self.private.pk), self.heir).exists())
        User.objects.filter(pk=self.leaver.pk).update(is_active=True)                          # whatever reopened it
        self.assertEqual((False, False, False), seen(self.heir), 'reopened, it is theirs alone again')

    def test_a_file_is_read_only_through_an_element_they_may_read(self):
        """A responsible reads neither the file of what is reserved, nor the one only another account's card names."""
        self._responsible()
        path = self._file('held.txt')
        rel = str(path.relative_to(settings.MEDIA_ROOT)).replace('\\', '/')
        cards = type(self.private).objects
        cards.filter(pk=self.private.pk).update(input_file=rel)
        self._review()
        self.assertTrue(closure_review.readable_file(self.heir, rel))
        with mock.patch.object(closure_review, '_guarded', side_effect=lambda found: {self._key(o) for o in found}):
            self.assertFalse(closure_review.readable_file(self.heir, rel))
        cards.filter(pk=self.private.pk).update(input_file='')
        from wama.common.models import ElementInput
        from wama.common.services.process_runs import address
        line = ElementInput.objects.create(user=self.leaver, port='work', rank=0, file=rel, **address(self.private))
        self.assertTrue(closure_review.readable_file(self.heir, rel), 'the input of a port is read as its card')
        with mock.patch.object(closure_review, '_guarded', side_effect=lambda found: {
                self._key(o) for o in found if isinstance(o, type(self.private))}):
            self.assertFalse(closure_review.readable_file(self.heir, rel), 'and closed as it is')
        line.delete()
        foreign = _job(self.reader, batch=_batch(self.reader))
        cards.filter(pk=foreign.pk).update(input_file=rel)
        self.assertFalse(closure_review.readable_file(self.heir, rel))

    # ── What the review does not change ──────────────────────────────────────────────

    def test_what_was_shared_still_goes_to_those_who_received_it(self):
        job = self._shared()
        report = self._review()
        self.assertEqual((1, 1), (report['waiting'], report['to_review']))
        self.assertEqual(self.reader.pk, self._offer().beneficiary_id)
        self.assertEqual({self._key(self.lot)}, set(self._tiles()), 'the one offered to its reader is not decided here')
        self._decide([self.lot], False)
        self.assertFalse(self._advance()['deleted'], 'the shared one still waits for its answer')
        answer_any(self.reader, self._offer(), True)
        self.assertTrue(self._advance()['deleted'])
        self.assertTrue(self._exists(job))

    def test_what_was_shared_and_nobody_takes_is_decided_by_an_administrator(self):
        job = self._shared()
        self._responsible()
        with mock.patch('wama.common.services.card_transfer._stages', return_value=[]):
            self.assertEqual(2, self._review()['to_review'])
            self.assertEqual(1, closure_review.board(self.heir, self.leaver.pk)['reserved'])
            lot = next(o for o in closure_review.to_review(self.leaver, closure.plan_of(self.leaver)) if o.target.pk != self.lot.pk)
            self.assertTrue(self._decide([lot.target], True)['results'][0]['done'])
        job.refresh_from_db()
        self.assertEqual(self.admin.pk, job.user_id)

    def test_rejecting_what_is_still_shared_says_so_and_asks_for_it(self):
        """Erased for its author, it is erased for everybody: never by the gesture made for a private element."""
        job = self._shared()
        with mock.patch('wama.common.services.card_transfer._stages', return_value=[]):
            self._review()
            lot = next(e.target for e in closure_review.to_review(self.leaver, closure.plan_of(self.leaver)) if e.target.pk != self.lot.pk)
            tiles = self._tiles()
            self.assertEqual((True, False), (tiles[self._key(lot)]['shared'], tiles[self._key(self.lot)]['shared']))
            self.assertEqual(closure_review.ELSEWHERE, self._decide([lot], False)['results'][0]['reason'])
            self.assertTrue(self._exists(job))
            said = self._decide([lot], False, everywhere=True)['results'][0]
            self.assertTrue(said['done'], said)
        self.assertFalse(self._exists(job))
        self.assertTrue(Notification.objects.filter(recipient=self.reader).exists(), 'who had it is told')

    def test_one_card_nobody_can_take_does_not_hold_back_the_others_of_its_batch(self):
        voice, plain = self._two_shared_cards()
        report = self._review()
        self.assertEqual((1, 2), (report['waiting'], report['to_review']))
        answer_any(self.reader, self._offer(), True)
        for card in (voice, plain):
            card.refresh_from_db()
        self.assertEqual((self.leaver.pk, self.reader.pk), (voice.user_id, plain.user_id))

    def test_an_unknown_choice_never_erases(self):
        """A worker still on older code (or a plan written by newer code) must keep, not destroy."""
        self.leaver.is_active = False
        self.leaver.save()
        closure._keep(self.leaver, {'choice': 'later', 'since': timezone.now().isoformat(), 'by': self.admin.pk})
        own = self._binder()
        with self.assertLogs('wama.accounts.closure', 'ERROR'):
            closure.advance(self.leaver)
        self.assertTrue(self._exists(self.private) and self._exists(own))
        for card in [e.target for e in closure.entries(self.leaver, {'choice': 'later'})]:
            type(card)._default_manager.filter(pk=card.pk).delete()                              # only a binder left: no entry
        with self.assertLogs('wama.accounts.closure', 'ERROR'):
            closure.advance(self.leaver)
        self.assertTrue(self._exists(own))

    def test_the_page_never_erases_without_being_told_to(self):
        self.client.force_login(self.admin)
        answer = self.client.post(reverse('accounts:user-delete', args=[self.leaver.pk])).json()
        self.leaver.refresh_from_db()
        self.assertEqual((False, True), (answer['success'], self.leaver.is_active))

    def test_an_unfinished_review_is_recalled_once(self):
        self._review()
        self.assertEqual(0, closure_review.remind())
        later = timezone.now() + timedelta(days=400)
        with mock.patch.object(closure_review, '_tell', side_effect=RuntimeError), self.assertLogs('wama.accounts.closure_review', 'ERROR'):
            self.assertEqual(0, closure_review.remind(later))
        self.assertFalse(closure.plan_of(self.leaver).get('recalled'), 'not told, so still to recall')
        self.assertEqual(1, closure_review.remind(later))
        Notification.objects.all().delete()
        self.assertEqual(0, closure_review.remind(later), 'a deleted notification does not call it back')

    def test_the_parent_unit_answers_when_the_only_responsible_leaves(self):
        top = OrgUnit.objects.create(code='CLT', name='clt')
        OrgUnit.objects.create(code='CLU', name='clu', parent=top)
        UserProfile.objects.update_or_create(user=self.leaver, defaults={'org_entity_code': 'CLU'})
        self.leaver.refresh_from_db()
        set_managed_units(self.leaver, ['CLU'])
        set_managed_units(self.heir, ['CLT'])
        self.assertEqual([self.heir], closure_review.unit_responsibles(self.leaver))

    def test_a_transfer_hands_a_binder_over(self):
        own = self._binder()
        self.assertTrue(self._close(closure.TRANSFER, 'cl_heir')['deleted'])
        own.refresh_from_db()
        self.assertEqual(self.heir.pk, own.user_id)

    # ── The page, the supervision, the assistant ─────────────────────────────────────

    def test_the_page_shows_a_tile_per_element_and_the_supervision_leads_to_it(self):
        from wama.common.supervision import waiting
        skill, _manifest = self._rows()
        self._review()
        url = closure_review.review_url(self.leaver.pk)
        row = next(r for r in waiting(self.admin, 'account_review'))
        self.assertEqual((False, url), (row['decidable'], row['inspect_url']))
        self.client.force_login(self.admin)
        page = self.client.get(url).content.decode()
        for key in self._tiles():
            self.assertIn(f'data-review-key="{key}"', page)
        with mock.patch.object(closure, '_launch'):
            said = self.client.post(url + 'decide/', {'keys': [self._key(skill)], 'keep': '0'}).json()
        self.assertTrue(said['ok'] and said['results'][0]['done'], said)
        self.assertFalse(self._exists(skill))
        self.client.force_login(self.reader)
        self.assertEqual(404, self.client.get(url).status_code)
        said = self.client.post(url + 'decide/', {'keys': [self._key(self.lot)], 'keep': '0'}).json()
        self.assertEqual((False, True), (said['ok'], self._exists(self.lot)))

    def test_the_assistant_lists_without_naming_what_is_private_and_asks_before_deciding(self):
        from wama import tool_api
        skill, _manifest = self._rows()
        memory = self._memory()
        self._held(skill)
        self._review()
        self.assertEqual([4], [r['count'] for r in tool_api.list_account_review(self.admin)['reviews']])
        found = tool_api.list_account_review(self.admin, 'cl_leaver')
        self.assertEqual(4, len(found['elements']))
        for hidden in ('cl-skill', 'convert first'):
            self.assertNotIn(hidden, str(found))
        self.assertIn('error', tool_api.list_account_review(self.reader, 'cl_leaver'))
        self.assertIn('error', tool_api.decide_account_review(self.reader, 'cl_leaver', [self._key(memory)], False, confirm=True))
        self.assertTrue(tool_api.decide_account_review(self.admin, 'cl_leaver', [self._key(memory)], False)['awaiting_confirmation'])
        self.assertTrue(self._exists(memory))
        with mock.patch.object(closure, '_launch'):
            said = tool_api.decide_account_review(self.admin, 'cl_leaver', [self._key(memory)], False, confirm=True)
        self.assertTrue(said['results'][0]['done'], said)
        self.assertFalse(self._exists(memory))

    def _twins(self, *entries):
        path = Path(tempfile.mkdtemp()) / 'sandbox_apps.json'
        path.write_text(json.dumps(list(entries)), encoding='utf-8')
        self.addCleanup(lambda: (path.unlink(), path.parent.rmdir()))
        patch = mock.patch.object(sandbox, 'REGISTRY_PATH', path)
        patch.start()
        self.addCleanup(patch.stop)

    # ── What is neither a card nor a catalogue row (`closure_holdings`) ───────────────────────

    def test_an_app_and_a_project_that_nobody_else_answers_for_are_reviewed_like_the_rest(self):
        from wama.common.models import ProjectMembership
        self._twins({'label': 'cl_alone_01', 'created_by': 'cl_leaver'},
                    {'label': 'cl_shared_01', 'created_by': 'cl_leaver', 'contributors': ['cl_reader']})
        alone, common, led = (Project.objects.create(code=code, name=code, owner=self.leaver) for code in ('CLP', 'CLQ', 'CLR'))
        ProjectMembership.objects.create(project=common, user=self.reader, role='member')
        Project.objects.filter(pk=led.pk).update(lead=self.reader)
        self._responsible()
        report = self._review()
        self.assertEqual((4, False), (report['to_review'], report['deleted']))      # the lot, the app, two projects
        app = 'sandbox:cl_alone_01'
        tiles = self._tiles()
        self.assertEqual({self._key(self.lot), app, self._key(alone), self._key(common)}, set(tiles))
        self.assertEqual({'Applications du bac à sable', 'Projets'},
                         {tiles[key]['family'] for key in (app, self._key(alone), self._key(common))})
        self.assertIn('proposez-en la propriété', tiles[self._key(common)]['cannot_keep'])
        # A manager of the unit decides what touches nobody else; the app and the common project are an administrator's.
        seen = closure_review.board(self.heir, self.leaver.pk)
        self.assertEqual(({self._key(self.lot), self._key(alone)}, 2), ({t['key'] for t in seen['tiles']}, seen['reserved']))
        self.assertFalse(closure_review.decide(self.heir, self.leaver.pk, [app], True)['results'][0]['done'])

        self.assertTrue(self._decide([alone], True, person=self.heir)['results'][0]['done'])
        alone.refresh_from_db()
        self.assertEqual((self.heir.pk, self.heir.pk), (alone.owner_id, alone.lead_id))
        self.assertFalse(self._decide([common], True)['results'][0]['done'])
        self.assertFalse(self._decide([common], False)['results'][0]['done'], 'its members are asked for first')
        self.assertTrue(self._exists(common))
        self.assertTrue(self._decide([common], False, everywhere=True)['results'][0]['done'])
        self.assertFalse(self._exists(common))
        with mock.patch.object(closure, '_launch'):
            said = closure_review.decide(self.admin, self.leaver.pk, [app], True)
        self.assertTrue(said['results'][0]['done'], said)
        self.assertEqual((['cl_admin'], ['cl_leaver', 'cl_reader']),
                         tuple(sandbox.app_contributors(label) for label in ('cl_alone_01', 'cl_shared_01')))
        self.assertTrue(self._decide([self.lot], False)['finished'])
        self.assertTrue(self._advance()['deleted'])
        self.assertEqual(['cl_reader'], sandbox.app_contributors('cl_shared_01'))
        self.assertTrue(self._exists(led))

    def test_a_rejected_app_is_removed_by_its_route_and_only_by_an_administrator(self):
        from wama.common.services import dev_tools
        self._twins({'label': 'cl_alone_01', 'created_by': 'cl_leaver'})
        self._review()
        with mock.patch.object(dev_tools, 'dev_sandbox', return_value={'error': 'x', 'detail': 'busy'}), \
                mock.patch.object(closure, '_launch'):
            refused = closure_review.decide(self.admin, self.leaver.pk, ['sandbox:cl_alone_01'], False)
        self.assertEqual((False, 'busy'), (refused['results'][0]['done'], refused['results'][0]['reason']))
        self.assertEqual(['cl_leaver'], sandbox.app_contributors('cl_alone_01'))
        with mock.patch.object(dev_tools, 'dev_sandbox', return_value={'job': 'j'}) as asked, mock.patch.object(closure, '_launch'):
            said = closure_review.decide(self.admin, self.leaver.pk, ['sandbox:cl_alone_01'], False)
        self.assertTrue(said['results'][0]['done'], said)
        asked.assert_called_once_with(self.admin, 'remove', app='cl_alone_01', confirm=True)
        # It goes in the background : theirs until it is gone, decided once, and its end sets the account off again.
        self.assertEqual((['cl_leaver'], False), (sandbox.app_contributors('cl_alone_01'), said['finished']))
        running = [{'tool': 'sandbox:remove', 'command': ['manage.py', 'app_sandbox', 'remove', 'cl_alone_01']}]
        with mock.patch.object(dev_tools, 'running_jobs', return_value=running), mock.patch.object(dev_tools, 'dev_sandbox') as again:
            self.assertIn('en cours', self._tiles()['sandbox:cl_alone_01']['cannot_reject'])
            for keep in (True, False):
                self.assertFalse(closure_review.decide(self.admin, self.leaver.pk, ['sandbox:cl_alone_01'], keep)['results'][0]['done'])
            again.assert_not_called()
        with mock.patch.object(closure, '_launch') as launched:
            closure.resume(['cl_reader'])
            launched.assert_not_called()
            closure.resume(['cl_leaver'])
            launched.assert_called_once_with(self.leaver.pk)

    def test_the_version_someone_made_of_a_shared_app_goes_to_any_reviewer(self):
        self._twins({'label': 'cl_mine_01', 'created_by': 'cl_leaver', 'fork_of': 'cl_origin_01'})
        self._responsible()
        self._review()
        tile = self._tiles(self.heir)['sandbox:cl_mine_01']
        self.assertEqual('', tile['cannot_keep'])
        self.assertIn('administrateur', tile['cannot_reject'])
        with mock.patch.object(closure, '_launch'):
            self.assertTrue(closure_review.decide(self.heir, self.leaver.pk, ['sandbox:cl_mine_01'], True)['results'][0]['done'])
        self.assertEqual(['cl_heir'], sandbox.app_contributors('cl_mine_01'))

    def test_a_version_others_use_is_for_an_administrator(self):
        self._twins({'label': 'cl_mine_01', 'created_by': 'cl_leaver', 'fork_of': 'cl_origin_01'})
        self._responsible()
        with mock.patch('wama.accounts.app_access.share_count', return_value=1):
            self._review()
            self.assertNotIn('sandbox:cl_mine_01', self._tiles(self.heir))
            self.assertEqual(1, closure_review.board(self.heir, self.leaver.pk)['reserved'])
            self.assertIn('sandbox:cl_mine_01', self._tiles())

    def test_a_project_whose_ownership_is_offered_waits_for_its_answer(self):
        from wama.common.models import ProjectMembership
        from wama.common.services import projects
        common = Project.objects.create(code='CLQ', name='CLQ', owner=self.leaver)
        ProjectMembership.objects.create(project=common, user=self.reader, role='member')
        self._review()
        projects.transfer(self.admin, 'CLQ', 'cl_reader', agreed=True)
        self._decide([self.lot], False)
        self.assertFalse(self._advance()['deleted'])
        self.assertNotIn(self._key(common), self._tiles())
        with self.captureOnCommitCallbacks(execute=True):
            projects.answer_transfer(self.reader, ObjectGrant.objects.get(object_type=Project._meta.label, object_id=common.pk), True)
        self.assertTrue(self._advance()['deleted'])
        common.refresh_from_db()
        self.assertEqual(self.reader.pk, common.owner_id)

    def test_a_studio_run_is_kept_whole_with_what_it_names_and_what_it_produced(self):
        from wama.common.models import ProcessRun
        from wama.common.services import process_runs
        from wama.studio.models import StudioRun
        given, made = self._file('given.txt'), self._file('made.txt')
        rel = {path: str(path.relative_to(settings.MEDIA_ROOT)).replace('\\', '/') for path in (given, made)}
        graph = {'nodes': [{'id': 'n1', 'app': 'media_input', 'params': {'file': rel[given], 'note': 'a/b'}}], 'edges': []}
        run = StudioRun.objects.create(user=self.leaver, graph=graph)
        part = StudioRun.objects.create(user=self.leaver, graph=graph, parent=run)
        line = ProcessRun.objects.create(**process_runs.address(run), node_id='n1', output_ref=rel[made])
        self._review()
        self.assertIn(self._key(run), self._tiles())
        self.assertNotIn(self._key(part), self._tiles(), 'the part follows its whole')
        self.assertTrue(self._decide([run], True)['results'][0]['done'])
        for row in (run, part, line):
            row.refresh_from_db()
        self.assertEqual([self.admin.pk] * 2, [run.user_id, part.user_id])
        home = f'users/{self.admin.pk}/'
        for found in (run.graph['nodes'][0]['params']['file'], part.graph['nodes'][0]['params']['file'], line.output_ref):
            self.assertTrue(found.startswith(home), found)
            self.addCleanup((Path(settings.MEDIA_ROOT) / found).unlink, missing_ok=True)
            self.assertTrue((Path(settings.MEDIA_ROOT) / found).is_file())
        self.assertEqual('a/b', run.graph['nodes'][0]['params']['note'])

    def test_a_card_kept_from_a_closed_app_opens_for_who_kept_it_and_only_that_one(self):
        from wama.accounts.app_access import received_ids
        self._responsible()
        other = _job(self.heir)
        self._review()
        self.assertEqual({}, received_ids(self.heir, 'converter'))
        self.assertTrue(self._decide([self.lot], True, person=self.heir)['results'][0]['done'])
        opened = received_ids(self.heir, 'converter')
        self.assertEqual({self.private.pk}, opened[_job_model()])
        self.assertNotIn(other.pk, opened[_job_model()])

    def test_what_a_kept_document_becomes_is_said_before_the_decision(self):
        document = RagDocument.objects.create(user=self.leaver, source_id='adhoc:cl', source_ref='note')
        self._review()
        self.assertIn('votre assistant', self._tiles()[self._key(document)]['note'])

    def test_its_sandbox_apps_never_keep_a_name_that_someone_could_take_again(self):
        alone = {'label': 'cl_alone_01', 'created_by': 'cl_leaver'}
        shared = {'label': 'cl_shared_01', 'created_by': 'cl_leaver', 'contributors': ['cl_reader']}
        for choice, who, developer, expected in (
                (closure.ERASE, '', False, ([], ['cl_reader'])),
                (closure.TRANSFER, 'cl_heir', False, ([], ['cl_reader'])),
                (closure.TRANSFER, 'cl_heir', True, (['cl_heir'], ['cl_heir', 'cl_reader']))):
            with self.subTest(choice=choice, developer=developer):
                self._twins(dict(alone), dict(shared))
                leaver = User.objects.filter(username='cl_leaver').first() or User.objects.create_user('cl_leaver')
                self.leaver = leaver
                set_account_tier(self.heir, 'developpeur' if developer else 'utilisateur')
                self.assertEqual(2, closure.inventory(leaver)['apps'])
                self.assertTrue(self._close(choice, who)['deleted'])
                self.assertEqual(expected, tuple(sandbox.app_contributors(label) for label in ('cl_alone_01', 'cl_shared_01')))
                said = Notification.objects.filter(recipient=self.admin, kind=closure.CLOSED_KIND).latest('pk').body
                self.assertIn('cl_alone_01', said)


class TheWindowSaysWhatWillHappenTest(SimpleTestCase):

    def test_the_sentences_are_counts_in_plain_words(self):
        from py_mini_racer import MiniRacer
        source = (Path(settings.BASE_DIR) / 'wama/accounts/static/accounts/js/account-closure.js').read_text(encoding='utf-8')
        engine = MiniRacer()
        engine.eval('var window = this;' + source)
        said = engine.eval("""WamaAccountClosure.describe({total: 3, shared: 1, held: 0, projects: 2, files: 4, size_mb: 1.5,
            families: [{label: 'Converter', total: 3, shared: 1}], apps: 2, projects_alone: 0,
            personal: [{label: 'Discussions', total: 5, examined: 5, becomes: 'asked'}, {label: 'Classeurs', total: 4, held: 1, becomes: 'follows'},
                       {label: 'Souvenirs', total: 9, examined: 2, becomes: 'examined'}]})
            .map(function (line) { return line.text; }).join('\\n')""")
        alone = engine.eval("WamaAccountClosure.describe({projects: 3, projects_alone: 1}).map(function (l) { return l.text; }).join()")
        self.assertIn('2 projets restent', alone)
        self.assertIn('1 projet n’a pas d’autre membre', alone)
        for part in ('Converter : 3 (dont 1 partagé)', '1 élément est partagé', 'Discussions (5), Souvenirs (9, dont 2 à examiner) : examinés avec le reste',
                     'Classeurs (4, dont 1 protégé) : examinés ou remis à la personne désignée', 'n’est transféré à personne', '2 apps du bac à sable passent',
                     '2 projets restent', '4 (1.5 Mo)'):
            self.assertIn(part, said)
        self.assertNotIn('en cours', said)
        closing = engine.eval("""WamaAccountClosure.describe({closing: true, total: 1, waiting: 1, to_review: 2, review_url: '/r/',
            left: [{count: 2, reason: 'sont partagés'}]}).map(function (line) { return line.text; }).join('\\n')""")
        for part in ('en cours', '1 élément partagé attend', '2 éléments attendent d’être examinés', 'Examiner ce qu’il laisse',
                     '2 éléments : sont partagés'):
            self.assertIn(part, closing)

    def test_the_review_asks_before_deciding_and_offers_only_what_every_element_may_have(self):
        from py_mini_racer import MiniRacer
        source = (Path(settings.BASE_DIR) / 'wama/accounts/static/accounts/js/account-review.js').read_text(encoding='utf-8')
        engine = MiniRacer()
        engine.eval('var window = this;' + source)
        self.assertEqual('[["a","b"],["c"]]', engine.eval("JSON.stringify(WamaAccountReview.packs(['a', 'b', 'c'], 2))"))
        scopes = "{a: [{value: 'unit:1'}, {value: 'public'}], b: [{value: 'public'}], c: []}"
        for keys, expected in (("['a']", 'unit:1,public'), ("['a', 'b']", 'public'), ("['a', 'c']", ''), ("['a', 'z']", '')):
            self.assertEqual(expected, engine.eval(
                f"WamaAccountReview.common({scopes}, {keys}).map(function (c) {{ return c.value; }}).join()"), keys)
        keep, private, reject = (engine.eval(f"JSON.stringify(WamaAccountReview.question({args}))") for args in (
            "true, ['x'], [{value: 'public', label: 'Public'}]", "true, ['x'], []", "false, ['x', 'y'], []"))
        self.assertIn('"value":"private"', keep)
        self.assertNotIn('choice', private)
        for part in ('2 éléments', 'sans retour possible', '"danger":true', '• x', '• y'):
            self.assertIn(part, reject)
        self.assertIn('restent privés', engine.eval("WamaAccountReview.question(true, ['x', 'y'], []).text"))
        for args, about, part in (("false, ['x'], []", 'shared', 'chez toutes les personnes'), ("true, ['x'], []", 'protected', 'votre accord'), ("true, ['x'], []", 'shared', 'reste partagé')):
            self.assertIn(part, engine.eval(f"WamaAccountReview.question({args}, {{{about}: '1'}}).text"))
            self.assertNotIn(part, engine.eval(f"WamaAccountReview.question({args}, {{}}).text"))
