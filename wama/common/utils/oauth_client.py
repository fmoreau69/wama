"""La connexion d'un utilisateur à un service qui parle OAuth 2 — UNE mécanique pour tous.

Sortie du gestionnaire de fichiers le 2026-12-24 (décision de Fabien : « l'OAuth commun ») : elle y
servait Google Drive et OneDrive, et la messagerie, l'agenda ou un serveur MCP l'auraient recopiée —
retour du fournisseur compris, qui est la partie où une copie se trompe.

LE GESTE, le même partout : l'utilisateur accorde l'accès dans un onglet du fournisseur (WAMA ne voit
jamais son mot de passe) ; le fournisseur renvoie l'onglet vers WAMA avec un code ; WAMA l'échange
contre un jeton, et le remet à l'app qui l'a demandé, qui le garde CHIFFRÉ.

CE QUI VIT ICI : la demande (code d'autorisation + PKCE), l'attente gardée dans la session, le RETOUR
(`common:oauth_callback`, une seule adresse à déclarer chez un fournisseur pour tous les usages),
l'échange, le renouvellement, la révocation. CE QUI RESTE À L'APP : ce qu'elle demande
(`OAuthAccess`) et ce qu'elle fait du jeton (`register_purpose`).

Le CLIENT OAuth est celui de l'INSTANCE : un administrateur le pose sur la page Sources externes, sous
la forme `identifiant:secret`. Sans lui, l'accès n'est pas proposé (`is_offered`).

⚠ `state` doit désigner une demande ouverte PAR CETTE SESSION : c'est ce qui empêche un tiers de
rattacher SON compte à celui d'un autre. Le secret PKCE et l'état ne quittent jamais le serveur.
"""
from __future__ import annotations

import base64
import hashlib
import json
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

logger = logging.getLogger(__name__)

#: Durée de vie d'une demande d'accès (s) : au-delà, l'onglet du fournisseur ne vaut plus rien.
REQUEST_LIFETIME_S = 20 * 60

_SESSION_KEY = 'oauth_requests'


@dataclass(frozen=True)
class OAuthAccess:
    """Ce qu'une app demande à un fournisseur : chez qui, et pour quoi faire."""

    #: La source externe déclarée : elle porte l'adresse, le proxy et le client de l'instance.
    source: str
    #: `{base}` = adresse de la source au registre (le tenant Microsoft s'y pose :
    #: `https://login.microsoftonline.com/<tenant>`).
    authorize_url: str
    token_url: str
    scope: str
    #: Paramètres ajoutés à la demande (ex. Google : accès hors ligne).
    params: tuple = ()
    #: Adresse de révocation du jeton, quand le fournisseur en a une.
    revoke_url: str = ''

    @property
    def label(self) -> str:
        from wama.common import external_sources
        return external_sources.get(self.source).label

    def url(self, template: str) -> str:
        from wama.common import external_sources
        return template.format(base=external_sources.base_url(self.source))


def client_of(access: OAuthAccess) -> tuple[str, str]:
    """`(identifiant, secret)` du client OAuth de l'instance, ou `('', '')`."""
    from wama.common import external_sources
    client_id, _, client_secret = external_sources.api_key(access.source).strip().partition(':')
    return (client_id, client_secret) if client_id and client_secret else ('', '')


def is_offered(access: OAuthAccess) -> bool:
    """L'instance a-t-elle posé son client ? Sinon rien à proposer à l'utilisateur."""
    return bool(client_of(access)[0])


def _request(method: str, url: str, source: str, **kwargs):
    from wama.common.utils.source_client import declared_request
    return declared_request(method, url, source, **kwargs)


# ── Le jeton : `{access_token, token_type, refresh_token, expiry}`, en JSON ───────────────────
# La forme de la bibliothèque OAuth de Go : rclone, le premier à s'en servir, la lit telle quelle.

