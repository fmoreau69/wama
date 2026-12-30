"""
Les mesures par TÂCHE (`common/catalog/measures.py`, le contrat) et l'ENTRÉE d'un modèle dans celles
déjà en place (`model_manager/services/model_evaluation.py`, la politique), `WAMA_QUALITE §10.13`.

Contrat gardé, sur des mesures synthétiques (aucun modèle chargé, aucun traitement lancé) :
  • un ensemble se DÉRIVE de ce qui est rangé — sa tâche est celle des modèles qu'il a mesurés ;
  • un lot du compte d'évaluation n'est une cible que s'il COMPARE déjà deux modèles de la tâche ;
  • un modèle installé de la même tâche, absent de l'ensemble, est une case MANQUANTE ; un modèle
    d'une autre tâche, ou qu'un banc nomme sous un autre protocole (facteur d'agrandissement), non ;
  • l'ENTRÉE rejoue le banc pour ce seul modèle, avec l'échantillon et le seuil d'origine, et pose
    dans un lot la configuration de référence, le select de modèle changé, puis la lance ;
  • la NUIT borne ce qu'elle met en file par l'échéance de sa campagne, et seule elle fait entrer
    un banc joué la nuit (le code, décision C8) ; un passage qui manque sa nuit reprend la suivante.
"""
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama.common.catalog import measures
from wama.common.models import ResultEvaluation
from wama.model_manager.models import AIModel
from wama.model_manager.services import model_evaluation as evaluation


def _model(key, task, **capabilities):
    return AIModel.objects.create(model_key=key, name=key, model_type='other',
                                  source=key.split(':')[0], is_downloaded=True, is_available=True,
                                  capabilities={'task': task, **capabilities})


