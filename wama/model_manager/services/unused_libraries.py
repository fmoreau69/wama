"""
LIBRAIRIES INUTILISÉES — celles que plus rien n'exige dans un environnement, PROPOSÉES au retrait ;
ENVIRONNEMENTS dont plus aucun modèle n'a besoin, SIGNALÉS (multi-venv, étape 5 — accord de Fabien
du 2026-12-08). Le pendant, pour les librairies, des modèles inutilisés (`unused_models`) : la même
marque, la même file de supervision, la même décision d'un administrateur.

UNE LIBRAIRIE INSTALLÉE DANS UN ENVIRONNEMENT EST PROPOSÉE AU RETRAIT quand TOUT ceci est vrai
(les conditions se cumulent ; chacune est MESURÉE, aucune n'est supposée) :
  1. elle y est installée — mesuré dans le venv (`installed_distributions`), pas lu au registre ;
  2. elle n'est ni vendorisée (son retrait n'est pas une route, `uninstall_library`) ni du SOCLE
     (`identity.role` = `platform` : le contrat d'exécution commun, que rien n'importe forcément —
     gunicorn —, `library_index.platform_libraries`) ;
  2 bis. elle a été installée depuis un INDEX (`library_index.distribution_origin` vide) : une
     installation tirée d'un dépôt git, d'un dossier ou d'une version locale (`+cu128`), la route ne
     saurait pas la REMETTRE (`pip_spec_error`) — la condition 4 bis des mises à jour (2026-12-08) —,
     sauf quand le manifeste DÉCLARE cette origine (`install.origin`, `model_installer.origin_mismatch`
     vide : la route la remet de là, 2026-12-08) ;
  3. aucun fichier du code de WAMA n'importe un de ses modules (`library_index.scan_imports`,
     relu à chaque relevé — le code bouge entre deux nuits) ;
  4. aucun modèle qui s'exécute dans cet environnement ne l'exige par son backend
     (`environment_runner.environment_models` → `library_index.executor_libraries`) ;
  5. aucune distribution installée dans cet environnement ni aucun manifeste du corpus n'en a
     besoin (`model_installer.library_requirers`, la garde même du retrait) ;
  6. aucun administrateur ne l'a gardée dans cet environnement depuis `UNUSED_AFTER_DAYS` jours (la
     durée des modèles inutilisés).

UN ENVIRONNEMENT SECONDAIRE CONSTRUIT dont plus aucun modèle ne fait son premier environnement
(`environment_models` vide) est SIGNALÉ, sans geste : le retirer toucherait la connaissance de ce
qui a fait tourner un pipeline — un modèle d'une app du Lab, par exemple (Fabien, 2026-12-08 : « on
pourra voir ça le jour où on devra réellement retirer un venv »).

CE QUI SE FAIT ICI, ET CE QUI NE S'Y FAIT PAS : `flag` (tâche nocturne) MARQUE les librairies
proposées (`Library.extra_info['unused']`, par environnement) et relève les environnements sans
modèle (au cache, relu par la supervision) ; un ADMINISTRATEUR valide (→ `request_library_action`
« uninstall », la route du retrait, qui refait ses gardes et journalise) ou garde. Rien n'est retiré
sans lui.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as dt_timezone

logger = logging.getLogger(__name__)

#: Clés d'`Library.extra_info` : `{environnement: {at}}` des propositions, `{environnement: {at,
#: by}}` des refus d'un administrateur.
UNUSED_KEY = 'unused'
KEPT_KEY = 'kept_installed'
#: Les environnements secondaires construits dont plus aucun modèle n'a besoin, relevés chaque
#: semaine : le relevé vit plus d'une semaine, la ligne de supervision ne disparaît pas entre deux.
UNUSED_ENVIRONMENTS_CACHE = 'model_manager:unused_environments'
UNUSED_ENVIRONMENTS_TTL = 8 * 24 * 3600
#: Séparateur de l'identifiant d'une proposition : `<librairie>@<environnement>`.
ITEM_SEPARATOR = '@'


def _now():
    return datetime.now(dt_timezone.utc)


def _parse(stamp):
    from .unused_models import _parse as parse
    return parse(stamp)


def item_id(key: str, environment: str) -> str:
    return f'{key}{ITEM_SEPARATOR}{environment}'


def split_item_id(value: str) -> tuple:
    key, _, environment = str(value or '').rpartition(ITEM_SEPARATOR)
    return key, environment


def update_info(lib_pk, change) -> dict | None:
    """Réécrit `Library.extra_info` RELU SOUS VERROU : `change(info)` modifie le dictionnaire relu,
    seules les clés qu'il touche changent — une décision, une marque de l'autre relevé écrites
    pendant une simulation de plusieurs minutes ne s'effacent pas (le motif de
    `model_sync`, `select_for_update`). Rend l'`extra_info` écrit, None si la ligne a disparu."""
    from django.db import transaction

    from wama.common.models import Library
    with transaction.atomic():
        fresh = Library.objects.select_for_update().filter(pk=lib_pk).first()
        if fresh is None:
            return None
        info = dict(fresh.extra_info or {})
        change(info)
        Library.objects.filter(pk=lib_pk).update(extra_info=info)
        return info


