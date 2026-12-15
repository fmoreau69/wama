"""
Le curseur Rapide ↔ Qualité de l'assistant vaut pour les tâches qu'il lance (2026-09-22,
décision de Fabien : « l'utilisateur règle une fois le curseur et demande ses tâches à
l'assistant, qui applique le niveau demandé — en le rendant explicite »).

⚠ CE QUE CES GARDES PROTÈGENT :
  1. l'appel d'un outil `add_to_<app>` reçoit le curseur de l'assistant AVANT le dépôt, et le
     résultat DIT le niveau relu sur l'élément (`quality_intent`, `quality_level`) ;
  2. frontière voulue : seules les apps dont le champ s'appelle `quality_intent` sont relayées —
     l'anonymizer (`precision_level`) ne l'est pas ;
  3. un résultat en erreur, sans `item_id`, ou l'élément d'un autre compte : rien n'est touché ;
  4. la boucle de l'assistant pose le niveau dans l'appel, pas la porte `execute_tool` ;
  5. (2026-12-15) le niveau passe par le DÉPÔT, comme la position que poste la card : la naissance
     l'étale sous les réglages fins donnés (l'encodage du converter, `effect_source`) — poser
     après coup la colonne seule laissait l'encodage à la naissance, et la ⚙ réétalait tout par-dessus
     une qualité donnée ; un niveau DONNÉ à l'outil reste.
"""
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase

from wama.common.services import assistant_engine
from wama.common.utils.user_settings import save_user_app_settings
from wama.composer.models import ComposerGeneration
from wama.tool_api import relay_quality_intent

USAGE = {'input_tokens': 0, 'output_tokens': 0}


class QualityRelayTest(TestCase):

    def setUp(self):
        self.user = get_user_model().objects.create_user('relay_user', password='x')
        save_user_app_settings(self.user, 'assistant', {'quality_intent': 85})

    def _generation(self, user=None, **fields):
        return ComposerGeneration.objects.create(user=user or self.user, prompt='p', **fields)

    def test_every_relayed_add_call_receives_the_assistant_level_unless_one_is_given(self):
        """Read on the declarations, every app : an `add_to_<app>` whose slider is `quality_intent`
        in every domain gets the assistant's level in its CALL, before the deposit — which spreads
        it under the fine settings the call gives (`tests_birth_settings`, « the fine setting
        wins »). A level given to the tool is the user's request : it stays."""
        from wama.common.utils.auto_model import intent_field_for
        from wama.tool_api import TOOL_REGISTRY, _relayed_app, quality_intent_args, tool_role
        adds = [name for name in TOOL_REGISTRY if tool_role(name) == 'add']
        relayed = [name for name in adds if _relayed_app(name)]
        self.assertTrue(relayed)
        for name in relayed:
            with self.subTest(tool=name):
                self.assertEqual({'quality': 70, 'quality_intent': 85},
                                 quality_intent_args(self.user, name, {'quality': 70}))
                self.assertEqual({'quality_intent': 15},
                                 quality_intent_args(self.user, name, {'quality_intent': 15}))
        for name in adds:
            app = name[len('add_to_'):]
            if intent_field_for(app) != 'quality_intent':
                with self.subTest(other_slider=name):
                    self.assertEqual({}, quality_intent_args(self.user, name, {}))
        self.assertEqual({}, quality_intent_args(self.user, 'start_' + relayed[0][len('add_to_'):], {}))

    def test_the_result_says_the_level_read_on_the_element(self):
        gen = self._generation(quality_intent=85)
        result = relay_quality_intent(self.user, 'add_to_composer', {'item_id': gen.pk})
        self.assertEqual((85, 'Qualité'), (result['quality_intent'], result['quality_level']))
        # Read back, never copied from the call : the element holds 15, the result says 15.
        gen = self._generation(quality_intent=15)
        result = relay_quality_intent(self.user, 'add_to_composer', {'item_id': gen.pk},
                                      {'quality_intent': 85})
        self.assertEqual((15, 'Rapide'), (result['quality_intent'], result['quality_level']))

    def test_an_app_whose_slider_has_another_name_is_not_relayed(self):
        with mock.patch('wama.common.utils.auto_model.intent_field_for', return_value='precision_level'):
            result = relay_quality_intent(self.user, 'add_to_anonymizer', {'item_id': 1, 'media_id': 1})
        self.assertNotIn('quality_level', result)

    def test_errors_missing_ids_and_foreign_items_are_left_alone(self):
        self.assertNotIn('quality_level',
                         relay_quality_intent(self.user, 'add_to_composer', {'error': 'x', 'item_id': 1}))
        self.assertNotIn('quality_level', relay_quality_intent(self.user, 'add_to_composer', {'ok': 1}))
        other = get_user_model().objects.create_user('relay_other', password='x')
        gen = self._generation(user=other, quality_intent=40)
        self.assertNotIn('quality_level',
                         relay_quality_intent(self.user, 'add_to_composer', {'item_id': gen.pk}))

    def test_the_assistant_loop_gives_the_level_to_the_call_and_says_it(self):
        gen = self._generation(quality_intent=85)
        calls = []

        def run(name, args, *a, **k):
            calls.append(args)
            return {'item_id': gen.pk, 'status': 'ok'}

        def llm(messages, *a, **k):
            if len(messages) == 2:
                return ('{"tool": "add_to_composer", "args": {"prompt": "p"}}', USAGE)
            return 'lancé', USAGE
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm), \
             mock.patch('wama.tool_api.execute_tool', side_effect=run):
            result = assistant_engine.run_assistant_turn(self.user, 'compose', provider='wama-dev-ai',
                                                         model='x', history=[])
        self.assertEqual([{'prompt': 'p', 'quality_intent': 85}], calls)
        step, = result['tool_steps']
        self.assertEqual('Qualité', step['result']['quality_level'])
        # Explicite pour le modèle : la règle du prompt nomme `quality_level`.
        self.assertIn('quality_level', assistant_engine.WAMA_TOOLS_PROMPT)
