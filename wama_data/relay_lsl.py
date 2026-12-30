"""
LSL (Lab Streaming Layer) branché sur WAMA (2026-12-29, `ROADMAP §32.8`) : tout ce qui se diffuse sur le réseau
d'acquisition est écouté depuis UN poste et passé au relais. Se copie sur ce poste À CÔTÉ de `relay.py` ; son
Python a besoin de `pylsl`.

    python relay_lsl.py --list
    python relay_lsl.py https://wama… D:/prises --token-file D:/jeton.txt [--streams EEG regard]

Ctrl+C termine la prise. Un flux qui apparaît plus tard y entre ; un flux qui revient reprend sa place.

Avec LSL, c'est l'ordinateur qui ÉMET un flux qui le date, à sa propre horloge. Un journal n'a qu'une horloge : ce
script ouvre donc une prise PAR ORDINATEUR émetteur, et WAMA les réunit dans une card. Les instants sont passés tels
quels ; l'écart entre l'émetteur et ce poste, que LSL mesure lui-même (`time_correction`), ne sert qu'à dire au
relais quelle heure il est chez l'émetteur.
"""
import argparse
import getpass
import math
import os
import re
import signal
import threading
import time
from pathlib import Path

from relay import Relay

LOOK_S, CORRECT_S, PULL_S, JUMP_S = 10.0, 5.0, 0.05, 1.0
#: Ce dont LSL est incertain quand il ne le dit pas : « below 1 ms » (documentation de `time_correction`).
LSL_ERROR_S = 0.001


class SenderClock:
    """L'heure d'un émetteur, POUR UNE PRISE : redémarré, il en reçoit une autre, et l'ancienne prise, qui envoie encore
    sa fin, garde la sienne. Tant que LSL n'a pas mesuré l'écart, le plus court retard d'arrivée en tient lieu."""

    def __init__(self, local_clock):
        self._local, self.correction, self.nearest, self.error = local_clock, None, math.inf, JUMP_S

    def __call__(self):
        return self._local() - (self.nearest if self.correction is None else self.correction)


class Computer:
    """Un ordinateur émetteur : son horloge, ses flux, sa prise."""

    def __init__(self, name, local_clock):
        self.name, self._local, self.heard, self.streams = name, local_clock, {}, {}
        self.asked, self.untold = -math.inf, []
        self.begin()

    def begin(self):
        self.relay, self.clock, self.streams = None, SenderClock(self._local), {}

    def note(self, text):
        """Écrit dans la prise ce que sa card devra dire ; gardé jusqu'à ce qu'elle existe."""
        self.untold.append(text)
        while self.relay and self.untold:
            self.relay.note(self.untold.pop(0))


