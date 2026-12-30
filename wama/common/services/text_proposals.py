"""
PROPOSITIONS DE MODIFICATION d'un texte, passage par passage — la brique commune (2026-12-04).

LE TROU (relevé par Fabien). Le contrôle de cohérence rendait UNE version corrigée du texte entier :
coupée aux 6 000 premiers caractères (17 transcriptions vérifiées sur 25 sont plus longues), et que
rien ne permettait d'appliquer. Une proposition est désormais LOCALE : un passage, ce qui le
remplacerait, et pourquoi. Elle se montre à côté du texte édité (brique `text_proposals` d'une
surface), s'accepte ou s'écarte une à une, et l'accepter est un GESTE D'ÉDITION comme une frappe :
annulable, enregistré dans la version corrigée, jamais dans le texte d'origine.

D'OÙ ELLES VIENNENT (`source`) :
  • `coherence`      le contrôle de cohérence (`llm_utils.verify_text_coherence`), tout le texte lu ;
  • `second_reading` les désaccords entre deux lectures INDÉPENDANTES de la même source (`changes`) ;
  • `request`        une consigne donnée dans la page d'édition (« raccourcis cette section ») ;
  • `propagation`    une correction que l'utilisateur vient d'enregistrer, proposée là où le même
                     mot revient — ailleurs dans le texte et dans les autres cards du lot
                     (`propagate`, 2026-12-05) ;
  • `variation`      ce que d'autres VARIATIONS d'un plan d'essais ont rendu d'un passage, là où la
                     meilleure version en a retenu un autre (`WAMA_QUALITE §10.12.1` point 7, 2026-12-21).
Un producteur REMPLACE ses propres propositions encore ouvertes, jamais celles d'un autre, ni celles
que l'utilisateur a écartées.

UNE PROPOSITION SE RETROUVE PAR SON PASSAGE. Le texte bouge sous elle (frappe, autre proposition
acceptée) : elle garde le passage EXACT et l'endroit où il était (`at`), et l'on prend l'occurrence
la plus proche (`find`). Un passage qui n'est plus là ne se propose plus ; annulé, il revient. Aucun
état « acceptée » à tenir à jour côté page : `reconcile` le constate à l'enregistrement. La règle a
une jumelle dans le navigateur (`wama-text-proposals.js`), tenue égale par les tests.

SANS REMPLACEMENT, une proposition ne fait que SIGNALER un passage : c'est tout ce que reçoit un
verbatim (décision de Fabien, `TRANSCRIBER_CORRECTION §8.4`) — l'IA n'y propose aucune reformulation.

Deux formes de texte édité : un TEXTE (`at` = la place du caractère), ou une suite de SEGMENTS
(`at` = le début du segment, en secondes ; un passage tient dans un segment).
"""
from __future__ import annotations

import bisect
import difflib
import re

#: Les producteurs, et leur nom affiché.
SOURCES = {'coherence': 'Contrôle de cohérence', 'second_reading': 'Seconde lecture',
           'request': 'Votre demande', 'propagation': 'Corrigé ailleurs',
           'variation': 'Autre version'}

#: Les producteurs dont une proposition est un simple DÉSACCORD entre deux sorties — pas une correction
#: raisonnée : eux seuls se trient par la nature de la différence (`minor`, 2026-12-28).
DISAGREEMENTS = ('second_reading', 'variation')
#: Les producteurs dont les propositions vont CONTRE un vote déjà tranché : « Tout accepter » les laisse, on
#: les prend une à une ou par leur type (Fabien, 2026-12-29). Mesuré sur 18 audios à trois moteurs : tout
#: accepter fait passer le WER de 0,322 à 0,390. La seconde lecture n'en est pas : relue par un juge, tout
#: en accepter améliore le texte (`WAMA_QUALITE`, 0,474 → 0,494).
ONE_BY_ONE = ('variation',)
SEVERITIES = ('warn', 'error')
#: Une proposition plus longue que ceci n'est plus une correction : le producteur a dérivé.
MAX_PASSAGE = 8000
#: De combien de mots, de chaque côté, un passage trop court s'élargit pour être reconnu.
WIDEN_WORDS = 6
#: Le voisinage (caractères, de chaque côté) où un passage doit être seul : au-delà, sa place tranche.
NEAR = 400

