"""Une MATIÈRE 3D — un jeu d'images rangé en UN fichier (`ROADMAP §17ter.1`, nature `material`).

Une matière se publie en archive d'images, une par CARTE (couleur, normales, rugosité, métal…), nommées par
convention : `Wood049_1K-JPG_Color.jpg` chez ambientCG, `brick_wall_diff_1k.jpg` chez Poly Haven. WAMA la range en
`.glb` : le format décrit une matière en toutes lettres (glTF 2.0, « metallic-roughness »), Blender, Unreal et la
visionneuse de WAMA le lisent, et la sphère qui la porte la montre. Lecture et écriture PURES : ni Django, ni
Blender, rien d'extrait sur le disque.
"""
from __future__ import annotations

import io
import json
import re
import struct
import zipfile
from pathlib import PurePosixPath

#: Les cartes, et les mots qui les nomment en fin de nom. L'ordre est celui de l'affichage.
MAPS = {
    'color': ('color', 'colour', 'basecolor', 'albedo', 'diffuse', 'diff', 'col'),
    'normal': ('normalgl', 'normal', 'nor', 'nrm', 'normaldx'),
    'roughness': ('roughness', 'rough'),
    'metalness': ('metalness', 'metallic', 'metal'),
    'occlusion': ('ambientocclusion', 'occlusion', 'ao'),
    'height': ('displacement', 'height', 'disp', 'bump'),
    'opacity': ('opacity', 'alpha', 'mask'),
    'emission': ('emission', 'emissive', 'emit'),
}
#: Occlusion, rugosité et métal rangés dans les trois couleurs d'une seule image (Poly Haven, Unreal).
PACKED = ('arm', 'orm')
_KIND_OF = {word: kind for kind, words in MAPS.items() for word in words}

IMAGE_SUFFIXES = ('.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.bmp')
#: Bornes de lecture : l'archive est déposée par n'importe qui, et chaque carte se décode en mémoire.
MOST_MEMBERS, MOST_BYTES, MOST_SIDE = 200, 400 * 1024 * 1024, 8192
#: Marque de la sphère de présentation dans le fichier : ce qu'elle porte est la matière, pas un objet.
MARK = 'wama_material'


class MaterialError(ValueError):
    """L'archive n'est pas une matière lisible ; le message se montre tel quel."""


def map_of(filename: str) -> tuple[str, bool]:
    """`(carte, normales à la manière de DirectX)` que dit un nom de fichier — `('', False)` s'il n'en dit
    aucune. Lue de la FIN : la définition et le format suivent souvent la carte (`_diff_1k`, `_1K-JPG_Color`),
    et le nom de la matière vient devant (`metal_plate_nor_gl_2k` est une carte de normales)."""
    words = [w for w in re.split(r'[^a-z0-9]+', re.sub(r'(?<=[a-z0-9])(?=[A-Z][a-z])', '_',
                                                       PurePosixPath(filename).stem).lower()) if w]
    for at in range(len(words) - 1, -1, -1):
        for size in (2, 1):                                  # « base color », « ambient occlusion »
            said = ''.join(words[max(0, at - size + 1):at + 1])
            if said in PACKED:
                return 'packed', False
            if said in _KIND_OF:
                after = words[at + 1:at + 2]
                return _KIND_OF[said], said == 'normaldx' or (_KIND_OF[said] == 'normal' and after == ['dx'])
    return '', False


def _read_maps(source) -> dict:
    """Les cartes de l'archive, `{carte: (image, normales DirectX, nom)}`, jamais extraites sur le disque."""
    from PIL import Image
    try:
        archive = zipfile.ZipFile(source)
    except (zipfile.BadZipFile, OSError) as exc:
        raise MaterialError("Cette archive .zip est illisible.") from exc
    found, unread = {}, []
    with archive:
        members = [m for m in archive.infolist() if not m.is_dir()]
        if len(members) > MOST_MEMBERS:
            raise MaterialError(f"Une matière tient en quelques images : cette archive a {len(members)} fichiers.")
        budget = MOST_BYTES
        for member in members:
            name = PurePosixPath(member.filename.replace('\\', '/'))
            kind, directx = map_of(name.name)
            if not kind or name.name.startswith('.') or '__MACOSX' in name.parts:
                continue
            if name.suffix.lower() not in IMAGE_SUFFIXES:
                if name.suffix.lower() in ('.exr', '.hdr'):
                    unread.append(name.name)
                continue
            if kind in found and not (found[kind][1] and not directx):    # la première, sauf GL après DX
                continue
            if member.file_size > budget:
                raise MaterialError(f"Cette matière dépasse {MOST_BYTES >> 20} Mo une fois ouverte.")
            try:
                with archive.open(member) as handle:
                    data = handle.read(budget + 1)                # la taille ANNONCÉE peut mentir
                if len(data) > budget:
                    raise MaterialError(f"Cette matière dépasse {MOST_BYTES >> 20} Mo une fois ouverte.")
                budget -= len(data)
                image = Image.open(io.BytesIO(data))
                if max(image.size) > MOST_SIDE:
                    raise MaterialError(f"« {name.name} » mesure {image.width} × {image.height} pixels : "
                                        f"{MOST_SIDE} de côté au plus.")
                image.load()
            except MaterialError:
                raise
            except Exception as exc:
                raise MaterialError(f"« {name.name} » est illisible dans cette archive.") from exc
            found[kind] = (image, directx, name.stem)
    if 'color' not in found:
        also = f" Images non lues (format .exr ou .hdr) : {', '.join(unread[:4])}." if unread else ''
        raise MaterialError("Aucune image de couleur dans cette archive : une matière a au moins un fichier dont "
                            f"le nom finit par « Color », « BaseColor » ou « Diffuse ».{also}")
    return found


