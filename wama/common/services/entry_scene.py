"""La SCÈNE de ce qui entre dans WAMA (2026-12-29) — le jumeau, pour les ÉLÉMENTS, du schéma des droits.

Demande de Fabien : *« un schéma 3D complet regroupant les niveaux, les partages, les éléments qui peuvent y entrer et
intégrer WAMA […] en précisant leurs registres et leur sécurisation […] pour pouvoir visualiser ce qui peut être
partagé de ce qui ne le peut pas »*. Une montagne tronquée : au pied, ce qu'un compte apporte, privé ; un étage par
niveau (une personne, un projet, une unité, tous) ; sur le plateau, le système. Chaque FAMILLE d'éléments est une
étoile, et un chemin monte de la sienne : une perle pleine là où elle peut aller, creuse là où elle ne va pas. Ce que
WAMA seul déclare naît sur le plateau. Un point orange autour d'une étoile est un manque ; ce qu'une famille ne fait
pas par DÉCISION se dit à part, avec la décision (`Registry.decided`).

RIEN N'EST ÉCRIT ICI D'UNE FAMILLE : la provenance, les modes, les portées, la protection, l'ajout et le sort à la
suppression d'un compte sont ceux de son registre (`registries.Registry`) ; les éléments de travail (cards, sessions,
exécutions, médias) sont ceux que lit la suppression d'un compte (`closure.element_models`), groupés par monde. Un
registre neuf y entre sans une ligne, et ce qu'il ne déclare pas s'y voit."""
from __future__ import annotations

from wama.common.models import ScopedVisibility

PRIVATE, PERSON, SYSTEM_LEVEL = ScopedVisibility.VIS_PRIVATE, 'person', 'system'
#: Les étages, du pied au plateau : `(clé, nom, ce qu'il veut dire)`. Les portées sont celles de `ScopedVisibility`.
LEVELS = (
    (PRIVATE, 'Privé', 'à son auteur seul'),
    (PERSON, 'Une personne', 'lecture, modification, collaboration'),
    (ScopedVisibility.VIS_PROJECT, 'Un projet', 'ses membres'),
    (ScopedVisibility.VIS_UNIT, 'Une unité', 'équipe, laboratoire…'),
    (ScopedVisibility.VIS_PUBLIC, 'Tous', 'tous les comptes'),
    (SYSTEM_LEVEL, 'Système', 'à WAMA, sans auteur'),
)
#: La montagne : rayon du pied et du plateau, hauteur d'un étage.
FOOT, PLATEAU, STOREY = 21, 11, 3.6
WORK = 'work'


def _reach(modes, scopes, promotable) -> dict:
    """`{étage: vrai|faux}` — privé toujours ; une personne si la famille se partage ; les portées qu'elle offre."""
    scopes = set(scopes or [key for key, *_ in LEVELS[2:5]]) if modes else set()
    return {PRIVATE: True, PERSON: bool(modes), **{key: key in scopes for key, *_ in LEVELS[2:5]},
            SYSTEM_LEVEL: promotable}


def _promotable(model) -> bool:
    """Une ligne au propriétaire FACULTATIF peut devenir système (la règle d'`access_requests.promotion_family`)."""
    return any(f.name == 'owner' and f.null for f in model._meta.concrete_fields)


