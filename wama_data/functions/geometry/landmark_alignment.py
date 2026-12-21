"""
Position d'une plateforme LE LONG de sa route, lue sur des repères au sol — brique commune WAMA Data.

Question (Fabien, 2026-12-21) : la navette est-elle bien placée le long de la route ? Le latéral se
juge à la voie ; le « le long » ne se juge qu'à un repère sûr, vu par une caméra ET connu sur la carte
— un passage piéton, une ligne d'arrêt, des triangles peints. Sa méthode, à l'œil : regarder quand la
navette est AU NIVEAU d'un repère. Mise en mesure ici, pour toute plateforme et tout repère peint.

Deux étages, chacun pur (numpy) :

1. **Glissement d'une image** (`along_alignment`) : les repères vus par une caméra, projetés au sol et
   placés sous la pose de la plateforme, glissés le long de l'axe de marche jusqu'à tomber au mieux dans
   les mêmes repères de la carte (part de leur surface couverte, sur une grille). Le glissement > 0 dit
   que la carte place le repère PLUS LOIN que la caméra ne le voit : la plateforme est dessinée en
   arrière de sa vraie position. Le PLATEAU des glissements presque aussi bons est l'incertitude de
   l'image ; un second plateau loin du premier (repère répété : les bandes d'un passage, deux passages
   d'un carrefour) ou un meilleur glissement au bord de la recherche rendent l'image AMBIGUË.

2. **Au niveau du repère** (`abeam_offsets`) : le glissement d'une image mêle l'erreur de POSE de la
   plateforme et celle de la CAMÉRA, qui croît avec la distance du repère le long de la route (`m`). Au
   niveau de la caméra (`|m|` petit), la part de la caméra s'annule — quelle que soit son erreur de
   hauteur, d'inclinaison ou d'échelle — et il ne reste que la pose. Par passage : la médiane des
   glissements des images prises au niveau du repère, avec un intervalle de confiance à 95 % par
   rééchantillonnage des images (`abeam_offsets`). La PENTE du glissement avec `m`, par caméra et sur
   tous les passages (`along_slopes`), dit le reste : erreur d'échelle propre à la caméra, OU erreur de
   pose qui varie pendant le passage. Le SIGNE ne les départage pas : des caméras qui placent trop loin
   donnent une pente négative à l'avant comme à l'arrière, tout comme une pose qui dérive. Une dérive
   donne la même pente à TOUTES les caméras ; des pentes qui diffèrent d'une caméra à l'autre sont
   propres aux caméras ; un contrôle indépendant de la pose (longueur au sol d'un repère connu) départage.

   ⚠ L'intervalle d'un passage est une BORNE BASSE de son incertitude : les images rééchantillonnées sont
   des images consécutives d'un même passage, traitées comme indépendantes ; et la part restante de la
   caméra au niveau du repère (pente × `abs_m_p50`) n'y entre pas — elle se lit à côté.

Ce que la mesure NE sépare pas, et qui entre dans son budget d'incertitude : un décalage du montage de
la caméra le long de la plateforme, un décalage d'horloge entre vidéo et GPS (il vaut vitesse × délai :
des passages à vitesses différentes le séparent), une erreur de lacet de la caméra (distance latérale du
repère × tangente de l'erreur), et le géoréférencement de la carte elle-même.
"""
from __future__ import annotations

import numpy as np

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import (FunctionSpec, PortSpec, ParamSpec,
                                                  FunctionCategory, register)

#: Recherche du glissement (m) : au-delà, un autre repère de la carte répond mieux que le bon.
SEARCH_M = 8.0
#: Une image n'est retenue que si ce plateau (m) reste étroit — au-delà, le repère ne contraint pas.
MAX_PLATEAU_M = 2.0
#: « Au niveau » d'un repère : son milieu à moins de cette distance (m) de la caméra le long de la route.
ABEAM_M = 3.0


