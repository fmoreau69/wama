"""Fusion de VERSIONS — N résultats ALTERNATIFS d'une même entrée, une meilleure version (2026-12-21).

D'où ça vient : le plan d'essais (`WAMA_QUALITE §10.12.1` points 6-7, marche 7 de l'ordonnanceur de
lot, `ROUTE §10.6` 4.5). Une card source tient un réglage en plusieurs valeurs (plusieurs modèles,
avec ou sans prétraitement) ; ses VARIATIONS rendent chacune une version du même travail ; la source
les fusionne en une MEILLEURE VERSION. Décision du 2026-12-09 : « combinaison et fusion ne font
qu'UN : une étape commune de fusion […] que chaque app décline par option (vote horodaté pour un
texte, union de détections pour l'Anonymizer) ». Ce module porte la part COMMUNE et pure :

1. **Écarter ce qui diverge trop** (`set_aside`) : une version dont l'isolement (la médiane de ses
   désaccords deux à deux, `result_evaluation.batch_agreement`, M6) dépasse la moyenne du lot de
   `SET_ASIDE_SIGMAS` écarts-types ne vote pas. Écarter n'est pas désactiver : la card reste active,
   son texte reste une alternative lisible. À deux versions, rien ne s'écarte — un désaccord n'y
   désigne personne, il fait un conflit.
2. **Voter un texte horodaté** (`vote_timed_text`), MOT PAR MOT — la voie du VERBATIM
   (`TRANSCRIBER_CORRECTION §8.2-8.3`), méthode connue sous le nom de ROVER. Chaque version est alignée
   sur le PIVOT (la moins isolée) mot à mot et SUR TOUT L'ENREGISTREMENT, pas passage par passage : les
   moteurs ne découpent ni ne datent pareil (segment médian de 1,5 s chez l'un, 30 s chez l'autre), et
   un appariement par le temps répète ou perd du texte. MESURÉ le 2026-12-28 sur 18 enregistrements
   à référence, trois moteurs (WER, mélanges de langues / réunions) : vote par segment 0,400 / 0,297,
   vote au mot aligné par le temps 0,399 / 0,291, aligné sur tout le texte 0,367 / 0,285 — meilleur
   moteur seul en moyenne 0,391 / 0,289. À chaque place (`_settled`) :
     • des versions y ont un mot, d'autres RIEN : le silence l'emporte s'il pèse plus, à `SILENCE_WEIGHT`
       par version — les moteurs se trompent par oubli, presque jamais par ajout ;
     • un mot y est : celui de la MAJORITÉ stricte de celles qui ont parlé, écrit comme la moins isolée
       qui l'a ; sans majorité, celui de la moins isolée qui a parlé (le pivot, s'il a parlé).
   À deux versions, rien ne départage : le résultat est toujours celui du pivot.
   Le découpage du pivot fait les PASSAGES ; ce qu'il n'a pas entendu et que d'autres ont entendu en
   fait d'autres. Un passage plus long que `LONG_PASSAGE` se RECOUPE là où une version mieux découpée
   change de segment (`_recut`) : un moteur qui écrit par fenêtres de 30 s, pivot, rendait une réunion de
   20 min en 41 blocs, illisibles à corriger. Prendre pour pivot la version la mieux découpée coûtait en
   qualité (WER 0,3215 → 0,329) ; recouper ne change aucun mot du vote. Statuts (`WAMA_QUALITE §10.12.1` point 7, les couleurs de la forme visée) :
     • `agree` (vert) — toutes les versions disent les MÊMES MOTS (un verbatim ne tait aucun mot qui
       diffère : la tolérance de 15 % du vote par segment cachait un mot sur sept) ;
     • `resolved` (orange) — des désaccords, tous tranchés par une MAJORITÉ stricte ;
     • `conflict` (rouge) — au moins une place sans majorité ;
     • `untranscribed` (noir) — une version a entendu ce que la majorité n'a pas transcrit : pas faux,
       non transcrit ; la meilleure version n'en garde rien, ce qui a été entendu reste proposé.
   ⚠ Un passage peut être COMPOSÉ (`composed`) : chacun de ses mots a été entendu, mais aucune version
   n'a dit la phrase telle quelle. Chaque passage porte ses ALTERNATIVES (texte + versions qui le
   soutiennent) : l'étape commune de fusion en fait des propositions (`fusion_process`,
   `text_proposals`, source `variation`).
3. **L'ACCORD, établi mot à mot** (`agreement`, décision de Fabien du 2026-12-21) — distinct du statut :
   le statut dit comment le vote a TRANCHÉ, le niveau dit à quel point les versions DIFFÈRENT. Chaque
   mot du texte retenu compte les versions qui l'ont aussi (alignement des mots, `difflib`, sur le
   découpage commun `text_metrics.comparable_words`) ; le passage en tire son niveau, les noms de
   `divergence.SEUILS` (l'échelle de sévérité d'une piste, trois repères) :
     • `accord` (vert) — toutes disent les MÊMES MOTS, casse et ponctuation ignorées (la règle du WER) ;
       `exact` le dit à l'identique, casse et ponctuation comprises : la NUANCE du vert, qui ne sert
       qu'au verbatim exact (un micro-écart n'est pas un désaccord d'écoute) ;
     • `attention` (orange) — des mots diffèrent, le désaccord moyen reste sous le 2ᵉ seuil ;
     • `divergence` (rouge) — au-delà ;
     • aucun niveau — rien de retenu là (non transcrit) : hors de l'échelle.
   Un mot : `accord` si toutes l'ont, `attention` si une majorité, `divergence` sinon.
   Quand la LANGUE est donnée (2026-12-28), un écart fait de seules hésitations, répétitions ou
   ponctuation (`error_nature.only_minor`, la règle des propositions) reste un `accord`, non `exact` :
   le vert clair. Le vote et ses passages rangés ne la donnent pas ; ce qu'on MONTRE, si.
4. **Le montrer sur le découpage de l'UTILISATEUR** (`projected`, 2026-12-28) : les passages du vote
   sont ceux d'un moteur ; la personne corrige des phrases qu'elle a scindées, fusionnées, réécrites.
   L'analyse rangée est relue sur ces phrases-là, sans rejouer la fusion.

Ce module ne dit JAMAIS qu'une version est juste : il dit où elles s'accordent (même précaution que
`divergence.py`). Il ne lit aucune base ; il reçoit des listes de segments `{start_time, end_time,
text, …}` et rend des dictionnaires.
"""
from __future__ import annotations

