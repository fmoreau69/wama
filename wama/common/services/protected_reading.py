"""Ce qu'un MODÈLE lit d'un élément protégé, par les outils de l'assistant (`ROADMAP §16.4bis`).

Un seul lieu : `guarded` enveloppe l'exécution de tout outil (`tool_api.execute_tool`), donc l'assistant, l'API
et le serveur MCP. Aucun outil n'est nommé ici et aucun ne déclare rien : les lignes que l'outil a chargées
(`utils/read_trace`) disent ce qu'il a lu, ses arguments ce qu'on lui a demandé, son résultat ce qu'il en montre.

  • le modèle peut lire (cette machine, ou un hébergement souverain) : le résultat part, et la suite du travail
    est bornée par ce qu'il a lu (`protection_context`) ;
  • il ne le peut pas, et l'élément est VERROUILLÉ : demandé par son nom, l'accord de l'utilisateur se recueille
    (`pending_actions`) — sans personne pour répondre, c'est un refus ;
  • il porte des données SENSIBLES : refusé ; dans une liste, sa ligne est remplacée par un avis.

Ce qui échappe : une valeur calculée (un compte, une durée) ne cite personne ; un outil qui lirait par `.values()`
un élément qu'on ne lui a pas nommé n'est pas relevé."""
from __future__ import annotations

import logging
import re

from . import protection_context as context
from .protection import LABELS, LOCKED, RANK, SENSITIVE, _key, any_marked, level_of_path, protected_elements

logger = logging.getLogger(__name__)

#: Une valeur plus courte ne désigne personne (« ok », « fr »).
MIN_NAME, MIN_TEXT = 4, 12
#: Ce qu'on compare d'un texte long : un résultat le tronque souvent.
COMPARED = 60
#: Ce qu'une ligne masquée garde : de quoi demander l'élément.
KEPT_KEYS = ('app', 'surface', 'id', 'pk', 'item_id', 'batch_id', 'status')
ID_KEYS = ('id', 'pk', 'item_id')
#: Un argument qui DÉSIGNE un élément — `limit=20` ne demande pas l'élément n° 20.
ID_ARGUMENT = re.compile(r'^(id|ids|pk|key)$|_(id|ids|pk)$')

HIDDEN = "élément protégé (« {label} ») : son contenu n'est pas montré à ce modèle"
SENSITIVE_REFUSAL = ("{name} porte des données marquées « Données sensibles » : aucun modèle au-delà d'un "
                     "hébergement souverain ne les lit, et rien ne les envoie hors de WAMA. Rien n'a été lu. "
                     "L'utilisateur peut choisir un modèle local ou souverain et le redemander dans WAMA, ou lever la "
                     "protection de l'élément (menu « Protection »).")


def _plain(text) -> str:
    return ' '.join(str(text or '').split())


def _leaves(value, limit=400) -> list:
    """Les textes d'une valeur imbriquée."""
    found, waiting = [], [value]
    while waiting and len(found) < limit:
        here = waiting.pop()
        if isinstance(here, str):
            found.append(here)
        elif isinstance(here, dict):
            waiting.extend(here.values())
        elif isinstance(here, (list, tuple)):
            waiting.extend(here)
    return found


class _Item:
    """Ce qui trahit un élément dans un résultat : son identité, son nom, ses fichiers, ses textes."""

    def __init__(self, obj, level):
        from django.db import models

        from wama.common.services.access_requests import _label
        from wama.common.services.protection import _surfaces_of
        self.obj, self.level, self.pk = obj, level, str(obj.pk)
        surfaces = _surfaces_of(type(obj))
        self.families = {surface for surface, _nature in surfaces} | {obj._meta.app_label}
        self.is_lot = bool(surfaces) and all(nature == 'lot' for _surface, nature in surfaces)
        texts, names = [], [_label(obj), str(getattr(obj, 'key', '') or '')]
        for field in obj._meta.concrete_fields:
            if field.attname in obj.get_deferred_fields() or field.choices:
                continue
            value = getattr(obj, field.attname)
            if isinstance(field, models.FileField):
                names += [value.name, (value.name or '').rsplit('/', 1)[-1]]
            elif isinstance(field, models.TextField):
                texts.append(value)
            elif isinstance(field, models.JSONField):
                texts += _leaves(value)
        self.names = {n for n in map(_plain, names) if len(n) >= MIN_NAME}
        self.texts = {t for t in map(_plain, texts) if len(t) >= MIN_TEXT}

    def cited_by(self, text) -> bool:
        text = _plain(text)
        if any(name in text for name in self.names):
            return True
        head = text.rstrip('.… ')[:COMPARED]
        return any(t[:COMPARED] in text or (len(head) >= MIN_TEXT and head in t) for t in self.texts)

    def is_row(self, row) -> bool:
        family = row.get('surface') or row.get('app')
        return (any(str(row.get(key)) == self.pk for key in ID_KEYS if row.get(key) is not None)
                and (not family or str(family) in self.families))


def _cited(value, items) -> list:
    """Les éléments de `items` qu'un résultat montre."""
    if isinstance(value, dict):
        return [i for i in items if i.is_row(value) or any(_cited(v, [i]) for v in value.values())]
    if isinstance(value, (list, tuple)):
        return [i for i in items if any(_cited(v, [i]) for v in value)]
    return [i for i in items if i.cited_by(value)] if isinstance(value, str) else []


def _masked(value, items):
    """`value` sans ce qui cite un de `items` : le plus petit dictionnaire qui le cite tient lieu d'avis."""
    if isinstance(value, dict):
        own = [i for i in items if i.is_row(value)
               or any(isinstance(v, str) and i.cited_by(v) for v in value.values())]
        if own:
            return {**{k: value[k] for k in KEPT_KEYS if k in value}, 'protected': HIDDEN.format(
                label=LABELS[max((i.level for i in own), key=RANK.get)])}
        return {k: _masked(v, items) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_masked(v, items) for v in value]
    held = [i for i in items if i.cited_by(value)] if isinstance(value, str) else []
    return HIDDEN.format(label=LABELS[held[0].level]) if held else value


