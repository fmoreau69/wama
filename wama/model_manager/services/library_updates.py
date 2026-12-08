"""
MISES À JOUR DES LIBRAIRIES — la version que PyPI publie, SIMULÉE dans chaque environnement où la
librairie se déclare, puis PROPOSÉE à un administrateur (multi-venv, étape 4 — accord de Fabien du
2026-12-08 : « ligne mise à jour » de la supervision, « Appliquer » écrit la version au registre et au
corpus puis installe par la route).

UNE MISE À JOUR EST RELEVÉE pour une librairie et un environnement quand TOUT ceci est vrai (mesuré) :
  1. la librairie s'y DÉCLARE (`Library.targets` : `install.environments`, sinon la référence à
     `install.pip`) — un environnement construit de la photo du principal porte toutes les librairies
     de la référence par liens durs, il ne les déclare pas ;
  2. l'environnement EXÉCUTE (`executing_environments` : la référence, les secondaires Linux
     construits) — un venv Windows se lit, il ne s'écrit pas ;
  3. elle s'y trouve installée à la version DÉCLARÉE (une installation en attente n'a pas de mise à
     jour à proposer : la page des librairies la montre déjà) ;
  4. elle n'est ni vendorisée (épinglée à un commit, pas à une version PyPI) ni du SOCLE
     (`identity.role` = `platform`, `library_index.platform_libraries`) : le socle est le contrat
     d'exécution commun, sa montée déplace toute la pile — une décision à part, jamais une ligne de nuit ;
  5. PyPI publie une version STABLE plus récente (`library_index.published_release`, une pré-version
     n'est pas proposée) qu'aucun administrateur n'a ignorée pour cet environnement.

LE VERDICT est celui de la route d'installation, joué d'avance : `simuler_installation` de la version
publiée, avec les contraintes que la librairie déclare (`library_pip_options`), dans l'environnement :
  • `clean`   — elle entre seule : rien de déjà installé ne bouge ; « Mettre à jour » l'applique ;
  • `moves`   — elle déplacerait des paquets installés : l'installation la REFUSERAIT telle quelle
               (`moved_refusal`) ; le rôle `librarian` mesure les contraintes ou l'environnement à part
               qu'il faudrait (`settle_library_constraints`) — la ligne le dit, sans geste ;
  • `unresolved` — pip ne la résout pas dans cet environnement : la ligne le dit, sans geste.
Une simulation n'est REFAITE que si la version déclarée ou la version publiée a changé depuis la marque
(`Library.extra_info['update'][environnement]`), dans un budget de temps par nuit
(`SIMULATION_BUDGET_S`) — le reste attend la nuit suivante.

« METTRE À JOUR » (un administrateur) : le manifeste de la librairie reçoit la nouvelle version — son
spécificateur dans l'environnement, et pour la référence les faits que PyPI publie de cette version
(identité, `requires_python`, dépendances, source) —, se PROJETTE au registre (`ingest.write_back`,
comme « Valider »), s'écrit au corpus (`corpus.write_library`) et s'installe par la route
(`request_library_action` « install » : une tâche, la simulation refaite, le journal daté).
« IGNORER CETTE VERSION » la retire des propositions de cet environnement jusqu'à la suivante.
"""
from __future__ import annotations

import copy
import logging
import time
from datetime import datetime, timezone as dt_timezone

logger = logging.getLogger(__name__)

#: Clés d'`Library.extra_info` : `{environnement: marque}` des mises à jour relevées, `{environnement:
#: {version, at, by}}` des versions qu'un administrateur a choisi d'ignorer.
UPDATE_KEY = 'update'
IGNORED_KEY = 'update_ignored'
#: Les verdicts d'une mise à jour simulée (en-tête du module).
CLEAN, MOVES, UNRESOLVED = 'clean', 'moves', 'unresolved'
#: Le temps de simulation d'une nuit : au-delà, les mises à jour restantes attendent la suivante (une
#: simulation pip prend de quelques secondes à cinq minutes, `simuler_installation`).
SIMULATION_BUDGET_S = 20 * 60


def _now():
    return datetime.now(dt_timezone.utc)


def item_id(key: str, environment: str) -> str:
    from .unused_libraries import item_id as join
    return join(key, environment)


def split_item_id(value: str) -> tuple:
    from .unused_libraries import split_item_id as split
    return split(value)


def _newer(published: str, declared: str) -> bool:
    """`published` est-elle une version STABLE strictement plus récente que `declared` ?"""
    from packaging.version import InvalidVersion, Version
    try:
        latest = Version(published)
        return not latest.is_prerelease and latest > Version(declared)
    except InvalidVersion:
        return False