def polygon_mask(polygon, xs, ys):
    """Cellules (centres `xs` × `ys`, indexées [x, y]) à l'intérieur d'un polygone [(x, y), …] — règle
    pair-impair, sans dépendance géométrique (un polygone auto-intersecté reste lisible)."""
    X, Y = np.meshgrid(np.asarray(xs, float), np.asarray(ys, float), indexing='ij')
    inside = np.zeros(X.shape, dtype=bool)
    pts = [tuple(map(float, p)) for p in polygon]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        if y1 == y2:
            continue
        crosses = (y1 > Y) != (y2 > Y)
        x_at = x1 + (Y - y1) * (x2 - x1) / (y2 - y1)
        inside ^= crosses & (X < x_at)
    return inside


def along_alignment(observed, reference, *, search_m=SEARCH_M, step_m=0.1, cell_m=0.05, min_cover=0.5,
                    plateau_share=0.95):
    """Glissement LE LONG d'un axe qui pose au mieux des repères OBSERVÉS sur leur RÉFÉRENCE.

    `observed`, `reference` = [[(x, y), …], …], polygones dans un même repère où y est l'axe de marche
    (x latéral). Rend None (rien d'observé, ou moins de `min_cover` de la surface observée tombe dans la
    référence au meilleur glissement), sinon {'shift_m', 'plateau_m', 'cover', 'ambiguous',
    'at_search_edge'} : `shift_m` > 0 = la référence est PLUS LOIN le long de l'axe que ne la place
    l'observation ; `plateau_m` = étendue des glissements à au moins `plateau_share` du meilleur, autour
    de lui (l'incertitude) ; `ambiguous` = un autre glissement hors de ce plateau fait presque aussi
    bien ; `at_search_edge` = le plateau touche le bord de la recherche (le vrai optimum peut être
    au-delà)."""
    observed = [p for p in observed if len(p) >= 3]
    reference = [p for p in reference if len(p) >= 3]
    if not observed or not reference:
        return None
    ox = [float(x) for p in observed for x, _ in p]
    oy = [float(y) for p in observed for _, y in p]
    k = int(round(search_m / cell_m))
    xs = np.arange(min(ox), max(ox) + cell_m, cell_m) + cell_m / 2
    ys = np.arange(min(oy) - search_m, max(oy) + search_m + cell_m, cell_m) + cell_m / 2
    ny = len(ys) - 2 * k
    if ny <= 0:
        return None
    obs = np.zeros((len(xs), ny), dtype=bool)
    for p in observed:
        obs |= polygon_mask(p, xs, ys[k:k + ny])
    area = int(obs.sum())
    if area == 0:
        return None
    ref = np.zeros((len(xs), len(ys)), dtype=bool)
    for p in reference:
        ref |= polygon_mask(p, xs, ys)
    step = max(1, int(round(step_m / cell_m)))
    offs = list(range(-k, k + 1, step))
    cover = np.array([(obs & ref[:, k + o:k + o + ny]).sum() / area for o in offs])
    best = float(cover.max())
    if best < min_cover:
        return None
    lo = hi = int(cover.argmax())
    while lo > 0 and cover[lo - 1] >= plateau_share * best:
        lo -= 1
    while hi < len(offs) - 1 and cover[hi + 1] >= plateau_share * best:
        hi += 1
    outside = np.concatenate([cover[:lo], cover[hi + 1:]])
    return {'shift_m': round((offs[lo] + offs[hi]) / 2 * cell_m, 3),
            'plateau_m': round((offs[hi] - offs[lo]) * cell_m, 3),
            'cover': round(best, 3),
            'ambiguous': bool(outside.size and outside.max() >= plateau_share * best),
            'at_search_edge': bool(lo == 0 or hi == len(offs) - 1)}


def alignment_rejection(alignment, *, max_plateau_m=MAX_PLATEAU_M):
    """Pourquoi une image ne compte pas — `'ambiguous'`, `'at_search_edge'` ou `'wide_plateau'` (dans cet
    ordre de priorité) — ou None quand elle compte. Un glissement absent (None) n'est pas jugé ici."""
    if alignment['ambiguous']:
        return 'ambiguous'
    if alignment['at_search_edge']:
        return 'at_search_edge'
    if alignment['plateau_m'] > max_plateau_m:
        return 'wide_plateau'
    return None


def usable_alignment(alignment, *, max_plateau_m=MAX_PLATEAU_M):
    """Une image compte-t-elle ? Ni ambiguë, ni au bord de la recherche, plateau étroit."""
    return alignment is not None and alignment_rejection(alignment, max_plateau_m=max_plateau_m) is None


