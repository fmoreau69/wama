"""Le VIVIER des backends — dérivation (`services/backend_inventory.py`) et sa page.

POURQUOI CE FICHIER (demande Fabien 2026-09-03) : « un registre des backends pour simplifier
le travail du LLM qui devra piocher dans le vivier pour s'inspirer du plus approchant, et me
permettre d'avoir une vision d'ensemble ». Le registre est DÉRIVÉ — il ne stocke rien, donc
il n'a pas de rafraîchisseur à tester ; ce qui doit être tenu, c'est **qu'il ne rate rien** et
**qu'il ne surestime rien**.

Les invariants génériques des registres (url résolvable, source déclarée, `count` qui ne lève
jamais, cohérence nature/exécution) sont déjà tenus par `tests_registries.py` et s'appliquent
tout seuls à `backends` — c'est le bénéfice de l'uniformité, on ne les recopie pas ici.

Deux défauts MESURÉS à l'écriture, chacun devenu un test :
  1. balayer le seul `__init__` du paquet ratait 4 apps sur 9 (leurs classes vivent dans des
     sous-modules) — *un inventaire qui rate des entrées est pire qu'aucun inventaire* ;
  2. `AIModel.backend_ref` porte un nom d'APP, pas de backend : fabriquer un lien fin là où
     il n'y en a pas aurait maquillé le chantier au lieu de le montrer.
"""
import sys
import textwrap
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from django.test import SimpleTestCase, TestCase

from wama.common.services import backend_inventory as bi


class DerivationDuVivierTest(TestCase):
    """Sur les apps RÉELLES : le vivier reflète les déclarations, sans en inventer."""

    @classmethod
    def setUpTestData(cls):
        # The same inventory, watched: how often it reads the environments and asks for a module.
        from wama.common.services import library_index
        from wama.common.utils import service_supervision
        with mock.patch.object(service_supervision, 'executing_environments',
                               side_effect=service_supervision.executing_environments) as envs, \
                mock.patch.object(library_index, 'environment_has_module',
                                  side_effect=library_index.environment_has_module) as has:
            cls.inv = bi.inventory()
        cls.environment_reads = envs.call_count
        cls.module_questions = [(c.args[0].split('.')[0], c.args[1]) for c in has.call_args_list]
        cls.par_app = {a.app: a for a in cls.inv}

    def test_one_inventory_reads_the_environments_once_and_each_module_once(self):
        """2026-12-16: every backend asked « do my packages run somewhere? » on its own — 71 series,
        each re-reading the environments' declaration and import folders: 2 669 `stat` on `/mnt/d`,
        4.3 s of the backends page and of the registries page. The series shares one reading."""
        with_packages = [e for a in self.inv for e in a.entries if e.kind == 'classe' and e.packages]
        self.assertGreater(len(with_packages), 1, 'nothing asked: the guard would see nothing')
        self.assertEqual(1, self.environment_reads)
        self.assertEqual(len(self.module_questions), len(set(self.module_questions)),
                         'a module asked twice for the same environment in one inventory')

    def test_the_registry_count_is_the_page_count(self):
        """The registries page reads `count()` on the memorised pool of the resolution, not on a
        second full inventory (4.4 s): the same entries, those of the apps that are not twins."""
        expected = sum(len(a.entries) for a in self.inv if not a.generated_from)
        with mock.patch.object(bi, 'inventory', return_value=self.inv) as inventory:
            bi._RESOLVABLE_CACHE.clear()
            try:
                self.assertEqual(expected, bi.count())
                self.assertEqual(expected, bi.count())
            finally:
                bi._RESOLVABLE_CACHE.clear()
        self.assertEqual(1, inventory.call_count, 'the second count read a new inventory')

    def test_toute_app_a_paquet_backends_est_inventoriee(self):
        """Le balayage des SOUS-MODULES est la seule raison pour laquelle ces apps sont là."""
        import wama
        racine = Path(wama.__file__).parent
        attendues = {p.parent.parent.name for p in racine.glob('*/backends/__init__.py')}
        attendues.discard('common')                      # le contrat lui-même, pas une app
        manquantes = sorted(attendues - set(self.par_app))
        self.assertEqual(manquantes, [], "apps à paquet `backends/` absentes du vivier")

    def test_une_app_ROUTEE_expose_ses_natures_et_sa_saveur(self):
        routees = [a for a in self.inv if a.routes]
        self.assertTrue(routees, 'au moins une app routée (marche B1) doit exister')
        for a in routees:
            self.assertIn(a.flavor, bi.FLAVORS, f'{a.app} : saveur hors vocabulaire')
            natures_vues = {n for e in a.entries for n in e.natures}
            self.assertEqual(natures_vues, set(a.routes),
                             f'{a.app} : toute nature routée doit mener à une entrée')
            # La colonne de nature EFFECTIVE ne peut pas être vide : le corps composé la lit.
            # (Ma 1ʳᵉ version confondait les CLÉS de ROUTES — des natures — avec le NOM de la
            # colonne : elle a fait sortir converter, qui hérite du défaut `media_type`.)
            self.assertTrue(a.effective_nature, f'{a.app} : colonne de nature effective vide')
            if not a.declared_nature:
                self.assertEqual(a.effective_nature, 'media_type',
                                 'le seul défaut admis est celui du pilote')

    def test_une_app_SANS_routes_le_dit_au_lieu_de_paraitre_complete(self):
        for a in self.inv:
            if not a.routes:
                self.assertIn('ROUTES', a.missing,
                              f"{a.app} : l'absence de routage doit être NOMMÉE (trou marche B)")

    def test_chaque_entree_porte_une_signature_de_voisinage(self):
        # C'est LA donnée que le LLM trie pour trouver « le plus approchant ».
        for a in self.inv:
            for e in a.entries:
                self.assertTrue(e.signature and '→' in e.signature)
                self.assertIn(e.kind, ('route', 'classe'))
                self.assertTrue(e.path, f'{e.app}:{e.name} sans chemin d’import')

    def test_les_jumelles_sont_MARQUEES_et_hors_des_comptes(self):
        s = bi.summary()
        jumelles = [a for a in self.inv if a.generated_from]
        for j in jumelles:
            self.assertNotIn(j.app, s['without_routes'])
            # ⚠ L'invariant portait sur `self.par_app` — les apps VUES PAR LE VIVIER — et il
            # confondait « la source existe » avec « la source a un paquet backends ». Depuis
            # l'externalisation (2026-09-07), une source n'a plus de backends chez elle : ils
            # vivent au substrat. Ce qu'il faut interdire reste le fantôme, pas l'app sans
            # paquet local. La question posée est donc celle du CATALOGUE D'APPS.
            from wama.common.app_registry import APP_CATALOG
            self.assertIn(j.generated_from, APP_CATALOG,
                          'une jumelle nomme une source qui existe réellement')
        entrees_reelles = sum(len(a.entries) for a in self.inv if not a.generated_from)
        self.assertEqual(s['backends_count'], entrees_reelles,
                         'les jumelles ne gonflent pas le total du vivier')

    def test_le_lien_modele_backend_dit_sa_PROVENANCE(self):
        for a in self.inv:
            for e in a.entries:
                if e.models:
                    self.assertIn(e.link, ('backend_ref', 'app'),
                                  'un rattachement sans provenance déclarée est illisible')

    def test_un_modele_rattache_a_plusieurs_entrees_ne_compte_qu_une_fois(self):
        s = bi.summary()
        couples = ({(e.app, m) for a in self.inv if not a.generated_from
                    for e in a.entries for m in e.models}
                   | {(a.app, m) for a in self.inv if not a.generated_from
                      for m in a.models_app})
        self.assertEqual(s['linked_models'], len(couples))
        self.assertLessEqual(s['declared_link_models'], s['linked_models'])

    def test_un_rattachement_de_NIVEAU_APP_n_est_pas_etale_sur_chaque_backend(self):
        """Défaut mesuré le 03/09 (recadrage Fabien « backend ≠ moteur ») : attribuer les
        modèles de l'app à CHAQUE entrée annonçait BarkBackend appelant coqui/higgs/kokoro.
        Une page qui étale une attribution inconnue ment plus qu'elle n'informe."""
        for a in self.inv:
            for e in a.entries:
                if e.models:
                    self.assertEqual(e.link, 'backend_ref',
                                     f'{e.app}:{e.name} : un backend ne porte que le lien DÉCLARÉ')
                for engine in e.engines:
                    modeles_du_moteur = {m for m in e.models}
                    self.assertTrue(modeles_du_moteur,
                                    'un moteur affiché doit venir de modèles DÉCLARÉS')


