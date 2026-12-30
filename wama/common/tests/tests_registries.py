"""Tests du mécanisme UNIVERSEL d'actualisation des catalogues (`common/registries.py`).

Ce qui est vérifié est ce qui justifie le mécanisme : qu'un catalogue hérite de son bouton sans
code, que la NATURE déclarée empêche un bouton menteur, et qu'une fonction ajoutée — ou supprimée —
pendant que le serveur tourne devient visible sans redémarrage.
"""
import time
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import NoReverseMatch, reverse
from django.utils.html import escape

from ..registries import (CELERY, DERIVED, EXECUTION_BY_NATURE, MEASURE, NATURES, PROCESS,
                         REDECLARATION, REGISTRIES, Registry, RefreshResult, _cache, _version_key,
                         _SEEN_VERSIONS, is_authorized, register, overview, execution_of, get, launch,
                         mark_refreshed, refresh, synchronize)


class _Anon:
    is_authenticated = False
    is_staff = False


class _Compte:
    is_authenticated = True
    is_staff = False


class _Admin:
    """L'administrateur : le NIVEAU du profil (2026-10-21) — sans le drapeau `is_staff`, qui
    ne décide plus rien dans WAMA."""
    is_authenticated = True
    is_staff = False
    profile = type('Profile', (), {'account_tier': 'admin'})()


class ContratTest(TestCase):
    """Le registre refuse les déclarations incohérentes AU MOMENT de la déclaration."""

    def tearDown(self):
        for key in ('_t_derive', '_t_scan', '_t_nature', '_t_dup', '_t_casse'):
            REGISTRIES.pop(key, None)

    def test_derive_avec_rafraichisseur_refuse(self):
        # S'il a un rafraîchisseur, c'est qu'il stocke : sa nature est mal déclarée.
        with self.assertRaises(ValueError):
            register(Registry(key='_t_derive', label='x', nature=DERIVED, source='s',
                                 refresh=lambda: RefreshResult()))

    def test_non_derive_sans_rafraichisseur_refuse(self):
        with self.assertRaises(ValueError):
            register(Registry(key='_t_scan', label='x', nature='scan', source='s'))

    def test_nature_inconnue_refusee(self):
        with self.assertRaises(ValueError):
            register(Registry(key='_t_nature', label='x', nature='inventee', source='s',
                                 refresh=lambda: RefreshResult()))

    def test_cle_en_double_refusee(self):
        register(Registry(key='_t_dup', label='x', nature=DERIVED, source='s'))
        with self.assertRaises(ValueError):
            register(Registry(key='_t_dup', label='y', nature=DERIVED, source='s'))

    def test_cle_inconnue_nomme_les_cles_connues(self):
        with self.assertRaises(KeyError) as ctx:
            get('inexistant')
        self.assertIn('models', str(ctx.exception))

    def test_une_exception_est_RAPPORTEE_pas_propagee(self):
        # Une actualisation qui plante ne doit pas emporter la page qu'elle sert.
        def _boum():
            raise RuntimeError('boum')
        register(Registry(key='_t_casse', label='x', nature=MEASURE, source='s',
                             refresh=_boum))
        res = refresh('_t_casse')
        self.assertFalse(res.ok)
        self.assertIn('boum', ' '.join(res.messages))


class DeclarationsTest(TestCase):
    """Les registres réels de WAMA."""

    def test_les_registres_attendus_sont_declares(self):
        # Un PLANCHER, pas un inventaire : le nom ne fige plus de compte (« les sept » mentait
        # dès le huitième), et la couverture des nouveaux est le travail de `ConformiteTest`.
        for key in ('models', 'apps', 'functions', 'skills', 'libraries', 'licenses', 'rag'):
            self.assertIn(key, REGISTRIES)

    def test_un_derive_n_a_pas_de_rafraichisseur(self):
        derives = [r for r in REGISTRIES.values() if r.nature == DERIVED]
        self.assertTrue(derives)
        for r in derives:
            self.assertIsNone(r.refresh, f"{r.key} : un dérivé n'a rien à actualiser")

    def test_un_derive_le_DIT_au_lieu_de_faire_semblant(self):
        res = refresh('licenses')
        self.assertTrue(res.ok)
        self.assertIn('rien à actualiser', ' '.join(res.messages))

    def test_l_etat_expose_ce_qui_est_actualisable(self):
        par_cle = {e['key']: e for e in overview()}
        self.assertTrue(par_cle['functions']['refreshable'])
        self.assertFalse(par_cle['licenses']['refreshable'])
        self.assertEqual(par_cle['models']['periodic'], 'model-manager-reconcile')

    def test_tous_les_kinds_declares_existent(self):
        # ⚠ Cette assertion affirmait l'ensemble EXACT {modeles, apps, fonctions, librairies}.
        # Mesuré : un 8ᵉ registre déclarant un `manifest_kind` la faisait échouer — un ajout
        # légitime cassait un test. On vérifie donc la PROPRIÉTÉ (le kind existe), pas l'inventaire.
        from ..manifests import MANIFEST_KINDS
        avec_kind = {r.key for r in REGISTRIES.values() if r.manifest_kind}
        self.assertTrue(avec_kind, "au moins un registre doit porter le lien vers son kind")
        for key in avec_kind:
            self.assertIn(REGISTRIES[key].manifest_kind, MANIFEST_KINDS)

    def test_aucun_registre_sans_source_declaree(self):
        # « Actualiser quoi ? » doit avoir une réponse affichable, sinon le bouton est opaque.
        for r in REGISTRIES.values():
            self.assertTrue(r.source, f"{r.key} : source non déclarée")
            self.assertTrue(r.description, f"{r.key} : description non déclarée")


