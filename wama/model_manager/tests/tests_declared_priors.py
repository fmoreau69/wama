"""The a-priori quality of a model: declared priors, the structural index, and its calibration.

Declared a-priori quality, WITH its source (2026-10-03, Fabien's decision). Measured that day: none
of the six music models carried a quality signal, so the draw ranked them by VRAM — MiniMax-Music3
(13 GB) above YuE2 (8.8 GB). The table covers the models the structural prior cannot rate and no
machine-readable third-party bench covers.

The structural fiche and the calibration of the characteristics on sourced notes (2026-12-23,
Fabien's decision: « garde la fiche structurelle et calibre sur les notes sourcées »): the weight of
the parameters and of the MoE is MEASURED on third-party notes, one scale at a time.
"""
import math

from django.test import SimpleTestCase, TestCase

from wama.model_manager.models import AIModel
from wama.model_manager.services.model_quality import DECLARED_PRIORS, declared_prior


class EachPriorSaysWhereItComesFromTest(SimpleTestCase):

    def test_every_prior_has_a_number_and_a_dated_source(self):
        for key, (value, source) in DECLARED_PRIORS.items():
            with self.subTest(key=key):
                self.assertIsInstance(value, float)
                self.assertRegex(source, r'20\d\d-\d\d-\d\d', 'a source without a date ages silently')

    def test_an_undeclared_model_has_no_prior(self):
        self.assertIsNone(declared_prior('composer:nowhere'))
        self.assertIsNone(declared_prior(''))


class ATaskIsRatedWholeOrNotAtAllTest(SimpleTestCase):
    """The selection ranks only the RATED members of a lot: rating part of a task would make the
    unrated ones never drawn — even at the fast end of the cursor. Held on what is DECLARED
    statically (the composer's music models) ; the catalogue-wide check is a measure on the real
    base (`PROSPECTION_PIPELINE`, session of 2026-10-03)."""

    def test_every_music_model_of_the_composer_is_rated(self):
        from wama.composer.utils.model_config import COMPOSER_MODELS
        music = {f'composer:{k}' for k, v in COMPOSER_MODELS.items() if v.get('type') == 'music'}
        self.assertEqual(set(), music - set(DECLARED_PRIORS))


class TheSyncWritesTheDeclaredPriorTest(TestCase):

    def test_a_model_the_discovery_does_not_rate_gets_its_declared_prior(self):
        from wama.model_manager.models import ModelSource, ModelType
        from wama.model_manager.services.model_registry import ModelInfo
        from wama.model_manager.services.model_sync import ModelSyncService
        key = next(iter(DECLARED_PRIORS))
        info = ModelInfo(id=key.split(':', 1)[1], name='x', model_type=ModelType.MUSIC,
                         source=ModelSource(key.split(':', 1)[0]), vram_gb=1.0)
        ModelSyncService()._sync_model(key, info)
        self.assertEqual(DECLARED_PRIORS[key][0],
                         AIModel.objects.get(model_key=key).quality_index)

    def test_a_value_the_discovery_states_still_wins(self):
        from wama.model_manager.models import ModelSource, ModelType
        from wama.model_manager.services.model_registry import ModelInfo
        from wama.model_manager.services.model_sync import ModelSyncService
        key = next(iter(DECLARED_PRIORS))
        info = ModelInfo(id=key.split(':', 1)[1], name='x', model_type=ModelType.MUSIC,
                         source=ModelSource(key.split(':', 1)[0]), quality_index=12.5)
        ModelSyncService()._sync_model(key, info)
        self.assertEqual(12.5, AIModel.objects.get(model_key=key).quality_index)


class SizeInANameTest(SimpleTestCase):

    def test_the_total_and_the_active_parameters_a_name_publishes(self):
        from wama.model_manager.services.benchmark_sync import name_params
        for name, expected in (('Qwen3-VL-235B-A22B-Instruct', (235.0, 22.0)),
                               ('Qwen3.5 397B A17B', (397.0, 17.0)),
                               ('qwen3.6:35b-a3b', (35.0, 3.0)),
                               ('nvidia/parakeet-tdt-0.6b-v2', (0.6, None)),
                               ('abr-ai/niagara-84m-batch.en', (0.084, None)),
                               ('Gemma 4 26B A4B', (26.0, 4.0))):
            with self.subTest(name=name):
                self.assertEqual(expected, name_params(name))

    def test_no_size_no_guess(self):
        from wama.model_manager.services.benchmark_sync import name_params
        for name in ('Claude Opus 5.5 (High)', 'gemma4:e4b', 'qwen4:latest', 'BAAI/bge-m3', ''):
            with self.subTest(name=name):
                self.assertEqual((None, None), name_params(name))
        # An « active » without a total under which it fits is not one.
        self.assertEqual((None, None), name_params('Wan 2.2 A14B'))


