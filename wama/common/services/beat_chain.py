"""
L'ENCHAÎNEMENT de la nuit — une étape planifiée part à la FIN d'une autre (2026-12-28).
================================================================================

Demande de Fabien : *« sauvegarder → trigger → purges → trigger → tests »*, et *« un ajustement
automatique en apprenant et en lissant la plage réelle »*. Jusque-là chaque étape avait son heure et
une durée écrite à la main : 2 h 10 étaient tenues pour 10 à 25 min de travail réel
(`WAMA_VERIFICATION §12.14`).

LA DÉCLARATION vit où vit le planning, `settings.CELERY_BEAT_SCHEDULE` :

    'backup-media-daily': {'task': …, 'schedule': after('backup-config-daily')}

La première étape garde une heure (`crontab`) ; `beat` ne lance jamais les suivantes. Tout lecteur du
planning (calendrier, page « Registres », purge annoncée à l'utilisateur) les voit à leur place.

TROIS RÈGLES :
  1. la FIN d'une étape, réussie ou non, lance la suivante (`task_postrun`, branché par
     `wama/celery.py`). Seule une étape lancée par le planning porte son nom (en-tête `ENTRY_HEADER`) :
     le même travail lancé par un bouton n'enchaîne rien ;
  2. rien ne BLOQUE : une étape morte avec son worker, ou plus longue que son plafond
     (`ceiling_minutes`), laisse partir la suivante (`resume`, toutes les dix minutes) ;
  3. chaque passage réussi APPREND sa durée, par la moyenne mobile des ETA (`eta_estimator`). Elle
     sert à PRÉVOIR (calendrier, plan des nuits) et relève le plafond de la règle 2 quand elle le
     dépasse ; le départ réel, lui, suit la fin réelle.

CE QUI N'A PAS ABOUTI SE REFAIT AVANT LA PURGE (même jour, Fabien : *« relancer automatiquement les
sauvegardes manquantes en cas d'échec avant la purge »*). Une étape dit ce qui lui manque (`shortfall`) ;
celle déclarée entre les sauvegardes et la purge (`retry-backups-daily`) refait les incomplètes par la
règle commune des relances (`network_retry.retry_rounds`), réglage « nombre de relances » compris.
S'il en manque encore, la purge de cette nuit n'efface rien (Fabien, même jour) ; les tests partent.

Ce module est importé par `settings` : aucun import de Django ni de WAMA en tête.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta

from celery.schedules import crontab, schedstate, schedule

logger = logging.getLogger(__name__)

#: En-têtes du message : l'entrée du planning qui l'a lancé, et le passage de la chaîne.
ENTRY_HEADER = 'wama_beat_entry'
RUN_HEADER = 'wama_beat_run'

#: Un passage de la chaîne s'oublie avant les marques « étape déjà lancée » : une marque effacée la
#: première ferait relancer une purge de la veille.
STATE_S = 12 * 3600
LAUNCHED_S = 48 * 3600

#: La durée PRÉVUE : l'apprise plus cette marge, arrondie aux cinq minutes du calendrier.
MARGIN = 1.5
ROUND_MINUTES = 5

#: Le prochain rendez-vous d'une étape sans heure. `beat` n'attend que la TÊTE de sa liste, triée par
#: rendez-vous : une étape jamais due qui y arrive arrête tout le planning derrière elle. Dix ans l'en
#: tiennent loin (3 600 s jusqu'au 2026-12-28 : le planning entier s'arrêtait une heure après son départ).
NEVER_S = 10 * 365 * 24 * 3600.0


class after(schedule):
    """Le planning d'une étape qui part à la fin de l'entrée `entry`. `every` : elle a AUSSI un
    battement, en secondes (les tests automatiques, qui attendent leur plage et le calme)."""

    def __init__(self, entry, every=None):
        self.entry, self.every = entry, every
        super().__init__(run_every=every or 24 * 3600)

    def is_due(self, last_run_at):
        return super().is_due(last_run_at) if self.every else schedstate(False, NEVER_S)

    def __eq__(self, other):
        return isinstance(other, after) and (self.entry, self.every) == (other.entry, other.every)

    __hash__ = None

    def __repr__(self):
        return f'<after: {self.entry}>'

    def __reduce__(self):                    # beat range son planning dans un fichier
        return type(self), (self.entry, self.every)


def is_step(entry) -> bool:
    """Une étape à rendez-vous : une heure, ou la fin d'une autre — pas un battement."""
    planned = (entry or {}).get('schedule')
    return isinstance(planned, crontab) or (isinstance(planned, after) and not planned.every)


def named(entries: dict) -> dict:
    """Le planning dont chaque étape porte son NOM dans son message."""
    for name, entry in entries.items():
        if is_step(entry):
            options = dict(entry.get('options') or {})
            options['headers'] = {**(options.get('headers') or {}), ENTRY_HEADER: name}
            entry['options'] = options
    return entries


def _beat() -> dict:
    from django.conf import settings
    return getattr(settings, 'CELERY_BEAT_SCHEDULE', {}) or {}


def followers(name) -> list:
    return [n for n, entry in _beat().items()
            if isinstance(entry.get('schedule'), after) and entry['schedule'].entry == name]


