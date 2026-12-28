"""
Calendrier — `common/services/calendar.py`, doc `WAMA_MEMORY.md §9bis.1`.

Trois familles de gardes :
- la couche OBSERVÉE dérive bien des sources du journal (aucune ligne par app), l'intervalle
  d'exécution vient de la mesure, et rien d'un autre utilisateur n'y entre ;
- la PLAGE RÉSERVÉE des tests nocturnes (décision de Fabien, 2026-09-28 ; réglée et placée après
  la maintenance depuis le 2026-12-15) n'est chevauchée par aucune autre entrée planifiée ;
- l'export iCalendar et les routes (menu du profil, connexion exigée).
"""
import os
import pickle
import re
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock
from zoneinfo import ZoneInfo

from celery.schedules import crontab
from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from wama.common.models import RunOutcome
from wama.common.services import calendar as cal

PARIS = ZoneInfo('Europe/Paris')


def _week():
    start = datetime(2026, 9, 28, tzinfo=PARIS)
    return start, start + timedelta(days=7)


class ObservedEventsTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('cal_owner', password='x')
        cls.other = User.objects.create_user('cal_other', password='x')

    def _description(self, user, created_at, **fields):
        from wama.describer.models import Description
        item = Description.objects.create(user=user, filename='photo.jpg', **fields)
        Description.objects.filter(pk=item.pk).update(created_at=created_at)
        return item

    def test_describer_is_a_calendar_source_without_a_line_in_the_app(self):
        from wama.common.services.journal import sources
        self.assertIn('describer', {s.app for s in sources()},
                      'le calendrier lit les sources du journal, dérivées de detail_registry')

    def test_an_executed_item_spans_its_measured_processing_time(self):
        ended_at = datetime(2026, 9, 29, 10, 0, tzinfo=PARIS)
        item = self._description(self.user, ended_at - timedelta(days=3), processing_seconds=600)
        outcome = RunOutcome.objects.create(app='describer', object_type='Description',
                                            object_id=item.pk, user=self.user, signal='produit')
        RunOutcome.objects.filter(pk=outcome.pk).update(occurred_at=ended_at)

        events = {e.key: e for e in cal.observed_events(self.user, *_week())}
        event = events[f'describer:Description:{item.pk}']
        self.assertEqual(event.end, ended_at)
        self.assertEqual(event.start, ended_at - timedelta(seconds=600))
        self.assertEqual(event.duration_source, 'measured')
        self.assertTrue(event.extra['executed'])
        from wama.common.app_registry import APP_CATALOG
        self.assertEqual(event.color, APP_CATALOG['describer']['color'],
                         "la couleur est l'IDENTITÉ de l'app, jamais une couleur d'état")

    def test_a_never_executed_item_appears_at_its_creation(self):
        created_at = datetime(2026, 9, 30, 14, 0, tzinfo=PARIS)
        item = self._description(self.user, created_at)
        event = {e.key: e for e in cal.observed_events(self.user, *_week())}[
            f'describer:Description:{item.pk}']
        self.assertEqual(event.start, created_at)
        self.assertEqual(event.end, created_at + timedelta(minutes=cal.POINT_MINUTES))
        self.assertFalse(event.extra['executed'])

    def test_an_app_without_catalog_entry_keeps_an_identity_color(self):
        # The identity itself is tested where it lives (`tests_catalogues.AppIdentityTest`);
        # here, that the calendar NAMES and PAINTS an event with it — a key nothing declares
        # gets the transversal colour, never the default blue of FullCalendar.
        from unittest import mock
        from wama.common.app_registry import world_color
        now = timezone.now()
        due = [{'app': 'app_without_entry', 'id': 1, 'expires_at': now + timedelta(days=1)}]
        with mock.patch('wama.common.services.retention.expirations_for', return_value=due):
            events = cal.expiry_events(self.user, now - timedelta(days=1), now + timedelta(days=35))
        self.assertEqual(1, len(events))
        self.assertEqual(world_color('transverse'), events[0].color)
        self.assertIn('App without entry', events[0].title)

    def test_an_item_carries_the_hook_that_shows_its_card_in_the_panel(self):
        """Le clic montre la card au volet, comme le journal : l'événement porte l'aperçu commun
        (`data-preview-url` côté page, d'où l'inspecteur dérive la fiche) et le NOM déclaré de
        son app. Contre-épreuve : un lot n'a pas de card, donc pas d'aperçu."""
        from wama.common.utils.detail_registry import DetailRegistry
        item = self._description(self.user, datetime(2026, 9, 30, 14, 0, tzinfo=PARIS))
        event = {e.key: e for e in cal.observed_events(self.user, *_week())}[
            f'describer:Description:{item.pk}']
        props = event.as_fullcalendar()['extendedProps']
        self.assertEqual(DetailRegistry.preview_url('describer', item.pk), props['previewUrl'])
        self.assertEqual(reverse('common:unified_preview', args=['describer', item.pk]),
                         props['previewUrl'])
        self.assertEqual('Describer', props['appLabel'])
        from wama.describer.models import BatchDescription
        batch = BatchDescription.objects.create(user=self.user, total=3)
        BatchDescription.objects.filter(pk=batch.pk).update(
            created_at=datetime(2026, 9, 30, 15, 0, tzinfo=PARIS))
        (lot,) = [e for e in cal.batch_events(self.user, *_week()) if e.extra.get('batchId') == batch.pk]
        self.assertEqual('', lot.as_fullcalendar()['extendedProps']['previewUrl'])

    def test_another_users_items_never_appear(self):
        item = self._description(self.other, datetime(2026, 9, 30, 9, 0, tzinfo=PARIS))
        keys = {e.key for e in cal.observed_events(self.user, *_week())}
        self.assertNotIn(f'describer:Description:{item.pk}', keys)

    def test_an_item_outside_the_window_is_left_out(self):
        item = self._description(self.user, datetime(2026, 8, 1, 9, 0, tzinfo=PARIS))
        keys = {e.key for e in cal.observed_events(self.user, *_week())}
        self.assertNotIn(f'describer:Description:{item.pk}', keys)