_APOSTROPHES = re.compile(r"['’]")


# ── Retrouver un passage ─────────────────────────────────────────────────────────────────────────

def _pattern(passage: str):
    """Le motif d'un passage : les blancs et les apostrophes s'équivalent, un mot ne se trouve pas
    au milieu d'un autre."""
    parts = [_APOSTROPHES.sub("['’]", re.escape(word)) for word in passage.split()]
    if not parts:
        return None
    body = r'\s+'.join(parts)
    head = r'(?<!\w)' if re.match(r'\w', passage.strip()) else ''
    tail = r'(?!\w)' if re.search(r'\w$', passage.strip()) else ''
    return re.compile(head + body + tail)


def find(text: str, passage: str, at: float = 0):
    """`(début, fin)` de l'occurrence de `passage` la plus proche de `at` ; None si elle n'y est pas."""
    pattern = _pattern(passage or '')
    if pattern is None:
        return None
    spans = [m.span() for m in pattern.finditer(text or '')]
    return min(spans, key=lambda span: abs(span[0] - (at or 0))) if spans else None


def locate(value, proposal: dict):
    """Où se trouve une proposition dans la valeur éditée : `(None, début, fin)` d'un texte,
    `(rang du segment, début, fin)` d'une suite de segments, ou None."""
    passage, at = proposal.get('passage') or '', proposal.get('at') or 0
    if isinstance(value, str):
        span = find(value, passage, at)
        return (None, *span) if span else None
    best = None
    for rank, segment in enumerate(value or []):
        span = find(segment.get('text') or '', passage)
        if span:
            gap = abs(float(segment.get('start_time') or 0) - at)
            if best is None or gap < best[0]:
                best = (gap, (rank, *span))
    return best[1] if best else None


def pending(value, proposal: dict):
    """La place d'une proposition qui reste À DÉCIDER dans `value`, ou None : son passage n'y est plus,
    ou il n'y est qu'à l'intérieur de son propre remplacement (un ajout déjà accepté garde le passage
    auquel il s'accroche)."""
    place = locate(value, proposal)
    replacement = proposal.get('replacement') or ''
    if place is None or (proposal.get('passage') or '') not in replacement:
        return place
    done = locate(value, {'passage': replacement, 'at': proposal.get('at')})
    covered = done and done[0] == place[0] and done[1] <= place[1] and place[2] <= done[2]
    return None if covered else place


def widened(text: str, start: int, end: int, low: int = 0, high=None, *, whole: bool = False) -> tuple:
    """`(début, fin)` élargi mot à mot, dans sa ligne, jusqu'à ce que le passage soit le seul de son
    voisinage — « de » ou une virgule ne se retrouveraient pas. Au plus `WIDEN_WORDS` de chaque côté,
    et jamais au-delà de `low` / `high` : deux propositions voisines ne se marchent pas dessus.
    `whole` : seul dans TOUT le texte — pour des propositions faites sur chaque occurrence d'un même
    mot (`propagated`), que la plus proche occurrence ne doit pas confondre."""
    high = len(text) if high is None else high
    near = text if whole else text[max(0, start - NEAR):end + NEAR]

    def alone(a, b):
        pattern = _pattern(text[a:b])
        return pattern is not None and sum(1 for _ in pattern.finditer(near)) == 1
    for _ in range(WIDEN_WORDS):
        if alone(start, end):
            break
        before = re.search(r'\S+[^\S\n]*$', text[low:start])
        after = re.match(r'[^\S\n]*\S+', text[end:high])
        if not before and not after:
            break
        start = low + before.start() if before else start
        end = end + after.end() if after else end
    return start, end


# ── Fabriquer des propositions ───────────────────────────────────────────────────────────────────

