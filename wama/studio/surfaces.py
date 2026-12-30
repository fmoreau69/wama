"""Briques d'interface du Studio — DÉCLARÉES au registre commun (`common/surfaces.py`).

`studio_canvas` (2026-12-08, décision de Fabien : « tout doit être déclaré ») : le canevas où l'on
compose un pipeline — sa touche, lue par le clavier commun, se dit dans l'aide de la page. Une
brique de page qui a SA page (`found_by`) : elle n'y croise pas les briques des pages d'application
(`utils/volet.page_groups`).
"""
from wama.common.surfaces import Shortcut, UIBrick, register_brick

register_brick(UIBrick(
    key='studio_canvas', name='Canevas du Studio',
    description="Le canevas où se compose un pipeline : des nœuds posés depuis le catalogue, reliés "
                "port à port. Sa page à elle.",
    mount='studio/index.html', found_by='#studioCanvas', routes=('studio:index',),
    shortcuts=(Shortcut(('Escape',), 'abandonner le lien en cours (même en saisie)', 'page',
                        handled_by='studio/js/wama-studio.js'),)))
