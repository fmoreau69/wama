"""
La FILE GLOBALE de WAMA — où en est chaque traitement GPU, pour tous (calendrier, étape 4).
Doc : `WAMA_APP_GENERATION_ROUTE.md §10.6` point 13.8 ; la vue : `WAMA_MEMORY.md §9bis.1`.

Demande de Fabien (2026-09-28) : programmer AUTOMATIQUEMENT une tâche en fonction de la file
globale, et que l'utilisateur sache OÙ EN EST la sienne.

⚠ RIEN N'EST DEVINÉ — la file se LIT à ses trois endroits réels :
- ce qui TOURNE : le gouverneur (`resource_governor.running_tasks`), où le squelette de tâche
  déclare chaque traitement GPU à son démarrage, horodaté ;
- ce que le worker TIENT : la table `unacked` du broker (`held_messages`). Ajouté le 2026-10-13 :
  la file ne voyait que ce qui était DÉCLARÉ au gouverneur, et une campagne de tests nocturnes
  RE-LIVRÉE (aucune déclaration) a occupé le worker GPU tout un après-midi pendant que la pastille
  annonçait « 3 tâches avant » et une heure de début fausse. MESURÉ sur un worker jetable de mêmes
  versions (celery 5.5.3, kombu 5.5.4) : en pool `solo`, une tâche EN COURS reste dans `unacked`
  jusqu'à sa fin — l'accusé de réception part par la boucle d'événements, que la tâche bloque —, et
  un message à échéance (`countdown`, le report « faute de VRAM » du squelette) y est TENU, hors des
  listes, tant que le worker est au repos. Ce que la table tient, et qui n'est pas déclaré :
    · le message EN COURS d'une tâche hors squelette (évaluation de modèles…) ;
    · un message ORPHELIN : délivré à un worker mort, il attend l'échéance de visibilité (6 h) pour
      revenir en file. Il n'occupe RIEN — preuve positive : il a été délivré AVANT le démarrage du
      worker qui consomme la file (`consumer_ready_at`, noté au `worker_ready`) ;
    · un message DIFFÉRÉ (échéance future) : il attend, à son heure ;
- ce qui ATTEND : les listes du broker Celery, dans l'ORDRE où le worker les consommera — une liste
  par palier de priorité (`gpu`, `gpu:3`, … — `priority_steps`/`sep` de `settings`), le palier 0
  d'abord ; dans une liste le message le plus ANCIEN part le premier (poussé à gauche, consommé à
  droite). Chaque message porte l'identifiant de sa tâche ; les items le gardent (`task_id`), d'où
  l'élément, son app et son propriétaire. Un message de liste à échéance future (envoyé pendant
  que le worker travaillait : occupé, il ne va rien chercher — mesuré) attend son heure, lui aussi.

LA FILE GPU EST SÉRIELLE : son worker tourne en `--pool=solo` (`scripts/wama_services.sh:87`). Une
heure de début s'obtient donc en ADDITIONNANT les durées de ce qui précède — une durée MESURÉE :
la médiane des `processing_seconds` récents du même modèle (`ProcessingTimeMixin`), et pour ce qui
tourne, le débit observé (même règle que `wama-eta.js`).

⚠ CONFIDENTIALITÉ : la file est commune, ses éléments ne le sont pas. Un utilisateur voit la PLACE
et la DURÉE des tâches des autres (sans quoi il ne comprendrait pas son attente), jamais leur titre.
Une tâche SYSTÈME (sans élément : évaluation de modèles) se nomme — même règle que
le calendrier (`calendar.queue_events`) : c'est ce qui permet de répondre « derrière quoi ».

LECTEURS : la pastille « En file » (`views.schedule_active`), le calendrier, le placement `auto`, et
depuis le 2026-10-13 l'API de l'assistant (`place_of`, appelée par `get_<app>_status` et
`get_item_detail`) — l'assistant voit la place que la card montre, pas un statut RUNNING à 0 %.
"""
from __future__ import annotations

