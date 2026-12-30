"""Tests des CAPACITÉS AGRÉGATIVES du monde Data au registre des registres.

Doctrine : `WAMA_DATA_WORLD.md §9quinquies` — la MÉTHODE (importer, exporter) est universelle et
s'écrit une fois ; les TYPES qu'elle sait traiter s'AGRÈGENT, comme on ajoute un modèle IA.

⚠ Ce fichier existe surtout pour le RAFRAÎCHISSEUR DES LECTEURS, qui a trois pièges connus et dont
la première version — écrite puis jetée le 2026-08-23 — les avait tous les trois. Un `reload` du
paquet `sources` **vide le registre** au lieu de le recharger : `_register_builtins()` repeuple via
`from . import trip, tabular`, or ces modules sont déjà en cache, donc l'import est un no-op.
Le test `test_le_rafraichissement_ne_VIDE_pas_le_registre` est là pour ça, et rien d'autre.
"""
import unittest

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from wama.common.registries import REGISTRIES, overview


class DeclarationTest(unittest.TestCase):
    """Le monde POUSSE ses registres vers le substrat ; le substrat ne tire jamais."""

    def test_les_trois_registres_du_monde_sont_declares(self):
        for key in ('data_readers', 'data_export_formats', 'data_containers'):
            self.assertIn(key, REGISTRIES, f"{key} absent du registre des registres")

    def test_le_substrat_n_IMPORTE_aucun_monde(self):
        """Les inscrire dans `common/registries_builtin.py` ferait dépendre le substrat du monde —
        le défaut corrigé lors du déport, réintroduit par la porte d'à côté.

        ⚠ L'invariant est l'ABSENCE D'IMPORT, pas l'absence du mot. Première version de ce test :
        elle interdisait la chaîne `wama_data` et échouait sur une PROSE — `source="apps.py:ready()`
        de chaque monde — `wama_data`, `wama_lab.cam_analyzer`…"`, qui est de la documentation et
        ne crée aucune dépendance. Un test qui vérifie un PROXY au lieu de la PROPRIÉTÉ échoue sur
        du correct, et c'est la même erreur que « prendre une trace pour une règle ».
        """
        import ast
        import inspect

        from wama.common import registries_builtin
        arbre = ast.parse(inspect.getsource(registries_builtin))
        importes = set()
        for n in ast.walk(arbre):
            if isinstance(n, ast.Import):
                importes.update(a.name for a in n.names)
            elif isinstance(n, ast.ImportFrom) and n.module:
                importes.add(n.module)
        mondes = [m for m in importes if m.split('.')[0] in ('wama_data', 'wama_lab')]
        self.assertEqual(mondes, [], f"le substrat importe un monde : {mondes}")

    def test_the_dataset_kind_belongs_to_the_registry_that_lists_datasets(self):
        # Le registre d'un kind est celui qui en LISTE les éléments (2026-12-04) : un lecteur de
        # source n'est pas un jeu, et la page des propositions d'un jeu mène au registre des jeux.
        self.assertEqual(['datasets'], [k for k, r in REGISTRIES.items() if r.manifest_kind == 'dataset'])

    def test_les_formats_de_sortie_ne_pointent_AUCUN_kind(self):
        # Et c'est juste : 3 des 7 pages catalogue ne correspondent à aucun kind (relevé du
        # 22/08 en tête de `registries.py`). `manifest_kind` est un LIEN facultatif, pas la clé.
        self.assertEqual(REGISTRIES['data_export_formats'].manifest_kind, '')


