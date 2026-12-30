"""
Pipeline accept→download→register — installation de modèles dans WAMA.

Étape 2 du système d'auto-maintenance : une fois un modèle ACCEPTÉ (par l'admin, ou plus tard
par la prospection validée), on le télécharge AU BON ENDROIT puis on l'enregistre dans le
catalogue `AIModel` pour qu'il devienne visible/sélectionnable.

Ollama d'abord : `POST /api/pull` sur le démon LOCAL = API officielle (le démon parle au
registre, pas nous → aucun scraping). HF viendra ensuite (règle AGENTS.md : path→env→import).
"""
from __future__ import annotations

import functools
import json
import logging
import os
import re
from contextlib import contextmanager, nullcontext
from pathlib import Path

from wama.common.external_sources import github_release_of
from wama.common.utils.disk_utils import tree_bytes

logger = logging.getLogger(__name__)


def pull_ollama_model(name: str, timeout: int = 1800, progress=None):
    """
    Télécharge un modèle Ollama via le démon LOCAL (`POST /api/pull`, stream).

    `progress` : la mesure de l'installation (`InstallMeter`) — le statut en clair, et la part
    reçue de la couche en cours (`completed`/`total` du flux).
    Retourne {'ok': bool, 'status': str} ou {'ok': False, 'error': str}.

    L'empreinte de chaque couche, c'est le démon qui la vérifie contre le manifeste du registre
    (statut « verifying sha256 digest », une erreur en cas d'écart) : le résultat le dit
    (`verified`) quand le flux l'a annoncé — rien n'est recalculé ici.
    """
    import requests
    from wama.common.utils.ollama_host import ollama_base, ollama_kwargs

    base = ollama_base()

    def pull():
        last = None
        verifying = False
        with requests.post(f"{base}/api/pull", json={"name": name, "stream": True},
                           stream=True, **ollama_kwargs(timeout=timeout)) as r:
            r.raise_for_status()
            for line in r.iter_lines():
                if not line:
                    continue
                try:
                    data = json.loads(line)
                except (ValueError, TypeError):
                    continue
                if data.get('error'):
                    return {'ok': False, 'error': data['error']}
                status = data.get('status')
                verifying = verifying or str(status or '').startswith('verifying')
                # Le flux porte `completed`/`total` par couche : un POURCENTAGE dans le
                # statut (2026-08-18, install asynchrone), et la part reçue à la mesure
                # (2026-11-06) — n'est publié qu'au changement, donc ~100 fois par couche max.
                total, fait = data.get('total'), data.get('completed')
                if status and total and fait is not None:
                    status = f"{status} {int(fait * 100 / total)}%"
                if status and status != last:
                    last = status
                    if progress:
                        if total and fait is not None:
                            progress.received(fait, total)
                        progress.say(status)
        return {'ok': True, 'status': last or 'success',
                **({'verified': {'against': 'published', 'by': 'ollama'}} if verifying else {})}

    try:
        # Une coupure du flux se reprend (`network_retry`) : le démon reprend la couche entamée.
        return retrying(pull, name, progress)
    except Exception as e:
        return {'ok': False, 'error': f"{type(e).__name__}: {e}"}


def delete_ollama_model(name: str, timeout: int = 60) -> dict:
    """
    Désinstalle un modèle Ollama (`DELETE /api/delete`) — libère sa place sur le volume.

    Sert le REMPLACEMENT : quand un candidat succède à un modèle installé, l'espace du nouveau
    n'est disponible qu'après retrait de l'ancien (D: est à 96 %). Ollama ne supprime que les
    blobs devenus orphelins : les couches partagées avec un autre tag restent en place, donc
    l'espace réellement rendu peut être inférieur à la taille annoncée.

    Envoie `model` ET `name` : la clé du corps a changé selon les versions du démon, et accepter
    les deux évite un échec silencieux sur une machine au démon plus ancien.
    """
    import requests
    from wama.common.utils.ollama_host import ollama_base, ollama_kwargs
    try:
        r = requests.delete(f"{ollama_base()}/api/delete",
                            json={"model": name, "name": name},
                            **ollama_kwargs(timeout=timeout))
        if r.status_code in (200, 204):
            return {'ok': True}
        return {'ok': False, 'error': f"HTTP {r.status_code}: {r.text[:200]}"}
    except Exception as e:
        return {'ok': False, 'error': f"{type(e).__name__}: {e}"}


# ModelType (catalogue) → catégorie de dossier (model_locations.model_dir).
# ⚠ COQUILLE corrigée le 2026-09-02 (audit des emplacements, question de Fabien) : cette
# table envoyait `vision` vers `detect/` et `upscaling` vers `enhance/` — deux dossiers qui
# n'existent PAS (`AI-models/models/` a `vision/` et `upscaling/`, comme `model_locations`
# le prescrit depuis la règle « catégorie = valeur ModelType »). Seul `manage.py pull_model`
# sans `--category` y passait ; le chemin de la prospection (`install_from_spec`) portait la
# catégorie du spec et tombait juste. La table est désormais l'IDENTITÉ, et les anciens mots
# `detect`/`enhance` restent tolérés en entrée (`model_locations._CATEGORY_ALIASES`).
_TYPE_CATEGORY = {
    'diffusion': 'diffusion',
    'speech':    'speech',
    'vlm':       'vlm',
    'vision':    'vision',
    'upscaling': 'upscaling',
    'ocr':       'ocr',
    'music':     'music',
    'llm':       'llm',
    'embedding': 'embedding',
    'lipsync':   'lipsync',
    'nlp':       'nlp',
}


#: Message du refus d'un dépôt qui exige un jeton que la personne n'a pas posé (ou dont
#: l'accès n'a pas été accordé à son compte) — il dit où agir, jamais la clé.
GATED_REFUSAL = ("Ce dépôt HuggingFace est soumis à conditions (« gated ») : son téléchargement "
                 "se fait avec VOTRE jeton, et votre compte HuggingFace doit avoir obtenu l'accès "
                 "sur la page du modèle. Posez votre jeton dans « Mes connexions ».")


def _is_access_refusal(exc) -> bool:
    """Refus d'ACCÈS du Hub (dépôt gated, jeton absent ou refusé) — par la classe d'erreur de
    `huggingface_hub` quand elle existe, sinon par le statut HTTP (versions de la lib)."""
    if 'Gated' in type(exc).__name__:
        return True
    status = getattr(getattr(exc, 'response', None), 'status_code', None)
    return status in (401, 403)


def retrying(call, label: str, meter=None):
    """`call()` repris après une panne PASSAGÈRE de la source (`network_retry.with_retries` : deux
    reprises, 10 s puis 30 s, ou l'attente que la source demande ; quatre, comptées en minutes, quand
    elle refuse le débit) — la règle commune, pour CHAQUE
    pilote de la route. La mesure de l'installation dit l'attente : l'utilisateur voit « source
    injoignable — nouvelle tentative 2/3 dans 10 s », pas un voile immobile."""
    from wama.common.utils.network_retry import RATE_LIMIT_WAITS_S, with_retries

    def told(attempt, total, wait, reason):
        if meter is not None:
            meter.say(f"{label} : source injoignable ({reason}) — nouvelle tentative "
                      f"{attempt}/{total} dans {wait:g} s…")
    return with_retries(call, label, on_retry=told, rate_waits=RATE_LIMIT_WAITS_S)


def pull_hf_model(repo_id: str, category: str, family: str | None = None,
                  dry_run: bool = False, allow_patterns=None, meter=None, token=None):
    """
    Télécharge un modèle HuggingFace DANS LE BON DOSSIER (catégorie WAMA) via l'API officielle
    `snapshot_download(cache_dir=…)` — on catégorise par `cache_dir`, SANS muter `HF_HUB_CACHE`
    global (cause de dispersion/doublons quand plusieurs threads le mutent en concurrence).

    `dry_run` : ne télécharge pas, retourne juste le dossier cible (valide la logique de chemin).
    `token` : `accounts.api_keys.download_token` — le jeton de la personne qui lance, `False`
    si elle n'en a pas (jamais celui de l'instance à sa place), `None` sans utilisateur.
    `meter` : la mesure de l'installation (`InstallMeter`) — le dossier `blobs/` du dépôt, où la
    librairie écrit chaque fichier (`.incomplete` pendant son téléchargement), est mesuré.
    Retourne {'ok': bool, 'path'|'target'|'error': …}.

    NB : « téléchargé + catalogué » ≠ « utilisable dans l'app » — l'usage requiert un backend qui
    sache charger ce modèle (problème du chargeur générique, séparé).
    """
    import os
    try:
        from wama.common.utils.model_locations import model_dir
        target = str(model_dir(category, family or repo_id.split('/')[-1]))
    except Exception as e:
        return {'ok': False, 'error': f"résolution dossier: {type(e).__name__}: {e}"}

    if dry_run:
        return {'ok': True, 'target': target, 'dry_run': True}

    os.makedirs(target, exist_ok=True)
    try:
        from huggingface_hub import snapshot_download
        ignore = None if allow_patterns else format_duplicates(repo_id)
        # Le dossier du dépôt dans ce cache : `models--org--nom` (`repo_id.replace('/', '--')`,
        # la convention que relit la découverte, `model_registry._snapshot_to_model`).
        blobs = Path(target) / f"models--{repo_id.replace('/', '--')}" / 'blobs'
        with (meter.measuring(blobs) if meter is not None else nullcontext()):
            # Reprise d'une panne PASSAGÈRE du Hub (`network_retry`, 2026-11-17) : la librairie
            # reprend un `.incomplete` et saute un fichier complet, une tentative ne refait rien.
            path = retrying(lambda: snapshot_download(repo_id=repo_id, cache_dir=target,
                                                      allow_patterns=allow_patterns,
                                                      ignore_patterns=ignore or None, token=token),
                            repo_id, meter)
    except Exception as e:
        if _is_access_refusal(e):
            return {'ok': False, 'error': GATED_REFUSAL, 'reason': 'gated'}
        return {'ok': False, 'error': f"{type(e).__name__}: {e}"}
    # La librairie ne contrôle que la TAILLE de ce qu'elle reçoit : l'empreinte se vérifie ici,
    # contre celle que le Hub publie (cf. `verify_hf_snapshot`).
    checked = verify_hf_snapshot(repo_id, path, token=token)
    if not checked['ok']:
        return {'ok': False, 'error': checked['error'], 'reason': 'fingerprint',
                'target': target, **({'removed': checked['removed']} if checked.get('removed') else {})}
    return {'ok': True, 'path': path, 'target': target, 'verified': checked['verified'],
            **({'ignores': ignore} if ignore else {})}


# ── L'empreinte de ce qu'on installe se vérifie, QUELLE QUE SOIT LA SOURCE (2026-11-05) ─────────
# Demande de Fabien : « uniformité et universalité, du mieux possible quelle que soit la source ».
# Chaque pilote confronte chaque fichier à l'empreinte la plus forte que sa source donne, et le
# résultat le dit (`verified` : `{'against', 'count'}`, gardé au journal des installations) :
#   files, github : l'empreinte ÉPINGLÉE dans la déclaration (`pinned`) — ce qui a été jugé ;
#   hf            : celle que le Hub PUBLIE pour la révision tirée (`published`) — `sha256` d'un
#                   fichier LFS, identifiant git (`blob_id`) des autres ;
#   yolo          : celle que l'API GitHub publie pour l'asset de la version (`digest`) ;
#   ollama        : le démon vérifie lui-même chaque couche contre le manifeste du registre
#                   (« verifying sha256 digest ») et refuse un écart — rien à refaire ici.
# Jusque-là, `huggingface_hub` ne contrôlait que la TAILLE d'un fichier reçu (« Consistency check
# failed: file should be of size… ») et le pilote `yolo` un plancher de 1 Mo.

def verify_hf_snapshot(repo_id: str, snapshot, *, token=None) -> dict:
    """Chaque fichier d'un snapshot du Hub confronté à ce que le Hub PUBLIE pour cette révision :
    sa taille, puis son `sha256` (fichier LFS) ou son identifiant git (les autres).

    Composé de ce qui existe : la lecture des fichiers publiés (`prospector.hub_files`), son
    jumeau LOCAL (`prospector.local_inventory`, un blob compté une fois — LTX : 22 blobs pour 34
    liens) et les empreintes de fichier de la brique commune (`provenance.sha256_of`,
    `provenance.git_blob_sha1`). La révision est le nom du dossier (`snapshots/<commit>`) : celle
    que la librairie a tirée, donc celle dont les empreintes font foi.

    Un fichier qui ne correspond pas est RETIRÉ (le lien et son blob) : c'est le pendant du
    `.part` que `download_asset` efface, et une nouvelle installation ne retire que lui. Des
    empreintes illisibles refusent l'installation — on ne déclare pas vérifié ce qu'on n'a pas
    lu. Rend {'ok': True, 'verified': {'against': 'published', 'count': n}, 'revision'} ou
    {'ok': False, 'error', ['removed']}. Le contrôle fichier par fichier est `published_mismatches`.
    """
    from .prospector import hub_files, local_inventory

    snapshot = Path(snapshot)
    revision = snapshot.name
    if not _HF_COMMIT_RE.match(revision):
        return {'ok': False, 'error': f"{snapshot} n'est pas la révision d'un dépôt du Hub "
                                      "(commit de 40 hex) : empreintes invérifiables"}
    published = hub_files(repo_id, revision=revision, token=token)
    if published is None:
        return {'ok': False, 'error': f"empreintes publiées de {repo_id}@{revision[:8]} "
                                      "illisibles — installation non vérifiée, donc refusée"}
    files = local_inventory(snapshot)
    if not files:
        return {'ok': False, 'error': f"{snapshot} est vide"}
    wrong, unknown = published_mismatches(snapshot, files, published)
    if unknown:
        return {'ok': False, 'error': f"{repo_id}@{revision[:8]} : fichier(s) absent(s) du dépôt "
                                      f"à cette révision — {', '.join(unknown[:3])}"}
    if wrong:
        removed = []
        for path, _ in wrong:
            for target in (Path(os.path.realpath(path)), path):
                if target.is_file() or target.is_symlink():
                    target.unlink()
                    removed.append(str(target))
        return {'ok': False, 'removed': removed,
                'error': f"{repo_id}@{revision[:8]} : empreinte différente de celle que publie le "
                         f"Hub — fichier(s) retiré(s), relancer l'installation. "
                         + '; '.join(reason for _, reason in wrong[:3])}
    return {'ok': True, 'revision': revision,
            'verified': {'against': 'published', 'count': len(files)}}


def published_mismatches(root, files, published) -> tuple:
    """`([(chemin, raison)], [fichiers inconnus])` : chaque fichier reçu `(chemin relatif, taille)`
    sous `root`, confronté à ce que le Hub PUBLIE pour la révision tirée (`prospector.hub_files`) —
    sa taille, puis son `sha256` (fichier LFS) ou son identifiant git (les autres). Le contrôle d'une
    installation (`verify_hf_snapshot`) et celui d'un jeu de données (`datasets.acquire`,
    2026-12-20) : UNE règle d'empreinte, quel que soit ce qu'on tire du Hub."""
    from wama.common.utils.provenance import git_blob_sha1, sha256_of

    by_name = {s.rfilename: s for s in published}
    wrong, unknown = [], []
    for rel, size in files:
        sibling = by_name.get(rel)
        if sibling is None:
            unknown.append(rel)
            continue
        path = Path(root) / rel
        lfs = getattr(sibling, 'lfs', None)
        published_size = lfs['size'] if lfs else sibling.size
        if published_size is not None and size != published_size:
            wrong.append((path, f"{rel} : {size} o reçus, {published_size} publiés"))
            continue
        expected = str(lfs['sha256'] if lfs else (sibling.blob_id or '')).lower()
        measured = sha256_of(path, limite=_NO_SIZE_CAP) if lfs else git_blob_sha1(path)
        if not expected or measured != expected:
            wrong.append((path, f"{rel} : empreinte {measured[:12]}…, "
                                f"{expected[:12] or '(aucune)'}… publiée"))
    return wrong, unknown


def duplicate_weight_files(files) -> list:
    """
    Fichiers de poids à NE PAS tirer parce que leur jumeau `.safetensors` existe — même
    tenseurs, second format (mesuré le 02/09 : table-transformer et Qwen3-TTS tirés en double,
    `pytorch_model.bin` + `model.safetensors`, 115 Mo ×2 puis 4,2 Go ×2).

    **Dérivation PURE, aucun réseau** (séparée de son appel HTTP le 2026-09-19) : `files`
    accepte les deux formes d'inventaire qui circulent — les chemins nus de
    `HfApi().list_repo_files`, ou les couples `(chemin, taille)` que rend
    `prospector._siblings`. Motif de la séparation : la RÈGLE des jumeaux ne sert pas qu'à
    éviter un double téléchargement, elle sert aussi à **ne pas compter deux fois** un poids ;
    tant qu'elle était soudée à sa requête, tout second lecteur payait un aller-retour HTTP de
    plus sur un dépôt déjà inventorié. Même partage que `_poids_total_gb` / `_repo_weight_gb`.

    Volontairement ÉTROIT : seul un `.bin` / `.pt` / `.pth` / `.ckpt` dont le NOM DE BASE a un
    jumeau `.safetensors` dans le même dossier est écarté. Un `.pt` sans jumeau (les voix de
    Kokoro, un checkpoint YOLO) est GARDÉ — exclure `*.pt` en bloc casserait ces dépôts.
    Retourne des motifs `ignore_patterns` exacts (chemins dans le dépôt).
    """
    names = [f[0] if isinstance(f, (tuple, list)) else f for f in (files or [])]
    present = set(names)
    stem = lambda p: p.rsplit('.', 1)[0]
    safes = {stem(f) for f in names if f.endswith('.safetensors')}
    # Les shards diffusers/transformers : `model-00001-of-00003.safetensors` ↔ `pytorch_model-00001-of-00003.bin`
    safes |= {stem(f).replace('model-', 'pytorch_model-', 1) for f in names
              if f.endswith('.safetensors') and '/model-' in '/' + f}
    duplicates = []
    for f in names:
        if not f.endswith(('.bin', '.pt', '.pth', '.ckpt')):
            continue
        base = stem(f)
        twin = base in safes or base.replace('pytorch_model', 'model', 1) in safes
        if twin and f in present:
            duplicates.append(f)
    return sorted(duplicates)


def format_duplicates(repo_id: str) -> list:
    """Les jumeaux de format d'un dépôt HF — un appel HTTP, la règle vient de
    `duplicate_weight_files`. S'appelait `doublons_de_format` jusqu'au 2026-09-19 (bascule de
    la langue du code). Best-effort : si le listing échoue, on ne filtre rien (le doublon
    coûte du disque, pas l'installation)."""
    try:
        from huggingface_hub import HfApi
        return duplicate_weight_files(HfApi().list_repo_files(repo_id))
    except Exception:
        return []


# Suffixe de nom de poids → sous-dossier de tâche YOLO (AI-models/models/vision/yolo/<task>/).
# ⚠ Ces valeurs SONT le vocabulaire `ModelTask` (segment/obb/pose/classify/detect) : le
# sous-dossier et la tâche déclarée d'un YOLO sont un seul fait, pas deux conventions qui se
# ressemblent — c'est ce qui permet de proposer un candidat YOLO avec sa tâche sans la redeviner.
_YOLO_TASK_DIRS = {'-seg': 'segment', '-obb': 'obb', '-pose': 'pose', '-cls': 'classify'}


#: Chemin STABLE des poids YOLO officiels (assets GitHub Ultralytics) sur la source déclarée
#: `github` — un seul domicile : le téléchargement et le relevé de taille le lisent ici.
#: (2026-10-10 : l'adresse était écrite en dur, `https://github.com/…`, à côté du pilote `github`
#: qui dérive la sienne de la source — deux pilotes, deux règles d'adressage et de proxy.)
_YOLO_ASSET_PATH = "ultralytics/assets/releases/latest/download/{}.pt"
#: La même version, lue à l'API pour son empreinte et son tag réel (`pull_yolo_weights`) ; le
#: chemin ci-dessus ne sert plus qu'à PESER un asset (`_yolo_asset_gb`, un HEAD).
_YOLO_RELEASE = 'ultralytics/assets:latest'


def _yolo_asset_url(base: str) -> str:
    from wama.common.external_sources import base_url
    return f"{base_url('github')}/{_YOLO_ASSET_PATH.format(base)}"


def _yolo_asset_gb(name: str):
    """Poids d'un asset YOLO officiel, par un HEAD sur son URL de release (None si injoignable).
    Branche YOLO de `weight_for_spec` — pas un point d'entrée."""
    from wama.common.external_sources import proxies_for
    base = (name or '')[:-3] if (name or '').endswith('.pt') else (name or '')
    return _asset_gb(_yolo_asset_url(base), proxies=proxies_for('github'))


def _asset_gb(url: str, proxies=None):
    """Poids en Go d'un fichier publié, par un HEAD sur son URL (None si injoignable ou sans
    taille). Corps commun des pilotes à asset (`yolo`, `github`) — extrait de `_yolo_asset_gb`."""
    import requests

    try:
        rep = requests.head(url, timeout=15, allow_redirects=True, proxies=proxies)
        size = int(rep.headers.get('Content-Length') or 0)
    except Exception:
        return None
    return round(size / 1024 ** 3, 3) if size else None


def weight_for_spec(spec: dict):
    """
    Poids en Go de ce qu'un descripteur d'installation va TIRER, ou None si indéterminable.

    JUMEAU de `provenance.identity_for_spec` — même descripteur, même dispatch par `kind`, et
    c'est le motif de la maison (`install_from_spec` dispatche les drivers de la même façon).
    ⚠ Écrit le 2026-09-19 sur une remarque de Fabien (« pourquoi une fonction spécifique à
    YOLO ? ») : la réponse à « combien pèse ce que je vais tirer ? » existait en TROIS exemplaires
    dispersés, chacun appelé à la main par un appelant différent — `_repo_weight_gb` (HF),
    `ollama_registry.size_gb` (Ollama), et un relevé YOLO que je venais d'ajouter en quatrième.
    *Trois réponses à une même question ne divergent pas bruyamment : elles se répartissent entre
    des appelants qui n'en connaissent chacun qu'une.* Ici on ne réécrit RIEN : chaque branche
    appelle la brique existante de sa source.

    None = indéterminable, et l'appelant doit alors REFUSER d'installer plutôt que de supposer
    (sur un volume à 96 %, une supposition optimiste remplit le disque).
    """
    spec = spec or {}
    kind, ref = spec.get('kind'), (spec.get('ref') or '').strip()
    if not ref:
        return None
    if kind == 'hf':
        from .prospector import _repo_weight_gb
        return _repo_weight_gb(ref)
    if kind == 'ollama':
        from .ollama_registry import size_gb
        name, _, tag = ref.partition(':')
        return size_gb(name, tag or 'latest')
    if kind == 'yolo':
        return _yolo_asset_gb(ref)
    if kind == 'github':
        if github_spec_error(spec):
            return None
        from wama.common.external_sources import proxies_for
        return _asset_gb(github_asset_url(spec), proxies=proxies_for('github'))
    if kind == 'files':
        # Fichiers déclarés : leur taille l'est aussi (mesurée, exigée par le verrou).
        if declared_files_error(spec):
            return None
        return round(sum(f['size'] for f in spec['files']) / 1024 ** 3, 3)
    return None


#: Rôle porté par un poids à la RACINE d'un dépôt (modèle monobloc, sans `model_index.json`) :
#: un seul composant, donc somme et plus gros composant se confondent.
_SINGLE_ROLE = 'model'

#: Marqueurs de PRÉCISION dans un nom de fichier de poids. Distincts des `_QUANT_MARKERS` de
#: `prospector` (qui qualifient un DÉPÔT dérivé, pas un fichier) : `bf16`/`fp16` ne sont pas des
#: quantisations, ce sont les précisions natives — un dépôt entier en bf16 est la NORME, un
#: fichier bf16 à côté d'un autre dans le même dossier est une VARIANTE.
_DTYPE_MARKERS = ('bf16', 'fp16', 'fp32', 'f16', 'f32', 'float16', 'float32', 'half')

#: Marqueurs des poids d'un AUTRE moteur — la même chose, réécrite pour un autre runtime.
#: ⚠ On ne les écarte que si un jeu PyTorch existe dans le même rôle : WAMA catalogue de vrais
#: modèles ONNX (`onnx-community/Kokoro-82M-v1.0-ONNX`), pour qui l'ONNX EST le modèle.
_FOREIGN_ENGINE_MARKERS = ('flax', 'openvino', 'onnx', 'tf_model', 'rust_model', 'msgpack',
                           'coreml', 'mlx')

#: `nom-00002-of-00005.safetensors` → base `nom`, découpage `5`. Deux jeux de shards concurrents
#: dans un même dossier ne se distinguent QUE par ce découpage (cas mochi `text_encoder`).
_SHARD_RE = re.compile(r'^(?P<base>.+?)-\d{4,6}-of-(?P<total>\d{4,6})$')


@functools.lru_cache(maxsize=1)
def _quant_marker_re():
    """Marqueur de QUANTISATION d'un nom de fichier, en MOT (borné par `.`, `-`, `_`) : les
    marqueurs des dépôts (`prospector._QUANT_MARKERS`, la même famille, une seule liste) plus les
    deux schémas qui ne s'écrivent que dans un NOM DE FICHIER — GGUF (`q8_0`, `q4_k_m`, `iq4_xs`,
    `q4k`) et les exports ONNX d'Optimum / transformers.js (`q4`, `q4f16`, `uint8`, `int8`,
    `bnb4`, `quantized`). Mesuré le 2026-11-06 : sans eux, une seule des sept variantes du Kokoro
    ONNX était reconnue, et `language_model_q4_k.gguf` ne se lisait pas comme une variante de
    `language_model_q8_0.gguf` (MiniMax-Music3)."""
    from .prospector import _QUANT_MARKERS
    schemes = (r'i?q\d(?:_?[a-z0-9]{1,2}){0,2}', r'u?int\d(?:f\d\d)?', r'bnb\d', r'quantized')
    words = '|'.join((*schemes, *map(re.escape, _QUANT_MARKERS)))
    return re.compile(rf'[._-](?:{words})(?=$|[._-])', re.I)


def _weight_set_key(filename: str) -> tuple:
    """Identifie le JEU de poids auquel un fichier appartient, dans son rôle.

    Deux fichiers du même jeu s'ADDITIONNENT (des shards d'un même tenseur) ; deux jeux
    différents sont des ALTERNATIVES, dont une seule sera chargée. La clé porte donc : le nom
    de base (shard, précision et quantisation retirés), le nombre de shards annoncé, la précision
    marquée, le moteur étranger éventuel et la quantisation marquée.
    """
    stem = filename.rsplit('.', 1)[0]
    low = filename.lower()
    m = _SHARD_RE.match(stem)
    base, total = (m.group('base'), m.group('total')) if m else (stem, '')
    dtype = next((d for d in _DTYPE_MARKERS if d in low), '')
    foreign = next((f for f in _FOREIGN_ENGINE_MARKERS if f in low), '')
    # Les marqueurs de précision et de quantisation font partie du nom de base : on les retire
    # pour que `x.bf16-00001-of-00003` et `x-00001-of-00005`, `model_q4.onnx` et `model.onnx`
    # portent le même base et se comparent.
    for d in _DTYPE_MARKERS:
        base = base.replace('.' + d, '').replace('-' + d, '').replace('_' + d, '')
    quant_re = _quant_marker_re()
    quant = ''.join(q.lower() for q in quant_re.findall(base))
    base = quant_re.sub('', base)
    return (base, total, dtype, foreign, quant)


#: Les INDEX d'un pipeline `diffusers`, ceux que la librairie publie : `DiffusionPipeline.config_name`
#: (`pipeline_utils.py:202` en 0.37) et `ModularPipeline.config_name` (`modular_pipeline.py:1586`).
#: Le second manquait jusqu'au 2026-11-11 : `black-forest-labs/flux-3-image-klein` ne porte que lui,
#: et sa copie monofichier de tête (`model.safetensors`, 11,1 Go, son transformeur) était pesée en
#: composant de plus.
DIFFUSERS_PIPELINE_INDEXES = ('model_index.json', 'modular_model_index.json')


def _split_pipeline(names, roles) -> bool:
    """Un pipeline `diffusers` rangé PAR COMPOSANT — un index de pipeline (`DIFFUSERS_PIPELINE_INDEXES`)
    et au moins deux rôles en sous-dossiers : un poids à sa racine y est la copie MONOFICHIER du
    tout, pour les chargeurs qui ne lisent pas l'arborescence (`dit.safetensors` de mochi,
    `flux1-dev.safetensors`), et un poids plus profond que `<rôle>/<fichier>` n'est chargé par
    aucun composant (diffusers lit le dossier du composant, un seul niveau).
    Une règle, deux lecteurs : la pesée (`components_of_files`) et l'anatomie (`anatomy_gaps`)."""
    return (any(index in names for index in DIFFUSERS_PIPELINE_INDEXES)
            and len(set(roles) - {_SINGLE_ROLE}) >= 2)


def components_of_files(files, *, composition=None, allow_patterns=None) -> dict:
    """Poids PAR COMPOSANT d'un inventaire de fichiers — dérivation PURE, aucun réseau.

    🔴 **UN DÉPÔT N'EST PAS UN MODÈLE : c'est un CATALOGUE de fichiers.** Mesuré le 2026-09-19
    sur les cartes HF des modèles RÉELLEMENT catalogués : `genmo/mochi-1-preview` totalise
    **124,3 Go** de poids, `Lightricks/LTX-Video-0.9.8-13B-distilled` 86,4 Go,
    `stabilityai/stable-diffusion-xl-base-1.0` 45,7 Go — aucun n'est l'empreinte de son modèle.
    *La question n'est donc jamais « que contient le dépôt » mais « que va CHARGER le
    chargeur ».* D'où la restriction ci-dessous, qui n'est pas un filtre de confort : sans elle,
    les deux chiffres feraient écarter du tirage la moitié du parc.

    ⚠ Et les cinq causes du gonflement sont NOMMÉES, chacune par un cas mesuré — c'est ce
    que traitent `_WEIGHT_SET_KEY` et les règles plus bas :
    1. **une copie MONOFICHIER du pipeline entier à la racine**, pour les chargeurs qui ne
       lisent pas l'arborescence diffusers — `genmo/mochi-1-preview:dit.safetensors` 37,4 Go
       en plus de `transformer/` ; `FLUX.2-klein-4B:flux-2-klein-4b.safetensors` 7,2 Go, soit
       EXACTEMENT son `transformer/diffusion_pytorch_model.safetensors` ;
    2. **des variantes de PRÉCISION dans le même dossier** — `transformer/…bf16-00001-of-00003`
       à côté du jeu pleine précision (mochi), `unet/…fp16.safetensors` (SDXL) ;
    3. **les copies d'AUTRES MOTEURS** — `unet/diffusion_flax_model.msgpack`,
       `unet/openvino_model.bin`, `unet/model.onnx_data`, tous trois de 9,56 Go comme le
       `.safetensors` qu'ils recopient (SDXL) ;
    4. **deux jeux de SHARDS concurrents sous le même nom de base** —
       `text_encoder/model-00001-of-00002` (8,9 Go) ET `…-00001-of-00004` (17,8 Go) dans le
       même mochi : rien dans le NOM ne les distingue, seul leur découpage le fait.
    5. **des poids PLUS PROFONDS qu'un composant** dans un pipeline — un pipeline imbriqué sous
       un rôle (`Lightricks/…:vae/transformer/…`, d'où un « vae » de 44 Go) ou des précisions
       publiées dans un dossier à part (`flux-3-image-klein:variants/fp8r/model.safetensors`,
       2026-11-11) : diffusers ne lit que `<rôle>/<fichier>`, la règle que l'anatomie appliquait
       déjà (`_set_aside_reason`). Ce que le dossier IMBRIQUÉ contient d'autre reste un cas que
       seule la composition DÉCLARÉE tranche.

    `composition` : l'anatomie DÉCLARÉE du modèle (`AIModel.composition`, schéma validé par
    `manifests.builtin.model._validate_composition`) — `{'components': [{'role', 'pattern'}]}`.
    Quand elle est là, les rôles et la sélection viennent d'ELLE, pas d'une heuristique : c'est
    la même déclaration que `patterns_from_composition` transforme en `allow_patterns` pour
    l'installation. Une anatomie déclarée UNE fois, deux lectures — ce qu'on tire et ce qu'on
    pèse ne peuvent plus diverger.
    `allow_patterns` : la restriction du descripteur d'installation, quand elle est explicite
    (une variante choisie). Même sémantique `fnmatch` que `snapshot_download`.

    Sans l'une ni l'autre, on retombe sur la convention de fait des pipelines composés : le
    composant est le PREMIER SEGMENT du chemin (`transformer/…`, `text_encoder/…`, `vae/…`),
    un poids à la racine appartenant au modèle monobloc (`_SINGLE_ROLE`). C'est la convention
    de `model_index.json` sans avoir à le lire — mais le résultat est alors marqué
    `source='repo'` : une borne supérieure, pas une empreinte.

    POURQUOI ce chiffre-là (décision A de Fabien, `PROJECT_STATUS §④A` du 16/09) : un modèle
    composé a **deux** empreintes et non une — la SOMME de ses composants (plein GPU) et son
    PLUS GROS composant (déchargement séquentiel, où un composant descend quand le suivant
    monte). Les tenir pour un seul nombre, c'est ce qui a fait écarter du tirage un modèle de
    21 Go qui tourne très bien sur 24 Go en déchargement, et tenter un plein GPU sur 38 Go.
    Ici on ne rend que les FAITS (les Go par rôle) : la marge d'activations et le choix de
    stratégie restent à `memory_manager`, seul endroit qui connaît la carte.

    `files` : `[(chemin, taille)]` ou `[chemin]` — les deux inventaires qui circulent
    (`prospector._siblings` à distance, un parcours de snapshot en local). Sans taille, on ne
    peut rien peser : les entrées sans taille sont IGNORÉES, et un inventaire entièrement sans
    taille rend `{}` plutôt que des zéros (`0.0` se lirait « ça ne pèse rien »).

    Ce que la dérivation ÉCARTE, chacun par une brique existante ou une règle mesurée :
    - les **jumeaux de format** (`.bin` doublant un `.safetensors`) → `duplicate_weight_files` ;
    - dans un rôle, **tous les JEUX de poids sauf un** (`_weight_set_key`) : quantisation
      (`_QUANT_MARKERS`), précision (`_DTYPE_MARKERS`), moteur étranger
      (`_FOREIGN_ENGINE_MARKERS`), découpage de shards concurrent. On garde le jeu **le plus
      LOURD parmi les non marqués** — arbitrage déjà écrit dans `MODEL_SIZE_PRESETS`
      (`memory_manager.py:87-91`) : *sur-estimer coûte de l'offload, sous-estimer fait tenter
      un plein GPU et déborde en RAM hôte*, ce qui a produit les kernel panics du 29/07 ;
    - la **copie monofichier à la racine** quand le dépôt est un pipeline (un index de pipeline,
      `DIFFUSERS_PIPELINE_INDEXES`, ET des rôles en sous-dossiers), et dans ce même pipeline les
      poids **plus profonds que `<rôle>/<fichier>`** (cause 5).
    Rien n'est jeté : tout ce qui est écarté se retrouve dans `variants`, pour qu'un choix reste
    possible en amont et qu'on voie ce que la règle a fait.

    ⚠ Ce qu'elle NE fait PAS : lire les dtypes RÉELS (un nom de fichier n'est pas une preuve de
    précision — l'en-tête safetensors le dirait, aucune brique ne le lit aujourd'hui), deviner
    les activations, ni distinguer deux composants qui se partagent des poids. Elle pèse des
    FICHIERS. Les shards d'un même jeu s'additionnent : ce sont des morceaux d'un tenseur.
    """
    import fnmatch

    sized = [(f[0], f[1]) for f in (files or [])
             if isinstance(f, (tuple, list)) and len(f) > 1 and (f[1] or 0) > 0]
    if not sized:
        return {}
    from .prospector import _QUANT_MARKERS, _WEIGHT_EXTS
    twins = set(duplicate_weight_files(sized))
    names = {p for p, _ in sized}

    declared = [(c.get('role') or _SINGLE_ROLE, c['pattern'])
                for c in ((composition or {}).get('components') or [])
                if isinstance(c, dict) and c.get('pattern')]
    source = 'declared' if declared else ('allow_patterns' if allow_patterns else 'repo')

    def role_of(path):
        """Rôle du fichier, ou None s'il ne fait pas partie de ce qu'on pèse."""
        if declared:
            # La déclaration tranche : un fichier qu'aucun composant ne réclame n'est pas
            # un poids du modèle (fichier de bord, variante non retenue, version voisine).
            return next((r for r, pat in declared if fnmatch.fnmatch(path, pat)), None)
        if allow_patterns and not any(fnmatch.fnmatch(path, p) for p in allow_patterns):
            return None
        return path.split('/')[0] if '/' in path else _SINGLE_ROLE

    # ── 1. Peser chaque JEU de poids, par rôle ───────────────────────────────────────────
    # Un pipeline diffusers ne charge que `<rôle>/<fichier>` (`_split_pipeline` ; la même règle
    # écarte de l'anatomie le « pipeline imbriqué sous un composant », `_set_aside_reason`) : un
    # poids plus profond est une variante, pas un composant. Mesuré le 2026-11-11 :
    # `flux-3-image-klein` range ses précisions publiées sous `variants/fp8r/` et `variants/nvfp4/`,
    # pesées 10,8 Go d'un composant « variants ». Une composition DÉCLARÉE a déjà tranché.
    weight_paths = [p for p, _ in sized if p not in twins and p.lower().endswith(_WEIGHT_EXTS)]
    nested_aside = not declared and _split_pipeline(
        names, {p.split('/')[0] for p in weight_paths if p.count('/') == 1})
    sets = {}                      # (rôle, clé de jeu) → Go
    members = {}                   # (rôle, clé de jeu) → [(chemin, octets)]
    nested = {}                    # premier dossier → Go écartés (plus profonds qu'un composant)
    for path, size in sized:
        if path in twins or not path.lower().endswith(_WEIGHT_EXTS):
            continue
        role = role_of(path)
        if role is None:
            continue
        if nested_aside and path.count('/') >= 2:
            nested[role] = nested.get(role, 0.0) + size / 1024 ** 3
            continue
        key = _weight_set_key(path.rsplit('/', 1)[-1])
        sets[(role, key)] = sets.get((role, key), 0.0) + size / 1024 ** 3
        members.setdefault((role, key), []).append((path, size))

    # ── 2. Un seul jeu par rôle ; les autres sont des alternatives ───────────────────────
    # Une composition DÉCLARÉE a déjà tranché : ses patterns disent ce qui est chargé, on ne
    # « corrige » pas son choix. La sélection d'un jeu ne vaut que pour l'heuristique.
    full, variants, kept = {}, {}, {}
    roles = {r for r, _ in sets}
    for role in roles:
        groups = {k: gb for (r, k), gb in sets.items() if r == role}
        if declared:
            full[role] = sum(groups.values())
            kept[role] = [f for k in groups for f in members[(role, k)]]
            continue
        # « Marqué » garde son critère d'avant la quantisation en MOT (2026-11-06) : les marqueurs
        # des dépôts cherchés dans le nom ENTIER (base + quantisation retirée). Compter `q8_0` comme
        # une marque ici ferait gagner un petit fichier non marqué (le vocodeur de MiniMax-Music3,
        # 0,2 Go au lieu de 9,2) : une SOUS-estimation, le sens qui déborde la carte.
        marked = {k: gb for k, gb in groups.items()
                  if k[2] or k[3] or any(m in (k[0] + k[4]).lower() for m in _QUANT_MARKERS)}
        plain = {k: gb for k, gb in groups.items() if k not in marked}
        # Un rôle qui n'existe QUE marqué (dépôt fp8 entier, vrai modèle ONNX) pèse ce qu'il
        # pèse : le ranger dans `variants` le ferait disparaître du total.
        candidates = plain or marked
        winner = max(candidates, key=lambda k: candidates[k])
        full[role] = candidates[winner]
        kept[role] = list(members[(role, winner)])
        alt = sum(gb for k, gb in groups.items() if k != winner)
        if alt:
            variants[role] = alt

    # ── 3. La copie MONOFICHIER d'un pipeline n'est pas un composant de plus ─────────────
    if not declared and _split_pipeline(names, roles) and _SINGLE_ROLE in full:
        variants[_SINGLE_ROLE] = variants.get(_SINGLE_ROLE, 0.0) + full.pop(_SINGLE_ROLE)
        kept.pop(_SINGLE_ROLE, None)
    for role, gb in nested.items():
        variants[role] = variants.get(role, 0.0) + gb

    if not full:
        return {}
    out = {'components': {r: round(gb, 3) for r, gb in sorted(full.items())},
           'total_gb': round(sum(full.values()), 3),
           'largest_gb': round(max(full.values()), 3),
           'source': source,
           # Les FICHIERS retenus par rôle — demande de l'instance qui lit les en-têtes
           # safetensors (2026-09-20) : le poids d'un fichier ne dit pas sa PRÉCISION, et le pic
           # réel d'un composant dépend du dtype auquel il sera chargé. Rendre les chemins évite
           # qu'un second lecteur refasse le tri des jeux, des jumeaux et des variantes pour
           # retrouver QUELS fichiers composent le chiffre. C'est le même relevé, à deux grains.
           'files': {r: sorted(kept.get(r) or []) for r in sorted(full)}}
    if variants:
        out['variants'] = {r: round(gb, 3) for r, gb in sorted(variants.items())}
    return out


