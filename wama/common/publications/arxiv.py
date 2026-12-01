"""arXiv — les prépublications.

`GET /query?search_query=…&start=0&max_results=…`, réponse en flux ATOM (relevée le 2026-12-01).
Conditions de l'API : une requête toutes les trois secondes pour toutes les machines qu'on
contrôle — tenu par le ralentisseur commun (plafond déclaré au registre). ⚠ Mesuré le même jour :
derrière le proxy de l'université, la PREMIÈRE requête a reçu « Rate exceeded » (HTTP 429) — l'adresse
est partagée avec tout le campus ; la suivante, dix secondes plus tard, a répondu.
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from .base import BasePublicationSource, Publication, normalize_doi

ATOM = '{http://www.w3.org/2005/Atom}'
ARXIV = '{http://arxiv.org/schemas/atom}'
_WORD = re.compile(r'[\w\-]+', re.UNICODE)
_VERSION = re.compile(r'v\d+$')


def search_query(query: str, year_from=None, year_to=None) -> str:
    """Une recherche en texte libre dans la syntaxe d'arXiv : chaque mot dans tous les champs,
    reliés par AND ; les années sur la date de dépôt."""
    words = [w for w in _WORD.findall(query or '') if len(w) > 1]
    parts = [f'all:{w}' for w in words] or ['all:*']
    if year_from or year_to:
        start = f'{int(year_from)}01010000' if year_from else '000001010000'
        end = f'{int(year_to)}12312359' if year_to else '999912312359'
        parts.append(f'submittedDate:[{start} TO {end}]')
    return ' AND '.join(parts)


class ArxivSource(BasePublicationSource):
    slug = 'arxiv'

    def search(self, query, max_results=10, *, year_from=None, year_to=None):
        text = self.get_text('/query', {
            'search_query': search_query(query, year_from, year_to), 'start': 0,
            'max_results': max(1, min(int(max_results), 100)), 'sortBy': 'relevance'},
            headers=self.headers())
        try:
            feed = ET.fromstring(text)
        except ET.ParseError as exc:
            raise self.unavailable(f"{self.label} n'a pas rendu un flux Atom lisible — {exc}") from exc
        return [self.publication(entry) for entry in feed.findall(f'{ATOM}entry')]

    def publication(self, entry) -> Publication:
        def text(tag):
            node = entry.find(tag)
            return ' '.join((node.text or '').split()) if node is not None else ''

        abs_url = text(f'{ATOM}id')
        arxiv_id = _VERSION.sub('', abs_url.rsplit('/abs/', 1)[-1])
        doi = normalize_doi(text(f'{ARXIV}doi'))
        pdf = next((l.get('href') for l in entry.findall(f'{ATOM}link')
                    if l.get('title') == 'pdf'), '')
        published = text(f'{ATOM}published')
        ids = {'arxiv': arxiv_id}
        if doi:
            ids['doi'] = doi
        return Publication(
            source=self.slug, source_id=arxiv_id, doi=doi, title=text(f'{ATOM}title'),
            authors=[{'name': ' '.join((a.findtext(f'{ATOM}name') or '').split()), 'orcid': ''}
                     for a in entry.findall(f'{ATOM}author')],
            year=int(published[:4]) if published[:4].isdigit() else None,
            venue=text(f'{ARXIV}journal_ref'), abstract=text(f'{ATOM}summary'),
            url=abs_url.replace('http://', 'https://', 1), pdf_url=pdf or '', kind='preprint',
            ids=ids)
