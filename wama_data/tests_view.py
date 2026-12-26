"""Tests du VIEW-MODEL de l'Explorer (`wama_data/view.py`).

Le test qui porte ce fichier est `RegleTest` : il vérifie que la règle de §9quater.4 est **dérivée
du catalogue** et non codée en dur — c'est-à-dire qu'une fonction ajoutée demain se range du bon
côté sans qu'on touche `view.py`. Le reste vérifie qu'une vue est bien une DÉCLARATION (elle fait
l'aller-retour, elle refuse ses fautes avant tout calcul) et qu'elle ne persiste rien.
"""
import json
import unittest

from django.test import TestCase

from wama.common.catalog.data_types import DataType
from wama.common.catalog.function_catalog import FUNCTION_CATALOG, FunctionCategory, get

from .core.temporal import SignalMeta, Signal, TemporalReferential
from .view import (CATEGORIES_ADJOINTES, CATEGORIES_NOUVELLE_TABLE, DerivedColumn, Window,
                  Track, View, apply, changes_time_key, from_dict, plot, validate)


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
            View(name='v', tracks=())

    def test_vue_sans_nom_refusee(self):
        with self.assertRaises(ValueError):
            View(name='', tracks=(Track('a'),))

    def test_flux_en_double_refuse(self):
        with self.assertRaises(ValueError) as ctx:
            View(name='v', tracks=(Track('a'), Track('a')))
        self.assertIn('double', str(ctx.exception))

    def test_fenetre_inversee_refusee(self):
        with self.assertRaises(ValueError):
            Window(t0=10.0, t1=2.0)

    def test_buckets_negatif_refuse(self):
        with self.assertRaises(ValueError):
            Window(buckets=-1)

    def test_colonne_derivee_incomplete_refusee(self):
        with self.assertRaises(ValueError):
            DerivedColumn(function='calc_rolling', stream='')


class SerialisationTest(unittest.TestCase):
    """Une vue est une DÉCLARATION : elle doit faire l'aller-retour sans perte."""

    def _vue(self):
        return View(name='exploration',
                   tracks=(Track('vitesse', ('value',)), Track('distance')),
                   window=Window(t0=0.0, t1=10.0, buckets=200),
                   derived=(DerivedColumn('calc_rolling', 'vitesse',
                                            {'window_s': 2.0, 'column': 'value'}),))

    def test_aller_retour_fidele(self):
        v = self._vue()
        self.assertEqual(from_dict(v.to_dict()), v)

    def test_la_forme_serialisee_est_du_JSON_pur(self):
        import json
        v = self._vue()
        self.assertEqual(from_dict(json.loads(json.dumps(v.to_dict()))), v)

    def test_a_declaration_of_the_wrong_types_is_refused_not_crashed_on(self):
        good = self._vue().to_dict()
        nan, endless = float('nan'), float('inf')
        for window in ({'t0': '0'}, {'t0': nan}, {'t1': endless}, {'t0': 10 ** 400}, {'t0': True}, {'buckets': endless},
                       {'buckets': 2.5}, {'buckets': '20'}):
            with self.subTest(window=window), self.assertRaises(ValueError):
                from_dict({**good, 'window': window})
        for track in ({'stream': ['vitesse']}, {'stream': 'vitesse', 'fields': [1]},
                      {'stream': 'vitesse', 'fields': 'value'}):
            with self.subTest(track=track), self.assertRaises(ValueError):
                from_dict({**good, 'tracks': [track], 'derived': []})

    def test_une_declaration_vide_est_refusee_a_la_relecture(self):
        with self.assertRaises(ValueError):
            from_dict({})


class ValidationTest(unittest.TestCase):
    """Les fautes se voient AVANT tout calcul."""

    def test_flux_inconnu_refuse_en_nommant_les_presents(self):
        with self.assertRaises(ValueError) as ctx:
            validate(View(name='v', tracks=(Track('absent'),)), _referentiel())
        self.assertIn('vitesse', str(ctx.exception))

    def test_derivee_sur_flux_inconnu_refusee(self):
        v = View(name='v', tracks=(Track('vitesse'),),
                derived=(DerivedColumn('calc_rolling', 'absent'),))
        with self.assertRaises(ValueError):
            validate(v, _referentiel())

    def test_derivee_sur_fonction_inconnue_refusee(self):
        v = View(name='v', tracks=(Track('vitesse'),),
                derived=(DerivedColumn('inexistante', 'vitesse'),))
        with self.assertRaises(ValueError):
            validate(v, _referentiel())


