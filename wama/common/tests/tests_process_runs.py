"""Execution lines of processes (`ProcessRun`) — `WAMA_APP_GENERATION_ROUTE §10.6` 4.1 to 4.4, step P3.

What is held here, and why each point:

  * the SERVICE writes one line per (element, node, instance key) and rewrites it at each launch —
    a state, not a journal ;
  * STALE is computed the way the cam_analyzer computes it (watched setting changed, then cascade
    downstream) — the semantics are taken from `pass_tracking.recompute_stale`, not reinvented ;
  * the state of a CARD is deduced from its processes by the rule validated on 2026-09-17 ;
  * the task skeleton writes the line of its single process at the SAME instants as the element —
    and every writer that takes an element out of « running » without its task (stop,
    reconciliation) closes the open line. Without that the line would stay RUNNING for a task that
    will never return, which is the divergence the element / line pair must not have.
"""
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.models import (JOB_AWAITING_RESOURCES, JOB_FAILURE, JOB_PENDING, JOB_RUNNING,
                                JOB_STALE, JOB_SUCCESS, ProcessRun)
from wama.common.services import process_runs
from wama.common.services.process_runs import OPTIONAL, REQUIRED
from wama.common.tests.tests_queue_delete_contract import _instance
from wama.common.tests.tests_task_skeleton_contract import _adopters, _task


def _studio_run(name='lines_owner'):
    from wama.studio.models import StudioRun
    user = get_user_model().objects.create_user(name, password='x')
    return StudioRun.objects.create(user=user, graph={})


def has_open_line_while_not_running(item) -> bool:
    """The divergence the pair must not have: the element left « running », a line did not."""
    item.refresh_from_db()
    return (item.status != JOB_RUNNING
            and process_runs.lines(item).filter(status__in=process_runs.OPEN_STATES).exists())


