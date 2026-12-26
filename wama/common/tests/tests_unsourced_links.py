"""
Un lien que l'assistant n'a obtenu d'AUCUN outil ne sort pas de la boucle (2026-09-23).

LE DÉFAUT MESURÉ, DEUX FOIS. Sur Discord, le modèle local a annoncé une anonymisation
« terminée avec succès » en donnant `https://example.com/output/IMG-…_anonymized.jpg` — une
adresse qu'il a fabriquée. La règle « NEVER INVENT A LINK » a été ajoutée au prompt ; le tour
suivant, APRÈS mise en service, il a recommencé, dans un tour SANS AUCUN appel d'outil.
La cause est mécanique : ses fabrications sont dans l'historique du fil, qui lui est resservi
à chaque tour. *Une règle de prompt ne défait pas un exemple qu'on remet sous ses yeux.*

CE QUE CETTE GARDE TIENT :
  1. un lien absent des résultats d'outils DU TOUR est retiré, et remplacé par une mention
     visible — jamais effacé en silence ;
  2. le libellé du lien Markdown est conservé : on retire une adresse, pas une phrase ;
  3. un lien VENU d'un outil passe intact — y compris l'`output_url` niché sous `jobs[]`,
     qui est la forme réelle des `get_*_status` ;
  4. l'URL que l'UTILISATEUR a lui-même écrite passe : elle a une source.
"""
from django.test import TestCase

from wama.common.services.assistant_engine import _strip_unsourced_urls


class UnsourcedLinksTest(TestCase):

    def test_a_fabricated_link_is_removed_and_said(self):
        text = ("L'anonymisation est terminée.\n"
                "* **Fichier** : [📥 Télécharger](https://example.com/output/photo.jpg)")
        cleaned = _strip_unsourced_urls(text, tool_steps=[])
        self.assertNotIn('example.com', cleaned)
        self.assertIn('lien non vérifié', cleaned)
        self.assertIn('📥 Télécharger', cleaned)      # le libellé reste
        self.assertIn("L'anonymisation est terminée.", cleaned)

    def test_a_link_that_comes_from_a_tool_result_passes_intact(self):
        steps = [{'tool': 'get_anonymizer_status', 'result': {'jobs': [
            {'id': 647, 'status': 'done',
             'output_url': '/media/users/1/anonymizer/output/photo_blurred.jpg'}]}}]
        text = 'Voici le résultat : [📥 Télécharger](/media/users/1/anonymizer/output/photo_blurred.jpg)'
        self.assertEqual(text, _strip_unsourced_urls(text, steps))

    def test_a_bare_fabricated_url_is_removed_too(self):
        cleaned = _strip_unsourced_urls('Récupérez-le sur https://example.com/x.jpg puis dites-moi.',
                                        tool_steps=[])
        self.assertNotIn('example.com', cleaned)
        self.assertIn('puis dites-moi', cleaned)

    def test_the_url_the_user_wrote_himself_has_a_source(self):
        text = 'Vous parlez de https://huggingface.co/modele ?'
        self.assertEqual(text, _strip_unsourced_urls(
            text, tool_steps=[], message='regarde https://huggingface.co/modele'))

    def test_a_text_without_any_link_is_untouched(self):
        text = 'La tâche a démarré — je vous préviens dès la fin.'
        self.assertEqual(text, _strip_unsourced_urls(text, tool_steps=[]))

    def test_a_result_that_does_not_serialise_does_not_bring_the_turn_down(self):
        """2026-12-24 : a tool returned a date as an object, and reading the sources of the turn raised —
        the whole answer was lost (three times on one Discord thread). The control reads it as written."""
        from datetime import datetime
        steps = [{'tool': 'get_supervision_state', 'result': {
            'failures': [{'at': datetime(2026, 12, 24, 14, 34), 'url': 'https://wama.test/item/1/'}]}}]
        text = 'Voir https://wama.test/item/1/ et https://example.com/invente.'
        cleaned = _strip_unsourced_urls(text, steps)
        self.assertIn('https://wama.test/item/1/', cleaned)
        self.assertNotIn('example.com', cleaned)

    def test_the_control_runs_inside_the_engine_not_only_here(self):
        """Contre-épreuve de câblage : la fonction pourrait exister sans être appelée."""
        from unittest.mock import patch

        from django.contrib.auth.models import User

        from wama.common.services import assistant_engine

        user = User.objects.create(username='linkless')
        with patch.object(assistant_engine, '_llm_call',
                          return_value=('Voilà : https://example.com/faux.jpg', {})):
            result = assistant_engine.run_assistant_turn(user, 'où est mon fichier ?',
                                                         provider='ollama', model='m')
        self.assertNotIn('example.com', result['response'])


