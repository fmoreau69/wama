"""
Les DÉTECTIONS d'un média, sur disque — le type de donnée commun `detections`
(`common/catalog/data_types.DataType.DETECTIONS` : objets détectés par frame — frame, bbox,
classe, piste).

Née le 2026-10-04 (décision de Fabien : « on sépare détection/segmentation et floutage dans
l'anonymizer ») : la détection devient un PROCESS de la card, son résultat doit donc VIVRE entre
deux lancements. Le floutage, l'aperçu « détection » et demain une fonction du monde Data lisent
le même document.

Le document (JSON, une ligne par frame QUI A des détections — un média sans objet ne coûte rien) :

    {"kind": "detections", "version": 1,
     "media": "image" | "video", "width": W, "height": H, "fps": F, "frame_count": N,
     "engine": "yolo" | "sam3", "models": [...], "classes": [...], "prompt": "...",
     "frames": [{"i": 0, "d": [{"track": "m0:3", "label": "face", "conf": 0.91,
                               "box": [x1, y1, x2, y2], "polygons": [[[x, y], ...], ...]}]}]}

  • `box` toujours ; `polygons` quand le modèle SEGMENTE (contour de l'objet, en pixels, un ou
    plusieurs morceaux) — c'est ce que le floutage suit plutôt que le rectangle ;
  • `track` : identifiant de PISTE préfixé du rang du modèle (`m<rang>:<id>`) — deux modèles
    numérotent leurs pistes indépendamment ; sans piste (SAM3 image par image), absent ;
  • `kept` (2026-12-01) : sous une coupe de la card, les plages GARDÉES (secondes de la source) —
    seules leurs images ont été analysées ; les rangs `i` restent ceux de la source.

Le module ne connaît ni Django ni l'anonymizer : géométrie (masque ↔ polygones), lecture et
écriture, interpolation des trous d'une piste, dessin d'aperçu.
"""
from __future__ import annotations

import json
import os

from .intervals import overlap_ratio

KIND = 'detections'
VERSION = 1


#: Les MODES de rendu d'une zone à anonymiser (2026-11-25, `ROADMAP §17quater` C) : ce qui
#: REMPLACE ses pixels (`blur_utils.cover`). La zone, ses bords arrondis, son agrandissement et son
#: fondu restent ceux du floutage, quel que soit le mode. Déclarés ici, module sans OpenCV : le
#: champ d'un modèle les lit sans charger la peinture.
RENDER_MODES = {'blur': 'Flou', 'pixelate': 'Pixellisation', 'mask': 'Masque plein'}


#: Le PLANCHER d'une détection d'anonymisation (2026-11-25, `ROADMAP §17quater`, décision de
#: Fabien : « tout détecter et filtrer à l'affichage ») : la confiance la plus basse qu'on DEMANDE
#: au détecteur, puis le seuil de floutage de chaque classe choisit, sans redétecter (`confident`).
#: Le document le garde (`conf_floor`) : c'est aussi le bas du curseur. 0,10 jusqu'au 2026-11-26
#: (la confiance de stockage du cam_analyzer, `_STORAGE_CONF`, qui garde la sienne) ; 0,05 depuis,
#: après MESURE (étape 2b, WIDER FACE : la courbe ne s'aplatit pas à 0,10, +2 points de rappel des
#: visages à 0,05 pour +24 % d'objets) — décision de Fabien, et un réglage de la card (le défaut).
DETECTION_FLOOR = 0.05

#: Les seuils de floutage MESURÉS d'une classe, au nom commun (2026-11-26, `ROADMAP §17quater`
#: étape 2b) : le défaut d'une classe qui n'a pas de seuil propre sur la card, AVANT le seuil
#: commun — déclaré au réglage (`Param.key_defaults`), lu par `process_pipeline.item_thresholds`
#: et par le formulaire. Visages 0,15 (WIDER FACE val, 400 images : ~81 % de rappel, ~73 % de
#: précision pour yolov9e / yolov12l ; décision de Fabien). Plaques : leur banc d'abord.
MEASURED_CLASS_THRESHOLDS = {'face': 0.15}


def floor_of(doc: dict):
    """Le plancher auquel le document a été détecté (`conf_floor`), ou None pour un document
    d'avant le plancher commun (détecté au seuil de la card d'alors, qu'il ne dit pas)."""
    try:
        return float(doc['conf_floor']) if doc.get('conf_floor') is not None else None
    except (TypeError, ValueError):
        return None


def render_mode_choices():
    """Les choix d'un champ de modèle qui garde un mode (Django les lit à la demande)."""
    return list(RENDER_MODES.items())


def new_document(*, media: str, width: int, height: int, fps: float = 0.0,
                 frame_count: int = 1, engine: str = '', models=(), classes=(),
                 prompt: str = '') -> dict:
    """Un document vide, prêt à recevoir ses frames (`add`)."""
    return {'kind': KIND, 'version': VERSION, 'media': media, 'width': int(width or 0),
            'height': int(height or 0), 'fps': float(fps or 0.0),
            'frame_count': int(frame_count or 0), 'engine': engine, 'models': list(models),
            'classes': list(classes), 'prompt': prompt or '', 'frames': []}


def detection(*, box, label: str = '', conf: float = 1.0, track=None, polygons=None, scored: bool = True) -> dict:
    """Une détection au format du document : entiers pour les pixels, confiance arrondie. `scored=False` :
    le modèle ne note pas ses boîtes, sa confiance de 1 ne dit rien (elle ne prouve aucune exception)."""
    entry = {'label': str(label or ''), 'conf': round(float(conf), 3),
             'box': [int(round(float(v))) for v in list(box)[:4]]}
    if track is not None:
        entry['track'] = str(track)
    if polygons:
        entry['polygons'] = polygons
    if not scored:
        entry['scored'] = False
    return entry


def text_span(*, start: int, end: int, label: str, conf: float = 1.0, sources=()) -> dict:
    """Une détection dans un TEXTE (2026-10-28, ROADMAP §16.4bis) : le passage `[start, end[` en
    index de caractères du segment, à la place de la boîte d'une image. Même document, même
    lecture, mêmes corrections : `media` vaut `text`, et la « frame » est le SEGMENT de texte (le
    texte entier, ou une page / un paragraphe d'un document). `sources` nomme les détecteurs qui
    l'ont vu (l'union les réunit)."""
    entry = {'label': str(label or ''), 'conf': round(float(conf), 3),
             'span': [int(start), int(end)]}
    if sources:
        entry['sources'] = sorted(set(sources))
    return entry


def add(doc: dict, frame_index: int, detections) -> None:
    """Range les détections d'UNE frame (rien n'est écrit pour une frame vide). Deux appels
    pour la même frame (deux modèles) se réunissent."""
    found = [d for d in (detections or []) if d]
    if not found:
        return
    index = doc.setdefault('_index', {})
    at = index.get(frame_index)
    if at is None:
        index[frame_index] = len(doc['frames'])
        doc['frames'].append({'i': int(frame_index), 'd': found})
    else:
        doc['frames'][at]['d'].extend(found)


def merge(docs) -> dict:
    """L'UNION de documents du même média (2026-10-10) — un par détecteur d'un ensemble : leurs
    frames réunies, leurs modèles et moteurs listés. Rien n'est dédoublonné : deux détecteurs
    qui voient la même plaque la floutent deux fois au même endroit, ce qui ne coûte rien, alors
    qu'une fusion approximative pourrait rogner une zone. Un seul document : rendu tel quel."""
    docs = [d for d in docs if d]
    if len(docs) == 1:
        return docs[0]
    if not docs:
        raise ValueError("merge : aucun document à réunir")
    first = docs[0]
    union = new_document(
        media=first['media'], width=first['width'], height=first['height'], fps=first['fps'],
        frame_count=max(d.get('frame_count') or 0 for d in docs),
        engine='+'.join(dict.fromkeys(d.get('engine') or '' for d in docs if d.get('engine'))),
        models=[m for d in docs for m in d.get('models') or []],
        classes=list(dict.fromkeys(c for d in docs for c in d.get('classes') or [])),
        prompt=next((d['prompt'] for d in docs if d.get('prompt')), ''))
    union['tag'] = 'multi-model'
    # Des détecteurs de cadences différentes (2026-11-19 : LocateAnything une image par seconde,
    # YOLO toutes) : l'union se lit au pas le plus LARGE — sur-flouter un trou ne coûte rien.
    step = max(decimation_of(d) for d in docs)
    if step > 1:
        union['decimation'] = step
    # Le PLANCHER de l'union (2026-11-25) : le plus HAUT de ses détecteurs — en dessous, l'un d'eux
    # n'a rien gardé (SAM3 garde son seuil propre). Un document qui ne dit pas le sien : aucun.
    floors = [floor_of(d) for d in docs]
    if all(f is not None for f in floors):
        union['conf_floor'] = max(floors)
    # La COUPE (2026-12-01) : tous les détecteurs ont reçu les mêmes plages gardées.
    if first.get('kept'):
        union['kept'] = first['kept']
    for d in docs:
        for frame in d.get('frames') or []:
            add(union, frame['i'], [dict(det) for det in frame.get('d') or []])
    return union


#: Recouvrement à partir duquel un RETRAIT humain désigne une détection : assez haut pour ne pas
#: emporter un voisin dans une foule, assez bas pour survivre à une détection relancée dont la
#: boîte a bougé de quelques pixels.
CORRECTION_MIN_IOU = 0.5


def _iou(a, b) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _span_iou(a, b) -> float:
    """Le recouvrement de deux passages `[start, end]` — l'IoU d'une boîte, sur une dimension
    (la brique des intervalles, que les marques d'un axe emploient aussi)."""
    return overlap_ratio(a, b)


def _same_place(entry: dict, removal: dict) -> bool:
    """Un retrait désigne-t-il cette détection ? Passage contre passage (texte), boîte contre
    boîte (image) — jamais l'un contre l'autre."""
    if 'span' in removal:
        return 'span' in entry and _span_iou(entry['span'], removal['span']) >= CORRECTION_MIN_IOU
    return 'box' in entry and _iou(entry['box'], removal['box']) >= CORRECTION_MIN_IOU


def apply_corrections(doc: dict, corrections) -> dict:
    """Le document CORRIGÉ par l'humain (2026-10-10, chantier SURFACES) — une copie, l'original
    reste celui du détecteur. Les corrections vivent À PART (décision de Fabien) pour survivre à
    une détection relancée et servir de vérité terrain :

        {"added":   [{"i": frame, "box": [x1, y1, x2, y2], "label": "face"}],
         "removed": [{"i": frame, "box": [x1, y1, x2, y2]}]}

    Un retrait ôte, sur sa frame, les détections qui le recouvrent à `CORRECTION_MIN_IOU` ; un
    ajout entre avec `manual: True` et une confiance de 1. Déplacer une boîte = la retirer et
    l'ajouter ailleurs. Un document de TEXTE (2026-10-28) se corrige pareil, par `span` au lieu de
    `box` : `{"i": segment, "span": [start, end], "label": "PERSON"}`."""
    corrections = corrections or {}
    removed, added = corrections.get('removed') or [], corrections.get('added') or []
    if not removed and not added:
        return doc
    fixed = {k: v for k, v in doc.items() if not k.startswith('_') and k != 'frames'}
    fixed['frames'] = []
    gone = {}
    for r in removed:
        gone.setdefault(int(r['i']), []).append(r)
    for frame in doc.get('frames') or []:
        kept = [d for d in frame.get('d') or []
                if not any(_same_place(d, r) for r in gone.get(int(frame['i']), ()))]
        add(fixed, frame['i'], [dict(d) for d in kept])
    for a in added:
        if 'span' in a:
            entry = text_span(start=a['span'][0], end=a['span'][1],
                              label=a.get('label') or 'PERSON')
        else:
            entry = detection(box=a['box'], label=a.get('label') or 'face', conf=1.0)
        entry['manual'] = True
        add(fixed, int(a['i']), [entry])
    fixed['corrected'] = {'added': len(added), 'removed': len(removed)}
    return fixed


def boxes_at(doc: dict, *, width: float = 0, frame: int = 0) -> list:
    """Les `(box, conf)` d'UNE frame, ramenées à la largeur `width` (0 = telles quelles) — pour
    confronter des documents d'un même sujet pris à des tailles différentes (une image et ses
    versions agrandies)."""
    scale = (float(width) / float(doc.get('width') or width)) if width else 1.0
    return [([v * scale for v in d['box']], d.get('conf', 1.0))
            for f in doc.get('frames') or [] if int(f['i']) == frame for d in f.get('d') or []]


#: Recouvrement à partir duquel deux détecteurs désignent le même objet dans un ACCORD. Plus bas
#: que celui d'un banc à vérité (0,5) : un visage de quelques pixels, vu à deux tailles d'image,
#: se décale d'un ou deux pixels, ce qui suffit à faire tomber l'IoU d'une petite boîte.
AGREEMENT_IOU = 0.3


def support(items, *, iou: float = AGREEMENT_IOU) -> list:
    """L'ACCORD géométrique entre sorties (`WAMA_QUALITE` M2/M6, 2026-10-16) — les objets que
    plusieurs sorties désignent, et lesquelles.

    `items` : des `(clé, box)` sur une même image et dans les mêmes coordonnées ; la clé nomme la
    sortie (un détecteur, ou un couple détecteur × version de l'image). Regroupement glouton : une
    boîte rejoint l'objet qu'elle recouvre le plus (au moins `iou`), sinon en ouvre un. Rend
    `[{'box', 'keys'}]`, `keys` = l'ensemble des clés qui l'ont vu.

    ⚠ Le SUPPORT d'un objet dit combien de sorties le voient, pas s'il existe : deux détecteurs
    de même lignée partagent leurs biais. Un signal d'attention, jamais un classement seul."""
    groups = []
    for key, box in items:
        best, best_iou = None, iou
        for g in groups:
            value = _iou(box, g['box'])
            if value >= best_iou:
                best, best_iou = g, value
        if best is None:
            groups.append({'box': list(box), 'keys': {key}})
        else:
            best['keys'].add(key)
    return groups


def write(path: str, doc: dict) -> str:
    """Écrit le document (frames ordonnées) ; rend le chemin."""
    clean = {k: v for k, v in doc.items() if not k.startswith('_')}
    clean['frames'] = sorted(clean.get('frames') or [], key=lambda f: f['i'])
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, 'w', encoding='utf-8') as out:
        json.dump(clean, out, separators=(',', ':'), ensure_ascii=False)
    return path


def read(path: str) -> dict:
    """Lit un document ; lève `ValueError` si ce n'en est pas un."""
    with open(path, encoding='utf-8') as source:
        doc = json.load(source)
    if not isinstance(doc, dict) or doc.get('kind') != KIND:
        raise ValueError(f"{os.path.basename(path)} : pas un document de détections")
    return doc


def decimation_of(doc: dict) -> int:
    """Le PAS d'analyse du document : une image analysée sur N (1 : toutes) — ce que le
    détecteur a posé (`DetectionBackend.decimation_for`)."""
    try:
        return max(1, int(doc.get('decimation') or 1))
    except (TypeError, ValueError):
        return 1


def count(doc: dict) -> int:
    """Le nombre de détections du document (toutes frames)."""
    return sum(len(f.get('d') or []) for f in doc.get('frames') or [])


