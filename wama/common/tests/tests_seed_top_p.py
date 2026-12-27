"""The SEED and the TOP P — the two neighbours of the temperature (2026-10-22).

Fabien: « certains modèles comme dans l'Imager portent déjà seed ou graine. Vérifie bien ce qui
existe déjà pour ne pas faire de doublon. On aligne tout parfaitement. » What is kept here:
  • ONE setting each (`seed_param`, `top_p_param`), bound to a model choice, greyed under a model
    that does not read it, EMPTY = a choice (a fresh draw ; the model's own) — the imager's seed
    joined it and its local exception went;
  • the model CARRIES it — an engine declares `reads_seed` / `default_top_p` (every image and video
    engine reads the seed, declared once on their base), Ollama and an OpenAI-compatible provider
    read both, the Anthropic API neither;
  • the call sends them only when set, and only where they are read.
"""
import importlib.util
import json
import random
from pathlib import Path
from unittest import mock, skipUnless

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama.common.utils import llm_utils
from wama.common.utils.model_capabilities import (SEED, TEMPERATURE, TOP_P, apply_engine_flags,
                                                  ollama_parameter)
from wama.common.utils.param_schema import (EMPTY_IS_NONE_TYPES, cap_bindings, coerce_schema_values,
                                            sampling_of, sampling_options, seed_param, top_p_param)

MEASURE = 'wama.common.utils.ollama_host.measured_load'


class TheTwoSettingsTest(SimpleTestCase):

    SCHEMA = [{'name': 'model', 'type': 'select'},
              {'name': 'seed', **seed_param('model')}, {'name': 'top_p', **top_p_param('model')}]

    def test_each_is_advanced_and_bound_to_what_the_model_reads(self):
        for p, name in ((seed_param('m'), SEED), (top_p_param('m'), TOP_P)):
            with self.subTest(setting=name):
                self.assertEqual((name, True, None), (p['type'], p['advanced'], p['default']))
                binding = cap_bindings(p)[0]
                self.assertEqual(('m', 'params', 'reads', name),
                                 (binding['field'], binding['capability'], binding['mode'],
                                  binding['param']))

    def test_empty_is_a_choice_and_a_value_is_bounded(self):
        self.assertEqual({'seed': None, 'top_p': None},
                         coerce_schema_values(self.SCHEMA, {'seed': '', 'top_p': ''}))
        self.assertEqual({'seed': 42, 'top_p': 1.0},
                         coerce_schema_values(self.SCHEMA, {'seed': '42', 'top_p': '1.5'}))
        self.assertIsInstance(coerce_schema_values(self.SCHEMA, {'seed': '41.6'})['seed'], int)
        # Counter-check: a number left empty is « not given », never a choice.
        self.assertEqual({}, coerce_schema_values([{'name': 'n', 'type': 'number'}], {'n': ''}))

    def test_the_rule_is_shared_by_the_panel_and_the_imager_lost_its_own(self):
        """The panel, the ⚙ and a birth read ONE rule (`param_schema.emptied_values`, 2026-11-25) :
        a sampling setting emptied is the model's."""
        from wama.common.utils.param_schema import emptied_values
        from wama.imager import views as imager_views
        schema = [{'name': name, 'type': name} for name in EMPTY_IS_NONE_TYPES]
        self.assertEqual({name: None for name in EMPTY_IS_NONE_TYPES},
                         emptied_values(schema, {name: '' for name in EMPTY_IS_NONE_TYPES}))
        self.assertFalse(hasattr(imager_views, 'SETTINGS_EMPTY_IS_VALUE'))

    def test_an_item_reads_as_three_settings_and_an_engine_gets_the_set_ones(self):
        item = mock.Mock(llm_temperature=0.3, llm_seed=None, llm_top_p=0.9)
        self.assertEqual({'temperature': 0.3, 'seed': None, 'top_p': 0.9}, sampling_of(item, 'llm_'))
        self.assertEqual({'temperature': 0.3, 'top_p': 0.9}, sampling_options(item, 'llm_'))
        self.assertEqual({'seed': 5}, sampling_options({'seed': 5, 'temperature': ''}))


