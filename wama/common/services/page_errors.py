"""
Les ERREURS DU NAVIGATEUR d'un compte, vues par l'assistant (2026-12-01, `WAMA_HARNESS §9` T4 —
décision de Fabien : « tout aligner et compléter tout ce qui manque »).

POURQUOI. Tour 940 (25/11) : « l'avatar ne charge plus » — l'assistant ne voyait ni l'image en
échec ni l'exception de la page, et ne pouvait que deviner. Ce qu'une page sait d'elle-même (un
script qui lève, une image ou un script qui ne se charge pas, une promesse rejetée, un
`console.error`) restait dans la console du navigateur. La page le POSTE désormais
(`common/js/wama-page-errors.js`, monté par `base.html` pour un compte connecté), et l'outil
`get_my_page_errors` le lit ; le tour dit, en queue de prompt, que la page courante en porte.

CE QUE CE MAGASIN EST. Une mémoire de TRAVAIL, pas une trace : les `KEEP` dernières erreurs du
compte, `TTL_S` au plus, dans le cache (aucune migration — une erreur d'il y a deux jours ne dit
plus rien de la page servie). Chaque champ est borné, et une adresse perd sa requête et son
fragment (un jeton s'y trouve parfois). Un compte ne lit que les siennes.
"""
from __future__ import annotations

import re
import time
from urllib.parse import urlsplit, urlunsplit

#: Erreurs gardées par compte — les plus récentes.
KEEP = 50
#: Durée de garde (secondes).
TTL_S = 24 * 3600
#: Erreurs reçues au plus par envoi : une page qui boucle sur une erreur n'inonde rien.
PER_POST = 20
#: Bornes des champs.
MESSAGE_CHARS = 300
URL_CHARS = 300
#: Natures d'erreur que la page sait dire — toute autre est refusée.
KINDS = ('script', 'resource', 'promise', 'console')
#: Fenêtre de « la page porte des erreurs récentes » (secondes) — la ligne du prompt.
RECENT_S = 15 * 60
#: La requête et le fragment d'une adresse écrite DANS un message (« Failed to load /x.png?token=… »).
_URL_TAIL = re.compile(r'((?:https?://|/)[^\s?#"\']*)[?#][^\s"\']*')


def _key(user) -> str:
    return f'page_errors:{user.pk}'


def clean_url(url) -> str:
    """Une adresse sans sa requête ni son fragment (un jeton s'y trouve parfois), bornée."""
    text = str(url or '').strip()
    if not text:
        return ''
    try:
        parts = urlsplit(text)
    except ValueError:
        return ''
    return urlunsplit((parts.scheme, parts.netloc, parts.path, '', ''))[:URL_CHARS]


def _entry(raw, page: str, now: float):
    """Une erreur reçue, réduite à ce qu'on garde ; None si sa nature est inconnue ou son message
    vide."""
    if not isinstance(raw, dict) or raw.get('kind') not in KINDS:
        return None
    from wama.common.utils.console_utils import redact_secrets
    message = redact_secrets(_URL_TAIL.sub(
        r'\1', ' '.join(str(raw.get('message') or '').split())))[:MESSAGE_CHARS]
    if not message:
        return None
    entry = {'at': now, 'page': page, 'kind': raw['kind'], 'message': message,
             'source': clean_url(raw.get('source'))}
    for field in ('line', 'column'):
        try:
            value = int(raw.get(field) or 0)
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            entry[field] = value
    return entry


def record(user, page, errors) -> int:
    """Garde les erreurs qu'une page de `user` a postées ; rend le nombre gardé."""
    from django.core.cache import cache

    if not getattr(user, 'is_authenticated', False) or not isinstance(errors, list):
        return 0
    now = time.time()
    path = clean_url(page)
    fresh = [e for e in (_entry(raw, path, now) for raw in errors[:PER_POST]) if e]
    if not fresh:
        return 0
    kept = [e for e in (cache.get(_key(user)) or []) if now - e.get('at', 0) < TTL_S]
    cache.set(_key(user), (kept + fresh)[-KEEP:], TTL_S)
    return len(fresh)


def recent(user, *, page: str = '', within_s: int | None = None, limit: int = KEEP) -> list:
    """Les erreurs du navigateur de `user`, la plus récente d'abord — celles d'une page seulement
    quand `page` est donnée (son chemin), des `within_s` dernières secondes quand c'est dit."""
    from django.core.cache import cache

    if not getattr(user, 'is_authenticated', False):
        return []
    now = time.time()
    horizon = min(TTL_S, within_s) if within_s else TTL_S
    path = clean_url(page)
    found = [e for e in (cache.get(_key(user)) or [])
             if now - e.get('at', 0) < horizon and (not path or e.get('page') == path)]
    return list(reversed(found))[:max(1, int(limit or KEEP))]