def targets(lib, platform=None, executing=None) -> list:
    """`[(environnement, distribution, version déclarée)]` où `lib` pourrait monter — les conditions 1,
    2 et 4 de l'en-tête (la 3 et la 5 se mesurent au relevé). `platform` et `executing` : le socle et
    les environnements qui exécutent, lus une fois par le relevé."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.services.library_index import _normalise, platform_libraries
    from wama.common.utils.service_supervision import executing_environments
    platform = platform_libraries() if platform is None else platform
    if lib.vendor or _normalise(lib.key) in platform:
        return []
    executing = set(executing_environments() if executing is None else executing)
    return [(environment, spec_distribution(spec), spec.partition('==')[2])
            for environment, spec in sorted(lib.targets().items())
            if environment in executing and '==' in (spec or '')]


def verdict_of(lib, distribution: str, version: str, environment: str) -> dict:
    """La route d'installation jouée d'avance pour `distribution==version` dans `environment` :
    `{verdict, note, moved}` (en-tête du module)."""
    from .model_installer import library_pip_options, moved_packages, simuler_installation
    spec = f'{distribution}=={version}'
    constraints, no_deps = library_pip_options(lib)
    simulation = simuler_installation(spec, constraints=constraints, no_deps=no_deps,
                                      environment=environment)
    if not simulation.get('ok'):
        return {'verdict': UNRESOLVED, 'moved': [],
                'note': f"pip ne la résout pas dans cet environnement : "
                        f"{str(simulation.get('error') or '')[:300]}"}
    moved = moved_packages(simulation, spec)
    if moved:
        said = ', '.join(f"{m['paquet']} {m['installee']} → {m['deviendrait']}" for m in moved)
        return {'verdict': MOVES, 'moved': moved,
                'note': f"elle déplacerait des paquets installés ({said}) : l'installation la "
                        "refuserait telle quelle — le rôle `librarian` mesure les contraintes ou "
                        "l'environnement à part qu'il lui faudrait"}
    return {'verdict': CLEAN, 'moved': [], 'note': "elle entre seule : rien de déjà installé ne bouge"}


def check(now=None, budget_s: float = SIMULATION_BUDGET_S, release_of=None) -> dict:
    """Le relevé de nuit : MARQUE chaque mise à jour (`extra_info['update'][environnement]`), retire la
    marque de celles qui ne sont plus à faire. `release_of(distribution)` remplace la lecture de PyPI
    (`published_release`). Rend `{'marked', 'cleared', 'deferred', 'unread'}`."""
    from wama.common.models import Library
    from wama.common.services.library_index import (environment_version, platform_libraries,
                                                    published_release)
    from wama.common.utils.service_supervision import executing_environments
    now = now or _now()
    release_of = release_of or published_release
    platform, executing = platform_libraries(), executing_environments()
    started, releases = time.monotonic(), {}
    marked, cleared, deferred, unread = [], [], [], []
    for lib in Library.objects.exclude(pip_spec='').order_by('key'):
        info = dict(lib.extra_info or {})
        marks = dict(info.get(UPDATE_KEY) or {})
        before = dict(marks)
        ignored = info.get(IGNORED_KEY) or {}
        seen = set()
        for environment, distribution, declared in targets(lib, platform, executing):
            seen.add(environment)
            if environment_version(distribution, environment) != declared:
                marks.pop(environment, None)
                continue
            if distribution not in releases:
                releases[distribution] = release_of(distribution)
            release = releases[distribution]
            if release is None:
                unread.append(distribution)
                continue                    # PyPI muet : la marque d'hier reste ce qu'on sait
            latest = release['version']
            if (not _newer(latest, declared)
                    or (ignored.get(environment) or {}).get('version') == latest):
                marks.pop(environment, None)
                continue
            mark = marks.get(environment) or {}
            if mark.get('from') == declared and mark.get('to') == latest and mark.get('verdict'):
                continue                    # rien n'a changé depuis la simulation
            if time.monotonic() - started > budget_s:
                deferred.append(item_id(lib.key, environment))
                continue
            marks[environment] = {
                'from': declared, 'to': latest, 'at': now.isoformat(),
                **verdict_of(lib, distribution, latest, environment),
                # Les FAITS que PyPI publie de la version : ce que « Mettre à jour » écrit au manifeste.
                'requires_python': release.get('requires_python') or '',
                'dependencies': list(release.get('dependencies') or [])}
            marked.append(item_id(lib.key, environment))
        for environment in [e for e in marks if e not in seen]:
            marks.pop(environment)          # l'environnement n'est plus une cible de la librairie
        cleared += [item_id(lib.key, e) for e in before if e not in marks]
        if marks == before:
            continue
        if marks:
            info[UPDATE_KEY] = marks
        else:
            info.pop(UPDATE_KEY, None)
        Library.objects.filter(pk=lib.pk).update(extra_info=info)
    logger.info('[library_updates] relevées : %s ; retirées : %s ; reportées : %s ; PyPI muet : %s',
                marked, cleared, deferred, sorted(set(unread)))
    return {'marked': marked, 'cleared': cleared, 'deferred': deferred,
            'unread': sorted(set(unread))}


def pending() -> list:
    """`[(librairie, environnement, marque)]` des mises à jour relevées."""
    from wama.common.models import Library
    out = []
    for lib in Library.objects.filter(extra_info__has_key=UPDATE_KEY).order_by('key'):
        for environment, mark in sorted(((lib.extra_info or {}).get(UPDATE_KEY) or {}).items()):
            out.append((lib, environment, mark or {}))
    return out


def updated_manifest(lib, environment: str, mark: dict) -> dict | None:
    """Le manifeste de `lib` à la version de `mark` dans `environment` — celui du corpus, sinon son
    extraction ; None quand la librairie n'a pas de manifeste."""
    from wama.common.manifests.builtin.library import (corpus_manifest, extract_library,
                                                       spec_distribution)
    from wama.common.utils.service_supervision import reference_environment
    source = corpus_manifest(lib.key) or extract_library(lib.key)
    if not source:
        return None
    manifest = copy.deepcopy(source)
    body = manifest.setdefault('body', {})
    install = body.setdefault('install', {})
    distribution = spec_distribution(lib.targets().get(environment) or install.get('pip') or lib.key)
    spec = f"{distribution}=={mark['to']}"
    environments = dict(install.get('environments') or {})
    if environment in environments:
        environments[environment] = spec
        install['environments'] = environments
    if environment == reference_environment() and (not environments or environment in environments):
        install['pip'] = spec
        if mark.get('requires_python'):
            install['requires_python'] = mark['requires_python']
        body.setdefault('identity', {})['version'] = mark['to']
        body['dependencies'] = list(mark.get('dependencies') or [])
        manifest['source'] = {**(manifest.get('source') or {}), 'ref': f'pypi:{spec}'}
    return manifest


