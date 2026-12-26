"""
L'assistant reste DISPONIBLE pendant les tâches de développement (2026-10-12, fil Discord #43).

Mesuré ce jour-là : l'assistant suivait sa tâche DANS son tour — cinq `dev_job_status` d'affilée,
six minutes pendant lesquelles il ne répondait à rien —, et une modification confiée à Claude Code
s'exécutait de façon SYNCHRONE dans le process de la conversation. Ce qui est gardé ici :
  1. la fin d'une tâche de dev est ANNONCÉE une fois (notification `app='dev'`), par le process
     qui la possède — le chemin des tâches d'app, sans en écrire un second ;
  2. la passerelle la poste dans le fil d'où la tâche a été lancée ;
  3. un second statut d'une tâche en cours, dans le même tour, n'est plus relayé ;
  4. Claude Code part en tâche de fond, son jeton dans l'environnement — jamais dans la fiche.

⚠ Identifiants en anglais ; commentaires et docstrings en français.
"""
import json
import os
import tempfile
import time
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.utils import timezone

from wama.common.services import dev_tools


def _job(directory: Path, job_id: str, user: str, rc='0', log='', tool='role:codegen', age_s=0, **card):
    (directory / f'{job_id}.json').write_text(json.dumps(
        {'id': job_id, 'tool': tool, 'command': [], 'user': user, 'pid': 0, **card}), encoding='utf-8')
    (directory / f'{job_id}.log').write_text(log, encoding='utf-8')
    if rc is not None:
        rc_path = directory / f'{job_id}.rc'
        rc_path.write_text(rc, encoding='utf-8')
        if age_s:
            old = time.time() - age_s
            os.utime(rc_path, (old, old))


class FinishedJobIsAnnouncedOnceTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('dev_follow', password='x')
        self.tmp = Path(tempfile.mkdtemp(prefix='test_dev_jobs_'))
        patcher = mock.patch.object(dev_tools, 'jobs_dir', return_value=self.tmp)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _notes(self):
        from wama.common.models import Notification
        return Notification.objects.filter(recipient=self.user, app='dev')

    def test_a_finished_job_is_announced_once_and_designates_itself(self):
        _job(self.tmp, '20261012-130634-d8b321', 'dev_follow', rc='1',
             log="gabarit tasks non rendable : aucune tâche lifecycle déclarée\n")
        self.assertEqual(1, dev_tools.notify_finished_jobs())
        note, = self._notes()
        self.assertEqual(('job_failed', 'DevJob', '20261012-130634-d8b321'),
                         (note.kind, note.object_type, note.object_id))
        self.assertIn('gabarit tasks non rendable', note.body)
        self.assertEqual(0, dev_tools.notify_finished_jobs(), "une seule annonce par tâche")

    def test_a_running_job_and_an_old_end_are_not_announced(self):
        _job(self.tmp, '20261012-130000-aaaaaa', 'dev_follow', rc=None)
        _job(self.tmp, '20261011-080000-bbbbbb', 'dev_follow', age_s=dev_tools.NOTIFY_MAX_AGE_S + 60)
        with mock.patch.object(dev_tools, '_job_alive', return_value=True):
            self.assertEqual(0, dev_tools.notify_finished_jobs())
        meta = json.loads((self.tmp / '20261011-080000-bbbbbb.json').read_text(encoding='utf-8'))
        self.assertTrue(meta['notified'], "une fin trop ancienne est marquée sans être annoncée")

    def test_red_tests_are_announced_with_their_line_and_their_error_not_their_count(self):
        """Trial of 2026-12-26 : the announcement said « errors=1 » ; the assistant deduced an error from the
        code, and it was not the one of the log."""
        red = ('=' * 70 + '\nERROR: test_a (wama.demo.tests.ATest.test_a)\nWhat it holds.\n' + '-' * 70 + '\n'
               'Traceback (most recent call last):\n'
               '  File "/mnt/d/repo/wama/demo/tests.py", line 5, in test_a\n    run()\nKeyError: \'first\'\n\n'
               'During handling of the above exception, another exception occurred:\n\n'
               'Traceback (most recent call last):\n'
               '  File "/mnt/d/repo/wama/demo/tasks.py", line 61, in run\n    ctx.place()\n'
               '  File "/mnt/d/repo/venv_linux/lib/django/x.py", line 9, in y\n    raise\n'
               "demo.errors.IntegrityError: null value\nDETAIL:  a row\n\n")
        fail = red.replace('ERROR: test_a', 'FAIL: test_b').replace('ATest.test_a', 'ATest.test_b')
        log = '..EF\n' + red + fail + '-' * 70 + '\nRan 4 tests in 0.1s\n\nFAILED (failures=1, errors=1)\n'
        said = 'wama.demo.tests.ATest.test_{} — wama/demo/tasks.py:61 : demo.errors.IntegrityError: null value'
        self.assertEqual([said.format('a'), said.format('b')], dev_tools.failed_tests(log))
        self.assertEqual(dev_tools.MAX_RED_TESTS + 1, len(dev_tools.failed_tests(red * 20)))
        # Ninth fresh review : the error that CLOSES a chained traceback, whatever its name ends with.
        chained = red.replace('demo.errors.IntegrityError: null value\nDETAIL:  a row', "x.NoReverseMatch: 'nope'")
        self.assertIn("tasks.py:61 : x.NoReverseMatch: 'nope'", dev_tools.failed_tests(chained)[0])
        # From the WHOLE log, whatever follows it ; for the operation `tests` alone, and only when it is red.
        for order, (tool, rc, told) in enumerate((('operation:tests', '1', True), ('operation:tests', '0', False),
                                                  ('operation:doc_facts', '1', False))):
            with self.subTest(tool=tool, rc=rc):
                job_id = f'20261226-11000{order}-ffffff'
                played = log if rc == '1' else 'Ran 4 tests in 0.1s\n\nOK\n'
                _job(self.tmp, job_id, 'dev_follow', rc=rc, log=played + 'noise\n' * 3000, tool=tool)
                self.assertEqual(told, bool(dev_tools.job_state(job_id).get('failures')))
                self.assertEqual(1, dev_tools.notify_finished_jobs())
                self.assertEqual(told, said.format('a') in self._notes().get(object_id=job_id).body)

    def test_the_tests_of_an_applied_change_name_it_and_the_way_back_even_interrupted(self):
        """2026-12-26 (eighth fresh review) : the end of the tests launched after an application named neither
        the proposal nor `dev_undo_task` ; and a job without a return code never announced its end."""
        folder = Path(tempfile.mkdtemp(prefix='test_dev_outputs_'))
        self.enterContext(mock.patch('wama.common.services.backend_proposals.outputs_dir', return_value=folder))
        red, green = 'Ran 2 tests in 0.1s\n\nFAILED (failures=1)\n', 'Ran 2 tests in 0.1s\n\nOK (skipped=1)\n'
        # Ninth fresh review : a run that played NOTHING is neither green (exit code 0) nor red (base taken).
        for order, (rc, kind, said, log) in enumerate((
                ('1', 'job_failed', 'ROUGES', red), ('0', 'job_done', 'VERTS', green), (None, 'job_failed', 'INTERROMPUS', ''),
                ('0', 'job_done', 'AUCUN test', 'Ran 0 tests in 0.0s\n\nOK\n'),
                ('0', 'job_done', 'AUCUN test', green.replace('Ran 2 tests', 'Ran 1 test')),
                ('1', 'job_failed', 'AUCUN test', 'OperationalError: database is being accessed\n'))):
            with self.subTest(rc=rc, log=log):
                job_id = f'20261226-10000{order}-ffffff'
                _job(self.tmp, job_id, 'dev_follow', rc=rc, log=log, tool='operation:tests',
                     proves='task_fix.json')
                self.assertEqual(1, dev_tools.notify_finished_jobs())
                note = self._notes().get(object_id=job_id)
                self.assertEqual(kind, note.kind)
                self.assertIn(said, note.body)
                self.assertIn('task_fix.json', note.body)
                self.assertEqual(said != 'VERTS', 'dev_undo_task' in note.body)
        # Undone while its tests ran : their verdict is about code that is no longer there.
        (folder / 'task_fix.json').write_text(json.dumps({'status': 'UNDONE'}), encoding='utf-8')
        _job(self.tmp, '20261226-110009-ffffff', 'dev_follow', rc='1', log=red, tool='operation:tests', proves='task_fix.json')
        dev_tools.notify_finished_jobs()
        body = self._notes().get(object_id='20261226-110009-ffffff').body
        self.assertIn('ANNULÉE', body)
        self.assertNotIn('ROUGES', body)

    def test_a_long_announcement_says_where_it_was_cut(self):
        name = 'wama.demo.tests.ATest.test_{}'
        red = ''.join('=' * 70 + f'\nERROR: test_{n} ({name.format(n)})\n' + '-' * 70 + '\nTraceback (most recent call last):\n'
                      + f'ValueError: {"x" * 290}\n\n' for n in range(8)) + 'Ran 8 tests in 1s\n\nFAILED (errors=8)\n'
        _job(self.tmp, '20261226-110008-ffffff', 'dev_follow', rc='1', log=red, tool='operation:tests')
        dev_tools.notify_finished_jobs()
        self.assertIn('tronqué', self._notes().get(object_id='20261226-110008-ffffff').body)

    def test_a_number_given_to_another_process_is_not_the_job(self):
        """After a stop of the machine, a job without its return code read « running » as soon as any
        process bore its number (two real cards, 2026-12-04) — and held every model route."""
        import subprocess
        job_id = '20261012-150000-dddddd'
        _job(self.tmp, job_id, 'dev_follow', rc=None)
        card = self.tmp / f'{job_id}.json'

        def status(pid):
            meta = json.loads(card.read_text(encoding='utf-8'))
            card.write_text(json.dumps({**meta, 'pid': pid}), encoding='utf-8')
            return dev_tools.job_state(job_id)['status']
        self.assertEqual('interrupted', status(os.getpid()), 'a live process, not this job')
        running = subprocess.Popen(['bash', '-c', f'sleep 30; echo $? > {job_id}.rc'],
                                   cwd=self.tmp, start_new_session=True)
        self.addCleanup(running.wait)
        self.addCleanup(os.killpg, running.pid, 9)
        # A process just started has an empty command line for an instant (red under load, 2026-12-26).
        for _ in range(100):
            if Path(f'/proc/{running.pid}/cmdline').read_bytes():
                break
            time.sleep(0.02)
        self.assertEqual('running', status(running.pid))

    def test_an_unreadable_card_does_not_stop_the_round_of_the_routes(self):
        from wama.common.services import dev_routes
        (self.tmp / '20261012-160000-eeeeee.json').write_text('{"id": ', encoding='utf-8')
        self.assertFalse(dev_routes._role_running())
        with self.assertRaises(dev_tools.DevToolError):
            dev_tools.job_state('20261012-160000-eeeeee')

    def test_a_claude_code_job_announces_its_answer_not_its_raw_log(self):
        answer = json.dumps({'result': 'Le builder du reader est déclaré dans apps.py.',
                             'total_cost_usd': 0.04, 'modelUsage': {}})
        _job(self.tmp, '20261012-140000-cccccc', 'dev_follow', log=answer, tool='claude_code')
        dev_tools.notify_finished_jobs()
        self.assertEqual('Le builder du reader est déclaré dans apps.py.', self._notes().get().body)

    def test_a_claude_code_job_cut_by_its_time_limit_says_so_and_names_its_log(self):
        """2026-12-26 : « Claude Code n'a rien renvoyé » for a job stopped after an hour — asked for the cause,
        the assistant supposed a memory kill, and guessed three paths of its log."""
        for job_id, rc, log, told in (('20261012-140000-aaaaa1', '124', '', True), ('20261012-140000-aaaaa2', '1', '', False),
                                      ('20261012-140000-aaaaa3', '124', json.dumps({'result': 'Fait.'}), False)):
            with self.subTest(rc=rc, log=log):
                _job(self.tmp, job_id, 'dev_follow', rc=rc, log=log, tool='claude_code:write')
                state = dev_tools.job_state(job_id)
                self.assertEqual(told, 'au bout de 60 min' in state['response'], state['response'])
                self.assertTrue((self.tmp.parent / state['log']).exists(), state['log'])

    def test_a_claude_code_write_job_says_there_is_nothing_to_validate_before_the_cut(self):
        """2026-11-01, fil n° 43 : le rapport coupé avait perdu « relancer gunicorn », et le
        modèle a inventé une proposition « à valider en base ». La note passe AVANT le rapport, que la
        notification porte entier depuis le 2026-12-26 : c'est l'affichage qui le borne."""
        long_answer = 'Le Writer est joignable. ' + 'détail ' * 600 + 'Relancer gunicorn.'
        answer = json.dumps({'result': long_answer, 'total_cost_usd': 0.9, 'modelUsage': {}})
        _job(self.tmp, '20261101-143154-d135ab', 'dev_follow', log=answer, tool='claude_code:write')
        dev_tools.notify_finished_jobs()
        body = self._notes().get().body
        self.assertTrue(body.startswith(dev_tools.CLAUDE_CODE_WRITE_NOTE))
        self.assertTrue(body.endswith('Relancer gunicorn.'))
        status = dev_tools.dev_job_status(self.user, '20261101-143154-d135ab')
        self.assertEqual(dev_tools.CLAUDE_CODE_WRITE_NOTE, status['next_step'])

    def test_a_read_only_claude_code_job_carries_no_such_note(self):
        """Contre-épreuve : sans écriture, rien n'a bougé dans le dépôt — la note serait fausse."""
        answer = json.dumps({'result': 'Rien à signaler.', 'total_cost_usd': 0.1, 'modelUsage': {}})
        _job(self.tmp, '20261101-150000-dddddd', 'dev_follow', log=answer, tool='claude_code')
        dev_tools.notify_finished_jobs()
        self.assertEqual('Rien à signaler.', self._notes().get().body)
        self.assertNotIn('next_step', dev_tools.dev_job_status(self.user, '20261101-150000-dddddd'))

    def test_a_job_whose_proposal_awaits_opens_the_queue_where_it_is_decided(self):
        """2026-11-05 (Fabien) : la fin du librarian disait « Propositions écrites (en attente de
        validation) » sans bouton « Ouvrir » vers la file du model manager. Depuis le 2026-11-08,
        une librairie se décide sur la page des librairies (`WAMA_VOLETS §2`)."""
        from django.urls import reverse
        from wama.common.manifests.proposals import propose
        output = 'wama-dev-ai/outputs/library_fake_engine_2026-11-05_17-48.json'
        propose({'manifest_kind': 'library', 'schema_version': '1.0', 'key': 'fake_engine',
                 'name': 'fake-engine', 'world': 'transverse', 'visibility': 'public',
                 'projects': [], 'body': {'identity': {'summary': 'x'}}}, origin=output)
        _job(self.tmp, '20261105-164742-d7583f', 'dev_follow', tool='role:librarian',
             log=f"proposition : {output}\n")
        _job(self.tmp, '20261105-170000-eeeeee', 'dev_follow', tool='role:codegen',
             log="sortie : wama-dev-ai/outputs/codegen_nothing_waits.json\n")
        dev_tools.notify_finished_jobs()
        urls = dict(self._notes().values_list('object_id', 'url'))
        self.assertEqual(reverse('model_manager:libraries_catalog') + '#' + dev_tools.PROPOSALS_ANCHOR,
                         urls['20261105-164742-d7583f'])
        # Contre-épreuve : un modèle proposé se décide au model manager.
        self.assertEqual(reverse('model_manager:index') + '#' + dev_tools.PROPOSALS_ANCHOR,
                         dev_tools.proposals_page('model'))
        # Une sortie que rien ne liste n'a pas de page où elle se DÉCIDE (`proposals_url` rend '') ;
        # sa notification ouvre alors le fil de l'assistant, où la fin est racontée (2026-11-12,
        # décision de Fabien — 74 notifications de tâche n'avaient rien à ouvrir).
        self.assertEqual('', dev_tools.proposals_url(['wama-dev-ai/outputs/codegen_nothing_waits.json']))
        self.assertEqual(reverse('home'), urls['20261105-170000-eeeeee'])


