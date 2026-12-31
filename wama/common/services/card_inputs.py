"""
Les FICHIERS d'une card qui existe déjà : les voir, les remplacer, en ajouter, en retirer (2026-12-31,
`CARD_DESIGN` « La card d'entrée imbriquée », décisions de Fabien des 2026-11-26 et 2026-12-29).

Rien de neuf à côté des ports : le dépôt d'une card et son remplacement passent par la même porte
(`media_paths.received_port` / `designate`), le même rangement (`port_fields`) et la même lecture du fichier
(`source_ingest.learn_file_facts`). Une card dont on remplace le fichier est, à ses réglages près, celle qui serait
née avec lui : c'est le contrat que tient `tests_card_inputs`.

Ce que le geste garantit :
  • rien ne change sous un traitement : la card s'arrête d'abord ;
  • le résultat présent reste lisible ; ce qui lisait l'ancien fichier se dit PÉRIMÉ (les étapes le surveillent) ;
    versions activées, il est d'abord GARDÉ comme version, avec le fichier qui l'a produit ;
  • ce qui avait été TIRÉ de l'ancien fichier — les sorties intermédiaires — quitte la card (décision de Fabien,
    2026-12-31) ; le résultat seul reste, périmé ;
  • ce qui DÉCRIVAIT l'ancien fichier — sa référence de mesure, un résultat apporté — se détache et se dit
    (`result_evaluation.release_truths`), quelle que soit l'app ;
  • tout cela est LIBÉRÉ, jamais effacé (`release_card_file`), et reste tenu par les versions gardées
    (`revisions.hold_sources`) comme par les cards qui le partagent (celle dont on a fait un double) ;
  • les VARIATIONS d'une card source travaillent sur le même fichier : elles suivent ;
  • une card née d'une autre ne choisit pas son fichier : il lui vient de sa source ;
  • une card reste dans son domaine et dans la nature de son lot : un fichier d'une autre sorte fait une autre card.
"""
from __future__ import annotations

import logging
import os

logger = logging.getLogger(__name__)

#: Ce qu'un téléchargement peut durer avant qu'on cesse de l'annoncer (son worker est mort : la card n'attend plus).
ARRIVAL_SECONDS = 3600


class InputsRefused(ValueError):
    """Le geste refusé, avec sa raison lisible. `new_cards` : ces fichiers feraient de NOUVELLES cards."""

    def __init__(self, reason: str, *, new_cards: bool = False):
        super().__init__(reason)
        self.new_cards = new_cards


# ── Lire ─────────────────────────────────────────────────────────────────────────────────────────

def _ports(card) -> list:
    """Les ports de FICHIER que la card d'entrée montre dans le domaine de `card`."""
    from wama.common.app_registry import card_input_ports, file_natures
    from wama.common.utils.app_modes import element_domain_or_first
    ports = card_input_ports(card._meta.app_label, element_domain_or_first(card))
    return [port for port in ports if file_natures(port)]


def _several(card, port: dict) -> bool:
    """La card garde-t-elle PLUSIEURS fichiers sur ce port ? (son contexte, ou une entrée qui les tient côte à côte)"""
    from wama.common.app_registry import holds_several
    from wama.common.utils.app_modes import element_domain_or_first
    from wama.common.utils.gathered_files import gathering
    from wama.common.utils.port_fields import port_field
    if port_field(card, port['id']):
        return False
    return holds_several(port) or gathering(
        card._meta.app_label, port, element_domain_or_first(card) or '').get('how') == 'kept'


def fixed_reason(card) -> str:
    """Pourquoi les fichiers de cette card ne se changent pas SUR ELLE ('' : ils se changent). Ce qui passera (un
    traitement en cours) n'en est pas : `busy_reason`."""
    from wama.common.utils.derived_cards import ADDED, SEGMENT, VARIATION, role_kind
    kind = role_kind(getattr(card, 'derived_role', '')) if getattr(card, 'derived_from_id', None) else ''
    if kind == ADDED:                    # une piste que la personne a jointe : son fichier est à elle
        return ''
    if kind == VARIATION:
        return ("Cette card essaie d'autres réglages sur le fichier de sa card source : remplacez-le sur la card "
                "source, ses variations suivront.")
    if kind == SEGMENT:
        return "Cette card est un extrait du fichier de sa card source : son fichier lui vient d'elle."
    if kind:
        return ("Cette piste a été séparée du fichier de sa card source : elle ne se remplace pas. "
                "Vous pouvez la désactiver.")
    return ''


