"""
Le REGARD de WAMA sur la scène de Blender : ce que le script mesure, et quatre vues en une image
(`ROADMAP §8d`, suite acceptée par Fabien le 2026-12-25).

Exécuté DANS Blender (`external_sources` → `mcp_inspect`, envoyé par `mcp_external`), jamais importé par
WAMA. Il ne change rien à la scène : aucune donnée créée, aucun opérateur, aucun fichier ; les réglages
d'affichage de la vue 3D sont rendus à l'utilisateur tels quels, et sa caméra n'est pas touchée (le dessin
se fait hors écran, sous une caméra calculée ici).

Entrées, posées par WAMA en tête du script : `names`, les objets ou sujets à regarder ([] : ce qui a changé
depuis le dernier relevé, sinon toute la scène) ; `mark`, vrai pour RELEVER l'état sans rien regarder (avant la
première action d'une demande : le regard qui suit ne montre alors que ce que la demande a changé). Sortie :
`result`, dont `image_base64` (PNG), que WAMA retire du texte et montre au modèle.

Un défaut est un FAIT mesuré, jamais un jugement : un traîneau qui vole est en l'air, à raison. Le modèle
tranche contre la demande.
"""
import base64
import math
import struct
import time
import zlib

import bmesh
import bpy
import gpu
import numpy as np
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree

names, mark = globals().get('names') or [], bool(globals().get('mark'))

SIDE = 512                 # côté d'un des quatre cadres, en pixels
SHAPES = {'MESH', 'CURVE', 'SURFACE', 'FONT', 'META'}
SCALE_SENSITIVE = {'BEVEL', 'SOLIDIFY', 'REMESH', 'DISPLACE', 'WIREFRAME', 'SKIN'}
HEAVY = 60_000             # au-delà, la forme n'est plus lue face par face : sa boîte seule
BUDGET_S = 8               # Blender est figé pendant la mesure
MOST = 6                   # lignes gardées par sorte de défaut
SAMPLES = 160              # sommets essayés pour savoir si deux objets se touchent
#: Ce que montre l'image (`four_views`), dit au modèle avec elle.
LAYOUT = ('The picture holds four views of the same thing: top left, its front; top right, its right side; bottom '
          'left, three-quarter in plain grey, to judge the shapes; bottom right, the same view in its real colours.')