def proposal(at, passage: str, replacement: str = '', reason: str = '', severity: str = 'warn') -> dict:
    """UNE proposition, sous la seule forme que lit le reste. Un remplacement identique au passage
    n'en est pas un : il reste le signalement."""
    replacement = replacement or ''
    return {'at': at, 'passage': passage, 'reason': (reason or '').strip()[:500],
            'replacement': '' if replacement.strip() == passage.strip() else replacement,
            'severity': severity if severity in SEVERITIES else 'warn'}


def from_remark(text: str, remark: dict, base: int = 0, rewording: bool = True):
    """La remarque d'un modèle `{passage, replacement, severity, reason}` sur `text`, devenue une
    proposition dont `at` compte depuis `base` ; None si le passage qu'il cite n'y est pas (un
    modèle cite parfois ce qu'il aurait voulu lire). Sans `rewording`, elle ne fait que signaler."""
    if not isinstance(remark, dict):
        return None
    cited = str(remark.get('passage') or '').strip()
    if not cited or len(cited) > MAX_PASSAGE:
        return None
    span = find(text, cited)
    if span is None:
        return None
    start, end = widened(text, *span)
    replacement = str(remark.get('replacement') or '').strip() if rewording else ''
    if replacement:
        replacement = text[start:span[0]] + replacement + text[span[1]:end]
    return proposal(base + start, text[start:end], replacement, str(remark.get('reason') or ''),
                    str(remark.get('severity') or ''))


_TOKEN = re.compile(r'\s+|\w+|[^\w\s]')


def changes(first: str, second: str, *, reason: str = '', join: int = 2) -> list:
    """Les désaccords entre deux versions d'un même texte, en propositions sur la PREMIÈRE — ce que
    `second` met à la place. Comparées mot à mot ; un écart d'espaces ou de casse n'en est pas un,
    et deux désaccords séparés par moins de `join` mots n'en font qu'un (une ligne lue tout
    autrement se relit d'un bloc, pas mot par mot)."""
    a = [m for m in _TOKEN.finditer(first or '') if not m.group().isspace()]
    b = [m for m in _TOKEN.finditer(second or '') if not m.group().isspace()]
    same = difflib.SequenceMatcher(None, [m.group().lower() for m in a],
                                   [m.group().lower() for m in b], autojunk=False)
    gaps = []
    for tag, i1, i2, j1, j2 in same.get_opcodes():
        if tag == 'equal':
            continue
        if gaps and i1 - gaps[-1][1] < join:
            gaps[-1][1], gaps[-1][3] = i2, j2
        else:
            gaps.append([i1, i2, j1, j2])
    found = []
    for rank, (i1, i2, j1, j2) in enumerate(gaps):
        if not any(re.search(r'\w', m.group()) for m in a[i1:i2] + b[j1:j2]):
            continue                                    # la ponctuation seule n'est pas un désaccord
        # Un ajout n'a pas de passage à lui : il s'accroche au mot qui le précède (ou le suit).
        if i1 == i2:
            if i1:
                i1, j1 = i1 - 1, j1 - 1
            elif i2 < len(a):
                i2, j2 = i2 + 1, j2 + 1
            else:
                continue
        start, end = a[i1].start(), a[i2 - 1].end()
        there = second[b[j1].start():b[j2 - 1].end()] if j2 > j1 else ''
        low = a[gaps[rank - 1][1] - 1].end() if rank and gaps[rank - 1][1] else 0
        high = a[gaps[rank + 1][0]].start() if rank + 1 < len(gaps) and gaps[rank + 1][0] < len(a) else None
        wide = widened(first, start, end, min(low, start), high if high is None or high > end else end)
        replacement = first[wide[0]:start] + there + first[end:wide[1]]
        found.append(proposal(wide[0], first[wide[0]:wide[1]],
                              re.sub(r'[^\S\n]{2,}', ' ', replacement).strip(), reason))
    return found


def applied(text: str, proposals) -> str:
    """Le texte avec toutes les propositions qui remplacent — de la fin vers le début, et jamais
    deux sur les mêmes caractères (la première dans l'ordre du texte l'emporte)."""
    spans, limit = [], 0
    for item in sorted((p for p in proposals if p.get('replacement')), key=lambda p: p['at']):
        span = find(text, item['passage'], item['at'])
        if span and span[0] >= limit:
            spans.append((*span, item['replacement']))
            limit = span[1]
    for start, end, replacement in reversed(spans):
        text = text[:start] + replacement + text[end:]
    return text


