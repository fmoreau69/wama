"""
Mémoire d'UNE PAGE : une lecture répétée à l'identique pendant une requête GET n'est faite qu'une fois.

POURQUOI (2026-12-25, Fabien : « la durée de chargement d'une page est un peu longue »). Une file se
rend card par card, et chaque card repose les mêmes questions au catalogue : « un modèle de cette tâche
est-il installé ? », « que sait faire ce modèle ? », « combien de temps prend-il ? ». Mesuré sur la page
du composer d'un compte réel : 548 fois la première, 418 la deuxième, 575 la troisième, pour quelques
dizaines de réponses distinctes.

CE QUE C'EST. `@memo_per_page` se pose sur le LECTEUR, à son domicile : aucun appelant ne change, et un
lecteur ne garde rien hors d'une page — une tâche Celery, une commande, un POST relisent la base à chaque
appel, comme avant. La mémoire naît et meurt avec la requête (`RequestMemoMiddleware`) : rien à
invalider, rien de partagé entre deux requêtes ni entre deux comptes.

CE QUE CE N'EST PAS. Un cache. Une lecture qui doit voir ce que la MÊME requête vient d'écrire ne se
décore pas ; c'est pourquoi seules les requêtes qui n'écrivent pas (GET, HEAD) en ouvrent une.
"""
from __future__ import annotations

import functools
import os
from contextlib import contextmanager
from contextvars import ContextVar

#: Les réponses déjà lues pour la page en cours — None hors d'une page.
_answers: ContextVar = ContextVar('wama_page_answers', default=None)


@contextmanager
def page_memo():
    """Ouvre la mémoire d'une page ; une page dans la page garde la première."""
    if _answers.get() is not None:
        yield
        return
    token = _answers.set({})
    try:
        yield
    finally:
        _answers.reset(token)


def memo_per_page(read):
    """La réponse de `read`, gardée le temps de la page pour les mêmes arguments. Une exception ne se
    garde pas. ⚠ Le MÊME objet est rendu à chaque appel : `read` rend une valeur qu'on ne modifie pas."""
    @functools.wraps(read)
    def reader(*args, **kwargs):
        answers = _answers.get()
        if answers is None:
            return read(*args, **kwargs)
        asked = (read, args, tuple(sorted(kwargs.items())))
        if asked not in answers:
            answers[asked] = read(*args, **kwargs)
        return answers[asked]
    return reader


def file_exists(path, check=os.path.exists) -> bool:
    """Le fichier `path` est-il sur le disque ? Une file le demande plusieurs fois par card (sa sortie, son
    menu, son étape), et chaque réponse traverse `/mnt/d` en 3 ms : pendant une page, un fichier VU n'est pas
    redemandé. Une absence, elle, se redemande toujours — la page peut être en train de l'écrire.
    `check` : `os.path.isfile` pour refuser un dossier."""
    answers = _answers.get()
    asked = (check, os.fspath(path))
    if answers is not None and asked in answers:
        return True
    found = check(path)
    if found and answers is not None:
        answers[asked] = True
    return found
