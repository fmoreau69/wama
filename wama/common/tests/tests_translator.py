"""La brique de traduction (`common/utils/translator.py`) — moteur de l'app Translator (2026-10-16).

Elle n'avait AUCUN test alors que le pipeline de prompts de toutes les apps et l'assistant
l'appellent. Ce qui est tenu : le passthrough, le modèle désigné par une CLÉ DE CATALOGUE (voie
locale gouvernée pour `ollama:*`, `chat_with_catalog_model` sinon, avec la clé de l'utilisateur),
l'ancien nom nu accepté, l'aperçu au fil des morceaux, et un cache qui distingue les modèles.
"""
import shutil
from pathlib import Path
from unittest import mock

from django.test import SimpleTestCase, TestCase

from wama.common.utils import llm_utils, translator


class TranslatorServiceTest(SimpleTestCase):

    def _service(self, **kw):
        return translator.TranslatorService(use_cache=False, **kw)

    def test_same_language_or_empty_text_calls_no_model(self):
        with mock.patch.object(llm_utils, 'llm_chat') as local, \
                mock.patch.object(llm_utils, 'chat_with_catalog_model') as remote:
            self.assertEqual('Bonjour', self._service().translate('Bonjour', 'fr', 'fr')['text'])
            self.assertTrue(self._service().translate('  ', 'fr', 'en')['ok'])
        local.assert_not_called()
        remote.assert_not_called()

    def test_a_local_key_takes_the_governed_ollama_path(self):
        with mock.patch.object(llm_utils, 'llm_chat', return_value=('Hello', None)) as local:
            out = self._service().translate('Bonjour', 'fr', 'en')
        self.assertEqual('Hello', out['text'])
        self.assertEqual(('ollama', 'translategemma:12b'),
                         (local.call_args.kwargs['provider'], local.call_args.kwargs['model']))

    def test_a_remote_key_goes_through_the_catalog_call_with_the_user(self):
        user = object()
        with mock.patch.object(llm_utils, 'chat_with_catalog_model',
                               return_value=('Hello', None)) as remote, \
                mock.patch.object(llm_utils, 'llm_chat') as local:
            out = self._service(model='ilaas:qwen-3.8-27b', user=user).translate(
                'Bonjour', 'fr', 'en')
        self.assertEqual('Hello', out['text'])
        self.assertEqual('ilaas:qwen-3.8-27b', remote.call_args.args[0])
        self.assertIs(user, remote.call_args.kwargs['user'])
        local.assert_not_called()

    def test_the_former_bare_ollama_name_is_still_accepted(self):
        self.assertEqual('ollama:translategemma:12b',
                         self._service(model='translategemma:12b').model)

    def test_each_translated_chunk_is_reported_as_it_comes(self):
        text = 'a' * 3000 + '\n\n' + 'b' * 3000          # deux morceaux (> _CHUNK_CHARS)
        seen = []
        with mock.patch.object(llm_utils, 'llm_chat', side_effect=[('A', None), ('B', None)]):
            out = self._service().translate(text, 'fr', 'en', on_chunk=seen.append)
        self.assertEqual(['A', 'A\n\nB'], seen)
        self.assertEqual('A\n\nB', out['text'])

    def test_a_paragraph_too_long_for_one_piece_is_cut_between_sentences_and_joined_as_it_was(self):
        """2026-12-27, fresh reader: only blank lines cut a text; a paragraph of 25 000 characters left whole,
        and passed the delay of the local translator at every retry."""
        limit = translator._CHUNK_CHARS
        sentence = 'Une phrase du même paragraphe. '
        for text in ((sentence * 400).strip(), ('une ligne\n' * 900).strip(), 'x' * (limit * 2 + 5),
                     'court\n\n' + sentence * 200 + '\n\nfin', 'a' * 3000 + '\n\n' + 'b' * 3000):
            pieces = translator.TranslatorService._chunk(text)
            with self.subTest(text[:12]):
                self.assertGreater(len(pieces), 1)
                self.assertLessEqual(max(len(piece) for _glue, piece in pieces), limit)
                self.assertEqual(text, ''.join(glue + piece for glue, piece in pieces), 'nothing lost, nothing added')
        with mock.patch.object(llm_utils, 'llm_chat', side_effect=lambda messages, **kw: (
                messages[0]['content'].split('\n\n', 1)[1].upper(), None)):
            out = self._service().translate((sentence * 400).strip(), 'fr', 'en')
        self.assertEqual((sentence * 400).strip().upper(), out['text'])

    def test_a_text_written_without_spaces_is_cut_after_a_sentence_and_joined_for_its_target(self):
        """2026-12-27, second fresh reader : a long Chinese paragraph was cut in the middle of a sentence, and
        its translated pieces were glued together."""
        text = '这是同一段落中的一个句子。' * 700
        pieces = [piece for _glue, piece in translator.TranslatorService._chunk(text)]
        self.assertEqual(text, ''.join(pieces))
        self.assertGreater(len(pieces), 2)
        self.assertEqual({'。'}, {piece[-1] for piece in pieces})
        for target, answer, expected in (('fr', 'Une suite.', ' '.join(['Une suite.'] * len(pieces))),
                                         ('ja', '続きです。', '続きです。' * len(pieces))):
            with self.subTest(target), mock.patch.object(llm_utils, 'llm_chat', return_value=(answer, None)):
                self.assertEqual(expected, self._service().translate(text, 'zh', target)['text'])

    def test_an_unknown_source_is_left_to_the_model_and_never_named_auto(self):
        """Mesuré le 2026-10-16 sur translategemma : « de « auto » vers « en » » rendait le texte
        INCHANGÉ. La consigne nomme les langues par code ISO et fait détecter la source."""
        with mock.patch.object(llm_utils, 'llm_chat', return_value=('Hello', None)) as local:
            self._service().translate('Bonjour', 'auto', 'en')
            unknown = local.call_args.kwargs['messages'][0]['content']
            self._service().translate('Bonjour', 'fr', 'en')
            known = local.call_args.kwargs['messages'][0]['content']
        self.assertNotIn('« auto »', unknown)
        self.assertIn('détecte', unknown)
        self.assertIn('ISO 639-1 « en »', unknown)
        self.assertIn('« fr »', known)                    # contre-épreuve : la source connue se dit

    def test_only_a_marked_text_is_told_to_keep_its_tags(self):
        with mock.patch.object(llm_utils, 'llm_chat', return_value=('Hello', None)) as local:
            self._service().translate('Voir la <t1>note</t1>.', 'fr', 'en')
            marked = local.call_args.kwargs['messages'][0]['content']
            self._service().translate('Voir la note.', 'fr', 'en')
            bare = local.call_args.kwargs['messages'][0]['content']
        self.assertIn('balises <t1>', marked)
        self.assertNotIn('balises', bare)              # a bare text keeps its prompt, and its cache

    def test_a_rewritten_prompt_does_not_serve_the_old_cached_translations(self):
        key = translator.TranslatorService._cache_key
        before = key('Bonjour', 'auto', 'en', [], 'ollama:translategemma:12b')
        with mock.patch.object(translator, 'PROMPT_VERSION', translator.PROMPT_VERSION + 1):
            self.assertNotEqual(before, key('Bonjour', 'auto', 'en', [], 'ollama:translategemma:12b'))

    def test_two_models_never_share_a_cached_translation(self):
        key = translator.TranslatorService._cache_key
        self.assertNotEqual(key('Bonjour', 'fr', 'en', [], 'ollama:translategemma:12b'),
                            key('Bonjour', 'fr', 'en', [], 'ilaas:qwen-3.8-27b'))


