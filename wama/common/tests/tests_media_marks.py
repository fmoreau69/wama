"""PISTES AUTOMATIQUES d'un média — un producteur analyse un fichier, le commun range et rend
(2026-11-25, `common/utils/media_marks.py`, `ROUTE §10.7.14 ⑲`).

Held here, on the STATEMENTS — no producer is named :
  * a derived file with a key lives in the user's hidden folder and maps back to its original, so
    the sweep and the integrity audit count it as derived whatever its producer ;
  * every registered producer states a function of the catalogue whose output and settings are
    its own, and an analysis that resolves ;
  * the cycle is the one of every derived fact (`derived_json`) : one task per version of the
    file, « pending », « failed », « ready » read — never stored on a card ;
  * the marks are read by the COMMON reader, under its names, from tracks stated on the spot ;
  * other settings replace the stored track ; what was drawn from a file goes with it ;
  * the assistant reads them through `get_file_marks`, on its own files only ;
  * a producer with a MODEL (`ROUTE §10.7.14 ㉑`) : one analysis fills several tracks with one
    queued task, a track it leaves empty is ready and empty, it is only analysed when its track
    is asked by name, and what a card's process already computed is deposited, not recomputed.
"""
import inspect
import os
import shutil
import tempfile
from unittest import mock

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase, override_settings

from wama import tool_api as T
from wama.common.catalog import function_catalog as fc
from wama.common.catalog import marks
from wama.common.catalog.data_types import DataType
from wama.common.catalog.marks import DERIVED, InvalidTracks, Track
from wama.common.utils import media_marks as mm
from wama.common.utils import video_compat as vc

LOCMEM = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache',
                      'LOCATION': 'media-marks-tests'}}
TASK = 'wama.common.tasks.make_media_marks_task.delay'
KEY = 'witness_parts'


def witness_rows(path, gap=0.0):
    """The analysis of the witness producer : two parts, apart by its one setting."""
    if os.path.getsize(path) == 0:
        raise RuntimeError('unreadable')
    return [{'start': 0.0, 'end': 2.0, 'name': 'intro'},
            {'start': 2.0 + gap, 'end': 5.0, 'name': 'verse'}]


def _witness():
    return mm.Producer(
        track=Track(KEY, 'Parts', kind=DataType.SEGMENTS, origin=KEY, attributes=('name',),
                    gestures=('label', 'mask'), edits=DERIVED),
        natures=('audio',), detect=f'{__name__}:witness_rows')


#: A witness ANALYSIS : one pass of a « model » fills two tracks, on demand, by its own task.
PASS, BARS, TONES = 'witness_pass', 'witness_bars', 'witness_tones'


def witness_pass(path):
    """One pass, two tracks — the second one left empty by a file that says so."""
    with open(path, 'rb') as source:
        content = source.read()
    if not content:
        raise RuntimeError('unreadable')
    return {BARS: [{'start': 0.0, 'end': 2.0, 'number': 1}, {'start': 2.0, 'end': 4.0, 'number': 2}],
            TONES: [] if content.startswith(b'ATONAL') else [{'start': 0.0, 'end': 4.0, 'tone': 'C'}]}


class _WitnessTask:
    """Stand-in of the Celery task of an app (`Producer.task`)."""
    sent = []

    @classmethod
    def delay(cls, *arguments):
        cls.sent.append(arguments)


witness_task = _WitnessTask


def _witness_pass(**changed):
    stated = dict(natures=('audio',), detect=f'{__name__}:witness_pass', analysis=PASS,
                  task=f'{__name__}:witness_task', on_demand=True)
    stated.update(changed)
    return [mm.Producer(track=Track(key, label, kind=DataType.SEGMENTS, origin=key,
                                    attributes=(attribute,)), **stated)
            for key, label, attribute in ((BARS, 'Bars', 'number'), (TONES, 'Tones', 'tone'))]


def _only(test, *witnesses):
    """The registry holds the witnesses ALONE for the time of a test, whatever the apps register
    for the same nature (the structure of a song, for every audio) — and gets them back after."""
    mm.producers()                      # the apps have registered : the patch restores them all
    patch = mock.patch.dict(mm._PRODUCERS, clear=True)
    patch.start()
    test.addCleanup(patch.stop)
    for producer in witnesses:
        mm.register_producer(producer)


class KeyedDerivedPathTest(SimpleTestCase):

    def test_a_keyed_file_lives_in_the_hidden_folder_and_maps_back_to_its_original(self):
        for original, stored in (
                ('users/7/converter/input/clip.mp4',
                 'users/7/.preview/converter/input/clip.mp4.shots.marks.json'),
                ('system_assets/song.wav', '.preview/system_assets/song.wav.shots.marks.json')):
            self.assertEqual(stored, vc.derived_rel(original, vc.keyed_suffix('shots')))
            self.assertEqual(original, vc.original_of_copy(stored))

    def test_every_keyed_family_maps_back_and_leaves_with_its_original(self):
        for family in vc.KEYED_SUFFIXES:
            with self.subTest(family=family), tempfile.TemporaryDirectory() as root, \
                    override_settings(MEDIA_ROOT=root):
                stored = vc.derived_rel('users/7/a/b.trip', vc.keyed_suffix('parts', family))
                self.assertEqual('users/7/a/b.trip', vc.original_of_copy(stored))
                path = os.path.join(root, stored)
                os.makedirs(os.path.dirname(path))
                open(path, 'w').close()
                self.assertTrue(vc.drop_playback_copy('users/7/a/b.trip'))
                self.assertFalse(os.path.exists(path))

    def test_a_key_is_an_identifier_and_anything_else_is_not_derived(self):
        with self.assertRaises(ValueError):
            vc.keyed_suffix('two words')
        self.assertEqual('', vc.original_of_copy('users/7/.preview/a/.marks.json'))
        self.assertEqual('', vc.original_of_copy('users/7/.preview/a/clip.mp4.two words.marks.json'))


