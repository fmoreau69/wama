"""
Le REGISTRE DES JEUX de données — une lecture du corpus `manifests/datasets/`, jamais un stockage.

Décision de Fabien (2026-12-04) : une page pour TOUS les jeux — expérimentation, entraînement,
évaluation —, première pièce de la datathèque (`WAMA_DATA_WORLD` point G). Cadre, mesures et
pratiques retenues : `WAMA_APPRENTISSAGE §8quater`.

LA SOURCE est le manifeste `dataset` (`manifests/builtin/dataset.py`), AUTORÉ : il n'existe aucune
table à tenir d'accord. WAMA désigne un jeu, il n'en stocke aucune donnée. La page, la facette de
la page des licences (`license_audit`), l'outil de l'assistant et le banc lisent CE module.

CE QUI SE CALCULE, parce que le lire serait faux :
  • la licence d'un jeu DÉRIVÉ : la plus contraignante de celles de ses sources et de la sienne.
    Mesuré le 2026-12-04 : deux fusions et un export étaient dits CC BY 4.0 alors qu'ils contiennent
    WIDER FACE, non commercial ;
  • les jeux qui en dérivent (le lien n'est écrit que d'un côté) ;
  • l'usage d'un jeu : les rôles de ses découpages.

⚠ Le dépôt est PUBLIC : un corpus de participants n'entre jamais dans `manifests/`. Le jeu d'un
COMPTE est un manifeste en base, à son auteur (`services/user_datasets`, registre MIXTE depuis le
2026-12-05) : `cards(user=…)` le montre à ceux que sa portée admet, sur la même page.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from wama.common.utils.source_ingest import is_remote

logger = logging.getLogger(__name__)

#: Le rapport de présence qu'écrit `check_datasets` et que lit la page : le partage se consulte la
#: nuit, jamais pendant l'affichage (un partage réseau muet bloquerait la page).
REPORT = 'logs/datasets_report.json'

#: Ce que WAMA écrit dans le dossier d'un jeu : sa fiche de provenance. Exclue de l'empreinte, qui
#: décrit le jeu tel que reçu.
CARD_FILE = 'README.wama.md'

#: Ce qu'un explorateur de fichiers pose dans un dossier qu'on ouvre : ce n'est pas le jeu non plus.
VIEWER_FILES = ('Thumbs.db', 'desktop.ini', '.DS_Store')


def manifests() -> dict:
    """`{clé: manifeste}` de chaque jeu du corpus."""
    from wama.common.manifests.corpus import corpus_manifests
    return {m['key']: m for _path, m in corpus_manifests('dataset') if m.get('key')}


def _source(manifest: dict) -> dict:
    return (manifest.get('body') or {}).get('source') or {}


def _parents(manifest: dict) -> list:
    return [link.get('dataset') for link in (manifest.get('body') or {}).get('derived_from') or []
            if isinstance(link, dict) and link.get('dataset')]


def ancestors(key: str, corpus: dict) -> list:
    """Tous les jeux dont `key` est fait, de proche en proche ; une boucle ne tourne pas."""
    seen, queue = [], list(_parents(corpus.get(key) or {}))
    while queue:
        parent = queue.pop(0)
        if parent in seen or parent == key:
            continue
        seen.append(parent)
        queue += _parents(corpus.get(parent) or {})
    return seen


def license_expression(key: str, corpus: dict) -> str:
    """La licence qui VAUT pour un jeu, en expression SPDX que `license_audit.qualifier` sait lire.

    Celle du jeu ET celles de tout ce dont il est fait (`AND` : on doit les tenir toutes, donc la plus
    contraignante qualifie) ; un jeu qui DÉCLARE n'en avoir pas à lui (`INHERITED_LICENSE`) n'ajoute rien.
    Une licence vide, ou une source absente du corpus, donne `unknown` : un trou ne devient pas un feu vert."""
    from wama.common.manifests.builtin.dataset import INHERITED_LICENSE

    from .license_audit import license_terms
    terms = []
    for name in [key, *ancestors(key, corpus)]:
        stated = _source(corpus.get(name) or {}).get('license') or ''
        if stated != INHERITED_LICENSE:
            terms += license_terms(stated)[1] or ['unknown']
    return ' AND '.join(dict.fromkeys(terms)) or 'unknown'


def authors(key: str, corpus: dict) -> str:
    """Qui citer pour un jeu : son auteur, puis ceux des jeux dont il est fait — un dérivé du labo porte
    les images des autres, et leurs licences demandent de les nommer."""
    named = (_source(corpus.get(name) or {}).get('author') for name in [key, *ancestors(key, corpus)])
    return ' ; '.join(dict.fromkeys(a for a in named if a))


def _overlaps(manifest: dict) -> list:
    return [link for link in (manifest.get('body') or {}).get('overlaps') or []
            if isinstance(link, dict) and link.get('dataset')]


def overlapping(key: str, corpus: dict) -> list:
    """`[(autre jeu, lien, le lien vient de l'autre)]` : les jeux qui ont des photos en commun avec `key`.
    Le lien s'écrit d'UN côté (la fiche du jeu dont on a cherché les photos) et se lit des deux."""
    return ([(link['dataset'], link, False) for link in _overlaps(corpus.get(key) or {})]
            + [(other, link, True) for other, m in sorted(corpus.items()) if other != key
               for link in _overlaps(m) if link['dataset'] == key])


def _family(key: str, corpus: dict) -> list:
    """Le jeu, ceux dont il est fait, ceux qui sont faits de lui."""
    return [key, *ancestors(key, corpus), *(k for k in corpus if key in ancestors(k, corpus))]


def unresolved_links(corpus: dict = None) -> list:
    """`[(jeu, jeu cité)]` pour chaque dérivation ou recouvrement vers un jeu absent du corpus, ou vers soi."""
    corpus = corpus if corpus is not None else manifests()
    return [(key, other) for key, m in sorted(corpus.items())
            for other in _parents(m) + [link['dataset'] for link in _overlaps(m) if link['dataset'] != key]
            if other not in corpus or other == key]


def seen_in_training(benchmark: str, corpus: dict = None) -> dict:
    """`{clé de modèle: preuve}` : les modèles dont on SAIT qu'ils ont été entraînés sur le jeu que
    mesure ce banc (`benchmarks/<nom>` du partage), sur un jeu dont il est fait, sur un jeu fait de lui
    (une fusion qui le contient), ou sur un jeu qui partage des photos avec lui, ses fusions comprises.
    Leur score s'y lit avec cette réserve : il ne dit pas ce qu'ils valent sur des données jamais vues."""
    corpus = corpus if corpus is not None else manifests()
    out = {}
    for key, manifest in corpus.items():
        if benchmark not in ((manifest.get('body') or {}).get('benchmarks') or []):
            continue
        related = [key, *(other for other, _link, _reverse in overlapping(key, corpus))]
        for name in dict.fromkeys(n for k in related for n in _family(k, corpus)):
            for link in (corpus.get(name, {}).get('body') or {}).get('trained_models') or []:
                out.setdefault(link['model'], link['evidence'])
    return out


def trainings_in_weights() -> tuple:
    """`({clé de modèle: jeu d'entraînement}, [modèles dont les poids n'ont rien dit])`, lu dans le fichier
    de poids de chaque détecteur installé (`weights_metadata`). Seul Ultralytics l'inscrit : les autres
    moteurs ne sont pas ouverts. Un poids muet est NOMMÉ — un chemin écrit pour l'autre hôte en est un."""
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.weights_metadata import read_metadata
    rows = AIModel.objects.filter(composition__runtime__engine='ultralytics', is_downloaded=True) \
        .exclude(local_path='').values_list('model_key', 'local_path')
    read = {key: read_metadata(path).get('train_data') for key, path in rows}
    return ({key: str(stated) for key, stated in read.items() if stated},
            sorted(key for key, stated in read.items() if not stated))


