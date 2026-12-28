"""MARKS — the events and segments of a card, read under ONE vocabulary (`catalog/marks.py`).

Step 1 of `WAMA_APP_GENERATION_ROUTE.md §10.7` (Fabien, 2026-11-24 : « aligner tout le
fonctionnement temporel de WAMA »). An app states its tracks ; one reader gives the marks under
the common names, whatever the way they are stored. No app is named in the behaviour tests ; the
last class loops over every registered statement.
"""
import ast
import copy
import json
from pathlib import Path
from types import SimpleNamespace

from django.apps import apps as django_apps
from django.conf import settings
from django.test import SimpleTestCase

from wama.common.catalog import marks
from wama.common.catalog.data_types import CANONICAL_FIELDS, DataType
from wama.common.catalog.marks import INCLUSION, PARTITION, Track


def _card(label, **values):
    return SimpleNamespace(_meta=SimpleNamespace(label_lower=label), **values)


class _Registered:
    """A statement registered for the time of a test, then removed."""

    def __init__(self, label, tracks):
        self.label, self.tracks = label, tracks

    def __enter__(self):
        marks.register_tracks(self.label, self.tracks)
        return self

    def __exit__(self, *exc):
        marks._REGISTRY.pop(self.label, None)


CALLS = []


def rows_by_path(card):
    """Read through its dotted path (`'module:function'`)."""
    CALLS.append(card)
    return card.rows


class OneReaderTest(SimpleTestCase):

    def test_a_track_is_read_under_the_common_names_whatever_the_stored_ones(self):
        tracks = (
            Track('windows', 'Windows', source='windows',
                  fields=(('start', 't_enter'), ('end', 't_exit')), attributes=('name',)),
            Track('beeps', 'Beeps', source='beeps', kind=DataType.EVENTS,
                  fields=(('time', 'ts'),), attributes=(('value', 'level'),), origin='sensor'),
        )
        card = _card('t.card',
                     windows=[{'t_enter': 2, 't_exit': 5.5, 'name': 'A', 'radius': 40},
                              SimpleNamespace(t_enter=7.0, t_exit=None, name=''),
                              {'t_enter': None, 't_exit': 3}, {'name': 'no time at all'}],
                     beeps=SimpleNamespace(all=lambda: [{'ts': 1.5, 'level': 3}, {'ts': 'x'}]))
        with _Registered('t.card', tracks):
            read = marks.read_tracks(card)
        self.assertEqual([{'start': 2.0, 'end': 5.5, 'name': 'A', 'origin': 'windows'},
                          {'start': 7.0, 'end': None, 'origin': 'windows'}], read['windows'],
                         'a row or an object ; an end that is absent is an OPEN segment ; a row '
                         'without a start is no mark ; only the stated attributes are kept')
        self.assertEqual([{'time': 1.5, 'value': 3, 'origin': 'sensor'}], read['beeps'])
        self.assertEqual(['windows', 'beeps'], list(read), 'in the stated order')
        # The names are those of the data types : what the Segmenter already reads.
        self.assertEqual(CANONICAL_FIELDS[DataType.SEGMENTS], [k for k in read['windows'][0]][:2])
        self.assertEqual(CANONICAL_FIELDS[DataType.EVENTS], [k for k in read['beeps'][0]][:1])

    def test_the_marks_of_a_track_say_their_parent_in_three_ways(self):
        tracks = (
            Track('turns', 'Turns', runs_of='lines', by='speaker'),
            Track('lines', 'Lines', source=f'{__name__}:rows_by_path',
                  fields=(('start', 'start_time'), ('end', 'end_time')),
                  attributes=('text', ('speaker', 'speaker_id')), parent='turns'),
            Track('words', 'Words', within='words', parent='lines',
                  attributes=(('text', 'word'),), origin='engine', origin_field='timing'),
            Track('notes', 'Notes', source='notes', parent='lines', parent_ref='line'),
        )
        card = _card('t.talk', rows=[
            {'start_time': 0, 'end_time': 2, 'text': 'a b', 'speaker_id': 'S1',
             'words': [{'word': 'a', 'start': 0, 'end': 1}, {'word': 'b', 'start': 1, 'end': 2,
                                                            'timing': 'estimated'}]},
            {'start_time': None, 'text': 'untimed', 'words': [{'word': 'x', 'start': 9, 'end': 9.5}]},
            {'start_time': 2.5, 'end_time': 4, 'text': 'c', 'speaker_id': 'S1', 'words': None},
            {'start_time': 4, 'end_time': 6, 'text': 'd', 'speaker_id': 'S2',
             'words': [{'word': 'd', 'start': 4.2, 'end': 5}]}],
            notes=[{'start': 0.5, 'end': 0.6, 'line': 2}, {'start': 1, 'end': 1, 'line': -1},
                   {'start': 1, 'end': 1, 'line': 9}])
        del CALLS[:]
        with _Registered('t.talk', tracks):
            read = marks.read_tracks(card)
            self.assertEqual(read['words'], marks.read_track(card, 'words'))
        self.assertEqual([{'start': 0.0, 'end': 4.0, 'origin': 'runs', 'speaker': 'S1'},
                          {'start': 4.0, 'end': 6.0, 'origin': 'runs', 'speaker': 'S2'}],
                         read['turns'], 'COMPUTED : the runs of lines of one speaker')
        self.assertEqual([0, 0, 1], [m['parent'] for m in read['lines']],
                         'by CONTAINMENT : the turn whose bounds hold its start')
        self.assertEqual([('a', 0, 'engine'), ('b', 0, 'estimated'), ('x', None, 'engine'),
                          ('d', 2, 'engine')],
                         [(m['text'], m['parent'], m['origin']) for m in read['words']],
                         'by CONSTRUCTION : the rank of its line among the lines READ — the '
                         'words of an untimed line have no parent')
        self.assertEqual([2, None, None], [m['parent'] for m in read['notes']],
                         'by REFERENCE : a rank outside the track is no parent')
        self.assertEqual(2, len(CALLS), 'one reading of the source per reading of the card')

    def test_a_track_that_was_not_stated_is_an_error_and_a_card_without_tracks_reads_empty(self):
        self.assertEqual({}, marks.read_tracks(_card('t.none')))
        self.assertEqual((), marks.tracks_of(_card('t.none')))
        with _Registered('t.one', (Track('a', 'A', source='a'),)):
            with self.assertRaises(KeyError):
                marks.read_track(_card('t.one', a=[]), 'b')


class TracksStatedOnTheSpotTest(SimpleTestCase):
    """A holder no app states tracks for — the streams of a data file — is read by the SAME reader,
    with the tracks its source states on the spot."""

    TRACKS = (Track('blocks', 'Blocks', source=lambda holder: holder['blocks']),
              Track('steps', 'Steps', source=lambda holder: holder['steps'], parent='blocks',
                    constraint=INCLUSION, attributes=('name',)))
    HOLDER = {'blocks': [{'start': 0, 'end': 10}, {'start': 10, 'end': None}],
              'steps': [{'start': 1, 'end': 2, 'name': 'a'}, {'start': 12, 'end': 30, 'name': 'b'}]}

    def test_they_are_read_and_checked_like_registered_ones(self):
        read = marks.read_tracks(self.HOLDER, self.TRACKS)
        self.assertEqual(['blocks', 'steps'], list(read))
        self.assertEqual([('a', 0), ('b', 1)], [(m['name'], m['parent']) for m in read['steps']])
        self.assertEqual(read['steps'], marks.read_track(self.HOLDER, 'steps', self.TRACKS))
        self.assertEqual([], marks.violations(self.HOLDER, 'steps', tracks=self.TRACKS))
        late = dict(self.HOLDER, steps=[{'start': 8, 'end': 11, 'name': 'c'}])
        self.assertEqual(1, len(marks.violations(late, 'steps', tracks=self.TRACKS)))
        self.assertNotIn('', marks.registered(), 'nothing was registered for it')

    def test_what_is_stated_on_the_spot_replaces_what_an_app_registered(self):
        card = _card('t.spot', rows=[{'start': 1, 'end': 2}])
        with _Registered('t.spot', (Track('rows', 'Rows', source='rows'),)):
            self.assertEqual(['rows'], list(marks.read_tracks(card)))
            self.assertEqual(['one'], list(marks.read_tracks(
                card, (Track('one', 'One', source='rows'),))))

    def test_an_incoherent_statement_is_turned_down_before_anything_is_read(self):
        read = []
        orphan = (Track('steps', 'Steps', source=lambda holder: read.append(1) or [],
                        parent='nowhere'),)
        for reading in (lambda: marks.read_tracks(self.HOLDER, orphan),
                        lambda: marks.read_track(self.HOLDER, 'steps', orphan),
                        lambda: marks.violations(self.HOLDER, 'steps', tracks=orphan)):
            with self.assertRaises(marks.InvalidTracks):
                reading()
        self.assertEqual([], read)
        with self.assertRaises(KeyError):
            marks.read_track(self.HOLDER, 'absent', self.TRACKS)


class StatedConstraintsTest(SimpleTestCase):

    def _problems(self, constraint, parents, children):
        tracks = (Track('up', 'Up', source='up'),
                  Track('down', 'Down', source='down', parent='up', constraint=constraint))
        with _Registered('t.c', tracks):
            return marks.violations(_card('t.c', up=parents, down=children), 'down')

    def test_inclusion_holds_each_mark_inside_its_parent_and_allows_gaps(self):
        up = [{'start': 0, 'end': 10}, {'start': 10, 'end': None}]
        self.assertEqual([], self._problems(INCLUSION, up, [
            {'start': 1, 'end': 3}, {'start': 6, 'end': 10.04}, {'start': 12, 'end': None}]))
        problems = self._problems(INCLUSION, up[:1], [{'start': 8, 'end': 11}, {'start': 20, 'end': 21}])
        self.assertEqual(2, len(problems), problems)
        self.assertIn('down[0]', problems[0])
        self.assertIn('aucune marque parente', problems[1])
        self.assertEqual([], self._problems('', up[:1], [{'start': 8, 'end': 11}]),
                         'no constraint stated, nothing owed')

    def test_partition_also_covers_the_parent_without_gap_nor_overlap(self):
        up = [{'start': 0, 'end': 9}]
        self.assertEqual([], self._problems(PARTITION, up, [
            {'start': 0, 'end': 4}, {'start': 4, 'end': 9}]))
        for children in ([{'start': 0, 'end': 4}, {'start': 5, 'end': 9}],        # a gap
                         [{'start': 0, 'end': 5}, {'start': 4, 'end': 9}],        # an overlap
                         [{'start': 0, 'end': 4}, {'start': 4, 'end': 8}],        # not to the end
                         [{'start': 1, 'end': 9}]):                               # not from the start
            with self.subTest(children=children):
                self.assertTrue(self._problems(PARTITION, up, children))


