"""Dimensions RÉELLES d'un objet, mesurées de près — au lieu du gabarit moyen de sa classe.

La distance « hauteur de boîte » (pinhole) divise une hauteur SUPPOSÉE, celle de la classe, par la
hauteur de la boîte en pixels : entre une citadine et un monospace, l'erreur est proportionnelle et
silencieuse, sur toute la trajectoire de l'objet. Proposition de Fabien (2026-12-17,
`CAM_ANALYZER_CHAINE_TRAITEMENT §[E]` 3bis) : mesurer l'objet quand il est PROCHE, là où une
référence de distance indépendante de sa taille est la plus sûre, puis s'en servir partout ailleurs.

Pour chaque vue proche, le rapport « distance de référence / distance par la hauteur de boîte » vaut
« hauteur réelle / hauteur de la classe ». Sa médiane sur les vues proches de l'objet est son
facteur ABSOLU ; rapporté à la médiane des objets de son GROUPE (une caméra et une classe), il devient
son facteur RELATIF. ⭐ C'est le relatif qui se sert : la part commune à tout le groupe (biais de la
caméra, hauteur de classe mal choisie) est mesurée par portée ailleurs (`placement_metrics.
range_bias_curve`, ⚑ range_correction côté cam_analyzer) — appliquer l'absolu par-dessus
corrigerait deux fois la même chose.

Le contrôle (`held_out_agreement`) juge le facteur LOIN de là où il a été appris : sur les vues de
15 à 25 m, l'écart entre la référence et la hauteur de boîte doit se resserrer d'un objet à l'autre
une fois le facteur appliqué. S'il ne se resserre pas, le facteur n'apporte rien.

Pur : numpy seul, ni Django ni session. La référence (projection sol, profondeur) est choisie par
l'appelant.
"""
from __future__ import annotations

from collections import defaultdict

import numpy as np

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import (FunctionSpec, PortSpec, ParamSpec,
                                                  FunctionCategory, register)

#: Portée des vues PROCHES où le facteur s'apprend (m). En deçà de 1,5 m, l'objet déborde de l'image ;
#: au-delà de 15 m, la référence elle-même se dégrade (§Limites, « exploitable en deçà de 15-20 m »).
NEAR_MIN_M = 1.5
NEAR_MAX_M = 15.0
#: Vues proches minimum pour qu'un objet ait un facteur.
MIN_NEAR_OBS = 5
#: Facteur RELATIF plausible : un objet 40 % plus grand ou 40 % plus petit que la médiane de sa classe
#: est plus souvent une classe fausse (camionnette rangée « voiture ») qu'un gabarit réel.
RELATIVE_BOUNDS = (0.6, 1.6)
#: Objets minimum dans un groupe pour que sa médiane serve de base ; sinon, la population entière.
GROUP_MIN_OBJECTS = 10
#: Portée du contrôle (m) : là où le facteur n'a PAS été appris.
CHECK_RANGE_M = (15.0, 25.0)


def object_height_scales(observations, *, near_min_m=NEAR_MIN_M, near_max_m=NEAR_MAX_M,
                         min_obs=MIN_NEAR_OBS, bounds=RELATIVE_BOUNDS, group_min=GROUP_MIN_OBJECTS):
    """Facteur de hauteur de chaque objet, depuis ses vues proches.

    `observations` : itérable de `(objet, groupe, référence_m, boîte_m)` — `référence_m` est une
    distance indépendante de la taille de l'objet (projection sol, profondeur), `boîte_m` la distance
    par la hauteur de boîte, sur le MÊME axe. Seules les vues où la référence est dans
    [`near_min_m`, `near_max_m`] comptent.

    Rend `(facteurs, rapport)` : `facteurs` = {objet: {'scale', 'relative', 'n', 'group'}} pour les
    objets retenus (`scale` absolu, `relative` rapporté à la base de son groupe) ; `rapport` compte
    les objets vus de près, écartés (trop peu de vues, facteur hors bornes) et retenus, et donne la
    base de chaque groupe."""
    ratios = defaultdict(list)
    group_of = {}
    for obj, group, ref, box in observations:
        if ref is None or box is None or box <= 0 or not (near_min_m <= ref <= near_max_m):
            continue
        ratios[obj].append(ref / box)
        group_of[obj] = group
    absolute = {}
    few = 0
    for obj, rs in ratios.items():
        if len(rs) < min_obs:
            few += 1
            continue
        absolute[obj] = (float(np.median(rs)), len(rs))
    by_group = defaultdict(list)
    for obj, (k, _n) in absolute.items():
        by_group[group_of[obj]].append(k)
    population = float(np.median([k for k, _n in absolute.values()])) if absolute else None
    bases = {g: (float(np.median(ks)), 'group') if len(ks) >= group_min else (population, 'population')
             for g, ks in by_group.items()}
    scales, out_of_bounds = {}, 0
    for obj, (k, n) in absolute.items():
        base = bases[group_of[obj]][0]
        rel = k / base if base else None
        if rel is None or not (bounds[0] <= rel <= bounds[1]):
            out_of_bounds += 1
            continue
        scales[obj] = {'scale': round(k, 4), 'relative': round(rel, 4), 'n': n, 'group': group_of[obj]}
    rel_values = sorted(v['relative'] for v in scales.values())
    report = {
        'objects_seen_near': len(ratios),
        'too_few_views': few,
        'out_of_bounds': out_of_bounds,
        'kept': len(scales),
        'bases': {str(g): {'scale': round(b, 4) if b else None, 'from': src,
                           'objects': len(by_group[g])} for g, (b, src) in bases.items()},
        'relative_p10_p50_p90': ([round(float(np.percentile(rel_values, q)), 3) for q in (10, 50, 90)]
                                 if rel_values else None),
    }
    return scales, report


