"""LA REVUE de ce que laisse un compte supprimé — le choix « Faire examiner » de `closure` (2026-12-29, refaite le 30).

Demande de Fabien : *« une page de revue des éléments sous forme de liste de cards à garder ou rejeter […] Chaque élément
est une card à vérifier quel que soit le type d'élément possédé par le compte à supprimer. Le relecteur peut être un
responsable de niveau et un administrateur a toujours la main. »*

Rien ne bouge avant la décision : ce que le compte n'avait partagé avec personne RESTE à lui, fermé, et la page le lit
de `closure.entries` — aucune liste à tenir. Garder : l'élément passe à qui décide (`card_transfer`, le transfert de
toujours) et s'ouvre dans le même geste à qui cette personne choisit (`sharing`). Rejeter : il s'efface par le geste de sa
famille. Quand plus rien n'attend, le compte part.

QUI : tout administrateur, et les responsables de l'unité de ce compte-là. Ce qui est protégé, ou encore partagé, est
réservé aux administrateurs. Ils le LISENT par son adresse (`readable`, lu par `scoping`), sans qu'il entre dans aucune
de leurs listes."""
from __future__ import annotations

import logging
from collections import Counter, deque
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from . import closure, closure_holdings

logger = logging.getLogger(__name__)

#: Ce qu'une page montre à la fois, et ce qu'une requête décide au plus (la page enchaîne les siennes).
TILES, AT_ONCE = 200, 25

#: Pourquoi un élément ne se garde pas, ou ne se rejette pas : dit à qui décide.
REFUSALS = {
    'person': "Il contient la voix ou le visage d'une personne : personne ne peut le garder à la place de son propriétaire.",
    'unmovable': "Il ne passe pas d'un compte à l'autre (une session du Lab).",
    'installed': "C'est un modèle installé : désinstallez-le d'abord, ou gardez-le.",
    'twin': "Vous en avez déjà un identique.",
    'running': "Un traitement est encore en cours sur lui : réessayez une fois fini.",
    'protected': "Sa protection ne permet pas de le reprendre.",
    'gone': "Déjà décidé, ou la revue vient d'être close.",
    'failed': "Il n'a pas pu être traité (le détail est au journal du serveur).",
    closure.WAITING: "Il était partagé : ceux qui l'ont reçu sont d'abord invités à le reprendre.",
}
RESERVED = "Protégé ou encore partagé : un administrateur le décide."
ELSEWHERE = "Il est encore partagé : le rejeter l'efface aussi chez ceux qui l'ont. Confirmez-le pour lui seul."
OVER = "Rien à examiner ici : la revue est finie, ou elle ne vous est pas confiée."


class ReviewRefused(ValueError):
    """La revue demandée n'est pas ouverte à cette personne : le motif, pour elle."""


# ── Qui examine ─────────────────────────────────────────────

def unit_responsibles(account) -> list:
    """Les responsables de l'unité de `account` (à défaut, de l'unité parente la plus proche), lui excepté."""
    from wama.common.models import OrgUnit, profile_org_codes

    from .permissions import unit_managers
    unit = OrgUnit.local().filter(code__in=profile_org_codes(getattr(account, 'profile', None))).first()
    return unit_managers(unit, but=account) if unit is not None else []


def may_review(person, account) -> bool:
    """« Un admin ou un responsable » : de l'unité de ce compte-là, pas d'une autre."""
    from .permissions import is_admin_tier
    return is_admin_tier(person) or any(person.pk == found.pk for found in unit_responsibles(account))


def suggested(account, admin=None) -> str:
    """Qui la fenêtre propose : un responsable de son unité, sinon l'administrateur qui supprime."""
    found = next(iter(unit_responsibles(account)), admin)
    return found.get_username() if found is not None else ''


