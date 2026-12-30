"""
Le banc des OBJETS faits d'une photo (2026-12-30, `ROADMAP §17ter.1`) — par construction, comme l'agrandissement : on
PHOTOGRAPHIE un objet 3D connu, le modèle le refait de cette photo, et ce qu'on VOIT des deux se compare.

Un modèle ne rend ni la taille ni l'orientation : son objet est d'abord recalé sur le vrai (rotation, position, UNE échelle ;
des proportions fausses restent donc une erreur). La NOTE est la ressemblance : les deux objets photographiés de tout
autour, sous la même lumière, leurs photos comparées par LPIPS (l'instrument du banc d'agrandissement ; plus bas = mieux).
Elle voit la forme, les couleurs et le détail, pas la propreté du maillage.

L'écart de FORME (part de la surface à plus de `NEAR` de l'autre) reste dans le détail et ne départage pas : une photo ne montre
pas la profondeur, et à 1 % cet écart ne mesurait que des proportions devinées (2026-12-30 : 47, 48 et 45 % pour trois modèles
que l'œil sépare nettement).

Chaque modèle passe par la porte de WAMA (`backend_instance_for_key`, le contrat de la tâche) avec ses réglages conseillés.
"""
import logging
import os
import time
from pathlib import Path

logger = logging.getLogger(__name__)

OBJECT_SHAPE_PROTOCOL = 'views8_v1'
OBJECT_SHAPE_OBJECT = 'ObjectShapeBench'
OBJECT_SHAPE_METRIC = 'lpips'
#: À quelle distance un point est encore SUR l'autre surface : 1 % de la diagonale (4 cm sur une voiture).
NEAR = 0.01
#: Points jugés de chaque côté (contre TOUTE l'autre surface), et pas du recalage depuis chaque orientation de départ.
POINTS, STEPS = 5000, 35
OBJECT_UNIT = 'object'
SEED = 42


def read_object_reference(sample: str) -> dict:
    """Une référence « objets photographiés » : `entries` = `{image, object, surface, azimuth}` (chemins relatifs au
    fichier de référence ; l'azimut est celui d'où la photo est prise, en degrés)."""
    import json
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    root = os.path.dirname(os.path.abspath(sample))
    for item in ref.get('entries') or ():
        for name in ('image', 'object', 'surface'):
            item[name] = os.path.normpath(os.path.join(root, item[name]))
            if not os.path.isfile(item[name]):
                raise ValueError(f"{sample} : fichier absent ({item[name]})")
    if not ref.get('entries'):
        raise ValueError(f"{sample} : aucune photo")
    return ref


def _unit_cloud(points):
    """La surface centrée, la diagonale ramenée à 1 ; `POINTS` de ses points, tirés au sort ; et la matrice qui l'y met."""
    import numpy as np
    points = np.asarray(points, dtype=float)
    if len(points) < 100 or not np.isfinite(points).all():
        raise ValueError("surface illisible ou presque vide")
    matrix = np.diag([1 / np.linalg.norm(np.ptp(points, axis=0))] * 3 + [1.0])
    matrix[:3, 3] = -matrix[0, 0] * (points.min(0) + points.max(0)) / 2
    points = points * matrix[0, 0] + matrix[:3, 3]
    return points, points[np.random.default_rng(0).choice(len(points), POINTS, replace=len(points) < POINTS)], matrix


def surface_gap(found, truth, azimuth: float = 0.0) -> dict:
    """L'écart entre deux surfaces (points, hauteur en Z), la première recalée sur la seconde : `{far, points, mean}`, et
    `matrices`, qui placent chacune dans le repère commun.
    `azimuth` : un modèle peut poser son objet face à la PHOTO ou face à l'objet ; les deux départs sont essayés, et leur dos."""
    import numpy as np
    from scipy.spatial import cKDTree
    (all_found, found, start), (all_truth, truth, frame) = _unit_cloud(found), _unit_cloud(truth)
    tree, whole, best = cKDTree(truth), cKDTree(all_truth), None
    for turn in np.radians([0, azimuth / 2, azimuth, azimuth + 20, -20, 180, azimuth + 180]):
        matrix = np.eye(4)
        matrix[:2, :2] = [[np.cos(turn), -np.sin(turn)], [np.sin(turn), np.cos(turn)]]
        placed = found @ matrix[:3, :3].T
        for _step in range(STEPS):
            near, back = tree.query(placed)[1], cKDTree(placed).query(truth)[1]
            source, target = np.r_[placed, placed[back]], np.r_[truth[near], truth]
            here, there = source.mean(0), target.mean(0)
            left, weights, right = np.linalg.svd((source - here).T @ (target - there))
            mirror = np.array([1, 1, np.sign(np.linalg.det(right.T @ left.T))])
            rotation = right.T @ np.diag(mirror) @ left.T
            scale = (weights * mirror).sum() / ((source - here) ** 2).sum()
            step = np.eye(4)
            step[:3, :3], step[:3, 3] = scale * rotation, there - scale * rotation @ here
            matrix = step @ matrix
            placed = found @ matrix[:3, :3].T + matrix[:3, 3]
        moved = all_found @ matrix[:3, :3].T + matrix[:3, 3]
        gaps = np.r_[whole.query(placed)[0], cKDTree(moved).query(truth)[0]]
        if best is None or gaps.mean() < best[0].mean():
            best = gaps, matrix @ start
    gaps, placing = best
    return {'far': int((gaps > NEAR).sum()), 'points': len(gaps), 'mean': float(gaps.mean()),
            'matrices': (placing, frame)}


