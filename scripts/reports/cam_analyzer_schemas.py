# Les schémas explicatifs du cam_analyzer (2026-12-21, demande de Fabien : des dessins 2D en perspective,
# avec cotes, lignes et flèches, « homogènes dans leur forme et style », rattachés aux étapes du pipeline,
# aux familles de bascules et aux sorties qu'ils expliquent). Dessinés avec la grammaire commune
# (`schema_drawing.py`) ; les nombres affichés sont CALCULÉS — géométrie du sol plat, ou la brique même de la
# mesure expliquée (`landmark_alignment.along_alignment`) —, jamais écrits à la main.
#
# `SCHEMAS` DÉCLARE chaque schéma une fois, avec ce qu'il explique : des passes (`pass_tracking.PASSES`), des
# familles de bascules (`features.FEATURE_FAMILIES`) et des résultats (« <traitement>.<champ> », lus aux ports
# de sortie de `cam_analyzer.<traitement>` dans le catalogue). Le générateur du rapport les place et dit ce
# qu'ils expliquent depuis ces registres ; `unresolved()` nomme une attache qui n'y est plus.
import math
from dataclasses import dataclass

from schema_drawing import (LEGEND, Axo, arrow, arrowhead, dimension, fit_axo, marker, seg, svg, text)
from shell_page import num

#: Les symboles PROPRES au cam_analyzer, à côté des symboles communs de la grammaire (`LEGEND`).
SYMBOLS = {
    'navette': ('<rect x="0" y="-6" width="22" height="12" rx="2" style="fill:var(--sch-shuttle)"/>', 'navette'),
    'pose': ('<rect x="0" y="-6" width="22" height="12" rx="2" style="fill:none;stroke:var(--sch-err);'
             'stroke-width:1.6;stroke-dasharray:5 4"/>', 'navette où la place sa position calculée'),
    'voiture': ('<rect x="0" y="-5" width="22" height="10" rx="2" style="fill:var(--sch-car)"/>', 'autre véhicule'),
    'route': ('<rect x="0" y="-6" width="22" height="12" style="fill:var(--sch-road)"/>', 'chaussée (IGN)'),
    'ortho': ('<rect x="0" y="-6" width="22" height="12" style="fill:none;stroke:var(--sch-ok);stroke-width:2"/>',
              'passage piéton sur l\'orthophoto (IGN)'),
    'vu': ('<rect x="0" y="-3" width="22" height="6" style="fill:var(--sch-ray)"/>', 'bande vue par la caméra'),
}


def shuttle(ax, x0, y0, *, ghost=None, length=4.8, width=2.1):
    """La navette en perspective : 4,8 × 2,1 × 2,65 m, vitrée ; `ghost` = contour seul (position fausse).
    `length` / `width` : celles d'un calcul qui en retient d'autres (les exports : `vehicle_interactions`)."""
    return ax.box(x0, y0, length, width, 2.65, 'var(--sch-shuttle-top)', 'var(--sch-shuttle-side)',
                  'var(--sch-shuttle)', glass=(1.25, 2.3), ghost=ghost)


# ══ 1 — vue de côté : la distance vient de la hauteur et de l'inclinaison ══════════════════════════════
def schema_pitch():
    h, pitch = 2.4, 17.5
    kx, kz, x0, yg, W, H = 21.0, 63.0, 130.0, 250.0, 1090, 345

    def P(d, z=0.0):
        return (x0 + d * kx, yg - z * kz)

    def cz(z):
        return yg - z * kz

    out = [f'<rect x="0" y="{yg}" width="{W}" height="{H - yg}" style="fill:var(--sch-ground)"/>',
           seg((0, yg), (W, yg), 'var(--sch-ground-edge)', 2)]
    sx0, sy0 = P(-4.8, 2.65)
    sx1, sy1 = P(0, 0.25)
    out.append(f'<rect x="{sx0:.1f}" y="{sy0:.1f}" width="{sx1 - sx0:.1f}" height="{sy1 - sy0:.1f}" rx="9" '
               f'style="fill:var(--sch-shuttle)"/>')
    gx0, gy0 = P(-4.4, 2.3)
    gx1, gy1 = P(-0.4, 1.3)
    out.append(f'<rect x="{gx0:.1f}" y="{gy0:.1f}" width="{gx1 - gx0:.1f}" height="{gy1 - gy0:.1f}" rx="4" '
               f'style="fill:var(--sch-glass)"/>')
    for wx in (-3.9, -0.9):
        cx, cy = P(wx, 0.35)
        out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="8" style="fill:var(--sch-dim)"/>')
    cam = P(0, h)
    out.append(dimension(P(0, 0), cam, f'{num(h)} m', off=(-80, 0)))
    far_axis = P(h / math.tan(math.radians(pitch)), 0)
    shown = math.atan2(far_axis[1] - cam[1], far_axis[0] - cam[0])
    out.append(seg(cam, (cam[0] + 260, cam[1]), 'var(--ink-faint)', 1, '3 4'))
    out.append(seg(cam, far_axis, 'var(--ink-soft)', 1.2, '10 4 2 4'))
    r = 90
    a1 = (cam[0] + r, cam[1])
    a2 = (cam[0] + r * math.cos(shown), cam[1] + r * math.sin(shown))
    out.append(f'<path d="M{a1[0]:.1f} {a1[1]:.1f} A{r} {r} 0 0 1 {a2[0]:.1f} {a2[1]:.1f}" '
               f'style="fill:none;stroke:var(--sch-dim);stroke-width:1.1"/>')
    out.append(arrowhead(a2, (a2[0] + 4, a2[1] - 12), 'var(--sch-dim)', 7))
    out.append(text(cam[0] + r + 8, cam[1] + 30, f'inclinaison {num(pitch)}°', size=12.5, anchor='start', weight=600))
    out.append(text(far_axis[0] - 4, far_axis[1] - 8, 'axe de la caméra', size=11.5, anchor='end',
                    color='var(--ink-soft)'))
    for i, d in enumerate((10.0, 30.0)):
        beta = math.degrees(math.atan2(h, d))
        d_err = h / math.tan(math.radians(beta - 1.0))
        tx, ty = P(d, 0)
        cx0, cy0 = P(d, 1.45)
        cx1, _ = P(d + 4.4, 0)
        out.append(f'<path d="M{cx0:.1f} {cz(0.25):.1f} L{cx0:.1f} {cz(0.8):.1f} '
                   f'L{cx0 + 0.25 * (cx1 - cx0):.1f} {cy0:.1f} L{cx0 + 0.75 * (cx1 - cx0):.1f} {cy0:.1f} '
                   f'L{cx1:.1f} {cz(0.8):.1f} L{cx1:.1f} {cz(0.25):.1f} Z" '
                   f'style="fill:var(--sch-car);stroke:var(--sch-halo);stroke-width:1"/>')
        for wx in (0.8, 3.6):
            wpx, wpy = P(d + wx, 0.3)
            out.append(f'<circle cx="{wpx:.1f}" cy="{wpy:.1f}" r="6" style="fill:var(--sch-dim)"/>')
        ex0, _ = P(d_err, 0)
        ex1, _ = P(d_err + 4.4, 0)
        out.append(f'<path d="M{ex0:.1f} {cz(0.25):.1f} L{ex0:.1f} {cz(0.8):.1f} '
                   f'L{ex0 + 0.25 * (ex1 - ex0):.1f} {cy0:.1f} L{ex0 + 0.75 * (ex1 - ex0):.1f} {cy0:.1f} '
                   f'L{ex1:.1f} {cz(0.8):.1f} L{ex1:.1f} {cz(0.25):.1f}" '
                   f'style="fill:none;stroke:var(--sch-err);stroke-width:1.6;stroke-dasharray:5 4"/>')
        out.append(seg(cam, (tx, ty), 'var(--sch-ok)', 2))
        out.append(seg(cam, P(d_err, 0), 'var(--sch-err)', 2, '7 5'))
        out.append(f'<circle cx="{tx:.1f}" cy="{ty:.1f}" r="4.5" style="fill:var(--sch-ok)"/>')
        ex, ey = P(d_err, 0)
        out.append(f'<circle cx="{ex:.1f}" cy="{ey:.1f}" r="4.5" style="fill:var(--sch-err)"/>')
        out.append(dimension(P(0, 0), P(d, 0), f'{num(d, 0)} m', off=(0, 28 + 26 * i), above=True))
        out.append(dimension(P(d, 0), P(d_err, 0), f'+{num(d_err - d)} m ({num(100 * (d_err / d - 1), 0)} %)',
                             color='var(--sch-err)', off=(0, 28 + 26 * i), ext=True, above=False))
    out.append(text(W - 20, H - 10, 'Distances au sol à l’échelle ; hauteurs exagérées ×3 pour la lisibilité',
                    size=11.5, anchor='end', color='var(--ink-faint)'))
    out.append(text(W - 20, 30, 'Même pixel, inclinaison estimée 1° trop faible', size=12.5, anchor='end',
                    color='var(--sch-err)', weight=600))
    out.append(text(W - 20, 48, '→ le point retombe plus loin sur le sol', size=12, anchor='end',
                    color='var(--sch-err)'))
    return [svg(W, H, ''.join(out), "Vue de côté : la distance vient de la hauteur et de l'inclinaison")]


