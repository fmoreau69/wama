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
  4. elle n'est pas vendorisée (épinglée à un commit, pas à une version PyPI). Le SOCLE (`identity.role`
     = `platform`, `library_index.platform_libraries`) est relevé et simulé comme les autres, mais sa
     marque est en SIMULATION SEULE (`simulation_only`) : ni « Mettre à jour » ni l'installation —
     décision de Fabien du 2026-12-08 : voir les mises à jour possibles du contrat d'exécution commun
     (sa montée déplace toute la pile) sans les appliquer, jusqu'à une période creuse décidée ;
  4 bis. la distribution INSTALLÉE vient d'un index sous une version publique
     (`library_index.distribution_origin`, 2026-12-08 — mesuré ce jour-là : suno-bark tiré d'un commit
     git, vibevoice d'un dossier local, torch, torchaudio et torchvision de l'index de PyTorch en
     `+cu128`) : la version que PyPI publie sous le même nom n'en est pas la suite, la proposer
     remplacerait du code par un autre. Le relevé les COMPTE (`outside_index`), sans les proposer ;
  5. PyPI publie une version STABLE plus récente (`library_index.published_release`, une pré-version
     n'est pas proposée) qu'aucun administrateur n'a ignorée pour cet environnement.

LE VERDICT est celui de la route d'installation, joué d'avance : `simuler_installation` de la version
publiée, avec les contraintes que la librairie déclare (`library_pip_options`), dans l'environnement :
  • `clean`   — elle entre seule : rien de déjà installé ne bouge, et l'état qui en résulterait ne
               rompt aucune exigence qu'il ne rompait déjà (`library_index.new_ruptures`) ;
               « Mettre à jour » l'applique ;
  • `breaks`  — rien ne bougerait, mais une exigence serait rompue (2026-12-08, question de Fabien
               sur `--no-deps`) : ce que la nouvelle version exige et que pip ne résout pas sous
               `no_deps`, ou ce qu'une distribution déjà là exige d'elle (pip ne relit jamais les
               exigences de ce qu'il ne touche pas). Non applicable, la ligne le dit ;
  • `moves`   — elle déplacerait des paquets installés : l'installation la REFUSERAIT telle quelle
               (`moved_refusal`). Le bouton « Chercher les contraintes (librarian) » de la fiche de la
               librairie (un administrateur) joue la mesure du rôle `librarian`
               (`settle_library_constraints` — sa moitié MÉCANIQUE : pour une version d'une librairie
               déjà décrite, le LLM n'a rien à ajouter) : des contraintes qui la font entrer seule
               passent la marque à `clean` et seront écrites au manifeste ; sinon la marque garde
               ce que la mesure a dit (`settle`) ;
  • `unresolved` — pip ne la résout pas dans cet environnement : la ligne le dit, sans geste.
Une simulation n'est REFAITE que si la version déclarée ou la version publiée a changé depuis la marque
(`Library.extra_info['update'][environnement]`), dans un budget de temps par relevé
(`SIMULATION_BUDGET_S`) — le reste attend le suivant. Le relevé est HEBDOMADAIRE (nuit du vendredi
au samedi, 2026-12-08 : la charge des nuits, tests compris, est à réévaluer — demande de Fabien).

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
CLEAN, MOVES, BREAKS, UNRESOLVED = 'clean', 'moves', 'breaks', 'unresolved'
#: Le temps de simulation d'un relevé (hebdomadaire) : au-delà, les mises à jour restantes attendent le
#: suivant (une simulation pip prend de quelques secondes à cinq minutes, `simuler_installation`).
SIMULATION_BUDGET_S = 40 * 60
#: Ce que dit une mise à jour du SOCLE, simulée seulement (condition 4 de l'en-tête).
SIMULATION_ONLY_NOTE = ("librairie du socle : sa mise à jour est simulée pour la voir, jamais appliquée "
                        "pour l'instant (décision de Fabien du 2026-12-08 — après le multi-venv, en "
                        "période creuse)")


def _now():
    return datetime.now(dt_timezone.utc)


#: Ce qu'une marque EST, en un mot — la pastille de la tuile et la facette « Mise à jour » de la page
#: des librairies (2026-12-09, décision de Fabien : les propositions vivent aussi sur la page du registre).
UPDATE_STATE_LABELS = {CLEAN: 'applicable', MOVES: 'déplacerait des paquets',
                       BREAKS: 'romprait une exigence', UNRESOLVED: 'non résolue'}
SIMULATION_ONLY_LABEL = 'simulée seulement (socle)'


def applicable(mark: dict) -> bool:
    """« Mettre à jour » s'offre-t-il ? — la règle de `decide`, lue par la supervision et la fiche."""
    return (mark or {}).get('verdict') == CLEAN and not (mark or {}).get('simulation_only')


def state_label(mark: dict) -> str:
    """Le mot de `UPDATE_STATE_LABELS` d'une marque ; le socle se dit simulé, quel que soit son verdict."""
    if (mark or {}).get('simulation_only'):
        return SIMULATION_ONLY_LABEL
    return UPDATE_STATE_LABELS.get((mark or {}).get('verdict') or '', 'non résolue')


def mark_note(mark: dict) -> str:
    """Ce que dit une marque de mise à jour, à la supervision comme sur la fiche : son verdict, et
    pour le socle qu'elle n'est que simulée."""
    return ' — '.join(p for p in ((mark or {}).get('note') or '',
                                  SIMULATION_ONLY_NOTE if (mark or {}).get('simulation_only') else '')
                      if p)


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


def targets(lib, executing=None) -> list:
    """`[(environnement, distribution, version déclarée)]` où `lib` pourrait monter — les conditions 1,
    2 et 4 de l'en-tête (la 3 et la 5 se mesurent au relevé ; le socle en est, en simulation seule).
    `executing` : les environnements qui exécutent, lus une fois par le relevé."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.utils.service_supervision import executing_environments
    if lib.vendor:
        return []
    executing = set(executing_environments() if executing is None else executing)
    return [(environment, spec_distribution(spec), spec.partition('==')[2])
            for environment, spec in sorted(lib.targets().items())
            if environment in executing and '==' in (spec or '')]


def verdict_of(lib, distribution: str, version: str, environment: str, measured=None) -> dict:
    """La route d'installation jouée d'avance pour `distribution==version` dans `environment` :
    `{verdict, note, moved, ruptures}` (en-tête du module). `measured` : l'état de l'environnement
    (`library_index.environment_state`), lu une fois par le relevé."""
    from wama.common.services.library_index import environment_state, new_ruptures, said_ruptures
    from .model_installer import (library_build_env, library_build_isolation, library_pip_options,
                                  moved_packages, simuler_installation)
    spec = f'{distribution}=={version}'
    constraints, no_deps = library_pip_options(lib)
    simulation = simuler_installation(spec, constraints=constraints, no_deps=no_deps,
                                      environment=environment,
                                      build_isolation=library_build_isolation(lib),
                                      build_env=library_build_env(lib.key, environment))
    if not simulation.get('ok'):
        return {'verdict': UNRESOLVED, 'moved': [], 'ruptures': [],
                'note': f"pip ne la résout pas dans cet environnement : "
                        f"{str(simulation.get('error') or '')[:300]}"}
    moved = moved_packages(simulation, spec)
    if moved:
        said = ', '.join(f"{m['paquet']} {m['installee']} → {m['deviendrait']}" for m in moved)
        return {'verdict': MOVES, 'moved': moved, 'ruptures': [],
                'note': f"elle déplacerait des paquets installés ({said}) : l'installation la "
                        "refuserait telle quelle — « Chercher les contraintes (librarian) », sur la "
                        "fiche de la librairie, mesure ce qu'il lui faudrait"}
    if measured is None:
        measured = environment_state(environment)
    ruptures = new_ruptures(measured, simulation.get('resolved'))
    if ruptures:
        return {'verdict': BREAKS, 'moved': [], 'ruptures': ruptures,
                'note': f"rien ne bougerait, mais des exigences seraient rompues "
                        f"({said_ruptures(ruptures)}) : ce qui exige ne fonctionnerait plus"}
    return {'verdict': CLEAN, 'moved': [], 'ruptures': [],
            'note': "elle entre seule : rien de déjà installé ne bouge, aucune exigence n'est rompue"}


def check(now=None, budget_s: float = SIMULATION_BUDGET_S, release_of=None, keys=None) -> dict:
    """Le relevé de nuit : MARQUE chaque mise à jour (`extra_info['update'][environnement]`), retire la
    marque de celles qui ne sont plus à faire. `release_of(distribution)` remplace la lecture de PyPI
    (`published_release`) ; `keys` borne le relevé à ces librairies (la route d'un modèle,
    `update_for_classes`). Rend `{'marked', 'cleared', 'deferred', 'unread', 'outside_index'}` —
    `outside_index` : `{<librairie>@<environnement>: origine}` des installations hors index
    (condition 4 bis), jamais proposées."""
    from wama.common.models import Library
    from wama.common.services.library_index import (_normalise, environment_state,
                                                    installed_distributions, platform_libraries,
                                                    published_release)
    from wama.common.utils.service_supervision import executing_environments

    from .unused_libraries import put_marks, update_info
    now = now or _now()
    release_of = release_of or published_release
    platform, executing = platform_libraries(), executing_environments()
    started, releases, states = time.monotonic(), {}, {}
    marked, cleared, deferred, unread, outside = [], [], [], [], {}
    libraries = Library.objects.exclude(pip_spec='').order_by('key')
    if keys is not None:
        libraries = libraries.filter(key__in=list(keys))
    for lib in libraries:
        info = lib.extra_info or {}
        marks = dict(info.get(UPDATE_KEY) or {})
        before = dict(marks)
        ignored = info.get(IGNORED_KEY) or {}
        seen = set()
        only_simulated = _normalise(lib.key) in platform
        for environment, distribution, declared in targets(lib, executing):
            seen.add(environment)
            installed = installed_distributions(environment).get(_normalise(distribution)) or {}
            if installed.get('version') != declared:
                marks.pop(environment, None)
                continue
            if installed.get('origin'):
                outside[item_id(lib.key, environment)] = installed['origin']
                marks.pop(environment, None)
                continue
            if distribution not in releases:
                if time.monotonic() - started > budget_s:
                    deferred.append(item_id(lib.key, environment))
                    continue                # le budget vaut aussi pour les lectures de PyPI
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
            if (mark.get('from') == declared and mark.get('to') == latest and mark.get('verdict')
                    and 'ruptures' in mark):
                # Rien n'a changé depuis la simulation (une marque d'avant la lecture des ruptures se
                # refait) ; le socle, lui, se relit à chaque relevé : un rôle peut avoir changé.
                if bool(mark.get('simulation_only')) != only_simulated:
                    marks[environment] = {**mark, 'simulation_only': only_simulated}
                continue
            if time.monotonic() - started > budget_s:
                deferred.append(item_id(lib.key, environment))
                continue
            if environment not in states:
                states[environment] = environment_state(environment)
            marks[environment] = {
                'from': declared, 'to': latest, 'at': now.isoformat(),
                **verdict_of(lib, distribution, latest, environment, measured=states[environment]),
                # Le SOCLE : simulé, jamais appliqué (décision de Fabien du 2026-12-08).
                'simulation_only': only_simulated,
                # Les FAITS que PyPI publie de la version : ce que « Mettre à jour » écrit au manifeste.
                'requires_python': release.get('requires_python') or '',
                'dependencies': list(release.get('dependencies') or [])}
            marked.append(item_id(lib.key, environment))
        for environment in [e for e in marks if e not in seen]:
            marks.pop(environment)          # l'environnement n'est plus une cible de la librairie
        cleared += [item_id(lib.key, e) for e in before if e not in marks]
        if marks != before:
            update_info(lib.pk, lambda fresh, marks=marks: put_marks(fresh, UPDATE_KEY, unignored(
                fresh, marks)))
    logger.info('[library_updates] relevées : %s ; retirées : %s ; reportées : %s ; PyPI muet : %s ; '
                'hors index : %s', marked, cleared, deferred, sorted(set(unread)), outside)
    return {'marked': marked, 'cleared': cleared, 'deferred': deferred,
            'unread': sorted(set(unread)), 'outside_index': outside}


#: Clé d'`Library.extra_info` : `{version publiée: {classe: bool}}` mesurés dans sa roue
#: (`model_installer.release_defines`) — une roue se télécharge une fois par version et par classe.
RELEASE_CLASSES_KEY = 'release_classes'


#: Le verrou d'une mesure de `update_for_classes` en cours, par librairie (`request_classes_measure`).
CLASSES_MEASURE_PREFIX = 'model_manager:release_classes:'
#: Sa durée de vie : la roue (`release_defines`, 900 s au plus) puis la simulation (`check`).
CLASSES_MEASURE_TTL = 1800


def classes_update_known(key: str, names) -> dict:
    """Ce que la base SAIT déjà de la mise à jour de `key` qui porterait les classes `names` — LECTURE
    SEULE, sans réseau ni pip : le plan d'un modèle se lit dans une requête web (la fiche du modèle,
    `api_model_route`), où la mesure (`update_for_classes` : une roue téléchargée, une simulation pip
    de plusieurs minutes) dépasserait le délai du serveur (revérification du 2026-12-09).
    `{'release', 'defines', 'marks', 'due'}` : la version publiée la plus récente dont la roue a été
    lue pour toutes ces classes, si elle en définit une, ses marques par environnement — et `due`
    vrai quand il reste à MESURER (rien de lu, ou une version qui les définit sans marque : le relevé
    a pu passer à une version plus récente)."""
    from wama.common.models import Library
    wanted = sorted({str(n) for n in (names or ()) if n})
    lib = Library.objects.filter(key=key).first() if key else None
    if lib is None or not wanted:
        return {'release': None, 'defines': None, 'marks': {}, 'due': False}
    info = lib.extra_info or {}
    version = None
    for candidate, known in (info.get(RELEASE_CLASSES_KEY) or {}).items():
        if all(name in (known or {}) for name in wanted) and (version is None
                                                               or _newer(candidate, version)):
            version = candidate
    if version is None:
        return {'release': None, 'defines': None, 'marks': {}, 'due': True}
    if not any(info[RELEASE_CLASSES_KEY][version].get(name) for name in wanted):
        return {'release': version, 'defines': False, 'marks': {}, 'due': False}
    marks = {environment: mark for environment, mark in (info.get(UPDATE_KEY) or {}).items()
             if mark.get('to') == version}
    return {'release': version, 'defines': True, 'marks': marks, 'due': not marks}


def request_classes_measure(key: str, names) -> bool:
    """Demande la mesure `update_for_classes(key, names)` à une tâche de fond — une seule à la fois par
    librairie (verrou au cache, rendu par la tâche). Vrai : elle est partie, ou déjà en cours."""
    from django.core.cache import cache

    from ..tasks import measure_release_classes_task
    lock = CLASSES_MEASURE_PREFIX + key
    if not cache.add(lock, True, CLASSES_MEASURE_TTL):
        return True
    try:
        measure_release_classes_task.delay(key, sorted({str(n) for n in (names or ()) if n}))
    except Exception:  # noqa: BLE001 — broker absent : rien n'est parti, la route le dit
        cache.delete(lock)
        logger.warning('[library_updates] mesure de %s non envoyée', key, exc_info=True)
        return False
    return True


def apart_state(key: str, names) -> tuple:
    """`(état, environnement, version)` d'une version de `key` qui définit une des classes `names`
    (mesuré, `RELEASE_CLASSES_KEY`) dans un environnement À PART : `declared` quand un administrateur
    l'a validée et qu'il reste à l'y installer — ce qui construit l'environnement —, `proposed` quand
    sa proposition attend, `('', '', '')` sinon. Lecture seule, comme `classes_update_known`."""
    from wama.common.manifests import proposals
    from wama.common.models import Library
    lib = Library.objects.filter(key=key).first() if key else None
    if lib is None:
        return '', '', ''
    versions = {version for version, known in ((lib.extra_info or {}).get(RELEASE_CLASSES_KEY) or {}).items()
                if any((known or {}).get(name) for name in names or ())}

    def found(specs):
        return next(((environment, spec.partition('==')[2]) for environment, spec in sorted(specs.items())
                     if spec.partition('==')[2] in versions), None)
    here = lib.targets()
    if declared := found({e: s for e, s in here.items() if lib.installed_in(e) != s.partition('==')[2]}):
        return ('declared', *declared)
    waiting = next((o for o in proposals.pending('library') if o.key == lib.key), None)
    install = ((waiting.body if waiting else None) or {}).get('install') or {}
    specs = install.get('environments') or {}
    if proposed := found({e: s for e, s in specs.items() if here.get(e) != s}):
        return ('proposed', *proposed)
    return '', '', ''


def update_for_classes(key: str, names, now=None, release_of=None) -> dict:
    """La MISE À JOUR de la librairie `key` qui apporterait des classes qu'aucun environnement
    d'exécution ne porte — ce que nomme le `config.json` d'un modèle (la route d'un modèle,
    `tool_api.plan_model_integration`, 2026-12-09, cohere-transcribe-2.0). Une MESURE (réseau, pip) :
    jouée par une tâche de fond (`request_classes_measure`), lue par `classes_update_known`.

    La dernière version que PyPI publie est MESURÉE (sa roue définit-elle une des classes ?) ; si oui,
    elle est relevée tout de suite comme au relevé hebdomadaire (`check`, bornée à cette librairie) :
    même simulation, même verdict, même ligne « Mise à jour de librairie » à la supervision — la route
    ne la décide pas, elle la PROPOSE sans attendre samedi. Rend `{'release', 'defines', 'marks'}` :
    `release` la version publiée (None : PyPI muet), `defines` None si la roue n'a pas pu être lue,
    `marks` les marques de cette version par environnement (vide si elle ne définit rien)."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.models import Library
    from wama.common.services.library_index import published_release

    from .model_installer import release_defines
    from .unused_libraries import update_info
    wanted = sorted({str(n) for n in (names or ()) if n})
    lib = Library.objects.filter(key=key).first()
    if lib is None or not wanted:
        return {'release': None, 'defines': None, 'marks': {}}
    distribution = spec_distribution(lib.pip_spec) or key
    release = (release_of or published_release)(distribution)
    if release is None:
        return {'release': None, 'defines': None, 'marks': {}}
    version = release['version']
    known = dict(((lib.extra_info or {}).get(RELEASE_CLASSES_KEY) or {}).get(version) or {})
    if any(name not in known for name in wanted):
        measured = release_defines(distribution, version, [n for n in wanted if n not in known])
        if measured is None:
            return {'release': version, 'defines': None, 'marks': {}}
        known.update(measured)
        update_info(lib.pk, lambda info: info.__setitem__(
            RELEASE_CLASSES_KEY, {**(info.get(RELEASE_CLASSES_KEY) or {}), version: known}))
    if not any(known.get(name) for name in wanted):
        return {'release': version, 'defines': False, 'marks': {}}
    check(now=now, keys=[lib.key], release_of=lambda _distribution: release)
    lib.refresh_from_db()
    marks = {environment: mark for environment, mark in
             ((lib.extra_info or {}).get(UPDATE_KEY) or {}).items() if mark.get('to') == version}
    return {'release': version, 'defines': True, 'marks': marks}


def unignored(info: dict, marks: dict) -> dict:
    """`marks` moins celles qu'un administrateur a IGNORÉES dans `info` (relu sous verrou) : une
    décision prise pendant le relevé n'est pas défaite par lui."""
    ignored = info.get(IGNORED_KEY) or {}
    return {e: m for e, m in marks.items() if (ignored.get(e) or {}).get('version') != m.get('to')}


def pending() -> list:
    """`[(librairie, environnement, marque)]` des mises à jour relevées."""
    from wama.common.models import Library
    out = []
    for lib in Library.objects.filter(extra_info__has_key=UPDATE_KEY).order_by('key'):
        for environment, mark in sorted(((lib.extra_info or {}).get(UPDATE_KEY) or {}).items()):
            out.append((lib, environment, mark or {}))
    return out


def settle_target(lib, environment: str = '') -> tuple:
    """`(environnement, refus)` de « Chercher les contraintes » sur `lib` : la mise à jour relevée dans
    `environment` — sans lui, la seule dont la version déplacerait des paquets — doit avoir ce
    verdict-là (une version qui entre seule n'a rien à chercher, une que pip ne résout pas non plus)."""
    marks = ((lib.extra_info or {}).get(UPDATE_KEY) or {}) if lib else {}
    if not environment:
        moving = sorted(e for e, m in marks.items() if (m or {}).get('verdict') == MOVES)
        if len(moving) != 1:
            return '', ("aucune mise à jour relevée ne déplacerait de paquets" if not moving else
                        f"plusieurs environnements à choisir : {', '.join(moving)}")
        environment = moving[0]
    mark = marks.get(environment) or {}
    if mark.get('verdict') != MOVES:
        return environment, (f"aucune mise à jour qui déplacerait des paquets n'est relevée dans "
                             f"« {environment} »")
    return environment, settle_elsewhere(lib, environment)


def settle_elsewhere(lib, environment: str) -> str:
    """Pourquoi les contraintes de `lib` ne se cherchent pas dans `environment` ('' : elles s'y cherchent).
    `constraints` vaut pour TOUS les environnements de la librairie (l'installation et la simulation de
    chacun les lisent) : mesurées ailleurs que là où elle vit, elles figeraient celui-là sur les versions
    d'un autre."""
    home = lib.home_environment()
    if len(lib.targets()) > 1 and environment != home:
        return (f"les contraintes d'une librairie valent pour tous ses environnements : "
                f"elles se cherchent dans « {home} », pas dans « {environment} »")
    return ''


def settle(key: str, environment: str = '', user=None, now=None) -> dict:
    """« CHERCHER LES CONTRAINTES (librarian) » d'une mise à jour qui déplacerait des paquets : la
    mesure du rôle `librarian` (`settle_library_constraints`) jouée pour la version proposée dans son
    environnement, puis REJOUÉE avec les contraintes que la librairie déclare déjà — ce que
    l'installation fera. Si la version entre alors seule, la marque passe à `clean` et porte les
    contraintes à écrire au manifeste (`updated_manifest`) ; sinon elle garde ce que la mesure a dit
    (`settled`). Rien n'est installé ni écrit au manifeste : « Mettre à jour » reste la décision.
    Rend `{'ok', 'verdict', 'note', 'environment'}` ou `{'ok': False, 'error'}`."""
    from wama.common.manifests.builtin.library import spec_distribution
    from wama.common.models import Library
    from wama.common.services.library_index import environment_state, new_ruptures, said_ruptures
    from .model_installer import (library_pip_options, moved_packages, settle_library_constraints,
                                  simuler_installation)
    from .unused_libraries import update_info
    now = now or _now()
    lib = Library.objects.filter(key=key).first()
    environment, refusal = settle_target(lib, environment)
    if lib is None or refusal:
        return {'ok': False, 'error': refusal or f"« {key} » absente du registre des librairies"}
    marks = dict((lib.extra_info or {}).get(UPDATE_KEY) or {})
    mark = dict(marks[environment])
    spec = f"{spec_distribution(lib.targets().get(environment) or lib.pip_spec)}=={mark['to']}"
    measured = settle_library_constraints(spec, environment=environment)
    found = measured.get('constraints') or {}
    note = measured.get('note') or ''
    if measured.get('environment'):
        # La 4ᵉ issue de la mesure (un environnement à part) se PROPOSE par le rôle `librarian` ;
        # une mise à jour n'en crée pas : la note ne renvoie pas à une proposition qui n'existe pas.
        note = (note.rsplit(' — décision humaine', 1)[0]
                + " — une mise à jour ne change pas d'environnement : elle reste non applicable")
    verdict = MOVES
    if found:
        pins, no_deps = library_pip_options(lib)
        merged = {}
        if set(pins) | set(found.get('pip') or ()):
            merged['pip'] = sorted(set(pins) | set(found.get('pip') or ()))
        if no_deps or found.get('no_deps'):
            merged['no_deps'] = True
        again = simuler_installation(spec, constraints=merged.get('pip') or [],
                                     no_deps=bool(merged.get('no_deps')), environment=environment)
        ruptures = (new_ruptures(environment_state(environment), again.get('resolved'))
                    if again.get('ok') and not moved_packages(again, spec) else None)
        if ruptures == []:
            verdict = CLEAN
            mark.update({'verdict': CLEAN, 'moved': [], 'ruptures': [], 'constraints': merged,
                         'note': f"elle entre seule avec les contraintes mesurées par le librarian "
                                 f"({note})"})
        elif ruptures:
            note = (f"{note} — mais, avec ces contraintes, des exigences seraient rompues "
                    f"({said_ruptures(ruptures)})")
        else:
            note = (f"{note} — mais, avec les contraintes déjà déclarées, elle déplacerait encore "
                    f"des paquets ou pip ne la résout plus")
    mark['settled'] = {'at': now.isoformat(), 'by': getattr(user, 'username', '') or '',
                       'note': note or "la mesure n'a rien trouvé à déclarer"}
    kept = []

    def write(info):
        fresh = dict(info.get(UPDATE_KEY) or {})
        if (fresh.get(environment) or {}).get('to') == mark.get('to'):
            fresh[environment] = mark       # la mise à jour mesurée attend toujours sa décision
            info[UPDATE_KEY] = fresh
            kept.append(True)
    update_info(lib.pk, write)
    if not kept:
        return {'ok': False, 'error': "la mise à jour a été décidée ou relevée à nouveau pendant la "
                                      "mesure : rien n'est écrit"}
    return {'ok': True, 'verdict': verdict, 'note': mark['settled']['note'] if verdict != CLEAN
            else mark['note'], 'environment': environment}


def updated_manifest(lib, environment: str, mark: dict) -> dict | None:
    """Le manifeste de `lib` à la version de `mark` dans `environment` — celui du corpus, sinon son
    extraction ; None quand la librairie n'a pas de manifeste. Les contraintes que « Chercher les
    contraintes » a mesurées (`mark['constraints']`, `settle`) y sont écrites comme le rôle `librarian`
    les écrit (`write_settled_install`). L'identité de la librairie (pip, version, dépendances) suit
    l'environnement où elle VIT (`Library.home_environment`) : celui de référence, ou, pour une
    librairie qui ne vit qu'ailleurs, le sien."""
    from wama.common.manifests.builtin.library import (corpus_manifest, set_environment_spec,
                                                       extract_library, spec_distribution,
                                                       write_settled_install)
    source = corpus_manifest(lib.key) or extract_library(lib.key)
    if not source:
        return None
    manifest = copy.deepcopy(source)
    body = manifest.setdefault('body', {})
    install = body.setdefault('install', {})
    distribution = spec_distribution(lib.targets().get(environment) or install.get('pip') or lib.key)
    spec = f"{distribution}=={mark['to']}"
    set_environment_spec(install, environment, spec)
    if environment == lib.home_environment():
        install['pip'] = spec
        if mark.get('requires_python'):
            install['requires_python'] = mark['requires_python']
        body.setdefault('identity', {})['version'] = mark['to']
        body['dependencies'] = list(mark.get('dependencies') or [])
        manifest['source'] = {**(manifest.get('source') or {}), 'ref': f'pypi:{spec}'}
    if mark.get('constraints'):
        write_settled_install(manifest, {'constraints': mark['constraints']})
    return manifest


def decide(value: str, accept: bool, user=None, now=None) -> dict:
    """MET À JOUR (`accept`) ou IGNORE la version proposée, `value` = `<librairie>@<environnement>`.
    Seul un verdict `clean` se met à jour ; la version déclarée doit être celle que la marque a
    simulée ; un geste déjà en cours sur la librairie fait attendre la décision (`busy_reason`).
    Rend `{'done': bool, …}`."""
    from wama.common.manifests.corpus import write_library
    from wama.common.manifests.ingest import validate, write_back
    from wama.common.models import Library
    from .model_installer import busy_reason, request_library_action
    from .unused_libraries import put_marks, update_info
    now = now or _now()
    key, environment = split_item_id(value)
    lib = Library.objects.filter(key=key).first()
    mark = (((lib.extra_info or {}).get(UPDATE_KEY) or {}).get(environment) if lib else None) or {}
    if not mark:
        return {'done': False, 'reason': "aucune mise à jour n'est proposée pour cette librairie dans "
                                         "cet environnement"}
    busy = busy_reason(key)
    if busy:
        return {'done': False, 'reason': busy}

    def withdraw(info):
        fresh = dict(info.get(UPDATE_KEY) or {})
        fresh.pop(environment, None)
        put_marks(info, UPDATE_KEY, fresh)
        if not accept:
            info[IGNORED_KEY] = {**(info.get(IGNORED_KEY) or {}), environment: {
                'version': mark.get('to'), 'at': now.isoformat(),
                'by': getattr(user, 'username', '') or ''}}
    if not accept:
        update_info(lib.pk, withdraw)
        return {'done': True, 'ignored': value, 'version': mark.get('to')}
    if mark.get('simulation_only'):
        return {'done': False, 'reason': SIMULATION_ONLY_NOTE}
    if mark.get('verdict') != CLEAN:
        return {'done': False, 'reason': mark.get('note') or "cette version n'entre pas seule"}
    declared = dict((e, v) for e, _d, v in targets(lib)).get(environment)
    if declared != mark.get('from'):
        update_info(lib.pk, withdraw)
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
    update_info(lib.pk, withdraw)
    corpus = write_library(manifest)
    result = request_library_action(key, 'install', user=user, via='library_update',
                                    environment=environment)
    if result.get('already_running'):
        return {'done': False, 'corpus': corpus, 'reason': (
            "le manifeste est à la nouvelle version, mais un autre geste a pris la librairie entre-"
            "temps : son installation reste à lancer (« Installer » sur sa fiche)")}
    if not result.get('ok'):
        return {'done': False, 'corpus': corpus, 'reason': result.get('error') or 'installation refusée',
                **{k: v for k, v in result.items() if k not in ('ok', 'error')}}
    return {'done': True, 'corpus': corpus, 'version': mark['to'],
            **{k: v for k, v in result.items() if k != 'ok'}}
