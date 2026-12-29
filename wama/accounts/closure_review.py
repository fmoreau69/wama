"""LA REVUE de ce que laisse un compte supprimé (2026-12-29) — le choix « Faire examiner » de `closure`.

Demande de Fabien : *« une revue des fichiers par un admin ou un responsable pour décider si on porte au commun ou
supprime définitivement »*. Aucune page ni règle d'accès de plus : ce que le compte n'avait partagé avec personne
passe à la personne qui examine (`card_transfer`, le transfert de toujours), rangé dans UN classeur à elle, et elle
décide avec les gestes ordinaires :
  • porter au commun — « Partager… » d'un élément, d'un classeur d'origine ou du classeur entier, à une unité, un
    projet ou tous ; ou demander sa promotion au système ;
  • supprimer définitivement ;
  • garder pour soi — le retirer du classeur.
Ce qui reste dans le classeur, à elle et privé, attend encore (`waiting`) : la supervision le montre à un
administrateur, l'assistant à tous, et une relance part une fois (`remind`) — un responsable d'unité n'ouvre pas la
supervision. Aucun état de plus que ce classeur ; rien ne se décide tout seul.
Ce qui ne se classe pas (un média, un modèle) arrive dans ses propres listes, et la notification le dit."""
from __future__ import annotations

import logging
from collections import Counter
from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

APP, KEY = 'accounts', 'reviews'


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


def binder_for(account, reviewer, plan: dict):
    """Le classeur de CETTE revue, créé au premier élément qui arrive ; son numéro se garde dans le plan. Partagé
    entre deux passages, il donnerait à voir ce qui arrive ensuite, que personne n'a examiné : la suite va dans un neuf."""
    from django.contrib.auth import get_user_model

    from wama.common.models import Binder
    from wama.common.services import binder_sharing, binders
    from wama.common.utils.user_settings import get_user_app_setting, save_user_app_settings
    row = Binder.objects.filter(pk=plan.get('binder'), user=reviewer).first()
    if row is None or binder_sharing.sharing_binders(row):
        # Deux comptes supprimés en même temps écrivent la même liste : l'un attend l'autre.
        get_user_model().objects.select_for_update(no_key=True).get(pk=reviewer.pk)
        name = f"Compte de {account.get_username()}, à examiner"[:Binder._meta.get_field('name').max_length]
        row = binders.create(reviewer, name)
        plan['binder'] = row.pk
        known = get_user_app_setting(reviewer, APP, KEY) or []
        kept = set(Binder.objects.filter(user=reviewer, pk__in=[line['binder'] for line in known]).values_list('pk', flat=True))
        known = [line for line in known if line['binder'] in kept]           # une revue finie, classeur retiré, s'oublie
        save_user_app_settings(reviewer, APP, {KEY: known + [
            {'binder': row.pk, 'account': account.get_username(), 'since': timezone.now().isoformat()}]})
    return row


def coordinate(target, model, is_lot: bool):
    """`(famille, nature, clé)` d'un élément qui se classe, sinon None (un média a déjà ses dossiers)."""
    from wama.common.registries import family_of
    from wama.common.services import binders
    from wama.common.utils.preview_registry import PreviewRegistry
    registry = family_of(target)
    key = registry.key if registry is not None else PreviewRegistry.key_of(model)
    if not key or binders.filing_family(key) is None:
        return None
    return key, binders.BATCH if is_lot else binders.ELEMENT, str(target.pk)


def receive(account, reviewer, plan: dict, target, model, is_lot: bool) -> bool:
    """`target` vient de passer à `reviewer` : il entre dans le classeur de la revue. Un classeur d'origine y entre
    comme sous-classeur, avec ce qu'il range — sauf s'il est déjà rangé dans un autre de ceux du compte. Faux si
    `target` ne se classe pas : il est dans les listes de sa famille."""
    from wama.common.models import Binder, BinderEntry
    from wama.common.services import binder_sharing, binders
    is_binder = isinstance(target, Binder)
    found = None if is_binder else coordinate(target, model, is_lot)
    if not is_binder and found is None:
        return False
    box = binder_for(account, reviewer, plan)
    if is_binder:
        if not BinderEntry.objects.filter(family=binders.BINDERS, element_id=str(target.pk)).exists():
            binders.put_in(box.pk, [target.pk])
    else:
        # Arrivé en retard dans un classeur d'origine que l'examinateur a déjà partagé, il y serait donné à voir sans
        # avoir été examiné : il n'est que dans celui de la revue.
        for entry in BinderEntry.objects.filter(family=found[0], nature=found[1], element_id=found[2], binder__user=reviewer):
            if binder_sharing.sharing_binders(entry.binder):
                entry.delete()
        binders.file(reviewer, box.pk, [found])
    return True


