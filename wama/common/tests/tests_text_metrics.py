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

    def _errors(self, reference, result, language='fr'):
        from wama.common.services.error_nature import error_natures
        found = error_natures(reference, result, language)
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
                ('un chat dort sur le toit', 'un euh', {'missing_passage': 5})):
            with self.subTest(reference=reference):
                self.assertEqual(expected, self._errors(reference, result)[1])

    def test_a_nature_that_coherence_counts_is_never_a_minor_one(self):
        """One rule on both sides : what « cohérence » still counts is not a small gap."""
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
            self.assertEqual(found['coherence']['errors'] == 0, only_minor(reference, result, 'fr'), (reference, result))

    def test_the_natures_add_up_to_the_errors_of_the_wer(self):
        reference = "euh oui oui on on n'a pas euh fini le projet de recherche alors c'est c'est long"
        result = "on a fini les projets recherche c'est très très long voilà"
        found, counts = self._errors(reference, result)
        wer = word_error_rate(reference, result, language='fr')
        self.assertEqual(wer.errors, sum(counts.values()))
        self.assertEqual(wer.reference_length, found['reference_length'])
        self.assertEqual((wer.substitutions, wer.deletions, wer.insertions), tuple(
            sum(n[k] for n in found['natures']) for k in ('substitutions', 'deletions', 'insertions')))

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
