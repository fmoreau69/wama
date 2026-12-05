"""Les ATTRIBUTS d'un objet détecté — couleur, taille, profondeur — rangés dans le document
`detections` (`common/utils/detections.py`), sous `attrs`, objet par objet.

Né le 2026-11-24 (`ROADMAP §17quater` B, décision de Fabien : « couleur et profondeur d'abord,
relations ensuite ») : une étape QUALIFICATION entre la détection et ce qui la consomme (le
floutage de l'anonymizer, demain le Detector et l'annotation du monde Data). Les attributs sont
DÉTERMINISTES et explicables — le concile (2026-11-19) les a validés tels quels : la couleur est
celle de la majorité des pixels de l'objet (teinte, saturation, valeur), la taille sa part de
l'image, la profondeur la médiane de la carte de profondeur sous lui.

    det['attrs'] = {'color': 'red', 'color_share': 0.42,     # couleur majoritaire, sa part
                    'color_sure': True,                       # …et c'est celle de l'objet, pas du décor
                    'size': 'small', 'area': 0.0041,          # part de l'image couverte
                    'depth': 3.2, 'plane': 'foreground'}      # médiane sous l'objet ; plan

  • `color` : un nom du vocabulaire `COLORS` (anglais, comme les libellés) ;
  • `size`  : `small` (< `SMALL_AREA` de l'image), `medium`, `large` (≥ `LARGE_AREA`) ;
  • `plane` : `foreground` quand l'objet est plus PROCHE que la médiane de la scène, sinon
    `background` ; `depth` est en mètres si le modèle de profondeur le déclare (`metric`, écrit au
    niveau du document), à une échelle près sinon — le plan, lui, ne dépend pas de l'échelle.

Un attribut qu'on ne sait pas dire (objet trop petit, profondeur non calculée sur cette image)
est ABSENT : une sélection ne l'écarte jamais (`detections.without_attributes`) — ce qu'on n'a pas
vu n'est jamais laissé net.

Aucun modèle n'est chargé ici : la carte de profondeur est passée par l'appelant
(`depth_of`, typiquement `common/backends/depth_engine.estimate_depth`), qui l'obtient par la
route des modèles.

Les attributs se DEMANDENT aussi (2026-11-25, `ROADMAP §17quater` B) : un concept compris d'une
description (« red car », « small face in the background ») se lit en concept + attributs
(`read_concept`), avec les MÊMES vocabulaires — ce qu'on sait dire d'un objet est ce qu'on sait
en demander. Le routeur commun en tire son plan (`detection_ensemble.route_concepts`), le
document le garde, la sélection le suit (`detections.within_request`).
"""
from __future__ import annotations

import re

import numpy as np

from wama.common.utils.natural_logic import WORDS, is_everything, says, surely_excepts

#: Les couleurs nommées, dans l'ordre où une sélection les propose.
COLORS = ('red', 'orange', 'yellow', 'green', 'cyan', 'blue', 'purple', 'pink', 'brown',
          'white', 'gray', 'black')
#: Les tailles, de la plus petite à la plus grande.
SIZES = ('small', 'medium', 'large')
#: Les plans, du plus proche au plus lointain.
PLANES = ('foreground', 'background')

#: Part de l'image en deçà de laquelle un objet est PETIT, et au-delà de laquelle il est GRAND.
SMALL_AREA = 0.01
LARGE_AREA = 0.10
#: Pixels sous lesquels un objet est trop petit pour qu'on dise sa couleur.
MIN_COLOR_PIXELS = 30

#: Ce qu'il faut à une couleur pour PROUVER quelque chose (`color_sure`, 2026-12-03 — ce qu'une consigne
#: épargne, « sauf la voiture rouge ») : sa part sur le CONTOUR de l'objet ; sur une simple boîte, la moitié,
#: et au plus la moitié de cette part tout autour (`SURROUNDING` de la boîte de chaque côté). Mesuré sur
#: les 144 personnes et véhicules de COCO128 : la couleur majoritaire d'une boîte est souvent celle du
#: décor (des joueurs en blanc lus « vert » ou « jaune » à 66 % de leur boîte, la pelouse).
SURE_ON_SHAPE, SURE_IN_BOX, SURROUNDING = 0.4, 0.5, 0.5

