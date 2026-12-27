"""Un personnage 3D complet par MPFB (MakeHuman), exporté en GLB — exécuté DANS le Blender de WAMA.

Lancé par `common/utils/blender_host.BlenderSession.run` (sans écran, réglages jetables, extension `mpfb`
activée), jamais dans le Blender d'une personne. Reçoit un fichier JSON : la RECETTE que compose
`common/backends/mpfb_backend.py` (corps, peau, éléments), le squelette, la sortie. Écrit le GLB et rend
son compte dans `result` (le fichier que l'hôte relit).

Ce que chaque étape corrige a été MESURÉ à l'image le 2026-12-26 (`ROADMAP §17ter`) :
  • le squelette de TalkingHead et l'axe de ses os (`BONE_AXES`) — celui de Mixamo livré par MPFB remontait
    les épaules et n'avait pas d'os pour les yeux, que le moteur d'avatar anime ;
  • des matières OPAQUES, une découpe nette pour cheveux, sourcils et cils — tout en transparence, le
    visage passait derrière les vêtements ;
  • la clarté de la peau plafonnée à celle de l'avatar de référence — les peaux claires brûlaient.
"""
import importlib
import json
import os
import sys

import bpy
import numpy as np
from mathutils import Vector

SERVICES = 'bl_ext.user_default.mpfb.services.'

#: Formes du visage gardées à l'export : les visèmes et les unités ARKit que lit le moteur d'avatar.
FACE_SHAPES = ('viseme_', 'brow', 'cheek', 'eye', 'jaw', 'mouth', 'nose', 'tongue')
#: Matières dont la transparence est une DÉCOUPE ; partout ailleurs elle est retirée.
CUTOUT_KINDS = ('Hair', 'Eyebrows', 'Eyelashes')
CUTOUT_THRESHOLD = 0.4
#: Teinte médiane (sRGB) de la peau de l'avatar de référence de TalkingHead : au-delà, la peau brûle.
REFERENCE_SKIN = (206, 139, 112)
MAX_TEXTURE = 1024

#: Direction de l'axe Z de chaque os en pose A, côté GAUCHE et centre — reprise de l'extension Blender de
#: TalkingHead (`blender/MPFB/talkinghead-addon.py`, `BONE_AXES_DATA_A`, MIT, met4citizen). Le côté droit
#: est le miroir (x opposé) : l'écart avec la table d'origine est inférieur à 0,0001.
BONE_AXES = {
    'Hips': (0, -0.998203, 0.059929), 'Spine': (0, -0.996171, 0.087425),
    'Spine1': (0, -0.987185, 0.159581), 'Spine2': (0, -0.999456, 0.032991),
    'Neck': (0, -0.969599, -0.244701), 'Head': (0, -0.990155, -0.139976),
    'HeadTop_End': (0, -0.999963, 0.008631), 'LeftShoulder': (-0.151138, -0.082852, -0.985034),
    'LeftArm': (-0.815869, -0.021867, -0.577823), 'LeftForeArm': (-0.834663, -0.033902, -0.549716),
    'LeftHand': (-0.871253, -0.240784, -0.427717),
    'LeftHandThumb1': (-0.979576, 0.01469, -0.200537), 'LeftHandThumb2': (-0.990165, 0.050792, -0.130362),
    'LeftHandThumb3': (-0.990548, 0.133887, -0.029803), 'LeftHandThumb4': (-0.982724, 0.143109, -0.117362),
    'LeftHandIndex1': (-0.952265, -0.172639, -0.251768), 'LeftHandIndex2': (-0.997518, 0.069974, 0.00784),
    'LeftHandIndex3': (-0.952339, 0.112914, 0.283375), 'LeftHandIndex4': (-0.981243, 0.138231, 0.134369),
    'LeftHandMiddle1': (-0.95345, -0.167392, -0.250825), 'LeftHandMiddle2': (-0.999991, -0.003639, 0.002207),
    'LeftHandMiddle3': (-0.957252, 0.115679, 0.265117), 'LeftHandMiddle4': (-0.990951, 0.050408, 0.124401),
    'LeftHandRing1': (-0.973135, -0.11216, -0.201068), 'LeftHandRing2': (-0.992599, 0.026764, 0.118453),
    'LeftHandRing3': (-0.982528, 0.021169, 0.184907), 'LeftHandRing4': (-0.988071, 0.017294, 0.153022),
    'LeftHandPinky1': (-0.991241, -0.110026, -0.073046), 'LeftHandPinky2': (-0.995879, -0.021261, 0.088166),
    'LeftHandPinky3': (-0.95455, -0.050898, 0.293674), 'LeftHandPinky4': (-0.977236, -0.023028, 0.210903),
    'LeftUpLeg': (0, -0.998602, -0.052867), 'LeftLeg': (0.004224, -0.991791, -0.127801),
    'LeftFoot': (0.001783, -0.615151, 0.788407), 'LeftToeBase': (0.003772, 0.011869, 0.999922),
    'LeftToe_End': (-0.999999, 0.000551, -0.001637),
}


def service(name):
    return getattr(importlib.import_module(SERVICES + name.lower()), name)


def build(job):
    """Le corps, son squelette, sa peau, ses éléments, les formes de son visage."""
    human = service('HumanService')
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    data = service('LocationService').get_user_data()
    body = human.create_human(macro_detail_dict=job['body'], detailed_helpers=True, extra_vertex_groups=True)
    rig = human.add_custom_rig(body, job['rig'])
    human.set_character_skin(os.path.join(data, job['skin']), body, skin_type='GAMEENGINE')
    for part in job['parts']:
        added = human.add_mhclo_asset(os.path.join(data, part['path']), body, asset_type=part['kind'],
                                      subdiv_levels=0, material_type='GAMEENGINE')
        added['wama_kind'] = part['kind']
    face = service('FaceService')
    face.load_targets(body, load_microsoft_visemes=False, load_meta_visemes=True, load_arkit_faceunits=True)
    face.interpolate_targets(body)
    return body, rig


