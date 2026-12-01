"""
Garde des URL SORTANTES — WAMA ne doit pas devenir une sonde vers son propre réseau.

POURQUOI. Plusieurs chemins font TÉLÉCHARGER le serveur à la demande d'un utilisateur : import
par URL de la card d'entrée, fichier de lot contenant des URL, ingest déclaratif (`WAMA_INGEST`).
Aucun ne validait la cible (relevé le 2026-08-22) : ni schéma, ni liste blanche, ni blocage des
adresses privées. Une URL comme `http://10.0.0.5/`, `http://localhost:8001/` (le service TTS) ou
`http://169.254.169.254/` (métadonnées d'instance) faisait donc interroger l'intérieur du réseau
UGE PAR le serveur, avec ses droits réseau à lui. C'est une SSRF, et elle ne demande aucun
fichier malveillant — juste un champ de saisie.

Vaut pour les comptes AUTHENTIFIÉS aussi : ce n'est pas une question d'ouverture au public mais
de surface de sortie. D'où une garde commune, appelée aux points d'entrée, plutôt qu'un contrôle
par app qui manquerait le prochain appelant.

CE QUE LA GARDE COUVRE, ET CE QU'ELLE NE COUVRE PAS.
  ✓ schéma autre que http/https (file://, gopher://, ftp://…) ;
  ✓ identifiants dans l'URL (`http://user:pass@…`) — exfiltration d'identifiants par redirection ;
  ✓ hôte résolvant vers une adresse PRIVÉE, de bouclage, lien-local, réservée ou multicast —
    en IPv4 comme en IPv6, y compris les formes littérales (`http://[::1]/`, `http://0177.0.0.1/`
    que `ipaddress` normalise) ;
  ✗ **rebinding DNS** : entre la résolution ici et la connexion réelle, un DNS hostile peut
    changer sa réponse. S'en prémunir exige d'épingler l'IP résolue jusqu'à la socket (adaptateur
    HTTP dédié), ce que `yt_dlp` ne permet pas simplement. La garde arrête l'attaque directe et
    évidente, pas un adversaire déterminé — le dire ici plutôt que laisser croire à une immunité ;
  ✓ **redirections** : une cible publique peut rediriger vers une adresse interne. Un appelant
    qui suit des redirections passe par `guarded_request`, qui juge chaque saut AVANT de
    l'envoyer (2026-11-06 ; `verifier_redirections`, qui relisait l'historique d'une réponse déjà
    obtenue — la requête interne était partie —, est retiré : `REMOVAL_LEDGER R223`), et un saut
    qui change d'hôte n'emporte pas les identifiants (2026-11-27) ;
  ✓ **une cible interne PAR NATURE** (dossier distant du gestionnaire : NAS, nuage du labo) :
    `allow_private=True` admet le réseau privé et lui seul — bouclage, lien-local et réservé
    restent refusés (2026-11-27). `check_host` juge un hôte qui n'est pas une URL (partage réseau).

Un environnement de dev peut avoir besoin de cibles locales : `WAMA_URL_GUARD_ALLOW_PRIVATE=1`
lève le blocage des adresses privées. Jamais en production.
"""
from __future__ import annotations

import ipaddress
import os
import socket
from urllib.parse import urlparse

SCHEMAS_AUTORISES = ('http', 'https')


class UrlRefusee(ValueError):
    """URL rejetée par la garde de sortie. Message destiné à l'utilisateur."""


def _autorise_prive() -> bool:
    return os.environ.get('WAMA_URL_GUARD_ALLOW_PRIVATE', '') in ('1', 'true', 'True')


def _own_addresses() -> set:
    """Les adresses du SERVEUR WAMA lui-même : celles de ses interfaces, et la passerelle par défaut
    — sous WSL, c'est la machine Windows qui le porte et ses propres services (2026-12-01). Lues à
    chaque jugement : une adresse obtenue par DHCP change sans prévenir. Une lecture qui échoue
    rend un ensemble vide, et le reste de la garde juge seul."""
    found = set()
    try:
        import psutil
        found |= {a.address.split('%')[0] for addrs in psutil.net_if_addrs().values()
                  for a in addrs if a.family in (socket.AF_INET, socket.AF_INET6)}
    except Exception:
        pass
    try:
        with open('/proc/net/route', encoding='ascii') as routes:
            for line in routes.readlines()[1:]:
                fields = line.split()
                if len(fields) > 2 and fields[1] == '00000000' and fields[2] != '00000000':
                    found.add(socket.inet_ntoa(bytes.fromhex(fields[2])[::-1]))
    except (OSError, ValueError):
        pass
    return found


def _adresse_interdite(ip: str, allow_private: bool = False) -> str:
    """Motif de refus d'une IP, ou '' si elle est acceptable.

    `allow_private` : le réseau PRIVÉ (RFC 1918, IPv6 locale unique) est admis — c'est le cas
    d'une cible qu'on vise PAR NATURE sur le réseau interne (un NAS, un nuage du labo : les
    dossiers distants du gestionnaire, 2026-11-27). Le bouclage (le serveur lui-même et ses
    services), le lien-local (dont les métadonnées d'instance, 169.254.169.254) et le réservé
    restent refusés : ce n'est jamais un dossier qu'un membre connecte. D'où l'ordre des tests —
    `is_private` est VRAI aussi pour le bouclage et le lien-local, il se juge en dernier. Les
    adresses du serveur lui-même (`_own_addresses`) restent refusées aussi : le réseau privé admis
    est celui des AUTRES machines.
    """
    try:
        adr = ipaddress.ip_address(ip)
    except ValueError:
        return ''                                   # pas une IP littérale : rien à dire ici
    # Une IPv4 écrite en IPv6 (`::ffff:127.0.0.1`) se juge sur l'IPv4 qu'elle désigne.
    adr = getattr(adr, 'ipv4_mapped', None) or adr
    if adr.is_loopback:
        return 'adresse de bouclage'
    if adr.is_link_local:
        return 'adresse lien-local'
    if adr.is_reserved or adr.is_multicast or adr.is_unspecified:
        return 'adresse réservée'
    if adr.is_private and not allow_private:
        return 'adresse privée (réseau interne)'
    if allow_private and str(adr) in _own_addresses():
        return 'adresse du serveur WAMA lui-même'
    return ''