def common_label(label: str) -> str:
    """Le nom COMMUN d'un libellé de détection (`model_coverage.canonical_class`) : le nom de
    classe d'un modèle (`License_Plate`) et le concept d'une description (`license plate`)
    désignent le même objet, et une card n'en montre qu'un (2026-11-24). Vide reste vide."""
    if not label:
        return ''
    from wama.common.services.model_coverage import canonical_class
    return canonical_class(label)


def labels(doc: dict) -> list:
    """Les LIBELLÉS que porte le document, sous leur nom COMMUN (`common_label`), dans l'ordre où
    ils apparaissent — ce qu'un détecteur a réellement trouvé : le nom de classe pour un modèle à
    classes fixes, le concept du prompt pour un modèle qui lit une description (SAM3,
    LocateAnything). Un libellé vide n'en est pas un."""
    seen = []
    for frame in doc.get('frames') or []:
        for det in frame.get('d') or []:
            label = common_label(det.get('label') or '')
            if label and label not in seen:
                seen.append(label)
    return seen


def without_labels(doc: dict, skip) -> dict:
    """Le document SANS les détections dont le libellé est dans `skip` — une copie, l'original
    intact (2026-11-19 : « ce qu'on floute », choisi parmi ce qui a été détecté, sans redétecter).
    Comparaison au nom COMMUN (`common_label`, 2026-11-24) : décocher `license plate` laisse net
    le `License_Plate` d'un modèle à classes comme celui d'une description ; un nom gardé avant
    cette date (`human face`) vaut toujours. `skip` vide : le document tel quel."""
    skip = {common_label(str(s)) for s in (skip or ()) if s}
    if not skip:
        return doc
    out = dict(doc)
    out['frames'] = []
    for frame in doc.get('frames') or []:
        kept = [d for d in frame.get('d') or [] if common_label(d.get('label') or '') not in skip]
        if kept:
            out['frames'].append({**frame, 'd': kept})
    return out


def _thresholds_by_label(floors) -> dict:
    """{nom commun: seuil} de `floors` ({classe: seuil}, une classe sous n'importe quelle
    écriture : `plate` règle aussi le `License_Plate` d'un modèle)."""
    return {common_label(str(name)): float(value) for name, value in (floors or {}).items()}


def threshold_of(det: dict, threshold: float, floors: dict | None = None) -> float:
    """Le SEUIL de floutage qui juge `det` : celui de sa classe dans `floors`, sinon `threshold`."""
    return _thresholds_by_label(floors).get(common_label(det.get('label') or ''),
                                            float(threshold or 0.0))


def threshold_payload(threshold: float, floors: dict | None = None) -> dict:
    """Les seuils de floutage tels qu'un DESSIN du navigateur les lit (2026-11-25 : l'aperçu et la
    page d'édition montrent tout, ce qui est sous le seuil en pointillé) — `{threshold, classes:
    {nom commun: seuil}, names: {écriture normalisée: nom commun}}` ; la règle côté navigateur est
    `WamaPreviewOverlay.belowThreshold`, la jumelle de `threshold_of`."""
    from wama.common.services.model_coverage import canonical_names
    return {'threshold': float(threshold or 0.0), 'classes': _thresholds_by_label(floors),
            'names': canonical_names()}


def confident(doc: dict, threshold: float, floors: dict | None = None) -> dict:
    """Le document sans les détections sous le seuil de LEUR classe (`floors`, au nom commun),
    sinon sous `threshold` — une copie, l'original intact ; une détection sans confiance est
    gardée. Une détection d'un OBJET vu plus d'une fois se juge à la confiance de l'objet
    (`object_conf`, `with_object_conf`, 2026-11-26) : un objet sûr reste flouté là où sa
    confiance faiblit. LA règle du seuil de floutage (2026-11-25, `ROADMAP §17quater`, décision de Fabien :
    « un seuil par classe, réglé à côté de ce qu'on floute ») : portée du cam_analyzer
    (`display_anonymization.confident`, 2026-10-28), qui y délègue. Filtrée AVANT l'interpolation :
    une fausse détection écartée n'est pas prolongée en bande floutée."""
    default = float(threshold or 0.0)
    by_label = _thresholds_by_label(floors)
    frames = []
    for frame in doc.get('frames') or []:
        kept = [d for d in frame.get('d') or []
                if float(d.get('object_conf', d.get('conf', 1.0)))
                >= by_label.get(common_label(d.get('label') or ''), default)]
        if kept:
            frames.append(dict(frame, d=kept))
    return dict(doc, frames=frames)


def _attribute_values(doc: dict, name: str, order) -> list:
    """Les valeurs de l'attribut `name` (`detection_attributes`) que portent les détections, dans
    l'ordre du vocabulaire de l'attribut."""
    seen = {(det.get('attrs') or {}).get(name)
            for frame in doc.get('frames') or [] for det in frame.get('d') or []}
    return [value for value in order if value in seen]


def colors(doc: dict) -> list:
    """Les COULEURS majoritaires des objets qualifiés (2026-11-24, `ROADMAP §17quater` B)."""
    from wama.common.utils.detection_attributes import COLORS
    return _attribute_values(doc, 'color', COLORS)


def sizes(doc: dict) -> list:
    """Les TAILLES des objets qualifiés (petit, moyen, grand)."""
    from wama.common.utils.detection_attributes import SIZES
    return _attribute_values(doc, 'size', SIZES)


def planes(doc: dict) -> list:
    """Les PLANS des objets qualifiés (premier plan, arrière-plan)."""
    from wama.common.utils.detection_attributes import PLANES
    return _attribute_values(doc, 'plane', PLANES)


def _own_value(det: dict, name: str):
    """Ce que CETTE image prouve de l'attribut `name`, ou None : une couleur lue dans une boîte peut être celle du
    décor (`color_sure`), un plan ou une profondeur repris de l'objet (`plane_inherited`, la profondeur est mesurée
    une image par seconde) n'y ont pas été vus."""
    attrs = det.get('attrs') or {}
    if (name == 'color' and not attrs.get('color_sure')) or (name in ('plane', 'depth') and attrs.get('plane_inherited')):
        return None
    return attrs.get(name)


def _proof_reach(doc: dict) -> int:
    """Le nombre d'images autour desquelles une mesure prouve encore : une seconde, plus le pas d'analyse (une mesure
    « par seconde » tombe sur l'image ANALYSÉE qui suit) — au-delà, la piste a pu passer à quelqu'un d'autre."""
    from math import ceil
    pace = decimation_of(doc)
    return max(SPARE_LASTING, ceil(float(doc.get('fps') or 0)) + pace - 1, pace)


def _proven_near(doc: dict, read, holds) -> set:
    """Les `id(détection)` dont l'objet a été lu (`read(détection)`, None : rien) à portée de leur image
    (`_proof_reach`), toutes ces lectures répondant à `holds`."""
    from bisect import bisect_left, bisect_right
    object_of, reach, readings, at = object_keys(doc), _proof_reach(doc), {}, {}
    for index, dets in sorted(_frames_of(doc).items()):
        for det in dets:
            at[id(det)] = index
            value = read(det)
            if value is not None:
                readings.setdefault(object_of.get(id(det)), []).append((index, bool(holds(value))))
    proven = set()
    for one, index in at.items():
        seen = readings.get(object_of.get(one)) or []
        near = seen[bisect_left(seen, (index - reach, False)):bisect_right(seen, (index + reach, True))]
        if near and all(held for _index, held in near):
            proven.add(one)
    return proven


def without_attributes(doc: dict, skip, *, sharp: bool = False) -> dict:
    """Le document SANS les détections dont un attribut vaut une valeur écartée — `skip` :
    `{attribut: [valeurs]}` (`{'color': ['red'], 'plane': ['background']}`). Une copie, l'original
    intact, comme `without_labels`. Une détection qui ne porte pas l'attribut (pas qualifiée, trop
    petite pour dire sa couleur) n'est JAMAIS écartée : ce qu'on n'a pas vu n'est pas laissé net.
    `sharp` (`within_request`) : la sélection est ce qui RESTE NET — n'y reste que ce dont une autre valeur
    est prouvée (`_proven_near`), et une zone posée à la main."""
    skip = {name: set(values) for name, values in (skip or {}).items() if values}
    if not skip:
        return doc
    out = dict(doc)
    out['frames'] = []
    proofs = [_proven_near(doc, lambda det, name=name: _own_value(det, name), lambda value, values=values: value not in values)
              for name, values in skip.items()] if sharp else []
    for frame in doc.get('frames') or []:
        kept = [d for d in frame.get('d') or []
                if (d.get('manual') or all(id(d) in proven for proven in proofs) if sharp else
                    not any((d.get('attrs') or {}).get(name) in values for name, values in skip.items()))]
        if kept:
            out['frames'].append({**frame, 'd': kept})
    return out


#: L'étendue du curseur de PROFONDEUR, en MÈTRES depuis la caméra (2026-12-01, décision de
#: Fabien : « si la sélection est de 10 à 20 m, on prend de 0 à 10 et de 20 m à l'infini ») —
#: ses deux BOUTS sont OUVERTS : une poignée posée au plus près vaut « dès 0 m », une poignée posée
#: au plus loin vaut « jusqu'à l'infini » (`within_depth_span`). Échelle logarithmique au curseur
#: (`Param.scale`) : de 0,5 à 2 m y prend autant de place que de 25 à 100 m.
DEPTH_SPAN_M = (0.5, 100)
#: …et, quand le modèle ne mesure PAS en mètres (2026-12-01, décision (a) de Fabien : « on pourrait
#: remplacer les mètres sur le curseur par ce que sait faire le modèle »), la POSITION de chaque
#: objet entre le plus proche (0) et le plus lointain (100) du document, sur une échelle
#: logarithmique — ce qu'un tel modèle sait dire (l'ordre), mesuré : ZoeDepth classe bien dans une
#: image, mais son échelle varie d'un facteur ~3 d'une image à l'autre (`ROADMAP §17quater`).
DEPTH_SCALE = 100
#: Les UNITÉS d'une plage de profondeur, portées par sa valeur (`{'unit': …}`) — celles que le
#: curseur affiche : les mètres d'un modèle métrique, les positions relatives (en %) sinon.
#: `depth_unit` dit celle d'un document.
DEPTH_UNIT_METRES, DEPTH_UNIT_RELATIVE = 'm', '%'


def _measured_depths(doc: dict) -> dict:
    """`{id(détection): profondeur}` de chaque détection dont l'OBJET porte une profondeur
    (`attrs.depth`, `detection_attributes`) — par OBJET, la médiane de ses mesures
    (`_object_measures`) : un objet d'une vidéo garde sa distance d'une image à l'autre, comme pour
    un rang. Dans l'unité du modèle, quelle qu'elle soit."""
    return {det_id: measures['depth'] for det_id, measures in _object_measures(doc).items()
            if (measures.get('depth') or 0) > 0}


def _object_depths(doc: dict) -> dict:
    """`_measured_depths` quand elles sont en MÈTRES (`depth_metric`, posé par la qualification
    d'après le modèle, `depth_engine.DEPTH_MODELS[…]['metric_scale']`), sinon vide : une
    profondeur à une échelle près ne se borne pas en mètres."""
    return _measured_depths(doc) if doc.get('depth_metric') else {}


def _depth_positions(doc: dict) -> dict:
    """`{id(détection): position}` — la place de chaque objet mesuré entre le plus proche (0) et le
    plus lointain (`DEPTH_SCALE`) du document, sur une échelle LOGARITHMIQUE (des objets à 2, 5, 10
    et 30 m se rangent à 0, 34, 59 et 100) : elle ne dépend pas de l'unité du modèle. Vide sans
    deux profondeurs distinctes."""
    from math import log
    depths = _measured_depths(doc)
    if not depths:
        return {}
    near, far = min(depths.values()), max(depths.values())
    if far <= near:
        return {}
    return {det_id: DEPTH_SCALE * (log(depth) - log(near)) / (log(far) - log(near))
            for det_id, depth in depths.items()}


def depth_positions(doc: dict) -> list:
    """Les POSITIONS relatives des objets (entières, sans doublon) — les repères du curseur quand
    le modèle ne mesure pas en mètres. `[]` sans plan à choisir."""
    return sorted({int(round(position)) for position in _depth_positions(doc).values()})


def depth_unit(doc: dict) -> list:
    """L'UNITÉ dans laquelle la profondeur de ce document se borne — `['m']` (un modèle métrique),
    `['%']` (un autre : positions relatives), `[]` sans profondeur. Une liste : c'est une propriété de sortie
    (`process_runs.OUTPUT_PROPERTIES`), que lit la variante d'un réglage (`Param.variants_from`)."""
    if not _measured_depths(doc):
        return []
    return [DEPTH_UNIT_METRES if doc.get('depth_metric') else DEPTH_UNIT_RELATIVE]


def depth_shown(meters: float) -> float:
    """Une distance telle qu'elle est MONTRÉE et comparée : deux chiffres significatifs (0,534 →
    0,53 ; 1,27 → 1,3 ; 12,4 → 12 ; 57,3 → 57) — la précision d'une profondeur monoculaire, et
    celle du curseur (`wama-params.js`, `_roundShown`)."""
    return float(f'{float(meters):.2g}')


def depth_meters(doc: dict) -> list:
    """Les DISTANCES des objets du document en mètres (2026-12-01, à la place des positions de 0 à
    100 du 2026-11-28), arrondies comme le curseur les montre, sans doublon, de la plus proche à la
    plus lointaine — ce qu'un curseur de plage montre sous lui (`Param.options_from`) pour qu'on
    voie où sont les objets. `[]` sans profondeur en mètres."""
    return sorted({depth_shown(depth) for depth in _object_depths(doc).values()})


def _span_unit(span) -> str:
    """L'unité que porte la valeur d'une plage — les mètres quand elle ne le dit pas (la valeur
    d'avant l'unité, 2026-12-01, n'existait qu'en mètres)."""
    return (span or {}).get('unit') or DEPTH_UNIT_METRES


def within_depth_span(doc: dict, span, *, sharp: bool = False) -> dict:
    """Le document SANS les objets hors de la PLAGE de profondeur choisie — `span` : la valeur
    d'un réglage `interval` (`{'low', 'high', 'unit'}` ; `'outside': True` pour garder ce qui est
    hors d'elle ; `{}` : tout), dans l'une des deux unités :
      • `'m'` : des mètres sur `DEPTH_SPAN_M`, dont les bouts sont OUVERTS (`low` au plus près =
        dès 0 m, `high` au plus loin = jusqu'à l'infini) — un document qui n'est pas en mètres ne
        se borne pas ainsi ;
      • `'%'` : des positions de 0 à `DEPTH_SCALE` entre les objets du document (`_depth_positions`).
    Une copie, l'original intact, comme `without_labels`. Un objet sans profondeur (pas qualifié,
    jamais mesuré) n'est JAMAIS écarté, et un document qui ne se borne pas dans l'unité de la plage
    reste entier : ce qu'on n'a pas vu n'est pas laissé net. `sharp` (`within_request`) : la sélection est
    ce qui RESTE NET — il faut l'avoir mesuré dans la plage autour de cette image (`_proven_near`) ; sans profondeur
    lisible, ou sur une vidéo qui n'est pas en mètres (son échelle varie d'une image à l'autre), plus rien n'en
    est, sauf une zone posée à la main."""
    reading = _span_reading(span, doc) if span else None
    if reading is None and not (sharp and span):
        return doc
    inside, values = reading or (None, {})
    outside = bool(span.get('outside'))
    proven = set()
    if sharp and reading and (doc.get('depth_metric') or doc.get('media') != 'video'):
        metres = _span_unit(span) == DEPTH_UNIT_METRES
        proven = _proven_near(doc, (lambda det: _own_value(det, 'depth')) if metres else (lambda det: values.get(id(det))),
                              lambda value: inside(value) != outside)
    out = dict(doc)
    out['frames'] = []
    for frame in doc.get('frames') or []:
        kept = []
        for det in frame.get('d') or []:
            value = values.get(id(det))
            if det.get('manual') or id(det) in proven if sharp else value is None or inside(value) != outside:
                kept.append(det)
        if kept:
            out['frames'].append({**frame, 'd': kept})
    return out


