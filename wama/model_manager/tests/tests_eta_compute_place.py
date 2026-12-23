"""
L'ETA d'un modèle DISTANT se range sous sa SOURCE, et un modèle CHAUD ne paie pas de chargement
(`eta_estimator.compute_place` / `is_warm`, décision de Fabien le 2026-10-26).

Mesuré le jour même : les tours d'assistant chez Albert et ILaaS s'apprenaient sous la carte
locale, et `transcriber:albert` existait sous DEUX empreintes (`cpu` et la RTX) — deux moyennes
pour une seule vitesse, celle du fournisseur. Et le transcriber déclarait son modèle « non chargé »
à chaque card alors qu'il le garde en mémoire depuis le 2026-09-25 : l'estimation lui ajoutait un
chargement qui n'avait pas lieu.

Aucun de ces défauts ne se voit à l'exécution : l'ETA reste PLAUSIBLE, juste fausse.
"""
import importlib
from types import SimpleNamespace
from unittest import mock

from django.apps import apps as django_apps
from django.test import SimpleTestCase, TestCase

from wama.model_manager.models import ModelRuntimeStat
from wama.model_manager.services import eta_estimator
from wama.model_manager.services.eta_estimator import (
    _DEFAULT_LOAD, _DEFAULT_PER_UNIT, comparable_speeds, compute_place, estimate, is_warm,
    learned_speed, record_run,
)

LOCAL = 'fake-gpu|0GB'
RESIDENT = 'wama.common.services.resource_governor.resident_models'


def _on_this_machine():
    return mock.patch.object(eta_estimator, 'hardware_fingerprint', return_value=LOCAL)


class ComputePlaceTest(TestCase):

    def test_a_remote_model_is_placed_under_its_source_in_each_key_form(self):
        with _on_this_machine():
            self.assertEqual(compute_place('albert:whisper-large-v3'), 'albert')          # catalogue
            self.assertEqual(compute_place('assistant-turn:ilaas:qwen-3.8-27b'), 'ilaas')  # usage
            self.assertEqual(compute_place('transcriber:albert'), 'albert')               # moteur

    def test_counter_proof_a_local_key_stays_on_this_hardware(self):
        with _on_this_machine():
            self.assertEqual(compute_place('transcriber:whisper-large-v3'), LOCAL)
            # Un SEGMENT nomme la source, jamais une sous-chaîne.
            self.assertEqual(compute_place('transcriber:albertine'), LOCAL)

    def test_a_remote_run_is_learned_and_read_back_under_its_source(self):
        with _on_this_machine():
            record_run('eta-guard:albert:some-model', size=100, unit='token', process_seconds=5)
            self.assertTrue(ModelRuntimeStat.objects.filter(
                model_key='eta-guard:albert:some-model', hardware_fingerprint='albert').exists())
            self.assertFalse(ModelRuntimeStat.objects.filter(
                model_key='eta-guard:albert:some-model', hardware_fingerprint=LOCAL).exists())
            self.assertEqual(learned_speed('eta-guard:albert:some-model')[2], 1)

    def test_comparable_speeds_reads_each_key_at_its_own_place(self):
        with _on_this_machine():
            record_run('albert:eta-guard-remote', size=10, unit='token', process_seconds=2)
            record_run('eta-guard:local-model', size=10, unit='token', process_seconds=4)
            speeds = comparable_speeds(['albert:eta-guard-remote', 'eta-guard:local-model'])
        self.assertEqual(speeds, {'albert:eta-guard-remote': 0.2, 'eta-guard:local-model': 0.4})


