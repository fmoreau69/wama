"""The fusion of VERSIONS (`versions.py`, 2026-12-21; the vote word by word, 2026-12-28) — synthetic
truths, one test per rule of its header: what is set aside, the word vote, the four statuses."""
from unittest import mock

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
        # Whatever the second says, more or less: two versions never outvote the pivot.
        for other in ('oui oui merci', '', 'oui'):
            self.assertEqual('oui', vote({'a': 'oui', 'b': other}, ['a', 'b'])['text'], other)
        silent = vote({'a': '', 'b': 'merci'}, ['a', 'b'])
        self.assertEqual((CONFLICT, ''), (silent['status'], silent['text']))

    def test_each_word_is_voted_and_a_sentence_no_version_said_is_told_composed(self):
        """Two errors in two versions, never the same: the majority corrects both. The sentence kept was
        said by none of them: the passage says so, and what each one said stays readable."""
        out = vote({'a': 'il est parti hier soir à Lyon', 'b': 'il est sorti hier soir à Lyon',
                    'c': 'il est sorti mercredi soir à Dijon'}, ['a', 'b', 'c'])
        self.assertEqual(('il est sorti hier soir à Lyon', False, ['b']),
                         (out['text'], out['composed'], out['roles']))
        # One word in seven differs: never hidden, whatever the length of the passage.
        self.assertIn('il est parti hier soir à Lyon', [other['text'] for other in out['alternatives']])
        out = vote({'a': 'il est parti hier soir à Lyon', 'b': 'il est sorti mercredi soir à Lyon',
                    'c': 'il est sorti hier soir à Dijon'}, ['a', 'b', 'c'])
        self.assertEqual(('il est sorti hier soir à Lyon', True, RESOLVED),
                         (out['text'], out['composed'], out['status']))
        self.assertEqual(['a', 'b', 'c'], sorted(out['roles'] + [
            role for other in out['alternatives'] for role in other['roles']]))

    def test_where_the_pivot_is_silent_what_most_versions_heard_is_never_dropped_silently(self):
        """Two of three heard something there and disagree: no majority, but keeping the pivot's silence
        would lose it without a word (a whole meeting, 2026-12-28)."""
        out = vote({'a': '', 'b': 'bonjour tout le monde', 'c': 'au revoir les amis'}, ['a', 'b', 'c'])
        self.assertEqual((CONFLICT, 'bonjour tout le monde'), (out['status'], out['text']))
        self.assertIn('au revoir les amis', [other['text'] for other in out['alternatives']])

    def test_a_silence_weighs_less_than_a_word_heard(self):
        """Engines err by omission, hardly ever by addition: three of seven that heard the same word are
        kept against four silent ones; two against five are not. With three versions, two silences win."""
        def kept(heard, silent):
            texts = {f'v{i}': 'oui euh merci' if i < heard else 'oui merci' for i in range(heard + silent)}
            out = vote(texts, sorted(texts, reverse=True))
            return out['text'], out['status']
        self.assertEqual(('oui euh merci', CONFLICT), kept(3, 4))
        self.assertEqual(('oui merci', RESOLVED), kept(2, 5))
        self.assertEqual(('oui merci', RESOLVED), kept(1, 2))

    def test_the_writing_is_kept_apostrophes_hyphens_and_punctuation(self):
        text = "Peux-tu (vraiment) l'écrire : « aujourd'hui » ?"
        self.assertEqual(text, vote({'a': text, 'b': 'peux tu vraiment l écrire aujourd hui'}, ['a', 'b'])['text'])
        # A word replaced inside a hyphenated or elided group stays glued only where it was written so.
        out = vote({'a': "c'est l'autre.", 'b': "c'était l'autre", 'c': 'c était l’autre'}, ['a', 'b', 'c'])
        self.assertEqual("c'était l'autre", out['text'])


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
                          (6.0, 7.0, 'merci', None)],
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

    def test_a_long_segment_is_shared_between_the_passages_it_faces_and_never_repeated(self):
        """Engines cut differently (measured 2026-12-28: 1.5 s for one, 30 s for another). Two long-cut
        versions had the majority on EVERY short passage of the pivot: the best version repeated their
        whole text each time (a meeting of 4 600 words came out with 13 700)."""
        short = [_seg(0, 1, 'bonjour à tous'), _seg(1, 2, 'on commence la réunion'), _seg(2, 3, 'merci')]
        long = [_seg(0, 3, 'Bonjour à tous, on commence la séance. Merci !')]
        for order in (['a', 'b', 'c'], ['b', 'a', 'c']):
            out = vote_timed_text({'a': short, 'b': long, 'c': [dict(s) for s in long]}, order)
            self.assertEqual(1, out['text'].lower().count('bonjour'), order)
            self.assertEqual(1, out['text'].lower().count('merci'), order)
        out = vote_timed_text({'a': short, 'b': long, 'c': [dict(s) for s in long]}, ['a', 'b', 'c'])
        self.assertEqual(['bonjour à tous', 'on commence la séance.', 'merci'],
                         [s['text'] for s in out['segments']], 'each word faces ONE passage')
        self.assertEqual([AGREE, RESOLVED, AGREE], [p['status'] for p in out['passages']])

    def test_a_shared_segment_takes_its_timed_words_along_and_loses_none(self):
        words = [{'word': w, 'start': i / 2, 'end': i / 2 + 0.4}
                 for i, w in enumerate([' il', ' est', ' sorti', ' hier', ' soir'])]
        long = [_seg(0, 3, 'il est sorti hier soir', words=words)]
        out = vote_timed_text({'a': [_seg(0, 1.5, 'il est parti'), _seg(1.5, 3, 'hier')],
                               'b': long, 'c': [dict(s) for s in long]}, ['a', 'b', 'c'])
        self.assertEqual(['il est sorti', 'hier soir'], [s['text'] for s in out['segments']])
        self.assertEqual(words, [w for s in out['segments'] for w in s['words']])

    def test_what_the_pivot_did_not_hear_gathers_a_long_segment_and_short_ones(self):
        """The pivot missed a stretch that one version holds inside a long segment and another in short
        ones: they vote TOGETHER, in a passage of its own, in the order of the time."""
        out = vote_timed_text({
            'a': [_seg(0, 2, 'bonjour à tous'), _seg(20, 22, 'on commence')],
            'b': [_seg(0, 22, 'bonjour à tous merci de votre venue on commence')],
            'c': [_seg(0, 2, 'bonjour à tous'), _seg(8, 11, 'merci de votre venue'),
                  _seg(20, 22, 'on commence')]}, ['a', 'b', 'c'])
        self.assertEqual([(0, 'bonjour à tous'), (8, 'merci de votre venue'), (20, 'on commence')],
                         [(s['start_time'], s['text']) for s in out['segments']])

    def test_a_word_said_elsewhere_in_time_never_replaces_a_word_of_the_pivot(self):
        out = vote_timed_text({'a': [_seg(0, 2, 'il est parti')],
                               'b': [_seg(0, 2, 'il est'), _seg(9, 10, 'merci')],
                               'c': [_seg(0, 2, 'il est'), _seg(9, 10, 'merci')]}, ['a', 'b', 'c'])
        self.assertEqual([(0, 'il est'), (9, 'merci')],
                         [(s['start_time'], s['text']) for s in out['segments']])

    def test_a_drifting_clock_does_not_double_what_was_heard(self):
        """An engine dates the same words elsewhere: they are still the pivot's words."""
        out = vote_timed_text({'a': [_seg(0, 2, 'bonjour à tous'), _seg(2, 4, 'on commence')],
                               'b': [_seg(5, 7, 'bonjour à tous'), _seg(7, 9, 'on commence')],
                               'c': [_seg(0, 2, 'bonjour à tous'), _seg(2, 4, 'on commence')]},
                              ['a', 'b', 'c'])
        self.assertEqual('bonjour à tous on commence', out['text'])
        self.assertEqual([AGREE, AGREE], [p['status'] for p in out['passages']])
        # And they still vote against his: a word that differs takes the place of the word it faces.
        out = vote_timed_text({'a': [_seg(0, 2, 'bonjour à tous')], 'b': [_seg(5, 7, 'bonjour à vous')],
                               'c': [_seg(0, 2, 'bonjour à vous')]}, ['a', 'b', 'c'])
        self.assertEqual([(0, 'bonjour à vous')], [(s['start_time'], s['text']) for s in out['segments']])

    def test_a_version_without_timed_words_takes_the_time_of_another_that_said_them(self):
        words = [{'word': 'il', 'start': 0.0, 'end': 0.2}, {'word': 'est', 'start': 0.2, 'end': 0.4},
                 {'word': 'sorti', 'start': 0.4, 'end': 0.9}]
        out = vote_timed_text({'a': [_seg(0, 1, 'Il est sorti.')],
                               'b': [_seg(0, 1, 'il est sorti', words=words)]}, ['a', 'b'])
        self.assertEqual([('Il', 0.0), ('est', 0.2), ('sorti.', 0.4)],
                         [(w['word'], w['start']) for w in out['segments'][0]['words']])

    def test_a_long_passage_is_cut_where_a_finer_version_changes_segment_and_no_word_moves(self):
        from wama_data.functions.fusion import versions as module
        long = [_seg(0, 30, 'un deux trois quatre cinq six sept huit', speaker_id='S1')]
        fine = [_seg(0, 6, 'un deux'), _seg(6, 8, 'trois'), _seg(8, 20, 'quatre sinq'), _seg(20, 30, 'six sept huit')]
        cut = vote_timed_text({'long': long, 'fine': fine, 'third': long}, ['long', 'fine', 'third'])
        # « quatre » opens at 8 s, two seconds after the part before it : too short a part, it stays with it.
        self.assertEqual([(0.0, 6.0, 'un deux'), (6.0, 20.0, 'trois quatre cinq'), (20.0, 30.0, 'six sept huit')],
                         [(s['start_time'], s['end_time'], s['text']) for s in cut['segments']])
        self.assertEqual(['S1'] * 3, [s['speaker_id'] for s in cut['segments']])
        self.assertEqual(['agree', 'resolved', 'agree'], [p['status'] for p in cut['passages']])
        with mock.patch.object(module, 'LONG_PASSAGE', 60.0):
            whole = vote_timed_text({'long': long, 'fine': fine, 'third': long}, ['long', 'fine', 'third'])
        self.assertEqual((1, cut['text']), (len(whole['segments']), whole['text']))
        alone = vote_timed_text({'long': long, 'third': long}, ['long', 'third'])
        self.assertEqual(1, len(alone['segments']), 'no finer version : the passage stays whole')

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


