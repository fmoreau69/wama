"""
Calendrier — l'activité de WAMA posée sur l'axe du TEMPS.
Doc : `WAMA_MEMORY.md §9bis.1` (la vue) ; plan d'ensemble — trois natures de temps, actions
programmées, placement — : `WAMA_APP_GENERATION_ROUTE.md §10.6` point 13 (« le QUAND »).

⚠ CE N'EST PAS UN NOUVEAU STOCK D'ÉVÉNEMENTS. Presque tout ce qu'un calendrier affiche existe
déjà, horodaté : les items des files (sources du JOURNAL, elles-mêmes dérivées de
`detail_registry`), leurs exécutions (`RunOutcome` + `processing_seconds`), la maintenance de
l'instance (`CELERY_BEAT_SCHEDULE`). Ce module les PROJETTE sur l'axe du temps ; il n'écrit rien.
La seule table neuve du plan, celle des actions PROGRAMMÉES, n'arrive qu'à l'étape 3.

TROIS NATURES DE TEMPS (§10.6 point 13) :
- `observed` — ce qui a eu lieu : dérivé, aucune table ;
- `predicted` — ce qui aura lieu par construction : occurrences beat ; fin d'un traitement EN
  COURS par le débit observé (début mesuré au gouverneur) ; passage de la purge de rétention
  (étape 2, 2026-09-28) — calculé à la lecture ;
- `declared` — ce que quelqu'un a voulu (étape 3, `ScheduledAction`).

⚠ UNE CARD = UN ÉVÉNEMENT, SA DERNIÈRE EXÉCUTION. Les apps Médias ne portent pas de début/fin
d'exécution : l'intervalle est reconstruit de l'instant `produit`/`echec` (`RunOutcome`) moins la
durée persistée (`ProcessingTimeMixin`). Le Lab, lui, les porte (`started_at`/`completed_at`), et
un import de résultat externe pose `finished_at` : ces champs sont DÉTECTÉS par le journal
(`START_FIELDS`/`END_FIELDS`) et la fin la plus récente gagne. L'historique complet des exécutions
viendra de la ligne d'exécution par process (§10.6 4.1, moteur P3) : seule `_interval()` changera.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone as dt_timezone
from zoneinfo import ZoneInfo

logger = logging.getLogger(__name__)

NATURE_OBSERVED = 'observed'
NATURE_PREDICTED = 'predicted'
NATURE_DECLARED = 'declared'

SCOPE_USER = 'user'
SCOPE_INSTANCE = 'instance'

#: Facette « nature » de la barre de filtrage commune. La maintenance de l'instance a sa propre
#: valeur : c'est une couche, pas une nature de temps (ses occurrences sont `predicted`).
NATURE_LABELS = {NATURE_OBSERVED: 'Réalisé', NATURE_PREDICTED: 'Prévu',
                 NATURE_DECLARED: 'Programmé', 'maintenance': 'Maintenance de WAMA'}

#: Bloc minimal d'un événement ponctuel : un item jamais exécuté (seul son dépôt est daté), ou
#: une exécution dont la durée n'a pas été persistée. Sans lui, l'événement serait invisible
#: dans une grille horaire.
POINT_MINUTES = 15

#: Plafond d'items lus PAR SOURCE et par requête. Une fenêtre d'un mois n'en approche pas
#: (207 items au total pour l'utilisateur le plus fourni, mesuré au journal) ; il protège d'une
#: fenêtre démesurée demandée par l'URL, pas d'un usage normal.
MAX_ITEMS_PER_SOURCE = 1000

#: Couleur neutre de la maintenance de l'instance — la couleur d'IDENTITÉ reste aux apps
#: (`app_registry._assign_derived_colors`), et « identité ≠ état » (CARD_DESIGN §9).
MAINTENANCE_COLOR = '#6c757d'


# ── Maintenance de l'instance : ce que beat lance, et ce que chaque fenêtre RÉSERVE ────────────
#
# ⚠ POURQUOI ICI ET PAS DANS `CELERY_BEAT_SCHEDULE` : beat construit un `ScheduleEntry` par
# `ScheduleEntry(**entry)`, dont la signature est FERMÉE — une clé de plus (`duration`,
# `reserves`) y lève un `TypeError` au démarrage de beat. La déclaration vit donc à côté, indexée
# par le NOM de l'entrée, et `tests_calendar` vérifie que chaque nom désigne une entrée réelle
# (même garde que `Registry.periodic`).
#
# `minutes` = durée DÉCLARÉE, celle d'une étape qui n'a pas encore tourné ; ensuite sa durée APPRISE la
# remplace (`beat_chain.learned_minutes`, 2026-12-28 : moyenne mobile des passages réussis, plus une
# marge). La déclarée reste le PLAFOND au-delà duquel l'étape suivante n'attend plus. `reserves` = ressources que la fenêtre retient : rien ne doit y
# être placé (étape 3), et aucune autre entrée beat ne doit la chevaucher (garde de test).
#
# Décision de Fabien (2026-09-28) : la plage des tests nocturnes est RÉSERVÉE — une tâche qui s'y
# superpose rallonge les tests et fausse leurs durées.
BEAT_WINDOWS = {
    'backup-models-daily': {'label': 'Miroir des modèles vers le NAS', 'minutes': 50},
    'backup-config-daily': {'label': 'Sauvegarde de la configuration', 'minutes': 5},
    'backup-media-daily': {'label': 'Miroir des médias vers le NAS', 'minutes': 60},
    'backup-db-daily': {'label': 'Sauvegarde de la base', 'minutes': 20},
    # Ne dure que si une sauvegarde a échoué : trois relances du miroir des médias (12 min au plus,
    # mesuré du 26 au 28/12) et leurs attentes tiennent dans ce plafond.
    'retry-backups-daily': {'label': 'Relance des sauvegardes incomplètes', 'minutes': 45},
    'purge-expired-media': {'label': 'Purge des médias expirés', 'minutes': 10},
    # Vectorisation du RAG et des souvenirs (2026-10-16). Mesuré : 6 654 fragments de doc en 79 s ;
    # une nuit ordinaire n'en a que les nouveaux.
    'memory-reindex-nightly': {'label': 'Vectorisation du RAG et des souvenirs', 'minutes': 5},
    # Indexation des images de la file par contenu (2026-10-19). Durée DÉCLARÉE : une nuit ordinaire
    # n'a que les images du jour (16 images en 0,86 s mesurées, chargement à froid compris ~10 s).
    'media-index-nightly': {'label': 'Indexation des images de la file', 'minutes': 10},
    # Les tests automatiques (2026-12-15, `WAMA_VERIFICATION §12.6`) : une seule entrée, un BATTEMENT
    # qui démarre la campagne dans la plage de la nuit. `planned` : la fenêtre n'est pas une
    # occurrence de l'entrée, c'est la PLAGE réglée de chaque nuit, après sa maintenance
    # (`nightly_plan.planned_windows`). Elle RÉSERVE la carte : la campagne y charge des modèles, et
    # ses gestes font servir des pages par gunicorn — un traitement programmé fausserait leurs
    # durées. Elle remplace `nightly-consistency`, `nightly-functional-tests` et `nightly-weekly-tests`.
    'nightly-tests': {'label': 'Tests automatiques', 'planned': True, 'reserves': ('gpu', 'cpu')},
}



# L'identité d'une app (libellé, couleur) se lit chez elle : `app_registry.app_identity` — elle
# vivait ici jusqu'au 2026-10-16, née pour ce calendrier et empruntée ensuite par d'autres.


@dataclass
class CalendarEvent:
    """Un événement du calendrier. Volontairement MINCE, comme l'entrée du journal : le détail
    d'un item reste à l'inspecteur et à la card, jamais recopié ici."""

    key: str
    title: str
    start: datetime
    end: datetime
    nature: str
    scope: str
    app: str = ''
    world: str = ''
    status: str = ''
    color: str = ''
    url: str = ''
    item_id: int | None = None
    #: L'aperçu commun de l'élément (`DetailRegistry.preview_url`) : le crochet de l'inspecteur,
    #: qui montre sa card au volet droit comme le journal (2026-10-18). Vide hors du registre.
    preview_url: str = ''
    reserves: tuple = ()
    #: `measured` | `declared` — d'où vient la DURÉE. Une fenêtre déclarée n'est qu'une borne.
    duration_source: str = ''
    extra: dict = field(default_factory=dict)

    def as_fullcalendar(self) -> dict:
        """Forme attendue par FullCalendar (`EventInput`) ; le reste en `extendedProps`."""
        classes = [f'wama-cal-{self.nature}', f'wama-cal-scope-{self.scope}']
        if self.status:
            classes.append(f'wama-cal-status-{self.status.lower()}')
        if self.reserves:
            classes.append('wama-cal-reserved')
        from ..app_registry import app_identity
        return {
            'id': self.key,
            'title': self.title,
            'start': self.start.isoformat(),
            'end': self.end.isoformat(),
            'backgroundColor': self.color,
            'borderColor': self.color,
            'classNames': classes,
            'extendedProps': {
                'nature': self.nature, 'scope': self.scope, 'app': self.app,
                'appLabel': app_identity(self.app)['label'] if self.app else '',
                'world': self.world, 'status': self.status, 'appUrl': self.url,
                'itemId': self.item_id, 'previewUrl': self.preview_url,
                'reserves': list(self.reserves),
                'durationSource': self.duration_source, **self.extra,
            },
        }


# ── Couche OBSERVÉE : les items de l'utilisateur ────────────────────────────────────────────

def _executions(user, start, end) -> dict:
    """Dernière exécution TERMINÉE de chaque item dans la fenêtre : `(app, type, id) → (instant,
    signal)`. Source : `RunOutcome` (`produit` posé par le squelette de tâche, `echec`).

    La fenêtre est élargie d'un jour vers l'arrière : un item terminé juste après `start` a pu
    COMMENCER avant, et doit apparaître en bord de grille.
    """
    from ..models import RunOutcome

    rows = (RunOutcome.objects
            .filter(user=user, signal__in=('produit', 'echec'),
                    occurred_at__gte=start, occurred_at__lt=end + timedelta(days=1))
            .order_by('occurred_at')
            .values_list('app', 'object_type', 'object_id', 'occurred_at', 'signal'))
    latest = {}
    for app, object_type, object_id, occurred_at, signal in rows:
        latest[(app, object_type, object_id)] = (occurred_at, signal)
    return latest


def _running_starts() -> dict:
    """`(app, item_id) → instant de démarrage` des tâches EN COURS, lu au gouverneur.

    Le squelette commun déclare chaque tâche au démarrage (`task_started`, horodatage `ts`) :
    c'est le seul début d'exécution MESURÉ qu'une app Médias possède. Le gouverneur vit dans
    Redis ; injoignable, il rend une table vide et le calendrier retombe sur les dates du modèle.
    """
    try:
        from .resource_governor import running_tasks
        rows = running_tasks()
    except Exception:
        logger.debug('[calendar] gouverneur injoignable', exc_info=True)
        return {}
    starts = {}
    for row in rows:
        try:
            starts[(row['app'], str(row['item']))] = datetime.fromtimestamp(
                float(row['ts']), tz=dt_timezone.utc)
        except (KeyError, TypeError, ValueError):
            continue
    return starts


def _progress_of(app, obj) -> float | None:
    """Progression 0-100 d'un item en cours : le cache du squelette (`<app>_progress_<pk>`),
    sinon le champ `progress` du modèle. None si rien d'exploitable."""
    try:
        from django.core.cache import cache
        value = cache.get(f'{app}_progress_{obj.pk}')
    except Exception:
        value = None
    if value is None:
        value = getattr(obj, 'progress', None)
    try:
        value = float(value)
    except (TypeError, ValueError):
        return None
    return value if 0 < value < 100 else None


