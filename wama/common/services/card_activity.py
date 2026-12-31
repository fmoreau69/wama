"""
Une card ACTIVE ou DÉSACTIVÉE dans ce que sa card source COMPOSE — `WAMA_APP_GENERATION_ROUTE §10.7.6`,
« Décisions de Fabien du 2026-12-01 », revue le 2026-12-02.

D'OÙ ÇA VIENT. « Si on veut retirer une piste dans le composer ou retirer un calque sur une image ou
une vidéo, on a qu'à la désactiver. » La première forme (2026-12-01) rangeait l'état dans une table
à part, par card : une SECONDE vérité, à côté du réglage que la card source porte déjà, et qui
n'existe qu'une fois les cards nées — le Studio, l'assistant et les lots, qui disent tout AVANT
la séparation, avaient perdu le geste (revérification du même soir, R270 annulé). Décision du
2026-12-02 : « un alignement complet » — UNE vérité.

LA RÈGLE. Un process qui compose les cards dérivées de sa card DÉCLARE le réglage de celle-ci qui
nomme les parties laissées de côté (`ProcessSpec.composes_derived = '<réglage>'` : « Pistes à
retirer » pour la refusion du composer). Ce réglage EST l'état :
  • il se règle comme tout réglage du schéma — volet, ⚙ d'une card ou d'un lot, Studio, assistant —
    avant comme après la naissance des parties ;
  • désactiver une card dérivée y AJOUTE son nom (`derived_label`, sinon son rôle), la réactiver
    l'en RETIRE — par l'écrivain de réglages déclaré de l'app (`batch_views.write_element_settings`,
    celui de sa ⚙, du Studio et de la sélection) ;
  • l'état d'une card s'y LIT (son rôle ou son libellé y figure, sans tenir compte de la casse).
Le réglage est une liste TAPÉE de noms ; sa découpe et ce qu'un nom désigne sont UNE règle, celle
des cards dérivées (`derived_cards.part_names`, `names_part` : le rôle ou le libellé de la partie,
sans la casse) — la glu qui compose lit le réglage par elle aussi (`composer.tasks.removed_stems`).

GÉNÉRALISÉ LE 2026-12-20 (décision de Fabien : « un mécanisme essentiel et nécessaire partout et
pour toutes les cards, même imbriquées » ; l'activation est PORTÉE PAR LE LOT). La règle est la
même, élargie à l'autre contenant d'une card : CE QUI CONTIENT une card dit si elle en fait partie.
  • une card dérivée dont la source COMPOSE ses parties : le réglage déclaré de la source (ci-dessus) ;
  • toute autre card d'un lot : le LOT, qui retient ses membres désactivés (`BatchActivity`, table
    commune adressée comme `BatchSettings`) ;
  • IMBRIQUÉE, selon sa NATURE (décision de Fabien du 2026-12-24, après le concile ;
    `derived_cards.role_kind`) : une VARIATION et une PARTIE suivent leur source — elles n'ont de
    sens que par elle ; un EXTRAIT garde son propre état — c'est un média à part entière, on
    désactive souvent le long enregistrement POUR ne travailler que sur ses extraits. Désactiver une
    source DIT combien d'extraits restent actifs (`active_extracts`) et propose de les désactiver
    aussi : ni oubli muet, ni effet caché.
Une card désactivée garde sa place, ses réglages et ses fichiers ; « Tout lancer », le ▶ du lot,
son plan et ses cycles la sautent. Une card hors de tout lot n'a pas de contenant : elle ne se
désactive pas (refus nommé). Activer n'est JAMAIS l'effet de bord d'un geste sur une sélection
(Fabien, même jour) : c'est un geste à part, « Activer seulement la sélection » compris
(`keep_only`).
Sans exception depuis le 2026-12-24 (décision de Fabien) : la refusion du composer lancée sur une
sélection de pistes (`ProcessSpec.from_selection`) écrivait « Pistes à retirer », donc désactivait
les autres ; elle vaut désormais pour son seul rendu (`process_views.start_on_selection`).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)


def composing_setting(card) -> tuple:
    """`(source, nom du réglage)` quand `card` est une card DÉRIVÉE dont un process de la source
    compose les parties (`ProcessSpec.composes_derived`) ; `(None, '')` sinon. Une PARTIE seulement, séparée ou ajoutée :
    un extrait ou une variation de la même source n'entre pas dans ce qu'elle compose, c'est son lot
    qui le tient."""
    from wama.common.utils.derived_cards import ADDED, PART, role_kind
    source = getattr(card, 'derived_from', None) if getattr(card, 'derived_from_id', None) else None
    if source is None or role_kind(getattr(card, 'derived_role', '')) not in (PART, ADDED):
        return None, ''
    # Le pipeline DÉCLARÉ par l'app, pas celui de la card (`pipeline_of`) : ce qu'une card ajoute à
    # son pipeline ne peut pas composer (`process_pipeline._NOT_ADDABLE`), et lire l'ajout de chaque
    # source coûtait une requête par card à chaque chargement de file.
    from wama.common.services.process_pipeline import app_pipeline
    pipeline = app_pipeline(source._meta.app_label)
    for spec in (pipeline.specs if pipeline else ()):
        if isinstance(spec.composes_derived, str) and spec.composes_derived:
            return source, spec.composes_derived
    return None, ''


def _named(card, value) -> bool:
    """Le réglage `value` nomme-t-il cette card ? La découpe et la règle communes des parties
    (`derived_cards.part_names`, `names_part`) : son rôle ou son libellé, sans la casse."""
    from wama.common.utils.derived_cards import names_part, part_names
    role, label = getattr(card, 'derived_role', ''), getattr(card, 'derived_label', '')
    return any(names_part(name, role, label) for name in part_names(value))


#: Profondeur au-delà de laquelle une chaîne de sources n'est plus suivie (une boucle de données).
_MAX_DEPTH = 16


def _lot_of(card):
    from wama.common.utils.batch_common import batch_of
    try:
        return batch_of(card)
    except Exception:                      # une card sans rattachement lisible n'a pas de lot
        return None


def _lot_inactive(lots) -> dict:
    """`{adresse du lot: {ids désactivés}}` — UNE requête pour tous les lots donnés."""
    from django.db.models import Q

    from wama.common.models import BatchActivity
    from wama.common.services.batch_settings import address
    keys = {tuple(address(lot).values()) for lot in lots if lot is not None}
    if not keys:
        return {}
    query = Q()
    for app, kind, pk in keys:
        query |= Q(app=app, batch_type=kind, batch_id=pk)
    return {(r.app, r.batch_type, r.batch_id): {str(i) for i in (r.inactive or [])}
            for r in BatchActivity.objects.filter(query)}


def _own_active(card, lot_inactive=None) -> bool:
    """La card est-elle active dans SON contenant, sans regarder ce qui la porte ?"""
    source, setting = composing_setting(card)
    if setting:
        return not _named(card, getattr(source, setting, ''))
    lot = _lot_of(card)
    if lot is None:
        return True
    from wama.common.services.batch_settings import address
    known = lot_inactive if lot_inactive is not None else _lot_inactive([lot])
    return str(card.pk) not in known.get(tuple(address(lot).values()), set())


def _followed_source(card):
    """La card source dont `card` SUIT l'état — une variation, une partie ; None pour un extrait, qui
    garde le sien, et pour une card qui ne dérive de rien."""
    from wama.common.utils.derived_cards import SEGMENT, role_kind
    if not getattr(card, 'derived_from_id', None):
        return None
    if role_kind(getattr(card, 'derived_role', '')) == SEGMENT:
        return None
    return getattr(card, 'derived_from', None)


def is_part_active(card) -> bool:
    """Cette PARTIE entre-t-elle dans ce que sa source compose ? Son propre état, sans celui de la source."""
    return _own_active(card)


def is_active(card, _depth: int = 0) -> bool:
    """La card est-elle active ? Active dans son contenant (le réglage de la source qui compose ses
    parties, ou son lot), et — variation ou partie — la card dont elle dérive l'est aussi."""
    if not _own_active(card):
        return False
    source = _followed_source(card)
    if source is None or _depth >= _MAX_DEPTH:
        return True
    return is_active(source, _depth + 1)