def put_marks(info: dict, key: str, marks: dict) -> None:
    """`info[key] = marks`, la clé retirée quand `marks` est vide."""
    if marks:
        info[key] = marks
    else:
        info.pop(key, None)


def _distribution(lib, environment: str) -> str:
    """Le nom de distribution de `lib` dans `environment` — celui qu'installe et retire la route."""
    from wama.common.manifests.builtin.library import spec_distribution
    return spec_distribution(lib.targets().get(environment) or lib.pip_spec or lib.key) or lib.key


def imported_modules() -> frozenset:
    """Les modules de tête que le code de WAMA importe — résolus ou non vers une distribution du
    processus (`scan_imports`) : une librairie d'un autre environnement n'a pas de distribution ici,
    ses modules s'y lisent quand même. Relu à chaque appel (le cache du scan est d'un processus)."""
    from wama.common.services.library_index import scan_imports
    scan_imports.cache_clear()
    return frozenset(module for entry in scan_imports().values() for module in entry['modules'])


def model_needs(environment: str) -> dict:
    """`{distribution normalisée: [modèles]}` qu'exigent les backends des modèles dont
    `environment` est le premier environnement (`environment_models`)."""
    from wama.common.services.environment_runner import environment_models
    from wama.common.services.library_index import _normalise, executor_libraries
    needs = {}
    for row, executor in environment_models(environment):
        for name in executor_libraries(executor):
            needs.setdefault(_normalise(name), []).append(row.model_key)
    return needs


def evaluate(now=None) -> list:
    """Le verdict de CHAQUE librairie du registre installée dans chaque environnement où WAMA
    exécute (`executing_environments` : ni un venv Windows, que la route ne retire pas, ni un
    environnement inachevé — la lecture des mises à jour) :
    `[{library, environment, version, blockers, proposable}]`. Lecture seule."""
    from wama.common.models import Library
    from wama.common.services.library_index import (_normalise, installed_distributions,
                                                    platform_libraries)
    from wama.common.utils.service_supervision import executing_environments
    now = now or _now()
    imports = imported_modules()
    platform = platform_libraries()
    rows = []
    for environment in executing_environments():
        measured = installed_distributions(environment)
        needs = None
        for lib in Library.objects.all().order_by('key'):
            dist = _distribution(lib, environment)
            installed = measured.get(_normalise(dist)) or {}
            version = installed.get('version')
            if not version:
                continue
            if needs is None:
                needs = model_needs(environment)
            blockers = blockers_of(lib, environment, dist, imports=imports, needs=needs, now=now,
                                   platform=platform, origin=installed.get('origin') or '')
            rows.append({'library': lib.key, 'environment': environment, 'version': version,
                         'blockers': blockers, 'proposable': not blockers})
    return rows


