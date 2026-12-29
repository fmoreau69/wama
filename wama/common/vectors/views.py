"""API de la RECHERCHE : ce qu'une requête cherche en plus d'elle-même (sa traduction), et la recherche de la
file par CONTENU — `WAMA_MEMORY.md §7sexies`."""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.http import require_POST

#: Fenêtre pendant laquelle une indexation déjà demandée par une recherche n'est pas redemandée :
#: une frappe au clavier en émet plusieurs, une seule tâche suffit.
QUEUED_LOCK = 'common.index_media.queued'
QUEUED_LOCK_SECONDS = 120


def _payload(request) -> dict:
    import json
    try:
        payload = json.loads(request.body or b'{}')
    except (TypeError, ValueError):
        payload = {}
    return payload if isinstance(payload, dict) else {}


@login_required
@require_POST
def api_search_terms(request):
    """POST `{q}` → `{also: [...], unanswered}` : ce que le moteur commun (`common/js/wama-search.js`) cherche en plus de ce
    qui est tapé — sa traduction par le service commun, pour le compte (`search_terms.also_searched`). `unanswered` :
    le service n'a pas répondu, la page ne retient rien et redemandera."""
    from wama.common.utils.search_terms import also_searched
    also = also_searched(str(_payload(request).get('q') or ''), request.user)
    return JsonResponse({'also': also or [], 'unanswered': also is None})


@login_required
@require_POST
def api_queue_content_search(request):
    """CHERCHER PAR LE CONTENU dans une file — POST `{q, cards: [{surface, pk}…]}`.

    `cards` = les cards que la page montre (adresse lue sur leur aperçu commun, comme
    l'inspecteur). Rend les éléments dont une image répond à `q` (`media_index.search`, droits de
    lecture du compte appliqués) et, quand certains ne sont pas encore indexés, met leur
    indexation en tâche — le GESTE qui la déclenche (`WAMA_MEMORY §5bis` : jamais de chargement
    de modèle hors d'une action de l'utilisateur ou du lot de nuit)."""
    from django.core.cache import cache

    from wama.common.tasks import index_media_task
    from wama.common.vectors import media_index

    # JSON lu ici et non par `batch_views.read_settings_payload` : celui-ci lit des RÉGLAGES (forme
    # d'un formulaire) et réduit toute liste à son premier élément — `cards` en est une.
    payload = _payload(request)
    cards = [(c.get('surface'), c.get('pk')) for c in (payload.get('cards') or [])
             if isinstance(c, dict)]
    result = media_index.search(request.user, str(payload.get('q') or ''), cards)
    queued = False
    if result['pending'] and cache.add(QUEUED_LOCK, 1, timeout=QUEUED_LOCK_SECONDS):
        index_media_task.delay(addresses=[list(a) for a in result['pending']])
        queued = True
    return JsonResponse({'hits': result['hits'], 'pending': len(result['pending']),
                         'indexed': result['indexed'], 'queued': queued,
                         'searched': result.get('searched', ''),
                         'unavailable': bool(result.get('unavailable'))})