class PromptLanguageIsDetectedTest(SimpleTestCase):
    """2026-12-21 (Fabien : « détection des langues bien sûr ») : the language of a prompt is
    DETECTED, the profile's only when detection is unsure. Measured before writing: 52 of the 146 real
    prompts were typed in English by a French profile and sent to the translator for nothing. And the
    caller's translator (the card's select, the « Consigne ») is the one used — drawn only when a
    translation is due."""

    def _process(self, text, translator_=None):
        from wama.common.utils.prompt_pipeline import process_prompt
        with mock.patch('wama.common.utils.prompt_pipeline._user_lang', return_value='fr'), \
                mock.patch.object(translator.TranslatorService, '_translate_chunk',
                                  return_value={'ok': True, 'text': 'a red fox in the snow'}) as run:
            out = process_prompt(text, kind='generative', model_type='diffusion',
                                 translator=translator_)
        return out, run

    def test_an_english_prompt_from_a_french_profile_goes_as_typed(self):
        drawn = mock.Mock(return_value='ollama:translategemma:12b')
        out, run = self._process('a red fox sitting in the snow at sunrise', drawn)
        self.assertEqual(('en', False), (out['input_lang'], out['translated']))
        run.assert_not_called()
        drawn.assert_not_called()                 # the translator is drawn only when it is due

    def test_a_french_prompt_goes_through_the_translator_the_caller_holds(self):
        drawn = mock.Mock(return_value='ilaas:gemma-4-31b')
        out, run = self._process('un chat noir assis sur le rebord de la fenêtre ouverte', drawn)
        self.assertEqual(('fr', True), (out['input_lang'], out['translated']))
        self.assertEqual('a red fox in the snow', out['prompt'])
        self.assertEqual('ilaas:gemma-4-31b', out['translator'])
        drawn.assert_called_once()
        # 2026-12-25 : drawn for the pair of the translation due (« par couple de langues »).
        self.assertEqual('fr-en', drawn.call_args.kwargs['pair'])

    def test_a_short_prompt_takes_the_profile_language(self):
        out, _run = self._process('renard')                # too short to judge (`MIN_CHARS`)
        self.assertEqual('fr', out['input_lang'])

    def test_a_refused_translation_is_said_and_the_prompt_goes_as_typed(self):
        from wama.common.utils.prompt_pipeline import process_prompt
        # A text of its own: a translation kept by the cache would answer for the refused one.
        text = 'une renarde grise endormie sous les sapins couverts de neige'
        with mock.patch('wama.common.utils.prompt_pipeline._user_lang', return_value='fr'), \
                mock.patch.object(translator.TranslatorService, '_translate_chunk',
                                  return_value={'ok': False, 'error': 'refusé'}):
            out = process_prompt(text, kind='generative', model_type='diffusion',
                                 translator='ilaas:gemma-4-31b')
        self.assertEqual((text, False), (out['prompt'], out['translated']))
        self.assertIn('refusé', out['translation_error'])

    def test_a_translator_that_does_not_answer_hands_over_and_the_line_says_who_translated(self):
        """2026-12-22 (Fabien : « il n'y a pas à avoir de refus ») : the translator DRAWN for the card
        fails, the next one drawn translates — the prompt goes TRANSLATED, the console names both.
        The caller's draw says it may hand over (`relay`, `instruction_process._translator`)."""
        from wama.common.utils.prompt_pipeline import process_prompt
        said = []
        held = mock.Mock(return_value='ilaas:gemma-4-31b', relay=True)
        with mock.patch('wama.common.utils.prompt_pipeline._user_lang', return_value='fr'), \
                mock.patch.object(llm_utils, 'drawn_llm', return_value='albert:mistral'), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  side_effect=lambda key, m, **kw: (
                                      ('a grey vixen asleep under snowy firs', None)
                                      if key == 'albert:mistral' else (None, 'limite de débit'))):
            out = process_prompt('une renarde grise endormie sous les sapins enneigés du col',
                                 kind='generative', model_type='diffusion', user=_User(),
                                 translator=held, console=said.append)
        self.assertEqual(('a grey vixen asleep under snowy firs', True, 'albert:mistral'),
                         (out['prompt'], out['translated'], out['translator']))
        self.assertEqual(['ilaas:gemma-4-31b'], [one['model'] for one in out['translation_relays']])
        self.assertTrue(any('ilaas:gemma-4-31b' in line and 'albert:mistral' in line
                            for line in said), said)


class InstructionBrickTest(SimpleTestCase):
    """The common « Consigne » brick (`instruction_process`, 2026-12-21), on any app that declares a
    prompt target — its contract held here, not in the first adopter's tests (reverification of
    the same day : a translator still installing was swallowed by the prompt pipeline, and the face
    said « envoyée telle quelle »)."""

    class _Item:
        pk = 7
        prompt = 'un chat noir'
        prompt_trace = None
        translation_model = 'auto'
        objects = mock.MagicMock()
        _meta = mock.Mock(app_label='demo_app')

    class _Ctx:
        app_id = 'demo_app'
        model_key = 'demo:engine'
        console = None

        def __init__(self, ensure=None, selects=None):
            self._ensure, self._selects = ensure, selects or {}

        def progress(self, *args, **kwargs):
            pass

        def setting_model(self, field):
            return self._selects.get(field, self.model_key)

        def ensure_model(self, key, room=True):
            if self._ensure:
                raise self._ensure

    _TARGET = [{'field': 'prompt', 'kind': 'generative', 'model_field': 'model'}]

    @staticmethod
    def _pipeline(app, field, value, *, translator=None, **kw):
        """The prompt pipeline as it behaves : the translator drawn only when a translation is due,
        and any error swallowed into `reason` (`prompt_pipeline.process_prompt`) ; the pair of the
        translation due passed to the caller's draw (2026-12-25)."""
        try:
            key = translator(pair='fr-en')
            return {'prompt': f'[{key}] {value}', 'translated': True, 'input_lang': 'fr',
                    'routing': {'input_pivot': 'en'}, 'translator': key}
        except Exception as e:
            return {'prompt': value, 'reason': f'pipeline ignorée ({e})', 'input_lang': 'fr'}

    def _process(self, ctx, item=None):
        from wama.common.services import instruction_process
        with mock.patch('wama.common.utils.app_metadata.prompt_targets', return_value=self._TARGET), \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=self._pipeline), \
                mock.patch('wama.common.services.translation_process.translator_for',
                           return_value='demo:translator') as self.translator_for:
            return instruction_process.process_instruction(item or self._Item(), ctx)

    def test_a_translator_still_installing_makes_the_step_wait(self):
        from wama.common.utils.task_skeleton import ServiceNotReady
        with self.assertRaises(ServiceNotReady):
            self._process(self._Ctx(ensure=ServiceNotReady('installing')))

    def test_a_translator_that_cannot_serve_is_said_not_sent_silently(self):
        sent, used = self._process(self._Ctx(ensure=RuntimeError('refused by the route')))
        self.assertIn('refused by the route', sent['prompt']['error'])
        self.assertEqual(('un chat noir', False, []),
                         (sent['prompt']['text'], sent['prompt']['translated'], used))

    def test_the_target_model_is_the_one_the_launch_retains_for_its_select(self):
        sent, used = self._process(self._Ctx(selects={'model': 'demo:retained'}))
        self.assertEqual(('demo:retained', ['demo:translator']), (sent['prompt']['model'], used))
        # The translator is drawn for the pair of the translation due (2026-12-25).
        self.assertEqual('fr-en', self.translator_for.call_args.kwargs['pair'])

    def test_the_card_says_whether_its_translator_may_hand_over(self):
        """Relecteur neuf du 2026-12-23 : the translator a card CHOSE does not hand over (the rule of
        every chosen model) ; the one drawn for « auto » does — the prompt pipeline reads it from the
        draw (`relay`), the « Traduction » process from the same rule (`translator_chosen`)."""
        from wama.common.services import instruction_process
        item = self._Item()
        self.assertTrue(instruction_process._translator(item, self._Ctx(), [], []).relay)
        item.translation_model = 'ilaas:gemma-4-31b'
        self.assertFalse(instruction_process._translator(item, self._Ctx(), [], []).relay)

    def test_the_kept_prompt_serves_only_the_model_it_was_made_for(self):
        from wama.common.services import instruction_process
        item = self._Item()
        item.prompt_trace = {'prompt': {'enriched': True,
                                        'sent': {'text': 'a black cat', 'model': 'demo:engine'}}}
        with mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                        return_value='inline') as pipeline:
            self.assertEqual('a black cat', instruction_process.prompt_for_model(
                'demo_app', item, 'prompt', 'demo:engine'))
            pipeline.assert_not_called()
            self.assertEqual('inline', instruction_process.prompt_for_model(
                'demo_app', item, 'prompt', 'demo:other'))

    def test_keeping_what_was_sent_leaves_the_rest_of_the_trace(self):
        from wama.common.services import instruction_process
        item = self._Item()
        item.prompt_trace = {'prompt': {'enriched': True, 'keywords': ['chat']}}
        instruction_process.keep_sent(item, {'prompt': {'text': 'a black cat'}})
        self.assertEqual({'enriched': True, 'keywords': ['chat'], 'sent': {'text': 'a black cat'}},
                         item.prompt_trace['prompt'])

    def test_the_face_names_every_step_of_the_harness_not_only_the_translation(self):
        """2026-12-22 (Fabien: « ça mélange l'entrée Prompt/consigne et le harnais qui s'y
        applique ») : the process is the HARNESS applied to the instruction — its line and its face
        say each step the prompt pipeline applied, under a label that names the treatment."""
        from wama.common.services import instruction_process

        def harness(app, field, value, *, translator=None, **kw):
            return {'prompt': 'a black cat, studio light', 'translated': True, 'enriched': True,
                    'reference_context': True, 'input_lang': 'fr',
                    'routing': {'input_pivot': 'en'}, 'translator': 'demo:translator',
                    # 2026-12-22 : the translator drawn first did not answer, the next one did.
                    'translation_relays': [{'model': 'demo:first', 'error': 'limite de débit'}]}

        item = self._Item()
        with mock.patch('wama.common.utils.app_metadata.prompt_targets', return_value=self._TARGET), \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for', side_effect=harness):
            line = instruction_process.instruction_step()(item, self._Ctx())
        self.assertEqual('traduite fr → en, enrichie, références jointes', line['label'])
        self.assertIn('demo:translator', line['models'], 'the line names who translated')
        with mock.patch('wama.common.utils.app_metadata.prompt_targets', return_value=self._TARGET):
            face = instruction_process.instruction_result(item)
        self.assertIn('traduite fr → en par `demo:translator` (après `demo:first`, qui n\'ont pas '
                      'répondu), enrichie, références jointes', face)
        self.assertEqual('Préparation de la consigne',
                         instruction_process.instruction_spec('demo_app').label)

    def test_a_failed_translation_is_said_on_the_line_with_the_other_steps(self):
        from wama.common.services import instruction_process
        item = self._Item()
        with mock.patch('wama.common.utils.app_metadata.prompt_targets', return_value=self._TARGET), \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=self._pipeline), \
                mock.patch('wama.common.services.translation_process.translator_for',
                           return_value='demo:translator'):
            line = instruction_process.instruction_step()(
                item, self._Ctx(ensure=RuntimeError('refused by the route')))
        self.assertEqual('non traduite (traduction impossible)', line['label'])