class ReservedNightlyWindowTest(TestCase):
    """La plage des tests automatiques est RÉSERVÉE (décision de Fabien, 2026-09-28) et vient APRÈS
    la maintenance de la nuit. Depuis le 2026-12-15 c'est la plage RÉGLÉE de chaque nuit
    (`nightly_plan.planned_windows`), plus trois heures fixes : rien de planifié n'y entre, parce
    qu'elle commence après la dernière maintenance qui tombe dans ses bornes."""

    def test_every_declared_window_names_a_real_beat_entry(self):
        beat = set(getattr(settings, 'CELERY_BEAT_SCHEDULE', {}) or {})
        for name in cal.BEAT_WINDOWS:
            if name == 'nightly-tests' and os.environ.get('NIGHTLY_TESTS_ENABLED') == '0':
                continue   # retirée volontairement par l'exploitation
            with self.subTest(entry=name):
                self.assertIn(name, beat, 'déclaration orpheline : aucune entrée beat de ce nom')

    def test_every_beat_entry_names_a_registered_task(self):
        # Une entrée planifiée dont la tâche n'existe pas échoue chaque nuit en silence, côté
        # worker (« Received unregistered task ») : rien ne le dit à l'écran. GÉNÉRIQUE — toute
        # entrée ajoutée est couverte sans y penser (2026-10-04, après trois ajouts en un jour).
        from celery import current_app
        current_app.loader.import_default_modules()
        registered = set(current_app.tasks)
        for name, entry in (getattr(settings, 'CELERY_BEAT_SCHEDULE', {}) or {}).items():
            with self.subTest(entry=name):
                self.assertIn(entry.get('task'), registered,
                              'tâche inconnue de Celery : nom mal écrit ou module non importé')

    def _tests_windows(self):
        if 'nightly-tests' not in settings.CELERY_BEAT_SCHEDULE:
            self.skipTest('tests automatiques retirés par l’exploitation (NIGHTLY_TESTS_ENABLED=0)')
        return [w for w in cal.reserved_windows(*_week(), resource='gpu')
                if w.extra['beatEntry'] == 'nightly-tests']

    def test_the_tests_reserve_one_window_a_night(self):
        windows = self._tests_windows()
        self.assertEqual(7, len(windows), 'une plage de tests par nuit')
        self.assertEqual(2, sum(1 for w in windows if w.extra['weekend']),
                         'le samedi et le dimanche matin prennent la fin du week-end')
        for w in windows:
            self.assertEqual('common.run_nightly_tests', w.extra['task'])
            self.assertLess(w.start, w.end)

    def test_no_scheduled_entry_overlaps_a_reserved_window(self):
        conflicts = cal.reserved_window_conflicts(*_week())
        self.assertEqual(
            [], [(r.title, r.start.isoformat(), o.title, o.start.isoformat()) for r, o in conflicts],
            'une entrée planifiée chevauche la plage des tests nocturnes — déplacer l\'entrée '
            '(ou la campagne) plutôt que de laisser les tests se rallonger')

    def test_counter_proof_maintenance_moved_into_the_window_pushes_the_tests_back(self):
        """Avancer ou reculer la maintenance déplace la plage des tests d'elle-même (décision 2 du
        `WAMA_VERIFICATION §12.9`) : une sauvegarde de 20 min mise à 04:20 la fait commencer à 04:40, et
        leur relance puis la purge, qui la suivent, à 05:35."""
        from datetime import time
        schedule = dict(settings.CELERY_BEAT_SCHEDULE)
        schedule['backup-db-daily'] = dict(schedule['backup-db-daily'],
                                           schedule=crontab(hour=4, minute=20))
        with override_settings(CELERY_BEAT_SCHEDULE=schedule):
            windows = self._tests_windows()
            conflicts = cal.reserved_window_conflicts(*_week())
        self.assertEqual([], [(r.title, o.title) for r, o in conflicts])
        self.assertEqual(7, len(windows))
        for w in windows:
            self.assertGreaterEqual(w.start.astimezone(PARIS).time(), time(5, 35))

    def test_interval_entries_are_background_beats_not_appointments(self):
        keys = {w.extra['beatEntry'] for w in cal.maintenance_windows(*_week())}
        self.assertNotIn('ollama-residency-refresh', keys)

    def test_an_entry_that_runs_every_hour_does_not_push_the_tests_back(self):
        """2026-12-24 to 26 : the hourly digest of the notifications (`crontab(minute=5)`) counted as
        maintenance ; the last one before 08:00 opened the window at 07:20."""
        beat = dict(settings.CELERY_BEAT_SCHEDULE)
        beat['t-hourly'] = {'task': 'common.t', 'schedule': crontab(minute=5)}
        with override_settings(CELERY_BEAT_SCHEDULE=beat):
            entries = {w.extra['beatEntry'] for w in cal.maintenance_windows(*_week())}
            windows = self._tests_windows()
        self.assertNotIn('t-hourly', entries)
        # Nothing learned here: 01:30, then the DECLARED durations of the six steps (50+5+60+20+45+10).
        self.assertEqual({(4, 40)}, {(w.start.astimezone(PARIS).hour, w.start.astimezone(PARIS).minute)
                                     for w in windows})

    def test_occurrences_follow_the_beat_timezone(self):
        windows = [w for w in cal.maintenance_windows(*_week(), planned=False)
                   if w.extra['beatEntry'] == 'purge-expired-media']
        self.assertEqual(len(windows), 7)
        for w in windows:
            local = w.start.astimezone(PARIS)
            self.assertEqual((local.hour, local.minute), (4, 30))   # the four backups, then their retry


