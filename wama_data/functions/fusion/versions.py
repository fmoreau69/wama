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
2. **Voter un texte horodaté** (`vote_timed_text`), passage par passage — la voie du VERBATIM
   (`TRANSCRIBER_CORRECTION §8.2-8.3`), méthode connue sous le nom de ROVER, ici au grain du
   segment : le découpage du PIVOT (la version la moins isolée) fait les passages ; ce que lui n'a pas
   entendu et que d'autres ont entendu en fait d'autres. En face de chaque passage, le texte de chaque
   version (`divergence._facing_index`, appariement sur le TEMPS) ; les textes en accord
   (`divergence_texte` sous le premier seuil de `divergence.SEUILS`) font un groupe. Statuts
   (`WAMA_QUALITE §10.12.1` point 7, les couleurs de la forme visée) :
     • `agree` (vert) — toutes les versions disent la même chose ;
     • `resolved` (orange) — un désaccord, tranché par une MAJORITÉ stricte ;
     • `conflict` (rouge) — aucune majorité : le pivot est gardé, les autres restent proposés ;
     • `untranscribed` (noir) — une version a entendu ce que la majorité n'a pas transcrit : pas faux,
       non transcrit ; la meilleure version n'en garde rien, ce qui a été entendu reste proposé.
   Chaque passage porte ses ALTERNATIVES (texte + versions qui le soutiennent) : l'étape commune de
   fusion en fait des propositions (`fusion_process`, `text_proposals`, source `variation`).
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

Ce module ne dit JAMAIS qu'une version est juste : il dit où elles s'accordent (même précaution que
`divergence.py`). Il ne lit aucune base ; il reçoit des listes de segments `{start_time, end_time,
text, …}` et rend des dictionnaires.
"""
from __future__ import annotations

import difflib
import statistics

from wama.common.services.divergence import SEUILS, _facing_index, divergence_texte
from wama.common.services.text_metrics import comparable_words

#: Au-delà de tant d'écarts-types au-dessus de l'isolement moyen, une version ne vote pas. MESURÉ le
#: 2026-12-21 sur les 34 lots réels du Transcriber où au moins trois cards lisent la même entrée, contre
#: le WER de leur référence : 2,0 est le plus petit seuil qui n'écarte AUCUNE version de la meilleure
#: moitié (22 écartées dans 19 lots, toutes de la moins bonne moitié, 14 la pire de leur lot) ; 1,5 en
#: écartait une, 1,0 quatre. Écart-type de POPULATION : un écart de 2 n'est atteignable qu'à partir de
#: six versions (le maximum vaut √(n−1)).
SET_ASIDE_SIGMAS = 2.0

#: Deux textes d'un même passage sont « en accord » sous ce désaccord — le premier seuil de lecture de
#: la divergence (`divergence.SEUILS`, « accord »), le même qui colore la bande d'accord.
AGREE_BELOW = SEUILS[0][0]

AGREE, RESOLVED, CONFLICT, UNTRANSCRIBED = 'agree', 'resolved', 'conflict', 'untranscribed'
STATUSES = (AGREE, RESOLVED, CONFLICT, UNTRANSCRIBED)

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


def _text(segments) -> str:
    return ' '.join((s.get('text') or '').strip() for s in segments).strip()


def _passages(versions: dict, order: list) -> list:
    """Les passages du vote : `[(gabarit, {nom: [segments]})]`, dans l'ordre du temps. Le gabarit est
    le segment qui donne au passage ses bornes et ses autres champs (orateur…) : celui du pivot, ou,
    pour ce que le pivot n'a pas entendu, le premier segment de la grappe."""
    pivot, others = order[0], order[1:]
    facing = {name: _facing_index(versions[name]) for name in others}
    used = {name: set() for name in others}
    out = []
    for segment in versions[pivot]:
        members = {pivot: [segment]}
        for name in others:
            found = facing[name](segment)
            members[name] = found
            used[name].update(id(s) for s in found)
        out.append((segment, members))
    # Ce que le pivot n'a pas entendu : les segments restés sans vis-à-vis, en grappes qui se recouvrent.
    left = sorted(((s, name) for name in others for s in versions[name] if id(s) not in used[name]),
                  key=lambda pair: _span(pair[0]))
    cluster, start, end = [], 0.0, 0.0
    for segment, name in left + [(None, None)]:
        # Deux segments laissés par le pivot font une même grappe dès qu'ils se chevauchent.
        if segment is not None and cluster and _span(segment)[0] < end:
            cluster.append((segment, name))
            end = max(end, _span(segment)[1])
            continue
        if cluster:
            template = dict(cluster[0][0], start_time=start, end_time=end)
            members = {pivot: []}
            for seg, owner in cluster:
                members.setdefault(owner, []).append(seg)
            out.append((template, members))
        if segment is not None:
            cluster, (start, end) = [(segment, name)], _span(segment)
    out.sort(key=lambda pair: _span(pair[0]))
    return out