class BenchEntryTest(TestCase):
    """Un banc rangé : sa tâche, ses cases manquantes, le rejeu pour un seul modèle."""

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.reference = os.path.join(folder, 'reference.json')
        with open(self.reference, 'w', encoding='utf-8') as f:
            f.write('{}')
        patcher = mock.patch('wama.model_manager.services.bench.benchmark_reference',
                             return_value=self.reference)
        patcher.start()
        self.addCleanup(patcher.stop)
        for key in ('test:up-a', 'test:up-b'):
            entry = _model(key, 'upscale', scale=4)
            ResultEvaluation.objects.create(
                app='model_manager', object_type='UpscaleBench', object_id=entry.pk,
                metric='lpips', model_key=key, value=0.2, direction='lower',
                protocol='bicubic_x4_v1', reference_name='upscale_test_v1',
                detail={'errors': 2.0, 'reference_length': 40, 'unit': 'image'})
        self.newcomer = _model('test:up-new', 'upscale', scale=4)
        self.other_scale = _model('test:up-x2', 'upscale', scale=2)
        self.other_task = _model('test:detector', 'detect')

    def _set(self):
        return next(s for s in measures.evaluation_sets() if s.benchmark == 'upscale_test_v1')

    def test_the_set_takes_the_task_of_the_models_it_measured(self):
        found = self._set()
        self.assertEqual(found.tasks, frozenset({'upscale'}))
        self.assertEqual(found.models, {'test:up-a', 'test:up-b'})
        self.assertEqual((found.protocol, found.limit), ('upscale', 40))
        self.assertTrue(found.replayable)

    def test_only_an_installed_model_of_the_same_task_and_protocol_is_missing(self):
        missing = {c['model'] for c in measures.missing_cells() if c['set'] == self._set().key}
        self.assertEqual(missing, {'test:up-new'})

    def test_entering_replays_the_bench_for_that_model_alone(self):
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            result = evaluation.enroll('test:up-new')
        delay.assert_called_once_with('upscale', 'upscale_test_v1', 'test:up-new', 40, None,
                                      entry=self._set().key)
        self.assertEqual([e['set'] for e in result['entered']], [self._set().key])

    def test_an_entry_already_queued_is_not_queued_again(self):
        """Revérification du 2026-12-19 : un passage de banc ne compte qu'une fois sa note rangée.
        Sans trace, la nuit, l'installation et le bouton le remettaient en file chacun."""
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            evaluation.enroll('test:up-new')
            again = evaluation.enroll('test:up-new')
            night = evaluation.catch_up()
            # Asked for by a person, it is still queued once…
            asked = evaluation.enroll('test:up-new', retry=True)
            self.assertEqual(delay.call_count, 1)
            # … but what FAILED runs again when they ask, never by itself before its delay (2026-12-28 :
            # six measures failed on a defect fixed the same day, and « Mesurer » refused them a week).
            evaluation.note_entry('test:up-new', self._set().key, 'shapes do not match')
            self.assertEqual([], evaluation.enroll('test:up-new')['entered'])
            self.assertEqual(1, len(evaluation.enroll('test:up-new', retry=True)['entered']))
        self.assertEqual(delay.call_count, 2)
        self.assertEqual(again['entered'], [])
        self.assertEqual(asked['entered'], [])
        self.assertTrue(again['skipped'][0]['pending'])
        self.assertEqual(night['entered'], 0)

    def test_a_failed_replay_is_said_by_the_night(self):
        from wama.common.nightly_scenarios import _run_measures_catch_up
        from wama.model_manager.tasks import replay_bench_task
        with mock.patch('wama.model_manager.services.bench.replay',
                        return_value=[{'model': 'test:up-new', 'error': 'shapes do not match'}]):
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=self._set().key)
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            ok, detail = _run_measures_catch_up(None)
        delay.assert_not_called()
        self.assertFalse(ok)
        self.assertIn('shapes do not match', detail)

    def test_what_the_machine_held_back_is_due_at_once_and_a_doubt_only_once(self):
        """Fabien, 2026-12-28 : « Pourquoi 7 jours avant la reprise ? Pourquoi ne pas les faire passer dès que
        le GPU est disponible ». The seven days are for a failure of the MODEL. An error that does not say
        whose fault it is (worker gone, memory exhausted) is taken again once ; fallen again, it waits."""
        from datetime import timedelta

        from django.utils import timezone

        from wama.common.backends.manager import ModelNotServed, backend_instance_for_key
        from wama.common.utils.network_retry import LOCAL_TIMEOUT_TEXT
        from wama.common.services.process_supervision import CARD_HELD_TEXT
        key, model = self._set().key, 'test:up-new'
        with self.assertRaises(ModelNotServed) as unserved:     # the text a run really gets
            backend_instance_for_key('test:nothing-serves-it')

        def due():
            cell = next(c for c in measures.missing_cells([model]) if c['set'] == key)
            units = {u.id: u.since for u in evaluation.queued_work()}
            self.assertEqual(not cell['pending'], evaluation.work_id(model, key) in units)
            if units:
                self.assertLessEqual(max(units.values()), timezone.localdate())
            return not cell['pending']
        for error, expected in ((CARD_HELD_TEXT, [True, True]), ('HTTP 503', [True, True]),
                                ('shapes do not match', [False, False]),
                                ('CUDA out of memory', [True, False]), (LOCAL_TIMEOUT_TEXT, [True, False]),
                                (str(unserved.exception), [True, False]),
                                ('« x » : aucun backend résolu depuis le catalogue.', [True, False]),
                                ('Aucun backend de transcription ne sait appeler « x ».', [True, False]),
                                ("Traitement interrompu (worker arrêté)", [True, False])):
            with self.subTest(error), mock.patch('wama.model_manager.tasks.replay_bench_task.delay'):
                evaluation.forget_entry(model, key)
                seen = []
                for _ in expected:
                    evaluation.enroll(model)
                    self.assertFalse(due(), 'queued : not twice')
                    evaluation.note_entry(model, key, error)
                    seen.append(due())
                self.assertEqual(expected, seen)
        evaluation.note_entry(model, key, seconds=5)
        evaluation.note_entry(model, key, 'CUDA out of memory')
        self.assertTrue(due(), 'a finished passage clears the doubt')
        # Due since the night it was held back : the planner serves the oldest first.
        row = AIModel.objects.get(model_key=model)
        at = timezone.now() - timedelta(days=3)
        row.extra_info[evaluation.ENTRIES_KEY][key]['at'] = at.isoformat()
        AIModel.objects.filter(pk=row.pk).update(extra_info=row.extra_info,
                                                 created_at=timezone.now() - timedelta(days=30))
        unit = next(u for u in evaluation.queued_work() if u.id == evaluation.work_id(model, key))
        self.assertEqual(timezone.localdate(at), unit.since)

    def test_what_the_machine_held_back_does_not_wait_for_the_night(self):
        """2026-12-28 : after the fix, 21 measures were due and none left before the night. Only what the machine
        held back, and not at once : a card still busy would take the same entry again at every beat."""
        from datetime import timedelta

        from django.utils import timezone

        from wama.common.services.process_supervision import CARD_HELD_TEXT
        key, model = self._set().key, 'test:up-new'
        soon, later = (timezone.now() + timedelta(minutes=evaluation.HELD_RETRY_MIN + gap) for gap in (-5, 5))
        for error, now, resumed in ((None, later, []), (CARD_HELD_TEXT, soon, []), ('shapes do not match', later, []),
                                    (CARD_HELD_TEXT, later, [evaluation.work_id(model, key)])):
            with self.subTest(error=error, now=now), \
                    mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
                if error:
                    evaluation.note_entry(model, key, error)
                self.assertEqual({'entered': resumed, 'errors': []}, evaluation.resume_held(now))
                self.assertEqual(len(resumed), delay.call_count)
                self.assertEqual([], evaluation.resume_held(now)['entered'], 'queued : not twice')
        # An old failure of the MODEL is due again, at its place in the night.
        evaluation.note_entry(model, key, 'shapes do not match')
        row = AIModel.objects.get(model_key=model)
        row.extra_info[evaluation.ENTRIES_KEY][key]['at'] = (
            timezone.now() - timedelta(days=evaluation.ENTRY_RETRY_DAYS + 1)).isoformat()
        AIModel.objects.filter(pk=row.pk).update(extra_info=row.extra_info)
        self.assertIn(evaluation.work_id(model, key), {u.id for u in evaluation.queued_work()})
        self.assertEqual([], evaluation.resume_held(later)['entered'])

    def test_a_replay_waits_for_the_card_before_it_measures(self):
        from wama.model_manager.tasks import replay_bench_task
        with mock.patch('wama.common.utils.task_skeleton.wait_for_the_card',
                        side_effect=ConnectionError('sent again')) as place, \
                mock.patch('wama.model_manager.services.bench.replay') as replay:
            with self.assertRaises(ConnectionError):
                replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=self._set().key)
        self.assertEqual('test:up-new', place.call_args.args[1])
        replay.assert_not_called()

    def test_the_nightly_catch_up_stops_at_its_budget_and_says_what_is_left(self):
        _model('test:up-new2', 'upscale', scale=4)
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            result = evaluation.catch_up(budget=1)
        self.assertEqual(delay.call_count, 1)
        self.assertEqual((result['entered'], result['left'], result['errors']), (1, 1, []))

    def test_a_night_bench_waits_for_the_night_and_gets_its_deadline(self):
        """Décision C8 of Fabien (2026-12-21 : « file de nuit ») : a bench the night alone replays
        (`bench.NIGHT_REPLAY`, the code) is left by the install and the button, which say so ; the
        campaign's catch-up enters it with its DEADLINE, passed from the run to the scenario."""
        from datetime import datetime, timedelta, timezone

        from wama.common.nightly_scenarios import _run_measures_catch_up
        from wama.model_manager.services import bench
        until = datetime.now(timezone.utc) + timedelta(hours=2)
        with mock.patch.dict(bench.NIGHT_REPLAY, {'upscale': 'joué la nuit'}), \
                mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            by_day = evaluation.enroll('test:up-new')
            delay.assert_not_called()
            ok, _detail = _run_measures_catch_up({'user': None, 'deadline': until})
        self.assertEqual([(True, 'joué la nuit')],
                         [(s['at_night'], s['reason']) for s in by_day['skipped']])
        self.assertTrue(ok)
        self.assertEqual(until.isoformat(), delay.call_args.kwargs['deadline'])

    def test_the_night_benches_enter_last_and_an_entry_is_traced_before_it_is_sent(self):
        """Revérification of 2026-12-21: a night bench holds the GPU worker up to the deadline — the
        catch-up enters it AFTER every other set, or the short replays queued behind it would leave
        too late, night after night. And the entry is traced BEFORE the send: a replay that ends at
        once forgets it (`forget_entry`), a trace written after would have covered that."""
        from dataclasses import replace
        from datetime import timedelta

        from django.utils import timezone
        day = self._set()
        night = replace(day, key='night_set', night_only='joué la nuit')
        cells = [{'model': 'test:up-new', 'replayable': True, 'pending': False, 'failed': '',
                  'label': s.label, 'set': s.key, 'no_engine': ''} for s in (night, day)]
        seen = []
        with mock.patch.object(evaluation, 'evaluation_sets', return_value=[night, day]), \
                mock.patch.object(evaluation, 'missing_cells', return_value=cells), \
                mock.patch.object(evaluation, 'enroll', side_effect=lambda k, **kw: seen.append(
                    [s.key for s in kw['sets']]) or {'entered': [{}]}):
            evaluation.catch_up(budget=5, deadline=timezone.now() + timedelta(hours=2))
        self.assertEqual([[day.key], ['night_set']], seen)
        key = day.key
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay',
                        side_effect=lambda *a, **kw: evaluation.forget_entry('test:up-new', key)):
            evaluation.enroll('test:up-new')
        self.assertIsNone(evaluation.recent_entry(AIModel.objects.get(model_key='test:up-new'), self._set()))

    def test_a_replay_that_misses_its_night_is_resumed_the_next_one(self):
        """Gone after the deadline, or stopped before it with tasks left (`unfinished`) : the entry is
        forgotten, so the next night's catch-up enters it again — not seven days later."""
        from datetime import datetime, timedelta, timezone

        from wama.model_manager.tasks import replay_bench_task
        key = self._set().key
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay'):
            evaluation.enroll('test:up-new')
        with mock.patch('wama.model_manager.services.bench.replay') as replay:
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=key, deadline=past)
        replay.assert_not_called()
        self.assertIsNone(evaluation.recent_entry(AIModel.objects.get(model_key='test:up-new'), self._set()))
        # The card could not make the place all night : said, and due again at once.
        with mock.patch('wama.common.utils.task_skeleton.card_refusal',
                        return_value="le reste est tenu par ce qu'une libération ne rend pas"):
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=key, deadline=past)
        model = AIModel.objects.get(model_key='test:up-new')
        self.assertIn('tenu par', evaluation.entry_of(model, self._set())['error'])
        self.assertIsNone(evaluation.recent_entry(model, self._set()))
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay'):
            evaluation.enroll('test:up-new')
        future = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with mock.patch('wama.model_manager.services.bench.replay',
                        return_value=[{'model': 'test:up-new', 'error': None, 'unfinished': 3}]):
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=key, deadline=future)
        self.assertIsNone(evaluation.recent_entry(AIModel.objects.get(model_key='test:up-new'), self._set()))
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            self.assertEqual(1, evaluation.catch_up()['entered'])
        delay.assert_called_once()

    def test_each_due_entry_is_declared_to_the_planner_with_its_measured_duration(self):
        """Fabien, 2026-12-22: « la plage de temps des tests d'évaluation doit être gérée
        automatiquement par le gestionnaire de l'ensemble des tests ». A finished replay traces its
        duration, the set reads it, and each due entry declares it to the night planner
        (`queued_work`) — with the night it is due since; nothing measured yet, no duration (the
        planner gives it the median of the others)."""
        import time

        from django.utils import timezone

        from wama.model_manager.tasks import replay_bench_task
        key = self._set().key
        _model('test:up-new2', 'upscale', scale=4)
        units = {u.id: u for u in evaluation.queued_work()}
        unit = units[evaluation.work_id('test:up-new', key)]
        self.assertIsNone(unit.minutes)
        self.assertEqual(timezone.localdate(), unit.since)
        self.assertFalse(unit.resumable)
        with mock.patch('wama.model_manager.services.bench.replay',
                        side_effect=lambda *a, **kw: time.sleep(0.15) or [
                            {'model': 'test:up-new', 'error': None}]):
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=key)
        self.assertGreater(evaluation.recent_entry(AIModel.objects.get(model_key='test:up-new'),
                                                 self._set())['seconds'], 0)
        evaluation.note_entry('test:up-new', key, seconds=600)
        self.assertEqual(600.0, self._set().entry_seconds)
        units = {u.id: u for u in evaluation.queued_work()}
        # Posée, l'entrée n'est plus due ; l'autre modèle déclare la durée mesurée.
        self.assertNotIn(evaluation.work_id('test:up-new', key), units)
        self.assertEqual(10.0, units[evaluation.work_id('test:up-new2', key)].minutes)
        # Ended over several nights, an entry is worth its whole computation, not its last night.
        with mock.patch('wama.model_manager.services.bench.replay', return_value=[
                {'model': 'test:up-new', 'error': None, 'resumed': 9, 'inference_s': 7200.0}]):
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=key)
        self.assertEqual(7200.0, self._set().entry_seconds)

    def test_a_replay_that_found_the_card_full_starts_again_once_with_the_room_it_missed(self):
        from wama.common.utils import task_skeleton as skeleton
        from wama.model_manager.tasks import replay_bench_task
        key, asked = self._set().key, []
        full = [{'model': 'test:up-new', 'error': 'CUDA out of memory. Tried to allocate 12.50 GiB.'}]
        kwargs = {'entry': key}
        with mock.patch('wama.model_manager.services.bench.replay', return_value=full), \
                mock.patch.object(skeleton, 'wait_for_the_card',
                                  side_effect=lambda task, model, room: asked.append(room)):
            # Eager : Celery replays the retry itself, with its arguments. It had already waited five times.
            replay_bench_task.apply(args=('upscale', 'upscale_test_v1', 'test:up-new'), kwargs=kwargs, retries=5)
        self.assertEqual([0.0, 12.5], asked)
        self.assertIn('out of memory', evaluation.entry_of(
            AIModel.objects.get(model_key='test:up-new'), self._set())['error'])

    def test_a_replay_that_gave_its_turn_goes_back_to_the_queue_and_resumes(self):
        """2026-12-29 : stopped between two items because a person waits, it is neither finished, nor failed,
        nor left to the night : sent again behind them, its entry kept."""
        from wama.common.utils import task_skeleton as skeleton
        from wama.model_manager.tasks import replay_bench_task
        key, played = self._set().key, []

        def replay(*_a, deadline=None, **_kw):
            played.append(deadline)
            if len(played) == 1:
                deadline.given = 'queue'
                return [{'model': 'test:up-new', 'error': None, 'unfinished': 3}]
            return [{'model': 'test:up-new', 'error': None, 'inference_s': 40.0}]
        with mock.patch('wama.model_manager.services.bench.replay', side_effect=replay), \
                mock.patch.object(evaluation, 'forget_entry') as forgotten, \
                mock.patch.object(skeleton, 'wait_for_the_card'):
            replay_bench_task.apply(args=('upscale', 'upscale_test_v1', 'test:up-new'), kwargs={'entry': key})
        self.assertEqual(2, len(played))
        forgotten.assert_not_called()
        self.assertEqual('', evaluation.entry_of(
            AIModel.objects.get(model_key='test:up-new'), self._set()).get('error') or '')

    def test_a_measure_says_its_model_and_its_measured_duration_in_the_queue(self):
        """2026-12-28 : fourteen measures waited in the GPU queue as « Tâche système », five minutes
        each. The app DECLARES how its task shows ; the queue reads the arguments of the message."""
        import base64
        import json
        from datetime import timedelta
        from types import SimpleNamespace

        from django.core.cache import cache
        from django.utils import timezone

        from wama.common.services import global_queue
        key = self._set().key
        evaluation.note_entry('test:up-a', key, seconds=5400)
        cache.clear()
        call = [['upscale', 'upscale_test_v1', 'test:up-new', 40, None], {'entry': key}, {}]
        message = {'headers': {'id': 't1', 'task': 'model_manager.replay_bench'},
                   'body': base64.b64encode(json.dumps(call).encode()).decode()}
        client = SimpleNamespace(
            lrange=lambda name, *_: [json.dumps(message)] if name == 'gpu' else [],
            hgetall=lambda _name: {'tag': json.dumps([message, '', 'gpu'])}, zrange=lambda *_a, **_k: [])
        rows = {'queued': global_queue.broker_messages('gpu', client=client)}
        waiting, = global_queue.snapshot(running=[], held=[], **rows)
        self.assertEqual(('Mesure de test:up-new : Agrandissement (upscale_test_v1)', 5400.0, 'measured'),
                         (waiting.title, (waiting.expected_end - waiting.expected_start).total_seconds(),
                          waiting.duration_source))
        running, = global_queue.snapshot(running=[], queued=[],
                                         held=global_queue.held_messages('gpu', client=client))
        self.assertEqual(('running', waiting.title), (running.state, running.title))
        # A bench that stops at its deadline does not make what waits behind wait for its whole duration ;
        # one that goes to its end does.
        from wama.model_manager.services import bench
        now, whole = timezone.now(), timedelta(seconds=5400)
        stop = {**rows['queued'][0], 'kwargs': {'entry': key, 'deadline': (now + timedelta(minutes=10)).isoformat()}}
        for stopping, ends in (((), whole), (('upscale',), timedelta(minutes=10))):
            with mock.patch.object(bench, 'STOPS_AT_DEADLINE', stopping):
                measure, behind = global_queue.snapshot(now=now, running=[], held=[], queued=[
                    stop, {'task_id': 'next', 'task_name': 'unknown.task'}])
            self.assertEqual((ends, ends), (measure.expected_end - now, behind.expected_start - now), stopping)
        self.assertIn(' : correction de code (', evaluation.bench_queue_entry('code-fix', 'b', 'test:up-a')[0])
        with mock.patch.object(global_queue, '_system_task', wraps=global_queue._system_task) as described:
            global_queue.snapshot(running=[], held=[], **rows)
        self.assertEqual(1, described.call_count, 'described once a reading')
        # Unreadable arguments, or a task nobody declares : the queue still answers.
        for task, title in (('model_manager.assess_proposed', 'Évaluation de modèles'),
                            ('unknown.task', 'Tâche système'),
                            ('model_manager.replay_bench', 'Tâche système')):
            entry, = global_queue.snapshot(running=[], held=[], queued=[{'task_id': 't', 'task_name': task}])
            self.assertEqual((title, 'declared'), (entry.title, entry.duration_source))

    def test_a_planned_night_posts_only_the_entries_its_plan_placed(self):
        """The campaign hands the scenario the entries the plan placed (`ctx['work']`): those alone
        are posted, in the plan's order; the others are left to the next nights, and said."""
        from datetime import timedelta

        from django.utils import timezone

        from wama.common.nightly_scenarios import _run_measures_catch_up
        _model('test:up-new2', 'upscale', scale=4)
        placed = evaluation.work_id('test:up-new2', self._set().key)
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            ok, detail = _run_measures_catch_up({'user': None, 'work': [placed],
                                                 'deadline': timezone.now() + timedelta(hours=2)})
        self.assertTrue(ok)
        self.assertEqual(1, delay.call_count)
        self.assertEqual('test:up-new2', delay.call_args.args[2])
        self.assertIn('1 laissée(s) aux nuits suivantes', detail)

    def test_a_night_bench_entry_resumes_from_one_night_to_the_next(self):
        """Decision C8: a bench that knows how to stop (`bench.STOPS_AT_DEADLINE`) does so before the
        deadline and resumes the next night — its entry is declared RESUMABLE, so the planner gives it
        what is left. Going LAST is another fact, the one of a bench played at night only."""
        from dataclasses import replace

        from wama.model_manager.services import bench
        with mock.patch.object(bench, 'STOPS_AT_DEADLINE', ('upscale',)):
            units = {u.id: u for u in evaluation.queued_work()}
        unit = units[evaluation.work_id('test:up-new', self._set().key)]
        self.assertEqual((True, False), (unit.resumable, unit.last), 'it stops ; it does not go last')
        night = replace(self._set(), night_only='joué la nuit')
        with mock.patch.object(evaluation, 'evaluation_sets', return_value=[night]):
            self.assertTrue(evaluation.queued_work()[0].last)

    def test_an_installed_model_enters_the_measures_at_once(self):
        """Decision of Fabien, 2026-12-19 (n° 4), restated on 2026-12-21: the install is one of the
        three triggers — the installed model ENTERS the measures of its task at once, not at night;
        only what is still missing afterwards is left to the night's catch-up."""
        from types import SimpleNamespace

        from wama.model_manager.services import model_installer as installer
        with mock.patch.object(installer, 'register_after_install',
                               return_value=SimpleNamespace(added_keys=['test:up-new'])), \
                mock.patch('wama.model_manager.services.provenance.record_after_install',
                           return_value={}), \
                mock.patch.object(installer, 'queue_benchmarks'), \
                mock.patch.object(installer, 'integration_steps', return_value=[]), \
                mock.patch('wama.model_manager.tasks.enroll_models_task.delay') as at_once:
            res = installer.record_provenance({'kind': 'hf', 'ref': 'Org/Up'}, {})
        self.assertEqual(res['measures_queued'], ['test:up-new'])
        at_once.assert_called_once_with(['test:up-new'])

    def test_the_measure_button_previews_then_queues_the_entry(self):
        from django.urls import reverse
        self.client.force_login(get_user_model().objects.create_superuser('measure_admin', password='x'))
        url = reverse('model_manager:api_model_measure')
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as replay, \
                mock.patch('wama.model_manager.tasks.enroll_models_task.delay') as queued:
            preview = self.client.post(url, {'model_id': 'test:up-new', 'dry_run': True},
                                       content_type='application/json').json()
            replay.assert_not_called()
            sent = self.client.post(url, {'model_id': 'test:up-new'},
                                    content_type='application/json').json()
        self.assertEqual([e['set'] for e in preview['entered']], [self._set().key])
        self.assertTrue(sent['queued'])
        queued.assert_called_once_with(['test:up-new'], retry=True)

    def test_a_model_measured_at_another_provider_enters_on_explicit_choice_only(self):
        """2026-12-27 (Fabien : « un refus automatique, mais la possibilité de le faire par décision et
        choix explicite ») : the same remote model (one declared repository) is not measured twice."""
        from io import StringIO

        from django.core.management import call_command

        from wama.model_manager.models import EXECUTION_CLOUD
        AIModel.objects.filter(model_key__in=('test:up-a', 'test:up-new')).update(
            execution=EXECUTION_CLOUD, platform_ref='huggingface:org/up')
        self.assertEqual([], [c for c in measures.missing_cells(['test:up-new'])
                              if c['set'] == self._set().key])
        out = StringIO()
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            result = evaluation.enroll('test:up-new')
            call_command('measure_models', enroll=['test:up-new'], stdout=out)
            delay.assert_not_called()
            call_command('measure_models', enroll=['test:up-new'], remeasure=True, stdout=out)
        self.assertEqual(('test:up-a', []), (result['skipped'][0]['measured_on'], result['entered']))
        self.assertIn('--remeasure', result['skipped'][0]['reason'])
        delay.assert_called_once_with('upscale', 'upscale_test_v1', 'test:up-new', 40, None,
                                      entry=self._set().key, remeasure=True)
        # The replay carries the choice to the bench.
        from wama.model_manager.tasks import replay_bench_task
        with mock.patch('wama.model_manager.services.bench.run_bench', return_value=[]) as run:
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', remeasure=True)
        self.assertTrue(run.call_args.kwargs['remeasure'])
        # Two twins entered together : the second is refused at its turn, which is not a failure.
        said = [{'model': 'test:up-new', 'error': 'déjà mesuré', 'measured_on': 'test:up-a'}]
        with mock.patch('wama.model_manager.services.bench.replay', return_value=said):
            replay_bench_task('upscale', 'upscale_test_v1', 'test:up-new', entry=self._set().key)
        self.assertIsNone(evaluation.recent_entry(AIModel.objects.get(model_key='test:up-new'), self._set()))

    def test_a_card_that_measured_nothing_does_not_stand_for_a_note(self):
        """A lot counts the models of its queued and running cards too (`EvaluationSet.models`, so as not to
        post them twice) : none of them is a note another provider could read."""
        import dataclasses

        from wama.model_manager.models import EXECUTION_CLOUD
        AIModel.objects.filter(model_key__in=('test:up-a', 'test:up-new')).update(
            execution=EXECUTION_CLOUD, platform_ref='huggingface:org/up')
        for measured, missing in ((frozenset({'test:up-b'}), 1), (None, 0)):
            one = dataclasses.replace(self._set(), measured=measured)
            self.assertEqual(missing, len(measures.missing_cells(['test:up-new'], sets=[one])), measured)
            self.assertEqual(missing, len(evaluation.enroll('test:up-new', dry_run=True, sets=[one])['entered']))

    def test_a_model_already_measured_does_not_enter_again(self):
        with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
            result = evaluation.enroll('test:up-a')
        delay.assert_not_called()
        self.assertEqual(result['entered'], [])

    def test_a_reference_that_is_not_a_named_bench_is_said_not_replayable(self):
        with mock.patch('wama.model_manager.services.bench.benchmark_reference',
                        return_value=self.reference + '.absent'):
            found = self._set()
            with mock.patch('wama.model_manager.tasks.replay_bench_task.delay') as delay:
                result = evaluation.enroll('test:up-new')
        self.assertFalse(found.replayable)
        delay.assert_not_called()
        self.assertEqual(len(result['skipped']), 1)

    def test_a_lost_reference_still_asks_only_the_detectors_of_its_class(self):
        """2026-12-27 : the plates bench, whose reference is gone, called 16 detectors missing, faces included."""
        for key in ('test:plate-a', 'test:plate-b'):
            entry = _model(key, 'detect', classes=['license_plate'])
            ResultEvaluation.objects.create(
                app='model_manager', object_type='DetectionBench', object_id=entry.pk,
                metric='miss_license_plate', model_key=key, value=0.5, direction='lower',
                protocol='containment_v1', reference_name='lost.json',
                detail={'errors': 1, 'reference_length': 2})
        _model('test:plate-new', 'detect', classes=['license_plate'])
        _model('test:face', 'detect', classes=['face'])
        with mock.patch('wama.model_manager.services.bench.benchmark_reference',
                        return_value=self.reference + '.absent'):
            missing = {c['model'] for c in measures.missing_cells() if 'lost.json' in c['set']}
        self.assertEqual({'test:plate-new'}, missing)


