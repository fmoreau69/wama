"""
WAMA Common — Sonde média (durée / codec / dimensions / pages / entrées).

Extraction du `_describe_audio` du transcriber (audit A5-18, 2026-07-06) : la sonde est
générique (toute app qui affiche les propriétés d'un média audio/vidéo sur sa card).
Utilise la brique ffmpeg_utils (chemins candidats + escape hatch FFMPEG_BINARY).

`probe_media(path)` (généralisation 2026-07-09, INSPECTOR_DETAIL_FIELDS.md « chantier lié ») :
sonde TOUS types — image (format • L×H), vidéo (codec • L×H • fps + durée), audio (codec •
kHz • canaux + durée), PDF (pages), archive (entrées) — pour que `source_properties` de
l'inspecteur soit rempli partout, pas seulement là où l'app le calcule. Fail-safe ({} jamais
d'exception) ; variante `probe_media_cached` (cache Django par chemin+mtime) pour les
endpoints à la requête (`detail_registry.build_detail` = consommateur fallback universel).

Dispatch par catégorie via `app_registry.normalize_types()` (source UNIQUE des extensions/
catégories média, initialement bâtie pour le typage des ports studio) — pas de listes
d'extensions locales (doublon identifié 2026-07-09 : cette sonde en avait recréé une, de même
que `media_library.TYPE_GROUPS` ; consolidé sur `app_registry.py`).
"""

import json
import math
import subprocess

from wama.common.app_registry import normalize_types


# La durée d'un média en horloge (« 1:35 ») — la brique commune des durées depuis le 2026-11-19
# (`common/utils/durations.py`, jumelle JS `WamaDurations`) ; gardée sous ce nom pour ses lecteurs.
from wama.common.utils.durations import format_duration  # noqa: E402,F401


def _int(value) -> int:
    """Un entier de ffprobe (rendu en texte), 0 s'il manque ou n'en est pas un."""
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def probe_audio(path: str) -> dict:
    """Sonde le premier flux audio d'un fichier.

    Returns:
        dict {'duration': float, 'duration_display': str, 'properties': str,
              'channels': int, 'sample_rate': int}
        — properties = « codec • 44.1 kHz • stéréo » (libellés FR, prêts pour la card).
        {} si ffprobe indisponible ou fichier illisible (jamais d'exception).
    """
    from wama.common.utils.ffmpeg_utils import get_ffprobe_exe
    ffprobe = get_ffprobe_exe()
    if not ffprobe:
        return {}

    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v", "error",
                "-select_streams", "a:0",
                "-show_entries", "stream=duration,codec_name,sample_rate,channels,sample_fmt,"
                                 "bits_per_sample,bits_per_raw_sample:format=duration",
                "-of", "json",
                path,
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        data = json.loads(result.stdout or "{}")
        stream = (data.get("streams") or [{}])[0]
        duration = float(stream.get("duration") or 0)
        if not duration:
            fmt_duration = (data.get("format") or {}).get("duration")
            if fmt_duration:
                duration = float(fmt_duration)
        sample_rate = stream.get("sample_rate")
        codec = stream.get("codec_name")
        channels = int(stream.get("channels") or 0)

        channel_label = ""
        if channels == 1:
            channel_label = "mono"
        elif channels == 2:
            channel_label = "stéréo"
        elif channels:
            channel_label = f"{channels} canaux"

        sr_label = ""
        if sample_rate:
            try:
                sr_hz = int(sample_rate)
                sr_label = f"{sr_hz / 1000:.1f} kHz"
            except (TypeError, ValueError):
                sr_label = f"{sample_rate} Hz"

        try:
            sample_rate_hz = int(sample_rate or 0)
        except (TypeError, ValueError):
            sample_rate_hz = 0
        return {
            'duration': duration,
            'duration_display': format_duration(duration),
            'properties': " • ".join(filter(None, [codec, sr_label, channel_label])),
            # En nombres (2026-12-01) : ce qu'un moteur qui décode lui-même une coupe doit garder
            # du fichier (`audio_decode.decode_kept`) — 0 quand ffprobe ne le dit pas.
            'channels': channels,
            'sample_rate': sample_rate_hz,
            # Le codec (2026-12-14) : ce que garde un son recomposé canal par canal
            # (`audio_decode.merge_channels` réécrit au codec PCM de ce que le moteur a écrit).
            'codec': codec or '',
            # La QUANTIFICATION (2026-12-14, Fabien : « et qu'en est-il de la quantification du
            # signal ? ») : le format des échantillons décodés et le nombre de bits UTILES (24 pour
            # un FLAC 24 bits rangé en `s32`) — ce que garde la restauration audio
            # (`audio_decode.pcm_codec_for`). 0 / '' quand ffprobe ne le dit pas (un son compressé
            # avec perte n'a pas de profondeur).
            'sample_fmt': stream.get("sample_fmt") or '',
            'bits': _int(stream.get("bits_per_raw_sample")) or _int(stream.get("bits_per_sample")),
        }
    except Exception:
        return {}


