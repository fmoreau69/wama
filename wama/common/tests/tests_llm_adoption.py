"""
Adoption de `llm_chat` par les 5 aides de haut niveau (2026-09-09).

⚠ POURQUOI CES GARDES EXISTENT — elles manquaient à la livraison, et c'est le pire cas.
Ces cinq fonctions (transcriber, describer, reader) appelaient `ollama_chat()` en direct :
**local-only par construction**. Le portage vers `llm_chat` porte DEUX détails dont aucun ne
lève d'exception locale s'il est défait :

  1. **`model or None`, jamais `model`.** Le défaut de ces signatures est `''`, et la branche
     cloud de `llm_chat` teste `if model is None` pour appliquer le défaut du fournisseur. Une
     chaîne VIDE passe ce test et produit le modèle `"openai/"` — une erreur DISTANTE, visible
     seulement quand quelqu'un route vers le cloud, c'est-à-dire jamais en test local.
  2. **`provider` remonte à l'appelant.** Le laisser implicite marierait un modèle résolu
     localement à un fournisseur global cloud — le seul appariement que `llm_chat` ne rattrape
     pas.

Un défaut qui ne se voit qu'à distance ne se trouve pas par l'usage : il se garde par un test.
Contrat documenté à `llm_utils.py::_APPEL_LLM`.
"""
from unittest.mock import patch

from django.test import SimpleTestCase

from ..utils import llm_utils

#: Les cinq aides et un jeu d'arguments minimal qui atteint l'appel LLM.
AIDES = (
    ('generate_meeting_summary', {'text': 'du texte'}),
    ('verify_text_coherence', {'text': 'du texte'}),
    ('propose_edits', {'units': ['une phrase'], 'instruction': 'raccourcis'}),
    ('suggest_speaker_names', {'segments': [{'speaker_id': 'SPEAKER_00', 'text': 'bonjour'}]}),
    ('generate_structured_summary', {'text': 'du texte'}),
)


class AdoptionLlmChatTest(SimpleTestCase):
    """On espionne `llm_chat` et on lit les kwargs REÇUS — pas le code source."""

    def _appels(self, nom, kwargs):
        """Rend la liste des appels à `llm_chat` faits par l'aide `nom`.

        ⚠ Le retour du bouchon est volontairement INEXPLOITABLE, et l'exception qui suit est
        volontairement AVALÉE : ce qu'on mesure est ce qui PART vers le LLM, pas ce que l'aide
        fait de la réponse. Fabriquer un JSON valide pour chacune ferait dépendre ces gardes du
        format de sortie de cinq fonctions — elles casseraient au premier champ ajouté, pour une
        raison sans rapport avec ce qu'elles protègent.
        """
        with patch.object(llm_utils, 'llm_chat', return_value=('{}', None)) as espion:
            try:
                getattr(llm_utils, nom)(**kwargs)
            except Exception:
                pass
        return espion.call_args_list

    def test_aucune_aide_n_appelle_plus_ollama_chat_en_direct(self):
        """Le contournement le plus simple du portage : réintroduire l'appel direct.

        Il ne casserait AUCUN test fonctionnel — la sortie serait identique en local. Seule
        cette garde le voit.
        """
        for nom, kwargs in AIDES:
            with self.subTest(aide=nom):
                with patch.object(llm_utils, 'ollama_chat') as direct, \
                        patch.object(llm_utils, 'llm_chat', return_value=('{}', None)):
                    try:
                        getattr(llm_utils, nom)(**kwargs)
                    except Exception:
                        pass
                self.assertFalse(direct.called,
                                 f"{nom} appelle encore `ollama_chat` : elle redevient local-only")

    def test_le_modele_vide_part_en_None_jamais_en_chaine_vide(self):
        """`model=''` + branche cloud ⇒ modèle `"openai/"`. Erreur distante, muette ici."""
        for nom, kwargs in AIDES:
            with self.subTest(aide=nom):
                appels = self._appels(nom, kwargs)
                self.assertTrue(appels, f"{nom} n'a appelé aucun LLM")
                for appel in appels:
                    self.assertIsNone(
                        appel.kwargs.get('model', 'ABSENT'),
                        f"{nom} passe un `model` non-None alors qu'aucun n'a été demandé — "
                        f"`model or None` a dû sauter")

    def test_le_provider_demande_par_l_appelant_est_TRANSMIS(self):
        """Sans ça, l'appelant croit router vers son fournisseur et reste sur le défaut global."""
        for nom, kwargs in AIDES:
            with self.subTest(aide=nom):
                appels = self._appels(nom, dict(kwargs, provider='anthropic'))
                for appel in appels:
                    self.assertEqual('anthropic', appel.kwargs.get('provider'),
                                     f"{nom} n'a pas transmis le `provider` de l'appelant")

    def test_un_modele_EXPLICITE_est_transmis_tel_quel(self):
        """Contre-épreuve : `model or None` ne doit pas écraser un choix réel de l'appelant.

        Sans elle, la garde précédente serait satisfaite par un `model=None` en dur — qui
        casserait toute sélection de modèle par le catalogue.
        """
        for nom, kwargs in AIDES:
            with self.subTest(aide=nom):
                appels = self._appels(nom, dict(kwargs, model='gemma4:e4b'))
                for appel in appels:
                    self.assertEqual('gemma4:e4b', appel.kwargs.get('model'),
                                     f"{nom} écrase le modèle demandé")