def _gray(image, size):
    """Une carte en niveaux de gris 8 bits, à la taille demandée (une hauteur ou une rugosité 16 bits comprise)."""
    import numpy as np
    from PIL import Image
    if image.mode.startswith('I') or image.mode == 'F':
        values = np.asarray(image, dtype='float32')
        top = 65535.0 if values.max() > 255 else (255.0 if values.max() > 1 else 1.0)
        image = Image.fromarray((np.clip(values / top, 0, 1) * 255).astype('uint8'))
    image = image.convert('L')
    return image if image.size == size else image.resize(size, Image.LANCZOS)


def _encoded(image, lossless: bool) -> tuple[bytes, str]:
    out = io.BytesIO()
    if lossless:
        image.save(out, 'PNG')
        return out.getvalue(), 'image/png'
    image.convert('RGB').save(out, 'JPEG', quality=94, subsampling=0)
    return out.getvalue(), 'image/jpeg'


def _sphere(rings: int = 32, sectors: int = 64):
    """La sphère de présentation (rayon 0,5 m) : positions, normales, coordonnées d'image, triangles."""
    import numpy as np
    v, u = np.meshgrid(np.linspace(0, 1, rings + 1), np.linspace(0, 1, sectors + 1), indexing='ij')
    polar, turn = v * np.pi, u * 2 * np.pi
    normals = np.stack([-np.cos(turn) * np.sin(polar), np.cos(polar), np.sin(turn) * np.sin(polar)],
                       axis=-1).reshape(-1, 3).astype('float32')
    # Deux fois plus large que haute : la carte s'y pose deux fois en tour, sans s'étirer.
    coords = np.stack([u * 2, v], axis=-1).reshape(-1, 2).astype('float32')
    first = (np.arange(rings)[:, None] * (sectors + 1) + np.arange(sectors)[None, :]).ravel()
    below = first + sectors + 1
    # Aux pôles, un triangle sur deux est plat : ses deux sommets se confondent.
    faces = np.concatenate([np.stack([first, below, first + 1], axis=-1)[sectors:],
                            np.stack([first + 1, below, below + 1], axis=-1)[:-sectors]]).astype('uint32')
    return normals * 0.5, normals, coords, faces.ravel()