class ProcessRunServiceTest(TestCase):

    def test_a_launch_writes_a_running_line_with_its_snapshot_and_model(self):
        item = _studio_run()
        run = process_runs.start(item, 'render', process_key='composer.render',
                                 settings_snapshot={'model': 'auto', 'duration': 30},
                                 model_key='composer:musicgen-small', task_id='t-1')
        self.assertEqual((run.app, run.object_type, run.object_id),
                         ('studio', 'StudioRun', str(item.pk)))
        self.assertEqual(run.status, JOB_RUNNING)
        self.assertEqual(run.settings_snapshot, {'model': 'auto', 'duration': 30})
        self.assertEqual(run.model_key, 'composer:musicgen-small')
        self.assertIsNotNone(run.started_at)

    def test_a_relaunch_rewrites_the_same_line_and_keeps_the_previous_duration(self):
        item = _studio_run()
        process_runs.start(item, 'render')
        first = process_runs.succeed(item, 'render', output_ref='users/1/out.wav')
        self.assertEqual(first.status, JOB_SUCCESS)
        self.assertIsNotNone(first.duration_s)
        ProcessRun.objects.filter(pk=first.pk).update(duration_s=12.5)
        again = process_runs.start(item, 'render')
        self.assertEqual(again.pk, first.pk, 'a relaunch must not add a line')
        self.assertEqual(process_runs.lines(item).count(), 1)
        self.assertEqual(again.output_summary, {'previous_duration_s': 12.5})
        self.assertEqual((again.output_ref, again.duration_s, again.error_message), ('', None, ''))

    def test_a_relaunch_keeps_the_size_the_previous_duration_was_measured_on(self):
        """The cam_analyzer scales the previous duration to the new run's size (`eta_size_s`):
        without the size, a pass relaunched on a longer video announced the old duration."""
        item = _studio_run()
        process_runs.start(item, 'distance')
        first = process_runs.succeed(item, 'distance', output_summary={'eta_size_s': 600.0,
                                                                        'events': 3})
        ProcessRun.objects.filter(pk=first.pk).update(duration_s=40.0)
        again = process_runs.start(item, 'distance')
        self.assertEqual(again.output_summary, {'previous_duration_s': 40.0, 'eta_size_s': 600.0})

    def test_a_failure_keeps_the_message_and_does_not_erase_the_previous_output(self):
        item = _studio_run()
        process_runs.start(item, 'plan')
        process_runs.succeed(item, 'plan', output_ref='users/1/score.abc')
        failed = process_runs.fail(item, 'plan', 'boom')
        self.assertEqual((failed.status, failed.error_message), (JOB_FAILURE, 'boom'))
        self.assertEqual(failed.output_ref, 'users/1/score.abc')

    def test_the_instance_key_tells_apart_two_runs_of_the_same_process(self):
        """Decision n°3: the cam_analyzer runs detection once PER CAMERA — one process, several
        lines. Each can fail and be relaunched alone."""
        item = _studio_run()
        process_runs.start(item, 'yolo_detect', instance_key='front')
        process_runs.start(item, 'yolo_detect', instance_key='rear')
        process_runs.succeed(item, 'yolo_detect', instance_key='front')
        process_runs.fail(item, 'yolo_detect', 'camera unreadable', instance_key='rear')
        states = {r.instance_key: r.status for r in process_runs.lines(item)}
        self.assertEqual(states, {'front': JOB_SUCCESS, 'rear': JOB_FAILURE})

    def test_an_element_with_a_uuid_key_is_addressed_like_any_other(self):
        from wama_lab.cam_analyzer.models import AnalysisSession
        user = get_user_model().objects.create_user('lines_lab', password='x')
        session = AnalysisSession.objects.create(user=user)
        run = process_runs.start(session, 'extraction')
        self.assertEqual((run.app, run.object_type, run.object_id),
                         ('cam_analyzer', 'AnalysisSession', str(session.pk)))
        self.assertEqual(process_runs.line(session, 'extraction').pk, run.pk)

    def test_closing_touches_only_the_open_lines(self):
        item = _studio_run()
        process_runs.start(item, 'plan')
        process_runs.succeed(item, 'plan')
        process_runs.start(item, 'render')
        process_runs.await_resources(item, 'master')
        self.assertEqual(process_runs.close_open(item, JOB_FAILURE, 'stopped'), 2)
        states = {r.node_id: (r.status, r.error_message) for r in process_runs.lines(item)}
        self.assertEqual(states, {'plan': (JOB_SUCCESS, ''), 'render': (JOB_FAILURE, 'stopped'),
                                  'master': (JOB_FAILURE, 'stopped')})

    def test_a_writer_that_breaks_is_told_and_never_raises(self):
        def broken(*_args, **_kwargs):
            raise RuntimeError('no table')
        with self.assertLogs('wama.common.services.process_runs', level='WARNING') as logs:
            self.assertIsNone(process_runs.safely(broken, object()))
        self.assertIn('broken', logs.output[0])