#: Noms de point de contrôle FIXÉS PAR UNE LIBRAIRIE de chargement — les constantes de
#: `transformers` (`SAFE_WEIGHTS_NAME`, `WEIGHTS_NAME`, et leurs shards) et de `diffusers`, celles
#: que `duplicate_weight_files` apparie déjà. Un tel fichier est le modèle tel que CETTE librairie
#: le lit ; la clé est le nom du moteur qui le lit lui-même.
_LIBRARY_CHECKPOINTS = {'transformers': ('model', 'pytorch_model'),
                        'diffusers': ('diffusion_pytorch_model',)}


def _set_aside_reason(path, claimed, names, proven_format, engine) -> str:
    """Pourquoi un poids qu'aucun composant ne réclame n'est PAS un oubli — '' sans règle.

    Chaque raison est une règle DÉJÀ écrite pour peser ou tirer un dépôt, ou une convention
    publiée par une librairie ; aucune ne lit un nom de modèle :
      * même nom qu'un poids réclamé du même dossier, autre format → jumeau de format ;
      * même JEU qu'un poids réclamé du même dossier (`_weight_set_key` : précision,
        quantisation, découpage de shards, moteur étranger) → variante ;
      * pipeline `diffusers` (`DIFFUSERS_PIPELINE_INDEXES`) : un poids à la racine quand les composants sont
        en sous-dossiers (la copie monofichier, règle 3 de `components_of_files`), ou plus profond
        que `<rôle>/<fichier>` (diffusers ne lit qu'un niveau : le pipeline imbriqué de LTX) ;
      * marqué d'un AUTRE moteur (`_FOREIGN_ENGINE_MARKERS`) quand aucun poids réclamé ne l'est ;
      * point de contrôle d'une librairie (`_LIBRARY_CHECKPOINTS`) que le moteur déclaré n'est pas,
        à côté d'un poids réclamé d'un autre format, ou quand le format des poids réclamés prouve
        le moteur (`prospector.WEIGHT_FORMAT_ENGINES`, qui ne lit que lui) — la conversion
        `transformers` d'un `.nemo` (LinTO), d'un `.pt` (SAM 3, Bark) ou d'un export ONNX.
    """
    folder, _, name = path.rpartition('/')
    key = _weight_set_key(name)
    beside = [c.rpartition('/')[2] for c in claimed if c.rpartition('/')[0] == folder]
    if any(c.rsplit('.', 1)[0] == name.rsplit('.', 1)[0] for c in beside):
        return 'jumeau de format'
    beside_bases = [_weight_set_key(c)[0] for c in beside]
    if key[0] in beside_bases:
        return 'variante'
    claimed_roles = {c.split('/')[0] if '/' in c else _SINGLE_ROLE for c in claimed}
    if _split_pipeline(names, claimed_roles):
        if '/' not in path and _SINGLE_ROLE not in claimed_roles:
            return 'copie monofichier du pipeline'
        if path.count('/') >= 2:
            # La règle dite plus haut, sans condition de dossier (2026-11-11) : les précisions que
            # `flux-3-image-klein` range sous `variants/<précision>/` ne sont sous aucun composant.
            return ('pipeline imbriqué sous un composant' if path.split('/')[0] in claimed_roles
                    else 'plus profond qu\'un composant')
    if key[3] and not any(_weight_set_key(c.rpartition('/')[2])[3] for c in claimed):
        return 'poids d\'un autre moteur'
    library = next((lib for lib, bases in _LIBRARY_CHECKPOINTS.items() if key[0] in bases), None)
    if library and not (engine or '').startswith(library) \
            and name.endswith(('.safetensors', '.bin')) \
            and (proven_format or any(b not in _LIBRARY_CHECKPOINTS[library] for b in beside_bases)):
        return f'conversion pour {library}'
    return ''


def anatomy_gaps(files, composition) -> dict:
    """Ce que l'anatomie DÉCLARÉE laisse de côté d'un inventaire — dérivation PURE, aucun réseau.

    🔴 POURQUOI (2026-11-06, demande de Fabien : « on ne laisse pas de trou ou de piège »). Les
    composants d'une ligne DEVIENNENT ce qu'on télécharge (`patterns_from_composition`), et la
    pesée tient pour « pas un poids du modèle » tout fichier qu'aucun composant ne réclame
    (`components_of_files`). Une anatomie qui OUBLIE un morceau donne donc une installation
    PARTIELLE, que rien ne signalait. Vécu : la proposition d'anatomie d'ACE-Step 1.5 omettait
    l'encodeur de texte (`Qwen3-Embedding-0.6B/`) et `silence_latent.pt` ; le moteur les aurait
    tirés lui-même au premier usage, hors de la route.

    Mesuré sur les 43 anatomies du catalogue le même jour : un poids non réclamé est le plus souvent
    une VARIANTE que des règles existantes reconnaissent (`_set_aside_reason`) — mais pas toujours.
    Un dépôt peut ranger d'AUTRES modèles (les YOLO de l'anonymizer), un composant facultatif (le
    `safety_checker` de SD 1.5) ou des fichiers d'entraînement (le `dvae.pth` de XTTS) : aucun nom
    ne les distingue d'un oubli. Ceux-là se DÉCLARENT, avec leur raison (`composition.excluded`).

    `files` : `[(chemin, taille)]` ou `[chemin]` — ce que l'installation APPORTE (le dépôt du Hub,
    ou les fichiers déclarés du pilote `files` : `anatomy_inventory`). Rend `{}` si l'anatomie est
    complète (ou ne déclare aucun motif : le dépôt entier est alors tiré), sinon :
      * `unclaimed` — poids qu'aucun composant ne réclame, qu'aucune règle n'écarte, qu'aucune
        exclusion déclarée ne couvre : l'anatomie est INCOMPLÈTE ;
      * `claims_nothing` — rôles dont le motif ne désigne aucun fichier ; `excludes_nothing` —
        exclusions déclarées qui ne désignent aucun POIDS (une déclaration morte se dit, comme un
        tag Ollama mort) ;
      * `excluded_but_read` — `{poids: 'fichier:ligne'}` écartés alors que le code VENDORISÉ du
        moteur les nomme (`_named_by_engine` — lu sur le disque, jamais exécuté) ;
      * `set_aside` — `{chemin: raison}` de ce que les règles ont écarté, pour qu'on VOIE leur
        travail (le plan de validation l'affiche).
    """
    import fnmatch

    from .prospector import _WEIGHT_EXTS, WEIGHT_FORMAT_ENGINES
    compo = composition or {}
    declared = [(c.get('role') or _SINGLE_ROLE, c['pattern'])
                for c in (compo.get('components') or [])
                if isinstance(c, dict) and c.get('pattern')]
    names = [f[0] if isinstance(f, (tuple, list)) else f for f in (files or [])]
    if not declared or not names:
        return {}
    excluded = [e['pattern'] for e in (compo.get('excluded') or [])
                if isinstance(e, dict) and e.get('pattern')]
    weights = [p for p in names if p.lower().endswith(_WEIGHT_EXTS)]
    claimed = [p for p in weights if any(fnmatch.fnmatch(p, pat) for _, pat in declared)]
    twins = set(duplicate_weight_files(names))
    engine = (compo.get('runtime') or {}).get('engine') or ''
    proven = bool(claimed) and all(c.lower().endswith(tuple(WEIGHT_FORMAT_ENGINES)) for c in claimed)
    unclaimed, set_aside = [], {}
    for path in weights:
        if path in claimed:
            continue
        if any(fnmatch.fnmatch(path, pat) for pat in excluded):
            set_aside[path] = _DECLARED_ASIDE
            continue
        reason = 'jumeau de format' if path in twins else \
            _set_aside_reason(path, claimed, names, proven, engine)
        if reason:
            set_aside[path] = reason
        else:
            unclaimed.append(path)
    out = {}
    if unclaimed:
        out['unclaimed'] = sorted(unclaimed)
    nothing = [role for role, pat in declared if not any(fnmatch.fnmatch(p, pat) for p in names)]
    if nothing:
        out['claims_nothing'] = nothing
    # Une exclusion écarte un POIDS (`WAMA_MANIFEST_SPEC §7`) : celle qui n'en désigne aucun est
    # morte (2026-11-07 — la proposition d'ACE-Step en « écartait » vingt : configurations,
    # tokenizers, README, que l'installation tire de toute façon avec les fichiers de bord).
    dead = [pat for pat in excluded if not any(fnmatch.fnmatch(p, pat) for p in weights)]
    if dead:
        out['excludes_nothing'] = dead
    read = _named_by_engine([p for p, why in set_aside.items() if why == _DECLARED_ASIDE], engine)
    if read:
        out['excluded_but_read'] = {path: where for path, (_, where) in read.items()}
    if out and set_aside:
        out['set_aside'] = dict(sorted(set_aside.items()))
    return out


#: Raison d'un poids que la déclaration écarte (`composition.excluded`).
_DECLARED_ASIDE = 'écarté par la déclaration'


def engine_read_weights(files, composition) -> dict:
    """`{poids: (nom lu, 'fichier:ligne')}` — les poids de l'inventaire qu'aucun composant ne
    réclame et que le code VENDORISÉ du moteur nomme (`_named_by_engine`), écartés ou non. Le
    FAIT que le rôle `model` pose en composants (`role_utils.enforce_engine_read_anatomy`) avant
    que « Valider » ne le confronte : la même lecture, des deux côtés. ⚠ Un code qui nomme
    plusieurs tailles d'un sous-modèle les fait toutes réclamer si le dépôt les porte : un excès
    (une installation plus lourde, revue au plan), jamais un trou."""
    import fnmatch

    from .prospector import _WEIGHT_EXTS
    compo = composition or {}
    patterns = [c['pattern'] for c in (compo.get('components') or [])
                if isinstance(c, dict) and c.get('pattern')]
    names = [f[0] if isinstance(f, (tuple, list)) else f for f in (files or [])]
    loose = [p for p in names if p.lower().endswith(_WEIGHT_EXTS)
             and not any(fnmatch.fnmatch(p, pat) for pat in patterns)]
    return _named_by_engine(loose, (compo.get('runtime') or {}).get('engine') or '')


def _named_by_engine(paths, engine) -> dict:
    """`{poids: (nom lu, 'fichier:ligne')}` — les poids dont le code VENDORISÉ du moteur nomme le
    fichier ou un dossier (`vendor_installer.vendored_code_names`) : le moteur les lit, ce sont
    des composants. Vécu le 2026-11-07 : la proposition d'anatomie d'ACE-Step écartait son encodeur
    de texte (« not used ») et `silence_latent.pt`, que son chargeur ouvre et dont l'absence le
    fait lever. Un nom de point de contrôle de LIBRAIRIE (`model.safetensors`…) ne prouve rien seul
    — tout chargeur le lit. Un moteur qui n'est pas vendorisé ne réfute rien : son code n'est pas
    à nous."""
    if not paths or not engine:
        return {}
    from .vendor_installer import vendored_code_names
    named = vendored_code_names(engine)
    if not named:
        return {}
    generic = {base for bases in _LIBRARY_CHECKPOINTS.values() for base in bases}
    read = {}
    for path in paths:
        for part in reversed(path.split('/')):         # le fichier avant ses dossiers
            if part in named and _weight_set_key(part)[0] not in generic:
                read[path] = (part, named[part])
                break
    return read


def anatomy_error(gaps) -> str:
    """Le refus que disent les trous d'une anatomie (`anatomy_gaps`) — '' si elle est complète.
    Une seule phrase pour les trois lieux qui la confrontent : l'installation, la validation d'une
    proposition, la carte du catalogue."""
    gaps = gaps or {}
    parts = []
    if gaps.get('unclaimed'):
        shown = gaps['unclaimed']
        parts.append(f"{len(shown)} poids du dépôt qu'aucun composant ne réclame et qu'aucune règle "
                     f"n'écarte ({', '.join(shown[:4])}{', …' if len(shown) > 4 else ''}) — déclarer "
                     "le composant, ou l'écarter avec sa raison (`composition.excluded`)")
    if gaps.get('claims_nothing'):
        parts.append(f"composant(s) dont le motif ne désigne aucun fichier du dépôt : "
                     f"{', '.join(gaps['claims_nothing'])}")
    if gaps.get('excludes_nothing'):
        parts.append(f"exclusion(s) qui ne désignent aucun poids : "
                     f"{', '.join(gaps['excludes_nothing'])}")
    if gaps.get('excluded_but_read'):
        shown = list(gaps['excluded_but_read'].items())
        parts.append("poids écarté(s) que le code du moteur LIT — ce sont des composants : "
                     + ', '.join(f'{p} ({where})' for p, where in shown[:4])
                     + (', …' if len(shown) > 4 else ''))
    return ('anatomie incomplète : ' + ' ; '.join(parts)) if parts else ''


def anatomy_inventory(model):
    """Les fichiers que l'anatomie d'une ligne doit décrire : ceux que son installation APPORTE —
    ses fichiers déclarés (pilote `files`, qui priment comme dans `spec_for_catalog_row`), sinon
    le dépôt du Hub ENTIER. Jamais le snapshot local : une anatomie incomplète l'a justement
    tronqué, il ne montrerait pas ce qui manque. `[]` sans source, None si le Hub n'a pas répondu
    (une panne, pas un dépôt vide — la distinction de `prospector._siblings`).

    Un fichier déclaré venu du dépôt MÊME du modèle porte le nom qu'il a dans ce dépôt
    (`origin.file`), quel que soit l'endroit où le pilote le range : l'anatomie parle la langue du
    dépôt, et reste juste que le modèle s'installe par `hf` ou par `files` (Bark : `text_2.pt`,
    rangé sous `suno/bark_v0/`). Les autres (un second dépôt, une version GitHub) gardent leur
    chemin d'installation."""
    declared = (model.extra_info or {}).get('declared_files')
    if declared:
        own = (model.hf_repo or '').lower()

        def name(entry):
            origin = entry.get('origin') or {}
            same_repo = origin.get('source') == 'huggingface' and \
                (origin.get('repo') or '').lower() == own
            return origin.get('file') if same_repo and origin.get('file') else entry['path']
        return [(name(f), f.get('size') or 0) for f in declared
                if isinstance(f, dict) and f.get('path')]
    if (model.extra_info or {}).get('github_release'):
        # Le pilote `github` pose UN fichier, choisi et épinglé par son spec, sans lire l'anatomie :
        # ce que l'installation a apporté est le dossier de la VERSION, que la découverte nomme
        # (`model_registry._github_release_to_model`) — non installée, rien à confronter.
        from .prospector import local_inventory
        return local_inventory((model.extra_info or {}).get('path')) or []
    if not model.hf_repo:
        return []
    from .prospector import _siblings
    return _siblings(model.hf_repo)


#: Un composant peut vivre dans un AUTRE dépôt (`{'role': …, 'repo': 'org/nom'}`) — c'est le
#: second bras du schéma `composition`, et 5 déclarations du catalogue s'en servent
#: (pyannote-diarization, codeformer, les 3 DeepFace). Motif : `org/nom`, sans schéma d'URL.
_HF_REPO_RE = re.compile(r'^[\w.-]+/[\w.-]+$')


def _local_repo_weight_gb(repo: str):
    """Poids d'un dépôt frère DÉJÀ INSTALLÉ, ou None s'il n'est pas sur ce disque.

    Le disque AVANT le réseau (2026-09-20, signalement de l'instance sœur) : `pyannote-diarization`
    rendait `unresolved` sur ses DEUX composants alors que les deux dépôts frères sont installés
    ici — la pesée ne savait aller qu'à distance, et `pyannote/segmentation-3.0` est GATED (l'API
    rend 401). *Un dépôt qu'on a sous la main n'a pas à être demandé à un serveur qui le refuse.*
    Réutilise les deux briques existantes : l'index `dépôt → snapshot` et l'inventaire local.
    """
    try:
        from wama.common.utils.model_locations import installed_snapshots
        from .prospector import local_inventory
    except Exception:
        return None
    try:
        root_path = installed_snapshots().get((repo or '').strip().lower())
        if root_path is None:
            return None
        files = local_inventory(root_path) or []
    except Exception as e:
        logger.debug("[weights] dépôt frère %s illisible en local : %s", repo, e)
        return None
    total = sum(t for _, t in files)
    return round(total / 1024 ** 3, 3) if total else None


def _with_sibling_repos(out: dict, composition) -> dict:
    """Ajoute les composants déclarés par DÉPÔT au relevé — leur poids vit ailleurs.

    Mesuré le 2026-09-19 : sans ça, `transcriber:pyannote-diarization` (deux dépôts frères),
    `avatarizer:codeformer` et les trois DeepFace rendaient « aucun poids » — leur dépôt
    principal ne porte que des fichiers de configuration. Une composition VALIDE et un relevé
    VIDE : le pire cas, puisque rien ne le signalait.

    ⚠ Sur ces 5 déclarations, cette lecture ne PÈSE toujours rien, et c'est exact : pyannote est
    GATED (l'API rend 401), `serengil/deepface_models` et TripoSR ne sont pas des dépôts de
    modèles HF (releases GitHub, URL de dépôt de code). Ce que le correctif change n'est donc pas
    le chiffre, c'est le DIAGNOSTIC : `unresolved` nomme les rôles impesables au lieu de laisser
    croire qu'il n'y a rien à peser. *Ma première rédaction annonçait « 5 déclarations servies » —
    corrigé après mesure : 5 déclarations LUES, 0 pesée, 5 nommées.*

    ⚠ `unresolved` est la clé qui sauve l'appelant : un dépôt injoignable ou non-HF (TripoSR
    déclare une URL GitHub) laisse un rôle SANS poids, et une somme incomplète ne doit jamais
    être prise pour une empreinte. Dire lesquels manquent vaut mieux qu'un total optimiste.
    """
    repos = [(c.get('role') or _SINGLE_ROLE, c['repo'])
             for c in ((composition or {}).get('components') or [])
             if isinstance(c, dict) and c.get('repo') and not c.get('pattern')]
    if not repos:
        return out
    from .prospector import _repo_weight_gb

    parts = dict((out or {}).get('components') or {})
    unresolved = list((out or {}).get('unresolved') or [])
    # ⚠ Un dépôt principal INJOIGNABLE ne doit pas masquer les composants frères qui, eux, sont
    # pesables — vécu le 2026-09-20 sur `avatarizer:codeformer` : ma branche `unreachable`
    # rendait la main avant d'arriver ici, et le relevé perdait ce qu'il savait. Le marqueur
    # voyage avec le résultat au lieu de l'interrompre.
    unreachable = (out or {}).get('unreachable')
    for role, repo in repos:
        gb = _local_repo_weight_gb(repo)
        if gb is None and _HF_REPO_RE.match(repo):
            gb = _repo_weight_gb(repo)
        if gb:
            parts[role] = round(parts.get(role, 0.0) + gb, 3)
        elif role not in parts:
            unresolved.append(role)
    if not parts:
        partial = {}
        if unresolved:
            partial = {'unresolved': sorted(set(unresolved)), 'source': 'declared'}
        if unreachable:
            partial['unreachable'] = unreachable
        return partial
    merged = {'components': dict(sorted(parts.items())),
              'total_gb': round(sum(parts.values()), 3),
              'largest_gb': round(max(parts.values()), 3),
              'source': (out or {}).get('source') or 'declared'}
    for carried in ('variants', 'files'):
        if (out or {}).get(carried):
            merged[carried] = out[carried]
    if unresolved:
        merged['unresolved'] = sorted(set(unresolved))
    if unreachable:
        # Le total est alors INCOMPLET du dépôt principal : le dire, ne pas le taire.
        merged['unreachable'] = unreachable
    return merged


def components_for_spec(spec: dict, *, files=None) -> dict:
    """Poids par composant de ce qu'un descripteur désigne — `{}` si indéterminable.

    JUMEAU de `weight_for_spec` (même descripteur, même dispatch par `kind`) : c'est la MÊME
    question posée un cran plus fin, elle n'a donc pas droit à une seconde porte. `weight_for_spec`
    rend le total, celle-ci rend le détail ; les deux lisent la brique de leur source, et aucune
    ne réinvente d'inventaire.

    La SÉLECTION vient du descripteur lui-même — `spec['composition']` (posée par
    `spec_for_catalog_row`) ou `spec['allow_patterns']` —, donc ce qu'on PÈSE est exactement ce
    que `install_from_spec` va TIRER. Un seul descripteur pour les deux.

    `files` : inventaire DÉJÀ relevé (snapshot local, ou `_siblings` gardé d'un appel précédent).
    Le passer évite la requête — un dépôt inventorié une fois n'a pas à l'être deux fois.

    TROIS RÉPONSES À NE PAS CONFONDRE, et c'est la raison de leurs formes :
      * `{'components': …, 'total_gb': …}` — on a pesé ;
      * `{'unresolved': [rôles]}` **sans** `total_gb` — on a pesé une PARTIE ; le total manquerait
        des composants, donc il n'est pas rendu (une somme incomplète prise pour une empreinte
        est pire qu'un trou déclaré) ;
      * `{'unreachable': ref}` — on n'a rien pu peser, le dépôt n'a pas répondu ;
      * `{}` — il n'y a rien à peser (aucun fichier de poids, aucun motif qui matche).
    Un appelant lit donc `.get('total_gb')`, jamais un `0` : ce chiffre est ABSENT quand il est
    inconnu, il ne vaut jamais zéro par défaut.
    """
    spec = spec or {}
    restriction = {'composition': spec.get('composition'),
                   'allow_patterns': spec.get('allow_patterns')}
    if files is not None:
        return _with_sibling_repos(components_of_files(files, **restriction),
                                   restriction['composition'])
    kind, ref = spec.get('kind'), (spec.get('ref') or '').strip()
    if not ref:
        # Un modèle SANS dépôt principal peut n'exister que par ses dépôts frères — les trois
        # DeepFace n'ont pas de dépôt du Hub du tout, leur anatomie est entièrement déportée.
        return _with_sibling_repos({}, restriction['composition'])
    if kind == 'hf':
        from .prospector import _siblings
        inventory = _siblings(ref)
        if inventory is None:
            # ⚠ `_siblings` distingue depuis le 2026-09-07 la PANNE (None) du dépôt VIDE ([]) —
            # « l'un est une panne, l'autre un fait ». Rendre `{}` dans les deux cas perdrait
            # cette distinction juste là où elle compte : un appelant lirait « ne pèse rien »
            # d'un dépôt momentanément injoignable. Vécu le 2026-09-19 sur ma propre
            # contre-épreuve : 8 déclarations VÉRIFIÉES ont été rapportées « motif sans
            # fichier » par une salve d'appels HF qui avait échoué en silence.
            # *Un relevé qui dépend du réseau doit dire quand le réseau a manqué.*
            return _with_sibling_repos({'unreachable': ref}, restriction['composition'])
        return _with_sibling_repos(components_of_files(inventory, **restriction),
                                   restriction['composition'])
    # Ollama, YOLO et un asset GitHub ne livrent PAS de composition : un blob GGUF, un `.pt`, un
    # `.onnx` — un seul composant,
    # dont le poids est celui du tout. Le dire explicitement vaut mieux que rendre `{}` : le
    # lecteur a besoin de savoir que « somme » et « plus gros » se confondent ici, pas que
    # l'information manque.
    gb = weight_for_spec(spec)
    if gb is None:
        return {}
    return {'components': {_SINGLE_ROLE: gb}, 'total_gb': gb, 'largest_gb': gb,
            'source': 'registry' if kind == 'ollama' else 'asset'}


def yolo_task_of(name: str) -> str:
    """Tâche (`ModelTask`) d'un poids YOLO, déduite du suffixe de son nom — `detect` par défaut.
    Accesseur UNIQUE : `pull_yolo_weights` en tire son sous-dossier, la proposition d'un
    candidat YOLO en tire `capabilities['task']`."""
    base = (name or '')[:-3] if (name or '').endswith('.pt') else (name or '')
    return next((d for suf, d in _YOLO_TASK_DIRS.items() if base.endswith(suf)), 'detect')


def pull_yolo_weights(name: str, timeout: int = 600, dry_run: bool = False, meter=None):
    """
    Télécharge des poids YOLO OFFICIELS (assets GitHub Ultralytics, URL stable
    `releases/latest/download/<name>.pt`) DANS LE BON DOSSIER :
    `AI-models/models/vision/yolo/<task>/<name>.pt` — le sous-dossier de tâche est déduit
    du suffixe du nom (-seg/-obb/-pose/-cls, sinon detect), exactement l'arborescence que
    `model_registry` découvre au sync. Ouvre l'installation VISION du model_manager
    (l'endpoint prospect/install n'était qu'Ollama — phase 1).

    `dry_run` : ne télécharge pas, retourne la cible (valide la logique de chemin).
    Retourne {'ok': bool, 'path'|'target'|'error': …}. Idempotent : fichier déjà présent → ok.

    Empreinte (2026-11-05) : celle que l'API GitHub PUBLIE pour l'asset de la version courante
    (`digest`, mesuré ce jour-là sur les 313 assets de `v8.4.0`). La version est lue UNE fois et
    son tag réel fige l'adresse — « latest » pourrait désigner une autre version entre la lecture
    de l'empreinte et le téléchargement. Un fichier déjà en place est confronté à la même
    empreinte : différent, il est DIT, ni repris ni écrasé (règle du pilote `github`).
    """
    import os
    import re
    from django.conf import settings

    base = name[:-3] if name.endswith('.pt') else name
    # Noms officiels uniquement (yolo11s-seg, yolo26x, yolov12n-seg…) — pas d'URL arbitraire.
    if not re.fullmatch(r'yolo[a-z0-9._\-]+', base, re.IGNORECASE):
        return {'ok': False, 'error': f"nom de poids YOLO invalide: {name!r}"}
    task = yolo_task_of(base)
    target_dir = os.path.join(str(settings.AI_MODELS_DIR), 'models', 'vision', 'yolo', task)
    target = os.path.join(target_dir, f"{base}.pt")
    if dry_run:
        return {'ok': True, 'target': target, 'dry_run': True}

    from .prospector import github_release, published_asset
    release = github_release(_YOLO_RELEASE)
    if not release:
        return {'ok': False, 'error': f"version courante de {_YOLO_RELEASE.split(':')[0]} illisible "
                                      "(API GitHub) — empreinte invérifiable, rien n'est tiré"}
    asset = published_asset(release, f'{base}.pt')
    if asset is None:
        return {'ok': False, 'error': f"{base}.pt absent de la version {release.get('tag_name')}"}
    sha256 = asset['sha256']
    verified = {'against': 'published', 'count': 1} if sha256 else {'against': 'size', 'count': 1}
    if os.path.exists(target):
        from wama.common.utils.provenance import sha256_of
        if sha256 and sha256_of(target, limite=_NO_SIZE_CAP) != sha256:
            return {'ok': False,
                    'error': f"{target} existe avec une AUTRE empreinte que celle publiée — le "
                             "retirer (désinstallation) avant de réinstaller"}
        return {'ok': True, 'path': target, 'already': True, 'verified': verified}

    os.makedirs(target_dir, exist_ok=True)
    from wama.common.external_sources import proxies_for
    url = github_asset_url({'ref': f"{_YOLO_RELEASE.split(':')[0]}:{release.get('tag_name')}",
                            'asset': f'{base}.pt'})
    # Garde-fou : une page d'erreur HTML ferait un .pt de quelques Ko ; sans empreinte publiée,
    # la taille publiée est le contrôle le plus fort qui reste.
    res = download_asset(url, target, timeout=timeout, min_bytes=1_000_000, sha256=sha256,
                         size=0 if sha256 else asset['size'],
                         proxies=proxies_for('github'), meter=meter)
    return {**res, 'verified': verified} if res.get('ok') else res


# ── Pilote `github` — des poids publiés dans une VERSION GitHub (2026-10-07) ─────────────────
# Le pilote `yolo` ci-dessus EST déjà un asset de version GitHub, verrouillé sur
# `ultralytics/assets` et sur « latest ». Celui-ci reproduit son comportement (dossier canonique,
# idempotence, téléchargement contrôlé) et l'adapte à un dépôt quelconque, avec les verrous de la
# voie VENDOR transposés (`library.vendor_spec_error`) : pas d'URL libre — le dépôt se dit
# « owner/name » (la MÊME règle, importée), l'adresse se dérive de la source déclarée `github`.
# Une différence assumée : la voie vendor exige un COMMIT parce qu'un tag bouge ; une version
# GitHub, elle, s'ADRESSE par son tag. La garantie que donne le commit vient ici de l'EMPREINTE
# épinglée (`sha256`, publiée par l'API GitHub) : un tag déplacé servirait un autre fichier, et
# ce fichier serait refusé.
#
# Un dépôt n'est PAS un modèle : `Phhofm/models` en publie des centaines, une version chacun.
# Le modèle est donc la VERSION (`ref` = « owner/repo:tag »), et `asset` choisit le fichier
# (fp32/fp16…), comme `allow_patterns` choisit dans un dépôt HF.
#
# Disposition, calquée sur celle de HuggingFace (décision de Fabien, 2026-10-07) :
#   HF     : <catégorie>/<famille ou nom court>/models--org--nom/snapshots/<rév.>/<fichiers>
#   GitHub : <catégorie>/<famille ou tag>/github--owner--repo/<tag>/<asset>

#: Le tag entre dans la CLÉ du modèle (`github:owner/repo:tag`) : il n'admet que ce qu'une clé de
#: manifeste admet (`ingest`, « alphanumérique + -_:./ »), sans « / » ni « : » (séparateurs).
_GITHUB_TAG_RE = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_.-]*$')
_GITHUB_ASSET_RE = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_.+-]*$')
_SHA256_RE = re.compile(r'^[0-9a-fA-F]{64}$')
GITHUB_SPEC_FIELDS = ('ref', 'asset', 'sha256')


# La forme `owner/repo:tag` et sa paire `platform_ref` vivent avec celle du Hub
# (`external_sources.github_release_of` / `github_platform_ref` / `github_ref_of_platform`).


def github_release_error(ref) -> str | None:
    """Motif de refus d'une version désignée `owner/repo:tag`, ou None (pur, aucune I/O)."""
    from wama.common.manifests.builtin.library import _VENDOR_REPO_RE

    repo, tag = github_release_of(ref)
    if not _VENDOR_REPO_RE.match(repo) or '..' in repo:
        return (f"ref refusé : {ref!r} — forme exigée « owner/name:tag » (GitHub, "
                "sans URL : l'adresse se dérive de la source déclarée `github`)")
    if not _GITHUB_TAG_RE.match(tag) or tag.lower() == 'latest':
        return (f"tag refusé : {tag!r} — le tag EXACT de la version (jamais « latest », qui "
                "désigne une version différente demain), sans « / »")
    return None


def github_spec_error(spec: dict):
    """Motif de refus d'un descripteur `github`, ou None — pendant de `vendor_spec_error`.

    Pur (aucune I/O) : l'installation, la pesée et la prospection appliquent le même verrou.
    """
    spec = spec or {}
    error = github_release_error(spec.get('ref'))
    if error:
        return error
    asset = str(spec.get('asset') or '')
    if not _GITHUB_ASSET_RE.match(asset) or '..' in asset:
        return f"asset refusé : {asset!r} — le NOM d'un fichier de la version, sans chemin"
    if not _SHA256_RE.match(str(spec.get('sha256') or '')):
        return ("sha256 manquant ou invalide — l'empreinte publiée de l'asset (64 caractères "
                "hexadécimaux, `digest` de l'API GitHub) : sans elle, rien ne garantit qu'on "
                "installe ce qui a été jugé")
    if not spec.get('category'):
        return "category requis — la catégorie WAMA du dossier (`model_locations`)"
    return None


def github_asset_url(spec: dict) -> str:
    """Adresse de téléchargement de l'asset, dérivée de la source déclarée `github` (comme
    `vendor_installer.repo_url`) — jamais écrite en dur, jamais fournie par l'appelant."""
    from wama.common.external_sources import base_url
    repo, tag = github_release_of(spec.get('ref'))
    return f"{base_url('github')}/{repo}/releases/download/{tag}/{spec['asset']}"