class EveryProducerStatesItsFunctionTest(SimpleTestCase):
    """Generic : whatever the apps register."""

    def test_at_least_one_producer_is_registered_by_the_apps(self):
        self.assertTrue(mm.producers(), 'no app registers a producer of automatic tracks')

    def test_each_one_states_a_function_whose_output_and_settings_are_its_own(self):
        for key, producer in mm.producers().items():
            with self.subTest(producer=key):
                spec = fc.get(producer.function)
                self.assertIsNotNone(spec, f'{key} : function « {producer.function} » not in the '
                                           f'catalogue')
                self.assertEqual(producer.track.kind, spec.outputs[0].data_type)
                self.assertIn(spec.inputs[0].data_type, producer.natures)
                detect = fc.resolve_impl(producer.detect)
                taken = set(inspect.signature(detect).parameters)
                self.assertLessEqual({p.key for p in spec.params}, taken,
                                     'a declared setting the analysis does not take')
                # Ce que la piste déclare est ce que la fonction dit produire.
                self.assertLessEqual(set(producer.track.carried()),
                                     set(spec.outputs[0].produced_fields))
                # La fonction lancée (un nœud du Studio) prend son port d'entrée et l'appelant.
                job = set(inspect.signature(fc.resolve_impl(spec.impl)).parameters)
                self.assertLessEqual({spec.inputs[0].key, 'user_id'}, job)
                # Une analyse qui ne tourne pas sur la file commune nomme une tâche qui existe.
                if producer.task:
                    self.assertTrue(callable(getattr(fc.resolve_impl(producer.task), 'delay', None)),
                                    f'{key} : « {producer.task} » is no task')

    def test_a_segment_track_a_card_cuts_offers_the_common_gestures(self):
        """Whatever the apps register (2026-12-14, Fabien : « un fonctionnement universel ») : a
        segment track of a file that a card cuts offers the same gestures — the shots of a video
        could be reordered and not retimed, the parts of a song the other way round."""
        from wama.common.catalog.marks import CUT_GESTURES, DERIVED
        cut = [key for key, producer in mm.producers().items() if producer.track.edits == DERIVED]
        self.assertTrue(cut, 'no producer offers a track a card can cut')
        for key in cut:
            with self.subTest(producer=key):
                self.assertEqual(tuple(sorted(CUT_GESTURES)), mm.producers()[key].track.gestures)

    def test_the_tracks_of_one_analysis_are_one_pass(self):
        """Whatever the apps register : the producers that name the same analysis share what
        makes it one pass — and a model is never run by merely listing the tracks of a file."""
        shared = {}
        for producer in mm.producers().values():
            if producer.analysis:
                shared.setdefault(producer.analysis, []).append(producer)
        for name, mates in shared.items():
            with self.subTest(analysis=name):
                self.assertEqual(1, len({(p.detect, p.task, p.natures, p.function, p.on_demand)
                                         for p in mates}))
                self.assertEqual(1, len({p.derived.name for p in mates}), 'one queue mark')
                self.assertEqual(len(mates), len({p.derived.suffix for p in mates}),
                                 'one stored file per track')
        for key, producer in mm.producers().items():
            if producer.task:
                with self.subTest(producer=key):
                    self.assertTrue(producer.on_demand,
                                    'an analysis on the queue of an app is asked, never automatic')

    def test_the_registry_of_tracks_lists_what_the_producers_fill(self):
        from wama.common import registries
        entries = registries.get('tracks').entries()
        self.assertEqual(len(mm.producers()),
                         sum(1 for entry in entries.values() if entry['model'] == 'media'))
        for key, producer in mm.producers().items():
            with self.subTest(producer=key):
                app = fc.spec_app(fc.get(producer.function))
                self.assertEqual(
                    {'app': app, 'model': 'media', **marks.describe(producer.track),
                     'natures': list(producer.natures), 'function': producer.function,
                     'analysis': producer.analysis, 'on_demand': producer.on_demand},
                    entries[f'{app}.media.{key}'])

    def test_the_settings_of_an_analysis_go_through_the_declared_function(self):
        """The common door of a function : a number out of its declared bounds is bounded, an
        unreadable one is refused by name — before any analysis (the media need not exist)."""
        samples = {'video': 'clip.mp4', 'audio': 'song.wav', 'image': 'photo.png'}
        for key, producer in mm.producers().items():
            bounded = [p for p in fc.get(producer.function).params if p.max is not None]
            name = samples.get(producer.natures[0])
            if not bounded or not name:
                continue
            setting = bounded[0]
            with self.subTest(producer=key):
                self.assertEqual({setting.key: setting.max},
                                 mm._checked_params(producer, {setting.key: setting.max + 1}))
                with self.assertRaisesRegex(ValueError, setting.key):
                    mm.make_media_marks(f'users/0/nowhere/{name}', key,
                                        {setting.key: 'not a number'})

    def test_an_incoherent_statement_is_refused_when_registered(self):
        good = _witness()
        for name, bad in (
                ('a source', mm.Producer(track=Track(KEY, 'P', source='rows'), natures=('audio',),
                                         detect=good.detect)),
                ('no nature', mm.Producer(track=good.track, natures=(), detect=good.detect)),
                ('unknown nature', mm.Producer(track=good.track, natures=('smell',),
                                               detect=good.detect)),
                ('a key that is no identifier',
                 mm.Producer(track=Track('two words', 'P'), natures=('audio',), detect=good.detect)),
                ('a detect that is no path', mm.Producer(track=good.track, natures=('audio',),
                                                         detect='nowhere'))):
            with self.subTest(case=name), self.assertRaises(InvalidTracks):
                mm.register_producer(bad)
        self.assertNotIn(KEY, mm.producers())

    def test_a_twin_never_takes_the_key_of_the_real_app(self):
        """2026-12-14 : a sandbox twin registers the producers of its source under the SAME keys
        (its `functions.py` is its source's) ; loaded after it, it held them — the shots of every
        video were computed by `converter_01`'s copy. The real app keeps its key, whatever the
        order ; between two apps, the last one still wins."""
        from dataclasses import replace
        real = _witness()
        twin = replace(real, detect='wama.converter_01.utils.shots:detect_shots')
        other = replace(real, detect='wama.composer.utils.music_marks:analyse')
        with mock.patch('wama.common.sandbox.sandbox_labels', return_value=['converter_01']):
            _only(self, real)
            self.assertIs(real, mm.register_producer(twin))
            self.assertIs(real, mm.producers()[KEY], 'loaded after the app, the twin keeps out')
            _only(self, twin, real)
            self.assertIs(real, mm.producers()[KEY], 'loaded before it, the app takes its key back')
            mm.register_producer(other)
            self.assertIs(other, mm.producers()[KEY], 'between real apps, the last one')


