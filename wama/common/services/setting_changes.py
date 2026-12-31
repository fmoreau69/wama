"""
Un RÉGLAGE changé est un GESTE de l'historique de sa card (2026-12-27, demande de Fabien : « l'ajout des
infos de date et d'utilisateur qui modifie dans ce qu'on retient dans l'historique des gestes »).

Rien de neuf à côté de l'historique (`card_history`, table `CardGesture`, qui garde déjà qui, quand et où) :
il y manquait le geste le plus courant. C'est le « réglage avant → après » du journal des modifications
(`WAMA_COLLABORATION §2.2`), dans la liste UNIQUE de la card (`§7.0bis`, décision 2), donc défait et rétabli
comme les autres.

UN geste = UN enregistrement (la ⚙, le volet, le lot, le Studio, l'assistant) : `{'gesture': 'set', 'values':
{colonne: [avant, après]}}`. Une colonne d'OPTIONS (une app générée les range toutes en une) se compare, se défait et se rétablit
option par option (`_step`, 2026-12-28) : le geste ne garde que celles qu'il a changées. Ce sont les COLONNES que l'écrivain de l'app a changées, pas les seuls réglages du
schéma : défaire rend aussi ce qu'il en a dérivé. Un fichier n'y entre pas (l'ancien est libéré, il ne
reviendrait pas), ni un lien vers une autre ligne.

Trois lectures : l'historique (`said`), la bande des étapes (`causes_of` : pourquoi une étape est périmée),
la page « Partages » (`changes_by_others`).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: La cible de ces gestes. ⚠ Pas `setting:<nom>`, qui est la PISTE d'un réglage qui varie dans le temps.
TARGET = 'settings'
#: Le nom du geste rangé.
GESTURE = 'set'
#: Un curseur traîné s'enregistre plusieurs fois : les mêmes réglages, par la même personne, au même endroit,
#: à moins de tant de secondes, sont UN geste.
MERGE_SECONDS = 30
#: Au-delà, un texte se range en différence (`card_history.text_patch`), pas en deux copies.
LONG_TEXT = 400
#: Ce qu'une ligne montre d'une valeur, et de combien de réglages.
SHOWN_CHARS, SHOWN_SETTINGS = 24, 3


# ── Ranger ───────────────────────────────────────────────────────────────────────────────────────

def _fields(model) -> dict:
    """`{colonne: champ}` de ce qu'un geste de réglage peut porter — jamais l'état d'exécution de la card."""
    from django.db.models import FileField
    from wama.common.services.revisions import RUN_FIELDS
    return {f.attname: f for f in model._meta.concrete_fields
            if not (f.primary_key or f.is_relation or isinstance(f, FileField) or f.name in RUN_FIELDS
                    or getattr(f, 'auto_now', False) or getattr(f, 'auto_now_add', False))}


def _value(item, field):
    from wama.common.services.revisions import json_safe
    return json_safe(field.value_from_object(item))


def _by_option(name: str, *values) -> bool:
    from wama.common.services.revisions import OPTIONS_CONTAINER
    return name == OPTIONS_CONTAINER and all(isinstance(value, dict) for value in values)


def _changed_options(old: dict, new: dict) -> list:
    return [key for key in {**old, **new} if (key in old, old.get(key)) != (key in new, new.get(key))]


def _pair(name, old, new):
    if _by_option(name, old, new):
        changed = _changed_options(old, new)
        return [{key: held[key] for key in changed if key in held} for held in (old, new)]
    if isinstance(old, str) and isinstance(new, str) and max(len(old), len(new)) > LONG_TEXT:
        from wama.common.services.card_history import text_patch
        return {'patch': text_patch(old, new)}
    return [old, new]


def _stepped(held, present, *, undo: bool):
    """La valeur d'une colonne une fois le geste défait ou refait. Lève `ValueError` quand `present` n'est pas
    l'état que le geste attend."""
    if isinstance(held, dict):
        from wama.common.services.card_history import patch_text
        text = patch_text(present, held.get('patch') or {}, undo=undo) if isinstance(present, str) else None
        if text is None:
            raise ValueError
        return text
    old, new = held
    if present != (new if undo else old):
        raise ValueError
    return old if undo else new