import difflib
import re
import statistics
from collections import Counter
from dataclasses import dataclass
from typing import Optional

from wama.common.services.divergence import SEUILS, _facing_index, divergence_texte
from wama.common.services.error_nature import contradicted, minor_words, only_minor
from wama.common.services.text_metrics import comparable_words

#: Au-delà de tant d'écarts-types au-dessus de l'isolement moyen, une version ne vote pas. MESURÉ le
#: 2026-12-21 sur les 34 lots réels du Transcriber où au moins trois cards lisent la même entrée, contre
#: le WER de leur référence : 2,0 est le plus petit seuil qui n'écarte AUCUNE version de la meilleure
#: moitié (22 écartées dans 19 lots, toutes de la moins bonne moitié, 14 la pire de leur lot) ; 1,5 en
#: écartait une, 1,0 quatre. Écart-type de POPULATION : un écart de 2 n'est atteignable qu'à partir de
#: six versions (le maximum vaut √(n−1)).
SET_ASIDE_SIGMAS = 2.0

AGREE, RESOLVED, CONFLICT, UNTRANSCRIBED = 'agree', 'resolved', 'conflict', 'untranscribed'
STATUSES = (AGREE, RESOLVED, CONFLICT, UNTRANSCRIBED)

#: Ce que pèse, contre un mot entendu, une version qui n'a RIEN à cette place. MESURÉ le 2026-12-28 (WER
#: de la fusion, 15 mélanges de langues / 3 réunions) : sans effet à trois versions ; de quatre à quatorze,
#: 1 → 0,369 / 0,277, 0,7 → 0,359 / 0,269, 0,5 → 0,363 / 0,264, 0,2 → 0,374 / 0,267. À 0,5 et moins, deux
#: silences sur trois ne suffisent plus et trois versions y perdent (0,287 → 0,319).
SILENCE_WEIGHT = 0.7

#: Au-delà de tant de secondes, un passage se recoupe ; aucune part n'en ouvre une autre avant tant de
#: secondes. MESURÉ le 2026-12-28 (18 enregistrements) : Whisper et Canary découpent leurs mélanges en
#: segments de 4 à 7 s (médiane), rarement plus de 15 ; Qwen3-ASR écrit toujours par fenêtres de 30 s.
LONG_PASSAGE, SHORT_PART = 15.0, 5.0

#: Les NIVEAUX d'accord, du plus bénin au plus grave — les noms de `divergence.SEUILS`, un seul
#: vocabulaire pour la bande d'accord d'un lot et la piste d'accord d'une meilleure version.
LEVELS = tuple(name for _bound, name in SEUILS)
AGREEMENT, ATTENTION, DIVERGENCE = LEVELS


