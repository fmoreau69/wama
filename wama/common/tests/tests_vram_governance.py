"""Chantier B1 — le gouverneur sait ce qui TOURNE, qui est OCCUPÉ, et fait libérer À TRAVERS les
process sur demande (2026-09-20).

POURQUOI. Décisions de Fabien (16/09, reformulées le 20/09) : une tâche qui ne tient pas attend
que les résidences se libèrent ; libérer TOUTE la carte n'intervient que sur accord explicite de
l'utilisateur ; les services se DÉCLARENT (occupé ? décharger ? recharger ?). Mesuré avant
d'écrire : le registre connaissait les MODÈLES résidents mais pas les TÂCHES en cours ; le
déchargement restait LOCAL au process (`unload_live_backends`) — « canal inter-process : conçu,
non implémenté » (ROADMAP :546).

Aucun GPU, aucun Redis : le faux Redis des tests du registre, le temps est une variable.
"""
import sys
from unittest import mock

from django.test import SimpleTestCase

from wama.common.services import resource_governor as gov
from wama.common.tests.tests_vram_ledger import _FauxRedis


class _WithRegistry(SimpleTestCase):

    def setUp(self):
        self.redis = _FauxRedis()
        self.t = 2_000_000.0
        for kw in ({'_redis': mock.Mock(return_value=self.redis)},
                   {'_now': mock.Mock(side_effect=lambda: self.t)}):
            p = mock.patch.multiple(gov, **kw)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(gov, 'tenant_id', return_value='4242')
        p.start()
        self.addCleanup(p.stop)


class RunningTasksTest(_WithRegistry):

    def test_a_task_is_visible_while_it_runs_and_gone_when_finished(self):
        token = gov.task_started('imager', 7, 21.0)
        tasks = gov.running_tasks()
        self.assertEqual([(t['app'], t['item'], t['gb'], t['tenant']) for t in tasks],
                         [('imager', 7, 21.0, '4242')])
        gov.task_finished(token)
        self.assertEqual(gov.running_tasks(), [])

    def test_a_task_line_expires_with_its_own_duration_limit(self):
        """Un worker mort ne laisse pas une tâche fantôme : la ligne meurt avec le traitement."""
        gov.task_started('imager', 1, 10.0, max_s=600)
        gov.task_started('composer', 2, 5.0)              # défaut : TASK_DEFAULT_MAX_S
        self.t += 601
        self.assertEqual([t['app'] for t in gov.running_tasks()], ['composer'])
        self.t += gov.TASK_DEFAULT_MAX_S
        self.assertEqual(gov.running_tasks(), [])


class BusyTenantsTest(_WithRegistry):

    def test_a_declared_busy_tenant_stays_busy_for_the_window_only(self):
        gov.mark_busy('tts')
        self.assertIn('tts', gov.busy_tenants())
        self.t += gov.BUSY_WINDOW_S
        self.assertNotIn('tts', gov.busy_tenants())
        gov.mark_busy('tts')
        gov.clear_busy('tts')
        self.assertNotIn('tts', gov.busy_tenants())

    def test_a_resident_that_just_served_makes_its_tenant_busy(self):
        """`mark_used` (chaque `process()` d'un backend) suffit : le tenant n'a rien à déclarer."""
        gov.reserve_vram('wama.common.backends.x.XBackend:777#@kokoro', 0.5)
        gov.mark_used('wama.common.backends.x.XBackend:777#@kokoro')
        self.assertIn('777', gov.busy_tenants())
        self.t += gov.BUSY_WINDOW_S
        self.assertEqual(gov.busy_tenants(), set())

    def test_gpu_is_busy_reads_tasks_and_tenants_but_not_the_asker(self):
        self.assertFalse(gov.gpu_is_busy())
        gov.mark_busy('4242')                              # moi-même
        self.assertFalse(gov.gpu_is_busy(exclude_tenant='4242'))
        self.assertTrue(gov.gpu_is_busy())
        gov.clear_busy('4242')
        gov.task_started('reader', 3, 2.0)                 # ma propre tâche
        self.assertFalse(gov.gpu_is_busy(exclude_tenant='4242'))
        with mock.patch.object(gov, 'tenant_id', return_value='9'):
            gov.task_started('imager', 4, 20.0)
        self.assertTrue(gov.gpu_is_busy(exclude_tenant='4242'))

    def test_the_tenant_of_an_owner_is_its_pid_and_ollama_has_none(self):
        self.assertEqual(gov.tenant_of_owner('wama.x.YBackend:31337#@m'), '31337')
        self.assertEqual(gov.tenant_of_owner('composer.audiocpp:88'), '88')
        self.assertIsNone(gov.tenant_of_owner(gov.ollama_host_owner('gemma')))