def _span_reading(span, doc: dict):
    """`(est_dedans(valeur), {id(détection): valeur})` d'une plage lue sur un document, dans l'UNITÉ
    de la plage — ou None quand le document ne se borne pas dans cette unité (ou la plage est
    illisible). Une seule lecture pour la plage (`within_depth_span`) et sa traduction
    (`convert_depth_span`) : les bouts ouverts des mètres, l'arrondi tel qu'il est montré (la borne
    incluse l'est vraiment)."""
    unit = _span_unit(span)
    nearest, farthest = DEPTH_SPAN_M if unit == DEPTH_UNIT_METRES else (0, DEPTH_SCALE)
    try:
        low, high = float(span.get('low', nearest)), float(span.get('high', farthest))
    except (AttributeError, TypeError, ValueError):
        return None
    if unit == DEPTH_UNIT_METRES:
        low = 0.0 if low <= nearest else low
        high = float('inf') if high >= farthest else high
        values, shown = _object_depths(doc), depth_shown
    else:
        values, shown = _depth_positions(doc), (lambda position: round(position))
    if not values:
        return None
    return (lambda value: low <= shown(value) <= high), values


def _values_by_object(doc: dict, unit: str) -> dict:
    """`{clé d'objet: valeur}` dans `unit` — la clé d'`object_keys`, la même d'une qualification à
    l'autre des mêmes détections (une piste, ou la chaîne de ses maillons)."""
    values = _object_depths(doc) if unit == DEPTH_UNIT_METRES else _depth_positions(doc)
    if not values:
        return {}
    object_of = object_keys(doc)
    return {object_of[id(det)]: values[id(det)]
            for frame in doc.get('frames') or [] for det in frame.get('d') or []
            if id(det) in values and id(det) in object_of}


def convert_depth_span(span, before: dict, after: dict, unit: str):
    """La même plage dans l'autre UNITÉ, traduite PAR LES OBJETS (2026-12-01, décision (a) de
    Fabien : au changement de modèle de profondeur, on garde les objets choisis, pas les nombres).
    Les objets de la plage dans le document d'AVANT (`_span_reading`), retrouvés par leur clé
    (`object_keys`) dans celui d'APRÈS, en donnent les bornes : la plus proche et la plus lointaine
    de leurs nouvelles valeurs (revérification du 2026-12-02 : la première version traduisait par
    l'étendue du seul ancien document, qui ne garantissait pas les mêmes objets). Un bout OUVERT
    reste ouvert, l'inversion est gardée. ⚠ Au plus près : si le nouveau modèle ne range pas les
    objets dans le même ORDRE, un objet étranger peut tomber entre les bornes. Aucun objet commun
    (une détection refaite entre-temps) : la correspondance par l'étendue d'un document en mètres
    (`_by_extent`). Plage vide, déjà dans l'unité, ou rien pour traduire : `span` tel quel."""
    if not span or _span_unit(span) == unit:
        return span
    reading = _span_reading(span, before)
    now = _values_by_object(after, unit)
    if reading is not None and now:
        inside, values = reading
        object_of = object_keys(before)
        chosen = {object_of[det_id] for det_id, value in values.items()
                  if det_id in object_of and inside(value)}
        kept = [now[key] for key in chosen if key in now]
        if kept:
            return _bounded(span, unit, min(kept), max(kept))
    basis = before if before.get('depth_metric') else after
    return _by_extent(span, basis, unit)


def _span_is_open(span) -> tuple:
    """`(bas ouvert, haut ouvert)` d'une plage dans son unité : en mètres, une borne posée au bout
    de `DEPTH_SPAN_M` (le bas au plus près, le haut au plus loin — chacun de SON côté) ; en
    positions, au bout de l'échelle."""
    unit = _span_unit(span)
    nearest, farthest = DEPTH_SPAN_M if unit == DEPTH_UNIT_METRES else (0, DEPTH_SCALE)
    return (float(span.get('low', nearest)) <= nearest, float(span.get('high', farthest)) >= farthest)


def _bounded(span, unit: str, low: float, high: float) -> dict:
    """La plage traduite `[low, high]` dans `unit`, ses bouts ouverts gardés ouverts, arrondie comme
    elle est montrée, l'inversion gardée."""
    open_low, open_high = _span_is_open(span)
    if unit == DEPTH_UNIT_METRES:
        nearest, farthest = DEPTH_SPAN_M
        low = nearest if open_low else min(farthest, max(nearest, depth_shown(low)))
        high = farthest if open_high else min(farthest, max(nearest, depth_shown(high)))
    else:
        low = 0 if open_low else int(round(min(DEPTH_SCALE, max(0, low))))
        high = DEPTH_SCALE if open_high else int(round(min(DEPTH_SCALE, max(0, high))))
    out = {k: v for k, v in span.items() if k == 'outside'}
    out.update(low=low, high=high, unit=unit)
    return out


def _by_extent(span, doc: dict, unit: str):
    """Le repli de `convert_depth_span` : la correspondance par l'ÉTENDUE d'un document en mètres
    (`_depth_positions` : la position d'une distance entre l'objet le plus proche et le plus
    lointain, log). Sans document en mètres, `span` tel quel."""
    from math import exp, log
    if not doc.get('depth_metric'):
        return span
    depths = _measured_depths(doc)
    if not depths or max(depths.values()) <= min(depths.values()):
        return span
    near, far = min(depths.values()), max(depths.values())
    nearest, farthest = DEPTH_SPAN_M
    if unit == DEPTH_UNIT_RELATIVE:
        def convert(metres):
            return DEPTH_SCALE * (log(max(metres, 1e-6)) - log(near)) / (log(far) - log(near))
        low, high = float(span.get('low', nearest)), float(span.get('high', farthest))
    else:
        def convert(position):
            return near * exp(position / DEPTH_SCALE * (log(far) - log(near)))
        low, high = float(span.get('low', 0)), float(span.get('high', DEPTH_SCALE))
    return _bounded(span, unit, convert(low), convert(high))


# ── La PLACE d'un objet dans l'image (2026-12-05, `ROADMAP §17bis`) ────────────────────────────────
# Une position est une mesure DÉRIVÉE de la géométrie (`WAMA_DATA_WORLD §9septies`) : le centre de
# l'objet — celui de sa surface quand il a un contour (`shape_centre`) — en % de la largeur (`x`,
# depuis la gauche) et de la hauteur (`y`, depuis le haut). Décisions de Fabien du même jour :
# relative à l'IMAGE ; un objet à cheval sur le bord d'une zone se juge à son centre ; et il se juge
# sur l'IMAGE DE RÉFÉRENCE, celle où l'utilisateur a défini sa sélection — un objet qui n'y est pas,
# ou qui n'entre dans la zone que plus tard, n'est pas pris en compte (sinon des passants qui
# traversent l'image de gauche à droite finiraient tous dedans). Choisi là, l'objet est SUIVI.

#: L'étendue d'une position : de 0 (gauche, haut) à 100 (droite, bas).
POSITION_SCALE = 100


def position_of(doc: dict, det: dict):
    """`(x, y)` du centre de `det`, en % de l'image du document — None sans géométrie ni taille."""
    from wama_data.functions.geometry.shapes import shape_centre
    width, height = float(doc.get('width') or 0), float(doc.get('height') or 0)
    centre = shape_centre(det.get('polygons'), det.get('box'))
    if centre is None or width <= 0 or height <= 0:
        return None
    return POSITION_SCALE * centre[0] / width, POSITION_SCALE * centre[1] / height


def reference_frame(doc: dict, time=None):
    """L'index de l'IMAGE DE RÉFÉRENCE d'une sélection par position : l'image analysée la plus proche de
    `time` (secondes) — à au plus une décimation près, sinon None (aucune image lue là). Une image
    fixe : sa seule image. `time` absent : None — chaque objet se juge alors à sa PREMIÈRE image (une
    sélection faite sans image montrée : la modale, l'assistant, un lot)."""
    analysed = sorted({int(frame.get('i') or 0) for frame in doc.get('frames') or []})
    if not analysed:
        return None
    if doc.get('media') != 'video':
        return analysed[0]
    try:
        fps = float(doc.get('fps') or 0)
        target = float(time) * fps if time is not None and fps > 0 else None
    except (TypeError, ValueError):
        return None
    if target is None:                               # sans temps, ou sans cadence pour le traduire
        return None
    nearest = min(analysed, key=lambda i: abs(i - target))
    return nearest if abs(nearest - target) <= max(1, decimation_of(doc)) else None


def reference_positions(doc: dict, time=None, object_of: dict = None) -> dict:
    """`{clé d'objet: {'x', 'y', 'box', 'label'}}` — où est chaque objet sur l'image de référence
    (`reference_frame`) ; un objet qui n'y est pas n'a pas d'entrée. Sans image de référence
    (`time` absent), chaque objet à sa première image. Une zone posée à la main n'est pas un objet
    qu'on place : elle reste, toujours."""
    object_of = object_keys(doc) if object_of is None else object_of
    fixed = reference_frame(doc, time)
    if fixed is None and time is not None and doc.get('media') == 'video':
        return {}
    out = {}
    for frame in sorted(doc.get('frames') or [], key=lambda f: int(f.get('i') or 0)):
        if fixed is not None and int(frame.get('i') or 0) != fixed:
            continue
        for det in frame.get('d') or []:
            key = object_of.get(id(det))
            place = None if det.get('manual') else position_of(doc, det)
            if key is None or key in out or place is None:
                continue
            out[key] = {'x': place[0], 'y': place[1], 'box': det.get('box'), 'i': int(frame.get('i') or 0),
                        'label': common_label(det.get('label') or '')}
    return out


#: Le nombre d'objets qu'une boîte des axes de l'image montre au plus (`object_places`) : au-delà, un
#: nuage de points ne dit plus où sont les objets, et le schéma servi grossirait pour rien.
PLACES_SHOWN = 400


def object_places(doc: dict) -> list:
    """`[[x, y, z]]` — où est chaque OBJET du document (2026-12-07, la boîte des axes de l'image,
    `ROADMAP §17bis`) : `x`, `y` la place de son centre en % de l'image à sa PREMIÈRE image (celle
    d'une sélection faite sans image, `reference_positions`) ; `z` sa profondeur dans l'unité où le
    document se borne (`depth_unit` : des mètres comme le curseur les montre, sinon sa position entre le
    plus proche et le plus lointain), None sans profondeur. Au plus `PLACES_SHOWN`, pris à intervalles
    réguliers dans l'ordre d'apparition. Une propriété de sortie (`process_runs.OUTPUT_PROPERTIES`), lue
    par `Param.places_from`."""
    object_of = object_keys(doc)
    places = reference_positions(doc, None, object_of)
    unit = (depth_unit(doc) or [None])[0]
    depths = _values_by_object(doc, unit) if unit else {}
    shown = depth_shown if unit == DEPTH_UNIT_METRES else (lambda position: round(position))
    rows = [[round(place['x'], 1), round(place['y'], 1),
             shown(depths[key]) if key in depths else None]
            for key, place in places.items()]                   # dans l'ordre d'apparition
    if len(rows) > PLACES_SHOWN:
        rows = [rows[int(k * len(rows) / PLACES_SHOWN)] for k in range(PLACES_SHOWN)]
    return rows


def _zone_reading(span):
    """`est_dedans(valeur)` d'une plage de position (`{'low', 'high', 'outside'?}` en %), ou None
    quand elle ne borne rien (`{}`, illisible)."""
    if not span:
        return None
    try:
        low, high = float(span.get('low', 0)), float(span.get('high', POSITION_SCALE))
    except (AttributeError, TypeError, ValueError):
        return None
    outside = bool(span.get('outside'))
    return lambda value: (low <= value <= high) != outside


def zone_reference(*spans):
    """Le temps (secondes) de l'image où la zone a été définie — `time`, porté par la valeur d'une plage
    de position quand une page la règle sur une image montrée ; None sinon."""
    for span in spans:
        if isinstance(span, dict) and span.get('time') is not None:
            return span['time']
    return None


def within_zone(doc: dict, x_span=None, y_span=None, time=None) -> dict:
    """Le document réduit aux objets dont le CENTRE est dans la ZONE sur l'image de référence
    (2026-12-05, `ROADMAP §17bis`) — `x_span` / `y_span` : deux réglages `interval` en % de la
    largeur et de la hauteur (`{}` : pas de borne sur cet axe ; `'outside'` : hors de la plage),
    combinés en ET (une zone rectangulaire, `WAMA_DATA_WORLD §9septies`). `time` : le temps de
    l'image de référence, sinon celui que portent les plages (`zone_reference`).

    Un objet choisi l'est sur TOUTES ses images (il est suivi, `object_keys`) ; un objet absent de
    l'image de référence, ou qui n'entre dans la zone qu'ensuite, ne l'est pas (décision de Fabien).
    Une zone posée à la main reste. Une copie, l'original intact, comme `within_depth_span` ; sans
    zone, `doc` lui-même."""
    reads = [(axis, reading) for axis, reading in (('x', _zone_reading(x_span)), ('y', _zone_reading(y_span)))
             if reading is not None]
    if not reads:
        return doc
    time = zone_reference(x_span, y_span) if time is None else time
    object_of = object_keys(doc)
    places = reference_positions(doc, time, object_of)
    chosen = {key for key, place in places.items() if all(inside(place[axis]) for axis, inside in reads)}
    out = dict(doc)
    out['frames'] = []
    for frame in doc.get('frames') or []:
        kept = [det for det in frame.get('d') or [] if det.get('manual') or object_of.get(id(det)) in chosen]
        if kept:
            out['frames'].append({**frame, 'd': kept})
    return out


def _chosen_by_place(doc: dict, label: str, step: dict, accept, object_of: dict, time=None) -> set:
    """Les OBJETS qu'un rang de place choisit (« the second rightmost person », `RANKS` sur `x`/`y`)
    — classés là où ils sont sur l'image de référence, le `nth` puis les `count` suivants ; deux
    détections d'un même objet par deux détecteurs (`TWIN_IOU`) n'en font qu'un. `accept(det,
    détections de son image)` : ce qui peut répondre au pas (attributs, relation). Un objet
    absent de l'image de référence n'est pas classé. `time` : le temps de l'image de référence (celui
    de la zone de la card, `zone_reference`), sinon chaque objet à sa première image — deux objets
    vus à des images différentes ne sont alors jamais réunis. Des places ÉGALES partagent leur rang,
    comme les mesures égales des autres rangs (`_ranked_first`) : le doute garde."""
    from wama.common.utils.detection_attributes import RANKS
    from wama_data.functions.geometry.shapes import box_iou
    axis, highest = RANKS[step['rank']]
    places = reference_positions(doc, time, object_of)
    able = set()
    for frame in doc.get('frames') or []:
        dets = frame.get('d') or []
        for det in dets:
            key = object_of.get(id(det))
            if key in places and key not in able and places[key]['label'] == label and accept(det, dets):
                able.add(key)
    clusters = []                                    # [[clés], boîte, image, place] : un objet par entrée
    for key in sorted(able, key=lambda k: (places[k][axis], places[k]['i'], str(k)), reverse=highest):
        place = places[key]
        twin = next((c for c in clusters
                     if c[2] == place['i'] and box_iou(c[1], place['box']) >= TWIN_IOU), None)
        if twin:
            twin[0].append(key)
        else:
            clusters.append([[key], place['box'], place['i'], place[axis]])
    ranked = sorted({c[3] for c in clusters}, reverse=highest)
    first = max(1, int(step.get('nth') or 1)) - 1
    kept = set(ranked[first:first + max(1, int(step.get('count') or 1))])
    return {key for keys, _box, _i, value in clusters if value in kept for key in keys}


