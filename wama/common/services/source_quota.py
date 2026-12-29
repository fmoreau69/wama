"""Quotas des SERVICES EXTERNES — une seule brique pour tous (`ROADMAP §8d` étape 3, 2026-10-14).

Demande de Fabien : « un fonctionnement unique, commun et centralisé ». Avant elle, cinq endroits
géraient un refus de débit (HTTP 429) chacun à sa façon — le chat (`llm_utils`), la transcription
d'Albert, les moteurs de recherche, la prospection (Hub, Artificial Analysis, GitHub) — et aucun
ne COMPTAIT : on découvrait la limite en la heurtant (jusqu'à 83,8 s d'attente mesurées).

Trois choses vivent ici, et seulement ici :

1. La NOTE de saturation (étape 2, déménagée de `cloud_models` le 14/10) : une source qui vient
   de refuser — limite de débit de la clé, ou panne — est écartée du tirage automatique le temps
   de la note. Depuis le 2026-12-21 elle vaut aussi pour l'Ollama LOCAL (`llm_utils.
   note_provider_failure`, appelée par ses deux chemins d'appel) : un modèle qui se tait, ou Ollama
   qui ne répond plus, sort du lot de l'assistant (`development_models.responsive_lot`).
2. Le COMPTE : chaque appel servi est compté par (source, portée de la clé, modèle), par fenêtre
   fixe d'une minute et d'un jour, en requêtes et en jetons quand on les connaît.
3. Les PLAFONDS, de trois origines :
   - DÉCLARÉS sur la source (`ExternalSource.quotas`, un `Quota` par limite) — la source le porte
     par défaut, et un `Quota` peut ne viser que certains de ses modèles (`models`) ou chacun
     séparément (`per_model`) : chez Albert la limite dépend du modèle, chez OpenRouter les
     modèles gratuits partagent UN compteur ;
   - APPRIS au premier refus réel : le nombre compté dans la fenêtre quand le 429 tombe devient le
     plafond de cette clé, pour ce modèle. Un service qui n'annonce rien (ILaaS, mesuré le 14/10)
     n'est donc jamais bloqué par le compte — jusqu'au jour où il refuse, et alors une seule fois ;
   - le plafond le plus BAS l'emporte.

Un refus de débit vise le MODÈLE appelé (`note_refusal`, 2026-12-25), sauf quand la source déclare un
compteur PARTAGÉ qui le couvre (les gratuits d'OpenRouter). Mesuré chez Albert ce jour-là : un banc
avait pris les 1 000 requêtes du jour de `gpt-oss-120b`, et la note fermait la source ENTIÈRE à
l'assistant pendant que `gemma-4-31b-it` (25/min) et `deepseek` (50/min) répondaient en 0,4 s.

Une MESURE (banc) laisse de la place aux échanges (`in_background`, `background_room`) : elle emploie
la même clé que l'assistant de celui qui la lance, et ne prend jamais la dernière part d'un plafond.

Portée : la CLÉ, pas l'utilisateur — la sienne s'il l'a posée (`user:<pk>`), sinon la clé
d'instance (`instance`), partagée par tous ceux qui n'ont pas la leur (ILaaS : tout le labo sur un
seul quota). Une panne vaut pour toutes les clés (`ALL_KEYS`).

Une note vise le FOURNISSEUR, ou un seul de ses MODÈLES (2026-12-19, décision de Fabien : « il faut
essayer jusqu'à retrouver un modèle qui tourne ») : un fournisseur qui RÉPOND par une erreur de
serveur pour un modèle a ce modèle-là en panne, pas les autres — chez ILaaS, un modèle arrêté
faisait écarter les quatre qui tournaient. La note d'un modèle dure le temps d'une panne
(`OUTAGE_NOTE_S`) : ces services reviennent souvent quelques minutes plus tard.

Tout vit dans le cache PARTAGÉ (Redis) : les workers web et Celery voient les mêmes comptes. Rien
ici ne lève : sans cache, on perd la mémoire du débit, jamais l'appel.
"""
from __future__ import annotations

import logging
import math
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar

from wama.common.external_sources import Quota

logger = logging.getLogger(__name__)

