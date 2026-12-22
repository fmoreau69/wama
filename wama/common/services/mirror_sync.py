r"""
Miroir incrémental d'une arborescence locale vers un espace distant — brique COMMUNE.

POURQUOI ICI (extrait le 2026-08-10)
====================================
Ce moteur vivait dans `model_manager/services/remote_backup.py`, câblé en dur sur
`AI-models/models/`. Au moment d'ajouter la sauvegarde des MÉDIAS, la règle
« zéro duplication » interdisait d'en recopier la boucle : elle est donc extraite
ici, et les deux domaines l'appellent — modèles (`remote_backup.backup_all_models`)
et médias (`common/services/media_backup.py`). Un troisième domaine s'y branchera
sans écrire une ligne de copie.

DOCTRINE — SENS UNIQUE, JAMAIS DE SUPPRESSION DISTANTE
======================================================
Ce n'est PAS un miroir d'état : on itère sur les fichiers LOCAUX uniquement. Un
fichier présent à distance et absent en local n'est jamais visité, donc jamais
supprimé. Le distant est une **archive cumulative**.

C'est voulu et structurant, pour deux raisons éprouvées :
  - côté modèles, après une conversion .pt → .onnx le local ne garde que le .onnx
    tandis que le distant conserve les deux formats ;
  - côté médias, le dossier `~Archives` du NAS (contenu antérieur mis de côté par
    Fabien le 2026-08-10) n'existe pas en local — il est donc préservé **par
    construction**, sans avoir besoin d'une liste d'exclusions.

N'ajoutez JAMAIS de passe de purge « pour synchroniser » : elle effacerait
précisément ce que cette archive existe pour conserver.

INCRÉMENTAL
===========
Un fichier déjà présent avec la MÊME TAILLE est sauté sans être relu. Indispensable :
côté modèles ~335 Go pour ~325 Go déjà distants, et chaque `stat()` sur un montage
réseau (9p/CIFS) coûte un aller-retour.

La taille — et non la date — parce que `copy2` préserve le mtime mais que les
horloges et les résolutions de mtime diffèrent entre ext4, 9p et le NAS : comparer
les dates produisait des recopies fantômes. Un fichier modifié à taille identique
échappe donc au miroir ; c'est un compromis assumé, `overwrite=True` force le resync.

LIENS SYMBOLIQUES INTERNES — REPRODUITS COMME LIENS, JAMAIS RECOPIÉS (2026-09-28)
================================================================================
Un cache HuggingFace porte chaque poids UNE fois dans `blobs/`, et une fois comme LIEN dans
`snapshots/<rev>/`. `is_file()` suit les liens : un dépôt sauvegardé pour la première fois par ce
moteur voyait donc chaque poids recopié une SECONDE fois (mesuré au distant : 58 Go de copies
pleines sur 4 dépôts — FastWan, MiniMax-Music3, ACE-Step, Minimax-h3). Les dépôts plus anciens,
eux, y portaient déjà de VRAIS liens, que le test « même taille » (qui suit le lien) sautait.
Désormais un lien dont la cible est un fichier DE LA SOURCE est REPRODUIT comme lien à la
destination quand elle l'accepte (le disque local : c'est ce qui permet au tirage de restaurer
des liens et non des doubles) ; sinon il est inscrit dans `LINKS_MANIFEST` à sa racine
(fusionné, jamais vidé), que le tirage relit pour le recréer.
⚠ MESURÉ le 28/09 : le partage distant (`\\vrlescot\SAVES`, 9p depuis WSL) EXPOSE les liens
anciens mais REFUSE d'en créer (`EPERM`) — pour la sauvegarde, le manifeste n'y est donc pas un
repli, c'est LE mécanisme. Un lien vers l'EXTÉRIEUR de la source garde l'ancien comportement (contenu copié) : il
n'y a pas d'autre copie de ce fichier dans l'archive.
⚠ Rectification du même jour : la première version DÉCRIVAIT tous les liens au lieu de les
reproduire, sur la foi d'une mesure fausse (« 115 Go distants pour 54 » — un `stat()` qui suivait
les liens distants). Appliquée au tirage, elle aurait laissé des snapshots VIDES.
"""