_REQUEST_KEYS = ('attrs', 'rank', 'of')
#: …et ce qu'un rang emporte avec lui : son numéro, le nombre gardé (2026-12-05).
_RANK_DETAILS = ('nth', 'count')


def requested_targets(plan) -> tuple:
    """Ce qu'un plan du routeur (`detection_ensemble.route_concepts`) DEMANDE, par libellé
    commun : `({libellé: [demandes {'attrs'?, 'rank'?, 'of'?}]}, {libellés cherchés pour relier
    seulement})`. Un concept aussi demandé sans rien (« car, red car ») n'a aucune demande : tous
    ses objets ; un objet cherché pour relier (`owner`) et aussi demandé pour lui-même est flouté."""
    wanted, free, owners = {}, set(), set()
    for step in plan or ():
        label = common_label(step.get('concept') or '')
        if not label:
            continue
        if step.get('owner') or step.get('except'):
            owners.add(label)            # cherché pour relier, ou pour être épargné (`_spared`)
        elif any(step.get(key) for key in _REQUEST_KEYS):
            wanted.setdefault(label, []).append({key: step[key] for key in _REQUEST_KEYS + _RANK_DETAILS
                                                 if step.get(key)})
        else:
            free.add(label)
    asked = set(wanted) | free
    return ({label: asks for label, asks in wanted.items() if label not in free},
            owners - asked)


def _sure(det: dict) -> bool:
    """Trouvé AVEC ASSURANCE (`SPARE_CONFIDENCE`), par un modèle qui note ses boîtes : ce qu'il faut à une
    détection pour PROUVER quelque chose — ce qu'une consigne épargne (`_spared`), le contenant décrit qui dit
    à qui un objet n'appartient pas (`_belongs`)."""
    return (det.get('scored', True)
            and float(det.get('object_conf', det.get('conf', 1.0))) >= SPARE_CONFIDENCE)


def _holders(det: dict, frame_dets, labels, of) -> list:
    """Les objets du libellé de `of` qui CONTIENNENT `det` sur son image : son centre est dans leur boîte
    (`box_centre_inside`, la règle du banc de rappel)."""
    from wama_data.functions.geometry.shapes import box_centre_inside
    label = common_label(of.get('concept') or '')
    return [o for o, name in zip(frame_dets, labels) if name == label and o is not det
            and box_centre_inside(det.get('box'), o.get('box'))]


def _belongs(det: dict, frame_dets, labels, of, held_elsewhere: bool = False) -> bool:
    """`det` appartient-il à un objet que `of` décrit ? Faux seulement sur une PREUVE : un objet
    du libellé demandé le contient (`_holders`) et AUCUN de ceux-là n'est compatible. Ni contenant vu, ni
    attribut mesuré : vrai — ce qu'on n'a pas vu n'est pas laissé net.

    Et pour un contenant que le modèle à description a cherché LUI-MÊME (`described`, posé par le routeur :
    « face of little girl wearing red », 2026-12-24) : ce modèle ne rend QUE ce qui répond à la phrase — les
    autres personnes ne sont jamais vues, aucune mesure ne viendra les démentir, et la règle ci-dessus floutait
    tous les visages de la photo. Sa réponse est la preuve : un contenant qui PROUVE sur l'image
    (`_proving_owners`), et `det` hors de tous ceux qu'il a trouvés, n'est pas le sien. Vu nulle part, sans
    assurance, ou ne tenant aucun des objets demandés : rien n'est prouvé, `det` reste flouté. `held_elsewhere` :
    le même objet d'une vidéo, tenu par son contenant sur une autre image (`_held_objects`) — c'est le sien, même
    là où le contenant a été manqué. Une zone posée à la main n'est jamais écartée à ce titre."""
    if not of:
        return True
    from wama.common.utils.detection_attributes import compatible
    holders = _holders(det, frame_dets, labels, of)
    if holders:
        return any(compatible(o.get('attrs'), of.get('attrs')) for o in holders)
    if not of.get('described') or held_elsewhere or det.get('manual'):
        return True
    return not _proving_owners(frame_dets, labels, of, common_label(det.get('label') or ''))


def _proving_owners(frame_dets, labels, of, asked: str) -> list:
    """Les contenants décrits qui PROUVENT sur cette image à qui un objet du libellé `asked` n'appartient pas
    (`_belongs`) : trouvés AVEC ASSURANCE (`_sure`) par un modèle — jamais une zone posée à la main —, et TENANT
    au moins un objet de ce libellé. Une boîte qui n'en tient aucun (le masque d'un vêtement, le visage manqué par
    son détecteur, une réponse fausse du modèle) ne dit rien de ceux des autres : relecture du 2026-12-24, où
    une fille trouvée dont le visage était manqué laissait nets TOUS les visages de l'image."""
    from wama_data.functions.geometry.shapes import box_centre_inside
    label = common_label(of.get('concept') or '')
    return [o for o, name in zip(frame_dets, labels)
            if name == label and _sure(o) and not o.get('manual')
            and any(other == asked and d is not o and box_centre_inside(d.get('box'), o.get('box'))
                    for d, other in zip(frame_dets, labels))]


def _described_asks(wanted: dict) -> list:
    """`[(libellé, rang de la demande, of)]` des demandes dont le contenant est DÉCRIT (`_belongs`)."""
    return [(label, k, ask['of']) for label, asks in wanted.items() for k, ask in enumerate(asks)
            if (ask.get('of') or {}).get('described')]


def _held_objects(doc: dict, wanted: dict, object_of: dict) -> dict:
    """`{(libellé, rang de la demande): {objets}}` — les OBJETS (`object_keys`) qu'un contenant décrit TIENT sur
    au moins une image : sur les autres, ils restent les siens (`_belongs`, `held_elsewhere`). Une vidéo où le
    contenant est manqué une image sur dix ne laisse pas net, ces images-là, le visage qu'on a demandé."""
    held = {}
    for label, k, of in _described_asks(wanted):
        for frame in doc.get('frames') or []:
            dets = list(frame.get('d') or [])
            labels = [common_label(d.get('label') or '') for d in dets]
            for det, name in zip(dets, labels):
                if name == label and _holders(det, dets, labels, of):
                    held.setdefault((label, k), set()).add(object_of.get(id(det)))
    return held


def described_owners(plan) -> list:
    """Les concepts des contenants DÉCRITS d'un plan (`of.described`), dans l'ordre et sans doublon — qu'ils
    soient ou non demandés eux-mêmes : dès qu'il y en a un, la règle du contenant décrit joue (`_belongs`), et
    le floutage a quelque chose à en DIRE."""
    wanted, _owners = requested_targets([step for step in plan or () if not step.get('except')])
    return list(dict.fromkeys(of['concept'] for _label, _k, of in _described_asks(wanted)))


def described_owner_proof(doc: dict, plan=None) -> dict:
    """`{concept: (images où il PROUVE, images qui portent un objet demandé à son sujet)}` par contenant DÉCRIT
    (`_proving_owners`), dans l'ordre du plan ; de plusieurs demandes au même contenant, la moins prouvée. Sur
    une image où il ne prouve pas, rien ne dit à qui sont les objets demandés : tous y restent floutés
    (`_belongs`) — une vidéo que la personne décrite quitte à la dixième seconde floute ensuite tout le monde,
    et le floutage le DIT (relecteur neuf du 2026-12-24 : il ne le disait que si AUCUNE image ne prouvait)."""
    plan = doc.get('plan') if plan is None else plan
    wanted, _owners = requested_targets([step for step in plan or () if not step.get('except')])
    frames = [(dets, [common_label(d.get('label') or '') for d in dets])
              for dets in (list(frame.get('d') or []) for frame in doc.get('frames') or [])]
    proof = {}
    for label, _k, of in _described_asks(wanted):
        seen = (sum(1 for dets, labels in frames if _proving_owners(dets, labels, of, label)),
                sum(1 for _dets, labels in frames if label in labels))
        known = proof.get(of['concept'])
        if known is None or (known[0] and (not seen[0] or seen[1] - seen[0] > known[1] - known[0])):
            proof[of['concept']] = seen
    return proof


def described_owners_proving_nothing(doc: dict, plan=None) -> list:
    """Les contenants DÉCRITS d'une demande (`of.described`) qui ne prouvent rien, sur AUCUNE image
    (`described_owner_proof` : trouvés nulle part, sans assurance, ou ne tenant aucun des objets demandés) —
    leurs concepts, dans l'ordre du plan. Rien ne dit alors à qui sont les objets demandés, et tous restent
    floutés (`_belongs`) : le floutage le DIT."""
    return [concept for concept, (proving, _present) in described_owner_proof(doc, plan).items() if not proving]


def described_owner_labels(plan) -> set:
    """Les libellés des contenants DÉCRITS d'un plan (`of.described`) qui ne sont eux-mêmes demandés nulle
    part : lus pour juger, jamais floutés. Le floutage les lit SOUS son seuil — relever le seuil ne doit pas
    retirer le contenant peu sûr qui gardait un visage flouté."""
    wanted, owners = requested_targets([step for step in plan or () if not step.get('except')])
    return {common_label(of.get('concept') or '') for _label, _k, of in _described_asks(wanted)} & set(owners)


def without_described(plan) -> list:
    """`plan` sans la marque `described` de ses contenants : la sélection d'avant la réponse du modèle à
    description — ce que le floutage compare à la sienne pour DIRE ce qu'elle laisse net."""
    return [{**step, 'of': {key: value for key, value in step['of'].items() if key != 'described'}}
            if (step.get('of') or {}).get('described') else step for step in plan or ()]


def _object_measures(doc: dict) -> dict:
    """{id(détection): {mesure: médiane}} des mesures qui classent un rang
    (`detection_attributes.RANKS`), sur toutes les images où son OBJET les porte (`object_keys`)
    — le rang d'une vidéo se juge par objet, pas image par image (2026-11-25) : sinon « la plus
    proche » passe d'un objet à l'autre au gré d'une mesure bruitée, et l'objet visé reste net
    sur les images où il perd."""
    from statistics import median
    from wama.common.utils.detection_attributes import RANKS
    keys = {key for key, _ in RANKS.values()}
    object_of = object_keys(doc)
    seen, members = {}, {}
    for frame in doc.get('frames') or []:
        for det in frame.get('d') or []:
            obj = object_of.get(id(det))
            members.setdefault(obj, []).append(id(det))
            attrs = det.get('attrs') or {}
            for key in keys:
                if attrs.get(key) is not None:
                    seen.setdefault(obj, {}).setdefault(key, []).append(attrs[key])
    medians = {obj: {key: median(values) for key, values in measured.items()}
               for obj, measured in seen.items()}
    return {det_id: medians[obj] for obj, ids in members.items() if obj in medians
            for det_id in ids}


def _ranked_first(candidates, rank: str, objects: dict = None, nth: int = 1, count: int = 1) -> list:
    """Le premier des `candidates` selon le rang (`detection_attributes.RANKS`) — tous les ex
    aequo ; TOUS quand l'un ne porte pas la mesure (pas de profondeur sur son objet) : on ne
    classe pas ce qu'on n'a pas mesuré. Chacun est classé par la médiane de son objet
    (`objects`, `_object_measures`), à défaut par sa mesure sur l'image. `nth` / `count`
    (2026-12-05, « la 2ᵉ plus proche », « les deux plus proches ») : les valeurs de rang `nth` à
    `nth + count - 1` ; moins de valeurs que cela, aucune."""
    from wama.common.utils.detection_attributes import RANKS
    key, highest = RANKS[rank]
    objects = objects or {}
    values = [(objects.get(id(d)) or {}).get(key, (d.get('attrs') or {}).get(key))
              for d in candidates]
    if any(v is None for v in values):
        return list(candidates)
    first = max(1, int(nth or 1)) - 1
    best = sorted(set(values), reverse=highest)[first:first + max(1, int(count or 1))]
    return [d for d, v in zip(candidates, values) if v in best]


#: Recouvrement à partir duquel un objet d'une AUTRE classe est à la même place (« child » sur « person »).
SPARE_IOU = 0.5
#: …et deux détections de la MÊME classe sont le même objet, vu par deux détecteurs (`merge` ne dédoublonne
#: rien) : plus haut, deux personnes d'une foule se recouvrent à moitié.
TWIN_IOU = 0.7
#: Un objet sous le seuil de floutage, mais à plus de cette part du seuil, peut être le vrai premier d'un rang.
RANK_DOUBT = 0.5
#: Confiance qu'il faut à un objet d'une AUTRE classe pour en épargner un (« les personnes sauf les
#: enfants », « les visages sauf ceux des enfants ») : la détection descend au plancher, où un faux
#: « enfant » laisserait un adulte net. Un modèle qui ne note pas ses boîtes (`scored`) ne prouve rien.
SPARE_CONFIDENCE = 0.5
#: Images de suite qui démentent une exception : moins, c'est une image mal lue ; autant, ce n'est plus le
#: même objet (une piste qui passe d'une personne à l'autre) ou il a changé — on floute.
SPARE_LASTING = 3


def _majority(values):
    """La valeur que portent PLUS de la moitié des mesures, ou None."""
    if not values:
        return None
    best = max(set(values), key=values.count)
    return best if values.count(best) * 2 > len(values) else None


