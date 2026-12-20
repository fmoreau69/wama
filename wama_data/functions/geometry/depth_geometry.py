"""
Géométrie de la PROFONDEUR monoculaire — briques PURES (numpy seul), réutilisables.

Cœur de calcul de l'amélioration « profondeur » de cam_analyzer (§[E]), extrait ICI (tronc
commun WAMA Data) plutôt que dans `cam_analyzer/utils/` : rien de couplé à Django / à une
session / au modèle. L'app charge Depth Pro, décode les frames et écrit en base ; elle
DÉLÈGUE à ces fonctions tout le calcul géométrique (déprojection → nuage → plan RANSAC →
pitch/hauteur ; profondeur au contact-sol d'une bbox). Deux capabilities visibles au
catalogue (`/model-manager/functions/`, Studio) s'y auto-déclarent en fin de module.

Repère caméra : X-droite, Y-BAS, Z-avant (mètres). La normale-sol unitaire est orientée
vers le HAUT, donc `ny < 0`. Le signe du pitch (piqué caméra, >0 = vers le bas) suit
`atan2(-nz, -ny)` — corrigé et gardé le 2026-09-28 (voir `plane_pitch_height`).
Les pixels ne sont pas forcément carrés : `focal_y_px` porte la focale verticale.

Aucune dépendance app : un module de `common/` qui importerait cam_analyzer serait une
inversion de dépendance (cf. skill cam-analyzer §3).
"""
from __future__ import annotations

import math

import numpy as np

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import (FunctionSpec, PortSpec, ParamSpec,
                                 FunctionCategory, register)


# ── Primitives PURES (numpy) ──────────────────────────────────────────────────

def deproject_depth(depth_m, focal_px, mask=None, *, cx=None, cy=None, focal_y_px=None,
                    z_min=1.5, z_max=60.0, max_points=4000):
    """Nuage de points 3D (N,3) en repère caméra depuis une carte de profondeur métrique.

    `depth_m` : raster HxW en mètres. `focal_px` : focale HORIZONTALE en pixels (repli ~0.8·W
    en amont). `focal_y_px` : focale VERTICALE, si elle diffère — None = pixels carrés, la même
    que `focal_px`. ⚠ Elle diffère sur le rig ENA (2026-09-28) : 110° H / 61° V sur ~384×248
    donnent fx ≈ 134 px et fy ≈ 210 px ; déprojeter avec fx seul exagère la hauteur des points
    d'un facteur ~1,6 et fausse le pitch du plan de sol qu'on en tire.
    `mask` : booléen HxW restreignant les pixels retenus (ex. zone roulable) ; None = tout.
    Filtre la plage utile [z_min, z_max] et sous-échantillonne à `max_points` pour le budget.
    Retourne un tableau float32 (N,3) [x, y, z], éventuellement vide (0,3)."""
    depth_m = np.asarray(depth_m, dtype=np.float32)
    h, w = depth_m.shape[:2]
    if cx is None:
        cx = w / 2.0
    if cy is None:
        cy = h / 2.0
    f = float(focal_px) if focal_px else (0.8 * w)
    fy = float(focal_y_px) if focal_y_px else f
    if f <= 1e-6 or fy <= 1e-6:
        return np.empty((0, 3), dtype=np.float32)

    if mask is not None:
        vs, us = np.nonzero(np.asarray(mask, dtype=bool))
    else:
        vs, us = np.mgrid[0:h, 0:w].reshape(2, -1)
    if len(us) == 0:
        return np.empty((0, 3), dtype=np.float32)
    if max_points and len(us) > max_points:
        sel = np.linspace(0, len(us) - 1, int(max_points)).astype(int)
        us, vs = us[sel], vs[sel]

    z = depth_m[vs, us].astype(np.float32)
    valid = (z > z_min) & (z < z_max) & np.isfinite(z)
    if not valid.any():
        return np.empty((0, 3), dtype=np.float32)
    us, vs, z = us[valid], vs[valid], z[valid]
    x = (us - cx) * z / f
    y = (vs - cy) * z / fy
    return np.stack([x, y, z], axis=1).astype(np.float32)


