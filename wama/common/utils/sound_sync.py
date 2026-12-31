"""
SYNCHRONISER DEUX SONS : retrouver où un enregistrement tombe dans un autre du même moment — une caméra et son
son témoin, un enregistreur posé à côté. Décidé par Fabien le 2026-12-01 (« Ok pour la brique commune de
synchronisation […] comparaison par corrélation des courbes audio »), `ROUTE §10.7.6`, `WAMA_QUALITE` D-h.

LA MESURE, EN DEUX TEMPS
  1. GROSSIER : des morceaux du son le plus court, répartis sur sa durée, sont cherchés dans tout l'autre par
     la courbe de leurs ATTAQUES (la montée d'énergie, bande par bande : ni le volume, ni le timbre d'un micro
     ne la changent ; un clap y est un pic). Chaque morceau dit SON écart : ceux qui s'accordent font foi, un
     morceau que l'autre son ne porte pas (il s'était arrêté) se retrouve seul et ne compte pas.
  2. FIN : dans chaque morceau retenu, de courtes fenêtres sont recalées sur la FORME D'ONDE (corrélation à
     phase seule), bien en dessous de la milliseconde. Courtes, parce que deux horloges qui dérivent étalent
     le pic d'une fenêtre longue ; un son trop bruité n'en rend aucune, et la mesure le dit (`fine`).
La DÉRIVE de deux horloges (deux appareils ne comptent pas la même seconde) se lit de la pente des écarts.

CE QUE LA BRIQUE NE FAIT PAS : rien n'est appliqué, aucun instant n'est modifié (la règle des données, D10).
Elle rend une CORRESPONDANCE, dans la forme de celle des impulsions (`wama_data/core/pulses.align_pulses` :
`time` sur la référence, `other_time` sur l'autre, `offset`, `ratio`), que les lecteurs de cette forme lisent
donc telle quelle (`map_time`, `retime`, `speed_keys`). Et elle dit quand elle ne SAIT pas : deux sons sans
moment commun, ou un son qui se répète à l'identique, ne rendent pas d'écart, avec la raison.
"""
from __future__ import annotations

from statistics import median
from typing import List, Optional, Sequence, Tuple

#: Ce que la mesure écoute : la parole et l'essentiel d'une musique, huit mille mesures par seconde.
RATE = 8000
#: La courbe des attaques : une valeur tous les 80 échantillons, soit 10 ms.
HOP = 80
_WINDOW = 256
#: Les bandes (Hz) où l'énergie se suit séparément.
_BANDS = ((100, 300), (300, 600), (600, 1200), (1200, 2000), (2000, 3000), (3000, 3900))
#: Un morceau, et leur nombre au plus.
PIECE_S = 20.0
MOST_PIECES = 12
#: En dessous, un son n'a pas de quoi se reconnaître.
SHORTEST_S = 1.0
#: Un morceau est reconnu si son meilleur écart dépasse d'autant le meilleur des AUTRES écarts.
CLEAR_LEAD = 1.2
#: … et s'il ressemble au moins à ce point (1 : la même courbe).
LEAST_LIKENESS = 0.15
#: Seul à parler, un morceau doit être plus net : rien ne le confirme.
ALONE_LEAD = 1.6
#: La dérive possible entre deux appareils (parties par million) ; au-delà, ce n'est pas une horloge.
MOST_DRIFT_PPM = 500.0
#: Les fenêtres du calage fin : leur durée (s), et combien par morceau.
_FINE_S = 2.5
_FINE_WINDOWS = 5
#: Deux fenêtres fines s'accordent à ce près (s).
_FINE_AGREEMENT_S = 0.002
#: Un morceau qui ressemble autant à deux endroits à la fois : le son se répète.
_REPEATED_LIKENESS = 0.35
#: L'accord de deux morceaux, au pas de la courbe, dérive mise à part (s).
_AGREEMENT_S = 0.04
#: Un média long se lit par tranches : la mémoire ne suit pas sa durée.
_READ_S = 600.0

#: Pourquoi aucun écart n'est rendu, dans les mots de l'utilisateur.
TOO_SHORT = "un des deux sons est trop court ou muet"
NO_COMMON = "les deux sons n'ont pas de moment commun reconnaissable"
REPEATS = "le son se répète à l'identique : plusieurs écarts conviennent aussi bien"