class IncoherentStatementsTest(SimpleTestCase):

    def test_a_statement_that_cannot_be_read_is_turned_down_when_it_is_registered(self):
        bad = {
            'twice': (Track('a', 'A', source='a'), Track('a', 'A', source='a')),
            'unknown parent': (Track('a', 'A', source='a', parent='z'),),
            'unknown axis': (Track('a', 'A', source='a', axis='colour'),),
            'not a mark': (Track('a', 'A', source='a', kind=DataType.TABLE),),
            'unknown constraint': (Track('a', 'A', source='a'),
                                   Track('b', 'B', source='b', parent='a', constraint='tight')),
            'two origins': (Track('a', 'A', source='a'),
                            Track('b', 'B', source='b', within='kids', parent='a')),
            'no origin': (Track('a', 'A'),),
            'within without parent': (Track('a', 'A', within='kids'),),
            'constraint without parent': (Track('a', 'A', source='a', constraint=INCLUSION),),
            'runs without field': (Track('a', 'A', source='a'), Track('b', 'B', runs_of='a')),
            'lineage loop': (Track('a', 'A', source='a', parent='b'),
                             Track('b', 'B', source='b', parent='a')),
            'derivation loop': (Track('a', 'A', runs_of='b', by='x'),
                                Track('b', 'B', runs_of='a', by='x')),
            'another axis than its parent': (Track('a', 'A', source='a'),
                                             Track('b', 'B', source='b', parent='a', axis='page')),
            # What the screen and the gestures have to know (`ROUTE §10.7.14`).
            'two main tracks': (Track('a', 'A', source='a', main=True),
                                Track('b', 'B', source='b', main=True)),
            'a colour without its scale': (Track('a', 'A', source='a', attributes=('kind',),
                                                 color_by='kind'),),
            'a scale without its colour': (Track('a', 'A', source='a', scale=marks.CATEGORY),),
            'an unknown scale': (Track('a', 'A', source='a', attributes=('kind',),
                                       color_by='kind', scale='rainbow'),),
            'a shade out of the severity scale': (Track('a', 'A', source='a', attributes=('kind', 'same'),
                                                        color_by='kind', scale=marks.CATEGORY,
                                                        shade_by='same'),),
            'shaded by what no mark carries': (Track('a', 'A', source='a', attributes=('level',),
                                                     color_by='level', scale=marks.SEVERITY,
                                                     steps=('low', 'mid', 'high'), shade_by='same'),),
            'coloured by what no mark carries': (Track('a', 'A', source='a', color_by='kind',
                                                       scale=marks.CATEGORY),),
            'a severity without its three steps': (Track('a', 'A', source='a', attributes=('level',),
                                                         color_by='level', scale=marks.SEVERITY,
                                                         steps=('low', 'high')),),
            'a severity with the same step twice': (Track('a', 'A', source='a', attributes=('level',),
                                                          color_by='level', scale=marks.SEVERITY,
                                                          steps=('low', 'low', 'high')),),
            'an intensity whose bounds are not numbers': (Track('a', 'A', source='a',
                                                                attributes=('gap',), color_by='gap',
                                                                scale=marks.INTENSITY,
                                                                steps=('near', 'far')),),
            'an intensity with one bound twice': (Track('a', 'A', source='a', attributes=('gap',),
                                                        color_by='gap', scale=marks.INTENSITY,
                                                        steps=(2, 2)),),
            'a category with steps': (Track('a', 'A', source='a', attributes=('kind',),
                                            color_by='kind', scale=marks.CATEGORY, steps=('x',)),),
            'steps without a scale': (Track('a', 'A', source='a', steps=(1, 2)),),
            'an unknown gesture': (Track('a', 'A', source='a', gestures=('juggle',),
                                         edits=marks.DERIVED),),
            'a changing gesture that says nowhere to go': (Track('a', 'A', source='a',
                                                                 gestures=('split',)),),
            'a place to go and nothing that changes': (Track('a', 'A', source='a',
                                                             gestures=('extract',),
                                                             edits=marks.IN_PLACE),),
            'an unknown place to go': (Track('a', 'A', source='a', gestures=('mask',),
                                             edits='elsewhere'),),
            'an attribute under a name the reader writes': (Track('a', 'A', source='a',
                                                                  attributes=('masked',)),),
            'an instant that would be split': (Track('a', 'A', source='a', kind=DataType.EVENTS,
                                                     gestures=('mask', 'split'),
                                                     edits=marks.DERIVED),),
            # Measures (`bars`, 2026-12-06) : segments that carry their number and their meter.
            'measures without their meter': (Track('a', 'A', source='a', attributes=('number',),
                                                   bars=True),),
            'measures that are instants': (Track('a', 'A', source='a', kind=DataType.EVENTS,
                                                 attributes=('number', 'meter'), bars=True),),
        }
        for case, tracks in bad.items():
            with self.subTest(case=case):
                self.assertTrue(marks.validate(tracks))
                with self.assertRaises(marks.InvalidTracks):
                    marks.register_tracks('t.bad', tracks)
        self.assertNotIn('t.bad', marks.registered(), 'nothing of it is kept')
        # A computed track may stand ABOVE the track it groups : turns over the lines they are
        # the runs of — two chains, no loop.
        self.assertEqual([], marks.validate((
            Track('turns', 'T', runs_of='lines', by='speaker'),
            Track('lines', 'L', source='rows', parent='turns', constraint=INCLUSION))))
        # Read under another common name, a stored `masked` is an attribute like any other ; and
        # `source` is no name of the reader — a segment of the Data world keeps there the origin
        # it had before its margins (`segmentation.margins`).
        self.assertEqual([], marks.validate((Track('a', 'A', source='a',
                                                   attributes=(('hidden', 'masked'), 'source')),)))
        self.assertNotIn('source', marks.RESERVED)
        # A track that is only looked at, one that only gives cards, a computed one coloured by
        # the value it groups : all coherent.
        self.assertEqual([], marks.validate((
            Track('turns', 'T', runs_of='lines', by='speaker', color_by='speaker',
                  scale=marks.CATEGORY),
            Track('lines', 'L', source='rows', parent='turns', main=True, gestures=('extract',)))))


class EveryStatedTrackTest(SimpleTestCase):
    """Generic : every app that states tracks, no app named. A new app enters by stating its own."""

    def test_two_worlds_state_their_tracks(self):
        worlds = {django_apps.get_model(label).__module__.split('.')[0]
                  for label in marks.registered()}
        self.assertGreaterEqual(len(worlds), 2, 'a brick is common once two worlds use it')

    def test_every_statement_is_coherent_and_names_what_its_model_carries(self):
        for label, tracks in marks.registered().items():
            model = django_apps.get_model(label)
            with self.subTest(model=label):
                self.assertEqual([], marks.validate(tracks))
                self.assertTrue(all(t.label for t in tracks), 'what the screen calls it')
                for track in tracks:
                    source = track.source
                    if not source:
                        continue
                    if callable(source):
                        continue
                    if ':' in source:
                        module, _, name = source.partition(':')
                        found = getattr(__import__(module, fromlist=[name]), name, None)
                        self.assertTrue(callable(found), f'{track.key} : {source}')
                    else:
                        self.assertTrue(hasattr(model, source), f'{track.key} : {label}.{source}')

    def test_every_model_names_the_one_track_of_its_segmented_line(self):
        """The temporal zone of a card shows its whole line and ONE segmented line : the app says
        which track it is, the screen never picks one (`ROUTE §10.7.14`, E1)."""
        from wama.common.sandbox import twin_source
        seen = 0
        for label, tracks in marks.registered().items():
            if twin_source(label.split('.')[0]):
                continue    # a twin replays the statement of its source, once it is regenerated
            seen += 1
            with self.subTest(model=label):
                self.assertEqual(1, sum(track.main for track in tracks))
                for track in tracks:
                    if track.color_by:
                        self.assertIn(track.color_by, track.carried())
        self.assertGreaterEqual(seen, 2, 'the apps that state, not their twins')

    def test_the_registry_of_tracks_names_every_stated_track_and_only_those(self):
        """What a surface asks (« which tracks does this kind of card carry ? ») is answered by the
        common registry, derived from the statements at each reading."""
        from wama.common import registries
        registry = registries.get('tracks')
        entries = registry.entries()
        stated = {f'{label}.{track.key}': track
                  for label, tracks in marks.registered().items() for track in tracks}
        # Les pistes qu'un PRODUCTEUR remplit sont portées par un fichier média, pas par un
        # modèle (`model` = `media`) : `tests_media_marks` les tient, ici elles se comptent.
        produced = {key for key, entry in entries.items() if entry['model'] == 'media'}
        self.assertEqual(sorted(stated), sorted(set(entries) - produced))
        self.assertEqual(len(stated) + len(produced), registry.count())
        for key, track in stated.items():
            entry = entries[key]
            with self.subTest(track=key):
                self.assertEqual((track.kind, track.axis, track.parent, track.constraint, track.label),
                                 (entry['kind'], entry['axis'], entry['parent'],
                                  entry['constraint'], entry['label']))
                self.assertEqual(key, f"{entry['model']}.{track.key}")
                self.assertEqual(entry['app'], django_apps.get_model(entry['model'])._meta.app_label)
                self.assertEqual('computed' if track.runs_of else 'nested' if track.within
                                 else 'stored', entry['rows'])
                self.assertEqual(
                    (track.main, track.color_by, track.scale, list(track.steps),
                     list(track.gestures), track.edits),
                    (entry['main'], entry['color_by'], entry['scale'], entry['steps'],
                     entry['gestures'], entry['edits']), 'what the screen and the gestures need')
                self.assertEqual({'app': entry['app'], 'model': entry['model'],
                                  **marks.describe(track)}, entry,
                                 'one writing of what a track states (`marks.describe`)')
                if entry['parent']:
                    self.assertIn(f"{entry['model']}.{entry['parent']}", entries)

    def test_every_statement_gives_marks_under_the_common_names_only(self):
        """Whatever the stored names, a mark read through a real statement carries `start` and
        `end`, or `time` — a stand-in card whose rows answer every stored name with a number."""
        class Row(dict):
            lists, ranks = (), ()

            def get(self, name, default=None):
                if name in self.lists:
                    return [Row()]
                return 0 if name in self.ranks else 1.0

        for label, tracks in marks.registered().items():
            Row.lists = tuple(t.within for t in tracks if t.within)
            Row.ranks = tuple(t.parent_ref for t in tracks if t.parent_ref)
            values = {t.source: [Row()] for t in tracks if isinstance(t.source, str) and ':' not in t.source}
            card = _card(label, **values)
            with self.subTest(model=label):
                stored = {name for t in tracks for _common, name in t.fields}
                for track in tracks:
                    if track.source and (callable(track.source) or ':' in track.source):
                        continue            # read by a function of the app : its own test
                    if track.runs_of or track.within:
                        base = next(t for t in tracks if t.key in (track.runs_of, track.parent))
                        if base.source and (callable(base.source) or ':' in str(base.source)):
                            continue
                    for mark in marks.read_track(card, track.key):
                        self.assertFalse(stored & set(mark) - {'start', 'end', 'time'},
                                         f'{track.key} : a stored name went through')
                        self.assertTrue({'start', 'end'} <= set(mark) or 'time' in mark)
                        self.assertIn('origin', mark)
                        if track.parent_ref:
                            self.assertEqual(0, mark['parent'], 'the rank its row names')