def busy_reason(card) -> str:
    """Un traitement en cours lit le fichier : lui, ou celui d'une variation qui le suivrait."""
    from wama.common.services.process_runs import OPEN_STATES
    if getattr(card, 'status', None) in OPEN_STATES:
        return "Cette card est en cours de traitement : arrêtez-la avant de changer ses fichiers."
    if any(getattr(one, 'status', None) in OPEN_STATES for one in _variations(card)):
        return "Une variation de cette card est en cours de traitement : arrêtez-la avant de changer ce fichier."
    return ''


def _variations(card) -> list:
    from wama.common.utils.derived_cards import VARIATION, role_kind
    if not hasattr(type(card), 'derived_from') or card.pk is None:
        return []
    return [one for one in type(card).objects.filter(derived_from=card).order_by('pk')
            if role_kind(one.derived_role) == VARIATION]


def _alternative_held(card, port: dict, held: dict) -> bool:
    """Un port vide dont l'ALTERNATIVE est remplie (« une image OU un objet 3D ») : le remplir changerait la card."""
    return not held.get(port['id']) and any(held.get(other) for other in port.get('one_of') or () if other != port['id'])


def held(card) -> dict:
    """`{app, id, fixed, source, busy, ports: [{id, label, accept, several, required, replaceable, removable, files:
    [{rank, name, path, nature, url, mime_type, size}]}]}` — ce que la card a reçu, port par port, et ce qui peut s'y
    changer. `source` : la card dont lui vient son fichier, quand il ne se change pas sur elle."""
    from django.core.cache import cache
    from wama.common.app_registry import category_of_path, file_natures, port_accept
    from wama.common.utils.derived_cards import ADDED, role_kind
    from wama.common.utils.app_modes import INPUT_TYPES, element_domain_or_first
    from wama.common.utils.port_fields import ranked_files
    app, fixed, names = card._meta.app_label, fixed_reason(card), _held_names(card)
    files = {}
    for port, rank, value in ranked_files(card):
        files.setdefault(port, []).append({
            'rank': rank, 'path': value.name, 'nature': category_of_path(value.name),
            'name': file_name(card, port, rank, value), **_shown(value)})
    ports = []
    for port in _ports(card):
        replaceable = not fixed and not _alternative_held(card, port, names)
        ports.append({'id': port['id'], 'label': port.get('label') or port['id'],
                      'accept': port_accept(app, file_natures(port)), 'several': _several(card, port),
                      'required': bool(port.get('required')), 'files': files.pop(port['id'], []),
                      'replaceable': replaceable, 'removable': replaceable and _removable(
                          card, port, len(names.get(port['id'], ())))})
    # Un fichier que la card d'entrée ne propose pas ici : il se voit, il se change où il se choisit (la ⚙).
    for port, kept in files.items():
        ports.append({'id': port, 'label': (INPUT_TYPES.get(port) or {}).get('label') or port, 'accept': '',
                      'several': False, 'required': False, 'files': kept, 'replaceable': False,
                      'removable': False})
    from wama.common.services import added_parts
    more = added_parts.held_port(card)
    return {'app': app, 'id': card.pk, 'domain': element_domain_or_first(card) or '', 'fixed': fixed,
            'source': card.derived_from_id if fixed else None,
            'busy': '' if fixed else busy_reason(card), 'arriving': bool(cache.get(_arriving_key(card))),
            'ports': ports + ([more] if more else []),
            **({'start': added_parts.start_of(card)} if role_kind(getattr(card, 'derived_role', '')) == ADDED else {})}


def read_only(payload: dict) -> dict:
    """`held`, pour qui la voit sans pouvoir la changer."""
    return {**payload, 'fixed': payload['fixed'] or "Cette card vous est partagée en lecture : ses fichiers se voient.",
            'busy': '', 'ports': [{**port, 'replaceable': False, 'removable': False} for port in payload['ports']]}


