"""
Un MIDI multi-pistes → une partition ABC LISIBLE (2026-10-16, la « Partition complète » du composer).

Commune à tout moteur de la tâche `audio-to-midi` (`MidiExtractionBackend`) : le moteur rend des
notes, la NOTATION est d'ici — la page d'édition grave l'ABC (abcjs) et le cale sur l'audio par
les REPÈRES que la notation y note (`score_timing`, 2026-11-15 : l'instant de chaque barre dans
l'audio ; l'intro écrite en mesures de silence). Décision de Fabien (veille du 2026-10-16, point d) :
une brique à nous plutôt que MuseScore 4 — pas de binaire hôte, et le format que la page lit déjà.

Ce qu'elle écrit :
  • UNE voix par instrument, nommée comme sa piste ; le PIANO sur deux portées liées par une
    accolade (`%%score {…}`), coupées au do du milieu ; la BATTERIE sur une portée de percussion
    (`clef=perc`, têtes en croix pour charleston et cymbales — `%%percmap`) ;
  • quantifiée sur la double croche (`grid` pas par noire) au tempo du MIDI — un MIDI de
    MuScriptor est à tempo constant, la mesure 1 au temps 0 ;
  • polyphonie d'une voix en ACCORDS, une note qui continue au-delà d'un découpage LIÉE (`-`),
    une durée non écrivable découpée en valeurs usuelles liées ;
  • altérations en dièses, la règle ABC respectée : une altération vaut jusqu'à la barre, donc un
    bécarre (`=`) est écrit quand la même note revient naturelle dans la mesure.
Elle ne devine PAS la tonalité (`K:C`, altérations écrites) : la partition extraite (SheetSage2) la
porte, celle-ci rend ce qui sonne.

Le fichier se lit par `read_midi`, la LECTURE MIDI commune : le moteur YuE2 la consomme aussi
(`yue2_3b_backend._midi_events`, une partition MIDI ramenée à sa ligne mélodique).
"""
from __future__ import annotations

import io

#: Classe de hauteur → (lettre, dièse ?) — on écrit en dièses (`K:C`).
_PITCH_CLASSES = [('C', False), ('C', True), ('D', False), ('D', True), ('E', False), ('F', False),
                  ('F', True), ('G', False), ('G', True), ('A', False), ('A', True), ('B', False)]

#: Batterie General MIDI → ligne de la portée de percussion (note ABC). Charleston et cymbales
#: reçoivent une tête en croix (`%%percmap`).
_DRUM_LINES = {
    35: 'F', 36: 'F',                                   # grosse caisse
    37: 'c', 38: 'c', 39: 'c', 40: 'c',                 # caisse claire, rim, clap
    41: 'A', 43: 'A', 45: 'B', 47: 'B', 48: 'd', 50: 'e',   # toms, du grave à l'aigu
    42: 'g', 44: 'g', 46: 'g',                          # charleston
    49: 'a', 51: 'f', 52: 'a', 53: 'f', 55: 'a', 57: 'a', 59: 'f',  # cymbales
}
#: Ligne → son General MIDI qui la représente (`%%percmap <ligne> <numéro MIDI> [tête]` : abcjs
#: attend un NUMÉRO de 35 à 81 ou son nom, relu dans sa source le 2026-10-16), et les lignes à
#: tête en croix.
_DRUM_SOUNDS = {'F': 36, 'c': 38, 'A': 45, 'B': 47, 'd': 48, 'e': 50, 'g': 42, 'a': 49, 'f': 51}
_DRUM_CROSS = ('g', 'a', 'f')
#: Les sons General MIDI joués avec une tête en croix : ceux que `_DRUM_LINES` range sur une ligne
#: en croix (charleston, cymbales).
CROSS_SOUNDS = frozenset(sound for sound, line in _DRUM_LINES.items() if line in _DRUM_CROSS)