class DerivedTrackTest(SimpleTestCase):
    """A DERIVED track (`ROUTE §10.7.14 ⑰`, step 1ter) : a source track and the ordered list of
    the gestures made on it. The list is what is kept ; the reader replays it, the source is
    never changed, and a gesture that no longer finds its mark is skipped and SAID."""

    CHANGING = tuple(sorted(marks.EDIT_DETAILS))

    @staticmethod
    def _track(gestures, kind=DataType.SEGMENTS, **more):
        return Track('parts', 'Parts', source=lambda holder: holder['parts'], kind=kind,
                     attributes=('name',), gestures=gestures, edits=marks.DERIVED, **more)

    PARTS = [{'start': 0, 'end': 10, 'name': 'a'}, {'start': 10, 'end': 20, 'name': 'b'},
             {'start': 20, 'end': 30, 'name': 'c'}]

    def _made(self, track, rows, *gestures):
        """The list of gestures, each one made on the track as it stands after the others."""
        source = marks.read_track({'parts': rows}, 'parts', (track,))
        edits = []
        for gesture, mark, details in gestures:
            edits = marks.extend_edits(track, source, edits, gesture, mark, **details)
        return edits

    def test_the_gestures_are_replayed_and_the_source_is_left_as_it_was(self):
        track = self._track(('split', 'merge', 'mask', 'label'))
        holder = {'parts': copy.deepcopy(self.PARTS)}
        source = marks.read_track(holder, 'parts', (track,))
        untouched = copy.deepcopy(source)
        edits = self._made(track, self.PARTS,
                           ('split', 0, {'at': 4, 'by': 'ada', 'on': '2026-11-25'}),
                           ('merge', 1, {}),
                           ('mask', 1, {}),
                           ('label', 2, {'set': {'name': 'end', 'label': 'kept'}}))
        self.assertEqual({'gesture': 'split', 'mark': 0, 'at': 4, 'by': 'ada', 'on': '2026-11-25',
                          'was': {'start': 0.0, 'end': 10.0}}, edits[0],
                         'a gesture is DATA : what it does, to which mark, what that mark was')
        self.assertEqual({'start': 4.0, 'end': 10.0}, edits[1]['was'],
                         'a merge names its first segment ; the next ones follow it')
        derived, problems = marks.read_derived(holder, 'parts', edits, (track,))
        self.assertEqual([], problems)
        self.assertEqual([
            {'start': 0.0, 'end': 4.0, 'name': 'a', 'origin': 'parts', 'source_ranks': [0],
             'touched': [0]},
            {'start': 4.0, 'end': 20.0, 'name': 'a', 'origin': 'parts', 'source_ranks': [0, 1],
             'touched': [0, 1, 2], 'masked': True},
            {'start': 20.0, 'end': 30.0, 'name': 'end', 'label': 'kept', 'origin': 'parts',
             'source_ranks': [2], 'touched': [3]}], derived)
        self.assertEqual(untouched, source, 'the marks given are not changed')
        self.assertEqual(untouched, marks.read_track(holder, 'parts', (track,)),
                         'the source track still reads as before')
        self.assertEqual(self.PARTS, holder['parts'])
        self.assertEqual((derived, []), marks.apply_edits(track, source, json.loads(json.dumps(edits))),
                         'the list goes to JSON and back, and replays the same')
        self.assertEqual(([dict(m, source_ranks=[i]) for i, m in enumerate(source)], []),
                         marks.read_derived(holder, 'parts', [], (track,)),
                         'no gesture : the marks of the source, each one saying where it comes from')

    def test_a_gesture_finds_its_mark_by_its_place_and_says_when_it_moved_or_is_gone(self):
        """The rule of the human corrections of WAMA (`utils/detections.apply_corrections`) on an
        axis : a gesture names its mark by its PLACE, to outlive a track that is measured again."""
        from wama.common.utils import detections
        track = self._track(('split', 'merge', 'mask', 'label'))
        edits = self._made(track, self.PARTS, ('split', 0, {'at': 4}), ('merge', 1, {}),
                           ('mask', 1, {}), ('label', 2, {'set': {'name': 'end'}}))

        def replayed(rows, kept=edits):
            derived, reports = marks.read_derived({'parts': rows}, 'parts', kept, (track,))
            return ([(m['start'], m['end'], m['name'], bool(m.get('masked'))) for m in derived],
                    [(r['edit'], r['gesture'], r['applied']) for r in reports])

        done = [(0.0, 4.0, 'a', False), (4.0, 20.0, 'a', True), (20.0, 30.0, 'end', False)]
        self.assertEqual((done, []), replayed(self.PARTS))
        # Measured again, the first boundary went from 10 to 9 : every gesture still finds its
        # mark, and the two whose mark moved say so.
        again = [dict(self.PARTS[0], end=9), dict(self.PARTS[1], start=9), self.PARTS[2]]
        self.assertEqual((done, [(0, 'split', True), (1, 'merge', True)]), replayed(again))
        report = marks.read_derived({'parts': again}, 'parts', edits, (track,))[1][0]
        self.assertEqual(({'start': 0.0, 'end': 10.0}, {'start': 0.0, 'end': 9.0}),
                         (report['was'], report['now']), 'what the mark was, what it is')
        # Within the tolerance two bounds are the same : nothing to say.
        close = [dict(self.PARTS[0], end=10.03), dict(self.PARTS[1], start=10.03), self.PARTS[2]]
        self.assertEqual((done, []), replayed(close))
        # Its mark is GONE (the first segment now ends at 3) : the gesture is skipped and said,
        # never made on the neighbour ; the ones that still find their place are made.
        gone = [dict(self.PARTS[0], end=3), dict(self.PARTS[1], start=3), self.PARTS[2]]
        self.assertEqual(([(0.0, 3.0, 'a', False), (3.0, 20.0, 'b', True), (20.0, 30.0, 'end', False)],
                          [(0, 'split', False), (1, 'merge', False), (2, 'mask', True)]),
                         replayed(gone))
        # The threshold is the one of the corrections of detections, read there.
        self.assertIs(detections.CORRECTION_MIN_IOU, marks.CORRECTION_MIN_IOU)
        mask = [marks.new_edit('mask', [{'start': 0.0, 'end': 10.0}], 0)]
        for end, applied in ((5.2, [True]), (4.8, [False])):
            reports = marks.apply_edits(track, [{'start': 0.0, 'end': end}], mask)[1]
            self.assertEqual(applied, [r['applied'] for r in reports], end)
        # A gesture taken out of the middle of the list : those after it are made where their
        # marks now are, and say that these are not what they were.
        self.assertEqual(([(0.0, 20.0, 'a', True), (20.0, 30.0, 'end', False)],
                          [(0, 'merge', True), (1, 'mask', True)]), replayed(self.PARTS, edits[1:]))
        # Lifting a mask is taking it out : nothing else moves, nothing to say.
        self.assertEqual(([(0.0, 4.0, 'a', False), (4.0, 20.0, 'a', False), (20.0, 30.0, 'end', False)],
                          []), replayed(self.PARTS, edits[:2] + edits[3:]))
        # Two marks at the same place : the rank the gesture kept tells them apart.
        twins = [{'start': 0, 'end': 5, 'name': 'x'}, {'start': 0, 'end': 5, 'name': 'y'}]
        second = self._made(track, twins, ('mask', 1, {}))
        self.assertEqual([('x', False), ('y', True)],
                         [(name, masked) for _s, _e, name, masked in replayed(twins, second)[0]])
        # A gesture that names no place names no mark.
        self.assertEqual([(0, 'mask', False)],
                         replayed(self.PARTS, [{'gesture': 'mask', 'mark': 0}])[1])

    def test_only_what_the_track_states_is_done_and_a_gesture_that_cannot_be_never_enters(self):
        rows = [self.PARTS[0], self.PARTS[1], {'start': 20, 'end': None, 'name': 'c'}]
        every = self._track(self.CHANGING)
        source = marks.read_track({'parts': rows}, 'parts', (every,))
        cannot = [
            ('split', 0, {'at': 10}), ('split', 0, {'at': 0.01}), ('split', 0, {}),
            ('split', 7, {'at': 1}), ('split', True, {'at': 5}),
            ('merge', 0, {'count': 1}), ('merge', 2, {}), ('merge', 0, {'count': True}),
            ('label', 0, {'set': {'colour': 'red'}}), ('label', 0, {'set': {'start': 3}}),
            ('label', 0, {}), ('retime', 0, {'start': 5, 'end': 4}), ('retime', 0, {}),
            ('move', 0, {'to': 'x'}), ('reorder', 0, {'to': 0}), ('reorder', 0, {'to': 3}),
            ('add', None, {'end': 4}), ('add', None, {'start': 1, 'end': 2, 'time': 1}),
            ('add', 9, {'start': 1, 'end': 2}), ('add', None, {'start': 1, 'set': {'masked': 1}}),
            ('mask', 0, {'at': 3}), ('extract', 0, {}), ('paint', 0, {}),
        ]
        for gesture, mark, details in cannot:
            with self.subTest(gesture=gesture, mark=mark, details=details):
                with self.assertRaises(marks.InvalidEdit):
                    marks.extend_edits(every, source, [], gesture, mark, **details)
                # Written by hand into a list, it is skipped, said, and changes nothing.
                edit = marks.new_edit(gesture, source, mark, **details)
                derived, reports = marks.apply_edits(every, source, [edit])
                self.assertEqual([(0, gesture, False)],
                                 [(r['edit'], r['gesture'], r['applied']) for r in reports])
                self.assertEqual([dict(m, source_ranks=[i]) for i, m in enumerate(source)], derived)
        # A merge takes segments that follow one another and are all kept, or all masked — and,
        # on a REORDERED track, never swallows a segment that lies between them in time.
        for first, wrong in ((('mask', 0, {}), 'masqué'), (('reorder', 2, {'to': 0}), 'suivent'),
                             (('reorder', 1, {'to': 2}), 'couvrirait')):
            with self.subTest(merge_after=first[0]):
                edits = marks.extend_edits(every, source, [], first[0], first[1], **first[2])
                with self.assertRaisesRegex(marks.InvalidEdit, wrong):
                    marks.extend_edits(every, source, edits, 'merge', 0)
        # …but a segment that one of the merged ones ALREADY covered (a track in the order of time
        # whose segments overlap) does not hold the merge back : it creates no new covering.
        nested = marks.read_track({'parts': [{'start': 0, 'end': 10, 'name': 'a'},
                                             {'start': 2, 'end': 3, 'name': 'b'},
                                             {'start': 4, 'end': 5, 'name': 'c'}]}, 'parts', (every,))
        merged, _reports = marks.apply_edits(
            every, nested, marks.extend_edits(every, nested, [], 'merge', 0))
        self.assertEqual([(0, 10), (4, 5)], [(m['start'], m['end']) for m in merged])
        # A track states what may be done to it : nothing else is, whoever wrote the list.
        looked_at = self._track(('mask',))
        for gesture, details in (('split', {'at': 5}), ('delete', {}), ('move', {'to': 3})):
            with self.subTest(not_stated=gesture):
                with self.assertRaises(marks.InvalidEdit):
                    marks.extend_edits(looked_at, source, [], gesture, 0, **details)
                derived, problems = marks.apply_edits(
                    looked_at, source, [marks.new_edit(gesture, source, 0, **details)])
                self.assertIn('ne le permet pas', problems[0]['reason'])
                self.assertEqual([m['start'] for m in source], [m['start'] for m in derived])
        self.assertEqual(set(marks.GESTURES) - {marks.EXTRACT}, set(marks.EDIT_DETAILS),
                         'every gesture that changes a track can be replayed, and only those')
        # An instant has no length (a statement saying otherwise is turned down when registered).
        beeps = Track('parts', 'Parts', source='x', kind=DataType.EVENTS,
                      gestures=marks.SEGMENT_GESTURES, edits=marks.DERIVED)
        self.assertTrue(marks.validate((beeps,)))
        for gesture, details in (('split', {'at': 1}), ('merge', {}), ('retime', {'start': 0})):
            with self.subTest(instant=gesture):
                self.assertIn(gesture, marks.SEGMENT_GESTURES)
                with self.assertRaisesRegex(marks.InvalidEdit, 'segment'):
                    marks.extend_edits(beeps, [{'time': 1.0, 'origin': 'x'}], [], gesture, 0,
                                       **details)

    def test_every_gesture_does_what_it_says(self):
        rows = [self.PARTS[0], self.PARTS[1], {'start': 20, 'end': None, 'name': 'c'}]
        track = self._track(self.CHANGING)

        def after(*gestures):
            derived, problems = marks.read_derived({'parts': rows}, 'parts',
                                                   self._made(track, rows, *gestures), (track,))
            self.assertEqual([], problems)
            return [(m['start'], m['end'], m.get('name'), m['source_ranks']) for m in derived]

        a, b, c = (0.0, 10.0, 'a', [0]), (10.0, 20.0, 'b', [1]), (20.0, None, 'c', [2])
        self.assertEqual([(0.0, 8.0, 'a', [0]), b, (22.0, None, 'c', [2])],
                         after(('retime', 0, {'end': 8}), ('retime', 2, {'start': 22})))
        self.assertEqual([(0.0, None, 'a', [0]), b, c], after(('retime', 0, {'end': None})),
                         'an end that is given as absent opens the segment')
        self.assertEqual([a, (12.0, 22.0, 'b', [1]), (25.0, None, 'c', [2])],
                         after(('move', 1, {'to': 12}), ('move', 2, {'to': 25})),
                         'a move keeps the length ; an open segment stays open')
        self.assertEqual([c, a, b], after(('reorder', 2, {'to': 0})), 'the rank is a datum')
        self.assertEqual([a, c], after(('delete', 1, {})))
        self.assertEqual([a, (3.0, 5.0, 'new', []), b, c],
                         after(('add', None, {'start': 3, 'end': 5, 'set': {'name': 'new'}})),
                         'added at its place on the axis')
        self.assertEqual([(40.0, None, None, []), a, b, c], after(('add', 0, {'start': 40})),
                         'or at the rank that is asked')
        self.assertEqual([(0.0, 10.0, None, [0]), b, c], after(('label', 0, {'set': {'name': ''}})),
                         'an empty value takes the attribute away')
        self.assertEqual([(0.0, 5.0, 'a', [0]), (5.0, 20.0, 'a', [0, 1]), c],
                         after(('split', 0, {'at': 5}), ('merge', 1, {})))
        self.assertEqual([(0.0, None, 'a', [0, 1, 2])], after(('merge', 0, {'count': 3})),
                         'merged with an open segment, the result is open')
        added = marks.read_derived({'parts': rows}, 'parts', self._made(
            track, rows, ('add', None, {'start': 3, 'end': 5})), (track,))[0][1]
        self.assertEqual((marks.ADDED, [0]), (added['origin'], added['touched']))
        self.assertEqual('add', marks.ADDED, 'named after its gesture, as the Segmenter names '
                                             'a production after its mode')
        # Instants : moved, added, masked, labelled — the same list, the same reader.
        beeps = self._track(('move', 'add', 'mask', 'label', 'delete', 'reorder'),
                            kind=DataType.EVENTS)
        ticks = [{'time': 1, 'name': 'go'}, {'time': 5, 'name': 'stop'}]
        derived, problems = marks.read_derived({'parts': ticks}, 'parts', self._made(
            beeps, ticks, ('move', 1, {'to': 6}), ('add', None, {'time': 3}), ('mask', 0, {})),
            (beeps,))
        self.assertEqual([], problems)
        self.assertEqual([(1.0, True), (3.0, None), (6.0, None)],
                         [(m['time'], m.get('masked')) for m in derived])

    def test_the_effective_line_is_what_the_masks_leave_each_segment_at_its_place(self):
        rows = [{'start': 0, 'end': 4}, {'start': 4, 'end': 20}, {'start': 20, 'end': 30},
                {'start': 30, 'end': None}, {'start': 50, 'end': 60}]
        track = self._track(('mask', 'reorder'))
        edits = self._made(track, rows, ('mask', 1, {}))
        derived = marks.read_derived({'parts': rows}, 'parts', edits, (track,))[0]
        before = copy.deepcopy(derived)
        line = marks.effective_line(derived)
        self.assertEqual([(0, 0.0, 0.0), (2, 20.0, 4.0), (3, 30.0, 14.0), (4, 50.0, None)],
                         [(kept['rank'], kept['mark']['start'], kept['at']) for kept in line],
                         'the masked segment is jumped over ; after an open segment whose end '
                         'nobody gave, nothing has a place')
        self.assertEqual([0.0, 4.0, 14.0, 24.0],
                         [kept['at'] for kept in marks.effective_line(derived, end=40)],
                         'closed at the end of its holder, the open segment counts for its length')
        self.assertEqual(5, len(derived), 'a masked mark stays in the track')
        self.assertEqual(before, derived, 'the line is a reading, the marks are not changed')
        self.assertIs(derived[2], line[1]['mark'], 'each kept mark as it is, nothing written in it')
        # The order of the track is the order of the line : a reordered cut is a new sequence.
        moved = marks.read_derived({'parts': rows[:3]}, 'parts', self._made(
            track, rows[:3], ('reorder', 2, {'to': 0})), (track,))[0]
        self.assertEqual([(20.0, 0.0), (0.0, 10.0), (4.0, 14.0)],
                         [(kept['mark']['start'], kept['at']) for kept in marks.effective_line(moved)])
        # Instants : the ones that are kept, with their rank and no place to compute.
        self.assertEqual([{'rank': 1, 'mark': {'time': 2.0}}],
                         marks.effective_line([{'time': 1.0, 'masked': True}, {'time': 2.0}]))

    def test_a_segment_left_outside_by_an_extraction_is_no_longer_one_of_the_card(self):
        """2026-12-14 (`ROUTE §10.7.14 ⑳`, Fabien : « une duplication qui ne montrerait que les
        segments actifs ») : the mask an extraction writes (`set` = {outside: true}) hides the
        segment like any mask — it is cut — and takes it out of the card : not counted, no gesture
        on it, and the gestures up to it are the card's starting point (`base_length`)."""
        rows = [{'start': 0, 'end': 4}, {'start': 4, 'end': 20}, {'start': 20, 'end': 30}]
        track = self._track(('mask', 'merge', 'label', 'split'))
        outside = {'set': {marks.OUTSIDE: True}}
        edits = self._made(track, rows, ('mask', 0, outside), ('mask', 2, {}))
        derived = marks.read_derived({'parts': rows}, 'parts', edits, (track,))[0]
        self.assertEqual([(True, True), (None, None), (True, None)],
                         [(m.get('masked'), m.get(marks.OUTSIDE)) for m in derived])
        self.assertEqual([[0, 4], [20, 30]], marks.hidden_ranges([derived]),
                         'outside the card, the segment is cut like a masked one')
        self.assertEqual({'count': 2, 'start': 4, 'end': 30}, marks.extent(derived),
                         'only the segments of the card are counted')
        self.assertEqual([1, 2], [m['source_ranks'][0] for m in marks.inside(derived)])
        for gesture, details in (('mask', {'set': {'masked': False}}), ('label', {'set': {'name': 'x'}}),
                                 ('split', {'at': 2})):
            with self.assertRaisesRegex(marks.InvalidEdit, 'hors de la card'):
                marks.extend_edits(track, rows, edits, gesture, 0, **details)
        with self.assertRaisesRegex(marks.InvalidEdit, 'hors de la card'):
            marks.extend_edits(track, rows, self._made(track, rows, ('mask', 1, outside)), 'merge', 0,
                               count=2)
        self.assertEqual((1, 0), (marks.base_length(edits), marks.base_length(edits[1:])),
                         'the starting point ends with the last outside mask')

    def test_the_cut_is_what_the_tracks_of_a_holder_mask_and_what_is_left_of_it(self):
        """2026-11-29 (`ROUTE §10.7.14 ⑱`) : the CUT of a holder is the time its tracks mask —
        whichever track it was masked on —, as sorted ranges that never overlap ; what is left is
        what a processing receives. Nothing is read from the marks but their bounds."""
        shots = [{'start': 0, 'end': 4, 'masked': True}, {'start': 4, 'end': 10},
                 {'start': 10, 'end': 14, 'masked': True}, {'start': 20, 'end': None, 'masked': True}]
        parts = [{'start': 3.98, 'end': 6, 'masked': True}, {'start': 12, 'end': 16, 'masked': True},
                 {'time': 8.0, 'masked': True}, {'start': 16, 'end': 18}]
        before = copy.deepcopy((shots, parts))
        self.assertEqual([[0.0, 6.0], [10.0, 16.0]], marks.hidden_ranges([shots, parts]),
                         'two tracks, one cut : ranges that touch or overlap are one ; an instant '
                         'has no extent ; an open segment whose end nobody gave is not counted')
        self.assertEqual([[0.0, 6.0], [10.0, 16.0], [20.0, 30.0]],
                         marks.hidden_ranges([shots, parts], end=30),
                         'closed at the end of its holder, the open segment masks to that end')
        self.assertEqual([], marks.hidden_ranges([[{'start': 0, 'end': 4}], []]))
        self.assertEqual(before, (shots, parts), 'a reading : the marks are not changed')
        self.assertEqual([[6.0, 10.0], [16.0, 30.0]], marks.kept_ranges([[0, 6], [10, 16]], 30))
        self.assertEqual([[0.0, 30.0]], marks.kept_ranges([], 30), 'no mask : the whole holder')
        self.assertEqual([], marks.kept_ranges([[0, 30]], 30), 'all masked : nothing is left')
        self.assertEqual([[0.0, 10.0]], marks.kept_ranges([[10, 29.99], [29.99, 45]], 30),
                         'a range beyond the end stops at it')
        self.assertEqual([[20.0, 30.0]], marks.kept_ranges([[0, 5], [5.02, 20]], 30),
                         'a sliver under the tolerance is not something left')
        # L'ORDRE de la coupe (2026-12-14) : une piste RÉORDONNÉE mène ce qui est gardé ; sans elle,
        # l'ordre du fichier.
        self.assertEqual([], marks.cut_order([shots, parts]), 'in the order of time : no order')
        moved = [{'start': 20, 'end': None}, {'start': 0, 'end': 4, 'masked': True},
                 {'start': 4, 'end': 12}, {'start': 12, 'end': 20}]
        self.assertEqual([[20, None], [4, 12], [12, 20]], marks.cut_order([parts, moved]),
                         'the first reordered track, its kept segments in its order')
        kept = marks.kept_ranges([[0, 4]], 30)
        self.assertEqual([[20.0, 30.0], [4.0, 12.0], [12.0, 20.0]],
                         marks.ordered_kept(kept, [[20, None], [4, 12], [12, 20]]),
                         'what is kept, cut at the segments of the order, in their order')
        self.assertEqual([[20.0, 30.0], [4.0, 20.0]], marks.ordered_kept(kept, [[20, None]]),
                         'what the order does not cover follows, in the order of the file — nothing lost')
        self.assertEqual(kept, marks.ordered_kept(kept, []), 'no order : the order of the file')
        self.assertEqual([[20.0, 30.0], [4.0, 12.0], [12.0, 20.0]],
                         marks.ordered_kept(kept, [[20, None], [4, 12], [8, 25]]),
                         'two segments that overlap : an instant plays once, at its first place')

    def test_a_mark_added_finds_its_parent_and_the_constraint_is_checked_on_the_derived_track(self):
        tracks = (Track('up', 'Up', source=lambda holder: holder['up']),
                  Track('down', 'Down', source=lambda holder: holder['down'], parent='up',
                        constraint=INCLUSION, gestures=('add', 'retime', 'split', 'merge'),
                        edits=marks.DERIVED))
        holder = {'up': [{'start': 0, 'end': 10}, {'start': 10, 'end': 20}],
                  'down': [{'start': 1, 'end': 3}, {'start': 12, 'end': 15}]}
        source = marks.read_track(holder, 'down', tracks)
        edits = marks.extend_edits(tracks[1], source, [], 'add', start=16, end=18)
        edits = marks.extend_edits(tracks[1], source, edits, 'split', 0, at=2)
        derived, problems = marks.read_derived(holder, 'down', edits, tracks)
        self.assertEqual(([], [0, 0, 1, 1]), (problems, [m['parent'] for m in derived]),
                         'the two halves keep their parent ; the added one is found by containment')
        self.assertEqual([], marks.violations(holder, 'down', tracks=tracks, edits=edits))
        out = marks.extend_edits(tracks[1], source, edits, 'retime', 1, end=11)
        self.assertEqual(1, len(marks.violations(holder, 'down', tracks=tracks, edits=out)),
                         'a segment resized out of its parent is seen on the derived track')
        self.assertEqual([], marks.violations(holder, 'down', tracks=tracks),
                         'the source track still holds its constraint')
        with self.assertRaisesRegex(marks.InvalidEdit, 'parente'):
            marks.extend_edits(tracks[1], source, [], 'merge', 0)


