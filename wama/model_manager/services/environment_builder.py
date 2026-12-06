"""Construire le venv d'un ENVIRONNEMENT déclaré — multi-venv, marche 5 (2026-12-06).

La route des librairies déclare un environnement à part quand celui de référence ne peut pas
accueillir une librairie (`model_installer.environment_answer`, `install.environments` du
manifeste, ajouté à `WAMA_ENVIRONMENTS` quand un administrateur valide). Ce module le CONSTRUIT,
selon les décisions de Fabien du 2026-11-11 (`INFRA_WSL_VS_WINDOWS §Plan multi-venv`) :

  1. un venv COMPLET, créé par le Python de base de la référence (même version de Python) ;
  2. la PHOTO du principal : chaque fichier de son `site-packages` relié par LIEN DUR — rien n'est
     copié (15 Go, 169 326 fichiers mesurés le 2026-12-06), et un fichier remplacé d'un côté ne
     touche pas l'autre (pip efface avant d'écrire, `apply_patches` remplace : aucune écriture SUR
     PLACE dans un venv lié) ; `bin/` relié aussi, ses scripts réécrits vers le nouveau Python ;
  3. les SURCHARGES : les librairies déclarées dans cet environnement (et autorisées), installées
     par le `pip install` de la route (`run_pip_install`), où les déplacements sont l'objet même du
     venv neuf — sauf la PILE FIGÉE (`local_build_pins` : torch et CUDA), passée en contraintes ;
  4. les patches du venv rejoués avec son Python (`_replay_patches`) ;
  5. une SONDE positive (`probe_environment`) : WAMA démarre dans ce venv (`django.setup()`), et
     chaque librairie déclarée s'y importe DEPUIS ce venv.

Pendant la construction le venv porte `BUILDING_MARKER` (`environment_built` le dit non construit) ;
un échec retire ce que la construction a posé — des liens, jamais un fichier du principal.
Déclenché par `install_library` (installer une librairie dans un environnement pas encore
construit le construit), donc par le bouton de la page, l'outil de l'assistant et la commande.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

#: Combien de fichiers reliés entre deux annonces d'avancement.
PROGRESS_EVERY = 5000


def local_build_pins(environment: str = '') -> list:
    """La PILE FIGÉE d'un environnement (référence par défaut) — ce qu'un venv construit de sa photo
    ne déplace JAMAIS : les distributions installées en version LOCALE (`2.9.1+cu128`, construites
    pour cette machine, absentes de PyPI) et ce qu'elles épinglent exactement (`==`), à leur version
    installée. MESURÉE, jamais listée : le 2026-12-06, torch / torchaudio / torchvision `+cu128`,
    les quinze `nvidia-*-cu12` et `triton` que torch épingle (`INFRA §Venvs isolés` : un paquet qui
    fait re-résoudre torch le ramène de 2.9.1 à 2.2.2 et emporte numpy et CUDA)."""
    from packaging.requirements import InvalidRequirement, Requirement
    from packaging.utils import canonicalize_name
    from packaging.version import InvalidVersion, Version

    from wama.common.services.library_index import environment_distributions

    installed, local = {}, []
    for dist in environment_distributions(environment):
        name = (dist.metadata or {}).get('Name')
        if not name:
            continue
        installed[canonicalize_name(name)] = (name, dist.version or '')
        try:
            if Version(dist.version or '').local:
                local.append(dist)
        except InvalidVersion:
            continue
    pins = {}
    for dist in local:
        pins[canonicalize_name(dist.metadata['Name'])] = None
        for line in dist.requires or ():
            try:
                req = Requirement(line)
            except InvalidRequirement:
                continue
            if req.marker and not req.marker.evaluate({'extra': ''}):
                continue
            if any(spec.operator == '==' for spec in req.specifier):
                pins[canonicalize_name(req.name)] = None
    return sorted(f'{installed[key][0]}=={installed[key][1]}' for key in pins if key in installed)


def environment_libraries(environment: str) -> list:
    """Les librairies AUTORISÉES qui se déclarent dans `environment` (`install.environments`), avec
    leur spécificateur pour lui : `[(Library, spec)]`. Une librairie non autorisée attend sa
    décision — la construction ne l'installe pas."""
    from wama.common.models import Library
    rows = Library.objects.filter(is_allowed=True).order_by('key')
    return [(lib, lib.environment_specs[environment]) for lib in rows
            if not lib.vendor and environment in (lib.environment_specs or {})]


