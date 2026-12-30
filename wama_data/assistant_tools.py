"""
Les outils que le monde Data apporte à l'assistant (`common/utils/tool_declarations.register_tool`,
inscrits par `apps.py:ready()`).

⚠ CE QUI SORT D'ICI PEUT ÊTRE LU PAR UN MODÈLE DISTANT, et une donnée expérimentale n'y va jamais
(`WAMA_DATA_WORLD §13.6`). Ces outils disent la STRUCTURE d'une base — ses flux, leurs types, le NOM de ses
attributs et combien de valeurs ils prennent —, jamais une valeur lue DANS la base : un participant, un âge,
un groupe. Les bases, elles, se NOMMENT, comme tout fichier (`list_user_files`) : sans leur nom, personne ne
saurait de laquelle on parle. Ce qu'un nom peut dire d'une personne suit le réglage de confidentialité du
compte (décision de Fabien, 2026-12-26), à la porte commune et pour tous les outils : `privacy/gate.py`.
"""
from __future__ import annotations

import logging
import sqlite3
from collections import Counter

from wama.common.utils.tool_declarations import READ, WRITE, tool_effect

logger = logging.getLogger(__name__)

#: Bases ouvertes au plus pendant un tour de l'assistant : les inventorier prend 4,5 s pour cent
#: (`functions/io/connector.bases_in`, mesuré le 2026-12-24).
MAX_BASES = 100


@tool_effect(READ)
def describe_databases(user, path: str, dataset: str = '', nature: str = '') -> dict:
    """
    Tell what a recorded database, or a folder of them (experiment sessions: .trip, .wdat, .rec), holds:
    their names, their signals with their types, and their attributes counted without their values; with `dataset`,
    also whether they match a dataset the user described. It only reads. What an attribute or a signal
    means is asked to the user, never guessed from its name.

    Call it when the user asks what is in their recordings, wants to describe them as a dataset
    (then `save_my_dataset`, with the returned `signals` and the axes the user names), or asks whether
    they match one. The values of an attribute never appear, only how many there are: it may describe a person.

    Args:
        path:    a database, or a folder, as list_user_files and find_user_files give them.
        dataset: the `key` of a dataset (list_datasets) to compare these databases with.
        nature:  with `dataset`: only name the databases holding a signal declared of that nature
                 (cardiac, electrodermal, gaze, vehicle).

    Returns:
        {"databases": how many, "names", "formats", "signals": [{"id","data_type"}] held by every database,
         "partial_signals": {signal: names of the databases holding it}, "untyped",
         "attributes": [{"name","distinct_values"}], "not_readable"?: names of the files left out}
        plus "comparison" with `dataset`, or "containing" with `nature` (there, "all" stands for the name of
        every database); or {"error"}.
    """
    from wama.tool_api import _signed_in_refusal
    if refusal := _signed_in_refusal(user):
        return refusal
    if nature and not dataset:
        return {'error': "La nature d'un signal est déclarée par un jeu de données : donner `dataset`."}
    body = None
    if dataset:
        from wama.common.services.datasets import manifest_seen_by
        manifest = manifest_seen_by(dataset, user)
        if manifest is None:
            return {'error': f"Jeu inconnu : {dataset}. Appeler list_datasets pour les clés."}
        body = manifest.get('body') or {}

    place, refused = _place(user, path)
    if refused:
        return refused
    from .functions.io.connector import bases_in, connect
    try:
        files = bases_in(place) if place.is_dir() else [place]
        if len(files) > MAX_BASES:
            return {'error': f"Ce dossier contient {len(files)} bases : en désigner un sous-dossier "
                             f"({MAX_BASES} au plus par appel)."}
        lots = connect(place)
    except ValueError as exc:                          # rien de connectable : le Connector dit pourquoi
        return {'error': str(exc)}
    except (OSError, sqlite3.Error) as exc:
        logger.warning('[describe_databases] %s illisible : %s', place, exc)
        return {'error': f"Une base de « {place.name} » est illisible ({type(exc).__name__})."}

    # Un fichier abîmé porte l'extension d'une base et aucun lecteur ne le reconnaît : `connect` l'écarte
    # sans le dire, et le compte rendu serait faux d'autant.
    opened = {lot.path for lot in lots}
    ignored = [f.relative_to(place).as_posix() if f != place else f.name for f in files if str(f) not in opened]
    left_out = {'not_readable': ignored} if ignored else {}
    if nature:
        return {**_containing(body, lots, dataset, nature), **left_out}
    from .dataset import draft, lot_names
    proposal, names = draft(lots, dataset or 'draft'), lot_names(lots)
    answer = {'databases': len(lots), 'names': names, 'formats': sorted({lot.format for lot in lots}),
              'signals': proposal.manifest['body']['signals'],
              'partial_signals': {signal: [name for name, lot in zip(names, lots) if signal in lot.streams]
                                  for signal in proposal.partial_streams},
              'untyped': list(proposal.untyped),
              'attributes': [{'name': name, 'distinct_values': len(values)}
                             for name, values in sorted(proposal.attributes.items())], **left_out}
    if body is not None:
        answer['comparison'] = _comparison(body, lots, dataset)
    return answer


