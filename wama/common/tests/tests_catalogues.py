"""
CONFORMITÉ des trois autres registres déclaratifs — `MECHANISMS` (ex-`MECANISMES`, renommé le 2026-09-15), `MANIFEST_KINDS`, `APP_CATALOG`.

POURQUOI CE FICHIER (pending #6 du §REPRISE 2026-08-22 « WAMA DATA → MONDES → REGISTRES »)

    `tests_registries.py::ConformiteTest` a porté l'infrastructure de test SUR le registre des
    registres : chaque contrôle boucle sur TOUS les registres, donc le 8ᵉ hérite de la couverture
    en naissant. Le défaut qui l'a motivé — « en ajoutant un registre la suite ne tombait pas,
    **elle devenait muette** » — n'était pas propre à ce registre-là. Il vaut pour tout registre
    déclaratif du dépôt. Mesuré avant d'écrire, le 2026-08-22 :

        MECANISMES      88 entrées → **0 test**            (ni contrat, ni sémantique)
        MANIFEST_KINDS   7 entrées → **0 test** nommant le registre
        APP_CATALOG     11 entrées → 2 tests (`tests.py`), dont un plancher `len >= 10`

    Un plancher n'est pas un contrat : il reste vert quand la 12ᵉ app arrive avec une catégorie
    inventée. C'est le même vert trompeur, une strate plus bas.

CE QUE CES CONTRÔLES COUVRENT, ET CE QU'ILS NE COUVRENT PAS

    Le CONTRAT d'une entrée : ses champs obligatoires, ses références qui doivent résoudre
    (fichier, document, URL), ses valeurs qui doivent appartenir à une énumération, la cohérence
    entre deux champs qui se conditionnent. La SÉMANTIQUE reste ailleurs — « le scan détecte-t-il
    un modèle renommé ? » est irréductiblement spécifique, et `mecanismes_scan` a ses propres
    contrôles côté `doc_facts`.

⚠ ON NE REDIT PAS CE QUI EST DÉJÀ TESTÉ. `tests.py::PagesSmokeTests` résout et REND l'index de
    chaque app du catalogue : la résolvabilité d'`url_name` y est donc déjà prouvée, plus fort
    qu'ici. On ne la reprend pas — en revanche les surfaces hors catalogue (alors des `extra_links`
    de catégories, depuis le 2026-10-02 des `register_surface`) n'étaient testées nulle part, alors
    qu'un lien y avait été silencieusement omis par le garde `NoReverseMatch`. C'est là qu'il
    manquait un test.

⚠ LE PIÈGE DU VERT SUR DU VIDE. Une boucle sur un registre vide passe : zéro sous-test, zéro
    échec. Deux harnais du dépôt ont déjà annoncé « 0 FAIL » sur du vide. Chaque classe vérifie
    donc d'abord que son registre est peuplé — sans quoi tous les contrôles qui suivent mentent.
"""
from __future__ import annotations

import inspect
import re
from pathlib import Path

from django.conf import settings
from django.test import TestCase
from django.urls import NoReverseMatch, reverse

from wama.common.catalog.function_catalog import INPUT_GROUPS


def _base() -> Path:
    return Path(settings.BASE_DIR)


def _fichier_du_doc(doc: str) -> str:
    """`doc` s'écrit « CHEMIN.md §ancre » — l'ancre n'est pas une partie du chemin.

    Sans cette découpe le contrôle déclare 24 documents introuvables sur 57 (mesuré en écrivant
    ce fichier) : un faux positif massif, qui aurait fait retirer le contrôle plutôt que corriger
    les entrées.
    """
    return doc.split(' §')[0].strip()


class MecanismesConformiteTest(TestCase):
    """Contrat des mécanismes déclarés (le NOMBRE vit dans le registre, jamais ici — « 88 »
    écrit à cette place était devenu faux à 109) — la carte `WAMA_MECANISMES.md` est
    GÉNÉRÉE d'ici.

    Une entrée fausse ne casse rien à l'exécution : elle produit une ligne de carte qui pointe
    dans le vide, ou un compte de consommateurs mesuré sur le mauvais symbole. Donc rien ne la
    signale, sauf ceci.
    """

    def _chaque(self):
        from wama.common.mecanismes import MECHANISMS
        return sorted(MECHANISMS, key=lambda m: m.key)

    def test_le_registre_est_peuple(self):
        # Garde anti-« vert sur du vide » : sans elle, un import cassé rendrait toute la classe
        # verte en n'exécutant aucun sous-test.
        self.assertGreaterEqual(len(self._chaque()), 80)

    def test_cle_unique(self):
        cles = [m.key for m in self._chaque()]
        doublons = sorted({c for c in cles if cles.count(c) > 1})
        self.assertEqual(doublons, [], f"clés déclarées deux fois : {doublons}")

    def test_identite_declaree(self):
        # `nom` et `role` sont le texte de la carte : vides, la ligne existe sans rien dire.
        for m in self._chaque():
            with self.subTest(mecanisme=m.key):
                self.assertTrue(m.key.strip(), "clé vide")
                self.assertTrue(m.name.strip(), "nom non déclaré")
                self.assertTrue(m.role.strip(), "rôle non déclaré")

    def test_domaine_pose_sur_chaque_entree(self):
        """Le domaine est posé par `_domain()` sur un GROUPE — une entrée hors groupe le perd.

        Elle disparaît alors de toutes les sous-tables de la carte : la ligne n'est pas fausse,
        elle est invisible. C'est le défaut trouvé sur `app_sandbox` en écrivant ce test.
        """
        for m in self._chaque():
            with self.subTest(mecanisme=m.key):
                self.assertTrue(m.domain, "domaine vide — entrée déclarée hors d'un _domaine()")

    def test_domicile_existe(self):
        for m in self._chaque():
            with self.subTest(mecanisme=m.key):
                self.assertTrue((_base() / m.home).exists(),
                                f"domicile introuvable : {m.home}")

    def test_annexes_existent(self):
        for m in self._chaque():
            for annexe in m.annexes:
                with self.subTest(mecanisme=m.key, annexe=annexe):
                    self.assertTrue((_base() / annexe).exists(), f"annexe introuvable : {annexe}")

    def test_doc_designe_un_document_DU_DEPOT(self):
        """Un `doc` sert à qui lit le dépôt. Il doit donc s'y ouvrir.

        `doc=''` est licite et VOULU : c'est le trou que la carte rend visible (31 mécanismes au
        2026-08-22). Ce qui ne l'est pas, c'est un pointeur que personne ne peut suivre — défaut
        trouvé ici sur `org_sync`, qui désignait un souvenir d'agent et non un fichier.
        """
        for m in self._chaque():
            if not m.doc:
                continue
            with self.subTest(mecanisme=m.key):
                fichier = _fichier_du_doc(m.doc)
                self.assertTrue(fichier.endswith('.md'),
                                f"doc={m.doc!r} ne désigne pas un document du dépôt")
                self.assertTrue((_base() / fichier).exists(), f"document introuvable : {fichier}")

    def test_symbole_appartient_au_mecanisme(self):
        """⚠ Le contrat exact vient de l'ACCESSEUR, pas de l'intuition.

        `mecanismes_scan.consumers()` cherche le symbole PARTOUT SAUF dans le domicile et les
        annexes — un symbole absent du domicile n'est donc pas fautif (`api_v1` est un namespace
        d'URL déclaré dans `urls.py`, l'annexe). Ce qui serait fautif, c'est un symbole que le
        mécanisme ne possède nulle part : le compte porterait alors sur le bien d'autrui.
        """
        for m in self._chaque():
            if not m.symbol:
                continue
            with self.subTest(mecanisme=m.key):
                siens = [m.home, *m.annexes]
                present = any(
                    (_base() / rel).exists()
                    and m.symbol in (_base() / rel).read_text(encoding='utf-8', errors='ignore')
                    for rel in siens
                )
                self.assertTrue(present,
                                f"symbole '{m.symbol}' absent des fichiers du mécanisme {siens}")

    def test_un_fichier_de_harnais_ne_rend_pas_une_app_ADOPTANTE(self):
        """MESURER un mécanisme n'est pas l'ADOPTER (corrigé le 2026-09-08).

        `consuming_apps` alimente le contrôle de jonction, dont la phrase est « mécanismes
        de niveau app SANS critère de grille — **adoptés par des apps** ». Un `tests*.py` y
        entrait comme n'importe quel fichier : un test ajouté à `wama/imager/tests.py`, qui
        appelle `queue_dnd_attrs` pour construire l'URL que le gabarit émet (c'est le BON test),
        faisait apparaître « `queue_dnd` adopté par 1 app : imager ».

        Le biais portait sur **83 mécanismes** / **328** fichiers de harnais comptés. Et il est
        CORROBORÉ par une trouvaille indépendante du même jour : la recalibration de la grille a
        constaté que la preuve de `backend_contract` pointait `tests_table_transformer.py`
        (reader) et `nightly_scenarios.py` (enhancer) — mêmes deux apps que cette exclusion
        retire ici. *Deux instruments, un seul biais.*

        ⚠ La colonne « consommateurs » de la carte n'est PAS touchée : un test importe
        réellement le domicile, ce compte ne mentait pas.
        """
        from wama.common.services.mecanismes_scan import _is_harness, consuming_apps

        for rel, attendu in (('wama/imager/tests.py', True),
                             ('wama/common/tests/tests_queue_dnd.py', True),
                             ('wama/common/services/nightly_scenarios.py', True),
                             ('wama/common/services/test_utils.py', True),
                             ('wama/imager/views.py', False),
                             ('wama/common/templates/common/_queue_toolbar.html', False),
                             # Piège : le nom CONTIENT « test » sans être un harnais.
                             ('wama/common/utils/latest_tests.py', False)):
            with self.subTest(fichier=rel):
                self.assertEqual(attendu, _is_harness(rel))

        # Contre-épreuve fonctionnelle : un mécanisme dont le SEUL consommateur d'app est un
        # harnais ne doit produire AUCUNE app adoptante.
        faux = type('M', (), {'home': 'wama/common/x.py', 'annexes': (), 'symbol': ''})()
        self.assertEqual([], consuming_apps(faux, {}, ['wama/imager/tests.py']))


class ManifestKindsConformiteTest(TestCase):
    """Contrat des 7 kinds de manifeste. Aucun défaut au 2026-08-22 : garde pour le 8ᵉ.

    C'est le sens même de l'exercice — ces contrôles ne valent pas par ce qu'ils trouvent
    aujourd'hui, mais par ce qu'un kind ajouté demain ne pourra plus contourner en silence.
    """

    def _chaque(self):
        from wama.common.manifests import MANIFEST_KINDS
        return sorted(MANIFEST_KINDS.items())

    def test_le_registre_est_peuple(self):
        # Les kinds sont enregistrés par IMPORT À EFFET DE BORD (`manifests/__init__.py`) : un
        # import réordonné les ferait tous disparaître sans lever.
        self.assertGreaterEqual(len(self._chaque()), 7)

    def test_cle_du_dict_et_kind_declare_coincident(self):
        # `get_kind()` sert par la clé du dict, `extract()` réécrit `kind` dans l'enveloppe :
        # les deux divergeant, un manifeste sortirait étiqueté autrement qu'il n'a été demandé.
        for cle, mk in self._chaque():
            with self.subTest(kind=cle):
                self.assertEqual(mk.kind, cle)

    def test_description_declaree(self):
        for cle, mk in self._chaque():
            with self.subTest(kind=cle):
                self.assertTrue((mk.description or '').strip(), "description non déclarée")

    def test_validate_rend_une_LISTE_sans_lever(self):
        """`validate` est appelé sur du `body` arbitraire (ingest d'un fichier fourni).

        Il doit rapporter les erreurs, jamais les propager : une exception ici remonterait en 500
        au lieu d'un compte-rendu de validation.
        """
        for cle, mk in self._chaque():
            with self.subTest(kind=cle):
                self.assertTrue(callable(mk.validate))
                try:
                    erreurs = mk.validate({})
                except Exception as exc:                      # noqa: BLE001 — c'est le défaut visé
                    self.fail(f"validate({{}}) lève {type(exc).__name__}: {exc}")
                self.assertIsInstance(erreurs, list)

    def test_extract_rend_None_sur_une_cle_inconnue(self):
        # Contrat du round-trip : « pas d'entrée » se dit par None, pas par une exception —
        # `manifest_export` boucle sur des clés dont certaines ont pu disparaître entre-temps.
        for cle, mk in self._chaque():
            if not mk.extract:
                continue
            with self.subTest(kind=cle):
                try:
                    self.assertIsNone(mk.extract('__cle_inexistante_pour_le_test__'))
                except Exception as exc:                      # noqa: BLE001
                    self.fail(f"extract(clé inconnue) lève {type(exc).__name__}: {exc}")

    def test_write_back_et_un_write_back_vont_PAR_PAIRE(self):
        """La réversibilité est au contrat (spec §7.1) : ce qu'un kind écrit, il doit le retirer.

        Un `write_back` sans retour laisse des entrées dérivées qu'aucun geste ne défait — la
        moitié d'un mécanisme, et c'est la moitié qui salit.
        """
        for cle, mk in self._chaque():
            with self.subTest(kind=cle):
                self.assertEqual(bool(mk.write_back), bool(mk.un_write_back),
                                 "write_back et un_write_back doivent être déclarés ensemble")

    def test_le_write_back_expose_apply_en_MOT_CLE(self):
        """`apply=False` = dry-run. Positionnel, un appelant l'inverserait par accident.

        L'annotation d'origine (`Callable[[dict], None]`) ne décrivait ni l'argument ni le retour,
        et faisait diagnostiquer à tort les implémentations existantes — d'où un contrôle qui
        porte sur la signature RÉELLE plutôt que sur l'annotation.
        """
        for cle, mk in self._chaque():
            for nom, fonction in (('write_back', mk.write_back),
                                  ('un_write_back', mk.un_write_back)):
                if not fonction:
                    continue
                with self.subTest(kind=cle, fonction=nom):
                    params = inspect.signature(fonction).parameters
                    self.assertIn('apply', params, "pas de dry-run possible")
                    self.assertEqual(params['apply'].kind, inspect.Parameter.KEYWORD_ONLY,
                                     "`apply` doit être keyword-only")
                    self.assertIs(params['apply'].default, False,
                                  "le défaut doit être le DRY-RUN")

    #: Kinds qui DÉCLARENT un `write_back`. Inventaire TENU, pas indicatif : l'en-tête de
    #: `kinds.py` porte la table « qui projette, et dans quelle mesure », et elle a MENTI
    #: du 2026-08-11 au 2026-09-09 — elle annonçait « 3 kinds » et rangeait `function`
    #: parmi ceux qui n'en ont PAS, alors qu'il en enregistrait un depuis un mois.
    #: Ajouter ou retirer une projection FAIT TOMBER ce test : c'est le rappel d'aller
    #: rouvrir la table. *Une table d'en-tête que rien ne tient dérive par le haut.*
    KINDS_QUI_PROJETTENT = {'app', 'function', 'library', 'model'}

    def test_l_INVENTAIRE_des_kinds_qui_projettent_est_TENU(self):
        projettent = {cle for cle, mk in self._chaque() if mk.write_back}
        self.assertEqual(
            projettent, self.KINDS_QUI_PROJETTENT,
            "l'inventaire des kinds projetants a changé — mettre à jour la table de "
            "l'en-tête de `wama/common/manifests/kinds.py` DANS LE MÊME COMMIT")


class CorpusNePorteQueDuDeclaratifTest(TestCase):
    """
    Le corpus de manifestes est un support d'APPRENTISSAGE (`manifest_export` : « un manifeste
    invalide exporté enseignerait une erreur »). Il ne doit donc contenir que du DÉCLARATIF —
    ni chemin de cette machine, ni état d'installation à l'instant T.

    Mesuré le 2026-09-19 avant le filtre : `extra_info.path` sur **82** des 141 manifestes de
    modèles, avec le chemin ABSOLU de la machine (`/mnt/d/WAMA/…`) — dans un dépôt PUBLIC, et
    en doublon de `local_path`, que le write-back PRÉSERVE (il ne projette jamais `extra_info`).
    Un LLM entraîné là-dessus apprendrait à inventer des chemins absolus.
    """

    def _manifestes(self):
        from pathlib import Path

        from django.conf import settings
        base = Path(settings.BASE_DIR)
        for dossier in ('models', 'apps', 'libraries', 'functions', 'pipelines', 'datasets'):
            for f in sorted((base / 'manifests' / dossier).glob('*.json')):
                yield f

    def test_aucun_chemin_absolu_de_cette_machine(self):
        # Motifs volontairement LARGES : le dépôt est public, et un chemin de dev qui fuite ne
        # se remarque pas à la relecture d'un diff de 141 fichiers.
        motifs = ('/mnt/', 'D:\\\\', 'C:\\\\', '/home/', '/Users/')
        fautifs = []
        for f in self._manifestes():
            texte = f.read_text(encoding='utf-8')
            for motif in motifs:
                if motif in texte:
                    fautifs.append(f"{f.name} contient {motif!r}")
                    break
        self.assertEqual(fautifs, [], "chemins absolus dans le corpus")

    def test_aucune_cle_d_etat_machine_dans_extra_info(self):
        """La liste NOIRE est appliquée à l'export : si une de ces clés réapparaît, c'est que
        le filtre a été contourné (nouveau chemin d'écriture, ou `--force`)."""
        import json

        from wama.common.management.commands.manifest_export import _EXTRA_INFO_ETAT_MACHINE
        fautifs = []
        for f in self._manifestes():
            try:
                body = (json.loads(f.read_text(encoding='utf-8')).get('body') or {})
            except Exception:
                continue
            vues = set(body.get('extra_info') or {}) & _EXTRA_INFO_ETAT_MACHINE
            if vues:
                fautifs.append(f"{f.name} : {sorted(vues)}")
        self.assertEqual(fautifs, [], "état machine dans le corpus")
        # 2026-12-27: what the sync keeps because WAMA decided it never enters a public corpus.
        from wama.common.management.commands.manifest_export import _sans_etat_machine
        from wama.model_manager.services.model_evaluation import ENTRIES_KEY
        from wama.model_manager.services.unused_models import KEPT_KEY, UNUSED_KEY
        decided = {key: {'by': 'someone'} for key in (ENTRIES_KEY, UNUSED_KEY, KEPT_KEY)}
        self.assertEqual({'other': 1}, _sans_etat_machine(dict(decided, other=1)))

    def test_deux_cles_qui_ne_different_que_par_la_casse_sont_refusees(self):
        """Sous Windows et macOS elles donneraient UN seul fichier : le 2026-09-18, l'export
        d'une ligne périmée a ainsi écrasé le manifeste d'une ligne vivante."""
        from wama.common.management.commands.manifest_export import _nom_fichier
        lot = ['albert:qwen3-coder-30b-a3b-instruct', 'albert:qwen3-coder-30b-A3b-instruct']
        self.assertEqual(_nom_fichier(lot[0], []), 'albert__qwen3-coder-30b-a3b-instruct')
        with self.assertRaises(ValueError):
            _nom_fichier(lot[1], lot)

    def test_an_explicit_key_never_overwrites_its_live_case_twin(self):
        """Récidive du 2026-10-22 : une clé EXPLICITE (`corpus.follow`, appelé par
        `set_identity`) partait seule dans son lot, et la ligne retirée a réécrit le manifeste
        de sa jumelle vivante. La ligne vivante, elle, s'exporte toujours."""
        import tempfile
        from pathlib import Path

        from django.core.management import call_command

        from wama.model_manager.models import AIModel
        live, dead = 'albert:temoin-casse-a3b', 'albert:temoin-casse-A3b'
        AIModel.objects.create(model_key=live, name=live, model_type='llm', source='albert',
                               is_available=True, execution='cloud')
        # ÉCARTÉE par un humain (`exclusion`) : elle garde son manifeste, donc elle s'exporte —
        # c'est là que la garde de casse joue.
        AIModel.objects.create(model_key=dead, name=dead, model_type='llm', source='albert',
                               is_available=False, execution='cloud',
                               extra_info={'exclusion': {'date': '2026-10-22', 'raison': 'témoin'}})
        with tempfile.TemporaryDirectory() as out:
            with self.assertRaises(ValueError):
                call_command('manifest_export', dead, kind='model', out=out, verbosity=0)
            self.assertEqual([], list(Path(out).glob('*.json')))
            call_command('manifest_export', live, kind='model', out=out, verbosity=0)
            self.assertEqual(['albert__temoin-casse-a3b.json'],
                             [p.name for p in Path(out).glob('*.json')])
            # Que son fournisseur ne liste plus (2026-12-02), la jumelle SORT du corpus : son
            # export à la clé n'écrit rien, et ne retire jamais un fichier qui, sur un système
            # insensible à la casse, EST celui de la vivante — imité ici par un lien dur (deux
            # noms, un fichier), que le système de fichiers du test soit sensible à la casse ou non.
            import os
            AIModel.objects.filter(model_key=dead).update(
                extra_info={'unlisted_at': '2026-12-02T01:40:00+00:00'})
            alive = Path(out) / 'albert__temoin-casse-a3b.json'
            twin = Path(out) / 'albert__temoin-casse-A3b.json'
            if not twin.exists():                      # sensible à la casse : le lien fait le jumeau
                os.link(alive, twin)
            call_command('manifest_export', dead, kind='model', out=out, verbosity=0)
            self.assertTrue(twin.exists() and alive.exists(),
                            'le fichier de la ligne vivante a été retiré sous le nom de sa jumelle')
            self.assertGreater(alive.stat().st_size, 10)
            # Contre-épreuve : un AUTRE fichier (un vrai reste de la jumelle) se retire, lui.
            twin.unlink()
            if not twin.exists() and alive.exists():   # système sensible à la casse seulement
                twin.write_text('{}\n', encoding='utf-8')
                call_command('manifest_export', dead, kind='model', out=out, verbosity=0)
                self.assertFalse(twin.exists(), 'le reste de la jumelle sortie devait partir')
                self.assertTrue(alive.exists())

    def test_les_modeles_du_catalogue_sont_ENUMERES_pas_seulement_derives(self):
        """Un modèle qu'aucune app ne déclare n'avait jamais de manifeste : mesuré, 12 lignes
        cloud (11 `anthropic:*` + `claude_code:default`)."""
        from wama.common.management.commands.manifest_export import _model_keys
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='anthropic:temoin-enumere', name='Témoin',
                               model_type='llm', source='anthropic', is_available=True,
                               execution='cloud')
        AIModel.objects.create(model_key='anthropic:temoin-retire', name='Retiré',
                               model_type='llm', source='anthropic', is_available=False,
                               execution='cloud')
        cles = _model_keys()
        self.assertIn('anthropic:temoin-enumere', cles)
        # Une ligne RETIRÉE reste hors du corpus : `retire_unlisted` la MARQUE au lieu de la
        # supprimer (elle porte l'historique), et l'exporter risquerait d'écraser le manifeste
        # d'une clé voisine à la casse près.
        self.assertNotIn('anthropic:temoin-retire', cles)