def _step(name: str, held, present, *, undo: bool):
    """`_stepped` d'une colonne ; celle des options, une option à la fois : ce qu'un AUTRE geste, ou l'originale, a changé
    dans la même colonne n'empêche pas de défaire celui-ci, et n'est pas défait avec lui."""
    if not (isinstance(held, (list, tuple)) and _by_option(name, present, *held)):
        return _stepped(held, present, undo=undo)
    here, there = (held[1], held[0]) if undo else held
    out = dict(present)
    for key in _changed_options(here, there):
        if (key in out, out.get(key)) != (key in here, here.get(key)):
            raise ValueError
        if key in there:
            out[key] = there[key]
        else:
            out.pop(key, None)
    return out


def _tells(item, values: dict) -> bool:
    """Ces colonnes disent-elles un réglage ou une entrée qu'un écran nomme ? Une marque interne de l'app (« des
    valeurs ont été personnalisées ») suit le réglage qui l'a posée ; seule, elle n'est pas un geste. Pas davantage un
    curseur vide que le volet remplit de ce qu'il valait déjà (`auto_model.same_intent`)."""
    from wama.common.utils.app_modes import INPUT_TYPES
    schema = _schema(item)
    return any((name in schema or name in INPUT_TYPES) and not _unmoved(item, name, held)
               for name, held in _named({'values': values}).items())


def _unmoved(item, name: str, held) -> bool:
    from wama.common.utils.auto_model import same_intent
    return isinstance(held, (list, tuple)) and same_intent(item._meta.app_label, item, name, *held)


def record(item, before: dict, *, user=None, place: str = 'settings') -> bool:
    """Range ce que l'écriture des réglages de `item` vient de changer depuis `before` (`batch_views.
    columns_snapshot`, pris avant elle). À appeler une fois l'élément enregistré. Ne lève jamais : le réglage est
    enregistré, son historique qui manque se journalise. Rend vrai quand un geste est rangé."""
    from django.db import transaction
    from wama.common.services import card_history
    from wama.common.services.revisions import json_safe
    try:
        if not before or not card_history.ready():
            return False
        # Ce que l'écrivain a changé, et cela seul : une tâche a pu écrire d'autres colonnes entre-temps.
        changed = {name: field for name, field in _fields(type(item)).items()
                   if name in before and json_safe(before[name]) != _value(item, field)}
        if not changed:
            return False
        with transaction.atomic():
            # La valeur RELUE : la base la range à sa façon (un nombre reçu en texte), et défaire la compare à elle.
            saved = type(item)._base_manager.select_for_update().get(pk=item.pk)
            values = {}
            for name, field in changed.items():
                old, new = json_safe(before[name]), _value(saved, field)
                if old != new:
                    values[name] = _pair(name, old, new)
            if not _tells(saved, values):
                return False
            if not _merged(saved, values, user, place):
                card_history.record(item, TARGET, {'gesture': GESTURE, 'values': values}, user=user, place=place)
                card_history.freeze_oldest(item, TARGET)
        return True
    except Exception:
        logger.warning('[réglages] changement de %s non rangé', item, exc_info=True)
        return False


