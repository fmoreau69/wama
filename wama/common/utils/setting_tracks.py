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

LES MODES D'ENREGISTREMENT (`RECORDING_MODES`) : Touch, Latch, Write — les modes d'AUTOMATION des
stations audio (Pro Tools), dont la brique d'écriture pendant la lecture (`brick-playback-writing.js`)
et l'éditeur du transcriber (`transcriber.workers.WRITE_MODES`) empruntent les noms. Déclarés ICI,
lus par eux.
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
RECORDING_MODES = ('touch', 'latch', 'write')
#: L'origine d'une image clé PRODUITE par une fonction — la seule que `with_auto` réécrit.
AUTO = 'auto'
#: D'où vient une image clé : posée à la main (l'origine d'une marque ajoutée par un geste,
#: `marks.ADDED`), produite par une fonction (`AUTO`), ENREGISTRÉE pendant la lecture dans l'un des
#: modes d'enregistrement, ou venue d'un contrôleur (MIDI, tablette).
ORIGINS = (ADDED, AUTO) + RECORDING_MODES + ('controller',)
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
    place — la main surcharge l'automatique."""
    kept = [k for k in normalize_keys(keys) if k['origin'] != AUTO]
    taken = [k['time'] for k in kept]
    fresh = [dict(k, origin=AUTO) for k in produced or ()]
    fresh = [k for k in normalize_keys(fresh)
             if not any(abs(k['time'] - t) < SAME_TIME_S for t in taken)]
    return normalize_keys(kept + fresh)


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