def build_refusal(environment: str) -> str:
    """Pourquoi la route ne peut pas CONSTRUIRE le venv de `environment` ('' : elle le peut)."""
    from django.conf import settings

    from wama.common.utils.service_supervision import (BUILDING_MARKER, ENVIRONMENTS_FOLDER,
                                                       declared_environments, environment_built,
                                                       environment_site_packages,
                                                       reference_environment)
    from .model_installer import PIP_KILL_SWITCH_ENV

    declared = declared_environments()
    if environment not in declared:
        return f"environnement inconnu « {environment} » (scripts/wama_services.sh, WAMA_ENVIRONMENTS)"
    reference = reference_environment()
    if environment == reference:
        return f"« {environment} » est l'environnement de référence : c'est lui la photo"
    if os.name == 'nt':
        return "un venv Linux ne se construit que depuis WSL"
    if os.environ.get(PIP_KILL_SWITCH_ENV):
        return f"installations pip désactivées ({PIP_KILL_SWITCH_ENV} posé)"
    venv = declared[environment]
    if venv.parent.resolve() != (Path(settings.BASE_DIR) / ENVIRONMENTS_FOLDER).resolve():
        return (f"le venv de « {environment} » ({venv}) n'est pas sous {ENVIRONMENTS_FOLDER}/ : la "
                "route ne construit que ce qu'elle range")
    if environment_built(environment):
        return f"l'environnement « {environment} » est déjà construit ({venv})"
    if venv.exists() and any(venv.iterdir()) and not (venv / BUILDING_MARKER).exists():
        return (f"{venv} existe et n'est pas une construction de la route (pas de "
                f"{BUILDING_MARKER}) : rien n'y est touché")
    site = environment_site_packages(reference)
    if site is None:
        return f"le venv de référence « {reference} » n'a pas de site-packages"
    if os.stat(site).st_dev != os.stat(venv.parent if venv.parent.exists() else settings.BASE_DIR).st_dev:
        return (f"{venv.parent} n'est pas sur le disque du venv de référence : la photo se fait par "
                "liens durs, jamais par copie")
    return ''


def build_plan(environment: str) -> dict:
    """Le PLAN d'une construction, sans aucun effet : la photo, la pile figée, les librairies
    déclarées et ce que chacune déplacerait par rapport au principal (simulation dans la référence,
    pile figée en contraintes — c'est ce qui différera dans le venv neuf)."""
    from wama.common.utils.service_supervision import (declared_environments,
                                                       environment_site_packages,
                                                       reference_environment)
    from .model_installer import moved_packages, simuler_installation

    refusal = build_refusal(environment)
    reference = reference_environment()
    plan = {'environment': environment, 'refusal': refusal, 'reference': reference}
    if environment not in declared_environments():
        return plan
    plan['venv'] = str(declared_environments()[environment])
    plan['photo'] = str(environment_site_packages(reference) or '')
    if refusal:
        return plan
    pins = local_build_pins(reference)
    plan['frozen'] = pins
    plan['libraries'] = {}
    for lib, spec in environment_libraries(environment):
        simulation = simuler_installation(spec, constraints=pins, environment=reference)
        plan['libraries'][lib.key] = {
            'spec': spec, 'simulation_ok': bool(simulation.get('ok')),
            'error': simulation.get('error', ''),
            'overrides': [f"{m['paquet']} {m['installee']} → {m['deviendrait']}"
                          for m in moved_packages(simulation, spec)]}
    return plan


#: Fils qui relient (et retirent) en parallèle : sur `/mnt/d`, chaque opération attend le système
#: de fichiers de Windows. Mesuré le 2026-12-06 sur le venv de référence : ~45 liens/s un par un
#: (près d'une heure pour 169 326 fichiers), ~2 600 retraits/s à 32 fils.
WORKERS = 32


def _walk(root: Path):
    """`(dossiers, entrées)` relatifs à `root` : les dossiers à recréer, et les fichiers plus les
    liens symboliques vers un dossier (que `os.walk` nomme sans y descendre)."""
    folders, entries = [], []
    for folder, subfolders, names in os.walk(root):
        relative = Path(folder).relative_to(root)
        folders.append(relative)
        entries += [relative / name for name in names]
        entries += [relative / name for name in subfolders if (Path(folder) / name).is_symlink()]
    return folders, entries


def _by_depth(folders, deepest_first: bool = False) -> list:
    """Les dossiers groupés par profondeur : un niveau se traite en parallèle, après (ou avant) le
    précédent."""
    levels = {}
    for folder in folders:
        levels.setdefault(len(folder.parts), []).append(folder)
    return [levels[depth] for depth in sorted(levels, reverse=deepest_first)]