#: Les noms qu'une LÉGENDE de batterie imprime (« Drum Key », 2026-11-09) → le nom retenu et son
#: son General MIDI. La légende décide quelle ligne de la portée porte quel instrument ; ce lexique
#: ne sert qu'à RECONNAÎTRE le mot (une lecture OCR approchée comprise : « Snarei Drum ») et à en
#: donner le son. Un mot inconnu garde son nom, sans son.
DRUM_NAMES = {
    'Bass Drum': (36, ('bass drum', 'kick', 'kick drum', 'grosse caisse')),
    'Snare Drum': (38, ('snare drum', 'snare', 'caisse claire')),
    'Cross Stick': (37, ('cross stick', 'crosstick', 'side stick', 'rim click')),
    'Rimshot': (40, ('rimshot', 'rim shot')),
    'Hi-Hat': (42, ('hi hat', 'hihat', 'closed hi hat', 'charleston', 'charley')),
    'Open Hi-Hat': (46, ('open hi hat', 'open hihat', 'charleston ouvert')),
    'Hi-Hat Pedal': (44, ('hi hat pedal', 'pedal hi hat', 'hi hat foot', 'foot hi hat',
                          'charleston au pied')),
    'Crash Cymbal': (49, ('crash cymbal', 'crash', 'cymbale crash')),
    'Ride Cymbal': (51, ('ride cymbal', 'ride', 'cymbale ride')),
    'Ride Bell': (53, ('ride bell', 'bell', 'cloche')),
    'China Cymbal': (52, ('china cymbal', 'china', 'chinese cymbal')),
    'Splash Cymbal': (55, ('splash cymbal', 'splash')),
    'Cowbell': (56, ('cowbell', 'cloche de vache')),
    'Tambourine': (54, ('tambourine', 'tambourin')),
    'Tom-Toms': (47, ('tom toms', 'tom tom', 'toms', 'tom')),
    'High Tom': (50, ('high tom', 'hi tom', 'tom 1', 'tom aigu')),
    'Mid Tom': (47, ('mid tom', 'middle tom', 'tom 2', 'tom medium')),
    'Low Tom': (45, ('low tom', 'tom 3', 'tom grave')),
    'Floor Tom': (41, ('floor tom', 'tom basse', 'tom de sol')),
}
#: Les toms, du plus aigu au plus grave : une famille « Tom-Toms » qui couvre plusieurs lignes en
#: reçoit un par ligne, la plus haute ligne le plus aigu.
TOM_SOUNDS = (50, 48, 47, 45, 43, 41)
#: Ressemblance minimale d'un mot lu avec un nom du lexique (`difflib`), en deçà : inconnu.
DRUM_NAME_CUTOFF = 0.8


def _drum_words(text: str) -> str:
    return ' '.join(''.join(ch if ch.isalnum() else ' ' for ch in (text or '').lower()).split())


def drum_sound(label: str):
    """`(nom, son General MIDI)` d'un instrument de batterie que nomme `label` (`DRUM_NAMES`), ou
    `(label nettoyé, None)` pour un mot que le lexique ne reconnaît pas."""
    import difflib
    words = _drum_words(label)
    aliases = {alias: name for name, (_sound, names) in DRUM_NAMES.items() for alias in names}
    match = aliases.get(words) or next(iter(
        aliases[a] for a in difflib.get_close_matches(words, aliases, n=1, cutoff=DRUM_NAME_CUTOFF)), None)
    if not match:
        return ' '.join((label or '').split()), None
    return match, DRUM_NAMES[match][0]
#: Valeurs écrivables, en pas de grille (double croche → ronde), de la plus longue à la plus courte.
_WRITABLE = (16, 12, 8, 6, 4, 3, 2, 1)
#: Un instrument de clavier : deux portées (main droite / main gauche).
_KEYBOARD_WORDS = ('piano', 'keyboard', 'clavier', 'harpsichord', 'organ', 'orgue')
#: Libellés AFFICHÉS des pistes (la langue de l'interface est le français) : le vocabulaire fermé
#: des 35 groupes d'instruments de MuScriptor (`MT3_FULL_PLUS`, relu le 2026-10-16), et depuis le
#: 2026-11-12 les PISTES des séparateurs de sources (Demucs : `vocals`, `bass`, `guitar`, `piano`,
#: `other` — `drums` y était déjà) : un instrument se nomme à un seul endroit, qu'un moteur
#: l'écrive ou le sépare ; un nom inconnu s'affiche tel quel, capitalisé.
INSTRUMENT_LABELS = {
    'vocals': 'Voix', 'bass': 'Basse', 'guitar': 'Guitare', 'piano': 'Piano', 'other': 'Autres',
    'acoustic bass': 'Contrebasse jazz', 'acoustic guitar': 'Guitare acoustique',
    'acoustic piano': 'Piano', 'baritone sax': 'Saxophone baryton', 'bassoon': 'Basson',
    'brass section': 'Cuivres', 'cello': 'Violoncelle', 'chromatic percussion': 'Percussions à clavier',
    'clarinet': 'Clarinette', 'clean electric guitar': 'Guitare électrique',
    'contrabass': 'Contrebasse', 'distorted electric guitar': 'Guitare saturée',
    'drums': 'Batterie', 'electric bass': 'Basse électrique', 'electric piano': 'Piano électrique',
    'english horn': 'Cor anglais', 'flutes': 'Flûtes', 'french horn': 'Cor', 'oboe': 'Hautbois',
    'orchestra hit': 'Coup d’orchestre', 'orchestral harp': 'Harpe', 'organ': 'Orgue',
    'soprano and alto sax': 'Saxophone', 'string ensemble': 'Cordes', 'synth lead': 'Synthé solo',
    'synth pad': 'Nappe de synthé', 'synth strings': 'Cordes synthétiques',
    'tenor sax': 'Saxophone ténor', 'timpani': 'Timbales', 'trombone': 'Trombone',
    'trumpet': 'Trompette', 'tuba': 'Tuba', 'viola': 'Alto', 'violin': 'Violon', 'voice': 'Voix',
}


