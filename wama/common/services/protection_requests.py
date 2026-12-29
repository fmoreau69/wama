"""Lever la protection posée par un AUTRE — la demander à qui la tient, ou à un administrateur (`ROADMAP §16.4bis`).

Décision de Fabien du 2026-12-29 : « un administrateur doit pouvoir garder la main […] avec acceptation du
propriétaire s'il existe encore. Si le propriétaire n'existe plus, l'administrateur reprend la main. »

QUI DEMANDE : le propriétaire de l'élément, arrêté par la marque d'un autre (sa copie d'une card protégée) ; un
administrateur, sur tout élément qu'il voit. QUI RÉPOND, marque par marque :
  • ce qui la porte existe encore : son propriétaire ;
  • ce qui la portait a été supprimé : le compte qui l'avait posée ;
  • ce compte n'existe plus : un administrateur — avec l'accord du propriétaire de l'élément quand c'est lui,
    l'administrateur, qui le demande pour l'élément d'un autre.
Accepter lève SES marques, pour CET élément seul : ce dont il est tiré reste protégé. Ce qui vient d'un contenant
(lot, classeur, projet) ne se demande que sur ce contenant. Sans réponse, la protection reste : aucun délai ne la lève.

Une demande est une ligne `ObjectGrant` proposée, comme un retrait (`share_removal`) : `granted_by` demande,
`beneficiary` répond ; sans bénéficiaire et `requested`, elle attend un administrateur.
"""
from __future__ import annotations

import logging

from .protection import (DECIDED_IN_WAMA, LABELS, RANK, ProtectionRefused, _graph, _id, _key, _may_set, _named,
                         _refresh_reading_list, describe, level_of, offered_levels, settle_requests, strictest)

logger = logging.getLogger(__name__)

#: `ObjectGrant.LEVEL_UNPROTECT`, écrit ici : un processus d'avant la relance lit ce module avec l'ancien modèle.
LEVEL = 'unprotect'
REQUESTED_KIND, ARBITRATION_KIND = 'protection_requested', 'protection_arbitration'
ANSWERED_KIND = 'protection_answered'

#: Qui répond quand plus aucun compte ne le peut.
ADMINISTRATORS = 0


def _owner_of(obj):
    from wama.common.models import Project, owner_id_of
    return owner_id_of(obj) or (obj.lead_id if isinstance(obj, Project) else None)


def _is_admin(user) -> bool:
    from wama.accounts.permissions import is_admin_tier
    return is_admin_tier(user)


def _may_ask(user, item) -> bool:
    return bool(getattr(user, 'pk', None) and offered_levels(item)
                and (_may_set(user, item, _owner_of(item)) or _is_admin(user)))


def _deciders(graph, item, asker) -> dict:
    """`{marque: compte}` — qui peut lever, pour `item`, chaque marque qui ne vient pas d'un contenant, quand
    `asker` le demande ; `ADMINISTRATORS` : plus personne d'autre."""
    key, owner, found = _key(item), _owner_of(item), {}
    for mark in set(graph.of(key)) - set(graph.held(key)):
        bearer = graph.objects.get(mark)
        if bearer is not None:
            who = asker.pk if _may_set(asker, bearer, _owner_of(bearer)) else _owner_of(bearer)
        else:
            who = graph.rows[mark].set_by_id
        if who is None and _is_admin(asker) and owner not in (None, asker.pk):
            who = owner
        found[mark] = who or ADMINISTRATORS
    return found


def _waiting(item):
    from wama.common.models import ObjectGrant
    return ObjectGrant.objects.filter(
        object_type=item._meta.label, object_id=item.pk, level=LEVEL, offered=True,
        state__in=(ObjectGrant.STATE_OFFERED, ObjectGrant.STATE_REQUESTED))


def offer(item, user, graph) -> dict | None:
    """Ce que le menu de `item` propose à `user` : `{label, means, direct, waiting}`, ou None quand rien n'est à
    demander — `direct` : il décide lui-même (un administrateur, plus personne d'autre)."""
    if graph is None or not _may_ask(user, item):
        return None
    others = {who for who in _deciders(graph, item, user).values() if who != user.pk}
    if not others:
        return None
    direct = others == {ADMINISTRATORS} and _is_admin(user)
    if direct:
        label, means = 'Lever la protection', "le compte qui l'avait posée n'existe plus : un administrateur décide"
    else:
        label = 'Demander à la lever'
        means = ("à un administrateur : le compte qui l'avait posée n'existe plus" if others == {ADMINISTRATORS}
                 else 'à qui la tient ; pour cet élément seul')
    asked = {who or ADMINISTRATORS for who in _waiting(item).filter(granted_by=user)
             .values_list('beneficiary_id', flat=True)}
    return {'label': label, 'means': means, 'direct': direct, 'waiting': not direct and others <= asked}


