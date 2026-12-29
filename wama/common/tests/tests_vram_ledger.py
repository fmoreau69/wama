"""Le REGISTRE VRAM du gouverneur ne compte plus deux fois une empreinte (2026-09-14).

POURQUOI. Cartographie revérifiée à la demande de Fabien, avant d'activer `vram_needed` :
- le registre ne distinguait pas une ANNONCE (sous-processus, juge de prospection : posée AVANT
  d'allouer) d'une empreinte MESURÉE (`_wrap_load` publie APRÈS le chargement). Les sondes qui
  voyaient déjà la seconde la retranchaient encore : chaque modèle résident diminuait deux fois
  la VRAM libre annoncée, et `_differer_faute_de_vram` aurait différé À TORT ;
- seul le service TTS rafraîchissait ses lignes : un résident de worker sortait du registre au
  bout du TTL ; un sous-processus plus long que le TTL (audio.cpp) aussi, en pleine exécution ;
- un rechargement idempotent remplaçait la mesure par la valeur déclarée ;
- et AUCUN test ne couvrait le registre : ni sondes, ni TTL, ni inactivité, ni enveloppes.

Aucun GPU : Redis est un dictionnaire, `torch.cuda` est simulé, les mesures sont injectées.
"""
import os
import time
from unittest import mock

from django.test import SimpleTestCase

from wama.common.backends import base
from wama.common.services import resource_governor as gov


SYSTEM_MONITOR = 'wama.common.services.system_monitor.SystemMonitor.get_gpu_info'


def _card_with(free_gb):
    """La carte (nvidia-smi) qui dit `free_gb` libres."""
    return mock.patch(SYSTEM_MONITOR, return_value=[{'memory_free_gb': free_gb}])


class _FauxRedis:
    """Le sous-ensemble de l'API Redis qu'emploie le gouverneur — valeurs en `str`."""

    def __init__(self):
        self.h = {}

    def hset(self, key, field, value):
        self.h.setdefault(key, {})[field] = str(value)
        return 1

    def hsetnx(self, key, field, value):
        d = self.h.setdefault(key, {})
        if field in d:
            return 0
        d[field] = str(value)
        return 1

    def hdel(self, key, *fields):
        d = self.h.get(key, {})
        n = 0
        for f in fields:
            if f in d:
                del d[f]
                n += 1
        return n

    def hgetall(self, key):
        return dict(self.h.get(key, {}))

    def hget(self, key, field):
        return self.h.get(key, {}).get(field)

    def expire(self, key, ttl):
        return True


class _AvecRegistre(SimpleTestCase):

    def setUp(self):
        self.redis = _FauxRedis()
        self.t = 1_000_000.0
        for cible, kw in ((gov, {'_redis': mock.Mock(return_value=self.redis)}),
                          (gov, {'_now': mock.Mock(side_effect=lambda: self.t)})):
            p = mock.patch.multiple(cible, **kw)
            p.start()
            self.addCleanup(p.stop)
        # La vraie carte ne se lit pas ici : une annonce y relèverait l'occupation du poste, et sa
        # part « réalisée » dépendrait de ce que fait l'écran pendant le test. Un test la pose.
        p = mock.patch(SYSTEM_MONITOR, return_value=None)
        p.start()
        self.addCleanup(p.stop)

    def annexe(self, key):
        return self.redis.hgetall(key)


class DeadOwnerTest(_AvecRegistre):
    """Une ligne dont le process écrivain est MORT sort du registre sans attendre le TTL
    (2026-09-29 : après une relance, 4 lignes sur 8 tenues par des pid morts — « 4 chargés,
    7 inactifs » à l'écran, ~24 Go fantômes retranchés du tirage pendant une heure)."""

    SPACE = 'boot-a/pid:[1]'

    def setUp(self):
        super().setUp()
        p = mock.patch.object(gov, '_pid_space', return_value=self.SPACE)
        p.start()
        self.addCleanup(p.stop)
        self.alive = mock.patch('wama.common.utils.process_control._pid_alive',
                                side_effect=lambda pid: int(pid) == os.getpid())
        self.alive.start()
        self.addCleanup(self.alive.stop)

    def _own(self, key='transcriber:whisper'):
        return f'b.B:{os.getpid()}#{key}'

    def test_the_writer_marks_its_own_line_and_nobody_else_s(self):
        gov.reserve_vram(self._own(), 10.0)
        gov.reserve_vram('ollama-host#ollama:qwen3.8:latest', 17.0)   # posée par la synchro
        self.assertEqual({self._own(): self.SPACE}, self.annexe(gov._PID_SPACE_KEY))

    def test_a_line_whose_writer_died_is_purged_with_its_annexes(self):
        gov.reserve_vram(self._own(), 10.0)
        ghost = self._own().replace(f':{os.getpid()}#', ':999999#')
        self.redis.hset(gov._LEDGER_KEY, ghost, f'10.0:{self.t:.0f}')
        self.redis.hset(gov._PID_SPACE_KEY, ghost, self.SPACE)
        self.assertEqual({'transcriber:whisper': 10.0}, gov.resident_models())
        self.assertNotIn(ghost, self.annexe(gov._LEDGER_KEY))
        self.assertNotIn(ghost, self.annexe(gov._PID_SPACE_KEY))

    def test_a_dead_pid_from_another_pid_space_proves_nothing(self):
        """Contre-épreuve : un lecteur qui ne voit pas les mêmes pid (Windows, autre hôte, autre
        distribution) ne conclut pas à la mort — la ligne attend son TTL."""
        ghost = 'b.B:999999#transcriber:whisper'
        self.redis.hset(gov._LEDGER_KEY, ghost, f'10.0:{self.t:.0f}')
        self.redis.hset(gov._PID_SPACE_KEY, ghost, 'boot-b/pid:[2]')
        self.assertEqual({'transcriber:whisper': 10.0}, gov.resident_models())

    def test_an_unmarked_line_waits_for_its_ttl(self):
        """Ligne posée par l'ancien code (sans marqueur) : pas de constat positif, pas de purge."""
        ghost = 'b.B:999999#transcriber:whisper'
        self.redis.hset(gov._LEDGER_KEY, ghost, f'10.0:{self.t:.0f}')
        self.assertIn('transcriber:whisper', gov.resident_models())
        self.t += gov.RESERVATION_TTL_S + 1
        self.assertEqual({}, gov.resident_models())

    def test_a_running_task_of_a_dead_worker_is_no_longer_running(self):
        """Le JUMEAU (`running_tasks`) : la ligne d'un worker tué restait « en cours » jusqu'à
        son ttl (3 h au transcriber) et faussait `gpu_is_busy()` et la file globale."""
        import json
        mine = gov.task_started('transcriber', 7, 4.0)
        ghost = 'transcriber:741:999999'
        self.redis.hset(gov._TASKS_KEY, ghost, json.dumps({
            'app': 'transcriber', 'item': 741, 'tenant': '999999', 'ts': self.t,
            'ttl': 3 * 3600, 'pid_space': self.SPACE}))
        self.assertEqual([mine], [t['token'] for t in gov.running_tasks()])
        self.assertNotIn(ghost, self.annexe(gov._TASKS_KEY))

    def test_a_dead_worker_seen_from_another_pid_space_keeps_its_task(self):
        """Contre-épreuve : sans le même espace de pid, le ttl reste seul juge."""
        import json
        ghost = 'transcriber:741:999999'
        self.redis.hset(gov._TASKS_KEY, ghost, json.dumps({
            'app': 'transcriber', 'item': 741, 'tenant': '999999', 'ts': self.t,
            'ttl': 3 * 3600, 'pid_space': 'boot-b/pid:[2]'}))
        self.assertEqual([ghost], [t['token'] for t in gov.running_tasks()])

    def test_a_task_without_a_max_duration_lives_as_long_as_its_worker(self):
        """`max_s=0` (factor 0 on the page « Seuils et limites ») : no expiry by time, and a load
        does not give it one ; its death still purges it (revérification 2026-12-23)."""
        token = gov.task_started('transcriber', 7, 4.0, max_s=0)
        self.assertTrue(gov.task_extend(token, 30.0))
        self.assertEqual(0.0, gov._hash_json(gov._TASKS_KEY)[token]['ttl'])
        self.t += 30 * 24 * 3600
        self.assertEqual([token], [t['token'] for t in gov.running_tasks()])
        with mock.patch('wama.common.utils.process_control._pid_alive', return_value=False):
            self.assertEqual([], gov.running_tasks())

    def test_without_its_pid_space_a_task_without_max_duration_keeps_the_default_ttl(self):
        """Counter-proof : a death that cannot be seen leaves the time as the only judge."""
        with mock.patch.object(gov, '_pid_space', return_value=None):
            token = gov.task_started('transcriber', 7, 4.0, max_s=0)
        self.assertEqual(float(gov.TASK_DEFAULT_MAX_S),
                         gov._hash_json(gov._TASKS_KEY)[token]['ttl'])

    def test_owner_pid_reads_both_published_forms(self):
        self.assertEqual(42, gov.owner_pid('m.C:42#@large-v3'))
        self.assertEqual(7, gov.owner_pid('composer.audiocpp:7'))
        self.assertIsNone(gov.owner_pid('ollama-host#ollama:gemma3:4b'))