class SpanReadingTest(SimpleTestCase):
    """The ACTIVE RANGE of a card, on the server (`ROUTE §10.7.13 ⑧`, step 1quater) : a range of
    its axis, set by its bounds or by ONE mark, within which every track is read. A selection :
    no mark is cut, each one keeps its rank in its track."""

    SHOTS = Track('shots', 'Shots', source=lambda holder: holder['shots'])
    TALK = (
        Track('turns', 'Turns', runs_of='lines', by='speaker'),
        Track('lines', 'Lines', source=f'{__name__}:rows_by_path', attributes=('speaker',),
              parent='turns', main=True),
        Track('words', 'Words', within='words', parent='lines', attributes=('text',)),
        Track('beeps', 'Beeps', source='beeps', kind=DataType.EVENTS),
    )

    @staticmethod
    def _talk():
        def words(*bounds):
            return [{'start': a, 'end': b, 'text': f'{a:g}'} for a, b in bounds]
        return _card('t.talk', beeps=[{'time': 4.0}, {'time': 9.5}], rows=[
            {'start': 0, 'end': 4, 'speaker': 'A', 'words': words((0.5, 1), (1, 2), (3, 4))},
            {'start': 4, 'end': 9, 'speaker': 'A', 'words': words((4, 5), (8, 9))},
            {'start': 9, 'end': 12, 'speaker': 'B', 'words': words((9, 10))}])

    @staticmethod
    def _places(entries):
        return [(entry['rank'], entry['inside']) for entry in entries]

    def test_a_mark_that_only_touches_the_range_is_not_in_it_and_no_mark_is_cut(self):
        rows = [{'start': 0, 'end': 10}, {'start': 10, 'end': 20}, {'start': 20, 'end': 30},
                {'start': 30, 'end': None}]
        shots = marks.read_track({'shots': rows}, 'shots', (self.SHOTS,))
        before = copy.deepcopy(shots)
        clicked = marks.bounded(shots, 10, 20)
        self.assertEqual([(1, True)], self._places(clicked),
                         'the shots before and after share a bound with it : they are not in it')
        self.assertIs(shots[1], clicked[0]['mark'], 'the mark as it is')
        self.assertEqual([(0, False), (1, True), (2, False)], self._places(marks.bounded(shots, 5, 25)),
                         'a mark across a bound is in the range, and says it overflows')
        self.assertEqual(before, shots, 'a reading : the bounds of a mark across are not cut')
        self.assertEqual([(3, False)], self._places(marks.bounded(shots, 40, 50)),
                         'an open segment still runs : it crosses whatever starts after it')
        self.assertEqual([(2, False), (3, True)], self._places(marks.bounded(shots, 25)),
                         'an open range holds what starts in it, the open segment too')
        self.assertEqual([], marks.bounded(shots[:3], 30, 40))
        with self.assertRaisesRegex(ValueError, 'invers'):
            marks.bounded(shots, 20, 10)

    def test_below_the_tolerance_two_bounds_are_the_same(self):
        near = [{'start': 0, 'end': 10.02}, {'start': 9.99, 'end': 20.01},
                {'start': 10.0, 'end': 10.03}, {'start': 19.97, 'end': 25}, {'start': 19.5, 'end': 25}]
        self.assertEqual([(1, True), (2, True), (4, False)], self._places(marks.bounded(near, 10, 20)),
                         'a neighbour that reaches in by a hair is out ; a short mark inside is in')
        self.assertEqual([(0, False), (1, False), (2, True), (3, False), (4, False)],
                         self._places(marks.bounded(near, 10, 20, tolerance=0)))

    def test_instants_at_the_start_are_in_at_the_end_are_out_and_an_instant_is_a_range(self):
        ticks = [{'time': 10.0}, {'time': 15.0}, {'time': 20.0}]
        self.assertEqual([(0, True), (1, True)], self._places(marks.bounded(ticks, 10, 20)),
                         'the instant at the end belongs to what follows')
        parts = [{'start': 10, 'end': 15}, {'start': 10, 'end': 20}, {'start': 15, 'end': 18}]
        self.assertEqual([(1, False), (2, False)], self._places(marks.bounded(parts, 15, 15)),
                         'the range of an instant : the segments that hold it — not the one it ends')
        self.assertEqual([(1, True)], self._places(marks.bounded(ticks, 15, 15)))
        self.assertEqual({'start': 15.0, 'end': 15.0}, marks.span_of(ticks[1]))
        self.assertEqual({'start': 30, 'end': None, 'track': 'shots', 'rank': 3},
                         marks.span_of({'start': 30, 'end': None}, 'shots', 3))

    def test_the_range_of_one_mark_bounds_every_track_of_the_card(self):
        card = self._talk()
        del CALLS[:]
        span, read = marks.read_span(card, key='lines', rank=1, tracks=self.TALK)
        self.assertEqual(1, len(CALLS), 'the source is read once for the range and every track')
        self.assertEqual({'start': 4.0, 'end': 9.0, 'track': 'lines', 'rank': 1}, span)
        self.assertEqual(['turns', 'lines', 'words', 'beeps'], list(read), 'the stated order')
        self.assertEqual({'turns': [(0, False)], 'lines': [(1, True)], 'words': [(3, True), (4, True)],
                          'beeps': [(0, True)]},
                         {key: self._places(entries) for key, entries in read.items()})
        whole = marks.read_tracks(card, self.TALK)
        self.assertEqual([rank for rank, word in enumerate(whole['words']) if word['parent'] == 1],
                         [entry['rank'] for entry in read['words']],
                         'the words in the range of a line are the words of that line')
        self.assertEqual(whole['words'][3], read['words'][0]['mark'], 'with what the track reads')
        # By its bounds : what the range crosses is said, and the range gives no origin.
        span, read = marks.read_span(card, 3.5, 4.5, tracks=self.TALK)
        self.assertEqual({'start': 3.5, 'end': 4.5}, span)
        self.assertEqual({'turns': [(0, False)], 'lines': [(0, False), (1, False)],
                          'words': [(2, False), (3, False)], 'beeps': [(0, True)]},
                         {key: self._places(entries) for key, entries in read.items()})
        # By an instant : the mark of a track of events.
        span, read = marks.read_span(card, key='beeps', rank=0, tracks=self.TALK)
        self.assertEqual({'start': 4.0, 'end': 4.0, 'track': 'beeps', 'rank': 0}, span)
        self.assertEqual([(1, False)], self._places(read['lines']), 'the line that starts there')

    def test_set_by_a_mark_the_range_follows_the_stated_kinship_before_the_time(self):
        """Time alone cannot say whose a mark is when it sits on a bound two parents share (a word
        with no length at the end of its line — 5 % of the real lines, measured 2026-11-25). The
        range of a mark gives, in the tracks below its own, the marks it is the parent of."""
        def word(a, b, text):
            return {'start': a, 'end': b, 'text': text}
        card = _card('t.talk', beeps=[], rows=[
            {'start': 0, 'end': 4, 'speaker': 'A', 'words': [word(3, 4, 'x'), word(4, 4, 'last')]},
            {'start': 4, 'end': 9, 'speaker': 'B',
             'words': [word(4, 4, 'first'), word(3.5, 5, 'early'), word(8, 9.5, 'late')]}])

        def words(**kwargs):
            read = marks.read_span(card, tracks=self.TALK, **kwargs)[1]['words']
            return [(entry['mark']['text'], entry['inside']) for entry in read]
        self.assertEqual([('x', True), ('last', True)], words(key='lines', rank=0),
                         'its last word, on the bound — not the early word of the next line')
        self.assertEqual([('first', True), ('early', False), ('late', False)],
                         words(key='lines', rank=1),
                         'its own words, said to overflow when they do — not the last of the line before')
        self.assertEqual([('last', True), ('first', True), ('early', False), ('late', False)],
                         words(start=4, end=9), 'by its bounds, a range has only the time to go by')
        # Two floors down : the words of the lines of a turn.
        span, read = marks.read_span(card, key='turns', rank=1, tracks=self.TALK)
        self.assertEqual(([(1, True)], [(2, True), (3, False), (4, False)]),
                         (self._places(read['lines']), self._places(read['words'])))
        # And up : the parent of the mark, at each floor, is always in its range.
        span, read = marks.read_span(card, key='words', rank=4, tracks=self.TALK)
        self.assertEqual(([(1, False)], [(1, False)]),
                         (self._places(read['lines']), self._places(read['turns'])))

    def test_a_mark_tied_to_its_parent_by_its_rank_is_in_its_range_wherever_it_lies(self):
        tracks = (Track('windows', 'Windows', source='windows'),
                  Track('conflicts', 'Conflicts', source='conflicts', parent='windows',
                        parent_ref='window', attributes=('name',)))
        card = _card('t.drive', windows=[{'start': 0, 'end': 10}, {'start': 20, 'end': 30}],
                     conflicts=[{'start': 12, 'end': 15, 'window': 0, 'name': 'beside'},
                                {'start': 5, 'end': 8, 'window': 1, 'name': 'elsewhere'},
                                {'start': 2, 'end': 3, 'window': -1, 'name': 'free'}])
        span, read = marks.read_span(card, key='windows', rank=0, tracks=tracks)
        self.assertEqual([('beside', False), ('free', True)],
                         [(e['mark']['name'], e['inside']) for e in read['conflicts']],
                         'the conflict that names this window, though it lies beside it ; the one '
                         'that names no window, by the time ; not the one that names another')
        span, read = marks.read_span(card, key='conflicts', rank=0, tracks=tracks)
        self.assertEqual({'start': 12.0, 'end': 15.0, 'track': 'conflicts', 'rank': 0}, span)
        self.assertEqual([(0, False)], self._places(read['windows']),
                         'the window it names is in its range, which the time would not have found')
        self.assertEqual([], marks.read_span(card, 12, 15, tracks=tracks)[1]['windows'])

    def test_a_range_that_is_not_set_is_refused(self):
        card = self._talk()
        for kwargs, error in (({'key': 'absent', 'rank': 0}, KeyError),
                              ({'key': 'lines', 'rank': 3}, IndexError),
                              ({'key': 'lines', 'rank': True}, IndexError),
                              ({'key': 'lines'}, IndexError), ({}, ValueError),
                              ({'start': 'soon'}, ValueError), ({'start': 5, 'end': 1}, ValueError)):
            with self.subTest(kwargs=kwargs), self.assertRaises(error):
                marks.read_span(card, tracks=self.TALK, **kwargs)

    def test_a_derived_track_is_bounded_as_it_is_shown(self):
        track = Track('parts', 'Parts', source=lambda holder: holder['parts'],
                      gestures=('split', 'mask'), edits=marks.DERIVED)
        holder = {'parts': [{'start': 0, 'end': 10}, {'start': 10, 'end': 20}]}
        source = marks.read_track(holder, 'parts', (track,))
        edits = marks.extend_edits(track, source, [], 'split', 0, at=4)
        edits = marks.extend_edits(track, source, edits, 'mask', 1)
        span, read = marks.read_span(holder, key='parts', rank=1, tracks=(track,),
                                     edits={'parts': edits})
        self.assertEqual({'start': 4.0, 'end': 10.0, 'track': 'parts', 'rank': 1}, span,
                         'the rank names a mark of the DERIVED track, the one on the screen')
        self.assertEqual([(1, True)], self._places(read['parts']))
        self.assertTrue(read['parts'][0]['mark']['masked'], 'a masked mark is still read, and says so')
        self.assertEqual({'start': 10.0, 'end': 20.0, 'track': 'parts', 'rank': 1},
                         marks.read_span(holder, key='parts', rank=1, tracks=(track,))[0])
        self.assertEqual([{'start': 0.0, 'end': 10.0, 'origin': 'parts'},
                          {'start': 10.0, 'end': 20.0, 'origin': 'parts'}], source)
        # The ranks of a kinship are those of the SOURCE : below a derived track, the time decides.
        both = (track, Track('bits', 'Bits', source=lambda holder: holder['bits'], parent='parts'))
        holder['bits'] = [{'start': 1, 'end': 2}, {'start': 5, 'end': 6}, {'start': 12, 'end': 13}]
        derived = marks.read_span(holder, key='parts', rank=1, tracks=both, edits={'parts': edits})
        self.assertEqual([(1, True)], self._places(derived[1]['bits']),
                         'the bit that lies in the second half of the split part')
        self.assertEqual([(2, True)], self._places(
            marks.read_span(holder, key='parts', rank=1, tracks=both)[1]['bits']))

    def test_the_outline_of_a_card_counts_its_marks_and_says_how_far_they_go(self):
        card = self._talk()
        outline = marks.outline(card, self.TALK)
        self.assertEqual(['turns', 'lines', 'words', 'beeps'], list(outline))
        self.assertEqual({'turns': (2, 0.0, 12.0), 'lines': (3, 0.0, 12.0), 'words': (6, 0.5, 10.0),
                          'beeps': (2, 4.0, 9.5)},
                         {key: (row['count'], row['start'], row['end']) for key, row in outline.items()})
        for track in self.TALK:
            self.assertEqual(marks.describe(track),
                             {name: outline[track.key][name] for name in marks.describe(track)},
                             'with what the track states, as the registry gives it')
        self.assertEqual(('computed', 'stored', 'nested', True),
                         (outline['turns']['rows'], outline['lines']['rows'], outline['words']['rows'],
                          outline['lines']['main']))
        self.assertEqual({'count': 2, 'start': 0.0, 'end': None},
                         marks.extent([{'start': 5.0, 'end': None}, {'start': 0.0, 'end': 3.0}]),
                         'an open mark : the end is not known, and none is made up')
        self.assertEqual({'count': 0, 'start': None, 'end': None}, marks.extent([]))