# ── Deux lectures départagées ────────────────────────────────────────────────────────────────────

JUDGE_FAILED, JUDGE_PARTIAL, JUDGE_IS_READER = 'judge_failed', 'judge_partial', 'judge_is_reader'


def judged(item, text: str, found: list, *, model: str = '', provider=None, sampling=None,
           reader_key: str = '', source: str = 'source') -> tuple:
    """Les désaccords de deux lectures (`changes`) passés au JUGE (2026-12-05, piste C de Fabien,
    `llm_utils.judge_readings`, mesure `WAMA_QUALITE §0`) : le modèle de langage `model`/`provider`
    lit chacun dans son contexte, sans l'original, avec le contexte de la card (`card_context`), et
    dit laquelle des deux lectures est plausible. Ceux où il garde la PREMIÈRE ne sont plus proposés ;
    les autres le sont, leur raison dit ce qu'il en a pensé. Rend `(propositions, suite du libellé,
    notes)` — les notes dans la forme des process (`{key, label, icon, title}`).

    Un juge en panne ne fait jamais échouer la relecture : tout est proposé, et une note le dit. Le
    juge est INDÉPENDANT du second lecteur (`reader_key`, le garde-fou de `common/utils/qc.py`) : un
    modèle désigné qui EST ce lecteur jugerait sa propre lecture, il n'est pas consulté. Sous « auto »
    (`model` vide), le modèle n'est connu qu'à l'appel : la règle ne se vérifie pas d'avance."""
    import logging

    from wama.common.utils.auto_model import same_model_keys
    from wama.common.utils.card_context import card_context
    from wama.common.utils.llm_utils import judge_readings, llm_catalog_key
    if not found:
        return found, '', []

    def notice(key, why, label='Désaccords non triés', tail='Tous les désaccords sont proposés, sans avis.'):
        return [{'key': key, 'label': label, 'icon': 'fa-scale-unbalanced', 'title': f"{why} {tail}"}]
    if reader_key and llm_catalog_key(model, provider) in same_model_keys(reader_key):
        return found, '', notice(JUDGE_IS_READER, "Le modèle de langage de la card est aussi le second "
                                                  "lecteur : il jugerait sa propre lecture.")
    unanswered = []
    try:
        verdicts = judge_readings(text, found, model=model, provider=provider, context=card_context(item),
                                  source=source, unanswered=unanswered,
                                  user=getattr(item, 'user', None), **(sampling or {}))
    except Exception as error:
        logging.getLogger(__name__).warning("[text_proposals] juge des deux lectures en échec : %s", error)
        return found, '', notice(JUDGE_FAILED, f"Le modèle de langage n'a pas pu les trier ({error}).")
    # Un « ? » du modèle et un désaccord resté SANS réponse se disent différemment, et le second a sa
    # note : mesuré le 2026-12-06, un juge dont un appel sur trois échouait laissait passer en
    # silence 80 % des désaccords comme « indécis ».
    missing = set(unanswered)
    said = {True: 'plus plausible selon le modèle de langage', None: 'le modèle de langage ne l’a pas départagé'}
    kept = [dict(p, reason=f"{p['reason']} — "
                           f"{'le modèle de langage n’a pas répondu' if rank in missing else said[verdict]}")
            for rank, (p, verdict) in enumerate(zip(found, verdicts)) if verdict is not False]
    dropped = len(found) - len(kept)
    notes = (notice(JUDGE_PARTIAL, f"Le modèle de langage n'a pas répondu pour {len(missing)} désaccord(s) "
                                   f"sur {len(found)}.", label='Désaccords en partie non triés',
                    tail='Ceux-là sont proposés, sans avis.') if missing else [])
    return kept, (f", {dropped} écarté(s) par le modèle de langage" if dropped else ''), notes


# ── Une correction propagée ──────────────────────────────────────────────────────────────────────