class BalayageDesSousModulesTest(SimpleTestCase):
    """Le balayage, tenu sur un paquet FABRIQUÉ (jamais l'arbre courant).

    ⚠ Depuis le 2026-09-03 la lecture est STATIQUE (AST) : le paquet témoin n'est plus
    importé du tout — c'est le but (lire une déclaration ne doit rien exécuter), et c'est
    ce qui a fait passer la page de 9,07 s à 0,16 s au premier affichage.
    """

    def _paquet(self, racine, submodules: dict):
        p = Path(racine) / 'paquet_temoin'
        p.mkdir()
        (p / '__init__.py').write_text('', encoding='utf-8')   # rien de ré-exporté : le cas
        for nom, code in submodules.items():
            (p / f'{nom}.py').write_text(textwrap.dedent(code), encoding='utf-8')
        return p

    #: Un backend CONCRET doit implémenter le contrat — sinon il est abstrait par héritage
    #: (défaut mesuré le 03/09 : `DetectionBackend`/`TTSBackend` passaient pour exécutables).
    CLASSE = """
        from wama.common.backends.base import BaseModelBackend

        class MoteurTemoin(BaseModelBackend):
            REQUIRED_PACKAGES = ['torch']
            recommended_vram_gb = 2.5
            description = "moteur témoin"
            ENGINE = 'moteur-temoin'

            @property
            def is_loaded(self): return False
            def load(self, model=None): return True
            def unload(self): return None
            def process(self, **kw): return None
    """

    ABSTRAITE = """
        from wama.common.backends.base import BaseModelBackend

        class BaseMetier(BaseModelBackend):
            \"\"\"Base métier : n'implémente PAS le contrat -> jamais un backend exécutable.\"\"\"
            description = "base metier"
    """

    def test_une_classe_d_un_SOUS_MODULE_non_re_exporte_est_trouvee(self):
        with TemporaryDirectory() as d:
            paquet = self._paquet(d, {'moteur': self.CLASSE})
            classes, unreadable = bi._class_backends(paquet, 'paquet_temoin')
        self.assertEqual([n for n, _ in classes], ['MoteurTemoin'])
        self.assertEqual(unreadable, [])

    def test_le_MOTEUR_declare_est_lu_avec_les_paquets_requis(self):
        with TemporaryDirectory() as d:
            paquet = self._paquet(d, {'moteur': self.CLASSE})
            classes, _ = bi._class_backends(paquet, 'paquet_temoin')
        _, info = classes[0]
        self.assertEqual(info['attrs'].get('ENGINE'), 'moteur-temoin')
        self.assertEqual(info['attrs'].get('REQUIRED_PACKAGES'), ['torch'])

    def test_une_base_METIER_qui_n_implemente_pas_le_contrat_est_ECARTEE(self):
        with TemporaryDirectory() as d:
            paquet = self._paquet(d, {'base': self.ABSTRAITE, 'moteur': self.CLASSE})
            classes, _ = bi._class_backends(paquet, 'paquet_temoin')
        self.assertEqual([n for n, _ in classes], ['MoteurTemoin'],
                         'une base abstraite par HÉRITAGE ne doit pas passer pour exécutable')

    def test_un_module_dont_la_LIB_manque_reste_LISIBLE(self):
        """Gain direct du statique : un backend dont la librairie n'est pas installée
        s'inventorie quand même (c'est `moteur_installe` qui dit qu'il ne tournera pas).
        En lecture par IMPORT il disparaissait purement et simplement."""
        with TemporaryDirectory() as d:
            paquet = self._paquet(d, {'moteur': self.CLASSE.replace(
                "['torch']", "['bibliotheque_absente_xyz']")})
            classes, unreadable = bi._class_backends(paquet, 'paquet_temoin')
        self.assertEqual([n for n, _ in classes], ['MoteurTemoin'])
        self.assertEqual(unreadable, [])
        self.assertFalse(bi._packages_present(['bibliotheque_absente_xyz']))

    def test_un_sous_module_ILLISIBLE_est_rapporte_jamais_avale(self):
        with TemporaryDirectory() as d:
            paquet = self._paquet(d, {'moteur': self.CLASSE,
                                      'casse': 'class Casse(:\n'})   # INSYNTAXIQUE
            classes, unreadable = bi._class_backends(paquet, 'paquet_temoin')
        self.assertEqual([n for n, _ in classes], ['MoteurTemoin'],
                         'un module cassé ne doit pas emporter les autres')
        self.assertEqual(len(unreadable), 1)
        self.assertIn('casse', unreadable[0])

    def test_une_classe_IMPORTEE_d_ailleurs_n_est_pas_comptee_deux_fois(self):
        with TemporaryDirectory() as d:
            paquet = self._paquet(d, {'moteur': self.CLASSE,
                                      'reexport': 'from .moteur import MoteurTemoin\n'})
            classes, _ = bi._class_backends(paquet, 'paquet_temoin')
        self.assertEqual(len(classes), 1, 'compté par sa DÉFINITION, pas par ses imports')


class PageDuVivierTest(TestCase):
    """La page rend, et elle rend le vivier (pas une coquille)."""

    def test_la_page_liste_une_carte_par_backend(self):
        from wama.common.services.nightly_tests import get_test_user
        self.client.force_login(get_test_user())
        r = self.client.get('/common/backends/')
        self.assertEqual(r.status_code, 200)
        html = r.content.decode('utf-8', 'replace')
        total = sum(len(a.entries) for a in bi.inventory())
        self.assertEqual(html.count('class="wama-cat-card"'), total)

    def test_les_facettes_ne_proposent_que_des_options_PRESENTES(self):
        from wama.common.services.nightly_tests import get_test_user
        self.client.force_login(get_test_user())
        page = self.client.get('/common/backends/')
        facettes, rows = page.context['facets'], page.context['rows']
        self.assertEqual(['app', 'sortie', 'famille'], [f['cle'] for f in facettes])
        for f in facettes:
            # Ce que la TUILE porte, pas ce que la vue croit : « Sortie » filtrait une clé qu'aucune tuile n'avait.
            carried = {dict(r['data'])[f['cle']] for r in rows}
            self.assertTrue(set(f['options']) <= carried,
                            f"facette {f['cle']} : une option sans carte viderait la page")


