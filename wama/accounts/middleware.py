"""
AppAccessMiddleware — défense en profondeur des permissions d'app (phase 2).

Bloque l'accès direct (URL devinée) aux apps métier non autorisées, pour TOUTES leurs vues
(FBV/CBV), sans décorer chaque vue. Garde-fous :
  - ne concerne QUE les apps de APP_CATALOG (préfixe de 1er segment d'URL) ;
  - **admin/développeur** bypassent (via `accessible()`) ;
  - API/AJAX → 403 JSON ; navigation → redirect home + message ;
  - **le VISITEUR sans session VOIT les pages et ne peut RIEN FAIRE** (2026-10-03, ci-dessous).

LE VISITEUR GUIDÉ (décision de Fabien du 2026-08-30, garde posée le 2026-10-03).
`PROFILES_PERMISSIONS §1.4` : un visiteur non connecté parcourt les apps (les pages se voient),
mais aucun GESTE ne passe — sauf sur une app déclarée `public`. Jusqu'ici cette ligne disait
« anonymous laissé au `login_required` des vues » : or la plupart des vues n'en portent pas, et
retombent sur le compte `anonymous` de la base (`get_or_create_anonymous_user`). Mesuré le
2026-10-03 sur le serveur en service : une requête SANS session créait puis LANÇAIT un job
d'avatar (synthèse vocale + rendu GPU, job #591), et le scénario `common.rights_anonymous`
comptait 9 apps dont la vue d'ajout était atteinte.

La garde est ICI, et pas vue par vue : c'est le seul point par lequel passent toutes les routes
de toutes les apps, y compris celles d'une app générée demain. Elle lit la MÊME décision que le
reste (`accessible()` : pour un anonyme, la politique `public` de l'app) — une app ouverte au
visiteur se DÉCLARE, elle ne s'exempte pas ici.
  - méthodes de LECTURE (GET, HEAD, OPTIONS) : laissées — les pages se voient ;
  - toute autre méthode sur une app non publique : 403 JSON, ou retour à l'accueil avec le
    rappel « connectez-vous » ;
  - sur une app PUBLIQUE (le converter depuis le 2026-10-04) : le visiteur AGIT, sous une
    identité éphémère propre à sa session, bornée et purgée (`accounts/visitors.py`).
⚠ Ce que la garde ne couvre PAS : une route en GET qui AGIRAIT (aucune connue — `start` est en
POST depuis le 2026-09-22), et les chemins hors apps (`/common/…`), gardés chez eux.

LE GESTIONNAIRE DE FICHIERS EST FERMÉ AU VISITEUR, lecture comprise (2026-10-12). Il était
dit « gardé chez lui » : aucune de ses vues ne l'était. Mesuré : sans session, toutes ses routes
tombaient sur le compte `anonymous` PARTAGÉ — un même arbre lisible, alimentable et effaçable
par tous les visiteurs, l'import vers dix apps hors de cette garde, et la connexion d'un dossier
local QUELCONQUE du serveur, ensuite téléchargeable par tous. Le visiteur n'a qu'une app, le
converter, qui dépose par ses propres routes ; il n'a donc pas d'arbre de fichiers.
"""
from django.contrib.auth.views import redirect_to_login
from django.http import JsonResponse
from django.shortcuts import redirect
from django.contrib import messages

#: Méthodes qui ne font que LIRE : un visiteur sans session y a droit sur toute app.
READ_METHODS = ('GET', 'HEAD', 'OPTIONS')

VISITOR_REFUSAL = "Connectez-vous pour utiliser l'application « {app} » : sans compte, les pages se consultent mais rien ne se lance."

VISITOR_FILES_REFUSAL = "Connectez-vous pour déposer et retrouver vos fichiers : sans compte, aucun fichier n'est gardé."

VISITOR_REGISTRIES_REFUSAL = "Connectez-vous pour consulter les registres de WAMA."