class Shape:
    """Un objet visible, tel qu'il s'affiche (modificateurs compris), en coordonnées du monde."""

    def __init__(self, obj, depsgraph):
        self.obj, self.name = obj, obj.name
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            count = len(mesh.vertices) if mesh else 0
            flat = np.empty(count * 3, dtype=np.float32)
            if count:
                mesh.vertices.foreach_get('co', flat)
            matrix = np.array(evaluated.matrix_world, dtype=np.float64)
            self.points = flat.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
            self.heavy = bool(count) and len(mesh.polygons) > HEAVY
            self.faces = [] if self.heavy or not count else [tuple(p.vertices) for p in mesh.polygons]
            self.turned = '' if self.heavy or not count else self._turned(mesh)
        finally:
            evaluated.to_mesh_clear()
        if count:
            self.low, self.high = self.points.min(axis=0), self.points.max(axis=0)
        self.size = float((self.high - self.low).max()) if count else 0.0
        self._tree = None

    @staticmethod
    def _turned(mesh) -> str:
        """Des faces à l'envers : une forme fermée au volume négatif, ou des voisines de sens contraire."""
        shape = bmesh.new()
        try:
            shape.from_mesh(mesh)
            inner = [e for e in shape.edges if len(e.link_faces) == 2]
            clashes = sum(not e.is_contiguous for e in inner)
            if clashes:
                return f'{clashes} edges join faces that point opposite ways'
            if shape.faces and len(inner) == len(shape.edges) and shape.calc_volume(signed=True) < 0:
                return 'all faces point inwards'
            return ''
        finally:
            shape.free()

    @property
    def tree(self):
        if self._tree is None and self.faces:
            self._tree = BVHTree.FromPolygons([Vector(p) for p in self.points], self.faces)
        return self._tree

    def sample(self):
        step = max(1, len(self.points) // SAMPLES)
        return [Vector(p) for p in self.points[::step]]


def boxes_gap(a, b) -> float:
    """La distance entre deux boîtes, 0 si elles se recouvrent."""
    return float(np.linalg.norm(np.maximum(0, np.maximum(a.low - b.high, b.low - a.high))))


def gap(a, b) -> float:
    """La distance entre deux objets ; 0 s'ils se touchent, se croisent, ou si l'un est dans l'autre."""
    apart = boxes_gap(a, b)
    if a.tree is None or b.tree is None:
        return apart
    if not apart and a.tree.overlap(b.tree):
        return 0.0
    nearest = math.inf
    for one, other in ((a, b), (b, a)):
        for point in one.sample():
            hit, normal, _, distance = other.tree.find_nearest(point)
            if hit is None:
                continue
            inside = (point - hit).dot(normal) < 0 and all(
                other.low[i] <= point[i] <= other.high[i] for i in range(3))
            if inside:
                return 0.0
            nearest = min(nearest, distance)
    return nearest


def subject_of(obj) -> str:
    """Le sujet auquel un objet appartient : son parent le plus haut, sa collection, ou le début de son nom."""
    top = obj
    while top.parent:
        top = top.parent
    if top is not obj:
        return top.name
    held = [c for c in obj.users_collection if c != bpy.context.scene.collection]
    everything = sum(o.type in SHAPES for o in bpy.context.view_layer.objects)
    if held and (len(held[0].all_objects) < everything or everything == 1):
        return held[0].name
    return obj.name.split('.')[0].split('_')[0] or obj.name


def tint(material) -> tuple:
    """Le nom et la couleur d'une matière : la recolorer change ce qu'on voit."""
    if material is None:
        return ()
    shader = next((n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None) \
        if material.node_tree else None
    colour = shader.inputs['Base Color'].default_value if shader else material.diffuse_color
    return (material.name, *(round(v, 3) for v in colour))


def signature(obj) -> tuple:
    """Ce qui change quand on touche à un objet, lu sans calculer sa forme."""
    held = getattr(obj.data, 'vertices', None) or getattr(obj.data, 'splines', None) or ()
    return (obj.data.name, len(held), len(obj.modifiers), *(round(v, 3) for v in obj.dimensions),
            *(round(v, 3) for row in obj.matrix_world for v in row), *(tint(s.material) for s in obj.material_slots))


def heights() -> dict:
    """Par sujet : le nombre d'objets, la hauteur de l'ensemble, celle de sa plus haute pièce, et combien de
    pièces ont leur bas au niveau du bas de l'ensemble (à un dixième de sa plus haute pièce près)."""
    held = {}
    for obj in visible_shapes():
        levels = [(obj.matrix_world @ Vector(corner)).z for corner in obj.bound_box]
        held.setdefault(subject_of(obj), []).append((min(levels), max(levels)))
    found = {}
    for subject, some in held.items():
        lowest, tallest = min(l for l, _ in some), max(h - l for l, h in some)
        found[subject] = (len(some), max(h for _, h in some) - lowest, tallest,
                          sum(l - lowest <= 0.1 * tallest for l, _ in some))
    return found


def visible_shapes():
    return [o for o in bpy.context.view_layer.objects if o.type in SHAPES and o.visible_get()]


def metres(value) -> float:
    return round(float(value), 3)


def extent(some):
    return np.min([s.low for s in some], axis=0), np.max([s.high for s in some], axis=0)


# ── Les vues ─────────────────────────────────────────────────────────────────────────────────────

def looking(direction, low, high, perspective):
    """`(vue, projection)` d'une caméra qui cadre la boîte `low`-`high` depuis `direction`. Le plan avant
    passe juste devant la boîte : ce qui la cacherait est coupé."""
    centre = Vector((low + high) / 2)
    back = Vector(direction).normalized()
    turn = back.to_track_quat('Z', 'Y').to_matrix()
    corners = [Vector((x, y, z)) for x in (low[0], high[0]) for y in (low[1], high[1]) for z in (low[2], high[2])]
    local = [turn.transposed() @ (c - centre) for c in corners]
    deep = max(max(abs(p.z) for p in local), 1e-3)
    wide = 1.08 * max(max(abs(p.x), abs(p.y)) for p in local) + 1e-4
    if perspective:
        slope = math.tan(math.radians(20))
        away = max(p.z + 1.08 * max(abs(p.x), abs(p.y)) / slope for p in local)
        near = max(away - deep * 1.05, away * 0.02)
        far = away + deep * 20
        lens = Matrix(((1 / slope, 0, 0, 0), (0, 1 / slope, 0, 0),
                       (0, 0, -(far + near) / (far - near), -2 * far * near / (far - near)), (0, 0, -1, 0)))
    else:
        away, near = deep * 3, deep * 1.9
        far = away + deep * 20
        lens = Matrix(((1 / wide, 0, 0, 0), (0, 1 / wide, 0, 0),
                       (0, 0, -2 / (far - near), -(far + near) / (far - near)), (0, 0, 0, 1)))
    place = Matrix.Translation(centre + back * away) @ turn.to_4x4()
    return place.inverted(), lens


def drawn(space, region, view, lens):
    screen = gpu.types.GPUOffScreen(SIDE, SIDE)
    try:
        screen.draw_view3d(bpy.context.scene, bpy.context.view_layer, space, region, view, lens,
                           do_color_management=True, draw_background=True)
        with screen.bind():
            pixels = gpu.state.active_framebuffer_get().read_color(0, 0, SIDE, SIDE, 4, 0, 'UBYTE')
        pixels.dimensions = SIDE * SIDE * 4
        return np.array(pixels, dtype=np.uint8).reshape(SIDE, SIDE, 4)[::-1, :, :3]
    finally:
        screen.free()


def png(pixels) -> bytes:
    """Un PNG écrit à la main : passer par `bpy.data.images` laisserait une image dans le fichier."""
    height, width, _ = pixels.shape
    rows = pixels.astype(np.int16)
    rows[1:] -= pixels[:-1].astype(np.int16)
    lines = np.concatenate([np.full((height, 1), 2, np.uint8), (rows % 256).astype(np.uint8).reshape(height, -1)], 1)

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(lines.tobytes(), 6)) + chunk(b'IEND', b''))


