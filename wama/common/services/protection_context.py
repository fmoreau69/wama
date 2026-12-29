"""Ce que le travail EN COURS a lu de protégé — et donc jusqu'où ses modèles peuvent aller.

La protection d'un élément (`services/protection.py`) ne dit rien d'un appel de modèle : celui-ci ne connaît
que des messages, un fichier, un compte. Le lien se fait ici : qui traite un élément le NOTE (`note`), et le
plafond d'hébergement du compte (`cloud_models.hosting_ceiling`) descend jusqu'au souverain tant que dure ce
travail. Un seul lieu d'admission reste ainsi à tenir, celui que tous les appels empruntent déjà.

Une PORTÉE (`scope`) borne ce travail : une requête web (`ProtectionScopeMiddleware`), une tâche
(`open_task`, branchée dans `wama/celery.py`), un tour d'assistant. Elle ne peut que monter ; une portée
ouverte dans une autre part du niveau de celle-ci. Une copie de contexte (sous-agents, `to_thread`) partage la
portée : ce qu'un sous-agent lit borne tout le tour. Un fil d'exécution neuf n'en a pas : il ouvre la sienne.

`reader` : l'hébergement le plus lointain de ceux qui LISENT ce travail — le modèle d'un tour, et l'endroit où
sa réponse s'affiche (un canal de discussion). Propre à chaque fil d'exécution : un sous-agent a le sien, jamais
plus permissif que celui du tour qui l'appelle. Connu, ce qu'il ne peut pas lire est écarté au lieu d'être montré.
"""
from __future__ import annotations

import functools
import logging
from contextlib import contextmanager
from contextvars import ContextVar

from .protection import LOCKED, RANK, SENSITIVE, strictest

logger = logging.getLogger(__name__)

#: Où s'arrêtent les modèles qui lisent des données sensibles (décision de Fabien, 2026-12-28).
SENSITIVE_CEILING = 'sovereign'

_scope: ContextVar = ContextVar('wama_protection_scope', default=None)
_reader: ContextVar = ContextVar('wama_protection_reader', default='')
#: L'utilisateur vient d'accorder CETTE lecture (`pending_actions`).
_agreed: ContextVar = ContextVar('wama_protection_agreed', default=False)
_alone: ContextVar = ContextVar('wama_protection_alone', default=False)

#: Les surfaces où WAMA s'affiche lui-même ; toute autre (un canal, un programme par jeton) est au-dehors.
OWN_SURFACES = ('', 'web')
OUTSIDE = 'third_party'


class _Scope:
    __slots__ = ('level', 'seen', 'bearers', 'outer')

    def __init__(self, outer=None):
        self.level = outer.level if outer else ''
        self.seen = set(outer.seen) if outer else set()
        self.bearers = dict(outer.bearers) if outer else {}          # clé d'élément, ou chemin -> niveau
        self.outer = outer


@contextmanager
def scope(*elements, reader: str = ''):
    """Un travail borné, sur `elements` (None admis) — leur protection vaut jusqu'à sa fin."""
    token = _scope.set(_Scope(_scope.get()))
    reading = _reader.set(farthest(_reader.get(), reader))
    try:
        note(*elements)
        yield _scope.get()
    finally:
        _reader.reset(reading)
        _scope.reset(token)


def farthest(*hostings) -> str:
    """Le plus lointain de ces hébergements ('' : cette machine) ; un hébergement inconnu est au-dehors."""
    from wama.common.external_sources import HOSTING_SCALE
    known = [h if h in HOSTING_SCALE else OUTSIDE for h in hostings if h]
    return max(known, key=HOSTING_SCALE.index, default='')


def reader() -> str:
    return _reader.get()


def read_by(*hostings) -> None:
    """Le modèle du tour change (un relais) : le lecteur est désormais le plus lointain de `hostings`. Rétabli à
    la fin du travail qui l'a posé (`keeps_reader`)."""
    _reader.set(farthest(*hostings))


@contextmanager
def reading_as(hosting: str):
    """Le temps du bloc, ce qui est lu l'est aussi chez `hosting`."""
    token = _reader.set(farthest(_reader.get(), hosting))
    try:
        yield
    finally:
        _reader.reset(token)


def keeps_reader(work):
    """Décorateur : le lecteur posé pendant `work` ne lui survit pas."""
    @functools.wraps(work)
    def bounded(*args, **kwargs):
        token = _reader.set(_reader.get())
        try:
            return work(*args, **kwargs)
        finally:
            _reader.reset(token)
    return bounded


def hosting_of(source: str) -> str:
    """L'hébergement d'une source de modèles ; '' pour les modèles de cette machine."""
    from wama.common import external_sources
    if source in ('', 'ollama'):
        return ''
    declared = external_sources.by_key().get(source)
    return getattr(declared, 'hosting', '') or OUTSIDE


def surface_hosting(surface: str) -> str:
    return '' if (surface or '') in OWN_SURFACES else OUTSIDE


def said_on_a_surface(work):
    """Décorateur d'un tour (`surface=` en argument nommé) : sa portée, et l'endroit où sa réponse se lit."""
    @functools.wraps(work)
    def bounded(*args, surface='web', **kwargs):
        with scope(reader=surface_hosting(surface)):
            return work(*args, surface=surface, **kwargs)
    return bounded


@contextmanager
def without_a_person():
    """Un programme appelle un outil et personne n'est là pour accorder (un client MCP extérieur, un jeton d'API)."""
    token = _alone.set(True)
    try:
        yield
    finally:
        _alone.reset(token)


def a_person_decides() -> bool:
    """Lever une protection, partager ou céder ce qui est protégé : la personne le décide dans WAMA."""
    return not _alone.get()


