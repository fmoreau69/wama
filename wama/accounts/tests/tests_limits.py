"""The LIMITS of an account and the rules an administrator imposes (`accounts.limits`, 2026-12-02).

The contract holds for EVERY limit of `LIMITS`, naming none: a quota added there enters it.

  1. the most specific rule wins (account, project, unit, parent unit, role, everyone) and 0 lifts
     the one above; the person may choose less, never more;
  2. these limits DELETE: a stricter imposed rule deletes nothing before each account was told and
     the notice elapsed — whatever made it stricter, including the REMOVAL of a wider exception;
  3. the page, the profile card and the assistant read the same declaration and the same writer.
"""
import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from wama.accounts import limits
from wama.accounts.models import UsageLimit, UserProfile
from wama.common.models import Notification, OrgUnit, Project, ProjectMembership


@override_settings(WAMA_MAX_RETENTION_DAYS=0, WAMA_RETENTION_NOTICE_DAYS=3)
class _Base(TestCase):

    def setUp(self):
        self.admin = self._account('limits_admin', account_tier='admin')
        self.lab = OrgUnit.objects.create(code='LIM-LAB', name='Lab')
        self.team = OrgUnit.objects.create(code='LIM-TEAM', name='Team', parent=self.lab)
        self.user = self._account('limits_user', org_entity_code='LIM-TEAM')
        self.role = Group.objects.get_or_create(name='role:recherche')[0]
        self.user.groups.add(self.role)
        self.project = Project.objects.create(code='LIM-P', name='Project')
        ProjectMembership.objects.create(project=self.project, user=self.user)
        self.user = self._fresh()

    def _account(self, name, **profile):
        user = get_user_model().objects.create_user(name, password='x', email=f'{name}@example.org')
        UserProfile.objects.update_or_create(user=user, defaults=profile)
        return get_user_model().objects.get(pk=user.pk)

    def _fresh(self):
        return get_user_model().objects.get(pk=self.user.pk)

    def _rule(self, kind, subject, key, value):
        limits.set_rule(self.admin, kind, getattr(subject, 'pk', 0), key, value)

    def _own(self, key, value):
        UserProfile.objects.filter(user=self.user).update(**{key: value})
        self.user = self._fresh()


class MostSpecificRuleTest(_Base):

    def test_each_level_overrides_the_one_above_and_zero_lifts_it(self):
        for key in limits.LIMITS:
            with self.subTest(limit=key):
                self.assertEqual(0, limits.rule_for(self.user, key), 'no rule: no limit')
                for kind, subject, value in (('everyone', None, 10), ('role', self.role, 20),
                                             ('orgunit', self.lab, 30), ('orgunit', self.team, 5),
                                             ('project', self.project, 50), ('user', self.user, 0)):
                    self._rule(kind, subject, key, value)
                    self.assertEqual(value, limits.rule_for(self.user, key), (kind, value))
                self._rule('user', self.user, key, None)
                self.assertEqual(50, limits.rule_for(self.user, key), 'a removed rule inherits again')

    def test_an_account_outside_the_subject_keeps_the_general_rule(self):
        for key in limits.LIMITS:
            self._rule('orgunit', self.lab, key, 5)
            self.assertEqual(0, limits.rule_for(self.admin, key))

    def test_two_projects_give_the_widest(self):
        other = Project.objects.create(code='LIM-Q', name='Other')
        ProjectMembership.objects.create(project=other, user=self.user)
        key = next(iter(limits.LIMITS))
        self._rule('project', self.project, key, 10)
        self._rule('project', other, key, 40)
        self.assertEqual(40, limits.rule_for(self.user, key))

    def test_the_instance_setting_is_the_general_rule_until_one_is_set(self):
        with override_settings(WAMA_MAX_RETENTION_DAYS=90):
            for key, limit in limits.LIMITS.items():
                expected = 90 if limit.setting else 0
                self.assertEqual(expected, limits.rule_for(self.user, key))
                self._rule('everyone', None, key, 0)
                self.assertEqual(0, limits.rule_for(self.user, key))

    def test_the_person_may_choose_less_never_more(self):
        for key in limits.LIMITS:
            self._rule('everyone', None, key, 30)
            for own, expected in ((0, 30), (10, 10), (300, 30)):
                self._own(key, own)
                self.assertEqual(expected, limits.effective(self.user, key), (key, own))