#: Préfixe de la note de saturation — le même qu'à l'étape 2 : une note posée avant le
#: déménagement reste lue.
SATURATION_CACHE_PREFIX = 'wama:cloud_saturated:'
COUNT_PREFIX = 'wama:quota:n:'
LEARNED_PREFIX = 'wama:quota:learned:'
#: Durée de la note d'une PANNE (5xx, connexion refusée, délai dépassé) : rien ne dit quand le
#: fournisseur revient, on réessaie au bout de quelques minutes.
OUTAGE_NOTE_S = 180.0
SATURATION_NOTE_MAX_S = 3600.0
#: Portée d'une panne : le fournisseur, pour toutes les clés.
ALL_KEYS = 'all'

MINUTE = 60
DAY = 86400
#: Les fenêtres toujours comptées — celles qu'un plafond APPRIS peut viser.
COUNTED_WINDOWS = (MINUTE, DAY)
REQUESTS = 'requests'
TOKENS = 'tokens'
#: Un plafond appris se réapprend : la clé peut changer de palier, le service relever sa limite.
LEARNED_TTL_S = DAY
#: Un plafond ANNONCÉ par le service (ses en-têtes) est exact : gardé plus longtemps qu'un plafond
#: déduit, qu'un refus tombé en début de fenêtre peut avoir pris trop bas.
ANNOUNCED_TTL_S = 7 * DAY
#: Motif affiché quand le COMPTE (et non un refus) écarte la source.
QUOTA_REACHED = 'quota atteint'
#: La part d'un plafond qu'un travail de FOND (un banc) laisse aux échanges.
KEPT_FOR_EXCHANGES = 0.2


# ── Portée et note de saturation ───────────────────────────────────────────────────────────

def saturation_scope(user, source: str) -> str:
    """Portée de la limite de `source` pour `user` — elle tient à la CLÉ : la sienne s'il l'a
    posée, sinon la clé d'instance (partagée, ou seule en usage sans utilisateur). Même règle que
    `api_keys.key_for`."""
    if user is not None and getattr(user, 'is_authenticated', False):
        from wama.accounts.models import UserApiKey
        if UserApiKey.objects.filter(user=user, source=source).exclude(api_key='').exists():
            return f'user:{user.pk}'
    return 'instance'


def _note_key(source: str, scope: str, model: str = '') -> str:
    return (f'{SATURATION_CACHE_PREFIX}{source}:{scope}:model:{model}' if model
            else f'{SATURATION_CACHE_PREFIX}{source}:{scope}')


def note_saturation(source: str, *, scope: str, seconds: float, reason: str,
                    model: str = '') -> None:
    """Note `source` saturée pour la portée `scope` (`saturation_scope`, ou `ALL_KEYS` pour une
    panne) pendant `seconds` — son seul `model` quand il est nommé (identifiant chez la source)."""
    from django.core.cache import cache
    seconds = min(max(float(seconds or 0), 1.0), SATURATION_NOTE_MAX_S)
    try:
        cache.set(_note_key(source, scope, model), reason or 'saturé', timeout=seconds)
        logger.warning('[quota] %s%s noté saturé (%s, portée %s) pour %.0f s', source,
                       f' / {model}' if model else '', reason or 'saturé', scope, seconds)
    except Exception:
        logger.debug('[quota] note de saturation non écrite (%s)', source, exc_info=True)


def saturated_sources(scopes: dict) -> dict:
    """{source: motif} des sources notées saturées — `scopes` : {source: portée de la clé}. Une
    panne notée pour toutes les clés vaut quelle que soit la portée."""
    from django.core.cache import cache
    names = {}
    for source, scope in scopes.items():
        names[f'{SATURATION_CACHE_PREFIX}{source}:{scope}'] = source
        names[f'{SATURATION_CACHE_PREFIX}{source}:{ALL_KEYS}'] = source
    if not names:
        return {}
    try:
        found = cache.get_many(list(names))
    except Exception:
        logger.debug('[quota] notes de saturation illisibles', exc_info=True)
        return {}
    return {names[name]: reason for name, reason in found.items()}


def saturated_models(keys, scopes: dict) -> dict:
    """{clé de catalogue: motif} des MODÈLES notés en panne parmi `keys` (`<source>:<modèle>`) —
    `scopes` : {source: portée de la clé}. Une note pour toutes les clés vaut quelle que soit la
    portée."""
    from django.core.cache import cache
    names = {}
    for key in keys or ():
        source, _, model = str(key).partition(':')
        if not model:
            continue
        names[_note_key(source, ALL_KEYS, model)] = key
        if scopes.get(source):
            names[_note_key(source, scopes[source], model)] = key
    if not names:
        return {}
    try:
        found = cache.get_many(list(names))
    except Exception:
        logger.debug('[quota] notes de modèles illisibles', exc_info=True)
        return {}
    return {names[name]: reason for name, reason in found.items()}


