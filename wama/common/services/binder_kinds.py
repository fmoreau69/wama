"""
Les TYPES de classeur (`WAMA_COLLABORATION §4.9`, étape 2, 2026-12-24) — UNE déclaration, lue par le service
des classeurs, sa page, son menu et l'assistant.

Un type change la FICHE du classeur, jamais ce qui s'y classe ni les droits. Il désigne un MANIFESTE
(`manifest_kind`), par sa clé (`Binder.subject`) : le projet ses membres, l'expérimentation son plan et
l'emplacement de ses données. La fiche se relit à chaque affichage, avec ce que le compte voit aujourd'hui :
rien n'en est recopié dans le classeur.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

FREE = 'free'


@dataclass(frozen=True)
class BinderKind:
    key: str
    label: str
    icon: str
    description: str
    #: Le kind de manifeste désigné ; vide : aucun, donc aucune fiche.
    manifest_kind: str = ''
    #: `(user) -> {clé: nom}` — ce que ce compte peut désigner.
    subjects: Optional[Callable] = None
    #: `(user, clé) -> {'title', 'description', 'rows': [(libellé, valeur)], 'url'}` ; appelée sur une clé
    #: de `subjects` seulement. Facultatifs : `people`, des membres et leurs gestes (`projects.people`), sous leur
    #: libellé ; `edit`, ce que ce compte peut y changer ; `history`, qui y a changé quoi (`projects.history`).
    sheet: Optional[Callable] = None
    #: `(user, nom) -> clé` — créer ce qu'il désigne ; None : il se dépose sur la page de `registry`.
    create: Optional[Callable] = None
    create_label: str = ''
    registry: str = ''


def _registry_page(key: str) -> str:
    from django.urls import reverse

    from wama.common.registries import REGISTRIES
    return reverse(REGISTRIES[key].url_name) if key else ''


MEMBERS = 'Membres'


# ── Projet ───────────────────────────────────────────────────────────────────────────────────────

def _projects(user) -> dict:
    from . import projects
    return {p.code: p.name for p in projects.mine(user)}


def _create_project(user, name) -> str:
    from . import projects
    return projects.create(user, name).code


def _project_sheet(user, code) -> dict:
    from . import projects
    project = projects.mine(user).get(code=code)
    people = [f"{m.user.get_full_name() or m.user.username} ({m.get_role_display().lower()})"
              for m in project.memberships.select_related('user').order_by('added_at')]
    return {'title': project.name, 'description': project.description, 'url': '',
            'people': {'label': MEMBERS, **projects.people(user, project)},
            'edit': {'project': project.code, 'name': project.name} if projects.can_edit(user, project) else {},
            'history': projects.history(project), 'rows': [
        ('Unité porteuse', project.owner_org.name if project.owner_org_id else ''),
        (MEMBERS, ', '.join(people)),
        ('Expérimentations', ', '.join(sorted(projects.experiments(user, code).values())))]}


# ── Expérimentation ──────────────────────────────────────────────────────────────────────────────

def _experiments(user) -> dict:
    """Les jeux du compte et ceux qu'on lui ouvre, puis ceux du dépôt qui déclarent un plan d'expérience
    (`axes`) : un corpus d'images d'entraînement n'est pas une expérimentation."""
    from .datasets import manifests
    from .user_datasets import account_rows
    return {**{key: m.get('name') or key for key, m in manifests().items()
               if (m.get('body') or {}).get('axes')},
            **{key: row.name for key, row in account_rows(user).items()}}


def _experiment_sheet(user, key) -> dict:
    from .datasets import cards
    card = next(c for c in cards(user=user) if c['key'] == key)
    return {'title': card['name'], 'description': card['description'], 'url': _registry_page('datasets'),
            'rows': [('Plan d\'expérience', ', '.join(_axes(user, key))),
                     ('Sujets', ', '.join(card['subjects_label'])),
                     ('Données personnelles', card['personal_data_label']),
                     ('Licence', '' if card['license'] == 'unknown' else card['license']),
                     ('Emplacement des données', card['location'])]}


def _axes(user, key) -> list:
    from .datasets import manifests
    from .user_datasets import account_rows
    corpus = manifests()
    body = (corpus[key].get('body') if key in corpus else account_rows(user)[key].body) or {}
    return [str(axis.get('label') or axis.get('key')) for axis in body.get('axes') or []]


KINDS = {kind.key: kind for kind in (
    BinderKind(FREE, 'Libre', 'fa-folder', "Un rangement, sans fiche."),
    BinderKind('project', 'Projet', 'fa-diagram-project', "Un projet : ses membres et ses expérimentations.",
               manifest_kind='project', subjects=_projects, sheet=_project_sheet, create=_create_project,
               create_label='Nouveau projet…'),
    BinderKind('experiment', 'Expérimentation', 'fa-flask',
               "Une expérimentation : son plan d'expérience et l'emplacement de ses données.",
               manifest_kind='dataset', subjects=_experiments, sheet=_experiment_sheet,
               registry='datasets'),
)}


def kind_of(row) -> BinderKind:
    """Le type d'un classeur ; un type retiré depuis se lit « libre »."""
    return KINDS.get(row.kind, KINDS[FREE])


def offered(user) -> list:
    """Ce que le menu et l'assistant proposent : chaque type et ce que le compte peut y désigner."""
    return [{'key': k.key, 'label': k.label, 'icon': k.icon, 'description': k.description,
             'subjects': [{'key': key, 'name': name} for key, name in
                          sorted(k.subjects(user).items(), key=lambda s: s[1].lower())] if k.subjects else [],
             'create_label': k.create_label,
             'deposit_url': _registry_page(k.registry)} for k in KINDS.values()]


def sheet_of(user, row) -> dict:
    """La fiche du classeur, `{}` pour un libre ; `{'missing': motif}` quand ce qu'il désigne n'existe plus
    ou n'est plus ouvert au compte."""
    kind = kind_of(row)
    if kind.sheet is None:
        return {}
    if row.subject not in kind.subjects(user):
        return {'missing': f"Ce que désigne ce classeur ({kind.label.lower()}) n'existe plus, ou ne vous "
                           "est plus ouvert."}
    found = kind.sheet(user, row.subject)
    return {**found, 'rows': [{'label': label, 'value': value} for label, value in found['rows'] if value]}