def file_name(card, port: str, rank: int, value) -> str:
    """Le nom sous lequel la personne a donné ce fichier, sinon celui qu'il a sur le disque."""
    from wama.common.utils.port_fields import input_rows
    return next((row.original_name for row in input_rows(card, port) if row.rank == rank and row.original_name), '') \
        or os.path.basename(value.name)


def _shown(value) -> dict:
    """De quoi montrer un fichier porté : son adresse (datée, un fichier réécrit se relit), son type et son poids."""
    from django.core.files.storage import default_storage
    from wama.common.utils.mime_utils import guess_mime_type
    from wama.common.utils.preview_utils import _versioned
    try:
        size = default_storage.size(value.name)
    except OSError:                                       # le fichier a quitté le disque : la card le nomme encore
        return {'url': '', 'mime_type': '', 'size': 0}
    return {'url': _versioned(default_storage.url(value.name)), 'size': size,
            'mime_type': guess_mime_type(value.name) or 'application/octet-stream'}


def _held_names(card) -> dict:
    from wama.common.utils.port_fields import ranked_files
    out = {}
    for port, _rank, value in ranked_files(card):
        out.setdefault(port, []).append(value.name)
    return out


# ── Juger ────────────────────────────────────────────────────────────────────────────────────────

def _port(card, port_id: str) -> dict:
    from wama.common.utils.port_fields import canonical_port
    port = next((p for p in _ports(card) if p['id'] == canonical_port(card, port_id)), None)
    if port is None:
        raise InputsRefused("Cette entrée ne se change pas ici.")
    return port


def check(card, port_id: str, received) -> dict:
    """Le port que `received` peut remplir sur `card`, sans rien écrire. Lève `InputsRefused`."""
    from wama.common.app_registry import file_natures, port_takes
    from wama.common.services import added_parts
    if port_id == added_parts.PORT:
        return added_parts.check(card, received)
    if reason := fixed_reason(card) or busy_reason(card):
        raise InputsRefused(reason)
    port = _port(card, port_id)
    if _alternative_held(card, port, _held_names(card)):
        raise InputsRefused("Cette card travaille déjà sur une autre sorte d'entrée : ce fichier ferait une "
                            "nouvelle card.", new_cards=True)
    if len(received) > 1 and not _several(card, port):
        raise InputsRefused(f"Cette card travaille sur un seul fichier, vous en donnez {len(received)} : rien n'a "
                            "changé.", new_cards=True)
    for item in received:
        if not port_takes(card._meta.app_label, file_natures(port), item.name):
            raise InputsRefused(f"« {item.name} » n'est pas un fichier que cette card peut prendre à cette place.")
    if len(received) == 1:
        _same_lot_nature(card, port, received[0])
    return port


def _feeds_ingest(card, port_id: str) -> bool:
    from wama.common.utils.port_fields import port_field
    return bool(port_field(card, port_id)) and port_field(card, port_id) == (
        getattr(card, 'WAMA_INGEST', None) or {}).get('target')


def _same_lot_nature(card, port: dict, item) -> None:
    """Un lot ne mêle pas les natures : la règle du glisser-déposer, posée à la card telle que ce fichier la ferait.
    Essayé dans une transaction ANNULÉE : une lecture d'app enregistre parfois ce qu'elle relève."""
    import copy

    from django.db import transaction
    from wama.common.utils.batch_common import batch_elements, batch_of
    from wama.common.utils.queue_manipulation import nature_refusal
    from wama.common.utils.source_ingest import learn_file_facts
    lot = batch_of(card) if _feeds_ingest(card, port['id']) else None
    members = [one for one in batch_elements(lot, type(card)) if one.pk != card.pk] if lot is not None else []
    if not members:
        return
    probe = copy.copy(card)
    probe._state = copy.copy(card._state)
    with item.readable_path() as path, transaction.atomic():
        learn_file_facts(probe, path, item.name, former=_former_names(card, port['id'], 0))
        refusal = nature_refusal(probe, members)
        transaction.set_rollback(True)
    if refusal:
        raise InputsRefused(f"« {item.name} » n'est pas de la même nature que les autres cards de ce lot : il ferait "
                            "une nouvelle card.", new_cards=True)