class ModelSpeedIsLearnedWithTheOperationCellTest(TestCase):
    """Une clé d'opération (`enhancer:img:<id>:x4`, `imager:img:<id>`) range l'ETA fine ; la vitesse
    du MODÈLE s'apprend dans le même geste sous sa clé de catalogue, celle que le tirage lit
    (`comparable_speeds`) — elle ne l'était jamais hors des bancs (`WAMA_QUALITE §10.13`, M4)."""

    MODEL = 'eta-guard:image-model'
    CELL = 'eta-guard-app:img:image-model'

    def setUp(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=self.MODEL, name='m', model_type='other', source='eta-guard')

    def test_the_model_line_is_learned_with_the_cell(self):
        with _on_this_machine():
            record_run(self.CELL, size=10, unit='step', process_seconds=5, catalogue_key=self.MODEL)
            self.assertEqual(learned_speed(self.MODEL), ('step', 0.5, 1))
            self.assertEqual(learned_speed(self.CELL), ('step', 0.5, 1))

    def test_a_line_already_learned_in_another_unit_is_not_mixed(self):
        with _on_this_machine():
            record_run(self.MODEL, size=4, unit='image', process_seconds=2)      # un banc
            record_run(self.CELL, size=10, unit='step', process_seconds=5, catalogue_key=self.MODEL)
            self.assertEqual(learned_speed(self.MODEL), ('image', 0.5, 1))

    def test_counter_proof_a_key_outside_the_catalogue_learns_no_model_line(self):
        with _on_this_machine():
            record_run(self.CELL, size=10, unit='step', process_seconds=5,
                       catalogue_key='eta-guard:not-in-catalogue')
            self.assertIsNone(learned_speed('eta-guard:not-in-catalogue'))


class RemoteModelsNeverLearnALoadTest(TestCase):

    def test_a_load_measured_on_a_remote_model_is_not_learned(self):
        with _on_this_machine():
            record_run('albert:eta-guard-remote', size=10, unit='token', process_seconds=2,
                       load_seconds=7)
        self.assertIsNone(ModelRuntimeStat.objects.get(model_key='albert:eta-guard-remote')
                          .load_ema_seconds)

    def test_counter_proof_a_local_model_learns_its_load(self):
        with _on_this_machine():
            record_run('eta-guard:local-model', size=10, unit='token', process_seconds=2,
                       load_seconds=7)
        self.assertEqual(ModelRuntimeStat.objects.get(model_key='eta-guard:local-model')
                         .load_ema_seconds, 7)


class ModelSwitchCostTest(TestCase):
    """Le coût d'un CHANGEMENT de modèle — le décharger, charger le suivant —, appris là où un
    modèle se charge et lu par l'ordonnanceur de lot (`eta_estimator.record_load`, `record_unload`,
    `switch_seconds`, 2026-12-13 ; `WAMA_APP_GENERATION_ROUTE §10.6` 4.5)."""

    def test_a_measured_load_and_unload_are_read_back_as_the_switch_cost(self):
        with _on_this_machine():
            eta_estimator.record_load('eta-guard:switch', 12.0)
            eta_estimator.record_unload('eta-guard:switch', 0.5)
            self.assertEqual(eta_estimator.switch_seconds('eta-guard:switch'), (12.0, 0.5))
            eta_estimator.record_load('eta-guard:switch', 22.0)        # moyenne mobile
            self.assertAlmostEqual(eta_estimator.switch_seconds('eta-guard:switch')[0], 15.0)

    def test_a_load_under_the_floor_is_not_a_load(self):
        """Un modèle déjà résident, un backend paresseux : quelques ms, rien n'est appris."""
        with _on_this_machine():
            eta_estimator.record_load('eta-guard:switch', eta_estimator.COLD_LOAD_FLOOR_S / 10)
        self.assertFalse(ModelRuntimeStat.objects.filter(model_key='eta-guard:switch').exists())

    def test_a_remote_model_costs_nothing_to_switch(self):
        with _on_this_machine():
            eta_estimator.record_load('albert:eta-guard-remote', 9.0)
            self.assertEqual(eta_estimator.switch_seconds('albert:eta-guard-remote'), (0.0, 0.0))
        self.assertFalse(ModelRuntimeStat.objects.filter(
            model_key='albert:eta-guard-remote').exists())

    def test_counter_proof_without_a_measure_the_load_is_the_apriori(self):
        with _on_this_machine():
            self.assertEqual(eta_estimator.switch_seconds('eta-guard:never', 'audio_sec'),
                             (_DEFAULT_LOAD['audio_sec'], 0.0))

    def test_the_estimate_pays_the_measured_load_before_any_learned_run(self):
        """La ligne née d'un chargement n'a aucun traitement appris : l'estimation garde l'a priori
        du traitement, mais paie le chargement MESURÉ."""
        with _on_this_machine():
            eta_estimator.record_load('eta-guard:switch', 40.0)
            seconds = estimate('eta-guard:switch', size=1, unit='item', model_loaded=False)
        self.assertEqual(seconds, 40.0 + _DEFAULT_PER_UNIT['item'])

    def test_ollama_reports_its_own_load_and_it_is_learned_under_the_catalogue_key(self):
        from wama.common.utils import model_loads
        from wama.common.utils.ollama_host import learn_load
        with _on_this_machine(), mock.patch.object(model_loads, 'note') as noted:
            learn_load('eta-guard-llm', {'load_duration': 6_500_000_000})
            learn_load('eta-guard-llm', {'load_duration': 9_000_000})    # résident : 9 ms
            learn_load('eta-guard-llm', {'message': {'content': 'sans durée'}})
            self.assertEqual(eta_estimator.switch_seconds('ollama:eta-guard-llm:latest'),
                             (6.5, 0.0))
        # Ni dans la durée max de l'étape en cours (2026-12-22) : la note commune la recule
        # (le plancher, c'est elle qui l'applique).
        self.assertEqual([6.5, 0.009], [call.args[0] for call in noted.call_args_list])

    def test_the_max_duration_of_a_step_reads_only_a_measured_load(self):
        """`measured_only` (revérification 2026-12-23): no a priori for the guard of a step."""
        with _on_this_machine():
            self.assertEqual(eta_estimator.switch_seconds('eta-guard:never', 'audio_sec',
                                                          measured_only=True), (0.0, 0.0))
            eta_estimator.record_load('eta-guard:switch', 12.0)
            self.assertEqual(eta_estimator.switch_seconds('eta-guard:switch', 'audio_sec',
                                                          measured_only=True)[0], 12.0)