@override_settings(CACHES=LOCMEM)
class MediaMarksServiceTest(TestCase):

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        _only(self, _witness())
        self.rel = 'users/7/composer/input/song.wav'
        self._write(self.rel, b'RIFF-not-really-audio')

    def _abs(self, rel):
        return os.path.join(self.root, rel)

    def _write(self, rel, content):
        os.makedirs(os.path.dirname(self._abs(rel)), exist_ok=True)
        with open(self._abs(rel), 'wb') as out:
            out.write(content)

    def _state(self, **kwargs):
        with mock.patch(TASK) as delay, self.captureOnCommitCallbacks(execute=True):
            state = mm.marks_state(self.rel, **kwargs)
        return state[KEY], delay

    def test_a_media_of_another_nature_has_no_automatic_track(self):
        self._write('users/7/notes.txt', b'x')
        self.assertEqual((), mm.media_tracks('users/7/notes.txt'))
        self.assertEqual({}, mm.marks_state('users/7/notes.txt'))

    def test_the_first_ask_queues_one_task_per_version_and_says_pending(self):
        state, delay = self._state()
        self.assertEqual({'status': 'pending'}, state)
        delay.assert_called_once_with(self.rel, KEY)
        state, again = self._state()
        self.assertEqual({'status': 'pending'}, state)
        again.assert_not_called()
        # La piste est là, vide, tant que l'analyse n'a pas tourné.
        self.assertEqual({KEY: []}, mm.read_media_tracks(self.rel))

    def test_the_marks_are_read_by_the_common_reader_until_the_original_is_replaced(self):
        self.assertTrue(mm.make_media_marks(self.rel, KEY))
        state, _delay = self._state()
        self.assertEqual({'status': 'ready', 'count': 2, 'start': 0.0, 'end': 5.0, 'params': {}},
                         state)
        tracks = mm.media_tracks(self.rel)
        self.assertEqual(
            [{'start': 0.0, 'end': 2.0, 'origin': KEY, 'name': 'intro'},
             {'start': 2.0, 'end': 5.0, 'origin': KEY, 'name': 'verse'}],
            marks.read_track(self.rel, KEY, tracks))
        said = marks.outline(self.rel, tracks)[KEY]
        self.assertEqual((2, DERIVED, ['label', 'mask']),
                         (said['count'], said['edits'], said['gestures']))
        _span, inside = marks.read_span(self.rel, 2.5, 3.0, tracks=tracks)
        self.assertEqual([1], [entry['rank'] for entry in inside[KEY]])
        self.assertEqual('Parts — 2 sur 0:05', mm.summary(self.rel, KEY))
        stored = self._abs(mm.producers()[KEY].derived.rel(self.rel))
        later = os.path.getmtime(stored) + 10
        os.utime(self._abs(self.rel), (later, later))
        state, delay = self._state()
        self.assertEqual('pending', state['status'], 'older than its original : analysed again')
        delay.assert_called_once()
        self.assertEqual([], mm.read_media_tracks(self.rel)[KEY], 'a stale track is not served')

    def test_an_analysis_is_kept_unless_other_settings_are_asked(self):
        with mock.patch(f'{__name__}.witness_rows', side_effect=witness_rows) as analysis:
            self.assertTrue(mm.make_media_marks(self.rel, KEY))
            self.assertTrue(mm.make_media_marks(self.rel, KEY), 'idempotent')
            self.assertEqual(1, analysis.call_count)
            self.assertTrue(mm.make_media_marks(self.rel, KEY, {'gap': 0.5}))
            self.assertEqual(2, analysis.call_count)
            self.assertTrue(mm.make_media_marks(self.rel, KEY, {'gap': 0.5}))
            self.assertTrue(mm.make_media_marks(self.rel, KEY), 'no setting asked : kept')
            self.assertEqual(2, analysis.call_count)
        self.assertEqual(2.5, mm.read_media_tracks(self.rel)[KEY][1]['start'])
        self.assertEqual({'gap': 0.5}, mm.marks_state(self.rel, schedule=False)[KEY]['params'])

    def test_a_failure_is_said_while_polling_and_retried_when_a_page_opens(self):
        self._write(self.rel, b'')
        self._state()
        self.assertFalse(mm.make_media_marks(self.rel, KEY))
        state, delay = self._state()
        self.assertEqual({'status': 'failed'}, state)
        delay.assert_not_called()
        state, delay = self._state(retry_failed=True)
        self.assertEqual({'status': 'pending'}, state)
        delay.assert_called_once_with(self.rel, KEY)

    def test_a_stored_file_of_another_shape_is_not_a_track(self):
        mm.producers()[KEY].derived.store(self.rel, {'v': 0, 'rows': [1]})
        state, delay = self._state()
        self.assertEqual('pending', state['status'])
        delay.assert_called_once()
        mm.producers()[KEY].derived.store(self.rel, {'v': 0, 'marks': [{'start': 9, 'end': 9.5}]})
        self.assertTrue(mm.make_media_marks(self.rel, KEY), 'an older shape is analysed again')
        self.assertEqual(2, len(mm.read_media_tracks(self.rel)[KEY]))

    def test_an_unknown_producer_or_a_media_it_does_not_take_is_refused(self):
        with self.assertRaises(ValueError):
            mm.make_media_marks(self.rel, 'nobody')
        self._write('users/7/notes.txt', b'x')
        with self.assertRaises(ValueError):
            mm.make_media_marks('users/7/notes.txt', KEY)

    def test_nothing_is_analysed_or_stored_outside_the_media(self):
        """Every door that takes a path goes through the common guard of the media
        (`media_paths.resolve_under_media_root`) : absolute or relative, it stays inside."""
        self.assertEqual(self.rel, mm.media_rel(self._abs(self.rel)))
        self.assertEqual(self.rel, mm.media_rel(self.rel.replace('/', '\\')))
        for outside in ('../outside/song.wav', os.path.join(os.path.dirname(self.root), 'song.wav'),
                        'users/7/../../../song.wav', ''):
            with self.subTest(path=outside):
                self.assertEqual('', mm.media_rel(outside))
                with self.assertRaises(ValueError):
                    mm.make_media_marks(outside, KEY)
        self.assertTrue(mm.make_media_marks(self._abs(self.rel), KEY), 'its absolute path is it')
        self.assertEqual(2, len(mm.read_media_tracks(self.rel)[KEY]))

    def test_the_task_makes_what_the_service_makes(self):
        from wama.common.tasks import make_media_marks_task
        self.assertTrue(make_media_marks_task.run(self.rel, KEY))
        self.assertEqual(2, len(mm.read_media_tracks(self.rel)[KEY]))

    def test_the_marks_go_with_their_original_and_the_sweep_knows_them(self):
        mm.make_media_marks(self.rel, KEY)
        stored = self._abs(mm.producers()[KEY].derived.rel(self.rel))
        self.assertTrue(os.path.exists(stored))
        self.assertEqual({'seen': 1, 'removed': 0}, vc.sweep_orphan_playback_copies())
        self.assertTrue(vc.drop_playback_copy(self.rel), 'what was drawn from a file goes with it')
        self.assertFalse(os.path.exists(stored))
        mm.make_media_marks(self.rel, KEY)
        os.remove(self._abs(self.rel))
        self.assertEqual({'seen': 1, 'removed': 1}, vc.sweep_orphan_playback_copies())