class NightChainTest(TestCase):
    """One step of the night starts at the END of another (`beat_chain`, asked by Fabien on 2026-12-28:
    « sauvegarder → trigger → purges → trigger → tests »), and the durations are learned."""

    PATH = ['backup-models-daily', 'backup-config-daily', 'backup-media-daily', 'backup-db-daily',
            'retry-backups-daily', 'purge-expired-media', 'nightly-tests']

    def setUp(self):
        from django.core.cache import cache
        from wama.common.services import beat_chain
        self.chain, self.sent = beat_chain, []
        if 'nightly-tests' not in settings.CELERY_BEAT_SCHEDULE:
            self.skipTest('tests automatiques retirés par l’exploitation (NIGHTLY_TESTS_ENABLED=0)')
        cache.clear()
        self.addCleanup(cache.clear)
        sending = mock.patch('celery.current_app.send_task',
                             side_effect=lambda task, **options: self.sent.append((task, options)))
        sending.start()
        self.addCleanup(sending.stop)
        self.now = datetime(2026, 12, 29, 1, 30, tzinfo=PARIS)
        clock = mock.patch.object(beat_chain, '_now', side_effect=lambda: self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def _message(self, name):
        """What a worker reads: the headers beat, or the step before, has put on the message."""
        if self.sent:
            options = self.sent[-1][1]
            return {'id': options['task_id'], **options['headers']}
        return {'id': 'root', **settings.CELERY_BEAT_SCHEDULE[name]['options']['headers']}

    def _play(self, name, minutes=1, state='SUCCESS', result=None):
        request = self._message(name)
        self.chain.step_started(request)
        self.now += timedelta(minutes=minutes)
        self.chain.step_ended(request, state, result)
        return request

    def test_every_chained_step_leads_back_to_an_hour(self):
        for name, entry in settings.CELERY_BEAT_SCHEDULE.items():
            if not isinstance(entry['schedule'], self.chain.after):
                continue
            with self.subTest(entry=name):
                root = self.chain.chain_of(name)[0]
                self.assertIsInstance(settings.CELERY_BEAT_SCHEDULE[root]['schedule'], crontab)
                self.assertIn(name, cal.BEAT_WINDOWS, 'its declared duration is its ceiling')
        self.assertEqual(self.PATH, self.chain.chain_of('nightly-tests'),
                         'everything is saved before anything is purged, then the tests')

    def test_beat_itself_never_starts_a_chained_step_and_can_store_it(self):
        long_ago = datetime(2026, 1, 1, tzinfo=PARIS)
        step = settings.CELERY_BEAT_SCHEDULE['purge-expired-media']['schedule']
        tests = settings.CELERY_BEAT_SCHEDULE['nightly-tests']['schedule']
        self.assertFalse(step.is_due(long_ago).is_due)
        self.assertGreater(step.is_due(long_ago).next, 365 * 24 * 3600, 'longer than any life of beat')
        self.assertTrue(tests.is_due(long_ago).is_due, 'the tests keep their beat')
        for planned in (step, tests):
            self.assertEqual(planned, pickle.loads(pickle.dumps(planned)))
        self.assertNotEqual(step, tests)

    def test_a_chained_step_never_stops_the_clock_behind_it(self):
        """Beat itself, on the real schedule, for more than a day: it only waits for the HEAD of its list, so a
        step that is never due and gets there stops every other one (2026-12-28: one hour after its start)."""
        from collections import Counter

        from celery import current_app
        from celery.beat import Scheduler
        entries = {name: {**entry, 'schedule': pickle.loads(pickle.dumps(entry['schedule']))}
                   for name, entry in settings.CELERY_BEAT_SCHEDULE.items()}
        sent, clock = Counter(), [datetime(2026, 12, 28, 13, 27, 47, tzinfo=PARIS)]
        with mock.patch.object(type(current_app._get_current_object()), 'now', lambda _app: clock[0]), \
                mock.patch.object(Scheduler, 'apply_entry', lambda _s, entry, producer=None: sent.update([entry.name])), \
                mock.patch.object(Scheduler, 'producer', None):
            beat = Scheduler(current_app, lazy=True)
            beat.update_from_dict(entries)
            end = clock[0] + timedelta(hours=26)
            while clock[0] < end:
                clock[0] += timedelta(seconds=max(beat.tick(), 0.02))
        self.assertEqual(1, sent[self.PATH[0]], 'the first step of the night')
        self.assertGreater(sent['dispatch-scheduled-actions'], 25 * 60, 'every minute, to the end')
        chained = {n for n, e in entries.items() if isinstance(e['schedule'], self.chain.after)}
        self.assertEqual({'nightly-tests'}, chained & set(sent), 'only the one that keeps a beat')

    def test_the_end_of_each_step_starts_the_next_one_once(self):
        for position, name in enumerate(self.PATH[:-1]):
            self.assertEqual('running' if position else '', self.chain.standing('nightly-tests'))
            request = self._play(name, state='FAILURE' if name == 'backup-db-daily' else 'SUCCESS')
            self.chain.step_ended(request, 'SUCCESS', None)          # and the safety net crosses it
            self.assertEqual([], self.chain.resume())
        self.assertEqual([settings.CELERY_BEAT_SCHEDULE[n]['task'] for n in self.PATH[1:]],
                         [task for task, _options in self.sent])
        self.assertEqual('done', self.chain.standing('nightly-tests'))
        # Its state outlives its night : said of that one, never of the next (2026-12-28).
        from wama.common.services import nightly_plan
        night = nightly_plan.night_of(self.now)
        self.assertEqual(['done', ''], [nightly_plan._chain_standing(morning)
                                        for morning in (night, night + timedelta(days=1))])

    def test_a_backup_started_by_hand_starts_nothing(self):
        for request in ({'id': 'button'}, {'id': 'x', self.chain.ENTRY_HEADER: 'dispatch-scheduled-actions'}):
            self.chain.step_started(request)
            self.chain.step_ended(request, 'SUCCESS', None)
        self.assertEqual([], self.sent)

    def test_the_worker_signals_carry_the_name_of_the_step(self):
        """The real path of a task in a worker, not the functions called by hand."""
        from celery import current_app
        from celery.app.trace import build_tracer
        current_app.loader.import_default_modules()
        task = current_app.tasks['common.resume_beat_chain']
        for headers, launched in (({}, 0), ({self.chain.ENTRY_HEADER: 'backup-config-daily'}, 1)):
            request = {'id': 'signal', 'args': (), 'kwargs': {}, 'task': task.name, **headers}
            build_tracer(task.name, task, app=current_app)('signal', (), {}, request)
            self.assertEqual(launched, len(self.sent), headers)

    def test_a_dead_or_endless_step_lets_the_next_one_go(self):
        from django.core.cache import cache
        ceiling = self.chain.ceiling_minutes('backup-models-daily')
        for name, minutes, dead, launched in (
                ('within its ceiling', ceiling - 1, False, 0), ('past it', ceiling + 1, False, 1),
                ('killed with its worker', 1, True, 1)):
            cache.clear()
            self.sent.clear()
            self.chain.step_started(self._message('backup-models-daily'))
            self.now += timedelta(minutes=minutes)
            with self.subTest(name), mock.patch(
                    'wama.common.utils.process_control.is_task_on_dead_process',
                    side_effect=lambda task, *_owner: dead and task == 'root'):
                self.assertEqual(launched, len(self.chain.resume()))
                self.assertEqual([], self.chain.resume(), 'once only')
        # A relay lost between the end of the step and the sending of the next one.
        cache.clear()
        self.sent.clear()
        with mock.patch.object(self.chain, 'launch_followers', return_value=[]):
            self._play('backup-models-daily')
        self.assertEqual(['backup-config-daily'], self.chain.resume())

    #: What each backup of the night runs, and what it renders when complete.
    WORK = {'backup-models-daily': 'wama.model_manager.services.remote_backup.RemoteBackupService.backup_all_models',
            'backup-config-daily': 'wama.common.services.config_backup.backup_config',
            'backup-media-daily': 'wama.common.services.media_backup.backup_all_media'}

    def _backups(self, plan, dead=()):
        """Plays the backups with `plan` = `{step: [what it lacks at each attempt]}`, then the step that takes
        them up. Returns `(its result, {step: attempts}, the waits)`. The tasks are the real ones."""
        from celery import current_app
        from wama.common.services.mirror_sync import new_summary
        current_app.loader.import_default_modules()
        seen = {name: 0 for name in self.PATH[:4]}

        def work(step):
            def run(*_args, **_kwargs):
                lacks = plan.get(step) or ['']
                lack = lacks[min(seen[step], len(lacks) - 1)]
                seen[step] += 1
                if lack == 'boom':
                    raise RuntimeError(lack)
                errors = [lack] if lack else []
                if step == 'backup-config-daily':          # it only lists its errors: its task concludes
                    return {'copied': [], 'unchanged': [], 'errors': errors}
                return {**new_summary('/nas'), 'success': not lack, 'errors': errors}
            return run

        def database(command, **options):
            result = work('backup-db-daily')()
            self.dumps.append(options['dump'])
            command.dump_name = 'tonight.dump'
            command.remote_error = result['errors'][0] if result['errors'] else ''
        self.dumps = []
        patches = [mock.patch(path, side_effect=work(step)) for step, path in self.WORK.items()]
        patches += [mock.patch('django.core.management.call_command', side_effect=database),
                    mock.patch('wama.common.utils.process_control.is_task_on_dead_process',
                               side_effect=lambda task, *_owner: task in self.killed)]
        self.killed = []
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        for name in self.PATH[:4]:
            request = self._message(name)
            self.chain.step_started(request)
            if name in dead:
                self.killed.append(request['id'])
                self.chain.resume()
                continue
            done = current_app.tasks[settings.CELERY_BEAT_SCHEDULE[name]['task']].apply(throw=False)
            self.chain.step_ended(request, done.state, done.result)
        with mock.patch('time.sleep') as sleep:
            request = self._message('retry-backups-daily')
            self.chain.step_started(request)
            done = current_app.tasks['common.retry_backups'].apply(throw=False)
            self.chain.step_ended(request, done.state, done.result)
        return done.result, seen, [call.args[0] for call in sleep.call_args_list]

    def test_the_backups_that_failed_are_done_again_before_the_purge(self):
        """Fabien, 2026-12-28 : « relancer automatiquement les sauvegardes manquantes en cas d'échec avant la
        purge ». Whatever the way it failed ; a complete one is not done twice."""
        result, seen, waits = self._backups(
            {'backup-models-daily': ['boom', ''], 'backup-config-daily': ['NAS down', 'NAS down', ''],
             'backup-db-daily': ['remote copy refused', '']})
        self.assertEqual({'backup-models-daily': 2, 'backup-config-daily': 3, 'backup-media-daily': 1,
                          'backup-db-daily': 2}, seen)
        self.assertEqual((True, {}), (result['success'], result['missing']), result)
        self.assertEqual([60, 120], waits, 'the waits of the common rule')
        self.assertEqual(['', 'tonight.dump'], self.dumps, 'a dump already made here is copied, not made again')
        self.assertEqual('common.purge_expired_media', self.sent[-1][0], 'and only then the purge')
        self.assertEqual(5, len(self.sent), 'a step done again starts nothing by itself')

    def test_nothing_missing_costs_nothing(self):
        result, seen, waits = self._backups({})
        self.assertEqual(({1}, [], 0), (set(seen.values()), waits, result['rounds']))

    def test_a_backup_killed_with_its_worker_is_done_again_and_one_still_running_is_left(self):
        name = 'backup-media-daily'
        _result, seen, _waits = self._backups({}, dead=(name,))
        self.assertEqual(1, seen[name], 'the only real run is the one of the retry')
        self.killed.clear()
        for state, lacks in (({'missing': 'x', 'ended': None}, {}), ({'missing': 'x', 'ended': 'z'}, {name: 'x'}),
                             ({'missing': 'x', 'ended': 'z', 'run': 'last night'}, {})):
            with self.subTest(state):
                self.chain._note(name, **state)
                self.assertEqual(lacks, self.chain.incomplete_before('retry-backups-daily'))

    def test_what_is_still_missing_after_the_retries_is_told_and_the_night_goes_on(self):
        with mock.patch('wama.common.utils.notifications.notify_admins') as told, \
                mock.patch('wama.common.utils.network_retry.failed_retries', return_value=2):
            result, seen, _waits = self._backups({'backup-media-daily': ['NAS down']})
        self.assertEqual(3, seen['backup-media-daily'], 'the instance setting « failed_retries » decides')
        self.assertEqual({'backup-media-daily': 'NAS down'}, result['missing'])
        kind, _subject, body = told.call_args.args
        self.assertIn('Miroir des médias vers le NAS : NAS down', body)
        from wama.common.services.notification_panel import STYLE_BY_KIND
        self.assertIn(kind, STYLE_BY_KIND)
        self.assertEqual('common.purge_expired_media', self.sent[-1][0])

    def test_the_purge_deletes_nothing_while_a_backup_is_missing(self):
        """Fabien, 2026-12-28 : « Oui, reporte la purge à la nuit suivante dans ce cas » — whatever it deletes ;
        the notices still go, and so do the tests of the night. Asked by hand, it is not held."""
        from celery import current_app
        from celery.app.trace import build_tracer
        with mock.patch('wama.common.utils.notifications.notify_admins'), \
                mock.patch('wama.common.utils.network_retry.failed_retries', return_value=0):
            self._backups({'backup-media-daily': ['NAS down']})
        retention, released = 'wama.common.services.retention.', 'wama.common.services.released_files.'
        purge = current_app.tasks['common.purge_expired_media']
        # Traced as in a worker: `apply` does not put the headers where a message carries them.
        run = build_tracer(purge.name, purge, app=current_app, eager=True)
        message = self._message('purge-expired-media')
        media, late, saved = 'backup-media-daily', {'missing': '', 'ended': None}, {'missing': '', 'ended': 'z'}
        lost, base = {**saved, 'run': 'another night'}, 'backup-db-daily'
        for case, step, state, planned, held in (
                ('still missing', media, {}, True, True), ('by hand', media, {}, False, False),
                ('still running past its ceiling', media, late, True, True),
                ('no trace of this night', media, lost, True, True),
                ('all saved', media, {**saved, 'run': message[self.chain.RUN_HEADER]}, True, False),
                ('the database is missing', base, {'missing': 'x'}, True, True), ('saved', base, saved, True, False),
                ('only the models are missing', 'backup-models-daily', {'missing': 'x', 'ended': 'z'}, True, False)):
            self.chain._note(step, **state)
            request = {**(message if planned else {'id': 'hand'}), 'args': (), 'kwargs': {}, 'task': purge.name}
            with self.subTest(case), mock.patch('wama.common.utils.notifications.notify_admins') as told, \
                    mock.patch(retention + 'purge_expired_media', side_effect=lambda dry_run: {}) as cards, \
                    mock.patch(retention + 'purge_expired_temp') as temp, \
                    mock.patch(released + 'purge_expired_released', return_value={'deleted': 1}) as files, \
                    mock.patch(retention + 'upcoming_expirations', return_value={}) as notices:
                result = run(request['id'], (), {}, request).retval
                self.assertEqual((held, held, not held), (cards.call_args.kwargs['dry_run'],
                                                          temp.call_args.kwargs['dry_run'], files.called))
                self.assertTrue(notices.called)
                self.assertEqual((held, held), (bool(self.chain.shortfall('SUCCESS', result)), told.called),
                                 'a purge held is always told, whatever holds it')
        self.assertIn('common.start_planned_tests', [task for task, _options in self.sent])

    def test_the_planned_duration_shrinks_and_grows_by_steps(self):
        """Fabien: « la plage se réduit d'elle-même progressivement si elle est trop longue et réaugmente
        progressivement si elle devient trop courte avec toujours une marge »."""
        name, seen = 'backup-models-daily', []
        self.assertEqual((50, 'declared'), cal.window_minutes(name))
        for minutes in (30, 4, 4, 4, 4, 4, 4, 4, 40, 40, 40, 40):
            self.sent.clear()
            self._play(name, minutes)
            seen.append(cal.window_minutes(name)[0])
        self.assertEqual('measured', cal.window_minutes(name)[1])
        shrinking, growing = seen[:8], seen[7:]
        self.assertEqual(sorted(shrinking, reverse=True), shrinking)
        self.assertEqual(sorted(growing), growing)
        self.assertGreater(seen[1], 4 * 2, 'one short night does not close the window')
        self.assertTrue(4 < seen[7] <= 10, seen)
        self.assertGreaterEqual(seen[-1], 40, 'the margin covers the new pace')
        self.assertGreaterEqual(self.chain.ceiling_minutes(name), 50)
        before = cal.window_minutes(name)
        self.sent.clear()
        self._play(name, 1, result={'success': False})
        self.sent.clear()
        self._play(name, 1, state='FAILURE')
        self.assertEqual(before, cal.window_minutes(name), 'an incomplete pass teaches nothing')

    def test_what_is_learned_moves_every_following_step_on_the_calendar(self):
        def hours():
            return {w.extra['beatEntry']: w.start.astimezone(PARIS).strftime('%H:%M')
                    for w in cal.maintenance_windows(*_week()) if w.extra.get('chained')}
        self.assertEqual('02:25', hours()['backup-media-daily'])
        self._play('backup-models-daily', 4)
        after = hours()
        self.assertEqual(('01:30', '01:40', '01:45'), tuple(after[n] for n in self.PATH[:3]))
        self.assertEqual('01:45', cal.next_occurrence('backup-media-daily', _week()[0])
                         .astimezone(PARIS).strftime('%H:%M'), 'one entry alone is placed the same')

    def test_the_campaign_follows_the_real_end_not_the_planned_one(self):
        from wama.common.services import nightly_plan
        at_three = datetime(2026, 12, 29, 3, 0, tzinfo=PARIS)
        self.assertIn('waiting', nightly_plan.start_if_due(at_three), 'planned until 04:40')
        for name in self.PATH[:-1]:
            self._play(name)
            if name == 'backup-media-daily':
                late = nightly_plan.start_if_due(datetime(2026, 12, 29, 5, 30, tzinfo=PARIS))
                self.assertIn('en cours', late['waiting'], 'planned to be over, and it is not')
        with mock.patch.object(nightly_plan, 'held_by', return_value='commit'):
            self.assertEqual('commit', nightly_plan.start_if_due(at_three).get('held'))


class BrokerTransportOptionsTest(SimpleTestCase):
    """Le délai de redélivrance COUVRE la plus longue campagne planifiée.

    Mesuré le 2026-09-28 : le bloc des priorités réaffectait `CELERY_BROKER_TRANSPORT_OPTIONS` et
    perdait le `visibility_timeout` de 6 h depuis le 29/07 — Redis relivrait alors toute tâche non
    confirmée au bout d'une heure, pendant que la suite nocturne GPU (2 h 16) tournait encore.
    """

    def test_the_priority_options_did_not_erase_the_visibility_timeout(self):
        options = settings.CELERY_BROKER_TRANSPORT_OPTIONS
        self.assertEqual(options.get('queue_order_strategy'), 'priority')
        self.assertEqual(options.get('visibility_timeout'), 6 * 3600)

    def test_the_timeout_outlasts_the_longest_reserved_window(self):
        longest = max(cal.window_minutes(name)[0] for name in cal.BEAT_WINDOWS)
        self.assertGreater(settings.CELERY_BROKER_TRANSPORT_OPTIONS['visibility_timeout'],
                           longest * 60, 'une campagne relivrée en cours d’exécution tournerait deux fois')

    def test_a_planned_campaign_never_outlasts_the_timeout(self):
        """2026-12-15 : la plage du week-end (réglable jusqu'à 10 h et plus) dépasse le délai de
        redélivrance ; aucun test ne PART au-delà de `campaign_deadline`."""
        from wama.common.services.nightly_plan import campaign_deadline
        started = datetime(2026, 12, 19, 2, 0, tzinfo=PARIS)
        deadline = campaign_deadline(started, started + timedelta(hours=8))
        self.assertLess(deadline - started,
                        timedelta(seconds=settings.CELERY_BROKER_TRANSPORT_OPTIONS['visibility_timeout']))
        self.assertEqual(started + timedelta(hours=2),
                         campaign_deadline(started, started + timedelta(hours=2)))


class IcsExportTest(TestCase):

    def test_text_is_escaped_and_long_lines_are_folded(self):
        start = timezone.now()
        event = cal.CalendarEvent(key='describer:Description:1', title='Réunion, bilan; ' * 10,
                                  start=start, end=start + timedelta(minutes=5),
                                  nature=cal.NATURE_OBSERVED, scope=cal.SCOPE_USER,
                                  app='describer')
        ics = cal.to_ics([event], host='wama.test')
        self.assertIn('BEGIN:VEVENT', ics)
        self.assertIn('UID:describer:Description:1@wama.test', ics)
        self.assertIn('Réunion\\, bilan\\;', ics)
        for line in ics.split('\r\n'):
            self.assertLessEqual(len(line.encode('utf-8')), 75)


class CalendarRoutesTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('cal_viewer', password='x')

    def test_the_page_is_reached_from_the_profile_menu(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('common:calendar'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'href="%s"' % reverse('common:calendar'))
        self.assertContains(response, 'vendors/fullcalendar-6.1.15/index.global.min.js')

    def test_the_panel_hosts_the_card_of_the_clicked_item_and_nothing_empty(self):
        """Fabien (2026-10-18) : le volet montrait Médias / « Aucun paramètre disponible » /
        Actions vides. Il héberge la card cliquée — aperçu et fiche par l'inspecteur COMMUN,
        l'action « ouvrir dans l'app » — et rien qui ne se remplisse pas."""
        self.client.force_login(self.user)
        html = self.client.get(reverse('common:calendar')).content.decode()
        self.assertIn('id="media-section"', html)
        self.assertIn('id="inspectorActions"', html)
        self.assertIn('Cliquez un élément', html)
        self.assertNotIn('Aucun paramètre disponible', html)
        self.assertNotIn('id="settings-section"', html)
        js = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
              / 'wama-calendar.js').read_text(encoding='utf-8')
        self.assertIn('WamaInspector.init', js)
        self.assertIn("setAttribute('data-preview-url'", js)
        self.assertIn('inspector.selectItem(String(p.itemId), info.el)', js)

    def test_going_to_a_card_in_its_app_is_written_once(self):
        """Le passage « ouvrir l'élément dans son app, sélectionné » s'écrit à côté de sa lecture
        (`WamaQueue.openCard`, à côté de `focusFromSession`) : le journal et le calendrier
        l'appellent, aucun ne le recopie."""
        root = Path(settings.BASE_DIR) / 'wama' / 'common'
        queue = (root / 'static' / 'common' / 'js' / 'wama-queue.js').read_text(encoding='utf-8')
        self.assertIn('window.WamaQueue.openCard = openCard', queue)
        for path in (root / 'static' / 'common' / 'js' / 'wama-calendar.js',
                     root / 'templates' / 'common' / 'journal.html'):
            with self.subTest(page=path.name):
                src = path.read_text(encoding='utf-8')
                self.assertIn('WamaQueue.openCard(', src)
                self.assertNotIn("setItem('wama_focus_select'", src)

    def test_the_focus_handoff_has_a_single_writer(self):
        """Les deux clés que lit `focusFromSession` ne s'écrivent que par `WamaQueue.markFocus`
        (la duplication de `queue-actions.js` les écrivait elle aussi, au même format)."""
        writers = set()
        for root in ('wama', 'wama_lab'):
            for path in (Path(settings.BASE_DIR) / root).rglob('*'):
                if path.suffix not in ('.js', '.html') or 'staticfiles' in path.parts:
                    continue
                src = path.read_text(encoding='utf-8', errors='replace')
                if re.search(r"setItem\(\s*'wama_focus_(card|select)'", src):
                    writers.add(path.name)
        self.assertEqual(writers, {'wama-queue.js'})
        actions = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
                   / 'queue-actions.js').read_text(encoding='utf-8')
        self.assertIn('WamaQueue.markFocus(', actions)

    def test_events_require_a_login(self):
        response = self.client.get(reverse('common:calendar_events'))
        self.assertEqual(response.status_code, 302)

    def test_events_are_served_in_the_fullcalendar_shape(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('common:calendar_events'),
                                   {'start': '2026-09-28T00:00:00+02:00',
                                    'end': '2026-10-05T00:00:00+02:00'})
        self.assertEqual(response.status_code, 200)
        events = response.json()
        self.assertTrue(events, 'la maintenance planifiée au moins')
        self.assertTrue({'id', 'title', 'start', 'end', 'extendedProps'} <= set(events[0]))
        hidden = self.client.get(reverse('common:calendar_events'),
                                 {'start': '2026-09-28T00:00:00+02:00',
                                  'end': '2026-10-05T00:00:00+02:00', 'maintenance': '0'}).json()
        self.assertFalse([e for e in hidden if e['extendedProps']['scope'] == 'instance'])

    def test_ics_export_is_an_attachment(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse('common:calendar_ics'))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response['Content-Type'].startswith('text/calendar'))
        self.assertIn('attachment', response['Content-Disposition'])


