"""Tests du VIEW-MODEL de l'Explorer (`wama_data/vue.py`).

Le test qui porte ce fichier est `RegleTest` : il vérifie que la règle de §9quater.4 est **dérivée
du catalogue** et non codée en dur — c'est-à-dire qu'une fonction ajoutée demain se range du bon
côté sans qu'on touche `vue.py`. Le reste vérifie qu'une vue est bien une DÉCLARATION (elle fait
l'aller-retour, elle refuse ses fautes avant tout calcul) et qu'elle ne persiste rien.
"""
import unittest

from wama.common.catalog.data_types import DataType
from wama.common.catalog.function_catalog import FUNCTION_CATALOG, FunctionCategory, get

from .core.temporal import SignalMeta, Signal, TemporalReferential
from .view import (CATEGORIES_ADJOINTES, CATEGORIES_NOUVELLE_TABLE, DerivedColumn, Window,
                  Track, View, apply, changes_time_key, from_dict, series, validate)


def _referentiel():
    ref = TemporalReferential('essai')
    rows = [{'timecode': float(i), 'value': 40.0 if 3 <= i <= 6 else 5.0} for i in range(12)]
    ref.add(Signal(SignalMeta(name='vitesse'), [float(i) for i in range(12)],
                   rows=lambda i0, i1: rows[i0:i1]))
    lignes2 = [{'timecode': float(i), 'value': float(i)} for i in range(12)]
    ref.add(Signal(SignalMeta(name='distance'), [float(i) for i in range(12)],
                   rows=lambda i0, i1: lignes2[i0:i1]))
    return ref


class RegleTest(unittest.TestCase):
    """§9quater.4 rendue exécutable — et DÉRIVÉE du catalogue."""

    def test_enricher_reste_dans_la_table(self):
        self.assertFalse(changes_time_key('calc_rolling'))

    def test_aggregate_sort_dans_une_table_a_part(self):
        self.assertTrue(changes_time_key('calc_per_segment'))

    def test_detector_sort_aussi(self):
        # `masque → events` change bien la nature de ce qu'on regarde.
        self.assertTrue(changes_time_key('event_condition_chain'))

    def test_transform_reste(self):
        self.assertFalse(changes_time_key('segment_within')
                         if get('segment_within') else True)

    def test_la_regle_est_LUE_dans_la_categorie_pas_dans_une_liste_de_noms(self):
        # LE test du fichier : pour CHAQUE fonction du catalogue, le verdict doit coïncider avec
        # sa catégorie déclarée. Une fonction ajoutée demain se range donc toute seule.
        for key, spec in FUNCTION_CATALOG.items():
            if spec.category not in (CATEGORIES_ADJOINTES | CATEGORIES_NOUVELLE_TABLE):
                continue
            attendu = spec.category in CATEGORIES_NOUVELLE_TABLE
            self.assertEqual(changes_time_key(key), attendu,
                             f"{key} ({spec.category}) mal rangée")

    def test_les_deux_ensembles_couvrent_les_categories_du_catalogue(self):
        # Une catégorie réellement employée et non classée ferait lever à l'exécution.
        employees = {s.category for s in FUNCTION_CATALOG.values()}
        non_classees = employees - (CATEGORIES_ADJOINTES | CATEGORIES_NOUVELLE_TABLE)
        self.assertEqual(non_classees, set(), f"catégories non classées : {non_classees}")

    def test_une_categorie_INCONNUE_leve_au_lieu_de_tomber_d_un_cote(self):
        from wama.common.catalog.function_catalog import FunctionSpec, PortSpec, register
        key = '_essai_categorie_inconnue'
        try:
            register(FunctionSpec(key=key, name='x', description='x', category='inedite',
                                  inputs=[PortSpec('e', DataType.TIMESERIES)],
                                  outputs=[PortSpec('s', DataType.TIMESERIES)],
                                  fn=lambda f: f))
            with self.assertRaises(ValueError) as ctx:
                changes_time_key(key)
            self.assertIn('non classée', str(ctx.exception))
        finally:
            FUNCTION_CATALOG.pop(key, None)

    def test_fonction_absente_du_catalogue_refusee(self):
        with self.assertRaises(ValueError):
            changes_time_key('inexistante')

    def test_AUCUN_CHEMIN_PARALLELE_view_ne_fait_que_REEXPORTER_la_loi(self):
        """La loi de propagation vit au COMMUN ; `view` n'en garde qu'un renvoi (2026-09-09).

        Elle était écrite dans `wama_data/view.py`, alors que `studio` et le substrat en ont
        besoin sans dépendre du monde Data — elle est remontée à `common/catalog` le 09/09
        (`44d40076`). Ce fichier continue d'importer depuis `.view`, donc **une réimplémentation
        locale passerait tous les contrôles ci-dessus** : ils mesurent un COMPORTEMENT, et deux
        copies d'accord entre elles ont le même. Seule l'IDENTITÉ des objets réfute le chemin
        parallèle — c'est la doctrine « une route unique » rendue mécanique.
        """
        from wama.common.catalog import function_catalog as commun
        from . import view as v
        self.assertIs(v.changes_time_key, commun.changes_time_key)
        self.assertIs(v.CATEGORIES_ADJOINTES, commun.CATEGORIES_ADJOINTES)
        self.assertIs(v.CATEGORIES_NOUVELLE_TABLE, commun.CATEGORIES_NOUVELLE_TABLE)


