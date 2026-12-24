"""
Position d'une plateforme LE LONG de sa route, lue sur des repères au sol — brique commune WAMA Data.

Question (Fabien, 2026-12-21) : la navette est-elle bien placée le long de la route ? Le latéral se
juge à la voie ; le « le long » ne se juge qu'à un repère sûr, vu par une caméra ET connu sur la carte
— un passage piéton, une ligne d'arrêt, des triangles peints. Sa méthode, à l'œil : regarder quand la
navette est AU NIVEAU d'un repère. Mise en mesure ici, pour toute plateforme et tout repère peint.

Quatre étages, chacun pur (numpy) :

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
   glissements des images prises au niveau du repère (`abeam_offsets`). La PENTE du glissement avec `m`,
   par caméra et sur tous les passages (`along_slopes`), dit le reste : erreur d'échelle propre à la
   caméra, OU erreur de pose qui varie pendant le passage. Le SIGNE ne les départage pas : des caméras qui
   placent trop loin donnent une pente négative à l'avant comme à l'arrière, tout comme une pose qui
   dérive. Une dérive donne la même pente à TOUTES les caméras ; des pentes qui diffèrent d'une caméra à
   l'autre sont propres aux caméras ; un contrôle indépendant de la pose (longueur au sol d'un repère
   connu) départage.

3. **Incertitude d'un passage** (`with_camera_part`, décision de Fabien du 2026-12-22, « a + b »), en
   deux parts combinées comme le fait le GUM (incertitude-type composée, racine de la somme des carrés) :
   - la part des IMAGES (type A) : rééchantillonnage par BLOCS de `BLOCK_S` secondes, jamais image par
     image — des images à une demi-seconde d'intervalle voient le même repère sous la même pose et
     partagent leur erreur ; les compter comme indépendantes donnait une borne basse (revérification du
     2026-12-21). Sous `MIN_BLOCKS` blocs, le passage ne dit pas sa dispersion ;
   - la part de la CAMÉRA (type B) : au niveau du repère, ce qui reste de l'erreur d'échelle de la caméra
     vaut au plus |pente| × |m|, la pente prise au bout le plus défavorable de son intervalle ; bornée,
     elle compte comme une loi uniforme sur ± cette borne (écart-type borne / √3).
   Ce qui reste HORS de l'intervalle, et ne se lit qu'en comparant les passages entre eux : ce que tous
   les passages d'un même repère partagent (géoréférencement de la carte, peinture du repère).

4. **Longueur d'un repère entier** (`length_matching_value`, 2026-12-23) : le contrôle indépendant de la
   pose annoncé au 2. Une bande de passage piéton, parallèle à la route, a sur la carte la largeur du
   passage ; vue entière par une caméra, sa longueur au sol ne dépend que de la caméra (tangage, hauteur),
   pas de la pose — ses deux bouts sont vus au même instant. Le tangage qui lui rend sa longueur est une
   mesure de la caméra sur un repère sûr. Mesuré le 2026-12-23 (ENA_CASA) : la pente du 2. laissée à
   ce tangage reste de même signe à l'avant et à l'arrière — la part d'une pose qui dérive.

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
#: Durée d'un bloc (s) : des images plus proches que cela, sous la même pose, partagent leur erreur.
BLOCK_S = 1.0
#: Sous ce nombre de blocs, un passage ne dit pas sa dispersion (un ou deux blocs ne la montrent pas).
MIN_BLOCKS = 3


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


def _rows(observations):
    """(passage, caméra, glissement, m, temps) — le temps (s) est facultatif : sans lui, chaque image est
    son propre bloc."""
    for row in observations:
        key, camera, shift, m = row[:4]
        yield key, camera, shift, m, (row[4] if len(row) > 4 else None)


def time_blocks(times, *, block_s=BLOCK_S):
    """Indice de bloc de chaque image : tranches de `block_s` secondes depuis la première image du passage
    (temps None : un bloc par image)."""
    if any(t is None for t in times):
        return list(range(len(times)))
    t0 = min(times)
    return [int((float(t) - t0) // block_s) for t in times]


def _block_bootstrap_median_sd(values, blocks, *, n_boot, seed):
    """Écart-type de la médiane, en tirant des BLOCS entiers avec remise (autant que le passage en a)."""
    rng = np.random.default_rng(seed)
    groups = {}
    for v, b in zip(values, blocks):
        groups.setdefault(b, []).append(float(v))
    arrays = [np.asarray(g) for g in groups.values()]
    meds = [float(np.median(np.concatenate([arrays[i] for i in rng.integers(0, len(arrays), len(arrays))])))
            for _ in range(n_boot)]
    return float(np.std(meds))


def abeam_offsets(observations, *, abeam_m=ABEAM_M, min_frames=1, block_s=BLOCK_S, min_blocks=MIN_BLOCKS,
                  n_boot=400, seed=0):
    """Erreur de pose LE LONG de la route, par passage, lue sur les images prises AU NIVEAU d'un repère.

    `observations` = [(passage, caméra, glissement (m), m (m)[, temps (s)])] — `m` = milieu des repères
    vus le long de la route, relatif à la caméra. Rend [{'pass', 'frames', 'blocks', 'offset_m',
    'sigma_frames_m', 'abs_m_p50', 't_p50', 'cameras'}] trié par passage : `offset_m` > 0 = la plateforme
    est dessinée en ARRIÈRE de sa vraie position ; `blocks` = tranches de `block_s` secondes qui portent
    ces images ; `sigma_frames_m` = écart-type de la MÉDIANE par rééchantillonnage des blocs (None sous
    `min_blocks` blocs : ils ne montrent pas leur dispersion) ; `abs_m_p50` = distance médiane du repère à
    la caméra, le long de la route ; `t_p50` = instant médian de ces images (None sans temps) — l'instant
    où l'erreur vaut `offset_m`, qui sert d'ancre à une correction de la pose. La part de la caméra
    s'ajoute par `with_camera_part`."""
    by_pass = {}
    for key, camera, shift, m, t in _rows(observations):
        if shift is None or m is None or abs(m) > abeam_m:
            continue
        by_pass.setdefault(key, []).append((camera, float(shift), float(m), t))
    out = []
    for key in sorted(by_pass, key=_pass_order):
        rows = by_pass[key]
        if len(rows) < min_frames:
            continue
        shifts = [r[1] for r in rows]
        times = [r[3] for r in rows]
        blocks = time_blocks(times, block_s=block_s)
        line = {'pass': key, 'frames': len(rows), 'blocks': len(set(blocks)),
                'offset_m': round(float(np.median(shifts)), 2), 'sigma_frames_m': None,
                'abs_m_p50': round(float(np.median([abs(r[2]) for r in rows])), 2),
                't_p50': (None if any(t is None for t in times)
                          else round(float(np.median([float(t) for t in times])), 2)),
                'cameras': sorted({r[0] for r in rows})}
        if line['blocks'] >= min_blocks:
            line['sigma_frames_m'] = round(_block_bootstrap_median_sd(shifts, blocks, n_boot=n_boot, seed=seed), 2)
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
    for key, camera, shift, m, _t in _rows(observations):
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


