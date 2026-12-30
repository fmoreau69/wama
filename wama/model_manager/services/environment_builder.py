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
     chacune avec ses consignes (`library_pip_options`) et sous les verrous de toute installation
     (`libraries_refusal`) ;
  4. les patches du venv rejoués avec son Python (`_replay_patches`) ;
  5. une SONDE positive (`probe_environment`) : WAMA démarre dans ce venv (`django.setup()`), et
     chaque librairie déclarée s'y importe DEPUIS ce venv.

Un environnement DÉJÀ construit se met à jour par les mêmes étapes 3 à 5 (`update_environment`,
2026-12-29, demande de Fabien : « je ne veux pas multiplier les venv ») : une librairie neuve va dans
l'environnement existant le plus proche de ses exigences (`model_installer.environment_answer`), et
quand sa pile y fait monter d'autres paquets, tout ce qui s'y déclare s'installe d'UNE commande. La pile
s'ESSAIE d'abord dans un dossier jetable lu par-dessus le venv (`try_stack`) ; le service de
l'environnement est au repos le temps d'écrire, et une sonde rouge remet les versions d'avant. Un
processus tué en route laisse `UPDATE_MARKER` : les tâches attendent, et le premier worker qui redémarre
remet les versions d'avant (`recover_updates`).

Pendant la construction le venv porte `BUILDING_MARKER` (`environment_built` le dit non construit),
et une seule construction tourne par environnement (`BUILD_LOCK_PREFIX`) ; un échec retire ce que la construction a posé — des liens, jamais un fichier du principal.
Déclenché par `install_library` (installer une librairie dans un environnement pas encore
construit le construit), donc par le bouton de la page, l'outil de l'assistant et la commande.
"""
import contextlib
import json
import os
import shutil
import subprocess
import uuid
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


def environment_libraries(environment: str, granted=()) -> list:
    """Les librairies AUTORISÉES qui se déclarent dans `environment` (`install.environments`), avec
    leur spécificateur pour lui et leurs consignes pip (`library_pip_options`) :
    `[(Library, spec, constraints, no_deps)]`. Une librairie non autorisée attend sa décision — la
    construction ne l'installe pas, sauf celles que la demande autorise (`granted`, des clés : ce que
    `_measure_command` a trouvé tiré par les autres)."""
    from django.db.models import Q

    from wama.common.models import Library

    from .model_installer import library_pip_options
    rows = Library.objects.filter(Q(is_allowed=True) | Q(key__in=list(granted or ()))).order_by('key')
    return [(lib, lib.environment_specs[environment].strip(), *library_pip_options(lib))
            for lib in rows if not lib.vendor and environment in (lib.environment_specs or {})]


def libraries_refusal(libraries) -> str:
    """Les VERROUS de la route sur ce que la construction installera ('' : ils passent) — les mêmes
    que pour toute installation (`pip_spec_error`, `pip_constraint_errors` : PyPI par nom seul, pin
    exact), que `run_pip_install` laisse à son appelant."""
    from .model_installer import pip_constraint_errors, pip_spec_error
    errors = []
    for lib, spec, constraints, _no_deps in libraries:
        errors += [f'{lib.key} : {e}' for e in [pip_spec_error(spec), *pip_constraint_errors(constraints)]
                   if e]
        if lib.origin:
            # Une ORIGINE déclarée (2026-12-08) s'installe librairie par librairie
            # (`pip_install_packages`) ; la commande unique d'une construction ne la porte pas, et
            # l'y installer depuis PyPI par son nom poserait un autre code. La photo du principal
            # l'apporte déjà, par liens durs.
            errors.append(f"{lib.key} : une origine déclarée ({lib.origin.get('source')}) ne "
                          "s'installe pas par la construction d'un environnement")
        if (lib.constraints or {}).get('build_isolation') is False:
            # Même raison (2026-12-09) : une source construite contre l'environnement
            # (`model_installer.build_options`) ne se mêle pas à la commande unique.
            errors.append(f"{lib.key} : une construction sans isolation (constraints.build_isolation) "
                          "ne passe pas par la construction d'un environnement")
    return ' ; '.join(errors)


#: Une construction à la fois par environnement : deux librairies qui le déclarent, demandées
#: ensemble (le worker `default` tourne jusqu'à quatre processus), ne défont pas l'une ce que
#: l'autre pose. Le verrou tombe à la fin de la construction, ou au plus tard après ce délai (un
#: processus tué en route), le temps d'une photo, de pip (`run_pip_install`, 1 800 s) et de la sonde.
BUILD_LOCK_PREFIX = 'model_manager:environment_build:'
BUILD_LOCK_TTL = 6 * 3600


def written_now(environment: str) -> bool:
    """La route ÉCRIT-elle dans `environment` en ce moment (construction, mise à jour, installation,
    retrait) ? Le verrou porte le processus qui le tient : mort, il ne tient plus rien."""
    from django.core.cache import cache

    from wama.common.utils.process_control import start_ticks
    held = cache.get(BUILD_LOCK_PREFIX + environment)
    if not isinstance(held, dict) or not held['ticks'] or os.name == 'nt':
        return bool(held)                         # d'une version d'avant, ou d'un processus qu'on ne lit pas
    return start_ticks(held['pid']) == held['ticks']


def in_writing(environment: str) -> bool:
    """`environment` s'écrit, ou une mise à jour TUÉE l'a laissé à moitié écrit : ni une tâche, ni un essai,
    ni son service n'y lisent quoi que ce soit avant qu'il soit fini ou repris."""
    from wama.common.utils.service_supervision import update_interrupted
    return written_now(environment) or update_interrupted(environment)


@contextlib.contextmanager
def environment_written(environment: str, recovering: bool = False):
    """Le verrou d'écriture d'un environnement À PART, le temps d'un bloc — rend '' s'il est pris, sinon le
    refus à dire. Construction, mise à jour, installation et retrait le prennent tous (2026-12-29) : deux
    pip dans un même venv défont l'un ce que l'autre pose, et une tâche attend au lieu de le lire à moitié
    écrit (`environment_runner._building`). Celui de référence n'en a pas : WAMA y tourne pendant qu'on y
    installe, sans rien y déplacer."""
    from django.core.cache import cache

    from wama.common.utils.process_control import start_ticks
    from wama.common.utils.service_supervision import reference_environment, update_interrupted
    if environment == reference_environment():
        yield ''
        return
    lock, taking = BUILD_LOCK_PREFIX + environment, f'{BUILD_LOCK_PREFIX}taking:{environment}'
    mine = {'pid': os.getpid(), 'ticks': start_ticks(os.getpid()), 'token': uuid.uuid4().hex}
    taken = cache.add(lock, mine, timeout=BUILD_LOCK_TTL)
    # Un verrou dont le processus est mort se reprend — par UN seul : le second effacerait celui du premier.
    if not taken and not written_now(environment) and cache.add(taking, True, timeout=30):
        if not written_now(environment):
            cache.set(lock, mine, timeout=BUILD_LOCK_TTL)
            taken = True
        cache.delete(taking)
    if not taken:
        yield f"l'environnement « {environment} » est en cours de construction ou de mise à jour"
        return
    try:
        yield INTERRUPTED.format(environment) if update_interrupted(environment) and not recovering else ''
    finally:
        if cache.get(lock) == mine:
            cache.delete(lock)


#: Le refus d'un environnement qu'une mise à jour tuée a laissé à moitié écrit.
INTERRUPTED = ("une mise à jour de l'environnement « {} » a été interrompue : ses versions d'avant se remettent au "
               "prochain démarrage d'un worker")


def build_refusal(environment: str, locked: bool = False) -> str:
    """Pourquoi la route ne peut pas CONSTRUIRE le venv de `environment` ('' : elle le peut).
    `locked` : l'appelant tient lui-même le verrou de construction."""
    from django.conf import settings

    from wama.common.utils.service_supervision import (BUILDING_MARKER, ENVIRONMENTS_FOLDER,
                                                       PLATFORM_WINDOWS, declared_environments,
                                                       environment_built, environment_platform,
                                                       environment_site_packages,
                                                       reference_environment)
    from .model_installer import PIP_KILL_SWITCH_ENV

    declared = declared_environments()
    if environment not in declared:
        return f"environnement inconnu « {environment} » (scripts/wama_services.sh, WAMA_ENVIRONMENTS)"
    reference = reference_environment()
    if environment == reference:
        return f"« {environment} » est l'environnement de référence : c'est lui la photo"
    if environment_platform(environment) == PLATFORM_WINDOWS:
        return (f"l'environnement « {environment} » est un venv Windows : WAMA le lit, il ne le "
                "construit pas (sa gestion reste à décider)")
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
    if not locked and written_now(environment):
        return (f"l'environnement « {environment} » est en cours de construction : la demande "
                "suivante l'y trouvera construit")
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