def _merged(item, values: dict, user, place: str) -> bool:
    """Le geste prolonge-t-il le DERNIER de la card (mêmes réglages, même personne, même lieu, à l'instant) ? Il
    s'y fond alors ; revenu à la valeur de départ, il n'y a plus de geste."""
    from django.utils import timezone
    from wama.common.models import CardGesture
    from wama.common.services import card_history
    last, descended = card_history._rows(item).order_by('-acted').first(), place == card_history.ORIGINAL
    if (last is None or last.target != TARGET or last.place != place
            or last.state != (CardGesture.FROZEN if descended else CardGesture.DONE)
            or last.user_id != getattr(card_history._user(user), 'pk', None)
            or (timezone.now() - last.created_at).total_seconds() > MERGE_SECONDS
            or _launched_since(item, last.created_at)):
        return False
    held, fields, joined = last.gesture.get('values') or {}, _fields(type(item)), {}
    ours, theirs = (set(_named({'values': found})) for found in (values, held))
    if not (theirs <= ours or ours <= theirs):                           # le premier a pu entraîner une colonne de plus
        return False
    try:
        for name in {**held, **values}:
            start = now = _value(item, fields[name])
            for step in (values, held):
                start = _step(name, step[name], start, undo=True) if name in step else start
            if start != now:
                joined[name] = (start, now)
    except (KeyError, ValueError):
        return False                       # la colonne a changé entre-temps, hors de l'historique
    if not descended:
        card_history._rows(item).filter(target=TARGET, state=CardGesture.UNDONE).delete()     # la règle d'un geste neuf
    if not _tells(item, joined):
        last.delete()
        return True
    CardGesture.objects.filter(pk=last.pk).update(
        created_at=timezone.now(),
        gesture={'gesture': GESTURE, 'values': {name: _pair(name, *both) for name, both in joined.items()}})
    return True


def _launched_since(item, moment) -> bool:
    """La card est-elle partie depuis `moment` ? Son résultat a pris les réglages de cet instant : le geste qui suit en
    est un autre, sinon la valeur qui l'a produit ne se retrouverait plus dans l'historique."""
    from wama.common.services import process_runs
    return (getattr(item, 'status', None) in process_runs.OPEN_STATES
            or process_runs.lines(item).filter(started_at__gte=moment).exists())


# ── Défaire, rétablir (`card_history.step`) ──────────────────────────────────────────────────────

def applies(item, gesture: dict, *, undo: bool) -> bool:
    """La card est-elle encore dans l'état que ce geste attend pour se défaire (ou se rétablir) ?"""
    fields = _fields(type(item))
    try:
        for name, held in (gesture.get('values') or {}).items():
            _step(name, held, _value(item, fields[name]), undo=undo)
    except (KeyError, ValueError):
        return False
    return True


def settle(item) -> bool:
    """Un réglage réécrit hors de l'historique (une tâche, une version reprise) : le geste qui ne s'applique plus
    se fige (défait, il part), et l'historique passe au suivant au lieu de buter dessus. Vrai s'il y en avait."""
    from wama.common.models import CardGesture
    from wama.common.services import card_history
    rows = card_history._rows(item).filter(target=TARGET)
    fresh, settled = None, False
    for state, undo in ((CardGesture.DONE, True), (CardGesture.UNDONE, False)):
        for row in rows.filter(state=state).order_by('-acted').iterator():
            fresh = fresh or type(item)._base_manager.get(pk=item.pk)
            if applies(fresh, row.gesture, undo=undo):
                break
            settled = True
            if undo:
                CardGesture.objects.filter(pk=row.pk).update(state=CardGesture.FROZEN)
            else:
                row.delete()
    return settled


def stepped(item, gestures: list, *, undo: bool) -> dict:
    """`{colonne: valeur}` une fois ces gestes défaits (ou refaits) dans l'ordre, depuis l'état en base. Rien
    n'est écrit. Lève `EditRefused` quand l'un d'eux ne s'applique plus."""
    from wama.common.utils.media_marks import EditRefused
    fresh, fields, out = type(item)._base_manager.get(pk=item.pk), _fields(type(item)), {}
    try:
        for gesture in gestures:
            for name, held in (gesture.get('values') or {}).items():
                present = out[name] if name in out else _value(fresh, fields[name])
                out[name] = _step(name, held, present, undo=undo)
    except (KeyError, ValueError):
        raise EditRefused("Un réglage a été réécrit entre ces gestes, hors de l'historique : ils ne se "
                          f"{'défont' if undo else 'rétablissent'} pas d'un coup sans perdre cette écriture.")
    return out