def check_host(host: str, *, allow_private: bool = False) -> None:
    """Juge un HÔTE sortant (nom ou adresse) ; lève `UrlRefusee`. La moitié « réseau » de
    `verifier_url`, pour une cible qui n'est pas une URL (un partage réseau : `serveur`)."""
    host = (host or '').strip().strip('[]')
    if not host:
        raise UrlRefusee("Cible sans nom d'hôte.")
    if _autorise_prive():
        return
    # Hôte littéral (10.0.0.5, ::1) : refus immédiat, sans résolution.
    motif = _adresse_interdite(host, allow_private)
    if motif:
        raise UrlRefusee(f"Cible interdite ({motif}) : {host}")
    # Nom d'hôte : refuser si UNE de ses adresses est interdite. Un nom peut en résoudre
    # plusieurs (A + AAAA) et il suffit d'une pour que la cible soit atteignable.
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError as e:
        raise UrlRefusee(f"Hôte introuvable : {host} ({getattr(e, 'strerror', None) or e})")
    for _famille, *_reste, adresse in infos:
        motif = _adresse_interdite(adresse[0], allow_private)
        if motif:
            raise UrlRefusee(f"Cible interdite ({motif}) : {host} → {adresse[0]}")


def verifier_url(url: str, *, allow_private: bool = False) -> str:
    """Valide une URL sortante. Rend l'URL normalisée, ou lève `UrlRefusee`.

    À appeler AVANT toute requête réseau déclenchée par une saisie utilisateur.
    `allow_private` : voir `_adresse_interdite` — le réseau privé admis, jamais le bouclage.
    """
    brut = (url or '').strip()
    if not brut:
        raise UrlRefusee("URL vide.")

    decoupe = urlparse(brut)
    if decoupe.scheme.lower() not in SCHEMAS_AUTORISES:
        raise UrlRefusee(
            f"Schéma « {decoupe.scheme or '?'} » refusé — seuls http et https sont acceptés.")
    if decoupe.username or decoupe.password:
        raise UrlRefusee("Les identifiants dans l'URL ne sont pas acceptés.")
    hote = decoupe.hostname
    if not hote:
        raise UrlRefusee("URL sans nom d'hôte.")
    check_host(hote, allow_private=allow_private)
    return brut


#: Sauts de redirection suivis au plus par `guarded_request`.
MAX_REDIRECTS = 5


def _without_credentials(kwargs: dict) -> dict:
    """Les arguments d'une requête, sans ce qui identifie l'appelant auprès de l'hôte QUITTÉ :
    `auth` et l'en-tête `Authorization`. `requests` les retire lui-même quand une redirection
    change d'hôte (`rebuild_auth`) ; `guarded_request` suivant les sauts à sa place, il doit le
    faire aussi — sinon un serveur redirige, et le mot de passe d'application part chez un autre."""
    kwargs = {k: v for k, v in kwargs.items() if k != 'auth'}
    headers = kwargs.get('headers')
    if headers:
        kwargs['headers'] = {k: v for k, v in headers.items() if k.lower() != 'authorization'}
    return kwargs


def guarded_request(method: str, url: str, *, allow_private: bool = False, **kwargs):
    """Une requête `requests` dont CHAQUE saut est jugé AVANT d'être envoyé (2026-11-06, audit de
    sécurité). `verifier_redirections` relisait l'historique d'une réponse déjà obtenue : la
    requête vers l'adresse interne était PARTIE — SSRF aveugle, mais réelle contre tout service
    interne qui agit en GET. Ici les redirections ne sont jamais suivies par `requests`
    (`allow_redirects=False`) : on lit `Location`, on juge, puis on envoie. Un saut qui change
    d'hôte n'emporte pas les identifiants (`_without_credentials`).

    Rend la réponse finale (mêmes arguments que `requests.request`, `stream` compris) ; lève
    `UrlRefusee` sur un saut interdit ou au-delà de `MAX_REDIRECTS`. `allow_private` : voir
    `_adresse_interdite`, appliqué à chaque saut."""
    import requests
    from urllib.parse import urljoin
    kwargs.pop('allow_redirects', None)
    method = method.upper()
    current = verifier_url(url, allow_private=allow_private)
    for _hop in range(MAX_REDIRECTS + 1):
        send = requests.head if method == 'HEAD' else requests.get if method == 'GET' else (
            lambda u, **kw: requests.request(method, u, **kw))
        response = send(current, allow_redirects=False, **kwargs)
        if not getattr(response, 'is_redirect', False):
            return response
        target = urljoin(current, response.headers.get('Location', ''))
        response.close()
        target = verifier_url(target, allow_private=allow_private)
        if urlparse(target).hostname != urlparse(current).hostname:
            kwargs = _without_credentials(kwargs)
        current = target
        if response.status_code == 303 and method != 'HEAD':
            method = 'GET'
    raise UrlRefusee(f"Trop de redirections (plus de {MAX_REDIRECTS}) : {url}")
