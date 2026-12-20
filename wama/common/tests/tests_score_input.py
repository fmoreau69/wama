"""Partitions en entrée (2026-10-01) — une NATURE de plus, et la card qui suit d'elle-même.

Demande de Fabien : « transmettre un fichier MIDI tout aussi bien qu'une partition […] la card
d'entrée se met à jour toute seule selon les capacités déclarées des moteurs ». Rien n'est écrit
pour le composer : la nature `score` est déclarée une fois (`app_registry`, `natures`), le jeton
`work_score` dit le rôle (`app_modes.INPUT_TYPES` — un port de TRAVAIL depuis le 2026-10-03 : dans un
cover, le morceau source est ce que le modèle rend), YuE2 le déclare (capacité au catalogue),
et la card en dérive son onglet — parce que le select du composer DÉCLARE que ses modèles sont
ceux de l'app (`Param.options_ports`).
"""
from django.template.loader import render_to_string
from django.test import SimpleTestCase, TestCase

from wama.model_manager.models import AIModel


def _model(key, *, task, required=(), optional=(), model_type='music'):
    return AIModel.objects.create(
        model_key=key, name=key.split(':')[-1], model_type=model_type, source=key.split(':')[0],
        vram_gb=1.0, is_available=True, is_downloaded=True, is_proposed=False,
        capabilities={'task': task, 'inputs_required': list(required),
                      'inputs_optional': list(optional)})


class ScoreNatureTest(SimpleTestCase):

    def test_scores_and_midi_files_are_their_own_nature(self):
        from wama.common.app_registry import category_of_path
        for name in ('tune.abc', 'take.mid', 'take.MIDI', 'sheet.musicxml', 'sheet.mxl'):
            self.assertEqual('score', category_of_path(name), name)
        self.assertEqual('document', category_of_path('data.xml'),
                         'a bare .xml does not say it is a score')

    def test_a_score_port_accepts_the_score_extensions_without_any_app_declaration(self):
        from wama.common.app_registry import port_accept
        self.assertEqual('.abc,.mid,.midi,.musicxml,.mxl', port_accept('composer', ['score']))

    def test_the_media_library_has_a_score_nature(self):
        from wama.media_library.natures import ASSET_NATURES, resolve_asset_type
        self.assertEqual('score', ASSET_NATURES['score'].category)
        self.assertEqual('score', resolve_asset_type('score'), 'a category resolves to its nature')

    def test_the_work_score_token_follows_the_nature(self):
        from wama.common.app_registry import normalize_types
        from wama.common.utils.app_modes import INPUT_TYPES
        token = INPUT_TYPES['work_score']
        # `multi` (2026-11-18, Fabien : « plusieurs partitions, plusieurs fichiers MIDI ») : a lot.
        self.assertEqual(('score', 'travail', True), (token['accept'], token['port'], token['multi']))
        self.assertNotIn('reference_score', INPUT_TYPES, 'replaced by work_score: a cover renders its source')
        self.assertNotIn('reference_melody', INPUT_TYPES, 'replaced by work_audio: MusicGen Melody covers it')
        self.assertTrue(token['description'])
        self.assertEqual(['score'], normalize_types([token['accept']]))


