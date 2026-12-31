"""
Les PROJETS d'un compte (`WAMA_COLLABORATION §4.9`, D4 et D5 du 2026-12-17) : tout compte en crée un, qui
lui appartient ; tant qu'il en est le seul membre, le projet est privé. Le `Project` garde les membres, les
rôles et les plafonds ; son MANIFESTE (kind `project`) en est la forme portable, écrite en base à la création
et à chaque modification, jamais au dépôt : il nomme des personnes.

Les EXPÉRIMENTATIONS d'un projet s'en dérivent (`WAMA_DATA_WORLD` point G, 4) : les manifestes `dataset` qui
le nomment, jamais une liste recopiée.

Son HISTOIRE (2026-12-29, `§2.2` et `§4.9`) — qui, quand, quoi : membres, rôles, nom, description, propriétaire,
responsable, unité — s'écrit au journal des gestes (`card_history`), à l'adresse du projet. Un seul écrivain,
`note_changes`, qui compare l'avant et l'après : le geste d'une page, de l'assistant ou de l'administration s'y dit
pareil. Il ne garde que des NUMÉROS de compte, nommés à la lecture : un compte supprimé n'y laisse pas son nom.

Sa PROPRIÉTÉ se transfère à un membre, avec son accord (2026-12-29, décision de Fabien) : la proposition est celle d'une
card dont le propriétaire se dessaisit (`ObjectGrant` de niveau `own`, `access_requests.answer_offer`), ici sans
personne après un refus. Un ADMINISTRATEUR débloque un projet qui n'est pas le sien (`as_admin`) : ses membres, leurs
rôles, sa propriété — jamais ce qui est partagé avec le projet. Chacun de ses gestes s'écrit et se dit au propriétaire.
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
        note_changes(project, {}, user)
    return project


class ProjectRefused(Refused):
    """Refus MOTIVÉ — destiné à l'utilisateur. `confirm` : ce qu'il doit avoir lu avant que le geste se fasse."""

    def __init__(self, message: str, status: int = 400, confirm: bool = False):
        super().__init__(message, status)
        self.confirm = confirm


def _runs(user, project) -> bool:
    from wama.accounts.permissions import project_managers
    return user.pk in {project.owner_id, *(person.pk for person in project_managers(project))}


def as_admin(user, project) -> bool:
    """Ce compte n'agit-il sur ce projet que parce qu'il est ADMINISTRATEUR ? Le geste s'écrit alors ainsi."""
    from wama.accounts.permissions import is_admin_tier
    return is_admin_tier(user) and not _runs(user, project)


def can_manage(user, project) -> bool:
    """Qui ajoute et retire des membres : son propriétaire et ses responsables ; un administrateur, pour débloquer."""
    return _runs(user, project) or as_admin(user, project)


def can_transfer(user, project) -> bool:
    """Qui en propose la propriété : son propriétaire ; un administrateur, pour débloquer."""
    from wama.accounts.permissions import is_admin_tier
    return user.pk == project.owner_id or is_admin_tier(user)


def _holders(project) -> list:
    """Ceux qui répondent du projet et peuvent le faire aujourd'hui : son propriétaire, puis son responsable désigné."""
    return [person for person in (project.owner, project.lead) if person is not None and person.is_active]


def can_edit(user, project) -> bool:
    """Qui en change le nom et la description : son propriétaire et le responsable désigné — ceux que la protection
    d'un projet reconnaît déjà (`protection._may_set`) ; ses responsables quand aucun des deux n'est là pour le faire."""
    named = {person.pk for person in _holders(project)}
    return user.pk in named if named else can_manage(user, project)


def update(user, code: str, *, name=None, description=None, place: str = '') -> dict:
    """Change le nom ou la description du projet (None : inchangé). Son CODE ne bouge jamais : les manifestes et les
    classeurs le désignent par lui. Le classeur de `user` qui portait l'ancien nom le suit ; ceux des autres membres
    portent le nom que chacun leur a donné."""
    from django.db import transaction

    from wama.common.models import Binder
    with transaction.atomic():
        project = _of(user, code)
        if not can_edit(user, project):
            raise ProjectRefused('Seuls le propriétaire et le responsable désigné du projet en changent le nom et la description.',
                                 status=403)
        before = facts(project)
        if name is not None and (name := ' '.join(_lines(name).split())) != project.name:
            if not name:
                raise ProjectRefused('Donnez un nom au projet.')
            if len(name) > Binder._meta.get_field('name').max_length:             # un classeur doit pouvoir le porter
                raise ProjectRefused('Ce nom est trop long.')
            project.name = name
        # Un formulaire de l'administration garde ses fins de ligne CRLF : la même description n'est pas un changement.
        if description is not None and (description := _lines(description)) != _lines(project.description):
            project.description = description
        if (project.name, _lines(project.description)) != (before['name'], before['description']):
            project.save(update_fields=['name', 'description', 'updated_at'])
            _keep_manifest(project)
        if project.name != before['name']:
            Binder.objects.filter(user=user, kind='project', subject=project.code,
                                  name=before['name']).update(name=project.name)
        changed = note_changes(project, before, user, 'admin' if as_admin(user, project) else place)
    return {'project': project.code, 'name': project.name, 'description': project.description, 'changed': bool(changed)}


