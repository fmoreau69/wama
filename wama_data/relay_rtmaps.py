"""
RTMaps branché sur WAMA (2026-12-29, `ROADMAP §32.8`) : un composant « PythonBridge » qui passe au relais ce que le
diagramme lui donne. Se copie sur le poste À CÔTÉ de `relay.py` ; le Python du composant n'a besoin que de `numpy`.

Dans RTMaps Studio, poser un `PythonBridge`, choisir ce fichier (`Python Filename`), puis remplir ses réglages :
  * `wama_streams` — les flux, séparés par des virgules, leur unité entre parenthèses : `vitesse (km/h), volant, gps`.
    Le composant prend une entrée par flux, dans cet ordre ;
  * `wama_address`, `wama_token_file` (le `cle.txt` de l'archive, ou un fichier texte qui ne contient que cette clé :
    un diagramme se partage, une clé non), `wama_folder` (où ce poste garde sa copie), `wama_name`.
La prise commence et finit avec le diagramme.

Chaque donnée garde le `timestamp` que RTMaps lui a donné ; l'horloge comparée à celle de WAMA est celle du
diagramme (`MAPS::CurrentTime`), quelle qu'elle soit : l'horloge standard, un GPS, l'heure du système.
"""
import re
import threading
import time
from pathlib import Path

import rtmaps.core as rt
import rtmaps.reading_policy
import rtmaps.types
from relay import Relay
from rtmaps.base_component import BaseComponent

#: RTMaps arrête un composant dont la fin dure plus de 5 s.
END_S = 4
ASK_AGAIN_S = 1.0


class DiagramClock:
    """L'heure du diagramme, demandée à RTMaps une fois par seconde et suivie entre deux : le relais la lit à CHAQUE
    donnée, et deux demandes faites en même temps par deux fils peuvent recevoir le même numéro (`GlobalID.getCmdID`
    du pont Python) ; l'une n'aurait alors jamais sa réponse, et le composant resterait bloqué."""

    def __init__(self):
        self._lock, self._asked, self._shift, self._over = threading.Lock(), None, 0.0, False
        self.error = 0.0                           # ce que la demande à RTMaps laisse d'incertain : la moitié de son aller-retour

    def hold(self):
        """Le diagramme s'arrête : son heure est suivie sans plus la demander. L'envoi de la fin peut durer plus que lui, et
        l'heure du diagramme SUIVANT n'est pas celle de cette prise."""
        with self._lock:
            self._over = self._asked is not None

    def __call__(self):
        with self._lock:
            here = time.perf_counter()
            if not self._over and (self._asked is None or here - self._asked >= ASK_AGAIN_S):
                said, back = rt.current_time() / 1e6, time.perf_counter()
                self._asked, self._shift, self.error, here = back, said - (here + back) / 2, (back - here) / 2, back
            return here + self._shift


def declared(text):
    """`'vitesse (km/h), volant'` → `[('in_vitesse', 'vitesse', 'km/h'), ('in_volant', 'volant', '')]`."""
    found, taken = [], set()
    for part in text.split(','):
        name, unit = re.fullmatch(r'\s*(.*?)\s*(?:\(([^()]*)\))?\s*', part, re.DOTALL).groups()
        if not name:
            continue
        wanted, rank = 'in_' + (re.sub(r'\W+', '_', name, flags=re.ASCII).strip('_') or 'flux'), 2
        port = wanted
        while port in taken:
            port, rank = f'{wanted}_{rank}', rank + 1
        taken.add(port)
        found.append((port, name, (unit or '').strip()))
    return found


def values_of(data):
    """Les valeurs d'une donnée RTMaps, aucune pour un vecteur vide ; None quand ce n'est pas une mesure (image, trame
    CAN, objet, structure : le pont rend celle-ci en octets)."""
    if isinstance(data, (bytes, bytearray, memoryview)):
        return None
    if hasattr(data, 'tolist'):                    # un vecteur arrive en tableau numpy
        data = data.tolist()
    if isinstance(data, (int, float, str)):
        return [data]
    if isinstance(data, list) and all(isinstance(v, (int, float)) for v in data):
        return data
    return None


class rtmaps_python(BaseComponent):
    def __init__(self):
        BaseComponent.__init__(self)
        self.force_reading_policy(rtmaps.reading_policy.REACTIVE, 0)      # une donnée, un appel
        self.relay = None

    def Dynamic(self):
        self.add_property('wama_streams', 'vitesse (km/h)')
        self.add_property('wama_address', 'https://')
        self.add_property('wama_token_file', '', rtmaps.types.FILE)
        self.add_property('wama_folder', '', rtmaps.types.PATH)
        self.add_property('wama_name', 'RTMaps')
        self.ports = declared(self.get_property('wama_streams') or '')
        for port, _name, _unit in self.ports:
            self.add_input(port, rtmaps.types.ANY)

    def Birth(self):
        token_file, folder = self.get_property('wama_token_file'), self.get_property('wama_folder')
        if not token_file or not folder:
            raise ValueError('WAMA : choisir le fichier du jeton (wama_token_file) et le dossier du poste (wama_folder)')
        self.streams, self.refused, self.empty = {}, set(), set()
        self.relay = Relay(self.get_property('wama_address'), Path(token_file).read_text(encoding='utf-8-sig').strip(), folder,
                           name=self.get_property('wama_name') or 'RTMaps', software='RTMaps', clock=DiagramClock(),
                           on_state=rt.report_warning)
        self.relay.start()

    def Core(self):
        if self.input_that_answered is None or not 0 <= self.input_that_answered < len(self.ports):
            return
        port, name, unit = self.ports[self.input_that_answered]
        read = self.inputs[port].ioelt
        values = values_of(read.data) if read is not None else None
        if values is None:
            if port not in self.refused:
                self.refused.add(port)
                told = f"« {name} » n'est ni un nombre, ni un vecteur, ni un texte ; ce flux n'est pas enregistré"
                rt.report_warning(f'WAMA : {told}')
                self.relay.note(told)
            return
        if not values:                             # un détecteur qui ne voit rien : aucune colonne où garder cet instant
            if port not in self.empty:
                self.empty.add(port)
                self.relay.note(f"« {name} » a donné au moins un vecteur vide ; ces instants-là ne sont pas gardés")
            return
        width = len(values)
        if (port, width) not in self.streams:      # la taille d'un vecteur se découvre avec sa première donnée
            again = any(known == port for known, _width in self.streams)
            columns = ['value'] if width == 1 else [f'value_{i}' for i in range(1, width + 1)]
            self.streams[port, width] = self.relay.stream(
                f'{name} ({width} valeurs)' if again else name, [(c, unit) for c in columns],
                type='events' if isinstance(values[0], str) else 'timeseries')
        self.streams[port, width].push(*values, at=read.ts / 1e6)

    def Death(self):
        if self.relay is None:
            return
        relay, self.relay = self.relay, None
        relay.clock.hold()
        if not relay.stop(END_S):
            rt.report_warning("WAMA n'avait pas encore tout reçu. Si la prise n'y arrive pas entière, l'importer depuis ce poste : "
                              f"{relay.path}")
