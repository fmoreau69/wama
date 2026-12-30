"""
Contrat de la tâche `rigging` — un objet 3D sans squelette → le même objet, articulé (GLB).

Écrit le 2026-12-30 (`ROADMAP §17ter.1`, marche ④) avec son premier moteur, SkinTokens : c'est lui que
`backend_inventory.TASK_CONTRACTS` désigne au rôle `backend`, et lui qui borne la résolution (LIANT). La fonction
`studio.add_skeleton` le consomme.

Ce que tout moteur de cette tâche doit tenir :
  • l'objet n'est PAS refait : mêmes faces, mêmes matières, même taille, même place ; il gagne un squelette et le poids de
    chaque os sur sa peau ;
  • un objet qui bouge déjà (squelette, animation) est REFUSÉ : l'articuler une seconde fois le casserait ;
  • tout sommet suit au moins un os : une peau oubliée resterait sur place quand le corps bouge.
"""
from abc import abstractmethod
from typing import Callable, Dict, Optional

from .base import BaseModelBackend


class RiggingBackend(BaseModelBackend):
    """Donne un squelette à un objet 3D — un modèle `rigging` du catalogue."""

    #: Le format que la méthode de travail lit et écrit.
    OUTPUT_FORMAT = 'glb'

    def process(self, **kwargs):
        """Point d'entrée générique (contrat commun) → délègue à `add_skeleton()`."""
        return self.add_skeleton(**kwargs)

    @abstractmethod
    def add_skeleton(
        self,
        work_object3d: str,
        output_path: str,
        seed: int = 0,
        progress_callback: Optional[Callable[[int], None]] = None,
    ) -> Dict:
        """Écrit l'objet articulé (GLB) dans `output_path`.

        `work_object3d`     : l'objet, en GLB (un autre format passe d'abord par `object3d.prepare_object`) ; sa surface se
                              lit par `object3d.read_shape`, le squelette s'y pose par `object3d.write_skeleton` ;
        `seed`              : la graine d'un moteur qui tire au hasard ; un moteur déterministe l'ignore ;
        `progress_callback` : reçoit un pourcentage (0-100).

        Rend `{'path', 'employed', 'bones'}` — `bones` : le nombre d'os posés."""
