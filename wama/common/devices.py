"""
Les PÉRIPHÉRIQUES et les CONTRÔLEURS (2026-12-30, `WAMA_VISION_COMPLET §11.4`, `ROADMAP §32.8`). Fabien : *« Oui un seul
registre »*, puis *« on accepte toutes sortes de contrôleurs et de périphériques d'acquisition […] Comment faire en sorte que
l'ajout d'un nouvel élément soit universel ? Par exemple, un driver d'un périphérique exotique sur le pc source »*.

LA RÉPONSE : on ne déclare pas comment WAMA PARLE à un appareil, mais par quelle VOIE ses données lui ARRIVENT. Son pilote
s'installe sur le PC où il est branché, jamais dans WAMA ; de là, il n'y a qu'une poignée de voies, et chacune s'écrit une fois.
Un appareil de plus est donc une LIGNE (`register_device`), sans code. Un appareil que personne n'a déclaré marche quand
même : LSL dit lui-même ses flux, leurs voies et leurs unités. Le registre sert à trouver et à guider, pas à autoriser.

Le RÔLE est ce qu'un appareil PEUT être — une source qu'on enregistre, une commande, les deux ; ce qu'il est dans une prise se
dit sur la piste (Fabien, 2026-12-28).

Ici, ce qu'un navigateur tient. Un monde déclare ses voies et ses appareils dans les siens (`wama_data/devices.py`).
"""
from __future__ import annotations

from dataclasses import dataclass

from wama.common.utils.tool_declarations import READ, tool_effect

SOURCE, COMMAND = 'source', 'command'
ROLES = {SOURCE: "S'enregistre", COMMAND: 'Commande'}
READY, TO_WRITE = 'En service', 'À écrire'


@dataclass(frozen=True)
class Way:
    """Une voie : comment des données arrivent, et ce que la personne fait. `ready` à faux : la voie est prévue, WAMA ne la
    lit pas encore, et le dit. L'onglet « En direct » propose celles qui se branchent là : `connect`, la route qui cherche des
    flux à une adresse ; `download`, `(route, clé)` de ce qu'un PC copie pour envoyer."""
    key: str
    label: str
    icon: str
    how: str
    #: Ce qui s'installe, et où ; '' : rien.
    installs: str = ''
    ready: bool = True
    connect: str = ''
    download: tuple = ()
    page: str = ''


@dataclass(frozen=True)
class Device:
    key: str
    label: str
    family: str
    ways: tuple
    roles: tuple = (SOURCE,)
    #: Ce que la personne doit savoir de CET appareil.
    note: str = ''


WAYS: dict[str, Way] = {}
DEVICES: dict[str, Device] = {}


def register_way(way: Way) -> Way:
    """Idempotent."""
    WAYS[way.key] = way
    return way


def register_device(device: Device) -> Device:
    """Idempotent. Une voie inconnue ou un rôle inconnu est refusé ici : la fiche mentirait."""
    if not device.ways or (unknown := [w for w in device.ways if w not in WAYS]):
        raise ValueError(f"« {device.key} » : voie inconnue ({', '.join(unknown) if device.ways else 'aucune'})")
    if not device.roles or set(device.roles) - set(ROLES):
        raise ValueError(f"« {device.key} » : rôle hors de {', '.join(ROLES)}")
    DEVICES[device.key] = device
    return device


for _way in (
        Way('browser_media', 'Le navigateur', 'fas fa-globe',
            "Brancher l'appareil au PC, ouvrir l'app qui enregistre, choisir « Caméra », « Micro » ou « Écran »."),
        Way('browser_keys', 'Le navigateur (clavier, souris)', 'fas fa-keyboard', "Rien à faire : les raccourcis de WAMA."),
        Way('browser_hands', 'Le navigateur (gestes)', 'fas fa-hand', 'Ouvrir une scène 3D et y activer le mode « main » : la caméra suffit.'),
        Way('browser_midi', 'Le navigateur (MIDI)', 'fas fa-music', "Brancher le clavier : Chrome, Edge et Firefox savent le lire.", ready=False),
        Way('browser_gamepad', 'Le navigateur (manette)', 'fas fa-gamepad', 'Brancher la manette et presser un bouton.', ready=False),
        Way('browser_hid', 'Le navigateur (USB)', 'fas fa-cube', "Brancher l'appareil et l'autoriser : Chrome et Edge seulement.", ready=False)):
    register_way(_way)