#: Une correction ne se propage que si ce qu'elle remplace porte assez de LETTRES pour ne pas être
#: un mot outil (« de » → « le », « De » → « Le » en tête de phrase ne veulent rien dire ailleurs) ;
#: un nombre ne voyage pas non plus (« 12 » corrigé ici n'est pas chaque « 12 » du lot).
MIN_PROPAGATED_LETTERS = 4
#: …et si elle remplace PEU de mots : au-delà, c'est une reformulation (une consigne
#: « raccourcis » acceptée), pas une lecture corrigée — elle ne se répand pas dans le lot.
MAX_PROPAGATED_WORDS = 3


def _propagable(old: str, words_old: int, words_new: int) -> bool:
    return (sum(ch.isalpha() for ch in old) >= MIN_PROPAGATED_LETTERS
            and max(words_old, words_new) <= MAX_PROPAGATED_WORDS)


def corrections(before: str, after: str) -> list:
    """`[(ancien, nouveau)]` : les mots qu'un enregistrement a REMPLACÉS dans un texte (2026-12-05,
    propagation au lot, décision de Fabien sur l'avis du concile). Mot à mot, sans élargir : ce qui
    se propage est le mot corrigé, pas son voisinage. Un ajout ou un retrait pur n'en est pas une (où
    le reporter ailleurs ?), ni un écart de casse ou d'espaces, ni un mot outil ou un nombre, ni une
    reformulation de plus de `MAX_PROPAGATED_WORDS` mots (`_propagable`)."""
    a = [m for m in _TOKEN.finditer(before or '') if not m.group().isspace()]
    b = [m for m in _TOKEN.finditer(after or '') if not m.group().isspace()]
    same = difflib.SequenceMatcher(None, [m.group() for m in a], [m.group() for m in b], autojunk=False)
    found = []
    for tag, i1, i2, j1, j2 in same.get_opcodes():
        if tag != 'replace':
            continue
        old = (before or '')[a[i1].start():a[i2 - 1].end()]
        new = (after or '')[b[j1].start():b[j2 - 1].end()]
        if old.lower() == new.lower() or not re.search(r'\w', old) or len(old) > 200:
            continue
        if _propagable(old, i2 - i1, j2 - j1) and (old, new) not in found:
            found.append((old, new))
    return found


def propagated(text: str, fixes, reason: str = '') -> list:
    """Les propositions que les corrections `fixes` `[(ancien, nouveau)]` font sur `text` : une par
    occurrence de l'ancien mot (mot entier, comme `find`), élargie jusqu'à être seule dans TOUT le
    texte — chacune retrouve SON occurrence quand le texte bouge, jamais celle d'une voisine."""
    found = []
    for old, new in fixes:
        pattern = _pattern(old)
        if pattern is None:
            continue
        for m in pattern.finditer(text or ''):
            start, end = widened(text, *m.span(), whole=True)
            found.append(proposal(start, text[start:end], text[start:m.start()] + new + text[m.end():end],
                                  reason or f"Corrigé ailleurs : « {old} » → « {new} »"))
    return found


def propagate(items_and_texts, fixes) -> int:
    """Propose les corrections `fixes` sur chaque `(élément, texte)` — la card corrigée elle-même
    (le même mot plus loin) et les autres cards de son lot. AJOUTE, sans retirer les propositions
    ouvertes ; ce que la card porte déjà — écarté par l'utilisateur, ou proposé par un autre
    producteur — ne revient pas. Rend le nombre de propositions ajoutées."""
    if not fixes:
        return 0
    total = 0
    for item, text in items_and_texts:
        if not isinstance(text, str) or not text.strip():
            continue
        held = set(_lines(item).values_list('passage', 'replacement'))
        offered = [p for p in propagated(text, fixes) if (p['passage'], p['replacement']) not in held]
        if offered:
            total += add(item, 'propagation', offered)
    return total


# ── Une suite de segments ────────────────────────────────────────────────────────────────────────

def segments_as_text(segments) -> tuple:
    """`(texte, débuts)` : les segments, un par ligne, et la place de chacun dans ce texte."""
    lines, starts, place = [], [], 0
    for segment in segments or []:
        line = re.sub(r'\s+', ' ', segment.get('text') or '').strip()
        starts.append(place)
        lines.append(line)
        place += len(line) + 1
    return '\n'.join(lines), starts