def with_camera_part(passes, observations, slopes, *, abeam_m=ABEAM_M):
    """Ajoute à chaque passage de `abeam_offsets` la part de la CAMÉRA et l'incertitude composée.

    Pour chaque image au niveau du repère, la part restante de sa caméra est bornée par |pente| × |m|,
    la pente prise au bout le plus défavorable de son intervalle (`along_slopes`) ; la borne du passage
    est la médiane de ces bornes, et compte comme une loi uniforme : `sigma_camera_m` = borne / √3.
    `sigma_m` = racine de la somme des carrés des deux parts (None quand la part des images manque) ;
    `ci95_m` = `offset_m` ± 1,96 `sigma_m`. Rend de nouvelles lignes, les anciennes restent intactes."""
    worst = {}
    for camera, s in (slopes or {}).items():
        worst[camera] = max([abs(s['slope'])] + [abs(v) for v in (s.get('ci95') or [])])
    bounds = {}
    for key, camera, shift, m, _t in _rows(observations):
        if shift is None or m is None or abs(m) > abeam_m:
            continue
        bounds.setdefault(key, []).append(worst.get(camera, 0.0) * abs(float(m)))
    out = []
    for line in passes:
        line = dict(line)
        b = bounds.get(line['pass']) or [0.0]
        cam = float(np.median(b)) / np.sqrt(3.0)
        line['sigma_camera_m'] = round(cam, 2)
        line['sigma_m'] = line['ci95_m'] = None
        if line.get('sigma_frames_m') is not None:
            sigma = float(np.hypot(line['sigma_frames_m'], cam))
            line['sigma_m'] = round(sigma, 2)
            line['ci95_m'] = [round(line['offset_m'] - 1.96 * sigma, 2), round(line['offset_m'] + 1.96 * sigma, 2)]
        out.append(line)
    return out


