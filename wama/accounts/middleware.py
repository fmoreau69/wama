"""
AppAccessMiddleware — défense en profondeur des permissions d'app (phase 2).

Bloque l'accès direct (URL devinée) aux apps métier non autorisées, pour TOUTES leurs vues
(FBV/CBV), sans décorer chaque vue. Garde-fous :
  - ne concerne QUE les apps de APP_CATALOG (préfixe de 1er segment d'URL) ;
  - **admin/développeur** bypassent (via `accessible()`) ;
  - API/AJAX → 403 JSON ; navigation → redirect home + message ;
  - **le VISITEUR sans session n'ouvre que les pages DÉCLARÉES pour lui** (2026-12-27, ci-dessous).

LE VISITEUR (décision de Fabien, 2026-12-27) : *« qu'aucune app ne soit accessible sans compte, sauf
l'assistant sans dépôt de fichier […] uniquement un accès lecture seule permettant d'accéder aux démos de
scénarios […] Aucun dépôt de fichier nulle part pour un visiteur sans compte »*. Elle remplace le
« visiteur guidé » du 2026-08-30 (les pages se voyaient, le converter s'essayait) : une politique `public`
cochée dans le tableau des accès suffisait à donner une app, ou l'assistant et ses outils, à n'importe qui.

La règle est donc dans l'autre sens : TOUT est fermé, et ce qui est ouvert se nomme (`VISITOR_ROUTES`,
`VISITOR_CARD_ROUTES`, une page de démonstration). Une route ajoutée demain naît fermée. Ce qui ÉCRIT se
nomme à part (`VISITOR_WRITES`) : se connecter, et parler à l'assistant ; rien n'y reçoit un fichier.
Domicile UNIQUE de la décision : `visitor_refusal`, que lisent aussi les menus et l'assistant.
"""
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import redirect
from django.contrib import messages

#: Méthodes qui ne font que LIRE.
READ_METHODS = ('GET', 'HEAD', 'OPTIONS')

VISITOR_REFUSAL = "Connectez-vous pour utiliser WAMA : sans compte, seules la présentation et les démonstrations sont ouvertes."

VISITOR_FILES_REFUSAL = "Connectez-vous pour déposer et retrouver vos fichiers : sans compte, aucun fichier n'est gardé."

VISITOR_REGISTRIES_REFUSAL = "Connectez-vous pour consulter les registres de WAMA."

#: Chemins dont le refus a sa phrase à lui, et qui répondent TOUJOURS en JSON, page comprise.
VISITOR_CLOSED = {
    '/filemanager/': VISITOR_FILES_REFUSAL,
    '/common/registries/': VISITOR_REGISTRIES_REFUSAL,
    '/common/registres/': VISITOR_REGISTRIES_REFUSAL,
    '/common/api/registres/': VISITOR_REGISTRIES_REFUSAL,
    '/model-manager/': VISITOR_REGISTRIES_REFUSAL,
}
VISITOR_CLOSED_PREFIXES = tuple(VISITOR_CLOSED)

#: Ce qu'un visiteur OUVRE hors des apps, par nom de route. L'export PDF n'y est pas : chaque réglage
#: demanderait un rendu au serveur.
VISITOR_ROUTES = frozenset({
    'home', 'presentation', 'presentation_access_cases', 'presentation_archive', 'architecture', 'fiches',
    'licensing', 'report', 'accounts:login', 'accounts:logout', 'accounts:signup',
    'favicon', 'ping', 'static',
    'media',                         # juge chaque fichier : ceux d'une démonstration (`serve_media`)
    'common:calendar_feed_ics',      # porte son propre jeton
})
#: Les routes communes qui lisent UNE card désignée : un visiteur y lit celles des démonstrations.
VISITOR_CARD_ROUTES = frozenset({'common:unified_preview', 'common:unified_detail'})
#: Espaces de noms qui demandent leur propre preuve d'identité : un jeton d'API, le site d'administration.
VISITOR_NAMESPACES = ('api_v1', 'admin')
#: Au-delà, ce qu'un visiteur envoie est un FICHIER : refusé avant que rien ne le lise. Se connecter ou poser
#: une question tient dans quelques centaines d'octets.
VISITOR_BODY_LIMIT = 16 * 1024
#: Les SEULES routes ouvertes à un visiteur dans une autre méthode que la lecture.
VISITOR_WRITES = frozenset({'accounts:login', 'accounts:logout', 'accounts:signup', 'visitor_chat'})


