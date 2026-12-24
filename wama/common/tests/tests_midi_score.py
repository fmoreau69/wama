"""The common MIDI → ABC notation (`common/utils/midi_score.py`, 2026-10-16) and the robust tempo
of the MuScriptor backend (`robust_tempo`) — what turns a multi-instrument MIDI into the FULL score
the composer shows under the melody.

What each test holds:
  * chords, ties across a bar line, and accidentals written once per bar then cancelled (`=`) ;
  * drums on a percussion staff, each hit lasting until the next ;
  * a wide keyboard on two staves under one brace, the left hand unnamed ; labels in French ;
  * a MIDI without a metre is placed on the PLAYED beats of the audio, and a pickup before the
    first beat moves the whole score back by a whole bar ;
  * one missed beat and a section tracked on the off-beats do not change the tempo found ;
  * the transcription NAMES the instruments a first, quick pass heard (2026-10-22, #880).

No model, no GPU: the MIDI is built in memory.
"""
import io

import numpy as np
from django.test import SimpleTestCase

from wama.common.utils.midi_score import instrument_label, midi_to_abc


def _midi(instruments, metre=True, tempo=120.0, marker=None) -> bytes:
    """A MIDI of `(name, is_drum, [(start s, end s, pitch)])` ; `metre=False` writes NO time
    signature, as MuScriptor does when it finds no constant tempo ; `marker` adds a marker."""
    import mido
    import pretty_midi
    pm = pretty_midi.PrettyMIDI(initial_tempo=tempo)
    pm.time_signature_changes.append(pretty_midi.TimeSignature(4, 4, 0))
    for name, drum, notes in instruments:
        inst = pretty_midi.Instrument(program=0, is_drum=drum, name=name)
        inst.notes = [pretty_midi.Note(100, p, s, e) for s, e, p in notes]
        pm.instruments.append(inst)
    buffer = io.BytesIO()
    pm.write(buffer)
    if metre and marker is None:
        return buffer.getvalue()
    buffer.seek(0)
    song = mido.MidiFile(file=buffer)
    for track in song.tracks:
        track[:] = [m for m in track if metre or m.type != 'time_signature']
    if marker is not None:
        song.tracks[0].insert(0, mido.MetaMessage('marker', text=marker, time=0))
    out = io.BytesIO()
    song.save(file=out)
    return out.getvalue()


def _body(abc: str, voice: str, playback: bool = False) -> str:
    """The music lines of one voice (after `K:`) — its NOTES : the playback lines (`%%MIDI`), the
    dynamics (`!f!`) and the tempo changes (`[Q:…]`, 2026-11-08) are left out unless `playback`."""
    import re
    lines = abc.split('K:C\n', 1)[1].splitlines()
    out, inside = [], False
    for line in lines:
        if line.startswith('V:'):
            inside = line == f'V:{voice}'
        elif inside and (playback or not line.startswith('%%')):
            out.append(line)
    text = ''.join(out)
    return text if playback else re.sub(r'!\w+!|\[Q:[^\]]*\]', '', text)


