"""VERROU DOUX sur une card partagée en collaboration — E4 (décision de Fabien, 2026-10-03).

*« Verrou doux + trace : "en cours d'édition par X", qui expire tout seul ; une relance est refusée
si la card tourne déjà ; le dernier enregistrement gagne, tracé au journal. »*

Doux : il ne REFUSE rien — il DIT, à celui qui ouvre les réglages ou une page d'édition, qui d'autre
les a ouverts il y a moins de `TTL` secondes : TOUTES les personnes présentes, pas seulement la
première arrivée (2026-12-31, `WAMA_COLLABORATION §6.4`). Rien n'est écrit en base : un verrou qui survivrait à son
porteur (onglet fermé, réseau coupé) serait pire que pas de verrou ; le cache expire seul, et la
page le rafraîchit tant que la modale est ouverte. Le cache est Redis (`settings.CACHES`) : il est
partagé entre les processus du serveur, ce qu'un verrou exige.

La trace (« le dernier enregistrement gagne, TRACÉ ») est au journal des faits (`RunOutcome`) —
le journal de WAMA, pas un second (`mecanismes` : « un journal, pas deux »).
"""
import time

from django.core.cache import cache

from wama.common.utils.cache_entry import one_writer

#: Durée de vie d'une prise, en secondes ; la page la renouvelle à mi-parcours.
TTL = 120


def _key(obj):
    return f'wama:edit-lock:{obj._meta.label}:{obj.pk}'


def _present(obj) -> dict:
    """`{compte: {'name', 'at'}}` de ceux qui l'ont ouvert depuis moins de `TTL` secondes."""
    held, now = cache.get(_key(obj)) or {}, time.time()
    return {pk: one for pk, one in held.items() if isinstance(one, dict) and now - one.get('at', 0) < TTL}


def others(obj, user) -> list:
    """Qui d'AUTRE que `user` l'a ouvert en ce moment, dans l'ordre d'arrivée : `[{'key', 'name'}]` — `key` : la
    clé d'auteur (`edit_authors.author_of`), donc sa couleur sur la page."""
    from wama.common.services.edit_authors import author_of
    me = getattr(user, 'pk', None)
    return [{'key': author_of(pk, ''), 'name': one['name']} for pk, one in _present(obj).items() if pk != me]


def acquire(user, obj) -> dict:
    """Note que `user` l'a ouvert (à renouveler avant `TTL`). Rend `{'held_by_other', 'name', 'people'}` : les
    autres personnes présentes, `name` les nomme toutes."""
    key = _key(obj)
    with one_writer(key, what='personnes sur une page'):
        held = _present(obj)
        held.setdefault(user.pk, {})
        held[user.pk] = {'name': user.get_full_name() or user.username, 'at': time.time()}
        cache.set(key, held, TTL)
    people = others(obj, user)
    return {'held_by_other': bool(people), 'name': ', '.join(one['name'] for one in people), 'people': people}


def release(user, obj) -> None:
    """`user` l'a refermé (jamais un autre à sa place)."""
    key = _key(obj)
    with one_writer(key, what='personnes sur une page'):
        held = _present(obj)
        if held.pop(user.pk, None) is not None:
            cache.set(key, held, TTL) if held else cache.delete(key)


# ── ENREGISTREMENT PRÉPARÉ SUR UN ÉTAT PÉRIMÉ (2026-10-07, marche 1 du conflit, GO de Fabien) ──
# `WAMA_COLLABORATION §2.4` : *« un enregistrement dit sur quelle version il a été préparé ; si
# quelqu'un a enregistré entre-temps, le conflit est montré, jamais écrasé »*. Cette marche-ci le
# DIT (409) au lieu d'écraser en silence ; la marche 2 (2026-12-31, `edit_merge`) réunit alors les deux
# et ne montre que ce qui se touche. Cas vécu qui l'a déclenchée : deux personnes corrigent
# la même transcription, l'enregistrement automatique de l'une renvoie TOUTE la liste des segments
# et efface la correction de l'autre, sans que personne le sache.

def state_token(value) -> str:
    """L'empreinte d'un état ÉDITÉ (liste, dictionnaire, texte) — ce que la page reçoit à
    l'ouverture et renvoie avec chaque enregistrement. L'empreinte de texte des révisions
    (`revisions.text_fingerprint`), sur le JSON trié : deux états égaux ont la même."""
    import json
    from wama.common.services.revisions import text_fingerprint
    return text_fingerprint(json.dumps(value, sort_keys=True, ensure_ascii=False, default=str))


def stale_edit(user, obj, base, current_value, field: str = ''):
    """None si l'enregistrement part de l'état COURANT — ou ne dit pas de quel état il part (page
    ouverte avant que la règle n'existe) ; sinon ce que la réponse 409 dit : qui a ÉCRIT `field` depuis
    (l'historique de la card, `edit_authors.written_since` : être là n'est pas avoir écrit), et l'empreinte
    courante. À appeler sur l'élément VERROUILLÉ en base (`select_for_update`), sans quoi deux
    enregistrements simultanés passent."""
    token = state_token(current_value)
    if not base or base == token:
        return None
    from wama.common.services.edit_authors import written_since
    by = written_since(obj, field, base, user) if field else ''
    return {'conflict': True, 'by': by, 'token': token,
            'reason': (f"cet élément a été modifié depuis votre ouverture, par {by}" if by
                       else "cet élément a été modifié depuis votre ouverture")
                      + " — rechargez pour reprendre la dernière version."}