def saturation_reason(user, source: str, model: str = '') -> str:
    """Le motif de saturation de `source` pour `user` (« limite de débit », « indisponible »), ou '' —
    celui de son seul `model` quand le fournisseur ne l'est pas tout entier."""
    scope = saturation_scope(user, source)
    return (saturated_sources({source: scope}).get(source, '')
            or (saturated_models([f'{source}:{model}'], {source: scope}).get(f'{source}:{model}', '')
                if model else ''))


def _shares_a_counter(source: str, model: str) -> bool:
    """La source déclare-t-elle un compteur COMMUN à plusieurs modèles, dont celui-ci ?"""
    return any(not quota.per_model and quota.applies_to(model) for quota in _declared(source))


def note_refusal(source: str, scope: str, model: str = '', *, wait_s: float, reason: str,
                 retry_after_s: float = 0.0, headers=None) -> None:
    """Un refus de DÉBIT réel, noté et appris — UNE règle pour le chat et la transcription : la note
    vise le modèle appelé (la source entière sans modèle nommé, ou quand son compteur est partagé),
    jusqu'à la remise à zéro que le service annonce, sinon `wait_s`."""
    announced = announced_limits(headers)
    if announced:
        learn_announced(source, scope, model, headers)
        # Une remise à zéro LOINTAINE ne se suit que si sa limite est épuisée : un refus de la minute, le
        # jour encore ouvert, ne ferme pas le modèle jusqu'au lendemain.
        wait_s = max([wait_s, *(reset_s for _, _, left, reset_s in announced if left <= 0 or reset_s <= MINUTE)])
    else:
        learn_from_refusal(source, scope, model, retry_after_s=retry_after_s)
    note_saturation(source, scope=scope, seconds=wait_s,
                    reason=reason, model='' if _shares_a_counter(source, model) else model)


# ── Compte ─────────────────────────────────────────────────────────────────────────────────

def _declared(source: str) -> tuple:
    try:
        from wama.common import external_sources
        return tuple(getattr(external_sources.get(source), 'quotas', ()) or ())
    except Exception:
        return ()


def _count_key(source, scope, bucket, unit, window_s, now) -> str:
    return f'{COUNT_PREFIX}{source}:{scope}:{bucket}:{unit}:{window_s}:{int(now // window_s)}'


def _counters(source: str, scope: str, model: str, unit: str) -> list:
    """(bucket, fenêtre) que compte un appel : le modèle sur les fenêtres toujours comptées, plus
    chaque groupe déclaré qui le vise."""
    pairs = [(f'm:{model or ""}', window) for window in COUNTED_WINDOWS]
    for quota in _declared(source):
        if quota.unit == unit and quota.applies_to(model):
            pair = (quota.bucket(model), quota.window_s)
            if pair not in pairs:
                pairs.append(pair)
    return pairs


def record(source: str, scope: str, model: str = '', *, tokens: int = 0, now: float = None) -> None:
    """Compte UN appel servi par `source` (et ses `tokens`, s'ils sont connus)."""
    from django.core.cache import cache
    now = time.time() if now is None else now
    try:
        for unit, amount in ((REQUESTS, 1), (TOKENS, int(tokens or 0))):
            if amount <= 0:
                continue
            for bucket, window in _counters(source, scope, model, unit):
                key = _count_key(source, scope, bucket, unit, window, now)
                # Deux fenêtres de vie : la PRÉCÉDENTE sert encore à l'estimation glissante.
                cache.add(key, 0, timeout=2 * window + 5)
                cache.incr(key, amount)
    except Exception:
        logger.debug('[quota] compte non écrit (%s)', source, exc_info=True)