def _tracked_row(app, user, obj):
    """La ligne de suivi d'un élément d'une FAMILLE SUIVIE hors des files (`job_families` : un run
    du Studio, 2026-11-06) — son début MESURÉ et son avancement, que ni le gouverneur ni le cache
    du squelette ne portent pour lui. None pour une card d'app, ou si la ligne est illisible."""
    from . import job_families
    tracked = job_families.get(app)
    if tracked is None:
        return None
    try:
        return tracked.read(user, obj.pk)
    except Exception:
        logger.debug('[calendar] ligne de suivi illisible : %s #%s', app, obj.pk, exc_info=True)
        return None


def predicted_end(started_at, progress, now) -> datetime | None:
    """Fin prévue par le DÉBIT OBSERVÉ — la même règle que `wama-eta.js` côté navigateur :
    le temps écoulé pour `progress` % donne le temps qui reste. None sans progression."""
    if progress is None or started_at is None or started_at >= now:
        return None
    elapsed = (now - started_at).total_seconds()
    return now + timedelta(seconds=elapsed * (100.0 - progress) / progress)


def _interval(obj, src, run, running_start, now, queued=None, tracked=None):
    """`(début, fin, nature, source de la durée, exécuté)` de l'événement d'un item.

    Règle : la FIN LA PLUS RÉCENTE gagne — c'est la dernière exécution, qu'elle vienne de
    `RunOutcome` (produit par WAMA) ou d'un champ du modèle (`completed_at`, `finished_at` : Lab,
    import d'un résultat externe). `processing_seconds` ne date que la dernière exécution
    PRODUITE : on ne le soustrait pas d'une fin qui vient d'ailleurs.
    `tracked` : la ligne d'une famille suivie (`_tracked_row`) — le début et l'avancement d'un
    élément EN COURS que le gouverneur et le cache du squelette ne connaissent pas.
    """
    from ..models import JOB_RUNNING, normalize_job_status

    point = timedelta(minutes=POINT_MINUTES)
    status = normalize_job_status(getattr(obj, 'status', '') or getattr(obj, 'state', ''))
    model_start = getattr(obj, src.start_field, None) if src.start_field else None
    model_end = getattr(obj, src.end_field, None) if src.end_field else None

    if status == JOB_RUNNING:
        began = running_start or model_start or (tracked or {}).get('started_at')
        if began is not None:
            progress = _progress_of(src.app, obj)
            if progress is None and tracked and 0 < (tracked.get('progress') or 0) < 100:
                progress = float(tracked['progress'])
            end = predicted_end(began, progress, now)
            return (began, end or max(now, began + point), NATURE_PREDICTED,
                    'measured' if end else 'declared', True)
        if queued is not None:
            # Lancé mais pas encore commencé : il ATTEND dans la file GPU (étape 4) — l'heure
            # vient de la file globale, qui additionne les durées de ce qui le précède.
            return (queued.expected_start, queued.expected_end, NATURE_PREDICTED,
                    queued.duration_source, True)

    run_end = run[0] if run else None
    if run_end is not None and (model_end is None or run_end >= model_end):
        if model_start is not None and model_start <= run_end:
            return model_start, run_end, NATURE_OBSERVED, 'measured', True
        seconds = float(getattr(obj, 'processing_seconds', 0) or 0)
        if seconds > 0:
            return run_end - timedelta(seconds=seconds), run_end, NATURE_OBSERVED, 'measured', True
        return run_end - point, run_end, NATURE_OBSERVED, 'declared', True
    if model_end is not None:
        if model_start is not None and model_start <= model_end:
            return model_start, model_end, NATURE_OBSERVED, 'measured', True
        return model_end - point, model_end, NATURE_OBSERVED, 'declared', True
    # Jamais exécuté (ou exécuté hors fenêtre) : seul le DÉPÔT est daté.
    created = getattr(obj, src.champ_date)
    return created, created + point, NATURE_OBSERVED, 'declared', False


