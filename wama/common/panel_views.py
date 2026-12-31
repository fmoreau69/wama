"""La route du VOLET en briques (2026-10-28, `WAMA_VOLETS §3-ter` étape ②) — la disposition que
chacun donne aux sections du volet d'une page, gardée par compte comme celle d'une surface
(`surface_views.surface_layout`) et validée par la même règle (`surfaces.clean_layout`).

  layout  POST  /common/panel/layout/<page>/     places, piles, épinglage, figé ou non
  opacity POST  /common/bricks/opacity/          l'opacité des briques cadenas fermé, pour tout le compte
  hint    POST  /common/panel/hint/              la bulle du premier passage a été montrée
  palette GET   /common/bricks/palette/<page>/   les briques du registre, et ce que la page peut en
                                                 porter (2026-12-05) — page d'app ou surface
  reset   POST  /common/bricks/layouts/reset/    rétablir UNE page disposée (`page`) ou toutes
                                                 (`all`), depuis la page « Agencements » (marche ⑤)
  propose POST  /common/bricks/layouts/propose/  proposer l'agencement d'une page comme son défaut
  adopt   POST  /common/bricks/layouts/adopt/    choisir un agencement (`pk`) — 2026-12-06, un choix qui suit sa source depuis le 2026-12-08
"""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_POST

from wama.common.utils.settings_order import in_order, page_of

@login_required
@require_GET
def brick_palette(request, page: str):
    """La PALETTE d'une page de briques (`volet.palette`) : lue à son ouverture, disposition
    modifiable — une page figée ne la paie jamais."""
    from wama.common.utils.volet import palette
    found = palette(page, request.user)
    if found is None:
        raise Http404('page inconnue')
    return JsonResponse(found)


@login_required
@require_POST
@in_order
def panel_layout(request, page: str):
    """Garde la disposition du volet de la page `page` pour ce compte : une préférence de
    LECTURE, comme la disposition d'une surface — rien d'autre ne change."""
    from wama.common.utils.volet import PAGE_KEY, keep_sent, layout_home
    home = layout_home(page, request.user) if PAGE_KEY.match(page) else None
    if home is None or home['surface'] is not None:
        raise Http404('page inconnue')
    try:
        # Une disposition qui ne change rien au défaut n'est pas gardée : le compte suit le défaut.
        kept = keep_sent(request.user, home, json.loads(request.body or b'{}'), page_of(request))
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    return JsonResponse({**kept, **(_cards_shown(request.user, page) if kept['ok'] else {})})


def _cards_shown(user, page: str) -> dict:
    """Une disposition de CARDS se rend en CSS, au serveur : la page qui la change reçoit la feuille et l'état
    (`card`) dans la réponse. {} pour toute autre page."""
    from wama.common.utils import card_layout
    if page != card_layout.CARD_PAGE:
        return {}
    state = card_layout.card_state(user)
    return {'card': {**state['config'], 'css': state['css']}}


@login_required
@require_POST
def brick_layouts_reset(request):
    """Rétablir les pages qu'un compte a disposées (2026-12-05, `WAMA_VOLETS §3-ter` marche ⑤) :
    `page` — une page ou une surface, le geste de « Par défaut » —, ou `all` — toutes. Un
    formulaire de la page « Agencements » (Mon atelier), où l'on revient ; ou « Par défaut » du
    bandeau du cadenas quand le défaut est un agencement validé, en JSON."""
    from wama.accounts.middleware import wants_json
    from wama.common.utils.volet import reset_all_layouts, reset_layout
    if request.POST.get('all'):
        reset_all_layouts(request.user)
    elif not reset_layout(request.user, request.POST.get('page', '')):
        raise Http404('page inconnue')
    # « Par défaut » du bandeau du cadenas, vers un agencement validé (`volet.reset_to`) : du JSON,
    # la page se recharge elle-même.
    if wants_json(request):
        return JsonResponse({'ok': True, **_cards_shown(request.user, request.POST.get('page', ''))})
    return redirect('common:page_layouts_catalog')


def _layout_gesture(request, act):
    """UN geste de la page « Agencements » (`page_layouts`) : `act()` rend le message dit à qui l'a
    fait. Un formulaire de la page, où l'on revient avec ce qui s'est passé ; ou le bandeau du
    cadenas d'une page (`wama-page-controls.js`) et les boutons de la page, qui demandent du JSON
    (`Accept`) et restent où ils sont."""
    from django.contrib import messages
    from django.urls import reverse

    from wama.accounts.middleware import wants_json
    from wama.accounts.permissions import refused_app
    from wama.common.services.page_layouts import LayoutRefused
    as_json = wants_json(request)
    # Le même accès que la page et que les gestes d'auteur (`views.registry_gestures`).
    if refused_app(request.user, reverse('common:page_layouts_catalog')):
        return JsonResponse({'error': "La page « Agencements » n'est pas ouverte à ce compte."},
                            status=403)
    try:
        said = act()
    except LayoutRefused as exc:
        if as_json:
            return JsonResponse({'error': str(exc)}, status=exc.status)
        if exc.status == 404:
            raise Http404(str(exc))
        messages.error(request, str(exc))
    else:
        if as_json:
            return JsonResponse({'ok': True, 'message': said})
        messages.success(request, said)
    return redirect('common:page_layouts_catalog')


