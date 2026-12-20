"""
Segmenter — produit des `segments` à partir d'événements, de signaux ou d'un codage.

CE MODULE NE RÉINVENTE RIEN. Sa spécification (`WAMA_DATA_WORLD.md §9ter`) vient de la
confrontation de trois systèmes éprouvés sur de vraies campagnes : un outil d'exploitation MATLAB
(la combinatoire simple/double, « présent dans », le filtrage), une toolbox tierce (l'hystérésis —
durée minimale et trou toléré), et un logiciel de codage comportemental (le segment OUVERT et le
vocabulaire de l'éthogramme). Le travail fait ici est de les TRADUIRE dans le vocabulaire typé de
WAMA, pas de les redécouvrir.

DEUX POINTS OÙ MON MODÈLE INITIAL ÉTAIT FAUX, corrigés par la lecture du code d'origine :
  • une ancre donne **DEUX offsets indépendants**, pas une durée. Sans cela on ne peut pas exprimer
    une fenêtre qui commence APRÈS l'ancre (« de +15 s à +45 s ») — or c'est un cas courant.
  • un segment peut naître de la **jonction de DEUX flux** : début pris dans l'un, fin dans l'autre.
    C'est ce qui produit « du début du bloc à la pause suivante ».

VOCABULAIRE : `segment` est le MODÈLE ; l'utilisateur lit « situation » ou « état ».
"""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

#: Un segment produit : bornes + attributs libres (l'origine y est toujours tracée).
Segment = Dict[str, Any]

#: Fin inconnue — un état commencé et pas encore fermé. Représenté par `None`, pas par une
#: convention numérique : un sentinelle (0, -1, l'infini) finit toujours par être calculée comme
#: une vraie borne quelque part.
OPEN_END = None


def _sorted_segments(segments: List[Segment]) -> List[Segment]:
    return sorted(segments, key=lambda s: (s['start'], s['end'] if s['end'] is not None else float('inf')))


def _trace(seg: Segment, origin: str, **details) -> Segment:
    """Toute production porte son ORIGINE. Sans elle, impossible de distinguer plus tard un
    segment codé par un humain d'un segment proposé par un modèle — or c'est exactement ce qu'il
    faudra savoir pour valider un codage assisté."""
    seg['origin'] = origin
    for k, v in details.items():
        if v is not None:
            seg[k] = v
    return seg


# ──────────────────────────────────────────────────────────────────────────────────────────────
# 1. Autour d'une ANCRE — deux offsets indépendants
# ──────────────────────────────────────────────────────────────────────────────────────────────

def around(anchors: Sequence[float], offset_start: float, offset_end: float,
           *, name: str = '', attributes: Optional[Sequence[dict]] = None) -> List[Segment]:
    """`start = ancre + offset_start`, `end = ancre + offset_end`.

    Les deux offsets sont INDÉPENDANTS et peuvent être tous deux positifs : « de +15 s à +45 s
    après l'événement » est un cas normal, pas une bizarrerie. C'est la forme qui engendre des
    familles de fenêtres emboîtées ou glissantes sur la même ancre.
    """
    if offset_end < offset_start:
        raise ValueError("offset_end doit être ≥ offset_start")
    out: List[Segment] = []
    for i, a in enumerate(anchors):
        seg = {'start': a + offset_start, 'end': a + offset_end}
        if name:
            seg['name'] = f"{name}_{i + 1:02d}"
        if attributes and i < len(attributes):
            seg.update(attributes[i])
        out.append(_trace(seg, 'around', anchor=a,
                          window=f"{offset_start:g}_{offset_end:g}"))
    return out


# ──────────────────────────────────────────────────────────────────────────────────────────────
# 2. JONCTION de deux flux — le mode que j'avais manqué
# ──────────────────────────────────────────────────────────────────────────────────────────────