def by_setting(values: dict) -> dict:
    """`{réglage: valeur}` de ces colonnes, tel qu'un formulaire de réglages le prend (la page d'édition)."""
    from wama.common.services.revisions import OPTIONS_CONTAINER
    out = {name: value for name, value in values.items() if name != OPTIONS_CONTAINER}
    options = values.get(OPTIONS_CONTAINER)
    return {**(options if isinstance(options, dict) else {}), **out}


def write(item, values: dict) -> None:
    """Pose et enregistre ce que `stepped` a rendu, avec ce qu'un réglage entraîne hors de l'élément — la même fin
    que tout écrivain de réglages (`batch_views.settings_saved`), sans ranger de geste."""
    from wama.common.utils.batch_views import columns_snapshot, settings_saved
    from wama.common.utils.derived_cards import settings_follow
    fields = _fields(type(item))
    fresh = type(item)._base_manager.get(pk=item.pk)
    before = columns_snapshot(fresh)
    for name, value in values.items():
        value = fields[name].to_python(value)
        setattr(fresh, name, value)
        setattr(item, name, value)
    names = [fields[name].name for name in values]
    fresh.save(update_fields=names)
    settings_saved(fresh, names)
    settings_follow(fresh, before)


# ── Dire ─────────────────────────────────────────────────────────────────────────────────────────

def _schema(item) -> dict:
    """`{réglage: déclaration}` de ce qu'un écran montre, au domaine de la card."""
    from wama.common.utils.app_modes import element_schema
    try:
        return {p['name']: p for p in element_schema(item) if p.get('name') and p.get('type') != 'hidden'}
    except Exception:
        return {}


def shown_pair(item, name: str, old, new, schema: dict = None) -> dict:
    """`{name, label, before, after}` d'un réglage passé de `old` à `new`, au libellé du schéma et aux valeurs que
    la card montre. `{}` quand un écran ne le montre pas, ou que les deux se liraient pareil."""
    from wama.common.services.version_compare import shown_value, texts_apart
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.utils.port_fields import port_of_field
    field = (_schema(item) if schema is None else schema).get(name)
    if field is None:                            # une étape surveille le fichier par sa COLONNE ou par son port
        name = port_of_field(item, name) or name
    if field is not None:
        label = field.get('label') or name
        if all(isinstance(v, str) and len(v) > SHOWN_CHARS for v in (old, new)):
            before, after = texts_apart(old, new, SHOWN_CHARS)
        else:
            before, after = (shown_value(field, v, item, SHOWN_CHARS) for v in (old, new))
    elif name in INPUT_TYPES:                    # une ENTRÉE surveillée : le nom de son fichier
        import posixpath
        label = INPUT_TYPES[name].get('label') or name
        before, after = (', '.join(posixpath.basename(str(p)) for p in ([v] if isinstance(v, str) else v or ()))
                         or '—' for v in (old, new))
    else:
        return {}
    return {} if before == after else {'name': name, 'label': str(label), 'before': before, 'after': after}


def _named(gesture: dict) -> dict:
    """`{réglage: valeurs}` d'un geste : une colonne d'options se lit réglage par réglage."""
    from wama.common.services.revisions import OPTIONS_CONTAINER
    out = {}
    for name, held in (gesture.get('values') or {}).items():
        if name == OPTIONS_CONTAINER and isinstance(held, (list, tuple)) and all(isinstance(v, dict) for v in held):
            old, new = held
            out.update({key: [old.get(key), new.get(key)] for key in {**old, **new}
                        if old.get(key) != new.get(key)})
        else:
            out[name] = held
    return out


def what_changed(item, gesture: dict, schema: dict = None) -> list:
    """`[{name, label, before, after}]` : ce qu'un geste a changé, tel qu'un écran le dit."""
    schema = _schema(item) if schema is None else schema
    out = []
    for name, held in _named(gesture).items():
        if _unmoved(item, name, held):
            continue
        if isinstance(held, dict):
            patch = held.get('patch') or {}
            held = [patch.get('old', ''), patch.get('new', '')]
        found = shown_pair(item, name, *held, schema=schema)
        if found:
            out.append(found)
    return out


