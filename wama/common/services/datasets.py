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


def manifest_seen_by(key: str, user) -> dict | None:
    """Le manifeste du jeu `key` tel que `user` le voit — le sien, un jeu partagé avec lui, ou celui du
    corpus (la même préséance que `cards`) ; None s'il n'en voit aucun de ce nom."""
    from .user_datasets import account_rows
    row = account_rows(user).get(key)
    return row.as_manifest() if row is not None else manifests().get(key)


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


# ── L'ACQUISITION d'un jeu publié, par son manifeste (2026-12-20) ─────────────────────────
# Fabien, 2026-12-20 : « On fait tout par la route, on éprouve la route, on la corrige si besoin » ;
# FLORES+ « rentre dans les datasets d'évaluation avec tout le système d'évaluation ». Le patron était
# écrit (`WAMA_APPRENTISSAGE §8ter`, « Premiers jeux entrés », 2026-12-01 : le jeu tel que publié sous
# `sources/<jeu>/<version>/`, l'empreinte publiée vérifiée AVANT, sa provenance dans `README.wama.md`)
# et joué jusqu'ici par un script de session à chaque jeu (DIODE, DDAD, fr-bench-pdf2md). Le geste
# vit ICI, une fois, et ne lit que le MANIFESTE : l'origine (`body.source.origin`, adresse du dépôt),
# la révision FIGÉE (`version`, un commit), la place sur le partage (`ref`), la licence.
# Le téléchargement est celui des corpus d'évaluation (`asr_eval_corpus`) : fichier par fichier, la
# reprise commune aux attentes longues d'une source qui limite ses appels (`network_retry.
# RATE_LIMIT_WAITS_S`, un 429 du Hub compris) ; jeton de la personne qui lance
# (`api_keys.download_token`), refus d'accès dit comme tel, chaque fichier confronté à ce que le Hub
# PUBLIE (`model_installer.published_mismatches`). Le jeu arrive dans `incoming/` (zone de DÉPÔT de
# l'arborescence décidée le 2026-12-01), et ne se range sous `sources/` qu'entier et vérifié.

def hub_datasets() -> str:
    """Adresse d'un jeu du Hub, telle que la porte `body.source.origin` — l'adresse DÉCLARÉE de la
    source (`external_sources`, son domicile), pas l'adresse effective qu'un miroir peut remplacer :
    une origine de manifeste est une identité publique (revérification du 2026-12-20 : elle était
    recopiée ici)."""
    from wama.common.external_sources import HUGGINGFACE, get
    return f"{get(HUGGINGFACE).base.rstrip('/')}/datasets/"


#: Zone de dépôt du partage : un jeu y arrive, puis se range.
INCOMING = 'incoming'
#: La table de correspondance du partage (`WAMA_APPRENTISSAGE §8ter` : « manifeste + MOVES.csv ») :
#: une ligne par déplacement, à sa racine, jamais réécrite — seulement prolongée.
MOVES_FILE = 'MOVES.csv'
MOVES_HEADER = ('date', 'ancien', 'nouveau', 'fichiers', 'octets', 'verification')


def record_move(root, old: str, new: str, files: int, size: int, verification: str, *, day=None):
    """Ajoute la ligne d'un déplacement à `MOVES.csv` (en-tête posé si le fichier n'existe pas) —
    le format des rangements du 2026-10-10 au 2026-12-05, que ce geste reprend (Fabien, 2026-12-21 :
    « ok pour MOVES.csv »)."""
    import csv
    import io

    from django.utils import timezone
    path = Path(root) / MOVES_FILE
    row = io.StringIO()
    writer = csv.writer(row, lineterminator='\n')
    if not path.exists():
        writer.writerow(MOVES_HEADER)
    writer.writerow([(day or timezone.localdate()).isoformat(), old, new, files, size, verification])
    with path.open('a', encoding='utf-8', newline='') as handle:
        handle.write(row.getvalue())
    return path
#: Ce que la librairie du Hub pose dans un dossier de téléchargement : son état, pas le jeu.
HUB_STATE_DIR = '.cache'


def hub_origin(manifest: dict) -> tuple:
    """`(dépôt, révision)` d'un jeu publié sur le Hub, ou `('', raison)` : la route ne tire qu'une
    origine FIGÉE — un commit, jamais une branche ni « la dernière » (règle des origines,
    `AGENTS.md` § LIBRAIRIES ET MODÈLES PAR LA ROUTE)."""
    import re
    source = _source(manifest)
    origin = str(source.get('origin') or '').rstrip('/')
    hub = hub_datasets()
    if not origin.startswith(hub):
        return '', f"origine hors du Hub ({origin or 'aucune'}) : la route ne sait tirer qu'un jeu du Hub"
    repo = origin[len(hub):]
    if repo.count('/') != 1:
        return '', f"origine {origin} : « organisation/jeu » attendu"
    version = str(source.get('version') or '')
    if not re.fullmatch(r'[0-9a-f]{40}', version):
        return '', f"version « {version} » : la révision figée (un commit de 40 caractères) est exigée"
    return repo, version