def probe_video(path: str) -> dict:
    """Sonde le premier flux vidéo : codec • L×H • fps, + durée (stream puis format)."""
    from wama.common.utils.ffmpeg_utils import get_ffprobe_exe
    ffprobe = get_ffprobe_exe()
    if not ffprobe:
        return {}
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_name,width,height,avg_frame_rate,duration:format=duration",
             "-of", "json", path],
            check=True, capture_output=True, text=True,
        )
        data = json.loads(result.stdout or "{}")
        stream = (data.get("streams") or [{}])[0]
        duration = float(stream.get("duration") or 0)
        if not duration:
            fmt = (data.get("format") or {}).get("duration")
            if fmt:
                duration = float(fmt)
        w, h = stream.get("width"), stream.get("height")
        fps_label = ""
        raw = stream.get("avg_frame_rate") or ""
        if "/" in raw:
            num, den = raw.split("/", 1)
            try:
                fps = float(num) / float(den) if float(den) else 0
                if fps:
                    fps_label = f"{fps:.0f} img/s" if fps == int(fps) else f"{fps:.1f} img/s"
            except (TypeError, ValueError, ZeroDivisionError):
                pass
        dims = f"{w}×{h}" if w and h else ""
        return {
            'duration': duration,
            'duration_display': format_duration(duration),
            'properties': " • ".join(filter(None, [stream.get("codec_name"), dims, fps_label])),
        }
    except Exception:
        return {}


def _first_stream_format(path: str, select: str, fields: str, timeout: int) -> dict:
    """Le conteneur LU par ffprobe (pas l'extension) et les champs du premier flux `select`
    (`v:0`, `a:0`) — `{}` sans ce flux, sans ffprobe, ou fichier illisible. Fail-safe."""
    from wama.common.utils.ffmpeg_utils import adapt_path_for_ffmpeg, get_ffprobe_exe
    ffprobe = get_ffprobe_exe()
    if not ffprobe:
        return {}
    try:
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", select,
             "-show_entries", f"format=format_name:stream={fields}",
             "-of", "json", adapt_path_for_ffmpeg(path, ffprobe)],
            capture_output=True, text=True, timeout=timeout)
        data = json.loads(result.stdout or "{}")
    except Exception:
        return {}
    streams = data.get("streams") or []
    if not streams:
        return {}
    stream = streams[0]
    out = {'container': ((data.get("format") or {}).get("format_name") or '').lower()}
    # `str` : ffprobe rend certains champs en NOMBRES (`bits_per_sample`), d'autres en texte.
    out.update({name: str(stream.get(name) or '').lower() for name in fields.split(',')})
    return out


def probe_video_format(path: str, *, timeout: int = 20) -> dict:
    """Ce que le NAVIGATEUR regarde du premier flux vidéo : `{container, codec, profile,
    pix_fmt}` (conteneur LU par ffprobe, pas l'extension), ou {} (pas de vidéo, ffprobe absent,
    fichier illisible). La lisibilité se juge dessus (`video_compat.playability`) — mesure
    technique, à côté de `probe_video` qui rédige les propriétés affichées. Fail-safe."""
    info = _first_stream_format(path, 'v:0', 'codec_name,profile,pix_fmt', timeout)
    return {'container': info['container'], 'codec': info['codec_name'], 'profile': info['profile'],
            'pix_fmt': info['pix_fmt']} if info else {}


def probe_audio_format(path: str, *, timeout: int = 20) -> dict:
    """Ce que le NAVIGATEUR regarde du premier flux audio : `{container, codec}`, ou {} (pas
    d'audio, ffprobe absent, fichier illisible). Le positionnement se juge dessus
    (`video_compat.seekability`, 2026-11-18). Fail-safe."""
    info = _first_stream_format(path, 'a:0', 'codec_name', timeout)
    return {'container': info['container'], 'codec': info['codec_name']} if info else {}


def probe_audio_encoding(path: str) -> dict:
    """Ce qu'une CONVERSION doit garder du premier flux audio : `{codec, sample_rate, depth}`, ou
    {} (pas d'audio, ffprobe absent, fichier illisible). `depth` : la profondeur d'un codec sans
    perte — '16', '24', '32' (entier) ou '32f' (flottant) —, '' pour un codec avec perte, qui se
    décode en flottant et n'a pas de profondeur à garder. Les réglages « Inchangée » du converter
    s'y lisent (2026-12-15, `audio_backend`). Fail-safe.

    Lue sur `probe_audio` — UNE sonde, la même que la restauration audio — et sa liste des codecs
    sans perte (`audio_decode.LOSSLESS_CODECS`) : elle relançait ffprobe pour les mêmes champs, avec
    sa propre liste (revérification du 2026-12-16)."""
    from wama.common.utils.audio_decode import LOSSLESS_CODECS
    info = probe_audio(path)
    codec = str(info.get('codec') or '').lower()
    if not codec:
        return {}
    depth = ''
    if codec.startswith('pcm_') or codec in LOSSLESS_CODECS:
        if str(info.get('sample_fmt') or '').startswith(('flt', 'dbl')):
            depth = '32f'
        else:
            bits = int(info.get('bits') or 0)
            depth = '32' if bits > 24 else '24' if bits > 16 else '16' if bits else ''
    return {'codec': codec, 'sample_rate': int(info.get('sample_rate') or 0), 'depth': depth}


