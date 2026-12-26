"""Un numéro de piste par caméra (`track_id`) ne désigne un véhicule que le temps d'un PASSAGE.

Le suivi par caméra repart à 1 au début de chaque fenêtre analysée (`tasks.py`, « persist=False ») :
voulu, aucun objet ne survit d'un carrefour au suivant. Mais le même numéro désigne alors un AUTRE
véhicule plus loin dans la vidéo, sur les quatre caméras. Mesuré le 2026-12-26 sur `4da52df3` : la piste 1
de la caméra avant couvre 90 passages sur 8 000 s. Un lecteur qui regroupe par numéro sur toute la session
mélange donc des véhicules : un « événement de voie » durait 7 235 s, et le TTC par caméra d'un véhicule
partait de la distance du précédent.

Le détecteur oublie une piste perdue après 2,5 s et ne rend jamais son numéro dans une même fenêtre :
un numéro revu après plus de `REUSE_GAP_S` est un autre véhicule. C'est la tolérance du verrou de chaîne du
tracking 360° (4 s), et celle que « Dimensions des objets » appliquait déjà pour elle seule (2026-12-18).

⚠ `artifact_filter.detect_static_artifacts` garde VOLONTAIREMENT le numéro : voir sa docstring.
"""
from __future__ import annotations

#: Trou (s) au-delà duquel un même `track_id` local désigne un AUTRE objet.
REUSE_GAP_S = 4.0


class LocalTracks:
    """Rend la clé d'objet d'une observation : `(track_id, première apparition)`.

    Une instance par caméra, observations dans l'ordre du temps. `at` et `gap` partagent leur unité
    (secondes, ou images). `split=False` (⚑ `split_reused_track_ids` éteinte) : un numéro, un objet,
    sur toute la session — le comportement d'avant le 2026-12-26."""

    def __init__(self, gap=REUSE_GAP_S, *, split=True):
        self._gap, self._split = gap, split
        self._open = {}   # track_id -> [première apparition, dernière]

    def key(self, track_id, at):
        seen = self._open.get(track_id)
        if seen is None or (self._split and at - seen[1] > self._gap):
            seen = self._open[track_id] = [at, at]
        seen[1] = at
        return track_id, seen[0]