class TheModelCarriesThemTest(SimpleTestCase):

    def test_the_engines_declare_what_they_read(self):
        from wama.common.backends.audio8_backend import Audio8Backend
        from wama.common.backends.bark_backend import BarkBackend
        from wama.common.backends.coqui_backend import CoquiBackend
        from wama.common.backends.diffusers_backend import DiffusersBackend
        from wama.common.backends.higgs_backend import HiggsAudioBackend
        from wama.common.backends.kokoro_backend import KokoroBackend
        from wama.common.backends.qwen3_tts_backend import Qwen3TTSBackend
        # Values measured in the libraries (2026-10-22): Audio8's hard-coded 0.95, Higgs'
        # `serve_engine` default, XTTS' `config.json`, Qwen3-TTS' `generation_config.json`.
        for cls, top_p in ((Audio8Backend, 0.95), (HiggsAudioBackend, 0.95), (CoquiBackend, 0.85),
                           (Qwen3TTSBackend, 1.0)):
            with self.subTest(engine=cls.__name__):
                caps = apply_engine_flags({}, cls)
                self.assertTrue({SEED, TOP_P} <= set(caps['params']))
                self.assertEqual(top_p, caps['recommended_top_p'])
        bark = apply_engine_flags({}, BarkBackend)
        self.assertEqual((True, False), (SEED in bark['params'], TOP_P in bark['params']))
        kokoro = apply_engine_flags({'params': [SEED, TOP_P], 'recommended_top_p': 0.9}, KokoroBackend)
        self.assertEqual(([], None), (kokoro['params'], kokoro['recommended_top_p']),
                         'nothing to draw: a value left by an earlier sync does not survive')
        self.assertIn(SEED, apply_engine_flags({}, DiffusersBackend)['params'],
                      'declared once on the image and video base')

    def test_an_engine_names_the_other_settings_it_reads(self):
        """2026-12-01 : Higgs' dialogue and scene were shown by a regular expression on the model's
        name ; the engine now says it reads them (`reads_settings`), the `reads` binding greys them
        under any other engine."""
        from wama.common.backends.higgs_backend import HiggsAudioBackend
        from wama.common.backends.kokoro_backend import KokoroBackend
        higgs = apply_engine_flags({'params': ['multi_speaker']}, HiggsAudioBackend)['params']
        self.assertEqual(1, higgs.count('multi_speaker'), 'added once, never twice')
        self.assertIn('scene_description', higgs)
        self.assertNotIn('multi_speaker', apply_engine_flags({}, KokoroBackend).get('params') or [])

    def test_an_engine_that_says_nothing_affirms_nothing(self):
        from wama.common.backends.tts_base import TTSBackend

        class Silent(TTSBackend):
            def load(self, model=None):
                return True

            def unload(self):
                pass

            def process(self, **kwargs):
                return ''
        self.assertEqual({'params': ['voice']}, apply_engine_flags({'params': ['voice']}, Silent))

    def test_ollama_and_an_openai_compatible_provider_read_both_the_anthropic_api_neither(self):
        from wama.model_manager.services.cloud_models import declared_listing, model_info_for
        from wama.model_manager.services.model_registry import ModelRegistry
        chat = ModelRegistry._capacites_canoniques({'completion'}, 'gemma4:12b')
        self.assertEqual([TEMPERATURE, SEED, TOP_P], chat['params'])
        ocr = ModelRegistry._capacites_canoniques({'completion', 'vision'}, 'glm-ocr:latest')
        self.assertEqual(['language'], ocr['params'], 'a family that declares keeps its own')
        albert = model_info_for('albert', {'id': 'gpt-oss-120b', 'type': 'text-generation'})
        self.assertEqual([TEMPERATURE, SEED, TOP_P], albert.capabilities['params'])
        anthropic = model_info_for('anthropic', {'id': 'claude-x', 'type': 'image-text-to-text'})
        self.assertEqual([TEMPERATURE], anthropic.capabilities['params'])
        cli = model_info_for('claude_code', declared_listing('claude_code')[0])
        self.assertEqual([], cli.capabilities['params'])

    def test_the_fiche_follows_the_rule_of_the_call(self):
        """The fiche lists them for exactly the sources `llm_chat` sends them to: a provider that
        stopped being OpenAI-compatible loses them on its fiche too (a single rule, 2026-10-22)."""
        from wama.model_manager.services.cloud_models import model_info_for
        with mock.patch.object(llm_utils, 'openai_compatible_source', return_value=''):
            albert = model_info_for('albert', {'id': 'gpt-oss-120b', 'type': 'text-generation'})
        self.assertEqual([TEMPERATURE], albert.capabilities['params'])

    def test_the_ollama_model_file_gives_the_publishers_top_p(self):
        self.assertEqual(0.95, ollama_parameter('temperature 1\ntop_p 0.95\ntop_k 64', TOP_P))
        self.assertIsNone(ollama_parameter('temperature 1', TOP_P))