class StaleNodesTest(SimpleTestCase):
    """Point 4.3 — taken from `pass_tracking.recompute_stale`: direct mismatch, then cascade."""

    GRAPH = {'render': ['plan'], 'master': ['render']}

    def test_a_watched_setting_that_changed_makes_the_process_stale_and_its_downstream_too(self):
        states = {'plan': JOB_SUCCESS, 'render': JOB_SUCCESS, 'master': JOB_SUCCESS}
        stale = process_runs.stale_nodes(
            states, self.GRAPH,
            snapshots={'plan': {'prompt': 'jazz'}, 'render': {'score': 'a'}},
            current={'plan': {'prompt': 'jazz'}, 'render': {'score': 'b'}})
        self.assertEqual(stale, {'render', 'master'}, 'the plan itself is still up to date')

    def test_a_setting_nobody_watches_makes_nothing_stale(self):
        states = {'plan': JOB_SUCCESS, 'render': JOB_SUCCESS}
        self.assertEqual(process_runs.stale_nodes(states, self.GRAPH, {'plan': {'p': 1}},
                                                  {'plan': {'p': 1}}), set())

    def test_an_upstream_that_failed_or_never_ran_makes_its_downstream_stale(self):
        self.assertEqual(process_runs.stale_nodes(
            {'plan': JOB_FAILURE, 'render': JOB_SUCCESS}, self.GRAPH), {'render'})
        self.assertEqual(process_runs.stale_nodes({'render': JOB_SUCCESS}, self.GRAPH),
                         {'render'})

    def test_a_process_that_returned_nothing_is_not_stale(self):
        states = {'plan': JOB_FAILURE, 'render': JOB_RUNNING, 'master': JOB_PENDING}
        self.assertEqual(process_runs.stale_nodes(states, self.GRAPH, {}, {'plan': {'p': 2}}),
                         set())

    def test_watching_one_more_setting_does_not_stale_what_was_already_rendered(self):
        # 2026-10-04 : the composer started watching `vocals` and `lyrics` — every card already
        # rendered would have turned stale although nothing in it had changed.
        states = {'plan': JOB_SUCCESS, 'render': JOB_SUCCESS}
        self.assertEqual(process_runs.stale_nodes(
            states, self.GRAPH, snapshots={'plan': {'prompt': 'jazz'}},
            current={'plan': {'prompt': 'jazz', 'lyrics': ''}}), set())
        self.assertEqual(process_runs.stale_nodes(
            states, self.GRAPH, snapshots={'plan': {'prompt': 'jazz', 'lyrics': 'la'}},
            current={'plan': {'prompt': 'jazz', 'lyrics': 'lo'}}), {'plan', 'render'})

    def test_a_stale_upstream_the_user_kept_does_not_stale_what_was_rendered_on_it(self):
        """Decision of Fabien, 2026-12-24 : a step launched « do not replay » on a stale upstream
        was shown stale at the next reading — the staleness of an upstream the user KEPT does not
        reach what was rendered on it. A failed or missing upstream, a replayed one that rendered
        something else, and any other node keep the common rule."""
        kept = {'render': {'plan'}}
        states = {'plan': JOB_STALE, 'render': JOB_SUCCESS, 'master': JOB_SUCCESS}
        self.assertEqual(set(), process_runs.stale_nodes(states, self.GRAPH, kept=kept))
        self.assertEqual({'render', 'master'}, process_runs.stale_nodes(states, self.GRAPH),
                         'counter-proof : without the agreement the staleness spreads')
        self.assertEqual({'render', 'master'}, process_runs.stale_nodes(
            {**states, 'plan': JOB_FAILURE}, self.GRAPH, kept=kept))
        self.assertEqual({'render', 'master'}, process_runs.stale_nodes(
            {'render': JOB_SUCCESS, 'master': JOB_SUCCESS}, self.GRAPH, kept=kept))
        self.assertEqual({'render', 'master'}, process_runs.stale_nodes(
            {**states, 'plan': JOB_SUCCESS}, self.GRAPH, kept=kept,
            snapshots={'render': {'@upstream': {'plan': 'f1'}}},
            current={'render': {'@upstream': {'plan': 'f2'}}}),
            'the upstream replayed, another output : the common cause 1')
        self.assertEqual({'master'}, process_runs.stale_nodes(
            {'plan': JOB_SUCCESS, 'render': JOB_STALE, 'master': JOB_SUCCESS}, self.GRAPH,
            kept=kept), 'the agreement of one node is not the one of its downstream')
        self.assertEqual({'render', 'master'}, process_runs.stale_nodes(
            states, self.GRAPH, kept=kept, snapshots={'render': {'duration': 30}},
            current={'render': {'duration': 60}}), 'its own setting changed : stale as ever')

    def test_an_upstream_fingerprint_is_always_compared(self):
        states = {'plan': JOB_SUCCESS, 'render': JOB_SUCCESS}
        self.assertEqual(process_runs.stale_nodes(
            states, self.GRAPH, snapshots={'render': {'prompt': 'jazz'}},
            current={'render': {'prompt': 'jazz', '@upstream': {'plan': 'f1'}}}), {'render'})

    def test_an_upstream_output_gone_missing_is_not_a_change(self):
        # 2026-10-27 : `media/` lost, then restored identical — 79 processes had turned stale
        # while their files were missing, and nothing brought them back.
        states = {'plan': JOB_SUCCESS, 'render': JOB_SUCCESS}
        taken = {'render': {'@upstream': {'plan': 'f1'}}}
        self.assertEqual(process_runs.stale_nodes(
            states, self.GRAPH, snapshots=taken,
            current={'render': {'@upstream': {'plan': 'missing:users/1/plan.txt'}}}), set())
        self.assertEqual(process_runs.stale_nodes(
            states, self.GRAPH, snapshots=taken,
            current={'render': {'@upstream': {'plan': 'f2'}}}), {'render'})
        self.assertEqual(process_runs.stale_nodes(
            states, self.GRAPH, snapshots=taken, current={'render': {}}), {'render'},
            'an upstream that left the photo (no longer takes place) is still a change')