def observed_events(user, start, end, *, now=None, queue=None) -> list[CalendarEvent]:
    """Items de l'utilisateur dont le dépôt, l'exécution ou la fin tombe dans `[start, end)`, plus
    ceux EN COURS (leur fin est une prévision : nature `predicted`).

    Les sources sont CELLES DU JOURNAL (`journal.sources()`) : une app qui entre au journal entre
    au calendrier, sans une ligne de plus — et un monde inscrit par `enregistrer_source()` aussi
    (Lab, Studio : 2026-09-28).
    """
    if not getattr(user, 'is_authenticated', False):
        return []

    from django.db.models import Q
    from django.utils import timezone

    from ..models import JOB_RUNNING, normalize_job_status
    from ..app_registry import app_identity
    from ..utils.detail_registry import DetailRegistry
    from .global_queue import start_unknown
    from .journal import app_queue_url, sources

    now = now or timezone.now()
    executions = _executions(user, start, end)
    running = _running_starts()
    waiting = {(e.app, str(e.item_id)): e for e in (queue or [])
               if e.state == 'queued' and e.item_id is not None}
    events = []
    for src in sources():
        model_name = src.model.__name__
        executed_ids = [oid for (app, otype, oid) in executions
                        if app == src.app and otype == model_name]
        wanted = (Q(**{f'{src.champ_date}__gte': start, f'{src.champ_date}__lt': end})
                  | Q(pk__in=executed_ids))
        for name in (src.start_field, src.end_field):
            if name:
                wanted |= Q(**{f'{name}__gte': start, f'{name}__lt': end})
        if _has_field(src.model, 'status'):
            wanted |= Q(status__in=_running_values(src.model))
        qs = (src.model.objects
              .filter(**{src.champ_user: user})
              .filter(wanted)
              .order_by(f'-{src.champ_date}')[:MAX_ITEMS_PER_SOURCE])
        color = app_identity(src.app)['color']
        url = app_queue_url(src.app)
        for obj in qs:
            status = normalize_job_status(getattr(obj, 'status', '') or getattr(obj, 'state', ''))
            run = executions.get((src.app, model_name, obj.pk))
            in_queue = waiting.get((src.app, str(obj.pk)))
            tracked = _tracked_row(src.app, user, obj) if status == JOB_RUNNING else None
            began, ended, nature, duration_source, executed = _interval(
                obj, src, run, running.get((src.app, str(obj.pk))), now, queued=in_queue,
                tracked=tracked)
            if ended <= start or began >= end:
                continue                     # un item EN COURS lancé hors fenêtre, par exemple
            extra = {'executed': executed, 'running': status == JOB_RUNNING}
            if in_queue is not None:
                extra['queuePosition'] = in_queue.position
                # Derrière une tâche qui a DÉPASSÉ sa durée typique, cette heure glisse avec elle : le
                # calendrier le dit, et l'outil de l'assistant ne l'annonce pas (`get_my_calendar`,
                # second relecteur neuf du 2026-12-24 : l'heure retirée de `get_item_detail` restait ici).
                if start_unknown(in_queue, queue):
                    extra['startUnknown'] = True
            events.append(CalendarEvent(
                key=f'{src.app}:{model_name}:{obj.pk}', title=str(obj),
                start=began, end=ended, nature=nature, scope=SCOPE_USER,
                app=src.app, world=src.monde, status=status, color=color, url=url,
                item_id=obj.pk, preview_url=DetailRegistry.preview_url(src.app, obj.pk),
                duration_source=duration_source, extra=extra,
            ))
    return events