def _lines(text) -> str:
    """Un texte saisi, tel qu'il se compare et se garde (PostgreSQL refuse le caractère nul)."""
    return str(text).replace('\r\n', '\n').replace('\x00', '').strip()


def _keep_manifest(project) -> None:
    """Le manifeste suit le geste, il ne l'empêche pas : un projet né dans l'administration peut porter un code qu'aucun
    manifeste n'admet (une espace). Elle le dit à qui l'enregistre ; ici, le geste se fait quand même."""
    try:
        write_manifest(project)
    except ValueError as exc:
        logger.warning('[projets] manifeste de %s non écrit : %s', project.code, exc)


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
    managed, held, offer = can_manage(user, project), _held(project), _offers(project).select_related('beneficiary').first()
    cedes, rows = can_transfer(user, project) and not _sealed_for(user, project), list(project.memberships.select_related('user').order_by('added_at', 'pk'))
    waiting = offer and (cedes or offer.beneficiary_id == user.pk)
    return {'project': project.code, 'can_add': managed and not _closed_to(user, project), 'as_admin': as_admin(user, project),
            'inside': any(m.user_id == user.pk for m in rows),
            'can_transfer': cedes and offer is None,
            'heirs': [{'username': m.user.username, 'name': _name(m.user)} for m in rows
                      if m.user_id not in (project.owner_id, user.pk) and m.user.is_active] if cedes and offer is None else [],
            'offer': {'name': _name(offer.beneficiary), 'mine': offer.beneficiary_id == user.pk, 'can_cancel': cedes,
                      'url': _answer_page(offer)} if waiting else {},
            'roles': [{'key': key, 'label': label} for key, label in ProjectMembership.ROLE_CHOICES],
            # L'identifiant de connexion ne sert qu'à un geste : il ne part qu'à qui peut le faire.
            'members': [{'username': m.user.username if managed or m.user_id == user.pk else '', 'name': m.user.get_full_name() or m.user.username,
                         'role': m.role, 'role_label': m.get_role_display(), 'me': m.user_id == user.pk,
                         'can_change': managed and m.user_id not in held and not (m.user_id == user.pk and as_admin(user, project)),
                         'can_remove': (managed or m.user_id == user.pk) and m.user_id not in held}
                        for m in rows]}


def _name(person) -> str:
    return person.get_full_name() or person.username


def sheet(user, project) -> dict:
    """La FICHE d'un projet — celle du classeur qui le désigne et, pour un administrateur, celle de sa page : il n'y lit pas
    les expérimentations d'un projet dont il n'est pas (le catalogue des jeux lui montre tous ceux de l'instance)."""
    from wama.common.models import user_projects

    from .binder_kinds import MEMBERS
    listed = [f'{_name(m.user)} ({m.get_role_display().lower()})'
              for m in project.memberships.select_related('user').order_by('added_at')]
    return {'title': project.name, 'description': project.description, 'url': '',
            'people': {'label': MEMBERS, **people(user, project)},
            'edit': {'project': project.code, 'name': project.name} if can_edit(user, project) else {},
            'history': history(project), 'rows': [
        ('Propriétaire', _name(project.owner) if project.owner_id else 'aucun'),
        ('Unité porteuse', project.owner_org.name if project.owner_org_id else ''),
        (MEMBERS, ', '.join(listed)),
        ('Expérimentations', ', '.join(sorted(experiments(user, project.code).values()))
         if project.pk in user_projects(user) else '')]}


def listed(user) -> list:
    """Les projets que ce compte peut ouvrir — tous pour un administrateur, les siens sinon —, par leur nom. `blocked` :
    plus personne n'en répond, il attend un administrateur."""
    from django.db.models import Count

    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import Project
    rows = Project.objects.select_related('owner', 'lead', 'owner_org') if is_admin_tier(user) else mine(user)
    return [{'pk': p.pk, 'key': p.code, 'name': p.name, 'owner': _name(p.owner) if p.owner_id else '',
             'members': p.people, 'blocked': not _holders(p)}
            for p in rows.annotate(people=Count('memberships', distinct=True)).order_by('name', 'pk')]


def _tell(person, title: str, body: str, kind: str = 'project_member', url: str = '') -> None:
    from django.urls import reverse

    from wama.common.utils.notifications import notify_in_app
    notify_in_app([person], kind, title, body=body, url=url or reverse('common:shares'), app='common')


def _admin_did(project, user, lines: int, told=None, holder=None) -> None:
    """Un administrateur vient d'écrire `lines` lignes d'histoire : son propriétaire (à défaut, le responsable désigné),
    ou `holder`, les reçoit — sauf s'il est déjà prévenu du geste (`told`)."""
    holder = holder or next(iter(_holders(project)), None)
    if not lines or holder is None or holder.pk in (user.pk, getattr(told, 'pk', None)):
        return
    said = ' ; '.join(line['said'] for line in reversed(history(project)['entries'][:lines]))
    _tell(holder, f"Un administrateur est intervenu sur votre projet « {project.name} »",
          f"{_name(user)} {said}. L'historique du projet le garde.")


