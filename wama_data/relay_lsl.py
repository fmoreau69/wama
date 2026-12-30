"""
LSL (Lab Streaming Layer) branché sur WAMA (2026-12-29, `ROADMAP §32.8`). LSL diffuse déjà : il suffit de l'écouter
d'UN endroit, et rien ne s'installe sur les ordinateurs qui émettent. Le même script sert aux deux endroits :

  * WAMA l'exécute lui-même (`lsl_direct.py`), et ouvre les flux par l'ADRESSE de l'ordinateur : ses annonces, elles, ne
    passent pas la frontière du serveur ;
  * un poste du réseau d'acquisition l'exécute, à côté de `relay.py`, pour garder EN PLUS une copie sur son disque : LSL
    ne renvoie pas ce qui s'est perdu pendant une vraie rupture du réseau.

    python relay_lsl.py --list [--address 192.168.1.20]
    python relay_lsl.py https://wama… D:/prises --token-file D:/cle.txt [--streams EEG regard]

Ctrl+C termine la prise. Un flux qui apparaît plus tard y entre ; un flux qui revient reprend sa place.

Avec LSL, c'est l'ordinateur qui ÉMET un flux qui le date, à sa propre horloge. Un journal n'a qu'une horloge : ce
script ouvre donc une prise PAR ORDINATEUR émetteur, et WAMA les réunit dans une card. Les instants sont passés tels
quels ; l'écart entre l'émetteur et ce poste, que LSL mesure lui-même (`time_correction`), ne sert qu'à dire au
relais quelle heure il est chez l'émetteur.
"""
import argparse
import ctypes
import getpass
import html
import math
import os
import re
import signal
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

try:
    from relay import Progress, Relay
except ImportError:                                # lu par WAMA, dans son paquet
    from wama_data.relay import Progress, Relay

LOOK_S, CORRECT_S, PULL_S, JUMP_S, TELL_S = 10.0, 5.0, 0.05, 1.0, 2.0
#: Les ports où LSL sert ses flux (`BasePort`, `PortRange` : valeurs d'origine de la bibliothèque).
PORTS, DOOR_S, ANNOUNCE_MAX = range(16572, 16604), 2.0, 4 * 1024 * 1024
#: Lancé par WAMA et n'entendant plus rien : la fin.
ALONE_S = 600.0
#: Ce dont LSL est incertain quand il ne le dit pas : « below 1 ms » (documentation de `time_correction`).
LSL_ERROR_S = 0.001


def _announce(address, port):
    """Ce qu'un flux dit de lui à cette porte ; '' : une autre application ; une erreur : personne."""
    try:
        with socket.create_connection((address, port), DOOR_S) as door:
            door.sendall(b'LSL:fullinfo\r\n')
            said, until = b'', time.monotonic() + DOOR_S
            while len(said) < ANNOUNCE_MAX and time.monotonic() < until and (more := door.recv(65536)):
                said += more
    except OSError as exc:
        return exc
    text = said.decode('utf-8', 'replace')
    return text if text.startswith('<?xml') and '<uid>' in text else ''


def announced(address, ports=PORTS):
    """`(annonces, raison)` d'un ordinateur dont on donne l'adresse. Sans annonce, la raison dit où chercher : `unknown` (nom
    introuvable), `quiet` (il répond, LSL n'y diffuse rien), `silent` (rien : mauvaise adresse, éteint, ou pare-feu)."""
    try:
        socket.getaddrinfo(address, None)
    except OSError:
        return [], 'unknown'
    with ThreadPoolExecutor(len(ports)) as doors:
        found = list(doors.map(lambda port: _announce(address, port), ports))
    # Sous Linux un flux répond à deux portes, celle d'IPv6 servant aussi IPv4 : un flux est son `uid`.
    heard = {re.search('<uid>([^<]*)', one)[1]: one for one in found if one and isinstance(one, str)}
    if heard:
        return list(heard.values()), ''
    return [], 'quiet' if any(one == '' or isinstance(one, ConnectionRefusedError) for one in found) else 'silent'


def facts(announce):
    """L'essentiel d'une annonce, lu sans la bibliothèque LSL."""
    def said(tag):
        found = re.search(f'<{tag}>([^<]*)</{tag}>', announce)
        return html.unescape(found[1]).strip() if found else ''
    return {'name': said('name'), 'type': said('type'), 'computer': said('hostname'), 'channels': int(said('channel_count') or 0),
            'rate': float(said('nominal_srate') or 0), 'text': said('channel_format') == 'string'}