def fit_plane_ransac(points, *, iters=250, thresh=0.10, min_inliers=100, seed=20260805):
    """Ajuste un plan par RANSAC sur un nuage (N,3), puis raffine (SVD sur inliers).

    Retourne (normal (3,), offset, n_inliers, rms_m) avec la normale UNITAIRE orientée vers
    le haut (repère caméra : haut = -Y, donc `normal[1] <= 0`) et le plan `n·p + offset = 0`.
    None si le nuage est trop petit ou aucun plan ne réunit `min_inliers`."""
    pts = np.asarray(points, dtype=np.float32)
    n_pts = len(pts)
    if n_pts < 3:
        return None
    rng = np.random.default_rng(seed)
    best_c, best_n, best_d = 0, None, 0.0
    for _ in range(int(iters)):
        idx = rng.choice(n_pts, size=3, replace=False)
        p0, p1, p2 = pts[idx[0]], pts[idx[1]], pts[idx[2]]
        n = np.cross(p1 - p0, p2 - p0)
        nn = np.linalg.norm(n)
        if nn < 1e-6:
            continue
        n = n / nn
        d = -float(n.dot(p0))
        dist = np.abs(pts.dot(n) + d)
        c = int((dist < thresh).sum())
        if c > best_c:
            best_c, best_n, best_d = c, n, d
    if best_n is None or best_c < min_inliers:
        return None
    # Raffinement moindres carrés sur les inliers (SVD sur nuage centré).
    dist = np.abs(pts.dot(best_n) + best_d)
    inl = pts[dist < thresh]
    if len(inl) >= 3:
        c0 = inl.mean(axis=0)
        # `full_matrices=False` : seul Vᵀ (3×3) sert. Par défaut numpy calcule aussi U en N×N —
        # 2 Go à 22 000 inliers, MemoryError au-delà (mesuré le 2026-09-28 sur des cartes
        # ZoeDepth, dont les routes propres donnent bien plus d'inliers que Depth Pro).
        _, _, vt = np.linalg.svd(inl - c0, full_matrices=False)
        best_n = vt[-1] / np.linalg.norm(vt[-1])
        best_d = -float(best_n.dot(c0))
        dist = np.abs(inl.dot(best_n) + best_d)
    # Orienter la normale vers le HAUT (en repère caméra, le haut est -Y).
    if best_n[1] > 0:
        best_n, best_d = -best_n, -best_d
    rms_m = float(np.sqrt(np.mean(dist ** 2))) if len(inl) else None
    return best_n, best_d, best_c, rms_m


def plane_pitch_height(normal, offset):
    """(pitch_deg, height_m) depuis un plan-sol (normale vers le haut, `n·p + offset = 0`).
    Pitch (piqué caméra, >0 = vers le bas, la convention de `GroundProjector` et de la calib 2a)
    = atan2(−nz, −ny) ; hauteur caméra = |offset|.

    ⚠ Corrigé le 2026-09-28 : la formule était atan2(+nz, −ny), qui rend une caméra penchée VERS
    LE BAS avec un pitch NÉGATIF. Une caméra penchée de θ vers le bas voit le haut du monde selon
    (0, −cos θ, −sin θ) : nz < 0. La « validation » du 2026-08-05 générait sa route synthétique
    avec la même convention qu'elle vérifiait — circulaire. La garde vit désormais dans
    `tests_depth_geometry`, sur une route construite par ROTATION de la caméra."""
    n = np.asarray(normal, dtype=np.float64)
    pitch_deg = math.degrees(math.atan2(-float(n[2]), -float(n[1])))
    height_m = abs(float(offset))
    return pitch_deg, height_m


def ground_point_at_pitch(lateral_m, forward_m, height_m, from_pitch_deg, to_pitch_deg, *,
                          min_depression_deg=0.5):
    """Le point au sol que le MÊME pixel donnerait sous un autre tangage (caméra à `height_m` du sol,
    sol plat, pitch > 0 vers le bas) : (latéral, avant) en mètres dans le repère horizontal de la
    caméra, mesurés sous `from_pitch_deg`, rendus sous `to_pitch_deg`. Exact pour une projection sol
    sténopé (le pixel est retrouvé, puis reprojeté) ; None si le rayon passe à moins de
    `min_depression_deg` sous l'horizon d'un des deux tangages (au-delà, le sol n'est plus mesurable).

    Sert à juger une mesure apprise sous un tangage contre une projection faite sous un autre (cam_analyzer,
    ⚑ range_curve_same_pitch, 2026-12-20) : au loin, un degré y déplace le point d'un quart de sa portée."""
    if forward_m is None or forward_m <= 0 or height_m is None or height_m <= 0:
        return None
    p0, p1 = math.radians(from_pitch_deg), math.radians(to_pitch_deg)
    alpha = math.atan2(height_m, forward_m) - p0        # angle du rayon sous l'axe optique (y = tan α)
    floor = math.radians(min_depression_deg)
    if p0 + alpha < floor or p1 + alpha < floor:
        return None
    y = math.tan(alpha)
    den0 = y * math.cos(p0) + math.sin(p0)              # = (hauteur / distance le long du rayon) / ‖(x, y, 1)‖
    den1 = y * math.cos(p1) + math.sin(p1)
    x = lateral_m * den0 / height_m
    return (height_m * x / den1, height_m * (math.cos(p1) - y * math.sin(p1)) / den1)


