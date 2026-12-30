"""
WAMA écoute LSL LUI-MÊME (2026-12-30, `ROADMAP §32.8`). Fabien : *« Si LSL est déjà installé sur les PC source connectés à
WAMA, pourquoi installer un relai ? »* — il n'en faut pas : la personne donne l'adresse du PC, WAMA montre ce qui s'y
diffuse, elle choisit, WAMA enregistre.

Mesuré ce jour-là depuis le serveur, sous WSL2, vers le PC qui l'héberge : les annonces de LSL ne passent pas, ses flux si.
L'adresse remplace donc les annonces (`relay_lsl.ByAddress`). L'écoute est un programme À PART, le même que sur un poste : une
expérimentation dure plus longtemps qu'une demande de page, et doit survivre à la relance du serveur web.
"""
from __future__ import annotations

import importlib.util
import ipaddress
import logging
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from . import relay_lsl

logger = logging.getLogger(__name__)

SCRIPT = Path(relay_lsl.__file__)
PREFIX = 'wama_lsl_'
#: Un dossier d'écoute : vidé par le programme quand WAMA a tout, il ne garde un journal que si la fin a manqué — le temps de l'importer.
FORGOTTEN_S = 30 * 86400
MOST_LISTENING = 4
#: Pourquoi une adresse ne donne rien, et quoi faire — `relay_lsl.announced` dit laquelle.
REASONS = {
    'unknown': "Ce nom d'ordinateur est introuvable. Donner son adresse : sur ce PC, la commande « ipconfig » la montre (« Adresse IPv4 »).",
    'quiet': "Cet ordinateur répond, mais LSL n'y diffuse rien. Lancer le logiciel de l'appareil et y cocher sa sortie LSL.",
    'silent': "Rien ne répond à cette adresse. Trois causes : l'adresse n'est pas la bonne, le PC est éteint ou sur un autre réseau, "
              "ou son pare-feu bloque LSL (y autoriser le logiciel de l'appareil, réseau « avec domaine » compris).",
}


class Unreachable(ValueError):
    """Ce que la personne peut corriger, dans ses mots."""


def checked(address: str) -> str:
    """L'adresse IP d'un ordinateur du réseau, d'après ce que la personne a tapé — ni celle qu'une machine se donne à elle-même, ni
    celle de tout un réseau. C'est l'adresse VÉRIFIÉE qui sert ensuite : le même nom, redemandé, pourrait en rendre une autre."""
    address = str(address or '').strip()
    if not address or len(address) > 253 or not all(c.isalnum() or c in '.-_' for c in address):
        raise Unreachable("Donner l'adresse d'un ordinateur, par exemple 192.168.1.20.")
    try:
        there = ipaddress.ip_address(socket.gethostbyname(address))
    except (OSError, ValueError):
        raise Unreachable(REASONS['unknown']) from None
    if there.is_loopback or there.is_multicast or there.is_unspecified or there.is_link_local or there.is_reserved:
        raise Unreachable("Cette adresse ne désigne pas un ordinateur du réseau. Donner celle du PC où tourne LSL, telle que les "
                          'autres le voient (sur ce PC : commande « ipconfig », « Adresse IPv4 »).')
    return str(there)


def streams_at(address: str) -> dict:
    """`{address, streams, reason}` : ce qui se diffuse sur cet ordinateur maintenant."""
    address = checked(address)
    heard, reason = relay_lsl.announced(address)
    return {'address': address, 'streams': [relay_lsl.facts(one) for one in heard], 'reason': REASONS.get(reason, '')}


def _tidy() -> None:
    for folder in Path(tempfile.gettempdir()).glob(f'{PREFIX}*'):
        try:
            if time.time() - max(p.stat().st_mtime for p in [folder, *folder.iterdir()]) > FORGOTTEN_S:
                shutil.rmtree(folder, ignore_errors=True)
        except OSError:
            continue


def listen(user, address: str, streams, server: str = '') -> dict:
    """Commence l'écoute ; la page suit l'étape que le programme dit (`sending_computers`)."""
    from wama.common.external_sources import base_url
    from wama.common.services import sending_computers
    typed, address, names = str(address or '').strip(), checked(address), [str(name) for name in streams or [] if str(name).strip()]
    if not names:
        raise Unreachable('Choisir au moins un flux.')
    if any(name.startswith('-') for name in names):
        raise Unreachable("Un flux dont le nom commence par un tiret ne se désigne pas : le renommer dans le logiciel de l'appareil.")
    if importlib.util.find_spec('pylsl') is None:
        raise Unreachable(sending_computers.ADVICE['pylsl_here'])
    if sum(not c['over'] and not c['silent'] for c in sending_computers.computers_of(user) if c['here']) >= MOST_LISTENING:
        raise Unreachable(f'WAMA écoute déjà {MOST_LISTENING} ordinateurs pour ce compte : en arrêter un.')
    _tidy()
    # Une écoute finie n'a plus rien à dire quand une autre commence ; sa prise, elle, reste.
    for done in sending_computers.computers_of(user):
        if done['here'] and done['over']:
            sending_computers.forget(user, done['id'])
    computer, key = sending_computers.issue(user, typed, 'lsl', here=True)
    folder = Path(tempfile.mkdtemp(prefix=PREFIX))
    with open(folder / 'ecoute.log', 'wb') as log:
        subprocess.Popen([sys.executable, str(SCRIPT), server or base_url('wama_self'), str(folder), '--told', '--address', address,
                          '--streams', *names], env={**os.environ, 'WAMA_TOKEN': key, 'PYTHONUTF8': '1'}, cwd=str(folder),
                         stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    logger.info('[lsl] écoute %s : %d flux', computer.pk, len(names))
    return sending_computers.described(computer)