class ConformiteTest(TestCase):
    """CONFORMITÉ pilotée par le registre — chaque contrôle s'applique à TOUS les registres.

    Réponse au défaut mesuré le 2026-08-22 : en ajoutant un 8ᵉ registre, la suite ne tombait pas,
    **elle devenait muette**. 27 tests sur 29 nommaient des clés en dur, donc le nouveau venu
    recevait zéro couverture et rien ne le disait — un vert qui se lit « couvert ».

    Même geste que `conformity_checker.CRITERIA`, qui mesure les apps depuis un registre de critères
    (chacun relié à son mécanisme). L'infrastructure de test se construit SUR les registres, elle ne
    se recopie pas par sujet.

    ⚠ Ces contrôles portent sur le CONTRAT. La sémantique d'un rafraîchisseur (« le scan détecte-t-il
    un modèle renommé ? ») reste irréductiblement spécifique et vit dans sa propre classe.
    """

    #: Budget d'un registre `processus` : il s'exécute dans le worker web. Au-delà, il bloque le
    #: serveur — mesuré, `apps` en synchrone tenait un worker 31,2 s sur les 8 disponibles.
    BUDGET_PROCESSUS_S = 2.0

    def _chaque(self):
        """Tous les registres. Un sous-test par clé : un échec NOMME le registre fautif."""
        return sorted(REGISTRIES.values(), key=lambda r: r.key)

    def test_nature_et_execution_coherentes(self):
        for r in self._chaque():
            with self.subTest(registre=r.key):
                self.assertIn(r.nature, NATURES)
                if r.nature == DERIVED:
                    self.assertIsNone(r.refresh, "un dérivé n'a rien à actualiser")
                    continue
                self.assertIsNotNone(r.refresh)
                self.assertEqual(
                    execution_of(r), EXECUTION_BY_NATURE[r.nature],
                    "l'exécution déclarée contredit la nature — voir EXECUTION_BY_NATURE")

    def test_chaque_registre_dit_d_ou_vient_son_etat(self):
        # « Actualiser quoi ? » doit avoir une réponse affichable : sans elle le bouton est opaque.
        for r in self._chaque():
            with self.subTest(registre=r.key):
                self.assertTrue(r.label)
                self.assertTrue(r.source, "source non déclarée")
                self.assertTrue(r.description, "description non déclarée")

    def test_permission_connue_et_anonyme_toujours_refuse(self):
        for r in self._chaque():
            with self.subTest(registre=r.key):
                self.assertIn(r.permission, ('staff', 'auth'))
                self.assertFalse(is_authorized(r, _Anon()), "un anonyme n'actualise jamais")

    def test_url_name_resolvable(self):
        # Un `url_name` qui ne se résout pas casserait la page centrale des registres.
        for r in self._chaque():
            if not r.url_name:
                continue
            with self.subTest(registre=r.key):
                try:
                    reverse(r.url_name)
                except NoReverseMatch:
                    self.fail(f"url_name='{r.url_name}' ne se résout pas")

    def test_periodique_designe_une_VRAIE_tache_planifiee(self):
        # Rien ne vérifiait ce champ : il pouvait annoncer « auto » dans l'UI en désignant une
        # entrée de Beat supprimée depuis. Une promesse d'actualisation automatique doit être vraie.
        beat = set(getattr(settings, 'CELERY_BEAT_SCHEDULE', {}) or {})
        for r in self._chaque():
            if not r.periodic:
                continue
            with self.subTest(registre=r.key):
                self.assertIn(r.periodic, beat,
                              "ne correspond à aucune entrée de CELERY_BEAT_SCHEDULE")

    def test_manifest_kind_existe_quand_il_est_declare(self):
        from ..manifests import MANIFEST_KINDS
        for r in self._chaque():
            if not r.manifest_kind:
                continue
            with self.subTest(registre=r.key):
                self.assertIn(r.manifest_kind, MANIFEST_KINDS)

    def test_compter_ne_leve_jamais(self):
        # `overview()` avale les exceptions de `count()` : sans ce test, un compteur cassé
        # afficherait 0 pour toujours sans que personne ne le sache.
        for r in self._chaque():
            if not r.count:
                continue
            with self.subTest(registre=r.key):
                self.assertIsInstance(int(r.count()), int)

    def test_etat_expose_chaque_registre_completement(self):
        champs = {'key', 'label', 'nature', 'nature_label', 'source', 'refreshable', 'permission',
                  'url_name', 'on_startup', 'periodic', 'manifest_kind', 'total'}
        self.assertEqual({e['key'] for e in overview()}, set(REGISTRIES),
                         "un registre déclaré doit apparaître dans l'état")
        for e in overview():
            with self.subTest(registre=e['key']):
                self.assertTrue(champs.issubset(e), f"champs manquants : {champs - set(e)}")
                self.assertEqual(e['refreshable'], REGISTRIES[e['key']].nature != DERIVED)

    def test_lancer_repond_a_TOUT_registre_sans_lever(self):
        # ⚠ On n'EXÉCUTE pas les registres `celery` : `modeles` coûte 20 s et `apps` 31 s, la suite
        # passerait de 3 s à plus d'une minute. `launch()` se contente de les mettre en file —
        # c'est justement ce qu'on vérifie.
        for r in self._chaque():
            with self.subTest(registre=r.key):
                d = launch(r.key)
                self.assertIn('ok', d)
                attendu = execution_of(r) == CELERY and r.nature != DERIVED
                self.assertEqual(d.get('async', False), attendu)

    def test_budget_de_duree_des_registres_en_PROCESSUS(self):
        """LE contrôle qui aurait attrapé les 31 s tout seul.

        Un registre `processus` s'exécute dans le worker web. S'il devient lent, il doit basculer
        en `celery` — et ce test le dit AVANT qu'un utilisateur ne le découvre en attendant.
        """
        for r in self._chaque():
            if r.nature == DERIVED or execution_of(r) != PROCESS:
                continue
            with self.subTest(registre=r.key):
                debut = time.monotonic()
                res = refresh(r.key)
                duree = time.monotonic() - debut
                self.assertTrue(res.ok, f"actualisation en échec : {res.messages}")
                self.assertLess(duree, self.BUDGET_PROCESSUS_S,
                                f"{duree:.1f} s dans le worker web — déclarer execution=CELERY")

    def test_actualiser_deux_fois_ne_change_rien_la_seconde(self):
        # L'idempotence n'est pas un raffinement : un rafraîchisseur qui ajoute à chaque passage
        # gonfle son registre en silence, et le compte-rendu ment à chaque clic.
        for r in self._chaque():
            if r.nature == DERIVED or execution_of(r) != PROCESS:
                continue
            with self.subTest(registre=r.key):
                refresh(r.key)
                second = refresh(r.key)
                self.assertTrue(second.ok)
                self.assertEqual((second.added, second.removed), (0, 0),
                                 "une seconde passe ne doit rien ajouter ni retirer")

    def test_propagation_pour_tout_registre_en_MEMOIRE(self):
        """Générique, et ce n'est pas théorique : c'est ce contrôle qui aurait attrapé la
        propagation écrite avec `django_redis` — paquet absent, mécanisme mort EN SILENCE."""
        if _cache() is None:
            self.skipTest("cache indisponible — la propagation est facultative")
        for r in self._chaque():
            if r.nature != REDECLARATION:
                continue
            with self.subTest(registre=r.key):
                mark_refreshed(r.key)
                vue = _SEEN_VERSIONS.get(r.key)
                self.assertIsNotNone(vue, "l'actualisation doit incrémenter la version partagée")
                _SEEN_VERSIONS[r.key] = vue - 1
                self.assertTrue(synchronize(r.key), "un processus en retard se resynchronise")


