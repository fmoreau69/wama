"""The OUTCOME of an element's task through the common skeleton — ONE contract, every adopter.

Contract 4 of `WAMA_VERIFICATION §8` (2026-09-26). `run_item_task` was tested for redelivery
only, on the synthesizer's model; the outcome was checked per app (transcriber, enhancer). Here,
for EVERY app whose item task is on the skeleton (grid criterion `task_skeleton`, measured on the
code), on THAT app's element model, with a stand-in glue:

  * the glue returns → SUCCESS, progress 100 and processing time (when the model has them);
  * the glue raises → FAILURE carrying the message in the error field.

What each app's glue does inside stays its own test — here only what the skeleton promises.
"""
from unittest import mock

from django.test import TestCase

from wama.common.tests.tests_queue_delete_contract import _instance


def _adopters():
    """(app, element model) of every app whose item task goes through `run_item_task`."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.services import conformity_checker as cc
    from wama.common.utils.preview_registry import PreviewRegistry
    out = []
    for app, spec in APP_CATALOG.items():
        if (spec or {}).get('sandbox'):
            continue
        state, _proof = cc._task_skeleton(cc._AppFiles(app))
        model = PreviewRegistry.get_model(app)
        if state is True and model is not None:
            out.append((app, model))
    return out


def _task():
    class _T:
        class request:
            id = 'tache-contrat'
            retries = 0
            delivery_info = {}
    return _T


class TaskSkeletonOutcomeContractTest(TestCase):

    def _run(self, app, model, glue):
        from django.contrib.auth import get_user_model
        from wama.common.utils.task_skeleton import run_item_task
        user = get_user_model().objects.create_user(f'skeleton_{app}_{id(glue)}', password='x')
        item = _instance(model, user)
        if hasattr(item, 'status'):
            model.objects.filter(pk=item.pk).update(status='RUNNING')
        # `close_old_connections()` opens the skeleton: inside a TestCase it would close the
        # test's connection (cf. tests_task_skeleton_redelivery).
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=app, model=model, item_id=item.pk, process=glue)
        return model.objects.get(pk=item.pk)

    def test_the_fleet_is_measured(self):
        adopters = _adopters()
        self.assertGreaterEqual(len(adopters), 4, [a for a, _ in adopters])

    def test_a_glue_that_returns_ends_in_success(self):
        for app, model in _adopters():
            with self.subTest(app=app):
                with mock.patch('wama.common.services.fork_follow.changed') as told:
                    item = self._run(app, model, lambda item, ctx: {})
                self.assertEqual('SUCCESS', item.status)
                self.assertIn(item.pk, [call.args[0].pk for call in told.call_args_list],
                              'its versions are told of the new result')
                if hasattr(item, 'progress'):
                    self.assertEqual(100, item.progress)
                # What the skeleton promises (`task_skeleton.py:40`): the processing time, when
                # the model carries it. An app's own end stamp (`finished_at`…) is its glue's.
                if hasattr(item, 'processing_seconds'):
                    self.assertIsNotNone(item.processing_seconds, 'processing time not recorded')

    def test_a_run_that_ends_badly_lets_what_waited_come_down(self):
        """A version being run takes nothing from its original : its end, whatever it is, says so."""
        def broken(item, ctx):
            raise RuntimeError('no')
        app, model = _adopters()[0]
        with mock.patch('wama.common.services.fork_follow.ended') as told:
            try:
                self._run(app, model, broken)
            except RuntimeError:
                pass
        self.assertEqual(1, told.call_count)
        self.assertEqual('FAILURE', type(told.call_args.args[0]).objects.get(pk=told.call_args.args[0].pk).status)

    def test_a_success_asks_for_its_outputs_to_be_placed_beside_their_source(self):
        """2026-12-02 : in every app, a card born from a connected folder that asks for it sends its
        copy task — and a failure of that request never turns a success into a failure."""
        import tempfile
        from wama.common.utils.provenance import record_provenance
        from wama.filemanager.models import MountedFolder
        for app, model in _adopters():
            def glue(item, ctx):
                mount = MountedFolder.objects.create(user=item.user, name=app, place_outputs=True,
                                                     local_path=tempfile.gettempdir())
                record_provenance(item, 'input_file', kind='mount', ref=f'mounts/{mount.pk}/a.bin')
                return {}
            with self.subTest(app=app), \
                    mock.patch('wama.common.tasks.place_outputs_task.delay',
                               side_effect=RuntimeError('broker away')) as sent:
                item = self._run(app, model, glue)
                sent.assert_called_once_with(model._meta.app_label, model.__name__, item.pk)
                self.assertEqual('SUCCESS', item.status)

    def test_a_pass_never_writes_over_a_file_something_else_points(self):
        """Fabien, 2026-12-21 : *a file is never copied ; an output is a NEW file ; it is pointed only when
        the card is shared, sent to another app or kept as a version.* A pointer holds only if the file
        does not change : before each step the skeleton sets aside the outputs another row points
        (`set_aside_shared`) — whatever way the glue writes them, here at the SAME path."""
        import os
        import tempfile

        from django.conf import settings
        from django.contrib.auth import get_user_model
        from django.db import models
        from django.test import override_settings

        from wama.common.services.revisions import _result_names
        from wama.common.utils.media_paths import app_media_dir
        from wama.common.utils.task_skeleton import run_item_task
        root = tempfile.mkdtemp()
        self.addCleanup(__import__('shutil').rmtree, root, True)
        checked = []
        with override_settings(MEDIA_ROOT=root):
            for app, model in _adopters():
                user = get_user_model().objects.create_user(f'aside_{app}', password='x')
                item, other = _instance(model, user), _instance(model, user)
                files = {f.name for f in model._meta.concrete_fields if isinstance(f, models.FileField)}
                field = next((n for n in _result_names(app, item) if n in files), None)
                if field is None:
                    continue
                rel = f"{app_media_dir(model._meta.app_label, user.id, 'output')}/aside_{item.pk}.txt"
                os.makedirs(os.path.dirname(os.path.join(settings.MEDIA_ROOT, rel)), exist_ok=True)
                with open(os.path.join(settings.MEDIA_ROOT, rel), 'w') as out:
                    out.write('first')
                model.objects.filter(pk=item.pk).update(**{field: rel}, **(
                    {'status': 'RUNNING'} if hasattr(item, 'status') else {}))
                model.objects.filter(pk=other.pk).update(**{field: rel})      # « Envoyer vers », a share

                def glue(card, ctx, field=field, rel=rel):
                    with open(os.path.join(settings.MEDIA_ROOT, rel), 'w') as out:
                        out.write('second')
                    return {'fields': {field: rel}}
                with self.subTest(app=app), \
                        mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
                    run_item_task(_task(), app_id=app, model=model, item_id=item.pk, process=glue)
                    checked.append(app)
                    pointed = getattr(model.objects.get(pk=other.pk), field).name
                    with open(os.path.join(settings.MEDIA_ROOT, pointed)) as source:
                        self.assertEqual('first', source.read(), 'the other card keeps what it received')
                    self.assertNotEqual(rel, pointed)
                    self.assertEqual(rel, getattr(model.objects.get(pk=item.pk), field).name)
        self.assertTrue(checked, 'no app on the skeleton declares a file result : nothing measured')

    def test_a_success_after_a_wait_keeps_no_trace_of_the_wait(self):
        """Vécu le 2026-11-11 : la card réussie disait encore « Installation … en cours » — le
        message d'une attente (`ServiceNotReady`) restait dans le champ d'erreur."""
        def glue(item, ctx):
            type(item).objects.filter(pk=item.pk).update(
                error_message='Installation de « X » en cours — nouvelle tentative dans 30 s (3/720)')
            return {}
        waiters = [(a, m) for a, m in _adopters() if any(f.name == 'error_message' for f in m._meta.fields)]
        self.assertTrue(waiters)
        for app, model in waiters:
            with self.subTest(app=app):
                self.assertEqual('', self._run(app, model, glue).error_message)

    def test_a_success_gives_the_element_a_revision_tied_to_the_produced_fact(self):
        """Marche 8a (`WAMA_COLLABORATION §7.1`): every result becomes a numbered revision of the
        element, attached to the `produit` fact of `RunOutcome` — one journal, not two — and
        carrying what the glue says was asked. A second success is revision 2 of the SAME item."""
        from wama.common.models import ItemRevision, RunOutcome
        for app, model in _adopters():
            with self.subTest(app=app):
                item = self._run(app, model, lambda item, ctx: {'instruction': 'plus court'})
                revisions = ItemRevision.objects.filter(
                    app=app, object_type=model.__name__, object_id=item.pk)
                self.assertEqual([1], [r.number for r in revisions])
                revision = revisions.get()
                self.assertEqual('plus court', revision.instruction)
                self.assertIsNotNone(revision.outcome, 'revision not tied to the journal')
                self.assertEqual('produit', revision.outcome.signal)
                self.assertTrue(RunOutcome.objects.filter(pk=revision.outcome_id,
                                                          object_id=item.pk).exists())

                from wama.common.utils.task_skeleton import run_item_task
                model.objects.filter(pk=item.pk).update(status='RUNNING')
                with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
                    run_item_task(_task(), app_id=app, model=model, item_id=item.pk,
                                  process=lambda item, ctx: {})
                self.assertEqual([2, 1], [r.number for r in ItemRevision.objects.filter(
                    app=app, object_type=model.__name__, object_id=item.pk)
                    .order_by('-number')])

    def test_a_revision_names_the_app_result_and_never_an_input(self):
        """The element's other files (its INPUTS) are not outputs — measured on the Writer's
        1st real revision, which named its reference document and not the document produced.
        What the app's detail spec names as its RESULT is one, even when the glue writes it itself
        without returning it (the Transcriber's text, reste 1 of `WAMA_COLLABORATION §7.2`)."""
        from django.db.models import FileField
        from wama.common.models import ItemRevision
        from wama.common.services.revisions import RESULT_DETAIL_KEYS
        from wama.common.utils.detail_registry import DetailRegistry
        for app, model in _adopters():
            file_fields = [f.name for f in model._meta.get_fields() if isinstance(f, FileField)]
            if not file_fields:
                continue
            spec = (DetailRegistry.get(app) or {}).get('spec') or {}
            named = set()
            for key in RESULT_DETAIL_KEYS:
                form = spec.get(key)
                named |= {form} if isinstance(form, str) else set(form or ()) if isinstance(form, list) else set()

            def glue(item, ctx, model=model, file_fields=file_fields):
                model.objects.filter(pk=item.pk).update(**{f: 'users/some.bin' for f in file_fields})
                return {}
            with self.subTest(app=app):
                item = self._run(app, model, glue)
                revision = ItemRevision.objects.get(app=app, object_type=model.__name__,
                                                    object_id=item.pk)
                self.assertEqual(sorted(named & set(file_fields)),
                                 sorted(r['field'] for r in revision.outputs
                                        if r.get('field') in file_fields))

    def test_a_date_the_glue_writes_is_a_fact_not_an_output(self):
        """Measured on 2026-11-30: 113 of the Transcriber's revisions fingerprinted `finished_at`
        (and the imager's `completed_at`) instead of the result."""
        from django.db.models import DateTimeField
        from django.utils import timezone
        from wama.common.models import ItemRevision
        for app, model in _adopters():
            dates = [f.name for f in model._meta.get_fields() if isinstance(f, DateTimeField)]
            if not dates:
                continue
            with self.subTest(app=app):
                item = self._run(app, model,
                                 lambda item, ctx, d=dates[0]: {'fields': {d: timezone.now()}})
                revision = ItemRevision.objects.get(app=app, object_type=model.__name__,
                                                    object_id=item.pk)
                self.assertNotIn(dates[0], [r.get('field') for r in revision.outputs])

    def _named_results(self):
        """`(app, model, {field: value})` of every adopter whose detail spec names a text or data result."""
        from django.db.models import FileField, IntegerField, JSONField
        from wama.common.services.revisions import _named_result_fields
        for app, model in _adopters():
            columns = {f.name: f for f in model._meta.concrete_fields}
            names = [n for n in _named_result_fields(app, model()) if n in columns
                     and not isinstance(columns[n], FileField)]
            if names:
                yield app, model, {n: ([{'text': n}] if isinstance(columns[n], JSONField)
                                       else 7 if isinstance(columns[n], IntegerField) else n) for n in names}

    def test_a_pass_keeps_no_content_by_itself(self):
        """Firm rule of 2026-12-03: « a new version at a relaunch is an explicit choice of the user, not
        the default ». A pass leaves its trace; a card without a version sees nothing of it."""
        from wama.common.services.revisions import revisions_of, versions_of
        checked = 0
        for app, model, values in self._named_results():
            checked += 1
            with self.subTest(app=app):
                item = self._run(app, model, lambda item, ctx, m=model, v=values: (
                    m.objects.filter(pk=item.pk).update(**v) and {}) or {})
                self.assertEqual(1, revisions_of(app, item).count())
                self.assertEqual([], versions_of(app, item))
        self.assertGreater(checked, 0, 'no adopter names a text result')

    def test_a_version_the_user_keeps_is_read_again_after_a_relaunch(self):
        """`keep_version` before a relaunch: the whole result of the former pass, its data included, is
        shown by `item_at` — with the settings of THAT pass —, and deleting it leaves the card as it was."""
        from wama.common.services.revisions import delete_version, item_at, keep_version, versions_of
        from wama.common.utils.task_skeleton import run_item_task
        checked = 0
        for app, model, values in self._named_results():
            checked += 1

            def write(item, ctx, m=model, v=values):
                m.objects.filter(pk=item.pk).update(**v)
                return {}

            def wipe(item, ctx, m=model, v=values):
                m.objects.filter(pk=item.pk).update(
                    **{n: [{'text': 'new'}] if isinstance(x, list) else 1 if isinstance(x, int) else 'new'
                       for n, x in v.items()})
                return {}
            with self.subTest(app=app):
                item = self._run(app, model, write)
                item = model.objects.get(pk=item.pk)
                kept = keep_version(app, item, user=item.user)
                model.objects.filter(pk=item.pk).update(status='RUNNING')
                with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
                    run_item_task(_task(), app_id=app, model=model, item_id=item.pk, process=wipe)
                live = model.objects.get(pk=item.pk)
                self.assertEqual([kept.number], [r.number for r in versions_of(app, live)])
                shown = item_at(app, live, kept.number)
                self.assertEqual(values, {n: getattr(shown, n) for n in values})
                self.assertNotEqual(values, {n: getattr(live, n) for n in values})
                with self.assertRaises(RuntimeError):
                    shown.save()
                delete_version(app, live, kept.number)
                self.assertEqual([], versions_of(app, live))
                with self.assertRaises(LookupError):
                    item_at(app, live, kept.number)
        self.assertGreater(checked, 0, 'no adopter names a text result')

    def test_the_page_and_the_assistant_keep_show_and_delete_a_version(self):
        """The common routes and their twin tools (2026-12-03), for every app: a card without a version
        says nothing of versions; a kept one is listed with the card's infos and read by the common
        preview and infos at `?version=N`; only who may edit the card keeps or deletes."""
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from wama.tool_api import (delete_item_version, get_item_detail, get_item_preview,
                                   keep_item_version, list_item_versions)
        stranger = get_user_model().objects.create_user('versions_stranger', password='x')
        # The app access of the account is another contract's matter.
        access = mock.patch('wama.tool_api._refus_app', return_value=None)
        access.start()
        self.addCleanup(access.stop)
        for app, model, values in self._named_results():
            with self.subTest(app=app):
                item = self._run(app, model, lambda item, ctx, m=model, v=values: (
                    m.objects.filter(pk=item.pk).update(**v) and {}) or {})
                detail = reverse('common:unified_detail', args=[app, item.pk])
                preview = reverse('common:unified_preview', args=[app, item.pk])
                keep = reverse('common:api_card_version_keep', args=[app, item.pk])
                self.client.force_login(item.user)
                self.assertNotIn('versions', self.client.get(detail).json())
                self.assertEqual(404, self.client.get(preview + '?version=1').status_code)
                self.client.force_login(stranger)
                self.assertEqual(404, self.client.post(keep).status_code)
                self.assertIn('error', keep_item_version(stranger, app, item.pk))

                self.client.force_login(item.user)
                number = self.client.post(keep).json()['kept']
                model.objects.filter(pk=item.pk).update(status='RUNNING')
                self.assertEqual(409, self.client.post(keep).status_code, 'a result being rewritten')
                shown = self.client.get(f'{detail}?version={number}').json()
                self.assertEqual([number], [v['number'] for v in shown['versions']['rows']])
                self.assertEqual((str(number), True, keep), (
                    shown['versions']['shown'], shown['versions']['editable'], shown['versions']['url']))
                self.assertEqual('SUCCESS', shown['status'])
                seen = self.client.get(f'{preview}?version={number}&side=output').json()
                self.assertEqual((number, False), (seen['version'], seen['sides']['during_capable']))
                self.assertEqual([], [d['url'] for d in seen['sides']['downloads']
                                      if not d['url'].endswith(f'&version={number}')])

                rows = list_item_versions(item.user, app, item.pk)
                self.assertEqual([number], [v['number'] for v in rows['versions']], rows)
                self.assertNotIn('error', get_item_detail(item.user, app, item.pk, version=number))
                self.assertEqual(number, get_item_preview(
                    item.user, app, item.pk, side=seen['side'], version=number).get('version'))
                self.assertTrue(delete_item_version(item.user, app, item.pk, number)['awaiting_confirmation'])
                gone = self.client.post(reverse('common:api_card_version_delete', args=[app, item.pk, number]))
                self.assertEqual([], gone.json()['versions'])
                self.assertNotIn('versions', self.client.get(detail).json())

    def test_a_repeated_batch_plays_each_pass_for_the_whole_lot_before_the_next(self):
        """« Repeat N times » (Fabien, 2026-12-04), by the ▶ of the batch of every app — and since step 5
        of the batch scheduler (`ROUTE §10.6` 4.5, 2026-12-14) a pass is a unit of the LOT: a card that
        has finished pass n waits, shown running, until every card of the lot has finished it; then the
        next pass leaves for all of them, each pass kept as a version when the gesture asks it (the
        default). The count lives in the revisions: the note of a pass may be gone, nothing is lost.
        Only the last pass ends a card; a stop, a failure or an ordinary launch takes one card out of
        the repetition, and the others go on."""
        from django.contrib.auth import get_user_model
        from django.core.cache import cache
        from wama.accounts.models import UserProfile
        from wama.common.services import batch_plan, revisions
        from wama.common.tests.tests_queue_delete_contract import _lot_de
        from wama.common.utils import process_control
        from wama.common.utils.batch_views import element_declaration
        from wama.common.utils.item_views import declaration_for, start_one_item
        from wama.common.utils.process_control import MAX_PASSES, passes_of
        from wama.common.utils.progress_views import make_progress_views
        from wama.common.utils.task_skeleton import run_item_task
        from wama.tool_api import _call_view, delete_item, launch_batch, stop_item
        access = mock.patch('wama.tool_api._refus_app', return_value=None)
        access.start()
        self.addCleanup(access.stop)
        checked = 0
        for app, model in _adopters():
            views = (element_declaration(model) or {}).get('batch_views') or {}
            declared = declaration_for(model)
            if 'batch_start' not in views or declared is None:
                continue
            user = get_user_model().objects.create_user(f'passes_{app}', password='x')
            lot, (item, other) = _lot_de(model, user, 2)
            # What some apps ask before they launch a card (an output format…) is another contract's matter.
            model.objects.filter(pk__in=[item.pk, other.pk]).update(
                status='SUCCESS', **({'output_format': 'x'} if hasattr(item, 'output_format') else {}))
            versions = revisions.carries_versions(model)
            sent = mock.Mock(side_effect=lambda *a, **k: mock.Mock(id=f'task-{sent.call_count}'))
            progress = make_progress_views(work_model=model, app_id=app)['progress']

            def run(card, process=lambda i, ctx: {}):
                card = model.objects.get(pk=card.pk)
                task = _task()
                task.request.id = card.task_id
                run_item_task(task, app_id=app, model=model, item_id=card.pk, process=process)
                return model.objects.get(pk=card.pk)

            def shown(card):
                told = _call_view(user, progress, [card.pk], method='get')[1]
                return told['status'], told.get('passes')

            def number(card):
                return passes_of(model.objects.get(pk=card.pk), app).get('number')

            with self.subTest(app=app), mock.patch('celery.app.task.Task.delay', sent), \
                    mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                    mock.patch('wama.common.utils.task_skeleton._notify') as notified, \
                    mock.patch('wama.common.utils.task_skeleton._place_outputs') as placed, \
                    mock.patch('wama.common.services.revisions.keep_version') as kept:
                checked += 1
                for wrong in (0, MAX_PASSES + 1, 'x'):
                    self.assertEqual(400, _call_view(user, views['batch_start'], [lot.pk],
                                                     data={'passes': wrong})[0])
                self.assertEqual(0, sent.call_count)
                done = launch_batch(user, app, lot.pk, passes=3)
                self.assertEqual((3, versions, {item.pk, other.pk}), (
                    done.get('passes'), done.get('keep_versions'), set(done.get('ids') or ())), done)

                for current in (1, 2):
                    waiting = run(item)
                    # Pass n done, the other card still in it: the card waits, nothing is sent, nobody
                    # is told — and the page goes on following it, even once the note of its pass is
                    # gone (the count is in its revision).
                    self.assertEqual(('SUCCESS', 2 * current, 0), (waiting.status, sent.call_count,
                                                                    notified.call_count))
                    cache.delete(process_control._passes_key(model, item.pk))
                    self.assertEqual(('RUNNING', {'number': current, 'total': 3}), shown(waiting))
                    run(other)
                    # The last card of the lot has finished the pass: the next one leaves for both.
                    self.assertEqual(2 * current + 2, sent.call_count)
                    self.assertEqual([('RUNNING', current + 1)] * 2,
                                     [(model.objects.get(pk=c.pk).status, number(c)) for c in (item, other)])
                # The last pass ends each card, as a single run ends it.
                self.assertEqual(('SUCCESS', 1, 1), (run(item).status, notified.call_count, placed.call_count))
                self.assertEqual(('SUCCESS', 2, 2, 6), (run(other).status, notified.call_count,
                                                        placed.call_count, sent.call_count))
                self.assertEqual(('SUCCESS', None), shown(item))
                self.assertEqual([3, 3], [revisions.revisions_of(app, c).count() for c in (item, other)])
                # Each pass of each card kept as a version, in the name of who asked — the versions of
                # the cards switched on by the gesture.
                self.assertEqual(6 if versions else 0, kept.call_count)
                self.assertTrue(all(call.kwargs.get('user') == user for call in kept.call_args_list))
                if versions:
                    self.assertTrue(revisions.versions_on(app, model.objects.get(pk=item.pk)))

                # A stop between two passes takes the card out; the other one goes on alone.
                launch_batch(user, app, lot.pk, passes=2)
                run(item)
                self.assertEqual('SUCCESS', stop_item(user, app, item.pk).get('status'))
                self.assertEqual(('SUCCESS', None), shown(item))
                before = sent.call_count
                run(other)
                self.assertEqual((before + 1, 2, None), (sent.call_count, number(other), number(item)))
                run(other)
                # A failure takes the card out as well, and an ordinary launch: the other goes on.
                launch_batch(user, app, lot.pk, passes=2)

                def broken(_item, _ctx):
                    raise RuntimeError('engine down')
                self.assertEqual(('FAILURE', {}), (run(item, broken).status, passes_of(item, app)))
                before = sent.call_count
                run(other)
                self.assertEqual((before + 1, 2), (sent.call_count, number(other)))
                run(other)
                model.objects.filter(pk=item.pk).update(status='SUCCESS')
                launch_batch(user, app, lot.pk, passes=2)
                run(item)
                start_one_item(declared, item.pk, user=user)
                self.assertEqual(None, number(item), 'an ordinary launch is one pass')
                before = sent.call_count
                run(other)
                self.assertEqual((before + 1, 2), (sent.call_count, number(other)))
                run(other)
                run(item)

                # Two cards finishing together: the success of the second is written, its call to the
                # scheduler not made yet. An issue of the lot in between does not relaunch it (its pass
                # would not be kept, and the card would end in the middle of the repetition); its own
                # call keeps its pass and sends the next one for both.
                launch_batch(user, app, lot.pk, passes=2)
                run(item)
                with mock.patch.object(batch_plan, 'repetition_issue', return_value=''):
                    run(other)
                before, kept_before = sent.call_count, kept.call_count
                batch_plan.card_issue(model.objects.get(pk=item.pk), app, 'ended')
                self.assertEqual(before, sent.call_count, 'relaunched before its issue was taken')
                batch_plan.repetition_issue(model.objects.get(pk=other.pk), app, 'success')
                self.assertEqual((before + 2, kept_before + (1 if versions else 0), 2, 2),
                                 (sent.call_count, kept.call_count, number(item), number(other)))
                run(item), run(other)

                # A worker killed between a success and the scheduler: nothing moves any more, the
                # cards show their result — and the page of the queue resumes the repetition.
                launch_batch(user, app, lot.pk, passes=2)
                run(item)
                with mock.patch.object(batch_plan, 'repetition_issue', return_value=''):
                    run(other)
                for card in (item, other):
                    cache.delete(process_control._passes_key(model, card.pk))
                self.assertEqual([('SUCCESS', None)] * 2, [shown(c) for c in (item, other)])
                before = sent.call_count
                self.assertEqual(1, batch_plan.resume_repetitions(model, user))
                self.assertEqual((before + 2, 2, 2), (sent.call_count, number(item), number(other)))
                run(item), run(other)

                # The next pass cannot be sent: the card waits, and nobody is told it is done.
                launch_batch(user, app, lot.pk, passes=2)
                run(item)
                told_before = notified.call_count
                with mock.patch('celery.app.task.Task.delay', side_effect=OSError('broker down')):
                    self.assertEqual('PENDING', run(other).status)
                self.assertEqual((told_before, None), (notified.call_count, number(other)))
                self.assertEqual('PENDING', model.objects.get(pk=item.pk).status)

                # More passes kept as versions than the owner's limit leaves: refused, and why.
                model.objects.filter(pk__in=[item.pk, other.pk]).update(status='SUCCESS')
                UserProfile.objects.filter(user=user).update(kept_versions=2)
                before = sent.call_count
                beyond = launch_batch(user, app, lot.pk, passes=3)
                if versions:
                    self.assertIn('limite de versions gardées est de 2', beyond.get('error', ''), beyond)
                    self.assertEqual(before, sent.call_count)
                    done = launch_batch(user, app, lot.pk, passes=3, keep_versions=False)
                    self.assertEqual((3, False), (done.get('passes'), done.get('keep_versions')), done)
                else:
                    self.assertEqual((3, False), (beyond.get('passes'), beyond.get('keep_versions')), beyond)

                # A card deleted while the lot waits on it: the lot goes on without it.
                run(item)
                before = sent.call_count
                self.assertTrue(delete_item(user, app, other.pk).get('deleted'))
                self.assertEqual((before + 1, 2), (sent.call_count, number(item)))
        self.assertGreater(checked, 5, 'no batch to repeat')

    def test_what_ends_a_card_outside_its_task_names_the_surface_of_its_model(self):
        """A stop, a reconciliation or a deletion speaks of a card outside its task: the app it names is
        the one its revisions and its launch are written under — the surface that declares its model, not
        its label (`DetailRegistry.surface_or_label`, 2026-12-14: the lot of such a card was never resumed)."""
        from wama.common.services import batch_plan
        from wama.common.utils.detail_registry import DetailRegistry
        differing = [(name, entry['model']) for name, entry in sorted(DetailRegistry._registry.items())
                     if entry.get('model') is not None and DetailRegistry.surface_of(entry['model']) == name
                     and name != entry['model']._meta.app_label]
        self.assertTrue(differing, 'no surface whose label differs: the case is not exercised')
        from wama.common.models import JOB_AWAITING_RESOURCES
        from wama.common.utils import task_skeleton
        for name, model in differing:
            with self.subTest(surface=name), mock.patch.object(batch_plan, 'card_issue') as issue:
                batch_plan.card_left(model(pk=1))
                self.assertEqual(name, issue.call_args.args[1])
            # The reconciliation of a card that yielded reads its launch where the skeleton wrote it:
            # under the label it read another card's (2026-12-14, second review).
            card = model(pk=1)
            card.status, card.task_id = JOB_AWAITING_RESOURCES, 'task-1'
            card.error_message = batch_plan.WAITING_PREFIX + ' x'
            with self.subTest(surface=name, reader='wait_lost'), \
                    mock.patch.object(task_skeleton, 'open_launch', return_value=('task-1', {})) as read:
                self.assertFalse(batch_plan.wait_lost(card))
                self.assertEqual(name, read.call_args.args[0])

    def test_a_relaunch_that_starts_before_the_previous_task_is_over_is_played(self):
        """Two workers, one card: the next pass (or a confirmed relaunch) starts while the previous task is
        still closing. A lock of the app that skips it leaves the card running for ever (anonymizer,
        2026-12-05) — the common skeleton alone decides."""
        from django.contrib.auth import get_user_model
        from wama.common.utils.item_views import declaration_for
        checked = 0
        for app, model in _adopters():
            declared = declaration_for(model)
            if declared is None:
                continue
            item = _instance(model, get_user_model().objects.create_user(f'overlap_{app}', password='x'))
            task, played = declared.task_of(item), []

            def start(name):
                task.push_request(id=name, retries=0, delivery_info={})
                try:
                    task.run(item.pk)
                finally:
                    task.pop_request()

            def skeleton(bound, **kwargs):
                played.append(bound.request.id)
                if len(played) == 1:
                    start('the-relaunch')
            with self.subTest(app=app), \
                    mock.patch('wama.common.utils.task_skeleton.run_item_task', side_effect=skeleton):
                start('the-old-task')
                self.assertEqual(['the-old-task', 'the-relaunch'], played)
                checked += 1
        self.assertGreater(checked, 5, 'no task to overlap')

    def test_the_infos_of_every_surface_answer_to_its_revisions(self):
        """A surface (an app, or one of its domains) and the app id its tasks record under must name the
        same card: the routes address a version by the surface."""
        import ast
        from pathlib import Path
        from wama.common.utils.preview_registry import PreviewRegistry
        for app, _model in _adopters():
            for path in Path('wama', app).glob('*.py'):
                for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
                    if not (isinstance(node, ast.Call) and getattr(node.func, 'id', '') == 'run_item_task'):
                        continue
                    given = {k.arg: k.value for k in node.keywords}
                    if isinstance(given.get('app_id'), ast.Constant) and isinstance(given.get('model'), ast.Name):
                        surface = PreviewRegistry.get_model(given['app_id'].value)
                        with self.subTest(path=str(path), app_id=given['app_id'].value):
                            self.assertEqual(given['model'].id, surface and surface.__name__)

    def test_the_fingerprint_a_process_gives_of_its_output_is_kept_in_the_revision(self):
        """A result that is not one field (a transcript's text AND its speaker turns) is known by
        the fingerprint its glue already gives to make the downstream stale."""
        from wama.common.models import ItemRevision
        from wama.common.services.revisions import PROCESS_KEY
        for app, model in _adopters():
            with self.subTest(app=app):
                item = self._run(app, model, lambda item, ctx: {'output_fingerprint': 'f' * 64})
                revision = ItemRevision.objects.get(app=app, object_type=model.__name__,
                                                    object_id=item.pk)
                kept = [r for r in revision.outputs if PROCESS_KEY in r]
                self.assertEqual(['f' * 64], [r['sha256'] for r in kept])
                self.assertNotIn('field', kept[0])

    def test_a_failure_gives_no_revision(self):
        """A revision is a state a RESULT gave; a failure produced none."""
        from wama.common.models import ItemRevision

        def glue(item, ctx):
            raise RuntimeError('pas de résultat')
        for app, model in _adopters():
            with self.subTest(app=app):
                item = self._run(app, model, glue)
                self.assertFalse(ItemRevision.objects.filter(
                    app=app, object_type=model.__name__, object_id=item.pk).exists())

    def test_an_element_with_a_reference_is_measured_once_it_is_a_success(self):
        """The measurement against the reference reads a FINISHED element. Until 2026-09-29 the
        transcriber measured inside its glue, before the skeleton set SUCCESS: its result reader
        refused the element, and no transcription measured itself — silently, for four days."""
        from wama.common.services.result_evaluation import evaluation_spec
        measured = []
        adopters = [(a, m) for a, m in _adopters() if evaluation_spec(a) is not None]
        self.assertTrue(adopters, 'no skeleton adopter declares an evaluation')
        for app, model in adopters:
            spec = evaluation_spec(app)

            def glue(item, ctx, model=model, field=spec.reference_field):
                model.objects.filter(pk=item.pk).update(**{field: 'reference.srt'})
                return {}
            with self.subTest(app=app), mock.patch(
                    'wama.common.services.result_evaluation.evaluate',
                    side_effect=lambda surface, item: measured.append(
                        (surface, item.status)) or []):
                self._run(app, model, glue)
                self.assertIn((app, 'SUCCESS'), measured)

    def test_an_output_placed_by_the_context_lands_in_the_owner_s_output_folder(self):
        """`ctx.output_place` (2026-10-21) : the file of a process output — the app's output folder
        at the owner's home, the common naming rule, the card's id in the name. Written by the
        composer, copied by every glue that stored a file ; the app is the one that RUNS."""
        import os
        import shutil
        import tempfile
        from django.test import override_settings
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        for app, model in _adopters():
            placed = {}

            def glue(item, ctx, placed=placed):
                placed['rel'], placed['abs'] = ctx.output_place('.txt', nature='probe')
                with open(placed['abs'], 'w', encoding='utf-8') as handle:
                    handle.write('x')
                return {}
            with self.subTest(app=app), override_settings(MEDIA_ROOT=tmp):
                item = self._run(app, model, glue)
                self.assertEqual(f'users/{item.user_id}/{app}/output/probe{item.pk}.txt',
                                 placed['rel'])
                self.assertTrue(os.path.isfile(os.path.join(tmp, placed['rel'])))

    def test_an_output_place_takes_the_variants_the_glues_wrote_by_hand(self):
        """Measured when porting the glues (2026-10-22) : a sub-folder per nature (the imager's
        `output/image`), a series (its images, `_<i>` only when there are several), and the FILE
        family without the card's id (the enhancer's names do not change)."""
        import shutil
        import tempfile
        from django.test import override_settings
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        app, model = _adopters()[0]
        placed = []

        def glue(item, ctx):
            placed.append(ctx.output_place('.png', model='m', folder='output/image',
                                           index=2, total=3)[0])
            placed.append(ctx.output_place('.png', model='m', folder='output/image',
                                           index=1, total=1)[0])
            placed.append(ctx.output_place('', model='m', source_name='dir/Réunion.wav',
                                           card_id=False)[0])
            return {}
        with override_settings(MEDIA_ROOT=tmp):
            item = self._run(app, model, glue)
        from wama.common.utils.output_naming import output_tag
        tag, home = output_tag(app), f'users/{item.user_id}/{app}'
        self.assertEqual([f'{home}/output/image/{tag}{item.pk}_m_2.png',
                          f'{home}/output/image/{tag}{item.pk}_m.png',
                          f'{home}/output/Réunion_{tag}_m.wav'], placed)

    def test_no_glue_composes_its_output_place_by_hand(self):
        """A glue (a function given `ctx`) places its output by `ctx.output_place` — not by
        `compose_output_name` and a folder of its own, the copy each glue made of the composer's
        `_output_place` (2026-10-22 : anonymizer, converter, avatarizer, enhancer, imager,
        synthesizer, the generated glue). The one left is declared, with its reason."""
        import ast
        from pathlib import Path
        from django.conf import settings
        allowed = {
            # Placed NEXT TO the copy the output brick hands it (`output_process.output_step`,
            # `apply`) : the brick decides where an output's transformation lives.
            ('wama/avatarizer/workers.py', '_restore_face'),
        }
        found = set()
        for folder in ('wama', 'wama_lab', 'wama_data'):
            for path in sorted((Path(settings.BASE_DIR) / folder).rglob('*.py')):
                rel = path.relative_to(settings.BASE_DIR).as_posix()
                if '/tests' in rel or '/migrations/' in rel or any(
                        part.endswith('_01') for part in path.parts):
                    continue
                try:
                    tree = ast.parse(path.read_text(encoding='utf-8'))
                except (SyntaxError, UnicodeDecodeError):
                    continue
                for node in ast.walk(tree):
                    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or 'ctx' not in [
                            a.arg for a in node.args.args + node.args.kwonlyargs]:
                        continue
                    if any(isinstance(c, ast.Call) and (getattr(c.func, 'id', None) or getattr(
                            c.func, 'attr', None)) == 'compose_output_name' for c in ast.walk(node)):
                        found.add((rel, node.name))
        self.assertEqual(set(), found - allowed, 'a glue composes its output place by hand')
        self.assertEqual(set(), allowed - found, 'an exemption no longer needed')

    def test_a_glue_that_raises_ends_in_failure_with_its_message(self):
        def glue(item, ctx):
            raise RuntimeError('panne du contrat')
        for app, model in _adopters():
            with self.subTest(app=app):
                item = self._run(app, model, glue)
                self.assertEqual('FAILURE', item.status)
                message = getattr(item, 'error_message', None)
                if message is not None:
                    self.assertIn('panne du contrat', message)

    def test_a_failure_names_the_models_at_fault_and_its_class(self):
        """2026-12-25, décision 2 de Fabien (« conserver la connaissance des échecs pour ajouter une
        mesure de nombre d'échecs des modèles ») : the `echec` fact names the models of the step that
        FAILED, by the rule of its line (`_executed_models`, second fresh review of the same day — a
        failure that also named the steps already done charged them with an error that was not
        theirs) : those the failed step loaded if it does NOT employ the card's model, else the card's
        model ; a secondary model loaded by a step that employs it does not take its place. And it
        carries the class of the failure (`failure_class`)."""
        from types import SimpleNamespace

        from wama.common.utils.task_skeleton import _failure
        own = SimpleNamespace(step_models=['ollama:a', 'ollama:b'], model_key='ollama:card',
                              step_uses_card_model=False, launch='task-1')
        # The fact carries its LAUNCH : the lot's take-up reads the failure of the current launch only.
        self.assertEqual((['ollama:a', 'ollama:b'], {'erreur': 'HTTP 503 : surcharge', 'classe': 'transient',
                                                     'lancement': 'task-1'}),
                         _failure(own, '', 'HTTP 503 : surcharge'))
        secondary = SimpleNamespace(step_models=['ollama:lang'], model_key='ollama:card',
                                    step_uses_card_model=True)
        models, detail = _failure(secondary, 'duree_max', 'trop long')
        self.assertEqual((['ollama:card'], 'duree_max', 'unknown'),
                         (models, detail['erreur'], detail['classe']))
        # A step of its own that failed before loading anything names nobody — never the card's model.
        self.assertIsNone(_failure(SimpleNamespace(step_models=[], model_key='ollama:card',
                                                   step_uses_card_model=False), '', 'x')[0])
        self.assertIsNone(_failure(SimpleNamespace(step_models=[], model_key=None), '', 'x')[0])
        # Third fresh review : an app that does not hand its card model to the skeleton (the Reader
        # names it by `ensure_model`) — the step employs it, the failure names what it loaded, as its
        # success does ; the models of the steps ALREADY rendered go to `servis` (no fault of theirs).
        reader = SimpleNamespace(step_models=['reader:ocr', 'ollama:lang'], model_key=None,
                                 step_uses_card_model=True, served=['ollama:plan', 'reader:ocr'])
        models, detail = _failure(reader, '', 'HTTP 503')
        self.assertEqual((['reader:ocr'], ['ollama:plan']), (models, detail.get('servis')))

    def test_a_run_names_the_models_of_each_step_it_played(self):
        """The `produit` fact names the union of what each PLAYED step employed, by the rule of its
        line (`_executed_models`) : a step that read without a model (`no_model`, the native text of a
        PDF) names nobody, even when the next step declares nothing — the card's model was named
        there before (second fresh review of 2026-12-25) ; a step that employs the card's model names
        it ; a step of its own names what it loaded."""
        from types import SimpleNamespace

        from wama.common.utils.task_skeleton import _executed_models
        pipeline = SimpleNamespace(employs_card_model=lambda spec: spec.uses_card)
        reads, formats = SimpleNamespace(uses_card=True), SimpleNamespace(uses_card=False)
        ctx = SimpleNamespace(step_models=[])
        self.assertEqual([], _executed_models({'no_model': True}, ctx, reads, pipeline, 'ocr'))
        self.assertEqual(['ocr'], _executed_models({}, ctx, reads, pipeline, 'ocr'))
        self.assertEqual([], _executed_models({'label': 'natif'}, ctx, formats, pipeline, 'ocr'))
        self.assertEqual(['llm'], _executed_models({'models': ['llm']}, ctx, formats, pipeline, 'ocr'))
        self.assertEqual(['llm'], _executed_models({}, SimpleNamespace(step_models=['llm']), formats,
                                                   pipeline, 'ocr'))
        # Without a pipeline : what the glue returns, else the card's model ; none on a path without one.
        self.assertEqual(['x'], _executed_models({'models': ['x']}, ctx, None, None, 'card'))
        self.assertEqual(['card'], _executed_models({}, ctx, None, None, 'card'))
        self.assertEqual([], _executed_models({'no_model': True}, ctx, None, None, 'card'))

        seen = {}

        def glue(item, ctx):
            seen['card'] = ctx.model_key
            ctx.step_models.append('ollama:lang')   # a secondary model its step loads (`ensure_model`)
            raise RuntimeError('panne du contrat')

        def quiet(item, ctx):
            ctx.step_models.append('ollama:lang')   # the same secondary load
            return {}                               # a success that declares no model
        from wama.common.models import RunOutcome
        for app, model in _adopters()[:1]:
            item = self._run(app, model, glue)
            fact = RunOutcome.objects.filter(signal='echec', object_id=item.pk).latest('occurred_at')
            # The card's model ; without one handed to the skeleton, what the step loaded.
            self.assertEqual([seen['card']] if seen['card'] else ['ollama:lang'],
                             list(fact.model_keys or []))
            self.assertEqual('unknown', fact.detail.get('classe'))
            self.assertIn('panne du contrat', fact.detail.get('erreur'))
            # The same card, succeeding without declaring a model, names the same model.
            done = self._run(app, model, quiet)
            produced = RunOutcome.objects.filter(signal='produit', object_id=done.pk).latest('occurred_at')
            self.assertEqual(list(fact.model_keys or []), list(produced.model_keys or []))

    def test_every_task_gives_the_card_back_what_its_computation_held(self):
        """2026-12-16 : a card of the Enhancer ended in « CUDA out of memory » and the GPU worker
        kept 22 GB with no task running — the card stayed full for everyone. Every step empties the CUDA
        cache of the process at its end (2026-12-28 : 13.4 GB kept 48 min after successes, sixteen cards
        refused meanwhile), and a failure once more, when the error that held it is let go."""
        from wama.common.utils.task_skeleton import TaskTimeLimitExceeded

        def broken(item, ctx):
            raise RuntimeError('CUDA out of memory')

        def too_long(item, ctx):
            # The computation stopped at the maximum duration holds what it held as well.
            raise TaskTimeLimitExceeded(60)
        for app, model in _adopters():
            with self.subTest(app=app), mock.patch(
                    'wama.common.services.resource_governor.release_cached_vram') as release:
                self._run(app, model, broken)
                self.assertEqual(2, release.call_count, 'the step, then the error let go')
                self._run(app, model, lambda item, ctx: {})
                self.assertEqual(3, release.call_count, 'a success left the cache full')
                self._run(app, model, too_long)
                self.assertEqual(5, release.call_count, 'the maximum duration left the cache full')

    def test_the_cache_is_emptied_only_where_cuda_was_started(self):
        """The release never imports torch, and does nothing in a process that never started
        CUDA (a worker of the default queue) ; where CUDA runs, the free blocks go back."""
        import sys
        from types import SimpleNamespace

        import contextlib

        from wama.common.services.resource_governor import release_cached_vram
        emptied, current = [], []

        @contextlib.contextmanager
        def device(index):
            current.append(index)
            yield
        cuda = SimpleNamespace(is_initialized=lambda: False, device_count=lambda: 2, device=device,
                               empty_cache=lambda: emptied.append(current[-1]))
        with mock.patch.dict(sys.modules, {'torch': None}):
            self.assertFalse(release_cached_vram())
        with mock.patch.dict(sys.modules, {'torch': SimpleNamespace(cuda=cuda)}):
            self.assertFalse(release_cached_vram())
            self.assertEqual([], emptied)
            cuda.is_initialized = lambda: True
            self.assertTrue(release_cached_vram())
            self.assertEqual([0, 1], emptied, 'every GPU of the process is emptied')
            if sys.platform == 'linux':
                self.assertLess(self._ram_kept_after(release_cached_vram), 30, 'Mo of RAM freed and still held')

    @staticmethod
    def _ram_kept_after(release) -> float:
        """2026-12-30: a process that unloaded a model kept 11 Go the C library held for itself. 150 Mo freed under a block
        still in use, then `release`: the Mo the process still holds of them."""
        import ctypes
        libc = ctypes.CDLL(None)
        libc.malloc.restype, libc.malloc.argtypes, libc.free.argtypes = ctypes.c_void_p, [ctypes.c_size_t], [ctypes.c_void_p]

        def held():
            with open('/proc/self/statm') as handle:
                return int(handle.read().split()[1]) * 4096 / 2 ** 20
        release()
        before, size = held(), 100_000
        blocks = [libc.malloc(size) for _ in range(1500)]
        for block in blocks:
            ctypes.memset(block, 1, size)
        for block in blocks[:-1]:
            libc.free(block)
        release()
        kept = held() - before
        libc.free(blocks[-1])
        return kept

    def test_every_cache_release_of_the_model_manager_goes_through_the_governor(self):
        """Revérification of 2026-12-16 : the release after unloading, the « Clear GPU » button and
        the cleaner each emptied the cache their own way, next to the governor's gesture."""
        from wama.model_manager.services.memory_cleaner import WAMAMemoryCleaner
        from wama.model_manager.services.memory_manager import MemoryManager
        torch = mock.MagicMock()
        torch.cuda.is_available.return_value = True
        with mock.patch('wama.common.services.resource_governor.release_cached_vram') as release, \
                mock.patch.dict('sys.modules', {'torch': torch}), \
                mock.patch.object(MemoryManager, '_unload_all_backends'), \
                mock.patch('wama.common.backends.base.unload_live_backends', return_value=0):
            MemoryManager.release_vram()                 # nothing to unload : its empty blocks still go
            MemoryManager.clear_gpu_memory()
            WAMAMemoryCleaner.clear_gpu_cache(mock.Mock())
        self.assertEqual(3, release.call_count)
        torch.cuda.empty_cache.assert_not_called()


class _Redelivered(Exception):
    """What the stand-in task raises in place of Celery's `Retry`."""


class ServiceNotReadyContractTest(TestCase):
    """A glue whose SERVICE is not ready yet (the TTS service still loading) is not a failure:
    the skeleton gives the worker back and has the task delivered again — extracted on 2026-10-03
    from the synthesizer and the avatarizer, which each held this policy around `self.retry()`."""

    def _run(self, app, model, retry, glue=None):
        from django.contrib.auth import get_user_model
        from wama.common.utils.task_skeleton import run_item_task
        user = get_user_model().objects.create_user(f'not_ready_{app}_{id(retry)}', password='x')
        item = _instance(model, user)
        model.objects.filter(pk=item.pk).update(status='RUNNING')
        task = _task()
        task.retry = staticmethod(retry)
        glue = glue or _glue_that_waits
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            try:
                run_item_task(task, app_id=app, model=model, item_id=item.pk, process=glue)
            except _Redelivered as again:
                return model.objects.get(pk=item.pk), again
        return model.objects.get(pk=item.pk), None

    def test_the_task_is_delivered_again_and_the_card_stays_running_saying_it_waits(self):
        asked = {}

        def retry(**kw):
            asked.update(kw)
            return _Redelivered()
        for app, model in _adopters()[:2]:
            with self.subTest(app=app):
                item, again = self._run(app, model, retry)
                self.assertIsNotNone(again, 'the worker was not given back')
                # Les attentes se comptent dans la mémoire du lancement (marche 4, 2026-12-14) :
                # la re-livraison part sans borne Celery, la tâche renonce au-delà de `max_attempts`.
                from wama.common.utils.task_skeleton import WAIT_RETRIES_UNLIMITED
                self.assertEqual({'countdown': 10, 'max_retries': WAIT_RETRIES_UNLIMITED}, asked)
                self.assertEqual('RUNNING', item.status, 'waiting for a service is not a failure')
                message = getattr(item, 'error_message', None)
                if message is not None:
                    self.assertIn('Service TTS en chargement', message)
                    self.assertIn('1/60', message)

    def test_a_wait_inside_another_environment_is_a_wait_here(self):
        """Step 7: a glue run by the service of another environment that waits (a model the route
        installs) gives the worker back exactly as if it had run here."""
        asked = {}

        def retry(**kw):
            asked.update(kw)
            return _Redelivered()
        app, model = _adopters()[0]
        with _in_another_environment():
            item, again = self._run(app, model, retry, glue=_glue_that_waits)
        self.assertIsNotNone(again, 'the worker was not given back')
        # Les attentes se comptent dans la mémoire du lancement (marche 4, 2026-12-14) :
        # la re-livraison part sans borne Celery, la tâche renonce au-delà de `max_attempts`.
        from wama.common.utils.task_skeleton import WAIT_RETRIES_UNLIMITED
        self.assertEqual({'countdown': 10, 'max_retries': WAIT_RETRIES_UNLIMITED}, asked)
        self.assertEqual('RUNNING', item.status)

    def test_past_the_last_attempt_the_failure_is_stated(self):
        from celery.exceptions import MaxRetriesExceededError
        app, model = _adopters()[0]
        item, again = self._run(app, model, lambda **kw: MaxRetriesExceededError("Can't retry"))
        self.assertIsNone(again)
        self.assertEqual('FAILURE', item.status)
        message = getattr(item, 'error_message', None)
        if message is not None:
            self.assertIn('non disponible après 10 minutes', message)


# ── A glue whose model runs in ANOTHER environment (derived, `model_environment`, step 7) ───────
# The glues below are module functions: the service of the environment imports them by their path.

#: What the glue saw, read by the test after the task.
SEEN_THERE = {}


def _glue_that_waits(element, ctx):
    from wama.common.utils.task_skeleton import ServiceNotReady
    raise ServiceNotReady('Service TTS en chargement', countdown=10, max_attempts=60,
                          gave_up='Service TTS non disponible après 10 minutes')


def _glue_seen_there(element, ctx):
    from wama.common.services import environment_runner
    SEEN_THERE.update(there=getattr(environment_runner, '_THERE', False), launch=ctx.launch,
                      item=element.pk)
    ctx.progress(50, 'à mi-chemin')
    return {'label': 'rendu ailleurs', 'models': ['flux:essai']}


def _glue_that_keeps_memory(element, ctx):
    KEPT_THERE[element.pk] = 'segments'
    return {'label': 'rendu ailleurs'}


def _glue_at_an_unusual_pace(element, ctx):
    ctx.unusual_pace = True
    return {'label': 'rendu ailleurs', 'eta': ('contract:unusual', 60.0, 'audio_sec')}


def _glue_at_its_own_pace(element, ctx):
    return {'label': 'rendu ailleurs', 'eta': ('contract:unusual', 60.0, 'audio_sec')}


#: What `_glue_that_keeps_memory` leaves in the process that runs it, and how it forgets it.
KEPT_THERE = {}
_glue_that_keeps_memory.forget = lambda pk: KEPT_THERE.pop(pk, None)


def _glue_whose_element_is_stopped(element, ctx):
    """The user presses ⏹ while the glue runs over there (`begin_processing` leaves no task)."""
    type(element).objects.filter(pk=element.pk).update(status='PENDING')
    ctx.check_current(force=True)
    return {'label': 'jamais écrit'}


def _glue_returning_what_cannot_cross(element, ctx):
    return {'label': object()}


#: The end date a glue writes on its card (`'fields': {'finished_at': timezone.now()}`, transcriber).
STAMP = None


def _date_field(model) -> str:
    """A date field of the card that the skeleton does not stamp itself ('' : none)."""
    from django.db import models as dj
    return next((f.name for f in model._meta.concrete_fields
                 if isinstance(f, dj.DateTimeField) and not (f.auto_now or f.auto_now_add)), '')


def _glue_stamping_a_date(element, ctx):
    return {'fields': {_date_field(type(element)): STAMP}, 'label': 'daté ailleurs'}


def _glue_loading_a_model(element, ctx):
    """Loads a model DURING its work, over there: 3 s on the clock of the loads (`model_loads._now`,
    replaced by the test)."""
    from wama.common.utils import model_loads
    with model_loads.loading(counted=True):
        LOAD_CLOCK[0] += 3.0
    return {}


def _glue_short_of_room(item, ctx):
    from wama.common.utils.task_skeleton import ServiceNotReady
    raise ServiceNotReady('loaded by halves', room_gb=4.0, gave_up='twice')


#: The clock of the loads while `_glue_loading_a_model` runs (`model_loads._now`).
LOAD_CLOCK = [1000.0]


def _measured_there(name, value):
    """A plain function of a module, called in another environment (`run_call`)."""
    from wama.common.services import environment_runner
    if name == 'broken':
        raise RuntimeError('no engine')
    return {'there': environment_runner._THERE, 'said': [name, value]}


def _in_another_environment():
    """The card's model lives in environment `flux`: the service of that environment is played in
    THIS process, by the same handler (`glue_handler`) on a JSON copy of what crosses — the HTTP
    transport of the long contract has its own tests (`tests_service_jobs`)."""
    import contextlib
    import json

    from wama.common.services import environment_runner
    from wama.common.services.service_jobs import Job, JobCancelled, JobFailed

    def through_the_service(service, kind, payload, *, heartbeat=None, loaded=None, **_options):
        job = Job(kind, payload)
        announced = job.progress

        def probed(pct, message=None):
            # Each announcement is seen by a probe of the worker, as `run_job` polls it.
            announced(pct, message)
            if heartbeat is not None:
                heartbeat(job.pct, job.message or None)
        job.progress = probed
        environment_runner._THERE = True
        try:
            handler = {environment_runner.GLUE_JOB: environment_runner.glue_handler,
                       environment_runner.CALL_JOB: environment_runner.call_handler}[kind]
            return handler(json.loads(json.dumps(payload)), job)
        except JobCancelled:
            # What the board of the service catches; a `LaunchSuperseded` that escaped the handler
            # would kill its runner thread instead.
            SEEN_THERE['cancelled'] = True
            raise JobFailed('arrêté') from None
        except Exception as exc:  # noqa: BLE001 — what `JobBoard.run_one` turns into FAILED
            raise JobFailed(f'{type(exc).__name__}: {exc}') from None
        finally:
            environment_runner._THERE = False
            # What the worker is relayed of the loads made over there (`Job.load_s`, `loaded`).
            SEEN_THERE['relay'] = (loaded, job.load_s)

    @contextlib.contextmanager
    def context():
        with mock.patch.object(environment_runner, 'model_environment', return_value='flux'), \
                mock.patch('wama.common.utils.service_supervision.environment_service',
                           return_value='environment_flux'), \
                mock.patch('wama.common.utils.service_supervision.environment_built',
                           return_value=True), \
                mock.patch('wama.common.services.service_jobs.run_job',
                           side_effect=through_the_service), \
                mock.patch('django.db.close_old_connections'):
            yield
    return context()


class GlueInAnotherEnvironmentContractTest(TestCase):
    """Multi-venv, step 7 (2026-12-07) — for EVERY app on the skeleton, once the card's model is
    known to live in another environment: its glue runs in that environment's service with the same
    launch, its progress is written HERE by the app's own writer (a closure stays here), and the
    card ends as if it had run here. ⚠ Knowing the model needs the app to pass `model_key` to the
    skeleton — the routing itself is played here by a patch."""

    def _run(self, app, model, glue, written=None, there=True):
        from contextlib import nullcontext
        from django.contrib.auth import get_user_model
        from wama.common.utils.task_skeleton import run_item_task
        user = get_user_model().objects.create_user(f'elsewhere_{app}_{glue.__name__}_{there}',
                                                    password='x')
        item = _instance(model, user)
        model.objects.filter(pk=item.pk).update(status='RUNNING')
        writer = (lambda element, pct, msg: written.append((pct, msg))) if written is not None else None
        with (_in_another_environment() if there else nullcontext()), \
                mock.patch('wama.common.utils.task_skeleton.close_old_connections'):
            run_item_task(_task(), app_id=app, model=model, item_id=item.pk, process=glue,
                          progress_fn=writer)
        return model.objects.get(pk=item.pk)

    def test_the_glue_runs_over_there_and_the_card_ends_in_success_here(self):
        for app, model in _adopters():
            with self.subTest(app=app):
                SEEN_THERE.clear()
                written = []
                item = self._run(app, model, _glue_seen_there, written)
                self.assertTrue(SEEN_THERE.get('there'), 'the glue ran in the worker')
                self.assertEqual('tache-contrat', SEEN_THERE['launch'])
                self.assertEqual(item.pk, SEEN_THERE['item'])
                self.assertIn((50.0, 'à mi-chemin'), written, 'the progress did not reach the card')
                self.assertEqual('SUCCESS', item.status)

    def test_a_plain_function_is_called_over_there_and_answers_here(self):
        """2026-12-31 : an engine setting is measured on models of another environment, and no card."""
        from wama.common.services import environment_runner
        from wama.common.services.service_jobs import JobFailed
        with _in_another_environment():
            self.assertEqual({'there': True, 'said': ['e1', 60.0]},
                             environment_runner.run_call('flux', _measured_there, ['e1', 60.0]))
            with self.assertRaisesMessage(JobFailed, 'no engine'):
                environment_runner.run_call('flux', _measured_there, ['broken', 0])

    def test_what_a_glue_keeps_over_there_is_forgotten_with_it(self):
        """2026-12-30 : only the worker forgot — the service kept the segments of every card, and the model
        of the former launch."""
        app, model = next(iter(_adopters()))
        KEPT_THERE['other'] = 'kept'
        item = self._run(app, model, _glue_that_keeps_memory)
        self.assertEqual('SUCCESS', item.status)
        self.assertEqual({'other': 'kept'}, KEPT_THERE)

    def test_a_duration_that_is_not_the_pace_of_the_model_is_not_learned(self):
        """2026-12-30 (a listening cut by sentence) : said over there or in the worker, held in both ;
        counter-proof : an ordinary glue teaches its duration. The next step starts at its own pace."""
        from types import SimpleNamespace
        from wama.common.utils.task_skeleton import TaskContext
        app, model = next(iter(_adopters()))
        for there in (True, False):
            for glue, learned in ((_glue_at_an_unusual_pace, 0), (_glue_at_its_own_pace, 1)):
                with self.subTest(there=there, glue=glue.__name__), \
                        mock.patch('wama.model_manager.services.eta_estimator.record_run') as record:
                    item = self._run(app, model, glue, there=there)
                    self.assertEqual('SUCCESS', item.status)
                    self.assertEqual(learned, len([c for c in record.call_args_list
                                                   if c.args and c.args[0] == 'contract:unusual']))
        asking = SimpleNamespace(item=None, console=None, redelivered=False, step_models=[], await_vram=None)
        with mock.patch('wama.common.utils.model_readiness.ensure_installed') as installed:
            for key, named in (('engine', True), ('probe', False)):
                self.assertEqual(key, TaskContext.ensure_model(asking, key, named=named))
        self.assertEqual((2, ['engine']), (installed.call_count, asking.step_models),
                         'the language probe is installed, never blamed for the step')
        following = SimpleNamespace(unusual_pace=True)
        TaskContext.enter_step(following, 'next', 0.0, 50.0)
        self.assertFalse(following.unusual_pace)

    def test_a_model_loaded_over_there_reaches_the_worker(self):
        """The max duration of a step does not count the load (decision of 2026-12-22), wherever
        the glue runs: each load over there is counted in the job, and the worker is relayed it
        by the common note."""
        from wama.common.utils import model_loads
        app, model = _adopters()[0]
        SEEN_THERE.clear()
        from wama.common.services import environment_runner, resource_governor
        released = []
        with mock.patch.object(model_loads, '_now', lambda: LOAD_CLOCK[0]), \
                mock.patch.object(resource_governor, 'release_cached_vram',
                                  side_effect=lambda *_: released.append(environment_runner._THERE)):
            item = self._run(app, model, _glue_loading_a_model)
        self.assertEqual('SUCCESS', item.status)
        self.assertIn(True, released, 'the memory of the computation is held over there, not by the worker')
        self.assertEqual((model_loads.note, 3.0), SEEN_THERE['relay'])

    def test_the_room_missed_over_there_is_said_to_the_worker(self):
        from django.contrib.auth import get_user_model

        from wama.common.services import environment_runner
        from wama.common.utils.task_skeleton import ServiceNotReady, TaskContext
        app, model = _adopters()[0]
        item = _instance(model, get_user_model().objects.create_user('elsewhere_room', password='x'))
        with _in_another_environment(), self.assertRaises(ServiceNotReady) as wait:
            environment_runner.run_glue('flux', _glue_short_of_room, item, TaskContext(app, model, item))
        self.assertEqual((4.0, 'twice'), (wait.exception.room_gb, wait.exception.gave_up))

    def test_a_stop_seen_over_there_withdraws_the_task_without_writing(self):
        app, model = _adopters()[0]
        SEEN_THERE.clear()
        item = self._run(app, model, _glue_whose_element_is_stopped)
        self.assertEqual('PENDING', item.status, 'the stopped launch wrote its end')
        self.assertTrue(SEEN_THERE.get('cancelled'), 'the service did not end the job as stopped')

    def test_a_date_written_over_there_reaches_the_card_as_a_date(self):
        """Real glues return dates in `fields` (`timezone.now()`): they cross, and come back typed."""
        import datetime

        from wama.common.services import environment_runner
        global STAMP
        STAMP = datetime.datetime(2026, 12, 7, 10, 30, tzinfo=datetime.timezone.utc)
        dated = [(app, model) for app, model in _adopters() if _date_field(model)]
        self.assertTrue(dated, 'no adopter has a date field: the case is not exercised')
        real, returned = environment_runner.run_glue, []

        def spy(*args, **kwargs):
            returned.append(real(*args, **kwargs))
            return returned[-1]
        for app, model in dated:
            with self.subTest(app=app), \
                    mock.patch.object(environment_runner, 'run_glue', side_effect=spy):
                item = self._run(app, model, _glue_stamping_a_date)
                self.assertEqual('SUCCESS', item.status, getattr(item, 'error_message', ''))
                self.assertEqual(STAMP, getattr(item, _date_field(model)))
                # What the skeleton sets on `item` and passes on is a date, as in mono-venv.
                self.assertEqual(STAMP, returned[-1]['fields'][_date_field(model)])

    def test_a_value_that_cannot_cross_fails_the_card_saying_so(self):
        app, model = _adopters()[0]
        item = self._run(app, model, _glue_returning_what_cannot_cross)
        self.assertEqual('FAILURE', item.status)
        message = getattr(item, 'error_message', None)
        if message is not None:
            self.assertIn('JSON', message)