def on_segments(proposals, segments, starts) -> list:
    """Les propositions faites sur `segments_as_text`, ramenées au TEMPS du segment qui les porte.
    Un passage à cheval sur deux segments signale le premier, sans remplacement : le remplacer
    fondrait deux tours de parole."""
    found = []
    for item in proposals:
        rank = bisect.bisect_right(starts, item['at']) - 1
        if rank < 0:
            continue
        passage, _, rest = item['passage'].partition('\n')
        found.append({**item, 'at': float(segments[rank].get('start_time') or 0), 'passage': passage,
                      'replacement': '' if rest else item['replacement'].replace('\n', ' ')})
    return found


def segment_marks(proposals, segments) -> dict:
    """`{rang: {'severity', 'note'}}` des segments que des propositions concernent — ce que la bande
    de qualité colore (`WamaSegments.severity`)."""
    marks = {}
    for item in proposals:
        place = locate(segments, item)
        if place is None:
            continue
        mark = marks.setdefault(place[0], {'severity': 'warn', 'note': ''})
        if item['severity'] == 'error':
            mark['severity'] = 'error'
        if item['reason'] and item['reason'] not in mark['note']:
            mark['note'] = ' · '.join(filter(None, (mark['note'], item['reason'])))
    return marks


# ── Ce que porte une card ────────────────────────────────────────────────────────────────────────

def _lines(item):
    """Les propositions de l'élément — adressées comme `RunOutcome` et `ProcessRun` : le LABEL
    Django du modèle, que tout écrivain sait dériver de l'élément seul."""
    from wama.common.models import TextProposal
    return TextProposal.objects.filter(app=item._meta.app_label, object_type=type(item).__name__,
                                       object_id=item.pk)


def replace(item, source: str, proposals, *, model_key: str = '') -> int:
    """Les propositions de `source` pour cet élément : remplacent celles du même producteur encore
    ouvertes. Une proposition déjà ÉCARTÉE ne revient pas — même passage, même remplacement."""
    from django.db import transaction

    from wama.common.models import TextProposal
    if source not in SOURCES:
        raise ValueError(f"producteur de propositions inconnu : {source!r}")
    with transaction.atomic():
        lines = _lines(item).filter(source=source)
        refused = set(lines.filter(state=TextProposal.REJECTED).values_list('passage', 'replacement'))
        lines.exclude(state=TextProposal.REJECTED).delete()
        kept = [p for p in proposals if (p['passage'], p['replacement']) not in refused]
        TextProposal.objects.bulk_create([
            TextProposal(app=item._meta.app_label, object_type=type(item).__name__, object_id=item.pk,
                         source=source, model_key=model_key or '', **p) for p in kept])
    return len(kept)


def add(item, source: str, proposals, *, model_key: str = '') -> int:
    """AJOUTE des propositions sans retirer les ouvertes : deux demandes faites sur deux sections se
    suivent, la seconde n'efface pas la première. Redemandée, une proposition écartée est remise."""
    from wama.common.models import TextProposal
    held = {(passage, replacement): pk for pk, passage, replacement in
            _lines(item).filter(source=source).values_list('pk', 'passage', 'replacement')}
    fresh = [p for p in proposals if (p['passage'], p['replacement']) not in held]
    again = reopen(item, [held[(p['passage'], p['replacement'])] for p in proposals
                          if (p['passage'], p['replacement']) in held])
    TextProposal.objects.bulk_create([
        TextProposal(app=item._meta.app_label, object_type=type(item).__name__, object_id=item.pk,
                     source=source, model_key=model_key or '', **p) for p in fresh])
    return len(fresh) + again


def minor(source: str, passage: str, replacement: str, language: str) -> bool:
    """Un PETIT ÉCART : un désaccord fait de seules hésitations ou répétitions (`error_nature`), ou des
    MÊMES mots écrits autrement (ponctuation, « 6 » pour « six » : nature vide) — ce que la lecture
    « cohérence » ne montre pas, et que « verbatim » garde. Dans une langue sans vocabulaire déclaré,
    une hésitation ne se reconnaît pas : elle reste montrée."""
    from wama.common.services.error_nature import only_minor
    return source in DISAGREEMENTS and only_minor(passage, replacement, language)


