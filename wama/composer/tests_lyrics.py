"""The LYRICS of a song reach the card's « Paroles » field on their own (2026-11-03, Fabien).

  * `extract_lyrics`: the audio of a cover → the field, under the score's sections. YuE2 receives
    neither that audio nor its words, and its documentation prescribes this transcription;
  * `rendered_lyrics`: what the model sang by itself → the field, without staling what it sang;
  * lyrics that are there are never rewritten: it is what keeps a correction;
  * the voice « Instrumental » is the off switch; hearing nothing, or failing, holds nothing back;
  * the language goes first in the style, where the engine reads it (`vocals.sung_in`).

The scores are read by the ENGINE's own reader (`abc_tools`); the transcription is a stand-in.
"""
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock, skipUnless

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from wama.common.backends.yue2_3b_backend import YuE2Backend
from wama.common.models import JOB_FAILURE, JOB_STALE, JOB_SUCCESS
from wama.common.services import process_runs
from wama.composer import tasks
from wama.composer.function_specs import PIPELINE
from wama.composer.models import ComposerGeneration
from wama.composer.tests_pipeline import ENGINES, SCORE, SCORE_MODEL, _ScoreEngine, catalogue_rows
from wama.composer.tests_task import _celery_task
from wama.composer.utils import vocals
from wama.composer.utils.lyrics import fit_to_duration, lyrics_from_segments

EAR = 'transcriber:whisper'
WORDS = 'la mer revient sur la plage quand le soir tombe doucement'
VENDORED = (Path(settings.BASE_DIR) / 'wama/common/backends/vendor/yue/skills/yue2-music/scripts/abc_tools.py').is_file()
#: The native two-voice dialect, as SheetSage2 writes it: 60 BPM, so a 4/4 bar lasts 4 s.
NATIVE = '\n'.join(['X:1', 'T:', 'M:4/4', 'L:1/16', 'Q:1/4=60',
                    'V: Vocal clef=treble name="Vocal Melody" snm="Vocal"',
                    'V: Ins clef=treble name="Ins Melody" snm="Inst."', 'K:C',
                    '% intro', 'V: Vocal', 'Z2|', 'V: Ins', 'C16|D16|',
                    '% verse', 'V: Vocal', 'C16|D16|', 'V: Ins', 'Z2|',
                    'V: Vocal', 'E16|', 'V: Ins', 'Z|',
                    '% chorus', 'V: Vocal', 'G16|', 'V: Ins', 'Z|'])


def _segment(start, end, text):
    return SimpleNamespace(start=start, end=end, text=text)


SECTIONS = [{'name': 'intro', 'start': 0.0, 'end': 8.0, 'sings': False},
            {'name': 'verse', 'start': 8.0, 'end': 20.0, 'sings': True},
            {'name': 'chorus', 'start': 20.0, 'end': 24.0, 'sings': True}]