DRAFT = Path(settings.BASE_DIR) / 'manifests' / 'app_drafts' / 'writer.json'


class TracksInTheManifestTest(SimpleTestCase):
    """Schema-driven to the end : the statement of an app is a facet of its manifest
    (`inspector.tracks`), which the generator replays in the `ready()` of an app born from it."""

    STATED = (
        Track('turns', "Tours d'un échange", runs_of='lines', by='speaker', origin='runs',
              color_by='speaker', scale=marks.CATEGORY),
        Track('lines', 'Lignes', source='wama.common.utils.durations:format_clock',
              fields=(('start', 'start_time'), ('end', 'end_time')),
              attributes=('text', ('speaker', 'speaker_id')), parent='turns', constraint=INCLUSION,
              main=True, gestures=('split', 'merge', 'mask', 'extract'), edits=marks.DERIVED),
        Track('beeps', 'Bips', source='beeps', kind=DataType.EVENTS, fields=(('time', 'ts'),),
              attributes=('level', 'gap'), parent='lines', parent_ref='line',
              color_by='level', scale=marks.SEVERITY, steps=('low', 'mid', 'high')),
    )

    def _manifest(self, tracks=None, model=None):
        manifest = json.loads(DRAFT.read_text(encoding='utf-8'))
        item = manifest['body']['processing']['item_model']
        stated = [marks.track_to_dict(t) for t in self.STATED] if tracks is None else tracks
        manifest['body'].setdefault('inspector', {})['tracks'] = {model or item: stated}
        return manifest, item

    def test_a_statement_goes_to_data_and_back_unchanged(self):
        for label, tracks in list(marks.registered().items()) + [('t.stated', self.STATED)]:
            with self.subTest(model=label):
                data = [marks.track_to_dict(t) for t in tracks]
                self.assertEqual(data, json.loads(json.dumps(data)), 'plain data')
                self.assertEqual(tuple(tracks), tuple(marks.track_from_dict(d) for d in data))
        self.assertEqual({'key': 'a', 'label': 'A', 'source': 'rows'},
                         marks.track_to_dict(Track('a', 'A', source='rows')), 'no default written')
        # A manifest keeps its keys SORTED : the order of the fields and of the attributes of a
        # track carries no meaning, and a track read back from it is the one that was stated.
        stated = Track('a', 'A', source='rows', fields=(('start', 't0'), ('end', 't1')),
                       attributes=('text', ('speaker', 'speaker_id'), 'level'))
        stored = json.loads(json.dumps(marks.track_to_dict(stated), sort_keys=True))
        self.assertEqual(stated, marks.track_from_dict(stored))
        self.assertEqual(stated, Track('a', 'A', source='rows', fields=(('end', 't1'), ('start', 't0')),
                                       attributes=('level', ('speaker', 'speaker_id'), 'text')))
        with self.assertRaises(marks.InvalidTracks):
            marks.track_to_dict(Track('a', 'A', source=len))
        with self.assertRaises(marks.InvalidTracks):
            marks.track_from_dict({'key': 'a', 'label': 'A', 'source': 'rows', 'colour': 'red'})
        # What the screen and the gestures have to know goes the same way : the two bounds of an
        # intensity keep their ORDER (calm first, even when it is the higher number), the gestures
        # are a set.
        shown = Track('a', 'A', source='rows', attributes=('gap',), main=True, color_by='gap',
                      scale=marks.INTENSITY, steps=(4.0, 2.0), gestures=('split', 'mask', 'split'),
                      edits=marks.DERIVED)
        self.assertEqual([], marks.validate((shown,)))
        data = json.loads(json.dumps(marks.track_to_dict(shown), sort_keys=True))
        self.assertEqual(([4.0, 2.0], ['mask', 'split'], True), (data['steps'], data['gestures'],
                                                                data['main']))
        self.assertEqual(shown, marks.track_from_dict(data))

    def test_the_facet_of_an_app_is_what_it_registered(self):
        from wama.common.manifests.builtin.app import _inspector
        from wama.common.manifests.codegen.source_safety import source_safety_errors
        seen = 0
        for label, tracks in marks.registered().items():
            app, model = label.split('.')[0], django_apps.get_model(label).__name__
            with self.subTest(model=label):
                facet = _inspector(app).get('tracks') or {}
                self.assertEqual([marks.track_to_dict(t) for t in tracks], facet.get(model))
                self.assertEqual([], source_safety_errors({'inspector': {'tracks': facet}}))
                seen += 1
        self.assertTrue(seen)
        self.assertNotIn('tracks', _inspector('no_such_app'), 'absent when nothing is stated')

    def test_the_generator_replays_the_statement_in_the_ready_of_the_app(self):
        from wama.common.manifests.codegen.apps_gen import render_apps
        manifest, item = self._manifest()
        source, reason = render_apps(manifest)
        self.assertIsNotNone(source, reason)
        compile(source, 'apps.py', 'exec')
        calls = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Call)
                 and getattr(node.func, 'id', '') == 'register_tracks']
        self.assertEqual(1, len(calls))
        self.assertEqual(item, calls[0].args[0].id)
        written = eval(compile(ast.Expression(calls[0].args[1]), 'tracks', 'eval'), {'Track': Track})
        self.assertEqual(self.STATED, written, 'the same tracks, from literals only')
        self.assertIn('from wama.common.catalog.marks import Track, register_tracks', source)
        plain, _reason = render_apps(json.loads(DRAFT.read_text(encoding='utf-8')))
        self.assertNotIn('register_tracks', plain, 'nothing for an app that states none')

    def test_a_statement_the_generator_cannot_replay_stops_the_rendering(self):
        from wama.common.manifests.codegen.apps_gen import render_apps
        good = [marks.track_to_dict(t) for t in self.STATED]
        cases = {
            'a model of another app': self._manifest(model='Stranger')[0],
            'an unknown field': self._manifest([{**good[2], 'colour': 'red'}])[0],
            'a parent that is not stated': self._manifest(good[1:2])[0],
        }
        for case, manifest in cases.items():
            with self.subTest(case=case):
                source, reason = render_apps(manifest)
                self.assertIsNone(source)
                self.assertIn('inspector.tracks', reason)

    def test_a_value_that_would_leave_its_place_in_the_code_is_turned_down(self):
        from wama.common.manifests.codegen.source_safety import source_safety_errors
        good = [marks.track_to_dict(t) for t in self.STATED]
        self.assertEqual([], source_safety_errors({'inspector': {'tracks': {'Item': good}}}))
        hostile = "x'); import os  #"
        for field in ('key', 'source', 'parent', 'origin'):
            with self.subTest(field=field):
                bad = copy.deepcopy(good)
                bad[1][field] = hostile
                self.assertTrue(source_safety_errors({'inspector': {'tracks': {'Item': bad}}}))
        for source in ('os:system', 'wama.x:y; z', 'subprocess.run'):
            with self.subTest(source=source):
                bad = copy.deepcopy(good)
                bad[1]['source'] = source
                self.assertTrue(source_safety_errors({'inspector': {'tracks': {'Item': bad}}}))


