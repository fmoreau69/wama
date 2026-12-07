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
        self.assertEqual('handwritten', page_kind.read_answer('Manuscrit.', KINDS),
                         'the label the question shows names its kind too')
        self.assertEqual('table', page_kind.read_answer(
            'Tableaux', {'table': 'Tableaux', 'chart': 'Graphiques / schémas'}))
        self.assertEqual('chart', page_kind.read_answer(
            'schémas', {'table': 'Tableaux', 'chart': 'Graphiques / schémas'}))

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

        self.kept = []

        def probe(image, model='', prompt='', **kwargs):
            asked.append((image, prompt))
            self.options = kwargs
            self.kept.append(kwargs.get('keep_alive'))
            answer = answers[len(asked) - 1]
            return {'ok': answer is not None, 'description': answer or '', 'error': 'down'}
        with mock.patch('wama.model_manager.services.vision_probe.vision_model', return_value=model), \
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
        self.assertIs(False, self.options.get('think'),
                      'a one-word answer : a model that reasons first spends its tokens and says nothing')
        self.assertEqual([page_kind.KEEP_ALIVE, page_kind.KEEP_ALIVE, '0'], self.kept,
                         'resident between two pages, unloaded after the last : the reader loads next')

    def test_a_model_that_does_not_answer_is_given_up_and_the_gpu_guard_asks_nothing(self):
        """Relecture du 2026-12-07 : an Ollama down or stuck does not cost thirty delays ; the
        troubleshooting GPU mode loads no model nobody asked for (the smoke's triage, the Describer)."""
        with tempfile.TemporaryDirectory() as folder:
            found, asked = self._kind(_pdf(folder, 5), [None] * 5, folder)
            self.assertEqual((page_kind.GIVE_UP_AFTER, None), (len(asked), found['kind']))
            self.assertIn('ne répond pas', found['error'])
            found, asked = self._kind(_pdf(folder, 3), [None, 'printed', None], folder)
            self.assertEqual((3, 'printed'), (len(asked), found['kind']),
                             'a model that has answered once is asked every page')
            with self.settings(WAMA_GPU_SAFE_MODE=True):
                found, asked = self._kind(_pdf(folder, 2), ['printed'] * 2, folder)
            self.assertEqual(([], None), (asked, found['kind']))
            self.assertIn('WAMA_GPU_SAFE_MODE', found['error'])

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


class VisionModelTest(SimpleTestCase):
    """The pages are sorted by a model that SEES images (relecture du 2026-12-06) : when the
    catalogue names none, the last resort reads the capabilities Ollama lists and never hands
    back a text-only model."""

    def _resolve(self, capabilities, resolve=None):
        from wama.model_manager.services import vision_probe

        class Reply:
            ok = True

            def __init__(self, data):
                self.data = data

            def json(self):
                return self.data

            def raise_for_status(self):
                pass

        tags = Reply({'models': [{'name': name, 'capabilities': caps}
                                 for name, caps in capabilities.items()]})
        with mock.patch('wama.common.utils.llm_utils._llm_par_catalogue', return_value=None), \
                mock.patch('requests.get', return_value=tags):
            return (resolve or (lambda: vision_probe.vision_model('fast')))()

    def test_the_last_resort_hands_back_a_model_that_sees(self):
        self.assertEqual('see-m', self._resolve({'text-m': ['completion'],
                                                 'see-m': ['completion', 'vision']}))

    def test_no_model_that_sees_is_said_empty(self):
        self.assertEqual('', self._resolve({'text-m': ['completion'], 'tool-m': ['completion', 'tools']}))

    def test_the_describer_and_its_image_tier_resolve_here_and_never_hand_back_a_text_model(self):
        """One resolution point for a vision model (2026-12-07): the Describer's « auto » and
        `get_describer_model('image')` go through `vision_model` — the latter used to fall back on
        any model when none declared vision, the former kept its own list of names."""
        from django.test import override_settings
        from wama.common.utils.llm_utils import get_describer_model
        from wama.describer.backends.image_backend import _best_ollama_vision_model
        sees = {'text-m': ['completion'], 'see-m': ['completion', 'vision']}
        blind = {'text-m': ['completion']}
        with override_settings(DESCRIBER_LLM_MODELS={}):
            self.assertEqual('see-m', self._resolve(sees, lambda: get_describer_model('image', 'detailed')))
            self.assertEqual('', self._resolve(blind, lambda: get_describer_model('image', 'detailed')))
            self.assertEqual('see-m', self._resolve(sees, _best_ollama_vision_model))
            self.assertIsNone(self._resolve(blind, _best_ollama_vision_model))