class MidiToAbcTest(SimpleTestCase):

    def test_chords_ties_and_accidentals_are_written_on_the_midi_metre(self):
        abc = midi_to_abc(_midi([('flutes', False, [
            (0, .5, 72), (.5, 1, 76), (.5, 1, 79),      # c, then the chord e+g
            (1.5, 2.5, 74),                             # d across the bar line
            (2.5, 2.75, 61), (2.75, 3, 60), (3, 3.5, 61)])]))
        self.assertIn('M:4/4\nL:1/16\nQ:1/4=120', abc, 'the metre and tempo of the MIDI')
        self.assertEqual('c4[eg]4z4d4-|d4^C2=C2^C4z4|', _body(abc, 'I0'),
                         'a sharp is written once per bar, cancelled by `=`, written again after')

    def test_drums_go_on_a_percussion_staff_and_a_hit_lasts_until_the_next(self):
        abc = midi_to_abc(_midi([('drums', True, [(0, .1, 36), (.5, .6, 38), (.5, .6, 42), (1, 1.1, 36)])]))
        self.assertIn('V:D0 clef=perc name="Batterie"', abc)
        self.assertIn('%%percmap F 36', abc)
        self.assertIn('%%percmap g 42 x', abc, 'cymbals are written with a cross head')
        self.assertEqual('F4[cg]4F8|', _body(abc, 'D0'), 'kick, snare + hi-hat, kick')

    def test_a_wide_keyboard_has_two_staves_under_one_brace(self):
        abc = midi_to_abc(_midi([('acoustic piano', False, [(0, 1, 76), (0, 1, 40)]),
                                 ('kazoo', False, [(0, 1, 67)])]))
        self.assertIn('%%score {P0R P0L} I1', abc)
        self.assertIn('V:P0R clef=treble name="Piano"', abc)
        self.assertIn('V:P0L clef=bass name=""', abc, 'the brace carries the name, once')
        self.assertEqual(('e8z8|', 'E,,8z8|'), (_body(abc, 'P0R'), _body(abc, 'P0L')))
        self.assertIn('name="Kazoo"', abc, 'an unknown instrument keeps its own name')

    def test_without_a_metre_the_notes_sit_on_the_played_beats(self):
        beats = [1.0 + 0.6 * i for i in range(12)]
        abc = midi_to_abc(_midi([('voice', False, [(0.4, 1.0, 67), (1.0, 1.6, 69), (1.6, 2.2, 71)])],
                                metre=False), beat_times=beats)
        self.assertIn('Q:1/4=100', abc, 'the tempo of the played beats, not a placeholder 120')
        self.assertEqual('z12G4|A4B4z8|', _body(abc, 'I0'),
                         'the pickup before the first beat moves the score back by a whole bar')

    def test_the_bar_offset_the_engine_added_is_taken_back_before_placing(self):
        """MuScriptor delays every note so its bars land on downbeats, and says by how much in a
        marker. 2026-10-16 : read through `pretty_midi` (which keeps no markers), it was ignored
        and the full score of a song without a constant tempo came out shifted by it."""
        beats = [1.0 + 0.6 * i for i in range(12)]
        shifted = [(0.4 + 1.2, 1.0 + 1.2, 67), (1.0 + 1.2, 1.6 + 1.2, 69), (1.6 + 1.2, 2.2 + 1.2, 71)]
        abc = midi_to_abc(_midi([('voice', False, shifted)], metre=False,
                                marker='muscriptor:bar_offset=1.2000'), beat_times=beats)
        self.assertEqual('z12G4|A4B4z8|', _body(abc, 'I0'), 'the same score as without the delay')

    def test_bar_one_starts_on_the_downbeat_the_engine_found(self):
        """2026-10-26, Fabien on #880 : « la partition réduite présente bien l'anacrouse, la
        complète commence sur le 1er temps ». Played beats carry no downbeat : the engine's tracker
        says where it falls (`downbeat=` marker) — that beat opens a bar, those before are the
        pickup."""
        from wama.common.utils.midi_score import downbeat_of, mark_downbeat, read_midi
        beats = [1.0 + 0.6 * i for i in range(12)]
        notes = [(1.0, 1.6, 67), (1.6, 2.2, 69), (2.2, 2.8, 71)]
        plain = midi_to_abc(_midi([('voice', False, notes)], metre=False), beat_times=beats)
        self.assertEqual('G4A4B4z4|', _body(plain, 'I0'), 'without it : bar 1 on the first beat heard')
        marked = mark_downbeat(_midi([('voice', False, notes)], metre=False), 1.6)
        self.assertEqual(1.6, downbeat_of(read_midi(marked).markers))
        self.assertEqual('z12G4|A4B4z8|', _body(midi_to_abc(marked, beat_times=beats), 'I0'),
                         'the downbeat (2nd beat heard) opens bar 2 ; the first note is the pickup')

    def test_too_few_played_beats_keep_the_midi_tempo(self):
        abc = midi_to_abc(_midi([('voice', False, [(0, .5, 67)])], metre=False), beat_times=[0, .6, 1.2])
        self.assertIn('Q:1/4=120', abc)

    def test_a_midi_without_notes_is_refused(self):
        with self.assertRaises(ValueError):
            midi_to_abc(_midi([('voice', False, [])]))

    def test_the_labels_are_in_french(self):
        self.assertEqual('Basse électrique', instrument_label('electric bass'))
        self.assertEqual('Voix', instrument_label('Voice'))
        self.assertEqual('Guitare saturée', instrument_label('distorted_electric_guitar'))
        self.assertEqual('Kazoo', instrument_label('kazoo'))

    def test_a_typed_list_reads_the_same_table_backwards(self):
        """2026-11-13 (pistes demandées à un séparateur par requête) : un libellé français donne sa
        clé — la première quand deux clés le partagent (« Voix » → `vocals`) —, une clé reste une
        clé, un nom inconnu passe en minuscules ; doublons et vides retirés."""
        from wama.common.utils.midi_score import instrument_keys
        self.assertEqual(['vocals', 'string ensemble', 'electric bass', 'piano', 'theremin'],
                         instrument_keys('Voix, Cordes;\nBasse électrique, piano, VOIX, , Theremin'))
        self.assertEqual([], instrument_keys(''))


class ReadMidiTest(SimpleTestCase):
    """`read_midi`, the MIDI reading shared by the notation and the YuE2 engine."""

    def _bytes(self, messages, ticks_per_beat=480) -> bytes:
        import mido
        song = mido.MidiFile(ticks_per_beat=ticks_per_beat, type=0)
        song.tracks.append(mido.MidiTrack(messages))
        out = io.BytesIO()
        song.save(file=out)
        return out.getvalue()

    def test_a_note_struck_again_as_the_previous_one_ends_is_kept(self):
        import mido
        from wama.common.utils.midi_score import read_midi
        song = read_midi(self._bytes([
            mido.Message('note_on', note=60, velocity=80, time=0),
            mido.Message('note_on', note=60, velocity=80, time=480),     # struck again…
            mido.Message('note_off', note=60, time=0),                   # …as the first one ends
            mido.Message('note_off', note=60, time=480)]))
        self.assertEqual([(0, 480, 60), (480, 960, 60)], song.parts[0].notes)

    def test_one_track_splits_by_channel_and_seconds_follow_the_tempo_map(self):
        import mido
        from wama.common.utils.midi_score import read_midi
        song = read_midi(self._bytes([
            mido.MetaMessage('set_tempo', tempo=500000, time=0),
            mido.Message('note_on', note=64, velocity=80, channel=0, time=0),
            mido.Message('note_on', note=36, velocity=80, channel=9, time=0),
            mido.Message('note_off', note=36, channel=9, time=240),
            mido.MetaMessage('set_tempo', tempo=1000000, time=240),
            mido.Message('note_off', note=64, channel=0, time=480)]))
        self.assertEqual([(False, [(0, 960, 64)]), (True, [(0, 240, 36)])],
                         [(p.is_drum, p.notes) for p in song.parts])
        self.assertEqual([(0, 500000), (480, 1000000)], song.tempi)
        self.assertAlmostEqual(0.5 + 1.0, song.seconds(960), msg='a beat at 120, then one at 60')
        self.assertEqual(2.0, song.quarters(960))


