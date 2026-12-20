"""
L'indice UNIFIÉ des notes TIERCES — marche 1 (2026-12-20, `WAMA_QUALITE §10.13` M8 ; décisions au
domicile `PROSPECTION_PIPELINE.md`, « Indice unifié des notes tierces — décisions du 2026-12-19 »).

Ce que fait ce module, et rien de plus : relier les notes BRUTES de bancs différents d'une même
FAMILLE (tâche × nature) par les modèles qu'ils notent en commun, et en tirer une CAPACITÉ par
modèle, avec son intervalle. Il ne range rien en base et aucun tirage ne le lit encore (marche 2,
après la mesure de stabilité, avec sa photo `draw_snapshot` avant/après).

Le calcul (patron du « benchmark stitching » d'Epoch) : chaque banc `s` a une pente `a_s` et un
décalage `c_s`, chaque modèle `m` une capacité `θ_m`, et la note ramenée à l'échelle logit vaut
`a_s · θ_m + c_s` (la courbe en S de la décision 3, écrite là où elle est linéaire). Ajusté par
moindres carrés alternés sur toutes les cases observées. Les notes se ramènent à l'échelle logit
par leur NATURE (`benchmark_sync.NATURES`), jamais par un min-max :
  • capacité en pourcentage (ou taux d'erreur, sens `lower`) : `logit(p)` — passer de 90 à 95 %
    compte autant que de 50 à 70 % (décision 4) ;
  • préférence (Elo) : déjà une échelle logit, `Elo · ln 10 / 400`.
Aucun plafond : la capacité n'a pas de bornes. Un groupe d'ANCRAGE fixe le zéro et l'unité
(moyenne 0, écart-type 1 sur ses modèles — décision 5) ; dans cette marche il se DÉRIVE des
données (les modèles notés par le plus de bancs), le figer et le versionner est la marche 2.

Deux bancs se relient quand ils partagent assez de modèles et les rangent dans le même ordre — la
règle déjà posée pour le PONT entre deux versions d'un classement (`BRIDGE_MIN_PAIRS`,
`BRIDGE_MIN_CORRELATION`), de même nature ; la stabilité MESURÉE (`stability`) dit si elle tient
(décision 7 : le seuil se mesure, il ne s'invente pas). Un banc qui ne « colle » pas à sa famille
se SIGNALE et sort de l'ajustement, jamais absorbé.
"""
from __future__ import annotations

import math
import random
import re
from typing import Dict, Iterable, List, Optional, Tuple

#: Une note en pourcentage se borne avant le logit : 0 % ou 100 % y vaudraient l'infini.
PERCENT_FLOOR = 0.5
#: Itérations de l'ajustement alterné, et l'écart sous lequel il est tenu pour convergé.
FIT_ITERATIONS = 500
FIT_TOLERANCE = 1e-8
#: Le moins de modèles qui fondent l'ancrage dérivé (marche 1).
ANCHOR_SIZE = 5


def to_logit(value: float, direction: str, nature: str) -> Optional[float]:
    """Une note brute ramenée à l'échelle logit, plus haut = meilleur ; None si elle ne s'y ramène
    pas (pourcentage hors de 0-100)."""
    from .benchmark_sync import NATURE_PREFERENCE
    v = float(value)
    if nature == NATURE_PREFERENCE:
        return v * math.log(10) / 400.0
    if not 0 <= v <= 100:
        return None
    p = (100.0 - v) if direction == 'lower' else v
    p = min(max(p, PERCENT_FLOOR), 100.0 - PERCENT_FLOOR) / 100.0
    return math.log(p / (1 - p))


def _entry_key(entry: dict) -> str:
    """Ce qui désigne un modèle d'une source à l'autre : son dépôt quand la source le publie, sinon
    son NOM normalisé, sans les parenthèses de réglage (« (Medium, Default Fallback) ») — '' sans
    l'un ni l'autre. Mesuré le 2026-12-20 : l'identité de la synchro (`benchmark_sync._identity`,
    famille-version-taille) est faite pour apparier NOS modèles ; d'une source à l'autre elle est
    trop grossière (80 entrées LLM d'AA → 27 identités, 16 ambiguës ; 3 modèles communs entre AA et
    l'Arena en texte→image, 26 par le nom)."""
    if entry.get('repo'):
        return f"repo:{str(entry['repo']).lower()}"
    name = re.sub(r'\(.*?\)', ' ', str(entry.get('name') or '')).lower()
    name = re.sub(r'[^a-z0-9]+', '-', name).strip('-')
    return f'name:{name}' if name else ''