class SecondaryTaskEntryTest(TestCase):
    """2026-12-24 (Fabien : « commence par […] l'entrée aux mesures ») : un modèle entre dans une
    mesure par TOUTE tâche qu'il exerce (`entry_task`), principale ou secondaire — un modèle de
    conversation qui traduit entre dans le banc de traduction, sous la tâche que le PROTOCOLE mesure
    (« génération de texte » n'en est pas une du banc de traduction, même après qu'un modèle de
    conversation y a été mesuré). Le banc lancé sans modèle nommé garde ses candidats de tâche
    principale (`bench.CANDIDATES`)."""

    def setUp(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder, True)
        self.reference = os.path.join(folder, 'reference.json')
        with open(self.reference, 'w', encoding='utf-8') as f:
            f.write('{}')
        patcher = mock.patch('wama.model_manager.services.bench.benchmark_reference',
                             return_value=self.reference)
        patcher.start()
        self.addCleanup(patcher.stop)
        measured = [_model('test:mt', 'translation'),
                    _model('test:chat-measured', 'text-generation',
                           tasks=['text-generation', 'translation'])]
        for entry in measured:
            ResultEvaluation.objects.create(
                app='model_manager', object_type='TranslationBench', object_id=entry.pk,
                metric='translation_chrf_gap', model_key=entry.model_key, value=40.0,
                direction='lower', protocol='sentence_chrf_v1', reference_name='translation_test_v1',
                detail={'sentences': 20})
        self.translating_chat = _model('test:chat', 'text-generation',
                                       tasks=['text-generation', 'translation'])
        self.plain_chat = _model('test:chat-plain', 'text-generation')

    def _set(self):
        return next(s for s in measures.evaluation_sets() if s.benchmark == 'translation_test_v1')

    def test_the_set_takes_the_task_its_protocol_measures(self):
        self.assertEqual(frozenset({'translation'}), self._set().tasks)

    def test_a_model_that_translates_in_secondary_is_missing_and_a_plain_chat_is_not(self):
        cells = [c for c in measures.missing_cells() if c['set'] == self._set().key]
        self.assertEqual([('test:chat', 'translation')], [(c['model'], c['task']) for c in cells])

    def test_coverage_files_a_secondary_entry_under_the_task_it_entered(self):
        row = measures.coverage()['translation']
        self.assertEqual(['test:chat-measured', 'test:mt'], row['measured'])
        self.assertEqual(['test:chat'], row['missing'])
        self.assertNotIn('test:chat-measured', (measures.coverage().get('text-generation') or {})
                         .get('measured', []))

    def test_the_bench_run_without_named_models_keeps_its_primary_candidates(self):
        from wama.model_manager.services import bench
        self.assertEqual(['test:mt'], sorted(m.model_key for m in bench.CANDIDATES['translation']('')))
        self.assertIn('test:chat', {m.model_key for m in bench.ENTRY_CANDIDATES['translation']('')})


