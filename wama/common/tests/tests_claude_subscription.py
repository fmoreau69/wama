"""
L'abonnement Claude Code — QUI y a droit, et par QUELLES surfaces (ROADMAP §19.3).

Ce que ces tests protègent n'est pas du confort : le fournisseur `claude-abo` exécute un
agent avec accès au dépôt ET consomme le crédit mensuel du titulaire. Deux propriétés
doivent tenir quoi qu'il arrive :

  1. la garde est au PASSAGE OBLIGÉ (`run_assistant_turn`), donc elle vaut pour les trois
     surfaces — un client peut poster `provider` librement, le `{% if is_admin %}` du
     gabarit ne CACHE qu'une ligne, il ne protège rien ;
  2. le prédicat a un DOMICILE UNIQUE (`claude_code.subscription_allowed`) — il avait trois
     appelants au 2026-08-31, et trois copies auraient dérivé.

Lancer : `python manage.py test wama.common.tests.tests_claude_subscription` (venv WSL).
Aucun réseau, aucun CLI : `demander()` est remplacé par un double.
"""
from unittest.mock import patch

from django.contrib.auth.models import Group, User
from django.test import TestCase, override_settings

from wama.common.services.assistant_engine import run_assistant_turn
from wama.common.services.claude_code import subscription_allowed


class QuiPeutConsommerLAbonnementTests(TestCase):

    def test_un_utilisateur_ordinaire_n_y_a_pas_droit(self):
        self.assertFalse(subscription_allowed(User.objects.create(username='alice')))

    def test_un_anonyme_n_y_a_pas_droit(self):
        from django.contrib.auth.models import AnonymousUser
        self.assertFalse(subscription_allowed(AnonymousUser()))
        self.assertFalse(subscription_allowed(None))

    def test_un_superutilisateur_y_a_droit(self):
        self.assertTrue(subscription_allowed(
            User.objects.create(username='fabien', is_superuser=True)))

    def test_the_profile_tier_decides_and_a_legacy_group_opens_nothing(self):
        """Le NIVEAU du profil est la seule définition du rôle (décision de Fabien, 2026-10-21).
        La garde acceptait jusque-là aussi les groupes hérités `dev` / `admin` / `developpeur` :
        un second vocabulaire, que rien ne tenait d'accord avec le niveau."""
        from wama.accounts.permissions import set_account_tier
        for tier in ('developpeur', 'admin'):
            user = User.objects.create(username=f'u-{tier}')
            set_account_tier(user, tier)
            self.assertTrue(subscription_allowed(user), f"niveau {tier} refusé")
        for group_name in ('dev', 'admin', 'developpeur'):
            user = User.objects.create(username=f'g-{group_name}')
            user.groups.add(Group.objects.get_or_create(name=group_name)[0])
            self.assertFalse(subscription_allowed(user), f"le groupe {group_name} ouvre encore")


class LaGardeEstAuPassageObligeTests(TestCase):
    """Le menu de l'UI ne garde RIEN : la vraie garde est dans le moteur, que les trois
    surfaces (web, API v1, passerelle Discord) traversent toutes."""

    def test_un_utilisateur_ordinaire_qui_poste_le_provider_est_refuse(self):
        alice = User.objects.create(username='alice')
        with patch('wama.common.services.claude_code.demander') as cli:
            resultat = run_assistant_turn(alice, 'audite le dépôt', provider='claude-abo')
        self.assertEqual(resultat.get('status'), 403)
        # Le CLI ne doit même pas être atteint : pas de process, pas de crédit consommé.
        cli.assert_not_called()

    def test_un_admin_atteint_bien_le_cli_de_l_abonnement(self):
        fabien = User.objects.create(username='fabien', is_superuser=True)
        with patch('wama.common.services.claude_code.demander',
                   return_value={'success': True, 'texte': 'réponse abonnement',
                                 'cout_usd': 0.99, 'duree_ms': 3300}) as cli:
            resultat = run_assistant_turn(fabien, 'où vit le nommage de sortie ?',
                                          provider='claude-abo')
        cli.assert_called_once()
        self.assertEqual(resultat.get('response'), 'réponse abonnement')

    def test_l_historique_est_replie_dans_le_prompt(self):
        """⚠ `claude -p` est SANS ÉTAT (process neuf à chaque appel, jamais `--resume`) :
        sans repli de l'historique, l'assistant serait amnésique d'un message à l'autre
        alors que la surface affiche un fil continu."""
        fabien = User.objects.create(username='fabien', is_superuser=True)
        historique = [{'role': 'user', 'content': 'je travaille sur le converter'},
                      {'role': 'assistant', 'content': 'noté'}]
        with patch('wama.common.services.claude_code.demander',
                   return_value={'success': True, 'texte': 'ok', 'cout_usd': None}) as cli:
            run_assistant_turn(fabien, 'et ses tests ?', provider='claude-abo',
                               history=historique)
        prompt = cli.call_args.args[0]
        self.assertIn('je travaille sur le converter', prompt)
        self.assertIn('et ses tests ?', prompt)