def wants_json(request) -> bool:
    """La requête attend du JSON (une API, un `fetch`), pas une page. Publique depuis le 2026-12-06 :
    une vue qui sert les deux (un formulaire et un `fetch`, `panel_views._layout_gesture`) la lit
    ici plutôt que d'en écrire une variante."""
    return ('/api/' in request.path
            or request.headers.get('x-requested-with') == 'XMLHttpRequest'
            or 'application/json' in request.headers.get('accept', ''))


def is_visitor(user) -> bool:
    """Personne n'est connecté — ou ce compte n'est pas celui d'une personne (`is_guest_account`)."""
    from wama.accounts.permissions import is_guest_account
    return user is None or not user.is_authenticated or is_guest_account(user)


def _card_read_by(route):
    """`(modèle, pk)` de la card que lit cette route : l'aperçu et le détail communs, et l'état d'une card, dont la
    fabrique dit le modèle (`progress_views`) sous quelque nom que l'app l'ait montée. `(None, None)` sinon."""
    pk = route.kwargs.get('pk')
    if route.view_name in VISITOR_CARD_ROUTES:
        from wama.common.utils.preview_registry import PreviewRegistry
        return PreviewRegistry.get_model(route.kwargs['app_name']), pk
    model = getattr(route.func, 'work_model', None)
    return (model, pk) if model is not None and pk is not None else (None, None)


def _open_to_visitors(path: str, writes: bool, demo: str) -> bool:
    from django.urls import Resolver404, resolve
    from wama.accounts.permissions import app_id_for_path
    from wama.common.services.demo_replay import demo_at, is_demo_card
    try:
        route = resolve(path)
    except Resolver404:
        return True                                    # rien à ouvrir : la page « introuvable »
    if route.namespaces and route.namespaces[0] in VISITOR_NAMESPACES:
        return True
    if writes:
        return route.view_name in VISITOR_WRITES
    model, pk = _card_read_by(route)
    if model is not None:                              # ici, et pas à la vue : absente ou fermée, même réponse
        return is_demo_card(model, pk)
    if app_id_for_path(path) is None:
        return route.view_name in VISITOR_ROUTES
    return bool(demo) and demo_at(path, demo) is not None


def visitor_refusal(user, path: str, method: str = 'GET', demo: str = '') -> str | None:
    """Le motif que lit `user` sur `path` s'il est un visiteur et que ce chemin ne lui est pas ouvert, sinon
    None. `demo` : la démonstration que l'adresse demande (`?demo=`).

    Domicile UNIQUE de cette décision : le middleware l'applique à chaque requête, et l'assistant la lit
    avant de proposer une page (`permissions.can_open_page`)."""
    if not is_visitor(user) or _open_to_visitors(path, method not in READ_METHODS, demo):
        return None
    from wama.accounts.permissions import app_id_for_path
    return next((m for p, m in VISITOR_CLOSED.items() if path.startswith(p)),
                VISITOR_REGISTRIES_REFUSAL if app_id_for_path(path) == 'registries' else VISITOR_REFUSAL)


def _bears_a_token(request) -> bool:
    """Le jeton d'API de cette requête est celui de quelqu'un. Un en-tête quelconque ne suffit pas : la vue qui
    DONNE un jeton lit tout ce qu'on lui envoie."""
    from rest_framework.authentication import TokenAuthentication
    from rest_framework.exceptions import AuthenticationFailed

    from wama.api.v1.authentication import SendOnlyKey
    try:
        found = SendOnlyKey().authenticate(request) or TokenAuthentication().authenticate(request)
    except AuthenticationFailed:
        return False
    return found is not None and not is_visitor(found[0])