def along_track_error(observations, *, abeam_m=ABEAM_M, block_s=BLOCK_S):
    """Les trois étages d'un coup : erreur de pose par passage, pentes par caméra, incertitude composée.
    Rend {'passes', 'slopes'}."""
    observations = list(observations)
    passes = abeam_offsets(observations, abeam_m=abeam_m, block_s=block_s)
    slopes = along_slopes(observations, passes)
    return {'passes': with_camera_part(passes, observations, slopes, abeam_m=abeam_m), 'slopes': slopes}


def _unit_crossing(grid, medians):
    """Première valeur de la grille où la médiane passe par 1, interpolée entre les deux valeurs qui
    l'encadrent, et la pente de la médiane à cet endroit (par unité de la grille). None sans passage."""
    for i in range(len(grid) - 1):
        a, b = medians[i], medians[i + 1]
        if a is None or b is None or (a - 1.0) * (b - 1.0) > 0 or a == b:
            continue
        x = grid[i] + (1.0 - a) * (grid[i + 1] - grid[i]) / (b - a)
        return float(x), float((b - a) / (grid[i + 1] - grid[i]))
    return None


def length_matching_value(grid, bands, *, min_passes=MIN_BLOCKS, n_boot=400, seed=0):
    """Valeur d'un paramètre de caméra qui rend aux repères vus leur LONGUEUR connue (2026-12-23) — le
    contrôle indépendant de la pose que l'en-tête annonce : les deux bouts d'un même repère sont vus au
    même instant, sous la même pose, et l'erreur de pose s'annule dans leur écart.

    `grid` = valeurs essayées, croissantes (le tangage de la caméra, en degrés) ; `bands` = [(passage,
    [rapport à chaque valeur de la grille])] — rapport = longueur au sol d'un repère ENTIER vu sous cette
    valeur, divisée par sa longueur sur la carte. Pour chaque valeur, la médiane des rapports de tous les
    repères ; la valeur rendue est celle où cette médiane vaut 1, interpolée. Rend None quand la médiane ne
    passe pas par 1 dans la grille. Sinon {'value', 'ci95', 'sigma', 'passes', 'bands', 'per_unit',
    'median_at'} : `ci95` par rééchantillonnage des PASSAGES (None sous `min_passes`, ou si moins de 95 %
    des tirages trouvent un passage par 1), `sigma` = sa largeur / 3,92 ; `per_unit` = variation du
    rapport médian pour une unité de la grille (son inverse dit ce que vaut, en valeur du paramètre, 1 %
    d'erreur d'échelle commune — hauteur de la caméra, largeur des repères sur la carte, masque rogné aux
    bouts) ; `median_at` = {valeur: médiane}.

    Ce que la mesure ne sépare pas, et qui entre dans son budget : une erreur d'ÉCHELLE commune à tout le
    sol vu (hauteur de la caméra, géoréférencement et segmentation de la carte) et un rognage du masque aux
    bouts du repère (il le raccourcit d'autant plus que le repère est loin)."""
    grid = [float(v) for v in grid]
    rows = [(key, [None if r is None else float(r) for r in ratios]) for key, ratios in bands
            if len(ratios) == len(grid) and all(r is not None for r in ratios)]
    if not rows or len(grid) < 2:
        return None

    def medians(sample):
        return [float(np.median([r[i] for _k, r in sample])) for i in range(len(grid))]

    med = medians(rows)
    found = _unit_crossing(grid, med)
    if found is None:
        return None
    keys = sorted({k for k, _r in rows}, key=_pass_order)
    out = {'value': round(found[0], 2), 'ci95': None, 'sigma': None, 'passes': len(keys), 'bands': len(rows),
           'per_unit': round(found[1], 4), 'median_at': {round(v, 2): round(m, 3) for v, m in zip(grid, med)}}
    if len(keys) >= min_passes:
        by_key = {k: [r for r in rows if r[0] == k] for k in keys}
        rng = np.random.default_rng(seed)
        boots = []
        for _ in range(n_boot):
            sample = [r for i in rng.integers(0, len(keys), len(keys)) for r in by_key[keys[i]]]
            hit = _unit_crossing(grid, medians(sample))
            if hit is not None:
                boots.append(hit[0])
        if len(boots) >= 0.95 * n_boot:
            lo, hi = np.percentile(boots, [2.5, 97.5])
            out['ci95'] = [round(float(lo), 2), round(float(hi), 2)]
            out['sigma'] = round(float(hi - lo) / 3.92, 2)
    return out