def _former_names(card, port_id: str, rank: int) -> set:
    """Les noms sous lesquels la card connaît le fichier qu'elle a : celui du disque et celui de son origine."""
    from wama.common.utils.port_fields import port_field, port_files, port_provenance_field
    from wama.common.utils.provenance import provenance_of
    files = port_files(card, port_id)
    names = {os.path.basename(files[rank].name)} if rank < len(files) else set()
    trace = provenance_of(card, port_field(card, port_id) or port_provenance_field(port_id, rank))
    if trace is not None and trace.original_name:
        names.add(trace.original_name)
    return names


# ── Écrire ───────────────────────────────────────────────────────────────────────────────────────

def change(card, port_id: str, received=(), *, rank: int = None, remove: bool = False, user=None,
           place: str = 'settings', keep: bool = True) -> dict:
    """Change les fichiers de `port_id` sur `card` (celle que `user` peut écrire, `forks.writing`) :
      • une entrée d'UN fichier : `received` prend sa place ;
      • une entrée qui en garde plusieurs : `rank` nomme celui qu'on remplace, sinon ils s'ajoutent ;
      • `remove` retire celui du `rank` — jamais une entrée dont la card a besoin.
    `keep` : garder d'abord le résultat présent comme version (le premier d'une suite de changements : `change_all`).
    Rend `{port, files, kept_version, variations, detached}` — `detached` : les noms des fichiers qui décrivaient
    l'ancien et ne valent plus pour celui-ci. Lève `InputsRefused`, rien n'a changé."""
    from django.db import transaction
    received = [item for item in received or () if item is not None]
    from wama.common.services import added_parts
    if port_id == added_parts.PORT:      # une card de plus ; en retirer une passe par sa corbeille (`input_views`)
        return added_parts.add(card, received, rank=rank, user=user, place=place)
    port = check(card, port_id, received)
    if remove:
        _may_remove(card, port, rank)
    elif not received:
        raise InputsRefused("Aucun fichier reçu.")
    kept = _keep_result(card, user) if keep else None
    if keep:
        for one in _variations(card):
            if _same_files(card, one, port['id']):
                _keep_result(one, user)
    with transaction.atomic():
        # Relue sous le verrou qu'un lancement prend aussi : un ▶ parti entre-temps l'emporte.
        present = type(card).objects.select_for_update().get(pk=card.pk)
        if reason := busy_reason(present):
            raise InputsRefused(reason)
        followers = [one for one in _variations(present) if _same_files(present, one, port['id'])]
        source = _is_source(present, port) and bool(_held_names(present).get(port['id']))
        for one in (present, *followers):
            _before_change(one)
        before = _columns(present)
        _lay(present, port['id'], received, rank=rank, remove=remove, several=_several(present, port))
        changed = _finish(present, before, user=user, place=place)
        for one in followers:
            _follow(present, one, port['id'], changed, user=user)
        detached = _release_truths([present, *followers]) if source else []
        for one in (present, *followers) if source else ():
            _drop_curves(one, user=user, place=place)
        for one in (present, *followers):
            _drop_intermediates(one, source=source)
    _evaluate(present, port['id'])
    card.refresh_from_db()
    return {'port': port['id'], 'kept_version': kept, 'variations': [one.pk for one in followers],
            'files': next((p['files'] for p in held(present)['ports'] if p['id'] == port['id']), []),
            'detached': detached}