def note_administration(project, before: dict, user) -> None:
    """Le formulaire de l'administration Django vient d'enregistrer ce projet : son histoire s'écrit, et ceux qui en
    répondaient AVANT comme ceux qui en répondent maintenant l'apprennent — il peut changer jusqu'au propriétaire."""
    from django.contrib.auth import get_user_model
    written = note_changes(project, before, user, 'admin')
    _admin_did(project, user, written)
    accounts = get_user_model().objects.filter(is_active=True).in_bulk([before[f] for f in ('owner_id', 'lead_id') if before.get(f)])
    former = accounts.get(before.get('owner_id')) or accounts.get(before.get('lead_id'))
    if former is not None and former != next(iter(_holders(project)), None):
        _admin_did(project, user, written, holder=former)


def set_member(user, code: str, person: str, role: str = '', *, agreed: bool = False, place: str = '') -> dict:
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
        by_admin = as_admin(user, project)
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
        if by_admin and someone.pk == user.pk:
            raise ProjectRefused('Un administrateur débloque un projet sans rien y prendre pour lui : un de ses responsables peut vous '
                                 + ('y ajouter.' if known is None else 'donner un autre rôle.'), status=403)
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
        new, changed, before = known is None, known is not None and known.role != role, facts(project)
        if new:
            ProjectMembership.objects.create(project=project, user=someone, role=role)
        elif changed:
            known.role = role
            known.save(update_fields=['role'])
        written = 0
        if new or changed:
            _keep_manifest(project)
            written = note_changes(project, before, user, 'admin' if by_admin else place)
    if by_admin:
        _admin_did(project, user, written, told=someone)
    said = roles[role].lower()
    if new:
        _tell(someone, f"Vous êtes membre du projet « {project.name} »",
              f"{user.get_full_name() or user.username} vous y a ajouté, avec le rôle « {said} ». Ce qui est partagé "
              "avec le projet vous est ouvert ; « Mes classeurs » peut en faire un classeur, où vous pouvez aussi le quitter.")
    elif changed:
        _tell(someone, f"Votre rôle dans le projet « {project.name} » a changé", f"Vous y avez maintenant le rôle « {said} ».")
    return {'member': someone.username, 'name': name, 'role': role, 'added': new, 'changed': changed}


def _closed_to(user, project) -> bool:
    """Ce projet est-il PROTÉGÉ, et ce compte n'y ajoute-t-il donc personne ? Qui le protège en décide ; plus personne n'en
    répond : un administrateur le débloque."""
    from .protection import describe, told_of
    return bool(told_of([project])) and not describe(project, user)['can_set'] and not (as_admin(user, project) and not _holders(project))


def _sealed_for(user, project) -> bool:
    """Ce projet est-il PROTÉGÉ, et sa propriété donc à son seul propriétaire ? Un administrateur la propose quand plus
    personne n'en répond. Relu à la réponse : on a pu le protéger depuis la proposition."""
    from .protection import told_of
    return user.pk != project.owner_id and bool(_holders(project)) and bool(told_of([project]))


def _protected(user, project) -> str:
    """Ce qu'on dit d'un projet PROTÉGÉ avant d'y ajouter quelqu'un, '' s'il ne l'est pas : c'est le partager, donc
    un geste de qui le protège, et d'une personne (`ROADMAP §16.4bis`)."""
    from .protection import DECIDED_IN_WAMA, told_of
    from .protection_context import a_person_decides
    told = told_of([project])
    if _closed_to(user, project):
        raise ProjectRefused('Ce projet est protégé : seul son propriétaire y ajoute quelqu\'un.', status=403)
    if told and not a_person_decides():
        raise ProjectRefused(DECIDED_IN_WAMA[:1].upper() + DECIDED_IN_WAMA[1:] + '.', status=403)
    return told and told[:1].upper() + told[1:] + '.'


def remove_member(user, code: str, person: str, *, agreed: bool = False, place: str = '') -> dict:
    """Retire un membre — ou en sort soi-même. Ce qui n'est partagé qu'avec le projet lui est refermé ; ce qu'il y
    avait mis y reste, à lui."""
    from django.db import transaction
    with transaction.atomic():
        project = _of(user, code)
        member = _member(project, person)                        # QUI on est se lit sur la ligne, pas sur le nom saisi
        leaving = member is not None and member.user_id == user.pk
        if not leaving:
            _managed(user, code)
        by_admin = not leaving and as_admin(user, project)
        if member is None:
            raise ProjectRefused(f"« {person} » n'est pas membre de ce projet.", status=404)
        if member.user_id in _held(project):
            raise ProjectRefused('Le propriétaire et le responsable du projet en restent membres.')
        name = member.user.get_full_name() or member.user.username
        if not agreed:
            raise ProjectRefused(('Vous ne verrez plus' if leaving else f'{name} ne verra plus')
                                 + f" ce qui n'est partagé qu'avec « {project.name} ».", status=409, confirm=True)
        before = facts(project)
        member.delete()                                          # le manifeste suit (`_membership_gone`)
        written = note_changes(project, before, user, 'admin' if by_admin else place)
    if by_admin:
        _admin_did(project, user, written)
    if not leaving:
        _tell(member.user, f"Vous n'êtes plus membre du projet « {project.name} »",
              "Ce qui n'était partagé qu'avec lui ne vous est plus ouvert. Ce que vous y aviez mis reste à vous.")
    return {'removed': member.user.username, 'name': name, 'left': leaving}