class _User:
    is_authenticated = True


class DefaultTranslatorTest(SimpleTestCase):
    """2026-12-19 (decision of Fabien, on measure — `WAMA_LLM.md §2bis`): a FIXED default, Gemma 4
    31B on ILaaS, for a KNOWN account. 2026-12-20 (decision of Fabien, once the translation notes
    existed — chrF on FLORES+, `WAMA_QUALITE §10.13`): the default is the COMMON draw of the
    `translation` task for that account (`llm_utils.drawn_llm(task=…)`, the remotes its profile
    opens). Unchanged: translategemma local for a visitor or an empty draw, and the local one
    takes over when the drawn model is refused or silent. 2026-12-22 (Fabien : « il n'y a pas à
    avoir de refus ») : a translator that does not answer hands over to the common draw replayed
    without it, designated or not, until one answers."""

    def _service(self, **kw):
        return translator.TranslatorService(use_cache=False, **kw)

    def test_an_account_and_the_system_get_the_task_draw_and_a_visitor_the_local(self):
        with mock.patch.object(llm_utils, 'drawn_llm', return_value='ilaas:gemma-4-31b') as draw:
            self.assertEqual('ilaas:gemma-4-31b', self._service(user=_User()).model)
            # 2026-12-24 (Fabien : « ILaaS pour une utilisation par le système ») : no account is
            # the SYSTEM, which draws with the shared instance keys ; a visitor never does.
            self.assertEqual('ilaas:gemma-4-31b', self._service().model)
            self.assertIsNone(draw.call_args.args[0])

            class _Visitor:
                is_authenticated = False
            self.assertEqual(translator.LOCAL_MODEL, self._service(user=_Visitor()).model)
        self.assertEqual(2, draw.call_count)
        self.assertEqual(translator.TRANSLATION_TASK, draw.call_args.kwargs['task'])
        self.assertFalse(hasattr(translator, 'DEFAULT_MODEL'))       # no second, frozen way
        with mock.patch.object(llm_utils, 'drawn_llm', return_value=''):
            self.assertEqual(translator.LOCAL_MODEL, self._service(user=_User()).model)

    def test_the_translator_is_drawn_for_the_pair_of_languages_once_per_pair(self):
        """2026-12-25, Fabien : « la comparaison devrait se faire par couple de langues ». A service
        that draws its translator draws it at the TRANSLATION, for its pair (`item_group` of the
        task draw), once per pair ; a source language left to the model (« auto ») takes the draw
        without a pair, the one `model` gives before any translation. The relay keeps the pair."""
        by_pair = {'fr-en': 'albert:a', 'fr-de': 'albert:b', None: 'albert:z'}
        with mock.patch.object(llm_utils, 'drawn_llm',
                               side_effect=lambda *a, **k: by_pair[k.get('item_group')]) as draw, \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  side_effect=lambda key, m, **kw: (f'[{key}]', None)):
            service = self._service(user=_User())
            outs = [service.translate(text, src, tgt) for text, src, tgt in (
                ('Bonjour', 'fr', 'en'), ('Bonsoir', 'fr', 'en'), ('Bonjour', 'fr-FR', 'de'),
                ('Bonjour', 'auto', 'en'))]
        self.assertEqual(['albert:a', 'albert:a', 'albert:b', 'albert:z'], [o['model'] for o in outs])
        self.assertEqual(['fr-en', 'fr-de', None],
                         [c.kwargs.get('item_group') for c in draw.call_args_list])
        with mock.patch.object(llm_utils, 'drawn_llm', return_value='albert:z') as draw:
            self.assertEqual('albert:z', self._service(user=_User()).model)
        self.assertNotIn('item_group', draw.call_args.kwargs, 'before any translation : no pair')
        # The relay of a pair draws again on the same pair, without the one that failed.
        drawn = iter(['albert:a', 'albert:b'])
        with mock.patch.object(llm_utils, 'drawn_llm',
                               side_effect=lambda *a, **k: next(drawn, '')) as draw, \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  side_effect=lambda key, m, **kw: (
                                      ('Hello', None) if key == 'albert:b' else (None, 'limite'))):
            out = self._service(user=_User()).translate('Bonjour', 'fr', 'en')
        self.assertEqual('albert:b', out['model'])
        self.assertEqual([('fr-en', set()), ('fr-en', {'albert:a'})],
                         [(c.kwargs.get('item_group'), set(c.kwargs.get('exclude') or ()))
                          for c in draw.call_args_list])

    def test_a_designated_translator_is_never_drawn_for_a_pair(self):
        with mock.patch.object(llm_utils, 'drawn_llm') as draw, \
                mock.patch.object(llm_utils, 'chat_with_catalog_model', return_value=('Hello', None)):
            out = self._service(model='ilaas:gemma-4-31b', user=_User()).translate('Bonjour', 'fr', 'en')
        self.assertEqual('ilaas:gemma-4-31b', out['model'])
        draw.assert_not_called()

    def test_the_task_named_here_is_the_catalogue_task(self):
        from wama.model_manager.models import ModelTask
        self.assertEqual(ModelTask.TRANSLATION.value, translator.TRANSLATION_TASK)

    def test_a_refused_draw_falls_back_to_the_local_translator_for_the_whole_text(self):
        with mock.patch.object(llm_utils, 'drawn_llm', return_value='ilaas:gemma-4-31b'), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  return_value=(None, 'profil 100 % local')) as remote, \
                mock.patch.object(llm_utils, 'llm_chat', return_value=('Hello', None)) as local:
            out = self._service(user=_User()).translate('Bonjour', 'fr', 'en')
        self.assertEqual(('Hello', translator.LOCAL_MODEL), (out['text'], out['model']))
        remote.assert_called_once()
        self.assertEqual('translategemma:12b', local.call_args.kwargs['model'])

    def test_a_chosen_model_that_does_not_answer_says_so_and_hands_nothing_over(self):
        """The rule of every chosen model — the assistant's (« le choix manuel est un consentement
        explicite », `assistant_engine`) and every process's (`auto_model.play_drawn_model`) : a
        translator the caller CHOSE (a card's select, a bench measuring THAT model) fails saying so,
        and no other model translates in its name. Fresh-eye reviewer, 2026-12-23 : the relay of
        2026-12-22 also took chosen translators — a FLORES+ bench could have scored A on B's text.
        Here the chosen model is served nowhere else (`chosen_model_relays` gives it alone)."""
        with mock.patch.object(llm_utils, 'drawn_llm', return_value='albert:mistral') as draw, \
                mock.patch('wama.common.utils.auto_model.chosen_model_relays',
                           return_value=['ilaas:gemma-4-31b']), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  return_value=(None, 'limite de débit')), \
                mock.patch.object(llm_utils, 'llm_chat') as local:
            out = self._service(model='ilaas:gemma-4-31b', user=_User()).translate('Bonjour', 'fr', 'en')
        self.assertEqual((False, 'ilaas:gemma-4-31b'), (out['ok'], out['model']))
        self.assertIn('limite de débit', out['error'])
        self.assertEqual([{'model': 'ilaas:gemma-4-31b', 'error': 'limite de débit'}], out['relays'])
        draw.assert_not_called()
        local.assert_not_called()

    def test_a_chosen_model_hands_over_to_itself_served_elsewhere_and_never_to_another(self):
        """Decision of Fabien, 2026-12-23 (« la bascule ne doit chercher qu'à utiliser le modèle
        sélectionné en switchant de cloud distant et ou local ») : a chosen translator whose source
        refuses passes to the SAME model served elsewhere (`auto_model.chosen_model_relays`), says
        so, and the next text starts there ; the draw of another model is never asked. A bench that
        RANKS its measure (`twins=False`) keeps measuring its own line."""
        def remote(key, messages, **kw):
            return ('Hello', None) if key == 'albert:gemma-4-31b-it' else (None, 'limite de débit')
        with mock.patch.object(llm_utils, 'drawn_llm', return_value='albert:mistral') as draw, \
                mock.patch('wama.common.utils.auto_model.chosen_model_relays',
                           side_effect=lambda key, user=None: [key] + [
                               k for k in ('ilaas:gemma-4-31b', 'albert:gemma-4-31b-it') if k != key]), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model', side_effect=remote) as calls:
            service = self._service(model='ilaas:gemma-4-31b', user=_User())
            out = service.translate('Bonjour', 'fr', 'en')
            calls.reset_mock()
            again = service.translate('Bonsoir', 'fr', 'en')
            strict = self._service(model='ilaas:gemma-4-31b', user=_User(), twins=False).translate(
                'Bonjour', 'fr', 'en')
        self.assertEqual((True, 'Hello', 'albert:gemma-4-31b-it'), (out['ok'], out['text'], out['model']))
        self.assertEqual([{'model': 'ilaas:gemma-4-31b', 'error': 'limite de débit'}], out['relays'])
        self.assertEqual(('albert:gemma-4-31b-it', []), (again['model'], again['relays']))
        self.assertEqual(['albert:gemma-4-31b-it'], [c.args[0] for c in calls.call_args_list[:1]])
        self.assertEqual((False, 'ilaas:gemma-4-31b'), (strict['ok'], strict['model']))
        draw.assert_not_called()

    def test_a_remote_answer_is_streamed_and_one_that_never_ends_hands_over(self):
        """2026-12-27: asked in one piece, the endless answer of a looping model was cut by the gateway and
        read as an outage of the whole provider. Streamed, it is bounded well above any translation, and
        what reaches the bound is the MODEL's failure: a drawn translator hands over to the next."""
        from wama.common.utils.network_retry import replied
        seen = {}

        def source(name, model_id, messages, *, num_predict, on_delta, outcome, **kw):
            seen[name] = (num_predict, callable(on_delta))
            if name == 'ilaas':
                outcome['cut'] = True
                return 'les les les', None
            return 'Hello', None
        text = 'Bonjour ' * 400
        with mock.patch.object(llm_utils, 'drawn_llm', side_effect=['ilaas:loops', 'albert:mistral']), \
                mock.patch.object(translator.TranslatorService, '_capabilities', return_value={'thinking': False}), \
                mock.patch.object(llm_utils, 'chat_with_source', side_effect=source):
            out = self._service(user=_User()).translate(text, 'fr', 'en')
        self.assertEqual((True, 'Hello', 'albert:mistral'), (out['ok'], out['text'], out['model']))
        self.assertTrue(replied(out['relays'][0]['error']), out['relays'])
        self.assertEqual({'ilaas': (len(text) + translator.REMOTE_MARGIN_TOKENS, True),
                          'albert': (len(text) + translator.REMOTE_MARGIN_TOKENS, True)}, seen)

    def test_the_bound_is_wide_unless_no_reasoning_is_declared_and_fits_the_window(self):
        """Fresh-eyes review, 2026-12-27: a source that says nothing of the reasoning (deepseek at Albert) had
        the short bound, and a window of 8192 tokens was asked for more than it holds."""
        text = 'x' * 4000
        self.assertEqual(
            [20000, 20000, 7000, 4096],
            [translator.answer_bound(text, one) for one in (
                {}, {'thinking': True, 'context_length': 131072}, {'thinking': False},
                {'thinking': False, 'context_length': 8192})])

    def test_a_local_answer_cut_at_its_length_is_never_a_translation(self):
        def chat(messages, *, num_predict, outcome, stream, **kw):
            self.assertFalse(stream, 'the delay bounds the whole generation : the service answers for it')
            asked.append(num_predict)
            outcome['cut'] = True
            return 'the the the', None
        for model in (translator.LOCAL_MODEL, 'ollama:other:7b'):
            asked = []
            with self.subTest(model), mock.patch.object(llm_utils, 'llm_chat', side_effect=chat), \
                    mock.patch('wama.common.translation.service_client.translate', return_value=None):
                out = self._service(model=model, twins=False).translate('mot ' * 1000, 'fr', 'ar')
            self.assertFalse(out['ok'], out)
            self.assertGreaterEqual(asked[0], 7000, 'one token a character and a margin')
            # What was kept before, cut at 1500 tokens, is not served again ; a remote key does not change.
            self.assertNotEqual(model, self._service(model=model)._tagged())
        self.assertEqual('ilaas:m', self._service(model='ilaas:m')._tagged())

    def test_a_drawn_key_the_caller_says_may_relay_hands_over_and_says_so(self):
        """A key the caller DREW for a card in « auto » (the « Traduction » process, `relay=True`)
        hands over like the service's own draw — the common draw replayed without it."""
        def remote(key, messages, **kw):
            return ('Hello', None) if key == 'albert:mistral' else (None, 'limite de débit')
        with mock.patch.object(llm_utils, 'drawn_llm', return_value='albert:mistral') as draw, \
                mock.patch.object(llm_utils, 'chat_with_catalog_model', side_effect=remote):
            out = self._service(model='ilaas:gemma-4-31b', user=_User(), relay=True).translate(
                'Bonjour', 'fr', 'en')
        self.assertEqual((True, 'Hello', 'albert:mistral'), (out['ok'], out['text'], out['model']))
        self.assertEqual([{'model': 'ilaas:gemma-4-31b', 'error': 'limite de débit'}], out['relays'])
        self.assertEqual({'ilaas:gemma-4-31b'}, set(draw.call_args.kwargs['exclude']))

    def test_it_hands_over_until_one_answers_and_says_why_when_none_does(self):
        """The loop and its bound are those of every drawn model (`auto_model.play_drawn_model`,
        `MAX_DRAWN_MODELS`) — no second bound for the translator."""
        from wama.common.utils.auto_model import MAX_DRAWN_MODELS
        drawn = iter(['ilaas:gemma-4-31b', 'albert:a', 'albert:b', 'albert:c'])
        with mock.patch.object(llm_utils, 'drawn_llm', side_effect=lambda *a, **k: next(drawn, '')), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  return_value=(None, 'indisponible')):
            out = self._service(user=_User()).translate('Bonjour', 'fr', 'en')
        self.assertFalse(out['ok'])
        self.assertEqual(['ilaas:gemma-4-31b', 'albert:a', 'albert:b'][:MAX_DRAWN_MODELS],
                         [one['model'] for one in out['relays']])
        self.assertIn("aucun traducteur n'a répondu", out['error'])

    def test_a_draw_that_ignores_the_exclusion_cannot_loop(self):
        # `pair` (2026-12-25) : the draw of a known pair of languages receives it.
        from wama.common.utils.auto_model import MAX_DRAWN_MODELS
        with mock.patch.object(translator, 'drawn_translator',
                               side_effect=lambda user, report=None, exclude=(), pair='':
                               f'albert:m{len(exclude)}'), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model', return_value=(None, 'x')):
            out = self._service(user=_User()).translate('Bonjour', 'fr', 'en')
        self.assertEqual(MAX_DRAWN_MODELS, len(out['relays']))

    def test_a_reply_that_will_not_translate_is_not_a_translation(self):
        """Relevé à la revérification du 2026-12-22 : a model answering « I'm sorry, I can't… » was
        taken for a successful translation. It is a failure — the next translator is asked."""
        replies = {'ilaas:gemma-4-31b': "I'm sorry, but I can't translate that content.",
                   'albert:mistral': 'The fox sleeps under the fir trees.'}
        drawn = iter(['ilaas:gemma-4-31b', 'albert:mistral'])
        with mock.patch.object(llm_utils, 'drawn_llm', side_effect=lambda *a, **k: next(drawn, '')), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  side_effect=lambda key, m, **kw: (replies[key], None)):
            out = self._service(user=_User()).translate('Le renard dort sous les sapins.', 'fr', 'en')
        self.assertEqual(('The fox sleeps under the fir trees.', 'albert:mistral'),
                         (out['text'], out['model']))
        self.assertIn('refus du modèle', out['relays'][0]['error'])

    def test_an_apology_or_an_inability_translated_is_no_refusal_in_any_direction(self):
        """Fresh-eye reviewer, 2026-12-23 : the opening alone was read, in two languages that did not
        list the same formulas — « Sorry for the delay » → « Désolé pour le retard » or « Je n'arrive
        pas à dormir » → « I can't sleep » were refusals, and every translator was set aside. A
        refusal opens on an excuse AND speaks of the task, which the source did not."""
        is_refusal = translator.refusal_reply
        for source, reply in (('Sorry for the delay', 'Désolé pour le retard'),
                              ('Désolé, je suis en retard.', 'Sorry, I am late.'),
                              ("Je n'arrive pas à dormir", "I can't sleep"),
                              ('Impossible de venir', 'I am unable to come'),
                              ('I regret it', 'Je regrette'),
                              ('Lo siento, no puedo ir', "I'm sorry, I can't go"),
                              ('Je ne peux pas traduire ce texte.', "I can't translate this text."),
                              ('Bonjour', 'Hello')):
            with self.subTest(source=source):
                self.assertFalse(is_refusal(source, reply))
        for reply in ("I'm sorry, but I can't translate that content.",
                      'Sorry, I cannot help with this request.',
                      'Je ne peux pas traduire ce texte.',
                      'As an AI language model, I will not do that.',
                      'Désolé, en tant qu’IA je ne traduis pas ce contenu.'):
            with self.subTest(reply=reply):
                self.assertTrue(is_refusal('Le renard dort sous les sapins.', reply))

    def test_a_refusal_kept_by_the_cache_before_it_was_seen_is_translated_again(self):
        """Fresh-eye reviewer, 2026-12-23 : refusals cached as translations before 2026-12-22 were
        served for 30 days. A cached refusal is read like an answer : not served, asked again."""
        service = translator.TranslatorService(model='ilaas:gemma-4-31b', user=_User())
        with mock.patch.object(translator.TranslatorService, '_cache_get',
                               return_value="I'm sorry, I can't translate this text."), \
                mock.patch.object(translator.TranslatorService, '_cache_set'), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model',
                                  return_value=('The fox sleeps.', None)) as remote:
            out = service.translate('Le renard dort.', 'fr', 'en')
        self.assertEqual(('The fox sleeps.', False), (out['text'], out['cached']))
        remote.assert_called_once()

    def test_when_the_draw_offers_nothing_else_the_local_translator_ends_the_relay(self):
        """2026-12-21 — the « Traduction » process passes the key its launch drew ; when the draw has
        nothing left, the local translator is the last one asked."""
        with mock.patch.object(llm_utils, 'drawn_llm', return_value=''), \
                mock.patch.object(llm_utils, 'chat_with_catalog_model', return_value=(None, 'refusé')), \
                mock.patch.object(llm_utils, 'llm_chat', return_value=('Hello', None)) as local:
            out = self._service(model='ilaas:gemma-4-31b', user=_User(), relay=True).translate(
                'Bonjour', 'fr', 'en')
        self.assertEqual(('Hello', translator.LOCAL_MODEL), (out['text'], out['model']))
        local.assert_called_once()
        with self.assertRaises(TypeError):                # no second way left behind
            self._service(model='ilaas:gemma-4-31b', designated=True)

    def test_the_translation_process_names_on_its_line_who_answered_and_who_did_not(self):
        """The common « Traduction » process (`translation_process.translate_step`) keeps the model
        that ANSWERED on its line and says, in the console, the ones the relay passed (2026-12-22)."""
        from types import SimpleNamespace
        from wama.common.services import translation_process
        said = []
        ctx = SimpleNamespace(app_id='demo_app', console=said.append, progress=lambda *a, **k: None,
                              ensure_model=lambda key, room=True: None)
        item = SimpleNamespace(pk=1, user=_User(), draft='Le renard dort.', result='',
                               _meta=SimpleNamespace(app_label='demo_app'),
                               output_language='en', translation_model='ilaas:gemma-4-31b')
        answer = {'ok': True, 'text': 'The fox sleeps.', 'model': 'albert:mistral',
                  'relays': [{'model': 'ilaas:gemma-4-31b', 'error': 'limite de débit'}]}
        with mock.patch('wama.common.utils.text_language.detect_text_language', return_value='fr'), \
                mock.patch.object(translation_process, 'translator_for',
                                  return_value='ilaas:gemma-4-31b') as chosen, \
                mock.patch.object(translator.TranslatorService, 'translate', return_value=answer), \
                mock.patch('wama.common.utils.preview_utils.publish_partial_text'):
            line = translation_process.translate_step('draft', 'result')(item, ctx)
        self.assertEqual((['albert:mistral'], 'The fox sleeps.'), (line['models'], line['fields']['result']))
        self.assertTrue(any('ilaas:gemma-4-31b' in one and 'albert:mistral' in one for one in said), said)
        # 2026-12-25 : the translator is drawn for the pair detected → asked (« par couple de langues »).
        self.assertEqual('fr-en', chosen.call_args.kwargs['pair'])
        # And `translator_for` passes it on, to the launch draw and to the service draw.
        with mock.patch('wama.common.utils.auto_model.launch_model_choice', return_value='auto') as launch, \
                mock.patch.object(translator, 'drawn_translator', return_value='albert:a') as service:
            self.assertEqual('albert:a', translation_process.translator_for(
                item, ctx, 'translation_model', pair='fr-en'))
        self.assertEqual(('fr-en', 'fr-en'), (launch.call_args.kwargs['item_group'],
                                              service.call_args.kwargs['pair']))
        # Décision 5 de Fabien (2026-12-25 : « pas en silence ») : a draw of the task that fell back
        # on the target language is SAID on the card's console — and by the service on every path
        # (the assistant's tool, the prompt pipeline), its `notice`.
        fell_back = {'stage': 'internal', 'restriction': 'translation/*-en', 'chosen': 'albert:a'}

        def drawn(user, report=None, **_):
            report.update(fell_back)
            return 'albert:a'
        said.clear()
        with mock.patch('wama.common.utils.auto_model.launch_model_choice', return_value='auto'), \
                mock.patch.object(translator, 'drawn_translator', side_effect=drawn):
            translation_process.translator_for(item, ctx, 'translation_model', pair='fr-en')
            service = translator.TranslatorService(user=_User())
            with mock.patch.object(service, '_translate_with',
                                   return_value={'ok': True, 'text': 'Hi', 'model': 'albert:a'}):
                out = service.translate('Bonjour', 'fr', 'en')
        self.assertTrue(any('paire fr-en' in one and 'vers en' in one for one in said), said)
        self.assertIn('paire fr-en', out.get('notice', ''))
        # The notice names the DRAWN model : when a relay answered in its place, it is not given
        # (second fresh review, 2026-12-26).

        def drawn_then_relay(user, report=None, exclude=(), **_):
            if 'albert:a' in exclude:
                return 'albert:b'
            report.update(fell_back)
            return 'albert:a'

        def answers(key, *args, **kwargs):
            return ({'ok': False, 'error': 'HTTP 503 : surcharge'} if key == 'albert:a'
                    else {'ok': True, 'text': 'Hi', 'model': key})
        with mock.patch.object(translator, 'drawn_translator', side_effect=drawn_then_relay):
            service = translator.TranslatorService(user=_User())
            with mock.patch.object(service, '_translate_with', side_effect=answers):
                relayed = service.translate('Bonjour', 'fr', 'en')
                # The relay now serves the pair : the next text gives no notice naming the first draw
                # (third fresh review — the notice came back from the second text on).
                following = service.translate('Bonsoir', 'fr', 'en')
        self.assertEqual((True, 'albert:b'), (relayed['ok'], relayed.get('model')), relayed)
        self.assertNotIn('notice', relayed)
        self.assertEqual('albert:b', following.get('model'))
        self.assertNotIn('notice', following)

        # A relay whose OWN draw fell back says so, naming itself : never in silence.
        def relay_falls_back(user, report=None, exclude=(), **_):
            report.update(dict(fell_back, chosen='albert:b' if 'albert:a' in exclude else 'albert:a'))
            return 'albert:b' if 'albert:a' in exclude else 'albert:a'
        with mock.patch.object(translator, 'drawn_translator', side_effect=relay_falls_back):
            service = translator.TranslatorService(user=_User())
            with mock.patch.object(service, '_translate_with', side_effect=answers):
                said_by_relay = service.translate('Bonjour', 'fr', 'en')
        self.assertIn('albert:b', said_by_relay.get('notice', ''))

        # The drawn model served ELSEWHERE answered in its place (a twin, `play_chosen_model`) : the
        # notice names the drawn one, it is not given for the twin.
        def drawn(user, report=None, exclude=(), **_):
            report.update(fell_back)
            return 'albert:a'
        with mock.patch.object(translator, 'drawn_translator', side_effect=drawn), \
                mock.patch('wama.common.utils.auto_model.play_chosen_model',
                           side_effect=lambda first, play, user=None: play('albert:twin')):
            service = translator.TranslatorService(user=_User(), relay=False)
            with mock.patch.object(service, '_translate_with', side_effect=answers):
                by_twin = service.translate('Bonjour', 'fr', 'en')
        self.assertEqual('albert:twin', by_twin.get('model'), by_twin)
        self.assertNotIn('notice', by_twin)

    def test_the_translator_of_a_card_waits_for_the_step_that_knows_its_pair(self):
        """2026-12-25 (Fabien : « tout ça est appliqué par cards ? ») : the launch drew the translator
        select WITHOUT the pair — the language of the text is read by the step — and the step played
        that draw. Declared `silent` (`translator_param`), « auto » is left to the step, which draws
        for the pair it read ; for every real card that carries a translator select."""
        from types import SimpleNamespace
        from wama.common.app_registry import APP_CATALOG
        from wama.common.sandbox import non_sandbox_apps
        from wama.common.services import translation_process
        from wama.common.utils import auto_model
        from wama.common.utils.detail_registry import DetailRegistry
        seen = set()
        for app in sorted(set(non_sandbox_apps(APP_CATALOG)) & set(DetailRegistry.registered_apps())):
            model = (DetailRegistry.get(app) or {}).get('model')
            for declared in auto_model.catalog_fields(app):
                if model is None or (declared.get('options_query') or {}).get('task') != 'translation':
                    continue
                field = declared['name']
                item = model(**{field: 'auto'})
                with mock.patch.object(auto_model, 'resolve_model_choice', return_value='drawn:plain') as draw:
                    self.assertEqual('auto', auto_model.launch_key(item, app, field), f'{app}.{field}')
                    draw.assert_not_called()
                ctx = SimpleNamespace(app_id=app, setting_model=lambda name, i=item, a=app:
                                      auto_model.launch_key(i, a, name))
                with mock.patch.object(auto_model, 'resolve_model_choice', return_value='drawn:pair') as draw:
                    self.assertEqual('drawn:pair', translation_process.translator_for(
                        item, ctx, field, pair='en-zh'), f'{app}.{field}')
                self.assertEqual('en-zh', draw.call_args.kwargs['item_group'], f'{app}.{field}')
                seen.add(f'{app}.{field}')
        # A contract over the declarations, never an app name (`AGENTS.md`) : one select at least.
        self.assertTrue(seen, 'no real card carries a translator select')

    def test_the_narrow_api_leaves_the_choice_to_the_service(self):
        with mock.patch.object(translator.TranslatorService, 'translate',
                               return_value={'ok': True, 'text': 'Hello'}) as translate, \
                mock.patch.object(translator.TranslatorService, '__init__', return_value=None) as init:
            translator.translate_text('Bonjour', 'fr', 'en', user=_User())
        self.assertEqual('', init.call_args.kwargs['model'])
        translate.assert_called_once()