def attacks(samples, rate: int = RATE):
    """La courbe des attaques d'un son mono : `(bandes, pas de 10 ms)`, la montée d'énergie de chaque bande."""
    import numpy as np
    wave = np.asarray(samples, dtype=np.float32)
    steps = (len(wave) - _WINDOW) // HOP + 1
    if steps < 2:
        return np.zeros((len(_BANDS), 0), dtype=np.float32)
    freqs = np.fft.rfftfreq(_WINDOW, 1.0 / rate)
    picks = [np.flatnonzero((freqs >= low) & (freqs < high)) for low, high in _BANDS]
    taper = np.hanning(_WINDOW).astype(np.float32)
    energy = np.empty((len(_BANDS), steps), dtype=np.float32)
    frames = np.lib.stride_tricks.sliding_window_view(wave, _WINDOW)[::HOP]
    for start in range(0, steps, 20000):
        power = np.abs(np.fft.rfft(frames[start:start + 20000] * taper, axis=1)) ** 2
        for band, pick in enumerate(picks):
            energy[band, start:start + len(power)] = power[:, pick].sum(axis=1)
    # Le plancher suit le son lui-même : un silence numérique ne fait pas d'une poussière une attaque.
    floor = energy.mean(axis=1, keepdims=True) * 1e-4 + 1e-12
    level = np.log(energy + floor)
    rise = np.maximum(0.0, np.diff(level, axis=1, prepend=level[:, :1]))
    return rise.astype(np.float32)


def _located(piece, whole) -> Tuple[Optional[int], float, float]:
    """Où `piece` tombe dans `whole` (deux courbes d'attaques) : `(pas, ressemblance, avance sur le deuxième)`."""
    import numpy as np
    size, room = piece.shape[1], whole.shape[1]
    if size < 2 or room < size:
        return None, 0.0, 0.0
    length = 1 << int(np.ceil(np.log2(room + size)))
    centred = piece - piece.mean(axis=1, keepdims=True)
    places = room - size + 1
    likeness = np.zeros(places)
    spread = np.zeros(places)
    for own, other in zip(centred, whole):
        crossed = np.fft.irfft(np.fft.rfft(other, length) * np.conj(np.fft.rfft(own, length)), length)
        likeness += crossed[:places]
        total = np.concatenate([[0.0], np.cumsum(other, dtype=np.float64)])
        squares = np.concatenate([[0.0], np.cumsum(other.astype(np.float64) ** 2)])
        inside = total[size:] - total[:-size]
        spread += np.maximum(0.0, squares[size:] - squares[:-size] - inside ** 2 / size)
    own_energy = float((centred ** 2).sum())
    if own_energy <= 0 or not spread.max() > 0:
        return None, 0.0, 0.0
    # Un endroit presque muet ne ressemble à rien : sans plancher, sa division par presque rien gagnerait.
    likeness = likeness / np.sqrt(own_energy * np.maximum(spread, spread.max() * 1e-3))
    best = int(np.argmax(likeness))
    near = 30                                   # 0,3 s : le même pic, élargi par l'écho d'une pièce
    rivals = np.concatenate([likeness[:max(0, best - near)], likeness[best + near + 1:]])
    second = max(float(rivals.max()), 1e-6) if len(rivals) else 1e-6
    # Sans place pour un deuxième écart, il n'y a pas d'avance à lire : la ressemblance seule parle.
    lead = float(likeness[best]) / second if len(rivals) else float('inf')
    return best, float(likeness[best]), lead


def _refined(piece, around) -> Optional[float]:
    """Le décalage (échantillons, fraction comprise) de `piece` dans `around`, par la forme d'onde : corrélation à
    PHASE seule, qu'un micro au timbre différent n'étale pas. None quand aucun pic ne sort du bruit."""
    import numpy as np
    places = len(around) - len(piece) + 1
    if places < 3:
        return None
    length = 1 << int(np.ceil(np.log2(len(around) + len(piece))))
    crossed = np.fft.rfft(around, length) * np.conj(np.fft.rfft(piece, length))
    freqs = np.fft.rfftfreq(length, 1.0 / RATE)
    size = np.abs(crossed)
    kept = (freqs >= 150) & (freqs <= 3600) & (size > size.max() * 1e-7)
    phase = np.where(kept, crossed / np.maximum(size, 1e-20), 0)
    found = np.fft.irfft(phase, length)[:places]
    best = int(np.argmax(found))
    if not found[best] > 6.0 * found.std():
        return None
    if 0 < best < places - 1:
        left, top, right = found[best - 1], found[best], found[best + 1]
        bend = left - 2 * top + right
        if bend < 0:
            return best + 0.5 * float((left - right) / bend)
    return float(best)


