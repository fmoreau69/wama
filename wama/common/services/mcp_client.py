"""
Client MCP du moteur de l'assistant — la surface « wama-dev » vue DEPUIS l'assistant
(ROADMAP §8d Phase 3, étape 5, moitié « outils de dev » ; demande de Fabien du 2026-09-22 :
« améliorer WAMA depuis l'assistant, sans forcément passer par Claude, uniquement pour les
rôles admin et dev »).

POURQUOI UN CLIENT, ET PAS UN IMPORT. Les outils de développement (rôles wama-dev-ai, bac à
sable d'apps) vivent dans un process SÉPARÉ — `dev_tools.py`, servi par
`run_mcp_server --surface dev` — et la règle §16 les tient HORS du process de prod. L'assistant,
lui, tourne dans le process de prod. Pour qu'un développeur puisse lui demander « propose la glu
du reader dans une jumelle » avec un modèle LOCAL, l'assistant devient CLIENT MCP de cette
surface : il RELAIE, il ne charge rien. La porte reste celle du serveur dev — droits vérifiés à
chaque appel (`is_developer`), arguments admis déclarés par rôle, sandbox sur jumelles seulement,
propositions écrites dans `wama-dev-ai/outputs/` et JAMAIS appliquées.

CE QUE CE MODULE NE FAIT PAS : décider qui est développeur (le prédicat `is_developer` n'est
appelé ici que pour ne pas ouvrir une connexion inutile — le serveur REVÉRIFIE) ; exécuter quoi
que ce soit en local ; importer `dev_tools` (§16, gardé par `tests_mcp_client`).

FAIL-SAFE : serveur absent ou injoignable → aucun outil de dev annoncé, l'assistant répond quand
même (un assistant muet parce qu'un service optionnel dort serait le pire défaut). Une session
par opération : le moteur est sans état et un tour dure des secondes ; la LISTE est gardée
quelques instants par process pour ne pas payer une connexion à chaque tour.

Identité : le jeton d'API DRF du compte — le même que `/api/v1/` et que tout client MCP
(`mcp_server.user_for_token`). Créé à la demande s'il n'existe pas encore, comme le fait la page
de profil.
"""
from __future__ import annotations

import json
import logging
import time

logger = logging.getLogger(__name__)

#: Préfixe des outils de la surface dev (`dev_tools.DEV_TOOLS`) — c'est à lui que la boucle de
#: l'assistant reconnaît un appel à relayer plutôt qu'à passer à `execute_tool`.
DEV_TOOL_PREFIX = 'dev_'
#: Délai de connexion : un serveur dev absent doit coûter au plus ce temps-là, une fois par cache.
CONNECT_TIMEOUT_S = 5
#: Durée de garde de la liste d'outils par compte (secondes) — elle ne change qu'au déploiement.
LIST_CACHE_S = 60

_list_cache: dict = {}   # user.pk → (expiration monotonic, liste)
#: Comptes développeurs dont la DERNIÈRE lecture de la surface a échoué (2026-11-07). Le repli
#: muet laissait le tour sans ses outils de dev, et un `dev_run_role` émis quand même revenait
#: « Outil inconnu » de la porte commune : mesuré dans un fil d'intégration d'ACE-Step, pendant
#: le démarrage de la surface relancée avec WAMA, le modèle s'est rabattu sur sept appels à
#: Claude Code. Le tour le DIT désormais, au prompt et au résultat de l'appel.
_unreachable: set = set()

#: Ligne du prompt d'outils quand la surface ne répond pas — même langue que `tools_block`.
UNREACHABLE_NOTICE = (
    "Development tools: the development surface is UNREACHABLE right now (it may be restarting "
    "with WAMA). The dev_* tools are unavailable this turn: tell the user so and suggest retrying "
    "in a minute; do not emulate them with other tools.")
#: Résultat d'un appel `dev_*` émis pendant que la surface ne répond pas.
UNREACHABLE_REFUSAL = ("surface de développement injoignable (elle redémarre peut-être avec "
                       "WAMA) : les outils dev_* sont indisponibles pour ce tour — dis-le à "
                       "l'utilisateur et propose de réessayer dans une minute.")


def is_dev_tool(name: str) -> bool:
    return bool(name) and str(name).startswith(DEV_TOOL_PREFIX)