class TranslationServiceClientTest(SimpleTestCase):
    """The LOCAL translator goes through the translation service when it answers, and is run in
    place otherwise — the pattern of the vector and TensorFlow services. A test process never reaches
    the real service."""

    def _local(self):
        return translator.TranslatorService(use_cache=False)

    def test_the_local_translator_is_served_by_the_service_when_it_answers(self):
        from wama.common.translation import service_client
        with mock.patch.object(service_client, 'translate', return_value=('Hello', None)) as served, \
                mock.patch.object(llm_utils, 'llm_chat') as local:
            out = self._local().translate('Bonjour', 'fr', 'en')
        self.assertEqual('Hello', out['text'])
        self.assertIn('Bonjour', served.call_args.args[0])
        local.assert_not_called()

    def test_without_the_service_the_same_call_runs_here(self):
        from wama.common.translation import service_client
        with mock.patch.object(service_client, 'translate', return_value=None), \
                mock.patch.object(llm_utils, 'llm_chat', return_value=('Hello', None)) as local:
            out = self._local().translate('Bonjour', 'fr', 'en')
        self.assertEqual('Hello', out['text'])
        local.assert_called_once()

    def test_an_absent_service_is_asked_for_and_a_test_process_never_reaches_it(self):
        import requests

        from wama.common.services.service_calls import simulated_services
        from wama.common.translation import service_client
        from wama.common.utils import service_supervision
        with simulated_services(), \
                mock.patch.object(requests, 'post', side_effect=requests.ConnectionError) as post, \
                mock.patch.object(service_supervision, 'ask_for_service') as asked:
            self.assertIsNone(service_client.translate('p'))
        post.assert_called_once()
        asked.assert_called_once_with('translation_service')
        with mock.patch.object(requests, 'post') as post, \
                mock.patch.object(service_supervision, 'ask_for_service') as asked:
            self.assertIsNone(service_client.translate('p'))       # running the suite: never
        post.assert_not_called()
        asked.assert_not_called()