class ToutBackendDeclareSonMoteurTest(TestCase):
    """INVARIANT (2026-09-04) : un backend CONCRET déclare le moteur qu'il pilote.

    C'est la moitié BACKEND du lien modèle↔moteur (`composition.runtime.engine` côté modèle,
    `ENGINE` côté backend). Sans elle, `known_engines()` ne peut pas dériver l'inventaire des
    exécutables et un modèle peut être grisé faute d'inventaire, pas faute de moteur.

    Comme l'invariant des importeurs de fichiers, ce test ne vérifie pas les backends d'un
    jour : il vérifie que le PROCHAIN sera écrit déclaré.
    """

    def test_chaque_backend_concret_declare_ENGINE(self):
        sans = sorted(f'{a.app}:{e.name}' for a in bi.inventory() if not a.generated_from
                      for e in a.entries if e.kind == 'classe' and not e.engine)
        self.assertEqual(sans, [], "ces backends ne disent pas quelle librairie ils pilotent : "
                                   "ajouter `ENGINE = '<moteur>'` (contrat BaseModelBackend)")

    def test_le_vocabulaire_des_moteurs_est_PARTAGE_avec_les_modeles(self):
        """Un moteur déclaré par un backend doit pouvoir être celui qu'un modèle EXIGE :
        même graphie, sinon le lien ne se referme jamais. On vérifie l'intersection réelle —
        pas l'égalité : tous les moteurs installés n'ont pas encore un modèle qui les nomme."""
        from wama.model_manager.models import AIModel
        backends = {e.engine for a in bi.inventory() for e in a.entries if e.engine}
        modeles = {(m.composition or {}).get('runtime', {}).get('engine')
                   for m in AIModel.objects.exclude(composition={})}
        modeles.discard(None)
        orphelins = sorted(m for m in modeles if m not in backends)
        self.assertEqual(orphelins, [],
                         'moteur EXIGÉ par un modèle que plus aucun backend ne déclare piloter')


class EnvironnementDExecutionTest(SimpleTestCase):
    """Les paquets d'un backend se MESURENT dans chaque environnement d'exécution (2026-12-07).

    Avant : `ISOLATION` (2026-09-04) déclarait qu'un backend vivait ailleurs, et le verdict de
    disponibilité se TAISAIT pour lui — sans quoi `find_spec` de CE processus l'aurait grisé à
    vie. Depuis que l'environnement d'un modèle se dérive, la question est posée à chaque
    environnement : un paquet présent dans l'un est vu, un paquet présent nulle part grise. Les
    trois chemins qui la posent (le contrat, `_packages_present`, `_DeclaredEngine`) rendent la
    réponse d'une seule brique (`library_index.missing_modules`) : *une garde se pose avec ses
    JUMEAUX*, les trois sont tenus ici.
    """

    #: Une FAMILLE déclare ses paquets UNE fois, sur sa base métier. Une lecture à plat raterait
    #: les concrets.
    FAMILLE = """
        from wama.common.backends.base import BaseModelBackend

        class BaseLointaine(BaseModelBackend):
            REQUIRED_PACKAGES = ['paquet_qui_n_existe_nulle_part']

        class EmotionsBackend(BaseLointaine):
            ENGINE = 'emotions'

            @property
            def is_loaded(self): return False
            def load(self, model=None): return True
            def unload(self): return None
            def process(self, **kw): return None
    """

    def _paquet(self, racine, submodules):
        p = Path(racine) / 'paquet_isole'
        p.mkdir()
        (p / '__init__.py').write_text('', encoding='utf-8')
        for nom, code in submodules.items():
            (p / f'{nom}.py').write_text(textwrap.dedent(code), encoding='utf-8')
        return p

    @staticmethod
    def _contract(packages):
        from wama.common.backends.base import BaseModelBackend

        class Witness(BaseModelBackend):
            REQUIRED_PACKAGES = list(packages)

            @property
            def is_loaded(self): return False
            def load(self, model=None): return True
            def unload(self): return None
            def process(self, **kw): return None

        return Witness

    @staticmethod
    def _module(root, environment, name):
        site = root / 'venvs' / environment / 'lib' / 'python3.12' / 'site-packages' / name
        site.mkdir(parents=True)
        (site / '__init__.py').write_text('', encoding='utf-8')

    def test_a_family_base_declares_its_packages_once_for_its_concretes(self):
        with TemporaryDirectory() as d:
            classes, _ = bi._class_backends(self._paquet(d, {'m': self.FAMILLE}), 'paquet_isole')
        concrets = dict(classes)
        self.assertIn('EmotionsBackend', concrets, 'le concret doit être trouvé')
        self.assertEqual(concrets['EmotionsBackend']['attrs'].get('REQUIRED_PACKAGES'),
                         ['paquet_qui_n_existe_nulle_part'],
                         'un concret qui ne redéclare pas ses paquets hérite ceux de sa base '
                         '(ce que fait Python) — sinon toute famille serait mal mesurée')

    def test_un_concret_garde_SON_moteur_malgre_l_heritage(self):
        """L'héritage COMPLÈTE, il n'écrase pas : sinon deux moteurs d'une même famille
        deviendraient indiscernables."""
        with TemporaryDirectory() as d:
            classes, _ = bi._class_backends(self._paquet(d, {'m': self.FAMILLE}), 'paquet_isole')
        self.assertEqual(dict(classes)['EmotionsBackend']['attrs'].get('ENGINE'), 'emotions')

    def test_the_three_paths_see_a_package_carried_by_another_built_environment(self):
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {})) as root:
            self._module(root, 'flux', 'far_engine_lib')
            self.assertTrue(bi._packages_present(['far_engine_lib']))
            self.assertEqual([], bi._DeclaredEngine('far', ['far_engine_lib']).missing_packages())
            self.assertEqual([], self._contract(['far_engine_lib']).missing_packages())

    def test_the_three_paths_still_grey_a_package_no_environment_carries(self):
        """Contre-épreuve : mesurer ailleurs n'est pas une dispense — sinon on aurait échangé un
        verdict faux contre un verdict qui ne dit plus rien."""
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {}),
                               ('later', 'missing', {})) as root:
            self._module(root, 'flux', 'other_lib')
            self.assertFalse(bi._packages_present(['nowhere_engine_lib']))
            self.assertEqual(['nowhere_engine_lib'],
                             bi._DeclaredEngine('x', ['nowhere_engine_lib']).missing_packages())
            self.assertEqual(['nowhere_engine_lib'],
                             self._contract(['nowhere_engine_lib']).missing_packages())