class ExplicitGrantTest(_WithRegistry):

    def test_nothing_is_granted_until_the_user_says_so_and_it_expires(self):
        self.assertFalse(gov.release_granted('imager', 5))
        gov.grant_release('imager', 5, user_id=1)
        self.assertTrue(gov.release_granted('imager', 5))
        self.assertFalse(gov.release_granted('imager', 6))
        self.t += gov.GRANT_TTL_S
        self.assertFalse(gov.release_granted('imager', 5))
        gov.grant_release('imager', 5)
        gov.revoke_grant('imager', 5)
        self.assertFalse(gov.release_granted('imager', 5))


class FitsAloneTest(SimpleTestCase):

    def test_without_a_card_reading_fits_alone_compares_to_the_total_and_says_nothing_without_a_gpu(self):
        """Ce que la carte peut LIBÉRER fait foi depuis le 2026-11-05 (`tests_vram_ledger.
        CardCeilingTest`) ; sans relevé de la carte, son total, comme avant."""
        with mock.patch.object(gov, 'total_vram_gb', return_value=24.0), \
                mock.patch.object(gov, 'card_ceiling_gb', return_value=None):
            self.assertTrue(gov.fits_alone(21.0))
            self.assertFalse(gov.fits_alone(32.5))
        with mock.patch.object(gov, 'total_vram_gb', return_value=0.0):
            self.assertIsNone(gov.fits_alone(1.0))


class _FakeTenant:
    """Un tenant qui compte ce qu'on lui demande."""

    def __init__(self, name, *, resident=2, busy=False):
        self.resident, self.busy, self.restored = resident, busy, 0
        self.tenant = gov.Tenant(name, unload=self._unload, restore=self._restore,
                                 is_busy=lambda: self.busy)

    def _unload(self):
        n, self.resident = self.resident, 0
        return n

    def _restore(self):
        self.restored += 1


