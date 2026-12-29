"""Les lignes que le travail en cours LIT et ÉCRIT en base, relevées à la source.

Un outil de l'assistant rend un dictionnaire : rien n'y dit de quels éléments il vient. Les modèles partageables
(`models.TracedRow`) inscrivent ici chaque ligne chargée pendant un relevé, et seulement alors —
`services/protected_reading.py` y retrouve ce qui est protégé. Une lecture par `.values()` n'y passe pas."""
from contextlib import contextmanager
from contextvars import ContextVar

loaded_rows: ContextVar = ContextVar('wama_loaded_rows', default=None)
#: `[(ligne, née à l'instant ?)]` — les enregistrements faits par `save()`.
saved_rows: ContextVar = ContextVar('wama_saved_rows', default=None)


@contextmanager
def rows_loaded():
    """La liste des lignes chargées tant que dure le bloc."""
    rows: list = []
    token = loaded_rows.set(rows)
    try:
        yield rows
    finally:
        loaded_rows.reset(token)


@contextmanager
def rows_saved():
    """`[(ligne, née à l'instant ?)]` de ce qui s'enregistre tant que dure le bloc."""
    rows: list = []
    token = saved_rows.set(rows)
    try:
        yield rows
    finally:
        saved_rows.reset(token)