def _spared(doc: dict, steps, *, doubt: bool = False) -> list:
    """Pour chaque pas ÉPARGNÉ d'un plan (`except`), les détections à laisser nettes — `[{id(détection)}]`
    (2026-12-03, « les visages sauf celui du premier plan », « les voitures sauf la rouge »).

    La prudence s'INVERSE par rapport à une demande : dans le doute on floute, on n'épargne que ce qui est
    PROUVÉ.
      • un attribut : par OBJET, à la majorité de ses mesures, une couleur étant celle de l'objet et non du
        décor (`color_sure`) ; démenti plusieurs images de suite (`SPARE_LASTING`), il ne vaut plus là ; et une preuve qu'on ne REVOIT
        pas d'une seconde non plus — la piste a pu passer à quelqu'un d'autre sans rien qui le démente ;
      • une relation : tous ceux qui contiennent l'objet le prouvent, trouvés avec assurance ;
      • un rang : sur TOUT le média (quand la plus proche sort du champ, la suivante ne devient pas épargnée),
        parmi tous ceux qui PEUVENT répondre — si le premier n'est pas prouvé, le second ne prend pas sa
        place. Une distance d'une image à l'autre demande des mètres (`depth_metric`) ;
      • un objet d'une autre classe : trouvé avec assurance (`SPARE_CONFIDENCE`), à la même place ;
      • ce que rien ne mesure (« child », « police car ») et qui épargnerait TOUS les objets d'une scène n'y
        départage rien : rien n'est épargné.
    L'objet l'est quand il l'est sur plus de la moitié de ses images. Jamais une zone posée à la main.

    `doubt` (2026-12-04, « Inverser ») : l'inverse — tous ceux qui PEUVENT répondre à l'exception, une mesure
    qui manque ne démentant rien. Ce que le détecteur cherche et ne trouve pas (« sauf les enfants ») n'est pas là."""
    from bisect import bisect_left
    from math import ceil

    from wama.common.utils.detection_attributes import POSITION_KEYS, RANKS, VALUE_ATTRIBUTE, compatible, proven
    from wama_data.functions.geometry.shapes import box_centre_inside, box_iou
    names = set(VALUE_ATTRIBUTE.values())
    frames = [list(frame.get('d') or []) for frame in doc.get('frames') or []]
    video = doc.get('media') == 'video'
    object_of = object_keys(doc)
    measures = _object_measures(doc)
    label_of, members, own, at = {}, {}, {}, {}
    for frame, dets in zip(doc.get('frames') or [], frames):
        for det in dets:
            at[id(det)] = frame.get('i') or 0
            label_of[id(det)] = common_label(det.get('label') or '')
            members.setdefault(object_of.get(id(det)), []).append(det)
            own[id(det)] = {name: _own_value(det, name) for name in names}

    def measured_on(det, name):
        attrs = det.get('attrs') or {}
        return name in attrs and not (name == 'plane' and attrs.get('plane_inherited'))

    objects = {obj: {name: _majority([own[id(d)][name] for d in dets if measured_on(d, name)])
                     for name in names} for obj, dets in members.items()}

    def attrs_of(det):
        return objects[object_of.get(id(det))]

    def holders_of(det, dets, step):
        return _holders(det, dets, [label_of[id(o)] for o in dets], step['of'])

    def answers(det, dets, step):
        if not proven(attrs_of(det), step.get('attrs')):
            return False
        if not step.get('of'):
            return True
        holders = holders_of(det, dets, step)
        return bool(holders) and all(_sure(o) and proven(attrs_of(o), step['of'].get('attrs')) for o in holders)

    def may_answer(det, dets, step, read=attrs_of):
        """Rien ne le DÉMENT (`read` : les mesures de l'objet, ou celles de cette seule image)."""
        if not compatible(read(det), step.get('attrs')):
            return False
        holders = holders_of(det, dets, step) if step.get('of') else []
        return not holders or any(compatible(read(o), step['of'].get('attrs')) for o in holders)

    def seen_here(det, dets, step):
        """Ce qui prouve se lit-il sur CETTE image, et pas seulement sur l'objet entier ?"""
        return (proven(own[id(det)], step.get('attrs'))
                and (not step.get('of') or any(proven(own[id(o)], step['of'].get('attrs'))
                                               for o in holders_of(det, dets, step))))

    def by_place(step, label):
        """Les objets qu'un rang de PLACE choisit parmi ceux qui PEUVENT répondre (`_chosen_by_place`)."""
        return _chosen_by_place(doc, label, step, lambda det, dets: may_answer(det, dets, step), object_of,
                                doc.get('reference_time'))

    def comparable(key):
        """D'une image à l'autre d'une vidéo, des profondeurs qui ne sont pas en mètres ne se comparent pas."""
        return not video or key != 'depth' or bool(doc.get('depth_metric'))

    def first_of(step, found, label):
        """Parmi ceux qui PEUVENT répondre, le premier selon le rang — `found` vide s'il n'est pas prouvé."""
        none = [[] for _dets in frames]
        key, highest = RANKS[step['rank']]
        kept = {id(d) for dets in found for d in dets}
        if key in POSITION_KEYS:                     # une place : choisie sur l'image de référence, puis suivie
            chosen = by_place(step, label)
            return [[d for d in dets if id(d) in kept and object_of.get(id(d)) in chosen] for dets in found]
        if not comparable(key):
            return none
        able = [[d for d in dets if label_of[id(d)] == label and may_answer(d, dets, step)] for dets in frames]
        values = {id(d): (measures.get(id(d)) or {}).get(key) for dets in able for d in dets}
        # Un passage d'une seconde peut n'avoir jamais été mesuré (la profondeur l'est une image par
        # seconde) : il ne bloque pas le rang, et reste flouté.
        if any(values[id(d)] is None and len(members[object_of.get(id(d))]) > second for dets in able for d in dets):
            return none
        measured = sorted({v for v in values.values() if v is not None}, reverse=highest)
        start, many = max(1, int(step.get('nth') or 1)) - 1, max(1, int(step.get('count') or 1))
        best = measured[start:start + many]          # « la 2ᵉ plus proche », « les deux plus proches »
        if not best:
            return none
        winners = [[d for d in dets if values[id(d)] in best] for dets in able]
        first = {object_of.get(id(d)) for dets in winners for d in dets}
        if many > 1:
            # Plusieurs demandés : au plus autant d'objets (une jumelle de plus, et rien n'est prouvé).
            return none if len(first) > many else [[d for d in dets if id(d) in kept] for dets in winners]
        # Un seul objet, ou ses jumelles (deux détecteurs) ; deux objets DISTINCTS à égalité, sur une image
        # ou sur deux : rien ne dit lequel est demandé.
        one = set(list(first)[:1])
        for _turn in first:
            one |= {object_of.get(id(b)) for dets in winners for a in dets if object_of.get(id(a)) in one
                    for b in dets if box_iou(a.get('box'), b.get('box')) >= TWIN_IOU} if len(first) > 1 else set()
        if one != first:
            return none
        return [[d for d in dets if id(d) in kept] for dets in winners]     # le premier, s'il est prouvé

    def doubtful(step, label, targets, same):
        """Ce qui peut répondre à `step`, par OBJET — revu ailleurs sur lui, ce n'est pas un autre."""
        aimed = [[d for d in dets if label_of[id(d)] in targets and not d.get('manual')] for dets in frames]
        if step.get('void') or not step.get('by'):
            return {id(d) for dets in aimed for d in dets}    # personne ne l'a cherché : ce peut être n'importe qui
        able = [[d for d in dets if label_of[id(d)] == label and may_answer(d, dets, step)] for dets in frames]
        if step.get('rank') and RANKS[step['rank']][0] in POSITION_KEYS:
            chosen = by_place(step, label)                    # une place : choisie une fois, puis suivie
            able = [[d for d in dets if object_of.get(id(d)) in chosen] for dets in able]
        elif step.get('rank'):                                # celui que chaque image montre le premier, ou non mesuré
            key = RANKS[step['rank']][0]
            known = {id(d) for dets in able for d in dets if comparable(key)
                     and (measures.get(id(d)) or {}).get(key) is not None}
            able = [[d for d in dets if id(d) not in known]
                    + (_ranked_first(ranked, step['rank'], measures, step.get('nth') or 1, step.get('count') or 1)
                       if ranked else [])
                    for dets in able for ranked in [[d for d in dets if id(d) in known]]]
        of = step.get('of') or {}
        # Un contenant cherché et absent n'est pas là ; un contenant à décrire (« en rouge ») peut avoir été manqué.
        alone_denies = of and not of.get('attrs') and common_label(of.get('concept') or '') in searched
        may, denied = {}, set()
        for dets, mine, answer in zip(frames, aimed, able):
            for det in mine:
                obj = object_of.get(id(det))
                if same:
                    held = not of or bool(holders_of(det, dets, step))
                    # …ou sa jumelle, vue par l'autre détecteur : la même personne.
                    answers_it = any(det is a or box_iou(det.get('box'), a.get('box')) >= TWIN_IOU for a in answer)
                    yes = (answers_it and held
                           # …ou lu sur CETTE image : la piste a pu passer à celui qu'on épargne.
                           or bool(step.get('attrs') and not step.get('rank')) and seen_here(det, dets, step))
                    no = not answers_it or bool(not held and alone_denies)
                else:                                         # le même objet, ou ce qu'il contient (le visage d'un enfant)
                    yes = any(box_iou(det.get('box'), a.get('box')) >= SPARE_IOU
                              or box_centre_inside(det.get('box'), a.get('box')) for a in answer)
                    no = not yes
                if yes:
                    may.setdefault(obj, set()).add(id(det))
                elif no:
                    denied.add(obj)
        return {id(d) for dets in aimed for d in dets for obj in [object_of.get(id(d))]
                if id(d) in may.get(obj, ()) or obj not in denied or len(may.get(obj, ())) >= brief}

    # Une seconde de présence : ce que la profondeur, mesurée une image par seconde, doit avoir vu.
    second = max(1.0, float(doc.get('fps') or 0)) / decimation_of(doc) if video else 0
    # « Trois images de suite » d'une vidéo analysée une image sur N : autant d'images VUES qu'il y en a là-dedans.
    brief = max(1, ceil(SPARE_LASTING / decimation_of(doc)))
    asked = {common_label(step.get('concept') or '') for step in doc.get('plan') or ()
             if not step.get('except') and not step.get('owner')}
    searched = {common_label(step.get('concept') or '') for step in doc.get('plan') or () if step.get('by')}
    out = []
    for step in steps:
        label = common_label(step.get('concept') or '')
        source = common_label(step.get('from') or '')
        targets = {source} if source else ({label} if label in asked else asked - {label})
        same = targets == {label}
        if doubt:
            out.append(doubtful(step, label, targets, same))
            continue
        if same and not any(step.get(key) for key in _REQUEST_KEYS):
            out.append(set())                # « les visages du fond sauf les visages » : rien à départager,
            continue                         # l'épargner laisserait tout net
        found = [[d for d in dets if label_of[id(d)] == label and answers(d, dets, step) and (same or _sure(d))]
                 for dets in frames]
        if step.get('rank'):
            found = first_of(step, found, label)
        near = TWIN_IOU if same else SPARE_IOU
        hits, against, seen = set(), set(), {}
        for dets, answer in zip(frames, found):
            for det in dets:
                if label_of[id(det)] not in targets or det.get('manual'):
                    continue
                for a in answer:
                    if det is a or (box_iou(det.get('box'), a.get('box')) >= near
                                    and compatible(attrs_of(det), step.get('attrs'))):
                        hits.add(id(det))
                        if seen_here(a, dets, step):
                            seen.setdefault(object_of.get(id(det)), []).append(at[id(det)])
                            break
                if not may_answer(det, dets, step, read=lambda d: own[id(d)]):
                    against.add(id(det))
                elif not same and id(det) not in hits:
                    against.add(id(det))
        # Une autre classe se perd plus volontiers qu'une mesure ne se trompe : une seconde, pas trois images.
        lasting = brief if same else max(brief, second)
        left = set()
        for dets in members.values():
            if sum(id(d) in hits for d in dets) * 2 <= len(dets):
                continue
            run = []
            for det in dets + [None]:
                if det is not None and id(det) in against:
                    run.append(id(det))
                    continue
                left |= set(run) if len(run) < lasting else set()
                run = []
                if det is not None:
                    left.add(id(det))
        reach = _proof_reach(doc)

        def seen_near(det):
            images, i = seen.get(object_of.get(id(det))) or [], at[id(det)]
            k = bisect_left(images, i - reach)                 # les images se lisent dans l'ordre
            return k < len(images) and images[k] <= i + reach

        left = {id(d) for dets in frames for d in dets
                if id(d) in left and not d.get('manual') and label_of[id(d)] in targets
                and seen_near(d)}
        measured = step.get('attrs') or step.get('rank') or (step.get('of') or {}).get('attrs')
        if left and not measured and step.get('except'):
            scene = [[d for d in dets if label_of[id(d)] in targets and not d.get('manual')] for dets in frames]
            several = any(box_iou(a.get('box'), b.get('box')) < TWIN_IOU for dets in scene for a in dets for b in dets)
            if several and all(id(d) in left for dets in scene for d in dets):
                left = set()
        out.append(left)
    return out


def within_request(doc: dict, plan=None, *, sharp: bool = False) -> dict:
    """Le document SANS les objets que la DEMANDE écarte (2026-11-25, `ROADMAP §17quater` B) — le
    `plan` du routeur, gardé dans le document. Image par image, un objet d'un libellé demandé AVEC
    quelque chose reste s'il répond à l'une de ses demandes : ses attributs
    (`detection_attributes.compatible`, « red car »), l'objet auquel il appartient (`of`, « face
    of red person » : `_belongs`), et parmi ceux qui y répondent, le premier selon le rang
    (`rank`, « nearest » : `_ranked_first`, chacun classé sur toute la vidéo par son objet). Un objet cherché pour relier seulement (`owner`)
    n'est pas flouté. Rien n'est écarté sans preuve : non qualifié, sans contenant vu, sans
    mesure pour classer, il reste. Une copie, l'original intact, comme `without_labels`.

    Ce que la demande ÉPARGNE (pas `except`, 2026-12-03) en sort ensuite : `demandé SAUF épargné`, dit et
    évalué par les connecteurs du monde Data (`wama_data.core.conditions`, l'arbre ET/OU/XOR/NON de
    BIND — un masque par objet au lieu d'un masque par ligne), la preuve étant jugée par `_spared`.

    `sharp` (2026-12-04, décision de Fabien : « ne laisser net que ce qui est prouvé ») : la sélection est ce
    qui RESTE NET (« Inverser »), donc la prudence se retourne — un objet doit PROUVER qu'il répond à ses
    attributs, sa relation, son rang (les règles de `_spared`), et une exception en retire tout ce qui PEUT y
    répondre. Une demande nue (« les visages ») et une zone posée à la main restent nettes, rien n'étant à
    prouver."""
    from wama.common.utils.detection_attributes import compatible
    plan = doc.get('plan') if plan is None else plan
    steps = [step for step in plan or () if step.get('except')]
    if steps:
        from wama_data.core.conditions import but_not, evaluate
        asked = within_request(doc, [step for step in plan if not step.get('except')]
                               + [{'concept': step['concept'], 'owner': True} for step in steps], sharp=sharp)
        kept = {id(det) for frame in asked.get('frames') or [] for det in frame.get('d') or []}
        order = [id(det) for frame in doc.get('frames') or [] for det in frame.get('d') or []]
        masks = {'asked': [one in kept for one in order]}
        spared = _spared(dict(doc, plan=plan), steps, doubt=sharp)
        masks.update({f'spared {k}': [one in ids for one in order] for k, ids in enumerate(spared, 1)})
        left = {one for one, keep in zip(order, evaluate(but_not('asked', list(masks)[1:]), masks)) if keep}
        # Ce que chaque exception a laissé net, en détections : le floutage le DIT (`spared`, en mémoire).
        return dict(doc, spared=[(step, len(ids & kept)) for step, ids in zip(steps, spared)],
                    frames=[{**frame, 'd': dets} for frame in doc.get('frames') or []
                            if (dets := [d for d in frame.get('d') or [] if id(d) in left])])
    wanted, owners = requested_targets(plan)
    if not wanted and not owners:
        return doc
    out = dict(doc)
    out['frames'] = []
    sure = {}
    if sharp:
        asking = [step for step in plan if common_label(step.get('concept') or '') in wanted
                  and not step.get('owner') and not step.get('except')]
        for step, found in zip(asking, _spared(dict(doc, plan=plan), [{**step, 'from': step['concept']}
                                                                     for step in asking])):
            sure.setdefault(common_label(step['concept']), set()).update(found)
    objects = _object_measures(doc) if any(a.get('rank') for asks in wanted.values()
                                           for a in asks) else {}
    # Un rang de PLACE (« the second rightmost person », 2026-12-05) se choisit UNE fois, sur l'image de
    # référence, puis l'objet est suivi : classer image par image prendrait un autre passant dès que le
    # premier sort du champ.
    from wama.common.utils.detection_attributes import POSITION_KEYS, RANKS
    object_of, by_place = None, {}
    for label, asks in wanted.items():
        for k, ask in enumerate(asks):
            if ask.get('rank') and RANKS[ask['rank']][0] in POSITION_KEYS:
                object_of = object_keys(doc) if object_of is None else object_of
                by_place[(label, k)] = _chosen_by_place(
                    doc, label, ask, lambda det, dets, ask=ask: (
                        compatible(det.get('attrs'), ask.get('attrs'))
                        and _belongs(det, dets, [common_label(d.get('label') or '') for d in dets], ask.get('of'))),
                    object_of, doc.get('reference_time'))
    # Un contenant DÉCRIT (`_belongs`) : l'objet qu'il tient sur une image reste le sien sur les autres.
    held = {}
    if not sharp and _described_asks(wanted):
        object_of = object_keys(doc) if object_of is None else object_of
        held = _held_objects(doc, wanted, object_of)
    for frame in doc.get('frames') or []:
        dets = list(frame.get('d') or [])
        labels = [common_label(d.get('label') or '') for d in dets]
        keep, ranked = set(), {}
        for index, (det, label) in enumerate(zip(dets, labels)):
            if label in owners:
                if det.get('manual'):
                    keep.add(index)          # une zone posée à la main se floute, quel que soit son nom
                continue
            asks = wanted.get(label)
            if asks is None:
                keep.add(index)
                continue
            if sharp:
                if det.get('manual') or id(det) in sure[label]:
                    keep.add(index)
                continue
            for k, ask in enumerate(asks):
                if not (compatible(det.get('attrs'), ask.get('attrs'))
                        and _belongs(det, dets, labels, ask.get('of'),
                                     bool(held) and object_of.get(id(det)) in held.get((label, k), ()))):
                    continue
                if (label, k) in by_place:
                    if det.get('manual') or object_of.get(id(det)) in by_place[(label, k)]:
                        keep.add(index)
                elif ask.get('rank'):
                    ranked.setdefault((label, k), []).append(index)
                else:
                    keep.add(index)
        for (label, k), positions in ranked.items():
            ask = wanted[label][k]
            first = _ranked_first([dets[i] for i in positions], ask['rank'], objects,
                                  ask.get('nth') or 1, ask.get('count') or 1)
            keep |= {i for i in positions if any(dets[i] is d for d in first)}
        kept = [det for index, det in enumerate(dets) if index in keep]
        if kept:
            out['frames'].append({**frame, 'd': kept})
    return out