class FormatsPageTest(TestCase):
    """One page for the three registries (Fabien, 2026-12-28), and the assistant reads the same list."""

    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_superuser('data_formats', password='x')

    def test_every_format_of_the_three_registries_is_on_the_page_and_in_the_tool(self):
        from wama import tool_api
        self.client.force_login(self.user)
        html = self.client.get(reverse('wama_data:formats_catalog')).content.decode()
        listed = {row['extension'] for row in tool_api.execute_tool('list_data_formats', {}, self.user)['formats']}
        declared = {e for r in REGISTRIES['data_readers'].entries().values() for e in r['extensions']}
        for key in ('data_export_formats', 'data_containers'):
            declared |= {entry['extension'] for entry in REGISTRIES[key].entries().values()}
            self.assertEqual(REGISTRIES[key].count(), len(REGISTRIES[key].entries()))
        self.assertEqual(declared, listed)
        for extension in declared:
            self.assertIn(f'data-id="{extension}"', html)
        for key in ('data_readers', 'data_export_formats', 'data_containers'):
            self.assertEqual('wama_data:formats_catalog', REGISTRIES[key].url_name)
            self.assertIn(f'data-wama-refresh="{key}"', html, 'each registry keeps its own refresh')

    def test_every_file_a_computer_needs_is_offered_as_it_is_in_wama(self):
        """Until 2026-12-30 nothing in the interface gave them : they were taken from the repository."""
        import io
        import zipfile
        from pathlib import Path

        from wama.common.services import sending_computers

        from .relay_kits import KITS
        here = Path(__file__).parent
        self.assertEqual({p.name for p in here.glob('relay*.py')} - {'relay_kits.py'}, {n for kit in KITS.values() for n in kit.files})
        address = reverse('wama_data:relay_kit', args=['lsl'])
        self.assertEqual(403, self.client.post(address).status_code, 'an account is needed : the archive holds a key of it')
        self.client.force_login(self.user)
        html = self.client.get(reverse('wama_data:formats_catalog')).content.decode()
        for key, kit in KITS.items():
            with self.subTest(kit=key):
                address = reverse('wama_data:relay_kit', args=[key])
                self.assertIn(f'action="{address}"', html)
                self.assertEqual(405, self.client.get(address).status_code, 'a link opened twice would make two keys')
                answer = self.client.post(address, {'name': 'Salle 2'})
                self.assertIn('attachment', answer['Content-Disposition'])
                with zipfile.ZipFile(io.BytesIO(b''.join(answer.streaming_content))) as packed:
                    given = {n: packed.read(n) for n in packed.namelist()}
                self.assertEqual({n: (here / n).read_bytes() for n in kit.files}, {n: given[n] for n in kit.files})
                self.assertEqual(b'http://testserver', given['wama.txt'].strip())
                self.assertEqual('Salle 2', sending_computers.bearer_of(given['cle.txt'].decode().strip()).name)
                self.assertEqual(bool(kit.start), 'Demarrer.bat' in given)
        self.assertEqual(404, self.client.post(reverse('wama_data:relay_kit', args=['autre'])).status_code)

    def test_the_double_click_file_is_one_windows_reads(self):
        from .relay_kits import KITS, STARTER
        script = STARTER.format(start=KITS['lsl'].start)
        script.encode('ascii')
        self.assertIn('py -3 relay_start.py', script)
        self.assertIn(r'"{\"phase\":\"failed\",\"code\":\"python_missing\"}"', script)

    def test_what_is_declared_without_a_writer_is_said_not_hidden(self):
        from unittest import mock

        from .core.export import FORMATS, Format
        from .formats import IN_SERVICE, TO_WRITE, entries
        with mock.patch.dict(FORMATS, {'zzz': Format(description='essai')}):
            found = entries()
        self.assertEqual((TO_WRITE, IN_SERVICE), (found['.zzz']['state'], found['.csv']['state']))
        self.assertEqual(['Lire', 'Écrire une base'], found['.wdat']['uses'])
        self.assertTrue(found['.rec']['reader']['database'])
        self.assertFalse(found['.rec']['reader']['traced_by_window'], 'a .rec is read whole')


class ComptageTest(unittest.TestCase):

    def test_les_lecteurs_sont_comptes(self):
        from .sources import READERS
        self.assertEqual(REGISTRIES['data_readers'].count(), len(READERS))
        self.assertGreaterEqual(len(READERS), 2)      # trip + tabular

    def test_les_formats_sont_comptes(self):
        from .core.export import FORMATS
        self.assertEqual(REGISTRIES['data_export_formats'].count(), len(FORMATS))

    def test_l_etat_general_les_expose(self):
        cles = {e['key'] for e in overview()}
        self.assertIn('data_readers', cles)
        self.assertIn('data_export_formats', cles)