class SondesTest(_AvecRegistre):

    def test_une_empreinte_allouee_ICI_n_est_retranchee_d_aucune_sonde(self):
        """LE double comptage : la sonde du process (total − son alloué) et le pilote voient déjà
        ce résident ; le retrancher encore le comptait deux fois."""
        gov.reserve_vram('b.B:1#app:m', 8.0, allocated=True)
        self.assertEqual(gov.unseen_reserved_gb('process'), 0.0)
        self.assertEqual(gov.unseen_reserved_gb('card'), 0.0)

    def test_une_empreinte_allouee_AILLEURS_echappe_au_process_mais_pas_au_pilote(self):
        gov.reserve_vram('b.B:1#app:m', 8.0, allocated=True)
        self.redis.hset(gov._ALLOC_KEY, 'b.B:1#app:m', str(os.getpid() + 1))
        self.assertEqual(gov.unseen_reserved_gb('process'), 8.0)
        self.assertEqual(gov.unseen_reserved_gb('card'), 0.0)

    def test_une_ANNONCE_est_retranchee_des_deux_sondes(self):
        gov.reserve_vram('composer.audiocpp:1', 5.0)
        self.assertEqual(gov.unseen_reserved_gb('process'), 5.0)
        self.assertEqual(gov.unseen_reserved_gb('card'), 5.0)

    def test_republier_en_annonce_retire_le_marqueur_alloue(self):
        gov.reserve_vram('b.B:1#app:m', 8.0, allocated=True)
        gov.reserve_vram('b.B:1#app:m', 8.0)
        self.assertEqual(gov.unseen_reserved_gb('card'), 8.0)

    def test_une_sonde_inconnue_est_refusee(self):
        with self.assertRaises(ValueError):
            gov.unseen_reserved_gb('carte')

    def test_effective_free_gb_ne_retranche_du_pilote_que_les_annonces(self):
        gov.reserve_vram('b.B:1#app:m', 10.0, allocated=True)   # déjà hors du libre de la carte
        gov.reserve_vram('composer.audiocpp:1', 5.0)            # pas encore allouée
        with _card_with(12.0):
            self.assertAlmostEqual(gov.effective_free_gb(), 7.0)


class CardProbeTest(_AvecRegistre):
    """Le libre d'une décision se lit à la CARTE (2026-11-04). Sous WSL2 `mem_get_info` ne voit que
    son process : le worker comptait son Whisper deux fois et se voyait 1,2 Go libres pour ~8."""

    def test_the_resident_of_this_worker_outside_torch_is_not_counted_twice(self):
        """LE défaut : Whisper (CTranslate2) tient dans ce process, hors de torch ; la carte l'a déjà
        ôté de son libre."""
        gov.reserve_vram(f'b.Whisper:{os.getpid()}#@large-v3', 3.66, allocated=gov.OUTSIDE_TORCH)
        with _card_with(17.0):
            self.assertAlmostEqual(gov.effective_free_gb(), 17.0)

    def test_a_footprint_outside_torch_stays_unseen_by_the_process_probe(self):
        """Le sens inverse du défaut : `total − memory_allocated` ne le voit pas, même ici."""
        gov.reserve_vram(f'b.Whisper:{os.getpid()}#@large-v3', 3.66, allocated=gov.OUTSIDE_TORCH)
        self.assertAlmostEqual(gov.unseen_reserved_gb('process'), 3.66)
        self.assertEqual(gov.unseen_reserved_gb('card'), 0.0)

    def test_an_announcement_comes_off_what_the_card_says(self):
        gov.reserve_vram('composer.audiocpp:1', 5.0)
        with _card_with(12.0):
            self.assertAlmostEqual(gov.effective_free_gb(), 7.0)

    def test_an_excluded_announcement_does_not_come_off(self):
        gov.reserve_vram('composer.audiocpp:1', 5.0)
        with _card_with(12.0):
            self.assertAlmostEqual(gov.effective_free_gb(exclude='composer.audiocpp:1'), 12.0)

    def test_reading_the_card_opens_no_cuda_context(self):
        with _card_with(12.0), mock.patch('torch.cuda.mem_get_info') as own_view:
            gov.effective_free_gb()
        own_view.assert_not_called()

    def test_the_freest_card_is_the_one_read(self):
        two = [{'memory_free_gb': 3.0}, {'memory_free_gb': 11.0}]
        with mock.patch(SYSTEM_MONITOR, return_value=two):
            self.assertEqual(gov.card_free_gb(), 11.0)

    def test_without_nvidia_smi_the_own_view_and_the_ledger_stand_in(self):
        """Repli : `mem_get_info` ne voit que ce process, le registre dit le reste — y compris
        l'empreinte torch d'un autre process, que la carte aurait vue."""
        go = 1024 ** 3
        gov.reserve_vram('b.B:1#app:m', 8.0, allocated=True)
        self.redis.hset(gov._ALLOC_KEY, 'b.B:1#app:m', str(os.getpid() + 1))
        with mock.patch(SYSTEM_MONITOR, return_value=None), \
                mock.patch('torch.cuda.is_available', return_value=True), \
                mock.patch('torch.cuda.mem_get_info', return_value=(20 * go, 24 * go)):
            self.assertAlmostEqual(gov.effective_free_gb(), 12.0)

    def test_nothing_readable_is_no_free_memory(self):
        with mock.patch(SYSTEM_MONITOR, return_value=None), \
                mock.patch('torch.cuda.is_available', return_value=False):
            self.assertEqual(gov.effective_free_gb(), 0.0)


class CycleDeVieTest(_AvecRegistre):

    #: Clés ÉCRITES EN DUR, pas `gov._SIDE_KEYS` : une garde qui bouclerait sur la constante du
    #: code testé se tairait si la constante était vidée (mesuré par mutant le 2026-09-14).
    ANNEXES = ('wama:vram:last_used', 'wama:vram:allocated', 'wama:vram:loaded_at')

    def test_liberer_emporte_usage_chargement_et_marqueur(self):
        owner = 'b.B:1#app:m'
        gov.reserve_vram(owner, 8.0, allocated=True)
        gov.mark_used(owner)
        for key in self.ANNEXES:
            self.assertIn(owner, self.annexe(key), f'{key} doit être posé avant la libération')
        gov.release_reservation(owner)
        for key in ('wama:vram:reservations', *self.ANNEXES):
            self.assertNotIn(owner, self.annexe(key), key)

    def test_un_modele_recharge_n_herite_pas_de_l_inactivite_de_sa_vie_anterieure(self):
        owner = 'b.B:1#app:m'
        gov.reserve_vram(owner, 8.0)
        gov.mark_used(owner)
        gov.release_reservation(owner)
        self.t += 2000
        gov.reserve_vram(owner, 8.0)                  # rechargé à l'instant
        self.assertEqual(gov.idle_models(300), [])

    def test_le_battement_ne_remet_pas_a_zero_l_inactivite_d_un_modele_jamais_utilise(self):
        owner = 'b.B:1#app:m'
        gov.reserve_vram(owner, 8.0)                  # chargement
        self.t += 700
        gov.reserve_vram(owner, 8.0)                  # battement
        self.t += 200
        inactifs = gov.idle_models(300)
        self.assertEqual([m['owner'] for m in inactifs], [owner])
        self.assertEqual(inactifs[0]['idle_seconds'], 900)

    def test_une_ligne_perimee_emporte_ses_annexes(self):
        owner = 'b.B:1#app:m'
        gov.reserve_vram(owner, 8.0, allocated=True)
        gov.mark_used(owner)
        self.t += gov.RESERVATION_TTL_S + 1
        self.assertEqual(gov.reservations(), {})
        for key in self.ANNEXES:
            self.assertNotIn(owner, self.annexe(key), key)

    def test_a_use_outlives_the_release_until_it_is_handed_to_the_catalogue(self):
        """`AIModel.last_used_at` (2026-12-06) : un modèle déchargé avant le passage de la
        persistance garde son usage — hash À PART, hors des annexes que la libération emporte."""
        owner = 'b.B:1#app:m'
        gov.reserve_vram(owner, 8.0, allocated=True)
        self.t += 30
        gov.mark_used(owner)
        gov.release_reservation(owner)
        self.assertEqual(gov.seen_models(), {owner: self.t})
        self.assertEqual(gov.forget_seen({owner: self.t}), 1)
        self.assertEqual(gov.seen_models(), {})

    def test_a_holding_alone_counts_as_a_use(self):
        """Un sous-processus ou la résidence de l'Ollama hôte ne passe que par `reserve_vram`."""
        gov.reserve_vram('ollama-host#ollama:gemma3:4b', 3.0)
        self.assertIn('ollama-host#ollama:gemma3:4b', gov.seen_models())

    def test_a_newer_use_noted_after_the_reading_is_kept(self):
        owner = 'b.B:1#app:m'
        gov.mark_used(owner)
        read = gov.seen_models()[owner]
        self.t += 60
        gov.mark_used(owner)
        self.assertEqual(gov.forget_seen({owner: read}), 0)
        self.assertEqual(gov.seen_models(), {owner: self.t})

    def test_une_residence_bornee_expire_avec_elle(self):
        gov.reserve_vram('memory-embed#ollama:bge-m3:latest', 1.0, expires_in_s=300)
        self.t += 299
        self.assertIn('memory-embed#ollama:bge-m3:latest', gov.reservations())
        self.t += 2
        self.assertEqual(gov.reservations(), {})