def chain_of(name) -> list:
    """Les étapes qui mènent à `name`, la première d'abord, `name` compris."""
    beat, path = _beat(), []
    while name in beat and name not in path:
        path.insert(0, name)
        planned = beat[name].get('schedule')
        name = planned.entry if isinstance(planned, after) else None
    return path


def in_chain(name) -> bool:
    return len(chain_of(name)) > 1 or bool(followers(name))


# ── Les durées : déclarées comme plafond, apprises pour prévoir ─────────────────────────────

def _learned_key(name) -> str:
    return f'beat:{name}'


def learned_minutes(names) -> dict:
    """`{entrée: minutes prévues}` pour celles qui ont déjà tourné — une requête pour toutes."""
    from wama.model_manager.services.eta_estimator import learned_speeds
    found = learned_speeds([_learned_key(n) for n in names])
    return {n: max(1, math.ceil(found[_learned_key(n)][1] * MARGIN / 60 / ROUND_MINUTES)) * ROUND_MINUTES
            for n in names if _learned_key(n) in found}


def ceiling_minutes(name) -> int:
    """Au-delà, la suite n'attend plus : la durée déclarée, ou l'apprise quand elle la dépasse."""
    from .calendar import BEAT_WINDOWS, POINT_MINUTES
    declared = int((BEAT_WINDOWS.get(name) or {}).get('minutes') or POINT_MINUTES)
    return max(declared, learned_minutes([name]).get(name, 0))


# ── Le passage en cours ─────────────────────────────────────────────────────────────────────

def _state_key(name) -> str:
    return f'wama:beat_chain:{name}'


def _launched_key(run, name) -> str:
    return f'wama:beat_chain:{run}:{name}'


def _now():
    from django.utils import timezone
    return timezone.now()


def _note(name, **values) -> dict:
    from django.core.cache import cache
    state = {**(cache.get(_state_key(name)) or {}), **values}
    cache.set(_state_key(name), state, STATE_S)
    return state


def launch_followers(name, run) -> list:
    """Lance ce qui attend `name`, UNE fois par passage : la fin de l'étape et le filet peuvent se
    croiser."""
    from celery import current_app, uuid
    from django.core.cache import cache

    launched = []
    for follower in followers(name):
        if not cache.add(_launched_key(run, follower), _now().isoformat(), LAUNCHED_S):
            continue
        entry, task_id = _beat()[follower], uuid()
        options = dict(entry.get('options') or {})
        options['headers'] = {**(options.get('headers') or {}), RUN_HEADER: run}
        if is_step(entry):
            cache.set(_state_key(follower), {'run': run, 'since': _now().isoformat(), 'task': task_id},
                      STATE_S)
        try:
            current_app.send_task(entry['task'], args=entry.get('args'), kwargs=entry.get('kwargs'),
                                  task_id=task_id, **options)
        except Exception:                    # le filet repassera
            cache.delete(_launched_key(run, follower))
            logger.exception('[chain] %s non lancée après %s', follower, name)
            continue
        launched.append(follower)
    if launched:
        logger.info('[chain] %s finie → %s', name, ', '.join(launched))
    return launched


def _step_of(request):
    """`(entrée, passage)` de la tâche, ou `(None, None)` : elle n'est pas une étape du planning."""
    name = request.get(ENTRY_HEADER)
    if not name or not is_step(_beat().get(name)):
        return None, None
    return name, request.get(RUN_HEADER) or request.get('id')


def step_started(request) -> None:
    import os

    from wama.common.utils.process_control import process_identity
    name, run = _step_of(request)
    if name:
        _note(name, run=run, since=_now().isoformat(), task=request.get('id'), ended=None,
              process=process_identity(os.getpid()) or '')


def shortfall(state, result) -> str:
    """Ce qui MANQUE à une étape finie, '' si elle est complète : son échec, ou ce qu'elle en dit
    elle-même (`success: False`, un miroir qui n'a pas tout copié)."""
    if state != 'SUCCESS':
        return str(result or state)[:300]
    if isinstance(result, dict) and result.get('success') is False:
        return ' ; '.join(str(e) for e in (result.get('errors') or [])[:3])[:300] or 'incomplète'
    return ''


def _outcome(state, result) -> dict:
    """Ce qu'une étape finie laisse à qui la refera : ce qui manque, et les arguments à ajouter
    (`redo` — la base déjà sauvegardée ici se recopie, elle ne se refait pas)."""
    return {'missing': shortfall(state, result),
            'redo': (result.get('redo') if isinstance(result, dict) else None) or {}}


def step_ended(request, state, result) -> None:
    """La fin d'une étape : sa durée s'apprend, la suite part. Un passage en échec ou incomplet
    (`shortfall`) n'apprend rien."""
    from django.core.cache import cache
    name, run = _step_of(request)
    if not name or state == 'RETRY':
        return
    seen = cache.get(_state_key(name)) or {}
    # Un passage plus ancien, dépassé puis fini : la suite est partie, l'état est celui d'un autre.
    if seen.get('run') == run:
        outcome = _outcome(state, result)
        _note(name, ended=_now().isoformat(), **outcome)
        if not outcome['missing'] and seen.get('since'):
            from wama.model_manager.services.eta_estimator import record_run
            record_run(_learned_key(name), 1.0, 'item',
                       (_now() - datetime.fromisoformat(seen['since'])).total_seconds())
    if state != 'SUCCESS':
        logger.warning('[chain] %s en échec (%s) : la suite part quand même', name, state)
    launch_followers(name, run)


