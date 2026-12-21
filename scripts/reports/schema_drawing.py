# La GRAMMAIRE commune des schémas explicatifs des rapports (2026-12-21, demande de Fabien : « des schémas,
# dessins, graphiques simples à comprendre, homogènes dans leur forme et style ») — partagée par les scripts
# de construction comme `shell_page.py`, chargée par chemin (`scripts/` n'est pas un paquet).
#
# Une seule façon de dessiner : vue de côté ou vue en perspective (axonométrie), mêmes symboles (navette,
# voiture, caméra, ligne de visée, chaussée, juste/faux), mêmes cotes, même légende, couleurs lues dans les
# jetons `--sch-*` de l'enveloppe (`report_shell.html`, clair et sombre). Un schéma n'écrit AUCUNE couleur :
# il nomme un jeton. Les nombres d'un schéma se CALCULENT (géométrie, brique de la mesure qu'il explique),
# jamais à la main. Les schémas d'une app se déclarent dans `<app>_schemas.py`, à côté de son générateur
# (`SCHEMAS`, chacun rattaché à ce qu'il explique) ; `figure()` les rend dans le cadre `.chart` des rapports.
import math
from html import escape as esc

FONT = 'font-family:var(--sans)'
HALO = 'paint-order:stroke;stroke:var(--sch-halo);stroke-width:4px;stroke-linejoin:round'


def num(x, d=1):
    """Un nombre à la française (virgule décimale)."""
    return f'{x:.{d}f}'.replace('.', ',')


def text(x, y, s, *, size=13, color='var(--sch-dim)', anchor='middle', weight=400, rotate=None, halo=True):
    rot = f' transform="rotate({rotate:.1f} {x:.1f} {y:.1f})"' if rotate is not None else ''
    style = f'fill:{color};font-size:{size}px;font-weight:{weight};{HALO if halo else ""}'
    return f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" style="{style}"{rot}>{esc(s)}</text>'


def arrowhead(tip, frm, color, size=8.0):
    dx, dy = tip[0] - frm[0], tip[1] - frm[1]
    n = math.hypot(dx, dy) or 1.0
    ux, uy = dx / n, dy / n
    a = (tip[0] - size * ux + size * 0.42 * uy, tip[1] - size * uy - size * 0.42 * ux)
    b = (tip[0] - size * ux - size * 0.42 * uy, tip[1] - size * uy + size * 0.42 * ux)
    return f'<polygon points="{tip[0]:.1f},{tip[1]:.1f} {a[0]:.1f},{a[1]:.1f} {b[0]:.1f},{b[1]:.1f}" style="fill:{color}"/>'


def seg(a, b, color, width=1.5, dash=None, cap='round'):
    d = f';stroke-dasharray:{dash}' if dash else ''
    return (f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" '
            f'style="stroke:{color};stroke-width:{width};stroke-linecap:{cap}{d}"/>')


def arrow(a, b, color, width=2.0):
    """Une flèche simple de `a` vers `b` (un déplacement, un glissement)."""
    return seg(a, b, color, width) + arrowhead(b, a, color, 9)


def dimension(a, b, label, *, color='var(--sch-dim)', off=(0.0, 0.0), ext=True, size=12.5, above=True):
    """Une COTE en coordonnées écran : traits de rappel, ligne à deux flèches, valeur lisible le long."""
    a2, b2 = (a[0] + off[0], a[1] + off[1]), (b[0] + off[0], b[1] + off[1])
    out = []
    if ext and (off[0] or off[1]):
        k = 1.12
        out += [seg(a, (a[0] + off[0] * k, a[1] + off[1] * k), color, 0.8),
                seg(b, (b[0] + off[0] * k, b[1] + off[1] * k), color, 0.8)]
    out += [seg(a2, b2, color, 1.1), arrowhead(a2, b2, color, 7), arrowhead(b2, a2, color, 7)]
    ang = math.degrees(math.atan2(b2[1] - a2[1], b2[0] - a2[0]))
    if ang > 90 or ang < -90:
        ang += 180
    mx, my = (a2[0] + b2[0]) / 2, (a2[1] + b2[1]) / 2
    nx, ny = -math.sin(math.radians(ang)), math.cos(math.radians(ang))
    shift = -7 if above else 15
    out.append(text(mx + nx * shift, my + ny * shift, label, size=size, color=color, rotate=ang, weight=600))
    return ''.join(out)


def marker(p, letter, color, k=1.0):
    """Une pastille lettrée (un cas, un point), reprise dans le texte du schéma ; `k` l'agrandit avec le
    texte d'un dessin à grande échelle."""
    return (f'<circle cx="{p[0]:.1f}" cy="{p[1]:.1f}" r="{9 * k:.1f}" '
            f'style="fill:{color};stroke:var(--sch-halo);stroke-width:2"/>'
            + text(p[0], p[1] + 4.3 * k, letter, size=11.5 * k, color='var(--sch-on-mark)', weight=700, halo=False))