from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)

#: Au-delà, on cesse d'accumuler le détail : un summary sérialisé en cache Redis et
#: réaffiché dans l'UI ne doit pas enfler avec des milliers de lignes d'erreur.
MAX_ERRORS = 20

#: Publication de l'avancement tous les N fichiers — assez fin pour une barre fluide,
#: assez rare pour ne pas marteler Redis sur des dizaines de milliers de fichiers.
PROGRESS_EVERY = 200

#: Description des liens symboliques INTERNES d'un miroir (cf. docstring du module) :
#: `{chemin relatif du lien: valeur relative du lien}`, à la racine de chaque destination.
LINKS_MANIFEST = '.wama_links.json'


#: Racine de l'espace de sauvegarde, des deux côtés de la frontière WSL/Windows.
#: Le partage `\\vrlescot\SAVES` est monté sur `/mnt/shares/SAVES` côté WSL2.
_REMOTE_ROOT_WSL = "/mnt/shares/SAVES/DEEP_LEARNING"
_REMOTE_ROOT_WIN = r"\\vrlescot\SAVES\DEEP_LEARNING"


def _is_wsl() -> bool:
    proc_version = Path("/proc/version")
    try:
        return "microsoft" in proc_version.read_text().lower()
    except OSError:
        return False


def resolve_remote_root(subdir: str, env_var: str | None = None) -> str:
    """
    Chemin de l'espace distant pour un domaine (`MODELS`, `DB`, `MEDIAS`…).

    Auto-détecte le côté de la frontière plutôt que d'exiger une variable
    d'environnement : un chemin UNC est inutilisable depuis WSL2 tant que le partage
    n'est pas monté, et l'inverse vaut côté Windows. `env_var` reste prioritaire pour
    les cas particuliers (montage ailleurs, tests).

    Convention déjà appliquée par `backup_db` depuis le 27/07 ; centralisée ici le
    10/08 au moment d'ajouter les médias, pour ne pas en avoir une 3ᵉ copie.
    """
    if env_var:
        override = os.environ.get(env_var)
        if override:
            return override
    root = _REMOTE_ROOT_WSL if _is_wsl() else _REMOTE_ROOT_WIN
    return str(Path(root) / subdir) if _is_wsl() else f"{root}\\{subdir}"


def remote_is_available(remote_path) -> bool:
    """
    L'espace distant est-il utilisable EN ÉCRITURE, sans effet de bord ?

    Deux garde-fous, tous deux issus d'incidents réels :

    1. Un chemin UNC (`\\\\serveur\\partage`) hors Windows n'est pas résoluble tant que
       le partage n'est pas monté. Ne PAS tenter de le créer : Python fabriquerait un
       dossier nommé « \\\\vrlescot\\SAVES\\… » dans le répertoire courant. On désactive
       proprement à la place.

    2. On ne CRÉE jamais la racine distante ici. Créer un dossier dans une fonction
       qui s'appelle « est-ce disponible » est un effet de bord interdit — c'était la
       cause du dossier-poubelle. La racine doit préexister.
    """
    path = Path(remote_path)
    raw = str(remote_path)

    if (raw.startswith('\\\\') or raw.startswith('//')) and os.name != 'nt':
        logger.info(
            "[mirror_sync] Chemin UNC '%s' non monté hors Windows → sauvegarde désactivée. "
            "Pointer la variable d'environnement vers le point de montage.", raw
        )
        return False

    try:
        if not (path.exists() and path.is_dir()):
            return False
        probe = path / ".wama_test"
        probe.touch()
        probe.unlink()
        return True
    except OSError as exc:
        logger.warning("[mirror_sync] cible non inscriptible (%s) : %s", raw, exc)
        return False


