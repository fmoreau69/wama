"""
UNE écriture à la fois d'une entrée de cache qu'on RELIT puis RÉÉCRIT entière.

Une entrée de cache partagée par plusieurs écrivains (workers, tours d'une discussion) que chacun
relit avant de la réécrire se perd dès que deux écritures se croisent : le second écrivain repart
de l'état d'avant le premier et l'efface. `one_writer` les range.

La règle, écrite deux fois avant d'être ici (2026-12-26 — `task_skeleton.change_launch`, la
mémoire d'un lancement, 2026-12-13 ; `conversation_store`, les marques des tours d'une discussion,
2026-12-25) :

- l'attente est BORNÉE : un verrou qui ne vient pas (Redis bloqué, verrou orphelin) n'arrête
  jamais l'appelant — l'écriture se fait alors sans lui, et le journal le DIT ;
- le verrou a une durée : son détenteur mort, il s'éteint de lui-même ;
- il ne se retire que par CELUI qui le tient (un jeton) : expiré puis repris par un autre, il
  n'est plus le nôtre.

Ce n'est pas un « une seule fois » (`cache.add` d'un drapeau : un seul processus fait le geste, les
autres y renoncent) : ici tout le monde écrit, l'un après l'autre.
"""
from __future__ import annotations

import logging
import time
import uuid
from contextlib import contextmanager

from django.core.cache import cache

logger = logging.getLogger(__name__)

#: Durée du verrou (son détenteur mort, il s'éteint), attente au plus, pas entre deux essais.
HOLD_S = 5
WAIT_S = 1.0
STEP_S = 0.01


@contextmanager
def one_writer(key: str, *, lock: str = '', wait_s: float = WAIT_S, hold_s: float = HOLD_S,
               what: str = ''):
    """Le temps du bloc, l'appelant est le seul à modifier l'entrée `key` — rend True s'il tient le
    verrou, False s'il écrit sans lui (attente dépassée : dit au journal, avec `what`, ce qui est
    écrit). `lock` : la clé du verrou, par défaut `<key>:writer`."""
    lock, token = lock or f'{key}:writer', uuid.uuid4().hex
    deadline = time.monotonic() + wait_s
    held = bool(cache.add(lock, token, hold_s))
    while not held and time.monotonic() < deadline:
        time.sleep(STEP_S)
        held = bool(cache.add(lock, token, hold_s))
    if not held:
        logger.warning("[cache] %s : écrit sans verrou", what or key)
    try:
        yield held
    finally:
        if held and cache.get(lock) == token:
            cache.delete(lock)