def _registry_family(registry) -> dict:
    from wama.common.registries import (CARRIED, FOLLOWS, MIXED, PROVENANCES, TO_CARRY, WHEN_ACCOUNT_CLOSES, _count,
                                        family_rows)
    carried = registry.provenance in CARRIED
    model = family_rows(registry).model if carried else None
    decided, own = dict(registry.decided), {level: True for level, _how in registry.own_levels}
    gaps = list(registry.missing)
    if carried and not registry.share_modes and 'share' not in decided:
        gaps.append("Ne se partage pas : aucun geste ne le propose.")
    if carried and not registry.protection and 'protection' not in decided:
        gaps.append("Ne se protège pas : ni verrou, ni « données sensibles ».")
    if not registry.url_name:
        gaps.append("N'a pas de page.")
    return {'key': registry.key, 'name': registry.label, 'provenance': registry.provenance,
            'whose': PROVENANCES[registry.provenance], 'text': registry.description, 'size': _count(registry),
            'modes': registry.share_modes, 'protection': registry.protection, 'gaps': gaps, 'decided': tuple(decided.values()),
            'reach': {**_reach(registry.share_modes, registry.share_scopes, _promotable(model)), **own} if carried else
            own or {PRIVATE: True} if registry.provenance == TO_CARRY else {},
            'planned': dict(registry.planned_levels),
            'said': {**dict(registry.own_levels), **({ScopedVisibility.VIS_UNIT: "l'unité principale du compte"}
                                                     if registry.share_main_unit_only else {})},
            'offered': registry.provenance == MIXED and bool(registry.share_modes),
            'accept': registry.share_needs_acceptance, 'adds': registry.adds, 'url_name': registry.url_name,
            'manifest': registry.manifest_kind, 'source': registry.source,
            'closing': WHEN_ACCOUNT_CLOSES[registry.when_account_closes or FOLLOWS]
            if carried or registry.when_account_closes else ''}


def _work_families(user) -> list:
    """Les éléments de TRAVAIL : une étoile par monde et par façon de se partager, ses apps au volet — sans celles du bac à
    sable que `user` n'ouvre pas : leur nom même ne se dit pas (`accounts/app_access`)."""
    from wama.accounts.app_access import sandbox_decision, sandbox_facts
    from wama.accounts.closure import element_models, movable
    from wama.common.app_registry import WORLD_SECTIONS, app_identity, app_world
    from wama.common.registries import FOLLOWS, WHEN_ACCOUNT_CLOSES
    from wama.common.services.protection import offered_levels
    from wama.common.services.sharing import SHARE_MODES, instance_registry
    from wama.common.utils.preview_registry import PreviewRegistry
    cards = {PreviewRegistry.get_model(key) for key in PreviewRegistry.list_registered()}
    grouped, facts = {}, sandbox_facts(user)
    for model in element_models():
        if instance_registry(model) is not None:               # une famille de registre : déjà une étoile
            continue
        if sandbox_decision(user, model._meta.app_label, *facts) is False:
            continue
        world = app_world(model._meta.app_label) or 'media'
        # `UNSHARED_BY_DECISION` : le modèle dit pourquoi il ne se partage pas, quand c'est voulu.
        grouped.setdefault((world, model in cards, offered_levels(model), movable(model),
                            getattr(model, 'UNSHARED_BY_DECISION', '')), []).append(model)
    found = []
    for (world, shared, protection, moves, decided), models in grouped.items():
        of_world = WORLD_SECTIONS.get(world, {}).get('label', world)
        apps = sorted({app_identity(m._meta.app_label)['label'] for m in models})
        name = (f"Cards et lots · {of_world}" if len(apps) > 1 else apps[0]) if shared else f"Travail · {', '.join(apps)}"
        gaps = [] if shared or decided else ["Ne se partage pas : aucune file ne le montre à quelqu'un d'autre."]
        if not protection:
            gaps.append("Ne se protège pas : ni verrou, ni « données sensibles ».")
        if not moves:
            gaps.append("Ne passe pas à un autre compte : à la suppression du sien, elle s'efface ou elle le retient.")
        modes = tuple(m['key'] for m in SHARE_MODES) if shared else ()
        found.append({'key': f"work-{world}-{'cards' if shared else models[0]._meta.label_lower.replace('.', '-')}",
                      'name': name, 'provenance': WORK,
                      'whose': "À son auteur — ce qu'un compte dépose et ce que WAMA en fait",
                      'size': sum(m._default_manager.count() for m in models),
                      'text': "Un élément de travail : une entrée, ses réglages, ses résultats.", 'apps': apps,
                      'modes': modes, 'protection': protection, 'gaps': gaps, 'reach': _reach(modes, (), False),
                      'decided': (decided,) if decided else (), 'planned': {}, 'said': {}, 'offered': shared, 'person': any(hasattr(m, 'share_consent_subject') for m in models),
                      'accept': False, 'adds': (), 'url_name': '', 'manifest': '', 'source': '',
                      'closing': WHEN_ACCOUNT_CLOSES[FOLLOWS] if moves else
                      "s'efface si l'on choisit de tout effacer ; sinon elle retient le compte jusqu'à ce qu'on l'efface"})
    return found