@tool_effect(READ)
def list_data_formats(user, query: str = '') -> dict:
    """
    List the data file formats WAMA handles: for each extension, whether it is read, written as a database
    (streams, units, linked videos) or exported as a table, and what is declared but not written yet.

    Call it to answer "can WAMA read a .rec?", "can I export to MATLAB?", before guessing. The page of the
    same list is `page`. What a given file contains is `describe_databases`.

    Args:
        query: words that the extension, its uses or its description must all contain.

    Returns:
        {"formats": [{"extension","nature","uses","state","description","connected_without_copy"}],
         "count", "total", "page"} or {"error"}
    """
    from wama.tool_api import _signed_in_refusal
    if refusal := _signed_in_refusal(user):
        return refusal
    from django.urls import reverse

    from .formats import entries
    found, rows = entries(), []
    for extension, card in found.items():
        reader = card['reader'] or {}
        row = {'extension': extension, 'nature': card['nature'], 'uses': card['uses'], 'state': card['state'],
               'description': card['description'],
               'connected_without_copy': bool(reader.get('database'))}
        text = ' '.join([extension, card['nature'], card['state'], *card['uses'],
                         *(part['description'] for part in (card['reader'], card['container'], card['export']) if part)]).lower()
        if all(word in text for word in str(query or '').lower().split()):
            rows.append(row)
    return {'formats': rows, 'count': len(rows), 'total': len(found), 'page': reverse('wama_data:formats_catalog')}


@tool_effect(READ, sub_agent=False, reason="Interroge un ordinateur du réseau : le tour principal seul, à la demande de la personne.")
def find_lsl_streams(user, address: str) -> dict:
    """
    Look for the LSL streams a computer broadcasts right now (EEG, eye tracker, markers…). It records nothing.

    Args:
        address: the address of the computer the device is plugged into, as the network sees it (192.168.1.20).

    Returns:
        {"address", "streams": [{"name","type","channels","rate","computer"}], "reason": why nothing is heard and what
         to do, empty otherwise} or {"error"}
    """
    from wama.tool_api import _signed_in_refusal
    if refusal := _signed_in_refusal(user):
        return refusal
    from . import lsl_direct
    try:
        return lsl_direct.streams_at(address)
    except lsl_direct.Unreachable as exc:
        return {'error': str(exc)}


@tool_effect(WRITE, approval='Enregistrer des flux LSL')
def listen_to_lsl(user, address: str, streams: list) -> dict:
    """
    Start RECORDING LSL streams of a computer. WAMA listens until `stop_acquisition`, or until none of them has been broadcast
    for ten minutes.
    The recording then waits in the « En direct » tab.

    Args:
        address: as given to find_lsl_streams.
        streams: the names of the streams to record, as find_lsl_streams gives them.

    Returns:
        {"computer": {"id","name","label","advice","streams"}} or {"error"}
    """
    from wama.tool_api import _signed_in_refusal
    if refusal := _signed_in_refusal(user):
        return refusal
    from . import lsl_direct
    try:
        return {'computer': lsl_direct.listen(user, address, [streams] if isinstance(streams, str) else streams)}
    except lsl_direct.Unreachable as exc:
        return {'error': str(exc)}


@tool_effect(READ)
def list_acquisition_computers(user) -> dict:
    """
    Where each computer that sends recordings to WAMA stands, WAMA's own LSL listenings included: the step reached, what it
    said, what to do when a step failed (`advice`), the streams it hears and how many values of each. Never a value itself.

    Returns:
        {"computers": [{"id","name","software","here": led by WAMA,"label","over","silent","said","advice",
         "streams": [{"name","computer","count"}]}]} or {"error"}
    """
    from wama.tool_api import _signed_in_refusal
    if refusal := _signed_in_refusal(user):
        return refusal
    from wama.common.services.sending_computers import computers_of
    return {'computers': computers_of(user)}