class ModelEnvironmentTest(SimpleTestCase):
    """L'ENVIRONNEMENT d'un modèle se DÉRIVE (Fabien, 2026-12-07 : « aligné sur le fonctionnement des
    modèles ») — le premier environnement d'exécution, la référence d'abord, qui porte ce que le
    modèle exige : les paquets de son backend, et l'une des classes que nomme son snapshot quand son
    moteur est la librairie de ces classes. Remplace la déclaration `ISOLATION` sur la classe : un
    même backend sert des modèles de deux environnements."""

    @staticmethod
    def _module(root, environment, name):
        site = root / 'venvs' / environment / 'lib' / 'python3.12' / 'site-packages' / name
        site.mkdir(parents=True)
        (site / '__init__.py').write_text('', encoding='utf-8')

    @staticmethod
    def _backend(packages=('engine_lib',)):
        from wama.common.backends.base import BaseModelBackend

        class Witness(BaseModelBackend):
            REQUIRED_PACKAGES = list(packages)

            @property
            def is_loaded(self): return False
            def load(self, model=None): return True
            def unload(self): return None
            def process(self, **kw): return None

        return Witness

    @staticmethod
    def _row(root, engine='transformers', architectures=('NewClass',)):
        import json
        from types import SimpleNamespace
        snapshot = root / 'models--org--model' / 'snapshots' / 'abc'
        snapshot.mkdir(parents=True, exist_ok=True)
        (snapshot / 'config.json').write_text(json.dumps({'architectures': list(architectures)}),
                                              encoding='utf-8')
        return SimpleNamespace(model_key='huggingface:org/model', local_path='',
                               extra_info={'path': str(root / 'models--org--model')},
                               composition={'runtime': {'engine': engine}}, capabilities={})

    def _derive(self, row, backend, exports):
        from wama.common.services import environment_runner, library_index
        with mock.patch.object(library_index, 'model_executor', return_value=backend), \
                mock.patch.object(library_index, 'environment_exports',
                                  side_effect=lambda module, environment='': frozenset(
                                      exports.get(environment, ()))):
            return environment_runner.model_environments(row)

    def test_a_model_runs_in_the_first_environment_whose_library_carries_its_class(self):
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {})) as root:
            for environment in ('main', 'flux'):
                self._module(root, environment, 'engine_lib')
            exports = {'main': {'OldClass'}, 'flux': {'OldClass', 'NewClass'}}
            self.assertEqual(['flux'], self._derive(self._row(root), self._backend(), exports))
            self.assertEqual(['main', 'flux'], self._derive(
                self._row(root, architectures=('OldClass',)), self._backend(), exports),
                'the reference first: a model it carries never leaves it')
            self.assertEqual([], self._derive(
                self._row(root, architectures=('GoneClass',)), self._backend(), exports))

    def test_a_class_counts_only_for_the_engine_that_runs_it(self):
        """The `config.json` of a transformers port says nothing of what a NeMo model needs
        (fluid-speech-pro: `ParakeetForTDT`, in transformers 5 only, while NeMo runs it here)."""
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {})) as root:
            for environment in ('main', 'flux'):
                self._module(root, environment, 'engine_lib')
            exports = {'main': set(), 'flux': {'NewClass'}}
            self.assertEqual(['main', 'flux'],
                             self._derive(self._row(root, engine='nemo'), self._backend(), exports))

    def test_a_model_whose_backend_packages_live_elsewhere_runs_there(self):
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {}),
                               ('later', 'missing', {})) as root:
            self._module(root, 'flux', 'engine_lib')
            row = self._row(root, engine='nemo')
            self.assertEqual(['flux'], self._derive(row, self._backend(), {}))
            self.assertEqual([], self._derive(row, None, {}),
                             'no backend class (none serves it, or a brick loads it): nothing derived')

    def test_the_other_environment_is_said_only_when_this_process_cannot_run_it(self):
        """`model_environment` is RELATIVE: empty here (it runs here), nowhere, or outside any
        declared environment (a Windows shell, a test: it loads here, as before)."""
        from wama.common.services import environment_runner
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {})), \
                mock.patch('wama.model_manager.models.AIModel.objects') as objects:
            objects.filter.return_value.first.return_value = object()
            for here, runs_in, expected in (('main', ['flux'], 'flux'),
                                            ('main', ['main', 'flux'], ''),
                                            ('flux', ['main', 'flux'], ''),
                                            ('flux', ['main'], 'main'),
                                            ('main', [], ''),
                                            ('', ['flux'], '')):
                with mock.patch('wama.common.utils.service_supervision.process_environment',
                                return_value=here), \
                        mock.patch.object(environment_runner, 'model_environments',
                                          return_value=runs_in):
                    self.assertEqual(expected, environment_runner.model_environment('x:y'),
                                     (here, runs_in))

    def test_the_models_of_an_environment_are_those_whose_first_environment_it_is(self):
        """What an environment must run (its stack, the probe of its build): the models it would be
        the FIRST to carry — never one the reference carries too."""
        from types import SimpleNamespace

        from wama.common.services import backend_inventory, environment_runner, library_index
        rows = [SimpleNamespace(model_key=k) for k in ('a:only-flux', 'b:both', 'c:nowhere', 'd:brick')]
        where = {'a:only-flux': ['flux'], 'b:both': ['main', 'flux'], 'c:nowhere': [], 'd:brick': []}
        backend = self._backend()
        with mock.patch('wama.model_manager.models.AIModel.objects') as objects, \
                mock.patch.object(backend_inventory, 'resolvable_entries', return_value={}), \
                mock.patch.object(library_index, 'model_executor',
                                  side_effect=lambda row, entries=None: (
                                      {'engine': 'x'} if row.model_key == 'd:brick' else backend)), \
                mock.patch.object(environment_runner, 'model_environments',
                                  side_effect=lambda row, entries=None, environments=None:
                                  where[row.model_key]) as derive:
            objects.all.return_value = rows
            found = environment_runner.environment_models('flux', ['main', 'flux'])
        self.assertEqual(['a:only-flux'], [row.model_key for row, _cls in found])
        self.assertIs(backend, found[0][1])
        self.assertEqual(['main', 'flux'], derive.call_args.args[2])

    def test_a_model_no_environment_carries_yet_goes_to_the_unbuilt_one_meant_for_it(self):
        """Steps 2 and 1 (2026-12-07, 2026-12-08): a model no BUILT environment carries goes to the
        environment, not built yet, where a library of its backend is declared (`awaited_environment`)
        — `run_glue` waits there while the route builds it, or fails saying so and warns an
        administrator. Never a built one (the derivation already judged it), never one that declares
        nothing the backend needs."""
        from types import SimpleNamespace

        from wama.common.services import environment_runner, library_index
        from wama.common.tests.helpers import fake_environments
        from wama.model_manager.services import environment_builder
        declared = [(SimpleNamespace(key='engine-lib'), '==5.0', [], False)]
        with fake_environments(('main', 'linux', {}), ('built', 'linux', {}),
                               ('flux', 'missing', {})), \
                mock.patch('wama.model_manager.models.AIModel.objects') as objects, \
                mock.patch('wama.common.utils.service_supervision.process_environment',
                           return_value='main'), \
                mock.patch.object(environment_runner, 'model_environments', return_value=[]), \
                mock.patch.object(library_index, 'model_executor', return_value=self._backend()), \
                mock.patch.object(library_index, 'executor_libraries', return_value=['engine-lib']), \
                mock.patch.object(environment_builder, 'environment_libraries',
                                  return_value=declared) as libraries:
            objects.filter.return_value.first.return_value = object()
            self.assertEqual('flux', environment_runner.model_environment('x:y'),
                             'the built one is skipped, the unbuilt one that declares the library is not')
            libraries.return_value = [(SimpleNamespace(key='other-lib'), '==1', [], False)]
            self.assertEqual('', environment_runner.model_environment('x:y'),
                             'an environment that declares nothing the backend needs is not awaited')

    def test_a_model_of_another_environment_is_never_loaded_here(self):
        """Loaded with the packages of this venv it would fail, or run on other versions: the common
        door says where it runs — and where it runs, it loads. Without a key nothing is derived."""
        from wama.common.backends import manager
        from wama.common.services import environment_runner
        from wama.common.services.environment_runner import IsolatedElsewhere
        cls = self._backend()
        with mock.patch.object(environment_runner, 'model_environment', return_value='flux'):
            with self.assertRaisesRegex(IsolatedElsewhere, 'flux'):
                manager.backend_instance(cls, 'x:y')
        # A private instance cache: the process-wide one keeps nothing of this test.
        with mock.patch.object(environment_runner, 'model_environment', return_value=''), \
                mock.patch.object(manager, '_INSTANCES_BY_CLASS', None):
            self.assertIsInstance(manager.backend_instance(cls, 'x:y'), cls)

    def test_a_model_of_another_environment_is_served_by_the_service_of_that_environment(self):
        """What that service already holds is not a need of the task (`served_resident_gb`)."""
        from wama.common.backends.manager import served_by_for_key
        from wama.common.services import environment_runner
        from wama.common.tests.helpers import fake_environments
        with fake_environments(('main', 'linux', {}), ('flux', 'missing', {})):
            with mock.patch.object(environment_runner, 'model_environment', return_value='flux'):
                self.assertEqual('environment_flux',
                                 served_by_for_key('x:y', backend=self._backend()))
            with mock.patch.object(environment_runner, 'model_environment', return_value=''):
                self.assertEqual('', served_by_for_key('x:y', backend=self._backend()))

    def test_an_environment_the_route_is_building_is_waited_for_not_failed(self):
        """The route builds an environment after a library is validated: a task that needs it
        waits (`ServiceNotReady`) — as long as the BUILD holds its lock. A marker that a killed
        build left behind, or an environment never built, fails saying so and warns the
        administrators once (`_announce_unbuilt`, 2026-12-08)."""
        from django.core.cache import cache

        from wama.common.services.environment_runner import (UNBUILT_NOTICE_PREFIX,
                                                             IsolatedElsewhere, run_glue)
        from wama.common.tests.helpers import fake_environments
        from wama.common.utils.service_supervision import BUILDING_MARKER
        from wama.common.utils.task_skeleton import ServiceNotReady
        from wama.model_manager.services.environment_builder import BUILD_LOCK_PREFIX
        with fake_environments(('main', 'linux', {}), ('flux', 'linux', {}),
                               ('later', 'missing', {})) as root:
            (root / 'venvs' / 'flux' / BUILDING_MARKER).write_text('')
            for name in ('flux', 'later'):
                self.addCleanup(cache.delete, UNBUILT_NOTICE_PREFIX + name)
                cache.delete(UNBUILT_NOTICE_PREFIX + name)
            with mock.patch('wama.common.utils.notifications.notify_admins') as notice:
                with self.assertRaisesRegex(IsolatedElsewhere, 'administrateur est prévenu'):
                    run_glue('flux', print, None, mock.Mock(model_key='a:model'))
                self.assertEqual(('admin',), notice.call_args.kwargs['audiences'],
                                 'building an environment is an administrator\'s decision (2026-12-08)')
                self.assertIn('a:model', notice.call_args.args[2])
                with self.assertRaises(IsolatedElsewhere):
                    run_glue('flux', print, None, mock.Mock(model_key='a:model'))
                self.assertEqual(1, notice.call_count, 'one notice, not one per task')
                cache.set(BUILD_LOCK_PREFIX + 'flux', True)
                self.addCleanup(cache.delete, BUILD_LOCK_PREFIX + 'flux')
                with self.assertRaisesRegex(ServiceNotReady, 'se construit'):
                    run_glue('flux', print, None, mock.Mock())
                # Built, and being brought up to date (2026-12-29) : the same lock, the same wait.
                (root / 'venvs' / 'flux' / BUILDING_MARKER).unlink()
                with self.assertRaisesRegex(ServiceNotReady, 'se met à jour'):
                    run_glue('flux', print, None, mock.Mock())
                with self.assertRaises(IsolatedElsewhere):
                    run_glue('later', print, None, mock.Mock())
                self.assertEqual(2, notice.call_count, 'each unbuilt environment has its notice')
                with self.assertRaisesRegex(IsolatedElsewhere, 'référence'):
                    run_glue('main', print, None, mock.Mock())
                self.assertEqual(2, notice.call_count, 'the reference is never announced')


