"""
Le PLACEMENT des tests automatiques — chaque scénario à sa place, dans la plage d'une nuit.
============================================================================

`WAMA_VERIFICATION §12` (plan du 2026-12-15, validé par Fabien le même jour). La nuit a un BUDGET
— une plage MAXIMALE réglée sur la page « Seuils et limites » (`accounts.limits`, réglages
d'instance) — et les scénarios du registre nocturne (`nightly_tests.REGISTRY`) se le partagent selon
leurs FACTEURS :

  * la CRITICITÉ, dérivée de ce que le scénario déclare déjà (`scenario_criticality`), déclarée
    seulement pour s'en écarter (`Scenario.criticality`, ou `nightly_criticality` sur la
    configuration d'une app pour sa suite) ;
  * l'INTERVALLE MAXIMAL sans verdict, par criticité (réglage d'instance) ;
  * la DURÉE, mesurée dans les rapports `nightly_*.json` (médiane des derniers passages) ;
  * le DERNIER PASSAGE, lu dans la grille fonctionnelle (`nightly_tests.functional_grid`).

Les périodicités ne sont plus câblées : elles DÉCOULENT de ces facteurs. Un test critique passe
chaque nuit, un test bas une fois par mois, et la charge d'une nuit tend vers la moyenne qu'exigent
les intervalles — pas vers la plage, qui n'est qu'une borne (« l'idée est plutôt de raccourcir les
plages de tests », Fabien).

Palier T1 (§12.9) : le plan se CALCULE et se LIT (`run_nightly_tests --plan`). Palier T2
(2026-12-15) : la campagne planifiée le JOUE — un battement (`start_if_due`, entrée beat
`nightly-tests`) la démarre une fois par nuit dans sa plage, et `run_planned_night` ne lance un test
que s'il finit avant la fin de la plage, ni au-delà du délai de redélivrance du broker
(`campaign_deadline`). Le calendrier dessine la plage de chaque nuit (`planned_windows`).
"""
from __future__ import annotations

import json
import logging
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

#: Du plus au moins critique. Les libellés et les intervalles sont ceux de la page « Seuils et
#: limites » (`accounts.limits.TESTS_INTERVAL`).
CRITICALITIES = ('critical', 'high', 'normal', 'low')
CRITICALITY_LABELS = {'critical': 'critique', 'high': 'haute', 'normal': 'normale', 'low': 'basse'}

#: L'app des scénarios du SUBSTRAT (rendu, contraste, captures, mise en page) : ses gestes ne sont
#: pas ceux d'une app servie (`WAMA_VERIFICATION §12.4`).
SUBSTRATE_APP = 'common'

#: Rapports relus pour mesurer la durée d'un scénario, et passages retenus par scénario (médiane).
DURATION_REPORTS = 400
DURATION_RUNS = 5

#: Un test est AVANCÉ, une nuit qui a de la place, quand cette part de son intervalle est écoulée :
#: c'est ce qui étale les tests d'une même criticité sur les nuits au lieu de les faire tous revenir
#: la même (`plan_nights`).
PULL_FORWARD_SHARE = 0.5


def scenario_criticality(sc, sandbox_apps=None) -> str:
    """`critical` | `high` | `normal` | `low` — la DÉCLARATION prime ; sinon la règle du §12.4, tirée
    de ce que le scénario déclare déjà :

      * un contrôle de cohérence (`consistency` : docs↔code, secrets, vulnérabilités, intégrité des
        médias) est critique ;
      * un scénario d'une JUMELLE de bac à sable est bas : il mesure le générateur (`§1bis`) ;
      * une suite Django, un traitement réel ou un chargement (VRAM déclarée), un geste du substrat
        (rendu, contraste, captures) sont normaux ;
      * tout le reste — les gestes des apps servies — est haut : c'est ce qui casse quand on touche
        au code de la journée.
    """
    if sc.criticality:
        return sc.criticality
    if sc.stage == 'consistency':
        return 'critical'
    from .nightly_tests import _sandbox_apps
    twins = _sandbox_apps() if sandbox_apps is None else sandbox_apps
    if sc.app in twins:
        return 'low'
    if sc.stage == 'suite' or (sc.vram_gb or 0.0) > 0 or sc.app == SUBSTRATE_APP:
        return 'normal'
    return 'high'