def observations(cache: str = 'read', missing: Optional[list] = None) -> List[dict]:
    """Les notes tierces brutes, une par (modèle, banc) : `{family: (tâche, nature, langue), scale,
    key, name, value, direction, y}`. Les sous-notes publiées par jeu (`datasets` : FLEURS, MLS…)
    sont des bancs à part entière, chacun sa difficulté. Une clé que plusieurs entrées d'un même
    banc portent (variantes de réglage) est AMBIGUË : écartée de ce banc. Une source indisponible
    est sautée et, si `missing` est donnée, NOMMÉE dedans (le relevé la dit).
    ⚠ `cache='read'` relit le cache disque des sources et le rafraîchit s'il a vieilli, comme la
    synchro (`benchmark_sync._load_source`) : rien n'est écrit au catalogue."""
    from .benchmark_sync import (CATEGORIES, SOURCES_BY_PRIORITY, _direction, _load_source,
                                 category_task, source_nature)
    rows: Dict[tuple, list] = {}
    for source in SOURCES_BY_PRIORITY:
        try:
            by_category, _reasons = _load_source(source, cache=cache)
        except Exception as e:
            if missing is not None:
                missing.append(f"{source['key']} ({type(e).__name__})")
            continue
        for cat, entries in by_category.items():
            task = category_task(cat)
            if not task:
                continue
            nature = source_nature(source, cat)
            # La LANGUE déclarée de la catégorie (un banc de transcription), '' sinon — jamais un
            # « usage » : ce mot nomme les combinaisons de conditions d'enregistrement
            # (`manifests.builtin.dataset.USAGE_PROFILES`, revérification du 2026-12-20).
            family = (task, nature, CATEGORIES.get(cat, {}).get('language') or '')
            for e in entries:
                key = _entry_key(e)
                value = source['value'](e)
                if not key:
                    continue
                direction = _direction(source, e)
                scale = source['scale'](e, cat)
                columns = []
                try:
                    columns.append((scale, float(value)))
                except (TypeError, ValueError):
                    pass
                for name, sub in ((e.get('datasets') or {}) if isinstance(e.get('datasets'), dict)
                                  else {}).items():
                    try:
                        columns.append((f'{scale}:{name}', float(sub)))
                    except (TypeError, ValueError):
                        continue
                for column, v in columns:
                    y = to_logit(v, direction, nature)
                    if y is None:
                        continue
                    rows.setdefault((family, column, key), []).append(
                        {'family': family, 'scale': column, 'key': key,
                         'name': e.get('name') or key, 'value': v, 'direction': direction, 'y': y})
    return [found[0] for found in rows.values() if len(found) == 1]


def families(obs: Iterable[dict]) -> Dict[tuple, List[dict]]:
    out: Dict[tuple, List[dict]] = {}
    for o in obs:
        out.setdefault(o['family'], []).append(o)
    return out


def _line(xs: List[float], ys: List[float]) -> Tuple[float, float, Optional[float]]:
    """`(pente, ordonnée, corrélation)` de `ys` sur `xs` — la droite des moindres carrés du pont de
    versions (`benchmark_sync._linear_bridge`), une seule ; sans variation : pente nulle, ordonnée
    à la moyenne, corrélation None."""
    from .benchmark_sync import _linear_bridge
    found = _linear_bridge(list(zip(xs, ys))) if xs else None
    if found is None:
        return 0.0, (sum(ys) / len(ys) if ys else 0.0), None
    return found


def _pearson(xs: List[float], ys: List[float]) -> Optional[float]:
    return _line(xs, ys)[2] if len(xs) >= 3 else None


