"""
Ce qu'un poste d'acquisition COPIE pour envoyer ses données à WAMA (2026-12-30, `ROADMAP §32.8`) : `relay.py` et, selon
le logiciel du poste, son branchement. Proposé sur « Formats de données » et dans l'onglet « En direct », en une archive par
logiciel qui porte déjà l'adresse de WAMA et une clé qui ne sait qu'envoyer (`sending_computers`).

WAMA n'installe rien sur un poste : une page n'y ouvre pas de fenêtre. La personne double-clique, la fenêtre s'ouvre chez elle,
et WAMA suit ce que le relais dit de chaque étape. `page` est celle de l'éditeur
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
    #: Ce qui prépare le poste et lance tout au double-clic ; '' : c'est le logiciel du poste qui lance le relais.
    start: str = ''

    @property
    def files(self) -> tuple:
        return tuple(filter(None, (RELAY, self.connection, self.start)))


KITS = {
    'lsl': Kit(
        'LSL, avec une copie sur ce PC', "Facultatif : WAMA écoute LSL lui-même (onglet « En direct » du Recorder). À prendre pour garder une "
        "copie sur le PC si le réseau peut se couper. Double-clic sur « Demarrer.bat » : il installe ce qu'il faut dans son dossier et écoute.",
        connection='relay_lsl.py', page='https://labstreaminglayer.org/', start='relay_start.py'),
    'rtmaps': Kit(
        'RTMaps', "Un composant « Python » à poser dans le diagramme ; la prise commence et finit avec lui.",
        connection='relay_rtmaps.py', page='https://intempora.com/'),
    'python': Kit(
        'Un autre logiciel', "Le relais seul, à appeler depuis votre programme Python ; son mode d'emploi est en tête du fichier."),
}


#: Le seul fichier que Windows exécute sans rien d'installé ; sans accent, que l'invite de commandes lirait mal.
STARTER = '''@echo off
cd /d "%~dp0"
title Relais WAMA
rem Windows fournit un faux "python" qui ouvre sa boutique : l'essayer, pas seulement le trouver.
py -3 -c "" >nul 2>nul && (py -3 {start} & goto fin)
python -c "" >nul 2>nul && (python {start} & goto fin)
echo Python manque sur ce PC. La page de telechargement s'ouvre.
echo Pendant l'installation, cocher "Add python.exe to PATH", puis relancer ce fichier.
set /p CLE=<cle.txt
set /p WAMA=<wama.txt
curl -s -o nul -X POST -H "Authorization: Token %CLE%" -H "Content-Type: application/json" -d "{{\\"phase\\":\\"failed\\",\\"code\\":\\"python_missing\\"}}" "%WAMA%/api/v1/takes/progress/"
start https://www.python.org/downloads/
:fin
echo.
pause
'''


def archive(kit: Kit, server: str, key: str) -> io.BytesIO:
    """L'archive d'un poste : ses fichiers, l'adresse de WAMA (`wama.txt`) et sa clé (`cle.txt`)."""
    found = io.BytesIO()
    with zipfile.ZipFile(found, 'w', zipfile.ZIP_DEFLATED) as packed:
        for name in kit.files:
            packed.write(Path(__file__).with_name(name), name)
        packed.writestr('wama.txt', server + '\n')
        packed.writestr('cle.txt', key + '\n')
        if kit.start:
            packed.writestr('Demarrer.bat', STARTER.format(start=kit.start).replace('\n', '\r\n'))
    found.seek(0)
    return found