class ApplyManifestsRendCompteDesREFUSTest(TestCase):
    """`apply_manifests` doit distinguer « sauté » d'« inchangé ».

    ⚠ DÉFAUT MESURÉ le 2026-09-09 : `--kind function` annonçait « créés 0 · modifiés 0 ·
    **inchangés 62** » alors qu'AUCUN des 62 manifestes n'avait été tenté — tous refusés par
    `write_back_function` (binding `pure`/`app` = catalogue CODE), avec une raison que
    l'appelant JETAIT. Un refus compté comme « déjà synchrone » se lit comme un succès.
    *Un vert qui ne se joue pas est pire qu'un rouge.*
    """

    def _plan(self, kind: str) -> str:
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command('apply_manifests', '--kind', kind, stdout=out, stderr=out)
        return out.getvalue()

    def test_un_corpus_entierement_REFUSE_ne_se_dit_pas_inchange(self):
        sortie = self._plan('function')
        # ⚠ Anti-vacuité : sans cette borne, un corpus VIDE ferait passer le test en silence
        # — le défaut « 0 FAIL sur du vide » que deux harnais du dépôt ont déjà commis.
        self.assertRegex(sortie, r'sautés [1-9]',
                         "aucun manifeste `function` sauté : corpus vide ou write_back changé ?")
        self.assertIn('inchangés 0', sortie,
                      "un manifeste REFUSÉ ne doit jamais être compté « inchangé »")

    def test_la_RAISON_du_refus_est_rendue_lisible(self):
        # La raison est ce qui distingue « je n'ai rien eu à faire » de « je n'ai rien tenté ».
        self.assertIn('catalogue CODE', self._plan('function'))

    def test_un_kind_qui_projette_VRAIMENT_ne_saute_rien(self):
        # Contre-épreuve : le compteur ne doit pas s'allumer partout. `library` est le kind
        # d'initialisation — il projette, donc il ne saute rien.
        self.assertIn('sautés 0', self._plan('library'))

    def test_les_DEUX_formes_de_skipped_du_depot_se_lisent(self):
        """`skipped` a deux formes ANTÉRIEURES au lecteur : chaîne (`write_back_function`) et
        liste de `{field, reason}` (`write_back_app`). En inventer une troisième pour
        uniformiser serait le chemin parallèle qu'on refuse."""
        from wama.common.management.commands.apply_manifests import _skip_reason
        self.assertEqual(_skip_reason('binding pure'), 'binding pure')
        self.assertEqual(
            _skip_reason([{'field': 'access', 'reason': 'écrit main'}]),
            'access : écrit main')
        # Une même raison sur N facettes ne se répète pas N fois.
        self.assertEqual(
            _skip_reason([{'field': 'a', 'reason': 'r'}, {'field': 'a', 'reason': 'r'}]),
            'a : r')
        self.assertEqual(_skip_reason([]), 'sans raison déclarée')


class AppCatalogConformiteTest(TestCase):
    """Contrat des 11 entrées d'`APP_CATALOG` — le registre qui peuple menu, accueil et /apps/.

    L'incident fondateur de `tests.py` (kwarg dupliqué, trois surfaces cassées sans détection)
    a produit un test de PLANCHER (`len >= 10`). Le plancher voit disparaître une app ; il ne voit
    pas une app déclarée de travers. C'est ce niveau-là qu'on ajoute.
    """

    CATEGORIES_DERIVABLES = ('understand', 'create', 'transform')

    def _chaque(self):
        from wama.common.app_registry import APP_CATALOG
        return sorted(APP_CATALOG.items())

    def test_le_registre_est_peuple(self):
        self.assertGreaterEqual(len(self._chaque()), 10)

    def test_champs_d_identite_declares(self):
        # Ces quatre-là sont lus par le menu et la tuile d'accueil : vide, la surface se rend
        # quand même, avec un trou à la place du libellé.
        for nom, spec in self._chaque():
            for champ in ('label', 'icon', 'url_name', 'description'):
                with self.subTest(app=nom, champ=champ):
                    self.assertTrue((spec.get(champ) or '').strip(), f"{champ} non déclaré")

    def test_categorie_connue_et_coherente_avec_les_types(self):
        """La catégorie déclarée PRIME, la dérivation sert de garde-fou (`derive_category`).

        Les deux divergeant, c'est soit la catégorie soit les types qui sont faux — dans les deux
        cas l'app se range ailleurs que là où ses entrées/sorties la placent.
        """
        from wama.common.app_registry import APP_CATEGORIES, derive_category
        for nom, spec in self._chaque():
            with self.subTest(app=nom):
                categorie = spec.get('category')
                self.assertTrue(categorie, "catégorie non déclarée")
                self.assertIn(categorie, APP_CATEGORIES, "catégorie inconnue d'APP_CATEGORIES")
                # Les trois catégories sont DÉRIVABLES des types. (`data`, `lab` et `platform`,
                # qui ne l'étaient pas, ont quitté `APP_CATEGORIES` le 2026-10-02 : c'étaient
                # des mondes — `WORLD_SECTIONS`.)
                if self._optional_input(nom):
                    continue        # ses types ne disent pas ce qu'elle exige : sa déclaration la range
                if categorie in self.CATEGORIES_DERIVABLES:
                    self.assertEqual(categorie, derive_category(spec),
                                     "la catégorie déclarée contredit les types déclarés")

    @staticmethod
    def _optional_input(app):
        """Toutes les entrées de ses process sont-elles FACULTATIVES (2026-12-28) ? Lu sur ses fonctions
        déclarées : la base de test n'a pas les modèles dont ses ports dérivent. Une app qui ENREGISTRE ses
        sources (`live_sources`) n'exige aucun fichier non plus."""
        from wama.common.app_registry import app_live_sources
        from wama.common.catalog import function_catalog
        if app_live_sources(app):
            return True
        function_catalog.load_all()
        inputs = [port for spec in function_catalog.FUNCTION_CATALOG.values() if spec.app == app
                  for port in spec.inputs]
        return bool(inputs) and all(port.optional for port in inputs)

    def test_what_takes_nothing_creates_and_what_says_nothing_does_not(self):
        from wama.common.app_registry import derive_category, takes_no_input
        self.assertEqual('create', derive_category({'input_types': (), 'output_types': ('3d',)}))
        self.assertEqual('transform', derive_category({'output_types': ('3d',)}), 'undeclared is not empty')
        self.assertEqual([True, False, False],
                         [takes_no_input(e) for e in ({'input_types': []}, {}, {'input_types': ('image',)})])

    def test_every_app_states_a_known_world(self):
        """Chaque app DÉCLARE son monde (`WAMA_APP_GENERATION_ROUTE §10.6` point 6.1, marche P1).

        Les jumelles de bac à sable sont écartées : une jumelle hérite du monde de sa source par
        clonage, mais une app née d'un manifeste AVANT cette marche n'a pas la clé au registre du
        bac à sable — elle la reçoit à sa prochaine création (`_identity_target`).
        """
        from wama.common.app_registry import APP_CATALOG, app_world
        from wama.common.manifests.envelope import WORLDS
        from wama.common.sandbox import non_sandbox_apps
        for name in non_sandbox_apps(APP_CATALOG):
            with self.subTest(app=name):
                self.assertIn(app_world(name), WORLDS, "monde non déclaré, ou hors vocabulaire")

    def test_the_manifest_world_is_the_declared_one_not_the_access_group(self):
        """Le monde du manifeste SUIT la déclaration et ne bouge plus avec la matrice d'accès.

        Il était déduit du groupe d'affichage des droits : transcriber, reader et describer
        sortaient `data`, le converter `transverse`. Déplacer une app de groupe ne doit plus rien
        changer à son monde — c'est la contre-épreuve de la déduction retirée.
        """
        from unittest.mock import patch
        from wama.accounts import permissions
        from wama.common.manifests.ingest import extract
        for name in ('transcriber', 'reader', 'describer', 'converter'):
            with self.subTest(app=name):
                self.assertEqual(extract('app', name)['world'], 'media')
        with patch.dict(permissions.APP_GROUP, {'imager': 'Utilitaires'}):
            self.assertEqual(extract('app', 'imager')['world'], 'media')

    def test_an_app_without_a_declared_world_gives_an_invalid_manifest(self):
        """Aucun repli : sans monde déclaré le manifeste est REFUSÉ, il ne devient pas
        `transverse` en silence."""
        from unittest.mock import patch
        from wama.common.app_registry import APP_CATALOG
        from wama.common.manifests.ingest import extract, validate
        entry = {k: v for k, v in APP_CATALOG['converter'].items() if k != 'world'}
        with patch.dict(APP_CATALOG, {'converter': entry}):
            manifest = extract('app', 'converter')
        self.assertIsNone(manifest['world'])
        self.assertTrue(any('world' in e for e in validate(manifest)),
                        "un manifeste sans monde doit être refusé à la validation")

    def test_a_generated_catalog_entry_carries_the_world_of_its_manifest(self):
        """Une app générée naît avec son monde : la facette d'identité le porte jusqu'à l'entrée
        de catalogue (write-back et création de zéro passent par `_identity_target`)."""
        from wama.common.manifests.builtin.app import (CATALOG_FIELD_ORDER, IDENTITY_FIELDS,
                                                       _identity_target, _render_entry_lines)
        self.assertIn('world', IDENTITY_FIELDS)
        self.assertIn('world', CATALOG_FIELD_ORDER)
        target = _identity_target({'key': 'demo', 'name': 'Demo', 'world': 'data', 'body': {}})
        self.assertEqual(target['world'], 'data')
        self.assertIn("        'world': 'data',", _render_entry_lines('demo', target))

    def test_types_d_entree_et_de_sortie_declares(self):
        # L'appariement entrée ↔ app (médiathèque, « envoyer vers ») se fait sur ces tuples :
        # vides, l'app devient injoignable par ce chemin sans que rien ne le dise. Une app à réglages
        # seuls (`entry_form`, 2026-12-26) DÉCLARE des entrées vides : elle n'annonce alors aucune
        # extension — un vide à côté d'une entrée annoncée reste un oubli.
        for nom, spec in self._chaque():
            with self.subTest(app=nom):
                self.assertIsNotNone(spec.get('input_types'), "input_types non déclarés")
                if not spec['input_types']:
                    self.assertFalse(spec.get('input_extensions'),
                                     "input_types vide, mais l'app annonce des fichiers")
                self.assertTrue(spec.get('output_types'), "output_types non déclarés")

    def test_lot_declare_des_DEUX_cotes(self):
        # `has_batch` ouvre l'UI de lot, `batch_type` dit au parseur quoi lire. L'un sans l'autre
        # donne un bouton qui ne sait pas lire, ou un parseur que rien n'appelle.
        for nom, spec in self._chaque():
            with self.subTest(app=nom):
                self.assertEqual(bool(spec.get('has_batch')), bool(spec.get('batch_type')),
                                 "has_batch et batch_type doivent être déclarés ensemble")

    def test_conventions_completes_et_typees(self):
        """Les conventions viennent TOUTES de `_conv()` — c'est ce qui rend la grille comparable.

        Une clé écrite à la main à côté ne serait mesurée par personne : le critère n'existerait
        que dans cette entrée, et le rapport de conformité l'ignorerait en silence.
        """
        from wama.common.app_registry import _conv
        defauts = _conv()
        attendues = set(defauts)

        # Les conventions NON booléennes se DÉRIVENT du défaut de `_conv()` ; elles ne sont
        # plus reconnues par leur nom écrit ici. `export_binding` l'était en dur — si bien que
        # `export_formats`, ajouté le 2026-08-23 (`af0bb92b`), n'a jamais été exempté et a mis
        # les 11 apps au rouge pendant deux jours pour une faute qui n'était PAS la leur.
        # Une liste tenue à la main dans un test reproduit ce défaut à la clé suivante.
        CONTRATS = {
            'export_binding': (lambda v: v in ('early', 'late'), "'early' ou 'late'"),
            'export_formats': (lambda v: isinstance(v, tuple) and all(isinstance(x, str) for x in v),
                               "tuple de chaînes"),
        }
        # ⚠ `d not in (True, False, None)` et non `isinstance(d, bool)` : le tuple VIDE `()`
        # doit sortir comme non booléen, et c'est bien le cas (`() == False` est faux).
        non_bool = {c for c, d in defauts.items() if d not in (True, False, None)}
        # ⚠ `assertFalse` et non `assertEqual(…, set())` : le diff d'ensembles d'assertEqual
        # s'affiche AVANT le message, et c'est le message qui dit quoi faire. Le nom de la
        # clé fautive doit être la première chose lue.
        sans_contrat = sorted(non_bool - set(CONTRATS))
        self.assertFalse(
            sans_contrat,
            f"convention(s) non booléenne(s) sans contrat dans ce test : {sans_contrat} — "
            f"déclarer ce qu'elles acceptent dans CONTRATS, sinon elles échoueront comme un "
            f"mauvais typage d'app alors que les apps n'y sont pour rien")
        contrat_perime = sorted(set(CONTRATS) - non_bool)
        self.assertFalse(
            contrat_perime,
            f"contrat déclaré pour une convention redevenue booléenne : {contrat_perime} — le retirer")

        for nom, spec in self._chaque():
            with self.subTest(app=nom):
                conventions = spec.get('conventions')
                self.assertTrue(conventions, "conventions non déclarées")
                self.assertEqual(set(conventions), attendues,
                                 "les conventions doivent être produites par _conv()")
                for critere, valeur in conventions.items():
                    if critere in CONTRATS:
                        accepte, libelle = CONTRATS[critere]
                        self.assertTrue(accepte(valeur),
                                        f"{critere}={valeur!r} — attendu {libelle}")
                    else:
                        self.assertIn(valeur, (True, False, None),
                                      f"{critere}={valeur!r} — attendu True/False/None (N/A)")

    def test_export_binding_et_formats_se_repondent(self):
        """`late` ⟺ des formats déclarés. Règle vraie 11 fois sur 11, que RIEN n'imposait.

        `_conv()` documente les deux clés séparément, alors qu'elles décrivent un seul
        mécanisme : la liaison TARDIVE veut dire « le format se choisit au téléchargement »,
        donc un split-button, donc des formats à lui donner. Les deux incohérences possibles
        sont muettes, chacune à sa manière :
          - `late` avec `()`      → un split-button sans rien à proposer ;
          - `early` avec des formats → des formats que le bouton n'offre pas (lien simple),
            déclarés pour personne.
        Mesuré le 2026-08-25 : les 3 apps `late` (describer, reader, transcriber) portent des
        formats, les 8 `early` portent `()`.
        """
        for nom, spec in self._chaque():
            conventions = spec.get('conventions') or {}
            if 'export_binding' not in conventions:
                continue
            with self.subTest(app=nom):
                tardif = conventions.get('export_binding') == 'late'
                formats = conventions.get('export_formats') or ()
                self.assertEqual(
                    tardif, bool(formats),
                    f"export_binding={conventions.get('export_binding')!r} mais "
                    f"export_formats={formats!r} — la liaison tardive exige des formats, "
                    f"la liaison précoce n'en propose aucun")

    def test_declared_surfaces_resolve(self):
        """Le trou que `PagesSmokeTests` ne bouche pas : il boucle sur les APPS, pas sur les liens.

        Le défaut d'origine — « le premier jet `face_analyzer:index` était silencieusement omis
        par le garde NoReverseMatch ». Un lien mort n'y lève pas : il s'efface du menu, et la
        surface qu'il désignait devient inatteignable sans un mot.
        """
        from wama.common.app_registry import surfaces
        declared = surfaces()
        self.assertTrue(declared, "aucune surface déclarée : la boucle passerait sur du vide")
        for lien in declared:
            with self.subTest(surface=lien['app']):
                self.assertTrue(lien.get('label'), "surface sans libellé")
                try:
                    reverse(lien['url_name'])
                except (NoReverseMatch, KeyError):
                    self.fail(f"url_name={lien.get('url_name')!r} ne se résout pas")


class DeclaredWorldsTest(TestCase):
    """Le monde des apps HORS catalogue — poussé depuis leur `ready()` (route §10.6 point 6.1).

    Ces surfaces étaient écrites dans le substrat (`extra_links` d'`APP_CATEGORIES`), qui citait
    donc les apps Lab par leur nom ; le journal, lui, recevait le monde par un second chemin.
    """

    EXPECTED = {'cam_analyzer': 'lab', 'face_analyzer': 'lab', 'studio': 'transverse',
                'media_library': 'transverse', 'model_manager': 'transverse'}

    def test_each_surface_states_its_world_and_sits_in_its_section(self):
        from wama.common.app_registry import app_world, surface_for, surfaces
        for app, world in self.EXPECTED.items():
            with self.subTest(app=app):
                self.assertEqual(app_world(app), world)
                surface = surface_for(app)
                # La clé du droit est l'identifiant d'app — sauf une page qui relève d'un outil
                # plus large, et qui le DÉCLARE : le model manager est une page des Registres
                # depuis le 2026-10-13.
                expected_gate = 'registries' if app == 'model_manager' else app
                self.assertEqual(surface['gate'], expected_gate)
                self.assertIn(app, [s['app'] for s in surfaces(world)])
        self.assertEqual(app_world('wama_data'), 'data')

    def test_the_sections_keep_their_declared_order(self):
        # L'ordre est DÉCLARÉ (`order`) : celui des `ready()` suit INSTALLED_APPS et bougerait
        # avec lui.
        from wama.common.app_registry import surfaces
        self.assertEqual([s['app'] for s in surfaces('lab')], ['face_analyzer', 'cam_analyzer'])
        self.assertEqual([s['app'] for s in surfaces('transverse')],
                         ['studio', 'media_library', 'model_manager', 'registries'])
        self.assertEqual(surfaces('media'), [],
                         "le monde Médias ne porte aucune surface hors catalogue")

    def test_groups_go_by_world_then_by_category_inside_a_world(self):
        """UNE lecture pour le menu, l'accueil et `/apps/` (`get_app_groups`) : les mondes dans
        leur ordre, et dans le monde Médias les trois catégories. Une catégorie n'est plus un
        monde : `data`, `lab` et `platform` ont quitté `APP_CATEGORIES`."""
        from wama.common.app_registry import (APP_CATEGORIES, WORLD_SECTIONS, get_app_groups)
        from wama.common.manifests.envelope import WORLDS
        self.assertEqual(set(APP_CATEGORIES), {'understand', 'create', 'transform'})
        self.assertEqual(set(WORLD_SECTIONS), set(WORLDS),
                         "une section par monde du vocabulaire, ni plus ni moins")
        groups = get_app_groups()
        self.assertEqual([(g['id'], g['world']) for g in groups],
                         [('understand', 'media'), ('create', 'media'), ('transform', 'media'),
                          ('lab', 'lab'), ('transverse', 'transverse')])
        from unittest import mock
        from wama.common.app_registry import APP_CATALOG
        with mock.patch.dict(APP_CATALOG, {'probe': {'label': 'Probe', 'category': 'create', 'world': 'transverse'}}):
            beside = get_app_groups()
        self.assertEqual([g['id'] for g in groups], [g['id'] for g in beside], 'one heading for a world, not two')
        self.assertIn('probe', [name for name, _spec in beside[-1]['apps']])
        self.assertIn('studio', [s['app'] for s in beside[-1]['links']])
        by_id = {g['id']: g for g in groups}
        self.assertIn('transcriber', [name for name, _spec in by_id['understand']['apps']])
        self.assertEqual(by_id['understand']['links'], [])
        self.assertEqual(by_id['lab']['meta']['label'], 'WAMA Lab')
        self.assertEqual([s['app'] for s in by_id['lab']['links']],
                         ['face_analyzer', 'cam_analyzer'])

    def test_the_menu_the_catalog_page_and_the_home_page_render_the_declared_surfaces(self):
        """`/apps/`, le menu (processeur de contexte) ET l'accueil lisent la déclaration : les
        surfaces y sont, avec leur route — le menu et l'accueil sans la gestion des modèles
        (`nav_hide`). L'accueil n'a plus de bloc Studio ni Lab écrit en dur."""
        from django.contrib.auth import get_user_model
        from django.utils.html import escape
        from wama.common.app_registry import surfaces
        user = get_user_model().objects.create_superuser('worlds_admin', 'w@test.local', 'x')
        self.client.force_login(user)
        response = self.client.get(reverse('common:apps_catalog'))
        self.assertEqual(response.status_code, 200)
        for surface in surfaces():
            with self.subTest(page='apps', surface=surface['app']):
                self.assertContains(response, surface['label'])
                self.assertContains(response, reverse(surface['url_name']))
        # Ce que chaque app prend est sa DÉCLARATION, rangée par nature — tout, et rien d'autre
        # (2026-12-16 : le gabarit filtrait par des listes à lui, `.avif`, `.aiff`, `.html` tombaient).
        from wama.common.app_registry import declared_extensions
        shown = 0
        for item in response.context['apps_list']:
            with self.subTest(page='apps', extensions=item['name']):
                listed = [e for group in item['extensions'] for e in group['extensions']]
                self.assertEqual(sorted(declared_extensions(item['name'])), sorted(listed))
                shown += len(listed)
        self.assertGreater(shown, 0)
        self.assertContains(response, '<span class="wama-cat-chip">avif</span>')
        menu = {link['gate'] for group in response.context['nav_apps_grouped']
                for link in group.get('links', ())}
        self.assertEqual(menu, {'face_analyzer', 'cam_analyzer', 'studio', 'media_library'})

        home = self.client.get('/')
        self.assertEqual(home.status_code, 200)
        for surface in surfaces():
            if surface.get('nav_hide'):
                continue
            with self.subTest(page='home', surface=surface['app']):
                self.assertTrue(surface['description'], "surface sans description : card vide")
                self.assertContains(home, escape(surface['description']))
        template = (Path(settings.BASE_DIR) / 'wama' / 'templates' / 'home.html').read_text(
            encoding='utf-8')
        self.assertNotIn('wama_lab:', template, "une app Lab écrite en dur dans l'accueil")
        self.assertNotIn("'studio:index'", template, "le Studio écrit en dur dans l'accueil")

    def test_an_unknown_world_or_a_contradiction_is_refused(self):
        from wama.common.app_registry import register_app_world
        with self.assertRaises(ValueError):
            register_app_world('demo_app', 'studio')       # pas un monde du vocabulaire
        with self.assertRaises(ValueError):
            register_app_world('transcriber', 'data')      # le catalogue dit `media`

    def test_the_substrate_no_longer_names_the_lab_apps(self):
        source = (Path(__file__).resolve().parents[2] / 'common' / 'app_registry.py').read_text(
            encoding='utf-8')
        self.assertNotIn("'wama_lab:", source,
                         "une route du Lab écrite dans le substrat : la surface se déclare "
                         "depuis le `ready()` de l'app")

    def test_a_log_source_takes_the_world_stated_by_its_app(self):
        from wama.common.services.journal import enregistrer_source, sources
        found = {s.app: s for s in sources()}
        self.assertEqual(found['studio'].monde, 'transverse')
        self.assertEqual(found['studio'].libelle_monde, 'Transversal')
        self.assertEqual(found['transcriber'].monde, 'media')
        from wama.studio.models import StudioRun
        with self.assertRaises(ValueError):
            enregistrer_source('undeclared_app', StudioRun)

    def test_a_function_takes_the_world_of_the_app_that_carries_it(self):
        from wama.common.catalog import function_catalog as fc
        from wama.common.manifests.envelope import WORLDS
        from wama.common.manifests.ingest import extract
        fc.load_all()
        worlds = {key: extract('function', key)['world'] for key in fc.FUNCTION_CATALOG}
        self.assertTrue(worlds, "catalogue de fonctions vide : rien n'est mesuré")
        for key, world in worlds.items():
            with self.subTest(function=key):
                self.assertIn(world, WORLDS)
        lab = {k for k, s in fc.FUNCTION_CATALOG.items() if s.app == 'cam_analyzer'}
        self.assertTrue(lab, "aucune fonction liée au cam_analyzer : rien n'est mesuré")
        self.assertEqual({worlds[k] for k in lab}, {'lab'})
        self.assertIn('data', set(worlds.values()))