# ── THE DATABASE does not drift further (ROUTE §10.7.11) ─────────────────────────────────────────
# Fabien, 2026-12-06 : « j'aimerais que l'alignement de la bdd n'empire pas pour ne pas complexifier
# ce réalignement ». The target is written in §10.7.11 — ONE composition link common to every model,
# ONE table of marks with a native range — and nothing of it is built yet (D12). Meanwhile the
# models write time and nesting their own way : what is there is listed below, measured on
# 2026-12-06 from the models, and the lists can only SHRINK. A model that adds a time interval in
# two columns, or a link to itself, is a new writing to realign later : its marks are stated as
# tracks and read by the common reader (`catalog/marks.register_tracks`), its parts wait for the
# common link — or the list grows by a DECISION, with its reason, never to let a commit through.

#: Time intervals written in two columns, by model (a twin folded onto its source).
TIME_COLUMNS_TO_REALIGN = {
    'cam_analyzer.ConflictEvent': {('t_start', 't_end')},
    'cam_analyzer.LaneEvent': {('t_enter', 't_exit')},
    'cam_analyzer.TemporalSegment': {('start_time', 'end_time')},
    'transcriber.TranscriptSegment': {('start_time', 'end_time')},
}
#: Links of a model to ITSELF that nest cards outside the common link — to realign. A link stated
#: by a common abstract brick is ONE writing, under the brick's name : a new app that adopts the
#: brick takes the common route of today, it does not add a writing.
SELF_LINKS_TO_REALIGN = {
    'common.DerivedCardMixin.derived_from': "a card born of another card of the same model (a "
                                            "stem from a separation, `utils/derived_cards`) : "
                                            "composition, piece 1",
    'studio.StudioRun.parent': "the elements of a batch run : the batch, piece 3",
}
#: Links of a model to itself that are not parts of a card, with their reason.
SELF_LINKS_OF_ANOTHER_NATURE = {
    'common.OrgUnit.parent': "the tree of organisational units (lab, teams) : not a card",
    'common.MemoryItem.superseded_by': "the chain of merged memories : a version, not a part",
}

