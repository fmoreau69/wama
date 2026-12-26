"""
« TOUT LANCER » d'un classeur (`WAMA_COLLABORATION §4.9`, étape 4 ; décidé le 2026-12-24) — un RACCOURCI : le
classeur range et ne traite rien, il n'a ni réglages ni étapes. Chaque file lance SES cards par son propre
« Tout lancer » (`item_views.start_queue`), borné à ce que le classeur contient, sous-classeurs compris : une
card classée part seule, un lot classé part avec ses cards — jamais une card que personne n'y a rangée.

Un lot classé, ce sont ses cards directes, pas les lots nés d'elles, rangés sous lui. Elles partent une par une,
comme par « Tout lancer » de leur file : pas dans l'ordre ni les répétitions que le ▶ du LOT sait appliquer.

Ne partent pas, et c'est DIT (`left`, avant comme après) : les cards reçues (elles sont dans la file d'un autre),
celles d'une app fermée au compte (la route est commune : le portier des apps ne la voit pas), et, comme pour
toute file, les cards en cours, désactivées, ou auxquelles il manque un réglage pour partir.

Refaire une card déjà réussie remplace son résultat : `notice` dit combien, et la ROUTE le fait valider (409
`confirm`, comme « Classer dans… » vers un classeur partagé) ; l'assistant attend l'accord (`redoes_results`).
"""
from __future__ import annotations

import logging

from wama.common.models import JOB_SUCCESS, BinderEntry

from . import binders

logger = logging.getLogger(__name__)


class _Queue:
    """Les cards d'UNE famille que le classeur contient et que le compte peut lancer ; ce qui reste à part se compte
    dans le périmètre `scope`."""

    def __init__(self, family, declared, user, cards: dict, scope: str = 'all'):
        from wama.common.services.card_activity import inactive_ids
        from wama.common.utils.item_views import IN_FLIGHT
        self.family, self.declared, self.user, self.ids = family, declared, user, list(cards)
        self.left: list = []
        queued = set(self._listed('all'))
        rest = {pk: card for pk, card in cards.items() if pk in queued}
        running = sum(card.status in IN_FLIGHT for pk, card in cards.items() if pk not in queued)
        self._leave(running, 'en cours', 'en cours')
        self._leave(len(cards) - len(queued) - running, "absente de votre file", 'absentes de votre file')
        if scope != 'all':
            asked = self._listed(scope)
            rest = {pk: card for pk, card in rest.items() if pk in asked}
        off = inactive_ids(rest.values())
        self._leave(len(off), 'désactivée', 'désactivées')
        rest = {pk: card for pk, card in rest.items() if str(pk) not in off}
        ready = {pk for pk, card in rest.items() if declared.startable is None or declared.startable(card)}
        why = declared.unstartable_message.rstrip('.') or 'à régler avant de lancer'
        self._leave(len(rest) - len(ready), why, why)
        self.ready = ready

    def _leave(self, count: int, one: str, more: str) -> None:
        if count:
            self.left.append({'label': self.family.label, 'count': count, 'why': more if count > 1 else one})

    def _listed(self, scope: str) -> dict:
        """`{clé: état}` — la sélection de `start_queue` pour ce périmètre, avant ce qui ne peut pas partir."""
        return dict(self.declared.to_start(self.user, scope, self.ids).values_list('pk', 'status'))

    def would_start(self, scope: str) -> dict:
        return {pk: status for pk, status in self._listed(scope).items() if pk in self.ready}