class TheEngineUsesThemTest(SimpleTestCase):

    def test_a_seed_is_set_on_the_generators_and_none_draws_afresh(self):
        from wama.common.backends.higgs_backend import HiggsAudioBackend
        engine = HiggsAudioBackend()
        self.assertEqual(11, engine.sampling_seed({'options': {'seed': '11'}}))
        first = random.random()
        engine.sampling_seed({'options': {'seed': 11}})
        self.assertEqual(first, random.random(), 'the same seed, the same draw')
        self.assertIsNone(engine.sampling_seed({'options': {}}))

    def test_a_call_takes_the_cards_top_p_or_the_engines(self):
        from wama.common.backends.higgs_backend import HiggsAudioBackend
        engine = HiggsAudioBackend()
        self.assertEqual(0.95, engine.sampling_top_p({}))
        self.assertEqual(0.5, engine.sampling_top_p({'options': {'top_p': '0.5'}}))

    def test_qwen3_tts_draws_both_stages_with_the_cards_top_p(self):
        import numpy as np

        from wama.common.backends.qwen3_tts_backend import Qwen3TTSBackend
        engine = Qwen3TTSBackend()
        engine._model = mock.Mock()
        engine._model.generate_custom_voice.return_value = ([np.zeros(240, dtype=np.float32)], 24000)
        for asked, expected in ((None, 1.0), (0.7, 0.7)):
            with self.subTest(asked=asked):
                Path(engine.process(text='Bonjour', options={'top_p': asked})).unlink()
                sent = engine._model.generate_custom_voice.call_args.kwargs
                self.assertEqual((expected, expected), (sent['top_p'], sent['subtalker_top_p']))

    def test_audio8_no_longer_writes_its_top_p(self):
        import torch

        from wama.common.backends.audio8_backend import Audio8Backend
        engine = Audio8Backend()
        engine._device = 'cpu'
        engine._processor = mock.Mock(return_value={'input_ids': torch.zeros(1, 2)})
        engine._model = mock.Mock()
        engine._model.generate.return_value = mock.Mock(codes=None)
        engine._model.decode_audio.return_value = (torch.zeros(1, 240), [240])
        engine._model.config.codec_sample_rate = 24000
        Path(engine.process(text='Bonjour', options={'top_p': 0.6})).unlink()
        self.assertEqual(0.6, engine._model.generate.call_args.kwargs['top_p'])

    def _ace_step_call(self, model_id, sampling=None):
        """`AceStepBackend.generate` with the engine stubbed: the `GenerationParams` it builds."""
        from types import SimpleNamespace

        from wama.common.backends import ace_step1_5_backend as ace
        engine = ace.AceStepBackend()
        built = {}

        def fake_load(model=None):
            engine._loaded, engine._loaded_model = True, model or 'ACE-Step/Ace-Step1.5'
            return True
        inference = SimpleNamespace(
            GenerationParams=lambda **kw: built.update(kw) or kw,
            GenerationConfig=lambda **kw: kw,
            generate_music=lambda *a, **kw: SimpleNamespace(success=True, audios=[
                {'tensor': SimpleNamespace(shape=(2, 10)), 'sample_rate': 48000}]))
        with mock.patch.object(engine, 'load', side_effect=fake_load), \
                mock.patch.object(engine, 'import_vendored', return_value=inference), \
                mock.patch.object(ace, '_save_wav'):
            engine.generate(model_id=model_id, prompt='calm piano', duration=30,
                            output_path='/tmp/x.wav', sampling=sampling)
        return built

    def test_ace_step_draws_with_its_variant_and_the_cards_settings(self):
        """2026-11-11 (Fabien : « mettre une garde pour cela ») — the backend corrected by the
        `task` role: each variant its own steps / shift / guidance, the card's temperature, seed
        and top_p read from the FLAT `sampling` the composer sends, the caption not rewritten."""
        sft = self._ace_step_call('ACE-Step/acestep-v15-sft',
                                  {'temperature': 0.3, 'seed': 7, 'top_p': 0.5})
        self.assertEqual((50, 1.0, 7.0), (sft['inference_steps'], sft['shift'], sft['guidance_scale']))
        self.assertEqual((0.3, 7, 0.5), (sft['lm_temperature'], sft['seed'], sft['lm_top_p']))
        self.assertFalse(sft['use_cot_caption'])

    def test_ace_step_without_a_model_id_draws_the_turbo_and_its_own_settings(self):
        """No `model_id`: the turbo is loaded, and its settings follow — never a `KeyError`."""
        turbo = self._ace_step_call(None)
        self.assertEqual((8, 3.0, 1.0), (turbo['inference_steps'], turbo['shift'], turbo['guidance_scale']))
        self.assertEqual((0.85, -1, 0.9), (turbo['lm_temperature'], turbo['seed'], turbo['lm_top_p']))

    def test_ace_step_rejects_a_model_it_does_not_serve(self):
        from wama.common.backends.ace_step1_5_backend import AceStepBackend
        with self.assertRaisesRegex(ValueError, 'modèle inconnu'):
            AceStepBackend().load('ACE-Step/not-a-variant')

    def test_yue_takes_the_cards_seed_or_its_fixed_one(self):
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        engine = YuE2Backend()
        self.assertEqual(77, engine._seed({'seed': 77}))
        self.assertEqual(YuE2Backend.SEED, engine._seed(None))


