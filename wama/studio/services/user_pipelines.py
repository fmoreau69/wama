"""
Les PIPELINES d'un compte — les gestes, un seul lieu (étape 3 de l'ordre de travail de
`WAMA_COLLABORATION §4.8`, 2026-12-08 : `StudioPipeline` disait se partager « par le mécanisme
commun » et n'avait aucun geste de partage ; il n'était dans aucun registre).

Un pipeline enregistré est un objet de TRAVAIL, comme une card (décision de Fabien du 2026-10-19,
`ROADMAP §29` étape 4) : son propriétaire est `user`, il se LIT par `listable_by` — l'administrateur
n'y voit pas tout. Un pipeline SYSTÈME est un pipeline déclaré en code (`register_pipeline_source`),
sans ligne ici. Même route que les autres familles à auteur (`common/services/owned_gestures`) :

- il naît PRIVÉ à son auteur, au Studio (« Sauvegarder ») ; enregistrer un pipeline qu'on vous a
  partagé en fait votre copie (`WAMA_COLLABORATION §3.5`) ;
- il se PARTAGE par la modale commune (`wama-share.js` : portée, personne nommée), dans les trois modes des cards
  (Fabien, 2026-12-30 : *« le niveau de partage définit ce que l'utilisateur qui reçoit le partage a le droit de
  faire »*) :

  | mode | ce qu'il voit | ce qu'il fait |
  |---|---|---|
  | lecture | les RÉSULTATS de ses exécutions | les télécharger |
  | modification | le pipeline et ses résultats | l'exécuter et le changer dans SA version ; l'original ne bouge pas |
  | collaboration | idem | l'exécuter et le changer lui-même : les exécutions se voient des deux côtés |

  *« Ce qui est commun, c'est l'entrée, le pipeline, la sortie. Le process, lui, se fait dans WAMA quel que soit le
  compte »* : un pipeline partagé tourne en entier chez qui le lance, même si une de ses apps lui est fermée — ses
  nœuds à LUI, dans ce pipeline seul (`lent_keys`) ;
- son auteur, ou un administrateur (D4, la règle de toute famille), le RETIRE (`ownership.remove_row` :
  ce qui le visait se clôt, les personnes prévenues) ;
- il ne devient PAS système par une promotion : un pipeline système est déclaré en code.
"""
from __future__ import annotations

from wama.common.services.owned_gestures import OwnedGestures, Refused


class PipelineRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


def visible_pipelines(user):
    """Les pipelines enregistrés que `user` peut lister : les siens et ceux qu'on lui partage
    (`listable_by`, la lecture du Studio)."""
    from wama.common.utils.scoping import listable_by

    from ..models import StudioPipeline
    return listable_by(StudioPipeline.objects.select_related('user', 'scope_org_unit', 'scope_project'),
                       user)


def mode_of(user, row) -> str:
    """Ce que `user` peut faire de ce pipeline : `own` (le sien), ou le mode du partage (`sharing.SHARE_MODES`)."""
    from wama.common.services.access_requests import collaboration_grant
    from wama.common.services.forks import fork_grant
    if row.user_id == getattr(user, 'pk', None):
        return 'own'
    return 'collaborate' if collaboration_grant(user, row) else 'fork' if fork_grant(user, row) else 'read'


def may_open(user, row) -> bool:
    """L'ouvrir au Studio et l'exécuter : tout, sauf reçu en lecture."""
    return mode_of(user, row) != 'read'


READ_ONLY = ("ce pipeline vous est partagé en lecture seule : ses résultats se lisent sur la page « Pipelines », "
             "l'exécuter demande un partage en modification ou en collaboration.")


def working_row(user, row):
    """Le pipeline sur lequel `user` travaille quand il vise `row` : SA version s'il en a une, sinon `row`."""
    from wama.common.services.forks import held
    return row if row.user_id == getattr(user, 'pk', None) else held(user, row) or row


def openable(user) -> list:
    """Ce que le Studio propose à `user` : les siens, ceux qu'il a reçus pour les exécuter — un original dont il a déjà
    sa version laisse la place à elle, comme dans une file."""
    from wama.common.services.forks import forks_of
    from ..models import StudioPipeline
    rows = [row for row in visible_pipelines(user).order_by('-updated_at') if may_open(user, row)]
    replaced = forks_of(user, StudioPipeline, [r.pk for r in rows if r.user_id != user.pk])
    return [row for row in rows if row.pk not in replaced]