def stream_layout(path: str) -> list:
    """Ce que deux fichiers doivent avoir en commun pour se suivre SANS réencoder : `[(codec, taille,
    format d'image, cadence), (codec, fréquence, canaux)]` du premier flux image et du premier flux son
    — [] sans flux lisible (2026-12-28, `gathered_files`). Fail-safe."""
    layout = []
    for select, fields in (('v:0', 'codec_name,width,height,pix_fmt,r_frame_rate'),
                           ('a:0', 'codec_name,sample_rate,channels')):
        info = _first_stream_format(str(path), select, fields, 20)
        if info:
            layout.append((select, *(info[name] for name in fields.split(','))))
    return layout


def content_nature(path) -> str:
    """La nature d'un fichier PRÉSENT, par son CONTENU là où l'extension ne tranche pas
    (2026-12-03) : un conteneur vidéo (`.webm`, `.mp4`, `.mkv`…) sans flux d'image est un `audio` —
    un enregistrement du micro. Pour tout le reste, et pour un fichier absent ou illisible, celle de
    l'extension (`app_registry.category_of_path`, la source unique). Une sonde par version du
    fichier (cache). Ne lève jamais."""
    import os
    from wama.common.app_registry import category_of_path
    path = str(path or '')
    nature = category_of_path(path)
    if nature != 'video':
        return nature
    try:
        stat = os.stat(path)
        from django.core.cache import cache
        key = f'wama:nature:{path}:{stat.st_size}:{int(stat.st_mtime)}'
        known = cache.get(key)
        if known is None:
            image = probe_video_format(path)
            sound = {} if image else probe_audio_format(path)
            known = 'audio' if sound else nature
            # Rien de lu (sonde en échec, délai passé) : l'extension tranche, on redemandera bientôt.
            cache.set(key, known, 30 * 86400 if image or sound else 300)
        return known
    except Exception:
        return nature


def _gltf_document(path: str, values: int = 0):
    """Le document JSON d'un glTF — lu dans le chunk JSON d'un GLB (en-tête binaire 12 octets,
    chunk 0 = JSON, spécification glTF 2.0) ou directement pour un `.gltf`. `None` si illisible.
    Aucune dépendance : on ne décode PAS la géométrie, on lit la TABLE des matières. Au-delà de
    `GEOMETRY_TEXT_LIMIT`, ou de `values` valeurs (`DOCUMENT_VALUES`), elle ne se lit pas : dans la mémoire de WAMA, un tel
    texte en vaut vingt fois plus."""
    import os
    import struct
    from pathlib import Path
    try:
        if Path(path).suffix.lower() == '.gltf':
            if os.path.getsize(path) > GEOMETRY_TEXT_LIMIT:
                return None
            with open(path, 'rb') as f:
                return _document_of(f.read(GEOMETRY_TEXT_LIMIT), values)
        with open(path, 'rb') as f:
            magic, version, _length = struct.unpack('<4sII', f.read(12))
            if magic != b'glTF':
                return None
            chunk_len, chunk_type = struct.unpack('<I4s', f.read(8))
            if chunk_type != b'JSON' or chunk_len > GEOMETRY_TEXT_LIMIT:
                return None
            return _document_of(f.read(chunk_len), values)
    except Exception:
        return None


def _document_of(text: bytes, values: int = 0):
    """Le JSON `text`, ou `None` s'il porte trop de valeurs (une texture écrite dedans n'en est qu'une)."""
    if sum(text.count(mark) for mark in (b',', b'[', b'{')) > (values or DOCUMENT_VALUES):
        return None
    return json.loads(text.decode('utf-8'))


#: Les 52 formes du visage d'ARKit (Apple) — la convention que suivent TalkingHead, Audio2Face,
#: LAM : un avatar qui les porte TOUTES a un visage animable (expressions, clignements, regard).
ARKIT_BLENDSHAPES = (
    'browDownLeft', 'browDownRight', 'browInnerUp', 'browOuterUpLeft', 'browOuterUpRight',
    'cheekPuff', 'cheekSquintLeft', 'cheekSquintRight',
    'eyeBlinkLeft', 'eyeBlinkRight', 'eyeLookDownLeft', 'eyeLookDownRight', 'eyeLookInLeft',
    'eyeLookInRight', 'eyeLookOutLeft', 'eyeLookOutRight', 'eyeLookUpLeft', 'eyeLookUpRight',
    'eyeSquintLeft', 'eyeSquintRight', 'eyeWideLeft', 'eyeWideRight',
    'jawForward', 'jawLeft', 'jawOpen', 'jawRight',
    'mouthClose', 'mouthDimpleLeft', 'mouthDimpleRight', 'mouthFrownLeft', 'mouthFrownRight',
    'mouthFunnel', 'mouthLeft', 'mouthLowerDownLeft', 'mouthLowerDownRight', 'mouthPressLeft',
    'mouthPressRight', 'mouthPucker', 'mouthRight', 'mouthRollLower', 'mouthRollUpper',
    'mouthShrugLower', 'mouthShrugUpper', 'mouthSmileLeft', 'mouthSmileRight',
    'mouthStretchLeft', 'mouthStretchRight', 'mouthUpperUpLeft', 'mouthUpperUpRight',
    'noseSneerLeft', 'noseSneerRight', 'tongueOut',
)
#: Les 15 visèmes d'Oculus (Meta) — les formes de la bouche qui PARLE.
OCULUS_VISEMES = tuple(f'viseme_{v}' for v in (
    'sil', 'PP', 'FF', 'TH', 'DD', 'kk', 'CH', 'SS', 'nn', 'RR', 'aa', 'E', 'I', 'O', 'U'))


