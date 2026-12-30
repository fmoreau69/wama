"""
WAMA Converter — Object 3D Backend

Un objet 3D vers un autre format, remis en état au passage (unité, faces, sol, trous, collision).

    Input  : glb, gltf, fbx, obj, stl, ply
    Output : glb, fbx, obj, stl, ply, usdz

Tout le travail est la mise en état COMMUNE (`common/utils/object3d.prepare_object`, le Blender de
WAMA) : ce module ne fait que lui passer les réglages de la card.
"""

from wama.common.utils.object3d import prepare_object, said_of


def convert_object3d(input_path: str, output_path: str, output_format: str,
                     options: dict = None, progress_callback=None) -> str:
    """Convertit un objet 3D ; rend ce qui a été fait et mesuré, dit dans la console de l'élément."""
    options = options or {}
    return said_of(prepare_object(
        input_path, output_path, output_format,
        unit=options.get('object_unit') or '',
        max_faces=options.get('object_max_faces') or 0,
        ground=bool(options.get('object_ground')),
        close=bool(options.get('object_close')),
        remake=bool(options.get('object_remake')),
        collision=bool(options.get('object_collision')) and output_format == 'fbx'))