def ask(user, item) -> dict:
    """`user` DEMANDE que la protection de `item` soit levée : une ligne par compte qui la tient, une aux
    administrateurs si plus personne ne la tient ; ce qu'un administrateur décide seul est levé aussitôt. Une
    demande en attente n'est pas recréée. Rend `{lifted, asked, …describe}`."""
    from django.db import transaction

    from wama.common.services.protection_context import a_person_decides
    if not _may_ask(user, item):
        raise ProtectionRefused("Seul le propriétaire d'un élément, ou un administrateur, demande que sa protection "
                                "soit levée.")
    graph, key = _graph([item]), _key(item)
    found = graph.of(key) if graph is not None else {}
    if not found:
        raise ProtectionRefused("Cet élément n'est pas protégé.", status=409)
    deciders = {mark: who for mark, who in _deciders(graph, item, user).items() if who != user.pk}
    if not deciders:
        held = graph.held(key)
        if not held:
            raise ProtectionRefused('Vous pouvez lever cette protection vous-même.', status=409)
        mark = next(iter(held))
        holder = graph.objects.get(mark)
        raise ProtectionRefused(
            f"La protection vient de ce qui le contient ({_named(holder, mark, user)}) : "
            + ('demandez-la là.' if holder is not None and _may_ask(user, holder) else
               f"seul {'son propriétaire' if holder is None or _owner_of(holder) else 'un administrateur'} "
               "peut l'y lever."), status=409)
    direct = {mark: found[mark] for mark, who in deciders.items() if who == ADMINISTRATORS} if _is_admin(user) else {}
    if direct and not a_person_decides():
        raise ProtectionRefused(DECIDED_IN_WAMA[0].upper() + DECIDED_IN_WAMA[1:] + '.')
    with transaction.atomic():
        if direct:
            _lift(item, direct, user)
        asked = [_ask_one(user, item, who) for who in sorted({w for m, w in deciders.items() if m not in direct})]
    return {**describe(item, user), 'lifted': len(direct), 'asked': len(asked)}


def _ask_one(user, item, who):
    """La ligne de la demande à `who` (`ADMINISTRATORS` : à trancher par l'un d'eux), et sa notification."""
    from django.contrib.auth import get_user_model

    from wama.accounts.permissions import administrators
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import _label, request_page_url
    from wama.common.services.share_removal import may_arbitrate
    from wama.common.services.sharing import _family_label, _tell_person
    beneficiary = who or None
    existing = _waiting(item).filter(granted_by=user, beneficiary_id=beneficiary).first()
    if existing is not None:
        return existing
    grant = ObjectGrant.objects.create(
        object_type=item._meta.label, object_id=item.pk, level=LEVEL, offered=True, granted_by=user,
        beneficiary_id=beneficiary, state=ObjectGrant.STATE_OFFERED if who else ObjectGrant.STATE_REQUESTED)
    title = f"{user.get_username()} demande de lever la protection de « {_label(item)} »"
    if who:
        told = [get_user_model().objects.get(pk=who)]
        why = f"Elle vient de {comes_from(grant, item, told[0])}. Accepter la lève pour cet élément seul ; refuser la garde."
    else:
        told = [admin for admin in administrators(like=user) if may_arbitrate(admin, grant)]
        why = "Le compte qui l'avait posée n'existe plus : un administrateur décide. Refuser la garde."
    for person in told:
        _tell_person(person, REQUESTED_KIND if who else ARBITRATION_KIND, title, f"{_family_label(item)}. {why}",
                     request_page_url(grant), item)
    return grant


def _marks_of(grant, item) -> dict:
    """`{marque: niveau}` — ce que lèverait, maintenant, la réponse à `grant`."""
    graph = _graph([item])
    if graph is None or grant.granted_by is None:
        return {}
    found = graph.of(_key(item))
    return {mark: found[mark] for mark, who in _deciders(graph, item, grant.granted_by).items()
            if who == (grant.beneficiary_id or ADMINISTRATORS)}


