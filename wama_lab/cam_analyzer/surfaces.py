"""Briques d'interface du cam_analyzer — DÉCLARÉES au registre commun (`common/surfaces.py`).

`cam_analyzer_player` (2026-12-08, décision de Fabien : « tout doit être déclaré ») : le lecteur
synchronisé des caméras de la page d'analyse — ses touches, lues par le clavier commun
(`WamaKeys.action`), se disent dans l'aide de la page et se règlent par compte comme celles de
toute brique. Une brique de page qui a SA page (`found_by`) : elle n'y croise pas les briques des
pages d'application (`utils/volet.page_groups`).
"""
from wama.common.surfaces import Shortcut, UIBrick, register_brick

PLAYER_SCRIPT = 'cam_analyzer/js/index.js'

register_brick(UIBrick(
    key='cam_analyzer_player', name='Lecteur des caméras',
    description="Les vidéos des caméras d'un trajet, lues ensemble à la même heure, avec la vue "
                "de dessus et la mini-carte : lecture, image par image, lecture arrière et "
                "shuttle J/K/L (la pièce commune `WamaShuttle`). Sa page à elle ; ses touches ne "
                "valent que quand les commandes de lecture sont affichées.",
    mount='cam_analyzer/index.html', found_by='#playbackControls',
    shortcuts=(Shortcut(('Space',), 'lecture / pause', 'page',
                        handled_by=PLAYER_SCRIPT, names=('toggle',)),
               Shortcut(('ArrowLeft', 'ArrowRight'), 'image précédente / suivante', 'page',
                        handled_by=PLAYER_SCRIPT, names=('frame_back', 'frame_forward')),
               Shortcut(('Shift+ArrowLeft', 'Shift+ArrowRight'), '10 images en arrière / en avant',
                        'page', handled_by=PLAYER_SCRIPT, names=('frames_back', 'frames_forward')),
               Shortcut(('KeyR',), 'lecture arrière (bascule)', 'page',
                        handled_by=PLAYER_SCRIPT, names=('toggle_reverse',)),
               Shortcut(('KeyJ', 'KeyK', 'KeyL'), 'shuttle : arrière / arrêt / avant, cran par cran',
                        'page', handled_by=PLAYER_SCRIPT, names=('reverse', 'stop', 'forward')))))
