"""OpenAlex — l'index ouvert le plus large (CC0).

`GET /works?search=…&per_page=…&select=…`, réponse `{results: [...]}` (relevée le 2026-12-01). La
clé de l'utilisateur part en paramètre `api_key` (page « Rate limits and authentication ») ; sans
elle, le budget de l'adresse IP — mesuré le jour même derrière le proxy de l'université : 0,10 $ par
jour (`X-RateLimit-Limit-USD`), une recherche coûtant 0,001 $. Le résumé n'est livré que sous forme
d'index inversé (raisons juridiques, selon OpenAlex) : on le reconstruit.
"""
from __future__ import annotations

from .base import BasePublicationSource, Publication, normalize_doi

SELECT = ('id,doi,display_name,publication_year,authorships,primary_location,'
          'abstract_inverted_index,cited_by_count,open_access,type,language,ids')


def abstract_from_index(index) -> str:
    """Le résumé reconstruit de son index inversé `{mot: [positions]}`."""
    if not isinstance(index, dict):
        return ''
    placed = sorted((pos, word) for word, positions in index.items() for pos in positions or ())
    return ' '.join(word for _, word in placed)


def _short(value) -> str:
    """`https://openalex.org/W123` → `W123` ; `https://orcid.org/0000-…` → `0000-…`."""
    return str(value or '').rstrip('/').rsplit('/', 1)[-1]


class OpenAlexSource(BasePublicationSource):
    slug = 'openalex'

    def search(self, query, max_results=10, *, year_from=None, year_to=None):
        params = {'search': query, 'per_page': max(1, min(int(max_results), 100)), 'select': SELECT}
        filters = []
        if year_from:
            filters.append(f'from_publication_date:{int(year_from)}-01-01')
        if year_to:
            filters.append(f'to_publication_date:{int(year_to)}-12-31')
        if filters:
            params['filter'] = ','.join(filters)
        if self.api_key:
            params['api_key'] = self.api_key
        data = self.get_json('/works', params, headers=self.headers())
        return [self.publication(item) for item in data.get('results') or []]

    def publication(self, item: dict) -> Publication:
        doi = normalize_doi(item.get('doi'))
        location = item.get('primary_location') or {}
        ids = {k: _short(v) if k in ('openalex', 'pmid', 'pmcid') else v
               for k, v in (item.get('ids') or {}).items() if k in ('openalex', 'pmid', 'pmcid')}
        if doi:
            ids['doi'] = doi
        return Publication(
            source=self.slug, source_id=_short(item.get('id')), doi=doi,
            title=item.get('display_name') or '',
            authors=[{'name': (a.get('author') or {}).get('display_name') or '',
                      'orcid': _short((a.get('author') or {}).get('orcid'))}
                     for a in item.get('authorships') or []],
            year=item.get('publication_year'),
            venue=((location.get('source') or {}).get('display_name')) or '',
            abstract=abstract_from_index(item.get('abstract_inverted_index')),
            url=location.get('landing_page_url') or item.get('id') or '',
            pdf_url=location.get('pdf_url') or ((item.get('open_access') or {}).get('oa_url')) or '',
            kind=item.get('type') or '', language=item.get('language') or '',
            ids=ids, cited_by_count=item.get('cited_by_count'))