def _token(data: dict) -> str:
    expiry = datetime.now(timezone.utc) + timedelta(seconds=int(data.get('expires_in') or 3600))
    return json.dumps({'access_token': data.get('access_token', ''),
                       'token_type': data.get('token_type') or 'Bearer',
                       'refresh_token': data.get('refresh_token', ''),
                       'expiry': expiry.strftime('%Y-%m-%dT%H:%M:%SZ')})


def _refresh_part(token: str) -> str:
    try:
        return json.loads(token).get('refresh_token', '')
    except (ValueError, TypeError, AttributeError):
        return ''


def exchange(access: OAuthAccess, code: str, verifier: str, redirect_uri: str):
    """`(jeton | None, erreur)` — échange le code reçu au retour contre un jeton."""
    client_id, client_secret = client_of(access)
    try:
        r = _request('POST', access.url(access.token_url), access.source, data={
            'grant_type': 'authorization_code', 'code': code, 'redirect_uri': redirect_uri,
            'client_id': client_id, 'client_secret': client_secret, 'code_verifier': verifier})
        data = r.json()
    except Exception as e:
        return None, f'{access.label} ne répond pas : {e}'
    if not r.ok or not data.get('access_token') or not data.get('refresh_token'):
        reason = data.get('error_description') or data.get('error') or r.status_code
        return None, f"{access.label} a refusé l'échange ({reason})."
    return _token(data), None


def refresh(access: OAuthAccess, token: str) -> str | None:
    """Un jeton renouvelé, ou None. À garder à la place de l'ancien : certains fournisseurs en
    changent à chaque renouvellement."""
    kept = _refresh_part(token)
    client_id, client_secret = client_of(access)
    if not (kept and client_id):
        return None
    try:
        r = _request('POST', access.url(access.token_url), access.source, data={
            'grant_type': 'refresh_token', 'refresh_token': kept,
            'client_id': client_id, 'client_secret': client_secret})
        data = r.json() if r.ok else {}
    except Exception as e:
        logger.info('[oauth] renouvellement du jeton %s impossible : %s', access.source, e)
        return None
    if not data.get('access_token'):
        return None
    data.setdefault('refresh_token', kept)      # Google ne le renvoie pas : on garde l'ancien
    return _token(data)


def revoke(access: OAuthAccess, token: str) -> bool:
    """Révoque le jeton chez le fournisseur qui le permet (Google). Microsoft n'a pas de révocation
    par jeton : l'accès se retire depuis le compte (applications autorisées)."""
    kept = _refresh_part(token)
    if not (access.revoke_url and kept):
        return False
    try:
        return _request('POST', access.revoke_url, access.source, data={'token': kept}).ok
    except Exception as e:
        logger.warning('[oauth] révocation impossible (%s) : %s', access.source, e)
        return False


def read_json(access: OAuthAccess, token: str, url: str) -> dict:
    """Une lecture au nom de l'utilisateur ({} si le fournisseur ne répond pas, ou refuse)."""
    try:
        bearer = json.loads(token)['access_token']
        r = _request('GET', url, access.source, headers={'Authorization': f'Bearer {bearer}'})
        return r.json() if r.ok else {}
    except Exception as e:
        logger.info('[oauth] %s illisible : %s', access.source, e)
        return {}


# ── À QUOI sert un accès : l'app le déclare, le retour commun la rappelle ─────────────────────

@dataclass(frozen=True)
class Purpose:
    #: `access_of(target)` → l'`OAuthAccess` d'une cible (« drive »), None si elle n'existe pas.
    access_of: Callable
    #: `granted(request, target, token, name)` → `(corps JSON, statut)`. Un statut autre que 200 fait
    #: RÉVOQUER le jeton : un accès dont l'app n'a rien fait ne reste pas ouvert.
    granted: Callable


_PURPOSES: dict[str, Purpose] = {}


def register_purpose(key: str, *, access_of: Callable, granted: Callable) -> None:
    """Déclare un usage — au `ready()` de l'app qui s'en sert. Idempotent."""
    _PURPOSES[key] = Purpose(access_of, granted)


# ── La demande, son attente, son retour ──────────────────────────────────────────────────────

