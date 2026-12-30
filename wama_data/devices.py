"""
Les voies et les appareils du monde Data (2026-12-30, `common/devices.py`, `ROADMAP §32.8`), inscrits par `apps.py:ready()`.

L'ordre des voies d'un appareil est celui où les essayer : ce qui n'installe rien d'abord.
"""
from wama.common.devices import SOURCE, Device, Way, register_device, register_way


def register() -> None:
    for way in (
            Way('lsl', 'LSL', 'fas fa-tower-broadcast',
                "Lancer sur le PC de l'appareil son logiciel et sa sortie LSL, puis dans WAMA « En direct » > « Appareil » : donner l'adresse de ce PC, "
                "choisir les flux, écouter. Rien d'autre à installer. Les instants sont ceux du PC de l'appareil.",
                installs="Le logiciel de l'appareil, sur le PC où il est branché.", connect='wama_data:lsl',
                download=('wama_data:relay_kit', 'lsl'),
                page='https://labstreaminglayer.org/'),
            Way('rtmaps', 'RTMaps', 'fas fa-diagram-project',
                'Poser dans le diagramme un composant « Python » avec le script du relais, y relier les données à garder. Les instants sont ceux du diagramme.',
                installs="Le relais RTMaps (page « Formats de données »), sur le PC du diagramme.",
                download=('wama_data:relay_kit', 'rtmaps'), page='https://intempora.com/'),
            Way('program', 'Un petit programme sur le PC', 'fas fa-code',
                "L'appareil a son pilote et une façon de le lire (librairie Python, port série, DLL) : une vingtaine de lignes lisent une valeur et la "
                "donnent au relais (« push »). L'assistant peut les proposer avec la documentation de l'appareil.",
                installs="Le pilote de l'appareil et le relais seul (page « Formats de données »), sur le PC où il est branché.",
                download=('wama_data:relay_kit', 'python')),
            Way('file', 'Un fichier importé après coup', 'fas fa-file-import',
                "Le logiciel de l'appareil enregistre comme d'habitude ; son fichier s'ajoute à la card de la prise. Pas de direct.")):
        register_way(way)
    for device in (
            Device('eeg', 'Casque EEG', 'Corps', ('lsl', 'file')),
            Device('eye_tracker', 'Oculomètre, lunettes de regard', 'Corps', ('lsl', 'rtmaps', 'program', 'file')),
            Device('physiology', 'Capteurs physiologiques (cœur, peau, respiration)', 'Corps', ('lsl', 'program', 'file')),
            Device('motion_capture', 'Capture de mouvement', 'Corps', ('lsl', 'program', 'file')),
            Device('simulator', 'Simulateur de conduite', 'Véhicule', ('rtmaps', 'lsl', 'program', 'file')),
            Device('vehicle', 'Véhicule instrumenté (bus CAN, GPS, centrale inertielle)', 'Véhicule', ('rtmaps', 'program', 'file')),
            Device('triggers', 'Boîtier de réponse, marqueurs', 'Expérimentation', ('lsl', 'program')),
            Device('home_made', 'Capteur maison (Arduino, port série)', 'Expérimentation', ('program', 'lsl')),
            Device('other', 'Un autre appareil', 'Expérimentation', ('lsl', 'rtmaps', 'program', 'file'), (SOURCE,),
                   note="Son pilote s'installe sur le PC où il est branché, jamais dans WAMA. Ensuite, dans l'ordre : son logiciel propose LSL ? "
                        "Il est déjà dans un diagramme RTMaps ? Il se lit depuis un programme ? Sinon, son fichier s'importe après la prise.")):
        register_device(device)