class PermissionTest(TestCase):

    def test_a_writing_registry_requires_an_administrator(self):
        self.assertFalse(is_authorized(get('apps'), _Anon()))
        self.assertFalse(is_authorized(get('apps'), _Compte()))
        staff_flag_only = type('StaffFlagOnly', (), {'is_authenticated': True, 'is_staff': True})()
        self.assertFalse(is_authorized(get('apps'), staff_flag_only),
                         "le drapeau Django is_staff fait encore un administrateur")
        self.assertTrue(is_authorized(get('apps'), _Admin()))

    def test_a_shared_registry_is_refreshed_by_a_developer_never_by_a_plain_account(self):
        """2026-10-13 (Fabien's decision): a plain account READS the registries, never refreshes
        them — even one without a shared side effect, which used to be open to every account."""
        from django.contrib.auth.models import User
        from wama.accounts.models import UserProfile
        users = {}
        for tier in ('utilisateur', 'developpeur'):
            user = User.objects.create_user(f'registry_{tier}', password='x')
            UserProfile.objects.update_or_create(user=user, defaults={'account_tier': tier})
            users[tier] = User.objects.get(pk=user.pk)
        self.assertEqual('auth', get('skills').permission)
        self.assertFalse(is_authorized(get('skills'), users['utilisateur']))
        self.assertTrue(is_authorized(get('skills'), users['developpeur']))

    def test_rafraichir_refuse_et_le_DIT(self):
        res = refresh('apps', user=_Compte())
        self.assertFalse(res.ok)
        self.assertIn('réservé', ' '.join(res.messages))


