"""Tests des fonctions pures de `trajectory_offset`.

POURQUOI CE FICHIER A ÉTÉ RÉÉCRIT (2026-08-21)
    Il était un SCRIPT autonome : il chargeait le module par chemin
    (`spec.loader.exec_module`) puis exécutait ses contrôles au niveau module, en terminant par
    `sys.exit()`. Or son nom commence par « tests », donc le découvreur de Django l'importait —
    et l'import déclenchait deux pannes, dont une que le diagnostic initial n'avait pas vue :

      1. `exec_module` RÉ-EXÉCUTE le module déjà importé par `driving/__init__.py`, donc rejoue
         `register(FunctionSpec(...))` → « FunctionSpec dupliqué : trajectory_offset ».
         La garde du catalogue faisait exactement son travail : elle SIGNALAIT le double chargement.
      2. plus grave : `sys.exit()` au niveau module aurait **tué le lanceur de tests** même une
         fois le doublon réglé.

    La justification d'origine du chargement par chemin (« importer le paquet déclencherait
    l'auto-déclaration des FunctionSpec, donc Django ») était inexacte : `function_catalog` et
    `data_types` sont du Python pur, sans Django. Ce qui gênait était l'effet de bord
    d'enregistrement — or Python met les modules en cache, donc un import NORMAL ne l'exécute
    qu'une fois. D'où la réécriture en `unittest` avec import ordinaire.

    Effet secondaire souhaitable : ces 22 contrôles rejoignent la suite (`manage.py test`), alors
    qu'ils en étaient exclus et ne tournaient que si quelqu'un pensait à lancer le script.
"""
import math
import unittest

from . import trajectory_offset as oa


class DecompositionTest(unittest.TestCase):
    """1. Décomposition global/local."""

    REC = {
        "global": {"de_m": 3.0, "dn_m": -1.0, "n": 30},
        "per_window": {
            "0": {"de_m": 3.0, "dn_m": -1.0, "n": 10},   # pile la médiane -> local nul
            "1": {"de_m": 8.0, "dn_m": -1.0, "n": 12},   # +5 m est en local
            "2": {"de_m": 1.0, "dn_m": 1.0, "n": 8},     # -2 est / +2 nord
        },
    }

    def setUp(self):
        self.d = oa.decompose(self.REC)

    def test_biais_camera_est_la_mediane_globale(self):
        self.assertEqual(self.d["camera"], {"de_m": 3.0, "dn_m": -1.0})

    def test_fenetre_a_la_mediane_donne_un_local_nul(self):
        self.assertEqual(self.d["gps_local"]["0"], {"de_m": 0.0, "dn_m": 0.0, "n": 10})

    def test_fenetre_1_cinq_metres_est(self):
        self.assertAlmostEqual(self.d["gps_local"]["1"]["de_m"], 5.0, places=9)

    def test_fenetre_2_deux_ouest_deux_nord(self):
        self.assertAlmostEqual(self.d["gps_local"]["2"]["de_m"], -2.0, places=9)
        self.assertAlmostEqual(self.d["gps_local"]["2"]["dn_m"], 2.0, places=9)

    def test_rec_vide(self):
        self.assertEqual(oa.decompose({}),
                         {"camera": {"de_m": 0.0, "dn_m": 0.0}, "gps_local": {}})