import base64
import json
import logging
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone as dt_timezone

logger = logging.getLogger(__name__)

GPU_QUEUE = 'gpu'

#: Durée DÉCLARÉE d'une tâche dont rien n'est mesuré (aucun élément réussi du même modèle).
DEFAULT_TASK_SECONDS = 300

#: Nombre d'exécutions réussies récentes dont la médiane fait la durée typique d'un modèle.
DURATION_SAMPLE = 30

#: Tâches qui précèdent un élément, rendues avec sa place (`place_of`) : de quoi dire « derrière
#: quoi » sans recopier une file entière dans une réponse d'outil.
BEFORE_SHOWN = 5


@dataclass
class QueueEntry:
    position: int                     # 0 = en cours, 1 = la prochaine, …
    state: str                        # 'running' | 'queued'
    task_id: str
    task_name: str
    expected_start: datetime
    expected_end: datetime
    duration_source: str             # 'measured' | 'declared'
    app: str = ''
    item_id: object = None
    user_id: int | None = None
    title: str = ''
    started_at: datetime | None = None
    extra: dict = field(default_factory=dict)
    #: `app_label.model` de l'élément — la clé qui le retrouve sans dépendre du nom d'app
    #: (journal, triade et détail ne nomment pas toutes les apps pareil).
    model_label: str = ''

    def as_dict(self, viewer=None, shared=False) -> dict:
        """`shared` : l'élément d'un autre que `viewer` peut voir (`visible_items`, les droits
        communs) — son titre se dit, comme celui d'un élément à lui ; sinon il reste anonyme."""
        own = viewer is not None and self.user_id == getattr(viewer, 'pk', None)
        system = self.item_id is None
        row = {
            'position': self.position, 'state': self.state, 'app': self.app,
            'itemId': self.item_id if own else None, 'own': own, 'system': system,
            'shared': bool(shared and not own and not system),
            'title': self.title if (own or system or shared) else 'Traitement d’un autre utilisateur',
            'expectedStart': self.expected_start.isoformat(),
            'expectedEnd': self.expected_end.isoformat(),
            'durationSource': self.duration_source,
            'startedAt': self.started_at.isoformat() if self.started_at else None,
        }
        if self.extra.get('deferred_until'):
            row['deferredUntil'] = self.extra['deferred_until'].isoformat()
        if self.extra.get('overrun'):
            row['overrun'] = True
        return row


# ── Lecture du broker ────────────────────────────────────────────────────────────────────────

def _priority_steps() -> list:
    from django.conf import settings
    options = getattr(settings, 'CELERY_BROKER_TRANSPORT_OPTIONS', {}) or {}
    return sorted(options.get('priority_steps') or [0])


def _queue_keys(queue):
    from django.conf import settings
    options = getattr(settings, 'CELERY_BROKER_TRANSPORT_OPTIONS', {}) or {}
    steps = _priority_steps()
    sep = options.get('sep', '\x06\x16')
    return [queue if not step else f'{queue}{sep}{step}' for step in steps]


@contextmanager
def _broker():
    """`(client, canal)` du broker, connexion RENDUE à la sortie ; `(None, None)` s'il est
    injoignable. Les noms des clés `unacked` se lisent sur le canal (kombu), jamais en dur."""
    try:
        from celery import current_app
        conn = current_app.connection_for_read()
    except Exception:
        logger.debug('[global_queue] broker injoignable', exc_info=True)
        yield None, None
        return
    try:
        try:
            channel = conn.default_channel
            client = channel.client             # absent du transport `memory://` (tests, Windows)
        except Exception:
            logger.debug('[global_queue] broker injoignable', exc_info=True)
            channel = client = None
        yield client, channel
    finally:
        try:
            conn.release()
        except Exception:
            pass