class RechargementAChaudTest(TestCase):
    """LE cas qui justifie le mécanisme : `load_all()` ne voit pas les nouveautés.

    `importlib.import_module` rend le module DÉJÀ importé — une fonction ajoutée pendant que le
    serveur tourne reste donc invisible jusqu'au redémarrage. C'est ce que l'actualisation corrige.

    ⚠ HORS DU DÉPÔT depuis le 2026-10-27 (audit des tests après la perte de `media/`). Ce test
    réécrivait `wama_data/functions/temporal/__init__.py` et créait `_sonde_test.py` dans le
    dépôt, puis restaurait une copie lue au `setUp` : un run interrompu laissait une fausse
    fonction au catalogue du vrai WAMA, et une autre session qui éditait ce `__init__.py` pendant
    le test perdait son travail à la restauration. Le paquet déclarant est désormais JETABLE (un
    dossier temporaire sur `sys.path`), vu par le registre comme une app installée de plus — la
    seule lecture qu'en font `_refresh_functions` et `load_all` (`get_app_configs`) : le même
    rechargement est exercé, sur des fichiers à lui.
    """
    SOURCE = '''from wama.common.catalog.function_catalog import (FunctionCategory, FunctionSpec,
                                                  PortSpec, register)
from wama.common.catalog.data_types import DataType
register(FunctionSpec(key='_sonde_test', name='Sonde', description='test',
                      category=FunctionCategory.TRANSFORM,
                      inputs=[PortSpec('e', DataType.TABLE)],
                      outputs=[PortSpec('s', DataType.TABLE)], fn=lambda x: x))
'''

    def setUp(self):
        import importlib
        import shutil
        import sys
        import tempfile
        import uuid
        from types import SimpleNamespace
        from unittest import mock
        from django.apps import apps
        root = Path(tempfile.mkdtemp(prefix='wama_reload_'))
        self.addCleanup(shutil.rmtree, root, True)
        self.addCleanup(refresh, 'functions')           # runs LAST : the catalog without the probe
        self.package = f'wama_reload_probe_{uuid.uuid4().hex[:8]}'
        declaring = root / self.package / 'functions'
        declaring.mkdir(parents=True)
        (root / self.package / '__init__.py').write_bytes(b'')
        self.INIT = declaring / '__init__.py'
        self.INIT.write_bytes(b'')
        self.init_orig = b''
        self.SONDE = declaring / '_sonde_test.py'
        sys.path.insert(0, str(root))
        self.addCleanup(sys.path.remove, str(root))
        self.addCleanup(lambda: [sys.modules.pop(name) for name in list(sys.modules)
                                 if name.split('.')[0] == self.package])
        installed = apps.get_app_configs
        probe = SimpleNamespace(name=self.package, label=self.package, path=str(root / self.package))
        patcher = mock.patch.object(apps, 'get_app_configs', lambda: [*installed(), probe])
        patcher.start()
        self.addCleanup(patcher.stop)
        importlib.import_module(f'{self.package}.functions')    # imported at « startup »
        # The catalog COMPLETE before each test, as the comparisons assume. Measured on
        # 2026-10-27 in a fresh process : 78 functions after `ready()`, 150 after a full scan —
        # this class only passed behind other tests that had filled it.
        from ..catalog.function_catalog import load_all
        load_all(rescan=True)

    def _ajouter_import(self):
        self.INIT.write_bytes(self.init_orig + b'\nfrom . import _sonde_test  # noqa\n')

    def _catalogue(self):
        from ..catalog.function_catalog import FUNCTION_CATALOG
        return FUNCTION_CATALOG

    def test_actualisation_a_vide_laisse_le_catalogue_INTACT(self):
        avant = len(self._catalogue())
        res = refresh('functions')
        self.assertTrue(res.ok)
        self.assertEqual(len(self._catalogue()), avant)
        self.assertEqual(res.total, avant)

    def test_fonction_ajoutee_a_chaud(self):
        avant = len(self._catalogue())
        self.SONDE.write_text(self.SOURCE, encoding='utf-8')
        self._ajouter_import()

        from ..catalog.function_catalog import load_all
        load_all()
        self.assertNotIn('_sonde_test', self._catalogue(),
                         "load_all() ne peut PAS voir la nouveauté — c'est le défaut corrigé")

        res = refresh('functions')
        self.assertIn('_sonde_test', self._catalogue())
        self.assertEqual(res.added, 1)
        self.assertEqual(res.total, avant + 1)

    def test_fonction_SUPPRIMEE_a_chaud(self):
        # Un fichier effacé pendant que le serveur tourne : recharger lèverait, et la levée
        # restaurerait l'instantané — les fonctions du fichier effacé survivraient à leur
        # propre suppression. Le module doit être RETIRÉ de sys.modules.
        avant = len(self._catalogue())
        self.SONDE.write_text(self.SOURCE, encoding='utf-8')
        self._ajouter_import()
        refresh('functions')
        self.assertIn('_sonde_test', self._catalogue())

        self.SONDE.unlink()
        self.INIT.write_bytes(self.init_orig)
        res = refresh('functions')
        self.assertTrue(res.ok, f"l'actualisation ne doit pas échouer : {res.messages}")
        self.assertNotIn('_sonde_test', self._catalogue())
        self.assertEqual(len(self._catalogue()), avant)


