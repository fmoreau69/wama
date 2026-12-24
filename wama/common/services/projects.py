"""
Les PROJETS d'un compte (`WAMA_COLLABORATION §4.9`, D4 et D5 du 2026-12-17) : tout compte en crée un, qui
lui appartient ; tant qu'il en est le seul membre, le projet est privé. Le `Project` garde les membres, les
rôles et les plafonds ; son MANIFESTE (kind `project`) en est la forme portable, écrite en base à la création
et à chaque modification, jamais au dépôt : il nomme des personnes.

Les EXPÉRIMENTATIONS d'un projet s'en dérivent (`WAMA_DATA_WORLD` point G, 4) : les manifestes `dataset` qui
le nomment, jamais une liste recopiée.
"""
from __future__ import annotations


def mine(user):
    """Les projets dont `user` est membre — la lecture commune (`models.user_projects`)."""
    from wama.common.models import Project, user_projects
    return Project.objects.filter(pk__in=user_projects(user)).select_related('owner_org', 'lead', 'owner')


def _free_code(name: str) -> str:
    """Un code libre, tiré du nom : il désigne le projet dans les manifestes, il ne changera plus."""
    from django.utils.text import slugify

    from wama.common.models import Project
    base = slugify(name)[:56] or 'projet'
    code, number = base, 1
    while Project.objects.filter(code=code).exists():
        number += 1
        code = f'{base}-{number}'
    return code


def create(user, name: str):
    """Un projet neuf, à `user`, qui en est le responsable et le seul membre."""
    from django.db import transaction

    from wama.common.models import Project, ProjectMembership
    with transaction.atomic():
        project = Project.objects.create(code=_free_code(name), name=name, owner=user, lead=user)
        ProjectMembership.objects.create(project=project, user=user, role='lead')
        write_manifest(project)
    return project


def write_manifest(project):
    """Le manifeste du projet, relu de ses lignes et rangé en base, PRIVÉ : le lire ne donne aucun droit, et
    ses membres lisent le projet lui-même."""
    from wama.common.manifests.ingest import extract, ingest
    from wama.common.models import Manifest
    # Le projet changé de main emmène son manifeste : `ingest` refuse, sinon, la clé d'un autre.
    Manifest.objects.filter(manifest_kind='project', key=project.code).update(owner=project.owner)
    manifest = {**extract('project', project.code), 'visibility': 'private', 'scope_org_unit': None,
                'scope_project': None}
    return ingest(manifest, user=project.owner)


def experiments(user, code: str) -> dict:
    """`{clé: nom}` des jeux que `user` voit et qui nomment ce projet."""
    from .user_datasets import account_rows
    return {key: row.name for key, row in account_rows(user).items()
            if code in (row.projects or []) or row.scope_project == code}