@tool_effect(WRITE, approval="Terminer un enregistrement")
def stop_acquisition(user, computer_id: int, revoke: bool = False) -> dict:
    """
    End an LSL listening led by WAMA (`here`). What was recorded is kept. A relay running on another computer only stops there.

    Args:
        computer_id: the `id` given by list_acquisition_computers.
        revoke: withdraw the computer instead: its key sends nothing any more, its recordings stay.

    Returns:
        {"stopping": true}, {"revoked": true} or {"error"}
    """
    from wama.tool_api import _signed_in_refusal
    if refusal := _signed_in_refusal(user):
        return refusal
    from wama.common.services.sending_computers import ask_stop, forget
    if revoke:
        return {'revoked': True} if forget(user, computer_id) else {'error': "Ce poste n'existe pas."}
    if ask_stop(user, computer_id):
        return {'stopping': True}
    return {'error': "Rien à terminer ici : ce poste n'existe pas, ou son enregistrement ne s'arrête que sur son PC."}


def _place(user, path: str):
    """`(chemin disque, None)` d'une base ou d'un dossier de l'arbre de `user`, sinon `(None, refus)` :
    les deux règles du gestionnaire, un dossier puis un fichier."""
    from wama.common.services.user_files import folder_root
    from wama.tool_api import _resolve_user_path
    root = folder_root(user, path)
    try:
        if root is not None and root['abs'].is_dir():
            return root['abs'], None
    except OSError:                                    # montage décroché
        return None, {'error': f"Dossier injoignable : {path}"}
    return _resolve_user_path(user, path)


def _comparison(body: dict, lots: list, dataset: str) -> dict:
    """L'écart de `verify_lots`, sans aucune valeur : les flux et les bases se nomment, les niveaux se
    comptent. Tout ce qui rend l'écart non conforme y est dit."""
    from .dataset import verify_lots
    gap = verify_lots(body, lots)

    def concerned(what) -> dict:
        """`{écart: bases qui le portent}`, dans l'ordre où elles sont connectées."""
        found: dict = {}
        for name, base in gap.bases:
            for wrong in what(base):
                found.setdefault(wrong, []).append(name)
        return {wrong: _named(names, len(lots)) for wrong, names in found.items()}

    return {'dataset': dataset, 'compliant': gap.compliant,
            'missing_signals': concerned(lambda base: base.missing),
            'mistyped_signals': [{'signal': signal, 'declared': declared, 'found': kind, 'databases': names}
                                 for (signal, declared, kind), names in concerned(lambda b: b.mistyped).items()],
            # Une nature déclarée sur une colonne que le flux n'a pas.
            'misplaced_natures': [{'signal': signal, 'column': column, 'databases': names}
                                  for (signal, column), names in concerned(lambda b: b.misplaced).items()],
            # Un croisement absent n'est pas une faute : une expérimentation en cours est partielle.
            'missing_crossings': dict(Counter(axis for _unit, axis, _level in gap.missing_crossings)),
            'unknown_levels': dict(Counter(axis for axis, _value, _base in gap.unknown_levels)),
            'contradictions': dict(Counter(axis for _unit, axis, _values in gap.contradictions)),
            # Les bases qui ne situent pas un axe : rien de lui n'y a été contrôlé.
            'axes_not_checked': {axis: _named(names, len(lots)) for axis, names in gap.unlocated},
            # Les bases qui partagent une même place du plan : il ne les distingue pas.
            'same_place_in_design': [list(names) for _coords, names in gap.same_coordinates]}


def _named(names, total: int):
    """Les bases concernées ; « all » quand elles le sont toutes : la liste entière est déjà dite."""
    return 'all' if len(names) == total else list(names)


def _containing(body: dict, lots: list, dataset: str, nature: str) -> dict:
    from wama.common.manifests.builtin.dataset import SIGNAL_NATURES
    if nature not in SIGNAL_NATURES:
        return {'error': f"Nature inconnue : {nature} (connues : {', '.join(SIGNAL_NATURES)})."}
    from .dataset import declared_natures, lots_with
    found = lots_with(body, lots, nature)
    return {'dataset': dataset, 'databases': len(lots),
            # Aucune base trouvée ne veut rien dire quand le jeu ne déclare pas cette nature.
            'declared': any(kind == nature for _stream, _column, kind in declared_natures(body)),
            'containing': {'nature': nature, 'count': len(found), 'names': _named(list(found), len(lots))}}
