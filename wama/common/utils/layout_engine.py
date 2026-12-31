"""Le moteur d'agencement joué côté SERVEUR (2026-12-23, `WAMA_VOLETS §3-ter`, accord de Fabien du
2026-12-22 : les gestes de la disposition donnés à l'assistant).

L'assistant dispose la page d'un compte sans l'ouvrir. Les gestes sont écrits UNE fois, dans
l'interface d'agencement de la page (`wama-layout.js`) ; ce module les exécute sous V8 avec un moteur
sans écran (`wama-layout-headless.js`, sur le moteur de places de gridstack), comme
`midi_render.abc_to_midi` exécute le lecteur MIDI de la page. Rien n'est réécrit en Python : une règle
de geste changée dans la page change ici. Rien n'est GARDÉ ici non plus : `volet.arrange_brick`
valide et écrit.
"""
from __future__ import annotations

import json
from pathlib import Path

#: Les scripts joués, dans l'ordre : les places (gridstack), l'interface, le moteur sans écran.
SCRIPTS = ('vendors/gridstack-13.3.0/gridstack-all.js', 'common/js/wama-layout.js',
           'common/js/wama-layout-headless.js')
#: Les gestes du contrat (`WamaLayout.CONTRACT`) qui se jouent sans la page. Les autres ont déjà leur
#: outil (retirer, poser : `volet.remove_brick`, `add_brick`), ou demandent un navigateur (une fenêtre).
GESTURES = ('move', 'insert', 'nest', 'unnest', 'shift', 'superpose', 'showTab', 'leaveTab',
            'reorderTab', 'pin', 'resize', 'collapse', 'expand', 'rename', 'setOpacity', 'orderSections')
#: Le temps laissé à V8 (s) : un geste se joue en millisecondes, charger gridstack en une demi-seconde.
TIMEOUT_S = 20


def play(slots: list, layout: dict, gesture: str = '', brick=None, how: dict | None = None) -> dict:
    """Joue `gesture` sur `brick` (un emplacement, ou la liste de ceux d'une sous-composition) dans la
    disposition `layout` (la forme de `surfaces.clean_layout`) d'une page dont `slots` sont les
    emplacements (`to_dict()`). Sans geste, lit seulement. Rend `{done, layout, said, collapsed}` :
    a-t-il eu lieu, la disposition à garder, ce qu'elle montre par endroit (`{centre, panel, bord…}`), et
    les briques repliées à leur titre."""
    from django.contrib.staticfiles import finders
    from py_mini_racer import MiniRacer

    from wama.common.surfaces import DOCK_EDGES, GRID_COLUMNS, MAX_LAYOUT_ROWS
    options = {'slots': slots, 'layout': layout, 'columns': GRID_COLUMNS, 'maxRows': MAX_LAYOUT_ROWS,
               'dockEdges': list(DOCK_EDGES)}
    with MiniRacer() as v8:
        v8.eval('var window = globalThis, self = globalThis;')
        for path in SCRIPTS:
            v8.eval(Path(finders.find(path)).read_text(encoding='utf-8'))
        return json.loads(v8.eval(
            '(function (options, gesture, brick, how) {'
            ' var engine = window.WamaLayoutHeadless.create(options);'
            ' var done = !gesture || !!engine.play(gesture, brick, how);'
            ' return JSON.stringify({ done: done, layout: engine.kept(gesture), said: engine.describe(),'
            ' collapsed: engine.bricks().filter(function (b) { return b.collapsed; }).map(function (b) { return b.id; }) });'
            f'}})({json.dumps(options)}, {json.dumps(gesture)}, {json.dumps(brick)}, {json.dumps(how or {})})',
            timeout_sec=TIMEOUT_S))