def _declared_origin_holds(lib, dist: str, environment: str) -> bool:
    """Le manifeste de `lib` DÉCLARE-t-il l'origine d'où vient sa distribution installée
    (`install.origin`, `model_installer.origin_mismatch`) ? La route sait alors la remettre."""
    if not lib.origin:
        return False
    from wama.common.services.library_index import environment_distribution
    from .model_installer import origin_mismatch
    found = environment_distribution(dist, environment)
    return found is not None and not origin_mismatch(found, lib.origin)


def blockers_of(lib, environment: str, dist: str = '', *, imports=None, needs=None, now=None,
                platform=None, origin=None) -> list:
    """Ce qui empêche de proposer le retrait de `lib` de `environment` ([] : rien) — les
    conditions 2 à 6 de l'en-tête, des moins coûteuses aux plus coûteuses (`library_requirers`
    relit le corpus des manifestes). `origin` : celle de l'installation mesurée (None : relue)."""
    from wama.common.services.library_index import (_normalise, distribution_modules,
                                                    installed_distributions, platform_libraries)
    from .model_installer import library_requirers
    from .unused_models import UNUSED_AFTER_DAYS
    now = now or _now()
    dist = dist or _distribution(lib, environment)
    if lib.vendor:
        return ["librairie vendorisée : son retrait n'est pas une route"]
    platform = platform_libraries() if platform is None else platform
    if _normalise(lib.key) in platform:
        return ["librairie du socle (`platform`) : le contrat d'exécution commun"]
    if origin is None:
        origin = (installed_distributions(environment).get(_normalise(dist)) or {}).get('origin') or ''
    if origin and not _declared_origin_holds(lib, dist, environment):
        return [f"installée hors index ({origin}) : la route ne saurait pas la remettre"]
    kept = _parse((((lib.extra_info or {}).get(KEPT_KEY) or {}).get(environment) or {}).get('at'))
    if kept and now - kept < timedelta(days=UNUSED_AFTER_DAYS):
        return [f"gardée par un administrateur le {kept:%d/%m/%Y}"]
    imports = imported_modules() if imports is None else imports
    modules = sorted(distribution_modules(dist, environment) & imports)
    if modules:
        return [f"importée par le code de WAMA ({', '.join(modules)})"]
    needs = model_needs(environment) if needs is None else needs
    models = needs.get(_normalise(dist)) or needs.get(_normalise(lib.key)) or []
    if models:
        return [f"exigée par le backend de {', '.join(sorted(models)[:5])}"
                + (f" (+{len(models) - 5})" if len(models) > 5 else '')]
    requirers = library_requirers(lib.key, dist, environment=environment)
    if requirers['packages'] or requirers['manifests']:
        return ['requise par ' + ', '.join(requirers['packages'] + requirers['manifests'])]
    return []


def unused_environments() -> list:
    """Les environnements SECONDAIRES construits dont plus aucun modèle ne fait son premier
    environnement — signalés, jamais proposés au retrait (décision de Fabien du 2026-12-08)."""
    from wama.common.services.environment_runner import environment_models
    from wama.common.utils.service_supervision import executing_environments, reference_environment
    reference = reference_environment()
    return [environment for environment in executing_environments()
            if environment != reference and not environment_models(environment)]


