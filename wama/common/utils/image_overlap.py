"""
Images COMMUNES à deux dossiers, reconnues à l'image — ni au nom, ni à l'octet.

Deux jeux publics partagent souvent des photos sous d'autres noms, redimensionnées, retournées ou
posées sur un fond noir : mesuré le 2026-12-02 sur les jeux de plaques du partage, ni les noms ni les
tailles ne montraient que deux d'entre eux étaient des copies d'un troisième (`WAMA_APPRENTISSAGE
§8quater`). Un modèle entraîné sur l'un ne se mesure pas sur l'autre.

L'empreinte : 256 signes de différence entre pixels voisins de l'image réduite en gris, bandes noires
retirées, lue aussi en miroir. Elle reconnaît la même PHOTO (ou deux vues voisines d'une même vidéo),
pas la même personne ni le même lieu. Consommateur : `manage.py check_datasets --common-images`.
"""
from __future__ import annotations

import os
import re
from concurrent.futures import ThreadPoolExecutor

from wama.common.utils.dataset_formats import IMAGE_EXTENSIONS

#: Écart (en bits sur 256) jusqu'où deux images sont la même. Jugé À L'ŒIL le 2026-12-04 sur le jeu de
#: plaques v11, dont une caméra FIXE fait le cas difficile : seize paires sur seize justes de 10 à 14, deux
#: fausses sur huit à 15-16 (deux motos au même endroit), une bonne part au-delà. Entre deux jeux sans
#: caméra commune, les premières fausses paires sont à 40 : y monter ne ferait rien gagner.
SAME_PHOTO = 14

#: Signes qu'une empreinte doit porter pour en être une. Un objet sur un fond uni n'en a qu'une poignée,
#: et deux empreintes presque vides se ressemblent toujours : à ce nombre, deux images sans rien de
#: commun sont loin au-dessus du seuil.
_MIN_SIGNS = 48

#: Un gris sous cette valeur, au bord, est une bande noire ajoutée par un export.
_BAND = 14


def photo_name(path: str) -> str:
    """Ce qui désigne la PHOTO. Roboflow écrit `<origine>.rf.<empreinte>.jpg`, une fois par variante et
    parfois dans deux découpages : ces fichiers ne sont qu'une photo. Ailleurs, c'est le chemin — un jeu
    rangé par personne nomme ses images `1.pgm` dans chaque dossier."""
    found = re.match(r'(.*)\.rf\.[0-9a-fA-F]+\.[^.]+$', path.rsplit('/', 1)[-1])
    return found.group(1) if found else path


def part_of(path: str) -> str:
    """Le découpage d'une image : le premier dossier de son chemin."""
    return path.split('/')[0] if '/' in path else '.'


def fingerprint(path):
    """`(empreinte, empreinte du miroir)`, 32 octets chacune, ou `None` si l'image ne s'ouvre pas
    ou n'a pas assez de contenu pour en avoir une."""
    import numpy as np
    from PIL import Image, ImageOps

    def signs(image):
        pixels = np.asarray(image.resize((17, 16), Image.BILINEAR), dtype=np.int16)
        return pixels[:, :-1] > pixels[:, 1:]

    try:
        with Image.open(path) as source:
            gray = ImageOps.exif_transpose(source).convert('L')
    except Exception:          # fichier illisible : compté par l'appelant, jamais pris pour une image
        return None
    box = gray.point(lambda v: 255 if v > _BAND else 0).getbbox()
    gray = gray.crop(box) if box else gray
    straight, mirror = signs(gray), signs(ImageOps.mirror(gray))
    if min(straight.sum(), mirror.sum()) < _MIN_SIGNS:
        return None
    return np.packbits(straight), np.packbits(mirror)


def image_files(folder) -> list:
    """Chemins relatifs des images d'un dossier, triés."""
    suffixes = IMAGE_EXTENSIONS + ('.pgm',)            # ce que publient les jeux de visages anciens
    found = []
    for base, _dirs, files in os.walk(folder):
        found += [os.path.relpath(os.path.join(base, f), folder).replace(os.sep, '/')
                  for f in files if f.lower().endswith(suffixes)]
    return sorted(found)


def folder_fingerprints(folder) -> tuple:
    """`(chemins, empreintes, miroirs, nombre sans empreinte)` des images d'un dossier."""
    import numpy as np
    names = image_files(folder)
    with ThreadPoolExecutor(16) as pool:
        read = list(pool.map(lambda n: fingerprint(os.path.join(folder, n)), names))
    kept = [(n, r) for n, r in zip(names, read) if r]
    stack = lambda side: np.array([r[side] for _n, r in kept], np.uint8).reshape(len(kept), 32)  # noqa: E731
    return [n for n, _r in kept], stack(0), stack(1), len(names) - len(kept)


def common_photos(first, second) -> dict:
    """`{image du premier: [images du second qui sont la même photo]}` — TOUTES : une photo peut être
    dans l'entraînement et dans l'évaluation de l'autre jeu. Les deux viennent de `folder_fingerprints`."""
    import numpy as np
    names, prints, mirrors, _ = first
    others, other_prints, _m, _ = second
    if not names or not others:
        return {}
    weight = np.array([bin(i).count('1') for i in range(256)], np.uint16)
    out = {}
    for i, name in enumerate(names):
        gap = np.minimum(weight[other_prints ^ prints[i]].sum(1), weight[other_prints ^ mirrors[i]].sum(1))
        same = [others[j] for j in np.flatnonzero(gap <= SAME_PHOTO)]
        if same:
            out[name] = same
    return out


def photos_by_part(first, second, *, same_folder=False) -> tuple:
    """`(nombre de photos, {découpage du second: nombre})` : les photos du premier qu'on retrouve dans le
    second, chacune comptée une fois. `same_folder` : les deux sont LE même jeu, et seules comptent les
    photos présentes dans plusieurs de ses découpages."""
    shared, parts = set(), {}
    for path, matches in common_photos(first, second).items():
        where = {part_of(m) for m in matches}
        if same_folder and not where - {part_of(path)}:
            continue
        shared.add(photo_name(path))
        for part in where:
            parts.setdefault(part, set()).add(photo_name(path))
    return len(shared), {part: len(photos) for part, photos in sorted(parts.items())}