class Listener:
    def __init__(self, lsl, open_relay, *, wanted=(), say=print):
        self.lsl, self.open_relay, self.wanted, self.say = lsl, open_relay, {w.lower() for w in wanted}, say
        self.computers, self.ended = {}, []

    # ── Ce qui se diffuse ────────────────────────────────────────────────────────────────────────────────────
    def look(self, wait=1.0):
        infos = [i for i in self.lsl.resolve_streams(wait) if not self.wanted or i.name().lower() in self.wanted]
        present = {i.uid() for i in infos}
        for info in infos:
            computer = self.computers.setdefault(info.hostname(), Computer(info.hostname(), self.lsl.local_clock))
            if info.uid() in computer.heard:
                continue
            # LSL rouvre seul un flux relancé, sous un autre numéro : c'est le même, pas un de plus.
            same = next((uid for uid, held in computer.heard.items() if uid not in present and held['who'] == self._who(info)), None)
            if same is not None:
                computer.heard[info.uid()] = computer.heard.pop(same)
                continue
            inlet = self.lsl.StreamInlet(info, recover=bool(info.source_id()))
            try:
                inlet.open_stream(2.0)
            except RuntimeError:
                continue                           # annoncé, mais ne répond pas : redemandé au prochain tour
            computer.heard[info.uid()] = {'inlet': inlet, 'who': self._who(info), 'stream': None, 'info': info, 'unread': 0,
                                          'text': info.channel_format() == self.lsl.cf_string}
            self.say(f'« {info.name()} » ({info.hostname()}) écouté')
            if computer.relay:                     # un ordinateur redémarré revient ainsi, à une autre horloge
                self.correct(computer, computer.heard[info.uid()])

    @staticmethod
    def _who(info):
        return info.name(), info.type(), info.source_id(), info.channel_count(), info.nominal_srate()

    def _open_stream(self, computer, held):
        """Le flux dans le journal ; celui d'un flux perdu qui revient, s'il n'est à personne d'autre."""
        info, names = held['info'], []
        in_use = [h['stream'] for h in computer.heard.values()]
        for known, stream in computer.streams.get(held['who'], []):
            if stream not in in_use:
                return stream
        try:                                       # les noms des voies ne sont pas dans l'annonce : se demandent au flux
            full = held['inlet'].info(5.0)
            labels, units = full.get_channel_labels() or [], full.get_channel_units() or []
        except Exception:
            labels, units = [], []
        count = info.channel_count()
        for i in range(count):
            label = (labels[i] if i < len(labels) else None) or ('value' if count == 1 else f'value_{i + 1}')
            names.append((label, (units[i] if i < len(units) else None) or ''))
        taken = sum(name == info.name() for kept in computer.streams.values() for name, _s in kept)
        rate = info.nominal_srate()
        stream = computer.relay.stream(info.name() if not taken else f'{info.name()} {taken + 1}', names, rate=rate or None,
                                       type='events' if held['text'] else 'timeseries')      # sans cadence : un signal irrégulier
        computer.streams.setdefault(held['who'], []).append((info.name(), stream))
        return stream

    # ── Ce qui arrive ────────────────────────────────────────────────────────────────────────────────────────
    def pull(self):
        """Passe au relais tout ce qui est arrivé ; rend le nombre d'échantillons."""
        count = 0
        for computer in list(self.computers.values()):
            for uid, held in list(computer.heard.items()):
                try:
                    samples, stamps = self._next(computer, held)
                    while samples:
                        count += len(samples)
                        self._keep(computer, held, samples, stamps)
                        samples, stamps = self._next(computer, held)
                except RuntimeError:
                    del computer.heard[uid]
                    self.say(f"« {held['info'].name()} » ({computer.name}) a cessé ; les autres continuent")
                    computer.note(f"« {held['info'].name()} » a cessé pendant la prise")
        return count

    def _next(self, computer, held):
        """Ce qu'un flux a de prêt. Du texte se lit un à la fois : `pylsl` exige de l'UTF-8 et jette tout ce qu'il a lu avec
        le texte qui n'en est pas ; celui-là seul se perd, et c'est dit."""
        while True:
            try:
                return held['inlet'].pull_chunk(0.0, 1) if held['text'] else held['inlet'].pull_chunk(0.0)
            except UnicodeDecodeError:
                held['unread'] += 1
                if held['unread'] == 1:
                    self._told(computer, f"« {held['info'].name()} » : un texte au moins n'est pas en UTF-8, LSL ne sait pas le lire ; "
                                         "il manque")

    def _keep(self, computer, held, samples, stamps):
        computer.clock.nearest = min(computer.clock.nearest, self.lsl.local_clock() - stamps[-1])
        if held['inlet'].was_clock_reset():        # peut-être : un logiciel relancé le dit aussi
            self.correct(computer, held)
        if computer.relay is None:
            self.correct(computer)
            computer.relay = self.open_relay(computer.name, computer.clock)
            computer.relay.start()
            while computer.untold:
                computer.relay.note(computer.untold.pop(0))
        if held['stream'] is None:
            held['stream'] = self._open_stream(computer, held)
        for values, stamp in zip(samples, stamps):
            held['stream'].push(*values, at=stamp)

    def _begin_again(self, computer):
        """L'horloge de cet ordinateur est repartie de zéro (redémarré) : un journal n'a qu'une horloge, une autre
        prise commence."""
        if computer.relay is None:
            return
        self._told(computer, f"L'horloge de « {computer.name} » a recommencé : une autre prise prend la suite")
        computer.relay.stop(0)
        self.ended.append(computer.relay)
        computer.begin()
        for held in computer.heard.values():
            held['stream'] = None

    @staticmethod
    def _offset(inlet, timeout):
        """`(écart, erreur)`. LSL dit son aller-retour depuis `time_correction_ex` ; les anciens `pylsl` ne l'ont pas."""
        if hasattr(inlet, 'time_correction_ex'):
            found, _when, trip = inlet.time_correction_ex(timeout)
            return found, trip / 2
        return inlet.time_correction(timeout), LSL_ERROR_S

    def correct(self, computer, held=None):
        """L'écart entre l'émetteur et ce poste, tel que LSL le mesure ; l'ancien reste quand rien ne répond. Un écart
        qui change d'un coup : l'horloge de l'émetteur n'est plus la même."""
        first, computer.asked = computer.asked == -math.inf, self.lsl.local_clock()
        for one in [held] if held else computer.heard.values():
            try:
                (found, error), before = self._offset(one['inlet'], 2.0 if first or held else 0.2), computer.clock.correction
            except RuntimeError:
                continue
            if before is not None and abs(found - before) > JUMP_S:
                self._begin_again(computer)
            if before is None and not first and computer.relay:
                self._told(computer, f"L'horloge de « {computer.name} » a répondu : ses données sont à leur place")
            computer.clock.correction, computer.clock.error = found, error
            return
        if first:
            self._told(computer, f"L'horloge de « {computer.name} » n'a pas répondu au début : sans réponse, ses données restent "
                                 "placées au retard du réseau près")

    def _told(self, computer, text):
        self.say(text)
        computer.note(text)

    def turn(self):
        """Un passage : ce qui est arrivé, puis l'écart des horloges quand il a vieilli."""
        count = self.pull()
        for computer in self.computers.values():
            if computer.relay and self.lsl.local_clock() - computer.asked >= CORRECT_S:
                self.correct(computer)
        return count

    def stop(self, wait=60):
        """La fin : ce que LSL tient encore, puis ce que WAMA n'a pas. Rend les journaux restés incomplets sur WAMA."""
        try:
            self.pull()
        except Exception as exc:                   # ce qui est déjà gardé doit partir quand même
            self.say(f'Les dernières données de LSL ne sont pas gardées : {exc!r}')
        relays = [c.relay for c in self.computers.values() if c.relay] + self.ended
        until = time.monotonic() + wait
        return [r.path for r in relays if not r.stop(max(0.0, until - time.monotonic()))]