def held_out_agreement(observations, scales, *, check_range_m=CHECK_RANGE_M):
    """Le facteur juge-t-il juste LOIN de là où il a été appris ? Sur les vues des objets qui ont un
    facteur, la référence dans `check_range_m`, l'écart logarithmique « référence / boîte » est centré
    par groupe puis résumé par son écart absolu médian, avant et après la boîte multipliée par le
    facteur RELATIF. Plus bas = les objets d'un groupe s'accordent mieux avec la référence ; la part
    commune au groupe (son biais moyen) n'entre pas dans la mesure, elle n'est pas la sienne.

    Rend {'objects', 'observations', 'mad_before', 'mad_after'} (None sans vue dans la plage)."""
    lo, hi = check_range_m
    before, after = defaultdict(list), defaultdict(list)
    objects = set()
    for obj, group, ref, box in observations:
        s = scales.get(obj)
        if s is None or ref is None or box is None or box <= 0 or not (lo <= ref <= hi):
            continue
        before[group].append(np.log(ref / box))
        after[group].append(np.log(ref / (box * s['relative'])))
        objects.add(obj)

    def _mad(per_group):
        dev = [abs(v - m) for vals in per_group.values() for m in [np.median(vals)] for v in vals]
        return round(float(np.median(dev)), 4) if dev else None

    return {'objects': len(objects), 'observations': sum(len(v) for v in before.values()),
            'mad_before': _mad(before), 'mad_after': _mad(after)}


def object_height_scales_frame(observations: TypedFrame, *, near_max_m=NEAR_MAX_M, min_obs=MIN_NEAR_OBS,
                               group_min=GROUP_MIN_OBJECTS) -> TypedFrame:
    """Enveloppe `TypedFrame → TypedFrame` du catalogue (`view.apply()`, Studio) : une ligne par objet
    retenu ; le rapport (bases des groupes, écartés) et le contrôle 15-25 m voyagent dans `meta`."""
    import pandas as pd
    rows = [(r['object'], r['group'], float(r['reference_m']), float(r['box_m']))
            for _, r in observations.df.iterrows()]
    scales, report = object_height_scales(rows, near_max_m=near_max_m, min_obs=min_obs, group_min=group_min)
    report['check_15_25m'] = held_out_agreement(rows, scales)
    out = [{'object': obj, **{k: v for k, v in s.items()}} for obj, s in scales.items()]
    return TypedFrame(pd.DataFrame(out), DataType.TABLE, meta=report)


# ── Capacité au catalogue (auto-déclarée) ─────────────────────────────────────

SPEC = register(FunctionSpec(
    key='object_height_scales',
    name="Hauteur réelle d'un objet (vues proches)",
    description="Facteur de hauteur de chaque objet, appris sur ses vues PROCHES où une référence de "
                "distance indépendante de sa taille (projection sol, profondeur) est sûre : médiane "
                "du rapport référence / distance par la hauteur de boîte. Rendu ABSOLU (hauteur réelle "
                "÷ hauteur de classe) et RELATIF à la médiane de son groupe (caméra × classe) — le "
                "relatif se sert, la part commune au groupe étant mesurée par portée ailleurs.",
    category=FunctionCategory.AGGREGATE,
    tags=['geometry', 'distance', 'pinhole', 'per-object'],
    inputs=[
        PortSpec('observations', DataType.TABLE,
                 required_fields=['object', 'group', 'reference_m', 'box_m'],
                 description="Une ligne par vue d'un objet : sa distance de RÉFÉRENCE et sa distance "
                             "par la hauteur de boîte, sur le même axe. `group` = ce qui partage un "
                             "biais commun (une caméra et une classe)."),
    ],
    outputs=[
        PortSpec('scales', DataType.TABLE, produced_fields=['object', 'scale', 'relative', 'n', 'group'],
                 description="Un facteur par objet retenu. `relative` multiplie la distance par la "
                             "hauteur de boîte de CET objet ; `scale` × hauteur de classe = sa "
                             "hauteur réelle estimée."),
    ],
    params=[
        ParamSpec('near_max_m', 'float', NEAR_MAX_M, 3.0, 40.0, unit='m',
                  description='Portée maximale des vues où le facteur s’apprend.', label='Vues proches jusqu’à'),
        ParamSpec('min_obs', 'int', MIN_NEAR_OBS, 1, 1000, unit='',
                  description='Vues proches minimum pour qu’un objet ait un facteur.', label='Vues proches (minimum)'),
        ParamSpec('group_min', 'int', GROUP_MIN_OBJECTS, 1, 10000, unit='',
                  description='Objets minimum pour que la médiane d’un groupe serve de base.',
                  label='Objets par groupe (minimum)'),
    ],
    cost={'cpu_bound': True},
    projects=['ENA'],
    fn=object_height_scales_frame,
))