def inactive_ids(items, _depth: int = 0) -> set:
    """Les identifiants (texte) des cards de `items` qui sont désactivées — les lots et leurs
    lignes de liaison chargés en masse (`prefetch_batches`), l'état des lots lu en UNE requête :
    le compte de requêtes ne grandit pas avec le nombre de cards (le menu de card en demande
    jusqu'à 500 à la fois). Les sources que des cards SUIVENT se lisent de même, ensemble, étage par
    étage (2026-12-29 : trois requêtes par card dérivée depuis que la file compte les actives)."""
    from django.db.models import Prefetch, prefetch_related_objects

    from wama.common.utils.batch_common import prefetch_batches, without_heavy_fields
    items = [item for item in items or () if getattr(item, 'pk', None) is not None]
    derived = {}
    for item in items:
        if getattr(item, 'derived_from_id', None) and hasattr(type(item), '_meta'):
            derived.setdefault(type(item), []).append(item)
    for model, cards in derived.items():
        parents = model._meta.get_field('derived_from').related_model._base_manager.all()
        prefetch_related_objects(cards, Prefetch('derived_from', queryset=without_heavy_fields(parents)))
    prefetch_batches(items)
    known = _lot_inactive([_lot_of(item) for item in items
                           if not composing_setting(item)[1]])
    out, followed = set(), []
    for item in items:
        if not _own_active(item, known):
            out.add(str(item.pk))
            continue
        source = _followed_source(item)
        if source is not None and _depth < _MAX_DEPTH:
            followed.append((item, source))
    sources = {}
    for _item, source in followed:
        sources.setdefault(type(source), {})[source.pk] = source
    off = {(model, pk) for model, rows in sources.items() for pk in inactive_ids(rows.values(), _depth + 1)}
    return out | {str(item.pk) for item, source in followed if (type(source), str(source.pk)) in off}