class WhatTheMidiSaysIsKeptTest(SimpleTestCase):
    """2026-11-08, Fabien : « récupère-t-on bien toutes les informations MIDI nécessaires (pistes
    d'instruments et tempo principalement — en option les nuances) ? ». Measured : the reading kept
    the tracks and the tempo map but dropped the INSTRUMENT (program change) and the VELOCITIES, and
    the notation wrote only the first tempo. Now each voice carries its General MIDI instrument
    (`%%MIDI program`, the drums `%%MIDI channel 10`), the dynamics are written when they change, and
    a tempo change is written at its bar — all of which abcjs both engraves and PLAYS."""

    def _song(self):
        import mido
        song = mido.MidiFile(ticks_per_beat=480, type=1)
        meta = mido.MidiTrack([mido.MetaMessage('set_tempo', tempo=500000, time=0),
                               mido.MetaMessage('time_signature', numerator=4, denominator=4, time=0),
                               mido.MetaMessage('set_tempo', tempo=600000, time=4 * 480)])
        strings = mido.MidiTrack([mido.MetaMessage('track_name', name='violin', time=0),
                                  mido.Message('program_change', program=40, channel=0, time=0)])
        for bar, velocity in enumerate((40, 40, 110)):          # p, p, then ff
            strings += [mido.Message('note_on', note=72, velocity=velocity, channel=0,
                                     time=0),
                        mido.Message('note_off', note=72, channel=0, time=4 * 480)]
        drums = mido.MidiTrack([mido.Message('note_on', note=36, velocity=90, channel=9, time=0),
                                mido.Message('note_off', note=36, channel=9, time=240)])
        song.tracks += [meta, strings, drums]
        out = io.BytesIO()
        song.save(file=out)
        return out.getvalue()

    def test_the_reading_keeps_the_instrument_and_the_velocities(self):
        from wama.common.utils.midi_score import read_midi
        violin = next(p for p in read_midi(self._song()).parts if not p.is_drum)
        self.assertEqual((40, [40, 40, 110]), (violin.program, violin.velocities))

    def test_the_notation_says_what_to_play_how_loud_and_at_what_tempo(self):
        abc = midi_to_abc(self._song())
        played = _body(abc, 'I0', playback=True)
        self.assertTrue(played.startswith('%%MIDI program 40'), played)
        self.assertEqual(['p', 'ff'], __import__('re').findall(r'!(\w+)!', played),
                         'a dynamic is written when it CHANGES, not at every bar')
        self.assertIn('[Q:1/4=100]', abc, 'the second tempo, at its bar')
        self.assertIn('Q:1/4=120', abc, 'the first one in the header')
        self.assertIn('%%MIDI channel 10', _body(abc, 'D1', playback=True))
        self.assertEqual('c16|c16|c16|', _body(abc, 'I0'), 'the notes themselves do not change')


class MuScriptorIsInstalledByTheRouteTest(SimpleTestCase):
    """2026-10-16 : the Beat This! checkpoint was fetched by the BACKEND at first use, beside the
    `files` driver that does exactly that. The model's three files are now DECLARED, installed and
    removed by the route ; the backend only reads them."""

    def test_every_declared_file_passes_the_lock_of_the_files_driver(self):
        from wama.common.backends.muscriptor_backend import MUSCRIPTOR_FILES, model_folder
        from wama.model_manager.services.model_installer import declared_files_error
        spec = {'kind': 'files', 'files': MUSCRIPTOR_FILES, 'target_dir': str(model_folder())}
        self.assertIsNone(declared_files_error(spec))
        self.assertEqual({'huggingface', 'beat_this'},
                         {f['origin']['source'] for f in MUSCRIPTOR_FILES})

    def test_the_discovery_makes_a_row_the_route_installs_with_its_files(self):
        from wama.common.backends.muscriptor_backend import MODEL_KEY, MUSCRIPTOR_FILES
        from wama.model_manager.services.model_registry import ModelRegistry
        registry = object.__new__(ModelRegistry)       # not the process's singleton
        registry._models, registry.discovery_errors = {}, []
        registry._discover_midi_extraction_models()
        self.assertEqual([], registry.discovery_errors)
        info = registry._models[MODEL_KEY]
        self.assertEqual(MUSCRIPTOR_FILES, info.extra_info['declared_files'])
        self.assertEqual(('audio-to-midi', 'muscriptor'),
                         (info.capabilities['task'], info.composition['runtime']['engine']))

    def test_a_missing_file_says_to_install_it_and_downloads_nothing(self):
        import tempfile
        from unittest import mock
        from django.conf import settings
        from wama.common.backends import muscriptor_backend
        paths = {**settings.MODEL_PATHS, 'music': {'muscriptor': tempfile.mkdtemp()}}
        with self.settings(MODEL_PATHS=paths), \
                mock.patch('wama.model_manager.services.model_installer.download_asset') as dl:
            with self.assertRaisesMessage(RuntimeError, 'pull_model huggingface:MuScriptor'):
                muscriptor_backend.installed_file(muscriptor_backend.BEAT_CHECKPOINT)
        dl.assert_not_called()


