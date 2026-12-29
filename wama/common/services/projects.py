"""
Les PROJETS d'un compte (`WAMA_COLLABORATION §4.9`, D4 et D5 du 2026-12-17) : tout compte en crée un, qui
lui appartient ; tant qu'il en est le seul membre, le projet est privé. Le `Project` garde les membres, les
rôles et les plafonds ; son MANIFESTE (kind `project`) en est la forme portable, écrite en base à la création
et à chaque modification, jamais au dépôt : il nomme des personnes.

Les EXPÉRIMENTATIONS d'un projet s'en dérivent (`WAMA_DATA_WORLD` point G, 4) : les manifestes `dataset` qui
le nomment, jamais une liste recopiée.
"""
from __future__ import annotations

import logging

from .owned_gestures import Refused

logger = logging.getLogger(__name__)


def mine(user):
    """Les projets dont `user` est membre — la lecture commune (`models.user_projects`)."""
    from wama.common.models import Project, user_projects
    return Project.objects.filter(pk__in=user_projects(user)).select_related('owner_org', 'lead', 'owner')


def _free_code(name: str) -> str:
    """Un code libre, tiré du nom : il désigne le projet dans les manifestes, il ne changera plus."""
    from django.utils.text import slugify

    from wama.common.models import Manifest, Project
    base = slugify(name)[:56] or 'projet'
    code, number = base, 1
    # Un manifeste déjà rangé sous ce code n'est pas à ce projet : l'écrire le lui prendrait.
    while (Project.objects.filter(code=code).exists()
           or Manifest.objects.filter(manifest_kind='project', key=code).exists()):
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


class ProjectRefused(Refused):
    """Refus MOTIVÉ — destiné à l'utilisateur. `confirm` : ce qu'il doit avoir lu avant que le geste se fasse."""

    def __init__(self, message: str, status: int = 400, confirm: bool = False):
        super().__init__(message, status)
        self.confirm = confirm


def can_manage(user, project) -> bool:
    """Qui ajoute et retire des membres : son propriétaire et ses responsables."""
    from wama.accounts.permissions import project_managers
    return user.pk in {project.owner_id, *(person.pk for person in project_managers(project))}


def _held(project) -> set:
    """Ceux que ces gestes ne touchent pas : le propriétaire et le responsable désigné, et le DERNIER qui puisse encore
    gérer le projet (un compte désactivé ne le peut plus, l'administration en crée sans propriétaire)."""
    from wama.accounts.permissions import project_managers
    able = {person.pk for person in project_managers(project)}
    if project.owner_id and project.owner.is_active:
        able.add(project.owner_id)
    return {pk for pk in (project.owner_id, project.lead_id) if pk} | (able if len(able) == 1 else set())


def _member(project, person: str):
    """La ligne du membre désigné par son identifiant, ou None. Deux identifiants peuvent ne différer que par la casse :
    l'exact d'abord."""
    rows, wanted = project.memberships.select_related('user'), str(person or '').strip()
    return rows.filter(user__username=wanted).first() or rows.filter(user__username__iexact=wanted).first()


def people(user, project) -> dict:
    """Ses membres, et ce que `user` peut y faire — la fiche d'un classeur les montre, l'assistant les lit."""
    from wama.common.models import ProjectMembership
    managed, held = can_manage(user, project), _held(project)
    return {'project': project.code, 'can_add': managed,
            'roles': [{'key': key, 'label': label} for key, label in ProjectMembership.ROLE_CHOICES],
            # L'identifiant de connexion ne sert qu'à un geste : il ne part qu'à qui peut le faire.
            'members': [{'username': m.user.username if managed or m.user_id == user.pk else '', 'name': m.user.get_full_name() or m.user.username,
                         'role': m.role, 'role_label': m.get_role_display(), 'me': m.user_id == user.pk,
                         'can_change': managed and m.user_id not in held,
                         'can_remove': (managed or m.user_id == user.pk) and m.user_id not in held}
                        for m in project.memberships.select_related('user').order_by('added_at', 'pk')]}


