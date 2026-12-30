"""La MISE EN ÉTAT d'un objet 3D — un geste commun et déterministe (`ROADMAP §17ter.1`, le socle).

Lire, ramener au mètre, fermer, alléger, poser au sol, joindre une forme de collision, écrire au format
demandé : la même suite pour qui convertit, fabrique, simule ou imprime. Elle se joue dans le Blender de
WAMA (`blender_host`), un passage par objet, et rend ce qui a été MESURÉ de l'objet écrit.
"""
from __future__ import annotations

import io
import re
import shutil
import zipfile
from pathlib import Path, PurePosixPath

SCRIPT = Path(__file__).resolve().parent.parent / 'program_scripts' / 'blender_prepare.py'

#: Ce que la mise en état lit et écrit. Le DAE n'a plus de lecteur dans Blender 5 ; l'USD s'écrit et ne se
#: LIT pas : il peut désigner d'autres fichiers du serveur.
READ_FORMATS = ('glb', 'gltf', 'fbx', 'obj', 'stl', 'ply')
WRITTEN_FORMATS = ('glb', 'fbx', 'obj', 'stl', 'ply', 'usdz')

#: Mètres par unité, pour les formats qui ne disent PAS la leur : la lecture que WAMA en fait quand la
#: personne ne la précise pas, et celle qu'il écrit. STL : l'usage de la CAO et de l'impression.
UNIT_METRES = {'mm': 0.001, 'cm': 0.01, 'm': 1.0, 'in': 0.0254}
USUAL_UNIT = {'stl': 'mm', 'obj': 'm', 'ply': 'm'}

#: Une ARCHIVE (2026-12-29) : un objet et les images rangées à côté de lui, comme les médiathèques les publient. Le
#: premier format présent l'emporte : un FBX dit son unité, un OBJ non.
ARCHIVE = 'zip'
ARCHIVE_ORDER = ('glb', 'fbx', 'obj', 'stl', 'ply')
#: Bornes de lecture d'une archive : elle vient de n'importe qui, et la taille qu'elle annonce peut mentir.
MOST_MEMBERS, MOST_BYTES = 300, 512 * 1024 * 1024
#: Une ligne d'OBJ, et sa matière entière : des octets, jamais des Mo. Une ligne sans fin entrerait d'un bloc en
#: mémoire AVANT d'être comptée (900 Mo dans un zip de 1 Mo), une matière sans fin occuperait le serveur (2026-12-29).
MOST_LINE, MOST_MATERIAL = 1 << 20, 1 << 20
NEIGHBOUR_IMAGES = ('.jpg', '.jpeg', '.png', '.webp', '.tif', '.tiff', '.bmp', '.tga')

_NO_SURFACE = ("Cet objet n'a pas de surface : un nuage de points ou des gaussiennes ne se convertissent pas "
               "en objet qu'on heurte, imprime ou anime.")


class Object3dError(ValueError):
    """L'objet ne peut pas être mis en état ; le message se montre tel quel."""


def _inline(uri) -> bool:
    """Le contenu est-il DANS l'adresse ? La condition exacte de l'importateur de Blender (`load_uri`) :
    `data:` sans `;base64,` y est lu comme un CHEMIN, et `data:/../../x` désigne un fichier du serveur."""
    return isinstance(uri, str) and uri.startswith('data:') and ';base64,' in uri


def _linked_files(document) -> bool:
    left = [document]                       # une pile : un fichier s'imbrique plus que Python ne s'appelle
    while left:
        node = left.pop()
        if isinstance(node, dict):
            if 'uri' in node and not _inline(node['uri']):
                return True
            left += [value for key, value in node.items() if key != 'uri']
        elif isinstance(node, list):
            left += node
    return False


