"""Ce qui attend une décision dans le domaine des COMPTES — déclaré au registre de la supervision
(`wama.common.supervision`, 2026-12-02) : l'accès à une app du bac à sable, un rôle métier, et un
compte dont la titulaire est venue et attend d'entrer (2026-12-04).

Le registre ne connaît pas ses producteurs (`AGENTS.md`, règle des mondes) : ce module POUSSE ses
natures, depuis `AccountsConfig.ready()`. Chaque lecteur est celui de la page (`overview`), chaque
geste celui que la page et l'outil de l'assistant appellent déjà (`answer`)."""


def _row(found: dict, label: str) -> dict:
    return {'id': found['id'], 'label': label, 'detail': found.get('reason') or '',
            'since': found.get('created_at'), 'by': found.get('who') or '',
            'inspect_url': found.get('url') or ''}


def pending_app_access(user) -> list:
    """Les demandes d'accès à une app du bac à sable que `user` peut trancher (son créateur, ou un
    administrateur) — `app_access.overview(user)['incoming']`."""
    from . import app_access
    return [_row(found, f"{found['who']} demande l'app « {found['app_label']} »")
            for found in app_access.overview(user)['incoming']]


def pending_role_requests(user) -> list:
    """Les demandes d'un rôle métier qui attendent un administrateur —
    `role_requests.overview(user)['to_answer']`."""
    from . import role_requests
    return [_row(found, f"{found['who']} demande le rôle « {found['role_label']} »")
            for found in role_requests.overview(user)['to_answer']]


def pending_accounts(user) -> list:
    """Les comptes EN ATTENTE, pour un administrateur — l'état de la page des utilisateurs
    (`moderation.waiting_accounts`), et un compte FERMÉ dont la titulaire revient, marqué comme tel
    (décision de Fabien, 2026-12-04). Un compte pré-inscrit n'y est pas : personne n'attend.
    L'identifiant SEUL : la ligne part aussi dans la réponse d'un outil, qu'un modèle distant peut
    lire — jamais un nom ni une adresse (`tool_api`, « LES COMPTES ET L'ANNUAIRE »)."""
    from .permissions import is_admin_tier
    if not is_admin_tier(user):
        return []
    from django.urls import reverse

    from .moderation import ACCOUNT_STATES, waiting_accounts
    page = reverse('accounts:user-management')
    return [{'id': found.pk, 'inspect_url': page,
             'label': f"{found.get_username()} attend l'ouverture de son compte",
             'detail': ACCOUNT_STATES[found.account_state]}
            for found in waiting_accounts()]


def pending_reviews(user) -> list:
    """Ce qu'un compte supprimé a laissé et que `user` n'a pas fini d'examiner (`closure_review.waiting`) : UNE ligne
    par compte, qui mène à son classeur — c'est là, avec les gestes de chaque élément, que tout se tranche."""
    from .closure_review import binder_url, waiting
    return [{'id': found['binder'], 'can_decide': False, 'inspect_url': binder_url(found['binder']),
             'label': f"Compte de {found['account']} : {found['count']} élément(s) à examiner"}
            for found in waiting(user)]


def decide_account(user, item_id, accept: bool) -> dict:
    """Ouvre le compte par le geste « Activer » de la page (`moderation.activate_accounts`, message
    de bienvenue compris). Le refus n'a aucun geste dans le domaine : il ne se déclare pas ici."""
    from .moderation import activate_accounts, waiting_accounts
    from .permissions import is_admin_tier
    if not is_admin_tier(user):
        return {'done': False, 'reason': 'réservé aux administrateurs'}
    found = next((u for u in waiting_accounts() if str(u.pk) == str(item_id)), None)
    if found is None:
        return {'done': False, 'reason': "ce compte n'est pas en attente"}
    if not accept:
        return {'done': False, 'reason': 'un compte en attente ne se refuse pas : il reste en attente'}
    report = activate_accounts([found], protected=[user])
    return {'done': bool(report['activated']), **report}


def _answer(module, kind, user, item_id, accept: bool) -> dict:
    from .models import AccessGrant
    grant = AccessGrant.objects.filter(pk=int(item_id), kind=kind).first()
    if grant is None:
        return {'done': False, 'reason': 'demande introuvable'}
    try:
        return {'done': True, **module.answer(user, grant, accept)}
    except Exception as exc:                      # le refus motivé du domaine (`AccessRefused`…)
        return {'done': False, 'reason': str(exc)}


def decide_app_access(user, item_id, accept: bool) -> dict:
    from . import app_access
    return _answer(app_access, app_access.KIND_APP, user, item_id, accept)


def decide_role_request(user, item_id, accept: bool) -> dict:
    from . import role_requests
    return _answer(role_requests, role_requests.KIND_ROLE, user, item_id, accept)


def register_kinds() -> None:
    from wama.common.supervision import PAGE, WORD, PendingKind, register
    register(PendingKind('account_review', "Compte supprimé à examiner", 'fa-box-archive', PAGE,
                         'wama.accounts.supervision:pending_reviews',
                         how="dans son classeur : partager, demander la promotion ou supprimer ; en retirer ce "
                             "qu'on garde pour soi"))
    register(PendingKind('app_access', "Accès à une app du bac à sable", 'fa-flask', WORD,
                         'wama.accounts.supervision:pending_app_access',
                         'wama.accounts.supervision:decide_app_access'))
    register(PendingKind('role_request', 'Rôle métier demandé', 'fa-id-badge', WORD,
                         'wama.accounts.supervision:pending_role_requests',
                         'wama.accounts.supervision:decide_role_request'))
    register(PendingKind('account', 'Compte en attente', 'fa-user-clock', WORD,
                         'wama.accounts.supervision:pending_accounts',
                         'wama.accounts.supervision:decide_account',
                         accept_label='Activer', refuse_label='',
                         how="un compte qu'on n'active pas reste en attente (page des utilisateurs)"))