def used(source: str, scope: str, bucket: str, unit: str, window_s: int, now: float = None) -> int:
    """Ce qui a été servi sur les `window_s` DERNIÈRES secondes — estimation glissante : la
    fenêtre en cours, plus la part de la précédente qui y tombe encore. Un fournisseur compte
    souvent en glissant ; compter en fenêtres fixes ferait croire, juste après la frontière, que
    rien n'a été servi — et un refus tombé là ferait apprendre un plafond de 1."""
    from django.core.cache import cache
    now = time.time() if now is None else now
    current = _count_key(source, scope, bucket, unit, window_s, now)
    previous = _count_key(source, scope, bucket, unit, window_s, now - window_s)
    try:
        found = cache.get_many([current, previous])
    except Exception:
        return 0
    elapsed = (now % window_s) / window_s
    return int(round(int(found.get(current) or 0)
                     + int(found.get(previous) or 0) * (1.0 - elapsed)))


# ── Plafonds appris ────────────────────────────────────────────────────────────────────────

def _learned_key(source, scope, model, window_s, unit=REQUESTS) -> str:
    return (f'{LEARNED_PREFIX}{source}:{scope}:m:{model or ""}:{window_s}'
            + ('' if unit == REQUESTS else f':{unit}'))


def _spent_key(source, scope, model, unit) -> str:
    return f'{LEARNED_PREFIX}{source}:{scope}:m:{model or ""}:spent:{unit}'


_SPAN = re.compile(r'(\d+(?:\.\d+)?)(ms|h|m|s)')
_SPAN_S = {'h': 3600.0, 'm': 60.0, 's': 1.0, 'ms': 0.001}


def announced_limits(headers) -> list:
    """Les plafonds que le service ANNONCE dans ses en-têtes (`x-ratelimit-*`, la forme d'OpenAI) —
    `[(unité, plafond, restant, secondes avant la remise à zéro)]`, le plus ENTAMÉ d'abord : après un
    refus, c'est lui qui a été heurté. Albert les pose sur chaque réponse, servie ou refusée (mesuré le
    2026-12-25 ; il n'en posait aucun le 14/10), en requêtes ET en jetons ; ILaaS n'en pose pas."""
    found = {str(k).lower(): str(v) for k, v in dict(headers or {}).items()}
    limits = []
    for unit in (REQUESTS, TOKENS):
        try:
            count = int(found[f'x-ratelimit-limit-{unit}'])
            left = int(found.get(f'x-ratelimit-remaining-{unit}', count))
        except (KeyError, ValueError):
            continue
        spans = _SPAN.findall(found.get(f'x-ratelimit-reset-{unit}', ''))
        if count > 0 and spans:
            limits.append((unit, count, left, sum(float(n) * _SPAN_S[u] for n, u in spans)))
    return sorted(limits, key=lambda limit: limit[2] / limit[1])


def learn_announced(source: str, scope: str, model: str, headers) -> bool:
    """Retient les plafonds qu'une réponse, servie ou refusée, annonce : le tirage écarte alors le
    modèle AVANT le refus. Une remise à zéro dans plus d'une minute dit un plafond du JOUR. Rend
    Faux sans annonce."""
    from django.core.cache import cache
    limits = announced_limits(headers)
    try:
        for unit, count, left, reset_s in limits:
            window = DAY if reset_s > MINUTE else MINUTE
            cache.set(_learned_key(source, scope, model, window, unit), count, timeout=ANNOUNCED_TTL_S)
            if window == DAY:
                cache.set(_spent_key(source, scope, model, unit), (count - left, time.time() + reset_s),
                          timeout=int(reset_s) + DAY)
    except Exception:
        logger.debug('[quota] plafond annoncé non écrit (%s)', source, exc_info=True)
    return bool(limits)


def learn_from_refusal(source: str, scope: str, model: str = '', *, retry_after_s: float = 0.0,
                       now: float = None) -> int:
    """Un refus de débit RÉEL : ce qui a été servi sur la fenêtre devient le plafond de cette
    clé pour ce modèle. La fenêtre se lit à l'attente demandée — au-delà d'une minute, c'est la
    limite du jour qui a été heurtée. Le DERNIER refus fait foi (jamais le plus bas des refus :
    un plafond qui ne fait que descendre finirait à 1). Pour un service qui n'ANNONCE rien
    (`learn_announced`). Rend le plafond retenu (0 : rien servi, rien appris)."""
    from django.core.cache import cache
    now = time.time() if now is None else now
    window = DAY if float(retry_after_s or 0) > MINUTE else MINUTE
    ceiling = used(source, scope, f'm:{model or ""}', REQUESTS, window, now)
    if ceiling <= 0:
        return 0
    try:
        cache.set(_learned_key(source, scope, model, window), ceiling, timeout=LEARNED_TTL_S)
        logger.warning('[quota] %s (%s, portée %s) : plafond appris %d requêtes / %s',
                       source, model or '—', scope, ceiling, 'jour' if window == DAY else 'minute')
        return ceiling
    except Exception:
        logger.debug('[quota] plafond appris non écrit (%s)', source, exc_info=True)
        return 0