class LotEntryTest(TestCase):
    """Un lot du compte d'évaluation : cible s'il compare, entrée par la configuration de référence.

    Revérification du 2026-12-19 : le contrat se joue sur CHAQUE surface évaluable déclarée
    (`result_evaluation.evaluable_surfaces`), son lot et sa liaison lus de la déclaration de ses
    éléments (`batch_views.element_declaration`) — aucune app nommée ici."""

    def setUp(self):
        from wama.common.services.result_evaluation import evaluable_surfaces
        from wama.common.utils.batch_common import attach_to_batch
        from wama.common.utils.batch_views import element_declaration
        from wama.common.utils.preview_registry import PreviewRegistry

        self.user = get_user_model().objects.create_user(measures.EVALUATION_USERNAME)
        self.cases = []
        for surface in evaluable_surfaces():
            element_model = PreviewRegistry.get_model(surface)
            declaration = element_declaration(element_model) if element_model else None
            fields = [f for f in measures._model_fields(surface)
                      if (f.get('options_query') or {}).get('task')]
            if declaration is None or not fields:
                continue
            field = fields[0]['name']
            task = str(fields[0]['options_query']['task']).split(',')[0].strip()
            keys = [f'test:{surface}-a', f'test:{surface}-b']
            for key in keys:
                _model(key, task)
            newcomer = _model(f'test:{surface}-new', task)
            lot = declaration['batch_model'].objects.create(user=self.user, total=0)
            cards = []
            for row, key in enumerate(keys):
                values = {field: key}
                if any(f.name == 'status' for f in element_model._meta.fields):
                    values['status'] = 'SUCCESS'
                card = element_model.objects.create(user=self.user, **values)
                attach_to_batch(card, lot, row, **declaration['link'])
                ResultEvaluation.objects.create(
                    user=self.user, app=surface, object_type=element_model.__name__,
                    object_id=card.pk, metric='wer', model_key=key, value=0.3, direction='lower',
                    protocol='text_v2', reference_name='meeting',
                    detail={'errors': 3, 'reference_length': 10})
                cards.append(card)
            self.cases.append({'surface': surface, 'model': element_model, 'field': field,
                               'task': task, 'lot': lot, 'cards': cards, 'keys': keys,
                               'newcomer': newcomer.model_key})
        self.assertTrue(self.cases, 'no evaluable surface declares a model select')

    def _set_of(self, case):
        return [s for s in measures.evaluation_sets()
                if s.runner == measures.LOTS and s.surface == case['surface']]

    def test_a_lot_comparing_two_models_is_a_target(self):
        for case in self.cases:
            with self.subTest(surface=case['surface']):
                found = self._set_of(case)
                self.assertEqual([s.batch_id for s in found], [case['lot'].pk])
                self.assertEqual(found[0].tasks, frozenset({case['task']}))
                self.assertIn(found[0].reference_card, {c.pk for c in case['cards']})
                # The measured duration of an entry: the median of its cards' real durations.
                self.assertIsNone(found[0].entry_seconds)
                for card, seconds in zip(case['cards'], (30, 50)):
                    case['model'].objects.filter(pk=card.pk).update(processing_seconds=seconds)
                self.assertEqual(40.0, self._set_of(case)[0].entry_seconds)
                # A failed copy keeps its source's duration: only succeeded cards count.
                if any(f.name == 'status' for f in case['model']._meta.fields):
                    case['model'].objects.filter(pk=case['cards'][1].pk).update(status='FAILURE')
                    self.assertEqual(30.0, self._set_of(case)[0].entry_seconds)

    def test_reading_the_sets_does_not_cost_a_query_per_card(self):
        """The page of the registry reads them at each display (2026-12-30: 1 321 queries for 537 cards)."""
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from wama.common.utils.batch_common import attach_to_batch
        from wama.common.utils.batch_views import element_declaration

        def cost():
            with CaptureQueriesContext(connection, ) as seen:
                measures._lot_sets()
            return len(seen)
        before = cost()
        for case in self.cases:
            for row in range(2, 8):
                card = case['model'].objects.create(user=self.user, **{case['field']: case['keys'][0]})
                case['model'].objects.filter(pk=card.pk).update(
                    **{f.name: 'SUCCESS' for f in case['model']._meta.fields if f.name == 'status'})
                attach_to_batch(card, case['lot'], row, **element_declaration(case['model'])['link'])
                ResultEvaluation.objects.create(
                    user=self.user, app=case['surface'], object_type=case['model'].__name__, object_id=card.pk,
                    metric='wer', model_key=case['keys'][0], value=0.3, direction='lower', protocol='text_v2',
                    reference_name='meeting', detail={'errors': 3, 'reference_length': 10})
        self.assertEqual(before, cost())

    def test_a_lot_of_a_single_model_is_not_a_target(self):
        for case in self.cases:
            with self.subTest(surface=case['surface']):
                ResultEvaluation.objects.filter(model_key=case['keys'][1]).delete()
                self.assertEqual(self._set_of(case), [])

    def test_one_model_served_twice_is_no_comparison_and_its_local_twin_misses_nothing(self):
        """2026-12-27, fresh reader : a lot counted keys, not models ; and a local version that is the noted
        model itself (Fabien : « distant ou local ») entered the measures on its own."""
        from wama.model_manager.models import EXECUTION_CLOUD, AIModel
        case = self.cases[0]
        sets = self._set_of(case)
        self.assertIn(case['newcomer'], {c['model'] for c in measures.missing_cells([case['newcomer']], sets=sets)})
        AIModel.objects.filter(model_key__in=[*case['keys'], case['newcomer']]).update(
            platform_ref='huggingface:org/same')
        AIModel.objects.filter(model_key__in=case['keys']).update(execution=EXECUTION_CLOUD)
        self.assertEqual([], measures.missing_cells([case['newcomer']], sets=sets))
        self.assertEqual([], self._set_of(case))

    def test_entering_duplicates_the_reference_card_sets_the_model_and_starts_it(self):
        from wama import tool_api
        for case in self.cases:
            surface = case['surface']
            with self.subTest(surface=surface):
                reference = self._set_of(case)[0].reference_card
                with mock.patch.object(tool_api, 'duplicate_item',
                                       return_value={'duplicated': True, 'new_id': reference}) as copy, \
                        mock.patch.object(tool_api, 'update_item_settings',
                                          return_value={'updated': [case['field']]}) as settings, \
                        mock.patch.object(tool_api, f'start_{surface}', create=True,
                                          return_value={'started': True}) as start:
                    result = evaluation.enroll(case['newcomer'],
                                             sets=self._set_of(case))
                copy.assert_called_once_with(self.user, surface, reference)
                settings.assert_called_once_with(self.user, surface, reference,
                                                 {case['field']: case['newcomer']})
                start.assert_called_once_with(self.user, reference)
                self.assertEqual(len(result['entered']), 1)

    def test_a_model_already_posted_in_the_lot_is_not_posted_twice(self):
        for case in self.cases:
            with self.subTest(surface=case['surface']):
                case['model'].objects.filter(pk=case['cards'][0].pk).update(
                    **{case['field']: case['newcomer']})
                self.assertIn(case['newcomer'], self._set_of(case)[0].models)

    def _stopped(self, case, status='FAILURE'):
        """One more card of the lot, for the newcomer, that measured nothing."""
        from wama.common.utils.batch_common import attach_to_batch
        from wama.common.utils.batch_views import element_declaration
        card = case['model'].objects.create(user=self.user, status=status)
        case['model'].objects.filter(pk=card.pk).update(**{case['field']: case['newcomer']})
        attach_to_batch(card, case['lot'], 9, **element_declaration(case['model'])['link'])
        return card

    def _cells(self, case):
        return measures.missing_cells([case['newcomer']], sets=self._set_of(case))

    def test_a_failed_card_is_said_then_started_again_never_doubled(self):
        """2026-12-27, measured : 20 failed cards of the evaluation account held the place of their model,
        which nothing measured nor said any more."""
        from datetime import timedelta

        from django.utils import timezone

        from wama import tool_api
        from wama.common.models import RunOutcome
        from wama.common.utils.app_modes import surface_app
        for case in self.cases:
            surface = case['surface']
            with self.subTest(surface=surface):
                card = self._stopped(case)
                fact = RunOutcome.objects.create(
                    app=surface_app(surface), object_type=case['model'].__name__, object_id=card.pk,
                    user=self.user, signal='echec', detail={'erreur': 'shapes do not match'})
                (cell,) = self._cells(case)
                self.assertEqual((True, 'shapes do not match'), (cell['pending'], cell['failed']))
                RunOutcome.objects.filter(pk=fact.pk).update(
                    occurred_at=timezone.now() - timedelta(days=evaluation.ENTRY_RETRY_DAYS + 1))
                (cell,) = self._cells(case)
                self.assertFalse(cell['pending'])
                with mock.patch.object(tool_api, 'duplicate_item') as copy, \
                        mock.patch.object(tool_api, f'start_{surface}', create=True,
                                          return_value={'started': True}) as start:
                    evaluation.enroll(case['newcomer'], sets=self._set_of(case))
                copy.assert_not_called()
                start.assert_called_once_with(self.user, card.pk)
                # Started again and fallen without a word (killed worker) : not again tomorrow.
                (cell,) = self._cells(case)
                self.assertEqual((True, 'shapes do not match'), (cell['pending'], cell['failed']))

    def test_a_card_the_machine_held_back_is_due_at_once_and_a_doubt_only_once(self):
        """2026-12-28 : sixteen cards refused by a card held by nothing, left for seven days."""
        from wama import tool_api
        from wama.common.models import RunOutcome
        from wama.common.services.process_supervision import CARD_HELD_TEXT
        from wama.common.utils.app_modes import surface_app
        for case in self.cases:
            surface, card = case['surface'], self._stopped(case)
            for error, expected in ((CARD_HELD_TEXT, [True, True]), ('CUDA out of memory', [True, False])):
                with self.subTest(surface=surface, error=error):
                    seen = []
                    for _ in expected:
                        RunOutcome.objects.create(
                            app=surface_app(surface), object_type=case['model'].__name__, object_id=card.pk,
                            user=self.user, signal='echec', detail={'erreur': error})
                        (cell,) = self._cells(case)
                        seen.append(not cell['pending'])
                        with mock.patch.object(tool_api, f'start_{surface}', create=True,
                                               return_value={'started': True}):
                            evaluation.enroll(case['newcomer'], sets=self._set_of(case))
                    self.assertEqual(expected, seen)

    def test_a_card_whose_worker_died_is_dated_by_its_execution_line(self):
        """No `echec` fact there : undated, it was started again every night, the crash with it."""
        from wama.common.services import process_runs
        for case in self.cases:
            with self.subTest(surface=case['surface']):
                card = self._stopped(case)
                process_runs.start(card, process_key=case['surface'])
                process_runs.close_open(card, message='dead worker')
                (cell,) = self._cells(case)
                self.assertEqual((True, 'dead worker'), (cell['pending'], cell['failed']))

    def test_a_card_never_started_is_due_unless_its_lot_moves(self):
        for case in self.cases:
            with self.subTest(surface=case['surface']):
                self._stopped(case, status='PENDING')
                (cell,) = self._cells(case)
                self.assertEqual((False, ''), (cell['pending'], cell['failed']))
                case['model'].objects.filter(pk=case['cards'][0].pk).update(status='RUNNING')
                self.assertEqual([], self._cells(case))

    def test_the_lost_cards_of_the_evaluation_account_are_settled(self):
        """That account never opens its queue : its lost cards stayed « running » (21, 2026-12-23)."""
        from wama.common.utils import process_control
        for case in self.cases:
            with self.subTest(surface=case['surface']):
                card = self._stopped(case, status='RUNNING')
                case['model'].objects.filter(pk=card.pk).update(task_id='gone')
                self.assertEqual([], self._cells(case))
                with mock.patch.object(process_control, 'collect_worker_snapshot',
                                       return_value=object()) as photo, \
                        mock.patch.object(process_control, 'is_task_dead', return_value=False), \
                        mock.patch.object(process_control, 'is_task_orphaned', return_value=False), \
                        mock.patch.object(process_control, 'is_task_lost', return_value=True):
                    evaluation.settle_lots()
                photo.assert_called()
                card.refresh_from_db()
                self.assertEqual('FAILURE', card.status)
                self.assertFalse(self._cells(case)[0]['pending'])

    def test_a_model_wama_cannot_run_is_said_not_posted(self):
        from wama import tool_api
        for case in self.cases:
            with self.subTest(surface=case['surface']), \
                    mock.patch('wama.common.backends.manager.backend_missing', return_value='no engine'), \
                    mock.patch.object(tool_api, 'duplicate_item') as copy:
                (cell,) = self._cells(case)
                self.assertEqual((False, 'no engine'), (cell['replayable'], cell['no_engine']))
                result = evaluation.enroll(case['newcomer'], sets=self._set_of(case))
                copy.assert_not_called()
                self.assertEqual('no engine', result['skipped'][0]['reason'])
                self.assertEqual([case['newcomer']], evaluation.catch_up()['no_engine'])

    def test_a_model_enters_a_lot_by_the_task_it_serves_there(self):
        """A model whose MAIN task is another one still takes the select of the lot's task."""
        from wama import tool_api
        for case in self.cases:
            surface = case['surface']
            with self.subTest(surface=surface):
                AIModel.objects.filter(model_key=case['newcomer']).update(
                    capabilities={'task': 'text-generation', 'tasks': ['text-generation', case['task']]})
                with mock.patch.object(tool_api, 'duplicate_item',
                                       return_value={'duplicated': True, 'new_id': 1}), \
                        mock.patch.object(tool_api, 'update_item_settings',
                                          return_value={'updated': [case['field']]}) as settings, \
                        mock.patch.object(tool_api, f'start_{surface}', create=True,
                                          return_value={'started': True}):
                    evaluation.enroll(case['newcomer'], sets=self._set_of(case))
                self.assertEqual({case['field']: case['newcomer']}, settings.call_args.args[3])