# ══ 2 — vue en perspective : la ligne de visée coupe la chaussée (métrique #9) ══════════════════════════
def _ray_intervals(o, d, rects, t_max=60.0):
    """Plages de portée [t0, t1] où le rayon o + t·d traverse la chaussée dessinée (rectangles (x0, x1, y0,
    y1)) — par la brique de la métrique #9 elle-même, `placement_metrics.ray_road_intervals`."""
    from shapely.geometry import box
    from shapely.ops import unary_union
    from wama_data.functions.geometry.placement_metrics import ray_road_intervals
    road = unary_union([box(r[0], r[2], r[1], r[3]) for r in rects])
    return ray_road_intervals(o, (o[0] + d[0], o[1] + d[1]), road, max_m=t_max)


def _ray_crossing():
    K = 1.6                       # la scène fait 56 m : son texte grandit d'autant pour rester lisible
    main = (-12, 34, -3.5, 3.5)
    ax, W, H = fit_axo(12.0, [(-12, -6, 0), (34, -6, 0), (34, 50, 0), (-12, 50, 0), (4.8, 0.7, 2.7)])
    scene_h = H
    H += int(3 * 46 * K) + 10
    cross = (14, 21, 3.5, 50)
    out = [ax.rect(-12, 34, -6, 50, 'var(--sch-ground)', 'var(--sch-ground-edge)', 1)]
    for r in (main, cross):
        out.append(ax.rect(r[0], r[1], r[2], r[3], 'var(--sch-road)', 'var(--sch-road-edge)', 1))
    out.append(ax.rect(14, 21, -3.5, 3.5, 'var(--sch-road)'))
    out.append(ax.line((-12, 0, 0), (14, 0, 0), 'var(--sch-marking)', 1.4, '9 9'))
    out.append(ax.line((21, 0, 0), (34, 0, 0), 'var(--sch-marking)', 1.4, '9 9'))
    out.append(ax.line((17.5, 3.5, 0), (17.5, 50, 0), 'var(--sch-marking)', 1.4, '9 9'))
    cam = (2.4, 2.8)
    dn = math.hypot(0.45, 0.89)
    d = (0.45 / dn, 0.89 / dn)
    road0, road1 = [v for v in _ray_intervals(cam, d, [main, cross]) if v[0] > 2.0][0]

    def pt(t):
        return (cam[0] + t * d[0], cam[1] + t * d[1])

    out.append(ax.line((*cam, 0), (*pt(56), 0), 'var(--sch-ray)', 2.4, '9 6'))
    n = (-d[1], d[0])
    a, b = ax.p(*pt(road0)), ax.p(*pt(road1))
    off = (ax.p(n[0] * 6, n[1] * 6)[0] - ax.p(0, 0)[0], ax.p(n[0] * 6, n[1] * 6)[1] - ax.p(0, 0)[1])
    out.append(dimension(a, b, f'chaussée traversée : {num(road0)} → {num(road1)} m', off=off, size=12.5 * K))
    out.append(dimension(ax.p(*cam), a, f'{num(road0)} m', off=off, color='var(--ink-soft)', size=12.5 * K))
    placed = [('A', 33.0), ('B', 22.0), ('C', 46.0)]
    offn = (ax.p(-n[0] * 3.2, -n[1] * 3.2)[0] - ax.p(0, 0)[0], ax.p(-n[0] * 3.2, -n[1] * 3.2)[1] - ax.p(0, 0)[1])
    for _letter, t in placed:
        if t < road0:
            out.append(dimension(ax.p(*pt(t)), a, f'{num(road0 - t)} m', color='var(--sch-err)', off=offn,
                                 above=False, size=12.5 * K))
        elif t > road1:
            out.append(dimension(b, ax.p(*pt(t)), f'{num(t - road1)} m', color='var(--sch-err)', off=offn,
                                 above=False, size=12.5 * K))
    out.append(shuttle(ax, 0.0, 0.7))
    out.append(ax.camera(cam[0], cam[1], 2.4, 'caméra droite', dx=-6, dy=-16, size=12 * K))
    for letter, t in placed:
        out.append(marker(ax.p(*pt(t)), letter, 'var(--sch-ok)' if road0 <= t <= road1 else 'var(--sch-err)', K))
    lines = [('A', f'placé à {num(placed[0][1], 0)} m', 'sur la chaussée : plausible', 'var(--sch-ok)'),
             ('B', f'placé à {num(placed[1][1], 0)} m',
              f'TROP PRÈS : la chaussée commence {num(road0 - placed[1][1])} m plus loin', 'var(--sch-err)'),
             ('C', f'placé à {num(placed[2][1], 0)} m',
              f"TROP LOIN : la chaussée s'arrête {num(placed[2][1] - road1)} m avant", 'var(--sch-err)')]
    bx, by = 40, scene_h + 20 * K
    for i, (letter, a1, a2, col) in enumerate(lines):
        y = by + i * 46 * K
        out.append(marker((bx, y), letter, col, K))
        out.append(text(bx + 22 * K, y - 3 * K, a1, size=12.5 * K, anchor='start', weight=600))
        out.append(text(bx + 22 * K, y + 14 * K, a2, size=12 * K, anchor='start', color=col))
    return svg(W, H, ''.join(out), 'La ligne de visée coupe la chaussée')