def github_release_dir(spec: dict) -> str:
    """Dossier du modèle : `<catégorie>/<famille ou tag>/github--owner--repo/<tag>`."""
    from wama.common.utils.model_locations import github_folder_name, model_dir
    repo, tag = github_release_of(spec.get('ref'))
    cache = model_dir(spec['category'], spec.get('family') or tag)
    return os.path.join(str(cache), github_folder_name(repo), tag)


#: L'empreinte d'un fichier en place est celle de la brique commune (`provenance.sha256_of`),
#: SANS son plafond de 512 Mo — un poids se vérifie quelle que soit sa taille ; '' (illisible) ne
#: vaut jamais une empreinte épinglée. (2026-10-10 : une copie locale du calcul vivait ici.)
_NO_SIZE_CAP = float('inf')


def pull_github_asset(spec: dict, timeout: int = 600, dry_run: bool = False, meter=None) -> dict:
    """Télécharge l'asset d'une version GitHub DANS LE BON DOSSIER (cf. l'en-tête du pilote).

    Le comportement de `pull_yolo_weights`, adapté : `dry_run` rend la cible ; un fichier déjà
    présent est rendu `already` — mais seulement s'il porte l'empreinte épinglée : un fichier
    DIFFÉRENT à cette place n'est ni repris ni écrasé, il est DIT (on ne remplace pas en silence
    ce qu'on n'a pas installé). Retourne {'ok': bool, 'path'|'target'|'error': …}.
    """
    error = github_spec_error(spec)
    if error:
        return {'ok': False, 'error': error}
    release = github_release_dir(spec)
    target = os.path.join(release, spec['asset'])
    if dry_run:
        return {'ok': True, 'target': target, 'dry_run': True}
    verified = {'against': 'pinned', 'count': 1}
    if os.path.exists(target):
        from wama.common.utils.provenance import sha256_of
        if sha256_of(target, limite=_NO_SIZE_CAP) == spec['sha256'].lower():
            return {'ok': True, 'path': target, 'already': True, 'verified': verified}
        return {'ok': False,
                'error': f"{target} existe avec une AUTRE empreinte que celle épinglée — "
                         "le retirer (désinstallation) avant de réinstaller"}
    os.makedirs(release, exist_ok=True)
    from wama.common.external_sources import proxies_for
    res = download_asset(github_asset_url(spec), target, timeout=timeout,
                         sha256=spec['sha256'], proxies=proxies_for('github'), meter=meter)
    return {**res, 'verified': verified} if res.get('ok') else res


# ── Pilote `files` — les fichiers qu'une app DÉCLARE, chacun avec son ORIGINE (2026-10-11) ────
# Né le 2026-10-10 comme variante du pilote `github` (CodeFormer : son code vendorisé lit une
# disposition FIXE, l'app déclare les fichiers et leur place sous son dossier). Mais les poids
# d'un même moteur viennent souvent de PLUSIEURS sources — mesuré le 11/10 : MuseTalk lit quatre
# dépôts du Hub, un poids de torchvision et un détecteur publié par l'auteur de sa librairie ;
# l'enhancer, un miroir du Hub ; Face Analyzer, le serveur de modèles de MediaPipe.
# Décision de Fabien (11/10) : chaque fichier NOMME son origine, parmi les sources DÉCLARÉES
# (`external_sources`) — la version officielle quand elle existe, sinon un miroir, accepté
# seulement aux octets déjà jugés (l'empreinte épinglée). La provenance voyage avec le fichier :
# déclarée par l'app, posée sur la ligne du catalogue (`extra_info['declared_files']`), rendue
# fichier par fichier dans le résultat (donc dans le journal des installations).
#
# Quatre formes d'origine, toutes FIGÉES — pas d'URL libre, jamais « latest » ni une branche :
#   {'source': 'huggingface', 'repo': 'org/nom', 'revision': '<commit, 40 hex>', 'file': 'a/b'}
#   {'source': 'github', 'release': 'owner/repo:tag', 'file': '<nom de l'asset>'}
#   {'source': 'github', 'repo': 'owner/repo', 'revision': '<commit, 40 hex>', 'file': 'a/b'}
#   {'source': '<source déclarée « Outillage et poids »>', 'file': '<chemin sous son adresse>'}
# La troisième (2026-11-02, DeepFilterNet 3) : un fichier de l'ARBRE d'un dépôt GitHub, figé au
# COMMIT comme une révision du Hub — quand l'auteur publie ses poids dans son dépôt et non dans
# une version (les versions v0.5.2 à v0.5.6 de DeepFilterNet ne portent que des binaires).
# Et toute origine peut désigner un MEMBRE d'une archive zip (`member` + `archive_sha256`) : la
# version officielle n'existe parfois qu'en archive. L'archive est épinglée à son empreinte, le
# membre à la sienne ; l'archive est tirée une fois, lue par NOM de membre (jamais extraite en
# bloc : aucun chemin de l'archive n'écrit sur le disque) et retirée après extraction.
# Verrous communs : empreinte ET taille épinglées (la taille nourrit la garde d'espace disque),
# chemin RELATIF sous le dossier de l'app, lui-même sous la racine des modèles, téléchargement
# commun (`download_asset`), un fichier DIFFÉRENT en place arrête tout avant le moindre octet.

#: Une révision du Hub se fige par son COMMIT : une branche (`main`) sert d'autres octets demain.
_HF_COMMIT_RE = re.compile(r'^[0-9a-f]{40}$')

#: Famille des sources dont un fichier peut être tiré à adresse fixe (`external_sources.KINDS`).
_FILE_HOST_KIND = 'poids'


def _relative_path_error(path) -> bool:
    parts = str(path or '').split('/')
    return not path or any(not _GITHUB_ASSET_RE.match(p) or '..' in p for p in parts)


def _repo_at_commit_error(origin, file) -> str | None:
    """Un dépôt `org/nom` figé à un COMMIT, et un chemin relatif dedans (Hub, ou arbre GitHub)."""
    from wama.common.manifests.builtin.library import _VENDOR_REPO_RE
    repo = str(origin.get('repo') or '')
    if not _VENDOR_REPO_RE.match(repo) or '..' in repo:
        return f"dépôt refusé : {repo!r} — forme exigée « org/nom »"
    if not _HF_COMMIT_RE.match(str(origin.get('revision') or '')):
        return ("revision : le COMMIT exact du dépôt (40 hex), jamais une branche — « main » "
                "sert d'autres octets demain")
    return f"file refusé : {file!r}" if _relative_path_error(file) else None


def _archive_member_error(origin, file) -> str | None:
    """Le membre d'archive d'une origine (`member`), ou None s'il n'y en a pas : une archive zip,
    épinglée à son empreinte, et un chemin relatif dedans."""
    if 'member' not in origin:
        return None
    member = str(origin.get('member') or '')
    if not file.endswith('.zip'):
        return f"archive refusée : {file!r} — seule une archive zip se lit par membre"
    if not _SHA256_RE.match(str(origin.get('archive_sha256') or '')):
        return f"archive_sha256 manquant ou invalide pour {file!r} — l'empreinte de l'ARCHIVE"
    return f"membre refusé : {member!r}" if _relative_path_error(member) else None


def declared_origin_error(origin) -> str | None:
    """Motif de refus de l'ORIGINE d'un fichier déclaré, ou None (pur, aucune I/O)."""
    from wama.common.external_sources import by_key

    origin = origin if isinstance(origin, dict) else {}
    source, file = origin.get('source') or '', str(origin.get('file') or '')
    if source == 'huggingface' or (source == 'github' and 'release' not in origin):
        error = _repo_at_commit_error(origin, file)
    elif source == 'github':
        error = github_release_error(origin.get('release'))
        if not error and not _GITHUB_ASSET_RE.match(file):
            error = f"asset refusé : {file!r}"
    else:
        declared = by_key().get(source)
        if declared is None or declared.kind != _FILE_HOST_KIND:
            return (f"source refusée : {source!r} — `huggingface`, `github` ou une source "
                    "DÉCLARÉE de la famille « Outillage et poids » (`external_sources`)")
        error = f"file refusé : {file!r}" if _relative_path_error(file) else None
    return error or _archive_member_error(origin, file)


def declared_files_error(spec: dict) -> str | None:
    """Motif de refus d'un descripteur `files`, ou None — pur : l'installation et la pesée
    appliquent le même verrou."""
    spec = spec or {}
    files = spec.get('files')
    if not isinstance(files, list) or not files:
        return "files : une liste non vide de {path, size, sha256, origin}"
    for f in files:
        f = f if isinstance(f, dict) else {}
        path = str(f.get('path') or '')
        if _relative_path_error(path):
            return (f"fichier refusé : {path!r} — un chemin RELATIF sous le dossier de l'app, "
                    "sans « .. »")
        if not _SHA256_RE.match(str(f.get('sha256') or '')):
            return f"sha256 manquant ou invalide pour {path!r} — l'empreinte épinglée"
        if not isinstance(f.get('size'), int) or f['size'] <= 0:
            return (f"size manquante pour {path!r} — la taille MESURÉE (la garde d'espace "
                    "disque la somme, elle ne suppose rien)")
        error = declared_origin_error(f.get('origin'))
        if error:
            return f"{path} : {error}"
    if not spec.get('target_dir'):
        return "target_dir requis — le dossier de l'app (`install_dir` de sa découverte)"
    return None


def declared_file_url(origin: dict) -> str:
    """Adresse d'un fichier déclaré, DÉRIVÉE de sa source déclarée — jamais écrite en dur."""
    from wama.common.external_sources import base_url
    source, file = origin['source'], origin['file']
    if source == 'huggingface':
        return f"{base_url('huggingface')}/{origin['repo']}/resolve/{origin['revision']}/{file}"
    if source == 'github' and 'release' not in origin:
        return f"{base_url('github')}/{origin['repo']}/raw/{origin['revision']}/{file}"
    if source == 'github':
        return github_asset_url({'ref': origin['release'], 'asset': file})
    return f"{base_url(source)}/{file}"


# ── ORIGINE FIGÉE d'une LIBRAIRIE pip (2026-12-08, voie (a) acceptée par Fabien) ───────────────────
# La route `library` n'admettait que PyPI par nom, pin exact (`pip_spec_error`). Mesuré ce jour-là :
# neuf distributions installées à la main hors de cette forme — torch, torchaudio, torchvision en
# `+cu128` (index de PyTorch), suno-bark et descript-audiotools (un commit git ; PyPI publie un autre
# code pour la première, pas la version pour la seconde), en_core_web_sm (une roue d'une version
# GitHub)… —, donc ni réinstallables par WAMA, ni vérifiables. Elles se DÉCLARENT désormais, dans le
# vocabulaire des fichiers déclarés d'un modèle (`declared_origin_error`) — jamais une URL libre,
# jamais une branche ni « latest » :
#   {'source': 'github', 'repo': 'owner/name', 'revision': '<commit, 40 hex>'}
#       — le dépôt à ce commit, que pip construit ; `subdirectory` : la librairie est rangée dans un
#         sous-dossier du dépôt (`o_voxel`, dans celui de TRELLIS.2 — 2026-12-30) ;
#   {'source': 'github', 'release': 'owner/repo:tag', 'file': '<roue .whl>', 'sha256': '<64 hex>'}
#       — une roue publiée dans une version, à son empreinte (pip la vérifie) ;
#   {'source': '<source déclarée « Outillage et poids »>', 'index': '<chemin sous son adresse>'}
#       — un INDEX de paquets servi par une source déclarée (`pytorch_download`, `whl/cu128`).
# Le spécificateur reste `nom==version` : l'origine dit D'OÙ, jamais QUOI. Après l'installation, la
# version constatée doit être celle épinglée ET l'origine constatée (`direct_url.json`, PEP 610) celle
# déclarée (`origin_mismatch`) — une installation à la bonne version mais d'une autre origine se
# RÉINSTALLE seule, sans ses dépendances (xtcocotools, construite d'un commit, que PyPI publie au même
# code).
LIBRARY_ORIGIN_FIELDS = ('source', 'repo', 'revision', 'subdirectory', 'release', 'file', 'sha256', 'index')


def library_origin_error(origin) -> str | None:
    """Motif de refus de l'ORIGINE déclarée d'une librairie pip (`install.origin`), ou None — vide
    vaut PyPI par nom. Pur (aucune I/O) : le manifeste et l'installation appliquent le même verrou."""
    from wama.common.external_sources import by_key
    from wama.common.manifests.builtin.library import _VENDOR_IGNORE_RE, _VENDOR_REPO_RE

    if not origin:
        return None
    if not isinstance(origin, dict):
        return "doit être un dict {source, …} (cf. `LIBRARY_ORIGIN_FIELDS`)"
    unknown = sorted(set(origin) - set(LIBRARY_ORIGIN_FIELDS))
    if unknown:
        return f"champ(s) inconnu(s) : {', '.join(unknown)}"
    source = str(origin.get('source') or '')
    if source == 'github' and 'release' in origin:
        error = github_release_error(origin.get('release'))
        file = str(origin.get('file') or '')
        if not error and (not _GITHUB_ASSET_RE.match(file) or not file.endswith('.whl')):
            error = f"file refusé : {file!r} — le NOM d'une roue .whl de la version"
        if not error and not _SHA256_RE.match(str(origin.get('sha256') or '')):
            error = "sha256 manquant ou invalide — l'empreinte de la roue (64 hexadécimaux)"
        extra = set(origin) - {'source', 'release', 'file', 'sha256'}
    elif source == 'github':
        repo = str(origin.get('repo') or '')
        error = None
        if not _VENDOR_REPO_RE.match(repo) or '..' in repo:
            error = f"dépôt refusé : {repo!r} — forme exigée « owner/name »"
        elif not _HF_COMMIT_RE.match(str(origin.get('revision') or '')):
            error = ("revision : le COMMIT exact du dépôt (40 hexadécimaux), jamais une branche ni un "
                     "tag, qui bougent")
        elif 'subdirectory' in origin and (not _VENDOR_IGNORE_RE.match(str(origin['subdirectory']))
                                           or '..' in str(origin['subdirectory'])):
            error = f"subdirectory refusé : {origin['subdirectory']!r} — un chemin dans le dépôt"
        extra = set(origin) - {'source', 'repo', 'revision', 'subdirectory'}
    else:
        declared = by_key().get(source)
        if declared is None or declared.kind != _FILE_HOST_KIND:
            return (f"source refusée : {source!r} — `github` ou une source DÉCLARÉE de la famille "
                    "« Outillage et poids » (`external_sources`)")
        index = str(origin.get('index') or '')
        error = (f"index refusé : {index!r} — le chemin de l'index sous l'adresse de la source"
                 if _relative_path_error(index) else None)
        extra = set(origin) - {'source', 'index'}
    if not error and extra:
        error = f"champ(s) sans objet pour cette forme : {', '.join(sorted(extra))}"
    return error


def origin_requirement(spec: str, origin) -> tuple:
    """`(exigence, options)` que pip reçoit pour installer `spec` depuis son ORIGINE déclarée —
    l'adresse DÉRIVÉE de la source déclarée, jamais écrite en dur. Sans origine : `(spec, [])`.
    L'appelant a passé les verrous (`pip_spec_error`, `library_origin_error`)."""
    from wama.common.external_sources import base_url
    if not origin:
        return spec, []
    name = spec.partition('==')[0].strip()
    if origin.get('source') == 'github' and 'release' in origin:
        url = github_asset_url({'ref': origin['release'], 'asset': origin['file']})
        return f"{name} @ {url}#sha256={origin['sha256'].lower()}", []
    if origin.get('source') == 'github':
        where = f"#subdirectory={origin['subdirectory']}" if origin.get('subdirectory') else ''
        return f"{name} @ git+{base_url('github')}/{origin['repo']}.git@{origin['revision']}{where}", []
    return spec, ['--index-url', f"{base_url(origin['source'])}/{origin['index']}"]


def origin_mismatch(dist, origin) -> str:
    """'' quand la distribution INSTALLÉE (objet `importlib.metadata`) vient de l'origine déclarée
    (vide = PyPI par nom), sinon ce qu'elle est — lu dans ce que pip consigne (`direct_url.json`,
    PEP 610 ; `library_index.distribution_origin`)."""
    from wama.common.services.library_index import distribution_origin
    found = distribution_origin(dist)
    try:
        direct = json.loads(dist.read_text('direct_url.json') or '{}')
    except (OSError, ValueError):
        direct = {}
    said = f"installée depuis {found or 'un index de paquets'}"
    if not origin:
        return said if found else ''
    if origin.get('source') == 'github' and 'release' in origin:
        hashes = (direct.get('archive_info') or {}).get('hashes') or {}
        return '' if str(hashes.get('sha256') or '').lower() == origin['sha256'].lower() else said
    if origin.get('source') == 'github':
        vcs = direct.get('vcs_info') or {}
        url = str(direct.get('url') or '').rstrip('/').removesuffix('.git')
        same = (vcs.get('commit_id') == origin['revision']
                and (direct.get('subdirectory') or '') == (origin.get('subdirectory') or '')
                and url.lower().endswith('/' + origin['repo'].lower()))
        return '' if same else said
    # Un index : pip n'y consigne aucune adresse — une adresse consignée dit une autre origine.
    return said if direct else ''


def probe_compiled(dist: str, environment: str = '') -> str:
    """'' quand les modules COMPILÉS de la distribution installée s'importent dans `environment`
    (ou qu'elle n'en a pas), sinon ce qui casse — la sonde d'un environnement construit
    (`environment_builder.probe_environment`, son Python, depuis son venv), appliquée aux seuls
    modules que `library_index.distribution_extensions` relève. Une version et une origine justes ne
    disent rien de ce contre quoi une roue a été construite (mesuré le 2026-12-09, xtcocotools)."""
    from wama.common.services.library_index import distribution_extensions

    from .environment_builder import probe_environment
    modules = distribution_extensions(dist, environment)
    if not modules:
        return ''
    probe = probe_environment(_environment(environment), modules)
    if probe.get('ok'):
        return ''
    failed = probe.get('failed') or {}
    said = '; '.join(f'{name} : {error}' for name, error in sorted(failed.items())[:3])
    return (f"installée, mais ses modules compilés ne s'importent pas ({said or probe.get('error')}) — "
            f"une réinstallation (`install_library {dist} --reinstall --apply`) la reconstruit contre "
            f"l'environnement présent")


def declared_files_present(install_dir, files) -> bool:
    """Tous les fichiers déclarés sont-ils à leur place ? (présence, sans relire l'empreinte —
    c'est la découverte qui demande, à chaque synchro ; l'installation, elle, vérifie)."""
    return bool(files) and all((Path(install_dir) / f['path']).exists() for f in files)


def _declared_targets(model) -> tuple[Path, list] | None:
    """Le dossier et les fichiers qu'une ligne DÉCLARE (`install_dir` + `declared_files`), ou
    None si elle n'en déclare pas ou qu'un chemin sort de son dossier."""
    info = model.extra_info or {}
    files, install_dir = info.get('declared_files'), (info.get('install_dir') or '').strip()
    if not files or not install_dir:
        return None
    if any(_relative_path_error(str((f or {}).get('path') or '')) for f in files):
        return None
    root = Path(install_dir)
    return root, [root / f['path'] for f in files]


def remove_declared_files(model, include_shared: bool = False) -> dict:
    """Le pendant de `pull_declared_files` pour la désinstallation : retire EXACTEMENT les
    fichiers que la ligne déclare, jamais son dossier — l'enhancer range ses sept modèles dans un
    seul dossier, MuseTalk y garde des poids non déclarés (SyncNet, entraînement seul).

    Un fichier qu'une AUTRE ligne installée déclare aussi est partagé : refus qui la nomme
    (`needs_confirmation`), comme pour un dossier, tant que `include_shared` n'est pas donné.
    Les dossiers vidés par le retrait partent avec lui, jusqu'au dossier de l'app (exclu).
    Rend {'ok', 'freed_gb', 'sharing'} ou {'ok': False, 'error', …}."""
    from wama.common.utils.model_locations import models_root

    from ..models import AIModel, EXECUTION_LOCAL

    declared = _declared_targets(model)
    if declared is None:
        return {'ok': False, 'error': f"« {model.name} » ne déclare aucun fichier retirable."}
    root, targets = declared
    try:
        root.resolve().relative_to(models_root().resolve())
    except (ValueError, OSError):
        return {'ok': False, 'error': f"chemin hors de la racine des modèles : {root}"}
    mine = {t.resolve() for t in targets}
    sharing = []
    others = (AIModel.objects.filter(is_downloaded=True, is_proposed=False,
                                     execution=EXECUTION_LOCAL, extra_info__has_key='declared_files')
              .exclude(pk=model.pk))
    for other in others:
        theirs = _declared_targets(other)
        if theirs and mine & {t.resolve() for t in theirs[1]}:
            sharing.append(other)
    if sharing and not include_shared:
        names = [m.name for m in sharing]
        return {'ok': False, 'needs_confirmation': True, 'sharing': names, 'dependents': [],
                'error': "ces fichiers sont AUSSI ceux de : " + ', '.join(names)
                         + " — ils seront désinstallés ensemble."}
    loaded = [m.name for m in sharing if m.is_loaded]
    if loaded:
        return {'ok': False, 'error': f"« {', '.join(loaded)} » partage ces fichiers et est "
                                      "chargé en mémoire — le décharger d'abord."}
    freed = 0
    for target in targets:
        if target.is_file() and not target.is_symlink():
            freed += target.stat().st_size
        if target.is_file() or target.is_symlink():
            target.unlink()
        parent = target.parent
        while parent != root and root in parent.parents:
            try:
                parent.rmdir()               # seulement s'il est VIDE
            except OSError:
                break
            parent = parent.parent
    return {'ok': True, 'freed_gb': freed / 1024 ** 3, 'sharing': sharing}


def pull_declared_files(spec: dict, timeout: int = 600, dry_run: bool = False,
                        token: str | None = None, meter=None) -> dict:
    """Les fichiers qu'une app DÉCLARE, posés SOUS son dossier (`target_dir`), chacun tiré de
    son ORIGINE déclarée (cf. l'en-tête du pilote).

    `token` (2026-10-16, MuScriptor) : le jeton Hugging Face du téléchargement, envoyé aux SEULES
    origines `huggingface` — un dépôt à accès contrôlé répond 401 sans lui. Jamais aux autres
    sources : un secret ne part que là où il sert.

    Un fichier présent à la bonne empreinte est gardé ; un fichier présent à une AUTRE empreinte
    arrête tout AVANT le moindre téléchargement (on ne remplace pas en silence ce qu'on n'a pas
    installé, et on ne laisse pas une installation à moitié). Le résultat rend la provenance de
    chaque fichier (`files` : chemin, adresse, empreinte, `kept`|`downloaded`).
    """
    from wama.common.utils.model_locations import models_root

    error = declared_files_error(spec)
    if error:
        return {'ok': False, 'error': error}
    root = Path(spec['target_dir'])
    try:
        root.resolve().relative_to(models_root().resolve())
    except (ValueError, OSError):
        return {'ok': False, 'error': f"{root} hors de la racine des modèles — refusé"}
    targets = [(f, root / f['path']) for f in spec['files']]
    if dry_run:
        return {'ok': True, 'target': str(root), 'files': [str(t) for _, t in targets],
                'dry_run': True}
    from wama.common.utils.provenance import sha256_of
    kept, missing = [], []
    for f, target in targets:
        if target.exists():
            if sha256_of(target, limite=_NO_SIZE_CAP) != f['sha256'].lower():
                return {'ok': False,
                        'error': f"{target} existe avec une AUTRE empreinte que celle épinglée "
                                 "— le retirer avant de réinstaller"}
            kept.append((f, target))
        else:
            missing.append((f, target))
    from wama.common.external_sources import proxies_for

    def provenance(f, target, action):
        return {'path': str(target), 'url': declared_file_url(f['origin']),
                'sha256': f['sha256'].lower(), 'action': action,
                **({'member': f['origin']['member']} if 'member' in f['origin'] else {})}

    done = [provenance(f, t, 'kept') for f, t in kept]
    if meter is not None:
        # Le poids attendu est celui de TOUS les fichiers déclarés : un fichier gardé est reçu.
        for f, _target in kept:
            meter.add(f['size'])
    archives = {}                         # adresse de l'archive → chemin local, tirée UNE fois
    # `token=None` (sans utilisateur : ligne de commande, tâche planifiée) = le jeton de l'INSTANCE,
    # la règle de `api_keys.download_token` — que ce pilote, qui télécharge en HTTP et non par
    # `huggingface_hub`, ne tenait pas : un dépôt à accès contrôlé répondait 401 (2026-11-13, SAM
    # Audio). `False` reste « aucun jeton » (une personne qui n'en a pas posé).
    if token is None and any(f['origin']['source'] == 'huggingface' for f, _t in missing):
        try:
            from huggingface_hub import get_token
            token = get_token() or None
        except Exception:
            token = None
    try:
        for f, target in missing:
            target.parent.mkdir(parents=True, exist_ok=True)
            origin = f['origin']
            hub = origin['source'] == 'huggingface'
            headers = {'Authorization': f'Bearer {token}'} if hub and token else None
            if 'member' in origin:
                res = _pull_archive_member(f, target, root, archives, timeout=timeout,
                                           proxies=proxies_for(origin['source']), headers=headers,
                                           meter=meter)
            else:
                res = download_asset(declared_file_url(origin), str(target), timeout=timeout,
                                     sha256=f['sha256'], proxies=proxies_for(origin['source']),
                                     headers=headers, meter=meter)
            if not res.get('ok'):
                return {'ok': False, 'error': res.get('error'), 'files': done}
            done.append(provenance(f, target, 'downloaded'))
    finally:
        for path in archives.values():
            if os.path.exists(path):
                os.remove(path)
    downloaded = [d['path'] for d in done if d['action'] == 'downloaded']
    return {'ok': True, 'path': str(root), 'files': done, 'downloaded': downloaded,
            'kept': [str(t) for _, t in kept], 'already': not downloaded,
            'verified': {'against': 'pinned', 'count': len(done)}}


def _pull_archive_member(f: dict, target: Path, root: Path, archives: dict, *, timeout: int,
                         proxies, headers, meter=None) -> dict:
    """Pose UN fichier déclaré tiré d'un membre d'archive zip (cf. l'en-tête du pilote).

    L'archive se télécharge par le geste commun (`download_asset`, son empreinte ÉPINGLÉE) sous
    le dossier de l'app, une seule fois pour tous ses membres (`archives`, que l'appelant vide).
    Le membre se lit par son NOM : sa taille déclarée est confrontée à celle de l'archive AVANT
    lecture (une archive qui annonce autre chose est refusée sans rien décompresser), puis son
    empreinte au fil du flux ; écrit dans `<cible>.part`, remplacé atomiquement. La mesure
    (`meter`) compte l'archive reçue, pas son extraction : les mêmes octets ne comptent qu'une fois."""
    import hashlib
    import zipfile

    origin = f['origin']
    url = declared_file_url(origin)
    if url not in archives:
        local = str(root / f".archive-{origin['archive_sha256'][:12].lower()}.zip")
        res = download_asset(url, local, timeout=timeout, sha256=origin['archive_sha256'],
                             proxies=proxies, headers=headers, meter=meter)
        if not res.get('ok'):
            return res
        archives[url] = local
    part = str(target) + '.part'
    try:
        with zipfile.ZipFile(archives[url]) as archive:
            info = archive.getinfo(origin['member'])
            if info.file_size != f['size']:
                return {'ok': False,
                        'error': f"{origin['member']} pèse {info.file_size} o dans l'archive, "
                                 f"{f['size']} o déclarés — membre refusé : {url}"}
            digest = hashlib.sha256()
            with archive.open(info) as src, open(part, 'wb') as out:
                for chunk in iter(lambda: src.read(1 << 20), b''):
                    out.write(chunk)
                    digest.update(chunk)
        if digest.hexdigest() != f['sha256'].lower():
            os.remove(part)
            return {'ok': False,
                    'error': f"empreinte de {origin['member']} différente de celle épinglée "
                             f"({f['sha256'][:12]}… attendu, {digest.hexdigest()[:12]}… lu) : {url}"}
        os.replace(part, target)
        return {'ok': True, 'path': str(target), 'url': url, 'sha256': digest.hexdigest()}
    except (KeyError, zipfile.BadZipFile, OSError) as e:
        if os.path.exists(part):
            os.remove(part)
        return {'ok': False, 'error': f"membre {origin['member']!r} illisible ({type(e).__name__}: "
                                      f"{e}) : {url}"}


class InstallMeter:
    """L'AVANCEMENT d'une installation : ce qui est reçu, rapporté au poids attendu (2026-11-06).

    Demande de Fabien : « vérifie qu'on a une barre de progression à l'installation d'un modèle ».
    Il n'y en avait pas : la page montrait un voile et une phrase, et seul Ollama y mettait un
    pourcentage — le Hub, GitHub, les fichiers déclarés restaient « téléchargement… » jusqu'à la
    fin. Une seule mesure pour tous les pilotes, lue là où chacun reçoit ses octets :
      • un pilote qui tient sa boucle (`download_asset` : yolo, github, files et leurs membres
        d'archive) les compte (`add`) ;
      • un pilote qui délègue à une librairie (`snapshot_download`, dont les barres par fichier ne
        se branchent pas — `tqdm_class` « n'est pas passé à chaque téléchargement ») fait mesurer
        le dossier où elle écrit, `.incomplete` compris (`measuring`) ;
      • Ollama annonce `completed`/`total` de la couche en cours (`received`).
    `expected_bytes` : le poids de la garde d'espace (`install_weight_gb`) ; inconnu, la mesure
    rend les octets reçus sans pourcentage. Le pourcentage plafonne à 99 tant que l'empreinte
    n'est pas vérifiée : 100 %, c'est la fin de l'installation, pas celle du téléchargement.
    `report(état)` reçoit `{status, pct?, done_gb, total_gb?}` — au plus une fois par
    `every_s`, et à chaque changement d'étape."""

    def __init__(self, report, expected_bytes=None, *, every_s: float = 1.0):
        self.report = report
        self.expected = int(expected_bytes) if expected_bytes else None
        self.every_s = every_s
        self.status = ''
        self.done = 0
        self._total = None              # le total d'une couche (Ollama), sinon le poids attendu
        self._last = 0.0

    def state(self) -> dict:
        total = self._total or self.expected
        out = {'status': self.status, 'done_gb': round(self.done / 1024 ** 3, 3)}
        if total:
            out['total_gb'] = round(total / 1024 ** 3, 3)
            out['pct'] = min(99, int(self.done * 100 / total))
        return out

    def _publish(self, force=False):
        import time
        now = time.monotonic()
        if force or now - self._last >= self.every_s:
            self._last = now
            self.report(self.state())

    def say(self, status: str):
        """L'étape en cours, en clair (« téléchargement org/nom… », « enregistrement… »)."""
        self.status = status
        self._publish(force=True)

    def add(self, n: int):
        """`n` octets de plus reçus (la boucle d'un pilote)."""
        self.done += n
        self._publish()

    def received(self, done: int, total: int):
        """Ce qu'une source annonce elle-même : `done` octets sur `total` (la couche Ollama)."""
        self.done, self._total = done, total
        self._publish()

    @contextmanager
    def measuring(self, path, every_s: float = 2.0):
        """Mesure `path` pendant que le bloc tourne (un fil, arrêté à la sortie du bloc) : les
        octets reçus SONT ce qu'il contient — un fichier déjà là compte, puisqu'il ne sera pas
        retiré (la librairie reprend un `.incomplete`, saute un fichier complet)."""
        import threading
        stop = threading.Event()

        def sample():
            while not stop.wait(every_s):
                self.done = tree_bytes(path)
                self._publish()

        watcher = threading.Thread(target=sample, daemon=True, name='install-meter')
        watcher.start()
        try:
            yield self
        finally:
            stop.set()
            watcher.join(timeout=every_s + 1)
            self.done = tree_bytes(path)


def download_asset(url: str, target: str, *, timeout: int = 600, min_bytes: int = 0,
                   sha256: str = '', size: int = 0, proxies=None, headers=None,
                   meter: InstallMeter = None) -> dict:
    """Télécharge UN fichier publié (asset de version GitHub…) vers `target`, sans jamais laisser
    un fichier partiel à sa place : écriture dans `<target>.part`, contrôles, puis remplacement
    atomique. Retourne {'ok': True, 'path', 'url', 'sha256'} (l'empreinte calculée au fil du
    flux — un appelant qui la MESURE n'a pas à relire le fichier) ou {'ok': False, 'error'},
    sans lever.

    Extrait de `pull_yolo_weights` le 2026-10-07 (pilote `github` : deux pilotes, un corps) —
    c'était le seul téléchargement de qualité installeur du dépôt ; les téléchargeurs écrits
    par app (enhancer, anonymizer, cam_analyzer) n'ont ni partiel ni contrôle.

    Contrôles, du plus faible au plus fort :
      • `min_bytes` : une page d'erreur HTML servie à la place du fichier pèse quelques Ko ;
      • `size` : la taille EXACTE publiée, quand la source ne publie pas d'empreinte (2026-11-05) ;
      • `sha256` : l'empreinte ÉPINGLÉE (publiée par l'API GitHub, `digest`). Un écart refuse le
        fichier : c'est la garantie qu'on installe ce qui a été jugé, pas ce que le serveur
        sert aujourd'hui.
    `proxies` : ceux de la source déclarée (`external_sources.proxies_for`) ; None = l'environnement.
    `headers` : ceux de la requête (le jeton d'un dépôt à accès contrôlé) — `requests` ne les
    renvoie pas vers un autre hôte quand le Hub redirige vers son stockage.
    `meter` : la mesure de l'installation (`InstallMeter`), qui compte chaque bloc reçu.
    """
    import hashlib

    import requests

    tmp = target + '.part'

    def fetch():
        # Une tentative repart de ZÉRO (`.part` réécrit) : ce qu'elle avait compté à la mesure est
        # rendu avant la reprise, sinon la barre compterait deux fois les mêmes octets.
        digest, counted = hashlib.sha256(), 0
        try:
            with requests.get(url, stream=True, timeout=timeout, allow_redirects=True,
                              proxies=proxies, headers=headers) as r:
                r.raise_for_status()
                with open(tmp, 'wb') as fh:
                    for chunk in r.iter_content(chunk_size=1 << 20):
                        fh.write(chunk)
                        digest.update(chunk)
                        if meter is not None:
                            meter.add(len(chunk))
                            counted += len(chunk)
        except Exception:
            if meter is not None and counted:
                meter.add(-counted)
            raise
        return digest

    try:
        digest = retrying(fetch, url.rsplit('/', 1)[-1] or url, meter)
        received = os.path.getsize(tmp)
        if received < min_bytes:
            os.remove(tmp)
            return {'ok': False,
                    'error': f"téléchargement suspect (<{min_bytes / 1e6:g} Mo) — "
                             f"poids inexistant ? {url}"}
        if size and received != size:
            os.remove(tmp)
            return {'ok': False,
                    'error': f"taille différente de celle publiée ({size} o attendus, "
                             f"{received} reçus) — fichier refusé : {url}"}
        if sha256 and digest.hexdigest() != sha256.lower():
            os.remove(tmp)
            return {'ok': False,
                    'error': f"empreinte différente de celle épinglée ({sha256[:12]}… attendu, "
                             f"{digest.hexdigest()[:12]}… reçu) — fichier refusé : {url}"}
        os.replace(tmp, target)
        return {'ok': True, 'path': target, 'url': url, 'sha256': digest.hexdigest()}
    except Exception as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return {'ok': False, 'error': f"{type(e).__name__}: {e}"}


def register_after_install():
    """
    Re-synchronise le catalogue `AIModel` pour que le modèle fraîchement installé apparaisse.
    Réutilise `full_sync` (clean=False : ne touche pas aux autres sources). Retourne le résumé.
    """
    from .model_sync import ModelSyncService
    return ModelSyncService().full_sync()