def linked_scales(obs: List[dict], min_pairs: int, min_correlation: float) -> Tuple[set, dict]:
    """Le plus grand ensemble de bancs RELIÉS d'une famille — deux bancs le sont quand ils notent
    au moins `min_pairs` modèles en commun et les rangent dans le même ordre (corrélation d'au moins
    `min_correlation`) —, et `{(banc, banc): (paires, corrélation)}` de toutes les paires
    regardées. Les autres bancs restent des échelles à part."""
    by_scale: Dict[str, Dict[str, float]] = {}
    for o in obs:
        by_scale.setdefault(o['scale'], {})[o['key']] = o['y']
    scales = sorted(by_scale)
    neighbours = {s: set() for s in scales}
    pairs = {}
    for i, a in enumerate(scales):
        for b in scales[i + 1:]:
            common = sorted(set(by_scale[a]) & set(by_scale[b]))
            if len(common) < 3:
                continue
            r = _pearson([by_scale[a][k] for k in common], [by_scale[b][k] for k in common])
            pairs[(a, b)] = (len(common), r)
            if len(common) >= min_pairs and r is not None and r >= min_correlation:
                neighbours[a].add(b)
                neighbours[b].add(a)
    best, seen = set(), set()
    for s in scales:
        if s in seen or not neighbours[s]:
            continue
        group, todo = set(), [s]
        while todo:
            x = todo.pop()
            if x in group:
                continue
            group.add(x)
            todo.extend(neighbours[x] - group)
        seen |= group
        if sum(len(by_scale[g]) for g in group) > sum(len(by_scale[g]) for g in best):
            best = group
    return best, pairs


def derived_anchor(obs: List[dict], size: int = ANCHOR_SIZE) -> List[str]:
    """L'ancrage DÉRIVÉ (marche 1) : TOUS les modèles notés par le plus de bancs, en descendant
    d'un nombre de bancs tant qu'ils sont moins de `size`. Jamais une coupe à égalité : mesuré le
    2026-12-20, cinq modèles pris par ordre alphabétique parmi les 22 communs de l'édition d'image
    étaient cinq FLUX presque égaux — leur écart-type, l'unité, était minuscule, et les capacités
    montaient à 10,9 pour une dérive de 1,5 écart-type au moindre retrait."""
    counts: Dict[str, int] = {}
    for o in obs:
        counts[o['key']] = counts.get(o['key'], 0) + 1
    anchor: List[str] = []
    for level in sorted(set(counts.values()), reverse=True):
        anchor += sorted(k for k, n in counts.items() if n == level)
        if len(anchor) >= size:
            break
    return anchor