#: Le nom de l'attribut que dit chaque valeur des vocabulaires (`red` → `color`).
VALUE_ATTRIBUTE = {**{c: 'color' for c in COLORS}, **{s: 'size' for s in SIZES},
                   **{p: 'plane' for p in PLANES}}
#: Les graphies qu'un modèle de langue écrit pour une valeur sans écrire son nom.
_SYNONYMS = {'grey': 'gray', 'violet': 'purple', 'big': 'large', 'tiny': 'small'}
#: Les RANGS qu'une description demande (« la plus proche »), et ce qui les classe : l'attribut
#: lu et le sens — le premier de l'image après tri est le seul gardé (`detections.within_request`).
#: La PLACE dans l'image (2026-12-05, `ROADMAP §17bis`) se lit sur `x` (de la gauche) et `y` (du haut),
#: en % de l'image (`detections.position_of`) : aucune qualification, la géométrie suffit. Un objet se
#: classe là où il est sur l'IMAGE DE RÉFÉRENCE (décision de Fabien : « la 2ᵉ plus à droite » se choisit
#: sur l'image montrée, puis cette personne est suivie) — jamais par la médiane de ses images.
RANKS = {'nearest': ('depth', False), 'farthest': ('depth', True),
         'largest': ('area', True), 'smallest': ('area', False),
         'leftmost': ('x', False), 'rightmost': ('x', True),
         'topmost': ('y', False), 'bottommost': ('y', True)}
#: Les mesures de PLACE (celles qui se lisent sur l'image de référence).
POSITION_KEYS = ('x', 'y')
_RANK_WORDS = {'nearest': 'nearest', 'closest': 'nearest', 'farthest': 'farthest',
               'furthest': 'farthest', 'largest': 'largest', 'biggest': 'largest',
               'smallest': 'smallest', 'leftmost': 'leftmost', 'rightmost': 'rightmost',
               'topmost': 'topmost', 'uppermost': 'topmost', 'bottommost': 'bottommost',
               'lowermost': 'bottommost'}
#: « the second person from the right » : le côté d'où l'on compte, dit APRÈS l'objet.
_FROM_SIDE = {'left': 'leftmost', 'right': 'rightmost', 'top': 'topmost', 'bottom': 'bottommost'}
#: Le NUMÉRO d'un rang (« the second nearest car ») et le NOMBRE gardé (« the two nearest cars »), dits
#: en tête — le rang se compte à partir du premier (`nth`), et en garde `count` de suite.
_ORDINALS = {word: n for n, word in enumerate(
    ('first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'), 1)}
_CARDINALS = {word: n for n, word in enumerate(
    ('one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten'), 1)}
#: Les mots qui disent qu'un objet APPARTIENT à un autre (« face of person », « logo on car ») —
#: son centre est dans la boîte de l'autre (`wama_data…shapes.box_centre_inside`).
RELATION_WORDS = ('of', 'on')
_ARTICLES = ('the', 'a', 'an')

# Teintes OpenCV (0-180) → nom : bornes HAUTES exclues, dans l'ordre. Le rouge enjambe 0.
_HUES = ((8, 'red'), (20, 'orange'), (33, 'yellow'), (78, 'green'), (95, 'cyan'),
         (130, 'blue'), (150, 'purple'), (170, 'pink'), (181, 'red'))


def _shape_of(det: dict, shape):
    """Le masque booléen du CONTOUR de l'objet, ou None (pas de contour, ou un contour vide)."""
    from wama.common.utils.detections import polygons_to_mask
    if not det.get('polygons'):
        return None
    mask = np.asarray(polygons_to_mask(det['polygons'], tuple(shape[:2]))) > 0
    return mask if mask.any() else None


def _mask_of(det: dict, shape) -> 'np.ndarray':
    """Le masque booléen de l'objet : son contour quand il en a un, sa boîte sinon."""
    h, w = shape[:2]
    outline = _shape_of(det, shape)
    if outline is not None:
        return outline
    x1, y1, x2, y2 = [int(v) for v in det.get('box') or (0, 0, 0, 0)]
    mask = np.zeros((h, w), dtype=bool)
    mask[max(0, y1):max(0, min(h, y2)), max(0, x1):max(0, min(w, x2))] = True
    return mask