def build_commands(libraries, frozen) -> tuple:
    """Les commandes pip de la construction, dans l'ordre où `_build` les lance : `[(specs,
    no_deps)]` — les librairies qui tirent leurs dépendances ensemble, puis celles `no_deps` à part —
    et les contraintes qu'elles partagent (la pile figée, plus les `constraints.pip` déclarées). Une
    lecture pour le plan et pour la construction : le plan simule ce que la construction lancera."""
    constraints = sorted(set(frozen or ())
                         | {c for _lib, _spec, declared, _no_deps in libraries for c in declared})
    commands = []
    for no_deps in (False, True):
        specs = [spec for _lib, spec, _declared, flag in libraries if flag == no_deps]
        if specs:
            commands.append((specs, no_deps))
    return commands, constraints


def build_plan(environment: str, asked: str = '') -> dict:
    """Le PLAN d'une construction, sans aucun effet : la photo, la pile figée, les librairies
    déclarées, et la simulation de la commande COMPLÈTE que la construction lancera (2026-12-07 :
    chaque librairie simulée seule annonçait des versions que la construction n'installe pas) — ce
    qu'elle écrira de différent du principal (`moved`), ce qu'elle écrirait sans qu'aucune librairie
    ne le déclare dans cet environnement (`undeclared` : REFUSÉ, ce qu'un administrateur a validé est
    ce qui se construit), et les exigences qu'elle romprait et que le principal ne rompt pas
    (`ruptures`, dites : la distribution qui exige ne fonctionnera pas dans ce venv). `asked` : la clé
    de la librairie qu'on demande, validée mais pas encore autorisée — le plan la porte."""
    from wama.common.utils.service_supervision import (declared_environments,
                                                       environment_site_packages,
                                                       reference_environment)
    refusal = build_refusal(environment)
    reference = reference_environment()
    plan = {'environment': environment, 'refusal': refusal, 'reference': reference}
    if environment not in declared_environments():
        return plan
    plan['venv'] = str(declared_environments()[environment])
    plan['photo'] = str(environment_site_packages(reference) or '')
    if refusal:
        return plan
    _measure_command(plan, environment, reference, asked)
    plan.pop('resolved', None)                  # tout ce que pip a résolu : matière de travail, pas un plan
    return plan


