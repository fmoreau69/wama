"""The TYPE of a document's pages, asked of a small vision model (`common/services/page_kind.py`).

2026-12-06, Fabien : « on interroge un petit modèle à chaque page », the document's type by its
pages' majority. No model is asked here : the vision call is replaced, the PDF is real.
"""
import tempfile
from unittest import mock

from django.test import SimpleTestCase

from wama.common.services import page_kind

KINDS = {'printed': 'Imprimé', 'handwritten': 'Manuscrit', 'small_text': 'Petit texte dense'}


def _pdf(folder, pages):
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page(width=200, height=300)
    path = f'{folder}/doc.pdf'
    doc.save(path)
    doc.close()
    return path


class AnswerTest(SimpleTestCase):

    def test_the_first_kind_the_answer_names_counts(self):
        self.assertEqual('handwritten', page_kind.read_answer('Handwritten.', KINDS))
        self.assertEqual('small_text', page_kind.read_answer('small text, then printed', KINDS))
        self.assertIsNone(page_kind.read_answer('une lettre', KINDS))
        self.assertIsNone(page_kind.read_answer('unprinted', KINDS), 'a word, not a substring')

    def test_the_majority_and_its_tie_follow_the_callers_order(self):
        self.assertEqual('handwritten', page_kind.majority(
            ['handwritten', None, 'printed', 'handwritten'], KINDS))
        self.assertEqual('printed', page_kind.majority(['handwritten', 'printed'], KINDS))
        self.assertIsNone(page_kind.majority([None, None], KINDS))

    def test_a_long_document_is_asked_on_a_regular_sample(self):
        self.assertEqual([0, 1, 2], page_kind.asked_pages(3))
        sample = page_kind.asked_pages(300)
        self.assertEqual((page_kind.MAX_ASKED_PAGES, 0, 290), (len(sample), sample[0], sample[-1]))


class DocumentKindTest(SimpleTestCase):

    def _kind(self, path, answers, folder, model='vision-m'):
        asked = []

        def probe(image, model='', prompt='', **kwargs):
            asked.append((image, prompt))
            answer = answers[len(asked) - 1]
            return {'ok': answer is not None, 'description': answer or '', 'error': 'down'}
        with mock.patch('wama.common.utils.llm_utils.modele_par_tier', return_value=model), \
                mock.patch('wama.model_manager.services.vision_probe.describe_image_ollama',
                           side_effect=probe):
            return page_kind.document_kind(path, KINDS, folder), asked

    def test_every_page_of_a_pdf_is_asked_and_the_majority_is_the_document(self):
        with tempfile.TemporaryDirectory() as folder:
            found, asked = self._kind(_pdf(folder, 3), ['handwritten', None, 'Handwritten text'],
                                      folder)
        self.assertEqual('handwritten', found['kind'])
        self.assertEqual([(0, 'handwritten'), (1, None), (2, 'handwritten')], found['pages'])
        self.assertEqual(3, len(asked))
        self.assertIn('small_text : Petit texte dense', asked[0][1], 'the caller\'s kinds are asked')

    def test_an_image_is_one_page(self):
        with tempfile.TemporaryDirectory() as folder:
            image = f'{folder}/note.png'
            open(image, 'wb').close()
            found, asked = self._kind(image, ['printed'], folder)
        self.assertEqual(('printed', [image]), (found['kind'], [a[0] for a in asked]))

    def test_without_a_vision_model_nothing_is_asked_and_it_is_said(self):
        with tempfile.TemporaryDirectory() as folder:
            found, asked = self._kind(_pdf(folder, 1), [], folder, model='')
        self.assertEqual((None, []), (found['kind'], asked))
        self.assertTrue(found['error'])
