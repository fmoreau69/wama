"""
Fournisseurs compatibles OpenAI dans `llm_chat` — Albert API (DINUM), branchée le 2026-09-15.

⚠ POURQUOI CES GARDES : aucun de ces défauts ne se voit en local. Ils ne se révèlent qu'au
moment où quelqu'un choisit Albert, et alors ils se manifestent comme une erreur DISTANTE
(« modèle inconnu », 401) qui accuse le fournisseur au lieu du code :

  1. **le préfixe `openai/` doit être TOUJOURS posé.** Les identifiants d'Albert portent eux-mêmes
     un « / » (`mistralai/Mistral-Small-…`) ; la règle générale `'/' in model` les prendrait
     pour un préfixe de fournisseur LiteLLM ;
  2. **l'adresse et la clé viennent du registre `external_sources`**, jamais de
     `OPENAI_API_BASE` : global au processus, il détournerait aussi les appels à OpenAI ;
  3. **sans clé, l'appel ne part pas** — et le message nomme la variable à poser.

`litellm` est remplacé par un module factice : on mesure ce qui PART, pas le réseau.
"""
import os
import sys
import types
from unittest.mock import MagicMock, patch

from django.test import SimpleTestCase, override_settings

from .. import external_sources
from ..utils import llm_utils

MESSAGES = [{'role': 'user', 'content': 'bonjour'}]


def _fake_litellm(text='OK'):
    response = MagicMock()
    response.choices = [MagicMock(message=MagicMock(content=text))]
    module = types.ModuleType('litellm')
    module.completion = MagicMock(return_value=response)
    return module


