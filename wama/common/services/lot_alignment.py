"""UN ANCIEN LOT « même fichier » DEVIENT UNE SOURCE ET SES VARIATIONS (décision (3) de Fabien du 2026-12-08, reprise le
2026-12-29 : « chacun après son accord » ; règle : `WAMA_QUALITE §10.12`, marche 3).

Avant le plan d'essais, essayer plusieurs réglages sur un fichier voulait dire dupliquer sa card : le lot est fait de
cards qui portent la même entrée. La forme d'aujourd'hui est une card source qui tient les valeurs essayées, et une
variation par combinaison (`derived_cards.variation_parts`).

UN LOT NE SE TRANSFORME QUE S'IL EST DÉJÀ UN PLAN (`judge`) : les variations que la source ferait naître sont exactement
ses cards, une pour une. Sinon un ▶ sur la source lancerait des combinaisons que personne n'a demandées, ou réécrirait
les réglages d'une card déjà traitée. Tout autre lot est listé avec sa raison, et reste comme il est.

RIEN N'EST DÉPLACÉ NI EFFACÉ (`align`) : le lot garde son numéro, son nom et ses cards, avec leurs résultats, leurs
mesures et leurs versions. Il naît UNE card, la source, copie sans résultat de la première, à la place du lot dans la
file ; les cards disent qu'elles en viennent. Revenir en arrière (`undo`) retire ce lien, et la source si elle n'a pas
servi.
"""
import copy
import logging

from django.db import transaction

logger = logging.getLogger(__name__)


class NotAligned(ValueError):
    """Ce lot ne se transforme pas (ou ne se rend pas) : la raison, dite à la personne."""


def _name(value) -> str:
    return value.name


def _size(value):
    """La taille d'un fichier : deux tailles, deux contenus — sans rien lire. Son chemin quand il n'est plus là."""
    try:
        return value.size
    except (OSError, NotImplementedError, ValueError):
        return value.name


def _digest(value) -> str:
    """Le CONTENU d'un fichier ; son chemin quand il ne se lit pas (il ne vaut alors que lui-même)."""
    from wama.common.utils.provenance import sha256_of
    try:
        return sha256_of(value.path, limite=float('inf')) or value.name
    except (NotImplementedError, ValueError):
        return value.name


def _received(card, read) -> tuple:
    """`(entrée, le reste)` : l'entrée déclarée et son texte ; ce que la card a reçu d'autre — chaque fichier dit par
    `read` (son nom, sa taille, son contenu)."""
    from wama.common.services.batch_identity import element_entry, entry_file
    from wama.common.utils.port_fields import ranked_files
    main, files = entry_file(card), ranked_files(card)
    entry = next((read(value) for _port, _rank, value in files if value.name == main), main)
    others = [(port, rank, read(value)) for port, rank, value in files if value.name != main]
    return (entry, element_entry(card)['text']), others


def _same_entry(cards) -> tuple:
    """`(la même entrée ?, les mêmes autres fichiers ?)`. Un fichier partagé se reconnaît à son nom ; deux copies, à leur
    contenu, lu seulement quand les tailles sont égales."""
    for read in (_name, _size, _digest):
        received = [_received(card, read) for card in cards]
        entry, others = received[0]
        if not any(entry):
            return False, False
        same = all(one == entry for one, _ in received)
        if read is _size and not same:
            return False, False
        if same and all(rest == others for _, rest in received):
            return True, True
    return same, False


def _truths(card) -> tuple:
    """`(référence, résultat importé)` d'une card, par contenu — `('', '')` pour une app qui ne se mesure pas."""
    from wama.common.services.result_evaluation import evaluation_spec
    from wama.common.utils.detail_registry import DetailRegistry
    spec = evaluation_spec(DetailRegistry.surface_of(type(card)) or '')
    held = [getattr(card, field, None) if field else None
            for field in ((spec.reference_field, spec.result_field) if spec else ('', ''))]
    return tuple(_digest(value) if getattr(value, 'name', '') else '' for value in held)


def _values(card, names) -> dict:
    from wama.common.services.revisions import json_safe
    return {name: json_safe(getattr(card, name, None)) for name in names}