#: The two bounds of an interval, as a word of a field name (`t_enter` / `t_exit`) — and a start
#: with its LENGTH (`start_s` / `duration_s`), the same interval written otherwise. Sharpened at the
#: revérification of 2026-12-06 (fresh reviewer : onset / offset of a note, start / stop, from / to
#: and start + duration slipped through). `in` / `out` stay out : `fade_in` / `fade_out` are lengths.
_BOUNDS = (('start', 'end'), ('begin', 'end'), ('enter', 'exit'), ('onset', 'offset'),
           ('start', 'stop'), ('from', 'to'), ('start', 'duration'), ('onset', 'duration'),
           ('start', 'length'))
#: Words of a unit, left out when the two bounds are matched : `start_time` goes with
#: `duration_seconds` as `take_start` with `take_duration` (second reviewer of 2026-12-06 — the two
#: spellings of the models differ by their unit, and a word swapped did not see them).
_UNITS = frozenset(('t', 'time', 's', 'sec', 'secs', 'seconds', 'ms'))


def _rest(words, bound):
    """What a bound's name says besides the bound and its unit : two bounds of ONE interval say
    the same."""
    return tuple(w for w in words if w != bound and w not in _UNITS)


def _stated_by(model, name):
    """The common abstract brick that states the field `name` of `model`, or None — its
    many-to-many links included (Django keeps them apart from `local_fields`)."""
    for base in model.__mro__[1:]:
        meta = getattr(base, '_meta', None)
        if meta is not None and meta.abstract and any(
                f.name == name for f in (*meta.local_fields, *meta.local_many_to_many)):
            return base
    return None