def four_views(low, high):
    areas = [(window, area) for window in bpy.context.window_manager.windows for area in window.screen.areas
             if area.type == 'VIEW_3D']
    if not areas:
        raise RuntimeError('no 3D view is open')
    _, area = max(areas, key=lambda wa: wa[1].width * wa[1].height)
    space = area.spaces.active
    region = next(r for r in area.regions if r.type == 'WINDOW')
    shading = space.shading
    kept = {key: getattr(shading, key) for key in ('type',)}
    overlay = (space.overlay.show_overlays, space.show_gizmo)
    neutral = {'light': 'STUDIO', 'color_type': 'SINGLE', 'single_color': (0.8, 0.8, 0.8), 'show_cavity': True,
               'show_xray': False, 'show_shadows': False, 'background_type': 'VIEWPORT',
               'background_color': (0.18, 0.2, 0.24)}
    solid = {}
    try:
        space.overlay.show_overlays = space.show_gizmo = False
        shading.type = 'SOLID'
        solid = {key: (tuple(v) if hasattr(v := getattr(shading, key), '__len__') and not isinstance(v, str) else v)
                 for key in neutral}
        for key, value in neutral.items():
            setattr(shading, key, value)
        three_quarter = looking((0.75, -1, 0.55), low, high, True)
        frames = [drawn(space, region, *looking((0, -1, 0), low, high, False)),
                  drawn(space, region, *looking((1, 0, 0), low, high, False)),
                  drawn(space, region, *three_quarter)]
        for key, value in solid.items():
            setattr(shading, key, value)
        solid = {}
        shading.type = 'MATERIAL'
        frames.append(drawn(space, region, *three_quarter))
    finally:
        if solid:
            shading.type = 'SOLID'
            for key, value in solid.items():
                setattr(shading, key, value)
        for key, value in kept.items():
            setattr(shading, key, value)
        space.overlay.show_overlays, space.show_gizmo = overlay
    for frame in frames:
        frame[[0, -1], :] = frame[:, [0, -1]] = 255
    return np.concatenate([np.concatenate(frames[:2], 1), np.concatenate(frames[2:], 1)], 0)


# ── Les mesures ──────────────────────────────────────────────────────────────────────────────────