@override_settings(SECRET_KEY='k' * 50, SECRET_KEY_FALLBACKS=[])
class LEcranEtLaGardeNeDiverjentPasTests(TestCase):
    """
    ⚠ Le défaut que ces tests empêchent de revenir (trouvé le 2026-08-31 en écrivant la
    ligne d'UI, CORRIGÉ depuis) : `views.home` reposait alors `is_admin` avec **`is_staff`**
    — un TROISIÈME vocabulaire de rôle, différent de la garde. Gater l'option dessus aurait
    fait diverger l'écran de la garde DANS LES DEUX SENS : un membre du groupe `dev`
    autorisé par le moteur sans jamais voir l'option, et un compte `is_staff` voyant une
    option refusée.

    « Deux mesures qui ne répondent pas à la même question ne divergent pas » : ici, elles
    doivent répondre à la MÊME — la liste des modèles servie par le sélecteur commun
    (l'endpoint d'options, `OPTIONS` ci-dessous ; l'ex-`chat_provider_choices` est retirée)
    applique le prédicat unique de la garde.

    2026-09-15 : l'option exige en plus le jeton PERSONNEL et un niveau cloud qui l'autorise
    (même règle que les clés d'API). Les profils ci-dessous les posent donc, pour que la seule
    variable mesurée reste le RÔLE.
    """

    #: 2026-09-16 : l'abonnement n'est plus une option écrite dans le gabarit — c'est une ligne
    #: DÉCLARÉE du catalogue, servie par le sélecteur COMMUN. L'écran se mesure donc là où il se
    #: remplit : l'endpoint d'options, avec les clés de l'utilisateur.
    OPTIONS = '/model-manager/api/models/options/?model_type=llm,vlm&cloud=assistant'
    MODELE = 'claude_code:default'

    def _ouvrir(self, user, jeton=True, niveau='cloud_allowed'):
        from wama.accounts.models import UserApiKey
        from wama.model_manager.services.cloud_models import refresh_key
        user.profile.cloud_policy = niveau
        # L'abonnement est un hébergeur TIERS : « ouvrir » le cloud à ce compte, c'est aussi
        # relever son plafond d'hébergement (second axe, 2026-10-03).
        user.profile.cloud_hosting_max = 'third_party'
        user.profile.save()
        if jeton:
            # `refresh_key` passe par la synchronisation commune (2026-09-18) : découverte
            # réduite à sa source cloud, ni disque ni Ollama, et pas d'écriture du corpus.
            from wama.model_manager.tests.tests_cloud_models import _sync_cloud_seul
            _sync_cloud_seul(self)
            refresh_key(UserApiKey.objects.create(user=user, source='claude_code',
                                                  api_key='jeton'))
        return user

    def _options(self, user):
        self.client.force_login(user)
        # Toutes les options, quel que soit leur groupe : la liste est rangée par ORIGINE
        # depuis le 2026-10-05 (« WAMA local », « Albert API »…).
        groupes = [o for g in self.client.get(self.OPTIONS).json()['groups']
                   for o in g['options']]
        return [(o[0] if isinstance(o, list) else o['value']) for o in groupes]

    def test_a_developer_tier_account_sees_the_subscription_though_not_staff(self):
        from wama.accounts.permissions import set_account_tier
        user = User.objects.create_user('devguy', password='x')
        set_account_tier(user, 'developpeur')
        self.assertFalse(user.is_staff, "prérequis du test : ce compte n'est PAS staff")
        self.assertIn(self.MODELE, self._options(self._ouvrir(user)))

    def test_un_utilisateur_ordinaire_ne_voit_pas_l_abonnement(self):
        # Le jeton d'un autre ne lui ouvre rien : la liste suit SES clés.
        self._ouvrir(User.objects.create_user('proprietaire', password='x', is_superuser=True))
        alice = self._ouvrir(User.objects.create_user('alice', password='x'), jeton=False)
        self.assertNotIn(self.MODELE, self._options(alice))

    def test_sans_jeton_ou_en_local_un_developpeur_ne_voit_pas_l_abonnement(self):
        sans_jeton = User.objects.create_user('dev_sans_jeton', password='x', is_superuser=True)
        self.assertNotIn(self.MODELE, self._options(self._ouvrir(sans_jeton, jeton=False)))
        en_local = User.objects.create_user('dev_local', password='x', is_superuser=True)
        self.assertNotIn(self.MODELE, self._options(self._ouvrir(en_local, niveau='local_only')))

    def test_tout_compte_qui_voit_l_abonnement_est_bien_autorise_par_la_garde(self):
        """L'invariant, énoncé dans les deux sens sur un échantillon de profils."""
        profils = [
            ('ordinaire', {}, None),
            ('staff_seul', {'is_staff': True}, None),
            ('superutilisateur', {'is_superuser': True}, None),
            ('groupe_dev', {}, 'dev'),
            ('groupe_developpeur', {}, 'developpeur'),
        ]
        for nom, attributs, groupe in profils:
            user = User.objects.create_user(nom, password='x', **attributs)
            if groupe:
                user.groups.add(Group.objects.get_or_create(name=groupe)[0])
            visible = self.MODELE in self._options(self._ouvrir(user))
            self.assertEqual(visible, subscription_allowed(user),
                             f"écran et garde divergent pour « {nom} »")