def _ray_along():
    ax, W, H = fit_axo(12.0, [(-50, -7, 0), (10, -7, 0), (10, 7, 0), (-50, 7, 0), (4.8, 0.7, 2.7)], top=10)
    H += 50
    out = [ax.rect(-50, 10, -7, 7, 'var(--sch-ground)', 'var(--sch-ground-edge)', 1),
           ax.rect(-50, 10, -3.5, 3.5, 'var(--sch-road)', 'var(--sch-road-edge)', 1),
           ax.line((-50, 0, 0), (10, 0, 0), 'var(--sch-marking)', 1.4, '9 9'),
           ax.line((0.0, 1.75, 0), (-48, 1.75, 0), 'var(--sch-ray)', 2.4, '9 6'),
           shuttle(ax, 0.0, 0.7), ax.camera(0.0, 1.75, 2.4, 'caméra avant', dx=24, dy=-14)]
    for t in (10, 25, 40):
        out.append(marker(ax.p(-t, 1.75), '?', 'var(--ink-faint)'))
        out.append(text(*ax.p(-t, 1.75 - 3.4), f'{t} m', size=12, weight=600))
    out.append(text(W / 2, H - 30, 'La ligne de visée reste SUR la chaussée sur toute sa longueur :',
                    size=12.5, weight=600))
    out.append(text(W / 2, H - 12, "n'importe quelle distance paraît « sur la chaussée » → la mesure ne juge rien ici.",
                    size=12.5, color='var(--ink-soft)'))
    return svg(W, H, ''.join(out), 'La ligne de visée longe la chaussée')


def schema_ray_road():
    return [_ray_crossing(), _ray_along()]


# ══ 3 — un repère sûr dit où est vraiment la navette ════════════════════════════════════════════════════
#: La scène du schéma, en mètres (x le long de la route ; la navette roule vers −x, sa caméra gauche regarde
#: vers −y) : le passage sur l'orthophoto, ses bandes peintes, la caméra, et l'erreur de position dessinée.
BAND = (10.0, 14.4)          # le passage le long de la route, sur l'orthophoto
STRIPES = (10.2, 14.2)       # une bande peinte (vue entière par la caméra)
STRIPE_ROWS = [(-3.3 + k, -2.8 + k) for k in range(7)]
CAMERA = (12.0, 0.7)
POSE_ERROR = 1.5             # d'illustration : la navette dessinée 1,5 m en arrière


def landmark_alignment_of_the_scene():
    """Ce que la brique de la mesure rend sur la scène dessinée : les bandes PLACÉES sous la position fausse
    (repère véhicule : latéral, avant), glissées contre le passage de l'orthophoto."""
    from wama_data.functions.geometry.landmark_alignment import along_alignment
    xg = CAMERA[0] + POSE_ERROR

    def vehicle(x, y):
        return (y - CAMERA[1], -(x - xg))

    seen = [[vehicle(STRIPES[0] + POSE_ERROR, y0), vehicle(STRIPES[1] + POSE_ERROR, y0),
             vehicle(STRIPES[1] + POSE_ERROR, y1), vehicle(STRIPES[0] + POSE_ERROR, y1)] for y0, y1 in STRIPE_ROWS]
    ref = [[vehicle(BAND[0], -3.5), vehicle(BAND[1], -3.5), vehicle(BAND[1], 3.5), vehicle(BAND[0], 3.5)]]
    return along_alignment(seen, ref)