def replaced_model(cand):
    """
    (nom Ollama de l'ancien modèle, espace qu'il rendra en Go) pour un candidat successeur,
    sinon (None, 0.0).

    La prospection écrit l'origine dans `extra_info['prospect']['origin_key']` quand elle a
    identifié une famille supérieure — c'est ce lien qui rend le remplacement possible sans
    demander à l'utilisateur de désigner lui-même ce qu'il faut retirer.
    (Migré depuis views.py le 2026-08-18 : la tâche Celery d'install en a besoin autant
    que la garde d'espace de la vue.)
    """
    from ..models import AIModel
    prospect = (cand.extra_info or {}).get('prospect', {})
    origine, cible = prospect.get('origin_key'), prospect.get('cible')
    if not origine or not cible or cand.proposal_kind != 'update':
        return None, 0.0
    # Un successeur HUGGING FACE (`prospector.seed_hf_successors`, 2026-10-10) n'entraîne aucun
    # retrait : `install_candidate` l'installe par son spec, l'ancien reste en place. Compter son
    # espace comme rendu ferait passer la garde de disque sur un espace qui ne se libère pas.
    if ((prospect.get('spec') or {}).get('kind') or 'ollama') != 'ollama':
        return None, 0.0
    ancien =AIModel.objects.filter(model_key=origine, is_proposed=False).first()
    if ancien is None:
        return None, 0.0
    nom = origine.split(':', 1)[1] if ':' in origine else ancien.name
    # Garde-fou : sans `cible`, un candidat « âge seul » porte le nom du modèle EXISTANT, et la
    # séquence retirerait puis re-tirerait le même modèle — churn pur, avec la fenêtre de risque
    # d'une restauration. On ne remplace que si la cible est réellement un AUTRE modèle.
    if nom == cand.name:
        return None, 0.0
    return nom, float(ancien.disk_gb or 0)


#: Marge laissée libre sur le volume APRÈS une installation (Go). Déménagée de
#: `views.MARGE_DISQUE_GO` le 2026-09-19 : la garde d'espace est désormais partagée par la
#: vue (bouton « Installer ») et l'outil de l'AI-Assistant — un seuil ne vit qu'à UN endroit.
DISK_MARGIN_GB = 10.0


def disk_space_guard(ref: str, *, reclaim_gb: float = 0.0, force: bool = False,
                     needed_gb: float | None = None):
    """
    Refuse une installation qui saturerait le volume. Retourne None si l'installation peut
    passer, sinon le dict d'erreur à renvoyer tel quel.

    `reclaim_gb` : espace que la DÉSINSTALLATION préalable de l'ancien modèle rendra. Sans ce
    paramètre, le garde refusait un REMPLACEMENT pourtant légitime — cas réel mesuré :
    qwen3.5:35b-a3b (22,2 Go) → qwen3.6:35b (22,3 Go) sur 23,7 Go libres. Le calcul naïf
    (23,7 − 22,3 = 1,4 Go) refuse ; le calcul juste (23,7 + 22,2 − 22,3 = 23,6 Go) accepte.

    Réutilise `SystemMonitor.get_disk_info()` (brique existante, WSL-aware : elle interroge
    l'hôte Windows) — aucune mesure de stockage n'est réécrite ici. `AI-models` et
    `D:\\.ollama\\models` sont sur le MÊME volume, un seul contrôle suffit donc.

    Taille INDÉTERMINABLE = refus, pas passage en force : sur un volume déjà à 96 %, supposer
    une taille optimiste revient à remplir le disque.

    POURQUOI cette garde existe : `ollama pull` n'en a AUCUNE — il télécharge jusqu'à saturer
    le volume. Mesuré le 2026-08-04 : D: était à 96 % (23,7 Go libres) alors que `qwen3.6:35b`
    pèse 22,3 Go ; l'installation aurait laissé ~1,4 Go. Et rien n'est libéré par ailleurs —
    l'ancien modèle n'est pas supprimé et les modèles Ollama ne sont pas sauvegardés (décision
    2026-08-04, PROSPECTION_PIPELINE.md). Un disque plein ne casse pas que le téléchargement :
    il casse les journaux, les fichiers temporaires de conversion et Postgres.

    (Corps repris tel quel de `views._garde_espace_disque` le 2026-09-19 — seuls les
    identifiants passent à l'anglais : `besoin_gb` → `needed_gb`, clé `raison` → `reason`.
    Aucun consommateur JS ne lisait `raison` : le 507 ne lit que `error` et `force_possible`.)
    """
    from wama.common.services.system_monitor import SystemMonitor

    from .ollama_registry import size_gb

    # `needed_gb` fourni (candidat HF : poids `usedStorage` relevé à la prospection) →
    # pas d'interrogation du registre Ollama, qui ne connaît pas ces modèles.
    # ⚠ `is not None`, pas la vérité du nombre (mesuré le 2026-09-30, relevé par une autre
    # instance) : un dépôt de PIPELINE léger (pyannote community-1, ~27 Mo) pèse 0,0 Go une fois
    # arrondi — une taille CONNUE. `if needed_gb:` la prenait pour une absence, interrogeait le
    # registre Ollama sur une référence HuggingFace, et refusait l'installation pour « taille
    # indéterminable ». L'inconnu, lui, reste `None` (`weight_for_spec`) et reste refusé.
    if needed_gb is not None:
        needed = float(needed_gb)
    else:
        nom, _, tag = ref.partition(':')
        needed = size_gb(nom, tag or 'latest')
    disque = SystemMonitor.get_disk_info()
    if disque is None:
        return None if force else {
            'success': False, 'error': "Espace disque non mesurable — installation refusée.",
            'reason': 'disque_inconnu', 'force_possible': True}

    libre = float(disque.get('free_gb') or 0)
    if needed is None:
        return None if force else {
            'success': False,
            'error': (f"Taille de « {ref} » indéterminable (manifeste illisible) ; "
                      f"{libre:.1f} Go libres. Installation refusée par précaution."),
            'reason': 'taille_inconnue', 'free_gb': libre, 'force_possible': True}

    reste = libre + float(reclaim_gb or 0) - needed
    if reste < DISK_MARGIN_GB and not force:
        detail = (f" (après libération de {reclaim_gb:.1f} Go par l'ancien modèle)"
                  if reclaim_gb else "")
        return {
            'success': False,
            'error': (f"Espace insuffisant : « {ref} » pèse {needed:.1f} Go, il reste "
                      f"{libre:.1f} Go sur {disque.get('drive', 'le volume')}{detail} — après "
                      f"installation il ne resterait que {reste:.1f} Go "
                      f"(marge requise : {DISK_MARGIN_GB:.0f} Go)."),
            'reason': 'espace_insuffisant',
            'needed_gb': needed, 'free_gb': libre, 'reclaim_gb': round(float(reclaim_gb or 0), 1),
            'after_gb': round(reste, 1),
            'margin_gb': DISK_MARGIN_GB, 'force_possible': True}
    return None


def _choice_gap(cand, variant_ref: str, variant_file: str) -> str:
    """La raison pour laquelle le CHOIX d'installation d'un candidat ne tournerait pas ici, ''
    sinon (`prospector._runtime_gap`, lu sur l'option que la page et l'assistant ont vue). Sans
    variante, le choix est celui des poids pleins. Un choix absent des options ne se juge pas ici :
    `spec_for_choice` le refuse (`unknown_variant`)."""
    from .prospector import hub_spec, install_options
    if cand.source == 'ollama':
        if not variant_ref:
            return ''               # l'étiquette proposée : tirable, vérifié à la proposition
    # `hub_spec`, pas `spec` (2026-12-24) : après un premier choix par Ollama, `spec` dit « ollama »
    # et la demande suivante n'était plus jugée.
    elif hub_spec((cand.extra_info or {}).get('prospect') or {}).get('kind') != 'hf':
        return ''
    ref, file = variant_ref or cand.hf_repo, variant_file or None
    for option in install_options(cand, with_family=False).get('options') or []:
        if ref in (option.get('ref'), *(option.get('aliases') or ())) \
                and (option.get('file') or None) == file:
            return option.get('reason') or ''
    return ''


def _persist_variant_choice(cand, variant_ref: str, variant_file: str):
    """
    Persiste le choix de variante VALIDÉ dans le spec du candidat et rend le poids de CE
    choix en Go (None = inconnu → la garde refusera, forçable). Rend `False` si le choix
    est inconnu du candidat.

    Le choix est PERSISTÉ parce que la tâche Celery relit le candidat en base : c'est ce qui
    fait respecter la sélection de l'utilisateur de bout en bout (2026-08-27 — le juge évalue
    la faisabilité VRAM sur les variantes quantisées, mais l'installation tirait TOUJOURS les
    poids pleins du dépôt canonique ; vécu MiniMax-Music3, 54 Go inexploitables sur 24 Go).
    """
    from .prospector import hub_spec, spec_for_choice

    spec = spec_for_choice(cand, variant_ref, variant_file)
    if spec is None:
        return False
    info = dict(cand.extra_info or {})
    prospect = dict(info.get('prospect') or {})
    prospect['hub_spec'] = hub_spec(prospect)
    prospect['spec'] = spec
    prospect['chosen_variant'] = {'ref': variant_ref, 'file': variant_file}
    info['prospect'] = prospect
    cand.extra_info = info
    cand.save(update_fields=['extra_info'])
    # La garde d'espace se calcule sur le POIDS DU CHOIX, pas sur les poids pleins.
    return _choice_weight_gb(cand, variant_ref, variant_file)


def _choice_weight_gb(cand, variant_ref: str, variant_file: str):
    """Le poids en Go d'un choix de variante du candidat (None = inconnu) — celui que la garde
    d'espace compte (`_persist_variant_choice`) et que la mesure attend (`install_weight_gb`)."""
    prospect = (cand.extra_info or {}).get('prospect') or {}
    if cand.source == 'ollama':
        tag = variant_ref.partition(':')[2] or 'latest'
        return next((f['gb'] for f in prospect.get('library_tags') or []
                     if tag in (f['tag'], *(f.get('aliases') or []))), None) \
            or weight_for_spec({'kind': 'ollama', 'ref': variant_ref})
    # Un membre de la FAMILLE de l'auteur (`prospector.family_members`) se pèse comme une variante.
    variantes = {v['repo_id']: v for v in (prospect.get('family') or [])
                 + (prospect.get('quant_variants') or [])}
    if variant_file:
        # Un fichier du dépôt du candidat lui-même (dépôt GGUF) ou d'une variante.
        chosen_files = (prospect.get('own_gguf') if variant_ref == cand.hf_repo
                        else variantes.get(variant_ref, {}).get('files'))
        from .prospector import _gguf_choices
        tailles = {f['file']: f['gb'] for f in (chosen_files or [])}
        # Un GGUF découpé pèse l'ensemble de ses morceaux, pas le premier.
        tailles.update({f['file']: f['gb'] for f in _gguf_choices(chosen_files)})
        return tailles.get(variant_file) or None
    if variant_ref != cand.hf_repo:
        return (variantes.get(variant_ref) or {}).get('disk_gb') or None
    return cand.disk_gb or None


def similar_model_keys(key: str, limit: int = 3) -> list[str]:
    """Les clés du catalogue (propositions comprises) qui désignent le MÊME dépôt ou le même nom
    qu'une clé introuvable : la partie après le dernier `:` (`org/dépôt`, ou un nom), comparée au
    dépôt du Hub (`platform_ref`), à la fin de la clé et au nom. Vide quand rien ne correspond."""
    from ..models import AIModel
    tail = (key or '').rsplit(':', 1)[-1].strip()
    if not tail:
        return []
    from django.db.models import Q
    from wama.common.external_sources import hf_platform_ref
    match = (Q(platform_ref__iexact=hf_platform_ref(tail)) | Q(model_key__iendswith=f':{tail}')
             | Q(name__iexact=tail))
    near = list(AIModel.objects.filter(match).exclude(model_key=key)
                .order_by('-is_proposed', 'model_key')
                .values_list('model_key', flat=True)[:limit])
    return near or variant_owner_keys(tail)[:limit]


def variant_owner_keys(repo: str) -> list[str]:
    """Les propositions dont `repo` est une VARIANTE quantisée (`prospect.quant_variants`) — la clé
    à installer, `repo` passant en `variant_ref`. Fil n° 41 (2026-10-11) : Albert a lu une variante
    dans les options, puis l'a demandée comme une clé (`proposed:hf:<variante>`), refusée sans
    dire laquelle la portait."""
    from ..models import AIModel
    if '/' not in (repo or ''):
        return []
    rows = AIModel.objects.filter(is_proposed=True,
                                  extra_info__prospect__quant_variants__contains=[{'repo_id': repo}])
    return list(rows.order_by('model_key').values_list('model_key', flat=True))


def install_weight_gb(row):
    """Le poids en Go de ce que l'installation de `row` va TIRER, ou None — un seul calcul pour la
    garde d'espace (`request_install`) et pour la mesure de l'avancement (`InstallMeter`, dans la
    tâche), qui l'attendent tous deux (2026-11-06).

    Candidat : le poids de la variante CHOISIE (persistée par `_persist_variant_choice`, c'est elle
    que la tâche tire), sinon son relevé (`disk_gb`), sinon son descripteur. Ligne de catalogue :
    son relevé, sinon le descripteur dérivé de sa déclaration."""
    if row.is_proposed:
        prospect = (row.extra_info or {}).get('prospect') or {}
        chosen = prospect.get('chosen_variant')
        gb = (_choice_weight_gb(row, chosen.get('ref') or '', chosen.get('file') or '')
              if chosen and chosen.get('ref') else row.disk_gb)
        return gb or weight_for_spec(prospect.get('spec') or {'kind': 'ollama', 'ref': row.name})
    spec = spec_for_catalog_row(row)
    return row.disk_gb or (weight_for_spec(spec) if spec else None)


def pull_estimate(row) -> dict | None:
    """Ce que l'installation de `row` va TIRER et le verdict de LA garde d'espace — le chemin même de
    `request_install` (`install_weight_gb`, remplacement compris). None : poids illisible.

    Sorti de l'outil `get_install_options` le 2026-12-26 : la modale d'installation le dit aussi.
    Le 2026-12-05 (qwen4, Ollama), la réponse de l'outil ne portait que l'espace libre — l'assistant
    a INVENTÉ « ~20 Go » pour 34,4 Go que la garde aurait refusés."""
    try:
        weight = install_weight_gb(row)
        reclaim_gb = replaced_model(row)[1] if row.is_proposed else 0.0
    except Exception:
        logger.debug('[installer] poids de %s illisible', row.model_key, exc_info=True)
        return None
    if weight is None:
        return None
    ref = row.name if row.is_proposed else (row.hf_repo or row.name)
    guard = disk_space_guard(ref, reclaim_gb=reclaim_gb, needed_gb=weight)
    return {'ref': ref, 'disk_gb': round(float(weight), 1),
            'reclaim_gb': round(float(reclaim_gb or 0), 1),
            'passes': guard is None, **({'refusal': guard.get('error')} if guard else {})}


def request_install(model_key: str, *, force: bool = False, variant_ref: str = '',
                    variant_file: str = '', user=None, via: str = '') -> dict:
    """
    DEMANDE d'installation par CLÉ — corps unique du geste « Installer » : choix de variante,
    garde d'espace disque, idempotence, puis dispatch de la séquence longue en Celery.

    UNE SEULE ROUTE d'installation depuis l'extérieur (2026-09-19, alignement des routes) :
    la vue HTTP (bouton du model_manager) et l'outil de l'AI-Assistant appellent CE corps.
    Avant, la garde d'espace vivait dans la vue — un second appelant l'aurait donc sautée —
    et l'endpoint acceptait en plus un `spec` NU : une installation sans candidat, sans
    garde d'espace et en SYNCHRONE. `install_from_spec` reste le pilote INTERNE (appelé par
    les deux tâches Celery), il n'est plus une entrée publique.

    `model_key` : candidat de prospection (`proposed:*`) ou ligne de catalogue non téléchargée
    — c'est la même clé que porte la card, dans les deux cas. Retourne, sans jamais lever :
      {'ok': True,  'started': True,        'model_key', 'task_id'}
      {'ok': True,  'already_running': True,'model_key', 'progress'}   # un re-clic REJOINT
      {'ok': False, 'reason': 'insufficient_storage', 'blocked': {…, 'replaces': …}}
      {'ok': False, 'reason': 'not_found'|'already_downloaded'|'not_installable'
                              |'unknown_variant'|'variant_required'|'no_install_location',
       'error': …}   # variant_required : aucun choix par défaut (dépôt GGUF servi par Ollama)
    """
    from wama.common.utils.task_progress import progression_en_cours

    from ..models import AIModel
    from ..tasks import INSTALL_CACHE_PREFIX, install_catalog_task, install_proposed_task

    key = (model_key or '').strip()
    if not key:
        return {'ok': False, 'reason': 'not_found', 'error': 'model_key requis'}
    cand = AIModel.objects.filter(model_key=key, is_proposed=True).first()
    row = None if cand else AIModel.objects.filter(model_key=key, is_proposed=False).first()
    if cand is None and row is None:
        # Les clés VOISINES voyagent avec le refus : un modèle de l'assistant qui recompose la clé
        # (`reader:hf:org/dépôt` au lieu de `proposed:hf:org/dépôt`, rejeu du 2026-10-10) n'avait
        # aucun moyen de retrouver la bonne — le refus seul le laissait inventer la suivante.
        near = similar_model_keys(key)
        repo = key.rsplit(':', 1)[-1]
        owners = set(variant_owner_keys(repo)) & set(near)
        hint = (f" « {repo} » est une variante de {', '.join(sorted(owners))} : passer cette clé "
                f"en model_key, avec variant_ref={repo} et variant_file=<fichier>." if owners
                else f" Clés existantes proches : {', '.join(near)}." if near else '')
        return {'ok': False, 'reason': 'not_found',
                'error': f"Ni candidat de prospection ni modèle de catalogue : « {key} »." + hint,
                **({'similar_keys': near} if near else {})}

    # Avant tout choix : une demande répétée rejoint l'installation en cours, elle n'en change pas la
    # variante sous la tâche.
    en_cours = progression_en_cours(INSTALL_CACHE_PREFIX + key)
    if en_cours:
        return {'ok': True, 'already_running': True, 'model_key': key, 'progress': en_cours}

    replaces, reclaim_gb = None, 0.0
    if cand is not None:
        if not variant_ref:                   # refaire la demande reprend le choix déjà fait
            chosen = ((cand.extra_info or {}).get('prospect') or {}).get('chosen_variant') or {}
            variant_ref, variant_file = chosen.get('ref') or '', chosen.get('file') or variant_file
        cand_spec = ((cand.extra_info or {}).get('prospect') or {}).get('spec')
        if cand.source != 'ollama' and not cand_spec:
            return {'ok': False, 'reason': 'not_installable',
                    'error': f"Candidat sans spec d'installation (source {cand.source}) "
                             "— non installable."}
        needed_gb = cand.disk_gb or None
        if not variant_ref and cand.source != 'ollama':
            # Un candidat SANS choix par défaut (dépôt GGUF servi par Ollama, 2026-10-11) : une
            # seule option la prend d'office, plusieurs se choisissent — installer « tel quel »
            # tirait le dépôt entier par le Hub, vers un dossier que rien ne lit.
            from .prospector import install_options, needs_variant_choice, no_option_reason
            if needs_variant_choice(cand):
                offered = install_options(cand, with_family=False)
                options = offered['options']
                if not options:
                    return {'ok': False, 'reason': 'not_installable',
                            'error': no_option_reason(cand)}
                if len(options) > 1:
                    best = (options[offered['recommended']]
                            if offered.get('recommended') is not None else None)
                    advice = (f" Recommandé : variant_ref={best['ref']}"
                              + (f", variant_file={best['file']}" if best['file'] else '')
                              + '.' if best else '')
                    return {'ok': False, 'reason': 'variant_required',
                            'error': f"« {cand.name} » se choisit ({len(options)} options : "
                                     "poids pleins par le Hub, ou fichiers exécutés par Ollama) : "
                                     "lire les options (get_install_options) et passer "
                                     "variant_ref (+ variant_file pour un fichier)." + advice}
                variant_ref, variant_file = options[0]['ref'], options[0]['file']
        gap = _choice_gap(cand, variant_ref, variant_file)
        if gap:
            # Des poids que rien ne lirait ici ne s'installent pas (2026-10-29) : la page grise
            # l'option, ce refus tient la même règle pour l'assistant et toute autre entrée.
            return {'ok': False, 'reason': 'not_runnable',
                    'error': f"« {cand.name} » : ce choix ne tournerait pas sur cette machine — "
                             f"{gap}. Lire les options (get_install_options) : `recommended` "
                             "désigne celle que WAMA recommande."}
        if variant_ref:
            choisi = _persist_variant_choice(cand, variant_ref, variant_file)
            if choisi is False:
                return {'ok': False, 'reason': 'unknown_variant',
                        'error': f"Choix inconnu ({variant_ref}"
                                 f"{' / ' + variant_file if variant_file else ''}) "
                                 "— recharger les options."}
            needed_gb = choisi
        # REMPLACEMENT : l'espace du nouveau n'est disponible qu'APRÈS retrait de l'ancien —
        # on le compte donc dans la garde ; la séquence désinstallation → installation vit
        # dans `install_candidate` (décision 2026-08-04, PROSPECTION_PIPELINE.md).
        replaces, reclaim_gb = replaced_model(cand)
        # Le poids se demande au DESCRIPTEUR (2026-09-19, remarque de Fabien) : `weight_for_spec`
        # dispatche par `kind` comme `identity_for_spec`, au lieu que chaque appelant sache quelle
        # fonction de poids interroger pour SA source. Le relevé de la prospection (`disk_gb`) ou
        # le choix de variante priment quand ils existent — ils sont déjà mesurés, et pour une
        # variante quantisée c'est LE poids du choix, que le descripteur canonique ignore.
        # `needed_gb` : le poids du choix fait à l'instant (inconnu : None) ; sinon le calcul
        # partagé avec la mesure de l'avancement (`install_weight_gb`), sur le choix persisté.
        ref = cand.name
        needed = needed_gb or install_weight_gb(cand)
        task, target = install_proposed_task, cand
    else:
        # LIGNE DE CATALOGUE non téléchargée (2026-08-27) : l'app déclare l'emplacement
        # (`extra_info.install_dir`, posé par sa découverte) et le spec se dérive côté serveur.
        # Cas d'origine : musicgen-melody affichait « Not downloaded » sans qu'aucun geste ne
        # permette de le télécharger.
        if row.is_downloaded:
            # Ses poids sont là, mais il est RETIRÉ DES CHOIX (réinstallé comme DORSALE d'un autre
            # modèle, 2026-11-11) : « Installer » est le geste explicite qui l'y rend.
            if via != VIA_BACKBONE and restore_withdrawn([row.model_key], explicit=True):
                return {'ok': True, 'restored': True, 'model_key': row.model_key,
                        'note': f"« {row.name} » est rendu aux choix des applications "
                                "(ses poids étaient déjà là)."}
            return {'ok': False, 'reason': 'already_downloaded',
                    'error': f"« {row.name} » est déjà téléchargé."}
        if returns_by_proposal(row):
            # Une ligne Ollama DÉSINSTALLÉE ne se télécharge pas « au premier usage » : ce refus le
            # disait, et l'assistant l'a répété comme une installation faite (fil n° 41, 2026-10-11).
            # Un modèle Ollama revient par sa PROPOSITION (`pull_model` y passe aussi, 1A du 11/10).
            return {'ok': False, 'reason': 'no_install_location',
                    'error': f"« {row.name} » est un modèle Ollama retiré : il ne se réinstalle "
                             "pas tel quel ni au premier usage. Le réinstaller par une "
                             "PROPOSITION (search_models, puis install_model sur sa clé "
                             "proposed:…)."}
        from wama.model_manager.services.model_selector import is_cloud
        if is_cloud(row):
            # Un modèle SERVI par son fournisseur n'a rien à télécharger : le refus ci-dessous le
            # disait « téléchargé au premier usage » (relevé de `tool_usage`, 2026-11-17 :
            # `ilaas:qwen-3.8-27b` demandé à l'installation le 30/10).
            return {'ok': False, 'reason': 'remote_model',
                    'error': f"« {row.name} » est servi par son fournisseur ({row.source}) : il "
                             "ne s'installe pas, il s'appelle à distance — rien à télécharger."}
        if spec_for_catalog_row(row) is None:
            return {'ok': False, 'reason': 'no_install_location',
                    'error': "Ce modèle ne déclare pas d'emplacement d'installation "
                             "(platform_ref/install_dir) — il se téléchargera au premier usage."}
        ref = row.hf_repo or row.name
        needed = install_weight_gb(row)
        task, target = install_catalog_task, row

    garde = disk_space_guard(ref, reclaim_gb=reclaim_gb, force=force, needed_gb=needed)
    if garde is not None:
        return {'ok': False, 'reason': 'insufficient_storage',
                'blocked': dict(garde, replaces=replaces)}

    # ── SÉQUENCE LONGUE → TÂCHE CELERY (2026-08-18) ─────────────────────
    # Un pull de 18 Go dans la requête dépassait le timeout du proxy Apache : le navigateur
    # recevait une page HTML d'erreur pendant que le worker continuait en aveugle, et un
    # re-clic ouvrait une requête CONCURRENTE. Désormais : réponse immédiate + avancement
    # pollable ; un re-clic REJOINT l'installation en cours (en tête de cette fonction).
    if cand is None:
        # Réinstaller une ligne RETIRÉE DES CHOIX par sa désinstallation la leur rend : c'est le
        # geste explicite que l'exclusion attend (2026-10-29). Pas quand la route la réinstalle
        # seulement comme DORSALE d'un autre modèle (`model_readiness`, 2026-11-11) : la turbo
        # d'ACE-Step désinstallée revenait dans les choix dès qu'une génération SFT en reprenait
        # le VAE et le modèle de langage — elle reste retirée, ses poids servent l'autre.
        if via == VIA_BACKBONE:
            keep_out_of_choices([row.model_key])
        else:
            restore_withdrawn([row.model_key], explicit=True)
    # `user_id` : le téléchargement se fera avec le jeton de CETTE personne (2026-09-27,
    # `accounts.api_keys.download_token`) — la tâche relit la clé, qui ne transite jamais.
    started = dispatch_install(task, target, user_id=getattr(user, 'pk', None), via=via)
    # `install_id` : l'événement DATÉ de cette installation (`InstallEvent`), celui que la tâche
    # reprendra (`install_history.open_event`) — l'élément que suivent la ligne de l'échange de
    # l'assistant et la notification de sa fin (2026-11-06).
    from .install_history import open_event
    try:
        opened = open_event('model', target.model_key)
    except Exception:            # le journal est best-effort : il ne fait jamais échouer la demande
        logger.warning("[request_install] événement illisible pour %s", target.model_key,
                       exc_info=True)
        opened = None
    return {'ok': True, 'started': True, 'model_key': target.model_key,
            'task_id': started.id, **({'install_id': opened.pk} if opened else {})}


def dispatch_install(task, row, *, user_id=None, via=''):
    """SEUL point de dispatch des deux tâches d'installation : ouvre l'événement DATÉ du journal,
    avec sa VOIE (`install_history.queued`), puis envoie le message — SANS argument nouveau.

    ⚠ `via` ne passe jamais dans le message Celery (mesuré le 2026-09-30) : un worker resté sur
    l'ancien code le refusait (`TypeError: unexpected keyword argument`) et l'installation
    échouait. La tâche reprend l'événement par sa clé (`install_history.resumed`).
    La tâche envoyée est rattachée à l'événement (`set_task`, 2026-11-06) : si son worker meurt,
    la réconciliation commune clôt l'installation au lieu de la laisser « en cours ».

    L'installation est publiée EN COURS dès l'envoi, sous l'identifiant de la tâche (2026-11-11) :
    la garde « déjà en cours » de `request_install` ne lisait que ce que la tâche publie en
    DÉMARRANT. Pendant qu'elle attendait un worker, une tâche qui attendait la dorsale d'ACE-Step
    (`model_readiness`, un tour toutes les 30 s) en a envoyé onze, téléchargées en parallèle dans
    le même dossier — deux ont échoué sur les fichiers que les autres écrivaient."""
    from wama.common.utils.task_progress import publier_progression

    from ..tasks import INSTALL_CACHE_PREFIX, INSTALL_TTL
    from .install_history import queued, set_task
    event_id = queued('model', row.model_key, name=row.name, via=via)
    started = task.delay(row.model_key, user_id=user_id)
    task_id = getattr(started, 'id', None)
    set_task(event_id, task_id)
    if isinstance(task_id, str) and task_id:
        publier_progression(INSTALL_CACHE_PREFIX + row.model_key, task_id, 'RUNNING',
                            {'status': "en attente d'un worker…", 'done_gb': 0,
                             'name': row.name, 'install_id': event_id}, INSTALL_TTL)
    return started


def install_candidate(cand, meter=None, token=None, owner=None) -> dict:
    """
    Séquence d'installation d'un CANDIDAT de prospection Ollama — corps unique, appelé par
    la tâche Celery (`install_proposed_task`, chemin normal depuis le 2026-08-18) et
    réutilisable en synchrone. La GARDE D'ESPACE DISQUE reste chez l'appelant (`request_install`,
    partagé par la vue et l'assistant) : elle doit répondre AVANT d'engager quoi que ce soit,
    parce que le 507/forçage est un dialogue utilisateur.

    Retourne {'ok': True, 'installed': nom} ou {'ok': False, 'error': …[, 'restored',
    'replaced']}. `meter` : la mesure de l'avancement (`InstallMeter`) — étapes et octets reçus.
    `owner` : l'auteur du modèle qui naît (`install_owner`), `None` = système.
    """
    from ..models import AIModel

    # ── Candidat porteur d'un SPEC non-Ollama (génération HF…) : le driver est
    # `install_from_spec` (pull au bon dossier + sync + provenance — RÉUTILISÉ, pas
    # réécrit). Pas de séquence de remplacement ici : un SUCCESSEUR HF (`kind='update'`,
    # `seed_hf_successors`, 2026-10-10) s'installe à côté de l'ancien, qui reste en place.
    spec = (cand.extra_info or {}).get('prospect', {}).get('spec')
    if spec and spec.get('kind') and spec['kind'] != 'ollama':
        if meter:
            origin = {'github': 'GitHub', 'yolo': 'GitHub',
                      'files': 'sources déclarées'}.get(spec['kind'], 'HuggingFace')
            meter.say(f"téléchargement {spec.get('ref')} ({origin})…")
        res = install_from_spec(spec, token=token, owner=owner, meter=meter)
        if not res.get('ok'):
            return {'ok': False, 'error': res.get('error', 'installation échouée')}
        # Une MISE À JOUR installée remplace l'ancienne version partout où elle était choisie
        # (2026-10-29, `succession.py`) — l'ancienne garde ses poids, elle sort des choix.
        from .succession import installed_keys, supersede_after_install
        superseded = supersede_after_install(cand, installed_keys(res))
        installed_name = cand.name
        cand.delete()
        return {'ok': True, 'installed': installed_name, 'path': res.get('path'),
                **({'superseded': superseded} if superseded else {}),
                **({'integration': res['integration']} if res.get('integration') else {})}

    rollback = None
    remplace, _ = replaced_model(cand)
    origine_key = (cand.extra_info or {}).get('prospect', {}).get('origin_key')
    if remplace:
        # REMPLACEMENT : l'espace du nouveau n'est disponible qu'APRÈS retrait de l'ancien —
        # séquence désinstallation → installation (décision 2026-08-04, PROSPECTION_PIPELINE.md).
        if meter:
            meter.say(f"retrait de {remplace}…")
        sup = delete_ollama_model(remplace)
        if not sup.get('ok'):
            return {'ok': False,
                    'error': f"Retrait de « {remplace} » impossible : {sup.get('error')}. "
                             f"Installation annulée (l'espace n'aurait pas suffi)."}
        rollback = remplace      # à re-tirer si l'installation échoue

    # Le NOM tiré : celui du descripteur quand il en porte un (variante GGUF du Hub choisie sur un
    # candidat Hugging Face, `hf.co/<dépôt>:<quantification>` — `prospector.spec_for_choice`,
    # 2026-10-10), sinon celui du candidat Ollama, comme avant.
    pull_name = ((spec or {}).get('ref') if (spec or {}).get('kind') == 'ollama' else '') or cand.name
    res = pull_ollama_model(pull_name, progress=meter)
    if not res.get('ok') and rollback:
        # L'ancien a été retiré et le nouveau n'est pas venu : on restaure. C'est possible
        # sans sauvegarde précisément parce que `ollama pull` EST le chemin de restauration
        # (décision 2026-08-04, PROSPECTION_PIPELINE.md).
        reprise = pull_ollama_model(rollback)
        return {'ok': False,
                'error': (f"Installation de « {cand.name} » échouée : {res.get('error')}. "
                          + (f"« {rollback} » a été restauré." if reprise.get('ok')
                             else f"⚠ ÉCHEC DE LA RESTAURATION de « {rollback} » : "
                                  f"{reprise.get('error')} — à réinstaller à la main.")),
                'restored': bool(reprise.get('ok')), 'replaced': rollback}
    if not res.get('ok'):
        return {'ok': False, 'error': res.get('error', 'pull échoué')}

    # Re-synchronise pour que le modèle réel apparaisse, pose sa provenance (manifeste au
    # corpus — cette branche l'oubliait jusqu'au 2026-09-18 : aucune ligne `ollama:*` n'avait
    # de manifeste), puis retire le candidat.
    if meter:
        meter.say("enregistrement au catalogue…")
    # La TÂCHE du candidat voyage avec le descripteur (2026-09-19) : c'est `record_after_install`
    # qui la pose, avec ce qu'elle implique (modalités, entrées par défaut). Le candidat Ollama
    # la porte depuis sa découverte par RÔLE (`prospect_ollama`, `capabilities={'task': …}`) ;
    # sans ce transport, seule la branche HF (`spec.task`) en bénéficiait, et un modèle Ollama
    # installé repartait de ce que la découverte générique sait deviner de son nom.
    # `base_model` (le modèle canonique d'un GGUF du Hub, vocabulaire de la carte) n'entre que
    # s'il est connu : un candidat de la bibliothèque Ollama garde exactement son descripteur d'avant.
    base_model = (spec or {}).get('base_model') or ''
    recorded = record_provenance({'kind': 'ollama', 'ref': pull_name,
                                  **({'base_model': base_model} if base_model else {}),
                                  'task': ((spec or {}).get('task')
                                           or (cand.capabilities or {}).get('task') or '')}, {},
                                 owner=owner)

    # RÉCONCILIER LE REMPLACÉ. `register_after_install()` → `full_sync()` n'enlève rien :
    # c'est voulu (une indisponibilité passagère ne doit pas purger le catalogue), mais ici
    # la suppression était DÉLIBÉRÉE — sans ce recalage, l'ancien modèle restait
    # `is_downloaded=True, is_available=True` alors qu'Ollama ne l'avait plus, et
    # `select_model()` pouvait désigner un modèle inexistant (constaté au test réel du
    # 2026-08-04 : `ollama:qwen3.5:35b-a3b` fantôme après son remplacement par qwen3.6:35b).
    # On MARQUE au lieu de supprimer : la ligne porte l'historique (statistiques de runtime,
    # ETA appris) qu'un `delete()` détruirait. `downloaded_only=True` suffit à l'écarter
    # de la sélection.
    if remplace and origine_key:
        maj = AIModel.objects.filter(model_key=origine_key).update(
            is_downloaded=False, is_available=False, is_loaded=False)
        logger.info("[prospect_install] %s remplacé par %s — %d ligne(s) recalée(s)",
                    origine_key, cand.name, maj)
    # Et ses CHOIX suivent (2026-10-29, `succession.py`) : cards, réglages mémorisés, lots.
    from .succession import installed_keys, supersede_after_install
    superseded = supersede_after_install(cand, installed_keys(recorded))

    installed_name = pull_name
    cand.delete()
    return {'ok': True, 'installed': installed_name,
            **({'superseded': superseded} if superseded else {}),
            **({'integration': recorded['integration']} if recorded.get('integration') else {})}


def weights_dir_of(model, index: dict | None = None) -> Path | None:
    """
    Dossier des POIDS d'une ligne de catalogue installée, ou None s'il ne se désigne pas.

    Même lien que `model_sync.persist_weights` — aucune règle de plus : `local_path` (ou
    `extra_info['path']`) s'il nomme un dépôt `models--*`, sinon l'index des snapshots
    installés par dépôt (`model_locations.installed_snapshots`). C'est ce qui rend
    désinstallables les modèles d'APP, qui ne portent pas leur chemin (l'imager retrouve le
    sien dans sa propre découverte : `local_path` vide).

    Dernier recours, pour une disposition hors HuggingFace (bark : `speech/bark/suno/bark_v0`) :
    le dossier DÉCLARÉ lui-même, à condition d'être au moins un cran SOUS une famille
    (`<catégorie>/<famille>/<x>`). ⚠ Jamais une racine de catégorie ou de famille : elle porte
    d'autres modèles (`speech/qwen_asr` est déclaré par les DEUX tailles de Qwen3-ASR).

    Un chemin déclaré hors de `models_root()` est rendu tel quel : c'est la garde de
    l'appelant qui le refuse, pas ce résolveur qui le masque.
    """
    from wama.common.utils.model_locations import installed_snapshots, models_root

    declared = model.local_path or (model.extra_info or {}).get('path') or ''
    path = Path(declared) if declared else None
    if path is not None and path.name.startswith('models--'):
        return path
    repo_id = model.hf_repo.lower()
    if repo_id:
        index = installed_snapshots() if index is None else index
        if repo_id in index:
            return index[repo_id]
    if path is not None:
        try:
            relative = path.resolve().relative_to(models_root().resolve())
        except (ValueError, OSError):
            return path
        # Un DOSSIER seulement : un poids-fichier (les `.pt` YOLO de l'anonymizer) se retire par
        # son app, pas par un rm de dossier.
        if len(relative.parts) >= 3 and path.is_dir():
            return path
    return None


