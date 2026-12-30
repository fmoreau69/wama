"""
Route VENDOR de la route `library` — une librairie que pip ne sait pas installer (ROADMAP D-a,
décision de Fabien le 2026-09-30 : « uniformiser, universaliser au passage »).

La norme reste pip (`model_installer.install_library`). Cette voie ne sert qu'aux dépôts qui ne
sont PAS des paquets — MuseTalk, CodeFormer, TripoSR : pas de `setup.py`, le backend les lance
par chemin dans un sous-processus. Avant elle, chacun avait son script shell, qui clonait `main`
SANS épingle (`git pull --ff-only`) et réappliquait ses correctifs à la main, ou jamais.

SECONDE FORME (2026-12-26, demande de Fabien : la route des extensions Blender) : un PROGRAMME que son
éditeur publie en archive — Blender, l'hôte des extensions (`common/utils/blender_host`). Même contrat ;
seul le geste de pose change (télécharger, vérifier l'empreinte, déplier), et le marqueur écrit dans le
dossier tient lieu de `.git`.

Contrat — le même que la voie pip, verrou pour verrou :
  • la déclaration passe `vendor_spec_error` (dépôt « owner/name », commit EXACT, correctif
    sous `patches/`) — l'adresse se dérive de la source déclarée `github`, jamais d'une URL libre ;
  • `apply=False` (défaut) = PLAN sans aucun effet, lisible sans allowlist ;
  • `is_allowed` (décision humaine) obligatoire pour exécuter, kill switch commun ;
  • 🔴 une modification LOCALE que la déclaration n'explique pas (ni le correctif, ni un chemin
    `ignore`) n'est JAMAIS écrasée : l'installation s'arrête et la nomme. Un clone vendorisé a
    déjà porté des correctifs que personne n'avait exportés (MuseTalk, 7 fichiers, 07/09) ;
  • état CONSTATÉ après coup (`vendor_state`) — un « git ok » ne suffit pas ;
  • journal daté (`install_history`), cache des moteurs invalidé.
"""
from __future__ import annotations

import contextvars
import functools
import json
import os
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from django.conf import settings

from wama.common.manifests.builtin.library import (ARCHIVE_MARKER, program_folder, vendor_archives,
                                                   vendor_pin, vendor_spec_error)

#: Délai d'une opération git réseau (clone / fetch).
GIT_TIMEOUT = 900


def repo_root() -> Path:
    """Racine du dépôt WAMA — les correctifs déclarés sont relatifs à elle."""
    return Path(settings.BASE_DIR)


def vendor_dir(engine: str) -> Path:
    """Dossier du moteur vendorisé : racine DÉCLARÉE + nom du moteur (`vendor/README.md`)."""
    return Path(settings.BACKEND_VENDOR_DIR) / engine


def vendored_code_names(engine: str) -> dict:
    """`{chaîne: 'fichier:ligne'}` — les chaînes littérales du code vendorisé d'un moteur (tests
    exclus), à leur première occurrence ; `{}` pour un moteur qui n'est pas vendorisé.

    Ce qu'un moteur vendorisé lit dans son dossier de points de contrôle, il le NOMME
    (2026-11-07, ACE-Step 1.5 : `os.path.join(checkpoint_dir, "Qwen3-Embedding-0.6B")`,
    `"silence_latent.pt"`) — la preuve qu'un poids est un composant, que l'anatomie lit
    (`model_installer.anatomy_gaps`). Une chaîne, pas une exécution : le code n'est qu'analysé."""
    if not engine:
        return {}
    return _code_names(str(vendor_dir(engine)))


@functools.lru_cache(maxsize=32)
def _code_names(root: str) -> dict:
    import ast
    base, names = Path(root), {}
    if not base.is_dir():
        return names
    for path in sorted(base.rglob('*.py')):
        if 'tests' in path.parts or path.name.endswith('_test.py') or path.name.startswith('test_'):
            continue
        try:
            tree = ast.parse(path.read_text(encoding='utf-8', errors='replace'))
        except (SyntaxError, ValueError):
            continue
        where = path.relative_to(base).as_posix()
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str) \
                    and 0 < len(node.value) <= 200 and '\n' not in node.value:
                names.setdefault(node.value, f'{where}:{node.lineno}')
    return names


