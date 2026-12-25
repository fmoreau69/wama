"""
MODÈLES INUTILISÉS — ceux que plus rien n'utilise dans WAMA, PROPOSÉS à la désinstallation
(2026-12-06, demande de Fabien : « un mécanisme qui vérifie si un modèle n'est plus utilisé nulle
part dans wama et propose de le désinstaller dans ce cas » ; définition validée le même jour).

UN MODÈLE LOCAL INSTALLÉ EST PROPOSÉ quand TOUT ceci est vrai (les conditions se cumulent) :
  1. aucun CHOIX stocké ne le nomme — colonne de card, réglage mémorisé, réglage de lot
     (`succession.choices_naming`, les endroits que la succession dérive déjà) ;
  2. aucun autre modèle installé n'en a besoin — mêmes poids, ou dorsale
     (`model_installer.rows_depending_on`, la garde de la désinstallation) ;
  3. le tirage AUTOMATIQUE ne le retient jamais — chaque select de modèle déclaré par une app
     (`auto_model.catalog_fields`), chaque tâche de son lot, curseur 0 / 50 / 100, budget
     24 / 16 / 8 / 4 Go, pour le système et pour chaque propriétaire de modèle privé ;
  4. il est COMPARÉ par au moins un de ces tirages : un modèle qu'aucun select ne propose
     (assistant, rôles, espaces de vecteurs, modèles secondaires d'un moteur) a un usage qui ne
     se mesure pas ici — il n'est JAMAIS proposé. Un modèle dont le tirage dépend de l'élément
     (`options_resolution` qui lit un champ : besoin, voix ; « auto » `silent`, la règle propre de
     l'app) non plus ;
  5. aucun USAGE depuis `UNUSED_AFTER_DAYS` jours (accord de Fabien : « une condition
     complémentaire ») — le dernier usage relevé (`AIModel.last_used_at`, écrit par
     `model_sync.persist_model_usage`), une durée de traitement apprise ou une mesure de VRAM.
     Les usages ne sont relevés que depuis `USAGE_TRACKED_SINCE` : avant `UNUSED_AFTER_DAYS` jours
     de relevé, ni « aucun usage noté » ni un indice ancien ne prouvent rien — rien n'est proposé.

SECOND MOTIF, « DOMINÉ » (2026-12-19, `WAMA_QUALITE §10.13` décision 6) : un autre modèle installé de
sa tâche le bat sur chaque mesure interne qu'ils partagent, intervalles disjoints, sans coûter plus
(`internal_quality.dominance`). Seuls les blocages durs l'empêchent (refus récent, poids nécessaires
à un autre modèle) ; son usage et ses choix sont DITS dans la raison. La marque porte le motif et la
raison (`extra_info['unused']`), que la supervision affiche.

CE QUI SE FAIT ICI, ET CE QUI NE S'Y FAIT PAS : `flag` (tâche nocturne) MARQUE les proposés
(`extra_info['unused']`) et retire la marque de ceux qui ne le sont plus ; la supervision les
liste (`model_manager/supervision.py`) ; un ADMINISTRATEUR valide (→ `uninstall_model`, la route
de désinstallation, qui refuse un modèle chargé ou des poids partagés) ou refuse (le modèle est
gardé et n'est plus proposé pendant `UNUSED_AFTER_DAYS` jours). Rien n'est désinstallé sans lui.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone as dt_timezone

logger = logging.getLogger(__name__)

#: Jours sans usage au-delà desquels un modèle peut être proposé (accord de Fabien, 2026-12-06).
UNUSED_AFTER_DAYS = 60
#: Premier jour où WAMA relève les usages (`persist_model_usage`) ; avant, `last_used_at` n'était
#: écrit par personne.
USAGE_TRACKED_SINCE = datetime(2026, 12, 6, tzinfo=dt_timezone.utc)
#: Positions du curseur et budgets de carte simulés pour les tirages.
DRAW_INTENTS = (0, 50, 100)
DRAW_BUDGETS_GB = (24.0, 16.0, 8.0, 4.0)
#: Clés d'`extra_info` : la proposition en cours, le refus d'un administrateur.
UNUSED_KEY = 'unused'
KEPT_KEY = 'kept_installed'


def _now():
    return datetime.now(dt_timezone.utc)


def _parse(stamp):
    if not stamp:
        return None
    if isinstance(stamp, datetime):
        return stamp if stamp.tzinfo else stamp.replace(tzinfo=dt_timezone.utc)
    try:
        found = datetime.fromisoformat(str(stamp))
    except ValueError:
        return None
    return found if found.tzinfo else found.replace(tzinfo=dt_timezone.utc)


def installed_local_models():
    """Les modèles LOCAUX installés que la désinstallation peut retirer."""
    from ..models import AIModel, EXECUTION_LOCAL
    return AIModel.objects.filter(execution=EXECUTION_LOCAL, is_downloaded=True, is_proposed=False)


def last_usage(model):
    """Le dernier USAGE relevé de `model`, ou None : le relevé du gouverneur (`last_used_at`), une
    durée de traitement apprise (`ModelRuntimeStat`), une mesure de VRAM au chargement."""
    from ..models import ModelRuntimeStat
    found = [model.last_used_at,
             _parse(((model.extra_info or {}).get('vram_measured') or {}).get('at'))]
    found += list(ModelRuntimeStat.objects.filter(model_key=model.model_key)
                  .values_list('updated_at', flat=True))
    found = [_parse(s) for s in found if s]
    return max(found) if found else None


def _draw_domains():
    """`[(app, champ, domaine, dépend de l'élément)]` : chaque select de modèle déclaré par une app
    réelle, son domaine (`options_query`) et les affinages CONSTANTS de son tirage
    (`options_resolution`, hors ceux qui lisent un champ de l'élément)."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.sandbox import non_sandbox_apps
    from wama.common.utils.auto_model import (FIELD_RESOLUTION_KEYS, RANKING_RESOLUTION_KEYS,
                                              RESOLUTION_KEYS, catalog_fields, forecast_is_silent)
    # Un affinage qui ne fait que CLASSER (usage, famille d'épreuves) laisse le tirage « auto »
    # reproductible : seuls ceux qui restreignent l'éligibilité le rendent dépendant de l'élément.
    restricting = tuple(k for k in FIELD_RESOLUTION_KEYS if k not in RANKING_RESOLUTION_KEYS)
    out = []
    for app in non_sandbox_apps(APP_CATALOG):
        try:
            fields = catalog_fields(app)
        except Exception:
            logger.debug('[unused_models] schéma illisible : %s', app, exc_info=True)
            continue
        for field in fields:
            domain = dict(field.get('options_query') or {})
            declared = field.get('options_resolution') or {}
            for key in RESOLUTION_KEYS:
                if key not in FIELD_RESOLUTION_KEYS and declared.get(key):
                    domain[key] = declared[key]
            # Un « auto » par GROUPE de tâche (`auto:<tâche>`) tire dans SA tâche
            # (`resolve_model_choice`) : un tirage par tâche, comme au lancement.
            if field.get('options_auto') == 'group' and ',' in str(domain.get('task') or ''):
                for task in str(domain['task']).split(','):
                    out.append((app, field.get('name'), {**domain, 'task': task.strip()},
                                any(declared.get(key) for key in restricting)))
                continue
            # La règle PROPRE de l'app, qui dépend des entrées de chaque élément — « auto » `silent`,
            # ou une liste de plusieurs tâches que l'app tranche au lancement : la prévision se tait
            # (`auto_model.forecast_is_silent`), le tirage commun ne la reproduit pas.
            dependent = (forecast_is_silent(field.get('options_auto'), domain.get('task'),
                                            declared.get('needs'))
                         or any(declared.get(key) for key in restricting))
            out.append((app, field.get('name'), domain, dependent))
    return out


def _draw(domain: dict, user, budget, intent, exclude=()):
    """La clé catalogue que le tirage « auto » retient pour ce domaine, ou None — `select_model_id`,
    la voie de `resolve_model_choice`, sans préférence au résident (la résidence du moment ne dit
    rien d'un usage durable)."""
    from wama.common.utils.model_keys import AUTO, catalog_key
    from wama.model_manager.services import select_model_id
    found = dict(domain)
    source = found.pop('source', None)
    got = select_model_id(source, requested=AUTO, fallback=None, vram_budget_gb=budget,
                          quality_intent=intent, prefer_loaded=False, user=user,
                          exclude=list(exclude) or None, **found)
    return catalog_key(got, source) if got and source else got


def _pool(domain: dict, user) -> list:
    """Tous les modèles que ce tirage peut comparer, dans son ordre — retirés un à un."""
    keys = []
    while True:
        got = _draw(domain, user, 1e6, 50, exclude=keys)
        if not got or got in keys:
            return keys
        keys.append(got)


def draw_coverage(users=None) -> dict:
    """`{'pooled', 'drawn', 'dependent', 'drawn_by'}` : les modèles qu'au moins un tirage compare,
    ceux qu'au moins un retient (avec le premier tirage qui le retient), ceux d'un tirage qui dépend
    de l'élément. `users` : les comptes pour qui tirer (défaut : le système, puis chaque propriétaire
    d'un modèle privé installé). Lecture seule — aucun modèle chargé."""
    from django.contrib.auth import get_user_model
    from ..models import AIModel
    if users is None:
        owners = set(installed_local_models().exclude(owner__isnull=True)
                     .values_list('owner_id', flat=True))
        users = [None] + list(get_user_model().objects.filter(pk__in=owners))
    pooled, drawn, dependent, drawn_by = set(), set(), set(), {}
    for app, name, domain, item_dependent in _draw_domains():
        for user in users:
            try:
                pool = _pool(domain, user)
            except Exception:
                logger.debug('[unused_models] tirage illisible : %s.%s', app, name, exc_info=True)
                continue
            (dependent if item_dependent else pooled).update(pool)
            if item_dependent or not pool:
                continue
            tasks = {(m.capabilities or {}).get('task') for m in
                     AIModel.objects.filter(model_key__in=pool).only('capabilities')}
            variants = [domain] + ([{**domain, 'task': t} for t in sorted(t for t in tasks if t)]
                                   if len(tasks) > 1 and not domain.get('task') else [])
            for variant in variants:
                for budget in DRAW_BUDGETS_GB:
                    for intent in DRAW_INTENTS:
                        got = _draw(variant, user, budget, intent)
                        if got and got not in drawn:
                            drawn.add(got)
                            drawn_by[got] = (f"{app}.{name}"
                                             + (f" ({variant['task']})" if variant is not domain else '')
                                             + f", curseur {intent}, {budget:g} Go")
    return {'pooled': pooled, 'drawn': drawn, 'dependent': dependent, 'drawn_by': drawn_by}


def _hard_blockers(model, now, index=None) -> list:
    """Ce qui empêche de proposer `model` quel que soit le MOTIF : un refus récent d'un
    administrateur, un autre modèle installé qui a besoin de ses poids."""
    from .model_installer import rows_depending_on, weights_dir_of
    blockers = []
    kept = _parse(((model.extra_info or {}).get(KEPT_KEY) or {}).get('at'))
    if kept and now - kept < timedelta(days=UNUSED_AFTER_DAYS):
        blockers.append(f"gardé par un administrateur le {kept:%d/%m/%Y}")
    if model.source != 'ollama':
        target = weights_dir_of(model, index)
        if target is not None:
            sharing, dependents = rows_depending_on(model, target, index)
            if sharing or dependents:
                blockers.append('nécessaire à ' + ', '.join(m.model_key for m in sharing + dependents))
    return blockers


def _usage_blockers(model, now) -> list:
    """Ce qui empêche de dire `model` INUTILISÉ : un usage, un relevé trop court, un choix qui le
    nomme — dit aussi, pour information, dans la raison d'un modèle DOMINÉ."""
    from .succession import choices_naming
    blockers = []
    window = timedelta(days=UNUSED_AFTER_DAYS)
    used = last_usage(model)
    if used and now - used < window:
        blockers.append(f"utilisé le {used:%d/%m/%Y}")
    # Avant le relevé, seuls des indices PARTIELS (une durée apprise, une mesure) : un indice ancien
    # ne prouve pas qu'il n'y a pas eu d'usage depuis. Rien ne se propose avant la durée entière.
    if now - USAGE_TRACKED_SINCE < window:
        blockers.append(f"usages relevés depuis le {USAGE_TRACKED_SINCE:%d/%m/%Y} seulement "
                        f"(il en faut {UNUSED_AFTER_DAYS} jours)")
    named = choices_naming(model.model_key)
    count = sum(named['cards'].values()) + named['settings'] + named['batches']
    if count:
        blockers.append(f"choisi {count} fois (cards, réglages, lots)")
    return blockers


def _cheap_blockers(model, now, index=None) -> list:
    """Ce qui empêche de proposer `model` comme INUTILISÉ sans simuler un tirage : un refus récent,
    un modèle qui en a besoin, un usage, un relevé trop court, un choix qui le nomme."""
    return _hard_blockers(model, now, index) + _usage_blockers(model, now)


# ── Le motif « DOMINÉ » (2026-12-19, `WAMA_QUALITE §10.13` décision 6) ─────────────────────────────
# Un modèle qu'un autre modèle installé de sa tâche bat sur chaque mesure interne qu'ils partagent,
# intervalles disjoints, sans coûter plus (`internal_quality.dominance`). Même proposition, même
# marque, même décision d'un administrateur — jamais une seconde file. Seuls les blocages DURS
# l'empêchent : un usage ou un choix se DIT dans la raison, la mesure ayant montré qu'il y a mieux.
DOMINATED = 'dominated'
UNUSED = 'unused'


def no_costlier(x_key: str, y_key: str) -> bool:
    """Y ne coûte-t-il pas plus que X ? La règle de coût du tirage (`model_selector.select_model`) :
    la vitesse apprise quand la paire est comparable (`eta_estimator.comparable_speeds` — les deux
    chronométrés, même unité), sinon l'empreinte en mémoire (`model_footprint_gb`, la cascade
    commune). Un coût inconnu ne permet pas de le dire : False."""
    from ..models import AIModel
    from .eta_estimator import comparable_speeds
    from .memory_manager import model_footprint_gb
    speeds = comparable_speeds([x_key, y_key])
    if speeds:
        return speeds[y_key] <= speeds[x_key]
    rows = {m.model_key: m for m in AIModel.objects.filter(model_key__in=[x_key, y_key])}
    if len(rows) < 2:
        return False
    gb_x, _ = model_footprint_gb(rows[x_key], offload=False)
    gb_y, _ = model_footprint_gb(rows[y_key], offload=False)
    return bool(gb_x and gb_y and gb_y <= gb_x)


def dominated_models(models=None) -> dict:
    """`{clé: {'by', 'measures'}}` des modèles locaux installés que la mesure dit DOMINÉS dans leur
    tâche (`internal_quality.dominance`). Lecture seule."""
    from .internal_quality import dominance
    by_task: dict = {}
    for model in (installed_local_models() if models is None else models):
        task = (model.capabilities or {}).get('task')
        if task:
            by_task.setdefault(task, []).append(model.model_key)
    out = {}
    for keys in by_task.values():
        if len(keys) >= 2:
            out.update(dominance(keys, no_costlier))
    return out


def dominated_reason(verdict: dict, names: dict) -> str:
    """La RAISON d'un modèle dominé, en clair : par qui, sur quelles mesures, sur combien d'éléments."""
    by = verdict['by']
    parts = [f"{m['metric']} ({m['protocol']}"
             + (f", usage {m['usage']}" if m.get('usage') else '') + f", {m['items']} éléments communs, "
             f"écart {m['low']:+.1%} à {m['high']:+.1%})" for m in verdict['measures']]
    return (f"dominé par « {names.get(by) or by} » : moins bon sur chaque mesure partagée — "
            + ' ; '.join(parts) + ' — et il ne coûte pas plus')


def evaluate(now=None, coverage=None, dominated=None) -> list:
    """Le verdict de CHAQUE modèle local installé : `[{model_key, name, disk_gb, last_used,
    blockers, proposable, motive, reason}]` — proposable comme INUTILISÉ quand aucune condition ne
    l'empêche, ou comme DOMINÉ quand la mesure le dit et qu'aucun blocage dur ne l'empêche
    (`motive` : `unused` | `dominated` | '' ; `reason` : la phrase de la proposition). Lecture seule."""
    from wama.common.utils.model_locations import installed_snapshots
    now = now or _now()
    coverage = coverage if coverage is not None else draw_coverage()
    models = list(installed_local_models())
    dominated = dominated if dominated is not None else dominated_models(models)
    names = {m.model_key: m.name for m in models}
    index = installed_snapshots()
    rows = []
    for model in models:
        key = model.model_key
        blockers = []
        if key in coverage['dependent']:
            blockers.append("son tirage dépend de l'élément (besoin, voix, langue lue à l'étape) : "
                            "usage non mesurable")
        elif key not in coverage['pooled']:
            blockers.append("aucun select de modèle ne le compare : usage non mesurable ici")
        elif key in coverage['drawn']:
            blockers.append(f"tiré automatiquement ({coverage['drawn_by'].get(key, '')})")
        if not blockers:
            blockers = _cheap_blockers(model, now, index)
        motive, reason = ('' if blockers else UNUSED), ''
        if not blockers:
            reason = (f"aucun choix ne le nomme, aucun modèle n'en a besoin, aucun tirage automatique "
                      f"ne le retient, aucun usage depuis {UNUSED_AFTER_DAYS} jours")
        elif key in dominated and not _hard_blockers(model, now, index):
            motive = DOMINATED
            reason = dominated_reason(dominated[key], names)
            # Tout ce qui l'aurait gardé comme « inutilisé » se DIT : un tirage qui le retient
            # encore, un usage, un choix (revérification du 2026-12-19 : le tirage était omis).
            still = blockers + [b for b in _usage_blockers(model, now) if b not in blockers]
            if still:
                reason += ' (à savoir : ' + ' ; '.join(still) + ')'
        used = last_usage(model)
        rows.append({'model_key': key, 'name': model.name, 'disk_gb': model.disk_gb,
                     'last_used': used.isoformat() if used else None,
                     'blockers': blockers, 'proposable': bool(motive),
                     'motive': motive, 'reason': reason})
    return rows


def flag(now=None) -> dict:
    """MARQUE les modèles proposés à la désinstallation (`extra_info['unused']`) et retire la marque
    de ceux qui ne le sont plus. Rend `{'proposed': [...], 'cleared': [...]}`."""
    from ..models import AIModel
    now = now or _now()
    verdicts = {row['model_key']: row for row in evaluate(now)}
    proposed, cleared = [], []
    for model in AIModel.objects.filter(model_key__in=list(verdicts)):
        info = dict(model.extra_info or {})
        row = verdicts[model.model_key]
        if row['proposable']:
            info[UNUSED_KEY] = {'at': (info.get(UNUSED_KEY) or {}).get('at') or now.isoformat(),
                                'last_used': row['last_used'], 'motive': row['motive'],
                                'reason': row['reason']}
            proposed.append(model.model_key)
        elif UNUSED_KEY in info:
            info.pop(UNUSED_KEY)
            cleared.append(model.model_key)
        else:
            continue
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)
    # Une marque sur un modèle qui n'est plus installé (désinstallé ailleurs) n'a plus d'objet.
    for model in AIModel.objects.filter(extra_info__has_key=UNUSED_KEY).exclude(
            model_key__in=list(verdicts)):
        info = dict(model.extra_info or {})
        info.pop(UNUSED_KEY, None)
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)
        cleared.append(model.model_key)
    logger.info('[unused_models] proposés : %s ; retirés : %s', proposed, cleared)
    return {'proposed': proposed, 'cleared': cleared}