def flag(now=None) -> dict:
    """MARQUE les librairies proposées au retrait (`extra_info['unused'][environnement]`), retire la
    marque de celles qui ne le sont plus, et relève les environnements sans modèle. Rend
    `{'proposed': [...], 'cleared': [...], 'environments': [...]}`."""
    from django.core.cache import cache

    from wama.common.models import Library
    now = now or _now()
    verdicts = {}
    for row in evaluate(now):
        verdicts.setdefault(row['library'], {})[row['environment']] = row
    proposed, cleared = [], []
    for lib in Library.objects.all():
        marks = dict((lib.extra_info or {}).get(UNUSED_KEY) or {})
        before = dict(marks)
        for environment, row in (verdicts.get(lib.key) or {}).items():
            if row['proposable']:
                marks[environment] = {'at': (marks.get(environment) or {}).get('at') or now.isoformat(),
                                      'version': row['version']}
                proposed.append(item_id(lib.key, environment))
        # Une marque qui n'est plus proposable — ou d'une librairie qui n'y est plus installée.
        for environment in list(marks):
            row = (verdicts.get(lib.key) or {}).get(environment)
            if row is None or not row['proposable']:
                marks.pop(environment)
                cleared.append(item_id(lib.key, environment))
        if marks != before:
            update_info(lib.pk, lambda fresh, marks=marks: put_marks(fresh, UNUSED_KEY, marks))
    environments = unused_environments()
    cache.set(UNUSED_ENVIRONMENTS_CACHE, {'environments': environments, 'at': now.isoformat()},
              UNUSED_ENVIRONMENTS_TTL)
    logger.info('[unused_libraries] proposées : %s ; retirées : %s ; environnements sans modèle : %s',
                proposed, cleared, environments)
    return {'proposed': proposed, 'cleared': cleared, 'environments': environments}


def flagged() -> list:
    """`[(librairie, environnement, marque)]` des propositions en cours."""
    from wama.common.models import Library
    out = []
    for lib in Library.objects.filter(extra_info__has_key=UNUSED_KEY).order_by('key'):
        for environment, mark in sorted(((lib.extra_info or {}).get(UNUSED_KEY) or {}).items()):
            out.append((lib, environment, mark or {}))
    return out


def decide(value: str, accept: bool, user=None, now=None) -> dict:
    """RETIRE (`accept`) ou GARDE une librairie proposée, `value` = `<librairie>@<environnement>`.
    Les conditions sont REFAITES : une librairie importée ou exigée depuis la marque n'est pas
    retirée. Le retrait passe par la route (`request_library_action` « uninstall » : une tâche, les
    gardes du retrait refaites, le journal daté) ; un geste déjà en cours sur la librairie fait
    attendre la décision (`busy_reason`) ; rend `{'done': bool, …}`."""
    from wama.common.models import Library
    from .model_installer import busy_reason, request_library_action
    now = now or _now()
    key, environment = split_item_id(value)
    lib = Library.objects.filter(key=key).first()
    marks = dict(((lib.extra_info or {}).get(UNUSED_KEY) or {}) if lib else {})
    if lib is None or environment not in marks:
        return {'done': False, 'reason': "cette librairie n'est pas proposée au retrait de cet environnement"}
    busy = busy_reason(key)
    if busy:
        return {'done': False, 'reason': busy}

    def withdraw(info):
        fresh = dict(info.get(UNUSED_KEY) or {})
        fresh.pop(environment, None)
        put_marks(info, UNUSED_KEY, fresh)
        if not accept:
            info[KEPT_KEY] = {**(info.get(KEPT_KEY) or {}),
                              environment: {'at': now.isoformat(), 'by': getattr(user, 'username', '') or ''}}
    if not accept:
        update_info(lib.pk, withdraw)
        return {'done': True, 'kept': value}
    blockers = blockers_of(lib, environment, now=now)
    update_info(lib.pk, withdraw)
    if blockers:
        return {'done': False, 'reason': 'plus proposée : ' + ' ; '.join(blockers)}
    result = request_library_action(key, 'uninstall', user=user, via='unused_libraries',
                                    environment=environment)
    if not result.get('ok') or result.get('already_running'):
        return {'done': False, 'reason': result.get('error') or busy_reason(key) or 'retrait refusé',
                **{k: v for k, v in result.items() if k not in ('ok', 'error')}}
    return {'done': True, **{k: v for k, v in result.items() if k != 'ok'}}