def active_only(items) -> list:
    """`items` sans ses cards désactivées, dans leur ordre — ce que lancent « Tout lancer » et le
    ▶ d'un lot."""
    items = list(items or ())
    off = inactive_ids(items)
    return [item for item in items if str(item.pk) not in off]


def active_extracts(cards, user) -> list:
    """Les EXTRAITS encore actifs des cards `cards` que `user` peut modifier : ce que la désactivation
    d'une source laisse actif, et que la page propose de désactiver aussi — ceux de ses variations et de
    ses parties compris, à toute profondeur : elles s'éteignent avec elle, leurs extraits non."""
    from wama.common.utils.derived_cards import SEGMENT, role_kind
    from wama.common.utils.scoping import can_edit
    cards = [card for card in cards or () if hasattr(card, 'derived_from_id')]
    if not cards:
        return []
    chosen = {card.pk for card in cards}
    extracts, reached, level = [], set(chosen), chosen
    for _depth in range(_MAX_DEPTH):
        born = [c for c in type(cards[0]).objects.filter(derived_from__in=level) if c.pk not in reached]
        reached.update(c.pk for c in born)
        extracts += [c for c in born if role_kind(c.derived_role) == SEGMENT]
        level = {c.pk for c in born if role_kind(c.derived_role) != SEGMENT}
        if not level:
            break
    extracts.sort(key=lambda card: card.pk)
    return [card for card in active_only(extracts) if can_edit(user, card)]


def nothing_to_launch(items) -> str:
    """Pourquoi un lancement n'a rien lancé quand TOUTES ses cards sont désactivées ; '' sinon. Dit par
    le ▶ d'un lot et par « Tout lancer » : un geste sans effet ne se tait pas (2026-12-24)."""
    items = list(items or ())
    if not items or active_only(items):
        return ''
    return ("Rien n'est lancé : la card est désactivée." if len(items) == 1 else
            f"Rien n'est lancé : les {len(items)} cards sont désactivées.") \
        + " Réactivez celles à traiter (menu « … »)."


def _write_lot(lot, ids, active: bool) -> int:
    """Pose l'état de `ids` (texte) dans le lot, sous VERROU de sa ligne ; rend le nombre de cards
    dont l'état a changé. La ligne part quand plus rien n'est désactivé."""
    from django.db import transaction

    from wama.common.models import BatchActivity
    from wama.common.services.batch_settings import address
    with transaction.atomic():
        row, _created = BatchActivity.objects.select_for_update().get_or_create(**address(lot))
        before = {str(i) for i in (row.inactive or [])}
        after = (before - set(ids)) if active else (before | set(ids))
        if after == before:
            if not after:
                row.delete()
            return 0
        if after:
            row.inactive = sorted(after, key=lambda i: (len(i), i))
            row.save(update_fields=['inactive', 'updated_at'])
        else:
            row.delete()
        return len(after ^ before)


def forget(lot) -> int:
    """Le lot disparaît : ce qu'il laissait de côté aussi (appelé avec `batch_settings.forget`)."""
    from wama.common.models import BatchActivity
    from wama.common.services.batch_settings import address
    try:
        return BatchActivity.objects.filter(**address(lot)).delete()[0]
    except Exception:
        logger.warning("[card_activity] état du lot %s non retiré", address(lot), exc_info=True)
        return 0