def _received(folder: Path) -> list:
    """`[(chemin relatif, taille)]` de ce qui est arrivé, l'état de la librairie du Hub exclu."""
    return sorted((path.relative_to(folder).as_posix(), path.stat().st_size)
                  for path in folder.rglob('*')
                  if path.is_file() and HUB_STATE_DIR not in path.relative_to(folder).parts)


def provenance_card(manifest: dict, repo: str, revision: str, count: int) -> str:
    """Le `README.wama.md` d'un jeu acquis, écrit DEPUIS son manifeste (rien n'y est saisi à part)."""
    from django.utils import timezone
    source = _source(manifest)
    splits = '; '.join(f"`{name}` ({split.get('count', '?')}, {split.get('role', '')})"
                       for name, split in (source.get('splits') or {}).items())
    benchmarks = (manifest.get('body') or {}).get('benchmarks') or []
    return '\n'.join(line for line in (
        f"# {manifest.get('name') or manifest.get('key')} — révision {revision[:8]}",
        '',
        f"- **Jeu** : {manifest.get('description') or ''}",
        f"- **Auteur** : {source.get('author') or 'non établi'}",
        f"- **Licence** : {source.get('license') or 'non établie'} — {source.get('license_origin') or ''}"
        + (f" ({source['license_url']})" if source.get('license_url') else ''),
        f"- **Origine** : dépôt Hugging Face `{repo}` (type dataset), révision `{revision}`.",
        f"- **Empreinte** : chacun des {count} fichiers vérifié contre l'empreinte que le Hub publie à "
        "cette révision (SHA-256 des fichiers LFS, SHA-1 de blob git des autres), taille comprise, "
        "AVANT d'être rangé ici.",
        f"- **Acquis le** : {timezone.now().date().isoformat()}, par WAMA (`manage.py acquire_dataset "
        f"{manifest.get('key')}`), tel que publié — rien n'est modifié ici.",
        f"- **Découpages** : {splits}" if splits else None,
        f"- **Bancs** : {', '.join(f'`benchmarks/{name}`' for name in benchmarks)}" if benchmarks else None,
    ) if line is not None) + '\n'