def unlisted_trainings(trainings: dict, corpus: dict) -> list:
    """`[(jeu, modèle, jeu écrit dans les poids)]` : les poids citent un jeu du registre (`cited_as`, le nom
    que les entraînements lui donnent) et sa fiche ne nomme pas le modèle — le banc ne préviendrait pas."""
    out = []
    for key, manifest in sorted(corpus.items()):
        body = manifest.get('body') or {}
        listed = {link.get('model') for link in body.get('trained_models') or []}
        out += [(key, model, stated) for model, stated in sorted(trainings.items()) if model not in listed
                and any(name.lower() in stated.lower().replace('\\', '/') for name in body.get('cited_as') or [])]
    return out


# ── Le rapport de présence (écrit par `check_datasets`) ───────────────────────────────────

def share_root() -> str:
    """La racine des jeux sur le partage — la résolution du banc (`bench.benchmark_reference`)."""
    from .mirror_sync import resolve_remote_root
    return resolve_remote_root('DATASETS', 'WAMA_DATASETS_ROOT')


def measure_presence(root=None, corpus: dict = None) -> dict:
    """Compare le partage et le corpus, en LECTURE SEULE et sans ouvrir un jeu : chaque jeu désigné
    est-il là, chaque banc cité a-t-il sa référence, et quel dossier rangé n'a pas de fiche."""
    from wama.common.manifests.builtin.dataset import SHARE_AREAS
    root = Path(root or share_root())
    corpus = corpus if corpus is not None else manifests()
    if not root.is_dir():
        return {'reachable': False, 'root': str(root)}
    on_share = {k: _source(m) for k, m in corpus.items() if _source(m).get('type') == 'share'}
    present = {k: (root / src['ref']).is_dir() for k, src in on_share.items()}
    archives = {k: (root / src['archive']).exists() for k, src in on_share.items() if src.get('archive')}
    benchmarks = {name: (root / 'benchmarks' / name / 'reference.json').is_file()
                  for m in corpus.values() for name in (m.get('body') or {}).get('benchmarks') or []}
    used = {str(v).strip('/') for src in on_share.values() for v in (src['ref'], src.get('archive')) if v}
    stored = set()
    for area in SHARE_AREAS:
        for folder in sorted(p for p in (root / area).glob('*') if p.is_dir()) if (root / area).is_dir() else ():
            rel = f'{area}/{folder.name}'
            # `derived/<nom>` est le jeu ; `sources/` et `archives/` ont un étage de version de plus.
            if area == 'derived':
                stored.add(rel)
            else:
                stored |= {f'{rel}/{v.name}' for v in folder.iterdir() if v.is_dir()}
    unlisted = sorted(s for s in stored if not any(
        u == s or u.startswith(s + '/') or s.startswith(u + '/') for u in used))
    return {'reachable': True, 'root': str(root), 'present': present, 'archives': archives,
            'benchmarks': benchmarks, 'unlisted': unlisted}