class AncresTest(unittest.TestCase):
    """2. Ancres et rétraction par masquage."""

    WINS = [
        {"lat": 45.75, "lon": 4.83, "t_enter": 10.0, "t_exit": 20.0},
        {"lat": 45.76, "lon": 4.84, "t_enter": 110.0, "t_exit": 130.0},
        {"lat": 45.77, "lon": 4.85, "t_enter": 210.0, "t_exit": 230.0},
    ]

    def setUp(self):
        self.d = oa.decompose(DecompositionTest.REC)
        self.sans_masque = oa.build_anchors(self.WINS, self.d)

    def test_trois_ancres(self):
        self.assertEqual(len(self.sans_masque), 3)

    def test_ts_est_le_milieu_de_traversee(self):
        self.assertEqual(self.sans_masque[0]["ts"], 15.0)
        self.assertEqual(self.sans_masque[1]["ts"], 120.0)

    def test_triees_par_temps(self):
        ts = [x["ts"] for x in self.sans_masque]
        self.assertEqual(ts, sorted(ts))

    def test_sans_masque_alpha_vaut_un(self):
        self.assertTrue(all(x["alpha"] == 1.0 for x in self.sans_masque))

    def test_ciel_degage_annule_la_correction(self):
        # Ciel dégagé sur la fenêtre 1 -> correction rétractée ; canyon sur la 2 -> pleine.
        a = oa.build_anchors(self.WINS, self.d, mask_by_key={"0": 0.0, "1": 0.0, "2": 24.0})
        w1 = [x for x in a if x["ts"] == 120.0][0]
        self.assertEqual(w1["de_m"], 0.0)
        self.assertEqual(w1["alpha"], 0.0)

    def test_canyon_profond_plafonne_alpha_a_un(self):
        a = oa.build_anchors(self.WINS, self.d, mask_by_key={"0": 0.0, "1": 0.0, "2": 24.0})
        w2 = [x for x in a if x["ts"] == 220.0][0]
        self.assertEqual(w2["alpha"], 1.0)

    def test_fenetre_hors_index_ignoree(self):
        self.assertEqual(
            oa.build_anchors([], {"gps_local": {"7": {"de_m": 1, "dn_m": 1, "n": 1}}}), [])

    def test_rapport_coherent(self):
        rep = oa.correction_report(self.sans_masque)
        self.assertEqual(rep["n_anchors"], 3)
        self.assertGreater(rep["max_shift_m"], 0)


class InterpolationTest(unittest.TestCase):
    """3. Interpolation et bornes."""

    ANCHORS = [{"ts": 0.0, "de_m": 0.0, "dn_m": 0.0, "n": 10, "alpha": 1.0},
               {"ts": 100.0, "de_m": 10.0, "dn_m": -4.0, "n": 10, "alpha": 1.0}]

    def test_milieu_a_poids_egaux_donne_la_moitie(self):
        de, dn = oa.offset_at(self.ANCHORS, 50.0)
        self.assertAlmostEqual(de, 5.0, places=6)
        self.assertAlmostEqual(dn, -2.0, places=6)

    def test_avant_la_premiere_ancre_maintien(self):
        self.assertEqual(oa.offset_at(self.ANCHORS, -999.0), (0.0, 0.0))

    def test_apres_la_derniere_maintien(self):
        self.assertEqual(oa.offset_at(self.ANCHORS, 9999.0), (10.0, -4.0))

    def test_aucune_ancre_offset_nul(self):
        self.assertEqual(oa.offset_at([], 42.0), (0.0, 0.0))


class SigneTest(unittest.TestCase):
    """4. SIGNE — le point critique : une inversion ici décale toute la trace."""

    def test_offset_est_negatif_deplace_vers_l_ouest(self):
        # Le passage vu par la caméra est projeté 5 m à l'EST du vrai (ortho) :
        #   de = ortho - camera = -5  ->  la position supposée était 5 m trop à l'est
        #   -> la correction doit ramener le véhicule vers l'OUEST (longitude qui diminue).
        anch = [{"ts": 0.0, "de_m": -5.0, "dn_m": 0.0, "n": 5, "alpha": 1.0}]
        corr = oa.correct_track([{"ts": 0.0, "lat": 45.75, "lon": 4.83}], anch)
        self.assertLess(corr[0]["lon"], 4.83)
        shift_m = (corr[0]["lon"] - 4.83) * 111320.0 * math.cos(math.radians(45.75))
        self.assertAlmostEqual(shift_m, -5.0, delta=0.01)

    def test_original_preserve_et_tracabilite(self):
        anch = [{"ts": 0.0, "de_m": -5.0, "dn_m": 0.0, "n": 5, "alpha": 1.0}]
        corr = oa.correct_track([{"ts": 0.0, "lat": 45.75, "lon": 4.83}], anch)
        self.assertEqual(corr[0]["lat_raw"], 45.75)
        self.assertEqual(corr[0]["lon_raw"], 4.83)
        self.assertEqual(corr[0]["corr_de_m"], -5.0)

    def test_dn_positif_augmente_la_latitude(self):
        anch = [{"ts": 0.0, "de_m": 0.0, "dn_m": 8.0, "n": 5, "alpha": 1.0}]
        c = oa.correct_track([{"ts": 0.0, "lat": 45.75, "lon": 4.83}], anch)
        self.assertGreater(c[0]["lat"], 45.75)
        self.assertAlmostEqual((c[0]["lat"] - 45.75) * 111320.0, 8.0, delta=0.01)