class NoticeBeforeDeletionTest(_Base):

    def _told(self):
        return Notification.objects.filter(recipient=self.user, kind=limits.NOTICE_KIND).count()

    def test_a_stricter_rule_waits_for_its_notice(self):
        now = timezone.now()
        for key in limits.LIMITS:
            self._rule('everyone', None, key, 30)
            self.assertEqual(0, limits.applied(self.user, key), 'set, but nobody was told yet')
        limits.settle(now)
        limits.settle(now + timedelta(days=1))
        self.assertEqual(1, self._told(), 'one notice for all its limits, told once')
        for key in limits.LIMITS:
            self.assertEqual(0, limits.applied(self.user, key), 'the notice runs')
        limits.settle(now + timedelta(days=3))
        for key in limits.LIMITS:
            self.assertEqual(30, limits.applied(self.user, key))

    def test_removing_a_wider_exception_waits_too(self):
        """The trap: 365 days for one account, 30 for everyone; removing the 365 must not delete
        eleven months of media the next night."""
        now, key = timezone.now(), next(iter(limits.LIMITS))
        self._rule('everyone', None, key, 30)
        self._rule('user', self.user, key, 365)
        limits.settle(now)
        limits.settle(now + timedelta(days=3))
        self.assertEqual(365, limits.applied(self.user, key))
        self._rule('user', self.user, key, None)
        self.assertEqual(365, limits.applied(self.user, key))
        limits.settle(now + timedelta(days=4))
        self.assertEqual(365, limits.applied(self.user, key))
        limits.settle(now + timedelta(days=7))
        self.assertEqual(30, limits.applied(self.user, key))

    def test_tightening_again_restarts_the_notice_and_widening_is_immediate(self):
        now, key = timezone.now(), next(iter(limits.LIMITS))
        self._rule('everyone', None, key, 30)
        limits.settle(now)
        self._rule('everyone', None, key, 5)
        limits.settle(now + timedelta(days=2))
        limits.settle(now + timedelta(days=3))
        self.assertEqual(0, limits.applied(self.user, key), 'the new number was told one day ago')
        limits.settle(now + timedelta(days=5))
        self.assertEqual(5, limits.applied(self.user, key))
        self._rule('everyone', None, key, 60)
        self.assertEqual(60, limits.applied(self.user, key))

    def test_a_choice_of_the_person_applies_at_once_and_spares_a_useless_notice(self):
        for key in limits.LIMITS:
            self._own(key, 10)
            self._rule('everyone', None, key, 30)
            self.assertEqual(10, limits.applied(self.user, key))
        limits.settle(timezone.now())
        self.assertEqual(0, self._told(), 'already stricter than the rule: nothing changes for them')

    def test_the_nightly_purge_deletes_only_after_the_notice(self):
        from wama.common.services.retention import upcoming_expirations
        from wama.common.tasks import purge_expired_media_task
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.describer.models import Description
        card = _instance(Description, self.user)
        Description.objects.filter(pk=card.pk).update(created_at=timezone.now() - timedelta(days=100))
        self._rule('everyone', None, limits.MEDIA_DAYS, 30)
        self.assertEqual({self.user.pk: [('describer.Description', 1)]}, upcoming_expirations(3))
        purge_expired_media_task()
        self.assertTrue(Description.objects.filter(pk=card.pk).exists(), 'deleted without notice')
        limits.settle(timezone.now() + timedelta(days=4))
        purge_expired_media_task()
        self.assertFalse(Description.objects.filter(pk=card.pk).exists())