# ── Sa propriété ────────────────────────────────────────────────────────────────────────────────

def _offers(project):
    """La proposition de propriété qui attend sa réponse : une à la fois."""
    from wama.common.models import ObjectGrant
    return ObjectGrant.objects.filter(object_type=project._meta.label, object_id=project.pk, offered=True,
                                      level=ObjectGrant.LEVEL_OWN, state=ObjectGrant.STATE_OFFERED)


def _takeable(offer, project) -> bool:
    """Cette proposition peut-elle encore être ACCEPTÉE ? Son auteur a pu partir ou perdre ses droits, le projet être protégé."""
    asker = offer.granted_by
    return asker is not None and can_transfer(asker, project) and not _sealed_for(asker, project)


def _end_offers(project, told=(), gone: bool = False) -> int:
    """Clôt la proposition qui ne tient plus : l'histoire l'écrit, la personne qui l'avait reçue et celle qui l'avait faite
    l'apprennent — pas celle que le geste a faite propriétaire. `told` : les comptes que le geste prévient déjà ; `gone` : le
    projet n'existe plus. Rend le nombre de propositions closes."""
    from wama.common.models import Project

    from .access_requests import withdraw_offers
    ended = list(_offers(project).select_related('beneficiary', 'granted_by'))
    if not ended:
        return 0
    withdraw_offers(_offers(project))
    owner = Project.objects.filter(pk=project.pk).values_list('owner_id', flat=True).first()
    for offer in ended:
        heir, asker = offer.beneficiary, offer.granted_by
        if heir.pk != owner:
            _tell(heir, f'La propriété du projet « {project.name} » ne vous est plus proposée',
                  "Ce projet n'existe plus." if gone else
                  'Cette proposition ne tient plus : le projet, ou le compte qui la faisait, a changé. Rien ne change pour vous.')
        if gone:
            continue
        _note_offer(project, heir.pk, 'lapsed', asker)
        if asker is not None and asker.is_active and asker.pk not in {heir.pk, *told}:
            _tell(asker, f'Votre proposition pour le projet « {project.name} » ne tient plus',
                  f"{_name(heir)} n'avait pas répondu, et le projet a changé depuis. Sa fiche dit qui en répond.", 'ownership_returned')
    return len(ended)


def _answer_page(offer) -> str:
    from .access_requests import request_page_url
    return request_page_url(offer)


def _note_offer(project, person_id: int, step: str, user, place: str = '') -> None:
    from . import card_history
    card_history.record(project, 'transfer', {'person': person_id, 'step': step}, user=user, place=place)


def transfer(user, code: str, person: str, *, agreed: bool = False, place: str = '') -> dict:
    """PROPOSE la propriété du projet à l'un de ses membres : rien ne change avant sa réponse (`answer_transfer`). Son
    propriétaire en reste responsable. Sans `agreed`, le refus dit ce que cela donne."""
    from django.db import transaction

    from wama.accounts import limits
    from wama.common.models import ObjectGrant

    from .card_transfer import CESSION_KIND, TRANSFER_PROTECTION
    from .protection import DECIDED_IN_WAMA, told_of
    from .protection_context import a_person_decides
    with transaction.atomic():
        project = _of(user, code)
        if not can_transfer(user, project):
            raise ProjectRefused('Seul le propriétaire du projet en transfère la propriété.', status=403)
        by_admin, told, member = user.pk != project.owner_id, told_of([project]), _member(project, person)
        if _sealed_for(user, project):
            holder = _holders(project)[0]
            raise ProjectRefused('Ce projet est protégé : ' + (
                'seul son propriétaire en transfère la propriété.' if holder.pk == project.owner_id else
                f'{_name(holder)}, qui en répond, peut lever cette protection ; sa propriété se propose ensuite.'), status=403)
        if told and not a_person_decides():
            raise ProjectRefused(DECIDED_IN_WAMA[:1].upper() + DECIDED_IN_WAMA[1:] + '.', status=403)
        if member is None:
            raise ProjectRefused(f"« {person} » n'est pas membre de ce projet : ajoutez d'abord cette personne.", status=404)
        heir, name, owner = member.user, _name(member.user), project.owner
        if heir.pk == project.owner_id:
            raise ProjectRefused(f'{name} en est déjà le propriétaire.')
        if by_admin and heir.pk == user.pk:
            raise ProjectRefused("Un administrateur débloque un projet sans rien y prendre pour lui : proposez-la à un autre membre.", status=403)
        if not heir.is_active:
            raise ProjectRefused(f'Le compte de {name} est fermé.')
        if waiting := _offers(project).select_related('beneficiary').first():
            raise ProjectRefused(f'La propriété est déjà proposée à {_name(waiting.beneficiary)}, qui n\'a pas répondu : '
                                 "retirez d'abord cette proposition.", status=409)
        if not agreed:
            raise ProjectRefused(' '.join(filter(None, [
                TRANSFER_PROTECTION.format(told=told[:1].upper() + told[1:], recipient=name) if told else '',
                f'Si {name} accepte, « {project.name} » lui appartiendra, et seul son propriétaire en transfère la propriété.',
                'Vous en resterez responsable.' if owner == user else f'{_name(owner)} en restera responsable.' if owner else ''])),
                status=409, confirm=True)
        offer = ObjectGrant.objects.create(object_type=project._meta.label, object_id=project.pk, beneficiary=heir,
                                           level=ObjectGrant.LEVEL_OWN, offered=True, state=ObjectGrant.STATE_OFFERED,
                                           granted_by=user)
        _note_offer(project, heir.pk, 'offered', user, 'admin' if by_admin else place)
    days = limits.general_rule(limits.SHARE_ANSWER_DAYS)
    _tell(heir, f'{_name(user)} vous propose la propriété du projet « {project.name} »',
          f'En acceptant, vous en répondez : membres, rôles, nom{", protection" if told else ""}. '
          f'{"Son propriétaire actuel en reste responsable. " if owner else ""}Rien ne change si vous refusez, ou sans réponse sous {days} jours.',
          CESSION_KIND, _answer_page(offer))
    if by_admin:
        _admin_did(project, user, 1, told=heir)
    return {'offered': heir.username, 'name': name, 'answer_days': days}