def repo_url(repo: str) -> str:
    """Adresse de clonage, dérivée de la source déclarée `github` (jamais écrite en dur)."""
    from wama.common.external_sources import base_url
    return f"{base_url('github')}/{repo}.git"


def _git(args, cwd=None, timeout=120):
    # `core.fileMode=false` : le clone vit sur /mnt/d, où chaque fichier paraît exécutable —
    # sans lui, `status` annonce tout le dépôt modifié (mesuré le 2026-09-30 sur MuseTalk).
    return subprocess.run(['git', '-c', 'core.fileMode=false', *args], cwd=cwd,
                          capture_output=True, text=True, timeout=timeout)


def _ignored(path: str, ignore) -> bool:
    return any(path == p.rstrip('/') or path.startswith(p.rstrip('/') + '/')
               for p in (ignore or []))


def _patch_files(patch_path: Path) -> set:
    """Chemins touchés par un correctif (lignes `diff --git a/X b/X`), l'ancien nom d'un fichier renommé compris."""
    files = set()
    try:
        for line in patch_path.read_text(encoding='utf-8', errors='replace').splitlines():
            if line.startswith('diff --git a/'):
                files.add(line.split(' b/', 1)[-1].strip())
            elif line.startswith('rename from '):
                files.add(line[len('rename from '):].strip())
    except OSError:
        pass
    return files


