"""Comparer DEUX traitements des mêmes données, avec une incertitude — cœur pur (numpy seul).

Un écart entre deux totaux ne dit pas s'il tient à quelques minutes de l'enregistrement ou à tout. Les données
sont donc découpées en BLOCS (une tranche de temps, une intersection), les deux traitements sont mesurés sur
chacun, et les blocs sont rééchantillonnés ENSEMBLE : l'écart est apparié — un bloc difficile l'est pour les deux.

Une grandeur se donne par bloc en (numérateur, dénominateur) : une part, une moyenne. Le total est le rapport des
sommes, jamais la moyenne des rapports — un bloc presque vide n'y pèse presque rien.
"""
from __future__ import annotations

import numpy as np

BETTER, WORSE, SAME, UNKNOWN = 'better', 'worse', 'same', 'unknown'


def paired_block_change(base, variant, *, draws=4000, level=0.95, seed=0, min_blocks=8):
    """Écart `variant − base` d'une grandeur mesurée par bloc. `base` et `variant` : {bloc: (numérateur,
    dénominateur)} ; un bloc absent d'un côté y compte pour (0, 0). Rend {'before', 'after', 'change', 'low',
    'high', 'blocks'} — `low`/`high` = intervalle à `level` de l'écart. Sans `min_blocks` blocs mesurés, ou sans
    dénominateur d'un côté, l'intervalle est None : trop peu pour en dire un."""
    blocks = sorted({k for side in (base, variant) for k, (_n, d) in side.items() if d}, key=str)
    out = {'before': None, 'after': None, 'change': None, 'low': None, 'high': None, 'blocks': len(blocks)}
    if not blocks:
        return out
    b, v = (np.array([side.get(k, (0.0, 0.0)) for k in blocks], dtype=float) for side in (base, variant))
    if not b[:, 1].sum() or not v[:, 1].sum():
        return out
    before, after = b[:, 0].sum() / b[:, 1].sum(), v[:, 0].sum() / v[:, 1].sum()
    out.update(before=float(before), after=float(after), change=float(after - before))
    if len(blocks) < min_blocks:
        return out
    picks = np.random.default_rng(seed).integers(0, len(blocks), (draws, len(blocks)))
    with np.errstate(divide='ignore', invalid='ignore'):
        change = (v[picks, 0].sum(1) / v[picks, 1].sum(1)) - (b[picks, 0].sum(1) / b[picks, 1].sum(1))
    change = change[np.isfinite(change)]
    low, high = np.percentile(change, [50 * (1 - level), 50 * (1 + level)])
    out.update(low=float(low), high=float(high))
    return out


def change_verdict(change, *, lower_is_better=True):
    """'better' / 'worse' quand l'intervalle ne contient pas zéro, 'same' sinon, 'unknown' sans intervalle."""
    low, high = change.get('low'), change.get('high')
    if low is None or high is None:
        return UNKNOWN
    if low <= 0 <= high:
        return SAME
    return BETTER if (high < 0) == lower_is_better else WORSE
