"""
Les RÉGLAGES DANS LE TEMPS — une piste d'IMAGES CLÉS par réglage (`WAMA_APP_GENERATION_ROUTE
§10.7.15` ①, idée de Fabien du 2026-12-05, marche 1 le 2026-12-06). Pur : ni Django, ni app — le
monde Data et le Lab le lisent comme les Médias ; son jumeau navigateur est `wama-setting-track.js`
(`WamaSettingTrack`), tenu au même résultat par un test d'accord.

UNE IMAGE CLÉ est un événement de l'axe (`time`, en secondes du MÉDIA SOURCE — jamais du temps
joué : la piste ne bouge pas quand on change la vitesse de lecture ou qu'on coupe) qui porte une
VALEUR, la FORME du passage vers l'image clé suivante, et son ORIGINE :
  `{'time': 12.5, 'value': 31, 'shape': 'ease_in_out', 'origin': 'add'}`
  `{'time': 20.0, 'value': 9, 'shape': 'bezier', 'handles': [0.3, 0, 0.2, 1], 'origin': 'write'}`

LES FORMES DU PASSAGE (`SHAPES`) — celles que l'audiovisuel et le graphisme emploient, sous leurs
noms usuels (relevé du 2026-12-06 : After Effects, Blender, REAPER, CSS) :
  • `hold`   — la valeur est TENUE jusqu'à l'image clé suivante, où elle saute (« Hold » d'After
               Effects, « Constant » de Blender, « Square » de REAPER, `steps()` de CSS). Le cas
               décrit par Fabien : « conservés jusqu'à la prochaine image où il décide de remodifier » ;
  • `linear` — un changement à vitesse constante (« Linear » partout) ;
  • `ease`, `ease_in`, `ease_out`, `ease_in_out` — les courbes de Bézier CUBIQUES nommées de CSS
               (W3C css-easing-1, mêmes poignées) : départ lent, arrivée lente, les deux (le « Slow
               start/end » de REAPER, l'« Easy Ease » d'After Effects) ;
  • `bezier` — la même courbe à poignées LIBRES, `handles` = `[x1, y1, x2, y2]` dans le carré du
               passage (temps et valeur ramenés à 0–1), le `cubic-bezier()` de CSS : x dans [0, 1]
               (le temps ne revient pas en arrière), y libre (un dépassement est permis) ;
  • `smooth` — une courbe LISSE à travers les images clés voisines, sans dépassement : la tangente
               de chaque image clé se déduit de ses voisines (la « Auto Clamped » de Blender, la
               « Auto Bezier » d'After Effects). Calcul : l'interpolation monotone d'Hermite par
               morceaux (PCHIP, Fritsch-Carlson, celle de `scipy.interpolate.PchipInterpolator`).
La forme d'une image clé dit le passage VERS la suivante (la convention « sortante » d'After
Effects et de Lottie) ; la dernière ne passe vers rien.

LES VALEURS. Un NOMBRE se mélange ; une valeur COMPOSÉE (une plage `interval` : `{low, high,
outside}`) se mélange membre à membre, ses membres non numériques tenus ; tout le reste (un choix,
un interrupteur, un texte) est TENU quelle que soit la forme — un choix ne passe pas « à moitié ».

AVANT la première image clé, le réglage garde sa valeur de la card (`base`) ; après la dernière, la
valeur de celle-ci. Sans image clé, le réglage EST sa valeur de la card : rien ne change pour
l'existant.

L'ORIGINE (`ORIGINS`) garde d'où vient chaque image clé — la trace d'une expérimentation, et la
règle d'une piste AUTOMATIQUE surchargée à la main (demande de Fabien relayée le 2026-12-06 : « mode
automatique avec surcharge manuelle, ou manuel ») : une fonction qui réécrit la piste ne réécrit que
les images clés `auto` (`with_auto`). Une image clé EST une marque de l'axe (`catalog/marks.py`,
`DataType.EVENTS` : `time`, `origin`) : celle posée à la main porte l'origine d'une marque ajoutée
par un geste (`marks.ADDED`), et `services/setting_tracks.marks_tracks` rend les pistes d'une card
au lecteur des marques — un seul vocabulaire.

LES MODES D'ÉCRITURE (`WRITE_PASS_MODES`) : Touch, Latch, Write — les modes d'AUTOMATION des
stations audio (Pro Tools), dont la brique d'écriture pendant la lecture (`brick-playback-writing.js`)
et l'éditeur du transcriber (`transcriber.workers.WRITE_MODES`) empruntent les noms. Déclarés ICI,
lus par eux ; leur conduite à l'écran (quand une passe s'arme et se referme) vit UNE fois dans le
navigateur, `wama-write-modes.js` (`WamaWriteModes`), tenu aux mêmes noms par un test. Une PASSE
enregistrée entre dans une piste par `write_pass` (marche 3, 2026-12-07).

COPIER / COLLER (2026-12-13) : `excerpt` dit ce qu'on copie d'une piste (toute la piste, ou la
courbe exacte d'une plage), `rescaled` ramène une valeur de la plage du réglage copié à celle du
réglage où l'on colle (« proportion des plages », décision de Fabien), `paste` pose la copie à un
instant en REMPLAÇANT la courbe sur sa durée.
"""
from __future__ import annotations

import bisect
import math
from typing import Iterable, List, Optional

from ..catalog.marks import ADDED

