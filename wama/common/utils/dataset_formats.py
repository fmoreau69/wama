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


# ── PROFONDEUR de référence (2026-12-01, `ROADMAP §17quater`, accord de Fabien) ───────────────────
# Une vérité TERRAIN de profondeur (laser, lidar) : par image, sa carte en MÈTRES et les pixels où
# elle vaut. Même règle que les boîtes : on lit le format publié, on ne convertit rien. Chaque
# lecteur rend une entrée par image —
#     {'path': <image>, 'depth': <fichier de profondeur>, 'mask': <fichier de validité> | None,
#      'encoding': <comment décoder la profondeur>, 'group': <scène / sous-ensemble publié>}
# (chemins RELATIFS au dossier lu) ; `read_depth_map` décode une entrée. Sert le banc métrique de
# la profondeur, et tout usage qui confronte une profondeur estimée à une mesurée (placer un objet
# 3D par rapport à une personne filmée, par exemple).

#: Encodages de profondeur publiés : un tableau NumPy en mètres (DIODE), un PNG 16 bits où la
#: profondeur vaut `valeur / 256` mètres et 0 = pas de mesure (KITTI), un PNG 16 bits
#: LOGARITHMIQUE entre les bornes `near` et `far` écrites dans le fichier (le recueil d'évaluation
#: de MoGe, qui sert DDAD ; 0 = pas de mesure, 65535 = l'infini).
DEPTH_NPY_METRES, DEPTH_PNG_U16_256, DEPTH_PNG_U16_LOG = 'npy_m', 'png_u16_256', 'png_u16_log'


def read_diode(root) -> list:
    """DIODE (`<split>/<indoors|outdoor>/scene_…/scan_…/<nom>.png`, à côté `<nom>_depth.npy` en
    mètres et `<nom>_depth_mask.npy`, 1 = mesuré — disposition de l'archive publiée). Le groupe est
    le sous-ensemble publié (`indoors`, `outdoor`)."""
    entries = []
    for folder, _dirs, files in os.walk(root):
        for name in sorted(files):
            if not name.endswith('_depth.npy'):
                continue
            stem = name[:-len('_depth.npy')]
            image = stem + '.png'
            if image not in files:
                continue
            rel = os.path.relpath(folder, root)
            mask = stem + '_depth_mask.npy'
            entries.append({'path': os.path.join(rel, image), 'depth': os.path.join(rel, name),
                            'mask': os.path.join(rel, mask) if mask in files else None,
                            'encoding': DEPTH_NPY_METRES, 'group': rel.split(os.sep)[0]})
    return sorted(entries, key=lambda e: e['path'])


def read_kitti_depth(root) -> list:
    """KITTI, sélection de validation de la profondeur (`val_selection_cropped/image/*.png` et
    `groundtruth_depth/*.png`, même nom à `image` ↔ `groundtruth_depth` près — kit de
    développement du banc). Profondeur : PNG 16 bits, `valeur / 256` m, 0 = pas de mesure."""
    images, truths = os.path.join(root, 'image'), os.path.join(root, 'groundtruth_depth')
    entries = []
    for name in sorted(os.listdir(truths)):
        image = name.replace('groundtruth_depth', 'image')
        if name.endswith('.png') and os.path.exists(os.path.join(images, image)):
            entries.append({'path': os.path.join('image', image),
                            'depth': os.path.join('groundtruth_depth', name), 'mask': None,
                            'encoding': DEPTH_PNG_U16_256, 'group': 'kitti'})
    return entries


def read_monocular_geometry(root) -> list:
    """Le recueil d'évaluation de MoGe (`Ruicheng/monocular-geometry-evaluation`, 2026-12-03 — DDAD ;
    ETH3D, iBims-1, Sintel y ont la même forme) : un dossier par image, `image.jpg`, `depth.png`
    (logarithmique) et `meta.json` (focale normalisée par la taille de l'image). Le groupe est le
    jeu, premier dossier sous `root`."""
    entries = []
    for folder, _dirs, files in os.walk(root):
        if 'depth.png' in files and 'image.jpg' in files:
            rel = os.path.relpath(folder, root)
            entries.append({'path': os.path.join(rel, 'image.jpg'), 'depth': os.path.join(rel, 'depth.png'),
                            'mask': None, 'encoding': DEPTH_PNG_U16_LOG, 'group': rel.split(os.sep)[0]})
    return sorted(entries, key=lambda e: e['path'])