def set_aside(isolations: dict, k: float = SET_ASIDE_SIGMAS) -> set:
    """Les versions qui ne votent pas : `{nom: isolement}` → les noms dont l'isolement dépasse la
    moyenne de plus de `k` écarts-types (de population). Un isolement inconnu (`None`) ne compte pas ;
    moins de trois isolements connus, ou tous égaux : personne."""
    known = {name: float(value) for name, value in isolations.items() if value is not None}
    if len(known) < 3:
        return set()
    mean, spread = statistics.mean(known.values()), statistics.pstdev(known.values())
    if not spread:
        return set()
    return {name for name, value in known.items() if (value - mean) / spread > k}


def _span(segment) -> tuple:
    return float(segment.get('start_time') or 0), float(segment.get('end_time') or 0)


#: Un mot comparable là où il est écrit — le découpage de `text_metrics.comparable_words` (apostrophe et
#: soulignement séparent), dont on garde ici la PLACE dans le texte.
_WORD = re.compile(r'[^\W_]+')


@dataclass(eq=False)
class _Token:
    """Un mot d'une version : comparable (`word`) et tel qu'écrit (`shown`, sa ponctuation avec lui)."""
    word: str
    shown: str
    glued: bool                     # collé au mot précédent dans son texte (« c'|est », « peux-|tu »)
    version: str
    segment: Optional[dict]
    place: int                      # son rang dans sa version
    timed: Optional[dict] = None    # le mot horodaté qui le porte…
    part: tuple = (0, 1)            # … et sa part de ce mot (rang, nombre)


def _tokens(text: str, version: str = '', segment: dict = None, first: int = 0) -> list:
    """Les mots de `text`, avec l'horodatage de ceux de `segment` quand ils redonnent son texte."""
    text = text or ''
    found = list(_WORD.finditer(text))
    cuts, glued = [0], [False]
    for left, right in zip(found, found[1:]):
        between = text[left.end():right.start()]
        spaces = [k for k, char in enumerate(between) if char.isspace()]
        # La ponctuation suit son mot, sauf celle qui ouvre le suivant (« ( ») ; sans blanc, collés.
        cuts.append(left.end() + spaces[-1] + 1 if spaces else right.start())
        glued.append(not spaces)
    cuts.append(len(text))
    tokens = [_Token(match.group().lower(), ' '.join(text[cuts[k]:cuts[k + 1]].split()), glued[k],
                     version, segment, first + k) for k, match in enumerate(found)]
    timed = (segment or {}).get('words')
    if isinstance(timed, list) and timed and all(isinstance(word, dict) for word in timed):
        own = [comparable_words(str(word.get('word') or '')) for word in timed]
        if [word for words in own for word in words] == [token.word for token in tokens]:
            at = 0
            for word, words in zip(timed, own):
                for rank in range(len(words)):
                    tokens[at].timed, tokens[at].part = word, (rank, len(words))
                    at += 1
    return tokens


def _written(tokens: list) -> str:
    """Le texte de `tokens`, qui peuvent venir de plusieurs versions : une espace entre deux mots, sauf
    collés dans leur texte, ou après une apostrophe."""
    text, previous = '', None
    for token in tokens:
        together = previous is not None and (
            (token.glued and token.version == previous.version and token.place == previous.place + 1)
            or previous.shown.endswith(("'", '’')))
        text += token.shown if previous is None or together else f' {token.shown}'
        previous = token
    return text


def _slots(runs: dict, order: list, apart: set = frozenset()) -> list:
    """Les PLACES du vote, dans l'ordre du texte : `[{version: mot}]` — une version absente d'une place
    n'y a rien entendu. Chaque version est alignée sur la première de l'ordre qui parle ; ce que celle-ci
    n'a pas est aligné de même entre les autres. `apart` : les segments (`id`) que le pivot n'a pas
    entendus — leurs mots ne prennent jamais la place d'un AUTRE mot de lui, dit ailleurs dans le temps."""
    from rapidfuzz.distance import Levenshtein
    base = next((name for name in order if runs.get(name)), None)
    if base is None:
        return []
    own = [token.word for token in runs[base]]
    held, gaps = [{base: token} for token in runs[base]], [{} for _ in range(len(own) + 1)]
    for name in order:
        tokens = runs.get(name)
        if name == base or not tokens:
            continue
        for op in Levenshtein.opcodes(own, [token.word for token in tokens]):
            said = tokens[op.dest_start:op.dest_end]
            if op.tag == 'insert':
                gaps[op.src_start].setdefault(name, []).extend(said)
            else:                                   # `equal`, `replace` ; un `delete` n'a rien dit
                for shift, token in enumerate(said):
                    if op.tag == 'replace' and id(token.segment) in apart:
                        gaps[op.src_start + shift].setdefault(name, []).append(token)
                    else:
                        held[op.src_start + shift][name] = token
    out = []
    for at, gap in enumerate(gaps):
        out += _slots(gap, order)
        if at < len(held):
            out.append(held[at])
    return out


