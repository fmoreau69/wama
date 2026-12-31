"""La PAGE d'un registre dont chaque élément se dit en peu de mots (2026-12-30) : une vue et un gabarit pour tous.

Demande de Fabien : *« ajoute les pages des 4 registres qui n'en ont pas »* — les mesures internes, les nœuds de
pipeline, les outils de l'assistant, les pistes de marques. Leurs éléments n'ont ni geste ni vignette : un nom, une
phrase, des étiquettes. Une page par registre aurait été quatre copies de celle des langues ; ici un registre
déclare ses LIGNES (`PAGES`) et `common/registry_entries.html` les montre — en-tête, barre de filtres, tris, volet de
détail : les briques de toutes les pages de registre.

Et depuis le même soir, étape ③ (*« les pages de listes et registres doivent suivre la même forme, seule la source de
données peut changer »*) : toute page dont les éléments n'ont pas de geste à elle rend ces lignes. Celle qui a ses
compteurs et un texte plus long écrit un gabarit de deux blocs (`{% extends 'common/registry_entries.html' %}`) et sa
vue passe `entries_context(…)`.

Une ligne : `id`, `name`, `facets` {clé: valeur ou liste} ; et, quand elle les a, `code`, `icon`, `native` (son nom
propre), `url` (son titre y mène), `badges` [(texte, teinte, infobulle)], `text`, `lines` [(titre, [(étiquette, note,
teinte)])], `notes` [(texte, `quiet` | `warn` | `error`)], `meta`, `link` (adresse, libellé, icône), `owned` (la ligne
d'un compte et ses droits, `ownership.provenance_of` : ses gestes sont ceux de toute ligne à auteur) ou `filed` (la clé d'un
élément du code, qui se classe) — du registre que la vue nomme (`owned_registry`) —, `search` (ce que la
recherche lit de plus), `sorts` {clé: valeur}. Rien n'y est stocké : tout se lit à l'affichage, pour le compte
qui regarde — les outils d'une app qui lui est fermée, une app du bac à sable qu'il n'ouvre pas, le modèle privé d'un
autre n'y paraissent pas ; un détail technique (un chemin, une exception) ne se dit qu'à un administrateur."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Tuple

#: Combien d'étiquettes une ligne montre ; le reste se compte.
SHOWN = 12


@dataclass(frozen=True)
class EntriesPage:
    """Ce qu'un registre déclare pour avoir sa page : `rows(user)`, ce qu'on en dit en tête, ses facettes
    `(clé, libellé, « toutes »)` — la clé est aussi le mot du volet de détail — et ses tris propres `(valeur, libellé)` — le nom vient toujours en premier."""
    rows: Callable
    intro: Tuple[str, ...]
    noun: Tuple[str, str]
    facets: Tuple[Tuple[str, str, str], ...] = ()
    sorts: Tuple[Tuple[str, str], ...] = ()
    placeholder: str = 'Rechercher…'


def _app_label(app: str) -> str:
    from wama.common.app_registry import app_identity
    return app_identity(app)['label']


def _world_label(world: str) -> str:
    from wama.common.app_registry import WORLD_SECTIONS
    return WORLD_SECTIONS.get(world or 'transverse', {}).get('label', world)


# ── les nœuds de pipeline ─────────────────────────────────────────────────────────────────────

ROLES = {'source': 'Entrée', 'sink': 'Sortie'}


def _node_rows(user) -> list:
    from wama.common.app_registry import MEDIA_CATEGORY_LABELS
    from wama.common.manifests.builtin.pipeline import builtin_nodes
    rows = []
    for key, node in builtin_nodes().items():
        role, world = ROLES.get(node.role, node.role), _world_label(node.world)
        types = [(MEDIA_CATEGORY_LABELS.get(t, t), '') for t in (node.port_types() if node.port_types else ())]
        rows.append({
            'id': key, 'name': node.label, 'code': key, 'icon': node.icon, 'text': node.description,
            'badges': [(role, 'green' if node.role == 'source' else 'purple')],
            'lines': [('Fournit' if node.role == 'source' else 'Reçoit', types),
                      ('Réglages', [(p.label or p.name, '') for p in (node.params() if node.params else ())])],
            'meta': f'{world} · port « {node.port_label} »', 'facets': {'rôle': role, 'monde': world}})
    return rows


# ── les outils de l'assistant ─────────────────────────────────────────────────────────────────

EFFECTS = {'read': ('Lit', 'blue'), 'write': ('Écrit', 'ochre'), 'destroy': ('Efface', 'red')}


def _tool_rows(user) -> list:
    from wama import tool_api
    from wama.accounts.permissions import accessible_tools
    from wama.common import registries_builtin as declared
    from wama.common.services import mcp_external
    from wama.common.services.tool_trace import FAMILIES
    found, told = declared._entries_tools(), tool_api.tool_descriptions()
    callable_by_account = set(accessible_tools(user, [n for n in found if n in tool_api.TOOL_REGISTRY]))
    rows = []
    for name, tool in found.items():
        external = tool['origin'] == declared.TOOL_ORIGIN_EXTERNAL
        if not (mcp_external.allowed(user) if external else name in callable_by_account):
            continue
        effect, tone = EFFECTS.get(tool['effect'], (tool['effect'], 'grey'))
        family = FAMILIES.get(tool['family']) or (tool['family'] if external else _app_label(tool['family']))
        origin = declared.TOOL_ORIGIN_LABELS.get(tool['origin'], tool['origin'])
        asks = bool((tool_api.effect_of(name) or {}).get('approval'))
        rows.append({
            'id': name, 'name': name, 'code': '', 'text': (told.get(name) or {}).get('description', ''),
            'badges': [(effect, tone)] + ([('Demande un accord', 'grey')] if asks else []),
            'lines': [('Arguments', [(arg, '') for arg in (told.get(name) or {}).get('args', {})])],
            'meta': family, 'facets': {'effet': effect, 'app': family, 'origine': origin}})
    return rows


# ── les pistes de marques ─────────────────────────────────────────────────────────────────────

TRACK_KINDS = {'segments': 'Segments', 'events': 'Événements'}
TRACK_ROWS = {'stored': 'rangées par leur porteur', 'nested': 'écrites dans la marque parente',
              'computed': "calculées d'une autre piste"}
TRACK_AXES = {'time': 'temps', 'distance': 'distance', 'frame': 'image', 'text': 'texte', 'page': 'page'}
GESTURES = {'split': 'scinder', 'merge': 'fusionner', 'mask': 'masquer', 'label': 'étiqueter', 'delete': 'supprimer',
            'retime': 'retailler', 'move': 'déplacer', 'reorder': 'réordonner', 'add': 'ajouter', 'extract': 'extraire'}


def _track_rows(user) -> list:
    from wama.accounts.app_access import sandbox_decision, sandbox_facts
    from wama.common.app_registry import MEDIA_CATEGORY_LABELS
    from wama.common.registries_builtin import _entries_tracks
    found, facts = _entries_tracks(), sandbox_facts(user)
    rows = []
    for key, track in found.items():
        if track['app'] and sandbox_decision(user, track['app'], *facts) is False:
            continue
        app = _app_label(track['app']) if track['app'] else 'Transversal'
        kind, automatic = TRACK_KINDS.get(track['kind'], track['kind']), track['model'] == 'media'
        carrier = 'Un fichier média' if automatic else 'Une card'
        parent = found.get(f"{key.rpartition('.')[0]}.{track['parent']}", {}).get('label', track['parent'])
        lines = [('Analyse', [(MEDIA_CATEGORY_LABELS.get(n, n), '') for n in track.get('natures', ())]),
                 ('Dans la piste', [(parent, '')] if parent else []),
                 ('Gestes', [(GESTURES.get(g, g), '') for g in track['gestures']]),
                 ('Couleur selon', [(track['color_by'], '')] if track['color_by'] else [])]
        told = f"Marques {TRACK_ROWS.get(track['rows'], track['rows'])}, sur l'axe « {TRACK_AXES.get(track['axis'], track['axis'])} »."
        if automatic:
            told += ' Remplie sur demande, par un modèle.' if track['on_demand'] else ' Remplie dès que le fichier est ouvert.'
        rows.append({
            'id': key, 'name': track['label'], 'code': key.rpartition('.')[2], 'text': told, 'lines': lines,
            'badges': [(kind, 'blue')] + ([('Piste principale', 'green')] if track['main'] else []),
            'meta': f'{app} · {carrier.lower()}', 'facets': {'app': app, 'marques': kind, 'porteur': carrier}})
    return rows


# ── les mesures internes ──────────────────────────────────────────────────────────────────────

RUNNERS = {'lots': "Lot d'évaluation", 'bench': 'Banc'}


def _measure_rows(user) -> list:
    """Chaque ensemble, ce qu'il a mesuré et ce qui y manque — les modèles que `user` voit au catalogue, seuls nommés."""
    from collections import defaultdict

    from wama.accounts.permissions import is_admin_tier
    from wama.common.catalog.measures import evaluation_sets, missing_cells
    from wama.model_manager.models import AIModel, ModelTask, canonical_task
    tasks, sets, explained = dict(ModelTask.choices), evaluation_sets(), is_admin_tier(user)
    names = dict(AIModel.objects.catalogue_visible_to(user).values_list('model_key', 'name'))
    missing = defaultdict(list)
    for cell in missing_cells(sets=sets):
        missing[cell['set']].append((cell['model'], cell['no_engine'] and 'sans moteur'))
    rows = []
    for s in sets:
        def chips(keys):
            return sorted(((names[k] or k, note) for k, note in keys if k in names), key=lambda c: c[0].lower())
        labels = sorted(str(tasks.get(canonical_task(t), t)) for t in s.tasks)
        measured, waiting = chips((k, '') for k in s.models), chips(missing[s.key])
        state = 'À compléter' if waiting else 'Complète'
        runner, label = RUNNERS.get(s.runner, s.runner), s.label[:1].upper() + s.label[1:]
        rows.append({
            'id': s.key, 'name': label, 'code': '',
            'text': 'Se rejoue pour un modèle de plus.' if s.replayable else
            f'Ne se rejoue pas : {s.reason}' if explained else 'Ne se rejoue pas.',
            'badges': [(runner, 'blue' if s.runner == 'bench' else 'purple'), (state, 'ochre' if waiting else 'green')],
            'lines': [('Modèles mesurés', measured), ('Pas encore mesurés', waiting)], 'meta': ' · '.join(labels),
            'facets': {'tâche': labels, 'par': runner, 'état': state},
            'sorts': {'models': len(measured), 'missing': len(waiting)}})
    return rows