def interval_nights(criticality: str, rules=None) -> int:
    """L'intervalle maximal sans verdict d'une criticité, en nuits — le réglage d'instance."""
    from wama.accounts import limits
    return max(1, int(limits.general_rule(limits.TESTS_INTERVAL[criticality], rules) or 1))


def _tz():
    from .calendar import _beat_timezone
    return _beat_timezone()


def night_of(moment: datetime) -> date:
    """La nuit d'un passage, nommée par son MATIN : 03:00 le 16 → le 16 ; 15:00 le 15 (un passage à
    la main dans la journée) → le 16 aussi, la nuit qui suit ; 11:00 le 16 → le 16."""
    return (moment.astimezone(_tz()) + timedelta(hours=12)).date()


@dataclass
class NightWindow:
    """La plage d'une nuit : bornes réglées, début effectif après la maintenance, fin effective."""
    morning: date
    start: datetime                  # début réglé
    end: datetime                    # fin réglée (semaine ou week-end)
    begins: datetime                 # début effectif : après la maintenance qui tombe dans la plage
    ends: datetime                   # fin effective : avant la première heure non creuse
    weekend: bool
    maintenance: list = field(default_factory=list)   # [(libellé, début, fin)]
    quiet_source: str = ''

    @property
    def minutes(self) -> int:
        return max(0, int((self.ends - self.begins).total_seconds() // 60))


def maintenance_between(start: datetime, end: datetime) -> list:
    """`[(libellé, début, fin)]` de la maintenance planifiée qui chevauche `[start, end)` — hors des
    campagnes de tests elles-mêmes (T2 les remplace). Ce qui a commencé avant et y déborde compte.
    Lu une fois pour toutes les nuits d'un plan : la durée de chaque fenêtre se mesure dans les
    rapports (`calendar.window_minutes`)."""
    from .calendar import maintenance_windows
    return sorted(((w.title, w.start, w.end)
                   for w in maintenance_windows(start - timedelta(hours=6), end, planned=False)
                   if (w.extra or {}).get('task') != 'common.run_nightly_tests'
                   and w.end > start and w.start < end), key=lambda row: row[1])


def night_window(morning: date, rules=None, quiet=None, maintenance=None) -> NightWindow:
    """La plage de la nuit dont `morning` est le matin. Le début et la fin viennent des réglages
    d'instance ; le samedi et le dimanche matin prennent la fin du week-end. Les tests commencent
    après toute maintenance planifiée qui tombe dans la plage (sauvegardes, purge — décision 2 du
    §12.9 : ils viennent APRÈS elle ; avancer la maintenance leur rend la place d'elle-même), et
    s'arrêtent avant la première heure que l'activité mesurée ne tient pas pour creuse
    (`scheduled_actions.quiet_hours`). `maintenance` : la lecture de `maintenance_between`, faite
    une fois par le plan ; sinon lue ici."""
    from wama.accounts import limits

    from .scheduled_actions import quiet_hours

    tz = _tz()
    weekend = morning.weekday() >= 5
    start_hour = int(limits.general_rule(limits.TESTS_START_HOUR, rules))
    end_hour = int(limits.general_rule(limits.TESTS_END_HOUR_WEEKEND if weekend
                                       else limits.TESTS_END_HOUR_WEEKDAY, rules))
    start_day = morning if start_hour < 12 else morning - timedelta(days=1)
    start = datetime.combine(start_day, time(start_hour), tz)
    end = datetime.combine(morning, time(end_hour), tz)
    held = []
    if end > start:
        held = [row for row in (maintenance_between(start, end) if maintenance is None
                                else maintenance) if row[2] > start and row[1] < end]
    begins = max([start] + [row[2] for row in held])
    ends = end
    hours, source = quiet if quiet is not None else quiet_hours()
    moment = begins.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    while moment < end:
        if moment.hour not in hours:
            ends = moment
            break
        moment += timedelta(hours=1)
    return NightWindow(morning=morning, start=start, end=end, begins=min(begins, end),
                       ends=max(min(ends, end), min(begins, end)), weekend=weekend,
                       maintenance=held, quiet_source=source)


def _scenario_keys(sc) -> tuple:
    """Les ids sous lesquels un scénario a pu être écrit aux rapports (renommage, étape ⑥)."""
    from .nightly_tests import former_scenario_id
    return tuple(i for i in (sc.id, former_scenario_id(sc)) if i)


def measured_minutes(scenarios, reports=DURATION_REPORTS, runs=DURATION_RUNS) -> dict:
    """`{id: minutes}` — la MÉDIANE des `runs` derniers passages de chaque scénario, dans les
    `reports` derniers rapports nocturnes. Un scénario jamais mesuré n'y est pas (le planificateur
    prend alors son délai déclaré, `timeout_s`)."""
    from .nightly_tests import reports_dir
    seen: dict = {}
    for path in sorted(reports_dir().glob('nightly_*.json'))[-reports:]:
        try:
            report = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        for result in report.get('results') or []:
            if result.get('scenario_id') and result.get('duration_s') is not None:
                seen.setdefault(result['scenario_id'], []).append(float(result['duration_s']))
    found = {}
    for sc in scenarios:
        durations = [d for key in _scenario_keys(sc) for d in seen.get(key, ())][-runs:]
        if durations:
            found[sc.id] = statistics.median(durations) / 60.0
    return found


def last_nights(scenarios) -> dict:
    """`{id: nuit du dernier passage}` — tout verdict compte (un saut aussi : il a été JOUÉ), lu dans
    la grille fonctionnelle, qui relit tous les rapports et suit les ids renommés."""
    from .nightly_tests import functional_grid
    found = {}
    for app in functional_grid().values():
        for row in app['scenarios']:
            if row.get('never_run') or not row.get('at'):
                continue
            try:
                moment = datetime.fromisoformat(row['at'])
            except ValueError:
                continue
            if moment.tzinfo is None:            # `generated_at` est écrit en UTC
                from datetime import timezone
                moment = moment.replace(tzinfo=timezone.utc)
            found[row['id']] = night_of(moment)
    return {sc.id: found[sc.id] for sc in scenarios if sc.id in found}


@dataclass
class Placed:
    """Un scénario placé (ou reporté) une nuit, avec ses facteurs."""
    scenario: object
    criticality: str
    minutes: float
    interval: int
    elapsed: Optional[int]            # nuits depuis son dernier passage ; None = jamais joué
    measured: bool

    @property
    def urgency(self) -> float:
        return float('inf') if self.elapsed is None else self.elapsed / self.interval


@dataclass
class NightPlan:
    window: NightWindow
    placed: list = field(default_factory=list)
    deferred: list = field(default_factory=list)      # dus, sans place dans la plage
    over_budget: list = field(default_factory=list)   # critiques placés au-delà de la plage

    @property
    def minutes(self) -> float:
        return sum(p.minutes for p in self.placed)

    def ordered(self) -> list:
        """L'ordre de jeu : les chargements de modèles en tête (comme `select_scenarios`), puis ce
        qui occupe la carte, groupé — elle ne se vide qu'une fois —, puis le reste, dans l'ordre du
        placement ; ce qui se déclare joué en dernier (`Scenario.last`) ferme la nuit."""
        return sorted(self.placed, key=lambda p: (getattr(p.scenario, 'last', False),
                                                  p.scenario.stage != 'model_loaded',
                                                  not (p.scenario.vram_gb or 0) > 0))


def steady_minutes(rows) -> float:
    """La charge MOYENNE d'une nuit qu'exigent les intervalles : chaque test, une fois par intervalle.
    C'est la cible d'une nuit — la plage n'est qu'une borne."""
    return sum(row.minutes / row.interval for row in rows)


def plan_nights(nights: int = 7, first: Optional[date] = None, scenarios=None, minutes=None,
                last=None, windows=None, rules=None) -> list:
    """Le plan des `nights` nuits à venir (la première : `first`, sinon la prochaine).

    Chaque nuit, dans l'ordre :
      1. les tests CRITIQUES dus, toujours — au-delà de la plage s'il le faut, et c'est signalé ;
      2. les autres tests DUS (leur intervalle est écoulé), par urgence décroissante, le plus court
         d'abord à urgence égale, tant qu'ils tiennent dans la plage ; ce qui n'entre pas est
         REPORTÉ, et dit ;
      3. une nuit qui a encore de la place AVANCE les tests dont la moitié de l'intervalle est
         écoulée, les plus urgents d'abord, sans dépasser la charge moyenne qu'exigent les
         intervalles (`steady_minutes`) — sans quoi tous les tests d'une criticité reviendraient la
         même nuit.
    Les nuits suivantes tiennent compte de ce que les précédentes ont placé.

    `scenarios`, `minutes`, `last`, `windows` : injectables (tests) ; sinon le registre, les
    rapports, la grille fonctionnelle et `night_window`.
    """
    from .nightly_tests import REGISTRY, _sandbox_apps
    scenarios = [s for s in (REGISTRY if scenarios is None else scenarios) if s.enabled]
    minutes = measured_minutes(scenarios) if minutes is None else minutes
    last = dict(last_nights(scenarios) if last is None else last)
    twins = _sandbox_apps()
    if first is None:
        from django.utils import timezone
        first = night_of(timezone.now() + timedelta(hours=12))
    intervals = {c: interval_nights(c, rules) for c in CRITICALITIES}
    factors = {}
    for sc in scenarios:
        criticality = scenario_criticality(sc, twins)
        measured = sc.id in minutes
        own = minutes[sc.id] if measured else (sc.timeout_s or 300) / 60.0
        # La part de plage laissée au travail qu'il met en file (`Scenario.reserved_minutes`).
        factors[sc.id] = (criticality, own + float(getattr(sc, 'reserved_minutes', 0) or 0),
                          intervals[criticality], measured)
    target = steady_minutes([Placed(sc, *factors[sc.id][:3], None, factors[sc.id][3])
                             for sc in scenarios])
    if not callable(windows):
        # La maintenance et les heures creuses, lues UNE fois pour toutes les nuits du plan.
        from .scheduled_actions import quiet_hours
        quiet = quiet_hours()
        span = (datetime.combine(first - timedelta(days=1), time(0), _tz()),
                datetime.combine(first + timedelta(days=nights + 1), time(0), _tz()))
        held = maintenance_between(*span)

        def windows(morning):
            return night_window(morning, rules, quiet=quiet, maintenance=held)

    plans = []
    for offset in range(nights):
        morning = first + timedelta(days=offset)
        window = windows(morning)
        plan = NightPlan(window=window)
        rows = []
        for sc in scenarios:
            criticality, cost, interval, measured = factors[sc.id]
            previous = last.get(sc.id)
            elapsed = None if previous is None else (morning - previous).days
            rows.append(Placed(sc, criticality, cost, interval, elapsed, measured))
        rank = {c: i for i, c in enumerate(CRITICALITIES)}
        due = sorted((r for r in rows if r.urgency >= 1),
                     key=lambda r: (r.criticality != 'critical', -r.urgency, r.minutes,
                                    rank[r.criticality]))
        budget, used = window.minutes, 0.0
        for row in due:
            if row.criticality == 'critical' or used + row.minutes <= budget:
                plan.placed.append(row)
                used += row.minutes
                if used > budget:
                    plan.over_budget.append(row)
            else:
                plan.deferred.append(row)
        ahead = sorted((r for r in rows if PULL_FORWARD_SHARE <= r.urgency < 1),
                       key=lambda r: (-r.urgency, r.minutes))
        for row in ahead:
            if used + row.minutes <= min(budget, target):
                plan.placed.append(row)
                used += row.minutes
        for row in plan.placed:
            last[row.scenario.id] = morning
        plans.append(plan)
    return plans


# ── T2 : la campagne JOUE le plan (2026-12-15, `WAMA_VERIFICATION §12.6`) ────────────────────

#: La marge laissée sous le délai de redélivrance du broker : une campagne n'en approche jamais.
REDELIVERY_MARGIN = timedelta(minutes=15)
#: Combien de temps le battement garde la plage d'une nuit avant de la relire (un réglage changé
#: sur la page « Seuils et limites » vaut donc au plus tard une demi-heure après).
WINDOW_CACHE_S = 1800
#: La marque « cette nuit a eu sa campagne », posée une seule fois (`cache.add`).
NIGHT_MARK_S = 36 * 3600


def campaign_cap() -> timedelta:
    """La plus longue campagne admise : le délai de redélivrance du broker moins une marge. Au-delà,
    Redis re-livrerait la campagne pendant qu'elle tourne encore (vécu le 2026-10-13 : 6 h 25)."""
    from django.conf import settings
    options = getattr(settings, 'CELERY_BROKER_TRANSPORT_OPTIONS', None) or {}
    return timedelta(seconds=int(options.get('visibility_timeout') or 6 * 3600)) - REDELIVERY_MARGIN


def campaign_deadline(started: datetime, window_end: datetime) -> datetime:
    """L'heure après laquelle aucun test ne PART : la fin de la plage, et jamais plus loin que
    `campaign_cap` après le départ — une plage du week-end plus large que le délai de redélivrance
    ne fait donc jamais rejouer une campagne."""
    return min(window_end, started + campaign_cap())


def _night_mark(morning: date) -> str:
    return f'wama:nightly:night:{morning.isoformat()}'


def _cached_window(morning: date) -> tuple:
    """`(début effectif, fin effective)` de la plage de la nuit, gardés `WINDOW_CACHE_S` : le
    battement passe toutes les dix minutes, la plage ne change pas d'un battement à l'autre."""
    from django.core.cache import cache
    key = f'wama:nightly:window:{morning.isoformat()}'
    found = cache.get(key)
    if found:
        return tuple(found)
    window = night_window(morning)
    found = (window.begins, window.ends)
    cache.set(key, found, WINDOW_CACHE_S)
    return found


def start_if_due(now: Optional[datetime] = None) -> dict:
    """Le battement : démarre la campagne de la nuit, UNE fois, si sa plage est ouverte. Sinon il ne
    fait que le dire (`waiting` : l'heure d'ouverture ; `closed` : la plage est passée ; `already` :
    la campagne de cette nuit est partie)."""
    from django.core.cache import cache
    from django.utils import timezone

    now = now or timezone.now()
    morning = night_of(now)
    begins, ends = _cached_window(morning)
    answer = {'night': morning.isoformat()}
    if now < begins:
        return dict(answer, waiting=begins.isoformat())
    if now >= ends:
        return dict(answer, closed=ends.isoformat())
    if not cache.add(_night_mark(morning), now.isoformat(), NIGHT_MARK_S):
        return dict(answer, already=cache.get(_night_mark(morning)))
    from wama.common.tasks import run_nightly_tests_task
    run_nightly_tests_task.apply_async(kwargs={'night': morning.isoformat()})
    logger.info("[nightly] campagne de la nuit du %s démarrée (plage %s → %s)", morning,
                begins.isoformat(), ends.isoformat())
    return dict(answer, started=now.isoformat())


def run_planned_night(morning: date, plans=None) -> dict:
    """Joue le plan de la nuit `morning` : ses scénarios dans l'ordre du plan (`NightPlan.ordered`),
    chacun seulement s'il finit avant `campaign_deadline` — les critiques partent quand même. Le
    rapport porte le plan (`planned`) : plage, reportés au plan, reportés à l'exécution.
    `plans` : injectable (tests) ; sinon `plan_nights(1, first=morning)`."""
    from django.utils import timezone

    from .nightly_tests import run_all

    started = timezone.now()
    (plan,) = plan_nights(1, first=morning) if plans is None else plans
    deadline = campaign_deadline(started, plan.window.ends)
    rows = plan.ordered()
    planned = {'night': morning.isoformat(), 'begins': plan.window.begins.isoformat(),
               'ends': plan.window.ends.isoformat(), 'deadline': deadline.isoformat(),
               'minutes': round(plan.minutes),
               'deferred': [row.scenario.id for row in plan.deferred],
               'over_budget': [row.scenario.id for row in plan.over_budget]}
    # `cadence='planned'` : le rythme que la page « Exploitation » donne à filtrer (`data-f-rythme`).
    return run_all([row.scenario for row in rows], cadence='planned', deadline=deadline,
                   costs={row.scenario.id: row.minutes for row in rows},
                   always={row.scenario.id for row in rows if row.criticality == 'critical'},
                   planned=planned)


def planned_windows(start: datetime, end: datetime) -> list:
    """Les plages (`NightWindow`) des nuits qui touchent `[start, end)` — ce que le calendrier dessine
    et RÉSERVE pour les tests (`calendar.maintenance_windows`). La maintenance et les heures creuses
    sont lues une fois pour toutes les nuits."""
    from wama.accounts.limits import load_rules

    from .scheduled_actions import quiet_hours

    tz = _tz()
    quiet = quiet_hours()
    rules = load_rules()
    held = maintenance_between(start - timedelta(days=1), end + timedelta(days=1))
    found = []
    day = start.astimezone(tz).date()
    last = (end.astimezone(tz) + timedelta(days=1)).date()
    while day <= last:
        window = night_window(day, rules, quiet=quiet, maintenance=held)
        if window.ends > window.begins and window.begins < end and window.ends > start:
            found.append(window)
        day += timedelta(days=1)
    return found