class ReservationDeBlocTest(_AvecRegistre):

    def test_un_bloc_plus_long_que_le_TTL_garde_sa_ligne_vivante_puis_la_rend(self):
        """audio.cpp : `timeout = 1800 + 30 × durée` s, au-delà du TTL dès 60 s d'audio."""
        owner = 'composer.audiocpp:1'
        with mock.patch.object(gov, 'RESERVATION_HEARTBEAT_S', 0.01):
            with gov.vram_reservation(owner, 13.0):
                self.t += gov.RESERVATION_TTL_S * 2
                time.sleep(0.2)
                self.assertIn(owner, gov.reservations())
            time.sleep(0.05)
            self.assertNotIn(owner, gov.reservations(), 'aucune ligne fantôme après le bloc')


class OllamaTest(_AvecRegistre):

    def test_decharger_un_modele_ollama_retire_sa_ligne_de_residence(self):
        from wama.model_manager.services.memory_manager import MemoryManager
        gov.reserve_vram(gov.ollama_host_owner('gemma3:4b'), 3.0)
        with mock.patch('requests.post') as post:
            post.return_value.raise_for_status.return_value = None
            self.assertTrue(MemoryManager.unload_model('ollama:gemma3:4b'))
        self.assertEqual(gov.reservations(), {})

    def test_la_convention_d_owner_rattache_la_ligne_au_catalogue(self):
        self.assertEqual(gov.model_key_of(gov.ollama_host_owner('gemma3:4b')), 'ollama:gemma3:4b')


class _FauxBackend(base.BaseModelBackend):
    recommended_vram_gb = 6.0

    def __init__(self):
        self._current_model = None
        self.charge = False
        self.refus = False

    def load(self, model=None):
        if self.refus:
            return False
        self._current_model = model or 'm'
        self.charge = True
        return True

    @property
    def is_loaded(self):
        return self.charge

    def unload(self):
        self.charge = False
        self._current_model = None

    def process(self, **kwargs):
        return None