def _marker(root: Path) -> dict:
    try:
        return json.loads((root / ARCHIVE_MARKER).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _size(path: Path):
    try:
        return path.lstat().st_size
    except OSError:
        return None


def _archive_state(vendor: dict, root: Path) -> dict:
    """L'état d'une archive dépliée, dans le vocabulaire de `vendor_state` (`other_commit` : une autre
    version ; `head` : son empreinte). Ses fichiers ne se comparent à leur relevé que lorsqu'une autre
    version va les REMPLACER : les relire tous dépasse la minute sur `/mnt/d` (Blender, 6 672 entrées,
    mesuré le 2026-12-26), et un dossier conforme n'est jamais réécrit."""
    pin, marker = vendor_pin(vendor).lower(), _marker(root)
    state = {'dir': str(root), 'commit': pin, 'head': marker.get('sha256'), 'patch_applied': None,
             'local_changes': [], 'untracked': []}
    if not root.exists():
        state['verdict'] = 'absent'
        return state
    if not marker:
        # Un dossier que la route n'a pas posé : jamais écrasé.
        state['local_changes'] = [ARCHIVE_MARKER]
    elif state['head'] != pin:
        state['local_changes'] = sorted(name for name, size in marker['files'].items()
                                        if _size(root / name) != size)
    elif not (root / vendor['executable']).is_file():
        state['local_changes'] = [vendor['executable']]
    state['verdict'] = ('local_changes' if state['local_changes'] else
                        'conform' if state['head'] == pin else 'other_commit')
    return state


def vendor_state(vendor: dict, root: Path | None = None) -> dict:
    """État MESURÉ du clone d'un moteur vendorisé, confronté à sa déclaration.

    `verdict` :
      • 'absent'        — pas de clone ;
      • 'conform'       — au commit déclaré, correctif appliqué (s'il y en a un), rien d'autre ;
      • 'patch_missing' — au commit, propre, mais le correctif déclaré n'est pas appliqué ;
      • 'patch_outdated' — au commit, avec un correctif que la route a posé et que la déclaration a remplacé ;
      • 'other_commit'  — le clone est à un autre commit ;
      • 'local_changes' — des fichiers suivis diffèrent SANS que la déclaration l'explique.
    Les fins de ligne (CR) ne comptent pas : un clone passé par Windows les convertit, sans
    que le contenu change.
    """
    if vendor.get('archive'):
        return _archive_state(vendor, Path(root) if root else program_folder(vendor['engine']))
    root = Path(root) if root else vendor_dir(vendor['engine'])
    state = {'dir': str(root), 'commit': vendor.get('commit'), 'head': None,
             'patch_applied': None, 'local_changes': [], 'untracked': []}
    if not (root / '.git').exists():
        state['verdict'] = 'absent'
        return state

    head = _git(['rev-parse', 'HEAD'], cwd=root)
    state['head'] = head.stdout.strip() if head.returncode == 0 else None

    ignore = vendor.get('ignore') or []
    # `--numstat`, pas `--name-only` : ce dernier liste tout fichier dont l'empreinte a bougé
    # SANS calculer le contenu, donc ignore `--ignore-cr-at-eol` — mesuré le 2026-09-30, il
    # annonçait « modifiés » tous les fichiers d'un clone passé par Windows. Une ligne « 0 0 »
    # est un fichier qui ne diffère que par ses fins de ligne.
    changed = []
    for line in _git(['diff', '--ignore-cr-at-eol', '--numstat'], cwd=root).stdout.splitlines():
        added, deleted, path = (line.split('\t', 2) + ['', ''])[:3]
        if path and (added, deleted) != ('0', '0'):
            changed.append(path)
    patch = vendor.get('patch')
    explained = set()
    if patch:
        patch_path = repo_root() / patch
        rev = _git(['apply', '--reverse', '--check', '--ignore-whitespace', str(patch_path)],
                   cwd=root)
        state['patch_applied'] = rev.returncode == 0
        if state['patch_applied']:
            explained = _patch_files(patch_path)
        elif _laid_patch_holds(root):
            # Un correctif qui ÉVOLUE (2026-12-27, TripoSR) : ce que la route a posé n'est pas un travail à la main.
            state['patch_outdated'] = True
            explained = _patch_files(root / LAID_PATCH)
    state['local_changes'] = sorted(p for p in changed
                                    if p not in explained and not _ignored(p, ignore))
    porcelain = _git(['status', '--porcelain', '--untracked-files=all'], cwd=root).stdout
    state['untracked'] = sorted(line[3:] for line in porcelain.splitlines()
                                if line.startswith('??') and not _ignored(line[3:], ignore))

    if state['local_changes']:
        state['verdict'] = 'local_changes'
    elif state['head'] != vendor.get('commit'):
        state['verdict'] = 'other_commit'
    elif patch and state.get('patch_outdated'):
        state['verdict'] = 'patch_outdated'
    elif patch and not state['patch_applied']:
        state['verdict'] = 'patch_missing'
    else:
        state['verdict'] = 'conform'
    return state


def _actions_for(state: dict, vendor: dict) -> list:
    """Gestes que l'installation ferait, dans l'ordre — lisibles dans le PLAN."""
    verdict = state['verdict']
    if verdict == 'conform':
        return []
    if vendor.get('archive'):
        return ['unpack'] if verdict in ('absent', 'other_commit') else []
    if verdict == 'absent':
        actions = ['clone']
    elif verdict == 'other_commit':
        actions = ['fetch', 'checkout']
    elif verdict == 'patch_outdated':
        actions = ['remove_patch']
    else:
        actions = []
    if vendor.get('patch') and verdict != 'local_changes':
        actions.append('apply_patch')
    return actions


def _clone(vendor: dict, target: Path) -> None:
    """Clone au commit EXACT dans un dossier temporaire, renommé seulement au succès : un
    clone interrompu ne laisse jamais un moteur à moitié présent à sa place."""
    tmp = target.with_name(f'.{target.name}.partial-{os.getpid()}')
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        for args, timeout in ((['init', '--quiet'], 60),
                              (['remote', 'add', 'origin', repo_url(vendor['repo'])], 60),
                              # Récupérer LE commit, pas une branche : GitHub sert un SHA atteignable.
                              (['fetch', '--quiet', '--depth', '1', 'origin', vendor['commit']],
                               GIT_TIMEOUT),
                              (['checkout', '--quiet', '--detach', 'FETCH_HEAD'], 120)):
            proc = _git(args, cwd=tmp, timeout=timeout)
            if proc.returncode != 0:
                raise RuntimeError(f"git {args[0]} : {(proc.stderr or proc.stdout).strip()[-500:]}")
        os.replace(tmp, target)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _unpacked(archive: dict, folder: Path) -> Path:
    """Télécharge UNE archive déclarée dans `folder`, vérifie son empreinte, la déplie, et rend ce qu'elle
    contient — sans son dossier de tête (`blender-5.3.1-linux-x64/`). `filter='data'` refuse tout membre
    qui sortirait du dossier."""
    from wama.common.external_sources import proxies_for

    from .model_installer import declared_file_url, download_asset
    folder.mkdir()
    packed = folder / archive['file'].rsplit('/', 1)[-1]
    got = download_asset(declared_file_url(archive), str(packed), timeout=GIT_TIMEOUT,
                         sha256=archive['sha256'], proxies=proxies_for(archive['source']))
    if not got.get('ok'):
        raise RuntimeError(got.get('error') or 'téléchargement refusé')
    with tarfile.open(packed) as opened_archive:
        opened_archive.extractall(folder / 'tree', filter='data')
    tops = list((folder / 'tree').iterdir())
    return tops[0] if len(tops) == 1 and tops[0].is_dir() else folder / 'tree'


def _unpack(vendor: dict, target: Path) -> None:
    """Déplie les archives déclarées (`_unpacked`) à côté de `target`, qu'elles ne remplacent qu'au
    succès — la première, puis ses `additions` dans le même dossier."""
    tmp = target.with_name(f'.{target.name}.partial-{os.getpid()}')
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    try:
        first, *additions = vendor_archives(vendor)
        root = _unpacked(first, tmp / 'archive')
        for index, addition in enumerate(additions, 1):
            shutil.copytree(_unpacked(addition, tmp / f'addition-{index}'), root, symlinks=True,
                            dirs_exist_ok=True)
        if not (root / vendor['executable']).is_file():
            raise RuntimeError(f"« {vendor['executable']} » absent de l'archive dépliée")
        files = {(Path(folder) / name).relative_to(root).as_posix(): _size(Path(folder) / name)
                 for folder, _dirs, names in os.walk(root) for name in names}
        (root / ARCHIVE_MARKER).write_text(json.dumps(
            {'sha256': vendor_pin(vendor).lower(), 'files': files}), encoding='utf-8')
        if target.exists():
            os.replace(target, tmp / 'previous')
        try:
            os.replace(root, target)
        except OSError:
            if (tmp / 'previous').exists():
                os.replace(tmp / 'previous', target)
            raise
    except tarfile.TarError as exc:
        raise RuntimeError(f'archive : {exc}') from exc
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _checkout(vendor: dict, target: Path) -> None:
    has = _git(['cat-file', '-e', f"{vendor['commit']}^{{commit}}"], cwd=target)
    if has.returncode != 0:
        proc = _git(['fetch', '--quiet', 'origin', vendor['commit']], cwd=target,
                    timeout=GIT_TIMEOUT)
        if proc.returncode != 0:
            raise RuntimeError(f"git fetch : {(proc.stderr or proc.stdout).strip()[-500:]}")
    proc = _git(['checkout', '--quiet', '--detach', vendor['commit']], cwd=target)
    if proc.returncode != 0:
        raise RuntimeError(f"git checkout : {(proc.stderr or proc.stdout).strip()[-500:]}")


def _apply_patch(vendor: dict, target: Path) -> None:
    patch = repo_root() / vendor['patch']
    proc = _git(['apply', '--whitespace=nowarn', str(patch)], cwd=target)
    if proc.returncode != 0:
        raise RuntimeError(f"git apply : {(proc.stderr or proc.stdout).strip()[-500:]}")
    shutil.copyfile(patch, target / LAID_PATCH)


#: Le correctif POSÉ, gardé dans le `.git` du clone : ce qui permet de le retirer quand la déclaration en change.
LAID_PATCH = '.git/wama-patch.diff'


def _reverse_laid_patch(root: Path, *more):
    return _git(['apply', '--reverse', '--ignore-whitespace', '--whitespace=nowarn', *more, str(root / LAID_PATCH)],
                cwd=root)


def _laid_patch_holds(root: Path) -> bool:
    """Le correctif que la route a posé est-il en place, et SEUL dans ses fichiers ? Une ligne ajoutée à la main à un
    fichier corrigé ne s'emporte pas avec lui : une fois le correctif retiré, chaque fichier doit être celui du commit."""
    if not (root / LAID_PATCH).is_file() or _reverse_laid_patch(root, '--check').returncode != 0:
        return False
    with tempfile.TemporaryDirectory() as folder:
        for name in _patch_files(root / LAID_PATCH):
            copy = Path(folder) / name
            if (root / name).is_file():
                copy.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(root / name, copy)
        if _git(['apply', '--reverse', '--ignore-whitespace', '--whitespace=nowarn', str(root / LAID_PATCH)],
                cwd=folder).returncode != 0:
            return False
        for name in _patch_files(root / LAID_PATCH):
            committed = _git(['show', f'HEAD:{name}'], cwd=root)
            copy = Path(folder) / name
            left = copy.read_text(encoding='utf-8', errors='replace') if copy.is_file() else ''
            if left.replace('\r\n', '\n') != (committed.stdout if committed.returncode == 0 else ''):
                return False
    return True


def _remove_laid_patch(target: Path) -> None:
    proc = _reverse_laid_patch(target)
    if proc.returncode != 0:
        raise RuntimeError(f"git apply --reverse : {(proc.stderr or proc.stdout).strip()[-500:]}")


#: Les librairies dont l'installation est EN COURS dans ce fil — un `requires` circulaire
#: s'arrête au lieu de boucler.
_INSTALLING = contextvars.ContextVar('wama_vendor_installing', default=())


def _unclean_plan(res: dict, own_move_allowed: bool = False) -> str:
    """Ce qui empêche le PLAN `res` d'`install_library` d'être une installation propre — '' sinon :
    un refus de la route, un paquet déjà installé que la simulation déplacerait, une librairie
    présente qu'elle romprait (les lectures de l'exécuteur, `pip_install_packages`), une librairie
    bloquée par des modifications locales (voie vendor). Sauf `own_move_allowed` (la librairie que
    l'administrateur a autorisée, dont changer la version est l'objet de la demande) : la librairie
    ELLE-MÊME déjà là à une autre version, d'une autre origine, ou clonée à un autre commit — un
    changement que la seule demande d'une autre librairie n'autorise pas (Fabien, 2026-12-24 : « pas
    si ça […] change la version d'une librairie »)."""
    from .model_installer import moved_refusal, rupture_refusal
    if not res.get('ok'):
        return res.get('error') or 'refusée par la route'
    plan = res.get('plan') or {}
    if plan.get('blocked'):
        return plan['blocked']
    if plan.get('already_satisfied') or (plan.get('route') == 'vendor' and not plan.get('actions')):
        return ''
    # Un environnement qui attend sa construction : son plan n'a pas de simulation de la librairie
    # seule, mais celle de la construction entière (`build_plan`). Le construire est la décision de
    # l'administrateur qui l'a déclaré, jamais l'effet de la demande d'une autre librairie
    # (relecteur neuf du 2026-12-24, second passage : la requise était jugée propre sans rien simuler).
    build = plan.get('build') or {}
    if build.get('refusal'):
        return build['refusal']
    if build and not own_move_allowed:
        return (f"son environnement « {plan.get('environment') or '?'} » n'est pas encore construit : "
                "le construire est la décision d'un administrateur")
    if not own_move_allowed:
        state = plan.get('state') or {}
        if state.get('verdict') == 'other_commit':
            return (f"déjà clonée à un autre commit ({str(state.get('head') or '')[:12]}), la demande "
                    f"la passerait au commit {str(plan.get('commit') or '')[:12]}")
        installed, target = plan.get('installed_version'), str(plan.get('spec') or '').partition('==')[2]
        if installed and installed != target:
            return f"déjà installée en {installed}, la demande la passerait en {target or '?'}"
        if plan.get('origin_mismatch'):
            return f"déjà installée, la demande la réinstallerait : {plan['origin_mismatch']}"
    simulation = plan.get('simulation')
    moved = moved_refusal(simulation, plan.get('spec', '')) if simulation is not None else ''
    return moved or rupture_refusal(plan.get('ruptures'))


def _tree_needs_grant(key: str, seen=None) -> bool:
    """Une librairie que `key` requiert, de proche en proche, attend-elle encore son autorisation ?"""
    from wama.common.manifests.builtin.library import required_library_keys
    from wama.common.models import Library
    seen = set() if seen is None else seen
    for required in required_library_keys(key):
        if required in seen:
            continue
        seen.add(required)
        if (Library.objects.filter(key=required, is_allowed=False).exists()
                or _tree_needs_grant(required, seen)):
            return True
    return False


def _batch_refusal(key: str, via: str, environment: str = '') -> str:
    """Le LOT ENTIER que la demande d'installer `key` installerait — elle et ses requises, de proche
    en proche — planifié et SIMULÉ avant le premier geste : '' s'il s'installe proprement, sinon la
    première raison (relecteur neuf du 2026-12-24 : la boucle vérifiait puis installait chaque
    requise tour à tour, la librairie demandée n'étant simulée qu'après — une troisième requise qui
    déplaçait une version laissait les deux premières autorisées et installées). ⚠ Chaque plan est
    simulé contre l'environnement ACTUEL, librairie par librairie — pas le lot en une commande (second
    relecteur, même jour) : deux requises qui apportent la même distribution à des versions
    incompatibles passent ici ; l'exécution refuse alors la seconde (`pip_install_packages`), après
    la première. `environment` : celui où la librairie demandée s'installe."""
    from .model_installer import install_library
    res = install_library(key, apply=False, via=via, environment=environment)
    # Les requises d'abord : un refus de leur route est la cause de ce que la librairie demandée dirait.
    pending = list((res.get('plan') or {}).get('requires') or [])
    while pending:
        summary = pending.pop(0)
        if summary.get('unclean'):
            return f"librairie requise « {summary['key']} » : {summary['unclean']}"
        pending.extend(summary.get('requires') or [])
    reason = _unclean_plan(res, own_move_allowed=True)
    return f"« {key} » : {reason}" if reason else ''


def install_required_libraries(key: str, apply: bool, via: str, environment: str = '') -> tuple:
    """Les librairies que `key` REQUIERT (`requires` de son manifeste, 2026-11-13), installées —
    ou planifiées — AVANT elle, par la même route (`install_library`, pip ou vendor). Rend
    `(résumés, erreur)` ; la première requise qui échoue à l'exécution arrête tout. Appelée par les
    DEUX voies depuis le 2026-12-24 : une librairie pip déclare aussi ce qu'elle apporte de neuf,
    posé avant elle (`model_installer.settle_brought_first`). Au plan, chaque résumé dit aussi ce
    qui empêcherait une requise de s'installer proprement (`unclean`) et ce qu'elle requiert à son
    tour (`requires`).

    `apply` n'est vrai que pour une librairie AUTORISÉE (`is_allowed`, les deux voies le passent
    ainsi) : la demande d'installer `key` autorise alors ce qu'elle requiert — décision de Fabien,
    2026-12-24 : « une demande d'installation autorise ses librairies requises » (vécu : audio-separator,
    ses quatre requises validées, l'installation s'arrêtait sur la première, `is_allowed=False`). La
    validation les a déjà dites à l'administrateur (« En validant, vous acceptez : installe d'abord… »,
    `library_acceptances`). Une requise que sa propre route refuse (spécification, origine…) arrête
    toujours tout.
    ⚠ Et seulement quand le LOT s'installe PROPREMENT (Fabien, le même jour : « pas si ça casse
    quelque chose ou change la version d'une librairie. Dans ce cas, on doit investiguer, tester en
    bac à sable, s'assurer que ça passe avec ou sans patch avant d'installer ») : dès qu'une requise
    attend son autorisation, le lot entier — la librairie demandée et ses requises, de proche en
    proche — est SIMULÉ d'abord (`_batch_refusal`) ; une requise qui déplacerait une version,
    romprait une librairie présente ou changerait de version elle-même, et rien n'est autorisé ni
    installé : tout s'arrête, et la raison le dit. Une requise autorisée par la demande dont
    l'installation échoue ensuite — ou lève — perd son autorisation. `environment` : celui de la
    librairie demandée, pour la simulation du lot (ses requises s'installent dans le leur)."""
    from wama.common.manifests.builtin.library import required_library_keys
    from wama.common.models import Library

    from .model_installer import install_library
    done, stack = [], _INSTALLING.get()
    if apply and not stack and _tree_needs_grant(key):
        refusal = _batch_refusal(key, via, environment)
        if refusal:
            return done, (f"{refusal} — rien n'est autorisé ni installé : à investiguer (bac à "
                          "sable, avec et sans correctif) avant toute installation")
    for required in required_library_keys(key):
        if required in stack:
            return done, f"requires circulaire : {' → '.join((*stack, key, required))}"
        # Le lot a été simulé ci-dessus (la demande de plus haut l'a fait pour une requise imbriquée).
        granted = apply and Library.objects.filter(key=required, is_allowed=False).update(is_allowed=True)
        token = _INSTALLING.set((*stack, key))
        try:
            res = install_library(required, apply=apply, via=via or f'requires:{key}')
        except Exception:
            if granted:
                Library.objects.filter(key=required).update(is_allowed=False)
            raise
        finally:
            _INSTALLING.reset(token)
        summary = {'key': required, 'ok': res.get('ok'), 'error': res.get('error'),
                   'would_install': res.get('would_install'), 'installed': res.get('installed')}
        if not apply:
            plan = res.get('plan') or {}
            summary['unclean'] = _unclean_plan(res, own_move_allowed=bool(plan.get('allowed')))
            summary['requires'] = plan.get('requires') or []
        done.append(summary)
        if not res.get('ok') and apply:
            if granted:
                Library.objects.filter(key=required).update(is_allowed=False)
            return done, f"librairie requise « {required} » : {res.get('error')}"
    return done, ''


def install_vendor(lib, apply: bool = False, via: str = '') -> dict:
    """Installe (plan/apply) une librairie VENDORISÉE du registre — appelé par
    `model_installer.install_library` quand `Library.vendor` est renseigné. Les librairies
    qu'elle REQUIERT passent d'abord (`install_required_libraries`)."""
    from .model_installer import PIP_KILL_SWITCH_ENV

    key, vendor = lib.key, dict(lib.vendor or {})
    err = vendor_spec_error(vendor)
    if err:
        return {'ok': False, 'library': key, 'error': f"install.vendor : {err}"}
    # Une librairie que l'administrateur n'a pas autorisée n'installe pas ses requises (la voie pip
    # passe la même condition) : c'est sa demande qui les autorise.
    required, required_error = install_required_libraries(key, apply and lib.is_allowed, via)
    if required_error:
        return {'ok': False, 'library': key, 'requires': required, 'error': required_error}
    if vendor.get('patch') and not (repo_root() / vendor['patch']).is_file():
        return {'ok': False, 'library': key,
                'error': f"correctif déclaré introuvable : {vendor['patch']}"}

    target = (program_folder if vendor.get('archive') else vendor_dir)(vendor['engine'])
    state = vendor_state(vendor, target)
    pin, archive = vendor_pin(vendor), vendor.get('archive')
    from .model_installer import declared_file_url
    plan = {'library': key, 'route': 'vendor', 'repo': vendor.get('repo', ''),
            'url': declared_file_url(archive) if archive else repo_url(vendor['repo']), 'commit': pin,
            'patch': vendor.get('patch'), 'dir': str(target), 'state': state,
            'actions': _actions_for(state, vendor), 'allowed': lib.is_allowed,
            'requires': required}
    if state['verdict'] == 'local_changes':
        plan['blocked'] = ("modifications locales NON déclarées — jamais écrasées : les exporter "
                           "en correctif (`patches/`) et le déclarer, ou les retirer à la main")

    if not apply:
        return {'ok': True, 'plan': plan,
                'would_install': bool(plan['actions']) or any(r['would_install'] for r in required)}

    if os.environ.get(PIP_KILL_SWITCH_ENV):
        return {'ok': False, 'library': key, 'plan': plan,
                'error': f"installations désactivées ({PIP_KILL_SWITCH_ENV} posé)"}
    if not lib.is_allowed:
        return {'ok': False, 'library': key, 'plan': plan,
                'error': "is_allowed=False — l'installation exige une décision humaine "
                         "explicite (allowlist, ROADMAP §16.7) : manage.py install_library "
                         f"{key} --allow --apply"}
    if plan.get('blocked'):
        return {'ok': False, 'library': key, 'plan': plan,
                'error': plan['blocked'] + f" : {', '.join(state['local_changes'][:10])}"}
    if state['verdict'] == 'other_commit' and state['patch_applied']:
        # Changer de commit sous un correctif appliqué le ferait porter par un code qu'il ne
        # vise pas : on ne devine pas l'ordre des gestes, on le demande.
        return {'ok': False, 'library': key, 'plan': plan,
                'error': "le clone est à un autre commit AVEC le correctif appliqué — retirer le "
                         "correctif à la main (git apply --reverse) avant de changer de commit"}

    # Un programme publié se nomme par sa version ; un dépôt, par son commit.
    version = (lib.version or pin) if archive else pin
    if plan['actions']:
        from .install_history import opened
        with opened('library', key, name=lib.name or key, via=via) as outcome:
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                if 'unpack' in plan['actions']:
                    _unpack(vendor, target)
                elif 'clone' in plan['actions']:
                    _clone(vendor, target)
                elif 'checkout' in plan['actions']:
                    _checkout(vendor, target)
                if 'remove_patch' in plan['actions']:
                    _remove_laid_patch(target)
                if 'apply_patch' in plan['actions']:
                    _apply_patch(vendor, target)
            except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
                outcome.update({'ok': False, 'error': str(exc)})
                return {'ok': False, 'library': key, 'plan': plan, 'error': str(exc)}
            final = vendor_state(vendor, target)
            if final['verdict'] != 'conform':
                error = f"état constaté après installation : {final['verdict']}"
                outcome.update({'ok': False, 'error': error})
                return {'ok': False, 'library': key, 'plan': plan, 'state': final,
                        'error': error}
            outcome.update({'ok': True, 'version': version[:12]})
        _code_names.cache_clear()             # le code a changé : ce qu'il nomme aussi
        from wama.common.manifests.builtin.library import forget_vendor_engines
        forget_vendor_engines()               # et quels moteurs le corpus déclare
        from wama.common.utils.download_calls import forget_readings
        forget_readings()                     # et ce qu'il télécharge ou écrit
        try:
            from wama.common.backends.manager import invalidate_engine_cache
            invalidate_engine_cache()
        except Exception:
            pass

    lib.is_installed = True
    lib.installed_version = version
    lib.save(update_fields=['is_installed', 'installed_version'])
    return {'ok': True, 'library': key, 'installed': bool(plan['actions']),
            'version': version[:12], 'plan': plan}