def change_all(card, given=None, gone=(), *, rank: int = None, user=None, place: str = 'settings') -> list:
    """UN geste, plusieurs changements : `given` = `{port: fichiers reçus}`, `gone` = `[(port, rang)]` à retirer. Tout
    se juge avant que rien ne s'écrive ; les ajouts d'abord, pour que retirer l'ancien ne vide pas l'entrée ; le
    résultat présent n'est gardé qu'une fois, avec les fichiers qui l'ont produit."""
    given, gone = dict(given or {}), sorted(set(gone), key=lambda one: (one[0], -(one[1] or 0)))
    for port_id, received in given.items():
        check(card, port_id, received)
    names = _held_names(card)
    for port_id in dict.fromkeys(port for port, _rank in gone):
        port, ranks = check(card, port_id, ()), [r for p, r in gone if p == port_id]
        _may_remove(card, port, None if None in ranks else 0,
                    left=len(names.get(port['id'], ())) - len(ranks) + len(given.get(port_id, ())))
    # Le fichier de travail d'abord : ce qui le décrit (sa référence) se pose après, sur lui.
    work = {port['id'] for port in _ports(card) if port.get('group') == 'travail'}
    steps = [(port_id, received, rank, False) for port_id, received in sorted(given.items(), key=lambda one: one[0] not in work)]
    steps += [(port_id, (), gone_rank, True) for port_id, gone_rank in gone]
    from wama.common.services.added_parts import PORT
    first = next((index for index, step in enumerate(steps) if step[0] != PORT), None)      # une piste de plus ne garde rien
    return [change(card, port_id, received, rank=at, remove=remove, user=user, place=place, keep=index == first)
            for index, (port_id, received, at, remove) in enumerate(steps)]


# ── Une ADRESSE ─────────────────────────────────────────────────────────────────────────────────

def _arriving_key(card) -> str:
    return f'card_inputs:arriving:{card._meta.label_lower}:{card.pk}'


def fetch_address(card, port_id: str, address: str, *, user) -> None:
    """Télécharge `address` pour le port, hors de la requête (`common.fetch_card_input`) : la card garde son fichier
    jusqu'à l'arrivée du neuf. Lève `InputsRefused` (adresse interdite, port qui ne se change pas, file en panne)."""
    from django.core.cache import cache
    from wama.common.tasks import fetch_card_input_task
    from wama.common.utils.url_guard import UrlRefusee, verifier_url
    check(card, port_id, ())
    try:
        address = verifier_url(address.strip())
    except UrlRefusee as refused:
        raise InputsRefused(str(refused))
    cache.set(_arriving_key(card), port_id, ARRIVAL_SECONDS)
    try:
        fetch_card_input_task.delay(card._meta.app_label, card._meta.model_name, card.pk, port_id, address, user.pk)
    except Exception as exc:                              # broker indisponible
        cache.delete(_arriving_key(card))
        logger.warning("[card_inputs] adresse non mise en file (%s) : %s", card, exc)
        raise InputsRefused("Le service des tâches ne répond pas : l'adresse n'a pas été prise. Réessayez dans un "
                            "instant.")


def take_address(card, port_id: str, address: str, *, user) -> str:
    """Le corps de `common.fetch_card_input` : télécharge, range sur le port, PRÉVIENT. Rend '' ou la raison du refus —
    le fichier téléchargé reste alors dans les fichiers de la personne."""
    from django.core.cache import cache
    from wama.common.app_registry import file_natures
    from wama.common.services.forks import writing
    from wama.common.utils.app_modes import element_domain_or_first
    from wama.common.utils.media_paths import designate
    from wama.common.utils.notifications import notify_in_app
    from wama.common.utils.source_ingest import download_to_user, port_mode
    app, path, refusal = card._meta.app_label, '', ''
    try:
        port = check(card, port_id, ())
        path = download_to_user(user, address, port_mode(app, element_domain_or_first(card), file_natures(port)))
        card.refresh_from_db()
        with writing(user, card) as own:
            change(own, port_id, [designate(path, user, app)], user=user)
    except Exception as exc:                              # dit à la personne, jamais perdu dans un journal
        logger.info("[card_inputs] %s : adresse non prise (%s)", card, exc)
        refusal = str(exc)[:200] or type(exc).__name__
    finally:
        cache.delete(_arriving_key(card))
    if refusal:
        notify_in_app([user], 'card_input_failed', f"Fichier non remplacé : card #{card.pk}",
                      refusal + (' Le fichier téléchargé vous attend dans vos fichiers.' if path else ''),
                      app=app, item=card)
    else:
        notify_in_app([user], 'card_input_done', f"Fichier arrivé : card #{card.pk}",
                      f"{os.path.basename(path)} — la card travaille maintenant sur lui.", app=app, item=card)
    return refusal