class EnveloppeTest(_AvecRegistre):

    def setUp(self):
        super().setUp()
        from wama.model_manager.services import memory_manager
        unloaders = dict(memory_manager._VRAM_UNLOADERS)
        vivants = set(base._LIVE_BACKENDS)

        def restaurer():
            memory_manager._VRAM_UNLOADERS.clear()
            memory_manager._VRAM_UNLOADERS.update(unloaders)
            for instance in list(base._LIVE_BACKENDS):
                if instance not in vivants:
                    base._LIVE_BACKENDS.discard(instance)
        self.addCleanup(restaurer)
        self.b = _FauxBackend()

    def _charger(self, snapshot, mesure, **kw):
        with mock.patch.object(base, '_vram_snapshot', return_value=snapshot), \
                mock.patch.object(base, '_measured_vram_gb', return_value=mesure):
            return self.b.load(**kw)

    def _ligne(self):
        return {o: g for o, g in gov.reservations().items() if '_FauxBackend' in o}

    def test_une_empreinte_MESUREE_est_publiee_comme_allouee_par_ce_process(self):
        self._charger(0, 8.0)
        [(owner, gb)] = self._ligne().items()
        self.assertEqual(gb, 8.0)
        self.assertEqual(self.annexe(gov._ALLOC_KEY)[owner], str(os.getpid()))
        self.assertEqual(gov.unseen_reserved_gb('process'), 0.0)

    def test_un_rechargement_idempotent_garde_la_valeur_MESUREE(self):
        """Avant : la mesure nulle du 2ᵉ `load()` faisait republier la valeur DÉCLARÉE."""
        self._charger(0, 8.0)
        self._charger(0, 0.0)
        self.assertEqual(list(self._ligne().values()), [8.0])
        self.assertEqual(gov.unseen_reserved_gb('card'), 0.0)

    def test_a_model_spilled_by_another_one_is_given_back_and_waits_for_its_room(self):
        """2026-12-28 : VibeVoice loaded while another model took the card — half on the processor, it
        served every next card that way, and its footprint was learned too small. A model larger than
        the card is spread on purpose : kept. So is a whole one."""
        from types import SimpleNamespace
        from wama.common.utils.task_skeleton import ServiceNotReady

        def load(size_gb, **places):
            self.b.network = SimpleNamespace(hf_device_map=places,
                                             get_memory_footprint=lambda: size_gb * 1024 ** 3)
            with mock.patch.object(gov, 'total_vram_gb', return_value=24.0), \
                    mock.patch.object(gov, 'release_cached_vram') as given, \
                    mock.patch.object(gov, 'record_measured_vram') as learned:
                try:
                    return self._charger(0, 11.0), learned.called
                except ServiceNotReady as wait:
                    self.assertIn('16 Go', str(wait))
                    from wama.common.utils.task_skeleton import oom_room_gb
                    self.assertEqual(4.0, oom_room_gb(wait), 'read by a bench, outside the skeleton')
                    self.assertEqual(4.0, wait.room_gb, 'what `device_map="auto"` leaves out of the free room')
                    given.assert_called_once_with()
                    return 'waits', learned.called
        self.assertEqual(('waits', False), load(16.0, encoder=0, decoder='cpu'))
        self.assertFalse(self.b.is_loaded)
        self.assertEqual({}, self._ligne())
        self.assertEqual((True, True), load(16.0, encoder=0, decoder=0))
        self.b.unload()
        for size in (21.0, 38.0):            # the empty card would not take 21 GB whole either
            self.assertEqual((True, True), load(size, encoder=0, decoder='cpu'))
            self.b.unload()

    def test_every_engine_gives_its_room_back_before_the_ledger_says_so(self):
        """2026-12-29 : 19 engines of 45 emptied the cache before their cycles were collected. The worker
        kept the weights it had unloaded, under no name : the card looked taken by nobody."""
        self._charger(0, 8.0)
        seen = []
        with mock.patch.object(gov, 'release_cached_vram',
                               side_effect=lambda: seen.append((self.b.is_loaded, bool(self._ligne())))):
            self.b.unload()
        self.assertEqual([(False, True)], seen)
        self.assertEqual({}, self._ligne())

    def test_la_valeur_declaree_est_publiee_comme_ANNONCE(self):
        self.b.device = 'cuda'
        self._charger(0, 0.0)
        self.assertEqual(list(self._ligne().values()), [6.0])
        self.assertEqual(gov.unseen_reserved_gb('card'), 6.0)

    # ── La DURÉE d'un chargement et d'un déchargement (2026-12-13, ordonnanceur de lot) ─────────
    # Le coût d'un changement de modèle s'apprend ICI, pour tout backend (`_learn_switch_time`).

    def _switch_learning(self):
        """(chargements, déchargements) appris pendant le bloc : les clés de catalogue reçues."""
        from wama.model_manager.services import eta_estimator
        loads, unloads = [], []
        patches = (
            mock.patch('wama.common.backends.manager.catalog_keys_for_owner',
                       side_effect=lambda owner: [f"test:{owner.rsplit(gov.OWNER_MODEL_SEP, 1)[-1]}"]),
            mock.patch.object(eta_estimator, 'record_load',
                              side_effect=lambda key, seconds: loads.append(key)),
            mock.patch.object(eta_estimator, 'record_unload',
                              side_effect=lambda key, seconds: unloads.append(key)))
        return patches, loads, unloads

    def test_a_real_load_and_unload_teach_their_duration_under_the_catalogue_key(self):
        patches, loads, unloads = self._switch_learning()
        with patches[0], patches[1], patches[2]:
            self._charger(0, 8.0, model='a')
            self._charger(0, 8.0, model='b')      # bascule sans décharger : un vrai chargement
            self.b.unload()
        self.assertEqual(len(loads), 2)
        self.assertNotEqual(loads[0], loads[1])
        self.assertEqual(unloads, [loads[1]])     # le modèle TENU, lu avant que `unload` l'oublie

    def test_a_load_or_an_unload_stops_the_clocks_of_the_process_while_it_lasts(self):
        """The max duration of a step does not count the load (decision of 2026-12-22) : the
        common wrapper suspends the clocks of the process (`model_loads.loading`) — for the unload
        too — and a REAL load reaches what relays it out of the process (`note(paused=True)`), as
        an unload does (2026-12-23 : it counted as the work of the step)."""
        from wama.common.utils import model_loads
        events = []

        class Clock:
            def pause(self):
                events.append('pause')

            def resume(self, elapsed, aborted=False):
                events.append('resume')

            def extend(self, seconds):
                events.append('extend')
        patches, loads, unloads = self._switch_learning()
        with patches[0], patches[1], patches[2], model_loads.clock(Clock()), \
                mock.patch.object(model_loads, 'note', wraps=model_loads.note) as noted:
            self._charger(0, 8.0, model='a')
            self._charger(0, 0.0, model='a')      # idempotent : suspendu, pas un chargement
            self.b.unload()
        self.assertEqual(['pause', 'resume'] * 3, events)
        self.assertEqual(2, noted.call_count)             # le chargement, le déchargement
        self.assertEqual([{'paused': True}] * 2, [c.kwargs for c in noted.call_args_list])

    def test_a_window_is_credited_what_it_lived_of_a_load_even_one_made_by_another(self):
        """A request waiting behind the lock of a load made for ANOTHER one lived it too: each
        window is credited the part of the load that falls in it (2026-12-23 — a counter per
        context credited the first request only, and the worker of the second could be stopped
        alive). A window opened after the load is credited nothing."""
        from wama.common.utils import model_loads
        clock = [1000.0]
        with mock.patch.object(model_loads, '_now', lambda: clock[0]):
            with model_loads.window() as loader:
                clock[0] = 1002.0
                with model_loads.window() as waiter:
                    clock[0] = 1005.0
                    model_loads.note(5.0)              # chargé de 1000 à 1005
                clock[0] = 1006.0
                with model_loads.window() as later:
                    model_loads.note(0.5)              # sous le plancher : pas un chargement
        self.assertEqual((5.0, 3.0, 0.0), (loader.seconds, waiter.seconds, later.seconds))

    def test_a_load_made_during_the_work_is_suspended_and_counted_once(self):
        """A backend that loads DURING its work (MusicGen at each generation, a language of
        Kokoro) puts it in `loading(counted=True)`: the clocks are suspended and the load is noted
        once — not a second time when the same code runs inside the common wrapper, which notes
        it itself (`_learn_switch_time`)."""
        from wama.common.utils import model_loads
        events, clock = [], [1000.0]

        class Clock:
            def pause(self):
                events.append('pause')

            def resume(self, elapsed, aborted=False):
                events.append(('resume', elapsed))

            def extend(self, seconds):
                events.append('extend')
        with mock.patch.object(model_loads, '_now', lambda: clock[0]), \
                model_loads.clock(Clock()), model_loads.window() as lived, \
                mock.patch.object(model_loads, 'note', wraps=model_loads.note) as noted:
            with model_loads.loading(counted=True):           # pendant le travail
                clock[0] += 6.0
            with model_loads.loading():                       # l'enveloppe commune…
                with model_loads.loading(counted=True):       # … qui appelle le même code
                    clock[0] += 9.0
        self.assertEqual(['pause', ('resume', 6.0), 'pause', ('resume', 9.0)], events)
        self.assertEqual([mock.call(6.0, paused=True)], noted.call_args_list)
        self.assertEqual(6.0, lived.seconds)

    def test_a_load_made_during_the_work_is_learned_once_under_the_keys_of_its_model(self):
        """`weights_loading` (MusicGen at each generation, the image-to-image pipeline of a
        diffusion model…) treats a load made outside `load()` as the envelope does: clocks
        suspended, the load noted AND learned under the catalogue keys of the model it loads —
        `model=` when it is not the one the backend serves. Inside `load()` it does nothing more:
        the envelope learns once (2026-12-23, fresh-context reviewer: a block that only noted left
        `record_load` without a measure, and the step its max duration fallback)."""
        from wama.common.utils import model_loads
        clock = [1000.0]
        patches, loads, unloads = self._switch_learning()

        class Clock:
            events = []

            def pause(self):
                self.events.append('pause')

            def resume(self, elapsed, aborted=False):
                self.events.append(('resume', elapsed))

            def extend(self, seconds):
                self.events.append('extend')
        with patches[0], patches[1], patches[2], \
                mock.patch.object(model_loads, '_now', lambda: clock[0]), \
                model_loads.clock(Clock()), model_loads.window() as lived:
            self.b._current_model = 'a'
            with self.b.loading_weights():
                clock[0] += 6.0
            with self.b.loading_weights(model='i2v'):
                clock[0] += 4.0
            with model_loads.loading():                   # l'enveloppe de `load()`…
                with self.b.loading_weights():            # … qui appelle le même code
                    clock[0] += 9.0
            with self.assertRaises(RuntimeError), self.b.loading_weights():
                clock[0] += 7.0
                raise RuntimeError('poids illisibles')
        self.assertEqual(['test:@a', 'test:@i2v'], loads)
        self.assertEqual(10.0, lived.seconds)
        self.assertEqual(['pause', ('resume', 6.0), 'pause', ('resume', 4.0), 'pause',
                          ('resume', 9.0), 'pause', ('resume', 7.0)], Clock.events)

    def test_an_unload_or_a_load_by_another_thread_does_not_suspend_the_step(self):
        """The clocks are those of the THREAD that set them: the governor's listener unloading a
        model for another card does not suspend the step running here — the load is only noted,
        and pushes the deadline back (2026-12-23, fresh-context reviewer)."""
        import threading

        from wama.common.utils import model_loads
        events = []

        class Clock:
            def pause(self):
                events.append('pause')

            def resume(self, elapsed, aborted=False):
                events.append('resume')

            def extend(self, seconds):
                events.append(('extend', seconds))
        clock = [1000.0]

        def other():
            with model_loads.loading(counted=True):
                clock[0] += 5.0
        with mock.patch.object(model_loads, '_now', lambda: clock[0]), model_loads.clock(Clock()):
            worker = threading.Thread(target=other)
            worker.start()
            worker.join()
        self.assertEqual([('extend', 5.0)], events)

    def test_every_backend_loads_its_weights_under_the_common_envelope(self):
        """Read on the code of EVERY backend (no app named): a weight-loading call that the
        common envelope does not cover is inside `weights_loading(...)` — or `loading(...)`.
        Covered: `load` and `unload` of a class, and what ONLY they call (fixed point over the
        calls of the module: `self.<method>`, module functions). A method that the work calls
        too, a public method, a module function and a nested class are read. Otherwise the load
        runs on the clock of the work, and the step can be stopped alive (2026-12-23: MusicGen
        at each generation; then, fresh-context reviewer, the image-to-video pipeline of Wan,
        the image-to-image one of diffusers, the upscaler, DeepFilterNet and depth, which the
        first reading did not see — it took any `_load*`/`_ensure*` method as covered)."""
        import ast
        from pathlib import Path

        from django.conf import settings
        loaders = {'from_pretrained', 'load_model', 'WhisperModel', 'YOLO', 'load_state_dict',
                   'from_single_file', 'load_checkpoint', 'get_pretrained', 'load_from_checkpoint',
                   'InferenceSession', 'load_pipeline', 'local_pipeline', 'init_df', 'Llama'}
        envelopes = {'loading', 'loading_weights', 'weights_loading'}

        def name(call):
            f = call.func
            return f.attr if isinstance(f, ast.Attribute) else getattr(f, 'id', '')

        def on_self(call):
            f = call.func
            return (isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name)
                    and f.value.id == 'self')

        def loads_weights(call):
            f = call.func
            if (isinstance(f, ast.Attribute) and f.attr == 'load'
                    and isinstance(f.value, ast.Name) and f.value.id == 'torch'):
                return True
            # `self.load_model()` passe par le `load()` enveloppé (`detection_base`).
            return name(call) in loaders and not (on_self(call) and name(call) == 'load_model')

        def enveloped(parents):
            return any(isinstance(p, (ast.With, ast.AsyncWith)) and any(
                isinstance(i.context_expr, ast.Call) and name(i.context_expr) in envelopes
                for i in p.items) for p in parents)

        outside, seen = [], 0
        for path in Path(settings.BASE_DIR).glob('wama*/**/backends/**/*.py'):
            if 'vendor' in path.parts or path.name.startswith('tests'):
                continue
            tree = ast.parse(path.read_text(encoding='utf-8'))
            nodes = {(cls.name, m.name): m
                     for cls in ast.walk(tree) if isinstance(cls, ast.ClassDef)
                     for m in cls.body if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))}
            nodes.update({(None, f.name): f for f in tree.body
                          if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))})
            callers = {key: set() for key in nodes}
            for key, node in nodes.items():
                for call in (c for c in ast.walk(node) if isinstance(c, ast.Call)):
                    if on_self(call):
                        targets = [k for k in nodes if k[0] is not None and k[1] == name(call)]
                        for target in [k for k in targets if k[0] == key[0]] or targets:
                            callers[target].add(key)
                    elif isinstance(call.func, ast.Name) and (None, call.func.id) in nodes:
                        callers[(None, call.func.id)].add(key)
            covered = {k for k in nodes if k[0] is not None and k[1] in ('load', 'unload')}
            grown = True
            while grown:
                grown = False
                for key in set(nodes) - covered:
                    if callers[key] and callers[key] <= covered:
                        covered.add(key)
                        grown = True
            for key in set(nodes) - covered:
                stack = [(nodes[key], ())]
                while stack:
                    node, parents = stack.pop()
                    if parents and isinstance(node, ast.ClassDef):
                        continue                       # lue pour elle-même
                    if isinstance(node, ast.Call) and loads_weights(node):
                        seen += 1
                        if not enveloped(parents):
                            outside.append(f'{path.name}:{node.lineno} {key[0]}.{key[1]}')
                    stack.extend((child, parents + (node,))
                                 for child in ast.iter_child_nodes(node))
        self.assertGreater(seen, 5, 'the reading found no load during the work: it reads nothing')
        self.assertEqual([], sorted(outside))

    def test_an_idempotent_reload_a_refused_load_or_an_empty_unload_teach_nothing(self):
        patches, loads, unloads = self._switch_learning()
        with patches[0], patches[1], patches[2]:
            self._charger(0, 8.0)
            self._charger(0, 0.0)                 # le même modèle, déjà tenu
            self.b.unload()
            self.b.unload()                       # plus rien de tenu
            self.b.refus = True
            self._charger(0, 0.0)
        self.assertEqual((len(loads), len(unloads)), (1, 1))

    def test_a_backend_that_holds_nothing_here_teaches_no_switch_cost(self):
        """Un fournisseur distant (`recommended_vram_gb = 0`) : son `load()` retient un nom."""
        self.b.recommended_vram_gb = 0
        patches, loads, unloads = self._switch_learning()
        with patches[0], patches[1], patches[2]:
            self._charger(0, 0.0)
            self.b.unload()
        self.assertEqual((loads, unloads), ([], []))

    # ── Un moteur hors de torch (CTranslate2, onnxruntime), 2026-11-04 ──────────────────────────

    GIB = 1024 ** 3

    def _charger_hors_torch(self, free_before, free_after):
        """Mesure torch nulle ; le contexte CUDA passe de `free_before` à `free_after`."""
        self.b.device = 'cuda'
        with mock.patch.object(base, '_context_free_bytes', side_effect=[free_before, free_after]):
            return self._charger(0, 0.0)

    def test_an_engine_outside_torch_publishes_what_it_really_took(self):
        """Whisper large-v3 : 3,66 Go pris à la carte, 10 déclarés. La ligne dit le vrai poids."""
        self._charger_hors_torch(int(22.39 * self.GIB), int(18.73 * self.GIB))
        [(owner, gb)] = self._ligne().items()
        self.assertAlmostEqual(gb, 3.66, places=2)
        self.assertEqual(self.annexe(gov._ALLOC_KEY)[owner], '0')
        self.assertEqual(gov.unseen_reserved_gb('card'), 0.0)
        self.assertAlmostEqual(gov.unseen_reserved_gb('process'), 3.66, places=2)

    def test_the_measure_outside_torch_reaches_the_catalogue(self):
        self._charger_hors_torch(int(22.39 * self.GIB), int(18.73 * self.GIB))
        [(owner, (gb, _stamp))] = gov.measured_vram().items()
        self.assertIn('_FauxBackend', owner)
        self.assertAlmostEqual(gb, 3.66, places=2)

    def test_the_heartbeat_keeps_a_footprint_outside_torch_as_it_is(self):
        self._charger_hors_torch(int(22.39 * self.GIB), int(18.73 * self.GIB))
        self.t += 700
        self.assertGreaterEqual(base.refresh_live_reservations(), 1)
        [owner] = self._ligne()
        self.assertEqual(self.annexe(gov._ALLOC_KEY)[owner], '0')

    def test_a_reload_keeps_a_footprint_outside_torch_as_it_is(self):
        self._charger_hors_torch(int(22.39 * self.GIB), int(18.73 * self.GIB))
        self._charger_hors_torch(int(18.73 * self.GIB), int(18.73 * self.GIB))
        [(owner, gb)] = self._ligne().items()
        self.assertAlmostEqual(gb, 3.66, places=2)
        self.assertEqual(self.annexe(gov._ALLOC_KEY)[owner], '0')

    def test_a_lazy_load_stays_an_announcement_of_its_declared_value(self):
        """Contre-cas : le contexte n'a rien perdu, le modèle n'est pas encore là."""
        self._charger_hors_torch(int(22.39 * self.GIB), int(22.39 * self.GIB))
        self.assertEqual(list(self._ligne().values()), [6.0])
        self.assertEqual(gov.unseen_reserved_gb('card'), 6.0)

    def test_a_process_without_cuda_context_is_not_given_one_by_the_measure(self):
        """Contre-cas : un backend qui finit sur CPU ne doit pas lui ouvrir un contexte."""
        with mock.patch('torch.cuda.is_available', return_value=True), \
                mock.patch('torch.cuda.is_initialized', return_value=False), \
                mock.patch('torch.cuda.mem_get_info') as own_view:
            self.assertIsNone(base._context_free_bytes())
        own_view.assert_not_called()

    def test_a_backend_on_cpu_does_not_read_the_context_drop_as_its_own(self):
        self.b.device = 'cpu'
        with mock.patch.object(base, '_context_free_bytes',
                               side_effect=[int(22.39 * self.GIB), int(18.73 * self.GIB)]):
            self._charger(0, 0.0)
        self.assertEqual(self._ligne(), {})

    def test_sans_CUDA_dans_le_process_rien_n_est_reserve(self):
        self._charger(None, None)
        self.assertEqual(self._ligne(), {})

    def test_un_backend_sur_CPU_ne_reserve_pas_sa_valeur_declaree(self):
        self.b.device = 'cpu'
        self._charger(0, 0.0)
        self.assertEqual(self._ligne(), {})

    def test_a_backend_declaring_zero_vram_takes_no_measure(self):
        """2026-10-26 : la mesure d'avant chargement importait PyTorch — ~28 s pour la première
        phrase écoutée par Albert dans un worker neuf, dont le `load()` ne retient qu'un nom."""
        self.b.recommended_vram_gb = 0
        with mock.patch.object(base, '_vram_snapshot') as snapshot:
            self.assertTrue(self.b.load())
        snapshot.assert_not_called()
        self.assertEqual(self._ligne(), {})

    def test_a_backend_declaring_a_footprint_is_still_measured(self):
        """Contre-cas : seule la déclaration EXPLICITE de 0 dispense de la mesure."""
        with mock.patch.object(base, '_vram_snapshot', return_value=0) as snapshot, \
                mock.patch.object(base, '_measured_vram_gb', return_value=8.0):
            self.b.load()
        snapshot.assert_called_once()
        self.assertEqual(list(self._ligne().values()), [8.0])

    def test_un_chargement_REFUSE_ne_rend_pas_le_backend_resident(self):
        self.b.refus = True
        self.assertFalse(self._charger(0, 0.0))
        self.assertNotIn(self.b, set(base._LIVE_BACKENDS))

    def test_le_battement_republie_le_marqueur_alloue(self):
        self._charger(0, 8.0)
        self.t += 700
        self.assertGreaterEqual(base.refresh_live_reservations(), 1)
        [owner] = self._ligne()
        self.assertIn(owner, self.annexe(gov._ALLOC_KEY))
        self.assertEqual(gov.unseen_reserved_gb('card'), 0.0)

    def test_decharger_rend_la_ligne_et_le_marqueur(self):
        self._charger(0, 8.0)
        self.b.unload()
        self.assertEqual(self._ligne(), {})
        self.assertEqual(self.annexe(gov._ALLOC_KEY), {})
        self.assertFalse(getattr(self.b, base._GOV_ALLOC))

    # ── La CLÉ publiée (2026-09-14) ─────────────────────────────────────────────────────

    def _indexer(self):
        """Catalogue simulé : la classe de test exécute deux modèles de deux SOURCES."""
        p = mock.patch('wama.common.backends.manager._catalog_index', return_value={
            CLASSE_FAUX: [('anonymizer:m', ''), ('imager:n', '')]})
        p.start()
        self.addCleanup(p.stop)

    def _second_backend(self, nom, gb):
        autre = _FauxBackend()
        with mock.patch.object(base, '_vram_snapshot', return_value=0), \
                mock.patch.object(base, '_measured_vram_gb', return_value=gb):
            autre.load(model=nom)
        return autre

    def test_l_owner_publie_le_NOM_LOCAL_et_non_une_source_devinee(self):
        """Avant : `_app_of` déduisait la source du chemin du module → `#common:m`."""
        self._charger(0, 8.0, model='m')
        [owner] = self._ligne()
        self.assertTrue(owner.endswith('#@m'), owner)
        self.assertNotIn('#common:', owner)

    def test_decharger_UN_modele_ne_vide_que_le_backend_qui_le_tient(self):
        """Avant : tous les backends s'inscrivaient sous `common` — `unload_model('transcriber:…')`
        n'en trouvait aucun, et une ligne inactive `common:…` aurait vidé tout le process."""
        from wama.model_manager.services.memory_manager import MemoryManager
        self._indexer()
        self._charger(0, 8.0, model='m')
        autre = self._second_backend('n', 4.0)
        self.assertTrue(MemoryManager.unload_model('imager:n'))
        self.assertFalse(autre.is_loaded)
        self.assertTrue(self.b.is_loaded)

    def test_le_reclaim_EPARGNE_le_proprietaire_d_une_inference_en_cours(self):
        """`reessayer_apres_liberation(proprietaire='anonymizer')` : l'exclusion portait sur un nom
        d'app que plus aucun backend ne portait — le propriétaire se déchargeait lui-même."""
        from wama.model_manager.services.memory_manager import MemoryManager
        self._indexer()
        self._charger(0, 8.0, model='m')
        autre = self._second_backend('n', 4.0)
        MemoryManager.release_vram(exclude={'anonymizer'})
        self.assertTrue(self.b.is_loaded)
        self.assertFalse(autre.is_loaded)

    def test_a_computation_refused_asks_the_common_rule_first_and_all_of_ours_last(self):
        """2026-12-29 : `make_room` (what nobody uses, here or in another process) before anything else ;
        the owner is spared in both ; every other model of this process, only if it was not enough."""
        from wama.model_manager.services.memory_manager import MemoryManager
        # (the rule made room, refusals before the computation fits, times all of ours are unloaded)
        for made, refusals, everything in ((True, 1, 0), (False, 1, 1), (True, 2, 1)):
            tries = []

            def compute():
                tries.append(1)
                if len(tries) <= refusals:
                    raise RuntimeError('CUDA out of memory. Tried to allocate 6.00 GiB.')
                return 'done'
            with self.subTest(made=made, refusals=refusals), \
                    mock.patch.object(gov, 'effective_free_gb', return_value=1.5), \
                    mock.patch.object(gov, 'resident_models',
                                      return_value={'anonymizer:mine': 4.0, 'imager:other': 8.0}), \
                    mock.patch.object(gov, 'make_room', return_value=(made, 1.5)) as room, \
                    mock.patch.object(MemoryManager, 'release_vram', return_value=1) as release:
                self.assertEqual('done', MemoryManager.reessayer_apres_liberation(
                    compute, proprietaire='anonymizer'))
            room.assert_called_once_with(7.5, keep=('anonymizer:mine',))
            self.assertEqual(everything, release.call_count)
            if everything:
                release.assert_called_once_with(exclude={'anonymizer'})

    def test_the_place_before_a_loading_is_made_by_the_common_rule(self):
        """`ensure_free_vram` (each component of an image pipeline) : the governor's rule, plus the models
        outside the contract of this process, that have no line in the register."""
        from wama.model_manager.services import memory_manager as module
        manager, outside = module.MemoryManager, []
        with mock.patch.object(manager, 'get_gpu_memory_info', return_value={'free_gb': 4.0}), \
                mock.patch.object(manager, '_free_vram_gb', side_effect=[4.0, 12.0, 12.0]), \
                mock.patch.object(gov, 'resident_models', return_value={}), \
                mock.patch.dict(module._VRAM_UNLOADERS, {'x-outside': lambda: outside.append(1)}, clear=True), \
                mock.patch.object(gov, 'make_room', return_value=(True, 12.0)) as room, \
                mock.patch.object(manager, 'release_vram') as release:
            self.assertTrue(manager.ensure_free_vram(8.0, headroom_gb=1.5))
            room.assert_called_once_with(9.5, keep=())
            self.assertEqual([1], outside)
            self.assertTrue(manager.ensure_free_vram(8.0, headroom_gb=1.5), 'room enough : nobody asked')
        self.assertEqual(1, room.call_count)
        release.assert_not_called()

    # ── La MESURE rendue au catalogue (2026-09-14) ──────────────────────────────────────

    def test_une_mesure_FRAICHE_est_consignee_pour_le_catalogue(self):
        self._charger(0, 8.0, model='m')
        [(owner, (gb, _))] = gov.measured_vram().items()
        self.assertTrue(owner.endswith('#@m'), owner)
        self.assertEqual(gb, 8.0)

    def test_un_rechargement_IDEMPOTENT_ne_consigne_pas_une_seconde_mesure(self):
        """Il republie la valeur GARDÉE, pas une mesure : la compter gonflerait les relevés."""
        self._charger(0, 8.0, model='m')
        self.redis.h.pop(gov._MEASURED_KEY, None)
        self._charger(0, 0.0, model='m')
        self.assertEqual(gov.measured_vram(), {})

    def test_une_valeur_DECLAREE_n_est_jamais_une_mesure(self):
        self.b.device = 'cuda'
        self._charger(0, 0.0)
        self.assertEqual(gov.measured_vram(), {})