class AppIdentityTest(TestCase):
    """`app_registry.app_identity` — ONE reader for what names an app (label, colour, icon,
    page, description, world), whatever way the app declares itself (2026-10-16, Fabien: app
    facts do not live in the calendar). It lived in `services/calendar.py`, borrowed by the rights
    matrix, the journal and the install history, while five other readers redid it their own way —
    « Mon RAG » showed the KEY of every app, reading a `name` no catalogue entry carries."""

    def _all_declared(self):
        from wama.common.app_registry import APP_CATALOG, pageless_tools, surfaces
        return (list(APP_CATALOG) + [s['app'] for s in surfaces()]
                + [t['app'] for t in pageless_tools()])

    def test_a_catalog_app_reads_its_catalog_entry(self):
        from wama.common.app_registry import APP_CATALOG, app_identity
        entry, identity = APP_CATALOG['transcriber'], app_identity('transcriber')
        self.assertTrue(identity['declared'])
        for key in ('label', 'color', 'icon', 'url_name', 'description'):
            with self.subTest(key=key):
                self.assertEqual(entry[key], identity[key])
        self.assertEqual('media', identity['world'])

    def test_a_lab_app_reads_its_own_declaration(self):
        from wama.common.app_registry import app_identity, surface_for
        surface, identity = surface_for('face_analyzer'), app_identity('face_analyzer')
        self.assertTrue(identity['declared'])
        self.assertEqual(('Face Analyzer', 'lab'), (identity['label'], identity['world']))
        self.assertEqual(surface['url_name'], identity['url_name'])
        self.assertEqual(surface['description'], identity['description'])
        self.assertEqual(surface['color'], identity['color'])
        self.assertEqual(f"fas {surface['icon']}", identity['icon'],
                         'the short form a surface declares is completed, like the catalogue form')

    def test_a_pageless_tool_has_an_identity_without_a_page(self):
        from wama.common.app_registry import app_identity, pageless_tool_for, world_color
        identity = app_identity('assistant')
        self.assertTrue(identity['declared'])
        self.assertEqual(pageless_tool_for('assistant')['label'], identity['label'])
        self.assertEqual('', identity['url_name'])
        self.assertEqual('transverse', identity['world'])
        self.assertEqual(world_color('transverse'), identity['color'],
                         'a tool that declares no colour takes the colour of its world')

    def test_a_domain_surface_is_its_app_named_by_its_domain(self):
        """A domain with routes of its own has a surface (`app_modes.domain_surface`): its
        identity is the app carrying it, named by the domain — never an undeclared key (2026-11-17)."""
        from wama.common.app_registry import app_identity
        from wama.common.utils.app_modes import APP_MODES, domain_surface
        seen = 0
        for app, decl in sorted(APP_MODES.items()):
            for domain in decl.get('domains', []):
                if not domain.get('route_prefix'):
                    continue
                identity, owner = app_identity(domain_surface(app, domain['id'])), app_identity(app)
                with self.subTest(app=app, domain=domain['id']):
                    self.assertTrue(identity['declared'])
                    self.assertEqual((owner['color'], owner['world'], owner['url_name']),
                                     (identity['color'], identity['world'], identity['url_name']))
                    self.assertIn(domain['label'], identity['label'])
                    self.assertIn(owner['label'], identity['label'])
                seen += 1
        self.assertGreater(seen, 0)

    def test_an_unknown_key_gets_a_readable_label_and_the_shared_world_colour(self):
        from wama.common.app_registry import app_identity, world_color
        identity = app_identity('app_without_entry')
        self.assertFalse(identity['declared'])
        self.assertEqual('App without entry', identity['label'])
        self.assertEqual(world_color('transverse'), identity['color'])
        self.assertEqual(('', '', ''), (identity['icon'], identity['url_name'], identity['world']))

    def test_every_declared_app_is_named_drawn_and_reachable(self):
        from wama.common.app_registry import app_identity
        apps = self._all_declared()
        self.assertGreater(len(apps), 15, 'nothing measured')
        for app in apps:
            identity = app_identity(app)
            with self.subTest(app=app):
                self.assertTrue(identity['label'])
                self.assertTrue(identity['color'])
                self.assertRegex(identity['icon'], r'^fa[a-z]* fa-', 'icon not in its full form')
                if identity['url_name']:
                    reverse(identity['url_name'])

    def test_the_readers_of_an_app_name_agree_with_the_identity(self):
        """The rights scene, the calendar legend and the send-to menu name an app the same way."""
        from wama.accounts.permissions import access_cases
        from wama.common.app_registry import app_identity
        for column in access_cases()['apps']:
            with self.subTest(scene=column['id']):
                self.assertEqual(app_identity(column['id'])['label'], column['label'])
        from wama.common.services.send_to import _destination
        destination = _destination('cam_analyzer', {})
        self.assertEqual(('Cam Analyzer', app_identity('cam_analyzer')['icon']),
                         (destination['libelle'], destination['icone']))

    def test_the_rights_matrix_names_an_app_by_its_identity(self):
        """The admin matrix showed the KEY of each app (`face_analyzer`), 2026-10-20."""
        from django.contrib.auth import get_user_model
        from wama.accounts.models import AppAccessPolicy
        from wama.common.app_registry import app_identity
        AppAccessPolicy.objects.get_or_create(app_id='face_analyzer')
        admin = get_user_model().objects.create_superuser('matrix_label_admin', password='x')
        self.client.force_login(admin)
        html = self.client.get(reverse('accounts:app-access-matrix')).content.decode()
        label = app_identity('face_analyzer')['label']
        self.assertNotEqual('face_analyzer', label)
        self.assertIn(f'{label} <code class="small text-muted fw-normal">face_analyzer</code>', html)

    def test_my_rag_names_an_item_by_its_app_and_links_to_it(self):
        """« Mon RAG » read `spec.get('name')`: no catalogue entry has one, so the page showed
        `transcriber · #7`. Counter-check: a Lab item is named too, a file keeps its path."""
        from django.contrib.auth import get_user_model
        from wama.common.models import RagChunk
        from wama.common.services.journal import app_queue_url
        user = get_user_model().objects.create_user('identity_rag', password='x')
        for ordinal, source in enumerate(('transcriber:7', 'cam_analyzer:3')):
            RagChunk.objects.create(content='texte', content_hash=f'id{ordinal}',
                                    source_kind=source.split(':')[0], source_id=source,
                                    source_ref=source, ordinal=ordinal, user=user)
        RagChunk.objects.create(content='fiche', content_hash='idf', source_kind='file',
                                source_id='file:users/x/fiche.docx',
                                source_ref='users/x/fiche.docx', ordinal=9, user=user)
        self.client.force_login(user)
        page = self.client.get(reverse('common:rag')).content.decode()
        self.assertIn('Transcriber · #7', page)
        self.assertIn('Cam Analyzer · #3', page)
        self.assertNotIn('transcriber · #7', page)
        self.assertIn('users/x/fiche.docx', page)
        self.assertIn(app_queue_url('cam_analyzer'), page)

    def test_the_activity_log_filters_name_their_apps(self):
        """The journal filters showed the KEY (`cam_analyzer`) while the calendar legend, read
        from the same count, showed the name."""
        import re
        from django.contrib.auth import get_user_model
        from wama_lab.cam_analyzer.models import AnalysisSession
        user = get_user_model().objects.create_user('identity_journal', password='x')
        AnalysisSession.objects.create(user=user)
        self.client.force_login(user)
        page = self.client.get(reverse('common:journal')).content.decode()
        # A filter of the common bar since 2026-12-30, with its count.
        self.assertRegex(page, r'<option value="cam_analyzer"[^>]*>Cam Analyzer \(1\)</option>')

    def test_the_about_tab_opens_the_page_the_identity_names(self):
        from django.contrib.auth import get_user_model
        from wama.common.app_registry import app_identity
        self.client.force_login(get_user_model().objects.create_superuser('identity_tab', 'i@t.l', 'x'))
        response = self.client.get(reverse('composer:about'))
        self.assertRedirects(response, reverse(app_identity('composer')['url_name']) + '#about-pane',
                             fetch_redirect_response=False)

    def test_the_assistant_tool_sentence_names_the_app_and_says_what_it_does(self):
        from wama import tool_api
        from wama.common.app_registry import app_identity
        identity = app_identity('transcriber')
        sentence = tool_api._tool_sentence('start_transcriber', lambda: None)
        self.assertIn(identity['label'], sentence)
        add = tool_api._tool_sentence('add_to_transcriber', lambda: None)
        self.assertIn(identity['description'].rstrip('.'), add)

    def test_no_module_reads_the_declarations_outside_the_registry(self):
        """The guard against a seventh reader: outside `app_registry.py`, nothing reads an app's
        declaration directly — it asks `app_identity` (or `app_world` for the world alone)."""
        import re
        pattern = re.compile(r'\b(surface_for|declared_identity|pageless_tool_for)\(')
        root = Path(settings.BASE_DIR)
        offenders = []
        for base in ('wama', 'wama_lab', 'wama_data'):
            for path in (root / base).rglob('*.py'):
                rel = path.relative_to(root).as_posix()
                if (rel == 'wama/common/app_registry.py' or '/tests' in rel
                        or path.name.startswith('tests') or '/migrations/' in rel):
                    continue
                text = path.read_text(encoding='utf-8', errors='replace')
                offenders += [f'{rel}: {m.group(1)}' for m in pattern.finditer(text)]
        self.assertEqual([], offenders)


class CardEntreeConformiteTest(TestCase):
    """Le `file_accept` des cards d'entrée ⟷ `input_extensions` du catalogue — les deux sens.

    Défaut fondateur (mesuré 2026-08-30, ROUTE §S2bis.6 (a)) : le littéral du converter
    s'arrêtait à `.tex,.latex` — 14 extensions de retard sur sa déclaration, dont les 10
    archives que `format_router` convertit réellement. Le sélecteur de fichier GRISAIT des
    fichiers que l'app sait traiter, et rien ne pouvait le voir : aucun test, aucun critère
    de grille ne confrontait ces littéraux au catalogue. Le converter est depuis DÉRIVÉ
    (`current_app_spec.input_extensions` — context processor) ; ce contrôle tient les
    littéraux restants, dans les deux sens :
      - la card OFFRE ce que l'app ne déclare pas → promesse fausse (le serveur refusera) ;
      - la card GRISE ce que l'app déclare → capacité invisible (le défaut du converter).

    ⚠ Un slot peut légitimement RESTREINDRE (c'était le cas de la card v3 de l'avatarizer,
    voix seule, jusqu'à son passage en v4). Ces écarts sont ASSUMÉS dans `_ecarts_assumes()` — un compte à faire DÉCROÎTRE, jamais
    à relever machinalement ; la vraie case déclarative du slot est le chantier
    ROUTE §S2bis.6 (b) (déclaration d'entrées PAR SLOT), pas un littéral de plus.
    """

    # `file_accept='littéral'` OU `file_accept=expression` (dérivé — groupe 1 absent).
    _RE_ACCEPT = re.compile(r"file_accept=(?:'([^']*)'|(\S+))")

    @staticmethod
    def _familles():
        """Jeton MIME générique → extensions de la catégorie (la sémantique voulue de `accept`)."""
        from wama.common.app_registry import (AUDIO_EXTENSIONS, IMAGE_EXTENSIONS,
                                              VIDEO_EXTENSIONS)
        return {'image/*': set(IMAGE_EXTENSIONS), 'video/*': set(VIDEO_EXTENSIONS),
                'audio/*': set(AUDIO_EXTENSIONS)}

    @staticmethod
    def _ecarts_assumes():
        """{app: extensions déclarées mais volontairement absentes de la card} — à faire décroître.

        L'égalité est STRICTE dans les deux sens : une app qui s'aligne doit retirer son
        entrée ici, sinon le contrôle échoue — c'est ce qui empêche la liste de monter seule
        (leçon `CIBLES_ASSUMEES`, 2026-08-27).
        """
        return {
            # (L'entrée `avatarizer` — slot voix restreint, avatar par la galerie — est RETIRÉE
            # le 2026-09-29 : elle décrivait sa card v3. En v4 depuis `548ed778`, ses deux ports
            # offrent ce qu'il déclare, et le relevé, qui ignorait les cards v4, ne la confrontait
            # plus à rien.)
            # (L'entrée `imager` — la card v3 n'offrait que « fichier de prompts .txt/.csv » — est
            # RETIRÉE le 2026-09-30 : en v4, l'`accept` de chaque port dérive de la déclaration et
            # l'onglet Lot offre TOUS les formats de lot ; l'écart n'existe plus.)
        }

    @classmethod
    def _cards(cls):
        """{app: [(gabarit relatif, littéral ou None), …]} — None = `file_accept` DÉRIVÉ."""
        from wama.common.app_registry import APP_CATALOG
        base = _base()
        out = {}
        for app, spec in sorted(APP_CATALOG.items()):
            if spec.get('generated_from'):
                continue  # jumelle de bac à sable : gabarits générés, comparés à leur source
            releves = []
            for racine in ('wama', 'wama_lab'):
                dossier = base / racine / app / 'templates'
                if not dossier.is_dir():
                    continue
                for gabarit in sorted(dossier.rglob('*.html')):
                    for ligne in gabarit.read_text(encoding='utf-8').splitlines():
                        # Card v4 : `accept` DÉRIVÉ par port de la déclaration (`port_accept`,
                        # 2026-09-29), tenu par `PortAcceptKeepsEveryNatureTest` — relevée comme
                        # un littéral dérivé (None), sinon ce relevé fond à chaque portage v4.
                        if "include 'common/_new_item_card_v4.html'" in ligne:
                            releves.append((str(gabarit.relative_to(base)), None))
                            continue
                        if '_new_item_card.html' not in ligne:
                            continue
                        m = cls._RE_ACCEPT.search(ligne)
                        if m:
                            releves.append((str(gabarit.relative_to(base)), m.group(1)))
            if releves:
                out[app] = releves
        return out

    def test_le_releve_trouve_les_cards(self):
        # Anti « vert sur du vide » : si le parseur ne trouve plus les includes (paramètre
        # renommé, include éclaté multi-lignes), les deux contrôles suivants mentiraient.
        cards = self._cards()
        self.assertGreaterEqual(len(cards), 8, f"relevé quasi vide ({sorted(cards)})")
        self.assertGreaterEqual(sum(len(v) for v in cards.values()), 10)

    def test_la_card_n_offre_rien_que_l_app_ne_declare(self):
        from wama.common.app_registry import APP_CATALOG
        familles = self._familles()
        for app, releves in self._cards().items():
            declarees = {e.lower() for e in APP_CATALOG[app].get('input_extensions', ())}
            for gabarit, litteral in releves:
                if litteral is None:
                    continue  # dérivé du catalogue : fidèle par construction
                for jeton in filter(None, (t.strip() for t in litteral.split(','))):
                    with self.subTest(app=app, jeton=jeton):
                        if jeton == '*/*':
                            continue
                        if jeton in familles:
                            self.assertTrue(
                                declarees & familles[jeton],
                                f"{gabarit} offre {jeton} mais aucune extension de cette "
                                f"catégorie n'est déclarée dans input_extensions")
                        else:
                            self.assertIn(
                                jeton.lower(), declarees,
                                f"{gabarit} offre une extension absente d'input_extensions")

    def test_aucune_card_d_entree_ne_demarre_DEPLIEE(self):
        """Une card d'entrée repliable démarre REPLIÉE — l'imager était le seul écart.

        Mesuré au navigateur le 2026-09-08 sur les 10 apps (constat Fabien : « la card
        d'entrée de l'Imager est dépliée par défaut alors que toutes les autres se comportent
        correctement ») : 9 repliées, imager déplié sur ses DEUX cards. Cause = `deployed=True`
        déclaré dans son gabarit au portage `b02ca266`, sans une ligne de justification.

        Le mécanisme n'a AUCUNE mémoire d'état (`wama-new-item-card.js` ne persiste rien) :
        l'état initial vient du seul gabarit, donc un test statique suffit et ne peut pas
        mentir. Le prompt reste visible replié (rendu HORS du bloc repliable) : replier ne
        cache jamais l'action principale.

        ⚠ Si une app doit un jour démarrer dépliée, ce test est le lieu où l'écart se
        DÉCLARE — pas un paramètre qu'on repose en silence dans un gabarit.
        """
        base = _base()
        deployees = []
        for racine in ('wama', 'wama_lab'):
            for gabarit in sorted((base / racine).glob('*/templates/*/*.html')):
                if '_01/' in gabarit.as_posix():
                    continue                    # jumelle : gabarits générés, jugés sur leur source
                for n, ligne in enumerate(gabarit.read_text(encoding='utf-8').splitlines(), 1):
                    if '_new_item_card' in ligne and re.search(r'\bdeployed=True\b', ligne):
                        deployees.append(f'{gabarit.relative_to(base).as_posix()}:{n}')
        self.assertEqual(deployees, [],
                         f"card(s) d'entrée démarrant dépliées : {deployees} — le parc "
                         f"démarre replié ; retirer `deployed=True` ou déclarer l'écart ici")

    def test_deux_cards_sur_une_page_portent_deux_ids_DISTINCTS(self):
        """Deux cards d'entrée dans un même gabarit doivent déclarer des `card_id` différents.

        Défaut MESURÉ le 2026-09-08 : l'enhancer rendait ses deux cards (média et audio) sans
        `card_id`, donc toutes deux avec le défaut `newItemCard` — et `newItemCardBody` en
        double. `wama-new-item-card.js` résout par `getElementById(card.id + 'Body')`, qui
        rend TOUJOURS le premier : cliquer l'en-tête de la card AUDIO dépliait la card MÉDIA,
        pendant que l'audio recevait le chevron « dépliée » sans s'ouvrir. Zéro erreur JS —
        le défaut était entièrement silencieux, et aucun contrôle ne le voyait.

        L'imager portait déjà la bonne forme (`imgNewCard` / `vidNewCard`) : ce test fige la
        règle plutôt que de la laisser dépendre de l'attention de qui écrit le gabarit.
        """
        base = _base()
        fautifs = []
        for racine in ('wama', 'wama_lab'):
            for gabarit in sorted((base / racine).glob('*/templates/*/*.html')):
                if '_01/' in gabarit.as_posix():
                    continue
                ids = []
                for ligne in gabarit.read_text(encoding='utf-8').splitlines():
                    if '_new_item_card' not in ligne or '{% include' not in ligne:
                        continue
                    m = re.search(r"card_id='([^']*)'", ligne)
                    ids.append(m.group(1) if m else 'newItemCard')   # défaut du partial
                if len(ids) > 1 and len(set(ids)) != len(ids):
                    fautifs.append(f'{gabarit.relative_to(base).as_posix()} → {ids}')
        self.assertEqual(fautifs, [],
                         f"cards d'entrée à id DUPLIQUÉ sur la même page : {fautifs} — "
                         f"déclarer un `card_id` par card (getElementById rend le premier)")

    def test_aucun_wrapper_de_file_en_overflow_x_hidden(self):
        """Garde anti-récidive (2026-08-30, constat Fabien sur converter_01, JUMEAU sur 7 apps).

        `overflow-x:hidden` force `overflow-y` en `auto` (spec CSS) : le wrapper devient un
        conteneur de défilement dont la hauteur suit le contenu, et les menus déroulants de la
        barre commune (densités Tt) se rognent au bas d'une file COURTE — symptôme
        intermittent, donc quasi indétectable à l'œil. `overflow-x:clip` rogne pareil SANS
        conteneur de défilement. Le motif reviendra par copier-coller : ce test le refuse.
        """
        base = _base()
        coupables = []
        for racine in ('wama', 'wama_lab'):
            for gabarit in sorted((base / racine).glob('*/templates/*/index.html')):
                texte = gabarit.read_text(encoding='utf-8')
                if 'overflow-x:hidden' in texte or 'overflow-x: hidden' in texte:
                    coupables.append(str(gabarit.relative_to(base)))
        self.assertEqual(coupables, [],
                         f'wrappers en overflow-x:hidden (menus rognés sur file courte) : '
                         f'{coupables} — utiliser overflow-x:clip')

    def test_la_card_ne_grise_rien_que_l_app_declare(self):
        from wama.common.app_registry import APP_CATALOG
        familles = self._familles()
        assumes = self._ecarts_assumes()
        for app, releves in self._cards().items():
            declarees = {e.lower() for e in APP_CATALOG[app].get('input_extensions', ())}
            offertes = set()
            for _gabarit, litteral in releves:
                if litteral is None:
                    offertes |= declarees  # dérivé du catalogue : couvre tout par construction
                    continue
                for jeton in filter(None, (t.strip() for t in litteral.split(','))):
                    if jeton == '*/*':
                        offertes |= declarees
                    else:
                        offertes |= familles.get(jeton, {jeton.lower()})
            with self.subTest(app=app):
                self.assertEqual(
                    declarees - offertes, assumes.get(app, set()),
                    "extensions déclarées mais grisées par la card (le défaut du converter) — "
                    "ou écart assumé PÉRIMÉ : si l'app s'est alignée, retirer son entrée "
                    "de _ecarts_assumes()")