def vote(texts: dict, order: list) -> dict:
    """Le vote d'UN passage : `{nom: texte}` (texte vide = la version n'a rien entendu là) et l'ordre
    des versions (la moins isolée d'abord). Rend `{status, text, roles, alternatives}` — `roles` : les
    versions qui soutiennent le texte retenu ; `alternatives` : `[{text, roles}]` des autres groupes."""
    groups = []                                   # [(texte représentatif, [noms])], ordre de formation
    for name in order:
        if name not in texts:
            continue
        text = (texts[name] or '').strip()
        for group in groups:
            if (not text and not group[0]) or (
                    text and group[0] and divergence_texte(group[0], text) < AGREE_BELOW):
                group[1].append(name)
                break
        else:
            groups.append((text, [name]))
    if not groups:
        return {'status': UNTRANSCRIBED, 'text': '', 'roles': [], 'alternatives': []}
    voters = sum(len(names) for _text_, names in groups)
    largest = max(groups, key=lambda group: len(group[1]))       # à égalité, le premier formé
    if len(groups) == 1:
        status, chosen = (AGREE if largest[0] else UNTRANSCRIBED), largest
    elif 2 * len(largest[1]) > voters:
        status, chosen = (RESOLVED if largest[0] else UNTRANSCRIBED), largest
    else:
        status, chosen = CONFLICT, groups[0]                     # le groupe de la moins isolée
    return {'status': status, 'text': chosen[0], 'roles': list(chosen[1]),
            'alternatives': [{'text': group[0], 'roles': list(group[1])}
                             for group in groups if group is not chosen]}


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


def _word_marks(tokens: list, support: list, voters: int, timed) -> list:
    """Les mots du texte retenu et leur accord. Avec ses mots HORODATÉS (`{word, start, end, …}`) quand
    ils redonnent exactement ses mots comparables — un mot qui en couvre plusieurs (« aujourd'hui ») prend
    l'accord le plus bas des siens ; sinon les mots comparables, sans temps."""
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
        least = min(support[at:at + len(own)])
        marks.append({'word': word.get('word'), 'start': word.get('start'), 'end': word.get('end'),
                      'support': least, 'level': word_level(least, voters)})
        at += len(own)
    if marks and at == len(tokens):
        return marks
    return [{'word': token, 'support': count, 'level': word_level(count, voters)}
            for token, count in zip(tokens, support)]


def agreement(texts: dict, chosen: str, timed=None) -> dict:
    """L'ACCORD des versions sur le texte retenu d'un passage, établi MOT À MOT (en-tête, point 3).

    `texts` : `{nom: texte}` des versions qui votent (vide = rien entendu là) ; `chosen` : le texte
    retenu ; `timed` : ses mots horodatés, s'il en a. Rend `{'level', 'exact', 'divergence', 'words'}` —
    `divergence` : le désaccord moyen du texte retenu avec chaque version (`divergence_texte`, 0..1) ;
    `words` : `[{word, support, level[, start, end]}]`."""
    tokens, voters = comparable_words(chosen or ''), len(texts)
    if not tokens or not voters:
        return {'level': None, 'exact': False, 'divergence': None, 'words': []}
    support = [0] * len(tokens)
    for text in texts.values():
        for rank in _matched(tokens, comparable_words(text or '')):
            support[rank] += 1
    if len({tuple(comparable_words(text or '')) for text in texts.values()}) == 1:
        level, spread = AGREEMENT, 0.0
    else:
        spread = round(statistics.mean(divergence_texte(chosen, text or '') for text in texts.values()), 4)
        # Des mots diffèrent : le passage n'est jamais « en accord », même sous le premier seuil.
        level = next(name for bound, name in SEUILS if spread < bound)
        level = ATTENTION if level == AGREEMENT else level
    exact = level == AGREEMENT and len({' '.join((text or '').split()) for text in texts.values()}) == 1
    return {'level': level, 'exact': exact, 'divergence': spread,
            'words': _word_marks(tokens, support, voters, timed)}