class RegistreDesMesuresTest(_AvecRegistre):
    """Le gouverneur GARDE les mesures jusqu'à ce que le catalogue les ait rendues."""

    def test_une_mesure_survit_au_dechargement_de_son_modele(self):
        """Le modèle peut être déchargé bien avant le passage de la persistance (10 min)."""
        gov.reserve_vram('b.B:1#@m', 8.0, allocated=True)
        gov.record_measured_vram('b.B:1#@m', 8.0)
        gov.release_reservation('b.B:1#@m')
        self.assertIn('b.B:1#@m', gov.measured_vram())

    def test_oublier_ce_qui_a_ete_rendu(self):
        gov.record_measured_vram('b.B:1#@m', 8.0)
        [(owner, (_, stamp))] = gov.measured_vram().items()
        self.assertEqual(gov.forget_measured_vram({owner: stamp}), 1)
        self.assertEqual(gov.measured_vram(), {})

    def test_une_mesure_PLUS_RECENTE_que_la_lecture_n_est_pas_perdue(self):
        gov.record_measured_vram('b.B:1#@m', 8.0)
        [(owner, (_, lue))] = gov.measured_vram().items()
        self.t += 30
        gov.record_measured_vram(owner, 9.0)          # nouveau chargement entre lecture et oubli
        self.assertEqual(gov.forget_measured_vram({owner: lue}), 0)
        self.assertEqual(gov.measured_vram()[owner][0], 9.0)