class BackendRefNAbsoutPlusTest(SimpleTestCase):
    """`backend_ref` ne court-circuite PLUS le verdict d'exécutabilité (2026-09-05).

    Le champ atteste une APPARTENANCE (il porte un nom d'app), jamais une EXÉCUTABILITÉ.
    Tant qu'il absolvait, `backend_missing()` ne pouvait rien dire d'utile sur les 95 modèles
    qui le portent — et le chantier « retirer backend_ref » ne pouvait pas commencer, puisque
    rien ne mesurait ce qu'on perdrait en le retirant.

    Cette garde existe parce que le court-circuit était ÉCRIT DANS UN TEST : le remettre
    aurait donc paru légitime. *Une décision retirée sans garde revient par la porte du test
    qui l'encodait.*
    """

    def test_un_backend_ref_n_excuse_pas_un_moteur_introuvable(self):
        from types import SimpleNamespace
        from wama.common.backends.manager import backend_missing
        verdict = backend_missing(SimpleNamespace(
            backend_ref='une_app',
            composition={'runtime': {'engine': 'moteur-qui-n-existe-pas'}}))
        self.assertIsNotNone(verdict, "backend_ref ne doit plus absoudre")
        self.assertIn('moteur-qui-n-existe-pas', verdict)

    def test_without_an_engine_only_a_model_no_app_carries_is_condemned(self):
        """La contrepartie, RÉÉCRITE le 2026-09-29 (décision Fabien). Elle disait « l'absence de
        moteur reste NON condamnée » : 159 modèles sur 174 n'en déclaraient pas, les griser
        aurait vidé des listes. Remesuré : 2 sur tout le catalogue, les deux inexécutables
        (lignes du balayage générique, aucune app). Sans moteur, on condamne désormais la seule
        situation SANS ROUTE ; une app, un candidat, un distant restent sans verdict."""
        from types import SimpleNamespace
        from wama.common.backends.manager import backend_missing
        scanned = dict(backend_ref='', composition={}, source='huggingface')
        self.assertIn('aucune route', backend_missing(SimpleNamespace(**scanned)) or '')
        # `backend_ref` n'absout pas davantage ici qu'ailleurs : c'est la SOURCE qui dit la route.
        self.assertIn('aucune route', backend_missing(
            SimpleNamespace(**{**scanned, 'backend_ref': 'une_app'})) or '')
        self.assertIsNone(backend_missing(SimpleNamespace(**{**scanned, 'source': 'imager'})))
        self.assertIsNone(backend_missing(SimpleNamespace(**{**scanned, 'source': 'ollama'})))
        self.assertIsNone(backend_missing(SimpleNamespace(**scanned, is_proposed=True)))
        self.assertIsNone(backend_missing(SimpleNamespace(**scanned, execution='cloud')))

    def test_aucun_court_circuit_sur_backend_ref_ne_subsiste_dans_le_verdict(self):
        """Garde par AST : le motif retiré ne doit pas réapparaître dans le CODE de la fonction.

        ⚠ La 1ʳᵉ version était textuelle et accusait la DOCSTRING (« ou tout porteur de
        `composition`/`backend_ref` ») — une phrase, pas une dépendance. Troisième fois de la
        session qu'un motif textuel se trompe de cible. *Un grep lit des caractères ; seul
        l'AST lit du code.*
        """
        import ast
        from pathlib import Path
        from django.conf import settings

        source = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'backends' / 'manager.py'
                  ).read_text(encoding='utf-8')
        fonction = next(n for n in ast.parse(source).body
                        if isinstance(n, ast.FunctionDef) and n.name == 'backend_missing')
        corps = fonction.body[1:] if ast.get_docstring(fonction) else fonction.body
        usages = [n for stmt in corps for n in ast.walk(stmt)
                  if (isinstance(n, ast.Attribute) and n.attr == 'backend_ref')
                  or (isinstance(n, ast.Constant) and n.value == 'backend_ref')]
        self.assertEqual(usages, [],
                         "`backend_ref` est redevenu ACTIF dans backend_missing — il atteste "
                         "une appartenance, pas une exécutabilité")