@override_settings(CACHES=LOCMEM)
class SharedAnalysisTest(TestCase):
    """A producer with a MODEL : one pass for several tracks, asked — or deposited by the process
    of a card that already ran it."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        _only(self, *_witness_pass())
        _WitnessTask.sent = []
        self.user = get_user_model().objects.create_user('pass_owner', password='x')
        self.rel = f'users/{self.user.pk}/composer/input/song.wav'
        self._write(b'RIFF-not-really-audio')

    def _write(self, content):
        path = os.path.join(self.root, self.rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as out:
            out.write(content)

    def _state(self, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            return mm.marks_state(self.rel, **kwargs)

    def test_listing_the_tracks_never_runs_the_model_and_asking_one_queues_one_pass(self):
        self.assertEqual({BARS: {'status': 'none', 'on_demand': True},
                          TONES: {'status': 'none', 'on_demand': True}},
                         self._state(retry_failed=True))
        self.assertEqual([], _WitnessTask.sent, 'a listing occupies no graphics card')
        state = self._state(asked=(TONES,))
        self.assertEqual({'status': 'pending'}, state[TONES])
        self.assertEqual([(self.rel, TONES)], _WitnessTask.sent, 'on the queue of its app')
        # La passe est UNE : l'autre piste la sait en file, et la demander n'en lance pas une autre.
        self.assertEqual('pending', self._state(asked=(BARS,))[BARS]['status'])
        self.assertEqual(1, len(_WitnessTask.sent))

    def test_one_pass_fills_every_track_of_the_analysis(self):
        with mock.patch(f'{__name__}.witness_pass', side_effect=witness_pass) as analysis:
            self.assertTrue(mm.make_media_marks(self.rel, TONES))
            self.assertTrue(mm.make_media_marks(self.rel, BARS), 'already there')
            self.assertEqual(1, analysis.call_count)
        read = mm.read_media_tracks(self.rel)
        self.assertEqual(([1, 2], ['C']), ([m['number'] for m in read[BARS]],
                                          [m['tone'] for m in read[TONES]]))
        state = self._state()
        self.assertEqual(('ready', 2, 'ready', 1), (state[BARS]['status'], state[BARS]['count'],
                                                    state[TONES]['status'], state[TONES]['count']))
        self.assertEqual([], _WitnessTask.sent)

    def test_a_track_the_pass_leaves_empty_is_ready_and_empty(self):
        self._write(b'ATONAL')
        self.assertTrue(mm.make_media_marks(self.rel, TONES), 'analysed : nothing to find')
        state = self._state(asked=(TONES, BARS))
        self.assertEqual(('ready', 0, 2), (state[TONES]['status'], state[TONES]['count'],
                                           state[BARS]['count']))
        self.assertEqual([], _WitnessTask.sent, 'an empty track is not analysed again')

    def test_a_pass_that_finds_nothing_at_all_is_a_failure_of_every_track(self):
        self._write(b'')
        self.assertFalse(mm.make_media_marks(self.rel, BARS))
        state = self._state(asked=(BARS, TONES))
        self.assertEqual({'failed'}, {state[BARS]['status'], state[TONES]['status']})
        self.assertEqual([], _WitnessTask.sent)
        self.assertEqual('pending', self._state(asked=(TONES,), retry_failed=True)[TONES]['status'])
        self.assertEqual([(self.rel, TONES)], _WitnessTask.sent)

    def test_what_a_process_already_computed_is_deposited_not_computed_again(self):
        found = {BARS: [{'start': 0.0, 'end': 3.0, 'number': 1}], TONES: []}
        with mock.patch(f'{__name__}.witness_pass') as analysis:
            self.assertTrue(mm.deposit(self.rel, PASS, found))
            self.assertTrue(mm.make_media_marks(self.rel, TONES), 'deposited : kept')
            analysis.assert_not_called()
        read = mm.read_media_tracks(self.rel)
        self.assertEqual(([1], []), ([m['number'] for m in read[BARS]], read[TONES]))
        self.assertEqual('ready', self._state()[TONES]['status'])
        # Rien à ranger, une analyse que personne ne déclare, un média absent : rien, sans lever.
        self.assertFalse(mm.deposit(self.rel, PASS, {BARS: [], TONES: []}))
        self.assertFalse(mm.deposit(self.rel, PASS, None))
        self.assertFalse(mm.deposit(self.rel, 'nobody', found))
        self.assertFalse(mm.deposit(f'users/{self.user.pk}/nowhere.wav', PASS, found))
        self.assertFalse(mm.deposit(f'users/{self.user.pk}/notes.txt', PASS, found))

    def test_a_pass_that_could_not_start_is_said_failed(self):
        self._state(asked=(BARS,))
        mm.mark_failed(self.rel, BARS)
        self.assertEqual('failed', self._state(asked=(BARS,))[BARS]['status'])
        mm.mark_failed(self.rel, 'nobody')      # ne lève jamais

    def test_the_tracks_of_one_analysis_must_state_the_same_pass(self):
        other = _witness_pass(detect=f'{__name__}:witness_rows')[0]
        with self.assertRaisesRegex(InvalidTracks, PASS):
            mm.register_producer(other)
        for bad in (_witness_pass(task='nowhere')[0], _witness_pass(analysis='two words')[0]):
            with self.assertRaises(InvalidTracks):
                mm.register_producer(bad)
        self.assertEqual(f'{__name__}:witness_pass', mm.producers()[BARS].detect)

    def test_the_assistant_lists_them_as_on_demand_and_runs_the_one_it_names(self):
        with self.captureOnCommitCallbacks(execute=True):
            answer = T.execute_tool('get_file_marks', {'file_path': self.rel}, self.user)
        self.assertEqual([(BARS, 'none', True), (TONES, 'none', True)],
                         [(t['key'], t['status'], t.get('on_demand')) for t in answer['tracks']])
        self.assertEqual([], _WitnessTask.sent)
        with self.captureOnCommitCallbacks(execute=True):
            answer = T.execute_tool('get_file_marks', {'file_path': self.rel, 'track': BARS},
                                    self.user)
        self.assertEqual(('pending', BARS), (answer['status'], answer['track']))
        self.assertEqual([(self.rel, BARS)], _WitnessTask.sent)
        mm.make_media_marks(self.rel, BARS)
        answer = T.execute_tool('get_file_marks', {'file_path': self.rel}, self.user)
        self.assertEqual([('ready', None), ('ready', None)],
                         [(t['status'], t.get('on_demand')) for t in answer['tracks']])


@override_settings(CACHES=LOCMEM)
class ArrivalAndFaceTest(TestCase):
    """2026-11-26 (Fabien : « on analyse à l'ajout de la card », un média généré « dès qu'il est
    généré », et « la piste doit suivre le média concerné par la preview ») : a file a card STORES
    queues its rules — and the model analyses its app asks for —, whatever the way it came ; the
    face of the preview that shows a file carries that file's tracks and its main one."""

    RULE = 'witness_cuts'

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        rule = mm.Producer(track=Track(self.RULE, 'Cuts', kind=DataType.SEGMENTS, origin=self.RULE,
                                       main=True),
                           natures=('video',), detect=f'{__name__}:witness_rows')
        _only(self, rule, *_witness_pass(apps=('imager',)))
        _WitnessTask.sent = []
        self.user = get_user_model().objects.create_user('arrival_owner', password='x')

    def _file(self, rel, content=b'not really a media'):
        path = os.path.join(self.root, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'wb') as out:
            out.write(content)
        return rel

    def test_a_rule_runs_at_arrival_and_a_model_only_for_the_apps_that_ask_it(self):
        video = self._file('users/7/imager/output/clip.mp4')
        song = self._file('users/7/imager/input/song.wav')
        with mock.patch(TASK) as delay, self.captureOnCommitCallbacks(execute=True):
            self.assertEqual([self.RULE], mm.schedule_on_arrival(video, 'converter'))
            self.assertEqual([], mm.schedule_on_arrival(song, 'transcriber'),
                             'a model analysis is not run for an app that does not ask it')
            self.assertEqual([BARS], mm.schedule_on_arrival(song, 'imager'),
                             'one pass for its two tracks, queued under the first')
            self.assertEqual([], mm.schedule_on_arrival(video, 'converter'), 'once per version')
        delay.assert_called_once_with(video, self.RULE)
        self.assertEqual([(song, BARS)], _WitnessTask.sent, 'one pass, on the queue of its app')
        self.assertEqual([], mm.schedule_on_arrival('users/7/notes.txt', 'imager'))
        self.assertEqual([], mm.schedule_on_arrival('../outside/clip.mp4', 'imager'))

    def test_a_card_that_stores_a_media_file_queues_its_analysis_whatever_the_way(self):
        from wama.imager.models import ImageGeneration
        card = ImageGeneration.objects.create(user=self.user, prompt='x')
        video = self._file(f'users/{self.user.pk}/imager/output/clip.mp4')
        with mock.patch(TASK) as delay, \
                mock.patch('wama.common.tasks.make_playback_copy_task.delay'), \
                self.captureOnCommitCallbacks(execute=True):
            card.output_video.name = video
            card.save()                                  # a result rendered
            card.save(update_fields=['prompt'])          # a progress : nothing more
        delay.assert_called_once_with(video, self.RULE)

    def test_the_face_of_a_file_carries_its_tracks_and_its_main_one(self):
        video = self._file('users/7/imager/output/clip.mp4')
        with mock.patch(TASK), self.captureOnCommitCallbacks(execute=True):
            said = mm.face_marks(video)
        self.assertEqual((video, self.RULE), (said['file'], said['main']))
        self.assertEqual([(self.RULE, 'pending', True)],
                         [(t['key'], t['status'], t['main']) for t in said['tracks']])
        mm.make_media_marks(video, self.RULE)
        said = mm.face_marks(video)
        self.assertEqual([('ready', 2)], [(t['status'], t['count']) for t in said['tracks']])
        # A page that ASKS AGAIN for its face (the wave of a long sound, every 3 s) retries nothing.
        broken = self._file('users/7/imager/output/broken.mp4')
        mm.mark_failed(broken, self.RULE)
        with mock.patch(TASK), self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(['failed', 'pending'],
                             [mm.face_marks(broken, retry_failed=retry)['tracks'][0]['status'] for retry in (False, True)])
        song = self._file('users/7/imager/input/song.wav')
        said = mm.face_marks(song)
        self.assertEqual('', said['main'], 'no main track stated for this nature')
        self.assertEqual({True}, {t.get('on_demand') for t in said['tracks']})
        self.assertEqual([], _WitnessTask.sent, 'a face that opens does not run a model')
        self.assertEqual({}, mm.face_marks('users/7/notes.txt'))
        # 2026-12-01 (Fabien : the Composer's tracks at 0 under a Transcriber's input, « décorrélées
        # de l'usage ») : a card's face shows a model analysis only to the app that asks it
        # (`Producer.apps`), or once it was analysed — the rule tracks always.
        self.assertTrue(mm.face_marks(song, app='imager')['tracks'])
        self.assertEqual({}, mm.face_marks(song, app='transcriber'), 'not asked, not analysed')
        self.assertEqual([self.RULE],
                         [t['key'] for t in mm.face_marks(video, app='transcriber')['tracks']])

    def test_one_main_track_per_nature_and_apps_only_for_a_model(self):
        rival = mm.Producer(track=Track('witness_other', 'Other', kind=DataType.SEGMENTS,
                                        origin='o', main=True),
                            natures=('video',), detect=f'{__name__}:witness_rows')
        with self.assertRaisesRegex(InvalidTracks, self.RULE):
            mm.register_producer(rival)
        asking = mm.Producer(track=Track('witness_asked', 'Asked', kind=DataType.SEGMENTS,
                                         origin='a'),
                             natures=('video',), detect=f'{__name__}:witness_rows', apps=('x',))
        with self.assertRaisesRegex(InvalidTracks, 'apps'):
            mm.register_producer(asking)