def acquire(key: str, *, user=None, apply: bool = False, corpus: dict = None, root=None,
            say=logger.info) -> dict:
    """Tire le jeu `key` tel que son manifeste le déclare, le vérifie, le range — ou, sans `apply`,
    dit ce qui serait fait (plan : dépôt, révision, nombre de fichiers et d'octets publiés, place).

    Rend `{'ok': True, 'target', 'verified': {'against': 'published', 'count'}, 'fingerprint'}` (la
    fiche doit porter cette empreinte : `check_datasets --fingerprint` la recompte), ou
    `{'ok': False, 'error'}`. Un jeu déjà rangé n'est jamais réécrit (`sources/` est immuable) ; un
    fichier dont l'empreinte diffère laisse le dépôt dans `incoming/`, rien n'est rangé.
    `say(texte)` : ce que l'appelant dit pendant une attente (la commande l'écrit à l'écran)."""
    import shutil

    from wama.accounts.api_keys import download_token
    from wama.common.utils.network_retry import RATE_LIMIT_WAITS_S, with_retries
    from wama.model_manager.services.model_installer import _is_access_refusal, published_mismatches
    from wama.model_manager.services.prospector import hub_files

    corpus = corpus if corpus is not None else manifests()
    manifest = corpus.get(key)
    if manifest is None:
        return {'ok': False, 'error': f"aucun manifeste `dataset` « {key} »"}
    source = _source(manifest)
    ref = str(source.get('ref') or '').strip('/')
    if source.get('type') != 'share' or not ref.startswith('sources/'):
        return {'ok': False, 'error': f"« {key} » ne se range pas sous `sources/` du partage ({ref or 'aucune place'})"}
    repo, revision = hub_origin(manifest)
    if not repo:
        return {'ok': False, 'error': revision}
    root = Path(root or share_root())
    if not root.is_dir():
        return {'ok': False, 'error': f"partage des jeux injoignable ({root})"}
    target = root / ref
    if target.exists():
        return {'ok': False, 'present': True, 'target': str(target),
                'error': f"{ref} existe déjà — un jeu rangé n'est jamais réécrit "
                         f"(`check_datasets --fingerprint {key}` le recompte)"}
    token = download_token(user, 'huggingface')
    published = hub_files(repo, revision=revision, token=token, repo_type='dataset')
    if published is None:
        return {'ok': False, 'error': f"fichiers publiés de {repo}@{revision[:8]} illisibles "
                                      "(dépôt injoignable ou accès refusé)"}
    if not published:
        # Revérification du 2026-12-20 : une liste vide passait toutes les vérifications — rien de
        # faux, rien d'absent — et rangeait un dossier vide comme un jeu.
        return {'ok': False, 'error': f"{repo}@{revision[:8]} ne publie aucun fichier : rien à ranger"}
    plan = {'repo': repo, 'revision': revision, 'files': len(published),
            'bytes': sum((s.lfs['size'] if getattr(s, 'lfs', None) else s.size) or 0 for s in published),
            'target': str(target)}
    if not apply:
        return {'ok': True, 'dry_run': True, **plan}

    staging = root / INCOMING / key / revision[:8]
    staging.mkdir(parents=True, exist_ok=True)
    try:
        from huggingface_hub import hf_hub_download
        # FICHIER PAR FICHIER, comme `asr_eval_corpus` : `snapshot_download` AVALE le 429 du Hub et
        # rend en silence le dossier à moitié rempli (vécu sur FLORES+ le 2026-12-20, au 172ᵉ
        # fichier sur 528) — aucune reprise ne le voit. Un fichier, lui, lève, et la reprise commune
        # attend la fenêtre de la source. Un fichier déjà reçu à cette révision ne se redemande pas
        # (la librairie le sait par son état local) : relancer reprend où l'on s'était arrêté.
        for n, sibling in enumerate(published, 1):
            with_retries(lambda: hf_hub_download(repo, sibling.rfilename, repo_type='dataset',
                                                 revision=revision, local_dir=str(staging),
                                                 token=token),
                         repo, waits=RATE_LIMIT_WAITS_S, max_wait_s=RATE_LIMIT_WAITS_S[-1],
                         on_retry=lambda attempt, total, wait, reason: say(
                             f"{repo} : {reason} au fichier {n}/{len(published)} — nouvel essai "
                             f"{attempt}/{total} dans {wait:g} s"))
    except Exception as e:
        if _is_access_refusal(e):
            return {'ok': False, 'reason': 'gated', 'staging': str(staging),
                    'error': f"{repo} est à accès contrôlé : le compte du jeton doit avoir accepté "
                             f"ses conditions sur {hub_datasets()}{repo} (jeton : « Mes connexions »)"}
        return {'ok': False, 'staging': str(staging), 'error': f"{type(e).__name__}: {e}"}
    received = _received(staging)
    wrong, unknown = published_mismatches(staging, received, published)
    missing = sorted({s.rfilename for s in published} - {rel for rel, _ in received})
    if wrong or unknown or missing:
        return {'ok': False, 'staging': str(staging),
                'error': f"{repo}@{revision[:8]} : rien n'est rangé — "
                         + '; '.join([reason for _, reason in wrong[:3]]
                                     + [f"absent du dépôt : {rel}" for rel in unknown[:3]]
                                     + [f"non reçu : {rel}" for rel in missing[:3]])}
    shutil.rmtree(staging / HUB_STATE_DIR, ignore_errors=True)
    target.parent.mkdir(parents=True, exist_ok=True)
    staging.rename(target)                    # même partage : un renommage, jamais copie puis effacement
    # `incoming/<jeu>/` devenu vide part ; `incoming/` reste (dossier de l'arborescence décidée).
    if not any(staging.parent.iterdir()):
        staging.parent.rmdir()
    (target / CARD_FILE).write_text(provenance_card(manifest, repo, revision, len(received)),
                                    encoding='utf-8')
    fingerprint = listing_fingerprint(target)
    record_move(root, staging.relative_to(root).as_posix(), ref, fingerprint['files'],
                fingerprint['bytes'], acquired_verification(repo, revision, len(received)))
    return {'ok': True, **plan, 'verified': {'against': 'published', 'count': len(received)},
            'fingerprint': fingerprint}


def acquired_verification(repo: str, revision: str, count: int) -> str:
    """La colonne « verification » de `MOVES.csv` pour un jeu acquis : ce qui a été confronté, à quoi."""
    return (f"{count} fichiers confrontés à l'empreinte publiée par le Hub "
            f"(huggingface:{repo}@{revision}) avant rangement")


# ── Les fiches : ce que montrent la page et l'assistant ───────────────────────────────────

def cards(report: dict = None, user=None) -> list:
    """Une fiche par jeu, libellés français compris, triées par nom — la page, l'outil de
    l'assistant et le compte du registre lisent la même. Avec `user`, les jeux EN BASE qu'il voit
    s'y ajoutent (`user_datasets.account_rows`), chacun avec sa provenance et ses gestes
    (`account`) ; sans lui, le corpus seul — le système."""
    from wama.common.manifests.builtin.dataset import (EVIDENCE, INHERITED_LICENSE, PERSONAL_DATA,
                                                       SHARE_AREAS, SIGNAL_NATURES, SOURCE_STATES, SPLIT_ROLES,
                                                       SUBJECTS, signal_natures)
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
            # Ce que MESURENT ses flux, déclaré par une personne (`signals[].nature`).
            'natures_label': list(dict.fromkeys(
                SIGNAL_NATURES.get(nature, nature) for signal in body.get('signals') or []
                for _column, nature in signal_natures(signal))),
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