def _shape(graph) -> tuple:
    """Ce qu'un graphe FAIT, sans sa mise en page : ses nœuds, leurs réglages, ses liens."""
    graph = graph or {}
    return ({str(n.get('id')): (n.get('app'), n.get('params') or {}) for n in graph.get('nodes') or []},
            sorted((str(l.get('from')), str(l.get('to')), str(l.get('to_port') or '')) for l in graph.get('links') or []))


def same_graph(one, other) -> bool:
    return _shape(one) == _shape(other)


def _unfold(graph, user, row) -> dict:
    """`graph`, enregistré dans `row`, ses nœuds pipeline déployés comme `user` les voit, leurs surcharges posées : ce que le
    lancement lira. Lève `ValueError`, en le disant, s'il ne se déploie pas."""
    from wama.common.manifests.builtin.pipeline import expand_pipeline_nodes
    from .pipeline_nodes import resolver
    return expand_pipeline_nodes(graph or {}, resolver(user, row), (str(row.pk),))


def deployed(row):
    """Le graphe de `row`, ses nœuds pipeline déployés comme son AUTEUR les voit ; None s'il ne se déploie pas (une
    référence morte, un cycle)."""
    try:
        return _unfold(row.graph, row.user, row)
    except ValueError:
        return None


# ── Ce qu'un pipeline partagé prête ─────────────────────────────────────────────────────────────────────

def _received_source(user, row):
    """Le pipeline PARTAGÉ qui ouvre ses nœuds quand `user` exécute `row` : `row` lui-même s'il l'a reçu, l'original dont
    `row` est sa version tant que le partage tient ; None pour un pipeline à lui seul."""
    from wama.common.services.forks import originals_of
    mode = mode_of(user, row)
    if mode == 'own':
        source = originals_of(type(row), [row.pk]).get(row.pk)
        return source if source is not None and mode_of(user, source) in ('fork', 'collaborate') else None
    return row if mode != 'read' else None


def _within(row, own_only: bool = False) -> list:
    """`row` et les pipelines qu'il contient, de proche en proche ; `own_only` : ceux de son auteur seulement — ce qu'un autre
    écrit dans le sien ne se prête pas en son nom."""
    from wama.common.manifests.builtin.pipeline import node_kind, pipeline_key
    from ..models import StudioPipeline
    found, left = {}, [row]
    while left:
        one = left.pop()
        if one.pk in found or own_only and one.user_id != row.user_id:
            continue
        found[one.pk] = one
        keys = {str(pipeline_key(n)) for n in (one.graph or {}).get('nodes') or [] if node_kind(n) == 'pipeline'}
        if keys := [int(key) for key in keys if key.isdecimal()]:
            left += StudioPipeline.objects.filter(pk__in=keys).select_related('user')
    return list(found.values())


def lent_keys(user, row, offered=None) -> set:
    """Les nœuds de palette FERMÉS à `user` que ce pipeline lui ouvre, dans ce pipeline seul : ceux de l'original partagé que
    son AUTEUR peut poser, et l'auteur du pipeline imbriqué qui les apporte — on ne prête pas ce qu'on n'a pas, et l'écrire
    chez soi ne le fait pas prêter par un autre. `offered` : la palette de `user`, sans ses pipelines, quand l'appelant l'a
    déjà."""
    from wama.common.manifests.builtin.pipeline import node_kind
    from .palette import base_nodes
    source = _received_source(user, row)
    if source is None or deployed(source) is None:
        return set()
    opened, placeable, found = set(base_nodes(user) if offered is None else offered), {}, set()
    for one in _within(source):
        closed = {n.get('app') for n in (one.graph or {}).get('nodes') or [] if node_kind(n) != 'pipeline'} - opened
        for owner in (source.user, one.user) if closed else ():
            if owner.pk not in placeable:
                placeable[owner.pk] = set(base_nodes(owner))
            closed &= placeable[owner.pk]
        found |= closed
    return found


# ── Ce qu'il désigne (`designations`, la règle et sa lecture) ───────────────────────────────────────────