def objects_by_label(doc: dict, *, window: int = None) -> dict:
    """{libellé: nombre d'OBJETS} — ce que la card dit avoir trouvé (2026-11-19, Fabien : « voir
    directement sur les cards les classes des objets détectés »). Une image (ou un texte) : ses
    détections. Une vidéo : ses OBJETS — un visage suivi sur trois cents images compte une fois —
    par la règle « c'est le même objet » de l'interpolation (`_links`), trous d'au plus `window`
    images franchis (défaut : une seconde de la cadence du document). Un compte, pas une mesure :
    un objet perdu puis retrouvé au-delà du trou compte deux fois."""
    found = {}
    for label, _best in found_objects(doc, window=window):
        found[label] = found.get(label, 0) + 1
    return found


def _object_chains(doc: dict, window: int = None) -> list:
    """Les OBJETS du document, chacun la liste de ses détections dans l'ordre du temps — LA règle
    « c'est le même objet » (`_links` : la piste quand il y en a une, sinon une position
    plausible), trous d'au plus `window` images franchis (défaut : une seconde de la cadence du
    document ; les images qu'une décimation a sautées ne séparent jamais un objet de lui-même).
    Une image : chaque détection est un objet."""
    frames = _frames_of(doc)
    if doc.get('media') == 'video':
        if window is None:
            window = int(round(float(doc.get('fps') or 0)))
        window = max(int(window), decimation_of(doc) - 1)
        _all, after, before = _links(frames, max(0, min(window, MAX_CHAIN_GAP)), 0.2)
    else:
        after, before = {}, {}
    chains = []
    for index in frames:
        for det in frames[index]:
            if id(det) in before:
                continue
            chain, link = [det], after.get(id(det))
            while link is not None:
                chain.append(link[3])
                link = after.get(id(link[3]))
            chains.append(chain)
    return chains


def found_objects(doc: dict, *, window: int = None) -> list:
    """`[(libellé commun, meilleure confiance)]`, un par OBJET — ce que `objects_by_label` compte
    (même règle, mêmes trous franchis), avec la confiance la plus haute qu'il a eue : un objet sûr
    une fois est un objet trouvé (2026-11-25, seuil de floutage par classe). Un libellé vide n'en
    est pas un."""
    out = []
    for chain in _object_chains(doc, window):
        label = common_label(chain[0].get('label') or '')
        if label:
            out.append((label, max(float(d.get('conf', 1.0)) for d in chain)))
    return out


def with_object_conf(doc: dict, *, window: int = None) -> dict:
    """Le document où chaque détection d'un OBJET vu plus d'une fois porte `object_conf`, la
    meilleure confiance de cet objet (2026-11-26, `ROADMAP §17quater` 2c) — la MÊME règle et le
    même objet que `found_objects` : le seuil de floutage juge l'objet (`confident`, et sa jumelle
    du navigateur), un objet sûr reste flouté là où sa confiance faiblit. Une copie ; une image
    est rendue telle quelle. Posée une fois, à la fin de la détection : le navigateur lit le
    document tel quel."""
    if doc.get('media') != 'video':
        return doc
    frames = [dict(f, d=[dict(d) for d in f.get('d') or []]) for f in doc.get('frames') or []]
    out = dict(doc, frames=frames)
    for chain in _object_chains(out, window):
        if len(chain) > 1:
            best = round(max(float(d.get('conf', 1.0)) for d in chain), 3)
            for det in chain:
                det['object_conf'] = best
    return out


#: Le PAS des confiances retenues pour compter ce qui sera flouté (`found_confidences`) — celui du
#: curseur de seuil : un compte au seuil d'un cran du curseur est EXACT.
CONFIDENCE_STEP = 0.05


def found_confidences(doc: dict, *, window: int = None) -> dict:
    """`{libellé: {cran: objets}}` — les objets trouvés rangés par cran de leur meilleure
    confiance (`CONFIDENCE_STEP`, cran = la borne basse, `'0.25'`). Ce que la bande d'une card
    garde pour dire, à tout seuil de floutage, combien d'objets seront floutés sans relire le
    document (2026-11-25) : au plus vingt crans par libellé, quelle que soit la longueur."""
    out = {}
    for label, best in found_objects(doc, window=window):
        step = f"{int(best / CONFIDENCE_STEP + 1e-9) * CONFIDENCE_STEP:.2f}"
        out.setdefault(label, {})
        out[label][step] = out[label].get(step, 0) + 1
    return out


def found_above(confidences: dict, threshold: float, floors: dict | None = None) -> dict:
    """`{libellé: objets}` de `found_confidences` à partir du seuil de floutage de chaque classe
    (`floors`, au nom commun, sinon `threshold`) — un libellé sans aucun objet au-dessus disparaît.
    Exact pour un seuil pris sur un cran du curseur ; entre deux crans, compté au cran supérieur."""
    by_label = _thresholds_by_label(floors)
    out = {}
    for label, steps in (confidences or {}).items():
        limit = by_label.get(common_label(label), float(threshold or 0.0)) - 1e-9
        count = sum(int(n) for step, n in steps.items() if float(step) >= limit)
        if count:
            out[label] = count
    return out


# ── Géométrie ─────────────────────────────────────────────────────────────────────────────────
def mask_to_polygons(mask, epsilon: float = 1.0, min_area: float = 4.0, offset=(0, 0)) -> list:
    """Contours d'un masque (H×W, 0-1 ou 0-255) en polygones entiers, simplifiés à `epsilon`
    pixel près — ce qui rend un masque de segmentation stockable sans perdre son contour. `offset` :
    le coin (x, y) du masque dans l'image, quand on n'en lit que la boîte de l'objet.

    Seules les MIETTES (moins de `min_area`, trois pixels de long au plus) sont écartées : un morceau FIN, un ou
    deux pixels de large, garde son contour brut (2026-12-04 — son aire de contour est nulle : il restait net)."""
    import cv2
    import numpy as np
    m = np.asarray(mask)
    if m.ndim > 2:
        m = m.squeeze()
    if m.size == 0:
        return []
    binary = (m > (0.5 if m.max() <= 1.0 else 127)).astype(np.uint8)
    contours, _ = cv2.findContours(binary, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE,
                                   offset=(int(offset[0]), int(offset[1])))
    polygons = []
    for contour in contours:
        if cv2.contourArea(contour) < min_area and max(cv2.boundingRect(contour)[2:]) <= 3:
            continue
        approx = cv2.approxPolyDP(contour, epsilon, True)
        points = [[int(x), int(y)] for x, y in (approx if len(approx) >= 3 else contour).reshape(-1, 2)]
        polygons.append(points + points[:1] * (3 - len(points)))       # un trait d'un pixel n'a que deux bouts
    return polygons


def result_mask_polygons(masks, index: int, box, orig_shape) -> list | None:
    """Le contour de l'objet `index` d'un résultat de SEGMENTATION ultralytics (`result.masks.data`),
    en polygones entiers, ou None — partagé par l'anonymisation et le cam_analyzer (2026-12-18).

    Le MASQUE lui-même, jamais `masks.xy` : ultralytics y relie par un trait les morceaux d'une même
    forme (`merge_multi_segment`), et ce trait se floutait — des traînées sur les façades
    (2026-12-04). Un masque qui n'est pas à la taille de l'image (`retina_masks` absent) ne se pose
    pas dessus : None, l'appelant garde le rectangle. Lu dans la boîte seulement (marge de 2 px) :
    le masque est nul au-dehors (`process_mask_native` l'y rogne), et lire l'image entière pour
    chaque objet coûtait cinq fois plus (une foule)."""
    if masks is None or index >= len(masks) or tuple(masks[index].shape) != tuple(orig_shape)[:2]:
        return None
    height, width = masks[index].shape
    x0, y0 = max(0, int(box[0]) - 2), max(0, int(box[1]) - 2)
    mask = masks[index][y0:min(height, int(box[3]) + 3), x0:min(width, int(box[2]) + 3)]
    if hasattr(mask, 'cpu'):
        mask = mask.cpu().numpy()
    return mask_to_polygons(mask, offset=(x0, y0)) or None


def attach_polygons(stored, found, *, min_iou: float = 0.5, box_key: str = 'box',
                    label_key: str = 'label') -> list:
    """Accroche à des détections DÉJÀ rangées (`stored`, dicts — clés de boîte et de classe du document
    de détection, `box_key` / `label_key` pour un stockage qui en a d'autres) le contour d'une détection
    refaite sur la MÊME image (`found` : [(boîte, classe, polygones)]) — pour donner leurs contours à
    des détections faites sans les garder, sans les refaire (2026-12-18). Même classe, meilleur
    recouvrement de boîte au-dessus de `min_iou`, chaque contour au plus une fois ; rien n'est retiré
    ni déplacé, la boîte rangée reste. Rend le recouvrement de chaque accroche (sa médiane dit si
    l'on a bien retrouvé les mêmes objets)."""
    from wama_data.functions.geometry.shapes import box_iou
    pairs = []
    for i, d in enumerate(stored):
        b = d.get(box_key)
        if not b or len(b) < 4:
            continue
        for j, (box, label, polygons) in enumerate(found):
            if polygons and label == d.get(label_key):
                iou = box_iou(b, box)
                if iou >= min_iou:
                    pairs.append((iou, i, j))
    used_stored, used_found, attached = set(), set(), []
    for iou, i, j in sorted(pairs, reverse=True):
        if i in used_stored or j in used_found:
            continue
        used_stored.add(i)
        used_found.add(j)
        stored[i]['polygons'] = found[j][2]
        attached.append(iou)
    return attached


def polygons_to_mask(polygons, shape) -> 'object':
    """Le masque (uint8, 0/255) que dessinent des polygones sur une image de forme `shape`."""
    import cv2
    import numpy as np
    mask = np.zeros(tuple(shape[:2]), dtype=np.uint8)
    for polygon in polygons or []:
        pts = np.asarray(polygon, dtype=np.int32).reshape(-1, 1, 2)
        if len(pts) >= 3:
            cv2.fillPoly(mask, [pts], 255)
    return mask


def cut_out(image, mask, margin: float = 0.03) -> 'object':
    """L'objet de `mask` (0-255) découpé dans `image` (BGR), en BGRA : fond transparent, cadré sur lui à `margin`
    près. Le bord est rentré d'un pixel puis adouci : sans cela, un liseré de l'ancien fond reste autour de l'objet."""
    import cv2
    import numpy as np
    solid = (np.asarray(mask) > 127).astype(np.uint8) * 255
    alpha = cv2.GaussianBlur(cv2.erode(solid, np.ones((3, 3), np.uint8)), (3, 3), 0)
    rows, cols = np.where(alpha.any(axis=1))[0], np.where(alpha.any(axis=0))[0]
    if not len(rows):
        raise ValueError("le masque est vide : il n'y a rien à découper")
    room = int(round(max(rows[-1] - rows[0], cols[-1] - cols[0]) * margin))
    y0, y1 = max(0, rows[0] - room), rows[-1] + 1 + room
    x0, x1 = max(0, cols[0] - room), cols[-1] + 1 + room
    return np.dstack([image[:, :, :3], alpha])[y0:y1, x0:x1]


def box_of_polygons(polygons) -> list:
    """Le rectangle englobant de polygones (x1, y1, x2, y2)."""
    xs = [p[0] for polygon in polygons for p in polygon]
    ys = [p[1] for polygon in polygons for p in polygon]
    return [min(xs), min(ys), max(xs), max(ys)] if xs else [0, 0, 0, 0]


def valid_box(box, shape, min_size: int = 5):
    """Le rectangle ramené dans l'image ; None s'il est vide ou plus petit que `min_size`."""
    if box is None or len(box) < 4:
        return None
    height, width = shape[:2]
    x1 = max(0, min(box[0], width))
    y1 = max(0, min(box[1], height))
    x2 = max(0, min(box[2], width))
    y2 = max(0, min(box[3], height))
    if x2 - x1 < min_size or y2 - y1 < min_size:
        return None
    return [x1, y1, x2, y2]


# ── Lecture par frame, interpolation ──────────────────────────────────────────────────────────
# Les primitives de trajectoire sont celles de la bibliothèque de fonctions COMMUNE
# (`wama_data/functions`, où le cam_analyzer prend déjà son lissage et son extrapolation) :
# recouvrement `geometry.shapes.box_iou`, trou comblé en courbe `kinematics.gap_fill.hermite_gap`.
# Importées à l'appel : lire un document ne charge pas toute la bibliothèque.

def _center(box):
    return ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2)


#: Déplacement toléré SANS vitesse connue : une demi-taille, plus 0,8 taille par image écoulée,
#: au plus sur `STILL_FRAMES` images. Mesuré sur la card #1026 : des visages de 8 px qui avancent
#: de 6 px par image (2,4 tailles en trois images, aucun recouvrement).
STILL_FRAMES = 3