def _is_dead(state) -> bool:
    from wama.common.utils.process_control import is_task_on_dead_process, task_owner
    return is_task_on_dead_process(state['task'], task_owner(state['task']), state.get('process') or '')


def unproven(request, steps) -> dict:
    """`{étape: pourquoi}` pour celles de `steps` dont rien ne PROUVE qu'elles ont abouti dans le passage qui a
    lancé cette tâche : en échec, incomplète, interrompue, encore en cours, ou sans trace (état oublié, WAMA
    arrêté entre-temps). Vide pour une tâche que le planning n'a pas lancée. Ce qui efface pour de bon
    s'appuie sur elle, jamais sur l'absence d'un échec."""
    from django.core.cache import cache
    name, run = _step_of(request)
    found = {}
    for step in [s for s in steps if s in _beat()] if name else ():
        state = cache.get(_state_key(step)) or {}
        lack = ('sans trace dans ce passage' if state.get('run') != run else
                state.get('missing') if state.get('ended') else
                'interrompue' if _is_dead(state) else 'encore en cours')
        if lack:
            found[step] = lack
    return found


def incomplete_before(name) -> dict:
    """`{étape: ce qui lui manque}` pour les étapes de CE passage qui précèdent `name`. Une étape encore
    en cours, laissée derrière par son plafond, n'y est pas : elle travaille toujours."""
    from django.core.cache import cache
    run = (cache.get(_state_key(name)) or {}).get('run')
    found = {}
    for step in chain_of(name)[:-1]:
        state = cache.get(_state_key(step)) or {}
        if not run or state.get('run') != run:
            continue
        lack = state.get('missing') if state.get('ended') else _is_dead(state) and 'interrompue'
        if lack:
            found[step] = lack
    return found


def _redo(step) -> str:
    """Refait l'étape dans ce processus, sans son nom : elle n'enchaîne rien. Rend ce qui manque encore."""
    from celery import current_app
    from django.core.cache import cache
    entry = _beat()[step]
    kwargs = {**(entry.get('kwargs') or {}), **((cache.get(_state_key(step)) or {}).get('redo') or {})}
    done = current_app.tasks[entry['task']].apply(args=entry.get('args'), kwargs=kwargs, throw=False)
    return _note(step, ended=_now().isoformat(), **_outcome(done.state, done.result))['missing']


def redo_incomplete(name) -> dict:
    """Refait les étapes incomplètes qui précèdent `name`, par tours espacés (`retry_rounds`). Rend
    `{'success', 'redone': [étapes rattrapées], 'missing': {étape: ce qui manque encore}, 'rounds'}`."""
    from wama.common.utils.network_retry import retry_rounds
    lacking = incomplete_before(name)

    def attempt(step):
        lacking[step] = _redo(step)
    out = retry_rounds(list(lacking), attempt, lacking.get, label=name, retry_if=bool)
    return {'success': not out['failed'], 'redone': out['recovered'], 'missing': out['failed'],
            'rounds': out['rounds']}


def resume() -> list:
    """Le filet : fait partir la suite d'une étape finie sans l'avoir lancée, morte avec son
    processus, ou plus longue que son plafond."""
    from django.core.cache import cache

    launched = []
    # Les états lus d'abord : une étape que ce passage vient de lancer n'est pas jugée par lui.
    states = {name: cache.get(_state_key(name)) for name, entry in _beat().items()
              if is_step(entry) and followers(name)}
    for name, state in states.items():
        if not state:
            continue
        waited = _now() - datetime.fromisoformat(state['since'])
        if not state.get('ended'):
            dead = _is_dead(state)
            if not dead and waited < timedelta(minutes=ceiling_minutes(name)):
                continue
        sent = launch_followers(name, state['run'])
        if sent:
            logger.warning('[chain] %s %s : la suite est partie sans elle', name,
                           'finie sans relais' if state.get('ended') else
                           'interrompue' if dead else f'dépasse {ceiling_minutes(name)} min')
        launched += sent
    return launched


def standing(name, belongs=None) -> str:
    """Où en est le passage qui mène à `name` : 'running' (une étape avant elle n'a pas rendu la
    main), 'done' (son tour est venu), '' (aucun passage récent : seule la prévision renseigne).
    `belongs(départ)` : le passage est-il celui qu'on demande ? L'état vit `STATE_S`, plus longtemps
    que sa nuit : celui de la veille ne dit rien de la suivante."""
    from django.core.cache import cache
    root = cache.get(_state_key(chain_of(name)[0])) if in_chain(name) else None
    if not root or (belongs and not belongs(datetime.fromisoformat(root['since']))):
        return ''
    return 'done' if cache.get(_launched_key(root['run'], name)) else 'running'