def sentence(changes: list) -> str:
    """« Flou : 21 → 75 · Format : JPG → Original · +2 »."""
    said = [f"{c['label']} : {c['before']} → {c['after']}" for c in changes[:SHOWN_SETTINGS]]
    more = len(changes) - len(said)
    return ' · '.join(said + ([f'+{more}'] if more else []))


def said(item, gesture: dict, schema: dict = None) -> dict:
    """Ce qu'une ligne de l'historique dit d'un geste de réglage : `{label, said}`."""
    changes = what_changed(item, gesture, schema)
    if len(changes) == 1:
        return {'label': changes[0]['label'], 'said': f"{changes[0]['before']} → {changes[0]['after']}"}
    return {'label': f'{len(changes)} réglages' if changes else 'Réglages', 'said': sentence(changes)}


# ── Pourquoi une étape est périmée (`AppPipeline.card_rows`) ─────────────────────────────────────

#: Les gestes de réglage d'une card, lus une fois pour la page (`preload`).
MEMO = '_setting_changes'
#: … et les cards de cette page.
TOGETHER = '_setting_changes_together'


def preload(items) -> None:
    """Ces cards (même modèle) se lisent ENSEMBLE : la première étape périmée lit leurs gestes de réglage en UNE
    requête, du plus récent au plus ancien ; une page sans étape périmée n'en fait aucune."""
    for item in items:
        item.__dict__.pop(MEMO, None)
        item.__dict__[TOGETHER] = items


def _rows_of(item) -> list:
    if MEMO not in item.__dict__:
        together = item.__dict__.get(TOGETHER) or [item]
        found = _changes_by_item(together)
        for one in together:
            one.__dict__[MEMO] = found.get(str(one.pk), [])
    return item.__dict__[MEMO]


def _changes_by_item(items) -> dict:
    from wama.common.models import CardGesture
    from wama.common.services import card_history
    from wama.common.services.process_runs import address
    items = list(items)
    if not items or not card_history.ready():
        return {}
    where = {key: value for key, value in address(items[0]).items() if key != 'object_id'}
    out = {}
    try:
        for row in (CardGesture.objects.filter(**where, object_id__in=[str(i.pk) for i in items], version=0,
                                               target=TARGET)
                    .exclude(state=CardGesture.UNDONE).select_related('user').order_by('-seq')):
            out.setdefault(row.object_id, []).append(row)
    except Exception:
        logger.warning('[réglages] changements illisibles', exc_info=True)
    return out


def causes_of(item, taken: dict, now: dict, since=None, schema: dict = None) -> list:
    """Les réglages dont le changement a périmé une étape : `taken`, la photo de son lancement, contre `now`, celle
    d'aujourd'hui. `[{name, label, before, after, at, by}]`. `at` et `by` viennent du geste qui a posé la valeur
    présente depuis `since` (le lancement) ; sans lui — un changement d'avant l'historique, ou écrit par une tâche —
    ils restent vides : rien n'est inventé. Un réglage sans effet, avant comme après (la ⚙ ne le montre pas), ne se dit
    que seul en cause : il a périmé l'étape quand même."""
    from wama.common.utils.param_schema import _show_if_met
    schema, out, idle = _schema(item) if schema is None else schema, [], []
    for name, old in (taken or {}).items():
        if name.startswith('@') or name not in now or now[name] == old:
            continue
        field = schema.get(name) or {}
        off = field.get('show_if') and not any(_show_if_met(field['show_if'], {**vars(item), **values})
                                               for values in (taken, now))
        found = shown_pair(item, name, old, now[name], schema=schema)
        if found:
            (idle if off else out).append({**found, **_author(item, name, now[name], since)})
    return out or idle