def _measure_command(plan: dict, environment: str, base: str, asked: str = '') -> dict:
    """Ce que la commande COMPLÈTE des librairies déclarées dans `environment` écrirait, simulée contre
    `base` — le principal pour une construction (c'est lui la photo), l'environnement lui-même pour une
    mise à jour. Écrit dans `plan` : `frozen`, `libraries`, `granted`, `moved`, `stack`, `before` (la
    version d'avant de chaque paquet écrit), `undeclared`, `ruptures`, `refusal`.

    `granted` : les librairies VALIDÉES dans cet environnement que la commande tire et que personne n'a
    encore autorisées — la demande les autorise (décision de Fabien du 2026-12-24 : « une demande
    d'installation autorise ses librairies requises »), et la simulation se rejoue avec elles, à la
    version qu'elles déclarent. Ce qu'aucune librairie ne déclare reste refusé."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.models import Library
    from wama.common.services.library_index import _normalise, environment_state, new_ruptures

    from .model_installer import simuler_installation
    waiting = {_normalise(spec_distribution(lib.environment_specs[environment])): lib.key
               for lib in Library.objects.filter(is_allowed=False)
               if not lib.vendor and environment in (lib.environment_specs or {})}
    plan['granted'] = [waiting.pop(name) for name in [n for n, key in waiting.items() if key == asked]]
    plan['frozen'] = pins = local_build_pins(base)
    measured = environment_state(base)
    plan['measured'] = _versions_mark(measured)
    while True:
        libraries = environment_libraries(environment, plan['granted'])
        plan['refusal'] = libraries_refusal(libraries)
        if plan['refusal']:
            return plan
        plan['libraries'] = {lib.key: spec for lib, spec, _constraints, _no_deps in libraries}
        commands, constraints = build_commands(libraries, pins)
        resolved, errors = {}, []
        for specs, no_deps in commands:
            simulation = simuler_installation(specs, constraints=constraints, no_deps=no_deps,
                                              environment=base)
            if not simulation.get('ok'):
                errors.append(str(simulation.get('error') or 'simulation sans réponse'))
                continue
            resolved.update(simulation.get('resolved') or {})
        if errors:
            plan['refusal'] = 'la commande complète ne se résout pas : ' + ' ; '.join(errors)
            return plan
        declared = {_normalise(spec_distribution(spec)) for _lib, spec, _c, _n in libraries}
        written = {key: item for key, item in sorted(resolved.items())
                   if (measured.get(key) or {}).get('version') != item['version']}
        plan['ruptures'] = new_ruptures(measured, resolved)
        # Ce que la commande tire ; sinon ce qu'elle romprait, et que sa version validée répare (la pile a
        # fait AVANCER cette librairie : rien ne la tire, `settle_environment_stack`).
        drawn = ([waiting.pop(key) for key in written if key not in declared and key in waiting]
                 or [waiting.pop(rupture['distribution']) for rupture in plan['ruptures']
                     if rupture['distribution'] in waiting])
        if not drawn:
            break
        plan['granted'] += drawn
    plan['before'] = {item['name']: (measured.get(key) or {}).get('version') or ''
                      for key, item in written.items()}
    plan['moved'] = [f"{item['name']} {plan['before'][item['name']] or 'absent'} → {item['version']}"
                     for item in written.values()]
    plan['stack'] = [f"{item['name']}=={item['version']}" for item in written.values()]
    plan['undeclared'] = sorted(f"{item['name']}=={item['version']}" for key, item in written.items()
                                if key not in declared)
    plan['resolved'] = resolved
    if plan['undeclared']:
        plan['refusal'] = (f"la commande écrirait {', '.join(plan['undeclared'])} sans qu'aucune "
                           f"librairie ne le déclare dans « {environment} » : chaque version qui "
                           "diffère du principal est la déclaration de SA librairie "
                           "(install.environments) — ce qu'un administrateur valide est ce qui se "
                           "construit")
    return plan


def update_refusal(environment: str, locked: bool = False) -> str:
    """Pourquoi la route ne peut pas METTRE À JOUR `environment` d'un bloc ('' : elle le peut).
    `locked` : l'appelant tient lui-même le verrou."""
    from wama.common.utils.service_supervision import (environment_action_refusal,
                                                       reference_environment, update_interrupted)

    from .model_installer import PIP_KILL_SWITCH_ENV
    if environment == reference_environment():
        return (f"« {environment} » est l'environnement de référence : il ne se met pas à jour d'un "
                "bloc, chaque librairie y entre sans rien déplacer")
    if refusal := environment_action_refusal(environment):
        return refusal
    if os.environ.get(PIP_KILL_SWITCH_ENV):
        return f"installations pip désactivées ({PIP_KILL_SWITCH_ENV} posé)"
    if not locked and written_now(environment):
        return f"l'environnement « {environment} » est en cours de construction ou de mise à jour"
    if not locked and update_interrupted(environment):
        return INTERRUPTED.format(environment)
    return ''