class ResolutionParDeclarationTest(TestCase):
    """Un backend se trouve par sa DÉCLARATION, jamais par son chemin d'import (2026-09-06).

    C'est l'étape qui rend l'emplacement physique des backends INDIFFÉRENT — préalable à leur
    déplacement vers le substrat transversal. Tant qu'on importe par chemin, tout déplacement
    casse des imports ; une fois qu'on résout par déclaration, il ne casse plus rien.
    """

    def test_le_MOTEUR_seul_ne_suffit_pas_quand_il_est_PARTAGE(self):
        """LE défaut que ce test existe pour empêcher, et qui a bien eu lieu.

        Une 1ʳᵉ version résolvait par moteur seul et rendait « le premier qui le déclare ».
        Or `diffusers` est piloté par 8 backends de l'imager : un modèle Mochi se voyait servir
        par CogVideoX — silencieusement. Le lien FIN (`SUPPORTED_MODELS`) tranche.
        """
        from types import SimpleNamespace
        from wama.common.backends.manager import backend_for_model
        for cle, attendu in (('imager:mochi-1-preview', 'MochiBackend'),
                             ('imager:cogvideox-5b-i2v', 'CogVideoXBackend'),
                             ('imager:qwen-image-2', 'QwenImageBackend')):
            modele = SimpleNamespace(model_key=cle,
                                     composition={'runtime': {'engine': 'diffusers'}})
            classe = backend_for_model(modele)
            self.assertIsNotNone(classe, f'{cle} : aucun backend résolu')
            self.assertEqual(classe.__name__, attendu,
                             f"{cle} servi par le mauvais backend — c'est le défaut mesuré "
                             f"le 06/09, une erreur SILENCIEUSE")

    def test_every_backend_of_a_shared_engine_lists_its_models(self):
        """The rule « a single candidate is the one » stops holding the day a SECOND backend
        drives the same engine — from then on, a backend without `SUPPORTED_MODELS` resolves
        NOTHING (rule 3: ambiguity → None). Lived on 2026-09-30: the Supra2-IMG backend made
        `onnxruntime` shared, and the 7 upscalers of `AIUpscaler` (declared as `MODELS_INFO`,
        read by no one) lost their backend — the enhancer's image upscaling with them."""
        from collections import defaultdict
        from wama.common.services.backend_inventory import resolvable_entries
        by_engine = defaultdict(list)
        for entry in resolvable_entries():
            if entry.engine:
                by_engine[entry.engine].append(entry)
        shared = {engine: entries for engine, entries in by_engine.items() if len(entries) > 1}
        self.assertIn('onnxruntime', shared, 'the case this guard was written for')
        from wama.common import external_sources
        from wama.common.services.backend_inventory import _liant_contracts
        for engine, entries in shared.items():
            if external_sources.serves_many_tasks(engine):
                # A PROVIDER serves all its tasks under one engine, and the resolution keeps, for a
                # remote engine, the backends bound to the model's task only (`engine_candidates`) —
                # 2026-12-05, `albert`: transcription and OCR. What must hold then is that the task
                # tells them apart: each binds a contract no other backend of this engine binds.
                bound = [frozenset(_liant_contracts(entry)) for entry in entries]
                for entry, tasks in zip(entries, bound):
                    with self.subTest(engine=engine, backend=entry.module or entry.name):
                        self.assertTrue(tasks, f'{entry.module or entry.name} shares the provider '
                                               f'`{engine}` without a binding task contract')
                        self.assertFalse([t for t in tasks for other in bound
                                          if other is not tasks and t in other],
                                         f'two backends of `{engine}` bind the same task')
                continue
            for entry in entries:
                with self.subTest(engine=engine, backend=entry.module or entry.name):
                    self.assertTrue(entry.supported_models,
                                    f'{entry.module or entry.name} shares `{engine}` without a '
                                    f'literal module-level SUPPORTED_MODELS: its models resolve '
                                    f'to no backend')

    def test_the_upscalers_resolve_their_backend_beside_another_onnx_backend(self):
        from types import SimpleNamespace
        from wama.common.backends.ai_upscaler import SUPPORTED_MODELS
        from wama.common.backends.manager import backend_for_model
        for name in SUPPORTED_MODELS:
            model = SimpleNamespace(model_key=f'enhancer:{name}',
                                    composition={'runtime': {'engine': 'onnxruntime'}})
            with self.subTest(model=name):
                backend = backend_for_model(model)
                self.assertIsNotNone(backend)
                self.assertEqual('AIUpscaler', backend.__name__)

    def test_l_ambiguite_rend_NONE_jamais_un_tirage(self):
        """À égalité de spécificité, on refuse. *Une erreur silencieuse coûte plus qu'un refus.*"""
        from types import SimpleNamespace
        from wama.common.backends.manager import backend_for_model
        inconnu = SimpleNamespace(model_key='imager:modele-que-personne-ne-declare',
                                  composition={'runtime': {'engine': 'diffusers'}})
        self.assertIsNone(backend_for_model(inconnu))

    def test_un_porteur_HORS_PROCESSUS_n_est_jamais_rendu_comme_backend(self):
        """`ollama` est un DÉMON : son porteur est une classe, mais pas un `BaseModelBackend`.

        Une 1ʳᵉ version le rendait — l'appelant aurait cru tenir un backend et cherché un
        `load()` qui n'existe pas. On ne rend QUE le contrat.
        """
        from wama.common.backends.manager import backend_for_engine
        self.assertIsNone(backend_for_engine('ollama'))
        self.assertIsNone(backend_for_engine('moteur-qui-n-existe-pas'))
        self.assertIsNone(backend_for_engine(''))

    def test_ce_qui_est_resolu_EST_un_backend_au_contrat(self):
        from wama.common.backends.base import BaseModelBackend
        from wama.common.backends.manager import backend_for_engine, known_engines
        for moteur in sorted(known_engines()):
            classe = backend_for_engine(moteur)
            if classe is None:
                continue                      # hors processus, ou moteur partagé sans model_id
            self.assertTrue(issubclass(classe, BaseModelBackend),
                            f'{moteur} rend {classe!r}, qui n\'est pas au contrat commun')

    def test_tout_modele_a_moteur_DANS_LE_PROCESSUS_se_resout(self):
        """INVARIANT : un modèle qui déclare un moteur piloté par du code Python DOIT trouver
        son backend.

        ⚠⚠ CE TEST NE MESURAIT RIEN jusqu'au 2026-09-06 : il itérait `AIModel.objects.all()`
        depuis un `TestCase`, donc la base de TEST — qui contient **0 modèle**. Vert permanent
        sur un ensemble vide. C'est le défaut déjà rencontré deux fois dans ce dépôt (« un
        harnais qui annonce 0 FAIL sur du VIDE ») et je l'ai reproduit.
        *Un test qui parcourt le catalogue depuis un TestCase mesure la base de test, pas le
        catalogue.* Il SÈME donc ses cas, et le catalogue RÉEL est mesuré ailleurs, par
        `manage.py check_backend_links` — les deux sont nécessaires et ne se remplacent pas :
        l'un tient la LOGIQUE, l'autre l'ÉTAT.
        """
        from wama.common.backends.manager import backend_for_model
        from wama.model_manager.models import AIModel

        def semer(cle, moteur):
            return AIModel.objects.create(
                model_key=cle, name=cle, model_type='image', source=cle.split(':')[0],
                is_available=True, is_downloaded=True,
                composition={'runtime': {'engine': moteur}})

        # Un moteur PARTAGÉ départagé par `SUPPORTED_MODELS`, un moteur UNIQUE, et le cas
        # HORS PROCESSUS — les trois formes que la résolution doit distinguer.
        cas = [semer('imager:mochi-1-preview', 'diffusers'),
               semer('imager:stable-diffusion-v1-5', 'diffusers'),
               semer('transcriber:whisper', 'faster-whisper'),
               semer('anonymizer:sam3', 'sam3')]
        for m in cas:
            self.assertIsNotNone(backend_for_model(m),
                                 f'{m.model_key} ne résout aucun backend')
        # Contre-épreuve : le hors-processus ne résout RIEN, et c'est correct.
        self.assertIsNone(backend_for_model(semer('ollama:un-modele', 'ollama')))

    def test_le_catalogue_de_TEST_est_bien_vide_sans_semis(self):
        """Contre-épreuve du défaut ci-dessus : si ce test devenait faux, c'est qu'une fixture
        globale est apparue — et l'invariant d'à côté devrait alors cesser de semer."""
        from wama.model_manager.models import AIModel
        self.assertEqual(AIModel.objects.count(), 0,
                         'la base de TEST porte des modèles : revoir les tests qui sèment')