def fit(obs: List[dict], anchor: Optional[List[str]] = None) -> dict:
    """L'ajustement d'une famille reliée : `{theta: {clé: capacité}, se: {clé: écart-type},
    scales: {banc: {a, c, sigma, n, correlation}}, anchor, iterations}`. L'ancrage fixe le zéro et
    l'unité (moyenne 0, écart-type 1 de ses capacités) ; sans lui, tous les modèles."""
    by_model: Dict[str, List[tuple]] = {}
    by_scale: Dict[str, List[tuple]] = {}
    for o in obs:
        by_model.setdefault(o['key'], []).append((o['scale'], o['y']))
        by_scale.setdefault(o['scale'], []).append((o['key'], o['y']))
    # Départ : la note standardisée moyenne de chaque modèle sur ses bancs.
    stats = {}
    for s, cells in by_scale.items():
        ys = [y for _k, y in cells]
        mean = sum(ys) / len(ys)
        sd = math.sqrt(sum((y - mean) ** 2 for y in ys) / len(ys)) or 1.0
        stats[s] = (mean, sd)
    theta = {m: sum((y - stats[s][0]) / stats[s][1] for s, y in cells) / len(cells)
             for m, cells in by_model.items()}
    a = {s: 1.0 for s in by_scale}
    c = {s: 0.0 for s in by_scale}
    anchor = [k for k in (anchor or []) if k in theta] or sorted(theta)
    iterations = 0
    for iterations in range(1, FIT_ITERATIONS + 1):
        for s, cells in by_scale.items():
            a[s], c[s], _r = _line([theta[k] for k, _y in cells], [y for _k, y in cells])
        new = {}
        for m, cells in by_model.items():
            den = sum(a[s] ** 2 for s, _y in cells)
            new[m] = (sum(a[s] * (y - c[s]) for s, y in cells) / den) if den > 1e-12 else theta[m]
        # L'ancrage : moyenne 0, écart-type 1 sur ses modèles.
        values = [new[k] for k in anchor]
        mean = sum(values) / len(values)
        sd = math.sqrt(sum((v - mean) ** 2 for v in values) / len(values)) or 1.0
        new = {m: (v - mean) / sd for m, v in new.items()}
        shift = max(abs(new[m] - theta[m]) for m in new)
        theta = new
        if shift < FIT_TOLERANCE:
            break
    # La dernière passe sur les bancs, pour l'échelle normalisée.
    scales = {}
    for s, cells in by_scale.items():
        xs = [theta[k] for k, _y in cells]
        ys = [y for _k, y in cells]
        n = len(xs)
        a[s], c[s], r = _line(xs, ys)
        residuals = [y - (a[s] * x + c[s]) for x, y in zip(xs, ys)]
        sigma = math.sqrt(sum(e * e for e in residuals) / max(n - 2, 1))
        scales[s] = {'a': a[s], 'c': c[s], 'sigma': sigma, 'n': n,
                     'correlation': r if n >= 3 else None}
    # L'intervalle d'une capacité : ce que ses bancs en disent, pondéré par leur bruit.
    se = {}
    for m, cells in by_model.items():
        info = sum((a[s] / max(scales[s]['sigma'], 1e-6)) ** 2 for s, _y in cells)
        se[m] = 1 / math.sqrt(info) if info > 0 else float('inf')
    return {'theta': theta, 'se': se, 'scales': scales, 'anchor': anchor, 'iterations': iterations}


def family_index(obs: List[dict], min_pairs: Optional[int] = None,
                 min_correlation: Optional[float] = None, anchor: Optional[List[str]] = None) -> dict:
    """L'indice d'UNE famille : ses bancs reliés ajustés ensemble, les bancs qui n'y « collent »
    pas SIGNALÉS et sortis (corrélation à la capacité sous le seuil), ceux qui ne se relient à rien
    laissés à part. `{fit, linked, apart, flagged, pairs}` ; `fit` None sans deux bancs reliés."""
    from .benchmark_sync import BRIDGE_MIN_CORRELATION, BRIDGE_MIN_PAIRS
    min_pairs = BRIDGE_MIN_PAIRS if min_pairs is None else min_pairs
    min_correlation = BRIDGE_MIN_CORRELATION if min_correlation is None else min_correlation
    all_scales = {o['scale'] for o in obs}
    linked, pairs = linked_scales(obs, min_pairs, min_correlation)
    flagged = {}
    result = None
    # Un banc se juge sur l'ajustement des AUTRES (sans lui) — jugé sur un ajustement qu'il a tiré
    # vers lui, un banc fautif faisait sortir des bancs sains à sa place (contre-épreuve du
    # 2026-12-20). Le pire seul sort ; après chaque sortie, la famille se RELIE à nouveau (le
    # banc sorti pouvait être le seul pont entre deux groupes — revérification du 2026-12-20). Un
    # banc qui partage trop peu de modèles avec les autres pour être jugé reste À PART, jamais
    # signalé : « trop peu de données » n'est pas « ne colle pas ».
    while len(linked) >= 2:
        fitness = {s: _fit_without(obs, linked, s, min_pairs, min_correlation)
                   for s in sorted(linked)}
        unknown = {s for s, value in fitness.items() if value is None}
        if unknown:
            linked = _component(obs, linked - unknown, min_pairs, min_correlation)
            continue
        worst = min(fitness, key=fitness.get)
        if fitness[worst] >= min_correlation:
            break
        flagged[worst] = fitness[worst]
        linked = _component(obs, linked - {worst}, min_pairs, min_correlation)
    if len(linked) >= 2:
        kept = [o for o in obs if o['scale'] in linked]
        result = fit(kept, anchor or derived_anchor(kept))
    return {'fit': result, 'linked': sorted(linked), 'apart': sorted(all_scales - linked - set(flagged)),
            'flagged': flagged, 'pairs': pairs}


