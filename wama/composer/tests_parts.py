"""The composer's optional process `parts` (2026-10-16): the RENDERED song → its full score, one
part per instrument (task `audio-to-midi`, MuScriptor), written in ABC by the common notation
(`common/utils/midi_score.py`) and read on the score page under the melody.

What each test holds:
  * the process only runs when the card asks for it (`extract_parts`) AND a model of the task is
    installed ; it is a BRANCH of the render, beside the output (2026-10-26), and reads the
    render's audio — a new output format does not stale it ;
  * its model is not the card's: chosen on the card (`parts_model`, 2026-10-19) or drawn by task
    under « auto », asked from the route, released at once, named on its execution line ;
  * the MIDI is written as a score output of the card, never handed to the render ;
  * a failed transcription fails the card's line and releases the model.

No model, no GPU: the engines are stand-ins (the ones of `tests_pipeline`, plus a transcriber).
"""
import io
import json
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from wama.common.models import JOB_FAILURE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.composer import tasks
from wama.composer.models import ComposerGeneration
from wama.composer.tests_pipeline import (COVER_MODEL, ENGINES, PLAIN_MODEL, SFX_MODEL, _PlainEngine,
                                          catalogue_rows)
from wama.composer.tests_task import _celery_task

TRANSCRIBER = 'huggingface:MuScriptor/muscriptor-large'
#: A second model of the task, CHOSEN on the card (`parts_model`) — the draw never returns it.
OTHER_TRANSCRIBER = 'huggingface:org/other-transcriber'
#: The model of the `separate` process (2026-11-12), drawn by its task.
SEPARATOR = 'demucs:htdemucs_6s'
OTHER_SEPARATOR = 'demucs:htdemucs_ft'


def _two_parts_midi() -> bytes:
    import pretty_midi
    pm = pretty_midi.PrettyMIDI(initial_tempo=120.0)
    pm.time_signature_changes.append(pretty_midi.TimeSignature(4, 4, 0))
    for name, pitch in (('voice', 67), ('electric bass', 40)):
        inst = pretty_midi.Instrument(program=0, name=name)
        inst.notes = [pretty_midi.Note(100, pitch, 0.0, 1.0)]
        pm.instruments.append(inst)
    buffer = io.BytesIO()
    pm.write(buffer)
    return buffer.getvalue()


class _Transcriber:
    """Stand-in of a MIDI-extraction backend (`MidiExtractionBackend`)."""
    built, unloaded, calls = 0, 0, []
    error = None

    def __init__(self):
        type(self).built += 1

    def unload(self):
        _Transcriber.unloaded += 1

    def extract_midi(self, **kwargs):
        _Transcriber.calls.append(kwargs)
        if _Transcriber.error:
            raise _Transcriber.error
        return _two_parts_midi()


class _Separator:
    """Stand-in of a source-separation backend (`SourceSeparationBackend`): two stems, written."""
    built, unloaded, calls = 0, 0, []

    def __init__(self):
        type(self).built += 1

    def unload(self):
        _Separator.unloaded += 1

    def separate_sources(self, model_id, audio_path, output_dir, progress_callback=None, stems=None,
                         kept=None):
        _Separator.calls.append({'model_id': model_id, 'audio_path': audio_path, 'stems': stems,
                                 'kept': kept})
        out = {}
        for stem in ('vocals', 'drums'):
            path = Path(output_dir) / f'{stem}.wav'
            path.write_bytes(b'RIFF' + stem.encode() + b'\0' * 32)
            out[stem] = str(path)
        return out