class OutputLostTest(SimpleTestCase):
    """A line's output is LOST when it designates a file the disk no longer holds — common to
    every world that writes its lines (cards, studio nodes)."""

    def test_only_a_designated_file_gone_from_the_disk_is_lost(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, True)
        (Path(media) / 'kept.wav').write_bytes(b'RIFF')
        with override_settings(MEDIA_ROOT=media):
            self.assertFalse(process_runs.output_lost(None))
            self.assertFalse(process_runs.output_lost(SimpleNamespace(output_ref='')),
                             'never kept is not lost')
            self.assertFalse(process_runs.output_lost(SimpleNamespace(output_ref='kept.wav')))
            self.assertTrue(process_runs.output_lost(SimpleNamespace(output_ref='gone.wav')))


class AggregateTest(SimpleTestCase):
    """Point 4.4 — the rule validated as is on 2026-09-17."""

    def test_the_rule_in_its_order(self):
        cases = [
            ([(JOB_SUCCESS, REQUIRED), (JOB_RUNNING, REQUIRED)], JOB_RUNNING),
            ([(JOB_FAILURE, REQUIRED), (JOB_RUNNING, OPTIONAL)], JOB_RUNNING),
            ([(JOB_SUCCESS, REQUIRED), (JOB_AWAITING_RESOURCES, REQUIRED)], JOB_AWAITING_RESOURCES),
            ([(JOB_FAILURE, REQUIRED), (JOB_STALE, REQUIRED)], JOB_FAILURE),
            ([(JOB_SUCCESS, REQUIRED), (JOB_STALE, OPTIONAL)], JOB_STALE),
            ([(JOB_SUCCESS, REQUIRED), (JOB_SUCCESS, OPTIONAL)], JOB_SUCCESS),
            ([(JOB_SUCCESS, REQUIRED), (JOB_PENDING, REQUIRED)], JOB_PENDING),
            ([], JOB_PENDING),
        ]
        for processes, expected in cases:
            with self.subTest(processes=processes):
                self.assertEqual(process_runs.aggregate(processes), expected)

    def test_an_optional_process_that_failed_is_neither_a_failure_nor_a_success(self):
        """The transcriber swallowed exactly this: a failed summary, a card in success."""
        state = process_runs.aggregate([(JOB_SUCCESS, REQUIRED), (JOB_FAILURE, OPTIONAL)])
        self.assertEqual(state, JOB_PENDING)


