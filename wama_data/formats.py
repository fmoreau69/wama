"""
Les FORMATS du monde Data, vus d'ensemble (2026-12-29, décision de Fabien : *« un seul registre […] avec
tri/filtre/recherche comme les autres pages registre »*, et pas de manifeste par format).

Trois registres disent chacun une capacité : les lecteurs (`sources.READERS`), les conteneurs écrits
(`containers.SCHEMAS`), les formats de table exportés (`core/export.FORMATS`). Une personne, elle, part d'un
FICHIER : « que peut-on faire d'un .xlsx ? ». Ce module réunit donc les trois par extension. Il ne déclare
rien : ajouter un format reste déposer un lecteur, un schéma ou un écrivain, et la page le montre.

Lu par la page (`views.formats`), par l'outil de l'assistant (`assistant_tools.list_data_formats`) et par les
fiches des trois registres (`apps._register_registries`).
"""
from __future__ import annotations

#: Ce qu'on peut faire d'un fichier — les facettes de la page, dans l'ordre où elles s'y lisent.
READ, WRITE, EXPORT = 'Lire', 'Écrire une base', 'Exporter une table'
#: Une BASE garde ses flux et ses liens et se branche sans copie ; un fichier PLAT est une table.
DATABASE, FLAT = 'Base', 'Fichier plat'
IN_SERVICE, TO_WRITE = 'En service', 'À écrire'


def reader_entries() -> dict:
    """`{format: fiche}` des lecteurs. Une capacité facultative se lit au lecteur qui la REDÉFINIT."""
    from .sources import READERS, SourceReader

    def offers(reader, capacity) -> bool:
        return getattr(type(reader), capacity) is not getattr(SourceReader, capacity)
    return {key: {'format': key, 'extensions': list(reader.extensions), 'description': reader.description,
                  'database': reader.nature == 'dataset', 'traced_by_window': offers(reader, 'window'),
                  'counted': offers(reader, 'stream_facts')}
            for key, reader in READERS.items()}


def container_entries() -> dict:
    """`{format: fiche}` des bases que WAMA écrit."""
    from .containers import SCHEMAS
    return {key: {'format': key, 'extension': schema.extension, 'description': schema.description}
            for key, schema in SCHEMAS.items()}


def export_entries() -> dict:
    """`{extension sans point: fiche}` des tables exportées ; `writable` à faux est la dette, dite."""
    from .core.export import FORMATS, writable_formats
    from .functions.io import export  # noqa: F401  (il fournit les écrivains des formats à bibliothèque)
    ready = set(writable_formats())
    return {key: {'format': key, 'extension': f'.{key}', 'description': found.description, 'writable': key in ready}
            for key, found in FORMATS.items()}


def entries() -> dict:
    """`{extension: fiche}` : `reader`, `container`, `export` (la fiche du registre, ou None), `description`
    (la première des trois), `uses`, `nature`, `state`."""
    found: dict = {}

    def card(extension):
        return found.setdefault(extension, {'extension': extension, 'reader': None, 'container': None, 'export': None})
    for reader in reader_entries().values():
        for extension in reader['extensions']:
            card(extension)['reader'] = reader
    for container in container_entries().values():
        card(container['extension'])['container'] = container
    for export in export_entries().values():
        card(export['extension'])['export'] = export
    for one in found.values():
        reader, export = one['reader'], one['export']
        one['description'] = (reader or one['container'] or export)['description']
        one['uses'] = [use for use, held in ((READ, reader), (WRITE, one['container']), (EXPORT, export)) if held]
        one['nature'] = DATABASE if one['container'] or (reader and reader['database']) else FLAT
        one['state'] = TO_WRITE if export and not export['writable'] else IN_SERVICE
    return dict(sorted(found.items()))
