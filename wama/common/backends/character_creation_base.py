"""
Contrat de la tâche `character-creation` — des RÉGLAGES → un personnage 3D animable (GLB).

Écrit le 2026-12-26 (`ROADMAP §17ter`), pour la raison des autres contrats de tâche
(`source_separation_base`) : c'est lui que `backend_inventory.TASK_CONTRACTS` désigne au rôle `backend`, lui
qui borne la résolution (LIANT), et lui que le générateur lit pour composer la tâche d'une app SANS
ENTRÉE (`codegen/tasks_gen.model_route`) : aucun port, un fichier créé des seuls réglages de l'élément.

Ce que tout moteur de cette tâche doit tenir :
  • une personne ADULTE et HABILLÉE, quels que soient les réglages ;
  • un réglage laissé vide est TIRÉ de la graine, et le tirage est RENDU (`employed`) : la même graine et les
    mêmes réglages rendent la même personne.
"""
from abc import abstractmethod
from typing import Callable, Dict, Optional

from .base import BaseModelBackend


class CharacterCreationBackend(BaseModelBackend):
    """Fabrique un personnage 3D — un modèle `character-creation` du catalogue."""

    #: Le format que la méthode de travail écrit : ce qui permet de composer une tâche sans entrée.
    OUTPUT_FORMAT = 'glb'

    def __init__(self):
        self._loaded = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    def unload(self) -> None:
        self._loaded = False

    def process(self, **kwargs):
        """Point d'entrée générique (contrat commun) → délègue à `create_character()`."""
        return self.create_character(**kwargs)

    @abstractmethod
    def create_character(
        self,
        output_path: str,
        seed: int = 0,
        gender: str = '',
        origin: str = '',
        age: Optional[int] = None,
        height: Optional[int] = None,
        weight: Optional[int] = None,
        muscle: Optional[int] = None,
        hair: str = '',
        outfit: str = '',
        progress_callback: Optional[Callable[[int], None]] = None,
    ) -> Dict:
        """Écrit le personnage (GLB : corps, visage expressif, vêtements, squelette) dans `output_path`.

        `age` : en années ; `height`, `weight`, `muscle` : de 0 à 100, 50 étant une corpulence ordinaire ;
        `gender`, `origin`, `hair`, `outfit` : un choix du moteur. Vide ou None : tiré de `seed`. Une valeur
        hors de ce qui existe LÈVE `ValueError` en le disant.

        Rend `{'path', 'employed', 'label'}` — `employed` : chaque réglage tel qu'il a été joué, tirages
        compris ; `label` : le personnage en quelques mots."""