class ChannelFollowUpOfADevJobTest(TestCase):
    """La fin d'une tâche de dev revient dans le fil Discord qui l'a lancée."""

    def setUp(self):
        from django.utils import timezone

        from wama.gateway.models import ChannelLink
        self.user = get_user_model().objects.create_user('dev_channel', password='x')
        ChannelLink.objects.create(user=self.user, channel='discord', external_id='4242',
                                   confirmed_at=timezone.now())

    def test_the_end_is_posted_in_the_thread_that_launched_it(self):
        from wama.common.services import conversation_store
        from wama.common.utils.notifications import notify_in_app
        from wama.gateway import core
        from wama.gateway.models import ChannelCursor

        ChannelCursor.objects.update_or_create(channel='discord',
                                               defaults={'last_notification_id': 0})
        thread = conversation_store.thread(self.user, surface='discord', thread_key='salon-9')
        conversation_store.record_exchange(thread, 'lance codegen', {
            'response': 'lancé', 'model': 'm',
            'tool_steps': [{'tool': 'dev_run_role', 'args': {'role': 'codegen'},
                            'result': {'job_id': 'J-1', 'status': 'running'}}]})
        notify_in_app([self.user], 'job_done', "Tâche de développement « role:codegen » terminée",
                      body='Propositions écrites : x.json', app='dev', object_type='DevJob',
                      object_id='J-1')
        with mock.patch('wama.common.services.mcp_client.call_dev_tool',
                        return_value={'id': 'J-1', 'status': 'done'}) as status:
            follow_up, = core.collect_job_follow_ups('discord')
        self.assertEqual('salon-9', follow_up.thread)
        self.assertIn('x.json', follow_up.reply.text)
        self.assertEqual('dev_job_status', follow_up.step['tool'])
        status.assert_called_once()

    def test_a_channel_says_the_whole_report_and_past_its_bound_where_to_read_the_rest(self):
        """2026-12-26, essai de Fabien : le fil garde le rapport ENTIER ; le salon aussi jusqu'à sa borne,
        puis l'adresse de la discussion — celle des notifications pour un salon partagé."""
        from wama.common.services import conversation_store
        from wama.common.utils.notifications import notify_in_app
        from wama.gateway import core
        from wama.gateway.models import ChannelCursor

        ChannelCursor.objects.update_or_create(channel='discord', defaults={'last_notification_id': 0})
        fits, long = 'ligne\n' * 1200 + 'fin du rapport', 'ligne\n' * 3000 + 'fin du rapport'
        for shared, report, page in ((False, fits, None), (False, long, '/common/discussions/{}/#end'),
                                     (True, long, '/common/notifications/')):
            job = f'J-{shared}-{len(report)}'
            thread = conversation_store.thread(self.user, surface='discord', thread_key=job)
            type(thread).objects.filter(pk=thread.pk).update(shared=shared)
            conversation_store.record_exchange(thread, 'audite', {
                'response': 'lancé', 'model': 'm',
                'tool_steps': [{'tool': 'dev_claude_code', 'args': {},
                                'result': {'job_id': job, 'status': 'running'}}]})
            notify_in_app([self.user], 'job_done', f'Tâche {job} terminée', body=report, app='dev',
                          object_type='DevJob', object_id=job)
            with self.subTest(job=job), override_settings(WAMA_PUBLIC_URL='https://wama.test'), \
                    mock.patch('wama.common.services.mcp_client.call_dev_tool',
                               return_value={'id': job, 'status': 'done'}):
                follow_up, = core.collect_job_follow_ups('discord')
                self.assertTrue(thread.turns.last().content.endswith(report), 'le fil garde tout')
                said = follow_up.reply.text
                if page is None:
                    self.assertTrue(said.endswith('fin du rapport'))
                else:
                    self.assertLess(len(said), core.END_TEXT_CHARS + 300)
                    self.assertIn(f'(https://wama.test{page.format(thread.pk)})', said)

    def test_the_end_goes_where_the_task_was_asked_not_where_the_thread_was_born(self):
        """Un fil né au web, repris en message privé (`ROADMAP §19.5` marche 2) : la tâche lancée du
        message privé y revient — à son adresse, plus à la clé du fil — et le web ne la raconte pas."""
        from wama.common.services import conversation_store, job_follow_ups
        from wama.common.utils.notifications import notify_in_app
        from wama.gateway import core
        from wama.gateway.models import ChannelCursor

        ChannelCursor.objects.update_or_create(channel='discord',
                                               defaults={'last_notification_id': 0})
        born_on_web = conversation_store.thread(self.user, surface='web', thread_key='k-web')
        conversation_store.record_exchange(born_on_web, 'sujet', {'response': 'ok', 'model': 'm'})
        resumed = conversation_store.thread(self.user, surface='discord',
                                            thread_key=conversation_store.ref_of(born_on_web))
        self.assertEqual(born_on_web.pk, resumed.pk)
        conversation_store.record_exchange(resumed, 'lance codegen', {
            'response': 'lancé', 'model': 'm',
            'tool_steps': [{'tool': 'dev_run_role', 'args': {'role': 'codegen'},
                            'result': {'job_id': 'J-2', 'status': 'running'}}]},
            place=conversation_store.place_of('discord', 'dm-7'))
        notify_in_app([self.user], 'job_done', "Tâche de développement « role:codegen » terminée",
                      body='fini', app='dev', object_type='DevJob', object_id='J-2')
        from wama.common.models import Notification
        note = Notification.objects.get(object_id='J-2')
        self.assertIsNone(job_follow_ups.dev_origin_turn(note, 'web'), 'demandée en message privé')
        with mock.patch('wama.common.services.mcp_client.call_dev_tool',
                        return_value={'id': 'J-2', 'status': 'done'}):
            follow_up, = core.collect_job_follow_ups('discord')
        self.assertEqual('dm-7', follow_up.thread)
        self.assertEqual(born_on_web.pk, follow_up.conversation_id)
        told, = core.told_follow_ups('discord', note.created_at)
        self.assertEqual('dm-7', told.thread, "republiée au retour du canal, au même endroit")
        self.assertEqual([], job_follow_ups.told_since('web', note.created_at))


class NoPollingInsideATurnTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('dev_poll', password='x')

    def test_a_second_status_of_a_running_job_is_not_relayed(self):
        from wama.common.services import assistant_engine, mcp_client
        usage = {'input_tokens': 0, 'output_tokens': 0}
        answers = iter(['{"tool": "dev_job_status", "args": {"job_id": "J-2"}}'] * 3 + ['lancé'])
        dev_tool = {'name': 'dev_job_status', 'description': '', 'args': ['job_id']}
        with mock.patch.object(mcp_client, 'dev_tools_for', return_value=[dev_tool]), \
             mock.patch.object(mcp_client, 'call_dev_tool',
                               return_value={'id': 'J-2', 'status': 'running'}) as relay, \
             mock.patch.object(assistant_engine, '_llm_call',
                               side_effect=lambda *a, **k: (next(answers), usage)):
            result = assistant_engine.run_assistant_turn(self.user, 'où en est J-2 ?',
                                                         provider='wama-dev-ai', model='m')
        relay.assert_called_once()
        # Les seuls statuts : le tour peut aussi charger la compétence du domaine (`charger_competence`
        # après le premier outil de développement), un geste distinct de celui qu'on surveille ici.
        statuses = [s for s in result['tool_steps'] if s['tool'] == 'dev_job_status']
        self.assertEqual(3, len(statuses))
        self.assertIn('déjà vérifié', statuses[1]['result']['next_step'])


class ClaudeCodeInTheBackgroundTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('dev_claude', password='x')

    def test_a_repository_change_is_refused_in_the_turn_and_points_to_the_background_tool(self):
        from wama import tool_api
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True):
            out = tool_api.ask_claude_code(self.user, 'corrige le reader', write=True)
        self.assertIn('dev_claude_code', out['error'])

    def test_the_background_job_carries_the_token_in_its_environment_only(self):
        prepared = {'argv': ['claude', '-p', 'corrige le reader', '--output-format', 'json'],
                    'env': {'CLAUDE_CODE_OAUTH_TOKEN': 'sk-secret'}}
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True), \
             mock.patch('wama.common.services.claude_code.prepare', return_value=prepared), \
             mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'J-3'}) as start:
            out = dev_tools.dev_claude_code(self.user, 'corrige le reader', write=True, model='opus',
                                            confirm=True)
        self.assertEqual('J-3', out['job_id'])
        args, kwargs = start.call_args
        self.assertEqual('claude_code:write', args[1])
        self.assertEqual(prepared['env'], kwargs['env'])
        self.assertNotIn('sk-secret', json.dumps([args[2], kwargs['shown']]))
        self.assertEqual('timeout', args[2][0], "un process détaché a une borne")

    def test_a_role_output_is_never_corrected_by_hand(self):
        """2026-11-07 (ACE-Step par l'assistant) : Claude Code reçu en écriture pour « corriger »
        l'anatomie dans le fichier d'`outputs/`. La proposition vit au magasin : refusé, le refus
        dit la route. Contre-épreuve : le même fichier se LIT."""
        task = ("Corriger wama-dev-ai/outputs/model_huggingface:ACE-Step_Ace-Step1.5_x.json : "
                "ajouter le composant manquant")
        prepared = {'argv': ['claude', '-p', task], 'env': {}}
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True), \
             mock.patch('wama.common.services.claude_code.prepare', return_value=prepared), \
             mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'J-4'}) as start:
            with self.assertRaisesRegex(dev_tools.DevToolError, 'dev_run_role'):
                dev_tools.dev_claude_code(self.user, task, write=True)
            start.assert_not_called()
            self.assertEqual('J-4', dev_tools.dev_claude_code(self.user, task)['job_id'])

    def test_a_refused_profile_never_starts_a_job(self):
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True), \
             mock.patch('wama.common.services.claude_code.prepare',
                        return_value={'error': 'profil 100 % local'}), \
             mock.patch.object(dev_tools, 'start_job') as start:
            out = dev_tools.dev_claude_code(self.user, 'corrige', write=True, confirm=True)
        self.assertEqual('profil 100 % local', out['error'])
        start.assert_not_called()

    def _write(self, running=None, **kwargs):
        prepared = {'argv': ['claude', '-p', 'corrige'], 'env': {}}
        with mock.patch('wama.common.services.claude_code.subscription_allowed', return_value=True), \
             mock.patch('wama.common.services.claude_code.prepare', return_value=prepared), \
             mock.patch.object(dev_tools, 'running_write_job', return_value=running), \
             mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'J-5'}) as start:
            return dev_tools.dev_claude_code(self.user, 'corrige le reader', **kwargs), start

    def test_a_repository_change_waits_for_the_user_s_agreement(self):
        """2026-11-16, Fabien's decision. On 2026-11-14 the assistant started two write jobs in
        49 s on one subject, without agreement. Counter-proof : a READ starts at once."""
        out, start = self._write(write=True)
        self.assertIn('confirm=true', out['error'])
        self.assertEqual('corrige le reader', out['task'])
        start.assert_not_called()
        out, start = self._write(write=True, confirm=True)
        self.assertEqual('J-5', out['job_id'])
        out, start = self._write()
        self.assertEqual('J-5', out['job_id'], 'a read needs no agreement')

    def test_one_write_job_at_a_time_and_a_read_beside_it(self):
        running = {'id': 'J-1', 'tool': 'claude_code:write', 'status': 'running'}
        out, start = self._write(running=running, write=True, confirm=True)
        self.assertEqual('J-1', out['running_job'])
        self.assertIn('dev_read_report', out['error'])
        start.assert_not_called()
        out, start = self._write(running=running)
        self.assertEqual('J-5', out['job_id'], 'a read runs beside a write')

    def test_the_running_write_job_is_read_from_the_job_cards(self):
        states = {'J-3': {'id': 'J-3', 'tool': 'claude_code', 'status': 'running'},
                  'J-2': {'id': 'J-2', 'tool': 'claude_code:write', 'status': 'done'},
                  'J-1': {'id': 'J-1', 'tool': 'claude_code:write', 'status': 'running'}}
        cards = [mock.Mock(stem=key, **{'with_suffix.return_value.exists.return_value': False})
                 for key in states]       # no return-code file : each card is read
        directory = mock.Mock()
        directory.glob.return_value = cards
        with mock.patch.object(dev_tools, 'jobs_dir', return_value=directory), \
             mock.patch('builtins.sorted', side_effect=lambda items, **k: list(items)), \
             mock.patch.object(dev_tools, 'job_state', side_effect=lambda key, **k: states[key]):
            self.assertEqual('J-1', dev_tools.running_write_job()['id'])
            states['J-1']['status'] = 'done'
            self.assertIsNone(dev_tools.running_write_job())