class WarmModelsPayNoLoadTest(TestCase):
    """L'a priori de domaine seul (aucune ligne apprise) : la différence est le chargement."""

    SIZE = 10
    COMPUTE = _DEFAULT_PER_UNIT['audio_sec'] * SIZE
    LOAD = _DEFAULT_LOAD['audio_sec']

    def _estimate(self, key, resident=None):
        with _on_this_machine(), mock.patch(RESIDENT, return_value=resident or {}):
            return estimate(key, size=self.SIZE, unit='audio_sec')

    def test_a_remote_model_pays_no_load(self):
        self.assertAlmostEqual(self._estimate('albert:eta-guard-asr'), self.COMPUTE)
        self.assertAlmostEqual(self._estimate('transcriber:albert'), self.COMPUTE)

    def test_a_resident_local_model_pays_no_load_under_its_key_or_a_prefixed_one(self):
        resident = {'transcriber:eta-guard-asr': 3.0}
        self.assertAlmostEqual(self._estimate('transcriber:eta-guard-asr', resident), self.COMPUTE)
        self.assertAlmostEqual(self._estimate('assistant-turn:transcriber:eta-guard-asr', resident),
                               self.COMPUTE)

    def test_counter_proof_a_cold_local_model_pays_its_load(self):
        self.assertAlmostEqual(self._estimate('transcriber:eta-guard-asr'), self.COMPUTE + self.LOAD)
        self.assertAlmostEqual(self._estimate('transcriber:eta-guard-asr', {'other:model': 1.0}),
                               self.COMPUTE + self.LOAD)

    def test_the_caller_that_knows_the_model_loaded_still_decides(self):
        with _on_this_machine(), mock.patch(RESIDENT, return_value={}):
            self.assertAlmostEqual(estimate('transcriber:eta-guard-asr', size=self.SIZE,
                                            unit='audio_sec', model_loaded=True), self.COMPUTE)

    def test_is_warm_on_an_empty_key_is_false(self):
        with mock.patch(RESIDENT, return_value={'': 1.0}):
            self.assertFalse(is_warm(''))