def join(starts: Sequence[float], ends: Sequence[float], *, name: str = '',
             skip_starts: int = 0, skip_ends: int = 0,
             offset_start: float = 0.0, offset_end: float = 0.0,
             repeat: bool = True,
             drop_last_open: bool = False) -> List[Segment]:
    """Apparie le i-ème début avec la première fin qui le SUIT.

    ⚠ L'appariement se fait par l'ordre temporel, pas par index : deux flux indépendants n'ont
    aucune raison d'avoir le même nombre d'occurrences ni de s'alterner proprement. Prendre
    `ends[i]` en face de `starts[i]` produirait des segments à durée négative dès qu'une occurrence
    manque — défaut silencieux et difficile à voir sur un tracé.

    ⚠ CE CHOIX EST CONFIRMÉ PAR LE CODE D'ORIGINE, qui fait l'inverse et en paie le prix. Son
    `appliquer_prochainSeg` apparie bien par INDEX (`startTimecodes = tc1; endTimecodes = tc2;`)
    et, quand les deux tables n'ont pas le même nombre d'occurrences, n'a d'autre recours que de
    refuser en renvoyant l'utilisateur au filtrage manuel : « Impossible de répéter sur les
    prochains segments puisque la taille des tableaux sont differents. Veuillez filtrer les
    tables. » L'appariement temporel n'a pas ce cas d'échec.

    `skip_starts` / `skip_ends` sautent les premières occurrences de chaque flux (l'outil
    d'origine expose exactement ces deux curseurs, `tddAvant` / `tddApres`).

    `offset_start` / `offset_end` décalent les DEUX bornes indépendamment, comme le fait la
    segmentation temporelle double d'origine (`Table 1 + offset`, `Table 2 + offset`). Sans eux,
    « du début du bloc moins 2 s jusqu'à la pause suivante plus 5 s » n'était pas exprimable.

    `repeat=True` (défaut) produit un segment par début — c'est le comportement historique de
    cette fonction. `repeat=False` n'en produit qu'UN, celui des curseurs : c'est le mode par
    défaut de l'outil d'origine, où « Répéter sur les prochains segments » est une case à cocher.
    Le défaut est inversé ici À DESSEIN — produire toute la série est le cas courant d'une analyse,
    et le cas particulier mérite d'être demandé plutôt que subi.

    `drop_last_open=False` : un début sans fin postérieure donne un segment **OUVERT** plutôt
    qu'un segment jeté. Perdre le dernier état d'une session est une perte de donnée, pas une
    simplification.
    """
    d = sorted(starts)[skip_starts:]
    f = sorted(ends)[skip_ends:]
    if not repeat:
        d = d[:1]
    out: List[Segment] = []
    for i, t0 in enumerate(d):
        j = bisect_right(f, t0)
        t1 = f[j] if j < len(f) else OPEN_END
        if t1 is OPEN_END and drop_last_open:
            continue
        # Les offsets s'appliquent APRÈS l'appariement : les décaler avant changerait quelle fin
        # suit quel début, donc l'appariement lui-même. Un décalage de bornes ne doit pas modifier
        # la structure de ce qui a été apparié.
        seg = {'start': t0 + offset_start,
               'end': OPEN_END if t1 is OPEN_END else t1 + offset_end}
        if name:
            seg['name'] = f"{name}_{i + 1:02d}"
        out.append(_trace(seg, 'join', open=(t1 is OPEN_END),
                          window=(f"{offset_start:g}_{offset_end:g}"
                                  if (offset_start or offset_end) else None)))
    return out


