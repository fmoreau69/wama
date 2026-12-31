"""The composer's THIRD process — `extract_score` (2026-10-03): the audio of the song to cover →
its score (SheetSage2, task `audio-to-score`), which a model that covers BY THE SCORE (YuE2)
follows in the style of the prompt.

What each test holds:
  * the process only exists for a cover by a model that follows a score without taking the audio
    itself, when an extraction model is installed — and it REPLACES `plan` ;
  * the extraction model is not the card's: drawn by task, released before the render, named on
    its execution line ;
  * the score is an output of the card, followed by the render, which never receives the audio ;
    it is extracted FULL (chords included, to be read and edited — Fabien, 2026-10-16) and the
    render plays its melody only ;
  * the card, the creation view and the assistant tool accept the audio of a cover for such a model
    (`accepts_input`) ;
  * YuE2 plays a chord-free score in `melody`, a score with chords in `full`.

No model, no GPU: the engines are stand-ins (the ones of `tests_pipeline`, plus an extractor).
"""
import shutil
import tempfile
from pathlib import Path
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.models import JOB_FAILURE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.composer import tasks
from wama.composer.models import ComposerBatchItem, ComposerGeneration
from wama.composer.tests_pipeline import (COVER_MODEL as MELODY_MODEL, ENGINES, PLAIN_MODEL,
                                          SCORE_MODEL, _PlainEngine, _ScoreEngine,
                                          _VendoredPipeline, catalogue_rows)
from wama.composer.tests_task import _celery_task

EXTRACTOR = 'huggingface:m-a-p/SheetSage2'
#: What SheetSage2 returns with `melody_only=True` (shape measured on a real song, 2026-10-03).
MELODY_ABC = ('X:1\nM:4/4\nL:1/32\nV: Vocal clef=treble name="Vocal Melody" snm="Vocal"\nK:C\n'
              '% verse\nV: Vocal\nG4c4z4c4c4B4A4G2G2-|\n')
#: What SheetSage2 returns by default (`melody_only=False`): the same melody, chords in quotes.
FULL_ABC = ('X:1\nM:4/4\nL:1/32\nV: Vocal clef=treble name="Vocal Melody" snm="Vocal"\nK:C\n'
            '% verse\nV: Vocal\n"C"G4c4z4c4"Am"c4B4A4G2G2-|\n')
#: What YuE2 plans with `cot="full"` (shape of the real score of element #313): chords in quotes.
PLANNED_ABC = ('X:1\nM:4/4\nV: Vocal clef=treble name="Vocal Melody" snm="Vocal"\nK:F\n'
               'V: Vocal\n"F"f4c4B2AB2A3|"C"e4c4B2AB2A3|\n')


#: What SheetSage2 decodes beside the score, under the common names (`MUSIC_TRACKS`) : two parts,
#: two bars, one key — and no chord.
SONG_MARKS = {
    'structure': [{'start': 0.0, 'end': 4.0, 'label': 'intro'},
                  {'start': 4.0, 'end': 8.0, 'label': 'verse'}],
    'measures': [{'start': 0.0, 'end': 4.0, 'number': 1, 'meter': '4/4', 'tempo': 60.0},
                 {'start': 4.0, 'end': 8.0, 'number': 2, 'meter': '4/4', 'tempo': 60.0}],
    'tonality': [{'start': 0.0, 'end': 8.0, 'key': 'C:major'}],
    'chords': [],
}


class _Extractor:
    """Stand-in of a score-extraction backend (`ScoreExtractionBackend`)."""
    built, unloaded, calls = 0, 0, []
    error = full_error = None
    #: What the pass decodes beside the score (`ScoreExtractionBackend.marks`) — None : nothing.
    marks = None

    def __init__(self):
        type(self).built += 1

    def unload(self):
        _Extractor.unloaded += 1

    def extract_score(self, **kwargs):
        _Extractor.calls.append(kwargs)
        if _Extractor.error:
            raise _Extractor.error
        if not kwargs['melody_only'] and _Extractor.full_error:
            raise _Extractor.full_error
        return MELODY_ABC if kwargs['melody_only'] else FULL_ABC