class InventedTurnTest(TestCase):
    """Un tour SANS outil qui cite un résultat est un tour INVENTÉ : il est repris par un modèle
    plus fort, sinon remplacé par un aveu (29/09).

    LE DÉFAUT MESURÉ (Discord, 27/09) : le filtre ci-dessus retirait bien le lien, mais le reste
    partait — « la tâche 648 est terminée » + un libellé `📥 Télécharger…` sans adresse, que
    l'utilisateur a pris pour un lien de téléchargement cassé. Aucune tâche n'existait.
    """

    FABRICATED = ("La tâche 648 est terminée.\n"
                  "[📥 Télécharger](/media/users/1/anonymizer/output/photo_blurred_sam3.jpg)")

    def setUp(self):
        from unittest import mock

        from django.contrib.auth import get_user_model

        from wama.common.utils.user_settings import save_user_app_settings
        from wama.model_manager.models import AIModel

        self.user = get_user_model().objects.create_user('invented_turn', password='x')

        def model(key, coding, vram):
            return AIModel.objects.create(
                model_key=key, name=key, model_type='llm', source='ollama', execution='local',
                is_downloaded=True, vram_gb=vram, capabilities={'completion': True},
                benchmark_meta={'family_scores': {'coding': coding}})
        self.small = model('ollama:small:4b', 22.6, 3.4)
        self.big = model('ollama:big:8b', 58.2, 17.0)
        save_user_app_settings(self.user, 'assistant', {'model': 'ollama:small:4b'})
        # A DRAWN model : a chosen one stays (Fabien, 2026-12-24) — its own test below.
        drawn = mock.patch('wama.common.services.assistant_engine._turn_is_drawn', return_value=True)
        drawn.start()
        self.addCleanup(drawn.stop)
        vram = mock.patch('wama.model_manager.services.model_selector.get_free_vram_gb',
                          return_value=24.0)
        vram.start()
        self.addCleanup(vram.stop)

    def _turn(self, llm):
        from unittest import mock

        from wama.common.services import assistant_engine
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm) as call:
            result = assistant_engine.run_assistant_turn(self.user, 'quel est le statut ?')
        return result, [c.args[1] for c in call.call_args_list]

    def test_an_invented_turn_is_replayed_by_a_stronger_model(self):
        def llm(messages, model, *a, **k):
            return (self.FABRICATED if model == 'small:4b' else 'Aucune tâche en cours.'), {}
        result, models = self._turn(llm)
        self.assertEqual(['small:4b', 'big:8b'], models)
        self.assertEqual('Aucune tâche en cours.', result['response'])
        self.assertIn('· repris', result['model'])
        self.assertIn('small:4b', result['invented_by'])

    def test_without_a_stronger_model_the_turn_says_nothing_was_executed(self):
        self.big.delete()
        result, models = self._turn(lambda *a, **k: (self.FABRICATED, {}))
        self.assertEqual(['small:4b'], models)
        self.assertNotIn('648', result['response'])
        self.assertIn("aucune action", result['response'])

    def test_a_chosen_model_is_never_replaced(self):
        from unittest import mock
        with mock.patch('wama.common.services.assistant_engine._turn_is_drawn', return_value=False):
            result, models = self._turn(lambda *a, **k: (self.FABRICATED, {}))
        self.assertEqual(['small:4b'], models)
        self.assertIn("aucune action", result['response'])

    def test_a_replay_that_invents_too_is_not_replayed_again(self):
        result, models = self._turn(lambda *a, **k: (self.FABRICATED, {}))
        self.assertEqual(['small:4b', 'big:8b'], models)
        self.assertIn("aucune action", result['response'])

    def test_a_turn_that_called_a_tool_is_only_filtered(self):
        """Contre-épreuve : avec un outil appelé, le modèle a AGI — le lien sans source est
        retiré, la réponse reste, personne ne rejoue le tour."""
        def llm(messages, *a, **k):
            if len(messages) == 2:
                return '{"tool": "get_anonymizer_status", "args": {}}', {}
            return self.FABRICATED, {}
        result, models = self._turn(llm)
        self.assertEqual(['small:4b', 'small:4b'], models)
        self.assertIn('lien non vérifié', result['response'])
        self.assertNotIn('invented_by', result)

    def test_reading_instructions_is_not_having_acted(self):
        """2026-12-26: the index of the tools made this first step common — it sources no result."""
        def llm(messages, model, *a, **k):
            if model == 'small:4b' and len(messages) == 2:
                return '{"tool": "describe_tools", "args": {"names": ["get_anonymizer_status"]}}', {}
            return (self.FABRICATED if model == 'small:4b' else 'Aucune tâche en cours.'), {}
        result, models = self._turn(llm)
        self.assertEqual(['small:4b', 'small:4b', 'big:8b'], models)
        self.assertEqual('Aucune tâche en cours.', result['response'])
        # A loaded skill is not a mere reading: the answer it feeds is left as it is.
        from wama.common.services.assistant_engine import _nothing_done
        self.assertTrue(_nothing_done([{'tool': 'describe_tools'}]))
        self.assertFalse(_nothing_done([{'tool': 'charger_competence'}]))
        self.assertTrue(_nothing_done([{'tool': 'charger_competence'}], ('charger_competence',)))

    def test_a_turn_without_tool_and_without_a_cited_result_is_left_alone(self):
        result, models = self._turn(lambda *a, **k: ('Bonjour ! Que puis-je faire ?', {}))
        self.assertEqual(['small:4b'], models)
        self.assertEqual('Bonjour ! Que puis-je faire ?', result['response'])

    def test_a_mark_copied_from_the_history_counts_as_an_invented_turn(self):
        """Fil Discord n° 11, 05/10 : la mention RECOPIÉE d'un tour passé, sans aucune adresse —
        rien à retirer, donc le contrôle restait muet et « ID 649 terminé » partait."""
        copied = ("La tâche 649 est terminée.\n\n"
                  "📥 Télécharger l'image anonymisée (lien non vérifié — retiré)")

        def llm(messages, model, *a, **k):
            return (copied if model == 'small:4b' else 'Aucune tâche en cours.'), {}
        result, models = self._turn(llm)
        self.assertEqual(['small:4b', 'big:8b'], models)
        self.assertEqual('Aucune tâche en cours.', result['response'])

    def test_a_dev_job_status_written_without_any_tool_is_an_invented_turn(self):
        """Fil Discord n° 43, 01/11 : « Statut » → `{"job_id": …, "status": "done"}` sans aucun
        outil, quatre minutes avant la fin réelle de la tâche. Aucun lien : seul l'identifiant
        de tâche, tiré de l'historique, trahit le résultat cité."""
        invented = '{\n  "job_id": "20261101-143154-d135ab",\n  "status": "done"\n}'

        def llm(messages, model, *a, **k):
            return (invented if model == 'small:4b' else 'Je regarde.'), {}
        result, models = self._turn(llm)
        self.assertEqual(['small:4b', 'big:8b'], models)
        self.assertEqual('Je regarde.', result['response'])

    def test_a_job_id_the_user_wrote_has_a_source(self):
        """Contre-épreuve : l'identifiant vient du message — rien d'inventé."""
        from wama.common.services.assistant_engine import _unsourced_job_ids
        text = 'La tâche 20261101-143154-d135ab : je vérifie son état.'
        self.assertEqual([], _unsourced_job_ids(text, [], message='et 20261101-143154-d135ab ?'))
        self.assertEqual(['20261101-143154-d135ab'], _unsourced_job_ids(text, []))

    def test_template_fields_given_instead_of_a_result_are_an_invented_turn(self):
        """Tour 1130, 09/12 (`gemma4:12b`) : « Liste mes discussions » → « [Liste des
        discussions] », sans aucun outil. Ni lien ni identifiant : rien ne le voyait."""
        invented = "Voici vos discussions récentes :\n\n[Liste des discussions]"

        def llm(messages, model, *a, **k):
            return (invented if model == 'small:4b' else 'Je regarde.'), {}
        result, models = self._turn(llm)
        self.assertEqual(['small:4b', 'big:8b'], models)
        self.assertEqual('Je regarde.', result['response'])

    def test_only_a_template_field_outside_code_and_sources_is_retained(self):
        """Tour 1128 retenu ; contre-épreuves : du code, une liste, une case, une référence, un
        lien, un champ que le message porte."""
        from wama.common.services.assistant_engine import _template_placeholders
        profile = "- **Identité** : [Nom/Identité de l'utilisateur]\n- Langue : Français"
        self.assertEqual(["Nom/Identité de l'utilisateur"], _template_placeholders(profile, []))
        for text in ('`[a for a in b]`', '```\nx = [Item for item in rows]\n```', '[0, 1]',
                     '- [ ] à faire', 'selon [1] et [x]', '[la doc](/common/docs/)',
                     '[Note de bas]: /common/docs/', 'une liste [a, b, c]'):
            self.assertEqual([], _template_placeholders(text, []), text)
        self.assertEqual([], _template_placeholders('[Mon Projet] est prêt', [],
                                                    message='renomme-le [Mon Projet]'))