def pair(starts: Sequence[float], ends: Sequence[float], *,
         next_start_bound: bool = True, max_delay: Optional[float] = None,
         name: str = '') -> Tuple[List[Segment], List[float]]:
    """Apparie 1-À-1 deux flux d'événements en situations — et COMPTE ce qui ne s'apparie pas.

    Le cas qui a fondé la demande (Fabien, 2026-08-28) : apparition d'un piéton (simulation) →
    détection par le participant (oculométrie), la durée de la situation étant le TEMPS DE
    DÉTECTION. ⚠ `join()` ne convient PAS à ce cas : sa règle « première fin qui suit »
    RÉUTILISE les fins — un piéton jamais détecté volerait la détection du piéton suivant, et
    la durée serait fausse SANS ERREUR. C'est précisément ce que le filtrage manuel de l'outil
    d'origine compensait à la main ; ici la règle d'appariement le rend déclaratif.

    Règles :
      • une fin s'apparie AU PLUS UNE FOIS (consommée) ;
      • la fin candidate doit tomber AVANT le start suivant (`next_start_bound=True`, défaut) —
        la scène se réinitialise à l'apparition suivante ;
      • `max_delay` (option) : au-delà de ce délai, ce n'est plus une détection ;
      • ⚠ un start SANS fin produit une ligne `matched=False, end=None` — JAMAIS supprimée en
        silence : le défaut de consistance est une DONNÉE (le piéton non détecté est souvent ce
        qu'on cherche), filtrable en aval (`segment_filter`, opérateur `empty` sur `duration`) ;
      • les fins ORPHELINES (jamais consommées — détection sans apparition, faux positif
        oculométrique) sont RENDUES à part, pas avalées.

    Rend `(segments, fins_orphelines)`. Une ligne par START, dans l'ordre temporel.
    """
    d = sorted(starts)
    f = sorted(ends)
    consumed = [False] * len(f)
    out: List[Segment] = []
    for i, t0 in enumerate(d):
        bound = d[i + 1] if (next_start_bound and i + 1 < len(d)) else float('inf')
        if max_delay is not None:
            bound = min(bound, t0 + max_delay)
        j = bisect_right(f, t0)
        while j < len(f) and consumed[j]:
            j += 1
        is_matched = j < len(f) and f[j] < bound
        if is_matched:
            consumed[j] = True
        seg = {'start': t0, 'end': f[j] if is_matched else OPEN_END, 'matched': is_matched}
        if name:
            seg['name'] = f"{name}_{i + 1:02d}"
        out.append(_trace(seg, 'pair',
                          window=(f"{max_delay:g}s" if max_delay is not None else None)))
    orphans = [t for t, used in zip(f, consumed) if not used]
    return out, orphans


def pair_by_key(start_times: Sequence[float], start_keys: Sequence[Any],
                end_times: Sequence[float], end_keys: Sequence[Any], *,
                name: str = '') -> Tuple[List[Segment], List[int]]:
    """Appariement par IDENTITÉ — quand les deux flux NOMMENT le même objet (`pieton_2`…).

    Plus fort que le temporel : la consistance devient une DIFFÉRENCE D'ENSEMBLES exacte — un
    piéton non détecté est celui dont la clé n'a pas de fin, sans heuristique de fenêtre.

    ⚠ La stratégie se DÉCLARE, elle ne se devine jamais depuis la donnée : un repli silencieux
    vers le temporel ferait qu'un même protocole, rejoué sur deux fichiers d'un batch, apparierait
    différemment sans le dire. Le « diff des clés » que la déclaration rend possible est RENDU
    (fins orphelines par indice), pas utilisé pour basculer de stratégie.

    Règles : une fin s'apparie AU PLUS UNE FOIS, à un début de MÊME clé qu'elle SUIT dans le
    temps (une détection antérieure à l'apparition est une anomalie de données → le début reste
    non apparié, la fin devient orpheline). Doublons de clé : appariés dans l'ordre temporel.

    Rend `(segments — une ligne par DÉBUT, avec sa clé —, indices des fins orphelines)` : les
    indices permettent à l'appelant de retrouver les LIGNES orphelines avec toutes leurs colonnes.
    """
    if len(start_times) != len(start_keys) or len(end_times) != len(end_keys):
        raise ValueError("temps et clés de longueurs différentes")
    ends_by_key: Dict[Any, List[Tuple[float, int]]] = {}
    for i, (t, k) in enumerate(zip(end_times, end_keys)):
        ends_by_key.setdefault(k, []).append((t, i))
    for candidates in ends_by_key.values():
        candidates.sort()
    consumed: set = set()
    out: List[Segment] = []
    for n, (t0, k) in enumerate(sorted(zip(start_times, start_keys))):
        found = next(((t1, i) for t1, i in ends_by_key.get(k, ())
                      if i not in consumed and t1 > t0), None)
        if found is not None:
            consumed.add(found[1])
        seg = {'start': t0, 'end': found[0] if found else OPEN_END,
               'matched': found is not None, 'key': k}
        if name:
            seg['name'] = f"{name}_{n + 1:02d}"
        out.append(_trace(seg, 'pair', by='key'))
    orphans = [i for i in range(len(end_times)) if i not in consumed]
    return out, orphans


# ──────────────────────────────────────────────────────────────────────────────────────────────
# 3. CONDITIONNELLE — prédicat + hystérésis
# ──────────────────────────────────────────────────────────────────────────────────────────────