def _eta(headers):
    """L'échéance d'un message (`countdown`/`eta` à l'envoi), en datetime conscient, ou None."""
    value = headers.get('eta')
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=dt_timezone.utc)


def _call(message) -> dict:
    """`{'args', 'kwargs'}` d'un message Celery (corps JSON, en base64) ; vides s'il ne se lit pas."""
    try:
        args, kwargs, _embed = json.loads(base64.b64decode(message['body']))
        return {'args': list(args), 'kwargs': dict(kwargs)}
    except (KeyError, TypeError, ValueError):
        return {'args': [], 'kwargs': {}}


def broker_messages(queue=GPU_QUEUE, client=None) -> list[dict]:
    """Messages en ATTENTE sur `queue`, dans l'ordre où le worker les prendra.

    `[{task_id, task_name, eta, priority, args, kwargs}]` (`priority` : son palier) ; vide si le broker est injoignable (le calendrier retombe alors
    sur ce que disent les items eux-mêmes — une file qu'on ne peut pas lire n'est pas une file vide,
    mais on ne l'invente pas).
    """
    if client is None:
        with _broker() as (client, _channel):
            return broker_messages(queue, client=client) if client is not None else []
    out = []
    for step, key in zip(_priority_steps(), _queue_keys(queue)):
        try:
            raw = client.lrange(key, 0, -1) or []
        except Exception:
            logger.debug('[global_queue] lecture de %s impossible', key, exc_info=True)
            return []
        for message in reversed(raw):              # la tête de consommation est à DROITE
            try:
                message = json.loads(message)
                headers = message.get('headers') or {}
            except (TypeError, ValueError):
                continue
            if headers.get('id'):
                out.append({'task_id': headers['id'], 'task_name': headers.get('task', ''),
                            'eta': _eta(headers), 'priority': step, **_call(message)})
    return out


def someone_waits(queue=GPU_QUEUE, messages=None, held=None) -> str:
    """Le traitement d'une PERSONNE attend-il sur `queue` ? 'queue' : dans la file ; 'card' : déjà pris par le
    worker, il attend la place de son modèle ; '' : personne. Une mesure le demande avant de prendre la carte
    (2026-12-28) : la file seule ne suffit pas — au palier le plus bas, des apps de personnes passent à l'ancienneté,
    et un message différé s'exécute à son échéance sans relire les paliers.
    Au-dessus du palier le plus bas, tout est à quelqu'un ; au plus bas, la card d'un compte ordinaire
    (`requester_tier`). File ou base illisible : '' — la mesure se joue, comme avant."""
    from django.utils import timezone

    from wama.common.models import JOB_AWAITING_RESOURCES

    from .resource_governor import TIER_VALUES, requester_tier

    def people(rows) -> list:
        found = _items_by_task([m['task_id'] for m in rows]) if rows else {}
        return [obj for _source, obj in found.values() if not requester_tier(getattr(obj, 'user', None))]
    try:
        now = timezone.now()
        ready = [m for m in (broker_messages(queue) if messages is None else messages)
                 if not (m.get('eta') and m['eta'] > now)]
        if any(m['priority'] < TIER_VALUES['basse'] for m in ready) or people(ready):
            return 'queue'
        waiting = people(held_messages(queue) if held is None else held)
        return 'card' if any(getattr(obj, 'status', '') == JOB_AWAITING_RESOURCES for obj in waiting) else ''
    except Exception:
        logger.warning('[global_queue] qui attend sur %s : illisible', queue, exc_info=True)
        return ''