class BackendsDecouplesDeLeurAppTest(SimpleTestCase):
    """Un backend ne doit pas importer le `model_config` de son app (étape 2, 2026-09-06).

    Tant que le backend vit DANS l'app, l'import est anodin. Le jour où il rejoint le substrat
    transversal — c'est le plan —, ce serait **le commun qui importerait une app** : inversion
    de couche interdite. La garde est posée MAINTENANT, pendant que le compte est à zéro : une
    règle qu'on n'installe qu'au moment d'en avoir besoin arrive toujours après la dette.

    Le remplacement est `common/utils/model_declarations.declaration()` — un passe-plat qui
    applique la CONVENTION `<APP>_MODELS` sans connaître aucune app, et **sans ORM** : c'est
    l'absence de Django qui rend un backend déplaçable, lire le catalogue la détruirait.
    """

    #: {module: raison} — couplages ASSUMÉS. **VIDE**, et c'est le résultat, pas un point
    #: de départ : les 15 sites mesurés le 06/09 sont tous levés.
    #:
    #: ⚠ Cette liste a d'abord contenu `diffusers_backend` et `hunyuan_video_backend`, que
    #: j'avais classés « logique métier, à remonter dans le commun » SANS AVOIR LU le corps
    #: des helpers. Vérification faite : ce sont des accesseurs d'une ligne (`Path(<CONST>)`,
    #: `str(<CONST>)`), et trois des symboles importés n'étaient même jamais appelés.
    #: *Classer sans lire, c'est décider sans savoir* — une entrée d'exception assumée doit
    #: se mériter par une mesure, sinon elle sanctuarise une dette imaginaire.
    COUPLAGES_ASSUMES = {}

    def test_aucun_backend_n_importe_le_model_config_de_son_app(self):
        import ast
        from django.conf import settings

        racine = Path(settings.BASE_DIR)
        coupables = []
        for dossier in ('wama', 'wama_lab'):
            for f in (racine / dossier).rglob('backends/*.py'):
                if 'venv' in f.parts or 'site-packages' in f.parts or '_01' in str(f):
                    continue                      # jumelles de bac à sable : copies, pas des sources
                try:
                    arbre = ast.parse(f.read_text(encoding='utf-8'))
                except (OSError, SyntaxError, UnicodeDecodeError):
                    continue
                # AST, jamais grep : trois motifs textuels se sont trompés de cible cette
                # session en accusant des commentaires ou des docstrings.
                for n in ast.walk(arbre):
                    module = ''
                    if isinstance(n, ast.ImportFrom):
                        module = n.module or ''
                        # ⚠ TROU MESURÉ le 06/09 : la 1ʳᵉ version ne lisait que les imports
                        # ABSOLUS et laissait passer TROIS backends du transcriber qui
                        # écrivaient `from ..utils.model_config import …`. Un relatif de
                        # niveau ≥ 2 SORT du paquet `backends/` — c'est le couplage traqué.
                        # *Une garde ne couvre que la forme qu'elle sait lire.*
                        if (n.level or 0) >= 2:
                            module = 'wama.<relatif>.' + module
                    elif isinstance(n, ast.Import):
                        module = next((a.name for a in n.names if 'model_config' in a.name), '')
                    if module.startswith('wama.') and module.endswith('utils.model_config'):
                        coupables.append(str(f.relative_to(racine)).replace(chr(92), '/'))
        surprise = sorted(set(coupables) - set(self.COUPLAGES_ASSUMES))
        self.assertEqual(surprise, [],
                         "un backend importe le model_config d'une app : utiliser "
                         "`common/utils/model_declarations.declaration()` (déclarations) ou "
                         "`settings.MODEL_PATHS` (chemins de poids)")

    def test_le_passe_plat_ne_connait_aucune_app(self):
        """Contre-épreuve : il applique la convention, il ne contient pas de nom d'app."""
        from django.conf import settings
        source = (Path(settings.BASE_DIR) / 'wama' / 'common' / 'utils'
                  / 'model_declarations.py').read_text(encoding='utf-8')
        import ast
        arbre = ast.parse(source)
        noms = [n for n in ast.walk(arbre)
                if isinstance(n, ast.Constant) and isinstance(n.value, str)
                and n.value.startswith('wama.') and 'model_config' in n.value
                and '{' not in n.value]
        self.assertEqual(noms, [], "le passe-plat cite une app en dur : il doit DÉRIVER le "
                                   "chemin de module, jamais l'énumérer")

    def test_la_declaration_se_lit_sans_base_de_donnees(self):
        """L'invariant qui justifie de ne PAS lire le catalogue : aucune requête n'est faite."""
        from django.db import connection
        from wama.common.utils.model_declarations import declaration
        avant = len(connection.queries)
        self.assertTrue(declaration('composer', 'musicgen-small'))
        self.assertEqual(len(connection.queries), avant,
                         'lire une déclaration ne doit toucher aucune base')