class ExecutionTest(TestCase):
    """OÙ tourne l'actualisation — imposé par la nature, jamais laissé au hasard.

    ⚠ Mesuré le 2026-08-22 : en synchrone dans gunicorn, `apps` bloquait un worker **31,2 s** et
    `modeles` **20,6 s**, sur 4 workers × 2 threads = 8 requêtes concurrentes. Les deux boutons
    d'origine faisaient déjà cela — c'est le défaut que ces tests empêchent de revenir.
    """

    def tearDown(self):
        REGISTRIES.pop('_t_exec', None)

    def test_un_etat_PARTAGE_part_en_celery(self):
        self.assertEqual(execution_of(get('models')), CELERY)
        self.assertEqual(execution_of(get('apps')), CELERY)

    def test_un_registre_en_MEMOIRE_reste_dans_le_process(self):
        # Le faire en Celery rechargerait les modules du worker Celery, pas ceux des processus
        # qui servent les pages : l'actualisation n'aurait aucun effet visible.
        self.assertEqual(execution_of(get('functions')), PROCESS)
        self.assertEqual(execution_of(get('skills')), PROCESS)

    def test_memoire_plus_celery_est_REFUSE(self):
        with self.assertRaises(ValueError) as ctx:
            register(Registry(key='_t_exec', label='x', nature=REDECLARATION, source='s',
                                 refresh=lambda: RefreshResult(), execution=CELERY))
        self.assertIn('MÉMOIRE', str(ctx.exception))

    def test_execution_inconnue_refusee(self):
        with self.assertRaises(ValueError):
            register(Registry(key='_t_exec', label='x', nature=MEASURE, source='s',
                                 refresh=lambda: RefreshResult(), execution='ailleurs'))

    def test_lancer_rend_la_main_pour_un_registre_en_memoire(self):
        d = launch('skills')
        self.assertTrue(d['ok'])
        self.assertFalse(d['async'], "un registre en mémoire s'exécute sur place")
        self.assertIn('summary', d)