def _columns(card) -> dict:
    from wama.common.utils.batch_views import columns_snapshot
    return columns_snapshot(card)


def _removable(card, port: dict, count: int) -> bool:
    """Un des `count` fichiers de ce port peut-il partir ? Jamais le dernier de ce que la card travaille."""
    from wama.common.utils.port_fields import port_field
    return count > 0 and not port_field(card, port['id']) and (port.get('group') != 'travail' or count > 1)


def _may_remove(card, port: dict, rank, *, left: int = None) -> None:
    """`left` : ce qui resterait une fois tout le geste fait (`change_all`) ; sinon, un de moins qu'à présent."""
    if rank is None:
        raise InputsRefused("Dites quel fichier retirer.")
    count = len(_held_names(card).get(port['id'], ())) if left is None else left + 1
    if not _removable(card, port, count):
        raise InputsRefused("Cette card a besoin de ce fichier : remplacez-le, ou retirez la card.")


def _keep_result(card, user):
    """Versions ACTIVÉES : le résultat présent se garde AVANT le changement, avec le fichier qui l'a produit
    (`revisions._facts`). Une version qui ne se garde pas arrête le geste, comme elle arrête une relance."""
    from wama.common.services import revisions
    from wama.common.utils.detail_registry import DetailRegistry
    surface = DetailRegistry.surface_or_label(type(card))
    if not revisions.versions_on(surface, card) or not revisions.result_fields(
            surface, card, revisions._result_names(surface, card)):
        return None
    try:
        return revisions.keep_version(surface, card, user=user).number
    except ValueError as refused:
        raise InputsRefused(f"Le résultat présent n'a pas pu être gardé comme version, rien n'a changé : {refused}")


def _lay(card, port_id: str, received, *, rank, remove: bool, several: bool) -> None:
    """Range les fichiers, puis relit du disque ce que la card dit d'eux."""
    from wama.common.utils import port_fields
    if remove:
        port_fields.drop_port_rank(card, port_id, rank)
        return
    if several:
        try:
            for item in received:
                port_fields.store_port_rank(card, port_id, item, rank)
                rank = None                           # les suivants s'ajoutent
        except ValueError as refused:
            raise InputsRefused(str(refused))
        return
    former, start = _former_names(card, port_id, 0), port_fields.port_start(card, port_id)
    port_fields.store_port_inputs(card, port_id, received)
    if start:                            # la place d'une piste ajoutée dans son morceau n'est pas celle de son fichier
        port_fields.store_port_start(card, port_id, start)
    value = port_fields.port_value(card, port_id)
    if _feeds_ingest(card, port_id):
        from wama.common.utils.source_ingest import learn_file_facts
        # L'adresse d'où venait l'ancien fichier ne dit plus rien de celui-ci (et ne doit pas le retélécharger).
        setattr(card, card.WAMA_INGEST.get('source', 'source_url'), '')
        learn_file_facts(card, value.path, received[0].name, former=former)
    cache = port_fields.typed_content_cache(card)
    if cache and port_id == port_fields.typed_content_port(card):
        # Le fichier fait foi, le texte en base est son cache (`INPUT_MODEL_MATCHING §6.13`).
        setattr(card, cache, port_fields.content_file_text(card) or '')
        if callable(getattr(card, 'update_metadata', None)):
            card.update_metadata(save=False)


def _finish(card, before: dict, *, user, place: str) -> list:
    """Enregistre ce que la lecture du fichier a changé, puis la fin de tout écrivain de réglages. Rend les colonnes."""
    from wama.common.utils.batch_common import batch_of
    from wama.common.utils.batch_views import columns_changed, settings_saved
    from wama.common.utils.queue_manipulation import lot_nature_follows
    changed = columns_changed(card, before)
    if changed:
        card.save(update_fields=changed)
    lot = batch_of(card)
    if lot is not None and (getattr(lot, 'total', None) or 1) <= 1:
        lot_nature_follows(card, lot)
    settings_saved(card, changed, before=before, user=user, place=place)
    return changed