class ExecutionIntervalTest(TestCase):
    """`_interval` : la fin la plus RÉCENTE gagne, et chaque source de durée est la bonne."""

    def _src(self, start_field=None, end_field=None):
        from types import SimpleNamespace
        return SimpleNamespace(app='transcriber', champ_date='created_at',
                               start_field=start_field, end_field=end_field)

    def _obj(self, **fields):
        from types import SimpleNamespace
        base = {'pk': 1, 'status': 'SUCCESS', 'processing_seconds': 0,
                'created_at': datetime(2026, 7, 1, 9, 0, tzinfo=PARIS)}
        base.update(fields)
        return SimpleNamespace(**base)

    def test_an_external_import_end_is_not_hidden_by_an_older_production(self):
        # Mesuré le 2026-09-28 : transcription #177, produite en juillet, puis un résultat
        # EXTERNE importé le 25/09 (`finished_at`, aucun `RunOutcome`). C'est l'import qui est
        # la dernière exécution — et la durée de la production de juillet ne s'y applique pas.
        produced = datetime(2026, 7, 25, 12, 0, tzinfo=PARIS)
        imported = datetime(2026, 9, 25, 0, 42, tzinfo=PARIS)
        obj = self._obj(finished_at=imported, processing_seconds=3600)
        began, ended, nature, source, executed = cal._interval(
            obj, self._src(end_field='finished_at'), (produced, 'produit'), None, imported)
        self.assertEqual(ended, imported)
        self.assertEqual(began, imported - timedelta(minutes=cal.POINT_MINUTES))
        self.assertEqual((nature, source, executed), (cal.NATURE_OBSERVED, 'declared', True))

    def test_a_lab_session_spans_its_own_start_and_completion(self):
        started = datetime(2026, 9, 20, 10, 0, tzinfo=PARIS)
        completed = datetime(2026, 9, 20, 11, 30, tzinfo=PARIS)
        obj = self._obj(status='completed', started_at=started, completed_at=completed)
        began, ended, _nature, source, _executed = cal._interval(
            obj, self._src('started_at', 'completed_at'), None, None, completed)
        self.assertEqual((began, ended, source), (started, completed, 'measured'))

    def test_a_running_item_ends_where_the_observed_rate_predicts(self):
        now = datetime(2026, 9, 28, 12, 0, tzinfo=PARIS)
        began_at = now - timedelta(minutes=10)
        obj = self._obj(status='RUNNING', progress=25)
        began, ended, nature, source, _executed = cal._interval(
            obj, self._src(), None, began_at, now)
        self.assertEqual(began, began_at)
        self.assertEqual(ended, now + timedelta(minutes=30), '10 min pour 25 % → 30 min restantes')
        self.assertEqual((nature, source), (cal.NATURE_PREDICTED, 'measured'))

    def test_a_running_item_without_progress_is_not_given_a_fake_end(self):
        now = datetime(2026, 9, 28, 12, 0, tzinfo=PARIS)
        obj = self._obj(status='RUNNING', progress=0)
        _began, ended, nature, source, _executed = cal._interval(
            obj, self._src(), None, now - timedelta(hours=2), now)
        self.assertEqual((nature, source), (cal.NATURE_PREDICTED, 'declared'))
        self.assertEqual(ended, now, 'sans progression, la fin affichée est « maintenant »')


