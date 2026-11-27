"""Lecteurs des formats d'ANNOTATION des jeux de données publiés (2026-10-10).

Les annotations natives sont la vérité d'un jeu (`WAMA_APPRENTISSAGE §8bis`) : on les LIT telles
qu'elles sont publiées, on ne les convertit pas en copies éditables. Chaque lecteur rend la même
forme — une entrée par image :

    {'path': <chemin relatif publié>, 'boxes': [[x1, y1, x2, y2], …], 'ignore': [[…], …]}

`ignore` : les objets que le jeu marque lui-même comme inexploitables (WIDER : `invalid`) — un
détecteur qui les trouve n'est pas en faute, un détecteur qui les rate non plus.

Premier lecteur : WIDER FACE (format texte officiel, `wider_face_<split>_bbx_gt.txt`) ; puis
YOLO (2026-11-26, le jeu de plaques « License Plate Recognition v11 », publié dans ce format).
Les suivants (Pascal VOC, COCO) s'ajoutent ici quand un banc en a besoin.
"""
from __future__ import annotations

import os


def read_wider_face(txt_path) -> list:
    """Le fichier de vérité WIDER FACE : par image, son chemin relatif (`0--Parade/….jpg`), le
    nombre de visages, puis une ligne par visage `x1 y1 w h blur expression illumination invalid
    occlusion pose` (`readme.txt` du jeu). Une image sans visage porte une ligne de zéros."""
    with open(txt_path, encoding='utf-8') as source:
        lines = [line.strip() for line in source if line.strip()]
    entries, k = [], 0
    while k < len(lines):
        path = lines[k]
        count = int(lines[k + 1])
        rows = lines[k + 2:k + 2 + max(count, 1)]
        k += 2 + max(count, 1)
        boxes, ignore = [], []
        for row in rows[:count]:
            values = [int(v) for v in row.split()[:10]]
            x, y, w, h = values[:4]
            if w <= 0 or h <= 0:
                continue
            box = [x, y, x + w, y + h]
            invalid = len(values) > 7 and values[7] == 1
            (ignore if invalid else boxes).append(box)
        entries.append({'path': path, 'boxes': boxes, 'ignore': ignore})
    return entries


#: Extensions d'image cherchées à côté d'un fichier d'étiquettes YOLO.
IMAGE_EXTENSIONS = ('.jpg', '.jpeg', '.png', '.bmp', '.webp')


def read_yolo(labels_dir, class_ids=None) -> list:
    """Un dossier d'étiquettes YOLO (`<split>/labels/<image>.txt`, une ligne `classe cx cy w h`
    normalisée par objet), ses images dans le dossier frère `images/` (la disposition d'un export
    YOLO). Les boîtes sont rendues en pixels, d'après la taille lue dans l'en-tête de chaque image ;
    `class_ids` garde certaines classes (toutes sinon). Rien n'est marqué inexploitable : le
    format n'a pas cette notion."""
    from PIL import Image

    images_dir = os.path.join(os.path.dirname(os.path.normpath(labels_dir)), 'images')
    wanted = {int(c) for c in class_ids} if class_ids is not None else None
    by_stem = {os.path.splitext(name)[0]: name for name in os.listdir(images_dir)
               if os.path.splitext(name)[1].lower() in IMAGE_EXTENSIONS}
    entries = []
    for label in sorted(os.listdir(labels_dir)):
        stem, ext = os.path.splitext(label)
        if ext != '.txt' or stem not in by_stem:
            continue
        with Image.open(os.path.join(images_dir, by_stem[stem])) as image:
            width, height = image.size
        boxes = []
        with open(os.path.join(labels_dir, label), encoding='utf-8') as source:
            for row in source:
                values = row.split()
                if len(values) < 5 or (wanted is not None and int(float(values[0])) not in wanted):
                    continue
                cx, cy, w, h = (float(v) for v in values[1:5])
                if w <= 0 or h <= 0:
                    continue
                boxes.append([round((cx - w / 2) * width), round((cy - h / 2) * height),
                              round((cx + w / 2) * width), round((cy + h / 2) * height)])
        entries.append({'path': by_stem[stem], 'boxes': boxes, 'ignore': []})
    return entries


def annotations_digest(path) -> str:
    """L'empreinte des annotations d'une référence : celle du fichier (`provenance.sha256_of`,
    la même que les mesures déjà rangées), ou pour un dossier (YOLO) celle de ses fichiers dans
    l'ordre de leur nom (`output_process.files_fingerprint`) — les lectures communes, aucune ici."""
    if os.path.isdir(path):
        from wama.common.services.output_process import files_fingerprint
        return files_fingerprint([os.path.join(path, name) for name in sorted(os.listdir(path))])
    from wama.common.utils.provenance import sha256_of
    return sha256_of(path)


#: Format déclaré par une référence de banc → son lecteur.
READERS = {'wider_face': read_wider_face, 'yolo': read_yolo}