def conditional(times: Sequence[float], mask: Sequence[bool], *,
                   min_duration: float = 0.0, gap_tolerance: float = 0.0,
                   name: str = '') -> List[Segment]:
    """Plages où le masque est vrai, avec DURÉE MINIMALE et TROU TOLÉRÉ.

    L'hystérésis n'est pas un raffinement : sans elle, un seuil sur un signal réel produit du
    confetti — des centaines de micro-segments dus au bruit. `gap_tolerance` recolle deux plages
    séparées par une courte interruption ; `min_duration` écarte ce qui reste trop bref.
    (Emprunté à une toolbox tierce, où ce sont les deux seuls paramètres jugés indispensables.)
    """
    if len(times) != len(mask):
        raise ValueError("times et mask doivent avoir la même longueur")
    raw_spans: List[List[float]] = []
    start = None
    for i, active in enumerate(mask):
        if active and start is None:
            start = times[i]
        elif not active and start is not None:
            raw_spans.append([start, times[i - 1] if i else start])
            start = None
    if start is not None:
        raw_spans.append([start, times[-1]])

    # Recollage des plages séparées par un trou plus court que toléré.
    merged: List[List[float]] = []
    for span in raw_spans:
        if merged and (span[0] - merged[-1][1]) <= gap_tolerance:
            merged[-1][1] = span[1]
        else:
            merged.append(span)

    out: List[Segment] = []
    for i, (t0, t1) in enumerate([p for p in merged if (p[1] - p[0]) >= min_duration]):
        seg = {'start': t0, 'end': t1}
        if name:
            seg['name'] = f"{name}_{i + 1:02d}"
        out.append(_trace(seg, 'conditional',
                          min_duration=min_duration or None,
                          max_gap=gap_tolerance or None))
    return out


def hysteresis_mask(values: Sequence[Any], enter_threshold: float, exit_threshold: float,
                    *, operator: str = '<=') -> List[bool]:
    """Masque à DEUX SEUILS — on entre à `enter_threshold`, on ne sort qu'à `exit_threshold`.

    C'est le déclencheur de Schmitt, et c'est la réponse classique au tremblement d'une mesure
    autour d'une frontière. `conditional()` porte déjà une hystérésis **de TEMPS**
    (`min_duration`, `gap_tolerance`) ; celle-ci est l'hystérésis **de VALEUR**, qui lui manquait.

    ⚠ ELLE VIENT D'UNE MESURE, PAS D'UNE INTUITION (2026-08-23). `cam_analyzer` calcule des
    fenêtres de proximité autour d'un carrefour et fusionne ensuite deux fenêtres consécutives
    « si la navette n'a jamais dépassé `exit_distance_factor × radius` pendant l'écart » —
    c'est-à-dire si elle n'est jamais vraiment sortie. Sans ce mécanisme, porter cam_analyzer sur
    le Segmenter serait une RÉGRESSION : un GPS qui tremble sur la frontière découperait un
    passage unique en confettis.

    ⚠ CE N'EST PAS BIT-À-BIT L'ÉQUIVALENT DE SA FUSION A POSTERIORI, et il faut le dire : lui
    OUVRE deux fenêtres puis les recolle ; le déclencheur de Schmitt n'en ouvre jamais qu'une. Les
    deux coïncident dans le cas courant et diffèrent aux bords (une sortie franche suivie d'un
    retour immédiat). La forme en flux est la bonne généralisation — elle ne demande pas de
    connaître l'avenir.

    `operator` dit de quel côté est « dedans » :
      `'<='` — dedans quand la valeur est PETITE (une distance) ; `exit_threshold ≥ enter_threshold`.
      `'>='` — dedans quand la valeur est GRANDE (une vitesse) ; `exit_threshold ≤ enter_threshold`.

    Une valeur ABSENTE ne décide de rien : elle **maintient l'état courant**. C'est le choix
    honnête — un trou GPS n'est ni une entrée ni une sortie, et le traiter comme « dehors »
    couperait un passage à chaque perte de fix.
    """
    if operator not in ('<=', '>='):
        raise ValueError(f"opérateur '{operator}' : attendu '<=' (dedans = petit) "
                         "ou '>=' (dedans = grand)")
    if operator == '<=' and exit_threshold < enter_threshold:
        raise ValueError(
            f"hystérésis incohérente : avec '<=', on sort PLUS LOIN qu'on entre, donc "
            f"exit_threshold ({exit_threshold}) doit être ≥ enter_threshold ({enter_threshold})")
    if operator == '>=' and exit_threshold > enter_threshold:
        raise ValueError(
            f"hystérésis incohérente : avec '>=', on sort PLUS BAS qu'on entre, donc "
            f"exit_threshold ({exit_threshold}) doit être ≤ enter_threshold ({enter_threshold})")

    inside = False
    out: List[bool] = []
    for v in values:
        if v is None or isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            out.append(inside)          # absence : on maintient l'état
            continue
        if operator == '<=':
            inside = (v <= enter_threshold) if not inside else (v <= exit_threshold)
        else:
            inside = (v >= enter_threshold) if not inside else (v >= exit_threshold)
        out.append(inside)
    return out