def _fake_translate(self, text, source_lang, target_lang, glossary=None, timeout=120,
                    on_chunk=None):
    """A deterministic « translation » : the text upper-cased, with a Polish letter (that cp1252
    cannot carry) — enough to see WHERE each block landed, and that the form stayed."""
    return {'ok': True, 'text': f'Ł {text.upper()}', 'cached': False}


class TranslateDocumentTest(SimpleTestCase):
    """2026-10-28 — a document translated KEEPS ITS FORM : same format, each block translated in
    its place (`document_text`, unit `block`), never the plain text rewritten as a `.md`."""

    def setUp(self):
        import shutil
        import tempfile
        from pathlib import Path
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        patcher = mock.patch.object(translator.TranslatorService, 'translate', _fake_translate)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_docx_keeps_its_paragraph_form_and_its_format(self):
        import docx
        source = self.tmp / 'in.docx'
        document = docx.Document()
        title = document.add_paragraph()
        title.add_run('Rapport annuel').bold = True
        document.add_paragraph('')
        table = document.add_table(rows=1, cols=1)
        table.cell(0, 0).text = 'Dans le tableau'
        document.save(str(source))
        seen = []
        out = translator.translate_document(source, self.tmp / 'out.docx', 'fr', 'en',
                                            on_chunk=seen.append)
        result = docx.Document(out)
        self.assertEqual('Ł RAPPORT ANNUEL', result.paragraphs[0].text)
        self.assertTrue(result.paragraphs[0].runs[0].bold)
        self.assertEqual('', result.paragraphs[1].text)            # an empty paragraph stays
        self.assertEqual('Ł DANS LE TABLEAU', result.tables[0].cell(0, 0).text)
        self.assertEqual('Ł RAPPORT ANNUEL\n\nŁ DANS LE TABLEAU', seen[-1])

    def test_a_pdf_is_translated_block_by_block_and_keeps_its_drawings(self):
        import fitz
        source = self.tmp / 'in.pdf'
        with fitz.open() as pdf:
            page = pdf.new_page()
            page.draw_rect(fitz.Rect(40, 40, 300, 200), color=(1, 0, 0))
            page.insert_text((50, 80), 'Premier bloc', fontsize=12)
            page.insert_text((50, 400), 'Second bloc', fontsize=12)
            pdf.save(str(source))
        out = translator.translate_document(source, self.tmp / 'out.pdf', 'fr', 'en')
        with fitz.open(out) as pdf:
            text = pdf[0].get_text()
            drawings = pdf[0].get_drawings()
        self.assertIn('PREMIER BLOC', text)
        self.assertIn('SECOND BLOC', text)
        self.assertNotIn('Premier bloc', text)                 # the original is gone, not hidden
        self.assertTrue(drawings, 'the drawn rectangle must survive the rewrite')

    def test_a_text_file_its_encoding_cannot_carry_passes_to_utf8(self):
        source = self.tmp / 'in.txt'
        source.write_bytes('Été'.encode('cp1252'))
        out = translator.translate_document(source, self.tmp / 'out.txt', 'fr', 'pl')
        from pathlib import Path
        self.assertEqual('Ł ÉTÉ', Path(out).read_text(encoding='utf-8'))

    def test_a_document_without_text_is_refused_with_the_reason(self):
        import fitz
        source = self.tmp / 'scan.pdf'
        with fitz.open() as pdf:
            pdf.new_page()
            pdf.save(str(source))
        with self.assertRaisesRegex(ValueError, 'PDF scanné'):
            translator.translate_document(source, self.tmp / 'out.pdf', 'fr', 'en')

    def test_a_bold_word_inside_a_paragraph_stays_bold_and_the_preview_has_no_tags(self):
        """2026-10-29 — the block leaves MARKED (`<t1>…</t1>`), the rewrite gives the bold back to
        the translated word ; before, the whole paragraph took the format of its first run."""
        import docx
        source = self.tmp / 'in.docx'
        document = docx.Document()
        paragraph = document.add_paragraph()
        paragraph.add_run('Voir la ')
        paragraph.add_run('note').bold = True
        paragraph.add_run(' plus bas.')
        document.save(str(source))
        seen = []
        out = translator.translate_document(source, self.tmp / 'out.docx', 'fr', 'en',
                                            on_chunk=seen.append)
        runs = [(r.text, bool(r.bold)) for r in docx.Document(out).paragraphs[0].runs if r.text]
        self.assertEqual([('Ł VOIR LA ', False), ('NOTE', True), (' PLUS BAS.', False)], runs)
        self.assertEqual('Ł VOIR LA NOTE PLUS BAS.', seen[-1])

    def test_a_label_gets_no_final_stop_and_an_axis_letter_no_paragraph(self):
        """2026-10-29, figure of a real paper : the model added « . » to every label, and answered
        a paragraph to the axis letter « R »."""
        import docx
        source = self.tmp / 'in.docx'
        document = docx.Document()
        for text in ('Moyenne spatiale', 'R', 'Une phrase.', 'Signal'):
            document.add_paragraph(text)
        document.save(str(source))
        answers = {'Moyenne spatiale': 'Spatial averaging.', 'Une phrase.': 'A sentence.',
                   'Signal': 'The word signal designates, in this figure, the measured quantity.'}
        sent = []

        def model(self, text, *a, **k):
            sent.append(text)
            return {'ok': True, 'text': answers[text], 'cached': False}

        with mock.patch.object(translator.TranslatorService, 'translate', model):
            out = translator.translate_document(source, self.tmp / 'out.docx', 'fr', 'en')
        self.assertNotIn('R', sent)                                    # one letter : not sent
        self.assertEqual(['Spatial averaging', 'R', 'A sentence.', 'Signal'],
                         [p.text for p in docx.Document(out).paragraphs])

    def test_a_glossary_written_one_term_per_line_gives_terms_not_characters(self):
        with mock.patch.object(translator.TranslatorService, 'translate',
                               return_value={'ok': True, 'text': 'x', 'cached': False}) as call:
            translator.translate_text('Bonjour', 'fr', 'en', glossary='WAMA\n\n Lescot \n')
        self.assertEqual(['WAMA', 'Lescot'], call.call_args.kwargs['glossary'])

    def test_a_failed_translation_raises_its_reason(self):
        failing = lambda *a, **k: {'ok': False, 'error': 'modèle absent', 'cached': False}  # noqa: E731
        with mock.patch.object(translator.TranslatorService, 'translate', failing), \
                self.assertRaisesRegex(RuntimeError, 'modèle absent'):
            translator.translate_text('Bonjour', 'fr', 'en')


