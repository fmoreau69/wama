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

from . import closure

logger = logging.getLogger(__name__)

#: Ce qu'une page montre à la fois, et ce qu'une requête décide au plus (la page enchaîne les siennes).
TILES, AT_ONCE = 200, 25

#: Pourquoi un élément ne se garde pas, ou ne se rejette pas : dit à qui décide.
REFUSALS = {
    'person': "Il contient la voix ou le visage d'une personne : personne ne peut le garder à la place de son propriétaire.",
    'unmovable': "Il ne passe pas d'un compte à l'autre (une session du Lab, une exécution du Studio).",
    'installed': "C'est un modèle installé : désinstallez-le d'abord, ou gardez-le.",
    'twin': "Vous en avez déjà un identique.",
    'running': "Un traitement est encore en cours sur lui : réessayez une fois fini.",
    'protected': "Sa protection ne permet pas de le reprendre.",
    'failed': "Il n'a pas pu être traité (le détail est au journal du serveur).",
    closure.WAITING: "Il était partagé : ceux qui l'ont reçu sont d'abord invités à le reprendre.",
}
RESERVED = "Protégé ou encore partagé : un administrateur le décide."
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


def _guarded(objects) -> set:
    """Les clés de ceux qu'un administrateur seul décide : protégés, ou encore partagés."""
    from wama.common.services.card_transfer import _shared_among
    return {_key(o) for o in _shared_among(objects)} | _protected(objects)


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
    """De même pour un FICHIER de l'espace d'un compte supprimé, qu'un de ses éléments porte."""
    from wama.common.services.protection import level_of_path
    from wama.common.utils.file_references import direct_references
    parts = str(rel).split('/')
    if len(parts) < 3 or parts[0] != 'users' or not parts[1].isdigit():
        return False
    account = get_user_model().objects.filter(pk=int(parts[1]), is_active=False).first()
    return bool(_open_to(person, account)) and not level_of_path(rel) and bool(direct_references(rel))


# ── Ce qui attend une décision ───────────────────────────────────────

def to_review(account, plan: dict) -> list:
    """Les entrées qui attendent une décision : tout, sauf ce dont la reprise est proposée à ceux qui l'ont reçu."""
    from wama.common.models import ObjectGrant
    found = closure.entries(account, plan)
    offered = {model: set(ObjectGrant.relinquished_ids(account, model).values_list('object_id', flat=True))
               for model in {type(entry.target) for entry in found}}
    return [entry for entry in found if entry.target.pk not in offered[type(entry.target)]]


def recount(account) -> int:
    """Combien d'éléments attendent, écrit au plan pour la supervision ; qui examine est prévenu la première fois."""
    with transaction.atomic():
        plan = closure._plan_held(account)
        if plan.get('choice') != closure.REVIEW:
            return 0
        found = to_review(account, plan)
        held = _guarded([o for entry in found for o in entry.objects()])
        plan = {**plan, 'to_review': len(found),
                'reserved': sum(any(_key(o) in held for o in entry.objects()) for entry in found)}
        if found and not plan.get('told'):
            plan['told'] = timezone.now().isoformat()
            _tell(account, plan, f"Compte de {account.get_username()} : {len(found)} élément(s) à examiner")
        closure._keep(account, plan)
    return len(found)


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