def _face_attributes(doc: dict) -> dict:
    """`face_rig` / `visemes` de la nature `object3d`, d'après les NOMS des formes (glTF :
    `mesh.extras.targetNames`, lus par le chargeur de three.js). Un attribut n'est posé que si le
    jeu est COMPLET : un visage à moitié riggé ne fait pas bouger la bouche, le dire serait faux."""
    names = set()
    for mesh in doc.get('meshes') or []:
        extras = mesh.get('extras')                    # libre : une phrase ou une liste y sont permises
        said = extras.get('targetNames') if isinstance(extras, dict) else None
        names.update(name for name in (said if isinstance(said, list) else ()) if isinstance(name, str))
    out = {}
    if names.issuperset(ARKIT_BLENDSHAPES):
        out['face_rig'] = 'arkit'
    if names.issuperset(OCULUS_VISEMES):
        out['visemes'] = 'oculus'
    return out


#: Au-delà, un fichier de géométrie n'est pas lu en entier à l'ajout : il garde son format seul.
GEOMETRY_READ_LIMIT = 300 * 1024 * 1024
#: Un format TEXTE se lit ligne à ligne, dans la requête d'une page : au-delà, ni sa taille ni
#: ses faces ne sont mesurées, et il garde son format seul.
GEOMETRY_TEXT_LIMIT = 60 * 1024 * 1024
#: Valeurs d'un document glTF lues en une seconde environ : au dépôt, puis dans une tâche, qui a le temps.
DOCUMENT_VALUES, DOCUMENT_VALUES_OF_A_TASK = 2_000_000, 10_000_000
#: Au-delà, un glTF ne dit pas sa taille : la mesure se fait pendant le dépôt, et un petit fichier peut poser mille
#: fois un maillage de mille morceaux. Nœuds, squelettes, coins de boîtes posés.
MEASURED_NODES, MEASURED_SKINS, MEASURED_CORNERS = 20_000, 200, 4_000_000
MOST_FACES = 10 ** 12
#: Les propriétés qu'un sommet de PLY porte quand il est une GAUSSIENNE (3DGS), pas un point.
GAUSSIAN_PROPERTIES = {'opacity', 'scale_0', 'rot_0'}


def _node_matrix(node: dict):
    """La matrice locale d'un nœud glTF (`matrix`, en colonnes, ou translation / rotation / échelle)."""
    import numpy as np
    if node.get('matrix'):
        return np.array(node['matrix'], dtype=float).reshape(4, 4).T
    x, y, z, w = node.get('rotation') or (0, 0, 0, 1)
    turned = np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                       [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                       [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])
    matrix = np.eye(4)
    matrix[:3, :3] = turned * np.array(node.get('scale') or (1, 1, 1), dtype=float)
    matrix[:3, 3] = node.get('translation') or (0, 0, 0)
    return matrix


def _first_inverse_bind(path: str, doc: dict, skin: dict):
    """La matrice inverse de pose du premier os d'un squelette, lue dans le GLB ; `None` si elle n'y
    est pas (elle vaut alors l'identité, spécification glTF 2.0)."""
    import struct

    import numpy as np
    index = skin.get('inverseBindMatrices')
    if index is None:
        return None
    try:
        accessor = doc['accessors'][index]
        view = doc['bufferViews'][accessor['bufferView']]
        with open(path, 'rb') as f:
            f.seek(12)
            table = struct.unpack('<I', f.read(4))[0]
            f.seek(12 + 8 + table + 8 + (view.get('byteOffset') or 0) + (accessor.get('byteOffset') or 0))
            return np.frombuffer(f.read(64), dtype='<f4').astype(float).reshape(4, 4).T
    except Exception:
        return None


def _mesh_corners(mesh: dict, accessors: list):
    """Les coins des boîtes que déclarent les morceaux d'un maillage, `(n, 4)`, ou `None`."""
    import numpy as np
    bounds = []
    for prim in mesh.get('primitives') or []:
        index = (prim.get('attributes') or {}).get('POSITION')
        said = accessors[index] if index is not None and index < len(accessors) else {}
        if said.get('min') and said.get('max'):
            bounds.append((said['min'][:3], said['max'][:3]))
    if not bounds:
        return None
    bounds = np.array(bounds, dtype=float)
    picks = np.array([[x, y, z] for x in (0, 1) for y in (0, 1) for z in (0, 1)])
    corners = bounds[:, picks, np.arange(3)].reshape(-1, 3)
    return np.hstack([corners, np.ones((len(corners), 1))])