class ToolLimitTest(TestCase):
    """Ce qui sort de la boucle quand la limite d'outils est atteinte (2026-10-05).

    LE DÉFAUT MESURÉ (Discord, card #1036) : inspection → ajout refusé par le schéma → ajout →
    lancement → statut, cinq outils pour une limite de cinq ; la boucle rendait alors le texte
    du dernier appel — `{"tool": "get_anonymizer_status", "args": {}}` affiché comme réponse.
    """

    CALL = '{"tool": "get_anonymizer_status", "args": {}}'

    def _turn(self, llm):
        from unittest import mock

        from django.contrib.auth.models import User

        from wama.common.services import assistant_engine
        user = User.objects.create(username='tool_limit')
        # L'outil RÉUSSIT : ces tests éprouvent la boucle, pas un refus (un refus ajoute le
        # rappel de `_refusals_notice`, éprouvé par `RefusalsNoticeTest`).
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm) as call, \
                mock.patch('wama.tool_api.execute_tool', return_value={'items': []}):
            result = assistant_engine.run_assistant_turn(user, 'floute la plaque',
                                                         provider='ollama', model='m')
        return result, call.call_count

    def test_the_model_gets_a_last_turn_to_answer(self):
        from wama.common.services import assistant_engine

        def llm(messages, *a, **k):
            if messages[-1]['content'] == assistant_engine._TOOL_LIMIT_PROMPT:
                return 'Le floutage est lancé, je vous préviens à la fin.', {}
            return self.CALL, {}
        result, calls = self._turn(llm)
        self.assertEqual(assistant_engine.MAX_TOOL_ITERATIONS + 1, calls)
        self.assertEqual('Le floutage est lancé, je vous préviens à la fin.', result['response'])
        self.assertEqual(assistant_engine.MAX_TOOL_ITERATIONS, len(result['tool_steps']))

    def test_a_raw_tool_call_never_leaves_the_loop(self):
        result, _ = self._turn(lambda *a, **k: (self.CALL, {}))
        self.assertNotIn('{"tool"', result['response'])
        self.assertIn('get_anonymizer_status', result['response'])   # la trace, dite
        self.assertIn('limite', result['response'])