def _settled(slot: dict, order: list) -> tuple:
    """`(mot retenu ou None, tranché ?)` d'une place — la règle de l'en-tête, point 2. Tranché : une majorité
    stricte de TOUTES les versions y dit ce mot, ou n'y dit rien."""
    voters, heard = len(order), len(slot)
    silent = voters - heard
    word, support = Counter(token.word for token in slot.values()).most_common(1)[0]
    if 2 * support > voters:
        return next(slot[name] for name in order if name in slot and slot[name].word == word), True
    if voters == 2:
        return slot.get(order[0]), False
    if SILENCE_WEIGHT * silent > heard:
        return None, True
    if 2 * support <= heard:
        word = next(slot[name].word for name in order if name in slot)
    return next(slot[name] for name in order if name in slot and slot[name].word == word), False


def _clock(token: _Token, slot: dict, order: list) -> Optional[_Token]:
    """Qui donne son TEMPS à un mot retenu : la version qui l'écrit, sinon la première qui l'a dit à la même
    place avec un horodatage — un moteur sans mots horodatés écrit, un autre dit quand."""
    said = (token, *(slot[name] for name in order if name in slot and slot[name].word == token.word))
    return next((other for other in said if other.timed and other.timed.get('start') is not None), None)


def _voted(slots: list, order: list) -> tuple:
    """Le vote d'UN passage, fait de ses places : `(résultat, [(mot retenu, le mot qui donne son temps ou
    None)], {version: son texte})`."""
    runs = {name: [(slot[name], slot) for slot in slots if name in slot] for name in order}
    words = {name: [token.word for token, _slot in run] for name, run in runs.items()}
    texts = {name: _written([token for token, _slot in run]) for name, run in runs.items()}
    decided = [_settled(slot, order) for slot in slots]
    picked = [(token, slot) for (token, _sure), slot in zip(decided, slots) if token is not None]
    kept = [token.word for token, _slot in picked]
    roles = [name for name in order if words[name] == kept]
    if roles:
        picked = runs[roles[0]]                 # elle a dit ces mots-là : son écriture entière
    chosen, others = _written([token for token, _slot in picked]), {}
    for name in order:
        if name not in roles:
            others.setdefault(tuple(words[name]), (texts[name], []))[1].append(name)
    sure = all(done for _token, done in decided)
    if not chosen:
        status = UNTRANSCRIBED if sure else CONFLICT
    elif not others:
        status = AGREE
    else:
        status = RESOLVED if sure else CONFLICT
    return {'status': status, 'text': chosen, 'roles': roles,
            'composed': bool(kept) and not roles,
            'alternatives': [{'text': text, 'roles': names} for text, names in others.values()]}, [
                (token, _clock(token, slot, order)) for token, slot in picked], texts


def vote(texts: dict, order: list) -> dict:
    """Le vote d'UN passage sans temps : `{nom: texte}` (texte vide = la version n'a rien entendu là) et
    l'ordre des versions (la moins isolée d'abord). Rend `{status, text, roles, composed, alternatives}` —
    `roles` : les versions qui disent le texte retenu ; `composed` : aucune ne l'a dit tel quel ;
    `alternatives` : `[{text, roles}]`, ce que les autres ont dit."""
    order = [name for name in order if name in texts]
    return _voted(_slots({name: _tokens(texts[name], name) for name in order}, order), order)[0]


def _unheard(pivot: list, tokens: list, facing) -> set:
    """Les segments (`id`) d'une version que le pivot n'a PAS entendus : aucun vis-à-vis dans le TEMPS, et
    moins de la moitié de leurs mots alignés sur les siens — les horodatages de deux moteurs dérivent, le
    temps seul dirait « rien en face » de paroles que le pivot a."""
    from rapidfuzz.distance import Levenshtein
    said, shared, segments = Counter(), Counter(), {}
    for token in tokens:
        said[id(token.segment)] += 1
        segments[id(token.segment)] = token.segment
    for op in Levenshtein.opcodes([token.word for token in pivot], [token.word for token in tokens]):
        if op.tag == 'equal':
            shared.update(id(token.segment) for token in tokens[op.dest_start:op.dest_end])
    return {key for key, segment in segments.items()
            if 2 * shared[key] < said[key] and not facing(segment)}