def _plan(cards) -> tuple:
    """`({réglage: [valeurs]}, {pk: rôle})` : ce que la source tiendrait, et la variation que chaque card est déjà.
    Lève `NotAligned` quand les cards ne sont pas, une pour une, les variations de ce plan."""
    from wama.common.services.revisions import json_safe, settings_snapshot
    from wama.common.utils.auto_model import is_auto
    from wama.common.utils.derived_cards import element_schema, variation_parts
    from wama.common.utils.param_schema import _pget
    held = [settings_snapshot(card._meta.app_label, card) for card in cards]
    schema = {_pget(p, 'name'): p for p in element_schema(cards[0])}
    differ = [name for name in dict.fromkeys(name for one in held for name in one)
              if any(one.get(name) != held[0].get(name) for one in held)]
    if not differ:
        raise NotAligned("ses cards ont toutes les mêmes réglages : ce sont des copies, pas des variations")

    def label(name):
        return str(_pget(schema[name], 'label', '') or name) if name in schema else name
    alone = [label(name) for name in differ if name not in schema or not _pget(schema[name], 'several')]
    if alone:
        raise NotAligned("elles diffèrent par des réglages qu'une card ne tient pas encore en plusieurs valeurs : "
                         + ', '.join(alone))
    plan = {}
    for name in differ:
        values = [getattr(card, name) for card in cards]
        if any(isinstance(value, (list, tuple)) for value in values) or (
                _pget(schema[name], 'options_source') == 'catalog' and any(is_auto(value) for value in values)):
            raise NotAligned(f"« {label(name)} » y vaut « Auto » ou une liste : rien ne dit quel modèle c'était")
        plan[name] = [value for index, value in enumerate(values) if value not in values[:index]]
    ghost = copy.copy(cards[0])
    for name, values in plan.items():
        setattr(ghost, name, values)
    parts, roles = variation_parts(ghost), {}
    for role, values in parts:
        wanted = {name: json_safe(value) for name, value in values.items()}
        same = [card for card in cards if _values(card, wanted) == wanted]
        if len(same) > 1:
            raise NotAligned(f"{len(same)} de ses cards ont les mêmes réglages")
        for card in same:
            roles[card.pk] = role
    if len(roles) < len(cards):
        raise NotAligned("deux de ses cards font la même chose sous des réglages différents")
    if len(parts) > len(cards):
        raise NotAligned(f"{len(parts) - len(cards)} des {len(parts)} combinaisons de ses réglages n'ont jamais été "
                         f"jouées : un ▶ sur la source les lancerait")
    return plan, roles


def judge(lot, model) -> dict | None:
    """Un lot dont toutes les cards portent la MÊME entrée et dont aucune ne vient d'une autre : `{lot, cards, why,
    plan, roles}` — `why` vide quand il se transforme, sinon la raison. None pour tout autre lot. N'écrit rien."""
    from wama.common.models import DerivedCardMixin
    from wama.common.services.card_transfer import _shared_now
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.services.protection import strictest_of
    from wama.common.utils.batch_common import batch_elements
    from wama.common.utils.media_marks import port_cuts
    cards = [card for card in batch_elements(lot, model) if card is not None]
    if len(cards) < 2 or any(getattr(card, 'derived_from_id', None) for card in cards):
        return None
    same, alike = _same_entry(cards)
    if not same:
        return None
    found = {'lot': lot, 'cards': cards, 'why': '', 'plan': {}, 'roles': {}}
    try:
        if not issubclass(model, DerivedCardMixin):
            raise NotAligned("les cards de cette app ne se rangent pas encore sous une card source")
        if any(card.status in OPEN_STATES for card in cards):
            raise NotAligned("une de ses cards est en cours")
        if _shared_now([lot, *cards]):
            raise NotAligned("il est partagé : la card source ne le serait pas")
        if strictest_of([lot, *cards]):
            raise NotAligned("il est protégé")
        truths = [_truths(card) for card in cards]
        if not alike:
            raise NotAligned("ses cards n'ont pas reçu les mêmes fichiers en plus de l'entrée")
        if any(reference != truths[0][0] for reference, _result in truths):
            raise NotAligned("ses cards n'ont pas la même référence")
        if any(result for _reference, result in truths):
            raise NotAligned("un résultat y a été importé : il n'y a rien à rejouer")
        cuts = [port_cuts(card) for card in cards]
        if any(cut != cuts[0] for cut in cuts):
            raise NotAligned("ses cards ne coupent pas l'entrée de la même façon")
        found['plan'], found['roles'] = _plan(cards)
    except NotAligned as reason:
        found['why'] = str(reason)
    return found