def read_depth_map(entry, root):
    """`(profondeur HxW float32 en mètres, valide HxW bool)` d'une entrée de lecteur de profondeur :
    un pixel est valide s'il est mesuré (masque publié, ou valeur > 0) et fini."""
    import numpy as np
    path = os.path.join(root, entry['depth'])
    if entry['encoding'] == DEPTH_NPY_METRES:
        depth = np.load(path).astype(np.float32)
        depth = depth[..., 0] if depth.ndim == 3 else depth
    elif entry['encoding'] == DEPTH_PNG_U16_256:
        from PIL import Image
        with Image.open(path) as image:
            depth = np.asarray(image, dtype=np.float32) / 256.0
    elif entry['encoding'] == DEPTH_PNG_U16_LOG:
        from PIL import Image
        with Image.open(path) as image:
            near, far = float(image.info['near']), float(image.info['far'])
            coded = np.asarray(image).astype(np.float32)
        depth = near * (far / near) ** ((coded - 1) / 65533)
        depth[coded == 0] = 0.0
        depth[coded == 65535] = np.inf
    else:
        raise ValueError(f"encodage de profondeur inconnu : {entry['encoding']!r}")
    valid = np.isfinite(depth) & (depth > 0)
    if entry.get('mask'):
        mask = np.load(os.path.join(root, entry['mask']))
        valid &= (mask[..., 0] if mask.ndim == 3 else mask).astype(bool)
    return depth, valid


#: Format déclaré par une référence de banc de PROFONDEUR → son lecteur.
DEPTH_READERS = {'diode': read_diode, 'kitti_depth': read_kitti_depth,
                 'monocular_geometry': read_monocular_geometry}


# ── LECTURE de documents : des TESTS par page (2026-12-05, fr-bench-pdf2md) ───────────────────────
# Un banc de lecture ne publie pas le texte attendu d'une page, mais des tests unitaires sur le
# texte qu'un modèle en rend : tel passage présent (à N fautes près), tel autre absent, deux
# passages dans cet ordre, une cellule de tableau à sa place — le format d'olmOCR-bench, repris par
# fr-bench-pdf2md. Chaque lecteur rend une entrée par PAGE —
#     {'path': <PDF de la page>, 'group': <catégorie publiée>, 'tests': [<ligne de test>, …]}
# (chemin RELATIF au dossier lu) ; une ligne de test est celle du jeu, augmentée des champs de la
# page, comme le correcteur publié la reçoit. Le jugement est celui du correcteur publié, jamais
# une réécriture ici (`bench`, protocole `ocr`).

def read_olmocr_tests(root) -> list:
    """Disposition olmOCR-bench / fr-bench-pdf2md : un dossier par page, un seul PDF, son
    `metadata.json` (`pdf`, `page`, `doc_type`, `original_doc_path`) et ses tests (`tests*.jsonl`,
    une ligne JSON par test ; tous les `.jsonl` du dossier sont lus, comme le fait le jeu). Le
    groupe est le premier dossier sous `root` (la catégorie : `handwritten_text`, `forms`…)."""
    import json

    entries = []
    for folder, _dirs, files in os.walk(root):
        pdfs = [name for name in files if name.lower().endswith('.pdf')]
        if not any(name.startswith('tests') and name.endswith('.jsonl') for name in files) \
                or len(pdfs) != 1 or 'metadata.json' not in files:
            continue
        with open(os.path.join(folder, 'metadata.json'), encoding='utf-8') as source:
            meta = json.load(source)
        rel = os.path.relpath(folder, root)
        page = {'pdf_name': meta['pdf'], 'page': meta['page'], 'doc_type': meta.get('doc_type'),
                'original_doc_path': meta.get('original_doc_path'),
                'pdf_path': os.path.join(rel, pdfs[0])}
        tests = []
        for name in sorted(n for n in files if n.endswith('.jsonl')):
            with open(os.path.join(folder, name), encoding='utf-8') as source:
                tests += [{**page, **json.loads(line)} for line in source if line.strip()]
        entries.append({'path': os.path.join(rel, pdfs[0]), 'group': rel.split(os.sep)[0],
                        'tests': tests})
    return sorted(entries, key=lambda e: e['path'])


#: Format déclaré par une référence de banc de LECTURE → son lecteur.
OCR_READERS = {'olmocr_tests': read_olmocr_tests}


# ── TRADUCTION : des phrases ALIGNÉES d'une langue à l'autre (2026-12-20, FLORES+) ────────────────
# Un jeu de traduction publie, par langue, les MÊMES phrases sous le même identifiant. Un lecteur rend
# `{identifiant: phrase}` d'un fichier ; la référence du banc dit quels fichiers (une langue chacun) et
# quelles PAIRES mesurer (`bench.read_translation_reference`) — ajouter une langue est une donnée.

def read_flores_jsonl(path) -> dict:
    """Disposition FLORES+ (`openlanguagedata/flores_plus`) : un `.jsonl` par langue et par partie
    (`devtest/fra_Latn.jsonl`), une ligne JSON par phrase — `id` (le même dans chaque langue),
    `text`, plus des métadonnées (domaine, sujet, adresse) que la mesure ne lit pas."""
    import json

    with open(path, encoding='utf-8') as source:
        rows = [json.loads(line) for line in source if line.strip()]
    return {str(row['id']): row['text'] for row in rows}


#: Format déclaré par une référence de banc de TRADUCTION → son lecteur.
TRANSLATION_READERS = {'flores_jsonl': read_flores_jsonl}