class OtherWorldsTest(TestCase):
    """Le Lab et le Studio entrent au journal ET au calendrier par leur propre `ready()`."""

    def test_lab_and_studio_are_sources_with_their_world_and_dates(self):
        from wama.common.services.journal import sources
        found = {s.app: s for s in sources()}
        # Le studio est du monde `transverse` (décision n°9, route §10.6) : « Studio » est le
        # libellé d'une app, pas un cinquième monde.
        for app, world in (('cam_analyzer', 'lab'), ('face_analyzer', 'lab'),
                           ('studio', 'transverse')):
            with self.subTest(app=app):
                self.assertIn(app, found)
                self.assertEqual(found[app].monde, world)
        self.assertEqual((found['cam_analyzer'].start_field, found['cam_analyzer'].end_field),
                         ('started_at', 'completed_at'))
        self.assertEqual(found['transcriber'].end_field, 'finished_at')

    def test_an_app_outside_the_catalog_keeps_its_declared_identity(self):
        from wama.common.app_registry import app_identity
        from wama.common.services.journal import app_queue_url
        identity = app_identity('cam_analyzer')
        self.assertEqual(('Cam Analyzer', '#ffc107'), (identity['label'], identity['color']))
        self.assertEqual(app_queue_url('cam_analyzer'), reverse('wama_lab:cam_analyzer:index'))

    def test_the_activity_page_renders_a_lab_session_with_a_uuid_key(self):
        # Mesuré le 2026-09-28 : une session Lab (clé UUID, hors `detail_registry`) faisait
        # lever `reverse('common:unified_preview')` — et TOUTE la page du journal tombait.
        from wama_lab.cam_analyzer.models import AnalysisSession
        user = User.objects.create_user('cal_lab', password='x')
        session = AnalysisSession.objects.create(user=user)
        self.client.force_login(user)
        for path in (reverse('common:journal'), reverse('common:journal') + '?app=cam_analyzer'):
            with self.subTest(path=path):
                response = self.client.get(path)
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, f'data-id="{session.pk}"')
        events = self.client.get(reverse('common:calendar_events'), {'maintenance': '0'}).json()
        self.assertIn(f'cam_analyzer:AnalysisSession:{session.pk}', {e['id'] for e in events})

    def test_a_registration_replayed_by_ready_is_not_duplicated(self):
        from wama.common.services.journal import enregistrer_source, sources
        from wama.studio.models import StudioRun
        before = len(sources())
        enregistrer_source('studio', StudioRun)
        self.assertEqual(len(sources()), before)