def look(seen, now) -> dict:
    """Ce que le script mesure, et les quatre vues : `seen` et `now`, les relevés d'avant et de maintenant."""
    depsgraph = bpy.context.evaluated_depsgraph_get()
    shapes, unread = [], 0
    for candidate in visible_shapes():
        if time.monotonic() - started > BUDGET_S:
            unread += 1
            continue
        shape = Shape(candidate, depsgraph)
        if len(shape.points):
            shapes.append(shape)
    if not shapes:
        raise RuntimeError('nothing visible to look at: the scene has no visible shape')

    subjects = {}
    for shape in shapes:
        shape.subject = subject_of(shape.obj)
        subjects.setdefault(shape.subject, []).append(shape)

    #: Un FOND (ciel, mur de studio) contient tout le reste ; un SOL est plat, et le reste est au-dessus de lui.
    backdrop, floor = None, None
    if len(shapes) > 1:
        for shape in sorted(shapes, key=lambda s: -s.size):
            low, high = extent([s for s in shapes if s is not shape])
            spans = shape.high - shape.low
            if (shape.low <= low).all() and (shape.high >= high).all() and spans[2] > 0.3 * max(spans[:2]):
                backdrop = shape
                break
        others = [s for s in shapes if s is not backdrop]
        for shape in sorted(others, key=lambda s: -float(np.prod((s.high - s.low)[:2]))):
            rest = [s for s in others if s is not shape]
            spans = shape.high - shape.low
            if not rest or spans[2] > 0.15 * min(spans[:2]):
                continue
            low, high = extent(rest)
            middle = (low + high) / 2
            if ((shape.low <= middle)[:2].all() and (shape.high >= middle)[:2].all() and shape.high[2] <= middle[2]
                    and min(spans[:2]) >= 0.5 * max((high - low)[:2])):
                floor = shape
                break
    things = [s for s in shapes if s is not backdrop and s is not floor] or shapes

    # ── Ce qu'on regarde ─────────────────────────────────────────────────────────────────────────────

    unknown = [n for n in names if not any(n in (s.name, s.subject) or s.name.startswith(n) for s in shapes)]
    if names:
        looked = [s for s in things if any(n in (s.name, s.subject) or s.name.startswith(n) for n in names)]
    else:
        changed = {s.subject for s in things if seen.get(s.name) != now.get(s.name)} if seen else set()
        looked = [s for s in things if s.subject in changed]
    whole = not looked or len(looked) == len(things)
    if whole:
        looked = things

    def ground_under(point) -> float:
        """La hauteur du sol sous `point` : celle de l'objet qui sert de sol, sinon zéro."""
        if floor is None:
            return 0.0
        if floor.tree is not None:
            above = Vector((point[0], point[1], float(floor.high[2]) + 1))
            hit = floor.tree.ray_cast(above, Vector((0, 0, -1)))[0]
            if hit is not None:
                return hit.z
        return float(floor.high[2])

    def lift(shape) -> float:
        """De combien le point le plus bas est au-dessus du sol (négatif : dessous)."""
        lowest = shape.points[int(shape.points[:, 2].argmin())]
        return float(lowest[2]) - ground_under(lowest)

    found = {}

    def defect(kind, line):
        found.setdefault(kind, []).append(line)

    held_by = {s.name: s.name for s in things}

    def root(name):
        while held_by[name] != name:
            name = held_by[name]
        return name

    measured = True
    for index, one in enumerate(things):
        for other in things[index + 1:]:
            reach = 0.02 * min(one.size, other.size) + 1e-4
            if boxes_gap(one, other) > reach:
                continue
            if time.monotonic() - started > BUDGET_S:
                measured = False
                break
            distance = gap(one, other)
            if distance <= reach:
                held_by[root(one.name)] = root(other.name)
    groups = {}
    for shape in things:
        groups.setdefault(root(shape.name), []).append(shape)

    looked_names = {s.name for s in looked}
    if measured:
        airborne = {}
        for group in groups.values():
            rest = min(group, key=lift)
            height = lift(rest)
            low, high = extent(group)
            span = float((high - low).max())
            if height <= 0.02 * span + 1e-3 or not looked_names & {s.name for s in group}:
                continue
            near = min((s for s in things if s not in group), key=lambda s: boxes_gap(rest, s), default=None)
            timely = near is not None and time.monotonic() - started < BUDGET_S
            away = min(gap(part, near) for part in group[:8]) if timely else None
            # Une PIÈCE décollée est petite devant sa voisine et toute proche d'elle ; le reste est en l'air.
            if away is not None and span < 0.7 * near.size and away < 0.5 * span:
                defect('detached', f'{rest.name}: a gap of {metres(away)} to {near.name}, the nearest object')
            else:
                airborne.setdefault(rest.subject, []).append((height, rest.name, len(group)))
        for subject, pieces in airborne.items():
            height, lowest, _ = min(pieces)
            of_subject = sum(s.subject == subject for s in things)
            who = (subject if sum(p[2] for p in pieces) >= of_subject else
                   f'{lowest} (of {subject})' if len(pieces) == 1 else f'{len(pieces)} separate pieces of {subject}')
            defect('in_the_air', f'{who}: {metres(height)} above the ground, touching nothing')

    mirrored, stretched, bare = [], [], []
    for shape in looked:
        height = float(shape.high[2] - shape.low[2])
        depth = -lift(shape)
        # Sans objet de sol, z = 0 n'est qu'un repère : un objet centré à l'origine n'est pas enfoncé.
        if floor is not None and depth > 0.05 * height + 1e-3 and shape.high[2] > shape.low[2] + 1e-4:
            part = min(100, round(100 * depth / height))
            defect('sunk', f'{shape.name}: {metres(depth)} below the ground ({part}% of its height)')
        if shape.turned:
            defect('normals', f'{shape.name}: {shape.turned}')
        scale = [abs(v) for v in shape.obj.scale]
        if shape.obj.matrix_world.determinant() < 0:
            mirrored.append(shape.name)
        elif min(scale) < 0.95 * max(scale):
            bent = sorted({m.type.lower() for m in shape.obj.modifiers if m.type in SCALE_SENSITIVE})
            if bent:
                stretched.append(shape.name)
        if not any(s.material for s in shape.obj.material_slots):
            bare.append(shape.name)

    def named(some) -> str:
        return ', '.join(some[:MOST]) + (f' and {len(some) - MOST} more' if len(some) > MOST else '')

    for kind, some, why in (('mirrored', mirrored, 'a negative scale turns the shape inside out'),
                            ('stretched', stretched, 'an unapplied uneven scale distorts its bevel or thickness'),
                            ('no_material', bare, '')):
        if some:
            defect(kind, named(some) + (f': {why}' if why else ''))
    places = {}
    for shape in looked:
        place = (len(shape.points), *(metres(v) for v in (*shape.low, *shape.high)))
        twin = places.setdefault(place, shape.name)
        if twin != shape.name:
            defect('same_place', f'{shape.name} is exactly where {twin} is')

    # Un sujet nettement moins haut qu'avant la demande, aux mêmes pièces, dont la plupart sont au sol : elles
    # y ont été posées une à une. Sans ce dernier point, RÉPARER un sujet dont une pièce flottait se lisait
    # « aplati », et le modèle défaisait sa réparation (2026-12-26, les lutins de Fabien).
    for subject, (count, height, tallest, resting) in heights().items():
        was = (bpy.app.driver_namespace.get('wama_heights') or {}).get(subject)
        if was and count == was[0] > 1 and height < 0.7 * was[1] and tallest > 0.9 * was[2] and resting > count / 2:
            defect('flattened', f'{subject}: {metres(was[1])} high before this request, {metres(height)} now, with the '
                                'same parts: they were lowered one by one. Put them back, then move the subject as one')

    defects = {kind: lines[:MOST] + ([f'and {len(lines) - MOST} more'] if len(lines) > MOST else [])
               for kind, lines in found.items()}

    table = {}
    for subject, held in sorted(subjects.items(), key=lambda kv: -float((extent(kv[1])[1] - extent(kv[1])[0])[2])):
        held = [s for s in held if s in things]
        if held and len(table) < 12:
            low, high = extent(held)
            table[subject] = {'objects': len(held), 'size_xyz': [metres(v) for v in high - low],
                              'centre': [metres(v) for v in (low + high) / 2],
                              'lowest_above_ground': metres(min(lift(s) for s in held))}

    result = {
        'looked_at': 'the whole scene' if whole else sorted({s.subject for s in looked}),
        'subjects': table,
        'defects': defects or 'none measured',
        'ground': floor.name if floor else 'no ground object: heights are from z = 0',
    }
    if defects:
        result['about_defects'] = ('measured facts, not judgements: keep the ones the request wants (a flying '
                                   'sleigh is in the air), correct the others. To put a subject on the ground, '
                                   'move ALL its objects by the same amount: its parts lowered one by one collapse')
    if unknown:
        result['not_found'] = unknown
    if unread or not measured:
        result['partly_measured'] = 'the scene is too heavy to measure everything: contacts were not all checked'
    try:
        result['image_base64'] = base64.b64encode(png(four_views(*extent(looked)))).decode()
        result['picture_layout'] = LAYOUT
    except Exception as problem:
        result['no_picture'] = f'{type(problem).__name__}: {problem}'
    result['seconds'] = round(time.monotonic() - started, 2)
    return result


started = time.monotonic()
bpy.context.view_layer.update()
seen = bpy.app.driver_namespace.get('wama_seen')
now = {o.name: signature(o) for o in visible_shapes()}
bpy.app.driver_namespace['wama_seen'] = now
if mark:
    bpy.app.driver_namespace['wama_heights'] = heights()
result = {'marked': len(now)} if mark else look(seen, now)