def _has_field(model, name) -> bool:
    return any(getattr(f, 'name', None) == name for f in model._meta.get_fields())


def _running_values(model) -> list:
    """Les graphies EN BASE qui veulent dire « en cours » pour ce modèle : `RUNNING` pour les
    files, `running`/`processing`… pour le Lab (alias lus à la lecture, la base ne bouge pas)."""
    from ..models import JOB_RUNNING, normalize_job_status

    field_obj = model._meta.get_field('status')
    values = [value for value, _ in (field_obj.choices or [])]
    matching = [v for v in values if normalize_job_status(v) == JOB_RUNNING]
    return matching or [JOB_RUNNING]


# ── Les LOTS : un regroupement est une activité datée ────────────────────────────────────────

def _batch_models(apps_wanted) -> list:
    """Modèles de lot (`BatchMixin`) des apps sources, DÉRIVÉS des modèles installés."""
    from django.apps import apps as django_apps

    from ..models import BatchMixin

    found = []
    for model in django_apps.get_models():
        if not issubclass(model, BatchMixin) or model._meta.app_label not in apps_wanted:
            continue
        if _has_field(model, 'user') and _has_field(model, 'created_at'):
            found.append(model)
    return found


def batch_events(user, start, end) -> list[CalendarEvent]:
    """La création des LOTS de l'utilisateur dans `[start, end)`.

    POURQUOI (mesuré le 2026-09-28) : trois lots du transcriber créés les 24 et 25/09
    rassemblaient des transcriptions de mars à juillet. La file les montre à leur date de lot, le
    calendrier n'en disait rien — leurs éléments n'ont pas été exécutés ces jours-là. Un lot d'UN
    élément s'affiche en card unique : l'événement de l'élément suffit, il n'est pas répété.
    """
    if not getattr(user, 'is_authenticated', False):
        return []
    from ..app_registry import app_identity
    from ..utils.batch_common import batch_elements, surface_for_batch_model
    from ..utils.preview_registry import PreviewRegistry
    from .batch_identity import display_title, identify
    from .journal import app_queue_url, sources

    worlds = {src.app: src.monde for src in sources()}
    shown = []
    for model in _batch_models(set(worlds)):
        surface = surface_for_batch_model(model)
        element_model = PreviewRegistry.get_model(surface) if surface else None
        qs = (model.objects.filter(user=user, created_at__gte=start, created_at__lt=end)
              .order_by('-created_at')[:MAX_ITEMS_PER_SOURCE])
        for batch in qs:
            total = getattr(batch, 'total', None)
            if total is not None and total <= 1:
                continue
            shown.append((batch, batch_elements(batch, element_model)))
    # Le TITRE du lot (2026-10-19) : celui de sa card mère — nom donné, entrée commune, origine
    # (`batch_identity`), lu en deux requêtes pour toute la plage.
    events = []
    for (batch, _), identity in zip(shown, identify(shown)):
        model = type(batch)
        app = model._meta.app_label
        color = app_identity(app)['color']
        total = getattr(batch, 'total', None)
        count = f'{total} éléments' if total is not None else 'lot'
        events.append(CalendarEvent(
            key=f'{app}:{model.__name__}:{batch.pk}',
            title=f'{display_title(identity)} · {count}',
            start=batch.created_at, end=batch.created_at + timedelta(minutes=POINT_MINUTES),
            nature=NATURE_OBSERVED, scope=SCOPE_USER, app=app, world=worlds[app],
            color=color, url=app_queue_url(app), duration_source='declared',
            extra={'batchId': batch.pk, 'kind': 'batch'},
        ))
    return events