class EmptyAnswerTest(TestCase):
    """Une réponse finale VIDE ne sort pas de la boucle comme un succès muet (2026-10-10).

    LE DÉFAUT MESURÉ (fil web n° 37) : « Relance la prospection… donne-moi les trois meilleurs » —
    `prospect_models` a tourné, puis le modèle local (réflexion demandée) a rendu '' ; le tour est
    parti en succès avec une réponse vide. L'utilisateur ne savait même pas que la prospection
    avait été lancée.
    """

    CALL = '{"tool": "get_anonymizer_status", "args": {}}'

    def _turn(self, llm):
        from unittest import mock

        from django.contrib.auth.models import User

        from wama.common.services import assistant_engine
        user = User.objects.create(username='empty_answer')
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=llm) as call, \
                mock.patch('wama.tool_api.execute_tool', return_value={'items': []}):
            result = assistant_engine.run_assistant_turn(user, 'où en est le floutage ?',
                                                         provider='ollama', model='m')
        return result, call.call_args_list

    def test_an_empty_answer_is_asked_again_without_thinking(self):
        answers = iter([(self.CALL, {}), ('', {}), ('Le floutage est terminé.', {})])
        result, calls = self._turn(lambda *a, **k: next(answers))
        self.assertEqual('Le floutage est terminé.', result['response'])
        self.assertEqual(3, len(calls))
        self.assertIs(False, calls[2].kwargs['think'])

    def test_empty_twice_says_what_was_executed(self):
        answers = iter([(self.CALL, {}), ('', {}), ('<think>…</think>', {})])
        result, _ = self._turn(lambda *a, **k: next(answers))
        self.assertTrue(result['success'])
        self.assertIn('aucune réponse', result['response'])
        self.assertIn('get_anonymizer_status', result['response'])

    def test_a_non_empty_answer_is_not_asked_again(self):
        """Contre-épreuve : un seul appel quand le modèle répond."""
        result, calls = self._turn(lambda *a, **k: ('Rien en cours.', {}))
        self.assertEqual('Rien en cours.', result['response'])
        self.assertEqual(1, len(calls))

    def test_a_declared_provider_answering_without_text_is_an_empty_answer_not_a_failure(self):
        """gpt-oss sur Albert (fil web n° 37) : l'appel d'outil NATIF part dans le raisonnement,
        `content` vide — `llm_chat` le dit par son motif nommé, et c'était un 502 qui finissait
        le tour. C'est désormais une réponse vide : un nouvel essai, avec le rappel du format."""
        from unittest import mock

        from django.contrib.auth.models import User

        from wama.common.services import assistant_engine
        from wama.common.utils import llm_utils
        answers = iter([(None, llm_utils.EMPTY_RESPONSE_ERROR), ('Rien en cours.', None)])
        user = User.objects.create(username='empty_cloud')
        with mock.patch.object(llm_utils, 'chat_with_source',
                               side_effect=lambda *a, **k: next(answers)) as call:
            result = assistant_engine.run_assistant_turn(user, 'statut ?', provider='albert',
                                                         model='gpt-oss-120b')
        self.assertEqual('Rien en cours.', result['response'])
        retried = call.call_args_list[1].args[2]
        self.assertEqual(assistant_engine._EMPTY_ANSWER_RETRY_PROMPT, retried[-1]['content'])

    def test_an_empty_past_answer_is_noted_in_the_history(self):
        """Resservi vide, le tour laissait croire que la demande attendait encore sa réponse."""
        from wama.common.services import assistant_engine
        history = [{'role': 'user', 'content': 'relance la prospection'},
                   {'role': 'assistant', 'content': '',
                    'tool_steps': [{'tool': 'prospect_models', 'args': {}, 'result': {'total': 38}}]}]
        clean = assistant_engine._sanitize_history(history)
        self.assertEqual(assistant_engine._HISTORY_EMPTY_PLACEHOLDER, clean[-1]['content'])
        self.assertIn('prospect_models', clean[1]['content'])     # l'outil joué reste visible