def _agreeing(found: Sequence[dict], within: float = _AGREEMENT_S) -> List[dict]:
    """Le plus grand groupe de mesures dont les écarts s'accordent, à la dérive possible de deux horloges près."""
    best: List[dict] = []
    for one in found:
        group = [other for other in found
                 if abs(other['offset'] - one['offset'])
                 <= within + abs(other['time'] - one['time']) * MOST_DRIFT_PPM * 1e-6]
        if (len(group), sum(o['likeness'] for o in group)) > (len(best), sum(o['likeness'] for o in best)):
            best = group
    return best


def _slope(points: Sequence[Tuple[float, float]]) -> float:
    """La pente médiane de toutes les paires de points (Theil-Sen) : un morceau faux ne la tire pas."""
    slopes = [(b[1] - a[1]) / (b[0] - a[0]) for k, a in enumerate(points) for b in points[k + 1:] if b[0] > a[0]]
    return median(slopes) if slopes else 0.0


class _Sound:
    """Un son qu'on lit par fenêtres, sur l'axe de SON média."""

    def __init__(self, read, seconds: float):
        self.read, self.seconds = read, float(seconds or 0.0)

    @classmethod
    def of_samples(cls, samples):
        import numpy as np
        wave = np.asarray(samples, dtype=np.float32)

        def read(start, length):
            low = int(round(start * RATE))
            return wave[max(0, low):max(0, low + int(round(length * RATE)))]
        return cls(read, len(wave) / RATE)

    @classmethod
    def of_file(cls, path):
        from .audio_decode import decode_window, probe_duration_seconds
        return cls(lambda start, length: decode_window(path, RATE, start, length, on_axis=True)[0],
                   probe_duration_seconds(path))

    def attacks(self):
        """La courbe des attaques du son entier, tranche par tranche — chacune déborde d'une fenêtre d'analyse sur la
        suivante, donc aucun pas ne manque à la jointure."""
        import numpy as np
        parts, start = [], 0.0
        while start < self.seconds:
            wave = self.read(start, _READ_S + _WINDOW / RATE)
            part = attacks(wave)[:, :int(_READ_S * RATE / HOP)]
            parts.append(part)
            start += _READ_S
        return np.concatenate(parts, axis=1) if parts else attacks([])


def _failed(reason: str) -> dict:
    return {'offset': None, 'drift_ppm': None, 'pairs': [], 'pieces': 0, 'agreeing': 0, 'fine': False,
            'spread_ms': None, 'reason': reason}