class AFailureMustBeReadableTests(TestCase):
    """Le MESSAGE d'échec, pas la télémétrie (mesuré le 2026-09-23).

    Un appel réel a échoué le 22/09 depuis Discord ; l'utilisateur a reçu
    `Claude Code a échoué (code 1) : {"duration_api_ms":0,"stop_reason":"stop_sequence",…` —
    la raison était au-delà des 500 caractères conservés, dans le champ `result`. Le petit
    modèle local a lu ce charabia comme une impossibilité et a répondu « je ne peux pas
    lancer Claude Code », après l'avoir lancé. *Une erreur illisible se propage en fausse
    incapacité.*"""

    def _failure(self, stdout='', stderr='', code=1):
        from wama.common.services.claude_code import _failure_message
        return _failure_message(code, stdout, stderr)

    def test_the_reason_is_extracted_from_the_json_however_deep_in_the_output(self):
        import json
        raw = json.dumps({
            'duration_api_ms': 0, 'stop_reason': 'stop_sequence',
            'session_id': 'x' * 400,
            'usage': {'input_tokens': 0, 'output_tokens': 0},
            'is_error': True, 'subtype': 'error_during_execution',
            'result': "Claude AI usage limit reached",
        })
        message = self._failure(stdout=raw)
        self.assertIn('Claude AI usage limit reached', message)
        self.assertNotIn('duration_api_ms', message)

    def test_without_a_result_the_failure_family_is_still_named(self):
        import json
        message = self._failure(stdout=json.dumps({'subtype': 'error_max_turns',
                                                 'api_error_status': 429, 'result': ''}))
        self.assertIn('error_max_turns', message)
        self.assertIn('429', message)

    def test_a_non_json_or_empty_output_falls_back_to_stderr(self):
        self.assertIn('commande introuvable',
                      self._failure(stdout='', stderr='commande introuvable'))
        self.assertIn('bruit', self._failure(stdout='bruit', stderr=''))
        self.assertIn('aucun détail', self._failure())

    def test_the_tool_hands_that_message_to_the_assistant(self):
        """Contre-épreuve de bout en bout : c'est bien CE texte que le modèle reçoit."""
        from unittest.mock import patch

        from wama.tool_api import ask_claude_code

        user = User.objects.create(username='dev-legible', is_superuser=True)
        with patch('wama.common.services.claude_code.demander',
                   return_value={'success': False, 'error': 'Claude Code a échoué (code 1) : '
                                                            'Claude AI usage limit reached'}):
            result = ask_claude_code(user, 'audite le dépôt')
        self.assertIn('usage limit reached', result.get('error', ''))

    def test_a_timeout_names_the_delay_of_the_call_and_the_tool_names_its_way(self):
        """2026-11-17, relevé de `tool_usage` : 60 et 120 s choisis par l'assistant le 07/11, et le
        refus en donnait pour cause le jeton OAuth (qui cède après 10 à 15 min) ; l'outil ne disait
        pas où va une question plus longue que le tour."""
        import subprocess
        from unittest.mock import patch

        from wama.common.services import claude_code
        from wama.tool_api import ask_claude_code

        # La porte de confidentialité est tenue à l'écart (2026-12-25) : `subprocess.run`, remplacé
        # ici pour TOUT le processus, levait aussi dans la détection en process des tests — le
        # refus lu était alors le sien (« détection impossible (TimeoutExpired) »), après une à
        # trois minutes de chargement des détecteurs.
        with patch('wama.common.privacy.gate.privacy_gate', return_value=None), \
                patch.object(claude_code, 'prepare', return_value={'argv': ['claude'], 'env': {}}), \
                patch.object(claude_code.subprocess, 'run',
                             side_effect=subprocess.TimeoutExpired(cmd='claude', timeout=60)):
            timed_out = claude_code.demander('question', delai=60)
        self.assertEqual((False, True), (timed_out['success'], timed_out.get('timed_out')))
        self.assertIn('60 s', timed_out['error'])
        self.assertNotIn('jeton', timed_out['error'])
        user = User.objects.create(username='dev-timeout', is_superuser=True)
        with patch('wama.common.services.claude_code.demander', return_value=timed_out):
            self.assertIn('dev_claude_code', ask_claude_code(user, 'lis le dépôt', timeout=60)['error'])
        with patch('wama.common.services.claude_code.demander',
                   return_value={'success': False, 'error': 'refus'}):
            self.assertEqual('refus', ask_claude_code(user, 'lis le dépôt')['error'])