def _lines_of(handle):
    """Les lignes d'un OBJ. Lève `Object3dError` pour une ligne qui dépasse `MOST_LINE` : la couper laisserait
    passer un `mtllib` à cheval sur deux morceaux."""
    while line := handle.readline(MOST_LINE):
        if len(line) == MOST_LINE and not line.endswith(b'\n'):
            raise Object3dError("Ce fichier .obj n'est pas un objet lisible : une de ses lignes est démesurée.")
        yield line


def _without_library(lines):
    """Ces lignes, sauf celles qui désignent une bibliothèque de matières."""
    return (line for line in lines if not line.lstrip(bytes(range(33))).lower().startswith(b'mtllib'))


def _named_beside(line: str) -> str:
    """Une ligne de matière, l'image qu'elle désigne ramenée à son nom seul (`map_Kd -s 1 1 1 C:\\maps\\bois.jpg`).
    Des mots comptés un à un : l'expression régulière d'avant relisait la suite à chaque blanc (52 s pour 40 Ko)."""
    words = line.split()
    if len(words) < 2 or not re.fullmatch(r'map_\w+|bump|disp|decal|refl|norm', words[0], re.IGNORECASE):
        return line
    at = 1
    while at < len(words) - 1 and re.fullmatch(r'-\w+', words[at]):
        at += 1
        while at < len(words) - 1 and re.fullmatch(r'[-\d.]+', words[at]):
            at += 1
    return ' '.join([*words[:at], _plain_name(line.split(None, at)[at].strip())])


def _copy_alone(source: Path, alone: Path) -> None:
    """Copie l'objet dans son dossier. Un OBJ y perd ses `mtllib` : un fichier voisin n'est jamais déposé
    avec lui, et l'adresse, libre, ferait ouvrir n'importe quoi au serveur."""
    if alone.suffix != '.obj':
        shutil.copyfile(source, alone)
        return
    with open(source, 'rb') as read, open(alone, 'wb') as written:
        written.writelines(_without_library(_lines_of(read)))


def _plain_name(name: str) -> str:
    """Le nom seul, sans dossier : celui d'un fichier d'archive, ou celui qu'une matière écrit (`C:\\maps\\bois.jpg`)."""
    return PurePosixPath(name.replace('\\', '/')).name


def _unpack(archive_path: Path, folder: Path) -> tuple[Path, str]:
    """Pose dans `folder` UN modèle de l'archive, sa matière et les images : à plat, sous leur nom seul. Rend
    `(modèle, format)`. Le reste de l'archive n'est jamais extrait."""
    try:
        archive = zipfile.ZipFile(archive_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise Object3dError('Cette archive .zip est illisible.') from exc
    with archive:
        members = [m for m in archive.infolist() if not m.is_dir() and '__MACOSX' not in m.filename]
        if len(members) > MOST_MEMBERS:
            raise Object3dError(f"Cette archive a {len(members)} fichiers : {MOST_MEMBERS} au plus pour un objet.")
        by_format = {}
        for member in members:
            by_format.setdefault(PurePosixPath(member.filename).suffix.lower().lstrip('.'), []).append(member)
        fmt = next((f for f in ARCHIVE_ORDER if f in by_format), '')
        if not fmt:
            raise Object3dError(f"Aucun objet 3D lisible dans cette archive. Formats lus : {', '.join(ARCHIVE_ORDER)}.")
        if len(by_format[fmt]) > 1:
            raise Object3dError(f"Cette archive contient {len(by_format[fmt])} objets .{fmt} : en déposer un à la fois.")
        budget = MOST_BYTES

        def counted(blocks):
            nonlocal budget
            for block in blocks:
                budget -= len(block)
                if budget < 0:
                    raise Object3dError(f"Cette archive dépasse {MOST_BYTES >> 20} Mo une fois ouverte.")
                yield block

        def blocks_of(member):
            with archive.open(member) as handle:
                yield from counted(iter(lambda: handle.read(1 << 20), b''))

        model, materials = folder / f'source.{fmt}', by_format.get('mtl', []) if fmt == 'obj' else []
        try:
            with open(model, 'wb') as written:
                if materials:                                # la matière d'à côté, et elle seule
                    written.write(b'mtllib source.mtl\n')
                if fmt == 'obj':
                    with archive.open(by_format[fmt][0]) as packed, io.BufferedReader(packed, 1 << 20) as handle:
                        written.writelines(_without_library(counted(_lines_of(handle))))   # comptées, puis écartées
                else:
                    written.writelines(blocks_of(by_format[fmt][0]))
            for member in materials[:1]:
                with archive.open(member) as handle:
                    text = handle.read(MOST_MATERIAL + 1)
                if len(text) > MOST_MATERIAL:
                    raise Object3dError("La matière (.mtl) de cette archive est démesurée.")
                (folder / 'source.mtl').write_text('\n'.join(
                    _named_beside(line) for line in text.decode('utf-8', 'replace').splitlines()), encoding='utf-8')
            for member in members:
                name = _plain_name(member.filename)
                if PurePosixPath(name).suffix.lower() in NEIGHBOUR_IMAGES and not (folder / name).exists():
                    with open(folder / name, 'wb') as written:
                        written.writelines(blocks_of(member))
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, OSError) as exc:   # chiffrée, abîmée, nom impossible
            raise Object3dError('Cette archive .zip est illisible (abîmée ou protégée).') from exc
    return model, fmt


