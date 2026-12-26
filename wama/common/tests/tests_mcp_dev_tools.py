"""
Surface MCP « wama-dev » (2026-09-15, étape 3) — outils de développement dans un process séparé.

⚠ CE QUE CES GARDES PROTÈGENT, et aucun de ces défauts ne lève d'exception :
  1. §16 : les outils de dev ne doivent JAMAIS être chargés dans le process de prod — seul un
     import vérifié dans un process neuf le prouve ;
  2. les droits sont vérifiés à CHAQUE appel, pas seulement à la liste (un client peut appeler
     un outil qu'on ne lui a pas annoncé) ;
  3. un argument non déclaré ou une valeur lue comme une option n'arrive jamais à la commande ;
  4. `app_regen_check` ne reçoit jamais `--force` : sa garde (refus sur dev/main) reste entière ;
  5. le prédicat développeur lit le VRAI champ de tier (`account_tier`) — la version d'avant
     lisait `profile.tier`, inexistant, et aucun test ne le voyait.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest import mock

import anyio
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import SimpleTestCase, TestCase

from wama.common.services import dev_tools, mcp_server


class PredicatDeveloppeurTest(TestCase):

    def _user(self, name):
        return get_user_model().objects.create_user(name, password='x')

    def test_un_utilisateur_ordinaire_n_est_pas_developpeur(self):
        from wama.accounts.permissions import is_developer
        self.assertFalse(is_developer(self._user('ordinaire')))
        self.assertFalse(is_developer(None))

    def test_a_legacy_group_no_longer_makes_a_developer(self):
        """Le NIVEAU du profil est la seule définition (décision de Fabien, 2026-10-21) : les
        groupes hérités de `accounts/0002` faisaient un développeur, ils ne font plus rien."""
        from wama.accounts.permissions import is_developer
        for group_name in ('dev', 'admin', 'developpeur'):
            with self.subTest(group=group_name):
                user = self._user(f'g_{group_name}')
                user.groups.add(Group.objects.get_or_create(name=group_name)[0])
                self.assertFalse(is_developer(user))

    def test_le_TIER_developpeur_suffit_sans_groupe(self):
        """La branche qui était MORTE : `profile.tier` n'existe pas, le champ est `account_tier`."""
        from wama.accounts.models import UserProfile
        from wama.accounts.permissions import is_developer
        from wama.common.services.claude_code import subscription_allowed
        user = self._user('tier_dev')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.account_tier = 'developpeur'
        profile.save()
        user = get_user_model().objects.get(pk=user.pk)       # relire le profil
        self.assertTrue(is_developer(user))
        self.assertTrue(subscription_allowed(user), "l'abonnement délègue au même prédicat")