def _values(args) -> list:
    """`[(argument, valeur)]`, listes comprises."""
    return [(name, _plain(v)) for name, value in (args or {}).items()
            for v in (value if isinstance(value, (list, tuple)) else [value]) if not isinstance(v, (dict, bool))]


def _named(args) -> set:
    return {value for _name, value in _values(args)}


def _asks_for(args, item) -> bool:
    """L'appel demande-t-il CET élément, par son nom ou par sa clé (celle d'un lot, pour un lot) ?"""
    for name, value in _values(args):
        if value in item.names:
            return True
        if value == item.pk and ID_ARGUMENT.search(name) and item.is_lot == bool(re.search('batch|lot', name)):
            return True
    return False


def _paths(args) -> list:
    return [v for v in _named(args) if '/' in v and len(v) < 500 and '://' not in v]


def _ask(gesture: str) -> dict:
    """Demande l'accord par la porte de l'assistant (`pending_actions.gate`) ; ailleurs, c'est un refus."""
    return {'error': f"{gesture} : cet élément est protégé (« {LABELS[LOCKED]} »). Il ne se lit que sur la demande "
                     "explicite de l'utilisateur, recueillie dans WAMA. Rien n'a été lu.",
            'awaiting_confirmation': True, 'gesture': gesture, 'reads_protected': True}


def _refused(level: str, name: str, gesture: str) -> dict:
    return {'error': SENSITIVE_REFUSAL.format(name=name)} if level == SENSITIVE else _ask(gesture)


def _done(result, level, hidden=None) -> dict:
    """Un geste FAIT dont le résultat ne se montre pas."""
    kept = {k: result[k] for k in ('awaiting_confirmation', 'gesture', 'success', *KEPT_KEYS)
            if k in result} if isinstance(result, dict) else {}
    if isinstance(result, dict) and result.get('error'):
        silent = hidden is None or _cited(result['error'], hidden)
        kept['error'] = ("Le geste a été refusé ; sa raison cite un élément protégé et n'est pas montrée ici."
                         if silent else result['error'])
    return {**kept, 'protected': HIDDEN.format(label=LABELS[level])}


def kept_inside(tool: str) -> dict | None:
    """La réponse à un appel qui enverrait hors de WAMA ce qu'un travail protégé écrit, ou None : il peut partir.
    Verrouillé, l'accord de l'utilisateur se recueille ; sensible, c'est un refus."""
    held = context.current()
    if context.may_leave(held):
        return None
    return _refused(held, "Cette discussion", f"Envoyer hors de WAMA (« {tool} »), depuis une discussion protégée")


def guarded(tool: str, args: dict, run, *, changes: bool, outside: bool = False, withhold=lambda: None):
    """Exécute `run()` et rend ce que le modèle qui l'a demandé peut en lire. `changes` : l'outil écrit — son
    geste est fait, seul ce qu'il en montre se retient. `outside` : il envoie hors de WAMA (`goes_outside`).
    `withhold` : retire ce que l'outil a déjà joint à la réponse par ailleurs (une image regardée)."""
    if outside and (answer := kept_inside(tool)) is not None:
        return answer
    if not any_marked():
        return run()
    from wama.common.utils.read_trace import rows_loaded
    levels = {path: level_of_path(path) for path in _paths(args)}
    level = max(levels.values(), key=RANK.get, default='')
    if level and not changes and not context.may_read(level):
        return _refused(level, "Ce fichier", f"Faire lire à ce modèle « {next(p for p in levels if levels[p] == level)} »")
    before, failure = context.current(), None
    with context.scope() as inner, rows_loaded() as rows:
        try:
            result = run()
        except Exception as exc:                     # son texte peut citer ce que l'outil lisait
            failure, result = exc, {'error': str(exc)}
    rows = {_key(row): row for row in rows if row.pk is not None}
    items = [_Item(obj, lv) for obj, lv in protected_elements(rows.values())]
    if not context.may_read(inner.level) and RANK[inner.level] > RANK[before]:
        withhold()
        return _done(result, inner.level) if changes else _refused(inner.level, "Ce que cet outil a lu", f"Faire lire « {tool} » à ce modèle")
    asked = [i for i in items if _asks_for(args, i)]
    hidden = [i for i in items if not context.may_read(i.level)]
    if hidden:
        withhold()
    if failure is not None:
        unread = [lv for lv in (level, *(i.level for i in hidden)) if lv and not context.may_read(lv)]
        if not unread:
            raise failure
        return _done(result, max(unread, key=RANK.get))
    refused = [i for i in asked if i in hidden]
    if refused and not changes:
        worst = max(refused, key=lambda i: RANK[i.level])
        logger.info('[protection] %s : %s non lu (%s)', tool, _key(worst.obj), worst.level)
        return _refused(worst.level, "Cet élément", f"Faire lire à ce modèle {next(iter(sorted(worst.names)), 'un élément')}")
    if refused or (hidden and isinstance(result, dict) and result.get('error') and _cited(result, hidden)):
        return _done(result, max((i.level for i in hidden), key=RANK.get), hidden)
    if hidden:
        result = _masked(result, hidden)
    shown = [i.obj for i in items if i not in hidden and (i in asked or _cited(result, [i]))]
    context.absorb(inner)
    context.note(*shown)
    for path, held in levels.items():
        if held and context.may_read(held):          # un geste fait sur un fichier non montré ne borne pas la suite
            context.note(level=held, path=path)
    return result