class RefusalsNoticeTest(TestCase):
    """Fil web n° 41 (2026-10-11) : deux fois de suite, « a bien été installé » alors que chaque
    `install_model` du tour avait été refusé. La trace dit le refus, pas le modèle."""

    def test_a_tool_that_never_succeeded_is_said_with_its_refusal(self):
        from wama.common.services.assistant_engine import _refusals_notice
        steps = [{'tool': 'install_model', 'result': {'error': 'not_found : clé inconnue'}},
                 {'tool': 'install_model', 'result': {'error': 'modèle Ollama retiré'}},
                 {'tool': 'get_install_options', 'result': {'error': 'aucune proposition'}},
                 {'tool': 'get_install_options', 'result': {'options': []}}]
        notice = _refusals_notice(steps)
        self.assertIn('install_model', notice)
        self.assertIn('modèle Ollama retiré', notice)          # le DERNIER refus
        self.assertNotIn('get_install_options', notice)        # échoué puis réussi : rien à dire

    def test_a_tool_whose_last_call_failed_after_a_success_is_said_too(self):
        """C1 (2026-11-28, `WAMA_HARNESS §9`) : jugé par APPEL. Un succès ne tait plus l'échec qui
        le suit — et la phrase n'est pas « rien n'a été fait » : ce qui a réussi reste fait."""
        from wama.common.services.assistant_engine import _refusals_notice
        steps = [{'tool': 'ask_claude_code', 'result': {'answer': 'lu'}},
                 {'tool': 'ask_claude_code', 'result': {'error': 'modèle non déclaré'}},
                 {'tool': 'install_model', 'result': {'error': 'clé inconnue'}},
                 {'tool': 'get_install_options', 'result': {'error': 'aucune proposition'}},
                 {'tool': 'get_install_options', 'result': {'options': []}}]
        never, late = _refusals_notice(steps).split('\n\n')
        self.assertIn("rien n'a été fait pour : install_model (« clé inconnue »)", never)
        self.assertNotIn('ask_claude_code', never)
        self.assertIn('après un appel réussi', late)
        self.assertIn('ask_claude_code (« modèle non déclaré »)', late)
        self.assertNotIn('get_install_options', never + late)   # échoué puis réussi : rien à dire
        # Seul, l'échec tardif se dit sans la phrase du refus complet.
        alone = _refusals_notice(steps[:2])
        self.assertIn('ask_claude_code', alone)
        self.assertNotIn("rien n'a été fait", alone)

    def test_the_turn_answer_carries_it(self):
        from unittest import mock

        from django.contrib.auth.models import User

        from wama.common.services import assistant_engine
        user = User.objects.create(username='refusals_notice')
        # Une écriture que la boucle EXÉCUTE : `install_model` y est gardé jusqu'à l'accord de
        # l'utilisateur depuis le 2026-12-01 (chantier 2), il n'atteint plus la porte.
        answers = iter([('{"tool": "add_item_to_media_library", "args": {"app": "imager", '
                         '"pk": 1}}', {}),
                        ('Le résultat a bien été rangé.', {})])
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=lambda *a, **k: next(answers)), \
                mock.patch('wama.tool_api.execute_tool', return_value={'error': 'refusé : clé inconnue'}):
            result = assistant_engine.run_assistant_turn(user, 'installe x', provider='ollama',
                                                         model='m')
        self.assertIn('Refusé par WAMA', result['response'])
        self.assertIn('refusé : clé inconnue', result['response'])

    def test_a_turn_without_refusal_is_unchanged(self):
        """Contre-épreuve : rien n'est ajouté quand tout a réussi."""
        from wama.common.services.assistant_engine import _refusals_notice
        self.assertEqual('', _refusals_notice([{'tool': 'install_model',
                                                'result': {'started': True}}]))