def _passages(versions: dict, order: list) -> list:
    """Les passages du vote : `[(gabarit, [places])]`, dans l'ordre du temps. Le gabarit est le segment
    qui donne au passage ses bornes et ses autres champs (orateur…) : celui du pivot, ou, pour ce que le
    pivot n'a pas entendu (`_unheard`), celui de la moins isolée qui l'a dit."""
    pivot, runs, apart = order[0], {}, set()
    facing = _facing_index(versions[pivot])
    for name in order:
        runs[name] = []
        for segment in sorted(versions[name], key=_span):
            runs[name] += _tokens(segment.get('text'), name, segment, len(runs[name]))
        if name != pivot:
            apart |= _unheard(runs[pivot], runs[name], facing)
    slots = _slots(runs, order, apart)
    # Un mot que le pivot n'a pas suit ce qui le précède : le passage du pivot (le premier, au début), ou
    # celui que des mots inouïs de lui ont ouvert — un autre moteur peut les tenir dans un long segment.
    template = next((slot[pivot].segment for slot in slots if pivot in slot), None)
    out = {}
    for slot in slots:
        if pivot in slot:
            template = slot[pivot].segment
        else:
            template = next((slot[name].segment for name in order
                             if name in slot and id(slot[name].segment) in apart), template)
        if template is None:                        # le pivot n'a rien dit du tout
            template = next(slot[name].segment for name in order if name in slot)
        out.setdefault(id(template), (template, []))[1].append(slot)
    recut = [part for template, own in out.values() for part in _recut(template, own, order)]
    return sorted(recut, key=lambda pair: _span(pair[0]))


def _recut(template: dict, slots: list, order: list) -> list:
    """Un passage trop long, recoupé là où la moins isolée des versions mieux découpées change de segment :
    `[(gabarit, [places])]`, les mêmes places dans le même ordre. Chaque part garde les champs du gabarit
    (orateur…), sauf ceux de son texte. Sans version mieux découpée, le passage reste entier."""
    start, end = _span(template)
    if end - start <= LONG_PASSAGE:
        return [(template, slots)]

    def finer(name) -> bool:
        spans = {id(slot[name].segment): _span(slot[name].segment) for slot in slots if name in slot}
        return len(spans) > 1 and statistics.median(b - a for a, b in spans.values()) <= LONG_PASSAGE

    guide = next((name for name in order if finer(name)), None)
    if guide is None:
        return [(template, slots)]
    parts, current = [(start, [])], None
    for slot in slots:
        if guide in slot and slot[guide].segment is not current:
            current = slot[guide].segment
            at = _span(current)[0]
            if parts[-1][1] and parts[-1][0] + SHORT_PART <= at < end:
                parts.append((at, []))
        parts[-1][1].append(slot)
    if len(parts) == 1:
        return [(template, slots)]
    fields = {key: value for key, value in template.items() if key not in TEXT_FIELDS}
    ends = [at for at, _own in parts[1:]] + [end]
    return [({**fields, 'text': '', 'start_time': at, 'end_time': until}, own)
            for (at, own), until in zip(parts, ends)]


def _matched(chosen: list, other: list) -> set:
    """Les rangs des mots de `chosen` que `other` a aussi, À LEUR PLACE (blocs communs de l'alignement)."""
    found = set()
    for block in difflib.SequenceMatcher(None, chosen, other, autojunk=False).get_matching_blocks():
        found.update(range(block.a, block.a + block.size))
    return found


def word_level(support: int, voters: int):
    """Le niveau d'un mot que `support` versions sur `voters` ont : toutes, une majorité, moins."""
    if voters and support >= voters:
        return AGREEMENT
    return ATTENTION if 2 * support > voters else DIVERGENCE


def _word_marks(tokens: list, agreed: list, timed) -> list:
    """Les mots du texte retenu et leur accord (`agreed` : `(soutien, niveau, identique)` de chacun). Avec
    ses mots HORODATÉS (`{word, start, end, …}`) quand ils redonnent exactement ses mots comparables — un
    mot qui en couvre plusieurs (« aujourd'hui ») prend l'accord le plus bas des siens ; sinon les mots
    comparables, sans temps."""
    marks, at = [], 0
    for word in timed or ():
        if not isinstance(word, dict):
            marks = []
            break
        own = comparable_words(str(word.get('word') or ''))
        if not own:
            continue
        if tokens[at:at + len(own)] != own:
            marks = []
            break
        support, levels, same = zip(*agreed[at:at + len(own)])
        marks.append({'word': word.get('word'), 'start': word.get('start'), 'end': word.get('end'),
                      'support': min(support), 'level': max(levels, key=LEVELS.index), 'exact': all(same)})
        at += len(own)
    if marks and at == len(tokens):
        return marks
    return [{'word': token, 'support': support, 'level': level, 'exact': same}
            for token, (support, level, same) in zip(tokens, agreed)]