def _tell(account, plan: dict, title: str) -> None:
    from wama.common.utils.notifications import notify_in_app

    from .permissions import administrators
    person = get_user_model().objects.filter(pk=plan.get('recipient'), is_active=True).first()
    if person is None or not may_review(person, account):       # plus en fonction : ceux qui ont toujours la main
        person = closure._asker(plan)
    notify_in_app([person] if person is not None else administrators(like=account), 'account_review', title,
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
                closure._keep(account, {**plan, 'recalled': True})
                _tell(account, plan, f"Rappel : compte de {account.get_username()}, {plan['to_review']} élément(s) à examiner")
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


def _tile(person, entry, objects, held: set, protected: set, scopes: dict) -> dict:
    """`outside` : comment le nommer hors de la page (l'assistant, un modèle distant) — ni un élément protégé, ni ce que
    contient un souvenir ou une discussion."""
    from wama.common.services.access_requests import _label
    from wama.common.services.protection import UNNAMED
    from wama.common.services.sharing import scope_label
    target, cards = entry.target, objects[1:] if entry.is_lot else []
    address, named = getattr(target, 'review_url', None), getattr(target, 'review_label', None)
    label = named() if callable(named) else _label(target)
    guarded = any(_key(o) in held for o in objects)
    locked, personal = any(_key(o) in protected for o in objects), closure._is_personal(entry)
    return {'key': _key(target), 'family': _family(entry), 'label': label,
            'outside': UNNAMED if locked else '' if personal else label, 'protected': locked,
            'nature': 'Lot' if entry.is_lot else 'Élément', 'text': _excerpt(target) if entry.is_row else '',
            'url': address() if callable(address) else '',
            'date': getattr(target, 'updated_at', None) or getattr(target, 'created_at', None),
            'preview_url': '' if entry.is_row else _preview(cards[0] if cards else target),
            'cards': [{'key': _key(card), 'label': _label(card), 'preview_url': _preview(card)} for card in cards] if len(cards) > 1 else [],
            'guarded': guarded, 'shared': scope_label(target) if guarded else '',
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
    held, protected = _guarded(every), _protected(every)
    mine = found if is_admin_tier(person) else [
        (entry, objects) for entry, objects in found if not any(_key(o) in held for o in objects)]
    scopes: dict = {}
    tiles = [_tile(person, entry, objects, held, protected, scopes) for entry, objects in mine[:limit]]
    return {'account': account, 'tiles': tiles, 'count': len(mine), 'reserved': len(found) - len(mine),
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


def _decide_one(person, account, entry, keep: bool, scope: str, every: bool) -> str:
    """Décide d'une entrée ; rend '' quand c'est fait, sinon pourquoi."""
    from wama.common.services.sharing import RefusDePartage
    objects = entry.objects()
    guarded = _guarded(objects)
    if guarded and not every:
        return RESERVED
    if refusal := _refused(entry, keep, objects):
        return REFUSALS[refusal]
    if keep and scope not in ('', 'private') and (guarded or scope not in {c['value'] for c in _scopes(person, entry, {})}):
        return ("Protégé ou encore partagé, il se garde tel quel : ouvrez-le ensuite par « Partager… »." if guarded
                else "Cette portée n'est pas offerte pour cet élément.")
    todo, done, kept_back = deque([entry]), 0, []
    while todo:
        one = todo.popleft()
        try:
            outcome, apart = closure.settle_reviewed(account, one, person, keep, _once_theirs(person, scope))
        except RefusDePartage as exc:
            outcome, apart = Counter(), []
            kept_back.append(str(exc))
        except Exception:
            logger.exception('[comptes] revue : %s#%s non traité', one.target._meta.label, one.target.pk)
            outcome, apart = Counter({'failed': 1}), []
        todo.extend(apart)
        done += outcome[closure.GIVEN] + outcome[closure.GONE]
        kept_back += [REFUSALS.get(why, REFUSALS['failed']) for why, n in outcome.items()
                      if n and why not in (closure.GIVEN, closure.GONE)]
    if not kept_back:
        return ''
    reasons = ' '.join(dict.fromkeys(kept_back))
    return f"{done} fait(s), {len(kept_back)} non : {reasons}" if done else reasons


def decide(person, account_id, keys, keep: bool, scope: str = '') -> dict:
    """`person` garde (`keep`) ou rejette les éléments `keys` ; `scope` ouvre ce qui est gardé (forme de
    `sharing.scope_choices`). Rend `{'results': [{'key', 'done', 'reason'}], 'remaining', 'finished'}`. Chaque élément a sa
    transaction : un refus n'arrête pas les autres. Lève `ReviewRefused`."""
    from .permissions import is_admin_tier
    account, plan = opened(person, account_id)
    keys = list(dict.fromkeys(str(key) for key in keys))
    if len(keys) > AT_ONCE:
        raise ReviewRefused(f"{AT_ONCE} éléments au plus à la fois.")
    known = {}
    for entry in to_review(account, plan):
        known[_key(entry.target)] = entry
        known.update({_key(one.target): one for one in closure._cards(entry)})
    results = []
    for key in keys:
        reason = ("Déjà décidé." if key not in known
                  else _decide_one(person, account, known[key], bool(keep), scope or '', is_admin_tier(person)))
        results.append({'key': key, 'done': not reason, 'reason': reason})
    left = recount(account)
    if not left:
        closure._launch(account.pk)
    logger.info('[comptes] revue de %s par %s : %d %s, il en reste %d', account.get_username(), person.get_username(),
                sum(r['done'] for r in results), 'gardé(s)' if keep else 'rejeté(s)', left)
    return {'results': results, 'remaining': left, 'finished': not left}