class SkeletonWritesTheLineTest(TestCase):
    """The single process of an app on the skeleton has its line, written with the element."""

    def _run(self, app, model, glue, status='RUNNING'):
        from wama.common.utils.task_skeleton import run_item_task
        user = get_user_model().objects.create_user(f'line_{app}_{id(glue)}', password='x')
        item = _instance(model, user)
        model.objects.filter(pk=item.pk).update(status=status)
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=app, model=model, item_id=item.pk, process=glue,
                          model_key='family:declared-model')
        return model.objects.get(pk=item.pk)

    def test_the_fleet_is_measured(self):
        self.assertGreaterEqual(len(_adopters()), 4)

    def test_a_success_closes_the_line_with_the_model_the_glue_names(self):
        for app, model in _adopters():
            with self.subTest(app=app):
                item = self._run(app, model, lambda item, ctx: {'models': ['family:drawn-model'],
                                                                'label': 'out.bin'})
                run = process_runs.line(item)
                self.assertIsNotNone(run, 'the skeleton wrote no line')
                self.assertEqual((run.status, item.status), (JOB_SUCCESS, 'SUCCESS'))
                self.assertEqual(run.process_key, app)
                self.assertEqual(run.model_key, 'family:drawn-model',
                                 'the model EMPLOYED, not the one announced before the glue')
                self.assertEqual(run.task_id, 'tache-contrat')
                self.assertEqual(run.output_summary.get('label'), 'out.bin')
                self.assertIsNotNone(run.duration_s)

    def test_the_model_is_readable_while_the_process_runs(self):
        """What the element did not say under « auto »: the model of THIS launch."""
        seen = {}

        def glue(item, ctx):
            seen['run'] = process_runs.line(item)
            return {}
        for app, model in _adopters():
            with self.subTest(app=app):
                self._run(app, model, glue)
                self.assertEqual((seen['run'].status, seen['run'].model_key),
                                 (JOB_RUNNING, 'family:declared-model'))

    def test_a_failure_closes_the_line_with_its_message(self):
        def glue(item, ctx):
            raise RuntimeError('line contract failure')
        for app, model in _adopters():
            with self.subTest(app=app):
                item = self._run(app, model, glue)
                run = process_runs.line(item)
                self.assertEqual((run.status, item.status), (JOB_FAILURE, 'FAILURE'))
                self.assertIn('line contract failure', run.error_message)

    def test_a_stop_and_a_reconciliation_close_the_open_line_and_tell_the_lot(self):
        """… and both are an ISSUE for the lot (marche 4 of the batch scheduler, 2026-12-14) : no
        task announces it, and the cards of the lot that had yielded may be waiting for it. A stop
        tells it when it COMMITS (2026-12-25 : a stop rolled back must wake nobody), hence the
        callbacks run here."""
        from wama.common.services.batch_plan import STOPPED
        from wama.common.utils.process_control import _mark_reconciled, stop_instance
        for app, model in _adopters():
            for name, close, said in (
                    ('stop', lambda item: stop_instance(item), STOPPED),
                    ('reconcile', lambda item: _mark_reconciled(
                        item, 'status', 'task_id', 'FAILURE', None, 'dead task'), 'ended')):
                with self.subTest(app=app, writer=name):
                    user = get_user_model().objects.create_user(f'{name}_{app}', password='x')
                    item = _instance(model, user)
                    model.objects.filter(pk=item.pk).update(status='RUNNING')
                    item.refresh_from_db()
                    process_runs.start(item, process_key=app)
                    with mock.patch('wama.common.services.batch_plan.card_issue') as issue, \
                            self.captureOnCommitCallbacks(execute=True):
                        close(item)
                    self.assertFalse(has_open_line_while_not_running(item))
                    self.assertEqual(process_runs.line(item).status, JOB_FAILURE)
                    (call,) = issue.call_args_list
                    self.assertEqual((item.pk, model._meta.app_label, said),
                                     (call.args[0].pk, call.args[1], call.args[2]))

    def test_the_guard_sees_a_writer_that_forgets_the_line(self):
        """Counter-proof: with the closing neutralised, the divergence appears — so the test
        above does measure something."""
        from wama.common.utils.process_control import stop_instance
        app, model = _adopters()[0]
        user = get_user_model().objects.create_user('forgetful_writer', password='x')
        item = _instance(model, user)
        model.objects.filter(pk=item.pk).update(status='RUNNING')
        item.refresh_from_db()
        process_runs.start(item, process_key=app)
        with mock.patch('wama.common.services.process_runs.close_open', return_value=0):
            stop_instance(item)
        self.assertTrue(has_open_line_while_not_running(item))

    def test_removing_a_card_takes_its_lines_with_it(self):
        from wama.common.utils.queue_duplication import release_card_files
        app, model = _adopters()[0]
        user = get_user_model().objects.create_user('card_removed', password='x')
        item = _instance(model, user)
        process_runs.start(item, process_key=app)
        release_card_files(item)
        self.assertFalse(process_runs.lines(item).exists())

