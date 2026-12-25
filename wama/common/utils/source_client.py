"""Le client HTTP d'une source DÉCLARÉE au registre des sources externes.

Sorti de la base des moteurs de recherche (`common/search_engines/base.py`) le 2026-12-01, quand
les bases de publications scientifiques (`common/publications/`, ROADMAP §33 marche M1) en ont eu
besoin à leur tour : deux familles de connecteurs qui lisent une API JSON d'une source déclarée
n'ont pas à écrire deux fois la même lecture (doctrine « zéro duplication »). Les connecteurs de la
médiathèque n'y passent pas encore (`media_library/providers/base.py`) : ils n'en partagent que le
transport, `requests` par `url_guard.guarded_request` (2026-12-25) ; leur compte de débit est un
chantier à part.

Ce qui vit ICI, et nulle part dans un connecteur :
  • l'ADRESSE et le PROXY, lus au registre (`external_sources.base_url`, `proxies_for`) — jamais
    une constante d'adresse dans une classe (garde `tests_external_sources`) ;
  • la LECTURE d'une réponse : une clé refusée se dit en clair (401, 403), un refus de débit (429)
    se note et apprend le plafond, chaque appel servi se compte (`source_quota`) ;
  • le RALENTISSEUR, pour un client `paced` : avant chaque appel, attendre que les plafonds
    déclarés de la source laissent de la place (`source_quota.wait_for_room`), au plus
    `pace_max_wait_s` — au-delà, l'appel est refusé en le disant, jamais envoyé pour se faire
    refuser.

Ce qui reste au connecteur : le chemin, les paramètres, la forme de la réponse.
"""
from __future__ import annotations


#: Délai d'une requête isolée vers une source (s).
REQUEST_TIMEOUT_S = 20


def declared_request(method: str, url: str, source: str, **kwargs):
    """UNE requête vers une adresse que le compte ou l'instance a posée, au nom de la source `source` :
    son proxy, et la garde de sortie commune — chaque saut jugé AVANT d'être envoyé, les identifiants
    jamais emportés chez un autre hôte (`guarded_request`). Le réseau privé est admis : le nuage ou
    l'annuaire d'un établissement y vivent. Lève `UrlRefusee` sur une cible interdite.

    Sortie des dossiers connectés le 2026-12-24, quand la connexion OAuth est devenue commune."""
    from wama.common.external_sources import proxies_for
    from wama.common.utils.url_guard import guarded_request
    kwargs.setdefault('timeout', REQUEST_TIMEOUT_S)
    kwargs.setdefault('headers', {}).setdefault('User-Agent', 'WAMA')
    return guarded_request(method, url, allow_private=True, proxies=proxies_for(source), **kwargs)


class SourceUnavailable(RuntimeError):
    """La source a répondu, mais pas avec ce qu'on lui demandait (clé refusée, quota atteint,
    réponse illisible) — distinct d'une réponse VIDE, qui est un résultat légitime."""


class SourceClient:
    """Une source déclarée, interrogée en JSON (ou en texte) : son protocole, et rien d'autre.

    `slug` est la clé de la source au registre ; `api_key` la clé employée (celle de l'utilisateur,
    ou celle de l'instance hors utilisateur — `accounts.api_keys.key_for`) ; `scope` la portée de
    son compte (`source_quota.saturation_scope`).
    """

    slug: str = ''
    timeout_s: float = 15.0
    #: Attendre que les plafonds DÉCLARÉS laissent de la place avant chaque appel.
    paced: bool = False
    #: Attente maximale du ralentisseur, en secondes.
    pace_max_wait_s: float = 10.0
    #: L'exception que lève ce client — une famille de connecteurs peut nommer la sienne.
    unavailable: type[Exception] = SourceUnavailable

    def __init__(self, api_key: str = '', scope: str = 'instance'):
        self.api_key = api_key
        self.scope = scope or 'instance'

    @property
    def label(self) -> str:
        from wama.common.external_sources import get
        return get(self.slug).label

    def base_url(self) -> str:
        """L'adresse de la source, lue au REGISTRE (sa clé = `slug`)."""
        from wama.common.external_sources import base_url
        return base_url(self.slug)

    def proxies(self):
        """Le proxy que la PORTÉE déclarée de la source impose."""
        from wama.common.external_sources import proxies_for
        return proxies_for(self.slug)

    def _pace(self) -> None:
        if not self.paced:
            return
        from wama.common.services import source_quota
        if not source_quota.wait_for_room(self.slug, self.scope, max_wait_s=self.pace_max_wait_s):
            raise self.unavailable(
                f"{self.label} : limite de débit atteinte, nouvel essai dans un moment")

    def _request(self, method: str, path: str, *, params=None, payload=None, headers=None):
        import requests
        self._pace()
        url = self.base_url().rstrip('/') + path
        if method == 'POST':
            return requests.post(url, json=payload,
                                 headers={'Content-Type': 'application/json', **(headers or {})},
                                 timeout=self.timeout_s, proxies=self.proxies())
        return requests.get(url, params=params, headers=headers or {}, timeout=self.timeout_s,
                            proxies=self.proxies())

    def post_json(self, path: str, payload: dict, headers: dict | None = None) -> dict:
        """POST JSON → JSON."""
        return self._read(self._request('POST', path, payload=payload, headers=headers))

    def get_json(self, path: str, params: dict, headers: dict | None = None) -> dict:
        """GET → JSON."""
        return self._read(self._request('GET', path, params=params, headers=headers))

    def get_text(self, path: str, params: dict, headers: dict | None = None) -> str:
        """GET → texte (un flux Atom, un XML) — même lecture du statut que `get_json`."""
        resp = self._request('GET', path, params=params, headers=headers)
        self._check(resp)
        return resp.text

    def _check(self, resp) -> None:
        """Statut : une clé refusée est dite EN CLAIR, un refus de débit se note et s'apprend."""
        if resp.status_code in (401, 403):
            raise self.unavailable(
                f"{self.label} a refusé la clé d'API (HTTP {resp.status_code}) — "
                f"vérifier celle posée dans « Mes connexions »")
        from wama.common.services import source_quota
        if resp.status_code == 429:
            # Brique commune des services externes (`ROADMAP §8d` étape 3) : le refus se note et
            # apprend le plafond.
            try:
                wait = float((getattr(resp, 'headers', None) or {}).get('Retry-After') or 0)
            except (TypeError, ValueError):
                wait = 0.0
            source_quota.learn_from_refusal(self.slug, self.scope, retry_after_s=wait)
            source_quota.note_saturation(self.slug, scope=self.scope,
                                         seconds=wait or source_quota.MINUTE,
                                         reason='limite de débit')
            raise self.unavailable(f"{self.label} : quota atteint (HTTP 429)")
        resp.raise_for_status()
        source_quota.record(self.slug, self.scope)

    def _read(self, resp) -> dict:
        self._check(resp)
        try:
            return resp.json()
        except ValueError as exc:
            raise self.unavailable(f"{self.label} n'a pas répondu en JSON — {exc}") from exc