class UsageProfilesTest(SimpleTestCase):
    """2026-12-19 (`WAMA_QUALITE §10.13` M5 marche 2) — an USAGE a card declares is a COMBINATION
    of the constraints a dataset declares (`USAGE_CONSTRAINTS`), never a vocabulary of its own ; a
    dataset serves it when, for every constraint the usage sets, it declares an allowed value."""

    def test_every_usage_is_spoken_in_the_constraints_vocabulary(self):
        from wama.common.manifests.builtin.dataset import USAGE_CONSTRAINTS, USAGE_PROFILES
        for key, profile in USAGE_PROFILES.items():
            self.assertTrue(profile.get('label'), key)
            self.assertTrue(profile.get('constraints'), key)
            for name, allowed in profile['constraints'].items():
                self.assertIn(name, USAGE_CONSTRAINTS, key)
                self.assertTrue(set(allowed) <= set(USAGE_CONSTRAINTS[name]), (key, name))
            self.assertNotIn('fidelity', profile['constraints'],
                             'the fidelity is the type of the reference, not a situation')
            # The one an usage EXPECTS by default is said apart (2026-12-28), in the same vocabulary.
            self.assertIn(profile.get('fidelity', 'coherence'), USAGE_CONSTRAINTS['fidelity'], key)
        self.assertEqual({'interview'}, {k for k, p in USAGE_PROFILES.items() if p.get('fidelity') == 'verbatim'},
                         'Fabien, 2026-12-28 : verbatim for an interview, coherence for everything else')

    def test_a_dataset_serves_a_usage_only_by_what_it_declares(self):
        corpus = {'meet': {'body': {'usage': {'speakers': ['few', 'many'], 'overlap': 'some'}}},
                  'quiet': {'body': {'usage': {'speakers': 'few', 'overlap': 'none'}}},
                  'silent': {'body': {}},
                  'call': {'body': {'usage': {'sound': ['phone', 'degraded']}}}}
        self.assertEqual({'meet'}, measures.usage_datasets('meeting', corpus))
        self.assertEqual({'call'}, measures.usage_datasets('phone', corpus))
        self.assertEqual(set(), measures.usage_datasets('lecture', corpus),
                         'a constraint the set does not declare is not served')
        self.assertEqual(set(), measures.usage_datasets('nothing-declared', corpus))