class AlbertRoutageTest(SimpleTestCase):

    def _call(self, env=None, **kwargs):
        """Appelle `llm_chat` avec un `litellm` factice ; rend (résultat, module factice)."""
        fake = _fake_litellm()
        with patch.dict(sys.modules, {'litellm': fake}), patch.dict(os.environ):
            os.environ.pop('ALBERT_API_KEY', None)
            os.environ.pop('ALBERT_API_BASE', None)
            os.environ.update(env or {})
            result = llm_utils.llm_chat(MESSAGES, **kwargs)
        return result, fake

    def test_un_identifiant_a_slash_part_en_openai_avec_l_adresse_et_la_cle_du_registre(self):
        (text, err), fake = self._call(
            env={'ALBERT_API_KEY': 'sk-test'}, provider='albert',
            model='mistralai/Mistral-Small-3.2-24B-Instruct-2506')
        self.assertEqual(('OK', None), (text, err))
        sent = fake.completion.call_args.kwargs
        self.assertEqual('openai/mistralai/Mistral-Small-3.2-24B-Instruct-2506', sent['model'],
                         "sans le préfixe forcé, LiteLLM lirait « mistralai » comme fournisseur")
        self.assertEqual(external_sources.base_url('albert'), sent['api_base'])
        self.assertEqual('sk-test', sent['api_key'])

    def test_sans_cle_l_appel_ne_part_pas_et_nomme_la_variable(self):
        (text, err), fake = self._call(provider='albert', model='x')
        self.assertIsNone(text)
        self.assertIn('ALBERT_API_KEY', err)
        self.assertFalse(fake.completion.called, "un appel sans clé partirait en 401 distant")

    def test_l_adresse_se_surcharge_par_l_environnement(self):
        (_, _), fake = self._call(
            env={'ALBERT_API_KEY': 'k', 'ALBERT_API_BASE': 'https://albert.exemple/v1/'},
            provider='albert', model='x')
        self.assertEqual('https://albert.exemple/v1', fake.completion.call_args.kwargs['api_base'])

    def test_aucune_variable_OPENAI_n_est_posee_dans_l_environnement(self):
        self._call(env={'ALBERT_API_KEY': 'k'}, provider='albert', model='x')
        self.assertNotIn('OPENAI_API_BASE', os.environ)

    @override_settings(ALBERT_MODEL='openai/gpt-oss-120b-test')
    def test_le_modele_par_defaut_vient_du_reglage(self):
        (_, _), fake = self._call(env={'ALBERT_API_KEY': 'k'}, provider='albert')
        self.assertEqual('openai/openai/gpt-oss-120b-test', fake.completion.call_args.kwargs['model'])

    @override_settings(ALBERT_MODEL='')
    def test_without_setting_the_default_model_comes_from_the_registry(self):
        # 2026-10-07 (chantier 5 de WAMA_HARNESS.md) : un fournisseur DÉCLARÉ porte son modèle
        # par défaut au registre ; la table ne garde que les fournisseurs sans source.
        self.assertEqual(external_sources.get('albert').default_model,
                         llm_utils.default_cloud_model('albert'))

    def test_an_image_of_a_message_reaches_the_provider_in_its_own_form(self):
        """2026-12-05: WAMA writes Ollama's form (`images`, raw base64) and LiteLLM does not translate
        it — an image sent to Albert left without error and never arrived."""
        page = {'role': 'user', 'content': 'Lis la page.', 'images': ['iVBORw0KGgo=', '/9j/4AAQ']}
        fake = _fake_litellm()
        with patch.dict(sys.modules, {'litellm': fake}), patch.dict(os.environ, {'ALBERT_API_KEY': 'k'}):
            llm_utils.llm_chat([page], provider='albert', model='x')
        sent = fake.completion.call_args.kwargs['messages'][0]
        self.assertNotIn('images', sent)
        self.assertEqual([{'type': 'text', 'text': 'Lis la page.'},
                          {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,iVBORw0KGgo='}},
                          {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,/9j/4AAQ'}}],
                         sent['content'])
        self.assertEqual('Lis la page.', page['content'], "the caller's message is not rewritten")
        self.assertEqual([{'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,/9j/'}}],
                         llm_utils.with_image_parts([{'role': 'user', 'content': '',
                                                      'images': ['/9j/']}])[0]['content'],
                         'an empty prompt (LightOnOCR asks for none) sends the image alone')
        self.assertEqual(MESSAGES, llm_utils.with_image_parts(MESSAGES), 'no image, nothing changes')

    def test_the_pictures_of_a_call_fit_what_the_provider_accepts(self):
        """2026-12-25: three views of a Blender scene in one turn, and ILaaS answered « 413 Request Entity
        Too Large » — over its measured weight the pictures are rewritten, then the oldest leave, said."""
        import base64
        import io
        import json

        from PIL import Image
        noise = Image.effect_noise((700, 700), 60).convert('RGB')
        buffer = io.BytesIO()
        noise.save(buffer, format='PNG')
        view = base64.b64encode(buffer.getvalue()).decode()
        turn = [{'role': 'user', 'content': f'vue {i}', 'images': [view]} for i in range(3)]

        def sent(limit, beside=None):
            return llm_utils.with_image_parts(turn, max_bytes=limit, beside=beside)

        def shown(messages):
            return [sum(p['type'] == 'image_url' for p in m['content']) if isinstance(m['content'], list)
                    else 0 for m in messages]
        self.assertEqual(llm_utils.with_image_parts(turn), sent(10 ** 9), 'under the limit, nothing changes')
        light = sent(len(view) * 2)
        self.assertEqual([1, 1, 1], shown(light), 'rewritten pictures are enough: none is lost')
        self.assertLessEqual(len(json.dumps(light)), len(view) * 2)
        jpeg = len(light[0]['content'][1]['image_url']['url'])
        tight = sent(int(jpeg * 1.5))
        self.assertEqual([0, 0, 1], shown(tight), 'the oldest leave first, the last one stays')
        self.assertIn('no longer attached', json.dumps(tight[0]))
        self.assertNotIn('no longer attached', json.dumps(tight[2]))
        self.assertEqual([0, 0, 1], shown(sent(jpeg * 4, beside=['x' * jpeg * 3])), 'the tools weigh too')
        self.assertEqual([view], turn[0]['images'], "the caller's messages are not rewritten")
        # The call reads the limit where it is declared.
        fake = _fake_litellm()
        source = external_sources.get('ilaas')
        self.assertGreater(source.max_request_bytes, 0)
        with patch.dict(sys.modules, {'litellm': fake}), patch.dict(os.environ, {'ILAAS_API_KEY': 'k'}), \
                patch.object(llm_utils, '_pictures_within', side_effect=lambda m, limit, beside: m) as fitted:
            llm_utils.llm_chat(turn, provider='ilaas', model='x', tools=[{'t': 1}])
        self.assertEqual((source.max_request_bytes, [{'t': 1}]), fitted.call_args.args[1:])

    def test_a_refused_request_tells_its_caller_which_kind(self):
        class ContextWindowExceededError(Exception):
            status_code = 400

        class Refused(Exception):
            def __init__(self, status):
                super().__init__('')
                self.status_code = status
        for exc, noted in ((ContextWindowExceededError(), {'too_long': True}), (Refused(400), {'bad_request': True}),
                           (Refused(500), {})):
            with self.subTest(exc=type(exc).__name__, noted=noted):
                outcome = {}
                llm_utils._note_too_long(outcome, exc)
                self.assertEqual(noted, outcome)
        llm_utils._note_too_long(None, Refused(400))

    def test_num_predict_None_ne_plafonne_pas_et_la_temperature_est_transmise(self):
        (_, _), fake = self._call(env={'ALBERT_API_KEY': 'k'}, provider='albert', model='x',
                                  num_predict=None, temperature=0.2)
        sent = fake.completion.call_args.kwargs
        self.assertNotIn('max_tokens', sent)
        self.assertEqual(0.2, sent['temperature'])


class AutresFournisseursInchangesTest(SimpleTestCase):
    """Contre-épreuve : la branche OpenAI-compatible ne doit rien changer aux autres."""

    def test_anthropic_garde_son_prefixe_et_ne_recoit_ni_adresse_ni_cle(self):
        fake = _fake_litellm()
        with patch.dict(sys.modules, {'litellm': fake}), patch.dict(os.environ), \
                patch.object(external_sources, 'stored_instance_key', return_value=''):
            os.environ.pop('ANTHROPIC_API_KEY', None)
            llm_utils.llm_chat(MESSAGES, provider='anthropic', model='claude-x')
        sent = fake.completion.call_args.kwargs
        self.assertEqual('anthropic/claude-x', sent['model'])
        self.assertNotIn('api_base', sent)
        self.assertNotIn('api_key', sent)
        self.assertEqual(2048, sent['max_tokens'], "le plafond par défaut d'avant est conservé")
        self.assertNotIn('temperature', sent)


class OpenAICompatibleProvidersAreDerivedTest(SimpleTestCase):
    """2026-10-07 (chantier 5 of WAMA_HARNESS.md, ILaaS): an `llm` source of protocol `openai`
    is routed with its own address and key WITHOUT any table to complete — the hand-written
    `OPENAI_COMPATIBLE_PROVIDERS` made a declared provider missing from it go to OpenAI."""

    def test_every_declared_openai_source_is_routed_and_no_other(self):
        for source in external_sources.SOURCES:
            expected = source.key if (source.kind == 'llm' and source.protocol == 'openai') else ''
            self.assertEqual(expected, llm_utils.openai_compatible_source(source.key), source.key)
        self.assertEqual('', llm_utils.openai_compatible_source('openai'))

    def test_ilaas_leaves_with_its_address_and_its_instance_key(self):
        fake = _fake_litellm()
        with patch.dict(sys.modules, {'litellm': fake}), \
                patch.dict(os.environ, {'ILAAS_API_KEY': 'ilaas-key'}), \
                patch.object(external_sources, 'stored_instance_key', return_value=''):
            text, err = llm_utils.llm_chat(MESSAGES, provider='ilaas')
        self.assertEqual(('OK', None), (text, err))
        sent = fake.completion.call_args.kwargs
        self.assertEqual('openai/' + external_sources.get('ilaas').default_model, sent['model'])
        self.assertEqual(external_sources.base_url('ilaas'), sent['api_base'])
        self.assertEqual('ilaas-key', sent['api_key'])

    def test_a_catalogue_key_of_every_llm_source_routes_to_that_provider_not_local(self):
        from ..services.assistant_engine import SOURCE_PROVIDERS
        for source in external_sources.SOURCES:
            if source.kind == 'llm':
                self.assertNotEqual('wama-dev-ai', SOURCE_PROVIDERS.get(source.key, 'wama-dev-ai'),
                                    f"un modèle `{source.key}:*` partirait sur le moteur LOCAL")


class ProvidersMustBeDeclaredTest(SimpleTestCase):
    """2026-10-11 (chantier 5 of WAMA_HARNESS.md): a remote provider EXISTS if it is in the
    registry, full stop. The six names `llm_chat` used to accept without a source (`openai`,
    `mistral`…) had no « 100 % local » guard, no personal key and no key on the Sources page."""

    def _call(self, provider, env=None, stored='', **kwargs):
        fake = _fake_litellm()
        with patch.dict(sys.modules, {'litellm': fake}), patch.dict(os.environ, env or {}), \
                patch.object(external_sources, 'stored_instance_key', return_value=stored):
            result = llm_utils.llm_chat(MESSAGES, provider=provider, **kwargs)
        return result, fake

    def test_a_provider_without_a_source_is_refused_before_any_call(self):
        for name in ('openai', 'mistral', 'groq', 'gemini', 'grok', 'xai', 'deepseek'):
            (text, err), fake = self._call(name, env={'OPENAI_API_KEY': 'k'}, model='m')
            self.assertIsNone(text, name)
            self.assertIn('non déclaré', err)
            self.assertFalse(fake.completion.called, name)

    def test_every_declared_provider_but_the_subscription_is_accepted(self):
        for source in external_sources.SOURCES:
            if source.kind != 'llm':
                continue
            expected = source.protocol != 'claude_cli'
            self.assertEqual(expected, llm_utils.declared_llm_source(source.key) is not None,
                             source.key)

    def test_the_gateway_check_offers_the_declared_providers_and_no_other(self):
        from wama.model_manager.management.commands.llm_gateway_check import _cloud_providers
        self.assertEqual([s.key for s in external_sources.SOURCES
                          if llm_utils.declared_llm_source(s.key)], _cloud_providers())
        self.assertNotIn('openai', _cloud_providers())

    def test_no_model_and_none_declared_is_refused_instead_of_sending_a_bare_prefix(self):
        with patch.object(llm_utils, 'default_cloud_model', return_value=''):
            (text, err), fake = self._call('albert', env={'ALBERT_API_KEY': 'k'})
        self.assertIsNone(text)
        self.assertFalse(fake.completion.called, "LiteLLM would have received `openai/` alone")

    def test_the_instance_key_set_on_the_sources_page_serves_every_declared_protocol(self):
        # Until 2026-10-11 only the OpenAI-compatible branch read it: the Anthropic API
        # ignored a key set on the page.
        (_, _), fake = self._call('anthropic', stored='page-key', model='claude-x')
        self.assertEqual('page-key', fake.completion.call_args.kwargs['api_key'])


class InputSizeProbeTest(SimpleTestCase):
    """`llm_gateway_check --input-sizes` (2026-11-10): the backend role's ~90 000-character request
    got no answer from Albert seven times while short calls passed — a size limit or an outage? The
    same one-word question behind growing material separates reading from writing."""

    def test_each_request_has_exactly_the_asked_size_and_ends_with_the_question(self):
        from wama.model_manager.management.commands.llm_gateway_check import (
            SIZE_PROBE_QUESTION, sized_request)
        for size in (100, 15000, 90000):
            with self.subTest(size=size):
                request = sized_request(size)
                self.assertEqual(size, len(request))
                self.assertTrue(request.endswith(SIZE_PROBE_QUESTION))

    def test_sizes_are_read_sorted_and_a_wrong_list_is_refused(self):
        from django.core.management.base import CommandError

        from wama.model_manager.management.commands.llm_gateway_check import parse_sizes
        self.assertEqual([15000, 90000], parse_sizes('90000, 15000,15000'))
        for wrong in ('', 'ninety', '0,100'):
            with self.subTest(wrong=wrong), self.assertRaises(CommandError):
                parse_sizes(wrong)

    def test_the_verdict_tells_a_limit_from_an_outage(self):
        from wama.model_manager.management.commands.llm_gateway_check import input_verdict
        limit = input_verdict([(15000, True), (30000, True), (60000, False), (90000, False)])
        self.assertIn("Acceptée jusqu'à 30000", limit)
        self.assertIn("capabilities['context_length']", limit, 'the fact has a home: the window')
        self.assertIn('instable', input_verdict([(15000, True), (30000, False), (60000, True)]))
        self.assertIn('Aucune acceptée', input_verdict([(15000, False)]))
        self.assertIn('Toutes acceptées', input_verdict([(15000, True), (90000, True)]))


class DeclaredRateLimitWaitTest(SimpleTestCase):
    """2026-10-11 (chantier 5 ③): the wait after a 429 WITHOUT `Retry-After` is the one the
    source MEASURED (`rate_limit_wait_s`, Albert: a whole window), otherwise the common one."""

    class RateLimitError(Exception):
        status_code = 429

    def _wait(self, provider, env):
        outcomes = iter([self.RateLimitError(), 'OK'])

        def completion(**kwargs):
            outcome = next(outcomes)
            if isinstance(outcome, Exception):
                raise outcome
            return MagicMock(choices=[MagicMock(message=MagicMock(content=outcome))])
        with patch.dict(sys.modules, {'litellm': MagicMock(completion=completion)}), \
                patch.dict(os.environ, env), patch('time.sleep') as sleep, \
                patch.object(llm_utils, 'RATE_LIMIT_WAIT_S', 5.0), \
                patch.object(external_sources, 'stored_instance_key', return_value=''):
            self.assertEqual(('OK', None), llm_utils.llm_chat(MESSAGES, provider=provider,
                                                              model='m'))
        return sleep.call_args.args[0]

    def test_albert_waits_its_measured_window_and_another_provider_the_common_wait(self):
        self.assertEqual(external_sources.get('albert').rate_limit_wait_s,
                         self._wait('albert', {'ALBERT_API_KEY': 'k'}))
        self.assertEqual(5.0, self._wait('anthropic', {'ANTHROPIC_API_KEY': 'k'}))


class DeclaredRequestBodyTest(SimpleTestCase):
    """2026-10-10 (Fabien's decision): OpenRouter routes a request only to providers that
    neither keep nor train on the data — a rule DECLARED by the source (`no_reuse_request_body`).
    2026-10-12: the rule follows the user's hosting ceiling — not sent once they accept reuse."""

    def _sent(self, provider, env, **kwargs):
        fake = _fake_litellm()
        with patch.dict(sys.modules, {'litellm': fake}), patch.dict(os.environ, env), \
                patch.object(external_sources, 'stored_instance_key', return_value=''):
            text, err = llm_utils.llm_chat(MESSAGES, provider=provider, **kwargs)
        self.assertEqual(('OK', None), (text, err))
        return fake.completion.call_args.kwargs

    def test_openrouter_requests_deny_data_collection_by_default(self):
        sent = self._sent('openrouter', {'OPENROUTER_API_KEY': 'or-key'})
        self.assertEqual({'provider': {'data_collection': 'deny'}}, sent['extra_body'])
        self.assertEqual('openai/openrouter/auto', sent['model'])

    def test_accepted_data_reuse_sends_no_rule(self):
        sent = self._sent('openrouter', {'OPENROUTER_API_KEY': 'or-key'}, data_reuse_ok=True)
        self.assertNotIn('extra_body', sent)

    def test_a_source_without_a_rule_sends_nothing_more(self):
        # Counter-check: Albert's requests are unchanged.
        self.assertNotIn('extra_body', self._sent('albert', {'ALBERT_API_KEY': 'k'}))

    def test_chat_with_source_reads_the_users_ceiling(self):
        """The wiring: a signed-in user's ceiling decides; no user (instance key) stays strict."""
        user = MagicMock(is_authenticated=True)
        for accepted in (True, False):
            with patch('wama.model_manager.services.cloud_models.cloud_access', return_value='k'), \
                    patch('wama.model_manager.services.cloud_models.data_reuse_accepted',
                          return_value=accepted), \
                    patch.object(llm_utils, 'llm_chat', return_value=('OK', None)) as chat:
                llm_utils.chat_with_source('openrouter', 'm', MESSAGES, user=user)
            self.assertIs(accepted, chat.call_args.kwargs['data_reuse_ok'])
        with patch.object(llm_utils, 'llm_chat', return_value=('OK', None)) as chat:
            llm_utils.chat_with_source('openrouter', 'm', MESSAGES)
        self.assertIs(False, chat.call_args.kwargs['data_reuse_ok'])


class ReasoningEffortOffTest(SimpleTestCase):
    """2026-11-02 (Fabien's decision): `think=False` — a JSON output whose budget the reasoning
    used to empty — reaches a REMOTE reasoning model as the effort that cuts its reasoning most,
    MEASURED per model on its source (`lowest_reasoning_effort`). It used to be « Ollama only »:
    ILaaS qwen3.8 reasoned at its default (« xhigh ») on every JSON task."""

    def _sent(self, provider, env, **kwargs):
        fake = _fake_litellm()
        with patch.dict(sys.modules, {'litellm': fake}), patch.dict(os.environ, env), \
                patch.object(external_sources, 'stored_instance_key', return_value=''):
            text, err = llm_utils.llm_chat(MESSAGES, provider=provider, **kwargs)
        self.assertEqual(('OK', None), (text, err))
        return fake.completion.call_args.kwargs

    def test_an_explicit_false_sends_the_measured_effort_of_the_model(self):
        sent = self._sent('ilaas', {'ILAAS_API_KEY': 'k'}, model='qwen-3.8-27b', think=False)
        self.assertEqual({'reasoning_effort': 'none'}, sent.get('extra_body'))
        # Albert's default model is written in its LiteLLM form (`openai/gpt-oss-120b`).
        sent = self._sent('albert', {'ALBERT_API_KEY': 'k'}, think=False)
        self.assertEqual({'reasoning_effort': 'low'}, sent.get('extra_body'))

    def test_counter_proof_nothing_is_sent_unless_asked_or_measured(self):
        """A model's own reasoning is kept unless `False` is explicit; and an unmeasured model
        gets nothing — an effort sent to gemma-4-31b made it reason."""
        for kwargs in ({'model': 'qwen-3.8-27b'}, {'model': 'qwen-3.8-27b', 'think': None},
                       {'model': 'gemma-4-31b', 'think': False}):
            with self.subTest(**kwargs):
                self.assertNotIn('extra_body', self._sent('ilaas', {'ILAAS_API_KEY': 'k'},
                                                          **kwargs))

    def test_the_effort_joins_a_declared_request_body(self):
        with patch.object(external_sources.ExternalSource, 'reasoning_effort_off',
                          return_value='low'):
            sent = self._sent('openrouter', {'OPENROUTER_API_KEY': 'k'}, think=False)
        self.assertEqual({'provider': {'data_collection': 'deny'}, 'reasoning_effort': 'low'},
                         sent.get('extra_body'))

    def test_callers_that_say_nothing_keep_the_reasoning_they_had(self):
        """`chat_with_source` (the assistant) and `chat_with_catalog_model` (app glue) used to
        default to False, harmless while it acted on Ollama only: None now, so only a caller
        that ASKS cuts a remote model's reasoning — and Ollama keeps `think: false` as before."""
        with patch.object(llm_utils, 'llm_chat', return_value=('OK', None)) as chat:
            llm_utils.chat_with_source('ilaas', 'qwen-3.8-27b', MESSAGES)
            self.assertIsNone(chat.call_args.kwargs['think'])
            llm_utils.chat_with_catalog_model('ilaas:qwen-3.8-27b', MESSAGES)
            self.assertIsNone(chat.call_args.kwargs['think'])
            llm_utils.chat_with_catalog_model('ollama:qwen3.8:latest', MESSAGES)
            self.assertIs(False, chat.call_args.kwargs['think'])

    def test_the_fiche_of_a_measured_model_says_it_reasons(self):
        """The same declaration writes the `thinking` capability: ILaaS's listing says nothing
        of it (`id`, `object`, `owned_by`)."""
        from wama.model_manager.services.cloud_models import model_info_for
        caps = model_info_for('ilaas', {'id': 'qwen-3.8-27b', 'type': 'text-generation'}).capabilities
        self.assertIs(True, caps.get('thinking'))
        caps = model_info_for('ilaas', {'id': 'gemma-4-31b', 'type': 'text-generation'}).capabilities
        self.assertNotIn('thinking', caps)


class ProviderSaturationNoteTest(SimpleTestCase):
    """2026-10-13 (ROADMAP §8d step 2): a call refused because the PROVIDER is saturated NOTES it
    — the automatic draw then leaves it out while the note lasts — and a caller that has another
    provider at hand can skip the minute's wait. A fault of the request notes nothing."""

    class RateLimitError(Exception):
        status_code = 429

        def __init__(self):
            super().__init__('limit')
            self.response = MagicMock(headers={'retry-after': '7'})

    class ServiceUnavailableError(Exception):
        status_code = 503

    def setUp(self):
        from django.core.cache import cache
        cache.clear()

    def tearDown(self):
        from django.core.cache import cache
        cache.clear()

    def _fail(self, error, **kwargs):
        def completion(**_kwargs):
            raise error
        with patch.dict(sys.modules, {'litellm': MagicMock(completion=completion)}), \
                patch('time.sleep') as sleep:
            result = llm_utils.llm_chat(MESSAGES, provider='albert', model='m', api_key='k',
                                        **kwargs)
        return result, sleep

    def _noted(self, scope, model=False):
        from wama.common.services.source_quota import saturated_models, saturated_sources
        return (saturated_sources({'albert': scope}).get('albert', '')
                or (saturated_models(['albert:m'], {'albert': scope}).get('albert:m', '') if model else ''))

    def test_a_rate_limit_without_waiting_fails_at_once_and_notes_the_key(self):
        (text, _error), sleep = self._fail(self.RateLimitError(), rate_limit_wait=False,
                                           saturation_scope='user:7')
        self.assertIsNone(text)
        sleep.assert_not_called()
        self.assertEqual(llm_utils.RATE_LIMITED, self._noted('user:7', model=True))
        self.assertEqual('', self._noted('user:7'), 'the other models of the source stay open (2026-12-25)')
        # The limit belongs to THAT key: another key is not concerned.
        self.assertEqual('', self._noted('instance', model=True))

    def test_a_served_call_is_counted_for_the_key_that_made_it(self):
        """2026-10-14 (ROADMAP §8d step 3): the scope is computed on success too — it is the one
        the call is COUNTED for (`source_quota`), so the draw can stop before the refusal."""
        from wama.common.services import source_quota
        scope = MagicMock(return_value='user:8')
        with patch.dict(sys.modules, {'litellm': _fake_litellm()}):
            llm_utils.llm_chat(MESSAGES, provider='albert', model='m', api_key='k',
                               saturation_scope=scope)
        self.assertEqual(1, source_quota.used('albert', 'user:8', 'm:m', source_quota.REQUESTS,
                                              source_quota.MINUTE))
        self.assertEqual(0, source_quota.used('albert', 'instance', 'm:m', source_quota.REQUESTS,
                                              source_quota.MINUTE))
        self._fail(self.RateLimitError(), rate_limit_wait=False, saturation_scope=scope)
        self.assertEqual(llm_utils.RATE_LIMITED, self._noted('user:8', model=True))

    def test_a_rate_limit_teaches_the_ceiling_of_that_key_for_that_model(self):
        """The refusal turns what was served into the ceiling: once the note is gone, the count
        alone keeps the model out of the draw before the next refusal."""
        from wama.common.services import source_quota
        with patch.dict(sys.modules, {'litellm': _fake_litellm()}):
            for _ in range(3):
                llm_utils.llm_chat(MESSAGES, provider='albert', model='m', api_key='k',
                                   saturation_scope='user:5')
        self.assertEqual('', source_quota.exhausted('albert', 'user:5', 'm'))
        self._fail(self.RateLimitError(), rate_limit_wait=False, saturation_scope='user:5')
        self.assertEqual(source_quota.QUOTA_REACHED, source_quota.exhausted('albert', 'user:5', 'm'))
        # Counter-test: another model of the same key is not concerned.
        self.assertEqual('', source_quota.exhausted('albert', 'user:5', 'other'))

    def _stream(self, *answers):
        """`llm_chat` streaming, each call of LiteLLM giving the next of `answers`."""
        answers, told = list(answers), []

        def completion(**kwargs):
            self.asked.append(kwargs)
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        self.asked = []
        with patch.dict(sys.modules, {'litellm': MagicMock(completion=completion)}):
            result = llm_utils.llm_chat(MESSAGES, provider='ilaas', model='m', api_key='k',
                                        on_delta=told.append)
        return result, told, answers

    def test_a_stream_closed_without_a_word_nor_an_end_is_asked_again_without_streaming(self):
        """2026-12-25, threads 79 and 52: ILaaS refuses a conversation too long by an HTTP 200 whose body
        is the error; the stream read nothing, and WAMA said « le modèle n'a rédigé aucune réponse »."""
        too_long = type('BadRequestError', (Exception,), {'status_code': 400})(
            "This model's maximum context length is 131072 tokens")
        (text, error), _, _ = self._stream(iter(()), too_long)
        self.assertIsNone(text)
        self.assertIn('maximum context length', error)
        served = MagicMock(choices=[MagicMock(message=MagicMock(content='Bonjour', tool_calls=None),
                                              finish_reason='stop')])
        (text, _), told, _ = self._stream(iter(()), served)
        self.assertEqual(('Bonjour', ['Bonjour']), (text, told))
        # Counter-test: a stream that ENDS empty is the model's answer, not asked again.
        ended = MagicMock(choices=[MagicMock(delta=MagicMock(content='', tool_calls=None),
                                             finish_reason='stop')])
        (_, error), _, left = self._stream(iter((ended,)), served)
        self.assertEqual((llm_utils.EMPTY_RESPONSE_ERROR, 1), (error, len(left)))

    def test_the_tokens_of_a_streamed_exchange_are_counted(self):
        """2026-12-26: a stream only tells its tokens when asked, in a last chunk without choices — the
        exchanges of the assistant weighed nothing on the token ceiling Albert announces."""
        said = MagicMock(usage=None, choices=[MagicMock(delta=MagicMock(content='Oui', tool_calls=None),
                                                        finish_reason='stop')])
        with patch('wama.common.services.source_quota.record') as record:
            (text, _), _, _ = self._stream(iter((said, MagicMock(choices=[], usage=MagicMock(total_tokens=321)))))
        self.assertEqual({'include_usage': True}, self.asked[0]['stream_options'])
        self.assertEqual(('Oui', 321), (text, record.call_args.kwargs['tokens']))

    def test_an_outage_is_noted_for_every_key_on_the_model_that_failed(self):
        """2026-12-19 (Fabien: « essayer jusqu'à retrouver un modèle qui tourne »): a provider that
        ANSWERS with a server error has that model down, not the others — the note is the model's,
        for every key. Until then the whole provider left the draw: at ILaaS one stopped model
        took the four that were running with it."""
        from wama.common.services.source_quota import saturated_models
        self._fail(self.ServiceUnavailableError('down'))
        self.assertEqual({'albert:m': llm_utils.UNAVAILABLE},
                         saturated_models(['albert:m', 'albert:other'], {'albert': 'user:9'}))
        self.assertEqual('', self._noted('user:9'), 'the provider itself stays in the draw')

    def test_a_provider_that_does_not_answer_is_noted_whole(self):
        """Counter-case: a connection refused says nothing of one model — the provider is out, for
        every key and every model."""
        unreachable = type('APIConnectionError', (Exception,), {})('refused')
        self._fail(unreachable)
        self.assertEqual(llm_utils.UNAVAILABLE, self._noted('user:9'))

    def test_a_fault_of_the_request_notes_nothing(self):
        """Counter-check: a refused key or an unknown model is not fixed by another provider."""
        for error in (ValueError('clé refusée'), type('AuthenticationError', (Exception,),
                                                      {'status_code': 401})('401')):
            with self.subTest(error=type(error).__name__):
                self._fail(error)
                self.assertEqual('', self._noted('instance'))

    def test_an_unknown_model_has_the_keys_of_that_provider_read_again(self):
        """2026-12-02 (Fabien): Albert withdrew four models after the nightly probe, and the
        catalogue offered them a whole day. The call that learns it (404) says so."""
        gone = type('NotFoundError', (Exception,), {'status_code': 404})('gone')
        target = 'wama.model_manager.services.cloud_models.note_unknown_model'
        with patch(target) as reread:
            self._fail(gone)
        reread.assert_called_once_with('albert', 'm')
        self.assertEqual('', self._noted('instance'))        # not a saturation
        # Counter-check: an outage is noted, and the keys are not read again.
        with patch(target) as reread:
            self._fail(self.ServiceUnavailableError('down'))
        reread.assert_not_called()


class CutResponseTest(SimpleTestCase):
    """2026-11-04 (council put to the test): a reply stopped at the length limit passed for a
    complete one — `llm_chat(outcome=…)` says it, without touching the (text, error) contract."""

    def _chat(self, module, **kwargs):
        outcome = {}
        with patch.dict(sys.modules, {'litellm': module}):
            text, err = llm_utils.llm_chat(MESSAGES, provider='albert', model='m', api_key='k',
                                           outcome=outcome, **kwargs)
        return text, err, outcome

    def test_a_reply_stopped_at_the_limit_is_said_cut(self):
        fake = _fake_litellm('début de rép')
        fake.completion.return_value.choices[0].finish_reason = 'length'
        self.assertEqual(('début de rép', None, {'cut': True}), self._chat(fake))
        fake.completion.return_value.choices[0].finish_reason = 'stop'
        self.assertEqual(('début de rép', None, {}), self._chat(fake))

    def test_a_streamed_reply_says_it_from_its_last_chunk(self):
        from types import SimpleNamespace as NS

        def chunk(text, finish=None):
            return NS(choices=[NS(delta=NS(content=text, tool_calls=None), finish_reason=finish)])
        for finish, expected in (('length', {'cut': True}), ('stop', {})):
            with self.subTest(finish=finish):
                module = types.ModuleType('litellm')
                module.completion = MagicMock(return_value=iter([chunk('a'), chunk('b', finish)]))
                self.assertEqual(('ab', None, expected),
                                 self._chat(module, on_delta=lambda fragment: None))
