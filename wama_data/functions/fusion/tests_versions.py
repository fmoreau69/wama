"""The fusion of VERSIONS (`versions.py`, 2026-12-21) — synthetic truths, one test per rule of its
header: what is set aside, and the four statuses of a passage of timed text."""
from django.test import SimpleTestCase

from .versions import (AGREE, AGREEMENT, ATTENTION, CONFLICT, DIVERGENCE, LEVELS, RESOLVED,
                       SET_ASIDE_SIGMAS, UNTRANSCRIBED, agreement, set_aside, vote, vote_timed_text)


def _seg(start, end, text, **extra):
    return {'start_time': start, 'end_time': end, 'text': text, **extra}


class SetAsideTest(SimpleTestCase):

    def test_only_a_version_beyond_k_standard_deviations_is_set_aside(self):
        isolations = {'a': 0.10, 'b': 0.11, 'c': 0.09, 'd': 0.10, 'e': 0.12, 'f': 0.95}
        self.assertEqual({'f'}, set_aside(isolations))
        self.assertEqual(2.0, SET_ASIDE_SIGMAS, 'the measured threshold (34 real lots)')

    def test_too_few_versions_or_no_spread_set_nobody_aside(self):
        self.assertEqual(set(), set_aside({'a': 0.1, 'b': 0.9}), 'two versions: a conflict, no one')
        self.assertEqual(set(), set_aside({'a': 0.1, 'b': 0.9, 'c': 0.1}), 'z ≤ √2 below six')
        self.assertEqual(set(), set_aside({'a': 0.2, 'b': 0.2, 'c': 0.2, 'd': 0.2}))
        self.assertEqual(set(), set_aside({'a': None, 'b': 0.1, 'c': 0.9}), 'unknown does not count')


class VoteTest(SimpleTestCase):

    def test_the_four_statuses(self):
        order = ['a', 'b', 'c']
        agree = vote({'a': 'bonjour à tous', 'b': 'Bonjour à tous.', 'c': 'bonjour à tous'}, order)
        self.assertEqual((AGREE, 'bonjour à tous', ['a', 'b', 'c'], []),
                         (agree['status'], agree['text'], agree['roles'], agree['alternatives']))
        # The pivot is the minority: the majority is kept, the pivot's text stays proposed.
        resolved = vote({'a': 'il est parti', 'b': 'il est sorti hier', 'c': 'il est sorti hier'}, order)
        self.assertEqual((RESOLVED, 'il est sorti hier', ['b', 'c']),
                         (resolved['status'], resolved['text'], resolved['roles']))
        self.assertEqual([{'text': 'il est parti', 'roles': ['a']}], resolved['alternatives'])
        # No majority: the least isolated version (first of the order) is kept.
        conflict = vote({'a': 'un deux', 'b': 'trois quatre', 'c': 'cinq six'}, order)
        self.assertEqual((CONFLICT, 'un deux', ['a']),
                         (conflict['status'], conflict['text'], conflict['roles']))
        self.assertEqual(2, len(conflict['alternatives']))
        # Heard by one, untranscribed by the majority: nothing kept, what was heard proposed.
        silent = vote({'a': '', 'b': '', 'c': 'euh oui'}, order)
        self.assertEqual((UNTRANSCRIBED, '', [{'text': 'euh oui', 'roles': ['c']}]),
                         (silent['status'], silent['text'], silent['alternatives']))

    def test_two_versions_that_differ_make_a_conflict_that_keeps_the_pivot(self):
        both = vote({'a': 'oui', 'b': 'non merci beaucoup'}, ['a', 'b'])
        self.assertEqual((CONFLICT, 'oui'), (both['status'], both['text']))


