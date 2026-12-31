"""
Les PARTIES AJOUTÉES à ce que compose une card (2026-12-31, `CARD_DESIGN` « La card d'entrée imbriquée », accord de
Fabien du 2026-12-29) : une piste de plus dans le mélange d'un morceau.

Une partie SÉPARÉE vient du morceau : elle ne se remplace pas, on la désactive. Une partie AJOUTÉE est un fichier que la
personne apporte : une card du même lot, rangée sous la source, dont le fichier se remplace comme celui de toute card
(`card_inputs`) et qu'on retire par sa corbeille. Le process qui compose le DÉCLARE (`ProcessSpec.adds_parts`, le chemin
de ce qui fait naître les cards de ses parties) ; ici, ce qui est commun : lesquelles comptent, leur départ, leur photo.

    mélange = original − les parties séparées désactivées + les parties ajoutées actives, chacune à son niveau, à son départ

Où vit chaque fait, sans copie : son état et son niveau dans les réglages de la SOURCE (`card_activity`, celui que le
process déclare), son fichier, sa coupe et son DÉPART dans l'emploi de son fichier (`port_fields.port_start`, décision
D-h du 2026-12-08). Une partie d'un AUTRE lot (le ⧉ de celui du morceau) n'entre pas dans le mélange de celui-ci.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: L'entrée sous laquelle la card source montre et reçoit ses parties ajoutées — ni un champ, ni un port de l'app.
PORT = 'added_parts'
#: Les cards ajoutées d'un élément, retenues par `process_pipeline.preload` le temps d'une page.
MEMO = '_added_parts'
#: La cible d'un départ réglé, dans l'historique de la card SOURCE : c'est dans son mélange qu'il se règle.
START_TARGET = 'start:'


def composer_of(item):
    """Le process de `item` qui compose des parties ajoutées (`ProcessSpec.adds_parts`) ; None : la card n'en reçoit pas."""
    from wama.common.services.process_pipeline import app_pipeline
    pipeline = app_pipeline(item._meta.app_label) if hasattr(type(item), 'derived_from') else None
    spec = next((one for one in (pipeline.specs if pipeline else ()) if one.adds_parts), None)
    return spec if spec is not None and pipeline.applies(spec, item) else None


def part_port(item) -> str:
    """Le port sur lequel `item` — la source, ou une de ses parties — tient le fichier que le process compose."""
    from wama.common.utils.port_fields import port_files
    spec = _declared(type(item))
    return next((port for port in (spec.cut_inputs if spec else ()) if port_files(item, port)), '')


def _declared(model):
    from wama.common.services.process_pipeline import app_pipeline
    pipeline = app_pipeline(model._meta.app_label) if hasattr(model, 'derived_from') else None
    return next((one for one in (pipeline.specs if pipeline else ()) if one.adds_parts), None)


# ── Lire ─────────────────────────────────────────────────────────────────────────────────────────

def parts_of(source) -> list:
    """Les cards AJOUTÉES au mélange de `source`, dans l'ordre où elles sont nées — actives ou non."""
    held = source.__dict__.get(MEMO)
    if held is not None:
        return held
    if getattr(source, 'pk', None) is None or getattr(source, 'derived_role', '') or composer_of(source) is None:
        return []
    return _of_the_piece(source, list(_added(type(source), [source])))


def _added(model, sources):
    from wama.common.utils.derived_cards import ADDED_ROLE
    return model.objects.filter(derived_from__in=[one.pk for one in sources],
                                derived_role__startswith=ADDED_ROLE).order_by('pk')


def _of_the_piece(source, cards) -> list:
    from wama.common.utils.batch_common import batch_of
    from wama.common.utils.derived_cards import family_lot
    if not cards:
        return []
    lot = family_lot(source, type(source).objects.filter(derived_from=source).exclude(derived_role=''))
    for card in cards:
        card.derived_from = source                  # la même instance : ses réglages disent l'état et le niveau
    return [card for card in cards if lot is not None and batch_of(card) == lot]


def preload(items) -> None:
    """Une requête pour la page, et seulement pour une app qui reçoit des parties."""
    if not items or _declared(type(items[0])) is None:
        return
    by_source = {}
    for card in _added(type(items[0]), items):
        by_source.setdefault(card.derived_from_id, []).append(card)
    for item in items:
        item.__dict__[MEMO] = _of_the_piece(item, by_source.get(item.pk, []))


def active_parts(source) -> list:
    """Celles qu'on entend : ni désactivées, ni privées de leur fichier."""
    from wama.common.services.card_activity import is_part_active
    return [card for card in parts_of(source) if part_port(card) and is_part_active(card)]


def start_of(card) -> float:
    """Le départ de la partie dans le morceau, en secondes (négatif : son début ne s'entend pas)."""
    from wama.common.utils.port_fields import port_start
    return port_start(card, part_port(card))