#: Chemin de classe tel que le publie l'owner (`<module>.<Classe>:<pid>#…`).
CLASSE_FAUX = f"{_FauxBackend.__module__}.{_FauxBackend.__name__}"


class ResolutionDeLaCleTest(SimpleTestCase):
    """La clé CATALOGUE se résout à la lecture, par la règle partagée — jamais par le chemin."""

    YOLO = [('anonymizer:yolo:yolov8n.pt', ''), ('anonymizer:yolo:yolo11n.pt', '')]
    WHISPER = [('describer:whisper', 'openai/whisper-base'),
               ('transcriber:whisper', 'openai/whisper-large-v3')]

    def setUp(self):
        from wama.common.backends import manager
        self.m = manager

    def test_le_dernier_segment_designe_le_modele(self):
        self.assertEqual(self.m.match_local_name(self.YOLO, 'yolov8n.pt'),
                         ['anonymizer:yolo:yolov8n.pt'])

    def test_the_repository_designates_the_model(self):
        rows = [('transcriber:qwen3-asr-0.6b', 'Qwen/Qwen3-ASR-0.6B'),
                ('transcriber:qwen3-asr-1.7b', 'Qwen/Qwen3-ASR-1.7B')]
        self.assertEqual(self.m.match_local_name(rows, 'Qwen/Qwen3-ASR-1.7B'),
                         ['transcriber:qwen3-asr-1.7b'])

    def test_whisper_resolves_by_the_end_of_its_repository(self):
        self.assertEqual(self.m.match_local_name(self.WHISPER, 'large-v3'), ['transcriber:whisper'])
        self.assertEqual(self.m.match_local_name(self.WHISPER, 'base'), ['describer:whisper'])

    def test_une_classe_a_UN_modele_le_designe_quel_que_soit_le_nom(self):
        rows = [('huggingface:onnx-community/Kokoro-82M-v1.0-ONNX',
                 'onnx-community/Kokoro-82M-v1.0-ONNX')]
        self.assertEqual(self.m.match_local_name(rows, 'kokoro-onnx'), [rows[0][0]])

    def test_entre_plusieurs_modeles_on_ne_devine_pas(self):
        self.assertEqual(self.m.match_local_name(self.YOLO, 'inconnu.pt'), [])

    def test_la_ligne_VIVANTE_mesuree_le_14_09_se_resout(self):
        """Registre Redis du 2026-09-14 : `…KokoroOnnxBackend:9777#common:kokoro-onnx` ne
        rejoignait aucune clé. Publiée sous la forme neuve, elle rejoint sa ligne de catalogue."""
        classe = 'wama.common.backends.kokoro_onnx_backend.KokoroOnnxBackend'
        cle = 'huggingface:onnx-community/Kokoro-82M-v1.0-ONNX'
        with mock.patch.object(self.m, '_catalog_index',
                               return_value={classe: [(cle, 'onnx-community/Kokoro-82M-v1.0-ONNX')]}):
            self.assertEqual(self.m.catalog_keys_for_owner(f'{classe}:9777#@kokoro-onnx'), [cle])

    def test_un_suffixe_qui_EST_une_cle_passe_tel_quel(self):
        self.assertEqual(self.m.catalog_keys_for_owner('ollama-host#ollama:gemma3:4b'),
                         ['ollama:gemma3:4b'])

    def test_un_catalogue_illisible_ne_rend_rien_et_ne_leve_pas(self):
        with mock.patch.object(self.m, '_catalog_index', side_effect=RuntimeError('pas de base')):
            self.assertEqual(self.m.catalog_keys_for_owner('a.B:1#@m'), [])


class ResidenceResolueTest(_AvecRegistre):

    def setUp(self):
        super().setUp()
        p = mock.patch('wama.common.backends.manager._catalog_index', return_value={
            CLASSE_FAUX: [('app:m', ''), ('app:n', '')]})
        p.start()
        self.addCleanup(p.stop)
        self.owner = f'{CLASSE_FAUX}:1#@m'

    def test_a_resident_published_by_name_appears_under_its_catalog_key(self):
        gov.reserve_vram(self.owner, 8.0, allocated=True)
        self.assertEqual(gov.resident_models(), {'app:m': 8.0})

    def test_idleness_is_read_under_the_catalog_key(self):
        gov.reserve_vram(self.owner, 8.0)
        self.t += 400
        self.assertEqual([r['model_key'] for r in gov.idle_models(300)], ['app:m'])

    def test_un_nom_NON_resolu_n_est_pas_un_residant_mais_reste_compte(self):
        gov.reserve_vram(f'{CLASSE_FAUX}:1#@zzz', 8.0)
        self.assertEqual(gov.resident_models(), {})
        self.assertEqual(gov.unseen_reserved_gb('card'), 8.0)


def _card(free_gb, used_gb):
    """La carte (nvidia-smi) qui dit `free_gb` libres et `used_gb` occupés."""
    return mock.patch(SYSTEM_MONITOR, return_value=[{'memory_free_gb': free_gb,
                                                     'memory_used_gb': used_gb}])


