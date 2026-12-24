"""
Les gestes d'un ADMINISTRATEUR sur les serveurs MCP externes, depuis la page « Sources externes »
(2026-12-24, décision de Fabien : ajout réservé aux administrateurs, par une adresse seulement).
L'adresse et la clé d'un serveur ajouté se changent par les routes de toute source
(`external_source_instance_address`, `external_source_instance_key`). La logique vit dans
`services/mcp_external.py`.

Aucun outil de l'assistant ne fait ces gestes, et c'est voulu : une clé ne passe pas par une
conversation, et en validant lui-même des outils il lèverait la limite qui le tient.
"""
import json
from functools import wraps

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST


def _admin_gesture(view):
    """POST d'un administrateur, corps JSON lu et passé à la vue ; elle rend un dict dont `status` est
    le code de la réponse."""
    @login_required
    @require_POST
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        from wama.accounts.permissions import is_admin_tier
        if not is_admin_tier(request.user):
            return JsonResponse({'error': 'Réservé aux administrateurs'}, status=403)
        try:
            data = json.loads(request.body or b'{}')
        except ValueError:
            data = None
        if not isinstance(data, dict):
            return JsonResponse({'error': 'JSON invalide'}, status=400)
        result = view(request, data, *args, **kwargs)
        return JsonResponse(result, status=result.pop('status', 200))
    return wrapped


@_admin_gesture
def mcp_server_add(request, data):
    """POST `{label, base_url, api_key?}` — ajoute un serveur et lit ses outils."""
    from .services.mcp_external import add_server
    texts = [data.get(name) or '' for name in ('label', 'base_url', 'api_key')]
    if not all(isinstance(text, str) for text in texts):
        return {'error': 'JSON invalide', 'status': 400}
    result = add_server(request.user, *texts)
    return result if result.get('error') else {'success': True, **result}


@_admin_gesture
def mcp_server_tools(request, data, key):
    """POST `{}` — relit les outils d'un serveur ; `{reads: [noms]}` — ceux que l'administrateur valide
    comme de simples lectures (serveur ajouté seulement). Rend les outils tels que la page les montre."""
    from . import external_sources
    from .services import mcp_external

    source = external_sources.find(key)
    if source is None or source.kind != 'mcp':
        return {'error': 'Serveur MCP inconnu', 'status': 404}
    if 'reads' in data:
        names = data['reads']
        if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
            return {'error': 'JSON invalide', 'status': 400}
        result = mcp_external.validate_reads(key, names)
        if result.get('error'):
            return result
        source, report = external_sources.get(key), external_sources.last_report()
        return {'success': True, 'tools': mcp_external.reported_tools(source, report)}
    probed = external_sources.probe_into_report(key)
    return {'success': True, 'sonde': probed,
            'tools': mcp_external.reported_tools(source, {'results': [probed]})}


@_admin_gesture
def mcp_server_remove(request, data, key):
    """POST — retire un serveur AJOUTÉ, avec son adresse et sa clé (un serveur déclaré dans le code ne
    se retire pas ici)."""
    from .services.mcp_external import remove_server
    if not remove_server(key):
        return {'error': 'Aucun serveur ajouté sous ce nom', 'status': 404}
    return {'success': True}
