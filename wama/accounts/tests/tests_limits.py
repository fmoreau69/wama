"""The LIMITS of an account and the rules an administrator imposes (`accounts.limits`, 2026-12-02).

The contract holds for EVERY limit of `LIMITS`, naming none: a quota added there enters it.

  1. the most specific rule wins (account, project, unit, parent unit, role, everyone) and 0 lifts
     the one above; the person may choose less, never more;
  2. the limits that DELETE (`ERASING`): a stricter imposed rule deletes nothing before each account
     was told and the notice elapsed — whatever made it stricter, including the REMOVAL of a wider
     exception; a limit that deletes nothing applies at once, unannounced;
  3. the page, the profile card and the assistant read the same declaration and the same writer.

The INSTANCE settings (`Limit.instance`, 2026-12-15 : window and intervals of the automatic tests)
hold one rule only, everyone's : 1 and 2 hold for the limits set PER SUBJECT (`PER_SUBJECT`).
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


# Every instance setting that gives a limit its general rule, at 0 — read from `LIMITS`, so a limit
# added there starts here without a rule too (2026-12-14 : the lot thresholds default to 25 % / 5 min).
@override_settings(**{limit.setting: 0 for limit in limits.LIMITS.values() if limit.setting},
                   WAMA_RETENTION_NOTICE_DAYS=3)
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

    @staticmethod
    def _choosable():
        """The limits a person chooses in her profile (a field of the same name)."""
        names = {f.name for f in UserProfile._meta.concrete_fields}
        return [key for key in limits.LIMITS if key in names]

    def _own(self, key, value):
        UserProfile.objects.filter(user=self.user).update(**{key: value})
        self.user = self._fresh()


class MostSpecificRuleTest(_Base):

    def test_each_level_overrides_the_one_above_and_zero_lifts_it(self):
        for key in limits.PER_SUBJECT:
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
        for key in limits.PER_SUBJECT:
            self._rule('orgunit', self.lab, key, 5)
            self.assertEqual(0, limits.rule_for(self.admin, key))

    def test_two_projects_give_the_widest_ceiling_and_the_lowest_threshold(self):
        """A ceiling cumulates like the rights (the widest) ; a THRESHOLD (2026-12-14) lets WAMA act
        from the lowest one (`Limit.threshold`)."""
        other = Project.objects.create(code='LIM-Q', name='Other')
        ProjectMembership.objects.create(project=other, user=self.user)
        self.assertTrue(any(limit.threshold for limit in limits.LIMITS.values()))
        for key, limit in ((k, limits.LIMITS[k]) for k in limits.PER_SUBJECT):
            with self.subTest(limit=key):
                self._rule('project', self.project, key, 10)
                self._rule('project', other, key, 40)
                self.assertEqual(10 if limit.threshold else 40, limits.rule_for(self.user, key))

    def test_a_threshold_says_without_threshold_and_no_limit_takes_more_than_its_maximum(self):
        for key, limit in ((k, limits.LIMITS[k]) for k in limits.PER_SUBJECT):
            with self.subTest(limit=key):
                self.assertEqual('sans seuil' if limit.threshold else 'sans limite',
                                 limits.describe(key, 0))
                self.assertEqual(limit.maximum, limits.set_rule(
                    self.admin, 'everyone', 0, key, limit.maximum)['value'])
                if limit.maximum < 2_000_000_000:
                    with self.assertRaises(limits.LimitRefused):
                        limits.set_rule(self.admin, 'everyone', 0, key, limit.maximum + 1)

    def test_the_instance_setting_is_the_general_rule_until_one_is_set(self):
        with override_settings(**{limit.setting: 90 for limit in limits.LIMITS.values() if limit.setting}):
            for key, limit in ((k, limits.LIMITS[k]) for k in limits.PER_SUBJECT):
                expected = 90 if limit.setting else 0
                self.assertEqual(expected, limits.rule_for(self.user, key))
                self._rule('everyone', None, key, 0)
                self.assertEqual(0, limits.rule_for(self.user, key))

    def test_the_person_may_choose_less_never_more(self):
        self.assertTrue(self._choosable())
        for key in self._choosable():
            self._rule('everyone', None, key, 30)
            for own, expected in ((0, 30), (10, 10), (300, 30)):
                self._own(key, own)
                self.assertEqual(expected, limits.effective(self.user, key), (key, own))


class NoticeBeforeDeletionTest(_Base):

    def _told(self):
        return Notification.objects.filter(recipient=self.user, kind=limits.NOTICE_KIND).count()

    def test_a_stricter_rule_waits_for_its_notice(self):
        now = timezone.now()
        for key in limits.ERASING:
            self._rule('everyone', None, key, 30)
            self.assertEqual(0, limits.applied(self.user, key), 'set, but nobody was told yet')
        limits.settle(now)
        limits.settle(now + timedelta(days=1))
        self.assertEqual(1, self._told(), 'one notice for all its limits, told once')
        for key in limits.ERASING:
            self.assertEqual(0, limits.applied(self.user, key), 'the notice runs')
        limits.settle(now + timedelta(days=3))
        for key in limits.ERASING:
            self.assertEqual(30, limits.applied(self.user, key))

    def test_the_notice_mailed_at_once_is_marked_like_every_sent_email(self):
        """Relecture du 2026-12-24 : le préavis envoie son e-mail lui-même — il pose la marque des
        envois (`Notification.emailed_at`), et seulement quand l'e-mail est parti."""
        from unittest import mock
        self.user.email = 'notice@example.org'
        self.user.save(update_fields=['email'])
        self.user.profile.notify_email = True
        self.user.profile.save(update_fields=['notify_email'])
        now, key = timezone.now(), limits.ERASING[0]
        self._rule('everyone', None, key, 30)
        with mock.patch('wama.common.utils.notifications.notify_user', return_value=False):
            limits.settle(now)
        notice = Notification.objects.get(recipient=self.user, kind=limits.NOTICE_KIND)
        self.assertIsNone(notice.emailed_at, 'an e-mail that did not leave is not marked')
        self._rule('everyone', None, key, 5)                       # un second préavis
        with mock.patch('wama.common.utils.notifications.notify_user', return_value=True) as sent:
            limits.settle(now + timedelta(days=1))
        self.assertIn(self.user, [call.args[0] for call in sent.call_args_list])
        self.assertIsNotNone(Notification.objects.filter(recipient=self.user, kind=limits.NOTICE_KIND)
                             .latest('created_at').emailed_at)

    def test_removing_a_wider_exception_waits_too(self):
        """The trap: 365 days for one account, 30 for everyone; removing the 365 must not delete
        eleven months of media the next night."""
        now, key = timezone.now(), limits.ERASING[0]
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
        now, key = timezone.now(), limits.ERASING[0]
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

    def test_a_choice_of_the_person_applies_at_once_and_the_rule_is_told_all_the_same(self):
        """Told only to those it bites today, a rule would bite without a word the day they widen
        their own choice."""
        now = timezone.now()
        for key in limits.ERASING:
            self._own(key, 10)
            self._rule('everyone', None, key, 30)
            self.assertEqual(10, limits.applied(self.user, key))
        limits.settle(now)
        self.assertEqual(1, self._told())

    def test_a_notice_that_could_not_be_written_starts_nothing(self):
        from unittest import mock
        now = timezone.now()
        for key in limits.ERASING:
            self._rule('everyone', None, key, 30)
        with mock.patch('wama.common.utils.notifications.notify_in_app', return_value=0):
            self.assertEqual(0, limits.settle(now))
        limits.settle(now + timedelta(days=4))
        self.assertEqual({0}, {limits.applied(self.user, key) for key in limits.ERASING}, 'told today only')
        limits.settle(now + timedelta(days=7))
        self.assertEqual({30}, {limits.applied(self.user, key) for key in limits.ERASING})

    def test_an_inactive_account_loses_nothing_until_it_can_read_the_notice(self):
        now = timezone.now()
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=False)
        for key in limits.ERASING:
            self._rule('everyone', None, key, 30)
        for day in (0, 3, 30):
            limits.settle(now + timedelta(days=day))
        self.user = self._fresh()
        self.assertEqual({0}, {limits.applied(self.user, key) for key in limits.ERASING})
        get_user_model().objects.filter(pk=self.user.pk).update(is_active=True)
        limits.settle(now + timedelta(days=31))
        self.assertEqual(1, self._told())
        self.assertEqual({0}, {limits.applied(self._fresh(), key) for key in limits.ERASING})

    def test_the_calendar_shows_what_an_announced_duration_will_delete(self):
        from wama.common.services.retention import expirations_for
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.describer.models import Description
        now = timezone.now()
        old, recent = _instance(Description, self.user), _instance(Description, self.user)
        Description.objects.filter(pk=old.pk).update(created_at=now - timedelta(days=100))
        Description.objects.filter(pk=recent.pk).update(created_at=now - timedelta(days=10))
        self._rule('everyone', None, limits.MEDIA_DAYS, 30)
        limits.settle(now)
        begins = limits.starts(self.user, limits.MEDIA_DAYS)
        shown = {row['id']: row['expires_at'] for row in expirations_for(self.user, now, now + timedelta(days=60))}
        self.assertEqual({old.pk: begins, recent.pk: now + timedelta(days=20)}, shown)
        self.assertEqual([], expirations_for(self.user, now, now + timedelta(days=2)), 'nothing before it applies')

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


    def test_a_limit_that_deletes_nothing_applies_at_once_unannounced(self):
        now = timezone.now()
        quiet = [key for key in limits.PER_SUBJECT if not limits.LIMITS[key].erases]
        self.assertTrue(quiet)
        for key in quiet:
            self._rule('everyone', None, key, 30)
            self.assertEqual(30, limits.applied(self.user, key))
            self.assertEqual(30, limits.effective(self.user, key))
        self.assertEqual(0, limits.settle(now))
        self.assertEqual(0, self._told())


