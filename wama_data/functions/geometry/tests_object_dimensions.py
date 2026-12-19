"""Hauteur réelle d'un objet apprise de près (`object_dimensions`).

Ce qui est gardé ici, ce sont les DÉCISIONS de la brique :
  - le facteur s'apprend sur les seules vues PROCHES, et jamais sur une seule vue ;
  - le facteur SERVI est relatif à la médiane du groupe : la part commune (biais de la caméra, hauteur
    de classe mal choisie) ne s'y glisse pas, elle appartient à la correction par portée ;
  - un facteur hors bornes est écarté et compté, jamais servi ;
  - le contrôle juge le facteur LOIN de là où il a été appris.

⭐ La scène synthétique est construite par la hauteur RÉELLE de chaque objet (la distance par la
boîte = distance vraie × hauteur de classe ÷ hauteur réelle), pas par la formule testée.
"""
import random

from django.test import SimpleTestCase

from wama_data.functions.geometry.object_dimensions import held_out_agreement, object_height_scales

CLASS_H = 1.5   # hauteur supposée de la classe


def _scene(heights, *, camera_bias=1.0, ranges=(3, 5, 7, 9, 11, 13, 18, 20, 22, 24), noise=0.0, seed=1):
    """Vues `(objet, groupe, référence, boîte)` : la référence est la distance vraie (bruitée), la
    boîte la distance que donne une hauteur de classe à un objet de hauteur réelle `h`, multipliée
    par un biais commun à toute la caméra."""
    rnd = random.Random(seed)
    out = []
    for obj, h in heights.items():
        for r in ranges:
            box = r * CLASS_H / h * camera_bias
            out.append((obj, ('front', 'car'), r * (1 + rnd.uniform(-noise, noise)), box))
    return out


class ObjectHeightScalesTest(SimpleTestCase):

    HEIGHTS = {f'o{i}': h for i, h in enumerate((1.40, 1.45, 1.50, 1.50, 1.55, 1.60, 1.45, 1.50,
                                                  1.80, 1.30, 1.50, 1.52))}

    def test_the_absolute_factor_is_the_real_height_over_the_class_height(self):
        scales, _ = object_height_scales(_scene(self.HEIGHTS))
        for obj, h in self.HEIGHTS.items():
            self.assertAlmostEqual(scales[obj]['scale'], h / CLASS_H, places=3)

    def test_a_bias_common_to_the_camera_stays_out_of_the_served_factor(self):
        """Toute la caméra lit 20 % trop loin : l'absolu l'absorbe, le relatif non — sinon la
        correction par portée et ce facteur corrigeraient deux fois le même biais."""
        plain, _ = object_height_scales(_scene(self.HEIGHTS))
        biased, _ = object_height_scales(_scene(self.HEIGHTS, camera_bias=1.2))
        for obj in self.HEIGHTS:
            self.assertAlmostEqual(biased[obj]['relative'], plain[obj]['relative'], places=3)
            self.assertNotAlmostEqual(biased[obj]['scale'], plain[obj]['scale'], places=2)

    def test_only_near_views_teach_the_factor(self):
        """Les vues lointaines portent une autre erreur (boîtes trop petites) : elles n'entrent pas."""
        obs = _scene(self.HEIGHTS)
        far_wrong = [(o, g, ref, box * 2.0) for o, g, ref, box in obs if ref > 15]
        near = [v for v in obs if v[2] <= 15]
        a, _ = object_height_scales(near + far_wrong)
        b, _ = object_height_scales(near)
        self.assertEqual({o: v['scale'] for o, v in a.items()}, {o: v['scale'] for o, v in b.items()})

    def test_an_object_seen_near_too_rarely_has_no_factor(self):
        obs = _scene(self.HEIGHTS) + [('rare', ('front', 'car'), 6.0, 5.0)] * 4
        scales, report = object_height_scales(obs)
        self.assertNotIn('rare', scales)
        self.assertEqual(report['too_few_views'], 1)

    def test_an_implausible_factor_is_counted_and_never_served(self):
        heights = dict(self.HEIGHTS, giant=3.2)   # une camionnette rangée « voiture »
        scales, report = object_height_scales(_scene(heights))
        self.assertNotIn('giant', scales)
        self.assertEqual(report['out_of_bounds'], 1)

    def test_a_small_group_falls_back_on_the_whole_population(self):
        obs = _scene(self.HEIGHTS) + [('bike', ('front', 'bicycle'), r, r * 1.4 / 1.4) for r in (3, 5, 7, 9, 11)]
        _, report = object_height_scales(obs)
        self.assertEqual(report['bases'][str(('front', 'bicycle'))]['from'], 'population')
        self.assertEqual(report['bases'][str(('front', 'car'))]['from'], 'group')


