"""
Ce qu'un CHARGEMENT de modèle doit apprendre — décision de Fabien du 2026-12-22 : la durée max d'un
traitement est « calculée et non fixe, proportionnelle à l'ETA et hors temps de chargement du modèle ».

Deux sortes d'auditeurs, une seule brique :
  • les HORLOGES — le garde-temps d'une étape (`task_skeleton._time_guard`), une par processus de
    worker. Un chargement fait ICI les SUSPEND pendant qu'il se fait (`loading()`, posé par
    l'enveloppe commune des backends, `backends/base._wrap_load` / `_wrap_unload`) : le chargement
    se juge alors sur SA durée apprise, pas sur celle du travail. Un chargement fait AILLEURS (Ollama,
    un service) ne se sait qu'une fois fini : il RECULE l'échéance de sa durée (`note`).
  • les COMPTEURS — ce qui relaie un chargement d'un processus à un autre : le travail d'un service
    d'environnement (`Job.load_s`, relu par `service_jobs.run_job`), et la réponse de tout service du
    squelette commun (`service_app`, en-tête `LOAD_HEADER`, relu par `service_calls.call_service`).
    Un compteur ne voit que les chargements de SON contexte (une requête, un travail) — `ContextVar`,
    que Starlette recopie dans le fil qui sert la requête.

Importable sans Django : le service de voix et celui des vecteurs n'en ont pas. Le plancher sous lequel
une durée n'est pas un chargement est celui de l'estimateur (`eta_estimator.COLD_LOAD_FLOOR_S`).
"""
from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from contextvars import ContextVar

logger = logging.getLogger(__name__)

#: L'en-tête par lequel un service du squelette commun dit les secondes de chargement de modèle
#: faites pour SA réponse (`service_app`) ; l'appel commun les relaie dans le worker (`service_calls`).
LOAD_HEADER = 'X-WAMA-Model-Load-Seconds'

#: Les horloges de ce processus : `pause()`, `resume(secondes, aborted)`, `extend(secondes)`.
_CLOCKS: list = []
#: Les compteurs du CONTEXTE courant (une requête, un travail), chacun `compteur(secondes)`.
_COUNTERS: ContextVar[tuple] = ContextVar('wama_model_load_counters', default=())


def _floor() -> float | None:
    try:
        from wama.model_manager.services.eta_estimator import COLD_LOAD_FLOOR_S
        return float(COLD_LOAD_FLOOR_S)
    except Exception:
        return None


def is_load(seconds) -> bool:
    """Une durée de `seconds` est-elle un chargement (au-dessus du plancher de l'estimateur) ?"""
    floor = _floor()
    try:
        return floor is not None and float(seconds or 0) >= floor
    except (TypeError, ValueError):
        return False


def note(seconds, *, paused: bool = False) -> None:
    """Un modèle s'est chargé en `seconds` : les compteurs du contexte le comptent ; les horloges en
    reculent l'échéance, sauf si elles étaient suspendues pendant ce chargement (`paused`, l'enveloppe
    des backends). Sous le plancher de l'estimateur, ce n'est pas un chargement. Ne lève jamais —
    sauf l'arrêt d'une étape (`TaskTimeLimitExceeded`, qui n'est pas une `Exception`)."""
    if not is_load(seconds):
        return
    seconds = float(seconds)
    for counter in _COUNTERS.get():
        try:
            counter(seconds)
        except Exception:
            logger.debug('Chargement de %.1f s non compté', seconds, exc_info=True)
    if not paused:
        for clock in list(_CLOCKS):
            clock.extend(seconds)


@contextmanager
def counting(counter):
    """Pendant le bloc, `counter(secondes)` reçoit chaque chargement de ce contexte."""
    token = _COUNTERS.set(_COUNTERS.get() + (counter,))
    try:
        yield
    finally:
        _COUNTERS.reset(token)


@contextmanager
def clock(guard):
    """Pendant le bloc, `guard` est une horloge de ce processus (le garde-temps d'un lancement)."""
    _CLOCKS.append(guard)
    try:
        yield guard
    finally:
        if guard in _CLOCKS:
            _CLOCKS.remove(guard)


@contextmanager
def loading():
    """Un modèle se charge (ou se décharge) ICI pendant le bloc : les horloges sont suspendues, et
    reprennent où elles en étaient. Un arrêt tombé pendant le chargement ne les réarme pas."""
    clocks = list(_CLOCKS)
    for guard in clocks:
        guard.pause()
    started = time.monotonic()
    aborted = False
    try:
        yield
    except BaseException as exc:
        # L'ARRÊT de l'étape (ou une interruption) : rien à réarmer. Un chargement en ÉCHEC, lui,
        # rend la main à un appelant qui peut se replier — l'horloge reprend.
        aborted = not isinstance(exc, Exception)
        raise
    finally:
        elapsed = time.monotonic() - started
        for guard in clocks:
            guard.resume(elapsed, aborted)