def _undecided(reviewer, box) -> int:
    """Ce qui attend encore dans le classeur : à elle, privé, et sans promotion demandée."""
    from wama.common.models import ScopedVisibility, owner_id_of
    from wama.common.services import binders
    from wama.common.services.access_requests import pending_promotion
    coords = box.entries.exclude(family=binders.BINDERS).values_list('family', 'nature', 'element_id')
    return sum(1 for row in binders.resolve(reviewer, coords).values()
               if not isinstance(row, str) and owner_id_of(row) == reviewer.pk
               and getattr(row, 'visibility', '') == ScopedVisibility.VIS_PRIVATE and pending_promotion(row) is None)


def waiting(user) -> list:
    """Les revues que `user` n'a pas finies : `[{'binder', 'account', 'count'}]`."""
    from wama.common.models import Binder
    from wama.common.utils.user_settings import get_user_app_setting
    known = get_user_app_setting(user, APP, KEY) or []
    boxes = Binder.objects.filter(user=user).in_bulk([line['binder'] for line in known]) if known else {}
    found = [{**line, 'count': _undecided(user, boxes[line['binder']])} for line in known if line['binder'] in boxes]
    return [line for line in found if line['count']]


def binder_url(pk) -> str:
    from django.urls import reverse
    return reverse('common:binder', args=[pk])


def tell(account, reviewer, plan: dict, outside: Counter) -> None:
    """Une notification pour tout ce qui vient d'arriver : ce qui attend au classeur, compté comme partout (`_undecided`), et
    `outside`, ce qui n'y est pas, `{famille: combien}`."""
    from wama.common.models import Binder
    from wama.common.utils.notifications import notify_in_app
    box = Binder.objects.filter(pk=plan.get('binder'), user=reviewer).first()
    count = (_undecided(reviewer, box) if box is not None else 0) + sum(outside.values())
    body = ("Pour chacun : partagez-le à une unité, à un projet ou à tous, demandez sa promotion, ou supprimez-le. "
            "Retirez du classeur ce que vous gardez pour vous.")
    if outside:
        body += " Hors du classeur, dans vos propres listes : " + ', '.join(f"{label} ({n})" for label, n in sorted(outside.items())) + '.'
    notify_in_app([reviewer], 'account_review', f"Compte de {account.get_username()} : {count} élément(s) à examiner", body=body,
                  url=binder_url(box.pk) if box is not None else '')


def remind(now=None) -> int:
    """Chaque nuit : une revue pas finie est rappelée UNE fois, au délai de relance des partages (« Seuils et limites »).
    La revue le retient : une notification se supprime. Une personne en échec n'arrête pas les autres."""
    from wama.accounts import limits
    from wama.common.utils.user_settings import setting_holders
    now, told = now or timezone.now(), 0
    delay = timedelta(days=limits.general_rule(limits.SHARE_REMINDER_DAYS))
    for person in setting_holders(APP, KEY):
        try:
            told += _remind_one(person, now - delay) if person.is_active else 0
        except Exception:
            logger.exception('[comptes] revue de %s : relance non faite', person.get_username())
    return told


def _remind_one(person, before) -> int:
    from django.contrib.auth import get_user_model
    from django.db import transaction

    from wama.common.utils.notifications import notify_in_app
    from wama.common.utils.user_settings import get_user_app_setting, save_user_app_settings
    due = [line for line in waiting(person) if not line.get('recalled') and parse_datetime(line['since']) <= before]
    if not due:
        return 0
    with transaction.atomic():
        get_user_model().objects.select_for_update(no_key=True).get(pk=person.pk)
        boxes = {line['binder'] for line in due}
        save_user_app_settings(person, APP, {KEY: [
            {**line, 'recalled': True} if line['binder'] in boxes else line for line in get_user_app_setting(person, APP, KEY)]})
        for line in due:
            notify_in_app([person], 'account_review', f"Rappel : compte de {line['account']}, {line['count']} élément(s) à examiner",
                          body="Ils sont dans le classeur de son compte, à vous et privés : partagez, supprimez, ou retirez du "
                               "classeur ce que vous gardez.", url=binder_url(line['binder']))
    return len(due)