class Axo:
    """Vue en perspective (axonométrie) : x le long de la route, y en profondeur, z vers le haut, en mètres."""
    EX, EY, EZ = (0.97, 0.20), (0.60, -0.40), (0.0, -1.0)

    def __init__(self, scale, origin):
        self.s, self.o = scale, origin

    def p(self, x, y, z=0.0):
        return (self.o[0] + self.s * (x * self.EX[0] + y * self.EY[0] + z * self.EZ[0]),
                self.o[1] + self.s * (x * self.EX[1] + y * self.EY[1] + z * self.EZ[1]))

    def poly(self, pts, fill, stroke='none', width=1.0, dash=None, opacity=1.0):
        d = f';stroke-dasharray:{dash}' if dash else ''
        pp = ' '.join(f'{x:.1f},{y:.1f}' for x, y in (self.p(*q) for q in pts))
        return (f'<polygon points="{pp}" style="fill:{fill};stroke:{stroke};stroke-width:{width};'
                f'stroke-linejoin:round;opacity:{opacity}{d}"/>')

    def rect(self, x0, x1, y0, y1, fill, stroke='none', width=1.0, dash=None, opacity=1.0):
        return self.poly([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], fill, stroke, width, dash, opacity)

    def line(self, a, b, color, width=1.5, dash=None):
        return seg(self.p(*a), self.p(*b), color, width, dash)

    def _area(self, pts):
        q = [self.p(*v) for v in pts]
        return sum(q[i][0] * q[(i + 1) % len(q)][1] - q[(i + 1) % len(q)][0] * q[i][1] for i in range(len(q)))

    def box(self, x0, y0, length, width, h, top, side, front, *, z0=0.0, outline='var(--sch-halo)',
            glass=None, ghost=None):
        """Un parallélépipède, faces cachées retirées ; `glass` = bande vitrée (z bas, z haut) ;
        `ghost` = couleur d'un contour seul, en tirets (une position fausse)."""
        z1 = z0 + h
        b = [(x0, y0, z0), (x0 + length, y0, z0), (x0 + length, y0 + width, z0), (x0, y0 + width, z0)]
        t = [(x, y, z1) for x, y, _ in b]
        faces = {'top': ([t[0], t[1], t[2], t[3]], top), 'front': ([b[0], b[1], t[1], t[0]], front),
                 'back': ([b[2], b[3], t[3], t[2]], front), 'left': ([b[3], b[0], t[0], t[3]], side),
                 'right': ([b[1], b[2], t[2], t[1]], side)}
        ref = self._area(faces['top'][0]) > 0
        out = []
        for name, (pts, col) in faces.items():
            if (self._area(pts) > 0) != ref:
                continue
            if ghost:
                out.append(self.poly(pts, 'none', ghost, 1.6, '5 4'))
                continue
            out.append(self.poly(pts, col, outline, 1.0))
            if glass and name != 'top':
                ba, bb, tb, ta = pts

                def at(u, v, ba=ba, bb=bb, tb=tb, ta=ta):
                    lo = [ba[i] + (bb[i] - ba[i]) * u for i in range(3)]
                    hi = [ta[i] + (tb[i] - ta[i]) * u for i in range(3)]
                    return tuple(lo[i] + (hi[i] - lo[i]) * v for i in range(3))
                v0, v1 = (glass[0] - z0) / h, (glass[1] - z0) / h
                out.append(self.poly([at(0.07, v0), at(0.93, v0), at(0.93, v1), at(0.07, v1)],
                                     'var(--sch-glass)', 'none'))
        return ''.join(out)

    def shuttle(self, x0, y0, *, ghost=None):
        """La navette : 4,8 × 2,1 × 2,65 m, vitrée."""
        return self.box(x0, y0, 4.8, 2.1, 2.65, 'var(--sch-shuttle-top)', 'var(--sch-shuttle-side)',
                        'var(--sch-shuttle)', glass=(1.25, 2.3), ghost=ghost)

    def car(self, x0, y0, *, along_y=False):
        """Une voiture au gabarit 4,4 × 1,8 m."""
        length, width = (1.8, 4.4) if along_y else (4.4, 1.8)
        body = self.box(x0, y0, length, width, 0.8, 'var(--sch-car-top)', 'var(--sch-car-side)', 'var(--sch-car)')
        cab = (self.box(x0 + 0.15, y0 + 1.1, 1.5, 2.2, 0.6, 'var(--sch-car-top)', 'var(--sch-glass)',
                        'var(--sch-glass)', z0=0.8) if along_y else
               self.box(x0 + 1.1, y0 + 0.15, 2.2, 1.5, 0.6, 'var(--sch-car-top)', 'var(--sch-glass)',
                        'var(--sch-glass)', z0=0.8))
        return body + cab

    def camera(self, x, y, z, label=None, dx=0, dy=-12, size=12):
        px, py = self.p(x, y, z)
        out = (f'<rect x="{px - 5:.1f}" y="{py - 4:.1f}" width="10" height="8" rx="2" '
               f'style="fill:var(--sch-dim);stroke:var(--sch-halo);stroke-width:1.5"/>')
        if label:
            out += text(px + dx, py + dy, label, size=size, weight=600)
        return out