class RobustesseTest(unittest.TestCase):
    """5. Robustesse."""

    def test_trace_vide(self):
        self.assertEqual(oa.correct_track([], InterpolationTest.ANCHORS), [])

    def test_sans_ancre_trace_inchangee(self):
        track = [{"ts": 0.0, "lat": 45.75, "lon": 4.83}]
        self.assertEqual(oa.correct_track(track, []), track)

    def test_point_sans_coordonnees_tolere(self):
        self.assertIsNone(
            oa.correct_track([{"ts": 1.0}], InterpolationTest.ANCHORS)[0].get("lat"))


class MasqueAbsentTest(unittest.TestCase):
    """6. Masque ABSENT ≠ ciel dégagé — garde contre une panne SILENCIEUSE.

    Si le réseau de masquage est indisponible, une fenêtre est simplement ABSENTE du dict. La
    traiter comme « ciel dégagé » annulerait toute la correction sans que rien ne le signale.
    """

    def setUp(self):
        self.d = oa.decompose(DecompositionTest.REC)

    def test_masque_absent_preserve_la_correction(self):
        a = oa.build_anchors(AncresTest.WINS, self.d, mask_by_key={"2": 24.0})
        w1 = [x for x in a if x["ts"] == 120.0][0]
        self.assertEqual(w1["alpha"], 1.0)
        self.assertAlmostEqual(w1["de_m"], 5.0, places=9)

    def test_masque_explicitement_nul_retracte(self):
        a = oa.build_anchors(AncresTest.WINS, self.d, mask_by_key={"1": 0.0})
        w1 = [x for x in a if x["ts"] == 120.0][0]
        self.assertEqual(w1["alpha"], 0.0)


class CleTemporelleDeclareeTest(unittest.TestCase):
    """7. La clé temporelle DÉCLARÉE est celle que le code sert (ajouté le 2026-09-09).

    Le port `track` exigeait `ts` alors qu'un `geo_track` porte `time` par définition de son type
    (`CANONICAL_FIELDS`) — corrigé le 09/09. Mais les 25 contrôles ci-dessus alimentent TOUS
    `correct_track` avec `ts` : la forme que la fonction ANNONCE désormais n'était exercée nulle
    part, et la déclaration pouvait re-diverger du code sans qu'aucun test ne tombe.

    ⚠ Le repli sur `ts` n'est PAS une dette à résorber : les traces déjà écrites par cam_analyzer
    le portent. Les deux formes doivent donc marcher, et c'est ce que ce bloc atteste — pas
    « `time` a remplacé `ts` ».
    """

    ANCRES = [{"ts": 0.0, "de_m": -5.0, "dn_m": 0.0, "n": 5, "alpha": 1.0},
              {"ts": 100.0, "de_m": -5.0, "dn_m": 0.0, "n": 5, "alpha": 1.0}]

    def test_la_DECLARATION_du_port_track_exige_bien_time(self):
        port = [p for p in oa.SPEC.inputs if p.key == 'track'][0]
        self.assertIn('time', port.required_fields)
        self.assertNotIn('ts', port.required_fields,
                         "le port `track` est un geo_track : son champ temporel est `time`")

    def test_une_trace_clee_sur_TIME_est_bien_corrigee(self):
        """Sans ce contrôle, la forme déclarée pouvait ressortir INCHANGÉE en silence."""
        corr = oa.correct_track([{"time": 50.0, "lat": 45.75, "lon": 4.83}], self.ANCRES)
        self.assertAlmostEqual(corr[0]["corr_de_m"], -5.0, places=9)
        self.assertLess(corr[0]["lon"], 4.83)          # -5 m est = vers l'ouest
        self.assertEqual(corr[0]["lon_raw"], 4.83)

    def test_le_repli_sur_TS_donne_EXACTEMENT_le_meme_resultat(self):
        par_time = oa.correct_track([{"time": 50.0, "lat": 45.75, "lon": 4.83}], self.ANCRES)
        par_ts = oa.correct_track([{"ts": 50.0, "lat": 45.75, "lon": 4.83}], self.ANCRES)
        self.assertAlmostEqual(par_time[0]["lon"], par_ts[0]["lon"], places=12)
        self.assertAlmostEqual(par_time[0]["lat"], par_ts[0]["lat"], places=12)

    def test_time_PRIME_sur_ts_quand_les_deux_sont_la(self):
        """Ordre de lecture non ambigu : le canonique gagne, le repli ne sert qu'en son absence.

        Les deux clés portent ici des instants qui donnent des offsets DIFFÉRENTS — sans cet
        écart, le contrôle passerait quelle que soit la clé lue, et n'attesterait rien.
        """
        ancres = [{"ts": 0.0, "de_m": 0.0, "dn_m": 0.0, "n": 5, "alpha": 1.0},
                  {"ts": 100.0, "de_m": -10.0, "dn_m": 0.0, "n": 5, "alpha": 1.0}]
        p = oa.correct_track(
            [{"time": 100.0, "ts": 0.0, "lat": 45.75, "lon": 4.83}], ancres)[0]
        self.assertAlmostEqual(p["corr_de_m"], -10.0, places=9)


