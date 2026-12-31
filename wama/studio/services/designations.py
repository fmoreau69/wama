"""
Ce qu'un graphe du Studio DÉSIGNE — des fichiers, des cards, des voix —, lu comme le lancement le lira, et qui peut l'ouvrir.

Un pipeline partagé a plusieurs auteurs : celui qui le possède, qui y collabore, qui possède un pipeline qu'il contient. Chacun
peut écrire dans le graphe le nom d'un fichier ou le numéro d'une card ; l'exécution, elle, se fait au nom de qui LANCE, et son
résultat se lit chez tous. Une seule règle les tient (2026-12-30) :

    ce qu'un graphe désigne doit s'ouvrir à qui l'y a mis ET à qui possède le pipeline.

Elle se vérifie à l'ENREGISTREMENT (`user_pipelines.save_into`, sur ce qu'un collaborateur ajoute) et au LANCEMENT
(`user_pipelines.unvouched`, sur chaque pipeline en jeu). Ce qui se désigne :

  - un FICHIER, où que ce soit dans les réglages : chemin de `media/`, absolu ou non, dossier connecté, dans une liste ou dans un
    réglage écrit en JSON ;
  - les fichiers et les voix que nomment les LIGNES d'un fichier de lot ;
  - l'ÉLÉMENT que traite un nœud d'étape (`node_params.element_argument` : le numéro d'une card, d'une session) ;
  - une VOIX de médiathèque (`ua_<numéro>`).
"""
from __future__ import annotations

#: Ce qu'il faut pouvoir faire d'un élément désigné : le lire (une voix), ou le changer (l'étape écrit ses réglages, puis le lance).
READ, CHANGE = 'read', 'change'


def as_file(text) -> str:
    """Le chemin de `media/` que désigne ce texte, tel que `entries._designated` et `media_paths.resolve_under_media_root` le
    liront, son adresse servie (`/media/…`) comprise ; '' s'il n'en désigne aucun (une adresse web, un texte). Un chemin qui
    REMONTE et retombe dans `media/` (`../media/users/…`) en désigne un : le lancement le résout sur le disque."""
    import os
    import posixpath
    from django.conf import settings
    from wama.common.utils.media_paths import _normalised_rel
    from wama.common.utils.source_ingest import is_remote
    text = str(text or '').strip()
    if not text or '\0' in text or is_remote(text):
        return ''
    root = posixpath.normpath(str(settings.MEDIA_ROOT).replace('\\', '/'))
    text = text.replace('\\', '/')
    for given in (text.removeprefix('media/'), text):
        path = posixpath.normpath(posixpath.join(root, given))
        if path.startswith(root + '/') and (given.startswith('/') or '..' in given):
            return path[len(root) + 1:]
    if text.startswith('/') or '..' in text:         # par un autre nom de la racine (un lien du système)
        real, held = os.path.realpath(posixpath.join(root, text)), os.path.realpath(root)
        if real.startswith(held + os.sep):
            return real[len(held) + 1:].replace(os.sep, '/')
    return _normalised_rel(text.removeprefix('/').removeprefix('media/')) or ''


def _structure(text):
    """L'objet ou la liste qu'un réglage porte en TEXTE JSON (un champ caché du rendu commun), None pour un texte."""
    import json
    if not isinstance(text, str) or not text.lstrip().startswith(('{', '[')):
        return None
    try:
        found = json.loads(text)
    except ValueError:
        return None
    return found if isinstance(found, (dict, list)) else None


def _texts(value):
    """Chaque texte de `value`, à n'importe quelle profondeur."""
    left = [value]
    while left:
        value = left.pop()
        if isinstance(value, dict):
            left.extend(value.values())
        elif isinstance(value, (list, tuple)):
            left.extend(value)
        elif isinstance(value, str):
            held = _structure(value)
            if held is None:
                yield value
            else:
                left.append(held)


def renamed(value, copies: dict):
    """`value` (un graphe, un réglage), chaque fichier de `copies` qu'il désigne écrit à sa nouvelle place."""
    import json
    if isinstance(value, dict):
        return {key: renamed(inner, copies) for key, inner in value.items()}
    if isinstance(value, (list, tuple)):
        return [renamed(inner, copies) for inner in value]
    if not copies or not isinstance(value, str):
        return value
    held = _structure(value)
    if held is not None:
        moved = renamed(held, copies)
        return value if moved == held else json.dumps(moved, ensure_ascii=False)
    return copies.get(as_file(value), value)


def _in(value) -> set:
    """Ce que désignent les textes de `value` : des chemins, et `(modèle, numéro, usage)` pour une voix."""
    from wama.common.tts.voice_refs import is_cloned_voice
    from wama.media_library.models import UserAsset
    found = set()
    for text in _texts(value):
        text = text.strip()
        if is_cloned_voice(text) and text[3:].isdigit():
            found.add((UserAsset, text[3:], READ))
        elif rel := as_file(text):
            found.add(rel)
    return found


def _settings(graph) -> list:
    """Les réglages de chaque nœud ; d'un nœud PIPELINE, ceux de chacun des nœuds internes qu'il surcharge."""
    from wama.common.manifests.builtin.pipeline import node_kind
    found = []
    for node in (graph or {}).get('nodes') or []:
        params = node.get('params') or {}
        found += list(params.values()) if node_kind(node) == 'pipeline' and isinstance(params, dict) else [params]
    return [params for params in found if isinstance(params, dict)]      # autre chose n'est le réglage de rien


def files(graph) -> set:
    """Les chemins que les réglages du graphe portent — un texte quelconque y ressemble : `unopened` ne retient que ce qui en
    est un."""
    return {name for name in _in(_settings(graph)) if isinstance(name, str)}


