"""
Un résultat d'outil renvoyé au MODÈLE est borné, et la bascule de modèle est jugée DANS la boucle
(`WAMA_HARNESS §9` chantier 1, 2026-10-28).

LE DÉFAUT. La boucle réinjectait chaque résultat ENTIER (`get_item_detail` d'une transcription :
61 642 caractères mesurés le 22/09), renvoyé à chaque itération suivante ; et la fenêtre du modèle
n'était jugée qu'au départ du tour, jamais après ce que la boucle ajoutait.

CE QUE CETTE GARDE TIENT :
  1. un résultat au-delà de `TOOL_RESULT_CHARS` est borné EN LE DISANT (taille d'origine), début
     ET fin gardés — la fin porte `truncated`/`total_chars` de `get_item_result` ;
  2. un résultat sous le budget passe octet pour octet (contre-épreuve) ;
  3. la trace `tool_steps` et l'étape diffusée gardent l'intégral (tranché le 23/09) ;
  4. la fenêtre est jugée après chaque résultat, lue UNE fois par modèle et par tour, et la
     bascule ne va jamais vers une fenêtre plus petite ;
  5. un modèle TIRÉ bascule, local ou distant (`_wider_model`, relais dit) ; un modèle CHOISI
     reste le même (2026-12-24, `WindowRelayTest`).
"""
import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from wama.common.services import assistant_engine
from wama.common.services.assistant_engine import (
    DELEGATE_TOOL, TOOL_RESULT_CHARS, _bounded_payload, _tool_result_message,
)

CALL = '{"tool": "get_item_detail", "args": {"app": "transcriber", "pk": 1}}'


def _turn(tool_result, *, tool_calls=1, model='m', on_event=None, provider='ollama', **patches):
    """Un tour (local par défaut) : `tool_calls` appels d'outil puis une réponse. Rend (résultat, messages vus
    par le modèle à chaque appel, modèle de chaque appel)."""
    seen, models = [], []

    def llm(messages, llm_model, *a, **k):
        seen.append([dict(m) for m in messages])        # la liste continue d'évoluer : copier
        models.append(llm_model)
        return (CALL if len(seen) <= tool_calls else 'Voici le détail.'), {}

    user = User.objects.create(username=f'budget_{User.objects.count()}')
    with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm), \
            mock.patch('wama.tool_api.execute_tool', return_value=tool_result):
        if patches:
            with mock.patch.multiple(assistant_engine, **patches):
                result = assistant_engine.run_assistant_turn(
                    user, 'détail de ma transcription', provider=provider, model=model,
                    on_event=on_event)
        else:
            result = assistant_engine.run_assistant_turn(
                user, 'détail de ma transcription', provider=provider, model=model,
                on_event=on_event)
    return result, seen, models


def _tool_message(seen):
    """Le résultat d'outil tel que le modèle l'a lu à l'appel suivant."""
    return seen[1][-1]['content']


class ToolResultBudgetTest(TestCase):

    def test_a_short_result_passes_byte_for_byte(self):
        small = {'id': 1, 'text': 'bonjour ' * 60}
        _, seen, _ = _turn(small)
        expected = f"Résultat du tool get_item_detail : {json.dumps(small, ensure_ascii=False)}"
        self.assertEqual(expected, _tool_message(seen))

    def test_a_large_result_is_bounded_and_says_so(self):
        big = {'id': 1, 'text': 'é' * 200_000}
        _, seen, _ = _turn(big)
        message = _tool_message(seen)
        self.assertLess(len(message), TOOL_RESULT_CHARS + 400)
        self.assertIn('tronqué', message)
        self.assertIn(str(len(json.dumps(big, ensure_ascii=False))), message)   # taille d'origine

    def test_the_end_of_a_bounded_result_is_kept(self):
        # La forme réelle de `get_item_result` : le drapeau de troncature vit en FIN de dict.
        big = {'text': 'x' * 100_000, 'truncated': True, 'total_chars': 123456}
        _, seen, _ = _turn(big)
        message = _tool_message(seen)
        self.assertIn('"truncated": true', message)
        self.assertIn('"total_chars": 123456', message)

    def test_the_threshold_is_exact(self):
        at_budget = 'a' * TOOL_RESULT_CHARS
        self.assertEqual(at_budget, _bounded_payload(at_budget, TOOL_RESULT_CHARS))
        self.assertIn('tronqué', _bounded_payload(at_budget + 'a', TOOL_RESULT_CHARS))

    def test_the_trace_and_the_streamed_step_keep_the_full_result(self):
        big = {'id': 1, 'text': 'x' * 200_000}
        events = []
        result, _, _ = _turn(big, on_event=events.append)
        self.assertEqual(big, result['tool_steps'][0]['result'])
        steps = [e['step'] for e in events if e.get('type') == 'step']
        self.assertEqual(big, steps[0]['result'])

    def test_the_history_keeps_its_plain_cut(self):
        # L'historique resservi n'annonce rien : à 600 caractères l'en-tête en mangerait le tiers.
        message = _tool_result_message('t', {'blob': 'x' * 5000}, limit=600)
        self.assertNotIn('tronqué', message['content'])
        self.assertTrue(message['content'].endswith('…'))
        # Une vague de sous-agents dit, après sa coupe, que ses rapports se rendent ENTIERS en
        # fichier (2026-12-25, discussion n° 52 : crus perdus, le concile était relancé).
        wave = _tool_result_message(DELEGATE_TOOL, {'reports': [{'report': 'x' * 5000}]}, limit=600)
        self.assertIn("make_document(source='reports')", wave['content'])
        self.assertIn('caractères au fil', wave['content'])
        self.assertLess(len(wave['content']), 900)


