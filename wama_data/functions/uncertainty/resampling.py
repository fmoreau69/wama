"""Rééchantillonnage — l'incertitude d'une mesure par ses ITEMS (`WAMA_QUALITE §4`, précisions du
2026-11-12 : « Méthode proposée : le BOOTSTRAP […] Pour COMPARER deux modèles mesurés sur les mêmes
références : bootstrap APPARIÉ de la différence item par item »).

Une lib helper, sans `FunctionSpec` : elle ne transforme pas une donnée, elle dit si deux mesures
se distinguent. Pur Python (aucun numpy), déterministe à graine fixée — le même lot rend toujours
le même verdict, et un tirage ne bascule pas d'un appel à l'autre.

Le TAUX est celui du corpus (Σ erreurs / Σ longueurs), jamais une moyenne de taux : la règle de
`internal_quality` (3 mots ne pèsent pas autant que 3 000). C'est pourquoi on rééchantillonne des
ITEMS entiers et qu'on recalcule le taux sur chaque tirage, au lieu d'une erreur type σ/√n, qui
suppose une moyenne d'items.
"""
from __future__ import annotations

import random
from typing import Iterable, Optional, Sequence, Tuple

#: Nombre de tirages : assez pour des percentiles 2,5 / 97,5 stables au millième sur un taux.
BOOTSTRAP_DRAWS = 1000
#: Niveau de l'intervalle.
BOOTSTRAP_LEVEL = 0.95


def paired_rate_difference(items: Iterable[Sequence[float]], *, draws: int = BOOTSTRAP_DRAWS,
                           level: float = BOOTSTRAP_LEVEL,
                           seed: int = 0, one_sided: bool = False) -> Optional[Tuple[float, float]]:
    """L'intervalle de la DIFFÉRENCE de deux taux mesurés sur les mêmes items — `items` :
    `[(erreurs_a, longueur_a, erreurs_b, longueur_b), …]`, un par item commun. Rend `(bas, haut)`
    de `taux_a − taux_b`, ou None sans item mesurable (aucune longueur).

    Chaque tirage reprend des items AVEC remise, les mêmes pour les deux modèles (c'est
    l'appariement : la difficulté d'un item pèse sur les deux à la fois), puis recalcule les deux
    taux de corpus. Un intervalle qui contient 0 dit qu'on ne sait pas les distinguer.

    `one_sided` : garder l'item que l'un des deux n'a pas mesuré (il y compte pour rien). Une référence de texte
    existe pour les deux modèles ; un morceau d'enregistrement où un traitement ne trouve plus AUCUN objet, lui,
    est un résultat : l'écarter cacherait ce que l'autre y trouvait."""
    rows = [tuple(float(v or 0) for v in item) for item in items]
    rows = [r for r in rows if (r[1] > 0 or r[3] > 0 if one_sided else r[1] > 0 and r[3] > 0)]
    if not sum(r[1] for r in rows) or not sum(r[3] for r in rows):
        return None
    rng = random.Random(seed)
    n = len(rows)
    differences = []
    for _ in range(max(1, int(draws))):
        errors_a = length_a = errors_b = length_b = 0.0
        for _k in range(n):
            e_a, l_a, e_b, l_b = rows[rng.randrange(n)]
            errors_a += e_a
            length_a += l_a
            errors_b += e_b
            length_b += l_b
        if length_a and length_b:
            differences.append(errors_a / length_a - errors_b / length_b)
    if not differences:
        return None
    differences.sort()
    tail = (1.0 - level) / 2.0
    low = differences[int(tail * (len(differences) - 1))]
    high = differences[int(round((1.0 - tail) * (len(differences) - 1)))]
    return low, high


#: Écart, en ERREURS TYPES de la différence (approximation linéaire des deux taux de corpus), au-delà
#: duquel l'intervalle du bootstrap ne peut pas contenir 0 : la différence se dit sans tirer
#: (2026-12-25, revérification du tirage de traduction : 1 000 tirages sur des dizaines de milliers de
#: phrases coûtaient plusieurs secondes PAR PAIRE de modèles, à chaque tirage). La marge est huit fois
#: l'erreur type quand l'intervalle à 95 % en vaut environ deux : sur assez d'items, le verdict est
#: celui du bootstrap (vérifié sur des cas tirés au hasard, longueurs inégales comprises) ; seuls les
#: écarts proches, ceux qui comptent, passent par le bootstrap.
SCREEN_SIGMAS = 8.0
#: Nombre d'items en deçà duquel le filtre ne s'applique pas : l'approximation linéaire sous-estime
#: l'erreur type sur peu d'items de longueurs inégales (relecture à neuf du 2026-12-25 : deux items,
#: 1 et 1 000 caractères, filtrés « distincts » à 45 erreurs types quand le bootstrap les dit égaux).
SCREEN_MIN_ITEMS = 30


