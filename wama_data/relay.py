"""
Le RELAIS d'un poste d'acquisition vers WAMA (2026-12-29, `ROADMAP §32.8`). Un seul fichier, la bibliothèque
standard de Python et rien d'autre : il se copie sur le poste, où WAMA n'est pas installé.

Fabien : *« l'acquisition doit être locale sur le pc distant + streaming vers WAMA pour être sûr de ne rien
perdre »*. Chaque échantillon s'écrit D'ABORD dans un journal sur le disque du poste (`core/live_log.py` en dit le
format), et l'envoi LIT CE JOURNAL : le réseau peut manquer une seconde ou une heure, ce qui n'est pas parti est
sur le disque et part ensuite, à sa place. WAMA refuse un trou et ignore ce qu'il a déjà.

    relay = Relay('https://wama…', jeton, 'D:/prises', clock=horloge_de_la_source)
    speed = relay.stream('speed', [('value', 'm/s')], rate=100)
    …
    relay.start()
    speed.push(12.7, at=instant_donné_par_la_source)
    …
    relay.stop()              # facultatif : quand les données cessent, WAMA garde ce qu'il a reçu

WAMA est sur le réseau local : le relais y va en direct et ignore le proxy du poste, qui sert à en sortir et ne
saurait pas l'atteindre. S'il en faut un, `proxy='http://…'`.

`clock` : l'horloge qui date les échantillons (LSL : `pylsl.local_clock` ; celle du système : `time.time`), en
secondes, exigée dès qu'une source date ses données : supposée, un écart passerait en silence. Son attribut `error`, si elle
en a un, est ce dont elle-même est incertaine (secondes) : il s'ajoute à l'erreur de chaque mesure. Le relais mesure son écart
avec celle de WAMA pendant toute la prise et l'écrit dans le journal ; il ne corrige aucun instant. Ce que
le poste date lui-même à la réception l'est par une horloge qu'une remise à l'heure en pleine prise ne fait pas sauter.

Deux logiciels ont déjà leur branchement, à copier à côté de ce fichier : `relay_lsl.py` (LSL) et `relay_rtmaps.py` (RTMaps).

Un poste ENVOIE à WAMA ; WAMA ne se connecte jamais à un poste, n'y lance et n'y arrête rien.

Le relais relancé ouvre une AUTRE prise : ce que l'ancien n'avait pas envoyé est dans son journal, à importer.
"""
import contextlib
import itertools
import json
import math
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PACKET = 4 * 1024 * 1024
SEND_EVERY_S, CLOCK_EVERY_S, CLOCK_TRIES = 1.0, 10.0, 5
RETRY_S = (1, 2, 5, 10, 30)
#: Ce que réessayer ne changera pas : l'envoi s'arrête, l'enregistrement du poste continue.
FINAL = (301, 302, 303, 307, 308, 400, 401, 403, 404, 413, 422, 507)
#: Au-delà, l'instant d'un échantillon et l'horloge du relais ne sont pas la même horloge.
OTHER_CLOCK_S = 60
_STARTED = time.time() - time.perf_counter()


def steady_clock():
    return _STARTED + time.perf_counter()


class Refused(Exception):
    def __init__(self, status, message, expected=None):
        super().__init__(message)
        self.status, self.expected = status, expected


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Un envoi redirigé deviendrait une simple lecture : rien n'arriverait, et rien ne le dirait."""

    def redirect_request(self, *args):
        return None


def ask_wama(opener, server, token, path, data, content_type, timeout=30):
    """`(état HTTP, réponse lue, heure de WAMA ou None)`. Lève `OSError` quand le réseau manque."""
    asked = urllib.request.Request(f'{server}/api/v1/takes/{path}', data=data, method='POST', headers={
        'Authorization': f'Token {token}', 'Content-Type': content_type})
    try:
        with opener.open(asked, timeout=timeout) as answer:
            status, headers, body = answer.status, answer.headers, answer.read()
    except urllib.error.HTTPError as exc:
        status, headers, body = exc.code, exc.headers, exc.read()
    try:
        said = json.loads(body)
    except ValueError:
        said = {}
    if status in (301, 302, 303, 307, 308):
        said = {'error': f"WAMA est à une autre adresse : {headers.get('Location')}"}
    now = headers.get('Wama-Time')
    return status, said, float(now) if now else None


def direct_opener(proxy=''):
    return urllib.request.build_opener(
        urllib.request.ProxyHandler({'http': proxy, 'https': proxy} if proxy else {}), _NoRedirect())


