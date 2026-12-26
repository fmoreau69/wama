"""RÉALIGNER L'EXISTANT sur la règle unique `app.domaine` — l'étape ⑤ du plan D1-D4 (`ROUTE §10.6 4.5`).

Décisions de Fabien du 2026-12-14 :
  * D1 — un domaine se NOMME `app.domaine` ; ce qui est STOCKÉ porte l'APP, le domaine se lit sur la card
    (`object_type`) ; une ADRESSE sans `object_type` (`MediaVector.surface`, `ObjectGrant.surface`) porte
    le nom du domaine ;
  * D3 — l'existant se réaligne : lignes réécrites (comptes avant / après par table), fichiers déplacés
    sous le dossier de l'app (empreintes sha256 avant / après, références mises à jour) ; l'historique des
    fils de l'assistant ne se réécrit pas (ni les titres des notifications, qui racontent ce qui a eu lieu).

Ce que l'ancienne forme `<préfixe>_<app>` a laissé, et où (mesuré sur la base réelle le 2026-12-15) :
  * des VALEURS égales à l'ancienne clé, dans n'importe quel champ texte de n'importe quel modèle — les
    tables sont trouvées en balayant les modèles, jamais listées (une table oubliée garderait l'ancienne
    forme en silence) ;
  * des outils programmés (`ScheduledAction.tool`) qui nomment l'outil de l'ancienne clé
    (`start_audio_enhancer`) : l'outil est désormais celui de l'app, le domaine passe en argument ;
  * des FICHIERS sous `users/<id>/<ancienne clé>/` — inventoriés depuis le DISQUE, pas depuis la base
    (`migrate_media_to_user_home` : une migration de fichiers qui s'énumère depuis la base ne voit pas
    les orphelins). Leurs références suivent par le repointage commun (`file_references.repoint` : cards,
    listes, provenances, lignes d'exécution, versions).

Le NOM d'un fichier n'est pas réécrit : c'est le nom du résultat, celui que disent ses notifications et
ses lignes d'exécution. Seul son dossier change.

Appelé par la migration locale `common/0069` (à la relance) et, à blanc, par la mesure d'avant
(`realign(apply=False)` n'écrit rien). Réentrant : relancer ne trouve plus rien à faire.
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

#: Le champ qui porte une ADRESSE (le nom du domaine) ; tout autre champ porte l'APP (D1).
ADDRESS_FIELDS = frozenset({'surface'})


def legacy_keys() -> dict:
    """`{ancienne clé: (app, domaine)}` pour chaque domaine qui DÉCLARE ses routes (`route_prefix`), sur
    tout le catalogue, jumelles comprises — la seule forme que la règle retirée fabriquait."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.app_modes import get_domains
    keys = {}
    for app in APP_CATALOG:
        for domain in get_domains(app):
            if domain.get('route_prefix'):
                keys[f"{domain['route_prefix']}_{app}"] = (app, domain['id'])
    return keys


def _text_fields():
    """`(modèle, champ)` de chaque champ texte concret de chaque modèle installé (hors fichiers)."""
    from django.apps import apps
    from django.db import models
    for model in apps.get_models():
        if model._meta.proxy or not model._meta.managed:
            continue
        for field in model._meta.concrete_fields:
            if (isinstance(field, models.CharField) and not isinstance(field, models.FileField)
                    and not field.is_relation):
                yield model, field


def _unique_groups(model) -> list:
    """Les groupes de champs qu'une contrainte d'unicité SANS condition couvre."""
    from django.db.models import UniqueConstraint
    groups = [tuple(c.fields) for c in model._meta.constraints
              if isinstance(c, UniqueConstraint) and c.fields and c.condition is None]
    groups += [tuple(g) for g in model._meta.unique_together]
    return groups


def _conflicts(model, field, old, new) -> int:
    """Combien de lignes, réécrites, en heurteraient une autre par une contrainte d'unicité."""
    hits = 0
    for group in _unique_groups(model):
        if field not in group:
            continue
        others = [f for f in group if f != field]
        for values in model.objects.filter(**{field: old}).values(*others):
            if model.objects.filter(**{field: new, **values}).exists():
                hits += 1
    return hits


def _rows(keys: dict, apply: bool) -> list:
    """Les valeurs égales à une ancienne clé, table par table, et leur réécriture."""
    from django.db import transaction
    report = []
    for model, field in _text_fields():
        for old, (app, domain) in keys.items():
            new = f'{app}.{domain}' if field.name in ADDRESS_FIELDS else app
            if len(new) > (field.max_length or 255):
                continue
            try:
                with transaction.atomic():
                    before = model.objects.filter(**{field.name: old}).count()
            except Exception:
                continue                 # une table de jumelle qui ne suit pas son modèle
            if not before:
                continue
            row = {'table': model._meta.label, 'field': field.name, 'old': old, 'new': new,
                   'before_old': before, 'before_new': model.objects.filter(**{field.name: new}).count(),
                   'conflicts': _conflicts(model, field.name, old, new)}
            if apply:
                if row['conflicts']:
                    raise RuntimeError(f"réalignement refusé : {row}")
                with transaction.atomic():
                    model.objects.filter(**{field.name: old}).update(**{field.name: new})
                row['after_old'] = model.objects.filter(**{field.name: old}).count()
                row['after_new'] = model.objects.filter(**{field.name: new}).count()
                if row['after_old'] or row['after_new'] != row['before_new'] + before:
                    raise RuntimeError(f"comptes incohérents après réécriture : {row}")
            report.append(row)
    return report