class _InputProcessCase(TestCase):
    """What the processes that read the INPUT audio with a model of THEIR OWN task share (the full
    score, the separated stems) : the cover, the draw by task, the run with stand-in engines."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('composer_parts', password='x')
        _PlainEngine.renders = []
        _Transcriber.built, _Transcriber.unloaded, _Transcriber.calls, _Transcriber.error = 0, 0, [], None
        _Separator.built, _Separator.unloaded, _Separator.calls = 0, 0, []
        self.installed = True
        self.draws, self.asked = [], []
        self.pulses = []                       # the audios whose played beats were asked for
        self.pulse_cuts = []                   # ... and the pointers of the cut they were read at
        catalogue_rows()

    def _draw(self, source=None, requested=None, fallback=None, task=None, **domain):
        """The common selector's draw (`select_model_id`), stood in BELOW the composer's choice
        (`model_choice.parts_extractor`), which these tests hold : the installed model of the task."""
        self.draws.append({'task': task, **domain})
        drawn = {'audio-to-midi': TRANSCRIBER, 'audio-source-separation': SEPARATOR}.get(task)
        return drawn if (self.installed and drawn) else fallback

    def _cover(self) -> str:
        """An audio of the song to cover (`melody_reference`) : the INPUT the full score reads."""
        rel = 'users/1/temp/cover.wav'
        (Path(self.tmp) / rel).parent.mkdir(parents=True, exist_ok=True)
        (Path(self.tmp) / rel).write_bytes(b'RIFF' + b'\0' * 64)
        return rel

    def _run(self, gen=None, process=None, **fields):
        if gen is None:
            # A model that TAKES a cover (`ProcessSpec.needs` of `parts`, 2026-11-05) : the full
            # score of a cover has no object under a model that takes none.
            gen = ComposerGeneration.objects.create(user=self.user, prompt='pop song',
                                                    model=COVER_MODEL, status='RUNNING', **fields)
        engines = {**ENGINES, TRANSCRIBER: _Transcriber, OTHER_TRANSCRIBER: _Transcriber,
                   SEPARATOR: _Separator, OTHER_SEPARATOR: _Separator}
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.common.backends.manager.backend_for_key',
                           side_effect=lambda key: engines.get(key)), \
                mock.patch('wama.model_manager.services.select_model_id', side_effect=self._draw), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed',
                           side_effect=lambda key, **kw: self.asked.append(key) or True), \
                mock.patch('wama.composer.utils.model_choice.parts_extraction_available',
                           side_effect=lambda: self.installed), \
                mock.patch('wama.composer.utils.model_choice.stem_separation_available',
                           side_effect=lambda: self.installed), \
                mock.patch('wama.common.utils.audio_rhythm.beat_grid',
                           side_effect=lambda path, kept=None: self.pulses.append(path)
                           or self.pulse_cuts.append(kept)), \
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=lambda app, field, text, **kw: text), \
                mock.patch('wama.common.utils.model_readiness.warn_if_weights_missing'), \
                mock.patch('wama.composer.utils.model_config.clamp_duration',
                           side_effect=lambda value, model_id=None: value), \
                mock.patch('wama.model_manager.services.eta_estimator.record_run'):
            tasks.compose_task.run.__func__(_celery_task(), gen.pk, process)
        return ComposerGeneration.objects.get(pk=gen.pk)

    def _states(self, gen):
        return {row.node_id: row.status for row in process_runs.lines(gen)}


class FullScoreTest(_InputProcessCase):

    def test_the_full_score_reads_the_input_audio_when_the_card_asks(self):
        """2026-10-26, Fabien : « la partition devrait refléter cet audio d'entrée » — the full
        score describes the SAME audio as the reduced one : the cover, not the song produced."""
        from django.conf import settings
        cover = self._cover()
        gen = self._run(extract_parts=True, melody_reference=cover)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['parts'])
        self.assertEqual(str(Path(settings.MEDIA_ROOT) / cover),
                         str(Path(_Transcriber.calls[0]['audio_path'])), 'the cover is read')
        self.assertIn(f'/score{gen.pk}_', gen.parts_score.name, 'named by its nature : a score')
        written = (Path(self.tmp) / gen.parts_score.name).read_text(encoding='utf-8')
        self.assertIn('name="Voix"', written)
        self.assertIn('name="Basse électrique"', written)
        self.assertIn('\nT:cover\n', written, 'titled by its song, not by the number of the card')
        from wama.composer.function_specs import PIPELINE
        self.assertEqual([], list(PIPELINE.spec('parts').depends_on), 'an INPUT reading')

    def test_a_split_track_takes_the_pulse_of_its_mix(self):
        """2026-11-15, measured on « Plus d'eau » : a voice alone has no drums, its played beats
        drifted from 86 to 96 per minute where the mix holds 90.1 within 0.09 s. A track keeps the
        time of its mix to the sample : its full score is written on the beats of the mix."""
        from django.conf import settings
        mix = self._cover()
        source = ComposerGeneration.objects.create(user=self.user, prompt='pop song',
                                                   model=COVER_MODEL, melody_reference=mix)
        voice = 'users/1/temp/voice.wav'
        (Path(self.tmp) / voice).write_bytes(b'RIFF' + b'\0' * 64)
        track = ComposerGeneration.objects.create(
            user=self.user, prompt='pop song', model=COVER_MODEL, status='RUNNING',
            extract_parts=True, melody_reference=voice, derived_from=source, derived_role='vocals')
        gen = self._run(track)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual(str(Path(settings.MEDIA_ROOT) / voice),
                         str(Path(_Transcriber.calls[0]['audio_path'])), 'the notes : of the track')
        self.assertEqual([str(Path(settings.MEDIA_ROOT) / mix)], [str(Path(p)) for p in self.pulses],
                         'the beats : of the mix')
        # 2026-12-24 (#1632 : the four tracks wrote their bar 1 one bar away from their song) : the
        # ENGINE reads its own grid — tempo, metre, bar 1 — on the mix too (`pulse_path`).
        self.assertEqual(str(Path(settings.MEDIA_ROOT) / mix),
                         str(Path(_Transcriber.calls[0]['pulse_path'])), 'the bars : of the mix')
        self.assertNotIn('pulse_kept', _Transcriber.calls[0], 'an origin nothing cuts')
        self._run(extract_parts=True, melody_reference=mix)
        self.assertEqual(str(Path(settings.MEDIA_ROOT) / mix), str(Path(self.pulses[-1])),
                         'a card of its own reads its own pulse')
        self.assertNotIn('pulse_path', _Transcriber.calls[-1], 'and its own grid')

    def test_under_a_cut_the_engines_get_the_source_and_its_kept_pointers(self):
        """2026-12-21, Fabien (#3199, extraite de #2764) : « des pointages temporels virtuels, pas de
        coupes numériques de fichier ». The full score's engine and its beat grid get the SOURCE
        and the ranges the card keeps ; a track separated from a cut card reads the pulse of its
        mix at the pointers of the ORIGIN's cut. No file of the zone is written."""
        from django.conf import settings
        kept = [[1.0, 2.0], [3.0, 4.5]]
        mix = self._cover()
        source = ComposerGeneration.objects.create(user=self.user, prompt='pop song',
                                                   model=COVER_MODEL, melody_reference=mix)
        cut = {source.pk: kept}

        def card_kept(card, port, rank=0):
            ranges = cut.get(card.pk) or []
            return {'kept': ranges, 'duration': 5.0, 'kept_duration': 2.5} if ranges else {}
        with mock.patch('wama.common.utils.media_cut.card_kept', side_effect=card_kept), \
                mock.patch('wama.common.utils.audio_decode.write_kept',
                           side_effect=AssertionError('no digital cut of the file')):
            ComposerGeneration.objects.filter(pk=source.pk).update(extract_parts=True,
                                                                   status='RUNNING')
            gen = self._run(ComposerGeneration.objects.get(pk=source.pk))
            self.assertEqual('SUCCESS', gen.status, gen.error_message)
            self.assertEqual((str(Path(settings.MEDIA_ROOT) / mix), kept),
                             (str(Path(_Transcriber.calls[-1]['audio_path'])),
                              _Transcriber.calls[-1].get('kept')), 'the source, with its pointers')
            self.assertEqual(kept, self.pulse_cuts[-1], 'the beats : at the same pointers')
            voice = 'users/1/temp/voice.wav'
            (Path(self.tmp) / voice).write_bytes(b'RIFF' + b'\0' * 64)
            track = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, status='RUNNING',
                extract_parts=True, melody_reference=voice, derived_from=source,
                derived_role='vocals')
            self._run(track)
            self.assertIsNone(_Transcriber.calls[-1].get('kept'), 'the track is a file of its own')
            self.assertEqual((str(Path(settings.MEDIA_ROOT) / mix), kept),
                             (str(Path(self.pulses[-1])), self.pulse_cuts[-1]),
                             'its pulse : the mix, at the pointers of the origin')
            # 2026-12-24 : the engine's own grid is read there too, at the same pointers …
            self.assertEqual((str(Path(settings.MEDIA_ROOT) / mix), kept),
                             (str(Path(_Transcriber.calls[-1]['pulse_path'])),
                              _Transcriber.calls[-1]['pulse_kept']))
            # … but a track its OWN card cuts no longer holds the time of its song : its own grid.
            cut[track.pk] = [[0.5, 1.5]]
            ComposerGeneration.objects.filter(pk=track.pk).update(status='RUNNING')
            self._run(ComposerGeneration.objects.get(pk=track.pk))
            self.assertEqual([[0.5, 1.5]], _Transcriber.calls[-1].get('kept'))
            self.assertNotIn('pulse_path', _Transcriber.calls[-1])
            # … and its played beats are its own too (fresh reviewer, 2026-12-24 : the rule held for the
            # engine's grid alone — the notes of a cut track were laid on the beats of the whole song).
            self.assertEqual((str(Path(settings.MEDIA_ROOT) / voice), [[0.5, 1.5]]),
                             (str(Path(self.pulses[-1])), self.pulse_cuts[-1]))
            # The track of an EXTRACT follows its extract, not the root of the line (same review) : the
            # extract points at the same file with its own kept ranges, and the track was drawn from those.
            from wama.common.utils.derived_cards import SEGMENT_ROLE, part_source
            extract = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, melody_reference=mix,
                derived_from=source, derived_role=SEGMENT_ROLE + 'chorus')
            cut[extract.pk] = [[3.0, 4.0]]
            drums = 'users/1/temp/drums.wav'
            (Path(self.tmp) / drums).write_bytes(b'RIFF' + b'\0' * 64)
            part = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, status='RUNNING',
                extract_parts=True, melody_reference=drums, derived_from=extract, derived_role='drums')
            self.assertEqual((extract.pk, extract.pk, source.pk),
                             (part_source(part).pk, part_source(extract).pk, part_source(source).pk))
            self._run(part)
            self.assertEqual((str(Path(settings.MEDIA_ROOT) / mix), [[3.0, 4.0]]),
                             (str(Path(_Transcriber.calls[-1]['pulse_path'])),
                              _Transcriber.calls[-1]['pulse_kept']), 'the bars of the EXTRACT')
            self.assertEqual([[3.0, 4.0]], self.pulse_cuts[-1])
            # A VARIATION replays the same input as its source, on the same axis : the climb goes THROUGH
            # it (second fresh reviewer, same day — the variation of a track lost the bars of its song).
            from wama.common.utils.derived_cards import variation_role
            bass = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, melody_reference=drums,
                derived_from=source, derived_role='bass')
            again = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, status='RUNNING',
                extract_parts=True, melody_reference=drums, derived_from=bass,
                derived_role=variation_role('another-model'))
            self.assertEqual(source.pk, part_source(again).pk)
            self._run(again)
            self.assertEqual((str(Path(settings.MEDIA_ROOT) / mix), kept),
                             (str(Path(_Transcriber.calls[-1]['pulse_path'])),
                              _Transcriber.calls[-1]['pulse_kept']), 'the bars of the SONG')
            # … but the variation of a whole SONG is the part of nothing : itself, with ITS cut and not
            # the one its source took afterwards — and a track drawn from it follows IT (fresh reviewer on
            # `f50d7d75b` : gone through everywhere, a variation got a grid shifted by what its source hid).
            twin = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, status='RUNNING',
                extract_parts=True, melody_reference=mix, derived_from=source,
                derived_role=variation_role('another-model'))
            drawn = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, melody_reference=drums,
                derived_from=twin, derived_role='drums')
            self.assertEqual((twin.pk, twin.pk), (part_source(twin).pk, part_source(drawn).pk))
            self._run(twin)
            self.assertNotIn('pulse_path', _Transcriber.calls[-1])
            # … and the variation of a track whose song is GONE stays itself : the track is no origin, and
            # its cut is not the variation's (fresh reviewer on `a81a64c26`).
            lone = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, melody_reference=drums,
                derived_role='bass')
            echo = ComposerGeneration.objects.create(
                user=self.user, prompt='pop song', model=COVER_MODEL, melody_reference=drums,
                derived_from=lone, derived_role=variation_role('another-model'))
            self.assertEqual((echo.pk, lone.pk), (part_source(echo).pk, part_source(lone).pk))

    def test_the_climb_to_the_origin_is_bounded(self):
        """2026-11-16 : a test double that makes up a new source at each access (`MagicMock`) sent
        `origin_of` climbing until the kernel killed the suite at 42 GB, without a verdict."""
        from wama.common.utils.derived_cards import ORIGIN_DEPTH, origin_of
        endless = mock.MagicMock()
        self.assertIsNotNone(origin_of(endless))
        depth, card = 0, endless
        while card is not origin_of(endless) and depth <= ORIGIN_DEPTH:
            card, depth = card.derived_from, depth + 1
        self.assertEqual(ORIGIN_DEPTH, depth, 'it stops at the bound, not before nor after')
        # … and so is the climb to the card a part was drawn from (`part_source`, 2026-12-24).
        from wama.common.utils.derived_cards import part_source

        class Endless:
            derived_role, derived_from_id = 'drums', 1

            def __init__(self, depth=0):
                self.pk = self.depth = depth

            @property
            def derived_from(self):
                if self.depth > ORIGIN_DEPTH + 2:
                    raise AssertionError('the climb is no longer bounded')
                return Endless(self.depth + 1)
        with mock.patch('wama.common.utils.media_marks.card_cuts', return_value=False):
            self.assertEqual(ORIGIN_DEPTH, part_source(Endless()).depth)

    def test_without_a_cover_or_with_an_imported_score_there_is_nothing_to_read(self):
        gen = self._run(extract_parts=True)
        self.assertNotIn('parts', self._states(gen), 'no input audio')
        self.assertEqual([], _Transcriber.calls)
        from wama.composer.function_specs import PIPELINE
        imported = ComposerGeneration(melody_reference=self._cover(), reference_score='x.abc',
                                      extract_parts=True)
        self.assertFalse(PIPELINE.spec('parts').applies(imported, PLAIN_MODEL),
                         'an IMPORTED score is the input itself')

    def test_its_model_is_drawn_by_task_released_and_named_on_its_line(self):
        gen = self._run(extract_parts=True, melody_reference=self._cover())
        self.assertEqual((1, 1), (_Transcriber.built, _Transcriber.unloaded))
        line = process_runs.line(gen, 'parts')
        self.assertEqual((gen.parts_score.name, 'composer.parts', TRANSCRIBER),
                         (line.output_ref, line.process_key, line.model_key))

    def test_the_model_chosen_on_the_card_writes_the_full_score(self):
        """2026-10-19 : several models can write this process ; the card names one
        (`parts_model`). It is not drawn, it is asked from the ROUTE (absent, installed while the
        task waits), loaded and named on the line."""
        gen = self._run(extract_parts=True, parts_model=OTHER_TRANSCRIBER,
                        melody_reference=self._cover())
        self.assertEqual(JOB_SUCCESS, self._states(gen)['parts'], gen.error_message)
        self.assertEqual(OTHER_TRANSCRIBER, process_runs.line(gen, 'parts').model_key)
        self.assertEqual('org/other-transcriber', _Transcriber.calls[0]['model_id'])
        self.assertIn(OTHER_TRANSCRIBER, self.asked)
        self.assertEqual([], [d for d in self.draws if d['task'] == 'audio-to-midi'])

    def test_under_auto_the_draw_is_made_for_the_card(self):
        """« auto » : the common selector draws among the task's models FOR this card — its
        account and its quality cursor, the ones its select's forecast reads."""
        gen = self._run(extract_parts=True, quality_intent=10, melody_reference=self._cover())
        self.assertEqual(TRANSCRIBER, process_runs.line(gen, 'parts').model_key)
        (draw,) = [d for d in self.draws if d['task'] == 'audio-to-midi']
        self.assertEqual((10, self.user.pk), (draw.get('quality_intent'), draw['user'].pk))
        self.assertIn(TRANSCRIBER, self.asked)

    def test_without_the_toggle_nothing_is_transcribed(self):
        gen = self._run(melody_reference=self._cover())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertNotIn('parts', self._states(gen))
        self.assertNotIn('rendered_parts', self._states(gen))
        self.assertEqual([], _Transcriber.calls)

    def test_without_a_model_of_the_task_the_process_does_not_take_place(self):
        self.installed = False
        gen = self._run(extract_parts=True, extract_rendered_parts=True,
                        melody_reference=self._cover())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertNotIn('parts', self._states(gen))
        self.assertNotIn('rendered_parts', self._states(gen))
        self.assertEqual([], _Transcriber.calls)

    def test_turned_on_after_the_song_only_the_full_score_is_played(self):
        """The gesture of #849 (2026-10-19): a song rendered without the toggle, the toggle turned
        on, the card relaunched — the full score is written, the song is not rendered again."""
        gen = self._run(melody_reference=self._cover())
        self.assertNotIn('parts', self._states(gen))
        ComposerGeneration.objects.filter(pk=gen.pk).update(extract_parts=True, status='RUNNING')
        gen = self._run(ComposerGeneration.objects.get(pk=gen.pk))
        self.assertEqual(JOB_SUCCESS, self._states(gen)['parts'], gen.error_message)
        self.assertTrue(gen.parts_score)
        self.assertEqual(1, len(_PlainEngine.renders), 'the song is not rendered again')

    def test_the_score_of_the_render_reads_the_song_produced(self):
        """2026-10-26, Fabien : « on propose les deux, l'entrée et la sortie » — the score of the
        RENDER, a branch of it, written beside the input's full score, never in its place."""
        from wama.common.services.output_process import output_sources
        gen = self._run(extract_parts=True, extract_rendered_parts=True,
                        melody_reference=self._cover())
        self.assertEqual((JOB_SUCCESS, JOB_SUCCESS),
                         (self._states(gen)['parts'], self._states(gen)['rendered_parts']),
                         gen.error_message)
        read = {Path(call['audio_path']).name for call in _Transcriber.calls}
        self.assertIn(Path(output_sources(gen, 'audio_output')[0]).name, read,
                      "the render's audio, whatever the output did")
        self.assertIn('cover.wav', read, 'and the cover, for the input')
        self.assertIn(f'/render_score{gen.pk}_', gen.rendered_parts_score.name)
        self.assertNotEqual(gen.parts_score.name, gen.rendered_parts_score.name)

    def test_a_new_output_format_stales_the_output_never_the_score_of_the_render(self):
        """2026-10-26, Fabien : « je ne vois pas la logique d'avoir la partition complète après la
        sortie ». A BRANCH of the render : the output may be redone, its score stays."""
        from wama.composer.function_specs import PIPELINE
        gen = self._run(extract_rendered_parts=True)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['rendered_parts'], gen.error_message)
        self.assertEqual(['render'], list(PIPELINE.spec('rendered_parts').depends_on))
        current = gen.output_format
        other = next(v for v in ('mp3', 'flac', 'wav', 'ogg') if v != current)
        ComposerGeneration.objects.filter(pk=gen.pk).update(output_format=other)
        gen = ComposerGeneration.objects.get(pk=gen.pk)
        stale = PIPELINE.refresh(gen)
        self.assertIn('output', stale, 'the output follows its format')
        self.assertNotIn('rendered_parts', stale, 'the score of the render does not depend on it')

    def test_a_sound_effect_has_neither_score_even_asked(self):
        """2026-11-05, Fabien : under the ambiance model, the music settings showed — and
        « Partition de sortie » had NO condition : a sound effect would have been transcribed into
        instrument parts. What a process requires from the model is a DECLARATION (`needs`), judged
        on the catalogue line : AudioGen makes no music and takes no cover."""
        gen = ComposerGeneration.objects.create(user=self.user, prompt='rain on a roof', model=SFX_MODEL,
                                                status='RUNNING', extract_parts=True,
                                                extract_rendered_parts=True, melody_reference=self._cover())
        gen = self._run(gen)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual((False, False), ('parts' in self._states(gen), 'rendered_parts' in self._states(gen)))
        self.assertEqual([], _Transcriber.calls)

    def test_a_failed_transcription_fails_its_line_and_releases_the_model(self):
        _Transcriber.error = RuntimeError('no beat decoded')
        gen = self._run(extract_parts=True, melody_reference=self._cover())
        self.assertEqual(JOB_FAILURE, self._states(gen)['parts'])
        self.assertEqual(JOB_SUCCESS, self._states(gen)['output'], 'the song itself is kept')
        self.assertEqual(1, _Transcriber.unloaded)
        self.assertFalse(gen.parts_score)