def redirect_uri(request) -> str:
    """L'adresse de RETOUR à déclarer chez le fournisseur : celle de l'instance quand elle est posée
    (`WAMA_PUBLIC_URL` — derrière un relais, l'adresse vue par Django peut différer), sinon celle de
    la requête."""
    from django.conf import settings
    from django.urls import reverse
    path = reverse('common:oauth_callback')
    base = (getattr(settings, 'WAMA_PUBLIC_URL', '') or '').strip().rstrip('/')
    return f'{base}{path}' if base else request.build_absolute_uri(path)


def _requests(request) -> dict:
    """Les demandes de cette session, les expirées retirées."""
    now = time.time()
    return {k: v for k, v in request.session.get(_SESSION_KEY, {}).items()
            if now - v['started'] < REQUEST_LIFETIME_S}


def start(request, purpose: str, target: str, name: str = ''):
    """`({flow_id, login_url} | None, erreur)` — la page du fournisseur à ouvrir, et l'identifiant à
    interroger (`outcome`). `name` : le nom que l'utilisateur donne à ce qu'il connecte."""
    access = _PURPOSES[purpose].access_of(target)
    if access is None:
        return None, 'Ce service ne se connecte pas par le navigateur.'
    client_id, _ = client_of(access)
    if not client_id:
        return None, (f"{access.label} n'est pas configuré sur ce serveur : un administrateur doit "
                      "poser le client OAuth sur la page Sources externes.")
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
    back = redirect_uri(request)
    pending = _requests(request)
    pending[state] = {'purpose': purpose, 'target': target, 'name': name, 'verifier': verifier,
                      'redirect_uri': back, 'started': time.time()}
    request.session[_SESSION_KEY] = pending
    query = {'client_id': client_id, 'response_type': 'code', 'redirect_uri': back,
             'scope': access.scope, 'state': state, 'code_challenge': challenge,
             'code_challenge_method': 'S256', **dict(access.params)}
    return {'flow_id': state,
            'login_url': access.url(access.authorize_url) + '?' + urlencode(query)}, None


def complete(request):
    """Le RETOUR du fournisseur : `(corps, statut)`, ou None si `state` n'est pas une demande de cette
    session, encore ouverte. L'issue est rangée pour la fenêtre de WAMA qui attend (`outcome`)."""
    pending = _requests(request)
    asked = pending.get(request.GET.get('state', ''))
    if not asked or 'result' in asked:
        return None
    body, status = _granted(request, asked)
    asked['result'] = {'body': body, 'status': status}
    request.session[_SESSION_KEY] = pending
    return body, status


def _granted(request, asked: dict):
    if request.GET.get('error') or not request.GET.get('code'):
        return {'error': "L'accès n'a pas été accordé."}, 400
    purpose = _PURPOSES[asked['purpose']]
    access = purpose.access_of(asked['target'])
    token, error = exchange(access, request.GET['code'], asked['verifier'], asked['redirect_uri'])
    if not token:
        return {'error': error}, 400
    status = None
    try:
        body, status = purpose.granted(request, asked['target'], token, asked['name'])
        return body, status
    finally:
        if status != 200:                       # refus de l'app, ou panne : aucun accès orphelin
            revoke(access, token)


def outcome(request, flow_id: str):
    """`(corps, statut)` de la demande `flow_id`, ou None si ce n'en est pas une de cette session.
    `{'status': 'pending'}` tant que l'accès n'est pas accordé ; une issue ne se lit qu'une fois."""
    known = request.session.get(_SESSION_KEY, {})
    asked = known.get(flow_id)
    if asked is None:
        return None
    if 'result' in asked:
        answer = asked['result']['body'], asked['result']['status']
    elif time.time() - asked['started'] > REQUEST_LIFETIME_S:
        answer = {'error': 'Délai dépassé — recommencez la connexion.'}, 410
    else:
        return {'status': 'pending'}, 200
    known.pop(flow_id)
    request.session[_SESSION_KEY] = known
    return answer