def photo(source) -> dict:
    """`{rôle: {file, start, cut}}` des parties qui comptent — ce que la photo du process en garde ; {} sans."""
    from wama.common.services.process_pipeline import cuts_said
    from wama.common.utils.port_fields import port_files
    return {card.derived_role: {'file': port_files(card, part_port(card))[0].name, 'start': start_of(card),
                                'cut': cuts_said(card).get(part_port(card)) or []} for card in active_parts(source)}


def held_port(source) -> dict:
    """L'entrée « pistes en plus » de la card source, au format des ports de `card_inputs.held` — un fichier par card,
    `rank` y est l'id de la card ; None quand la card ne reçoit pas de partie (ou n'a pas encore son propre fichier)."""
    from wama.common.app_registry import category_of_path, file_natures, port_accept
    from wama.common.services import card_inputs
    from wama.common.utils.port_fields import ranked_files
    port = part_port(source) if composer_of(source) is not None else ''
    declared = next((one for one in card_inputs._ports(source) if one['id'] == port), None)
    if declared is None:
        return None
    files = []
    for card in parts_of(source):
        at, rank, value = next(((p, r, v) for p, r, v in ranked_files(card) if p == part_port(card)), ('', 0, None))
        if value is not None:
            files.append({'rank': card.pk, 'path': value.name, 'nature': category_of_path(value.name), 'start': start_of(card),
                          'name': f'{card.derived_label} — {card_inputs.file_name(card, at, rank, value)}',
                          **card_inputs._shown(value)})
    return {'id': PORT, 'like': port, 'label': _nouns(source)[1].capitalize() + ' en plus', 'several': True, 'required': False,
            'accept': port_accept(source._meta.app_label, file_natures(declared)), 'files': files,
            'replaceable': True, 'removable': bool(files), 'cards': True, 'noun': _nouns(source)}


def _nouns(source) -> tuple:
    return getattr(type(source), 'PART_NOUNS', None) or ('partie', 'parties')


def heard(card) -> dict:
    """Ce qu'un mélange lit d'une partie : `{path, start, kept}` — son fichier (chemin absolu), son départ, et sa propre
    coupe. Lève `CutRefused` quand il n'en reste rien."""
    from wama.common.utils.media_cut import card_kept
    from wama.common.utils.port_fields import port_files
    port = part_port(card)
    return {'path': port_files(card, port)[0].path, 'start': start_of(card),
            'kept': card_kept(card, port).get('kept') or []}


def reaches_end(source, kept) -> bool:
    """Ce que la source garde va-t-il jusqu'à la fin de son fichier ? Alors seulement une partie peut la dépasser."""
    from wama.common.utils.media_cut import card_kept
    return not kept or kept[-1][1] >= card_kept(source, part_port(source)).get('duration', 0) - 0.01


# ── Écrire ───────────────────────────────────────────────────────────────────────────────────────

def check(source, received) -> dict:
    """Ce que `received` ferait, sans rien écrire. Rend le port de travail ; lève `InputsRefused`."""
    from wama.common.app_registry import file_natures, port_takes
    from wama.common.services import card_inputs
    port = part_port(source) if composer_of(source) is not None else ''
    declared = next((one for one in card_inputs._ports(source) if one['id'] == port), None)
    if declared is None:
        raise card_inputs.InputsRefused(f"Cette card ne reçoit pas de {_nouns(source)[1]} en plus.")
    if reason := card_inputs.busy_reason(source):
        raise card_inputs.InputsRefused(reason)
    for item in received or ():
        if not port_takes(source._meta.app_label, file_natures(declared), item.name):
            raise card_inputs.InputsRefused(f"« {item.name} » n'est pas un fichier que cette card peut prendre à cette place.")
    return declared


def add(source, received, *, rank=None, user=None, place: str = 'settings') -> dict:
    """Une card de plus par fichier, dans le lot des parties de `source` (il s'ouvre à la première) : active, à 100 %, au
    début du morceau. Un fichier désigné est pointé, jamais copié. Rend `{port, files, added}` ; lève `InputsRefused`."""
    from django.db import transaction
    from wama.common.catalog.function_catalog import resolve_impl
    from wama.common.services import card_inputs
    from wama.common.utils.media_paths import copies_undone_on_failure
    from wama.common.utils.port_fields import port_field
    from wama.common.utils.source_ingest import learn_file_facts
    received = list(received or ())
    port = check(source, received)
    if rank is not None:
        raise card_inputs.InputsRefused(f"Cette {_nouns(source)[0]} est la card #{rank} : son fichier se remplace sur elle.")
    if not received:
        raise card_inputs.InputsRefused("Aucun fichier reçu.")
    born = resolve_impl(composer_of(source).adds_parts)
    with copies_undone_on_failure(), transaction.atomic():
        present = type(source).objects.select_for_update().get(pk=source.pk)
        if reason := card_inputs.busy_reason(present):
            raise card_inputs.InputsRefused(reason)
        column, former = port_field(present, port['id']), card_inputs._former_names(present, port['id'], 0)
        parts, taken = [], _taken(present)
        for item in received:
            parts.append((_next_role(taken), item.value if item.designated else _stored(present, column, item)))
        cards = born(present, parts)
        for card, item in zip(cards, received):
            before = card_inputs._columns(card)
            item.record(card, column)
            learn_file_facts(card, getattr(card, column).path, item.name, former=former)
            card_inputs._finish(card, before, user=user, place=place)
    source.__dict__.pop(MEMO, None)
    _judge(present)
    return {'port': PORT, 'files': held_port(present)['files'], 'added': [card.pk for card in cards], 'kept_version': None,
            'variations': [], 'detached': []}