class RafraichissementLecteursTest(unittest.TestCase):
    """Le piège central : recharger sans vider."""

    def test_le_rafraichissement_ne_VIDE_pas_le_registre(self):
        # ⚠ LE test de ce fichier. Un `importlib.reload(sources)` naïf rendrait 0 lecteur, et le
        # compte-rendu annoncerait fièrement « ok ».
        from .sources import READERS
        before = set(READERS)
        res = REGISTRIES['data_readers'].refresh()
        self.assertTrue(res.ok, res.messages)
        self.assertEqual(set(READERS), before, "des lecteurs ont disparu au rechargement")
        self.assertGreaterEqual(res.total, 2)

    def test_deux_passages_donnent_le_MEME_etat(self):
        # Idempotence : c'est le contrôle générique des catalogues, et il a déjà attrapé un
        # rafraîchisseur qui annonçait « 10 retirés » à chaque passage sans que rien ne disparaisse.
        from .sources import READERS
        REGISTRIES['data_readers'].refresh()
        premier = set(READERS)
        deuxieme = REGISTRIES['data_readers'].refresh()
        self.assertEqual(set(READERS), premier)
        self.assertEqual(deuxieme.added, 0)
        self.assertEqual(deuxieme.removed, 0)

    def test_les_lecteurs_restent_FONCTIONNELS_apres_rechargement(self):
        # Recharger des modules recrée les classes : un registre repeuplé d'objets cassés
        # passerait le comptage et échouerait au premier import réel.
        REGISTRIES['data_readers'].refresh()
        from .sources import supported_extensions
        self.assertIn('.trip', supported_extensions())


class RafraichissementFormatsTest(unittest.TestCase):

    def test_le_rafraichissement_ne_perd_PAS_les_formats_natifs(self):
        # Purger ici perdrait les formats du cœur, que rien ne réenregistrerait — d'où l'absence
        # volontaire de purge (`register_format` est idempotent, `register_reader` non).
        from .core.export import FORMATS
        before = set(FORMATS)
        res = REGISTRIES['data_export_formats'].refresh()
        self.assertTrue(res.ok, res.messages)
        self.assertEqual(set(FORMATS), before)

    def test_le_compte_rendu_dit_la_DETTE(self):
        res = REGISTRIES['data_export_formats'].refresh()
        # « n/m format(s) réellement écrivable(s) » — l'écart déclaré/écrivable est la dette.
        self.assertTrue(any('écrivable' in m for m in res.messages), res.messages)


if __name__ == '__main__':
    unittest.main()


class RafraichissementConteneursTest(unittest.TestCase):
    """Le rafraîchisseur des schémas de conteneur — même corps que celui des lecteurs, désormais
    FACTORISÉ (`apps.py::_recharger_greffons`). Ces tests mordent donc pour les deux."""

    def test_le_rafraichissement_ne_VIDE_pas_le_registre(self):
        """Le piège ① : un `reload` du paquet vide le registre au lieu de le recharger."""
        from wama_data.containers import SCHEMAS
        before = dict(SCHEMAS)
        resultat = REGISTRIES['data_containers'].refresh()
        self.assertTrue(resultat.ok, resultat.messages)
        self.assertEqual(set(SCHEMAS), set(before))
        self.assertEqual(resultat.total, len(before))

    def test_deux_passages_donnent_le_MEME_etat(self):
        """Le piège ② : `register_schema()` lève sur doublon — sans purge, le 2ᵉ passage casse."""
        premier = REGISTRIES['data_containers'].refresh()
        second = REGISTRIES['data_containers'].refresh()
        self.assertTrue(second.ok, second.messages)
        self.assertEqual((premier.total, premier.added, premier.removed),
                         (second.total, second.added, second.removed))

    def test_les_schemas_restent_FONCTIONNELS_apres_rechargement(self):
        """Un registre repeuplé d'objets inertes passerait les comptages sans rien savoir écrire."""
        from wama_data.containers import schema_for
        REGISTRIES['data_containers'].refresh()
        self.assertIsNotNone(schema_for('essai.wdat'))
        self.assertIsNotNone(schema_for('essai.trip'))

    def test_un_rechargement_qui_ECHOUE_restaure_le_registre(self):
        """La garantie qui compte : un registre à moitié rechargé serait pire que pas de
        rechargement du tout."""
        from wama_data import apps, containers
        before = dict(containers.SCHEMAS)
        resultat = apps._recharger_greffons(
            containers, containers.SCHEMAS, ['schema_qui_n_existe_pas'], 'schéma')
        self.assertFalse(resultat.ok)
        self.assertEqual(containers.SCHEMAS, before,
                         "le registre n'a pas été restauré après un rechargement raté")


class DeclaredBricksTest(unittest.TestCase):

    def test_every_brick_a_module_names_is_a_file_on_disk(self):
        """A renamed file left the Explorer and the Calculator « partial » in the generated table for a
        week (2026-08-30) : a declared brick that is not on disk is a failure, not a step to come —
        what is still to be written is said in `bloque_par`."""
        from pathlib import Path

        from django.conf import settings

        from .modules import MODULES
        self.assertEqual([], [f'{m.key} : {b}' for m in MODULES for b in m.briques
                              if not (Path(settings.BASE_DIR) / b).is_file()])
