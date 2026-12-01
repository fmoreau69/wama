"""Quelles bases de publications, pour qui — et la recherche dans plusieurs bases à la fois.

⚠ L'inventaire n'est pas écrit ici : les bases sont les sources `kind='publications'` du registre
commun, et seules celles qui ont un connecteur ci-dessous sont interrogées (« on ne propose pas une
base qu'on ne sait pas interroger », la règle de `search_engines.declared_engines`).

La CLÉ suit la règle commune (`accounts.api_keys.key_for`) : celle de l'utilisateur, jamais celle de
l'instance pour lui ; l'adresse de contact de Crossref en est une (décision D11). La PORTÉE de son
compte aussi (`source_quota.saturation_scope`).

La fusion de ce que rendent plusieurs bases tient à l'IDENTITÉ d'une publication (son DOI) : deux
notices du même DOI n'en font qu'une, complétée de ce que l'autre savait. Le rapprochement des
notices SANS DOI commun (une prépublication et sa version publiée, un titre à peine différent) est
la marche M2 (ROADMAP §33.7), pas celle-ci.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from .arxiv import ArxivSource
from .base import BasePublicationSource, Publication, PublicationSourceUnavailable
from .crossref import CrossrefSource
from .hal import HalSource
from .openalex import OpenAlexSource

logger = logging.getLogger(__name__)

#: Les connecteurs, dans l'ordre où leurs notices passent à la fusion (la plus riche d'abord).
_CONNECTORS: dict[str, type[BasePublicationSource]] = {
    OpenAlexSource.slug: OpenAlexSource,
    CrossrefSource.slug: CrossrefSource,
    HalSource.slug: HalSource,
    ArxivSource.slug: ArxivSource,
}

#: Le plus de notices qu'une base rend pour une recherche.
MAX_PER_SOURCE = 25


def connector_slugs() -> list[str]:
    return list(_CONNECTORS)


def declared_sources() -> list:
    """Les sources `publications` du registre QUI ONT un connecteur, dans l'ordre de la fusion."""
    from wama.common import external_sources
    order = connector_slugs()
    return sorted((s for s in external_sources.SOURCES
                   if s.kind == 'publications' and s.key in _CONNECTORS),
                  key=lambda s: order.index(s.key))


def connector_for(slug: str, user) -> BasePublicationSource:
    """Le connecteur de `slug`, prêt à interroger avec la clé et la portée de `user`."""
    from wama.accounts.api_keys import key_for
    from wama.common.services.source_quota import saturation_scope
    if user is not None and getattr(user, 'is_authenticated', False):
        key, scope = key_for(user, slug), saturation_scope(user, slug)
    else:
        from wama.common.external_sources import api_key
        key, scope = api_key(slug), 'instance'
    return _CONNECTORS[slug](api_key=key, scope=scope)


def merge(lists: list[list[Publication]], limit: int) -> list[dict]:
    """Les notices de plusieurs bases, sans doublon de DOI, au plus `limit`.

    Les listes s'entrelacent rang par rang (le 1ᵉʳ de chaque base, puis le 2ᵉ…) : aucune base ne
    remplit seule le haut de la liste. Une notice déjà vue sous le même DOI se COMPLÈTE de ce que
    l'autre base savait (résumé, PDF, identifiants) et note où elle a été trouvée."""
    out: dict[str, dict] = {}
    for rank in range(max((len(l) for l in lists), default=0)):
        for publications in lists:
            if rank >= len(publications):
                continue
            pub = publications[rank]
            key = pub.identity()
            if key not in out:
                if len(out) >= limit:
                    continue
                out[key] = {**pub.to_dict(), 'found_in': [pub.source]}
                continue
            seen = out[key]
            if pub.source not in seen['found_in']:
                seen['found_in'].append(pub.source)
            for name, value in pub.to_dict().items():
                if name == 'ids':
                    seen['ids'] = {**value, **seen['ids']}
                elif name not in ('source', 'source_id') and value and not seen.get(name):
                    seen[name] = value
    return list(out.values())


def search(user, query: str, *, sources=None, max_results: int = 10,
           year_from: int | None = None, year_to: int | None = None) -> dict:
    """Cherche `query` dans les bases `sources` (toutes celles qui ont un connecteur par défaut),
    en même temps. Rend `{'results', 'count', 'sources': {slug: {'count'} | {'error'}}}` — une base
    en panne, en quota ou qui refuse la clé est DITE, et les autres répondent quand même."""
    from wama.common.services.source_quota import saturated_sources
    declared = [s.key for s in declared_sources()]
    wanted = [s for s in (sources or declared) if s in declared]
    unknown = [s for s in (sources or ()) if s not in declared]
    report: dict[str, dict] = {s: {'error': 'base inconnue ou sans connecteur'} for s in unknown}
    connectors = {slug: connector_for(slug, user) for slug in wanted}
    noted = saturated_sources({slug: c.scope for slug, c in connectors.items()})
    for slug, reason in noted.items():
        report[slug] = {'error': f'{connectors[slug].label} : {reason}, nouvel essai dans un moment'}
        connectors.pop(slug)
    per_source = max(1, min(int(max_results or 10), MAX_PER_SOURCE))

    def run(item):
        slug, connector = item
        try:
            return slug, connector.search(query, per_source, year_from=year_from, year_to=year_to), ''
        except PublicationSourceUnavailable as exc:
            return slug, [], str(exc)
        except Exception as exc:          # une base en panne ne fait pas tomber les autres
            logger.warning('[publications] %s : %s', slug, exc)
            return slug, [], f'{connector.label} : {type(exc).__name__} — {str(exc)[:160]}'

    lists = []
    if connectors:
        with ThreadPoolExecutor(max_workers=len(connectors)) as pool:
            for slug, found, error in pool.map(run, connectors.items()):
                report[slug] = {'error': error} if error else {'count': len(found)}
                lists.append(found)
    results = merge(lists, per_source)
    return {'results': results, 'count': len(results), 'sources': report}
