"""Ce qui attend une décision dans le domaine des COMPTES — déclaré au registre de la supervision
(`wama.common.supervision`, 2026-12-02) : l'accès à une app du bac à sable, et un rôle métier.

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
    from wama.common.supervision import WORD, PendingKind, register
    register(PendingKind('app_access', "Accès à une app du bac à sable", 'fa-flask', WORD,
                         'wama.accounts.supervision:pending_app_access',
                         'wama.accounts.supervision:decide_app_access'))
    register(PendingKind('role_request', 'Rôle métier demandé', 'fa-id-badge', WORD,
                         'wama.accounts.supervision:pending_role_requests',
                         'wama.accounts.supervision:decide_role_request'))
