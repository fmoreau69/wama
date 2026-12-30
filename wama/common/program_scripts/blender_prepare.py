"""Remet un objet 3D en état et l'écrit au format demandé — exécuté DANS le Blender de WAMA.

Lu par `common/utils/object3d.prepare_object`, seul à l'appeler ; son `job` y est décrit. La scène de
Blender est en mètres, hauteur en Z : chaque lecture y ramène le fichier, chaque écriture en repart. Rien
n'est jugé ici : le script fait ce qui est demandé et rend ce qu'il MESURE de l'objet écrit.
"""
import json
import os
import re
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Matrix

#: Sommets confondus en dessous de cette part de la taille : un GLB ou un STL répète un sommet par face,
#: et une forme fermée y paraîtrait ouverte partout.
WELD = 1e-5
#: Une face peut disparaître à l'allègement, l'objet non.
FEWEST_FACES = 4
#: Part gardée au moins des maillages allégeables d'un objet qui en a d'autres : un corps à formes ne se
#: réduit pas, et tout prendre sur ses vêtements les écraserait.
LEAST_SHARE = 0.25
#: Mémoire qu'un objet peut demander EN PLUS de celle de Blender : un fichier de quelques octets peut
#: annoncer des milliards de sommets.
MEMORY_BYTES = 16 * 1024 ** 3


#: Le maillage REFAIT (`remade`) : cubes sur la plus grande dimension, faces à quatre côtés quand personne n'en dit le
#: nombre, part des sommets sous laquelle un morceau détaché est une miette, côté des images où se reporte l'aspect, et
#: distance à laquelle il se lit sur l'ancienne surface (part de la taille).
CELLS, QUADS, CRUMB, PICTURE, REACH = 160, 12_000, 0.002, 2048, 0.02


class TooFew(Exception):
    pass


def bound_memory() -> None:
    try:
        import resource
    except ImportError:                 # Windows : le délai du passage seul le borne
        return
    with open('/proc/self/statm', encoding='ascii') as handle:
        used = int(handle.read().split()[0]) * resource.getpagesize()
    resource.setrlimit(resource.RLIMIT_AS, (used + MEMORY_BYTES, used + MEMORY_BYTES))


def read_inline_only() -> None:
    """L'importateur glTF n'ouvre AUCUN fichier désigné, géométrie ou image : la seconde barrière, là où il
    l'ouvrirait (la première, `object3d._linked_files`, refuse avant Blender, avec la phrase pour l'utilisateur ;
    la dernière est le noyau, `confined_run.py`)."""
    from io_scene_gltf2.blender.imp import image as pictures
    from io_scene_gltf2.io.imp.gltf2_io_gltf import glTFImporter
    inner = glTFImporter.load_uri

    def load_uri(self, uri):
        if not (uri.startswith('data:') and ';base64,' in uri):
            raise RuntimeError('ce glTF désigne un autre fichier')
        return inner(self, uri)
    glTFImporter.load_uri = load_uri

    def create_from_file(gltf, img_idx, use_ktx_loader):
        raise RuntimeError('ce glTF désigne un autre fichier')
    pictures.create_from_file = create_from_file


def read_object(path: str, fmt: str, metres: float) -> None:
    """Lit le fichier. `metres` : ce que vaut une unité d'un format qui ne dit pas la sienne."""
    if fmt in ('glb', 'gltf'):
        bpy.ops.import_scene.gltf(filepath=path, disable_bone_shape=True)
    elif fmt == 'fbx':
        bpy.ops.wm.fbx_import(filepath=path)
    elif fmt == 'obj':
        bpy.ops.wm.obj_import(filepath=path, global_scale=metres)
    elif fmt == 'stl':
        bpy.ops.wm.stl_import(filepath=path, global_scale=metres)
    elif fmt == 'ply':
        bpy.ops.wm.ply_import(filepath=path, global_scale=metres, forward_axis='NEGATIVE_Z', up_axis='Y')
    else:
        raise ValueError(f'format non lu : {fmt}')