class LanguagesRegistryTest(TestCase):
    """2026-12-21 (Fabien : « faut-il ajouter un registre des langues, sinon où suivre ça ? ») — the
    `languages` registry (`common/catalog/languages.py`) is MEASURED, never typed: per language, the
    tasks whose available models declare it, the app settings that offer it, the translation pairs
    the bench has scored ; a language an app offers with no scored pair is TO MEASURE. Models that
    declare no language are counted apart, by task."""

    def setUp(self):
        _model('test:translator', 'translation', languages=['xq', 'FR'])
        _model('test:speaker', 'text-to-speech', languages='xq, yz')
        _model('test:mute-llm', 'text-generation')
        _model('test:mute-detector', 'detect')
        # The note's SENTENCES, named `<pair>/<id>` under the translation family, as the bench ranges
        # them (`bench._merged_translation_line`) — what the registry reads since the 2026-12-25
        # review, the same reading as the draw (`internal_quality.group_carriers`). No `scores` here,
        # on purpose : the former reading (the `scores` keys) would find no pair.
        ResultEvaluation.objects.create(
            app='model_manager', object_type='TranslationBench', object_id=1,
            metric='translation_chrf_gap', model_key='test:translator', value=0.4,
            direction='lower', protocol='p', reference_name='r',
            detail={'per_item': {'xq-yz/1': [40.0, 100.0]}, 'families': {'translation': ['xq-yz/1']}})
        self.settings = mock.patch('wama.common.catalog.languages._settings',
                                   return_value={'xq': ['app.output_language'],
                                                 'wv': ['app.output_language']})
        self.settings.start()
        self.addCleanup(mock.patch.stopall)

    def test_each_language_says_its_tasks_its_settings_and_its_scored_pairs(self):
        from wama.common.catalog import languages
        found = languages.entries()
        self.assertEqual({'translation': 1, 'text-to-speech': 1}, found['xq']['tasks'])
        self.assertEqual(['xq-yz'], found['xq']['translation_measured'])
        self.assertFalse(found['xq']['to_measure'], 'a scored pair touches it')
        self.assertTrue(found['wv']['to_measure'], 'offered by an app, never scored')
        self.assertFalse(found['yz']['to_measure'], 'no app offers it')
        self.assertIn('fr', found, 'codes are read in lower case')
        self.assertGreaterEqual(languages.undeclared().get('text-generation', 0), 1)

    def test_a_model_that_neither_reads_nor_writes_text_needs_no_language(self):
        """2026-12-21 (Fabien : « les modèles de l'anonymizer n'ont pas besoin de traduction ») : a
        detector reads an image — its silence on languages is no gap. What a model reads comes from
        its declared inputs, completed by its task's (`default_inputs_for`) : a detector that a
        prompt drives (SAM3-like, `inputs_optional`) reads text. And what it WRITES counts too
        (reverification of the same day) : a transcriber or an OCR reads no text, yet its language
        is its core — read from its task's pipeline tag. Counted against the catalog of the moment,
        so another seeded model cannot blur it."""
        from wama.common.catalog import languages
        before = languages.undeclared()
        _model('test:mute-detector-2', 'detect')
        _model('test:mute-ocr', 'ocr')
        _model('test:mute-asr', 'transcription')
        after = languages.undeclared()
        self.assertEqual(before.get('detect', 0), after.get('detect', 0))
        self.assertEqual(before.get('ocr', 0) + 1, after.get('ocr', 0))
        self.assertEqual(before.get('transcription', 0) + 1, after.get('transcription', 0))
        self.assertFalse(languages.handles_language({}, 'detect'))
        self.assertTrue(languages.reads_text({'inputs_optional': ['prompt']}, 'detect'))
        self.assertTrue(languages.reads_text({}, 'text-to-image'))
        self.assertTrue(languages.reads_text({}, 'text-to-speech'))
        self.assertTrue(languages.writes_text('captioning'))
        self.assertFalse(languages.writes_text('upscale'))

    def test_each_language_names_itself_and_the_models_that_carry_it(self):
        """2026-12-25 (Fabien : « une page dédiée aux langues […] faire le lien entre une langue et les
        modèles qui la portent ») : the card names the language in French and in itself (CLDR, through
        Babel), lists the model keys that declare it and the models scored on each pair, and says
        whether an account may choose it. An unknown code stays as it is — nothing is invented. Both
        names take a capital, like the account's choices (`LANGUAGE_CHOICES` : « Polski »)."""
        from wama.common.catalog import languages
        found = languages.entries()
        self.assertEqual(['test:speaker', 'test:translator'], found['xq']['model_keys'])
        self.assertEqual({'xq-yz': 1}, found['xq']['pair_models'])
        self.assertEqual(('Polonais', 'Polski'), languages.language_names('pl'))
        self.assertEqual(('Toutes les langues', ''), languages.language_names('*'))
        self.assertEqual('Chinois', languages.language_names('zh')[0], 'Django named no base zh')
        self.assertEqual(('xq', ''), languages.language_names('xq'))
        self.assertTrue(found['fr']['account'], 'the profile offers French')
        self.assertFalse(found['xq']['account'])

    def test_the_page_and_the_assistant_read_the_same_list(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from wama import tool_api
        from wama.common.catalog import languages
        user = get_user_model().objects.create_user('languages-page', password='x')
        self.client.force_login(user)
        page = self.client.get(reverse('common:languages_catalog'))
        self.assertEqual(200, page.status_code)
        html = page.content.decode()
        for code in languages.entries():
            self.assertIn(f'data-id="{code}"', html, f'{code} missing from the page')
        self.assertIn('data-f-role="sort"', html)
        self.assertIn('data-s-models="2"', html, 'xq is declared by two models')
        self.assertIn('test:translator', html)
        listed = tool_api.execute_tool('list_languages', {'query': 'test:translator'}, user)
        self.assertEqual(['fr', 'xq'], [row['code'] for row in listed['languages']],
                         'the two languages the translator declares')
        one = tool_api.execute_tool('list_languages', {'code': 'XQ'}, user)
        self.assertEqual(['test:speaker', 'test:translator'], one['language']['model_keys'])
        self.assertIn('error', tool_api.execute_tool('list_languages', {'code': 'zzz'}, user))

    def test_a_private_model_of_another_account_is_never_named(self):
        """Reverification of 2026-12-25 : the page, the registry and the assistant read the models the
        account SEES (`catalogue_visible_to`) — a private model of another author stays unnamed. And
        the search of the page reads every carrier, not only the twelve the card shows."""
        from django.contrib.auth import get_user_model
        from django.urls import reverse

        from wama import tool_api
        from wama.common.catalog import languages
        users = get_user_model().objects
        author, reader = users.create_user('languages-author', password='x'), users.create_user(
            'languages-reader', password='x')
        hidden = _model('test:hidden-translator', 'translation', languages=['xq'])
        hidden.owner, hidden.visibility = author, 'private'
        hidden.save(update_fields=['owner', 'visibility'])
        self.assertIn('test:hidden-translator', languages.entries(author)['xq']['model_keys'])
        self.assertNotIn('test:hidden-translator', languages.entries(reader)['xq']['model_keys'])
        self.assertNotIn('test:hidden-translator', languages.entries()['xq']['model_keys'])
        one = tool_api.execute_tool('list_languages', {'code': 'xq'}, reader)
        self.assertNotIn('test:hidden-translator', one['language']['model_keys'])
        self.client.force_login(reader)
        self.assertNotIn('test:hidden-translator',
                         self.client.get(reverse('common:languages_catalog')).content.decode())
        for index in range(14):
            _model(f'test:many-{index:02d}', 'translation', languages=['xq'])
        self.client.force_login(author)
        html = self.client.get(reverse('common:languages_catalog')).content.decode()
        card = html[html.index('data-id="xq"'):]
        self.assertIn('test:many-13', card[:card.index('>')], 'the 13th carrier and beyond are searchable')

    def test_it_is_a_derived_registry_that_counts_its_languages(self):
        from wama.common import registries
        import wama.common.registries_builtin  # noqa: F401 — the declarations
        registry = registries.get('languages')
        self.assertEqual(registries.DERIVED, registry.nature)
        self.assertEqual(len(registry.entries()), registry.count())

    def test_a_language_select_is_a_setting_that_ends_with_language(self):
        """Measured on the day: a `language_mode` select offers « multi » and « single » — choices that
        are not languages."""
        from wama.common.catalog import languages
        self.settings.stop()
        params = [{'name': 'output_language', 'choices': [('fr', 'Français'), ('auto', 'Auto'),
                                                          ('zh-cn', '中文')]},
                  {'name': 'language_mode', 'choices': [('multi', 'Multi')]}]
        with mock.patch('wama.common.app_registry.APP_CATALOG', {'app': {}}), \
                mock.patch('wama.common.utils.param_schema.schema_for_app', return_value=params):
            # `zh-cn` is filed under its base language, where the cards' `zh` is (2026-12-23).
            self.assertEqual({'fr': ['app.output_language'], 'zh': ['app.output_language']},
                             languages._settings())