class StructuredArgumentsTest(TestCase):
    """2026-11-07 : `dev_run_role(args='{"catalog": "…"}')` à chaque intégration, refusé au premier
    appel. `dev_tools` reporte ses annotations : la signature lue portait `'dict'` en TEXTE, et le
    schéma MCP n'annonçait aucun type pour `args`. Le schéma dit désormais `object`, et un objet
    écrit en texte JSON se décode à la porte — la même règle sur les deux surfaces."""

    def test_the_dev_schema_announces_an_object_for_a_dict_parameter(self):
        from wama.tool_api import input_schema_for
        schema = input_schema_for(dev_tools.dev_run_role)
        self.assertEqual('object', schema['properties']['args'].get('type'), schema)

    def test_an_object_written_as_json_text_reaches_the_tool_as_an_object(self):
        from wama.tool_api import decode_structured_args
        decoded = decode_structured_args(dev_tools.dev_run_role,
                                         {'role': 'model', 'args': '{"catalog": "huggingface:Org/X"}'})
        self.assertEqual({'catalog': 'huggingface:Org/X'}, decoded['args'])
        self.assertEqual('model', decoded['role'])
        # Contre-épreuve : un texte qui n'est pas l'objet annoncé reste tel quel — l'outil le
        # refuse alors lui-même, en disant ce qu'il attend.
        for raw in ('catalog=huggingface:Org/X', '["a"]'):
            self.assertEqual(raw, decode_structured_args(dev_tools.dev_run_role, {'args': raw})['args'])