def _open_to(person, account) -> dict:
    """Le plan de la revue de `account` si `person` peut l'examiner, sinon {}."""
    if account is None or account.is_active or not getattr(person, 'is_active', False):
        return {}
    plan = closure.plan_of(account)
    return plan if plan.get('choice') == closure.REVIEW and may_review(person, account) else {}


def opened(person, account_id) -> tuple:
    """`(compte, plan)` d'une revue ouverte à `person` ; lève `ReviewRefused`, du même mot qu'elle n'existe pas ou ne lui
    soit pas confiée."""
    account = get_user_model().objects.filter(pk=account_id).first()
    plan = _open_to(person, account)
    if not plan:
        raise ReviewRefused(OVER)
    return account, plan


def _protected(objects) -> set:
    from wama.common.services.protection import protected_elements
    return {_key(o) for o, _level in protected_elements(objects)}


def _shared(objects) -> set:
    from wama.common.services.card_transfer import _shared_among
    return {_key(o) for o in _shared_among(objects)}


def _guarded(objects) -> set:
    """Les clés de ceux qu'un administrateur seul décide : protégés, ou encore partagés."""
    return _shared(objects) | _protected(objects)


def _key(obj) -> str:
    return f'{obj._meta.label_lower}:{obj.pk}'


def readable(person, obj) -> bool:
    """`person` examine-t-elle `obj`, qu'un compte supprimé laisse ? Le droit de le LIRE à son adresse."""
    from wama.common.models import owner_field_of

    from .permissions import is_admin_tier
    account = getattr(obj, owner_field_of(type(obj)), None) if obj is not None else None
    if account is None or not _open_to(person, account):
        return False
    return is_admin_tier(person) or not _guarded([obj])


def readable_file(person, rel: str) -> bool:
    """De même pour un FICHIER de l'espace d'un compte supprimé : celui d'un de SES éléments que `person` lit. Pour le
    servir seulement (`media_serving.serve_media`) : l'employer dans une card demande d'abord de garder l'élément."""
    from django.apps import apps

    from wama.common.services.protection import level_of_path
    from wama.common.services.send_to import item_for_output_path
    from wama.common.utils.file_references import direct_references
    parts = str(rel).split('/')
    if len(parts) < 3 or parts[0] != 'users' or not parts[1].isdigit():
        return False
    account = get_user_model().objects.filter(pk=int(parts[1]), is_active=False).first()
    if not _open_to(person, account) or level_of_path(rel):
        return False
    carriers = [_element_of(apps.get_model(row['label'])._default_manager.filter(pk=row['pk']).first(), account)
                for row in direct_references(rel)]
    carriers.append(item_for_output_path(account, rel, carried=True)[1])
    return any(readable(person, obj) for obj in carriers)


def _element_of(row, account):
    """L'élément de `account` dont `row` porte un fichier : elle-même, la card qu'elle nomme (`ElementInput`), ou celle à
    qui elle tient (la vue d'une caméra à sa session, une ligne de lot à sa card) — la règle se juge sur lui, pas sur elle."""
    from wama.common.models import owner_id_of
    from wama.common.services.protection import named_element
    if row is None:
        return None
    if hasattr(row, 'object_type') and hasattr(row, 'object_id'):
        return named_element(row.app, row.object_type, row.object_id)
    if owner_id_of(row) is not None:
        return row
    held_by = (getattr(row, field.name) for field in row._meta.concrete_fields if field.many_to_one)
    return next((obj for obj in held_by if obj is not None and owner_id_of(obj) == account.pk), None)


# ── Ce qui attend une décision ───────────────────────────────────────

def to_review(account, plan: dict) -> list:
    """Les entrées qui attendent une décision : tout, sauf ce dont la reprise est proposée à ceux qui l'ont reçu."""
    from wama.common.models import ObjectGrant
    found = closure.entries(account, plan)
    offered = {model: set(ObjectGrant.relinquished_ids(account, model).values_list('object_id', flat=True))
               for model in {type(entry.target) for entry in found}}
    return [entry for entry in found if entry.target.pk not in offered[type(entry.target)]]