def abeam_offset_frame(observations: TypedFrame, *, abeam_m=ABEAM_M, block_s=BLOCK_S) -> TypedFrame:
    """Wrapper FunctionSpec : une ligne par passage (colonne `t` facultative : temps de l'image, s)."""
    import pandas as pd
    df = observations.df
    times = df['t'] if 't' in df.columns else [None] * len(df)
    res = along_track_error(zip(df['pass'], df['camera'], df['shift_m'], df['m'], times),
                           abeam_m=abeam_m, block_s=block_s)
    return TypedFrame(pd.DataFrame(res['passes']), DataType.TABLE, meta={'slopes': res['slopes']})


ABEAM_OFFSET_SPEC = register(FunctionSpec(
    key='landmark_abeam_offset',
    name="Position le long de la route, au niveau d'un repère",
    description="Mesure, contre des repères au sol connus sur une carte (passages piétons segmentés sur une "
                "orthophoto), l'erreur de position d'une plateforme LE LONG de sa route : pour chaque image, "
                "le glissement qui pose les repères vus par une caméra sur ceux de la carte ; par passage, "
                "la médiane des glissements des images prises AU NIVEAU du repère, où l'erreur de distance "
                "des caméras s'annule, avec son incertitude composée : la part des images (rééchantillonnage "
                "par blocs d'une seconde) et la part restante de la caméra (pente × distance, bornée). "
                "La pente avec la distance du repère, par caméra, "
                "mêle l'erreur d'échelle propre à une caméra et une pose qui varie pendant le passage, qui "
                "donne la même pente à toutes les caméras.",
    category=FunctionCategory.INDICATOR,
    tags=['geometry', 'placement-quality', 'ground-truth', 'markings', 'pose', 'uncertainty'],
    inputs=[
        PortSpec('observations', DataType.TABLE, required_fields=['pass', 'camera', 'shift_m', 'm'],
                 description="Une ligne par image retenue (`usable_alignment`) : passage, caméra, glissement "
                             "le long de la route (m, > 0 : la carte place le repère plus loin), milieu "
                             "des repères vus, le long de la route, relatif à la caméra (m), et — "
                             "facultatif — le temps de l'image `t` (s), qui forme les blocs (sans lui, "
                             "chaque image est son propre bloc)."),
    ],
    outputs=[
        PortSpec('passes', DataType.TABLE,
                 produced_fields=['pass', 'frames', 'blocks', 'offset_m', 'sigma_frames_m', 'sigma_camera_m',
                                  'sigma_m', 'ci95_m', 'abs_m_p50', 't_p50', 'cameras'],
                 description="Une ligne par passage : erreur de pose le long de la route (m, > 0 : la "
                             "plateforme est dessinée en arrière) ; σ de la médiane par rééchantillonnage "
                             "des blocs d'images, σ de la part restante de la caméra (borne / √3), σ "
                             "composé et intervalle à 95 % ; instant médian des images au niveau du repère "
                             "(`t_p50`, avec la colonne `t`). Pentes par caméra dans `meta['slopes']`.",
                 estimates='offset', estimate_field='offset_m',
                 uncertainty={'field': 'sigma_m'},
                 derived_from=['gps', 'image', 'segmentation', 'orthophoto']),
    ],
    params=[
        ParamSpec('abeam_m', 'float', ABEAM_M, 0.5, 10.0, unit='m',
                  description="Un repère est « au niveau » de la caméra quand son milieu est à moins de "
                              "cette distance d'elle, le long de la route.",
                  label='Au niveau du repère'),
        ParamSpec('block_s', 'float', BLOCK_S, 0.1, 10.0, unit='s',
                  description="Des images plus proches que cette durée partagent leur erreur : le "
                              "rééchantillonnage les tire ensemble.",
                  label="Bloc d'images"),
    ],
    cost={'cpu_bound': True},
    fn=abeam_offset_frame,
))