def agreement(texts: dict, chosen: str, timed=None, language=None) -> dict:
    """L'ACCORD des versions sur le texte retenu d'un passage, établi MOT À MOT (en-tête, point 3).

    `texts` : `{nom: texte}` des versions qui votent (vide = rien entendu là) ; `chosen` : le texte
    retenu ; `timed` : ses mots horodatés, s'il en a ; `language` : donnée, un petit écart reste un accord.
    Rend `{'level', 'exact', 'divergence', 'words'}` — `divergence` : le désaccord moyen du texte retenu
    avec chaque version (`divergence_texte`, 0..1) ; `words` : `[{word, support, level, exact[, start, end]}]`."""
    found, tokens, agreed = _agreed(texts, chosen, language)
    return {**found, 'words': _word_marks(tokens, agreed, timed)}


def _agreed(texts: dict, chosen: str, language) -> tuple:
    """`({level, exact, divergence}, mots comparables retenus, [(soutien, niveau, identique)] de chacun)`."""
    tokens, voters = comparable_words(chosen or ''), len(texts)
    if not tokens or not voters:
        return {'level': None, 'exact': False, 'divergence': None}, [], []
    support, heard = [0] * len(tokens), []
    for text in texts.values():
        words = comparable_words(text or '')
        heard.append((words, set(_matched(tokens, words))))
        for rank in heard[-1][1]:
            support[rank] += 1
    if len({tuple(comparable_words(text or '')) for text in texts.values()}) == 1:
        level, spread = AGREEMENT, 0.0
    else:
        spread = round(statistics.mean(divergence_texte(chosen, text or '') for text in texts.values()), 4)
        # Des mots diffèrent : le passage n'est jamais « en accord », même sous le premier seuil — sauf,
        # la langue connue, quand ce ne sont que des petits écarts.
        level = next(name for bound, name in SEUILS if spread < bound)
        level = ATTENTION if level == AGREEMENT else level
        if language and all(only_minor(chosen, text or '', language) for text in texts.values()):
            level = AGREEMENT
    exact = level == AGREEMENT and len({' '.join((text or '').split()) for text in texts.values()}) == 1
    minor = minor_words(tokens, language) if language and level != AGREEMENT else set()
    small = {at for at, count in enumerate(support)
             if language and count < voters and (level == AGREEMENT or at in minor)}
    if small and level != AGREEMENT:
        for words, matched in heard:
            other = contradicted(tokens, words, language)
            # « très très » contre « pas très » : les deux alignements ne visent pas la même des deux fois.
            twins = {tokens[at] for at in other & matched}
            small -= other | {at for at in small if at not in matched and tokens[at] in twins}
    agreed = []
    for at, count in enumerate(support):
        own = AGREEMENT if at in small else word_level(count, voters)
        agreed.append((count, own, count >= voters))
    return {'level': level, 'exact': exact, 'divergence': spread}, tokens, agreed


def _cuts(own: list, other: list) -> list:
    """Où couper `other` pour suivre une coupe d'`own` : à chaque rang de mot d'`own` (et à sa fin), le rang
    correspondant dans `other`. Ce qu'`other` a de plus reste avec le mot qui le précède."""
    from rapidfuzz.distance import Levenshtein
    cuts = [0] * (len(own) + 1)
    for op in Levenshtein.opcodes([t.word for t in own], [t.word for t in other]):
        for shift in range(op.src_end - op.src_start):
            cuts[op.src_start + shift] = op.dest_start + (0 if op.tag == 'delete' else shift)
    cuts[0], cuts[-1] = 0, len(other)
    return cuts