# ── Couche PRÉVUE de l'utilisateur : les expirations de rétention ────────────────────────────

#: Jusqu'où remonte une purge reportée : plus de deux semaines de sauvegardes manquées se dit ailleurs.
LATE_PURGE_DAYS = 15


def expiry_events(user, start, end) -> list[CalendarEvent]:
    """Les purges de rétention qui toucheront l'utilisateur dans `[start, end)`.

    Un média expire à `date + rétention`, mais il n'est EFFACÉ qu'au passage suivant de la purge
    planifiée (`purge-expired-media`) : l'événement est posé à ce passage, un par app — c'est ce
    jour-là que l'utilisateur perd quelque chose, pas l'instant théorique de l'expiration. Un élément
    encore là après ce passage n'a pas été effacé (purge reportée faute de sauvegarde, 2026-12-28) :
    il est posé au prochain, `LATE_PURGE_DAYS` jours après son expiration au plus.
    """
    if not getattr(user, 'is_authenticated', False):
        return []
    from django.conf import settings
    from django.utils import timezone

    from ..app_registry import app_identity
    from .journal import app_queue_url
    from .retention import expirations_for

    beat, tz = getattr(settings, 'CELERY_BEAT_SCHEDULE', {}) or {}, _beat_timezone()
    minutes = step_minutes(beat)

    def purge_after(moment):
        return next(step_occurrences('purge-expired-media', moment, moment + timedelta(days=32), tz, minutes),
                    moment)
    groups, since, now, coming = {}, start - timedelta(days=2), timezone.now(), None
    if 'purge-expired-media' in beat:
        # Un passage commencé peut encore effacer : il n'est manqué qu'une fois sa durée écoulée.
        coming = purge_after(now - timedelta(minutes=minutes['purge-expired-media'][0]))
        if start <= coming < end:
            since = min(since, now - timedelta(days=LATE_PURGE_DAYS))
    for item in expirations_for(user, since, end):
        at = item['expires_at']
        if coming is not None:
            at = max(purge_after(at), coming)
        if start <= at < end:
            groups.setdefault((item['app'], at), []).append(item['id'])
    events = []
    for (app, at), ids in sorted(groups.items(), key=lambda kv: kv[0][1]):
        identity = app_identity(app)
        label, color = identity['label'], identity['color']
        events.append(CalendarEvent(
            key=f'expiry:{app}:{at.isoformat()}',
            title=f'Purge : {len(ids)} élément{"s" if len(ids) > 1 else ""} {label}',
            start=at, end=at + timedelta(minutes=POINT_MINUTES), nature=NATURE_PREDICTED,
            scope=SCOPE_USER, app=app, color=color, url=app_queue_url(app),
            duration_source='declared', extra={'kind': 'expiry', 'itemIds': ids[:50]},
        ))
    return events


# ── Couche PRÉVUE de l'instance : la maintenance planifiée par beat ─────────────────────────

def _beat_timezone():
    from django.conf import settings
    return ZoneInfo(getattr(settings, 'CELERY_TIMEZONE', None) or settings.TIME_ZONE)


def _crontab_occurrences(schedule, start, end, tz):
    """Instants de déclenchement d'un `crontab` celery dans `[start, end)`.

    Lit les ENSEMBLES déjà développés par celery (`minute`, `hour`, `day_of_week`…) plutôt que
    de réinterpréter la chaîne cron : la sémantique reste celle de beat. ⚠ celery numérote les
    jours à partir du DIMANCHE (0), Python à partir du lundi.
    """
    day = start.astimezone(tz).date() - timedelta(days=1)
    last = end.astimezone(tz).date()
    while day <= last:
        celery_dow = (day.weekday() + 1) % 7
        if (celery_dow in schedule.day_of_week and day.day in schedule.day_of_month
                and day.month in schedule.month_of_year):
            for hour in sorted(schedule.hour):
                for minute in sorted(schedule.minute):
                    at = datetime(day.year, day.month, day.day, hour, minute, tzinfo=tz)
                    if start <= at < end:
                        yield at
        day += timedelta(days=1)


def step_minutes(names) -> dict:
    """`{entrée: (minutes, 'measured' | 'declared')}` — les durées apprises lues en UNE requête."""
    from .beat_chain import learned_minutes
    names = list(names)
    learned = learned_minutes([n for n in names if not (BEAT_WINDOWS.get(n) or {}).get('planned')])
    return {n: window_minutes(n, learned) for n in names}