def align(lot, model) -> dict:
    """Transforme `lot` — `{app, model, lot, source, cards}`, ce que `undo` relit. Lève `NotAligned`, sans rien écrire."""
    from wama.common.models import LineageLink
    from wama.common.services import binders, lineage
    from wama.common.utils.batch_common import place_copy
    from wama.common.utils.batch_views import element_declaration
    from wama.common.utils.derived_cards import variation_parts
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.queue_duplication import duplicate_instance
    with transaction.atomic():
        lot = type(lot).objects.select_for_update().get(pk=lot.pk)
        found = judge(lot, model)
        if found is None:
            raise NotAligned("ses cards ne portent pas toutes la même entrée, ou viennent déjà d'une autre card")
        if found['why']:
            raise NotAligned(found['why'])
        first, declared = found['cards'][0], element_declaration(model)
        source = duplicate_instance(first, clear_fields=list(declared['output_fields']),
                                    reset_fields={**dict(declared['reset_on_duplicate']), **found['plan']})
        own = place_copy(source, first, batch_model=declared['batch_model'], item_extra=declared['item_extra'],
                         batch_extra=declared['batch_extra'], alone=True, **dict(declared['link']))
        # La place du lot dans la file : son ordre posé à la main, et sa date, que lisent les autres tris.
        type(lot).objects.filter(pk=own.pk).update(queue_index=lot.queue_index, created_at=lot.created_at)
        binders.file_beside(lot.user, DetailRegistry.surface_of(model), first, lot, source)
        # La source n'est la copie de personne : ce sont les cards qui viennent d'elle.
        LineageLink.objects.filter(**lineage._side('derived', source), relation=LineageLink.RELATION_COPY).delete()
        for card in found['cards']:
            card.derived_from, card.derived_role = source, found['roles'][card.pk]
            model.objects.filter(pk=card.pk).update(derived_from=source, derived_role=card.derived_role)
            lineage.record(card, relation=lineage._cut_relation(card), source=source, gesture='lot.align', user=lot.user)
        born = {role for role, _values_ in variation_parts(model.objects.get(pk=source.pk))}
        if born != set(found['roles'].values()):
            raise NotAligned("la source ne redonnerait pas ses cards : rien n'est changé")
    logger.info("[lot_alignment] %s : lot #%s sous la card source #%s", model._meta.label, lot.pk, source.pk)
    return {'app': model._meta.app_label, 'model': model.__name__, 'lot': lot.pk, 'source': source.pk,
            'cards': [card.pk for card in found['cards']]}


def undo(done: dict) -> dict:
    """Rend le lot de `done` (ce que `align` a rendu) à sa forme d'avant : `{cards, source_removed}`. La source part si
    elle n'a jamais été lancée et n'a pas d'autre card sous elle ; sinon elle reste, comme une card ordinaire."""
    from django.apps import apps

    from wama.common.models import JOB_PENDING, LineageLink
    from wama.common.utils.batch_views import discard_entry
    model = apps.get_model(done['app'], done['model'])
    with transaction.atomic():
        source = model.objects.filter(pk=done['source']).first()
        cards = list(model.objects.filter(pk__in=done['cards'], derived_from_id=done['source']))
        for card in cards:
            LineageLink.objects.filter(
                derived_app=done['app'], derived_object_type=model.__name__, derived_object_id=str(card.pk),
                source_object_id=str(done['source']), relation=LineageLink.RELATION_VARIATION).delete()
        model.objects.filter(pk__in=[card.pk for card in cards]).update(derived_from=None, derived_role='')
        unused = (source is not None and source.status == JOB_PENDING
                  and not model.objects.filter(derived_from=source).exists())
        if unused:
            discard_entry(source, model)
    return {'cards': len(cards), 'source_removed': unused}