class BatchAndExpiryEventsTest(TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user('cal_batches', password='x')

    def test_a_batch_creation_is_an_event_but_a_batch_of_one_is_not(self):
        from wama.describer.models import BatchDescription
        grouped = BatchDescription.objects.create(user=self.user, total=3)
        single = BatchDescription.objects.create(user=self.user, total=1)
        when = datetime(2026, 9, 29, 9, 0, tzinfo=PARIS)
        BatchDescription.objects.filter(pk__in=[grouped.pk, single.pk]).update(created_at=when)
        keys = {e.key: e for e in cal.batch_events(self.user, *_week())}
        event = keys.get(f'describer:BatchDescription:{grouped.pk}')
        self.assertIsNotNone(event, 'le regroupement de trois éléments est une activité datée')
        self.assertEqual(event.start, when)
        self.assertNotIn(f'describer:BatchDescription:{single.pk}', keys)

    def test_an_expiry_is_placed_on_the_purge_run_that_deletes_it(self):
        from wama.accounts.models import UserProfile
        from wama.transcriber.models import Transcript
        profile, _ = UserProfile.objects.get_or_create(user=self.user)
        profile.media_retention_days = 10
        profile.save()
        item = Transcript.objects.create(user=self.user, audio='transcriber/x.wav')
        # Créé le 20/09 à 10:00 → expire le 30/09 à 10:00 → effacé au passage de 04:30 le 01/10, après
        # les quatre sauvegardes et leur relance à leur durée déclarée (01:30 + 50 + 5 + 60 + 20 + 45).
        Transcript.objects.filter(pk=item.pk).update(
            created_at=datetime(2026, 9, 20, 10, 0, tzinfo=PARIS))
        def seen(*now):
            with override_settings(WAMA_MAX_RETENTION_DAYS=0), mock.patch(
                    'django.utils.timezone.now', return_value=datetime(2026, *now, tzinfo=PARIS)):
                return cal.expiry_events(self.user, *_week())
        events = seen(9, 29, 12, 0)
        self.assertEqual(len(events), 1, [e.title for e in events])
        purge = events[0]
        self.assertEqual(purge.start.astimezone(PARIS), datetime(2026, 10, 1, 4, 30, tzinfo=PARIS))
        self.assertEqual(purge.nature, cal.NATURE_PREDICTED)
        self.assertIn(item.pk, purge.extra['itemIds'])
        # Still there once that run is over : it was put off (a backup missing, 2026-12-28), night after
        # night if need be. While it runs, it may still delete.
        for now, day in (((10, 1, 4, 31), 1), ((10, 1, 12, 0), 2), ((10, 3, 12, 0), 4)):
            with self.subTest(now=now):
                (late,) = seen(*now)
                self.assertEqual(datetime(2026, 10, day, 4, 30, tzinfo=PARIS), late.start.astimezone(PARIS))
                self.assertEqual([item.pk], late.extra['itemIds'])

    def test_no_retention_means_no_expiry(self):
        from wama.transcriber.models import Transcript
        Transcript.objects.create(user=self.user, audio='transcriber/y.wav')
        with override_settings(WAMA_MAX_RETENTION_DAYS=0):
            self.assertEqual(cal.expiry_events(self.user, *_week()), [])


class CalendarFilterBarTest(TestCase):
    """La page porte la barre de filtrage COMMUNE, en cible vivante, facettes déclarées."""

    def test_the_page_mounts_the_common_filter_bar_on_the_rendered_events(self):
        user = User.objects.create_user('cal_filter', password='x')
        self.client.force_login(user)
        html = self.client.get(reverse('common:calendar')).content.decode()
        self.assertIn('data-wama-filter-bar', html)
        self.assertIn('data-cible="#wama-calendar .fc-event"', html)
        self.assertIn('data-cible-vivante="1"', html)
        for facet in ('data-f-facette="app"', 'data-f-facette="nature"',
                      'data-f-facette="statut"'):
            self.assertIn(facet, html)
        self.assertIn('value="maintenance"', html)