def _pass_order(key):
    """Ordre des passages : numérique quand la clé est un nombre (« 2 » avant « 10 »), sinon alphabétique."""
    text = str(key)
    return (0, int(text), '') if text.isdigit() else (1, 0, text)


def _bootstrap_median(values, *, n_boot, seed):
    rng = np.random.default_rng(seed)
    values = np.asarray(values, float)
    meds = np.median(values[rng.integers(0, len(values), (n_boot, len(values)))], axis=1)
    lo, hi = np.percentile(meds, [2.5, 97.5])
    return float(lo), float(hi)


def abeam_offsets(observations, *, abeam_m=ABEAM_M, min_frames=1, n_boot=400, seed=0):
    """Erreur de pose LE LONG de la route, par passage, lue sur les images prises AU NIVEAU d'un repère.

    `observations` = [(passage, caméra, glissement (m), m (m))] — `m` = milieu des repères vus le long
    de la route, relatif à la caméra. Rend [{'pass', 'frames', 'offset_m', 'ci95_m', 'sigma_m',
    'abs_m_p50', 'cameras'}] trié par passage : `offset_m` > 0 = la plateforme est dessinée en
    ARRIÈRE de sa vraie position ; `ci95_m` = intervalle à 95 % par rééchantillonnage des images (None
    sous trois images : une ou deux images ne disent pas leur dispersion) ; `sigma_m` = sa demi-largeur
    / 1,96 (None de même) — l'écart-type de la MÉDIANE, borne basse (images consécutives traitées comme
    indépendantes, cf. en-tête) ; `abs_m_p50` = distance médiane du repère à la caméra, le long de la
    route (ce qui reste de la part de la caméra est au plus pente × cette distance, cf. `along_slopes`)."""
    by_pass = {}
    for key, camera, shift, m in observations:
        if shift is None or m is None or abs(m) > abeam_m:
            continue
        by_pass.setdefault(key, []).append((camera, float(shift), float(m)))
    out = []
    for key in sorted(by_pass, key=_pass_order):
        rows = by_pass[key]
        if len(rows) < min_frames:
            continue
        shifts = [s for _, s, _ in rows]
        line = {'pass': key, 'frames': len(rows), 'offset_m': round(float(np.median(shifts)), 2),
                'ci95_m': None, 'sigma_m': None,
                'abs_m_p50': round(float(np.median([abs(m) for _, _, m in rows])), 2),
                'cameras': sorted({c for c, _, _ in rows})}
        if len(rows) >= 3:
            lo, hi = _bootstrap_median(shifts, n_boot=n_boot, seed=seed)
            line['ci95_m'] = [round(lo, 2), round(hi, 2)]
            line['sigma_m'] = round((hi - lo) / 2 / 1.96, 2)
        out.append(line)
    return out


def along_slopes(observations, abeam, *, min_passes=3, n_boot=400, seed=0):
    """Pente du glissement avec la distance du repère le long de la route, par caméra.

    `observations` comme `abeam_offsets` ; `abeam` = sa sortie. Pour chaque caméra : droite par
    l'origine de (glissement − erreur de pose du passage au niveau du repère) contre `m`, sur tous les
    passages qui ont cette erreur. Rend {caméra: {'passes', 'frames', 'slope', 'ci95', 'm_range'}} —
    `ci95` par rééchantillonnage des PASSAGES (None sous `min_passes`). Lecture : une pente propre à
    une caméra = son erreur d'échelle le long de la route (−0,2 : elle place 20 % trop loin devant elle,
    ou trop loin derrière elle si elle regarde en arrière) ; une pose qui VARIE pendant le passage donne
    la même pente à toutes les caméras. Le signe seul ne départage pas (cf. en-tête du module)."""
    ref = {line['pass']: line['offset_m'] for line in abeam}
    by_cam = {}
    for key, camera, shift, m in observations:
        if shift is None or m is None or key not in ref:
            continue
        by_cam.setdefault(camera, {}).setdefault(key, []).append((float(m), float(shift) - ref[key]))
    rng = np.random.default_rng(seed)
    out = {}
    for camera, passes in sorted(by_cam.items()):
        keys = sorted(passes, key=_pass_order)
        pts = [p for k in keys for p in passes[k]]
        ms = np.array([p[0] for p in pts])
        ys = np.array([p[1] for p in pts])
        denom = float((ms * ms).sum())
        if denom == 0.0:
            continue
        line = {'passes': len(keys), 'frames': len(pts), 'slope': round(float((ms * ys).sum() / denom), 3),
                'ci95': None, 'm_range': [round(float(ms.min()), 1), round(float(ms.max()), 1)]}
        if len(keys) >= min_passes:
            boots = []
            for _ in range(n_boot):
                pick = [passes[keys[i]] for i in rng.integers(0, len(keys), len(keys))]
                bm = np.array([p[0] for grp in pick for p in grp])
                by = np.array([p[1] for grp in pick for p in grp])
                d = float((bm * bm).sum())
                if d > 0:
                    boots.append(float((bm * by).sum() / d))
            if boots:
                lo, hi = np.percentile(boots, [2.5, 97.5])
                line['ci95'] = [round(float(lo), 3), round(float(hi), 3)]
        out[camera] = line
    return out