def _pixel_names(hsv: 'np.ndarray') -> 'np.ndarray':
    """Le nom de couleur de chaque pixel HSV (N×3, OpenCV), en rangs de `COLORS`."""
    h, s, v = hsv[:, 0].astype(int), hsv[:, 1].astype(int), hsv[:, 2].astype(int)
    index = {name: i for i, name in enumerate(COLORS)}
    out = np.full(len(hsv), index['red'], dtype=int)
    low = 0
    for high, name in _HUES:
        out[(h >= low) & (h < high)] = index[name]
        low = high
    out[(out == index['orange']) & (v < 150)] = index['brown']
    achromatic = s < 40                     # peu saturé : blanc ou gris, quelle que soit la teinte
    out[achromatic] = np.where(v[achromatic] > 200, index['white'], index['gray'])
    out[v < 50] = index['black']            # trop sombre pour qu'une teinte se dise
    return out


def dominant_color(image_bgr, det: dict) -> dict:
    """La couleur de la MAJORITÉ des pixels de l'objet, et sa part — `{}` quand l'objet est trop
    petit pour la dire (`MIN_COLOR_PIXELS`). `color_sure` quand elle est celle de l'OBJET et non du décor
    que sa boîte contient (`SURE_ON_SHAPE`, `SURE_IN_BOX`) : une couleur peu sûre suffit à flouter,
    jamais à laisser net."""
    outline = _shape_of(det, image_bgr.shape)
    mask = _mask_of(det, image_bgr.shape) if outline is None else outline
    shares = _color_shares(image_bgr[mask])
    if shares is None:
        return {}
    best = int(shares.argmax())
    share = float(shares[best])
    out = {'color': COLORS[best], 'color_share': round(share, 3)}
    if outline is not None:
        sure = share >= SURE_ON_SHAPE
    else:
        sure = share >= SURE_IN_BOX
        if sure:
            x1, y1, x2, y2 = [int(v) for v in det.get('box') or (0, 0, 0, 0)]
            dx, dy = int((x2 - x1) * SURROUNDING), int((y2 - y1) * SURROUNDING)
            h, w = image_bgr.shape[:2]
            around = np.zeros((h, w), dtype=bool)
            around[max(0, y1 - dy):min(h, y2 + dy), max(0, x1 - dx):min(w, x2 + dx)] = True
            beside = _color_shares(image_bgr[around & ~mask])
            # Rien autour à comparer (l'objet remplit l'image) : rien ne dit que ce n'est pas le décor.
            sure = beside is not None and float(beside[best]) <= share / 2
    return {**out, 'color_sure': True} if sure else out


def _color_shares(pixels):
    """La part de chaque couleur nommée parmi ces pixels BGR, ou None s'il y en a trop peu."""
    import cv2
    if len(pixels) < MIN_COLOR_PIXELS:
        return None
    hsv = cv2.cvtColor(pixels.reshape(-1, 1, 3).astype(np.uint8), cv2.COLOR_BGR2HSV).reshape(-1, 3)
    return np.bincount(_pixel_names(hsv), minlength=len(COLORS)) / len(hsv)


def size_of(det: dict, width: int, height: int) -> dict:
    """La part de l'image que couvre la boîte de l'objet, et sa classe de taille."""
    total = float(width or 0) * float(height or 0)
    x1, y1, x2, y2 = [float(v) for v in det.get('box') or (0, 0, 0, 0)]
    if total <= 0:
        return {}
    area = max(0.0, x2 - x1) * max(0.0, y2 - y1) / total
    size = 'small' if area < SMALL_AREA else ('large' if area >= LARGE_AREA else 'medium')
    return {'size': size, 'area': round(area, 4)}


def depth_of(depth_map, det: dict, scene_depth: float) -> dict:
    """La profondeur médiane sous l'objet et son plan, par rapport à la médiane de la scène
    (`scene_depth`) — `{}` quand la carte ne dit rien sous lui. La mesure est la brique commune
    du monde Data (`depth_geometry.masked_depth`, à côté du contact au sol du cam_analyzer)."""
    from wama_data.functions.geometry.depth_geometry import masked_depth
    depth = masked_depth(depth_map, _mask_of(det, depth_map.shape))
    if depth is None:
        return {}
    return {'depth': round(depth, 2),
            'plane': 'foreground' if depth < float(scene_depth) else 'background'}


