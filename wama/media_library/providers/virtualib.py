"""
WAMA Media Library — Virtualib, la médiathèque 3D de l'établissement.

ESSAI du 2026-12-29 (Fabien : « on fait juste des essais là qui permettront de se connecter ») : WAMA CHERCHE chez elle
et n'en recopie rien ; un objet n'entre dans une médiathèque de WAMA que lorsqu'une personne l'importe. Virtualib n'a
pas encore d'API : ce connecteur lit les pages de son catalogue. Le jour où elle en sert une (son contrat est écrit au
`ROADMAP §17ter.1`), seul `_read` change ici.

Son adresse se POSE par un administrateur (page « Sources externes ») : le dépôt est public.
"""

import re
import urllib.parse

from .base import BaseProvider, SearchResult

#: Relevé sur onze objets le 2026-12-29 : ses OBJ sont en mètres et gardent leurs textures ; ses FBX sont cent fois
#: trop petits, les perdent, et deux étaient vides. L'OBJ d'abord, et le plus lourd : le détail entier, que WAMA allège.
FORMATS = ('obj', 'fbx')
PAGE_SIZE = 25
_UNITS = {'octet': 1, 'octets': 1, 'kio': 1 << 10, 'mio': 1 << 20, 'gio': 1 << 30}


def _bytes(text: str) -> int:
    """« 6,3 Mio » en octets, 0 si la taille ne se lit pas."""
    found = re.search(r'([\d.,]+)\s*(octets?|[kmg]io)', text.replace('\xa0', ' '), re.I)
    return int(float(found.group(1).replace(',', '.')) * _UNITS[found.group(2).lower()]) if found else 0


class VirtualibProvider(BaseProvider):
    slug             = 'virtualib'
    name             = 'Virtualib'
    supported_types  = ['object3d']
    requires_api_key = False

    @property
    def download_domains(self) -> tuple:
        """L'hôte de l'adresse posée, et lui seul."""
        return (urllib.parse.urlsplit(self.base_url()).hostname or '',)

    def _read(self, query: str, page: int) -> tuple[list, bool, int]:
        """Une page du catalogue : `(résultats, une page suit, objets sans fichier importable)`."""
        from bs4 import BeautifulSoup
        base = self.base_url()
        # `search_level` toujours : sans lui, son catalogue répond une erreur à toute recherche.
        asked = urllib.parse.urlencode({'find_this': query, 'search_level': 1, 'pg-num': page})
        with self.open_url(f'{base}/ddd_objects/catalog?{asked}', timeout=20) as r:
            document = BeautifulSoup(r.read(), 'lxml')
        results, without_file, cards = [], 0, document.select('.col-md-55')
        for card in cards:
            title = card.select_one('.caption h4')
            link = card.select_one('a[href*="/ddd_objects/item/"]')
            if title is None or link is None:
                continue
            files = []
            for row in card.select('table tbody tr'):
                anchor, cells = row.select_one('th a[href]'), row.find_all('td')
                if anchor is None or len(cells) < 2 or cells[0].a is None:
                    continue
                fmt, address = cells[0].a.get_text(strip=True).lower(), anchor['href']
                if fmt in FORMATS and address.lower().endswith('.zip'):
                    files.append((-FORMATS.index(fmt), _bytes(cells[0].get_text(' ')), address,
                                  cells[1].get_text(' ', strip=True)))
            if not files:
                without_file += 1
                continue
            _, size, address, said = max(files)
            license_ = re.search(r'license:\s*(.+?)\s*$', said)
            origin = re.search(r'source:\s*(.+?)\s*(?:- license:|$)', said)
            picture = card.select_one('img[src]')
            results.append(SearchResult(
                provider_id=link['href'].rstrip('/').rsplit('/', 1)[-1], title=title.get_text(strip=True),
                preview_url=urllib.parse.urljoin(f'{base}/', picture['src']) if picture else '',
                download_url=urllib.parse.urljoin(f'{base}/', address), asset_type='object3d',
                license=license_.group(1) if license_ else '', author=origin.group(1) if origin else '',
                file_size=size, tags='3d', source_url=urllib.parse.urljoin(f'{base}/', link['href'])))
        pages = [int(n) for a in document.select('a[href*="go_to_page"]')
                 for n in re.findall(r"go_to_page\('(\d+)'\)", a['href'])]
        # Ses liens mènent aussi à une page qui n'existe pas : une page pleine seule en annonce une autre.
        return results, len(cards) == PAGE_SIZE and page < max(pages, default=1), without_file

    def search(self, query: str, asset_type: str, page: int = 1, per_page: int = 20) -> dict:
        """`per_page` est sans effet : ses pages ont `PAGE_SIZE` objets."""
        nothing = {'results': [], 'total': 0, 'has_more': False}
        if asset_type not in self.supported_types:
            return nothing
        wanted = (query or '').strip()
        try:
            results, more, without_file = self._read('' if wanted == '*' else wanted, page)
        except Exception as exc:
            return {**nothing, 'error': str(exc)}
        # Son catalogue ne dit pas combien d'objets il a trouvés : un total ne se dit que s'il tient en une page.
        out = {'results': results, 'has_more': more, 'total': len(results) if page == 1 and not more else 0}
        if without_file and not results:
            out['error'] = (f"{without_file} objet(s) trouvé(s) chez {self.name}, mais aucun n'y propose de fichier "
                            f"importable ({', '.join(FORMATS)}).")
        return out