def _same_or_nested(a: Path, b: Path) -> bool:
    """Deux dossiers désignent-ils les mêmes fichiers (égaux, ou l'un dans l'autre) ?"""
    try:
        a, b = a.resolve(), b.resolve()
    except OSError:
        return False
    return a == b or a in b.parents or b in a.parents


def rows_depending_on(model, target: Path, index: dict | None = None) -> tuple[list, list]:
    """
    Les AUTRES lignes installées que retirer `target` toucherait — `(sharing, dependents)`.

    - `sharing` : leurs poids SONT ces fichiers. Deux lignes de catalogue sur un seul jeu de
      poids existent déjà (`ltx-…-distilled` et `…-distilled-fp8`, même dépôt : c'est la
      quantification qui les sépare). Retirer l'une retire l'autre — elles seront marquées ensemble.
    - `dependents` : leurs poids sont ailleurs, mais elles chargent CE modèle comme dorsale
      (`extra_info['base_model']` : la LoRA logo sur FLUX.1-dev). Elles restent installées,
      et deviennent inutilisables.
    """
    from wama.common.utils.model_locations import installed_snapshots

    from ..models import AIModel, EXECUTION_LOCAL

    index = installed_snapshots() if index is None else index
    repo_id = model.hf_repo.lower()
    sharing, dependents = [], []
    others = (AIModel.objects.filter(is_downloaded=True, is_proposed=False,
                                     execution=EXECUTION_LOCAL)
              .exclude(pk=model.pk).exclude(source='ollama'))
    for other in others:
        other_dir = weights_dir_of(other, index)
        if other_dir is not None and _same_or_nested(other_dir, target):
            sharing.append(other)
        elif (repo_id and str((other.extra_info or {}).get('base_model') or '').strip().lower() == repo_id
              and not other.quantized_base):
            # Une QUANTIFICATION de ce modèle n'en dépend pas : elle porte ses propres poids.
            dependents.append(other)
    return sharing, dependents


def withdraw_from_choices(rows, stamp: str, *, by: str = '', superseded_by: str = '') -> list:
    """Retire ces lignes des CHOIX des applications : `is_available=False` + `exclusion` datée,
    d'origine `by` (`WITHDRAWN_BY_UNINSTALL` par défaut, `WITHDRAWN_SUPERSEDED` pour une
    succession, qui nomme alors `superseded_by` — `models.withdrawn_q`). La ligne sort des listes et du
    tirage comme une ligne écartée par un humain (clé collante au sync), et la prochaine
    installation la LÈVE (`restore_withdrawn`) — une exclusion humaine, elle, ne se lève jamais en
    silence. Sans cela, un modèle désinstallé restait proposé dans les listes (« à télécharger »)
    et TIRÉ par l'auto — le tirage n'exige pas un modèle installé, la route le réinstalle à la
    demande : olmOCR v1, désinstallé au profit de la v2, pouvait revenir tout seul. Une ligne déjà
    écartée par un humain garde SA raison ; une exclusion posée par WAMA cède à la plus récente
    (une ligne désinstallée puis remplacée dit qu'elle est remplacée). Rend les clés retirées."""
    from ..models import WITHDRAWN_BY_UNINSTALL, WITHDRAWN_ORIGINS, AIModel
    by = by or WITHDRAWN_BY_UNINSTALL
    reason = (f"remplacé par {superseded_by} — retiré des choix des applications" if superseded_by
              else "désinstallé — retiré des choix des applications")
    withdrawn = []
    for row in rows:
        fresh = AIModel.objects.filter(pk=row.pk).first()
        if fresh is None:
            continue
        info = dict(fresh.extra_info or {})
        if (info.get('exclusion') or {}).get('by', 'human') in WITHDRAWN_ORIGINS \
                or 'exclusion' not in info:
            info['exclusion'] = {'date': stamp[:10], 'by': by, 'raison': reason,
                                 **({'superseded_by': superseded_by} if superseded_by else {})}
        AIModel.objects.filter(pk=fresh.pk).update(is_available=False, extra_info=info)
        withdrawn.append(fresh.model_key)
    return withdrawn


#: La voie d'une installation que la route demande pour servir de DORSALE à un autre modèle
#: (`model_readiness.ensure_installed`) — elle ne rend pas la ligne aux choix des applications.
VIA_BACKBONE = 'backbone'

#: Marque, dans l'`exclusion` d'une ligne retirée des choix, qu'elle n'a été réinstallée que comme
#: dorsale : la levée automatique de fin d'installation la laisse retirée.
BACKBONE_ONLY = 'backbone_only'


def keep_out_of_choices(keys) -> list:
    """Les lignes RETIRÉES DES CHOIX que la route réinstalle comme DORSALE d'un autre modèle le
    restent (`BACKBONE_ONLY`) : seule une demande explicite les rend (`restore_withdrawn(…,
    explicit=True)`). Une ligne qui n'est pas retirée n'est pas touchée. Rend les clés marquées."""
    from ..models import AIModel, withdrawn_q
    kept = []
    for row in AIModel.objects.filter(withdrawn_q(), model_key__in=list(keys or ())):
        info = dict(row.extra_info or {})
        info['exclusion'] = {**(info.get('exclusion') or {}), BACKBONE_ONLY: True}
        AIModel.objects.filter(pk=row.pk).update(extra_info=info)
        kept.append(row.model_key)
    forget_in_corpus(kept)            # le manifeste porte l'exclusion : il la suit (2026-11-11)
    return kept


def restore_withdrawn(keys, *, explicit: bool = False) -> list:
    """Rend aux choix des applications les lignes qu'une DÉSINSTALLATION en avait retirées — appelé
    quand une installation les vise (`provenance.record_after_install`, demande d'installation
    d'une ligne du catalogue). Une exclusion d'une autre origine (décision humaine) reste : la
    lever est un geste explicite. Une ligne réinstallée comme DORSALE (`BACKBONE_ONLY`) ne revient
    que par une demande `explicit` — la fin d'installation, elle, ne sait pas qui l'a demandée.
    Rend les clés rendues."""
    from ..models import AIModel, withdrawn_q
    restored = []
    for row in AIModel.objects.filter(withdrawn_q(), model_key__in=list(keys or ())):
        info = dict(row.extra_info or {})
        if (info.get('exclusion') or {}).get(BACKBONE_ONLY) and not explicit:
            continue
        info.pop('exclusion', None)
        AIModel.objects.filter(pk=row.pk).update(is_available=True, extra_info=info)
        restored.append(row.model_key)
    # Le manifeste suit la levée comme il a suivi le retrait (2026-11-11 : rendue aux choix sans
    # téléchargement, la dorsale d'ACE-Step gardait au corpus une exclusion levée en base).
    forget_in_corpus(restored, lifted=LIFTED_EXCLUSION)
    return restored


def uninstall_model(model_key: str, include_shared: bool = False, via: str = '',
                    withdraw: bool = True) -> dict:
    """
    DÉSINSTALLE un modèle du catalogue : retrait des POIDS uniquement, jamais du backend
    (léger et réutilisable — décision Fabien 2026-08-27), et recalage du catalogue dans le
    même geste. Miroir de `install_from_spec` : dispatch par nature du stockage.

      • ollama   → `DELETE /api/delete` (driver existant `delete_ollama_model`) ;
      • fichiers DÉCLARÉS (pilote `files`, 2026-10-12) → `remove_declared_files` : ces fichiers-là
                   seulement, leur dossier est partagé (enhancer) ou en porte d'autres (MuseTalk) ;
      • fichiers → suppression du dossier résolu par `weights_dir_of` (+ ses verrous `.locks`).
                   Couvre depuis le 2026-09-28 les modèles d'APP (imager, synthesizer,
                   transcriber…), qui étaient refusés faute de porter leur chemin — décision
                   de Fabien : désinstaller depuis le model_manager, comme on y installe.

    POIDS PARTAGÉS (2026-09-28) : si d'autres lignes installées vivent sur ces mêmes fichiers
    ou s'en servent de dorsale (`rows_depending_on`), le retrait est REFUSÉ en les nommant
    (`needs_confirmation`) tant que `include_shared` n'est pas donné. Une fois confirmé, les
    lignes qui partagent les fichiers sont marquées avec celle-ci ; les dépendantes, non (leurs
    poids restent), mais elles sont citées dans le résultat.

    La ligne de catalogue est MARQUÉE (`is_downloaded=False`), jamais supprimée : elle porte
    l'historique (statistiques de runtime, ETA appris, identité/licence) — même doctrine que
    le remplacement de `install_candidate`. Un modèle déclaré par une app revient d'ailleurs
    au prochain sync (non téléchargé) ; un snapshot générique reste en mémoire de catalogue.
    Son MANIFESTE, lui, quitte le corpus (`forget_in_corpus`, 2026-10-11) : l'archive est
    l'historique git, pas un dossier qui se figerait dans une forme périmée.

    `withdraw` (2026-10-29, décision de Fabien — option COCHÉE par défaut) : la ligne sort aussi
    des listes et du tirage des applications (`withdraw_from_choices`) ; sinon elle y reste,
    proposée « à télécharger » et réinstallable à la demande. La réinstallation la rend aux choix.

    Retourne {'ok': True, 'freed_gb': X, 'kind': …, 'also_marked': […], 'affected': […],
    'withdrawn': […]} ou {'ok': False, 'error': …} (+ `needs_confirmation`, `sharing`,
    `dependents`).
    """
    import shutil

    from django.utils import timezone

    from ..models import AIModel

    model = AIModel.objects.filter(model_key=model_key).first()
    if model is None:
        return {'ok': False, 'error': f"modèle inconnu du catalogue : {model_key!r}"}
    if model.is_proposed:
        return {'ok': False, 'error': "un candidat de prospection ne se désinstalle pas — "
                                      "il se rejette (bouton Rejeter)."}
    if model.execution == 'cloud':
        return {'ok': False, 'error': "un modèle distant n'a aucun poids sur cette machine — il "
                                      "disparaît de vos choix en retirant la clé d'API du profil."}
    if model.is_loaded:
        return {'ok': False, 'error': f"« {model.name} » est chargé en mémoire — "
                                      "le décharger avant de le désinstaller."}
    if not model.is_downloaded and 'uninstalled_at' in (model.extra_info or {}):
        return {'ok': False, 'error': f"« {model.name} » est déjà désinstallé."}

    freed_gb = float(model.disk_gb or 0)
    marked = [model]
    dependents = []

    if not model.is_downloaded:
        # Aucun poids, et pourtant pas la marque : une synchro l'a effacée pendant que son app le
        # déclarait encore, puis la déclaration est partie (2026-11-01, olmOCR v1 : désinstallé,
        # resynchronisé, retiré du code — son dossier n'étant plus déclaré, plus rien ne le
        # désignait). Même recalage que des poids déjà partis : la marque, rien de supprimé.
        # Déjà hors des choix, elle garde la raison qu'elle porte (« remplacé par … »).
        freed_gb, kind = 0.0, 'already_absent'
        withdraw = withdraw and model.is_available
    elif model.source == 'ollama':
        name = model.model_key.split(':', 1)[1] if ':' in model.model_key else model.name
        res = delete_ollama_model(name)
        if not res.get('ok'):
            return {'ok': False, 'error': f"retrait Ollama impossible : {res.get('error')}"}
        kind = 'ollama'
    elif (model.extra_info or {}).get('declared_files'):
        # Les fichiers que l'app DÉCLARE (pilote `files`) : retirés un à un, jamais leur dossier.
        res = remove_declared_files(model, include_shared=include_shared)
        if not res.get('ok'):
            return res
        freed_gb = res['freed_gb']
        marked += res['sharing']
        kind = 'declared_files'
    else:
        # GARDE-FOUS avant tout rm -rf : le dossier doit être SOUS la racine canonique —
        # jamais de suppression hors de `AI-models/models/`, quoi que dise la base. Le cache HF
        # PARTAGÉ (`AI-models/cache/…`, sous-dépendances de plusieurs modèles) est donc hors
        # d'atteinte même quand l'index y résout un dépôt.
        from wama.common.utils.model_locations import installed_snapshots, models_root
        index = installed_snapshots()
        declared = weights_dir_of(model, index)
        if declared is None:
            return {'ok': False,
                    'error': f"aucun dossier de poids désinstallable pour « {model.name} » : ni "
                             "snapshot HuggingFace installé, ni dossier déclaré sous une famille "
                             "(un poids-fichier se retire par son app)."}
        try:
            root = models_root().resolve()
            target = declared.resolve()
            target.relative_to(root)           # ValueError si hors racine
        except (ValueError, OSError):
            return {'ok': False, 'error': f"chemin hors de la racine des modèles : {declared}"}
        if not target.is_dir():
            # Les poids sont DÉJÀ partis : seule la ligne dit encore « téléchargé ». On la recale
            # sans rien supprimer ni annoncer d'espace rendu (2026-10-11 : deux lignes remises
            # « téléchargées » par une synchro périmée, fichiers absents, refusaient le retrait
            # par « dossier de poids introuvable » — plus rien ne pouvait les corriger).
            freed_gb, kind = 0.0, 'already_absent'
        else:
            sharing, dependents = rows_depending_on(model, target, index)
            if (sharing or dependents) and not include_shared:
                names = [m.name for m in sharing]
                users = [m.name for m in dependents]
                parts = []
                if names:
                    parts.append("ces poids sont AUSSI ceux de : " + ', '.join(names)
                                 + " — ils seront désinstallés ensemble")
                if users:
                    # Ils TOURNENT encore (2026-11-11) : leur prochaine tâche réinstalle la dorsale
                    # par la route (`model_readiness`), sans la rendre aux choix. Garder les poids
                    # et retirer seulement ce modèle des choix, c'est la SUCCESSION.
                    parts.append("s'en servent comme modèle de base : " + ', '.join(users)
                                 + " — ils resteront installés, et leur prochaine tâche "
                                   "retéléchargera ces poids (sans remettre ce modèle dans les "
                                   "choix). Pour le retirer des choix SANS supprimer ses poids : "
                                   "le remplacer par l'un d'eux (succession, `supersede_model`)")
                return {'ok': False, 'needs_confirmation': True, 'sharing': names,
                        'dependents': users, 'error': ' ; '.join(parts) + '.'}
            loaded = [m.name for m in sharing if m.is_loaded]
            if loaded:
                return {'ok': False, 'error': f"« {', '.join(loaded)} » partage ces poids et est "
                                              "chargé en mémoire — le décharger d'abord."}
            marked += sharing

            # Mesuré sur le dossier plutôt que lu dans `disk_gb`, que les modèles d'app laissent à
            # 0 — liens exclus (`tree_bytes`), sans quoi l'espace annoncé est le DOUBLE du réel.
            freed_gb = tree_bytes(target) / (1024 ** 3) or freed_gb
            shutil.rmtree(target)
            locks = target.parent / '.locks' / target.name
            if locks.is_dir():
                shutil.rmtree(locks, ignore_errors=True)
            kind = 'hf_snapshot' if target.name.startswith('models--') else 'weights_dir'
            # Le dossier de cache qu'une installation du Hub a créé POUR CE SEUL modèle (un
            # candidat : `models/llm/Qwen2.5-7B-Instruct/`) restait vide, son `.locks` aussi
            # (mesuré le 2026-10-23). Retirés s'ils sont VIDES — `rmdir`, jamais la catégorie : une
            # famille partagée garde ses autres modèles. Un dossier de poids DÉCLARÉ (bark) laisse
            # son parent tel quel : c'est l'app qui a posé ce rangement.
            if kind == 'hf_snapshot':
                family = target.parent
                for folder in (family / '.locks', family):
                    try:
                        where = folder.resolve()
                        if where != root and where.parent != root:
                            folder.rmdir()
                    except OSError:
                        pass                   # non vide, ou déjà absent : on le laisse

    # Recalage IMMÉDIAT du catalogue (le sync ne re-mesure ces lignes qu'à sa prochaine
    # passe, et un snapshot générique disparu n'est simplement plus re-découvert).
    stamp = timezone.now().isoformat()
    for row in marked:
        info = dict(row.extra_info or {})
        info['uninstalled_at'] = stamp
        AIModel.objects.filter(pk=row.pk).update(
            is_downloaded=False, is_loaded=False, extra_info=info)
    withdrawn = withdraw_from_choices(marked, stamp) if withdraw else []
    logger.info("[uninstall] %s (%s) — %.1f Go rendus%s%s", model_key, kind, freed_gb,
                f" ; aussi marqués : {[m.model_key for m in marked[1:]]}" if len(marked) > 1 else '',
                f" ; retirés des choix : {withdrawn}" if withdrawn else '')
    result = {'ok': True, 'freed_gb': round(freed_gb, 1), 'kind': kind, 'name': model.name,
              'also_marked': [m.name for m in marked[1:]],
              'affected': [m.name for m in dependents], 'withdrawn': withdrawn}
    # Journal DATÉ (calendrier, couche « Installations ») — seul un retrait EFFECTUÉ s'y inscrit.
    from .install_history import record
    record('model', model_key, name=model.name, action='uninstall', via=via, result=result)
    forget_in_corpus([m.model_key for m in marked])
    return result


#: Ce que lève une ligne rendue aux choix : son exclusion quitte le manifeste, ce n'est pas une perte.
LIFTED_EXCLUSION = ('body.extra_info.exclusion',)


def forget_in_corpus(model_keys, lifted: tuple = ()) -> None:
    """Le corpus de manifestes SUIT la désinstallation, comme il suit l'installation
    (`provenance` y écrit le manifeste) : le même `manifest_export` à la clé retire le fichier
    d'un modèle désinstallé (`_gone_model_keys`, 2026-10-11). Jamais bloquant : le retrait des
    poids est fait, un corpus en retard se rattrape au prochain export complet.

    Par la porte commune du corpus (`common/manifests/corpus.follow`), que le runner de tests
    coupe : une base de test désinstalle des clés qui existent au vrai corpus
    (`synthesizer:bark`), et ce geste effacerait un fichier versionné."""
    from wama.common.manifests.corpus import follow
    for key in model_keys:
        try:
            follow(key, kind='model', lifted=lifted)
        except Exception as e:
            logger.warning("[uninstall] corpus non suivi pour %s : %s", key, e)


def returns_by_proposal(model) -> bool:
    """Cette ligne ABSENTE ne revient-elle que par sa PROPOSITION ? — une ligne Ollama retirée, que
    `spec_for_catalog_row` ne sait pas réinstaller telle quelle (décision du 2026-10-11, fil n° 41 :
    elle revient par `search_models` puis `install_model` sur sa clé `proposed:…`). Lue par
    `request_install` pour son refus et par la préparation d'une TÂCHE (`model_readiness`), qui
    échoue alors en le disant au lieu d'annoncer un téléchargement qui n'aura pas lieu
    (2026-12-13 : un modèle de langage désigné sur une card, retiré depuis)."""
    return model.source == 'ollama' and spec_for_catalog_row(model) is None


def spec_for_catalog_row(model) -> dict | None:
    """
    Spec d'installation DÉRIVÉ d'une ligne de catalogue non téléchargée — le geste « Installer »
    des modèles d'app (2026-08-27, cas musicgen-melody : affiché « Not downloaded » sans aucun
    bouton ; l'affichage est voulu — découvrabilité —, le geste manquait).

    Conditions : un dépôt du Hub (`platform_ref`, la référence à tirer) ET un
    `extra_info['install_dir']` déclaré
    par la DÉCOUVERTE de l'app (le registre ne connaît pas ses producteurs : c'est l'app qui
    dit où ses poids vivent). `category`/`family` se dérivent du chemin relatif à la racine
    canonique. La `composition` déclarée voyage dans le spec (jeu cohérent). Deux autres formes :
    les fichiers que l'app déclare (`declared_files`, pilote `files`) et un poids YOLO officiel
    (son origine `github:ultralytics/assets`, pilote `yolo` — 2026-11-06). None si la ligne
    n'est pas installable ainsi — l'appelant le DIT, il n'invente pas d'emplacement.
    """
    from wama.common.utils.model_locations import models_root

    repo_id = model.hf_repo
    install_dir = ((model.extra_info or {}).get('install_dir') or '').strip()
    if not install_dir and repo_id:
        # Un snapshot GÉNÉRIQUE du Hub (installé par la prospection : aucune app ne le déclare) n'a
        # pas d'`install_dir` — son dossier de FAMILLE est le parent de celui de ses poids
        # (`<catégorie>/<famille>/models--org--nom`), que la ligne garde désinstallée. Mesuré le
        # 2026-11-11 : la turbo d'ACE-Step désinstallée, la génération SFT n'a pu réinstaller sa
        # dorsale (« poids absents, annonce faite ») — aucune ligne venue de la prospection ne se
        # réinstallait depuis le catalogue, ni par une tâche, ni par « Installer ».
        own = (model.extra_info or {}).get('path') or model.local_path or ''
        if own and Path(own).name == 'models--' + repo_id.replace('/', '--'):
            install_dir = str(Path(own).parent)
    # Les fichiers que l'app DÉCLARE, chacun avec son origine (pilote `files`, 2026-10-11 ;
    # CodeFormer depuis le 10/10) : ils priment sur le `platform_ref`, qui peut nommer un dépôt sans
    # rapport avec les poids réellement lus — ou n'en nommer qu'un parmi plusieurs (MuseTalk).
    declared = (model.extra_info or {}).get('declared_files')
    if declared and install_dir:
        try:
            Path(install_dir).resolve().relative_to(models_root().resolve())
        except (ValueError, OSError):
            return None                  # hors racine canonique : pas installable d'ici
        return {'kind': 'files', 'ref': model.model_key, 'files': list(declared),
                'target_dir': install_dir,
                'note': f"installation explicite depuis le catalogue ({model.model_key})"}
    # Un poids YOLO OFFICIEL (2026-11-06) : la ligne porte l'origine que la route pose elle-même
    # sur ce que le pilote `yolo` installe (`provenance.identity_for_spec`) — la lecture inverse,
    # au même spec que la proposition d'un poids nommé (`prospector.seed_yolo_candidate`). Le
    # pilote range le fichier à sa place (`vision/yolo/<tâche>/`) et refuse un nom qui n'en est
    # pas un. Sans elle, une ligne de l'anonymizer absente n'avait aucun geste « Installer », et
    # son premier usage la retéléchargeait hors de la route.
    from .provenance import identity_for_spec
    base = (model.name or '')[:-3] if (model.name or '').endswith('.pt') else ''
    yolo = {'kind': 'yolo', 'ref': base, 'task': yolo_task_of(base),
            'note': f"installation explicite depuis le catalogue ({model.model_key})"}
    if base and model.platform_ref and \
            model.platform_ref == (identity_for_spec(yolo) or {}).get('platform_ref'):
        return yolo
    if not repo_id or not install_dir:
        return None
    try:
        rel = Path(install_dir).resolve().relative_to(models_root().resolve())
    except (ValueError, OSError):
        return None                      # hors racine canonique : pas installable d'ici
    parts = rel.parts
    if not parts:
        return None
    spec = {
        'kind': 'hf', 'ref': repo_id,
        'category': parts[0],
        **({'family': parts[1]} if len(parts) > 1 else {}),
        'note': f"installation explicite depuis le catalogue ({model.model_key})",
    }
    if getattr(model, 'composition', None):
        spec['composition'] = model.composition
    return spec


#: Fichiers de bord tirés avec tout jeu de composants (config/tokenizer/licence — légers) : ce que
#: les chargeurs lisent à côté des poids. ⚠ Complété le 2026-11-07, MESURÉ sur les 37 anatomies
#: tirées du Hub : une réinstallation par anatomie laissait le code distant (`configuration_*.py`,
#: `modeling_*.py` qu'un `config.json` nomme par `auto_map` — Audio8, SheetSage2, le DiT d'ACE-Step
#: chargé en `trust_remote_code`), le vocabulaire sentencepiece (`spiece.model` des trois MusicGen
#: et de Supra2), les gabarits de chat (`chat_template.jinja` de Higgs, Qwen-Image-Edit) et les
#: vocabulaires `*.tiktoken`. Le reste de ce qu'elle laisse (images, échantillons, `.gitattributes`,
#: exports flax/openvino) n'est lu par aucun chargeur.
_PATTERNS_DE_BORD = ['*.json', '*.txt', 'tokenizer*', '*.md', '*.py', '*.model', '*.tiktoken',
                     '*.jinja']


def patterns_from_composition(composition) -> list | None:
    """
    `allow_patterns` DÉRIVÉS d'une `composition` déclarée (manifeste `model`,
    `body.composition.components`), ou None si rien n'est déclaré (→ dépôt entier, cas
    général mono-modèle). C'est la moitié « installation » du contrat : le manifeste déclare
    l'anatomie UNE fois, l'installation tire le jeu COHÉRENT — jamais le dépôt entier d'un
    repack multi-quantisations, jamais un composant isolé qui ne serait pas un modèle.
    """
    comps = (composition or {}).get('components') or []
    patterns = [c['pattern'] for c in comps if isinstance(c, dict) and c.get('pattern')]
    return patterns + _PATTERNS_DE_BORD if patterns else None


def install_owner(user_id):
    """À qui revient un modèle que l'installation fait NAÎTRE (`ROADMAP §29` étape 3, décision de
    Fabien du 2026-10-18) — `None` = système.

    Un administrateur qui installe fait déjà le geste de promotion (c'est lui qui valide) : son
    modèle est système, comme celui d'une installation sans compte (ligne de commande, prérequis
    d'une app). Un autre compte — un développeur, seul autre profil autorisé à installer
    (`can_manage_registries`) — garde le modèle qu'il fait naître : privé, jusqu'à sa promotion.
    ⚠ Une ligne qui existait déjà (modèle déclaré par une app, réinstallation) ne change jamais
    de main : seule une ligne APPARUE prend un auteur (`provenance.record_after_install`)."""
    if not user_id:
        return None
    from django.contrib.auth import get_user_model
    from wama.accounts.permissions import is_admin_tier
    user = get_user_model().objects.filter(pk=user_id).first()
    if user is None or is_admin_tier(user):
        return None
    return user


def install_from_spec(spec: dict, token=None, owner=None, meter=None) -> dict:
    """
    Point d'entrée UNIQUE d'installation — DESCRIPTEUR déclaratif au lieu de mécanismes
    hardcodés par type. Le spec peut être construit par l'UI, par la prospection, ou par
    l'ASSISTANT IA (pipeline cible : besoin utilisateur → modèle → librairie → app →
    install ; voir PROSPECTION_PIPELINE.md). Les `pull_*` existants deviennent les
    drivers derrière ce dispatcher.

    spec = {
      'kind': 'ollama' | 'hf' | 'yolo' | 'github' | 'files',   # driver d'installation
      'ref':  'bge-m3' | 'org/model' | 'yolo26s-seg' | 'owner/repo:tag' | '<clé d'app>',
      'asset': 'x.onnx', 'sha256': '…',        # github : fichier de la version + empreinte
                                               #   épinglée (`github_spec_error`)
      'files': [{path, size, sha256, origin}],  # files : fichiers déclarés par l'app, chacun
      'target_dir': '…',                       #   avec son origine (`declared_files_error`)
      'category': 'diffusion' | 'speech' | …,  # hf : catégorie de dossier (model_locations)
      'family': 'qwen-image',                  # hf : sous-dossier famille (optionnel)
      'allow_patterns': ['*.safetensors'],     # hf : restreindre les fichiers (optionnel)
      'composition': {'components': […]},      # hf : anatomie déclarée (manifeste model) —
                                               #   allow_patterns DÉRIVÉS des patterns de
                                               #   composants si non fournis explicitement
      'pip_dependencies': ['lib>=x'],          # optionnel — VALIDATION HUMAINE OBLIGATOIRE
      'human_validated': True,                 # requis si pip_dependencies non vide
      'note': 'pourquoi ce modèle',            # traçabilité (journalisée)
    }
    Retourne {'ok': bool, …} (mêmes clés que les drivers, + 'pip' si dépendances).
    `token` : jeton du téléchargement HF (`accounts.api_keys.download_token`), hors du spec À
    DESSEIN — un spec est déclaratif et circule (prospection, assistant) ; un secret, jamais.
    `owner` : l'auteur des lignes que l'installation fait naître (`install_owner`), hors du spec
    pour la même raison — `None` = système.
    `meter` : la mesure de l'avancement (`InstallMeter`), passée au pilote qui reçoit les octets.
    """
    spec = spec or {}
    kind = spec.get('kind')
    ref = (spec.get('ref') or '').strip()
    if not ref:
        return {'ok': False, 'error': 'spec.ref requis'}
    deps = [d for d in (spec.get('pip_dependencies') or []) if d]
    # ⚠ Installer des paquets = surface de risque (cf. pip_install_packages) : le spec
    # doit porter la preuve d'une validation humaine explicite, jamais d'auto.
    if deps and not spec.get('human_validated'):
        return {'ok': False,
                'error': "pip_dependencies exige une validation humaine explicite "
                         "(spec.human_validated=true)"}
    if spec.get('note'):
        logger.info("install_from_spec %s:%s — %s", kind, ref, spec['note'])

    if kind == 'ollama':
        res = pull_ollama_model(ref, progress=meter)
    elif kind == 'yolo':
        res = pull_yolo_weights(ref, meter=meter)
    elif kind == 'github':
        res = pull_github_asset(spec, meter=meter)
    elif kind == 'files':
        res = pull_declared_files(spec, token=token, meter=meter)
    elif kind == 'hf':
        if not spec.get('category'):
            return {'ok': False, 'error': "spec.category requis pour kind='hf'"}
        refused = _incomplete_anatomy(spec, token)
        if refused:
            return refused
        res = pull_hf_model(ref, spec['category'], spec.get('family'),
                            allow_patterns=(spec.get('allow_patterns')
                                            or patterns_from_composition(spec.get('composition'))),
                            token=token, meter=meter)
    else:
        return {'ok': False,
                'error': f"spec.kind inconnu: {kind!r} (ollama|hf|yolo|github|files)"}

    if res.get('ok') and deps:
        res['pip'] = pip_install_packages(deps)
        if not res['pip'].get('ok'):
            res['ok'] = False
            res['error'] = "modèle téléchargé mais dépendances pip en échec (voir 'pip')"
    if res.get('ok'):
        record_provenance(spec, res, owner=owner)
    return res


def _incomplete_anatomy(spec: dict, token=None):
    """Le refus d'installer un dépôt du Hub par une anatomie INCOMPLÈTE, ou None.

    L'anatomie DEVIENT ce qu'on tire (`patterns_from_composition`) : un composant oublié est un
    fichier absent du disque, que le moteur irait chercher seul au premier usage (le cas d'ACE-Step,
    2026-11-06). La confrontation se fait AVANT le téléchargement, sur les fichiers que le Hub publie
    — le même relevé que la vérification d'empreinte (`hub_files`), avec le jeton de la personne.
    Des motifs explicites (`allow_patterns`, une variante choisie) ne sont pas une anatomie : rien à
    confronter. Un Hub muet refuse, comme la vérification d'empreinte qui suit."""
    composition = spec.get('composition') or {}
    if spec.get('allow_patterns') or not patterns_from_composition(composition):
        return None
    from .prospector import hub_files
    published = hub_files(spec['ref'], token=token)
    if published is None:
        return {'ok': False, 'reason': 'anatomy',
                'error': f"fichiers de {spec['ref']} illisibles sur le Hub : l'anatomie déclarée ne "
                         "peut pas être confrontée au dépôt — installation refusée, réessayer"}
    gaps = anatomy_gaps([(s.rfilename, s.size or 0) for s in published], composition)
    problem = anatomy_error(gaps)
    return {'ok': False, 'reason': 'anatomy', 'error': problem, 'anatomy': gaps} if problem else None


def record_provenance(spec: dict, res: dict, owner=None) -> dict:
    """Après un téléchargement réussi : sync du catalogue, puis provenance des lignes apparues.

    Le sync ne pose QUE les faits de découverte (chemin, format, classes, taille) : il ne sait
    rien de la licence ni de l'auteur. Sans la provenance, un modèle ajouté par URL depuis
    l'assistant arrivait au catalogue aussi anonyme que ceux trouvés par scan disque — et le
    corpus déclaratif n'en portait aucune trace. `added_keys` vient du sync lui-même : c'est
    LUI qui sait ce qu'il vient de créer.

    Corps UNIQUE des deux chemins d'installation (`install_from_spec` et la branche Ollama de
    `install_candidate`, 2026-09-18). Best-effort des deux côtés : une provenance manquée
    (réseau, dépôt privé) ne doit jamais faire échouer une installation qui, elle, a réussi.
    Écrit `res['provenance']` et le rend. `owner` : l'auteur des lignes apparues (`install_owner`).
    """
    sync = None
    try:
        sync = register_after_install()
    except Exception:
        logger.warning("register_after_install a échoué (le sync périodique rattrapera)",
                       exc_info=True)
    if sync is None:
        return res
    try:
        from .provenance import record_after_install
        res['provenance'] = record_after_install(spec, getattr(sync, 'added_keys', None) or [],
                                                 owner=owner)
    except Exception as e:
        logger.warning("provenance non enregistrée après installation : %s", e, exc_info=True)
        res['provenance'] = {'erreur': f"{type(e).__name__}: {e}"}
    queue_benchmarks(res, getattr(sync, 'added_keys', None) or [])
    # La mesure INTERNE (2026-12-19, `WAMA_QUALITE §10.13`) : le modèle installé ENTRE dans les lots
    # et bancs déjà passés de sa tâche — seul son passage se paie, il y gagne sa note et sa vitesse.
    from .model_evaluation import queue_enrollment
    from .succession import installed_keys
    reached = installed_keys(res) or getattr(sync, 'added_keys', None) or []
    res['measures_queued'] = queue_enrollment(reached)
    steps = integration_steps(reached)
    if steps:
        res['integration'] = steps
    return res


def integration_steps(keys) -> list:
    """Ce qui reste à faire pour que chaque modèle installé SERVE, dit à qui l'a installé
    (2026-11-17) — l'étape que rend `tool_api.plan_model_integration`, la seule qui la dise.

    Vécu : `fluid-speech-pro` s'est installé « terminé », sans moteur qui l'exécute ; rien ne le
    disait, ni la notification ni la page — on l'apprenait en le cherchant dans le transcriber.
    L'étape suivante n'était dite qu'après un « Valider » (`views._integration_next_step`). Un
    modèle pour lequel aucun geste n'est dû ne rend rien ; `usable` dit s'il sert déjà (un essai à
    rejouer est dû, le modèle sert). Best-effort : une lecture manquée ne fait jamais échouer
    une installation réussie."""
    out = []
    try:
        from wama.tool_api import plan_model_integration
        for key in dict.fromkeys(k for k in keys or () if k):
            plan = plan_model_integration(None, key)
            if plan.get('human_gesture'):
                out.append({'model': plan.get('model') or key, 'next_step': plan.get('next_step'),
                            'human_gesture': plan['human_gesture'],
                            # Sert-il déjà ? Un essai à rejouer est dû sans que le modèle soit
                            # inutilisable (`plan['usable']`).
                            'usable': bool(plan.get('usable')),
                            # Toute la suite, pas la seule prochaine étape (2026-12-02).
                            'remaining': plan.get('remaining') or []})
    except Exception:
        logger.warning("étape d'intégration illisible après installation", exc_info=True)
    return out


def queue_benchmarks(res: dict, appeared_keys) -> None:
    """Met en file le BANC TIERS des modèles qu'on vient d'installer (2026-10-10).

    Avant, un modèle installé n'avait de banc qu'à la synchro COMPLÈTE suivante — au bouton
    « Mesurer la performance », ou après une prospection —, donc souvent jamais : son a priori
    restait vide et le tirage le classait mal. Les lignes visées sont celles qui ont reçu leur
    identité (c'est d'elle que dépend l'appariement : `platform_ref`, `base_model`), sinon ce que le
    sync a créé. Asynchrone (file `default`, purement réseau) et lu sur le cache des sources
    (`cache='read'`) : une installation n'attend pas les leaderboards, et ne vide pas un quota.
    Best-effort, comme la provenance : un banc manqué ne fait jamais échouer une installation."""
    provenance = res.get('provenance') if isinstance(res.get('provenance'), dict) else {}
    keys = [p['model'] for p in (provenance.get('models') or [])
            if isinstance(p, dict) and p.get('model')] or list(appeared_keys or ())
    if not keys:
        return
    try:
        from ..tasks import sync_benchmarks_task
        sync_benchmarks_task.delay(keys=keys, cache='read')
        res['benchmarks_queued'] = keys
    except Exception as e:
        logger.warning("banc tiers non mis en file après installation : %s", e, exc_info=True)