def length_matching_frame(observations: TypedFrame, *, min_passes=MIN_BLOCKS) -> TypedFrame:
    """Wrapper FunctionSpec : une ligne par repère et par valeur essayée (`pass`, `band`, `value`, `ratio`)."""
    import pandas as pd
    df = observations.df
    grid = sorted({float(v) for v in df['value']})
    bands = []
    for (key, _band), grp in df.groupby(['pass', 'band'], sort=False):
        by_value = {float(v): float(r) for v, r in zip(grp['value'], grp['ratio'])}
        bands.append((key, [by_value.get(v) for v in grid]))
    res = length_matching_value(grid, bands, min_passes=min_passes)
    return TypedFrame(pd.DataFrame([res] if res else []), DataType.TABLE)


LENGTH_MATCHING_SPEC = register(FunctionSpec(
    key='landmark_length_parameter',
    name="Paramètre de caméra par la longueur d'un repère connu",
    description="Mesure un paramètre de caméra — son inclinaison (tangage) — sur des repères au sol de "
                "longueur connue (bandes de passage piéton, dont la carte donne la largeur du passage) : "
                "sous chaque valeur essayée, la longueur au sol des repères vus ENTIERS divisée par leur "
                "longueur sur la carte ; la valeur retenue est celle où la médiane de ce rapport vaut 1. "
                "Indépendante de la pose de la plateforme : les deux bouts d'un repère sont vus au même "
                "instant. Intervalle à 95 % par rééchantillonnage des passages. Une erreur d'échelle "
                "commune (hauteur de la caméra, carte) et un masque rogné aux bouts entrent dans la valeur.",
    category=FunctionCategory.INDICATOR,
    tags=['geometry', 'calibration', 'ground-truth', 'markings', 'camera', 'uncertainty'],
    inputs=[
        PortSpec('observations', DataType.TABLE, required_fields=['pass', 'band', 'value', 'ratio'],
                 description="Une ligne par repère entier et par valeur essayée du paramètre : passage, "
                             "identifiant du repère, valeur, rapport longueur au sol / longueur sur la "
                             "carte. Chaque repère porte toutes les valeurs de la grille."),
    ],
    outputs=[
        PortSpec('value', DataType.TABLE,
                 produced_fields=['value', 'ci95', 'sigma', 'passes', 'bands', 'per_unit', 'median_at'],
                 description="Une ligne (vide si la médiane ne passe pas par 1 dans la grille) : valeur "
                             "retenue, intervalle à 95 % et σ qui s'en déduit (largeur / 3,92), passages et "
                             "repères, variation du rapport médian par unité du paramètre, médiane à chaque "
                             "valeur essayée.",
                 estimates='ground_plane', estimate_field='value',
                 uncertainty={'field': 'sigma'},
                 derived_from=['image', 'segmentation', 'orthophoto']),
    ],
    params=[
        ParamSpec('min_passes', 'int', MIN_BLOCKS, 2, 20,
                  description="Sous ce nombre de passages, l'intervalle n'est pas donné.",
                  label='Passages minimum'),
    ],
    cost={'cpu_bound': True},
    fn=length_matching_frame,
))