def _landmark_abeam():
    from wama_data.functions.geometry.landmark_alignment import ABEAM_M
    a = landmark_alignment_of_the_scene()
    e = POSE_ERROR
    ax, W, H = fit_axo(30.0, [(1, -9, 0), (24, -9, 0), (24, 6, 0), (1, 6, 0), (16.4, 0.7, 2.7)], top=70, pad=30,
                       right=60)
    out = [ax.rect(1, 24, -9, 6, 'var(--sch-ground)', 'var(--sch-ground-edge)', 1),
           ax.rect(1, 24, -3.5, 3.5, 'var(--sch-road)', 'var(--sch-road-edge)', 1),
           ax.line((1, 0, 0), (BAND[0], 0, 0), 'var(--sch-marking)', 1.4, '9 9'),
           ax.line((BAND[1] + e + 0.4, 0, 0), (24, 0, 0), 'var(--sch-marking)', 1.4, '9 9'),
           ax.rect(BAND[0], BAND[1], -3.5, 3.5, 'none', 'var(--sch-ok)', 2.4)]
    for y0, y1 in STRIPE_ROWS:
        out.append(ax.rect(STRIPES[0] + e, STRIPES[1] + e, y0, y1, 'var(--sch-ray)', opacity=0.85))
    xg = CAMERA[0] + e
    for x in (STRIPES[0] + e, STRIPES[1] + e):
        out.append(ax.line((xg, CAMERA[1], 0), (x, -3.3, 0), 'var(--sch-ray)', 1.2, '6 4'))
    # le glissement que rend la brique : des bandes placées au passage de la carte
    mid_seen, mid_band = (STRIPES[0] + STRIPES[1]) / 2 + e, (BAND[0] + BAND[1]) / 2
    def below(depth):
        """Le décalage écran d'une cote tirée de `depth` m vers le bas-côté proche."""
        return (ax.p(0, -depth)[0] - ax.p(0, 0)[0], ax.p(0, -depth)[1] - ax.p(0, 0)[1])

    out.append(arrow(ax.p(mid_seen, -4.1), ax.p(mid_seen - a['shift_m'], -4.1), 'var(--sch-err)', 2.2))
    # au niveau du repère : le milieu des bandes à moins de ABEAM_M de la caméra, le long de la route
    out.append(dimension(ax.p(CAMERA[0] - ABEAM_M, -3.5), ax.p(CAMERA[0] + ABEAM_M, -3.5),
                         f'au niveau du repère : ± {num(ABEAM_M, 0)} m de la caméra', color='var(--ink-soft)',
                         off=below(1.9)))
    out.append(dimension(ax.p(mid_band, -3.5), ax.p(mid_seen, -3.5),
                         f"glissement mesuré : {num(a['shift_m'])} m (plateau {num(a['plateau_m'])} m)",
                         color='var(--sch-err)', off=below(4.0), above=False))
    # la vraie navette, puis celle de la position calculée (tirets, par-dessus)
    out.append(shuttle(ax, CAMERA[0] - 2.4, 0.7))
    out.append(shuttle(ax, CAMERA[0] - 2.4 + e, 0.7, ghost='var(--sch-err)'))
    out.append(ax.camera(*CAMERA, 2.3, 'caméra gauche', dx=-14, dy=-14))
    gx, gy = ax.p(CAMERA[0] + 2.4 + e, 0.7, 2.9)
    out.append(text(gx + 8, gy - 2, f'position calculée : {num(e)} m en arrière', size=12,
                    color='var(--sch-err)', anchor='start'))
    sx, sy = ax.p(4, 1.75)
    out.append(text(sx, sy + 4, '← sens de marche', size=12, color='var(--ink-soft)'))
    out.append(text(W / 2, 24, 'Les bandes vues, placées sous la position calculée de la navette, tombent à côté '
                               'du passage de la carte', size=14, weight=600))
    out.append(text(W / 2, 44, '→ le glissement qui les y ramène EST l’erreur de la navette le long de la route',
                    size=13.5, color='var(--ink-soft)'))
    out.append(text(W / 2, 63, 'au niveau du repère, les erreurs de la caméra n’y ajoutent presque rien',
                    size=13.5, color='var(--ink-soft)'))
    return svg(W, H, ''.join(out), 'Un repère sûr dit où est vraiment la navette')


def _offset_or_scale():
    """Vue de dessus : un repère devant (m > 0), un derrière (m < 0). Glissement = e + c·m."""
    W, H = 1080, 380
    out = []
    # (devant, derrière) : de combien chaque repère est PLACÉ en arrière de sa place sur la carte (sens de
    # marche vers la droite). Navette dessinée en arrière : tout ce qu'elle voit l'est aussi ; caméras qui
    # placent trop loin : le repère devant part en avant, celui de derrière en arrière.
    rows = [('La NAVETTE est décalée (e)', (+1, +1),
             'les deux repères glissent du MÊME côté, de la même longueur : c’est e, lu au niveau du repère'),
            ('Les caméras placent TROP LOIN (pente c)', (-1, +1),
             'ils glissent en sens OPPOSÉS, d’autant plus qu’ils sont loin : c’est la pente c')]
    for r, (title, signs, concl) in enumerate(rows):
        y = 90 + r * 160
        out.append(text(40, y - 58, title, size=13, weight=700, anchor='start'))
        out.append(f'<rect x="40" y="{y - 22}" width="{W - 80}" height="44" style="fill:var(--sch-road)"/>')
        out.append(seg((40, y), (W - 40, y), 'var(--sch-marking)', 1.4, '9 9'))
        cx = W / 2
        out.append(f'<rect x="{cx - 50}" y="{y - 18}" width="100" height="16" rx="3" style="fill:var(--sch-shuttle)"/>')
        for side, xr in ((+1, cx + 260), (-1, cx - 260)):
            out.append(f'<rect x="{xr - 30}" y="{y - 22}" width="60" height="44" '
                       f'style="fill:none;stroke:var(--sch-ok);stroke-width:2.4"/>')
            shift = 70 * (signs[0] if side > 0 else signs[1])
            xp = xr - shift
            for k in range(5):
                out.append(f'<rect x="{xp - 26 + k * 12}" y="{y - 20}" width="6" height="40" '
                           f'style="fill:var(--sch-ray);opacity:.85"/>')
            out.append(arrow((xp, y + 34), (xr, y + 34), 'var(--sch-err)'))
        out.append(text(cx + 60, y - 26, 'sens de marche →', size=11.5, anchor='start', color='var(--ink-soft)'))
        out.append(text(cx + 260, y - 30, 'repère devant (caméra avant)', size=11.5, color='var(--ink-soft)'))
        out.append(text(cx - 260, y - 30, 'repère derrière (caméra arrière)', size=11.5, color='var(--ink-soft)'))
        out.append(text(W / 2, y + 60, concl, size=12.5, color='var(--sch-err)', weight=600))
    out.append(text(W / 2, H - 14, 'Attention : une position de navette qui DÉRIVE pendant le passage donne aussi '
                                   'une pente — la même pour toutes les caméras.', size=12, color='var(--ink-soft)'))
    return svg(W, H, ''.join(out), 'Décalage de la navette ou distance des caméras')


def schema_landmark():
    return [_landmark_abeam(), _offset_or_scale()]


# ══ Rapport des EXPORTS — ce que disent les colonnes, joué par le calcul même ═══════════════════════════
# Les scènes sont des trajectoires d'illustration (12 images/s) ; ce que les schémas affichent — t0, t1, t2,
# distances, écart au point d'entrée, PET, TTC, dépassement — est RENDU par les fonctions qui remplissent
# les exports (`vehicle_interactions.insertion_rows`, `overtaking_rows`, `observed_ttc`), jamais écrit ici.
# Repère des scènes : (e, n) au sol, la navette roule vers le nord (n) ; à l'écran, x = n (vers la droite),
# y = −e (la droite de la navette vient vers le lecteur).
STEP_S = 1 / 12