class UnknownResidencyIsDecidedByTheGovernorTest(TestCase):
    """`model_loaded=None` — l'appelant ne sait pas (2026-10-27, Fabien : « le gouverneur sait quels
    modèles sont chargés en vram »). Les vues de progression et les ETA de process supposaient le
    modèle CHARGÉ : un modèle froid s'annonçait sans son chargement."""

    SIZE = WarmModelsPayNoLoadTest.SIZE
    COMPUTE = WarmModelsPayNoLoadTest.COMPUTE
    LOAD = WarmModelsPayNoLoadTest.LOAD
    MODEL = 'transcriber:eta-guard-asr'

    def setUp(self):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=self.MODEL, name='guard', model_type='speech',
                               source='transcriber')

    def _estimate(self, key, resident=None):
        with _on_this_machine(), mock.patch(RESIDENT, return_value=resident or {}):
            return estimate(key, size=self.SIZE, unit='audio_sec', model_loaded=None)

    def test_a_catalogue_model_the_governor_does_not_hold_pays_its_load(self):
        self.assertAlmostEqual(self._estimate(self.MODEL), self.COMPUTE + self.LOAD)
        self.assertAlmostEqual(self._estimate('eta-guard-usage:' + self.MODEL),
                               self.COMPUTE + self.LOAD)

    def test_counter_proof_a_resident_model_pays_none(self):
        self.assertAlmostEqual(self._estimate(self.MODEL, {self.MODEL: 3.0}), self.COMPUTE)

    def test_an_operation_key_names_no_model_and_pays_no_load(self):
        self.assertAlmostEqual(self._estimate('eta-guard:convert:video'), self.COMPUTE)

    def test_a_declaration_without_its_loaded_flag_lets_the_governor_decide(self):
        from wama.common.services.process_runs import process_eta
        spec = SimpleNamespace(key='p', eta=lambda item: (self.MODEL, 1.0, 'item'))
        self.assertIsNone(process_eta(spec, object())[3])


class TranscribeEtaReadsWarmthTest(TestCase):
    """`transcribe_eta` (le process `transcribe`) disait « non chargé » quel que soit l'état."""

    TRIPLET = ('transcriber:whisper', 60.0, 'audio_sec')

    def _warmth(self, card, resident):
        from wama.transcriber import workers
        with mock.patch.object(workers, 'transcriber_eta_key_size', return_value=self.TRIPLET), \
                mock.patch(RESIDENT, return_value=resident):
            return workers.transcribe_eta(card)[3]

    def test_the_model_that_ran_resident_is_warm(self):
        card = SimpleNamespace(model_key='transcriber:eta-guard-asr', backend='auto')
        self.assertTrue(self._warmth(card, {'transcriber:eta-guard-asr': 3.0}))

    def test_the_requested_model_resident_is_warm_before_any_run(self):
        card = SimpleNamespace(model_key='', backend='transcriber:eta-guard-asr')
        self.assertTrue(self._warmth(card, {'transcriber:eta-guard-asr': 3.0}))

    def test_counter_proof_cold_or_auto_is_not_warm(self):
        self.assertFalse(self._warmth(
            SimpleNamespace(model_key='transcriber:eta-guard-asr', backend='auto'), {}))
        # « auto » n'a pas encore de modèle : rien à dire de sa résidence.
        self.assertFalse(self._warmth(SimpleNamespace(model_key='', backend='auto'),
                                      {'auto': 1.0}))


class TranscriptionSpeedIsLearnedUnderTheDrawnKeyTest(SimpleTestCase):
    """La vitesse d'une transcription s'apprend sous la clé de CATALOGUE que le tirage lit
    (`comparable_speeds`) — elle s'apprenait sous le nom du moteur, et le curseur rapide/qualité
    du transcriber ne lisait aucune vitesse hors de Whisper (`WAMA_QUALITE §10.13`, M4)."""

    def _key(self, **card):
        from wama.transcriber import workers
        fields = {'model_key': '', 'backend': 'auto', 'used_backend': '', 'duration_seconds': 60.0}
        return workers.transcriber_eta_key_size(SimpleNamespace(**{**fields, **card}),
                                                engine='nemo')[0]

    def test_the_model_that_ran_names_the_speed(self):
        self.assertEqual(self._key(model_key='transcriber:canary-1b-v2'), 'transcriber:canary-1b-v2')

    def test_the_requested_model_names_it_before_any_run(self):
        self.assertEqual(self._key(backend='transcriber:parakeet-tdt-0.6b-v3'),
                         'transcriber:parakeet-tdt-0.6b-v3')

    def test_counter_proof_auto_not_yet_drawn_falls_back_on_the_engine(self):
        self.assertEqual(self._key(), 'transcriber:nemo')