class AMoeIsCreditedWithItsTotalsTest(SimpleTestCase):
    """2026-12-23: the calibration measured that the totals predict the notes best — the square root
    of 2026-08-19 penalised the MoE, the actives alone even more."""

    def test_a_moe_rates_like_a_dense_model_of_the_same_total(self):
        from wama.model_manager.services.model_quality import MOE_ACTIVE_EXPONENT, apriori_quality_index
        self.assertEqual(0.0, MOE_ACTIVE_EXPONENT)
        self.assertEqual(apriori_quality_index(params_b=35.0),
                         apriori_quality_index(params_b=35.0, params_active_b=3.0))

    def test_the_exponent_is_what_the_index_reads(self):
        # Counter-check: the constant is read, not a dead letter — at 0.5 the MoE falls back to √.
        from unittest import mock
        from wama.model_manager.services import model_quality as mq
        with mock.patch.object(mq, 'MOE_ACTIVE_EXPONENT', 0.5):
            self.assertEqual(round(10 * math.log2(math.sqrt(35.0 * 3.0)), 2),
                             mq.apriori_quality_index(params_b=35.0, params_active_b=3.0))


class StructuralFicheTest(SimpleTestCase):

    def test_the_parameters_come_from_the_weights_headers_of_a_hub_model(self):
        from wama.model_manager.services.model_quality import structural_fiche
        row = AIModel(capabilities={'task': 'ocr'}, extra_info={'weights': {'precision': {
            'transformer': {'params': 11901408320}, 'vae': {'params': 83819683}}}})
        self.assertEqual({'params_total_b': 11.985, 'source': 'weights'}, structural_fiche(row))

    def test_nothing_known_nothing_said(self):
        from wama.model_manager.services.model_quality import structural_fiche
        self.assertEqual({}, structural_fiche(AIModel(capabilities={'task': 'ocr'})))


def _obs(scale, points, family=('text-generation', 'preference', '')):
    return [{'family': family, 'scale': scale, 'key': f'name:{n}', 'name': n, 'y': y}
            for n, y in points]


class CharacteristicsCalibrationTest(SimpleTestCase):

    def test_the_exponent_that_fits_the_notes_is_found(self):
        """Notes that follow the TOTALS exactly: k = 0 fits perfectly, the √ and the actives less."""
        from wama.model_manager.services.model_quality import characteristics_calibration
        sizes = [(8, None), (14, None), (32, None), (70, None), (30, 3), (235, 22), (80, 3),
                 (122, 10), (26, 4)]
        points = [(f'm-{t}b' + (f'-a{a}b' if a else ''), math.log2(t)) for t, a in sizes]
        rows = characteristics_calibration(_obs('arena', points))
        self.assertEqual(1, len(rows))
        row = rows[0]
        self.assertEqual((9, 5), (row['models'], row['moe']))
        self.assertAlmostEqual(1.0, row['r2'][0.0])
        self.assertLess(row['r2'][0.5], row['r2'][0.0])
        self.assertLess(row['r2'][1.0], row['r2'][0.5])
        self.assertEqual(0.0, row['free_exponent'])

    def test_notes_that_follow_the_actives_give_an_exponent_of_one(self):
        # Counter-check: the measure is not a constant answer.
        from wama.model_manager.services.model_quality import characteristics_calibration
        sizes = [(8, None), (14, None), (32, None), (70, None), (30, 3), (235, 22), (80, 3),
                 (122, 10), (26, 4)]
        points = [(f'm-{t}b' + (f'-a{a}b' if a else ''), math.log2(a or t)) for t, a in sizes]
        self.assertEqual(1.0, characteristics_calibration(_obs('arena', points))[0]['free_exponent'])

    def test_two_scales_are_never_mixed_and_a_thin_one_is_not_rated(self):
        from wama.model_manager.services.model_quality import characteristics_calibration
        many = [(f'm-{s}b', s / 10) for s in (1, 2, 4, 8, 16, 32)]
        few = [(f'n-{s}b', s) for s in (1, 2, 4)]
        rows = characteristics_calibration(_obs('a', many) + _obs('b', few)
                                           + _obs('c', [('Closed Model', 1.0)] * 9))
        self.assertEqual(['a'], [r['scale'] for r in rows])
        self.assertEqual({}, rows[0]['r2'], 'no MoE, no exponent to compare')
        self.assertIsNone(rows[0]['free_exponent'])
