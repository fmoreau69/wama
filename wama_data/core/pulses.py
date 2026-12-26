"""
Les IMPULSIONS d'un signal et la CORRESPONDANCE de deux suites d'impulsions — cœur sans Django ni
pandas, des listes de flottants (comme `calculation.py`). Décision de Fabien du 2026-12-06 (`ROUTE
§10.7`, la ligne « détecter / aligner / appliquer ») : une chaîne COMMUNE aux trois mondes, pas un
outil du Composer — battements cardiaques d'un ECG, temps d'une musique, pouls lu sur un visage
(rPPG), pas d'une marche… ; ce qui les rend combinables est leur forme commune : une suite
d'INSTANTS.

DEUX GESTES, DEUX FONCTIONS — et le troisième n'est pas ici
  • `detect_pulses` : un signal échantillonné → ses impulsions (les instants de ses pics), avec
    l'intervalle qui précède chacune, la fréquence qui en découle et sa QUALITÉ (un intervalle
    irrégulier, un battement probablement MANQUÉ). Réglages repris du script de biofeedback
    cardiaque de BIND (`RRIntervalsRealTime.m`, thèse de 2019) : distance minimale entre deux pics,
    proéminence, seuil de correction (× le dernier intervalle), écart toléré entre l'attendu et le
    trouvé.
  • `align_pulses` : deux suites d'impulsions → leur CORRESPONDANCE (l'impulsion n de l'une en face
    de l'impulsion m de l'autre), avec le décalage et le rapport de durée à chaque paire ; `map_time`
    la lit (un instant de l'une → l'instant correspondant de l'autre).
  • `retime` l'APPLIQUE à un flux de DONNÉES (2026-12-25, reste de D12) : ses instants relus sur
    l'horloge de l'autre suite. Aucune valeur ne change, seul le temps est relu.
  • L'APPLIQUER à un MÉDIA (le faire jouer au temps d'un autre, un retour sonore qui suit un cœur)
    n'est PAS ici : c'est la piste de réglage de vitesse (`ROUTE §10.7.15` ①), qui
    garde ses images clés automatiques et manuelles. Ce module en produit seulement la piste
    AUTOMATIQUE (`speed_keys`, 2026-12-07) : la correspondance relue comme les MARQUEURS DE CALAGE
    des stations audio (Ableton, REAPER, Logic — une source épinglée sur la ligne de temps, une
    vitesse par tranche entre deux marqueurs), au format des images clés de la brique commune
    (`wama/common/utils/setting_tracks.py`), sans second format.

CE QUE LA RÈGLE DES DONNÉES IMPOSE (D6/D10, `WAMA_DATA_WORLD`)
  • Aucune valeur n'est INVENTÉE. Le script de BIND posait un pic PRÉDIT là où il en manquait un
    (le stimulus du biofeedback devait tomber) ; ici, un battement manqué se SIGNALE (`gap`) et rien
    n'est ajouté — la prédiction en direct est un autre geste, à venir avec le temps réel.
  • La correspondance est une DONNÉE, jamais appliquée d'office. `map_time` répartit le temps EN
    LIGNE DROITE entre deux paires — c'est un choix, dit dans la méta de la sortie (`TIME_MAP`), pas
    un fait mesuré.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from typing import List, Optional, Sequence

#: Polarité d'un signal : ses pics vers le haut, ou vers le bas (une dérivation ECG inversée).
POLARITIES = ('positive', 'negative')
#: Le NOM que l'utilisateur lit de chaque polarité, à côté du vocabulaire (le geste d'`OPERATORS`,
#: `conditions.py`) — 2026-12-15 : le select listait `positive`. La garde du catalogue rougit sur
#: une valeur ajoutée sans nom (`tests_param_bridge`).
POLARITY_NAMES = {'positive': 'Vers le haut', 'negative': 'Vers le bas'}
#: Ce que `map_time` fait entre deux paires, et au-delà des extrêmes — dit dans la méta.
TIME_MAP = "linéaire entre deux impulsions appariées ; au-delà des extrêmes, le décalage du bord"
#: Le nombre d'intervalles PRÉCÉDENTS dont la médiane sert d'intervalle attendu.
LOCAL_SPAN = 8
#: La proéminence TYPIQUE d'une impulsion, quand aucune n'est donnée : le plus fort pic de chaque fenêtre
#: de `TYPICAL_WINDOW` intervalles minimaux, et de ces plus forts le quantile `TYPICAL_QUANTILE` (il
#: laisse un quart des fenêtres aux artefacts ; un quart AVEC des impulsions suffit).
TYPICAL_WINDOW = 10
TYPICAL_QUANTILE = 0.75
#: Le média qu'une piste de vitesse RECALE sur l'autre : celui de la suite `other` (il suit la
#: référence), ou celui de la référence (il suit l'autre).
RETIMED = ('other', 'reference')
#: Leur nom, comme `POLARITY_NAMES`.
RETIMED_NAMES = {'other': "Celui de l'autre suite", 'reference': 'Celui de la référence'}
#: Comment une correspondance recale un flux : tranche par tranche entre deux paires (deux horloges
#: qui DÉRIVENT l'une de l'autre), ou d'un bloc, du décalage médian (deux horloges de même pas).
RETIME_METHODS = ('piecewise', 'offset')
#: Leur nom, comme `POLARITY_NAMES`.
RETIME_METHOD_NAMES = {'piecewise': 'Par tranche, entre deux paires', 'offset': "D'un bloc, du décalage médian"}
#: Ce que la piste de vitesse automatique fait, dit dans la méta de sa sortie.
SPEED_MAP = ("une image clé par paire, au temps SOURCE du média recalé : la vitesse de la tranche "
             "jusqu'à la paire suivante, TENUE (chaque impulsion tombe exactement sur sa paire) ; "
             "avant la première et après la dernière, la vitesse 1 (le décalage du bord, comme "
             "`map_time`)")


def _number(v) -> Optional[float]:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _median(values: Sequence[float]) -> Optional[float]:
    kept = sorted(values)
    if not kept:
        return None
    mid = len(kept) // 2
    return kept[mid] if len(kept) % 2 else (kept[mid - 1] + kept[mid]) / 2


def _quantile(values: Sequence[float], q: float) -> float:
    kept = sorted(values)
    pos = (len(kept) - 1) * q
    lo, hi = math.floor(pos), math.ceil(pos)
    return kept[lo] + (kept[hi] - kept[lo]) * (pos - lo)


def _typical_prominence(times: Sequence[float], prominences: Sequence[float], window_s: float) -> float:
    """La proéminence d'une impulsion typique, lue des pics eux-mêmes (2026-12-25).

    Le seuil se déduisait de l'AMPLITUDE du signal entier (1ᵉʳ au 99ᵉ centile) : une ligne de base qui
    dérive l'élargit, et il passait au-dessus des battements. Mesuré sur 34 min d'ECG réel aux battements
    connus : 849 manqués sur 2 299. La proéminence, elle, est locale : la dérive ne la change pas."""
    strongest = {}
    for t, prominence in zip(times, prominences):
        rank = int((t - times[0]) // window_s) if window_s > 0 else 0
        strongest[rank] = max(strongest.get(rank, 0.0), prominence)
    return _quantile(list(strongest.values()), TYPICAL_QUANTILE) if strongest else 0.0


def detect_pulses(times: Sequence, values: Sequence, *, min_interval_s: float = 0.25,
                  prominence: Optional[float] = None, prominence_ratio: float = 0.5,
                  polarity: str = 'positive', irregularity: float = 0.25,
                  correction: float = 1.5) -> dict:
    """Les impulsions de `values` (échantillonné aux instants `times`, s, dans l'ordre).

    Un pic est un maximum local (le premier d'un plateau) dont la PROÉMINENCE — sa hauteur au-dessus
    du plus haut des deux creux qui l'entourent, cherchés jusqu'à `min_interval_s` de part et
    d'autre — atteint `prominence` (dans l'unité du signal), sinon `prominence_ratio` × celle d'une
    impulsion typique du signal (`_typical_prominence`). Deux pics plus proches que `min_interval_s` : le plus
    proéminent reste. Un échantillon absent ou non numérique est ignoré, jamais comblé.

    Pour chaque impulsion : `interval` (s depuis la précédente, None pour la première), `rate`
    (par minute), `irregular` (l'intervalle s'écarte de plus de `irregularity` × l'intervalle
    ATTENDU — la médiane des `LOCAL_SPAN` précédents) et `gap` (il dépasse `correction` × l'attendu :
    un battement probablement manqué, signalé et non ajouté).

    Rend `{'pulses': [{time, value, prominence, interval, rate, irregular, gap}], 'threshold',
    'irregular', 'gaps'}`.
    """
    if polarity not in POLARITIES:
        raise ValueError(f"polarité inconnue : {polarity!r} (admises : {', '.join(POLARITIES)})")
    sign = 1.0 if polarity == 'positive' else -1.0
    pairs = [(t, sign * v) for t, v in ((_number(t), _number(v)) for t, v in zip(times, values))
             if t is not None and v is not None]
    pairs.sort(key=lambda p: p[0])
    n = len(pairs)
    out = {'pulses': [], 'threshold': None, 'irregular': 0, 'gaps': 0}
    if n < 3:
        return out
    ts = [p[0] for p in pairs]
    vs = [p[1] for p in pairs]
    span = max(0.0, float(min_interval_s))
    # Un signal échantillonné plus lentement que l'intervalle minimal n'aurait aucun creux, donc aucune
    # impulsion, en silence : son voisin immédiat compte, à un pas et demi au plus — jamais de l'autre
    # côté d'une perte de signal, où un bord de trou passerait pour un pic.
    pace = 1.5 * _median([b - a for a, b in zip(ts, ts[1:])])
    near = pace if pace > span else 0.0

    candidates = []
    i = 1
    while i < n - 1:
        if vs[i] > vs[i - 1]:
            j = i
            while j < n - 1 and vs[j + 1] == vs[i]:
                j += 1                      # un plateau : son premier échantillon
            if j < n - 1 and vs[j + 1] < vs[i]:
                left = vs[i]
                k = i - 1
                while k >= 0 and ts[i] - ts[k] <= max(span, near) and vs[k] <= vs[i]:
                    left = min(left, vs[k])
                    k -= 1
                right = vs[i]
                k = j + 1
                while k < n and (ts[k] - ts[i] <= span or (k == j + 1 and ts[k] - ts[j] <= near)) and vs[k] <= vs[i]:
                    right = min(right, vs[k])
                    k += 1
                prom = vs[i] - max(left, right)
                if prom > 0:
                    candidates.append((i, prom))
            i = j + 1
        else:
            i += 1

    if prominence is None:
        typical = _typical_prominence([ts[idx] for idx, _p in candidates], [p for _i, p in candidates],
                                      TYPICAL_WINDOW * span)
        threshold = max(0.0, float(prominence_ratio)) * typical
    else:
        threshold = max(0.0, float(prominence))
    out['threshold'] = threshold
    candidates = [(idx, prom) for idx, prom in candidates if prom >= threshold]

    # La distance minimale : du plus proéminent au moins proéminent, un pic trop proche d'un pic
    # gardé part.
    kept: List[int] = []
    kept_times: List[float] = []
    for idx, prom in sorted(candidates, key=lambda c: (-c[1], ts[c[0]])):
        t = ts[idx]
        pos = bisect_right(kept_times, t)
        if all(abs(kept_times[p] - t) >= span for p in (pos - 1, pos) if 0 <= p < len(kept_times)):
            kept.insert(pos, idx)
            kept_times.insert(pos, t)
    prominences = dict(candidates)

    intervals: List[float] = []
    for rank, idx in enumerate(kept):
        t = ts[idx]
        interval = t - ts[kept[rank - 1]] if rank else None
        expected = _median(intervals[-LOCAL_SPAN:])
        irregular = gap = False
        if interval is not None and expected:
            irregular = abs(interval - expected) > float(irregularity) * expected
            gap = interval > float(correction) * expected
        if interval is not None:
            intervals.append(interval)
        out['irregular'] += int(irregular)
        out['gaps'] += int(gap)
        out['pulses'].append({'time': t, 'value': sign * vs[idx], 'prominence': prominences[idx],
                              'interval': interval, 'rate': (60.0 / interval) if interval else None,
                              'irregular': irregular, 'gap': gap})
    return out


def align_pulses(reference: Sequence, other: Sequence, *, max_shift_s: Optional[float] = None,
                 tolerance_ratio: float = 0.3, seed: int = 50) -> dict:
    """La CORRESPONDANCE de deux suites d'impulsions (instants, s) : l'impulsion de `other` en face
    de chaque impulsion de `reference` qui en a une.

    1. Une MARCHE depuis un décalage de départ : la première impulsion qu'il apparie (l'ANCRE),
       puis, impulsion par impulsion dans les DEUX sens, l'impulsion de `other` la plus proche de
       l'instant ATTENDU (le décalage de la paire précédente, prolongé de sa dérive) et dans la
       tolérance — `tolerance_ratio` × l'intervalle médian de la référence. Deux tempos qui
       s'écartent peu à peu (110 et 120 bpm) restent appariés ; une impulsion sans vis-à-vis est
       laissée, comptée, jamais inventée.
    2. Le décalage de départ : parmi ceux que donnent les `seed` premières impulsions de chaque
       côté (bornés par `max_shift_s` s'il est donné), celui dont la marche apparie le plus
       d'impulsions du début ; à égalité, le plus PETIT. Deux suites régulières s'apparient aussi
       décalées d'un temps : c'est le compte de la marche entière, pas un décalage constant, qui
       préfère « la première en face de la première » quand elles commencent ensemble.

    Rend `{'pairs': [{time, other_time, offset, ratio}], 'offset' (médian), 'ratio' (médian),
    'unmatched_reference', 'unmatched_other', 'tolerance', 'time_map'}` — `ratio` : la durée chez
    `other` depuis la paire précédente sur celle chez la référence (None pour la première).
    """
    ref = sorted(t for t in (_number(x) for x in reference) if t is not None)
    oth = sorted(t for t in (_number(x) for x in other) if t is not None)
    out = {'pairs': [], 'offset': None, 'ratio': None, 'unmatched_reference': len(ref),
           'unmatched_other': len(oth), 'tolerance': None, 'time_map': TIME_MAP}
    if not ref or not oth:
        return out
    gaps = [b - a for a, b in zip(ref, ref[1:]) if b > a]
    step = _median(gaps) or _median([b - a for a, b in zip(oth, oth[1:]) if b > a]) or 1.0
    tolerance = max(1e-6, float(tolerance_ratio) * step)
    out['tolerance'] = tolerance

    def nearest(t: float) -> Optional[int]:
        pos = bisect_right(oth, t)
        best = None
        for k in (pos - 1, pos):
            if 0 <= k < len(oth) and (best is None or abs(oth[k] - t) < abs(oth[best] - t)):
                best = k
        return best

    def pairing(start: float, limit: int) -> dict:
        """Les paires `{rang de la référence: rang de l'autre}` de la marche depuis `start`, sur
        les `limit` premières impulsions de la référence."""
        def fits(t, k):
            return k is not None and abs(oth[k] - t) <= tolerance
        anchor = next((i for i in range(limit) if fits(ref[i] + start, nearest(ref[i] + start))), None)
        if anchor is None:
            return {}
        used, found = set(), {}

        def walk(ranks, origin):
            offset, drift, previous = origin, 0.0, None
            for i in ranks:
                expected = ref[i] + offset + drift
                k = nearest(expected)
                if not fits(expected, k) or k in used:
                    continue
                used.add(k)
                new_offset = oth[k] - ref[i]
                drift = new_offset - offset if previous is not None else 0.0
                offset, previous = new_offset, i
                found[i] = k

        walk(range(anchor, limit), start)
        # En arrière, depuis le décalage TROUVÉ à l'ancre.
        walk(range(anchor - 1, -1, -1), oth[found[anchor]] - ref[anchor] if anchor in found else start)
        return found

    bucket = tolerance / 2
    shifts = {round((b - a) / bucket) * bucket for a in ref[:seed] for b in oth[:seed]
              if max_shift_s is None or abs(b - a) <= float(max_shift_s)}
    if not shifts:
        return out
    probe = min(len(ref), max(4 * seed, 200))       # le départ se juge sur le début
    best = max(sorted(shifts, key=abs), key=lambda shift: len(pairing(shift, probe)))
    found = pairing(best, len(ref))
    last = None
    for i in sorted(found):
        a, b = ref[i], oth[found[i]]
        if last is not None and b <= last[1]:
            continue                        # jamais deux paires croisées
        ratio = (b - last[1]) / (a - last[0]) if last is not None and a > last[0] else None
        out['pairs'].append({'time': a, 'other_time': b, 'offset': b - a, 'ratio': ratio})
        last = (a, b)
    out['offset'] = _median([p['offset'] for p in out['pairs']])
    out['ratio'] = _median([p['ratio'] for p in out['pairs'] if p['ratio'] is not None])
    out['unmatched_reference'] = len(ref) - len(out['pairs'])
    out['unmatched_other'] = len(oth) - len(out['pairs'])
    return out


def map_time(pairs: Sequence[dict], t: float) -> Optional[float]:
    """L'instant de `other` qui correspond à `t` de la référence, selon la correspondance `pairs`
    (`align_pulses`) — EN LIGNE DROITE entre deux paires, et au-delà des extrêmes le décalage du
    bord (`TIME_MAP`). None sans aucune paire."""
    return _map_time(pairs, [p['time'] for p in pairs], t)


def _map_time(pairs: Sequence[dict], times: Sequence[float], t: float) -> Optional[float]:
    """`map_time`, les instants de la référence déjà relevés : sur un flux de millions de lignes, les
    relever à chaque instant coûterait autant de fois le nombre de paires."""
    if not pairs:
        return None
    pos = bisect_right(times, t)
    if pos == 0:
        return t + pairs[0]['offset']
    if pos >= len(pairs):
        return t + pairs[-1]['offset']
    a, b = pairs[pos - 1], pairs[pos]
    span = b['time'] - a['time']
    if span <= 0:
        return t + a['offset']
    return a['other_time'] + (t - a['time']) * (b['other_time'] - a['other_time']) / span


def retime(times: Sequence, pairs: Sequence[dict], *, retimed: str = 'other',
           method: str = 'piecewise') -> dict:
    """Les instants `times` d'un flux relus sur l'horloge d'en face, par la correspondance `pairs`
    (`align_pulses` : au moins `time` et `other_time`).

    `retimed` : l'horloge du flux reçu — celle de l'autre suite (il passe au temps de la référence),
    ou celle de la référence. `method` : `piecewise`, la règle de `map_time` (`TIME_MAP`) ; `offset`,
    le seul décalage médian, qui garde tous les écarts entre deux instants — l'`offset` que porte un
    flux du référentiel (`core/temporal.TemporalReferential.add`).

    Aucun instant n'est inventé : un instant absent le reste. Rend `{'times', 'offset' (médian, à
    AJOUTER au temps reçu), 'before', 'after'}` — `before`/`after` : combien d'instants tombent hors
    des paires, où seul le décalage du bord est connu. Sans aucune paire, il n'y a rien à appliquer :
    `ValueError`, plutôt qu'un flux rendu tel quel sous le nom d'un flux recalé."""
    if retimed not in RETIMED:
        raise ValueError(f"flux recalé « {retimed} » inconnu ({', '.join(RETIMED)})")
    if method not in RETIME_METHODS:
        raise ValueError(f"recalage « {method} » inconnu ({', '.join(RETIME_METHODS)})")
    own, theirs = ('other_time', 'time') if retimed == 'other' else ('time', 'other_time')
    marks = sorted((_number(p.get(own)), _number(p.get(theirs))) for p in pairs or ()
                   if _number(p.get(own)) is not None and _number(p.get(theirs)) is not None)
    if not marks:
        raise ValueError("aucune paire d'impulsions : rien à appliquer à ce flux")
    if any(b[0] <= a[0] or b[1] <= a[1] for a, b in zip(marks, marks[1:])):
        raise ValueError("les paires se croisent : le temps recalé reculerait")
    mapped = [{'time': a, 'other_time': b, 'offset': b - a} for a, b in marks]
    known = [a for a, _b in marks]
    offset = _median([p['offset'] for p in mapped])
    out, before, after = [], 0, 0
    for raw in times:
        t = _number(raw)
        if t is None:
            out.append(None)
            continue
        before += int(t < known[0])
        after += int(t > known[-1])
        out.append(t + offset if method == 'offset' else _map_time(mapped, known, t))
    return {'times': out, 'offset': offset, 'before': before, 'after': after}


def speed_keys(pairs: Sequence[dict], *, retimed: str = 'other') -> List[dict]:
    """La piste de VITESSE automatique qui applique la correspondance `pairs` (`align_pulses`) :
    joué à cette vitesse, le média `retimed` fait tomber chacune de ses impulsions sur celle d'en
    face — la relecture de `map_time` en vitesse, au format des images clés de la brique commune
    (`{time, value, shape, origin}`, `setting_tracks.normalize_keys`).

    Les paires sont des MARQUEURS DE CALAGE (relevé du 2026-12-07 : les « warp markers » d'Ableton,
    les « stretch markers » de REAPER, les marqueurs de temps du Smart Tempo de Logic — une source
    épinglée sur la ligne de temps, une vitesse par TRANCHE entre deux marqueurs). Une image clé par
    paire, au temps SOURCE du média recalé (la règle de la piste : jamais le temps joué), de valeur
    la vitesse de la tranche jusqu'à la paire suivante — durée chez le recalé sur durée chez l'autre
    —, forme `hold` : la vitesse est TENUE sur la tranche, donc chaque impulsion arrive EXACTEMENT à
    l'heure (une forme progressive lisserait la vitesse et décalerait les impulsions entre deux
    paires). La dernière paire porte la vitesse 1 : au-delà des extrêmes, `map_time` garde le
    décalage du bord, et avant la première image clé la piste vaut sa valeur de base, 1. Origine
    `auto` : des images clés posées à la main la surchargent (`setting_tracks.with_auto`). Le
    décalage du départ (la première paire) n'est pas une vitesse : c'est la place du média sur
    l'axe (`pairs[0]['offset']`). `[]` sans au moins deux paires."""
    if retimed not in RETIMED:
        raise ValueError(f"média recalé « {retimed} » inconnu ({', '.join(RETIMED)})")
    own, theirs = ('other_time', 'time') if retimed == 'other' else ('time', 'other_time')
    marks = [(p[own], p[theirs]) for p in pairs or ()
             if _number(p.get(own)) is not None and _number(p.get(theirs)) is not None]
    keys = []
    for (s0, h0), (s1, h1) in zip(marks, marks[1:]):
        if s1 > s0 and h1 > h0:                 # une tranche sans durée n'a pas de vitesse
            keys.append({'time': float(s0), 'value': (s1 - s0) / (h1 - h0),
                         'shape': 'hold', 'origin': 'auto'})
    if keys and marks[-1][0] > keys[-1]['time']:
        keys.append({'time': float(marks[-1][0]), 'value': 1.0, 'shape': 'hold', 'origin': 'auto'})
    return keys
