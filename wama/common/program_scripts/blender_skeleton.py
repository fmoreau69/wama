"""Lit la forme d'un objet 3D, ou y pose un squelette calculé ailleurs — exécuté DANS le Blender de WAMA.

Lu par `common/utils/object3d` (`read_shape`, `write_skeleton`), seul à l'appeler. Les deux temps lisent le MÊME fichier,
donc les sommets y sont dans le même ordre : c'est ce qui permet de leur rendre leurs poids. Repère de Blender : mètres,
hauteur en Z.
"""
import json
import sys

import bpy
import numpy as np
from mathutils import Vector

#: Un os sans enfant prolonge son parent de cette part de sa longueur ; un os plus court que cette part de l'objet n'en est
#: pas un pour Blender, qui l'efface.
BEYOND, SHORTEST = 0.5, 0.002


def meshes():
    """Les maillages de la scène, toujours dans le même ordre, sommets ramenés dans le repère du monde."""
    found = sorted((o for o in bpy.context.scene.objects if o.type == 'MESH' and o.data.vertices), key=lambda o: o.name)
    worlds = [obj.matrix_world.copy() for obj in found]
    for obj, world in zip(found, worlds):
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        obj.parent = None
        obj.data.transform(world, shape_keys=True)
        if world.determinant() < 0:
            obj.data.flip_normals()
        obj.matrix_world.identity()
    return found


def shape(found):
    vertices, faces, before = [], [], 0
    for obj in found:
        points = np.empty(len(obj.data.vertices) * 3, np.float32)
        obj.data.vertices.foreach_get('co', points)
        obj.data.calc_loop_triangles()
        corners = np.empty(len(obj.data.loop_triangles) * 3, np.int32)
        obj.data.loop_triangles.foreach_get('vertices', corners)
        vertices.append(points.reshape(-1, 3))
        faces.append(corners.reshape(-1, 3) + before)
        before += len(vertices[-1])
    return np.concatenate(vertices), np.concatenate(faces)


def tails(joints, parents, shortest):
    """Le bout de chaque os : le milieu de ses enfants, sinon le prolongement de son parent."""
    ends = np.empty_like(joints)
    for bone in range(len(joints)):
        children = joints[parents == bone]
        ends[bone] = children.mean(0) if len(children) else joints[bone]
        if np.linalg.norm(ends[bone] - joints[bone]) < shortest:
            before = parents[bone]
            along = (joints[bone] - joints[before]) * BEYOND if before >= 0 else np.zeros(3)
            ends[bone] = joints[bone] + (along if np.linalg.norm(along) >= shortest else (0, 0, 5 * shortest))
    return ends


def lay_bones(found, given):
    joints, parents, names = given['joints'].astype(float), given['parents'], [str(name) for name in given['names']]
    bones, weights = given['bones'], given['weights']
    size = float(np.linalg.norm(np.ptp(shape(found)[0], axis=0)))
    armature = bpy.data.objects.new('Skeleton', bpy.data.armatures.new('Skeleton'))
    bpy.context.scene.collection.objects.link(armature)
    bpy.context.view_layer.objects.active = armature
    bpy.ops.object.mode_set(mode='EDIT')
    made = []
    for name, head, tail in zip(names, joints, tails(joints, parents, SHORTEST * size)):
        bone = armature.data.edit_bones.new(name)
        bone.head, bone.tail = Vector(head), Vector(tail)
        made.append(bone)
    for bone, before in zip(made, parents):
        if before >= 0:
            bone.parent = made[before]
    names = [bone.name for bone in made]
    bpy.ops.object.mode_set(mode='OBJECT')
    first = 0
    for obj in found:
        count = len(obj.data.vertices)
        own_bones, own_weights = bones[first:first + count], weights[first:first + count]
        first += count
        obj.vertex_groups.clear()
        for number in np.unique(own_bones[own_weights > 0]):
            group = obj.vertex_groups.new(name=names[number])
            rows, slots = np.nonzero((own_bones == number) & (own_weights > 0))
            for row, slot in zip(rows.tolist(), slots.tolist()):
                group.add((row,), float(own_weights[row, slot]), 'REPLACE')
        obj.parent = armature
        obj.modifiers.new('Skeleton', 'ARMATURE').object = armature
    return len(names)


def main():
    with open(sys.argv[sys.argv.index('--') + 1], encoding='utf-8') as handle:
        job = json.load(handle)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=job['input'], disable_bone_shape=True)
    facts = {}
    if any(obj.type == 'ARMATURE' for obj in bpy.context.scene.objects) or bpy.data.actions:
        facts['error'] = 'moves'
    else:
        found = meshes()
        if not found:
            facts['error'] = 'no-surface'
        elif job.get('arrays'):
            facts['bones'] = lay_bones(found, np.load(job['arrays'], allow_pickle=False))
            bpy.ops.export_scene.gltf(filepath=job['output'], export_format='GLB', export_yup=True)
        else:
            vertices, faces = shape(found)
            np.savez(job['output'], vertices=vertices, faces=faces)
            facts['points'] = len(vertices)
    with open(job['result'], 'w', encoding='utf-8') as handle:
        json.dump(facts, handle)


main()