class Progress:
    """Dit à WAMA où ce poste en est, pour que la page guide la personne. Ne gêne jamais l'enregistrement : sans réseau, ou
    avec le jeton d'un compte au lieu de la clé d'un poste, rien n'est dit. Rend True quand WAMA demande la fin.

    Elle se dit entre deux lectures des appareils : sans réponse, elle n'attend que `WAIT_S`, et la même étape ne se redit
    pas avant `AGAIN_S`."""
    WAIT_S, AGAIN_S = 5, 10          # à eux deux, sous les 20 s où la page dirait le poste muet

    def __init__(self, server, token, proxy=''):
        self._to = direct_opener(proxy), server.rstrip('/'), token
        self.status, self._unheard = None, ('', 0.0)

    def __call__(self, phase, said='', code='', streams=()):
        if self._unheard[0] == phase and time.monotonic() < self._unheard[1]:
            return False
        try:
            self.status, answer, _now = ask_wama(*self._to, 'progress/', json.dumps(
                {'phase': phase, 'said': said, 'code': code, 'streams': list(streams)}).encode('utf-8'), 'application/json', self.WAIT_S)
        except (OSError, ValueError) as exc:
            self.status, self._unheard = exc, (phase, time.monotonic() + self.AGAIN_S)
            return False
        return isinstance(answer, dict) and answer.get('stop') is True


class Stream:
    """Un flux : `push(valeurs, at=instant)`. Sans `at`, la source ne date pas ses données : le poste les date à
    leur arrivée, et le journal le dit. `sequence` : le numéro que la SOURCE donne (flux déclaré `numbered`)."""

    def __init__(self, relay, rank, stamped, name, width, numbered=False):
        self._relay, self._rank, self._stamped, self._sequence, self._numbered = relay, rank, stamped, 0, numbered
        self._name, self._width, self._warned = name, width, False

    def push(self, *values, at=None, sequence=None):
        if (at is None) != (self._stamped == 'reception'):
            raise ValueError("un flux est daté par sa source ou à la réception, jamais tantôt l'un tantôt l'autre")
        if (sequence is not None) != self._numbered:
            raise ValueError("un flux est numéroté par sa source (`numbered=True`) ou ne l'est pas, jamais tantôt l'un tantôt l'autre")
        if len(values) != self._width:
            raise ValueError(f'« {self._name} » : {len(values)} valeur(s) pour {self._width} colonne(s) déclarée(s)')
        apart = 0 if at is None else abs(at - self._relay.clock())
        if apart > OTHER_CLOCK_S and not self._warned:
            self._warned = True
            told = (f"« {self._name} » est daté à {apart:.0f} s de l'horloge donnée au relais (`clock=`) : livré en "
                    "retard, ou daté par une autre horloge. Sa place est à vérifier.")
            self._relay.note(told)
            self._relay.on_state(told)
        with self._relay._writing:
            self._sequence = self._sequence + 1 if sequence is None else int(sequence)
            self._relay._write([self._rank, self._sequence, self._relay.clock() if at is None else float(at),
                                [None if isinstance(v, float) and not math.isfinite(v) else v for v in values]])