class LyricsUnderTheirSectionsTest(SimpleTestCase):

    def test_each_line_goes_under_the_section_it_is_sung_in(self):
        got = lyrics_from_segments([_segment(9, 12, 'la mer revient sur la plage'),
                                    _segment(13, 16, 'quand le soir tombe'),
                                    _segment(21, 23, 'et le vent se lève encore')], SECTIONS)
        self.assertEqual('[Verse]\nla mer revient sur la plage\nquand le soir tombe\n\n'
                         '[Chorus]\net le vent se lève encore', got)

    def test_what_is_heard_where_the_voice_is_silent_is_dropped(self):
        """A transcription invents words over an instrumental: the score knows the voice rests."""
        got = lyrics_from_segments([_segment(1, 3, 'sous-titres par la communauté'),
                                    _segment(9, 12, WORDS)], SECTIONS)
        self.assertNotIn('sous-titres', got)
        self.assertIn(WORDS, got)

    def test_without_a_score_they_stay_in_one_verse(self):
        self.assertEqual(f'[Verse]\n{WORDS}', lyrics_from_segments([_segment(0, 5, WORDS)]))

    def test_a_few_stray_words_are_not_lyrics(self):
        self.assertEqual('', lyrics_from_segments([_segment(9, 10, 'merci')], SECTIONS))
        self.assertEqual('', lyrics_from_segments([], SECTIONS))

    def test_a_transcription_looping_on_music_is_not_lyrics(self):
        """Mesuré sur de vrais morceaux : Whisper rend 48 mots, dont 4 distincts."""
        self.assertEqual('', lyrics_from_segments([_segment(0, 200, 'Thank you for watching! ' * 12)]))

    def test_a_script_without_spaces_can_still_make_lyrics(self):
        self.assertTrue(lyrics_from_segments([_segment(0, 5, '海上明月共潮生滟滟随波千万里何处春江无月明江流宛转绕芳甸月照花林皆似霰空里流霜不觉飞')]))

    def test_a_long_passage_is_cut_into_lines_placed_by_where_they_fall(self):
        """Qwen3-ASR rend de longs passages sans le temps des mots : une phrase par ligne, sa section
        estimée à sa place dans le texte. Mesuré : 7 à 10 segments par chanson."""
        passage = _segment(8, 24, 'La mer revient sur la plage ce soir. Le vent se lève encore et encore.')
        self.assertEqual('[Verse]\nLa mer revient sur la plage ce soir.\n\n'
                         '[Chorus]\nLe vent se lève encore et encore.', lyrics_from_segments([passage], SECTIONS))

    def test_the_sections_are_fitted_to_the_real_duration(self):
        fitted = fit_to_duration(SECTIONS, 12.0)
        self.assertEqual((4.0, 10.0), (fitted[1]['start'], fitted[1]['end']))
        self.assertEqual(SECTIONS, fit_to_duration(SECTIONS, 0))

    def test_a_score_with_marks_sets_its_sections_where_the_audio_plays_them(self):
        """2026-11-15 : stretched to the duration, a 10 s intro (written as 4 s) shifted every
        section ; the MARKS of the score (`score_timing`) say where each bar falls in the audio."""
        marks = [(0, 6.0), (8000, 14.0), (24000, 26.0)]
        fitted = fit_to_duration(SECTIONS, 40.0, marks=marks)
        self.assertEqual([(6.0, 14.0), (14.0, 23.0), (23.0, 26.0)],
                         [(round(s['start'], 3), round(s['end'], 3)) for s in fitted])


@skipUnless(VENDORED, 'the vendored engine is not versioned: absent from a fresh clone')
class TheEngineReadsItsScoreTest(SimpleTestCase):

    def test_the_sections_are_read_by_the_engine_of_the_launch_never_a_second_draw(self):
        """Revérification de la marche 3b (2026-12-13) : sous « auto », les sections de la
        partition se lisent par le moteur que le LANCEMENT a retenu (`ctx.model_key`) — la glu
        ne retire jamais le sien."""
        read = []
        gen = ComposerGeneration(model='auto')
        engine = SimpleNamespace(score_sections=lambda text: [])
        with mock.patch('wama.common.backends.manager.backend_for_key',
                        side_effect=lambda key: read.append(key) or engine), \
                mock.patch('wama.composer.utils.auto_model.resolve_auto_model',
                           side_effect=AssertionError('drawn again')):
            tasks._score_sections(gen, '', SimpleNamespace(model_key='composer:retained'))
        self.assertEqual(['composer:retained'], read)

    def test_sections_come_with_their_times_and_whether_the_voice_sings(self):
        got = YuE2Backend.score_sections(NATIVE)
        self.assertEqual([('intro', 0.0, 8.0, False), ('verse', 8.0, 20.0, True), ('chorus', 20.0, 24.0, True)],
                         [(s['name'], s['start'], s['end'], s['sings']) for s in got])

    def test_the_marks_of_a_score_stay_with_wama_never_go_to_the_engine(self):
        """The marks line (`% wama-sync:`) starts like a section comment : read as one, it would
        name the first section ; given to YuE2, it would be a line of its prompt."""
        import tempfile
        from pathlib import Path
        from wama.common.utils.score_timing import with_sync
        marked = with_sync(NATIVE, [(0, 0.5), (8000, 8.5)])
        got = YuE2Backend.score_sections(marked)
        self.assertEqual(['intro', 'verse', 'chorus'], [s['name'] for s in got])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'score.abc'
            path.write_text(marked, encoding='utf-8')
            self.assertNotIn('wama-sync', YuE2Backend._score_abc(str(path)))

    def test_a_score_outside_the_dialect_is_refused(self):
        with self.assertRaises(ValueError):
            YuE2Backend.score_sections(SCORE)