class AnnouncementRealisedOnceTest(_AvecRegistre):
    """Une annonce qui se RÉALISE n'est comptée qu'une fois (2026-11-05). Depuis la lecture à la
    carte, un sous-processus annoncé à 14 Go qui en tenait 6,89 se comptait deux fois : la carte
    voyait ses 6,89, l'annonce retranchait ses 14 — 0 Go libre vu pour 6,89 réels."""

    def test_what_the_card_took_since_the_announcement_comes_off_it(self):
        with _card(20.5, 3.3):
            gov.reserve_vram('composer.audiocpp:1', 14.0)
        with _card(13.61, 10.19):                    # le sous-processus a pris 6,89
            self.assertAlmostEqual(gov.unseen_reserved_gb('card'), 7.11, places=2)
            self.assertAlmostEqual(gov.effective_free_gb(), 6.5, places=2)

    def test_a_footprint_published_after_the_announcement_is_not_taken_for_it(self):
        """La croissance s'explique d'abord par ce que le registre NOMME : un modèle chargé par le
        service de voix pendant que le sous-processus tourne ne réalise pas l'annonce."""
        with _card(20.5, 3.3):
            gov.reserve_vram('composer.audiocpp:1', 14.0)
        self.t += 5
        gov.reserve_vram('b.Higgs:2#synthesizer:higgs', 6.0, allocated=True)
        with _card(14.5, 9.3):
            self.assertAlmostEqual(gov.unseen_reserved_gb('card'), 14.0)

    def test_a_growth_is_attributed_once_across_two_announcements(self):
        with _card(20.5, 3.3):
            gov.reserve_vram('avatarizer.musetalk:1', 8.0)
        self.t += 5
        with _card(20.5, 3.3):
            gov.reserve_vram('avatarizer.codeformer:1', 4.0)
        with _card(15.5, 8.3):                       # 5 Go pris depuis les deux annonces
            self.assertAlmostEqual(gov.unseen_reserved_gb('card'), 7.0)

    def test_a_release_in_between_keeps_the_announcement_whole(self):
        """Le côté prudent : une carte qui se vide pendant l'intervalle ne réalise rien."""
        with _card(15.0, 8.8):
            gov.reserve_vram('composer.audiocpp:1', 10.0)
        with _card(22.0, 1.8):
            self.assertAlmostEqual(gov.unseen_reserved_gb('card'), 10.0)

    def test_without_a_reading_at_the_announcement_it_stays_whole(self):
        gov.reserve_vram('composer.audiocpp:1', 10.0)    # carte illisible à l'annonce
        with _card(10.0, 13.8):
            self.assertAlmostEqual(gov.unseen_reserved_gb('card'), 10.0)

    def test_the_reading_is_taken_once_the_heartbeat_does_not_move_it(self):
        with _card(20.5, 3.3):
            gov.reserve_vram('composer.audiocpp:1', 14.0)
        with _card(13.61, 10.19):
            gov.reserve_vram('composer.audiocpp:1', 14.0)     # battement
            self.assertAlmostEqual(gov.unseen_reserved_gb('card'), 7.11, places=2)

    def test_the_reading_dies_with_its_line(self):
        with _card(20.5, 3.3):
            gov.reserve_vram('composer.audiocpp:1', 14.0)
        gov.release_reservation('composer.audiocpp:1')
        self.assertEqual(self.annexe('wama:vram:card_used_at'), {})


class CardCeilingTest(_AvecRegistre):
    """`fits_alone` compare à ce que la carte peut LIBÉRER, plus à son total (2026-11-05). Mesuré :
    3,3 Go occupés sans ligne au registre laissaient 20,3 Go au mieux sur 23,99 ; FLUX.1-dev
    (22,17) « tenait seul » et attendait sans fin."""

    def setUp(self):
        super().setUp()
        p = mock.patch.object(gov, 'total_vram_gb', return_value=23.99)
        p.start()
        self.addCleanup(p.stop)

    def test_the_ceiling_is_the_free_part_plus_what_the_ledger_holds(self):
        gov.reserve_vram('b.Bardsai:1#app:pii', 1.26, allocated=True)
        gov.reserve_vram('b.Kokoro:2#app:tts', 0.52, allocated=gov.OUTSIDE_TORCH)
        with _card(17.35, 6.23):
            self.assertAlmostEqual(gov.card_ceiling_gb(), 19.13)

    def test_what_the_card_cannot_free_never_fits_alone(self):
        with _card(20.3, 3.3):
            self.assertFalse(gov.fits_alone(22.17))
            self.assertTrue(gov.fits_alone(20.0))

    def test_a_running_announcement_is_given_back_to_the_ceiling(self):
        """Un sous-processus finit : ce qu'il tient revient à la carte, même pas encore pris."""
        with _card(20.0, 3.3):
            gov.reserve_vram('composer.audiocpp:1', 14.0)
        with _card(13.11, 10.19):
            self.assertAlmostEqual(gov.card_ceiling_gb(), 20.0, places=2)

    def test_without_a_card_reading_the_total_stands(self):
        self.assertIsNone(gov.card_ceiling_gb())
        self.assertTrue(gov.fits_alone(23.0))
        self.assertFalse(gov.fits_alone(24.5))


class ServedResidentTest(_AvecRegistre):
    """Un modèle déjà chargé dans le process qui le SERVIRA n'est pas un besoin (2026-11-05). Depuis
    la lecture à la carte, une synthèse attendait 11,5 Go pour le Higgs que le service de voix tenait
    déjà, et le reader un OCR déjà chargé dans l'Ollama hôte."""

    def setUp(self):
        super().setUp()
        p = mock.patch('wama.common.backends.manager._catalog_index', return_value={})
        p.start()
        self.addCleanup(p.stop)

    def test_a_service_s_resident_is_found_by_the_pid_it_declared(self):
        self.redis.hset(gov._TENANTS_KEY, 'tts_service', '4242')
        gov.reserve_vram('b.Higgs:4242#synthesizer:higgs', 11.5, allocated=True)
        self.assertEqual(gov.served_resident_gb('synthesizer:higgs', 'tts_service'), 11.5)

    def test_the_same_model_in_another_process_does_not_serve_the_task(self):
        """Whisper tenu par le service de voix n'épargne rien au transcriber, qui charge le sien."""
        self.redis.hset(gov._TENANTS_KEY, 'tts_service', '4242')
        gov.reserve_vram('b.Whisper:4242#transcriber:whisper', 3.7, allocated=True)
        self.assertEqual(gov.served_resident_gb('transcriber:whisper', ''), 0.0)
        gov.reserve_vram('b.Higgs:77#synthesizer:higgs', 11.5, allocated=True)
        self.assertEqual(gov.served_resident_gb('synthesizer:higgs', 'tts_service'), 0.0)

    def test_the_ollama_host_lines_serve_an_ollama_model(self):
        gov.reserve_vram(gov.ollama_host_owner('qwen3.8:latest'), 18.18, allocated=gov.OUTSIDE_TORCH)
        self.assertEqual(gov.served_resident_gb('ollama:qwen3.8:latest', gov.OLLAMA_HOST_SOURCE),
                         18.18)

    def test_an_undeclared_service_holds_nothing(self):
        gov.reserve_vram('b.Higgs:4242#synthesizer:higgs', 11.5, allocated=True)
        self.assertEqual(gov.served_resident_gb('synthesizer:higgs', 'tts_service'), 0.0)

    def test_without_a_service_it_is_this_process(self):
        gov.reserve_vram(f'b.Big:{os.getpid()}#imager:big', 9.0, allocated=True)
        self.assertEqual(gov.served_resident_gb('imager:big'), 9.0)

    def test_the_release_listener_names_its_tenant(self):
        gov._name_tenant('privacy_service')
        self.assertEqual(gov.tenant_pid('privacy_service'), os.getpid())
        self.assertIsNone(gov.tenant_pid('nobody'))


class CardFreeIsTheDriverFreeTest(SimpleTestCase):
    """Le libre de la carte est `memory.free` du pilote (2026-11-05) : total − used le surestimait
    de `memory.reserved`, 422 Mio mesurés (17,76 Go pour 17,35)."""

    def _read(self, line):
        from wama.common.services.system_monitor import SystemMonitor
        out = mock.Mock(returncode=0, stdout=line + '\n')
        with mock.patch('shutil.which', return_value='/usr/bin/nvidia-smi'), \
                mock.patch('subprocess.run', return_value=out) as run:
            gpus = SystemMonitor.get_gpu_info()
        self.assertIn('memory.free', run.call_args.args[0][1])
        return gpus[0]

    def test_the_driver_free_is_read(self):
        card = self._read('16, 6402, 24564, 40, NVIDIA GeForce RTX 4090, 17741')
        self.assertEqual(card['memory_free_gb'], 17.33)
        self.assertEqual(card['memory_used_gb'], 6.25)

    def test_without_the_field_total_minus_used_stands(self):
        card = self._read('16, 6402, 24564, 40, NVIDIA GeForce RTX 4090')
        self.assertEqual(card['memory_free_gb'], 17.74)


