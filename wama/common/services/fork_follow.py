"""
Une VERSION suit l'originale (`WAMA_COLLABORATION §3bis.4`, étape 2, 2026-12-28 ; règle M1 de Fabien) : ce que la
personne n'a pas changé chez elle continue de descendre — un réglage, une entrée, une piste, un résultat —, ce qu'elle
a changé est à elle, un résultat qu'elle a relancé aussi, même si son passage échoue ou s'arrête. C'est la règle de la
mère et de ses filles d'un lot (`batch_settings.own_settings`) : une valeur est PROPRE quand elle diffère de la référence ; celle que l'originale
rejoint cesse de l'être.

La référence est la PHOTO de ce que la version a reçu en dernier (`LineageLink.received`), prise à sa naissance
(`photograph`) et remise à jour à chaque descente — même pour une valeur propre : la personne qui choisit exprès
l'ancienne valeur de l'originale la garde. Défaire son propre geste, lui, rend la valeur au suivi (`given_back`).

`changed(card)` se pose après toute écriture d'une card, là où chacune finit : les réglages
(`batch_views.settings_saved`), les pistes (`setting_tracks._save`), les entrées et leurs gestes (`port_fields`), les
étapes ajoutées (`card_pipelines.set_added`), une page d'édition (`surface_views.write_edited`), un résultat importé
(`result_evaluation`), une révision hors passage, la fin d'un passage (`task_skeleton`). Rien n'est à écrire par app.
Dans la requête de qui enregistre, UNE version suit sur place (50 à 240 ms, mesuré le 2026-12-28) ; les autres suivent dans une
tâche (`common.follow_original`), pour que l'attente ne grandisse pas avec le nombre de personnes. Une page ouverte par la
personne apprend ce qui est descendu à sa relecture des notifications (`moved_since`).
La descente compare des ÉTATS : la rejouer ne change rien. Pendant qu'une version est traitée rien ne descend : son
passage finirait sur une autre entrée que celle qu'il a commencée ; sa fin la rattrape.

Se DÉTACHER : la version ne suit que tant que la personne peut encore changer l'originale (`scoping.can_change`). Partage
retiré, originale effacée ou version cédée : elle reste, dans son état ; le droit rendu, elle rattrape."""
from __future__ import annotations

import logging
from functools import partial

from django.db import transaction

logger = logging.getLogger(__name__)


# ── Lire l'état d'une card ─────────────────────────────────────────────────────────────

def _surface(card) -> str:
    from wama.common.utils.detail_registry import DetailRegistry
    return DetailRegistry.surface_or_label(type(card))


def _fingerprint(value) -> str:
    import json
    from wama.common.services.revisions import json_safe, text_fingerprint
    return text_fingerprint(json.dumps(json_safe(value), sort_keys=True, ensure_ascii=False))


def _input_columns(model) -> set:
    """Les colonnes FICHIER où la card range une entrée (`port_fields` : déclarées, ou homonymes d'un port)."""
    from django.db.models import FileField
    from wama.common.utils.app_modes import INPUT_TYPES
    from wama.common.utils.port_fields import port_field_map
    names = {*port_field_map(model).values(), *INPUT_TYPES}
    return {f.name for f in model._meta.concrete_fields if f.name in names and isinstance(f, FileField)}


def _result_columns(card) -> list:
    """Les colonnes du résultat, corrections à la main comprises (ce qu'une page d'édition écrit, `Surface`)."""
    from wama.common import surfaces
    from wama.common.services import revisions
    from wama.common.utils.output_formats import NATIVE_FIELD
    model = type(card)
    edited = [name for found in surfaces.surfaces_of(model._meta.app_label)
              if found.model.lower() == model._meta.label_lower for name in (*found.fields, *found.also_edits)]
    names = dict.fromkeys([*revisions._result_names(_surface(card), card), NATIVE_FIELD, *edited])
    return [name for name in names if name in revisions._columns(model) and name not in _input_columns(model)]


def _settings(card) -> dict:
    """`{colonne ou option: valeur}` de tout ce que la card tient hors de ses fichiers et de son résultat : ses réglages
    (`_setting_names`), qui descendent dès qu'ils changent, et ses FAITS (nom, durée, titre…), qui descendent avec
    l'entrée ou le résultat dont ils parlent (`_descend_facts`). Jamais ce qui est à la card seule : sa visibilité,
    son rôle, ses versions, sa place dans son lot."""
    from wama.common.services import revisions
    from wama.common.services.setting_changes import _fields, _value
    from wama.common.utils.batch_common import _order_field
    from wama.common.utils.port_fields import instruction_fields
    aside = {_order_field(type(card), True), *_result_columns(card), revisions.VERSIONS_FIELD, revisions.KEPT_FIELD, 'visibility', 'derived_role',
             *(revisions._restored_facts(card) - set(instruction_fields(type(card)).values()))}
    values = {name: _value(card, field) for name, field in _fields(type(card)).items() if name not in aside}
    options = values.pop(revisions.OPTIONS_CONTAINER, None)
    return {**(options if isinstance(options, dict) else {}), **values}