def bench_object_shape(entry, sample: str, *, record: bool = False, limit: int = 0, **_) -> dict:
    """La ressemblance (LPIPS, tout autour) des objets qu'UN modèle fait d'une photo, aux objets photographiés."""
    import hashlib
    import tempfile

    import numpy as np

    from wama.common.backends.manager import backend_instance_for_key, run_contract
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.common.utils.object3d import outer_surface, outer_views

    from .bench import RECALL_APP, _quality_metric, _sampled, keep_other_set, write_bench_note
    from .eta_estimator import record_run
    from .internal_quality import PER_ITEM_KEY

    if gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement du modèle refusé")
    ref = read_object_reference(sample)
    if record:
        keep_other_set(entry, OBJECT_SHAPE_OBJECT, OBJECT_SHAPE_METRIC, ref.get('name'))
    entries = _sampled(ref['entries'], limit)
    backend, per_item, far, means, elapsed = backend_instance_for_key(entry.model_key), {}, [], [], 0.0
    metric = _quality_metric()
    backend.load()
    try:
        with tempfile.TemporaryDirectory(prefix='wama_object_bench_') as folder:
            for item in entries:
                made, points = os.path.join(folder, 'object.glb'), os.path.join(folder, 'surface.npy')
                start = time.perf_counter()
                run_contract(backend, work_image=item['image'], output_path=made, seed=SEED)
                elapsed += time.perf_counter() - start
                outer_surface(made, points)
                gap = surface_gap(np.load(points), np.load(item['surface']), float(item.get('azimuth') or 0))
                shots = []
                for path, matrix in zip((made, item['object']), gap['matrices']):
                    outer_views(path, points, matrix)
                    shots.append(np.load(points)[..., ::-1])                # l'instrument lit du BGR
                scores = [metric.score(image=one, reference=true) for one, true in zip(*shots)]
                per_item[Path(item['image']).name] = [round(sum(scores) / len(scores), 4), 1]
                far.append(gap['far'] / gap['points'])
                means.append(gap['mean'])
    finally:
        backend.unload()
    total = sum(row[0] for row in per_item.values())
    value, rate, mean = (round(k * sum(row) / len(entries), digits)
                         for k, row, digits in ((1, [total], 4), (1, far, 4), (100, means, 3)))
    record_run(entry.model_key, size=len(entries), unit=OBJECT_UNIT, process_seconds=elapsed)
    if record:
        # La population : la référence, les photos retenues, la règle.
        digest = hashlib.sha256('\n'.join(sorted(per_item)).encode('utf-8'))
        digest.update(str(ref.get('name')).encode('utf-8'))
        write_bench_note(
            dict(app=RECALL_APP, object_type=OBJECT_SHAPE_OBJECT, object_id=entry.pk, metric=OBJECT_SHAPE_METRIC),
            {'model_key': entry.model_key, 'value': value, 'direction': metric.direction, 'protocol': OBJECT_SHAPE_PROTOCOL,
             'reference_sha256': digest.hexdigest(),
             'reference_name': ref.get('name') or os.path.basename(os.path.dirname(sample)),
             'detail': {'errors': round(total, 4), 'reference_length': len(entries), 'unit': 'image',
                        'far_rate': rate, 'mean_gap_percent': mean, PER_ITEM_KEY: per_item,
                        's_per_object': round(elapsed / len(entries), 1)}})
    return {'outputs': len(entries), 'mean_confidence': None, 'load_s': None, 'inference_s': round(elapsed, 2),
            'saturated': False, 'lpips': value, 'far_rate': rate, 'mean_gap': mean, 's_per_object': round(elapsed / len(entries), 1)}