def qualify(doc: dict, frames, *, color: bool = True, size: bool = True, depth=None,
            depth_every: int = 1) -> dict:
    """Le document QUALIFIÉ — une copie, l'original intact : chaque détection reçoit ses
    attributs (`attrs`). `frames` rend `(index, image BGR)` des images qui portent des
    détections, dans l'ordre (`iter_frames`). `depth` : une fonction image → carte de profondeur
    (même taille ou non : le masque se pose sur la carte), appelée une image sur `depth_every`
    (une vidéo : une par seconde suffit à dire un plan) ; sur les autres, l'objet (sa piste, ou la
    chaîne de ses maillons sans piste : `detections.object_keys`) reprend la profondeur mesurée
    ailleurs sur lui ; un objet jamais mesuré n'en a pas."""
    from wama.common.utils.detections import object_keys
    out = {**doc, 'frames': [{**frame, 'd': [dict(d) for d in frame.get('d') or []]}
                             for frame in doc.get('frames') or []]}
    out.pop('_index', None)
    object_of = object_keys(out) if depth is not None else {}
    by_index = {frame['i']: frame for frame in out['frames']}
    width, height = doc.get('width') or 0, doc.get('height') or 0
    step = max(1, int(depth_every or 1))
    object_depths, last = {}, None
    for index, image in frames:
        frame = by_index.get(index)
        if frame is None or image is None:
            continue
        # L'écart depuis la dernière mesure, pas le numéro : une vidéo analysée une image sur 4 à 25 i/s ne porte
        # un multiple de 25 que toutes les quatre secondes.
        due = depth is not None and (last is None or index - last >= step)
        last = index if due else last
        depth_map = depth(image) if due else None
        scene = float(np.nanmedian(depth_map)) if depth_map is not None else None
        for det in frame['d']:
            attrs = dict(det.get('attrs') or {})
            if color:
                attrs.update(dominant_color(image, det))
            if size:
                attrs.update(size_of(det, width or image.shape[1], height or image.shape[0]))
            if depth_map is not None:
                found = depth_of(depth_map, det, scene)
                attrs.update(found)
                if found:
                    object_depths.setdefault(object_of.get(id(det)), []).append(found)
            if attrs:
                det['attrs'] = attrs
    if object_depths:
        for frame in out['frames']:
            for det in frame['d']:
                measured = object_depths.get(object_of.get(id(det)))
                if measured and 'plane' not in (det.get('attrs') or {}):
                    planes = [m['plane'] for m in measured]
                    # Repris de l'objet, pas lu sur cette image : ne prouve ni ne dément rien ICI (`_spared`).
                    det['attrs'] = {**(det.get('attrs') or {}), 'plane_inherited': True,
                                    'depth': round(float(np.median([m['depth'] for m in measured])), 2),
                                    'plane': max(set(planes), key=planes.count)}
    out['qualified'] = [name for name, on in (('color', color), ('size', size),
                                              ('depth', depth is not None)) if on]
    return out


def read_concept(phrase: str) -> tuple:
    """`(concept, attributs)` d'un concept COMPRIS d'une description — « red car » →
    `('car', {'color': 'red'})`, « small face in the background » → `('face', {'size': 'small',
    'plane': 'background'})`. Lus : les valeurs des vocabulaires (`VALUE_ATTRIBUTE`) en tête du
    groupe nominal, une par attribut, et le plan en fin (« in the foreground »). Un concept qui ne
    serait plus rien sans eux reste tel quel (« white »), sans attribut. Aucun modèle, aucune
    langue devinée : la description a déjà été comprise en anglais par la pipeline de prompts."""
    text = ' '.join(str(phrase or '').split())
    words = text.split(' ') if text else []
    attrs = {}
    for plane in PLANES:
        for tail in (('in', 'the', plane), ('in', plane)):
            if len(words) > len(tail) and tuple(w.casefold() for w in words[-len(tail):]) == tail:
                attrs['plane'] = plane
                words = words[:-len(tail)]
                break
        if 'plane' in attrs:
            break
    while len(words) > 1:
        value = words[0].casefold()
        value = _SYNONYMS.get(value, value)
        name = VALUE_ATTRIBUTE.get(value)
        if name is None or name in attrs:
            break
        attrs[name] = value
        words = words[1:]
    return ' '.join(words), attrs