def _component(obs: List[dict], scales: set, min_pairs: int, min_correlation: float) -> set:
    """Le plus grand groupe RELIÉ parmi `scales` (`linked_scales` sur leurs seules notes)."""
    return linked_scales([o for o in obs if o['scale'] in scales], min_pairs, min_correlation)[0]


def _fit_without(obs: List[dict], linked: set, scale: str, min_pairs: int,
                 min_correlation: float) -> Optional[float]:
    """La corrélation des notes de `scale` aux capacités ajustées SANS lui — sur le plus grand
    groupe que les autres forment encore reliés (un pont retiré peut couper la famille : un
    ajustement de groupes déliés n'a pas d'échelle commune) —, sur ses modèles qu'ils notent ;
    None s'ils sont moins de trois."""
    rest = linked - {scale}
    if len(rest) > 1:
        group = _component(obs, rest, min_pairs, min_correlation)
        if not group:
            # Les autres ne se relient qu'à travers lui : il se juge contre celui qui partage le
            # plus de modèles avec lui.
            own = {o['key'] for o in obs if o['scale'] == scale}
            group = {max(sorted(rest), key=lambda s: len(own & {o['key'] for o in obs
                                                                  if o['scale'] == s}))}
        rest = group
    others = [o for o in obs if o['scale'] in rest]
    theta = fit(others)['theta'] if others else {}
    own = [(theta[o['key']], o['y']) for o in obs if o['scale'] == scale and o['key'] in theta]
    if len(own) < 3:
        return None
    return _pearson([t for t, _y in own], [y for _t, y in own])


def _spearman(xs: List[float], ys: List[float]) -> Optional[float]:
    def ranks(values):
        order = sorted(range(len(values)), key=lambda i: values[i])
        out = [0.0] * len(values)
        for r, i in enumerate(order):
            out[i] = float(r)
        return out
    return _pearson(ranks(xs), ranks(ys))


def stability(obs: List[dict], min_pairs: int, *, drop: float = 0.3, repeats: int = 20,
              seed: int = 0) -> Optional[dict]:
    """La STABILITÉ de l'indice d'une famille au seuil `min_pairs` (décision 7 : le seuil de
    recouvrement se MESURE) : on retire au hasard une part `drop` des modèles COMMUNS à deux bancs
    (de l'un des deux), on réajuste, et on compare aux capacités de l'ajustement complet sur les
    modèles restants. `{median_drift, worst_drift, median_rank_correlation, repeats}` — dérive en
    écarts-types de l'ancrage ; None si la famille ne se relie pas à ce seuil."""
    base = family_index(obs, min_pairs=min_pairs)
    if base['fit'] is None:
        return None
    anchor = base['fit']['anchor']
    kept = [o for o in obs if o['scale'] in set(base['linked'])]
    seen: Dict[str, set] = {}
    for o in kept:
        seen.setdefault(o['key'], set()).add(o['scale'])
    shared = sorted(k for k, s in seen.items() if len(s) >= 2)
    rng = random.Random(seed)
    drifts, correlations = [], []
    for _ in range(repeats):
        removed = {(k, rng.choice(sorted(seen[k]))) for k in shared if rng.random() < drop}
        trial = [o for o in kept if (o['key'], o['scale']) not in removed]
        again = family_index(trial, min_pairs=min_pairs, anchor=anchor)
        if again['fit'] is None:
            drifts.append(float('inf'))
            continue
        common = sorted(set(again['fit']['theta']) & set(base['fit']['theta']))
        xs = [base['fit']['theta'][k] for k in common]
        ys = [again['fit']['theta'][k] for k in common]
        drifts.append(max(abs(x - y) for x, y in zip(xs, ys)) if common else float('inf'))
        rho = _spearman(xs, ys)
        if rho is not None:
            correlations.append(rho)
    drifts.sort()
    correlations.sort()
    return {'median_drift': drifts[len(drifts) // 2], 'worst_drift': drifts[-1],
            'median_rank_correlation': (correlations[len(correlations) // 2]
                                        if correlations else None),
            'repeats': repeats}