def _copies_for(names, former_id, new_owner) -> dict:
    """`{chemin: sa copie chez new_owner}` des fichiers de l'ancien propriétaire parmi `names` ; un fichier protégé, ou
    parti, reste où il est."""
    from pathlib import Path
    from django.conf import settings
    from wama.common.services.protection import level_of_path
    from wama.common.utils.media_paths import copy_into_app_input, in_user_home
    found = {}
    for rel in sorted(names):
        if in_user_home(rel, former_id) and (source := Path(settings.MEDIA_ROOT) / rel).is_file() and not level_of_path(rel):
            found[rel] = copy_into_app_input(source, 'studio', new_owner.pk)[1]
    return found


def graph_for(graph, former_id, new_owner) -> dict:
    """`graph`, cédé à `new_owner` : il nomme ses copies des fichiers de l'ancien propriétaire (`designations.files`)."""
    from .designations import files, renamed
    return renamed(graph or {}, _copies_for(files(graph), former_id, new_owner))


def run_files_for(run, former_id, new_owner) -> None:
    """Les fichiers d'une exécution cédée : ceux que son graphe nomme, et ceux que ses étapes ont rendus sans en faire une
    card (`ProcessRun.output_ref`), que lit `run_results`."""
    from wama.common.services.process_runs import lines
    run.graph = graph_for(run.graph, former_id, new_owner)
    rows = {row.pk: row.output_ref for row in lines(run) if row.output_ref}
    copies = _copies_for(set(rows.values()), former_id, new_owner)
    for pk, rel in rows.items():
        if rel in copies:
            lines(run).filter(pk=pk).update(output_ref=copies[rel])


def _lends(row, rel) -> bool:
    """`rel` est-il une entrée de `row`, ou d'un pipeline de son auteur qu'il contient : désigné, ou nommé par une ligne d'un
    fichier de lot de cet auteur ?"""
    from wama.common.utils.media_paths import in_user_home
    from .designations import batch_files, files, in_lines
    graphs = [one.graph for one in _within(row, own_only=True)]
    return (any(rel in files(graph) for graph in graphs)
            or any(rel in in_lines(lot, row.user) for graph in graphs for lot in batch_files(graph)
                   if in_user_home(lot, row.user_id)))


def designates_for(user, rel) -> bool:
    """`rel` est-il l'entrée d'un pipeline que `user` a reçu pour l'exécuter, ou d'un pipeline qu'il contient ? Un fichier de
    l'espace de l'AUTEUR, et de lui seul : ce qu'un tiers lui a partagé n'est pas à lui de le prêter. Protégé, il ne sort
    pas."""
    from wama.common.services.protection import level_of_path
    from wama.common.utils.media_paths import in_user_home
    return any(in_user_home(rel, row.user_id) and may_open(user, row) and _lends(row, rel) and not level_of_path(rel)
               for row in visible_pipelines(user).exclude(user=user))


def _received_from(user, row, graph) -> dict:
    """`graph`, qu'un collaborateur enregistre dans le pipeline d'un autre. Ce qu'il y AJOUTE s'ouvre à lui — désigner ce qui
    est privé à l'auteur suffirait sinon à le lire dans un résultat — et à l'auteur, qui le lancera : les fichiers du
    collaborateur sont copiés chez lui, comme une card qu'on cède. Déjà accepté : ce qu'écrivent ce pipeline et ceux du même
    auteur qu'il contient — jamais ce qu'un autre écrit dans le sien, qu'il change sans que rien ne le juge ici. Ce qu'un
    pipeline ajouté apporte se juge aussi, s'il se déploie ; sinon le lancement le dira."""
    from pathlib import Path
    from django.conf import settings
    from wama.common.services.protection import level_of_path
    from wama.common.utils.media_paths import in_user_home
    from .designations import files, named, renamed, unopened, written
    accepted = set().union(*(written(one.graph, one.user) for one in _within(row, own_only=True)))
    added = written(graph, user) - accepted
    try:
        before = deployed(row)                       # None : il ne se déployait plus, et ce graphe le répare
        brought = named(_unfold(graph, user, row), user) - (accepted if before is None else named(before, row.user))
    except ValueError:                               # un brouillon : une référence morte ne casse que le lancement
        brought = set()
    if found := unopened(user, added | brought):
        raise PipelineRefused(f"{found} ne vous est pas accessible : cela ne peut pas entrer dans ce pipeline.", status=403)
    given = {rel for rel in files(graph) & added if in_user_home(rel, user.pk) and (Path(settings.MEDIA_ROOT) / rel).is_file()
             and not level_of_path(rel)}
    if found := unopened(row.user, (added | brought) - given):
        raise PipelineRefused(f"{found} : {row.user.get_username()}, à qui est ce pipeline, ne pourrait pas l'ouvrir. Un de vos "
                              f"fichiers lui est copié s'il est désigné seul ; ni un fichier protégé, un dossier, un dossier "
                              f"connecté ou un fichier nommé dans un fichier de lot, ni une card ou une voix qui n'est qu'à "
                              f"vous.", status=403)
    return renamed(graph, _copies_for(given, user.pk, row.user))


