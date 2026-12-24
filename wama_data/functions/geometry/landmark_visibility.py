"""
Quand un repère connu est-il dans le champ d'une caméra embarquée ? — brique commune WAMA Data.

Question (Fabien, 2026-12-24) : maintenant que la carte dit où sont tous les passages piétons d'une
session, ne segmenter (SAM3, coûteux) que les images où l'un d'eux est VU, mais toutes ces images —
plutôt qu'une image sur six de chaque fenêtre d'intersection. La réponse est purement géométrique :
la pose de la plateforme le long du temps, les contours des repères sur la carte, et pour la caméra
son orientation, son champ horizontal, sa position de montage et une portée au-delà de laquelle un
marquage au sol ne se voit plus.

Repère véhicule : (latéral vers la DROITE, longitudinal vers l'AVANT), origine choisie par l'appelant
(le cam_analyzer : centre arrière) ; cap et orientation de caméra en degrés, sens HORAIRE (cap depuis
le nord, caméra depuis l'avant du véhicule). Un repère est vu dès qu'un point de son contour (contour
densifié, pour qu'un grand repère dont aucun sommet n'entre dans le champ soit tout de même vu) tombe
dans le secteur de la caméra, marge comprise, à moins de la portée. Les plages rendues sont élargies de
`pad_s` et fusionnées : c'est une PORTÉE de traitement, généreuse — une image de trop coûte du calcul,
une image manquée perd une mesure.
"""
from __future__ import annotations

import math

import numpy as np

from wama.common.catalog.data_types import DataType, TypedFrame
from wama.common.catalog.function_catalog import (FunctionSpec, PortSpec, ParamSpec,
                                                  FunctionCategory, register)
from wama.common.utils.intervals import merge_intervals

#: Portée (m) au-delà de laquelle on ne cherche plus le repère.
MAX_RANGE_M = 40.0
#: Marge angulaire (degrés) ajoutée de chaque côté du champ : orientation et champ sont des estimations.
MARGIN_DEG = 5.0
#: Élargissement (s) de chaque plage avant fusion.
PAD_S = 1.0
#: Pas (s) auquel la pose est interpolée entre deux points de la trajectoire.
STEP_S = 0.25
#: Pas (m) de densification des contours.
DENSIFY_M = 1.0


def _densify(polygon, step_m=DENSIFY_M):
    pts = [(float(e), float(n)) for e, n in polygon]
    if len(pts) < 2:
        return np.array(pts, dtype=float).reshape(-1, 2)
    out = []
    for (e0, n0), (e1, n1) in zip(pts, pts[1:] + pts[:1]):
        k = max(1, int(math.ceil(math.hypot(e1 - e0, n1 - n0) / step_m)))
        for i in range(k):
            a = i / k
            out.append((e0 + a * (e1 - e0), n0 + a * (n1 - n0)))
    return np.array(out, dtype=float)


def _resample_track(trajectory, step_s):
    """Poses (t, est, nord, cap) interpolées tous les `step_s` — cap par le plus court arc."""
    rows = np.asarray(trajectory, dtype=float).reshape(-1, 4)
    if len(rows) < 2:
        return rows
    rows = rows[np.argsort(rows[:, 0])]
    out = []
    for a, b in zip(rows[:-1], rows[1:]):
        dt = b[0] - a[0]
        k = max(1, int(math.ceil(dt / step_s))) if dt > 0 else 1
        dh = (b[3] - a[3] + 180.0) % 360.0 - 180.0
        for i in range(k):
            f = i / k
            out.append((a[0] + f * dt, a[1] + f * (b[1] - a[1]), a[2] + f * (b[2] - a[2]),
                        (a[3] + f * dh) % 360.0))
    out.append(tuple(rows[-1]))
    return np.array(out, dtype=float)


