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
  5. depuis le 2026-12-14, un modèle DISTANT tiré bascule aussi (`_wider_model`, relais dit).
"""
import json
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase

from wama.common.services import assistant_engine
from wama.common.services.assistant_engine import (
    TOOL_RESULT_CHARS, _bounded_payload, _tool_result_message,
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


class ContextRoutingInTheLoopTest(TestCase):

    def test_the_window_is_read_once_and_nothing_is_selected_below_it(self):
        window = mock.Mock(return_value=10 ** 9)
        route = mock.Mock(side_effect=lambda model, messages: model)
        _turn({'ok': True}, tool_calls=3, _safe_char_limit=window,
              _route_model_by_context=route)
        self.assertEqual(1, window.call_count)        # une lecture pour le modèle du tour
        self.assertEqual(1, route.call_count)         # celle du départ, aucune dans la boucle

    @staticmethod
    def _routing_after_a_tool(target):
        """La sélection propose `target` dès qu'un résultat d'outil est dans le contexte — le
        départ du tour (prompt système seul) garde le modèle demandé."""
        def route(model, messages):
            grown = any(m['content'].startswith('Résultat du tool') for m in messages)
            return target if grown else model
        return route

    def test_an_overflowing_context_switches_to_a_larger_window(self):
        windows = {'small': 1, 'big': 10 ** 9}          # 'small' déborde dès le premier résultat
        _, _, models = _turn({'text': 'x' * 5_000}, tool_calls=2, model='small',
                             _safe_char_limit=lambda model: windows[model],
                             _route_model_by_context=self._routing_after_a_tool('big'))
        self.assertEqual(['small', 'big', 'big'], models)

    def test_it_never_switches_to_a_smaller_window(self):
        windows = {'small': 1, 'tiny': 0}
        _, _, models = _turn({'text': 'x' * 5_000}, tool_calls=2, model='small',
                             _safe_char_limit=lambda model: windows[model],
                             _route_model_by_context=self._routing_after_a_tool('tiny'))
        self.assertEqual(['small', 'small', 'small'], models)


class RemoteWindowRelayTest(TestCase):
    """2026-12-14 : la bascule de fenêtre vaut aussi pour un DISTANT — décidée « en local et sur le
    cloud » le 2026-09-23, livrée sous `if local` seulement. Un modèle distant TIRÉ dont la fenêtre
    publiée ne tient plus la conversation passe au relais que le tirage rejoué désigne
    (`_wider_model`) ; contre-épreuves : un modèle CHOISI ne bascule pas seul, une fenêtre inconnue
    ne fait rien supposer."""

    def _remote(self, *, drawn=True, window=1, wider=('albert', 'big'), tool_calls=1):
        wider_model = mock.Mock(side_effect=wider if isinstance(wider, list) else None,
                                return_value=None if isinstance(wider, list) else wider)
        windows = {'albert:small': window, 'albert:big': 10 ** 9}
        result, _, models = _turn({'text': 'x' * 5_000}, tool_calls=tool_calls, model='small',
                                  provider='albert', _turn_is_drawn=mock.Mock(return_value=drawn),
                                  _window_chars=lambda key, **k: windows.get(key),
                                  _wider_model=wider_model)
        return result, models, wider_model

    def test_a_drawn_remote_model_too_small_from_the_start_is_relayed_and_says_so(self):
        result, models, _ = self._remote()
        self.assertEqual(['big', 'big'], models)
        self.assertIn('relais', result['model'])
        self.assertIn('trop longue pour sa fenêtre', result['model'])

    def test_the_window_is_judged_again_after_each_tool_result(self):
        # Pas de relais possible au départ, un au premier résultat d'outil.
        _, models, wider_model = self._remote(wider=[None, ('albert', 'big')], tool_calls=2)
        self.assertEqual(['small', 'big', 'big'], models)
        self.assertEqual(2, wider_model.call_count)

    def test_a_chosen_remote_model_does_not_switch_by_itself(self):
        _, models, wider_model = self._remote(drawn=False)
        self.assertEqual(['small', 'small'], models)
        wider_model.assert_not_called()

    def test_an_unknown_window_assumes_nothing(self):
        _, models, wider_model = self._remote(window=None)
        self.assertEqual(['small', 'small'], models)
        wider_model.assert_not_called()

    def test_the_wider_draw_keeps_only_models_whose_window_holds_the_conversation(self):
        """`_wider_model` rejoue le tirage du tour sur le lot outillé, borné aux fenêtres connues qui
        tiennent : ni le modèle du tour, ni une fenêtre inconnue ou trop petite.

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
        self.assertEqual(('albert', 'big'), relay)
        self.assertEqual(['albert:big'], draw.call_args.kwargs['candidates'])