def _consumes(value, token):
    """The catalogue facts of the stand-ins: YuE2 follows a score, MusicGen Melody takes audio —
    and EVERY model reads the prompt, as every real catalogue line of the composer says. Until
    2026-11-07 the stand-in said no model read it, which hid that the lyrics of the input (audio →
    words of the prompt) made every model « accept the cover audio »."""
    own = {SCORE_MODEL: {'work_score'}, MELODY_MODEL: {'work_audio'}}.get(value, set())
    return token in own | {'prompt'}


class ExtractThenRenderTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('composer_extract', password='x')
        # Ce que le catalogue dit des modèles (`tests_pipeline.CATALOGUE`) : YuE2 suit une
        # partition et l'écrit d'abord, MusicGen Melody prend l'audio — lu par `ProcessSpec.needs`.
        catalogue_rows()
        _ScoreEngine.built, _ScoreEngine.plans, _ScoreEngine.renders = 0, [], []
        _ScoreEngine.unloaded, _ScoreEngine.error = 0, None
        _PlainEngine.renders = []
        _Extractor.built, _Extractor.unloaded, _Extractor.calls, _Extractor.error = 0, 0, [], None
        _Extractor.full_error = _Extractor.marks = None
        self.extractor = EXTRACTOR
        self.asked = []             # what each draw of the extractor was given (card, ctx, setting)
        # « En file » et « échec » d'une piste se lisent d'une marque de cache par version du
        # fichier (chemin, taille, date) : aucune ne passe d'un test à l'autre.
        from django.core.cache import cache
        cache.clear()

    def _cover(self, model=SCORE_MODEL, **fields):
        gen = ComposerGeneration.objects.create(user=self.user, prompt='jazz trio\n[verse]\nla',
                                                model=model, status='RUNNING', **fields)
        gen.melody_reference.save('song.wav', ContentFile(b'RIFF'))
        return gen

    def _extractor_asked(self, gen=None, ctx=None, requested=None):
        self.asked.append((gen, ctx, requested))
        return self.extractor

    def _run(self, gen, process=None):
        engines = {**ENGINES, MELODY_MODEL: _PlainEngine, EXTRACTOR: _Extractor}
        ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING')
        with mock.patch('wama.common.utils.task_skeleton.close_old_connections'), \
                mock.patch('wama.common.backends.manager.backend_for_key',
                           side_effect=lambda key: engines.get(key)), \
                mock.patch('wama.composer.utils.model_choice.consumes_input',
                           side_effect=_consumes), \
                mock.patch('wama.composer.utils.model_choice.score_extractor',
                           side_effect=self._extractor_asked), \
                mock.patch('wama.composer.utils.model_choice.score_extraction_available',
                           side_effect=lambda: bool(self.extractor)), \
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

    # ── when the process exists ─────────────────────────────────────────────────────────────
    def test_a_cover_by_a_score_model_extracts_the_score_then_renders_it_instead_of_planning(self):
        gen = self._run(self._cover())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual({'extract_score': JOB_SUCCESS, 'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertEqual([], _ScoreEngine.plans, 'the score comes from the audio, not the prompt')
        self.assertFalse(_Extractor.calls[0]['melody_only'],
                         'the FULL score is extracted, chords included, to be read and edited')
        self.assertTrue(_Extractor.calls[0]['audio_path'].replace('\\', '/')
                        .endswith(gen.melody_reference.name))

    def test_the_extracted_score_keeps_its_chords_and_the_render_plays_its_melody_only(self):
        from wama.common.backends.yue2_3b_backend import cot_for_score
        gen = self._run(self._cover())
        self.assertIn(f'/score{gen.pk}_', gen.extracted_score.name)
        written = Path(self.tmp) / gen.extracted_score.name
        self.assertEqual(FULL_ABC, written.read_text(encoding='utf-8'), 'the card keeps the chords')
        render = _ScoreEngine.renders[0]
        self.assertEqual(MELODY_ABC, render['score_text'],
                         'the cover plays the melody alone : chords removed, nothing else')
        self.assertEqual('melody', cot_for_score(render['score_text']))
        self.assertFalse(Path(render['score_path']).exists(), 'the chord-free copy is thrown away')
        self.assertIsNone(render['melody_path'], 'YuE2 refuses the audio: it gets the score')

    def test_a_full_score_that_cannot_be_written_falls_back_on_the_melody(self):
        _Extractor.full_error = RuntimeError('no notation')
        gen = self._run(self._cover())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual([False, True], [c['melody_only'] for c in _Extractor.calls])
        self.assertEqual(MELODY_ABC, (Path(self.tmp) / gen.extracted_score.name).read_text(encoding='utf-8'))
        line = process_runs.line(gen, 'extract_score')
        self.assertEqual((gen.extracted_score.name, 'composer.extract_score', EXTRACTOR),
                         (line.output_ref, line.process_key, line.model_key))

    def test_the_extraction_model_is_drawn_for_the_card_in_its_process(self):
        """`ROUTE §10.6` 5.5 B (2026-12-15) : the reduced score's model is the card's select
        (`score_model`), drawn with the card and the launch context — no longer a bare task
        draw."""
        gen = self._run(self._cover(score_model=EXTRACTOR))
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        card, ctx, _requested = self.asked[0]
        self.assertEqual((gen.pk, True), (card.pk, ctx is not None))

    def test_the_extraction_model_is_released_before_the_render(self):
        self._run(self._cover())
        self.assertEqual((1, 1), (_Extractor.built, _Extractor.unloaded))

    # ── the structure of the song, kept at its FILE (`ROUTE §10.7.14 ㉑`) ─────────────────────
    def test_what_the_pass_decoded_beside_the_score_stays_with_the_audio_of_the_cover(self):
        from wama.common.utils import media_marks
        _Extractor.marks = SONG_MARKS
        gen = self._run(self._cover())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        read = media_marks.read_media_tracks(gen.melody_reference.name)
        self.assertEqual((['intro', 'verse'], [1, 2], ['C:major'], []),
                         ([m['label'] for m in read['structure']],
                          [m['number'] for m in read['measures']],
                          [m['key'] for m in read['tonality']], read['chords']))
        states = media_marks.marks_state(gen.melody_reference.name, schedule=False)
        self.assertEqual({'ready'}, {state['status'] for state in states.values()},
                         'a track the pass left empty is ready and empty')

    def test_the_audio_arriving_on_a_composer_card_queues_its_structure(self):
        """2026-11-26 (Fabien : l'entrée s'analyse « à l'ajout de la card ») : the Composer asks
        for the structure of the audios its cards store — one pass for the four tracks."""
        from wama.common.utils import media_marks
        with mock.patch('wama.composer.tasks.music_marks_task.delay') as delay, \
                self.captureOnCommitCallbacks(execute=True):
            gen = self._cover()
        rel = gen.melody_reference.name
        delay.assert_called_once_with(rel, 'structure')
        states = media_marks.marks_state(rel, schedule=False)
        self.assertEqual({'pending'}, {state['status'] for state in states.values()})

    def test_an_engine_that_decodes_nothing_more_leaves_the_tracks_of_the_audio_alone(self):
        from wama.common.utils import media_marks
        gen = self._run(self._cover())
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        states = media_marks.marks_state(gen.melody_reference.name, schedule=False)
        # L'arrivée de l'audio sur la card a mis son analyse en file (2026-11-26) ; le process,
        # lui, n'a rien déposé.
        self.assertNotIn('ready', {state['status'] for state in states.values()})
        self.assertFalse(any(media_marks.read_media_tracks(gen.melody_reference.name).values()))

    def _structure(self, rel, key='', install_error=None):
        with mock.patch('wama.common.backends.manager.backend_for_key',
                        side_effect=lambda key: {EXTRACTOR: _Extractor}.get(key)), \
                mock.patch('wama.composer.utils.model_choice.score_extractor',
                           side_effect=self._extractor_asked), \
                mock.patch('wama.common.utils.model_readiness.ensure_installed',
                           side_effect=install_error) as ensured:
            said = tasks.music_marks_task.run.__func__(_celery_task(), rel, key)
        return said, ensured

    def test_a_model_the_route_will_not_install_fails_the_tracks_instead_of_leaving_them_queued(self):
        from wama.common.utils import media_marks
        from wama.common.utils.model_readiness import ModelInstallRefused
        _Extractor.marks = SONG_MARKS
        rel = self._cover().melody_reference.name
        with self.assertRaises(ModelInstallRefused):
            self._structure(rel, install_error=ModelInstallRefused('not allowed'))
        self.assertEqual(0, _Extractor.built, 'no model, no pass')
        states = media_marks.marks_state(rel, schedule=False)
        self.assertEqual({'failed'}, {state['status'] for state in states.values()})

    def test_the_structure_of_a_song_is_analysed_for_itself_once_per_file(self):
        from wama.common.utils import media_marks
        _Extractor.marks = SONG_MARKS
        rel = self._cover().melody_reference.name
        said, ensured = self._structure(rel)
        self.assertEqual('Parties — 2 sur 0:08', said)
        ensured.assert_called_once()
        self.assertEqual(EXTRACTOR, ensured.call_args.args[0], 'the model comes by the route')
        self.assertTrue(_Extractor.calls[0]['melody_only'])
        self.assertEqual((1, 1), (_Extractor.built, _Extractor.unloaded), 'released at once')
        self.assertEqual(2, len(media_marks.read_media_tracks(rel)['measures']))
        said, _ensured = self._structure(rel, 'measures')
        self.assertEqual(('Mesures — 2 sur 0:08', 1), (said, _Extractor.built), 'kept, not redone')

    def test_a_song_whose_score_cannot_be_written_still_gives_its_structure(self):
        from wama.common.utils import media_marks
        _Extractor.marks, _Extractor.error = SONG_MARKS, RuntimeError('no notation')
        rel = self._cover().melody_reference.name
        self._structure(rel)
        self.assertEqual(2, len(media_marks.read_media_tracks(rel)['structure']))

    def test_a_structure_that_cannot_be_read_fails_and_says_it_to_its_tracks(self):
        from wama.common.utils import media_marks
        rel = self._cover().melody_reference.name
        _Extractor.error = RuntimeError('no beat decoded')
        with self.assertRaises(ValueError):
            self._structure(rel)
        self.assertEqual(1, _Extractor.unloaded)
        self.extractor = ''
        with self.assertRaises(ValueError):
            self._structure(rel, 'chords')
        states = media_marks.marks_state(rel, schedule=False)
        self.assertEqual({'failed'}, {state['status'] for state in states.values()})

    def test_a_model_that_takes_the_audio_itself_keeps_its_direct_path(self):
        gen = self._run(self._cover(model=MELODY_MODEL))
        self.assertEqual({'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertEqual([], _Extractor.calls)
        self.assertTrue(_PlainEngine.renders[0]['melody_path'].replace('\\', '/')
                        .endswith(gen.melody_reference.name))

    def test_a_score_the_user_gave_wins_over_the_audio(self):
        gen = self._cover()
        gen.reference_score.save('mine.abc', ContentFile(b'X:1\nK:G\nGABc|'))
        gen = self._run(gen)
        self.assertEqual({'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertEqual([], _Extractor.calls)

    def test_without_an_extraction_model_the_score_model_plans_as_before(self):
        self.extractor = ''
        gen = self._run(self._cover())
        self.assertEqual({'plan': JOB_SUCCESS, 'render': JOB_SUCCESS, 'output': JOB_SUCCESS}, self._states(gen))
        self.assertEqual([], _Extractor.calls)

    # ── failures and relaunches ─────────────────────────────────────────────────────────────
    def test_a_failed_extraction_stops_the_card_releases_the_model_and_renders_nothing(self):
        _Extractor.error = RuntimeError('no beat decoded')
        gen = self._run(self._cover())
        self.assertEqual('FAILURE', gen.status)
        self.assertEqual(JOB_FAILURE, self._states(gen)['extract_score'])
        self.assertEqual(([], 1), (_ScoreEngine.renders, _Extractor.unloaded))

    def test_a_failed_render_is_relaunched_without_extracting_the_score_again(self):
        _ScoreEngine.error = RuntimeError('engine down')
        gen = self._run(self._cover())
        self.assertEqual(JOB_SUCCESS, self._states(gen)['extract_score'])
        _ScoreEngine.error = None
        gen = self._run(gen)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertEqual((1, 2), (len(_Extractor.calls), len(_ScoreEngine.renders)))

    def test_an_old_extracted_score_is_not_followed_once_the_cover_audio_is_gone(self):
        gen = self._run(self._cover())
        ComposerGeneration.objects.filter(pk=gen.pk).update(melody_reference=None)
        gen = self._run(gen)
        self.assertEqual('SUCCESS', gen.status, gen.error_message)
        self.assertNotEqual(str(Path(self.tmp) / gen.extracted_score.name),
                            str(Path(_ScoreEngine.renders[-1]['score_path'])),
                            'without the audio, the card is no cover: YuE2 plans its own score')


class TheCoverAudioIsAcceptedTest(SimpleTestCase):
    """`accepts_input`: the question the creation view and the assistant tool ask — answered by
    the GENERIC rule of the pipeline (`AppPipeline.covering_inputs`), not by a composer rule."""

    def _accepts(self, model, token, installed=True):
        from wama.composer.utils import model_choice as mc
        with mock.patch.object(mc, 'consumes_input', side_effect=_consumes), \
                mock.patch.object(mc, 'score_extraction_available', return_value=installed):
            return mc.accepts_input(model, token)

    def test_a_score_model_takes_the_audio_of_a_cover_when_it_can_be_extracted(self):
        self.assertTrue(self._accepts(SCORE_MODEL, 'work_audio'))
        self.assertFalse(self._accepts(SCORE_MODEL, 'work_audio', installed=False))

    def test_the_other_inputs_are_the_model_s_own(self):
        self.assertTrue(self._accepts(MELODY_MODEL, 'work_audio'))
        self.assertTrue(self._accepts(SCORE_MODEL, 'work_score'))
        self.assertFalse(self._accepts(PLAIN_MODEL, 'work_audio'))

    def test_the_card_offers_the_cover_audio_to_a_score_model(self):
        """The card's per-model inputs (`_input_match_meta`) gain what the pipeline brings."""
        from wama.composer import views
        meta = {SCORE_MODEL: {'inputs_required': ['prompt'], 'inputs_optional': ['work_score'],
                              'task': 'text-to-music'},
                PLAIN_MODEL: {'inputs_required': ['prompt'], 'inputs_optional': [],
                              'task': 'text-to-music'}}
        with mock.patch('wama.common.utils.input_match.input_match_meta', return_value=meta), \
                mock.patch('wama.composer.utils.model_choice.score_extraction_available',
                           return_value=True):
            got = views._input_match_meta()
        self.assertIn('work_audio', got[SCORE_MODEL]['inputs_optional'])
        self.assertNotIn('work_audio', got[PLAIN_MODEL]['inputs_optional'])


class TheLyricsDoNotMakeEveryModelTakeTheCoverTest(SimpleTestCase):
    """The REAL pipeline (2026-11-07): the lyrics of the input turn the cover audio into words of
    the prompt, which every model reads — that must not make every model « accept the cover ».
    Measured that day: `models_accepting('work_audio')` returned MiniMax Music 3 and MusicGen Small,
    « auto » drew MiniMax for a cover, which ignored the audio, and no score took place."""

    def setUp(self):
        from wama.composer.utils import model_choice as mc
        for name in ('score_extraction_available', 'parts_extraction_available',
                     'lyrics_transcription_available'):
            patcher = mock.patch.object(mc, name, return_value=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_cover_audio_reaches_a_model_by_its_own_port_or_by_the_score_only(self):
        from wama.composer.function_specs import PIPELINE
        covering = PIPELINE.covering_inputs('work_audio')
        self.assertIn('work_score', covering, 'YuE2 takes the cover by the extracted score')
        self.assertNotIn('prompt', covering)
        self.assertEqual({'prompt'}, PIPELINE.extended_inputs({'prompt'}),
                         'a model that reads only the prompt does not take the cover audio')

    def test_a_model_that_reads_only_the_prompt_is_not_a_cover_model(self):
        from wama.composer.utils import model_choice as mc
        with mock.patch.object(mc, 'consumes_input', side_effect=_consumes):
            self.assertFalse(mc.accepts_input(PLAIN_MODEL, 'work_audio'))
            self.assertTrue(mc.accepts_input(SCORE_MODEL, 'work_audio'))


class ACoverByUrlIsNamedAfterItsVideoTest(TestCase):
    """2026-11-07: a cover pasted as a YouTube URL was named « watch_1355 » — the name was frozen at
    creation from the path of the URL (`/watch`). It now follows the file that arrives (the title of
    the video), as a deposited cover does; a name given by a batch line stays."""

    URL = 'https://www.youtube.com/watch?v=FPH_gHOAr-U&list=PLaAeSiXP0jiNxwLxB7DyxtltZiZbewSwB'

    def setUp(self):
        self.user = get_user_model().objects.create_user('cover_by_url', password='x')

    def _card(self):
        from wama.composer import views
        gen = ComposerGeneration.objects.create(user=self.user, prompt='', source_url=self.URL)
        views._wrap_generation_in_batch(gen)
        return gen

    def test_before_the_download_the_url_path_names_nothing(self):
        gen = self._card()
        self.assertEqual(f'generation_aleatoire_{gen.pk}.wav', gen.batch_item.output_filename)

    def test_the_arrived_file_names_the_card(self):
        from wama.composer import views
        gen = self._card()
        gen.melody_reference.name = 'users/1/composer/input/Welcome_to_the_Show_-OFFICIAL_AUDIO.wav'
        self.assertEqual([], views._ingested_name(gen, '/tmp/x.wav', 'x.wav'))
        gen.batch_item.refresh_from_db()
        self.assertEqual(f'Welcome_to_the_Show_-OFFICIAL_AUDIO_{gen.pk}.wav',
                         gen.batch_item.output_filename)

    def test_a_name_given_by_the_user_stays(self):
        from wama.composer import views
        gen = self._card()
        ComposerBatchItem = type(gen.batch_item)
        ComposerBatchItem.objects.filter(pk=gen.batch_item.pk).update(output_filename='mon_titre.wav')
        gen.melody_reference.name = 'users/1/composer/input/Welcome.wav'
        views._ingested_name(gen, '/tmp/x.wav', 'x.wav')
        self.assertEqual('mon_titre.wav', ComposerBatchItem.objects.get(pk=gen.batch_item.pk)
                         .output_filename)

    def test_the_ingest_names_the_card_this_way(self):
        self.assertEqual('wama.composer.views._ingested_name',
                         ComposerGeneration.WAMA_INGEST.get('derive'))


class AutoDrawsAmongWhatTakesTheCoverTest(TestCase):
    """Under « auto », a cover audio used to keep only the models that take the audio THEMSELVES:
    YuE2 was never a candidate, and with MusicGen Melody not installed the draw fell back on
    `musicgen-small`, which ignores the audio. The candidates are now those that accept it within
    the pipeline."""

    def test_the_candidates_are_the_models_that_accept_the_audio_within_the_pipeline(self):
        from wama.composer.utils import auto_model
        gen = ComposerGeneration(model='auto:text-to-music', prompt='jazz')
        gen.melody_reference.name = 'song.wav'
        with mock.patch('wama.composer.utils.model_choice.models_accepting',
                        return_value=[SCORE_MODEL, MELODY_MODEL]) as accepting, \
                mock.patch.object(auto_model, 'resolve_model_choice',
                                  return_value=SCORE_MODEL) as draw:
            self.assertEqual(SCORE_MODEL, auto_model.resolve_auto_model(gen))
        accepting.assert_called_once_with('work_audio', 'text-to-music')
        self.assertEqual([SCORE_MODEL, MELODY_MODEL], draw.call_args.kwargs['spec']['candidates'])

    def test_with_nobody_to_take_it_the_draw_says_so_through_the_model_filter(self):
        from wama.composer.utils import auto_model
        gen = ComposerGeneration(model='auto:text-to-music', prompt='jazz')
        gen.melody_reference.name = 'song.wav'
        with mock.patch('wama.composer.utils.model_choice.models_accepting', return_value=[]), \
                mock.patch.object(auto_model, 'resolve_model_choice', return_value='x') as draw:
            auto_model.resolve_auto_model(gen)
        spec = draw.call_args.kwargs['spec']
        self.assertNotIn('candidates', spec, 'an empty list would mean « no restriction »')
        self.assertEqual(['work_audio'], spec['consumes'])


class YuE2PlaysWhatTheScoreSaysTest(SimpleTestCase):
    """`cot` follows the score: chord-free → `melody` (the cover chain of the engine's docs)."""

    def test_the_mode_is_read_from_the_score(self):
        from wama.common.backends.yue2_3b_backend import cot_for_score
        self.assertEqual('melody', cot_for_score(MELODY_ABC))
        self.assertEqual('full', cot_for_score(PLANNED_ABC))

    def test_the_quoted_names_of_the_header_are_not_chords(self):
        from wama.common.backends.yue2_3b_backend import cot_for_score
        self.assertIn('name="Vocal Melody"', MELODY_ABC)
        self.assertEqual('melody', cot_for_score(MELODY_ABC))

    def test_the_render_of_an_extracted_score_asks_the_vendored_pipeline_for_melody(self):
        from wama.common.backends.yue2_3b_backend import YuE2Backend
        for abc, cot in ((MELODY_ABC, 'melody'), (PLANNED_ABC, 'full'), (None, 'full')):
            with self.subTest(cot=cot), tempfile.TemporaryDirectory() as folder:
                backend = YuE2Backend()
                backend._pipeline, backend._warm = _VendoredPipeline(), True
                score = None
                if abc:
                    score = Path(folder) / 'score.abc'
                    score.write_text(abc, encoding='utf-8')
                backend.generate(model_id='YuE2-3B', prompt='jazz trio\n[verse]\nla',
                                 duration=30, output_path=str(Path(folder) / 'out.wav'),
                                 score_path=str(score) if score else None)
                self.assertEqual(cot, backend._pipeline.called[0]['cot'])


class ABatchLineCoversItsSongTest(TestCase):
    """2026-11-06 : la colonne `-r` d'un fichier de lot était lue, imposait MusicGen Melody PAR SON
    NOM, puis se PERDAIT — jamais jointe à la card. Une ligne reçoit désormais son morceau comme la
    card (`designated_cover`, une URL devient la source du téléchargement), le modèle qui le reprend
    se juge sur le catalogue, et sa durée propose celle de la card (`default_from`)."""

    def setUp(self):
        import wave
        from django.contrib.auth.models import Group
        from wama.accounts.permissions import DEFAULT_APP_ACCESS, GROUP_PREFIX
        from wama.common.utils.media_paths import app_media_dir, get_app_media_path
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('composer_batch_cover', password='x')
        for role in (DEFAULT_APP_ACCESS.get('composer') or {}).get('roles', []):
            self.user.groups.add(Group.objects.get_or_create(name=f'{GROUP_PREFIX}{role}')[0])
        self.client.force_login(self.user)
        catalogue_rows()
        folder = get_app_media_path('composer', self.user.id, 'input')
        folder.mkdir(parents=True, exist_ok=True)
        with wave.open(str(folder / 'theme.wav'), 'wb') as song:      # 20 s de silence
            song.setnchannels(1)
            song.setsampwidth(2)
            song.setframerate(8000)
            song.writeframes(b'\x00\x00' * 8000 * 20)
        self.song = f"{app_media_dir('composer', self.user.id, 'input')}/theme.wav"

    def _import(self, text):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from django.urls import reverse
        upload = SimpleUploadedFile('lot.txt', text.encode('utf-8'), content_type='text/plain')
        return self.client.post(reverse('composer:import_batch'),
                                {'batch_file': upload, 'default_model': PLAIN_MODEL}).json()

    def test_the_song_is_joined_and_the_line_goes_to_a_model_that_covers_it(self):
        out = self._import(f'-p "jazz over this" -r "{self.song}"\n-p "no song"\n')
        first, second = (ComposerGeneration.objects.get(pk=pk) for pk in out['created'])
        self.assertEqual(self.song, first.melody_reference.name, 'the song is pointed, not lost')
        self.assertEqual('auto:text-to-music', first.model,
                         'the batch model does not cover a song : the draw retains one that does')
        self.assertEqual(20, first.duration, 'the song proposes its own duration')
        self.assertEqual((PLAIN_MODEL, ''), (second.model, second.melody_reference.name or ''))

    def test_a_line_that_names_a_model_keeps_it_or_is_refused_with_its_reason(self):
        out = self._import(f'-p "explicit" -r "{self.song}" --model {PLAIN_MODEL}\n'
                           f'-p "melody" -r "{self.song}" --model {MELODY_MODEL} --duration 15\n')
        self.assertEqual(1, len(out['created']))
        gen = ComposerGeneration.objects.get(pk=out['created'][0])
        self.assertEqual((MELODY_MODEL, 15), (gen.model, gen.duration), 'what the line says wins')
        self.assertTrue(any('ne prend pas' in w and 'Ligne 1' in w for w in out['warnings']),
                        out['warnings'])

    def test_a_song_replaced_renames_the_output_the_card_had_named_itself(self):
        """2026-12-31 (`services/card_inputs`) : the output takes the name of the song played now ; a name
        the line gave stays."""
        from wama.common.services import card_inputs
        from wama.common.utils.media_paths import designate
        from wama.composer.views import _output_name
        other = self.song.replace('theme.wav', 'waltz.wav')
        root = str(self.tmp)
        shutil.copy(f'{root}/{self.song}', f'{root}/{other}')
        out = self._import(f'-p "jazz over this" -r "{self.song}"\n-p "named" -r "{self.song}" -o "mine.wav"\n')
        names = []
        for pk in out['created']:
            gen = ComposerGeneration.objects.get(pk=pk)
            if pk == out['created'][0]:                    # named by the card itself, as at its deposit
                ComposerBatchItem.objects.filter(generation=gen).update(output_filename=_output_name(gen))
            card_inputs.change(gen, 'work_audio', [designate(other, self.user, 'composer')], user=self.user)
            names.append(ComposerBatchItem.objects.get(generation_id=pk).output_filename)
        self.assertEqual([f"waltz_{out['created'][0]}.wav", 'mine.wav'], names)

    def test_an_address_becomes_the_source_downloaded_at_launch(self):
        out = self._import('-p "remote" -r "https://example.org/song.mp3"\n')
        gen = ComposerGeneration.objects.get(pk=out['created'][0])
        self.assertEqual(('https://example.org/song.mp3', 'auto:text-to-music'),
                         (gen.source_url, gen.model))

    def test_a_song_the_user_cannot_read_is_refused(self):
        out = self._import('-p "elsewhere" -r "users/999999/composer/input/theme.wav"\n')
        self.assertIn('error', out)
        self.assertFalse(ComposerGeneration.objects.filter(user=self.user).exists())