def _scene(e, n):
    return (n, -e)


def _footprint(ax, e, n, heading, length, width, fill, *, stroke='none', dash=None, opacity=1.0, width_px=1.2):
    """L'empreinte au sol d'un véhicule de centre (e, n) et de cap `heading` (°, 0 = nord)."""
    h = math.radians(heading)
    ue, un = math.sin(h), math.cos(h)
    corners = [(e + a * ue * length / 2 + b * un * width / 2, n + a * un * length / 2 - b * ue * width / 2)
               for a, b in ((1, 1), (1, -1), (-1, -1), (-1, 1))]
    return ax.poly([_scene(*c) for c in corners], fill, stroke, width_px, dash, opacity)


def _path_track(points, speeds, t_start):
    """Une trajectoire le long d'une polyligne (e, n) : vitesse `speeds(t)` (m/s) à partir de `t_start`, arrêt
    avant. Rend [(t, e, n, ve, vn, cap)] à 12 images/s sur 0 → 14 s."""
    pts = [tuple(map(float, p)) for p in points]
    cum = [0.0]
    for a, b in zip(pts, pts[1:]):
        cum.append(cum[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    out, s = [], 0.0
    for k in range(int(14 / STEP_S) + 1):
        t = k * STEP_S
        v = speeds(t) if t >= t_start else 0.0
        s = min(s + v * STEP_S, cum[-1])
        i = max(j for j in range(len(cum) - 1) if cum[j] <= s) if s < cum[-1] else len(cum) - 2
        a, b = pts[i], pts[i + 1]
        f = (s - cum[i]) / max(cum[i + 1] - cum[i], 1e-9)
        ue, un = (b[0] - a[0]) / max(cum[i + 1] - cum[i], 1e-9), (b[1] - a[1]) / max(cum[i + 1] - cum[i], 1e-9)
        out.append((t, a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]), v * ue, v * un,
                    math.degrees(math.atan2(ue, un)) % 360.0))
    return out


#: Carrefour d'illustration : la navette (arrière) part de n = −2 à 3 m/s ; une voiture attend dans la rue de
#: droite, démarre, tourne et s'insère devant elle.
INSERTION_CAR_WAIT_S = 2.5
INSERTION_CROSS_N = 30.0


def insertion_of_the_scene():
    """(ligne de l'export, trajectoire de la navette, trajectoire de la voiture) — la ligne est celle que
    `insertion_rows` rend sur la scène."""
    from wama_data.functions.driving import vehicle_interactions as vi
    shuttle_rows = [(k * STEP_S, 0.0, -2.0 + 3.0 * k * STEP_S, 0.0) for k in range(int(14 / STEP_S) + 1)]
    path = vi.PathFrame([(0.0, n) for n in range(-30, 121, 5)])
    shuttle = vi.ShuttleTrack(shuttle_rows, path=path)
    # tout droit vers l'ouest depuis la rue de droite : elle entre dans la voie de la navette EN TRAVERS (t1),
    # puis un quart de cercle de 2,5 m de rayon la remet dans l'axe de la voie (t2), et elle file vers le nord
    arc = [(1.2 + 2.5 * math.cos(math.radians(a)), INSERTION_CROSS_N + 2.5 + 2.5 * math.sin(math.radians(a)))
           for a in range(270, 179, -10)]
    route = [(8.0, INSERTION_CROSS_N)] + arc + [(arc[-1][0], 80.0)]
    car =_path_track(route, lambda t: min(1.8 * (t - INSERTION_CAR_WAIT_S), 6.0), INSERTION_CAR_WAIT_S)
    obs = [(t, e, n, ve, vn, 'car', None, None) for t, e, n, ve, vn, _h in car]
    window = {'name': 'carrefour', 'idx': 0, 't_enter': 0.0, 't_exit': 14.0,
              'center': (4.0, INSERTION_CROSS_N), 'radius_m': 30.0}
    rows = vi.insertion_rows(window, shuttle, {7: obs})
    return (rows[0] if rows else None), shuttle, car


def _at(track, t):
    """L'état d'une trajectoire de scène à l'instant le plus proche de `t`."""
    return min(track, key=lambda r: abs(r[0] - t))


def _road(ax, x0, x1, lane_w, *, side_street=None, far=12.0, opposite_near=False):
    """Sol, voie de la navette (centrée sur son chemin), voie opposée à sa gauche, rue de droite éventuelle
    (x0, x1 le long de la route). `opposite_near` : la vue prise depuis la GAUCHE de la navette, la voie
    opposée au premier plan (ce qui s'y passe n'est pas caché par la navette)."""
    k = -1.0 if opposite_near else 1.0
    out = [ax.rect(x0, x1, -far * k, (1.5 * lane_w + 2.5) * k, 'var(--sch-ground)', 'var(--sch-ground-edge)', 1),
           ax.rect(x0, x1, -lane_w / 2 * k, 1.5 * lane_w * k, 'var(--sch-road)', 'var(--sch-road-edge)', 1)]
    if side_street:
        out.append(ax.rect(side_street[0], side_street[1], -far * k, -lane_w / 2 * k, 'var(--sch-road)',
                           'var(--sch-road-edge)', 1))
        out.append(ax.rect(side_street[0], side_street[1], (-lane_w / 2 - 0.2) * k, (-lane_w / 2 + 0.2) * k,
                           'var(--sch-road)'))
    out.append(ax.line((x0, lane_w / 2 * k, 0), (x1, lane_w / 2 * k, 0), 'var(--sch-marking)', 1.4, '9 9'))
    out.append(ax.line((x0, 0, 0), (x1, 0, 0), 'var(--ink-faint)', 1.0, '2 5'))
    return out