class TranslationIsDeclaredNotWrittenTest(SimpleTestCase):
    """The translation is declared on the schema, read by the draw and by the `codegen` role — never
    passed by hand in a glue. Since 2026-12-20 the Translator's select declares the TASK
    (`options_query.task`, `ModelTask.TRANSLATION`) instead of the speciality: a generalist with a
    note for the task may enter the draw. The speciality itself is gone since 2026-12-21."""

    def test_the_speciality_is_no_longer_a_refinement_of_the_draw(self):
        """2026-12-21 (Fabien: « si ce n'est plus utilisé et remplacé par l'alignement, oui on
        supprime ») : no schema declared it any more, the task replaced it. A schema that still
        declared it would see it dropped, like any unknown key — never passed to the selector."""
        import inspect

        from wama.common.utils import auto_model
        from wama.model_manager.services import model_selector
        self.assertNotIn('specialization', auto_model.RESOLUTION_KEYS)
        self.assertNotIn('specialization', inspect.signature(model_selector.select_model).parameters)
        with mock.patch.object(auto_model, 'catalog_field', return_value={
                'options_resolution': {'specialization': 'translation', 'voice': 'voice'}}):
            self.assertEqual({'voice': 'voice'}, auto_model.declared_resolution('translator_01'))

    def test_codegen_shows_the_translation_brick_instead_of_the_bare_llm_call(self):
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        llm_model = [{'manifest_kind': 'model', 'body': {'identity': {'model_type': 'llm'}}}]
        select = {'name': 'model', 'options_query': {'task': 'translation'}}
        man = {'body': {'params': {'schemas': {'P': [select]}}}}
        bricks = [names for _key, names in codegen._triggered(llm_model, man)]
        self.assertIn(('translate_text', 'translate_document'), bricks)
        self.assertNotIn(('chat_with_catalog_model',), bricks)
        # Counter-proof : without the declared task, the bare LLM call is what it sees.
        plain = {'body': {'params': {'schemas': {'P': [{'name': 'model'}]}}}}
        self.assertEqual([('chat_with_catalog_model',)],
                         [names for _key, names in codegen._triggered(llm_model, plain)])
        self.assertEqual({'text', 'source_language', 'target_language', 'model', 'user',
                          'glossary', 'on_chunk', 'timeout'},
                         codegen.signatures_briques()['translate_text'])

    def test_codegen_shows_the_ocr_brick_when_a_setting_follows_the_input_s_text_layer(self):
        """2026-10-29 : a switch proposed by `needs_ocr` (`Param.default_from`) means an « OCR of
        scanned pages » process — its glue is the common brick, which the role must SEE."""
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        switch = {'name': 'ocr_scanned_pages', 'type': 'toggle',
                  'default_from': {'port': 'work_file', 'property': 'needs_ocr'}}
        man = {'body': {'params': {'schemas': {'P': [switch]}}}}
        self.assertIn(('read_ocr_file',), [names for _key, names in codegen._triggered([], man)])
        plain = {'body': {'params': {'schemas': {'P': [dict(switch, default_from=None)]}}}}
        self.assertEqual([], codegen._triggered([], plain))
        self.assertEqual({'item', 'field'}, codegen.signatures_briques()['read_ocr_file'])

    def test_an_app_with_the_live_preview_is_shown_how_to_publish_it(self):
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        live = {'body': {'capabilities': {'during_preview': True}}}
        self.assertIn(('publish_partial_text', 'clear_partial'),
                      [names for _key, names in codegen._triggered([], live)])
        self.assertEqual([], codegen._triggered([], {'body': {'capabilities': {'during_preview': False}}}))
        self.assertEqual({'app_name', 'pk', 'text'}, codegen.signatures_briques()['publish_partial_text'])

    def test_an_upstream_output_read_by_a_brick_by_its_name_is_read(self):
        """2026-10-30 : the translate glue relied on `read_ocr_file(item, 'ocr_file')`; the judge
        called the OCR output « never read » — the instrument was wrong, as for `getattr` before."""
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        ocr = {'key': 'ocr', 'outputs': ['ocr_file'], 'depends_on': [], 'watched': []}
        translate = {'key': 'translate', 'outputs': ['output_file'], 'depends_on': ['ocr'],
                     'watched': []}
        glue = ("def _g(item, ctx):\n"
                "    lines = read_ocr_file(item, 'ocr_file')\n"
                "    return {'fields': {'output_file': 'x'}, 'output_ref': 'x'}\n")
        self.assertEqual([], codegen.process_checks(glue, '_g', translate, [ocr, translate]))
        ignored = glue.replace("read_ocr_file(item, 'ocr_file')", 'None')
        self.assertEqual(['sortie d\'amont jamais lue : item.ocr_file'],
                         codegen.process_checks(ignored, '_g', translate, [ocr, translate]))

    def test_a_common_process_whose_arguments_are_declared_is_rendered_not_left_as_a_hole(self):
        """The OCR process is COMMON (`pipeline_decl.COMMON_PROCESSES`, with the « Sortie »): its
        glue is RENDERED by the generator — the brick only needs the item's input field and the
        process's declared output. Three proposals of the role copied or invented the brick."""
        import json
        from pathlib import Path
        from django.conf import settings
        from wama.common.manifests.codegen.tasks_gen import render_tasks
        base = Path(settings.BASE_DIR) / 'manifests' / 'app_drafts'
        manifest = json.loads((base / 'translator.json').read_text(encoding='utf-8'))
        source, _why = render_tasks(manifest)
        ocr_glue = source.split('def _process_translate_text_task_ocr')[1].split('\ndef ')[0]
        self.assertIn("return ocr_step('source_document', 'ocr_file')(item, ctx)", ocr_glue)
        self.assertNotIn('NotImplementedError', ocr_glue)
        translate_hole = source.split('def _process_translate_text_task_translate')[1]
        self.assertIn('NotImplementedError', translate_hole.split('\ndef ')[0],
                      'translation is not common: its glue stays with the role')
        compile(source, 'tasks.py', 'exec')

    def test_the_judge_sees_what_the_first_generated_glue_invented(self):
        """2026-10-28 : the first glue generated for the Translator passed the checks with ONE
        warning out of five defects — `fields` built in a variable, an invented item attribute,
        `ctx.output_place` unpacked into three values."""
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        glue = ('def _process_t(item, ctx):\n'
                '    from wama.common.utils.document_text import ensure_text_file\n'
                '    text = item.options\n'
                '    rel, folder, name = ctx.output_place("txt", source_name=item.filename)\n'
                '    ctx.progress(5, colour="red")\n'
                '    fields = {"result_text": text, "model": "x"}\n'
                '    return {"fields": fields}\n')
        warnings = '\n'.join(codegen.controles(
            glue, '_process_t', app_id='translator_01',
            item_fields=['prompt', 'model', 'output_file'],
            settings_fields=['prompt', 'model'], item_properties=['filename'])['warnings'])
        for expected in ("['result_text']", "['options']", "réécrit un RÉGLAGE de l'utilisateur",
                         'DEUX valeurs', 'ctx.progress', "['ensure_text_file']"):
            self.assertIn(expected, warnings)
        # Counter-proof : a glue that keeps to the item and the context passes.
        sound = ('def _process_t(item, ctx):\n'
                 '    from wama.common.utils.translator import translate_document\n'
                 '    rel, path = ctx.output_place("txt", source_name=item.filename)\n'
                 '    return {"fields": {"output_file": rel}, "models": [item.model]}\n')
        self.assertEqual([], codegen.controles(
            sound, '_process_t', app_id='translator_01',
            item_fields=['prompt', 'model', 'output_file'],
            settings_fields=['prompt', 'model'], item_properties=['filename'])['warnings'])

    def test_the_judge_sees_a_mode_that_returns_nothing_and_an_emptied_input(self):
        """2026-10-28 : two task glues passed the judge while returning `'output_file': None` in
        text mode and `'source_document': None` in document mode — the declared-output check only
        ran for a pipeline of several processes."""
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        glue = ('def _process_t(item, ctx):\n'
                '    rel, path = ctx.output_place("txt", source_name="x")\n'
                '    if item.prompt:\n'
                '        return {"fields": {"output_file": None}}\n'
                '    return {"fields": {"source_document": None, "output_file": rel}}\n')
        warnings = '\n'.join(codegen.result_checks(glue, '_process_t', 'output_file',
                                                   'source_document'))
        self.assertIn("1 retour(s) sur 2 n'écrivent pas la sortie déclarée `output_file`", warnings)
        self.assertIn("réécrit l'ENTRÉE de l'élément : source_document", warnings)
        # Counter-proof : every path writes the declared output, the input is only read.
        sound = ('def _process_t(item, ctx):\n'
                 '    rel, path = ctx.output_place("txt", source_name="x")\n'
                 '    fields = {"output_file": rel}\n'
                 '    if item.prompt:\n'
                 '        return {"fields": fields}\n'
                 '    return {"fields": {"output_file": rel}}\n')
        self.assertEqual([], codegen.result_checks(sound, '_process_t', 'output_file',
                                                   'source_document'))
        # 2026-10-29 : the absolute path thrown away — the returned file is never written.
        thrown = ('def _process_t(item, ctx):\n'
                  '    rel, _ = ctx.output_place("txt", source_name="x")\n'
                  '    return {"fields": {"output_file": rel}}\n')
        self.assertIn("chemin absolu d'`ctx.output_place` est jeté",
                      '\n'.join(codegen.result_checks(thrown, '_process_t', 'output_file')))

    def test_the_matter_shows_what_an_item_property_returns_not_only_its_name(self):
        """2026-10-29 : a glue tested `item.filename is None` to pick the text mode — the property
        returns '' without a document. Its name alone did not say so."""
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        _fields, props = codegen.champs_item('ReadingItem', 'reader')
        self.assertIn('filename', props)
        bodies = codegen.property_bodies('ReadingItem', 'reader', ['filename'])
        self.assertIn('def filename(self):', bodies)
        self.assertIn('original_filename', bodies)
        # Counter-proof : an unknown model gives no matter, never an error.
        self.assertEqual('', codegen.property_bodies('NoSuchItem', 'reader', ['filename']))

    def test_the_judge_sees_an_invented_draw_domain(self):
        """2026-10-29 : two glues drew in `{'source': 'catalog', 'specialization': …}` while the
        selector declares `{'model_type': 'llm'}`."""
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        man = {'body': {'params': {'schemas': {'P': [
            {'name': 'model', 'options_source': 'catalog', 'options_query': {'model_type': 'llm'},
             'options_resolution': {'specialization': 'translation'}}]}}}}
        invented = ('def _process_t(item, ctx):\n'
                    '    key = resolve_model_choice(item.model, spec={"source": "catalog", '
                    '"specialization": "translation"}, item=item)\n')
        self.assertIn("n'est pas un domaine déclaré",
                      '\n'.join(codegen.draw_domain_checks(invented, man)))
        # Counter-proof : the declared domain, or one held in a variable, passes.
        for spec in ('{"model_type": "llm"}', 'domain'):
            sound = ('def _process_t(item, ctx):\n'
                     f'    key = resolve_model_choice(item.model, spec={spec}, item=item)\n')
            self.assertEqual([], codegen.draw_domain_checks(sound, man))

    def test_a_task_body_reads_its_settings_and_draws_its_model_like_every_app(self):
        """2026-10-29 (Fabien) : settings and draw domain « parfaitement alignés sur le
        fonctionnement des autres apps » — one preamble, composed by the MODEL flavour and handed
        to the `codegen` role, which the judge requires verbatim."""
        from wama.common.manifests.codegen import tasks_gen
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        man = {'body': {'params': {'primary': 'PARAMS_JSON', 'schemas': {'PARAMS_JSON': [
            {'name': 'model', 'options_source': 'catalog', 'options_query': {'model_type': 'llm'}}]}},
            'processing': {'model_spec': {'item': {'params_fields': ['prompt', 'model']}}}}}
        preamble = tasks_gen.declared_settings_and_draw(man)
        self.assertIn("opts = effective_settings(_SCH, posees=given)", preamble)
        # 2026-12-13 : under « auto », the model the LAUNCH retained for this select.
        self.assertIn("launch_model_choice(opts.pop('model', ''), app_id=ctx.app_id,", preamble)
        self.assertIn("spec={'model_type': 'llm'}", preamble)
        # 2026-12-07 : the select is NAMED (its declared refinements, remote models and detected
        # family reach the draw — `spec=` alone set them aside) and the launch context is passed.
        self.assertIn("field='model',", preamble)
        self.assertIn("item=item, ctx=ctx)", preamble)
        aligned ='def _process_t(item, ctx):\n' + preamble + '\n    return {"fields": {}}\n'
        self.assertEqual([], codegen.preamble_checks(aligned, '_process_t', preamble))
        # Counter-proof : the glue that read the settings its own way is caught.
        own_way = ('def _process_t(item, ctx):\n'
                   '    opts = effective_settings(PARAMS_JSON, posees={}, preset=item.quality_intent)\n'
                   '    key = resolve_model_choice(item.model, app_id=ctx.app_id, item=item)\n')
        self.assertIn('préambule COMMUN', '\n'.join(
            codegen.preamble_checks(own_way, '_process_t', preamble)))
        # The MODEL flavour composes the very same lines (one source, two readers).
        lines = tasks_gen.settings_and_draw_lines(['a'], param='m', domain={'task': 'ocr'},
                                                  app_id_expr="'reader_01'")
        self.assertEqual('    opts = effective_settings(_SCH, posees=given)', lines[5])
        self.assertIn("app_id='reader_01'", lines[6])

    def test_the_instant_hole_has_its_own_signature(self):
        from wama.common.tests.tests_dev_ai_bridge import _charger
        codegen = _charger('run_codegen')
        glue = 'def instant_result(item):\n    return item.prompt\n'
        self.assertTrue(codegen.controles(glue, 'instant_result',
                                          expected_args=('item',))['signature_ok'])
        # Counter-proof : a task body keeps its (item, ctx).
        self.assertFalse(codegen.controles('def _process_t(item):\n    pass\n',
                                           '_process_t')['signature_ok'])