class LimitsPageTest(_Base):

    def _post(self, **body):
        return self.client.post(reverse('accounts:usage-limit-set'), json.dumps(body),
                                content_type='application/json')

    def test_only_an_administrator_reads_and_sets(self):
        self.client.force_login(self.user)
        self.assertNotEqual(200, self.client.get(reverse('accounts:usage-limits')).status_code)
        self._post(subject_type='everyone', subject_id=0, key=limits.MEDIA_DAYS, value=1)
        self.assertFalse(UsageLimit.objects.exists())

    def test_the_page_offers_every_limit_for_every_subject(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('accounts:user-management')),
                            f'href="{reverse("accounts:usage-limits")}"')
        html = self.client.get(reverse('accounts:usage-limits')).content.decode()
        for kind, subject in (('everyone', None), ('role', self.role), ('orgunit', self.team),
                              ('project', self.project), ('user', self.user)):
            for key in limits.LIMITS:
                self.assertIn(f'data-subject-type="{kind}" data-subject-id="{getattr(subject, "pk", 0)}" '
                              f'data-key="{key}"', html)

    def test_setting_a_rule_tells_what_the_others_inherit(self):
        self.client.force_login(self.admin)
        key = next(iter(limits.LIMITS))
        self._post(subject_type='everyone', subject_id=0, key=key, value='90')
        answer = self._post(subject_type='orgunit', subject_id=self.lab.pk, key=key, value='0').json()
        self.assertEqual(limits.describe(key, 0), answer['inherited'][f'orgunit:{self.team.pk}:{key}'])
        self.assertEqual(limits.describe(key, 90), answer['inherited'][f'user:{self.admin.pk}:{key}'])
        self._post(subject_type='orgunit', subject_id=self.lab.pk, key=key, value='')
        self.assertEqual(1, UsageLimit.objects.count(), 'an emptied cell removes the rule')

    def test_a_wrong_key_subject_or_value_is_refused(self):
        self.client.force_login(self.admin)
        key = next(iter(limits.LIMITS))
        for body in ({'subject_type': 'everyone', 'subject_id': 0, 'key': 'nope', 'value': 1},
                     {'subject_type': 'orgunit', 'subject_id': 999999, 'key': key, 'value': 1},
                     {'subject_type': 'everyone', 'subject_id': 0, 'key': key, 'value': -1},
                     {'subject_type': 'everyone', 'subject_id': 0, 'key': key, 'value': 'x'}):
            self.assertEqual(400, self._post(**body).status_code, body)
        self.assertFalse(UsageLimit.objects.exists())

    def test_the_profile_card_shows_the_choice_and_the_imposed_rule(self):
        self._rule('orgunit', self.lab, limits.KEPT_VERSIONS, 7)
        self.client.force_login(self.user)
        html = self.client.get(reverse('accounts:profile')).content.decode()
        for key in limits.LIMITS:
            self.assertIn(f'data-limit="{key}"', html)
        self.assertIn(limits.describe(limits.KEPT_VERSIONS, 7), html)

    def test_the_assistant_uses_the_same_rules(self):
        from wama import tool_api
        key = limits.KEPT_VERSIONS
        asked = tool_api.set_usage_limit(self.admin, key, 9, subject_type='orgunit', subject='Lab')
        self.assertTrue(asked.get('awaiting_confirmation'))
        refused = tool_api.set_usage_limit(self.user, key, 9, subject_type='everyone', confirm=True)
        self.assertIn('error', refused)
        self.assertFalse(UsageLimit.objects.exists())
        done = tool_api.set_usage_limit(self.admin, key, 9, subject_type='orgunit', subject='Lab',
                                        confirm=True)
        self.assertEqual(('Lab', 9), (done['applies_to'], done['value']))
        mine = {row['key']: row for row in tool_api.list_usage_limits(self.user)['mine']}
        self.assertEqual(9, mine[key]['imposed'])
        self.assertNotIn('rules', tool_api.list_usage_limits(self.user))
        self.assertEqual(4, tool_api.set_usage_limit(self.user, key, 4, confirm=True)['effective'])