#: Les formes du passage d'une image clé à la suivante.
SHAPES = ('hold', 'linear', 'smooth', 'ease', 'ease_in', 'ease_out', 'ease_in_out', 'bezier')
#: Les formes NOMMÉES à Bézier cubique : les poignées des mots-clés de CSS (css-easing-1).
EASING_HANDLES = {
    'ease': (0.25, 0.1, 0.25, 1.0),
    'ease_in': (0.42, 0.0, 1.0, 1.0),
    'ease_out': (0.0, 0.0, 0.58, 1.0),
    'ease_in_out': (0.42, 0.0, 0.58, 1.0),
}
#: Ce qu'un ÉCRAN dit de chaque forme (la page d'édition, la ligne de temps d'un aperçu) — dit à la
#: page avec la piste (`services/setting_tracks.face_entries`), jamais recopié dans un script.
SHAPE_LABELS = {
    'hold': 'Tenue (saut à la suivante)',
    'linear': 'Linéaire',
    'smooth': 'Lisse (sans dépassement)',
    'ease': 'Douce',
    'ease_in': 'Départ lent',
    'ease_out': 'Arrivée lente',
    'ease_in_out': 'Départ et arrivée lents',
    'bezier': 'Bézier (poignées libres)',
}
#: Les modes d'ENREGISTREMENT pendant la lecture — ceux d'automation des stations audio.
WRITE_PASS_MODES = ('touch', 'latch', 'write')
#: Les MODES D'AUTOMATION d'une piste (2026-12-07, décision de Fabien : le terme « Automation » et
#: ses modes par piste, ceux de Pro Tools) : `off` — les images clés sont gardées mais IGNORÉES, le
#: réglage reprend sa valeur de la card, constante ; `read` — la courbe est suivie ; puis les modes
#: d'écriture, où une passe s'écrit pendant la lecture (la courbe reste suivie hors d'une passe).
OFF, READ = 'off', 'read'
AUTOMATION_MODES = (OFF, READ) + WRITE_PASS_MODES
#: Le mode OFFSET de la piste de VITESSE de lecture (2026-12-10, décision de Fabien : « offset, on
#: lit la courbe que l'on pourrait ajuster dans son ensemble ») : la courbe est suivie, MULTIPLIÉE par
#: la consigne du transport — qui la décale entière, sans rien écrire. Propre à la vitesse : seule
#: une commande de la lecture (le transport) tient cette consigne ; en Off, c'est elle qui s'applique
#: seule, et en Lecture, y toucher passe la piste en Off (`wama-time-zone.js`, `speedDriver`).
OFFSET_MODE = 'offset'
PLAYBACK_MODES = (OFF, READ, OFFSET_MODE) + WRITE_PASS_MODES
#: Ce qu'un écran dit de chaque mode — dit à la page avec la piste, jamais recopié dans un script.
AUTOMATION_LABELS = {OFF: 'Off', READ: 'Lecture', OFFSET_MODE: 'Offset', 'touch': 'Touch',
                     'latch': 'Latch', 'write': 'Write'}


def automation_modes(playback: bool = False) -> tuple:
    """Les modes qu'offre une piste — ceux de la vitesse de lecture (`PLAYBACK_MODES`, que le
    transport pilote) ou ceux de tout réglage."""
    return PLAYBACK_MODES if playback else AUTOMATION_MODES
#: L'origine d'une image clé PRODUITE par une fonction — la seule que `with_auto` réécrit.
AUTO = 'auto'
#: D'où vient une image clé : posée à la main (l'origine d'une marque ajoutée par un geste,
#: `marks.ADDED`), produite par une fonction (`AUTO`), ENREGISTRÉE pendant la lecture dans l'un des
#: modes d'enregistrement, ou venue d'un contrôleur (MIDI, tablette).
ORIGINS = (ADDED, AUTO) + WRITE_PASS_MODES + ('controller',)
DEFAULT_SHAPE = 'hold'
DEFAULT_ORIGIN = ADDED
#: Comment un PROCESS honore un réglage qui varie (`ProcessSpec.over_time`) : image par image, ou
#: par TRANCHES (chaque plage jouée avec sa valeur, comme la coupe). Un process qui ne le déclare
#: pas lit la valeur de la card pour tout le fichier — et aucune piste n'est alors proposée.
HONOURS = ('frame', 'slices')
#: Deux images clés plus proches que cela sont au même instant (refusé : laquelle vaudrait ?).
SAME_TIME_S = 1e-6
#: Pas des tranches d'un passage PROGRESSIF (`slices`) quand l'appelant n'en dit pas.
SLICE_STEP_S = 0.1
#: Itérations de la recherche du temps d'une courbe de Bézier (bisection : le même résultat, au
#: bit près, que le jumeau navigateur).
_BEZIER_STEPS = 48