#: Verrous d'installation pip (ROADMAP §16.7, transposés d'Hermes — câblés le 2026-08-31,
#: ils n'étaient jusque-là que doctrine) : PyPI par NOM seul (extras tolérés), PIN EXACT
#: `==` obligatoire — URL, `git+`, `file:`, options (`--index-url`, `-e`), chemins et
#: contraintes lâches (`>=`) sont refusés AVANT de toucher pip. L'allowlist par librairie
#: est `Library.is_allowed` (décision humaine, jamais posée par une projection) ; le kill
#: switch coupe tout sans redéploiement.
_PIP_SPEC_RE = re.compile(
    r'^[A-Za-z0-9]([A-Za-z0-9._-]*[A-Za-z0-9])?'   # nom de distribution (PEP 508)
    r'(\[[A-Za-z0-9._,-]+\])?'                      # extras optionnels
    r'==[A-Za-z0-9.!+]+$'                           # pin exact (PEP 440)
)
PIP_KILL_SWITCH_ENV = 'WAMA_PIP_KILL_SWITCH'


def pip_spec_error(spec: str):
    """Motif de refus d'un spécificateur pip, ou None s'il passe les verrous syntaxiques."""
    s = (spec or '').strip()
    if not s:
        return "spécificateur vide"
    if not _PIP_SPEC_RE.match(s):
        return (f"spécificateur refusé : {s!r} — forme exigée « nom==version » "
                "(PyPI par nom seul, pin exact ; pas d'URL, git+, option ni contrainte lâche)")
    return None


# ── CONTRAINTES d'installation : ce que l'installation ne doit PAS déplacer ──────────────
#
# POURQUOI (2026-09-15, installation du SDK `mcp`) : la simulation de `mcp==1.30.0` voulait
# monter `starlette` 0.46.2 → 1.6.0 (via `sse-starlette`), alors que `fastapi` 0.115 exige
# `starlette<0.47` — et `fastapi` porte `gradio`, `vibevoice`, `inference`.
# Épingler `starlette==0.46.2` suffit : pip retient alors `sse-starlette` 3.0.3, sans autre
# effet. Mais ce pin n'avait AUCUN chemin : la route n'acceptait qu'UN spécificateur, et le
# champ `constraints` du manifeste — projeté au registre — n'était lu par personne.
#
# Les contraintes passent les MÊMES verrous qu'un spécificateur (nom PyPI, pin exact) et sont
# données à pip par `-c` : une contrainte n'INSTALLE rien, elle borne ce que la résolution a
# le droit de choisir. C'est la forme exacte de « le venv est la référence ».

def pip_constraint_errors(constraints) -> list:
    """Motifs de refus des contraintes pip — mêmes verrous qu'un spécificateur."""
    return [e for e in (pip_spec_error(c) for c in (constraints or [])) if e]


def _write_constraints_file(constraints):
    """Chemin d'un fichier de contraintes temporaire pour `pip -c`, ou None sans contrainte.
    L'appelant le supprime (`_remove_file`)."""
    pins = [c.strip() for c in (constraints or []) if c and c.strip()]
    if not pins:
        return None
    import tempfile
    fd, path = tempfile.mkstemp(prefix='wama-pip-constraints-', suffix='.txt')
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write('\n'.join(pins) + '\n')
    return path


def _remove_file(path) -> None:
    if path:
        try:
            os.unlink(path)
        except OSError:
            pass


def pip_install_packages(packages, timeout: int = 1800, no_deps: bool = False,
                         constraints=None, environment: str = '', origin=None,
                         reinstall: bool = False, build_isolation: bool = True, build_env=None) -> dict:
    """
    Installe des paquets pip dans l'ENVIRONNEMENT `environment` (celui de référence par défaut —
    multi-venv, 2026-12-06) — pour rendre un backend disponible quand un nouveau modèle exige de
    nouvelles libs (jonction avec le contrat BaseModelBackend).

    ⚠️ Installer des paquets arbitraires est une surface de risque → à déclencher sur VALIDATION
    HUMAINE uniquement, jamais en auto — et depuis le 2026-08-31 les verrous syntaxiques
    (`pip_spec_error` : pin exact, PyPI par nom) + kill switch s'appliquent à TOUS les
    appelants. Retourne {ok, installed, written, simulation, environment, error}.

    `origin` : l'ORIGINE FIGÉE déclarée du paquet (`library_origin_error`, un seul spécificateur) ;
    `reinstall` : le réécrire à la même version, seul (`--force-reinstall --no-deps`), RECONSTRUIT
    sans le cache de pip (`--no-cache-dir`) — une installation d'une autre origine que celle
    déclarée (`origin_mismatch`), ou une réinstallation demandée. Le cache de roues de pip garde ce
    qu'il a construit un jour d'une source, contre la numpy de ce jour-là : mesuré le 2026-12-09,
    xtcocotools réinstallée depuis PyPI a repris une roue construite contre numpy 1 et a cassé sous
    numpy 2.3.5 (`library_index.distribution_extensions`). `build_isolation=False` : la source se
    construit contre l'environnement (`--no-build-isolation`, `constraints.build_isolation` déclaré).
    `build_env` : les variables que sa construction lit (`library_build_env`).
    """
    pkgs = [p for p in (packages or []) if p]
    if not pkgs:
        return {'ok': True, 'installed': []}
    if os.environ.get(PIP_KILL_SWITCH_ENV):
        return {'ok': False, 'installed': [],
                'error': f"installations pip désactivées ({PIP_KILL_SWITCH_ENV} posé)"}
    refus = [e for e in (pip_spec_error(p) for p in pkgs) if e] + pip_constraint_errors(constraints)
    origin_error = library_origin_error(origin)
    if origin_error:
        refus.append(f"origine refusée : {origin_error}")
    if (origin or reinstall) and len(pkgs) != 1:
        refus.append("une origine déclarée ou une réinstallation vaut pour UN spécificateur")
    if refus:
        return {'ok': False, 'installed': [], 'error': ' ; '.join(refus)}
    # L'ENVIRONNEMENT où pip écrit (multi-venv, 2026-12-06) : nommé, celui de référence par défaut —
    # jamais « le venv du processus » sans le dire (un processus Windows écrivait venv_win).
    from wama.common.utils.service_supervision import environment_action_refusal
    environment = _environment(environment)
    refusal = environment_action_refusal(environment)
    if refusal:
        return {'ok': False, 'installed': [], 'error': refusal, 'environment': environment}
    from .environment_builder import environment_written
    with environment_written(environment) as busy:
        if busy:
            return {'ok': False, 'installed': [], 'error': busy, 'environment': environment}
        return _simulate_then_install(pkgs, environment, timeout=timeout, no_deps=no_deps,
                                      constraints=constraints, origin=origin, reinstall=reinstall,
                                      build_isolation=build_isolation, build_env=build_env)


def _simulate_then_install(pkgs, environment, *, timeout, no_deps, constraints, origin, reinstall,
                           build_isolation, build_env=None) -> dict:
    """La fin de `pip_install_packages`, sous le verrou d'écriture d'un environnement à part."""
    # LA GARDE DU VENV (2026-12-02) : simuler ce que l'installation ENTRAÎNERAIT, et refuser ce qui
    # déplacerait un paquet déjà installé. La simulation existait (`simuler_installation`, 09/07)
    # mais ne tournait que pour un PLAN : l'installation réelle allait droit à pip. Vécu ce jour —
    # `inworld-voice-isolation` (qui exige `torch>=2.1`) a fait « satisfaire » l'épingle de torch
    # en ramenant `nvidia-nccl-cu12` de 2.30.4 à 2.27.5, et `libnccl.so.2`, réécrit sous seize
    # processus qui le tenaient en mémoire, a cassé `import torch` dans tout processus neuf.
    # Posée dans l'EXÉCUTEUR : tout appelant y passe (`install_library`, et ses jumeaux à venir).
    # Et, rien ne bougeant, ce que l'état qui en RÉSULTERAIT romprait (2026-12-08, accord de Fabien) :
    # sous `--no-deps` pip ne résout pas ce que la version exige, et jamais il ne relit ce que les
    # distributions déjà là exigent d'elle — la même lecture que le verdict d'une mise à jour.
    simulations, measured = {}, None
    for spec in pkgs:
        simulation = simuler_installation(spec, constraints=constraints, no_deps=no_deps,
                                          environment=environment, origin=origin,
                                          reinstall=reinstall, build_isolation=build_isolation,
                                          build_env=build_env)
        simulations[spec] = simulation
        refusal = moved_refusal(simulation, spec)
        if refusal:
            return {'ok': False, 'installed': [], 'error': refusal, 'simulation': simulation,
                    'moved': moved_packages(simulation, spec)}
        if measured is None:
            from wama.common.services.library_index import environment_state
            measured = environment_state(environment)
        ruptures = simulated_ruptures(simulation, environment, measured)
        if ruptures:
            return {'ok': False, 'installed': [], 'error': rupture_refusal(ruptures),
                    'simulation': simulation, 'ruptures': ruptures}
    requirement, options = origin_requirement(pkgs[0], origin) if origin else (None, [])
    from wama.common.utils.service_supervision import (environment_service, reference_environment,
                                                       service_at_rest)
    # Un paquet RÉÉCRIT sous le service qui l'exécute : il se met au repos, comme pour une mise à jour.
    rewrites = reinstall or any(s.get('retrogradations') for s in simulations.values())
    patches = None
    try:
        with service_at_rest(environment_service(environment) if rewrites else ''):
            res = run_pip_install(_environment_python(environment),
                                  [requirement] if requirement else pkgs,
                                  no_deps=no_deps or reinstall, constraints=constraints,
                                  timeout=timeout, build_env=build_env,
                                  options=options + build_options(reinstall=reinstall,
                                                                  build_isolation=build_isolation))
            if res['ok'] and environment != reference_environment():
                patches = _replay_patches(environment)      # sous le verrou : aucune tâche n'y entre avant
    except Exception as e:
        return {'ok': False, 'installed': [], 'error': f"{type(e).__name__}: {e}"}
    if not res['ok']:
        return {'ok': False, 'installed': [], 'error': res['error']}
    return {'ok': True, 'installed': pkgs, 'written': res['written'], 'environment': environment,
            **({'patches': patches} if patches else {}),
            'simulation': simulations.get(pkgs[0]) if len(pkgs) == 1 else simulations}


def run_pip_install(python, pkgs, *, no_deps: bool = False, constraints=None,
                    timeout: int = 1800, options=(), bound: bool = False, build_env=None) -> dict:
    """LE `pip install` de la route, avec le Python `python` : `{ok, written, error}`. Les verrous
    (spécificateurs, contraintes, origine, kill switch) et la garde du venv sont ceux de l'APPELANT —
    `pip_install_packages`, ou la construction d'un environnement (`environment_builder`, où les
    déplacements sont l'objet même du venv neuf, la pile figée passant en contraintes). `options` :
    celles qu'une origine déclarée demande (`origin_requirement`) et la réinstallation. `bound` : pip
    s'arrête avec le processus qui l'attend — pour qui sait remettre ce qu'il laisserait à moitié écrit
    (mise à jour, construction, dossier d'essai) ; ailleurs il finit seul, un venv sans reprise y gagne."""
    import subprocess

    from wama.common.utils.process_control import dies_with_us
    constraints_path = None
    try:
        # `--no-deps` (2026-09-03) : un pin AMONT trop serré ne doit pas rétrograder une
        # dépendance PARTAGÉE du venv. Cas d'école mesuré — `qwen-tts==0.1.1` épingle
        # `transformers==4.57.3` quand WAMA tourne en 4.57.6 (et 10 autres modèles avec) :
        # honorer ce pin casserait potentiellement ailleurs pour un écart de patch, alors
        # que le paquet s'importe et tourne SANS rétrogradation (vérifié par import réel,
        # hors venv). Le prix est explicite : en `--no-deps`, le backend déclare ses
        # paquets EXHAUSTIVEMENT (`PIP_PACKAGES`), pip ne comble plus les oublis.
        options = (['--no-deps'] if no_deps else []) + list(options)
        constraints_path = _write_constraints_file(constraints)
        if constraints_path:
            options += ['-c', constraints_path]
        proc = subprocess.run([str(python), '-m', 'pip', 'install', *options, *pkgs],
                              capture_output=True, text=True, timeout=timeout,
                              **({'env': {**os.environ, **build_env}} if build_env else {}),
                              **(dies_with_us() if bound else {}))
    finally:
        _remove_file(constraints_path)
    if proc.returncode != 0:
        return {'ok': False, 'written': [], 'error': (proc.stderr or '')[-2000:]}
    # Le verdict d'importabilité des backends est mémoïsé une minute (perf des pages qui listent
    # le catalogue, 05/09) : une install fraîche doit ré-autoriser TOUT DE SUITE, pas à
    # l'expiration — c'est le contrat « un backend qui apparaît ré-autorise seul » (03/09), tenu
    # ici pour l'installeur.
    try:
        from wama.common.backends.manager import invalidate_engine_cache
        invalidate_engine_cache()
    except Exception:
        pass
    # Ce que pip a RÉELLEMENT écrit (sa ligne « Successfully installed … ») : la sortie était
    # jetée au succès, rien ne permettait de savoir après coup ce qui avait bougé.
    written = next((line[len('Successfully installed '):].split()
                    for line in reversed((proc.stdout or '').splitlines())
                    if line.startswith('Successfully installed ')), [])
    return {'ok': True, 'written': written, 'error': ''}


def _environment(environment: str = '') -> str:
    """L'environnement nommé, celui de RÉFÉRENCE par défaut (`scripts/wama_services.sh`)."""
    from wama.common.utils.service_supervision import reference_environment
    return environment or reference_environment()


def _environment_python(environment: str) -> str:
    """Le Python qui agit dans `environment` : celui de CE processus quand il y tourne (rien ne
    change en mono-venv), sinon celui du venv de l'environnement."""
    import sys

    from wama.common.utils.service_supervision import environment_python, process_environment
    if environment == process_environment():
        return sys.executable
    return str(environment_python(environment))


def _replay_patches(environment: str = '') -> dict:
    """
    Rejoue `patches/apply_patches.py` — post-étape OBLIGATOIRE après tout pip install
    (contrat `WAMA_MANIFEST_ARCHITECTURE §7`) : pip écrase les patches venv en silence,
    et un patch perdu ne se signale pas (règle « ce qui ne plante pas ne se signale pas »).
    Lancé par le Python de l'ENVIRONNEMENT installé : le script patche le venv de son interpréteur.
    """
    import subprocess

    script = Path(__file__).resolve().parents[3] / 'patches' / 'apply_patches.py'
    if not script.exists():
        return {'ok': False, 'error': f"script introuvable : {script}"}
    try:
        proc = subprocess.run([_environment_python(_environment(environment)), str(script)],
                              capture_output=True, text=True, timeout=600,
                              cwd=str(script.parents[1]))
        return {'ok': proc.returncode == 0,
                'tail': (proc.stdout or proc.stderr or '').strip()[-500:]}
    except Exception as e:
        return {'ok': False, 'error': f"{type(e).__name__}: {e}"}


def simuler_installation(spec, timeout: int = 300, constraints=None,
                         no_deps: bool = False, environment: str = '', floors=None,
                         origin=None, reinstall: bool = False, build_isolation: bool = True,
                         build_env=None) -> dict:
    """Ce qu'une installation ENTRAÎNERAIT — `pip install --dry-run`, LECTURE SEULE.

    POURQUOI (2026-09-07, recadrage Fabien : « l'intérêt est de vérifier si une librairie peut
    s'installer dans le venv global ») : le plan d'`install_library` comparait la version
    INSTALLÉE à la version CIBLE. C'est vrai mais insuffisant — ça ne dit rien de ce que
    l'installation TRAÎNE AVEC ELLE. Deux cas mesurés le même jour, invisibles à cette
    comparaison :
      • `tf-keras` non borné → retenait la 2.20.1, qui exige `tensorflow<2.21` : TF 2.21 → 2.20 ;
      • `fer` → `facenet-pytorch` → `torchvision` : **torch 2.9.1 → 2.2.2**, numpy 2.3.5 → 1.26.4
        et toute une pile CUDA 12.1 — parce que nos torch viennent de `download.pytorch.org` en
        versions LOCALES (`+cu128`), absentes de PyPI, donc pip re-résout contre PyPI.
    Aucun des deux ne se voit sans simuler. *Comparer deux numéros de version ne dit rien du
    graphe qu'on va déplacer.*

    ⚠ N'INSTALLE RIEN : `--dry-run` n'écrit pas. C'est ce qui en fait un critère utilisable
    AVANT décision, là où `pip check` (46 conflits sur un venv qui tourne, tous des pins figés
    d'amont) ne sert à rien.

    Retourne {ok, would_install: [...], retrogradations: [...], sortie, environment}.
    `retrogradations` ne liste que ce qui est DÉJÀ installé dans une version DIFFÉRENTE — c'est
    la seule partie réellement dangereuse, et la seule qui mérite un refus.

    Jouée dans l'ENVIRONNEMENT `environment` (référence par défaut, multi-venv 2026-12-06) : son
    Python résout, ses distributions installées disent ce qui bougerait.

    PLUSIEURS spécificateurs (une liste, 2026-12-07) : la commande que la CONSTRUCTION d'un
    environnement lancera, simulée telle quelle — chaque librairie simulée seule annonçait des
    versions que la construction n'installe pas (diffusers seul : un hub 2.6.0). `floors`
    (`{distribution: version}`) demande une version STRICTEMENT plus récente que celle-là : c'est
    ainsi qu'une pile essaie d'avancer une librairie sans que pip ne la recule en silence (une
    borne, jamais un pin : la route la pose elle-même, l'humain valide la version mesurée).
    `resolved` : ce que pip a résolu, avec les exigences de chaque version (`--report`) — de quoi
    juger les ruptures de l'état qui en résulterait (`library_index.requirement_ruptures`).
    `origin` / `reinstall` / `build_isolation` / `build_env` : ceux de l'installation (`pip_install_packages`),
    simulés tels quels — une réinstallation reconstruit sans le cache de pip, sa simulation aussi :
    une roue gardée en cache masquait une source qui ne se construit plus (xtcocotools, 2026-12-09).
    """
    import subprocess
    import tempfile

    from packaging.version import InvalidVersion, Version

    from wama.common.services.library_index import environment_version

    from wama.common.utils.service_supervision import environment_action_refusal

    specs = [spec] if isinstance(spec, str) else list(spec or ())
    errors = [e for s in specs for e in [pip_spec_error(s)] if e]
    errors += pip_constraint_errors(constraints)
    bounds = []
    for name, version in sorted((floors or {}).items()):
        try:
            Version(str(version))
        except InvalidVersion:
            errors.append(f"borne illisible pour {name} : {version!r}")
            continue
        if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*', str(name)):
            errors.append(f"nom de distribution invalide pour une borne : {name!r}")
            continue
        bounds.append(f'{name}>{version}')
    if not specs:
        errors.append('aucun spécificateur à simuler')
    origin_error = library_origin_error(origin)
    if origin_error:
        errors.append(f"origine refusée : {origin_error}")
    elif (origin or reinstall) and len(specs) != 1:
        errors.append("une origine déclarée ou une réinstallation vaut pour UN spécificateur")
    err = ' ; '.join(errors)
    if err:
        return {'ok': False, 'error': err}
    environment = _environment(environment)
    refusal = environment_action_refusal(environment)
    if refusal:
        return {'ok': False, 'error': refusal, 'environment': environment}
    # La simulation porte les MÊMES contraintes que l'installation : simuler sans elles
    # annoncerait une montée que l'installation, elle, ne ferait pas — un plan qui ment.
    requirements, options = list(specs), []
    if origin:
        requirement, options = origin_requirement(specs[0], origin)
        requirements = [requirement]
    options += build_options(reinstall=reinstall, build_isolation=build_isolation)
    constraints_path = _write_constraints_file(constraints)
    handle, report_path = tempfile.mkstemp(prefix='wama-pip-report-', suffix='.json')
    os.close(handle)
    try:
        proc = subprocess.run(
            [_environment_python(environment), '-m', 'pip', 'install', '--dry-run', *requirements,
             *bounds, '--report', report_path, *options,
             *(['--no-deps'] if no_deps or reinstall else []),
             *(['-c', constraints_path] if constraints_path else [])],
            capture_output=True, text=True, timeout=timeout,
            **({'env': {**os.environ, **build_env}} if build_env else {}))
        resolved = _pip_report(report_path)
    except Exception as e:
        return {'ok': False, 'error': f'simulation impossible : {type(e).__name__}: {e}'}
    finally:
        _remove_file(constraints_path)
        _remove_file(report_path)
    if proc.returncode != 0:
        return {'ok': False, 'error': (proc.stderr or proc.stdout or '').strip()[:800]}

    prevus = []
    for ligne in (proc.stdout or '').splitlines():
        if ligne.startswith('Would install '):
            prevus = ligne[len('Would install '):].split()
    retro = []
    for item in prevus:
        nom, _, version = item.rpartition('-')
        if not nom:
            continue
        try:
            actuelle = environment_version(nom.replace('_', '-'), environment)
        except Exception:
            actuelle = None
        if actuelle is None:
            continue                      # absent du venv : c'est un AJOUT, pas un recul
        if actuelle != version:
            retro.append({'paquet': nom, 'installee': actuelle, 'deviendrait': version})
    if not resolved:
        # Sans rapport (un pip qui ne l'écrit pas) : les versions de la ligne « Would install »,
        # sans leurs exigences — celles de la version installée restent lues (`simulated_state`).
        from wama.common.services.library_index import _normalise
        resolved = {_normalise(name): {'name': name, 'version': version, 'requirements': None}
                    for item in prevus for name, _, version in [item.rpartition('-')] if name}
    return {'ok': True, 'would_install': prevus, 'retrogradations': retro, 'resolved': resolved,
            'specs': specs + bounds,
            'sortie': (proc.stdout or '').strip()[-400:], 'environment': environment}


def release_defines(dist: str, version: str, names, timeout: int = 900) -> dict | None:
    """`{classe: bool}` — la roue PUBLIÉE de `dist==version` DÉFINIT-elle chacune des classes `names`
    (une ligne `class <nom>` dans un de ses modules), ou None si pip ne la rapporte pas. LECTURE : la
    roue seule (`pip download --no-deps --only-binary`), dans un dossier jetable effacé aussitôt —
    rien n'est installé, rien ne reste.

    POURQUOI (2026-12-09, cohere-transcribe-2.0) : la route s'arrêtait sur « aucun transformers ne
    porte `CohereAsrV2ForConditionalGeneration` » et l'assistant cherchait la version sur le web. La
    réponse se MESURE : transformers 5.27.0, publié la veille, définit la classe, 5.26.0 non. Une
    version qui la définit se propose (`library_updates.update_for_classes`) ; on ne la suppose pas
    d'après une date de PR."""
    import zipfile

    wanted = sorted({str(n) for n in (names or ()) if n})
    if not dist or not version or not wanted:
        return None

    def read(archive):
        pattern = re.compile(rb'^class (' + b'|'.join(re.escape(n.encode()) for n in wanted)
                             + rb')\b', re.MULTILINE)
        found = set()
        with zipfile.ZipFile(archive) as wheel:
            for member in wheel.namelist():
                if member.endswith('.py'):
                    found.update(m.decode() for m in pattern.findall(wheel.read(member)))
                    if len(found) == len(wanted):
                        break
        return {name: name in found for name in wanted}
    return _read_published_archive(dist, version, read, wheel_only=True, timeout=timeout,
                                   reader='release_defines')


def _read_published_archive(dist: str, version: str, read, wheel_only: bool, timeout: int,
                            reader: str):
    """`read(chemin)` appliqué à l'archive PUBLIÉE de `dist==version` (`pip download --no-deps`),
    dans un dossier jetable effacé aussitôt — rien n'est installé, rien ne reste ; None si pip ne la
    rapporte pas ou si la lecture échoue. `wheel_only` : la roue seule (`--only-binary`) ; sinon la
    roue si elle existe, la source à défaut."""
    import shutil
    import subprocess
    import tempfile

    folder = tempfile.mkdtemp(prefix='wama-pip-wheel-')
    try:
        proc = subprocess.run(
            [_environment_python(_environment('')), '-m', 'pip', 'download', f'{dist}=={version}',
             '--no-deps', *(['--only-binary', ':all:'] if wheel_only else []),
             '--no-cache-dir', '-d', folder, '--quiet'],
            capture_output=True, text=True, timeout=timeout)
        archives = sorted(Path(folder).glob('*.whl')) or sorted(
            p for p in Path(folder).iterdir() if p.name.endswith(('.tar.gz', '.zip')))
        if proc.returncode != 0 or not archives:
            logger.info('[%s] %s==%s non lue : %s', reader, dist, version,
                        (proc.stderr or proc.stdout or '').strip()[-300:])
            return None
        return read(archives[0])
    except Exception as e:  # noqa: BLE001 — pip absent, délai : la mesure n'a pas eu lieu
        logger.info('[%s] %s==%s : %s', reader, dist, version, e)
        return None
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def archive_modules(archive) -> frozenset:
    """Les modules de TÊTE qu'une archive publiée installerait : une roue, par son `top_level.txt`,
    sinon par les noms de tête de ses fichiers ; une source (`.tar.gz`, `.zip`), par ses paquets
    (`<racine>/[src/]<nom>/__init__.py`) et ses modules de racine (hors `setup.py`)."""
    import tarfile
    import zipfile

    path = str(archive)
    if path.endswith('.whl'):
        with zipfile.ZipFile(path) as wheel:
            names = wheel.namelist()
            declared = [n for n in names if n.count('/') == 1 and n.endswith('.dist-info/top_level.txt')]
            if declared:
                return frozenset(wheel.read(declared[0]).decode('utf-8', 'replace').split())
        tops = set()
        for name in names:
            top, sep, _rest = name.partition('/')
            if top.endswith(('.dist-info', '.data')):
                continue
            tops.add(top if sep else top.split('.', 1)[0])
        return frozenset(t for t in tops if t.isidentifier())
    if path.endswith('.zip'):
        with zipfile.ZipFile(path) as source:
            names = source.namelist()
    else:
        with tarfile.open(path) as source:
            names = source.getnames()
    tops = set()
    for name in names:
        parts = name.split('/')[1:]  # la racine `<dist>-<version>/`
        if parts[:1] == ['src']:
            parts = parts[1:]
        if len(parts) == 2 and parts[1] == '__init__.py':
            tops.add(parts[0])
        elif len(parts) == 1 and parts[0].endswith('.py') and parts[0] != 'setup.py':
            tops.add(parts[0][:-3])
    return frozenset(t for t in tops if t.isidentifier())


def published_modules(dist: str, version: str, timeout: int = 900):
    """Les modules de tête que `dist==version` installerait (`archive_modules` de son archive
    publiée), ou None quand elle ne se lit pas. Une LECTURE : rien n'est installé (2026-12-24,
    `settle_brought_first` : ce qu'une librairie apporte ne recouvre pas un module installé)."""
    if not dist or not version:
        return None
    return _read_published_archive(dist, version, archive_modules, wheel_only=False,
                                   timeout=timeout, reader='published_modules')


def _pip_report(path) -> dict:
    """Ce que pip a RÉSOLU, lu dans son rapport d'installation (`--report`, format 1) :
    `{clé normalisée: {name, version, requirements}}` — vide quand le rapport manque ou ne se lit
    pas (la simulation retombe alors sur sa ligne « Would install »)."""
    from wama.common.services.library_index import _normalise
    try:
        report = json.loads(Path(path).read_text(encoding='utf-8') or '{}')
    except (OSError, ValueError):
        return {}
    resolved = {}
    for item in report.get('install') or ():
        meta = item.get('metadata') or {}
        if meta.get('name') and meta.get('version'):
            resolved[_normalise(meta['name'])] = {'name': meta['name'], 'version': meta['version'],
                                                  'requirements': list(meta.get('requires_dist') or ())}
    return resolved


def moved_packages(simulation: dict, spec: str = '') -> list:
    """Les paquets DÉJÀ installés qu'une installation simulée DÉPLACERAIT (`retrogradations` de
    `simuler_installation`) — la librairie demandée elle-même exceptée : la changer de version est
    l'objet de la demande."""
    from packaging.utils import canonicalize_name

    from wama.common.manifests.builtin.library import spec_distribution
    own = spec_distribution(spec)
    return [m for m in (simulation or {}).get('retrogradations') or []
            if canonicalize_name(str(m.get('paquet') or '')) != own]


def moved_refusal(simulation: dict, spec: str = '') -> str:
    """Le REFUS d'une installation d'après sa simulation, ou '' : la simulation a échoué (pip ne
    saurait pas davantage installer), ou elle déplacerait des paquets du venv. Le refus nomme
    chaque paquet et le remède, qui se déclare au MANIFESTE de la librairie."""
    if not (simulation or {}).get('ok'):
        return ("simulation impossible, rien n'est installé : "
                + str((simulation or {}).get('error') or 'pip --dry-run sans réponse'))
    moved = moved_packages(simulation, spec)
    if not moved:
        return ''
    said = ' ; '.join(f"{m['paquet']} {m['installee']} → {m['deviendrait']}" for m in moved)
    return (f"cette installation déplacerait des paquets déjà installés ({said}) — rien n'est "
            "installé. Le venv de référence ne se déplace pas par ricochet : déclarer au manifeste "
            "de la librairie `constraints.no_deps` (ses dépendances sont déjà là) ou "
            "`constraints.pip` (les versions à ne pas bouger) — le rôle `librarian` les pose "
            "d'après cette même simulation —, ou installer d'abord le paquet déplacé comme SA "
            "propre librairie. Quand rien de cela ne résout, le rôle `librarian` propose un "
            "ENVIRONNEMENT à part (`install.environments`), qu'un administrateur valide.")


def simulated_ruptures(simulation: dict, environment: str = '', measured=None,
                       accepted=None) -> list:
    """Les exigences que l'installation simulée ROMPRAIT et que `environment` ne rompait pas déjà
    (`library_index.new_ruptures`) — vide quand la simulation a échoué (son refus est ailleurs).
    `measured` : l'état de l'environnement, lu ici s'il n'est pas donné ; `accepted` : les exigences
    propres acceptées (le registre par défaut)."""
    if not (simulation or {}).get('ok'):
        return []
    from wama.common.services.library_index import environment_state, new_ruptures
    if measured is None:
        measured = environment_state(_environment(environment))
    return new_ruptures(measured, simulation.get('resolved'), accepted=accepted)


def supplied_ruptures_excepted(ruptures, spec: str, required_keys) -> list:
    """`ruptures` (`simulated_ruptures`) moins les exigences de la librairie de `spec` ELLE-MÊME que
    ses requises (`required_keys`, posées avant elle par `install_required_libraries`) satisferont :
    au plan, elles ne sont pas encore là, ou pas à leur version (vécu le 2026-12-24 : audio-separator
    « rompait » beartype, diffq…, qu'il requiert). Seulement à la version que la requise
    épingle, et quand l'exigence l'admet — un nom ne suffit pas. Le plan affiché et le contrôle d'un lot
    (`vendor_installer._unclean_plan`) lisent ainsi la même liste."""
    if not ruptures or not required_keys:
        return list(ruptures or [])
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.models import Library
    supplied = {}
    for row in Library.objects.filter(key__in=list(required_keys)).exclude(pip_spec=''):
        version = row.pip_spec.partition('==')[2]
        if version:
            supplied[canonicalize_name(spec_distribution(row.pip_spec))] = version
    own = canonicalize_name(spec_distribution(spec)) if spec else ''

    def supplied_rupture(rupture) -> bool:
        version = supplied.get(canonicalize_name(str(rupture.get('requires') or '')))
        # Absente ou à une autre version : la requise la pose à la sienne — ce changement-là se juge
        # sur le plan de la requise (`vendor_installer._unclean_plan`), pas ici.
        if not version or canonicalize_name(str(rupture.get('distribution') or '')) != own:
            return False
        try:
            return Requirement(rupture['requirement']).specifier.contains(Version(version),
                                                                          prereleases=True)
        except (InvalidRequirement, InvalidVersion, KeyError):
            return False
    return [r for r in ruptures if not supplied_rupture(r)]


def rupture_refusal(ruptures) -> str:
    """Le REFUS d'une installation qui romprait des exigences (`simulated_ruptures`), ou ''."""
    if not ruptures:
        return ''
    from wama.common.services.library_index import said_ruptures
    return (f"cette installation romprait des exigences qui tiennent aujourd'hui "
            f"({said_ruptures(ruptures)}) — rien n'est installé : ce qui exige ne fonctionnerait "
            "plus. Choisir une version que ces exigences admettent, ou installer d'abord, par sa "
            "propre librairie, la version que l'exigence demande.")