def surface_url(surface: str) -> str:
    """Adresse de l'endpoint MCP d'une surface (`mcp_server.SURFACE_WAMA` / `SURFACE_DEV`) — le
    registre des sources externes fait foi, l'adresse même où le serveur écoute
    (`mcp_server.http_address`). Lue aussi par l'abonnement Claude Code, qui reçoit la surface
    `wama` (`claude_code.prepare`, 2026-10-23)."""
    from wama.common.external_sources import base_url
    from wama.common.services.mcp_server import _ADDRESS_SOURCE, MCP_PATH
    return base_url(_ADDRESS_SOURCE[surface]).rstrip('/') + MCP_PATH


def dev_surface_url() -> str:
    """Adresse de l'endpoint MCP de la surface dev."""
    from wama.common.services.mcp_server import SURFACE_DEV
    return surface_url(SURFACE_DEV)


def api_key(user) -> str:
    """Le jeton d'API WAMA du compte — l'identité de tout client MCP (`mcp_server.user_for_token`),
    créé à la demande comme le fait la page de profil."""
    from rest_framework.authtoken.models import Token
    return Token.objects.get_or_create(user=user)[0].key


def _run(user, action, surface: str = ''):
    """Exécute `action(session)` dans une session MCP ouverte pour `user` — synchrone pour
    l'appelant (le moteur tourne dans une vue Django). Point d'injection des tests, qui y
    branchent une session en mémoire sur le vrai serveur de la surface dev.

    ⚠ L'ORM (jeton) est lu AVANT la boucle asyncio : Django refuse l'ORM en contexte async.
    `surface` : celle du serveur visée (défaut : la surface dev, le seul usage de l'assistant)."""
    import anyio

    key = api_key(user)
    url = surface_url(surface) if surface else dev_surface_url()

    async def main():
        import httpx
        from mcp import ClientSession
        from mcp.client.streamable_http import streamablehttp_client

        # ⚠ Client HTTP SANS l'environnement (`trust_env=False`) : la surface dev est une source
        # LOCALE (`external_sources`, scope LOCAL), et le client par défaut du SDK lit les
        # variables de proxy — mesuré le 2026-09-22 : le proxy de l'université répondait 503 à
        # `127.0.0.1:8771` et l'assistant concluait « aucun outil de dev ». Même geste que le
        # `trust_env=False` des appels Ollama (`llm_utils`) — c'est l'équivalent httpx de
        # `proxies_for()` pour un service local.
        def local_client(headers=None, timeout=None, auth=None):
            return httpx.AsyncClient(headers=headers, timeout=timeout, auth=auth,
                                     trust_env=False, follow_redirects=True)

        async with streamablehttp_client(url, headers={'Authorization': f'Bearer {key}'},
                                         timeout=CONNECT_TIMEOUT_S,
                                         httpx_client_factory=local_client) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                return await action(session)

    return anyio.run(main)


def dev_tools_for(user) -> list:
    """Outils de développement que l'assistant peut ANNONCER à `user` :
    `[{'name', 'description', 'args', 'sub_agent'}]` — vide pour qui n'est pas développeur et ne reçoit aucune
    app à modifier (`app_access.develops_by_share`), ou sans serveur dev.

    La description est le docstring complet de l'outil, sur une ligne : c'est elle qui dit au
    modèle les actions et arguments admis (`create app=…`, `role : librarian (dist | repo)…`).
    `sub_agent` : la surface dit l'outil ouvert à un sous-agent (une LECTURE, sa marque
    `tool_effect` publiée en `_meta` — T3, 2026-12-01) ; le moteur ne l'annonce qu'à ce prix."""
    from wama.accounts.app_access import develops_by_share
    from wama.accounts.permissions import is_developer
    from wama.tool_api import SUB_AGENT_META

    if user is None or not (is_developer(user) or develops_by_share(user)):
        return []
    now = time.monotonic()
    cached = _list_cache.get(user.pk)
    if cached and cached[0] > now:
        return cached[1]

    async def action(session):
        return (await session.list_tools()).tools

    try:
        tools = [{'name': t.name,
                  'description': ' '.join((t.description or '').split()),
                  'args': list(((t.inputSchema or {}).get('properties') or {}).keys()),
                  'read_only': bool(getattr(t.annotations, 'readOnlyHint', None)),
                  'sub_agent': bool((t.meta or {}).get(SUB_AGENT_META))}
                 for t in _run(user, action)]
        _unreachable.discard(user.pk)
    except Exception:
        logger.debug("[mcp_client] surface dev injoignable à %s — aucun outil de développement "
                     "annoncé", dev_surface_url(), exc_info=True)
        tools = []
        _unreachable.add(user.pk)
    _list_cache[user.pk] = (now + LIST_CACHE_S, tools)
    return tools


