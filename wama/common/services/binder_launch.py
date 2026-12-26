"""
« TOUT LANCER » d'un classeur (`WAMA_COLLABORATION §4.9`, étape 4 ; décidé le 2026-12-24) — un RACCOURCI : le
classeur range et ne traite rien, il n'a ni réglages ni étapes. Chaque file lance SES cards par son propre
« Tout lancer » (`item_views.start_queue`), borné à ce que le classeur contient, sous-classeurs compris : une
card classée part seule, un lot classé part avec ses cards — jamais une card que personne n'y a rangée.

Ne partent pas, et c'est DIT (`left`) : les cards reçues (elles sont dans la file d'un autre), celles d'une app
fermée au compte (la route est commune : le portier des apps ne la voit pas), et, comme pour toute file, les
cards en vol, désactivées ou pas lançables en l'état.
"""
from __future__ import annotations

import logging

from wama.common.models import JOB_SUCCESS, BinderEntry

from . import binders

logger = logging.getLogger(__name__)


def _queues(user, pk) -> tuple[list, list]:
    """`([(famille, déclaration du ▶, clés des cards)], ce qui ne part pas : [{label, count, why}])`."""
    from wama.accounts.permissions import accessible_apps
    from wama.common.utils.batch_common import batch_elements
    from wama.common.utils.item_views import declaration_for
    held = binders.with_descendants(user, binders.binder_of(user, pk).pk)
    coords = (BinderEntry.objects.filter(binder__in=held).exclude(family=binders.BINDERS)
              .values_list('family', 'nature', 'element_id'))
    cards: dict = {}
    for (key, nature, _pk), obj in binders.resolve(user, coords).items():
        if binders.filing_registry(key) is not None:
            continue                                  # un élément de registre : rien à lancer
        family = binders.filing_family(key)
        found = batch_elements(obj, family.model) if nature == binders.BATCH else [obj]
        cards.setdefault(key, (family, {}))[1].update({card.pk: card for card in found})
    opened = set(accessible_apps(user, {family.model._meta.app_label for family, _found in cards.values()}))
    ready, left = [], []
    for family, found in cards.values():
        mine = [k for k, card in found.items() if card.user_id == user.pk]
        if len(mine) < len(found):
            left.append({'label': family.label, 'count': len(found) - len(mine), 'why': 'reçues'})
        declared = declaration_for(family.model) if mine else None
        if declared is not None and family.model._meta.app_label in opened:
            ready.append((family, declared, mine))
        elif mine:
            left.append({'label': family.label, 'count': len(mine), 'why': 'app fermée à votre compte'
                         if family.model._meta.app_label not in opened else 'pas de lancement'})
    return sorted(ready, key=lambda row: row[0].label.lower()), left


def _checked(scope) -> str:
    from wama.common.utils.item_views import START_SCOPES
    scope = str(scope or '').strip()
    if scope and scope not in START_SCOPES:
        raise binders.BinderRefused(f"Périmètre inconnu : {scope} ({', '.join(START_SCOPES)}).")
    return scope


def _would_start(ready, user, scope) -> list:
    """Les cards que lancerait ce périmètre — la sélection de `start_queue`, sans rien lancer."""
    from wama.common.services.card_activity import active_only
    return [card for _family, declared, ids in ready
            for card in active_only(list(declared.to_start(user, scope, ids)))
            if declared.startable is None or declared.startable(card)]


def plan(user, pk) -> dict:
    """Ce que « Tout lancer » ferait : `{scopes: [{key, label, count, redone}], left}` — la clé vide est le
    clic principal (la règle de chaque app), les autres les périmètres du menu ▾ d'une file ; `redone` : combien
    de cards déjà réussies seraient refaites, leur résultat remplacé."""
    from wama.common.utils.item_views import queue_scopes
    ready, left = _queues(user, pk)
    scopes = []
    for key, label in [('', 'Tout lancer')] + [(s['key'], s['label']) for s in queue_scopes('start')]:
        cards = _would_start(ready, user, key)
        scopes.append({'key': key, 'label': label, 'count': len(cards),
                       'redone': sum(card.status == JOB_SUCCESS for card in cards)})
    return {'scopes': scopes, 'left': left}


def redoes_results(user, pk, scope: str = '') -> bool:
    """Ce lancement refait-il des cards déjà réussies ? L'assistant attend alors l'accord."""
    try:
        ready, _left = _queues(user, pk)
        return any(card.status == JOB_SUCCESS for card in _would_start(ready, user, _checked(scope)))
    except binders.BinderRefused:
        return False                                  # le geste lui-même dira le refus


def launch(user, pk, scope: str = '') -> dict:
    """Lancer : `{count, families: [{family, label, count, skipped}], errors, left}`. Une app qui échoue
    n'arrête pas les autres : ce qui est parti est parti, et l'échec est dit."""
    from wama.common.utils.item_views import start_queue
    scope = _checked(scope)
    ready, left = _queues(user, pk)
    families, errors = [], []
    for family, declared, ids in ready:
        try:
            started, failed, skipped = start_queue(declared, user, scope=scope, shown=ids)
        except Exception as exc:
            logger.exception('[classeurs] lancement de %s impossible', family.key)
            errors.append({'label': family.label, 'error': str(exc)})
            continue
        errors += [{'label': family.label, **error} for error in failed]
        if started or skipped:
            families.append({'family': family.key, 'label': family.label, 'count': len(started),
                             'skipped': len(skipped)})
    return {'count': sum(row['count'] for row in families), 'families': families, 'errors': errors, 'left': left}