def _author(item, name: str, value, since) -> dict:
    """Quand, et par qui — le nom seulement si la card a reçu des réglages de quelqu'un d'autre que son
    propriétaire : seul sur sa card, on n'a pas besoin de lire son propre nom."""
    from wama.common.models import owner_id_of
    rows = _rows_of(item)
    for row in rows:
        held = _named(row.gesture).get(name)
        if held is None:
            continue
        if (since is not None and row.created_at < since) or (isinstance(held, list) and held[1] != value):
            break
        several = {r.user_id for r in rows if r.user_id} - {owner_id_of(item)}
        return {'at': row.created_at, 'by': row.user.username if several and row.user_id else ''}
    return {'at': None, 'by': ''}


def _when(change: dict) -> str:
    """« le 27/12 à 10:12, par X » — la date et l'auteur quand on les connaît, '' sinon."""
    from django.utils import timezone
    said = [timezone.localtime(change['at']).strftime('le %d/%m à %H:%M')] if change.get('at') else []
    return ', '.join(said + ([f"par {change['by']}"] if change.get('by') else []))


def explained(changes: list) -> dict:
    """Ce qu'une étape périmée dit des réglages qui l'ont périmée : `{short, detail, title}` — le petit texte de la
    ligne (un réglage, et combien d'autres), ce qui s'y ajoute dépliée, tout au survol."""
    if not changes:
        return {}
    first, more = changes[0], len(changes) - 1
    return {'short': f"{first['label']} : {first['before']} → {first['after']}" + (f' (+{more})' if more else ''),
            'detail': _when(first),
            'title': 'Réglages changés depuis ce résultat — ' + ' ; '.join(
                f"{c['label']} : {c['before']} → {c['after']}" + (f" ({_when(c)})" if _when(c) else '')
                for c in changes)}


# ── Ce que les AUTRES ont changé (page « Partages ») ─────────────────────────────────────────────

def changes_by_others(groups, viewer, since=()) -> list:
    """Pour chaque groupe de cards (une card seule, ou celles d'un lot), ce que quelqu'un d'AUTRE que `viewer` y a
    fait : `{count, by, at, said, item}` — combien de gestes, et le dernier, de l'historique entier, pas des seuls
    réglages ; `{}` quand personne d'autre n'y a touché. `since` : pour chaque groupe, depuis quand il est partagé —
    avant, ce n'était pas un travail commun, et une card copiée porte les gestes de son origine (None : date
    inconnue, tout compte). Une requête par modèle, une par groupe touché."""
    from wama.common.models import CardGesture
    from wama.common.services import card_history
    from wama.common.services.process_runs import address
    from wama.common.utils.scoping import can_edit
    groups = [list(group) for group in groups]
    since = list(since) or [None] * len(groups)
    if not card_history.ready():
        return [{} for _group in groups]
    by_model, found = {}, {}
    for item in (item for group in groups for item in group):
        by_model.setdefault(type(item), {})[str(item.pk)] = item
    for model, held in by_model.items():
        where = {k: v for k, v in address(next(iter(held.values()))).items() if k != 'object_id'}
        for row in (CardGesture.objects.filter(**where, object_id__in=list(held), version=0, user__isnull=False)
                    .exclude(user_id=viewer.pk).exclude(state=CardGesture.UNDONE)
                    .exclude(place__in=('migrated', card_history.ORIGINAL, card_history.TAKEN))      # pas un travail fait sur CETTE card
                    .values_list('object_id', 'created_at', 'seq', 'pk')):
            found.setdefault((model, row[0]), []).append(row[1:])
    out = []
    for group, start in zip(groups, since):
        rows = [(row, item) for item in group for row in found.get((type(item), str(item.pk)), ())
                if start is None or row[0] >= start]
        if not rows:
            out.append({})
            continue
        last, item = max(rows, key=lambda one: one[0])
        last = CardGesture.objects.select_related('user').get(pk=last[2])
        out.append({'count': len(rows), 'by': last.user.username, 'at': last.created_at,
                    'said': card_history.said_of(item, last, removed=can_edit(viewer, item)), 'item': item})
    return out