class FunctionCatalogConformiteTest(TestCase):
    """Le 4ᵉ registre déclaratif — `FUNCTION_CATALOG` — n'avait **aucun test** (mesuré le
    2026-09-04, 55 entrées). Même angle mort que les trois autres avant ce fichier.

    Ce qui l'a révélé : une fonction livrée ce jour-là déclarait un port d'entrée typé,
    donc s'annonçait chaînable, alors que son `fn` prenait des tuples et rendait un `dict`.
    `can_connect` disait oui ; `view.apply()`, qui appelle `spec.fn(entrée_typée, **params)`
    et range un `TypedFrame`, aurait cassé à l'exécution. **Rien ne le voyait** — ni
    `manage.py check`, ni la suite, ni le catalogue lui-même.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from wama.common.catalog.function_catalog import load_all, FUNCTION_CATALOG, Binding
        load_all()
        cls.catalogue = FUNCTION_CATALOG
        cls.Binding = Binding

    #: Fonctions pures dont le `fn` n'annonce pas le contrat `TypedFrame → TypedFrame`.
    #: Dette ANTÉRIEURE au contrôle, nommée pour que le budget ne puisse que DESCENDRE :
    #: une 4ᵉ entrée fait tomber le test. Ne jamais ajouter une clé ici pour faire passer
    #: du code neuf — c'est exactement le geste que ce contrôle existe pour empêcher.
    CONTRAT_ASSUME = {'depth_contact_distance', 'depth_ground_plane', 'trajectory_offset'}

    def test_le_registre_est_peuple(self):
        """Le piège du vert sur du vide (cf. en-tête) : sans ça, tout ce qui suit ment."""
        self.assertGreaterEqual(len(self.catalogue), 40)

    def test_TOUT_port_porte_une_description(self):
        """Un port sans description n'est pas apparaissable — ni par un humain qui câble le
        canvas, ni par un LLM qui doit rapprocher une colonne de données d'une entrée.

        ⚠ Mesuré le 2026-09-09 : **66 ports sur 143** étaient muets (46 %), sans qu'aucune
        autre déclaration ne manque — c'était le SEUL déficit systématique du catalogue.
        Soldé le même jour. Ce test empêche la dette de revenir port par port, ce qui est
        exactement la façon dont elle s'était installée.

        Le seuil est ZÉRO et non un budget dégressif : contrairement au contrat `fn`
        ci-dessous, écrire une description ne demande aucun portage — il n'y a donc pas de
        dette légitime à tolérer.
        """
        muets = [f'{cle}.{p.key}[{cote}]'
                 for cle, spec in self.catalogue.items()
                 for cote, ports in (('in', spec.inputs), ('out', spec.outputs))
                 for p in ports if not (p.description or '').strip()]
        self.assertEqual(muets, [], f"{len(muets)} port(s) sans description : {muets[:5]}")

    def test_la_cle_du_dict_et_la_cle_declaree_coincident(self):
        for cle, spec in self.catalogue.items():
            with self.subTest(fonction=cle):
                self.assertEqual(cle, spec.key)

    def test_tout_port_porte_un_type_DE_LA_TAXONOMIE(self):
        """Étendre la taxonomie AVANT d'inventer un type (checklist §7bis).

        ⚠ TROIS vocabulaires, pas un (corrigé le 2026-09-16) : un port nomme une DONNÉE
        (`DataType`), une NATURE média (`MEDIA_CATEGORIES`) ou une SAISIE (`ROLE_TOKENS`) —
        c'est le couple (nature, rôle) du recadrage du 2026-08-30. Ce test n'admettait que le
        premier et rendait donc ROUGE le premier port média du catalogue, `studio.image_to_3d`
        (entrée `image`, écrite telle quelle le 13/09), alors que sa spec DIT qu'elle attend
        une catégorie média. Le vocabulaire est déclaré une fois, chez les natures
        (`app_registry.known_port_types`) — le lire ici évite une 7ᵉ copie qui dériverait.
        ⚠ Il ne FUSIONNE pas les deux taxonomies : leur axe commun reste un geste à part
        (`WAMA_APP_GENERATION_ROUTE §S2bis.6bis`, item B).
        """
        from wama.common.app_registry import known_port_types
        connus = known_port_types()
        self.assertIn('table', connus, "relevé des types vide → le contrôle serait muet")
        self.assertIn('image', connus, "les natures média ne sont plus admises aux ports")
        self.assertIn('prompt', connus, "un port de SAISIE serait refusé alors que le canvas "
                                        "en pose déjà (`studio_node_ports`)")
        for cle, spec in self.catalogue.items():
            for sens, ports in (('entrée', spec.inputs), ('sortie', spec.outputs)):
                for p in ports:
                    valeur = getattr(p.data_type, 'value', p.data_type)
                    with self.subTest(fonction=cle, sens=sens, port=p.key):
                        self.assertIn(valeur, connus)

    def test_an_app_process_names_a_card_entry_with_a_token_of_the_input_vocabulary(self):
        """One vocabulary for the entries of a card (2026-11-25, decision of Fabien : « faire
        coïncider le vocabulaire ») : a port of an APP process that no process of its app produces
        receives an entry of the card — when it carries a media file or a typed text, it is named by
        a token of `app_modes.INPUT_TYPES`, the names the cards, the models and the common inputs
        table use. The pipeline engine recognises a card entry by that name
        (`process_pipeline.starved`). Ports that carry a DATA type (cam_analyzer, the Data world)
        name their type instead (rule of 2026-09-17) and are not judged here."""
        from wama.common.app_registry import APP_CATALOG
        from wama.common.catalog.function_catalog import spec_app
        from wama.common.utils.app_modes import INPUT_TYPES
        # A port named after a ROLE (`work_*`, `reference_*`, `prompt`) is a card entry ; an internal
        # link (`native`, `animated`…) names what flows between two steps and is not judged.
        role_named = ('work_', 'reference_', 'prompt')
        # An entry not settled yet goes here, and the list only lowers ; a gap that is no longer one
        # is itself a failure (`work_text` entered the vocabulary on 2026-11-26).
        declared_gaps = set()
        self.assertEqual(set(), {g for g in declared_gaps if g.rsplit('.', 1)[1] in INPUT_TYPES},
                         'a declared gap is now a token of the vocabulary : remove it from the list')
        judged, wrong = 0, []
        for key, spec in self.catalogue.items():
            app = spec_app(spec)
            # Twins are not versioned : they align at their regeneration.
            if spec.binding != self.Binding.APP or (APP_CATALOG.get(app) or {}).get('generated_from'):
                continue
            for port in spec.inputs:
                if not port.key.startswith(role_named):
                    continue
                judged += 1
                if port.key not in INPUT_TYPES and f'{key}.{port.key}' not in declared_gaps:
                    wrong.append(f'{key}.{port.key}')
        self.assertGreater(judged, 20, 'the entries of the app processes are read')
        self.assertEqual([], wrong, 'name the entry with a token of INPUT_TYPES (declare the token '
                                    'there if the role × nature is new)')

    def test_une_fonction_APP_declare_son_implementation_et_son_app(self):
        """`binding='app'` n'a pas de `fn` : `impl` est le SEUL moyen de la retrouver."""
        for cle, spec in self.catalogue.items():
            if spec.binding != self.Binding.APP:
                continue
            with self.subTest(fonction=cle):
                self.assertTrue(spec.impl, "app-bound sans `impl` : introuvable")
                self.assertTrue(spec.app, "app-bound sans `app` : propriétaire inconnu")

    def test_une_fonction_PURE_a_bien_un_fn_appelable(self):
        for cle, spec in self.catalogue.items():
            if spec.binding == self.Binding.APP:
                continue
            with self.subTest(fonction=cle):
                self.assertTrue(callable(spec.fn),
                                "pure sans `fn` : ni chaînable, ni retrouvable")

    def test_une_fonction_PURE_CHAINABLE_annonce_le_contrat_TypedFrame(self):
        """⚠ Contrôle par ANNOTATION — c'est un PROXY, pas une preuve d'exécution.

        Il n'atteste pas que `fn` rende vraiment un `TypedFrame` ; il atteste que l'auteur
        a écrit le contrat, ce qui suffit à faire échouer le cas réel qui a motivé ce test
        (un noyau branché en `fn` à la place de son wrapper). La vérification forte serait
        d'appeler chaque `fn` sur une donnée valide — hors de portée d'un contrôle générique,
        chaque fonction ayant ses champs requis. **26/30 conformes à l'écriture.**
        """
        manquants = set()
        for cle, spec in self.catalogue.items():
            if spec.binding == self.Binding.APP or not spec.inputs or not callable(spec.fn):
                continue
            sig = inspect.signature(spec.fn)
            params = list(sig.parameters.values())
            entree_ok = bool(params) and 'TypedFrame' in str(params[0].annotation)
            retour_ok = 'TypedFrame' in str(sig.return_annotation)
            if not (entree_ok and retour_ok):
                manquants.add(cle)

        self.assertEqual(
            manquants, self.CONTRAT_ASSUME,
            "une fonction PURE déclare un port d'entrée sans annoncer `TypedFrame → "
            "TypedFrame` — `view.apply()` lui passera un TypedFrame et rangera son retour. "
            "Corriger la fonction (noyau + wrapper, patron `placement_metrics`), pas la liste.")

    def test_toute_fonction_du_catalogue_s_extrait_en_manifeste_VALIDE(self):
        """La chaîne registre → manifeste (demande Fabien 2026-09-05 : « voir si toute la
        chaîne tient »). Le kind `function` existait sans jamais être exporté ; ce test atteste
        que CHAQUE entrée du catalogue s'extrait ET passe la validation du kind — sans quoi
        `manifest_export --kind function` refuserait de l'écrire et le corpus la tairait."""
        from wama.common.manifests.ingest import extract, validate
        for cle, spec in self.catalogue.items():
            with self.subTest(fonction=cle):
                m = extract('function', cle)
                self.assertIsNotNone(m, "extraction impossible")
                self.assertEqual(m.get('manifest_kind'), 'function')
                self.assertEqual(m.get('key'), cle)
                self.assertEqual((m.get('body') or {}).get('binding'), spec.binding)
                self.assertEqual(list(validate(m) or []), [],
                                 "manifeste invalide → refusé à l'export")

    # ── Marche C (rôle des ports) + facette estimateur ⑤b — 2026-09-09 ──────────────────

    def test_tout_port_honore_sa_facette_rôle_ou_estimateur(self):
        """La MÊME règle que le kind manifeste `function` applique à l'ingest : un rôle
        (`group`) hors vocabulaire, une estimation sans provenance ou sans incertitude, une
        facette de sortie posée sur une entrée — tout cela est refusé ICI, au catalogue, avant
        que le corpus ne l'écrive."""
        from wama.common.catalog.function_catalog import validate_port_facet
        for cle, spec in self.catalogue.items():
            for side, ports in (('input', spec.inputs), ('output', spec.outputs)):
                for p in ports:
                    with self.subTest(fonction=cle, sens=side, port=p.key):
                        self.assertEqual(validate_port_facet(p.port_dict(side), side), [])

    def test_le_role_d_un_port_d_entree_est_emprunte_au_vocabulaire_des_apps(self):
        """`group` ∈ INPUT_TYPES[*]['port'] (app_modes) — jamais un 3ᵉ enum (marche C)."""
        from wama.common.utils.app_modes import INPUT_TYPES
        roles_apps = {v.get('port') for v in INPUT_TYPES.values() if v.get('port')}
        self.assertTrue(roles_apps, "INPUT_TYPES sans rôle → contrôle muet")
        for cle, spec in self.catalogue.items():
            for p in spec.inputs:
                with self.subTest(fonction=cle, port=p.key):
                    self.assertIn(p.port_dict('input')['group'], roles_apps)

    def test_function_node_ports_a_la_MEME_forme_que_studio_node_ports(self):
        """Marche C : la card v4 et le Studio lisent `{inputs:[{id,label,group,types,multi}],
        output:{id,label,types}}` — une fonction doit rendre EXACTEMENT ces clés (un superset
        est toléré, un manque casse le consommateur en silence)."""
        from wama.common.app_registry import studio_node_ports, APP_CATALOG
        from wama.common.catalog.function_catalog import function_node_ports
        modele = next(studio_node_ports(a) for a in APP_CATALOG if studio_node_ports(a))
        cles_entree = set(modele['inputs'][0]) if modele['inputs'] else {'id', 'label', 'group', 'types', 'multi'}
        cles_sortie = set(modele['output'])
        self.assertIsNone(function_node_ports('fonction.inexistante'))
        for cle in self.catalogue:
            ports = function_node_ports(cle)
            with self.subTest(fonction=cle):
                self.assertIsNotNone(ports)
                self.assertEqual(set(ports) >= {'inputs', 'output', 'outputs'}, True)
                for p in ports['inputs']:
                    self.assertTrue(cles_entree <= set(p), f"clés manquantes : {cles_entree - set(p)}")
                    self.assertEqual(len(p['types']), 1, "un port de fonction a UN type déclaré")
                if ports['output'] is not None:
                    self.assertTrue(cles_sortie <= set(ports['output']))

    def test_le_type_de_sortie_d_un_noeud_fonction_inclut_ses_super_types(self):
        """Le canvas apparie par INTERSECTION : `geo_track` doit pouvoir entrer dans `table`."""
        from wama.common.catalog.function_catalog import function_node_ports
        ports = function_node_ports('ego_track_filter')
        self.assertEqual(ports['output']['types'], ['geo_track', 'table', 'timeseries'])

    def test_la_facette_estimateur_est_posee_sur_les_leviers_releves(self):
        """§INVENTAIRE C → ⑤b : les producteurs de cap, distance, plan de sol et position
        DÉCLARENT ce qu'ils estiment et de quelle donnée native. Un producteur qui perd sa
        facette redevient invisible pour la fusion — c'est un bug de manifeste."""
        from wama.common.catalog.function_catalog import port_estimate_meta
        attendus = {
            'ego_track_filter': ('heading', ['gps']),
            'ego_rotation': ('yaw', ['image']),
            'cam_analyzer.shuttle_filter': ('heading', ['gps']),
            'cam_analyzer.distance': ('distance', ['bbox']),
            'cam_analyzer.depth_analysis': ('distance', ['depth_map']),
            'cam_analyzer.ground_calib': ('ground_plane', ['bbox', 'gps']),
            'cam_analyzer.depth_ground_plane': ('ground_plane', ['depth_map', 'segmentation']),
            'cam_analyzer.global_tracking': ('position', ['bbox', 'gps']),
            'cam_analyzer.ortho_recalage': ('offset', ['orthophoto', 'segmentation']),
        }
        for cle, (grandeur, natives) in attendus.items():
            with self.subTest(fonction=cle):
                spec = self.catalogue[cle]
                facettes = [port_estimate_meta(p) for p in spec.outputs if p.estimates]
                self.assertTrue(facettes, "aucune sortie ne porte de facette")
                self.assertIn((grandeur, natives), [(f['quantity'], f['derived_from']) for f in facettes])
        # et la facette voyage : elle est dans le manifeste extrait, pas seulement en mémoire
        from wama.common.manifests.ingest import extract
        m = extract('function', 'ego_track_filter')
        port = m['body']['outputs'][0]
        self.assertEqual(port['estimates'], 'heading')
        self.assertEqual(port['uncertainty'], {'model': 'held', 'field': 'heading_f_held', 'sigma': 3.0})
        self.assertEqual(port['derived_from'], ['gps'])

    def test_le_kind_function_refuse_une_facette_bancale_a_l_ingest(self):
        """Ce que le catalogue refuse, le manifeste le refuse aussi — sinon un manifeste ingéré
        pourrait déclarer une estimation sans provenance, et la fusion la prendrait."""
        from wama.common.manifests.builtin.function import validate_function_body
        body = {'binding': 'pure', 'inputs': [{'key': 'x', 'data_type': 'table', 'group': 'autre'}],
                'outputs': [{'key': 'y', 'data_type': 'scalar', 'estimates': 'heading'}]}
        errs = validate_function_body(body)
        self.assertTrue(any("group 'autre'" in e for e in errs), errs)
        self.assertTrue(any('derived_from' in e for e in errs), errs)
        self.assertTrue(any('uncertainty' in e for e in errs), errs)
        sain = {'binding': 'pure', 'outputs': [{'key': 'y', 'data_type': 'scalar', 'estimates': 'heading',
                                               'uncertainty': 3.0, 'derived_from': ['gps']}]}
        self.assertEqual(validate_function_body(sain), [])

    def test_les_params_declares_sont_acceptes_en_MOTS_CLES_par_le_fn(self):
        """`view.apply()` fait `spec.fn(entrée, **params)` : un ParamSpec que la signature
        n'accepte pas est un `TypeError` à l'exécution, invisible au catalogue."""
        for cle, spec in self.catalogue.items():
            if spec.binding == self.Binding.APP or not callable(spec.fn):
                continue
            sig = inspect.signature(spec.fn)
            if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()):
                continue  # **kwargs : accepte tout par construction
            acceptes = {n for n, p in sig.parameters.items()
                        if p.kind in (inspect.Parameter.POSITIONAL_OR_KEYWORD,
                                      inspect.Parameter.KEYWORD_ONLY)}
            for ps in spec.params:
                with self.subTest(fonction=cle, param=ps.key):
                    self.assertIn(ps.key, acceptes,
                                  f"`{ps.key}` est déclaré au manifeste mais absent de la "
                                  f"signature de {spec.fn.__name__}")