def write_object(path: str, fmt: str, units: float) -> None:
    """Écrit la scène. `units` : unités du fichier par mètre, pour un format qui ne dit pas la sienne."""
    if fmt == 'glb':
        bpy.ops.export_scene.gltf(filepath=path, export_format='GLB', export_yup=True)
    elif fmt == 'fbx':
        bpy.ops.export_scene.fbx(filepath=path, path_mode='COPY', embed_textures=True, add_leaf_bones=False)
    elif fmt == 'obj':
        bpy.ops.wm.obj_export(filepath=path, global_scale=units, export_materials=False)
    elif fmt == 'stl':
        bpy.ops.wm.stl_export(filepath=path, global_scale=units)
    elif fmt == 'ply':
        bpy.ops.wm.ply_export(filepath=path, global_scale=units, forward_axis='NEGATIVE_Z', up_axis='Y')
    elif fmt == 'usdz':
        bpy.ops.wm.usd_export(filepath=path, export_animation=bool(bpy.data.actions))
    else:
        raise ValueError(f'format non écrit : {fmt}')


def name_images() -> None:
    """Le nom d'une image vient du fichier déposé, et l'écrivain USD en fait un CHEMIN : `../../x` écrivait
    n'importe où (constaté le 2026-12-27). Il ne garde ici que ce qui fait un nom, court, derrière un numéro : `x` et
    `x.png` donnaient un seul fichier, et une texture en remplaçait une autre. Ceux du fichier d'origine
    s'effacent, dont l'écrivain tirerait un autre nom pour le fichier que pour la matière qui le cherche."""
    for number, image in enumerate(list(bpy.data.images), 1):
        image.name = f'{number:03d}_' + re.sub(r'[^\w\-. ]+', '_', image.name).strip('. ')[:40]
        if image.packed_file:
            image.filepath_raw = ''
        for packed in image.packed_files:
            packed.filepath = ''


def drop_absent_images() -> int:
    """Retire toute image que le fichier NOMME sans la contenir : l'objet est déposé seul, elle n'est donc pas là,
    et un autre fichier du serveur n'entre pas dans sa conversion. Rend leur nombre, qui se dit."""
    dropped = 0
    for image in list(bpy.data.images):
        if not image.packed_file and image.source in ('FILE', 'SEQUENCE', 'MOVIE', 'TILED'):
            bpy.data.images.remove(image)
            dropped += 1
    return dropped


def take_neighbours(folder: str) -> None:
    """Pour un objet venu d'une ARCHIVE : chaque image qu'il nomme se prend dans son dossier, par son nom seul et sans
    regarder la casse (`C:\\maps\\Bois.JPG` est `bois.jpg`), et entre dans l'objet. Celle qui n'y est pas suit la règle
    commune (`drop_absent_images`)."""
    near = {name.lower(): os.path.join(folder, name) for name in os.listdir(folder)}
    for image in list(bpy.data.images):
        path = near.get(re.split(r'[\\/]', image.filepath)[-1].lower())
        if image.packed_file or image.source != 'FILE' or not path:
            continue
        try:
            image.filepath = path
            image.reload()
            image.pack()
        except RuntimeError:                # une image illisible : elle sera comptée absente
            continue


def shapes() -> list:
    return [o for o in bpy.context.scene.objects if o.type == 'MESH' and len(o.data.polygons)]


def triangles(obj) -> int:
    return sum(len(p.vertices) - 2 for p in obj.data.polygons)


def bounds() -> tuple:
    graph, lows, highs = bpy.context.evaluated_depsgraph_get(), [], []
    for obj in shapes():
        seen = obj.evaluated_get(graph)
        mesh = seen.to_mesh()
        points = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
        mesh.vertices.foreach_get('co', points)
        matrix = np.array(seen.matrix_world)
        points = points.reshape(-1, 3) @ matrix[:3, :3].T + matrix[:3, 3]
        seen.to_mesh_clear()
        lows.append(points.min(axis=0))
        highs.append(points.max(axis=0))
    return np.min(lows, axis=0), np.max(highs, axis=0)


def lies_down() -> bool:
    """Un OBJ ne dit pas son axe du haut, et la convention (Y) n'est pas suivie partout. Un objet est modelé POSÉ :
    presque rien n'en descend sous le zéro de son axe du haut, alors qu'il est centré sur les autres. Vrai quand le
    fichier est posé sur Z et centré sur Y ; un cas douteux garde la convention."""
    low, high = bounds()                                       # Y du fichier : Z ici ; Z du fichier : -Y ici
    size = np.maximum(high - low, 1e-9)
    return high[1] / size[1] < 0.1 and -low[2] / size[2] > 0.25


