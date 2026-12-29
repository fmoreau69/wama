"""
La liste de lecture : les fichiers des éléments PROTÉGÉS, pour ce qui lit le DISQUE sans passer par WAMA
(`ROADMAP §16.4bis`) — une session de développement ouvre `media/` directement.

WAMA écrit la liste (`logs/protected_files.json`, hors du dépôt), le crochet `.claude/hooks/protected_files.py`
la confronte à chaque lecture. Des EMPREINTES de chemins, jamais les chemins : la liste ne nomme personne. Un
dossier qui contient un fichier protégé y figure aussi. Récrite dès qu'une protection change et toutes les dix
minutes (une copie, un résultat naissent sans geste) ; un fichier né entre deux passages n'y est pas encore."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

from django.conf import settings

FILE_NAME = 'protected_files.json'


def list_path() -> Path:
    return Path(settings.BASE_DIR) / 'logs' / FILE_NAME


def fingerprint(rel: str) -> str:
    """L'empreinte d'un chemin relatif à `media/` — la même règle que le crochet, qui ne charge pas Django. La
    casse est ignorée : Windows ouvre le même fichier sous toutes ses graphies."""
    return hashlib.sha256(rel.replace('\\', '/').strip('/').lower().encode('utf-8')).hexdigest()


def protected_paths() -> dict:
    """`{chemin relatif à media/: niveau}` de tout ce que portent les éléments protégés, le plus strict de TOUS leurs
    porteurs : une session de développement n'a pas à savoir chez qui le même contenu est protégé."""
    from django.apps import apps

    from wama.common.models import LineageLink
    from wama.common.services.protection import (RANK, any_marked, levels_of_paths, offered_levels,
                                                 protected_elements)
    from wama.common.utils.file_references import every_reference
    if not any_marked():
        return {}
    holders: dict = {}
    for path, label, _field, pk in every_reference(excluded=()):
        holders.setdefault(label, {}).setdefault(pk, []).append(path)
    found: dict = {}
    for label, paths_of in holders.items():
        model = apps.get_model(label)
        if not offered_levels(model):
            continue
        for item, level in protected_elements(model.objects.filter(pk__in=list(paths_of))):
            for path in paths_of[item.pk]:
                if RANK[level] > RANK[found.get(path, '')]:
                    found[path] = level
    # Les fichiers qu'aucun champ ne porte : un texte rendu pour un envoi, un fichier libéré, une copie de lecture.
    loose = LineageLink.objects.exclude(derived_path='').values_list('derived_path', flat=True).distinct()
    for path, level in levels_of_paths(loose).items():
        if RANK[level] > RANK[found.get(path, '')]:
            found[path] = level
    return found


def write_list(target: Path | None = None) -> int:
    """Récrit la liste d'un seul geste ; rend le nombre de fichiers protégés."""
    target = Path(target or list_path())
    paths = protected_paths()
    folders = {fingerprint(str(parent)) for path in paths for parent in Path(path).parents if str(parent) != '.'}
    partial = target.with_suffix('.part')
    partial.write_text(json.dumps({'files': {fingerprint(p): level for p, level in paths.items()},
                                   'folders': sorted(folders)}), encoding='utf-8')
    os.replace(partial, target)
    return len(paths)
