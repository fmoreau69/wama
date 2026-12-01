"""Moteurs de recherche web — contrat COMMUN d'un moteur.

Même forme que les connecteurs de la médiathèque (`media_library/providers/`), et pour les
mêmes raisons : chaque moteur a son protocole, aucun n'a le droit d'avoir son adresse, son
proxy ni sa clé à lui. Ce qui est déclaré vit au registre des sources (`external_sources`,
famille `recherche`) ; ce qui est PROPRE à un moteur — le corps de la requête et la forme de
sa réponse — vit dans sa classe, et nulle part ailleurs.

Né le 2026-09-26 (décision de Fabien) : la recherche web de l'assistant était câblée en dur sur
DuckDuckGo, qui a cessé de répondre à autre chose qu'un défi anti-robot. Un moteur unique écrit
dans la brique est un point de panne que rien ne contourne.

La lecture HTTP d'une source déclarée (adresse, proxy, clé refusée, quota) vit depuis le
2026-12-01 dans `common/utils/source_client.py`, que les bases de publications empruntent aussi.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from wama.common.utils.source_client import SourceClient, SourceUnavailable


@dataclass
class SearchHit:
    """Un résultat, indépendant du moteur — ce que l'assistant reçoit."""
    title: str
    url: str
    snippet: str = ''

    def to_dict(self):
        return {'title': self.title, 'url': self.url, 'snippet': self.snippet}


class SearchEngineUnavailable(SourceUnavailable):
    """Le moteur a répondu, mais pas avec des résultats (défi anti-robot, clé refusée…).

    ⚠ Distinct d'une recherche SANS RÉSULTAT, qui est une réponse légitime. Mesuré le
    2026-09-26 : DuckDuckGo rend un HTTP 200 de 14 Ko contenant « Unfortunately, bots use
    DuckDuckGo too. Please complete the following challenge » — la requête réussit, le parsing
    ne trouve rien, et la recherche rendait une liste VIDE. L'assistant concluait alors « je
    n'ai rien trouvé » sur une recherche qui n'avait jamais eu lieu.
    *Un échec qui emprunte la forme d'un succès est pire qu'une erreur : il se croit.*
    """


class BaseSearchEngine(SourceClient, ABC):
    """Un moteur : son protocole, et rien d'autre.

    `slug` est la clé de sa source au registre — c'est par elle que viennent son adresse
    (`base_url`), son proxy (`proxies_for`) et la clé de l'utilisateur.
    """

    unavailable = SearchEngineUnavailable

    @abstractmethod
    def search(self, query: str, max_results: int = 5) -> list[SearchHit]:
        """Rend au plus `max_results` résultats. Lève `SearchEngineUnavailable` si le moteur
        a répondu autre chose que des résultats (un défi, une clé refusée)."""
        ...