def _queues(user, pk, scope: str = 'all') -> tuple[list, list]:
    """`([_Queue], ce qui ne part pas : [{label, count, why}])` du classeur `pk`."""
    from wama.accounts.permissions import accessible_apps
    from wama.common.utils.batch_common import batch_elements, visible_members
    from wama.common.utils.item_views import declaration_for
    held = binders.with_descendants(user, binders.binder_of(user, pk).pk)
    coords = (BinderEntry.objects.filter(binder__in=held).exclude(family=binders.BINDERS)
              .values_list('family', 'nature', 'element_id'))
    cards: dict = {}
    for (key, nature, _pk), obj in binders.resolve(user, coords).items():
        if binders.filing_registry(key) is not None:
            continue                                  # un élément de registre : rien à lancer
        family = binders.filing_family(key)
        found = (visible_members(user, obj, batch_elements(obj, family.model)) if nature == binders.BATCH
                 else [obj])
        cards.setdefault(key, (family, {}))[1].update({card.pk: card for card in found})
    opened = set(accessible_apps(user, {family.model._meta.app_label for family, _found in cards.values()}))
    queues, left = [], []
    for family, found in sorted(cards.values(), key=lambda row: row[0].label.lower()):
        mine = {k: card for k, card in found.items() if card.user_id == user.pk}
        if received := len(found) - len(mine):
            left.append({'label': family.label, 'count': received, 'why': 'reçues' if received > 1 else 'reçue'})
        if not mine:
            continue
        declared = declaration_for(family.model)
        if declared is None or family.model._meta.app_label not in opened:
            left.append({'label': family.label, 'count': len(mine), 'why': 'sans lancement' if declared is None
                         else 'app fermée à votre compte'})
            continue
        queues.append(_Queue(family, declared, user, mine, scope))
        left += queues[-1].left
    return queues, left


def _checked(scope) -> str:
    from wama.common.utils.item_views import START_SCOPES
    scope = str(scope or '').strip()
    if scope and scope not in START_SCOPES:
        raise binders.BinderRefused(f"Périmètre inconnu : {scope} ({', '.join(START_SCOPES)}).")
    return scope


def _redone(queues, scope) -> tuple[int, int]:
    """`(cards lancées, dont déjà réussies)` par ce périmètre."""
    found = [status for queue in queues for status in queue.would_start(scope).values()]
    return len(found), found.count(JOB_SUCCESS)


def plan(user, pk) -> dict:
    """Ce que « Tout lancer » ferait : `{scopes: [{key, label, count}], left}` — la clé vide est le clic principal
    (la règle de chaque app), les autres les périmètres du menu ▾ d'une file."""
    from wama.common.utils.item_views import queue_scopes
    queues, left = _queues(user, pk)
    scopes = [('', 'Tout lancer')] + [(s['key'], s['label']) for s in queue_scopes('start')]
    return {'scopes': [{'key': key, 'label': label, 'count': _redone(queues, key)[0]} for key, label in scopes],
            'left': left}


def notice(user, pk, scope: str = '') -> str:
    """Ce qu'il faut faire valider avant ce lancement, '' s'il ne refait aucune card réussie."""
    count, redone = _redone(_queues(user, pk)[0], _checked(scope))
    if not redone:
        return ''
    name = binders.binder_of(user, pk).name
    return (f"Lancer {count} card{'s' if count > 1 else ''} de « {name} » ? "
            + (f'{redone} cards déjà réussies seront refaites, et leurs résultats remplacés.' if redone > 1 else
               '1 card déjà réussie sera refaite, et son résultat remplacé.'))


def redoes_results(user, pk, scope: str = '') -> bool:
    """Ce lancement refait-il des cards déjà réussies ? L'assistant attend alors l'accord."""
    try:
        return bool(notice(user, pk, scope))
    except binders.BinderRefused:
        return False                                  # le geste lui-même dira le refus


def launch(user, pk, scope: str = '') -> dict:
    """Lancer : `{count, families: [{family, label, count}], errors, left}`. Une app qui échoue n'arrête pas les
    autres : ce qui est parti est parti, et l'échec est dit."""
    from wama.common.utils.item_views import start_queue
    scope = _checked(scope)
    queues, left = _queues(user, pk, scope)
    families, errors = [], []
    for queue in queues:
        family = queue.family
        try:
            started, failed, _skipped = start_queue(queue.declared, user, scope=scope, shown=queue.ids)
        except Exception as exc:
            logger.exception('[classeurs] lancement de %s impossible', family.key)
            errors.append({'label': family.label, 'error': str(exc)})
            continue
        errors += [{'label': family.label, **error} for error in failed]
        if started:
            families.append({'family': family.key, 'label': family.label, 'count': len(started)})
    return {'count': sum(row['count'] for row in families), 'families': families, 'errors': errors, 'left': left}