def _gesture_rows(card):
    from wama.common.services import card_history
    from wama.common.services.setting_changes import TARGET
    return card_history._rows(card).filter(target=TARGET) if card_history.ready() else ()


def _setting_names(original) -> set:
    """Ce qu'un réglage DÉCLARÉ nomme : le schéma de la card, ses options, ses consignes, le texte saisi — et ce qu'un
    enregistrement de réglages a changé avec eux (la marque interne d'une app suit le réglage qui l'a posée)."""
    from wama.common.services import revisions
    from wama.common.services.setting_changes import _named
    from wama.common.utils.port_fields import instruction_fields, typed_content_cache
    model = type(original)
    names = {*revisions.settings_snapshot(_surface(original), original), *instruction_fields(model).values(),
             typed_content_cache(model)}
    options = getattr(original, revisions.OPTIONS_CONTAINER, None)
    names |= set(options) if isinstance(options, dict) else set()
    for row in _gesture_rows(original):
        names |= set(_named(row.gesture))
    return names


def _inputs(card) -> dict:
    """`{colonne ou port de la table: [fichiers]}`."""
    from wama.common.utils.port_fields import input_rows, table_ports
    found = {name: [rel] if (rel := getattr(getattr(card, name), 'name', '') or '') else []
             for name in _input_columns(type(card))}
    rows = input_rows(card)
    return {**found, **{port: [row.file.name for row in rows if row.port == port and row.file]
                        for port in table_ports(card)}}


def _tracks(card) -> dict:
    """`{réglage: empreinte}` de ses pistes : courbe, mode, base."""
    from wama.common.models import SettingTrack
    from wama.common.services.process_runs import address
    return {name: _fingerprint([keys, mode, history]) for name, keys, mode, history in
            SettingTrack.objects.filter(**address(card)).values_list('name', 'keys', 'mode', 'history')}


def _edits(card) -> dict:
    """`{cible de l'historique: (port, rang, piste, gestes)}` — ce que la card fait des pistes de ses fichiers."""
    from wama.common.utils.media_marks import PLACE_SEP, card_uses
    from wama.common.utils.port_fields import input_rows, port_edits
    if not any(row.edits for row in input_rows(card)):
        return {}
    return {f"{use['place']}{PLACE_SEP}{track}": (use['port'], use['rank'], track, edits)
            for use in card_uses(card) if use['port'] is not None
            for track, edits in port_edits(card, use['port'], use['rank']).items()}


def _added(card) -> str:
    """L'empreinte des étapes que la card ajoute au pipeline de son app. '' : aucune."""
    from wama.common.services.card_pipelines import _rows
    body = (_rows([card]).get(str(card.pk)) or (None, None))[0]
    return _fingerprint(body) if body else ''


def _files(card, names) -> dict:
    """`{fichier: champ}` des résultats de la card."""
    from wama.common.services import revisions
    found = {}
    for name in names:
        value = getattr(card, name, None)
        for rel in ([value.name] if getattr(value, 'name', '') else revisions._listed(card, name)):
            found.setdefault(rel, name)
    return found


def _result(card, *, own: bool) -> dict:
    """L'état du résultat : ses textes, ses lignes rattachées (tours de parole), ses fichiers — un fichier renommé ou mis
    de côté l'est aussi dans la photo (`file_references.repoint`). Pour l'originale (`own` faux), son passage et ce que
    son app dit de lui aussi (« correction terminée ») ; garder une version de la sienne n'est pas en changer."""
    from wama.common.services import revisions
    from wama.common.utils.batch_views import element_declaration
    from wama.common.utils.port_fields import instruction_fields
    names, last = _result_columns(card), None if own else revisions.current_revision(_surface(card), card)
    linked = [[revisions._row_data(row, ()) for row in getattr(card, rel.get_accessor_name()).order_by('pk')]
              for rel in revisions.linked_rows(type(card))]
    facts = () if own else (set((element_declaration(type(card)) or {}).get('reset_on_duplicate') or ())
                            - {*names, *instruction_fields(type(card)).values(), *revisions.RUN_FIELDS})
    return {'number': last.number if last is not None else None,
            'linked': _fingerprint(linked) if any(linked) else '',
            'facts': _fingerprint({name: str(getattr(card, name, None)) for name in facts}) if facts else '',
            'values': {name: _fingerprint(getattr(card, name, None)) for name in names
                       if not revisions._carries_files(card, name)},
            'files': sorted(_files(card, names))}