def _still_asked(grant, item) -> dict:
    """`_marks_of`, ou rien quand qui demandait n'a plus à le faire : l'élément n'est plus le sien."""
    asker = grant.granted_by
    return _marks_of(grant, item) if item is not None and asker is not None and _may_ask(asker, item) else {}


def comes_from(grant, item, viewer) -> str:
    """D'où vient ce que `grant` demande de lever, dit à `viewer`."""
    from .protection import _load
    marks, key = _marks_of(grant, item), _key(item)
    alive = _load(set(marks) - {key})
    names = [_named(alive.get(mark), mark, viewer) for mark in sorted(marks) if mark != key]
    return ', '.join(dict.fromkeys((['son propre réglage'] if key in marks else []) + names))


def facts(grant, item, viewer) -> dict:
    """Ce que la page de la demande en montre."""
    if item is None or grant.answered_at is not None:
        return {}
    return {'level': LABELS.get(strictest(_marks_of(grant, item).values()), ''),
            'source': comes_from(grant, item, viewer)}


def _lift(item, marks, by) -> None:
    """Lève `marks` (`{marque: niveau}`) pour `item`. Une marque relevée entre-temps reste."""
    from django.db import transaction

    from wama.common.models import ElementProtection
    key = _key(item)
    with transaction.atomic():
        row, _born = ElementProtection.objects.select_for_update().get_or_create(
            app=key[0], object_type=key[1], object_id=key[2])
        lifted = dict(row.lifted or {})
        for mark, level in marks.items():
            if mark != key:
                lifted[_id(mark)] = level
            elif RANK[row.level] <= RANK[level]:
                row.level = ''
        row.lifted = lifted
        if row.level or lifted:
            row.save()
        else:
            row.delete()
        transaction.on_commit(_refresh_reading_list, robust=True)
        settle_requests()
    logger.info('[protection] %s : %d marque(s) levée(s) par %s', _id(key), len(marks), getattr(by, 'pk', None))


def answer(user, grant, accept: bool) -> dict:
    """Celui qui tient la protection, ou un administrateur quand plus personne ne la tient, répond."""
    from django.db import transaction

    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import AccessRequestRefused, close_request, target
    from wama.common.services.protection_context import a_person_decides
    from wama.common.services.share_removal import may_arbitrate
    if accept and not a_person_decides():
        raise AccessRequestRefused(DECIDED_IN_WAMA)
    with transaction.atomic():
        grant = ObjectGrant.objects.select_for_update().get(pk=grant.pk)
        if grant.state == ObjectGrant.STATE_OFFERED:
            allowed = grant.beneficiary_id == getattr(user, 'pk', None)
        elif grant.state == ObjectGrant.STATE_REQUESTED:
            allowed = may_arbitrate(user, grant)
        else:
            raise AccessRequestRefused('cette demande a déjà reçu une réponse')
        if not allowed:
            raise AccessRequestRefused('cette demande ne vous est pas adressée')
        item, asker = target(grant), grant.granted_by
        marks = _still_asked(grant, item)
        if marks and accept:
            _lift(item, marks, user)
        if grant.beneficiary_id is None:                      # la trace dit quel administrateur a répondu
            grant.beneficiary = user
            grant.save(update_fields=['beneficiary'])
        close_request(grant, asker, ObjectGrant.STATE_REVOKED if not marks else
                      ObjectGrant.STATE_GRANTED if accept else ObjectGrant.STATE_REFUSED)
        _read_notices(grant)
    if not marks:
        _tell_settled(grant, item)
        raise AccessRequestRefused("cette demande n'a plus d'objet : la protection a changé, ou l'élément a changé "
                                   "de main depuis")
    _tell_answer(user, grant, item, accept)
    return {'state': grant.state}


def was_asked(user, grant) -> bool:
    """`user` a été prévenu de cette demande : il la relit, close, même tranchée par un autre — l'administrateur qui
    l'arbitrait, tant qu'il l'est."""
    from wama.common.models import Notification
    from wama.common.services.access_requests import request_page_url
    kinds = (REQUESTED_KIND, ARBITRATION_KIND) if _is_admin(user) else (REQUESTED_KIND,)
    return Notification.objects.filter(recipient=user, url=request_page_url(grant), kind__in=kinds).exists()