class InstrumentsAreNamedToTheModelTest(SimpleTestCase):
    """2026-10-22, #880 : left free, MuScriptor wrote 61 notes of the VOICE of a YuE2 render (4
    windows of 10 s out of 22) ; told which instruments sound, 436 (20 windows). A first, quick
    pass finds the instruments present ; the transcription names them."""

    @staticmethod
    def _note(name, start):
        from types import SimpleNamespace
        return SimpleNamespace(instrument=name, start_time=start, pitch=60, index=0)

    def test_an_instrument_heard_in_one_chunk_only_is_not_named(self):
        from types import SimpleNamespace
        from wama.common.backends.muscriptor_backend import present_instruments
        events = [self._note('voice', 1), self._note('voice', 12), self._note('drums', 0),
                  self._note('drums', 6), self._note('distorted_electric_guitar', 30),
                  self._note('distorted_electric_guitar', 31), self._note('program_42', 0),
                  self._note('program_42', 20), SimpleNamespace(end_time=2.0)]
        self.assertEqual(['drums', 'voice'],
                         present_instruments(events, known={'voice', 'drums',
                                                            'distorted_electric_guitar'}),
                         'two notes in the same 5 s chunk are one chunk ; an unknown name is dropped')

    def test_an_instrument_heard_in_too_small_a_share_of_the_song_is_not_named(self):
        """2026-10-26, #880 : flutes in 2 chunks out of 43 (5 %) passed the 2-chunk floor ; named,
        they took the voice of the first bars."""
        from wama.common.backends.muscriptor_backend import present_instruments
        events = ([self._note('voice', 5 * c) for c in range(20)]
                  + [self._note('flutes', 5 * c) for c in (6, 19)]
                  + [self._note('acoustic_piano', 5 * c) for c in (6, 14, 15, 18, 19)])
        self.assertEqual(['acoustic_piano', 'voice'], present_instruments(events, total_chunks=43),
                         '2 of 43 chunks (5 %) is a false lead ; 5 of 43 (12 %) is an instrument')
        self.assertEqual(['acoustic_piano', 'flutes', 'voice'], present_instruments(events),
                         'without the length of the song, the floor alone')

    def test_the_transcription_names_the_instruments_the_first_pass_found(self):
        from unittest import mock
        import numpy as np
        from wama.common.backends import muscriptor_backend as mb
        calls = []

        class Model:
            _device = 'cpu'

            def transcribe(self, audio, **options):
                calls.append(options)
                return iter([InstrumentsAreNamedToTheModelTest._note(name, t)
                             for name in ('voice', 'electric_bass') for t in (0, 6)]
                            + [InstrumentsAreNamedToTheModelTest._note('flutes', 3)])

            def events_to_midi_bytes(self, events, beat_grid=None):
                list(events)
                return b'MThd'

        backend = mb.MuScriptorBackend()
        backend._model = Model()
        with mock.patch('wama.common.utils.audio_decode.decode_audio_at',
                        return_value=(np.zeros(16000, dtype=np.float32), mb.SAMPLE_RATE)), \
                mock.patch.object(mb, 'installed_file', return_value='ckpt'), \
                mock.patch.object(mb, 'beat_grid', return_value=None):
            self.assertEqual(b'MThd', backend.extract_midi(model_id=mb.HF_REPO, audio_path='song.wav'))
        detection, transcription = calls
        self.assertEqual({'prelude_forcing': False, 'batch_size': mb.DETECTION_BATCH}, detection,
                         'the first pass is the quick one')
        self.assertEqual({'instruments': ['electric_bass', 'voice']}, transcription,
                         'the transcription names what the first pass heard, nothing else')


