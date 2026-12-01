"""Crossref — l'autorité des DOI.

`GET /works?query.bibliographic=…&rows=…&select=…`, réponse `{message: {items: [...]}}` (relevée
le 2026-12-01). Le pool « poli » s'ouvre par `mailto=<adresse>` : c'est l'adresse de CONTACT que
l'utilisateur a posée lui-même au profil (décision D11 de Fabien), rangée comme une clé de la
source — jamais l'adresse de son compte. Sans elle, le pool public (1 requête/s).
⚠ `select=language` est refusé par Crossref (HTTP 400, « no such select for this route ») : la
langue ne se demande pas.
"""
from __future__ import annotations

from .base import BasePublicationSource, Publication, normalize_doi, plain_text

SELECT = ('DOI,title,author,issued,container-title,abstract,is-referenced-by-count,type,URL,'
          'link')


class CrossrefSource(BasePublicationSource):
    slug = 'crossref'

    def search(self, query, max_results=10, *, year_from=None, year_to=None):
        params = {'query.bibliographic': query, 'rows': max(1, min(int(max_results), 100)),
                  'select': SELECT}
        filters = []
        if year_from:
            filters.append(f'from-pub-date:{int(year_from)}')
        if year_to:
            filters.append(f'until-pub-date:{int(year_to)}')
        if filters:
            params['filter'] = ','.join(filters)
        if self.api_key:
            params['mailto'] = self.api_key
        data = self.get_json('/works', params, headers=self.headers())
        return [self.publication(item) for item in (data.get('message') or {}).get('items') or []]

    def publication(self, item: dict) -> Publication:
        doi = normalize_doi(item.get('DOI'))
        parts = ((item.get('issued') or {}).get('date-parts') or [[None]])[0] or [None]
        pdf = next((l.get('URL') for l in item.get('link') or []
                    if (l.get('content-type') or '') == 'application/pdf'), '')
        return Publication(
            source=self.slug, source_id=doi, doi=doi,
            title=plain_text((item.get('title') or [''])[0]),
            authors=[{'name': ' '.join(p for p in (a.get('given'), a.get('family')) if p)
                      or a.get('name', ''),
                      'orcid': a.get('ORCID', '')} for a in item.get('author') or []],
            year=parts[0] if isinstance(parts[0], int) else None,
            venue=plain_text((item.get('container-title') or [''])[0]),
            abstract=plain_text(item.get('abstract')),
            url=item.get('URL') or (f'https://doi.org/{doi}' if doi else ''),
            pdf_url=pdf or '', kind=item.get('type') or '',
            ids={'doi': doi} if doi else {},
            cited_by_count=item.get('is-referenced-by-count'))