#: The text the reader extracted from the CV (card 399, 2026-11-01) — no birth date in it.
CV_TEXT = ("24,Allée de Verdun\n69500, Bron\n06 64 71 66 41\ndearaujomaxime@gmail.com\nMaxime\n"
           "DE ARAUJO\nMars 2025 à Mars 2026  GEIQ OUVRIER PAYSAGISTE\nFÉVRIER 2011 À JUIN 2012 : BEP")


class SourceFactsTest(TestCase):
    """The checkable facts of a text and those no source carries (`common/utils/source_facts`)."""

    def test_the_facts_of_a_text_are_its_years_emails_and_phones(self):
        from wama.common.utils.source_facts import checkable_facts
        self.assertEqual([('phone', '06 64 71 66 41'), ('email', 'jean.dupont@gmail.com'), ('year', '2002')],
                         checkable_facts('Tél. 06 64 71 66 41, jean.dupont@gmail.com, né en 2002, 1024 px'))

    def test_what_the_source_carries_is_sourced_whatever_its_form(self):
        from wama.common.utils.source_facts import unsourced_facts
        written = ('Né en Avril 2002. Contact : +33 6 64 71 66 41, DeAraujoMaxime@gmail.com. '
                   'GEIQ, mars 2025 – mars 2026 ; BEP 2011-2012.')
        self.assertEqual(['2002'], unsourced_facts(written, CV_TEXT))
        self.assertEqual([], unsourced_facts(written, [CV_TEXT, 'il est né en 2002']))

    def test_an_invented_phone_or_email_is_unsourced_and_a_typo_year_sources_nothing(self):
        from wama.common.utils.source_facts import unsourced_facts
        self.assertEqual(['07 11 22 33 44', 'm.dearaujo@orange.fr'],
                         unsourced_facts('07 11 22 33 44 / m.dearaujo@orange.fr', CV_TEXT))
        # « Avril 20026 » (the source's typo) carries no year 2002.
        self.assertEqual(['2002'], unsourced_facts('avril 2002', 'Avril 20026 à Décembre 2026'))


