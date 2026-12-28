"""
Ce qui CHANGE d'une version d'une card à l'autre, et deux versions MONTRÉES en regard (2026-12-04, demande de
Fabien, `WAMA_COLLABORATION §7.0`).

Rien ne se note exprès : tout se lit dans ce que chaque passage garde déjà (`ItemRevision` : réglages,
modèles, consigne, mesures, entrées) et se nomme par le schéma de l'app et le catalogue. Les deux résultats
sont les faces « Sortie » de l'aperçu commun (`preview_utils`) ; la visionneuse commune les confronte.
"""
from __future__ import annotations

from typing import Optional

#: Une valeur plus longue se coupe dans la liste des versions ; la comparaison en montre davantage.
LISTED_CHARS, COMPARED_CHARS = 80, 1500
#: Le résultat présent d'une card, là où une version se désigne par son numéro (à partir de 1).
PRESENT = 0


def _cut(text: str, limit: int) -> str:
    text = ' '.join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


def texts_apart(before, after, limit: int) -> tuple:
    """Deux textes coupés à `limit` ; deux longs textes au même début se montrent là où ils divergent."""
    import posixpath
    texts = [' '.join(str(text).split()) for text in (before, after)]
    shown = tuple(_cut(text, limit) or '—' for text in texts)
    if shown[0] == shown[1] and texts[0] != texts[1]:
        at = max(0, len(posixpath.commonprefix(texts)) - limit // 4)
        shown = tuple('…' + _cut(text[at:], limit) for text in texts)
    return shown


def shown_value(field: dict, value, item, limit: int) -> str:
    """La valeur d'un réglage comme la card la montre (`card_chips.display_value`)."""
    if value in (None, '', [], {}):
        return '—'
    if isinstance(value, bool):
        return 'oui' if value else 'non'
    from wama.common.utils.card_chips import display_value
    shown = str(display_value(field, value, item))
    # « Nom — description » d'un modèle du catalogue : le nom suffit ici.
    return _cut(shown.split(' — ')[0] if field.get('options_source') == 'catalog' else shown, limit)


def _received(item, files: dict, rows) -> dict:
    """`{port: noms des fichiers}` que portait un état de la card : `files` = `{champ: chemin}`, `rows` = ses
    lignes de la table des entrées `(port, rang, chemin)`."""
    import posixpath

    from wama.common.utils.port_fields import port_field_map
    found, seen = {}, set()
    for port, field in port_field_map(type(item)).items():
        if field in files and field not in seen:
            seen.add(field)
            found.setdefault(port, []).extend([files[field]] if files[field] else [])
    for port, _rank, path in sorted(rows):
        if path:
            found.setdefault(port, []).append(path)
    return {port: [posixpath.basename(str(p)) for p in paths] for port, paths in found.items()}


def _state(app_id: str, item, revision, *, as_set: bool = False) -> dict:
    """Ce qu'un état de la card dit de lui : une version (`revision.kept`), ou le résultat présent — le
    dernier passage, puisque les réglages de la card ont pu être changés depuis. `as_set` : ses réglages d'AUJOURD'HUI, relancés
    ou non — ce que la version d'une personne a de différent est d'abord ce qu'elle y a réglé."""
    from django.db.models import FileField

    from wama.common.services import revisions
    from wama.common.services.result_evaluation import evaluation_spec
    from wama.common.utils.port_fields import input_rows, instruction_fields
    if revision is not None and revision.kept is not None:
        kept = revision.kept
        files = kept.get('facts') or {}
        rows = [(r.get('port') or '', r.get('rank') or 0, r.get('file') or '') for r in kept.get('inputs') or ()]
        shas = revisions._shas_of(revision)
    else:
        files = {f.name: getattr(getattr(item, f.name), 'name', '') or '' for f in item._meta.concrete_fields
                 if isinstance(f, FileField)}
        rows = [(r.port, r.rank, getattr(r.file, 'name', '') or '') for r in input_rows(item)]
        shas = revisions._present_shas(app_id, item)
        revision = revisions.current_revision(app_id, item)
    # La référence de mesure n'est pas une entrée du traitement : c'est celle de la card, pour toutes.
    spec = evaluation_spec(app_id)
    columns = {f.name for f in item._meta.concrete_fields if isinstance(f, FileField)}
    settings = revision.settings if revision is not None and not as_set else revisions.settings_snapshot(app_id, item)
    # La consigne : celle que le passage a notée, sinon celle de la card à ce moment-là.
    held = (revision.kept or {}).get('facts') if revision is not None and not as_set else None
    asked = [(held or {}).get(name, '') if held is not None else getattr(item, name, '')
             for name in instruction_fields(type(item)).values()]
    return {
        'settings': {name: value for name, value in (settings or {}).items() if name not in columns},
        'models': list(revision.model_keys or []) if revision is not None else [],
        'instruction': (revision.instruction if revision is not None and not as_set else '') or ' '.join(filter(None, asked)),
        'measures': (revision.measures if revision is not None else None) or {},
        'inputs': _received(item, {n: v for n, v in files.items() if n in columns
                                     and not (spec and n == spec.reference_field)}, rows),
        'shas': shas,
    }


def _rate(value) -> str:
    return f'{value * 100:.1f} %'


def _differences(app_id: str, item, before: dict, after: dict, limit: int) -> list:
    """`[{key, label, before, after}]` de ce qui diffère entre deux états — réglages (libellés du schéma),
    modèles, consigne, entrées, mesure contre la même référence. Un réglage que l'un des deux ne connaissait
    pas (ajouté depuis) ne dit rien."""
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.services.result_evaluation import _model_label, metric_label
    from wama.common.utils.app_modes import element_schema
    from wama.common.utils.param_schema import _show_if_met
    from wama.common.utils.port_fields import instruction_fields
    rows, old, new = [], before['settings'], after['settings']

    def add(key, label, was, now):
        if was != now:
            rows.append({'key': key, 'label': label, 'before': was, 'after': now})

    models = [', '.join(_model_label(k) for k in state['models']) or '—' for state in (before, after)]
    if before['models'] and after['models']:
        add('model_keys', 'Modèle', *models)
    for field in element_schema(item):       # le schéma du DOMAINE de la card, celui de ses versions
        name = field.get('name')
        if name not in old or name not in new or old[name] == new[name]:
            continue
        if not any(_show_if_met(field.get('show_if'), values) for values in (old, new)):
            continue                # sans effet d'un côté comme de l'autre : la ⚙ ne le montre pas
        shown = [shown_value(field, values[name], item, limit) for values in (old, new)]
        if shown == models and rows:
            continue                # le choix du modèle : la ligne « Modèle » vient de le dire
        if shown[0] == shown[1] and all(len(str(values[name])) > limit for values in (old, new)):
            shown = texts_apart(old[name], new[name], limit)
        add(name, field.get('label') or name, *shown)
    written = {r['key'] for r in rows}
    if not written & set(instruction_fields(type(item)).values()):
        add('instruction', 'Consigne', *texts_apart(before['instruction'], after['instruction'], limit))
    for port in dict.fromkeys([*before['inputs'], *after['inputs']]):
        add(f'input:{port}', (INPUT_TYPES.get(port) or {}).get('label') or 'Entrée',
            *(_cut(', '.join(s['inputs'].get(port) or ()) or '—', limit) for s in (before, after)))
    for metric, was in before['measures'].items():
        now = after['measures'].get(metric) or {}
        if (was.get('value') is not None and now.get('value') is not None
                and all(was.get(k) == now.get(k) for k in ('reference_sha256', 'protocol'))):
            add(f'measure:{metric}', metric_label(metric), _rate(was['value']), _rate(now['value']))
    return rows


def changes_by_version(app_id: str, item, versions) -> dict:
    """`{numéro: {from, changes, same}}` — ce qui change de chaque version à celle d'AVANT elle (`from`) ;
    la première n'en a pas. `versions` : les plus récentes d'abord (`revisions.versions_of`)."""
    states = [_state(app_id, item, v) for v in versions]
    return {newer.number: {'from': older.number,
                           'changes': _differences(app_id, item, states[i + 1], states[i], LISTED_CHARS),
                           'same': bool(states[i]['shas']) and states[i]['shas'] == states[i + 1]['shas']}
            for i, (newer, older) in enumerate(zip(versions, versions[1:]))}


def _text_of(face: Optional[dict]) -> Optional[str]:
    """Le TEXTE que montre une face, entier — celui de son fichier (l'aperçu d'un document le coupe,
    `TEXT_PREVIEW_MAX_CHARS`), sinon celui qu'elle porte ; None pour ce qui n'en est pas un."""
    if not face or face.get('files'):
        return None
    held = face['content'] if isinstance(face.get('content'), str) else None
    if str(face.get('mime_type') or '').startswith('text/'):
        from wama.common.app_registry import category_of_path
        from wama.common.utils.document_text import read_text
        from wama.common.utils.preview_utils import _local_media_path
        path = _local_media_path(face.get('url'))
        # Une PARTITION (un `.abc` est du texte) se grave et se joue, jamais ligne à ligne (2026-12-05,
        # Fabien : « une partition ABC est quasiment illisible pour un humain ») : `scores`.
        if path and category_of_path(path) == 'score':
            return None
        try:
            return read_text(str(path)) if path else held
        except Exception:                      # un extracteur de document lève ce qu'il veut
            return held
    return held


def compared(app_id: str, item, first: int, second: int, request) -> dict:
    """Deux états de la card en regard, le plus ancien d'abord (`PRESENT` : son résultat d'aujourd'hui) :
    `{first, second, changes, same, text?, scores?}` — chacun `{number, label, face}`, la face « Sortie »
    que sert l'aperçu commun ; `text` : leurs textes alignés (`text_diff.aligned_rows`) quand les deux en
    sont — une partition n'en est pas un ; `scores` : les partitions qu'elles montrent toutes deux
    (`_score_pairs`), à graver l'une au-dessus de l'autre.
    Lève `LookupError` pour une version qui n'existe pas, `ValueError` pour deux fois le même état."""
    from wama.common.services import revisions
    if first == second:
        raise ValueError("Choisir deux versions différentes.")
    # Dans l'ordre du temps : le résultat présent est le dernier.
    numbers = sorted((first, second), key=lambda n: (n == PRESENT, n))
    shown = [item if number == PRESENT else revisions.item_at(app_id, item, number) for number in numbers]
    return _facing(app_id, item, request, [
        {'number': number, 'item': one, 'ready': number != PRESENT or getattr(item, 'status', 'SUCCESS') == 'SUCCESS',
         'label': 'Résultat présent' if number == PRESENT else f'Version {number}',
         'state': _state(app_id, item, None if number == PRESENT else one.version_shown)}
        for number, one in zip(numbers, shown)])


def compared_cards(app_id: str, named: list, request) -> dict:
    """DEUX CARDS en regard — la version d'une personne et l'originale, ou deux versions (`fork_review.facing` : `[(card,
    libellé), (card, libellé)]`) — sous la même forme que deux états d'une card (`compared`)."""
    return _facing(app_id, named[0][0], request, [
        {'number': f'card-{card.pk}', 'item': card, 'label': label, 'state': _state(app_id, card, None, as_set=True),
         'ready': getattr(card, 'status', 'SUCCESS') == 'SUCCESS'} for card, label in named])


def _facing(app_id: str, item, request, shown: list) -> dict:
    """Les deux états `shown` — `{number, label, item, state, ready}` —, sous la forme que lit la visionneuse."""
    from wama.common.utils.preview_utils import (_add_server_peaks, _output_preview_data, score_faces,
                                                 with_playback_copy)
    from wama.common.utils.text_diff import aligned_rows
    sides = [{'number': one['number'], 'label': one['label'],
              'face': _output_preview_data(app_id, one['item'], request) if one['ready'] else None} for one in shown]
    states, items = [one['state'] for one in shown], [one['item'] for one in shown]
    texts = [_text_of(side['face']) for side in sides]
    for side in sides:
        if side['face']:
            _add_server_peaks(side['face'])
            with_playback_copy(side['face'], request)
    result = {'first': sides[0], 'second': sides[1],
              'changes': _differences(app_id, item, *states, COMPARED_CHARS),
              'same': bool(states[0]['shas']) and states[0]['shas'] == states[1]['shas']}
    if None not in texts:
        result['text'] = aligned_rows(*texts)
    scores = _score_pairs(*[score_faces(app_id, held, request, side['face']) if side['face'] else []
                            for held, side in zip(items, sides)])
    if scores:
        result['scores'] = scores
    return result


def _score_pairs(first: list, second: list) -> Optional[dict]:
    """Les partitions que les DEUX versions montrent, face par face (`score_faces`) : de quoi les
    graver l'une au-dessus de l'autre sur une ligne, sur un seul axe, avec un seul transport
    (2026-12-05, Fabien : « lancer la lecture et visualiser les pistes alignées sur le temps l'une
    par-dessus l'autre »). `{pairs: [{key, label, first, second}], scripts, styles, sound_banks}` —
    chaque côté `{abc, audios, follows}` ; None quand elles n'en ont aucune en commun."""
    theirs = {face['key']: face for face in second}
    pairs = []
    for face in first:
        other = theirs.get(face['key'])
        if other is None:
            continue
        pairs.append({'key': face['key'], 'label': face['label'],
                      **{side: {k: shown['score'][k] for k in ('abc', 'audios', 'follows')}
                         for side, shown in (('first', face), ('second', other))}})
    if not pairs:
        return None
    served = next(face['score'] for face in first if face['key'] == pairs[0]['key'])
    return {'pairs': pairs, 'output': any(p['key'] == 'output' for p in pairs),
            **{k: served[k] for k in ('scripts', 'styles', 'sound_banks')}}