class TheCallSendsThemOnlyWhenSetTest(SimpleTestCase):

    def _ollama_options(self, **kwargs):
        reply = mock.Mock(status_code=200, json=lambda: {'message': {'content': 'ok'}})
        client = mock.MagicMock()
        client.__enter__.return_value.post.return_value = reply
        with mock.patch('httpx.Client', return_value=client), \
                mock.patch(MEASURE, side_effect=lambda name, call, keep_alive=None: call()):
            llm_utils.ollama_chat([{'role': 'user', 'content': 'x'}], model='gemma4:12b', **kwargs)
        return client.__enter__.return_value.post.call_args.kwargs['json']['options']

    def test_ollama_receives_them_when_set(self):
        sent = self._ollama_options(seed='7', top_p=0.8)
        self.assertEqual((7, 0.8), (sent['seed'], sent['top_p']))
        sent = self._ollama_options()
        self.assertNotIn('seed', sent)
        self.assertNotIn('top_p', sent)

    def _streamed(self, *chunks, status=200):
        """`ollama_chat(outcome=…)` over a daemon that answers these lines."""
        import json
        reply = mock.MagicMock(status_code=status, text='refused')
        reply.__enter__.return_value = reply
        reply.iter_lines.return_value = [json.dumps(c) for c in chunks]
        client = mock.MagicMock()
        client.__enter__.return_value.stream.return_value = reply
        outcome = {}
        with mock.patch('httpx.Client', return_value=client),                 mock.patch(MEASURE, side_effect=lambda name, call, keep_alive=None: call()):
            answer = llm_utils.llm_chat([{'role': 'user', 'content': 'x'}], model='m',
                                        provider='ollama', outcome=outcome)
        return answer, outcome

    def test_the_text_received_before_an_ollama_error_is_handed_over(self):
        """2026-12-04: without the stream, the daemon answers its error alone and the page that the
        model had read whole was lost."""
        said = {'message': {'content': 'read '}}, {'message': {'content': 'text'}}
        (text, error), outcome = self._streamed(*said, {'error': 'token repeat limit reached'})
        self.assertEqual((None, {'partial': 'read text'}), (text, outcome))
        self.assertIn('token repeat limit', error)
        self.assertEqual((('read text', None), {}),
                         self._streamed(*said, {'done': True, 'done_reason': 'stop'}))
        self.assertEqual((('read text', None), {'cut': True}),
                         self._streamed(*said, {'done': True, 'done_reason': 'length'}))
        self.assertIn('500', self._streamed(status=500)[0][1])
        # Closed without its last message: Ollama stopped on the way, an outage to relaunch, never an answer.
        from wama.common.utils.network_retry import transient_text_reason
        (text, error), outcome = self._streamed(*said)
        self.assertEqual((None, {'partial': 'read text'}), (text, outcome))
        self.assertTrue(transient_text_reason(error), error)

    def test_an_empty_ollama_answer_is_the_common_empty_answer(self):
        """Revérification 2026-12-21: Ollama said its own text, that neither the assistant's retry
        (`_llm_call`) nor `llm_gateway_check` read — a local model answering nothing ended in a 502."""
        empty = ({'message': {'content': ''}}, {'done': True, 'done_reason': 'length'})
        self.assertEqual((None, llm_utils.EMPTY_RESPONSE_ERROR), self._streamed(*empty)[0])
        reply = mock.Mock(status_code=200, json=lambda: {'message': {'content': '  '}})
        client = mock.MagicMock()
        client.__enter__.return_value.post.return_value = reply
        with mock.patch('httpx.Client', return_value=client), \
                mock.patch(MEASURE, side_effect=lambda name, call, keep_alive=None: call()):
            self.assertEqual((None, llm_utils.EMPTY_RESPONSE_ERROR),
                             llm_utils.ollama_chat([{'role': 'user', 'content': 'x'}], model='m'))

    def _cloud_kwargs(self, provider, compatible):
        reply = mock.Mock()
        reply.choices = [mock.Mock(message=mock.Mock(content='ok', tool_calls=None))]
        source = mock.Mock(no_reuse_request_body='', rate_limit_wait_s=None, api_key_env='K')
        with mock.patch.object(llm_utils, 'declared_llm_source', return_value=source), \
                mock.patch.object(llm_utils, 'openai_compatible_source',
                                  return_value=provider if compatible else ''), \
                mock.patch('wama.common.external_sources.api_key', return_value='key'), \
                mock.patch('wama.common.external_sources.base_url', return_value='http://x'), \
                mock.patch.object(llm_utils, '_record_served'), \
                mock.patch.object(llm_utils, '_completion', return_value=reply) as completion, \
                mock.patch.dict('sys.modules', {'litellm': mock.Mock()}):
            self.assertEqual(('ok', None), llm_utils.llm_chat(
                [{'role': 'user', 'content': 'x'}], model='m', provider=provider,
                temperature=0.2, seed=3, top_p=0.9))
        return completion.call_args.kwargs

    def test_an_openai_compatible_provider_receives_them_the_anthropic_api_does_not(self):
        sent = self._cloud_kwargs('albert', compatible=True)
        self.assertEqual((3, 0.9), (sent['seed'], sent['top_p']))
        native = self._cloud_kwargs('anthropic', compatible=False)
        self.assertNotIn('seed', native)
        self.assertNotIn('top_p', native)
        self.assertEqual(0.2, native['temperature'], 'the temperature still goes')

    def test_a_summary_relays_them(self):
        reply = '{"summary": "s", "key_points": [], "action_items": []}'
        with mock.patch.object(llm_utils, 'llm_chat', return_value=(reply, None)) as chat:
            llm_utils.generate_structured_summary('texte', model='m', provider='ollama',
                                                  temperature=None, seed=4, top_p=0.5)
        self.assertEqual((4, 0.5), (chat.call_args.kwargs['seed'], chat.call_args.kwargs['top_p']))

    def test_the_assistant_sends_the_users_seed_and_top_p(self):
        from wama.common.services import assistant_engine
        usage = {'input_tokens': 0, 'output_tokens': 0}
        with mock.patch.object(assistant_engine, '_ollama_stream',
                               return_value=('ok', usage)) as stream, \
                mock.patch(MEASURE, side_effect=lambda name, call, keep_alive=None: call()):
            assistant_engine._llm_call([], 'gemma4:e4b', 'ollama', seed=9, top_p=0.4)
            options = stream.call_args.args[1]['options']
            self.assertEqual((9, 0.4), (options['seed'], options['top_p']))
            assistant_engine._llm_call([], 'gemma4:e4b', 'ollama')
            self.assertNotIn('seed', stream.call_args.args[1]['options'])