def cancel_transfer(user, code: str, *, place: str = '') -> dict:
    """Retire la proposition de propriété qui attend encore."""
    from django.db import transaction

    from .access_requests import withdraw_offers
    with transaction.atomic():
        project = _of(user, code)
        if not can_transfer(user, project):
            raise ProjectRefused('Seul le propriétaire du projet retire cette proposition.', status=403)
        offer = _offers(project).select_related('beneficiary').first()
        if offer is None:
            raise ProjectRefused("Aucune proposition n'attend de réponse.", status=404)
        by_admin = user.pk != project.owner_id
        withdraw_offers(_offers(project))
        _note_offer(project, offer.beneficiary_id, 'withdrawn', user, 'admin' if by_admin else place)
    _tell(offer.beneficiary, f'La propriété du projet « {project.name} » ne vous est plus proposée',
          f"{_name(user)} a retiré la proposition. Vous restez membre du projet.")
    if by_admin:
        _admin_did(project, user, 1, told=offer.beneficiary)
    return {'withdrawn': offer.beneficiary.username, 'name': _name(offer.beneficiary)}


def answer_transfer(user, grant, accept: bool) -> dict:
    """Le membre à qui la propriété est proposée RÉPOND (`access_requests.answer_offer` l'y renvoie). Acceptée, le projet
    change de main avec son manifeste ; l'ancien propriétaire en est un responsable, que le nouveau peut changer."""
    from django.db import transaction

    from wama.common.models import ObjectGrant, Project

    from .access_requests import AccessRequestRefused, close_request
    from .protection import DECIDED_IN_WAMA, told_of
    from .protection_context import a_person_decides
    with transaction.atomic():
        project = Project.objects.select_for_update().filter(pk=grant.object_id).first()       # le projet d'abord, comme tout geste
        grant = ObjectGrant.objects.select_for_update().get(pk=grant.pk)
        if grant.beneficiary_id != getattr(user, 'pk', None):
            raise AccessRequestRefused('seul son destinataire répond à une proposition')
        if grant.state != ObjectGrant.STATE_OFFERED:
            raise AccessRequestRefused('cette proposition a déjà reçu une réponse, ou a été retirée')
        asker = grant.granted_by
        # Refuser reste possible quand plus rien n'est à prendre : la proposition se clôt, une autre peut se faire.
        if project is None or accept and not _takeable(grant, project):
            raise AccessRequestRefused("la propriété de ce projet n'est plus à reprendre")
        if accept and told_of([project]) and not a_person_decides():
            raise AccessRequestRefused(DECIDED_IN_WAMA)
        member = project.memberships.filter(user=user).first()
        if accept and member is None:
            raise AccessRequestRefused("vous n'êtes plus membre de ce projet")
        former = project.owner
        close_request(grant, asker, ObjectGrant.STATE_GRANTED if accept else ObjectGrant.STATE_REFUSED)
        if accept:
            before = facts(project)
            if former is not None:
                project.memberships.update_or_create(user=former, defaults={'role': 'lead'})
            member.role = 'lead'
            member.save(update_fields=['role'])
            if project.lead is None or project.lead_id == project.owner_id or not project.lead.is_active:
                project.lead = user                # le responsable désigné l'était comme propriétaire, ou n'est plus là
            project.owner = user
            project.save(update_fields=['owner', 'lead', 'updated_at'])
            _keep_manifest(project)
            note_changes(project, before, user, accepted=True)
        else:
            _note_offer(project, user.pk, 'refused', user)
    if accept:
        kept = "Vous en restez responsable." if former is not None else ''
        for person in {p.pk: p for p in (former, asker) if p is not None and p.is_active and p.pk != user.pk}.values():
            _tell(person, f'{_name(user)} est maintenant propriétaire du projet « {project.name} »',
                  kept if person == former else 'Votre proposition est acceptée.', 'ownership_taken')
        for row in project.memberships.select_related('user').exclude(user__in=[p for p in (user, former, asker) if p]):
            if row.user.is_active:
                _tell(row.user, f'Le projet « {project.name} » a changé de propriétaire',
                      f'{_name(user)} en est maintenant le propriétaire. Votre rôle et vos accès ne changent pas.', 'ownership_changed')
    else:
        _tell_returned(project, asker, f'{_name(user)} a refusé la propriété du projet « {project.name} »')
    return {'state': grant.state}