def held_messages(queue=GPU_QUEUE, client=None, *, keys=('unacked', 'unacked_index')) -> list[dict]:
    """Messages DÉLIVRÉS à un worker de `queue` et pas encore confirmés — la table `unacked`.

    `[{task_id, task_name, since, eta, args, kwargs}]`, du plus ancien au plus récent ; `since` = l'instant de la
    délivrance (`unacked_index`). Vide si le broker est injoignable. Ce que chacun EST (en cours,
    orphelin, différé) se décide dans `_classify_held` — cf. l'en-tête du module.
    """
    if client is None:
        with _broker() as (client, channel):
            if client is None:
                return []
            keys = (getattr(channel, 'unacked_key', keys[0]),
                    getattr(channel, 'unacked_index_key', keys[1]))
            return held_messages(queue, client=client, keys=keys)
    try:
        table = client.hgetall(keys[0]) or {}
        delivered = dict(client.zrange(keys[1], 0, -1, withscores=True) or [])
    except Exception:
        logger.debug('[global_queue] table %s illisible', keys[0], exc_info=True)
        return []
    out = []
    for tag, payload in table.items():
        try:
            message, _exchange, routing_key = json.loads(payload)
            headers = message.get('headers') or {}
        except (TypeError, ValueError, AttributeError):
            continue
        if routing_key != queue or not headers.get('id'):
            continue
        score = delivered.get(tag)
        out.append({'task_id': headers['id'], 'task_name': headers.get('task', ''),
                    'since': (datetime.fromtimestamp(float(score), tz=dt_timezone.utc)
                              if score is not None else None),
                    'eta': _eta(headers), **_call(message)})
    return sorted(out, key=lambda m: m['since'] or datetime.max.replace(tzinfo=dt_timezone.utc))


# ── Démarrage du worker d'une file ───────────────────────────────────────────────────────────
# La preuve qu'un message tenu est ORPHELIN : il a été délivré avant que le worker qui consomme sa
# file ne démarre. Un seul worker par file (`scripts/wama_services.sh`, `start_celery_worker`).

def _ready_key(queue):
    return f'wama:queue_consumer_ready:{queue}'


def note_consumer_ready(queues, at=None) -> None:
    """Note l'instant où un worker consommant `queues` est PRÊT (`wama/celery.py`, `worker_ready`).
    Sans expiration : la valeur ne vaut que jusqu'au démarrage suivant, qui la remplace."""
    from django.core.cache import cache
    stamp = (at or datetime.now(dt_timezone.utc)).timestamp()
    for queue in queues or ():
        try:
            cache.set(_ready_key(queue), stamp, None)
        except Exception:
            logger.debug('[global_queue] démarrage de %s non noté', queue, exc_info=True)


def consumer_ready_at(queue=GPU_QUEUE):
    """Instant de démarrage du worker de `queue`, ou None s'il n'est pas connu (cache perdu,
    worker antérieur au 2026-10-13) — alors aucun message tenu n'est déclaré orphelin par lui."""
    from django.core.cache import cache
    try:
        stamp = cache.get(_ready_key(queue))
    except Exception:
        return None
    return datetime.fromtimestamp(float(stamp), tz=dt_timezone.utc) if stamp else None


# ── Durées mesurées ──────────────────────────────────────────────────────────────────────────