def unvouched(user, row, graphs) -> str:
    """Pourquoi ce pipeline ENREGISTRÉ ne se lance pas, ou '' : ce qu'il désigne doit s'ouvrir aussi à qui l'a écrit, et son
    résultat se lit chez tous ceux qui l'ont reçu. `graphs` : ceux que `user` lance (le graphe déployé, les éléments d'un
    lot). Trois auteurs possibles : le propriétaire du pipeline, celui d'un pipeline qu'il contient, celui d'un fichier de lot
    qu'on leur a partagé et dont il change les lignes."""
    from django.contrib.auth import get_user_model
    from .designations import batch_files, in_lines, named, unopened

    def refusal(person, names, what):
        found = unopened(person, names)
        return (f"{found} : {person.get_username()}, à qui est {what}, ne peut pas l'ouvrir, et verrait ce que l'exécution en "
                f"tire. Lancez-le dans un pipeline à vous." if found else '')
    said = '' if row.user_id == user.pk else refusal(row.user, set().union(*(named(g, user) for g in graphs)), 'ce pipeline')
    for one in _within(row):
        graph = deployed(one)
        if graph is None:                            # il nomme un pipeline que son auteur n'ouvre pas, lui
            return said or (f"« {one.name} », à {one.user.get_username()}, contient un pipeline qui n'est plus ouvert à son auteur, "
                            f"ou un réglage d'un nœud qui n'y est plus.")
        if one.pk != row.pk:
            said = said or refusal(one.user, named(graph, one.user), f"« {one.name} », que ce pipeline contient")
        for lot in batch_files(graph):
            space, _slash, rest = lot.partition('/')
            holder = rest.partition('/')[0]
            if space == 'users' and holder.isdecimal() and int(holder) != one.user_id:
                person = get_user_model().objects.filter(pk=int(holder)).first()
                said = said or (refusal(person, in_lines(lot, one.user), 'ce fichier de lot') if person is not None else '')
    return said


def lent_nodes(user, row) -> dict:
    """Les mêmes, décrits pour le canvas : `{'nodes': {clé: description}, 'schemas': {clé: réglages}}`."""
    from .node_params import node_schema
    from .palette import base_nodes
    keys = lent_keys(user, row)
    nodes = {key: node for key, node in base_nodes(_received_source(user, row).user).items() if key in keys} if keys else {}
    return {'nodes': nodes, 'schemas': {key: schema for key in nodes if (schema := node_schema(key)) is not None}}


# ── Écrire ──────────────────────────────────────────────────────────────────────────────────────────────

def graph_to_save(user, graph, row=None) -> dict:
    """`graph` tel qu'il s'enregistre : sa forme CANVAS (`canvas_graph`), refusé s'il est vide, illisible, ou s'il se CONTIENT
    (nœud `pipeline`, ROUTE §10.6 3.1) — par le déploiement du lancement, la ligne remplacée dans la pile. Rien d'autre : une
    référence morte ou un port ambigu ne cassent que le lancement, et un brouillon incomplet doit pouvoir s'enregistrer."""
    from wama.common.manifests.builtin.pipeline import PipelineCycleError, canvas_graph, expand_pipeline_nodes
    from .pipeline_nodes import resolver
    try:
        graph = canvas_graph(graph or {})
    except ValueError as exc:
        raise PipelineRefused(str(exc))
    if not graph['nodes']:
        raise PipelineRefused('Graphe vide — rien à sauvegarder')
    try:
        expand_pipeline_nodes(graph, resolver(user, row), (str(row.pk),) if row is not None else ())
    except PipelineCycleError as exc:
        raise PipelineRefused(str(exc))
    except ValueError:
        pass
    return graph