class VocabulaireDesEntreesTest(TestCase):
    """`INPUT_TYPES` ne contient QUE des entrées — ni modalité, ni geste, ni réglage.

    Le vocabulaire confondait QUATRE axes orthogonaux, et c'est ce mélange qui rendait
    insoluble toute discussion « travail vs référence » : on demandait à une catégorie de
    trancher ce qui relève de trois autres plans.
      • un JETON d'entrée — ce que l'élément consomme (`prompt`, `work_image`…) ;
      • une MODALITÉ — comment un fichier atteint un slot (`url` y figurait, alors que la card
        v4 rend un champ URL PAR VOLET DE PORT) ;
      • une VOIE — par où le fichier entre dans WAMA (`MEDIA_STORAGE_TIERING §8.2`) ;
      • un GESTE de LOT — `prompt_file` y figurait, libellé « Fichier de prompts (batch) »,
        alors que « le LOT n'a pas de port, c'est le GESTE qui le crée » (Fabien, 05/09).

    Ces intrus étaient tous INERTES, donc invisibles : `studio_node_ports` ne retient des
    `inputs` d'une app que les jetons `port == 'reference'`. Un contrôle vaut mieux qu'une
    intention — sans lui, le prochain jeton hors-axe rentrera aussi silencieusement.
    """

    #: ÉCRIT ICI, à côté de la déclaration : une 4ᵉ famille est une DÉCISION, et ce test doit
    #: rougir le jour où elle entre dans `INPUT_GROUPS` sans lui.
    PORTS_VALIDES = {'travail', 'prompt', 'reference'}

    def test_chaque_jeton_declare_un_port_VALIDE(self):
        from wama.common.utils.app_modes import INPUT_TYPES
        self.assertEqual(self.PORTS_VALIDES, set(INPUT_GROUPS),
                         "les rôles d'un port d'entrée ont changé : décision à consigner ici")
        fautifs = {k: v.get('port') for k, v in INPUT_TYPES.items()
                   if v.get('port') not in self.PORTS_VALIDES}
        self.assertEqual({}, fautifs,
                         "port hors vocabulaire — un `None` trahit un RÉGLAGE déguisé en "
                         f"entrée, un nom inconnu une 4ᵉ famille non décidée : {fautifs}")

    def test_the_vocabulary_is_readable_on_its_page_and_adds_nothing_of_its_own(self):
        """2026-12-02 (Fabien) : le vocabulaire des entrées devient CONSULTABLE — registre DÉRIVÉ
        (aucun rafraîchisseur, aucun second domicile) dont les fiches SONT `INPUT_TYPES`, et une
        page qui montre chaque jeton sous son rôle."""
        from django.contrib.auth import get_user_model

        import wama.common.registries_builtin  # noqa: F401  (déclare les registres)
        from wama.common.registries import DERIVED, get
        from wama.common.utils.app_modes import INPUT_TYPES
        registry = get('input_ports')
        self.assertEqual((DERIVED, None), (registry.nature, registry.refresh))
        cards = registry.entries()
        self.assertEqual(set(INPUT_TYPES), set(cards))
        self.assertEqual({token: spec.get('port') for token, spec in INPUT_TYPES.items()},
                         {token: card['group'] for token, card in cards.items()})
        self.assertEqual(len(INPUT_TYPES), registry.count())
        self.client.force_login(get_user_model().objects.create_user('entrees-cards', password='x'))
        page = self.client.get(reverse('common:input_ports_catalog'))
        self.assertEqual(200, page.status_code)
        text = page.content.decode('utf-8', 'replace')
        for token in INPUT_TYPES:
            self.assertIn(f'data-id="{token}"', text, f'{token} absent de la page')
        # Le rôle est une FACETTE depuis le 2026-12-30 (il découpait la page en sections) : une valeur par rôle.
        role = next(f for f in page.context['facets'] if f['cle'] == 'role')
        self.assertEqual(len(INPUT_GROUPS), len(role['options']))

    def test_aucune_MODALITE_ni_GESTE_ne_revient_dans_le_vocabulaire(self):
        from wama.common.utils.app_modes import INPUT_TYPES
        intrus = {'url', 'prompt_file', 'batch_file', 'negative_prompt'} & set(INPUT_TYPES)
        self.assertEqual(set(), intrus,
                         "ces clés ne sont pas des ENTRÉES : `url` est une modalité (déjà "
                         "servie par `input_slots.mods`), `prompt_file`/`batch_file` sont le "
                         "geste de LOT (brique commune), `negative_prompt` un réglage. "
                         f"Revenues : {sorted(intrus)}")

    def test_le_PROMPT_n_est_pas_un_port_de_travail(self):
        """Le seul endroit du dépôt qui disait le contraire, jusqu'au 2026-09-10.

        `studio_node_ports` lui donne un groupe `prompt` distinct, la card v4 l'exclut des
        onglets pour le rendre en cellule primaire, et la règle de preview d'entrée écrit
        `group ∈ {travail, prompt}` — donc deux choses. L'accesseur d'union lira ce champ pour
        assigner le groupe d'un jeton : s'il redevient `travail`, le prompt retournerait sur le
        port de travail et la card v4 en ferait un onglet fichier.
        """
        from wama.common.utils.app_modes import INPUT_TYPES
        self.assertEqual('prompt', INPUT_TYPES['prompt']['port'])

    def test_tout_jeton_declare_par_un_MODELE_existe_dans_le_vocabulaire(self):
        """La garde qui protège l'auto-adaptation aux modèles (INPUT_MODEL_MATCHING §6.3).

        Les slots d'une app dériveront de l'union des `inputs_required`/`inputs_optional` de
        ses modèles. Un modèle qui déclare un jeton absent d'`INPUT_TYPES` produirait un slot
        SANS libellé, sans `accept` et sans port — donc un onglet muet, ou pas d'onglet du
        tout. Mesuré au 2026-09-10 : les deux vocabulaires sont alignés (0 écart).
        """
        from wama.model_manager.models import AIModel
        from wama.common.utils.app_modes import INPUT_TYPES

        vus = set()
        for caps in AIModel.objects.values_list('capabilities', flat=True):
            if isinstance(caps, dict):
                vus.update(caps.get('inputs_required') or [])
                vus.update(caps.get('inputs_optional') or [])
        orphelins = sorted(vus - set(INPUT_TYPES))
        self.assertEqual([], orphelins,
                         "des modèles déclarent des entrées que le vocabulaire ignore : "
                         f"{orphelins} — l'union produirait des slots muets")

    def test_chaque_jeton_porte_un_texte_qui_dit_A_QUOI_il_sert(self):
        """Demande Fabien (10/09) : deux onglets « Image » ne se distinguent pas par leur type.

        Ce qu'un jeton NOMMÉ doit dire, et qu'une catégorie travail/référence ne dit pas :
        lequel sera ÉDITÉ, lequel GUIDERA. La case existait déjà dans le contrat de port
        (`portEl()` la prend en 6ᵉ argument).
        """
        from wama.common.utils.app_modes import INPUT_TYPES
        muets = [k for k, v in INPUT_TYPES.items() if not (v.get('description') or '').strip()]
        self.assertEqual([], muets, f'entrées sans texte explicatif : {muets}')


class UnionDesEntreesDeModelesTest(TestCase):
    """`app_input_ports` — les slots d'une app dérivent des CAPACITÉS DE SES MODÈLES.

    Exigence de Fabien (2026-09-10) : *« la seule solution stable dans le temps quel que soit
    l'ajout de nouveaux modèles est l'union des capacités d'entrée de tous les modèles acceptés
    par une application »*. Un modèle qui arrive avec une modalité de plus apporte son slot,
    sans qu'aucun gabarit ni aucune déclaration d'app ne soit retouché.

    ⚠ FIXTURES LOCALES, jamais le catalogue ambiant. Première version écrite contre les
    `AIModel` réels : elle échouait en base de TEST (catalogue vide) — et surtout, elle aurait
    changé de verdict au premier modèle ajouté au parc. Un test qui lit l'état du monde ne
    mesure pas un invariant, il le suit.
    """

    #: source dédiée — n'entre en collision avec aucune app réelle du catalogue.
    APP = 'app_temoin_union'

    def _modele(self, cle, requis=(), optionnels=(), task=None):
        from wama.model_manager.models import AIModel
        return AIModel.objects.create(
            model_key=f'{self.APP}:{cle}', name=cle, source=self.APP,
            capabilities={'inputs_required': list(requis),
                          'inputs_optional': list(optionnels),
                          **({'task': task} if task else {})})

    def test_une_app_sans_modele_declarant_rend_VIDE_et_non_un_port_invente(self):
        """Le repli qui garantit qu'aucune app ne régresse.

        Une app dont les modèles ne déclarent AUCUNE entrée (converter : aucun moteur IA, N/A
        mesuré `INPUT_MODEL_MATCHING §5`) doit rendre vide, pour que l'appelant garde sa
        dérivation actuelle. Fabriquer un port serait pire que ne rien rendre.
        """
        from wama.common.app_registry import app_input_ports
        self._modele('sans_entrees')                      # modèle présent, mais muet
        self.assertEqual([], app_input_ports(self.APP))

    def test_l_obligation_est_l_INTERSECTION_l_offre_est_l_UNION(self):
        """La sémantique qui rend le système « non bloquant » (référence Suno, §6.2).

        Un jeton exigé par TOUS les modèles est requis ; exigé par UN SEUL, il est seulement
        OFFERT. C'est ce qui permet « une entrée suffit, plusieurs sont acceptées » sans qu'un
        modèle minoritaire impose sa contrainte à toute l'app. L'obligation réelle au moment du
        lancement reste l'affaire de `matches_inputs` selon le modèle CHOISI.
        """
        from wama.common.app_registry import app_input_ports
        self._modele('txt', requis=['prompt'])
        self._modele('edit', requis=['prompt', 'work_image'])
        self._modele('i2i', requis=['prompt'], optionnels=['work_image'])

        ports = {p['id']: p['required'] for p in app_input_ports(self.APP)}
        self.assertEqual({'prompt': True, 'work_image': False}, ports,
                         'prompt exigé par les 3 → requis ; work_image par 2 sur 3 → offert')

    def test_un_jeton_exige_par_TOUS_devient_requis(self):
        from wama.common.app_registry import app_input_ports
        self._modele('a', requis=['work_audio'])
        self._modele('b', requis=['work_audio'], optionnels=['reference_voice'])
        ports = {p['id']: p['required'] for p in app_input_ports(self.APP)}
        self.assertEqual({'work_audio': True, 'reference_voice': False}, ports)

    def test_la_forme_rendue_est_celle_d_un_PORT_augmentee_de_l_obligation(self):
        from wama.common.app_registry import app_input_ports
        from wama.common.utils.app_modes import INPUT_TYPES

        self._modele('m', requis=['prompt'], optionnels=['reference_voice'])
        ports = app_input_ports(self.APP)
        self.assertEqual(2, len(ports))
        for p in ports:
            # `one_of` (2026-09-30) : l'obligation « l'un OU l'autre », jumelle de `required` —
            # comme elle, retirée de la forme du studio (`AlternativeRequirementsTest`).
            self.assertEqual({'id', 'label', 'group', 'types', 'multi', 'required', 'one_of',
                              'description'},
                             set(p), f'forme de port inattendue : {p}')
            self.assertIn(p['id'], INPUT_TYPES)
            self.assertIn(p['group'], INPUT_GROUPS)
            self.assertTrue(p['description'], f"port sans texte explicatif : {p['id']}")
        # Le prompt vient EN TÊTE : c'est la consigne, et la card v4 la rend au-dessus des onglets.
        self.assertEqual('prompt', ports[0]['id'])

    def test_un_jeton_hors_vocabulaire_ne_fabrique_PAS_de_port_muet(self):
        """Un modèle mal déclaré ne doit pas produire un onglet sans libellé ni `accept`.
        Le contrôle `VocabulaireDesEntreesTest` refuse ce cas en amont ; ici on vérifie que
        l'accesseur ne MENT pas si ça arrive quand même."""
        from wama.common.app_registry import app_input_ports
        self._modele('exotique', requis=['prompt'], optionnels=['entree_inconnue_xyz'])
        ids = [p['id'] for p in app_input_ports(self.APP)]
        self.assertEqual(['prompt'], ids)

    def test_le_domaine_se_DERIVE_de_la_tache_jamais_d_une_table_par_app(self):
        """`model_type` ne sépare rien — il vaut `diffusion` pour les 12 modèles de l'imager,
        image ET vidéo confondues. Le discriminant est `capabilities.task`, dont la CIBLE est le
        domaine de sortie."""
        from wama.common.app_registry import _domaine_dune_tache

        self.assertEqual('image', _domaine_dune_tache('text-to-image'))
        self.assertEqual('image', _domaine_dune_tache('image-to-image'))
        self.assertEqual('video', _domaine_dune_tache('image-to-video'))
        self.assertIsNone(_domaine_dune_tache(None))
        self.assertIsNone(_domaine_dune_tache('transcription'))

    def test_le_filtre_par_domaine_retient_les_modeles_de_CE_domaine(self):
        from wama.common.app_registry import app_input_ports
        self._modele('t2i', requis=['prompt'], task='text-to-image')
        self._modele('i2v', requis=['prompt', 'work_image'], task='image-to-video')

        image = {p['id'] for p in app_input_ports(self.APP, domain='image')}
        video = {p['id'] for p in app_input_ports(self.APP, domain='video')}
        self.assertEqual({'prompt'}, image, 'le modèle vidéo ne doit pas peupler le domaine image')
        self.assertEqual({'prompt', 'work_image'}, video)
        # Domaine COMPOSÉ (`image_video` de l'enhancer) : il retient ses composantes.
        self.assertEqual({'prompt', 'work_image'},
                         {p['id'] for p in app_input_ports(self.APP, domain='image_video')})

    def test_une_tache_NON_NOMMABLE_ne_disparait_pas_du_filtre(self):
        """Garde anti-silence : filtrer sur une inconnue ferait disparaître des slots sans
        rien dire — exactement le défaut que ce mécanisme existe pour supprimer."""
        from wama.common.app_registry import app_input_ports
        self._modele('sans_tache', requis=['work_file'])          # aucune `task` déclarée
        self.assertEqual({'work_file'},
                         {p['id'] for p in app_input_ports(self.APP, domain='image')})


class ResultPortsComeFromAppCapabilitiesTest(TestCase):
    """`app_result_ports` — the APP half of the rule « slots = app inputs ∪ model inputs ».

    Two inputs are read by the app AROUND the model, never by a model: the expected result
    (`reference_result`, compared to the output) and a result produced elsewhere
    (`work_result`, which stands in for the processing). No engine will ever declare them, so
    they cannot come from `app_input_ports`; they are opened by an app CAPABILITY.

    ⚠ LOCAL witness entry, never the real catalogue: the verdict must not follow the fleet.
    """

    APP = 'app_result_witness'

    def _catalog(self, **capabilities):
        from unittest.mock import patch
        from wama.common.app_registry import APP_CATALOG
        entry = {'label': 'Witness', 'input_types': ('audio',),
                 'output_types': ('txt', 'srt'), **capabilities}
        return patch.dict(APP_CATALOG, {self.APP: entry})

    def test_no_capability_opens_no_port(self):
        from wama.common.app_registry import app_result_ports
        with self._catalog():
            self.assertEqual([], app_result_ports(self.APP))

    def test_each_capability_opens_its_token_with_the_OUTPUT_nature(self):
        """A reference is compared to what the app PRODUCES: its nature is the output's."""
        from wama.common.app_registry import app_result_ports
        with self._catalog(has_result_import=True, has_reference_result=True):
            ports = {p['id']: p for p in app_result_ports(self.APP)}
        self.assertEqual({'work_result', 'reference_result'}, set(ports))
        self.assertEqual('travail', ports['work_result']['group'])
        self.assertEqual('reference', ports['reference_result']['group'])
        for p in ports.values():
            self.assertEqual(['document'], p['types'], 'txt/srt must give the document nature')
            self.assertFalse(p['required'], 'an evaluable app must work without a reference')
            self.assertFalse(p['multi'])
            self.assertTrue(p['description'])

    def test_a_MODEL_declaring_a_result_token_keeps_the_output_nature_and_the_work_natures(self):
        """Measured 2026-09-24: the transcriber's aligner declares `work_result` (it dates the words
        of an imported result). Typed as an INPUT, « Existing result » accepted audio and refused a
        .docx, and — a second work port — it stripped the video from `work_audio`."""
        from wama.common.app_registry import app_input_ports, studio_node_ports
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key=f'{self.APP}:asr', name='asr', source=self.APP,
                               capabilities={'task': 'transcription', 'inputs_required': ['work_audio']})
        AIModel.objects.create(model_key=f'{self.APP}:aligner', name='aligner', source=self.APP,
                               capabilities={'task': 'alignment',
                                             'inputs_required': ['work_audio', 'work_result']})
        with self._catalog(has_result_import=True):
            from unittest.mock import patch
            from wama.common import app_registry
            with patch.dict(app_registry.APP_CATALOG[self.APP], {'input_types': ('audio', 'video')}):
                ports = {p['id']: p for p in app_input_ports(self.APP)}
                node = {p['id']: p for p in studio_node_ports(self.APP)['inputs']}
        self.assertEqual(['document'], ports['work_result']['types'])
        self.assertEqual(['audio', 'video'], ports['work_audio']['types'])
        self.assertEqual(['document'], node['work_result']['types'])

    def test_the_tokens_are_in_the_vocabulary_without_accept(self):
        """No `accept`: the nature is the app's output, not the token's."""
        from wama.common.utils.app_modes import INPUT_TYPES
        for token, group in (('reference_result', 'reference'), ('work_result', 'travail')):
            self.assertEqual(group, INPUT_TYPES[token]['port'])
            self.assertNotIn('accept', INPUT_TYPES[token])

    def test_both_paths_of_studio_node_ports_receive_them(self):
        """With models declaring their inputs, and on the fallback without any."""
        from wama.common.app_registry import studio_node_ports
        from wama.model_manager.models import AIModel
        with self._catalog(has_reference_result=True):
            fallback = [p['id'] for p in studio_node_ports(self.APP)['inputs']]
            AIModel.objects.create(model_key=f'{self.APP}:m', name='m', source=self.APP,
                                   capabilities={'inputs_required': ['work_audio']})
            from_models = [p['id'] for p in studio_node_ports(self.APP)['inputs']]
        self.assertIn('reference_result', fallback)
        self.assertEqual(['work_audio', 'reference_result'], from_models)

    def test_the_card_never_announces_an_existing_result_as_required(self):
        """`work_result` is in the `travail` group: the group fallback would say « required »."""
        from wama.common.templatetags import wama_actions
        with self._catalog(has_result_import=True):
            slots = {s['id']: s for s in wama_actions.input_slots(self.APP)}
        self.assertIn('work_result', slots)
        self.assertFalse(slots['work_result']['required'])
        self.assertIn('à comparer', slots['work_result']['description'])

    def test_the_manifest_carries_the_capability_both_ways(self):
        """Extraction writes it only when declared; projection reads it back as a boolean."""
        from wama.common.manifests.builtin.app import _capabilities, _capabilities_target
        declared = _capabilities({'has_reference_result': True}, self.APP)
        silent = _capabilities({}, self.APP)
        self.assertTrue(declared['has_reference_result'])
        self.assertNotIn('has_reference_result', silent)
        target = _capabilities_target({'body': {'capabilities': declared}})
        self.assertIs(True, target['has_reference_result'])
        self.assertIs(False, target['has_result_import'])