if __name__ == "__main__":       # exécution directe encore possible
    unittest.main(verbosity=2)


class PerPassDecompositionTest(unittest.TestCase):
    """Recalage ortho PAR PASSAGE (2026-10-01) : un biais caméra suit le cap, une erreur GPS est
    géographique. Cas réel : 14 traversées du même carrefour, dans les deux sens."""

    def _passes(self, gps_north_m, camera_along_m):
        """Navette 4 m trop au SUD (erreur GPS) + biais caméra fixe, passages nord puis sud."""
        out = []
        for i, hd in enumerate((5.0, 185.0, 6.0, 184.0)):
            # écart le long de la marche = biais caméra + projection de l'erreur GPS sur le cap
            along = camera_along_m + gps_north_m * math.cos(math.radians(hd))
            out.append({'key': str(i), 'ts': 100.0 * i, 'heading_deg': hd, 'along_m': along, 'n': 10})
        return out

    def test_a_geographic_gps_error_is_recovered_and_the_camera_bias_removed(self):
        dec = oa.decompose_passes(self._passes(gps_north_m=4.0, camera_along_m=-0.5))
        self.assertTrue(dec['camera']['separable'])
        self.assertAlmostEqual(dec['camera']['along_m'], -0.5, places=1)
        for v in dec['gps_local'].values():       # chaque passage : avancer la navette de 4 m au NORD
            self.assertAlmostEqual(v['dn_m'], 4.0, delta=0.15)
            # seule la composante LE LONG de la marche est mesurée : rapportée au cap (5-6°),
            # elle laisse ~0,4 m vers l'est — le latéral relève du recalage voie + carte
            self.assertAlmostEqual(v['de_m'], 0.0, delta=0.5)

    def test_passes_in_a_single_direction_are_not_separable(self):
        same_way = [p for p in self._passes(4.0, -0.5) if p['heading_deg'] < 90]
        dec = oa.decompose_passes(same_way)
        self.assertFalse(dec['camera']['separable'])
        self.assertEqual(dec['gps_local'], {}, "rien n'est attribué au GPS quand on ne peut pas trancher")

    def test_no_pass_gives_no_correction(self):
        self.assertEqual(oa.decompose_passes([])['gps_local'], {})

    def test_anchors_take_the_gps_time_of_the_pass_not_the_window(self):
        dec = oa.decompose_passes(self._passes(4.0, 0.0))
        wins = [{'t_enter': 0.0, 't_exit': 9999.0}] * 4     # bornes VIDÉO : ne doivent pas servir
        anchors = oa.build_anchors(wins, dec, reach_s=60.0)
        self.assertEqual([a['ts'] for a in anchors], [0.0, 100.0, 200.0, 300.0])
        self.assertTrue(all(a['reach_s'] == 60.0 for a in anchors))