def _is_number(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def normalize_keys(keys: Optional[Iterable[dict]]) -> List[dict]:
    """Les images clés `keys` sous leur forme gardée — triées par temps, chacune
    `{time, value, shape, origin}` (+ `handles` pour `bezier`), et RIEN d'autre. Lève `ValueError`
    en le disant : temps illisible ou négatif, valeur absente, forme ou origine inconnue, poignées
    hors du carré, deux images clés au même instant. `[]` pour une piste vide."""
    shaped = []
    for rank, key in enumerate(keys or ()):
        if not isinstance(key, dict):
            raise ValueError(f"image clé n°{rank + 1} : un objet {{time, value}} est attendu")
        try:
            time = float(key.get('time'))
        except (TypeError, ValueError):
            raise ValueError(f"image clé n°{rank + 1} : temps illisible ({key.get('time')!r})")
        if not math.isfinite(time) or time < 0:
            raise ValueError(f"image clé n°{rank + 1} : le temps doit être positif ({time})")
        if key.get('value') is None:
            raise ValueError(f"image clé à {time:g} s : sans valeur")
        shape = key.get('shape') or DEFAULT_SHAPE
        if shape not in SHAPES:
            raise ValueError(f"image clé à {time:g} s : forme « {shape} » inconnue "
                             f"({', '.join(SHAPES)})")
        origin = key.get('origin') or DEFAULT_ORIGIN
        if origin not in ORIGINS:
            raise ValueError(f"image clé à {time:g} s : origine « {origin} » inconnue "
                             f"({', '.join(ORIGINS)})")
        one = {'time': time, 'value': key['value'], 'shape': shape, 'origin': origin}
        if shape == 'bezier':
            handles = key.get('handles')
            if (not isinstance(handles, (list, tuple)) or len(handles) != 4
                    or not all(_is_number(h) for h in handles)):
                raise ValueError(f"image clé à {time:g} s : une courbe de Bézier veut ses poignées "
                                 f"[x1, y1, x2, y2]")
            if not (0 <= handles[0] <= 1 and 0 <= handles[2] <= 1):
                raise ValueError(f"image clé à {time:g} s : les poignées restent dans le temps du "
                                 f"passage (x1 et x2 entre 0 et 1)")
            one['handles'] = [float(h) for h in handles]
        shaped.append(one)
    shaped.sort(key=lambda k: k['time'])
    for before, after in zip(shaped, shaped[1:]):
        if after['time'] - before['time'] < SAME_TIME_S:
            raise ValueError(f"deux images clés au même instant ({after['time']:g} s)")
    return shaped


def with_auto(keys: Iterable[dict], produced: Iterable[dict]) -> List[dict]:
    """La piste `keys` dont les images clés AUTOMATIQUES sont remplacées par `produced` (ce qu'une
    fonction vient de calculer, posé `origin='auto'`) : ce qui a été posé, enregistré ou joué au
    contrôleur reste. Une image clé produite au même instant qu'une image clé gardée lui cède la
    place — la main surcharge l'automatique ; une PASSE enregistrée (Touch, Latch, Write : `write_pass`)
    la surcharge sur toute sa PLAGE, ses bornes comprises (2026-12-07), sans quoi une nouvelle
    détection défairait l'enregistrement.

    La plage d'une passe se lit sur la piste, sans champ de plus : les images clés CONSÉCUTIVES d'un
    même mode d'enregistrement (`write_pass` remplace toute sa plage, automatiques comprises, et
    referme sur une image clé du même mode). ⚠ Deux passes du même mode qu'aucune image clé d'une
    autre origine ne sépare (une piste automatique CREUSE entre elles) se lisent comme une seule."""
    whole = normalize_keys(keys)
    kept = [k for k in whole if k['origin'] != AUTO]
    taken = [k['time'] for k in kept]
    fresh = [dict(k, origin=AUTO) for k in produced or ()]
    spans = _written_spans(whole)    # une image clé d'une autre origine sépare deux passes
    fresh = [k for k in normalize_keys(fresh)
             if not any(abs(k['time'] - t) < SAME_TIME_S for t in taken)
             and not any(start - SAME_TIME_S <= k['time'] <= end + SAME_TIME_S for start, end in spans)]
    return normalize_keys(kept + fresh)


def _written_spans(keys: List[dict]) -> List[tuple]:
    """Les plages `(début, fin)` des passes enregistrées de `keys` (triées) : chaque suite d'images
    clés consécutives d'un même mode d'enregistrement."""
    spans, run = [], None
    for key in keys:
        mode = key['origin'] if key['origin'] in WRITE_PASS_MODES else None
        if mode and run and run[0] == mode:
            run[2] = key['time']
        else:
            if run:
                spans.append((run[1], run[2]))
            run = [mode, key['time'], key['time']] if mode else None
    if run:
        spans.append((run[1], run[2]))
    return spans


# ── Le passage d'une image clé à la suivante ──────────────────────────────────────────────────

def _bezier_progress(u: float, x1: float, y1: float, x2: float, y2: float) -> float:
    """La progression (0 → 1, ou au-delà pour un dépassement) au temps relatif `u` d'une courbe de
    Bézier cubique de poignées (x1, y1), (x2, y2) — celle de `cubic-bezier()`. Le temps `x` croît
    avec le paramètre (x1, x2 dans [0, 1]) : une bisection le retrouve."""
    def coord(s, a, b):
        r = 1 - s
        return 3 * a * s * r * r + 3 * b * s * s * r + s * s * s
    low, high = 0.0, 1.0
    for _ in range(_BEZIER_STEPS):
        middle = (low + high) / 2
        if coord(middle, x1, x2) < u:
            low = middle
        else:
            high = middle
    return coord((low + high) / 2, y1, y2)


def _member(value, member):
    """Le nombre que porte `value` (member None) ou son membre `member` ; None s'il n'y en a pas."""
    found = value if member is None else (value.get(member) if isinstance(value, dict) else None)
    return float(found) if _is_number(found) else None


def _tangent(keys: list, k: int, member) -> float:
    """La pente (valeur par seconde) de la courbe LISSE à l'image clé `k` — PCHIP : nulle à un
    extremum, moyenne harmonique pondérée des pentes voisines ailleurs, formule à trois points aux
    bouts (celle de `scipy.interpolate.PchipInterpolator`). Une voisine sans nombre est un bout."""
    def y(j):
        return _member(keys[j]['value'], member) if 0 <= j < len(keys) else None

    def x(j):
        return keys[j]['time']
    here, before, after = y(k), y(k - 1), y(k + 1)
    if here is None or (before is None and after is None):
        return 0.0
    if before is not None and after is not None:
        h0, h1 = x(k) - x(k - 1), x(k + 1) - x(k)
        d0, d1 = (here - before) / h0, (after - here) / h1
        if d0 * d1 <= 0:
            return 0.0
        w1, w2 = 2 * h1 + h0, h1 + 2 * h0
        return (w1 + w2) / (w1 / d0 + w2 / d1)
    # Un bout : la pente de son passage, corrigée par le passage d'après (vers l'intérieur).
    if after is not None:
        h0, d0 = x(k + 1) - x(k), (after - here) / (x(k + 1) - x(k))
        further = y(k + 2)
        if further is None:
            return d0
        h1, d1 = x(k + 2) - x(k + 1), (further - after) / (x(k + 2) - x(k + 1))
    else:
        h0, d0 = x(k) - x(k - 1), (here - before) / (x(k) - x(k - 1))
        further = y(k - 2)
        if further is None:
            return d0
        h1, d1 = x(k - 1) - x(k - 2), (before - further) / (x(k - 1) - x(k - 2))
    slope = ((2 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
    if slope * d0 <= 0:
        return 0.0
    if d0 * d1 < 0 and abs(slope) > abs(3 * d0):
        return 3 * d0
    return slope


def _hermite(u: float, y0: float, y1: float, m0: float, m1: float) -> float:
    u2, u3 = u * u, u * u * u
    return ((2 * u3 - 3 * u2 + 1) * y0 + (u3 - 2 * u2 + u) * m0
            + (-2 * u3 + 3 * u2) * y1 + (u3 - u2) * m1)


def _blend(before, after, curve):
    """Le mélange de deux valeurs par `curve(membre, a, b)` : un nombre, une valeur composée membre
    à membre ; le reste tenu."""
    if _is_number(before) and _is_number(after):
        return curve(None, float(before), float(after))
    if isinstance(before, dict) and isinstance(after, dict):
        return {name: (curve(name, float(value), float(after[name]))
                       if _is_number(value) and _is_number(after.get(name)) else value)
                for name, value in before.items()}
    return before


def _between(keys: list, i: int, u: float):
    """La valeur au temps relatif `u` (0–1) du passage de l'image clé `i` à la suivante."""
    start, end = keys[i], keys[i + 1]
    shape = start['shape']
    if shape not in SHAPES or shape == 'hold':      # une forme inconnue ne s'invente pas : tenue
        return start['value']
    if shape == 'smooth':
        span = end['time'] - start['time']

        def curve(member, a, b):
            return _hermite(u, a, b, _tangent(keys, i, member) * span,
                            _tangent(keys, i + 1, member) * span)
    else:
        if shape == 'linear':
            progress = u
        else:
            handles = start.get('handles') if shape == 'bezier' else EASING_HANDLES[shape]
            progress = _bezier_progress(u, *handles)

        def curve(member, a, b):
            return a + (b - a) * progress
    return _blend(start['value'], end['value'], curve)


def value_at(keys: list, time: float, base=None):
    """La valeur du réglage à l'instant `time` (secondes du média source) selon ses images clés
    NORMALISÉES (`normalize_keys`) ; `base`, la valeur de la card, vaut avant la première. Sans
    image clé : `base`. Un instant illisible (NaN, infini) est AVANT la première image clé."""
    if not keys:
        return base
    if not _is_number(time) or time < keys[0]['time']:
        return base if base is not None else keys[0]['value']
    if time >= keys[-1]['time']:
        return keys[-1]['value']
    i = bisect.bisect_right([k['time'] for k in keys], time) - 1
    start, end = keys[i], keys[i + 1]
    return _between(keys, i, (time - start['time']) / (end['time'] - start['time']))


def rounded(value):
    """`value` (un nombre, ou les membres d'une valeur composée) à l'ENTIER le plus proche, une
    moitié vers le haut — la règle de `Math.round` du navigateur (`round` de Python arrondit une
    moitié vers le pair : 2,5 → 2). Pour un réglage rangé en entier ; le reste passe tel quel."""
    if _is_number(value):
        return int(math.floor(value + 0.5))
    if isinstance(value, dict):
        return {name: rounded(member) for name, member in value.items()}
    return value


#: Le plus de valeurs qu'une passe enregistrée peut apporter (une valeur lue par changement, au
#: battement de la lecture : une minute de réglage tenu et bougé sans cesse en donne quelques
#: milliers).
MAX_SAMPLES = 20000
#: Le RETOUR à la courbe d'avant, en fin de passe : la dernière valeur lue est tenue jusque-là, puis
#: rejoint en ligne droite ce que la piste disait à la fin (l'« AutoMatch » des stations audio).
RETURN_S = 0.1
#: Le SAUT d'une passe dont la première valeur lue diffère de la courbe à son début : la courbe d'avant
#: arrive jusqu'au début, la valeur lue part juste après — la courbe d'avant n'est pas tirée vers elle.
JUMP_S = 0.001


def _pass_shape(before, after) -> str:
    """Le passage entre deux valeurs LUES pendant une passe : linéaire entre deux nombres (une valeur
    qui bouge pendant qu'on tient le réglage) comme entre deux plages (membre à membre, `_blend`),
    tenu sinon (un choix ne passe pas à moitié)."""
    if (_is_number(before) and _is_number(after)) or (isinstance(before, dict) and isinstance(after, dict)):
        return 'linear'
    return DEFAULT_SHAPE


def _as_bezier(keys: list, i: int):
    """Le passage de l'image clé `i` à la suivante dit comme une Bézier cubique EXPLICITE —
    `(x1, y1, x2, y2)` dans le carré de la progression, celui de `bezier` — pour qu'il ne dépende plus
    de ses voisines : une forme nommée garde ses poignées, la courbe LISSE (PCHIP) devient sa Bézier
    exacte (l'Hermite de pentes m0, m1 a pour poignées (1/3, m0/3), (2/3, 1 − m1/3), rapportées à
    l'écart des deux valeurs). Rend `'linear'` pour un passage plat (deux nombres égaux), None quand
    une seule paire de poignées ne le dit pas (une valeur composée sur une courbe lisse : chaque
    membre a ses pentes)."""
    here, after = keys[i], keys[i + 1]
    shape = here['shape']
    if shape == 'bezier':
        return tuple(here['handles'])
    if shape in EASING_HANDLES:
        return EASING_HANDLES[shape]
    if shape == 'linear':
        return 'linear'
    if shape != 'smooth' or not (_is_number(here['value']) and _is_number(after['value'])):
        return None
    a, b = float(here['value']), float(after['value'])
    if a == b:
        return 'linear'
    span = after['time'] - here['time']
    m0, m1 = _tangent(keys, i, None) * span, _tangent(keys, i + 1, None) * span
    return (1 / 3, m0 / 3 / (b - a), 2 / 3, 1 - m1 / 3 / (b - a))


def _split_bezier(handles, u: float):
    """La Bézier `handles` coupée au temps relatif `u` (de Casteljau, au paramètre que retrouve
    `_bezier_progress`) : `(poignées de gauche, poignées de droite, progression à la coupe)`, chaque
    moitié rapportée à son carré ; None si une moitié n'a pas d'écart de valeur à rapporter."""
    x1, y1, x2, y2 = handles

    def coord(s, a, b):
        r = 1 - s
        return 3 * a * s * r * r + 3 * b * s * s * r + s * s * s
    low, high = 0.0, 1.0
    for _ in range(_BEZIER_STEPS):
        middle = (low + high) / 2
        if coord(middle, x1, x2) < u:
            low = middle
        else:
            high = middle
    t = (low + high) / 2

    def lerp(p, q):
        return (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
    p0, p1, p2, p3 = (0.0, 0.0), (x1, y1), (x2, y2), (1.0, 1.0)
    p01, p12, p23 = lerp(p0, p1), lerp(p1, p2), lerp(p2, p3)
    p012, p123 = lerp(p01, p12), lerp(p12, p23)
    cut = lerp(p012, p123)
    cx, cy = cut
    if cx < SAME_TIME_S or 1 - cx < SAME_TIME_S or abs(cy) < 1e-9 or abs(1 - cy) < 1e-9:
        return None

    def clamp(x):                                  # le temps ne recule pas : [0, 1], à l'arrondi près
        return min(1.0, max(0.0, x))
    left = (clamp(p01[0] / cx), p01[1] / cy, clamp(p012[0] / cx), p012[1] / cy)
    right = (clamp((p123[0] - cx) / (1 - cx)), (p123[1] - cy) / (1 - cy),
             clamp((p23[0] - cx) / (1 - cx)), (p23[1] - cy) / (1 - cy))
    return left, right, cy


def _shaped(key: dict, handles) -> dict:
    """`key` dont le passage vers la suivante devient `handles` (`'linear'` ou des poignées)."""
    out = {k: v for k, v in key.items() if k != 'handles'}
    if handles == 'linear':
        out['shape'] = 'linear'
    else:
        out['shape'], out['handles'] = 'bezier', [float(h) for h in handles]
    return out


def _kept_outside(old: list, start: float, end: float):
    """Les images clés d'avant et d'après la plage `[start, end]`, et la forme de la fermeture, telles
    que la courbe HORS de la plage reste exactement celle d'avant (relevé du 2026-12-07 : recopier la
    forme d'un passage coupé la déformait de part et d'autre, sauf tenu et linéaire). Le passage coupé
    par `start` devient sa moitié gauche, celui coupé par `end` sa moitié droite (`_split_bezier`) ;
    une courbe LISSE voisine, dont la pente se lit sur ses voisines qui changent, est dite en Bézier
    exacte (`_as_bezier`). Rend `(avant, après, forme de la fermeture)` — la forme : `'linear'`, des
    poignées, ou None (garder celle qui courait : tenu, ou une coupe que des poignées ne disent pas)."""
    times = [k['time'] for k in old]
    before = [dict(k) for k in old if k['time'] < start - SAME_TIME_S]
    after = [dict(k) for k in old if k['time'] > end + SAME_TIME_S]
    nb = len(before)
    if nb and nb < len(old) and before[-1]['shape'] not in ('hold', 'linear'):
        whole = _as_bezier(old, nb - 1)
        if whole is not None and whole != 'linear':
            u = (start - times[nb - 1]) / (times[nb] - times[nb - 1])
            split = _split_bezier(whole, u)
            if split:
                before[-1] = _shaped(before[-1], split[0])
        if nb >= 2 and before[-2]['shape'] == 'smooth':
            near = _as_bezier(old, nb - 2)
            if near is not None:
                before[-2] = _shaped(before[-2], near)
    closing = None
    first_after = len(old) - len(after)
    if after and first_after > 0 and old[first_after - 1]['shape'] not in ('hold', 'linear'):
        running = first_after - 1
        whole = _as_bezier(old, running)
        if whole == 'linear':
            closing = 'linear'
        elif whole is not None:
            u = (end - times[running]) / (times[first_after] - times[running])
            split = _split_bezier(whole, u)
            if split:
                closing = split[1]
        if len(after) >= 2 and after[0]['shape'] == 'smooth':
            near = _as_bezier(old, first_after)
            if near is not None:
                after[0] = _shaped(after[0], near)
    return before, after, closing


def write_pass(keys: Iterable[dict], start, end, samples, mode: str, base=None,
             snap=None) -> List[dict]:
    """La piste `keys` après une PASSE ENREGISTRÉE pendant la lecture (`ROUTE §10.7.15`, marche 3) —
    dans le mode `mode` (`WRITE_PASS_MODES`), de `start` à `end` (secondes du média source), les
    valeurs lues `samples` (`[[temps, valeur], …]`, ou `{time, value}`). C'est ainsi que les stations
    audio écrivent l'automation : ce que la piste disait DANS la plage est remplacé, le reste gardé.
      • Au début, la valeur que la piste avait à cet instant ; une valeur lue à cet instant même
        (la commande touchée écrit tout de suite) part `JUMP_S` plus tard si elle en diffère — un
        saut, comme dans les stations : la courbe d'avant n'est pas tirée vers elle.
      • Puis une image clé par valeur lue, en ligne droite d'un nombre au suivant ; un PALIER (des
        valeurs égales qui se suivent) ne garde que ses deux bouts ; deux valeurs lues au même
        instant : la dernière vaut. La dernière valeur lue est TENUE jusqu'à la fin de la passe.
      • À la fin, le RETOUR (`RETURN_S`) : la courbe rejoint ce que la piste disait à cet instant, et
        garde ensuite la forme qui courait (une tenue reste une tenue jusqu'à l'image clé suivante)
        — avant et après la passe, la courbe est celle d'avant (`_kept_outside` : un passage coupé
        par la plage est redit en Bézier exacte, à la grille du réglage près pour la valeur
        calculée à la coupe ; ⚠ une valeur composée sur une courbe LISSE, ou une coupe là où la
        progression vaut exactement 0 ou 1, garde sa forme : la courbe voisine en est approchée).
      • Chaque image clé écrite porte l'origine `mode` (la trace de l'expérience).
    `base` : la valeur de la card (avant la première image clé) ; `snap` : la grille du réglage,
    appliquée aux valeurs CALCULÉES des bornes (une valeur lue, elle, passe la porte des réglages
    — `services/setting_tracks.set_track`). Une valeur lue hors de la plage est ignorée. Lève
    `ValueError` en le disant : mode inconnu, plage illisible ou vide, valeur lue illisible."""
    if mode not in WRITE_PASS_MODES:
        raise ValueError(f"mode d'enregistrement « {mode} » inconnu ({', '.join(WRITE_PASS_MODES)})")
    try:
        start, end = float(start), float(end)
    except (TypeError, ValueError):
        raise ValueError(f"plage de la passe illisible ({start!r} → {end!r})")
    if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end - start < SAME_TIME_S:
        raise ValueError(f"une passe va d'un instant à un instant plus tardif ({start:g} → {end:g} s)")
    samples = list(samples or ())
    if len(samples) > MAX_SAMPLES:
        raise ValueError(f"{len(samples)} valeurs lues pour une passe : {MAX_SAMPLES} au plus")
    read = []
    for rank, sample in enumerate(samples):
        if isinstance(sample, dict):
            time, value = sample.get('time'), sample.get('value')
        elif isinstance(sample, (list, tuple)) and len(sample) == 2:
            time, value = sample
        else:
            raise ValueError(f"valeur lue n°{rank + 1} : [temps, valeur] attendu")
        try:
            time = float(time)
        except (TypeError, ValueError):
            raise ValueError(f"valeur lue n°{rank + 1} : temps illisible ({time!r})")
        if value is None:
            raise ValueError(f"valeur lue n°{rank + 1} (à {time:g} s) : sans valeur")
        if math.isfinite(time) and start - SAME_TIME_S <= time < end - SAME_TIME_S:
            read.append((max(time, start), value))
    read.sort(key=lambda pair: pair[0])
    distinct = []
    for time, value in read:
        if distinct and time - distinct[-1][0] < SAME_TIME_S:
            distinct[-1] = (distinct[-1][0], value)
        else:
            distinct.append((time, value))
    old = normalize_keys(keys)

    def was(time):
        value = value_at(old, time, base)
        return snap(value) if snap is not None else value

    before, after, cut = _kept_outside(old, start, end)
    running = next((k for k in reversed(old) if k['time'] <= end + SAME_TIME_S), None)
    points = list(distinct)
    anchor = was(start)
    if (points and points[0][0] <= start + SAME_TIME_S and anchor is not None and points[0][1] != anchor
            and end - start > 2 * JUMP_S):
        jumped = (start + JUMP_S, points[0][1])
        points = [jumped] + points[1:] if len(points) < 2 or points[1][0] > jumped[0] + SAME_TIME_S             else points[1:]
    if (not points or points[0][0] > start + SAME_TIME_S) and anchor is not None:
        points.insert(0, (start, anchor))          # sans valeur (card vide, piste vide) : pas d'ancre
    if not points:
        return old
    held_until = end - RETURN_S
    if held_until > points[-1][0] + SAME_TIME_S:
        points.append((held_until, points[-1][1]))        # la dernière valeur lue, tenue
    points = [pair for i, pair in enumerate(points)       # un palier : ses deux bouts
              if not (0 < i < len(points) - 1 and points[i - 1][1] == pair[1] == points[i + 1][1])]
    values = [value for _time, value in points] + [was(end)]
    if values[-1] is None:                         # rien à retrouver : la dernière valeur lue reste
        values[-1] = values[-2]
    written = [{'time': time, 'value': value, 'origin': mode,
               'shape': _pass_shape(value, values[i + 1])}
               for i, (time, value) in enumerate(points)]
    closing = {'time': end, 'value': values[-1], 'origin': mode,
               'shape': running['shape'] if running else DEFAULT_SHAPE}
    if cut is not None:
        closing = _shaped(closing, cut)
    elif running and running['shape'] == 'bezier':
        closing['handles'] = list(running['handles'])
    return normalize_keys(before + written + [closing] + after)


def _shifted(value, by):
    """`value` décalée de `by` : un nombre, ou les membres numériques d'une valeur composée (une
    plage) ; None pour ce qui ne se décale pas (un choix, un interrupteur, un texte)."""
    if _is_number(value):
        return value + by
    if isinstance(value, dict) and any(_is_number(member) for member in value.values()):
        return {name: member + by if _is_number(member) else member for name, member in value.items()}
    return None


def offset(keys: Iterable[dict], start, end, by, base=None, snap=None) -> List[dict]:
    """La piste `keys` DÉCALÉE de `by` entre `start` et `end` (secondes du média source) — le « trim »
    des stations audio (2026-12-07, Fabien : « la sélection d'une zone temporelle […] donnerait un
    ajustement de la courbe sur la sélection ; sélectionner tout, un offset général »). Un geste
    RELATIF : rejoué sur une nouvelle passe automatique, il décale ce qu'elle a produit.
      • `start` et `end` None : TOUTE la piste, sa valeur d'avant la première image clé comprise
        (une image clé tenue à 0 s la porte : la valeur de la card, elle, ne change pas) ;
      • sinon, dans la plage la courbe monte de `by` et HORS d'elle reste exactement celle d'avant
        (`_kept_outside`) : aux bornes, la courbe d'avant arrive jusqu'à la borne et la courbe
        décalée part `JUMP_S` plus tard — un saut, comme une passe écrite. `start` None = depuis le
        début, `end` None = jusqu'au bout. ⚠ Le passage coupé à l'intérieur de la plage garde la
        forme de celui qui courait (exacte pour une tenue ou une ligne droite, approchée sinon).
    Les images clés décalées deviennent des images clés de la main (`ADDED`). `base` : la valeur de
    la card ; `snap` : la grille du réglage, appliquée aux valeurs CALCULÉES des bornes (une valeur
    décalée passe la porte des réglages — `services/setting_tracks`). Lève `ValueError` en le disant :
    décalage illisible, plage illisible ou trop courte, valeur qui ne se décale pas, rien à décaler."""
    if not _is_number(by):
        raise ValueError(f"décalage illisible ({by!r}) : un nombre est attendu")
    old = normalize_keys(keys)

    def moved(value, where):
        out = _shifted(value, by)
        if out is None:
            raise ValueError(f"la valeur {where} ne se décale pas ({value!r}) : seul un nombre, ou "
                             f"les bornes d'une plage, se décalent")
        return out

    if start is None and end is None:
        out = [dict(k, value=moved(k['value'], f"à {k['time']:g} s"), origin=ADDED) for k in old]
        if base is not None and (not old or old[0]['time'] > SAME_TIME_S):
            out.insert(0, {'time': 0.0, 'value': moved(base, 'de la card'), 'shape': 'hold',
                           'origin': ADDED})
        if not out:
            raise ValueError("rien à décaler : la piste n'a ni image clé ni valeur de la card")
        return normalize_keys(out)
    try:
        lo = 0.0 if start is None else float(start)
        hi = math.inf if end is None else float(end)
    except (TypeError, ValueError):
        raise ValueError(f"plage du décalage illisible ({start!r} → {end!r})")
    if math.isnan(lo) or math.isnan(hi) or lo < 0 or hi - lo < 3 * JUMP_S:
        raise ValueError(f"un décalage va d'un instant à un instant plus tardif ({lo:g} → {hi:g} s)")

    def was(time):
        value = value_at(old, time, base)
        return snap(value) if snap is not None and value is not None else value

    def running_at(time):
        return next((k for k in reversed(old) if k['time'] <= time + SAME_TIME_S), None)

    before, after, cut = _kept_outside(old, lo, hi) if math.isfinite(hi) else \
        (_kept_outside(old, lo, max([k['time'] for k in old] + [lo]) + 1)[0], [], None)
    from_here = lo + (JUMP_S if lo > SAME_TIME_S else 0.0)
    inside = [dict(k, value=moved(k['value'], f"à {k['time']:g} s"), origin=ADDED) for k in old
              if from_here + SAME_TIME_S < k['time'] < (hi - JUMP_S - SAME_TIME_S if math.isfinite(hi)
                                                         else math.inf)]
    opening = was(lo)
    if opening is None:
        raise ValueError("rien à décaler au début de la plage : ni image clé ni valeur de la card")
    running = running_at(lo)
    # Le passage de la courbe décalée vers la suivante : celui qui courait à la borne (avant la
    # première image clé, la valeur de la card est TENUE).
    shape = (running['shape'] if running and running['shape'] != 'bezier' else
             'linear' if running else 'hold')
    out = []
    if lo > SAME_TIME_S:
        out.append({'time': lo, 'value': opening, 'shape': 'linear', 'origin': ADDED})
    # La courbe décalée part de ce que valait la courbe À CET INSTANT (`JUMP_S` après la borne) :
    # une ligne droite décalée reste exactement parallèle à l'ancienne.
    out.append({'time': from_here, 'value': moved(was(from_here), f"à {lo:g} s"), 'shape': shape,
                'origin': ADDED})
    out += inside
    if math.isfinite(hi):
        last = was(hi - JUMP_S)
        out.append({'time': hi - JUMP_S, 'value': moved(last, f"à {hi:g} s"), 'shape': 'linear',
                    'origin': ADDED})
        ending = running_at(hi)
        closing = {'time': hi, 'value': was(hi), 'origin': ADDED,
                   'shape': ending['shape'] if ending else DEFAULT_SHAPE}
        if cut is not None:
            closing = _shaped(closing, cut)
        elif ending and ending['shape'] == 'bezier':
            closing['handles'] = list(ending['handles'])
        out.append(closing)
    return normalize_keys(before + out + after)


# ── COPIER / COLLER une automation (2026-12-13, décisions de Fabien du jour : copier et coller par
#    piste, un geste global par brique, « proportion des plages », au même instant par défaut) ─────

def _form(keys: list, i: int):
    """Le passage de l'image clé `i` à la suivante, dit sans ses voisines : `'hold'`, `'linear'`,
    des poignées de Bézier (`_as_bezier`), ou None quand une seule paire de poignées ne le dit pas
    (une valeur composée sur une courbe lisse : il garde sa forme, approché par ses voisines)."""
    return 'hold' if keys[i]['shape'] == 'hold' else _as_bezier(keys, i)


def _part(form, u0: float, u1: float):
    """La portion `[u0, u1]` (temps relatifs, 0–1) du passage `form` (`_form`), rapportée à son
    carré — une tenue reste tenue, une ligne droite droite, une Bézier se coupe (`_split_bezier`) ;
    une coupe que des poignées ne disent pas (un dépassement qui revient à sa valeur de départ) garde
    la courbe entière, approchée."""
    if form in (None, 'hold', 'linear'):
        return form
    handles = tuple(form)
    if u0 > SAME_TIME_S:
        split = _split_bezier(handles, u0)
        if split is None:
            return handles
        handles, u1 = split[1], (u1 - u0) / (1 - u0)
    if u1 < 1 - SAME_TIME_S:
        split = _split_bezier(handles, u1)
        if split is None:
            return handles
        handles = split[0]
    return handles


def _formed(key: dict, form) -> dict:
    """`key` dont le passage vers la suivante devient `form` (`_form`, `_part`) ; None garde sa forme."""
    if form is None:
        return dict(key)
    if form == 'hold':
        return {**{k: v for k, v in key.items() if k != 'handles'}, 'shape': 'hold'}
    return _shaped(key, form)


def excerpt(keys: Iterable[dict], start=None, end=None, base=None) -> dict:
    """Ce qu'on COPIE d'une piste : `{'keys': images clés rapportées au début copié (0 s), 'span':
    la durée copiée, ou None pour toute la piste}`. Chaque passage y est dit SANS ses voisines
    (`_form` : une courbe lisse devient sa Bézier exacte) — collée ailleurs, la courbe ne dépend pas
    de ce qui l'entoure.
      • `start` et `end` None : TOUTE la piste, à ses instants, la valeur de la card tenue de 0 s à
        la première image clé (une piste sans image clé copie cette seule valeur) ;
      • sinon la courbe EXACTE de `start` à `end` : une image clé à chaque borne (la valeur que la
        courbe y a), les passages coupés par une borne redits par leur portion (`_part`).
    Lève `ValueError` en le disant : plage illisible ou trop courte, rien à copier."""
    old = normalize_keys(keys)
    if start is None and end is None:
        if not old:
            if base is None:
                raise ValueError("rien à copier : la piste n'a ni image clé ni valeur de la card")
            return {'keys': [{'time': 0.0, 'value': base, 'shape': 'hold', 'origin': ADDED}], 'span': None}
        out = [_formed(k, _form(old, i)) if i < len(old) - 1 else dict(k) for i, k in enumerate(old)]
        # Avant la première image clé, la valeur de la card : la copie la porte, tenue depuis 0 s,
        # comme le décalage (`offset`) — collée ailleurs, elle ne glisse pas vers la première.
        if base is not None and old[0]['time'] > SAME_TIME_S:
            out.insert(0, {'time': 0.0, 'value': base, 'shape': 'hold', 'origin': ADDED})
        return {'keys': normalize_keys(out), 'span': None}
    try:
        lo = 0.0 if start is None else float(start)
        hi = float(end) if end is not None else (old[-1]['time'] if old else math.nan)
    except (TypeError, ValueError):
        raise ValueError(f"plage copiée illisible ({start!r} → {end!r})")
    if not (math.isfinite(lo) and math.isfinite(hi)) or lo < 0 or hi - lo < 3 * JUMP_S:
        raise ValueError(f"une copie va d'un instant à un instant plus tardif ({lo:g} → {hi:g} s)")
    opening, closing = value_at(old, lo, base), value_at(old, hi, base)
    if opening is None:
        raise ValueError("rien à copier : la piste n'a ni image clé ni valeur de la card")
    times = [k['time'] for k in old]

    def portion(i, a, b):
        """Le passage `i` (de l'image clé `i` à la suivante) entre les instants `a` et `b`."""
        span = times[i + 1] - times[i]
        return _part(_form(old, i), (a - times[i]) / span, (b - times[i]) / span)

    inside = [i for i, t in enumerate(times) if lo + SAME_TIME_S < t < hi - SAME_TIME_S]
    running = bisect.bisect_right(times, lo + SAME_TIME_S) - 1      # le passage qui court à `lo`
    first = {'time': 0.0, 'value': opening, 'origin': ADDED, 'shape': 'hold'}
    if 0 <= running < len(old) - 1:
        reach = min(times[running + 1], hi)
        # La forme du passage qui court, redite par sa portion — ou gardée quand des poignées ne la
        # disent pas (une valeur composée sur une courbe lisse, `_form`).
        first = _formed(dict(first, shape=old[running]['shape']),
                        portion(running, max(lo, times[running]), reach))
    out = [first]
    for i in inside:
        reach = min(times[i + 1], hi) if i < len(old) - 1 else None
        key = dict(old[i], time=old[i]['time'] - lo)
        out.append(_formed(key, portion(i, times[i], reach)) if reach is not None else
                   {**{k: v for k, v in key.items() if k != 'handles'}, 'shape': 'hold'})
    out.append({'time': hi - lo, 'value': closing, 'shape': 'hold', 'origin': ADDED})
    return {'keys': normalize_keys(out), 'span': hi - lo}


def _position(number, low, high, log) -> float:
    """La place de `number` entre `low` et `high`, de 0 à 1, dans l'échelle du réglage — en log
    (`Param.scale`), le rapport : ×1 est au milieu de 1/100–100. Un nombre ≤ 0 sur une échelle log
    est à sa borne basse."""
    if log:
        if not number > 0:
            return 0.0
        number, low, high = math.log(number), math.log(low), math.log(high)
    return (number - low) / (high - low)


def _at(position: float, low, high, log):
    """Le nombre à la place `position` (0–1) entre `low` et `high`, dans l'échelle du réglage."""
    if log:
        return math.exp(math.log(low) + position * (math.log(high) - math.log(low)))
    return low + position * (high - low)


def rescaled(value, source, target):
    """`value` ramenée PROPORTIONNELLEMENT de la plage `source` (`(min, max)` du réglage copié, ou
    `(min, max, log)`) à la plage `target` (celle du réglage où l'on colle) — décision de Fabien du
    2026-12-13 : « proportion des plages » ; et depuis le 2026-12-14, chacune dans SON échelle : une
    valeur garde sa PLACE entre les bornes, comptée en log pour un réglage logarithmique (×1 de la
    vitesse, au milieu de 1/100–100, tombe au milieu d'un réglage linéaire). Un nombre, ou les
    membres numériques d'une valeur composée ; le reste tel quel (un choix ne se proportionne pas :
    la porte du réglage cible le juge). Sans l'une des deux plages, ou pour deux plages égales,
    `value` telle quelle."""
    if not source or not target or tuple(source) == tuple(target):
        return value
    (a, b, source_log), (c, d, target_log) = (tuple(source) + (False,))[:3], (tuple(target) + (False,))[:3]

    def one(number):
        return _at(_position(number, a, b, source_log), c, d, target_log)
    if _is_number(value):
        return one(value)
    if isinstance(value, dict):
        return {name: one(member) if _is_number(member) else member for name, member in value.items()}
    return value


def paste(keys: Iterable[dict], clip: Iterable[dict], at=0.0, span=None, base=None,
          snap=None) -> List[dict]:
    """La piste `keys` après un COLLAGE des images clés `clip` (rapportées à 0 s, `excerpt`), posées
    à partir de `at` (secondes du média source) — le collage des stations audio, qui REMPLACE :
      • `span` (la durée copiée) : la courbe est remplacée de `at` à `at + span` et reste exactement
        celle d'avant hors de là (`_kept_outside`) — aux bornes, la courbe d'avant arrive jusqu'à la
        borne et la collée part `JUMP_S` plus tard, puis la courbe d'avant reprend `JUMP_S` après la
        fin, comme une passe écrite ;
      • `span` None (toute une piste copiée) : tout ce qui suit `at` est remplacé.
    Les images clés collées deviennent des images clés de la main (`ADDED`) : une nouvelle passe
    automatique ne les réécrit pas. `base` : la valeur de la card ; `snap` : la grille du réglage,
    appliquée aux valeurs CALCULÉES des bornes. Une piste de COURBE ne se fusionne pas : deux courbes
    mêlées image clé par image clé ne disent rien (la fusion est celle des pistes d'événements —
    notes, segments —, à venir). Lève `ValueError` en le disant."""
    old = normalize_keys(keys)
    clip = normalize_keys(clip)
    if not clip:
        raise ValueError("rien à coller : la copie n'a aucune image clé")
    if len(clip) > MAX_SAMPLES:
        raise ValueError(f"{len(clip)} images clés dans la copie : {MAX_SAMPLES} au plus")
    try:
        at = float(at or 0.0)
        span = None if span is None else float(span)
    except (TypeError, ValueError):
        raise ValueError(f"instant du collage illisible ({at!r}, durée {span!r})")
    if not math.isfinite(at) or at < 0 or (span is not None and (not math.isfinite(span) or span <= 0)):
        raise ValueError(f"un collage se pose à un instant positif, sur une durée positive ({at:g} s)")

    def was(time):
        value = value_at(old, time, base)
        return snap(value) if snap is not None and value is not None else value

    if span is not None:
        # Une copie a une image clé à chaque bout (`excerpt`) ; une autre (l'assistant) tient sa
        # première valeur depuis 0 s et sa valeur à `span` jusqu'au bout, ce qui dépasse est laissé.
        tail = value_at(clip, span)
        dropped = any(k['time'] > span + SAME_TIME_S for k in clip)
        clip = [k for k in clip if k['time'] <= span + SAME_TIME_S]
        if not clip:
            raise ValueError(f"rien à coller : la copie commence après sa durée ({span:g} s)")
        if clip[0]['time'] > SAME_TIME_S:
            clip.insert(0, {'time': 0.0, 'value': clip[0]['value'], 'shape': 'hold', 'origin': ADDED})
        if clip[-1]['time'] < span - SAME_TIME_S:
            if not dropped:
                clip[-1] = _formed(clip[-1], 'hold')
            clip.append({'time': span, 'value': tail, 'shape': 'hold', 'origin': ADDED})
    opening = was(at)
    jump = at > SAME_TIME_S and opening is not None and opening != clip[0]['value']
    shift = at + (JUMP_S if jump else 0.0)
    placed = [dict(k, time=k['time'] + shift, origin=ADDED) for k in clip]
    if span is None:
        far = max([k['time'] for k in old] + [at]) + 1
        before, after, closing = _kept_outside(old, at, far)[0], [], None
    else:
        end = shift + span + JUMP_S
        before, after, cut = _kept_outside(old, at, end)
        running = next((k for k in reversed(old) if k['time'] <= end + SAME_TIME_S), None)
        closing = {'time': end, 'value': was(end), 'origin': ADDED,
                   'shape': running['shape'] if running else DEFAULT_SHAPE}
        if closing['value'] is None:
            closing = None
        elif cut is not None:
            closing = _shaped(closing, cut)
        elif running and running['shape'] == 'bezier':
            closing['handles'] = list(running['handles'])
        if closing is not None:
            placed[-1] = {**{k: v for k, v in placed[-1].items() if k != 'handles'},
                          'shape': _pass_shape(placed[-1]['value'], closing['value'])}
    out = before + ([{'time': at, 'value': opening, 'shape': 'linear', 'origin': ADDED}] if jump else [])
    return normalize_keys(out + placed + ([closing] if closing else []) + after)


def slices(keys: list, start: float, end: float, base=None,
           step: float = SLICE_STEP_S) -> List[list]:
    """La piste en TRANCHES `[[début, fin, valeur], …]` qui couvrent `[start, end)` — pour un
    process qui honore le réglage par plages (`HONOURS` : 'slices'), comme la coupe les lui passe :
    une tranche par passage TENU, un passage progressif découpé au pas `step` (valeur au milieu de
    chaque tranche). Deux tranches voisines de même valeur n'en font qu'une."""
    if end <= start:
        return []
    cuts = [start] + [k['time'] for k in keys or () if start < k['time'] < end] + [end]
    out = []
    for a, b in zip(cuts, cuts[1:]):
        steady = (not keys or a < keys[0]['time'] or a >= keys[-1]['time'])
        if not steady:
            i = bisect.bisect_right([k['time'] for k in keys], a) - 1
            steady = (keys[i]['shape'] == 'hold'
                      or keys[i]['value'] == keys[i + 1]['value'])
        parts = 1 if steady else max(1, math.ceil((b - a) / max(step, 1e-3) - 1e-9))
        width = (b - a) / parts
        for n in range(parts):
            low, high = a + n * width, (b if n == parts - 1 else a + (n + 1) * width)
            value = value_at(keys, (low + high) / 2 if not steady else low, base)
            if out and out[-1][2] == value and abs(out[-1][1] - low) < SAME_TIME_S:
                out[-1][1] = high
            else:
                out.append([low, high, value])
    return out