class LivePortComesFromAnAppCapabilityTest(TestCase):
    """The LIVE port (Speak) is a DECLARATION, `has_live_input` (2026-09-28, CARD_DESIGN §11.11 D).

    It replaced the literal `show_live` that the transcriber page alone posted: both input cards
    now read the catalogue — v3 through `live_input_declared`, v4 through `input_slots`.
    ⚠ LOCAL witness entry, never the real catalogue (same rule as the result ports).
    """

    APP = 'app_live_witness'

    def _catalog(self, **capabilities):
        from unittest.mock import patch
        from wama.common.app_registry import APP_CATALOG
        entry = {'label': 'Witness', 'input_types': ('audio',), 'output_types': ('txt',),
                 **capabilities}
        return patch.dict(APP_CATALOG, {self.APP: entry})

    def test_the_v4_card_offers_the_live_port_only_when_declared(self):
        from wama.common.templatetags import wama_actions
        with self._catalog():
            silent = [s['id'] for s in wama_actions.input_slots(self.APP)]
        with self._catalog(has_live_input=True):
            slots = {s['id']: s for s in wama_actions.input_slots(self.APP)}
        self.assertNotIn('live', silent)
        self.assertEqual('live', slots['live']['kind'])
        self.assertEqual(['arm'], slots['live']['modalities'], 'the click ARMS, ▶ starts')
        self.assertFalse(slots['live']['required'])

    def test_the_live_port_fills_the_obligation_of_the_work_file(self):
        """A SOURCE in place of the work file (2026-11-29, the explicit gesture): a held capture
        activates « Ajouter à la file » as a file does — the live port joins the group of the work
        port in `needs`, nowhere else."""
        from wama.common.templatetags import wama_actions
        with self._catalog():
            silent = wama_actions.input_slots(self.APP).entry
        with self._catalog(has_live_input=True):
            declared = wama_actions.input_slots(self.APP).entry
        work = declared['work']
        self.assertTrue(work)
        self.assertEqual([g + ['live'] if work in g else g for g in silent['needs']], declared['needs'])
        self.assertTrue(any(work in g and 'live' in g for g in declared['needs']))

    def test_the_v3_card_shows_speak_only_when_declared(self):
        from django.template.loader import render_to_string
        context = {'drop_zone_id': 'dz', 'file_input_id': 'fi', 'live_btn_id': 'speakBtn',
                   'app_id': self.APP}
        with self._catalog():
            silent = render_to_string('common/_new_item_card.html', context)
        with self._catalog(has_live_input=True):
            declared = render_to_string('common/_new_item_card.html', context)
        self.assertNotIn('id="speakBtn"', silent)
        self.assertIn('id="speakBtn"', declared)

    def test_the_v4_card_carries_the_live_result_zone_only_when_declared(self):
        """The text heard live is written in the CARD (2026-12-01, CARD_DESIGN §11.8 exigence 6):
        a zone of the card for a declaring app — folded in the queue until a capture starts
        (`is-idle`), unfolded beside the entry in « Direct » —, found by the app from its own live
        button (`WamaInputSlots.resultZone`): the page passes no id, and the waiting text names the
        card's live button. An app that declares nothing keeps its card without a second column."""
        from django.template.loader import render_to_string
        context = {'app_id': self.APP, 'card_id': 'nc', 'live_label': 'Dictate'}
        with self._catalog():
            silent = render_to_string('common/_new_item_card_v4.html', context)
        with self._catalog(has_live_input=True):
            declared = render_to_string('common/_new_item_card_v4.html', context)
        self.assertNotIn('data-wama-live-result', silent)
        self.assertNotIn('wama-entry-split has-result', silent)
        self.assertIn('wama-entry-split has-result', declared)
        self.assertRegex(declared, r'class="wama-entry-out is-idle" data-wama-live-result')
        self.assertRegex(declared, r'<div class="wama-live-text" data-live-output[^>]*>Appuyez sur Dictate ')
        self.assertIn('data-live-state', declared)

    def test_the_studio_never_exposes_a_live_port(self):
        """A live capture has no meaning inside a pipeline."""
        from wama.common.app_registry import studio_node_ports
        with self._catalog(has_live_input=True):
            ids = [p['id'] for p in studio_node_ports(self.APP)['inputs']]
        self.assertNotIn('live', ids)

    def test_the_manifest_carries_the_capability_both_ways(self):
        from wama.common.manifests.builtin.app import _capabilities, _capabilities_target
        declared = _capabilities({'has_live_input': True}, self.APP)
        silent = _capabilities({}, self.APP)
        self.assertTrue(declared['has_live_input'])
        self.assertNotIn('has_live_input', silent)
        self.assertIs(True, _capabilities_target({'body': {'capabilities': declared}})['has_live_input'])

    def test_an_app_that_records_sources_offers_them_first_and_owes_nothing_more(self):
        """`live_sources` (2026-12-28): the tab holds nothing itself — the take is DESIGNATED on the work
        port of this very card —, so what the card needs before « Ajouter à la file » does not change."""
        from django.template.loader import render_to_string
        from wama.common.app_registry import studio_node_ports
        from wama.common.templatetags import wama_actions
        context = {'app_id': self.APP, 'card_id': 'nc', 'file_input_id': 'fi'}
        with self._catalog():
            needs = wama_actions.input_slots(self.APP).entry['needs']
            silent = render_to_string('common/_new_item_card_v4.html', context)
        with self._catalog(live_sources=('screen', 'microphone')):
            slots = wama_actions.input_slots(self.APP)
            declared = render_to_string('common/_new_item_card_v4.html', context)
            nodes = [p['id'] for p in studio_node_ports(self.APP)['inputs']]
        self.assertEqual(('sources', ['screen', 'microphone']),
                         (slots[0]['id'], [s['kind'] for s in slots[0]['sources']]))
        self.assertEqual(needs, slots.entry['needs'])
        self.assertNotIn('sources', nodes, 'nothing is recorded inside a pipeline')
        for mark in ('data-source-add="screen"', 'data-source-add="microphone"', 'data-live-target="fi"',
                     'data-sources-list', 'wama-live-take.js', 'wama-live-sources.js'):
            with self.subTest(mark=mark):
                self.assertIn(mark, declared)
                self.assertNotIn(mark, silent)
        self.assertNotIn('data-source-add="camera"', declared)

    def test_the_manifest_carries_the_recorded_sources_and_rejects_an_unknown_one(self):
        from wama.common.manifests.builtin.app import _capabilities, _capabilities_target, validate_app_body
        declared = _capabilities({'live_sources': ('camera',)}, self.APP)
        self.assertEqual(['camera'], declared['live_sources'])
        self.assertEqual(('camera',), _capabilities_target({'body': {'capabilities': declared}})['live_sources'])
        self.assertNotIn('live_sources', _capabilities({}, self.APP))
        self.assertIsNone(_capabilities_target({'body': {'capabilities': {}}})['live_sources'])
        said = [e for e in validate_app_body({'capabilities': {'live_sources': ['camera', 'radio']}}) if 'live_sources' in e]
        self.assertEqual(1, len(said), said)
        self.assertIn('radio', said[0])

    def test_the_transcriber_carries_it_and_its_page_posts_no_literal_any_more(self):
        from pathlib import Path
        from django.conf import settings
        from wama.common.app_registry import app_has_live_input
        self.assertTrue(app_has_live_input('transcriber'))
        page = (Path(settings.BASE_DIR) / 'wama/transcriber/templates/transcriber/index.html'
                ).read_text(encoding='utf-8')
        self.assertNotIn('show_live=', page)


class AppCardPortsTest(TestCase):
    """What the APP itself consumes on its card, and what a SETTING carries (2026-09-30).

    Fabien's decision for the synthesizer: « either the user prompts, or drops a work file — it
    does the same thing ». No TTS model declares a document (it receives text): the app extracts
    it, so the port is the app's (`has_text_file_input`) — and, since the same day, the Studio's
    too: the node's tool creates through the card's own path (Fabien: « if the app declares its
    capabilities, the studio inherits them »). And the reference voice is carried by the
    `voice_preset` setting (volet, modal, inspector): a card tab would be a second home for it.
    ⚠ LOCAL witness entries for the mechanism, the real synthesizer for the adoption — which
    since 2026-11-26 says its text as a CONTENT (`work_text`), that carries the text file itself.
    """

    APP = 'app_own_input_ports_witness'

    def _catalog(self, **capabilities):
        from unittest.mock import patch
        from wama.common.app_registry import APP_CATALOG
        entry = {'label': 'Witness', 'input_types': ('prompt',), 'output_types': ('wav',),
                 'input_extensions': ('.txt', '.pdf'), **capabilities}
        return patch.dict(APP_CATALOG, {self.APP: entry})

    def test_a_text_file_input_gives_a_primary_work_port_either_or_with_the_prompt(self):
        from wama.common.templatetags import wama_actions
        with self._catalog():
            silent = [s['id'] for s in wama_actions.input_slots(self.APP)]
        with self._catalog(has_text_file_input=True):
            slots = {s['id']: s for s in wama_actions.input_slots(self.APP)}
        self.assertNotIn('work_file', silent)
        port = slots['work_file']
        self.assertTrue(port['primary'])
        self.assertEqual(['.txt', '.pdf'], port['accept'].split(','))
        self.assertEqual(['le texte saisi'], port['one_of'])
        self.assertFalse(port['required'])

    def test_the_app_port_reaches_the_studio_node_too(self):
        """One inventory, two surfaces: what the card offers, the node offers."""
        from wama.common.app_registry import studio_node_ports
        with self._catalog(has_text_file_input=True):
            ids = [p['id'] for p in studio_node_ports(self.APP)['inputs']]
        self.assertIn('work_file', ids)
        # The real synthesizer (2026-11-26) : its text is a CONTENT (`work_text`) that carries the
        # text file too — the node offers it, and no second « work file » beside it.
        studio = [p['id'] for p in studio_node_ports('synthesizer')['inputs']]
        self.assertIn('work_text', studio)
        self.assertNotIn('work_file', studio)

    def test_an_instruction_and_a_content_both_enter_where_the_domain_names_both(self):
        """2026-12-01 : the composer has a description (the instruction) AND lyrics (a content). Its
        fallback ports (no model declares — a test base) carried the content IN PLACE of the
        instruction, the rule written for apps whose typing IS their content. Where a domain names
        both, both enter, the instruction first (`INPUT_MODEL_MATCHING §6.13`, Q6) and it stays
        the card's typing ; where it names the content only, the content alone."""
        from unittest.mock import patch
        from wama.common import app_registry
        from wama.common.utils.app_modes import get_domains
        both = alone = 0
        with patch.object(app_registry, 'app_model_capabilities', lambda app_id: []):
            for app in sorted(app_registry.APP_CATALOG):
                tokens = {t for d in get_domains(app) for t in d.get('inputs') or ()}
                content = {t for t in tokens if app_registry.is_content_token(t)}
                if not content:
                    continue
                ids = [p['id'] for p in app_registry.studio_node_ports(app)['inputs']]
                with self.subTest(app=app):
                    self.assertLessEqual(content, set(ids))
                    if 'prompt' in tokens:
                        both += 1
                        self.assertLess(ids.index('prompt'), ids.index(next(iter(content))))
                        self.assertEqual('prompt', app_registry.principal_text_port(
                            app_registry.studio_node_ports(app)['inputs']))
                    else:
                        alone += 1
                        self.assertNotIn('prompt', ids)
        self.assertGreater(both, 0, 'an app types an instruction beside a content (the composer)')
        self.assertGreater(alone, 0, 'an app types its content (the synthesizer)')

    def test_a_declared_text_content_enters_even_when_the_entries_do_not_list_prompt(self):
        """2026-12-01, fresh-context review : the fallback inserted the domain's text content only
        when the app's entries listed `prompt` — an app listing `document` alone lost that port AND
        its text file port, which the content replaces."""
        from unittest.mock import patch
        from wama.common import app_registry
        content = {'id': 'work_text', 'label': 'Texte de travail', 'group': 'travail',
                   'types': ['prompt', 'document'], 'multi': True}
        with self._catalog(input_types=('document',), has_text_file_input=True), \
                patch.object(app_registry, '_domain_text_port', return_value=content):
            ids = [p['id'] for p in app_registry.studio_node_ports(self.APP)['inputs']]
        self.assertEqual(['work_text'], ids)

    def test_a_port_carried_by_a_setting_is_not_a_tab_but_stays_in_the_studio(self):
        from wama.common.app_registry import studio_node_ports
        from wama.common.templatetags import wama_actions
        slots = [s['id'] for s in wama_actions.input_slots('synthesizer')]
        studio = [p['id'] for p in studio_node_ports('synthesizer')['inputs']]
        self.assertIn('reference_voice', studio, 'the Studio keeps the port')
        self.assertNotIn('reference_voice', slots, 'the card does not show a second home for the voice')

    def test_the_real_synthesizer_card_has_its_file_port_and_keeps_its_lot(self):
        """Its text CONTENT (`work_text`, 2026-11-26) is typed in the card's cell AND given as a
        document in its tab — one port, the primary one, several documents making a lot."""
        from wama.common.templatetags import wama_actions
        slots = wama_actions.input_slots('synthesizer')
        by_id = {s['id']: s for s in slots}
        self.assertTrue(by_id['work_text']['primary'])
        self.assertEqual('work_text', slots.entry['prompt'], 'the typing fills the same port')
        self.assertIn('.pdf', by_id['work_text']['accept'].split(','))
        self.assertIsNotNone(wama_actions.lot_slot('synthesizer'), 'the lot stays (Fabien: « très important »)')

    def test_a_text_content_is_given_as_a_file_only_where_the_app_lists_formats_of_its_nature(self):
        """2026-11-29 : the token of a text content (`work_text`) accepts a document, but it is the
        APP that reads the document — it says so by its formats (`input_extensions`). An app that
        lists none takes this content by TYPING only (the avatarizer's text to say) : no tab on its
        card, the cell alone. Measured the day the avatarizer joined : its card was gaining a tab
        open to any file, that its view does not read. On every app of the catalogue."""
        from wama.common.app_registry import (APP_CATALOG, category_of_path, is_text_port,
                                              studio_node_ports, typed_only)
        from wama.common.templatetags import wama_actions
        judged = set()
        for app in sorted(APP_CATALOG):
            listed = (APP_CATALOG[app] or {}).get('input_extensions') or ()
            taken = {category_of_path('x' + (e if str(e).startswith('.') else f'.{e}')) for e in listed}
            tabs = {s['id']: s for s in wama_actions.input_slots(app)}
            ports = (studio_node_ports(app) or {}).get('inputs') or []
            for port in ports:
                if port.get('group') != 'travail' or not is_text_port(port):
                    continue
                natures = {t for t in port.get('types') or [] if t != 'prompt'}
                with self.subTest(app=app, port=port['id']):
                    self.assertLessEqual(natures, taken, 'a nature the app lists no format for')
                    self.assertEqual(bool(natures), port['id'] in tabs,
                                     'a tab only for a content the app reads from a file')
                    self.assertEqual(not natures, typed_only(port))
                    # 2026-12-01 : the tab opens the media library on the nature it takes as a file
                    # — the content's `prompt` type (its typing) opened it unfiltered.
                    if len(natures) == 1 and port['id'] in tabs:
                        self.assertEqual(next(iter(natures)), tabs[port['id']]['library_type'])
                    # … and no other work port takes a nature the content carries : the Translator,
                    # whose entries list `document`, kept the generic `work` port beside it.
                    others = {t for p in ports if p is not port and p.get('group') == 'travail'
                              and not is_text_port(p) for t in p.get('types') or []}
                    self.assertFalse(natures & others, 'a second work port for the same nature')
                judged.add(bool(natures))
        self.assertEqual({True, False}, judged,
                         'a content given as a file (the synthesizer) and a typed-only one')


class PortsForDomainTest(TestCase):
    """Two input cards on one page (imager image/video, enhancer image-video/audio) — each gets the
    ports of ITS domain (2026-09-30). The model tasks do not always say the domain (enhancer:
    `upscale`, `audio-enhance`), the domain's `accepts` does: natures filter, and a GENERIC port
    (`work_file`) yields to a SPECIFIC one covering the same natures (`work_audio`)."""

    def setUp(self):
        # Witness catalogue rows, shaped like the real ones (the test base has no models): the
        # enhancer's tasks do NOT name a domain — which is the case the filter exists for.
        from wama.model_manager.models import AIModel
        rows = [('enhancer:w_up', 'enhancer', {'task': 'upscale', 'inputs_required': ['work_file']}),
                ('enhancer:w_audio', 'enhancer', {'task': 'audio-enhance', 'inputs_required': ['work_audio']}),
                ('imager:w_t2i', 'imager', {'task': 'text-to-image', 'inputs_required': ['prompt'],
                                            'inputs_optional': ['work_image']}),
                ('imager:w_i2v', 'imager', {'task': 'image-to-video',
                                            'inputs_required': ['prompt', 'work_image']})]
        for key, source, caps in rows:
            AIModel.objects.create(model_key=key, name=key, source=source, capabilities=caps)

    def _ids(self, app, domain):
        from wama.common.templatetags import wama_actions
        return {s['id']: s for s in wama_actions.input_slots(app, domain)}

    def test_the_enhancer_cards_each_keep_their_own_port(self):
        media, audio = self._ids('enhancer', 'image_video'), self._ids('enhancer', 'audio')
        self.assertEqual(['work_file'], list(media))
        self.assertEqual(['work_audio'], list(audio))
        self.assertNotIn('audio/', media['work_file']['accept'])
        self.assertNotIn('.mp3', media['work_file']['accept'])

    def test_the_imager_domains_both_keep_the_work_image(self):
        self.assertIn('work_image', self._ids('imager', 'image'))
        self.assertIn('work_image', self._ids('imager', 'video'))

    def test_no_domain_means_no_filter(self):
        self.assertEqual({'work_audio', 'work_file'}, set(self._ids('enhancer', None)))
        self.assertEqual(set(self._ids('enhancer', None)), set(self._ids('enhancer', '')))


class MatchStatusLineOfTheV4CardTest(TestCase):
    """The input-matching status line (« N model(s) disabled by … — ✕ to get them back »).

    Measured 2026-09-30 on the composer: `WamaInputMatch` disabled 5 of 7 models when a melody
    was attached, but the sentence explaining WHY stayed invisible — the v4 card rendered it
    with `d-none` (display:none !important), which the brick never lifts (it resets
    `style.display`). Same rule as v3: the card renders it only with a REFERENCE port; apps with a
    work port only carry their own under the model select, and a second one would duplicate the id.
    """

    def _render(self, app, **extra):
        from django.template.loader import render_to_string
        return render_to_string('common/_new_item_card_v4.html', {
            'app_id': app, 'file_input_id': 'f', 'drop_zone_id': 'z', **extra})

    def test_with_a_reference_port_the_line_is_rendered_and_can_be_shown(self):
        # Un modèle qui déclare une RÉFÉRENCE (image de style) ouvre le port ; le composer, qui
        # servait d'exemple, n'en a plus depuis le 2026-10-03 (cover = ports de TRAVAIL) et
        # déclare sa ligne (`match_status_id`, cas couvert par le 3ᵉ test).
        from wama.model_manager.models import AIModel
        AIModel.objects.create(model_key='imager:style', name='style', model_type='diffusion',
                               source='imager', vram_gb=1.0, is_available=True,
                               capabilities={'task': 'text-to-image', 'inputs_required': ['prompt'],
                                             'inputs_optional': ['reference_image']})
        html = self._render('imager', reference_input_id='refInput')
        start = html.index('id="inputMatchStatus"')
        tag = html[html.rindex('<small', 0, start):html.index('>', start)]
        self.assertNotIn('d-none', tag, 'a d-none class cannot be lifted by style.display')
        self.assertIn('display:none', tag)

    def test_without_a_reference_port_the_card_leaves_the_line_to_the_page(self):
        self.assertNotIn('id="inputMatchStatus"', self._render('anonymizer'))

    def test_a_declared_status_id_is_always_rendered(self):
        self.assertIn('id="imgMatchStatus"', self._render('anonymizer', match_status_id='imgMatchStatus'))


class PortAcceptKeepsEveryNatureTest(TestCase):
    """A port's `accept` is what the app DECLARES for the port's natures (2026-09-29).

    Two defects this guards: `input_slots` only knew `image`/`video`/`audio`, so the reader's
    port (`document` + `image`) rendered `image/*` and its v4 card would have refused PDFs; and
    the first fix took the extensions from the REGISTRY, offering files the upload view then
    refuses (`accepts_file` checks `input_extensions`). One rule now, `accept_for_types`, read
    by the v4 card and by the generator (`templates_gen.render_index`).
    ⚠ LOCAL witness entries for the fallbacks, the real catalogue for the declaration guard.
    """

    APP = 'app_accept_witness'

    def _catalog(self, *input_types, **extra):
        from unittest.mock import patch
        from wama.common.app_registry import APP_CATALOG
        entry = {'label': 'Witness', 'input_types': input_types, 'output_types': ('txt',), **extra}
        return patch.dict(APP_CATALOG, {self.APP: entry})

    def test_the_declaration_restricts_the_offer_to_the_port_natures(self):
        from wama.common.app_registry import accept_for_types
        accept = accept_for_types(('.pdf', '.png', '.mp3'), ['document', 'image']).split(',')
        self.assertEqual(['.pdf', '.png'], accept, 'declared ∩ natures, nothing else')

    def test_a_nature_the_app_does_not_enumerate_falls_back_to_the_nature(self):
        """The composer's melody: audio, while its `input_extensions` are text only."""
        from wama.common.app_registry import accept_for_types
        self.assertEqual('audio/*', accept_for_types(('.txt',), ['audio']))
        without = accept_for_types((), ['document', 'image']).split(',')
        self.assertIn('image/*', without)
        self.assertIn('.pdf', without)
        self.assertIn('.zip', accept_for_types((), ['archive']).split(','))

    def test_no_known_nature_still_accepts_everything(self):
        from wama.common.app_registry import accept_for_types
        self.assertEqual('*/*', accept_for_types((), []))
        self.assertEqual('*/*', accept_for_types(('.txt',), ['prompt']))

    def test_the_server_takes_by_a_port_exactly_what_the_card_offers_for_it(self):
        """`port_takes` reads the `port_accept` list: a cited extension, or the MIME family of the
        file's nature (the composer's melody), and anything when the port names no nature."""
        from wama.common.app_registry import port_takes
        with self._catalog('document', input_extensions=('.txt',)):
            self.assertTrue(port_takes(self.APP, ['document'], 'notes.txt'))
            self.assertFalse(port_takes(self.APP, ['document'], 'notes.pdf'),
                             'declared extensions restrict the offer')
            self.assertTrue(port_takes(self.APP, ['audio'], 'melody.mp3'),
                            'a nature the app does not enumerate falls back to its family')
            self.assertFalse(port_takes(self.APP, ['audio'], 'melody.png'))
            self.assertTrue(port_takes(self.APP, ['prompt'], 'anything.bin'))

    def test_the_v4_card_of_a_document_app_accepts_pdf(self):
        from wama.common.templatetags import wama_actions
        with self._catalog('document', input_extensions=('.pdf', '.docx')):
            slots = wama_actions.input_slots(self.APP)
        work = [s for s in slots if s['group'] == 'travail']
        self.assertTrue(work, slots)
        self.assertEqual(['.pdf', '.docx'], work[0]['accept'].split(','))

    def test_no_v4_card_offers_a_format_missing_from_its_app_extensions(self):
        """The v3 guard (`test_la_card_n_offre_rien_que_l_app_ne_declare`) reads v3 includes
        only: nothing covered the v4 card, whose `accept` is computed. Measured on every real
        app, whether or not it is on v4 yet — the port it WILL get is the one computed here."""
        from wama.common.app_registry import APP_CATALOG, app_result_ports, category_of_path
        from wama.common.services.result_evaluation import evaluation_spec
        from wama.common.templatetags import wama_actions
        measured = 0
        for app, spec in sorted(APP_CATALOG.items()):
            declared = {e.lower() for e in spec.get('input_extensions') or ()}
            if spec.get('generated_from') or not declared:
                continue
            # A RESULT port is read by the evaluation: its declaration is the evaluation's.
            result_ids = {p['id'] for p in app_result_ports(app)}
            evaluation = evaluation_spec(app)
            read_back = {e.lower() for e in (evaluation.reference_extensions if evaluation else ())}
            for slot in wama_actions.input_slots(app):
                if slot['group'] != 'travail':
                    continue
                own = read_back if slot['id'] in result_ids else declared
                for token in filter(None, slot['accept'].split(',')):
                    with self.subTest(app=app, port=slot['id'], token=token):
                        if token.endswith('/*'):
                            family = token[:-2]
                            self.assertFalse(any(category_of_path('x' + e) == family
                                                 for e in own),
                                             'a family is only the fallback of an undeclared nature')
                        else:
                            self.assertIn(token, own)
                        measured += 1
        self.assertGreater(measured, 20, 'the guard measured almost nothing')