def _rank_number(word: str):
    """`('nth', n)` pour un ordinal (« second », « 2nd »), `('count', n)` pour un nombre (« two », « 2 »),
    sinon None."""
    word = word.casefold()
    if word in _ORDINALS:
        return 'nth', _ORDINALS[word]
    match = re.fullmatch(r'(\d+)(?:st|nd|rd|th)', word)
    if match:
        return 'nth', int(match.group(1))
    if word in _CARDINALS:
        return 'count', _CARDINALS[word]
    return ('count', int(word)) if word.isdecimal() and word.isascii() else None


def read_request(phrase: str) -> dict:
    """La DEMANDE que porte un concept compris (2026-11-25, `ROADMAP §17quater` B : relations et
    rang) — `{'phrase'}` et, quand ils sont dits, `'rank'` (`RANKS`) et `'of'` (la phrase de
    l'objet auquel il appartient) : « nearest face of red person » → `{'phrase': 'face', 'rank':
    'nearest', 'of': 'red person'}`. Le rang se lit en tête, la relation au premier mot de
    `RELATION_WORDS` entre deux groupes ; `phrase` et `of` se lisent ensuite par `read_concept`.
    Les articles de tête sont ignorés. Rien n'est deviné : ce qui ne suit pas ces formes reste
    la phrase."""
    words = [w for w in ' '.join(str(phrase or '').split()).split(' ') if w]
    while len(words) > 1 and words[0].casefold() in _ARTICLES:
        words = words[1:]
    out = {}
    # Le numéro ou le nombre d'un rang (2026-12-05) : « second rightmost person », « two nearest cars »,
    # « the 2nd person from the right » — lu seulement quand un rang le suit, ou finit la phrase.
    counted = _rank_number(words[0]) if len(words) > 2 else None
    rest = words[1:] if counted else words
    low = [w.casefold() for w in rest]
    side = 0                                   # les mots de « from (the) right » en fin de phrase
    # …sauf derrière une RELATION : « face of the second person from the right » range la personne,
    # pas le visage — ce rang appartient à la phrase de l'objet, il ne remonte pas à la tête.
    related = any(w in RELATION_WORDS for w in low[1:-1])
    if len(low) > 2 and low[-1] in _FROM_SIDE and not related:
        side = 3 if len(low) > 3 and low[-3:-1] == ['from', 'the'] else 2 if low[-2] == 'from' else 0
    if len(rest) > 1 and low[0] in _RANK_WORDS:
        out['rank'] = _RANK_WORDS[low[0]]
        words = rest[1:]
    elif side:
        out['rank'] = _FROM_SIDE[low[-1]]
        words = rest[:-side]
    else:
        counted = None
    if counted and counted[1] > 1:
        out[counted[0]] = counted[1]
    for i, word in enumerate(words):
        if 0 < i < len(words) - 1 and word.casefold() in RELATION_WORDS:
            owner = words[i + 1:]
            while len(owner) > 1 and owner[0].casefold() in _ARTICLES:
                owner = owner[1:]
            out['of'] = ' '.join(owner)
            words = words[:i]
            break
    out['phrase'] = ' '.join(words)
    return out


#: Ce qui introduit ce qu'une demande ÉPARGNE : les mots ANGLAIS de l'exception (`natural_logic.WORDS` — la
#: phrase lue ici a été comprise en anglais), et le « not » qu'un modèle de langue glisse de lui-même devant
#: un attribut, un rang ou une relation (« face not in the foreground »). Devant autre chose (« person not
#: wearing helmet »), « not » appartient à la phrase : le modèle à description la reçoit entière.
_EXCEPT = re.compile(
    r'(?:^|\s+)(?:(?:' + '|'.join(WORDS['except']['en']) + r')\s+|not\s+(?=(?:(?:' + '|'.join(_ARTICLES) + r')\s+)?(?:'
    + r'in\s+(?:the\s+)?(?:' + '|'.join(PLANES) + r')|(?:' + '|'.join(RELATION_WORDS) + r')\s|(?:'
    + '|'.join((*VALUE_ATTRIBUTE, *_SYNONYMS, *_RANK_WORDS)) + r')(?:\s|$))))', re.IGNORECASE)