def copy_file(source: Path, dest: Path) -> tuple[bool, float, str | None]:
    """
    PRIMITIVE DE COPIE UNIQUE du projet : crée les dossiers parents et copie.
    → (succès, Mo, erreur).

    Publique et non préfixée : `RemoteBackupService._copy_one` l'appelle aussi, pour que la
    sauvegarde PAR MODÈLE et le miroir GLOBAL n'aient pas deux façons de copier un fichier.

    ⚠ Elle n'écrit JAMAIS à travers un lien (2026-12-22, revérification de l'entrée POINTÉE) :
    `copy2` suit le lien de `dest` et écrirait le fichier où il mène — le dossier connecté d'un
    utilisateur, au tirage d'une sauvegarde des médias (`light_inputs.point`). Refusé en le disant.
    """
    if dest.is_symlink():
        return False, 0.0, f"{dest.name} est un lien : on n'écrit jamais à travers"
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, dest)
        return True, dest.stat().st_size / (1024 * 1024), None
    except OSError as exc:
        return False, 0.0, str(exc)


def internal_link(path: Path, source_root: Path) -> str | None:
    """Valeur RELATIVE du lien si `path` est un lien symbolique vers un fichier situé DANS
    `source_root`, sinon None (pas un lien, lien cassé, ou cible extérieure — copiée alors)."""
    if not path.is_symlink():
        return None
    try:
        target = path.resolve(strict=True)
        target.relative_to(source_root.resolve())
    except (OSError, ValueError, RuntimeError):
        return None
    if not target.is_file():
        return None
    return os.path.relpath(target, path.parent.resolve())


def read_links_manifest(path: Path) -> dict:
    import json
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def write_links_manifest(dest_root: Path, links: dict) -> None:
    """FUSIONNE `links` dans le manifeste de `dest_root` — cumulatif comme le reste de
    l'archive : une entrée n'en sort jamais, même si le lien a disparu en local."""
    import json
    target = dest_root / LINKS_MANIFEST
    merged = read_links_manifest(target)
    merged.update(links)
    scratch = target.with_name(target.name + '.tmp')
    scratch.write_text(json.dumps(merged, indent=0, sort_keys=True), encoding='utf-8')
    os.replace(scratch, target)


def new_summary(remote_path) -> dict:
    """
    Squelette de compte rendu, partagé par les appelants pour publier un état initial
    cohérent avant même le premier fichier.

    `processed` fait partie du summary LUI-MÊME et pas seulement des dicts d'avancement :
    le résultat final est republié tel quel en fin de tâche, et sans cette clé l'UI
    retombait sur 0 → « Terminé — 0/1149 (0 %) » alors que tout avait été traité.
    """
    return {
        'success': False, 'total_files': 0, 'processed': 0, 'copied': 0,
        'skipped': 0, 'failed': 0, 'copied_mb': 0.0, 'errors': [],
        'linked': 0,     # liens internes décrits (sauvegarde) ou recréés (tirage)
        'remote_path': str(remote_path),
    }