def _differs(now: dict, got: dict) -> bool:
    values = got.get('values') or {}
    return (any(now[name] != got.get(name) for name in ('number', 'linked', 'facts'))
            or bool(set(now['files']) - set(got.get('files') or ()))
            or any(name in values and values[name] != held for name, held in now['values'].items()))


# ── La photo ───────────────────────────────────────────────────────────────────

def _photo(original, version, got: dict = None) -> dict:
    """Ce que la version a reçu de l'originale telle qu'elle est ; `got` : la photo d'avant, dont on garde ce qui ne
    descend pas (une colonne qu'aucun réglage ne nommait encore, un résultat qui n'est pas descendu)."""
    names, settings = _setting_names(original), _settings(original)
    source, own = _inputs(original), _inputs(version)
    return {
        'settings': settings if got is None else {
            **settings, **{name: value for name, value in (got.get('settings') or {}).items() if name not in names}},
        'inputs': {unit: {'own': own.get(unit) or [], 'source': files} for unit, files in source.items()},
        'tracks': _tracks(original),
        'edits': {target: _fingerprint(held[3]) for target, held in _edits(original).items()},
        'pipeline': _added(original),
        'result': {'own': _result(version, own=True), 'source': _result(original, own=False)} if got is None
        else got.get('result'),
        # Un résultat repris par le propriétaire, et resté à la personne (`fork_review`).
        **({'taken': got['taken']} if got and got.get('taken') else {})}


def photograph(original, version) -> None:
    """À la naissance de la version : elle vient de tout recevoir."""
    from wama.common.services.forks import _links
    _links(type(version), [version.pk], side='derived').update(received=_photo(original, version))


# ── Ce qui est à la personne ───────────────────────────────────────────────────────────

def _own(original, version, got: dict) -> dict:
    """Ce que la personne a changé dans SA version, par nature. Une valeur égale à celle de l'originale n'est pas une
    valeur propre, d'où qu'elle vienne."""
    from wama.common.services import process_runs
    from wama.common.services.setting_changes import _schema
    present, here, held = _settings(original), _settings(version), got.get('settings') or {}
    schema = _schema(version)
    # Une option que l'originale n'a pas, ou n'avait pas, vaut chez elle sa valeur par défaut.
    default = {name: (schema.get(name) or {}).get('default') for name in _setting_names(original) | _setting_names(version)}
    settings = {name for name in default if name in here and here[name] != present.get(name, default[name])
                and here[name] != held.get(name, default[name])}

    def hers(now, source, received):
        return now != received and now != source
    tracks_here, tracks_there = _tracks(version), _tracks(original)
    tracks = {name for name in {*tracks_here, *tracks_there}
              if hers(tracks_here.get(name), tracks_there.get(name), (got.get('tracks') or {}).get(name))}
    edits_here, edits_there = ({target: (line[0], _fingerprint(line[3])) for target, line in _edits(card).items()}
                               for card in (version, original))
    edits = {target for target in {*edits_here, *edits_there}
             if hers(edits_here.get(target, (0, None))[1], edits_there.get(target, (0, None))[1],
                     (got.get('edits') or {}).get(target))}
    # Un fichier dont elle a marqué les pistes est à elle.
    marked = {(edits_here.get(target) or edits_there[target])[0] for target in edits}
    now, there, inputs = _inputs(version), _inputs(original), set()
    for unit, files in now.items():
        received = (got.get('inputs') or {}).get(unit) or {}
        if unit in marked or _column_of(version, marked, unit) or (
                files != (received.get('own') or []) and files != there.get(unit)):
            inputs.add(unit)
    result = (getattr(version, 'status', None) in process_runs.OPEN_STATES
              or process_runs.lines(version).exclude(task_id='').exists()
              or _differs(_result(version, own=True), (got.get('result') or {}).get('own') or {}))
    added = _added(version)
    return {'settings': settings, 'tracks': tracks, 'edits': edits, 'inputs': inputs, 'result': result,
            'pipeline': added != (got.get('pipeline') or '') and added != _added(original)}