class TheAppsCarryThemTest(SimpleTestCase):
    """Each app that sets a temperature sets its neighbours beside it, bound to the same model —
    the composer its seed alone (none of its engines reads a top_p)."""

    def _bound(self, schema, kind):
        return {p['name']: cap_bindings(p)[0]['field'] for p in schema if p.get('type') == kind}

    def test_every_app_binds_them_to_the_model_of_its_temperature(self):
        from wama.assistant.params import PARAMS_JSON as ASSISTANT
        from wama.avatarizer.params import PARAMS_JSON as AVATARIZER
        from wama.composer.params import PARAMS_JSON as COMPOSER
        from wama.describer.params import PARAMS_JSON as DESCRIBER
        from wama.reader.params import PARAMS_JSON as READER
        from wama.synthesizer.params import PARAMS_JSON as SYNTHESIZER
        expected = {
            'describer': (DESCRIBER, {'vision_seed': 'vision_model', 'llm_seed': 'llm_model'},
                          {'vision_top_p': 'vision_model', 'llm_top_p': 'llm_model'}),
            'reader': (READER, {'llm_seed': 'llm_model'}, {'llm_top_p': 'llm_model'}),
            'assistant': (ASSISTANT, {'seed': 'model'}, {'top_p': 'model'}),
            'synthesizer': (SYNTHESIZER, {'seed': 'tts_model'}, {'top_p': 'tts_model'}),
            'avatarizer': (AVATARIZER, {'tts_seed': 'tts_model'}, {'tts_top_p': 'tts_model'}),
            'composer': (COMPOSER, {'seed': 'model'}, {}),
        }
        for app, (schema, seeds, top_ps) in expected.items():
            with self.subTest(app=app):
                self.assertEqual(seeds, self._bound(schema, 'seed'))
                self.assertEqual(top_ps, self._bound(schema, 'top_p'))

    def test_the_imager_seed_is_the_common_one_in_both_domains(self):
        from wama.imager.params import IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON
        for schema in (IMAGE_PARAMS_JSON, VIDEO_PARAMS_JSON):
            p = next(p for p in schema if p['name'] == 'seed')
            self.assertEqual(('seed', 'model', 'qualite'),
                             (p['type'], cap_bindings(p)[0]['field'], p['group']))
        self.assertEqual({'seed': None}, coerce_schema_values(IMAGE_PARAMS_JSON, {'seed': ''}),
                         'empty: a fresh draw, without the view saying it')

    def test_the_routes_write_them(self):
        from wama.describer.views import SETTINGS_FIELDS as DESCRIBER
        from wama.reader.views import SETTINGS_FIELDS as READER
        self.assertTrue({'vision_seed', 'vision_top_p', 'llm_seed', 'llm_top_p'} <= set(DESCRIBER))
        self.assertTrue({'llm_seed', 'llm_top_p'} <= set(READER))

    def test_a_describer_image_is_seen_with_the_cards_seed(self):
        from wama.describer.backends import image_backend
        with mock.patch('wama.model_manager.services.vision_probe.describe_image_ollama',
                        return_value={'ok': True, 'description': 'une route'}) as seen:
            image_backend._describe_with_vision_model('ollama:gemma4:12b', 'x.png', 'p',
                                                       {'seed': 5, 'top_p': 0.7})
        self.assertEqual((5, 0.7), (seen.call_args.kwargs['seed'], seen.call_args.kwargs['top_p']))

    def test_the_generator_gives_them_a_nullable_column(self):
        from wama.common.manifests.codegen.models_gen import _champ_option
        self.assertEqual('seed = models.IntegerField(null=True, blank=True)',
                         _champ_option({'name': 'seed', 'type': 'seed'}))
        for kind in ('temperature', 'top_p'):
            self.assertEqual(f'{kind} = models.FloatField(null=True, blank=True)',
                             _champ_option({'name': kind, 'type': kind}))
        # A range left to the model keeps ITS number kind : whole steps, a guidance of 7.5.
        for step, column in ((1, 'Integer'), (0.5, 'Float')):
            self.assertEqual(f'n = models.{column}Field(null=True, blank=True)', _champ_option(
                {'name': 'n', 'type': 'model_range', 'min': 1, 'max': 20, 'step': step}))
        # …and no type whose empty is a choice is born as a text, or as a number that is never empty.
        for kind in EMPTY_IS_NONE_TYPES:
            with self.subTest(type=kind):
                self.assertRegex(_champ_option({'name': 'n', 'type': kind}),
                                 r'(Integer|Float)Field\(null=True, blank=True\)$')