class RemoteCallForTheUserTest(SimpleTestCase):
    """2026-12-10 (lot #3871): the summary and the coherence of a card go to a REMOTE model drawn
    for its account — with HIS key, his hosting ceiling and the privacy gate (`chat_with_source`),
    never the instance key. Without a user, the call stays `llm_chat`, as before."""

    #: The three helpers that take the account of the card.
    FOR_USER = ('generate_meeting_summary', 'verify_text_coherence', 'generate_structured_summary')

    def test_a_remote_provider_with_a_user_goes_through_the_users_access(self):
        user = object()
        for name, kwargs in AIDES:
            if name not in self.FOR_USER:
                continue
            with self.subTest(helper=name):
                with patch.object(llm_utils, 'chat_with_source',
                                  return_value=('{}', None)) as remote, \
                        patch.object(llm_utils, 'llm_chat', return_value=('{}', None)) as plain:
                    try:
                        getattr(llm_utils, name)(**dict(kwargs, model='gpt-test',
                                                        provider='albert', user=user))
                    except Exception:
                        pass
                self.assertTrue(remote.called, f"{name} does not call with the user's access")
                self.assertFalse(plain.called, f"{name} also calls with the instance key")
                call = remote.call_args
                self.assertEqual(('albert', 'gpt-test', user),
                                 (call.args[0], call.args[1], call.kwargs['user']))

    def test_counter_test_without_a_user_or_locally_the_call_is_unchanged(self):
        for name, kwargs in AIDES:
            if name not in self.FOR_USER:
                continue
            for extra in ({'provider': 'albert'}, {'provider': 'ollama', 'user': object()}):
                with self.subTest(helper=name, extra=sorted(extra)):
                    with patch.object(llm_utils, 'chat_with_source') as remote, \
                            patch.object(llm_utils, 'llm_chat', return_value=('{}', None)) as plain:
                        try:
                            getattr(llm_utils, name)(**dict(kwargs, **extra))
                        except Exception:
                            pass
                    self.assertFalse(remote.called)
                    self.assertTrue(plain.called)

    def test_a_refused_access_is_an_error_said_not_an_exception(self):
        from wama.model_manager.services.cloud_models import CloudAccessRefused
        with patch.object(llm_utils, 'chat_with_source',
                          side_effect=CloudAccessRefused('profil « 100 % local »')):
            text, error = llm_utils.chat_for_user([], model='m', provider='albert', user=object())
        self.assertIsNone(text)
        self.assertIn('profil « 100 % local »', error)

    def test_the_draw_is_local_unless_the_profile_opens_the_cloud(self):
        class _User:
            is_authenticated = True
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                   return_value=set()):
            self.assertEqual('', llm_utils.drawn_llm(_User()))

        class _Visitor:
            is_authenticated = False
        self.assertEqual('', llm_utils.drawn_llm(_Visitor()), 'a visitor draws nothing')
        # 2026-12-24 (Fabien : « ILaaS pour une utilisation par le système ») : no account is the
        # SYSTEM's draw, with the remotes it opens (`allowed_cloud_keys(None)`).
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                   return_value={'ilaas:sys-test'}) as opened, \
                patch('wama.common.utils.auto_model.resolve_model_choice',
                      return_value='ilaas:sys-test'):
            self.assertEqual('ilaas:sys-test', llm_utils.drawn_llm(None))
        self.assertIsNone(opened.call_args.args[0])
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                   return_value={'albert:gpt-test'}), \
                patch('wama.common.utils.auto_model.resolve_model_choice',
                      return_value='albert:gpt-test') as draw:
            self.assertEqual('albert:gpt-test', llm_utils.drawn_llm(_User()))
        self.assertEqual({'albert:gpt-test'}, draw.call_args.kwargs['cloud_keys'])
        self.assertEqual(('gpt-test', 'albert'), llm_utils.llm_of_key('albert:gpt-test'))
        self.assertEqual(('', None), llm_utils.llm_of_key(''))

    def test_under_a_select_auto_is_the_common_draw_local_or_remote(self):
        """2026-12-12 (Fabien : « il faut aligner ») : under a declared select, « auto » is the draw
        of THAT select — a local model included, as the generated glue and the forecast — and no
        longer only a remote one (a local draw let the app's own rule decide). An empty draw (silent
        catalogue) still leaves that rule as the fallback."""
        class _User:
            is_authenticated = True
        for drawn in ('ollama:qwen-test:4b', 'albert:gpt-test'):
            with patch('wama.common.utils.auto_model.declared_cloud_keys', return_value=None), \
                    patch('wama.common.utils.auto_model.resolve_model_choice',
                          return_value=drawn) as draw:
                self.assertEqual(drawn, llm_utils.drawn_llm(_User(), app_id='reader'))
            self.assertEqual('llm_model', draw.call_args.kwargs['field'])
            # The draw reads the select's opening itself (2026-12-14): passing it was a copy that
            # kept the card's language model out of « cloud when WAMA is saturated ».
            self.assertNotIn('cloud_keys', draw.call_args.kwargs)
        with patch('wama.common.utils.auto_model.declared_cloud_keys', return_value=None), \
                patch('wama.common.utils.auto_model.resolve_model_choice', return_value='auto'):
            self.assertEqual('', llm_utils.drawn_llm(_User(), app_id='reader'))
            self.assertEqual('auto', llm_utils.card_llm_key('auto', app_id='reader', user=_User()))

    def test_a_task_draw_keeps_a_local_model_and_opens_what_the_profile_opens(self):
        """2026-12-20 (Fabien : « remplace DEFAULT_MODEL par le tirage commun ») : outside any select,
        the model of a TASK (the common translator) is the common draw bounded to that task, with the
        remotes the profile opens — and, unlike the plain language-model draw, a LOCAL model it
        retains is returned (no local funnel decides a task). Without a remote opened, it still
        draws (locally)."""
        class _User:
            is_authenticated = True
        for opened, drawn in ((set(), 'ollama:translategemma:12b'),
                              ({'ilaas:gemma-4-31b'}, 'ilaas:gemma-4-31b')):
            with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                       return_value=opened), \
                    patch('wama.model_manager.services.cloud_models.saturation_cloud_keys',
                          return_value={'albert:relief'}), \
                    patch('wama.common.utils.auto_model.resolve_model_choice',
                          return_value=drawn) as draw:
                self.assertEqual(drawn, llm_utils.drawn_llm(_User(), task='translation'))
            self.assertEqual({'task': 'translation'}, draw.call_args.kwargs['spec'])
            self.assertEqual(sorted(opened), sorted(draw.call_args.kwargs['cloud_keys']))
            # Revérification du 2026-12-20 : the « cloud when WAMA is saturated » level is honoured —
            # no select declares it here, so the draw receives it from the profile.
            self.assertEqual({'albert:relief'}, set(draw.call_args.kwargs['saturation_keys']))
            self.assertNotIn('exclude', draw.call_args.kwargs)
            # 2026-12-25 (B1) : the family of the task is asked by the draw ITSELF (`select_model`,
            # `measures.TASK_FAMILIES`), as for the select of an app — the service passes none.
            self.assertNotIn('benchmark_family', draw.call_args.kwargs)
        # 2026-12-22 (Fabien : « il n'y a pas à avoir de refus ») : the RELAY of a service that hands
        # over — the keys already tried go to the selector, which sets them aside (`select_model`).
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys', return_value=set()), \
                patch('wama.model_manager.services.cloud_models.saturation_cloud_keys',
                      return_value=set()), \
                patch('wama.common.utils.auto_model.resolve_model_choice',
                      return_value='albert:other') as draw:
            llm_utils.drawn_llm(_User(), task='translation', exclude={'ilaas:gemma-4-31b'})
            self.assertNotIn('item_group', draw.call_args.kwargs, 'no pair asked : none passed')
            # 2026-12-25 (Fabien : « par couple de langues ») : the pair of a translation reaches the
            # draw, which ranks on its items (`select_model(item_group=)`).
            llm_utils.drawn_llm(_User(), task='translation', item_group='fr-en')
            self.assertEqual('fr-en', draw.call_args.kwargs['item_group'])
        self.assertEqual(['ilaas:gemma-4-31b'], draw.call_args_list[0].kwargs['exclude'])
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys', return_value=set()), \
                patch('wama.common.utils.auto_model.resolve_model_choice', return_value=''):
            self.assertEqual('', llm_utils.drawn_llm(_User(), task='translation'))
        with patch('wama.model_manager.services.cloud_models.allowed_cloud_keys',
                   return_value={'ilaas:gemma-4-31b'}), \
                patch('wama.model_manager.services.cloud_models.saturation_cloud_keys',
                      return_value=set()), \
                patch('wama.common.utils.auto_model.resolve_model_choice',
                      return_value='ilaas:gemma-4-31b') as draw:
            self.assertEqual('ilaas:gemma-4-31b', llm_utils.drawn_llm(None, task='translation'))
        self.assertEqual(['ilaas:gemma-4-31b'], draw.call_args.kwargs['cloud_keys'])

    def test_the_card_model_is_named_to_the_route_a_local_one_without_waiting_for_room(self):
        """2026-12-13 : `card_llm_choice` nomme le modèle de langage de la card à la ligne du process
        et à la route (`ctx.ensure_model`) — un Ollama retiré y fait échouer la tâche en le disant.
        Servi hors du worker, un Ollama n'attend pas sa place sur la carte (`room=False`, ROUTE §10.6,
        bloc du 2026-12-12, point 6) ; un distant non plus, par sa clé ; « auto » sans tirage, rien."""
        from types import SimpleNamespace
        from unittest import mock
        item = SimpleNamespace(llm_model='', user=None)
        for key, named in (('ollama:qwen-test:4b', mock.call('ollama:qwen-test:4b', room=False)),
                           ('albert:gpt-test', mock.call('albert:gpt-test', room=True)),
                           ('auto', None)):
            ctx = SimpleNamespace(setting_model=lambda field, key=key: key, ensure_model=mock.Mock())
            with patch.object(llm_utils, '_opens_cloud', return_value=True):
                llm_utils.card_llm_choice(item, app_id='reader', ctx=ctx)
            self.assertEqual([named] if named else [], ctx.ensure_model.call_args_list, key)


class AdoptionReaderTest(SimpleTestCase):
    """`reader/tasks.py` était le DERNIER appelant direct hors `llm_utils` (porté le 09/09)."""

    def test_le_reader_passe_par_llm_chat(self):
        from pathlib import Path

        from django.conf import settings

        source = (Path(settings.BASE_DIR) / 'wama' / 'reader' / 'tasks.py').read_text(
            encoding='utf-8')
        self.assertNotIn('import ollama_chat', source,
                         "le reader réimporte `ollama_chat` : il redevient local-only")
        self.assertIn('model=model or None', source,
                      "le reader a perdu le `model or None` — modèle `\"openai/\"` en cloud")