def recount(account) -> int:
    """Combien d'éléments attendent, écrit au plan pour la supervision ; chacun est prévenu quand il a de quoi décider —
    pas à chaque passage : de nouveau seulement si, tout décidé, un élément lui revient (partagé, que personne n'a repris)."""
    with transaction.atomic():
        plan = closure._plan_held(account)
        if plan.get('choice') != closure.REVIEW:
            return 0
        found = to_review(account, plan)
        held = _guarded([o for entry in found for o in entry.objects()])
        others, theirs, _offered = closure_holdings.counts(account)    # ses apps, ses projets
        plan = {**plan, 'to_review': len(found) + others,
                'reserved': sum(any(_key(o) in held for o in entry.objects()) for entry in found) + theirs}
        told_of, now = plan.get('told_of', []), _audiences(account, plan)
        if fresh := [who for who in now if who not in told_of]:   # il n'avait rien à décider jusque-là
            plan['told'] = timezone.now().isoformat()
            plan.pop('recalled', None)
            _tell(account, plan, f"Compte de {account.get_username()} :", fresh)
        plan['told_of'] = list(now)
        closure._keep(account, plan)
    return plan['to_review']


def review_url(account_id) -> str:
    from django.urls import reverse
    return reverse('accounts:account-review', args=[account_id])


def waiting(user) -> list:
    """Les revues que `user` peut faire et qui ne sont pas finies : `[{'id', 'account', 'count', 'url'}]`. Un responsable n'y
    compte pas ce qui est réservé aux administrateurs."""
    from .permissions import is_admin_tier
    found, every = [], is_admin_tier(user)
    for account in closure.closing_accounts():
        plan = _open_to(user, account)
        count = plan.get('to_review', 0) - (0 if every else plan.get('reserved', 0))
        if plan and count > 0:
            found.append({'id': account.pk, 'account': account.get_username(), 'count': count, 'url': review_url(account.pk)})
    return found


def _audiences(account, plan: dict) -> dict:
    """Qui a de quoi décider : `{'reviewer' | 'admins': (personnes, combien)}` — à qui examine, ce qu'il peut décider ; ce
    qui est réservé, aux administrateurs."""
    from .permissions import administrators, is_admin_tier
    count, reserved = plan.get('to_review', 0), plan.get('reserved', 0)
    person = get_user_model().objects.filter(pk=plan.get('recipient'), is_active=True).first()
    if person is None or not may_review(person, account):       # plus en fonction : ceux qui ont toujours la main
        person, reserved = None, count
    elif is_admin_tier(person):
        reserved = 0
    admin = closure._asker(plan)
    found = {'reviewer': ([person], count - reserved),
             'admins': ([admin] if admin is not None else administrators(like=account), reserved)}
    return {who: said for who, said in found.items() if said[1] > 0}


def _tell(account, plan: dict, about: str, who=None) -> None:
    """Prévient ceux de `who` (tous sans) de ce qu'ils peuvent décider."""
    from wama.common.utils.notifications import notify_in_app
    for key, (persons, count) in _audiences(account, plan).items():
        if who is None or key in who:
            notify_in_app(persons, 'account_review', f"{about} {count} élément(s) à examiner",
                          body="Pour chacun : gardez-le, et choisissez qui le verra, ou rejetez-le. Le compte part quand tout est décidé.",
                          url=review_url(account.pk))