def schema_writings(model_classes=None):
    """`({model: {(low, high)}}, {model.field})` — the time intervals the models write in two
    numeric columns, and their links to themselves. A twin is folded onto its source (same code) ;
    a link stated by an abstract brick is named after the brick."""
    from django.db import models

    from wama.common.sandbox import twin_source
    numbers = (models.FloatField, models.DecimalField, models.IntegerField, models.DurationField)
    sources, times, links = {}, {}, set()
    for model in (django_apps.get_models() if model_classes is None else model_classes):
        meta = model._meta
        if meta.app_label not in sources:
            sources[meta.app_label] = twin_source(meta.app_label) or meta.app_label
        label = f'{sources[meta.app_label]}.{meta.object_name}'
        numeric = {f.name for f in meta.concrete_fields if isinstance(f, numbers)}
        for name in numeric:
            words = name.split('_')
            for low, high in _BOUNDS:
                if low not in words:
                    continue
                for other in numeric:
                    others = other.split('_')
                    if high in others and _rest(words, low) == _rest(others, high):
                        times.setdefault(label, set()).add((name, other))
        # A many-to-many to itself is a link to itself too (`concrete_fields` leaves it out).
        for field in (*meta.concrete_fields, *meta.local_many_to_many):
            if field.is_relation and field.related_model is model:
                brick = _stated_by(model, field.name)
                owner = f'{brick._meta.app_label}.{brick.__name__}' if brick else label
                links.add(f'{owner}.{field.name}')
    return times, links


#: The tables that link two ELEMENTS, each by its address (`app`, `object_type`, `object_id`, the
#: convention of `process_runs.address`) : the LINEAGE, and only it (`ROUTE §10.7.17`, decision of
#: Fabien of 2026-12-26 — « une seule table »). A second one would be a second writing of « what
#: comes from what » ; its links are written in the lineage (`services/lineage.record`).
ELEMENT_LINK_TABLES = {'common.LineageLink'}


def element_link_tables(model_classes=None) -> set:
    """The models that carry TWO element addresses or more — a prefix `p` with `p_app`,
    `p_object_type` and `p_object_id` (the bare one included, `app` / `object_type` / `object_id`)."""
    found = set()
    for model in (django_apps.get_models() if model_classes is None else model_classes):
        names = {f.name for f in model._meta.concrete_fields}
        prefixes = {name[:-len('object_type')] for name in names if name.endswith('object_type')}
        addresses = [p for p in prefixes
                     if {f'{p}app', f'{p}object_type', f'{p}object_id'} <= names]
        if len(addresses) >= 2:
            found.add(model._meta.label)
    return found


class DatabaseDoesNotDriftTest(SimpleTestCase):
    """The writings of time and nesting in the database can only shrink (`ROUTE §10.7.11`)."""

    def test_no_model_adds_a_time_interval_in_two_columns(self):
        times, _links = schema_writings()
        new = {k: sorted(v - TIME_COLUMNS_TO_REALIGN.get(k, set())) for k, v in times.items()
               if v - TIME_COLUMNS_TO_REALIGN.get(k, set())}
        gone = {k: sorted(v - times.get(k, set())) for k, v in TIME_COLUMNS_TO_REALIGN.items()
                if v - times.get(k, set())}
        self.assertEqual({}, new, "un intervalle de temps en deux colonnes de plus : ses marques se "
                                  "disent en pistes (`catalog/marks.register_tracks`), la table commune "
                                  "à plage native viendra (ROUTE §10.7.11)")
        self.assertEqual({}, gone, "réaligné : le retirer de TIME_COLUMNS_TO_REALIGN")

    def test_no_model_adds_a_link_to_itself(self):
        _times, links = schema_writings()
        known = set(SELF_LINKS_TO_REALIGN) | set(SELF_LINKS_OF_ANOTHER_NATURE)
        self.assertEqual([], sorted(links - known),
                         "un lien d'un modèle vers lui-même de plus : les parties d'une card attendent "
                         "le lien de composition commun (ROUTE §10.7.11) ; un arbre d'une autre nature "
                         "entre dans SELF_LINKS_OF_ANOTHER_NATURE avec sa raison, sur décision")
        self.assertEqual([], sorted(known - links), "réaligné ou retiré : le retirer de la liste")

    def test_only_the_lineage_links_two_elements(self):
        self.assertEqual(ELEMENT_LINK_TABLES, element_link_tables(),
                         "une seconde table qui relie deux éléments par leur adresse : « ce qui est issu "
                         "de quoi » s'écrit dans la filiation (`services/lineage.record`, ROUTE §10.7.17)")

    def test_the_measure_sees_a_table_with_two_addresses(self):
        from django.apps.registry import Apps
        from django.db import models

        class Pair(models.Model):
            app = models.CharField(max_length=9)
            object_type = models.CharField(max_length=9)
            object_id = models.CharField(max_length=9)
            other_app = models.CharField(max_length=9)
            other_object_type = models.CharField(max_length=9)
            other_object_id = models.CharField(max_length=9)

            class Meta:
                app_label = 'common'
                apps = Apps()

        class Single(models.Model):
            app = models.CharField(max_length=9)
            object_type = models.CharField(max_length=9)
            object_id = models.CharField(max_length=9)
            source_object_type = models.CharField(max_length=9)

            class Meta:
                app_label = 'common'
                apps = Apps()
        self.assertEqual({'common.Pair'}, element_link_tables([Pair, Single]))

    def test_the_measure_sees_a_new_interval_and_a_new_link(self):
        from django.apps.registry import Apps
        from django.db import models

        # An EMPTY registry : `isolate_apps('wama.common')` would run `CommonConfig.ready()` again,
        # and the media guard would take the test media for the real ones.
        class Brick(models.Model):
            twins = models.ManyToManyField('self')

            class Meta:
                abstract = True
                app_label = 'common'

        class Clip(Brick):
            clip_start = models.FloatField()
            clip_end = models.FloatField()
            fade_in = models.FloatField()
            fade_out = models.FloatField()
            audio_start = models.FloatField()
            audio_end = models.FloatField()
            note_onset = models.FloatField()
            note_offset = models.FloatField()
            take_start = models.FloatField()
            take_duration = models.FloatField()
            start_time = models.FloatField()
            duration_seconds = models.FloatField()
            part_of = models.ForeignKey('self', null=True, on_delete=models.CASCADE)
            echoes = models.ManyToManyField('self')

            class Meta:
                app_label = 'common'
                apps = Apps()
        times, links = schema_writings([Clip])
        self.assertEqual({'common.Clip': {('audio_start', 'audio_end'), ('clip_start', 'clip_end'),
                                          ('note_onset', 'note_offset'), ('take_start', 'take_duration'),
                                          ('start_time', 'duration_seconds')}},
                         times, 'EVERY interval of a model, a start with its length included, whatever '
                                'their units ; a fade is a length, not an interval')
        self.assertEqual({'common.Clip.part_of', 'common.Clip.echoes', 'common.Brick.twins'}, links,
                         'a many-to-many to itself is a link to itself ; stated by an abstract brick, '
                         'it is the brick’s')

    def test_a_link_stated_by_a_common_brick_is_one_writing(self):
        from django.apps.registry import Apps

        from wama.common.models import DerivedCardMixin
        registry = Apps()

        class Take(DerivedCardMixin):
            class Meta:
                app_label = 'common'
                apps = registry

        class Mix(DerivedCardMixin):
            class Meta:
                app_label = 'common'
                apps = registry
        _times, links = schema_writings([Take, Mix])
        self.assertEqual({'common.DerivedCardMixin.derived_from'}, links,
                         'a second adopter of the brick adds no writing')