#: Chemins FERMÉS au visiteur, lecture comprise, et le motif qu'il lit : le gestionnaire de
#: fichiers (2026-10-12, ci-dessus) et les Registres (2026-10-13, décision de Fabien : « tout
#: compte sauf anonyme »). Un outil non public reste sinon LISIBLE par le visiteur.
VISITOR_CLOSED = {
    '/filemanager/': VISITOR_FILES_REFUSAL,
    '/common/registries/': VISITOR_REGISTRIES_REFUSAL,
    '/common/registres/': VISITOR_REGISTRIES_REFUSAL,
    '/common/api/registres/': VISITOR_REGISTRIES_REFUSAL,
    # Le registre des modèles (2026-10-13). Ses lectures d'API étaient déjà `login_required` :
    # le visiteur n'en recevait qu'une redirection, il reçoit désormais le motif.
    '/model-manager/': VISITOR_REGISTRIES_REFUSAL,
}
VISITOR_CLOSED_PREFIXES = tuple(VISITOR_CLOSED)


def wants_json(request) -> bool:
    """La requête attend du JSON (une API, un `fetch`), pas une page. Publique depuis le 2026-12-06 :
    une vue qui sert les deux (un formulaire et un `fetch`, `panel_views.interface_propose`) la lit
    ici plutôt que d'en écrire une variante."""
    return ('/api/' in request.path
            or request.headers.get('x-requested-with') == 'XMLHttpRequest'
            or 'application/json' in request.headers.get('accept', ''))


def visitor_refusal(user, path: str) -> str | None:
    """Le motif que lit `user` sur `path` si ce chemin est FERMÉ au visiteur (lecture comprise)
    et que `user` en est un — sans session, ou compte de service de visiteur —, sinon None.

    Domicile UNIQUE de cette décision (2026-10-14) : le middleware l'applique à chaque requête,
    et l'assistant la lit avant de proposer une page (`permissions.can_open_page`)."""
    from wama.accounts.permissions import app_id_for_path, is_guest_account
    # Toute page qui se lit sous le droit des Registres — celles que les registres DÉCLARENT
    # comprises (`permissions.registry_page_prefixes`, 2026-11-08) — est fermée comme eux.
    registry = app_id_for_path(path) == 'registries'
    if not registry and not path.startswith(VISITOR_CLOSED_PREFIXES):
        return None
    if user is not None and user.is_authenticated and not is_guest_account(user):
        return None
    return next((m for p, m in VISITOR_CLOSED.items() if path.startswith(p)),
                VISITOR_REGISTRIES_REFUSAL)


class AppAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, 'user', None)
        from wama.accounts.permissions import accessible, app_id_for_path, refused_app
        reason = visitor_refusal(user, request.path)
        if reason:
            if not request.path.startswith(VISITOR_CLOSED_PREFIXES) and not wants_json(request):
                # Une page que les registres DÉCLARENT (2026-11-08) garde, pour un navigateur, la
                # redirection de connexion commune de sa vue (`@login_required`, `/common/docs/`) :
                # seul un `fetch` lit le motif.
                return redirect_to_login(request.get_full_path())
            return JsonResponse({'error': reason, 'detail': reason, 'login_required': True}, status=403)
        if user is not None and user.is_authenticated:
            app_id = refused_app(user, request.path)
            if app_id:
                return self._deny(request, app_id)
        else:
            app_id = app_id_for_path(request.path)
            if app_id and accessible(user, 'app', app_id):
                # App PUBLIQUE (le converter, app d'essai) : le visiteur y reçoit une identité
                # éphémère, propre à sa session — `accounts/visitors.py` (2026-10-04). Les vues
                # de l'app la lisent dans `request.user`, sans rien savoir du visiteur.
                from wama.accounts import visitors
                refusal = visitors.attach(request, app_id)
                if refusal is not None:
                    return refusal
            elif app_id and request.method not in READ_METHODS:
                return self._deny(request, app_id, visitor=True)
        return self.get_response(request)

    @staticmethod
    def _deny(request, app_id, visitor=False):
        detail = (VISITOR_REFUSAL.format(app=app_id) if visitor
                  else f"Accès non autorisé à l'application « {app_id} ».")
        # Un geste de visiteur est presque toujours un `fetch` de la page (ajout, lancement) :
        # lui rendre une redirection ferait lire du HTML à du code qui attend du JSON.
        if wants_json(request) or visitor:
            return JsonResponse(
                # `error` porte le motif LISIBLE pour un visiteur : les pages affichent ce champ
                # dans leur toast. Pour un compte connecté, le contrat d'origine est inchangé.
                {'error': detail if visitor else 'forbidden', 'detail': detail,
                 **({'login_required': True} if visitor else {})},
                status=403,
            )
        try:
            messages.warning(request, detail)
        except Exception:
            pass
        return redirect('home')