def remind(now=None) -> int:
    """Chaque nuit : une revue pas finie est rappelée UNE fois, au délai de relance des partages (« Seuils et limites »).
    Un compte en échec n'arrête pas les autres."""
    from . import limits
    before = (now or timezone.now()) - timedelta(days=limits.general_rule(limits.SHARE_REMINDER_DAYS))
    told = 0
    for account in closure.closing_accounts():
        try:
            with transaction.atomic():
                plan = closure._plan_held(account)
                if (plan.get('choice') != closure.REVIEW or not plan.get('to_review') or plan.get('recalled')
                        or not plan.get('told') or parse_datetime(plan['told']) > before):
                    continue
                _tell(account, plan, f"Rappel : compte de {account.get_username()},")
                closure._keep(account, {**plan, 'recalled': True})
            told += 1
        except Exception:
            logger.exception('[comptes] revue de %s : relance non faite', account.get_username())
    return told


# ── La page ───────────────────────────────────────────────

def _scopes(person, entry, cache: dict) -> list:
    """Les portées que `person` peut offrir à cet élément en le gardant, `[{value, label}]` ; [] : il reste privé."""
    from wama.common.registries import family_of
    from wama.common.services.sharing import _porte_la_visibilite, scope_choices

    from .permissions import is_admin_tier
    registry = family_of(entry.target) if entry.is_row else None
    key = registry.key if registry is not None else entry.model
    if key not in cache:
        if not closure.movable(entry.model) or not _porte_la_visibilite(entry.target):
            cache[key] = []
        elif registry is None or registry.share_modes:
            cache[key] = scope_choices(person, entry.target)
        else:                                                  # il ne se partage pas : un administrateur le porte, s'il se porte
            cache[key] = scope_choices(person) if hasattr(entry.model, 'settle_kept') and is_admin_tier(person) else []
    return [choice for choice in cache[key] if choice['value'] != 'private']


def _refused(entry, keep: bool, objects) -> str:
    """Pourquoi cette entrée ne peut être gardée (`keep`) ou rejetée, clé de `REFUSALS`, ou ''. Un lot dont une card
    seulement ne se garde pas n'est pas refusé : chacune se juge."""
    from wama.common.services.sharing import consent_subject
    if not keep:
        return 'installed' if entry.is_row and getattr(entry.target, 'is_downloaded', False) else ''
    if not closure.movable(entry.model):
        return 'unmovable'
    return 'person' if all(consent_subject(o) for o in (objects[1:] or objects)) else ''


def _family(entry) -> str:
    return closure._row_family(entry.target) if entry.is_row else closure._family_name(entry.model)


def _preview(card) -> str:
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.preview_registry import PreviewRegistry
    surface = PreviewRegistry.key_of(type(card))
    return DetailRegistry.preview_url(surface, card.pk) if surface else ''


def _excerpt(target) -> str:
    """Ce qu'une ligne DIT, pour qui doit décider : ce que son modèle donne à relire (`review_text`), sinon sa
    description ou son texte."""
    said = getattr(target, 'review_text', None)
    text = said() if callable(said) else next(
        (value for name in ('description', 'text', 'instructions') if isinstance(value := getattr(target, name, ''), str) and value), '')
    return text if len(text) <= 1200 else text[:1200] + '…'


def _note(person, entry) -> str:
    """Ce que « garder » fera, ou ne fera pas, quand ça ne se devine pas : son modèle le dit (`KEPT_NOTE`) ; un souvenir
    gardé par un responsable ne sert que lui."""
    from .permissions import is_admin_tier
    if said := getattr(entry.model, 'KEPT_NOTE', ''):
        return said
    if not hasattr(entry.model, 'settle_kept') or is_admin_tier(person):
        return ''
    return ("Gardé, il sert à votre assistant, et à lui seul. Pour qu'il serve à une unité ou à tout WAMA, "
            "laissez-le : un administrateur peut l'ouvrir en le gardant.")


