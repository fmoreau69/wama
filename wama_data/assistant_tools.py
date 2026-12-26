"""
Les outils que le monde Data apporte à l'assistant (`common/utils/tool_declarations.register_tool`,
inscrits par `apps.py:ready()`).

⚠ CE QUI SORT D'ICI PEUT ÊTRE LU PAR UN MODÈLE DISTANT, et une donnée expérimentale n'y va jamais
(`WAMA_DATA_WORLD §13.6`). Ces outils disent la STRUCTURE d'une base — ses flux, leurs types, le NOM de ses
attributs et combien de valeurs ils prennent —, jamais une valeur : un participant, un âge, un groupe. Le
NOM d'une base en est une (« P01_ville » dit un participant et un scénario) : les bases se COMPTENT, comme
les croisements absents et les niveaux inconnus. ⚠ Cette garantie s'arrête à cet outil : `list_user_files`
et `find_user_files` rendent, eux, le nom des fichiers (`WAMA_DATA_WORLD §13.20`, à trancher). La commande locale `manage.py draft_dataset` les nomme.
"""
from __future__ import annotations

import logging
import sqlite3
from collections import Counter

from wama.common.utils.tool_declarations import READ, tool_effect

logger = logging.getLogger(__name__)

#: Bases ouvertes au plus pendant un tour de l'assistant : les inventorier prend 4,5 s pour cent
#: (`functions/io/connector.bases_in`, mesuré le 2026-12-24).
MAX_BASES = 100


@tool_effect(READ)
def describe_databases(user, path: str, dataset: str = '', nature: str = '') -> dict:
    """
    Tell what a recorded database, or a folder of them (experiment sessions: .trip, .wdat, .rec), holds:
    its signals with their types, and its attributes counted without their values; with `dataset`,
    also whether they match a dataset the user described. It only reads. What an attribute or a signal
    means is asked to the user, never guessed from its name.

    Call it when the user asks what is in their recordings, wants to describe them as a dataset
    (then `save_my_dataset`, with the returned `signals` and the axes the user names), or asks whether
    they match one. Values never appear, only how many there are: an attribute may describe a person,
    and so may the name of a database, which is therefore counted and never named.

    Args:
        path:    a database, or a folder, as list_user_files and find_user_files give them.
        dataset: the `key` of a dataset (list_datasets) to compare these databases with.
        nature:  with `dataset`: only count the databases holding a signal declared of that nature
                 (cardiac, electrodermal, gaze, vehicle).

    Returns:
        {"databases", "formats", "signals": [{"id","data_type"}] held by every database,
         "partial_signals": {signal: databases holding it}, "untyped",
         "attributes": [{"name","distinct_values"}], "not_readable"?: how many files were left out}
        plus "comparison" with `dataset`, or "containing" with `nature`; or {"error"}.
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
    ignored = sum(1 for f in files if str(f) not in opened)
    left_out = {'not_readable': ignored} if ignored else {}
    if nature:
        return {**_containing(body, lots, dataset, nature), **left_out}
    from .dataset import draft
    proposal = draft(lots, dataset or 'draft')
    answer = {'databases': len(lots), 'formats': sorted({lot.format for lot in lots}),
              'signals': proposal.manifest['body']['signals'],
              'partial_signals': proposal.partial_streams, 'untyped': list(proposal.untyped),
              'attributes': [{'name': name, 'distinct_values': len(values)}
                             for name, values in sorted(proposal.attributes.items())], **left_out}
    if body is not None:
        answer['comparison'] = _comparison(body, lots, dataset)
    return answer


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
    """L'écart de `verify_lots`, sans aucune valeur : les flux se nomment, les bases et les niveaux se
    comptent. Tout ce qui rend l'écart non conforme y est dit."""
    from .dataset import verify_lots
    gap = verify_lots(body, lots)
    return {'dataset': dataset, 'compliant': gap.compliant,
            'missing_signals': dict(Counter(signal for _name, found in gap.bases for signal in found.missing)),
            'mistyped_signals': [{'signal': signal, 'declared': declared, 'found': kind, 'databases': count}
                                 for (signal, declared, kind), count in Counter(
                                     wrong for _name, found in gap.bases for wrong in found.mistyped).items()],
            # Une nature déclarée sur une colonne que le flux n'a pas.
            'misplaced_natures': [{'signal': signal, 'column': column, 'databases': count}
                                  for (signal, column), count in Counter(
                                      wrong for _name, found in gap.bases for wrong in found.misplaced).items()],
            # Un croisement absent n'est pas une faute : une expérimentation en cours est partielle.
            'missing_crossings': dict(Counter(axis for _unit, axis, _level in gap.missing_crossings)),
            'unknown_levels': dict(Counter(axis for axis, _value, _base in gap.unknown_levels)),
            'contradictions': dict(Counter(axis for _unit, axis, _values in gap.contradictions)),
            'axes_not_checked': [axis for axis, _names in gap.unlocated],
            # Combien de fichiers partagent chaque place du plan : il ne les distingue pas.
            'same_place_in_design': [len(names) for _coords, names in gap.same_coordinates]}


def _containing(body: dict, lots: list, dataset: str, nature: str) -> dict:
    from wama.common.manifests.builtin.dataset import SIGNAL_NATURES
    if nature not in SIGNAL_NATURES:
        return {'error': f"Nature inconnue : {nature} (connues : {', '.join(SIGNAL_NATURES)})."}
    from .dataset import declared_natures, lots_with
    found = lots_with(body, lots, nature)
    return {'dataset': dataset, 'databases': len(lots),
            # Aucune base trouvée ne veut rien dire quand le jeu ne déclare pas cette nature.
            'declared': any(kind == nature for _stream, _column, kind in declared_natures(body)),
            'containing': {'nature': nature, 'count': len(found)}}