class PropagationTest(TestCase):
    """Le trou qu'un registre en mémoire creuse forcément : gunicorn tourne à 4 workers.

    Sans propagation, actualiser dans l'un laisse les trois autres périmés — l'utilisateur verrait
    son total changer d'un rechargement à l'autre. Un mécanisme à moitié efficace est pire
    qu'aucun : il donne l'impression d'avoir agi.
    """

    def test_actualiser_incremente_la_version_partagee(self):
        cache = _cache()
        if cache is None:
            self.skipTest("cache indisponible — la propagation est facultative")
        avant = int(cache.get(_version_key('functions')) or 0)
        mark_refreshed('functions')
        self.assertEqual(int(cache.get(_version_key('functions')) or 0), avant + 1)

    def test_un_processus_en_retard_se_resynchronise(self):
        if _cache() is None:
            self.skipTest("cache indisponible")
        mark_refreshed('functions')
        vue = _SEEN_VERSIONS['functions']
        _SEEN_VERSIONS['functions'] = vue - 1          # simule un AUTRE worker
        self.assertTrue(synchronize('functions'))
        self.assertEqual(_SEEN_VERSIONS['functions'], vue)

    def test_a_jour_il_ne_recharge_PAS(self):
        if _cache() is None:
            self.skipTest("cache indisponible")
        mark_refreshed('functions')
        self.assertFalse(synchronize('functions'), "le coût d'un passage doit être une lecture")

    def test_rien_a_propager_pour_les_autres_natures(self):
        # Un état partagé (base, rapport) est déjà commun à tous les processus.
        self.assertFalse(synchronize('models'))
        self.assertFalse(synchronize('licenses'))


class CouvertureTest(TestCase):
    """La couverture est MESURÉE — elle doit donc être juste, sinon elle rassure à tort."""

    def _resume(self):
        from ..registries_coverage import summary
        return summary()

    def test_chaque_registre_apparait(self):
        r = self._resume()
        self.assertEqual(r['registres'], len(REGISTRIES))
        self.assertEqual({d['key'] for d in r['detail']}, set(REGISTRIES))

    def test_un_derive_n_est_jamais_signale_comme_manquant(self):
        # Il n'a pas de rafraîchisseur, donc aucune sémantique à éprouver. Le signaler
        # produirait une alerte permanente que tout le monde apprendrait à ignorer.
        for d in self._resume()['detail']:
            if REGISTRIES[d['key']].nature == DERIVED:
                with self.subTest(registre=d['key']):
                    self.assertFalse(d['attendu'])
                    self.assertFalse(d['manquant'])

    def test_le_rattachement_trouve_les_tests_qui_nomment_la_cle(self):
        # `fonctions` est le registre le plus éprouvé du lot (rechargement à chaud, propagation) :
        # si la mesure ne le voyait pas, c'est le rattachement qui serait cassé.
        detail = {d['key']: d for d in self._resume()['detail']}
        self.assertGreater(detail['functions']['nb_specifiques'], 2)
        self.assertIn('test_fonction_ajoutee_a_chaud', detail['functions']['specifiques'])

    def test_etat_ne_calcule_la_couverture_QUE_si_on_la_demande(self):
        # Le calcul lit et analyse des fichiers : il n'a rien à faire dans un appel qui ne veut
        # que l'inventaire. `None` (non mesuré) doit rester distinct de 0 (mesuré, aucun test) —
        # les confondre affirmerait « aucun test » là où l'on n'a simplement pas regardé.
        for e in overview():
            self.assertIsNone(e['tests_specifiques'])
        for e in overview(with_coverage=True):
            with self.subTest(registre=e['key']):
                self.assertIsInstance(e['tests_specifiques'], int)
                self.assertEqual(e['tests_manquants'],
                                 REGISTRIES[e['key']].nature != DERIVED
                                 and e['tests_specifiques'] == 0)

    def test_la_couverture_generique_vaut_pour_TOUS(self):
        # Le contrat est couvert partout : l'absence de test spécifique n'est pas une absence
        # de test, et confondre les deux pousserait à écrire des tests de complaisance.
        for d in self._resume()['detail']:
            self.assertTrue(d['generique'])