#: Ce qui désigne quelqu'un que WAMA ne connaît pas (« tous les visages sauf le mien », « sauf mon fils ») :
#: un modèle à description répondrait oui à n'importe quel visage (`names_somebody`).
PERSONAL = ('my', 'mine', 'me', 'myself', 'i', 'our', 'ours', 'us', 'your', 'yours', 'you', 'his', 'him', 'her',
            'hers', 'their', 'theirs', 'them', 'son', 'daughter', 'wife', 'husband', 'mother', 'father', 'mom', 'dad',
            'brother', 'sister', 'friend', 'colleague', 'boss', 'named', 'called')
#: Les mots COMMUNS qu'une exception sur des gens peut employer (`names_somebody`). Une liste d'ADMIS, pas
#: d'exclus : un nom propre est n'importe quel mot, aucune liste ne les arrêterait tous. Un mot commun qui manque
#: coûte une exception qui ne joue pas, et c'est dit ; l'ajouter ici.
PEOPLE = tuple("""face head body hand eye hair person human man woman child adult kid boy girl baby toddler teenager teen
    lady gentleman people everyone everybody someone somebody crowd audience group team staff silhouette portrait figure
    pedestrian driver passenger cyclist biker motorcyclist rider worker employee officer police policeman policewoman
    firefighter fireman soldier guard doctor nurse patient teacher professor student pupil player goalkeeper referee athlete
    runner speaker presenter musician singer dancer actor actress customer visitor waiter waitress bride groom journalist
    photographer researcher scientist engineer technician operator instructor coach pilot cashier plate license badge tag
    tattoo signature name document card""".split())
_SUPPORTS = tuple("""poster screen photo picture image painting billboard advertisement magazine newspaper television monitor
    wall window mirror door stage sidewalk pavement road street crosswalk podium platform trailer statue mannequin mascot
    doll toy drawing cartoon avatar robot animal logo sign text brand vehicle van taxi ambulance motorbike scooter bike
    tractor left right middle center centre top bottom side corner background foreground edge camera counter desk table
    chair bench wheelchair umbrella phone""".split())
_DESCRIBING = tuple("""of on in at by with without near next to behind beside inside outside under front from and or the a an who
    that is are not wearing holding carrying standing sitting seated walking riding driving running looking facing talking
    working speaking playing crossing lying waiting masked blurry blurred partially visible hidden pregnant elderly
    first second third last only closest furthest lab glass orange
    helmet hat cap hood glasses sunglasses goggles mask vest jacket coat shirt tshirt sweater hoodie dress skirt pants
    trousers jeans shorts suit uniform scarf gloves shoes boots bag high visibility reflective safety clothes clothing
    outfit apron veil beard mustache long short bald blond blonde dark light striped old young tall""".split())
_PLURALS = {'children': 'child', 'people': 'person', 'babies': 'baby', 'ladies': 'lady'}


def _singular(word: str) -> str:
    word = word.casefold()
    if word.endswith('men'):
        return word[:-2] + 'an'                                    # « women », « policemen »
    return _PLURALS.get(word) or (word[:-1] if len(word) > 3 and word.endswith('s') and not word.endswith('ss')
                                  else word)


def _vocabulary() -> tuple:
    """`(objets, noms, mots admis)` : les mots anglais, au singulier, que WAMA connaît dans une consigne."""
    from wama.common.services.model_coverage import CLASS_LABELS
    classes = {_singular(word) for name in CLASS_LABELS for word in name.split()} | set(_SUPPORTS)
    nouns = classes | set(PEOPLE)
    return classes - set(PEOPLE), nouns, nouns | {
        _singular(word) for word in (*_DESCRIBING, *VALUE_ATTRIBUTE, *_SYNONYMS, *_RANK_WORDS)}