def _outdated(plan: dict, environment: str) -> bool:
    """L'environnement, ou ce qui s'y déclare, a changé depuis que ce plan a été mesuré."""
    from wama.common.services.library_index import environment_state
    libraries = environment_libraries(environment, plan['granted'])
    return (plan['measured'] != _versions_mark(environment_state(environment))
            or plan['libraries'] != {lib.key: spec for lib, spec, *_rest in libraries})


def _versions_mark(state: dict) -> str:
    """L'empreinte des versions installées d'un environnement (`library_index.environment_state`)."""
    import hashlib
    return hashlib.sha256(json.dumps(sorted((key, item['version']) for key, item in state.items()))
                          .encode()).hexdigest()


def update_plan(environment: str, locked: bool = False, asked: str = '') -> dict:
    """Le PLAN de la mise à jour d'un environnement CONSTRUIT, sans aucun effet : la commande complète
    de ses librairies déclarées, simulée dans lui (`_measure_command`), et deux refus de plus que pour
    une construction — ce venv sert déjà :
      • une exigence rompue de ce qui DOIT y fonctionner (ses librairies déclarées et celles des modèles
        qui y tournent, avec ce qu'elles tirent) ; une rupture hors de ce périmètre est acceptée et
        dite (`ruptures`), comme par la mesure de la pile (`settle_environment_stack`) ;
      • un paquet déplacé dont la version d'avant ne vient pas de PyPI : une sonde rouge ne saurait pas
        le remettre.
    `locked` : l'appelant tient lui-même le verrou ; `asked` : comme `build_plan`."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.services.library_index import (_normalise, distribution_origin,
                                                    environment_distribution, environment_state,
                                                    requirement_closure, said_ruptures,
                                                    simulated_state)

    from .model_installer import environment_needs
    plan = {'environment': environment, 'update': True, 'refusal': update_refusal(environment, locked)}
    if plan['refusal'] or _measure_command(plan, environment, environment, asked)['refusal']:
        plan.pop('resolved', None)
        return plan
    state = simulated_state(environment_state(environment), plan.pop('resolved'))
    scope = requirement_closure(state, {_normalise(spec_distribution(s))
                                        for s in plan['libraries'].values()}
                                | {_normalise(n) for n in environment_needs(environment)})
    blocking = [r for r in plan['ruptures'] if r['distribution'] in scope]
    if blocking:
        plan['refusal'] = (f"la mise à jour de « {environment} » romprait ce qui doit y fonctionner : "
                           + said_ruptures(blocking))
        return plan
    origins = {name: distribution_origin(environment_distribution(name, environment))
               for name, version in plan['before'].items() if version}
    if foreign := sorted(f'{name} ({origin})' for name, origin in origins.items() if origin):
        plan['refusal'] = (f"la mise à jour de « {environment} » remplacerait des paquets qu'elle ne "
                           f"saurait pas remettre : {', '.join(foreign)}")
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
    les exécutables reliés, un script dont l'EN-TÊTE lance le Python de la référence RÉÉCRIT vers
    celui du venv neuf (un fichier neuf, jamais le lien modifié). L'en-tête, pas la seule première
    ligne : pip écrit un trampoline `#!/bin/sh` suivi d'un `exec "<python>"` quand le chemin du
    Python dépasse la longueur d'un shebang."""
    count, old, new = 0, str(source_venv).encode(), str(venv).encode()
    target = venv / 'bin'
    for src in sorted((source_venv / 'bin').iterdir()):
        dst = target / src.name
        if os.path.lexists(dst):
            continue
        if src.is_symlink():
            os.symlink(os.readlink(src), dst)
        elif src.is_file():
            with open(src, 'rb') as handle:
                head = handle.read(SCRIPT_HEAD)
            if head.startswith(b'#!') and old in head:
                data = src.read_bytes()
                dst.write_bytes(data[:SCRIPT_HEAD].replace(old, new) + data[SCRIPT_HEAD:])
                shutil.copymode(src, dst)
            else:
                os.link(src, dst)
        count += 1
    return count


#: Les octets d'en-tête d'un script où se lit le Python qu'il lance (shebang, trampoline de pip).
SCRIPT_HEAD = 512