def anchor_depth_scale(height_fitted_m, height_ref_m, *, bounds=(0.1, 10.0)):
    """Facteur d'échelle d'une profondeur monoculaire, ancré sur la hauteur CONNUE de la caméra.

    Un facteur d'échelle global sur la profondeur multiplie la hauteur du plan de sol ajusté par
    ce même facteur et laisse le pitch inchangé (le plan passe par l'origine à l'échelle près).
    D'où `scale = hauteur de référence / hauteur ajustée`, à MULTIPLIER aux profondeurs. None si
    une hauteur manque ou si le facteur sort de `bounds` (un facteur × 20 dit une carte fausse,
    pas une échelle). Une erreur sur la hauteur de référence se reporte, relative et identique,
    sur toutes les distances : 10 cm sur 2,4 m = 4 %."""
    try:
        hf, hr = float(height_fitted_m), float(height_ref_m)
    except (TypeError, ValueError):
        return None
    if hf <= 1e-6 or hr <= 1e-6:
        return None
    scale = hr / hf
    return scale if bounds[0] <= scale <= bounds[1] else None


def ground_plane_from_depth(depth_m, drivable_mask, focal_px, *, cx=None, cy=None,
                            focal_y_px=None, z_min=1.5, z_max=60.0, max_points=4000,
                            ransac_thresh=0.10, min_inliers=100):
    """Cœur PUR usage 4 : (pitch_deg, height_m) du plan de sol depuis UNE carte de profondeur
    restreinte à la zone roulable. Compose déprojection → RANSAC → pitch/hauteur.
    `focal_y_px` : focale verticale si les pixels ne sont pas carrés (cf. `deproject_depth`).

    Retourne un dict {pitch_deg, height_m, n_inliers, n_points, rms_m} ou None (nuage/plan
    insuffisant). N'APPLIQUE AUCUN garde-fou physique (plage rig) : l'appelant décide de
    retenir ou de replier — la géométrie pure reste agnostique du véhicule."""
    pts = deproject_depth(depth_m, focal_px, mask=drivable_mask, cx=cx, cy=cy,
                          focal_y_px=focal_y_px, z_min=z_min, z_max=z_max, max_points=max_points)
    if len(pts) < min_inliers:
        return None
    fit = fit_plane_ransac(pts, thresh=ransac_thresh, min_inliers=min_inliers)
    if fit is None:
        return None
    normal, offset, n_inl, rms_m = fit
    pitch_deg, height_m = plane_pitch_height(normal, offset)
    return {'pitch_deg': round(pitch_deg, 2), 'height_m': round(height_m, 3),
            'n_inliers': int(n_inl), 'n_points': int(len(pts)),
            'rms_m': round(rms_m, 3) if rms_m is not None else None}


def contact_depth(depth_m, bbox, *, half=3, d_min=0.3, d_max=120.0):
    """Cœur PUR usages 3+1 : profondeur métrique au point de CONTACT SOL d'une bbox (centre du
    bord bas), médiane d'un petit patch (±`half` px) pour la robustesse. None si aucun
    échantillon plausible dans [d_min, d_max]."""
    depth_m = np.asarray(depth_m, dtype=np.float32)
    h, w = depth_m.shape[:2]
    x1, y1, x2, y2 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
    u = int(round((x1 + x2) / 2.0))
    v = int(round(y2))
    u = min(max(u, 0), w - 1)
    v = min(max(v, 0), h - 1)
    u0, u1 = max(0, u - half), min(w, u + half + 1)
    v0, v1 = max(0, v - half), min(h, v + half + 1)
    patch = depth_m[v0:v1, u0:u1]
    vals = patch[np.isfinite(patch) & (patch > d_min) & (patch < d_max)]
    if vals.size < 2:
        return None
    return float(np.median(vals))


def masked_depth(depth_m, mask):
    """Profondeur MÉDIANE sous un objet (masque booléen HxW de la carte) — la mesure d'un objet
    qui ne touche pas le sol (visage, plaque, logo), là où `contact_depth` lit le point de contact
    d'un usager de la route. None si la carte ne dit rien sous lui.
    Mesuré le 2026-11-25 (anonymizer, 1 221 paires d'objets de même classe, arbitre = taille
    apparente) : la médiane classe 96 % des paires, le contact 90-93 %."""
    values = np.asarray(depth_m, dtype=np.float32)[np.asarray(mask, dtype=bool)]
    values = values[np.isfinite(values)]
    return float(np.median(values)) if values.size else None