def _insertion_drawing():
    from wama_data.functions.driving import vehicle_interactions as vi
    row, sh, car = insertion_of_the_scene()
    lane_w, L, W = vi.LANE_WIDTH_M, vi.VEHICLE_LENGTH_M, vi.VEHICLE_WIDTH_M
    ax, Wd, H = fit_axo(17.0, [(-4, -12, 0), (46, -12, 0), (46, 8, 0), (-4, 8, 0), (20, 0, 2.7)], top=10, right=10)
    scene_h = H
    H += 4 * 24 + 30
    out = _road(ax, -4, 46, lane_w, side_street=(INSERTION_CROSS_N - 4, INSERTION_CROSS_N + 4))
    out.append(text(*ax.p(-2.5, -0.3 * lane_w), 'voie de la navette', size=12, anchor='start', color='var(--ink-soft)'))
    out.append(text(*ax.p(-2.5, 1.1 * lane_w), 'voie opposée', size=12, anchor='start', color='var(--ink-soft)'))
    out.append(text(*ax.p(INSERTION_CROSS_N + 5, -9), 'hors chaussée : la voiture attend', size=12, anchor='start',
                    color='var(--ink-soft)'))
    moments = [('0', 't0', row['t0_s']), ('1', 't1', row['t1_s']), ('2', 't2', row['t2_s'])]
    # la navette aux trois instants : empreinte en tirets à t0 et t2, en volume à t1
    for letter, _name, t in moments:
        e, n = sh.center(t)
        if letter != '0':
            continue                          # la navette en volume à t1 ; à t0, son empreinte
        out.append(_footprint(ax, e, n, 0.0, sh.length, sh.width, 'none', stroke='var(--sch-shuttle)',
                              dash='5 4', width_px=1.6))
    # le point d'entrée dans la voie, et l'écart le long du chemin à t1 (> 0 : devant la navette)
    ce1, cn1 = sh.center(row['t1_s'])
    entry = cn1 + row['gap_to_shuttle_at_t1_m']
    for letter, _name, t in moments:
        _t, e, n, _ve, _vn, h = _at(car, t)
        out.append(_footprint(ax, e, n, h, L, W, 'var(--sch-car)', stroke='var(--sch-halo)',
                              opacity=1.0 if letter == '1' else 0.55))
    for letter, _name, t in moments:
        _t, e, n, _ve, _vn, _h = _at(car, t)
        se, sn = sh.center(t)
        a, b = ax.p(*_scene(se, sn)), ax.p(*_scene(e, n))
        out.append(seg(a, b, 'var(--sch-dim)', 1.1, '4 3'))
    out.append(dimension(ax.p(*_scene(0.0, cn1)), ax.p(*_scene(0.0, entry)),
                         f"écart au point d'entrée à t1 : +{num(row['gap_to_shuttle_at_t1_m'])} m",
                         color='var(--sch-ok)', off=(ax.p(0, 2.6 * lane_w)[0] - ax.p(0, 0)[0],
                                                     ax.p(0, 2.6 * lane_w)[1] - ax.p(0, 0)[1])))
    out.append(shuttle(ax, cn1 - sh.half, -sh.width / 2, length=sh.length, width=sh.width))
    out.append(marker(ax.p(entry, 0.0), 'E', 'var(--sch-ok)'))
    for letter, _name, t in moments:
        _t, e, n, _ve, _vn, _h = _at(car, t)
        px, py = ax.p(*_scene(e, n))
        out.append(marker((px, py), letter, 'var(--sch-err)' if letter == '1' else 'var(--sch-dim)'))
        if letter != '2':                     # à t2 elle n'a avancé que de quelques décimètres
            se, sn = sh.center(t)
            out.append(marker(ax.p(*_scene(se, sn)), letter, 'var(--sch-dim)', 0.8))
    lines = [
        ('0', f"t0 = {num(row['t0_s'])} s : la voiture démarre après {num(row['waited_s'])} s d'arrêt — "
              f"d0 = {num(row['d0_m'])} m du centre de la navette"),
        ('1', f"t1 = {num(row['t1_s'])} s : elle entre dans la voie de la navette, au point E — d1 = "
              f"{num(row['d1_m'])} m ; E est DEVANT la navette : « avant la navette » = oui"),
        ('2', f"t2 = {num(row['t2_s'])} s : elle roule dans l'axe de la voie (« {row['t2_kind']} ») — "
              f"d2 = {num(row['d2_m'])} m"),
        ('E', f"la navette passe en E à {num(row['shuttle_at_entry_point_s'])} s : marge "
              f"{num(row['shuttle_time_margin_s'])} s après t1 ; PET {num(row['pet_s'])} s (la voiture a libéré "
              f"le point la première)"),
    ]
    for i, (letter, line) in enumerate(lines):
        y = scene_h + 14 + i * 24
        out.append(marker((34, y), letter, 'var(--sch-ok)' if letter == 'E' else
                          ('var(--sch-err)' if letter == '1' else 'var(--sch-dim)')))
        out.append(text(52, y + 4.5, line, size=12.5, anchor='start'))
    return svg(Wd, H, ''.join(out), 'Une insertion : t0, t1, t2, distances et point d’entrée')


def ttc_of_the_scene():
    """(TTC, navette, voiture) : deux états (e, n, ve, vn, longueur, largeur) et le TTC qu'`observed_ttc` rend."""
    from wama_data.functions.driving import vehicle_interactions as vi
    first = (0.0, 0.0, 0.0, 4.0, vi.SHUTTLE_LENGTH_M, vi.SHUTTLE_WIDTH_M)
    second = (9.0, 14.0, -3.0, 0.0, vi.VEHICLE_LENGTH_M, vi.VEHICLE_WIDTH_M)
    return vi.observed_ttc(0.0, first, second), first, second


def _ttc_drawing():
    ttc, first, second = ttc_of_the_scene()
    ax, Wd, H = fit_axo(17.0, [(-4, -11, 0), (30, -11, 0), (30, 6, 0), (-4, 6, 0), (8, 0, 2.7)], top=10)
    H += 40
    out = _road(ax, -4, 30, 3.5, side_street=(11, 17), far=11)
    for (e, n, ve, vn, length, width), fill in ((first, 'var(--sch-shuttle)'), (second, 'var(--sch-car)')):
        heading = math.degrees(math.atan2(ve, vn))
        out.append(_footprint(ax, e, n, heading, length, width, fill, stroke='var(--sch-halo)'))
        e1, n1 = e + ve * ttc, n + vn * ttc
        out.append(arrow(ax.p(*_scene(e, n)), ax.p(*_scene(e1, n1)), 'var(--sch-dim)', 1.6))
        out.append(_footprint(ax, e1, n1, heading, length, width, 'none', stroke='var(--sch-err)', dash='5 4',
                              width_px=1.8))
    out.append(text(Wd / 2, H - 22, f"Chacun prolongé tout droit à sa vitesse : contact dans {num(ttc)} s "
                                    f"(TTC de cet instant)", size=12.5, weight=600))
    out.append(text(Wd / 2, H - 5, 'la colonne garde le plus petit TTC du passage (médiane glissante)', size=12,
                    color='var(--ink-soft)'))
    return svg(Wd, H, ''.join(out), 'Le TTC observé')