def _tell(person, title: str, body: str) -> None:
    from django.urls import reverse

    from wama.common.utils.notifications import notify_in_app
    notify_in_app([person], 'project_member', title, body=body, url=reverse('common:shares'), app='common')


def set_member(user, code: str, person: str, role: str = '', *, agreed: bool = False) -> dict:
    """Ajoute `person` (identifiant ou adresse e-mail) au projet, ou change son rôle (2026-12-29, demande de Fabien ;
    D5 du 2026-12-17 : partager un projet, c'est y ajouter des membres). Entrer donne à voir ce qui est partagé avec
    le projet : sans `agreed`, le refus dit ce qu'il faut avoir lu. La personne est prévenue, et peut en sortir seule."""
    from django.db import transaction

    from wama.common.models import ProjectMembership

    from .card_transfer import RefusDePartage, find_recipient
    roles = dict(ProjectMembership.ROLE_CHOICES)
    role = role or ProjectMembership._meta.get_field('role').default
    with transaction.atomic():
        project = _managed(user, code)
        if role not in roles:
            raise ProjectRefused(f"Rôle inconnu : {role} ({', '.join(roles)}).")
        known = _member(project, person)
        try:
            someone = known.user if known else find_recipient(str(person or ''), None)
        except RefusDePartage as exc:
            raise ProjectRefused(str(exc)[:1].upper() + str(exc)[1:] + '.', status=404)
        known = known or project.memberships.filter(user=someone).first()       # désigné par son adresse
        if known and someone.pk in _held(project):
            raise ProjectRefused('Le propriétaire et le responsable du projet gardent leur rôle.')
        name = someone.get_full_name() or someone.username
        # Avant l'accord, une personne qui n'est pas du projet n'est nommée que par ce qui a été SAISI : une adresse
        # essayée ne rend pas un nom.
        said, asks = name if known else str(person).strip(), []
        if known is None:
            asks.append(f"{said} verra tout ce qui est partagé avec « {project.name} », maintenant et plus tard, ainsi que ses membres.")
        if role == 'lead' and (known is None or known.role != 'lead'):
            asks.append(f"{said} pourra aussi en ajouter et en retirer des membres." if asks
                        else f"{said} pourra ajouter et retirer des membres de « {project.name} ».")
        if known is None and (told := _protected(user, project)):
            asks.insert(0, told)
        if asks and not agreed:
            raise ProjectRefused(' '.join(asks), status=409, confirm=True)
        new, changed = known is None, known is not None and known.role != role
        if new:
            ProjectMembership.objects.create(project=project, user=someone, role=role)
        elif changed:
            known.role = role
            known.save(update_fields=['role'])
        if new or changed:
            write_manifest(project)
    said = roles[role].lower()
    if new:
        _tell(someone, f"Vous êtes membre du projet « {project.name} »",
              f"{user.get_full_name() or user.username} vous y a ajouté, avec le rôle « {said} ». Ce qui est partagé "
              "avec le projet vous est ouvert ; « Mes classeurs » peut en faire un classeur, où vous pouvez aussi le quitter.")
    elif changed:
        _tell(someone, f"Votre rôle dans le projet « {project.name} » a changé", f"Vous y avez maintenant le rôle « {said} ».")
    return {'member': someone.username, 'name': name, 'role': role, 'added': new, 'changed': changed}


def _protected(user, project) -> str:
    """Ce qu'on dit d'un projet PROTÉGÉ avant d'y ajouter quelqu'un, '' s'il ne l'est pas : c'est le partager, donc
    un geste de qui le protège, et d'une personne (`ROADMAP §16.4bis`)."""
    from .protection import DECIDED_IN_WAMA, describe, told_of
    from .protection_context import a_person_decides
    told = told_of([project])
    if told and not describe(project, user)['can_set']:
        raise ProjectRefused('Ce projet est protégé : seul son propriétaire y ajoute quelqu\'un.', status=403)
    if told and not a_person_decides():
        raise ProjectRefused(DECIDED_IN_WAMA[:1].upper() + DECIDED_IN_WAMA[1:] + '.', status=403)
    return told and told[:1].upper() + told[1:] + '.'