def move_everything(matrix: Matrix) -> None:
    """Applique `matrix` à l'objet entier. Une racine ANIMÉE garde ses images clés : c'est un parent neuf
    qui bouge."""
    roots = [o for o in bpy.context.scene.objects if o.parent is None]
    if any(o.animation_data and (o.animation_data.action or o.animation_data.nla_tracks) for o in roots):
        base = bpy.data.objects.new('base', None)
        bpy.context.scene.collection.objects.link(base)
        for obj in roots:
            obj.parent = base
        base.matrix_world = matrix
    else:
        for obj in roots:
            obj.matrix_world = matrix @ obj.matrix_world
    bpy.context.view_layer.update()


def lighten(most: int) -> int:
    """Ramène l'objet à `most` faces environ. Rend les faces laissées telles quelles : celles d'un maillage
    à formes (un visage) — l'allègement les perdrait."""
    kept = sum(triangles(o) for o in shapes() if o.data.shape_keys)
    free = [o for o in shapes() if not o.data.shape_keys]
    total = sum(map(triangles, free))
    if total + kept <= most:
        return 0
    ratio = max(most - kept, 0) / total if total else 0
    if kept and ratio < LEAST_SHARE:
        raise TooFew(int(kept + LEAST_SHARE * total) + bool(total))
    for obj in free:
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        weld(obj.data)
        if not triangles(obj):          # tous ses sommets se confondent : rien à alléger
            continue
        modifier = obj.modifiers.new('lighten', 'DECIMATE')
        modifier.ratio = max(ratio, min(1.0, FEWEST_FACES / triangles(obj)))
        modifier.use_collapse_triangulate = True
        with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
            bpy.ops.object.modifier_move_to_index(modifier=modifier.name, index=0)
            bpy.ops.object.modifier_apply(modifier=modifier.name)
    return kept


def welded(mesh):
    shape = bmesh.new()
    shape.from_mesh(mesh)
    points = [v.co for v in shape.verts]
    size = max((max(p[i] for p in points) - min(p[i] for p in points) for i in range(3)), default=0)
    bmesh.ops.remove_doubles(shape, verts=shape.verts, dist=size * WELD)
    return shape


def weld(mesh) -> None:
    shape = welded(mesh)
    shape.to_mesh(mesh)
    shape.free()


def close_holes(objects=None) -> None:
    for obj in objects or shapes():
        if obj.data.shape_keys:
            continue
        shape = welded(obj.data)
        bmesh.ops.holes_fill(shape, edges=[e for e in shape.edges if e.is_boundary], sides=0)
        bmesh.ops.recalc_face_normals(shape, faces=shape.faces)
        shape.to_mesh(obj.data)
        shape.free()


def solid_of(mesh, cell: float):
    """L'objet PLEIN, en cubes de `cell` : tout ce qu'on n'atteint pas du dehors. Rend `(cubes, coin)`. Un maillage
    fabriqué porte souvent des parois doubles et des pièces cachées : refaites, elles troueraient la surface."""
    at = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get('co', at)
    at = at.reshape(-1, 3)
    corner = at.min(axis=0) - 2 * cell
    at = ((at - corner) / cell).astype(int)
    free = np.ones(at.max(axis=0) + 3, dtype=bool)
    free[tuple(at.T)] = False
    outside = np.zeros_like(free)
    for axis in range(3):
        for end in (0, -1):
            np.moveaxis(outside, axis, 0)[end] = True
    outside &= free
    reached = -1
    while reached != (reached := int(outside.sum())):
        for axis in range(3):
            seen, open_ = np.moveaxis(outside, axis, 0), np.moveaxis(free, axis, 0)
            for k in range(1, len(seen)):
                seen[k] |= seen[k - 1] & open_[k]
            for k in range(len(seen) - 2, -1, -1):
                seen[k] |= seen[k + 1] & open_[k]
    return ~outside, corner