class ReleaseChannelTest(_WithRegistry):

    def _as(self, pid):
        return mock.patch.object(gov, 'tenant_id', return_value=pid)

    def test_a_request_is_served_by_a_tenant_in_another_process_and_acknowledged(self):
        request_id = gov.request_release(20.0, requester='4242', reason='imager #7')
        self.assertIn(request_id, gov.pending_release_requests())
        holder = _FakeTenant('worker-studio')
        with self._as('5000'):
            freed = gov.serve_release_requests(holder.tenant)
        self.assertEqual((freed, holder.resident), (2, 0))
        self.assertEqual(gov.release_acks(request_id)['5000']['freed'], 2)
        with self._as('5000'):                        # un second passage ne refait rien
            self.assertEqual(gov.serve_release_requests(holder.tenant), 0)

    def test_a_busy_tenant_says_so_and_keeps_its_models(self):
        request_id = gov.request_release(20.0, requester='4242')
        holder = _FakeTenant('tts', busy=True)
        with self._as('6000'):
            self.assertEqual(gov.serve_release_requests(holder.tenant), 0)
        self.assertEqual(holder.resident, 2)
        self.assertTrue(gov.release_acks(request_id)['6000']['busy'])

    def test_a_busy_tenant_unloads_once_its_task_is_over_while_the_request_lives(self):
        """2026-12-22 — le premier acquittement « occupé » valait pour toujours : le service ne se
        déchargeait jamais pour cette demande, et le requérant attendait jusqu'au bout de son délai."""
        request_id = gov.request_release(20.0, requester='4242')
        holder = _FakeTenant('tts', busy=True)
        with self._as('6000'):
            gov.serve_release_requests(holder.tenant)
            holder.busy = False
            self.assertEqual(gov.serve_release_requests(holder.tenant), 2)
            self.assertEqual(gov.serve_release_requests(holder.tenant), 0, 'servie une fois')
        ack = gov.release_acks(request_id)['6000']
        self.assertEqual((ack['freed'], ack['busy']), (2, False))

    def test_a_worker_with_a_task_running_keeps_its_models_for_a_full_request_too(self):
        """Relu à contexte neuf le 2026-12-22 — le worker se déclare par `contract_tenant`, sans
        `is_busy` : seule la tâche que le squelette pose à son nom dit qu'il travaille. La demande
        CIBLÉE la lisait, la COMPLÈTE non : le worker se serait déchargé sous sa tâche en cours. Et
        l'acquittement « occupé » ne se réécrit pas à chaque passage."""
        request_id = gov.request_release(20.0, requester='4242')
        worker = _FakeTenant('celery:7000')
        worker.tenant._is_busy = None                                 # comme `contract_tenant`
        with self._as('7000'):
            token = gov.task_started('imager', 9, 12.0)
            with mock.patch.object(gov, 'acknowledge_release',
                                   wraps=gov.acknowledge_release) as ack:
                self.assertEqual(gov.serve_release_requests(worker.tenant), 0)
                self.assertEqual(gov.serve_release_requests(worker.tenant), 0)
            self.assertEqual(ack.call_count, 1, 'acquitté « occupé » une fois')
            self.assertEqual(worker.resident, 2)
            self.assertTrue(gov.release_acks(request_id)['7000']['busy'])
            gov.task_finished(token)
            self.assertEqual(gov.serve_release_requests(worker.tenant), 2, 'sa tâche finie')

    def test_the_requester_never_unloads_itself_for_its_own_request(self):
        gov.request_release(20.0, requester='4242')
        me = _FakeTenant('gpu-worker')
        self.assertEqual(gov.serve_release_requests(me.tenant), 0)
        self.assertEqual(me.resident, 2)

    def test_restore_happens_once_after_the_request_is_closed(self):
        request_id = gov.request_release(20.0, requester='4242')
        holder = _FakeTenant('tts')
        with self._as('6000'):
            gov.serve_release_requests(holder.tenant)
            self.assertEqual(holder.restored, 0)      # la demande vit encore
            gov.close_release_request(request_id)
            gov.serve_release_requests(holder.tenant)
            gov.serve_release_requests(holder.tenant)
        self.assertEqual(holder.restored, 1)
        self.assertEqual(gov.release_acks(request_id), {})

    def test_a_tenant_that_freed_nothing_does_not_restore(self):
        request_id = gov.request_release(20.0, requester='4242')
        holder = _FakeTenant('empty', resident=0)
        with self._as('6000'):
            gov.serve_release_requests(holder.tenant)
            gov.close_release_request(request_id)
            gov.serve_release_requests(holder.tenant)
        self.assertEqual(holder.restored, 0)

    # ── Une demande CIBLÉE : le bouton du model manager (2026-11-03) ───────────────────────────

    KEY = 'huggingface:bardsai/pii'

    def _targeted(self, *, busy=False, holds=True, unload_model='default'):
        """Un tenant `6000` qui tient (ou non) le modèle → `(id de demande, déchargés, appels)`."""
        calls = []
        unload = (lambda key: calls.append(key) or True) if unload_model == 'default' else unload_model
        tenant = gov.Tenant('privacy', unload=lambda: 99, is_busy=lambda: busy, unload_model=unload)
        request_id = gov.request_release(0.0, requester='4242', models=[self.KEY])
        owners = {'wama.x.Pii:6000#@pii': 1.5} if holds else {'wama.x.Pii:7000#@pii': 1.5}
        with self._as('6000'), mock.patch.object(gov, 'reservations', return_value=owners), \
                mock.patch.object(gov, 'model_keys_of', return_value=[self.KEY]):
            freed = gov.serve_release_requests(tenant)
        return request_id, freed, calls

    def test_the_holder_unloads_the_named_model_and_only_it(self):
        request_id, freed, calls = self._targeted()
        self.assertEqual((1, [self.KEY]), (freed, calls), 'never `unload()`, which would empty the process')
        self.assertEqual(1, gov.release_acks(request_id)['6000']['freed'])

    def test_a_tenant_that_does_not_hold_it_stays_silent(self):
        request_id, freed, calls = self._targeted(holds=False)
        self.assertEqual((0, []), (freed, calls))
        self.assertEqual({}, gov.release_acks(request_id), 'its silence must not read as a refusal')

    def test_a_busy_holder_keeps_it_and_says_so(self):
        request_id, freed, calls = self._targeted(busy=True)
        self.assertEqual((0, []), (freed, calls))
        self.assertTrue(gov.release_acks(request_id)['6000']['busy'])

    def test_a_running_task_keeps_its_model(self):
        """The `solo` worker is never busy by itself: unloading under its task would crash it."""
        with mock.patch.object(gov, 'running_tasks', return_value=[{'tenant': '6000'}]):
            request_id, freed, calls = self._targeted()
        self.assertEqual((0, []), (freed, calls))
        self.assertTrue(gov.release_acks(request_id)['6000']['busy'])

    def test_a_tenant_without_a_targeted_unload_frees_nothing(self):
        _request_id, freed, _calls = self._targeted(unload_model=None)
        self.assertEqual(0, freed)

    def test_a_targeted_request_does_not_silence_the_assistant(self):
        gov.request_release(0.0, requester='4242', models=[self.KEY])
        self.assertFalse(gov.release_in_progress())
        gov.request_release(5.0, requester='4242')
        self.assertTrue(gov.release_in_progress(), 'a release of the card still does')

    def _unload(self, resident_after, *, acks=None):
        with mock.patch('wama.model_manager.services.memory_manager.MemoryManager.unload_model',
                        return_value=False), \
                mock.patch.object(gov, 'resident_models', side_effect=resident_after), \
                mock.patch.object(gov, 'release_acks', return_value=acks or {}), \
                mock.patch('time.sleep'):
            return gov.unload_resident(self.KEY, timeout_s=0.05, poll_s=0.0)

    def test_a_model_of_another_process_is_unloaded_through_the_channel(self):
        """LE défaut signalé : `Failed to unload huggingface:bardsai/…` — il vit dans un service."""
        ok, message = self._unload([{self.KEY: 1.5}, {self.KEY: 1.5}, {}])
        self.assertTrue(ok, message)
        self.assertEqual({}, gov.pending_release_requests(), 'the request is closed afterwards')

    def test_a_busy_holder_is_named_as_the_reason(self):
        ok, message = self._unload(lambda: {self.KEY: 1.5}, acks={'6000': {'busy': True}})
        self.assertFalse(ok)
        self.assertIn('tâche', message)

    def test_a_holder_that_cannot_unload_one_model_is_not_called_silent(self):
        ok, message = self._unload(lambda: {self.KEY: 1.5}, acks={'6000': {'freed': 0, 'busy': False}})
        self.assertFalse(ok)
        self.assertIn('ne sait pas', message)

    def test_silence_is_said_not_a_bare_failure(self):
        ok, message = self._unload(lambda: {self.KEY: 1.5})
        self.assertFalse(ok)
        self.assertIn("n'a pas répondu", message)

    def test_a_model_that_is_not_loaded_is_said_too(self):
        ok, message = self._unload(lambda: {})
        self.assertFalse(ok)
        self.assertIn("n'est pas chargé", message)
        self.assertEqual({}, gov.pending_release_requests(), 'nothing was asked of anyone')

    # ── Faire de la place avec ce que plus personne n'emploie (2026-12-28) ─────────────────────

    def _room(self, needed, lines, *, free=1.0, **options):
        """`lines` : `{key: (tenant, gb, idle seconds)}` ; each unloading gives its GB back."""
        from wama.model_manager.services.memory_manager import MemoryManager
        left, gone = {'free': free}, []
        rows = [{'owner': f'wama.x.M:{tenant}#{key}' if tenant else f'ollama#{key}', 'model_key': key,
                 'vram_gb': gb, 'idle_seconds': idle} for key, (tenant, gb, idle) in lines.items()]

        def unload(key):
            gone.append(key)
            left['free'] += lines[key][1]
            return True
        kept_warm = mock.Mock(keep_resident=True)
        with mock.patch.object(gov, 'idle_models', side_effect=lambda after: sorted(
                (r for r in rows if r['idle_seconds'] >= after), key=lambda r: -r['idle_seconds'])), \
                mock.patch.object(gov, 'reservations', return_value={r['owner']: r['vram_gb'] for r in rows}), \
                mock.patch.object(gov, 'model_keys_of', side_effect=lambda owner: [owner.split('#')[1]]), \
                mock.patch.object(gov, 'effective_free_gb', side_effect=lambda: left['free']), \
                mock.patch.object(gov, '_listening_tenants', return_value={'4242', '6000', '7000'}), \
                mock.patch.object(gov, 'release_cached_vram') as emptied, \
                mock.patch('wama.common.backends.manager.backend_for_key',
                           side_effect=lambda key: kept_warm if key == 'voice' else None), \
                mock.patch.object(MemoryManager, 'unload_model', side_effect=unload), \
                mock.patch.object(gov, 'unload_resident', side_effect=lambda key: (unload(key), '')), \
                mock.patch('time.sleep'):
            made, _free = gov.make_room(needed, **options)
        self.assertTrue(emptied.called, 'the memory this process keeps empty goes first')
        return made, gone

    def test_the_longest_unused_models_leave_one_by_one_until_the_place_is_made(self):
        lines = {'recent': ('6000', 4.0, 400), 'oldest': ('6000', 3.0, 9000), 'middle': ('4242', 5.0, 2000)}
        self.assertEqual((True, ['oldest']), self._room(4.0, lines))
        self.assertEqual((True, ['oldest', 'middle']), self._room(8.0, lines))
        self.assertEqual((False, []), self._room(20.0, lines), 'not enough together : nobody leaves')
        self.assertEqual((True, []), self._room(4.0, lines, free=5.0))

    def test_what_serves_never_leaves(self):
        """The voice kept warm, the model asked for, the host Ollama, a process at work or that does not
        listen, a model just used elsewhere, and what the running step has loaded."""
        ours = {'loaded_by_the_step': ('4242', 9.0, 30), 'before_the_step': ('4242', 3.0, 600)}
        self.assertEqual((True, ['before_the_step']), self._room(4.0, ours, since=self.t - 60))
        self.assertEqual((False, []), self._room(12.0, ours, since=self.t - 60))
        self.assertEqual((True, ['before_the_step', 'loaded_by_the_step']), self._room(12.0, ours),
                         'between two tasks, all of its own models may leave')
        for case, lines, options in (
                ('the voice', {'voice': ('6000', 9.0, 9000)}, {}),
                ('the model asked for', {'mine': ('4242', 9.0, 9000)}, {'keep': ('mine',)}),
                ('the host', {'host': (None, 9.0, 9000)}, {}),
                ('just used elsewhere', {'warm': ('6000', 9.0, gov.ROOM_IDLE_S - 1)}, {}),
                ('nobody listens', {'deaf': ('9999', 9.0, 9000)}, {})):
            with self.subTest(case):
                self.assertEqual((False, []), self._room(5.0, lines, **options))
        # Held here by the running step AND idle elsewhere : asking for it would unload ours first.
        both = [{'owner': f'wama.x.M:{tenant}#twin', 'model_key': 'twin', 'vram_gb': 9.0, 'idle_seconds': idle}
                for tenant, idle in (('4242', 1), ('6000', 9000))]
        with mock.patch.object(gov, 'idle_models', return_value=both), \
                mock.patch.object(gov, '_listening_tenants', return_value={'6000'}), \
                mock.patch('wama.common.backends.manager.backend_for_key', return_value=None):
            self.assertEqual([], gov._leaving_models(since=self.t - 60))
            self.assertEqual(2, len(gov._leaving_models()))
        elsewhere = {'other': ('6000', 9.0, 9000)}
        self.assertEqual((True, ['other']), self._room(5.0, elsewhere))
        with mock.patch.object(gov, 'busy_tenants', return_value={'6000'}):
            self.assertEqual((False, []), self._room(5.0, elsewhere))
        with mock.patch.object(gov, 'running_tasks', return_value=[{'tenant': 6000}]):
            self.assertEqual((False, []), self._room(5.0, elsewhere))

    #: Les services déclarés qui ne tiennent AUCUN poids, et pourquoi.
    SERVICES_WITHOUT_WEIGHTS = {
        'wama.common.vectors.service': "Ollama tient ses modèles ; le client réserve par espace",
        # 2026-12-19 : son tenant (décharger `translategemma` de l'Ollama hôte) doublait le chemin
        # du gouverneur, qui décharge l'hôte lui-même (`release_ollama_host`, `unload_resident`).
        'wama.common.translation.service': "Ollama tient son modèle ; le gouverneur décharge l'hôte",
    }

    def test_every_model_hosting_service_listens_for_release(self):
        """Lu dans le code : le service privacy vivait hors du canal, ses 2,6 Go hors d'atteinte. Et
        chacun sert aussi la demande CIBLÉE (`unload_model`, le geste « Décharger » du model
        manager) : le service de voix était le seul sans elle (audit du 2026-12-19). La liste vient
        de la déclaration des services (`scripts/wama_services.sh`) — elle omettait TensorFlow et le
        service des environnements, écrite à la main. Depuis le squelette commun des services
        (2026-12-19), un service DONNE son tenant (`state.start(…, tenant=…)`) et c'est le squelette
        qui l'écoute (`service_app.ServiceState.startup`)."""
        import re
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR)
        script = (base / 'scripts' / 'wama_services.sh').read_text(encoding='utf-8')
        modules = re.findall(r'^\s+\w+\)\s+echo "([\w.]+) \d+ ', script, re.M)
        modules.append(re.search(r'^WAMA_ENVIRONMENT_SERVICE_MODULE="([\w.]+)"', script, re.M).group(1))
        self.assertGreaterEqual(len(modules), 5, modules)
        files = ['wama/celery.py'] + [m.replace('.', '/') + '.py' for m in modules
                                      if m not in self.SERVICES_WITHOUT_WEIGHTS]
        skeleton = (base / 'wama/common/services/service_app.py').read_text(encoding='utf-8')
        self.assertIn('start_release_listener(self._tenant())', skeleton)
        for rel in files:
            with self.subTest(service=rel):
                source = (base / rel).read_text(encoding='utf-8')
                listens = r'start_release_listener\(' if rel == 'wama/celery.py' else r'tenant=_tenant\b'
                self.assertRegex(source, listens)
                self.assertRegex(source, r'contract_tenant\(|unload_model=', 'no targeted unload')

    def test_a_request_whose_requester_died_expires_with_its_acks(self):
        request_id = gov.request_release(20.0, requester='4242')
        gov.acknowledge_release(request_id, '1', freed=1)
        self.t += gov.REQUEST_TTL_S + 1
        self.assertEqual(gov.pending_release_requests(), {})
        self.assertEqual(gov.release_acks(request_id), {})

    def test_a_tenant_whose_probe_fails_is_treated_as_busy(self):
        def boom():
            raise RuntimeError('probe')
        t = gov.Tenant('x', unload=lambda: 1, is_busy=boom)
        self.assertTrue(t.is_busy())

    def test_the_contract_tenant_unloads_through_the_existing_brick(self):
        """`MemoryManager.release_vram` — contrat ET hors-contrat (`_VRAM_UNLOADERS`), pas seulement
        `unload_live_backends` (1re version, revérifiée le 20/09)."""
        with mock.patch('wama.model_manager.services.memory_manager.MemoryManager.release_vram',
                        return_value=3) as m:
            self.assertEqual(gov.contract_tenant('gpu').unload(), 3)
        m.assert_called_once_with()