def own_version(user, row, graph=None):
    """SA version d'un pipeline reçu en modification — la sienne, ou celle qui naît maintenant (`graph` : ce qu'il vient
    d'y changer). Même lien que la version d'une card (`forks`) : une par personne et par original, la supprimer rend
    l'original."""
    from django.db import transaction
    from wama.common.models import LineageLink
    from wama.common.services import lineage
    from wama.common.services.forks import held
    from wama.common.utils.notifications import notify_in_app
    from ..models import StudioPipeline
    with transaction.atomic():
        original = StudioPipeline.objects.select_for_update().get(pk=row.pk)
        own = held(user, original)
        if own is not None:
            return own
        taken = set(StudioPipeline.objects.filter(user=user).values_list('name', flat=True))
        name = next(n for n in (original.name if i == 1 else f'{original.name[:112]} ({i})' for i in range(1, len(taken) + 3))
                    if n not in taken)
        own = StudioPipeline.objects.create(user=user, name=name, graph=graph or original.graph)
        lineage.record(own, relation=LineageLink.RELATION_FORK, source=original, gesture='pipeline.fork', user=user)
    notify_in_app([original.user], 'own_version', f"{user.get_username()} travaille sur sa version de « {original.name} »",
                  body="Vous lui avez partagé ce pipeline en modification : ses changements vont à sa version, la vôtre ne "
                       "bouge pas.", url='/studio/pipelines/', app='studio')
    return own


def save_into(user, row, graph):
    """Enregistre `graph` dans un pipeline qu'on ouvre : le sien, celui où l'on collabore, sinon SA version. Rend la ligne
    écrite. Un collaborateur n'y ajoute que ce que lui-même peut poser : ce que l'auteur peut ouvrir ne s'emprunte pas en
    l'écrivant chez lui — et ce que l'auteur peut poser aussi : il ne pourrait plus lancer son pipeline."""
    from wama.common.services.access_requests import record_collaborator_gesture
    mode = mode_of(user, row)
    if mode == 'read':
        raise PipelineRefused(READ_ONLY[0].upper() + READ_ONLY[1:], status=403)
    graph = graph_to_save(user, graph, row)
    if mode == 'fork':
        row = own_version(user, row, graph=graph)
    elif mode == 'collaborate':
        from .palette import palette_nodes
        there = {n.get('app') for n in (row.graph or {}).get('nodes') or []}
        brought = {n.get('app') or '' for n in graph['nodes']} - there
        for person, whose in ((user, 'votre compte'), (row.user, f'{row.user.get_username()}, à qui il est')) if brought else ():
            if foreign := sorted(brought - set(palette_nodes(person))):
                raise PipelineRefused(f"Vous ne pouvez pas ajouter {', '.join(f'« {key} »' for key in foreign)} à ce pipeline : "
                                      f"ce nœud n'est pas ouvert à {whose}.", status=403)
        graph = _received_from(user, row, graph)
    row.graph = graph
    row.save(update_fields=['graph', 'updated_at'])
    if mode == 'collaborate':
        record_collaborator_gesture(user, row, 'regle')
    return row


# ── Les exécutions ──────────────────────────────────────────────────────────────────────────────────────

def _contents(row) -> list:
    """Ce que sont AUJOURD'HUI les fichiers que `row` désigne : un fichier de lot réécrit à la même adresse en fait un autre
    pipeline."""
    import os
    from django.conf import settings
    from wama.filemanager.services import resoudre_chemin_lisible
    from .designations import named
    found = []
    for rel in sorted(name for name in named(row.graph, row.user) if isinstance(name, str)):
        path = resoudre_chemin_lisible(row.user, rel)[0] if rel.startswith('mounts/') else os.path.join(str(settings.MEDIA_ROOT), rel)
        try:
            stat = os.stat(path) if path else None
        except OSError:                              # un texte, ou un fichier parti
            stat = None
        if stat is not None:
            found.append((rel, stat.st_size, stat.st_mtime_ns))
    return found


