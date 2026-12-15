"""
Le curseur Rapide ↔ Qualité de l'assistant vaut pour les tâches qu'il lance (2026-09-22,
décision de Fabien : « l'utilisateur règle une fois le curseur et demande ses tâches à
l'assistant, qui applique le niveau demandé — en le rendant explicite »).

⚠ CE QUE CES GARDES PROTÈGENT :
  1. un élément créé par un outil `add_to_<app>` reçoit le curseur de l'assistant, et le résultat
     le DIT (`quality_intent`, `quality_level`) ;
  2. frontière voulue : seules les apps dont le champ s'appelle `quality_intent` sont relayées —
     l'anonymizer (`precision_level`) ne l'est pas ;
  3. un résultat en erreur, sans `item_id`, ou l'élément d'un autre compte : rien n'est touché ;
  4. la boucle de l'assistant applique le relais après l'outil, pas la porte `execute_tool` ;
  5. (2026-12-15) le niveau se pose par le geste ⚙ de la card : un curseur qui ÉCRIT des réglages
     (`Param.effect_source`, l'encodage du converter) les écrit — la colonne seule laissait
     l'encodage à la position de naissance ; et un niveau DONNÉ à l'outil reste, le résultat le dit.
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

    def _generation(self, user=None):
        return ComposerGeneration.objects.create(user=user or self.user, prompt='p')

    def test_a_created_item_receives_the_assistant_slider_and_the_result_says_so(self):
        gen = self._generation()
        result = relay_quality_intent(self.user, 'add_to_composer', {'item_id': gen.pk})
        gen.refresh_from_db()
        self.assertEqual(85, gen.quality_intent)
        self.assertEqual(85, result['quality_intent'])
        self.assertEqual('Qualité', result['quality_level'])

    def test_an_app_whose_slider_has_another_name_is_not_relayed(self):
        with mock.patch('wama.common.utils.auto_model.intent_field_for', return_value='precision_level'):
            result = relay_quality_intent(self.user, 'add_to_anonymizer', {'item_id': 1, 'media_id': 1})
        self.assertNotIn('quality_level', result)

    def test_errors_missing_ids_and_foreign_items_are_left_alone(self):
        self.assertNotIn('quality_level',
                         relay_quality_intent(self.user, 'add_to_composer', {'error': 'x', 'item_id': 1}))
        self.assertNotIn('quality_level', relay_quality_intent(self.user, 'add_to_composer', {'ok': 1}))
        other = get_user_model().objects.create_user('relay_other', password='x')
        gen = self._generation(user=other)
        relay_quality_intent(self.user, 'add_to_composer', {'item_id': gen.pk})
        gen.refresh_from_db()
        self.assertIsNone(gen.quality_intent)

    def test_a_slider_that_writes_settings_writes_them_at_the_relayed_level(self):
        """The slider of every schema that declares what it WRITES (`effect_source`) : the relayed
        level sets those settings as the card's ⚙ does, never the slider column alone."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.sandbox import declaring_app
        from wama.common.utils.effect_sources import source_effect
        from wama.common.utils.param_schema import _pget, declared_param_schemas
        from wama.converter.models import ConversionJob
        # A sandbox twin declares its source's slider : the app that DECLARES it is counted once.
        writers = sorted({declaring_app(app) for app in APP_CATALOG
                          for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values()
                          for p in schema if _pget(p, 'type') == 'intent' and _pget(p, 'effect_source')})
        self.assertEqual(['converter'], writers, 'a new writing slider : give it its case here')
        job = ConversionJob.objects.create(user=self.user, input_filename='x.png', media_type='image',
                                           output_format='jpg', status='PENDING',
                                           quality_intent=50, quality=90, quality_preset='balanced')
        result = relay_quality_intent(self.user, 'add_to_converter', {'item_id': job.pk})
        job.refresh_from_db()
        expected = source_effect('encoding_quality', {'media_type': 'image'}, 85)
        self.assertEqual(({'quality': 98}, 98, 85, 'max'),
                         (expected, job.quality, job.quality_intent, job.quality_preset))
        self.assertEqual('Qualité', result['quality_level'])

    def test_a_level_given_to_the_tool_is_the_request_and_stays(self):
        gen = ComposerGeneration.objects.create(user=self.user, prompt='p', quality_intent=15)
        result = relay_quality_intent(self.user, 'add_to_composer', {'item_id': gen.pk},
                                      {'prompt': 'p', 'quality_intent': 15})
        gen.refresh_from_db()
        self.assertEqual((15, 15, 'Rapide'),
                         (gen.quality_intent, result['quality_intent'], result['quality_level']))

    def test_the_assistant_loop_relays_after_an_add_tool(self):
        gen = self._generation()

        def llm(messages, *a, **k):
            if len(messages) == 2:
                return ('{"tool": "add_to_composer", "args": {"prompt": "p"}}', USAGE)
            return 'lancé', USAGE
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm), \
             mock.patch('wama.tool_api.execute_tool', return_value={'item_id': gen.pk, 'status': 'ok'}):
            result = assistant_engine.run_assistant_turn(self.user, 'compose', provider='wama-dev-ai',
                                                         model='x', history=[])
        step, = result['tool_steps']
        self.assertEqual('Qualité', step['result']['quality_level'])
        gen.refresh_from_db()
        self.assertEqual(85, gen.quality_intent)
        # Explicite pour le modèle : la règle du prompt nomme `quality_level`.
        self.assertIn('quality_level', assistant_engine.WAMA_TOOLS_PROMPT)
