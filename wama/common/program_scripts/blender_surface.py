"""Ce qui se VOIT d'un objet du dehors, en points ou en photos — exécuté DANS le Blender de WAMA.

Lu par `common/utils/object3d` (`outer_surface`, `outer_views`), seul à l'appeler. En points : des rayons tirés de partout vers
l'objet, ce qu'ils touchent en premier ; deux objets se comparent ainsi sur ce qu'on en voit, pas sur ce qu'un fichier cache à
l'intérieur (un moteur, un second maillage). En photos : l'objet, placé par `job['matrix']`, vu de tout autour.
"""
import json
import math
import os
import sys

import bpy
import numpy as np
from mathutils import Matrix, Vector

#: Assez de points pour que deux tirages du MÊME objet se confondent (mesuré le 2026-12-30 : à 1 500 rayons, ils
#: s'écartaient déjà de 0,56 % de la diagonale).
DIRECTIONS, RAYS = 64, 9000
#: Les photos : leur nombre (un tour complet), leur côté, la hauteur de l'appareil en degrés, les rayons par pixel.
VIEWS, SIDE, ABOVE, SAMPLES = 8, 256, 15, 16


def pictures(matrix, middle):
    """L'objet recentré sur `middle` puis placé par `matrix` (sa diagonale y vaut 1), photographié de tout autour : même
    lumière et même cadre pour tous. Fond gris, en RVB."""
    scene, placed = bpy.context.scene, Matrix(matrix) @ Matrix.Translation(-middle)
    for obj in [o for o in scene.objects if o.parent is None]:
        obj.matrix_world = placed @ obj.matrix_world
    scene.render.engine, scene.cycles.device, scene.cycles.samples = 'CYCLES', 'CPU', SAMPLES
    scene.cycles.use_denoising = scene.render.film_transparent = True
    scene.render.resolution_x = scene.render.resolution_y = SIDE
    scene.render.image_settings.color_mode = 'RGBA'
    scene.view_settings.view_transform = 'Standard'
    scene.world = bpy.data.worlds.new('sky')
    scene.world.use_nodes = True
    sky = next(node for node in scene.world.node_tree.nodes if node.type == 'BACKGROUND')
    sky.inputs[0].default_value, sky.inputs[1].default_value = (1, 1, 1, 1), 0.7
    sun = bpy.data.objects.new('sun', bpy.data.lights.new('sun', 'SUN'))
    sun.data.energy, sun.rotation_euler = 2, (0.7, 0.3, 0.4)
    camera = bpy.data.objects.new('camera', bpy.data.cameras.new('camera'))
    camera.data.type, camera.data.ortho_scale = 'ORTHO', 1.0
    for obj in (sun, camera):
        scene.collection.objects.link(obj)
    scene.camera, seen = camera, []
    for number in range(VIEWS):
        turn, rise = 2 * math.pi * number / VIEWS, math.radians(ABOVE)
        towards = Vector((math.sin(turn) * math.cos(rise), -math.cos(turn) * math.cos(rise), math.sin(rise)))
        camera.location, camera.rotation_euler = towards * 3, (-towards).to_track_quat('-Z', 'Y').to_euler()
        scene.render.filepath = os.path.join(os.path.dirname(sys.argv[sys.argv.index('--') + 1]), 'view.png')
        bpy.ops.render.render(write_still=True)
        image = bpy.data.images.load(scene.render.filepath)
        shot = np.array(image.pixels[:], dtype=np.float32).reshape(SIDE, SIDE, 4)[::-1]
        bpy.data.images.remove(image)
        seen.append(shot[..., :3] * shot[..., 3:] + 0.5 * (1 - shot[..., 3:]))
    return (np.clip(seen, 0, 1) * 255).round().astype(np.uint8)


def main():
    with open(sys.argv[sys.argv.index('--') + 1], encoding='utf-8') as handle:
        job = json.load(handle)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=job['input'], disable_bone_shape=True)
    scene = bpy.context.scene
    scene.frame_set(0)
    graph, points = bpy.context.evaluated_depsgraph_get(), []
    for obj in scene.objects:
        if obj.type == 'MESH' and not obj.hide_render:
            seen = obj.evaluated_get(graph)
            points += [seen.matrix_world @ v.co for v in seen.to_mesh().vertices]
    corners = np.array(points)
    low, high = corners.min(0), corners.max(0)
    middle, radius = Vector((low + high) / 2), float(np.linalg.norm(high - low)) / 2
    if job.get('matrix'):
        shots = pictures(job['matrix'], middle)
        np.save(job['output'], shots)
        with open(job['result'], 'w', encoding='utf-8') as handle:
            json.dump({'views': len(shots)}, handle)
        return
    rng, hits = np.random.default_rng(0), []
    for number in range(DIRECTIONS):                       # des directions réparties sur la sphère
        height, turn = 1 - 2 * (number + .5) / DIRECTIONS, number * 2.399963
        flat = math.sqrt(1 - height * height)
        towards = Vector((math.cos(turn) * flat, math.sin(turn) * flat, height))
        side = towards.orthogonal().normalized()
        up = towards.cross(side)
        for right, above in rng.uniform(-1, 1, (RAYS, 2)):
            start = middle + towards * radius * 3 + side * right * radius + up * above * radius
            hit, place, *_rest = scene.ray_cast(graph, start, -towards)
            if hit:
                hits.append(tuple(place))
    np.save(job['output'], np.array(hits, dtype=np.float32) - np.array(middle, dtype=np.float32))
    with open(job['result'], 'w', encoding='utf-8') as handle:
        json.dump({'points': len(hits)}, handle)


main()
