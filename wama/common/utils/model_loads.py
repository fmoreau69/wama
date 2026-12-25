"""
Ce qu'un CHARGEMENT de modèle doit apprendre — décision de Fabien du 2026-12-22 : la durée max d'un
traitement est « calculée et non fixe, proportionnelle à l'ETA et hors temps de chargement du modèle ».

Deux sortes d'auditeurs, une seule brique :
  • les HORLOGES — le garde-temps d'une étape (`task_skeleton._time_guard`), une par processus de
    worker, rattachée au FIL qui la pose. Un chargement fait ICI, dans ce fil, la SUSPEND pendant
    qu'il se fait (`loading()`, posé par l'enveloppe commune des backends — `backends/base._wrap_load`
    / `_wrap_unload` — et par `backends/base.weights_loading` pour un chargement fait PENDANT le
    travail) : le chargement se juge alors sur SA durée apprise, pas sur celle du travail. Un
    chargement fait AILLEURS (Ollama, un service, un autre fil) ne se sait qu'une fois fini : il
    RECULE l'échéance de sa durée (`note`). Un déchargement fait par un AUTRE fil (l'écoute des
    libérations du gouverneur) ne suspend donc plus l'étape d'à côté (2026-12-23).
  • les FENÊTRES — une durée de ce processus (une requête d'un service, un travail d'environnement,
    une étape du squelette) qui doit savoir combien de chargement elle a VÉCU (`window()`). Chaque
    chargement noté lui crédite la part de son intervalle qui tombe dans la fenêtre : la requête qui
    a chargé, ET celle qui attendait derrière le verrou du même chargement (2026-12-23 — un compteur
    par contexte ne créditait que la première, et la seconde pouvait être arrêtée vivante). L'erreur
    qui reste : une durée du processus SANS LIEN avec un chargement fait en même temps par un autre
    fil en est créditée aussi — indulgente pour la durée max (une tâche morte se voit au plus une
    durée de chargement plus tard), et rare (un chargement concurrent dans le même processus).

Importable sans Django : le service de voix et celui des vecteurs n'en ont pas. Le plancher sous lequel
une durée n'est pas un chargement est celui de l'estimateur (`eta_estimator.COLD_LOAD_FLOOR_S`).
"""
from __future__ import annotations

import logging
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar

logger = logging.getLogger(__name__)

#: L'en-tête par lequel un service du squelette commun dit les secondes de chargement de modèle
#: VÉCUES par SA réponse (`service_app`) ; l'appel commun les relaie dans le worker (`service_calls`).
LOAD_HEADER = 'X-WAMA-Model-Load-Seconds'

#: Les horloges de ce processus, `(horloge, fil qui l'a posée)` : `pause()`,
#: `resume(secondes, aborted)`, `extend(secondes)`.
_CLOCKS: list = []
#: Les fenêtres ouvertes dans ce processus (`window`).
_WINDOWS: list = []
_LOCK = threading.Lock()
#: La profondeur de `loading()` dans le fil courant : seul le plus EXTÉRIEUR suspend et compte.
_DEPTH: ContextVar[int] = ContextVar('wama_model_load_depth', default=0)


def _now() -> float:
    """L'horloge des intervalles (monotone, de ce processus) — lue à l'appel : un test la remplace."""
    return time.monotonic()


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


def _clocks(*, here: bool | None = None) -> list:
    """Les horloges de ce processus — toutes, celles de CE fil (`here=True`) ou des autres."""
    me = threading.get_ident()
    with _LOCK:
        pairs = list(_CLOCKS)
    return [guard for guard, owner in pairs if here is None or (owner == me) == here]