def _learned(source: str, scope: str, model: str) -> list:
    from django.core.cache import cache
    names = {_learned_key(source, scope, model, w, unit): (w, unit)
             for w in COUNTED_WINDOWS for unit in (REQUESTS, TOKENS)}
    try:
        found = cache.get_many(list(names))
    except Exception:
        return []
    return [Quota(int(v), *names[k], per_model=True) for k, v in found.items() if v]


# ── Ce que le tirage lit ───────────────────────────────────────────────────────────────────

def _spent(source: str, scope: str, model: str, quota: Quota, now: float) -> int:
    """Ce qui est déjà pris sur `quota`. Le JOUR d'un service qui l'annonce est le SIEN : son dernier
    compte, et rien une fois passée l'heure de sa remise à zéro — le nôtre, glissant, l'aurait tenu fermé
    jusqu'au lendemain. La minute se compte ici : plusieurs appels partent avant qu'une réponse la dise."""
    from django.core.cache import cache
    if quota.window_s == DAY and quota.per_model:
        try:
            told = cache.get(_spent_key(source, scope, model, quota.unit))
        except Exception:
            told = None
        if told:
            return int(told[0]) if now < told[1] else 0
    return used(source, scope, quota.bucket(model), quota.unit, quota.window_s, now)


def exhausted(source: str, scope: str, model: str = '', now: float = None) -> str:
    """'' si `source` peut encore servir `model` à cette clé ; sinon le motif — le plafond (déclaré
    ou appris) atteint dans sa fenêtre en cours."""
    now = time.time() if now is None else now
    limits = [q for q in _declared(source) if q.applies_to(model)] + _learned(source, scope, model)
    for quota in limits:
        if _spent(source, scope, model, quota, now) >= quota.count:
            return QUOTA_REACHED
    return ''


# ── Un travail de FOND laisse de la place aux échanges (2026-12-25) ─────────────────────────

_in_background: ContextVar = ContextVar('wama_quota_background', default=False)
#: Les secondes passées à attendre un plafond depuis l'entrée dans le travail de fond (`time_waited`).
_waited: ContextVar = ContextVar('wama_quota_waited', default=None)


@contextmanager
def in_background():
    """Le temps d'un travail que personne n'attend (un banc) : ses appels passent par
    `background_room`. Il emploie la clé du compte qui le lance — celle de son assistant."""
    token, waited = _in_background.set(True), _waited.set([0.0])
    try:
        yield
    finally:
        _waited.reset(waited)
        _in_background.reset(token)


def time_waited() -> float:
    """Ce que ce travail de fond a passé à ATTENDRE un plafond, en secondes : qui chronomètre un modèle le
    retire, l'attente est celle que WAMA s'impose, pas la vitesse du modèle (2026-12-29 : un modèle qui répond
    en 0,6 s était compté 3 s)."""
    return (_waited.get() or [0.0])[0]


#: Le refus d'un travail de fond, dit à la suite de la limite de débit que l'appelant reconnaît
#: (`network_retry.transient_text_reason`).
LEFT_TO_EXCHANGES = 'le reste du plafond est laissé aux échanges'


def background_room(source: str, scope, model: str = '', *, sleep=time.sleep,
                    clock=time.time) -> bool:
    """Vrai si l'appel peut partir : toujours hors d'un travail de fond. En fond, un plafond CONNU
    (déclaré, annoncé ou appris) garde `KEPT_FOR_EXCHANGES` de sa part aux échanges : la minute
    pleine s'attend, le jour entamé jusque-là rend Faux — l'attendre bloquerait des heures. `scope` :
    la portée de la clé, ou la fonction qui la calcule (lue en fond seulement)."""
    if not _in_background.get():
        return True
    scope = scope() if callable(scope) else (scope or 'instance')
    limits = [q for q in _declared(source) if q.applies_to(model)] + _learned(source, scope, model)
    for quota in limits:
        room = max(1, quota.count - math.ceil(quota.count * KEPT_FOR_EXCHANGES))
        waited = 0.0
        while _spent(source, scope, model, quota, clock()) >= room:
            if quota.window_s > MINUTE or waited > 2 * MINUTE:
                return False
            start = clock()
            sleep(2.0)
            waited += 2.0
            if _waited.get() is not None:
                _waited.get()[0] += max(0.0, clock() - start)
    return True