def decide(value: str, accept: bool, user=None, now=None) -> dict:
    """MET À JOUR (`accept`) ou IGNORE la version proposée, `value` = `<librairie>@<environnement>`.
    Seul un verdict `clean` se met à jour ; la version déclarée doit être celle que la marque a
    simulée. Rend `{'done': bool, …}`."""
    from wama.common.manifests.corpus import write_library
    from wama.common.manifests.ingest import validate, write_back
    from wama.common.models import Library
    from .model_installer import request_library_action
    now = now or _now()
    key, environment = split_item_id(value)
    lib = Library.objects.filter(key=key).first()
    mark = (((lib.extra_info or {}).get(UPDATE_KEY) or {}).get(environment) if lib else None) or {}
    if not mark:
        return {'done': False, 'reason': "aucune mise à jour n'est proposée pour cette librairie dans "
                                         "cet environnement"}
    info = dict(lib.extra_info or {})
    marks = dict(info.get(UPDATE_KEY) or {})
    marks.pop(environment, None)
    if marks:
        info[UPDATE_KEY] = marks
    else:
        info.pop(UPDATE_KEY, None)
    if not accept:
        ignored = dict(info.get(IGNORED_KEY) or {})
        ignored[environment] = {'version': mark.get('to'), 'at': now.isoformat(),
                                'by': getattr(user, 'username', '') or ''}
        info[IGNORED_KEY] = ignored
        Library.objects.filter(pk=lib.pk).update(extra_info=info)
        return {'done': True, 'ignored': value, 'version': mark.get('to')}
    if mark.get('verdict') != CLEAN:
        return {'done': False, 'reason': mark.get('note') or "cette version n'entre pas seule"}
    declared = dict((e, v) for e, _d, v in targets(lib)).get(environment)
    if declared != mark.get('from'):
        Library.objects.filter(pk=lib.pk).update(extra_info=info)
        return {'done': False, 'reason': f"la version déclarée a changé depuis le relevé "
                                         f"({mark.get('from')} → {declared or 'aucune'})"}
    manifest = updated_manifest(lib, environment, mark)
    if manifest is None:
        return {'done': False, 'reason': "la librairie n'a pas de manifeste à mettre à jour"}
    errors = list(validate(manifest) or [])
    if errors:
        return {'done': False, 'reason': 'manifeste invalide : ' + ' ; '.join(map(str, errors[:3]))}
    projection = write_back(manifest, apply=True)
    if isinstance(projection, dict) and projection.get('error'):
        return {'done': False, 'reason': projection['error']}
    Library.objects.filter(pk=lib.pk).update(extra_info=info)
    corpus = write_library(manifest)
    result = request_library_action(key, 'install', user=user, via='library_update',
                                    environment=environment)
    if not result.get('ok'):
        return {'done': False, 'corpus': corpus, 'reason': result.get('error') or 'installation refusée',
                **{k: v for k, v in result.items() if k not in ('ok', 'error')}}
    return {'done': True, 'corpus': corpus, 'version': mark['to'],
            **{k: v for k, v in result.items() if k != 'ok'}}