def _projects() -> dict:
    """Un projet n'est ni une card ni la ligne d'un registre : il EST un niveau. On y entre comme membre."""
    from wama.common.models import Project
    from wama.common.services.protection import offered_levels
    return {'key': 'projects', 'name': 'Projets', 'provenance': WORK, 'size': Project.objects.count(),
            'whose': "À qui l'a créé — ses membres y ont chacun un rôle",
            'text': "Un projet réunit des personnes, d'une unité ou de plusieurs ; ce qui lui est partagé l'est à ses membres.",
            'modes': (), 'said': {PERSON: 'comme membre, avec un rôle'}, 'offered': False, 'protection': offered_levels(Project), 'gaps': [],
            'decided': (), 'planned': {},
            'reach': {PRIVATE: True, PERSON: True}, 'accept': False, 'adds': (), 'url_name': 'common:projects',
            'manifest': 'project', 'source': '', 'closing': 'reste à ses membres ; un administrateur en propose la propriété'}


def families(user=None) -> list:
    """Toutes les familles d'éléments de WAMA — éléments de travail et projets, puis registres."""
    from wama.common.registries import REGISTRIES
    return _work_families(user) + [_projects()] + [_registry_family(r) for r in REGISTRIES.values()]


def _summit(family) -> str:
    """Le plus haut étage où elle peut aller, en un mot."""
    names = {key: name for key, name, _sub in LEVELS}
    reached = [key for key, *_ in LEVELS if family['reach'].get(key)]
    return names[reached[-1]] if reached else names[SYSTEM_LEVEL]


def _foot(family) -> str:
    """L'étage où elle naît : privé, sauf une famille dont rien n'est privé (une librairie : installée, elle est à tous)."""
    return next(key for key, *_ in LEVELS if family['reach'].get(key))


def _detail(family, user) -> dict:
    from django.urls import NoReverseMatch, reverse

    from wama.accounts.permissions import can_open_page
    from wama.common.additions import ADDITIONS
    from wama.common.services.protection import LABELS, MEANS
    from wama.common.services.sharing import share_mode
    modes = ', '.join(share_mode(m)['label'].lower() for m in family['modes'])
    system_only = not family['reach']

    def said(key, on):
        if not on:
            return family['planned'].get(key, 'non')
        if key in family['said']:
            return family['said'][key]
        if key == PERSON:
            return modes + (' — la personne accepte d’abord' if family['accept'] else '')
        return "après la vérification d'un administrateur" if key == SYSTEM_LEVEL else 'oui'
    levels = ([['Système', 'déclaré par WAMA, sans auteur : rien à partager']] if system_only else
              [[name, said(key, family['reach'].get(key))] for key, name, _sub in LEVELS])
    enters = [{'text': ADDITIONS[key].label} for key in family['adds'] if key in ADDITIONS]
    if family['manifest']:
        enters.append({'text': f"Son manifeste ({family['manifest']})"})
    if family['source']:
        enters.append({'text': 'Lu de', 'note': family['source'].replace('`', '')})
    sections = [
        {'title': 'Ce qui manque', 'type': 'list', 'items': [{'text': gap} for gap in family['gaps']]}] if family['gaps'] else []
    if family['decided']:
        sections.append({'title': 'Ce qui est décidé', 'type': 'list', 'items': [{'text': why} for why in family['decided']]})
    sections += [
        {'title': 'Jusqu’où il va', 'type': 'kv', 'rows': levels},
        {'title': 'Sécurisation', 'type': 'list',
         'items': [{'text': LABELS[level], 'note': MEANS[level]} for level in family['protection']]
         + ([{'text': "L'accord de la personne", 'note': "exigé quand l'élément porte sa voix ou son visage"}] if family.get('person') else []),
         'empty': 'Rien à protéger : il ne porte la donnée d’aucun compte.' if system_only else 'Ne se protège pas.'}]
    if family.get('apps'):
        sections.append({'title': 'Où', 'type': 'list', 'items': [{'text': app} for app in family['apps']]})
    if enters:
        sections.append({'title': 'Comment il entre', 'type': 'list', 'items': enters})
    if family['closing']:
        sections.append({'title': 'Si son compte est supprimé', 'type': 'list', 'items': [{'text': family['closing'][:1].upper() + family['closing'][1:]}],
                         **({'note': 'Un élément partagé est d’abord proposé à ceux qui l’ont reçu.'} if family['offered'] else {})})
    detail = {'text': family['text'], 'sections': sections,
              'badges': [{'text': family['whose'].split(' — ')[0], 'color': f"--wc-origin-{family['provenance']}"}]
              + ([{'text': f"{len(family['gaps'])} à compléter", 'color': '--wc-gap'}] if family['gaps'] else [])}
    try:
        url = reverse(family['url_name']) if family['url_name'] else ''
    except NoReverseMatch:
        url = ''
    if url and can_open_page(user, 'public', url):
        detail.update(url=url, url_label='Ouvrir sa page')
    return detail