class HeldOutAgreementTest(SimpleTestCase):

    HEIGHTS = ObjectHeightScalesTest.HEIGHTS

    def test_the_factor_tightens_the_far_views_it_never_saw(self):
        obs = _scene(self.HEIGHTS, noise=0.01)
        scales, _ = object_height_scales(obs)
        check = held_out_agreement(obs, scales)
        self.assertEqual(check['objects'], len(scales))
        self.assertLess(check['mad_after'], check['mad_before'] / 2)

    def test_counter_proof_identical_objects_gain_nothing(self):
        """Contre-épreuve : des objets tous à la hauteur de classe n'ont rien à corriger."""
        obs = _scene({f'o{i}': CLASS_H for i in range(12)}, noise=0.03)
        scales, _ = object_height_scales(obs)
        check = held_out_agreement(obs, scales)
        self.assertAlmostEqual(check['mad_after'], check['mad_before'], delta=0.01)

    def test_the_catalogue_wrapper_gives_the_same_factors(self):
        """`fn` du catalogue : un tableau d'observations entre, un tableau d'objets sort — mêmes facteurs
        que le noyau, contrôle 15-25 m dans `meta`."""
        import pandas as pd
        from wama.common.catalog.data_types import DataType, TypedFrame
        from wama_data.functions.geometry.object_dimensions import object_height_scales_frame
        obs = _scene(self.HEIGHTS, noise=0.01)
        df = pd.DataFrame(obs, columns=['object', 'group', 'reference_m', 'box_m'])
        out = object_height_scales_frame(TypedFrame(df, DataType.TABLE))
        kernel, _ = object_height_scales(obs)
        self.assertEqual(dict(zip(out.df['object'], out.df['relative'])),
                         {o: v['relative'] for o, v in kernel.items()})
        self.assertIn('check_15_25m', out.meta)

    def test_without_far_views_the_check_says_so(self):
        obs = _scene(self.HEIGHTS, ranges=(3, 5, 7, 9, 11))
        scales, _ = object_height_scales(obs)
        self.assertIsNone(held_out_agreement(obs, scales)['mad_before'])


def _footprint_views(obj, length, width, n=6, dist=8.0):
    """Vues au sol d'un rectangle `length` × `width` : n vues d'un coin (face arrière + face droite) et n
    vues de dos seul — les trois points de la ligne basse de son contour."""
    corner = [(obj, 'car', dist, (-width, 0.0), (0.0, 0.0), (0.0, length))] * n
    back = [(obj, 'car', dist, (-width / 2, 0.0), (0.0, 0.0), (width / 2, 0.0))] * n
    return corner + back


class ObjectFootprintsTest(SimpleTestCase):
    """Étape 2 (2026-12-18) : largeur et longueur lues sur la ligne basse du contour."""
    DIMS = {'car': (4.5, 1.8)}

    def test_a_corner_gives_the_width_and_the_length(self):
        from wama_data.functions.geometry.object_dimensions import object_footprints
        dims, rep = object_footprints(_footprint_views('a', 4.2, 1.7), self.DIMS)
        self.assertEqual((1.7, 4.2, 6), (dims['a']['width'], dims['a']['length'], dims['a']['corners']))
        self.assertEqual(1.7, dims['a']['width_extent'], 'the smallest extent is the back seen squarely')
        self.assertEqual(1, rep['measured'])

    def test_aligned_points_are_one_face_and_too_few_views_measure_nothing(self):
        from wama_data.functions.geometry.object_dimensions import _face_lengths, object_footprints
        self.assertEqual(('face', 2.0), _face_lengths((-1.0, 0.0), (0.0, 0.0), (1.0, 0.0)))
        self.assertIsNone(_face_lengths((-1.0, 0.0), (0.0, 0.0), (0.7, 0.7)), '45° : neither a corner nor a face')
        dims, rep = object_footprints(_footprint_views('a', 4.2, 1.7, n=2), self.DIMS)   # 4 vues < 5
        self.assertEqual(({}, 1), (dims, rep['too_few_views']))

    def test_far_views_and_implausible_sizes_are_left_out(self):
        from wama_data.functions.geometry.object_dimensions import object_footprints
        dims, _ = object_footprints(_footprint_views('a', 4.2, 1.7, dist=30.0), self.DIMS)
        self.assertEqual({}, dims, 'beyond the near range the ground reference is not trusted')
        dims, _ = object_footprints(_footprint_views('b', 12.0, 1.7), self.DIMS)
        self.assertIsNone(dims['b']['length'], 'a car of 12 m is a wrong class, not a size')
        self.assertEqual(1.7, dims['b']['width'])
