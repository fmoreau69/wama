"""Bases de publications scientifiques — contrat COMMUN d'un connecteur (ROADMAP §33, marche M1).

Même forme que les moteurs de recherche (`common/search_engines/`) : la source est déclarée au
registre (`external_sources`, famille `publications`), sa lecture HTTP est commune
(`common/utils/source_client.py` : adresse, proxy, clé refusée, quota, RALENTISSEUR) ; ce qui est
propre à une base — ses paramètres et la forme de sa réponse — vit dans sa classe, et nulle part
ailleurs.

Ce qu'un connecteur rend : des `Publication`, une NOTICE normalisée, la même quelle que soit la
base. Le DOI est l'identité d'une publication (minuscules, sans `https://doi.org/`) ; à défaut, son
identifiant chez la source.
"""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field

from wama.common.utils.source_client import SourceClient, SourceUnavailable

#: User-Agent des requêtes : la page de Crossref demande qu'un client s'identifie.
USER_AGENT = 'WAMA/1.0 (publication search)'

_DOI = re.compile(r'10\.\d{4,9}/\S+', re.IGNORECASE)
_TAG = re.compile(r'<[^>]+>')


def normalize_doi(value) -> str:
    """Un DOI sous sa forme d'identité : minuscules, sans préfixe d'adresse ni ponctuation finale ;
    '' quand `value` n'en contient pas."""
    found = _DOI.search(str(value or ''))
    return found.group(0).rstrip('.,;)').lower() if found else ''


def plain_text(value) -> str:
    """Un texte de notice sans balises (les résumés de Crossref sont en JATS) ni blancs répétés."""
    return ' '.join(_TAG.sub(' ', str(value or '')).split())


class PublicationSourceUnavailable(SourceUnavailable):
    """La base a répondu autre chose que des notices : clé refusée, quota atteint, réponse
    illisible. Distinct d'une recherche sans résultat, qui est une réponse légitime."""


@dataclass
class Publication:
    """Une notice, indépendante de la base qui l'a rendue."""
    source: str
    source_id: str
    title: str
    doi: str = ''
    #: `[{'name', 'orcid'}]`, dans l'ordre de la notice.
    authors: list = field(default_factory=list)
    year: int | None = None
    venue: str = ''
    abstract: str = ''
    #: La page de la notice (chez l'éditeur ou l'archive).
    url: str = ''
    #: Un PDF en accès ouvert, quand la base en connaît un.
    pdf_url: str = ''
    #: Le type de document, dans le vocabulaire de la base.
    kind: str = ''
    language: str = ''
    #: Identifiants connus : `doi`, `openalex`, `hal`, `arxiv`, `pmid`…
    ids: dict = field(default_factory=dict)
    cited_by_count: int | None = None

    def identity(self) -> str:
        """Ce qui fait qu'une notice d'une base et celle d'une autre sont la MÊME publication."""
        return f'doi:{self.doi}' if self.doi else f'{self.source}:{self.source_id}'

    def to_dict(self) -> dict:
        return asdict(self)


class BasePublicationSource(SourceClient, ABC):
    """Une base : son protocole, et rien d'autre. `paced` : chaque appel attend le créneau que
    les plafonds déclarés de la base lui laissent (`source_quota.wait_for_room`)."""

    paced = True
    unavailable = PublicationSourceUnavailable
    timeout_s = 20.0

    @abstractmethod
    def search(self, query: str, max_results: int = 10, *, year_from: int | None = None,
               year_to: int | None = None) -> list[Publication]:
        """Au plus `max_results` notices pour une recherche en texte libre, bornée aux années
        données. Lève `PublicationSourceUnavailable` si la base a répondu autre chose."""

    def headers(self) -> dict:
        return {'User-Agent': USER_AGENT}
