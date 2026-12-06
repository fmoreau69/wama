"""La route du VOLET en briques (2026-10-28, `WAMA_VOLETS §3-ter` étape ②) — la disposition que
chacun donne aux sections du volet d'une page, gardée par compte comme celle d'une surface
(`surface_views.surface_layout`) et validée par la même règle (`surfaces.clean_layout`).

  layout  POST  /common/panel/layout/<page>/     places, piles, épinglage, figé ou non
  hint    POST  /common/panel/hint/              la bulle du premier passage a été montrée
  palette GET   /common/bricks/palette/<page>/   les briques du registre, et ce que la page peut en
                                                 porter (2026-12-05) — page d'app ou surface
  reset   POST  /common/bricks/layouts/reset/    rétablir UNE page disposée (`page`) ou toutes
                                                 (`all`), depuis « Mes pages » (marche ⑤)
  propose POST  /common/bricks/layouts/propose/  proposer la disposition d'une page comme son
                                                 interface par défaut (2026-12-06)
"""
from __future__ import annotations

import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.http import require_GET, require_POST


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
def panel_layout(request, page: str):
    """Garde la disposition du volet de la page `page` pour ce compte : une préférence de
    LECTURE, comme la disposition d'une surface — rien d'autre ne change."""
    from wama.common.surfaces import clean_layout
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    from wama.common.utils.volet import LAYOUT_SETTING, PAGE_KEY, declaration, kept_unless_default
    if not PAGE_KEY.match(page):
        raise Http404('page inconnue')
    declared = declaration(page)
    try:
        layout = clean_layout(declared, json.loads(request.body or b'{}'))
    except ValueError as error:
        return JsonResponse({'error': str(error)}, status=400)
    # Une disposition qui ne change rien au défaut n'est pas gardée : le compte suit le défaut.
    if kept_unless_default(page, declared, layout):
        save_user_app_settings(request.user, page, {LAYOUT_SETTING: layout})
    else:
        clear_user_app_settings(request.user, page, [LAYOUT_SETTING])
    return JsonResponse({'ok': True, 'layout': layout})


@login_required
@require_POST
def brick_layouts_reset(request):
    """Rétablir les pages qu'un compte a disposées (2026-12-05, `WAMA_VOLETS §3-ter` marche ⑤) :
    `page` — une page ou une surface, le geste de « Par défaut » —, ou `all` — toutes. Un
    formulaire de « Mes pages » (Mon espace), où l'on revient ; ou « Par défaut » du bandeau du
    cadenas quand le défaut est une interface validée, en JSON."""
    from wama.accounts.middleware import wants_json
    from wama.common.utils.volet import reset_all_layouts, reset_layout
    if request.POST.get('all'):
        reset_all_layouts(request.user)
    elif not reset_layout(request.user, request.POST.get('page', '')):
        raise Http404('page inconnue')
    # « Par défaut » du bandeau du cadenas, vers une interface validée (`volet.reset_to`) : du JSON,
    # la page se recharge elle-même.
    if wants_json(request):
        return JsonResponse({'ok': True})
    return redirect('common:my_pages')


@login_required
@require_POST
def interface_propose(request):
    """« Proposer comme disposition par défaut » (2026-12-06, `WAMA_VOLETS §3-ter`, décision de
    Fabien : tout compte propose, un administrateur valide) : la disposition que ce compte a donnée
    à la page `page` devient son interface, et sa promotion est demandée
    (`page_interfaces.propose`). Un formulaire de « Mes pages », où l'on revient avec ce qui s'est
    passé ; ou le bandeau du cadenas de la page (`wama-page-controls.js`), qui demande du JSON
    (`Accept`) et reste sur la page."""
    from django.contrib import messages

    from wama.accounts.middleware import wants_json
    from wama.common.services.page_interfaces import PROPOSED as said
    from wama.common.services.page_interfaces import InterfaceRefused, propose
    as_json = wants_json(request)
    try:
        propose(request.user, request.POST.get('page', ''))
    except InterfaceRefused as exc:
        if as_json:
            return JsonResponse({'error': str(exc)}, status=exc.status)
        if exc.status == 404:
            raise Http404(str(exc))
        messages.error(request, str(exc))
    else:
        if as_json:
            return JsonResponse({'ok': True, 'message': said})
        messages.success(request, said)
    return redirect('common:my_pages')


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
def page_hint_seen(request):
    """La bulle du premier passage (« cette page se réorganise ») a été MONTRÉE à ce compte : elle
    ne revient plus (2026-10-29, décision de Fabien : une fois par compte, gardé au serveur)."""
    from wama.common.utils.user_settings import save_user_app_settings
    from wama.common.utils.volet import HINT_APP, HINT_SETTING
    save_user_app_settings(request.user, HINT_APP, {HINT_SETTING: True})
    return JsonResponse({'ok': True})
