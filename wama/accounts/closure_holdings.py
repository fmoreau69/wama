"""Ce qu'un compte supprimé laisse et qui n'est pas une ligne d'une file ni d'un catalogue : ses APPS du bac à sable et ses
PROJETS (2026-12-30). La page de revue (`closure_review`) les montre et les fait décider comme le reste — « chaque élément
est une card à vérifier, quel que soit le type d'élément » (Fabien).

Seul s'y présente ce qui n'a plus personne : une app encore à un autre développeur lui reste (`sandbox.replace_contributor`),
un projet dont le responsable désigné est là aussi (`projects._holders`). Aucun geste neuf : une app change de développeur ou
se retire par la route du bac à sable, un projet par le sien (`projects`)."""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

APP_KEY = 'sandbox:'
APPS, PROJECTS = "Applications du bac à sable", "Projets"
NOT_A_DEVELOPER = "Une app du bac à sable se reprend par un développeur : laissez-la à un administrateur."
ADMIN_REMOVES = "Retirer une app du bac à sable revient à un administrateur : laissez-la-lui si vous ne la gardez pas."
REMOVING = "Son retrait est en cours : elle disparaît d'ici une fois retirée."
OTHERS_THERE = "D'autres en sont membres : proposez-en la propriété à l'un d'eux, depuis sa fiche."


def _orphan_apps(account) -> list:
    """Ses apps du bac à sable dont il est le seul développeur."""
    from wama.common.sandbox import app_contributors, apps_developed_by
    name = account.get_username()
    return [label for label in apps_developed_by(name) if app_contributors(label) == [name]]


def _orphan_projects(account) -> list:
    """Ses projets dont plus personne ne répond, une fois son compte fermé."""
    from wama.common.models import Project
    from wama.common.services.projects import _holders
    return [p for p in Project.objects.filter(owner=account).select_related('owner', 'lead').order_by('name', 'pk')
            if not [person for person in _holders(p) if person.pk != account.pk]]


def _others(project, account) -> list:
    return [m.user for m in project.memberships.select_related('user').order_by('added_at', 'pk')
            if m.user_id != account.pk and m.user.is_active]


def alone_in(account) -> int:
    """Combien de ses projets n'ont personne d'autre : la fenêtre de suppression le dit avant le choix."""
    return sum(not _others(p, account) for p in _orphan_projects(account))


def _offered(project) -> bool:
    from wama.common.services.projects import _offers
    return _offers(project).exists()


def counts(account) -> tuple:
    """`(à décider, réservés à un administrateur, en attente d'une réponse)`."""
    projects = _orphan_projects(account)
    offered = [p for p in projects if _offered(p)]
    apps, left = _orphan_apps(account), [p for p in projects if p not in offered]
    reserved = [label for label in apps if _for_admins(label)] + [p for p in left if _guarded(p, account)]
    return len(apps) + len(left), len(reserved), len(offered)


def _is_version(label: str) -> bool:
    """Une version qu'on s'est faite d'une app partagée : elle est à la personne, développeur ou non."""
    from wama.common.sandbox import own_versions
    return label in own_versions()


def _for_admins(label: str) -> bool:
    """Un administrateur seul en décide : une app, ou une version que d'autres utilisent."""
    from .app_access import share_count
    return not _is_version(label) or bool(share_count(label))


def _being_removed() -> set:
    """Les apps dont le retrait tourne en ce moment (`dev_tools`, en tâche de fond)."""
    from wama.common.services.dev_tools import running_jobs
    return {word for job in running_jobs() if job.get('tool') == 'sandbox:remove' for word in job.get('command') or ()}


def _protected(project) -> bool:
    from wama.common.services.protection import told_of
    return bool(told_of([project]))


def _guarded(project, account) -> bool:
    return bool(_others(project, account)) or _protected(project)


def _tile(**fields) -> dict:
    return {'nature': 'Élément', 'text': '', 'url': '', 'date': None, 'preview_url': '', 'cards': [], 'guarded': False,
            'shared': False, 'shared_with': '', 'protected': False, 'note': '', 'cannot_keep': '', 'cannot_reject': '',
            'scopes': [], **fields}


def settle(account, heir=None) -> None:
    """Sans examen : les projets dont il était le seul membre vont à `heir`, ou partent avec lui. Un projet protégé reste
    en place, sans propriétaire : un administrateur en propose la propriété. À appeler dans la transaction du départ."""
    from wama.common.services import projects
    for project in _orphan_projects(account):
        if _guarded(project, account):
            continue
        if heir is not None:
            projects.take_on(heir, project)
        else:
            project.delete()