class IntegrationStepTravelsWithTheOutputTest(TestCase):
    """2026-11-07 : l'outil de plan d'intégration existait, l'assistant ne l'appelait pas et
    improvisait l'étape suivante. Elle voyage désormais avec ce qu'il lit : la fin de la tâche du
    rôle, son état, la lecture de sa sortie, la réponse de « Valider »."""

    KEY = 'huggingface:Org/Unserved'

    def setUp(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=self.KEY, name='Unserved', model_type='music',
                               source='huggingface', is_downloaded=True, is_available=True,
                               capabilities={'task': 'text-to-music'},
                               # `graphlib` : sa librairie est là, aucun backend ne le porte —
                               # l'étape due est le backend (une librairie absente passe avant).
                               composition={'runtime': {'engine': 'graphlib'},
                                            'components': [{'role': 'model', 'pattern': '*.pt'}]})
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(__import__('shutil').rmtree, self.root, True)
        (self.root / 'wama-dev-ai' / 'outputs').mkdir(parents=True)

    def _output(self, name, content):
        (self.root / 'wama-dev-ai' / 'outputs' / name).write_text(json.dumps(content), encoding='utf-8')
        return f'wama-dev-ai/outputs/{name}'

    def test_a_model_role_output_carries_the_next_step_of_the_route(self):
        from wama.tool_api import plan_model_integration
        relative = self._output('model_x.json', {'role': 'model', 'manifest': {
            'manifest_kind': 'model', 'key': self.KEY}})
        with mock.patch.object(dev_tools, 'base_dir', return_value=self.root):
            step = dev_tools.integration_step([relative])
            read = dev_tools.dev_read_output(None, relative)
        plan = plan_model_integration(None, self.KEY)
        self.assertEqual({self.KEY: {'next_step': plan['next_step'],
                                     'human_gesture': plan['human_gesture']}}, step)
        self.assertIn('backend', plan['human_gesture'])
        self.assertEqual(step, read['integration_route'])
        # Menée par WAMA (2026-12-04), l'étape suivante part seule : la sortie le dit.
        from wama.model_manager.models import ModelRouteRun
        ModelRouteRun.objects.create(model_key=self.KEY, created_at=timezone.now())
        with mock.patch.object(dev_tools, 'base_dir', return_value=self.root):
            self.assertTrue(dev_tools.integration_step([relative])[self.KEY]['followed'])

    def test_an_output_about_no_model_carries_no_route(self):
        """Contre-épreuve : une glu, un manifeste de librairie — pas de route de modèle."""
        relative = self._output('librarian_x.json', {'role': 'librarian', 'manifest': {
            'manifest_kind': 'library', 'key': 'somelib'}})
        with mock.patch.object(dev_tools, 'base_dir', return_value=self.root):
            self.assertEqual({}, dev_tools.integration_step([relative]))

    def test_validating_says_the_next_step(self):
        from wama.model_manager.views import _integration_next_step
        step = _integration_next_step(self.KEY)
        self.assertIn('backend', step['human_gesture'])
        self.assertEqual({}, _integration_next_step(''))