class DeclarationTest(unittest.TestCase):

    def test_vue_sans_piste_refusee(self):
        with self.assertRaises(ValueError):
            View(name='v', pistes=())

    def test_vue_sans_nom_refusee(self):
        with self.assertRaises(ValueError):
            View(name='', pistes=(Track('a'),))

    def test_flux_en_double_refuse(self):
        with self.assertRaises(ValueError) as ctx:
            View(name='v', pistes=(Track('a'), Track('a')))
        self.assertIn('double', str(ctx.exception))

    def test_fenetre_inversee_refusee(self):
        with self.assertRaises(ValueError):
            Window(t0=10.0, t1=2.0)

    def test_buckets_negatif_refuse(self):
        with self.assertRaises(ValueError):
            Window(buckets=-1)

    def test_colonne_derivee_incomplete_refusee(self):
        with self.assertRaises(ValueError):
            DerivedColumn(fonction='calc_rolling', stream='')


class SerialisationTest(unittest.TestCase):
    """Une vue est une DÉCLARATION : elle doit faire l'aller-retour sans perte."""

    def _vue(self):
        return View(name='exploration',
                   pistes=(Track('vitesse', ('value',)), Track('distance')),
                   fenetre=Window(t0=0.0, t1=10.0, buckets=200),
                   derivees=(DerivedColumn('calc_rolling', 'vitesse',
                                            {'window_s': 2.0, 'column': 'value'}),))

    def test_aller_retour_fidele(self):
        v = self._vue()
        self.assertEqual(from_dict(v.to_dict()), v)

    def test_la_forme_serialisee_est_du_JSON_pur(self):
        import json
        v = self._vue()
        self.assertEqual(from_dict(json.loads(json.dumps(v.to_dict()))), v)

    def test_une_declaration_vide_est_refusee_a_la_relecture(self):
        with self.assertRaises(ValueError):
            from_dict({})


class ValidationTest(unittest.TestCase):
    """Les fautes se voient AVANT tout calcul."""

    def test_flux_inconnu_refuse_en_nommant_les_presents(self):
        with self.assertRaises(ValueError) as ctx:
            validate(View(name='v', pistes=(Track('absent'),)), _referentiel())
        self.assertIn('vitesse', str(ctx.exception))

    def test_derivee_sur_flux_inconnu_refusee(self):
        v = View(name='v', pistes=(Track('vitesse'),),
                derivees=(DerivedColumn('calc_rolling', 'absent'),))
        with self.assertRaises(ValueError):
            validate(v, _referentiel())

    def test_derivee_sur_fonction_inconnue_refusee(self):
        v = View(name='v', pistes=(Track('vitesse'),),
                derivees=(DerivedColumn('inexistante', 'vitesse'),))
        with self.assertRaises(ValueError):
            validate(v, _referentiel())