class StemSeparationTest(_InputProcessCase):
    """The optional process `separate` (2026-11-12, Fabien : « découper l'audio en stems, que ça
    devienne un lot contenant les stems séparés ») : the INPUT audio → one stem per source, each
    stem a card (`common/utils/derived_cards.py`). Since 2026-11-23 (Fabien, 19/11 : « un morceau
    seul n'est plus mis d'office dans un lot ; ses pistes s'affichent sous la card source ») the
    stems of a card standing alone live in THEIR OWN lot, the source staying a single card."""

    def _stems(self, gen):
        return {c.derived_role: c for c in ComposerGeneration.objects.filter(derived_from=gen)}

    def _separator_reads_a_list(self, reads: bool):
        from wama.model_manager.models import AIModel
        AIModel.objects.update_or_create(model_key=SEPARATOR, defaults={
            'name': SEPARATOR, 'source': 'demucs',
            'capabilities': {'task': 'audio-source-separation', 'stems_by_query': reads}})

    def test_a_query_separator_receives_the_stems_typed_in_french(self):
        """2026-11-13, SAM Audio : un modèle PAR REQUÊTE (`stems_by_query`) reçoit les pistes que la
        card nomme — les libellés français du vocabulaire commun deviennent ses clés, un nom inconnu
        passe tel quel."""
        self._separator_reads_a_list(True)
        gen = self._run(separate_stems=True, melody_reference=self._cover(),
                        separation_stems='Voix, Cordes ; theremin')
        self.assertEqual(JOB_SUCCESS, self._states(gen)['separate'], gen.error_message)
        self.assertEqual(['vocals', 'string ensemble', 'theremin'], _Separator.calls[0]['stems'])

    def test_a_fixed_stem_separator_ignores_the_list(self):
        """Contre-épreuve : un modèle à pistes fixes (Demucs) rend les siennes — la liste saisie ne
        lui est pas passée."""
        self._separator_reads_a_list(False)
        self._run(separate_stems=True, melody_reference=self._cover(), separation_stems='Voix')
        self.assertIsNone(_Separator.calls[0]['stems'])

    def test_the_stems_of_a_card_alone_are_a_lot_of_their_own(self):
        from django.conf import settings
        from wama.common.utils.batch_common import batch_of
        cover = self._cover()
        gen = self._run(separate_stems=True, extract_parts=True, melody_reference=cover)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['separate'], gen.error_message)
        self.assertEqual(str(Path(settings.MEDIA_ROOT) / cover), _Separator.calls[0]['audio_path'])
        self.assertEqual((1, 1), (_Separator.built, _Separator.unloaded), 'released at once')
        stems = self._stems(gen)
        self.assertEqual({'vocals', 'drums'}, set(stems))
        lot = batch_of(stems['vocals'])
        self.assertEqual((2, 2), (lot.items.count(), lot.total), 'the two stems, and they alone')
        home = batch_of(gen)
        self.assertTrue(home is None or (home.pk != lot.pk and home.total == 1),
                        'the source stays a card alone')
        names = {link.generation_id: link.output_filename for link in lot.items.all()}
        self.assertEqual(len(names), len(set(names.values())), 'each line named after its own input')
        for role, card in stems.items():
            with self.subTest(role=role):
                self.assertEqual(lot.pk, batch_of(card).pk)
                self.assertTrue((Path(self.tmp) / card.melody_reference.name).is_file())
                self.assertIn('/composer/input/', card.melody_reference.name, 'an INPUT of its card')
                self.assertIn(f'_{role}_', card.melody_reference.name)
                self.assertIn(f'_{role}_', names[card.pk], 'its line is named after its stem')
                self.assertEqual(('PENDING', False, True, ''),
                                 (card.status, card.separate_stems, card.extract_parts, card.source_url),
                                 "its own settings from the source's, not launched, not split again")
                self.assertFalse(card.parts_score, "never the source's results")
        index = json.loads((Path(self.tmp) / gen.stems_index.name).read_text(encoding='utf-8'))
        self.assertEqual((SEPARATOR, {stems['vocals'].pk, stems['drums'].pk}),
                         (index['model'], {s['card'] for s in index['stems']}))
        self.assertEqual(SEPARATOR, process_runs.line(gen, 'separate').model_key)

    def test_a_version_points_its_stems_without_copying_them_and_gives_them_back(self):
        """2026-12-04: the stems are the inputs of other cards, the output of this one is their index. The
        next separation would have erased those of a kept version (`revisions.link_files`)."""
        from wama.common.services import revisions
        from wama.composer.tasks import stem_paths
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        first = stem_paths(gen)
        self.assertEqual(2, len(first))
        kept = revisions.keep_version('composer', gen).number
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING')
        gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='separate')
        second = stem_paths(gen)
        self.assertFalse(set(first) & set(second))
        on_disk = lambda paths: [(Path(self.tmp) / rel).is_file() for rel in paths]
        self.assertEqual([True, True], on_disk(first), 'the stems of the version left with the relaunch')
        self.assertEqual(sorted(first), sorted(stem_paths(revisions.item_at('composer', gen, kept))))

        revisions.restore_version('composer', gen, kept)
        gen = ComposerGeneration.objects.get(pk=gen.pk)
        self.assertEqual(sorted(first), sorted(stem_paths(gen)))
        self.assertEqual(sorted(first), sorted(c.melody_reference.name for c in self._stems(gen).values()))
        self.assertEqual([False, False], on_disk(second), 'nothing names them any more')
        revisions.delete_version('composer', gen, kept)
        self.assertEqual([True, True], on_disk(first), 'the cards still play them')

    def _real_audio(self, gen):
        """The cover and its two stems as REAL signals (the stub separator writes stand-ins) : the
        cover is voice + drums, stereo ; each stem is its part alone."""
        import numpy as np
        import soundfile as sf
        rate = 22050
        t = np.arange(rate) / rate
        voice = 0.3 * np.sin(2 * np.pi * 440 * t)
        drums = 0.3 * np.sign(np.sin(2 * np.pi * 3 * t))
        sf.write(str(Path(self.tmp) / gen.melody_reference.name), np.stack([voice + drums] * 2, axis=1), rate,
                 format='WAV')
        index = json.loads((Path(self.tmp) / gen.stems_index.name).read_text(encoding='utf-8'))
        for s in index['stems']:
            sf.write(str(Path(self.tmp) / s['path']), {'vocals': voice, 'drums': drums}[s['stem']], rate,
                     format='WAV')
        return voice, rate

    def test_a_remix_without_the_drums_is_the_original_minus_the_drums(self):
        """2026-11-16, Fabien : « refusionner en retirant seulement une piste, la batterie » — and
        without degrading what is kept : the ORIGINAL minus the removed stem
        (`common/utils/stem_mix.py`), here exactly the voice. The result is the OUTPUT of the step
        on its card (2026-11-17, Fabien : « si la card originale porte la refusion en sortie de
        sous-process, pourquoi générer une nouvelle card ? ») — no card added to the lot, no copy."""
        import numpy as np
        import soundfile as sf
        from wama.common.utils.stem_mix import mix
        from wama.common.services import card_activity
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        voice, rate = self._real_audio(gen)
        # The drums leave the remix by turning their CARD off (2026-12-01, « une refusion ne prend
        # que les cards actives ») — which WRITES « Pistes à retirer » (2026-12-02, one fact).
        card_activity.set_active(self._stems(gen)['drums'], False)
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING', remix_stems=True)
        gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
        self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], gen.error_message)
        out, out_rate = sf.read(str(Path(self.tmp) / gen.remix_audio.name), always_2d=True)
        self.assertEqual((44100, 2), (out_rate, out.shape[1]), 'stereo, at the rate of the mix')
        heard = out[:, 0][::2]
        n = min(len(heard), len(voice))
        self.assertLess(float(np.abs(heard[200:n - 200] - voice[200:n - 200]).max()), 0.02,
                        'the voice alone (away from the edges the resampling rings on)')
        self.assertEqual({'vocals', 'drums'}, set(self._stems(gen)),
                         'the stems are kept, and no card is added for the remix')
        self.assertIn('/composer/output/', gen.remix_audio.name, 'an OUTPUT of the card')
        # 2026-11-19, Fabien : a remix that removes nothing and levels nothing would write a COPY
        # of the original — refused, saying so, like a selection of every stem ; the remix done
        # before stays.
        kept = gen.remix_audio.name
        card_activity.set_active(self._stems(gen)['drums'], True)
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING', remix_levels=None)
        gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
        self.assertNotEqual(JOB_SUCCESS, self._states(gen)['remix'])
        self.assertIn("rendrait le morceau d'origine", process_runs.line(gen, 'remix').error_message,
                      'said on the line of the step')
        self.assertEqual(kept, ComposerGeneration.objects.get(pk=gen.pk).remix_audio.name)
        # It is READ in the viewer : the tab of its step (`preview_utils._process_faces`, derived
        # from `ProcessSpec.outputs`), serving the remix — never measured on a real card before.
        from django.urls import reverse
        self.client.force_login(self.user)
        preview = reverse('common:unified_preview', args=['composer', gen.pk])
        self.assertIn('remix', [f['key'] for f in self.client.get(preview).json()['sides']['faces']])
        face = self.client.get(preview, {'side': 'remix'}).json()
        self.assertTrue(face['url'].split('?')[0].endswith(gen.remix_audio.name), face)
        # Every gain at 1 : the original itself, nothing re-synthesised.
        stems = {'vocals': str(Path(self.tmp) / self._stems(gen)['vocals'].melody_reference.name)}
        same, _ = mix(str(Path(self.tmp) / gen.melody_reference.name), stems, {'vocals': 1.0}, rate)
        original, _ = sf.read(str(Path(self.tmp) / gen.melody_reference.name), always_2d=True)
        self.assertLess(float(np.abs(same.T - original).max()), 1e-6)

    def test_separating_then_remixing_without_a_stem_is_one_launch(self):
        """2026-12-02 (Fabien : « on rétablit le studio mais parfaitement aligné ») : what the
        retirement of « Pistes à retirer » had taken from the Studio, the add tool and the lots —
        the setting given at the card's BIRTH, before any stem card exists, and ONE launch that
        separates then remixes without that stem. The stem cards are born showing it."""
        import numpy as np
        from wama.common.services import card_activity
        mixed = []

        def fake_mix(original, stems, gains, **_):
            mixed.append(dict(gains))
            return np.zeros((2, 64)), 44100

        with mock.patch('wama.common.utils.stem_mix.mix', side_effect=fake_mix):
            gen = self._run(separate_stems=True, remix_stems=True, remix_without='batterie',
                            melody_reference=self._cover())
        states = self._states(gen)
        self.assertEqual((JOB_SUCCESS, JOB_SUCCESS), (states['separate'], states['remix']),
                         gen.error_message)
        self.assertEqual([{'vocals': 1.0, 'drums': 0.0}], mixed, 'the stem named ahead is left aside')
        self.assertTrue(ComposerGeneration.objects.get(pk=gen.pk).remix_audio)
        self.assertEqual({'vocals': True, 'drums': False},
                         {role: card_activity.is_active(card) for role, card in self._stems(gen).items()})

    def test_chosen_stems_are_remixed_from_a_right_click_on_them(self):
        """2026-11-16, Fabien : « sélection multiple des pistes à refusionner et le clic droit ». The
        common route (`api_process_on_selection`) reads what the step DECLARES it takes from a
        selection (`ProcessSpec.from_selection`) for THIS launch alone, then the ▶ of the step on the
        ORIGIN card. Decision of 2026-12-24 (« Ok pour le Composer ») : a selection is no activation —
        « Pistes à retirer », the levels of the mix and the state of the stem cards stay as they were
        (they were written, and the stems left out showed turned off). The box of the step alone ticks.
        Refused, and said : cards from two songs, a card that is no stem, every stem chosen, and
        a step that does not start from a selection."""
        from django.urls import reverse
        from wama.common.utils import process_views
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        # Levels of an earlier live mix : the chosen stems stay AS THEY ARE, they no longer apply.
        ComposerGeneration.objects.filter(pk=gen.pk).update(remix_levels={'vocals': '0.5'})
        stems = self._stems(gen)
        self.client.force_login(self.user)
        url = lambda process: reverse('common:api_process_on_selection', args=['composer', process])
        started, kept, taken = [], [], []
        with mock.patch.object(process_views, 'start_one_process',
                               side_effect=lambda model, pk, process, **kw: started.append((pk, process))
                               or kept.append(kw.get('keep_upstreams'))
                               or taken.append(kw.get('launch_settings'))
                               or (ComposerGeneration.objects.get(pk=pk), mock.Mock(id='t1'), None)):
            res = self.client.post(url('remix'), {'ids': [stems['vocals'].pk]})
            self.assertEqual(200, res.status_code, res.content)
            self.assertEqual([(gen.pk, 'remix')], started, 'the step of the ORIGIN card')
            self.assertEqual([True], kept, 'the chosen cards are taken as they are (2026-12-24)')
            gen.refresh_from_db()
            from wama.common.services import card_activity
            self.assertEqual((True, '', {'vocals': '0.5'}),
                             (gen.remix_stems, gen.remix_without, gen.remix_levels))
            self.assertEqual([{'remix_without': 'Batterie', 'remix_levels': None}], taken)
            self.assertEqual({'vocals': True, 'drums': True},
                             {role: card_activity.is_active(ComposerGeneration.objects.get(pk=c.pk))
                              for role, c in stems.items()})
            refused = {
                'all stems': self.client.post(url('remix'), {'ids': [c.pk for c in stems.values()]}),
                'not derived': self.client.post(url('remix'), {'ids': [gen.pk]}),
                'not from a selection': self.client.post(url('separate'), {'ids': [stems['drums'].pk]}),
            }
            self.assertEqual(1, len(started), 'nothing started when refused')
        for case, res in refused.items():
            with self.subTest(case=case):
                self.assertEqual(400, res.status_code)
                self.assertTrue(res.json()['error'])
        self.assertIn("morceau d'origine", refused['all stems'].json()['error'])
        with self.assertRaisesRegex(ValueError, 'Pas une piste'):
            tasks.remix_from_selection(gen, ['vocals', 'remix'])
        # The right click offers it : the queue declares the step, with its route.
        from wama.common.templatetags.wama_actions import _selection_processes
        offered = json.loads(_selection_processes('composer'))
        self.assertEqual([('remix', url('remix'))], [(p['key'], p['url']) for p in offered])

    def test_the_choice_of_stems_holds_for_its_render_alone(self):
        """2026-12-24 (Fabien, « Ok pour le Composer ») : the remix of CHOSEN stems renders them as
        they are, whatever the card sets, and the line of the step says what it took ; the card stays up
        to date with ITS settings, no stem card is turned off. The ▶ of the step replays the same
        choice while the card asks for nothing (its output would be lost for a refusal) ; as soon as
        the card asks for something, the card decides."""
        import numpy as np
        from django.urls import reverse
        from wama.common.services import card_activity
        from wama.common.services.process_pipeline import LAUNCH_KEY, pipeline_of
        from wama.common.utils.process_control import begin_processing
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        stems = self._stems(gen)
        self.client.force_login(self.user)
        mixed = []

        def fake_mix(original, files, gains, **_):
            mixed.append(dict(gains))
            return np.zeros((2, 64)), 44100

        def replay():
            begin_processing(ComposerGeneration, gen.pk, user=self.user, process='remix')
            return self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')

        with mock.patch('wama.common.utils.stem_mix.mix', side_effect=fake_mix):
            with mock.patch.object(tasks.compose_task, 'apply_async',
                                   return_value=mock.Mock(id='composer-task-test')):
                res = self.client.post(reverse('common:api_process_on_selection', args=['composer', 'remix']),
                                       {'ids': [stems['vocals'].pk]})
            self.assertEqual(200, res.status_code, res.content)
            gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
            self.assertEqual({'vocals': 1.0, 'drums': 0.0}, mixed[-1], gen.error_message)
            line = process_runs.line(gen, 'remix')
            self.assertEqual({'remix_without': 'Batterie', 'remix_levels': None},
                             line.output_summary[LAUNCH_KEY])
            self.assertEqual('Refusion sans Batterie', line.output_summary['label'])
            self.assertEqual('', gen.remix_without)
            self.assertEqual({True}, {card_activity.is_active(c) for c in self._stems(gen).values()})
            pipeline_of(gen).refresh(gen)
            self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], 'up to date with the card')

            for turn in range(2):
                gen = replay()
                self.assertEqual({'vocals': 1.0, 'drums': 0.0}, mixed[-1], 'the same render, again')
                self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], gen.error_message)
            card_activity.set_active(self._stems(gen)['vocals'], False)
            gen = replay()
        self.assertEqual({'vocals': 0.0, 'drums': 1.0}, mixed[-1], 'the card asks : it decides')
        self.assertNotIn(LAUNCH_KEY, process_runs.line(gen, 'remix').output_summary)

    def test_remixing_chosen_stems_never_separates_again(self):
        """2026-12-24, card #1632 (Fabien : « si je demande une refusion de 2 pistes déjà séparées,
        ce n'est pas pour relancer la séparation ») : the ⚙ of the lot had written another
        separator, so the separation was STALE ; the right click on two stems replayed it (7 min 36,
        another model, other stems) and the remix failed on a stem that no longer existed. Started
        from chosen cards, the step takes them AS THEY ARE and the console says so ; the ▶ of the
        step on the band, with no selection, still replays the stale separation first.
        ANOTHER separator is named (same day, rule (a) of `ROUTE §10.6`) : naming the very model
        « auto » had drawn no longer stales the step, so it would leave nothing to keep."""
        import numpy as np
        from django.urls import reverse
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        stems, separated = self._stems(gen), len(_Separator.calls)
        self.assertNotEqual(SEPARATOR, gen.separation_model, 'separated under « auto »')
        self.assertEqual(SEPARATOR, process_runs.line(gen, 'separate').model_key)
        ComposerGeneration.objects.filter(pk=gen.pk).update(separation_model=OTHER_SEPARATOR)
        self.client.force_login(self.user)
        said = []
        with mock.patch.object(tasks.compose_task, 'apply_async',
                               return_value=mock.Mock(id='composer-task-test')):
            res = self.client.post(reverse('common:api_process_on_selection', args=['composer', 'remix']),
                                   {'ids': [stems['vocals'].pk]})
        self.assertEqual(200, res.status_code, res.content)
        with mock.patch('wama.common.utils.stem_mix.mix',
                        side_effect=lambda *a, **kw: (np.zeros((2, 64)), 44100)), \
                mock.patch('wama.common.utils.console_utils.push_console_line',
                           side_effect=lambda user_id, line, **kw: said.append(line)):
            gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
        self.assertEqual(separated, len(_Separator.calls), 'the chosen stems are taken as they are')
        self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], gen.error_message)
        self.assertTrue(any('NON relancée' in line and 'Séparation des pistes' in line for line in said),
                        said)
        # Decision of the same evening (« il faut la tenir à jour ») : rendered on the separation
        # the user KEPT, the remix stays up to date at the next reading of the card — the
        # separation still stale, the line of the remix saying which run of it was taken.
        from wama.common.models import JOB_STALE
        from wama.common.services.process_pipeline import KEPT_KEY, pipeline_of
        self.assertEqual(['separate'], list(process_runs.line(gen, 'remix').output_summary[KEPT_KEY]))
        pipeline_of(gen).refresh(gen)
        states = self._states(gen)
        self.assertEqual((JOB_STALE, JOB_SUCCESS), (states['separate'], states['remix']))
        # Any other launch forgets it : the ▶ of the step replays the stale separation first.
        from wama.common.utils.process_control import begin_processing
        begin_processing(ComposerGeneration, gen.pk, user=self.user, process='remix')
        with mock.patch('wama.common.utils.stem_mix.mix',
                        side_effect=lambda *a, **kw: (np.zeros((2, 64)), 44100)):
            self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
        self.assertEqual(separated + 1, len(_Separator.calls))

    def test_the_remix_takes_the_stems_left_in_at_their_levels(self):
        """« Pistes à retirer » is THE fact (2026-12-02 : the turned-off card of a stem writes it) :
        a stem it names is out, whatever its level ; the others at their level (0 is a level) ; a
        name no stem carries is refused, never silently ignored."""
        from wama.composer.tasks import remix_gains
        stems = {'vocals': 'v.wav', 'drums': 'd.wav'}
        self.assertEqual({'vocals': 1.0, 'drums': 1.0}, remix_gains(stems), 'nothing removed')
        self.assertEqual({'vocals': 1.0, 'drums': 0.0}, remix_gains(stems, 'batterie', {'drums': '1.5'}))
        with self.assertRaisesRegex(RuntimeError, 'Piano'):
            remix_gains(stems, 'Piano')
        # A name designates the stem whose KEY or LABEL it equals, whatever the case — the rule
        # that tells each stem card's state (`derived_cards.names_part`), read with the same
        # splitting (`part_names`). Through the whole vocabulary, a label two keys share (« Voix » :
        # `vocals`, `voice`) came back as the first, and the stem `voice` was refused.
        self.assertEqual({'voice': 0.0, 'drums': 0.0},
                         remix_gains({'voice': 'v.wav', 'drums': 'd.wav'}, 'Voix;\nDRUMS'))
        # The LEVELS of the live mix (2026-11-17) : a gain per stem, written as text ; a stem the
        # separation no longer gives is nothing to set.
        self.assertEqual({'vocals': 0.5, 'drums': 1.25},
                         remix_gains(stems, '', {'vocals': '0,5', 'drums': '1.25', 'piano': '2'}))
        self.assertEqual({'vocals': 0.0, 'drums': 1.0}, remix_gains(stems, '', {'vocals': '0'}),
                         'a level 0 is a level')
        for unreadable in ('beaucoup', '9', '-1'):
            with self.subTest(level=unreadable), self.assertRaisesRegex(RuntimeError, 'Voix'):
                remix_gains(stems, '', {'vocals': unreadable})
        # The BOUND of a level (2026-11-17) is the one `remix_levels` declares, read by the remix
        # and served to the slider of the page : at the bound accepted, above it said.
        from wama.common.utils.param_schema import schema_for_app
        from wama.composer.tasks import level_bounds
        low, high = level_bounds()
        served = next(p for p in schema_for_app('composer') if p['name'] == 'remix_levels')
        self.assertEqual((low, high), (served['min'], served['max']))
        self.assertEqual({'vocals': high, 'drums': 1.0}, remix_gains(stems, '', {'vocals': str(high)}))
        with self.assertRaisesRegex(RuntimeError, 'Voix'):
            remix_gains(stems, '', {'vocals': str(high + 0.5)})

    def test_under_a_cut_the_stems_say_what_they_hold_and_the_remix_follows_a_cut_changed_since(self):
        """2026-12-31 : the stems of a cut piece hold its kept parts end to end. The page is told which (`laid`) and what the
        axis skips (`cut`) ; a cut changed SINCE the separation puts each stem back at its place in the remix — where the
        stems hold nothing, nothing is taken out, and it is said."""
        import numpy as np
        import soundfile as sf
        from django.urls import reverse
        from wama.common.surfaces import surface
        from wama.common.utils import media_marks
        hidden, before = [[0.25, 0.5]], len(_Separator.calls)
        def card_cut(card, port, rank=0):
            return {'rel': card.melody_reference.name, 'hidden': hidden} if card.derived_from_id is None else {}
        def page(card):
            return surface('composer', 'score').context_of(ComposerGeneration.objects.get(pk=card.pk))['stems']
        rate, t = 22050, np.arange(22050) / 22050
        voice, drums = 0.3 * np.sin(2 * np.pi * 440 * t), np.where(t < 0.5, 0.1, 0.4)   # a level per half : a shift is heard
        cover = self._cover()
        sf.write(str(Path(self.tmp) / cover), np.stack([voice + drums] * 2, axis=1), rate, format='WAV')
        with mock.patch.object(media_marks, 'card_cut', side_effect=card_cut):
            gen = self._run(separate_stems=True, melody_reference=cover)
            self.assertEqual('SUCCESS', gen.status, gen.error_message)
            held = np.concatenate([np.arange(0, rate // 4), np.arange(rate // 2, rate)])
            index = json.loads((Path(self.tmp) / gen.stems_index.name).read_text(encoding='utf-8'))
            self.assertEqual([[0.0, 0.25], [0.5, 1.0]], index['kept'])
            for s in index['stems']:
                sf.write(str(Path(self.tmp) / s['path']), {'vocals': voice, 'drums': drums}[s['stem']][held], rate, format='WAV')
            said = page(gen)
            self.assertEqual(({'hidden': hidden}, ''), (said['cut'], said['note']))
            self.assertEqual([index['kept']] * 2, [track['laid'] for track in said['tracks']])

            def remixed():
                # From the chosen stem : the stems are taken AS THEY ARE, the separation is not played again.
                self.client.force_login(self.user)
                with mock.patch.object(tasks.compose_task, 'apply_async', return_value=mock.Mock(id='composer-task-test')):
                    res = self.client.post(reverse('common:api_process_on_selection', args=['composer', 'remix']),
                                           {'ids': [self._stems(gen)['vocals'].pk]})
                self.assertEqual(200, res.status_code, res.content)
                made = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
                self.assertEqual(1, len(_Separator.calls) - before)
                self.assertEqual(JOB_SUCCESS, self._states(made)['remix'], process_runs.line(made, 'remix').error_message)
                return sf.read(str(Path(self.tmp) / made.remix_audio.name), always_2d=True)[0][:, 0]

            def level(out, start, end):
                return float(np.mean(out[int((start + 0.02) * 44100):int((end - 0.02) * 44100)]))
            out = remixed()
            self.assertAlmostEqual(0.75, len(out) / 44100, places=2)
            self.assertLess(max(abs(level(out, 0, 0.25)), abs(level(out, 0.25, 0.75))), 0.01, 'the drums out, everywhere')
            hidden = [[0.0, 0.1], [0.25, 0.5]]                   # tighter : every kept moment is held
            self.assertEqual('', page(gen)['note'])
            out = remixed()
            self.assertAlmostEqual(0.65, len(out) / 44100, places=2)
            self.assertLess(max(abs(level(out, 0, 0.15)), abs(level(out, 0.15, 0.65))), 0.01)
            hidden = []                                          # the whole piece again
            said = page(gen)
            self.assertNotIn('cut', said)
            self.assertIn('Relancer la séparation', said['note'])
            out = remixed()
            self.assertAlmostEqual(1.0, len(out) / 44100, places=2)
            self.assertLess(max(abs(level(out, 0, 0.25)), abs(level(out, 0.5, 1.0))), 0.01)
            self.assertAlmostEqual(0.1, level(out, 0.25, 0.5), delta=0.01, msg='held by no stem : nothing taken out')

    def test_the_page_mixes_what_the_remix_renders(self):
        """2026-11-17, Fabien : « le mixage temps réel va dans la page d'édition, la card porte les
        process ». The page reads the original and its stems with the gain the remix would give
        them (`stem_tracks`, the context of the composer surface) and writes the levels the remix
        reads (`remix_levels` ; a stem leaves by turning its card off) : what is rendered is what
        was heard — here the
        voice plus HALF the drums. A card that only has its stems opens the page."""
        import numpy as np
        import soundfile as sf
        from wama.common.surfaces import surface
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        voice, rate = self._real_audio(gen)
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING', remix_stems=True,
                                                            remix_levels={'drums': '0.5'})
        gen = ComposerGeneration.objects.get(pk=gen.pk)
        page = surface('composer', 'score')
        self.assertEqual((True, ''), page.can_open(gen), 'its stems open the page, no score needed')
        tracks = page.context_of(gen)['stems']
        self.assertEqual({'vocals': 1.0, 'drums': 0.5}, {t['key']: t['gain'] for t in tracks['tracks']})
        # Its drums CARD turned off (2026-12-01, `card_activity`) : the page gets the drums with
        # THEIR level and `active` false — never a gain 0, that the mixer would write as removed.
        from wama.common.services import card_activity
        drums = ComposerGeneration.objects.get(derived_from=gen, derived_role='drums')
        card_activity.set_active(drums, False)
        fresh = ComposerGeneration.objects.get(pk=gen.pk)       # the setting the gesture wrote
        off = {t['key']: (t['gain'], t['active']) for t in page.context_of(fresh)['stems']['tracks']}
        self.assertEqual({'vocals': (1.0, True), 'drums': (0.5, False)}, off)
        card_activity.set_active(drums, True)
        self.assertTrue(tracks['original'].endswith(gen.melody_reference.name.rsplit('/', 1)[-1]))
        # The PLAYER of the original plays its playback copy once it has one (2026-11-18, Fabien :
        # AAC copy of every MP3 — a MP3 seeks 8 to 771 ms off) ; the exact mix still decodes it.
        self.assertEqual(tracks['original'], tracks['playback'], 'no copy yet : the original')
        from wama.common.utils.video_compat import playback_copy_rel
        copy = Path(self.tmp) / playback_copy_rel(gen.melody_reference.name)
        copy.parent.mkdir(parents=True, exist_ok=True)
        copy.write_bytes(b'm4a')
        played = page.context_of(gen)['stems']
        self.assertTrue(played['playback'].endswith(copy.name), played['playback'])
        self.assertNotEqual(played['playback'], played['original'])
        self.assertEqual({'remix_levels'}, set(page.page_settings()))
        # The SAME mixer in the tab of the separation, in the viewer (2026-11-19, Fabien : « pas
        # d'objection pour ouvrir la preview en écriture là où c'est justifié » — `BrickSlot.face`) :
        # the tab names the brick of the page and its data route ; that route, read for a tab
        # (`only=face`), serves the stems, the settings and the routes of the gestures of the page.
        from django.urls import reverse
        self.client.force_login(self.user)
        preview = reverse('common:unified_preview', args=['composer', gen.pk])
        bricks = self.client.get(preview, {'side': 'separate'}).json().get('bricks') or {}
        self.assertEqual(['stem_mixer'], [slot['brick'] for slot in bricks.get('slots', [])], bricks)
        self.assertEqual('audio', bricks['role'], 'the transport plays what the mixer makes heard')
        served = self.client.get(bricks['data_url'], {'only': 'face'}).json()
        self.assertEqual({'vocals', 'drums'}, {t['key'] for t in served['context']['stems']['tracks']})
        self.assertEqual({'remix_levels'}, {p['name'] for p in served['settings']['schema']})
        gestures = served['config']
        self.assertEqual((True, True), (bool(gestures['settings_url']), gestures['can_edit']), gestures)
        self.assertIn(gestures['process_slot'], gestures['process_url'])
        self.assertNotIn('value', served, 'a tab never reads the edited value')
        gen = self._run(gen, process='remix')
        self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], gen.error_message)
        out, _rate = sf.read(str(Path(self.tmp) / gen.remix_audio.name), always_2d=True)
        drums = 0.3 * np.sign(np.sin(2 * np.pi * 3 * np.arange(rate) / rate))
        heard, wanted = out[:, 0][::2], voice + 0.5 * drums
        n = min(len(heard), len(wanted))
        # Away from the edges, and from the steps of the square wave the resampling rings on.
        steady = np.abs(np.diff(np.concatenate([[0], drums]))) == 0
        steady[:200] = steady[n - 200:] = False
        self.assertLess(float(np.abs(heard[:n] - wanted[:n])[steady[:n]].max()), 0.02)
        self.assertNotIn('remix', self._stems(gen), 'the remix is the output of the card, no card')
        # A card without stems : the context says so, the page needs its score.
        plain = self._run(melody_reference=self._cover())
        self.assertIsNone(page.context_of(plain)['stems'])

    def test_a_stem_card_offers_neither_separation_nor_remix(self):
        """2026-11-17, Fabien : « une card de piste séparée propose encore la séparation et la
        fusion alors qu'elle n'a plus qu'une piste […] on retire les réglages qui sont impossibles
        pour elle et aussi le mixeur dans l'éditeur ou un message plus approprié ». On a stem card,
        both steps are excluded by the ELEMENT : their settings leave its ⚙ and the lot does not
        write them (`inapplicable_settings`), its page says where the mix happens (`excluded`,
        `origin`). Counter-proofs : the origin keeps them, its partitions stay on the stem ; a card
        not separated yet keeps the remix — « separate, then remix » in one launch."""
        from wama.common.services.process_pipeline import inapplicable_settings
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        drums = self._stems(gen)['drums']
        idle = inapplicable_settings(drums)
        self.assertTrue({'separate_stems', 'separation_model', 'remix_stems', 'remix_without',
                         'remix_levels'} <= set(idle), idle)
        self.assertNotIn('extract_parts', idle, 'the partition of a stem stays')
        self.assertNotIn('melody_reference', idle, 'what another step reads stays')
        self.assertEqual((), inapplicable_settings(gen), 'the origin keeps everything')
        from wama.composer.function_specs import PIPELINE
        fresh = self._run(melody_reference=self._cover())
        remix = PIPELINE.spec('remix')
        self.assertEqual((True, False), (PIPELINE.applies(remix, fresh), PIPELINE.applies(remix, drums)),
                         'not separated yet : the remix can be asked with the separation')
        # … and WHAT it leaves aside, in the same launch : played by
        # `test_separating_then_remixing_without_a_stem_is_one_launch`.
        self.client.force_login(self.user)
        config = self.client.get(f'/common/surface/composer/score/{drums.pk}/').context['config']
        self.assertEqual({'separate', 'remix'}, set(config['excluded']) & {'separate', 'remix'})
        self.assertEqual((gen.pk, 'drums'), (config['origin']['id'], config['origin']['role']))
        origin = self.client.get(f'/common/surface/composer/score/{gen.pk}/').context['config']
        self.assertEqual(({}, False), (origin['origin'], 'remix' in origin['excluded']))

    def test_the_cover_takes_the_input_audio_or_the_remix(self):
        """2026-11-18, Fabien : « le cover peut se faire à partir de l'audio d'entrée ou de la
        refusion » ; « si on utilise l'audio d'entrée ou un stem en particulier la refusion n'est
        pas imposée […] la refusion n'est à proposer que sur la card qui permet la refusion ». The
        render and the reduced score read the remix only when `cover_from_remix` is checked
        (`upstream_switch`, audio only) — the remix is then imposed ; on a stem card the setting
        has no object ; checked without stems, the render is starved, never on the input."""
        from wama.common.services.process_pipeline import inapplicable_settings
        from wama.composer.function_specs import PIPELINE
        from wama.composer.tasks import cover_audio
        from wama.common.services import card_activity
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        self._real_audio(gen)
        card_activity.set_active(self._stems(gen)['drums'], False)
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING', remix_stems=True)
        gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
        remix, render = PIPELINE.spec('remix'), PIPELINE.spec('render')
        name = lambda path: path.replace('\\', '/').rsplit('/', 1)[-1]  # noqa: E731
        self.assertEqual(name(gen.melody_reference.name), name(cover_audio(gen, 'render')))
        self.assertIsNone(PIPELINE.imposing_step(remix, gen), 'the input audio imposes nothing')
        gen.cover_from_remix = True
        for process in ('render', 'extract_score'):
            self.assertEqual(name(gen.remix_audio.name), name(cover_audio(gen, process)), process)
        self.assertIn(PIPELINE.imposing_step(remix, gen).key, {'render', 'extract_score'})
        self.assertIn('prompt', {p.data_type for p in PIPELINE._ports(render)[0]})
        self.assertIn('extract_score', PIPELINE.read_upstreams(render, gen),
                      'only its audio is routed : the score is still read')
        drums = self._stems(gen)['drums']
        self.assertFalse(drums.cover_from_remix, 'a stem card does not inherit it')
        self.assertIn('cover_from_remix', inapplicable_settings(drums))
        self.assertNotIn('cover_from_remix', inapplicable_settings(gen))
        plain = self._run(melody_reference=self._cover())
        plain.cover_from_remix = True
        self.assertTrue(PIPELINE.starved(render, plain), 'no stems : starved, never the input')
        plain.cover_from_remix = False
        self.assertFalse(PIPELINE.starved(render, plain))

    def test_a_relaunch_replaces_the_stems_never_adds_cards(self):
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        first = {role: card.pk for role, card in self._stems(gen).items()}
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING')
        gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='separate')
        self.assertEqual(JOB_SUCCESS, self._states(gen)['separate'], gen.error_message)
        self.assertEqual(2, len(_Separator.calls))
        from wama.common.utils.batch_common import batch_of
        # COUNTED, not read by role : a dict by role keeps one card per stem and would hide doubles.
        self.assertEqual(2, ComposerGeneration.objects.filter(derived_from=gen).count())
        self.assertEqual(2, batch_of(self._stems(gen)['vocals']).items.count(), 'their lot, unchanged')
        self.assertEqual(first, {role: card.pk for role, card in self._stems(gen).items()})

    def test_a_stem_card_is_not_split_again(self):
        from wama.composer.function_specs import PIPELINE
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        stem = self._stems(gen)['vocals']
        stem.separate_stems = True
        self.assertFalse(PIPELINE.spec('separate').applies(stem, None))
        self.assertTrue(PIPELINE.spec('separate').applies(gen, None))

    def test_without_the_toggle_or_a_model_nothing_is_separated(self):
        gen = self._run(melody_reference=self._cover())
        self.assertNotIn('separate', self._states(gen))
        self.installed = False
        gen = self._run(separate_stems=True, melody_reference=self._cover())
        self.assertNotIn('separate', self._states(gen))
        self.assertEqual(([], {}), (_Separator.calls, self._stems(gen)))