class SelectModelsOpenPortsTest(TestCase):
    """`options_ports` : les modèles que le select PROPOSE ouvrent les ports de la card."""

    def setUp(self):
        _model('composer:musicgen-melody', task='text-to-music', required=['prompt'],
               optional=['work_audio'])
        _model('huggingface:m-a-p/YuE2-3B', task='text-to-music', required=['prompt'],
               optional=['work_score'])
        _model('huggingface:org/tts', task='text-to-speech', required=['prompt'],
               optional=['reference_voice'], model_type='speech')

    def test_a_model_of_another_source_opens_its_port_in_the_composer(self):
        from wama.common.app_registry import app_input_ports
        ports = [p['id'] for p in app_input_ports('composer')]
        self.assertEqual(['prompt', 'work_audio', 'work_score'], ports)

    def test_a_select_without_the_flag_opens_nothing(self):
        """Contre-épreuve : le select de VOIX de l'avatarizer propose des modèles TTS (une étape),
        pas ceux de l'app — leur voix de référence n'ouvre pas de port chez lui."""
        from wama.common.app_registry import app_input_ports
        self.assertNotIn('reference_voice', [p['id'] for p in app_input_ports('avatarizer')])

    def test_the_second_reference_port_gets_ids_of_its_own(self):
        from wama.common.templatetags.wama_actions import input_slots
        slots = {s['id']: s for s in input_slots('composer')}
        self.assertTrue(slots['work_audio']['primary'], 'the song AUDIO is the main work port')
        self.assertFalse(slots['work_score']['primary'])
        self.assertEqual(('travail', 'score'), (slots['work_score']['group'], slots['work_score']['library_type']))

    def test_the_card_renders_both_reference_tabs_without_a_duplicate_id(self):
        html = render_to_string('common/_new_item_card_v4.html', {
            'app_id': 'composer', 'card_id': 'c', 'file_input_id': 'melodyInput',
            'drop_zone_id': 'melodySlot'})
        self.assertEqual(1, html.count('id="melodyInput"'))
        self.assertEqual(1, html.count('id="c-work_score-input"'))
        # The main tile belongs to the app's import path (`WamaImport`, attach mode, 2026-10-05);
        # only the SECOND work port is wired by the ports brick.
        self.assertIn('id="melodySlot" data-mod="import">', html)
        self.assertIn('id="c-work_score-drop" data-mod="import" data-port-import-self', html)
        # The second work port takes several scores, as its token declares (`multi`, 2026-11-18).
        self.assertIn('id="c-work_score-input" multiple accept=', html)
        self.assertIn('accept=".abc,.mid,.midi,.musicxml,.mxl"', html)