def take_on(user, project) -> None:
    """`user` reprend le projet que laisse un compte supprimé et dont personne d'autre n'est membre
    (`accounts/closure_holdings`) : rien n'y est à d'autres, il en est le propriétaire et le responsable. À appeler dans
    une transaction, le projet verrouillé."""
    before = facts(project)
    project.memberships.update_or_create(user=user, defaults={'role': 'lead'})
    project.owner = project.lead = user
    project.save(update_fields=['owner', 'lead', 'updated_at'])
    _keep_manifest(project)
    note_changes(project, before, user, accepted=True)


def _tell_returned(project, asker, title: str) -> None:
    """Une proposition close sans accord : dite à qui l'a faite et, si c'est un administrateur, au propriétaire aussi."""
    for person in {p.pk: p for p in (asker, project.owner) if p is not None and p.is_active}.values():
        _tell(person, title, "Rien ne change. La propriété peut être proposée à quelqu'un d'autre, depuis la fiche du projet.",
              'ownership_returned')


def transfer_deadlines(now) -> dict:
    """Les propositions de propriété de projet sans réponse, chaque nuit (`card_transfer.answer_deadlines`) : relancées une
    fois, puis closes — le silence ne vaut jamais accord. Rend les comptes."""
    from datetime import timedelta

    from django.db import transaction

    from wama.accounts import limits
    from wama.common.models import Notification, ObjectGrant, Project

    from .access_requests import withdraw_offers
    from .card_transfer import REMINDER_KIND
    days, remind = limits.general_rule(limits.SHARE_ANSWER_DAYS), limits.general_rule(limits.SHARE_REMINDER_DAYS)
    done = {'reminded': 0, 'expired': 0}
    for pk in ObjectGrant.objects.filter(object_type=Project._meta.label, offered=True, level=ObjectGrant.LEVEL_OWN,
                                         state=ObjectGrant.STATE_OFFERED).values_list('object_id', flat=True):
        with transaction.atomic():
            project = Project.objects.select_for_update().filter(pk=pk).first()
            offer = _offers(project).select_related('beneficiary', 'granted_by').first() if project else None
            if offer is None:
                continue                          # projet disparu (`forget_orphans` la clôt), ou réponse à l'instant
            if not _takeable(offer, project):
                done['expired'] += _end_offers(project)
                continue
            age, url, heir = now - offer.created_at, _answer_page(offer), offer.beneficiary
            if age >= timedelta(days=days):
                withdraw_offers(_offers(project))
                _note_offer(project, heir.pk, 'expired', offer.granted_by)
                _tell(heir, f'Délai dépassé pour la propriété du projet « {project.name} »',
                      'Sans réponse, la proposition est close. Rien ne change pour vous.', 'ownership_expired', url)
                _tell_returned(project, offer.granted_by, f"{_name(heir)} n'a pas répondu : le projet « {project.name} » ne change pas de propriétaire")
                done['expired'] += 1
            elif age >= timedelta(days=remind) and not Notification.objects.filter(
                    recipient=heir, kind=REMINDER_KIND, url=url).exists():
                _tell(heir, f'Rappel : la propriété du projet « {project.name} » vous est proposée',
                      f'Sans réponse sous {days - age.days} jour(s), la proposition est close.', REMINDER_KIND, url)
                done['reminded'] += 1
    return done


def _of(user, code: str):
    """Le projet `code`, VERROUILLÉ le temps du geste (la transaction de l'appelant) : droits, rôles et membres se lisent
    ensuite. Pour un membre, pour le propriétaire ou le responsable désigné, qui peuvent ne pas l'être, et pour un
    administrateur."""
    from django.db.models import Q

    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import Project, user_projects
    open_to = Q() if is_admin_tier(user) else Q(pk__in=user_projects(user)) | Q(owner=user) | Q(lead=user)
    project = Project.objects.select_for_update().filter(open_to, code=str(code or '')).first()
    if project is None:
        raise ProjectRefused("Ce projet n'existe pas, ou vous n'en êtes pas membre.", status=404)
    return project


def _managed(user, code: str):
    project = _of(user, code)
    if not can_manage(user, project):
        raise ProjectRefused('Seuls le propriétaire et les responsables du projet en changent les membres.', status=403)
    return project


# ── Son histoire ────────────────────────────────────────────────────────────────────────────────

#: Ce que l'histoire suit de la ligne du projet ; ses membres s'y ajoutent.
FOLLOWED = ('name', 'description', 'owner_org_id', 'owner_id', 'lead_id')
#: Ce que la fiche en montre, du plus récent au plus ancien ; `total` dit le reste.
SHOWN = 50


def facts(project) -> dict:
    """L'état que l'histoire compare, relu en BASE : l'objet en main porte peut-être déjà ce qu'on change."""
    from wama.common.models import Project, ProjectMembership
    row = Project.objects.filter(pk=project.pk).values(*FOLLOWED).first() or {}
    return {**row, 'description': _lines(row.get('description', '')),
            'members': dict(ProjectMembership.objects.filter(project_id=project.pk).values_list('user_id', 'role'))}