def _gltf_size(path: str, doc: dict):
    """`[largeur, hauteur, profondeur]` d'un glTF au repos, ou `None` — d'après les bornes que chaque
    maillage déclare et les transformations des nœuds. Un maillage à squelette suit ses OS, pas son
    nœud (spécification) : la transformation est celle du premier os. Chaque maillage et chaque squelette se
    lisent une fois, quel que soit le nombre de nœuds qui les posent ; trop de travail : `None`, jamais une mesure
    approchée."""
    import numpy as np
    nodes, accessors = doc.get('nodes') or [], doc.get('accessors') or []
    if len(nodes) > MEASURED_NODES or len(doc.get('skins') or []) > MEASURED_SKINS:
        return None
    world, scenes = {}, doc.get('scenes') or []
    if scenes:
        roots = scenes[doc.get('scene') or 0].get('nodes') or []
    else:
        children = {c for n in nodes for c in n.get('children') or []}
        roots = [i for i in range(len(nodes)) if i not in children]
    stack = [(i, np.eye(4)) for i in roots]
    while stack:
        i, parent = stack.pop()
        if i in world or i >= len(nodes):
            continue
        world[i] = parent @ _node_matrix(nodes[i])
        stack += [(c, world[i]) for c in nodes[i].get('children') or []]
    meshes, binds, low, high = {}, {}, np.full(3, np.inf), np.full(3, -np.inf)
    left = MEASURED_CORNERS
    for i, matrix in world.items():
        mesh = nodes[i].get('mesh')
        if mesh is None:
            continue
        if nodes[i].get('skin') is not None:
            number = nodes[i]['skin']
            skin = doc['skins'][number]
            joint = (skin.get('joints') or [None])[0]
            if joint in world:
                if number not in binds:
                    binds[number] = _first_inverse_bind(path, doc, skin)
                bind = binds[number]
                matrix = world[joint] @ bind if bind is not None else world[joint]
        if mesh not in meshes:
            if 8 * len(doc['meshes'][mesh].get('primitives') or []) > left:
                return None
            meshes[mesh] = _mesh_corners(doc['meshes'][mesh], accessors)
        if meshes[mesh] is not None:
            left -= len(meshes[mesh])
            if left < 0:
                return None
            points = (meshes[mesh] @ matrix.T)[:, :3]
            low, high = np.minimum(low, points.min(axis=0)), np.maximum(high, points.max(axis=0))
    return high - low if (high >= low).all() else None


def _gltf_geometry(doc: dict) -> str:
    kinds = set()
    for mesh in doc.get('meshes') or []:
        for prim in mesh.get('primitives') or []:
            splats = any('gaussian_splatting' in name for name in prim.get('extensions') or {})
            kinds.add('gaussians' if splats else 'points' if prim.get('mode') == 0 else 'mesh')
    return next((kind for kind in ('mesh', 'gaussians', 'points') if kind in kinds), '')


def _text_bounds(path: str, rows) -> tuple:
    """`(nombre, taille)` des points d'un fichier texte (`rows` : des triplets), au fil de la lecture :
    une liste de tous les sommets coûtait vingt fois la taille du fichier. `(0, None)` au-delà de la borne."""
    import os
    from itertools import islice

    import numpy as np
    if os.path.getsize(path) > GEOMETRY_TEXT_LIMIT:
        return 0, None
    count, low, high = 0, np.full(3, np.inf), np.full(3, -np.inf)
    rows = iter(rows)
    while part := list(islice(rows, 50_000)):
        points = np.array(part, dtype=float)
        count, low, high = count + len(points), np.minimum(low, points.min(axis=0)), np.maximum(high, points.max(axis=0))
    return count, high - low if count else None