class ProjectedAgreementTest(SimpleTestCase):
    """The stored analysis read again on the cutting the PERSON sees (header, point 4), without fusing."""

    VERSIONS = {'a': [{'start_time': 0, 'end_time': 4, 'text': 'Bonjour à tous. Il est sorti hier.'},
                      {'start_time': 4, 'end_time': 6, 'text': 'Merci beaucoup.'}],
                'b': [{'start_time': 0, 'end_time': 4, 'text': 'Bonjour à tous. Il est parti hier.'},
                      {'start_time': 4, 'end_time': 6, 'text': 'Merci beaucoup.'}]}

    def setUp(self):
        from wama_data.functions.fusion.versions import projected, vote_timed_text
        self.passages = vote_timed_text(self.VERSIONS)['passages']
        self.projected = projected

    def _shown(self, *texts, language=None):
        rows = [{'start_time': i, 'end_time': i + 1, 'text': text} for i, text in enumerate(texts)]
        return self.projected(self.passages, rows, language)

    def test_the_same_cutting_says_what_the_passages_say(self):
        shown = self._shown(*(p['text'] for p in self.passages))
        self.assertEqual([(p['level'], p['exact'], p['divergence'], p['status']) for p in self.passages],
                         [(p['level'], p['exact'], p['divergence'], p['status']) for p in shown])
        self.assertEqual([p['words'] for p in self.passages], [p['words'] for p in shown])

    def test_a_split_leaves_the_gap_in_the_only_sentence_that_has_it(self):
        shown = self._shown('Bonjour à tous.', 'Il est sorti hier.', 'Merci beaucoup.')
        self.assertEqual([(AGREEMENT, True), (DIVERGENCE, False), (AGREEMENT, True)],
                         [(p['level'] if p['level'] != ATTENTION else DIVERGENCE, p['exact']) for p in shown])
        text = 'Il est sorti hier.'
        self.assertEqual([('Il', AGREEMENT), ('est', AGREEMENT), ('sorti', DIVERGENCE), ('hier', AGREEMENT)],
                         [(text[a:b], level) for a, b, level, _same in shown[1]['places']])
        # Joined back, the sentences share their gap again.
        self.assertEqual([False], [p['exact'] for p in self._shown(
            'Bonjour à tous. Il est sorti hier. Merci beaucoup.')])

    def test_a_word_the_person_wrote_has_no_level_and_the_sentence_keeps_its_own(self):
        before = self._shown('Bonjour à tous.', 'Il est sorti hier.', 'Merci beaucoup.')
        after = self._shown('Bonjour à tous.', 'Il est vraiment rentré hier.', 'Merci beaucoup.')
        self.assertEqual([p['level'] for p in before], [p['level'] for p in after], 'stable while correcting')
        text = 'Il est vraiment rentré hier.'
        self.assertEqual(['Il', 'est', 'hier'], [text[a:b] for a, b, _level, _same in after[1]['places']])

    def test_another_version_shows_the_words_it_is_alone_to_say(self):
        """2026-12-30: two versions side by side — in the one that lost the vote, what differs is exactly
        what one looks for ; a word written by hand in the corrected text still has no level."""
        texts = ('Bonjour euh à tous.', 'Il est vraiment parti hier.', 'Merci beaucoup.')
        rows = [{'start_time': i, 'end_time': i + 1, 'text': text} for i, text in enumerate(texts)]
        shown = self.projected(self.passages, rows, 'fr', version=True)
        marks = [{text[a:b]: (level, same) for a, b, level, same in p['places']} for text, p in zip(texts, shown)]
        kept = self._shown(*texts, language='fr')[1]['places']
        self.assertEqual((AGREEMENT, False), marks[0]['euh'], 'a hesitation is a small gap')
        self.assertEqual((ATTENTION, False), marks[1]['vraiment'], 'a word the kept text does not have')
        self.assertEqual((DIVERGENCE, False), marks[1]['parti'], 'it stands where « sorti » was kept')
        self.assertEqual((AGREEMENT, True), marks[1]['hier'])
        self.assertEqual(['Il', 'est', 'hier'], [texts[1][a:b] for a, b, _level, _same in kept])

    def test_a_sentence_added_by_hand_is_out_of_the_scale_and_nothing_is_lost(self):
        shown = self._shown('Bonjour à tous.', 'Il est sorti hier.', 'Une phrase inventée ici.', 'Merci beaucoup.')
        self.assertEqual([0, 1, 2, 3], [p['segment'] for p in shown])
        self.assertEqual(shown[3]['level'], AGREEMENT)
        silent = [{'start_time': 9, 'end_time': 10, 'text': '', 'status': 'untranscribed', 'roles': [],
                   'alternatives': [], 'level': None, 'exact': False, 'divergence': None, 'words': []}]
        rows = [{'start_time': 0, 'end_time': 4, 'text': 'Bonjour à tous.'}]
        kept = self.projected(self.passages + silent, rows)
        self.assertEqual([0, None], [p['segment'] for p in kept], 'what was heard and not kept stays shown')
        covered = self.projected(self.passages + silent, rows + [{'start_time': 9, 'end_time': 10, 'text': 'Zzz'}])
        self.assertEqual([0, 1], [p['segment'] for p in covered], '… until the person wrote something there')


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

    def test_a_gap_that_changes_no_meaning_stays_green_when_the_language_is_known(self):
        """2026-12-28 : the pale green. Hesitations, repetitions, punctuation ; an acknowledgement or a
        real word never. Without a language (the vote, its kept passages) nothing changes."""
        kept = 'euh je je pense que oui'
        said = {'a': kept, 'b': 'Je pense que oui.', 'c': kept}
        shown, stored = agreement(said, kept, language='fr'), agreement(said, kept)
        self.assertEqual((AGREEMENT, False), (shown['level'], shown['exact']))
        self.assertEqual({AGREEMENT}, {w['level'] for w in shown['words']})
        self.assertEqual([('euh', False), ('pense', True)],
                         [(w['word'], w['exact']) for w in shown['words'] if w['word'] in ('euh', 'pense')])
        self.assertEqual(ATTENTION, stored['level'])
        for other in ('je pense que', 'je pense que non', ''):
            self.assertNotEqual(AGREEMENT, agreement({'a': kept, 'b': other}, kept, language='fr')['level'], other)
        # In a passage that does differ, the hesitation alone stays pale : the eye goes to the real gap.
        found = agreement({'a': 'euh il est sorti', 'b': 'il est parti'}, 'euh il est sorti', language='fr')
        self.assertEqual([(AGREEMENT, False), (AGREEMENT, True), (AGREEMENT, True), (DIVERGENCE, False)],
                         [(w['level'], w['exact']) for w in found['words']])
        found = agreement({'a': 'il est euh sorti', 'b': 'il est parti'}, 'il est euh sorti', language='fr')
        self.assertEqual([AGREEMENT, AGREEMENT, AGREEMENT, DIVERGENCE], [w['level'] for w in found['words']])
        # A doubled word facing a real one : the word that differs is shown, never an orange without a mark.
        found = agreement({'a': 'il a dit non non', 'b': 'il a dit pas non'}, 'il a dit non non', language='fr')
        self.assertEqual(1, sum(w['level'] == DIVERGENCE for w in found['words'][-2:]))
        # A hesitation where another version has a REAL word is no small gap (2026-12-29).
        found = agreement({'a': 'il y en a euh', 'b': 'il y en a treize'}, 'il y en a euh', language='fr')
        self.assertNotEqual(AGREEMENT, found['level'])
        self.assertEqual([('a', AGREEMENT), ('euh', DIVERGENCE)],
                         [(w['word'], w['level']) for w in found['words'][-2:]])

    def test_nothing_kept_is_out_of_the_scale(self):
        self.assertEqual((None, []), tuple(agreement({'a': '', 'b': 'hum'}, '')[k] for k in ('level', 'words')))

    def test_a_timed_word_that_covers_several_comparable_words_takes_the_lowest(self):
        timed = [{'word': "aujourd'hui", 'start': 0.0, 'end': 0.5}, {'word': 'oui', 'start': 0.5, 'end': 0.7}]
        found = agreement({'a': "aujourd'hui oui", 'b': 'aujourd oui', 'c': "aujourd'hui oui"},
                          "aujourd'hui oui", timed)
        self.assertEqual([("aujourd'hui", ATTENTION), ('oui', AGREEMENT)],
                         [(w['word'], w['level']) for w in found['words']])