def note_changes(project, before: dict, user, place: str = '', accepted: bool = False) -> int:
    """Écrit au journal ce qui a changé depuis `before` (`facts`, pris avant le geste ; `{}` : le projet naît). À
    appeler dans la transaction du geste. `accepted` : `user` a accepté la propriété qu'on lui proposait. Un projet qui
    change de propriétaire, d'où que vienne le geste, n'est plus proposé à personne. Rend le nombre de lignes écrites."""
    from . import card_history
    now, lines = facts(project), []
    if before:
        lines += [(field, {'before': before[field], 'after': now[field]}) for field in FOLLOWED if before[field] != now[field]]
        held = before['members']
        if before['owner_id'] != now['owner_id']:
            _end_offers(project, told=(before['owner_id'], user.pk))     # acceptée, elle n'attend plus : rien à clore
            if accepted:
                lines = [(field, {**gesture, **({'accepted': True} if field == 'owner_id' else {})}) for field, gesture in lines]
    else:                      # il naît avec son auteur, propriétaire et responsable : le reste se dit
        lines.append(('created', {'name': now['name']}))
        own = now['owner_id'] == now['lead_id'] == user.pk
        lines += [(field, {'before': None, 'after': now[field]}) for field in ('owner_org_id', 'owner_id', 'lead_id')
                  if now[field] and (field == 'owner_org_id' or not own)]
        held = {user.pk: 'lead'} if own and now['members'].get(user.pk) == 'lead' else {}
    # `left` s'écrit : qui a fait le geste ne se relit plus une fois son compte supprimé.
    lines += [('members', {'person': pk, 'before': held.get(pk, ''), 'after': now['members'].get(pk, ''),
                           **({'left': True} if pk == user.pk and pk not in now['members'] else {})})
              for pk in sorted({*held, *now['members']}) if held.get(pk) != now['members'].get(pk)]
    for target, gesture in lines:
        card_history.record(project, target, gesture, user=user, place=place)
    return len(lines)


def history(project) -> dict:
    """`{'total', 'entries': [{'at', 'by', 'said', 'place'}]}`, du plus récent au plus ancien — pour ses membres, tous :
    il nomme aussi ceux qui en sont sortis et l'administrateur qui y a touché. À l'appelant de n'ouvrir que les projets
    du compte."""
    from django.contrib.auth import get_user_model
    from django.utils import timezone

    from wama.common.models import CardGesture, OrgUnit, ProjectMembership

    from . import card_history
    from .process_runs import address
    if not card_history.ready():
        return {'total': 0, 'entries': []}
    found = CardGesture.objects.filter(**address(project), version=0)
    rows = list(found.select_related('user').order_by('-seq')[:SHOWN])
    accounts, units = set(), set()
    for row in rows:
        if row.target in ('members', 'transfer'):
            accounts.add(row.gesture.get('person'))
        elif row.target in ('owner_id', 'lead_id', 'owner_org_id'):
            (units if row.target == 'owner_org_id' else accounts).update((row.gesture.get('before'), row.gesture.get('after')))
    names = {u.pk: u.get_full_name() or u.username for u in get_user_model().objects.filter(pk__in=accounts - {None})}
    labels = dict(OrgUnit.objects.filter(pk__in=units - {None}).values_list('pk', 'name'))
    roles = {key: label.lower() for key, label in ProjectMembership.ROLE_CHOICES}

    def said(row) -> str:
        was, now = row.gesture.get('before'), row.gesture.get('after')
        if row.gesture.get('closed'):
            return {'members': "ne fait plus partie du projet : son compte n'existe plus",
                    'owner_id': "n'en est plus le propriétaire : son compte n'existe plus",
                    'lead_id': "n'en est plus le responsable : son compte n'existe plus",
                    'owner_org_id': "ne porte plus le projet : elle n'existe plus"}[row.target]
        if row.target == 'created':
            return f"a créé le projet « {row.gesture.get('name', '')} »"
        if row.target == 'name':
            return f'a renommé le projet : « {was} » → « {now} »'
        if row.target == 'description':
            return 'a changé la description' if now else 'a retiré la description'
        if row.target == 'members':
            person = names.get(row.gesture.get('person'), 'un compte supprimé')
            if not now:
                return 'a quitté le projet' if row.gesture.get('left') else f'a retiré {person}'
            return (f'a changé le rôle de {person} : {roles.get(was, was)} → {roles.get(now, now)}' if was
                    else f'a ajouté {person} ({roles.get(now, now)})')
        if row.target == 'transfer':
            person = names.get(row.gesture.get('person'), 'un compte supprimé')
            return {'offered': f'a proposé la propriété du projet à {person}',
                    'withdrawn': f'a retiré sa proposition de propriété à {person}',
                    'refused': 'a refusé la propriété du projet',
                    'lapsed': f'ne propose plus la propriété du projet à {person} : la proposition ne tenait plus',
                    'expired': f"n'a pas eu de réponse de {person}, à qui la propriété était proposée"}[row.gesture['step']]
        if row.gesture.get('accepted'):
            return 'a accepté la propriété du projet' + (f', que tenait {names.get(was, "un compte supprimé")}' if was else '')
        held, gone, what = ((labels, 'une unité supprimée', "l'unité porteuse") if row.target == 'owner_org_id' else
                            (names, 'un compte supprimé', 'le propriétaire' if row.target == 'owner_id' else 'le responsable'))
        shown = [held.get(pk, gone) if pk else 'aucun' for pk in (was, now)]
        return f'a changé {what} : {shown[0]} → {shown[1]}'

    def author(row) -> str:
        if row.user_id:
            return row.user.get_full_name() or row.user.username
        return 'Une unité supprimée' if row.target == 'owner_org_id' and row.gesture.get('closed') else 'Un compte supprimé'
    return {'total': found.count(), 'entries': [
        {'at': timezone.localtime(row.created_at).strftime('%d/%m/%Y %H:%M'),
         'by': author(row), 'said': said(row), 'place': card_history.PLACES.get(row.place, '')} for row in rows]}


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
    """Un projet supprimé emporte son manifeste, qui nomme ses membres, et son histoire ; sa propriété n'est plus à prendre."""
    from wama.common.models import Manifest

    from . import card_history
    _end_offers(instance, gone=True)
    card_history.forget(instance)
    Manifest.objects.filter(manifest_kind='project', key=instance.code).delete()