def _tile(person, entry, objects, shared: set, protected: set, scopes: dict) -> dict:
    """`outside` : comment le nommer hors de la page (l'assistant, un modèle distant) — ni un élément protégé, ni ce que
    contient un souvenir ou une discussion."""
    from wama.common.services.access_requests import _label
    from wama.common.services.protection import UNNAMED
    from wama.common.services.sharing import scope_label
    target, cards = entry.target, objects[1:] if entry.is_lot else []
    address, named = getattr(target, 'review_url', None), getattr(target, 'review_label', None)
    label = named() if callable(named) else _label(target)
    opened_to, locked = any(_key(o) in shared for o in objects), any(_key(o) in protected for o in objects)
    guarded, personal = opened_to or locked, closure._is_personal(entry)
    return {'key': _key(target), 'family': _family(entry), 'label': label,
            'outside': UNNAMED if locked else '' if personal else label, 'protected': locked,
            'nature': 'Lot' if len(cards) > 1 else 'Élément', 'text': _excerpt(target) if entry.is_row else '',
            'url': address() if callable(address) else '',
            'date': getattr(target, 'updated_at', None) or getattr(target, 'created_at', None),
            'preview_url': '' if entry.is_row else _preview(cards[0] if cards else target),
            'cards': [{'key': _key(card), 'label': _label(card), 'preview_url': _preview(card), 'shared': _key(card) in shared,
                       'protected': _key(card) in protected, 'cannot_keep': _refused(closure.Entry(card, entry.model), True, [card])}
                      for card in cards] if len(cards) > 1 else [],
            'guarded': guarded, 'shared': opened_to, 'shared_with': scope_label(target) if opened_to else '', 'note': _note(person, entry),
            'cannot_keep': REFUSALS.get(_refused(entry, True, objects), ''),
            'cannot_reject': REFUSALS.get(_refused(entry, False, objects), ''),
            # Protégé, il se garde privé : l'ouvrir demande l'accord que la fenêtre « Partager… » fait donner.
            'scopes': [] if guarded else _scopes(person, entry, scopes)}


def board(person, account_id, limit: int = TILES) -> dict:
    """Ce que montre la page de revue : `tiles`, une par élément, combien en tout (`count`), combien sont réservés à un
    administrateur (`reserved`) et combien attendent la réponse de ceux à qui leur reprise est proposée (`waiting`)."""
    from .permissions import is_admin_tier
    account, plan = opened(person, account_id)
    found = [(entry, entry.objects()) for entry in to_review(account, plan)]
    every = [o for _entry, objects in found for o in objects]
    shared, protected = _shared(every), _protected(every)
    held = shared | protected
    mine = found if is_admin_tier(person) else [
        (entry, objects) for entry, objects in found if not any(_key(o) in held for o in objects)]
    scopes: dict = {}
    others, (every_other, _theirs, _offered) = closure_holdings.tiles(person, account), closure_holdings.counts(account)
    tiles = (others + [_tile(person, entry, objects, shared, protected, scopes) for entry, objects in mine[:limit]])[:limit]
    return {'account': account, 'tiles': tiles, 'count': len(mine) + len(others),
            'reserved': len(found) - len(mine) + every_other - len(others),
            'waiting': plan.get('waiting', 0)}


# ── Décider ──────────────────────────────────────────────

def _once_theirs(person, scope: str):
    """Ce qui suit un élément gardé : l'ouvrir à `scope`, ou ce que son modèle en fait (`settle_kept`)."""
    from wama.common.services.sharing import partager_lot, scope_parts, share_scope
    visibility, target = scope_parts(scope)

    def follow(entry):
        entry.target.refresh_from_db()
        if hasattr(entry.target, 'settle_kept'):
            entry.target.settle_kept(person, scope)
        elif visibility == 'private':
            return
        elif entry.is_lot:
            partager_lot(person, entry.target, entry.model, visibility, org_unit_id=target if visibility == 'unit' else None,
                         project_id=target if visibility == 'project' else None)
        else:
            share_scope(person, entry.target, scope)
    return follow