class Window:
    """Une durée de ce processus, ouverte à `started` (horloge monotone) : `seconds`, le chargement
    vécu pendant elle ; `on_load(secondes)`, appelé à chaque part créditée."""

    def __init__(self, on_load=None):
        self.started = _now()
        self.seconds = 0.0
        self.on_load = on_load

    def credit(self, start: float, end: float) -> None:
        part = end - max(start, self.started)
        if part <= 0:
            return
        with _LOCK:                    # crédité depuis plusieurs fils
            self.seconds += part
        if self.on_load is not None:
            try:
                self.on_load(part)
            except Exception:
                logger.debug('Chargement de %.1f s non relayé', part, exc_info=True)


def note(seconds, *, paused: bool = False) -> None:
    """Un modèle a fini de se charger (ou de se décharger), en `seconds` : chaque fenêtre ouverte
    reçoit la part qui tombe pendant elle ; les horloges en reculent l'échéance — sauf celles de CE
    fil quand elles étaient suspendues pendant ce chargement (`paused`, un chargement fait ici, dans
    `loading()`). Sous le plancher de l'estimateur, ce n'est pas un chargement. Ne lève jamais — sauf
    l'arrêt d'une étape (`TaskTimeLimitExceeded`, qui n'est pas une `Exception`)."""
    if not is_load(seconds):
        return
    seconds = float(seconds)
    end = _now()
    with _LOCK:
        windows = list(_WINDOWS)
    for window in windows:
        window.credit(end - seconds, end)
    for guard in _clocks(here=False if paused else None):
        guard.extend(seconds)


def waited(seconds) -> None:
    """L'étape de CE fil a attendu `seconds` une place de calcul (`resource_governor.cpu_place`) : ce
    n'est ni du travail ni un chargement — l'échéance recule d'autant, aucune fenêtre n'est créditée."""
    for guard in _clocks(here=True):
        guard.extend(float(seconds))


@contextmanager
def window(on_load=None):
    """Pendant le bloc, la fenêtre rendue compte le chargement vécu (`Window.seconds`)."""
    opened = Window(on_load)
    with _LOCK:
        _WINDOWS.append(opened)
    try:
        yield opened
    finally:
        with _LOCK:
            if opened in _WINDOWS:
                _WINDOWS.remove(opened)


@contextmanager
def clock(guard):
    """Pendant le bloc, `guard` est une horloge de ce processus, rattachée au fil courant (le
    garde-temps d'un lancement)."""
    pair = (guard, threading.get_ident())
    with _LOCK:
        _CLOCKS.append(pair)
    try:
        yield guard
    finally:
        with _LOCK:
            if pair in _CLOCKS:
                _CLOCKS.remove(pair)


@contextmanager
def loading(counted: bool = False):
    """Un modèle se charge (ou se décharge) ICI pendant le bloc : les horloges de CE fil sont
    suspendues, et reprennent où elles en étaient. Un arrêt tombé pendant le chargement ne les
    réarme pas. Le bloc rend `True` s'il est le plus EXTÉRIEUR : imbriqué dans un autre `loading()`,
    il ne fait rien (rend `False`) — seul le plus extérieur suspend et compte.

    `counted` : le bloc NOTE lui-même sa durée à la fin (`note(..., paused=True)`) — pour un
    processus sans Django. Un BACKEND passe par `backends/base.weights_loading`, qui note ET apprend
    le chargement sous les clés du modèle (une seule mesure, `eta_estimator`)."""
    depth = _DEPTH.get()
    token = _DEPTH.set(depth + 1)
    if depth:
        try:
            yield False
        finally:
            _DEPTH.reset(token)
        return
    clocks = _clocks(here=True)
    for guard in clocks:
        guard.pause()
    started = _now()
    aborted = False
    try:
        yield True
    except BaseException as exc:
        # L'ARRÊT de l'étape (ou une interruption) : rien à réarmer. Un chargement en ÉCHEC, lui,
        # rend la main à un appelant qui peut se replier — l'horloge reprend.
        aborted = not isinstance(exc, Exception)
        raise
    finally:
        _DEPTH.reset(token)
        elapsed = _now() - started
        for guard in clocks:
            guard.resume(elapsed, aborted)
        if counted and not aborted:
            note(elapsed, paused=True)