def _membership_gone(sender, instance, **kwargs):
    """Un membre retiré (son compte supprimé, le plus souvent) sort aussi du manifeste — une fois la
    suppression faite, et seulement si le projet reste. Un compte supprimé s'écrit ici dans l'histoire : personne n'a
    fait le geste de le retirer."""
    from django.contrib.auth import get_user_model
    from django.db import transaction

    from wama.common.models import Project

    from . import card_history
    from .access_requests import withdraw_offers

    def rewrite():
        project = None
        try:
            with transaction.atomic():              # verrouillé : un membre ajouté au même instant y sera
                project = Project.objects.select_for_update().filter(pk=instance.project_id).first()
                if project is not None:
                    if not get_user_model().objects.filter(pk=instance.user_id).exists():
                        card_history.record(project, 'members', {'person': instance.user_id, 'before': instance.role,
                                                                 'after': '', 'closed': True})
                    if not project.memberships.filter(user_id=instance.user_id).exists():
                        withdraw_offers(_offers(project).filter(beneficiary_id=instance.user_id))
                    _keep_manifest(project)
        except Exception:                       # la suppression, elle, est faite : elle ne se défait pas
            logger.warning('[projets] manifeste de %s non réécrit', project and project.code, exc_info=True)
    transaction.on_commit(rewrite)


def _holder_going(sender, instance, **kwargs):
    """Un compte ou une unité qu'on supprime laisse vide, dans la ligne du projet, la place qu'il y tenait : l'histoire le
    dit, une fois la suppression faite."""
    from django.db import transaction
    from django.db.models import Q

    from wama.common.models import ObjectGrant, OrgUnit, Project

    from . import card_history
    fields = ('owner_org_id',) if sender is OrgUnit else ('owner_id', 'lead_id')
    held = [(pk, field) for pk, *kept in Project.objects.filter(
        Q(*((field, instance.pk) for field in fields), _connector=Q.OR)).values_list('pk', *fields)
        for field, value in zip(fields, kept) if value == instance.pk]
    gone = instance.pk
    # La propriété que ce compte proposait n'est plus à prendre.
    asked = [] if sender is OrgUnit else list(ObjectGrant.objects.filter(
        object_type=Project._meta.label, offered=True, level=ObjectGrant.LEVEL_OWN, state=ObjectGrant.STATE_OFFERED,
        granted_by_id=instance.pk).values_list('object_id', flat=True))

    def note():
        for pk, field in held:
            project = Project.objects.filter(pk=pk).first()
            if project is not None:
                card_history.record(project, field, {'before': gone, 'after': None, 'closed': True})
        for project in Project.objects.filter(pk__in=asked):
            _end_offers(project)
    if held or asked:
        transaction.on_commit(note, robust=True)               # la suppression, elle, est faite


def connect_signals():
    """Branché par `CommonConfig.ready` : un projet et ses membres se retirent aussi hors de ce module
    (administration, compte supprimé)."""
    from django.contrib.auth import get_user_model
    from django.db.models.signals import post_delete, pre_delete

    from wama.common.models import OrgUnit, Project, ProjectMembership
    post_delete.connect(_forget_manifest, sender=Project, dispatch_uid='project_manifest_gone')
    post_delete.connect(_membership_gone, sender=ProjectMembership, dispatch_uid='project_member_gone')
    pre_delete.connect(_holder_going, sender=get_user_model(), dispatch_uid='project_holder_gone')
    pre_delete.connect(_holder_going, sender=OrgUnit, dispatch_uid='project_unit_gone')


def experiments(user, code: str) -> dict:
    """`{clé: nom}` des jeux que `user` voit et qui nomment ce projet."""
    from .user_datasets import account_rows
    return {key: row.name for key, row in account_rows(user).items()
            if code in (row.projects or []) or row.scope_project == code}