def _matched(reference: _Sound, other: _Sound) -> dict:
    # Les morceaux viennent du plus COURT : c'est lui qui a une chance de tomber en entier dans l'autre.
    swapped = reference.seconds < other.seconds
    short, long = (reference, other) if swapped else (other, reference)
    if short.seconds < SHORTEST_S:
        return _failed(TOO_SHORT)
    short_curve, long_curve = short.attacks(), long.attacks()
    if not short_curve.any() or not long_curve.any():
        return _failed(TOO_SHORT)
    step = HOP / RATE
    steps = short_curve.shape[1]
    # Deux sons presque aussi longs ne se recouvrent souvent qu'en partie : des morceaux d'un tiers au plus. Un
    # extrait bref se cherche aussi en entier — ses tiers seuls ne suffiraient pas à le reconnaître.
    size = min(int(PIECE_S / step), max(int(SHORTEST_S / step), steps // 3))
    size = min(size, steps)
    count = min(MOST_PIECES, max(1, 1 + 2 * (steps - size) // size))
    looked = [((steps - size) * k // max(1, count - 1), size) for k in range(count)]
    if size < int(PIECE_S / step) and size < steps:
        looked.insert(0, (0, steps))
    found, repeated = [], 0
    for begin, length in looked:
        place, likeness, lead = _located(short_curve[:, begin:begin + length], long_curve)
        if place is None or likeness < LEAST_LIKENESS:
            continue
        if lead < CLEAR_LEAD:
            repeated += int(likeness > _REPEATED_LIKENESS)
            continue
        found.append({'time': begin * step, 'offset': (place - begin) * step, 'likeness': likeness, 'lead': lead,
                      'length': length * step})
    group = _agreeing(found)
    if not group or (len(group) == 1 and (group[0]['lead'] < ALONE_LEAD or len(found) > 1)):
        return _failed(REPEATS if repeated > len(found) else NO_COMMON)

    # Le calage fin, à 60 ms autour du grossier ; l'instant d'une fenêtre est son MILIEU, là où son écart est vrai.
    margin, windows = 0.06, []
    for one in group:
        # Le morceau se lit UNE fois dans chaque son (un fichier coûte un décodage par lecture), puis se découpe.
        start = max(0.0, one['time'] + one['offset'] - margin)
        own, facing = short.read(one['time'], one['length']), long.read(start, one['length'] + 2 * margin)
        size = int(min(one['length'], _FINE_S) * RATE)
        for k in range(_FINE_WINDOWS):
            low = max(0, len(own) - size) * k // (_FINE_WINDOWS - 1)
            wave = own[low:low + size]
            around = facing[low:low + size + int(2 * margin * RATE)]
            shift = _refined(wave, around) if len(wave) > RATE // 2 else None
            if shift is not None:
                windows.append({'time': one['time'] + (low + len(wave) / 2) / RATE,
                                'offset': start + shift / RATE - one['time'], 'likeness': 1.0})
    kept = _agreeing(windows, _FINE_AGREEMENT_S)
    # Une seule fenêtre peut se tromper de pic : il en faut deux d'accord, sauf si le son n'en offre qu'une.
    fine = len(kept) >= min(2, max(1, len(windows)))
    points = sorted({(one['time'], one['offset']) for one in (kept if fine else group)})
    # Une mesure grossière, à un seul endroit, ou sur un temps trop court, ne dit rien d'une dérive.
    slope = _slope(points) if fine and len(points) >= 3 and points[-1][0] - points[0][0] >= 30 else 0.0
    base = median(offset - slope * time for time, offset in points)
    if abs(slope) * 1e6 > MOST_DRIFT_PPM:
        return _failed(NO_COMMON)
    left = [(t, o) for t, o in points if abs(o - base - slope * t) <= _AGREEMENT_S / 2]
    spread = median(abs(o - base - slope * t) for t, o in left) * 1000 if left else None

    # Du temps du son court à la correspondance, dans la forme des impulsions : référence d'abord.
    marks = sorted((t, t + o) if swapped else (t + o, t) for t, o in left)
    pairs, last = [], None
    for time, other_time in marks:
        ratio = (other_time - last[1]) / (time - last[0]) if last and time > last[0] else None
        pairs.append({'time': time, 'other_time': other_time, 'offset': other_time - time, 'ratio': ratio})
        last = (time, other_time)
    if swapped:                                 # other = reference × (1 + pente) + base
        offset, drift = base, slope
    else:                                       # reference = other × (1 + pente) + base, retournée
        offset, drift = -base / (1 + slope), 1 / (1 + slope) - 1
    return {'offset': offset, 'drift_ppm': drift * 1e6, 'pairs': pairs, 'pieces': len(looked), 'agreeing': len(group),
            'fine': fine, 'spread_ms': spread, 'reason': ''}


def match_sounds(reference, other) -> dict:
    """Où `other` tombe par rapport à `reference` — deux FICHIERS (son, ou vidéo sonore), ou deux suites
    d'échantillons mono à `RATE`.

    Rend `{'offset', 'drift_ppm', 'pairs', 'pieces', 'agreeing', 'fine', 'spread_ms', 'reason'}` :
      offset      ce que lit `other` quand la référence est à 0 (s) ; l'instant t de la référence est l'instant
                  `offset + t × (1 + drift_ppm / 1e6)` de l'autre. Négatif : `other` a commencé APRÈS ;
      drift_ppm   de combien l'horloge de `other` avance sur celle de la référence (millionièmes ; 100 ppm font
                  0,36 s en une heure) — 0 quand le temps commun est trop court pour le dire ;
      pairs       les points mesurés, la forme de `align_pulses` ;
      agreeing    combien de morceaux s'accordent, sur `pieces` cherchés ;
      fine        l'écart est calé sur la forme d'onde (moins d'une milliseconde) ; False : par les seules
                  attaques, à quelques centièmes de seconde ; `spread_ms` : la dispersion des points ;
      reason      pourquoi `offset` vaut None, quand il ne se mesure pas (vide sinon).
    """
    def sound(given):
        return _Sound.of_file(str(given)) if isinstance(given, str) or hasattr(given, '__fspath__') \
            else _Sound.of_samples(given)
    return _matched(sound(reference), sound(other))