def link_tree(source: Path, target: Path, progress=None) -> int:
    """Relie par LIEN DUR chaque fichier de `source` sous `target` (dossiers créés, liens
    symboliques recréés tels quels, ce que `target` porte déjà gardé) — rend le nombre de fichiers
    reliés. Un lien dur partage le contenu sans le copier ; le supprimer ne touche pas l'autre."""
    from concurrent.futures import ThreadPoolExecutor

    folders, entries = _walk(source)

    def one(relative: Path) -> int:
        src, dst = source / relative, target / relative
        if os.path.lexists(dst):
            return 0
        if src.is_symlink():
            os.symlink(os.readlink(src), dst)
        else:
            os.link(src, dst)
        return 1
    linked = 0
    with ThreadPoolExecutor(WORKERS) as pool:
        for level in _by_depth(folders):
            list(pool.map(lambda r: (target / r).mkdir(parents=True, exist_ok=True), level))
        for done, count in enumerate(pool.map(one, entries), 1):
            linked += count
            if progress and done % PROGRESS_EVERY == 0:
                progress(done)
    return linked


def remove_tree(root: Path) -> None:
    """Retire `root` en parallèle : ses fichiers et liens, puis ses dossiers du plus profond au
    plus haut. Sur un venv relié, ce sont des LIENS : le contenu reste à l'autre venv."""
    from concurrent.futures import ThreadPoolExecutor

    folders, entries = _walk(root)
    with ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(lambda r: os.unlink(root / r), entries))
        for level in _by_depth(folders, deepest_first=True):
            list(pool.map(lambda r: os.rmdir(root / r), level))


def link_scripts(source_venv: Path, venv: Path) -> int:
    """`bin/` de la référence dans le venv neuf : ce que `venv` y a posé (python, activate) gardé,
    les exécutables reliés, un script dont la première ligne lance le Python de la référence
    RÉÉCRIT vers celui du venv neuf (un fichier neuf, jamais le lien modifié)."""
    count, old = 0, str(source_venv)
    target = venv / 'bin'
    for src in sorted((source_venv / 'bin').iterdir()):
        dst = target / src.name
        if os.path.lexists(dst):
            continue
        if src.is_symlink():
            os.symlink(os.readlink(src), dst)
        elif src.is_file():
            with open(src, 'rb') as handle:
                head = handle.readline()
            if head.startswith(b'#!') and old.encode() in head:
                data = src.read_bytes()
                dst.write_bytes(head.replace(old.encode(), str(venv).encode())
                                + data[len(head):])
                shutil.copymode(src, dst)
            else:
                os.link(src, dst)
        count += 1
    return count


PROBE = """
import importlib, json, os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django
django.setup()
failed, outside = {}, {}
for name in json.loads(sys.argv[1]):
    try:
        module = importlib.import_module(name)
    except Exception as exc:
        failed[name] = (type(exc).__name__ + ': ' + str(exc))[:300]
        continue
    where = os.path.realpath(getattr(module, '__file__', '') or '')
    if where and not where.startswith(os.path.realpath(sys.prefix)):
        outside[name] = where
print(json.dumps({'prefix': os.path.realpath(sys.prefix), 'failed': failed, 'outside': outside}))
"""


def probe_environment(environment: str, modules, timeout: int = 900) -> dict:
    """La SONDE positive d'un environnement : son Python démarre WAMA (`django.setup()`) et importe
    `modules` DEPUIS son venv (un module lu ailleurs est un échec). Lancé comme un service
    (`start_wama_service`) : son venv dans VIRTUAL_ENV et en tête du PATH, sans PYTHONPATH hérité.
    `{ok, failed, outside, error}`."""
    from django.conf import settings

    from wama.common.utils.service_supervision import declared_environments, environment_python
    venv = declared_environments()[environment]
    env = {k: v for k, v in os.environ.items() if k not in ('PYTHONPATH', 'PYTHONHOME')}
    env.update(VIRTUAL_ENV=str(venv), PATH=f"{venv / 'bin'}{os.pathsep}{env.get('PATH', '')}")
    try:
        proc = subprocess.run([str(environment_python(environment)), '-c', PROBE,
                               json.dumps(sorted(modules))],
                              capture_output=True, text=True, timeout=timeout, env=env,
                              cwd=str(settings.BASE_DIR))
    except Exception as exc:
        return {'ok': False, 'error': f'{type(exc).__name__}: {exc}'}
    last = (proc.stdout or '').strip().splitlines()[-1:] or ['']
    try:
        said = json.loads(last[0])
    except ValueError:
        return {'ok': False, 'error': (proc.stderr or proc.stdout or '').strip()[-1500:]}
    if said.get('prefix') != os.path.realpath(venv):
        return {'ok': False, **said, 'error': f"la sonde a tourné dans {said.get('prefix')}, pas {venv}"}
    ok = not said.get('failed') and not said.get('outside')
    return {'ok': ok, **said, 'error': '' if ok else 'des librairies ne s’importent pas depuis ce venv'}