PROBE = """
import importlib, json, os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django
django.setup()
failed, outside = {}, {}
inside = os.path.join(os.path.realpath(sys.prefix), '')
libraries = json.loads(sys.argv[1])
code = json.loads(sys.argv[2]) if len(sys.argv) > 2 else []
overlay = sys.argv[3] if len(sys.argv) > 3 else ''
if overlay:
    inside = (inside, os.path.join(os.path.realpath(overlay), ''))
def load(name):
    try:
        return importlib.import_module(name)
    except ImportError as exc:
        # Une extension de torch trouve ses bibliothèques une fois torch chargé : son paquet l'importe
        # avant elle, son module compilé seul ne le fait pas (nvdiffrast, 2026-12-30).
        if 'libc10.so' not in str(exc):
            raise
        importlib.import_module('torch')
        return importlib.import_module(name)
for name in libraries + code:
    try:
        module = load(name)
    except Exception as exc:
        failed[name] = (type(exc).__name__ + ': ' + str(exc))[:300]
        continue
    # Un paquet sans fichier (espace de noms) se lit à son dossier : `realpath('')` rend le dossier courant.
    where = getattr(module, '__file__', '') or next(iter(getattr(module, '__path__', ())), '')
    where = os.path.realpath(where) if where else ''
    if name in libraries and where and not where.startswith(inside):
        outside[name] = where
print(json.dumps({'prefix': os.path.realpath(sys.prefix), 'failed': failed, 'outside': outside}))
"""


def probe_environment(environment: str, modules, timeout: int = 900, code=(), overlay: str = '') -> dict:
    """La SONDE positive d'un environnement : son Python démarre WAMA (`django.setup()`) et importe
    `modules` DEPUIS son venv (un module lu ailleurs est un échec), puis les modules de `code` — ceux
    de WAMA, lus dans le dépôt, dont seul l'IMPORT se juge (les backends des modèles qui y tourneront,
    `environment_models`). Lancé comme un service, par le lanceur commun
    (`service_supervision.run_in_environment`). `overlay` : un dossier de paquets lu par-dessus le venv
    (`try_stack`), d'où un module peut alors venir. `{ok, failed, outside, error}`."""
    from wama.common.utils.service_supervision import declared_environments, run_in_environment
    venv = declared_environments()[environment]
    try:
        proc = run_in_environment(environment, PROBE, [json.dumps(sorted(modules)),
                                                       json.dumps(sorted(code)), str(overlay)],
                                  timeout=timeout, overlay=overlay)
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


def build_environment(environment: str, apply: bool = False, progress=None, plan=None) -> dict:
    """Construit le venv de `environment` (plan seul par défaut). `progress(status)` reçoit
    l'avancement ; `plan`, celui que l'appelant a déjà fait (`build_plan`, ses simulations ne se
    rejouent pas). `{ok, environment, plan, linked, scripts, written, moved, patches, probe, error,
    step}`. Une construction à la fois par environnement (`BUILD_LOCK_PREFIX`)."""
    plan = plan or build_plan(environment)
    if plan['refusal']:
        return {'ok': False, 'environment': environment, 'plan': plan, 'error': plan['refusal']}
    if not apply:
        return {'ok': True, 'environment': environment, 'plan': plan}
    with environment_written(environment) as busy:
        # Sous le verrou, l'état se relit : une construction finie entre le plan et le verrou a
        # laissé un venv construit, qu'on ne reconstruit pas par-dessus.
        refusal = busy or build_refusal(environment, locked=True)
        if refusal:
            return {'ok': False, 'environment': environment, 'plan': plan, 'error': refusal}
        return _build(environment, plan, progress)


def _build(environment: str, plan: dict, progress) -> dict:
    """La construction elle-même, sous le verrou de `build_environment`."""
    from wama.common.services.library_index import installed_distributions
    from wama.common.utils.service_supervision import (BUILDING_MARKER, declared_environments,
                                                       environment_python,
                                                       environment_site_packages,
                                                       reference_environment)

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
        libraries = environment_libraries(environment, plan.get('granted'))
        _lay_overrides(environment, libraries, plan, say, result)
    except Exception as exc:
        # Ce que la construction a posé se retire (des liens) ; le venv reste « à construire ».
        _remove_unfinished(venv)
        result.update(error=_said(exc), step=result.get('step') or step)
        return result
    (venv / BUILDING_MARKER).unlink()
    _note_laid(environment, libraries, plan, result)
    main, built = installed_distributions(reference), installed_distributions(environment)
    result['moved'] = [{'distribution': built[key]['name'],
                        'reference': (main.get(key) or {}).get('version'),
                        'environment': built[key]['version']}
                       for key in sorted(built)
                       if (main.get(key) or {}).get('version') != built[key]['version']]
    result['ok'] = True
    return result


def _said(exc: Exception) -> str:
    """Une étape en échec, dite : la raison qu'elle donne, ou l'exception nommée."""
    return str(exc) if isinstance(exc, RuntimeError) else f"{type(exc).__name__}: {exc}"