def new_environment_name(spec: str) -> str:
    """Le nom d'un environnement neuf pour la librairie de `spec` (sa distribution, en
    identifiant), suffixé s'il est déjà déclaré."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.utils.service_supervision import (ENVIRONMENT_NAME_LENGTH,
                                                       declared_environments)
    # Quatre caractères laissés au suffixe de rang (`_2`…) dans la longueur d'un nom.
    room = ENVIRONMENT_NAME_LENGTH - 4
    base = re.sub(r'[^a-z0-9_]', '_', spec_distribution(spec).replace('-', '_')).strip('_')[:room] or 'env'
    base = base if base[0].isalpha() else f'env_{base}'[:room]
    name, rank = base, 2
    while name in declared_environments():
        name, rank = f'{base}_{rank}', rank + 1
    return name


def environment_needs(environment: str) -> list:
    """Les distributions qui DOIVENT fonctionner dans `environment` parce que des MODÈLES y
    tournent : les librairies de chaque modèle du catalogue que son exécutant y fait tourner
    (`library_index.model_libraries`, le lien modèle → backend → librairies que WAMA dérive déjà).
    Aligné sur les modèles (Fabien, 2026-12-07) : ce n'est pas une liste, c'est ce que les modèles
    exigent. Un modèle y tourne quand c'est le PREMIER environnement d'exécution qui porte ce qu'il
    exige (`environment_runner.model_environments`, la référence d'abord) — un environnement neuf,
    pas encore construit, n'en a donc aucun : la pile s'y résout pour la demande seule."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.models import Library
    from wama.common.services.environment_runner import environment_models
    from wama.common.services.library_index import _normalise, executor_libraries
    keys = set()
    for _row, executor in environment_models(environment):
        keys.update(executor_libraries(executor))
    if not keys:
        return []
    specs = dict(Library.objects.filter(key__in=keys).values_list('key', 'pip_spec'))
    return sorted({spec_distribution(specs.get(key) or '') or _normalise(key) for key in keys})


#: Tours au plus de la résolution d'une pile : chaque tour avance UNE librairie, chacune une fois.
STACK_ROUNDS = 12


def settle_environment_stack(specs, needed=(), environment: str = '') -> dict:
    """La PILE d'un environnement : tout ce que sa construction écrira, MESURÉ — jamais deviné
    (multi-venv, 2026-12-07, demande de Fabien : « automatise la pile », alignée sur les modèles).

    POURQUOI. La réponse d'avant raisonnait UNE librairie à la fois et rangeait ce qui bougerait dans
    `constraints.pip` (qui vaut pour tous les environnements d'une librairie). Or une contrainte ne
    DEMANDE rien : diffusers 0.42.1 seul, même contraint par `transformers==5.22.2`, laissait
    transformers 4.57.6 en place avec un hub 1.x qu'il refuse — un environnement CASSÉ, proposé
    comme bon. Mesuré le jour même sur la construction de `transformers` (INFRA « Le second venv »).

    Le geste, rejoué jusqu'au point fixe :
      1. simuler la commande COMPLÈTE (`specs` + les librairies déjà avancées) là où l'environnement
         se construit : dans lui s'il existe, sinon dans la référence, pile torch/CUDA figée ;
      2. lire les ruptures de l'état qui en résulterait (`library_index.requirement_ruptures`) et ne
         garder que les NOUVELLES (la référence en porte déjà) ;
      3. une rupture d'une distribution qui DOIT fonctionner là — `specs`, `needed` (les librairies
         des modèles qui y tournent, `environment_needs`), et ce qu'elles tirent — se résout en
         AVANÇANT la distribution qui exige (une version plus récente, jamais plus ancienne) ; si
         aucune ne convient, la pile est REFUSÉE en le disant ;
      4. une rupture hors de ce périmètre est ACCEPTÉE et dite : la distribution qui exige ne
         fonctionnera pas dans cet environnement, elle reste servie par la référence.
    `{ok, environment, base, stack: ['nom==version'], moved: [...], advanced: [...], accepted: [...],
    simulation, error}` — `stack` est tout ce que l'environnement aura de différent de la référence,
    chaque version figée : ce qu'un administrateur valide est ce qui sera construit."""
    from wama.common.services.library_index import (_normalise, environment_state,
                                                    requirement_closure, requirement_ruptures,
                                                    rupture_key, simulated_state)
    from wama.common.utils.service_supervision import (declared_environments, environment_built,
                                                       reference_environment)
    from wama.common.manifests.builtin.library import spec_distribution

    from .environment_builder import local_build_pins

    specs = [specs] if isinstance(specs, str) else list(specs or ())
    reference = reference_environment()
    environment = environment or reference
    base = (environment if environment != reference and environment in declared_environments()
            and environment_built(environment) else reference)
    frozen = local_build_pins(base)
    measured = environment_state(base)
    known = {rupture_key(r) for r in requirement_ruptures(measured)}
    roots = {spec_distribution(s) for s in specs} | {_normalise(n) for n in needed or ()}
    advanced, tried = {}, set()
    result = {'ok': False, 'environment': environment, 'base': base, 'frozen': frozen,
              'needed': sorted(roots), 'advanced': [], 'accepted': [], 'stack': [], 'moved': []}
    simulation, state, floor = {}, measured, {}
    for _round in range(STACK_ROUNDS):
        command = specs + [f"{v['name']}=={v['version']}" for v in advanced.values()]
        attempt = simuler_installation(command, constraints=frozen, environment=base, floors=floor)
        if not attempt.get('ok'):
            if not floor:
                return {**result, 'simulation': attempt,
                        'error': f"la commande ne se résout pas : {attempt.get('error')}"}
            # Aucune version plus récente de la distribution essayée ne s'accorde avec la pile : elle
            # doit pourtant fonctionner là (elle est dans le périmètre) — la pile est refusée.
            name = next(iter(floor))
            return {**result, 'simulation': simulation,
                    'error': f"{name} doit fonctionner dans cet environnement, et aucune version plus "
                             f"récente que {floor[name]} ne s'accorde avec la pile : "
                             f"{attempt.get('error')}"}
        if floor:
            name = _normalise(next(iter(floor)))
            chosen = (attempt.get('resolved') or {}).get(name) or {}
            advanced[name] = {'name': chosen.get('name') or name, 'version': chosen.get('version'),
                              'because': because}
            floor = {}
        simulation, state = attempt, simulated_state(measured, attempt.get('resolved'))
        new = [r for r in requirement_ruptures(state) if rupture_key(r) not in known]
        scope = requirement_closure(state, roots | set(advanced))
        blocking = [r for r in new if r['distribution'] in scope]
        if not blocking:
            result['accepted'] = new
            break
        rupture = next((r for r in blocking if r['distribution'] not in tried), None)
        if rupture is None:
            return {**result, 'simulation': simulation, 'accepted': new,
                    'error': 'ruptures non résolues dans le périmètre : ' + ' ; '.join(
                        f"{r['distribution']} {r['version']} exige {r['requirement']} "
                        f"(trouvé : {r['found'] or 'absent'})" for r in blocking)}
        tried.add(rupture['distribution'])
        because = (f"{rupture['distribution']} {rupture['version']} exige {rupture['requirement']} "
                   f"(trouvé : {rupture['found'] or 'absent'})")
        floor = {state[rupture['distribution']]['name']: rupture['version']}
    else:
        return {**result, 'simulation': simulation,
                'error': f"pile non stabilisée en {STACK_ROUNDS} tours"}
    moved = [{'distribution': item['name'], 'reference': (measured.get(key) or {}).get('version'),
              'environment': item['version']}
             for key, item in sorted((simulation.get('resolved') or {}).items())
             if (measured.get(key) or {}).get('version') != item['version']]
    return {**result, 'ok': True, 'simulation': simulation, 'moved': moved,
            'advanced': [{'distribution': v['name'], 'version': v['version'], 'because': v['because']}
                         for v in advanced.values()],
            'stack': [f"{m['distribution']}=={m['environment']}" for m in moved]}


def environment_answer(spec: str, reference_simulation: dict) -> dict:
    """L'ENVIRONNEMENT à part pour une librairie que celui de référence ne peut pas accueillir sans
    déplacer ses paquets (multi-venv, 2026-12-06 — décision de Fabien : automatique, la validation
    humaine seulement pour une librairie incompatible avec le venv principal). MESURÉ, jamais deviné,
    et l'EXISTANT d'abord (Fabien, 2026-12-29 : « je ne veux pas multiplier les venv […] que les
    nouveaux modèles soient systématiquement testés dans le venv existant le plus proche des
    requirements ») :
      1. un environnement secondaire DÉJÀ construit (Linux) où sa simulation ne déplace ni ne rompt
         rien, et où elle s'essaie → lui ;
      2. sinon, chacun de ces environnements avec sa PILE mesurée (`settle_environment_stack` : ce qui
         doit y fonctionner — ses librairies déclarées, celles des modèles qui y tournent — tient), du
         plus PROCHE au plus loin (`stack_distance`), et ESSAYÉ pour de vrai dans un dossier jetable
         (`environment_builder.try_stack`) : le premier où l'essai passe. Son installation le met à jour
         d'un bloc (`update_environment`) ;
      3. en dernier recours un environnement NEUF, construit de la photo du principal, à sa pile mesurée
         — la note dit alors pourquoi chaque environnement existant ne convient pas.
    Un environnement qui n'a pas pu être ESSAYÉ (en cours d'écriture, réseau, délai) n'est ni un oui ni un
    non : les autres s'essaient, mais aucun neuf ne se propose à cause de lui (`refusal`, `undone`).
    Chaque autre distribution de la pile est une librairie qui s'y déclare (`companions`), comme une
    dorsale vient avec son adaptateur. Retourne `{'environment', 'new', 'note', 'update'?,
    'companions'?, 'stack'?, 'trial'?, 'simulation'?, 'refusal'?, 'discarded'?}`."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.utils.service_supervision import (PLATFORM_LINUX, declared_environments,
                                                       environment_built, environment_platform,
                                                       reference_environment)

    from wama.common.services.library_index import environment_state

    from .environment_builder import (ask_recovery, environment_libraries, in_writing, passing_failure,
                                      try_stack)
    secondary = [name for name in declared_environments()
                 if name != reference_environment() and environment_platform(name) == PLATFORM_LINUX]
    existing = [name for name in secondary if environment_built(name)]
    own, candidates, discarded = spec_distribution(spec), [], {}
    undecided = {name: 'il est en cours d’écriture' for name in secondary if in_writing(name)}
    for name in undecided:
        ask_recovery(name)
    for name in existing:
        if name in undecided:
            continue
        simulation = simuler_installation(spec, environment=name)
        if simulation.get('ok') and not moved_packages(simulation, spec) \
                and not simulated_ruptures(simulation, name):
            present = environment_state(name)
            trial = try_stack(name, sorted(
                f"{item['name']}=={item['version']}" for key, item in (simulation.get('resolved') or {}).items()
                if (present.get(key) or {}).get('version') != item['version']))
            if trial.get('undone'):
                undecided[name] = trial['error']
                continue
            if trial['ok']:
                return {'environment': name, 'new': False, 'simulation': simulation, 'trial': trial,
                        'note': f"{spec} s'installe dans l'environnement « {name} » sans y rien déplacer "
                                "(essayé dans un dossier jetable)"}
            discarded[name] = f"rien n'y bouge, mais son essai échoue : {trial['error']}"

    def answer(name: str, stack: dict, **more) -> dict:
        return {'environment': name, 'stack': stack,
                'companions': [pin for pin in stack['stack'] if spec_distribution(pin) != own], **more}

    def unserved(stack: dict) -> str:
        """Ce qui ne fonctionnerait pas là, et que rien n'y demande."""
        names = sorted({r['distribution'] for r in stack['accepted']})
        return (f" ; ne fonctionneraient pas dans cet environnement (servis par le principal) : "
                f"{', '.join(names)}" if names else '')
    for name in existing:
        if name in discarded or name in undecided:
            continue
        needed = {*environment_needs(name),
                  *(spec_distribution(pin) for _lib, pin, *_rest in environment_libraries(name))}
        stack = settle_environment_stack(spec, needed=sorted(needed), environment=name)
        if stack['ok']:
            candidates.append((stack_distance(stack), name, stack))
        elif passing_failure(stack['error']):
            undecided[name] = stack['error']
        else:
            discarded[name] = stack['error']
    for _distance, name, stack in sorted(candidates, key=lambda c: c[:2]):
        trial = try_stack(name, stack['stack'])
        if trial.get('undone'):
            undecided[name] = trial['error']
            continue
        if not trial['ok']:
            discarded[name] = f"sa pile se résout, mais son essai échoue : {trial['error']}"
            continue
        said = ', '.join(f"{m['distribution']} {m['reference'] or 'absent'} → {m['environment']}"
                         for m in stack['moved'])
        return answer(name, stack, new=False, update=True, trial=trial,
                      discarded={**discarded, **undecided}, note=(
            f"l'environnement existant « {name} » l'accueille en se mettant à jour ({said}) ; essayé "
            f"dans un dossier jetable : ce qui doit y fonctionner s'importe{unserved(stack)}"))
    for name, error in sorted(undecided.items()):
        return {'environment': name, 'new': False, 'refusal': error, 'undone': True, 'discarded': discarded,
                'note': f"l'environnement « {name} » n'a pas pu être essayé ({error}) : redemander ensuite"}
    why = (' (' + ' ; '.join(f"« {name} » : {reason}" for name, reason in sorted(discarded.items())) + ')'
           if discarded else '')
    name = new_environment_name(spec)
    stack = settle_environment_stack(spec, needed=environment_needs(name), environment=name)
    if not stack['ok']:
        return {'environment': name, 'new': True, 'stack': stack, 'refusal': stack['error'],
                'discarded': discarded, **({'undone': True} if passing_failure(stack['error']) else {}),
                'note': (f"aucun environnement existant ne l'accueille{why}, et la pile "
                         f"d'un environnement NEUF « {name} » ne se résout pas : {stack['error']}")}
    companions = answer(name, stack)['companions']
    return answer(name, stack, new=True, discarded=discarded, note=(
        f"aucun environnement existant ne l'accueille{why} : un environnement NEUF « {name} », "
        f"construit de la photo du principal, où {spec} amènerait "
        + (', '.join(companions) or 'ses seules dépendances') + unserved(stack)))


def _unmeasured(simulation: dict) -> dict:
    """La réponse d'une mesure qui n'a pas ABOUTI (réseau, délai) : elle ne dit rien de la librairie."""
    return {'constraints': {}, 'simulation': simulation, 'undone': True,
            'note': f"la mesure n'a pas abouti ({simulation['error']}) : redemander ensuite"}


def stack_distance(stack: dict) -> tuple:
    """La DISTANCE d'un environnement construit aux exigences d'une librairie, d'après sa pile mesurée
    (`settle_environment_stack`) : d'abord ce qui n'y fonctionnerait plus, puis ce qui y changerait de
    version, puis ce qui s'y ajouterait. Le plus proche est le plus petit."""
    moved = [m for m in stack['moved'] if m['reference']]
    return (len({r['distribution'] for r in stack['accepted']}), len(moved),
            len(stack['moved']) - len(moved))


def shadowed_brought(first: dict, brings: list, environment: str) -> dict | None:
    """Les paquets que la librairie APPORTE (`brings`, la ligne « Would install ») dont TOUS les
    modules sont déjà fournis dans `environment` par une distribution installée sous un autre nom —
    `{nom normalisé: [modules]}` ; None quand les modules d'un paquet ne se lisent pas (son archive
    publiée, `published_modules`). Une distribution qui écrase les fichiers d'une autre ne se voit
    dans aucune simulation de pip : deux noms (`onnx-weekly` / `onnx`, 2026-12-24)."""
    from packaging.utils import canonicalize_name

    from wama.common.services.library_index import module_present
    resolved = {canonicalize_name(item.get('name') or key): item
                for key, item in (first.get('resolved') or {}).items()}
    shadowed = {}
    for item in brings:
        name, _sep, version = item.rpartition('-')
        name = canonicalize_name(name)
        found = resolved.get(name) or {}
        modules = published_modules(found.get('name') or name, found.get('version') or version)
        if not modules:
            return None
        if all(module_present(module, environment) for module in modules):
            shadowed[name] = sorted(modules)
    return shadowed


def settle_brought_first(spec: str, first: dict, brings: list, environment: str,
                         said: str, shadowed: dict | None = None) -> dict:
    """La librairie APPORTE des paquets neufs ET en déplacerait d'installés : garder les installés,
    poser d'abord ce qu'elle apporte — chacun SA librairie (`requires`, installée avant elle par
    `install_library`), à la version que pip a résolue pour elle — puis elle-même sous `no_deps`.

    Décision de Fabien du 2026-12-24 (audio-separator, qui épingle `rotary-embedding-torch<0.7`
    quand le venv porte la 0.9.1) : « On n'ajoute pas un venv pour une seule librairie sans avoir
    tenté avant avec la version en place […] quitte à ajouter un patch. » L'étape `no_deps` ne
    valait que pour une librairie qui n'apporte rien ; celle-ci passait droit à l'environnement neuf.
    MESURÉ, jamais deviné :
      • les paquets apportés s'installent ensemble sans rien déplacer ni rompre ;
      • sous `no_deps`, ce que la librairie exige et que l'état ne tient pas est soit un paquet
        apporté (tenu dès qu'il est posé), soit une épingle sur un paquet INSTALLÉ, nommée en
        `unmet_requirements` — à accepter en validant, après l'avoir mesurée sur la pile (un
        correctif `patches/apply_patches.py` si le code de la librairie en dépend) ;
      • une exigence qu'une AUTRE distribution poserait arrête l'étape ;
      • un paquet apporté dont TOUS les modules sont déjà fournis par une distribution installée
        sous un autre nom (`onnx-weekly` face à `onnx`, 2026-12-24) ne s'installe pas — il
        écraserait leurs fichiers, ce qu'aucune simulation de pip ne voit (deux noms) : il est
        nommé en `unmet_requirements`, le module installé le sert. Ses modules se lisent dans son
        archive publiée (`published_modules`) ; une archive illisible arrête l'étape.
    Rend `{'constraints', 'requires', 'simulation', 'note'}`, ou {} quand l'étape ne s'applique pas
    (les versions figées, puis l'environnement à part, se mesurent alors)."""
    from packaging.utils import canonicalize_name

    from wama.common.manifests.builtin.library import spec_distribution

    from .environment_builder import passing_failure
    own = spec_distribution(spec)
    brought = {canonicalize_name(item.rpartition('-')[0]) for item in brings}
    resolved = {canonicalize_name(item.get('name') or key): item
                for key, item in (first.get('resolved') or {}).items()}
    if not brought or not brought <= set(resolved):
        return {}
    if shadowed is None:
        shadowed = shadowed_brought(first, brings, environment)
    if shadowed is None:
        return {}
    kept = sorted(brought - set(shadowed))
    requires = [f"{resolved[name]['name']}=={resolved[name]['version']}" for name in kept]
    if requires:
        # Chacun SA librairie, posée sans ses dépendances : tout ce qu'elles apportent est déjà
        # dans `requires`, sauf ce qu'un module installé sert.
        companions = simuler_installation(requires, no_deps=True, environment=environment)
        if passing_failure(companions.get('error')):
            return _unmeasured(companions)
        if (not companions.get('ok') or moved_packages(companions)
                or any(r['requires'] not in shadowed
                       for r in simulated_ruptures(companions, environment, accepted=()))):
            return {}
    alone = simuler_installation(spec, no_deps=True, environment=environment)
    if passing_failure(alone.get('error')):
        return _unmeasured(alone)
    if not alone.get('ok') or moved_packages(alone, spec):
        return {}
    ruptures = [r for r in simulated_ruptures(alone, environment, accepted=())
                if not (r['distribution'] == own and r['requires'] in kept)]
    if any(r['distribution'] != own for r in ruptures):
        return {}
    unmet = sorted({r['requires'] for r in ruptures})
    note = (f"`constraints.no_deps` posé et `requires` ({', '.join(requires) or 'aucune'}) : les "
            f"paquets qu'elle apporte s'installent d'abord, chacun sa librairie, sans rien déplacer "
            + (f"— résoudre ses dépendances d'un bloc déplacerait {said}" if said
               else "— résoudre ses dépendances d'un bloc écraserait un module installé"))
    if shadowed:
        note += (" ; non installé(s), leurs modules étant déjà fournis par une distribution "
                 "installée sous un autre nom (l'installer écraserait ses fichiers) : "
                 + ', '.join(f"{resolved[n]['name']} ({', '.join(m)})" for n, m in shadowed.items()))
    if unmet:
        from wama.common.services.library_index import said_ruptures
        note += (f" ; `constraints.unmet_requirements` ({', '.join(unmet)}) : elle exige ce que "
                 f"l'environnement ne tient pas ({said_ruptures(ruptures)}) — à accepter en "
                 "validant (décision humaine), après l'avoir mesurée sur la pile")
    return {'constraints': {'no_deps': True, **({'unmet_requirements': unmet} if unmet else {})},
            'requires': requires, 'simulation': alone, 'note': note}


def settle_library_constraints(spec: str, environment: str = '') -> dict:
    """Les contraintes qu'il FAUT à une librairie pour s'installer sans déplacer le venv —
    calculées par simulation, jamais devinées : `{'constraints': {...}, 'note': str,
    'simulation': {...}}`. `constraints` vide : rien à déclarer (ou rien de mécanique à proposer,
    et la note le dit). Jouées dans `environment` (référence par défaut).

    Le geste que douze manifestes ont reçu À LA MAIN après une simulation lue par un humain
    (`rotary-embedding-torch`, `accelerate`…), rendu mécanique le 2026-12-02 pour le rôle
    `librarian`, qui classait « satisfaites » des exigences dont il ne suivait pas les épingles :
      1. simuler telle quelle : rien ne bouge → rien à déclarer — sauf un paquet apporté qui
         recouvrirait un module installé sous un autre nom (`shadowed_brought`, 2026-12-24) : il
         passe par l'étape de `settle_brought_first` ;
      2. des paquets bougeraient et la librairie n'apporte AUCUN paquet neuf → `no_deps` (ses
         dépendances sont là, dans d'autres versions que celles qu'un pin d'amont voudrait) ;
         elle en apporte → les versions installées gardées, ce qu'elle apporte posé d'abord
         (`settle_brought_first`, `requires` + `no_deps`, 2026-12-24) ;
      3. sinon figer les paquets qui bougeraient à leur version installée (`constraints.pip`) ;
      4. si pip ne résout alors plus, dans l'environnement de RÉFÉRENCE : un ENVIRONNEMENT à part
         (`environment_answer`, multi-venv 2026-12-06), l'EXISTANT le plus proche d'abord, un neuf en
         dernier recours (2026-12-29), rendu sous `environment` — la décision humaine porte alors sur
         lui (le rôle le PROPOSE, un administrateur Valide).
    `undone` : la mesure n'a pas abouti (réseau, délai, environnement occupé) — elle ne dit rien de la
    librairie, et ne remplace pas ce qui était proposé."""
    from packaging.utils import canonicalize_name

    from wama.common.services.library_index import environment_version
    from wama.common.utils.service_supervision import reference_environment

    environment = _environment(environment)
    from .environment_builder import passing_failure
    first = simuler_installation(spec, environment=environment)
    if passing_failure(first.get('error')):
        return _unmeasured(first)
    if not first.get('ok'):
        return {'constraints': {}, 'simulation': first,
                'note': f"simulation impossible : {first.get('error')}"}
    moved = moved_packages(first, spec)
    from wama.common.manifests.builtin.library import spec_distribution
    own = spec_distribution(spec)

    def absent(item: str) -> bool:
        name = canonicalize_name(item.rpartition('-')[0])
        if not name or name == own:
            return False
        return environment_version(name, environment) is None
    brings = [item for item in first.get('would_install') or [] if absent(item)]
    if not moved:
        # Rien ne bouge, mais un paquet apporté peut RECOUVRIR un module installé sous un autre nom
        # (onnx2torch-py313 apporte onnx-weekly, qui pose `onnx` : 2026-12-24) — ce que la
        # simulation ne voit pas. Seul ce cas se déclare, par la même étape.
        shadowed = shadowed_brought(first, brings, environment) if brings else {}
        if shadowed:
            kept = settle_brought_first(spec, first, brings, environment, '', shadowed)
            if kept:
                return kept
            listed = '; '.join(f"{name} ({', '.join(modules)})" for name, modules in shadowed.items())
            return {'constraints': {}, 'simulation': first,
                    'note': f"l'installation écraserait des modules installés ({listed}), et poser "
                            "d'abord ce qu'elle apporte ne le résout pas : décision humaine"}
        if shadowed is None:
            return {'constraints': {}, 'simulation': first,
                    'note': "les modules d'un paquet qu'elle apporte n'ont pas pu être lus : un "
                            "recouvrement d'un module installé n'est pas exclu"}
        return {'constraints': {}, 'simulation': first, 'note': ''}
    said = ', '.join(f"{m['paquet']} {m['installee']} → {m['deviendrait']}" for m in moved)
    if not brings:
        alone = simuler_installation(spec, no_deps=True, environment=environment)
        if passing_failure(alone.get('error')):
            return _unmeasured(alone)
        # Sous `no_deps`, ce que la librairie exige et que l'environnement ne tient pas (une épingle
        # d'amont : `numpy<2`) : NOMMÉ au manifeste, pour que l'administrateur l'accepte en validant
        # (2026-12-15) — l'installation refuse toute autre rupture. Ce qu'une AUTRE distribution
        # exigerait d'elle ne s'accepte pas : `no_deps` ne la résout pas.
        ruptures = simulated_ruptures(alone, environment, accepted=())
        unmet = sorted({r['requires'] for r in ruptures if r['distribution'] == own})
        if alone.get('ok') and not moved_packages(alone, spec) \
                and all(r['distribution'] == own for r in ruptures):
            note = (f"`constraints.no_deps` posé : ses dépendances sont déjà installées, et les "
                    f"résoudre déplacerait {said}")
            if unmet:
                from wama.common.services.library_index import said_ruptures
                note += (f" ; `constraints.unmet_requirements` ({', '.join(unmet)}) : elle exige ce "
                         f"que l'environnement ne tient pas ({said_ruptures(ruptures)}) — à "
                         "accepter en validant (décision humaine), après l'avoir mesurée sur la pile")
            return {'constraints': {'no_deps': True, **({'unmet_requirements': unmet} if unmet else {})},
                    'simulation': alone, 'note': note}
    else:
        kept = settle_brought_first(spec, first, brings, environment, said)
        if kept:
            return kept
    pins = [f"{m['paquet']}=={m['installee']}" for m in moved]
    pinned = simuler_installation(spec, constraints=pins, environment=environment)
    if passing_failure(pinned.get('error')):
        return _unmeasured(pinned)
    if pinned.get('ok') and not moved_packages(pinned, spec):
        return {'constraints': {'pip': pins}, 'simulation': pinned,
                'note': f"`constraints.pip` posé ({', '.join(pins)}) : sans lui l'installation "
                        f"déplacerait {said}"}
    unresolved = (f"l'installation déplacerait {said}, et ni `no_deps` ni des versions figées ne "
                  "la résolvent")
    if environment != reference_environment():
        return {'constraints': {}, 'simulation': first,
                'note': f"{unresolved} : décision humaine — l'installation mettrait alors "
                        "l'environnement à jour d'un bloc, après son essai (`update_environment`)"}
    answer = environment_answer(spec, first)
    return {'constraints': {}, 'simulation': first, 'environment': answer,
            **({'undone': True} if answer.get('undone') else {}),
            'note': f"{unresolved} dans l'environnement de référence : {answer['note']} — "
                    "décision humaine (Valider la proposition)"}


def build_options(reinstall: bool = False, build_isolation: bool = True) -> list:
    """Les options de CONSTRUCTION que pip reçoit — les seules que la route sait passer, jamais une
    option libre. `reinstall` : réécrire la même version, reconstruite sans le cache de roues de pip
    (`--force-reinstall --no-cache-dir`) ; `build_isolation=False` : construire contre les paquets de
    l'environnement (`--no-build-isolation`) — une source dont le `setup.py` importe numpy sans le
    déclarer pour sa construction (xtcocotools : ni le sdist de PyPI ni le dépôt ne le déclarent ;
    isolée, sa construction échoue, et une roue construite contre une autre numpy casse à l'import)."""
    return ((['--force-reinstall', '--no-cache-dir'] if reinstall else [])
            + ([] if build_isolation else ['--no-build-isolation']))


def library_build_isolation(lib) -> bool:
    """`constraints.build_isolation` d'une librairie du registre (vrai par défaut — cf.
    `build_options`)."""
    return (lib.constraints or {}).get('build_isolation') is not False


def library_build_env(key: str, environment: str = '') -> dict:
    """Les variables dont la CONSTRUCTION de la librairie `key` a besoin, `{}` sans outil déclaré : celles que
    disent les programmes qu'elle REQUIERT (`requires` → `install.vendor.build_env`), leur dossier et celui du
    venv en tête du PATH. Le compilateur CUDA du système (12.0) est trop ancien pour le torch du venv (cu128) :
    les extensions de TRELLIS.2 ne s'y construisent pas (mesuré le 2026-12-30). `MAX_JOBS` borne ninja, que
    torch lance sinon sur tous les cœurs — plusieurs Go par fichier CUDA, à côté des services."""
    from wama.common.manifests.builtin.library import (authored_vendor_manifest, program_folder,
                                                       required_library_keys)
    variables, folders = {}, []
    for required in required_library_keys(key):
        body = (authored_vendor_manifest(required) or {}).get('body') or {}
        vendor = (body.get('install') or {}).get('vendor') or {}
        if vendor.get('build_env'):
            root = program_folder(vendor['engine'])
            variables.update({name: str(root / path) for name, path in vendor['build_env'].items()})
            folders.append(str((root / vendor['executable']).parent))
    if not variables:
        return {}
    python = Path(_environment_python(_environment(environment)))
    return {**variables, 'MAX_JOBS': str(max(1, (os.cpu_count() or 1) // 4)),
            'PATH': os.pathsep.join([*folders, str(python.parent), os.environ.get('PATH', '')])}


def library_pip_options(lib) -> tuple:
    """`(constraints, no_deps)` d'une librairie du registre, tels que `pip install` les reçoit —
    lus par TOUTE installation de la route (`install_library`, la construction d'un environnement).
    `constraints.pip` : versions du venv que l'installation ne doit pas déplacer (cf.
    `pip_constraint_errors`) — déclarées au manifeste, projetées au registre, et enfin LUES ;
    `constraints.no_deps` : installer SANS les dépendances (cf. validate_library_body)."""
    declared = lib.constraints or {}
    return list(declared.get('pip') or []), bool(declared.get('no_deps'))


def install_library(key: str, apply: bool = False, via: str = '', environment: str = '',
                    progress=None, reinstall: bool = False) -> dict:
    """
    Installe UNE librairie depuis son registre (`common.models.Library`) — la JONCTION
    manifeste→pip qui manquait (2026-08-31) : le kind `library` projetait le registre
    (`write_back_library`), mais rien ne reliait `pip_spec`/`is_allowed` aux exécuteurs.

    Contrat (WAMA_MANIFEST_ARCHITECTURE §7 + ROADMAP §16.7) :
      • `apply=False` (défaut) = PLAN sans aucun effet ;
      • `is_allowed` (décision humaine, jamais posée par une projection) obligatoire ;
      • verrous syntaxiques (`pip_spec_error` : nom PyPI + pin exact) + kill switch ;
      • ORIGINE FIGÉE (`install.origin`, 2026-12-08) : un dépôt GitHub à un commit, une roue d'une
        version GitHub à son empreinte, un index d'une source déclarée (`library_origin_error`) ;
        l'origine CONSTATÉE après coup doit être la déclarée (`origin_mismatch`), et une
        distribution à la bonne version mais d'une autre origine se réinstalle seule ;
      • l'installation réelle est SIMULÉE d'abord et refusée si elle déplaçait un paquet déjà
        installé (`pip_install_packages`, `moved_refusal`, 2026-12-02) — ou si, rien ne bougeant,
        l'état qui en résulterait rompait une exigence qui tient (`rupture_refusal`, 2026-12-08) ;
      • post-étape : `patches/apply_patches.py` rejoué après toute installation réelle ;
      • version CONSTATÉE après coup (importlib.metadata) — un « pip ok » ne suffit pas — et ses
        modules COMPILÉS importés dans l'environnement (`probe_compiled`, 2026-12-09) : c'est ce qui
        dépend de ce contre quoi elle a été construite ;
      • `reinstall` (un administrateur, 2026-12-09) : la RÉÉCRIRE à la version déclarée depuis son
        origine déclarée, seule et reconstruite sans le cache de pip, même déjà là — le geste de
        réparation d'une installation cassée ; la simulation et ses refus valent comme pour une autre ;
      • MULTI-VENV (2026-12-06) : installe dans un ENVIRONNEMENT déclaré
        (`scripts/wama_services.sh`) — `environment`, sinon celui que la librairie déclare
        (`Library.targets` : `install.environments` du manifeste, l'environnement de référence
        par défaut), au spécificateur qu'elle y déclare ; un environnement Windows se lit, il ne
        s'écrit pas (`environment_action_refusal`). Le plan dit aussi la version présente dans
        chaque AUTRE environnement (`elsewhere`) : WAMA connaît tous ses venvs ;
      • un environnement déclaré PAS ENCORE CONSTRUIT se construit (`environment_builder` : photo
        du principal par liens durs, pile torch/CUDA figée, librairies autorisées qui s'y
        déclarent, patches, sonde) — son plan sous `build`, l'avancement par `progress(status)` ;
      • un environnement à part CONSTRUIT, où elle déplacerait ou romprait quelque chose, se MET À JOUR
        d'un bloc (`environment_builder.update_environment`, 2026-12-29) : tout ce qui s'y déclare,
        d'une commande, essayé d'abord — son plan sous `update`. Jamais le principal, qui ne bouge pas.
    """
    from wama.common.models import Library
    from wama.common.services.library_index import environment_version
    from wama.common.utils.service_supervision import (declared_environments,
                                                       environment_action_refusal,
                                                       reference_environment)

    lib = Library.objects.filter(key=key).first()
    if lib is None:
        return {'ok': False, 'library': key,
                'error': "librairie absente du registre — ingérer son manifeste d'abord "
                         "(write_back_library)"}
    if lib.vendor:
        # Librairie que pip ne sait pas installer (ROADMAP D-a) : même contrat, autre exécuteur.
        # Son clone vit hors des venvs (`BACKEND_VENDOR_DIR`), le même pour tous les environnements.
        from .vendor_installer import install_vendor
        return install_vendor(lib, apply=apply, via=via)
    targets = lib.targets()
    reference = reference_environment()
    environment = environment or lib.home_environment()
    if targets and environment not in targets:
        return {'ok': False, 'library': key, 'environment': environment,
                'error': f"« {key} » ne se déclare pas dans l'environnement « {environment} » "
                         f"(manifeste : install.environments — déclarés : {', '.join(targets)})"}
    spec = (targets.get(environment) or lib.pip_spec or '').strip()
    constraints, no_deps = library_pip_options(lib)
    isolated, build_env = library_build_isolation(lib), library_build_env(key, environment)
    origin = lib.origin or {}
    err = (pip_spec_error(spec) or ' ; '.join(pip_constraint_errors(constraints))
           or (f"origine refusée : {library_origin_error(origin)}"
               if library_origin_error(origin) else ''))
    if err:
        return {'ok': False, 'library': key, 'error': err}
    # Ce qu'elle REQUIERT (`requires` du manifeste : ce qu'elle apporte de neuf, posé d'abord —
    # `settle_brought_first`, 2026-12-24) passe avant elle, par la même route que la voie vendor.
    # Une librairie que l'administrateur n'a pas autorisée n'installe pas non plus ses requises.
    from .vendor_installer import install_required_libraries
    required, required_error = install_required_libraries(key, apply and lib.is_allowed, via,
                                                          environment)
    if required_error:
        return {'ok': False, 'library': key, 'requires': required, 'error': required_error}

    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.services.library_index import environment_distribution
    nom_dist, version_cible = spec_distribution(spec), spec.partition('==')[2]
    constat = environment_version(nom_dist, environment)
    # L'ORIGINE constatée (2026-12-08) : à la bonne version mais d'une autre origine que celle
    # déclarée, la distribution se réinstalle seule — sinon ce que le manifeste déclare n'est pas
    # ce qui tourne.
    present = environment_distribution(nom_dist, environment) if constat == version_cible else None
    mismatch = origin_mismatch(present, origin) if present is not None else ''
    # Une RÉINSTALLATION demandée ne vaut que pour une distribution déjà là, à la version déclarée :
    # absente ou à une autre version, c'est une installation comme une autre.
    again = bool(reinstall) and constat == version_cible
    refusal = environment_action_refusal(environment)
    # Un environnement déclaré qui attend sa construction (multi-venv, marche 5) : l'installer, c'est
    # le construire — le même geste, la même décision humaine.
    from wama.common.utils.service_supervision import environment_built

    from .environment_builder import (build_environment, build_plan, update_environment,
                                      update_plan)
    unbuilt = bool(refusal) and environment in declared_environments() \
        and not environment_built(environment)
    build = build_plan(environment, asked=key) if unbuilt else {}
    to_build = unbuilt and not build.get('refusal')
    plan = {'library': key, 'spec': spec, 'installed_version': constat,
            'already_satisfied': constat == version_cible and not mismatch and not again,
            'reinstall': again,
            'constraints': constraints,
            'no_deps': no_deps,
            'build_isolation': isolated,
            'origin': origin,
            'origin_mismatch': mismatch,
            'allowed': lib.is_allowed,
            'environment': environment,
            'venv': refusal or _environment_python(environment),
            # Ce que les AUTRES environnements en portent — un venv Windows compris, lu sans y
            # rien exécuter : la même distribution de deux venvs n'est jamais confondue.
            'elsewhere': {name: version for name in declared_environments() if name != environment
                          for version in [environment_version(nom_dist, name)] if version},
            'post_step': "patches/apply_patches.py rejoué après installation réelle"}
    if required:
        plan['requires'] = required
    if unbuilt:
        plan['build'] = build

    if not apply and to_build:
        # Le venv n'existe pas encore : ce qu'il portera de DIFFÉRENT du principal est la
        # simulation de la commande COMPLÈTE de la construction (`build_plan` : `moved`,
        # `undeclared`, `ruptures`) — jamais cette librairie simulée seule (2026-12-07).
        return {'ok': True, 'plan': plan, 'would_install': True}
    if not apply:
        # Le PLAN est visible sans allowlist — le verrou ne gate que l'EXÉCUTION.
        # ⚠ Depuis le 2026-09-07 il SIMULE au lieu de seulement comparer deux numéros : c'est
        # la seule façon de voir ce que l'installation traînerait avec elle (cf.
        # `simuler_installation`). Une simulation qui échoue ne condamne pas le plan — elle
        # est REPORTÉE telle quelle, l'appelant décide.
        plan['simulation'] = simuler_installation(spec, constraints=constraints, no_deps=no_deps,
                                                  environment=environment, origin=origin,
                                                  reinstall=bool(mismatch) or again,
                                                  build_isolation=isolated, build_env=build_env)
        # Ce que l'installation REFUSERAIT aussi, rien ne bougeant (`pip_install_packages`) — pour une
        # installation qui aurait LIEU : déjà là, depuis son origine, elle ne lance pas pip (mesuré le
        # 2026-12-08 : descript-audiotools, présente, se disait « romprait tensorflow »).
        # Ses propres exigences que ses requises poseront d'abord ne sont pas des ruptures
        # (`supplied_ruptures_excepted`, 2026-12-24).
        plan['ruptures'] = ([] if plan['already_satisfied']
                            else supplied_ruptures_excepted(
                                simulated_ruptures(plan['simulation'], environment), spec,
                                [r['key'] for r in required]))
        if (environment != reference and not refusal and not plan['already_satisfied']
                and (moved_packages(plan['simulation'], spec) or plan['ruptures'])):
            # Ce que cette librairie seule déplacerait, l'environnement entier le reçoit d'un bloc.
            plan['update'] = update_plan(environment, asked=key)
        return {'ok': True, 'plan': plan,
                'would_install': not plan['already_satisfied']
                or any(r.get('would_install') for r in required)}

    if not lib.is_allowed:
        return {'ok': False, 'library': key, 'plan': plan,
                'error': "is_allowed=False — l'installation exige une décision humaine "
                         "explicite (allowlist, ROADMAP §16.7) : manage.py install_library "
                         f"{key} --allow --apply"}
    if unbuilt and not to_build:
        # Ni pip ni journal : l'environnement attend une construction que la route ne peut pas
        # mener maintenant (une autre en cours, un verrou de la route…) — et elle dit pourquoi.
        return {'ok': False, 'library': key, 'plan': plan, 'environment': environment,
                'error': f"{refusal} — {build['refusal']}"}

    patches = None
    if to_build:
        from .install_history import opened
        with opened('library', key, name=lib.name or key, via=via) as outcome:
            built = build_environment(environment, apply=True, progress=progress, plan=build)
            outcome.update({'ok': built['ok'], 'environment': environment,
                            'error': built.get('error', ''),
                            'built': {'linked': built.get('linked'), 'step': built.get('step', ''),
                                      'moved': len(built.get('moved') or [])}})
            if not built['ok']:
                return {'ok': False, 'library': key, 'plan': plan, 'build': built,
                        'environment': environment, 'error': built['error']}
            patches = built.get('patches')
            constat = environment_version(nom_dist, environment)
            outcome.update({'version': constat, 'installed': built.get('written') or [spec]})
        plan['build'] = built
    if constat != version_cible or mismatch or again:
        # Journal DATÉ (calendrier, couche « Installations ») : seul un appel RÉEL à pip s'y
        # inscrit — un plan, ou une version déjà satisfaite, n'installe rien.
        from .install_history import opened
        with opened('library', key, name=lib.name or key, via=via) as outcome:
            outcome.update({'environment': environment})
            res = pip_install_packages([spec], constraints=constraints, no_deps=no_deps,
                                       environment=environment, origin=origin,
                                       reinstall=bool(mismatch) or again,
                                       build_isolation=isolated, build_env=build_env)
            # La simulation que l'exécuteur a jouée AVANT pip : le plan d'une installation réelle
            # la porte comme celui d'un plan seul (la même clé).
            plan['simulation'] = res.get('simulation')
            if res.get('ruptures'):
                plan['ruptures'] = res['ruptures']
            updated = None
            if (not res.get('ok') and (res.get('moved') or res.get('ruptures'))
                    and environment != reference):
                updated = update_environment(environment, apply=True, progress=progress)
                plan['update'] = {**updated['plan'], 'step': updated.get('step', ''),
                                  'models': updated.get('models') or []}
                res = ({'ok': True, 'written': updated['written']} if updated['ok']
                       else {**res, 'error': updated['error']})
            if not res.get('ok'):
                outcome.update({'ok': False, 'error': res.get('error')})
                answer = (environment_answer(spec, res['simulation'])
                          if res.get('moved') and environment == reference else None)
                return {'ok': False, 'library': key, 'error': res.get('error'), 'plan': plan,
                        **({'moved': res['moved']} if res.get('moved') else {}),
                        **({'environment_answer': answer} if answer else {})}
            patches = (updated or res).get('patches') or _replay_patches(environment)
            constat = environment_version(nom_dist, environment)
            written = environment_distribution(nom_dist, environment) if constat == version_cible else None
            error = ''
            if constat != version_cible:
                error = (f"pip a répondu ok mais la version constatée est {constat!r} "
                         f"(attendu {version_cible!r})")
            elif written is not None and origin_mismatch(written, origin):
                error = (f"pip a répondu ok mais la distribution est "
                         f"{origin_mismatch(written, origin)} — pas l'origine déclarée")
            else:
                error = probe_compiled(nom_dist, environment)
            if error:
                outcome.update({'ok': False, 'error': error})
                return {'ok': False, 'library': key, 'plan': plan, 'patches': patches,
                        'error': error}
            outcome.update({'ok': True, 'version': version_cible,
                            'installed': res.get('written') or [spec]})

    lib.record_installed(environment, version_cible)
    return {'ok': True, 'library': key, 'installed': patches is not None,
            'version': version_cible, 'environment': environment, 'patches': patches,
            'plan': plan}


def library_requirers(key: str, dist_name: str = '', environment: str = '') -> dict:
    """Qui a encore BESOIN de la librairie `key` (distribution `dist_name`, la clé par défaut) :
    `{'packages': [...], 'manifests': [...]}` — les distributions INSTALLÉES du venv qui la
    déclarent dans leurs dépendances, et les manifestes du corpus qui la REQUIÈRENT
    (`requires` : `{kind: library, key}`). Vide : la retirer ne casse rien de déclaré. Les
    paquets sont ceux de l'ENVIRONNEMENT `environment` (référence par défaut)."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name

    from wama.common.services.library_index import environment_distributions

    wanted = canonicalize_name(dist_name or key)
    packages = set()
    for dist in environment_distributions(environment):
        own = canonicalize_name(dist.metadata.get('Name') or '')
        if not own or own == wanted:
            continue
        for line in dist.requires or []:
            try:
                req = Requirement(line)
            except InvalidRequirement:
                continue
            # Une dépendance d'« extra » (`; extra == "…"`) n'est pas tirée par défaut.
            if canonicalize_name(req.name) == wanted and 'extra' not in str(req.marker or ''):
                packages.add(dist.metadata.get('Name'))
    manifests = []
    corpus = Path(__file__).resolve().parents[3] / 'manifests'
    for path in sorted(corpus.rglob('*.json')):
        try:
            manifest = json.loads(path.read_text(encoding='utf-8'))
        except Exception:
            continue
        refs = manifest.get('requires') if isinstance(manifest, dict) else None
        if any(isinstance(r, dict) and r.get('kind') == 'library' and r.get('key') == key
               for r in refs or []):
            manifests.append(str(path.relative_to(corpus)).replace('\\', '/'))
    return {'packages': sorted(packages), 'manifests': manifests}


def uninstall_library(key: str, apply: bool = False, via: str = '', environment: str = '') -> dict:
    """
    DÉSINSTALLE une librairie du registre — le pendant d'`install_library` (2026-10-23, demande de
    Fabien : retirer AirLLM « proprement, par les mécanismes de WAMA » ; rien ne le permettait,
    et `un_write_back_library` refuse justement de retirer du registre une librairie installée).

    Même contrat qu'à l'installation : `apply=False` = PLAN sans effet ; kill switch ; journal
    daté (`opened`, action `uninstall`) ; état CONSTATÉ après coup. Un seul paquet retiré, le sien
    — jamais ses dépendances, partagées par le venv. REFUSÉ tant qu'un paquet installé ou un
    manifeste du corpus en a besoin (`library_requirers`) : on ne casse pas en silence ce qui
    l'importe. Le registre garde sa ligne (`is_installed=False`) et perd son autorisation
    (`is_allowed=False`) : la réinstaller redemande une décision. Une librairie VENDORISÉE (clone
    au commit) n'est pas couverte ici — le dire plutôt que retirer à moitié.

    MULTI-VENV (2026-12-06) : retire de l'ENVIRONNEMENT `environment` (par défaut celui où la
    librairie vit, `Library.home_environment` — comme l'installation). Le registre ne perd son
    autorisation que quand plus aucun environnement ne porte la librairie.
    """
    import subprocess

    from wama.common.models import Library
    from wama.common.services.library_index import environment_version
    from wama.common.utils.service_supervision import (declared_environments,
                                                       environment_action_refusal)

    lib = Library.objects.filter(key=key).first()
    if lib is None:
        return {'ok': False, 'library': key, 'error': "librairie absente du registre"}
    if lib.vendor:
        return {'ok': False, 'library': key,
                'error': "librairie vendorisée : sa désinstallation n'est pas encore une route"}
    from wama.common.manifests.builtin.library import spec_distribution
    # Le même venv que l'installation vise par défaut (`Library.home_environment`) : « Retirer » sur
    # une librairie qui ne vit que dans un environnement à part la retire de là, pas de la référence.
    environment = environment or lib.home_environment()
    dist = spec_distribution(lib.targets().get(environment) or lib.pip_spec or key) or key
    constat = environment_version(dist, environment)
    requirers = library_requirers(key, dist, environment=environment)
    refusal = environment_action_refusal(environment)
    plan = {'library': key, 'distribution': dist, 'installed_version': constat,
            'requirers': requirers, 'environment': environment,
            'venv': refusal or _environment_python(environment),
            'post_step': "patches/apply_patches.py rejoué après le retrait"}
    if requirers['packages'] or requirers['manifests']:
        return {'ok': False, 'library': key, 'plan': plan,
                'error': "encore requise : " + ', '.join(requirers['packages']
                                                        + requirers['manifests'])}
    if not apply:
        return {'ok': True, 'plan': plan, 'would_uninstall': constat is not None}
    if os.environ.get(PIP_KILL_SWITCH_ENV):
        return {'ok': False, 'library': key, 'plan': plan,
                'error': f"opérations pip désactivées ({PIP_KILL_SWITCH_ENV} posé)"}
    if refusal and constat is not None:
        return {'ok': False, 'library': key, 'plan': plan, 'error': refusal}

    patches = None
    if constat is not None:
        from .install_history import opened
        with opened('library', key, name=lib.name or key, action='uninstall', via=via) as outcome:
            outcome.update({'environment': environment})

            from wama.common.utils.service_supervision import environment_service, service_at_rest

            from .environment_builder import environment_written
            with environment_written(environment) as busy:
                try:
                    with service_at_rest('' if busy else environment_service(environment)):
                        proc = None if busy else subprocess.run(
                            [_environment_python(environment), '-m', 'pip', 'uninstall', '-y', dist],
                            capture_output=True, text=True, timeout=600)
                        if proc is not None and proc.returncode == 0:
                            patches = _replay_patches(environment)
                except RuntimeError as exc:         # le service n'a pas pu être mis au repos
                    busy = str(exc)
            if busy or proc.returncode != 0:
                error = busy or (proc.stderr or proc.stdout or '').strip()[-500:]
                outcome.update({'ok': False, 'error': error})
                return {'ok': False, 'library': key, 'plan': plan, 'error': error}
            still = environment_version(dist, environment)
            if still is not None:
                error = f"pip a répondu ok mais {dist} {still} est toujours installé"
                outcome.update({'ok': False, 'error': error})
                return {'ok': False, 'library': key, 'plan': plan, 'error': error}
            outcome.update({'ok': True, 'version': constat})

    lib.record_installed(environment, '')
    if not any(lib.installed_in(name) for name in declared_environments()):
        lib.is_allowed = False
        lib.save(update_fields=['is_allowed'])
    return {'ok': True, 'library': key, 'uninstalled': patches is not None,
            'version': constat, 'environment': environment, 'patches': patches, 'plan': plan}


#: Les gestes d'une librairie qu'une DEMANDE dispatche (2026-11-08, `WAMA_VOLETS §2` point 2) :
#: le PLAN (`install_library(apply=False)`, simulation pip comprise — lecture seule), l'installation
#: et le retrait, par les pilotes de la ligne de commande. Et (2026-12-08, accord de Fabien)
#: « Chercher les contraintes (librarian) » d'une MISE À JOUR qui déplacerait des paquets
#: (`library_updates.settle`, la mesure du rôle `librarian`) : des simulations, rien d'installé —
#: mais ce qu'elle mesure devient ce que « Mettre à jour » appliquera, d'où le droit d'un
#: administrateur. Et (2026-12-09, accord de Fabien) « Réinstaller » : la même installation, la
#: version déclarée RÉÉCRITE et reconstruite (`install_library(reinstall=True)`, la forme de
#: `install_library --reinstall`) — ses gardes sont celles de l'installation, rupture comprise.
LIBRARY_ACTIONS = ('plan', 'install', 'reinstall', 'uninstall', 'settle')

#: Les gestes qui ÉCRIVENT le venv de référence — réservés à un administrateur.
LIBRARY_WRITE_ACTIONS = ('install', 'reinstall', 'uninstall')
#: Les gestes réservés à un administrateur : ceux qui écrivent le venv, et celui qui prépare une
#: décision d'administrateur (la mise à jour).
LIBRARY_ADMIN_ACTIONS = LIBRARY_WRITE_ACTIONS + ('settle',)


def library_action_running(key: str):
    """L'avancement du geste EN COURS sur la librairie `key` (None : aucun) — la garde qui fait
    rejoindre un re-clic (`request_library_action`), lue aussi par une décision qui attend."""
    from wama.common.utils.task_progress import progression_en_cours

    from ..tasks import LIBRARY_CACHE_PREFIX
    return progression_en_cours(LIBRARY_CACHE_PREFIX + (key or '').strip())


def busy_reason(key: str) -> str:
    """Pourquoi une DÉCISION sur la librairie `key` doit attendre ('' : rien) : un geste en cours
    (« Simuler », « Chercher les contraintes »…) — `request_library_action` le REJOINDRAIT et ne
    ferait rien du geste demandé (le piège que `dev_routes` garde déjà, 2026-12-08)."""
    if not library_action_running(key):
        return ''
    return "un geste est déjà en cours sur cette librairie : décider une fois qu'il est fini"


def request_library_action(key: str, action: str, *, user=None, via: str = '',
                           environment: str = '') -> dict:
    """
    DEMANDE d'un geste sur une librairie du registre — corps UNIQUE du bouton de la page des
    librairies et de l'outil de l'assistant (le pendant de `request_install` pour les modèles).

    Pourquoi une tâche, même pour le plan : la simulation pip va jusqu'à 300 s
    (`simuler_installation`), une installation davantage, et un processus web est coupé à 120 s
    (`gunicorn_conf.timeout`). La tâche exécute les MÊMES pilotes que `manage.py install_library`
    / `uninstall_library` ; elle publie son état au cache (`LIBRARY_CACHE_PREFIX`), que la page
    relit, et le journal daté (`InstallEvent`) garde ce que pip a réellement fait.

    Le droit : lire le plan, comme lire la file des propositions (développeur ou administrateur,
    garde de la vue) ; installer ou retirer, un ADMINISTRATEUR seul (« les devs proposent, les
    admins valident », `ROADMAP §29` b). La demande d'un administrateur EST la décision humaine que
    `--allow` porte à la ligne de commande (Fabien, 2026-11-08 : « si je suis administrateur et que
    je fais la demande, pourquoi devrais-je confirmer ? ») : elle pose `is_allowed` avant le
    dispatch. La projection d'un manifeste, elle, ne le pose toujours jamais.

    Retourne, sans jamais lever :
      {'ok': True, 'started': True, 'library', 'action', 'task_id'}
      {'ok': True, 'already_running': True, 'library', 'progress'}   # un re-clic REJOINT
      {'ok': False, 'reason': 'unknown_action'|'not_found'|'forbidden'|'nothing_to_settle', 'error'}
    """
    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import Library
    from wama.common.utils.task_progress import publier_progression

    from ..tasks import INSTALL_TTL, LIBRARY_CACHE_PREFIX, library_action_task

    key = (key or '').strip()
    if action not in LIBRARY_ACTIONS:
        return {'ok': False, 'reason': 'unknown_action',
                'error': f"geste inconnu « {action} » (attendus : {', '.join(LIBRARY_ACTIONS)})"}
    lib = Library.objects.filter(key=key).first()
    if lib is None and action == 'install' and is_admin_tier(user):
        lib = _register_from_corpus(key)
    if lib is None:
        return {'ok': False, 'reason': 'not_found',
                'error': f"« {key} » absente du registre des librairies"}
    if action in LIBRARY_ADMIN_ACTIONS and not is_admin_tier(user):
        return {'ok': False, 'reason': 'forbidden',
                'error': ("chercher les contraintes d'une mise à jour est réservé à un administrateur"
                          if action == 'settle' else
                          "installer ou retirer une librairie est réservé à un administrateur")}
    environment = (environment or '').strip()
    if action == 'settle':
        from .library_updates import settle_target
        environment, refusal = settle_target(lib, environment)
        if refusal:
            return {'ok': False, 'reason': 'nothing_to_settle', 'error': refusal}
    if environment:
        from wama.common.utils.service_supervision import declared_environments
        if environment not in declared_environments():
            return {'ok': False, 'reason': 'unknown_environment',
                    'error': f"environnement inconnu « {environment} » (déclarés : "
                             f"{', '.join(declared_environments())})"}
    running = library_action_running(key)
    if running:
        return {'ok': True, 'already_running': True, 'library': key, 'progress': running}
    if action in ('install', 'reinstall') and not lib.is_allowed:
        Library.objects.filter(pk=lib.pk).update(is_allowed=True)
    # L'ENVIRONNEMENT visé est publié AVANT l'envoi, la tâche le relit au cache (`library_action_task`)
    # — jamais un argument de plus dans le message, qu'un worker pas encore relancé refuserait.
    shown = {'library': key, 'action': action, 'environment': environment,
             'status': 'en attente d’un worker'}
    publier_progression(LIBRARY_CACHE_PREFIX + key, None, 'QUEUED', shown, INSTALL_TTL)
    task = library_action_task.delay(key, action, getattr(user, 'pk', None), via)
    # « En cours » publié AVANT la prise en charge : un second clic rejoint cette tâche au lieu
    # d'en enfiler une autre (la garde de `progression_en_cours`, Celery disant la tâche en attente).
    publier_progression(LIBRARY_CACHE_PREFIX + key, task.id, 'RUNNING', shown, INSTALL_TTL)
    return {'ok': True, 'started': True, 'library': key, 'action': action, 'task_id': task.id,
            **({'environment': environment} if environment else {})}


def _register_from_corpus(key: str):
    """La ligne de registre d'une librairie que le CORPUS déclare et que cette instance n'a pas encore
    projetée, ou None. Le plan d'un modèle dit « installer la librairie » de toute librairie connue —
    du registre ou du corpus — et la demande répondait « absente du registre » (2026-12-04, demucs).
    L'administrateur qui demande l'installation fait le geste : la projection est celle de la route
    (`ingest.write_back`, ses pertes refusées), et ne pose jamais `is_allowed`."""
    from wama.common.manifests.corpus import corpus_manifests
    from wama.common.manifests.ingest import write_back
    from wama.common.models import Library
    manifest = next((m for path, m in corpus_manifests('library')
                     if (m.get('key') or path.stem) == key), None)
    if manifest is None:
        return None
    try:
        write_back(manifest, apply=True)
    except Exception:
        logger.warning("librairie %s du corpus non projetée", key, exc_info=True)
        return None
    return Library.objects.filter(key=key).first()


def library_action_state(key: str) -> dict:
    """Où en est le dernier geste sur la librairie `key` : l'état que sa tâche a publié (`state`
    RUNNING / SUCCESS / FAILURE, plus le résultat du pilote), `{}` s'il n'y en a pas. Un « en
    cours » dont Celery ne dit plus la tâche vivante (worker tué) se lit INTERROMPU, jamais en
    cours. Lu par la page des librairies et par l'outil `get_library_action`."""
    from django.core.cache import cache

    from wama.common.utils.task_progress import progression_en_cours

    from ..tasks import LIBRARY_CACHE_PREFIX
    cache_key = LIBRARY_CACHE_PREFIX + (key or '').strip()
    state = cache.get(cache_key) or {}
    if state.get('state') == 'RUNNING' and not progression_en_cours(cache_key):
        state = dict(state, state='FAILURE', ok=False,
                     error="tâche interrompue : son worker ne la porte plus")
    return state


def _required_keys(manifest, kind: str) -> list:
    return [ref['key'] for ref in (manifest or {}).get('requires') or ()
            if isinstance(ref, dict) and ref.get('kind') == kind and ref.get('key')]


def app_needs(manifest, user=None) -> list:
    """Les BESOINS de modèle d'une app et ce qui y répond DÉJÀ (2026-12-04).

    Fabien : « une nouvelle app peut hériter des modèles déjà en place dans le model manager de WAMA.
    Dans ce cas, l'app doit tirer par elle-même tous les modèles en place en fonction de ses capacités
    déclarées. » Un besoin est ce que l'app déclare : un select de catalogue (`options_query`, affiné
    par `options_resolution`) — un par TÂCHE quand « auto » se tire par groupe (composer : musique,
    ambiances). `manifest` : celui de l'app, ou un brouillon ; rien n'y nomme une app.

    Une entrée par besoin : `field`, `label`, `task`, `models` (ce que l'app cite dans ce domaine),
    `served_by` (le modèle en place que « auto » tirerait pour `user`, distant autorisé compris — tiré
    par `resolve_model_choice`, et dont la route est finie), sinon `install` (UN des modèles cités : le
    défaut du select, sinon celui que le sélecteur préfère pour cette carte, sinon le premier cité), ou
    '' quand l'app n'en cite aucun : le besoin reste à pourvoir, WAMA ne devine pas."""
    from wama.common.manifests.builtin.app import _params_facet
    from wama.common.services.resource_governor import total_vram_gb
    from wama.common.utils.auto_model import (AUTO, FIELD_RESOLUTION_KEYS, RESOLUTION_KEYS,
                                              resolve_model_choice)
    from wama.common.utils.model_keys import catalog_key
    from wama.model_manager.models import EXECUTION_CLOUD, AIModel

    from .model_selector import domain_q
    # La facette normalisée (la forme historique « liste » comprise) ; un BROUILLON vient d'un LLM :
    # ce qui n'a pas la forme d'un champ est sauté — la validation du brouillon le dit, pas ce lecteur.
    facet = _params_facet(manifest) if isinstance(manifest, dict) else None
    schemas = facet.get('schemas') if isinstance(facet, dict) else None
    cited, out, seen = _required_keys(manifest, 'model'), [], []
    for field in (f for schema in (schemas.values() if isinstance(schemas, dict) else ())
                  for f in (schema if isinstance(schema, list) else ())
                  if isinstance(f, dict) and f.get('options_source') == 'catalog'):
        query = field.get('options_query')
        query = dict(query) if isinstance(query, dict) else {}
        resolution = field.get('options_resolution')
        # Les affinages qui nomment un champ (`FIELD_RESOLUTION_KEYS`) se lisent sur un élément :
        # sans lui, rien à exiger.
        query.update({k: v for k, v in (resolution if isinstance(resolution, dict) else {}).items()
                      if k in RESOLUTION_KEYS and k not in FIELD_RESOLUTION_KEYS and v})
        tasks = ([t.strip() for t in str(query.get('task') or '').split(',') if t.strip()]
                 if field.get('options_auto') == 'group' else [])
        for spec in [{**query, 'task': task} for task in tasks] or [query]:
            identity = (field.get('name'), spec)
            if identity in seen:                      # le même select, porté par deux schémas
                continue
            seen.append(identity)
            domain = domain_q(spec)
            source = spec.get('source') or ''
            # Les modèles cités de CE besoin : le filtre STRICT du domaine (`domain_q`, celui du tirage),
            # pas la liste du select (`catalog_options`), qui retombe sur la liste non filtrée quand rien
            # ne correspond — un test d'appartenance ne s'en contente pas. Parmi eux, ceux qu'on peut
            # INSTALLER : disponibles et locaux (un distant sert sans rien installer, à la demande).
            rows = (AIModel.objects.filter(domain, model_key__in=cited) if domain is not None
                    else AIModel.objects.none())
            inside = set(rows.values_list('model_key', flat=True))
            local = set(rows.filter(is_available=True).exclude(execution=EXECUTION_CLOUD)
                        .values_list('model_key', flat=True))
            models = [key for key in cited if key in inside]
            installable = [key for key in models if key in local]

            def draw(**more):
                key = resolve_model_choice(AUTO, spec={**spec, 'user': user, **more}, fallback='')
                return catalog_key(key, source) if key and source else key or ''

            from wama.common.utils.auto_model import cloud_keys_for
            cloud = cloud_keys_for(field.get('options_cloud'), user, automatic=True,
                                   task=spec.get('task') or '')
            # Curseur au plus haut : la question est « lequel est en place ? », pas « lequel tient dans
            # la mémoire libre à cet instant ? ».
            served, unfinished = '', []
            while not served:
                key = draw(quality_intent=100, cloud_keys=cloud, exclude=list(unfinished))
                if not key or key in unfinished:
                    break
                if any(step.get('usable') is False for step in integration_steps([key])):
                    unfinished.append(key)            # téléchargé, sa route n'est pas finie
                else:
                    served = key
            install = ''
            if not served and installable:
                default = catalog_key(str(field.get('default') or ''), source)
                # L'espace de clés du DOMAINE pour les candidats : id nu quand une `source` le borne.
                bare = [key.split(':', 1)[1] if source and key.startswith(f'{source}:') else key
                        for key in installable]
                drawn = draw(candidates=bare, downloaded_only=False, prefer_loaded=False,
                             vram_budget_gb=total_vram_gb() or None)
                install = (default if default in installable else
                           drawn if drawn in installable else installable[0])
            out.append({'field': field.get('name'), 'label': field.get('label') or field.get('name'),
                        'task': spec.get('task') or '', 'models': models,
                        'served_by': served, 'install': install})
    return out


def due_models(manifest, needs) -> list:
    """Les modèles que l'app attend POUR FONCTIONNER, dans l'ordre de son manifeste : un par besoin que
    rien en place ne sert (`app_needs`), et chaque modèle cité hors de tout besoin — une étape le
    demande par sa clé exacte, aucun autre ne le remplace. Les autres s'installent à la demande, quand
    quelqu'un les choisit (`model_readiness.ensure_installed`)."""
    chosen = {need['install'] for need in needs if need['install']}
    elective = {key for need in needs for key in need['models']}
    return [key for key in _required_keys(manifest, 'model') if key in chosen or key not in elective]


def requirements_left(manifest, user=None, needs=None) -> list:
    """Ce qui reste à faire pour que ce qu'une app REQUIERT serve — une entrée par chose DUE
    (`due_models` : un besoin qu'un modèle en place sert ne doit rien) qui n'est pas prête,
    `[{kind, key, next_step, human_gesture, remaining}]` ; vide quand l'app peut tourner.
    Lecture seule, sur n'importe quel manifeste d'app : celui du corpus (le marcheur) ou un BROUILLON
    (la chaîne « dépôt → app », qui annonçait la seule librairie de son dépôt).

    Les lectures sont celles de la route, jamais une seconde : `plan_library_integration` pour une
    librairie (semée ? installée ?), `integration_steps` pour un modèle (manifeste, librairie du
    moteur, backend, essai)."""
    out = []
    try:
        from wama.tool_api import plan_library_integration
        for key in _required_keys(manifest, 'library'):
            plan = plan_library_integration(None, key)
            if plan.get('human_gesture'):
                out.append({'kind': 'library', 'key': key, 'next_step': plan['next_step'],
                            'human_gesture': plan['human_gesture'], 'remaining': []})
    except Exception:
        logger.warning("état des librairies requises illisible", exc_info=True)
    needs = app_needs(manifest, user) if needs is None else needs
    for need in needs:
        if not need['served_by'] and not need['install']:
            out.append({'kind': 'need', 'key': need['label'], 'next_step': NEED_UNMET,
                        'human_gesture': NEED_GESTURE, 'remaining': []})
    for step in integration_steps(due_models(manifest, needs)):
        out.append({'kind': 'model', 'key': step['model'], 'next_step': step['next_step'],
                    'human_gesture': step['human_gesture'], 'usable': bool(step.get('usable')),
                    'remaining': step.get('remaining') or []})
    return out


#: Un besoin que rien en place ne sert et pour lequel l'app ne cite aucun modèle.
NEED_UNMET = "aucun modèle en place n'y répond, et l'application n'en cite aucun"
NEED_GESTURE = "chercher un modèle de cette tâche (recherche du model manager), puis l'installer"


def ask_administrators_to_install(key: str, why: str, like=None) -> int:
    """Prévient les administrateurs qu'une LIBRAIRIE attend leur geste : celui qui en a besoin n'a pas
    le droit d'écrire le venv, et rien ne le leur disait (une PROPOSITION s'annonce,
    `proposals.announce`). `why` : pour quoi, en une phrase ; `like` : celui qui en a besoin — seuls
    les administrateurs de sa sorte de compte sont prévenus (`promotion_validators(like=…)`)."""
    from django.urls import reverse

    from wama.common.services.access_requests import promotion_validators
    from wama.common.utils.notifications import notify_in_app
    return notify_in_app(promotion_validators(like=like), 'promotion_requested',
                         f"Librairie à installer : « {key} »", body=why,
                         url=reverse('model_manager:libraries_catalog'),
                         object_type='library', object_id=key)


def _request_required_library(key: str, app_key: str, user) -> dict:
    """La librairie `key` qu'une app requiert, demandée POUR `user` par la route de la page des
    librairies (`request_library_action`) — rien à demander quand elle est là."""
    if not requirements_left({'requires': [{'kind': 'library', 'key': key}]}):
        return {'key': key, 'state': 'installée'}
    res = request_library_action(key, 'install', user=user, via='app_requirements')
    if res.get('ok'):
        return {'key': key, 'state': 'installation déjà en cours' if res.get('already_running')
                else 'installation enfilée (Celery)'}
    if res.get('reason') == 'forbidden':
        ask_administrators_to_install(key, f"L'application « {app_key} », demandée par {user}, en a besoin.",
                                      like=user)
        return {'key': key, 'state': 'attend un administrateur (prévenu)'}
    return {'key': key, 'ok': False, 'state': f"REFUSÉE ({res.get('reason')})", 'error': res.get('error')}


def install_requirements(app_key: str, apply: bool = False, *, manifest=None, user=None) -> dict:
    """
    Le MARCHEUR d'app (« application = modèles + librairies ») : lit ce que l'app REQUIERT
    (`corpus.app_manifest` : son manifeste du corpus, celui d'où elle est née au bac à sable —
    ou un brouillon, `manifest`) et DISPATCHE chaque référence vers son driver EXISTANT :

      • kind=library → `install_library` (plan/apply — allowlist `is_allowed` par lib) ; demandée
        par un compte (`user`), la demande de la page (`request_library_action`) : un administrateur
        l'installe, sinon les administrateurs sont prévenus ;
      • kind=model   → état du catalogue (plan) ; à l'exécution, la DEMANDE du bouton
        (`request_install`, voie `app_requirements`) : garde d'espace disque, idempotence,
        tâche Celery. Sans spec dérivable, le modèle reste au « téléchargement au premier
        usage » — signalé, jamais silencieux. Un CANDIDAT de prospection s'installe de même.

    Le marcheur n'invente RIEN : il n'installe que ce que les drivers savent installer,
    sous leurs propres gardes. `apply=False` (défaut) = plan complet sans effet.

    « Téléchargé » n'est pas « utilisable » (2026-12-03) : chaque modèle requis porte ce qui RESTE
    de sa route (`integration_steps`, la lecture de la fin d'une installation et d'un « Valider » —
    manifeste, librairie du moteur, backend, essai), et `not_usable` nomme ceux qui ne servent
    pas encore (`usable` faux). Et l'app en HÉRITE (2026-12-04, Fabien : « l'installation d'une
    application qui demande des modèles doit aussi en hériter ») : demandée par un compte, la route
    de chacun est MENÉE (`route_run.follow`), celle de la case « Mener jusqu'à l'usage ».

    BESOIN PAR BESOIN, pas modèle par modèle (2026-12-04, décision de Fabien) : le manifeste cite TOUT
    ce que l'app sait employer. Un besoin qu'un modèle en place sert n'installe rien — l'app propose et
    tire d'elle-même les modèles en place de son domaine ; là où rien ne répond, UN modèle s'installe
    (`app_needs`, `due_models`). Le reste vient à la demande (`on_demand`).

    ⚠ Jusqu'au 2026-10-10, l'exécution enfilait la tâche ELLE-MÊME (`install_catalog_task`,
    puis `dispatch_install`) : la garde d'espace disque, qui vivait alors dans la vue du bouton
    puis dans `request_install` (route unique du 19/09), ne l'a jamais couverte.
    """
    from wama.common.manifests.corpus import app_manifest
    from wama.model_manager.models import AIModel
    from wama.tool_api import MODEL_ROUTE

    from . import route_run
    from .model_selector import is_cloud
    if manifest is None:
        manifest = app_manifest(app_key)
    if manifest is None:
        return {'ok': False, 'app': app_key,
                'error': f"« {app_key} » n'est ni une app connue ni un manifeste d'app du corpus"}

    needs = app_needs(manifest, user)
    due = set(due_models(manifest, needs))
    libraries, models, autres = [], [], []
    for ref in manifest.get('requires') or []:
        kind, key = ref.get('kind'), ref.get('key')
        if kind == 'library' and apply and user is not None:
            libraries.append(_request_required_library(key, app_key, user))
        elif kind == 'library':
            libraries.append({'key': key, **install_library(key, apply=apply,
                                                             via='app_requirements')})
        elif kind == 'model':
            row = AIModel.objects.filter(model_key=key).first()
            if row is None:
                models.append({'key': key, 'state': 'ABSENT du catalogue — sync_models ?'})
            elif row.is_downloaded:
                models.append({'key': key, 'state': 'téléchargé'})
            elif is_cloud(row):
                models.append({'key': key, 'state': 'servi à distance'})     # rien à télécharger
            elif key not in due:
                models.append({'key': key, 'state': 'à la demande', 'on_demand': True})
            else:
                spec = None if row.is_proposed else spec_for_catalog_row(row)
                if spec is None and not row.is_proposed:
                    models.append({'key': key,
                                   'state': "non téléchargé — pas de spec dérivable "
                                            "(téléchargement au premier usage)"})
                elif not apply:
                    models.append({'key': key, 'state': 'non téléchargé',
                                   'would_install': (spec or {}).get('ref') or key})
                else:
                    res = request_install(key, user=user, via='app_requirements')
                    if res.get('started'):
                        models.append({'key': key, 'state': 'installation enfilée (Celery)',
                                       'task_id': res['task_id']})
                    elif res.get('already_running'):
                        models.append({'key': key, 'state': 'installation déjà en cours'})
                    elif res.get('ok'):
                        models.append({'key': key, 'state': 'rendu aux choix des applications'})
                    else:
                        blocked = res.get('blocked') or {}
                        models.append({'key': key, 'ok': False,
                                       'state': f"REFUSÉ ({res.get('reason')})",
                                       'error': blocked.get('error') or res.get('error')})
        else:
            autres.append(ref)   # function/dataset… : hors périmètre du marcheur, signalés

    # Ce qui reste de la route de chaque modèle que le catalogue connaît (une lecture par clé).
    known = [m['key'] for m in models
             if m['key'] in due and not str(m.get('state', '')).startswith('ABSENT')]
    left = {step['model']: step for step in integration_steps(known)}
    weights = dict(MODEL_ROUTE)['weights']
    for entry in models:
        step = left.get(entry['key'])
        if step:
            entry.update(usable=bool(step.get('usable')), next_step=step['next_step'],
                         human_gesture=step['human_gesture'],
                         route_remaining=step.get('remaining') or [])
            # Les poids seuls manquent : leur installation suffit, il n'y a pas de route à mener.
            if (apply and user is not None and not entry['usable'] and entry.get('ok', True)
                    and [r for r in entry['route_remaining'] if r != weights]):
                led = route_run.follow(entry['key'], user, via='app_requirements')
                entry['led'] = led['ok']
                if not led['ok']:
                    entry['not_led'] = led['error']
    not_usable = [m['key'] for m in models if m.get('usable') is False]
    ok = all(r.get('ok', True) for r in libraries + models)
    return {'ok': ok, 'app': app_key, 'apply': apply,
            'needs': needs, 'libraries': libraries, 'models': models,
            **({'not_usable': not_usable} if not_usable else {}),
            **({'led': [m['key'] for m in models if m.get('led')]} if apply and user else {}),
            **({'ignored': autres} if autres else {})}


def requirements_said(res: dict) -> list:
    """Une ligne par chose que le marcheur vient de demander ou qui reste due, en clair — la commande,
    la naissance d'une app et la chaîne « dépôt → app » la disent de même."""
    if res.get('error'):
        return [res['error']]
    out = [f"librairie {lib['key']} : {lib.get('state') or lib.get('error')}"
           for lib in res.get('libraries') or [] if lib.get('state') not in (None, 'installée')]
    for need in res.get('needs') or []:
        out.append(f"« {need['label']} »" + (f" ({need['task']})" if need['task'] else '') + ' : ' + (
            f"déjà servi par {need['served_by']}, rien à installer" if need['served_by']
            else f"rien en place, {need['install']} est le modèle à installer" if need['install']
            else f'{NEED_UNMET} — {NEED_GESTURE}'))
    if later := [m['key'] for m in res.get('models') or [] if m.get('on_demand')]:
        out.append(f"{len(later)} autre(s) modèle(s) à la demande, quand quelqu'un les choisira : "
                   + ', '.join(later))
    for model in res.get('models') or []:
        if model.get('on_demand'):
            continue
        due = model.get('error') or (
            'sa route est menée par WAMA' if model.get('led')
            else f"{model['next_step']} — étape suivante : {model['human_gesture']}"
            if model.get('human_gesture') else '')
        if due or model.get('state') not in ('téléchargé', 'servi à distance'):
            out.append(f"modèle {model['key']} : {model.get('state')}" + (f' ; {due}' if due else ''))
    return out