# ── Capabilities catalogue (auto-déclarées) ───────────────────────────────────

SPEC_GROUND = register(FunctionSpec(
    key='depth_ground_plane',
    name='Plan de sol par profondeur',
    description="Estime le pitch/hauteur caméra en ajustant (RANSAC) un plan sur le nuage de "
                "points déprojeté depuis une carte de profondeur métrique restreinte à la zone "
                "roulable. Brique PURE : la géométrie ne connaît ni le rig ni la session ; les "
                "garde-fous physiques et le repli homographie restent à l'appelant.",
    category=FunctionCategory.INDICATOR,
    tags=['geometry', 'depth', 'monocular', 'needs-calibration'],
    inputs=[
        PortSpec('depth', DataType.DEPTH_MAP,
                 description='Carte de profondeur métrique HxW (mètres) + focale (px).'),
        PortSpec('drivable', DataType.DEPTH_MAP, optional=True,
                 description='Masque booléen HxW de la zone roulable (sinon tout le raster).'),
    ],
    outputs=[
        PortSpec('ground_plane', DataType.SCALAR,
                 produced_fields=['pitch_deg', 'height_m', 'n_inliers', 'rms_m'],
                 description="Plan de sol ajusté : pose de la caméra (`pitch_deg`, `height_m`) "
                             "ET la qualité de l'ajustement — `n_inliers` (combien de points "
                             "soutiennent le plan) et `rms_m` (résidu). Ces deux derniers ne "
                             "sont pas décoratifs : un plan tenu par peu d'inliers ou à fort "
                             "résidu ne vaut pas celui d'une route bien vue."),
    ],
    params=[
        ParamSpec('z_min', 'float', 1.5, 0.1, 20.0, unit='m', description='Profondeur min retenue (route utile).',
                  label='Profondeur minimale'),
        ParamSpec('z_max', 'float', 60.0, 5.0, 200.0, unit='m', description='Profondeur max retenue.',
                  label='Profondeur maximale'),
        ParamSpec('ransac_thresh', 'float', 0.10, 0.01, 1.0, unit='m', description='Seuil inlier au plan.',
                  label="Seuil d'appartenance au plan"),
        ParamSpec('min_inliers', 'int', 100, 3, 100000, unit='', description='Inliers minimum pour valider le plan.',
                  label='Points du plan (minimum)'),
    ],
    cost={'cpu_bound': True},
    projects=['ENA'],
    fn=ground_plane_from_depth,
))

SPEC_CONTACT = register(FunctionSpec(
    key='depth_contact_distance',
    name='Distance au contact-sol (profondeur)',
    description="Profondeur métrique au point de contact-sol d'une bbox (médiane d'un patch au "
                "centre du bord bas) : 3ᵉ source de distance indépendante du pinhole et de "
                "l'homographie. Brique PURE réutilisable par tout cross-check de distance.",
    category=FunctionCategory.INDICATOR,
    tags=['geometry', 'depth', 'monocular', 'distance'],
    inputs=[
        PortSpec('depth', DataType.DEPTH_MAP,
                 description='Carte de profondeur métrique HxW (mètres).'),
        PortSpec('detections', DataType.DETECTIONS, required_fields=['bbox'],
                 description='Objets dont on mesure la distance au contact-sol.'),
    ],
    outputs=[
        PortSpec('detections', DataType.DETECTIONS, produced_fields=['depth_distance_m'],
                 description="Les mêmes objets, enrichis d'une distance en mètres lue au point "
                             "de contact-sol. Champ ADDITIF : la distance pinhole existante "
                             "n'est pas remplacée — c'est leur écart qui fait la mesure."),
    ],
    params=[
        ParamSpec('half', 'int', 3, 0, 32, unit='px', description='Demi-taille du patch médian.',
                  label='Demi-taille du patch'),
        ParamSpec('d_min', 'float', 0.3, 0.0, 10.0, unit='m', description='Profondeur plausible min.',
                  label='Profondeur plausible minimale'),
        ParamSpec('d_max', 'float', 120.0, 5.0, 300.0, unit='m', description='Profondeur plausible max.',
                  label='Profondeur plausible maximale'),
    ],
    cost={'cpu_bound': True},
    projects=['ENA'],
    fn=contact_depth,
))