def dev_surface_unreachable(user) -> bool:
    """Le compte est développeur et la surface n'a pas répondu à sa dernière lecture
    (`dev_tools_for`) : ses outils ne sont pas annoncés, et le tour doit le dire."""
    return getattr(user, 'pk', None) in _unreachable


def tools_block(tools: list, unreachable: bool = False) -> str:
    """Bloc de prompt des outils de dev — MÊME ligne d'index que ceux de WAMA (`tool_api.index_line`, le
    mode d'emploi entier par `describe_tools`), précédé de ce qu'un modèle doit savoir de cette surface.
    Sans outils, la ligne qui dit la surface injoignable — jamais un silence pour un développeur."""
    if not tools:
        return f'\n{UNREACHABLE_NOTICE}' if unreachable else ''
    lines = [
        '',
        "Development tools (they run in the separate development surface; for a user who is not a developer, "
        "they only reach the apps shared with them for modification or collaboration): a role writes a PROPOSAL awaiting human validation and never applies it; the "
        "sandbox only touches twin apps (<app>_NN), never the original app. Launches are "
        "background jobs: report the job id and answer NOW — do not poll them in the same turn; "
        "their end is announced in this thread by itself. dev_job_status only when the user asks "
        "where a job stands; read proposals with dev_read_output and say what the developer "
        "should check.",
    ]
    from wama.tool_api import index_line
    lines += [index_line(t['name'], t.get('args'), t.get('description', '')) for t in tools]
    return '\n'.join(lines)


def call_dev_tool(user, name: str, arguments) -> dict:
    """Relaie UN appel d'outil de dev à la surface, et rend son résultat comme `execute_tool`
    (un dict ; une erreur porte `error`). Jamais d'exception : une surface qui tombe en cours
    de tour devient un résultat d'outil lisible par le modèle.

    Un outil qui AGIT (Claude Code, un rôle) transmet ce que le modèle lui écrit : un tour qui a lu un élément
    protégé ne l'emploie pas librement (`protected_reading.kept_inside`)."""
    if not any(tool['name'] == name and tool.get('read_only') for tool in dev_tools_for(user)):
        from wama.common.services.protected_reading import kept_inside
        if (answer := kept_inside(name)) is not None:
            return answer

    async def action(session):
        return await session.call_tool(name, dict(arguments or {}))

    try:
        result = _run(user, action)
    except Exception as e:
        return {'error': f"Surface de développement injoignable ({dev_surface_url()}) : {e}"}
    return result_dict(result)


def result_dict(result) -> dict:
    """Un résultat d'appel MCP comme `execute_tool` le rend. Une image ou un son n'entre pas au
    résultat d'outil : sa présence est DITE, pour que le modèle ne prétende pas l'avoir vue."""
    if getattr(result, 'structuredContent', None) is not None and not result.isError:
        return result.structuredContent
    text = ''.join(getattr(c, 'text', '') or '' for c in (result.content or []))
    media = [c.mimeType for c in (result.content or []) if getattr(c, 'data', None)]
    if media:
        return {'result': text, 'not_shown': f"{', '.join(media)} : reçu, mais non montré au modèle"}
    try:
        parsed = json.loads(text)
        if result.isError and not (isinstance(parsed, dict) and parsed.get('error')):
            return {'error': text}
        return parsed if isinstance(parsed, dict) else {'result': parsed}
    except ValueError:
        return {'error': text or 'erreur inconnue'} if result.isError else {'result': text}


def surface_tool_names(user, surface: str) -> list:
    """Les noms des outils qu'une surface du serveur ANNONCE à `user`, lus par le protocole MCP
    lui-même (session HTTP, son jeton d'API) — ce que voit tout client, Claude Code compris. Pour
    la MESURE (`llm_gateway_check --provider claude_code`, 2026-10-23) ; lève si la surface est
    injoignable."""
    async def action(session):
        return (await session.list_tools()).tools

    return sorted(t.name for t in _run(user, action, surface))