def _app_tile(person, label: str, leaving: bool = False) -> dict:
    from django.urls import reverse

    from wama.common.app_registry import app_identity

    from .app_access import share_count
    from .permissions import is_admin_tier, is_developer
    found, shared = app_identity(label), share_count(label)
    return _tile(key=APP_KEY + label, family=APPS, label=found['label'], outside=found['label'], text=found['description'] or '',
                 url=reverse('common:app_about', args=[label]), shared=bool(shared), guarded=bool(shared),
                 shared_with=f"{shared} personne{'s' if shared > 1 else ''}" if shared else '',
                 cannot_keep=REMOVING if leaving else '' if is_developer(person) or _is_version(label) else NOT_A_DEVELOPER,
                 cannot_reject=REMOVING if leaving else '' if is_admin_tier(person) else ADMIN_REMOVES,
                 note="Rejetée, elle est retirée avec ses tables et ses données : elle quitte les menus à la prochaine relance de WAMA.")


def _project_tile(person, project, account) -> dict:
    from django.urls import reverse

    from wama.common.services.protection import UNNAMED

    from .permissions import is_admin_tier
    others, protected = _others(project, account), _protected(project)
    return _tile(key=f'{project._meta.label_lower}:{project.pk}', family=PROJECTS, label=project.name,
                 outside=UNNAMED if protected else project.name, text=project.description, date=project.updated_at,
                 url=reverse('common:project', args=[project.pk]) if is_admin_tier(person) else '',
                 shared=bool(others), guarded=bool(others) or protected, protected=protected,
                 shared_with=f"{len(others)} membre{'s' if len(others) > 1 else ''}" if others else '',
                 cannot_keep=OTHERS_THERE if others else '',
                 note='' if others else "Gardé, vous en êtes le propriétaire et le responsable.")


def tiles(person, account) -> list:
    """Une tuile par app et par projet à décider par `person`, à la forme de `closure_review._tile`."""
    from .permissions import is_admin_tier
    every, apps = is_admin_tier(person), _orphan_apps(account)
    leaving = _being_removed() if apps else set()
    return ([_app_tile(person, label, label in leaving) for label in apps if every or not _for_admins(label)]
            + [_project_tile(person, p, account) for p in _orphan_projects(account)
               if not _offered(p) and (every or not _guarded(p, account))])


def decide(person, account, key: str, keep: bool, everywhere: bool) -> str:
    """Garde ou rejette une app ou un projet ; rend '' quand c'est fait, sinon pourquoi."""
    from wama.common.services.protection import DECIDED_IN_WAMA
    from wama.common.services.protection_context import a_person_decides

    from .closure_review import ELSEWHERE, REFUSALS
    tile = next((t for t in tiles(person, account) if t['key'] == key), None)
    if tile is None:
        return REFUSALS['gone']
    if tile['protected'] and not a_person_decides():
        return DECIDED_IN_WAMA[:1].upper() + DECIDED_IN_WAMA[1:] + '.'
    if refusal := tile['cannot_keep' if keep else 'cannot_reject']:
        return refusal
    if tile['shared'] and not keep and not everywhere:
        return ELSEWHERE
    try:
        if key.startswith(APP_KEY):
            return _decide_app(person, account, key[len(APP_KEY):], keep)
        return _decide_project(person, account, int(key.rsplit(':', 1)[1]), keep)
    except Exception:
        logger.exception('[comptes] revue : %s non traité', key)
        return REFUSALS['failed']


def _decide_app(person, account, label: str, keep: bool) -> str:
    """Rejetée, elle part en tâche de fond : elle reste au nom du compte jusque-là (un retrait qui échoue la laisse à
    décider), et c'est la fin du retrait qui fait reprendre le départ du compte (`closure.resume`)."""
    from wama.common.sandbox import replace_contributor
    from wama.common.services.dev_tools import dev_sandbox
    if not keep:
        said = dev_sandbox(person, 'remove', app=label, confirm=True)
        if said.get('error'):
            return said.get('detail') or str(said['error'])
        return ''
    replace_contributor(account.get_username(), person.get_username(), only=label)
    return ''


def _decide_project(person, account, pk: int, keep: bool) -> str:
    from django.db import transaction

    from wama.common.models import Project
    from wama.common.services import projects

    from .closure_review import REFUSALS
    with transaction.atomic():
        project = Project.objects.select_for_update().filter(pk=pk, owner=account).first()
        if project is None:
            return REFUSALS['gone']
        if not keep:
            project.delete()
        elif _others(project, account):                        # quelqu'un vient d'y entrer
            return OTHERS_THERE
        else:
            projects.take_on(person, project)
    return ''