def _checked(path: str, fmt: str) -> None:
    """Ce qui se refuse AVANT d'ouvrir Blender. Un glTF qui DÉSIGNE d'autres fichiers est refusé : leur
    adresse est libre, et leur contenu entrerait dans la sortie."""
    from .media_probe import DOCUMENT_VALUES_OF_A_TASK, GEOMETRY_TEXT_LIMIT, _gltf_document, probe_object3d
    if fmt not in READ_FORMATS:
        raise Object3dError(f"Un objet .{fmt} ne se lit pas ici. Formats lus : {', '.join(READ_FORMATS)}.")
    if fmt in ('glb', 'gltf'):
        document = _gltf_document(path, DOCUMENT_VALUES_OF_A_TASK)
        if document is None:
            raise Object3dError('Ce fichier glTF est illisible, ou sa description est trop longue : '
                                f'{GEOMETRY_TEXT_LIMIT >> 20} Mo et {DOCUMENT_VALUES_OF_A_TASK // 10 ** 6} millions '
                                'de valeurs au plus (un .gltf qui contient ses textures se dépose en .glb).')
        if _linked_files(document):
            raise Object3dError('Ce glTF désigne des fichiers rangés à côté de lui (textures, géométrie) : '
                                'déposer un .glb, qui les contient.')
    facts = probe_object3d(path)
    if not facts:
        raise Object3dError('Ce fichier 3D est illisible.')
    if facts['attributes'].get('geometry') in ('points', 'gaussians'):
        raise Object3dError(_NO_SURFACE)


#: Pourquoi un maillage ne se refait pas (`blender_prepare.remade`), dit à l'utilisateur.
_NOT_REMADE = {
    'moves': "Le maillage de cet objet ne se refait pas : il porte un squelette, des formes ou une animation, qui y seraient "
             "perdus.",
    'not-remade': "Le maillage de cet objet n'a pas pu être refait : sa forme est trop fine ou trop morcelée. Il se convertit "
                  "sans cette option.",
}