def _probed(environment: str, libraries) -> tuple:
    """`(modules, code, modèles)` que la sonde de `environment` importe : les modules des librairies qui
    s'y déclarent, puis les MODÈLES qui y tournent (ceux dont c'est le premier environnement qui porte ce
    qu'ils exigent, la référence essayée d'abord) — leurs backends et ce qu'ils importent doivent
    s'importer ICI : une librairie de la photo que les surcharges cassent (peft face à un transformers
    neuf) ne se voit pas à l'import des seules librairies déclarées."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.services.environment_runner import environment_models
    from wama.common.services.library_index import distribution_modules
    from wama.common.utils.service_supervision import reference_environment
    modules = {module for _lib, spec, _declared, _no_deps in libraries
               for module in distribution_modules(spec_distribution(spec), environment)
               if not module.startswith('_')}
    served = environment_models(environment, [reference_environment(), environment])
    code = {executor.__module__ for _row, executor in served}
    code |= {module for _row, executor in served
             for module in getattr(executor, 'REQUIRED_PACKAGES', None) or ()}
    return modules, code - modules, sorted(row.model_key for row, _executor in served)


def _lay_overrides(environment: str, libraries, plan: dict, say, result: dict) -> None:
    """Les étapes 3 à 5 (en-tête), les mêmes pour une construction et pour une mise à jour : pip, les
    patches, la sonde. `RuntimeError` au premier échec, `result['step']` disant où."""
    from wama.common.utils.service_supervision import environment_python

    from .model_installer import _replay_patches, run_pip_install
    result['step'] = 'pip'
    refusal = libraries_refusal(libraries)
    if refusal:
        raise RuntimeError(refusal)
    # Les consignes de chaque librairie (`library_pip_options`) : ses contraintes bornent toute
    # la résolution, avec la pile figée ; une librairie `no_deps` s'installe à part, sans ses
    # dépendances — comme dans le venv principal.
    commands, constraints = build_commands(libraries, plan.get('frozen'))
    # La pile mesurée borne aussi la commande : une version publiée depuis la simulation n'a été ni
    # essayée ni validée, et un échec ne saurait pas l'ôter (`before` ne la connaît pas).
    constraints = [*constraints, *(pin for pin in plan.get('stack') or () if pin not in constraints)]
    result['written'] = []
    for specs, no_deps in commands:
        say(f"installation des surcharges : {', '.join(specs)}"
            f"{' (sans leurs dépendances)' if no_deps else ''}…")
        installed = run_pip_install(environment_python(environment), specs, no_deps=no_deps,
                                    constraints=constraints, bound=True)
        if not installed['ok']:
            raise RuntimeError(installed['error'])
        result['written'] += installed['written']
    result['step'] = 'patches'
    say('patches du venv rejoués…')
    result['patches'] = _replay_patches(environment)
    result['step'] = 'probe'
    say('sonde : WAMA démarre dans ce venv et ses librairies s’y importent…')
    modules, code, result['models'] = _probed(environment, libraries)
    result['probe'] = probe_environment(environment, modules, code=code)
    # Ce que l'essai a vu déjà cassé AVANT la pile (`already`) ne lui est pas plus reproché ici que là.
    before = set((result.get('trial') or {}).get('already') or ())
    if not result['probe']['ok'] and not (faults(result['probe']) and faults(result['probe']) <= before):
        raise RuntimeError(f"sonde : {_probe_failure(result['probe'])}")
    result.pop('step')


def faults(probe: dict) -> set:
    """Les modules qu'une sonde n'a pas pu importer, ou a pris hors du venv."""
    return {*(probe.get('failed') or ()), *(probe.get('outside') or ())}


def _probe_failure(probe: dict) -> str:
    return f"{probe.get('error')} {probe.get('failed') or probe.get('outside') or ''}".strip()


def _note_laid(environment: str, libraries, plan: dict, result: dict) -> None:
    """Ce que la route a posé, relevé au registre — et les librairies que la demande autorisait
    (`_measure_command`) le sont, maintenant qu'elles sont là."""
    from django.db import transaction

    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.models import Library
    from wama.common.services.library_index import environment_version
    with transaction.atomic():
        for lib, spec, _declared, _no_deps in libraries:
            lib.record_installed(environment, environment_version(spec_distribution(spec), environment))
        if plan.get('granted'):
            Library.objects.filter(key__in=plan['granted']).update(is_allowed=True)
    result['granted'] = list(plan.get('granted') or ())