class ApplicationTest(unittest.TestCase):

    def test_les_pistes_deviennent_des_tables(self):
        r = apply(View(name='v', pistes=(Track('vitesse'), Track('distance'))), _referentiel())
        self.assertEqual(sorted(r.tables), ['distance', 'vitesse'])
        self.assertEqual(r.annexes, {})

    def test_la_fenetre_restreint(self):
        v = View(name='v', pistes=(Track('vitesse'),), fenetre=Window(t0=2.0, t1=5.0))
        r = apply(v, _referentiel())
        self.assertEqual(list(r.tables['vitesse'].df['time']), [2.0, 3.0, 4.0, 5.0])

    def test_une_derivee_ENRICHER_reste_dans_la_table(self):
        v = View(name='v', pistes=(Track('vitesse'),),
                derivees=(DerivedColumn('calc_rolling', 'vitesse',
                                         {'window_s': 2.0, 'column': 'value'}),))
        r = apply(v, _referentiel())
        self.assertIn('value_mean', r.tables['vitesse'].df.columns)
        self.assertEqual(r.annexes, {}, "une ENRICHER ne doit produire aucune annexe")

    def test_une_derivee_DETECTOR_ouvre_une_annexe(self):
        v = View(name='v', pistes=(Track('vitesse'),),
                derivees=(DerivedColumn(
                    'event_condition_chain', 'vitesse',
                    {'conditions': [{'key': 'C1', 'field': 'value',
                                     'operator': '>=', 'value': 30.0}]},
                    name='bascules'),))
        r = apply(v, _referentiel())
        self.assertIn('bascules', r.annexes)
        self.assertEqual(r.annexes['bascules'].data_type, DataType.EVENTS)
        # La table regardée n'a PAS été modifiée : c'est ce que la séparation rend visible.
        self.assertNotIn('edge', r.tables['vitesse'].df.columns)

    def test_le_nom_d_annexe_par_defaut_vient_de_la_REGLE(self):
        # ⚠ Chemin non couvert avant l'audit A : tous les tests d'annexe passaient un `nom=`
        # explicite, donc la f-string écrite en dur n'était jamais exercée.
        from .core.naming import annex_name
        v = View(name='v', pistes=(Track('vitesse'),),
                derivees=(DerivedColumn(
                    'event_condition_chain', 'vitesse',
                    {'conditions': [{'key': 'C1', 'field': 'value',
                                     'operator': '>=', 'value': 30.0}]}),))
        r = apply(v, _referentiel())
        attendu = annex_name('vitesse', 'event_condition_chain')
        self.assertEqual(list(r.annexes), [attendu])

    def test_les_derivees_s_enchainent_dans_l_ordre_declare(self):
        # Geste ordinaire d'un tableur : une colonne calculée sur une colonne calculée.
        v = View(name='v', pistes=(Track('vitesse'),),
                derivees=(DerivedColumn('calc_rolling', 'vitesse',
                                         {'window_s': 2.0, 'column': 'value'}),
                          DerivedColumn('calc_derivative', 'vitesse',
                                         {'column': 'value_mean'})))
        r = apply(v, _referentiel())
        self.assertIn('value_mean_derivative', r.tables['vitesse'].df.columns)

    def test_une_derivee_sur_un_flux_NON_regarde_est_quand_meme_honoree(self):
        v = View(name='v', pistes=(Track('vitesse'),),
                derivees=(DerivedColumn('calc_rolling', 'distance',
                                         {'window_s': 2.0, 'column': 'value'}),))
        r = apply(v, _referentiel())
        self.assertIn('value_mean', r.tables['distance'].df.columns)

    def test_appliquer_ne_PERSISTE_rien(self):
        # §9quater.5 : le référentiel ne doit pas gagner de flux au passage.
        ref = _referentiel()
        before = set(ref.names)
        apply(View(name='v', pistes=(Track('vitesse'),),
                      derivees=(DerivedColumn('calc_rolling', 'vitesse',
                                               {'window_s': 2.0, 'column': 'value'}),)), ref)
        self.assertEqual(set(ref.names), before)


class ComputingPlaceTest(unittest.TestCase):
    """The view computes under the place its function asks for, like the catalogue's gate."""

    def test_a_derived_column_is_computed_while_its_place_is_held(self):
        from contextlib import contextmanager
        from unittest import mock
        spec, held = get('calc_rolling'), []

        @contextmanager
        def place(label, on_wait=None):
            held.append(label)
            yield
            held.append('released')

        self.assertTrue(spec.cost.get('cpu_bound'))
        view = View(name='v', pistes=(Track('vitesse'),),
                    derivees=(DerivedColumn('calc_rolling', 'vitesse'),))
        with mock.patch('wama.common.services.resource_governor.cpu_place', place):
            apply(view, _referentiel())
        self.assertEqual(held, ['function:calc_rolling', 'released'])


class SerieTest(unittest.TestCase):
    """Le tracé — décimé, et sans matérialiser les points."""

    def test_serie_decimee(self):
        v = View(name='v', pistes=(Track('vitesse'),), fenetre=Window(t0=0.0, t1=11.0, buckets=4))
        s = series(v, _referentiel(), 'vitesse', 'value')
        self.assertEqual(len(s), 4)
        self.assertTrue(all('t_start' in b for b in s))

    def test_la_decimation_preserve_les_EXTREMA(self):
        # Premier+dernier de tranche perdrait la pointe : c'est la raison d'être de
        # `decimate_values`, et la vue ne doit pas la contourner.
        v = View(name='v', pistes=(Track('vitesse'),), fenetre=Window(t0=0.0, t1=11.0, buckets=2))
        s = series(v, _referentiel(), 'vitesse', 'value')
        self.assertEqual(max(b['max'] for b in s), 40.0)

    def test_un_trace_sans_fenetre_bornee_est_refuse(self):
        v = View(name='v', pistes=(Track('vitesse'),), fenetre=Window(buckets=100))
        with self.assertRaises(ValueError) as ctx:
            series(v, _referentiel(), 'vitesse', 'value')
        self.assertIn('bornée', str(ctx.exception))

    def test_un_trace_sans_buckets_est_refuse(self):
        # 0 signifie « table, échantillons réels » — pas « choisis pour moi ».
        v = View(name='v', pistes=(Track('vitesse'),), fenetre=Window(t0=0.0, t1=5.0))
        with self.assertRaises(ValueError):
            series(v, _referentiel(), 'vitesse', 'value')


if __name__ == '__main__':
    unittest.main()