# ── les périphériques et les contrôleurs ──────────────────────────────────────────────────────

def _device_rows(user) -> list:
    from wama.common.devices import READY, entries
    return [{
        'id': key, 'name': d['label'], 'code': '', 'text': d['note'] or 'Par ' + ', ou '.join(w['label'] for w in d['ways']),
        'badges': [(d['state'], 'green' if d['state'] == READY else 'grey')] + [(role, 'blue') for role in d['roles']],
        'lines': [('Par quelle voie', [(w['label'], w['how'] if w['ready'] else 'à écrire') for w in d['ways']]),
                  ("Ce qui s'installe", [(w['label'], w['installs']) for w in d['ways'] if w['installs']])],
        'meta': d['family'], 'facets': {'famille': d['family'], 'rôle': d['roles'], 'voie': [w['label'] for w in d['ways']],
                                        'état': d['state']}} for key, d in entries().items()]


PAGES = {
    'devices': EntriesPage(
        rows=_device_rows, noun=('appareil', 'appareils'), placeholder='Rechercher (appareil, voie, famille…)',
        intro=("Ce que WAMA <b>enregistre</b>, et ce qui peut le <b>commander</b>. Le pilote d'un appareil s'installe sur le PC où il est "
               "branché, jamais dans WAMA ; la <b>voie</b> dit comment ses données arrivent ensuite.",
               "Un appareil absent de la liste n'est pas refusé : la fiche « Un autre appareil » dit comment choisir sa voie."),
        facets=(('famille', 'Famille', 'Toutes les familles'), ('rôle', 'Rôle', 'Tous les rôles'),
                ('voie', 'Voie', 'Toutes les voies'), ('état', 'État', 'Tous les états'))),
    'pipeline_nodes': EntriesPage(
        rows=_node_rows, noun=('nœud', 'nœuds'), placeholder='Rechercher (nom, type, réglage…)',
        intro=("Un pipeline du Studio commence par une <b>entrée</b> et finit par une <b>sortie</b> : ce sont ces nœuds. "
               "Entre les deux, les apps et les fonctions font le travail.",
               "Chaque monde déclare les siens ; la palette du Studio, ses réglages et le lancement les lisent ici."),
        facets=(('rôle', 'Rôle', 'Entrées et sorties'), ('monde', 'Monde', 'Tous les mondes'))),
    'tools': EntriesPage(
        rows=_tool_rows, noun=('outil', 'outils'), placeholder='Rechercher (nom, description, argument, app…)',
        intro=("Ce que l'<b>assistant</b> sait faire dans WAMA, et ce que l'API et le serveur MCP offrent aux programmes : "
               "la même liste, pour les apps que <b>votre compte</b> ouvre. Un geste d'administrateur y figure et se refuse à l'appel.",
               "Un outil <b>lit</b>, <b>écrit</b> ou <b>efface</b> ; certains demandent d'abord votre accord. Leur description "
               "est en anglais : c'est le texte que lit le modèle de langage."),
        facets=(('effet', 'Effet', 'Tous les effets'), ('app', 'App', 'Toutes les apps'),
                ('origine', 'Origine', 'Toutes les origines'))),
    'tracks': EntriesPage(
        rows=_track_rows, noun=('piste', 'pistes'), placeholder='Rechercher (piste, app, geste…)',
        intro=("Une <b>piste</b> porte les marques d'une card ou d'un fichier le long de son axe : les phrases d'une "
               "transcription, les plans d'une vidéo, les accords d'un morceau.",
               "Chaque app déclare les siennes ; toutes se lisent, se montrent et se corrigent de la même façon."),
        facets=(('app', 'App', 'Toutes les apps'), ('marques', 'Marques', 'Segments et événements'),
                ('porteur', 'Portée par', 'Cards et fichiers'))),
    'measures': EntriesPage(
        rows=_measure_rows, noun=('ensemble de mesures', 'ensembles de mesures'),
        placeholder='Rechercher (tâche, modèle, référence…)',
        intro=("Ce que WAMA <b>mesure elle-même</b> pour choisir un modèle : les lots du compte d'évaluation et les bancs.",
               "Chaque ensemble dit les modèles qu'il a mesurés et ceux, installés, qui n'y sont pas encore : un modèle neuf "
               "y entre de lui-même."),
        facets=(('tâche', 'Tâche', 'Toutes les tâches'), ('par', 'Mesuré par', 'Lots et bancs'),
                ('état', 'État', 'Tous les états')),
        sorts=(('models:desc', 'Le plus de modèles mesurés'), ('missing:desc', 'Le plus de modèles à mesurer'))),
}