class WindowRelayTest(TestCase):
    """La bascule de fenêtre, UNE règle pour un modèle local et un distant (`_window_relay`) : un
    modèle TIRÉ dont la fenêtre connue ne tient plus la conversation passe au relais que le tirage
    rejoué désigne (`_wider_model`), en le disant ; contre-épreuves : un modèle CHOISI reste le même,
    une fenêtre inconnue ne fait rien supposer.

    Historique : le 2026-12-14 pour un distant (décidée « en local et sur le cloud » le 2026-09-23,
    livrée sous `if local` seulement). Le 2026-12-24 pour un local (Fabien : « un modèle choisi
    manuellement, quel qu'il soit, doit rester le même ; seule la bascule de relais distants/local
    est permise ») : sa bascule propre (`_route_model_by_context`, R321) changeait aussi un modèle
    CHOISI, sans le dire, pour « le meilleur » du catalogue sans regarder sa fenêtre."""

    #: Le fournisseur du tour → la source de ses clés de catalogue.
    PROVIDERS = {'albert': 'albert', 'ollama': 'ollama'}

    def _turn(self, provider, *, drawn=True, window=1, wider=True, tool_calls=1, needed=None):
        source = self.PROVIDERS[provider]
        relay = (provider, 'big')
        if wider is True:
            wider = relay
        elif isinstance(wider, list):
            wider = [relay if w else None for w in wider]
        wider_model = mock.Mock(side_effect=wider if isinstance(wider, list) else None,
                                return_value=None if isinstance(wider, list) else wider)
        windows = {f'{source}:small': window, f'{source}:big': 10 ** 9}
        read = mock.Mock(side_effect=lambda key, **k: windows.get(key))
        # `needed` : la taille de la conversation, quand le test la veut démesurée.
        size = {'_context_chars': mock.Mock(return_value=needed)} if needed else {}
        result, _, models = _turn({'text': 'x' * 5_000}, tool_calls=tool_calls, model='small',
                                  provider=provider, _turn_is_drawn=mock.Mock(return_value=drawn),
                                  _window_chars=read, _wider_model=wider_model, **size)
        return result, models, wider_model, read

    def test_a_drawn_model_too_small_from_the_start_is_relayed_and_says_so(self):
        for provider in self.PROVIDERS:
            with self.subTest(provider=provider):
                result, models, _, _ = self._turn(provider)
                self.assertEqual(['big', 'big'], models)
                self.assertIn('relais', result['model'])
                self.assertIn('trop longue pour sa fenêtre', result['model'])

    def test_the_window_is_judged_again_after_each_tool_result(self):
        # Pas de relais possible au départ, un au premier résultat d'outil.
        for provider in self.PROVIDERS:
            with self.subTest(provider=provider):
                _, models, wider_model, _ = self._turn(provider, wider=[False, True], tool_calls=2)
                self.assertEqual(['small', 'big', 'big'], models)
                self.assertEqual(2, wider_model.call_count)

    def test_a_chosen_model_stays_the_same_local_or_remote(self):
        for provider in self.PROVIDERS:
            with self.subTest(provider=provider):
                _, models, wider_model, _ = self._turn(provider, drawn=False, tool_calls=2)
                self.assertEqual(['small', 'small', 'small'], models)
                wider_model.assert_not_called()

    def test_an_unknown_window_assumes_nothing(self):
        # Une conversation démesurée : aucune fenêtre SUPPOSÉE ne la tiendrait (l'ancien repli de
        # 120 000 caractères, R321 — contre-épreuve du 2026-12-24, aveugle sur 5 000 caractères).
        for provider in self.PROVIDERS:
            with self.subTest(provider=provider):
                _, models, wider_model, _ = self._turn(provider, window=None, needed=10 ** 12)
                self.assertEqual(['small', 'small'], models)
                wider_model.assert_not_called()

    def test_the_window_is_read_once_per_model_and_turn(self):
        for provider in self.PROVIDERS:
            with self.subTest(provider=provider):
                _, models, wider_model, read = self._turn(provider, window=10 ** 9, tool_calls=3)
                self.assertEqual(['small'] * 4, models)
                self.assertEqual(1, read.call_count)
                wider_model.assert_not_called()

    def test_a_refusal_for_length_is_relayed_even_when_only_the_tools_overflow(self):
        """2026-12-25, thread 79: the conversation alone fitted, not with the 256 declared tools; ILaaS
        answered a BARE 400, the thread kept its model and every later turn failed the same way.
        Same evening: the declared tools count in the judgement made BEFORE sending, so a known window
        that cannot hold them is never asked; the refusal is still read when the window is unknown."""
        def turn(refusal, *, drawn=True, window=10 ** 5, tools=10 ** 6):
            asked = []

            def llm(messages, llm_model, *a, **k):
                asked.append(llm_model)
                return (None, {'error': 'refus', 'status': 502, **refusal}) if llm_model == 'small' else ('Voici.', {})
            wider = mock.Mock(return_value=('albert', 'big'))
            with mock.patch.multiple(assistant_engine, _native_tool_specs=mock.Mock(
                    return_value=[{'type': 'function', 'function': {'name': 'x' * tools}}]),
                    _failover_target=mock.Mock(return_value=None)):
                result, _, _ = _turn({}, tool_calls=0, model='small', provider='albert', _llm_call=llm,
                                     _turn_is_drawn=mock.Mock(return_value=drawn), _wider_model=wider,
                                     _context_chars=mock.Mock(return_value=50),
                                     _window_chars=mock.Mock(side_effect=lambda key, **k: (
                                         window if key == 'albert:small' else 10 ** 9)))
            return asked, result, wider
        for refusal in ({'bad_request': True}, {'too_long': True}):
            with self.subTest(refusal=refusal):
                asked, result, wider = turn(refusal)
                self.assertEqual(['big'], asked, 'judged before sending')
                self.assertIn('trop longue pour sa fenêtre', result['model'])
                self.assertGreater(wider.call_args.args[2], 10 ** 6, 'the tools count in what must hold')
        self.assertEqual(['small', 'big'], turn({'too_long': True}, window=None)[0], 'the provider said it')
        # Counter-cases: a 400 the size does not explain, an unknown window, a chosen model, another failure.
        for name, asked in (('small enough', turn({'bad_request': True}, tools=10)[0]),
                            ('unknown window', turn({'bad_request': True}, window=None)[0]),
                            ('chosen', turn({'too_long': True}, drawn=False)[0]),
                            ('other', turn({}, tools=10)[0])):
            with self.subTest(name=name):
                self.assertNotIn('big', asked)

    def test_the_wider_draw_keeps_only_models_whose_window_holds_the_conversation(self):
        """`_wider_model` rejoue le tirage du tour sur le lot outillé, borné aux fenêtres connues qui
        tiennent : ni le modèle du tour, ni une fenêtre inconnue ou trop petite. Sans compte (le
        système, 2026-12-24), le même relais, sur ce que ses clés d'instance partagées ouvrent.

        Mis à jour le 2026-12-21 : le lot du tour est celui qui RÉPOND sans attendre
        (`development_models.responsive_lot`, décisions de Fabien du 2026-10-14 et du 2026-12-21) —
        un distant admis passe avant tout local à charger, donc `ollama:local-big`, ni chargé ni
        résident, n'entre plus au relais quand `albert:big` est admis."""
        user = User.objects.create(username='wider_draw')
        windows = {'albert:small': 10, 'albert:big': 10 ** 6, 'ilaas:unknown': None,
                   'ollama:local-big': 10 ** 6}
        draw = mock.Mock(return_value='albert:big')
        with mock.patch('wama.common.services.development_models.agent_candidates',
                        return_value=list(windows)), \
                mock.patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                           return_value={'albert:small', 'albert:big', 'ilaas:unknown'}), \
                mock.patch('wama.common.utils.auto_model.resolve_model_choice', draw), \
                mock.patch.object(assistant_engine, '_window_chars',
                                  side_effect=lambda key, **k: windows.get(key)):
            relay = assistant_engine._wider_model(user, 'albert:small', 5_000)
            self.assertEqual(['albert:big'], draw.call_args.kwargs['candidates'])
            self.assertEqual(('albert', 'big'),
                             assistant_engine._wider_model(None, 'albert:small', 5_000))
        self.assertEqual(('albert', 'big'), relay)
        self.assertEqual(['albert:big'], draw.call_args.kwargs['candidates'])