def instrument_label(name: str) -> str:
    """Le libellé français d'une piste nommée par le moteur (`INSTRUMENT_LABELS`)."""
    key = (name or '').strip().replace('_', ' ').lower()
    return INSTRUMENT_LABELS.get(key) or (name or '').strip().capitalize()


def instrument_keys(text: str) -> list:
    """Les clés d'instruments d'une liste TAPÉE (« Batterie, cordes, piano ») — la même table, lue
    à l'envers (2026-11-13, les pistes demandées à un séparateur par requête) : un libellé français
    connu donne sa clé (« Cordes » → `string ensemble`), le premier du vocabulaire quand deux clés
    le partagent ; un nom inconnu est gardé tel quel, en minuscules — un modèle par requête sait le
    lire. La découpe est celle des listes de parties (`derived_cards.part_names` : virgule,
    point-virgule, retour à la ligne) ; doublons retirés."""
    from wama.common.utils.derived_cards import part_names
    by_label = {}
    for key, label in INSTRUMENT_LABELS.items():
        by_label.setdefault(label.lower(), key)
    keys = []
    for raw in part_names(text):
        word = raw.lower()
        key = word if word in INSTRUMENT_LABELS else by_label.get(word, word)
        if key not in keys:
            keys.append(key)
    return keys


class MidiPart:
    """Une partie du MIDI — une piste et un canal : son nom (`track_name`), batterie ou non (canal
    10), ses notes `(début, fin, hauteur)` en TICKS ; et depuis le 2026-11-08 (question de Fabien :
    « récupère-t-on bien toutes les informations MIDI nécessaires ? ») son INSTRUMENT General MIDI
    (`program`, le premier `program_change` de son canal, None sans) et la VÉLOCITÉ de chaque note
    (`velocities`, alignée sur `notes`) — ce qui fait les nuances."""
    __slots__ = ('name', 'is_drum', 'notes', 'program', 'velocities')

    def __init__(self, name: str, is_drum: bool, notes: list, program=None, velocities=None):
        self.name, self.is_drum, self.notes = name, is_drum, notes
        self.program = program
        self.velocities = list(velocities) if velocities is not None else [64] * len(notes)


class MidiSong:
    """Ce qu'un fichier MIDI déclare, lu une fois (`read_midi`) : la base de temps, la carte des
    tempos `[(tick, µs par noire)]`, la PREMIÈRE mesure et la PREMIÈRE tonalité déclarées (None
    sinon), les marqueurs et les parties qui ont des notes."""

    def __init__(self, ticks_per_beat: int, tempi: list, meter, key, markers: list, parts: list):
        self.ticks_per_beat, self.tempi, self.meter, self.key = ticks_per_beat, tempi, meter, key
        self.markers, self.parts = markers, parts

    def quarters(self, tick) -> float:
        """Un instant en noires écrites (la grille du MIDI, quel que soit son tempo)."""
        return tick / self.ticks_per_beat

    def seconds(self, tick) -> float:
        """Un instant en secondes, à travers la carte des tempos (120 à la noire avant le 1er)."""
        total, last, tempo = 0.0, 0, 500000
        for at, value in self.tempi:
            if at >= tick:
                break
            total += (at - last) * tempo / (self.ticks_per_beat * 1e6)
            last, tempo = at, value
        return total + (tick - last) * tempo / (self.ticks_per_beat * 1e6)