def _remove_unfinished(venv: Path) -> None:
    """Retire une construction INACHEVÉE de la route — son marqueur le prouve. Ce sont des liens :
    les effacer ne touche aucun fichier du venv de référence."""
    from django.conf import settings

    from wama.common.utils.service_supervision import BUILDING_MARKER, ENVIRONMENTS_FOLDER
    if (venv / BUILDING_MARKER).exists() and \
            venv.parent.resolve() == (Path(settings.BASE_DIR) / ENVIRONMENTS_FOLDER).resolve():
        remove_tree(venv)


def build_environment(environment: str, apply: bool = False, progress=None) -> dict:
    """Construit le venv de `environment` (plan seul par défaut). `progress(status)` reçoit
    l'avancement. `{ok, environment, plan, linked, scripts, written, moved, patches, probe, error,
    step}`."""
    from wama.common.services.library_index import (distribution_modules, environment_version,
                                                    installed_distributions)
    from wama.common.utils.service_supervision import (BUILDING_MARKER, declared_environments,
                                                       environment_python,
                                                       environment_site_packages,
                                                       reference_environment)
    from .model_installer import _replay_patches, run_pip_install

    plan = build_plan(environment)
    if plan['refusal']:
        return {'ok': False, 'environment': environment, 'plan': plan, 'error': plan['refusal']}
    if not apply:
        return {'ok': True, 'environment': environment, 'plan': plan}

    def say(status: str):
        if progress:
            progress(status)

    reference = reference_environment()
    source_venv = declared_environments()[reference]
    source_site = environment_site_packages(reference)
    venv = declared_environments()[environment]
    _remove_unfinished(venv)
    venv.mkdir(parents=True, exist_ok=True)
    (venv / BUILDING_MARKER).write_text('construction en cours par la route des librairies\n',
                                        encoding='utf-8')
    result = {'ok': False, 'environment': environment, 'plan': plan}
    step = 'venv'
    try:
        say(f"création du venv « {environment} » avec le Python de « {reference} »…")
        proc = subprocess.run([str(environment_python(reference)), '-m', 'venv', '--without-pip',
                               str(venv)], capture_output=True, text=True, timeout=300)
        if proc.returncode != 0:
            raise RuntimeError((proc.stderr or proc.stdout or '').strip()[-800:])
        site = venv / source_site.relative_to(source_venv)
        if not site.is_dir():
            raise RuntimeError(f"le venv neuf n'a pas {site} : pas la version de Python de la référence")
        step = 'photo'
        say('photo du venv principal par liens durs…')
        result['linked'] = link_tree(source_site, site, progress=lambda n: say(
            f'photo du venv principal par liens durs : {n} fichiers reliés…'))
        for folder in ('share', 'include'):
            if (source_venv / folder).is_dir():
                result['linked'] += link_tree(source_venv / folder, venv / folder)
        result['scripts'] = link_scripts(source_venv, venv)
        step = 'pip'
        libraries = environment_libraries(environment)
        specs = [spec for _lib, spec in libraries]
        if specs:
            say(f"installation des surcharges : {', '.join(specs)}…")
            installed = run_pip_install(environment_python(environment), specs,
                                        constraints=plan.get('frozen'))
            if not installed['ok']:
                raise RuntimeError(installed['error'])
            result['written'] = installed['written']
        step = 'patches'
        say('patches du venv rejoués…')
        result['patches'] = _replay_patches(environment)
        step = 'probe'
        say('sonde : WAMA démarre dans ce venv et ses librairies s’y importent…')
        modules = {module for lib, spec in libraries
                   for module in distribution_modules(spec.partition('==')[0].split('[', 1)[0],
                                                      environment)
                   if not module.startswith('_')}
        result['probe'] = probe_environment(environment, modules)
        if not result['probe']['ok']:
            raise RuntimeError(f"sonde : {result['probe'].get('error')} "
                               f"{result['probe'].get('failed') or result['probe'].get('outside') or ''}")
    except Exception as exc:
        # Ce que la construction a posé se retire (des liens) ; le venv reste « à construire ».
        _remove_unfinished(venv)
        result.update(error=str(exc) if isinstance(exc, RuntimeError)
                      else f"{type(exc).__name__}: {exc}", step=step)
        return result
    (venv / BUILDING_MARKER).unlink()
    for lib, spec in libraries:
        lib.record_installed(environment,
                             environment_version(spec.partition('==')[0].split('[', 1)[0], environment))
    main, built = installed_distributions(reference), installed_distributions(environment)
    result['moved'] = [{'distribution': built[key]['name'],
                        'reference': (main.get(key) or {}).get('version'),
                        'environment': built[key]['version']}
                       for key in sorted(built)
                       if (main.get(key) or {}).get('version') != built[key]['version']]
    result['ok'] = True
    return result