def _unit_of(card, port) -> str:
    """L'entrée où ce port se range, au nom qu'`_inputs` lui donne : sa colonne, ou lui-même."""
    from wama.common.utils.port_fields import port_field
    column = port_field(card, port)
    return column if column in _input_columns(type(card)) else port


def _column_of(card, ports, unit) -> bool:
    from wama.common.utils.port_fields import port_field
    return any(port_field(card, port) == unit for port in ports)


# ── Descendre ───────────────────────────────────────────────────────────────────

def changed(card) -> None:
    """`card` vient d'être écrite : ses versions la suivent, une fois l'écriture enregistrée. Ne lève jamais : le geste
    est fait, une descente qui échoue se journalise et se rattrape au changement suivant."""
    if getattr(card, 'pk', None) is not None:
        transaction.on_commit(partial(_followed_by_versions, type(card), card.pk), robust=True)


def ended(card) -> None:
    """Le passage de `card` a pris fin : ce qui attendait pendant qu'elle tournait descend, puis ses versions suivent."""
    from wama.common.services.forks import _links
    for link in _links(type(card), [card.pk], side='derived').values_list('pk', flat=True):
        transaction.on_commit(partial(_caught_up, link), robust=True)
    changed(card)


def right_given(objects) -> None:
    """Le droit de changer ces cards — ou celles de ces lots — vient d'être donné, par quelque porte que ce soit : la
    version que la personne avait gardée rattrape. Une fois le droit enregistré, et sans jamais le défaire."""
    transaction.on_commit(partial(_right_given, list(objects)), robust=True)


def _right_given(objects) -> None:
    from wama.common.services.card_transfer import lots_among
    from wama.common.utils.batch_common import batch_elements
    for card in [*objects, *(card for lot, model in lots_among(objects) for card in batch_elements(lot, model))]:
        changed(card)


def _followed_by_versions(model, pk) -> None:
    from celery import current_task

    from wama.common.services.forks import _links
    from wama.common.tasks import follow_original_task
    links = list(_links(model, [pk], side='source').order_by('pk').values_list('pk', flat=True))
    here = links if current_task else links[:1]         # dans un worker, personne n'attend
    for link in here:
        _caught_up(link)
    if links[len(here):]:
        try:
            follow_original_task.delay(links[len(here):])
        except Exception:                               # file d'attente injoignable : elles suivent ici
            logger.warning('[versions] descente non confiée à une tâche', exc_info=True)
            for link in links[len(here):]:
                _caught_up(link)


def _caught_up(link_pk) -> None:
    try:
        catch_up(link_pk)
    except Exception:
        logger.warning('[versions] la version du lien %s ne suit pas l\'originale', link_pk, exc_info=True)


def _both(link):
    """`(originale, version)` tant que la version suit : les deux cards existent, elle est à qui l'a créée, et cette
    personne peut encore changer l'originale. `(None, version)` sinon."""
    from django.apps import apps
    from wama.common.models import owner_id_of
    from wama.common.utils.scoping import can_change
    try:
        model = apps.get_model(link.derived_app, link.derived_object_type)
        found = model._base_manager.in_bulk([int(link.source_object_id), int(link.derived_object_id)])
    except (LookupError, ValueError):
        return None, None
    original, version = found.get(int(link.source_object_id)), found.get(int(link.derived_object_id))
    if version is None or original is None or link.user is None or owner_id_of(version) != link.user_id \
            or not can_change(link.user, original):
        return None, version
    return original, version


