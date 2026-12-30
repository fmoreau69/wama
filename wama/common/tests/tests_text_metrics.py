"""WER / CER à vérité terrain (`services/text_metrics.py`) — comptes vérifiés à la main."""
from django.test import SimpleTestCase

from wama.common.services.text_metrics import (
    character_error_rate, comparable_words, word_error_rate,
)


class WordErrorRateTest(SimpleTestCase):

    def test_each_kind_of_error_is_counted_on_its_own(self):
        """chat→chien (substitution), « sur » absent (suppression), « rouge » en trop
        (insertion) : 3 erreurs sur 6 mots de référence."""
        r = word_error_rate('le chat dort sur le tapis', 'le chien dort le tapis rouge')
        self.assertEqual((1, 1, 1), (r.substitutions, r.deletions, r.insertions))
        self.assertEqual((6, 6), (r.reference_length, r.hypothesis_length))
        self.assertEqual(0.5, r.rate)
        self.assertEqual(3, r.errors)

    def test_case_and_punctuation_are_transcription_choices_not_errors(self):
        self.assertEqual(0.0, word_error_rate('Bonjour, ça va ?', 'bonjour ça va').rate)

    def test_an_apostrophe_is_a_separator_on_both_sides(self):
        self.assertEqual(0.0, word_error_rate("aujourd'hui", 'aujourd hui').rate)

    def test_a_hesitation_is_DATA_and_its_omission_counts(self):
        """Verbatim : « euh » dit et non transcrit est une suppression, pas un détail."""
        r = word_error_rate('oui euh je crois', 'oui je crois')
        self.assertEqual((0, 1, 0), (r.substitutions, r.deletions, r.insertions))
        self.assertEqual(0.25, r.rate)

    def test_an_empty_reference_gives_an_UNDEFINED_rate_never_zero(self):
        self.assertIsNone(word_error_rate('', 'du texte').rate)
        self.assertIsNone(word_error_rate('  ', '').rate)

    def test_an_empty_output_misses_everything(self):
        r = word_error_rate('trois mots ici', '')
        self.assertEqual((3, 1.0), (r.deletions, r.rate))

    def test_the_rate_can_exceed_one_when_the_output_adds_more_than_it_keeps(self):
        self.assertEqual(3.0, word_error_rate('oui', 'oui non non non').rate)

    def test_as_dict_carries_the_counts_and_the_total(self):
        d = word_error_rate('a b', 'a c').as_dict()
        self.assertEqual({'unit': 'word', 'rate': 0.5, 'substitutions': 1, 'deletions': 0,
                          'insertions': 0, 'reference_length': 2, 'hypothesis_length': 2,
                          'errors': 1}, d)


class ProtocolV2Test(SimpleTestCase):
    """`text_v2` (2026-09-28) — for the SUMM-RE evaluation: oral-corpus annotation is not speech."""

    def test_an_underscore_links_words_it_is_not_one(self):
        """`du_coup`, `parce_que`: an annotation convention of oral corpora."""
        self.assertEqual(0.0, word_error_rate('du_coup parce_que', 'du coup parce que').rate)

    def test_numbers_read_the_same_on_both_sides_in_the_given_language(self):
        self.assertEqual(0.0, word_error_rate('le vingt_quatre mai', 'le 24 mai', language='fr').rate)
        self.assertEqual(0.0, character_error_rate('quatre vingt dix', '90', language='fr').rate)

    def test_without_a_language_numbers_are_left_as_written(self):
        """The conversion depends on the language: unknown, the text is compared as is."""
        self.assertGreater(word_error_rate('vingt quatre', '24').rate, 0)
        self.assertGreater(word_error_rate('vingt quatre', '24', language='xx').rate, 0)

    def test_hesitations_are_still_counted(self):
        self.assertEqual(0.25, word_error_rate('oui euh je crois', 'oui je crois', language='fr').rate)


class CharacterErrorRateTest(SimpleTestCase):

    def test_a_nearly_right_word_costs_less_in_characters_than_in_words(self):
        wer = word_error_rate('les chats', 'les chat')
        cer = character_error_rate('les chats', 'les chat')
        self.assertEqual(0.5, wer.rate)
        self.assertEqual((1, 9), (cer.deletions, cer.reference_length))
        self.assertLess(cer.rate, wer.rate)