def _link_cost(a, b, min_iou: float, elapsed: int = 1, velocity=None):
    """Deux détections, à `elapsed` images d'écart, sont-elles le même objet ? None si non ;
    sinon leur écart en tailles de `a`, pour choisir le plus proche. La PISTE le dit quand les
    deux en ont une ; sinon même classe, tailles comparables (au plus du simple au double), et
    une position PLAUSIBLE : près de celle que PRÉDIT la vitesse de `a` (1 taille + 0,1 par
    image), ou près de sa dernière position (voir `STILL_FRAMES`), ou recouvrement.

    ⚠ Corrigé le 2026-10-05 (card #1034, SAM3 : aucune piste, des plaques qui « clignotent ») :
    la tolérance grandissait d'une taille par image manquante SANS BORNE — 394 trous reliaient
    deux objets différents, jusqu'à 26 tailles d'écart, et l'interpolation les mélangeait."""
    if a.get('label') != b.get('label'):
        return None
    if a.get('track') is not None and b.get('track') is not None and a['track'] == b['track']:
        return 0.0
    size_a = max(a['box'][2] - a['box'][0], a['box'][3] - a['box'][1], 1)
    size_b = max(b['box'][2] - b['box'][0], b['box'][3] - b['box'][1], 1)
    if max(size_a, size_b) > 2 * min(size_a, size_b):
        return None
    (ax, ay), (bx, by) = _center(a['box']), _center(b['box'])
    still = ((ax - bx) ** 2 + (ay - by) ** 2) ** 0.5 / size_a
    costs = []
    if still <= 0.5 + 0.8 * min(elapsed, STILL_FRAMES):
        costs.append(still)
    if velocity is not None:
        px, py = ax + velocity[0] * elapsed, ay + velocity[1] * elapsed
        predicted = ((px - bx) ** 2 + (py - by) ** 2) ** 0.5 / size_a
        if predicted <= 1.0 + 0.1 * elapsed:
            costs.append(predicted)
    if not costs:
        from wama_data.functions.geometry.shapes import box_iou
        if box_iou(a['box'], b['box']) >= min_iou:
            costs.append(still)
    return min(costs) if costs else None


def fit_polygons(polygons, from_box, to_box) -> list:
    """Des polygones posés dans `from_box`, portés dans `to_box` (déplacés, mis à l'échelle, en
    pixels entiers) — le SEUL geste qui transporte une forme d'un rectangle à un autre : une
    détection déduite (`_moved_polygons`) comme une forme agrandie (`blur_utils.blur_shapes`)."""
    sx0, sy0, sx1, sy1 = from_box[:4]
    kx = (to_box[2] - to_box[0]) / max(sx1 - sx0, 1)
    ky = (to_box[3] - to_box[1]) / max(sy1 - sy0, 1)
    return [[[int(round(to_box[0] + (x - sx0) * kx)), int(round(to_box[1] + (y - sy0) * ky))]
             for x, y in polygon] for polygon in polygons]


def _moved_polygons(source, box):
    """Les contours de `source` portés sur le rectangle `box` (déplacés, mis à l'échelle) — une
    détection DÉDUITE garde la forme segmentée de la plus proche détection relevée, au lieu de
    devenir un rectangle (card #1034 : 10 916 détections déduites, toutes rectangulaires)."""
    polygons = source.get('polygons')
    if not polygons:
        return None
    return fit_polygons(polygons, source['box'], box)


def _deduced(det, box, source=None, **flags):
    """Une détection DÉDUITE (interpolée ou prolongée) : le rectangle, et la forme de `source`."""
    box = [int(round(v)) for v in box]
    found = {'track': det.get('track'), 'label': det.get('label', ''),
             'conf': det.get('conf', 1.0), 'box': box, 'interpolated': True, **flags}
    for mark in ('manual', 'left_out'):
        if det.get(mark):
            found[mark] = det[mark]
    polygons = _moved_polygons(source or det, box)
    if polygons:
        found['polygons'] = polygons
    return found


#: Maillons sur lesquels se mesure la vitesse d'un bord de trou : une différence sur UN maillon
#: suit le tremblement de la boîte détectée (card #1026 : −22 px/image sur un visage immobile en
#: moyenne). Le cam_analyzer lit, lui, des vitesses LISSÉES.
VELOCITY_LINKS = 3


def _edge_velocity(det, frame, links_of, incoming):
    """Vitesse du centre (pixels par image) de `det` (à `frame`) : en y ARRIVANT (`incoming`,
    on remonte ses maillons entrants `links_of` = {id(dét.): maillon}) ou en en REPARTANT (ses
    maillons sortants) — mesurée de bout en bout sur au plus `VELOCITY_LINKS` maillons. Un
    maillon est (frame, dét., frame suivante, dét. suivante). None sans maillon."""
    far_frame, far = frame, det
    for _ in range(VELOCITY_LINKS):
        link = links_of.get(id(far))
        if link is None:
            break
        far_frame, far = (link[0], link[1]) if incoming else (link[2], link[3])
    if far is det:
        return None
    (x0, y0), (x1, y1) = _center(det['box']), _center(far['box'])
    elapsed = frame - far_frame                 # négatif en repartant : le signe se compense
    return ((x0 - x1) / elapsed, (y0 - y1) / elapsed)


def _dropped(doc: dict, frames: dict) -> dict:
    """`{image: [détections]}` du document du DÉTECTEUR qui ne sont plus dans la sélection `frames` — écartées par un
    réglage, faute de preuve ou à la main (comparées à leur place : une correction recopie les détections)."""
    key = lambda det: (common_label(det.get('label') or ''), *det['box'])                        # noqa: E731
    out = {}
    for index, dets in _frames_of(doc).items():
        kept = {key(det) for det in frames.get(index, ())}
        out[index] = [det for det in dets if key(det) not in kept]
    return out


def _hides(gone: dict, deduced: dict) -> bool:
    """Une détection écartée est-elle ce que cette boîte déduite montrerait : la même piste, ou la même place ?"""
    from wama_data.functions.geometry.shapes import box_centre_inside, box_iou
    if common_label(gone.get('label') or '') != common_label(deduced.get('label') or ''):
        return False
    return bool((gone.get('track') is not None and gone['track'] == deduced.get('track'))
                or box_iou(gone['box'], deduced['box']) >= SPARE_IOU or box_centre_inside(gone['box'], deduced['box']))


def by_frame(doc: dict, *, interpolate: bool = False, max_gap: int = 0,
             max_extrapolation: int = 0, min_iou: float = 0.2, sharp_from: dict = None) -> dict:
    """{indice de frame: [détections]} — détections RELEVÉES, plus, si `interpolate`, celles que
    l'on déduit dans les TROUS d'un objet : entre une détection et la suivante du MÊME objet
    (`_link_cost` : même piste, ou à défaut une position plausible), au plus `max_gap` frames
    manquantes. Une détection déduite porte `interpolated: True`, et la FORME de la détection
    relevée la plus proche (`_moved_polygons`) quand celle-ci est segmentée.

    `max_extrapolation` (2026-10-05, décision de Fabien) : un objet est aussi PROLONGÉ de ce
    nombre d'images avant sa première détection et après sa dernière — là où il entre dans le
    champ ou en sort sans être encore vu. À sa vitesse de bord, tenue CONSTANTE
    (`extrapolate_speed_accel`, bibliothèque commune ; deviner une accélération sur un seul côté
    ferait dériver la boîte), immobile sans vitesse ; jamais hors de la vidéo. Réglage SÉPARÉ de
    l'interpolation : encadrée par deux observations, elle comble 50 images sans inventer ;
    l'extrapolation n'a qu'un côté, elle ne vaut que pour quelques images. Une détection
    prolongée porte `interpolated: True` (« déduite » : le floutage la ramène dans l'image) et
    `extrapolated: True`.

    `sharp_from` (2026-12-04, « Inverser ») : le document du DÉTECTEUR, quand `doc` est ce qui en RESTE NET. Ce
    qu'on déduit y serait net sans avoir été vu : rien n'est prolongé, un trou ne se comble que sur une même
    PISTE (ou entre deux images analysées de suite) — mesuré sur une vraie vidéo, les liens par la seule
    position y ajoutaient 413 visages à 376 —, et jamais au travers d'une image où cet objet, ou quelqu'un à sa
    place, a été écarté (`_dropped`).

    Le CENTRE suit une courbe d'Hermite (`hermite_gap`, la même que les fantômes du
    cam_analyzer) : il part à la vitesse d'arrivée de l'objet et rejoint sa vitesse de reprise,
    vitesses lues sur les maillons voisins ; une droite sans elles, ou quand la courbe ferait un
    détour (seuils à l'échelle de l'objet). La TAILLE s'interpole en ligne droite.

    ⚠ Corrigé le 2026-10-05 (card #1026) : seules les détections d'une même PISTE se reliaient.
    Or le suivi ne donne une piste qu'aux objets CONFIRMÉS — 82 détections sur 533 n'en avaient
    pas — et il en donne une NOUVELLE quand il reperd l'objet : 18 trous sur 19 subsistaient."""
    frames = _frames_of(doc)
    # Une vidéo analysée une image sur N (`decimation`, 2026-11-19) : les images sautées n'ont pas
    # été VUES, elles ne sont pas vides — un objet y est déduit d'office, entre deux images
    # analysées et jusqu'à l'image analysée suivante, quels que soient les réglages. Sans cela, un
    # visage flouté une image sur vingt-cinq clignoterait : une fuite.
    step = decimation_of(doc)
    if step > 1:
        interpolate = True
        max_gap = max(int(max_gap or 0), step - 1)
        max_extrapolation = max(int(max_extrapolation or 0), step - 1)
    if sharp_from is not None:
        max_extrapolation = 0
    fill = interpolate and max_gap > 0
    if not fill and max_extrapolation <= 0:
        return frames
    # Sans interpolation, seuls deux voisins IMMÉDIATS se relient (de quoi lire une vitesse).
    seen = sorted(frames)
    dropped = _dropped(sharp_from, frames) if sharp_from is not None else {}
    links, after, before = _links(frames, max_gap if fill else 0, min_iou)
    from wama_data.functions.kinematics.gap_fill import hermite_gap
    deduced = {}
    for link in links if fill else ():
        index, det, later, other = link
        span = later - index
        if span < 2:
            continue
        if sharp_from is not None and span > step and (
                det.get('track') is None or det.get('track') != other.get('track')):
            continue
        filled = []
        # Vitesses aux bords : celle de l'ARRIVÉE (maillons entrants) et de la REPRISE (sortants).
        v0 = _edge_velocity(det, index, before, incoming=True)
        v1 = _edge_velocity(other, later, after, incoming=False)
        w0, h0 = det['box'][2] - det['box'][0], det['box'][3] - det['box'][1]
        w1, h1 = other['box'][2] - other['box'][0], other['box'][3] - other['box'][1]
        size = max(w0, h0, 1)
        c0, c1 = _center(det['box']), _center(other['box'])
        for gap_index in range(index + 1, later):
            ratio = (gap_index - index) / span
            width, height = w0 + (w1 - w0) * ratio, h0 + (h1 - h0) * ratio
            # Seuils à l'échelle de l'objet, dans le rapport de ceux du cam_analyzer (2 m et 4 m
            # pour une voiture d'environ 4,5 m : une demi-taille, une taille) ; et une droite
            # quand les allures aux bords n'expliquent pas la moitié du chemin.
            x, y = hermite_gap(c0, v0, c1, v1, span, ratio, min_bulge=size / 2,
                               overshoot_margin=size, min_speed_share=0.5)
            box = [x - width / 2, y - height / 2, x + width / 2, y + height / 2]
            # La forme : celle de la détection relevée la plus PROCHE dans le temps.
            filled.append((gap_index, _deduced(det, box, source=det if ratio <= 0.5 else other)))
            if other.get('left_out'):                          # écarté d'un côté du trou : dans le doute, dans le trou
                filled[-1][1]['left_out'] = other['left_out']
        if any(_hides(gone, one) for at, one in filled for gone in dropped.get(at, ())):
            continue
        for gap_index, one in filled:
            deduced.setdefault(gap_index, []).append(one)
    if max_extrapolation > 0 and seen:                     # rien de retenu à flouter : rien à prolonger
        # Longueur INCONNUE (OpenCV rend 0 pour certains flux) : pas de borne — une image
        # prolongée au-delà de la fin n'est jamais lue par le rendu.
        last = int(doc.get('frame_count') or 0) - 1
        last = last if last >= seen[-1] else None
        for index in seen:
            for det in frames[index]:
                # Un BOUT d'objet : pas de maillon entrant (il commence), ou sortant (il finit).
                if id(det) not in before:
                    _prolong(det, index, _edge_velocity(det, index, after, incoming=False),
                             -1, max_extrapolation, last, deduced)
                if id(det) not in after:
                    _prolong(det, index, _edge_velocity(det, index, before, incoming=True),
                             1, max_extrapolation, last, deduced)
    for index, found in deduced.items():
        frames.setdefault(index, []).extend(found)
    return frames


def taken_out_by_hand(doc: dict, corrected: dict) -> dict:
    """`{image: [détections]}` du détecteur que l'utilisateur a RETIRÉES (`apply_corrections`)."""
    return _dropped(doc, _frames_of(corrected)) if corrected is not doc else {}


def painted_box(box, reach: float = 0, enlargement: float = 1.0) -> tuple:
    """Tout ce que la peinture d'une zone peut atteindre : sa boîte, agrandie, plus ses finitions
    (`blur_utils.finish_reach`)."""
    far = reach + max(box[2] - box[0], box[3] - box[1]) * max(0.0, enlargement - 1)
    return box[0] - far, box[1] - far, box[2] + far, box[3] + far