def _surface(card) -> str:
    from wama.common.utils.detail_registry import DetailRegistry
    return DetailRegistry.surface_or_label(type(card))


def _before_change(card) -> None:
    """Ce qui doit être su AVANT que la card change de fichier : les étapes d'une card d'avant les pipelines ont lu
    CELUI-CI (sinon la relance les croirait à jour), son résultat en vient, ses versions le tiennent désormais."""
    from wama.common.services import revisions
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(card)
    if pipeline is not None:
        pipeline.backfill_prior_runs(card)
    revisions.note_source(_surface(card), card)
    revisions.hold_sources(_surface(card), card)


def _is_source(card, port: dict) -> bool:
    """Le fichier que la card TRAVAILLE — ni sa référence, ni un résultat apporté, qui décrivent ce fichier."""
    from wama.common.services.result_evaluation import evaluation_spec
    from wama.common.utils.port_fields import port_field
    spec = evaluation_spec(_surface(card))
    return port.get('group') == 'travail' and (
        spec is None or not {port['id'], port_field(card, port['id'])} & {spec.reference_field, spec.result_field})


def _drop_intermediates(card, *, source: bool = True) -> None:
    from wama.common.services.process_pipeline import pipeline_of
    pipeline = pipeline_of(card)
    if pipeline is not None:
        pipeline.refresh(card)
        pipeline.release_intermediates(card, source=source)


def _drop_curves(card, *, user, place: str) -> None:
    """Les réglages DANS LE TEMPS posés sur l'ancien fichier n'ont pas de place sur le neuf : ils partent, comme la
    coupe, par leur geste — l'historique de la card sait les rendre."""
    from wama.common.services import setting_tracks
    for name in setting_tracks.tracks_of(card):
        try:
            setting_tracks.set_track(card, name, [], user=user, place=place)
        except ValueError:                # un réglage qui ne varie plus pour cette card : rien ne le lit
            continue


def _release_truths(cards) -> list:
    from wama.common.services.result_evaluation import release_truths
    return release_truths(_surface(cards[0]), cards)


def give_back(card, version, *, user=None) -> None:
    """La card reprend les FICHIERS qui ont fait `version` (`revisions.restore_version`), avec ce qu'elle savait d'eux et
    leur référence ; ses variations suivent, comme à tout changement. Ceux qu'elle portait sont libérés, ou tenus par
    leur version. Un port dont un fichier n'est plus sur le disque garde le sien. L'appelant tient le verrou."""
    from wama.common.services.revisions import _on_disk
    if reason := busy_reason(card):
        raise InputsRefused(reason)
    from wama.common.services.result_evaluation import evaluation_spec, release_truths
    from wama.common.utils.port_fields import port_field
    kept, wanted, spec = version.kept, {}, evaluation_spec(_surface(card))
    present = {port: names for port, names in _held_names(card).items()
               if spec is None or spec.reference_field not in (port, port_field(card, port))}
    for port, _rank, name in kept.get('files') or ():
        wanted.setdefault(port, []).append(name)
    ports = [port for port in dict.fromkeys([*wanted, *present])
             if wanted.get(port, []) != present.get(port, []) and all(_on_disk(name) for name in wanted.get(port, ()))]
    if not ports:
        return
    followers = {port: [one for one in _variations(card) if _same_files(card, one, port)] for port in ports}
    family = list({one.pk: one for ones in followers.values() for one in ones}.values())
    for one in (card, *family):
        _before_change(one)
    before = _columns(card)
    for port in ports:
        _lay_back(card, port, wanted.get(port, []), kept)
    changed = _finish(card, before, user=user, place='version')
    for port, ones in followers.items():
        for one in ones:
            _follow(card, one, port, changed, user=user)
    family = [type(one)._base_manager.get(pk=one.pk) for one in family]
    if 'reference' in kept:
        release_truths(_surface(card), [card, *family], but=(spec.result_field,) if spec else (), reference=kept['reference'])
    for one in family:
        _drop_intermediates(one)