def entry_scene(user=None) -> dict:
    """Le contrat de la scène (`common/scenes.py`) : les étages, une étoile par famille, son chemin."""
    from wama.common.services.protection import SENSITIVE
    found = families(user)
    order = [WORK, 'owned', 'mixed', 'to_carry']
    climbing = sorted((f for f in found if f['reach']), key=lambda f: (order.index(f['provenance']), f['name']))
    system = sorted((f for f in found if not f['reach']), key=lambda f: f['name'])
    turn = {f['key']: i / len(climbing) for i, f in enumerate(climbing)}
    turn.update({f['key']: i / len(system) for i, f in enumerate(system)})
    nodes = [{
        'id': f['key'], 'kind': 'family', 'name': f['name'], 'handle': f['key'], 'size': min(f['size'], 60),
        'sub': f"jusqu'à « {_summit(f)} »" if f['reach'] else '',
        'at': {'level': _foot(f), 'turn': turn[f['key']]} if f['reach']
        else {'level': 'crown', 'turn': turn[f['key']], 'lift': (i % 3) * 1.5},
        'front_label': not f['reach'],                              # le plateau est serré : un nom, de face
        'cats': {'origin': f['provenance'], 'gap': 'gap' if f['gaps'] else 'none' if f['reach'] else 'system',
                 'security': 'system' if not f['reach'] else 'sensitive' if SENSITIVE in f['protection']
                 else 'locked' if f['protection'] else 'open'},
        'ring': [{'slot': n, 'of': len(f['gaps']), 'color': '--wc-gap'} for n in range(len(f['gaps']))],
        'sats': [{'shape': 'box', 'color': f'--wc-security-{level}'} for level in f['protection']],
        'tip': [f['whose']] + f['gaps'], 'detail': _detail(f, user),
    } for i, f in enumerate(climbing + system)]
    heights = {key: n * STOREY for n, (key, *_) in enumerate(LEVELS)}
    top = heights[SYSTEM_LEVEL]
    return {
        'nodes': nodes, 'groups': [], 'links': [],
        'beams': [{'from': f['key'], 'to': None} for f in system],
        'levels': [{'id': key, 'name': name, 'sub': sub, 'height': heights[key], 'color': f'--wc-level-{key}',
                    'radius': FOOT - (FOOT - PLATEAU) * heights[key] / top} for key, name, sub in LEVELS]
        + [{'id': 'crown', 'height': top + 1.2, 'radius': PLATEAU * .95}],
        'climbs': [{'from': f['key'], 'turn': turn[f['key']],
                    'steps': [{'level': key, 'on': bool(f['reach'].get(key))} for key, *_ in LEVELS if heights[key] > heights[_foot(f)]]} for f in climbing],
        'colorings': {
            'origin': {'palette': {p: f'--wc-origin-{p}' for p in [*order, 'system', 'aggregate']},
                       'legend': [["Travail d'un compte", WORK], ['À son auteur', 'owned'], ['Système et auteurs', 'mixed'],
                                  ['Auteurs prévus, à construire', 'to_carry'], ['Système seul', 'system'],
                                  ["Lu d'autres registres", 'aggregate']]},
            'gap': {'palette': {'gap': '--wc-gap', 'none': '--wc-ok', 'system': '--wc-origin-system'},
                    'legend': [['Quelque chose manque', 'gap'], ['Rien ne manque', 'none'], ['Système seul', 'system']]},
            'security': {'palette': {'sensitive': '--wc-security-sensitive', 'locked': '--wc-security-locked',
                                     'open': '--wc-gap', 'system': '--wc-origin-system'},
                         'legend': [['Verrou et données sensibles', 'sensitive'], ['Verrou seul', 'locked'],
                                    ['Ne se protège pas', 'open'], ['Rien à protéger', 'system']]},
        },
    }