class CpuPlacesTest(_AvecRegistre):
    """The governor's CPU PLACES (2026-12-20, Fabien : « oui pour le gouverneur avec places CPU ») :
    a computation that declares `cost={'cpu_bound': True}` takes a shared place before it runs and
    gives it back after ; without a free place it waits. Same register as the VRAM ledger."""

    def setUp(self):
        super().setUp()
        # The memory of the machine that runs the tests is not theirs : a test that needs one sets it.
        roomy = self._ram(10.0)
        roomy.start()
        self.addCleanup(roomy.stop)

    def test_no_more_places_are_taken_than_there_are_and_a_released_one_is_taken_again(self):
        take = gov._cpu_try_take
        slot_a = take(self.redis, 'a', 2)
        self.assertIsNotNone(slot_a)
        self.assertIsNotNone(take(self.redis, 'b', 2))
        self.assertIsNone(take(self.redis, 'c', 2))
        gov._cpu_give_back(self.redis, slot_a, 'a')
        self.assertIsNotNone(take(self.redis, 'c', 2))
        self.assertEqual({'b', 'c'}, set(gov.cpu_holders()))

    def test_two_candidates_that_both_saw_a_free_place_never_both_take_it(self):
        """Revérification du 2026-12-20 : écrire puis relire admettait deux candidats arrivés
        ensemble. Une place est un champ pris par HSETNX : le second trouve la place prise."""
        real = gov._cpu_live
        with mock.patch.object(gov, '_cpu_live', side_effect=lambda client, now: {}):
            first = gov._cpu_try_take(self.redis, 'first', 1)
            second = gov._cpu_try_take(self.redis, 'second', 1)
        self.assertEqual('0', first)
        self.assertIsNone(second)
        self.assertEqual(['first'], [h for h, _ in real(self.redis, self.t).values()])

    def test_a_line_whose_holder_stopped_beating_frees_its_place(self):
        self.assertIsNotNone(gov._cpu_try_take(self.redis, 'dead', 1))
        self.t += gov.CPU_PLACE_TTL_S + 1
        self.assertIsNotNone(gov._cpu_try_take(self.redis, 'alive', 1))
        self.assertEqual(['alive'], list(gov.cpu_holders()))

    def test_a_place_held_by_a_dead_process_is_freed_without_waiting_for_the_ttl(self):
        """Même règle que le registre VRAM (`_dead_owners`) : dans le même espace de pid, un
        détenteur dont le pid est mort rend sa place tout de suite (relance, arrêt brutal)."""
        with mock.patch.object(gov, '_pid_space', return_value='boot-a/pid:[1]'), \
                mock.patch('wama.common.utils.process_control._pid_alive',
                           side_effect=lambda pid: pid != 4242):
            self.assertIsNotNone(gov._cpu_try_take(self.redis, 'function:x:4242#ab', 1))
            self.assertIsNotNone(gov._cpu_try_take(self.redis, 'function:y:77#cd', 1))
            self.assertEqual(['function:y:77#cd'], list(gov.cpu_holders()))

    def test_an_error_that_is_not_the_register_s_is_not_swallowed_while_waiting(self):
        """La fin de durée d'une tâche (une Exception) pendant l'attente ne fait plus tourner le
        calcul « non compté » : elle remonte."""
        class Stop(Exception):
            pass
        with mock.patch.object(gov, '_cpu_try_take', side_effect=Stop()):
            with self.assertRaises(Stop):
                with gov.cpu_place('probe'):
                    self.fail('the computation must not run')

    def test_a_wait_is_told_turn_after_turn_then_its_end_and_never_counts_as_work(self):
        """2026-12-25 : the wait was only in the log, and its time ran against the step's maximum
        duration — a calculation that waits would have been stopped as « stuck »."""
        from wama.common.utils import model_loads
        guard, told, turns = mock.Mock(), [], []
        other = gov._cpu_try_take(self.redis, 'other', 1)

        def sleep(seconds):
            turns.append(seconds)
            if len(turns) == 2:
                gov._cpu_give_back(self.redis, other, 'other')

        with mock.patch.object(gov, 'cpu_places', return_value=1), \
                mock.patch('time.sleep', side_effect=sleep), model_loads.clock(guard), \
                model_loads.window() as lived:
            with gov.cpu_place('probe', on_wait=told.append):
                self.assertEqual([True, True, False], told, 'told before the computation starts')
        self.assertEqual(2, guard.extend.call_count, 'each turn of the wait moves the deadline')
        self.assertEqual(0.0, lived.seconds, 'a wait is not a model that loads')
        with gov.cpu_place('probe', on_wait=told.append):
            pass
        self.assertEqual(3, len(told), 'a free place : nothing to tell')

    def test_a_launch_that_stops_while_it_waits_takes_no_place(self):
        class Stopped(BaseException):
            pass

        def on_wait(waiting):
            raise Stopped()

        self.assertIsNotNone(gov._cpu_try_take(self.redis, 'other', 1))
        # Bounded : a wait that no longer asks fails here, instead of waiting for ever.
        endless = mock.patch('time.sleep', side_effect=AssertionError('it waits without asking'))
        with mock.patch.object(gov, 'cpu_places', return_value=1), endless, \
                self.assertRaises(Stopped):
            with gov.cpu_place('probe', on_wait=on_wait):
                self.fail('the computation must not run')
        self.assertEqual(['other'], list(gov.cpu_holders()))

    def test_the_place_is_held_during_the_block_and_given_back_even_when_it_raises(self):
        with gov.cpu_place('probe'):
            self.assertEqual(1, len(gov.cpu_holders()))
            self.assertTrue(next(iter(gov.cpu_holders())).startswith('probe:'))
        self.assertEqual({}, gov.cpu_holders())
        with self.assertRaises(ValueError):
            with gov.cpu_place('probe'):
                raise ValueError('boom')
        self.assertEqual({}, gov.cpu_holders())

    def test_the_catalogue_gate_takes_a_place_only_for_a_declared_cpu_computation(self):
        import pandas as pd
        from types import SimpleNamespace
        from wama.common.catalog.data_types import DataType, TypedFrame
        from wama.common.services.function_process import run_pure_function
        held = []

        def probe(frame, **_):
            held.append(len(gov.cpu_holders()))
            return frame

        port = SimpleNamespace(key='x', optional=False, cardinality='one')
        frame = TypedFrame(pd.DataFrame({'a': [1]}), DataType.TABLE)
        for cost in ({'cpu_bound': True}, {}):
            spec = SimpleNamespace(key='probe', inputs=[port], outputs=[], cost=cost,
                                   call_params=lambda params: {}, fn=probe)
            run_pure_function(spec, {'x': frame}, {})
        self.assertEqual([1, 0], held)
        self.assertEqual({}, gov.cpu_holders())

    def test_no_door_of_the_catalogue_computes_without_asking_for_its_place(self):
        """Whatever the door (2026-12-24 : the Explorer's view called `spec.fn` beside the gate, and
        its calculations were counted nowhere) : a call to `spec.fn` stands under `compute_place`."""
        import ast
        from pathlib import Path
        from django.conf import settings
        seen, outside = 0, []
        for world in ('wama', 'wama_data', 'wama_lab'):
            for path in (Path(settings.BASE_DIR) / world).rglob('*.py'):
                if path.name.startswith('tests') or 'spec.fn(' not in (text := path.read_text('utf-8')):
                    continue
                tree = ast.parse(text)
                covered = {id(node) for block in ast.walk(tree) if isinstance(block, ast.With)
                           and any(isinstance(i.context_expr, ast.Call)
                                   and getattr(i.context_expr.func, 'id', '') == 'compute_place'
                                   for i in block.items)
                           for node in ast.walk(block)}
                for node in ast.walk(tree):
                    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                            and node.func.attr == 'fn' and getattr(node.func.value, 'id', '') == 'spec'):
                        seen += 1
                        if id(node) not in covered:
                            outside.append(f'{path.name}:{node.lineno}')
        self.assertGreaterEqual(seen, 2, 'the reading no longer finds the doors')
        self.assertEqual([], outside)

    def _ram(self, percent):
        """The machine's memory, as the common reader gives it (0 : unreadable)."""
        from wama.model_manager.services.memory_monitor import RAMUsage, WAMAMemoryMonitor
        usage = RAMUsage(total_gb=48, available_gb=0, used_gb=0, percent=percent, process_rss_gb=0,
                         process_vms_gb=0, process_percent=0)
        return mock.patch.object(WAMAMemoryMonitor, 'get_ram_usage', return_value=usage)

    def test_when_memory_is_high_one_computation_runs_at_a_time_and_never_none(self):
        """2026-12-25 (Fabien, 2026-12-14 : memory « must enter the admission, beside the VRAM ») : a
        second computation waits for the first ; alone, it always leaves — the memory may be held by
        something no wait would give back."""
        take = gov._cpu_try_take
        with self._ram(95.0):
            first = take(self.redis, 'first', 4)
            self.assertIsNotNone(first, 'alone, it leaves')
            self.assertIsNone(take(self.redis, 'second', 4))
            gov._cpu_give_back(self.redis, first, 'first')
            self.assertIsNotNone(take(self.redis, 'second', 4))
            with mock.patch.object(gov, '_cpu_live', side_effect=lambda client, now: {}):
                self.assertIsNone(take(self.redis, 'third', 4), 'two that saw none running : one leaves')
        for percent in (50.0, 0.0):
            with self.subTest(percent=percent), self._ram(percent):
                self.assertIsNotNone(take(self.redis, f'beside-{percent}', 4))

    def test_the_memory_threshold_is_the_one_shown_or_the_one_declared(self):
        from wama.model_manager.services import memory_monitor
        for declared, limit in (('', memory_monitor.RAM_HIGH_PERCENT), ('60', 60.0),
                                ('much', memory_monitor.RAM_HIGH_PERCENT),
                                ('0', memory_monitor.RAM_HIGH_PERCENT)):
            with self.subTest(declared=declared), \
                    mock.patch.dict(os.environ, {'WAMA_RAM_MAX_PERCENT': declared}):
                self.assertEqual(limit, gov.ram_ceiling_percent())
                with self._ram(limit):
                    self.assertFalse(gov.ram_is_high())
                with self._ram(limit + 1):
                    self.assertTrue(gov.ram_is_high())

    def test_the_number_of_places_is_declared_or_the_cores_less_a_reserve(self):
        with mock.patch.dict(os.environ, {'WAMA_CPU_PLACES': '3'}):
            self.assertEqual(3, gov.cpu_places())
        with mock.patch.dict(os.environ, {'WAMA_CPU_PLACES': ''}), \
                mock.patch.object(os, 'cpu_count', return_value=8):
            self.assertEqual(8 - gov.CPU_RESERVED_CORES, gov.cpu_places())
        with mock.patch.dict(os.environ, {'WAMA_CPU_PLACES': ''}), \
                mock.patch.object(os, 'cpu_count', return_value=1):
            self.assertEqual(1, gov.cpu_places())