def mirror_tree(source_root, dest_root, *, overwrite: bool = False, exclude=None,
                dry_run: bool = False, progress_cb=None, on_file=None,
                progress_every: int = PROGRESS_EVERY, keep_existing: bool = False,
                keep=None, follow_outside_links: bool = True) -> dict:
    """
    Réplique `source_root` vers `dest_root` en conservant l'arborescence relative.

    MOTEUR UNIQUE du projet : miroir global (modèles, médias, config), sauvegarde par
    modèle (via `on_file`) et TIRAGE (mêmes appels, source et destination inversées).

    Opération longue (des dizaines de milliers de fichiers sur un montage réseau) :
    à n'appeler QUE depuis une tâche Celery ou une commande, jamais dans le cycle
    requête/réponse.

    Args:
        source_root: racine à lire.
        dest_root:   racine à écrire (doit exister — voir `remote_is_available`).
        overwrite:   si True, recopie même les fichiers déjà présents (resync complet).
        keep_existing: si True, un fichier déjà présent à la destination n'est JAMAIS recopié,
                     quelle que soit sa taille — le TIRAGE d'une perte PARTIELLE (2026-10-27) :
                     sans lui, un fichier modifié depuis la sauvegarde (taille différente) serait
                     écrasé par sa version ancienne. Incompatible avec `overwrite`.
        keep:        callable(chemin relatif POSIX) -> bool : seuls les fichiers qu'il retient
                     voyagent — le tirage BORNÉ à ce que la base connaît encore
                     (`restore_backup --known-only`, 2026-10-28). None : tout.
        exclude:     noms de dossiers/fichiers à ignorer, comparés à CHAQUE segment du
                     chemin relatif. Sert au TIRAGE (`~Archives` ne doit pas revenir dans
                     `media/`) ; inutile au sens sauvegarde, où le dossier n'existe pas en
                     local et n'est donc jamais visité.
        dry_run:     compte ce qui SERAIT copié sans rien écrire. Indispensable au tirage,
                     où l'on veut mesurer l'écart avant de toucher à une installation.
        progress_cb: callable(dict) — avancement agrégé, tous les `progress_every` fichiers.
        follow_outside_links: False — un lien qui SORT de `source_root` n'est ni suivi ni copié
                     (2026-12-21 : l'entrée POINTÉE d'une card mène au dossier connecté de son
                     propriétaire, `light_inputs.point` ; ce fichier-là n'est pas à WAMA, et la
                     sauvegarde des médias en recopierait des Go). True, la règle d'avant : copié.
        on_file:     callable(source, dest, action, size_mb, error) par fichier, avec
                     action ∈ {'copied', 'skipped', 'failed', 'linked'}. Permet à un appelant
                     de produire un compte rendu détaillé sans réécrire le parcours.

    Liens symboliques INTERNES (docstring du module) : reproduits comme liens, décrits dans
    `LINKS_MANIFEST` seulement si la destination les refuse ; les manifestes trouvés dans la
    SOURCE (cas du tirage) font recréer les liens, et leurs chemins ne sont PAS recopiés même
    si une ancienne sauvegarde les y avait déposés comme fichiers pleins.

    Returns: dict de synthèse (clés de `new_summary`).
    """
    if overwrite and keep_existing:
        raise ValueError("`overwrite` et `keep_existing` s'excluent")
    summary = new_summary(dest_root)
    source_root = Path(source_root)
    dest_root = Path(dest_root)
    excluded = set(exclude or ())

    if not remote_is_available(dest_root):
        summary['errors'].append(f"Destination indisponible : {dest_root}")
        return summary
    if not source_root.is_dir():
        summary['errors'].append(f"Racine source introuvable : {source_root}")
        return summary

    # Phase 1 — inventaire de la SOURCE (disque rapide) : connaître le total AVANT de
    # copier permet un vrai pourcentage côté UI plutôt qu'un spinner aveugle.
    local_files, links, to_relink = [], {}, {}
    for path in source_root.rglob('*'):
        relative = path.relative_to(source_root)
        if excluded and excluded.intersection(relative.parts):
            continue
        if keep is not None and path.is_file() and not keep(relative.as_posix()):
            continue
        if path.name == LINKS_MANIFEST:
            # Tirage : les liens décrits par une sauvegarde se RECRÉENT, relatifs au dossier
            # du manifeste (la sauvegarde globale en pose un à la racine, celle d'un modèle
            # à la racine de SON dossier).
            if path.is_file():
                base = relative.parent
                for link_path, value in read_links_manifest(path).items():
                    to_relink[(base / link_path).as_posix()] = value
            continue
        value = internal_link(path, source_root)
        if value is not None:
            links[relative.as_posix()] = value
            continue
        if not follow_outside_links and path.is_symlink():
            continue
        if not path.is_file():
            continue
        local_files.append(path)
    if to_relink:
        local_files = [p for p in local_files
                       if p.relative_to(source_root).as_posix() not in to_relink]
    summary['total_files'] = len(local_files)
    if progress_cb:
        progress_cb(dict(summary, phase='copy', current=''))

    # Phase 2 — copie incrémentale.
    for index, source in enumerate(local_files, start=1):
        summary['processed'] = index   # compté AVANT tout `continue`
        dest = None
        try:
            dest = dest_root / source.relative_to(source_root)
            if dest.is_symlink():
                # Un lien de la destination (l'entrée POINTÉE d'une card, au tirage des médias) se
                # GARDE, même en resync : `dest.exists()` le suivrait, et la copie écrirait à travers.
                summary['skipped'] += 1
                if on_file:
                    on_file(source, dest, 'skipped', 0.0, None)
            elif not overwrite and dest.exists() and (
                    keep_existing or dest.stat().st_size == source.stat().st_size):
                summary['skipped'] += 1
                if on_file:
                    on_file(source, dest, 'skipped', dest.stat().st_size / (1024 * 1024), None)
            elif dry_run:
                # Compté comme « à copier » sans rien écrire : c'est ce chiffre que la
                # commande de tirage affiche avant de demander confirmation.
                summary['copied'] += 1
                summary['copied_mb'] += source.stat().st_size / (1024 * 1024)
                if on_file:
                    on_file(source, dest, 'copied', source.stat().st_size / (1024 * 1024), None)
            else:
                ok, size_mb, error = copy_file(source, dest)
                if ok:
                    summary['copied'] += 1
                    summary['copied_mb'] += size_mb
                    if on_file:
                        on_file(source, dest, 'copied', size_mb, None)
                else:
                    summary['failed'] += 1
                    if len(summary['errors']) < MAX_ERRORS:
                        summary['errors'].append(f"{source.name}: {error}")
                    if on_file:
                        on_file(source, dest, 'failed', 0.0, error)
        except (OSError, ValueError) as exc:
            # Un fichier disparu en cours de route (purge de rétention, tâche qui
            # nettoie) ne doit pas interrompre la sauvegarde des dizaines de milliers
            # d'autres : on compte l'échec et on continue.
            summary['failed'] += 1
            if len(summary['errors']) < MAX_ERRORS:
                summary['errors'].append(f"{source.name}: {exc}")
            if on_file:
                on_file(source, dest, 'failed', 0.0, str(exc))

        if progress_cb and (index % progress_every == 0 or index == summary['total_files']):
            try:
                current = str(source.relative_to(source_root))
            except ValueError:
                current = source.name
            progress_cb(dict(summary, phase='copy', current=current))

    # Phase 3 — liens internes : REPRODUITS comme liens là où la destination l'accepte (disque
    # local), DÉCRITS au manifeste là où elle le refuse (le partage distant : `EPERM`, mesuré le
    # 28/09). Un lien déjà présent — ou une copie pleine laissée par une ancienne passe, que
    # `dedup_remote_links` traite — n'est pas touché.
    refused = {}
    for relative, value in links.items():
        dest = dest_root / relative
        if dest.is_symlink() or dest.exists():
            continue
        summary['linked'] += 1
        if on_file:
            on_file(source_root / relative, dest, 'linked', 0.0, None)
        if dry_run:
            continue
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(value, dest)
        except OSError:
            refused[relative] = value
    if refused:
        try:
            write_links_manifest(dest_root, refused)
        except OSError as exc:
            summary['failed'] += len(refused)
            summary['errors'].append(f"{LINKS_MANIFEST}: {exc}")
    # Tirage : les liens qu'une destination n'avait pas pu porter reviennent depuis le manifeste.
    for relative, value in to_relink.items():
        dest = dest_root / relative
        if dest.exists() or dest.is_symlink():
            continue
        summary['linked'] += 1
        if dry_run:
            continue
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(value, dest)
        except OSError:
            # Pas de droit de créer un lien (Windows sans mode développeur) : une copie de la
            # cible, déjà rapatriée, rend le même fichier au prix de l'espace.
            ok, _, error = copy_file(dest.parent / value, dest)
            if not ok:
                summary['failed'] += 1
                if len(summary['errors']) < MAX_ERRORS:
                    summary['errors'].append(f"{dest.name}: {error}")

    summary['success'] = summary['failed'] == 0
    return summary