class NormeUrlsTest(TestCase):
    """Norme des URLs de pages registres (Fabien, 2026-09-01) : nom `<pluriel anglais>_catalog`
    aligné sur son chemin. Sans garde, la dérive mesurée ce jour reviendrait au prochain
    registre : 2 noms au singulier sous des chemins au pluriel, 2 chemins français sur 9, un
    nom (`external_sources_catalog`) désaligné de son chemin (`sources/`).
    """

    #: Pages de registre qui ne sont PAS des catalogues — exemptions NOMMÉES, jamais tacites :
    #: l'index du model_manager est la page d'accueil d'une app, `rag` une page personnelle.
    #: `memories` rejoint `rag` le 2026-09-09 pour la raison EXACTEMENT identique, et c'est ce
    #: qui la justifie : `MemoryItem` et `RagChunk` sont deux jumeaux (mêmes mixins, un seul
    #: `recall()`). Les normer différemment ferait de l'un un catalogue et de l'autre une page
    #: personnelle — l'asymétrie de surface que cette page a précisément été écrite pour finir.
    #: `media_library:index` (2026-10-27) : l'accueil de la médiathèque, dont l'onglet
    #: « Mots-clés » est la page du registre `prompt_keywords` — même motif que l'index du
    #: model_manager.
    # `binders` (« Mes classeurs », 2026-12-24) : une page personnelle, comme `rag` et `memories`.
    HORS_NORME = {'model_manager:index', 'common:rag', 'common:memories', 'media_library:index',
                  'common:binders'}

    def test_tout_nom_de_page_catalogue_finit_en_catalog(self):
        from ..registries import REGISTRIES
        for r in REGISTRIES.values():
            if not r.url_name or r.url_name in self.HORS_NORME:
                continue
            with self.subTest(registre=r.key):
                self.assertTrue(
                    r.url_name.endswith('_catalog'),
                    f"url_name='{r.url_name}' — la norme est `<pluriel anglais>_catalog`, "
                    f"ou une exemption NOMMÉE dans HORS_NORME")

    #: Pages de registre qui n'ont PAS le squelette catalogue (en-tête commun) — exemptions
    #: NOMMÉES : l'index du model_manager est l'accueil d'une app, `rag` une page personnelle
    #: (liste en mode server), `apps` une page bespoke dont les h2 titrent des SECTIONS.
    #: Toutes trois portent la barre commune — c'est l'en-tête qu'elles n'ont pas.
    HORS_SQUELETTE = {'model_manager:index', 'common:rag', 'common:apps_catalog',
                      # `memories` : même exemption que `rag`, même motif (page personnelle,
                      # liste en mode server). Elle porte bien la barre commune — c'est
                      # l'en-tête catalogue qu'elle n'a pas, comme sa jumelle.
                      'common:memories',
                      # La médiathèque (registre `prompt_keywords`) : l'accueil d'une app, comme
                      # celui du model_manager — elle porte la barre commune.
                      'media_library:index'}

    def test_chaque_page_de_registre_rend_la_barre_de_filtrage_commune(self):
        """L'uniformité des pages registres se MESURE (demande Fabien, 01/09).

        Deux marqueurs : la barre commune (`.wama-filter-bar`, apparence model_manager promue
        référence le 20/08) — exigée PARTOUT, même quand une page garde son MÉCANISME propre
        (fonctions, model_manager : filtrage d'un tableau JS re-rendu, documenté dans leurs
        gabarits) — et l'en-tête commun (`_catalog_header.html`, titre + bouton hérité),
        exigé hors exemptions nommées. Une page de registre sans eux est une dérive.
        """
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        compte = get_user_model().objects.create_superuser(
            'uniformite_registres_test', 'uniformite@test.local', 'x')
        self.client.force_login(compte)
        from ..registries import REGISTRIES
        for r in REGISTRIES.values():
            if not r.url_name:
                continue
            with self.subTest(registre=r.key):
                rep = self.client.get(reverse(r.url_name))
                self.assertEqual(rep.status_code, 200)
                self.assertContains(rep, 'wama-filter-bar')
                if r.url_name not in self.HORS_SQUELETTE:
                    self.assertContains(
                        rep, 'wama-cat-header',
                        msg_prefix="en-tête commun absent (_catalog_header.html)")

    def _account(self, name, tier=''):
        from django.contrib.auth import get_user_model

        from wama.accounts.permissions import set_account_tier
        account = get_user_model().objects.create_user(name, password='x')
        if tier:
            set_account_tier(account, tier)
        return get_user_model().objects.get(pk=account.pk)

    def test_every_registry_has_a_page_and_the_shared_one_shows_all_its_entries(self):
        """A registry nobody can open is a list WAMA keeps to itself (2026-12-30: four of them)."""
        from ..services.registry_pages import PAGES
        self.assertEqual([], sorted(r.key for r in REGISTRIES.values() if not r.url_name))
        admin = self._account('entries_admin', 'admin')
        self.client.force_login(admin)
        for key, page in PAGES.items():
            with self.subTest(registry=key):
                shown = self.client.get(reverse(REGISTRIES[key].url_name))
                rows = shown.context['rows']
                self.assertEqual(set(REGISTRIES[key].entries()), {row['id'] for row in rows})
                keys = {facet for facet, *_ in page.facets}
                for row in rows:
                    self.assertTrue(row['name'] and row['text'] and row['badges'], row['id'])
                    self.assertEqual(keys, set(row['facets']), row['id'])
                    self.assertContains(shown, f'data-id="{escape(row["id"])}"')

    def test_the_shared_page_names_only_what_the_account_may_know(self):
        from unittest import mock

        from wama.model_manager.models import AIModel

        from ..app_registry import APP_CATALOG
        from ..services import registry_pages as pages
        plain, admin = self._account('entries_plain'), self._account('entries_chief', 'admin')

        def seen(key, user):
            return {row['id'] for row in pages.page_context(key, user)['rows']}
        app = next(key.partition('.')[0] for key in seen('tracks', admin) if key.partition('.')[0] in APP_CATALOG)
        with mock.patch('wama.accounts.app_access.sandbox_owners', return_value={app: ('someone',)}):
            for key in ('tracks', 'tools'):
                hidden = seen(key, admin) - seen(key, plain)
                self.assertTrue(any(app in entry for entry in hidden), key)
        outside = {'mcp_x_y': {'effect': 'write', 'family': 'x', 'origin': 'external'}}
        with mock.patch('wama.common.registries_builtin._external_tools', return_value=outside):
            self.assertIn('mcp_x_y', seen('tools', admin))
            self.assertNotIn('mcp_x_y', seen('tools', plain))
        AIModel.objects.create(model_key='t:mine', name='Hidden one', model_type='llm', source='t', owner=admin,
                               visibility='private')
        measured = mock.Mock(key='bench:x', runner='bench', tasks=frozenset({'ocr'}), models={'t:mine'}, label='banc x',
                             replayable=False, reason='not a bench (/srv/secret/reference.json)')
        with mock.patch('wama.common.catalog.measures.evaluation_sets', return_value=[measured]), \
                mock.patch('wama.common.catalog.measures.missing_cells', return_value=[]):
            self.assertIn('Hidden one', str(pages.page_context('measures', admin)))
            self.assertNotIn('Hidden one', str(pages.page_context('measures', plain)))
            self.assertIn('/srv/secret', str(pages.page_context('measures', admin)))
            self.assertNotIn('/srv/secret', str(pages.page_context('measures', plain)))

    def test_every_gesture_and_kind_of_a_track_has_its_word(self):
        from ..catalog import marks
        from ..services import registry_pages as pages
        self.assertLessEqual(set(marks.EDIT_DETAILS), set(pages.GESTURES))
        self.assertEqual(set(marks.AXES), set(pages.TRACK_AXES))
        declared = REGISTRIES['tracks'].entries().values()
        self.assertLessEqual({g for t in declared for g in t['gestures']}, set(pages.GESTURES))
        self.assertLessEqual({t['kind'] for t in declared}, set(pages.TRACK_KINDS))
        self.assertLessEqual({t['rows'] for t in declared}, set(pages.TRACK_ROWS))

    def test_the_assistant_is_told_the_page_of_each_registry(self):
        from wama.tool_api import list_registries
        told = {r['key']: r['page'] for r in list_registries(self._account('entries_asker', 'admin'))['registries']}
        self.assertEqual({key: reverse(r.url_name) for key, r in REGISTRIES.items()},
                         {key: told[key] for key in REGISTRIES})

    def test_les_anciens_chemins_francais_redirigent_en_permanent(self):
        # Le renommage ne casse aucun favori ni aucune citation des §REPRISE historiques.
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        compte = get_user_model().objects.create_user('norme_urls_test', password='x')
        self.client.force_login(compte)
        for ancien, nom in (('/common/registres/', 'common:registries'),
                            ('/common/licences/', 'common:licenses_catalog')):
            with self.subTest(chemin=ancien):
                r = self.client.get(ancien)
                self.assertEqual(r.status_code, 301)
                self.assertEqual(r['Location'], reverse(nom))


class ResumeTest(TestCase):

    def test_aucun_changement_est_DIT(self):
        # Un compte-rendu muet se lit comme un échec.
        self.assertIn('aucun changement', RefreshResult(total=12).summary())

    def test_le_resume_compte(self):
        r = RefreshResult(added=2, updated=1, removed=3, total=40)
        self.assertIn('2 ajoutés', r.summary())
        self.assertIn('3 retirés', r.summary())
        self.assertIn('40 au total', r.summary())