@login_required
@require_POST
def page_layout_propose(request):
    """« Proposer par défaut » (2026-12-06, `WAMA_VOLETS §3-ter`, décision de Fabien : tout compte
    propose, un administrateur valide) : l'agencement que ce compte a donné à la page `page`, et sa
    promotion est demandée (`page_layouts.propose`)."""
    from wama.common.services.page_layouts import PROPOSED, propose

    def act():
        propose(request.user, request.POST.get('page', ''))
        return PROPOSED
    return _layout_gesture(request, act)


@login_required
@require_POST
def page_layout_adopt(request):
    """« Choisir » l'agencement `pk` (partagé avec ce compte, validé, ou le sien) : sa page le SUIT
    (`page_layouts.adopt`) — décisions de Fabien du 2026-12-06 et du 2026-12-08."""
    from wama.common.services.page_layouts import ADOPTED, adopt

    def act():
        adopt(request.user, request.POST.get('pk'))
        return ADOPTED
    return _layout_gesture(request, act)


@login_required
@require_POST
def brick_keys(request):
    """Les touches qu'un compte donne aux actions d'UNE brique (`WAMA_VOLETS §3-ter`, 2026-11-15) :
    `{brick, keys: {action: [touches]}}` — la surcharge entière de la brique, vide pour tout
    rétablir. Refusée (400) avec ce qui la rend inapplicable ; sinon rend les raccourcis de la
    brique tels qu'ils se lisent désormais."""
    import json

    from wama.common.utils.user_keys import key_settings, save_user_keys
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        payload = None
    if not isinstance(payload, dict):
        return JsonResponse({'ok': False, 'problems': ['requête illisible']}, status=400)
    brick = str(payload.get('brick') or '')
    problems = save_user_keys(request.user, brick, payload.get('keys') or {})
    if problems:
        return JsonResponse({'ok': False, 'problems': problems}, status=400)
    # TOUTES les briques réglables : un conflit se dit sur les deux briques qu'il touche, et une
    # touche changée ici peut en lever un ailleurs.
    bricks = key_settings(request.user)
    return JsonResponse({'ok': True, 'keys': bricks[brick]['keys'], 'rows': bricks[brick]['rows'],
                         'bricks': bricks})


@login_required
@require_POST
def overlay_layers(request):
    """Les COUCHES de surcouche qu'un compte montre ou cache (2026-12-19, `utils/overlay_layers.py`) :
    `{layers: {couche: vrai | faux | null}}`, fondu dans son choix (null : le défaut de la couche) ;
    avec `family` (une famille d'objets, 2026-12-26), le choix ne vaut que pour elle (null : le choix
    de la couche). Refusé (400) avec ce qui le rend inapplicable ; sinon rend le choix résolu."""
    import json

    from wama.common.utils.overlay_layers import (resolve, save_user_layers, user_family_layers,
                                                  user_layers)
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        payload = None
    if not isinstance(payload, dict):
        return JsonResponse({'ok': False, 'problems': ['requête illisible']}, status=400)
    problems = save_user_layers(request.user, payload.get('layers'), family=payload.get('family'))
    if problems:
        return JsonResponse({'ok': False, 'problems': problems}, status=400)
    kept = user_layers(request.user)
    return JsonResponse({'ok': True, 'set': kept, 'on': resolve(kept),
                         'family_set': user_family_layers(request.user)})


@login_required
@require_POST
def brick_opacity(request):
    """L'opacité des briques cadenas fermé, pour tout le compte (2026-12-26) : `opacity` de 0 à 100, vide pour
    revenir à celle de WAMA. Rend la valeur retenue."""
    from wama.common.utils.volet import save_brick_opacity
    try:
        kept = save_brick_opacity(request.user, request.POST.get('opacity') or None)
    except ValueError as exc:
        return JsonResponse({'ok': False, 'error': str(exc)}, status=400)
    return JsonResponse({'ok': True, 'opacity': kept})


@login_required
@require_POST
def page_hint_seen(request):
    """La bulle du premier passage (« cette page se réorganise ») a été MONTRÉE à ce compte : elle
    ne revient plus (2026-10-29, décision de Fabien : une fois par compte, gardé au serveur)."""
    from wama.common.utils.user_settings import save_user_app_settings
    from wama.common.utils.volet import HINT_APP, HINT_SETTING
    save_user_app_settings(request.user, HINT_APP, {HINT_SETTING: True})
    return JsonResponse({'ok': True})