def catch_up(link_pk) -> bool:
    """La version de ce lien reçoit ce que l'originale a de neuf, sauf ce qui est à la personne. Rend vrai si elle a
    changé."""
    from wama.common.models import LineageLink
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.services.revisions import limits_after
    from wama.common.utils.media_paths import copies_undone_on_failure
    gone, moved = {}, []
    with limits_after() as limits, copies_undone_on_failure(), transaction.atomic():
        link = LineageLink.objects.select_for_update(of=('self',)).select_related('user').filter(pk=link_pk).first()
        original, version = _both(link) if link is not None else (None, None)
        if original is None:
            return False
        version = type(version)._base_manager.select_for_update().get(pk=version.pk)
        if getattr(version, 'status', None) in OPEN_STATES:
            return False                # `ended` la rattrape
        got = link.received
        if got is None:                 # une version d'avant le suivi : elle suit à partir d'aujourd'hui
            photograph(original, version)
            return False
        own = _own(original, version, got)
        waiting = {}                    # ce qui n'a pas pu descendre se retente au changement suivant
        moved += _descend_inputs(original, version, got, own, waiting)
        moved += _descend_settings(original, version, own)
        moved += _descend_tracks(original, version, own)
        moved += _descend_edits(original, version, own, waiting)
        moved += _descend_pipeline(original, version, own)
        photo = _photo(original, version, got)
        # Une entrée à elle garde la photo de ce qu'elle a remplacé : c'est à cela que la sienne se compare.
        for nature, name in [*waiting, *(('inputs', unit) for unit in own['inputs'])]:
            photo[nature].pop(name, None)
            if name in (got.get(nature) or {}):
                photo[nature][name] = got[nature][name]
        if not own['result'] and _result_ready(original, got):
            gone = _descend_result(original, version, got)
            limits.clear()              # sa limite s'appliquera à ses gestes à elle
            photo['result'] = {'own': _result(version, own=True), 'source': _result(original, own=False)}
            moved.append('result')
        laid = 'result' in moved or any(unit in photo['inputs'] for unit in moved)
        if laid:
            photo['settings'].update(_descend_facts(original, version, got))
        if photo != got:
            LineageLink.objects.filter(pk=link.pk).update(received=photo)
    if moved:
        _settled(version, gone, measured=laid)
        _tell_pages(version)
        changed(version)                # sa version peut en avoir, elle aussi
    return bool(moved)


#: Ce qui est descendu chez une personne, pour ses pages ouvertes : gardé un jour, une page mise en veille le lit au retour.
MOVED_SECONDS = 86400


def _moved_key(user_id) -> str:
    return f'fork_follow:moved:{user_id}'


def told_to_others(card, user) -> None:
    """`user` vient de changer `card` (un geste de son historique, fait ou défait) : les pages ouvertes des AUTRES qui
    la partagent — son propriétaire, ceux qui y collaborent ou la lisent — la relisent (2026-12-31,
    `WAMA_COLLABORATION §6.4`). Qui en a SA version l'apprend par elle (`changed`). Une fois l'écriture enregistrée ; ne lève jamais."""
    transaction.on_commit(partial(_told_to_others, card, getattr(user, 'pk', None)), robust=True)


def _told_to_others(card, me) -> None:
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import people_at
    from wama.common.services.forks import owners_of_forks
    try:
        people = {getattr(card, 'user_id', None), *people_at(card, *ObjectGrant.VISIBLE_LEVELS)} - {None, me}
        people -= owners_of_forks(card) if people else set()
    except Exception:
        logger.warning('[versions] personnes de %s illisibles', card.pk, exc_info=True)
        return
    for person in people:
        _tell_pages(card, person)
    if getattr(card, 'visibility', PRIVATE) != PRIVATE:
        _tell_pages(card, SCOPED, me)


#: Partagée à une unité, à un projet, à tous : personne n'est nommé. Ce qui a bougé se dit une fois pour toutes ces cards,
#: et chaque page n'en retient que celles que la personne voit (`moved_since`).
SCOPED, PRIVATE = 'scoped', 'private'


def _tell_pages(version, person=None, by=None) -> None:
    """La card vient de recevoir quelque chose : les pages ouvertes de `person` — son propriétaire par défaut — la relisent. Ne lève jamais."""
    import time

    from django.core.cache import cache
    from wama.common.utils.cache_entry import one_writer
    key = _moved_key(person or version.user_id)
    try:
        with one_writer(key, what='cards qui ont suivi leur originale'):
            now, held = time.time(), cache.get(key) or {}
            held = {card: at for card, at in held.items() if now - at < MOVED_SECONDS}
            named = (_surface(version), version.pk, *([version._meta.label, by] if person == SCOPED else []))
            cache.set(key, {**held, named: now}, MOVED_SECONDS)
    except Exception:
        logger.warning('[versions] descente vers %s non dite aux pages', version.pk, exc_info=True)


def moved_since(user, moment) -> dict:
    """`{at, cards: [{surface, pk}]}` : les versions de `user` où quelque chose est descendu depuis `moment` (un `at` rendu
    plus tôt ; None : rien, seulement l'heure)."""
    import time

    from django.core.cache import cache
    at = time.time() - 2                # une descente écrite pendant cette lecture se redit : la relire ne coûte rien
    if moment is None:
        return {'at': at, 'cards': []}
    held, scoped = cache.get(_moved_key(user.pk)) or {}, cache.get(_moved_key(SCOPED)) or {}
    cards = {card for card, when in held.items() if when >= moment}
    return {'at': at, 'cards': [{'surface': surface, 'pk': pk} for surface, pk in
                                sorted(cards | _seen_among(user, [card for card, when in scoped.items() if when >= moment]))]}