class InputCardSaysWhereSettingsLiveTest(TestCase):
    """« Réglages : volet de droite » is written by the COMMON input card, never by an app.

    Decision of 2026-09-28 (CARD_DESIGN §11.11 Étape 3, rule 2): the card carries the INPUTS, the
    right panel and the ⚙ modal carry the SETTINGS — and the user is told so, in the same words on
    every app. In simplified mode the panel is hidden, so the sentence points to the item's ⚙.
    """

    PHRASE = 'Réglages : <span data-wama-panel-where="right">volet de droite</span>'

    def test_the_card_that_launches_says_it_and_the_one_that_files_does_not(self):
        """2026-12-30 — the card of the media library files a document and launches nothing : its page now has a
        panel (the record of an element), where the sentence would send to settings that do not exist."""
        from django.template.loader import render_to_string
        cards = {template: render_to_string(template, {'app_id': 'describer', 'drop_zone_id': 'z', 'file_input_id': 'f',
                                                       'collapsible': True, 'formats_label': 'x'})
                 for template in ('common/_new_item_card.html', 'common/_new_item_card_v4.html')}
        html = cards['common/_new_item_card_v4.html']
        self.assertIn(self.PHRASE, html)
        # The simplified mode is retired (2026-10-27): a folded panel is the only other case.
        self.assertIn('wama-settings-hint--collapsed', html)
        self.assertNotIn('wama-settings-hint--simple', html)
        self.assertNotIn('wama-settings-hint', cards['common/_new_item_card.html'])

    def test_no_app_writes_it_by_hand(self):
        from pathlib import Path
        from django.conf import settings
        base = Path(settings.BASE_DIR)
        offenders = [str(p.relative_to(base)) for root in ('wama', 'wama_lab', 'wama_data')
                     for p in (base / root).rglob('templates/**/*.html')
                     if p.name != '_settings_hint.html'
                     and 'Réglages : volet de droite' in re.sub('<[^>]+>', '', p.read_text(encoding='utf-8', errors='replace'))]
        self.assertEqual([], offenders, 'the sentence belongs to common/_settings_hint.html only')


class EntryFormComesFromThePortsTest(TestCase):
    """La FORME D'ENTRÉE d'une card se DÉDUIT de l'obligation de ses ports (2026-10-19, décision de
    Fabien « par port ») — `app_registry.entry_form`, rendue par `input_slots` et lue par la card v4
    au lieu des littéraux de page `depot_cree` / `show_prompt`.

    Les ports ci-dessous sont ceux que l'inventaire rendait le 2026-10-19 sur le catalogue RÉEL
    (relevé `app_input_ports` + `app_own_input_ports` des dix apps) ; la forme attendue est celle que
    leurs pages écrivaient à la main ce jour-là."""

    @staticmethod
    def _port(port_id, group, required=None, one_of=None):
        port = {'id': port_id, 'label': port_id, 'group': group,
                'types': ['prompt'] if group == 'prompt' else ['image'], 'multi': False}
        if required is not None:
            port.update(required=required, one_of=one_of or [])
        return port

    def _form(self, *ports):
        from wama.common.app_registry import entry_form
        e = entry_form(list(ports))
        return ('mixed' if e['work_suffices'] and e['prompt'] else 'drop' if e['work_suffices']
                else 'attach'), e

    def test_the_needs_are_the_obligation_one_group_per_requirement(self):
        """`needs` (2026-11-25, geste explicite) : ce qui active « Ajouter » et « Lancer » — un groupe
        par exigence, au moins un port rempli par groupe ; l'« un OU l'autre » dans les deux sens."""
        p = self._port
        self.assertEqual([['work_audio'], ['work_image', 'work_object3d']], self._form(
            p('prompt', 'prompt', False), p('work_audio', 'travail', True),
            p('work_image', 'travail', False, ['work_object3d']),
            p('work_object3d', 'travail', False, ['work_image']))[1]['needs'])
        self.assertEqual([['prompt', 'work_file']], self._form(
            p('prompt', 'prompt', False), p('work_file', 'travail', False, ['prompt']))[1]['needs'])
        self.assertEqual([['work']], self._form(p('work', 'travail'))[1]['needs'],
                         'sans obligation déclarée : l’entrée principale')

    def test_an_app_without_any_port_needs_nothing_and_says_so(self):
        """2026-12-26 (la modélisation de personnages) : sans aucun port, l'élément se décrit par ses
        seuls réglages — rien n'active « Ajouter », rien n'est « à fournir ». Contre-épreuve : un seul
        port facultatif suffit à ce que la forme ne le dise plus."""
        _form, entry = self._form()
        self.assertTrue(entry['settings_only'])
        self.assertEqual(([], [], ''), (entry['needs'], entry['creating'], entry['prompt']))
        for port in (self._port('prompt', 'prompt', False), self._port('work', 'travail'),
                     self._port('reference_style', 'reference', False)):
            self.assertFalse(self._form(port)[1]['settings_only'], port['id'])
        # `settings_suffice` (2026-12-28) : un port de travail FACULTATIF crée lui aussi l'élément, sans
        # être exigé ; un port exigé, ou l'un OU l'autre, l'exige toujours.
        optional = self._form(self._port('work_image', 'travail', False))[1]
        self.assertEqual((True, [], ['work_image'], True), (entry['settings_suffice'], optional['needs'],
                                                            optional['creating'], optional['settings_suffice']))
        for ports in ([self._port('work_image', 'travail', True)], [self._port('work', 'travail')],
                      [self._port('prompt', 'prompt', False), self._port('work_file', 'travail', False, ['prompt'])]):
            self.assertFalse(self._form(*ports)[1]['settings_suffice'], ports)

    def test_only_stating_no_input_closes_the_door_to_every_file(self):
        """`accepts_file` : une app qui DÉCLARE n'avoir aucune entrée refuse tout fichier ; une app
        qui n'a rien déclaré garde le comportement d'avant (tout passe)."""
        from unittest import mock
        from wama.common import app_registry
        for entry, taken in (({'input_types': []}, False), ({}, True), ({'input_types': ['image']}, True)):
            with mock.patch.dict(app_registry.APP_CATALOG, {'zz_app': entry}):
                self.assertEqual(taken, app_registry.accepts_file('zz_app', 'x.png'), entry)

    def test_a_required_instruction_gives_way_to_the_matter_not_to_a_reference(self):
        """2026-12-25 : une image, un morceau ou des paroles donnés sans consigne suffisent aux boutons
        — ce qu'acceptent les vues de dépôt. Ni une référence, ni un port de travail exigé pour
        lui-même n'y remplacent la consigne ; la forme de la card, elle, ne bouge pas."""
        p = self._port
        form, entry = self._form(p('prompt', 'prompt', True), p('work_image', 'travail', False),
                                 p('reference_style', 'reference', False))
        self.assertEqual([['prompt', 'work_image']], entry['needs'])
        self.assertEqual(('attach', ['prompt']), (form, entry['creating']))
        self.assertEqual([['prompt'], ['work_image']], self._form(
            p('prompt', 'prompt', True), p('work_image', 'travail', True))[1]['needs'])

    def test_the_ten_apps_get_the_form_their_pages_wrote_by_hand(self):
        p = self._port
        cases = {
            # anonymizer : la consigne (concept SAM3) est facultative — un RÉGLAGE du volet
            'anonymizer': ('drop', [p('prompt', 'prompt', False), p('work_file', 'travail', True)]),
            'converter': ('drop', [p('work', 'travail')]),                 # aucun modèle déclarant
            'describer': ('drop', [p('work_file', 'travail', True)]),
            'reader': ('drop', [p('work_file', 'travail', True)]),
            'enhancer': ('drop', [p('work_audio', 'travail', False, ['work_file']),
                                  p('work_file', 'travail', False, ['work_audio'])]),
            'transcriber': ('drop', [p('work_audio', 'travail', True),
                                     p('work_result', 'travail', False)]),
            'imager': ('attach', [p('prompt', 'prompt', True), p('work_image', 'travail', False)]),
            'avatarizer': ('attach', [p('prompt', 'prompt', False), p('work_audio', 'travail', True),
                                      p('work_image', 'travail', False, ['work_object3d']),
                                      p('work_object3d', 'travail', False, ['work_image'])]),
            'composer': ('attach', [p('prompt', 'prompt', True), p('work_audio', 'travail', False),
                                    p('work_score', 'travail', False)]),
            'synthesizer': ('mixed', [p('work_file', 'travail', False, ['prompt']),
                                      p('prompt', 'prompt', True),
                                      p('reference_voice', 'reference', False)]),
        }
        for app, (expected, ports) in cases.items():
            with self.subTest(app=app):
                self.assertEqual(expected, self._form(*ports)[0])

    def test_a_prompt_that_does_not_suffice_on_a_dropping_card_is_not_on_the_card(self):
        form, entry = self._form(self._port('prompt', 'prompt', False),
                                 self._port('work_file', 'travail', True))
        self.assertEqual(('drop', ''), (form, entry['prompt']))

    def test_a_reference_never_creates_an_element(self):
        _form, entry = self._form(self._port('prompt', 'prompt'),
                                  self._port('reference_document', 'reference'))
        self.assertEqual(['prompt'], entry['creating'])

    def test_without_any_declared_obligation_the_first_entry_is_required(self):
        """Repli (converter, app née d'un manifeste, base sans catalogue) : l'ordre des ports suit
        la priorité d'`input_types` — l'imager déclare la consigne d'abord."""
        self.assertEqual('attach', self._form(self._port('prompt', 'prompt'),
                                              self._port('work', 'travail'))[0])
        self.assertEqual('drop', self._form(self._port('work', 'travail'),
                                            self._port('prompt', 'prompt'))[0])

    def test_the_v4_card_renders_the_form_of_its_ports(self):
        """Bout en bout, sur la card commune : modèles simulés comme au catalogue (composer : la
        consigne exigée par tous, le morceau à reprendre par un seul)."""
        from django.template.loader import render_to_string
        from wama.model_manager.models import AIModel
        for key, inputs in (('melody', {'inputs_required': ['prompt'],
                                        'inputs_optional': ['work_audio']}),
                            ('text', {'inputs_required': ['prompt']})):
            AIModel.objects.create(model_key=f'composer:{key}', name=key, model_type='music',
                                   source='composer', is_available=True, is_downloaded=True,
                                   capabilities={'task': 'text-to-audio', **inputs})
        html = render_to_string('common/_new_item_card_v4.html', {
            'app_id': 'composer', 'drop_zone_id': 'z', 'file_input_id': 'f',
            'prompt_input_id': 'composerPrompt'})
        self.assertIn('data-wama-depot="attache"', html)
        self.assertIn('id="composerPrompt"', html, 'la consigne suffit : la card la porte')
        describer = render_to_string('common/_new_item_card_v4.html', {
            'app_id': 'describer', 'drop_zone_id': 'z', 'file_input_id': 'f',
            'prompt_input_id': 'describerPrompt'})
        # Geste explicite (Fabien, 2026-11-25) : même là où le port de travail suffit, le dépôt JOINT
        # — la card porte « Ajouter à la file » (câblé par sa voie d'import) et « Lancer » (sa
        # route ▶), et l'obligation qui les active.
        self.assertIn('data-wama-depot="attache"', describer, 'un dépôt ne crée plus rien')
        self.assertNotIn('data-wama-depot="cree"', describer + html)
        self.assertIn('data-entry-add="import"', describer)
        self.assertIn('data-entry-launch', describer)
        self.assertIn('data-start-url="/describer/', describer)
        self.assertIn('data-wama-needs="[[&quot;', describer)
        self.assertNotIn('id="describerPrompt"', describer, 'la consigne non suffisante reste un réglage')

    def test_no_page_writes_the_entry_form_by_hand(self):
        """Les littéraux `depot_cree` / `show_prompt` ne sont plus lus par aucune card commune : une
        page qui les passerait encore ferait croire qu'elle décide (jumelles exclues : régénérées).
        Les deux cards, la v3 comprise (2026-10-20, `REMOVAL_LEDGER` R155) — gabarits communs aussi."""
        import re
        from pathlib import Path
        from django.conf import settings
        from wama.common.app_registry import APP_CATALOG
        base = Path(settings.BASE_DIR)
        dirs = [base / 'wama' / 'common' / 'templates']
        for app, spec in APP_CATALOG.items():
            if spec.get('generated_from') or spec.get('sandbox'):
                continue
            dirs += [base / root / app / 'templates' for root in ('wama', 'wama_lab', 'wama_data')]
        offenders = []
        for folder in dirs:
            for page in folder.rglob('*.html'):
                for line in page.read_text(encoding='utf-8', errors='replace').splitlines():
                    if (re.search(r"_new_item_card(_v4)?\.html' with", line)
                            and re.search(r'\b(depot_cree|show_prompt)\s*=', line)):
                        offenders.append(str(page.relative_to(base)))
        self.assertEqual([], offenders)

    def test_the_v3_card_no_longer_takes_the_entry_form_from_its_caller(self):
        """La v3 ne sert plus que la médiathèque, où le dépôt crée : les littéraux qui la faisaient
        « attache » ou lui posaient une consigne sont RETIRÉS (R155) — passés, ils ne changent rien."""
        from django.template.loader import render_to_string
        context = {'drop_zone_id': 'z', 'file_input_id': 'f',
                   'depot_cree': False, 'show_prompt': True, 'prompt_input_id': 'legacyPrompt'}
        html = render_to_string('common/_new_item_card.html', context)
        self.assertIn('data-wama-depot="cree"', html)
        self.assertNotIn('legacyPrompt', html)


class PipelineStageOpensNoPortTest(TestCase):
    """Une ÉTAPE INTERNE de la chaîne d'une app n'ouvre pas de port d'entrée (2026-09-29).

    CodeFormer restaure les images que MuseTalk produit ; il déclarait `inputs_required:
    ['work_file']`, vrai pour lui, et l'union des modèles de l'avatarizer ouvrait donc un faux
    port « Fichier de travail », dans la card comme dans le studio (question de Fabien : « je ne
    vois pas le rapport avec codeformer pour les ports d'entrée »). La capacité `pipeline_stage`
    le dit : ses entrées sont produites par la chaîne."""

    def _model(self, key, inputs, **caps):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(
            model_key=f'avatarizer:{key}', name=key, model_type='vision', source='avatarizer',
            is_available=True, is_downloaded=True,
            capabilities={'task': 'lip-sync', 'inputs_required': inputs, **caps})

    def test_a_stage_model_opens_no_port(self):
        from wama.common.app_registry import app_input_ports
        self._model('entry', ['work_image', 'work_audio'])
        self._model('stage', ['work_file'], pipeline_stage=True)
        self.assertEqual(['work_audio', 'work_image'], [p['id'] for p in app_input_ports('avatarizer')])

    def test_without_the_flag_the_same_model_opens_its_port(self):
        """Contre-épreuve : c'est bien le drapeau qui ferme le port, pas autre chose."""
        from wama.common.app_registry import app_input_ports
        self._model('entry', ['work_image', 'work_audio'])
        self._model('stage', ['work_file'])
        self.assertIn('work_file', [p['id'] for p in app_input_ports('avatarizer')])

    def test_the_capability_is_in_the_canonical_vocabulary(self):
        from wama.common.utils.model_capabilities import is_canonical_key
        self.assertTrue(is_canonical_key('pipeline_stage'))


class AlternativeRequirementsTest(TestCase):
    """« L'un OU l'autre » (2026-09-30) : chaque modèle exige UN jeton de plus que le tronc commun.

    Cas réel : l'avatarizer — MuseTalk exige `work_image` + `work_audio`, TalkingHead
    `work_object3d` + `work_audio`. L'intersection seule rendait les deux ports d'avatar
    facultatifs ; la card ne pouvait pas dire qu'il en manquait un."""

    def _model(self, key, inputs):
        from wama.model_manager.models import AIModel
        AIModel.objects.create(
            model_key=f'avatarizer:{key}', name=key, model_type='lipsync', source='avatarizer',
            is_available=True, is_downloaded=True,
            capabilities={'task': 'lip-sync', 'inputs_required': inputs})

    def _ports(self):
        from wama.common.app_registry import app_input_ports
        return {p['id']: p for p in app_input_ports('avatarizer')}

    def test_each_model_s_extra_token_forms_one_group(self):
        self._model('photo', ['work_image', 'work_audio'])
        self._model('three_d', ['work_object3d', 'work_audio'])
        ports = self._ports()
        self.assertTrue(ports['work_audio']['required'])
        self.assertEqual([], ports['work_audio']['one_of'])
        self.assertFalse(ports['work_image']['required'])
        self.assertEqual(['work_object3d'], ports['work_image']['one_of'])
        self.assertEqual(['work_image'], ports['work_object3d']['one_of'])
        self.assertEqual(['3d'], ports['work_object3d']['types'],
                         "la nature vient de l'app (input_types) — pas un repli sur toutes")

    def test_a_model_that_needs_nothing_more_breaks_the_group(self):
        """Contre-épreuve : si un modèle se contente du tronc commun, aucun autre port n'est dû."""
        self._model('photo', ['work_image', 'work_audio'])
        self._model('voice_only', ['work_audio'])
        self.assertEqual([], self._ports()['work_image']['one_of'])

    def test_the_card_labels_the_group_and_marks_its_first_port(self):
        from wama.common.templatetags.wama_actions import input_slots
        self._model('photo', ['work_image', 'work_audio'])
        self._model('three_d', ['work_object3d', 'work_audio'])
        slots = {s['id']: s for s in input_slots('avatarizer')}
        self.assertEqual(['Objet 3D de travail'], slots['work_image']['one_of'])
        self.assertTrue(slots['work_image']['one_of_first'])
        self.assertFalse(slots['work_object3d']['one_of_first'], 'un seul port du groupe est rempli')

    def test_the_studio_node_carries_the_obligation_of_each_port(self):
        """INVERSÉ le 2026-10-19 (décision de Fabien « par port ») — ce test exigeait depuis le
        30/09 que le nœud du Studio n'en porte RIEN. L'obligation voyage avec chaque port dans
        l'inventaire commun, donc dans la facette `ports` du manifeste : la card, le Studio et le
        générateur en déduisent la même forme d'entrée (`app_registry.entry_form`)."""
        from wama.common.app_registry import studio_node_ports
        self._model('photo', ['work_image', 'work_audio'])
        self._model('three_d', ['work_object3d', 'work_audio'])
        node = {p['id']: p for p in studio_node_ports('avatarizer')['inputs']}
        self.assertTrue(node['work_audio']['required'])
        self.assertEqual(['work_object3d'], node['work_image']['one_of'])
        self.assertEqual(['work_image'], node['work_object3d']['one_of'])


class ObligationDesSlotsVientDesModelesTest(TestCase):
    """Un slot ne s'annonce « requis » que si TOUS les modèles retenus l'exigent.

    Défaut mesuré au navigateur le 2026-09-11 sur la card v4 de l'imager : l'onglet affichait
    « Image de travail **requis** » alors que `work_image` n'est exigé que par 2 de ses 12
    modèles — les 10 autres génèrent depuis le seul prompt. `input_slots` déduisait
    l'obligation du GROUPE (`required = (group == 'travail')`), donc tout port de travail
    était annoncé requis. C'est un mensonge d'interface : l'utilisateur d'un modèle
    texte→image se serait cru bloqué faute d'image.

    ⚠ Les entrées sont SIMULÉES, pas lues du catalogue : en base de test il n'y a aucun
    `AIModel`, donc l'union serait vide, le repli s'appliquerait et la garde passerait sans
    rien mesurer. Un test qui ne peut pas échouer ne garde rien.
    """

    def _slots(self, ports_union, app='imager'):
        # ⚠ On patche `app_registry.app_input_ports`, PAS l'attribut du module de tags :
        # `input_slots` l'importe DEPUIS `app_registry` au moment de l'appel, et
        # `studio_node_ports` la lit au même endroit — patcher la source fait donc dériver les
        # deux du même faux catalogue, ce qui est précisément la situation à mesurer.
        from unittest.mock import patch
        from wama.common.templatetags import wama_actions
        with patch('wama.common.app_registry.app_input_ports', return_value=ports_union):
            return {s['id']: s for s in wama_actions.input_slots(app)}

    def _port(self, pid, requis, groupe='travail'):
        return {'id': pid, 'label': pid, 'group': groupe, 'types': ['image'],
                'multi': True, 'required': requis, 'description': 'texte'}

    def test_un_port_de_travail_OPTIONNEL_n_est_pas_annonce_requis(self):
        slots = self._slots([self._port('work_image', False)])
        self.assertIn('work_image', slots, 'le slot attendu n’est pas rendu')
        self.assertFalse(slots['work_image']['required'],
                         'la card annonce « requis » une entrée que les modèles rendent '
                         'facultative — le défaut du 11/09 est revenu')

    def test_un_port_de_travail_REQUIS_par_tous_reste_requis(self):
        slots = self._slots([self._port('work_audio', True)])
        self.assertTrue(slots['work_audio']['required'])

    def test_sans_union_le_critere_de_GROUPE_reprend_la_main(self):
        """Repli : une app sans moteur IA (converter) garde exactement le comportement d'avant —
        son port de travail est requis, faute de modèle pour dire mieux."""
        slots = self._slots([], app='converter')
        self.assertTrue(slots, 'le repli doit rendre les slots, pas rien')
        for s in slots.values():
            if s['group'] == 'travail':
                self.assertTrue(s['required'])

    def test_chaque_slot_porte_le_texte_explicatif_de_son_jeton(self):
        slots = self._slots([self._port('work_image', False)])
        self.assertEqual('texte', slots['work_image']['description'])