class OrphanLinesTest(TestCase):
    """`forget_orphans` (2026-10-27, Fabien : « si c'est sûr, il faut régler ça ») — the lines whose
    ELEMENT is gone by another path than `forget` (a cascade, the nightly witnesses' cleanup, a
    removed twin). An ordinary deletion takes them along since 2026-12-27 (`follow_deletions`), so the
    orphans here are made below the ORM (`_raw_delete`). What makes it safe is held here: a living element keeps its lines, a fresh line
    is never swept, a twin still in the registry keeps its lines, an illegible id is kept, and the
    dry run touches nothing."""

    def _age(self, *runs):
        from datetime import timedelta
        from django.utils import timezone
        ProcessRun.objects.filter(pk__in=[r.pk for r in runs]).update(
            updated_at=timezone.now() - timedelta(seconds=process_runs.ORPHAN_GRACE_SECONDS + 60))

    def _line(self, app, object_type, object_id):
        return ProcessRun.objects.create(app=app, object_type=object_type, object_id=object_id,
                                         node_id='main', process_key='x')

    def test_only_the_lines_of_a_vanished_element_go(self):
        from wama.studio.models import StudioRun
        alive, gone = _studio_run('alive_owner'), _studio_run('gone_owner')
        kept = process_runs.start(alive, 'render', process_key='composer.render')
        orphan = process_runs.start(gone, 'render', process_key='composer.render')
        StudioRun.objects.filter(pk=gone.pk)._raw_delete('default')      # below the ORM: `forget` is not called
        fresh_orphan = self._line('studio', 'StudioRun', '999999')
        illegible = self._line('studio', 'StudioRun', 'not-a-number')
        removed_twin = self._line('ghost_01', 'Thing', '1')
        living_twin = self._line('ghost_02', 'Thing', '1')
        self._age(kept, orphan, illegible, removed_twin, living_twin)
        with mock.patch('wama.common.sandbox.sandbox_labels', return_value=['ghost_02']):
            dry = process_runs.forget_orphans(dry_run=True)
            self.assertEqual((2, 0), (dry['orphans'], dry['deleted']))
            self.assertEqual(6, ProcessRun.objects.count(), 'the dry run touches nothing')
            done = process_runs.forget_orphans()
        self.assertEqual({'studio.StudioRun': 1, 'ghost_01.Thing': 1}, done['by_type'])
        self.assertEqual(2, done['deleted'])
        left = set(ProcessRun.objects.values_list('pk', flat=True))
        self.assertEqual({kept.pk, fresh_orphan.pk, illegible.pk, living_twin.pk}, left)

    def test_the_inputs_of_a_vanished_card_go_and_their_file_stays(self):
        """The common inputs table (`ElementInput`) is swept like the other tables addressed by
        their card — seven nightly witnesses' rows outlived their cards (measured 2026-11-25). Only
        the ROW goes : its file is never erased here."""
        import shutil
        import tempfile
        from datetime import timedelta
        from pathlib import Path
        from django.test import override_settings
        from django.utils import timezone
        from wama.common.models import ElementInput
        from wama.studio.models import StudioRun
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        alive, gone = _studio_run('input_alive'), _studio_run('input_gone')
        with override_settings(MEDIA_ROOT=tmp):
            (Path(tmp) / 'x').mkdir()
            (Path(tmp) / 'x' / 'kept.png').write_bytes(b'witness')
            rows = {name: ElementInput.objects.create(
                        app='studio', object_type='StudioRun', object_id=str(run.pk),
                        port='work_image', rank=rank, file='x/kept.png', user=run.user)
                    for name, run, rank in (('alive', alive, 0), ('gone', gone, 0),
                                            ('fresh', gone, 1))}
            ElementInput.objects.filter(pk__in=[rows['alive'].pk, rows['gone'].pk]).update(
                created_at=timezone.now() - timedelta(seconds=process_runs.ORPHAN_GRACE_SECONDS + 60))
            StudioRun.objects.filter(pk=gone.pk).delete()  # a queryset delete: no card removal
            done = process_runs.forget_orphans()
            self.assertEqual(1, done['by_type'].get('studio.StudioRun'))
            self.assertEqual({rows['alive'].pk, rows['fresh'].pk},
                             set(ElementInput.objects.values_list('pk', flat=True)))
            self.assertTrue((Path(tmp) / 'x' / 'kept.png').is_file(), 'the file is never erased')

    def test_the_versions_of_a_vanished_card_go_and_a_surface_keeps_its_own(self):
        """They carry the content of its results (2026-12-02). A version is filed under the SURFACE
        (`audio_enhancer`), which is no Django app : read as « unknown model », every version of every
        living card of that surface would have gone."""
        from datetime import timedelta
        from django.contrib.auth import get_user_model
        from django.utils import timezone
        from wama.common.models import ItemRevision
        from wama.common.services.revisions import record_revision
        from wama.common.tests.tests_queue_delete_contract import _instance
        from wama.common.utils.detail_registry import DetailRegistry
        user = get_user_model().objects.create_user('version_orphans', password='x')
        surfaces = [(name, DetailRegistry.get(name)['model']) for name in DetailRegistry.registered_apps()]
        self.assertTrue(any(name != model._meta.app_label for name, model in surfaces),
                        'no surface differs from its app : the trap is not measured')
        kept, gone = set(), set()
        for name, model in surfaces:
            alive, vanished = _instance(model, user), _instance(model, user)
            kept.add(record_revision(name, alive).pk)
            gone.add(record_revision(name, vanished).pk)
            model.objects.filter(pk=vanished.pk)._raw_delete('default')      # below the ORM : no card removal
        kept.add(ItemRevision.objects.create(app='ghost_03', object_type='Thing', object_id=1, number=1).pk)
        ItemRevision.objects.update(
            created_at=timezone.now() - timedelta(seconds=process_runs.ORPHAN_GRACE_SECONDS + 60))
        process_runs.forget_orphans()
        self.assertEqual(kept, set(ItemRevision.objects.values_list('pk', flat=True)))

    def test_the_shares_of_a_vanished_element_close_and_stay_as_a_trace(self):
        """`ObjectGrant` and `ReceivedEntry` (2026-12-23 : 725 grants out of 756 aimed at a vanished
        element). Corrected the same day (Fabien and the council) : the GRANTS never go — they close
        (`revoked`) and stay, a dispute or a GDPR request reads them ; only the recipients'
        arrangement (`ReceivedEntry`) goes. Addressed by the model LABEL : a living element, a fresh
        row and an unknown model keep theirs open ; a promotion granted to its author (`system`) is
        a decision, never rewritten ; a closed line is not counted again the next night. Removing a
        card or a lot closes them at once and tells the recipient ; `ShareConsent` is never swept."""
        from datetime import timedelta
        from django.utils import timezone
        from wama.common.models import Notification, ObjectGrant, ReceivedEntry, ShareConsent
        from wama.common.utils.queue_duplication import release_card_files
        from wama.converter.models import ConversionBatch, ConversionJob
        from wama.studio.models import StudioRun
        alive, gone = _studio_run('share_alive'), _studio_run('share_gone')
        removed, lot = _studio_run('share_removed'), ConversionBatch.objects.create(user=alive.user)
        other = get_user_model().objects.create_user('share_recipient', password='x')

        def shares(target, label=None):
            label = label or target._meta.label
            return [ObjectGrant.objects.create(object_type=label, object_id=target.pk,
                                               beneficiary=other, level='read', state='granted'),
                    ReceivedEntry.objects.create(recipient=other, object_type=label,
                                                 object_id=target.pk)]
        kept = shares(alive) + shares(SimpleNamespace(pk=1, _meta=None), label='ghost_04.Thing')
        orphans = shares(gone)
        promoted = ObjectGrant.objects.create(object_type='studio.StudioRun', object_id=gone.pk,
                                              beneficiary=gone.user, level='system', state='granted')
        consent = ShareConsent.objects.create(user=gone.user, object_type='studio.StudioRun',
                                              object_id=gone.pk, visibility='unit', subject='x')
        StudioRun.objects.filter(pk=gone.pk)._raw_delete('default')          # below the ORM : no card removal
        fresh = shares(SimpleNamespace(pk=gone.pk + 100000, _meta=None), label='studio.StudioRun')
        for table in (ObjectGrant, ReceivedEntry):
            table.objects.exclude(pk__in=[row.pk for row in fresh if isinstance(row, table)]).update(
                created_at=timezone.now() - timedelta(seconds=process_runs.ORPHAN_GRACE_SECONDS + 60))
        done = process_runs.forget_orphans()
        self.assertEqual((2, 1), (done['by_type'].get('studio.StudioRun'), done['closed']), done)
        grant, entry = orphans
        self.assertEqual('revoked', ObjectGrant.objects.get(pk=grant.pk).state, 'closed, kept')
        self.assertFalse(ReceivedEntry.objects.filter(pk=entry.pk).exists(), 'the arrangement goes')
        self.assertEqual('granted', ObjectGrant.objects.get(pk=promoted.pk).state, 'a decision stays')
        for row in kept + fresh:
            self.assertTrue(type(row).objects.filter(pk=row.pk).exists())
        self.assertEqual(set(), {g.state for g in kept + fresh if isinstance(g, ObjectGrant)} - {'granted'})
        self.assertTrue(ShareConsent.objects.filter(pk=consent.pk).exists(), 'a proof is never swept')
        self.assertNotIn('studio.StudioRun', process_runs.forget_orphans()['by_type'], 'closed once')

        card = _instance(ConversionJob, alive.user)            # a lot that still holds a card : its removal is told
        ConversionJob.objects.filter(pk=card.pk).update(batch=lot)
        shares(removed), shares(lot)
        addresses = [{'object_type': t._meta.label, 'object_id': t.pk} for t in (removed, lot)]
        release_card_files(removed)                            # the removal of a card
        lot.delete()                                           # the removal of a lot
        for address in addresses:
            self.assertEqual(['revoked'], list(ObjectGrant.objects.filter(**address)
                                               .values_list('state', flat=True)), address)
            self.assertFalse(ReceivedEntry.objects.filter(**address).exists())
        self.assertEqual(2, Notification.objects.filter(recipient=other, kind='access_revoked',
                                                        title__contains='a été retiré').count())

    def test_the_sweep_runs_every_night_on_the_default_queue(self):
        from django.conf import settings
        from wama.common import tasks
        entry = settings.CELERY_BEAT_SCHEDULE['forget-orphan-process-runs']
        self.assertEqual('common.forget_orphan_process_runs', entry['task'])
        self.assertEqual('default', entry['options']['queue'])
        self.assertEqual('common.forget_orphan_process_runs',
                         tasks.forget_orphan_process_runs_task.name)