def projected(passages: list, segments: list, language=None, *, version: bool = False) -> list:
    """L'accord des versions relu sur `segments` (`[{start_time, end_time, text}]`, ce que la personne voit
    et corrige) au lieu des passages du vote (en-tête, point 4). `passages` : ceux de l'analyse rangée.

    Les mots des segments sont alignés sur ceux de la meilleure version ; chaque mot retenu revient au
    segment où il se lit, et le texte de CHAQUE version est coupé aux mêmes endroits — l'accord d'un segment
    est alors celui de tout passage (`agreement`), sur ces textes. Un mot que la personne a écrit n'a pas de
    niveau : aucune version ne l'a dit. Un segment garde le sien pendant qu'on le corrige (il se lit sur ce
    que les versions ont dit, pas sur la correction).

    `version` (2026-12-30) : `segments` est une AUTRE version (ou la référence), mise en face du texte retenu —
    ses mots à elle sont ce qu'on y cherche. Un mot à la place d'un mot retenu en porte le niveau ; un mot
    que le texte retenu n'a pas est à vérifier, ou un petit écart (`minor_words`).

    Rend, dans l'ordre du temps, une entrée par segment — `{start_time, end_time, text, status, composed,
    level, exact, divergence, words, segment, places}`, `segment` son rang et `places` ses mots alignés,
    `[[début, fin, niveau, identique]]` en caractères de son texte —, et les passages NON TRANSCRITS que
    n'occupe aucun segment écrit par la personne seule (`segment` None)."""
    from rapidfuzz.distance import Levenshtein
    runs = [_tokens(passage.get('text')) for passage in passages]
    fused = [(rank, at) for rank, run in enumerate(runs) for at in range(len(run))]
    written = [(rank, match) for rank, segment in enumerate(segments)
               for match in _WORD.finditer(segment.get('text') or '')]
    holder, twins, stands = [None] * len(fused), {}, {}
    for op in Levenshtein.opcodes([runs[rank][at].word for rank, at in fused],
                                  [match.group().lower() for _rank, match in written]):
        if op.tag == 'insert':
            continue
        for shift in range(op.src_end - op.src_start):
            if op.tag != 'delete':
                holder[op.src_start + shift] = written[op.dest_start + shift][0]
                stands[op.dest_start + shift] = op.src_start + shift
            if op.tag == 'equal':
                twins[op.dest_start + shift] = op.src_start + shift
    # Un mot retiré par la personne reste avec ce qui le précède (au début : avec ce qui le suit).
    last = next((held for held in holder if held is not None), None)
    shares = [[] for _ in segments]
    for place, held in enumerate(holder):
        last = held if held is not None else last
        if last is not None:
            shares[last].append(place)

    marks, cut = {}, {}

    def said_by(rank: int) -> list:
        """`[(mots, coupes, versions)]` de chaque texte dit dans ce passage."""
        if rank not in cut:
            passage = passages[rank]
            texts = [(passage.get('text'), passage.get('roles') or [])] + [
                (other.get('text'), other.get('roles') or []) for other in passage.get('alternatives') or ()]
            cut[rank] = [(tokens, _cuts(runs[rank], tokens), names)
                         for tokens, names in ((_tokens(text), names) for text, names in texts) if names]
        return cut[rank]

    def timed_of(rank: int, low: int, high: int) -> list:
        at, found = 0, []
        for word in passages[rank].get('words') or ():
            size = len(comparable_words(str(word.get('word') or '')))
            if low <= at and at + size <= high and size and word.get('start') is not None:
                found.append(word)
            at += size
        return found

    # Les segments dont aucune version n'a dit un seul mot : la personne y a écrit elle-même.
    heard = {written[place][0] for place in twins}
    out, silent = [], []
    for rank, (segment, share) in enumerate(zip(segments, shares)):
        texts, chosen, timed, spans = {}, [], [], {}
        for place in share:
            passage, at = fused[place]
            low, _high = spans.get(passage, (at, at))
            spans[passage] = (low, at + 1)
        for passage, (low, high) in spans.items():
            chosen.append(_written(runs[passage][low:high]))
            timed += timed_of(passage, low, high)
            for tokens, cuts, names in said_by(passage):
                piece = _written(tokens[cuts[low]:cuts[high]])
                for name in names:
                    texts[name] = f"{texts.get(name, '')} {piece}".strip()
        found, tokens, agreed = _agreed(texts, ' '.join(chosen), language)
        if rank not in heard:
            silent.append(_span(segment))
        out.append({
            'start_time': segment.get('start_time') or 0, 'end_time': segment.get('end_time') or 0,
            'text': segment.get('text') or '',
            'status': max((passages[p].get('status') for p in spans if passages[p].get('status') in STATUSES),
                          key=STATUSES.index, default=None),
            'composed': any(passages[p].get('composed') for p in spans), **found,
            'words': _word_marks(tokens, agreed, timed if len(tokens) == len(share) else None),
            'segment': rank, 'places': []})
        marks[rank] = (share[0] if share else 0, agreed if len(agreed) == len(share) else [])
    said = {}
    for place, (rank, match) in enumerate(written):
        first, agreed = marks[rank]
        at = (stands if version else twins).get(place, -1) - first
        if 0 <= at < len(agreed):
            _support, level, same = agreed[at]
            out[rank]['places'].append([match.start(), match.end(), level, same and place in twins])
        elif version and place not in stands:
            own = said.setdefault(rank, [p for p, (r, _match) in enumerate(written) if r == rank])
            small = minor_words([written[p][1].group().lower() for p in own], language) if language else ()
            out[rank]['places'].append([match.start(), match.end(),
                                        AGREEMENT if own.index(place) in small else ATTENTION, False])
    for passage, run in zip(passages, runs):
        start, end = _span(passage)
        if not run and not any(a < end and b > start for a, b in silent):
            out.append({**passage, 'segment': None, 'places': []})
    return sorted(out, key=_span)