class AnElementBornWithAnEmptySeedTest(TestCase):
    """At birth, a posted EMPTY seed beats a kept preference — the imager declared it by hand."""

    def test_an_empty_seed_is_a_fresh_draw_even_over_a_kept_one(self):
        from wama.common.utils.user_settings import new_element_settings, save_panel_settings
        from wama.imager.models import ImageGeneration
        from wama.imager.params import IMAGE_PARAMS_JSON
        user = get_user_model().objects.create_user('seed-birth', password='x')
        save_panel_settings(user, 'imager', IMAGE_PARAMS_JSON, {'seed': '7'})
        self.assertIsNone(new_element_settings(user, 'imager', IMAGE_PARAMS_JSON, ImageGeneration,
                                               post={'seed': ''}).get('seed'))
        # Counter-check: nothing posted, the kept seed plays.
        self.assertEqual(7, new_element_settings(user, 'imager', IMAGE_PARAMS_JSON,
                                                 ImageGeneration, post={}).get('seed'))


class ThePageServesThemTest(TestCase):
    """The deliverable is VISIBLE (`/reverif §2`): the page the panel is rendered from carries both
    settings, typed, bound to the voice engine — and the served script knows their types."""

    def test_the_synthesizer_page_carries_the_seed_and_the_top_p(self):
        from django.urls import reverse
        user = get_user_model().objects.create_superuser('sampling-page', 's@p.c', 'x')
        self.client.force_login(user)
        page = self.client.get(reverse('synthesizer:index'))
        self.assertEqual(200, page.status_code)
        html = page.content.decode()
        for kind in ('"type": "seed"', '"type": "top_p"', '"type": "temperature"'):
            self.assertIn(kind, html)
        self.assertIn('wama-params.js', html)
        served = (Path(settings.BASE_DIR) / 'staticfiles/common/js/wama-params.js').read_text(
            encoding='utf-8')
        self.assertIn("registerRenderer('seed'", served, 'the served copy, not only the source')
        self.assertIn("registerRenderer('top_p'", served)