def purge_keep_latest(directory, pattern: str, keep: int) -> list[str]:
    """
    Ne conserve que les `keep` fichiers les plus récents de `directory` correspondant à
    `pattern` (glob). Le tri se fait sur le NOM, les noms étant horodatés — c'est plus fiable
    que le mtime, que `copy2` recopie depuis la source et que le NAS peut arrondir.

    Rotation par PURGE, à ne pas confondre avec le DÉCALAGE `.log.1 → .log.2` de
    `common/utils/log_rotation.py` : mécanismes distincts, motifs distincts.
    Partagée par `backup_db` (dumps) et `config_backup` (historique des secrets).
    """
    directory = Path(directory)
    if not directory.is_dir():
        return []
    files = sorted(directory.glob(pattern), key=lambda p: p.name, reverse=True)
    removed = []
    for old in files[keep:]:
        try:
            old.unlink()
            removed.append(old.name)
        except OSError:
            pass
    return removed


#: Suffixe de la clé qui garde la DERNIÈRE exécution terminée d'un miroir, SANS expiration.
LAST_RUN_SUFFIX = ':last'
#: Ce qu'on garde d'une exécution : un bilan, jamais la liste complète des erreurs.
_LAST_RUN_FIELDS = ('total_files', 'copied', 'skipped', 'failed', 'linked', 'copied_mb',
                    'remote_path')