def remove_member(user, code: str, person: str, *, agreed: bool = False) -> dict:
    """Retire un membre — ou en sort soi-même. Ce qui n'est partagé qu'avec le projet lui est refermé ; ce qu'il y
    avait mis y reste, à lui."""
    from django.db import transaction
    with transaction.atomic():
        project = _of(user, code)
        member = _member(project, person)                        # QUI on est se lit sur la ligne, pas sur le nom saisi
        leaving = member is not None and member.user_id == user.pk
        if not leaving:
            _managed(user, code)
        if member is None:
            raise ProjectRefused(f"« {person} » n'est pas membre de ce projet.", status=404)
        if member.user_id in _held(project):
            raise ProjectRefused('Le propriétaire et le responsable du projet en restent membres.')
        name = member.user.get_full_name() or member.user.username
        if not agreed:
            raise ProjectRefused(('Vous ne verrez plus' if leaving else f'{name} ne verra plus')
                                 + f" ce qui n'est partagé qu'avec « {project.name} ».", status=409, confirm=True)
        member.delete()                                          # le manifeste suit (`_membership_gone`)
    if not leaving:
        _tell(member.user, f"Vous n'êtes plus membre du projet « {project.name} »",
              "Ce qui n'était partagé qu'avec lui ne vous est plus ouvert. Ce que vous y aviez mis reste à vous.")
    return {'removed': member.user.username, 'name': name, 'left': leaving}


def _of(user, code: str):
    """Le projet `code`, VERROUILLÉ le temps du geste (la transaction de l'appelant) : droits, rôles et membres se lisent
    ensuite. Pour un membre, et pour le propriétaire ou le responsable désigné, qui peuvent ne pas l'être."""
    from django.db.models import Q

    from wama.common.models import Project, user_projects
    project = (Project.objects.select_for_update().filter(code=str(code or ''))
               .filter(Q(pk__in=user_projects(user)) | Q(owner=user) | Q(lead=user)).first())
    if project is None:
        raise ProjectRefused("Ce projet n'existe pas, ou vous n'en êtes pas membre.", status=404)
    return project


def _managed(user, code: str):
    project = _of(user, code)
    if not can_manage(user, project):
        raise ProjectRefused('Seuls le propriétaire et les responsables du projet en changent les membres.', status=403)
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


def _forget_manifest(sender, instance, **kwargs):
    """Un projet supprimé emporte son manifeste, qui nomme ses membres."""
    from wama.common.models import Manifest
    Manifest.objects.filter(manifest_kind='project', key=instance.code).delete()


def _membership_gone(sender, instance, **kwargs):
    """Un membre retiré (son compte supprimé, le plus souvent) sort aussi du manifeste — une fois la
    suppression faite, et seulement si le projet reste."""
    from django.db import transaction

    from wama.common.models import Project

    def rewrite():
        project = None
        try:
            with transaction.atomic():              # verrouillé : un membre ajouté au même instant y sera
                project = Project.objects.select_for_update().filter(pk=instance.project_id).first()
                if project is not None:
                    write_manifest(project)
        except Exception:                       # la suppression, elle, est faite : elle ne se défait pas
            logger.warning('[projets] manifeste de %s non réécrit', project and project.code, exc_info=True)
    transaction.on_commit(rewrite)


def connect_signals():
    """Branché par `CommonConfig.ready` : un projet et ses membres se retirent aussi hors de ce module
    (administration, compte supprimé)."""
    from django.db.models.signals import post_delete

    from wama.common.models import Project, ProjectMembership
    post_delete.connect(_forget_manifest, sender=Project, dispatch_uid='project_manifest_gone')
    post_delete.connect(_membership_gone, sender=ProjectMembership, dispatch_uid='project_member_gone')


def experiments(user, code: str) -> dict:
    """`{clé: nom}` des jeux que `user` voit et qui nomment ce projet."""
    from .user_datasets import account_rows
    return {key: row.name for key, row in account_rows(user).items()
            if code in (row.projects or []) or row.scope_project == code}