class OneTokenizerForEveryQualitySignalTest(SimpleTestCase):
    """Le découpage a été DÉPLACÉ de `divergence.py` : la divergence (M1) et le WER (M3) doivent
    découper le même texte de la même façon, sinon deux signaux se contrediraient à tort."""

    def test_divergence_reads_the_same_tokenizer(self):
        from wama.common.services import divergence
        self.assertIs(comparable_words, divergence.comparable_words)
        self.assertEqual(0.0, divergence.divergence_texte("aujourd'hui", 'aujourd hui'))

    def test_the_tokenizer_itself(self):
        self.assertEqual(['l', 'été', 'm', 'appelle'], comparable_words("L'été m’appelle !"))


class ErrorNatureTest(SimpleTestCase):
    """What a word error is MADE OF, and the « cohérence » rate (`services/error_nature.py`,
    2026-12-28) — the WER itself never moves."""

    def _errors(self, reference, result, language='fr', segments=None):
        from wama.common.services.error_nature import error_natures
        found = error_natures(reference, result, language, segments)
        return found, {n['key']: n['errors'] for n in found['natures'] if n['errors']}

    def test_each_error_goes_under_one_nature(self):
        for reference, result, expected in (
                ('oui euh je crois', 'oui je crois', {'hesitation': 1}),
                ('ouais je crois', 'je crois', {'acknowledgement': 1}),
                ('je je crois', 'je crois', {'repetition': 1}),
                ("c'est c'est vrai", "c'est vrai", {'repetition': 2}),
                ('il va dans la maison', 'il va la maison', {'link': 1}),
                ('le chat dort', 'le chien dort', {'content': 1}),
                ('les tables rouges', 'les table rouges', {'spelling': 1}),
                ('bonjour alors demain matin nous partirons ensemble vers Paris', 'bonjour',
                 {'missing_passage': 8}),
                ('je crois', 'euh je crois', {'hesitation': 1}),
                # A real word facing a hesitation is that word, lost or added (2026-12-29).
                ('il y en a treize', 'il y en a euh', {'content': 1}), ('il euh va', 'il la va', {'link': 1}),
                ('oui je crois', 'euh je crois', {'acknowledgement': 1}),
                ('euh je crois', 'hum je crois', {'hesitation': 1}),
                # A hesitation elsewhere, or next to the word that differs, stays a hesitation.
                ('euh non je crois', 'non hum je crois', {'hesitation': 2}),
                ('il est euh sorti hier', 'il est parti hier', {'hesitation': 1, 'content': 1}),
                ('il est parti hier', 'il est euh sorti hier', {'hesitation': 1, 'content': 1}),
                # Said twice and lost both times : one word lost, one repetition.
                ('il a dit non non', 'il a dit', {'content': 1, 'repetition': 1}),
                ('je euh je pense', 'je pense', {'hesitation': 1, 'repetition': 1}),
                ('un chat dort sur le toit', 'un euh', {'missing_passage': 5}),
                # The same word under two accepted spellings (2026-12-30) ; pronounced or agreed otherwise, no.
                ("un évènement etcétéra", 'un événement etc', {'equivalent': 2}),
                ('le 20ème siècle', 'le 20e siècle', {'equivalent': 1}), ('ouais je crois', 'oui je crois', {'acknowledgement': 1}),
                # A sentence written a little further on : its words are neither lost nor added.
                ('le chat dort oui bien le chien court dehors', 'oui bien le chien court dehors le chat dort', {'moved': 6}),
                # Link words alone are found everywhere : never a sentence. Nor is one word.
                ('de la table il part vite', 'table il part vite de la', {'link': 4}),
                ('chat il part vite', 'il part vite chat', {'content': 2}),
                # A moved word facing another one : the OTHER says the nature (« hier » is added).
                ('le chat dort demain il part vite', 'hier il part vite le chat dort', {'moved': 5, 'content': 2})):
            with self.subTest(reference=reference):
                self.assertEqual(expected, self._errors(reference, result)[1])

    def test_a_nature_that_coherence_counts_is_never_a_minor_one(self):
        """What « cohérence » still counts is not a small gap. The other way round, two natures are the
        rate's alone (2026-12-30) : a place or a spelling is a CHOICE, so the correction page shows it."""
        import random
        from wama.common.services.error_nature import only_minor
        for reference, result in (('il y en a treize', 'il y en a euh'), ('il y en a euh', 'il y en a treize'),
                                  ('il a dit non non', 'il a dit')):
            with self.subTest(reference=reference):
                self.assertGreater(self._errors(reference, result)[0]['coherence']['errors'], 0)
                self.assertFalse(only_minor(reference, result, 'fr'))
        # An acknowledgement said once less is information, whatever « cohérence » folds.
        self.assertFalse(only_minor('oui oui je crois', 'oui je crois', 'fr'))
        drawn, words = random.Random(29), ('euh', 'hum', 'je', 'non', 'chat', 'dort')
        for _ in range(1000):
            reference, result = (' '.join(drawn.choices(words, k=drawn.randint(1, 6))) for _side in range(2))
            found, counts = self._errors(reference, result)
            self.assertEqual(word_error_rate(reference, result, language='fr').errors, sum(counts.values()),
                             (reference, result))
            if not counts.keys() & {'moved', 'equivalent'}:
                self.assertEqual(found['coherence']['errors'] == 0, only_minor(reference, result, 'fr'), (reference, result))
            else:
                self.assertFalse(only_minor(reference, result, 'fr'), (reference, result))

    def test_the_natures_add_up_to_the_errors_of_the_wer(self):
        reference = "euh oui oui on on n'a pas euh fini le projet de recherche alors c'est c'est long"
        result = "on a fini les projets recherche c'est très très long voilà"
        found, counts = self._errors(reference, result)
        wer = word_error_rate(reference, result, language='fr')
        self.assertEqual(wer.errors, sum(counts.values()))
        self.assertEqual(wer.reference_length, found['reference_length'])
        self.assertEqual((wer.substitutions, wer.deletions, wer.insertions), tuple(
            sum(n[k] for n in found['natures']) for k in ('substitutions', 'deletions', 'insertions')))

    def test_a_rate_is_the_sum_of_the_natures_it_counts(self):
        """2026-12-30 (Fabien : « différents taux d'erreurs en fonction de ce que l'on sait reconnaître ») :
        the table and the rates never tell two stories."""
        from wama.common.services.error_nature import NATURE_LABELS, RATES
        turns = [{'speaker_id': 'A', 'start_time': 0.0, 'end_time': 8.0, 'text': 'euh oui le chat noir dort sur le'},
                 {'speaker_id': 'B', 'start_time': 4.0, 'end_time': 6.0, 'text': 'le chien'},
                 {'speaker_id': 'A', 'start_time': 8.0, 'end_time': 10.0, 'text': 'tapis rouge'}]
        reference = ' '.join(turn['text'] for turn in turns)
        found, counts = self._errors(reference, 'le chat dort sous le tapis bleu', segments=turns)
        self.assertAlmostEqual(word_error_rate(reference, 'le chat dort sous le tapis bleu', language='fr').rate,
                               sum(n['rate'] for n in found['natures']), places=3)
        for rate in RATES:
            self.assertLessEqual(set(rate.ignored), set(NATURE_LABELS))
            counted = [n for n in found['natures'] if rate.key in n['counted_in']]
            self.assertEqual({n['key'] for n in found['natures']} - set(rate.ignored), {n['key'] for n in counted})
            self.assertEqual(sum(n['errors'] - (n['overlapped'] if rate.single_voice else 0) for n in counted),
                             found[rate.key]['errors'], rate.key)
        self.assertLess(found['clear_speech']['errors'], found['coherence']['errors'])

    def test_clear_speech_counts_only_what_one_person_says_alone(self):
        turns = [{'speaker_id': 'A', 'start_time': 0.0, 'end_time': 4.0, 'text': 'je pense que demain'},
                 {'speaker_id': 'B', 'start_time': 2.0, 'end_time': 4.0, 'text': 'moi aussi'},
                 {'speaker_id': 'A', 'start_time': 5.0, 'end_time': 7.0, 'text': 'oui euh partons vite'}]
        reference = ' '.join(turn['text'] for turn in turns)
        # Of A's first turn, only its second half is said over B ; « oui » and « euh » are not counted.
        found, _ = self._errors(reference, 'je pense partons loin', segments=turns)
        self.assertEqual((4, 4), (found['overlapped_words'], found['clear_speech']['reference_length']))
        self.assertEqual((1, 0.25), (found['clear_speech']['errors'], found['clear_speech']['rate']))
        # The same turns one after the other : nothing is said over anyone.
        apart = [{**turn, 'start_time': 10.0 * at, 'end_time': 10.0 * at + 4} for at, turn in enumerate(turns)]
        self.assertEqual(0, self._errors(reference, 'je pense', segments=apart)[0]['overlapped_words'])
        # Unknown stays unknown : no turns, no times, or two turns at once without knowing who speaks.
        for unknown in (None, [], [{**turn, 'end_time': None} for turn in turns], [{**turn, 'speaker_id': ''} for turn in turns]):
            found = self._errors(reference, 'je pense', segments=unknown)[0]
            self.assertIsNone(found['clear_speech'], unknown)
            self.assertIsNotNone(found['coherence'])
        # One reader, no names, no two turns at once : the reference does say that nobody speaks over them.
        alone = [{**turn, 'speaker_id': ''} for turn in apart]
        self.assertIsNotNone(self._errors(reference, 'je pense', segments=alone)[0]['clear_speech'])

    def test_the_turns_may_write_a_number_otherwise_than_the_whole_text(self):
        """« vingt » closes a turn, « quatre » opens the next : the text says 24, the turns 20 and 4."""
        turns = [{'speaker_id': 'A', 'start_time': 0.0, 'end_time': 2.0, 'text': 'il en a vingt'},
                 {'speaker_id': 'B', 'start_time': 2.0, 'end_time': 4.0, 'text': 'quatre bien rouges'},
                 {'speaker_id': 'A', 'start_time': 3.0, 'end_time': 4.0, 'text': 'non'}]
        found, _ = self._errors(' '.join(turn['text'] for turn in turns), 'il en a', segments=turns)
        self.assertEqual(3, found['overlapped_words'], '« bien », « rouges » and « non »')

    def test_coherence_forgets_hesitations_and_repetitions_on_both_sides_only(self):
        found, _ = self._errors('euh je je crois que que oui', 'je crois que hum oui')
        self.assertEqual((0.0, 4), (found['coherence']['rate'], found['coherence']['reference_length']))
        # An acknowledgement may answer a question, a lost « pas » reverses the meaning : both stay.
        for reference, result in (('ouais je crois', 'je crois'), ('je ne crois pas', 'je crois')):
            with self.subTest(reference=reference):
                self.assertGreater(self._errors(reference, result)[0]['coherence']['rate'], 0)

    def test_an_engine_that_LOOPS_is_never_taken_for_a_speaker_who_repeats(self):
        """Measured 2026-12-28 : « la » written 391 times in a row by an engine — « cohérence » hid it."""
        for looped in ('la ' * 30, "c'est pas " * 12):
            with self.subTest(looped=looped[:12]):
                found, counts = self._errors('je vois la maison', f'je vois {looped} la maison')
                self.assertNotIn('repetition', counts)
                self.assertGreater(counts['loop'], 25)
                self.assertGreater(found['coherence']['rate'], 5)
        found, counts = self._errors('non je ne veux pas', 'non non non non non non je ne veux pas')
        self.assertEqual(({'repetition': 5}, 0.0), (counts, found['coherence']['rate']))

    def test_grammar_and_numbers_are_not_repetitions(self):
        for reference, result in (('nous nous sommes vus', 'nous sommes vus'), ('le 2 2 3', 'le 2 3')):
            with self.subTest(reference=reference):
                self.assertNotIn('repetition', self._errors(reference, result)[1])

    def test_a_language_without_vocabulary_is_not_classified(self):
        from wama.common.services.error_nature import error_natures, only_minor
        self.assertIsNone(error_natures('ja ja', 'ja', 'nl'))
        self.assertIsNone(error_natures('oui', 'oui', ''))
        self.assertFalse(only_minor('ja ja', 'ja', 'nl'))
        self.assertIsNotNone(error_natures('oui euh', 'oui', 'fr-FR'))

    def test_a_small_gap_is_what_the_correction_page_may_mask(self):
        """What the correction page reads to sort its proposals and the agreement : one function."""
        from wama.common.services.error_nature import MINOR_NATURES, NATURE_LABELS, minor_words, only_minor
        for before, after, expected in (
                ('Oui, je crois.', 'oui je crois', True), ('euh je crois', 'je crois', True),
                ('je je crois', 'je crois', True), ('je ne crois pas', 'je crois', False),
                ('euh le chat', 'le chien', False), ("d'accord d'accord", "d'accord", False),
                ('je vais faire faire les travaux', 'je vais faire les travaux', False),
                ('il est tombé 50 mm', 'il est tombé 50', False), ('cinquante mm de pluie', '50 de pluie', False),
                ('3 ha de blé', '3 de blé', False), ('mm je crois', 'je crois', True),
                ('il en a 50 euh je crois', 'il en a 50 je crois', True)):
            with self.subTest(before=before):
                self.assertIs(expected, only_minor(before, after, 'fr'))
        self.assertEqual({0, 1, 2}, minor_words(['euh', 'je', 'je', 'pense', 'oui', 'oui'], 'fr'))
        self.assertEqual(set(), minor_words(['ja', 'ja'], 'nl'))
        self.assertEqual({0}, minor_words(['mm', 'cinquante', 'mm'], 'fr'))
        self.assertLessEqual(set(MINOR_NATURES), set(NATURE_LABELS))
        self.assertNotIn('link', MINOR_NATURES)