class TheLanguageGoesFirstInTheStyleTest(SimpleTestCase):

    def _sung(self, caption, language):
        with mock.patch('wama.common.utils.text_language.detect_text_language', return_value=language):
            return vocals.sung_in(caption, WORDS)

    def test_it_opens_the_style_as_the_engine_documents(self):
        self.assertEqual('French, folk nu-metal', self._sung('folk nu-metal', 'fr'))

    def test_a_style_that_names_it_is_left_alone(self):
        self.assertEqual('french folk', self._sung('french folk', 'fr'))

    def test_an_unsure_language_adds_nothing(self):
        self.assertEqual('folk', self._sung('folk', ''))

    def test_lyrics_kept_on_the_card_carry_it_to_the_engine(self):
        with mock.patch.object(vocals, 'sings', return_value=True), \
                mock.patch('wama.common.utils.text_language.detect_text_language', return_value='fr'):
            out = vocals.prepare_prompt('auto', 'folk', SCORE_MODEL, stored_lyrics=f'[Verse]\n{WORDS}')
        self.assertEqual(f'French, folk\n\n[Verse]\n{WORDS}', out)


class LyricsProcessesTest(TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        media = override_settings(MEDIA_ROOT=self.tmp)
        media.enable()
        self.addCleanup(media.disable)
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.user = get_user_model().objects.create_user('composer_lyrics', password='x')
        _ScoreEngine.built, _ScoreEngine.plans, _ScoreEngine.renders = 0, [], []
        _ScoreEngine.unloaded, _ScoreEngine.error = 0, None
        self.heard = [_segment(0, 5, WORDS)]
        self.ear_error = None
        self.listened = []
        self.unloaded = []
        catalogue_rows()

    def _file(self, rel, content=b'RIFF'):
        path = Path(self.tmp) / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return rel

    def _cover(self, **fields):
        """A cover whose score is supplied: the extraction of the score is another test's matter."""
        return self._generation(melody_reference=self._file('users/1/temp/song.mp3'),
                                reference_score=self._file('users/1/temp/song.abc', SCORE.encode()), **fields)

    def _generation(self, **fields):
        fields.setdefault('prompt', 'folk')
        return ComposerGeneration.objects.create(user=self.user, model=SCORE_MODEL, status='RUNNING', **fields)

    def _transcribe(self, path, **kwargs):
        self.listened.append((Path(path).name, kwargs))
        if self.ear_error:
            raise self.ear_error
        return SimpleNamespace(segments=self.heard, language='fr', text=WORDS)

    def _patches(self):
        return [mock.patch('wama.common.backends.manager.backend_for_key', side_effect=lambda key: ENGINES.get(key)),
                mock.patch('wama.composer.utils.model_choice.lyrics_transcriber', return_value=EAR),
                mock.patch('wama.composer.utils.model_choice.lyrics_transcription_available', return_value=True),
                mock.patch('wama.common.utils.whisper_utils.transcribe_audio', side_effect=self._transcribe),
                mock.patch('wama.common.utils.media_probe.probe_media', return_value={'duration': 5.0}),
                mock.patch('wama.model_manager.services.memory_manager.MemoryManager.unload_model',
                           side_effect=lambda key: self.unloaded.append(key) or True),
                mock.patch('wama.common.utils.model_readiness.ensure_installed', return_value=True),
                # The second listening that dates the words is `tests_acoustic_alignment`'s matter.
                mock.patch('wama.common.services.acoustic_alignment._anchored_on_listening',
                           return_value=(None, '')),
                mock.patch('wama.common.utils.task_skeleton.close_old_connections'),
                mock.patch('wama.common.utils.app_metadata.process_prompt_for',
                           side_effect=lambda app, field, text, **kw: text),
                mock.patch('wama.common.utils.model_readiness.warn_if_weights_missing'),
                mock.patch('wama.composer.utils.model_config.clamp_duration',
                           side_effect=lambda value, model_id=None: value),
                mock.patch('wama.model_manager.services.eta_estimator.record_run')]

    def _run(self, gen, process=None):
        patches = self._patches()
        for patch in patches:
            patch.start()
        try:
            ComposerGeneration.objects.filter(pk=gen.pk).update(status='RUNNING')
            tasks.compose_task.run.__func__(_celery_task(), gen.pk, process)
            PIPELINE.refresh(ComposerGeneration.objects.get(pk=gen.pk))
        finally:
            for patch in patches:
                patch.stop()
        return ComposerGeneration.objects.get(pk=gen.pk)

    def _states(self, gen):
        return {row.node_id: row.status for row in process_runs.lines(gen)}

    def test_a_cover_gets_the_words_of_its_song_in_the_field(self):
        """LA demande de Fabien : récupérer les paroles d'une chanson, dans le champ Paroles."""
        gen = self._run(self._cover())
        self.assertEqual(f'[Verse]\n{WORDS}', gen.lyrics)
        self.assertEqual('song.mp3', self.listened[0][0], 'the INPUT is what is listened to')
        self.assertEqual(JOB_SUCCESS, self._states(gen)['extract_lyrics'])

    def test_the_render_then_sings_them(self):
        self._run(self._cover())
        self.assertIn(f'[Verse]\n{WORDS}', _ScoreEngine.renders[-1]['prompt'])

    def test_the_chant_is_not_filtered_out_and_the_ear_is_given_back(self):
        """Un filtre de parole écarte le chant ; la carte revient au rendu, qui suit."""
        self._run(self._cover())
        self.assertIs(False, self.listened[0][1]['vad_filter'])
        self.assertEqual([EAR], self.unloaded)

    def test_the_ear_is_given_the_task_so_that_the_language_is_the_one_of_the_whole_song(self):
        """2026-12-24 (« Plus d'eau », a French song whose first 30 s came back in English) : with
        the task context, the common listening takes the transcriber's language plan — the probe
        hears the whole song — instead of letting each passage detect its own."""
        self._run(self._cover())
        self.assertTrue(hasattr(self.listened[0][1].get('ctx'), 'ensure_model'))

    def test_lyrics_already_there_are_never_rewritten(self):
        """C'est ce qui garde une correction de l'utilisateur. Depuis le 2026-11-08 l'entrée est
        écoutée quand même : ses paroles HORODATÉES vont sous les notes de la partition."""
        gen = self._run(self._cover(lyrics='[Verse]\nmes paroles corrigées'))
        self.assertEqual('[Verse]\nmes paroles corrigées', gen.lyrics)
        self.assertEqual(['song.mp3'], [name for name, _ in self.listened])
        self.assertTrue(gen.input_lyrics_timed.name.endswith('.json'))

    def test_lyrics_in_the_prompt_are_not_doubled(self):
        gen = self._run(self._cover(**{'prompt': 'folk\n\n[Verse]\nla mer'}))
        self.assertEqual('', gen.lyrics)

    def test_instrumental_does_not_fill_the_field(self):
        """They would not be sung ; the timed lyrics of the input are still kept, for the score."""
        gen = self._run(self._cover(vocals=vocals.INSTRUMENTAL))
        self.assertEqual('', gen.lyrics)
        self.assertTrue(gen.input_lyrics_timed.name)

    def test_the_switch_of_the_input_lyrics_is_the_off_switch(self):
        """`extract_input_lyrics` (2026-11-08) : the same gesture as every step — a box."""
        gen = self._run(self._cover(extract_input_lyrics=False))
        self.assertEqual(('', []), (gen.lyrics, self.listened))

    def test_the_input_lyrics_need_a_music_card_not_a_singer(self):
        """2026-11-08 : the lyrics of a song can be wanted without rendering anything — the input
        is listened to under a model that does not sing (`needs=MAKES_MUSIC`)."""
        from wama.composer.tests_pipeline import CATALOGUE
        catalogue_rows(**{SCORE_MODEL: {**CATALOGUE[SCORE_MODEL], 'supports_vocals': False}})
        gen = self._run(self._cover())
        self.assertEqual(['song.mp3'], [name for name, _ in self.listened])
        self.assertTrue(gen.input_lyrics_timed.name)

    def test_the_timed_lyrics_are_words_with_their_times(self):
        """The common composition of the transcriber (`acoustic_alignment.timed_words`) : each word
        of the segment, in its interval ; without an aligner in the catalogue, the estimate stays
        and the file says why."""
        import json
        gen = self._run(self._cover())
        data = json.loads((Path(self.tmp) / gen.input_lyrics_timed.name).read_text(encoding='utf-8'))
        self.assertEqual(WORDS.split(), [w['word'] for w in data['words']])
        self.assertTrue(all(0 <= w['start'] <= w['end'] <= 5 for w in data['words']))
        self.assertEqual(('fr', 5.0), (data['language'], data['duration']))
        self.assertIn('aligneur', data['note'])

    def test_under_the_card_cut_the_ear_gets_the_source_and_its_kept_pointers(self):
        """2026-12-21, Fabien (#3199, extraite de #2764) : « la card extraite doit proposer uniquement
        la zone extraite […] sur tous les sous-process », puis « des pointages temporels virtuels,
        pas de coupes numériques de fichier ». The ear gets the SOURCE and the ranges the card keeps
        (`_heard_kept` → `transcribe_audio(kept=…)`, the transcriber's route under a cut, which
        hears only them and dates its words on the source axis — guarded by
        `transcriber.tests.tests_editor`) ; the glue writes no file of the zone, and the timed file
        says which ranges were heard."""
        import json
        kept = [[10.0, 12.0], [20.0, 25.0]]
        with mock.patch('wama.common.utils.media_cut.card_kept',
                        return_value={'kept': kept, 'duration': 30.0, 'kept_duration': 7.0}), \
                mock.patch('wama.common.utils.audio_decode.write_kept',
                           side_effect=AssertionError('no digital cut of the file')):
            gen = self._run(self._cover())
        self.assertEqual([('song.mp3', kept)],
                         [(name, kwargs.get('kept')) for name, kwargs in self.listened],
                         'the SOURCE, with the pointers of what the card keeps')
        data = json.loads((Path(self.tmp) / gen.input_lyrics_timed.name).read_text(encoding='utf-8'))
        self.assertEqual(kept, data['kept'])

    def test_without_a_cut_the_ear_gets_the_whole_file_and_no_pointers(self):
        """The counter-case : a card that keeps everything is heard as before."""
        gen = self._run(self._cover())
        self.assertEqual([('song.mp3', None)],
                         [(name, kwargs.get('kept')) for name, kwargs in self.listened])
        import json
        data = json.loads((Path(self.tmp) / gen.input_lyrics_timed.name).read_text(encoding='utf-8'))
        self.assertNotIn('kept', data)

    def test_a_song_without_words_leaves_the_field_empty_and_goes_on(self):
        self.heard = []
        gen = self._run(self._cover())
        self.assertEqual('', gen.lyrics)
        self.assertEqual('SUCCESS', gen.status)

    def test_an_ear_that_fails_does_not_hold_the_song_back(self):
        self.ear_error = RuntimeError('no ear')
        gen = self._run(self._cover())
        self.assertEqual('SUCCESS', gen.status, 'optional: the render still plays')
        self.assertEqual(JOB_FAILURE, self._states(gen)['extract_lyrics'])
        self.assertEqual([EAR], self.unloaded, 'released even on failure')

    def test_what_the_model_sang_by_itself_reaches_the_field(self):
        """Seconde demande : le modèle génère ses paroles lui-même, elles rejoignent le champ.
        « Paroles chantées » est une case depuis le 2026-11-08 (toujours proposée)."""
        gen = self._run(self._generation(extract_rendered_lyrics=True))
        self.assertEqual(f'[Verse]\n{WORDS}', gen.lyrics)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['rendered_lyrics'])
        self.assertTrue(self.listened[0][0].endswith('.wav'), 'the RENDER is what is listened to')
        self.assertTrue(gen.rendered_lyrics_timed.name, 'its timed words, for the played score')

    def test_the_sung_lyrics_are_heard_even_when_lyrics_were_given_to_compare(self):
        """2026-11-08, Fabien : « toujours proposées » — what was SUNG is compared with what was
        asked : listened to even when the field holds lyrics, which are never rewritten."""
        gen = self._run(self._generation(extract_rendered_lyrics=True, lyrics='[Verse]\ndemandées'))
        self.assertEqual('[Verse]\ndemandées', gen.lyrics)
        self.assertTrue(gen.rendered_lyrics_timed.name)

    def test_unticked_the_sung_lyrics_are_not_listened_to(self):
        gen = self._run(self._generation())
        self.assertEqual(([], ''), (self.listened, gen.lyrics))

    def test_writing_them_does_not_stale_the_render_they_come_from(self):
        """Sans cela la card serait « périmée » par ses propres paroles, et ▶ rejouerait le morceau."""
        gen = self._run(self._generation(extract_rendered_lyrics=True))
        patches = self._patches()
        for patch in patches:
            patch.start()
        try:
            self.assertEqual(set(), PIPELINE.refresh(gen))
        finally:
            for patch in patches:
                patch.stop()

    def test_better_times_on_the_same_words_do_not_ask_for_the_song_again(self):
        """2026-12-04: the render sings the words, it never reads their times. Listening again to the
        input gave the same words at better times, and the whole song was said to be out of date ;
        OTHER words still say so."""
        gen = self._run(self._cover(lyrics='mes paroles'))
        first = (Path(self.tmp) / gen.input_lyrics_timed.name).read_bytes()
        for words, out_of_date in ((WORDS, False), (WORDS + ' la la la', True)):
            self.heard = [_segment(1, 4, words)]
            gen = self._run(gen, 'extract_lyrics')
            self.assertNotEqual(first, (Path(self.tmp) / gen.input_lyrics_timed.name).read_bytes())
            with self.subTest(words=words):
                self.assertEqual(out_of_date, self._states(gen)['render'] == JOB_STALE)

    def test_the_score_is_fitted_to_the_song_before_the_words_are_placed(self):
        """Le temps nominal d'une partition n'est pas celui du morceau : 5,5 s tombe dans l'intro
        muette de la partition (24 s), mais dans le couplet d'un morceau de 12 s."""
        self.heard = [_segment(5, 6, WORDS)]
        patches = self._patches()
        for patch in patches:
            patch.start()
        try:
            with mock.patch('wama.common.utils.media_probe.probe_media', return_value={'duration': 12.0}), \
                    mock.patch.object(tasks, '_score_sections', return_value=SECTIONS):
                place = str(Path(self.tmp) / 'lyrics.json')
                ctx = mock.Mock(ensure_model=lambda key: key,
                                output_place=lambda ext, **kw: ('lyrics.json', place))
                got = tasks._heard_lyrics(self._cover(), ctx, 'song.mp3', score='s.abc',
                                          field='input_lyrics_timed')
        finally:
            for patch in patches:
                patch.stop()
        self.assertEqual(f'[Verse]\n{WORDS}', got['fields']['lyrics'])

    def test_a_cover_heard_once_does_not_listen_twice(self):
        self._run(self._cover())
        self.assertEqual(['song.mp3'], [name for name, _kwargs in self.listened])

    def test_lyrics_written_by_the_llm_are_kept_and_nothing_is_listened_to(self):
        """« Chanson » sans paroles : écrites par l'étape « Écrire les paroles » (2026-11-08)."""
        with mock.patch('wama.common.utils.app_metadata.write_lyrics_for', return_value='[Verse]\nécrites'):
            gen = self._run(self._generation(vocals=vocals.SONG))
        self.assertEqual('[Verse]\nécrites', gen.lyrics)
        self.assertEqual([], self.listened)

    def test_unticked_input_lyrics_do_not_starve_the_writing_of_its_prompt(self):
        """The prompt is a card entry (`app_modes.INPUT_TYPES`) : the box of the input lyrics, cut,
        never leaves « Écrire les paroles » without its instruction (2026-11-08)."""
        with mock.patch('wama.common.utils.app_metadata.write_lyrics_for', return_value='[Verse]\nécrites'):
            gen = self._run(self._generation(vocals=vocals.SONG, extract_input_lyrics=False))
        self.assertEqual('[Verse]\nécrites', gen.lyrics)
        self.assertEqual(JOB_SUCCESS, self._states(gen)['write_lyrics'])