#: Les champs d'un segment qui décrivent SON texte (minutage des mots, confiance du moteur) : ils ne
#: suivent pas un texte venu d'une autre version — ils viennent alors de la version qui l'a dit.
TEXT_FIELDS = ('words', 'confidence')


def _timed_words(kept: list) -> Optional[list]:
    """Les mots retenus avec leur temps (`_clock`) ; None dès qu'un mot n'en a pas. Un mot horodaté dont une
    part seulement est retenue garde son temps et n'écrit que sa part ; les temps ne reculent jamais d'un
    mot au suivant, même venus de deux versions."""
    if not kept or any(clock is None for _token, clock in kept):
        return None
    out, at, reached = [], 0, None
    while at < len(kept):
        timed, size = kept[at][1].timed, 1
        while at + size < len(kept) and kept[at + size][1].timed is timed:
            size += 1
        shown = _written([token for token, _clock_ in kept[at:at + size]])
        word = timed if shown == str(timed.get('word') or '').strip() else {**timed, 'word': shown}
        start = word['start']
        if reached is not None and start < reached:
            word = {**word, 'start': reached, 'end': max(word.get('end') or reached, reached)}
        reached = word['start']
        out.append(word)
        at += size
    return out


def _fused_segment(template: dict, text: str, kept: list) -> dict:
    """Le segment de la meilleure version quand son texte n'est pas celui de son gabarit : les champs du
    texte viennent des versions qui l'ont dit — les mots horodatés de chacun, la confiance si un seul
    segment l'a dit en entier."""
    segment = {key: value for key, value in template.items() if key not in TEXT_FIELDS}
    segment['text'] = text
    words, sources = _timed_words(kept), {id(token.segment): token.segment for token, _clock_ in kept}
    if words:
        segment['words'] = words
    if len(sources) == 1:
        confidence = next(iter(sources.values())).get('confidence')
        if confidence is not None:
            segment['confidence'] = confidence
    return segment


def vote_timed_text(versions: dict, order: list = None) -> dict:
    """La meilleure version d'un texte horodaté. `versions` : `{nom: [segments]}` des versions qui
    votent ; `order` : leurs noms, la moins isolée d'abord (le PIVOT, dont le découpage fait les
    passages) — par défaut l'ordre de `versions`.

    Rend `{'pivot', 'versions', 'passages': [{start_time, end_time, status, text, roles, composed,
    alternatives, level, exact, divergence, words}], 'segments': [segments de la meilleure version],
    'text', 'counts': {statut: n}, 'seconds': {statut: durée}, 'levels': {niveau: n}}` — la FORME
    COMMUNE d'une analyse de fusion d'un texte horodaté (`WAMA_QUALITE §10.12.1` point 7). Un passage
    retenu vide ne fait pas de segment ; un segment garde les champs de son gabarit (orateur…), et ceux
    de son texte (`TEXT_FIELDS`) viennent des versions qui l'ont dit (`_fused_segment`)."""
    order = [name for name in (order or list(versions)) if name in versions]
    if not order:
        return {'pivot': '', 'versions': [], 'passages': [], 'segments': [], 'text': '',
                'counts': {s: 0 for s in STATUSES}, 'seconds': {s: 0.0 for s in STATUSES},
                'levels': {level: 0 for level in LEVELS}}
    passages, segments = [], []
    counts, seconds = {s: 0 for s in STATUSES}, {s: 0.0 for s in STATUSES}
    levels = {level: 0 for level in LEVELS}
    for template, slots in _passages(versions, order):
        result, kept, texts = _voted(slots, order)
        start, end = _span(template)
        counts[result['status']] += 1
        seconds[result['status']] += max(0.0, end - start)
        segment = None
        if result['text']:
            own = ' '.join((template.get('text') or '').split())
            segment = (dict(template, text=own) if result['text'] == own and template.get('words')
                       else _fused_segment(template, result['text'], kept))
            segments.append(dict(segment, start_time=start, end_time=end))
        found = agreement(texts, result['text'], (segment or {}).get('words'))
        if found['level']:
            levels[found['level']] += 1
        passages.append({'start_time': start, 'end_time': end, **result, **found})
    return {'pivot': order[0], 'versions': order, 'passages': passages, 'segments': segments,
            'text': ' '.join(s['text'] for s in segments).strip(), 'counts': counts,
            'seconds': {s: round(v, 3) for s, v in seconds.items()}, 'levels': levels}
