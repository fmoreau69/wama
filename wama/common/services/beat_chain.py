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
  3. chaque passage réussi APPREND sa durée, par la moyenne mobile des ETA (`eta_estimator`). Elle ne
     sert qu'à PRÉVOIR (calendrier, plan des nuits) ; le départ réel, lui, suit la fin réelle.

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


class after(schedule):
    """Le planning d'une étape qui part à la fin de l'entrée `entry`. `every` : elle a AUSSI un
    battement, en secondes (les tests automatiques, qui attendent leur plage et le calme)."""

    def __init__(self, entry, every=None):
        self.entry, self.every = entry, every
        super().__init__(run_every=every or 24 * 3600)

    def is_due(self, last_run_at):
        return super().is_due(last_run_at) if self.every else schedstate(False, 3600.0)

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


def step_ended(request, state, result) -> None:
    """La fin d'une étape : sa durée s'apprend, la suite part. Un passage en échec, ou qui se dit
    incomplet (`success: False`, un miroir qui n'a pas tout copié), n'apprend rien."""
    from django.core.cache import cache
    name, run = _step_of(request)
    if not name or state == 'RETRY':
        return
    seen = cache.get(_state_key(name)) or {}
    # Un passage plus ancien, dépassé puis fini : la suite est partie, l'état est celui d'un autre.
    if seen.get('run') == run:
        _note(name, ended=_now().isoformat())
        incomplete = isinstance(result, dict) and result.get('success') is False
        if state == 'SUCCESS' and not incomplete and seen.get('since'):
            from wama.model_manager.services.eta_estimator import record_run
            record_run(_learned_key(name), 1.0, 'item',
                       (_now() - datetime.fromisoformat(seen['since'])).total_seconds())
    if state != 'SUCCESS':
        logger.warning('[chain] %s en échec (%s) : la suite part quand même', name, state)
    launch_followers(name, run)


def resume() -> list:
    """Le filet : fait partir la suite d'une étape finie sans l'avoir lancée, morte avec son
    processus, ou plus longue que son plafond."""
    from django.core.cache import cache

    from wama.common.utils.process_control import is_task_on_dead_process, task_owner
    launched = []
    # Les états lus d'abord : une étape que ce passage vient de lancer n'est pas jugée par lui.
    states = {name: cache.get(_state_key(name)) for name, entry in _beat().items()
              if is_step(entry) and followers(name)}
    for name, state in states.items():
        if not state:
            continue
        waited = _now() - datetime.fromisoformat(state['since'])
        if not state.get('ended'):
            dead = is_task_on_dead_process(state['task'], task_owner(state['task']),
                                           state.get('process') or '')
            if not dead and waited < timedelta(minutes=ceiling_minutes(name)):
                continue
        sent = launch_followers(name, state['run'])
        if sent:
            logger.warning('[chain] %s %s : la suite est partie sans elle', name,
                           'finie sans relais' if state.get('ended') else
                           'interrompue' if dead else f'dépasse {ceiling_minutes(name)} min')
        launched += sent
    return launched


def standing(name) -> str:
    """Où en est le passage qui mène à `name` : 'running' (une étape avant elle n'a pas rendu la
    main), 'done' (son tour est venu), '' (aucun passage récent : seule la prévision renseigne)."""
    from django.core.cache import cache
    root = cache.get(_state_key(chain_of(name)[0])) if in_chain(name) else None
    if not root:
        return ''
    return 'done' if cache.get(_launched_key(root['run'], name)) else 'running'