def register_scene():
    """Déclare la scène `entries` (appelé par `CommonConfig.ready`)."""
    from wama.common.scenes import Scene, register_scene as register
    register(Scene(
        key='entries', page_title='Ce qui entre dans WAMA', kicker='Éléments · WAMA', heading='Ce qui entre dans WAMA',
        description="Chaque famille d'éléments, ce qui en est partageable et jusqu'à quel niveau, sa protection, ce qui manque.",
        data='wama.common.services.entry_scene:entry_scene', every_registry=True,
        back_url_name='common:registries', back_label='Registres',
        loading='Lecture des registres…', search_placeholder='Trouver une famille…',
        core={'label': 'WAMA', 'sub': 'le système', 'at': [0, 5 * STOREY + 5, 0]},
        layers=(
            {'key': 'climbs', 'role': 'links', 'label': 'Chemins', 'dot': 'share', 'on': True},
            {'key': 'security', 'role': 'satellites', 'label': 'Protections', 'dot': 'security-sensitive', 'on': True},
        ),
        colorings=({'key': 'origin', 'label': 'À qui c’est'}, {'key': 'gap', 'label': 'Ce qui manque'},
                   {'key': 'security', 'label': 'Sécurisation'}),
        stats=({'count': 'nodes', 'kind': 'family', 'one': 'famille d’éléments', 'many': 'familles d’éléments'},),
        legend={
            'title': 'Lire la montagne',
            'intro': "Au pied, ce qu'un compte apporte : privé. Chaque anneau est un niveau de partage ; au sommet, "
                     "le système. Le chemin d'une famille monte jusqu'où elle peut aller. Ce que WAMA seul déclare "
                     "naît sur le plateau.",
            'nodes_title': 'Familles', 'nodes_note': "Un point orange autour d'une étoile : quelque chose manque.",
            'sats': [{'label': 'Se verrouille', 'color': '--wc-security-locked'},
                     {'label': 'Se marque « Données sensibles »', 'color': '--wc-security-sensitive'}],
            'links_title': 'Chemins', 'links': [{'label': 'Perle pleine : ce niveau lui est ouvert', 'color': '--wc-share'},
                                                {'label': 'Perle creuse : il ne lui est pas ouvert', 'color': '--wc-ink-mute'}],
            'notes': ["Tout est lu de ce que WAMA déclare : ses registres, ses cards, ses projets.",
                      "Un manque n'est pas une règle : ce que WAMA ne permet pas par décision se lit au volet, avec la décision."],
        },
        layout={'home': 64, 'centre': 2.2 * STOREY, 'near': 34, 'rise': 21},
    ))