def remember_last_run(cache_key: str, state: str, payload: dict) -> dict:
    """Garde le bilan de la dernière exécution TERMINÉE (succès, partiel, échec), sans expiration.

    L'avancement vit 24 h (`ttl`) : une sauvegarde lancée à la main plus d'un jour avant
    disparaissait de l'écran, qui ne disait plus rien — constat de Fabien, 2026-09-30, la ligne
    « Backup models » s'était effacée pendant que celle des médias, relancée chaque nuit,
    restait. Commun à tous les miroirs : la date et le bilan se lisent partout pareil."""
    from datetime import datetime, timezone

    from django.core.cache import cache
    record = {k: payload.get(k) for k in _LAST_RUN_FIELDS if k in (payload or {})}
    record.update(state=state, finished_at=datetime.now(timezone.utc).isoformat(timespec='seconds'))
    errors = (payload or {}).get('errors') or []
    if errors:
        record['errors'] = [str(e)[:200] for e in errors[:3]]
    cache.set(cache_key + LAST_RUN_SUFFIX, record, timeout=None)
    return record


def last_mirror_run(cache_key: str):
    """Bilan de la dernière exécution terminée d'un miroir, ou None s'il n'a jamais tourné."""
    from django.core.cache import cache
    return cache.get(cache_key + LAST_RUN_SUFFIX)


def run_mirror_job(runner, *, cache_key, task_id, label, ttl=24 * 3600):
    """
    Exécute un miroir en publiant son avancement dans le cache — enveloppe COMMUNE aux
    tâches Celery de sauvegarde (modèles, médias, config… et demain le tirage).

    Passer par le cache plutôt que par l'`AsyncResult` permet de retrouver une sauvegarde
    en cours après un simple F5 : le navigateur n'a plus le task_id.

    Args:
        runner: callable(progress_cb) -> summary. Le miroir proprement dit.
        cache_key: clé DISTINCTE par domaine — deux sauvegardes peuvent tourner ensemble
                   sans écraser mutuellement leur avancement.
        task_id: identifiant Celery, republié à chaque publication pour que la vue de
                 démarrage puisse vérifier auprès de Celery qu'une tâche est bien vivante.
        label: préfixe de journalisation.
    """
    # Brique commune (extraite le 2026-08-18 au 2ᵉ consommateur — install de modèles) :
    # `state`/`task_id` gagnent sur le payload, TTL, clé par domaine.
    from wama.common.utils.task_progress import publier_progression

    def publish(state: str, payload: dict):
        publier_progression(cache_key, task_id, state, payload, ttl)
        if state != 'RUNNING':
            remember_last_run(cache_key, state, payload)

    publish('RUNNING', {'phase': 'scan', 'total_files': 0, 'processed': 0,
                        'copied': 0, 'skipped': 0, 'failed': 0, 'copied_mb': 0.0, 'linked': 0})
    logger.info("[%s] démarrage", label)

    try:
        result = runner(lambda p: publish('RUNNING', p))
        publish('SUCCESS' if result['success'] else 'PARTIAL', result)
        logger.info(
            "[%s] terminé : +%s copiés, %s déjà présents, %s liens, %s échecs (%.1f Mo)",
            label, result['copied'], result['skipped'], result.get('linked', 0),
            result['failed'], result['copied_mb'],
        )
        return result
    except Exception as exc:
        logger.error("[%s] échec : %s", label, exc)
        publish('FAILURE', {'errors': [str(exc)]})
        raise