class OneTranslationPathTest(SimpleTestCase):
    """Toute traduction de WAMA passe par le traducteur commun (`translator.TranslatorService`) —
    décision de Fabien du 2026-12-19 : « on ne va pas laisser 2 chemins parallèles pour la
    traduction ». Le Describer traduisait ses descriptions par Google Translate (`deep-translator`),
    hors de toute route et hors de la garde cloud du compte. Relevé par AST : aucun module de code
    n'importe une librairie de traduction automatique tierce."""

    #: Les noms d'IMPORT des librairies de traduction automatique tierces.
    THIRD_PARTY_TRANSLATORS = ('deep_translator', 'googletrans', 'argostranslate', 'deepl',
                               'libretranslatepy', 'translate')

    def test_no_code_translates_through_a_third_party_library(self):
        """The walk and the reading are the library inventory's (`library_index.code_files`, its
        import cache) : the sandbox twins — copies of their source — and the vendored engines are
        already pruned there (revérification du 2026-12-20 : this guard had its own walker)."""
        from wama.common.services import library_index
        banned = set(self.THIRD_PARTY_TRANSLATORS)
        self.assertEqual([], sorted(str(path) for path in library_index.code_files()
                                    if library_index._modules_du_fichier(path) & banned))
    # The Describer's own use (its account carried from the worker to the translator) is held in
    # its module : `describer/tests_pipeline.VideoCardRunTest` (revérification du 2026-12-20).


