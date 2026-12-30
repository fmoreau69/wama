"""Briques d'interface du cam_analyzer — DÉCLARÉES au registre commun (`common/surfaces.py`).

`cam_analyzer_player` (2026-12-08, décision de Fabien : « tout doit être déclaré ») : le lecteur
synchronisé des caméras de la page d'analyse — ses touches, lues par le clavier commun
(`WamaKeys.action`), se disent dans l'aide de la page et se règlent par compte comme celles de
toute brique. Une brique de page qui a SA page (`found_by`) : elle n'y croise pas les briques des
pages d'application (`utils/volet.page_groups`).

Ses COUCHES de surcouche (2026-12-19, `common/utils/overlay_layers.py`) : les communes qu'il dessine
(boîtes, libellés, confiance, n° de piste par caméra) et les siennes — ce que la chaîne ajoute à
une détection —, au choix du compte comme sur toute surcouche, sur les vidéos ET sur la bulle de la
vue de dessus. Depuis le 2026-12-26, les « Contours » y sont les formes segmentées que la page
dessinait déjà sans choix possible : marquages au sol (SAM3) et aire roulable. Les contours gardés
des objets (`object_contours`) ne sont pas encore servis à la page.
"""
from wama.common.surfaces import Shortcut, UIBrick, register_brick
from wama.common.utils.overlay_layers import OverlayLayer, register_layers

PLAYER_SCRIPT = 'cam_analyzer/js/index.js'

#: Ce que la chaîne du cam_analyzer ajoute à une détection, chacune avec le champ qui la porte.
CAM_LAYERS = (
    OverlayLayer('global_id', 'N° global (360°)', 'fa-link',
                 "Le numéro unifié d'un objet suivi d'une caméra à l'autre (G·N).",
                 needs=('global_track_id',)),
    OverlayLayer('parked', 'Garé', 'fa-square-parking', "Le repère 🅿 d'un objet resté immobile.",
                 needs=('global_track_id',)),
    OverlayLayer('shuttle_lane', 'Dans la voie de la navette', 'fa-bus',
                 "Le repère 🚌 d'un objet dans la voie de la navette.", needs=('in_shuttle_lane',)),
    OverlayLayer('distance', 'Distance', 'fa-ruler-horizontal', "La distance de l'objet à la navette.",
                 needs=('distance_m',), group='measure'),
    OverlayLayer('rel_speed', 'Vitesse relative', 'fa-gauge',
                 "La vitesse de rapprochement (↑) ou d'éloignement (↓) par rapport à la navette.",
                 needs=('relative_speed_kmh',), group='measure'),
    OverlayLayer('ttc', 'TTC', 'fa-stopwatch', 'Le temps avant collision au rythme actuel.',
                 needs=('ttc_s',), group='measure'),
    # Sur la carte, pas sur une détection (2026-12-19) : la pose de la navette, pour séparer
    # l'erreur d'une caméra de celle du GPS. Montrée seulement quand le recalage par la voie est
    # calculé (passe `lane_map_recalage`).
    OverlayLayer('gps_error', 'Erreur GPS', 'fa-satellite-dish',
                 "Sur la carte : le point GPS brut, la position que lui donne le recalage par la voie, "
                 "et l'écart entre les deux (« interpolé » loin d'une voie reconnue).",
                 default=False, group='view'),
)
register_layers(*CAM_LAYERS)

register_brick(UIBrick(
    key='cam_analyzer_player', name='Lecteur des caméras',
    description="Les vidéos des caméras d'un trajet, lues ensemble à la même heure, avec la vue "
                "de dessus et la mini-carte : lecture, image par image, lecture arrière et "
                "shuttle J/K/L (la pièce commune `WamaShuttle`). Sa page à elle ; ses touches ne "
                "valent que quand les commandes de lecture sont affichées.",
    mount='cam_analyzer/index.html', found_by='#playbackControls', routes=('wama_lab:cam_analyzer:index',),
    layers=('boxes', 'contours', 'labels', 'confidence', 'track', *(layer.key for layer in CAM_LAYERS)),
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