class AnchorReachTest(unittest.TestCase):
    A = [{'ts': 100.0, 'de_m': 0.0, 'dn_m': 4.0, 'n': 10, 'reach_s': 60.0},
         {'ts': 400.0, 'de_m': 0.0, 'dn_m': -2.0, 'n': 10, 'reach_s': 60.0}]

    def test_full_correction_at_the_pass_and_none_far_from_it(self):
        self.assertEqual(oa.offset_at(self.A, 100.0), (0.0, 4.0))
        self.assertEqual(oa.offset_at(self.A, 250.0), (0.0, 0.0), "entre deux passages lointains : rien")
        self.assertEqual(oa.offset_at(self.A, 0.0), (0.0, 0.0), "jamais d'extrapolation ni de maintien")

    def test_the_correction_fades_linearly_within_the_reach(self):
        self.assertAlmostEqual(oa.offset_at(self.A, 130.0)[1], 2.0)
        self.assertAlmostEqual(oa.offset_at(self.A, 370.0)[1], -1.0)

    def test_anchors_without_reach_keep_the_historical_interpolation(self):
        old = [{k: v for k, v in a.items() if k != 'reach_s'} for a in self.A]
        self.assertAlmostEqual(oa.offset_at(old, 250.0)[1], 1.0)
        self.assertEqual(oa.offset_at(old, 0.0), (0.0, 4.0))

    def test_an_independent_measure_checks_the_correction_by_its_spread(self):
        """`correction_check` (2026-12-23) : la même mesure par passage avant et après la correction, sur
        les passages mesurés des deux côtés. Ce qui reste commun à tous (l'erreur de l'instrument du
        contrôle, ici −1 m) ne compte pas — seule la dispersion."""
        before = {'1': -3.0, '2': 1.0, '5': -1.0, '9': 0.5}
        after = {'1': -1.2, '2': -0.8, '5': -1.0}
        check = oa.correction_check(before, after)
        self.assertEqual(check['passes'], 3, "le passage 9 n'est pas mesuré après : écarté")
        self.assertGreater(check['sd_before_m'], check['sd_after_m'])
        self.assertEqual(check['sd_after_m'], 0.2)
        self.assertEqual(oa.correction_check({'1': 1.0}, {'1': 0.0}),
                         {'passes': 1, 'sd_before_m': None, 'sd_after_m': None})

    def test_fallback_anchors_enter_only_where_no_primary_anchor_reaches(self):
        """`fill_unreached` (2026-12-23) : une ancre d'une autre source n'entre que hors de portée de chaque
        ancre principale — elle ne se mélange donc jamais à une ancre principale en son instant."""
        primary = [{'ts': 100.0, 'de_m': 0.0, 'dn_m': 2.0, 'n': 5, 'alpha': 1.0, 'reach_s': 60.0}]
        fallback = [{'ts': 130.0, 'de_m': 0.0, 'dn_m': -1.0, 'n': 9, 'alpha': 0.5, 'reach_s': 60.0},
                    {'ts': 300.0, 'de_m': 1.0, 'dn_m': 0.0, 'n': 9, 'alpha': 0.5, 'reach_s': 60.0},
                    {'ts': 40.0, 'de_m': 1.0, 'dn_m': 0.0, 'n': 9, 'alpha': 0.5, 'reach_s': 60.0}]
        anchors, kept = oa.fill_unreached(primary, fallback)
        self.assertEqual([a['ts'] for a in kept], [300.0, 40.0], "130 s est à moins de 60 s de l'ancre principale")
        self.assertEqual([a['ts'] for a in anchors], [40.0, 100.0, 300.0])
        self.assertEqual(oa.offset_at(anchors, 100.0), (0.0, 2.0), "l'ancre principale seule en son instant")
        self.assertEqual(oa.offset_at(anchors, 300.0), (1.0, 0.0))
        # à 60 s pile, le poids de l'ancre principale est nul (`offset_at`) : l'ancre de repli entre
        self.assertEqual(len(oa.fill_unreached(primary, [dict(fallback[0], ts=160.0)])[1]), 1)
        # une ancre principale sans portée (interpolation historique) atteint tout : rien n'entre
        self.assertEqual(oa.fill_unreached([{'ts': 100.0, 'de_m': 0.0, 'dn_m': 0.0, 'n': 1}], fallback)[1], [])
        self.assertEqual(oa.fill_unreached([], fallback)[1], fallback)

    def test_the_display_mirror_computes_the_same_offsets(self):
        """`_orthoOffsetAt` (index.js) est un miroir : on l'exécute (V8) sur les mêmes ancres."""
        import re
        from pathlib import Path
        try:
            from py_mini_racer import MiniRacer
        except ImportError:
            self.skipTest('py_mini_racer absent')
        src = (Path(__file__).resolve().parents[3]
               / 'wama_lab/cam_analyzer/static/cam_analyzer/js/index.js').read_text(encoding='utf-8')
        start = src.index('function _orthoOffsetAt(')
        body = src[start:src.index('\n    }\n', start) + 6]
        ctx = MiniRacer()
        ctx.eval(body)
        import json
        for anchors in (self.A, [{k: v for k, v in a.items() if k != 'reach_s'} for a in self.A]):
            for ts in (0.0, 100.0, 130.0, 250.0, 370.0, 500.0):
                js = ctx.eval(f'_orthoOffsetAt({json.dumps(anchors)}, {ts})')
                py = oa.offset_at(anchors, ts)
                self.assertAlmostEqual(js[0], py[0], places=9, msg=f'ts={ts}')
                self.assertAlmostEqual(js[1], py[1], places=9, msg=f'ts={ts}')