def set_active(card, active: bool, user=None, place: str = 'settings') -> bool:
    """Active ou désactive la card dans SON contenant. Rend True quand l'état a changé.
      • card dérivée dont la source compose ses parties : son nom retiré du réglage déclaré de la
        source, ou ajouté — par l'écrivain de réglages DÉCLARÉ de l'app, celui de sa ⚙, de son lot,
        du Studio et de la sélection (`batch_views.write_element_settings`), avec ses règles et ses
        refus ; `user`, `place` : qui, et d'où, pour l'historique de la source ;
      • card d'un lot : son identifiant retiré de ce que le lot laisse de côté, ou ajouté.
    Lève `RuntimeError` en le disant quand rien ne contient cette card (hors de tout lot), ou que
    l'app refuse la valeur."""
    from django.db import transaction

    from wama.common.utils.batch_views import element_declaration, write_element_settings
    from wama.common.utils.derived_cards import names_part, part_names
    source, setting = composing_setting(card)
    if not setting:
        lot = _lot_of(card)
        if lot is None:
            raise RuntimeError("Cette card n'est dans aucun lot : rien ne la contient, elle ne se "
                               "désactive pas.")
        return bool(_write_lot(lot, [str(card.pk)], active))
    role, label = card.derived_role, getattr(card, 'derived_label', '')
    element_declaration(type(source))        # un processus sans les vues de l'app les charge
    # Lire, modifier, écrire sous VERROU de la ligne de la source : deux cards désactivées au même
    # instant (deux onglets, l'assistant et la page) écrivent le même réglage — sans lui, la
    # seconde écriture effaçait la première.
    with transaction.atomic():
        fresh = type(source).objects.select_for_update().get(pk=source.pk)
        names = part_names(getattr(fresh, setting, ''))
        kept = [name for name in names if not names_part(name, role, label)]
        wanted = kept if active else kept + [label or role]
        if wanted == names:
            return False
        value = ', '.join(wanted)
        try:
            # Vide compris : pour un réglage de texte, le vide est une valeur
            # (`param_schema.emptied_values`) — la dernière partie réactivée vide le réglage.
            write_element_settings(fresh, {setting: value}, user=user, place=place)
        except (ValueError, LookupError) as refused:
            raise RuntimeError(str(refused)) from refused
    setattr(source, setting, value)          # la source déjà chargée par l'appelant suit
    return True


def set_many(cards, active: bool, user=None, place: str = 'settings') -> int:
    """Le même geste sur une SÉLECTION : chaque card dans son contenant (les cards d'un même lot en
    UNE écriture). Rend le nombre de cards dont l'état a changé ; une card sans contenant est
    passée (elle ne se désactive pas), les autres reçoivent le geste."""
    from wama.common.services.batch_settings import address
    by_lot, changed = {}, 0
    for card in cards or ():
        if composing_setting(card)[1]:
            changed += int(set_active(card, active, user=user, place=place))
            continue
        lot = _lot_of(card)
        if lot is not None:
            by_lot.setdefault(tuple(address(lot).values()), (lot, []))[1].append(str(card.pk))
    for lot, ids in by_lot.values():
        changed += _write_lot(lot, ids, active)
    return changed


def keep_only(cards, user=None, place: str = 'settings') -> int:
    """« Activer seulement la sélection » : dans chaque contenant des cards choisies (leur lot, ou
    la source qui compose leurs parties), les cards choisies s'activent, les AUTRES se désactivent.
    Un geste à part, jamais l'effet d'un autre geste sur la sélection. Rend le nombre de cards dont
    l'état a changé. Les « autres » sont celles du MÊME contenant qu'une card choisie
    (revérification du 2026-12-20 : prises dans le lot, elles pouvaient écrire le réglage d'une
    autre source que celles des cards choisies, que personne n'avait vérifiée)."""
    from wama.common.services.batch_plan import lot_cards
    cards = list(cards or ())
    chosen = {(type(card), str(card.pk)) for card in cards}
    held_in = {_container_key(card) for card in cards} - {None}
    seen, others = set(), []
    for card in cards:
        for member in lot_cards(card):
            key = (type(member), str(member.pk))
            if key in seen or key in chosen:
                continue
            seen.add(key)
            if _container_key(member) in held_in:
                others.append(member)
    return set_many(cards, True, user, place) + set_many(others, False, user, place)


def _container_key(card):
    """Ce qui CONTIENT `card` (la source qui compose ses parties, sinon son lot), comme clé ; None
    sans contenant."""
    source, setting = composing_setting(card)
    if setting:
        return ('source', type(source), source.pk)
    lot = _lot_of(card)
    if lot is None:
        return None
    from wama.common.services.batch_settings import address
    return ('lot',) + tuple(address(lot).values())