class AddedTrackTest(_InputProcessCase):
    """A track of one's own, ADDED to a piece (2026-12-31, agreed by Fabien on 12-29) : « original − the separated
    tracks turned off + the added ones, each at its level, at its start ». It is a card of the piece's lot, whose file is
    replaced on itself ; the separation played again leaves it alone ; without one the remix renders what it did."""

    RATE = 22050

    def setUp(self):
        super().setUp()
        self.client.force_login(self.user)

    def _tone(self, seconds=0.25, level=0.2, name='mine.wav'):
        import numpy as np
        import soundfile as sf
        from django.core.files.uploadedfile import SimpleUploadedFile
        said = io.BytesIO()
        samples = level * np.sin(2 * np.pi * 330 * np.arange(int(seconds * self.RATE)) / self.RATE)
        sf.write(said, samples, self.RATE, format='WAV')
        return SimpleUploadedFile(name, said.getvalue(), content_type='audio/wav')

    def _url(self, card):
        return f'/common/api/card/composer/{card.pk}/inputs/'

    def _add(self, gen, **tone):
        answer = self.client.post(self._url(gen), {'added_parts': self._tone(**tone)})
        self.assertEqual(200, answer.status_code, answer.content)
        return ComposerGeneration.objects.get(pk=answer.json()['changed'][0]['added'][0])

    def _piece(self, separate=True):
        gen = self._run(separate_stems=separate, melody_reference=self._cover())
        if separate:
            StemSeparationTest._real_audio(self, gen)
        else:
            import numpy as np
            import soundfile as sf
            sf.write(str(Path(self.tmp) / gen.melody_reference.name), np.zeros((self.RATE, 2)), self.RATE, format='WAV')
        return gen

    def _remixed(self, gen):
        import soundfile as sf
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING', remix_stems=True)
        gen = self._run(ComposerGeneration.objects.get(pk=gen.pk), process='remix')
        out = None
        if gen.remix_audio:
            out, _rate = sf.read(str(Path(self.tmp) / gen.remix_audio.name), always_2d=True)
        return gen, out

    def test_it_is_a_card_of_the_lot_of_the_piece_and_its_file_is_replaced_on_itself(self):
        from wama.common.utils.batch_common import batch_of
        gen = self._piece()
        track = self._add(gen)
        separated = ComposerGeneration.objects.get(derived_from=gen, derived_role='drums')
        self.assertEqual(batch_of(separated).pk, batch_of(track).pk)
        self.assertEqual(('added:1', 'Ajout 1', 'PENDING'), (track.derived_role, track.derived_label, track.status))
        ports = {p['id']: p for p in self.client.get(self._url(gen)).json()['ports']}
        self.assertEqual([track.pk], [f['rank'] for f in ports['added_parts']['files']])
        def replaceable(card):
            return [p['replaceable'] for p in self.client.get(self._url(card)).json()['ports'] if p['files']]
        self.assertEqual(([True], [False]), (replaceable(track), replaceable(separated)))
        former = Path(self.tmp) / track.melody_reference.name
        answer = self.client.post(self._url(track), {'work_audio': self._tone(name='other.wav')})
        self.assertEqual(200, answer.status_code, answer.content)
        track.refresh_from_db()
        self.assertNotEqual(former.name, Path(track.melody_reference.name).name)
        self.assertTrue(former.is_file(), 'released, never erased')

    def test_a_piece_without_separation_takes_one_too_and_the_page_mixes_it(self):
        import numpy as np
        from wama.common.surfaces import surface
        gen = self._piece(separate=False)
        page = surface('composer', 'score')
        self.assertFalse(page.can_open(gen)[0])
        track = self._add(gen)
        gen = ComposerGeneration.objects.get(pk=gen.pk)
        self.assertEqual((True, ''), page.can_open(gen))
        heard = page.context_of(gen)['stems']['tracks']
        self.assertEqual([('added:1', 'Ajout 1', 1.0, True, 0)],
                         [(t['key'], t['label'], t['gain'], t['added'], t['start']) for t in heard])
        gen, out = self._remixed(gen)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], process_runs.line(gen, 'remix').error_message)
        self.assertEqual('Refusion avec Ajout 1', process_runs.line(gen, 'remix').output_summary['label'])
        self.assertAlmostEqual(0.2, float(np.abs(out).max()), delta=0.01)
        self.assertNotIn(':', Path(gen.remix_audio.name).name)
        self.assertTrue(track.pk)

    def test_it_is_mixed_at_its_start_and_its_level_and_may_outlast_the_piece(self):
        import numpy as np
        from wama.common.services import card_activity
        gen = self._piece()
        track = self._add(gen, seconds=0.5)
        for card in ComposerGeneration.objects.filter(derived_from=gen).exclude(pk=track.pk):
            card_activity.set_active(card, False)
        answer = self.client.post(self._url(track), {'start': '0,75'})
        self.assertEqual((200, 0.75), (answer.status_code, answer.json()['start']), answer.content)
        ComposerGeneration.objects.filter(pk=gen.pk).update(remix_levels={'added:1': '0.5'})
        gen, out = self._remixed(gen)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], process_runs.line(gen, 'remix').error_message)
        self.assertAlmostEqual(1.25, len(out) / 44100, places=2)
        self.assertAlmostEqual(0.1, float(np.abs(out[int(0.8 * 44100):, 0]).max()), delta=0.01)
        # The original minus its two tracks : silence before the start (away from the edges of the square wave).
        self.assertLess(float(np.median(np.abs(out[:int(0.7 * 44100), 0]))), 0.005)

    def test_what_changes_the_mix_stales_the_remix_and_undoing_it_settles_it(self):
        from wama.common.models import JOB_STALE
        from wama.common.services import card_activity, card_history
        from wama.common.services.process_pipeline import pipeline_of
        gen = self._piece()
        track = self._add(gen)
        gen, _out = self._remixed(gen)
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='SUCCESS')

        def state():
            present = ComposerGeneration.objects.get(pk=gen.pk)
            pipeline_of(present).refresh(present)
            return self._states(present)['remix']
        self.assertEqual(JOB_SUCCESS, state())
        self.client.post(self._url(track), {'start': '3'})
        self.assertEqual(JOB_STALE, self._states(gen)['remix'], 'said by the gesture itself, before any page reads the card')
        self.assertEqual(JOB_STALE, state(), 'another start')
        card_history.step(ComposerGeneration.objects.get(pk=gen.pk), user=self.user)
        track.refresh_from_db()
        self.assertEqual((0, JOB_SUCCESS), (self.client.get(self._url(track)).json()['start'], state()))
        second = self._add(gen)
        self.assertEqual(JOB_STALE, self._states(gen)['remix'], 'one more track')
        self.client.post(self._url(gen), {'remove': f'added_parts:{second.pk}'})
        self.assertEqual(JOB_SUCCESS, state(), 'and without it, the mix is the one rendered')
        card_activity.set_active(ComposerGeneration.objects.get(pk=track.pk), False)
        self.assertEqual(JOB_STALE, state(), 'turned off')

    def test_separating_again_leaves_the_added_tracks_alone(self):
        gen = self._piece()
        track = self._add(gen)
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING')
        self._run(ComposerGeneration.objects.get(pk=gen.pk), process='separate')
        self.assertEqual({'vocals', 'drums', 'added:1'},
                         set(ComposerGeneration.objects.filter(derived_from=gen).values_list('derived_role', flat=True)))
        self.assertTrue((Path(self.tmp) / track.melody_reference.name).is_file())

    def test_removed_it_leaves_the_mix_and_its_name_is_not_given_again(self):
        gen = self._piece()
        first = self._add(gen)
        ComposerGeneration.objects.filter(pk=gen.pk).update(remix_levels={'added:1': '0.5'})
        answer = self.client.post(self._url(gen), {'remove': f'added_parts:{first.pk}'})
        self.assertEqual((200, [first.pk]), (answer.status_code, answer.json()['removed']), answer.content)
        self.assertFalse(ComposerGeneration.objects.filter(pk=first.pk).exists())
        self.assertTrue((Path(self.tmp) / first.melody_reference.name).is_file(), 'released, never erased')
        self.assertEqual('added:2', self._add(gen).derived_role, 'the level of the first one is not its own')
        gen, _out = self._remixed(gen)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['remix'], process_runs.line(gen, 'remix').error_message)

    def test_what_cannot_be_added_is_refused_and_said(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        gen = self._piece()
        stem = ComposerGeneration.objects.get(derived_from=gen, derived_role='drums')
        refused = {
            'a file that is no sound': (gen, {'added_parts': SimpleUploadedFile('note.pdf', b'%PDF-')}),
            'a start on a separated track': (stem, {'start': '2'}),
            'a start that is no number': (self._add(gen), {'start': 'bientôt'}),
            'a separated track to remove': (gen, {'remove': f'added_parts:{stem.pk}'}),
        }
        for case, (card, given) in refused.items():
            with self.subTest(case=case):
                answer = self.client.post(self._url(card), given)
                self.assertEqual(409, answer.status_code, answer.content)
                self.assertTrue(answer.json()['error'])
        self.assertEqual(3, ComposerGeneration.objects.filter(derived_from=gen).count())
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING')
        answer = self.client.post(self._url(gen), {'added_parts': self._tone()})
        self.assertEqual(409, answer.status_code)
        self.assertIn('arrêtez', answer.json()['error'])

    def test_the_assistant_adds_a_track_and_sets_its_start(self):
        from django.contrib.auth.models import Group
        from wama import tool_api
        from wama.accounts.permissions import GROUP_PREFIX
        self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}communication')[0])
        gen = self._piece()
        rel = f'users/{self.user.pk}/temp/voice.wav'
        path = Path(self.tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(self._tone().read())
        said = tool_api.change_item_files(self.user, 'composer', gen.pk, file=rel, port='added_parts')
        self.assertNotIn('error', said)
        track = ComposerGeneration.objects.get(derived_from=gen, derived_role='added:1')
        self.assertEqual(4.5, tool_api.change_item_files(self.user, 'composer', track.pk, start=4.5)['start'])
        self.assertEqual(rel, track.melody_reference.name, 'pointed at, never copied')
        said = tool_api.change_item_files(self.user, 'composer', gen.pk, port='added_parts', rank=track.pk, remove=True)
        self.assertNotIn('error', said)
        self.assertFalse(ComposerGeneration.objects.filter(pk=track.pk).exists())


class TheToggleReachesTheCardTest(TestCase):
    """« Partition complète » set on, the card must carry it (2026-10-19, #849: set on, then seen
    back off — the panel's add-to-queue posted a hand list without it, and the ⚙ route dropped
    it). The ⚙ modal and the inspector are held by the common contract
    (`tests_item_settings_contract`, every writable setting); here the creation and the panel."""

    def setUp(self):
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        self.user = get_user_model().objects.create_user('composer_parts_toggle', password='x')
        for role in (DEFAULT_APP_ACCESS.get('composer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)

    def test_the_toggle_posted_at_creation_is_on_the_new_card(self):
        from django.urls import reverse
        for posted, expected in (('true', True), ('false', False)):
            with self.subTest(posted=posted):
                response = self.client.post(reverse('composer:generate'),
                                            {'prompt': 'a song', 'model': 'musicgen-small',
                                             'duration': '5', 'extract_parts': posted,
                                             'parts_model': OTHER_TRANSCRIBER})
                self.assertEqual(200, response.status_code, response.content[:300])
                gen = ComposerGeneration.objects.get(pk=response.json()['id'])
                self.assertIs(expected, gen.extract_parts)
                self.assertEqual(OTHER_TRANSCRIBER, gen.parts_model)

    def test_the_model_setting_follows_its_process(self):
        """Its select : the catalogue models of the task the glue draws in, « auto » first ; it
        serves the two full-score processes (the input's, the render's — 2026-10-26) and stales
        them alone ; no `show_if`, which names a single toggle."""
        from wama.composer.function_specs import PIPELINE
        from wama.composer.params import PARAMS
        from wama.composer.utils.model_choice import PARTS_EXTRACTION_TASK
        (param,) = [p for p in PARAMS if p.name == 'parts_model']
        self.assertEqual(('catalog', {'task': PARTS_EXTRACTION_TASK}, True, None),
                         (param.options_source, param.options_query, param.options_auto,
                          param.show_if))
        others = [s.key for s in PIPELINE.specs if 'parts_model' in PIPELINE.watched_of(s)]
        self.assertEqual(['parts', 'rendered_parts'], others)
        self.assertEqual('auto', ComposerGeneration().parts_model)

    def test_the_panel_posts_its_whole_host_not_a_hand_list(self):
        """Every panel setting travels with the deposit because the add-to-queue reads the panel
        HOST (`WamaApp.addToQueue` `paramsHostId`), which the template renders from the schema."""
        from django.conf import settings
        from wama.composer.params import PARAMS
        root = Path(settings.BASE_DIR) / 'wama' / 'composer'
        script = (root / 'static' / 'composer' / 'js' / 'index.js').read_text(encoding='utf-8')
        template = (root / 'templates' / 'composer' / 'index.html').read_text(encoding='utf-8')
        self.assertIn("paramsHostId: 'composerPanelHost'", script)
        self.assertIn('id="composerPanelHost"', template)
        self.assertNotIn('extraFields', script, 'a hand list of panel settings forgets the next one')
        panel = {p.name for p in PARAMS if 'panel' in (p.contexts or ())}
        self.assertIn('extract_parts', panel)


class TheCoverIsTheInputTest(TestCase):
    """2026-10-26, Fabien on #880 : « si on fournit un audio cover en entrée, il devrait être en
    preview d'entrée » — the Input face was EMPTY (a cover has no prompt, nothing named the file).
    The common rule of the preview : the WORK port first, the prompt otherwise."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('composer_cover_input', password='x')

    def _input(self, gen):
        """The Input face. The composer's WORK ports come from the models of the CATALOGUE (empty
        in the test base) : set to what the live catalogue gives (measured 2026-10-26 : group
        `travail`, natures audio and score) — what is held here is which FILE is the input."""
        from django.test import RequestFactory
        from wama.common.utils import preview_utils
        with mock.patch.object(preview_utils, '_input_port_group', return_value='travail'), \
                mock.patch.object(preview_utils, '_work_natures', return_value={'audio', 'score'}):
            return preview_utils._input_preview(
                'composer', gen, RequestFactory().get('/', HTTP_HOST='localhost')) or {}

    def test_the_cover_audio_is_the_input_face_the_prompt_otherwise(self):
        rel = 'users/1/temp/cover.mp3'
        (Path(self.tmp) / rel).parent.mkdir(parents=True)
        (Path(self.tmp) / rel).write_bytes(b'ID3' + b'\0' * 64)
        cover = ComposerGeneration.objects.create(user=self.user, prompt='', melody_reference=rel)
        face = self._input(cover)
        self.assertEqual(('cover.mp3', 'audio/mpeg'), (face.get('name'), face.get('mime_type')))
        plain = ComposerGeneration.objects.create(user=self.user, prompt='pop song')
        self.assertEqual('pop song', self._input(plain).get('content'), 'no work file : the prompt')