#: Les champs d'un segment qui décrivent SON texte (minutage des mots, confiance du moteur) : ils ne
#: suivent pas un texte venu d'une autre version — ils viennent alors de la version qui l'a dit.
TEXT_FIELDS = ('words', 'confidence')


def _from_version(segment: dict, said: list) -> dict:
    """Le segment de la meilleure version quand son texte vient d'une AUTRE version que son gabarit :
    les champs de ce texte sont ceux de la version qui l'a dit (`said`, ses segments du passage) — ses
    mots horodatés mis bout à bout s'ils en ont tous, sa confiance si elle l'a dit d'un seul segment."""
    for name in TEXT_FIELDS:
        segment.pop(name, None)
    if said and all(isinstance(s.get('words'), list) and s['words'] for s in said):
        segment['words'] = [word for s in said for word in s['words']]
    if len(said) == 1 and said[0].get('confidence') is not None:
        segment['confidence'] = said[0]['confidence']
    return segment


def vote_timed_text(versions: dict, order: list = None) -> dict:
    """La meilleure version d'un texte horodaté. `versions` : `{nom: [segments]}` des versions qui
    votent ; `order` : leurs noms, la moins isolée d'abord (le PIVOT, dont le découpage fait les
    passages) — par défaut l'ordre de `versions`.

    Rend `{'pivot', 'versions', 'passages': [{start_time, end_time, status, text, roles,
    alternatives, level, exact, divergence, words}], 'segments': [segments de la meilleure version],
    'text', 'counts': {statut: n}, 'seconds': {statut: durée}, 'levels': {niveau: n}}` — la FORME
    COMMUNE d'une analyse de fusion d'un texte horodaté (`WAMA_QUALITE §10.12.1` point 7). Un passage
    retenu vide ne fait pas de segment ; un segment garde les champs de son gabarit (orateur…), et ceux
    de son texte (`TEXT_FIELDS`) viennent de la version qui l'a dit (`_from_version`)."""
    order = [name for name in (order or list(versions)) if name in versions]
    if not order:
        return {'pivot': '', 'versions': [], 'passages': [], 'segments': [], 'text': '',
                'counts': {s: 0 for s in STATUSES}, 'seconds': {s: 0.0 for s in STATUSES},
                'levels': {level: 0 for level in LEVELS}}
    passages, segments = [], []
    counts, seconds = {s: 0 for s in STATUSES}, {s: 0.0 for s in STATUSES}
    levels = {level: 0 for level in LEVELS}
    for template, members in _passages(versions, order):
        texts = {name: _text(members.get(name) or []) for name in order}
        result = vote(texts, order)
        start, end = _span(template)
        counts[result['status']] += 1
        seconds[result['status']] += max(0.0, end - start)
        segment = None
        if result['text']:
            segment = dict(template, start_time=start, end_time=end, text=result['text'])
            if result['text'] != (template.get('text') or '').strip():
                segment = _from_version(segment, members.get(result['roles'][0]) or [])
            segments.append(segment)
        found = agreement(texts, result['text'], (segment or {}).get('words'))
        if found['level']:
            levels[found['level']] += 1
        passages.append({'start_time': start, 'end_time': end, **result, **found})
    return {'pivot': order[0], 'versions': order, 'passages': passages, 'segments': segments,
            'text': ' '.join(s['text'] for s in segments).strip(), 'counts': counts,
            'seconds': {s: round(v, 3) for s, v in seconds.items()}, 'levels': levels}