class TheDownbeatReachesTheNotationTest(SimpleTestCase):
    """2026-10-26 : a song without a constant tempo (#880) is refused a grid — but the tracker
    still found its first downbeat ; the MIDI the backend returns carries it."""

    def test_a_refused_grid_still_gives_its_first_downbeat(self):
        from unittest import mock
        from muscriptor.utils.beats import BeatDetectionError
        from wama.common.backends import muscriptor_backend as mb
        from wama.common.utils.midi_score import downbeat_of, read_midi
        produced = _midi([('voice', False, [(1.0, 1.6, 67)])], metre=False)
        refused = BeatDetectionError('no fixed tempo')
        refused.first_downbeat = 1.6

        class Model:
            _device = 'cpu'

            def transcribe(self, audio, **options):
                return iter([])

            def events_to_midi_bytes(self, events, beat_grid=None):
                list(events)
                return produced

        backend = mb.MuScriptorBackend()
        backend._model = Model()
        with mock.patch('wama.common.utils.audio_decode.decode_audio_at',
                        return_value=(np.zeros(16000, dtype=np.float32), mb.SAMPLE_RATE)), \
                mock.patch.object(mb, 'installed_file', return_value='ckpt'), \
                mock.patch.object(mb, 'beat_grid', side_effect=refused):
            midi = backend.extract_midi(model_id=mb.HF_REPO, audio_path='song.wav')
        self.assertEqual(1.6, downbeat_of(read_midi(midi).markers))

    def test_a_track_takes_its_time_grid_from_its_whole_song(self):
        """2026-12-24, measured on #1632 : its four separated tracks wrote their bar 1 at 0.42 s where
        the song writes it at 0.31 s one bar further — the tracker ran on each track alone (a voice
        has no drums). `pulse_path` : the grid (tempo, metre, bar 1) is read on the song the track
        is taken from, at ITS pointers ; the notes stay those of the track. Without it, both are
        read on the audio itself."""
        from unittest import mock
        from wama.common.backends import muscriptor_backend as mb
        heard, timed, decoded = [], [], []

        class Model:
            _device = 'cpu'

            def transcribe(self, audio, **options):
                heard.append(int(audio[0].shape[-1]))
                return iter([])

            def events_to_midi_bytes(self, events, beat_grid=None):
                list(events)
                return b'MThd'

        def decode(path, rate, kept=None):
            decoded.append((path, kept))
            size = 32000 if path == 'song.wav' else 16000
            return np.zeros(size, dtype=np.float32), mb.SAMPLE_RATE

        def grid(wav, rate, checkpoint, device):
            timed.append(int(wav.shape[-1]))
            return None

        backend = mb.MuScriptorBackend()
        backend._model = Model()
        with mock.patch('wama.common.utils.audio_decode.decode_used', side_effect=decode), \
                mock.patch.object(mb, 'installed_file', return_value='ckpt'), \
                mock.patch.object(mb, 'beat_grid', side_effect=grid):
            backend.extract_midi(model_id=mb.HF_REPO, audio_path='voice.wav',
                                 pulse_path='song.wav', pulse_kept=[[1.0, 3.0]])
            self.assertEqual([32000], timed, 'the grid : read on the whole song')
            self.assertEqual({16000}, set(heard), 'the notes : those of the track')
            self.assertEqual([('voice.wav', None), ('song.wav', [[1.0, 3.0]])], decoded,
                             'the song is read at its own pointers')
            del timed[:], heard[:], decoded[:]
            backend.extract_midi(model_id=mb.HF_REPO, audio_path='voice.wav')
            self.assertEqual(([16000], [('voice.wav', None)]), (timed, decoded),
                             'a card of its own reads its own grid')


class RobustTempoTest(SimpleTestCase):
    """`robust_tempo` renumbers the beats on their median interval, then keeps the dominant
    phase : measured on YuE2 renders, where the library's own fit refused a constant tempo."""

    def _tempo(self, beats):
        from wama.common.backends.muscriptor_backend import robust_tempo
        return robust_tempo(np.asarray(beats))

    def test_a_missed_beat_does_not_shift_the_tempo(self):
        beats = [0.5 * i for i in range(40) if i != 17]
        bpm, residual, share, _kept = self._tempo(beats)
        self.assertAlmostEqual(120.0, bpm, places=3)
        self.assertLess(residual, 1e-6)
        self.assertEqual(1.0, share)

    def test_a_section_tracked_on_the_off_beats_is_set_aside(self):
        on = [0.5 * i for i in range(30)]
        off = [15.24 + 0.5 * i for i in range(10)]          # ~half a beat late, the last quarter
        bpm, residual, share, kept = self._tempo(on + off)
        self.assertAlmostEqual(120.0, bpm, places=3)
        self.assertLess(residual, 1e-6)
        self.assertAlmostEqual(0.75, share, places=2)
        self.assertEqual(on, list(kept), 'the beats kept are the dominant phase')