def _meet(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def left_out_over(frames: dict, seen: dict, by_hand: dict, *, plan=None, reach: float = 0, enlargement: float = 1.0,
                  **fill) -> dict:
    """`frames` (`by_frame`, ce qui RESTE NET sous « Inverser »), plus ce qui en a été ÉCARTÉ et le touche — marqué
    `left_out`, pour que le rendu le RECOUVRE (`sharp_objects`). Sans cela, rendre net le rectangle d'une personne
    rendait net le visage décoché qu'il contient, ou la voisine qu'il recoupe (2026-12-04, relecteur neuf).

    `seen` : ce qui a été trouvé et tient au seuil, les zones posées à la main comprises ; `by_hand` : le document
    du détecteur, dont les objets retirés à la main ({image: [détections]}). `fill` : l'interpolation ordinaire —
    un objet écarté l'est aussi dans ses trous. `reach`, `enlargement` : ce que les finitions ajoutent autour d'un objet net.
    `left_out` vaut `'whole'` pour la classe d'une exception (« sauf les enfants »), `'by_hand'` pour un objet retiré à la
    main, `'around'` sinon. Une classe cherchée pour RELIER seulement (la personne du « visage de la personne en
    rouge ») ne recouvre rien : elle n'a pas été écartée, elle n'était pas demandée."""
    strict = {common_label(step.get('concept') or '') for step in plan or () if step.get('except')}
    linking = requested_targets(plan)[1] - strict
    chosen = {int(i): [d for d in dets if not d.get('interpolated')] for i, dets in frames.items()}
    out = {index: {id(d) for d in dets if common_label(d.get('label') or '') not in linking}
           for index, dets in _dropped(seen, chosen).items()}
    every = {index: [{**d, 'left_out': 'whole' if common_label(d.get('label') or '') in strict else 'around'}
                     if id(d) in out.get(index, ()) else d for d in dets] for index, dets in _frames_of(seen).items()}
    for index, dets in by_hand.items():
        every.setdefault(index, []).extend({**d, 'left_out': 'by_hand'} for d in dets)
    whole = dict(seen, frames=[{'i': i, 'd': dets} for i, dets in sorted(every.items()) if dets])

    covers, finish, near = by_frame(whole, **fill), (reach, enlargement), {}
    for index, dets in frames.items():
        kept = [painted_box(k['box'], *finish) for k in dets]
        near[index] = dets + [d for d, around in ((d, painted_box(d['box'], *finish)) for d in covers.get(index, ())
                                                  if d.get('left_out')) if any(_meet(k, around) for k in kept)]
    return near


def sharp_objects(found, reach: float = 0, enlargement: float = 1.0) -> list:
    """Ce qui reste net sur une image inversée, et ce qui le RECOUVRE : `[(objet net, écartés par-dessus)]`. Chaque objet net est jugé contre chaque écarté (`left_out`) — des couches peintes l'une sur
    l'autre redécouvraient un piéton décoché dès qu'un bus était derrière (2026-12-04, relecteur neuf). Seuls comptent
    les écartés que sa peinture peut atteindre (`painted_box`).

    Un écarté recouvre un objet net SAUF si :
      • c'est le même objet, vu deux fois (`_same_object` — une image passe à deux échelles) ;
      • il le CONTIENT, et est d'une autre classe : une personne décochée ne cache pas son visage gardé. Deux classes à la
        même place (« voiture », « camion », `TWIN_IOU`) sont dans le doute, donc floutées ; la classe d'une exception
        (`'whole'`) couvre toujours ;
      • l'objet net est une zone posée à la main — que seul recouvre ce que l'utilisateur a retiré DEDANS (`'by_hand'`)."""
    from wama_data.functions.geometry.shapes import box_centre_inside, box_iou
    found = list(found or [])
    size = lambda d: (d['box'][2] - d['box'][0]) * (d['box'][3] - d['box'][1])                    # noqa: E731
    read = [(d, common_label(d.get('label') or ''), size(d), painted_box(d['box'], reach, enlargement)) for d in found]
    kept, out = ([one for one in read if bool(one[0].get('left_out')) is left] for left in (False, True))

    def covers(d, label, area, around, k, own_label, own_area, own_around):
        if not _meet(around, own_around):
            return False
        a, b = d['box'], k['box']
        if k.get('manual'):
            return (d['left_out'] == 'by_hand' and label != own_label and area < own_area
                    and box_centre_inside(a, b) and box_iou(a, b) < SPARE_IOU)
        if label == own_label:
            return not _same_object(d, k)
        return (d['left_out'] == 'whole' or area <= own_area or not box_centre_inside(b, a)
                or box_iou(a, b) >= TWIN_IOU)

    return [(one[0], [d[0] for d in out if covers(*d, *one)]) for one in kept]


def _same_object(a: dict, b: dict) -> bool:
    """Deux détections de la MÊME classe, sur une même image, sont-elles le même objet ? La même piste ; sinon la même
    place, à moins que deux pistes ou deux couleurs sûres ne disent le contraire."""
    from wama_data.functions.geometry.shapes import box_iou
    if a.get('track') is not None and b.get('track') is not None:
        return a['track'] == b['track']
    colors = {_own_value(a, 'color'), _own_value(b, 'color')} - {None}
    return len(colors) < 2 and box_iou(a['box'], b['box']) >= SPARE_IOU


def ranked_among(doc: dict, seen: dict, threshold: float, floors: dict, labels) -> dict:
    """Les objets parmi lesquels un RANG (« la plus proche ») se prouve sous « Inverser » : `seen` (au seuil), plus ceux
    des classes `labels` qui en sont assez près pour être le vrai premier (`RANK_DOUBT` du seuil) — jamais le bruit du
    plancher, ni un morceau d'un objet sûr : un torse détecté à part volait le rang à sa propre personne."""
    from wama_data.functions.geometry.shapes import box_centre_inside
    by_label = {**_thresholds_by_label(floors)}
    near = confident(doc, threshold, {**by_label, **{label: by_label.get(label, float(threshold or 0)) * RANK_DOUBT
                                                     for label in labels}})
    sure, frames = _frames_of(seen), []
    for frame in near['frames']:
        here = sure.get(int(frame['i']), [])
        known = {id(d) for d in here}
        frames.append(dict(frame, d=[d for d in frame['d'] if id(d) in known or not any(
            common_label(s.get('label') or '') == common_label(d.get('label') or '')
            and box_centre_inside(d['box'], s['box']) for s in here)]))
    return dict(near, frames=frames)


def _frames_of(doc: dict) -> dict:
    """{indice de frame: [détections relevées]} d'un document."""
    frames = {}
    for frame in doc.get('frames') or []:
        frames.setdefault(int(frame['i']), []).extend(frame.get('d') or [])
    return frames


def _links(frames: dict, window: int, min_iou: float) -> tuple:
    """Les MAILLONS d'un document : `(maillons, sortant, entrant)` — chaque détection reliée à la
    suivante du MÊME objet (`_link_cost`), au plus `window` frames manquantes entre les deux ;
    `sortant` et `entrant` : id(dét.) → son maillon. Un maillon est (frame, dét., frame suivante,
    dét. suivante). LA règle de « c'est le même objet » : l'interpolation des trous (`by_frame`)
    et la chaîne d'un objet (`object_chain`) la lisent toutes les deux."""
    seen = sorted(frames)
    position = {index: n for n, index in enumerate(seen)}
    claimed = set()                         # (frame, rang) déjà successeur d'une détection
    links = []                              # (frame, dét., frame suivante, dét. suivante)
    after, before = {}, {}                  # id(dét.) → son maillon sortant / entrant
    for index in seen:
        for det in frames[index]:
            successor = None
            # La vitesse d'ARRIVÉE (maillons déjà posés) : elle prédit où chercher la suite.
            velocity = _edge_velocity(det, index, before, incoming=True)
            for later in seen[position[index] + 1:]:
                if later - index - 1 > window:
                    break
                # Dans la PREMIÈRE frame qui porte le même objet, le candidat le plus PROCHE.
                matches = []
                for rank, other in enumerate(frames[later]):
                    if (later, rank) in claimed:
                        continue
                    cost = _link_cost(det, other, min_iou, later - index, velocity)
                    if cost is not None:
                        matches.append((cost, rank, other))
                if matches:
                    _cost, rank, other = min(matches, key=lambda m: m[0])
                    successor = (later, rank, other)
                    break
            if successor is None:
                continue
            later, rank, other = successor
            claimed.add((later, rank))
            link = (index, det, later, other)
            links.append(link)
            after[id(det)], before[id(other)] = link, link
    return links, after, before


#: Plafond du trou qu'une chaîne d'objet franchit, quel que soit ce que la page demande.
MAX_CHAIN_GAP = 500


def object_keys(doc: dict, *, max_gap: int = None, min_iou: float = 0.2) -> dict:
    """{id(détection): clé de son OBJET} — le même objet d'une image à l'autre : sa piste quand le
    détecteur en donne une, sinon la chaîne de ses maillons (`_links`, la règle de
    l'interpolation et d'`object_chain`). `max_gap` : par défaut la décimation du document (les
    images qu'il n'a pas analysées ne coupent pas un objet). Lu par la qualification (un attribut
    mesuré une image sur N se reporte sur l'objet) et par le rang (un objet se classe par toutes
    ses mesures) — 2026-11-25 : la vidéo SEQ08-01 (#2337) n'a AUCUNE piste, la profondeur d'une
    image par seconde n'atteignait que 226 objets sur 5 498."""
    frames = _frames_of(doc)
    gap = int(doc.get('decimation') or 1) if max_gap is None else int(max_gap)
    _all, _after, before = _links(frames, max(0, min(gap, MAX_CHAIN_GAP)), min_iou)
    keys = {}
    for index in sorted(frames):
        for det in frames[index]:
            if det.get('track') is not None:
                keys[id(det)] = f"track:{det['track']}"
            elif id(det) in before and id(before[id(det)][1]) in keys:
                keys[id(det)] = keys[id(before[id(det)][1])]
            else:
                keys[id(det)] = f"object:{index}:{len(keys)}"
    return keys


def object_chain(doc: dict, frame: int, box, *, max_gap: int = 0, min_iou: float = 0.2) -> list:
    """L'OBJET sur toute la séquence (2026-11-15, la page de correction d'une vidéo : « un clic
    sur un objet agit sur toute la séquence ») : `[{'i', 'box', 'label'}]`, dans l'ordre du temps —
    la détection que `box` désigne sur `frame` (la règle d'un retrait, `_same_place`) et toutes
    celles du MÊME objet avant et après, par les maillons que lit l'interpolation (`_links` : la
    piste quand il y en a une, sinon une position plausible), en franchissant au plus `max_gap`
    frames manquantes. `[]` quand la boîte ne désigne aucune détection de cette frame. Lu sur le
    document du DÉTECTEUR : un objet déjà retiré se désigne encore (pour le rétablir)."""
    frames = _frames_of(doc)
    frame = int(frame)
    probe = {'box': [float(v) for v in box]}
    chosen = next((d for d in frames.get(frame, ()) if _same_place(d, probe)), None)
    if chosen is None:
        return []
    _all, after, before = _links(frames, max(0, min(int(max_gap or 0), MAX_CHAIN_GAP)), min_iou)
    chain = [(frame, chosen)]
    index, det = frame, chosen
    while id(det) in before:
        index, det = before[id(det)][0], before[id(det)][1]
        chain.insert(0, (index, det))
    index, det = frame, chosen
    while id(det) in after:
        index, det = after[id(det)][2], after[id(det)][3]
        chain.append((index, det))
    return [{'i': i, 'box': list(d['box']), 'label': d.get('label', '')} for i, d in chain]


def _prolong(det, index, velocity, direction, count, last, deduced):
    """Prolonge `det` (à `index`) de `count` images vers l'avant (`direction=1`) ou l'arrière
    (`-1`), à `velocity` (pixels par image, dans le sens du temps) tenue constante — la
    fonction commune `extrapolate_speed_accel`, nourrie de deux points pour qu'elle n'invente
    pas d'accélération. Le temps est retourné vers l'arrière."""
    from wama_data.functions.kinematics.extrapolation import extrapolate_speed_accel
    cx, cy = _center(det['box'])
    width, height = det['box'][2] - det['box'][0], det['box'][3] - det['box'][1]
    vx, vy = velocity if velocity else (0.0, 0.0)
    vx, vy = vx * direction, vy * direction
    track = extrapolate_speed_accel([[-1.0, cx - vx, cy - vy], [0.0, cx, cy]], count, dt=1.0)
    for step, (_t, x, y) in enumerate(track[2:], start=1):
        frame = index + direction * step
        if frame < 0 or (last is not None and frame > last):
            break
        deduced.setdefault(frame, []).append(_deduced(
            det, (x - width / 2, y - height / 2, x + width / 2, y + height / 2),
            extrapolated=True))


def max_gap_for(fps: float, wanted: int) -> int:
    """Le trou le plus long que l'on comble : le RÉGLAGE, tel quel.

    ⚠ Jusqu'au 2026-10-05 il était plafonné en silence à 0,5 s de vidéo : un réglage de 50
    images valait 7 à 15 i/s (card #1026) — le réglage mentait. Le plafond protégeait d'un
    flou qui suivrait un autre objet ; c'est désormais le rattachement par piste OU par
    position plausible (`_link_cost`) qui l'évite, et le réglage dit ce qu'il fait. `fps` reste lu par
    les appelants qui raisonnent en secondes."""
    return max(0, int(wanted or 0))


# ── Rendu d'un média depuis ses détections ────────────────────────────────────────────────────
def rewrite_media(source: str, frames: dict, apply, output_path: str, *, on_frame=None,
                  progress=None, paint_empty: bool = False, kept=None, indexed: bool = False) -> str:
    """Réécrit le média `source` en peignant chaque frame avec SES détections :
    `apply(image, détections) -> image` (le floutage, ou le dessin d'aperçu). Rend le chemin
    RÉELLEMENT écrit.

    Une VIDÉO passe par le rendu commun `video_render.render_video` (sorti d'ici le 2026-10-29,
    quand l'enhancer en est devenu le second appelant) : le conteneur de `output_path` — le format
    d'origine quand l'appelant y met l'extension de la source (l'anonymizer) —, UN seul encodage,
    chaque image à SON horodatage d'origine, l'audio de la source recopié à ses propres temps
    (2026-10-28, demande de Fabien : le moins de conversions possible, sans désynchronisation).
    Les images sont lues par OpenCV, comme la détection les a lues (`ultralytics`) : les boîtes
    tombent sur les mêmes images, rotation déclarée comprise. Jusqu'au 2026-10-28 : une vidéo MJPEG
    intermédiaire, puis un second encodage H.264 en `.mp4` imposé, à cadence CONSTANTE, l'audio
    réencodé. Un conteneur hors de la table sort en `.mp4`.

    `frames`   : {indice: [détections]} (`by_frame`) ;
    `on_frame` : `callback(indice, image d'origine, image peinte, détections)` — l'aperçu
                 « pendant » de la tâche, qu'elle limite elle-même dans le temps ;
    `progress` : `callback(faites, total)` ;
    `kept`     : les plages GARDÉES d'une vidéo coupée par la card — seules elles sont rendues
                 (`render_video`) ;
    `indexed`  : `apply(image, détections, indice)` — la peinture reçoit l'indice de l'image (0
                 pour une image fixe), pour un réglage qui VARIE dans le temps (2026-12-06,
                 `setting_tracks`).

    Une frame sans détection est écrite telle quelle (aucun calcul) — sauf `paint_empty` : une
    peinture qui couvre ce qui n'est PAS détecté (l'inversion du floutage, 2026-11-25) la peint
    aussi."""
    import cv2
    from .video_utils import is_image
    if is_image(source):
        image = cv2.imread(source)
        if image is None:
            raise RuntimeError(f"Image illisible : {os.path.basename(source)}")
        found = frames.get(0, [])
        painted = ((apply(image.copy(), found, 0) if indexed else apply(image.copy(), found))
                   if found or paint_empty else image)
        ext = os.path.splitext(output_path)[1].lower()
        params = ([cv2.IMWRITE_JPEG_QUALITY, 95] if ext in ('.jpg', '.jpeg')
                  else [cv2.IMWRITE_PNG_COMPRESSION, 3] if ext == '.png' else [])
        os.makedirs(os.path.dirname(os.path.abspath(output_path)), exist_ok=True)
        if not cv2.imwrite(output_path, painted, params):
            raise RuntimeError(f"Écriture impossible : {os.path.basename(output_path)}")
        if on_frame:
            on_frame(0, image, painted, found)
        if progress:
            progress(1, 1)
        return output_path

    from .video_render import render_video

    def paint(index, image):
        found = frames.get(index, [])
        if not (found or paint_empty):
            return image
        return apply(image.copy(), found, index) if indexed else apply(image.copy(), found)

    def said(index, original, painted):
        on_frame(index, original, painted, frames.get(index, []))

    return render_video(source, paint, output_path, on_frame=said if on_frame else None,
                        progress=progress, kept=kept)