def fit_axo(scale, pts, pad=24, right=0, top=0):
    """Une vue en perspective CADRÉE sur ses points : l'origine posée pour que la scène tienne, et la taille
    du dessin (largeur, hauteur) — plus `right` px à droite et `top` px en haut pour du texte."""
    probe = Axo(scale, (0.0, 0.0))
    q = [probe.p(*v) for v in pts]
    x0, x1 = min(a for a, _ in q), max(a for a, _ in q)
    y0, y1 = min(b for _, b in q), max(b for _, b in q)
    ax = Axo(scale, (pad - x0, pad + top - y0))
    return ax, int(x1 - x0 + 2 * pad + right), int(y1 - y0 + 2 * pad + top)


def svg(width, height, body, label):
    return (f'<svg viewBox="0 0 {width} {height}" role="img" aria-label="{esc(label)}" '
            f'style="width:100%;height:auto;{FONT}">{body}</svg>')


#: Les symboles de la légende, les MÊMES dans tous les schémas : (dessin, libellé).
LEGEND = {
    'navette': ('<rect x="0" y="-6" width="22" height="12" rx="2" style="fill:var(--sch-shuttle)"/>', 'navette'),
    'pose': ('<rect x="0" y="-6" width="22" height="12" rx="2" style="fill:none;stroke:var(--sch-err);'
             'stroke-width:1.6;stroke-dasharray:5 4"/>', 'navette où la place sa position calculée'),
    'voiture': ('<rect x="0" y="-5" width="22" height="10" rx="2" style="fill:var(--sch-car)"/>', 'autre véhicule'),
    'camera': ('<rect x="6" y="-4" width="10" height="8" rx="2" style="fill:var(--sch-dim)"/>', 'caméra'),
    'visee': (seg((0, 0), (22, 0), 'var(--sch-ray)', 2.2, '7 5'), 'ligne de visée (direction fiable)'),
    'route': ('<rect x="0" y="-6" width="22" height="12" style="fill:var(--sch-road)"/>', 'chaussée (IGN)'),
    'ortho': ('<rect x="0" y="-6" width="22" height="12" style="fill:none;stroke:var(--sch-ok);stroke-width:2"/>',
              'passage piéton sur l\'orthophoto (IGN)'),
    'vu': ('<rect x="0" y="-3" width="22" height="6" style="fill:var(--sch-ray)"/>', 'bande vue par la caméra'),
    'ok': ('<circle cx="11" cy="0" r="6" style="fill:var(--sch-ok)"/>', 'juste / repère sûr'),
    'err': ('<circle cx="11" cy="0" r="6" style="fill:var(--sch-err)"/>', 'faux / écart'),
    'cote': (seg((0, 0), (22, 0), 'var(--sch-dim)', 1.1) + arrowhead((0, 0), (22, 0), 'var(--sch-dim)', 6)
             + arrowhead((22, 0), (0, 0), 'var(--sch-dim)', 6), 'cote (mesure)'),
}


def legend(items):
    """La légende d'un schéma : les symboles `items` (clés de `LEGEND`), dans cet ordre."""
    parts, x = [], 0
    for key in items:
        drawing, label = LEGEND[key]
        parts.append(f'<g transform="translate({x},14)">{drawing}'
                     f'{text(30, 4.5, label, size=12, anchor="start", halo=False, color="var(--ink-soft)")}</g>')
        x += 40 + len(label) * 6.4
    return svg(x, 28, ''.join(parts), 'Légende')


def figure(anchor, title, caption, drawings, legend_items, explains=''):
    """Un schéma dans le cadre commun des rapports (`.chart`) : titre, phrase, dessins, légende, et ce qu'il
    explique (`explains`, HTML déjà rendu par le générateur : passes, bascules, résultats)."""
    foot = f'<p class="sch-explains">{explains}</p>' if explains else ''
    return (f'<figure class="chart" id="{esc(anchor)}"><figcaption><strong>{esc(title)}</strong>'
            f'<span>{esc(caption)}</span></figcaption>'
            + ''.join(f'<div class="sch-draw">{d}</div>' for d in drawings)
            + f'<div class="sch-legend">{legend(legend_items)}</div>{foot}</figure>')