class TheAppsStateTheMainTrackOfTheirMediaTest(SimpleTestCase):
    """Generic, on the real registry : a video and an audio have their main track (the line the
    preview shows) — one per nature."""

    def test_one_main_track_per_nature_at_most(self):
        mains = {}
        for key, producer in mm.producers().items():
            for nature in producer.natures if producer.track.main else ():
                mains.setdefault(nature, []).append(key)
        self.assertEqual({}, {n: keys for n, keys in mains.items() if len(keys) > 1})
        self.assertLessEqual({'video', 'audio'}, set(mains), 'the natures analysed today')


@override_settings(CACHES=LOCMEM)
class GetFileMarksTest(TestCase):
    """The assistant's door : its own files, the analysis queued by the first ask."""

    def setUp(self):
        from django.core.cache import cache
        cache.clear()
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)
        media = override_settings(MEDIA_ROOT=self.root)
        media.enable()
        self.addCleanup(media.disable)
        _only(self, _witness())
        self.user = get_user_model().objects.create_user('marks_owner', password='x')
        self.rel = f'users/{self.user.pk}/temp/song.wav'
        os.makedirs(os.path.dirname(os.path.join(self.root, self.rel)))
        with open(os.path.join(self.root, self.rel), 'wb') as out:
            out.write(b'RIFF-not-really-audio')

    def _ask(self, **arguments):
        with mock.patch(TASK) as delay, self.captureOnCommitCallbacks(execute=True):
            answer = T.execute_tool('get_file_marks', {'file_path': self.rel, **arguments},
                                    self.user)
        return answer, delay

    def test_the_first_ask_lists_the_tracks_and_queues_the_analysis(self):
        answer, delay = self._ask()
        self.assertEqual(self.rel, answer['file'])
        self.assertEqual([(KEY, 'Parts', 'pending', 0)],
                         [(t['key'], t['label'], t['status'], t['count'])
                          for t in answer['tracks']])
        delay.assert_called_once_with(self.rel, KEY)
        answer, again = self._ask(track=KEY)
        self.assertEqual(('pending', KEY), (answer['status'], answer['track']))
        self.assertNotIn('marks', answer)
        again.assert_not_called()

    def test_a_ready_track_is_read_whole_or_bounded_by_pages(self):
        mm.make_media_marks(self.rel, KEY)
        answer, delay = self._ask()
        delay.assert_not_called()
        self.assertEqual([('ready', 2, 0.0, 5.0)],
                         [(t['status'], t['count'], t['start'], t['end'])
                          for t in answer['tracks']])
        answer, _delay = self._ask(track=KEY, limit=1)
        self.assertEqual(('ready', 2, 1, 1), (answer['status'], answer['total'],
                                              answer['returned'], answer['next_offset']))
        self.assertEqual('intro', answer['marks'][0]['mark']['name'])
        answer, _delay = self._ask(track=KEY, within_track=KEY, within_mark=1)
        self.assertEqual([1], [entry['rank'] for entry in answer['marks']])
        self.assertEqual({'start': 2.0, 'end': 5.0, 'track': KEY, 'rank': 1}, answer['span'])

    def test_a_failed_analysis_is_retried_by_the_next_ask(self):
        with open(os.path.join(self.root, self.rel), 'wb'):
            pass
        self._ask()
        self.assertFalse(mm.make_media_marks(self.rel, KEY))
        answer, delay = self._ask(track=KEY)
        self.assertEqual('pending', answer['status'])
        delay.assert_called_once_with(self.rel, KEY)

    def test_refusals_are_said(self):
        other = get_user_model().objects.create_user('marks_other', password='x')
        self.assertIn('error', T.execute_tool('get_file_marks', {'file_path': self.rel}, other))
        self.assertIn('error', T.get_file_marks(None, self.rel))
        notes = f'users/{self.user.pk}/temp/notes.txt'
        with open(os.path.join(self.root, notes), 'wb') as out:
            out.write(b'x')
        answer = T.execute_tool('get_file_marks', {'file_path': notes}, self.user)
        self.assertIn('audio', answer['error'], 'the natures that are analysed are named')
        answer, _delay = self._ask(track='nothing')
        self.assertIn(KEY, answer['error'])