def edges(times: Sequence[float], mask: Sequence[bool], *,
             rising: bool = True, falling: bool = False,
             name: str = '') -> List[Dict[str, Any]]:
    """Instants où le masque CHANGE d'état — le second port de sortie d'une condition.

    C'est la traduction du choix « Que créer ? Event | Situation » de l'outil d'origine, où il est
    un bouton radio au milieu du geste de segmentation. Ici les deux sorties sont deux fonctions
    qui consomment le MÊME masque (`conditional()` pour les plages, celle-ci pour les instants) :
    le mode de production ne décide plus de la nature du produit. C'est ce que veut dire « la
    sortie est un PORT, pas un mode » (§9ter.6 B4).

    Rend des ÉVÉNEMENTS (`time`), pas des segments : une bascule n'a pas de durée. Chacune porte
    `edge` (`'montante'` / `'descendante'`), sans quoi deux bascules successives seraient
    indiscernables alors qu'elles disent le contraire l'une de l'autre.

    ⚠ Un masque vrai DÈS le premier échantillon ne produit pas de bascule montante : on n'a pas
    observé la transition, on a trouvé la condition déjà satisfaite. L'inventer daterait un
    changement d'état au début de l'enregistrement — c'est-à-dire à un instant choisi par
    l'acquisition, pas par le phénomène.
    """
    if len(times) != len(mask):
        raise ValueError("times et mask doivent avoir la même longueur")
    out: List[Dict[str, Any]] = []
    for i in range(1, len(mask)):
        before, after = bool(mask[i - 1]), bool(mask[i])
        if before == after:
            continue
        direction = 'montante' if after else 'descendante'
        if (direction == 'montante' and not rising) or (direction == 'descendante' and not falling):
            continue
        ev: Dict[str, Any] = {'time': times[i], 'edge': direction}
        if name:
            ev['name'] = f"{name}_{len(out) + 1:02d}"
        ev['origin'] = 'bascule'
        out.append(ev)
    return out


# ──────────────────────────────────────────────────────────────────────────────────────────────
# 4. ÉTATS — plages de valeur constante d'un signal catégoriel
# ──────────────────────────────────────────────────────────────────────────────────────────────

def states(times: Sequence[float], values: Sequence[Any], *,
          ignore: Iterable[Any] = (), name: str = '') -> List[Segment]:
    """Découpe un signal catégoriel en segments de valeur constante (run-length).

    C'est la forme IMPLICITE d'un segment : l'utilisateur voit « un état », la donnée n'est qu'une
    colonne échantillonnée. Les deux représentations sont convertibles, et c'est cette fonction
    qui fait la conversion — sans elle, un état déclaré dans un signal reste inexploitable comme
    segment (pas de calcul par segment, pas d'export par segment).
    """
    if len(times) != len(values):
        raise ValueError("times et values doivent avoir la même longueur")
    ignored = set(ignore)
    out: List[Segment] = []
    i, n = 0, len(values)
    while i < n:
        v = values[i]
        j = i
        while j + 1 < n and values[j + 1] == v:
            j += 1
        if v not in ignored:
            seg = {'start': times[i], 'end': times[j], 'value': v}
            if name:
                seg['name'] = f"{name}_{len(out) + 1:02d}"
            out.append(_trace(seg, 'etat', samples=j - i + 1))
        i = j + 1
    return out