def read_midi(source) -> MidiSong:
    """La LECTURE MIDI commune (2026-10-16) — un chemin ou des octets → `MidiSong`, par `mido`.

    Extraite au second consommateur, comme son premier l'annonçait : le moteur YuE2 qui suit une
    partition MIDI (`yue2_3b_backend._midi_events`) et la notation d'ici. Une partie par PISTE ET
    CANAL (un MIDI de type 0 porte tous ses instruments dans une seule piste) ; une note commence
    à un `note_on` de vélocité non nulle et finit au `note_off` (ou `note_on` à 0) suivant."""
    import mido

    song = (mido.MidiFile(file=io.BytesIO(source)) if isinstance(source, (bytes, bytearray))
            else mido.MidiFile(str(source)))
    tempi, meter, key, markers, tick = [], None, None, [], 0
    for msg in mido.merge_tracks(song.tracks):
        tick += msg.time
        if msg.type == 'set_tempo':
            # Un tempo RÉPÉTÉ d'une piste à l'autre (MuScriptor le recopie pour MuseScore) n'en
            # est pas un nouveau.
            if not tempi or tempi[-1][1] != msg.tempo:
                tempi.append((tick, msg.tempo))
        elif msg.type == 'time_signature' and meter is None:
            meter = (msg.numerator, msg.denominator)
        elif msg.type == 'key_signature' and key is None:
            key = msg.key
        elif msg.type == 'marker':
            markers.append(msg.text)
    parts = []
    for track in song.tracks:
        name, tick, started, by_channel, programs = '', 0, {}, {}, {}
        for msg in track:
            tick += msg.time
            if msg.type == 'track_name' and not name:
                name = msg.name
            elif msg.type == 'program_change':
                programs.setdefault(msg.channel, msg.program)
            elif msg.type in ('note_on', 'note_off'):
                slot = (msg.channel, msg.note)
                if msg.type == 'note_on' and msg.velocity > 0:
                    started.setdefault(slot, []).append((tick, msg.velocity))
                elif slot in started:
                    # Une fin ferme toutes les attaques ouvertes de cette hauteur SAUF celles de
                    # cet instant : une note re-frappée au tick où la précédente finit commence
                    # là (la règle de pretty_midi ; garder la seule 1re attaque perdait la note,
                    # mesuré le 2026-10-16 sur des MIDI écrits par MuScriptor).
                    keep = [s for s in started[slot] if s[0] == tick]
                    closing = [s for s in started[slot] if s[0] != tick]
                    by_channel.setdefault(msg.channel, []).extend(
                        (s, tick, msg.note, velocity) for s, velocity in closing)
                    if closing and keep:
                        started[slot] = keep
                    else:
                        del started[slot]
        for channel, notes in sorted(by_channel.items()):
            notes = sorted(notes)
            parts.append(MidiPart(name.strip(), channel == 9, [n[:3] for n in notes],
                                  program=programs.get(channel), velocities=[n[3] for n in notes]))
    return MidiSong(song.ticks_per_beat or 480, tempi, meter, key, markers, parts)


def abc_pitch(pitch: int) -> tuple:
    """(lettre ABC avec octave, dièse ?) d'une hauteur MIDI : 60 → ('C', False), 73 → ('c', True)."""
    letter, sharp = _PITCH_CLASSES[pitch % 12]
    octave = pitch // 12 - 5                      # 0 = l'octave du do du milieu
    if octave >= 1:
        return letter.lower() + "'" * (octave - 1), sharp
    return letter + ',' * (-octave), sharp


def split_length(steps: int) -> list:
    """Une durée en pas découpée en valeurs écrivables (la plus longue d'abord)."""
    out, left = [], int(steps)
    while left > 0:
        part = next(v for v in _WRITABLE if v <= left)
        out.append(part)
        left -= part
    return out


def _length(steps: int) -> str:
    return '' if steps == 1 else str(steps)


#: Vélocité MIDI moyenne d'une mesure → nuance écrite (la plus faible dont le seuil la dépasse) —
#: une décoration ABC que la gravure montre ET que le synthétiseur d'abcjs joue (2026-11-08).
_DYNAMICS = ((36, 'pp'), (52, 'p'), (68, 'mp'), (84, 'mf'), (100, 'f'), (128, 'ff'))


def dynamic_of(velocity: float) -> str:
    """La nuance écrite d'une vélocité MIDI moyenne (`_DYNAMICS`)."""
    return next(mark for limit, mark in _DYNAMICS if velocity < limit)


