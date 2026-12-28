"""Ce qu'une personne peut encore DEMANDER (2026-12-28, le « + » d'« Applications ») : un métier qu'elle n'a pas
(`role_requests`), une application du bac à sable qu'on ne lui a pas ouverte (`app_access`). Les deux demandes ont leur
route et leurs droits ; ceci ne fait que les lire ensemble, pour un seul geste."""


def access_options(user) -> dict:
    """`{roles, apps}` : ce qui se demande, chaque ligne avec sa demande en attente (`pending`)."""
    from .app_access import requestable_apps
    from .permissions import account_kind, is_admin_tier
    from .role_requests import requestable_roles
    if not getattr(user, 'is_authenticated', False) or is_admin_tier(user):
        return {'roles': [], 'apps': []}                         # un administrateur a déjà tout
    roles = requestable_roles(user) if account_kind(user) == 'person' else []
    return {'roles': [role for role in roles if not role['held']], 'apps': requestable_apps(user)}


def may_ask(user) -> bool:
    """Reste-t-il quelque chose à demander ? Une demande en attente n'en est plus une."""
    return any(not row['pending'] for rows in access_options(user).values() for row in rows)