def already_english(concept: str) -> bool:
    """`concept` n'est-il fait que de mots anglais connus ? Il ne se traduit alors pas : « car » (la voiture) relu
    comme du français devenait « because », que SAM3 cherchait (mesuré sur une vidéo le 2026-12-04). La langue
    d'un mot seul ne se détecte pas (`text_language` n'est jamais sûre à cette longueur)."""
    words = re.findall(r"[^\W\d_]+", str(concept or ''))
    common = _vocabulary()[2] | {'except'}
    return bool(words) and all(_singular(word) in common for word in words)


def names_somebody(spared: dict) -> bool:
    """Ce qu'une exception épargne (`read_request`, plus `source` : ce dont il sort, ou les demandes voisines
    quand il est donné seul) désigne-t-il une personne PRÉCISE ? Elle n'est alors jamais cherchée, ni prouvée :
    rien n'est épargné, et c'est dit.

    Un mot personnel (`PERSONAL`) le dit toujours. Sur un OBJET (un logo, une voiture), tout autre mot est une
    marque, qui se lit (« Renault logo »). Ailleurs la prudence est celle de l'exception : chaque mot doit être un
    mot commun connu, et chaque groupe nommer quelque chose — « face of paul », « paul's face », « person
    Marie » ne passent pas ; une majuscule ailleurs que sur un nom de gens non plus (« face of Brown »)."""
    words = {unit: [w for w in re.findall(r"[^\W\d_]+", spared.get(unit) or '') if len(w) > 1 or w in 'iI']
             for unit in ('phrase', 'of', 'source')}
    said = words['phrase'] + words['of']
    if any(word.casefold() in PERSONAL and word != 'US' for word in said):
        return True
    things, nouns, common = _vocabulary()
    about = [_singular(word) for word in words['source'] or words['phrase']]
    if about and about[-1] in things:
        return False
    for unit in ('phrase', 'of'):
        read = [_singular(word) for word in words[unit]]
        if (spared.get(unit) and not any(word in nouns for word in read)) or any(word not in common for word in read):
            return True
    return any(word[0].isupper() and _singular(word) not in PEOPLE for word in said if len(word) > 1)


_PRONOUNS = ('one', 'ones', 'that', 'those')


def read_exceptions(phrase: str) -> tuple:
    """`(ce qui est demandé, [ce qui est épargné])` d'une phrase comprise (2026-12-03, « les visages sauf
    celui du premier plan ») — « face except face in the foreground » → `('face', ['face in the
    foreground'])`. Un épargné qui ne nomme pas son objet (« except the red one », « except nearest »,
    « not in the foreground ») prend celui de la demande. Vide à gauche : l'épargné est donné seul, il vaut
    pour les demandes voisines. Sans exception : `(phrase, [])`."""
    text = ' '.join(str(phrase or '').split())
    asked, *spared = _EXCEPT.split(text)
    asked = asked.strip()
    head = read_concept(read_request(asked)['phrase'])[0] if asked else ''
    out = []
    for part in spared:
        words = [w for w in part.split(' ') if w]
        while len(words) > 1 and words[0].casefold() in _ARTICLES:
            words = words[1:]
        if head and words:
            named = [head if w.casefold() in _PRONOUNS else w for w in words]
            if words == named:
                if words[0].casefold() in ('in',) + RELATION_WORDS:
                    named = [head] + words                       # « not in the foreground », « not on car »
                elif all(w.casefold() in _RANK_WORDS or _SYNONYMS.get(w.casefold(), w.casefold()) in VALUE_ATTRIBUTE
                         for w in words):
                    named = words + [head]                       # « except nearest », « except red »
            words = named
        if words and ' '.join(words) not in out:
            out.append(' '.join(words))
    return asked, out