class UnsourcedWriteFactsTest(TestCase):
    """2026-11-01, card 399 of the Writer : the assistant read a CV through the reader, then wrote
    the instruction of `add_to_writer_01` with « Né en Avril 2002 », absent from the PDF. A WRITE
    tool no longer receives a fact that no source of the turn carries."""

    def setUp(self):
        from django.contrib.auth.models import User
        self.user = User.objects.create(username='unsourced_facts_user')

    def _turn(self, call_args, message='rédige un CV à partir de ce PDF', history=None):
        import json
        from unittest import mock

        from wama.common.services import assistant_engine
        answers = iter([('{"tool": "get_item_result", "args": {"app": "reader", "pk": 2048}}', {}),
                        (json.dumps({'tool': 'add_to_writer_01', 'args': call_args}), {}),
                        ('Le CV est dans la file.', {})])
        results = {'get_item_result': {'app': 'reader', 'status': 'SUCCESS', 'text': CV_TEXT},
                   'add_to_writer_01': {'item_id': 399, 'status': 'PENDING'}}
        with mock.patch.object(assistant_engine, '_llm_call', side_effect=lambda *a, **k: next(answers)), \
                mock.patch('wama.tool_api.effect_of', side_effect=lambda name: {
                    'effect': 'write' if name.startswith('add_to_') else 'read'}), \
                mock.patch('wama.tool_api.execute_tool',
                           side_effect=lambda name, args, user, **k: results[name]) as run:
            out = assistant_engine.run_assistant_turn(self.user, message, provider='ollama', model='m',
                                                      history=history)
        return out, [c.args[0] for c in run.call_args_list]

    def test_an_invented_birth_date_is_refused_before_the_tool_runs(self):
        out, executed = self._turn({'prompt': 'CV de Maxime DE ARAUJO\nNé en Avril 2002\n06 64 71 66 41'})
        self.assertEqual(['get_item_result'], executed, 'the Writer never received the invented date')
        refused = out['tool_steps'][1]
        self.assertEqual('add_to_writer_01', refused['tool'])
        self.assertIn('2002', refused['result']['error'])
        self.assertIn('Refusé par WAMA', out['response'], 'the user is told, by the trace')

    def test_what_the_reader_or_the_user_gave_is_passed(self):
        """Counter-proofs : facts from the reader's text, and a date the user wrote two turns ago."""
        out, executed = self._turn({'prompt': 'CV : 06 64 71 66 41, GEIQ mars 2025 – mars 2026'})
        self.assertEqual(['get_item_result', 'add_to_writer_01'], executed)
        out, executed = self._turn({'prompt': 'CV, né en avril 2002'},
                                   history=[{'role': 'user', 'content': 'il est né en avril 2002'},
                                            {'role': 'assistant', 'content': 'Noté.'}])
        self.assertEqual(['get_item_result', 'add_to_writer_01'], executed)

    def test_the_assistant_s_own_past_answer_is_no_source(self):
        out, executed = self._turn({'prompt': 'CV, né en avril 2002'},
                                   history=[{'role': 'assistant', 'content': 'Il est né en 2002.'}])
        self.assertEqual(['get_item_result'], executed)