def schema_insertion():
    return [_insertion_drawing(), _ttc_drawing()]


def overtake_of_the_scene():
    """(ligne de l'export, navette, trajectoire de la voiture) : une voiture double la navette par la voie
    opposée et se rabat devant elle — la ligne est celle que `overtaking_rows` rend."""
    from wama_data.functions.driving import vehicle_interactions as vi
    shuttle_rows = [(k * STEP_S, 0.0, -2.0 + 3.0 * k * STEP_S, 0.0) for k in range(int(14 / STEP_S) + 1)]
    sh = vi.ShuttleTrack(shuttle_rows)
    car = _path_track([(-vi.LANE_WIDTH_M, -20.0), (-vi.LANE_WIDTH_M, 27.0), (0.0, 39.0), (0.0, 200.0)],
                      lambda t: 8.0, 0.0)
    obs = [(t, e, n, ve, vn, 'car', None, None) for t, e, n, ve, vn, _h in car]
    rows = vi.overtaking_rows(sh, {9: obs})
    return (rows[0] if rows else None), sh, car


def _overtake_drawing():
    from wama_data.functions.driving import vehicle_interactions as vi
    row, sh, car = overtake_of_the_scene()
    L, W = vi.VEHICLE_LENGTH_M, vi.VEHICLE_WIDTH_M
    ax, Wd, H = fit_axo(17.0, [(-14, -8, 0), (26, -8, 0), (26, 4, 0), (-14, 4, 0), (0, 0, 2.7)], top=10)
    scene_h = H
    H += 4 * 24 + 26
    # vue depuis la gauche de la navette : la voie opposée, où elle est doublée, au premier plan
    out = _road(ax, -14, 26, vi.LANE_WIDTH_M, far=4, opposite_near=True)
    moments = [('D', row['t_start_s']), ('H', row['t_alongside_s']), ('F', row['t_end_s'])]
    if row['cut_in']:
        moments.append(('R', row['cut_in_t_s']))
    # dans le repère de la NAVETTE (celui du calcul, `ShuttleTrack.relative`) : elle reste en place ;
    # à l'écran, y = l'écart latéral (sa gauche, négative, vient vers le lecteur)
    rel = []
    for letter, t in moments:
        _t, e, n, ve, vn, h = _at(car, t)
        lon, lat, _u = sh.relative(t, e, n)
        rel.append((letter, lon, lat, (sh.position_at(t)[2] - h) % 360.0))
    out.append(shuttle(ax, -sh.half, -sh.width / 2, length=sh.length, width=sh.width))
    for letter, lon, lat, h in rel:
        out.append(_footprint(ax, -lat, lon, h, L, W, 'var(--sch-car)', stroke='var(--sch-halo)',
                              opacity=1.0 if letter == 'H' else 0.55))
    _l, lon_h, lat_h, _hh = rel[1]
    edge = lat_h + W / 2 if lat_h < 0 else lat_h - W / 2           # le bord de la voiture côté navette
    side = -sh.width / 2 if lat_h < 0 else sh.width / 2
    out.append(dimension(ax.p(lon_h - L / 2 - 0.8, edge), ax.p(lon_h - L / 2 - 0.8, side),
                         f"écart {num(row['lateral_gap_min_m'])} m", color='var(--sch-err)', size=12))
    for letter, lon, lat, _h in rel:
        out.append(marker(ax.p(lon, lat), letter, 'var(--sch-err)' if letter == 'H' else 'var(--sch-dim)'))
    side_fr = {'left': 'gauche', 'right': 'droite'}.get(row['side'], row['side'])
    lines = [('D', f"début {num(row['t_start_s'])} s : encore entièrement derrière la navette"),
             ('H', f"à hauteur {num(row['t_alongside_s'])} s, côté « {row['side']} » ({side_fr}), au plus près "
                   f"{num(row['lateral_gap_min_m'])} m caisse à caisse ; vitesse relative "
                   f"{num(row['relative_speed_kmh'], 1)} km/h"),
             ('F', f"fin {num(row['t_end_s'])} s : entièrement devant — durée {num(row['duration_s'])} s")]
    if row['cut_in']:
        lines.append(('R', f"rabattement {num(row['cut_in_t_s'])} s dans la voie de la navette, à "
                           f"{num(row['cut_in_gap_m'])} m de son avant"))
    for i, (letter, line) in enumerate(lines):
        y = scene_h + 14 + i * 24
        out.append(marker((34, y), letter, 'var(--sch-err)' if letter == 'H' else 'var(--sch-dim)'))
        out.append(text(52, y + 4.5, line, size=12.5, anchor='start'))
    return svg(Wd, H, ''.join(out), 'Un dépassement, dans le repère de la navette')


def schema_overtake():
    return [_overtake_drawing()]


# ══ La déclaration ══════════════════════════════════════════════════════════════════════════════════════
@dataclass(frozen=True)
class Schema:
    key: str
    title: str
    caption: str
    draw: object                   # () -> [svg, …]
    legend: tuple                  # clés de `LEGEND` (communs) ou de `SYMBOLS` (propres)
    passes: tuple = ()             # clés de `PASSES`
    families: tuple = ()           # clés de `FEATURE_FAMILIES`
    results: tuple = ()            # « <traitement>.<champ> » des ports de sortie de `cam_analyzer.<traitement>`
    report: str = 'pipeline'       # le rapport qui le montre : 'pipeline' ou 'exports'

    def legend_entries(self):
        """La légende, [(dessin, libellé)] dans l'ordre déclaré."""
        return [{**LEGEND, **SYMBOLS}[k] for k in self.legend]