def _stl_facts(path: str) -> dict:
    """Faces et taille d'un STL, binaire ou texte. Sa hauteur est l'axe Z (CAO, impression)."""
    import os

    import numpy as np
    with open(path, 'rb') as f:
        head = f.read(84)
    count = int.from_bytes(head[80:84], 'little') if len(head) == 84 else 0
    if count and os.path.getsize(path) == 84 + 50 * count:
        rows = np.memmap(path, offset=84, mode='r', shape=(count,),
                         dtype=np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')]))
        points = rows['v'].reshape(-1, 3)
        size = points.max(axis=0) - points.min(axis=0)
    else:
        with open(path, encoding='utf-8', errors='replace') as f:
            count, size = _text_bounds(path, (line.split()[1:4] for line in f
                                              if line.lstrip().startswith('vertex')))
        count //= 3
    if not count:
        return {}
    return {'geometry': 'mesh', 'polygons': count, 'size': (size[0], size[2], size[1])}


def _obj_facts(path: str) -> dict:
    faces = 0

    def vertices(lines):
        nonlocal faces
        for line in lines:
            if line.startswith('v '):
                yield line.split()[1:4]
            elif line.startswith('f '):
                faces += max(len(line.split()) - 3, 0)
    with open(path, encoding='utf-8', errors='replace') as f:
        count, size = _text_bounds(path, vertices(f))
    if not count:
        return {}
    return {'geometry': 'mesh' if faces else 'points', 'polygons': faces, 'size': size}


def _ply_facts(path: str) -> dict:
    """Ce qu'un PLY dit : une surface, des points, ou des GAUSSIENNES — trois choses qu'une même
    extension recouvre, et dont la première seule se heurte, s'imprime et s'anime."""
    import numpy as np
    types = {'char': 'i1', 'int8': 'i1', 'uchar': 'u1', 'uint8': 'u1', 'short': 'i2', 'int16': 'i2',
             'ushort': 'u2', 'uint16': 'u2', 'int': 'i4', 'int32': 'i4', 'uint': 'u4', 'uint32': 'u4',
             'float': 'f4', 'float32': 'f4', 'double': 'f8', 'float64': 'f8'}
    elements, layout = [], ''
    with open(path, 'rb') as f:
        if f.readline(4096).strip() != b'ply':
            return {}
        for _ in range(500):
            words = f.readline(4096).decode('ascii', 'replace').split()
            if not words or words[0] == 'end_header':
                break
            if words[0] == 'format':
                layout = words[1]
            elif words[0] == 'element':
                elements.append((words[1], int(words[2]), []))
            elif words[0] == 'property' and elements:
                elements[-1][2].append((words[-1], words[1]))
        start = f.tell()
        counts = {name: count for name, count, _properties in elements}
        name, count, properties = elements[0] if elements else ('', 0, [])
        names = {prop for prop, _kind in properties}
        if name != 'vertex' or not count or max(counts.values()) > MOST_FACES:
            return {}
        out = {'polygons': counts.get('face', 0),
               'geometry': 'gaussians' if GAUSSIAN_PROPERTIES <= names
               else 'mesh' if counts.get('face') else 'points'}
        if {'x', 'y', 'z'} <= names and all(kind in types for _prop, kind in properties):
            if layout == 'ascii':
                columns = [i for i, (prop, _kind) in enumerate(properties) if prop in ('x', 'y', 'z')]
                rows = (f.readline().split() for _ in range(count))
                out['size'] = _text_bounds(path, ([row[c] for c in columns] for row in rows))[1]
            else:
                order = '>' if layout == 'binary_big_endian' else '<'
                rows = np.memmap(path, offset=start, mode='r', shape=(count,),
                                 dtype=np.dtype([(prop, order + types[kind]) for prop, kind in properties]))
                out['size'] = np.array([float(rows[axis].max()) - float(rows[axis].min())
                                        for axis in ('x', 'y', 'z')])
        return out


_GEOMETRY_READERS = {'stl': _stl_facts, 'obj': _obj_facts, 'ply': _ply_facts}
_GEOMETRY_SAID = {'points': 'nuage de points', 'gaussians': 'gaussiennes, sans surface'}


def _length_said(value: float) -> str:
    digits = 0 if value >= 100 else 2 if value >= 1 else 3
    text = f'{value:.{digits}f}'
    return (text.rstrip('0').rstrip('.') if '.' in text else text).replace('.', ',') or '0'


def _size_said(size, units: str) -> str:
    return ' × '.join(map(_length_said, size)) + (f' {units}' if units else ' (unité non dite)')


def probe_object3d(path: str) -> dict:
    """Sonde d'un OBJET 3D (ROADMAP §17ter, trou 2 ; §17ter.1, le socle) — ce que le fichier DIT, sans
    l'ouvrir dans un programme 3D.

    Returns:
        {'properties': 'GLB • 3 maillages • 1 234 faces • 0,53 × 1,75 × 0,31 m • riggé',
         'attributes': {format, geometry, polygons, size, units, scale, rigged, animations
                        [, face_rig, visemes]}}
        ← clés de la nature `object3d`, chacune posée seulement si elle est mesurée. L'unité n'est
        dite que si le FORMAT la fixe (glTF : le mètre) ; un STL, un OBJ ou un PLY n'en porte aucune.
        Pour un format sans table des matières lisible ici (fbx, usd…) : le format seul.
        {} si le fichier est illisible (jamais d'exception).
    """
    try:
        return _object3d_facts(path)
    except Exception:                   # une table des matières qui ment : le fichier est illisible
        return {}


#: Animations nommées au plus, et longueur d'un nom : le texte est libre, et s'enregistre.
NAMED_ANIMATIONS, NAME_CHARACTERS = 200, 80


def _said_name(value, otherwise: str) -> str:
    """Un nom écrit dans un fichier déposé, tel qu'il peut s'enregistrer et s'afficher : PostgreSQL refuse un
    caractère nul ou une moitié de caractère, et le dépôt échouerait."""
    said = ''.join(filter(str.isprintable, value[:NAME_CHARACTERS])) if isinstance(value, str) else ''
    return said.strip() or otherwise


def _object3d_facts(path: str) -> dict:
    import os
    from pathlib import Path
    fmt = Path(path).suffix.lower().lstrip('.')
    attrs = {'format': fmt}
    parts = [fmt.upper()]
    doc = _gltf_document(path) if fmt in ('glb', 'gltf') else None
    if doc is not None:
        accessors = doc.get('accessors') or []
        faces = 0
        for mesh in doc.get('meshes') or []:
            for prim in mesh.get('primitives') or []:
                if prim.get('mode', 4) != 4:
                    continue
                idx = prim.get('indices')
                if idx is not None and idx < len(accessors):
                    faces += int(accessors[idx].get('count') or 0) // 3
                else:
                    pos = (prim.get('attributes') or {}).get('POSITION')
                    if pos is not None and pos < len(accessors):
                        faces += int(accessors[pos].get('count') or 0) // 3
        if faces > MOST_FACES:                                   # un nombre écrit au hasard, pas une mesure
            faces = 0
        try:
            size = _gltf_size(path, doc)
        except Exception:
            size = None
        facts = {'geometry': _gltf_geometry(doc), 'polygons': faces, 'size': size}
        n_meshes = len(doc.get('meshes') or [])
        parts.append(f"{n_meshes} maillage{'s' if n_meshes > 1 else ''}")
        attrs.update(units='m', scale=1.0)
    else:
        reader, facts = _GEOMETRY_READERS.get(fmt), {}
        try:
            if reader and os.path.getsize(path) <= GEOMETRY_READ_LIMIT:
                facts = reader(path)
        except Exception:
            facts = {}
        if not facts:
            return {'properties': fmt.upper(), 'attributes': attrs}
    faces = facts['polygons']
    attrs['polygons'] = faces
    if facts['geometry']:
        attrs['geometry'] = facts['geometry']
    if facts['geometry'] in _GEOMETRY_SAID:
        parts.append(_GEOMETRY_SAID[facts['geometry']])
    if faces or facts['geometry'] not in _GEOMETRY_SAID:
        parts.append(f"{faces:,} face{'s' if faces > 1 else ''}".replace(',', ' '))
    if facts.get('size') is not None and all(map(math.isfinite, facts['size'])):     # `nan` ne s'enregistre pas
        attrs['size'] = [round(float(v), 4) for v in facts['size']]
        parts.append(_size_said(attrs['size'], attrs.get('units', '')))
    if doc is not None:
        animations = [_said_name(a.get('name'), f'animation {i + 1}')
                      for i, a in enumerate((doc.get('animations') or [])[:NAMED_ANIMATIONS])]
        attrs.update({'rigged': bool(doc.get('skins')), 'animations': animations, **_face_attributes(doc)})
        if attrs['rigged']:
            parts.append('riggé')
        if attrs.get('face_rig'):
            parts.append('visage ARKit')
        if attrs.get('visemes'):
            parts.append('visèmes')
        if animations:
            parts.append(f"{len(doc['animations'])} animation{'s' if len(animations) > 1 else ''}")
    return {'properties': ' • '.join(parts), 'attributes': attrs}


def probe_media(path: str) -> dict:
    """Sonde générique TOUS types (dispatch par extension).

    Returns:
        dict {'media_type': str, 'properties': str [, 'duration', 'duration_display']}
        — media_type ∈ image|video|audio|pdf|archive|document ('' si inconnu).
        {} si fichier illisible/inconnu (jamais d'exception).
    """
    from pathlib import Path
    try:
        ext = Path(path).suffix.lower()
    except Exception:
        return {}

    # PDF = cas particulier (comptage de pages) même si sa CATÉGORIE canonique est 'document' —
    # vérifié en premier, littéral sur l'extension (pas une catégorie à part dans app_registry).
    # Et sa COUCHE TEXTE (2026-10-29) : les pages qui n'en ont pas — un scan, que l'OCR lit — par
    # le test commun `document_text.pages_without_text` ; attributs de la nature `document`.
    if ext == '.pdf':
        pages = None
        # PyMuPDF seul, la librairie de la couche texte : le repli `pypdf` qui suivait n'était
        # installé dans aucun venv (retiré le 2026-12-01 avec PyPDF2, R267).
        try:
            import fitz  # PyMuPDF (déjà utilisé par reader)
            with fitz.open(path) as doc:
                pages = doc.page_count
        except Exception:
            pass
        if not pages:
            return {'media_type': 'pdf', 'properties': 'PDF'}
        properties = f"PDF • {pages} page{'s' if pages > 1 else ''}"
        attributes = {'pages': pages}
        try:
            from wama.common.utils.document_text import native_figures, pages_without_text
            scanned_pages = pages_without_text(path)
            scanned = len(scanned_pages)
            attributes['pages_without_text'] = scanned
            if scanned:
                properties += f" • {scanned} sans texte"
            # Les images bitmap des pages NATIVES (2026-10-30) : leur texte ne se lit que par l'OCR.
            attributes['raster_figures'] = sum(
                map(len, native_figures(path, scanned_pages).values()))
        except Exception:
            pass
        return {'media_type': 'pdf', 'properties': properties, 'attributes': attributes}

    cat = (normalize_types([ext]) or [None])[0]

    if cat == 'image':
        try:
            from PIL import Image
            with Image.open(path) as im:
                return {'media_type': 'image',
                        'properties': " • ".join(filter(None, [im.format, f"{im.width}×{im.height}"]))}
        except Exception:
            return {'media_type': 'image', 'properties': ''}

    if cat == 'video':
        info = probe_video(path)
        return {'media_type': 'video', **info} if info else {'media_type': 'video', 'properties': ''}

    if cat == 'audio':
        info = probe_audio(path)
        return {'media_type': 'audio', **info} if info else {'media_type': 'audio', 'properties': ''}

    if cat == '3d':
        info = probe_object3d(path)
        return {'media_type': '3d', **info} if info else {'media_type': '3d', 'properties': ''}

    if cat == 'archive':
        count = None
        try:
            import zipfile, tarfile
            if zipfile.is_zipfile(path):
                with zipfile.ZipFile(path) as z:
                    count = len(z.namelist())
            elif tarfile.is_tarfile(path):
                with tarfile.open(path) as t:
                    count = len(t.getnames())
        except Exception:
            pass
        return {'media_type': 'archive',
                'properties': f"archive • {count} entrée{'s' if count and count > 1 else ''}" if count else 'archive'}

    return {}


def _duration_property(info: dict, path: str = ''):
    duration = info.get('duration')
    if not duration:
        return None
    return {'value': duration,
            'note': f"Reprise du fichier d'entrée ({info.get('duration_display') or format_duration(duration)})."}


def _needs_ocr_property(info: dict, path: str = ''):
    attributes = info.get('attributes') or {}
    if info.get('media_type') != 'pdf' or 'pages_without_text' not in attributes:
        return None
    pages, scanned = attributes.get('pages') or 0, attributes['pages_without_text']
    figures = attributes.get('raster_figures') or 0
    if not scanned and figures:
        # Une image n'a pas toujours du texte (une photo) : rien ne se coche d'office, on le dit.
        return {'value': False, 'note': f"Ce PDF porte son texte, et {figures} image"
                                        f"{'s' if figures > 1 else ''} : l'OCR peut traduire le "
                                        "texte qu'elles contiennent, si vous le cochez."}
    if not scanned:
        return {'value': False, 'note': "Ce PDF porte son texte : rien à lire par l'OCR."}
    if scanned >= pages:
        return {'value': True, 'note': f"Ce PDF n'a pas de texte ({pages} page{'s' if pages > 1 else ''}, "
                                       "un scan) : l'OCR le lira."}
    return {'value': True, 'note': f"Ce PDF n'a pas de texte sur {scanned} page{'s' if scanned > 1 else ''} "
                                   f"sur {pages} : l'OCR les lira."}


def _has_staves_property(info: dict, path: str = ''):
    """La page porte-t-elle une PARTITION ? (2026-11-08, la lecture de partition du Reader) — ses
    portées comptées sur le fichier lui-même (`score_page.page_staves`), d'où le CHEMIN : la sonde
    commune ne les compte pas, chaque image de chaque app le paierait."""
    if info.get('media_type') not in ('image', 'pdf') or not path:
        return None
    from wama.common.utils.score_page import page_staves
    staves = page_staves(path)
    if staves is None:
        return None
    if staves:
        return {'value': True, 'note': f"{staves} portée{'s' if staves > 1 else ''} sur la page : "
                                       "elle se lit comme une partition."}
    return {'value': False, 'note': "Aucune portée sur la page : elle se lit comme un texte."}


#: Les PROPRIÉTÉS d'une entrée qu'un réglage peut REPRENDRE (`Param.default_from`, 2026-10-04 pour
#: la durée, 2026-10-29 pour `needs_ocr`, 2026-11-08 pour `has_staves`) :
#: `nom → (sonde, chemin) -> {'value', 'note'} | None`. La valeur est posée dans le réglage, la
#: note dite sous lui (pourquoi cette valeur). Lues sur la sonde commune — et sur le fichier quand
#: la sonde ne la porte pas (`has_staves` : on ne compte des portées que pour un réglage qui le
#: demande) : par la naissance d'un élément (`user_settings.new_element_settings(inputs=…)`), et
#: pour la card d'entrée par `common:api_media_probe` (fichier désigné ou téléversé). Le client
#: lit seul la durée d'un fichier téléversé (`WamaApp.mediaDuration`) ; une propriété qu'il ne
#: sait pas lire passe par la sonde du serveur. None : rien à proposer (autre nature, illisible).
INPUT_PROPERTIES = {
    'duration': _duration_property,
    'needs_ocr': _needs_ocr_property,
    'has_staves': _has_staves_property,
}


def input_property(info: dict, name: str, path: str = ''):
    """`{'value', 'note'}` de la propriété `name` sur la sonde `info` (`probe_media`) du fichier
    `path`, ou None. Le chemin n'est lu que par une propriété que la sonde ne porte pas."""
    reader = INPUT_PROPERTIES.get(name)
    try:
        return reader(info or {}, path or '') if reader else None
    except Exception:
        return None


def learn_duration(instance, path, field: str = 'duration', save: bool = True) -> float:
    """La durée du média `path` (son ou vidéo, par `probe_media`), posée sur le champ `field` de
    l'élément qui vient de le recevoir — rendue en secondes, 0 quand la sonde ne la lit pas (rien
    n'est alors écrit). `save=False` laisse l'enregistrement à l'appelant (l'ingest commun, qui
    enregistre ses champs d'un coup).

    LA lecture de la durée d'un élément à son arrivée (2026-12-16) : le dépôt de l'Enhancer, sa
    désignation et « Envoyer vers » la lisaient par `video_utils.get_media_info`, un lecteur VIDÉO
    qui échoue sur un son — les cards audio portaient 0,0 s, chips et ETA compris. Par URL, l'ingest
    la lit quand le modèle la déclare (`WAMA_INGEST['duration_field']`, `source_ingest`)."""
    try:
        seconds = float((probe_media(str(path)) or {}).get('duration') or 0)
    except Exception:
        seconds = 0.0
    if seconds:
        setattr(instance, field, seconds)
        if save:
            instance.save(update_fields=[field])
    return seconds


def probe_media_cached(path: str, ttl: int = 86400) -> dict:
    """`probe_media` avec cache Django par (chemin, mtime) — pour les endpoints à la requête
    (ex. detail_registry) : une sonde ffprobe/PDF par fichier, pas par clic."""
    import os
    try:
        mtime = int(os.path.getmtime(path))
    except OSError:
        return {}
    # `v2` (2026-10-29) : la sonde d'un PDF porte ses attributs de couche texte — une réponse
    # gardée d'avant (sans eux) aurait tu la proposition `needs_ocr` pendant 24 h.
    # `v3` (2026-12-27) : un objet 3D porte sa taille et sa géométrie.
    key = f"wama:probe:v3:{path}:{mtime}"
    try:
        from django.core.cache import cache
        cached = cache.get(key)
        if cached is not None:
            return cached
    except Exception:
        cache = None
    info = probe_media(path)
    if cache is not None:
        try:
            cache.set(key, info, ttl)
        except Exception:
            pass
    return info
