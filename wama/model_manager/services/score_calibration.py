"""L'ÉTALONNAGE des scores d'un détecteur, par (modèle, classe) — 2026-11-27, `ROADMAP §17quater`
(question de Fabien : « un seuil par classe ne suffit pas si, selon le modèle, le seuil produit un
résultat très variable » ; l'utilisateur garde UN réglage par classe).

L'échelle commune visée est la PRÉCISION LOCALE : la part des détections justes autour d'un score —
« la chance que la boîte soit vraiment un visage ». Le balayage de seuils du banc la donne déjà,
tranche par tranche (`bench --task detect-boxes --sweep --record`) : entre deux crans, les vrais
positifs gagnés sur les détections gagnées. Mesuré le 2026-11-26 : les scores de YOLO en sont
proches (yolov9e : 24 % sur [0,20-0,25)), ceux d'EgoBlur sur les plaques bien plus bas (0 à 6 % sur
[0,10-0,30)) — l'échelle dépend du modèle, de la classe ET du jeu.

① GARDÉ, sans entrer dans le choix des modèles : une ligne `ResultEvaluation` par (modèle, classe,
   jeu), sa VALEUR NULLE — `internal_quality.internal_scores` écarte toute ligne sans valeur, la
   sélection ne la voit donc jamais —, la courbe dans le détail avec l'identité du jeu.
② LUE : `curve(model_key, label)` réunit tous les jeux mesurés (comptes additionnés, chaque jeu
   pesant ses détections), puis rend la précision locale MONOTONE (régression isotone par
   ajustement des voisins, `_isotonic`) : un score plus haut ne vaut jamais moins. Un jeu sur
   lequel le modèle a été entraîné le flatte : `exclude` l'écarte, à l'appelant de le dire.
③ L'APPLICATION à la détection (le score ramené à cette échelle pour tous les moteurs) attend sa
   mesure avant/après et une décision : elle change ce qui est flouté.
"""
from __future__ import annotations

#: Le type d'objet d'une ligne d'étalonnage, suivi du nom du jeu (une ligne par jeu).
CALIBRATION_OBJECT = 'DetectionCalibration'
CALIBRATION_PROTOCOL = 'sweep_local_precision_v1'


def metric_for(label: str) -> str:
    """La métrique d'une classe (`calibration_<classe commune>`, 32 caractères au plus)."""
    from wama.common.utils.detections import common_label
    return ('calibration_' + common_label(label).replace(' ', '_'))[:32]


def bins_of(sweep: dict) -> list:
    """Les TRANCHES d'un balayage : `[(score bas, score haut, vrais positifs, détections)]`, entre
    deux crans consécutifs (le dernier va jusqu'à 1). Un cran sans compte exact (`tp`) n'en fait
    pas."""
    steps = sorted((float(t), row) for t, row in (sweep or {}).items()
                   if isinstance(row, dict) and row.get('tp') is not None)
    out = []
    for k, (low, row) in enumerate(steps):
        high, after = (steps[k + 1] if k + 1 < len(steps) else (1.0, {'tp': 0, 'detections': 0}))
        tp = int(row['tp']) - int(after['tp'])
        n = int(row['detections']) - int(after['detections'])
        if n > 0:
            out.append((low, high, max(tp, 0), n))
    return out


def record_sweep(entry, *, label: str, sweep: dict, reference_name: str, reference_sha256: str,
                 floor=None) -> None:
    """Garde le balayage d'UN modèle sur UN jeu, pour une classe (①) — valeur nulle : rien n'entre
    dans le choix des modèles."""
    from wama.common.models import ResultEvaluation
    ResultEvaluation.objects.update_or_create(
        app='model_manager', object_type=f'{CALIBRATION_OBJECT}:{reference_name}'[:64],
        object_id=entry.pk, metric=metric_for(label),
        defaults={'model_key': entry.model_key, 'value': None, 'direction': 'higher',
                  'protocol': CALIBRATION_PROTOCOL, 'reference_sha256': reference_sha256,
                  'reference_name': reference_name,
                  'detail': {'sweep': sweep, 'floor': floor, 'label': label}})


def _isotonic(points: list) -> list:
    """`[(score, valeur, poids)]` triés par score → valeurs NON DÉCROISSANTES, au plus près des
    mesures (moyenne pondérée des voisins qui se contredisent — l'ajustement isotone classique)."""
    blocks = [[v, w, 1] for _s, v, w in points]
    k = 0
    while k < len(blocks) - 1:
        if blocks[k][0] > blocks[k + 1][0] + 1e-12:
            v0, w0, c0 = blocks[k]
            v1, w1, c1 = blocks.pop(k + 1)
            blocks[k] = [(v0 * w0 + v1 * w1) / (w0 + w1), w0 + w1, c0 + c1]
            k = max(k - 1, 0)
        else:
            k += 1
    out = []
    for v, _w, count in blocks:
        out.extend([v] * count)
    return out


def curve(model_key: str, label: str, *, exclude=()) -> list:
    """La courbe d'étalonnage d'un modèle pour une classe (②) : `[(score, précision locale)]` au
    milieu de chaque tranche, tous les jeux mesurés réunis (sauf `exclude`, des noms de jeux),
    rendue monotone. Vide quand rien n'est mesuré."""
    from wama.common.models import ResultEvaluation
    pooled = {}
    rows = ResultEvaluation.objects.filter(model_key=model_key, metric=metric_for(label),
                                           protocol=CALIBRATION_PROTOCOL)
    for row in rows:
        if row.reference_name in exclude:
            continue
        for low, high, tp, n in bins_of((row.detail or {}).get('sweep')):
            key = (round(low, 3), round(high, 3))
            got = pooled.setdefault(key, [0, 0])
            got[0] += tp
            got[1] += n
    points = [((low + high) / 2, tp / n, n) for (low, high), (tp, n) in sorted(pooled.items()) if n]
    if not points:
        return []
    return [(round(s, 3), round(v, 4)) for (s, _v, _w), v in zip(points, _isotonic(points))]


def calibrated(points: list, score: float) -> float:
    """Le score ramené à l'échelle commune par la courbe (interpolation linéaire entre ses points,
    0 → 0 et 1 → 1 aux bouts) ; sans courbe, le score tel quel."""
    if not points:
        return float(score)
    xs = [0.0] + [p[0] for p in points] + [1.0]
    ys = [0.0] + [p[1] for p in points] + [max(1.0, points[-1][1])]
    score = min(max(float(score), 0.0), 1.0)
    for k in range(1, len(xs)):
        if score <= xs[k]:
            span = xs[k] - xs[k - 1]
            a = (score - xs[k - 1]) / span if span else 0.0
            return round(ys[k - 1] + a * (ys[k] - ys[k - 1]), 4)
    return round(ys[-1], 4)