def _lay_back(card, port_id: str, names, kept: dict) -> None:
    """Un port redevient ce qu'il était dans une version : ses fichiers, les gestes posés sur eux, leur origine."""
    from wama.common.models import ElementInput, InputProvenance
    from wama.common.services.process_runs import address
    from wama.common.services.revisions import _row_from
    from wama.common.utils import port_fields
    from wama.common.utils.provenance import forget_provenance
    from wama.common.utils.queue_duplication import release_card_file
    field, at, facts = port_fields.port_field(card, port_id), address(card), kept.get('facts') or {}
    before = _columns(card)
    if field:
        former = _former_names(card, port_id, 0)
        release_card_file(card, field)
        setattr(card, field, names[0] if names else None)
        card.save(update_fields=[field])
        forget_provenance(card, field)
        if names and _feeds_ingest(card, port_id):
            from wama.common.utils.source_ingest import learn_file_facts
            learn_file_facts(card, getattr(card, field).path, os.path.basename(names[0]), former=former)
            source = card.WAMA_INGEST.get('source', 'source_url')
            setattr(card, source, facts.get(source) or '')
            _known_then(card, before, facts, field)
        cache = port_fields.typed_content_cache(card)
        if cache and port_id == port_fields.typed_content_port(card):
            setattr(card, cache, port_fields.content_file_text(card) or '')
    port_fields.release_inputs(card, port_id)
    port_fields.forget_port_provenance(card, port_id)
    for row in kept.get('inputs') or ():
        if row.get('port') == port_id:
            _row_from(ElementInput, row, at).save()
    for row in kept.get('origins') or ():
        if row.get('field') == field or str(row.get('field')).partition(':')[0] == port_id:
            _row_from(InputProvenance, row, at).save()


def _known_then(card, before: dict, facts: dict, field: str) -> None:
    """Ce que la relecture du fichier vient d'écrire reprend la valeur que la card en avait alors — un nom d'origine,
    que le disque ne garde pas ; un titre donné par la personne n'a pas été touché."""
    from wama.common.utils.batch_views import columns_changed
    columns = {f.name: f for f in type(card)._meta.concrete_fields}
    for name in columns_changed(card, before):
        if name != field and name in facts:
            setattr(card, name, columns[name].to_python(facts[name]))


def _same_files(source, other, port_id: str) -> bool:
    from wama.common.utils.port_fields import port_files
    return [f.name for f in port_files(source, port_id)] == [f.name for f in port_files(other, port_id)]


def _follow(source, other, port_id: str, changed, *, user) -> None:
    """Une VARIATION tient le fichier de sa source : elle prend le neuf, et ce que la source vient d'en lire. Ses
    réglages à elle restent (`derived_cards.settings_follow` a déjà donné ceux que la source a changés)."""
    from django.db.models import FileField
    from wama.common.services import setting_changes
    from wama.common.utils.port_fields import copy_inputs, port_field, release_inputs
    from wama.common.utils.provenance import copy_provenance, forget_provenance
    from wama.common.utils.queue_duplication import release_card_file
    other.refresh_from_db()
    before, field = _columns(other), port_field(source, port_id)
    if field:
        release_card_file(other, field)
        setattr(other, field, getattr(source, field).name)
        release_inputs(other, port_id)                # les gestes posés sur l'ancien fichier
        forget_provenance(other, field)
        copy_provenance(source, other, fields=[field])
    else:
        release_inputs(other, port_id)
        copy_inputs(source, other, port=port_id)
    settings = setting_changes._schema(source)
    columns = {f.name: f for f in type(source)._meta.concrete_fields}
    for name in changed:
        column = columns.get(name)
        if column is not None and name not in settings and not isinstance(column, FileField) and not column.is_relation:
            setattr(other, name, getattr(source, name))
    _finish(other, before, user=user, place='source')


def _evaluate(card, port_id: str) -> None:
    """La RÉFÉRENCE d'une évaluation vient de changer : la mesure du résultat présent se refait."""
    from wama.common.services.result_evaluation import evaluate, evaluation_spec
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.port_fields import port_field
    surface = DetailRegistry.surface_or_label(type(card))
    spec = evaluation_spec(surface)
    if spec is not None and spec.reference_field in (port_id, port_field(card, port_id)):
        evaluate(surface, card)