def try_stack(environment: str, stack, locked: bool = False) -> dict:
    """L'ESSAI réel d'une pile (`['nom==version']`) dans un environnement construit, SANS rien y écrire
    (2026-12-29) : les paquets se posent dans un dossier jetable, lu par-dessus le venv, et la sonde de la
    construction s'y joue — WAMA démarre, les librairies déclarées, les paquets de la pile et les backends
    des modèles qui y tournent s'importent. Une résolution de pip dit que les EXIGENCES s'accordent, pas
    que le code marche : c'est ce que cet essai ajoute avant qu'un environnement soit proposé
    (`model_installer.environment_answer`), puis avant qu'il soit écrit (`update_environment`). Il ne dit
    pas qu'un modèle rend les mêmes résultats : seul un vrai lancement le dit. Ce qui ne s'importait déjà
    pas sans la pile ne lui est pas reproché (`already`). `locked` : l'appelant tient le verrou.
    `undone` : l'essai n'a pas pu avoir lieu (environnement en cours d'écriture, réseau, délai…) — ce n'est
    pas un non de la pile. `{ok, error, probe, already?, undone?}`."""
    import importlib.metadata
    import tempfile

    from wama.common.services.library_index import environment_distribution, modules_of
    from wama.common.utils.service_supervision import environment_python

    from .model_installer import pip_spec_error, run_pip_install
    if refusal := update_refusal(environment, locked):
        return {'ok': False, 'error': refusal, 'undone': True}
    if loose := ' ; '.join(e for e in map(pip_spec_error, stack) if e):
        return {'ok': False, 'error': loose}

    def verdict(ok: bool, probe: dict, **more) -> dict:
        # Une écriture commencée pendant l'essai l'a faussé.
        if not ok and not locked and in_writing(environment):
            more['undone'] = True
        return {'ok': ok, 'probe': probe, 'error': '' if ok else _probe_failure(probe), **more}
    if not stack:
        return {'ok': True, 'error': ''}
    with tempfile.TemporaryDirectory(prefix='wama_stack_trial_') as folder:
        try:
            laid = run_pip_install(environment_python(environment), list(stack), no_deps=True,
                                   options=['--target', folder], bound=True)
        except Exception as exc:  # noqa: BLE001 — un délai, un disque plein : l'essai n'a pas eu lieu
            laid = {'ok': False, 'error': _said(exc), 'undone': True}
        if not laid['ok']:
            return {'ok': False, 'error': f"la pile ne se pose pas dans le dossier d'essai : {laid['error']}",
                    **({'undone': True} if laid.get('undone') or passing_failure(laid['error']) else {})}
        present, code, _models = _probed(environment, environment_libraries(environment))
        modules = set(present)
        for found in importlib.metadata.distributions(path=[folder]):
            own = environment_distribution(found.metadata['Name'], environment)
            modules |= {module for module in modules_of(found) if not module.startswith('_')}
            present |= {module for module in (modules_of(own) if own else ()) if not module.startswith('_')}
        probe = probe_environment(environment, modules, code=code - modules, overlay=folder)
    if probe['ok']:
        return verdict(True, probe)
    # Le témoin : la même sonde SANS la pile, sur ce que l'environnement porte déjà.
    before = probe_environment(environment, present, code=code - present)
    if not before['ok'] and not faults(before):
        return verdict(False, before, undone=True)     # il ne se sonde pas, avec ou sans elle
    if not faults(probe):
        return verdict(False, probe, **({'undone': True} if passing_failure(probe['error']) else {}))
    already = sorted(faults(probe) & faults(before))
    return verdict(not faults(probe) - set(already), probe, already=already)


def passing_failure(error: str) -> bool:
    """L'échec que dit `error` vient du réseau, d'un délai ou du disque — pas de la librairie."""
    import re

    from wama.common.utils.network_retry import transient_text_reason
    return bool(transient_text_reason(error) or re.search(
        r'TimeoutExpired|(Connect|Read)TimeoutError|No space left', error or ''))


def ask_recovery(environment: str) -> None:
    """Demande la reprise de `environment` si une mise à jour tuée l'a laissé à moitié écrit — par qui en a
    besoin (une tâche qui l'attend, un essai) : le démarrage d'un worker ne suffit pas, le processus tué
    pouvant en être l'enfant. Au plus une demande par dix minutes."""
    from django.core.cache import cache

    from wama.common.utils.service_supervision import update_interrupted
    if update_interrupted(environment) and not written_now(environment) \
            and cache.add(f'{BUILD_LOCK_PREFIX}recovery:{environment}', True, 600):
        from ..tasks import recover_updates_task
        recover_updates_task.delay()


def _mark_update(environment: str, before: dict, state: dict) -> None:
    """La marque d'une mise à jour : les versions à remettre (vide : aucune, seul le service est à rendre)
    et l'état du service — posée entière ou pas du tout."""
    from wama.common.utils.service_supervision import UPDATE_MARKER, declared_environments
    marker = declared_environments()[environment] / UPDATE_MARKER
    whole = marker.with_name(UPDATE_MARKER + '.tmp')
    whole.write_text(json.dumps({'before': before, 'service': state}), encoding='utf-8')
    os.replace(whole, marker)


def _put_back(environment: str, before: dict) -> str:
    """Remet dans `environment` les versions d'AVANT une mise à jour (`plan['before']`, '' : le paquet
    n'y était pas, il se retire) ; '' quand c'est fait, sinon ce qui a échoué. Vide : rien n'était écrit."""
    if not before:
        return ''
    from wama.common.utils.service_supervision import environment_python

    from wama.common.utils.process_control import dies_with_us

    from .model_installer import _replay_patches, build_options, run_pip_install
    python, errors = environment_python(environment), []
    try:
        if brought := sorted(name for name, version in before.items() if not version):
            proc = subprocess.run([str(python), '-m', 'pip', 'uninstall', '-y', *brought],
                                  capture_output=True, text=True, timeout=600, **dies_with_us())
            if proc.returncode != 0:
                errors.append((proc.stderr or proc.stdout or '').strip()[-500:])
        if pins := sorted(f'{name}=={version}' for name, version in before.items() if version):
            # RÉÉCRITES : interrompu en route, un paquet se dit encore à sa version sans ses fichiers.
            back = run_pip_install(python, pins, no_deps=True, bound=True,
                                   options=build_options(reinstall=True, build_isolation=True))
            if not back['ok']:
                errors.append(back['error'])
        patched = _replay_patches(environment)
        if not patched['ok']:
            errors.append(f"patches : {patched.get('error') or patched.get('tail')}")
    except Exception as exc:  # noqa: BLE001 — ce qui n'a pas pu être remis se DIT, jamais tu
        errors.append(_said(exc))
    return ' ; '.join(errors)


