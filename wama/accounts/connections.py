"""« Mes connexions » — tout ce à quoi un compte relie WAMA, en UNE liste (2026-12-24, demande de
Fabien : « une file de cards comme pour le reste où chaque utilisateur configure chaque source,
connexion… plutôt que dans le volet droit »).

Les clés d'API vivaient au volet du profil, celles de la médiathèque à côté dans une autre table, les
canaux de discussion dans une card de la même page, les dossiers distants dans l'explorateur. Aucune
de ces choses ne change de domicile ici (sauf les clés de la médiathèque, réunies aux autres) : ce
module les LIT, et rend des lignes de même forme que la page et l'assistant montrent.

Une FAMILLE se déclare par l'app qui la porte (`register_family`, dans son `ready()`) : son libellé,
sa fonction de lecture, et l'app dont le droit d'accès la garde. Une famille de plus (une messagerie,
un agenda) entre dans la page et dans l'outil de l'assistant sans une ligne ici.

⚠ Une ligne ne porte JAMAIS un secret : ni clé, ni jeton, ni mot de passe, ni code.
⚠ Lire les connexions ne TOUCHE aucun service : un montage mort bloquerait la page.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass

from django.urls import reverse

logger = logging.getLogger(__name__)

#: Les états d'une connexion, dans l'ordre où la page les range.
STATES = {
    'connected': 'Connecté',
    'provided': "Fourni par l'établissement",
    'available': 'À connecter',
}


@dataclass(frozen=True)
class Family:
    key: str
    label: str
    order: int
    #: `rows(user)` → les lignes de ce compte (`row`).
    rows: Callable
    #: L'app dont le droit d'accès garde la famille ('' = tout compte).
    app: str = ''


_FAMILIES: dict[str, Family] = {}


def register_family(key: str, *, label: str, order: int, rows: Callable, app: str = '') -> None:
    """Déclare une famille de connexions. Idempotent."""
    _FAMILIES[key] = Family(key, label, order, rows, app)


def families() -> list[Family]:
    return sorted(_FAMILIES.values(), key=lambda f: f.order)


def row(name, *, kind: str, label: str, state: str, icon: str, description: str = '',
        facts: tuple = (), since=None, gesture: dict | None = None) -> dict:
    """Une connexion. `name` : son identifiant dans sa famille. `facts` : `[(libellé, valeur)]`, les
    vides omis. `since` : la date de la connexion. `gesture` : ce que la page doit savoir pour offrir
    ses gestes (adresses, aide) — l'assistant ne le reçoit pas."""
    assert state in STATES, state
    return {'name': str(name), 'kind': kind, 'label': label, 'state': state, 'icon': icon,
            'description': description, 'facts': [[k, str(v)] for k, v in facts if v not in ('', None)],
            'since': since, 'gesture': gesture or {}}


def connections(user) -> tuple[list, list]:
    """`(lignes, familles illisibles)`. Une famille en panne n'emporte pas les autres — et se DIT :
    une absence muette se lirait « rien de connecté »."""
    from wama.accounts.permissions import accessible
    rows, unread = [], []
    for family in families():
        if family.app and not accessible(user, 'app', family.app):
            continue
        try:
            found = family.rows(user)
        except Exception:
            logger.exception('[connexions] famille %s illisible', family.key)
            unread.append(family.label)
            continue
        rows += [{**r, 'id': f"{family.key}:{r['name']}", 'family': family.key,
                  'family_label': family.label, 'state_label': STATES[r['state']]} for r in found]
    order = list(STATES)
    return sorted(rows, key=lambda r: (order.index(r['state']), r['label'].lower())), unread


def key_rows(user) -> list:
    """La famille des CLÉS D'API personnelles : une ligne par source déclarée à clé de chacun."""
    from wama.accounts.api_keys import listing
    from wama.accounts.models import UserApiKey
    from wama.common import external_sources
    held = {k.source: k for k in UserApiKey.objects.filter(user=user).exclude(api_key='')}
    out = []
    for item in listing(user):
        key, source = held.get(item['slug']), external_sources.get(item['slug'])
        state = 'connected' if key else 'provided' if item['shared_available'] else 'available'
        out.append(row(
            source.key, kind=item['kind_label'], label=source.label, state=state, icon='fas fa-key',
            description=source.usage, since=key.updated_at if key else None,
            facts=(('Demande', item['api_key_label']),
                   ('Sans clé', 'le service répond quand même, avec un quota plus bas'
                    if source.api_key_optional else ''),
                   ('Où vont les données', item['origin']),
                   ('Modèles ouverts', len(key.open_models or []) if key and source.kind == 'llm' else ''),
                   ('Dernière lecture', key.discovery_error if key else '')),
            gesture={'save_url': reverse('accounts:profile-api-key-save', args=[source.key]),
                     'key_label': item['api_key_label'], 'help_url': item['api_key_help_url'],
                     'reads_models': source.kind == 'llm', 'shared': item['shared_available']}))
    return out