# ──────────────────────────────────────────────────────────────────────────────────────────────
# 5. Opérations ENSEMBLISTES — « présent dans » et compagnie
# ──────────────────────────────────────────────────────────────────────────────────────────────

def within(segments: Sequence[Segment], reference: Sequence[Segment], *,
                 strict: bool = False) -> List[Segment]:
    """Ne garde que les segments INCLUS dans l'un des segments de référence.

    ⚠ Cette opération n'appartient pas au Segmenter : dans l'outil d'origine elle est réutilisée
    **à l'export**. C'est donc une fonction ensembliste sur segments, applicable partout où l'on
    restreint un ensemble à un contexte — d'où sa place ici parmi les opérations, et non dans un
    mode de segmentation.

    Par défaut, l'ÉGALITÉ des bornes est admise (D32, décision de Fabien du 2026-12-20) : une
    sous-situation qui commence quand sa mère commence est DEDANS, comme dans le monde Médias, où le
    porteur d'une marque contient son début (`common/catalog/marks._holder`) ; sinon
    `within(X, X)` rendait ∅. La fin reste FERMÉE ici, et c'est voulu : un segment du monde Data
    finit sur son dernier échantillon (`states`, `conditional`), là où un segment des Médias finit
    où le suivant commence. `strict=True` garde le comportement d'origine (bornes strictement
    intérieures), pour qui le demande.
    """
    starts = [r['start'] for r in reference]
    ends = [r['end'] if r['end'] is not None else float('inf') for r in reference]
    out: List[Segment] = []
    for s in segments:
        end = s['end'] if s['end'] is not None else float('inf')
        for d, f in zip(starts, ends):
            inside = (s['start'] > d and end < f) if strict else (s['start'] >= d and end <= f)
            if inside:
                out.append(s)
                break
    return out


def times_within(times: Sequence[float], reference: Sequence[Segment], *,
                 strict: bool = False) -> List[bool]:
    """Masque : chaque INSTANT tombe-t-il dans l'un des segments de référence ?

    Le pendant ÉVÉNEMENT de `within()` — « les événements présents dans une situation » (le
    point laissé « à vérifier au câblage » par §11.9 : `within` opère sur des segments, un
    événement n'a qu'une borne). Rend un MASQUE et non une sélection : c'est l'appelant qui
    filtre son cadre, la fonction pure ne connaît pas les colonnes qui l'accompagnent.

    `strict` garde la convention de `within()` : bornes ADMISES par défaut (D32, 2026-12-20).
    Une fin OUVERTE de la référence contient tout instant postérieur à son début.
    """
    starts = [r['start'] for r in reference]
    ends = [r['end'] if r['end'] is not None else float('inf') for r in reference]
    out: List[bool] = []
    for t in times:
        inside = any((d < t < f) if strict else (d <= t <= f)
                     for d, f in zip(starts, ends))
        out.append(inside)
    return out


def overlapping(segments: Sequence[Segment], reference: Sequence[Segment]) -> List[Segment]:
    """Segments qui INTERSECTENT au moins un segment de référence (inclusion non exigée)."""
    out: List[Segment] = []
    for s in segments:
        end = s['end'] if s['end'] is not None else float('inf')
        for r in reference:
            ref_end = r['end'] if r['end'] is not None else float('inf')
            if s['start'] <= ref_end and end >= r['start']:
                out.append(s)
                break
    return out


def open_ones(segments: Sequence[Segment]) -> List[Segment]:
    """Segments dont la fin est inconnue — un état commencé et non refermé.

    Les compter est une VÉRIFICATION, pas une curiosité : à la fin d'un codage, des états encore
    ouverts signalent soit une session interrompue, soit un codage incomplet. Les taire reviendrait
    à livrer des durées fausses.
    """
    return [s for s in segments if s.get('end') is None]


def close(segments: Sequence[Segment], end: float) -> List[Segment]:
    """Ferme les segments ouverts à un instant donné (fin de média, fin d'observation).

    La fermeture est un ACTE EXPLICITE et tracé (`closed_at`) : une durée obtenue en refermant
    d'office n'a pas le même statut qu'une durée observée, et un traitement en aval doit pouvoir
    faire la différence.
    """
    out = []
    for s in segments:
        s = dict(s)
        if s.get('end') is None:
            s['end'] = end
            s['closed_at'] = end
        out.append(s)
    return out