def _next_role(taken: list) -> str:
    from wama.common.utils.derived_cards import added_role
    taken.append(added_role(taken))
    return taken[-1]


def _taken(source) -> list:
    """Les noms déjà donnés : ceux des cards nées, et ceux que gardent les réglages de la source (une partie retirée y laisse
    son état et son niveau)."""
    from wama.common.utils.derived_cards import part_names
    names = list(type(source).objects.filter(derived_from=source).values_list('derived_role', flat=True))
    names += part_names(getattr(source, _declared(type(source)).composes_derived, ''))
    for field in type(source)._meta.concrete_fields:
        value = source.__dict__.get(field.attname)
        names += list(value) if isinstance(value, dict) else []
    return names


def _stored(source, column: str, item) -> str:
    """Le fichier téléversé, rangé où la card range le sien ; il s'en va si le geste échoue."""
    from wama.common.utils.media_paths import note_copy
    field = type(source)._meta.get_field(column)
    rel = field.storage.save(field.generate_filename(source, item.name), item.value)
    note_copy(rel)
    return rel


def set_start(card, seconds, *, user=None, place: str = 'settings') -> dict:
    """Le DÉPART de `card` dans le morceau. Rangé dans l'historique de la source, où il se défait. Rend `{id, source,
    start}` ; lève `InputsRefused`."""
    from django.db import transaction
    from wama.common.services import card_history, card_inputs
    from wama.common.utils.derived_cards import ADDED, role_kind
    from wama.common.utils.port_fields import store_port_start
    source = card.derived_from if getattr(card, 'derived_from_id', None) else None
    if source is None or role_kind(card.derived_role) != ADDED:
        raise card_inputs.InputsRefused(f"Cette card n'est pas une {_nouns(card)[0]} ajoutée : elle n'a pas de départ à régler.")
    if reason := card_inputs.busy_reason(source):
        raise card_inputs.InputsRefused(reason)
    with transaction.atomic():
        source = type(card).objects.select_for_update().get(pk=source.pk)
        was = start_of(card)
        try:
            now = store_port_start(card, part_port(card), seconds)
        except ValueError as refused:
            raise card_inputs.InputsRefused(str(refused))
        if now != was:
            card_history.record(source, f'{START_TARGET}{card.pk}', {'gesture': 'start', 'start': now, 'before': was},
                                user=user, place=place)
    _judge(source)
    return {'id': card.pk, 'source': source.pk, 'start': now}


def gone(card) -> None:
    """`card` vient de quitter la file (`item_views.discard_element`, toute voie) : le mélange de sa source se rejuge."""
    from wama.common.utils.derived_cards import ADDED, role_kind
    if getattr(card, 'derived_from_id', None) and role_kind(card.derived_role) == ADDED:
        source = type(card).objects.filter(pk=card.derived_from_id).first()
        if source is not None:
            _judge(source)


def _judge(source) -> None:
    """Le mélange rendu n'est plus celui que la card décrit : périmé, ou redevenu juste."""
    from wama.common.services import process_runs
    from wama.common.services.process_pipeline import pipeline_of, settle_card
    pipeline = pipeline_of(source)
    process_runs.safely(pipeline.refresh, source)
    settle_card(source)


def rebuild_start(source, target: str, gestures: list, first: dict) -> None:
    """Défaire ou rétablir un départ (`card_history._rebuild`) : celui du dernier geste fait, sinon celui d'avant le premier
    (`first`). Une partie retirée depuis n'a plus de départ : le pas se fait quand même."""
    from wama.common.utils.port_fields import store_port_start
    card = type(source).objects.filter(derived_from=source, pk=target[len(START_TARGET):]).first()
    if card is None or not part_port(card):
        return
    store_port_start(card, part_port(card), gestures[-1]['start'] if gestures else (first or {}).get('before') or 0)