class ApplicationTest(unittest.TestCase):

    def test_les_pistes_deviennent_des_tables(self):
        r = apply(View(name='v', tracks=(Track('vitesse'), Track('distance'))), _referentiel())
        self.assertEqual(sorted(r.tables), ['distance', 'vitesse'])
        self.assertEqual(r.annexes, {})

    def test_la_fenetre_restreint(self):
        v = View(name='v', tracks=(Track('vitesse'),), window=Window(t0=2.0, t1=5.0))
        r = apply(v, _referentiel())
        self.assertEqual(list(r.tables['vitesse'].df['time']), [2.0, 3.0, 4.0, 5.0])

    def test_une_derivee_ENRICHER_reste_dans_la_table(self):
        v = View(name='v', tracks=(Track('vitesse'),),
                derived=(DerivedColumn('calc_rolling', 'vitesse',
                                         {'window_s': 2.0, 'column': 'value'}),))
        r = apply(v, _referentiel())
        self.assertIn('value_mean', r.tables['vitesse'].df.columns)
        self.assertEqual(r.annexes, {}, "une ENRICHER ne doit produire aucune annexe")

    def test_une_derivee_DETECTOR_ouvre_une_annexe(self):
        v = View(name='v', tracks=(Track('vitesse'),),
                derived=(DerivedColumn(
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
        v = View(name='v', tracks=(Track('vitesse'),),
                derived=(DerivedColumn(
                    'event_condition_chain', 'vitesse',
                    {'conditions': [{'key': 'C1', 'field': 'value',
                                     'operator': '>=', 'value': 30.0}]}),))
        r = apply(v, _referentiel())
        attendu = annex_name('vitesse', 'event_condition_chain')
        self.assertEqual(list(r.annexes), [attendu])

    def test_les_derivees_s_enchainent_dans_l_ordre_declare(self):
        # Geste ordinaire d'un tableur : une colonne calculée sur une colonne calculée.
        v = View(name='v', tracks=(Track('vitesse'),),
                derived=(DerivedColumn('calc_rolling', 'vitesse',
                                         {'window_s': 2.0, 'column': 'value'}),
                          DerivedColumn('calc_derivative', 'vitesse',
                                         {'column': 'value_mean'})))
        r = apply(v, _referentiel())
        self.assertIn('value_mean_derivative', r.tables['vitesse'].df.columns)

    def test_une_derivee_sur_un_flux_NON_regarde_est_quand_meme_honoree(self):
        v = View(name='v', tracks=(Track('vitesse'),),
                derived=(DerivedColumn('calc_rolling', 'distance',
                                         {'window_s': 2.0, 'column': 'value'}),))
        r = apply(v, _referentiel())
        self.assertIn('value_mean', r.tables['distance'].df.columns)

    def test_appliquer_ne_PERSISTE_rien(self):
        # §9quater.5 : le référentiel ne doit pas gagner de flux au passage.
        ref = _referentiel()
        before = set(ref.names)
        apply(View(name='v', tracks=(Track('vitesse'),),
                      derived=(DerivedColumn('calc_rolling', 'vitesse',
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
        view = View(name='v', tracks=(Track('vitesse'),),
                    derived=(DerivedColumn('calc_rolling', 'vitesse'),))
        with mock.patch('wama.common.services.resource_governor.cpu_place', place):
            apply(view, _referentiel())
        self.assertEqual(held, ['function:calc_rolling', 'released'])


class PlotTest(TestCase):
    """What a view shows of a FILE, as curves (2026-12-25) — it replaces `series()`, which loaded every
    instant of the stream first and gave a shape no brick reads. Two ways of reading a window, in SQL
    (`.trip`, `.wdat`) and in memory (a flat file); they must say the same thing
    (`test_the_three_formats_say_the_same_of_the_same_samples`)."""

    COUNT = 500

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import tempfile
        from pathlib import Path

        from .containers import write
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)
        folder = Path(cls.folder.name)
        # 10 Hz, one spike lasting ONE sample, the last sample an extreme, a column of text.
        rows = [{'timecode': i / 10, 'value': 99.0 if i == 237 else -7.0 if i == cls.COUNT - 1 else 1.0,
                 'mode': 'auto'} for i in range(cls.COUNT)]
        ref = TemporalReferential('essai')
        ref.add(Signal(SignalMeta(name='speed', data_type=DataType.TIMESERIES, units={'value': 'm/s'}),
                       [r['timecode'] for r in rows], rows=lambda a, b: rows[a:b]), offset=2.0)
        ref.add(Signal(SignalMeta(name='marks', data_type=DataType.EVENTS), [1.0, 2.0],
                       rows=lambda a, b: [{'timecode': 1.0, 'n': 1}, {'timecode': 2.0, 'n': 2}][a:b]))
        cls.wdat = folder / 'essai.wdat'
        write(ref, cls.wdat)
        cls.flat = folder / 'speed.csv'
        cls.flat.write_text('time,value,mode\n' + '\n'.join(
            f"{r['timecode'] + 2.0},{r['value']},{r['mode']}" for r in rows), encoding='utf-8')

    def _speed(self, path, **window):
        return plot(View(name='v', tracks=(Track('speed'),), window=Window(**window)), path)['tracks']['speed']

    def test_a_dense_window_keeps_the_real_extremes_whatever_the_reader(self):
        for path in (self.wdat, self.flat):
            with self.subTest(path=path.suffix):
                shown = self._speed(path, buckets=20)
                low, high = shown['meta']['bands']['value']
                self.assertEqual(['time', low, high], shown['fields'])
                self.assertEqual(20, len(shown['columns']['time']))
                self.assertEqual(99.0, max(shown['columns'][high]), 'a spike of one sample is still seen')
                self.assertEqual(1, shown['columns'][high].count(99.0), 'and in its own slice only')
                self.assertEqual(-7.0, shown['columns'][low][-1], 'the very last sample is counted')
                self.assertAlmostEqual(10.0, shown['meta']['cadence'], delta=0.1)
                self.assertEqual(['mode'], shown['meta']['not_drawn'], 'a text column is told, never drawn')

    def test_a_window_that_fits_gives_its_real_samples_and_one_neighbour_each_side(self):
        for path in (self.wdat, self.flat):
            with self.subTest(path=path.suffix):
                shown = self._speed(path, t0=25.55, t1=25.95, buckets=20)
                self.assertEqual({}, shown['meta']['bands'])
                self.assertEqual([25.5, 25.6, 25.7, 25.8, 25.9, 26.0],
                                 [round(t, 6) for t in shown['columns']['time']], 'in the time of the SESSION')
                self.assertEqual(99.0, shown['columns']['value'][2])

    def _three_files(self, rows):
        """The same samples in a `.wdat`, a `.trip` and a `.csv`."""
        import tempfile
        from pathlib import Path

        from .containers import write
        folder = Path(tempfile.mkdtemp(dir=self.folder.name))
        ref = TemporalReferential('same')
        ref.add(Signal(SignalMeta(name='speed', data_type=DataType.TIMESERIES), [r['timecode'] for r in rows],
                       rows=lambda a, b: rows[a:b]))
        for suffix in ('wdat', 'trip'):
            write(ref, folder / f'same.{suffix}')
        names = [n for n in rows[0] if n != 'timecode']
        (folder / 'speed.csv').write_text('\n'.join([','.join(['time', *names])] + [
            ','.join([repr(r['timecode'])] + [repr(r[n]) for n in names])
            for r in rows]), encoding='utf-8')
        return [folder / 'same.wdat', folder / 'same.trip', folder / 'speed.csv']

    def test_the_three_formats_say_the_same_of_the_same_samples(self):
        """Columns whose names are those a query could give its own results (`b` was one: SQLite grouped by
        the VALUES of the column, 2026-12-26), a value missing at the head of a slice, and lengths whose last
        sample falls on the edge by rounding."""
        nan = float('nan')
        for count in (101, 137, 400):
            rows = [{'timecode': i / 30, 'r': float(i % 5), 'b': float(i % 3), 'n': float(i),
                     'holed': nan if i % 4 == 0 else float(i)} for i in range(count)]
            shown = [self._speed(path, buckets=20) for path in self._three_files(rows)]
            for one in shown:
                with self.subTest(count=count):
                    self.assertEqual(shown[0]['fields'], one['fields'])
                    for name in shown[0]['fields']:
                        self.assertEqual([None if v is None else round(v, 6) for v in shown[0]['columns'][name]],
                                         [None if v is None else round(v, 6) for v in one['columns'][name]], name)
            low, high = shown[0]['meta']['bands']['n']
            self.assertEqual((0.0, count - 1.0), (shown[0]['columns'][low][0], shown[0]['columns'][high][-1]))
            self.assertNotIn(None, shown[0]['columns']['b:max'], 'every slice holds samples')
            self.assertNotIn(None, shown[0]['columns']['holed:max'], 'a missing value does not empty its slice')

    def test_the_decimated_view_groups_by_time_whatever_the_column_is_called(self):
        from . import sources
        rows = [{'timecode': i / 10, 'b': float(i % 3)} for i in range(200)]
        path = self._three_files(rows)[0]
        slices = sources.load(path).decimate_values('speed', 0.0, 19.9, 10, 'b')
        self.assertEqual([(0.0, 2.0)] * 10, [(s['min'], s['max']) for s in slices])

    def test_instants_repeated_at_the_edge_never_push_the_window_out(self):
        rows = [{'timecode': 1.0, 'v': 0.0}] * 30 + [{'timecode': 2.0 + i / 10, 'v': float(i)} for i in range(10)]
        for path in self._three_files(rows):
            with self.subTest(path=path.suffix):
                shown = self._speed(path, t0=2.0, t1=2.9, buckets=10)
                self.assertEqual([1.0] + [round(2 + i / 10, 6) for i in range(10)],
                                 [round(t, 6) for t in shown['columns']['time']])

    def test_a_flat_file_whose_instants_are_all_equal_is_shown_not_divided_by_zero(self):
        rows = [{'timecode': 3.0, 'v': float(i)} for i in range(50)]
        for path in self._three_files(rows):
            with self.subTest(path=path.suffix):
                self.assertEqual(10, len(self._speed(path, buckets=10)['columns']['time']))

    def test_a_window_between_two_samples_still_shows_the_curve_that_crosses_it(self):
        self.assertEqual(2, len(self._speed(self.wdat, t0=10.02, t1=10.05, buckets=20)['columns']['time']))

    def test_a_hole_in_the_recording_stays_a_hole(self):
        import sqlite3
        import shutil
        path = self.wdat.with_name('holed.wdat')
        shutil.copy(self.wdat, path)
        table = sqlite3.connect(path)
        name = table.execute('SELECT table_name FROM "WamaStreams" WHERE name = \'speed\'').fetchone()[0]
        table.execute(f'DELETE FROM "{name}" WHERE "time" > 20 AND "time" < 30')
        table.commit()
        table.close()
        shown = self._speed(path, buckets=20)
        self.assertIn(None, shown['columns']['value:max'])
        self.assertEqual(20, len(shown['columns']['time']), 'the empty slices are there, so the curve breaks')

    def test_the_unit_and_the_whole_span_come_with_the_window(self):
        shown = plot(View(name='v', tracks=(Track('speed', ('value',)),),
                          window=Window(t0=10.0, t1=12.0, buckets=50)), self.wdat)
        self.assertEqual('m/s', shown['tracks']['speed']['meta']['columns']['value']['unit'])
        self.assertEqual([2.0, 51.9], [round(t, 6) for t in shown['span']], 'what bounds a zoom')
        json.dumps(shown, allow_nan=False)

    def test_what_cannot_be_drawn_is_refused_by_name(self):
        def refusal(track, path=self.wdat, buckets=20, **more):
            with self.assertRaises(ValueError) as caught:
                plot(View(name='v', tracks=(track,), window=Window(buckets=buckets), **more), path)
            return str(caught.exception)
        self.assertIn('piste', refusal(Track('marks')), 'marks are a track, not a curve')
        self.assertIn('gone', refusal(Track('gone')))
        self.assertIn('absent', refusal(Track('speed', ('absent',))))
        # 0 means "the table, the real samples" — not "choose for me".
        self.assertIn('buckets', refusal(Track('speed'), buckets=0))
        self.assertIn('calculée', refusal(Track('speed'), derived=(DerivedColumn('calc_rolling', 'speed'),)))

    def test_the_route_gives_the_values_only_to_who_may_read_the_file(self):
        import shutil
        from pathlib import Path

        from django.conf import settings
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        User = get_user_model()
        owner, other = (User.objects.create_user(name, password='x') for name in ('window_owner', 'window_other'))
        rel = f'users/{owner.pk}/temp/essai.wdat'
        place = Path(settings.MEDIA_ROOT) / rel
        place.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(self.wdat, place)
        url = reverse('wama_data:window')
        view = View(name='v', tracks=(Track('speed'),), window=Window(buckets=20)).to_dict()
        ask = {'path': rel, 'view': json.dumps(view)}
        self.assertEqual(302, self.client.get(url, ask).status_code, 'nobody signed in')
        self.client.force_login(other)
        refused = self.client.get(url, ask)
        self.assertEqual(404, refused.status_code)
        self.assertNotIn('tracks', refused.json())
        self.client.force_login(owner)
        shown = self.client.get(url, ask)
        self.assertEqual(200, shown.status_code)
        self.assertEqual(20, len(shown.json()['tracks']['speed']['columns']['time']))
        self.assertEqual(400, self.client.get(url, {**ask, 'view': '{'}).status_code)
        for window in ({'buckets': 10 ** 6}, {'buckets': float('inf')}, {'buckets': 20, 't0': float('nan')}):
            refused = self.client.get(url, {**ask, 'view': json.dumps({**view, 'window': window})})
            self.assertEqual(400, refused.status_code, window)
            self.assertTrue(refused.json()['error'])
        broken = place.with_name('speed.xlsx')
        broken.write_bytes(b'not an archive')
        refused = self.client.get(url, {**ask, 'path': f'users/{owner.pk}/temp/speed.xlsx'})
        self.assertEqual(422, refused.status_code)
        self.assertIn('illisible', refused.json()['error'])

if __name__ == '__main__':
    unittest.main()