class InstanceSettingTest(_Base):
    """An instance setting is everyone's rule, set on the same page (Fabien, 2026-12-15 : « tous les
    réglages passent par la page seuils et limites »), never per subject nor in a profile."""

    def test_there_are_instance_settings_and_each_has_its_default_in_the_settings(self):
        from django.conf import settings
        self.assertTrue(limits.INSTANCE)
        self.assertEqual(set(limits.LIMITS), set(limits.PER_SUBJECT) | set(limits.INSTANCE))
        for key in limits.INSTANCE:
            self.assertTrue(limits.LIMITS[key].setting, key)
            self.assertTrue(hasattr(settings, limits.LIMITS[key].setting), key)

    def test_it_is_set_for_everyone_and_refused_for_any_other_subject(self):
        for key in limits.INSTANCE:
            with self.subTest(limit=key):
                # Dans ses bornes : une liste de choix (`choices`) ne vaut que l'une de ses valeurs.
                value = min(max(limits.LIMITS[key].minimum, 3), limits.LIMITS[key].maximum)
                self._rule('everyone', None, key, value)
                self.assertEqual(value, limits.general_rule(key))
                self.assertEqual(value, limits.rule_for(self.user, key))
                for kind, subject in (('role', self.role), ('orgunit', self.team),
                                      ('project', self.project), ('user', self.user)):
                    with self.assertRaises(limits.LimitRefused):
                        self._rule(kind, subject, key,
                                   min(value + 1, limits.LIMITS[key].maximum))
                with self.assertRaises(limits.LimitRefused):
                    limits.choose(self.user, {key: 1})

    def test_its_bounds_hold_and_an_hour_reads_as_an_hour(self):
        for key in limits.INSTANCE:
            limit = limits.LIMITS[key]
            with self.subTest(limit=key):
                if limit.minimum:
                    with self.assertRaises(limits.LimitRefused):
                        self._rule('everyone', None, key, limit.minimum - 1)
                with self.assertRaises(limits.LimitRefused):
                    self._rule('everyone', None, key, limit.maximum + 1)
                if limit.clock:
                    self.assertEqual(('00:00', '08:00'), (limits.describe(key, 0),
                                                          limits.describe(key, 8)))

    def test_the_page_answers_what_an_instance_setting_now_reads(self):
        self.client.force_login(self.admin)
        key = limits.INSTANCE[0]
        value = min(max(limits.LIMITS[key].minimum, 5), limits.LIMITS[key].maximum)  # dans ses bornes
        answer = self.client.post(reverse('accounts:usage-limit-set'), json.dumps(
            {'subject_type': 'everyone', 'subject_id': 0, 'key': key, 'value': value}),
            content_type='application/json').json()
        self.assertTrue(answer['success'])
        self.assertIn(f'everyone:0:{key}', answer['inherited'])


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
                cell = (f'data-subject-type="{kind}" data-subject-id="{getattr(subject, "pk", 0)}" '
                        f'data-key="{key}"')
                # An INSTANCE setting has one input, for everyone (2026-12-15).
                if kind == 'everyone' or key in limits.PER_SUBJECT:
                    self.assertIn(cell, html)
                else:
                    self.assertNotIn(cell, html)

    def test_every_limit_sits_in_one_declared_section_and_the_page_renders_them_in_order(self):
        """Les SECTIONS de la page (Fabien, 2026-12-23 : « des sections claires ») : chaque limite
        déclare la sienne (`Limit.section`), la page les rend dans l'ordre de `SECTIONS`, chaque
        limite une fois."""
        declared = [key for key, _label, _icon in limits.SECTIONS]
        self.assertEqual(set(), {l.section for l in limits.LIMITS.values()} - set(declared))
        rendered = limits.page_sections()
        self.assertEqual([k for k in declared if any(l.section == k for l in limits.LIMITS.values())],
                         [s['key'] for s in rendered])
        keys = [r['key'] for s in rendered for r in s['instance_rows']] + [
            c.key for s in rendered for c in s['columns']]
        self.assertEqual(sorted(limits.LIMITS), sorted(keys), 'every limit once, in its section')
        self.client.force_login(self.admin)
        html = self.client.get(reverse('accounts:usage-limits')).content.decode()
        self.assertEqual([s['key'] for s in rendered],
                         [k for k in declared if f'data-section="{k}"' in html])
        self.assertIn('limit-choice', html, 'a setting with named values is a list, not a number')

    def test_each_notification_family_has_its_e_mail_choice(self):
        """Le gestionnaire des cas d'envoi (2026-12-23, « par famille ») : chaque famille déclarée
        (`notifications.NOTIFICATION_FAMILIES`) a son réglage d'e-mail, dérivé — aucune liste à
        recopier — dans la section Notifications : pas d'e-mail, aussitôt, ou dans le résumé du jour
        (2026-12-24 ; une famille sans résumé n'offre que les deux premiers). La page le rend en
        liste, chaque choix nommé."""
        from wama.common.utils.notifications import NOTIFICATION_FAMILIES
        self.client.force_login(self.admin)
        html = self.client.get(reverse('accounts:usage-limits')).content.decode()
        for family in NOTIFICATION_FAMILIES:
            limit = limits.LIMITS[limits.NOTIFY_EMAIL_PREFIX + family.key]
            with self.subTest(family=family.key):
                self.assertEqual(('notifications', family.modes, 0, 2 if family.digest else 1,
                                  family.setting),
                                 (limit.section, limit.choices, limit.minimum, limit.maximum,
                                  limit.setting))
                self.assertEqual(["Pas d'e-mail", 'Aussitôt'] + (['Dans le résumé du jour']
                                                                 if family.digest else []),
                                 [limits.describe(limit.key, v) for v, _l in limit.choices])
                select = html.split(f'data-key="{limit.key}"', 1)[1].split('</select>', 1)[0]
                self.assertEqual(len(limit.choices), select.count('<option'))
        hour = limits.LIMITS[limits.NOTIFY_DIGEST_HOUR]
        self.assertEqual(('notifications', True, 23), (hour.section, hour.clock, hour.maximum))

    def test_setting_a_rule_tells_what_the_others_inherit(self):
        self.client.force_login(self.admin)
        key = next(iter(limits.LIMITS))
        self._post(subject_type='everyone', subject_id=0, key=key, value='90')
        answer = self._post(subject_type='orgunit', subject_id=self.lab.pk, key=key, value='0').json()
        self.assertEqual(limits.describe(key, 0), answer['inherited'][f'orgunit:{self.team.pk}:{key}'])
        self.assertEqual(limits.describe(key, 90), answer['inherited'][f'user:{self.admin.pk}:{key}'])
        self._post(subject_type='orgunit', subject_id=self.lab.pk, key=key, value='')
        self.assertEqual(1, UsageLimit.objects.count(), 'an emptied cell removes the rule')

    def test_the_page_costs_the_same_for_one_account_or_many(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        key = next(iter(limits.LIMITS))
        for kind, subject in (('role', self.role), ('orgunit', self.lab), ('project', self.project)):
            self._rule(kind, subject, key, 10)

        def cost():
            with CaptureQueriesContext(connection, ) as seen:
                limits.table()
            return len(seen)
        before = cost()
        for n in range(8):
            unit = OrgUnit.objects.create(code=f'LIM-{n}', name=f'U{n}', parent=self.team)
            self._account(f'limits_many_{n}', org_entity_code=unit.code)
        self.assertEqual(before, cost())

    def test_a_wrong_key_subject_or_value_is_refused(self):
        self.client.force_login(self.admin)
        key = next(iter(limits.LIMITS))
        for body in ({'subject_type': 'everyone', 'subject_id': 0, 'key': 'nope', 'value': 1},
                     {'subject_type': 'orgunit', 'subject_id': 999999, 'key': key, 'value': 1},
                     {'subject_type': 'everyone', 'subject_id': 0, 'key': key, 'value': -1},
                     {'subject_type': 'everyone', 'subject_id': 0, 'key': key, 'value': 'x'}):
            self.assertEqual(400, self._post(**body).status_code, body)
        self.assertEqual(400, self.client.post(reverse('accounts:usage-limit-set'), '[]',
                                               content_type='application/json').status_code)
        self.assertFalse(UsageLimit.objects.exists())

    def test_the_profile_card_shows_the_choice_and_the_imposed_rule(self):
        self._rule('orgunit', self.lab, limits.KEPT_VERSIONS, 7)
        self.client.force_login(self.user)
        html = self.client.get(reverse('accounts:profile')).content.decode()
        for key in limits.ERASING:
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
        # The instance settings (2026-12-15) : read and set for everyone, by an administrator only.
        hour = limits.TESTS_START_HOUR
        self.assertNotIn('instance', tool_api.list_usage_limits(self.user))
        self.assertIn(hour, {row['key'] for row in tool_api.list_usage_limits(self.admin)['instance']})
        self.assertIn('error', tool_api.set_usage_limit(self.admin, hour, 3, subject_type='orgunit',
                                                        subject='Lab', confirm=True))
        self.assertEqual(3, tool_api.set_usage_limit(self.admin, hour, 3, subject_type='everyone',
                                                     confirm=True)['value'])
        self.assertEqual(3, limits.general_rule(hour))