class MediaCutTest(SimpleTestCase):
    """2026-11-29 (`ROUTE §10.7.14 ⑱`) — what a process KEEPS of an input its card cut
    (`common/utils/media_cut.py`) : the kept ranges, and the piece of ffmpeg command an engine
    puts in ITS OWN encoding to keep them end to end, picture and sound together, its filters
    after them in the same graph. No file is made. (The engines that play it on real files :
    `converter/tests_pipeline.CutEnginesTest`.)"""

    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.folder, True)

    def test_the_graph_keeps_each_range_in_both_streams_and_joins_them(self):
        """2026-12-14 : ONE input per range, opened a second before it (no seek at all when that
        is the start of the file) and read to its end, the range cut there — never one stream cut
        N times, which made ffmpeg hold in memory the frames of every range not yet joined (3.5 GB
        for two ranges of a 60 s 1080p video). The decoding threads are shared between the
        inputs."""
        from wama.common.utils import media_cut
        both = media_cut.cut_graph('src.mp4', [[0, 1], [2.5, 4]], video=True, audio=True)
        at = both.index('-filter_complex')
        threads = str(max(2, media_cut._DECODER_THREADS // 2))
        self.assertEqual(['-threads', threads, '-t', '1.000000', '-i', 'src.mp4',
                          '-threads', threads, '-ss', '1.500000', '-t', '2.500000', '-i', 'src.mp4'],
                         both[:at])
        self.assertEqual(['-map', '[v]', '-map', '[a]'], both[at + 2:])
        # Both go back by the SAME time, that of the range, and what silence the sound begins with is written (2026-12-30).
        self.assertEqual(['[0:v:0]trim=start=0.000000:end=1.000000,setpts=PTS-0.000000/TB[v0]',
                          '[0:a:0]atrim=start=0.000000:end=1.000000,asetpts=PTS-0.000000/TB,aresample=async=1:first_pts=0[a0]',
                          '[1:v:0]trim=start=1.000000:end=2.500000,setpts=PTS-1.000000/TB[v1]',
                          '[1:a:0]atrim=start=1.000000:end=2.500000,asetpts=PTS-1.000000/TB,aresample=async=1:first_pts=0[a1]',
                          '[v0][a0][v1][a1]concat=n=2:v=1:a=1[v][a]'], both[at + 1].split(';'))
        sound = media_cut.cut_graph('s.wav', [[0, 1]], video=False, audio=True)
        self.assertEqual(['-threads', str(max(2, media_cut._DECODER_THREADS)), '-t', '1.000000', '-i',
                          's.wav', '-filter_complex',
                          '[0:a:0]atrim=start=0.000000:end=1.000000,asetpts=PTS-STARTPTS[a0];'
                          '[a0]concat=n=1:v=0:a=1[a]', '-map', '[a]'], sound)
        many = media_cut.cut_graph('m.mp4', [[k, k + 0.5] for k in range(40)], video=True,
                                   audio=False)
        self.assertEqual(['2'] * 40, [many[k + 1] for k, arg in enumerate(many) if arg == '-threads'])
        for kept, streams in (([], dict(video=True, audio=True)),
                              ([[0, 1]], dict(video=False, audio=False))):
            with self.assertRaises(media_cut.CutRefused):
                media_cut.cut_graph('src.mp4', kept, **streams)

    def test_each_file_of_a_port_that_keeps_several_has_its_cut_in_the_photo(self):
        """2026-12-30 : only the first was there ; masking a passage of the second shot of a montage changed nothing."""
        from wama.common.utils import media_marks
        uses = [{'place': place, 'port': port, 'rank': rank, 'rel': place} for place, port, rank in
                (('work_file', 'work_file', 0), ('work_file.2', 'work_file', 1), ('work_file.3', 'work_file', 3), ('made', None, 0))]
        cuts = {'work_file': {'hidden': [[1, 2]], 'order': []}, 'work_file.3': {'hidden': [], 'order': [[3, 7]]},
                'made': {'hidden': [[0, 1]], 'order': []}}
        with mock.patch.object(media_marks, 'card_uses', return_value=uses), mock.patch.object(media_marks, 'card_cut_said', return_value=cuts):
            self.assertEqual({'work_file': [[1, 2]], 'work_file.4': cuts['work_file.3']}, media_marks.port_cuts(None))

    def test_the_filters_of_the_engine_follow_the_cut_in_the_same_graph(self):
        """ffmpeg refuses `-vf` / `-af` beside a graph : what the engine would filter (size,
        rotation, loudness) follows the joined ranges, and the outputs keep their names."""
        from wama.common.utils import media_cut
        both = media_cut.cut_graph('src.mp4', [[0, 1]], video=True, audio=True,
                                   video_filters=['scale=64:-2', 'hflip'],
                                   audio_filters=['loudnorm'])
        at = both.index('-filter_complex')
        self.assertEqual(['[0:v:0]trim=start=0.000000:end=1.000000,setpts=PTS-0.000000/TB[v0]',
                          '[0:a:0]atrim=start=0.000000:end=1.000000,asetpts=PTS-0.000000/TB,aresample=async=1:first_pts=0[a0]',
                          '[v0][a0]concat=n=1:v=1:a=1[cv][ca]',
                          '[cv]scale=64:-2,hflip[v]', '[ca]loudnorm[a]'], both[at + 1].split(';'))
        self.assertEqual(['-map', '[v]', '-map', '[a]'], both[at + 2:])
        sound = media_cut.cut_graph('s.wav', [[0, 1]], video=False, audio=True,
                                    video_filters=['hflip'])
        self.assertNotIn('hflip', ' '.join(sound),
                         'a filter of a stream that is not kept is not written')

    def test_a_range_of_a_compressed_sound_is_the_sound_of_the_whole_file_at_that_place(self):
        """2026-12-14 : a range read from its OWN input sounds like the same place of the file
        decoded without a cut — an AAC decoder rebuilds a sample with the block before it, so the
        input opens a second early (`PREROLL_S`) ; and an input opened at the very start of the
        file does not seek at all (`-ss 0` alone changes the start of an AAC sound). Measured
        before : up to 0.08 apart on the first samples of a range. A WINDOW (`decode_window`) opens
        by the same rule (`media_cut.range_input`), resampled before it is trimmed : measured
        before, up to 0.57 apart (MP3) on the first samples of a window."""
        import subprocess

        import numpy as np
        from wama.common.utils.audio_decode import decode_kept, decode_window
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        if not get_ffmpeg_exe():
            self.skipTest('ffmpeg absent')
        path = os.path.join(self.folder, 'tone.m4a')
        subprocess.run([get_ffmpeg_exe(), '-nostdin', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                        'sine=frequency=440:sample_rate=48000:duration=6', '-c:a', 'aac', path],
                       check=True)
        whole, _rate = decode_window(path, 48000, 0.0, None)
        for low, high in ((2.0, 3.0), (3.37, 4.0), (0.0, 0.5), (0.5, 1.0)):
            piece = decode_kept(path, 48000, [[low, high]])[0]
            place = whole[round(low * 48000):round(high * 48000)]
            self.assertEqual(len(place), len(piece), (low, high))
            self.assertLess(float(np.abs(place - piece).max()), 1e-3, (low, high))
        # The window, at another rate than the file's : the same place of the whole file. A RICH
        # sound (a pure tone hides the edge of a resampler trimmed before it : 0.004 against 0.10).
        rich = os.path.join(self.folder, 'rich.m4a')
        subprocess.run([get_ffmpeg_exe(), '-nostdin', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                        "aevalsrc='0.4*sin(2*PI*440*t)+0.2*sin(2*PI*1234*t*t)':s=48000:d=6",
                        '-c:a', 'aac', rich], check=True)
        whole_16k, rate = decode_window(rich, 16000)
        for start, seconds in ((2.0, 1.0), (3.37, 1.5), (0.5, 2.0), (4.0, None)):
            window, _rate = decode_window(rich, 16000, start, seconds)
            stop = len(whole_16k) if seconds is None else round((start + seconds) * rate)
            place = whole_16k[round(start * rate):stop]
            self.assertEqual(len(place), len(window), (start, seconds))
            self.assertLess(float(np.abs(place - window).max()), 1e-2, (start, seconds))

    def _tone(self, seconds=6.0, rate=8000, layout='stereo'):
        import subprocess
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        if not get_ffmpeg_exe():
            self.skipTest('ffmpeg absent')
        path = os.path.join(self.folder, f'tone_{layout}.wav')
        subprocess.run([get_ffmpeg_exe(), '-nostdin', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                        f'sine=frequency=440:duration={seconds}:sample_rate={rate}',
                        '-ac', '2' if layout == 'stereo' else '1', path], check=True)
        return path

    def test_the_kept_sound_is_decoded_end_to_end_in_memory_with_its_channels(self):
        """2026-12-01 : an engine that reads an array (the enhancer's sound) gets what the card
        keeps, end to end, in ONE ffmpeg pass — no file ; the channels it asks for."""
        from wama.common.utils.audio_decode import decode_kept
        from wama.common.utils.media_probe import probe_audio
        path = self._tone()
        self.assertEqual((2, 8000), (probe_audio(path)['channels'], probe_audio(path)['sample_rate']))
        both = decode_kept(path, 8000, [[0.0, 1.0], [4.0, 5.5]], channels=2)
        self.assertEqual(2, both.shape[0])
        self.assertAlmostEqual(2.5 * 8000, both.shape[1], delta=80)
        self.assertEqual(1, decode_kept(path, 16000, [[1.0, 2.0]]).shape[0])
        self.assertAlmostEqual(16000, decode_kept(path, 16000, [[1.0, 2.0]]).shape[1], delta=160)

    def test_the_kept_sound_starts_where_its_first_range_starts(self):
        """Revérification of 2026-12-01 : what is decoded is exactly what is kept, in memory as in a
        written file — each range read from its own place (since 2026-12-14, one input per range,
        `media_cut.cut_graph`). A sound silent before 2 s, a tone after : keeping
        [1.0, 1.5] then [3, 4] gives half a second of silence, then the tone."""
        import subprocess

        import numpy as np
        import soundfile as sf
        from wama.common.utils.audio_decode import decode_kept, write_kept
        from wama.common.utils.ffmpeg_utils import get_ffmpeg_exe
        if not get_ffmpeg_exe():
            self.skipTest('ffmpeg absent')
        path = os.path.join(self.folder, 'late_tone.wav')
        subprocess.run([get_ffmpeg_exe(), '-nostdin', '-y', '-v', 'error', '-f', 'lavfi', '-i',
                        "aevalsrc='if(lt(t,2),0,0.5*sin(2*PI*440*t))':s=8000:d=6", path],
                       check=True)
        kept = [[1.0, 1.5], [3.0, 4.0]]
        in_memory = decode_kept(path, 8000, kept)[0]
        written, _ = sf.read(write_kept(path, kept, os.path.join(self.folder, 'late.wav')))
        for wave in (in_memory, written):
            self.assertAlmostEqual(1.5 * 8000, len(wave), delta=80)
            self.assertLess(float(np.abs(wave[:3600]).max()), 1e-3, 'the masked start is silent')
            self.assertGreater(float(np.abs(wave[4400:]).mean()), 0.1, 'then the kept tone')
        # RÉORDONNÉE (2026-12-14, `ROUTE §10.7.14 ⑳`) : la plage du ton d'abord, puis le silence —
        # chaque plage lue à sa place, dans l'ordre de la liste.
        montage = decode_kept(path, 8000, [[3.0, 4.0], [1.0, 1.5]])[0]
        self.assertAlmostEqual(1.5 * 8000, len(montage), delta=80)
        self.assertGreater(float(np.abs(montage[:7600]).mean()), 0.1, 'the tone first')
        self.assertLess(float(np.abs(montage[8400:]).max()), 1e-3, 'then the silence')

    def test_an_engine_that_reads_a_file_gets_the_kept_sound_at_its_own_rate_and_channels(self):
        """2026-12-01 : the ONE case where the cut is written (an engine that reads a file only —
        the avatarizer's) : end to end, at the source's rate and channels (`native_audio`), and an
        unreadable format is refused once for every engine, never guessed."""
        import soundfile as sf
        from unittest import mock

        from wama.common.utils import audio_decode
        path = self._tone(rate=22050)
        written = audio_decode.write_kept(path, [[0.5, 2.0], [4.0, 5.0]],
                                          os.path.join(self.folder, 'kept.wav'))
        info = sf.info(written)
        self.assertEqual((22050, 2), (info.samplerate, info.channels))
        self.assertAlmostEqual(2.5, info.duration, delta=0.02)
        with mock.patch('wama.common.utils.media_probe.probe_audio', return_value={}):
            with self.assertRaises(ValueError):
                audio_decode.native_audio(path)

    def test_a_written_cut_is_a_read_copy_in_the_common_work_folder(self):
        """2026-12-21, Fabien : no copy in WAMA, except a READ copy of a file an engine cannot read
        as it is — and « aligned on how WAMA works ». A written cut (`write_kept`), the channels or
        windows handed to a mono or bounded engine (`split_channels`, `per_channel`, `per_window`)
        are such copies : every call sits inside a `with work_dir(...)` block (outside `media/`,
        removed even on error). Eight sites made their own temporary files (`mktemp`,
        `NamedTemporaryFile`, `mkdtemp`, a `TemporaryDirectory` beside an app's output, under
        `media/`)."""
        writers = {'write_kept', 'split_channels', 'per_channel', 'per_window'}
        import ast
        from pathlib import Path

        from django.conf import settings
        root = Path(settings.BASE_DIR)
        offenders, seen = [], 0
        for tree_root in ('wama', 'wama_lab', 'wama_data'):
            for path in (root / tree_root).rglob('*.py'):
                rel = path.relative_to(root).as_posix()
                if '/tests' in rel or rel.endswith('common/utils/audio_decode.py'):
                    continue
                text = path.read_text(encoding='utf-8', errors='replace')
                if not any(name in text for name in writers):
                    continue
                parents = {}
                module = ast.parse(text)
                for node in ast.walk(module):
                    for child in ast.iter_child_nodes(node):
                        parents[child] = node
                for node in ast.walk(module):
                    if not (isinstance(node, ast.Call) and getattr(node.func, 'attr',
                            getattr(node.func, 'id', '')) in writers):
                        continue
                    seen += 1
                    up, inside = parents.get(node), False
                    while up is not None and not inside:
                        inside = isinstance(up, ast.With) and any(
                            isinstance(item.context_expr, ast.Call)
                            and getattr(item.context_expr.func, 'id', '') == 'work_dir'
                            for item in up.items)
                        up = parents.get(up)
                    if not inside:
                        offenders.append(f'{rel}:{node.lineno}')
        self.assertGreaterEqual(seen, 9, 'the scan must see the read copies')
        self.assertEqual([], offenders, 'a read copy outside the common work folder')

    def test_the_denoiser_is_bounded_by_the_window_it_gives_the_door(self):
        """2026-07-25 : DeepFilterNet took a 2 h 21 stereo file in one block — 13.7 GB of RSS, the
        GPU worker killed. Its own windowing (2026-12-01) gave way on 2026-12-16 to the door's
        (`audio_decode.per_window`, guarded with cuts by `tests_backend_contract_routing`) : the
        engine now only DECLARES its window, and the door never hands it more."""
        from wama.common.backends.audio_enhancement_base import AudioEnhancementBackend
        from wama.common.backends.audio_enhancer import DeepFilterNetBackend
        self.assertIsNone(AudioEnhancementBackend.WINDOW_SECONDS, 'the contract windows nothing')
        self.assertTrue(0 < (DeepFilterNetBackend.WINDOW_SECONDS or 0) <= 600,
                        DeepFilterNetBackend.WINDOW_SECONDS)

    def test_an_interval_goes_from_one_axis_to_the_other_split_at_a_cut(self):
        """2026-12-01 : a window (or a speaker turn) of the kept axis that spans a cut gives two
        source ranges ; source segments land on the kept axis clipped, a masked one vanishes."""
        from wama.common.utils import media_cut
        kept = [[1.0, 3.0], [5.0, 6.0]]
        self.assertEqual([[1.5, 3.0], [5.0, 5.5]], media_cut.source_ranges(kept, 0.5, 2.5))
        self.assertEqual([[5.0, 6.0]], media_cut.source_ranges(kept, 2.0))
        self.assertEqual([], media_cut.source_ranges(kept, 3.0, 4.0), 'past the kept length')
        self.assertEqual([[0.0, 1.0], [1.5, 2.0], [2.0, 2.5]],
                         media_cut.kept_spans([(0.5, 2.0), (3.2, 4.8), (2.5, 5.5)], kept))

    def test_a_probe_reads_its_windows_on_the_kept_axis(self):
        """2026-12-01 : the speech probes place their windows on the KEPT duration ; the decoder
        they are handed reads them there, across a cut, never in a masked range."""
        from wama.common.utils.audio_decode import kept_window_decoder
        path = self._tone(seconds=6.0, layout='mono')
        decode = kept_window_decoder([[0.0, 1.0], [4.0, 5.5]])
        wave, rate = decode(path, 8000, 0.5, 1.0)
        self.assertEqual(8000, rate)
        self.assertAlmostEqual(8000, len(wave), delta=80, msg='0.5 s before the cut, 0.5 s after')
        self.assertEqual(0, len(decode(path, 8000, 3.0, 1.0)[0]), 'past the kept length : nothing')
        self.assertAlmostEqual(1.5 * 8000, len(decode(path, 8000, 1.0, None)[0]), delta=80)

    def test_speaker_turns_heard_on_the_kept_sound_come_back_on_the_source_axis(self):
        """2026-12-01 : the diarization pipeline hears only the kept ranges, end to end ; a turn
        that spans the cut is split back on the source axis, where the segments are."""
        from types import SimpleNamespace
        from unittest import mock

        from wama.common.backends.pyannote_diarizer import PyannoteDiarizerBackend
        path = self._tone(seconds=6.0, layout='mono')
        heard = []

        class _Turns:
            def itertracks(self, yield_label=True):
                return [(SimpleNamespace(start=0.0, end=1.2), None, 'A'),
                        (SimpleNamespace(start=1.2, end=2.0), None, 'B')]

        def pipeline(audio, **_):
            heard.append(audio['waveform'].shape[-1] / audio['sample_rate'])
            return _Turns()
        diarizer = PyannoteDiarizerBackend()
        segments = [SimpleNamespace(start_time=0.2, end_time=0.7, speaker_id=''),
                    SimpleNamespace(start_time=4.05, end_time=4.15, speaker_id=''),
                    SimpleNamespace(start_time=4.5, end_time=4.9, speaker_id='')]
        with mock.patch.object(diarizer, 'load'):
            diarizer._pipeline = pipeline
            diarizer.diarize(path, segments, kept=[[0.0, 1.0], [4.0, 5.0]])
        self.assertAlmostEqual(2.0, heard[0], delta=0.01, msg='only the kept 2 s are heard')
        self.assertEqual(['A', 'A', 'B'], [s.speaker_id for s in segments],
                         'turn A (0–1.2 kept) is 0–1 and 4.0–4.2 of the source, B is 4.2–5.0')

    def test_a_time_goes_from_the_source_to_the_kept_axis_and_back(self):
        """2026-12-01 : an engine that reads the whole source and renders only what is kept
        places each time on the kept axis (`kept_time` — None when masked) ; one that read the
        kept ranges end to end files its dated results back on the source axis (`source_time`),
        the axis of the preview and of the marks."""
        from wama.common.utils import media_cut
        kept = [[1.0, 3.0], [5.0, 6.0]]
        self.assertEqual([(1.0, 3.0, 1.0), (5.0, 6.0, 3.0)], media_cut.kept_shifts(kept))
        for source, on_kept in ((1.0, 0.0), (2.5, 1.5), (5.0, 2.0), (5.75, 2.75)):
            with self.subTest(source=source):
                self.assertEqual(on_kept, media_cut.kept_time(source, kept))
                self.assertEqual(source, media_cut.source_time(on_kept, kept))
        for masked in (0.0, 0.99, 3.0, 4.2, 6.0, 9.0):
            with self.subTest(masked=masked):
                self.assertIsNone(media_cut.kept_time(masked, kept), 'end excluded, like trim')
        self.assertEqual(6.0, media_cut.source_time(7.5, kept), 'past the end : the last end')

    def test_what_a_card_keeps_is_read_from_its_cut_and_what_cannot_be_kept_is_said(self):
        from wama.common.tests.helpers import video_with_sound
        from wama.common.utils import media_cut, media_marks
        video_with_sound(self.folder, 'clip.mp4', 'aac')
        open(os.path.join(self.folder, 'empty.mp4'), 'wb').close()
        open(os.path.join(self.folder, 'page.png'), 'wb').close()

        def kept(rel, hidden, order=None):
            with self.settings(MEDIA_ROOT=self.folder), mock.patch.object(
                    media_marks, 'card_cut', return_value={'rel': rel, 'hidden': hidden,
                                                           **({'order': order} if order else {})}):
                return media_cut.card_kept(object(), 'work')
        said = kept('clip.mp4', [[1.0, 2.5]])
        self.assertEqual(([[0.0, 1.0], [2.5, 3.0]], 3.0, 1.5),
                         (said['kept'], round(said['duration'], 1), round(said['kept_duration'], 2)))
        self.assertEqual({}, kept('clip.mp4', []), 'nothing masked : the whole file')
        # Réordonnée (2026-12-14) : ce qui est gardé, dans l'ordre du montage — même sans masque.
        said = kept('clip.mp4', [[1.0, 2.5]], order=[[2.5, None], [0.0, 1.0]])
        self.assertEqual([[2.5, 3.0], [0.0, 1.0]], [[round(a, 2), round(b, 2)] for a, b in said['kept']])
        said = kept('clip.mp4', [], order=[[2.0, None], [0.0, 2.0]])
        self.assertEqual([[2.0, 3.0], [0.0, 2.0]], [[round(a, 2), round(b, 2)] for a, b in said['kept']],
                         'reordered, nothing masked : the order is still received')
        for rel, hidden, reason in (('clip.mp4', [[0, 9]], 'tout le fichier est masqué'),
                                    ('page.png', [[0, 1]], 'ne se coupe pas'),
                                    ('empty.mp4', [[0, 1]], 'illisible')):
            with self.subTest(rel=rel), self.assertRaisesMessage(media_cut.CutRefused, reason):
                kept(rel, hidden)
        self.assertEqual(['clip.mp4', 'empty.mp4', 'page.png'], sorted(os.listdir(self.folder)),
                         'nothing is made')
