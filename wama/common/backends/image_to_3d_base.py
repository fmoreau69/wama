"""
Contrat de la tâche `image-to-3d` — une ou plusieurs PHOTOS d'un même objet → l'objet 3D (GLB).

Écrit le 2026-12-27 (`ROADMAP §17ter.1`, marche ②), avant le deuxième moteur : c'est lui que
`backend_inventory.TASK_CONTRACTS` désigne au rôle `backend`, et lui qui borne la résolution (LIANT). Le
Modeler (son entrée « Photo de l'objet ») et la fonction `studio.image_to_3d` le consomment.

Ce que tout moteur de cette tâche doit tenir :
  • un MAILLAGE : des faces, donc de quoi poser une collision, imprimer, ranger en médiathèque. Un nuage de points ou
    des gaussiennes sont un autre résultat, et une autre tâche ;
  • plusieurs photos sont des VUES D'UN SEUL objet, jamais un lot. Un moteur dit combien il en lit (`MOST_VIEWS`) ;
    au-delà il REFUSE : une photo écartée en silence ferait croire qu'elle a servi ;
  • l'objet est DEBOUT, dans le repère d'un GLB : haut vers +Y, la face photographiée vers +Z, faces tournées vers
    l'extérieur. Un objet couché se pose mal partout ensuite (collision, impression, simulateur) ;
  • la forme est PLAUSIBLE, sa taille n'est pas mesurée : ce que la photo ne montre pas est inventé.
"""
from abc import abstractmethod
from typing import Callable, Dict, List, Optional

from .base import BaseModelBackend


class SeveralViews:
    """Un moteur qui lit une photo principale et d'autres vues du MÊME sujet — la règle commune des deux tâches qui en
    lisent (`image-to-3d`, `place-reconstruction`)."""

    #: Combien de photos du même sujet le moteur lit ensemble.
    MOST_VIEWS = 1

    def views(self, work_image: str, other_views: Optional[List[str]] = None) -> List[str]:
        """Les photos à lire, la principale d'abord — ou `ValueError` s'il y en a plus que le moteur n'en lit."""
        photos = [work_image, *(other_views or ())]
        if len(photos) > self.MOST_VIEWS:
            raise ValueError(f'{len(photos)} photos données, ce modèle en lit {self.MOST_VIEWS} au plus : '
                             'en retirer, ou choisir un modèle qui lit plusieurs vues.')
        return photos


class ImageTo3DBackend(SeveralViews, BaseModelBackend):
    """Reconstruit un objet depuis ses photos — un modèle `image-to-3d` du catalogue."""

    #: Le format que la méthode de travail écrit.
    OUTPUT_FORMAT = 'glb'
    #: Un moteur proposé qui ignorerait les autres vues ne se valide pas (`contract_must_read`).
    MUST_READ = {'reconstruct_object': ('other_views',)}

    def process(self, **kwargs):
        """Point d'entrée générique (contrat commun) → délègue à `reconstruct_object()`."""
        return self.reconstruct_object(**kwargs)

    @abstractmethod
    def reconstruct_object(
        self,
        work_image: str,
        output_path: str,
        other_views: Optional[List[str]] = None,
        resolution: Optional[int] = None,
        seed: int = 0,
        progress_callback: Optional[Callable[[int], None]] = None,
    ) -> Dict:
        """Écrit l'objet (GLB, un maillage debout, avec ses couleurs) dans `output_path`.

        `work_image`        : la photo principale, de préférence détourée (PNG à fond transparent) ;
        `other_views`       : d'autres photos du MÊME objet — à lire par `self.views(…)`, qui refuse le surplus ;
        `resolution`        : la finesse du maillage — le côté du volume que le moteur remplit ; vide, celle du moteur ;
        `seed`              : la graine d'un moteur qui tire au hasard ; un moteur déterministe l'ignore ;
        `progress_callback` : reçoit un pourcentage (0-100).

        Rend `{'path', 'employed'}` — la forme des contrats qui CRÉENT un fichier
        (`character_creation_base`) ; `employed` : chaque réglage tel que le moteur l'a joué."""