def step_occurrences(name, start, end, tz, minutes):
    """Les passages d'une étape dans `[start, end)` : ceux de son `crontab`, ou, pour une étape
    enchaînée, ceux de la première étape décalés des durées de celles qui la précèdent."""
    from celery.schedules import crontab
    from django.conf import settings

    from .beat_chain import chain_of
    path = chain_of(name)
    root = settings.CELERY_BEAT_SCHEDULE[path[0]]['schedule'] if path else None
    if not isinstance(root, crontab):
        return
    shift = timedelta(minutes=sum(minutes[before][0] for before in path[:-1]))
    for at in _crontab_occurrences(root, start - shift, end - shift, tz):
        yield at + shift


def window_minutes(entry_name, learned=None) -> tuple[int, str]:
    """Durée réservée pour une entrée beat : `(minutes, 'measured' | 'declared')` — apprise de ses
    passages, sinon déclarée (`learned` : la lecture de `step_minutes`). Celle de la
    campagne planifiée est sa durée MAXIMALE (`nightly_plan.campaign_cap`) : aucune plage ne la
    rallonge au-delà du délai de redélivrance."""
    spec = BEAT_WINDOWS.get(entry_name) or {}
    if spec.get('planned'):
        from .nightly_plan import campaign_cap
        return int(campaign_cap().total_seconds() // 60), 'declared'
    if learned is None:
        from .beat_chain import learned_minutes
        learned = learned_minutes([entry_name])
    if entry_name in learned:
        return learned[entry_name], 'measured'
    return int(spec.get('minutes') or POINT_MINUTES), 'declared'


def maintenance_windows(start, end, entry_name=None, *, planned=True) -> list[CalendarEvent]:
    """Occurrences des entrées beat À RENDEZ-VOUS dans `[start, end)` — une heure (`crontab`), ou la
    fin d'une autre étape (`beat_chain.after`) — de la seule `entry_name` quand elle est donnée.

    Les entrées à INTERVALLE (toutes les 10 min, toutes les heures) sont écartées : ce sont des
    battements de fond, pas des rendez-vous — les dessiner noierait la grille sans rien dire. Un
    `crontab` qui passe à CHAQUE heure en est un aussi (2026-12-26 : le résumé des notifications,
    compté pour de la maintenance, repoussait les tests de la nuit de 04:10 à 07:20).
    Sauf une entrée `planned` (la campagne de tests, 2026-12-15) : elle se dessine par sa PLAGE de
    chaque nuit (`nightly_plan.planned_windows`). `planned=False` les laisse de côté : c'est ce que lit
    la plage elle-même pour se placer après la maintenance.
    """
    from celery.schedules import crontab
    from django.conf import settings

    from .beat_chain import chain_of, in_chain, is_step

    tz = _beat_timezone()
    beat = getattr(settings, 'CELERY_BEAT_SCHEDULE', {}) or {}
    steps = [name for name, entry in beat.items() if is_step(entry)
             and not (isinstance(entry['schedule'], crontab) and len(entry['schedule'].hour) == 24
                      and entry_name is None)]
    if entry_name is not None:
        steps = [name for name in chain_of(entry_name) if name in steps]
    durations = step_minutes(steps)
    events = []
    for name in steps:
        if entry_name not in (None, name):
            continue
        entry, spec = beat[name], BEAT_WINDOWS.get(name) or {}
        minutes, duration_source = durations[name]
        for at in step_occurrences(name, start, end, tz, durations):
            events.append(CalendarEvent(
                key=f'beat:{name}:{at.isoformat()}', title=spec.get('label') or name,
                start=at, end=at + timedelta(minutes=minutes), nature=NATURE_PREDICTED,
                scope=SCOPE_INSTANCE, color=MAINTENANCE_COLOR,
                reserves=tuple(spec.get('reserves') or ()), duration_source=duration_source,
                extra={'beatEntry': name, 'task': entry.get('task', ''), 'chained': in_chain(name)},
            ))
    if planned:
        for name, spec in BEAT_WINDOWS.items():
            if not spec.get('planned') or name not in beat or entry_name not in (None, name):
                continue
            from .nightly_plan import planned_windows
            for window in planned_windows(start, end):
                events.append(CalendarEvent(
                    key=f'beat:{name}:{window.begins.isoformat()}', title=spec.get('label') or name,
                    start=window.begins, end=window.ends, nature=NATURE_PREDICTED,
                    scope=SCOPE_INSTANCE, color=MAINTENANCE_COLOR,
                    reserves=tuple(spec.get('reserves') or ()), duration_source='declared',
                    extra={'beatEntry': name, 'task': 'common.run_nightly_tests',
                           'weekend': window.weekend},
                ))
    return events


def next_occurrence(entry_name, now=None):
    """Le prochain passage de l'entrée beat `entry_name` (à horaire), ou None si elle n'est pas
    planifiée — ce qu'une page DIT de l'heure d'un lot sans la recopier (« Mon RAG », 2026-10-16).
    Même lecture que la couche de maintenance du calendrier, bornée à cette entrée : lire toutes
    les entrées coûtait 1,1 s à « Mon RAG » (mesuré le 2026-12-12 ; les durées venaient alors des
    rapports nocturnes relus sur disque), et la plage des tests se calcule nuit par nuit."""
    from django.utils import timezone

    now = now or timezone.now()
    starts = [e.start for e in maintenance_windows(now, now + timedelta(days=8), entry_name)]
    return min(starts) if starts else None


def reserved_windows(start, end, resource=None) -> list[CalendarEvent]:
    """Fenêtres qui RÉSERVENT une ressource (`gpu`, `cpu`), ou toutes si `resource` est `None`.
    C'est ce que le placement des actions programmées (étape 3) devra consulter."""
    return [e for e in maintenance_windows(start, end)
            if e.reserves and (resource is None or resource in e.reserves)]


def reserved_window_conflicts(start, end) -> list[tuple[CalendarEvent, CalendarEvent]]:
    """Paires `(fenêtre réservée, autre entrée planifiée qui la chevauche)` dans `[start, end)`.

    Vide = la plage des tests nocturnes est libre. Tenu par `tests_calendar` : déplacer une
    sauvegarde dans la plage, ou une campagne qui s'allonge jusqu'à l'entrée suivante, rougit
    la suite au lieu de ralentir les tests en silence.
    """
    windows = maintenance_windows(start, end)
    conflicts = []
    for reserved in (w for w in windows if w.reserves):
        for other in windows:
            if other is reserved:
                continue
            if other.start < reserved.end and other.end > reserved.start:
                conflicts.append((reserved, other))
    return conflicts


def declared_events(user, start, end) -> list[CalendarEvent]:
    """Les programmations ACTIVES que l'utilisateur voit (`ScheduledAction`, étape 3) — nature
    `voulu` : les siennes, et celles d'autrui sur une card qu'on lui partage (les droits de SA card,
    `global_queue.visible_items` — « calendrier aligné sur les droits », `WAMA_COLLABORATION §4.8`,
    2026-12-08). Une action sans card reste à son auteur. `own` dit laquelle il peut annuler."""
    if not getattr(user, 'is_authenticated', False):
        return []
    from ..models import ScheduledAction
    from ..app_registry import app_identity
    from .global_queue import visible_items
    from .journal import app_queue_url, sources

    worlds = {src.app: src.monde for src in sources()}
    labels = {src.app: src.model._meta.label_lower for src in sources()}
    window = ScheduledAction.objects.filter(state=ScheduledAction.STATE_SCHEDULED,
                                            run_at__gte=start, run_at__lt=end)
    # Les droits se lisent AVANT la borne : couper d'abord ferait manquer, en silence, une
    # programmation partagée au-delà des premières lues (relecture du 2026-12-09).
    others = list(window.exclude(user=user).exclude(object_id='')
                  .filter(app__in=list(labels)).order_by('run_at'))
    seen = visible_items(user, [(labels[a.app], a.object_id) for a in others])
    shared = [a for a in others if (labels[a.app], a.object_id) in seen][:MAX_ITEMS_PER_SOURCE]
    events = []
    for action in list(window.filter(user=user).order_by('run_at')[:MAX_ITEMS_PER_SOURCE]) + shared:
        color = app_identity(action.app)['color'] if action.app else MAINTENANCE_COLOR
        item_id = int(action.object_id) if action.object_id.isdigit() else None
        events.append(CalendarEvent(
            key=f'schedule:{action.pk}', title=f'Programmé : {action.title or action.tool}',
            start=action.run_at, end=action.run_at + timedelta(minutes=POINT_MINUTES),
            nature=NATURE_DECLARED, scope=SCOPE_USER, app=action.app,
            world=worlds.get(action.app, ''), status='PENDING', color=color,
            url=app_queue_url(action.app) if action.app else '', item_id=item_id,
            duration_source='declared',
            extra={'kind': 'schedule', 'scheduleId': action.pk, 'placement': action.placement,
                   'own': action.user_id == user.pk},
        ))
    return events


def queue_events(user, start, end, entries) -> list[CalendarEvent]:
    """Les traitements des AUTRES dans la file GPU — couche de l'instance, ANONYME (étape 4).

    Sans eux, un utilisateur verrait sa tâche partir à 14:20 sans comprendre pourquoi pas
    maintenant. On montre la PLACE et la DURÉE qu'ils occupent ; leur titre seulement quand
    l'élément lui est partagé (`global_queue.visible_items`, les droits communs — « calendrier aligné
    sur les droits », 2026-12-08). Ses propres éléments, eux, sont déjà dans la couche observée.
    """
    from .global_queue import start_unknown, visible_items
    seen = visible_items(user, [(e.model_label, e.item_id) for e in entries
                                if e.user_id not in (None, getattr(user, 'pk', None))])
    events = []
    for entry in entries:
        if entry.user_id == getattr(user, 'pk', None) and entry.item_id is not None:
            continue
        if entry.expected_end <= start or entry.expected_start >= end:
            continue
        shared = (entry.model_label, str(entry.item_id)) in seen
        title = (entry.title if entry.user_id is None or shared
                 else 'GPU occupé — traitement d’un autre utilisateur')
        extra = {'kind': 'queue', 'queuePosition': entry.position, 'queueState': entry.state}
        # La marque de la file (`global_queue`) : une tâche qui a dépassé sa durée typique n'a pas de fin
        # prévisible, ni ce qui attend derrière elle de début.
        if entry.extra.get('overrun'):
            extra['overrun'] = True
        elif start_unknown(entry, entries):
            extra['startUnknown'] = True
        events.append(CalendarEvent(
            key=f'queue:{entry.task_id or entry.position}', title=title,
            start=entry.expected_start, end=entry.expected_end,
            nature=NATURE_PREDICTED if entry.state == 'queued' else NATURE_OBSERVED,
            scope=SCOPE_INSTANCE, color=MAINTENANCE_COLOR, duration_source=entry.duration_source,
            extra=extra,
        ))
    return events


# ── Couches de l'INSTANCE apportées par les apps ─────────────────────────────────────────────
#
# Le calendrier ne connaît pas ses producteurs (même règle que le registre des fonctions) : une
# app qui DATE des événements de l'instance les inscrit dans son `ready()`. Premier inscrit : le
# journal des installations du model_manager (2026-09-30). Chaque couche nomme l'app dont elle
# relève — un utilisateur qui n'y a pas accès ne la voit pas —, et sa valeur de FACETTE : la
# barre de filtrage la range sous son propre nom au lieu de « Maintenance de WAMA ».

_INSTANCE_LAYERS = {}


def register_instance_layer(key, *, label, app, events):
    """Inscrit `events(start, end) -> list[CalendarEvent]` comme couche de l'instance.
    Idempotent : `ready()` peut être rejoué (même précaution qu'`enregistrer_source`)."""
    _INSTANCE_LAYERS[key] = {'label': label, 'app': app, 'events': events}


def nature_labels() -> dict:
    """Valeurs de la facette « Nature » : les natures de temps, la maintenance, puis les couches."""
    return {**NATURE_LABELS, **{k: layer['label'] for k, layer in _INSTANCE_LAYERS.items()}}


def instance_layer_events(user, start, end) -> list[CalendarEvent]:
    from wama.accounts.permissions import accessible

    events = []
    for key, layer in _INSTANCE_LAYERS.items():
        try:
            if not accessible(user, 'app', layer['app']):
                continue
            events += layer['events'](start, end)
        except Exception:
            logger.warning('[calendar] couche %s illisible', key, exc_info=True)
    return events


def calendar_window(start=None, end=None, *, days_back=31, days_ahead=31, max_days=400):
    """Fenêtre `[start, end)` d'une lecture du calendrier, depuis deux bornes ISO 8601 (date ou
    date-heure ; absentes : `days_back` jours avant et `days_ahead` jours après maintenant).

    Bornée à `max_days` : la fenêtre vient de l'appelant (une URL, un argument d'outil), et une
    fenêtre de dix ans lirait tout l'historique de chaque source pour rien. Une lecture pour la
    page (`views._calendar_range`) et pour l'assistant (`tool_api.get_my_calendar`)."""
    from datetime import timedelta

    from django.utils import timezone
    from django.utils.dateparse import parse_date, parse_datetime

    def _parse(value):
        if not value:
            return None
        moment = parse_datetime(value)
        if moment is None:
            day = parse_date(value[:10])
            moment = timezone.datetime(day.year, day.month, day.day) if day else None
        if moment is not None and timezone.is_naive(moment):
            moment = timezone.make_aware(moment)
        return moment

    now = timezone.now()
    start = _parse(start) or now - timedelta(days=days_back)
    end = _parse(end) or now + timedelta(days=days_ahead)
    if end <= start:
        end = start + timedelta(days=1)
    if end - start > timedelta(days=max_days):
        end = start + timedelta(days=max_days)
    return start, end


def events_for(user, start, end, *, with_maintenance=True) -> list[CalendarEvent]:
    from .global_queue import snapshot

    queue = snapshot()
    events = (observed_events(user, start, end, queue=queue) + batch_events(user, start, end)
              + expiry_events(user, start, end) + declared_events(user, start, end))
    if with_maintenance:
        events += queue_events(user, start, end, queue)
        events += maintenance_windows(start, end)
        events += instance_layer_events(user, start, end)
    return events


# ── Export iCalendar (RFC 5545) ─────────────────────────────────────────────────────────────

def _ics_text(value) -> str:
    return (str(value).replace('\\', '\\\\').replace(';', '\\;')
            .replace(',', '\\,').replace('\r\n', '\\n').replace('\n', '\\n'))


def _ics_time(value) -> str:
    return value.astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')


def _ics_fold(line) -> str:
    """Repli des lignes à 75 octets (RFC 5545 §3.1) — sans lui, certains clients tronquent."""
    raw = line.encode('utf-8')
    if len(raw) <= 75:
        return line
    parts, current = [], b''
    for char in line:
        encoded = char.encode('utf-8')
        if len(current) + len(encoded) > (75 if not parts else 74):
            parts.append(current.decode('utf-8'))
            current = b''
        current += encoded
    parts.append(current.decode('utf-8'))
    return '\r\n '.join(parts)


def to_ics(events, *, host='wama', now=None) -> str:
    """Les événements au format iCalendar. `host` qualifie les UID (uniques et STABLES : un
    client qui réimporte met à jour au lieu de dupliquer)."""
    stamp = _ics_time(now or datetime.now(dt_timezone.utc))
    lines = ['BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//WAMA//Calendrier//FR',
             'CALSCALE:GREGORIAN', 'X-WR-CALNAME:WAMA']
    for e in events:
        lines += [
            'BEGIN:VEVENT',
            f'UID:{_ics_text(e.key)}@{host}',
            f'DTSTAMP:{stamp}',
            f'DTSTART:{_ics_time(e.start)}',
            f'DTEND:{_ics_time(e.end)}',
            f'SUMMARY:{_ics_text(e.title)}',
        ]
        if e.app:
            lines.append(f'CATEGORIES:{_ics_text(e.app)}')
        if e.status:
            lines.append(f'DESCRIPTION:{_ics_text("État : " + e.status)}')
        lines.append('END:VEVENT')
    lines.append('END:VCALENDAR')
    return '\r\n'.join(_ics_fold(line) for line in lines) + '\r\n'