def _tone(tone: str) -> str:
    """La classe d'une teinte (`wama-catalog.css`) ; un nom qui porte un tiret EST déjà une classe (`li-r3`)."""
    return tone if '-' in tone or not tone else f'tone-{tone}'


def _padded(item, size: int) -> tuple:
    item = (item,) if isinstance(item, str) else tuple(item)
    return item + ('',) * (size - len(item))


def entries_context(rows, *, facets=(), sorts=(), placeholder: str = 'Rechercher…', shown: int = SHOWN) -> dict:
    """Ce que lit `common/registry_entries.html` : les lignes `rows` (forme en tête de module) prêtes à rendre, et la
    barre qui les range. `facets` : `(clé, libellé, « toutes »)`, et la liste ordonnée de ses valeurs quand l'ordre
    alphabétique ne dit rien ; une facette à moins de deux valeurs ne filtre rien, elle ne se montre pas. `sorts` :
    après le nom, ou dans son ordre à elle quand la page nomme `name:asc` elle-même."""
    from wama.common.services.journal import TRIS
    rows = sorted(rows, key=lambda r: r['name'].lower())

    def values(row, facet):
        value = row['facets'].get(facet) or []
        return [value] if isinstance(value, str) else list(value)
    for row in rows:
        badges = [_padded(b, 3) for b in row.get('badges') or ()]
        lines = [(title, [_padded(c, 3) for c in chips]) for title, chips in row.get('lines') or () if chips]
        notes = [_padded(n, 2) for n in row.get('notes') or ()]
        row['index'] = ' '.join(filter(None, [
            row['id'], row['name'], row.get('native'), row.get('code'), row.get('text'), row.get('meta'), row.get('search'),
            *(b[0] for b in badges), *(n[0] for n in notes), *(part for _title, chips in lines for c in chips for part in c[:2])]))
        row['badges'] = [{'text': text, 'cls': _tone(tone), 'title': title} for text, tone, title in badges]
        row['notes'] = [{'text': text, 'cls': f'wama-cat-{level or "quiet"}'} for text, level in notes]
        row['lines'] = [{'title': title, 'more': max(0, len(chips) - shown),
                         'chips': [{'text': text, 'note': note, 'cls': _tone(tone)} for text, note, tone in chips[:shown]]}
                        for title, chips in lines]
        # Une facette à plusieurs valeurs les sépare par « · » (`wama-filter-bar.js`, `facetHas`).
        row['data'] = [(facet[0], ' · '.join(values(row, facet[0]))) for facet in facets]
        row['order'] = list((row.get('sorts') or {}).items())
    bar = []
    for facet, label, every, *ordered in facets:
        present = {v for r in rows for v in values(r, facet)}
        kept = [v for v in ordered[0] if v in present] if ordered else sorted(present, key=str.lower)
        if len(kept) > 1:
            bar.append({'cle': facet, 'label': label, 'tous': every, 'options': {v: v for v in kept}})
    by_name = () if any(value == 'name:asc' for value, _label in sorts) else (('name:asc', TRIS['name']),)
    return {'rows': rows, 'facets': bar, 'sort_options': [*by_name, *sorts], 'placeholder': placeholder}


def page_context(key: str, user) -> dict:
    """Le contexte de `common/registry_entries.html` pour le registre `key`."""
    page = PAGES[key]
    context = entries_context(page.rows(user), facets=page.facets, sorts=page.sorts, placeholder=page.placeholder)
    return {**context, 'intro': page.intro, 'noun': page.noun[0] if len(context['rows']) == 1 else page.noun[1]}