def voices(graph) -> set:
    """Les voix de médiathèque que ses réglages nomment."""
    return {name for name in _in(_settings(graph)) if not isinstance(name, str)}


def batch_files(graph) -> set:
    """Les fichiers de LOT que ses cards d'entrée désignent."""
    from .entries import entry_of
    found = set()
    for params in _settings(graph):
        try:
            lot = entry_of(params).get('lot')
        except (ValueError, TypeError):              # contenu illisible : le lancement le refuse, en le disant
            continue
        found |= {as_file(lot)} - {''}
    return found


def in_lines(batch_file, reader) -> set:
    """Ce que désignent les lignes d'un fichier de lot, lu au nom de `reader` ; rien s'il ne se lit pas (`unopened` refuse alors le
    fichier lui-même, ou le lancement le dit). Une ligne nue est un fichier pour une app, une consigne pour une autre
    (`entries.lot_lines`) — et une consigne qui nomme un fichier le devient (`tool_api._text_as_file`) : les deux lectures."""
    from wama.common.utils.batch_parsers import extract_batch_file_text, parse_batch_lines
    from wama.common.utils.media_paths import InputRefused, designated_file
    found = set()
    try:
        text = extract_batch_file_text(designated_file(batch_file, reader))
    except (InputRefused, ValueError, RuntimeError, OSError):
        return found
    for plain_as in ('input', 'prompt'):
        try:
            found |= _in(parse_batch_lines(text, plain_as=plain_as)[0])
        except (ValueError, RuntimeError):           # illisible ainsi : l'autre lecture reste
            continue
    return found


def elements(graph) -> set:
    """`{(modèle, numéro, usage)}` des éléments que ses nœuds d'étape désignent par leur numéro."""
    from .node_params import element_argument
    found = set()
    for node in (graph or {}).get('nodes') or []:
        argument, model = element_argument(str(node.get('app') or ''))
        if model is not None and (number := str((node.get('params') or {}).get(argument) or '').strip()):
            found.add((model, number, CHANGE))
    return found


def _told_inside(graph) -> set:
    """Les numéros que ce graphe écrit dans les nœuds INTERNES d'un nœud pipeline. Jugés pour tout nœud que ce réglage
    désignerait : le pipeline référencé peut être à un autre, qui change ce qu'est ce nœud quand il veut."""
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import FUNCTION_NODE_PREFIX, node_kind
    inner = _settings({'nodes': [n for n in (graph or {}).get('nodes') or [] if node_kind(n) == 'pipeline']})
    if not any(inner):
        return set()
    fc.load_all()
    apps = [f'{FUNCTION_NODE_PREFIX}{spec.key}' for spec in fc.FUNCTION_CATALOG.values()]
    return elements({'nodes': [{'app': app, 'params': params} for params in inner for app in apps]})


def written(graph, reader) -> set:
    """Ce que `graph` désigne LUI-MÊME : `named`, et ce qu'il écrit dans les nœuds d'un pipeline qu'il contient — sans ce que
    l'auteur de celui-ci y a mis."""
    return named(graph, reader) | _told_inside(graph)


def named(graph, reader) -> set:
    """Tout ce que `graph` désigne, les lignes de ses fichiers de lot lues au nom de `reader`."""
    found = _in(_settings(graph)) | elements(graph)
    return found.union(*(in_lines(lot, reader) for lot in batch_files(graph)))


# ── Qui peut l'ouvrir ───────────────────────────────────────────────────────────────────────────────────

def _is_file(rel) -> bool:
    """Ce texte est-il un fichier de WAMA ? Dans l'espace d'un compte ou un dossier connecté, toujours, présent ou non : son nom
    même n'est pas à qui ne peut pas l'ouvrir. Ailleurs, s'il existe — un dossier, seulement si une barre dit un chemin."""
    import os
    from django.conf import settings
    if rel.startswith(('users/', 'mounts/')):
        return True
    path = os.path.join(str(settings.MEDIA_ROOT), rel)
    return os.path.isfile(path) or '/' in rel and os.path.isdir(path)


def _opens(person, name) -> bool:
    from django.core.exceptions import ValidationError
    from wama.common.models import ScopedVisibility, owner_id_of
    from wama.common.utils.media_paths import readable_by
    from wama.common.utils.scoping import can_edit, listable_by
    from wama.filemanager.services import resoudre_chemin_lisible
    if isinstance(name, str):
        if name.startswith('mounts/'):
            return resoudre_chemin_lisible(person, name)[0] is not None
        return not _is_file(name) or readable_by(name, person)
    model, pk, use = name
    try:
        rows = model._default_manager.filter(pk=pk)
        row = rows.first()
    except (ValueError, ValidationError):            # pas un numéro de ce modèle
        return False
    if row is None:                                  # le numéro d'une card à naître serait celui de n'importe qui
        return False
    if use == READ:
        return listable_by(rows, person).exists()
    return can_edit(person, row) if issubclass(model, ScopedVisibility) else owner_id_of(row) == person.pk


def label_of(name) -> str:
    if isinstance(name, str):
        return f"« {name.rsplit('/', 1)[-1]} »"
    from wama.common.app_registry import app_identity
    model, pk, _use = name
    return f"l'élément n° {pk} de {app_identity(model._meta.app_label)['label']}"


def unopened(person, names) -> str:
    """Le nom affiché du premier de `names` que `person` ne peut pas ouvrir, ou ''."""
    return next((label_of(name) for name in sorted(names, key=str) if not _opens(person, name)), '')