class TheGridStandsOnAllItsBeatsTest(SimpleTestCase):
    """2026-12-24, measured on « Plus d'eau » (#1859) : the library anchors the whole constant grid
    on the FIRST tracked downbeat. That one fell in the intro, a beat away from the bar the 82
    others designate and 99 ms off the line of the beats — every bar of the full score fell 90 ms
    after the played beat, the notes were written a sixteenth early, the metronome clicked late.
    The grid stands on the line of ALL the tracked beats, at the bar phase most downbeats say."""

    STEP = 0.6

    def _tracked(self):
        """A song at 100 per minute, four beats to the bar, the bars on ranks 3, 7, 11… ; its first
        beat is tracked 90 ms late and taken for a downbeat."""
        beats = [0.5 + self.STEP * i for i in range(60)]
        beats[0] += 0.09
        return beats, [beats[0]] + beats[3::4]

    def _grid(self, beats, downbeats):
        import sys
        import torch
        from unittest import mock
        from wama.common.backends import muscriptor_backend as mb
        # Loaded BEFORE the patch : `patch.dict` forgets on exit what was imported under it, and a
        # compiled module of the library does not load twice in one process.
        import muscriptor.utils.beats  # noqa: F401
        import wama.common.utils.audio_rhythm  # noqa: F401
        tracker = mock.Mock(return_value=(np.asarray(beats), np.asarray(downbeats)))
        fake = mock.Mock(Audio2Beats=mock.Mock(return_value=tracker))
        with mock.patch.dict(sys.modules, {'beat_this': mock.Mock(inference=fake),
                                           'beat_this.inference': fake}):
            try:
                return mb.beat_grid(torch.zeros(1, 2 * mb.SAMPLE_RATE), mb.SAMPLE_RATE, 'ckpt', 'cpu'), tracker
            except Exception as error:
                return error, tracker

    def test_a_first_downbeat_tracked_off_the_bar_does_not_move_the_bar_lines(self):
        beats, downbeats = self._tracked()
        grid, tracker = self._grid(beats, downbeats)
        self.assertEqual(4, grid.beats_per_bar)
        self.assertAlmostEqual(0.5 + 3 * self.STEP, grid.first_downbeat, delta=0.005,
                               msg='the bar of the majority, on the line of the beats — not the '
                                   'isolated downbeat of the intro (0.59 s)')
        self.assertAlmostEqual(100.0, grid.bpm, delta=0.05)
        self.assertEqual(1, tracker.call_count, 'the song is tracked once')

    def test_a_re_numbered_grid_stands_on_the_beats_it_keeps(self):
        """The fallback (`robust_tempo`) : a section tracked on the off-beats is set aside, and
        the grid is anchored on the line of the beats KEPT."""
        on = [0.5 + self.STEP * i for i in range(45)]
        off = [0.5 + self.STEP * (45 + i) + 0.29 for i in range(15)]
        grid, tracker = self._grid(on + off, [on[0] + 0.0] + on[2::4])
        self.assertEqual(on, list(grid.beats))
        self.assertAlmostEqual(0.5 + 2 * self.STEP, grid.first_downbeat, delta=0.005)
        self.assertEqual(1, tracker.call_count, 'the fallback reads the same tracking, never a second one')

    def test_a_song_refused_a_grid_gives_a_downbeat_of_the_bar_of_the_majority(self):
        """No constant tempo (the beats slow down) : the refusal carries the first downbeat that
        falls on the bar most downbeats say — the notation sets bar 1 there (`mark_downbeat`)."""
        from muscriptor.utils.beats import BeatDetectionError
        beats, moment = [], 0.5
        for i in range(80):
            beats.append(moment)
            moment += 0.5 + 0.004 * i
        refused, _tracker = self._grid(beats, [beats[0]] + beats[3::4])
        self.assertIsInstance(refused, BeatDetectionError)
        self.assertIn('no fixed tempo', str(refused))
        self.assertEqual(beats[3], refused.first_downbeat)

    def test_without_a_meter_the_grid_starts_on_the_line_of_its_first_beat(self):
        from wama.common.backends.muscriptor_backend import first_bar_downbeat, grid_anchor
        beats, _downbeats = self._tracked()
        self.assertAlmostEqual(0.5, grid_anchor(beats, [], 100.0, None), delta=0.005,
                               msg='no downbeat : the first beat, where the line puts it')
        self.assertIsNone(first_bar_downbeat(beats, [], None))
        self.assertEqual(beats[0], first_bar_downbeat(beats, [beats[0], beats[3]], None),
                         'two downbeats say no meter : the first tracked one, as before')