class _TwinCtx:
    """The task context of `task_skeleton`, reduced to what the twin's two glues use."""

    def __init__(self, item):
        self.item, self.app_id, self.said = item, 'translator_01', []

    def console(self, message):
        self.said.append(message)

    def progress(self, *args):
        pass

    def ensure_model(self, key):
        return key

    def output_place(self, ext, **_kw):
        import os
        from django.conf import settings
        rel = f'users/{self.item.user_id}/translator_01/output/{len(self.said)}_{os.getpid()}{ext}'
        absolute = os.path.join(settings.MEDIA_ROOT, rel)
        os.makedirs(os.path.dirname(absolute), exist_ok=True)
        self.said.append(rel)
        return rel, absolute


class TwinTranslatesAScanTest(TestCase):
    """The REGENERATED twin (`translator_01`, 2026-10-30) end to end, with no engine: a scan
    dropped on the card ticks the OCR switch (`default_from`), a native PDF does not, a posted
    choice wins; then its two glues — the OCR one RENDERED by the generator, the translation
    one written by the `codegen` role — rewrite the scan with the translation as real text."""

    def setUp(self):
        import tempfile
        from django.apps import apps
        from django.test import override_settings
        if not apps.is_installed('wama.translator_01'):
            self.skipTest('jumelle translator_01 absente de ce dépôt')
        self.media = tempfile.mkdtemp()
        override = override_settings(MEDIA_ROOT=self.media)
        override.enable()
        self.addCleanup(override.disable)
        self.addCleanup(shutil.rmtree, self.media, True)
        self.dir = Path(tempfile.mkdtemp(prefix='wama-twin-'))
        self.addCleanup(shutil.rmtree, self.dir, True)
        from wama.common.tests.tests_document_text import LONG, _scan_of
        self.scan, self.ocr = _scan_of(self.dir, [(72, 100, LONG), (72, 114, 'and ends here.')])
        import fitz
        with fitz.open() as pdf:
            pdf.new_page().insert_text((72, 100), LONG)
            pdf.save(str(self.dir / 'native.pdf'))
        from django.contrib.auth import get_user_model
        # Une jumelle ne s'ouvre qu'à son créateur, aux développeurs et aux administrateurs.
        self.user = get_user_model().objects.create_superuser('twin_scan', 'twin@x.fr', 'x')
        self.client.force_login(self.user)

    def _drop(self, path, **post):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from wama.translator_01.models import TranslatorText
        upload = SimpleUploadedFile(path.name, path.read_bytes(), 'application/pdf')
        # The file under its PORT id, as the card posts it (`received_port`, 2026-11-26) — not
        # under the model field it fills. Its text to translate, typed or given (`work_text`,
        # 2026-12-01).
        response = self.client.post('/translator_01/upload/', {'work_text': upload, **post})
        self.assertEqual(200, response.status_code, response.content[:300])
        return TranslatorText.objects.get(pk=response.json()['id'])

    def test_the_switch_follows_the_dropped_file_and_a_posted_choice_wins(self):
        self.assertIs(True, self._drop(self.scan).ocr_scanned_pages)
        self.assertIs(False, self._drop(self.dir / 'native.pdf').ocr_scanned_pages)
        self.assertIs(False, self._drop(self.scan, ocr_scanned_pages='false').ocr_scanned_pages)

    def test_the_two_glues_rewrite_the_scan_with_the_translation(self):
        from types import SimpleNamespace
        import fitz
        from wama.translator_01 import tasks
        item = self._drop(self.scan, target_language='fr')
        engine = SimpleNamespace(read_lines=lambda path: [self.ocr[0]])
        with mock.patch('wama.common.services.ocr_process.positioned_ocr_keys',
                        return_value=['reader:doctr']), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           return_value='reader:doctr'), \
                mock.patch('wama.common.backends.manager.backend_instance_for_key',
                           return_value=engine):
            ocr = tasks._process_translate_text_task_ocr(item, _TwinCtx(item))
        item.ocr_file = ocr['fields']['ocr_file']
        item.save(update_fields=['ocr_file'])

        def fake(self, text, *args, **kwargs):
            return {'ok': True, 'text': 'TRADUIT ' + text.split()[0]}
        with mock.patch('wama.common.utils.translator.TranslatorService.translate', fake), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice',
                           return_value='ollama:translategemma:12b'):
            result = tasks._process_translate_text_task_translate(item, _TwinCtx(item))
        with fitz.open(str(Path(self.media) / result['fields']['output_file'])) as pdf:
            self.assertIn('TRADUIT The', pdf[0].get_text())
