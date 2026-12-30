"""
Ce qu'un poste d'acquisition COPIE pour envoyer ses données à WAMA (2026-12-30, `ROADMAP §32.8`) : `relay.py` et, selon
le logiciel du poste, son branchement. Proposé sur « Formats de données », en une archive par logiciel.

WAMA n'installe rien et ne se connecte à aucun poste : la personne copie, le poste envoie. `page` est celle de l'éditeur
du logiciel ; elle vit ici et non au registre des sources externes, qui déclare les adresses que WAMA APPELLE.
"""
from __future__ import annotations

import io
import zipfile
from dataclasses import dataclass
from pathlib import Path

RELAY = 'relay.py'


@dataclass(frozen=True)
class Kit:
    label: str
    description: str
    #: Le branchement, à côté du relais ; '' : le relais seul, pour un programme à soi.
    connection: str = ''
    page: str = ''

    @property
    def files(self) -> tuple:
        return tuple(filter(None, (RELAY, self.connection)))


KITS = {
    'lsl': Kit(
        'LSL', "Tout ce qui se diffuse sur le réseau d'acquisition, écouté depuis un seul poste. Son Python a besoin de `pylsl`.",
        connection='relay_lsl.py', page='https://labstreaminglayer.org/'),
    'rtmaps': Kit(
        'RTMaps', "Un composant « Python » à poser dans le diagramme ; la prise commence et finit avec lui.",
        connection='relay_rtmaps.py', page='https://intempora.com/'),
    'python': Kit(
        'Un autre logiciel', "Le relais seul, à appeler depuis votre programme Python ; son mode d'emploi est en tête du fichier."),
}


def archive(kit: Kit) -> io.BytesIO:
    found = io.BytesIO()
    with zipfile.ZipFile(found, 'w', zipfile.ZIP_DEFLATED) as packed:
        for name in kit.files:
            packed.write(Path(__file__).with_name(name), name)
    found.seek(0)
    return found