@override_settings(SECRET_KEY='k' * 50, SECRET_KEY_FALLBACKS=[])
class SubscriptionModelsTests(TestCase):
    """L'abonnement a PLUSIEURS modèles, et dit lequel a répondu (2026-10-04).

    Question de Fabien : « en abonnement je n'ai accès qu'à un seul modèle et je ne sais même pas
    lequel ». La source déclarait une ligne unique, et l'identifiant choisi au sélecteur était
    abandonné avant l'appel. Les modèles sont les ALIAS du CLI (`claude --model`), DÉCLARÉS sur
    la source ; le modèle réellement servi se lit dans la réponse du CLI.
    Aucun réseau, aucun CLI : `subprocess.run` est remplacé par un double.
    """

    ANSWER = ('{"result": "ok", "total_cost_usd": 0.03, "duration_ms": 1200, "modelUsage": {'
              '"claude-haiku-4-5": {"outputTokens": 12}, "claude-opus-5-5": {"outputTokens": 480}}}')

    def _run_cli(self, **kwargs):
        from unittest.mock import Mock
        from wama.common.services import claude_code
        done = Mock(returncode=0, stdout=self.ANSWER, stderr='')
        with patch.object(claude_code, 'chemin_cli', return_value='claude'), \
                patch.object(claude_code.subprocess, 'run', return_value=done) as run:
            result = claude_code.demander('question', **kwargs)
        return result, run

    def test_the_source_lists_the_aliases_of_the_cli(self):
        from wama.common.services.claude_code import declared_model_ids
        self.assertEqual(('default', 'fable', 'opus', 'sonnet'), declared_model_ids())

    def test_a_chosen_alias_reaches_the_cli(self):
        result, run = self._run_cli(model='opus')
        command = run.call_args.args[0]
        self.assertEqual(['--model', 'opus'], command[command.index('--model'):][:2])
        self.assertTrue(result['success'])

    def test_a_long_prompt_goes_by_standard_input_never_in_the_command(self):
        """2026-12-25 — the arbiter of a council (the question, the opinions, their reviews) failed
        in « claude.exe: Invalid argument » : the command line of a Windows binary is bounded. Past
        `PROMPT_ARG_CHARS` the prompt leaves the command and is given on standard input ; under it
        the call is the one of before. The detached task keeps its command whole (it has no input)."""
        from unittest.mock import Mock
        from wama.common.services import claude_code
        done = Mock(returncode=0, stdout=self.ANSWER, stderr='')
        long = 'é' * (claude_code.PROMPT_ARG_CHARS + 1)
        # Sans la porte de confidentialité : sa détection en process, sur 20 000 caractères, coûtait
        # plusieurs minutes à ce seul test, et lisait elle aussi le faux `subprocess.run`.
        with patch('wama.common.privacy.gate.privacy_gate', return_value=None), \
                patch.object(claude_code, 'chemin_cli', return_value='claude'), \
                patch.object(claude_code.subprocess, 'run', return_value=done) as run:
            self.assertTrue(claude_code.demander(long, model='opus', mcp=False, outils=())['success'])
            command, kwargs = run.call_args.args[0], run.call_args.kwargs
            self.assertEqual((['claude', '-p', '--output-format', 'json', '--model', 'opus',
                               '--disallowedTools', *claude_code.GIT_WRITE_RULES, '--tools', ''], long, 'utf-8'),
                             (command, kwargs.get('input'), kwargs.get('encoding')))
            claude_code.demander('question')
            command, kwargs = run.call_args.args[0], run.call_args.kwargs
            self.assertEqual((['claude', '-p', 'question'], False), (command[:3], 'input' in kwargs))
            detached = claude_code.prepare(long)
        self.assertEqual((long, None), (detached['argv'][2], detached['input']))

    def test_the_default_model_lets_the_cli_choose(self):
        """Contre-épreuve : « défaut » (ou rien) ne passe aucun `--model` — le comportement d'avant."""
        for model in ('default', ''):
            _result, run = self._run_cli(model=model)
            self.assertNotIn('--model', run.call_args.args[0], repr(model))

    def test_an_undeclared_model_never_reaches_the_cli(self):
        result, run = self._run_cli(model='claude-opus-5-5; rm -rf /')
        self.assertFalse(result['success'])
        self.assertIn('non déclaré', result['error'])
        run.assert_not_called()

    def test_the_served_model_is_read_from_the_answer(self):
        from wama.common.services.claude_code import _lire_sortie
        result, _run = self._run_cli(model='opus')
        self.assertEqual('claude-opus-5-5', result['modele'], 'celui qui a produit le plus de texte')
        # Une réponse qui ne le dit pas ne fait rien inventer.
        self.assertEqual('', _lire_sortie('{"result": "ok"}')['modele'])

    def test_the_turn_label_names_the_model_that_really_answered(self):
        fabien = User.objects.create(username='fabien_models', is_superuser=True)
        with patch('wama.common.services.claude_code.demander',
                   return_value={'success': True, 'texte': 'réponse', 'cout_usd': 0.03,
                                 'modele': 'claude-opus-5-5'}) as cli:
            result = run_assistant_turn(fabien, 'bonjour', provider='claude-abo', model='opus')
        self.assertEqual('opus', cli.call_args.kwargs['model'])
        self.assertEqual('claude-abo (opus → claude-opus-5-5)', result['model'])

    def test_a_silent_answer_keeps_the_plain_label(self):
        fabien = User.objects.create(username='fabien_silent', is_superuser=True)
        with patch('wama.common.services.claude_code.demander',
                   return_value={'success': True, 'texte': 'réponse', 'cout_usd': None}):
            result = run_assistant_turn(fabien, 'bonjour', provider='claude-abo', model='opus')
        self.assertEqual('claude-abo (opus)', result['model'])

    def test_every_declared_model_enters_the_catalogue_with_its_origin(self):
        from wama.accounts.models import UserApiKey
        from wama.model_manager.models import AIModel
        from wama.model_manager.services.cloud_models import refresh_key
        from wama.model_manager.tests.tests_cloud_models import _sync_cloud_seul
        user = User.objects.create(username='abo_catalogue', is_superuser=True)
        _sync_cloud_seul(self)
        row = UserApiKey.objects.create(user=user, source='claude_code', api_key='jeton')
        with patch('requests.get') as network:
            self.assertEqual((4, ''), refresh_key(row))
        network.assert_not_called()
        row.refresh_from_db()
        self.assertEqual(['claude_code:default', 'claude_code:fable', 'claude_code:opus',
                          'claude_code:sonnet'], sorted(row.open_models))
        opus = AIModel.objects.get(model_key='claude_code:opus')
        self.assertEqual('Claude Code — Opus', opus.name)
        self.assertIn('“opus” alias', opus.description)
        self.assertEqual('Cloud commercial · Claude Code · abonnement', opus.origin_label)


