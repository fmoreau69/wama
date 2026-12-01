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
                           seed: int = 0) -> Optional[Tuple[float, float]]:
    """L'intervalle de la DIFFÉRENCE de deux taux mesurés sur les mêmes items — `items` :
    `[(erreurs_a, longueur_a, erreurs_b, longueur_b), …]`, un par item commun. Rend `(bas, haut)`
    de `taux_a − taux_b`, ou None sans item mesurable (aucune longueur).

    Chaque tirage reprend des items AVEC remise, les mêmes pour les deux modèles (c'est
    l'appariement : la difficulté d'un item pèse sur les deux à la fois), puis recalcule les deux
    taux de corpus. Un intervalle qui contient 0 dit qu'on ne sait pas les distinguer."""
    rows = [tuple(float(v or 0) for v in item) for item in items]
    rows = [r for r in rows if r[1] > 0 and r[3] > 0]
    if not rows:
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
        differences.append(errors_a / length_a - errors_b / length_b)
    differences.sort()
    tail = (1.0 - level) / 2.0
    low = differences[int(tail * (len(differences) - 1))]
    high = differences[int(round((1.0 - tail) * (len(differences) - 1)))]
    return low, high


def indistinguishable(items: Iterable[Sequence[float]], **options) -> bool:
    """Deux taux mesurés sur les mêmes items sont-ils INDISCERNABLES — l'intervalle apparié de leur
    différence contient-il 0 ? Faux sans item mesurable : ce qu'on n'a pas mesuré ne se dit pas égal."""
    interval = paired_rate_difference(items, **options)
    return interval is not None and interval[0] <= 0.0 <= interval[1]