def skin_of(full, corner, cell: float):
    """Le maillage des faces de cubes qui séparent le plein du vide."""
    unit, quads = np.eye(3, dtype=int), []
    for axis in range(3):
        step = np.diff(full.astype(np.int8), axis=axis)
        u, w = (unit[k] for k in range(3) if k != axis)
        for sign in (1, -1):
            at = np.argwhere(step == sign)
            at[:, axis] += 1
            quad = np.stack([at, at + u, at + u + w, at + w], axis=1)
            quads.append(quad[:, ::-1] if (sign == 1) != (axis == 1) else quad)
    corners = np.concatenate(quads).reshape(-1, 3)
    wide, deep, _high = np.array(full.shape) + 1
    _keys, first, back = np.unique(corners @ np.array([1, wide, wide * deep]), return_index=True, return_inverse=True)
    mesh = bpy.data.meshes.new('remade')
    mesh.from_pydata((corners[first] * cell + corner).tolist(), [], back.reshape(-1, 4).tolist())
    return mesh


def tidy(mesh, size: float) -> None:
    """Une surface que QuadriFlow accepte : chaque arête à deux faces, ni trou, ni miette détachée."""
    shape = bmesh.new()
    shape.from_mesh(mesh)
    bmesh.ops.remove_doubles(shape, verts=shape.verts, dist=size * 2e-4)
    bmesh.ops.dissolve_degenerate(shape, edges=shape.edges, dist=size * 2e-4)
    for _pass in range(4):
        wrong = {v for e in shape.edges if len(e.link_faces) != 2 for v in e.verts}
        wrong |= {v for v in shape.verts if not v.is_manifold}
        if not wrong:
            break
        bmesh.ops.delete(shape, geom=list(wrong), context='VERTS')
        bmesh.ops.holes_fill(shape, edges=[e for e in shape.edges if e.is_boundary], sides=0)
        bmesh.ops.triangulate(shape, faces=[f for f in shape.faces if len(f.verts) > 4])
    left, crumbs, least = set(shape.verts), [], CRUMB * len(shape.verts)
    while left:
        pile, part = [left.pop()], []
        while pile:
            part.append(pile.pop())
            near = {e.other_vert(part[-1]) for e in part[-1].link_edges} & left
            left -= near
            pile.extend(near)
        if len(part) < least:
            crumbs += part
    bmesh.ops.delete(shape, geom=crumbs, context='VERTS')
    bmesh.ops.recalc_face_normals(shape, faces=shape.faces)
    shape.to_mesh(mesh)
    shape.free()


def alone(obj) -> None:
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj


def shaped(obj, kind: str, **settings) -> None:
    """Un modificateur, posé et appliqué."""
    alone(obj)
    modifier = obj.modifiers.new('shape', kind)
    for name, value in settings.items():
        setattr(modifier, name, value)
    bpy.ops.object.modifier_apply(modifier=modifier.name)