class TheSettingIsDeclaredLikeItsSiblingsTest(SimpleTestCase):

    def test_the_model_of_the_ear_is_a_card_setting_with_its_auto(self):
        from wama.composer.params import PARAMS
        from wama.composer.utils.model_choice import LYRICS_RESOLUTION, LYRICS_TASK
        (param,) = [p for p in PARAMS if p.name == 'lyrics_model']
        self.assertEqual(({'task': LYRICS_TASK}, True, LYRICS_RESOLUTION),
                         (param.options_query, param.options_auto, param.options_resolution))
        self.assertEqual('auto', ComposerGeneration().lyrics_model)

    def test_the_draw_hears_singing_first_not_speech(self):
        """Mesuré sur 3 chansons : Whisper invente, Qwen3-ASR entend. L'inverse du describer."""
        from wama.composer.utils.model_choice import LYRICS_RESOLUTION
        self.assertEqual('qwen', LYRICS_RESOLUTION['priority'][0])
        self.assertLess(LYRICS_RESOLUTION['priority'].index('qwen'), LYRICS_RESOLUTION['priority'].index('whisper'))

    def test_changing_it_only_stales_the_processes_that_listen(self):
        watchers = {s.key for s in PIPELINE.specs if 'lyrics_model' in PIPELINE.watched_of(s)}
        self.assertEqual({'extract_lyrics', 'rendered_lyrics'}, watchers)