for _device in (
        Device('webcam', 'Webcam', 'Image', ('browser_media',), note="Elle ne date pas ses images : WAMA les date à leur arrivée."),
        Device('camera_adapter', 'Caméra HDMI ou USB-C (boîtier d\'acquisition)', 'Image', ('browser_media',),
               note="Le boîtier se présente au PC comme une webcam. Il ajoute son propre retard : le mesurer avant de comparer deux caméras."),
        Device('screen', "Écran ou fenêtre", 'Image', ('browser_media',)),
        Device('microphone', 'Micro, carte son', 'Son', ('browser_media',)),
        Device('keyboard_mouse', 'Clavier, souris', 'Contrôleur', ('browser_keys',), (COMMAND,)),
        Device('hands', 'Mains, sans rien tenir', 'Contrôleur', ('browser_hands',), (COMMAND,)),
        Device('midi', 'Clavier ou contrôleur MIDI', 'Contrôleur', ('browser_midi',), (SOURCE, COMMAND)),
        Device('gamepad', 'Manette, volant de jeu', 'Contrôleur', ('browser_gamepad',), (SOURCE, COMMAND)),
        Device('controller_3d', 'Souris 3D, contrôleur 3D', 'Contrôleur', ('browser_hid',), (COMMAND,))):
    register_device(_device)


def state_of(device: Device) -> str:
    return READY if any(WAYS[w].ready for w in device.ways) else TO_WRITE


def entries() -> dict:
    """`{clé: fiche}` — le registre, sa page et l'outil de l'assistant."""
    return {key: {'label': d.label, 'family': d.family, 'roles': [ROLES[r] for r in d.roles], 'state': state_of(d), 'note': d.note,
                  'ways': [{'key': w.key, 'label': w.label, 'ready': w.ready, 'how': w.how, 'installs': w.installs, 'page': w.page}
                           for w in (WAYS[k] for k in d.ways)]}
            for key, d in DEVICES.items()}


def connections() -> list:
    """Ce que l'onglet « En direct » propose de plus que le navigateur : les voies qui se branchent depuis lui."""
    return [w for w in WAYS.values() if w.ready and (w.connect or w.download)]


@tool_effect(READ)
def list_devices(user, query: str = '') -> dict:
    """
    List the devices and controllers WAMA can record or be driven by (cameras, microphones, EEG, eye trackers, simulators,
    MIDI keyboards, home-made sensors…): by which way the data of each one reaches WAMA, what the user has to do, what gets
    installed and WHERE, and whether that way is written yet.

    Call it before saying how to connect a device. A device that is not listed is NOT refused: its driver goes on the
    computer it is plugged into, and any of the ways can carry it; the entry "other" says how to choose.

    Args:
        query: words that the name, family, state, or ways of the device must all contain.

    Returns:
        {"devices": [{"key","label","family","roles","state","note","ways":[{"label","ready","how","installs","page"}]}],
         "count", "total", "page"} or {"error"}
    """
    from wama.tool_api import _signed_in_refusal
    if refusal := _signed_in_refusal(user):
        return refusal
    from django.urls import reverse
    found, rows = entries(), []
    for key, card in found.items():
        text = ' '.join([key, card['label'], card['family'], card['state'], card['note'], *card['roles'],
                         *(f"{w['label']} {w['how']}" for w in card['ways'])]).lower()
        if all(word in text for word in str(query or '').lower().split()):
            rows.append({'key': key, **card})
    return {'devices': rows, 'count': len(rows), 'total': len(found), 'page': reverse('common:devices_catalog')}