def _scheduled(keys: dict, apply: bool) -> list:
    """Les actions programmées qui nomment l'outil d'une ancienne clé : l'outil de l'app, le domaine en
    argument (`tool_api._app_triad_fns`, D1)."""
    from django.db import transaction
    from wama.common.models import ScheduledAction
    report = []
    for old, (app, domain) in keys.items():
        for old_tool, new_tool in ((f'start_{old}', f'start_{app}'), (f'get_{old}_status', f'get_{app}_status')):
            rows = list(ScheduledAction.objects.filter(tool=old_tool))
            if not rows:
                continue
            report.append({'table': 'common.ScheduledAction', 'field': 'tool', 'old': old_tool, 'new': new_tool,
                           'before_old': len(rows)})
            if apply:
                with transaction.atomic():
                    for action in rows:
                        action.tool = new_tool
                        action.args = {**(action.args or {}), 'domain': domain}
                        action.save(update_fields=['tool', 'args'])
    return report


def sha256(path) -> str:
    digest = hashlib.sha256()
    with open(path, 'rb') as handle:
        for block in iter(lambda: handle.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def _files(keys: dict, apply: bool) -> dict:
    """Les fichiers sous `users/<id>/<ancienne clé>/`, déplacés sous `users/<id>/<app>/`, même chemin
    relatif. Par fichier : base écrite AVANT le renommage, dans la même transaction (un renommage qui
    échoue la défait) ; `os.rename`, jamais une copie (même système de fichiers). Un fichier dont la
    place est prise n'est pas déplacé : il est dit."""
    from django.conf import settings
    from django.db import transaction
    from wama.common.utils.file_references import repoint
    from wama.common.utils.video_compat import move_derived
    root = Path(settings.MEDIA_ROOT)
    report = {'moved': [], 'refused': [], 'emptied': []}
    for old, (app, _domain) in keys.items():
        for folder in sorted(root.glob(f'users/*/{old}')):
            if not folder.is_dir():
                continue
            for source in sorted(p for p in folder.rglob('*') if p.is_file()):
                target = root / 'users' / folder.parent.name / app / source.relative_to(folder)
                old_rel, new_rel = source.relative_to(root).as_posix(), target.relative_to(root).as_posix()
                entry = {'from': old_rel, 'to': new_rel, 'size': source.stat().st_size,
                         'sha256_before': sha256(source)}
                if target.exists():
                    report['refused'].append({**entry, 'reason': 'la place est prise'})
                    continue
                if apply:
                    with transaction.atomic():
                        entry['references'] = repoint(old_rel, new_rel)
                        target.parent.mkdir(parents=True, exist_ok=True)
                        os.rename(source, target)
                    move_derived(old_rel, new_rel)      # le fichier parti, sa copie de lecture le suit
                    entry['sha256_after'] = sha256(target)
                    if entry['sha256_after'] != entry['sha256_before']:
                        raise RuntimeError(f"empreinte changée au déplacement : {entry}")
                report['moved'].append(entry)
            if apply:
                # Les dossiers vidés partent, du plus profond au plus haut ; un dossier qui garde un
                # fichier (place prise) reste.
                for directory in sorted((d for d in folder.rglob('*') if d.is_dir()), key=lambda d: -len(d.parts)):
                    if not any(directory.iterdir()):
                        directory.rmdir()
                if not any(folder.iterdir()):
                    folder.rmdir()
                    report['emptied'].append(folder.relative_to(root).as_posix())
    return report


def _projected(keys: dict) -> list:
    """`(app, type, pk, compte)` des souvenirs PROJETÉS encore valides qu'une ancienne clé désigne — lus
    AVANT la réécriture des lignes, qui leur rend l'app."""
    from wama.common.models import MemoryItem
    return [(keys[old][0], otype, oid, uid) for old, otype, oid, uid in
            MemoryItem.objects.filter(source_app__in=list(keys), provenance=MemoryItem.PROV_PROJECTION,
                                      valid_to__isnull=True)
            .values_list('source_app', 'source_object_type', 'source_object_id', 'user_id')]


def _memories(projected: list, apply: bool) -> dict:
    """Ces souvenirs se réécrivent par la projection elle-même (`memory.project.project_object`) : l'ancien
    est invalidé, le nouveau nomme l'app — jamais une phrase retouchée à la main."""
    report = {'projected': len(projected)}
    if apply:
        from wama.common.memory.project import project_object
        report['states'] = [project_object(app, otype, oid, uid) for app, otype, oid, uid in projected]
    return report


def realign(*, apply: bool = False) -> dict:
    """Le réalignement entier ; `apply=False` mesure sans rien écrire. Rend les comptes et les empreintes."""
    keys = legacy_keys()
    projected = _projected(keys)
    rows = _rows(keys, apply)
    return {'keys': {old: f'{app}.{domain}' for old, (app, domain) in keys.items()},
            'rows': rows, 'scheduled': _scheduled(keys, apply), 'files': _files(keys, apply),
            'memories': _memories(projected, apply), 'applied': apply}