class ScoreReachesTheModelTest(TestCase):
    """De la card au moteur : la partition n'est jamais IGNORÉE — suivie, ou refusée en le disant."""

    def setUp(self):
        import os
        from django.conf import settings
        from django.contrib.auth import get_user_model
        _model('composer:musicgen-small', task='text-to-music', required=['prompt'])
        _model('huggingface:m-a-p/YuE2-3B', task='text-to-music', required=['prompt'],
               optional=['work_score'])
        # An account that may use the composer : the tool passes the app's gate (`_refus_app`).
        self.user = get_user_model().objects.create_superuser('score_owner', password='x')
        self.rel = f'users/{self.user.id}/temp/tune.abc'
        path = os.path.join(settings.MEDIA_ROOT, self.rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write('X:1\nK:C\nCDEF|\n')

    def _compose(self, model=None, **kwargs):
        """The composer's tool — DERIVED from its card (2026-11-26) : one argument per port."""
        from unittest import mock
        from wama.tool_api import TOOL_REGISTRY, tool_arg_names
        if 'work_score' not in tool_arg_names('add_to_composer'):
            self.skipTest('the score port comes from the catalogue models (YuE2) : none here')
        with mock.patch('wama.composer.tasks.compose_task.apply_async') as dispatch:
            dispatch.return_value.id = 'no-task'
            args = {'prompt': 'a calm song', 'work_score': self.rel, **kwargs}
            return TOOL_REGISTRY['add_to_composer'](
                self.user, **({'model': model} if model else {}),
                **{k: v for k, v in args.items() if v is not None})

    def test_the_tool_rejects_a_score_for_a_model_without_it(self):
        from wama.composer.models import ComposerGeneration
        result = self._compose('composer:musicgen-small')
        self.assertIn('error', result)
        self.assertFalse(ComposerGeneration.objects.filter(user=self.user).exists(),
                         'refused BEFORE anything is created')

    def test_the_tool_asks_for_scores_alone_without_a_prompt(self):
        """2026-11-07 (« rendu facultatif ») : the scores of a song are asked WITHOUT a prompt and
        without rendering — `generate_audio=False`, as on the card. The SIGNATURE says so too
        (2026-11-17, `tool_usage` : the stems of a song asked without a prompt ended in a
        `TypeError` on 14/11) — no prompt is passed here. Since 2026-11-26 the tool is the card's
        deposit : an empty prompt is the card's RANDOM generation (its placeholder says so), not a
        refusal the tool alone made."""
        from wama.composer.models import ComposerGeneration
        from wama.tool_api import tool_input_schema
        self.assertNotIn('prompt', tool_input_schema('add_to_composer').get('required', []))
        result = self._compose('huggingface:m-a-p/YuE2-3B', prompt=None, generate_audio=False)
        gen = ComposerGeneration.objects.get(pk=result['item_id'])
        self.assertEqual(('', False), (gen.prompt, gen.generate_audio))

    def test_the_tool_points_the_score_for_a_model_that_follows_it(self):
        from wama.composer.models import ComposerGeneration
        result = self._compose('huggingface:m-a-p/YuE2-3B')
        gen = ComposerGeneration.objects.get(pk=result['item_id'])
        self.assertEqual(self.rel, gen.reference_score.name, 'a designated file is POINTED, not copied')

    def test_auto_draws_among_the_models_that_follow_the_score(self):
        from unittest import mock
        from wama.composer.models import ComposerGeneration
        from wama.composer.utils.auto_model import resolve_auto_model
        gen = ComposerGeneration.objects.create(user=self.user, prompt='x', model='auto:text-to-music',
                                                reference_score=self.rel)
        seen = {}

        def fake_select(source, **kw):
            seen.update(kw)
            return 'huggingface:m-a-p/YuE2-3B'

        with mock.patch('wama.model_manager.services.select_model_id', fake_select):
            resolve_auto_model(gen)
        self.assertIn('work_score', seen.get('consumes') or [])

    def test_the_studio_node_port_is_read_by_the_tool(self):
        from wama.studio.services.generic_runner import unwired_ports
        self.assertEqual([], unwired_ports('composer'), 'both songs to cover reach the tool')


#: A four-note MusicXML score (C D E F, quarters, 4/4) — the smallest a converter must read.
MUSICXML_CDEF = (
    '<?xml version="1.0" encoding="UTF-8"?><score-partwise version="4.0">'
    '<part-list><score-part id="P1"><part-name>Voix</part-name></score-part></part-list>'
    '<part id="P1"><measure number="1"><attributes><divisions>1</divisions><key><fifths>0</fifths>'
    '</key><time><beats>4</beats><beat-type>4</beat-type></time><clef><sign>G</sign><line>2</line>'
    '</clef></attributes>' + ''.join(
        f'<note><pitch><step>{step}</step><octave>4</octave></pitch><duration>1</duration>'
        f'<type>quarter</type></note>' for step in 'CDEF') + '</measure></part></score-partwise>')
MXL_CONTAINER = ('<?xml version="1.0" encoding="UTF-8"?><container><rootfiles>'
                 '<rootfile full-path="score.xml"/></rootfiles></container>')


class EnginesFollowOrRefuseTheScoreTest(SimpleTestCase):

    def test_an_engine_without_scores_rejects_one_in_words(self):
        from wama.common.backends.music_generation_base import MusicGenerationBackend
        with self.assertRaisesMessage(ValueError, 'ne suit pas de partition'):
            MusicGenerationBackend.refuse_score('/x/tune.abc', 'AudioCraft')
        MusicGenerationBackend.refuse_score(None, 'AudioCraft')     # rien fourni : rien à dire

    def test_yue2_reads_an_abc_and_a_musicxml_score_and_rejects_an_empty_one_in_words(self):
        """MusicXML was refused for want of a conversion until 2026-11-06 : it now goes through
        the common brick (`musicxml_score.musicxml_to_abc`, xml2abc), plain or compressed (.mxl)."""
        import tempfile
        import zipfile
        from pathlib import Path
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        with tempfile.TemporaryDirectory() as tmp:
            abc = Path(tmp, 'tune.abc')
            abc.write_text('X:1\nK:C\nCDEF|\n', encoding='utf-8')
            self.assertTrue(YuE2Backend._score_abc(str(abc)).startswith('X:1'))
            xml = Path(tmp, 'tune.musicxml')
            xml.write_text(MUSICXML_CDEF, encoding='utf-8')
            self.assertIn('C D E F', YuE2Backend._score_abc(str(xml)))
            mxl = Path(tmp, 'tune.mxl')
            with zipfile.ZipFile(mxl, 'w') as archive:
                archive.writestr('META-INF/container.xml', MXL_CONTAINER)
                archive.writestr('score.xml', MUSICXML_CDEF)
            self.assertIn('C D E F', YuE2Backend._score_abc(str(mxl)))
            empty = Path(tmp, 'empty.musicxml')
            empty.write_text('<score-partwise/>', encoding='utf-8')
            with self.assertRaisesMessage(ValueError, 'MusicXML'):
                YuE2Backend._score_abc(str(empty))

    @staticmethod
    def _midi(path, notes, *, drum=None, tempo_bpm=90, meter=(3, 4), key='G'):
        """Un petit MIDI : `notes` = [(début, durée, hauteur)] en noires ; 480 ticks par noire."""
        import mido
        mid = mido.MidiFile(ticks_per_beat=480)
        track = mido.MidiTrack()
        mid.tracks.append(track)
        track.append(mido.MetaMessage('set_tempo', tempo=mido.bpm2tempo(tempo_bpm), time=0))
        track.append(mido.MetaMessage('time_signature', numerator=meter[0], denominator=meter[1], time=0))
        track.append(mido.MetaMessage('key_signature', key=key, time=0))
        events = []
        for start, dur, pitch in notes:
            events += [(start * 480, 'note_on', pitch, 0), ((start + dur) * 480, 'note_off', pitch, 0)]
        if drum:
            events += [(0, 'note_on', drum, 9), (480, 'note_off', drum, 9)]
        now = 0
        for tick, kind, pitch, channel in sorted(events, key=lambda e: (e[0], e[1] == 'note_on')):
            track.append(mido.Message(kind, note=pitch, velocity=80, channel=channel, time=int(tick - now)))
            now = tick
        mid.save(path)

    @staticmethod
    def _full_score_midi(parts) -> bytes:
        """A multi-part MIDI : `parts` = [(name, is_drum, [(start s, end s, pitch)])] at 120 bpm."""
        import io

        import pretty_midi
        pm = pretty_midi.PrettyMIDI(initial_tempo=120.0)
        pm.time_signature_changes.append(pretty_midi.TimeSignature(4, 4, 0))
        for name, drum, notes in parts:
            inst = pretty_midi.Instrument(program=0, is_drum=drum, name=name)
            inst.notes = [pretty_midi.Note(100, p, s, e) for s, e, p in notes]
            pm.instruments.append(inst)
        buffer = io.BytesIO()
        pm.write(buffer)
        return buffer.getvalue()

    def test_a_full_score_is_brought_back_to_the_sung_part_yue2_follows(self):
        """2026-10-26, Fabien : « si l'on fournit une partition complète, que se passe-t-il, YuE2
        n'utilisant qu'une partition réduite ? » — YuE2 follows `Vocal` (+ `Ins`, chords) ; a
        score with one part per instrument keeps its SUNG part, named `Vocal`. Read through
        `_score_abc`, what the engine calls on a given score — not the reduction alone."""
        import tempfile
        from pathlib import Path
        from wama.common.backends.yue2_3b_backend import YuE2Backend, cot_for_score
        from wama.common.utils.midi_score import midi_to_abc
        full = midi_to_abc(self._full_score_midi([
            ('flutes', False, [(0, .5, 84)]),
            ('voice', False, [(0, .5, 67), (.5, 1, 69)]),
            ('electric bass', False, [(0, 1, 40)]),
            ('drums', True, [(0, .1, 36)])]))
        with tempfile.TemporaryDirectory() as tmp:
            given = Path(tmp, 'full.abc')
            given.write_text(full, encoding='utf-8')
            sheet = YuE2Backend._score_abc(str(given))
        self.assertIn('V: Vocal clef=treble name="Vocal Melody"', sheet)
        self.assertNotIn('Flûtes', sheet)
        self.assertNotIn('Basse', sheet)
        self.assertNotIn('%%percmap', sheet, 'the drum map speaks of a part that is gone')
        self.assertNotIn('%%score', sheet)
        self.assertIn('K:C', sheet)
        body = sheet.split('V: Vocal\n', 1)[1]
        self.assertIn('G', body)
        self.assertIn('A', body)
        self.assertNotIn("c'", body, 'not a note of the flute')
        self.assertEqual('melody', cot_for_score(sheet), 'a melody without chords : the cover chain')

    def _render_with(self, prompt, abc_text):
        """What the YuE2 engine receives from `generate` for `prompt` and a given ABC score : the
        vendored pipeline is replaced by a recorder — nothing is loaded, nothing rendered."""
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        received = {}

        def pipeline(**kwargs):
            received.update(kwargs)
            return SimpleNamespace(save=lambda path: path, audio=None, sample_rate=0)
        engine = YuE2Backend()
        engine._pipeline, engine._warm = pipeline, True
        with tempfile.TemporaryDirectory() as tmp:
            given = Path(tmp, 'score.abc')
            given.write_text(abc_text, encoding='utf-8')
            engine.generate(model_id='m-a-p/YuE2-3B', prompt=prompt, duration=30,
                            output_path=str(Path(tmp, 'out.wav')), score_path=str(given))
        return received

    def test_without_lyrics_the_sung_melody_moves_to_the_instrumental_voice(self):
        """2026-12-20, card #3199 (Fabien : « J'ai demandé une instrumentale, mais il y a du
        chant ») : no lyrics reached the engine, but the score's `Vocal` voice carried 157 notes,
        and YuE2 sang them. The engine's own recipe for instrumental music moves every `Vocal`
        note into `Ins` and says « no vocals » in the style (`instrumentalize.convert_score`). A
        section label the engine does not know (`% silence`, written by SheetSage2) does not stop
        it. Counter-proof : with lyrics, the score and the style are given as they are."""
        from pathlib import Path
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        reader = YuE2Backend.import_vendored('abc_tools', subdir=YuE2Backend.SCORE_READER_DIR)
        native = (Path(__file__).resolve().parents[1] / 'backends' / 'vendor' / 'yue' / 'examples'
                  / 'score.abc').read_text(encoding='utf-8')
        native = native.replace('% chorus', '% silence', 1)
        sung = reader.parse_abc(native).voices['Vocal'].notes
        self.assertTrue(sung, 'non-vacuity : the witness score has a sung melody')

        plain = self._render_with('modern rock, drums, bass', native)
        played = reader.parse_abc(plain['abc'])
        self.assertEqual([], played.voices['Vocal'].notes, 'nothing left to sing')
        self.assertTrue(all(note in played.voices['Ins'].notes for note in sung),
                        'every sung note is played, unchanged')
        self.assertEqual('Instrumental, modern rock, drums, bass, no vocals', plain['style'])
        self.assertEqual('[instrumental]', plain['lyrics'], 'the split convention, unchanged')

        song = self._render_with('modern rock\n\n[verse]\nla mer', native)
        self.assertEqual(sung, reader.parse_abc(song['abc']).voices['Vocal'].notes)
        self.assertEqual('modern rock', song['style'])

    def test_a_score_already_in_yue2_form_or_without_voices_is_left_as_it_is(self):
        from wama.common.backends.yue2_3b_backend import lead_sheet_abc
        sheet = ('X:1\nL:1/16\nV: Vocal clef=treble name="Vocal Melody" snm="Vocal"\n'
                 'V: Ins clef=treble name="Ins Melody" snm="Inst."\nK:Am\nV: Vocal\n"Am"A4|\n'
                 'V: Ins\nZ|\n')
        self.assertEqual(sheet, lead_sheet_abc(sheet))
        self.assertEqual('X:1\nK:C\nCDEF|\n', lead_sheet_abc('X:1\nK:C\nCDEF|\n'))

    def test_a_full_score_midi_gives_its_sung_part_not_the_top_line(self):
        import tempfile
        from pathlib import Path
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, 'full.mid')
            path.write_bytes(self._full_score_midi([
                ('flutes', False, [(0, .5, 84), (.5, 1, 86)]),
                ('voice', False, [(0, .5, 67), (.5, 1, 69)])]))
            events = YuE2Backend._midi_events(str(path))
        self.assertEqual([67, 69], [n[2] for n in events['notes']],
                         'the voice, not the flute above it')

    def test_yue2_turns_a_midi_into_its_own_abc_dialect_through_the_engine_compiler(self):
        import tempfile
        from pathlib import Path
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp, 'tune.mid'))
            # Un accord (G4+B4+D5) à l'attaque, puis deux notes ; une note de batterie à écarter.
            self._midi(path, [(0, 1, 67), (0, 1, 71), (0, 1, 74), (1, 1, 72), (2, 1, 71)], drum=36)
            events = YuE2Backend._midi_events(path)
            self.assertEqual((90, 'G', [{'meter': '3/4'}]), (events['bpm'], events['key'], events['bars']))
            self.assertEqual([['0', '1', 74], ['1', '1', 72], ['2', '1', 71]], events['notes'],
                             'the chord is reduced to its TOP note, the drum is left out')
            abc = YuE2Backend._score_abc(path)
        self.assertIn('V: Ins', abc)
        self.assertIn('Q:1/4=90', abc)
        self.assertIn('K:G', abc)