def content_mark(row) -> str:
    """La marque de ce qu'un pipeline FAIT aujourd'hui, ceux qu'il contient compris, mise en page exclue (`_shape`), et de ce
    que contiennent les fichiers qu'il désigne. Une
    exécution la garde (`launch.SAVED_GRAPH`) : elle dit de quel pipeline son résultat a été tiré. Le graphe entier, et pas
    ses seules cards d'entrée : une consigne, un numéro de card s'écrivent aussi dans un nœud d'app."""
    import hashlib
    import json
    held = [json.dumps((_shape(one.graph), _contents(one)), sort_keys=True) for one in _within(row)]
    return hashlib.sha256(json.dumps(sorted(held)).encode()).hexdigest()[:32]


def audience(row) -> list:
    """Avec qui `row` est partagé en ce moment : les personnes, et sa portée (`sharing.scope_value`). Une exécution la garde
    (`launch.SHARED_WITH`) : son résultat leur reste, quoi que devienne le pipeline, et quel que soit leur mode ensuite."""
    from wama.common.models import ObjectGrant, ScopedVisibility
    from wama.common.services.access_requests import target_of
    from wama.common.services.sharing import scope_value
    kind, pk = target_of(row)
    persons = ObjectGrant.in_force().filter(object_type=kind, object_id=pk, level__in=ObjectGrant.VISIBLE_LEVELS)
    found = {f'user:{person}' for person in persons.values_list('beneficiary', flat=True) if person}
    return sorted(found | {scope_value(row)} - {ScopedVisibility.VIS_PRIVATE})


def visible_runs(user, pipeline_id):
    """Les exécutions du pipeline `pipeline_id` que `user` peut lire : les siennes, et — s'il le voit — celles des autres : la
    sortie d'un pipeline partagé est commune, comme son entrée. Un essai sur un graphe non enregistré n'est qu'à qui l'a
    lancé : seule une exécution du pipeline ENREGISTRÉ en porte la marque (`launch.SAVED_GRAPH`). Et ce que son auteur en
    avait tiré AVANT de le partager, quand il faisait autre chose, reste à lui : on reçoit les résultats du pipeline
    d'aujourd'hui, et tout ce qui est exécuté pendant qu'il est partagé avec soi, en personne ou par une unité, un projet,
    tous."""
    from django.db.models import Q
    from wama.common.models import ScopedVisibility, user_projects, user_scope_org_ids
    from ..models import StudioRun
    from .launch import SAVED_GRAPH, SHARED_WITH
    runs, readable = StudioRun.objects.filter(pipeline=pipeline_id), Q(user=user)
    row = visible_pipelines(user).filter(pk=pipeline_id).first()
    if row is not None and row.user_id == user.pk:
        readable |= Q(graph__has_key=SAVED_GRAPH)
    elif row is not None:
        readable |= Q(**{f'graph__{SAVED_GRAPH}': content_mark(row)})
        for one in (f'user:{user.pk}', ScopedVisibility.VIS_PUBLIC, *(f'unit:{pk}' for pk in user_scope_org_ids(user)),
                    *(f'project:{pk}' for pk in user_projects(user))):
            readable |= Q(**{f'graph__{SHARED_WITH}__contains': [one]})
    return runs.filter(readable)


def readable_run(user, pk):
    """L'exécution `pk` si `user` peut la lire, sinon None. La sienne, que le canvas interroge toutes les secondes, sans rien
    lire de ses partages."""
    from ..models import StudioRun
    run = StudioRun.objects.select_related('pipeline', 'user').filter(pk=pk).first()
    if run is None or run.user_id == user.pk:
        return run
    return run if run.pipeline_id and visible_runs(user, run.pipeline_id).filter(pk=run.pk).exists() else None