def rows(item) -> list:
    """Les propositions de l'élément telles que la page et l'assistant les lisent, dans l'ordre du
    texte. Les écartées n'y sont plus ; les acceptées y restent : annulées, elles redeviennent
    proposées (la page les retrouve par leur passage). `minor` se calcule à la lecture : rien n'en est
    gardé, une liste de mots complétée vaut aussitôt pour les propositions déjà faites."""
    from wama.common.models import TextProposal
    language = getattr(item, 'language', '') or ''
    return [{'id': line.pk, 'source': line.source, 'source_label': SOURCES.get(line.source, line.source),
             'at': line.at, 'passage': line.passage, 'replacement': line.replacement,
             'reason': line.reason, 'severity': line.severity, 'state': line.state,
             'minor': minor(line.source, line.passage, line.replacement, language),
             'one_by_one': line.source in ONE_BY_ONE}
            for line in _lines(item).exclude(state=TextProposal.REJECTED).order_by('at', 'pk')]


def open_rows(item, value) -> list:
    """Celles qui restent à décider dans la valeur éditée `value`."""
    return [row for row in rows(item) if pending(value, row)]


def reject(item, ids, user=None) -> int:
    """ÉCARTE des propositions : elles ne se montrent plus, même après un nouveau contrôle."""
    from django.utils import timezone

    from wama.common.models import TextProposal
    return _lines(item).filter(pk__in=list(ids)).update(
        state=TextProposal.REJECTED, decided_by=user, decided_at=timezone.now())


def reopen(item, ids) -> int:
    """Remet à décider des propositions écartées."""
    from wama.common.models import TextProposal
    return _lines(item).filter(pk__in=list(ids), state=TextProposal.REJECTED).update(
        state=TextProposal.OPEN, decided_by=None, decided_at=None)


def reconcile(item, value, user=None) -> int:
    """À l'enregistrement : une proposition ouverte dont le passage a laissé place à son remplacement
    est ACCEPTÉE ; une acceptée dont le passage est revenu (annulée, version reprise) est rouverte.
    Rend le nombre de lignes changées."""
    from django.utils import timezone

    from wama.common.models import TextProposal
    changed = 0
    for line in _lines(item).exclude(state=TextProposal.REJECTED).exclude(replacement=''):
        state = line.state
        if pending(value, {'at': line.at, 'passage': line.passage, 'replacement': line.replacement}):
            state = TextProposal.OPEN
        elif locate(value, {'at': line.at, 'passage': line.replacement}):
            state = TextProposal.ACCEPTED
        if state != line.state:
            line.state, line.decided_by = state, user if state == TextProposal.ACCEPTED else None
            line.decided_at = timezone.now() if state == TextProposal.ACCEPTED else None
            line.save(update_fields=['state', 'decided_by', 'decided_at'])
            changed += 1
    return changed


def accept(item, value, ids):
    """La valeur éditée avec les propositions `ids` appliquées, et les rangs de celles qui l'ont été
    — ce que fait le ✓ de la page, pour un appelant qui n'a pas de page (l'assistant). N'écrit rien."""
    done, copy = [], value if isinstance(value, str) else [dict(segment) for segment in value or []]
    wanted = set(ids)
    for row in reversed([r for r in rows(item) if r['id'] in wanted and r['replacement']]):
        place = pending(copy, row)
        if place is None:
            continue
        rank, start, end = place
        if rank is None:
            copy = copy[:start] + row['replacement'] + copy[end:]
        else:
            text = copy[rank].get('text') or ''
            copy[rank].update(text=text[:start] + row['replacement'] + text[end:], reviewed=True)
        done.append(row['id'])
    return copy, done


# ── Une DEMANDE faite dans la page d'édition ─────────────────────────────────────────────────────

#: Combien de temps l'état d'une demande se garde (secondes) : au-delà, elle est perdue, pas en cours.
REQUEST_TTL = 30 * 60
MAX_INSTRUCTION = 2000