SCHEMAS = (
    Schema('distance-from-pitch', 'La caméra mesure une distance au sol',
           "Vue de côté, à l'échelle. La caméra connaît sa hauteur et son inclinaison ; un objet vu à tel pixel "
           "est là où ce pixel touche le sol. Une erreur d'1° sur l'inclinaison déplace peu un objet proche, "
           "beaucoup un objet lointain.",
           schema_pitch, ('navette', 'camera', 'voiture', 'ok', 'err', 'cote'),
           passes=('global_tracking',), families=('camera_geometry', 'object_placement')),
    Schema('ray-road', 'La ligne de visée contre la chaussée',
           "Vue en perspective. La direction d'un véhicule vue par la caméra est fiable ; sa distance l'est "
           "moins. Un véhicule qui roule est sur la chaussée : là où la ligne de visée la traverse, on sait si "
           "la distance placée est plausible, trop courte ou trop longue. En bas : le cas où la mesure ne juge "
           "rien.",
           schema_ray_road, ('navette', 'camera', 'visee', 'route', 'ok', 'err', 'cote'),
           passes=('global_tracking',), families=('object_placement',),
           results=('off_road.ray_by_camera', 'off_road.ray_by_source')),
    Schema('landmark-abeam', 'Un repère sûr dit où est vraiment la navette',
           "En haut : quand la navette passe au niveau d'un passage piéton, les bandes vues par la caméra, "
           "placées sous la position calculée de la navette, sont glissées le long de la route jusqu'à tomber "
           "dans le passage de l'orthophoto ; le glissement est l'erreur de la navette, et son plateau (les "
           "glissements presque aussi bons) l'incertitude de l'image — calculés par la brique de la mesure sur "
           "la scène dessinée. En bas : loin du repère, une caméra qui se trompe de distance ajoute une pente ; "
           "décalage et pente se séparent, on ne corrige donc pas l'un avec l'autre.",
           schema_landmark, ('navette', 'pose', 'camera', 'visee', 'route', 'ortho', 'vu', 'err', 'cote'),
           passes=('marking_control',), families=('shuttle_pose',), results=('marking_control.pose_along',)),
    Schema('insertion', 'Une insertion, colonne par colonne',
           "Vue en perspective d'un carrefour d'illustration. Une voiture attend dans la rue de droite, démarre "
           "(t0), entre dans la voie de la navette au point E (t1) et roule dans l'axe de la voie (t2) ; les "
           "pointillés sont les distances au centre de la navette à ces instants. En bas : le TTC, deux "
           "rectangles prolongés tout droit jusqu'à se toucher. Tous les nombres sont ceux que le calcul des "
           "exports rend sur cette scène.",
           schema_insertion, ('navette', 'voiture', 'route', 'ok', 'err', 'cote'),
           passes=('vehicle_tables',),
           results=('vehicle_tables.t0_s', 'vehicle_tables.t1_s', 'vehicle_tables.t2_s', 'vehicle_tables.d1_m',
                    'vehicle_tables.gap_to_shuttle_at_t1_m', 'vehicle_tables.pet_s', 'vehicle_tables.ttc_min_s'),
           report='exports'),
    Schema('overtake', 'Un dépassement, colonne par colonne',
           "Dans le repère de la navette, qui reste en place : la voiture qui la double par la voie opposée, "
           "du début (entièrement derrière) à la fin (entièrement devant), puis son rabattement dans la voie de "
           "la navette. Nombres rendus par le calcul des exports sur cette scène.",
           schema_overtake, ('navette', 'voiture', 'route', 'err', 'cote'),
           passes=('vehicle_tables',),
           results=('vehicle_tables.side', 'vehicle_tables.t_alongside_s', 'vehicle_tables.lateral_gap_min_m',
                    'vehicle_tables.cut_in'),
           report='exports'),
)


#: Le chemin de chaque rapport (slugs de `wama.common.reports.REPORTS`) : un lien vers un schéma d'un AUTRE
#: rapport y mène.
REPORT_SLUGS = {'pipeline': 'cam-analyzer', 'exports': 'cam-analyzer-exports'}


def schemas_of(report):
    """Les schémas qu'un rapport montre, dans l'ordre de déclaration."""
    return [s for s in SCHEMAS if s.report == report]


def schema_href(schema, here):
    """Le lien vers un schéma depuis le rapport `here` : l'ancre seule sur sa page, sinon l'autre rapport."""
    anchor = f'#schema-{schema.key}'
    return anchor if schema.report == here else f'/reports/{REPORT_SLUGS[schema.report]}/{anchor}'


def explains(schema):
    """« Explique : passe …, bascules …, résultat … » — lu aux registres (passes, familles, ports de sortie)."""
    from html import escape
    from wama_lab.cam_analyzer.utils.features import FEATURE_FAMILIES
    from wama_lab.cam_analyzer.utils.pass_tracking import PASSES
    passes, families = {p.key: p for p in PASSES}, {f.key: f for f in FEATURE_FAMILIES}
    parts = [f'passe « {escape(passes[k].label)} »' for k in schema.passes if k in passes]
    parts += [f'bascules « {escape(families[k].label)} »' for k in schema.families if k in families]
    by_spec = {}
    for result in schema.results:
        spec, _port = result_port(result)
        if spec:
            by_spec.setdefault(spec.name, []).append(result)
    parts += [f'résultat « {escape(name)} » (' + ', '.join(f'<code>{escape(r)}</code>' for r in results) + ')'
              for name, results in by_spec.items()]
    return 'Explique : ' + ' · '.join(parts) if parts else ''


def result_port(result):
    """Le traitement et le port de sortie qui produisent « <traitement>.<champ> », ou (None, None)."""
    from wama.common.catalog import function_catalog as fc
    name, _, field = result.partition('.')
    spec = fc.get(f'cam_analyzer.{name}')
    for port in (spec.outputs if spec else []):
        if field in (port.produced_fields or []):
            return spec, port
    return None, None


def unresolved():
    """Les attaches qui ne désignent plus rien dans les registres — [] quand tout se résout."""
    from wama.common.catalog import function_catalog as fc
    from wama_lab.cam_analyzer.utils.features import FEATURE_FAMILIES
    from wama_lab.cam_analyzer.utils.pass_tracking import PASSES
    fc.load_all()
    passes, families = {p.key for p in PASSES}, {f.key for f in FEATURE_FAMILIES}
    out = []
    for s in SCHEMAS:
        out += [f'{s.key}: passe {k}' for k in s.passes if k not in passes]
        out += [f'{s.key}: famille {k}' for k in s.families if k not in families]
        out += [f'{s.key}: résultat {k}' for k in s.results if result_port(k)[0] is None]
        out += [f'{s.key}: symbole {k}' for k in s.legend if k not in LEGEND and k not in SYMBOLS]
    return out