def carry_look(olds: list, new, size: float) -> None:
    """Reporte l'aspect des anciens maillages sur le neuf : couleur, rugosité, métal, et le relief fin que ses faces plus
    grandes ne portent plus. La transparence et la lumière émise ne se reportent pas."""
    scene = bpy.context.scene
    scene.render.engine, scene.cycles.device, scene.cycles.samples = 'CYCLES', 'CPU', 1
    scene.render.threads_mode, scene.render.threads = 'FIXED', min(8, os.cpu_count() or 1)
    alone(new)
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.003)
    bpy.ops.object.mode_set(mode='OBJECT')

    def surface_of(material):
        return next((n for n in material.node_tree.nodes if n.type == 'BSDF_PRINCIPLED'), None)

    for obj in olds:
        if not any(obj.data.materials):
            plain = bpy.data.materials.new('plain')
            plain.use_nodes = True
            obj.data.materials.clear()
            obj.data.materials.append(plain)
            if obj.data.color_attributes:
                tint = plain.node_tree.nodes.new('ShaderNodeVertexColor')
                tint.layer_name = obj.data.color_attributes[0].name
                plain.node_tree.links.new(tint.outputs[0], surface_of(plain).inputs['Base Color'])

    def show(what: str) -> None:
        """Chaque ancienne matière ne montre plus QUE cette grandeur, sans éclairage."""
        for material in {m for obj in olds for m in obj.data.materials if m and m.node_tree}:
            nodes, links, surface = material.node_tree.nodes, material.node_tree.links, surface_of(material)
            shown = nodes.get('shown') or nodes.new('ShaderNodeEmission')
            shown.name = 'shown'
            for link in list(shown.inputs['Color'].links):
                links.remove(link)
            source = surface.inputs[what] if surface else None
            if source is not None and source.is_linked:
                links.new(source.links[0].from_socket, shown.inputs['Color'])
            else:
                value = 0.5 if source is None else source.default_value
                shown.inputs['Color'].default_value = tuple(value) if hasattr(value, '__len__') else (value,) * 3 + (1,)
            for out in (n for n in nodes if n.type == 'OUTPUT_MATERIAL'):
                links.new(shown.outputs[0], out.inputs['Surface'])

    look = bpy.data.materials.new('remade')
    look.use_nodes = True
    new.data.materials.clear()
    new.data.materials.append(look)
    nodes, links, surface = look.node_tree.nodes, look.node_tree.links, surface_of(look)
    pictures = {}
    for what in ('Normal', 'Base Color', 'Roughness', 'Metallic'):
        image = bpy.data.images.new(what.lower().replace(' ', '_'), PICTURE, PICTURE)
        image.colorspace_settings.name = 'sRGB' if what == 'Base Color' else 'Non-Color'
        node = pictures[what] = nodes.new('ShaderNodeTexImage')
        node.image = image
        nodes.active = node
        if what != 'Normal':
            show(what)
        alone(new)
        for obj in olds:
            obj.select_set(True)
        bpy.ops.object.bake(type='NORMAL' if what == 'Normal' else 'EMIT', use_selected_to_active=True, margin=8,
                            cage_extrusion=size * REACH, max_ray_distance=size * REACH * 2)
        image.pack()
    for what, node in pictures.items():
        out = node.outputs[0]
        if what == 'Normal':
            relief = nodes.new('ShaderNodeNormalMap')
            links.new(out, relief.inputs['Color'])
            out = relief.outputs[0]
        links.new(out, surface.inputs[what])