def typical_seconds(model, _cache=None) -> tuple[float, str]:
    """Durée TYPIQUE d'un traitement de `model` : `(secondes, 'measured' | 'declared')`.

    Médiane des `processing_seconds` > 0 des derniers éléments RÉUSSIS, tous utilisateurs RÉELS
    confondus — c'est une propriété de la machine et du modèle, pas de la personne ; les comptes de
    test sont exclus (leurs témoins sont synthétiques).
    """
    if _cache is not None and model in _cache:
        return _cache[model]
    result = (float(DEFAULT_TASK_SECONDS), 'declared')
    try:
        from ..models import JOB_SUCCESS
        names = {f.name for f in model._meta.get_fields()}
        if 'processing_seconds' in names and 'status' in names:
            qs = model.objects.filter(status=JOB_SUCCESS, processing_seconds__gt=0)
            if 'user' in names:
                # Les témoins des comptes de TEST (images de 8×8 px…) ne mesurent pas la machine —
                # même règle que l'ETA apprise (`eta_estimator.record_run`, 2026-09-29).
                from .nightly_tests import TEST_USERNAMES
                qs = qs.exclude(user__username__in=TEST_USERNAMES)
            values = sorted(qs.order_by('-pk').values_list('processing_seconds', flat=True)
                            [:DURATION_SAMPLE])
            if values:
                result = (float(values[len(values) // 2]), 'measured')
    except Exception:
        logger.debug('[global_queue] durée typique de %s illisible', model, exc_info=True)
    if _cache is not None:
        _cache[model] = result
    return result


# ── L'instantané de la file ──────────────────────────────────────────────────────────────────

def _items_by_task(task_ids):
    """`task_id → (source, objet)` pour les items qui portent l'un de ces identifiants."""
    from .journal import sources
    found = {}
    if not task_ids:
        return found
    for src in sources():
        names = {f.name for f in src.model._meta.get_fields()}
        if 'task_id' not in names:
            continue
        for obj in src.model.objects.filter(task_id__in=task_ids):
            found[str(obj.task_id)] = (src, obj)
    return found


def _items_by_key(keys):
    """`(app, id) → (source, objet)` pour les tâches EN COURS lues au gouverneur."""
    from .journal import sources
    by_app = {src.app: src for src in sources()}
    found = {}
    for app, item_id in keys:
        src = by_app.get(app)
        if src is None:
            continue
        obj = src.model.objects.filter(pk=item_id).first()
        if obj is not None:
            found[(app, str(item_id))] = (src, obj)
    return found


def _classify_held(held, running, by_task, now, ready_at):
    """Ce que sont les messages TENUS : `(en_cours, différés)`.

    - échéance FUTURE → différé : il attend son heure ;
    - délivré AVANT le démarrage du worker de la file → orphelin : il n'occupe rien (écarté) ;
    - parmi les autres, le worker `solo` n'en exécute QU'UN (`--prefetch-multiplier=1`) : celui
      qu'une ligne du gouverneur déclare déjà — il y est représenté, rien à ajouter —, sinon le
      plus RÉCEMMENT délivré. Les plus anciens sont des orphelins dont la preuve manque (worker
      d'avant le 2026-10-13, cache perdu) : les compter ferait attendre derrière une tâche morte.
    `en_cours` est un message non déclaré, ou None.
    """
    declared = {(r.get('app'), str(r.get('item'))) for r in running}
    deferred, candidates = [], []
    for message in held:
        if message.get('eta') and message['eta'] > now:
            deferred.append(message)
        elif ready_at is None or message.get('since') is None or message['since'] >= ready_at:
            candidates.append(message)

    def declared_row(message):
        src_obj = by_task.get(message['task_id'])
        return bool(src_obj) and (src_obj[0].app, str(src_obj[1].pk)) in declared

    if not candidates or any(declared_row(m) for m in candidates):
        return None, deferred
    return candidates[-1], deferred


def _running_entry(row, src_obj, started, now, cache):
    """Une ligne EN COURS : fin au débit observé de l'élément, sinon à sa durée typique.

    Une tâche qui a DÉPASSÉ sa durée typique sans avancement lisible est dite `overrun` (2026-12-24) : sa fin
    n'est plus une estimation — « dans une minute », recalculé à chaque lecture. Une card derrière une tâche
    système s'est vu annoncer un début à dix minutes pendant trois heures, à l'heure près ; ce qui attend
    derrière le dit (`_start_unknown`), et l'assistant ne donne plus d'heure."""
    from .calendar import _progress_of, predicted_end

    title, stops_at = '', None
    if src_obj:
        seconds, source = typical_seconds(src_obj[0].model, cache)
    elif row.get('task_name'):
        title, seconds, source, stops_at = _system_task(row)
    else:
        seconds, source = float(DEFAULT_TASK_SECONDS), 'declared'
    end = predicted_end(started, _progress_of(src_obj[0].app, src_obj[1]), now) if src_obj else None
    overrun = False
    if end is None:
        typical_end = _until(started, seconds, stops_at)
        overrun = typical_end < now
        end = max(now + timedelta(minutes=1), typical_end)
    else:
        source = 'measured'
    entry = _entry(0, 'running', row, src_obj, started, end, source, started_at=started, title=title)
    if overrun:
        entry.extra['overrun'] = True
    return entry


def snapshot(now=None, *, running=None, queued=None, held=None, ready_at=None) -> list[QueueEntry]:
    """La file GPU telle qu'elle s'exécutera : en cours, puis en attente, avec des heures PRÉVUES.

    `running`/`queued`/`held`/`ready_at` sont injectables (tests) ; par défaut lus au gouverneur,
    aux listes et à la table `unacked` du broker, et au démarrage noté du worker GPU.

    ORDRE de ce qui attend : la file du broker dans son ordre de consommation ; un message DIFFÉRÉ
    passe devant dès que son échéance est atteinte (le worker le tient déjà, il l'exécute à la
    première place libre), sinon il attend son heure — sa place est alors celle de son échéance.
    """
    from django.utils import timezone

    now = now or timezone.now()
    if running is None:
        try:
            from .resource_governor import running_tasks
            running = running_tasks()
        except Exception:
            running = []
    if queued is None:
        queued = broker_messages()
    if held is None:
        held = held_messages()
        if ready_at is None:
            ready_at = consumer_ready_at(GPU_QUEUE)

    cache = {}
    entries, cursor = [], now
    known = _items_by_key([(r.get('app'), r.get('item')) for r in running])
    by_task = _items_by_task([m['task_id'] for m in list(queued) + list(held)])
    executing, deferred_held = _classify_held(held, running, by_task, now, ready_at)

    for row in sorted(running, key=lambda r: float(r.get('ts') or 0)):
        started = datetime.fromtimestamp(float(row.get('ts') or 0), tz=dt_timezone.utc)
        src_obj = known.get((row.get('app'), str(row.get('item'))))
        entry = _running_entry(row, src_obj, started, now, cache)
        entries.append(entry)
        cursor = max(cursor, entry.expected_end)
    if executing is not None:
        # En cours SANS déclaration au gouverneur (tâche hors squelette) : le worker la tient.
        entry = _running_entry(executing, by_task.get(executing['task_id']),
                               executing.get('since') or now, now, cache)
        entries.append(entry)
        cursor = max(cursor, entry.expected_end)

    ready = [m for m in queued if not (m.get('eta') and m['eta'] > now)]
    deferred = sorted([m for m in queued if m.get('eta') and m['eta'] > now] + deferred_held,
                      key=lambda m: m['eta'])
    position = 0
    while ready or deferred:
        if deferred and (not ready or deferred[0]['eta'] <= cursor):
            message = deferred.pop(0)
            start = max(cursor, message['eta'])
        else:
            message, start = ready.pop(0), cursor
        position += 1
        src_obj = by_task.get(message['task_id'])
        title, stops_at = '', None
        if src_obj:
            seconds, source = typical_seconds(src_obj[0].model, cache)
        else:
            title, seconds, source, stops_at = _system_task(message)
        end = _until(start, seconds, stops_at)
        entry = _entry(position, 'queued', message, src_obj, start, end, source, title=title)
        if message.get('eta') and message['eta'] > now:
            entry.extra['deferred_until'] = message['eta']
        entries.append(entry)
        cursor = end
    return entries


#: Les tâches SANS élément qui passent par la file : `{nom de tâche: (titre, description)}`.
_SYSTEM_TASKS: dict = {}


def register_system_task(name: str, describe: str = '', *, title: str = '') -> None:
    """Une app déclare (dans son `ready()`) comment sa tâche `name` se montre dans la file : un `title`
    fixe, ou `describe`, le chemin d'une fonction qui reçoit les arguments de la tâche et rend `(titre,
    secondes ou None, heure où elle s'arrête d'elle-même ou None)`. La file ne connaît pas ses producteurs (2026-12-28 : quatorze mesures s'y
    appelaient toutes « Tâche système », cinq minutes chacune)."""
    _SYSTEM_TASKS[name] = (title, describe)


def _system_task(row) -> tuple:
    """`(titre, secondes, source, arrêt)` d'une tâche sans élément ; rien de déclaré ou d'illisible : « Tâche
    système », durée déclarée. La campagne de tests nocturnes n'est plus dans cette file depuis le
    2026-10-13 : elle a sa file, `nightly` (`settings.py`) — sa plage réservée reste lue par le
    calendrier (`calendar.reserved_windows`)."""
    from django.utils.module_loading import import_string
    title, describe = _SYSTEM_TASKS.get(row.get('task_name', ''), ('', ''))
    seconds = stops_at = None
    if describe:
        try:
            title, seconds, stops_at = import_string(describe)(*row.get('args') or (), **row.get('kwargs') or {})
        except Exception:
            logger.debug('[global_queue] %s ne se décrit pas', row.get('task_name'), exc_info=True)
    return (title or 'Tâche système', float(seconds or DEFAULT_TASK_SECONDS),
            'measured' if seconds else 'declared', stops_at)


def _until(start, seconds, stops_at):
    """La fin prévue ; une tâche qui s'arrête d'elle-même à `stops_at` ne fait pas attendre sa durée entière."""
    end = start + timedelta(seconds=seconds)
    return end if stops_at is None else max(start, min(end, stops_at))


def _entry(position, state, row, src_obj, start, end, source, started_at=None, title=''):
    src, obj = src_obj if src_obj else (None, None)
    return QueueEntry(
        position=position, state=state,
        task_id=str(row.get('task_id') or row.get('token') or ''),
        task_name=row.get('task_name', ''), expected_start=start, expected_end=end,
        duration_source=source, app=src.app if src else (row.get('app') or ''),
        item_id=obj.pk if obj is not None else None,
        user_id=getattr(obj, f'{src.champ_user}_id', None) if src else None,
        title=str(obj) if obj is not None else title or _system_task(row)[0],
        started_at=started_at,
        model_label=obj._meta.label_lower if obj is not None else '')


def free_at(now=None, entries=None):
    """Instant où la file GPU sera VIDE, d'après l'instantané."""
    from django.utils import timezone
    now = now or timezone.now()
    entries = snapshot(now) if entries is None else entries
    return max([now] + [e.expected_end for e in entries])


def visible_items(viewer, keys) -> set:
    """`{(model_label, str(id))}` des éléments que `viewer` peut VOIR parmi `keys`
    (`(model_label, id)`) — les siens et ceux qu'on lui partage (unité, projet, public, personne),
    par la lecture commune (`scoping.listable_by`). Ce qui dit, dans la file GPU et au calendrier,
    le titre d'un traitement d'autrui partagé avec lui (`WAMA_COLLABORATION §4.8`, « calendrier
    aligné sur les droits », 2026-12-08). Une requête par modèle."""
    from django.apps import apps

    from ..utils.scoping import listable_by
    if not getattr(viewer, 'is_authenticated', False):
        return set()
    by_model = {}
    for label, item in keys:
        if label and item is not None and str(item).isdigit():
            by_model.setdefault(label, set()).add(int(item))
    seen = set()
    for label, ids in by_model.items():
        try:
            model = apps.get_model(label)
        except (LookupError, ValueError):
            continue
        seen.update((label, str(pk)) for pk in
                    listable_by(model.objects.filter(pk__in=ids), viewer).values_list('pk', flat=True))
    return seen


def _before(entry, entries):
    """Ce qui passe AVANT `entry` : les tâches dont le début prévu précède le sien."""
    return [other for other in entries if other.expected_start < entry.expected_start]


def start_unknown(entry, entries) -> bool:
    """Le début de `entry` ne se prévoit pas : elle ATTEND derrière une tâche qui a dépassé sa durée typique
    (`overrun`, `_running_entry`) — les heures qui suivent glissent avec elle. Jamais une tâche EN COURS : elle
    a commencé (second relecteur neuf du 2026-12-24 — de deux tâches en cours, celle démarrée après une
    dépassée était dite « début imprévisible »). Lu par la pastille (`for_user`), la ligne de l'assistant
    (`place_of`) et le calendrier (`calendar`, donc `get_my_calendar`)."""
    return entry.state == 'queued' and any(other.extra.get('overrun') for other in _before(entry, entries))


def _start_unknown(row: dict, entry, entries) -> dict:
    """`row`, où `startUnknown` dit ce que `start_unknown` établit de son entrée."""
    if start_unknown(entry, entries):
        row['startUnknown'] = True
    return row


def for_user(user, now=None, entries=None) -> list[dict]:
    """Les éléments de `user` dans la file, avec leur place et le nombre de tâches devant eux."""
    entries = snapshot(now) if entries is None else entries
    own = []
    for e in entries:
        if e.user_id != getattr(user, 'pk', None):
            continue
        before = _before(e, entries)
        row = _start_unknown(e.as_dict(user), e, entries)
        row['ahead'] = len(before)
        own.append(row)
    return own


def _without_slipping_times(row: dict, late: bool) -> dict:
    """`row` sans les heures qui ne sont PAS des estimations : la fin d'une tâche `overrun`, et le début comme
    la fin de ce qui attend derrière elle (`late`). Pour la lecture de l'assistant (`place_of`) : une heure
    présente dans la donnée est une heure annoncée, quoi qu'en dise la description de l'outil — relecteur neuf
    du 2026-12-24 (la consigne n'était écrite que sur un des trois outils qui rendent cette ligne), et la leçon
    de `WAMA_LLM` (2026-09-23) : ce qui tient est ce que la DONNÉE porte. La pastille des cards (`for_user`)
    garde ses heures avec la marque ; le calendrier relaie la marque (`calendar`), et son outil
    (`get_my_calendar`) retire les heures de même — la règle y est écrite une seconde fois, sur une autre
    forme (un événement, pas une ligne de file)."""
    drop = ('expectedStart', 'expectedEnd') if late else ('expectedEnd',) if row.get('overrun') else ()
    return {key: value for key, value in row.items() if key not in drop}


def place_of(obj, viewer, entries=None, seen=None) -> dict | None:
    """Où en est l'élément `obj` dans la file GPU, vu par `viewer` — None s'il n'y est pas.

    La ligne de la pastille de sa card (`for_user`), plus ce qui passe AVANT lui (`before`, les
    `BEFORE_SHOWN` premières, sous la même règle de confidentialité) : c'est ce qui répond à
    « pourquoi ma tâche n'avance pas ? ». Lu par l'API de l'assistant (`tool_api`). `seen` : les
    droits déjà lus (`visible_items`) sur toute la file, quand l'appelant place plusieurs éléments —
    une lecture, plutôt qu'une par élément."""
    entries = snapshot() if entries is None else entries
    label = obj._meta.label_lower
    for e in entries:
        if e.model_label == label and str(e.item_id) == str(obj.pk):
            before = _before(e, entries)
            row = _start_unknown(e.as_dict(viewer), e, entries)
            row = _without_slipping_times(row, bool(row.get('startUnknown')))
            row['ahead'] = len(before)
            shown = before[:BEFORE_SHOWN]
            if seen is None:
                seen = visible_items(viewer, [(o.model_label, o.item_id) for o in shown])
            row['before'], late = [], False
            for other in shown:
                row['before'].append(_without_slipping_times(
                    other.as_dict(viewer, (other.model_label, str(other.item_id)) in seen), late))
                late = late or bool(other.extra.get('overrun'))
            return row
    return None