def resolve_everything(understood: str, said: str) -> str:
    """La consigne comprise (`understood`), remise d'aplomb quand l'utilisateur a DIT « tout sauf… » (`said`, sa
    phrase) : mesuré le 2026-12-04 sur le vrai modèle de langue, « tout sauf les visages et les plaques » est
    compris « face, license plate » (4 fois sur 4) — l'inverse, et rien ne le disait. Ces mots-là se reconnaissent
    sans lui. Ce qu'il a nommé est ÉPARGNÉ : « everything except face except license plate », que le routeur
    refuse en disant quoi faire. Toute autre phrase : telle quelle (`lost_exception` veille sur les tournures que
    cette liste ne connaît pas).

    Le réglage « Inverser » n'y entre PAS (relecteur neuf, même jour) : il ne périme que le floutage, un plan qui
    en dépendrait serait rejoué à l'envers ; et mettre à plat « person except red person » laissait tout le monde
    net."""
    if not says(said, 'everything'):
        return understood
    from wama.common.backends.detection_base import prompt_concepts
    named = []
    for concept in prompt_concepts(understood):
        asked, spared = read_exceptions(concept)
        named += spared or [asked]
    units = list(dict.fromkeys(one for one in named if one and not is_everything(one)))
    return 'everything except ' + ' except '.join(units) if units else understood


def lost_exception(understood: str, said: str) -> bool:
    """La phrase tapée dit une exception et le texte compris n'en porte AUCUNE : ce qui devait rester net est
    peut-être devenu ce qui est flouté, et l'inverse (« sauf les visages, floute tout » → « face »). Vrai quelle que
    soit la tournure — aucune liste de phrases ne les connaît toutes. La phrase tapée prime sur un texte compris
    corrigé à la main : c'est elle qu'il faut reformuler."""
    from wama.common.backends.detection_base import prompt_concepts
    return bool(str(understood or '').strip()) and surely_excepts(said) and not any(
        read_exceptions(concept)[1] for concept in prompt_concepts(understood))


def measures_of(step) -> set:
    """Ce qu'il faut MESURER sur les objets détectés pour répondre à un pas du plan du routeur
    (`detection_ensemble.route_concepts`) : `attributes` (couleur, taille — `qualify`) pour ses
    attributs, ceux de l'objet auquel il appartient, ou un rang ; `depth` en plus pour un plan
    demandé ou un rang de distance. Une relation sans attribut ne mesure rien : la boîte suffit.
    Chaque app traduit ces mesures en SES réglages (l'anonymizer : son étape « Qualification »)."""
    if step.get('void'):
        return set()                         # une exception qui n'épargnera rien ne mesure rien
    attrs = [step.get('attrs') or {}, (step.get('of') or {}).get('attrs') or {}]
    rank = RANKS.get(step.get('rank') or '')
    if rank and rank[0] in POSITION_KEYS:
        rank = None                          # une place se lit sur la boîte ou le contour : rien à mesurer
    need = {'attributes'} if (any(attrs) or rank) else set()
    if any('plane' in a for a in attrs) or (rank and rank[0] == 'depth'):
        need |= {'attributes', 'depth'}
    return need


def compatible(attrs: dict, wanted: dict) -> bool:
    """Un objet qualifié (`attrs`) répond-il à la demande (`wanted`) ? Un attribut qu'il ne porte
    pas ne l'écarte jamais — ce qu'on n'a pas vu n'est pas laissé net."""
    attrs = attrs or {}
    return all(attrs.get(name) in (None, value) for name, value in (wanted or {}).items())


def proven(attrs: dict, wanted: dict) -> bool:
    """L'inverse de la prudence de `compatible` : l'objet PORTE-T-IL, mesuré, tout ce qui est demandé ?
    Un attribut absent ne prouve rien — c'est la règle de ce qu'on ÉPARGNE (2026-12-03)."""
    attrs = attrs or {}
    return all(attrs.get(name) == value for name, value in (wanted or {}).items())


def iter_frames(source: str, frame_numbers, *, media: str = 'image'):
    """`(index, image BGR)` des images `frame_numbers` d'un média, dans l'ordre — une image se lit une
    fois, une vidéo d'un seul passage (aucun saut : la lecture séquentielle est la seule exacte
    image par image)."""
    import cv2
    wanted = sorted({int(i) for i in frame_numbers})
    if not wanted:
        return
    if media != 'video':
        image = cv2.imread(source, cv2.IMREAD_COLOR)
        if image is not None:
            yield wanted[0], image
        return
    capture = cv2.VideoCapture(source)
    try:
        index, pending = 0, set(wanted)
        last = wanted[-1]
        while index <= last:
            ok, image = capture.read()
            if not ok:
                break
            if index in pending:
                yield index, image
            index += 1
    finally:
        capture.release()