def _seen_among(user, moved: list) -> set:
    """Parmi ces cards partagées à une portée (`(surface, pk, modèle, qui a écrit)`), celles que `user` voit et qu'un
    autre que lui a changées."""
    from django.apps import apps

    from wama.common.utils.scoping import listable_by
    by_model, seen = {}, set()
    for surface, pk, label, by in moved:
        if by != user.pk:
            by_model.setdefault(label, {})[pk] = surface
    for label, found in by_model.items():
        try:
            model = apps.get_model(label)
        except LookupError:                             # une app retirée depuis (une jumelle du bac à sable)
            continue
        rows = listable_by(model.objects.filter(pk__in=found), user)
        seen |= {(found[pk], pk) for pk in rows.values_list('pk', flat=True)}
    return seen


def _descend_inputs(original, version, got, own, waiting) -> list:
    """Les entrées remplacées chez l'originale. Le fichier que la version lâche est libéré pour qui il appartient ; un
    fichier que rien ne lit (dossier connecté coupé), ou dont la copie échoue, attend."""
    from wama.common.utils.media_paths import copies_undone_on_failure
    there, moved = _inputs(original), []
    for unit, files in there.items():
        received = (got.get('inputs') or {}).get(unit) or {}
        if unit in own['inputs'] or files == received.get('source', []):
            continue
        if not all(map(_readable, files)):
            waiting['inputs', unit] = True
            continue
        try:
            with copies_undone_on_failure(), transaction.atomic():
                _lay_input(original, version, unit, files)
        except OSError as failed:
            logger.warning('[versions] entrée %s de %s non descendue : %s', unit, version.pk, failed)
            waiting['inputs', unit] = True
            if unit in _input_columns(type(version)):       # la base est revenue à son fichier, l'instance aussi
                version.refresh_from_db(fields=[unit])
            continue
        moved.append(unit)
    return moved


def _lay_input(original, version, unit, files) -> None:
    from wama.common.utils import port_fields, queue_duplication
    from wama.common.utils.provenance import copy_provenance, forget_provenance
    named = {unit}
    if unit in _input_columns(type(version)):
        queue_duplication.release_card_file(version, unit)
        setattr(version, unit, files[0] if files else '')
        version.save(update_fields=[unit])
        forget_provenance(version, unit)
        queue_duplication._copy_files_to(version, version.user, only=lambda rel: (
            rel in files and queue_duplication._not_in_media(rel)))
        if any(map(queue_duplication._not_in_media, _inputs(version)[unit])):
            raise OSError('ce fichier n\'a pas pu être recopié')
    else:
        rows = list(port_fields.input_rows(original, unit))
        named = {port_fields.port_provenance_field(row.port, row.rank) for row in rows}
        port_fields.release_inputs(version, unit)
        port_fields.forget_port_provenance(version, unit)
        if port_fields.copy_inputs(original, version, own_files=queue_duplication._not_in_media,
                                   port=unit) < len(rows):
            raise OSError('les fichiers de ce port n\'ont pas tous pu être recopiés')
    copy_provenance(original, version, fields=named)


def _descend_pipeline(original, version, own) -> list:
    from wama.common.services import card_pipelines
    if own['pipeline'] or _added(original) == _added(version):
        return []
    if not card_pipelines.copy(original, version):
        card_pipelines.forget(version)
    return ['pipeline']


def _readable(rel: str) -> bool:
    import os
    from wama.common.services.light_inputs import read_path
    return os.path.isfile(read_path(rel))


def _descend_settings(original, version, own, *, place: str = '', user=None) -> list:
    """Les réglages que l'originale a changés. `place`, `user` : le lieu et l'auteur du geste — « Reprendre » (`fork_review`)
    est un geste du propriétaire, qu'il défait ; ce qui descend est figé, sous l'auteur du dernier geste de l'originale."""
    from wama.common.services import card_history
    from wama.common.utils.batch_views import lay_settings
    present, here = _settings(original), _settings(version)
    laid = {name: present[name] for name in _setting_names(original) - own['settings']
            if name in present and (name not in here or here[name] != present[name])}
    if not laid:
        return []
    last = (_gesture_rows(original).select_related('user').order_by('-acted').first()
            if user is None and card_history.ready() else None)
    lay_settings(version, laid, place=place or card_history.ORIGINAL,
                 user=user or (last.user if last is not None and last.user else original.user))
    return sorted(laid)