HAS_V8 = importlib.util.find_spec('py_mini_racer') is not None
JS = Path(settings.BASE_DIR) / 'wama' / 'common' / 'static' / 'common' / 'js'
DOM = """
var window = {};
var CSS = {escape: function (s) { return s; }};
var document = {readyState: 'complete', querySelectorAll: function () { return []; },
                querySelector: function () { return null; }, getElementById: function () { return null; },
                addEventListener: function (type, f) { (heard[type] = heard[type] || []).push(f); }};
var heard = {};
function Event(type) { this.type = type; }
function CustomEvent(type) { this.type = type; }
"""


@skipUnless(HAS_V8, 'py_mini_racer absent de ce venv')
class TheWidgetsJsTest(SimpleTestCase):

    def setUp(self):
        from py_mini_racer import MiniRacer
        self.v8 = MiniRacer()
        self.v8.eval(DOM)
        self.v8.eval((JS / 'wama-params.js').read_text(encoding='utf-8'))

    def _run(self, body):
        return self.v8.eval('(function () {' + body + '})()')

    def _render(self, schema):
        return self._run(
            "var host = {innerHTML: '', querySelectorAll: function () { return []; },"
            "            querySelector: function () { return null; }, addEventListener: function () {}};"
            f"window.WamaParams.render(host, {json.dumps(schema)}, {{context: 'item'}});"
            "return host.innerHTML;")

    def test_the_seed_field_says_random_and_offers_a_draw_to_keep(self):
        out = self._render([{'name': 'seed', 'type': 'seed', 'label': 'Graine', 'help': 'h'}])
        self.assertIn('id="wp-item-seed" name="seed" value="" placeholder="Aléatoire"', out)
        self.assertIn('wama-seed-draw', out)
        self.assertNotIn('<small class="text-muted d-block">h', out, 'the help is a tooltip')

    def test_a_choice_made_by_a_button_is_saved_by_the_panel(self):
        """2026-12-26 : the panel saves what the browser trusts and `wama:user-edit`. The seed drawn by the 🎲
        was shown and never reached the card ; a file or a voice picked in the library neither."""
        self.v8.eval("""
            var told = [], field = {max: '10', value: '', dispatchEvent: function (e) { told.push(e.type); }};
            document.getElementById = function (id) { return id === 'f' ? field : null; };
            var MediaPicker = window.MediaPicker = {open: function (o) { o.onPick({path: 'a/b.wav'}); }};
            function click(selector) {
              var button = {parentNode: {querySelector: function () { return field; }}, querySelector: function () { return null; },
                getAttribute: function () { return 'f'; }};
              told = [];
              heard.click.forEach(function (f) { f({target: {closest: function (s) { return s === selector ? button : null; }}}); });
              return JSON.stringify([told, field.value !== '']);
            }""")
        for selector in ('.wama-seed-draw', '[data-media-pick]'):
            with self.subTest(selector=selector):
                self.assertEqual([['change', 'wama:user-edit'], True],
                                 json.loads(self.v8.eval(f"field.value = ''; click({json.dumps(selector)})")))

    def test_the_top_p_field_says_the_publishers_value_when_known(self):
        out = self._render([{'name': 'top_p', 'type': 'top_p', 'label': 'Top P'}])
        self.assertIn('name="top_p" value="" placeholder="Celui du modèle"', out)
        self.assertEqual('Celui du modèle : 0,95',
                         self._run("return window.WamaParams.topPPlaceholder({recommended_top_p: 0.95});"),
                         'two decimals: the common formatter rounds to one by default (0,95 → 1)')
        self.assertEqual('Celui du modèle', self._run("return window.WamaParams.topPPlaceholder(null);"))

    def test_the_temperature_line_mentions_a_seed_where_the_model_reads_one(self):
        hint = lambda caps: self._run(  # noqa: E731
            f"return window.WamaParams.temperatureHint({json.dumps(caps)}, '0.7', false, false);")
        self.assertIn('graine', hint({'params': ['temperature', 'seed']}))
        self.assertNotIn('graine', hint({'params': ['temperature']}), 'not under a model without one')