class ArgumentsTest(SimpleTestCase):

    def test_un_role_construit_une_liste_d_arguments(self):
        argv = dev_tools.role_command('librarian', {'dist': 'requests'}, provider='albert')
        self.assertTrue(argv[1].endswith('run_librarian.py'))
        self.assertEqual(['--dist', 'requests', '--provider', 'albert'], argv[2:])

    def test_un_booleen_devient_une_option_sans_valeur(self):
        argv = dev_tools.role_command('scout', {'hf': 'org/x', 'dry_run': True})
        self.assertIn('--dry-run', argv)
        self.assertNotIn('True', argv)

    def test_un_role_ou_un_argument_inconnu_est_refuse(self):
        with self.assertRaises(dev_tools.DevToolError):
            dev_tools.role_command('audit')
        with self.assertRaises(dev_tools.DevToolError):
            dev_tools.role_command('librarian', {'output': '/etc/passwd'})

    def test_une_valeur_lue_comme_option_ou_multiligne_est_refusee(self):
        for valeur in ('--force', '-x', 'a\nb', ''):
            with self.subTest(valeur=valeur):
                with self.assertRaises(dev_tools.DevToolError):
                    dev_tools.role_command('librarian', {'dist': valeur})

    def test_the_model_timeout_is_admitted_by_every_role_and_checked(self):
        """`llm_timeout` is WAMA's rule, not the model's (2026-11-10): every role takes it, as a
        whole number of seconds, 0 = no limit."""
        for role, spec in dev_tools.ROLES.items():
            first = next(iter(spec['args']))
            args = {first: True if spec['args'][first] is bool else 'x', 'llm_timeout': 3600,
                    'num_ctx': 65536}
            with self.subTest(role=role):
                argv = dev_tools.role_command(role, args)
                self.assertEqual('3600', argv[argv.index('--llm-timeout') + 1])
                self.assertEqual('65536', argv[argv.index('--num-ctx') + 1])
        for wrong in (-1, 'soon'):
            with self.subTest(wrong=wrong), self.assertRaises(dev_tools.DevToolError):
                dev_tools.role_command('backend', {'catalog': 'k:m', 'llm_timeout': wrong})

    def test_every_argument_the_surface_admits_is_an_option_of_its_script(self):
        """La surface et le script disent la MÊME option (2026-11-17, relevé de `tool_usage` :
        `integrator` admettait `besoin` quand `app` et `repo_app` disent `need` ; l'assistant
        passait `need`, refusé). Lu par AST dans le script, et dans `role_utils.add_llm_arguments`
        pour un script qui l'appelle (les options communes : `--force`, `--llm-timeout`…) : un nom
        admis qu'aucun des deux ne déclare partirait en option inconnue du rôle."""
        import ast

        def options(tree) -> set:
            return {node.value for node in ast.walk(tree) if isinstance(node, ast.Constant)
                    and isinstance(node.value, str) and node.value.startswith('--')}

        def option(name):
            return '--' + name.replace('_', '-')

        dev_ai = dev_tools.base_dir() / 'wama-dev-ai'
        shared = next(options(node) for node in ast.walk(ast.parse(
            (dev_ai / 'role_utils.py').read_text(encoding='utf-8')))
            if isinstance(node, ast.FunctionDef) and node.name == 'add_llm_arguments')
        self.assertLessEqual({option(n) for n in dev_tools.COMMON_ROLE_ARGS}, shared)
        for role, spec in dev_tools.ROLES.items():
            script = (dev_ai / spec['script']).read_text(encoding='utf-8')
            declared = options(ast.parse(script)) | (
                shared if 'add_llm_arguments(' in script else set())
            for name in spec['args']:
                with self.subTest(role=role, argument=name):
                    self.assertIn(option(name), declared)

    def test_le_bac_a_sable_exige_ses_arguments(self):
        self.assertEqual(['app_sandbox', 'list'], dev_tools.sandbox_command('list')[2:])
        self.assertEqual(['app_sandbox', 'create', 'converter', '--owner', 'fab'],
                         dev_tools.sandbox_command('create', 'converter', owner='fab')[2:])
        with self.assertRaises(dev_tools.DevToolError):
            dev_tools.sandbox_command('substitute', 'converter_01')
        with self.assertRaises(dev_tools.DevToolError):
            dev_tools.sandbox_command('rm')

    def test_le_harnais_ne_recoit_jamais_force(self):
        self.assertNotIn('--force', dev_tools.regen_check_command('converter'))