def remade(most: int, dressed: bool) -> str:
    """Refait l'objet en UNE peau fermée de faces à quatre côtés, régulières, et y reporte son aspect (`dressed`). Rend la
    raison d'un refus, '' sinon : un objet qui bouge (squelette, formes, animation) y perdrait ce qui le fait bouger."""
    olds = shapes()
    if any(o.data.shape_keys or o.find_armature() for o in olds) or bpy.data.actions:
        return 'moves'
    whole = bmesh.new()
    for obj in olds:
        part = obj.data.copy()
        part.transform(obj.matrix_world)
        whole.from_mesh(part)
    truth = bpy.data.objects.new('truth', bpy.data.meshes.new('truth'))
    whole.to_mesh(truth.data)
    whole.free()
    new = bpy.data.objects.new('remade', truth.data.copy())
    for obj in (truth, new):
        bpy.context.scene.collection.objects.link(obj)
    size = max(truth.dimensions)
    if not size:
        return 'not-remade'
    cell = size / CELLS
    alone(new)
    new.data.remesh_voxel_size = cell * 0.7
    bpy.ops.object.voxel_remesh()
    if not new.data.vertices:
        return 'not-remade'
    new.data = skin_of(*solid_of(new.data, cell), cell)
    new.data.remesh_voxel_size = cell
    bpy.ops.object.voxel_remesh()
    shaped(new, 'SMOOTH', factor=0.5, iterations=4)
    new.data.transform(Matrix.Scale(100 / size, 4))      # QuadriFlow échoue sur un objet très petit
    tidy(new.data, 100)
    try:
        done = bpy.ops.object.quadriflow_remesh(target_faces=max(most // 2, 50) if most else QUADS, use_mesh_symmetry=False)
    except RuntimeError:
        done = set()
    if 'FINISHED' not in done or not new.data.polygons:
        return 'not-remade'
    new.data.transform(Matrix.Scale(size / 100, 4))
    close_holes([new])                                   # QuadriFlow en laisse parfois un (VICTOR : 48 arêtes)
    pressed = {'target': truth, 'wrap_method': 'NEAREST_SURFACEPOINT'}
    shaped(new, 'SHRINKWRAP', **pressed)                 # sur la vraie surface, d'où les cubes l'avaient écarté
    shaped(new, 'SMOOTH', factor=0.5, iterations=1)
    shaped(new, 'SHRINKWRAP', **pressed)
    shaped(new, 'SMOOTH', factor=0.1, iterations=1)      # deux points plaqués au même endroit rouvriraient la peau
    bpy.ops.object.shade_smooth()
    if dressed and any(any(o.data.materials) or o.data.color_attributes for o in olds):
        carry_look(olds, new, size)
    for obj in [o for o in bpy.context.scene.objects if o is not new]:
        bpy.data.objects.remove(obj)
    return ''


def is_closed() -> bool:
    """Chaque arête de chaque maillage porte exactement deux faces : un volume, pas une feuille."""
    for obj in shapes():
        shape = welded(obj.data)
        whole = all(len(e.link_faces) == 2 for e in shape.edges)
        shape.free()
        if not whole:
            return False
    return True


def add_collisions() -> int:
    """Pose sur chaque maillage son enveloppe convexe, nommée comme Unreal l'attend (`UCX_<objet>_01`,
    « FBX Static Mesh Pipeline »). Un maillage à squelette n'en reçoit pas : il se heurte par ses os."""
    added = 0
    for obj in shapes():
        if obj.find_armature():
            continue
        shape = bmesh.new()
        shape.from_mesh(obj.data)
        hull = bmesh.ops.convex_hull(shape, input=shape.verts)
        faces = {f for f in hull['geom'] if isinstance(f, bmesh.types.BMFace)}
        bmesh.ops.delete(shape, geom=[f for f in shape.faces if f not in faces], context='FACES')
        bmesh.ops.delete(shape, geom=[v for v in shape.verts if not v.link_faces], context='VERTS')
        mesh = bpy.data.meshes.new(f'UCX_{obj.name}_01')
        shape.to_mesh(mesh)
        shape.free()
        body = bpy.data.objects.new(mesh.name, mesh)
        bpy.context.scene.collection.objects.link(body)
        body.matrix_world = obj.matrix_world
        added += 1
    return added


def prepare(job: dict) -> dict:
    bpy.ops.wm.read_factory_settings(use_empty=True)
    read_object(job['input'], job['input_format'], job.get('input_metres') or 1.0)
    if job.get('neighbours'):
        take_neighbours(job['neighbours'])
    dropped = drop_absent_images()
    if job['output_format'] == 'usdz':
        name_images()
    if not shapes():
        return {'error': 'no-surface'}
    if job.get('neighbours') and job['input_format'] == 'obj' and lies_down():
        move_everything(Matrix.Rotation(-np.pi / 2, 4, 'X'))
    if job.get('close'):
        close_holes()
    if job.get('remake'):
        refused = remade(int(job.get('max_faces') or 0), job['output_format'] in ('glb', 'fbx', 'usdz'))
        if refused:
            return {'error': refused}
    try:
        kept = lighten(int(job['max_faces'])) if job.get('max_faces') and not job.get('remake') else 0
    except TooFew as exc:
        return {'error': 'too-few-faces', 'fewest': exc.args[0]}
    if not shapes():                    # des faces sans étendue : la soudure n'en laisse aucune
        return {'error': 'no-surface'}
    if job.get('ground'):
        low, high = bounds()
        middle = (low + high) / 2
        move_everything(Matrix.Translation((-middle[0], -middle[1], -low[2])))
    low, high = bounds()
    size = high - low
    facts = {'polygons': sum(map(triangles, shapes())), 'closed': is_closed(), 'kept_faces': kept,
             'dropped_images': dropped,
             'size': [round(float(size[i]), 4) for i in (0, 2, 1)]}       # largeur, hauteur, profondeur
    facts['collisions'] = add_collisions() if job.get('collision') else 0
    write_object(job['output'], job['output_format'], job.get('output_units') or 1.0)
    return facts


def main():
    with open(sys.argv[sys.argv.index('--') + 1], encoding='utf-8') as handle:
        job = json.load(handle)
    bound_memory()
    read_inline_only()
    facts = prepare(job)
    with open(job['result'], 'w', encoding='utf-8') as handle:
        json.dump(facts, handle)


main()