def prepare_object(input_path, output_path, output_format: str = '', *, unit: str = '', max_faces: int = 0,
                   ground: bool = False, close: bool = False, collision: bool = False, remake: bool = False,
                   timeout: int = 600) -> dict:
    """Met `input_path` en état et l'écrit dans `output_path`. Une archive (`ARCHIVE`) est lue avec les images
    rangées à côté de l'objet, et un OBJ couché y est remis debout (`blender_prepare.lies_down`).

    `unit` : l'unité d'un fichier qui ne dit pas la sienne ('' : celle d'usage). `max_faces` : allège à ce
    nombre de faces environ (les maillages à formes, un visage, sont laissés entiers). `ground` : posé au
    sol, centré. `close` : trous bouchés. `collision` : une enveloppe convexe par maillage, au nom
    qu'attend Unreal. `remake` : le maillage refait en une peau fermée de faces à quatre côtés (`max_faces` en dit alors le
    nombre), l'aspect reporté dessus ; l'intérieur de l'objet n'y est plus.

    Rend `{polygons, closed, size (mètres : largeur, hauteur, profondeur), unit (de la sortie, '' si le
    format dit la sienne), kept_faces, dropped_images, collisions}`. Lève `Object3dError` (à montrer) ou
    `BlenderError`."""
    from .blender_host import blender_session
    source, target = Path(input_path), Path(output_path)
    read = source.suffix.lower().lstrip('.')
    written = (output_format or target.suffix.lstrip('.')).lower()
    if written not in WRITTEN_FORMATS:
        raise Object3dError(f"Un objet 3D ne s'écrit pas en .{written}. "
                            f"Formats : {', '.join(WRITTEN_FORMATS)}.")
    packed = read == ARCHIVE
    if not packed:
        _checked(str(source), read)
    out_unit = USUAL_UNIT.get(written, '')
    with blender_session() as session:
        folder = session.folder / 'object'                   # seul avec lui-même : rien à côté à lire
        folder.mkdir()
        if packed:
            alone, read = _unpack(source, folder)
            _checked(str(alone), read)
        else:
            alone = folder / f'source.{read}'
            _copy_alone(source, alone)
        said, made = unit if unit in UNIT_METRES else USUAL_UNIT.get(read, 'm'), session.folder / f'object.{written}'
        facts = session.run(SCRIPT, {
            'input': str(alone), 'input_format': read, 'input_metres': UNIT_METRES[said],
            'neighbours': str(folder) if packed else '',
            'output': str(made), 'output_format': written,
            'output_units': 1 / UNIT_METRES[out_unit] if out_unit else 1.0,
            'max_faces': int(max_faces or 0), 'ground': bool(ground), 'close': bool(close),
            'collision': bool(collision), 'remake': bool(remake)}, timeout=timeout)
        if facts.get('error') == 'too-few-faces':
            raise Object3dError(f"Cet objet ne s'allège pas à {max_faces} faces : son corps ou son visage porte "
                                f"des formes animées, qu'on garde entières. Au moins {str(facts.get('fewest'))[:12]}.")
        if facts.get('error') in _NOT_REMADE:
            raise Object3dError(_NOT_REMADE[facts['error']])
        if facts.get('error'):
            raise Object3dError(_NO_SURFACE)
        facts = _told(facts)
        session.take(made.name, target)
    return {**facts, 'unit': out_unit}


def outer_surface(input_path, output_path, timeout: int = 300) -> int:
    """Écrit dans `output_path` (.npy) les points de la surface d'un GLB qui se VOIT du dehors, centrée, hauteur en Z.
    Rend leur nombre. C'est ce que le banc des objets recale (`object_bench`)."""
    return int(_played('blender_surface.py', input_path, output_path, timeout).get('points') or 0)


def outer_views(input_path, output_path, matrix, timeout: int = 300) -> int:
    """Écrit dans `output_path` (.npy) les photos d'un GLB vu de tout autour (N × côté × côté × RVB), l'objet centré puis
    placé par `matrix` (4 × 4, hauteur en Z, sa diagonale ramenée à 1). Rend leur nombre."""
    matrix = [list(map(float, row)) for row in matrix]
    return int(_played('blender_surface.py', input_path, output_path, timeout, matrix=matrix).get('views') or 0)


#: Pourquoi un objet ne reçoit pas de squelette (`blender_skeleton`), dit à l'utilisateur.
_NOT_ARTICULATED = {
    'moves': "Cet objet a déjà un squelette ou une animation : lui en donner un autre le casserait.",
    'no-surface': _NO_SURFACE,
}