# ──────────────────────────────────────────────────────────────────────────────────────────────
# 6. MARGES — ajuster les bornes d'un segment EXISTANT (temporelles, ou spatiales par colonne)
# ──────────────────────────────────────────────────────────────────────────────────────────────

def margins(segments: Sequence[Segment], before: float = 0.0, after: float = 0.0) -> List[Segment]:
    """Décale les bornes de chaque segment : `start − before`, `end + after`.

    C'est le mode « Simple » de l'outil d'origine appliqué à une SITUATION (bascule
    [Event|Situation] de l'écran, marges inf/sup) : `around()` ne sait le faire que pour une ancre
    PONCTUELLE — une situation a DEUX bornes à décaler indépendamment. Négatif = rétrécir.

    ⚠ Un segment qui s'INVERSE en rétrécissant (`start ≥ end`) est ÉCARTÉ — même geste que
    `min_duration` dans `conditional()` : la contrainte déclarée vaut filtre, pas une bizarrerie.
    ⚠ Une fin OUVERTE le reste : on ne décale pas une borne inconnue.
    L'origine d'AVANT la marge survit dans `source` — décaler des bornes ne doit pas effacer
    d'où le segment vient.
    """
    out: List[Segment] = []
    for s in segments:
        seg = dict(s)
        seg['start'] = s['start'] - before
        end = s.get('end')
        seg['end'] = OPEN_END if end is OPEN_END else end + after
        if seg['end'] is not OPEN_END and seg['end'] <= seg['start']:
            continue
        out.append(_trace(seg, 'margins', source=s.get('origin'),
                          window=f"{before:g}_{after:g}"))
    return out


def spatial_margins(segments: Sequence[Segment], times: Sequence[float],
                    abscissas: Sequence[Optional[float]],
                    before_m: float = 0.0, after_m: float = 0.0) -> List[Segment]:
    """Décale les bornes d'une DISTANCE PARCOURUE le long de la trace, pas d'une durée.

    Même généralisation que la segmentation spatiale (§9septies) : « 50 m avant l'entrée de
    zone » n'est pas un mode nouveau, c'est une marge exprimée sur l'ABSCISSE CURVILIGNE — une
    colonne (`core/geo.py::arc_length`), passée ici en séquence pour que ce module reste
    pur (ni pandas, ni géodésie).

    Les bornes rendues sont des ÉCHANTILLONS EXISTANTS de la trace — aucune valeur inventée, comme
    `at()` : pour la marge amont on prend le DERNIER échantillon dont l'abscisse est ≤ cible, pour
    la marge aval le PREMIER dont l'abscisse est ≥ cible, donc la marge rendue vaut AU MOINS la
    marge demandée. Une cible au-delà de la trace est bornée au premier/dernier échantillon
    valide : la marge s'arrête où la donnée s'arrête.

    ⚠ Fin OUVERTE : inchangée (on ne mesure pas une distance jusqu'à un instant inconnu).
    ⚠ Segment inversé après rétrécissement : écarté (cf. `margins`).
    ⚠ Les positions invalides (abscisse `None` — trou GPS) sont ignorées par la recherche.
    """
    if len(times) != len(abscissas):
        raise ValueError(f"times et abscisses de longueurs différentes "
                         f"({len(times)} ≠ {len(abscissas)})")
    ts = [t for t, a in zip(times, abscissas) if a is not None]
    ab = [a for a in abscissas if a is not None]
    if not ts:
        raise ValueError("trace sans aucune position valide : marge spatiale incalculable")

    def _abscissa_at(t: float) -> float:
        i = bisect_right(ts, t) - 1
        return ab[max(i, 0)]

    out: List[Segment] = []
    for s in segments:
        seg = dict(s)
        i = bisect_right(ab, _abscissa_at(s['start']) - before_m) - 1
        seg['start'] = ts[max(i, 0)]
        end = s.get('end')
        if end is not OPEN_END:
            j = bisect_left(ab, _abscissa_at(end) + after_m)
            seg['end'] = ts[min(j, len(ts) - 1)]
            if seg['end'] <= seg['start']:
                continue
        out.append(_trace(seg, 'spatial_margins', source=s.get('origin'),
                          window=f"{before_m:g}_{after_m:g}_m"))
    return out