def _decide_one(person, account, entry, keep: bool, scope: str, every: bool, everywhere: bool) -> str:
    """Décide d'une entrée ; rend '' quand c'est fait, sinon pourquoi."""
    from wama.common.services.protection import DECIDED_IN_WAMA
    from wama.common.services.protection_context import a_person_decides
    from wama.common.services.sharing import RefusDePartage
    objects = entry.objects()
    shared, protected = _shared(objects), _protected(objects)
    guarded = shared | protected
    if guarded and not every:
        return RESERVED
    if protected and not a_person_decides():
        return DECIDED_IN_WAMA[:1].upper() + DECIDED_IN_WAMA[1:] + '.'
    if shared and not keep and not everywhere:
        return ELSEWHERE
    if refusal := _refused(entry, keep, objects):
        return REFUSALS[refusal]
    if keep and scope not in ('', 'private') and (guarded or scope not in {c['value'] for c in _scopes(person, entry, {})}):
        return ("Protégé ou encore partagé, il se garde tel quel : ouvrez-le ensuite par « Partager… »." if guarded
                else "Cette portée n'est pas offerte pour cet élément.")
    todo, done, missed, reasons = deque([entry]), 0, 0, []
    while todo:
        one = todo.popleft()
        try:
            outcome, apart = closure.settle_reviewed(account, one, person, keep, _once_theirs(person, scope))
        except RefusDePartage as exc:
            outcome, apart, missed = Counter(), [], missed + max(1, len(closure._cards(one)))
            reasons.append(str(exc))
        except Exception:
            logger.exception('[comptes] revue : %s#%s non traité', one.target._meta.label, one.target.pk)
            outcome, apart = Counter({'failed': 1}), []
        todo.extend(apart)
        done += outcome[closure.GIVEN] + outcome[closure.GONE]
        for why, n in outcome.items():
            if n and why not in (closure.GIVEN, closure.GONE):
                missed += n
                reasons.append(REFUSALS.get(why, REFUSALS['failed']))
    if done and not missed:
        return ''
    said = ' '.join(dict.fromkeys(reasons)) or REFUSALS['gone']   # rien fait : un autre l'a décidé entre-temps
    return f"{done} fait(s), {missed} non : {said}" if done else said


def decide(person, account_id, keys, keep: bool, scope: str = '', everywhere: bool = False) -> dict:
    """`person` garde (`keep`) ou rejette les éléments `keys` ; `scope` ouvre ce qui est gardé (forme de
    `sharing.scope_choices`) ; `everywhere` : rejeter aussi ce qui est encore partagé, donc chez ceux qui l'ont. Rend `{'results': [{'key', 'done', 'reason'}], 'remaining', 'finished'}`. Chaque élément a sa
    transaction : un refus n'arrête pas les autres. Lève `ReviewRefused`."""
    from .permissions import is_admin_tier
    account, plan = opened(person, account_id)
    keys = list(dict.fromkeys(str(key) for key in keys))
    if len(keys) > AT_ONCE:
        raise ReviewRefused(f"{AT_ONCE} éléments au plus à la fois.")
    known, others = {}, {tile['key'] for tile in closure_holdings.tiles(person, account)}
    for entry in to_review(account, plan):
        known[_key(entry.target)] = entry
        known.update({_key(one.target): one for one in closure._cards(entry)})
    results = []
    for key in keys:
        reason = (closure_holdings.decide(person, account, key, bool(keep), bool(everywhere)) if key in others
                  else "Déjà décidé." if key not in known
                  else _decide_one(person, account, known[key], bool(keep), scope or '', is_admin_tier(person), bool(everywhere)))
        results.append({'key': key, 'done': not reason, 'reason': reason})
    left = recount(account)
    if not left:
        closure._launch(account.pk)
    logger.info('[comptes] revue de %s par %s : %d %s, il en reste %d', account.get_username(), person.get_username(),
                sum(r['done'] for r in results), 'gardé(s)' if keep else 'rejeté(s)', left)
    return {'results': results, 'remaining': left, 'finished': not left}