class Relay:
    def __init__(self, server, token, folder, *, name='donnees', software='', clock=None, on_state=None,
                 proxy=''):
        self.server, self.token, self.name, self.clock = server.rstrip('/'), token, name, clock or steady_clock
        self._clock_given = clock is not None
        self.on_state = on_state or print
        self._opener = direct_opener(proxy)
        Path(folder).mkdir(parents=True, exist_ok=True)
        born = f"{time.strftime('%Y%m%d-%H%M%S')}_{name}"
        for rank in itertools.count(1):              # deux prises du même nom peuvent naître la même seconde
            self.path = Path(folder) / f"{born}{f'-{rank}' if rank > 1 else ''}.wlive"
            with contextlib.suppress(FileExistsError):
                self._file = open(self.path, 'xb')
                break
        self._writing, self._ending, self._thread = threading.RLock(), threading.Event(), None
        self._streams, self.take, self.sent, self.failed, self.complete = 0, None, 0, None, False
        self._write({'wlive': 1, 'software': software})

    # ── Le journal du poste ──────────────────────────────────────────────────────────────────────────────────
    def _write(self, fact):
        with self._writing:
            self._file.write(json.dumps(fact, ensure_ascii=False, separators=(',', ':')).encode('utf-8') + b'\n')
            self._file.flush()

    def note(self, text):
        """Ce que la personne qui ouvrira la prise dans WAMA doit savoir : répété au ▶ de la card."""
        self._write({'said': text})

    def stream(self, name, columns, *, rate=None, type='timeseries', stamped='source', numbered=False):
        """Déclare un flux — `columns` : `[(mesure, unité)]`, ou `[mesure]` —, avant ou pendant la prise. `numbered` : la
        source numérote ses échantillons ; sans cela, ce qu'elle perd avant ce poste ne se voit pas, et c'est écrit."""
        if stamped != 'reception' and not self._clock_given:
            raise ValueError(f'« {name} » est daté par sa source : dire par quelle horloge (`Relay(clock=…)`)')
        columns = [[c, ''] if isinstance(c, str) else list(c) for c in columns]
        with self._writing:
            self._write({'stream': {'name': name, 'columns': columns, 'rate': rate, 'type': type, 'stamped': stamped,
                                    'numbered': numbered}})
            self._streams += 1
            return Stream(self, self._streams - 1, stamped, name, len(columns), numbered)

    # ── WAMA ─────────────────────────────────────────────────────────────────────────────────────────────────
    def request(self, path, data, content_type):
        return ask_wama(self._opener, self.server, self.token, path, data, content_type)

    def _ask(self, path, data=b'', content_type='application/octet-stream'):
        """`(réponse, mesure d'horloge ou None)`."""
        asked, left = time.perf_counter(), self.clock()
        status, said, now = self.request(path, data, content_type)
        back, trip = self.clock(), time.perf_counter() - asked      # une horloge à gros grain ne voit pas l'aller-retour
        said = said if isinstance(said, dict) else {}
        if status >= 300:
            raise Refused(status, said.get('error') or f'WAMA a répondu {status}', said.get('expected'))
        return said, None if now is None else ((left + back) / 2, now, max(back - left, trip) / 2 if back >= left else -1)

    def _packet(self, data):
        return self._ask(f'{self.take}/1/?offset={self.sent}', data)

    def measure_clock(self):
        """L'écart des deux horloges, par le plus court de quelques allers-retours : son erreur en est la moitié."""
        found = [m for _said, m in (self._packet(b'') for _ in range(CLOCK_TRIES)) if m and m[2] >= 0]
        if found:
            there, here, error = min(found, key=lambda m: m[2])
            with contextlib.suppress(OSError):       # un disque plein n'empêche pas d'envoyer ce qui y est
                self._write({'clock': [there, here, error + getattr(self.clock, 'error', 0.0)]})

    def _open(self):
        said, _measure = self._ask('', json.dumps({'sources': [
            {'kind': 'data', 'label': self.name, 'extension': '.wlive'}]}).encode('utf-8'), 'application/json')
        self.take = said['take']

    def send(self):
        """Envoie ce que WAMA n'a pas encore du journal tel qu'il est MAINTENANT : une source rapide l'allonge pendant
        l'envoi, et l'horloge doit continuer d'être mesurée."""
        end = self.path.stat().st_size
        with open(self.path, 'rb') as log:
            while self.sent < end:
                log.seek(self.sent)
                data = log.read(min(PACKET, end - self.sent))
                try:
                    self.sent = self._packet(data)[0]['size']
                except Refused as exc:
                    if exc.status != 409 or exc.expected in (None, self.sent):
                        raise
                    self.sent = exc.expected

    # ── La prise ─────────────────────────────────────────────────────────────────────────────────────────────
    def start(self):
        self._thread = threading.Thread(target=self._run, name='wama-relay', daemon=True)
        self._thread.start()

    def _run(self):
        tries, measured = 0, None
        while self.failed is None:
            ending = self._ending.is_set()
            try:
                if self.take is None:
                    self._open()
                since = math.inf if measured is None else time.monotonic() - measured
                if since >= CLOCK_EVERY_S or (ending and since >= SEND_EVERY_S):     # la fin a la sienne aussi
                    self.measure_clock()
                    measured = time.monotonic()
                self.send()
                if tries:
                    self.on_state('WAMA répond de nouveau : tout ce qui attendait est parti.')
                tries = 0
                if ending:
                    self._ask(f'{self.take}/finish/', b'{}', 'application/json')
                    self.complete = True
                    return
            except Refused as exc:
                if exc.status == 409 and exc.expected not in (None, self.sent):
                    self.sent = exc.expected       # WAMA a moins que ce qu'il avait dit : on repart de là
                    continue
                if exc.status in FINAL:
                    self.failed = exc
                    self.on_state(f"WAMA n'en prend pas plus ({exc}). L'enregistrement continue sur ce poste : {self.path}")
                    return
                if not tries:
                    self.on_state(f"WAMA ne prend rien pour l'instant ({exc}). L'enregistrement continue sur ce poste, l'envoi reprendra seul.")
                tries += 1
            except Exception as exc:               # réseau, réponse coupée ou inattendue : l'envoi ne meurt jamais
                if not tries:
                    self.on_state(f"WAMA ne répond pas ({exc!r}). L'enregistrement continue sur ce poste, l'envoi reprendra seul.")
                tries += 1
            self._ending.wait(SEND_EVERY_S if not tries else RETRY_S[min(tries, len(RETRY_S)) - 1])
            if tries and self._ending.is_set():
                time.sleep(0.2)

    def stop(self, wait=60):
        """La fin de l'enregistrement, après le dernier `push` : ce qui reste part, `wait` secondes au plus. Rend True quand WAMA a tout ;
        sinon le journal du poste (`path`) est entier, et s'importe dans WAMA comme un fichier."""
        self._ending.set()
        if self._thread:
            self._thread.join(wait)
        with self._writing:
            try:
                self._file.flush()
            except OSError as exc:                 # disque plein : `return` quand même, un autre relais attend sa fin
                self.on_state(f"Les dernières données ne tiennent pas sur le disque de ce poste ({exc}) : elles sont perdues.")
        return self.complete and self.sent == self.path.stat().st_size
