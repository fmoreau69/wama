"""
Des réglages envoyés DANS L'ORDRE se rangent dans l'ordre (2026-12-27).

Un volet envoie tous ses réglages à chaque geste, un envoi après l'autre (`WamaApp.sendLine`). Quand on quitte la
page, le dernier part sans attendre la réponse du précédent : derrière un serveur lent les deux se croisent, et
l'ancien, arrivé après, remettait la valeur d'avant. Chaque envoi porte donc son RANG dans la page ; le serveur
écarte celui qu'un plus récent a déjà dépassé.
"""
from __future__ import annotations

import re
from functools import wraps

#: L'en-tête d'un envoi : `<page>.<rang>` — la page est un nom tiré à son chargement, le rang croît.
HEADER = 'X-Wama-Order'
_STAMP = re.compile(r'([a-z0-9]{8,40})\.(\d{1,9})')
#: Combien de temps un rang se retient : bien plus qu'un envoi en route.
KEPT_S = 600
#: Le temps que l'envoi suivant attend celui qui s'écrit encore.
WAIT_S, HOLD_S = 10, 30


def page_of(request) -> str:
    """La page OUVERTE d'où part un envoi rangé (`<page>` de l'en-tête) ; '' pour un envoi sans rang."""
    stamp = _STAMP.fullmatch(request.headers.get(HEADER, ''))
    return stamp.group(1) if stamp else ''


def in_order(view):
    """La vue d'enregistrement `view`, un envoi à la fois par page et par adresse, jamais un ancien après un
    plus récent. Un envoi sans rang (une modale, l'assistant, un script) passe tel quel."""
    from django.core.cache import cache
    from django.http import JsonResponse

    from wama.common.utils.cache_entry import one_writer

    @wraps(view)
    def ordered(request, *args, **kwargs):
        stamp = _STAMP.fullmatch(request.headers.get(HEADER, ''))
        if stamp is None:
            return view(request, *args, **kwargs)
        page, rank = stamp.group(1), int(stamp.group(2))
        key = f'settings_order:{getattr(request.user, "pk", None)}:{page}:{request.path}'
        with one_writer(key, wait_s=WAIT_S, hold_s=HOLD_S, what='réglages'):
            if (cache.get(key) or 0) > rank:
                return JsonResponse({'success': True, 'superseded': True})
            response = view(request, *args, **kwargs)
            if response.status_code < 400:       # refusé, il n'a rien écrit : l'ancien garde sa valeur
                cache.set(key, max(rank, cache.get(key) or 0), KEPT_S)     # le verrou a pu ne pas venir
            return response
    return ordered