class TachesTest(SimpleTestCase):
    """Cycle RÉEL d'une tâche détachée, avec une commande inoffensive."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = mock.patch.object(dev_tools, 'jobs_dir', return_value=Path(self.tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def _attendre(self, job_id, secondes=20):
        for _ in range(secondes * 10):
            state = dev_tools.job_state(job_id)
            if state['status'] != 'running':
                return state
            time.sleep(0.1)
        self.fail("la tâche n'a pas fini")

    def test_une_tache_reussie_rend_son_journal(self):
        user = mock.Mock(username='dev')
        job = dev_tools.start_job(user, 'essai', [sys.executable, '-c', "print('bonjour')"])
        state = self._attendre(job['job_id'])
        self.assertEqual('done', state['status'])
        self.assertEqual(0, state['returncode'])
        self.assertIn('bonjour', state['log_tail'])

    def test_une_tache_en_echec_le_dit(self):
        job = dev_tools.start_job(mock.Mock(username='dev'), 'essai',
                                  [sys.executable, '-c', 'raise SystemExit(3)'])
        state = self._attendre(job['job_id'])
        self.assertEqual('failed', state['status'])
        self.assertEqual(3, state['returncode'])

    def test_un_identifiant_forge_est_refuse(self):
        with self.assertRaises(dev_tools.DevToolError):
            dev_tools.job_state('../../etc/passwd')


class DroitsEtSurfaceTest(TestCase):

    def setUp(self):
        self.ordinaire = get_user_model().objects.create_user('mcp_dev_ordinaire', password='x')
        self.dev = get_user_model().objects.create_user('mcp_dev_dev', password='x')
        from wama.accounts.permissions import set_account_tier
        set_account_tier(self.dev, 'developpeur')

    def test_un_non_developpeur_ne_voit_ni_n_appelle_rien(self):
        self.assertEqual([], dev_tools.tools_for(self.ordinaire))
        with mock.patch.object(dev_tools, 'start_job') as lancement:
            res = dev_tools.call(self.ordinaire, 'dev_sandbox', {'action': 'list'})
        self.assertEqual('forbidden', res['error'])
        lancement.assert_not_called()

    def test_a_visitor_or_a_call_without_account_launches_no_development_task(self):
        """2026-12-25 (Fabien : « un utilisateur sans compte n'a aucune capacité de lancer une tâche
        de dev. C'est normalement clairement bridé ») : a visitor, and a call that names no account,
        see no development tool, launch no role and apply no proposal. Only a process of the system
        (a role started at the terminal, the night's code bench) runs a role without an account."""
        from django.contrib.auth.models import AnonymousUser
        for who in (AnonymousUser(), None, self.ordinaire):
            with self.subTest(who=who):
                self.assertEqual([], dev_tools.tools_for(who))
                with mock.patch.object(dev_tools, 'start_job') as launched:
                    res = dev_tools.call(who, 'dev_run_role',
                                         {'role': 'task', 'args': {'task': 'x', 'files': 'wama/a.py', 'write': True}})
                self.assertEqual('forbidden', res['error'])
                launched.assert_not_called()
                with mock.patch.object(dev_tools.subprocess, 'run') as ran:
                    refused = dev_tools.decide_task_output(who, 'task_x.json', True)
                self.assertFalse(refused['done'])
                self.assertIn('administrateur', refused['reason'])
                ran.assert_not_called()

    def test_the_launch_of_a_task_says_whether_it_will_propose_a_change(self):
        """2026-12-26, first debugging trial: launched without `write`, the role only answered while the
        assistant announced a fix to the user. The launch says its mode."""
        for write, said in ((True, 'PROPOSÉS'), (False, 'write=true')):
            with self.subTest(write=write), \
                    mock.patch.object(dev_tools, 'role_model',
                                      return_value={'key': 'k', 'provider': '', 'model': ''}), \
                    mock.patch.object(dev_tools, 'start_job', return_value={'job_id': 'j'}):
                job = dev_tools.call(self.dev, 'dev_run_role',
                                     {'role': 'task', 'args': {'task': 'x', 'files': 'wama/a.py', 'write': write}})
            self.assertIn(said, job['mode'])

    def test_un_developpeur_voit_les_outils_de_dev(self):
        noms = sorted(t.name for t in dev_tools.tools_for(self.dev))
        self.assertEqual(sorted(set(dev_tools.DEV_TOOLS) - dev_tools.ADMIN_ONLY), noms)

    def test_un_refus_d_argument_devient_une_erreur_lisible(self):
        res = dev_tools.call(self.dev, 'dev_run_role', {'role': 'librarian',
                                                        'args': {'dist': '--evil'}})
        self.assertIn('refusée', res['error'])

    def test_la_surface_dev_sert_les_outils_de_dev_par_le_protocole(self):
        import os as _os

        async def main():
            from mcp.shared.memory import create_connected_server_and_client_session
            server = mcp_server.build_server(fixed_user=self.dev, surface=mcp_server.SURFACE_DEV)
            async with create_connected_server_and_client_session(server) as session:
                return sorted(t.name for t in (await session.list_tools()).tools)

        # ⚠ Prédicat DOUBLÉ ici : sous `anyio.run`, Django ouvre une connexion propre au contexte
        # asynchrone, qui ne voit pas les groupes créés dans la transaction du test. Le prédicat
        # est gardé en synchrone par `PredicatDeveloppeurTest` ; ce test garde le TRANSPORT.
        with mock.patch.object(mcp_server, '_run_sync', lambda fn: _inline(fn)), \
                mock.patch.dict(_os.environ, {'DJANGO_ALLOW_ASYNC_UNSAFE': 'true'}), \
                mock.patch('wama.accounts.permissions.is_developer', return_value=True):
            noms = anyio.run(main)
        self.assertEqual(sorted(set(dev_tools.DEV_TOOLS) - dev_tools.ADMIN_ONLY), noms)
        self.assertFalse(set(noms) & set(__import__('wama.tool_api', fromlist=['x']).TOOL_REGISTRY))


async def _inline(fn):
    return fn()


class SeparationDesProcessTest(SimpleTestCase):
    """§16 : lancer la surface `wama` ne charge JAMAIS les outils de développement.

    Vérifié dans un process NEUF — dans celui des tests, le module est déjà importé par ce fichier."""

    def test_la_surface_prod_n_importe_pas_les_outils_de_dev(self):
        code = ("import os,sys,django;os.environ.setdefault('DJANGO_SETTINGS_MODULE','wama.settings');"
                "django.setup();"
                "from wama.common.services import mcp_server;mcp_server.build_server();"
                "import wama.tool_api;"
                "print(json.dumps('wama.common.services.dev_tools' in sys.modules))")
        res = subprocess.run([sys.executable, '-c', 'import json;' + code],
                             capture_output=True, text=True, cwd=str(settings.BASE_DIR),
                             timeout=300)
        self.assertEqual(0, res.returncode, res.stderr[-800:])
        self.assertEqual('false', res.stdout.strip().splitlines()[-1])