def _sends_too_much(request, user) -> bool:
    """Un visiteur envoie plus qu'un formulaire. Un appel d'API se juge à son jeton."""
    if request.method in READ_METHODS or not is_visitor(user):
        return False
    try:
        return (int(request.META.get('CONTENT_LENGTH') or 0) > VISITOR_BODY_LIMIT
                and not (request.path_info.startswith('/api/v1/') and _bears_a_token(request)))
    except ValueError:
        return True


class AppAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        reason = visitor_refusal(user, request.path_info, request.method, request.GET.get('demo') or '')
        if reason is None and _sends_too_much(request, user):
            reason = VISITOR_FILES_REFUSAL
        if reason:
            # Un appel de la page (`fetch`) n'est pas une navigation : il suivrait jusqu'à l'accueil entier.
            asks_a_page = request.headers.get('sec-fetch-mode', 'navigate') == 'navigate'
            if (request.method in READ_METHODS and asks_a_page and not wants_json(request)
                    and not request.path_info.startswith(VISITOR_CLOSED_PREFIXES)):
                return redirect_to_login(request.get_full_path())
            return JsonResponse({'error': reason, 'detail': reason, 'login_required': True}, status=403)
        if not is_visitor(user):
            from wama.accounts.permissions import refused_app
            app_id = refused_app(user, request.path_info)
            if app_id:
                if not self._received(request, user, app_id):
                    # Une écriture refusée se lirait-elle ? Une lecture refusée, non.
                    return self._deny(request, app_id, request.method not in READ_METHODS
                                      and self._received(request, user, app_id, change=False))
                # La page le dit (`base.html`) : seul ce qu'on lui a partagé y est ouvert.
                request.opened_by_share = app_id
            # Qui n'a une app que PUBLIÉE la trouve à son adresse, d'où qu'il vienne (un lien, une notification).
            if request.method in READ_METHODS and request.headers.get('sec-fetch-mode', 'navigate') == 'navigate':
                from wama.common.services.published_apps import entrance
                address = entrance(user, request.path_info)
                if address:
                    asked = request.META.get('QUERY_STRING')
                    return redirect(f'{address}?{asked}' if asked else address)
        return self.get_response(request)

    @staticmethod
    def _received(request, user, app_id, change=None) -> bool:
        """Un partage ouvre-t-il ce que vise la requête (`change=False` : au moins pour le lire) ?"""
        from django.urls import Resolver404, resolve

        from wama.accounts.app_access import aimed_model
        from wama.accounts.permissions import open_by_received
        try:
            route = resolve(request.path_info)
        except Resolver404:
            return False
        # Une LECTURE dont la question ne tient pas dans une adresse part en POST, un élément reçu en lecture se copie et se
        # retire de sa file : la vue le déclare. Elle dit aussi le modèle que désigne son numéro.
        view = route.func
        reads = request.method in READ_METHODS or getattr(view, 'only_reads', False)
        if not route.kwargs and not reads:
            return False
        if change is None:
            change = not (reads or request.method in getattr(view, 'needs_only_read', ()))
        return open_by_received(user, app_id, change, route.kwargs,
                                aimed_model(view, app_id))

    @staticmethod
    def _deny(request, app_id, readable: bool = False):
        detail = f"Accès non autorisé à l'application « {app_id} »."
        if readable:
            detail = (f"Vous pouvez lire et copier cet élément. Le changer ou le relancer demande l'accès à l'application "
                      f"« {app_id} », ou un partage en modification.")
        if wants_json(request):
            return JsonResponse({'error': detail if readable else 'forbidden', 'detail': detail}, status=403)
        try:
            messages.warning(request, detail)
        except Exception:
            pass
        return redirect('home')