class AvailabilityProbeStaysLightTest(SimpleTestCase):
    """`is_available()` d'un moteur ne doit RIEN importer de lourd — mesuré, pas promis.

    Né le 2026-09-26 d'un défaut trouvé en jouant le scénario nocturne du transcriber : son
    inventaire de moteurs prenait **38,5 s à froid** (et 0 s ensuite, ce qui le rendait invisible).
    Cause : `QwenASRBackend.is_available()` appelait `find_spec('transformers.models.qwen3_asr')`
    — et **`find_spec` d'un nom POINTÉ importe ses paquets parents**, donc transformers en entier
    (34,1 s mesurées). Le commentaire du code promettait « sans importer transformers » ; la
    promesse ne valait pas mesure. Conséquence à l'écran : la page du transcriber demande cet
    inventaire au chargement, sa réponse restait en vol ~40 s à chaque expiration du cache, et le
    scénario « Envoyer vers » du transcriber sautait TOUTES LES NUITS sur un délai de navigation.

    Deux gardes, parce qu'elles attrapent deux choses différentes :
      * la FORME, sur tout le parc — aucune sonde de disponibilité n'a le droit d'interroger un
        nom pointé (elle vaut aussi pour les moteurs à venir) ;
      * le COMPORTEMENT du cas mesuré, dans un SOUS-PROCESSUS — le seul endroit où « transformers
        n'est pas importé » est observable (dans la suite, un autre test l'a déjà importé).
    """

    #: Budget de temps de la SONDE — pas du sous-processus, dont le `django.setup()` prend 46 s à
    #: lui seul (mesuré : mon premier budget mesurait le démarrage, pas ce qu'il visait).
    #: Large exprès : on sépare « instantané » de « importe torch et transformers » (34 s).
    BUDGET_S = 8.0

    def _probes(self):
        """(nom de klass, source de `is_available`) pour tous les backends du dépôt."""
        import ast
        trouvees = []
        for source_file in sorted(Path('wama').rglob('*_backend.py')):
            if 'vendor' in source_file.parts:
                continue
            try:
                tree = ast.parse(source_file.read_text(encoding='utf-8'))
            except (SyntaxError, UnicodeDecodeError):
                continue
            for klass in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
                for method in [m for m in klass.body if isinstance(m, ast.FunctionDef)]:
                    if method.name in ('is_available', 'missing_packages'):
                        trouvees.append((f'{source_file.as_posix()}::{klass.name}.{method.name}',
                                         method))
        return trouvees

    def test_no_availability_probe_asks_for_a_DOTTED_name(self):
        import ast
        probes = self._probes()
        self.assertGreaterEqual(len(probes), 5, 'le parc de probes n’est pas mesuré')
        offenders = []
        for label, method in probes:
            for call in [n for n in ast.walk(method) if isinstance(n, ast.Call)]:
                nom = getattr(call.func, 'attr', None) or getattr(call.func, 'id', None)
                if nom not in ('find_spec', 'import_module'):
                    continue
                for arg in call.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str)                             and '.' in arg.value:
                        offenders.append(f'{label} → {nom}({arg.value!r})')
        self.assertEqual([], offenders,
                         'une sonde de disponibilité interroge un nom POINTÉ : elle IMPORTE le '
                         'paquet parent (34,1 s mesurées pour transformers). Interroger la RACINE '
                         'et regarder le disque : ' + ' ; '.join(offenders))

    def test_the_qwen_probe_does_NOT_load_transformers(self):
        import subprocess
        import sys
        import time
        code = (
            'import sys, os, time, django;'
            'os.environ.setdefault("DJANGO_SETTINGS_MODULE", "wama.settings");'
            'django.setup();'
            'from wama.common.backends.qwen_asr_backend import QwenASRBackend as Q;'
            't = time.perf_counter();'
            'r = Q.is_available();'
            'd = time.perf_counter() - t;'
            'print("verdict", r, "transformers", "transformers" in sys.modules, "duration", round(d, 2))'
        )
        completed = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True,
                                timeout=180, cwd=str(Path.cwd()))
        line = [x for x in completed.stdout.splitlines() if x.startswith('verdict')]
        self.assertTrue(line, f'sonde injouable : {completed.stderr[-400:]}')
        self.assertIn('transformers False', line[0],
                      'la sonde a IMPORTÉ transformers — le coût est revenu')
        duration = float(line[0].split('duration')[1])
        self.assertLess(duration, self.BUDGET_S,
                        f'la sonde a pris {duration:.1f}s (budget {self.BUDGET_S}s) : '
                        f'quelque chose de lourd est chargé')


class EngineTableDerivedFromDeclarationsTest(SimpleTestCase):
    """The synthesizer's engine → class table, DERIVED from each backend's `ENGINE` and the task
    contract (`contract_engines` / `engine_classes`, 2026-10-12) instead of written by hand — it
    feeds the TTS service, which runs without Django."""

    def test_every_engine_is_declared_by_its_class_under_the_contract(self):
        from wama.common.backends.manager import engine_classes
        from wama.common.backends.tts_base import TTSBackend
        table = engine_classes('text-to-speech')
        self.assertGreaterEqual(len(table), 7, sorted(table))
        for engine, cls in table.items():
            with self.subTest(engine=engine):
                self.assertTrue(issubclass(cls, TTSBackend))
                self.assertEqual(engine, cls.ENGINE)

    def test_the_synthesizer_dispatches_through_the_derived_table(self):
        from wama.common.backends.manager import engine_classes
        from wama.synthesizer.backends import ENGINE_BACKENDS
        self.assertEqual(engine_classes('text-to-speech'), ENGINE_BACKENDS)

    def test_an_engine_claimed_by_two_backends_is_left_out(self):
        """Never settled by chance (rule 3 of `resolve_entry`) : said, and left out."""
        found = [('A', {'attrs': {'ENGINE': 'same'}, 'module': 'm.a'}),
                 ('B', {'attrs': {'ENGINE': 'same'}, 'module': 'm.b'}),
                 ('C', {'attrs': {'ENGINE': 'own'}, 'module': 'm.c'})]
        from unittest.mock import patch
        with patch.object(bi, '_class_backends', return_value=(found, [])), \
                patch.object(bi, '_class_lineage', return_value={'TTSBackend', 'BaseModelBackend'}), \
                self.assertLogs(bi.logger, level='WARNING'):
            self.assertEqual({'own': ('m.c', 'C')}, bi.contract_engines('text-to-speech'))


class PackageBasesReadOnceTest(SimpleTestCase):
    """The lineage of a backend class is read from its package's classes (`_package_bases`,
    2026-12-15). The package used to be re-read for EACH class : one `stat` per file, 71 times on
    the first load of the assistant's tools — 33 s of the first page served after a restart."""

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.package = Path(self._tmp.name)
        (self.package / 'a.py').write_text('class Base:\n    pass\n\n\nclass A(Base):\n    pass\n',
                                           encoding='utf-8')
        (self.package / 'b.py').write_text('from a import A\n\n\nclass B(A):\n    pass\n',
                                           encoding='utf-8')

    def tearDown(self):
        bi._PACKAGE_BASES.pop(self.package, None)
        self._tmp.cleanup()

    def _reads(self, name):
        real = bi._FICHIERS_BACKENDS.get
        with mock.patch.object(bi._FICHIERS_BACKENDS, 'get', side_effect=real) as get:
            bases = bi._package_bases(self.package, name)
        return bases, get.call_count

    def test_the_package_is_read_once_for_all_its_classes(self):
        bases, reads = self._reads('B')
        self.assertEqual(({'A'}, {'Base'}), (bases['B'], bases['A']))
        self.assertEqual(2, reads)
        for name in ('A', 'Base', 'B'):
            with self.subTest(name=name):
                self.assertEqual(0, self._reads(name)[1], 'the package was read again')

    def test_a_new_file_or_a_new_class_is_still_seen(self):
        self._reads('B')
        (self.package / 'c.py').write_text('class C(B):\n    pass\n', encoding='utf-8')
        self.assertEqual({'B'}, self._reads('C')[0]['C'])
        with open(self.package / 'a.py', 'a', encoding='utf-8') as f:
            f.write('\n\nclass D(Base):\n    pass\n')
        self.assertEqual({'Base'}, self._reads('D')[0]['D'])
