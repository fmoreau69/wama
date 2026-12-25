"""
WAMA Media Library — BaseProvider
Interface abstraite pour tous les connecteurs de sources media externes.
"""

import io
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

#: User-Agent par défaut (téléchargement). Chaque connecteur garde le sien pour ses recherches :
#: le proxy est la seule chose que le 2026-09-21 a changée, à dessein.
USER_AGENT = 'WAMA/1.0 (media library; +https://github.com/wama)'


@dataclass
class SearchResult:
    """Résultat de recherche normalisé, indépendant du provider."""
    provider_id:  str           # ID interne au provider
    title:        str
    preview_url:  str           # URL miniature/aperçu (publique)
    download_url: str           # URL de téléchargement direct
    asset_type:   str           # 'image', 'video', 'voice', …
    license:      str  = ''
    author:       str  = ''
    duration:     float = 0.0   # secondes
    width:        int  = 0
    height:       int  = 0
    file_size:    int  = 0      # bytes
    tags:         str  = ''     # CSV
    #: La PAGE de l'œuvre chez la banque (pas le fichier) : celle que la citation exige, rangée
    #: à l'import dans `UserAsset.source_url` et affichée par l'audit des licences. Aucun
    #: résultat ne la portait avant le 2026-12-15 — l'import lisait un champ que personne
    #: n'envoyait.
    source_url:   str  = ''

    def to_dict(self):
        return {
            'provider_id':  self.provider_id,
            'title':        self.title,
            'preview_url':  self.preview_url,
            '_download_url': self.download_url,  # prefixed _ : CDN URL, not an API secret
            'asset_type':   self.asset_type,
            'license':      self.license,
            'author':       self.author,
            'duration':     self.duration,
            'width':        self.width,
            'height':       self.height,
            'file_size':    self.file_size,
            'tags':         self.tags,
            'source_url':   self.source_url,
        }


class BaseProvider(ABC):
    """
    Interface abstraite pour un connecteur de source media.
    Toutes les clés API restent côté serveur — jamais exposées au JS.
    """
    slug:             str  = ''
    name:             str  = ''
    supported_types:  list = []
    requires_api_key: bool = True
    #: Domaines d'où un résultat peut être TÉLÉCHARGÉ (sécurité : l'URL vient du navigateur).
    #: `None` = aucun téléchargement autorisé ; `()` = tout domaine en HTTPS (fichiers servis par
    #: des CDN variés). Déclaré par le connecteur depuis le 2026-09-30 — c'était un dictionnaire
    #: écrit en dur dans `views.api_provider_download`, une seconde déclaration à tenir à côté de
    #: la classe : ajouter une source y exigeait de penser à une ligne ailleurs.
    download_domains: tuple | None = None

    def __init__(self, api_key: str = ''):
        self.api_key = api_key

    @abstractmethod
    def search(self, query: str, asset_type: str, page: int = 1, per_page: int = 20) -> dict:
        """
        Returns:
            {
                'results':  [SearchResult],
                'total':    int,
                'has_more': bool,
                'error':    str | None,   # présent uniquement en cas d'erreur
            }
        """
        ...

    def open_url(self, url: str, timeout: float, headers: dict | None = None):
        """TOUTE requête sortante d'un connecteur passe ici — recherche comme téléchargement — et rend le
        corps, à lire comme un fichier. Le proxy vient de la portée de la source (`proxies_for`), chaque
        redirection est jugée avant d'être suivie (`url_guard.guarded_request`).

        Plus d'`urllib` depuis le 2026-12-25 : il envoie toujours `Connection: close`, et le proxy de
        l'établissement coupe alors une réponse sans taille annoncée avant sa fin — « IncompleteRead »
        sur Openverse à chaque recherche, la même requête entière par `requests`. Une garde le tient
        (`tests_providers.py`).

        L'erreur ne cite JAMAIS l'adresse : elle porte la clé de l'utilisateur chez Pixabay, Jamendo et
        Freesound, et celles de `requests` la recopient."""
        import requests
        from wama.common.external_sources import get, proxies_for
        from wama.common.utils.source_client import SourceUnavailable
        from wama.common.utils.url_guard import guarded_request
        try:
            response = guarded_request('GET', url, timeout=timeout, proxies=proxies_for(self.slug),
                                       headers={'User-Agent': USER_AGENT, **(headers or {})})
        except requests.RequestException as exc:
            raise SourceUnavailable(
                f"{get(self.slug).label} n'a pas répondu ({type(exc).__name__}) — réessayer dans un moment"
            ) from None
        if not response.ok:
            raise SourceUnavailable(f"{get(self.slug).label} a répondu HTTP {response.status_code}")
        return io.BytesIO(response.content)

    def base_url(self) -> str:
        """L'adresse de base de ce connecteur, lue au REGISTRE des sources (sa clé = son slug).

        Plus de constante d'adresse dans les connecteurs depuis le 2026-09-22 : la garde
        `tests_external_sources` refuse toute recopie d'une adresse déclarée."""
        from wama.common.external_sources import base_url
        return base_url(self.slug)

    def download_bytes(self, download_url: str) -> bytes:
        """Télécharge le fichier et retourne ses octets. Override si besoin d'auth.

        L'adresse vient du NAVIGATEUR : elle passe la garde de sortie commune avant tout envoi
        (`url_guard.verifier_url` — bouclage, réseau privé, lien-local refusés), ses redirections
        aussi (`open_url`). Un connecteur à `download_domains = ()` (Openverse) acceptait
        toute adresse, `http://127.0.0.1:…` compris, et en rendait le corps à l'appelant (audit du
        2026-11-06)."""
        from wama.common.utils.url_guard import verifier_url
        verifier_url(download_url)
        with self.open_url(download_url, timeout=60) as r:
            return r.read()

    def notify_import(self, provider_id: str) -> None:
        """Prévenir la banque qu'un de ses résultats vient d'être importé — appelé par
        `views.api_provider_download` une fois l'asset créé.

        Rien par défaut : aucune des banques branchées ne le demande. Certaines l'exigent dans
        leurs conditions (Unsplash : un appel à `download_location` à chaque téléchargement) ;
        leur connecteur surcharge cette méthode. Un échec ici ne défait jamais l'import : la
        vue l'écrit au journal et rend l'asset."""
        return None