def _descend_facts(original, version, got) -> dict:
    """Le nom, la durée, les dimensions, le titre… de ce qui vient de descendre : la même règle, colonne par colonne —
    un titre que la personne a changé reste le sien. Écrits sans signal : rien n'est à refaire pour eux. Rend ce que
    l'originale en dit, pour la photo."""
    from wama.common.services.setting_changes import _fields
    held, here, present = got.get('settings') or {}, _settings(version), _settings(original)
    fields = _fields(type(version))
    names = {name for name in set(present) - _setting_names(original)
             if name in fields and present[name] != held.get(name)}
    laid = {name: fields[name].to_python(present[name]) for name in names if here.get(name) == held.get(name)}
    if laid:
        type(version)._base_manager.filter(pk=version.pk).update(**laid)
        version.refresh_from_db(fields=[fields[name].name for name in laid])
    return {name: present[name] for name in names}


def _descend_tracks(original, version, own, *, place: str = '') -> list:
    from wama.common.services import card_history, setting_tracks
    here, there = _tracks(version), _tracks(original)
    moved = [name for name in {*here, *there} if name not in own['tracks'] and here.get(name) != there.get(name)]
    for name in moved:
        setting_tracks.descend(original, version, name)
    targets = [f'{setting_tracks.TRACK_PREFIX}{name}' for name in moved]
    card_history.descend(original, version, targets, place=place)
    return targets


def _descend_edits(original, version, own, waiting, *, place: str = '') -> list:
    from wama.common.services import card_history
    from wama.common.utils.port_fields import store_port_edits
    here, there, moved = _edits(version), _edits(original), []
    files, sources = _inputs(version), _inputs(original)
    for target in {*here, *there} - own['edits']:
        edits = there[target][3] if target in there else []
        if edits == (here[target][3] if target in here else []):
            continue
        port, rank, track = (there.get(target) or here[target])[:3]
        unit = _unit_of(version, port)
        if unit in own['inputs'] and files.get(unit) != sources.get(unit):      # une coupe vaut pour SON fichier
            waiting['edits', target] = True
            continue
        try:
            store_port_edits(version, port, track, edits, rank)
        except ValueError:              # la personne a une autre entrée sur ce port, ou l'entrée attend
            waiting['edits', target] = True
            continue
        moved.append(target)
    card_history.descend(original, version, moved, place=place)
    return moved


def _result_ready(original, got) -> bool:
    return (getattr(original, 'status', None) == 'SUCCESS'
            and _differs(_result(original, own=False), (got.get('result') or {}).get('source') or {}))


def _descend_result(original, version, got, *, place: str = '', origin: str = ''):
    """Le résultat neuf de l'originale devient celui de la version, comme à sa naissance : pointé, avec ses lignes de
    process et la trace du passage. Rien n'est gardé de celui qu'il remplace : la personne n'y avait pas touché, et ses
    versions gardées n'ont pas à céder leur place aux brouillons d'un autre. `origin` : ce que la trace du passage en dit,
    sinon l'origine du passage. Rend `{fichier lâché: champ}`."""
    from django.db.models import FileField
    from wama.common.services import card_history, process_runs, revisions
    from wama.common.services.forks import _carry_results
    from wama.common.utils.port_fields import instruction_fields
    model, surface = type(version), _surface(version)
    columns = revisions._columns(model)
    names = list(dict.fromkeys([*_result_columns(original), *_result_columns(version)]))
    before = _files(version, names)
    facts = revisions._restored_facts(original) - set(instruction_fields(model).values())
    copied = [name for name in dict.fromkeys([*names, *facts, 'status', 'progress', 'error_message'])
              if name in columns and name not in _input_columns(model)]
    values = {name: columns[name].value_from_object(original) for name in copied}
    for name in copied:
        if isinstance(columns[name], FileField):                 # pointé, jamais recopié
            values[name] = getattr(values[name], 'name', '') or (None if columns[name].null else '')
    model._base_manager.filter(pk=version.pk).update(**values)
    version.refresh_from_db()
    process_runs.lines(version).delete()
    for rel in revisions.linked_rows(model):
        rel.related_model._default_manager.filter(**{rel.field.name: version}).delete()
    number = (((got.get('result') or {}).get('source')) or {}).get('number')
    last = revisions.current_revision(surface, original)
    _carry_results(original, version, trace=last is not None and (bool(origin) or last.number != number), origin=origin)
    card_history.descend(original, version, [f'{card_history.EDIT_PREFIX}{name}' for name in names], place=place)
    after = _files(version, names)
    return {rel: name for rel, name in before.items() if rel not in after}