class ByAddress:
    """`pylsl`, dont les flux se cherchent à une adresse au lieu de s'attendre du réseau. LSL retrouve un flux perdu par ses
    annonces, qui n'arrivent pas ici : c'est nous qui le rouvrons (`recovers`)."""
    recovers = False

    def __init__(self, lsl, addresses, look=announced):
        self._lsl, self._addresses, self._look, self.reason = lsl, addresses, look, ''

    def __getattr__(self, name):
        return getattr(self._lsl, name)

    def resolve_streams(self, _wait=1.0):
        found = []
        for address in self._addresses:
            heard, self.reason = self._look(address)
            found += [self._info(one, address) for one in heard]
        return found

    def _info(self, announce, address):
        there = socket.gethostbyname(address)
        announce = re.sub(r'<v4address\s*/>|<v4address>[^<]*</v4address>', f'<v4address>{there}</v4address>', announce)
        announce = re.sub(r'<v6(data|service)_port>\d+<', r'<v6\1_port>0<', announce)      # sinon LSL y va, et se fait refuser
        read = self._lsl.lib.lib.lsl_streaminfo_from_xml
        read.restype = ctypes.c_void_p
        return self._lsl.StreamInfo(handle=read(announce.encode('utf-8')))

    def StreamInlet(self, info, recover=False):    # noqa: N802  (le nom est celui de `pylsl`)
        return self._lsl.StreamInlet(info, recover=False)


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
        self.computers, self.ended, self.lost = {}, [], False

    # ── Ce qui se diffuse ────────────────────────────────────────────────────────────────────────────────────
    def look(self, wait=1.0):
        infos = [i for i in self.lsl.resolve_streams(wait) if not self.wanted or i.name().lower() in self.wanted]
        present, self.lost = {i.uid() for i in infos}, False
        for info in infos:
            computer = self.computers.setdefault(info.hostname(), Computer(info.hostname(), self.lsl.local_clock))
            if info.uid() in computer.heard:
                continue
            # LSL rouvre seul un flux relancé, sous un autre numéro : c'est le même, pas un de plus.
            same = next((uid for uid, held in computer.heard.items() if uid not in present and held['who'] == self._who(info)), None)
            if same is not None and getattr(self.lsl, 'recovers', True):
                computer.heard[info.uid()] = computer.heard.pop(same)
                continue
            computer.heard.pop(same, None)
            inlet = self.lsl.StreamInlet(info, recover=bool(info.source_id()))
            try:
                inlet.open_stream(2.0)
            except RuntimeError:
                continue                           # annoncé, mais ne répond pas : redemandé au prochain tour
            computer.heard[info.uid()] = {'inlet': inlet, 'who': self._who(info), 'stream': None, 'info': info, 'unread': 0, 'count': 0,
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
                        held['count'] += len(samples)
                        self._keep(computer, held, samples, stamps)
                        samples, stamps = self._next(computer, held)
                except RuntimeError:
                    del computer.heard[uid]
                    self.lost = True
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

    def heard(self):
        """Ce que ce poste entend, pour qui regarde de loin."""
        return [{'name': held['info'].name(), 'computer': c.name, 'count': held['count']}
                for c in self.computers.values() for held in c.heard.values()]

    def turn(self):
        """Un passage : ce qui est arrivé, puis l'écart des horloges quand il a vieilli."""
        count = self.pull()
        for computer in self.computers.values():
            if computer.relay and self.lsl.local_clock() - computer.asked >= CORRECT_S:
                self.correct(computer)
        return count

    def tidy(self):
        """Retire les journaux que WAMA a en entier : quand c'est lui qui écoute, ils ne servent plus."""
        for relay in [c.relay for c in self.computers.values() if c.relay] + self.ended:
            relay._file.close()
            relay.path.unlink()

    def refused(self):
        """WAMA ne prend plus rien d'aucune prise : jetée sur la page, clé retirée, disque plein."""
        relays = [c.relay for c in self.computers.values() if c.relay]
        return bool(relays) and all(r.failed for r in relays)

    def thrown(self):
        """Ce qui manque à WAMA vient de prises que la personne a jetées sur la page : une fin voulue, pas un échec."""
        missing = [r for r in [c.relay for c in self.computers.values() if c.relay] + self.ended if not r.complete]
        return bool(missing) and all(r.take and getattr(r.failed, 'status', 0) == 404 for r in missing)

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
    asked.add_argument('--token-file', help="fichier qui ne contient que la clé d'envoi (sinon WAMA_TOKEN, sinon demandée)")
    asked.add_argument('--address', nargs='*', default=(), help="adresses des ordinateurs à écouter, quand leurs annonces n'arrivent pas")
    asked.add_argument('--told', action='store_true', help="WAMA écoute lui-même : la fin se demande sur sa page, et ce qu'il a reçu ne se garde pas deux fois")
    asked.add_argument('--streams', nargs='*', default=(), help='noms des flux ; sans cela, tous')
    asked.add_argument('--name', default='', help='nom de la prise')
    asked.add_argument('--proxy', default='', help="proxy pour atteindre WAMA, s'il en faut un")
    asked.add_argument('--list', action='store_true', help='dire ce qui se diffuse, sans rien enregistrer')
    given = asked.parse_args()
    try:
        import pylsl
    except ImportError:
        raise SystemExit('Il manque `pylsl` au Python de ce poste : python -m pip install pylsl')
    lsl = ByAddress(pylsl, given.address) if given.address else pylsl
    if given.list:
        for info in lsl.resolve_streams(2.0):
            print(f'{info.name()}  ({info.type()}, {info.channel_count()} voie(s), {info.nominal_srate():g} Hz)  sur {info.hostname()}')
        return
    if not given.server or not given.folder:
        asked.error("il faut l'adresse de WAMA et un dossier")
    token = (Path(given.token_file).read_text(encoding='utf-8-sig').strip() if given.token_file
             else os.environ.get('WAMA_TOKEN') or getpass.getpass("Clé d'envoi à WAMA : "))
    tell, latest = Progress(given.server, token, given.proxy), ['']

    def said(text):
        latest[0] = text
        print(text, flush=True)

    def open_relay(computer, clock):
        name = re.sub(r'[^\w-]+', '-', '-'.join(filter(None, (given.name, computer)))).strip('-') or 'LSL'
        return Relay(given.server, token, given.folder, name=name, software='LSL', clock=clock, proxy=given.proxy, on_state=said)
    listener, looked, over = Listener(lsl, open_relay, wanted=given.streams, say=said), -math.inf, threading.Event()
    told, alone, failed = -math.inf, time.monotonic(), ''
    # Ctrl+C se LIT entre deux tours : au milieu d'un paquet, il perdrait ce que LSL a déjà donné et que rien ne garde encore.
    before = signal.signal(signal.SIGINT, lambda *_: over.set())
    print('Écoute. Ctrl+C termine la prise.')
    try:
        while not over.is_set():
            if time.monotonic() - looked >= (1.0 if listener.lost else LOOK_S):
                listener.look()
                looked = time.monotonic()
            if time.monotonic() - told >= TELL_S:
                told, heard = time.monotonic(), listener.heard()
                alone = told if heard else alone
                asked_to_stop = tell('listening' if heard else 'searching', latest[0], '' if heard else 'no_stream', heard)
                if given.told and (asked_to_stop or told - alone > ALONE_S or listener.refused()):
                    break
            if not listener.turn():
                time.sleep(PULL_S)
        print("Fin de la prise : envoi de ce qui reste…")
    except Exception as exc:                       # le disque de ce poste est plein, un dossier retiré…
        failed = f"L'enregistrement s'ARRÊTE ({exc!r}). Envoi de ce qui est gardé…"
        said(failed)
    signal.signal(signal.SIGINT, before)           # pendant l'envoi de la fin, un second Ctrl+C arrête tout de suite
    tell('sending', latest[0])
    left = listener.stop()
    print('WAMA a tout ce que ce poste a gardé.' if not left else "WAMA n'a pas tout. Entiers sur ce poste, à importer : " + ', '.join(map(str, left)))
    if given.told and left and not failed and listener.thrown():
        said('Prise jetée sur la page : écoute arrêtée.')
        left = []
    elif given.told and left:                      # personne ne lit cette fenêtre : la page dit où est la suite
        failed = failed or "WAMA n'a pas tout reçu. Entier sur son serveur, à importer par un administrateur : " + ', '.join(map(str, left))
    elif given.told and not failed:                # disque plein : fermer un journal échouerait encore, et tairait la raison
        listener.tidy()
    tell('failed' if failed or left else 'done', failed or latest[0], 'disk' if 'No space' in failed else '')
    return 1 if left else 0


if __name__ == '__main__':
    raise SystemExit(main())