def _read_notices(grant) -> None:
    """Une demande close n'attend plus personne : sa notification se lit chez tous ceux qui pouvaient y répondre."""
    from django.utils import timezone

    from wama.common.models import Notification
    from wama.common.services.access_requests import request_page_url
    Notification.objects.filter(url=request_page_url(grant), kind__in=(REQUESTED_KIND, ARBITRATION_KIND),
                                read_at__isnull=True).update(read_at=timezone.now())


def close_settled() -> int:
    """Ferme les demandes que les faits ont réglées — la protection a été levée autrement, ou ce n'est plus à ce
    compte d'y répondre — et le dit à qui demandait. Appelé quand une protection se règle ou se lève
    (`protection.settle_requests`). Une ligne illisible (une app retirée) n'arrête pas les autres."""
    from django.db import transaction

    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import close_request, target
    waiting, closed = ObjectGrant.objects.filter(level=LEVEL, offered=True, state__in=(
        ObjectGrant.STATE_OFFERED, ObjectGrant.STATE_REQUESTED)), 0
    for pk in list(waiting.values_list('pk', flat=True)):
        try:
            with transaction.atomic():
                grant = waiting.select_for_update().filter(pk=pk).first()       # une réponse a pu passer avant
                item = target(grant) if grant is not None else None
                if item is None or _still_asked(grant, item):
                    continue
                close_request(grant, grant.granted_by, ObjectGrant.STATE_REVOKED)
                _read_notices(grant)
            _tell_settled(grant, item)
            closed += 1
        except Exception:
            logger.warning('[protection] demande %s : fermeture ou annonce en échec', pk, exc_info=True)
    return closed


def _tell_settled(grant, item) -> None:
    """À qui demandait : sa demande est close sans réponse, et ce qu'il en est de l'élément."""
    from wama.common.services.access_requests import _label, request_page_url
    from wama.common.services.sharing import _family_label, _tell_person
    if item is None or grant.granted_by is None:
        return
    rest, again = level_of(item), offer(item, grant.granted_by, _graph([item]))
    if not _may_ask(grant.granted_by, item):              # son niveau ne le regarde plus
        said = "Il n'est plus à vous : sa protection ne se demande plus en votre nom."
    elif not rest:
        said = "Il n'est plus protégé."
    elif again and again['waiting']:
        said = f"Il est toujours protégé (« {LABELS[rest]} ») : votre autre demande attend encore sa réponse."
    elif again:
        said = (f"Il est toujours protégé (« {LABELS[rest]} »), mais ce n'est plus à ce compte d'y répondre : vous pouvez "
                + ("le lever vous-même." if again['direct'] else "le redemander."))
    else:
        said = f"Il reste protégé (« {LABELS[rest]} ») par ailleurs."
    _tell_person(grant.granted_by, ANSWERED_KIND, f"Votre demande sur « {_label(item)} » n'a plus d'objet",
                 f"{_family_label(item)}. {said}", request_page_url(grant), item)


def _tell_answer(user, grant, item, accept) -> None:
    """À qui l'a demandé, et au propriétaire de l'élément si c'est un autre."""
    from django.contrib.auth import get_user_model

    from wama.common.services.access_requests import _label, request_page_url
    from wama.common.services.sharing import _family_label, _tell_person
    rest = level_of(item)
    if not accept:
        title, said = f"La protection de « {_label(item)} » est gardée", 'La demande de la lever a été refusée.'
    elif rest:
        title = f"Une protection de « {_label(item)} » est levée"
        said = f"Il reste protégé (« {LABELS[rest]} ») par ailleurs."
    else:
        title, said = f"La protection de « {_label(item)} » est levée", "Il se partage et se traite de nouveau librement."
    for person in get_user_model().objects.filter(pk__in={grant.granted_by_id, _owner_of(item)} - {None, user.pk}):
        _tell_person(person, ANSWERED_KIND, title, f"{_family_label(item)}. {said}", request_page_url(grant), item)


def for_administrators(user) -> list:
    """Les demandes qu'un ADMINISTRATEUR peut trancher : `[(ligne, élément)]`."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import target
    from wama.common.services.share_removal import may_arbitrate
    if not _is_admin(user):
        return []
    lines = ObjectGrant.objects.filter(level=LEVEL, state=ObjectGrant.STATE_REQUESTED).select_related('granted_by')
    return [(grant, item) for grant in lines if may_arbitrate(user, grant) and (item := target(grant)) is not None]