def update_environment(environment: str, apply: bool = False, progress=None, plan=None) -> dict:
    """MET À JOUR un environnement construit : tout ce qui s'y déclare, d'une commande (plan seul par
    défaut). Dans l'ordre : le plan (`update_plan`) ; l'essai de sa pile dans un dossier jetable
    (`try_stack`), qui n'a encore rien touché ; le service de l'environnement au repos
    (`service_at_rest`), les tâches qui le demandent attendant le verrou ; pip, patches, sonde
    (`_lay_overrides`) ; le relevé. Un échec après pip remet les versions d'avant, et le dit.
    Le plan se refait sous le verrou si l'environnement a changé depuis. `{ok, environment, plan, trial,
    written, patches, probe, models, granted, error, step}`."""

    def say(status: str):
        if progress:
            progress(status)

    plan = plan or update_plan(environment)
    result = {'ok': False, 'environment': environment, 'plan': plan}
    if plan['refusal']:
        return {**result, 'error': plan['refusal']}
    if not apply:
        return {**result, 'ok': True}
    with environment_written(environment) as busy:
        if busy:
            return {**result, 'error': busy}
        if _outdated(plan, environment):
            say('l’environnement a changé depuis le plan : il est refait…')
            result['plan'] = plan = update_plan(environment, locked=True)
            if plan['refusal']:
                return {**result, 'error': plan['refusal']}
        say(f"essai de la pile dans un dossier jetable, par-dessus « {environment} »…")
        result['trial'] = try_stack(environment, plan['stack'], locked=True)
        if not result['trial']['ok']:
            said = "n'a pas pu avoir lieu" if result['trial'].get('undone') else 'échoue'
            return {**result, 'step': 'trial',
                    'error': f"l'essai de la pile {said}, rien n'est installé : {result['trial']['error']}"}
        return _write_update(environment, plan, say, result)


def _write_update(environment: str, plan: dict, say, result: dict) -> dict:
    """L'écriture d'une mise à jour, sous le verrou. `UPDATE_MARKER` est posé AVANT le premier geste et ôté
    une fois l'environnement dans un état connu — neuf, ou remis : tué entre les deux, `recover_updates`
    y lit ce qu'il faut remettre, et l'état où rendre le service."""
    from wama.common.utils.service_supervision import (UPDATE_MARKER, declared_environments,
                                                       environment_service, service_at_rest,
                                                       service_state)
    service, touched, settled = environment_service(environment), False, False
    marker, state = declared_environments()[environment] / UPDATE_MARKER, service_state(service)
    _mark_update(environment, {}, state)            # tué avant d'écrire : seul le service est à rendre
    try:
        with service_at_rest(service, say, state):
            try:
                libraries = environment_libraries(environment, plan['granted'])
                touched = True                      # d'abord : arrêté entre les deux, la marque reste
                _mark_update(environment, plan['before'], state)
                _lay_overrides(environment, libraries, plan, say, result)
                _note_laid(environment, libraries, plan, result)
                settled = True
            except Exception as exc:  # noqa: BLE001
                say('échec : les versions d’avant sont remises…')
                left = _put_back(environment, plan['before'] if touched else {})
                settled = not left
                return {**result, 'error': _said(exc) + (
                    f" — ⚠ « {environment} » n'a pas pu être remis à ses versions d'avant : {left}. Ses tâches "
                    "attendent, son service reste arrêté ; une reprise se refait à la demande suivante"
                    if left else f" — « {environment} » est revenu à ses versions d'avant")}
            finally:
                if settled:                         # plus rien à remettre : le service peut repartir
                    _mark_update(environment, {}, state)
        return {**result, 'ok': True}
    except RuntimeError as exc:                     # le service n'a pas pu être mis au repos
        if touched:
            raise
        return {**result, 'step': 'service', 'error': f"{exc} — rien n'est installé"}
    finally:
        # Un worker qu'on arrête lève aussi : écriture commencée, la marque reste.
        if settled or not touched:
            marker.unlink(missing_ok=True)


def recover_updates() -> dict:
    """Remet à ses versions d'avant chaque environnement qu'une mise à jour TUÉE a laissé à moitié écrit
    (`UPDATE_MARKER`), et son service à l'état d'avant → `{environnement: '' ou ce qui a échoué}`. Lancé au
    démarrage d'un worker (`celery.py`) et par qui l'attend (`ask_recovery`) : une mise à jour vivante
    tient son verrou, et n'est pas touchée."""
    from wama.common.utils.service_supervision import (UPDATE_MARKER, declared_environments,
                                                       environment_service, interrupted_updates,
                                                       service_at_rest)
    done = {}
    for environment in interrupted_updates():
        with environment_written(environment, recovering=True) as busy:
            marker = declared_environments()[environment] / UPDATE_MARKER
            if busy or not marker.exists():
                continue
            service = environment_service(environment)
            try:
                kept = json.loads(marker.read_text(encoding='utf-8'))
                with service_at_rest(service, before=kept.get('service')):
                    done[environment] = _put_back(environment, kept['before'])
                    if not done[environment]:
                        _mark_update(environment, {}, kept.get('service') or {})
                if not done[environment]:
                    marker.unlink(missing_ok=True)
            except Exception as exc:  # noqa: BLE001 — dit aux administrateurs, repris à la demande suivante
                done[environment] = _said(exc)
    return done
