"""HAL — l'archive ouverte française.

`GET /search/?q=…&wt=json&rows=…&fl=…`, réponse `{response: {docs: [...]}}` (relevée le
2026-12-01 ; les champs à valeurs multiples — titre, résumé, auteurs, langue — sont des listes).
Conditions (page « legal aspects ») : pas d'usage commercial des données extraites, citer la source.
"""
from __future__ import annotations

from .base import BasePublicationSource, Publication, normalize_doi

FIELDS = ('docid,halId_s,title_s,authFullName_s,producedDateY_i,doiId_s,abstract_s,uri_s,'
          'fileMain_s,docType_s,journalTitle_s,language_s,arxivId_s,pubmedId_s')


def _first(value) -> str:
    if isinstance(value, list):
        return str(value[0]) if value else ''
    return str(value or '')


class HalSource(BasePublicationSource):
    slug = 'hal'

    def search(self, query, max_results=10, *, year_from=None, year_to=None):
        params = {'q': query, 'wt': 'json', 'rows': max(1, min(int(max_results), 100)),
                  'fl': FIELDS}
        if year_from or year_to:
            params['fq'] = (f'producedDateY_i:[{int(year_from) if year_from else "*"} TO '
                            f'{int(year_to) if year_to else "*"}]')
        data = self.get_json('/search/', params, headers=self.headers())
        return [self.publication(doc) for doc in (data.get('response') or {}).get('docs') or []]

    def publication(self, doc: dict) -> Publication:
        doi = normalize_doi(doc.get('doiId_s'))
        hal_id = doc.get('halId_s') or str(doc.get('docid') or '')
        ids = {'hal': hal_id}
        for key, field_name in (('doi', None), ('arxiv', 'arxivId_s'), ('pmid', 'pubmedId_s')):
            value = doi if key == 'doi' else _first(doc.get(field_name))
            if value:
                ids[key] = value
        return Publication(
            source=self.slug, source_id=hal_id, doi=doi,
            title=_first(doc.get('title_s')),
            authors=[{'name': name, 'orcid': ''} for name in doc.get('authFullName_s') or []],
            year=doc.get('producedDateY_i'), venue=_first(doc.get('journalTitle_s')),
            abstract=_first(doc.get('abstract_s')), url=doc.get('uri_s') or '',
            pdf_url=doc.get('fileMain_s') or '', kind=doc.get('docType_s') or '',
            language=_first(doc.get('language_s')), ids=ids)