def main():
    asked = argparse.ArgumentParser(description='Les flux LSL du réseau, enregistrés ici et envoyés à WAMA.')
    asked.add_argument('server', nargs='?', help='adresse de WAMA')
    asked.add_argument('folder', nargs='?', help='dossier de ce poste où tout est gardé')
    asked.add_argument('--token-file', help="fichier qui ne contient que le jeton du compte (sinon WAMA_TOKEN, sinon demandé)")
    asked.add_argument('--streams', nargs='*', default=(), help='noms des flux ; sans cela, tous')
    asked.add_argument('--name', default='', help='nom de la prise')
    asked.add_argument('--proxy', default='', help="proxy pour atteindre WAMA, s'il en faut un")
    asked.add_argument('--list', action='store_true', help='dire ce qui se diffuse, sans rien enregistrer')
    given = asked.parse_args()
    try:
        import pylsl
    except ImportError:
        raise SystemExit('Il manque `pylsl` au Python de ce poste : python -m pip install pylsl')
    if given.list:
        for info in pylsl.resolve_streams(2.0):
            print(f'{info.name()}  ({info.type()}, {info.channel_count()} voie(s), {info.nominal_srate():g} Hz)  sur {info.hostname()}')
        return
    if not given.server or not given.folder:
        asked.error("il faut l'adresse de WAMA et un dossier")
    token = (Path(given.token_file).read_text(encoding='utf-8-sig').strip() if given.token_file
             else os.environ.get('WAMA_TOKEN') or getpass.getpass('Jeton du compte WAMA : '))

    def open_relay(computer, clock):
        name = re.sub(r'[^\w-]+', '-', '-'.join(filter(None, (given.name, computer)))).strip('-') or 'LSL'
        return Relay(given.server, token, given.folder, name=name, software='LSL', clock=clock, proxy=given.proxy)
    listener, looked, over = Listener(pylsl, open_relay, wanted=given.streams), -math.inf, threading.Event()
    # Ctrl+C se LIT entre deux tours : au milieu d'un paquet, il perdrait ce que LSL a déjà donné et que rien ne garde encore.
    before = signal.signal(signal.SIGINT, lambda *_: over.set())
    print('Écoute. Ctrl+C termine la prise.')
    try:
        while not over.is_set():
            if time.monotonic() - looked >= LOOK_S:
                listener.look()
                looked = time.monotonic()
            if not listener.turn():
                time.sleep(PULL_S)
        print("Fin de la prise : envoi de ce qui reste…")
    except Exception as exc:                       # le disque de ce poste est plein, un dossier retiré…
        print(f"L'enregistrement s'ARRÊTE ({exc!r}). Envoi de ce qui est gardé…")
    signal.signal(signal.SIGINT, before)           # pendant l'envoi de la fin, un second Ctrl+C arrête tout de suite
    left = listener.stop()
    print('WAMA a tout ce que ce poste a gardé.' if not left else "WAMA n'a pas tout. Entiers sur ce poste, à importer : " + ', '.join(map(str, left)))


if __name__ == '__main__':
    main()