def units_of(value, start=None, end=None) -> list:
    """`[(at, texte)]` des unités de la valeur éditée que couvre la plage `[start, end)` : les
    paragraphes d'un texte (places de caractères), les segments d'une suite (secondes). Sans plage,
    toutes."""
    if isinstance(value, str):
        units = [(m.start(), m.group()) for m in re.finditer(r'\S(?:.|\n(?!\s*\n))*', value)]
    else:
        units = [(float(segment.get('start_time') or 0), segment.get('text') or '')
                 for segment in value or []]
    return [(at, text) for at, text in units
            if text.strip() and (start is None or at >= start) and (end is None or at < end)]


def propose(value, instruction: str, *, start=None, end=None, context: str = '', on_part=None) -> list:
    """Les propositions qu'une CONSIGNE donne sur la valeur éditée — une par paragraphe ou segment
    modifié (`llm_utils.propose_edits`). Un texte peut recevoir des paragraphes ; une suite de segments,
    jamais : un segment est une parole horodatée."""
    from wama.common.utils.llm_utils import propose_edits
    units = units_of(value, start, end)
    if not units:
        raise ValueError("rien à modifier dans cette partie du texte")
    edits = propose_edits([text for _, text in units], instruction, context=context,
                          inserting=isinstance(value, str), on_part=on_part)
    return [proposal(units[rank][0], units[rank][1].rstrip(), new, reason) for rank, new, reason in edits]


def _request_key(item) -> str:
    return f'text_request:{item._meta.label_lower}:{item.pk}'


def request_state(item) -> dict:
    """Où en est la dernière demande : `{}` (aucune), `{'state': 'running', 'done', 'total'}`, ou
    `{'state': 'done', 'count'}` / `{'state': 'error', 'error'}`."""
    from django.core.cache import cache
    return cache.get(_request_key(item)) or {}


def note_request(item, **state) -> None:
    from django.core.cache import cache
    cache.set(_request_key(item), state, REQUEST_TTL)


def ask(item, surface_id: str, field: str, instruction: str, *, start=None, end=None) -> dict:
    """Met une demande en file (`common.propose_text_edits`) et rend son état. UNE à la fois par
    élément. Lève `ValueError` sur une consigne vide, trop longue, ou une demande déjà en cours."""
    instruction = (instruction or '').strip()
    if not instruction:
        raise ValueError("écrire ce qu'il faut changer")
    if len(instruction) > MAX_INSTRUCTION:
        raise ValueError(f"consigne trop longue ({MAX_INSTRUCTION} caractères au plus)")
    if request_state(item).get('state') == 'running':
        raise ValueError("une demande est déjà en cours sur ce texte")
    from wama.common.tasks import propose_text_edits_task
    note_request(item, state='running', done=0, total=0)
    try:
        propose_text_edits_task.delay(surface_id, item.pk, field, instruction, start, end)
    except Exception as error:
        note_request(item, state='error', error=str(error))
        raise
    return request_state(item)


def run_request(surface_id: str, pk, field: str, instruction: str, start=None, end=None) -> int:
    """Le corps de la tâche : lit la valeur éditée telle qu'ENREGISTRÉE, demande, range les
    propositions. Un échec est dit à la page, jamais avalé."""
    from wama.common.surface_views import edited_value
    from wama.common.surfaces import surface
    from wama.common.utils.card_context import card_context
    found = surface(*surface_id.split('.', 1))
    item = found.model_class().objects.get(pk=pk)
    from wama.common.services.protection_context import note
    note(item)
    try:
        fresh = propose(edited_value(found, item, field), instruction, start=start, end=end,
                        context=card_context(item),
                        on_part=lambda done, total: note_request(item, state='running', done=done, total=total))
        count = add(item, 'request', fresh)
    except Exception as error:
        note_request(item, state='error', error=str(error)[:300])
        raise
    note_request(item, state='done', count=count)
    return count


def forget(item) -> int:
    """Une card supprimée emporte ses propositions : elles citent son contenu."""
    return _lines(item).delete()[0]