def flagged():
    """Les modèles marqués « proposés à la désinstallation », encore installés."""
    return installed_local_models().filter(extra_info__has_key=UNUSED_KEY).order_by('name')


def decide(model_key: str, accept: bool, user=None, now=None) -> dict:
    """DÉSINSTALLE (`accept`) ou GARDE un modèle proposé. Les conditions qui se relisent sans
    simuler de tirage sont REFAITES : un modèle utilisé ou choisi depuis la marque n'est pas
    désinstallé. Rend `{'done': bool, …}` ; la désinstallation passe par la route
    (`uninstall_model`), qui refuse un modèle chargé ou des poids partagés."""
    from ..models import AIModel
    from .model_installer import uninstall_model
    now = now or _now()
    model = flagged().filter(model_key=model_key).first()
    if model is None:
        return {'done': False, 'reason': "ce modèle n'est pas proposé à la désinstallation"}
    info = dict(model.extra_info or {})
    mark = info.pop(UNUSED_KEY, None) or {}
    if not accept:
        info[KEPT_KEY] = {'at': now.isoformat(), 'by': getattr(user, 'username', '') or ''}
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)
        return {'done': True, 'kept': model_key}
    # Le motif se REFAIT : un modèle dominé l'est-il encore (une mesure neuve a pu le relever) ?
    if mark.get('motive') == DOMINATED:
        blockers = _hard_blockers(model, now)
        # Sa tâche seule : rejuger tout le catalogue (bootstrap compris) dans un clic n'apprend rien
        # de plus (revérification du 2026-12-19).
        task = (model.capabilities or {}).get('task')
        peers = [m for m in installed_local_models() if (m.capabilities or {}).get('task') == task]
        if not blockers and model_key not in dominated_models(peers):
            blockers = ['plus dominé par la mesure']
    else:
        blockers = _cheap_blockers(model, now)
    if blockers:
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)
        return {'done': False, 'reason': 'plus proposé : ' + ' ; '.join(blockers)}
    result = uninstall_model(model_key, via='unused_models')
    if not result.get('ok'):
        return {'done': False, 'reason': result.get('error') or 'désinstallation refusée',
                **{k: v for k, v in result.items() if k not in ('ok', 'error')}}
    # La désinstallation a réécrit la ligne : la marque se retire de ce qu'elle porte MAINTENANT.
    model.refresh_from_db()
    info = dict(model.extra_info or {})
    if info.pop(UNUSED_KEY, None) is not None:
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)
    return {'done': True, **{k: v for k, v in result.items() if k != 'ok'}}