class MigrationPutsRemoteRowsUnderTheirSourceTest(TestCase):
    """`model_manager/0028` : la transformation des lignes déjà apprises."""

    def _migrate(self):
        module = importlib.import_module(
            'wama.model_manager.migrations.0028_eta_remote_models_under_their_source')
        module.remote_rows_under_their_source(django_apps, None)

    def test_a_remote_key_split_over_two_fingerprints_keeps_its_best_row_under_its_source(self):
        ModelRuntimeStat.objects.create(model_key='eta-guard:albert', hardware_fingerprint='cpu',
                                        unit='audio_sec', samples=1, per_unit_ema_seconds=9.0)
        ModelRuntimeStat.objects.create(model_key='eta-guard:albert', hardware_fingerprint=LOCAL,
                                        unit='audio_sec', samples=22, per_unit_ema_seconds=0.1,
                                        load_ema_seconds=4.0)
        self._migrate()
        row = ModelRuntimeStat.objects.get(model_key='eta-guard:albert')
        self.assertEqual((row.hardware_fingerprint, row.samples, row.load_ema_seconds),
                         ('albert', 22, None))

    def test_counter_proof_a_local_row_is_untouched(self):
        ModelRuntimeStat.objects.create(model_key='eta-guard:local-model', hardware_fingerprint=LOCAL,
                                        unit='token', samples=3, per_unit_ema_seconds=0.1,
                                        load_ema_seconds=4.0)
        self._migrate()
        row = ModelRuntimeStat.objects.get(model_key='eta-guard:local-model')
        self.assertEqual((row.hardware_fingerprint, row.load_ema_seconds), (LOCAL, 4.0))


class HardwareFingerprintReadsTheCardOnceTest(SimpleTestCase):
    """L'empreinte matérielle lit la carte par la mesure UNIQUE du gouverneur (2026-12-19) : elle
    importait torch, dont le premier import pose le plafond CUDA — un contexte ouvert sur la carte
    dans tout processus qui enregistrait le chargement d'un modèle Ollama (service de traduction,
    web). Même chaîne qu'avant : les durées apprises restent sous leur empreinte."""

    def setUp(self):
        from wama.common.services import resource_governor as gov
        self.gov = gov
        self.saved = (gov._CARD_GB, gov._CARD_NAME)
        gov._CARD_GB, gov._CARD_NAME = 0.0, ''
        eta_estimator.hardware_fingerprint.cache_clear()

    def tearDown(self):
        self.gov._CARD_GB, self.gov._CARD_NAME = self.saved
        eta_estimator.hardware_fingerprint.cache_clear()

    def _no_torch(self):
        # Un processus qui n'a pas chargé torch (web, service sans modèle torch) — la suite, elle, l'a
        # chargé et a ouvert CUDA, ce qui ferait lire la carte par torch, légitimement.
        return mock.patch.dict('sys.modules', {'torch': None})

    def _card(self, gpus):
        return mock.patch('wama.common.services.system_monitor.SystemMonitor.get_gpu_info',
                          return_value=gpus)

    def test_the_fingerprint_keeps_its_string_from_the_governor_reading(self):
        # 24564 Mio (nvidia-smi d'une RTX 4090) → 23,99 Gio → 26 Go décimaux, comme torch le disait
        # (« NVIDIA GeForce RTX 4090|26GB » mesuré par les deux voies) ; le nom vient du gouverneur.
        with self._card([{'name': 'Fake Card', 'memory_total_gb': 23.99}]), self._no_torch():
            self.assertEqual(eta_estimator.hardware_fingerprint(), 'Fake Card|26GB')

    def test_without_a_card_the_fingerprint_is_cpu(self):
        with self._card(None), self._no_torch():
            self.assertEqual(eta_estimator.hardware_fingerprint(), 'cpu')

    def test_reading_the_card_never_imports_torch(self):
        import builtins
        real_import = builtins.__import__
        imported = []

        def spy(name, *args, **kwargs):
            if name == 'torch':
                imported.append(name)
            return real_import(name, *args, **kwargs)
        with self._card([{'name': 'Card', 'memory_total_gb': 23.99}]), self._no_torch(), \
                mock.patch('builtins.__import__', side_effect=spy):
            self.assertEqual(self.gov.total_vram_gb(), 23.99)
            self.assertEqual(self.gov.card_name(), 'Card')
        self.assertEqual(imported, [])