def landmark_view_spans(trajectory, polygons, *, yaw_deg, fov_h_deg, mount=(0.0, 0.0),
                        max_range_m=MAX_RANGE_M, margin_deg=MARGIN_DEG, pad_s=PAD_S, step_s=STEP_S):
    """Plages de temps [[t0, t1], …] (temps de la trajectoire) où au moins un repère est dans le champ.

    `trajectory` : lignes (t, est, nord, cap°) ; `polygons` : contours [(est, nord), …] dans le même
    repère local ; `mount` : (latéral, longitudinal) de la caméra dans le repère véhicule."""
    clouds = [c for c in (_densify(p) for p in (polygons or [])) if len(c)]
    samples = _resample_track(trajectory, step_s)
    if not clouds or len(samples) == 0:
        return []
    pts = np.vstack(clouds)
    centre = pts.mean(axis=0)
    reach = float(np.max(np.hypot(pts[:, 0] - centre[0], pts[:, 1] - centre[1])))
    reach += max_range_m + math.hypot(*mount) + 1.0
    half = fov_h_deg / 2.0 + margin_deg
    seen_t = []
    for t, e, n, h in samples:
        if math.hypot(e - centre[0], n - centre[1]) > reach:
            continue
        hr = math.radians(h)
        s, c = math.sin(hr), math.cos(hr)
        de, dn = pts[:, 0] - e, pts[:, 1] - n
        lateral = de * c - dn * s - mount[0]
        longitudinal = de * s + dn * c - mount[1]
        dist = np.hypot(lateral, longitudinal)
        bearing = np.degrees(np.arctan2(lateral, longitudinal))
        off = (bearing - yaw_deg + 180.0) % 360.0 - 180.0
        if np.any((dist <= max_range_m) & (np.abs(off) <= half)):
            seen_t.append(t)
    # deux instants vus à un pas d'écart forment une seule plage (tolérance = le pas, et un peu plus :
    # un intervalle de la trajectoire plus long que le pas en produit de plus courts)
    return [[round(a, 3), round(b, 3)]
            for a, b in merge_intervals([[t - pad_s, t + pad_s] for t in seen_t], tol=step_s * 1.01 + 1e-6)]


def landmark_view_spans_frame(trajectory: TypedFrame, landmarks: TypedFrame, *, yaw_deg=0.0,
                              fov_h_deg=90.0, mount_lateral_m=0.0, mount_longitudinal_m=0.0,
                              max_range_m=MAX_RANGE_M, margin_deg=MARGIN_DEG, pad_s=PAD_S) -> TypedFrame:
    """Wrapper FunctionSpec : trajectoire (`time`, `east`, `north`, `heading`), repères (`landmark`,
    `east`, `north` — les sommets d'un contour dans l'ordre, une ligne par sommet)."""
    import pandas as pd
    tr = trajectory.df
    rows = list(zip(tr['time'], tr['east'], tr['north'], tr['heading']))
    lm = landmarks.df
    polys = [list(zip(g['east'], g['north'])) for _, g in lm.groupby('landmark', sort=False)]
    spans = landmark_view_spans(rows, polys, yaw_deg=yaw_deg, fov_h_deg=fov_h_deg,
                                mount=(mount_lateral_m, mount_longitudinal_m), max_range_m=max_range_m,
                                margin_deg=margin_deg, pad_s=pad_s)
    return TypedFrame(pd.DataFrame(spans, columns=['start', 'end']), DataType.TABLE)


LANDMARK_VIEW_SPANS_SPEC = register(FunctionSpec(
    key='landmark_view_spans',
    name="Plages où un repère de la carte est dans le champ d'une caméra",
    description="Les instants où au moins un repère connu (passage piéton de l'orthophoto, ligne peinte) "
                "est dans le champ horizontal d'une caméra embarquée, à moins d'une portée donnée : pose "
                "de la plateforme interpolée, contours densifiés, secteur de la caméra élargi d'une marge. "
                "Sert à borner un traitement coûteux (segmentation) aux seules images où le repère est vu.",
    category=FunctionCategory.TRANSFORM,
    tags=['geometry', 'camera', 'markings', 'scope', 'orthophoto'],
    inputs=[
        PortSpec('trajectory', DataType.TABLE, required_fields=['time', 'east', 'north', 'heading'],
                 description="Pose de la plateforme dans un repère local (m), cap en degrés depuis le nord."),
        PortSpec('landmarks', DataType.TABLE, required_fields=['landmark', 'east', 'north'],
                 description="Contours des repères, une ligne par sommet, dans le même repère local."),
    ],
    outputs=[
        PortSpec('spans', DataType.TABLE, produced_fields=['start', 'end'],
                 description="Plages de temps (temps de la trajectoire), élargies et fusionnées."),
    ],
    params=[
        ParamSpec('yaw_deg', 'float', 0.0, -180.0, 180.0, unit='°',
                  description="Orientation de la caméra, sens horaire depuis l'avant.", label='Orientation'),
        ParamSpec('fov_h_deg', 'float', 90.0, 10.0, 180.0, unit='°', description='Champ horizontal.',
                  label='Champ'),
        ParamSpec('max_range_m', 'float', MAX_RANGE_M, 5.0, 100.0, unit='m',
                  description="Au-delà, le repère n'est pas cherché.", label='Portée'),
        ParamSpec('margin_deg', 'float', MARGIN_DEG, 0.0, 30.0, unit='°',
                  description='Marge de chaque côté du champ.', label='Marge'),
        ParamSpec('pad_s', 'float', PAD_S, 0.0, 10.0, unit='s',
                  description='Élargissement de chaque plage.', label='Élargissement'),
    ],
    cost={'cpu_bound': True},
    fn=landmark_view_spans_frame,
))