class ScoreMarksTest(SimpleTestCase):
    """The MARKS of a score (`common/utils/score_timing.py`, 2026-11-15) : where each bar falls in
    the audio it was taken from — written by the notation, read by the score page instead of a
    guess (measured on Fabien's split tracks : 6 to 16 s off). And the TEMPO of the played beats :
    their fit on their ranks, never their median (`audio_rhythm.beat_period`)."""

    FRAME = 512 / 22050                                  # the frame of `audio_rhythm`'s grid

    def test_a_long_intro_is_written_as_silent_bars_and_each_bar_says_where_it_falls(self):
        """The voice of a split track starts at 24.57 s : the score starts with the song, not with
        the voice — nine silent bars, then the voice, and every bar line is dated in the audio."""
        from wama.common.utils.score_timing import sync_of
        beats = [24.57 + 0.673 * i for i in range(40)]
        abc = midi_to_abc(_midi([('voice', False, [(24.57, 25.243, 67)])], metre=False),
                          beat_times=beats)
        self.assertTrue(_body(abc, 'I0').startswith('z16|' * 9 + 'G4'), _body(abc, 'I0')[:80])
        marks = sync_of(abc)
        self.assertAlmostEqual(24.57 - 36 * 0.673, marks[0][1], places=3, msg='bar 1, before the voice')
        self.assertAlmostEqual(24.57, marks[9][1], places=3, msg='bar 10 is where the voice enters')
        self.assertAlmostEqual(9 * 4 * 60000 / 89, marks[9][0], delta=1, msg='at the written tempo')

    def test_a_short_lead_in_adds_no_bar(self):
        beats = [1.0 + 0.6 * i for i in range(12)]
        abc = midi_to_abc(_midi([('voice', False, [(1.0, 1.6, 67)])], metre=False), beat_times=beats)
        self.assertTrue(_body(abc, 'I0').startswith('G4'), 'less than a bar of silence : not written')

    def test_frame_rounded_beats_give_their_true_tempo_not_their_median(self):
        """« Plus d'eau » (#1632), measured : 105 gaps of 28 frames and 211 of 29 — the median read
        89.15 per minute for a song at 90.1, and the full score wrote `Q:1/4=89`."""
        from wama.common.utils.audio_rhythm import beat_period
        gaps = [29, 29, 28] * 100
        beats = np.cumsum([1.0] + [g * self.FRAME for g in gaps])
        self.assertAlmostEqual(60 / (28 + 2 / 3) / self.FRAME, 60 / beat_period(beats), places=2)
        abc = midi_to_abc(_midi([('voice', False, [(1.0, 1.6, 67)])], metre=False),
                          beat_times=list(beats))
        self.assertIn('Q:1/4=90', abc)

    def test_a_missed_beat_moves_neither_the_tempo_nor_the_notes_after_it(self):
        from wama.common.utils.audio_rhythm import beat_period, beat_ranks
        beats = [0.5 * i for i in range(40) if i != 17]
        self.assertAlmostEqual(0.5, beat_period(beats), places=6)
        ranks, _ = beat_ranks(beats)
        self.assertEqual(list(range(17)) + list(range(18, 40)), list(ranks))

    def test_the_marks_travel_in_the_header_and_are_replaced_never_doubled(self):
        from wama.common.utils.score_timing import sync_of, with_sync
        abc = 'X:1\nM:4/4\nQ:1/4=60\nK:C\nC4|D4|\n'
        once = with_sync(abc, [(0, 2.5), (4000, 6.5)])
        self.assertIn('% wama-sync: 0:2.500 4000:6.500\nK:C', once, 'in the header, before K:')
        twice = with_sync(once, [(0, 3.0), (4000, 7.0)])
        self.assertEqual(1, twice.count('% wama-sync:'))
        self.assertEqual([(0.0, 3.0), (4000.0, 7.0)], sync_of(twice))
        self.assertIsNone(sync_of(abc))
        self.assertEqual(abc.rstrip('\n'), with_sync(once, []).rstrip('\n'), 'no pair : no marks')

    def test_a_score_drawn_from_a_cut_carries_its_marks_on_the_axis_of_the_source(self):
        """2026-12-21 (#3199, a card extracted from another : it keeps 123.08–343.17 s of a 622 s
        source). A score drawn from the kept ranges put end to end is dated on them ; the preview and
        the score page play the SOURCE, skipping what is masked — its marks come back there. A bar
        that spans a cut does not stretch over the masked part : two marks at the junction."""
        from wama.common.utils.score_timing import sync_of, sync_on_source, with_sync
        abc = with_sync('X:1\nM:4/4\nQ:1/4=60\nK:C\nC4|D4|E4|\n', [(0, 0.0), (4000, 4.0), (8000, 8.0)])
        self.assertEqual([(0.0, 123.08), (4000.0, 127.08), (8000.0, 131.08)],
                         sync_of(sync_on_source(abc, [[123.08, 343.17]])))
        self.assertEqual([(0.0, 10.0), (2999.0, 13.0), (3000.0, 20.0), (4000.0, 21.0), (8000.0, 25.0)],
                         sync_of(sync_on_source(abc, [[10.0, 13.0], [20.0, 30.0]])))
        self.assertEqual(abc, sync_on_source(abc, []), 'no cut : unchanged')
        bare = 'X:1\nK:C\nC4|\n'
        self.assertEqual(bare, sync_on_source(bare, [[10.0, 13.0]]), 'no marks : unchanged')

    def test_dated_beats_set_each_written_bar_padded_ends_and_metre_changes_included(self):
        """SheetSage2 dates its beats (instant, position, beats per bar, beat value) and WRITES its
        bars — measured on 2026-11-15 on two real outputs : a first span of an eighth « padded …
        to 4/4 with preceding rest », a last one padded behind, a 3/4 bar written `M:3/4`. Each
        written bar starts on a downbeat, at the length the score gives it."""
        from wama.common.utils.score_timing import (bar_lines_from_beats, sync_from_beats,
                                                    written_measures)
        rows = [(0.75, 1, 1, 8)]                                        # a lone eighth, first
        rows += [(1.0 + 0.5 * i, 1 + i % 4, 4, 4) for i in range(8)]    # two 4/4 bars
        rows += [(5.0 + 0.5 * i, 1 + i % 3, 3, 4) for i in range(3)]    # one 3/4 bar
        rows += [(6.5 + 0.5 * i, 1 + i % 4, 4, 4) for i in range(2)]    # half a last bar
        abc = ('X:1\nM:4/4\nL:1/8\nQ:1/4=120\nK:C\nV:1\nZ|"C"C2D2E2F2|!ff!G8|\nV:2\nZ3|\n'
               'V:1\nM:3/4\nC6|\nM:4/4\nc8|\n')
        self.assertEqual([4, 4, 4, 3, 4], written_measures(abc), 'read on the first voice')
        self.assertEqual([-1.0, 1.0, 3.0, 5.0, 6.5, 8.5], bar_lines_from_beats(rows, written_measures(abc)))
        pairs = sync_from_beats(abc, rows)
        self.assertEqual([0, 2000, 4000, 6000, 7500, 9500], [round(ms) for ms, _ in pairs],
                         'the 3/4 bar lasts three beats in the written time too')
        self.assertIsNone(bar_lines_from_beats(rows, [4, 4, 4]), 'a downbeat per written bar, or no marks')
        self.assertIsNone(sync_from_beats(abc.replace('C6|', '[Q:1/4=90]C6|'), rows),
                          'a tempo change in the body is not dated by this rule')

    def test_sheetsage_scores_carry_the_marks_of_their_dated_beats(self):
        from wama.common.backends.sheetsage2_backend import with_beat_sync
        from wama.common.utils.score_timing import sync_of
        beats = ''.join(f'{1.0 + 0.5 * i}\t{1 + i % 4}\t4\t4\n' for i in range(8))
        abc = 'X:1\nM:4/4\nQ:1/4=120\nK:C\nC4|D4|\n'
        marked = with_beat_sync(abc, {'labs': {'beat': beats}, 'abc_measures': 2})
        self.assertEqual([(0.0, 1.0), (2000.0, 3.0), (4000.0, 5.0)], sync_of(marked))
        more = ''.join(f'{1.0 + 0.5 * i}\t{1 + i % 4}\t4\t4\n' for i in range(12))
        self.assertEqual(abc, with_beat_sync(abc, {'labs': {'beat': more}, 'abc_measures': 1}),
                         'beats that do not give the written bars : the score is left as it is')

    #: What SheetSage2 writes beside its score (shapes measured on three real songs, 2026-11-25) :
    #: a pickup of two beats, two 4/4 bars, one 3/4 bar, two last beats ; « N » is no chord.
    SONG_LABS = {
        'structure': '0.0\t5.0\tintro\n5.0\t6.5\tverse\n6.5\t7.2\tverse\nbroken line\n',
        'beat': ('0.0\t3\t4\t4\n0.5\t4\t4\t4\n'
                 + ''.join(f'{1.0 + 0.5 * i}\t{1 + i % 4}\t4\t4\n' for i in range(8))
                 + ''.join(f'{5.0 + 0.5 * i}\t{1 + i}\t3\t4\n' for i in range(3))
                 + '6.5\t1\t4\t4\n7.0\t2\t4\t4\n'),
        'key': '0.0\t7.2\tC:major\n',
        'chord': '0.0\t1.0\tN\n1.0\t3.0\tC:maj\n3.0\t5.0\tC:maj\n5.0\t6.5\tG:7\n',
    }

    def test_sheetsage_keeps_the_tracks_of_the_song_it_decoded(self):
        """`ROUTE §10.7.14 ㉑` : the parts, the bars, the key and the chords the pass decodes were
        thrown away. They are read under the common names of marks — a bar from a downbeat to the
        next, numbered as the score of the same pass numbers it (`bar_lines_from_beats`)."""
        from wama.common.backends.score_extraction_base import MUSIC_TRACKS
        from wama.common.backends.sheetsage2_backend import music_marks
        found = music_marks({'labs': self.SONG_LABS, 'duration_seconds': 7.2})
        self.assertEqual(set(MUSIC_TRACKS), set(found))
        self.assertEqual([('intro', 0.0, 5.0), ('verse', 5.0, 6.5), ('verse', 6.5, 7.2)],
                         [(p['label'], p['start'], p['end']) for p in found['structure']],
                         'two verses in a row stay two verses')
        self.assertEqual(
            [(1, 0.0, 1.0, '4/4', None), (2, 1.0, 3.0, '4/4', 120.0), (3, 3.0, 5.0, '4/4', 120.0),
             (4, 5.0, 6.5, '3/4', 120.0), (5, 6.5, 7.2, '4/4', None)],
            [(m['number'], m['start'], m['end'], m['meter'], m['tempo']) for m in found['measures']],
            'the pickup is bar 1, as the score of the same pass writes it (measured : numbered 0, '
            'every part started one bar before its section of the score) ; a tempo is measured '
            'between two downbeats, on a whole bar')
        self.assertEqual([2, 4, 4, 3, 2], [m['beats'] for m in found['measures']],
                         'the beats HEARD in each bar (2026-12-06) : a two-beat pickup in 4/4 has '
                         'two, the last bar the ones the audio still plays')
        no_pickup = music_marks({'labs': {'beat': self.SONG_LABS['beat'].split('\n', 2)[2]}})
        self.assertEqual([1, 2, 3, 4], [m['number'] for m in no_pickup['measures']])
        self.assertEqual([{'start': 0.0, 'end': 7.2, 'key': 'C:major'}], found['tonality'])
        self.assertEqual([('C:maj', 1.0, 5.0), ('G:7', 5.0, 6.5)],
                         [(c['chord'], c['start'], c['end']) for c in found['chords']],
                         'a chord repeated bar after bar is one span ; « N » is no mark')
        self.assertIsNone(music_marks({'labs': {'melody_full': '1\t2\t60'}}))
        self.assertIsNone(music_marks(None))
        only_beats = music_marks({'labs': {'beat': '0.0\t2\t4\t4\n0.5\t3\t4\t4\n'}})
        self.assertIsNone(only_beats, 'no downbeat : no bar, nothing guessed')

    def test_what_the_pass_decoded_is_kept_even_when_no_score_can_be_written(self):
        import contextlib
        import sys
        import types
        from unittest import mock
        from wama.common.backends.sheetsage2_backend import SheetSage2Backend
        torch = types.SimpleNamespace(inference_mode=contextlib.nullcontext)

        class _Model:
            result = {'abc': None, 'abc_error': 'no notation', 'labs': self.SONG_LABS}

            def transcribe(self, *_args, **_kwargs):
                return self.result

        backend = SheetSage2Backend()
        self.assertIsNone(backend.marks)
        backend._model = _Model()
        with mock.patch.dict(sys.modules, {'torch': torch}):
            with self.assertRaisesRegex(RuntimeError, 'no notation'):
                backend.extract_score(model_id='SheetSage2', audio_path='song.wav')
            self.assertEqual(3, len(backend.marks['structure']))
            _Model.result = {'abc': None, 'labs': {}}
            with self.assertRaises(RuntimeError):
                backend.extract_score(model_id='SheetSage2', audio_path='song.wav')
        self.assertIsNone(backend.marks, 'the marks are those of the LAST pass')