@contextmanager
def agreed():
    token = _agreed.set(a_person_decides())
    try:
        yield
    finally:
        _agreed.reset(token)


def may_read(level: str) -> bool:
    """Le lecteur du travail en cours peut-il lire un élément de ce niveau ? Le verrou cède à l'accord donné."""
    return readable_by(level, reader()) or (level == LOCKED and _agreed.get())


def may_leave(level: str) -> bool:
    """Ce qui porte ce niveau peut-il sortir de WAMA ? Jamais des données sensibles ; un verrou, sur accord."""
    return not level or (level == LOCKED and _agreed.get())


def bearers() -> dict:
    held = _scope.get()
    return dict(held.bearers) if held else {}


def absorb(inner) -> None:
    """La portée `inner`, fermée, rend à celle-ci ce qu'elle a lu."""
    held = _scope.get()
    if held is None or inner is None:
        return
    held.seen |= inner.seen
    held.bearers.update(inner.bearers)
    if RANK[inner.level] > RANK[held.level]:
        held.level = inner.level


def scoped(work):
    """Décorateur : `work` s'exécute dans sa propre portée."""
    @functools.wraps(work)
    def bounded(*args, **kwargs):
        with scope():
            return work(*args, **kwargs)
    return bounded


def open_task(eager: bool = False) -> None:
    """Début d'une tâche Celery. Un worker réutilise son fil : la portée d'avant ne déteint jamais."""
    _scope.set(_Scope(_scope.get() if eager else None))


def close_task() -> None:
    held = _scope.get()
    _scope.set(held.outer if held else None)


def note(*elements, level: str = '', path: str = '') -> str:
    """Le travail en cours lit `elements` : leur protection vaut désormais pour lui. Rend le niveau tenu.
    `path` : le fichier dont `level` est le niveau. Une lecture de la base qui échoue LÈVE : dans le doute, rien
    ne part."""
    from django.db.models import Model

    from .protection import _key, protected_elements
    held = _scope.get()
    fresh = [e for e in elements if isinstance(e, Model) and e.pk is not None
             and (held is None or _key(e) not in held.seen)]
    levels = {_key(item): held_level for item, held_level in protected_elements(fresh)} if fresh else {}
    found = strictest([level, *levels.values()])
    if held is None:
        if found:
            logger.warning('[protection] %s lu hors de toute portée : rien ne borne ses modèles', found)
        return found
    held.seen.update(_key(e) for e in fresh)
    held.bearers.update(levels)
    if level and path:
        held.bearers[path] = level
    if RANK.get(found, 0) > RANK[held.level]:
        held.level = found
    return held.level


def current() -> str:
    held = _scope.get()
    return held.level if held else ''


def capped(ceiling: str) -> str:
    """Le plafond d'hébergement `ceiling` d'un compte, ramené au souverain si le travail en cours porte des
    données sensibles — jamais relevé : le plus strict du compte et de l'élément gagne."""
    from wama.common.external_sources import HOSTING_SCALE
    if current() != SENSITIVE or ceiling not in HOSTING_SCALE:
        return ceiling
    return min(ceiling, SENSITIVE_CEILING, key=HOSTING_SCALE.index)


def refusal(source: str) -> str:
    """Pourquoi la source distante `source` ne peut pas lire ce qui est en cours, ou ''."""
    if current() != SENSITIVE or not source:
        return ''
    from wama.common import external_sources
    try:
        declared = external_sources.get(source)
    except Exception:
        return f"Ces données sont sensibles, et rien ne dit où « {source} » les enverrait : l'appel est refusé."
    if external_sources.hosting_within(declared.hosting, SENSITIVE_CEILING):
        return ''
    return (f"Ces données sont marquées « Données sensibles » : aucun modèle au-delà d'un hébergement souverain "
            f"ne les lit, et {declared.label} n'en est pas un. Choisissez un modèle local ou souverain, ou "
            "levez la protection de l'élément (menu « Protection »).")


def is_claude(model_key: str) -> bool:
    """Un modèle d'Anthropic, par sa source ou servi par un autre (`openrouter:anthropic/claude-…`)."""
    return 'claude' in str(model_key or '').lower() or str(model_key or '').startswith('anthropic')


def drawable(keys) -> set:
    """Les modèles distants que le tirage AUTOMATIQUE garde : jamais Claude sur un élément protégé — le
    choisir reste possible, c'est alors une demande explicite."""
    return {key for key in keys if not is_claude(key)} if current() else set(keys)


def readable_by(level: str, hosting: str) -> bool:
    """Un modèle hébergé chez `hosting` ('' : cette machine) peut-il lire, SANS demande explicite, un élément
    de niveau `level` ? Protégé, il ne se lit que jusqu'au souverain."""
    from wama.common.external_sources import hosting_within
    return not level or not hosting or hosting_within(hosting, SENSITIVE_CEILING)


def admit(items) -> list:
    """Ceux de `items` que le lecteur du travail en cours peut lire — les autres sont écartés —, notés."""
    from .protection import _key, protected_elements
    items = list(items or ())
    levels = {_key(item): level for item, level in protected_elements(items)}
    if not levels:
        return items
    kept = [item for item in items if may_read(levels.get(_key(item), ''))]
    note(*kept)
    return kept


__all__ = ['LOCKED', 'SENSITIVE', 'a_person_decides', 'without_a_person', 'absorb', 'admit', 'agreed', 'bearers', 'capped', 'close_task', 'current',
           'drawable', 'hosting_of', 'is_claude', 'keeps_reader', 'may_leave', 'may_read', 'note', 'open_task',
           'read_by', 'readable_by', 'reader', 'refusal', 'said_on_a_surface', 'scope', 'scoped']