def bake_body(body):
    """Les réglages du CORPS deviennent sa forme de base ; seules les formes du visage restent."""
    blocks = body.data.shape_keys.key_blocks
    size = len(body.data.vertices) * 3

    def read(block):
        values = np.empty(size, dtype=np.float32)
        block.data.foreach_get('co', values)
        return values

    basis = read(blocks[0])
    shift = np.zeros(size, dtype=np.float32)
    for block in blocks[1:]:
        if not block.name.startswith(FACE_SHAPES) and block.value and not block.mute:
            shift += (read(block) - basis) * block.value
    for block in blocks:
        if block == blocks[0] or block.name.startswith(FACE_SHAPES):
            block.data.foreach_set('co', read(block) + shift)
    body.data.vertices.foreach_set('co', basis + shift)
    for block in list(blocks)[1:]:
        if not block.name.startswith(FACE_SHAPES):
            body.shape_key_remove(block)
    service('ExportService').bake_modifiers_remove_helpers(
        body, bake_masks=True, bake_subdiv=False, remove_helpers=True, also_proxy=False)


def finish_rig(rig):
    """Un os par œil au centre de son globe, et l'axe de chaque os attendu par le moteur d'avatar."""
    eyes = next(o for o in bpy.data.objects if o.get('wama_kind') == 'Eyes')
    to_rig = rig.matrix_world.inverted() @ eyes.matrix_world
    points = [to_rig @ v.co for v in eyes.data.vertices]
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode='EDIT')
    bones = rig.data.edit_bones
    for name, side in (('LeftEye', 1), ('RightEye', -1)):
        if name in bones:
            continue
        mine = [p for p in points if p.x * side > 0]
        centre = sum(mine, Vector()) / len(mine)
        bone = bones.new(name)
        bone.head, bone.tail = centre, centre + Vector((0, -0.02, 0))
        bone.parent, bone.use_deform = bones['Head'], False
    for name, (x, y, z) in BONE_AXES.items():
        for bone, axis in ((name, (x, y, z)), (name.replace('Left', 'Right'), (-x, y, z))):
            if bone in bones:
                bones[bone].align_roll(Vector(axis))
    bpy.ops.object.mode_set(mode='OBJECT')
    rig.name = 'Armature'


def _luminance(rgb):
    return sum(weight * (value / 255) ** 2.2 for weight, value in zip((0.2126, 0.7152, 0.0722), rgb))


def finish_materials(body):
    reference = _luminance(REFERENCE_SKIN)
    for material in body.data.materials:
        for node in (material.node_tree.nodes if material and material.node_tree else ()):
            image = getattr(node, 'image', None)
            if not image or not image.size[0] or image.colorspace_settings.name != 'sRGB':
                continue
            pixels = np.empty(image.size[0] * image.size[1] * 4, dtype=np.float32)
            image.pixels.foreach_get(pixels)
            rgba = pixels.reshape(-1, 4)
            median = _luminance(np.median(rgba[:, :3], axis=0) * 255)
            if median > reference:
                rgba[:, :3] *= (reference / median) ** (1 / 2.2)
                image.pixels.foreach_set(pixels)
                image.pack()
    for image in bpy.data.images:
        if max(image.size) > MAX_TEXTURE:
            ratio = MAX_TEXTURE / max(image.size)
            image.scale(round(image.size[0] * ratio), round(image.size[1] * ratio))
    cutouts = {slot.material for obj in bpy.data.objects if obj.get('wama_kind') in CUTOUT_KINDS
               for slot in obj.material_slots}
    for material in bpy.data.materials:
        tree = material.node_tree
        for node in (list(tree.nodes) if tree else ()):
            if node.type != 'BSDF_PRINCIPLED':
                continue
            alpha = node.inputs['Alpha']
            source = alpha.links[0].from_socket if alpha.is_linked else None
            if source:
                tree.links.remove(alpha.links[0])
            alpha.default_value = 1
            if source and material in cutouts:
                step = tree.nodes.new('ShaderNodeMath')
                step.operation, step.inputs[1].default_value = 'GREATER_THAN', CUTOUT_THRESHOLD
                tree.links.new(source, step.inputs[0])
                tree.links.new(step.outputs[0], alpha)


def main():
    with open(sys.argv[sys.argv.index('--') + 1], encoding='utf-8') as handle:
        job = json.load(handle)
    if job['body']['age'] < 0.5 or not any(part['kind'] == 'Clothes' for part in job['parts']):
        raise ValueError('un personnage est adulte et habillé')
    body, rig = build(job)
    bake_body(body)
    finish_rig(rig)
    finish_materials(body)
    bpy.ops.export_scene.gltf(filepath=job['output'], export_format='GLB', export_yup=True, export_morph=True,
                              export_morph_normal=False, export_skins=True, export_animations=False,
                              export_apply=False, export_image_format='JPEG')
    shapes = [k.name for k in body.data.shape_keys.key_blocks][1:]
    with open(job['result'], 'w', encoding='utf-8') as handle:
        json.dump({'shapes': len(shapes), 'bones': len(rig.data.bones),
                   'meshes': sum(o.type == 'MESH' for o in bpy.data.objects)}, handle)


main()