def read_shape(input_path, timeout: int = 300) -> dict:
    """La surface d'un GLB sans squelette : `{vertices, faces}` (mètres, hauteur en Z), l'ordre des sommets étant celui
    qu'attend `write_skeleton`. Lève `Object3dError` si l'objet bouge déjà ou n'a pas de surface."""
    import tempfile

    import numpy as np
    with tempfile.TemporaryDirectory() as folder:
        made = Path(folder) / 'shape.npz'
        _played('blender_skeleton.py', input_path, made, timeout)
        with np.load(made, allow_pickle=False) as shape:
            return dict(shape)


def write_skeleton(input_path, output_path, *, joints, parents, names, bones, weights, timeout: int = 300) -> int:
    """Pose un squelette sur un GLB et l'écrit dans `output_path`, le reste de l'objet inchangé. Rend le nombre d'os.

    `joints` (os × 3), `parents` (−1 pour la racine), `names` ; `bones` et `weights` (sommets × influences) : quels os
    tirent chaque sommet de `read_shape`, et combien."""
    import numpy as np
    given = {'joints': np.asarray(joints, np.float64), 'parents': np.asarray(parents, np.int64),
             'names': np.asarray(names, dtype=str), 'bones': np.asarray(bones, np.int64),
             'weights': np.asarray(weights, np.float32)}
    return int(_played('blender_skeleton.py', input_path, output_path, timeout, given).get('bones') or 0)


def _played(script: str, input_path, output_path, timeout: int, arrays: dict | None = None, **asked) -> dict:
    """Un passage du script `script` sur un GLB, sa sortie posée à `output_path`. `arrays` : des tableaux qu'il lit."""
    import numpy as np

    from .blender_host import blender_session
    _checked(str(input_path), 'glb')
    with blender_session() as session:
        alone, made = session.folder / 'source.glb', session.folder / f'made{Path(output_path).suffix}'
        shutil.copyfile(input_path, alone)
        if arrays:
            asked['arrays'] = str(session.folder / 'arrays.npz')
            np.savez(asked['arrays'], **arrays)
        facts = session.run(SCRIPT.with_name(script), {'input': str(alone), 'output': str(made), **asked}, timeout=timeout)
        if facts.get('error'):
            raise Object3dError(_NOT_ARTICULATED.get(facts['error'], _NO_SURFACE))
        session.take(made.name, Path(output_path))
    return facts


def _told(facts: dict) -> dict:
    """Le compte rendu, réduit à ce qu'il annonce : il vient d'un programme qui a lu un fichier de n'importe qui."""
    from .blender_host import BlenderError
    try:
        size = [float(length) for length in facts['size']]
        counts = {key: int(facts.get(key) or 0) for key in ('polygons', 'kept_faces', 'dropped_images', 'collisions')}
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise BlenderError('le compte rendu de la conversion est illisible') from exc
    if len(size) != 3 or not all(0 <= length < 1e12 for length in size) \
            or not all(0 <= count < 10 ** 12 for count in counts.values()):
        raise BlenderError('le compte rendu de la conversion est illisible')
    return {'size': size, **counts, 'closed': facts.get('closed') is True}


def said_of(facts: dict) -> str:
    """Ce que la mise en état a fait, en une phrase pour la console de l'élément."""
    from .media_probe import _size_said
    parts = [_size_said(facts['size'], 'm'), f"{facts['polygons']:,} faces".replace(',', ' '),
             'volume fermé' if facts['closed'] else 'volume ouvert']
    if facts.get('unit'):
        parts.append(f"écrit en {facts['unit']}")
    if facts.get('collisions'):
        parts.append(f"{facts['collisions']} forme(s) de collision")
    if facts.get('kept_faces'):
        parts.append(f"{facts['kept_faces']} faces non allégées (un visage ou un corps à formes)")
    if facts.get('dropped_images'):
        parts.append(f"{facts['dropped_images']} image(s) absente(s) du fichier, ignorée(s)")
    return ' · '.join(parts)