# ── Le ralentisseur (2026-12-01, ROADMAP §33 marche M1) ────────────────────────────────────
#
# Compter ne suffit pas à une source qui impose un RYTHME : arXiv veut « une requête toutes les
# trois secondes, pour toutes les machines qu'on contrôle », Crossref une par seconde. Le compte
# glissant arrondit (une fenêtre de 3 s qui vient de servir un appel peut paraître libre à mi-
# chemin) : il dit si un plafond est ATTEINT, pas QUAND rappeler. Le ralentisseur découpe le temps
# en créneaux de la durée qu'imposent les plafonds déclarés, et chaque appel RÉSERVE le sien dans
# le cache partagé (`cache.add`, atomique sous Redis) : deux processus ne prennent jamais le même.

PACE_PREFIX = 'wama:quota:slot:'


def pace_interval(source: str) -> float:
    """L'écart minimal entre deux appels que les plafonds DÉCLARÉS de `source` imposent, en
    secondes — la fenêtre divisée par le nombre d'appels admis, le plus strict de tous ; 0 quand
    la source ne déclare rien. Un plafond qui ne vise que certains modèles n'y compte pas."""
    return max((q.window_s / q.count for q in _declared(source)
                if q.unit == REQUESTS and q.count > 0 and not q.models), default=0.0)


def wait_for_room(source: str, scope: str, model: str = '', *, max_wait_s: float = 10.0,
                  sleep=time.sleep, clock=time.time) -> bool:
    """Attend que `source` puisse recevoir un appel de cette clé, au plus `max_wait_s` secondes.
    Rend False — sans attendre — si un plafond APPRIS est atteint (un refus réel l'a fixé, sa
    fenêtre peut être d'un jour), ou si aucun créneau ne se libère à temps.

    Un créneau dure `pace_interval(source)`. Un appel tout de suite prend le créneau en cours ET le
    suivant (sinon l'appelant suivant partirait au début du prochain, moins d'un intervalle après) ;
    sinon il attend le début du premier créneau libre. Sans cache, on perd le rythme, jamais
    l'appel."""
    for quota in _learned(source, scope, model):
        if used(source, scope, quota.bucket(model), quota.unit, quota.window_s, clock()) >= quota.count:
            return False
    interval = pace_interval(source)
    if interval <= 0:
        return True
    from django.core.cache import cache
    now = clock()
    current = int(now // interval)
    last = int((now + max_wait_s) // interval)
    timeout = int(max_wait_s + 3 * interval) + 5

    def take(slot: int) -> bool:
        return bool(cache.add(f'{PACE_PREFIX}{source}:{scope}:{slot}', 1, timeout=timeout))

    def wait_until(slot: int) -> bool:
        delay = slot * interval - clock()
        if delay > max_wait_s:
            return False
        if delay > 0:
            sleep(delay)
        return True

    try:
        if take(current + 1):
            if take(current):
                return True
            return wait_until(current + 1)
        for slot in range(current + 2, last + 1):
            if take(slot):
                return wait_until(slot)
    except Exception:
        logger.debug('[quota] ralentisseur sans cache (%s)', source, exc_info=True)
        return True
    return False


def unavailable_keys(keys, scope_of) -> dict:
    """{model_key: motif} des clés de catalogue `<source>:<modèle>` que le tirage automatique doit
    écarter : source notée saturée (refus récent, panne), modèle noté en panne, ou quota atteint. `scope_of(source)` :
    la portée de la clé employée pour cette source."""
    keys = list(keys or ())
    sources = {k.split(':', 1)[0] for k in keys}
    scopes = {s: scope_of(s) for s in sources}
    noted = saturated_sources(scopes)
    models_noted = saturated_models(keys, scopes)
    out = {}
    for key in keys:
        source, _, model = key.partition(':')
        reason = (noted.get(source) or models_noted.get(key)
                  or exhausted(source, scopes[source], model))
        if reason:
            out[key] = reason
    return out