class LaCardDIT_A_QuoiSertChaqueEntreeTest(TestCase):
    """La tuile d'un port affiche le texte du JETON, pas un littéral d'app.

    Demande Fabien (2026-09-10) : *« il faut peut-être ajouter un petit texte explicatif sur ce
    à quoi va servir chaque entrée en fonction des capacités du modèle. Ça finirait de lever
    l'ambiguïté. »* C'est ce qu'un jeton NOMMÉ permet et qu'une catégorie travail/référence ne
    permet pas : deux onglets « Image » ne se distinguent pas par leur type.

    Défaut mesuré avant : la card v4 de l'imager affichait « **Image de référence**, ou fichier
    de prompts .txt/.csv (batch) » — un `formats_label` écrit à la main, devenu faux sur les
    DEUX points depuis que ses ports viennent des modèles (c'est un port de TRAVAIL, et le lot
    a sa propre barre).
    """

    def _rendu(self, app):
        from django.template.loader import render_to_string
        return render_to_string('common/_new_item_card_v4.html', {
            'app_id': app, 'collapsible': True,
            'prompt_input_id': 'p', 'file_input_id': 'f', 'drop_zone_id': 'z',
            'formats_label': 'LITTERAL_DE_REPLI', 'reference_input_id': 'r',
        })

    def test_le_texte_du_jeton_PRIME_sur_le_litteral_de_l_app(self):
        from unittest.mock import patch
        from wama.common.utils.app_modes import INPUT_TYPES

        port = {'id': 'work_image', 'label': 'Image de travail', 'group': 'travail',
                'types': ['image'], 'multi': True, 'required': False,
                'description': INPUT_TYPES['work_image']['description']}
        with patch('wama.common.app_registry.app_input_ports', return_value=[port]):
            html = self._rendu('imager')
        self.assertIn('à ÉDITER', html,
                      'la tuile n’affiche pas le texte du jeton — le littéral d’app a repris '
                      'la main, et il redeviendra faux au prochain changement de port')
        self.assertNotIn('LITTERAL_DE_REPLI', html)

    def test_le_litteral_reste_le_REPLI_quand_le_jeton_est_muet(self):
        """Une app sans description déclarée garde exactement son ancien affichage."""
        from unittest.mock import patch
        port = {'id': 'work_file', 'label': 'Fichier', 'group': 'travail',
                'types': ['image'], 'multi': True, 'required': True, 'description': ''}
        with patch('wama.common.app_registry.app_input_ports', return_value=[port]):
            html = self._rendu('describer')
        self.assertIn('LITTERAL_DE_REPLI', html)

    def test_le_format_de_LOT_est_etiquete_comme_tel(self):
        """Il décrit un GESTE, pas ce port — le lire comme le format du port était la seconde
        moitié du mensonge de la tuile. Depuis le 2026-09-29 il vit dans l'onglet LOT, qui le
        nomme par lui-même, et plus du tout dans la tuile du port de travail."""
        from unittest.mock import patch
        from django.template.loader import render_to_string
        port = {'id': 'work_file', 'label': 'Fichier', 'group': 'travail',
                'types': ['image'], 'multi': True, 'required': True, 'description': 'texte'}
        with patch('wama.common.app_registry.app_input_ports', return_value=[port]):
            html = render_to_string('common/_new_item_card_v4.html', {
                'app_id': 'imager', 'collapsible': True, 'file_input_id': 'f',
                'drop_zone_id': 'z', 'formats_label': 'x', 'batch_format': 'prompt|modele',
            })
        self.assertIn('prompt|modele', html, 'le format de lot n’est plus rendu du tout')
        lot_pane = html[html.index('data-port-pane="lot"'):]
        work_tile = html[html.index('id="z"'):html.index('data-port-pane="lot"')]
        self.assertIn('prompt|modele', lot_pane, 'le format de lot doit vivre dans l’onglet Lot')
        self.assertNotIn('prompt|modele', work_tile,
                         'le format de lot est encore affiché comme celui du port de travail')


class SeveralWorkPortsTest(TestCase):
    """La card v4 porte PLUSIEURS ports de travail sans collision d'ids (2026-09-29).

    L'avatarizer a deux ports de travail — l'audio à dire et l'image d'avatar. La v4 rendait
    chaque port de travail avec les MÊMES ids (`drop_zone_id`, `file_input_id`) : deux
    dropzones au même id, et `WamaImport` n'en câblait qu'une. Le port PRINCIPAL (le premier)
    garde les ids historiques ; les suivants reçoivent des ids dérivés de leur port.
    """

    AUDIO = {'id': 'work_audio', 'label': 'Audio', 'group': 'travail', 'types': ['audio'],
             'multi': True, 'required': True, 'description': 'audio à dire'}
    IMAGE = {'id': 'work_image', 'label': 'Avatar', 'group': 'travail', 'types': ['image'],
             'multi': False, 'required': True, 'description': 'visage à animer'}

    def _render(self, app, ports):
        from unittest.mock import patch
        from django.template.loader import render_to_string
        with patch('wama.common.app_registry.app_input_ports', return_value=ports):
            return render_to_string('common/_new_item_card_v4.html', {
                'app_id': app, 'file_input_id': 'f', 'drop_zone_id': 'z',
                'folder_input_id': 'd', 'url_input_id': 'u', 'batch_template_url': '/tpl',
            })

    def test_the_primary_port_keeps_the_historical_ids_once(self):
        html = self._render('avatarizer', [self.AUDIO, self.IMAGE])
        for legacy in ('id="z"', 'id="f"', 'id="d"', 'id="u"', 'id="batchTemplateLink"'):
            self.assertEqual(html.count(legacy), 1, f'{legacy} rendu {html.count(legacy)} fois')

    def test_the_secondary_port_gets_ids_derived_from_its_port(self):
        html = self._render('avatarizer', [self.AUDIO, self.IMAGE])
        self.assertIn('id="newItemCard-work_image-input"', html)
        self.assertIn('id="newItemCard-work_image-drop"', html)
        self.assertIn('data-port-input="newItemCard-work_image-input"', html)
        # sa tuile Importer n'appartient à aucune voie d'import : la brique la câble
        self.assertEqual(html.count('data-port-import-self'), 1)

    def test_the_declared_library_nature_reaches_the_pane(self):
        html = self._render('avatarizer', [self.AUDIO, self.IMAGE])
        self.assertIn('data-port-library-prefer="avatar"', html)

    def test_a_single_work_port_renders_as_before(self):
        """Contre-épreuve : les apps à un seul port de travail ne voient aucune différence."""
        port = dict(self.IMAGE, id='work_file', multi=True)
        html = self._render('converter', [port])
        self.assertIn('data-port-input="f"', html)
        self.assertNotIn('newItemCard-work_file', html)
        self.assertNotIn('data-port-library-prefer', html)
        self.assertNotIn('data-port-import-self', html)

    def test_library_nature_for_reads_the_domain_declaration(self):
        from wama.common.utils.app_modes import library_nature_for
        self.assertEqual(library_nature_for('avatarizer', 'work_image'), 'avatar')
        self.assertEqual(library_nature_for('avatarizer', 'work_audio'), '')
        self.assertEqual(library_nature_for('converter', 'work_file'), '')


class JetonDeTransfertDeStyleTest(TestCase):
    """Le vocabulaire de `tasks` doit savoir dire « cette image GUIDE », pas seulement
    « cette image est éditée ».

    Mesuré le 2026-09-10 : `reference_image` était déclaré par ZÉRO modèle du dépôt. Non pas
    parce qu'aucun ne conditionne par une image, mais parce que la dérivation ne savait
    produire que `work_image` — il n'existait aucun jeton pour le transfert de style. Un
    IP-Adapter ou un ControlNet aurait vu son image classée en fichier de TRAVAIL.
    (État de l'art, `INPUT_MODEL_MATCHING §6.2` : diffusers nomme ces rôles séparément —
    `image` l'init transformée, `ip_adapter_image` le style, `control_image` la structure.)

    ⚠ Ces tests appellent la VRAIE fonction. Une première version REJOUAIT la règle en la
    recopiant, parce qu'elle vivait au milieu d'une boucle de découverte de 400 lignes : une
    copie mesure une règle qui peut déjà avoir changé. C'est ce qui a motivé l'extraction de
    `derive_inputs_from_tasks` — tester a rendu le code meilleur, pas l'inverse.
    """

    def _derive(self, tasks, is_video=False):
        from wama.common.utils.model_capabilities import derive_inputs_from_tasks
        return derive_inputs_from_tasks(tasks, is_video=is_video)

    def test_model_registry_APPELLE_la_brique_au_lieu_de_porter_la_regle(self):
        """Sans ça, la règle pourrait revenir vivre dans la boucle — et ces tests mesureraient
        une fonction que plus personne n'appelle."""
        from pathlib import Path
        import wama
        src = (Path(wama.__file__).parent / 'model_manager' / 'services'
               / 'model_registry.py').read_text(encoding='utf-8')
        self.assertIn('derive_inputs_from_tasks(_mode', src,
                      'la découverte de modèles ne passe plus par la brique')
        self.assertNotIn("_genere = _tasks", src,
                         'la règle est revenue vivre dans la boucle de découverte')

    def test_la_decouverte_imager_S_EXECUTE_et_porte_tous_les_metiers(self):
        """La garde ci-dessus lit le TEXTE ; celle-ci EXÉCUTE la découverte.

        ⚠ Elle existe parce que la garde textuelle a validé l'extraction du 11/09 tout en
        laissant passer une référence survivante : `_tasks` cité l. 584 sans plus rien qui le
        définisse. `NameError` à CHAQUE synchro du catalogue — 40 échecs mesurés dans le log
        Celery sur la seule journée du 12/09, le catalogue figé depuis le matin — et aucun
        test rouge, parce qu'aucun test ne faisait TOURNER cette boucle.

        *Un test qui lit la source atteste une forme ; seul un test qui exécute atteste un
        comportement.* On instancie un objet NEUF (le registre est un singleton — le partager
        avec les autres tests mélangerait leurs découvertes) et on exige que la branche
        produise ses modèles avec TOUS leurs métiers (LTX déclare `t2v+i2v` : deux tâches).
        """
        from wama.model_manager.services.model_registry import ModelRegistry
        registre = object.__new__(ModelRegistry)      # hors singleton, sans `__init__`
        registre._models = {}
        registre.discovery_errors = []
        registre._discover_imager_models()             # un NameError lève ICI

        imager = {k: v for k, v in registre._models.items() if k.startswith('imager:')}
        self.assertTrue(imager, 'la découverte imager ne produit plus aucun modèle')
        for cle, info in imager.items():
            taches = (info.capabilities or {}).get('tasks')
            self.assertTrue(taches, f'{cle} : `tasks` absent — les métiers ne sont plus portés')
            self.assertEqual(taches[0], info.capabilities['task'],
                             f'{cle} : le métier principal doit ouvrir la liste')
        multi = [k for k, v in imager.items() if len(v.capabilities.get('tasks', [])) > 1]
        self.assertTrue(multi, "aucun modèle à PLUSIEURS métiers — c'est pourtant le cas mesuré "
                               "(LTX : t2v+i2v), donc les jetons ne sont plus lus")

    def test_style_ajoute_une_reference_OPTIONNELLE(self):
        d = self._derive('t2i+style')
        self.assertEqual('text-to-image', d['task'],
                         'le style n’est pas une tâche de génération : le modèle reste t2i')
        self.assertEqual(['prompt'], d['inputs_required'])
        self.assertEqual(['reference_image'], d['inputs_optional'])

    def test_style_n_impose_JAMAIS_une_image_de_travail(self):
        """Le piège qu'écarte `_genere` : sans lui, `{t2i, style} <= {i2v, edit, i2i}` est faux
        et la branche `work_image` se déclencherait de travers."""
        d = self._derive('t2i+style')
        self.assertNotIn('work_image', d['inputs_required'])
        self.assertNotIn('work_image', d['inputs_optional'])

    def test_un_modele_qui_EDITE_et_stylise_declare_les_DEUX_entrees(self):
        d = self._derive('t2i+i2i+style')
        self.assertIn('work_image', d['inputs_optional'], 'l’image à éditer')
        self.assertIn('reference_image', d['inputs_optional'], 'l’image qui guide')

    def test_sans_style_rien_ne_change(self):
        """Non-régression du parc : les 12 modèles de l'imager passent par ces mêmes lignes."""
        # `tokens` (2026-09-12) : les jetons reconnus, triés — la clé que la boucle de découverte
        # lisait sous le nom `_tasks` et que l'extraction avait laissée pendante.
        self.assertEqual({'task': 'text-to-image', 'inputs_required': ['prompt'],
                          'inputs_optional': [], 'tokens': ['t2i']}, self._derive('t2i'))
        self.assertEqual({'task': 'image-to-image', 'inputs_required': ['prompt', 'work_image'],
                          'inputs_optional': [], 'tokens': ['edit']}, self._derive('edit'))
        self.assertEqual({'task': 'text-to-image', 'inputs_required': ['prompt'],
                          'inputs_optional': ['work_image'], 'tokens': ['i2i', 't2i']},
                         self._derive('t2i+i2i'))
        self.assertEqual({'task': 'text-to-video', 'inputs_required': ['prompt'],
                          'inputs_optional': ['work_image'], 'tokens': ['i2v', 't2v']},
                         self._derive('t2v+i2v', is_video=True))


class StandaloneMechanismsAreNotDeadCodeTest(TestCase):
    """
    « Sans consommateur » recouvrait TROIS natures — remarque de Fabien, 2026-09-19 : *« ce sont
    des intentions, pas du code mort, et elles sont normalement consignées. Il ne faut pas les
    considérer comme mortes si elles ne le sont pas. »*

    Mesuré ce jour-là, la carte accusait quatre briques : `dev_tools` (faux positif de mesure —
    importé sous la forme que le détecteur rate, corrigé à la source), `bench` et `mcp_server`
    (POINTS D'ENTRÉE : leur seul appelant est leur propre commande, déclarée en annexe donc
    exclue du comptage) et `qc` (INTENTION consignée, ROADMAP §16.5). Le champ `standalone` dit
    laquelle des deux dernières natures s'applique, et la carte les sort des morts.

    ⚠ Ces tests existent pour que le champ ne devienne pas une TRAPPE À SILENCE : il ne doit
    couvrir qu'une brique réellement sans consommateur, et toujours avec une raison écrite.
    """

    def _mechanisms(self):
        from wama.common.mecanismes import MECHANISMS
        return MECHANISMS

    def test_a_standalone_reason_is_never_empty(self):
        for m in self._mechanisms():
            if m.standalone:
                with self.subTest(mechanism=m.key):
                    self.assertGreater(len(m.standalone.strip()), 40,
                                       "une raison d'autonomie se RÉDIGE — sinon c'est un silence")

    def test_a_mechanism_with_consumers_is_not_declared_standalone(self):
        """La trappe à éviter : masquer une brique morte en la déclarant « autonome » alors
        qu'elle a des consommateurs (ou, pire, la déclarer pour ne plus la voir)."""
        from pathlib import Path

        from django.conf import settings
        from wama.common.services.mecanismes_scan import consumers, load_sources
        base = Path(settings.BASE_DIR)
        sources = load_sources(base)
        wrong = [m.key for m in self._mechanisms()
                 if m.standalone and (base / m.home).exists() and consumers(m, sources)]
        self.assertEqual(wrong, [],
                         "déclaré autonome alors qu'il a des consommateurs : retirer `standalone`")

    def test_dev_tools_is_imported_in_a_form_the_scanner_sees(self):
        """Régression précise : `from wama.common.services import dev_tools` ÉCHAPPE au
        détecteur (piège documenté dans `doc_facts`), et faisait passer une brique vivante pour
        morte. La forme `from wama.common.services.dev_tools import …` est celle qui compte."""
        from pathlib import Path

        from django.conf import settings
        from wama.common.mecanismes import MECHANISMS
        from wama.common.services.mecanismes_scan import consumers, load_sources
        base = Path(settings.BASE_DIR)
        dev_tools = next(m for m in MECHANISMS if m.key == 'dev_tools')
        self.assertTrue(consumers(dev_tools, load_sources(base)),
                        "dev_tools doit compter son consommateur (mcp_server)")
        self.assertFalse(dev_tools.standalone,
                         "dev_tools a un consommateur : il ne doit PAS être déclaré autonome")


class DeclaredKeysReachTheCatalogTest(TestCase):
    """Ce qu'une app DÉCLARE doit être TRANSPORTÉ par la découverte — sinon la déclaration est
    lettre morte, en silence.

    POURQUOI CETTE GARDE (2026-09-21, demande de Fabien : « peux-tu régler ce souci »). Trois fois
    en deux jours, une déclaration d'app existait et n'atteignait PAS le catalogue, et chaque fois
    le symptôme a été un chiffre plausible et FAUX :
      * `composition` — les composants n'arrivaient pas, donc les deux pics de la décision A
        n'existaient pour aucun modèle imager ;
      * `quantization` — `imager:ltx-…-distilled-fp8` héritait du pic pleine précision de la ligne
        qui partage son dépôt (24,3 Go), celui qu'elle existe précisément pour éviter ;
      * `base_model` — la LoRA logo annonçait 0,04 Go alors qu'elle exige les 22,2 Go de sa dorsale.

    LA CAUSE EST STRUCTURELLE, pas trois oublis : la construction du `ModelInfo` est une LISTE
    BLANCHE. Toute clé déclarée par une app doit y être nommée, sinon elle reste au seuil — et rien
    ne le dit. *Une liste blanche sans garde transforme chaque ajout en oubli possible.*

    Cette garde est un TEST et non une commande : une carte de dette (`check_model_completeness`)
    se lit, un test ÉCHOUE. C'est ce qu'il faut ici, puisque le défaut était le silence.
    Elle EXÉCUTE la découverte, seule façon de constater le transport (même raison que les gardes
    voisines de ce fichier : un relevé textuel ne verrait pas une clé perdue en cours de route).

    ⚠ AJOUTER UNE CLÉ ICI EST LE COÛT ASSUMÉ d'une déclaration qui voyage. Le tableau ne prétend
    pas couvrir toutes les clés des `model_config` : beaucoup sont LOCALES par nature
    (`cache_dir`, `gen_factor`, `audiocraft_name`, `description_long`…) et n'ont rien à faire au
    catalogue. Il couvre celles dont la chaîne a besoin en aval.
    """

    #: (module de config, nom du dict, clé déclarée, où la trouver dans le `ModelInfo`)
    #: `where` est une fonction pour que le test dise POURQUOI il échoue, pas seulement QUE.
    CONTRATS = (
        ('wama.imager.utils.model_config', 'IMAGER_MODELS', 'composition',
         lambda info: (info.composition or {}).get('components')),
        ('wama.imager.utils.model_config', 'IMAGER_MODELS', 'quantization',
         lambda info: (info.extra_info or {}).get('quantization')),
        ('wama.imager.utils.model_config', 'IMAGER_MODELS', 'base_model',
         lambda info: (info.extra_info or {}).get('base_model')),
        ('wama.composer.utils.model_config', 'COMPOSER_MODELS', 'composition',
         lambda info: (info.composition or {}).get('components')),
        ('wama.synthesizer.utils.model_config', 'SYNTHESIZER_MODELS', 'composition',
         lambda info: (info.composition or {}).get('components')),
        ('wama.synthesizer.utils.model_config', 'SYNTHESIZER_MODELS', 'languages',
         lambda info: (info.capabilities or {}).get('languages')),
    )
    #: Déchecked à exécuter, par préfixe de clé de registre.
    DISCOVERIES = {'imager': '_discover_imager_models', 'composer': '_discover_composer_models',
                   'synthesizer': '_discover_synthesizer_models'}

    def _registry(self):
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = ModelRegistry()
        for method in self.DISCOVERIES.values():
            getattr(registry, method)()
        return registry._models

    def test_every_declared_key_of_the_contract_reaches_the_ModelInfo(self):
        import importlib
        models = self._registry()
        unreached = []
        checked = 0
        for module_name, dict_name, key, where in self.CONTRATS:
            declared = getattr(importlib.import_module(module_name), dict_name)
            source = next(p for p, m in self.DISCOVERIES.items() if p in module_name)
            for model_id, config in declared.items():
                if not config.get(key):
                    continue                       # rien de déclaré : rien à transporter
                info = models.get(f"{source}:{model_id}")
                if info is None:
                    continue                       # non découvert (poids absents) : hors sujet ici
                checked += 1
                if not where(info):
                    unreached.append(f"{source}:{model_id} déclare `{key}` que la découverte "
                                      f"ne transporte pas")
        self.assertEqual(unreached, [], "déclaration(s) restée(s) au seuil de la découverte")
        self.assertGreater(checked, 20,
                           "le contrat ne vérifie plus rien — les déclarations ont disparu des "
                           "`model_config`, ou la découverte n'a rien produit")

    def test_the_guard_would_SEE_a_key_that_stays_at_the_threshold(self):
        """Contre-épreuve : sans elle, ce test ne prouverait pas qu'il sait échouer. On déclare une
        clé sur un modèle réel et on vérifie que la garde la réclame."""
        import importlib
        models = self._registry()
        info = models.get('imager:stable-diffusion-xl')
        self.assertIsNotNone(info, "témoin absent de la découverte")
        witness = ('wama.imager.utils.model_config', 'IMAGER_MODELS', 'pipeline',
                  lambda i: (i.extra_info or {}).get('pipeline'))
        module_name, dict_name, key, where = witness
        declared = getattr(importlib.import_module(module_name), dict_name)
        self.assertTrue(declared['stable-diffusion-xl'].get(key),
                        "le témoin doit être une clé RÉELLEMENT déclarée")
        self.assertFalse(where(info),
                         "`pipeline` est déclaré et NON transporté — c'est exactement le cas que "
                         "la garde doit attraper ; s'il devient transporté, ajoute-le aux CONTRATS")