def write_report(measure: dict) -> Path:
    from django.conf import settings
    from django.utils import timezone
    path = Path(settings.BASE_DIR) / REPORT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**measure, 'measured_at': timezone.now().isoformat()},
                               ensure_ascii=False, indent=1), encoding='utf-8')
    return path


def read_report() -> dict:
    """Le dernier rapport de présence, ou `{}` : la page dit alors « pas encore vérifié »."""
    from django.conf import settings
    try:
        return json.loads((Path(settings.BASE_DIR) / REPORT).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def listing_fingerprint(folder) -> dict:
    """`{files, bytes, listing_sha256}` d'un dossier : l'empreinte de sa LISTE (chemin et taille de
    chaque fichier), celle posée au rangement du 2026-12-01 (`MOVES_2026-12-01_verification.jsonl`).
    Elle ne lit pas le contenu : elle voit un fichier ajouté, retiré ou tronqué, pas un octet changé."""
    import hashlib
    import os
    lines, size, queue = [], 0, ['']
    while queue:
        inside = queue.pop()
        # `scandir` : sous Windows, la taille vient avec la liste, sans une requête par fichier.
        with os.scandir(Path(folder) / inside) as entries:
            for entry in entries:
                rel = f'{inside}/{entry.name}'.lstrip('/')
                if entry.is_dir():
                    queue.append(rel)
                elif rel != CARD_FILE and entry.name not in VIEWER_FILES:
                    n = entry.stat().st_size
                    size += n
                    lines.append(f'{rel}\t{n}\n')
    return {'files': len(lines), 'bytes': size,
            'listing_sha256': hashlib.sha256(''.join(sorted(lines)).encode('utf-8')).hexdigest()}


# ── Les fiches : ce que montrent la page et l'assistant ───────────────────────────────────

def cards(report: dict = None, user=None) -> list:
    """Une fiche par jeu, libellés français compris, triées par nom — la page, l'outil de
    l'assistant et le compte du registre lisent la même. Avec `user`, les jeux EN BASE qu'il voit
    s'y ajoutent (`user_datasets.account_rows`), chacun avec sa provenance et ses gestes
    (`account`) ; sans lui, le corpus seul — le système."""
    from wama.common.manifests.builtin.dataset import (EVIDENCE, INHERITED_LICENSE, PERSONAL_DATA,
                                                       SHARE_AREAS, SOURCE_STATES, SPLIT_ROLES, SUBJECTS)
    from wama.common.services.model_coverage import class_label
    from wama.model_manager.models import ModelTask

    from .license_audit import qualifier
    from .user_datasets import account_rows, as_dict
    corpus = manifests()
    rows = account_rows(user) if user is not None else {}
    corpus.update({key: row.as_manifest() for key, row in rows.items()})
    report = read_report() if report is None else report
    children = {}
    for key, manifest in corpus.items():
        for parent in _parents(manifest):
            children.setdefault(parent, []).append(key)
    tasks = dict(ModelTask.choices)
    name_of = lambda k: (corpus.get(k) or {}).get('name') or k                     # noqa: E731

    out = []
    for key, manifest in corpus.items():
        body, source = manifest.get('body') or {}, _source(manifest)
        expression = license_expression(key, corpus)
        effective = qualifier(expression)
        own = source.get('license') or ''
        splits = [{'name': name, 'role': split.get('role'), 'count': split.get('count'),
                   'role_label': SPLIT_ROLES.get(split.get('role'), split.get('role')),
                   'description': split.get('description') or ''}
                  for name, split in (source.get('splits') or {}).items()]
        annotations = body.get('annotations') or {}
        fingerprint = source.get('fingerprint') or {}
        on_share = source.get('type') == 'share'
        area = str(source.get('ref') or '').split('/')[0] if on_share else ''
        elsewhere = 'Dépôt public' if '://' in str(source.get('ref') or '') else 'Autre dossier'
        # Présence : un fait DATÉ (rapport de la nuit), jamais un accès au partage.
        presence = (report.get('present') or {}).get(key) if on_share else None
        out.append({
            'key': key, 'name': manifest.get('name') or key,
            'description': manifest.get('description') or '', 'world': manifest.get('world') or '',
            'version': source.get('version') or '', 'author': authors(key, corpus),
            # La page d'origine se suit d'un clic : une adresse web seule (`is_remote`), jamais un
            # `javascript:` venu du manifeste d'un compte.
            'origin': source.get('origin') if is_remote(source.get('origin')) else '',
            'location': source.get('ref') or '',
            'on_share': on_share, 'area': area, 'area_label': SHARE_AREAS.get(area, elsewhere),
            'archive': source.get('archive') or '', 'present': presence,
            'files': fingerprint.get('files'), 'bytes': fingerprint.get('bytes'),
            'license': expression, 'q': effective,
            'license_origin': source.get('license_origin') or '',
            # Il n'a pas de licence à lui, ou son étiquette est plus souple que celle qui vaut : à dire.
            'license_inherited': own == INHERITED_LICENSE or (
                bool(_parents(manifest)) and effective['rang'] > qualifier(own)['rang']),
            'state': source.get('state') or '',
            'state_label': SOURCE_STATES.get(source.get('state'), ''),
            'splits': splits,
            'uses': list(dict.fromkeys(s['role'] for s in splits if s['role'])),
            'uses_label': list(dict.fromkeys(s['role_label'] for s in splits if s['role'])),
            'tasks': [{'key': t, 'label': tasks.get(t, t)} for t in body.get('tasks') or []],
            'subjects': [{'key': s, 'label': SUBJECTS.get(s, s)} for s in body.get('subjects') or []],
            'subjects_label': [SUBJECTS.get(s, s) for s in body.get('subjects') or []],
            'format': annotations.get('format') or '',
            'classes': [{'name': c, 'label': class_label(c)} for c in annotations.get('classes') or []],
            'personal_data': body.get('personal_data') or '',
            'personal_data_label': PERSONAL_DATA.get(body.get('personal_data'), 'Pas encore regardé'),
            'derived_from': [{'key': l['dataset'], 'name': name_of(l['dataset']),
                              'count': l.get('count'), 'evidence': EVIDENCE.get(l.get('evidence'), '')}
                             for l in body.get('derived_from') or []],
            'derivatives': [{'key': k, 'name': name_of(k)} for k in sorted(children.get(key, []))],
            'overlaps': [{'key': other, 'name': name_of(other), 'photos': link.get('photos'),
                          'parts': link.get('parts') or {}, 'itself': other == key, 'theirs': reverse}
                         for other, link, reverse in overlapping(key, corpus)],
            'benchmarks': list(body.get('benchmarks') or []),
            'trained_models': list(body.get('trained_models') or []),
            'issues': list(body.get('issues') or []),
            # Le jeu d'un compte : sa provenance et ce que `user` peut y faire ; None = système.
            'account': as_dict(rows[key], user) if key in rows else None,
        })
    return sorted(out, key=lambda c: c['name'].lower())