class CudaCapTest(SimpleTestCase):
    """Le plafond de l'allocateur CUDA (2026-12-22, décision de Fabien) : posé à la PREMIÈRE
    allocation — poser le plafond ouvrait le contexte CUDA, 386 Mio que tout processus tenait sans
    rien charger —, et jamais retiré par un backend."""

    def setUp(self):
        patcher = mock.patch.object(gov, '_cuda_configured', False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _torch(self, *, lazy=True, initialized=False):
        torch = mock.MagicMock()
        torch.cuda.is_available.return_value = True
        torch.cuda.is_initialized.return_value = initialized
        torch.cuda.get_device_properties.return_value.total_memory = 24 * 1024 ** 3
        if not lazy:
            del torch.cuda._lazy_call
        return torch

    def test_the_cap_waits_for_the_first_allocation_and_is_set_there(self):
        torch = self._torch()
        with mock.patch.dict(sys.modules, {'torch': torch}):
            self.assertTrue(gov.configure_cuda_process())
            torch.cuda.set_per_process_memory_fraction.assert_not_called()
            (queued,), _ = torch.cuda._lazy_call.call_args
            queued()
        torch.cuda.set_per_process_memory_fraction.assert_called_once_with(gov.ALLOCATOR_CAP_FRACTION)

    def test_cuda_already_open_or_without_the_queue_the_cap_is_set_at_once(self):
        for torch in (self._torch(initialized=True), self._torch(lazy=False)):
            with mock.patch.object(gov, '_cuda_configured', False), \
                    mock.patch.dict(sys.modules, {'torch': torch}):
                self.assertTrue(gov.configure_cuda_process())
            torch.cuda.set_per_process_memory_fraction.assert_called_once_with(
                gov.ALLOCATOR_CAP_FRACTION)

    def test_unloading_gives_back_the_cap_of_the_governor_never_one(self):
        torch = self._torch(initialized=True)
        with mock.patch.dict(sys.modules, {'torch': torch}):
            self.assertTrue(gov.restore_cuda_cap())
        torch.cuda.set_per_process_memory_fraction.assert_called_once_with(gov.ALLOCATOR_CAP_FRACTION)

    def test_giving_the_cap_back_never_opens_a_context(self):
        """Un `unload()` sans moteur chargé (contexte fermé) : régler la fraction ouvrirait les
        386 Mio que la pose différée épargne (relecteur neuf, 2026-12-22)."""
        torch = self._torch(initialized=False)
        with mock.patch.dict(sys.modules, {'torch': torch}):
            self.assertFalse(gov.restore_cuda_cap())
        torch.cuda.set_per_process_memory_fraction.assert_not_called()

    def test_no_code_sets_the_cap_of_the_process_but_the_governor(self):
        """Un seul chemin : seul le gouverneur règle la fraction (ACE-Step la rendait à 1.0, YuE2
        recopiait la valeur) — dans les trois racines de code, comme `tests_install_route`. Le code
        VENDORISÉ, lui, la règle : c'est pourquoi on la rend (`restore_cuda_cap`)."""
        import ast
        from pathlib import Path
        repo = Path(gov.__file__).resolve().parents[3]
        found = []
        for top in ('wama', 'wama_lab', 'wama_data'):
            for path in (repo / top).rglob('*.py'):
                parts = path.relative_to(repo).parts
                if ('vendor' in parts or path.name.startswith('tests')
                        or 'tests' in parts or path.name == 'resource_governor.py'):
                    continue
                try:
                    tree = ast.parse(path.read_text(encoding='utf-8'))
                except (SyntaxError, UnicodeDecodeError):
                    continue
                for node in ast.walk(tree):
                    if (isinstance(node, ast.Attribute)
                            and node.attr == 'set_per_process_memory_fraction'):
                        found.append(f'{path.relative_to(repo)}:{node.lineno}')
        self.assertEqual([], found)

    def test_the_cap_in_bytes_follows_the_card(self):
        with mock.patch.object(gov, 'total_vram_gb', return_value=24.0):
            self.assertEqual(int(24 * gov.ALLOCATOR_CAP_FRACTION * 1024 ** 3), gov.process_cap_bytes())
        with mock.patch.object(gov, 'total_vram_gb', return_value=0.0):
            self.assertIsNone(gov.process_cap_bytes())


class WorkerRegistersItselfTest(SimpleTestCase):

    def test_the_celery_worker_hook_starts_the_release_listener_as_a_contract_tenant(self):
        from wama.celery import _wama_configure_worker_resources
        with mock.patch.object(gov, 'configure_cuda_process', return_value=True), \
                mock.patch('wama.common.backends.base.start_reservation_heartbeat', return_value=True), \
                mock.patch.object(gov, 'start_release_listener', return_value=True) as start:
            _wama_configure_worker_resources()
        start.assert_called_once()
        tenant = start.call_args.args[0]
        self.assertIsInstance(tenant, gov.Tenant)
        self.assertTrue(tenant.name.startswith('celery:'))
        self.assertFalse(tenant.is_busy())


class ObtainVramTest(_WithRegistry):

    def test_obtaining_waits_for_the_probe_not_for_the_acks_and_closes_the_request(self):
        with mock.patch.object(gov, 'effective_free_gb', side_effect=[1.0, 1.0, 30.0]), \
                mock.patch('time.sleep'):
            ok, libre = gov.obtain_vram(20.0, requester='4242', timeout_s=60, poll_s=0)
        self.assertEqual((ok, libre), (True, 30.0))
        self.assertEqual(gov.pending_release_requests(), {})

    def test_a_timeout_is_said_with_who_stayed_busy_and_the_request_is_closed(self):
        lines = []
        with mock.patch.object(gov, 'effective_free_gb', return_value=2.0), \
                mock.patch.object(gov, 'request_release', return_value='req1'), \
                mock.patch.object(gov, 'release_acks',
                                  return_value={'6000': {'busy': True}, '5000': {'freed': 1}}):
            ok, libre = gov.obtain_vram(20.0, requester='4242', timeout_s=0,
                                        console=lines.append)
        self.assertEqual((ok, libre), (False, 2.0))
        self.assertIn("occupés : ['6000']", lines[0])
        self.assertEqual(gov.pending_release_requests(), {})

    def _obtain_once_answered(self, *, holders=None, acks=None, probes=(19.5,)):
        """`obtain_vram(stop_once_answered=True)` sous une horloge qui avance de 100 s par lecture :
        sans l'arrêt, c'est le délai (3600 s) qui finirait l'attente."""
        import itertools
        lines, probes = [], iter(list(probes) + [probes[-1]] * 100)
        patches = [mock.patch.object(gov, 'effective_free_gb', side_effect=lambda: next(probes)),
                   mock.patch('time.sleep'),
                   mock.patch('time.monotonic', side_effect=itertools.count(0, 100))]
        if holders is not None:
            patches.append(mock.patch.object(gov, 'reservations', side_effect=lambda **_: holders))
        if acks is not None:
            patches.append(mock.patch.object(gov, 'release_acks', return_value=acks))
        for p in patches:
            p.start()
        try:
            result = gov.obtain_vram(20.6, requester='4242', timeout_s=3600, poll_s=0,
                                     console=lines.append, stop_once_answered=True)
        finally:
            for p in reversed(patches):
                p.stop()
        return result, lines

    def test_asking_for_the_whole_emptied_card_stops_once_every_listening_holder_answered(self):
        """2026-12-22 — une tâche de développement, ou l'accord d'une card, demande la carte : la
        demande ne vit que le temps d'obtenir (elle rend l'assistant muet). Elle se clôt quand
        chaque process qui tient une ligne ET écoute a répondu — déchargé ou occupé — ; une ligne
        d'un process qui n'écoute pas ne répondra jamais. Relu à contexte neuf : la version d'avant
        attendait tout le délai pour une ligne de gunicorn ou d'un sous-processus."""
        (ok, free), lines = self._obtain_once_answered()
        self.assertEqual((ok, free), (False, 19.5))
        self.assertIn('plus rien à libérer', lines[0])
        self.assertEqual(gov.pending_release_requests(), {})
        self.redis.hset(gov._TENANTS_KEY, 'tts_service', '6000')        # le service de voix écoute
        holders = {'Kokoro:6000#tts': 0.5}
        (ok, free), _ = self._obtain_once_answered(holders=holders, probes=(19.0, 19.0, 19.0, 21.0))
        self.assertEqual((ok, free), (True, 21.0), 'un détenteur qui écoute et n\'a pas répondu')
        (ok, free), lines = self._obtain_once_answered(holders=holders, acks={'6000': {'busy': True}})
        self.assertEqual(ok, False)
        self.assertIn("occupés jusqu'à la fin de leur tâche : ['6000']", lines[0])
        (ok, _), lines = self._obtain_once_answered(holders={'Kokoro:7000#tts': 0.5})
        self.assertEqual(ok, False, "une ligne d'un process qui n'écoute pas ne fait pas attendre")
        self.assertIn('plus rien à libérer', lines[0])
        with mock.patch.object(gov, 'effective_free_gb', side_effect=[1.0, 1.0, 1.0, 30.0]), \
                mock.patch('time.sleep'):
            self.assertEqual(gov.obtain_vram(20.0, requester='4242', timeout_s=60, poll_s=0),
                             (True, 30.0), "sans l'option, on attend la sonde jusqu'au délai")