def judge_signature() -> str:
    """Ce qui fait le verdict de `indistinguishable` au-delà des items : tirages, niveau, filtre —
    la clé sous laquelle un verdict gardé reste valable (`internal_quality._remembered_verdict`)."""
    return f'{BOOTSTRAP_DRAWS}|{BOOTSTRAP_LEVEL}|{SCREEN_SIGMAS}|{SCREEN_MIN_ITEMS}'


def _linear_difference(rows) -> Tuple[float, float]:
    """`(différence des deux taux de corpus, son erreur type)` par l'approximation linéaire du taux
    (Σ erreurs / Σ longueurs) — l'écart que le bootstrap apparié rééchantillonne, sans tirer."""
    n = len(rows)
    sums = [sum(r[k] for r in rows) for k in range(4)]
    rate_a, rate_b = sums[0] / sums[1], sums[2] / sums[3]
    mean_a, mean_b = sums[1] / n, sums[3] / n
    w = [(e_a - rate_a * l_a) / mean_a - (e_b - rate_b * l_b) / mean_b for e_a, l_a, e_b, l_b in rows]
    if n < 2:
        return rate_a - rate_b, 0.0
    mean_w = sum(w) / n
    variance = sum((x - mean_w) ** 2 for x in w) / (n - 1)
    return rate_a - rate_b, (variance / n) ** 0.5


def indistinguishable(items: Iterable[Sequence[float]], **options) -> bool:
    """Deux taux mesurés sur les mêmes items sont-ils INDISCERNABLES — l'intervalle apparié de leur
    différence contient-il 0 ? Faux sans item mesurable : ce qu'on n'a pas mesuré ne se dit pas égal.
    Un écart de plus de `SCREEN_SIGMAS` erreurs types, sur `SCREEN_MIN_ITEMS` items au moins, se dit
    sans tirer."""
    rows = [tuple(float(v or 0) for v in item) for item in items]
    rows = [r for r in rows if r[1] > 0 and r[3] > 0]
    if not rows:
        return False
    if len(rows) >= SCREEN_MIN_ITEMS:
        difference, error = _linear_difference(rows)
        if abs(difference) > SCREEN_SIGMAS * error:
            return False
    interval = paired_rate_difference(rows, **options)
    return interval is not None and interval[0] <= 0.0 <= interval[1]


# ── Deux TRAITEMENTS des mêmes données, mesurés par morceaux (2026-12-29, bascules du Cam Analyzer) ──────────
BETTER, WORSE, SAME, UNKNOWN = 'better', 'worse', 'same', 'unknown'


def paired_block_change(base, variant, *, min_blocks: int = 8, **options) -> dict:
    """Écart `variant − base` d'une grandeur mesurée par BLOC (une tranche de temps, une intersection). `base` et
    `variant` : {bloc: (numérateur, dénominateur)} ; un bloc absent d'un côté y compte pour (0, 0). Rend {'before',
    'after', 'change', 'low', 'high', 'blocks'} — `low`/`high` = l'intervalle de `paired_rate_difference`. Sans
    `min_blocks` blocs mesurés, ou sans dénominateur d'un côté, il est None : trop peu pour en dire un."""
    blocks = sorted({k for side in (base, variant) for k, (_n, d) in side.items() if d}, key=str)
    out = {'before': None, 'after': None, 'change': None, 'low': None, 'high': None, 'blocks': len(blocks)}
    rows = [(*variant.get(k, (0, 0)), *base.get(k, (0, 0))) for k in blocks]
    n_after, d_after, n_before, d_before = (sum(r[i] for r in rows) for i in range(4))
    if not d_before or not d_after:
        return out
    before, after = n_before / d_before, n_after / d_after
    out.update(before=float(before), after=float(after), change=float(after - before))
    interval = paired_rate_difference(rows, one_sided=True, **options) if len(blocks) >= min_blocks else None
    if interval:
        out.update(low=interval[0], high=interval[1])
    return out


def change_verdict(change, *, lower_is_better: bool = True) -> str:
    """'better' / 'worse' quand l'intervalle ne contient pas zéro, 'same' sinon, 'unknown' sans intervalle."""
    low, high = change.get('low'), change.get('high')
    if low is None or high is None:
        return UNKNOWN
    if low <= 0 <= high:
        return SAME
    return BETTER if (high < 0) == lower_is_better else WORSE