class VoteTimedTextTest(SimpleTestCase):

    def test_passages_follow_the_pivot_and_what_it_missed_is_still_voted(self):
        pivot = [_seg(0, 2, 'bonjour à tous', speaker='S1', words=[1]),
                 _seg(2, 4, 'il est parti', words=[2])]
        other = [_seg(0, 1, 'bonjour'), _seg(1, 2, 'à tous'), _seg(2, 4, 'il est sorti hier'),
                 _seg(6, 7, 'merci')]
        third = [_seg(0, 2, 'bonjour à tous'), _seg(2.1, 4, 'il est sorti hier'), _seg(6.2, 7.5, 'merci')]
        out = vote_timed_text({'a': pivot, 'b': other, 'c': third}, ['a', 'b', 'c'])
        self.assertEqual('a', out['pivot'])
        self.assertEqual([AGREE, RESOLVED, RESOLVED], [p['status'] for p in out['passages']])
        # The pivot's segmentation and fields are kept; the third passage is the one it missed.
        self.assertEqual([(0.0, 2.0, 'bonjour à tous', 'S1'), (2.0, 4.0, 'il est sorti hier', None),
                          (6.0, 7.5, 'merci', None)],
                         [(s['start_time'], s['end_time'], s['text'], s.get('speaker'))
                          for s in out['segments']])
        self.assertEqual('bonjour à tous il est sorti hier merci', out['text'])
        # The word timings follow their own text only.
        self.assertEqual([[1], None, None], [s.get('words') for s in out['segments']])
        self.assertEqual({AGREE: 1, RESOLVED: 2, CONFLICT: 0, UNTRANSCRIBED: 0}, out['counts'])
        self.assertAlmostEqual(2.0, out['seconds'][AGREE])

    def test_a_passage_heard_by_one_version_only_makes_no_segment(self):
        out = vote_timed_text({'a': [_seg(0, 1, 'oui')], 'b': [_seg(0, 1, 'oui')],
                               'c': [_seg(0, 1, 'oui'), _seg(5, 6, 'hum')]}, ['a', 'b', 'c'])
        self.assertEqual([AGREE, UNTRANSCRIBED], [p['status'] for p in out['passages']])
        self.assertEqual(['oui'], [s['text'] for s in out['segments']])
        self.assertEqual([{'text': 'hum', 'roles': ['c']}], out['passages'][1]['alternatives'])

    def test_nothing_to_fuse_gives_an_empty_version(self):
        out = vote_timed_text({})
        self.assertEqual(('', [], ''), (out['pivot'], out['segments'], out['text']))

    def test_a_text_taken_from_another_version_brings_its_own_word_timings(self):
        """The kept text came from `b`: its timed words and confidence are b's, not the pivot's."""
        words = [{'word': 'il', 'start': 2.0, 'end': 2.2}, {'word': 'est', 'start': 2.2, 'end': 2.4},
                 {'word': 'sorti', 'start': 2.4, 'end': 2.8}]
        out = vote_timed_text({'a': [_seg(2, 3, 'il part', words=[{'word': 'il'}], confidence=0.4)],
                               'b': [_seg(2, 3, 'il est sorti', words=words, confidence=0.9)],
                               'c': [_seg(2, 3, 'il est sorti')]}, ['a', 'b', 'c'])
        self.assertEqual((words, 0.9), (out['segments'][0]['words'], out['segments'][0]['confidence']))
        # The words of the agreement carry their time when the kept text has timed words.
        self.assertEqual([(2.0, AGREEMENT), (2.2, ATTENTION), (2.4, ATTENTION)],
                         [(w['start'], w['level']) for w in out['passages'][0]['words']])


class AgreementTest(SimpleTestCase):
    """The AGREEMENT of the versions on the kept text, word by word (header, point 3) — the names of
    `divergence.SEUILS`, green only when all say the same WORDS; `exact` is the strict verbatim nuance."""

    def test_the_levels_are_the_names_of_the_divergence_thresholds(self):
        from wama.common.services.divergence import SEUILS
        self.assertEqual(tuple(name for _bound, name in SEUILS), LEVELS)

    def test_same_words_is_green_and_exact_only_when_casing_and_punctuation_agree_too(self):
        micro = agreement({'a': 'Bonjour à tous.', 'b': 'bonjour à tous'}, 'Bonjour à tous.')
        self.assertEqual((AGREEMENT, False, 0.0), (micro['level'], micro['exact'], micro['divergence']))
        exact = agreement({'a': 'Bonjour  à tous.', 'b': 'Bonjour à tous.'}, 'Bonjour à tous.')
        self.assertEqual((AGREEMENT, True), (exact['level'], exact['exact']))

    def test_one_word_differing_is_never_green_even_under_the_first_threshold(self):
        long = 'un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze'
        found = agreement({'a': long, 'b': long, 'c': long.replace('sept', 'cet')}, long)
        from wama.common.services.divergence import SEUILS
        self.assertLess(found['divergence'], SEUILS[0][0], 'under the first threshold')
        self.assertEqual(ATTENTION, found['level'])
        self.assertEqual(ATTENTION, found['words'][6]['level'], 'two out of three: a majority')
        self.assertEqual({AGREEMENT}, {w['level'] for i, w in enumerate(found['words']) if i != 6})

    def test_a_complete_divergence_is_red_word_by_word_too(self):
        found = agreement({'a': 'un deux', 'b': 'trois quatre', 'c': 'cinq six'}, 'un deux')
        self.assertEqual(DIVERGENCE, found['level'])
        self.assertEqual([DIVERGENCE, DIVERGENCE], [w['level'] for w in found['words']])

    def test_nothing_kept_is_out_of_the_scale(self):
        self.assertEqual((None, []), tuple(agreement({'a': '', 'b': 'hum'}, '')[k] for k in ('level', 'words')))

    def test_a_timed_word_that_covers_several_comparable_words_takes_the_lowest(self):
        timed = [{'word': "aujourd'hui", 'start': 0.0, 'end': 0.5}, {'word': 'oui', 'start': 0.5, 'end': 0.7}]
        found = agreement({'a': "aujourd'hui oui", 'b': 'aujourd oui', 'c': "aujourd'hui oui"},
                          "aujourd'hui oui", timed)
        self.assertEqual([("aujourd'hui", ATTENTION), ('oui', AGREEMENT)],
                         [(w['word'], w['level']) for w in found['words']])