class _Voice:
    def __init__(self, vid: str, name: str, clef: str, notes: list, drum: bool = False,
                 program=None, attacks=()):
        self.id, self.name, self.clef, self.notes, self.drum = vid, name, clef, notes, drum
        # L'instrument General MIDI de la voix, et ses attaques `(pas, hauteur, vélocité)` — d'où
        # ses nuances (2026-11-08).
        self.program, self.attacks = program, list(attacks)

    def playback(self) -> list:
        """Les lignes qui disent au synthétiseur d'abcjs QUOI jouer pour cette voix : son
        instrument (`%%MIDI program`), ou le canal de la batterie (`%%MIDI channel 10`)."""
        if self.drum:
            return ['%%MIDI channel 10']
        return [f'%%MIDI program {self.program}'] if self.program is not None else []

    def place(self, bar_steps: int) -> None:
        """Range une fois notes et attaques par mesure : relire toute la voix à chaque mesure coûtait
        mesures × notes (17 s sur un MIDI de 770 Ko, mesuré le 2026-11-10, et la page le lit)."""
        self.bars, self.heard = {}, {}
        for note in self.notes:
            for bar in range(note[0] // bar_steps, (note[1] - 1) // bar_steps + 1):
                self.bars.setdefault(bar, []).append(note)
        for step, _pitch, velocity in self.attacks:
            self.heard.setdefault(step // bar_steps, []).append(velocity)

    def dynamic(self, bar: int):
        """La nuance de la mesure `bar` — la moyenne des vélocités de ses attaques ; None sans attaque."""
        heard = self.heard.get(bar)
        return dynamic_of(sum(heard) / len(heard)) if heard else None

    def header(self) -> str:
        # La main gauche d'un clavier ne se nomme pas : l'accolade porte le nom, une fois.
        name = '' if self.id.endswith('L') else self.name
        return f'V:{self.id} clef={self.clef} name="{name}" snm="{name[:12]}"'


def _quantize(notes, to_steps) -> list:
    """`[(début, fin, hauteur)]` en pas de grille (`to_steps` : ticks MIDI → pas, réel) ; une
    note dure au moins un pas."""
    out = []
    for start_tick, end_tick, pitch in notes:
        start = int(round(to_steps(start_tick)))
        end = max(start + 1, int(round(to_steps(end_tick))))
        out.append((start, end, int(pitch)))         # négatif possible : `midi_to_abc` décale
    return out


def bar_offset_of(markers) -> float:
    """Le décalage (s) qu'un moteur a ajouté pour poser la mesure 1 sur un temps fort — marqueur
    `…bar_offset=<s>` (convention de MuScriptor, lue sans le nommer) ; 0 s'il n'y en a pas.
    Temps de l'audio ≈ temps du MIDI − ce décalage (à la latence d'attaque près, < 25 ms)."""
    import re
    for text in markers:
        found = re.search(r'bar_offset=([-0-9.]+)', text or '')
        if found:
            return float(found.group(1))
    return 0.0


#: Le marqueur qui dit où tombe le premier TEMPS FORT de l'audio (s) — posé par un moteur qui le
#: connaît sans avoir trouvé de tempo constant (MuScriptor, 2026-10-26), lu ici pour caler la
#: mesure 1. Une convention de CE module : il l'écrit (`mark_downbeat`) et la lit (`downbeat_of`).
DOWNBEAT_MARKER = 'downbeat='


def mark_downbeat(midi_bytes: bytes, seconds: float) -> bytes:
    """Le MIDI avec son marqueur de premier temps fort (`DOWNBEAT_MARKER`, en secondes d'audio)."""
    import mido

    song = mido.MidiFile(file=io.BytesIO(midi_bytes))
    song.tracks[0].insert(0, mido.MetaMessage('marker', text=f'{DOWNBEAT_MARKER}{seconds:.3f}', time=0))
    out = io.BytesIO()
    song.save(file=out)
    return out.getvalue()


def downbeat_of(markers):
    """L'instant (s) du premier temps fort que dit un marqueur `downbeat=<s>`, None sinon."""
    for text in markers:
        if (text or '').startswith(DOWNBEAT_MARKER):
            try:
                return float(text[len(DOWNBEAT_MARKER):])
            except ValueError:
                return None
    return None


def played_beat_steps(beat_times, grid: int, offset: float):
    """`(secondes MIDI → pas)` sur les temps JOUÉS : une note se place entre les deux temps de
    l'audio qui l'encadrent, au prorata, puis en pas de `grid` par temps. Les temps sont comptés
    par leur RANG (`audio_rhythm.beat_ranks` : un temps manqué par le suivi ne décale plus la
    suite d'un temps) ; au-delà des temps connus, leur intervalle (`beat_period`) prolonge la
    grille — le tempo rendu est le sien (2026-11-15 : la médiane rendait 89 pour 90,1)."""
    import numpy as np
    from .audio_rhythm import beat_period, beat_ranks
    ranks, beats = beat_ranks(beat_times)
    ibi = beat_period(beat_times)
    index = ranks.astype(float)

    def to_steps(t: float) -> float:
        audio = t - offset
        if audio <= beats[0]:
            position = index[0] + (audio - beats[0]) / ibi
        elif audio >= beats[-1]:
            position = index[-1] + (audio - beats[-1]) / ibi
        else:
            position = float(np.interp(audio, beats, index))
        return position * grid
    return to_steps, 60.0 / ibi


def played_beat_time(beat_times, grid: int, lead: int = 0):
    """L'inverse de `played_beat_steps` : `(pas écrit → secondes d'AUDIO)`, la grille des temps
    joués lue à l'envers, par les mêmes rangs. `lead` : les pas de l'anacrouse ajoutés devant le
    premier temps fort (`midi_to_abc`)."""
    import numpy as np
    from .audio_rhythm import beat_period, beat_ranks
    ranks, beats = beat_ranks(beat_times)
    ibi = beat_period(beat_times)
    index = ranks.astype(float)

    def at(step: float) -> float:
        position = (step - lead) / grid
        if position <= index[0]:
            return float(beats[0] + (position - index[0]) * ibi)
        if position >= index[-1]:
            return float(beats[-1] + (position - index[-1]) * ibi)
        return float(np.interp(position, index, beats))
    return at


def _bar_tokens(notes, bar_start: int, bar_steps: int, drum: bool) -> str:
    """Le texte ABC d'UNE mesure d'une voix : accords, liaisons, silences, altérations."""
    bar_end = bar_start + bar_steps
    inside = [n for n in notes if n[0] < bar_end and n[1] > bar_start]
    cuts = {bar_start, bar_end}
    for s, e, _ in inside:
        cuts.add(min(max(s, bar_start), bar_end))
        # Une frappe dure jusqu'à la suivante (notation de batterie) : seules les attaques coupent.
        if not drum:
            cuts.add(min(max(e, bar_start), bar_end))
    cuts = sorted(cuts)
    accidentals = {}
    tokens = []
    for a, b in zip(cuts, cuts[1:]):
        pieces = split_length(b - a)
        if drum:
            # Une frappe ne se tient pas : seules celles qui COMMENCENT ici sonnent, au début du
            # découpage ; le reste est silence (une frappe longue n'est pas re-frappée plus loin).
            hits = sorted({_DRUM_LINES.get(p, 'c') for s, e, p in inside if s == a})
            if not hits:
                tokens.extend('z' + _length(p) for p in pieces)
                continue
            tokens.append((hits[0] if len(hits) == 1 else '[' + ''.join(hits) + ']')
                          + _length(pieces[0]))
            tokens.extend('z' + _length(p) for p in pieces[1:])
            continue
        sounding = sorted({(p, e > b) for s, e, p in inside if s <= a < e},
                          key=lambda x: (x[0], not x[1]))
        if not sounding:
            tokens.extend('z' + _length(p) for p in pieces)
            continue
        names = []
        for pitch, continues in sounding:
            name, sharp = abc_pitch(pitch)
            wanted = '^' if sharp else '='
            if accidentals.get(name, '=') != wanted:
                accidentals[name] = wanted
                name = wanted + name
            names.append((name, continues))
        # Une hauteur jouée deux fois au même instant (deux pistes fondues) ne s'écrit qu'une fois.
        names = list(dict.fromkeys(names))
        for i, piece in enumerate(pieces):
            last_piece = i == len(pieces) - 1
            # L'altération écrite au 1er morceau vaut jusqu'à la barre : les suivants s'en passent.
            notes_here = [(name if i == 0 else name.lstrip('^='),
                           '-' if (not last_piece or continues) else '') for name, continues in names]
            if len(notes_here) == 1:
                name, tie = notes_here[0]
                tokens.append(name + _length(piece) + tie)
            else:
                tokens.append('[' + ''.join(n + t for n, t in notes_here) + ']' + _length(piece))
    return ''.join(tokens)


def _voices_of(song: MidiSong, to_steps) -> list:
    voices = []
    for index, inst in enumerate(song.parts):
        notes = _quantize(inst.notes, to_steps)
        attacks = [(start, pitch, velocity) for (start, _end, pitch), velocity
                   in zip(notes, inst.velocities)]
        original = inst.name
        label = (instrument_label(original) if original
                 else ('Batterie' if inst.is_drum else f'Instrument {index + 1}')).replace('"', "'")
        if inst.is_drum:
            voices.append(_Voice(f'D{index}', label, 'perc', notes, drum=True, attacks=attacks))
            continue
        pitches = sorted(p for _, _, p in notes)
        wide = pitches[-1] - pitches[0] >= 24
        if any(w in original.lower() for w in _KEYBOARD_WORDS) and wide:
            right = [n for n in notes if n[2] >= 60]
            left = [n for n in notes if n[2] < 60]
            voices.append(_Voice(f'P{index}R', label, 'treble', right, program=inst.program,
                                 attacks=[a for a in attacks if a[1] >= 60]))
            voices.append(_Voice(f'P{index}L', label, 'bass', left, program=inst.program,
                                 attacks=[a for a in attacks if a[1] < 60]))
            continue
        median = pitches[len(pitches) // 2]
        voices.append(_Voice(f'I{index}', label, 'bass' if median < 55 else 'treble', notes,
                             program=inst.program, attacks=attacks))
    return voices


def midi_to_abc(midi_bytes: bytes, *, title: str = '', grid: int = 4, bars_per_line: int = 4,
                beat_times=None, marks: bool = True) -> str:
    """Le texte ABC d'un MIDI multi-pistes (voir l'en-tête). Lève `ValueError` sans aucune note.

    `marks` : écrire les REPÈRES de la partition (`score_timing`) — l'instant d'AUDIO de chaque
    mesure. Vrai pour un MIDI tiré d'un audio (un moteur `audio-to-midi`) ; faux pour un MIDI
    FOURNI (`score_source.abc_view`) : son temps ne renvoie à aucun audio.

    DEUX GRILLES (2026-10-16, mesuré sur cinq rendus YuE2) :
      • le MIDI porte une MÉTRIQUE (le moteur a trouvé un tempo constant et ses temps forts, #754) :
        on écrit sur SA grille — tempo du MIDI, mesure 1 au temps 0 ;
      • sinon (tempo de remplacement : le morceau change de tempo ou de phase d'une section à
        l'autre, #755, #756, #343) et `beat_times` est donné (les temps JOUÉS de l'audio,
        `common/utils/audio_rhythm.py`) : chaque note est placée sur ces temps-là
        (`played_beat_steps`), en 4/4, la mesure 1 au premier temps joué. Les barres suivent alors
        la musique au lieu d'un 120 bpm qui n'a jamais été joué."""
    song = read_midi(midi_bytes)
    bpm = 60e6 / song.tempi[0][1] if song.tempi else 120.0
    numerator, denominator = song.meter or (4, 4)
    # `grid` pas par NOIRE écrite : la grille du MIDI lui-même, sauf sans métrique (ci-dessus).
    to_steps = lambda tick: song.quarters(tick) * grid    # noqa: E731
    # L'instant de l'AUDIO d'un pas écrit (avant tout décalage de mesures) : de quoi noter les
    # REPÈRES de la partition (`score_timing`, 2026-11-15). Sur la grille du MIDI, le temps du MIDI
    # moins le décalage que le moteur a ajouté (`bar_offset`) ; sur les temps joués, ces temps-là.
    offset = bar_offset_of(song.markers)
    first_tempo = song.tempi[0][1] if song.tempi else 500000

    def audio_of(step: float) -> float:
        tick = step / grid * song.ticks_per_beat
        if tick >= 0:
            return song.seconds(tick) - offset
        return tick * first_tempo / (song.ticks_per_beat * 1e6) - offset
    if song.meter is None and beat_times is not None and len(beat_times) >= 8:
        on_beats, bpm = played_beat_steps(beat_times, grid, offset)
        # La MESURE 1 sur le premier temps FORT, quand le moteur le dit (2026-10-26, #880 : la
        # partition complète commençait sur le 1er temps ENTENDU, l'anacrouse perdue) : le temps
        # joué le plus proche devient le 1er d'une mesure, ceux d'avant forment l'anacrouse.
        downbeat = downbeat_of(song.markers)
        lead = 0
        if downbeat is not None:
            # Par son RANG (`beat_ranks`, la numérotation que la grille suit) : un temps doublé
            # écarté ou un temps manqué ne déplace plus la mesure 1.
            from .audio_rhythm import beat_ranks
            ranks, kept = beat_ranks(beat_times)
            nearest = min(range(len(kept)), key=lambda i: abs(kept[i] - downbeat))
            lead = (-int(ranks[nearest])) % numerator * grid
        to_steps = lambda tick: on_beats(song.seconds(tick)) + lead    # noqa: E731
        audio_of = played_beat_time(beat_times, grid, lead)
    bar_steps = int(round(numerator * 4 / denominator * grid))
    voices = _voices_of(song, to_steps)
    if not voices:
        raise ValueError("MIDI sans aucune note : rien à écrire")
    # Une note AVANT la mesure 1 (anacrouse avant le premier temps joué) : toute la partition
    # recule d'un nombre entier de mesures, rien n'est écrasé au temps 0.
    lowest = min(s for v in voices for s, _, _ in v.notes)
    shift = 0
    if lowest < 0:
        shift = -(lowest // bar_steps) * bar_steps
    # L'INTRO s'écrit (2026-11-15, mesuré sur les pistes séparées de Fabien : la voix entrait à
    # 24,5 s, la partition à son premier temps joué) : autant de mesures de silence que l'audio en
    # tient avant la mesure 1 — la partition commence au début du morceau, à moins d'une mesure près.
    start = audio_of(-shift)
    bar_seconds = audio_of(-shift + bar_steps) - start
    if bar_seconds > 0 and start >= bar_seconds:
        shift += int(start // bar_seconds) * bar_steps
    if shift:
        for v in voices:
            v.notes = [(s + shift, e + shift, p) for s, e, p in v.notes]
            v.attacks = [(s + shift, p, vel) for s, p, vel in v.attacks]
    last = max(e for v in voices for _, e, _ in v.notes)
    bars = max(1, -(-last // bar_steps))
    # Les CHANGEMENTS DE TEMPO (2026-11-08 : seul le premier était écrit), sur la grille du MIDI
    # seulement — calée sur les temps joués, la partition suit déjà l'audio : mesure → tempo, posé
    # en tête de la mesure (`[Q:…]`), que la gravure montre et que le synthétiseur joue.
    tempo_at = {}
    if song.meter is not None or beat_times is None or len(beat_times) < 8:
        for tick, value in song.tempi[1:]:
            tempo_at[int((to_steps(tick) + shift) // bar_steps)] = int(round(60e6 / value))

    groups = []
    for v in voices:
        if v.id.endswith('L') and groups and groups[-1] == v.id[:-1] + 'R':
            groups[-1] = '{' + groups[-1] + ' ' + v.id + '}'
        else:
            groups.append(v.id)
    head = ['X:1', f'T:{title}', f'M:{numerator}/{denominator}', f'L:1/{4 * grid}',
            f'Q:1/4={int(round(bpm))}', '%%score ' + ' '.join(groups)]
    if any(v.drum for v in voices):
        head += [f'%%percmap {line} {sound}' + (' x' if line in _DRUM_CROSS else '')
                 for line, sound in _DRUM_SOUNDS.items()]
    head += [v.header() for v in voices]
    head.append('K:C')

    for v in voices:
        v.place(bar_steps)
    body, said = [], {}
    for first in range(0, bars, bars_per_line):
        span = range(first, min(bars, first + bars_per_line))
        for index, v in enumerate(voices):
            body.append(f'V:{v.id}')
            if first == 0:
                body += v.playback()        # l'instrument de la voix, une fois, dans SON bloc
            bars_text = []
            for b in span:
                lead = f'[Q:1/4={tempo_at[b]}]' if index == 0 and b in tempo_at else ''
                # La NUANCE, quand elle change (`said` : la dernière écrite de la voix).
                mark = v.dynamic(b)
                if mark and mark != said.get(v.id):
                    said[v.id] = mark
                    lead += f'!{mark}!'
                bars_text.append(lead + _bar_tokens(v.bars.get(b, ()), b * bar_steps, bar_steps, v.drum))
            body.append('|'.join(bars_text) + '|')
    # Les REPÈRES : chaque barre, à son instant écrit (le tempo de CHAQUE mesure, celui que la
    # gravure joue) et à son instant dans l'audio — la page cale dessus au lieu de deviner.
    from .score_timing import with_sync, written_bar_ms
    tempi, current = [], int(round(bpm))
    for b in range(bars):
        current = tempo_at.get(b, current)
        tempi.append(current)
    written = written_bar_ms(numerator * 4 / denominator, tempi)
    pairs = [(written[b], audio_of(b * bar_steps - shift)) for b in range(bars + 1)]
    return with_sync('\n'.join(head + body) + '\n', pairs if marks else [])
