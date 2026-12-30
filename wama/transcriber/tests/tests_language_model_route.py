"""The transcriber asks the ROUTE for the model its language probe listens with (2026-11-02) —
Whisper tiny, a catalogue row of its own (`spoken_language.MODEL_KEY`), which NeMo also hears
passage by passage. It used to be fetched by name at first use, with no row. And the first-draft
utilities of `utils/model_config.py` are gone (no caller — REMOVAL_LEDGER).

⚠ Identifiants en anglais ; commentaires et docstrings en français. Aucun modèle chargé.
"""
from types import SimpleNamespace
from unittest import mock

from django.test import SimpleTestCase

from wama.common.utils import spoken_language
from wama.transcriber import workers


class LanguageProbeAsksTheRouteTest(SimpleTestCase):

    def _plan(self, mode='auto', cap=30, ensure=None, drawn='', designated='auto'):
        """`drawn` : ce que rend le tirage commun (`model_for_task` — '' : aucun modèle de la
        tâche installé)."""
        steps = []
        card = SimpleNamespace(language_mode=mode, user_id=None, duration_seconds=60,
                               language_model=designated)
        backend = SimpleNamespace(max_audio_seconds=cap)

        def probe(path, duration, model_key=None):
            steps.append(f'probe {model_key}')
            return [('fr', 0.9), ('fr', 0.9)]
        with mock.patch.object(spoken_language, 'probe_languages', side_effect=probe), \
                mock.patch('wama.common.utils.auto_model.model_for_task',
                           return_value=drawn) as self.draw, \
                mock.patch.object(workers, '_console'):
            plan = workers._language_plan(card, 'x.wav', backend,
                                          ensure_model=ensure or steps.append)
        return plan, steps

    def test_the_language_model_is_asked_before_the_probe_listens(self):
        plan, steps = self._plan()
        key = spoken_language.MODEL_KEY
        self.assertEqual([key, f'probe {key}'], steps)
        self.assertEqual(('single', 'fr', 'fr'), plan)

    def test_the_probe_listens_with_the_model_the_card_designates(self):
        """2026-12-14 (`ROUTE §10.6` 5.5) : the probe's model is drawn by its TASK — Whisper tiny
        was named in the probe. The card's select is what the draw receives."""
        other = 'huggingface:org/other-language-id'
        plan, steps = self._plan(drawn=other, designated=other)
        self.assertEqual([other, f'probe {other}'], steps)
        self.assertEqual(('language-identification', other, 'language_model'),
                         (self.draw.call_args.args[0], self.draw.call_args.args[1],
                          self.draw.call_args.kwargs['field']))

    def test_a_refused_installation_is_a_failed_probe_not_a_failed_card(self):
        from wama.common.utils.model_readiness import ModelInstallRefused

        def refuse(key):
            raise ModelInstallRefused('espace disque insuffisant')
        plan, steps = self._plan(ensure=refuse)
        self.assertEqual([], steps, 'nothing listens without its model')
        self.assertEqual(('single', None, None), plan)

    def test_waiting_for_the_installation_is_never_swallowed_by_the_probe(self):
        """`ServiceNotReady` (the task waits, its worker freed) must reach the skeleton."""
        from wama.common.utils.task_skeleton import ServiceNotReady

        def wait(key):
            raise ServiceNotReady('installation en cours')
        with self.assertRaises(ServiceNotReady):
            self._plan(ensure=wait)

    def test_a_listening_without_a_card_gets_the_same_plan(self):
        """2026-12-24 : the plan no longer needs a card (`language_plan`) — the composer's lyrics
        are heard through it, on the model the probe had before the card's select."""
        steps, said = [], []
        backend = SimpleNamespace(max_audio_seconds=30)

        def probe(path, duration, model_key=None):
            steps.append(f'probe {model_key} {duration}')
            return [('en', 0.49), ('fr', 0.9), ('fr', 0.9), ('fr', 0.95)]
        with mock.patch.object(spoken_language, 'probe_languages', side_effect=probe):
            plan = workers.language_plan('song.mp3', backend, duration=221.5,
                                         ensure_model=steps.append,
                                         say=lambda text, level=None: said.append(text))
        key = spoken_language.MODEL_KEY
        self.assertEqual([key, f'probe {key} 221.5'], steps)
        self.assertEqual(('single', 'fr', 'fr'), plan, 'an unsure window of the intro does not vote')
        self.assertEqual([], said)

    def test_a_remote_model_is_not_said_to_follow_each_passage(self):
        """2026-12-30 : it keeps its long block (each pass is a call counted to its quota)."""
        for engine, promised in (('', True), ('albert', False)):
            said = []
            with mock.patch.object(spoken_language, 'probe_languages',
                                   return_value=[('en', 0.95), ('fr', 0.95)] * 2):
                plan = workers.language_plan(
                    'talk.mp3', SimpleNamespace(max_audio_seconds=1500, ENGINE=engine), duration=300.0,
                    say=lambda text, level=None: said.append(text))
            self.assertEqual('multi', plan[0])
            self.assertEqual(promised, 'dans la sienne' in said[0], said)

    def test_every_listening_of_a_task_gets_the_plan_whisper_included(self):
        """2026-12-30 : outside the transcriber, only a bounded engine asked for the plan — Whisper kept one
        language of a mixed audio. Without a task (`ctx`) or with a given language : as before."""
        from wama.common.utils import whisper_utils
        ctx = SimpleNamespace(ensure_model=lambda key: None, console=lambda text, level=None: None,
                              check_current=mock.Mock(), unusual_pace=False)
        engine = mock.Mock(max_audio_seconds=None)
        with mock.patch('wama.transcriber.backends.manager.get_backend', return_value=engine), \
                mock.patch('wama.transcriber.backends.manager.TranscriberBackendManager.model_for_request',
                           return_value=''), \
                mock.patch.object(workers, 'language_plan', return_value=('multi', None, 'fr')), \
                mock.patch.object(workers, '_transcribe_maybe_chunked') as heard:
            heard.return_value = mock.Mock(success=True, segments=[], text='x', language='fr',
                                           by_sentence=True)
            for key in (None, 'transcriber:whisper'):
                for given, planned in (({'ctx': ctx}, True), ({}, False),
                                       ({'ctx': ctx, 'language': 'en'}, False)):
                    whisper_utils.transcribe_audio('talk.mp3', model_key=key, duration=60.0, **given)
                    self.assertEqual(planned, 'multilingual' in heard.call_args.args[3], (key, given))
            self.assertTrue(ctx.unusual_pace, 'a listening cut by sentence teaches no speed')
            whisper_utils.transcribe_audio('talk.mp3', duration=60.0, ctx=ctx)
            heard.call_args.args[3]['progress_callback'](0.5)
            ctx.check_current.assert_called_once_with()

    def test_every_listening_in_the_code_gives_its_task(self):
        """2026-12-30 : an app that forgot its `ctx` kept one language of a mixed audio, said nowhere."""
        import ast
        import re
        from pathlib import Path

        from django.conf import settings
        silent, seen = [], 0
        for root in ('wama', 'wama_lab', 'wama_data'):
            for path in (Path(settings.BASE_DIR) / root).rglob('*.py'):
                parts = path.parts
                if 'vendor' in parts or 'tests' in path.name or any(re.search(r'_\d\d$', p) for p in parts):
                    continue
                source = path.read_text(encoding='utf-8', errors='replace')
                if 'transcribe_audio' not in source or path.name == 'whisper_utils.py':
                    continue
                aliases = {'transcribe_audio'} | set(re.findall(r'transcribe_audio as (\w+)', source))
                for node in ast.walk(ast.parse(source)):
                    if isinstance(node, ast.Call) and getattr(node.func, 'id', '') in aliases:
                        seen += 1
                        if 'ctx' not in {k.arg for k in node.keywords}:
                            silent.append(f'{path.name}:{node.lineno}')
        self.assertEqual([], silent)
        self.assertGreater(seen, 3, 'the callers are read')

    def test_the_plan_reaches_the_engine_as_its_options(self):
        self.assertEqual({'language': 'fr'}, workers.language_options(('single', 'fr', 'fr')))
        self.assertEqual({'fallback_language': 'fr'}, workers.language_options(('single', None, 'fr')))
        self.assertEqual({'multilingual': True, 'fallback_language': 'fr'},
                         workers.language_options(('multi', None, 'fr')))
        self.assertEqual({}, workers.language_options(('single', None, None)))

    def test_counter_proof_no_probe_no_ask(self):
        """Whisper in « multi » decides alone, window by window: nothing to ask."""
        plan, steps = self._plan(mode='multi', cap=None)
        self.assertEqual([], steps)
        self.assertEqual(('multi', None, None), plan)


class FirstDraftUtilitiesAreGoneTest(SimpleTestCase):

    def test_the_uncalled_utilities_and_their_environment_variable_are_gone(self):
        from wama.transcriber.utils import model_config
        for name in ('load_whisper_model', 'setup_model_environment', 'get_model_info',
                     'list_available_models', 'get_whisper_download_root', 'DEFAULT_MODEL',
                     'WHISPER_DIR'):
            with self.subTest(name=name):
                self.assertFalse(hasattr(model_config, name))
        self.assertIn('whisper', model_config.TRANSCRIBER_MODELS, 'the declarations stay')
