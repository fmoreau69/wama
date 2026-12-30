"""
Contrat de la tâche `place-reconstruction` — des PHOTOS d'un lieu → ce lieu en 3D, à l'échelle (GLB, en mètres).

Écrit le 2026-12-30 (`ROADMAP §17ter.1`, marche ⑥) avec son premier moteur, MapAnything : c'est lui que
`backend_inventory.TASK_CONTRACTS` désigne au rôle `backend`, et lui qui borne la résolution (LIANT). La fonction
`studio.photos_to_place` le consomme.

Ce qui la sépare d'`image-to-3d`, et que tout moteur de cette tâche doit tenir :
  • rien n'est INVENTÉ : ce qu'aucune photo ne montre reste un trou. Un objet « plausible » est l'autre tâche ;
  • l'unité est le MÈTRE, estimée par le modèle : un ordre de grandeur pour composer une scène, pas un relevé (la même pièce
    est sortie 15 à 30 % trop grande). Un moteur qui
    ne sait pas l'échelle n'est pas de cette tâche ;
  • le lieu est d'APLOMB : haut vers +Y, son point bas à zéro, l'appareil de la première photo tourné vers -Z ;
  • toutes les photos données sont lues, ou le moteur REFUSE (`MOST_VIEWS`, `views`).
"""
from abc import abstractmethod
from typing import Callable, Dict, List, Optional

from .base import BaseModelBackend
from .image_to_3d_base import SeveralViews


class PlaceReconstructionBackend(SeveralViews, BaseModelBackend):
    """Reconstruit un lieu depuis ses photos — un modèle `place-reconstruction` du catalogue."""

    #: Le format que la méthode de travail écrit.
    OUTPUT_FORMAT = 'glb'
    #: Mesuré le 2026-12-30 sur une pièce filmée dont la trajectoire réelle est connue : 24 images placent l'appareil à 42 cm
    #: près, 60 à 24 cm ; au-delà (80, 100, 140) plus rien ne se gagne.
    MOST_VIEWS = 60
    #: Un moteur proposé qui ignorerait les autres photos ne se valide pas (`contract_must_read`).
    MUST_READ = {'reconstruct_place': ('other_views',)}

    def process(self, **kwargs):
        """Point d'entrée générique (contrat commun) → délègue à `reconstruct_place()`."""
        return self.reconstruct_place(**kwargs)

    @abstractmethod
    def reconstruct_place(
        self,
        work_image: str,
        output_path: str,
        other_views: Optional[List[str]] = None,
        progress_callback: Optional[Callable[[int], None]] = None,
    ) -> Dict:
        """Écrit le lieu (GLB, un maillage coloré, en mètres) dans `output_path`.

        `work_image`        : la première photo — son appareil donne l'avant du lieu ;
        `other_views`       : les autres photos du MÊME lieu, à lire par `self.views(…)`, qui refuse le surplus ;
        `progress_callback` : reçoit un pourcentage (0-100).

        Rend `{'path', 'employed', 'size'}` — `size` : largeur, hauteur et profondeur du lieu, en mètres."""
