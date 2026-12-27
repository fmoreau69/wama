"""La MISE EN ÉTAT d'un objet 3D — un geste commun et déterministe (`ROADMAP §17ter.1`, le socle).

Lire, ramener au mètre, fermer, alléger, poser au sol, joindre une forme de collision, écrire au format
demandé : la même suite pour qui convertit, fabrique, simule ou imprime. Elle se joue dans le Blender de
WAMA (`blender_host`), un passage par objet, et rend ce qui a été MESURÉ de l'objet écrit.
"""
from __future__ import annotations

import shutil
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / 'program_scripts' / 'blender_prepare.py'

#: Ce que la mise en état lit et écrit. Le DAE n'a plus de lecteur dans Blender 5 ; l'USD s'écrit et ne se
#: LIT pas : il peut désigner d'autres fichiers du serveur.
READ_FORMATS = ('glb', 'gltf', 'fbx', 'obj', 'stl', 'ply')
WRITTEN_FORMATS = ('glb', 'fbx', 'obj', 'stl', 'ply', 'usdz')

#: Mètres par unité, pour les formats qui ne disent PAS la leur : la lecture que WAMA en fait quand la
#: personne ne la précise pas, et celle qu'il écrit. STL : l'usage de la CAO et de l'impression.
UNIT_METRES = {'mm': 0.001, 'cm': 0.01, 'm': 1.0, 'in': 0.0254}
USUAL_UNIT = {'stl': 'mm', 'obj': 'm', 'ply': 'm'}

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


def _copy_alone(source: Path, alone: Path) -> None:
    """Copie l'objet dans son dossier. Un OBJ y perd ses `mtllib` : un fichier voisin n'est jamais déposé
    avec lui, et l'adresse, libre, ferait ouvrir n'importe quoi au serveur."""
    if alone.suffix != '.obj':
        shutil.copyfile(source, alone)
        return
    with open(source, 'rb') as read, open(alone, 'wb') as written:
        written.writelines(line for line in read
                           if not line.lstrip(bytes(range(33))).lower().startswith(b'mtllib'))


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


def prepare_object(input_path, output_path, output_format: str = '', *, unit: str = '', max_faces: int = 0,
                   ground: bool = False, close: bool = False, collision: bool = False,
                   timeout: int = 600) -> dict:
    """Met `input_path` en état et l'écrit dans `output_path`.

    `unit` : l'unité d'un fichier qui ne dit pas la sienne ('' : celle d'usage). `max_faces` : allège à ce
    nombre de faces environ (les maillages à formes, un visage, sont laissés entiers). `ground` : posé au
    sol, centré. `close` : trous bouchés. `collision` : une enveloppe convexe par maillage, au nom
    qu'attend Unreal.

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
    _checked(str(source), read)
    said = unit if unit in UNIT_METRES else USUAL_UNIT.get(read, 'm')
    out_unit = USUAL_UNIT.get(written, '')
    with blender_session() as session:
        folder = session.folder / 'object'                   # seul avec lui-même : rien à côté à lire
        folder.mkdir()
        alone, made = folder / f'source.{read}', session.folder / f'object.{written}'
        _copy_alone(source, alone)
        facts = session.run(SCRIPT, {
            'input': str(alone), 'input_format': read, 'input_metres': UNIT_METRES[said],
            'output': str(made), 'output_format': written,
            'output_units': 1 / UNIT_METRES[out_unit] if out_unit else 1.0,
            'max_faces': int(max_faces or 0), 'ground': bool(ground), 'close': bool(close),
            'collision': bool(collision)}, timeout=timeout)
        if facts.get('error') == 'too-few-faces':
            raise Object3dError(f"Cet objet ne s'allège pas à {max_faces} faces : son corps ou son visage porte "
                                f"des formes animées, qu'on garde entières. Au moins {str(facts.get('fewest'))[:12]}.")
        if facts.get('error'):
            raise Object3dError(_NO_SURFACE)
        facts = _told(facts)
        session.take(made.name, target)
    return {**facts, 'unit': out_unit}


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
