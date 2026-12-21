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


def shuttle(ax, x0, y0, *, ghost=None):
    """La navette en perspective : 4,8 × 2,1 × 2,65 m, vitrée ; `ghost` = contour seul (position fausse)."""
    return ax.box(x0, y0, 4.8, 2.1, 2.65, 'var(--sch-shuttle-top)', 'var(--sch-shuttle-side)',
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
)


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