def _settled(version, gone: dict, *, measured: bool) -> None:
    """Une fois la descente enregistrée : les étapes revenues à leur lancement ne sont plus périmées, le résultat se
    mesure contre la référence du moment (`measured`), et les fichiers que plus rien ne désigne partent. Ceux de
    l'originale sont un résultat qu'ELLE a remplacé — mis de côté pour cette seule version —, pas un fichier à annoncer."""
    from wama.common.services.process_pipeline import settle_card
    from wama.common.services.result_evaluation import evaluate
    from wama.common.utils.queue_duplication import drop_replaced
    for rel, field in gone.items():
        drop_replaced(version, rel, field)
    settle_card(version)
    if measured:
        evaluate(_surface(version), version)


def given_back(card, undone) -> None:
    """La personne vient de DÉFAIRE ses gestes `undone` sur sa version : ce qu'aucun autre geste à elle ne touche suit de
    nouveau l'originale. Un geste reçu à la naissance qu'elle défait est, lui, un choix de sa part."""
    from wama.common.models import CardGesture
    from wama.common.services import card_history
    from wama.common.services.forks import _links
    from wama.common.services.setting_changes import TARGET, _named
    link = _links(type(card), [card.pk], side='derived').first()
    if link is None:
        return

    def touched(row):
        return set(_named(row.gesture)) if row.target == TARGET else {row.target}

    def hers(row):
        return row.place not in (card_history.ORIGINAL, 'migrated') and row.created_at > link.created_at
    given = set().union(*(touched(row) for row in undone if hers(row)))
    for row in card_history._rows(card).filter(target__in={row.target for row in undone}):
        if row.place != card_history.ORIGINAL and hers(row) == (row.state != CardGesture.UNDONE):
            given -= touched(row)       # un geste à elle encore fait, ou un geste reçu qu'elle a défait
    from wama.common.utils.port_fields import port_field, typed_content_cache, typed_content_port
    if typed_content_cache(card) in given:      # le texte saisi est le fichier de son port : l'un et l'autre reviennent
        port = typed_content_port(card)
        given |= {port, port_field(card, port)} - {None, ''}
    if given:       # une fois le geste enregistré : la descente verrouille le lien avant la card, défaire l'inverse
        transaction.on_commit(partial(_followed_again, link.pk, given), robust=True)


def _followed_again(link_pk, given) -> None:
    """Ce que la version porte de `given` passe pour REÇU, dans sa photo : cela suit de nouveau, dès maintenant, ou plus
    tard si elle est en cours ou si le droit est retiré."""
    from wama.common.models import LineageLink
    with transaction.atomic():
        link = LineageLink.objects.select_for_update(of=('self',)).select_related('user').filter(pk=link_pk).first()
        version = _both(link)[1] if link is not None else None
        if version is None or link.received is None:
            return
        photo = link.received
        now = {'settings': _settings(version),
               'tracks': {f'setting:{name}': held for name, held in _tracks(version).items()},
               'edits': {target: _fingerprint(line[3]) for target, line in _edits(version).items()}}
        photo['settings'].update({name: now['settings'][name] for name in given if name in now['settings']})
        photo['inputs'].update({unit: {'own': files, 'source': None} for unit, files in _inputs(version).items()
                                if unit in given})
        for nature in ('tracks', 'edits'):
            for target in given:
                name = target.removeprefix('setting:') if nature == 'tracks' else target
                photo[nature].pop(name, None)
                if target in now[nature]:
                    photo[nature][name] = now[nature][target]
        LineageLink.objects.filter(pk=link_pk).update(received=photo)
    _caught_up(link_pk)


# ── Le dire ────────────────────────────────────────────────────────────────────

def said(link) -> str:
    """Ce que « Filiation » ajoute à « Votre version de … » : si elle suit, et ce qui est à la personne. '' sans photo."""
    from wama.common.services.setting_changes import _schema
    from wama.common.utils.media_marks import _place_label
    from wama.common.utils.port_fields import port_field_map
    original, version = _both(link)
    if version is None or link.received is None:
        return ''
    if original is None:
        return 'ne suit plus l\'originale'
    own, schema = _own(original, version, link.received), _schema(version)
    ports = {field: port for port, field in port_field_map(version).items()}
    names = [schema[name].get('label') or name for name in schema
             if name in own['settings'] or name in own['tracks']]
    names += ['les étapes ajoutées'] if own['pipeline'] else []
    names += [_place_label(version, ports.get(unit, unit)) for unit in sorted(own['inputs'])]
    names += ['le résultat'] if own['result'] else []
    return 'suit l\'originale' + (f", sauf : {', '.join(dict.fromkeys(names))}" if names else '')