def pack_material(source, target) -> None:
    """Range l'archive d'images `source` (.zip) en une matière glTF `target` (.glb). Lève `MaterialError`.

    Le format range la rugosité dans le vert et le métal dans le bleu d'une seule image, l'occlusion dans son
    rouge ; des normales à la manière de DirectX y ont leur vert retourné. La hauteur n'a pas de place dans le
    format : son image est gardée dans le fichier, sous son nom."""
    import numpy as np
    from PIL import Image
    maps = _read_maps(source)
    packed = maps.pop('packed', (None,))[0]
    if packed is not None:
        for kind, band in zip(('occlusion', 'roughness', 'metalness'), packed.convert('RGB').split()):
            maps.setdefault(kind, (band,))
    color, name = maps['color'][0].convert('RGB'), maps['color'][2]
    images, extras = [], {MARK: {'maps': [k for k in MAPS if k in maps], 'definition': list(color.size)}}

    def add(kind, image, lossless):
        data, mime = _encoded(image, lossless)
        images.append((kind, data, mime))
        return {'index': len(images) - 1}

    surface, material = {}, {'name': name, 'pbrMetallicRoughness': None, 'extras': extras}
    if 'opacity' in maps:
        color = Image.merge('RGBA', (*color.split(), _gray(maps['opacity'][0], color.size)))
        material.update(alphaMode='MASK', doubleSided=True)
    surface['baseColorTexture'] = add('color', color, color.mode == 'RGBA')
    told = [k for k in ('occlusion', 'roughness', 'metalness') if k in maps]
    if told:
        size = maps[told[0]][0].size
        bands = [_gray(maps[k][0], size) if k in maps else Image.new('L', size, 255)
                 for k in ('occlusion', 'roughness', 'metalness')]
        index = add('occlusion-roughness-metalness', Image.merge('RGB', bands), True)
        if 'roughness' in maps or 'metalness' in maps:
            surface['metallicRoughnessTexture'] = index
        if 'occlusion' in maps:
            material['occlusionTexture'] = index
    surface['roughnessFactor'] = 1.0
    # Une matière qui ne parle pas de métal n'en est pas : le défaut du format (1) la rendrait noire.
    surface['metallicFactor'] = 1.0 if 'metalness' in maps else 0.0
    material['pbrMetallicRoughness'] = surface
    if 'normal' in maps:
        image, directx = maps['normal'][:2]
        bands = list(image.convert('RGB').split())
        if directx:
            bands[1] = Image.fromarray(255 - np.asarray(bands[1]))
        material['normalTexture'] = add('normal', Image.merge('RGB', bands), True)
    if 'emission' in maps:
        material.update(emissiveTexture=add('emission', maps['emission'][0], False), emissiveFactor=[1, 1, 1])
    if 'height' in maps:
        extras[MARK]['height_image'] = add('height', _gray(maps['height'][0], maps['height'][0].size), True)['index']
    _write(target, name, material, images)


def _write(target, name, material, images) -> None:
    positions, normals, coords, faces = _sphere()
    blob, views = bytearray(), []

    def view(data: bytes, **said):
        blob.extend(b'\0' * (-len(blob) % 4))
        views.append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(data), **said})
        blob.extend(data)
        return len(views) - 1

    accessors = [
        {'bufferView': view(positions.tobytes(), target=34962), 'componentType': 5126, 'count': len(positions),
         'type': 'VEC3', 'min': positions.min(0).tolist(), 'max': positions.max(0).tolist()},
        {'bufferView': view(normals.tobytes(), target=34962), 'componentType': 5126, 'count': len(normals),
         'type': 'VEC3'},
        {'bufferView': view(coords.tobytes(), target=34962), 'componentType': 5126, 'count': len(coords),
         'type': 'VEC2'},
        {'bufferView': view(faces.tobytes(), target=34963), 'componentType': 5125, 'count': len(faces),
         'type': 'SCALAR'}]
    document = {
        'asset': {'version': '2.0', 'generator': 'WAMA'}, 'scene': 0, 'scenes': [{'nodes': [0]}],
        'nodes': [{'mesh': 0, 'name': name}],
        'meshes': [{'name': name, 'primitives': [
            {'attributes': {'POSITION': 0, 'NORMAL': 1, 'TEXCOORD_0': 2}, 'indices': 3, 'material': 0}]}],
        'materials': [material], 'accessors': accessors,
        'samplers': [{'wrapS': 10497, 'wrapT': 10497}],
        'images': [{'name': kind, 'mimeType': mime, 'bufferView': view(data)} for kind, data, mime in images],
        'textures': [{'source': i, 'sampler': 0} for i in range(len(images))]}
    document['bufferViews'] = views
    blob.extend(b'\0' * (-len(blob) % 4))
    document['buffers'] = [{'byteLength': len(blob)}]
    text = json.dumps(document, ensure_ascii=False).encode('utf-8')
    text += b' ' * (-len(text) % 4)
    with open(target, 'wb') as out:
        out.write(struct.pack('<4sII', b'glTF', 2, 12 + 8 + len(text) + 8 + len(blob)))
        out.write(struct.pack('<I4s', len(text), b'JSON') + text)
        out.write(struct.pack('<I4s', len(blob), b'BIN\0') + bytes(blob))


def material_facts(path) -> dict:
    """Les attributs de la nature `material`, lus du fichier : ses cartes et sa définition. `{}` quand le fichier
    ne porte pas une matière rangée par WAMA — un objet 3D, qui a sa nature."""
    from .media_probe import _gltf_document
    document = _gltf_document(str(path))
    try:
        said = document['materials'][0]['extras'][MARK]
        maps = [k for k in MAPS if k in said['maps']]
        width, height = (int(v) for v in said['definition'])
    except (KeyError, IndexError, TypeError, ValueError):
        return {}
    return {'maps': maps, 'definition': f'{width} × {height}'} if maps and 0 < width and 0 < height else {}