class TokenShapeTests(TestCase):
    """Un jeton TRONQUÉ se dit là où on l'a collé, pas en « 401 » au premier usage (2026-10-26).

    Vécu : le jeton d'abonnement d'un profil, collé le 15/09, n'avait pas son début (92
    caractères sans `sk-ant-oat01-`). Tant qu'il n'atteignait pas le CLI (avant `WSLENV`, le
    23/10), le CLI répondait avec les identifiants de la machine — le défaut était invisible.
    La forme est DÉCLARÉE sur la source (`ExternalSource.api_key_prefix`), mesurée sur des clés
    réelles ; une source qui n'en déclare pas n'est pas contrôlée."""

    TRUNCATED = 'tail_of-a-token-whose-beginning-was-lost'
    WELL_FORMED = 'sk-ant-oat01-well-formed-fake'

    def _developer(self):
        user = User.objects.create(username='token_shape_dev', is_superuser=True)
        user.profile.cloud_policy = 'cloud_allowed'
        user.profile.cloud_hosting_max = 'third_party'
        user.profile.save()
        return user

    def test_a_truncated_subscription_token_is_refused_at_entry(self):
        from wama.accounts.api_keys import store_key
        from wama.accounts.models import UserApiKey
        user = self._developer()
        result = store_key(UserApiKey(user=user, source='claude_code'), self.TRUNCATED)
        self.assertEqual(400, result['status'])
        self.assertIn('sk-ant-oat', result['error'])
        self.assertFalse(UserApiKey.objects.filter(user=user, source='claude_code').exists())

    def test_a_well_formed_token_is_stored(self):
        """Contre-épreuve : le contrôle ne refuse que ce qui n'a pas la forme."""
        from wama.accounts.api_keys import store_key
        from wama.accounts.models import UserApiKey
        user = self._developer()
        with patch('requests.get'):
            result = store_key(UserApiKey(user=user, source='claude_code'), self.WELL_FORMED)
        self.assertEqual(200, result['status'], result)
        self.assertTrue(UserApiKey.objects.filter(user=user, source='claude_code').exists())

    def test_a_line_break_inside_a_key_is_refused(self):
        from wama.accounts.api_keys import key_shape_error
        self.assertTrue(key_shape_error('claude_code', 'sk-ant-oat01-first-half\nsecond-half'))
        self.assertTrue(key_shape_error('anthropic', 'sk-ant-api03-first half'))
        self.assertEqual('', key_shape_error('anthropic', 'sk-ant-api03-whole'))

    def test_a_source_without_a_declared_shape_is_not_checked(self):
        from wama.accounts.api_keys import key_shape_error
        from wama.common import external_sources
        self.assertEqual('', external_sources.get('albert').api_key_prefix)
        self.assertEqual('', key_shape_error('albert', 'any shape at all'))
        self.assertEqual('', key_shape_error('no-such-source', 'whatever'))

    def test_a_stored_truncated_token_is_named_before_the_cli_runs(self):
        """Le jeton déposé AVANT ce contrôle : `prepare` le dit, le CLI n'est pas lancé."""
        from wama.accounts.models import UserApiKey
        from wama.common.services import claude_code
        user = self._developer()
        UserApiKey.objects.create(user=user, source='claude_code', api_key=self.TRUNCATED)
        with patch.object(claude_code, 'chemin_cli', return_value='claude'), \
                patch.object(claude_code.subprocess, 'run') as run:
            result = claude_code.demander('question', user=user)
        self.assertFalse(result['success'])
        self.assertIn('incomplet', result['error'])
        run.assert_not_called()
