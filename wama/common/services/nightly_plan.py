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
import re
import statistics
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta
from pathlib import Path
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
    ends: datetime                   # fin effective : la fin réglée
    weekend: bool
    maintenance: list = field(default_factory=list)   # [(libellé, début, fin)]

    @property
    def minutes(self) -> int:
        return max(0, int((self.ends - self.begins).total_seconds() // 60))


#: L'entrée du planning qui démarre la campagne, au bout de l'enchaînement de la nuit.
BEAT_ENTRY = 'nightly-tests'


def maintenance_between(start: datetime, end: datetime, chain_done: bool = False) -> list:
    """`[(libellé, début, fin)]` de la maintenance planifiée qui chevauche `[start, end)` — hors des
    campagnes de tests elles-mêmes (T2 les remplace). Ce qui a commencé avant et y déborde compte.
    Lu une fois pour toutes les nuits d'un plan ; la durée de chaque étape s'apprend de ses passages
    (`calendar.step_minutes`). `chain_done` : l'enchaînement de cette nuit a fini (`beat_chain`) — ses
    étapes ne comptent plus, quoi qu'en disait la prévision."""
    from .calendar import maintenance_windows
    return sorted(((w.title, w.start, w.end)
                   for w in maintenance_windows(start - timedelta(hours=6), end, planned=False)
                   if (w.extra or {}).get('task') != 'common.run_nightly_tests'
                   and not (chain_done and (w.extra or {}).get('chained'))
                   and w.end > start and w.start < end), key=lambda row: row[1])


def night_window(morning: date, rules=None, maintenance=None, chain_done: bool = False) -> NightWindow:
    """La plage de la nuit dont `morning` est le matin. Le début et la fin viennent des réglages
    d'instance ; le samedi et le dimanche matin prennent la fin du week-end. Les tests commencent
    après toute maintenance planifiée qui tombe dans la plage (sauvegardes, purge — décision 2 du
    §12.9 : ils viennent APRÈS elle ; avancer la maintenance leur rend la place d'elle-même).
    `maintenance` : la lecture de `maintenance_between`, faite une fois par le plan ; sinon lue ici.

    La plage va jusqu'à la fin RÉGLÉE (Fabien, 2026-12-26). Elle s'arrêtait avant la première heure
    que l'activité des 60 derniers jours ne tenait pas pour creuse : quelques nuits de développement
    la fermaient à 05:00 toutes les nuits, celles où personne ne travaillait comprises. C'est la
    campagne qui cède la place, à ce qui tourne VRAIMENT (`held_by`)."""
    from wama.accounts import limits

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
        held = [row for row in (maintenance_between(start, end, chain_done) if maintenance is None
                                else maintenance) if row[2] > start and row[1] < end]
    begins = min(max([start] + [row[2] for row in held]), end)
    return NightWindow(morning=morning, start=start, end=end, begins=begins, ends=max(begins, end),
                       weekend=weekend, maintenance=held)


# ── Céder la place (`WAMA_VERIFICATION §12.7`, T3 b) ─────────────────────────────────────────

HELD_BY_DEVELOPMENT = 'développement en cours'
HELD_BY_A_PERSON = "traitement d'une personne sur la carte"


#: Ce que git écrit quand une branche ou une copie de travail change de place SANS rien commiter.
_MOVES_WITHOUT_COMMIT = re.compile(r'checkout|reset|branch|(?:rebase|pull)\b[^:]*\((?:start|finish|abort)\)')


def _commit_moment(line: str) -> Optional[float]:
    """L'heure d'une ligne du journal de git (« ancien neuf auteur heure fuseau<TAB>geste »), ou None si
    elle ne dit pas un commit : un arbre qu'on ouvre (aucun ancien) ou qu'on réaligne."""
    head, _tab, action = line.partition('\t')
    fields = head.split()
    if (len(fields) < 4 or not fields[0].strip('0') or fields[0] == fields[1]
            or _MOVES_WITHOUT_COMMIT.match(action) or action.endswith('Fast-forward')):
        return None
    return float(fields[-2]) if fields[-2].isdigit() else None


def last_commit_at() -> Optional[datetime]:
    """Quand un commit a été fait pour la dernière fois, ici, dans un `git worktree` ou posé droit sur une
    branche (`update-ref` depuis un arbre détaché : HEAD n'en dit rien) — les journaux de git, relus sans lancer git —, ou None — une installation sans dépôt. L'heure se lit sur la LIGNE, pas
    sur le fichier : réaligner une copie de travail l'écrit aussi, et a retenu les tests une heure dans
    la nuit du 2026-12-30."""
    from django.conf import settings
    git, moved = Path(settings.BASE_DIR) / '.git', []
    for log in (git / 'logs' / 'HEAD', *git.glob('worktrees/*/logs/HEAD'),
                *(p for p in (git / 'logs' / 'refs' / 'heads').rglob('*') if p.is_file())):
        try:
            with log.open('rb') as stream:
                stream.seek(max(0, log.stat().st_size - 65536))      # sa fin suffit
                lines = stream.read().decode('utf-8', 'replace').splitlines()
        except OSError:
            continue
        last = next((moment for line in reversed(lines) if (moment := _commit_moment(line))), None)
        if last:
            moved.append(last)
    return datetime.fromtimestamp(max(moved), _tz()) if moved else None


def _development_under_way() -> bool:
    """Un commit récent, ou une tâche de développement de WAMA qui tourne. « Récent » : le réglage
    `TESTS_CALM_MINUTES` — mesuré du 14 au 26/12, les nuits de développement laissent rarement plus
    d'une heure entre deux commits. 0 : le développement ne retient pas les tests."""
    from wama.accounts import limits

    from .dev_tools import running_jobs
    calm = int(limits.general_rule(limits.TESTS_CALM_MINUTES) or 0)
    if not calm:
        return False
    last = last_commit_at()
    return bool(last and datetime.now(_tz()) - last < timedelta(minutes=calm)) or bool(running_jobs())


def _a_person_uses_the_card() -> bool:
    """Une card d'une PERSONNE tourne ou attend sur la carte : ni un compte de test, ni celui des
    évaluations (`resource_governor.requester_tier`, la même frontière que les priorités)."""
    from django.contrib.auth import get_user_model

    from .global_queue import snapshot
    from .resource_governor import requester_tier
    owners = {entry.user_id for entry in snapshot() if entry.user_id}
    return any(not requester_tier(user) for user in get_user_model().objects.filter(pk__in=owners))


def held_by(needs_card: bool) -> str:
    """Ce à quoi un test doit céder la place MAINTENANT, ou '' : le développement pour tous, le
    traitement d'une personne pour un test qui charge un modèle. Une lecture qui échoue ne retient
    rien, et c'est dit au journal."""
    try:
        if _development_under_way():
            return HELD_BY_DEVELOPMENT
        if needs_card and _a_person_uses_the_card():
            return HELD_BY_A_PERSON
    except Exception:
        logger.warning('[nightly] activité en cours illisible', exc_info=True)
    return ''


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


@dataclass(frozen=True)
class Work:
    """Une unité du travail qu'un scénario met en file (`Scenario.queued_work`) : l'entrée d'un
    modèle dans une mesure, que celui qui porte ce travail DÉCLARE au planificateur (2026-12-22 —
    `WAMA_QUALITE §10.13` : « l'évaluation dit ce qui est dû et ce que ça coûte, la campagne décide
    quand »). `minutes` : sa durée MESURÉE, None quand rien ne la mesure ; `since` : la nuit depuis
    laquelle elle est due (None : jamais posée, comme un test jamais joué) ; `resumable` : elle
    s'arrête avant l'échéance et reprend la nuit suivante — elle prend alors ce que la plage laisse à son
    tour, au lieu d'attendre une nuit où elle tiendrait entière ; `last` : elle passe après tout le reste,
    due ou non (le banc du code, décision C8 du 2026-12-21). Deux faits : savoir s'arrêter ne fait pas
    passer en dernier (2026-12-28)."""
    id: str
    minutes: Optional[float]
    since: Optional[date] = None
    resumable: bool = False
    last: bool = False


@dataclass
class Placed:
    """Un scénario — ou une unité de son travail (`work`) — placé (ou reporté) une nuit, avec ses
    facteurs. Une unité de travail porte la criticité et l'intervalle de son scénario."""
    scenario: object
    criticality: str
    minutes: float
    interval: int
    elapsed: Optional[int]            # nuits depuis son dernier passage ; None = jamais joué
    measured: bool
    work: Optional[Work] = None

    @property
    def urgency(self) -> float:
        return float('inf') if self.elapsed is None else self.elapsed / self.interval

    @property
    def id(self) -> str:
        return self.work.id if self.work is not None else self.scenario.id


@dataclass
class NightPlan:
    window: NightWindow
    placed: list = field(default_factory=list)
    deferred: list = field(default_factory=list)      # dus, sans place dans la plage
    over_budget: list = field(default_factory=list)   # critiques placés au-delà de la plage
    #: Le travail mis en file que le plan a placé (`Placed.work`), joué par son scénario.
    work: list = field(default_factory=list)

    @property
    def minutes(self) -> float:
        return sum(p.minutes for p in self.placed) + sum(p.minutes for p in self.work)

    def reserves(self) -> dict:
        """`{scénario: minutes}` — le temps que le plan donne au travail de chaque scénario : la
        campagne le laisse libre aux scénarios joués avant lui (`nightly_tests.run_all`)."""
        out: dict = {}
        for row in self.work:
            out[row.scenario.id] = out.get(row.scenario.id, 0.0) + row.minutes
        return out

    def work_ids(self) -> dict:
        """`{scénario: [identifiant du travail placé, …]}`, dans l'ordre du placement."""
        out: dict = {}
        for row in self.work:
            out.setdefault(row.scenario.id, []).append(row.work.id)
        return out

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


def queued_work(sc) -> list:
    """Le travail que `sc` mettrait en file (`Scenario.queued_work`), `[Work]` dont la durée est
    connue : une unité que rien ne mesure prend la médiane des unités mesurées du même scénario —
    la règle de `code_bench.expected_seconds` (« les siennes, sinon toutes, sinon le délai ») —, et
    sans aucune mesure, le délai que le scénario déclare (le repli d'un scénario jamais mesuré).
    Un fournisseur qui échoue ne prive pas la nuit de ses tests : rien, et c'est dit au journal."""
    if not callable(getattr(sc, 'queued_work', None)):
        return []
    try:
        units = list(sc.queued_work() or ())
    except Exception:
        logger.warning("[nightly] travail en file de %s illisible", sc.id, exc_info=True)
        return []
    known = [u.minutes for u in units if u.minutes]
    fallback = statistics.median(known) if known else (sc.timeout_s or 300) / 60.0
    return [u if u.minutes else replace(u, minutes=fallback) for u in units]


def plan_nights(nights: int = 7, first: Optional[date] = None, scenarios=None, minutes=None,
                last=None, windows=None, rules=None, pull_forward: bool = True) -> list:
    """Le plan des `nights` nuits à venir (la première : `first`, sinon la prochaine).

    Chaque nuit, dans l'ordre :
      1. les tests CRITIQUES dus, toujours — au-delà de la plage s'il le faut, et c'est signalé ;
      2. les autres tests DUS (leur intervalle est écoulé), par urgence décroissante, le plus court
         d'abord à urgence égale, tant qu'ils tiennent dans la plage ; ce qui n'entre pas est
         REPORTÉ, et dit ;
      3. une nuit qui a encore de la place AVANCE les tests dont la moitié de l'intervalle est
         écoulée, les plus urgents d'abord, sans dépasser la charge moyenne qu'exigent les
         intervalles (`steady_minutes`) — sans quoi tous les tests d'une criticité reviendraient la
         même nuit ;
      4. le TRAVAIL qu'un scénario met en file (`Scenario.queued_work`, les entrées de mesure du
         rattrapage) prend le temps qui reste, les plus urgentes d'abord (décision du 2026-12-21,
         « les évaluations prennent le temps qui reste »).
    Une unité de ce travail est placée comme un test (2026-12-22, Fabien : « la plage de temps des
    tests d'évaluation doit être gérée automatiquement par le gestionnaire de l'ensemble des
    tests ») : sa durée mesurée, l'intervalle de la criticité de son scénario, sa nuit d'échéance
    (`Work.since`) — due, elle concourt avec les tests dus à l'étape 2 ; une unité qui se reprend
    (`Work.resumable`) prend ce qui reste à son tour plutôt que d'attendre une nuit où elle tiendrait
    entière ; celle qui passe en dernier (`Work.last`) prend ce que tout le reste a laissé.
    Son scénario, qui la met en file, est placé avec elle. Aucune part n'est réservée d'avance : un
    soir où rien n'attend, le travail ne prend rien.
    Les nuits suivantes tiennent compte de ce que les précédentes ont placé.
    `pull_forward=False` : sans l'étape 3 — une nuit qu'on complète a déjà eu sa part d'avance.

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
        factors[sc.id] = (criticality, own, intervals[criticality], measured)
    target = steady_minutes([Placed(sc, *factors[sc.id][:3], None, factors[sc.id][3])
                             for sc in scenarios])
    # Le travail en file, lu UNE fois pour tout le plan ; ce qu'une nuit place n'attend plus les
    # suivantes (une unité qui se reprend garde ce qu'il lui reste).
    pending = {sc.id: {w.id: w for w in queued_work(sc)} for sc in scenarios}
    if not callable(windows):
        # La maintenance, lue UNE fois pour toutes les nuits du plan.
        span = (datetime.combine(first - timedelta(days=1), time(0), _tz()),
                datetime.combine(first + timedelta(days=nights + 1), time(0), _tz()))
        held = maintenance_between(*span)

        def windows(morning):
            return night_window(morning, rules, maintenance=held)

    plans = []
    for offset in range(nights):
        morning = first + timedelta(days=offset)
        window = windows(morning)
        plan = NightPlan(window=window)
        rows, by_id = [], {}
        for sc in scenarios:
            criticality, cost, interval, measured = factors[sc.id]
            previous = last.get(sc.id)
            elapsed = None if previous is None else (morning - previous).days
            rows.append(Placed(sc, criticality, cost, interval, elapsed, measured))
            by_id[sc.id] = rows[-1]
        units = [Placed(by_id[sc_id].scenario, by_id[sc_id].criticality, unit.minutes,
                        by_id[sc_id].interval,
                        None if unit.since is None else max(0, (morning - unit.since).days),
                        True, work=unit)
                 for sc_id, waiting in pending.items() for unit in waiting.values()]
        rank = {c: i for i, c in enumerate(CRITICALITIES)}
        due = sorted((r for r in rows + units if r.urgency >= 1),
                     key=lambda r: (r.criticality != 'critical', -r.urgency, r.minutes,
                                    rank[r.criticality]))
        budget, state = window.minutes, {'used': 0.0}
        placed_ids = set()

        def place(row) -> None:
            plan.placed.append(row)
            placed_ids.add(row.scenario.id)
            state['used'] += row.minutes

        def place_work(row) -> bool:
            """L'unité et, s'il n'y est pas encore, son scénario — qui la met en file."""
            parent = by_id[row.scenario.id]
            extra = 0.0 if parent.scenario.id in placed_ids else parent.minutes
            room = budget - state['used'] - extra
            take = row.minutes if row.minutes <= room else (
                room if row.work.resumable and room > 0 else 0.0)
            if take <= 0:
                return False
            if extra:
                place(parent)
            plan.work.append(Placed(row.scenario, row.criticality, take, row.interval,
                                    row.elapsed, row.measured, work=row.work))
            state['used'] += take
            return True

        for row in due:
            if row.work is not None:
                if not row.work.last and not place_work(row):
                    plan.deferred.append(row)
                continue
            if row.scenario.id in placed_ids:
                continue                  # déjà placé avec son travail
            if row.criticality == 'critical' or state['used'] + row.minutes <= budget:
                place(row)
                if state['used'] > budget:
                    plan.over_budget.append(row)
            else:
                plan.deferred.append(row)
        ahead = sorted((r for r in rows if pull_forward and PULL_FORWARD_SHARE <= r.urgency < 1),
                       key=lambda r: (-r.urgency, r.minutes))
        for row in ahead:
            if row.scenario.id not in placed_ids and \
                    state['used'] + row.minutes <= min(budget, target):
                place(row)
        # Le travail qui n'était pas encore dû prend le temps qui reste ; le banc du code
        # (`Work.last`) vient EN DERNIER, dû ou non : il prend le reste de la nuit (décision C8 du
        # 2026-12-21), sans priver de place ce qui passe avant lui.
        for row in sorted((r for r in units if r.urgency < 1 and not r.work.last),
                          key=lambda r: (-r.urgency, r.minutes)):
            place_work(row)
        for row in sorted((r for r in units if r.work.last),
                          key=lambda r: (-r.urgency, r.minutes)):
            if not place_work(row) and row.urgency >= 1:
                plan.deferred.append(row)
        for row in plan.placed:
            last[row.scenario.id] = morning
        for row in plan.work:
            left = row.work.minutes - row.minutes
            waiting = pending[row.scenario.id]
            if left > 0.01:
                waiting[row.work.id] = replace(row.work, minutes=left)
            else:
                waiting.pop(row.work.id, None)
        plans.append(plan)
    return plans


# ── T2 : la campagne JOUE le plan (2026-12-15, `WAMA_VERIFICATION §12.6`) ────────────────────

#: La marge laissée sous le délai de redélivrance du broker : une campagne n'en approche jamais.
REDELIVERY_MARGIN = timedelta(minutes=15)
#: Combien de temps le battement garde la plage d'une nuit avant de la relire (un réglage changé
#: sur la page « Seuils et limites » vaut donc au plus tard une demi-heure après).
WINDOW_CACHE_S = 1800
#: Retenue par le développement, la campagne part au plus tard à cette marge de la fin de plage : les
#: tests critiques (24 min mesurées le 2026-12-26) y tiennent, et passent quoi qu'il arrive.
HELD_START_MARGIN = timedelta(hours=1)
#: Un complément de nuit se calcule en 10 à 25 s (mesuré le 2026-12-27) : sans cette marge, le dernier
#: test qu'il place, au ras de la fin, était reporté aussitôt.
REFILL_MARGIN = timedelta(minutes=1)
#: La marque « cette nuit a eu sa campagne », posée une seule fois (`cache.add`).
NIGHT_MARK_S = 36 * 3600
#: Une campagne coupée reprend au plus ce nombre de fois dans la nuit : un test qui tue son worker ne
#: doit pas le retuer jusqu'au matin.
MAX_RESUMES = 2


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


def _was_cut(mark) -> bool:
    """La campagne partie est-elle MORTE en route ? La preuve commune des traitements de cards
    (`process_control.is_task_on_dead_process`) : sa tâche a démarré, dans un processus qui n'existe
    plus — même si son numéro a resservi après un redémarrage de la machine (`_note_process`). En file,
    finie, en échec, ou poursuivie par un worker qui s'arrête en douceur, elle ne l'est pas."""
    from wama.common.utils.process_control import is_task_on_dead_process, task_owner
    task = mark.get('task') if isinstance(mark, dict) else ''
    return bool(task) and is_task_on_dead_process(task, task_owner(task), mark.get('process') or '')


def _note_process(morning: date) -> dict:
    """La campagne est entrée dans CE processus : sa marque en retient l'identité. Rend la marque."""
    import os

    from django.core.cache import cache

    from wama.common.utils.process_control import process_identity
    mark = cache.get(_night_mark(morning))
    if not isinstance(mark, dict):
        return {}
    mark['process'] = process_identity(os.getpid()) or ''
    cache.set(_night_mark(morning), mark, NIGHT_MARK_S)
    return mark


def cut_scenarios(morning: date) -> set:
    """Les scénarios où une campagne de cette nuit s'est arrêtée (`unfinished` de ses rapports). La
    reprise les joue après TOUS les autres, celui qui ferme la nuit compris (`run_all(after_all=…)`) :
    si l'un d'eux tue son worker, les autres seront passés avant lui."""
    from .nightly_tests import reports_dir
    found = set()
    for day in (morning - timedelta(days=1), morning):
        for path in reports_dir().glob(f'nightly_{day:%Y%m%d}_*.json'):
            try:
                report = json.loads(path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                continue
            if (report.get('planned') or {}).get('night') == morning.isoformat():
                found.add(report.get('unfinished'))
    return found - {None, ''}


def _chain_standing(morning: date) -> str:
    """L'enchaînement de la nuit `morning`, jamais celui d'une autre."""
    from .beat_chain import standing
    return standing(BEAT_ENTRY, lambda started: night_of(started) == morning)


def _cached_window(morning: date, chain_done: bool = False) -> tuple:
    """`(début effectif, fin effective)` de la plage de la nuit, gardés `WINDOW_CACHE_S` : le
    battement passe toutes les dix minutes, la plage ne change pas d'un battement à l'autre."""
    from django.core.cache import cache
    key = f"wama:nightly:window:{morning.isoformat()}{':released' if chain_done else ''}"
    found = cache.get(key)
    if found:
        return tuple(found)
    window = night_window(morning, chain_done=chain_done)
    found = (window.begins, window.ends)
    cache.set(key, found, WINDOW_CACHE_S)
    return found


def start_if_due(now: Optional[datetime] = None) -> dict:
    """Le battement : démarre la campagne de la nuit, UNE fois, si sa plage est ouverte. Sinon il ne
    fait que le dire (`waiting` : l'heure d'ouverture, ou l'enchaînement sauvegardes → purge qui
    n'a pas fini — sa fin rappelle cette fonction, `beat_chain` ; `closed` : la plage est passée ; `already` :
    la campagne de cette nuit est partie ; `held` : du développement est en cours). Retenue, elle
    n'est PAS partie : une campagne qui attendait dans son worker était perdue à la première relance
    de WAMA, et ces nuits-là on relance (relecture à neuf du 2026-12-26).

    Partie puis COUPÉE par une relance (`_was_cut`), elle repart (`resumed`), `MAX_RESUMES` fois au
    plus : le plan est refait, et ce que le rapport écrit au fil de l'eau dit déjà joué cette nuit
    n'est plus dû (`last_nights`)."""
    from celery import uuid
    from django.core.cache import cache
    from django.utils import timezone

    now = now or timezone.now()
    morning = night_of(now)
    chain = _chain_standing(morning)
    begins, ends = _cached_window(morning, chain == 'done')
    answer = {'night': morning.isoformat()}
    if chain == 'running' and now < ends:
        return dict(answer, waiting='sauvegardes et purge en cours')
    if now < begins:
        return dict(answer, waiting=begins.isoformat())
    if now >= ends:
        return dict(answer, closed=ends.isoformat())
    mark = cache.get(_night_mark(morning))
    resumes = mark.get('resumes', 0) if isinstance(mark, dict) else 0
    cut = resumes < MAX_RESUMES and _was_cut(mark)
    if mark and not cut:
        return dict(answer, already=mark['at'] if isinstance(mark, dict) else mark)
    reason = '' if now >= ends - HELD_START_MARGIN else held_by(False)
    waiting = f'{_night_mark(morning)}:held'
    if reason:
        cache.add(waiting, {'since': now.isoformat(), 'why': reason}, NIGHT_MARK_S)
        return dict(answer, held=reason)
    fresh = {'at': now.isoformat(), 'task': uuid(), 'resumes': resumes + 1 if cut else 0}
    first = cache.get(waiting)
    if first:                               # dit au rapport : la campagne, elle, n'a pas vu cette attente
        minutes = (now - datetime.fromisoformat(first['since'])).total_seconds() / 60
        fresh['waited'] = {first['why']: round(minutes)}
    # `add` dans les deux cas : de deux battements qui se suivent de près, un seul lance.
    if not cache.add(f'{_night_mark(morning)}:{resumes + 1}' if cut else _night_mark(morning), fresh,
                     NIGHT_MARK_S):
        return dict(answer, already=now.isoformat())
    if cut:
        cache.set(_night_mark(morning), fresh, NIGHT_MARK_S)
    cache.delete(waiting)
    try:
        from wama.model_manager.services.model_evaluation import settle_lots
        settle_lots()
    except Exception:                       # une card mal rangée ne retient pas la nuit
        logger.exception("[nightly] cards du compte d'évaluation non réconciliées")
    from wama.common.tasks import run_nightly_tests_task
    run_nightly_tests_task.apply_async(kwargs={'night': morning.isoformat()}, task_id=fresh['task'])
    logger.info("[nightly] campagne de la nuit du %s %s (plage %s → %s)", morning,
                'REPRISE après une coupure' if cut else 'démarrée', begins.isoformat(), ends.isoformat())
    return dict(answer, **{'resumed' if cut else 'started': now.isoformat()})


def run_planned_night(morning: date, plans=None) -> dict:
    """Joue le plan de la nuit `morning` : ses scénarios dans l'ordre du plan (`NightPlan.ordered`),
    chacun seulement s'il finit avant `campaign_deadline` — les critiques partent quand même — et si
    rien de ce qui passe avant lui n'est en cours (`held_by`) : il attend, puis part. Le
    rapport porte le plan (`planned`) : plage réglée, heure de départ, attente d'avant le départ
    (`waited`), reportés au plan, reportés à l'exécution.
    `plans` : injectable (tests) ; sinon `plan_nights(1, first=morning)`, sur ce qu'il RESTE de la
    plage : retenue ou reprise, une campagne part souvent tard, et un plan fait pour la plage entière
    donnait à une mesure des heures déjà passées.

    Une campagne finie avant sa plage la COMPLÈTE (`run_all(refill=…)`, 2026-12-27) : un test jamais
    mesuré compte pour son délai déclaré, bien plus que ce qu'il dure — la nuit du 27, prévue pour
    273 min, en a joué 155 et s'est arrêtée deux heures trop tôt, 528 tests et mesures en attente."""
    from django.utils import timezone

    from .nightly_tests import run_all

    started, mark, refill, live = timezone.now(), _note_process(morning), None, plans is None
    if live:
        whole = night_window(morning, chain_done=_chain_standing(morning) == 'done')
        left = replace(whole, begins=min(max(whole.begins, started), whole.ends))
        plans, opens = plan_nights(1, first=morning, windows=lambda _morning: left), whole.begins
    else:
        opens = plans[0].window.begins
    (plan,) = plans
    deadline = campaign_deadline(started, plan.window.ends)
    if live:
        def refill(done, closing, kept):
            from .nightly_tests import REGISTRY
            now = timezone.now()
            room = replace(plan.window, begins=now,
                           ends=max(now, deadline - REFILL_MARGIN - timedelta(minutes=kept)))
            scenarios = [s for s in REGISTRY if s.id not in done]
            last = {k: v for k, v in last_nights(scenarios).items() if k not in closing}
            return plan_nights(1, first=morning, scenarios=scenarios, last=last, pull_forward=False,
                               windows=lambda _morning: room)[0]
    cut = cut_scenarios(morning)
    rows = plan.ordered()
    planned = {'night': morning.isoformat(), 'begins': opens.isoformat(),
               'started': started.isoformat(), 'waited': mark.get('waited') or {},
               'ends': plan.window.ends.isoformat(), 'deadline': deadline.isoformat(),
               'minutes': round(plan.minutes),
               'deferred': [row.id for row in plan.deferred],
               'over_budget': [row.scenario.id for row in plan.over_budget],
               'work': plan.work_ids(),
               'work_minutes': {k: round(v, 1) for k, v in plan.reserves().items()}}
    # `cadence='planned'` : le rythme que la page « Exploitation » donne à filtrer (`data-f-rythme`).
    return run_all([row.scenario for row in rows], cadence='planned', deadline=deadline,
                   costs={row.scenario.id: row.minutes for row in rows},
                   always={row.scenario.id for row in rows if row.criticality == 'critical'},
                   planned=planned, reserves=plan.reserves(), work=plan.work_ids(),
                   held_by=held_by, after_all=cut, refill=refill)


def planned_windows(start: datetime, end: datetime) -> list:
    """Les plages (`NightWindow`) des nuits qui touchent `[start, end)` — ce que le calendrier dessine
    et RÉSERVE pour les tests (`calendar.maintenance_windows`). La maintenance est lue une fois pour
    toutes les nuits."""
    from wama.accounts.limits import load_rules

    tz = _tz()
    rules = load_rules()
    held = maintenance_between(start - timedelta(days=1), end + timedelta(days=1))
    found = []
    day = start.astimezone(tz).date()
    last = (end.astimezone(tz) + timedelta(days=1)).date()
    while day <= last:
        window = night_window(day, rules, maintenance=held)
        if window.ends > window.begins and window.begins < end and window.ends > start:
            found.append(window)
        day += timedelta(days=1)
    return found