def _withheld(run, node, state) -> bool:
    """Ce qu'a rendu ce nœud a-t-il été PROTÉGÉ, retiré ou refait, par qui l'a lancé ?"""
    from wama.common.services import process_runs
    from wama.common.services.protection import level_of, level_of_path
    from wama.common.utils.detail_registry import DetailRegistry
    from .run_results import _element_app, redone
    app = _element_app(node)
    if app is not None:
        card = DetailRegistry.get(app)['model']._default_manager.filter(pk=state.get('item_id') or 0).first()
        return card is None or bool(level_of(card)) or redone(run, node, card)
    row = process_runs.line(run, node['id'])
    return bool(row is not None and row.output_ref and level_of_path(row.output_ref))


def states_for(run, viewer) -> dict:
    """L'état de chaque nœud d'une exécution, pour qui la lit : à un autre que qui l'a lancée, sans l'extrait (`output`) d'un
    résultat qu'il a protégé ou retiré — la règle de `run_outcome`."""
    states = run.node_states or {}
    if run.user_id == getattr(viewer, 'pk', None):
        return states
    nodes = {str(n.get('id')): n for n in (run.graph or {}).get('nodes') or []}
    return {nid: {k: v for k, v in state.items() if k != 'output'}
            if state.get('output') and nid in nodes and _withheld(run, nodes[nid], state) else state
            for nid, state in states.items()}


def run_outcome(run, viewer) -> tuple:
    """`(résultats, non_conservés)` d'une exécution pour qui la lit. Ses cards sont à qui l'a lancée : elles se lisent en
    son nom, sauf une que son propriétaire a PROTÉGÉE — un partage de pipeline ne la fait pas sortir —, ou REFAITE depuis :
    ce qu'elle porte n'est plus ce que cette exécution a rendu."""
    from wama.common.services.protection import level_of, level_of_path
    from .run_results import run_results
    results, missing = run_results(run, run.user)
    if run.user_id == getattr(viewer, 'pk', None):
        return results, missing
    kept = []
    for result in results:
        if level_of(result['item']) if 'item' in result else level_of_path(result['path']):
            missing.append({'node': result['node'], 'label': result['label'], 'reason': 'protégé par son propriétaire'})
        elif result.get('redone'):
            missing.append({'node': result['node'], 'label': result['label'], 'reason': 'refait depuis par son propriétaire'})
        else:
            kept.append(result)
    return kept, missing


def results_of(row, user, limit: int = 3) -> list:
    """Les dernières exécutions RÉUSSIES d'un pipeline, avec de quoi en lire les résultats."""
    from django.urls import reverse
    from wama.common.models import JOB_SUCCESS
    runs = (visible_runs(user, row.pk).filter(status=JOB_SUCCESS, parent__isnull=True)
            .select_related('user').order_by('-pk')[:limit])
    return [{'run': run.pk, 'when': run.created_at, 'by': run.user.get_username(),
             'count': len(found[0]), 'labels': sorted({r['label'] for r in found[0]}),
             'missing': found[1], 'url': reverse('studio:api_run_download', args=[run.pk])}
            for run in runs for found in [run_outcome(run, user)]]


GESTURES = OwnedGestures(visible_pipelines, "Pipeline introuvable.", PipelineRefused)
_row, share, delete, promote = GESTURES.row, GESTURES.share, GESTURES.delete, GESTURES.promote


def as_dict(row, user) -> dict:
    """Ce que la page montre d'un pipeline enregistré : son nom, son nombre de nœuds, sa date, ce
    qui l'ouvre au Studio (`?pipeline=<pk>`, la valeur du sélecteur de la barre), sa provenance et
    ses gestes (`ownership.provenance_of`)."""
    from wama.common.manifests.ownership import provenance_of
    from wama.common.services.forks import held, originals_of
    from wama.common.services.sharing import share_mode
    mode = mode_of(user, row)
    own = held(user, row) if mode == 'fork' else None
    original = originals_of(type(row), [row.pk]).get(row.pk) if mode == 'own' else None
    return {'mode': None if mode == 'own' else share_mode(mode), 'may_open': mode != 'read', 'results': results_of(row, user),
            'own_version': own.name if own is not None else '',
            'version_of': f'{original.name} ({original.user.get_username()})' if original is not None else '',
            'pk': row.pk, 'name': row.name, 'nodes': len((row.graph or {}).get('nodes') or []),
            'updated_at': row.updated_at, 'open': str(row.pk), **provenance_of(row, user)}