def abeam_offset_frame(observations: TypedFrame, *, abeam_m=ABEAM_M) -> TypedFrame:
    """Wrapper FunctionSpec : une ligne par passage."""
    import pandas as pd
    df = observations.df
    res = abeam_offsets(zip(df['pass'], df['camera'], df['shift_m'], df['m']), abeam_m=abeam_m)
    return TypedFrame(pd.DataFrame(res), DataType.TABLE,
                      meta={'slopes': along_slopes(zip(df['pass'], df['camera'], df['shift_m'], df['m']), res)})


ABEAM_OFFSET_SPEC = register(FunctionSpec(
    key='landmark_abeam_offset',
    name="Position le long de la route, au niveau d'un repère",
    description="Mesure, contre des repères au sol connus sur une carte (passages piétons segmentés sur une "
                "orthophoto), l'erreur de position d'une plateforme LE LONG de sa route : pour chaque image, "
                "le glissement qui pose les repères vus par une caméra sur ceux de la carte ; par passage, "
                "la médiane des glissements des images prises AU NIVEAU du repère, où l'erreur de distance "
                "des caméras s'annule, avec son intervalle de confiance (borne basse : images consécutives "
                "rééchantillonnées comme indépendantes). La pente avec la distance du repère, par caméra, "
                "mêle l'erreur d'échelle propre à une caméra et une pose qui varie pendant le passage, qui "
                "donne la même pente à toutes les caméras.",
    category=FunctionCategory.INDICATOR,
    tags=['geometry', 'placement-quality', 'ground-truth', 'markings', 'pose', 'uncertainty'],
    inputs=[
        PortSpec('observations', DataType.TABLE, required_fields=['pass', 'camera', 'shift_m', 'm'],
                 description="Une ligne par image retenue (`usable_alignment`) : passage, caméra, glissement "
                             "le long de la route (m, > 0 : la carte place le repère plus loin) et milieu "
                             "des repères vus, le long de la route, relatif à la caméra (m)."),
    ],
    outputs=[
        PortSpec('passes', DataType.TABLE,
                 produced_fields=['pass', 'frames', 'offset_m', 'ci95_m', 'sigma_m', 'abs_m_p50', 'cameras'],
                 description="Une ligne par passage : erreur de pose le long de la route (m, > 0 : la "
                             "plateforme est dessinée en arrière), intervalle à 95 % et σ de la médiane par "
                             "rééchantillonnage des images (borne basse). Pentes par caméra dans "
                             "`meta['slopes']`.",
                 estimates='offset', estimate_field='offset_m',
                 uncertainty={'field': 'sigma_m'},
                 derived_from=['gps', 'image', 'segmentation', 'orthophoto']),
    ],
    params=[
        ParamSpec('abeam_m', 'float', ABEAM_M, 0.5, 10.0, unit='m',
                  description="Un repère est « au niveau » de la caméra quand son milieu est à moins de "
                              "cette distance d'elle, le long de la route.",
                  label='Au niveau du repère'),
    ],
    cost={'cpu_bound': True},
    fn=abeam_offset_frame,
))
