"""GLM-OCR — propriété du dossier de travail (`backends/glm_ocr_backend.py`).

Ces tests ne touchent PAS Ollama : ils portent sur ce qui fuyait, c'est-à-dire la gestion
du dossier temporaire, et cela s'observe sans modèle.

Contexte (2026-08-25) : `_pdf_to_images` créait son propre `mkdtemp` et déléguait le
nettoyage à l'appelant par un commentaire. L'appelant l'honorait — mais le contrat fuyait
dans trois situations muettes, dont celle mesurée ici : une conversion qui ÉCHOUE rend `[]`,
et la boucle de nettoyage de l'appelant, qui itère sur la liste rendue, n'avait alors plus
rien à parcourir.
"""
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import SimpleTestCase, TestCase

from wama.reader.models import ReadingItem


def glm_ocr_backend_remote_side() -> int:
    from wama.common.backends.glm_ocr_backend import REMOTE_MAX_SIDE
    return REMOTE_MAX_SIDE


def _dossiers_glmocr() -> set:
    """Dossiers `glmocr_*` présents dans le temporaire du système."""
    return {p for p in Path(tempfile.gettempdir()).glob('glmocr_*') if p.is_dir()}


class DossierDeTravailGlmOcrTests(SimpleTestCase):

    def test_la_conversion_ecrit_dans_le_dossier_FOURNI(self):
        """`dest_dir` est honoré : la fonction ne fabrique plus son propre dossier."""
        # La conversion vit dans la brique commune depuis le 2026-11-06 (`common/utils/pdf_pages`).
        from wama.common.utils.pdf_pages import pdf_page_images

        avant = _dossiers_glmocr()
        with tempfile.TemporaryDirectory() as fourni:
            # PDF inexistant : les deux voies (PyMuPDF puis pdf2image) échouent et la
            # fonction rend []. C'est EXACTEMENT le cas qui laissait un dossier derrière lui.
            resultat = pdf_page_images('/introuvable/absent.pdf', fourni, dpi=72)
            self.assertEqual(resultat, [], "une conversion impossible doit rendre une liste vide")

        self.assertEqual(
            _dossiers_glmocr() - avant, set(),
            "un dossier `glmocr_*` a été créé alors qu'un dossier était FOURNI — "
            "la fonction ne respecte pas la propriété de l'appelant")

    def test_le_dossier_fourni_survit_a_l_appel_puis_c_est_l_APPELANT_qui_le_ferme(self):
        """La fonction n'efface pas ce qui ne lui appartient pas : le `with` de l'appelant
        est seul responsable, ce qui est précisément ce qui rend le nettoyage garanti."""
        from wama.common.utils.pdf_pages import pdf_page_images

        fourni = Path(tempfile.mkdtemp(prefix='test_glmocr_proprio_'))
        try:
            pdf_page_images('/introuvable/absent.pdf', str(fourni), dpi=72)
            self.assertTrue(fourni.exists(),
                            "la fonction a supprimé un dossier qu'elle ne possède pas")
        finally:
            import shutil
            shutil.rmtree(fourni, ignore_errors=True)

    def test_describer_extrait_ses_images_dans_le_dossier_FOURNI(self):
        """Même défaut, autre app : `extract_frames` créait son dossier sans le nettoyer, et
        l'appelant retirait les FICHIERS mais jamais le DOSSIER — un `describer_frames_*`
        vide restait dans le temporaire à chaque vidéo décrite."""
        from wama.describer.backends.video_backend import extract_frames

        avant = {p for p in Path(tempfile.gettempdir()).glob('describer_frames_*') if p.is_dir()}
        with tempfile.TemporaryDirectory() as fourni:
            # Fichier inexistant : ffmpeg échoue, la fonction rend [] sans lever.
            self.assertEqual(extract_frames('/introuvable/absent.mp4', 10, 2, dest_dir=fourni), [])
        apres = {p for p in Path(tempfile.gettempdir()).glob('describer_frames_*') if p.is_dir()}
        self.assertEqual(apres - avant, set(),
                         "un dossier `describer_frames_*` a été créé alors qu'un dossier "
                         "était FOURNI")

    def test_la_brique_work_dir_efface_meme_un_dossier_NON_vide(self):
        """Le 3ᵉ défaut : l'ancien nettoyage retirait le dossier « s'il est vide », or le
        repli `pdf2image` y laisse ses propres temporaires — la condition n'était donc
        jamais remplie, y compris quand tout s'était bien passé."""
        from wama.common.utils.work_dir import work_dir

        with work_dir('glmocr_test') as d:
            (d / 'page_0000.png').write_bytes(b'x')
            (d / 'residu_de_pdf2image.ppm').write_bytes(b'y')
            chemin = Path(d)
            self.assertTrue(any(chemin.iterdir()), "le dossier doit être non vide pour le test")
        self.assertFalse(chemin.exists(), "un dossier NON VIDE doit être supprimé quand même")


class OllamaErrorIsNotAnEmptySuccessTests(SimpleTestCase):
    """Card reader #1335 (2026-10-12) : Ollama a répondu 500 « token repeat limit reached », la
    page a rendu '' et la card est passée SUCCESS à 0 caractère. Les appels sont bouchonnés : ce
    qui se mesure ici est ce que la page FAIT d'une erreur, pas le modèle."""

    def _ocr(self, answers):
        from unittest import mock

        from wama.common.backends import glm_ocr_backend
        calls = []

        def fake_chat(messages, **kwargs):
            calls.append(kwargs.get('temperature'))
            return answers[len(calls) - 1]

        with mock.patch.object(glm_ocr_backend, '_image_to_b64', return_value='AAAA'), \
                mock.patch('wama.common.utils.llm_utils.llm_chat', side_effect=fake_chat):
            try:
                return glm_ocr_backend._ocr_image('glm-ocr:latest', '/x.jpg'), calls
            except RuntimeError as exc:
                return exc, calls

    def test_an_ollama_error_fails_the_page_instead_of_returning_empty_text(self):
        result, calls = self._ocr([(None, 'Ollama HTTP 500: token repeat limit reached')])
        self.assertIsInstance(result, RuntimeError)
        self.assertIn('token repeat limit', str(result))
        self.assertEqual(calls, [0.0], "aucun nouvel essai : échantillonné, il boucle en silence")

    def test_a_reading_followed_by_a_loop_keeps_the_first_pass(self):
        """La sortie MESURÉE sur la card #1335 redressée : la note lue juste, puis recopiée."""
        reading = ("- Personnalisé du pipeline par utilisateur. Chaque\n"
                   "utilisateur peut personnaliser / créer son propre\n"
                   "pipeline et l'utiliser dans les apps.\n")
        result, _ = self._ocr([("WAMA\n" + reading * 40, None)])
        self.assertEqual("WAMA\n" + reading.rstrip(), result)

    def test_a_loop_that_cannot_be_cut_is_a_failure_not_a_text(self):
        """Une boucle sans retour à la ligne ne se coupe pas par blocs : l'échec est DIT."""
        result, _ = self._ocr([("pipeline adapté à ses données " * 200, None)])
        self.assertIsInstance(result, RuntimeError)
        self.assertIn('boucle', str(result))

    def test_a_blank_page_and_a_real_page_stay_successes(self):
        """Contre-épreuves : une page SANS texte n'est pas une erreur, ni un long texte réel."""
        self.assertEqual(self._ocr([('', None)])[0], '')
        import random
        rng = random.Random(7)
        words = ['analyse', 'pipeline', 'données', 'utilisateur', 'modèle', 'résultat', 'voie',
                 'capteur', 'trajectoire', 'piéton', 'carrefour', 'mesure', 'seuil', 'image']
        prose = ' '.join(rng.choice(words) + str(rng.randint(0, 99)) for _ in range(600))
        self.assertEqual(self._ocr([(prose, None)])[0], prose)

    def test_a_loop_with_varying_headers_is_cut_at_the_first_return(self):
        """La forme exacte relevée sur la card #1335 redressée : des en-têtes qui varient entre
        les copies — une période exacte gardait 2,5 copies. (« I24 Rotation » est le titre manuscrit
        « I24Motion » mal lu, pas une invention du modèle : corrigé le 2026-10-28.)"""
        note = ("- Personnalisation du pipeline par utilisation. Chaque\n"
                "utilisateur peut personnaliser / créer son propre\n"
                "pipeline et l'utiliser dans les apps.\n"
                "⇒ il doit faire son propre pipeline adapté à ses\n"
                "propres données.\n")
        noisy = note + "WAMA\n```markdown\nI24 Rotation\n\n" + (note + "```\n```\nI24 Rotation\n") * 20
        result, _ = self._ocr([(noisy, None)])
        self.assertEqual(1, result.count('Personnalisation du pipeline'))

    def test_a_format_fence_added_by_the_model_is_removed_and_its_text_kept(self):
        """Card #1485 (2026-10-28, relevé par Fabien) : la sortie STOCKÉE de GLM-OCR — la première
        ligne de la note (« I24Motion », lu « I24 Rotation », et « WAMA ») rendue dans un bloc
        « ```markdown » jamais refermé."""
        stored = ("- Personnalisation du pipeline par utilisation. Chaque\n"
                  "propres données.\nWAMA\n```markdown\nI24 Rotation\nWAMA")
        result, _ = self._ocr([(stored, None)])
        self.assertEqual("- Personnalisation du pipeline par utilisation. Chaque\n"
                         "propres données.\nWAMA\nI24 Rotation\nWAMA", result)
        closed, _ = self._ocr([("```md\nI24 Rotation\n```\nsuite", None)])
        self.assertEqual("I24 Rotation\nsuite", closed, "the closing fence goes with its opening")

    def test_the_engine_names_the_pages_it_cut_and_forgets_them_at_the_next_run(self):
        """2026-10-29 (badge « Lecture coupée ») : the cut is no longer only a log line — the
        engine keeps the page numbers of its LAST run (`OCRBackend.cut_pages`)."""
        from unittest import mock

        from wama.common.backends import glm_ocr_backend
        from wama.common.backends.ocr_base import loop_cut_notice
        reading = ("- Personnalisation du pipeline par utilisation. Chaque\n"
                   "utilisateur peut personnaliser / créer son propre\n"
                   "pipeline et l'utiliser dans les apps.\n")
        answers = []
        engine = glm_ocr_backend.GlmOcrBackend()
        engine.catalogue_key = 'ollama:glm-ocr:latest'
        with mock.patch.object(glm_ocr_backend, '_image_to_b64', return_value='AAAA'), \
                mock.patch('wama.common.utils.llm_utils.llm_chat',
                           side_effect=lambda messages, **kw: answers.pop(0)):
            answers.append((reading * 40, None))
            engine.run('/x.jpg')
            self.assertEqual([1], engine.cut_pages)
            answers.append((reading, None))
            engine.run('/x.jpg')
            self.assertEqual([], engine.cut_pages, 'a clean reading forgets the last cut')
        self.assertIn('(pages 1, 3)', loop_cut_notice([3, 1, 1])['title'])

    def _ask(self, model, text='page', error=None, outcome=None):
        """The reading of one page by `model`, and what was asked of Ollama."""
        from unittest import mock

        from wama.common.backends import glm_ocr_backend
        asked, events = {}, []

        def fake_chat(messages, **kwargs):
            asked.update(kwargs, prompt=messages[0]['content'])
            kwargs['outcome'].update(outcome or {})
            return text, error
        with mock.patch.object(glm_ocr_backend, '_image_to_b64',
                               side_effect=lambda path, side=0: asked.update(side=side) or 'AAAA'), \
                mock.patch('wama.common.utils.llm_utils.llm_chat', side_effect=fake_chat):
            result = glm_ocr_backend._ocr_image(
                model, '/x.jpg', 'fr', on_cut=lambda: events.append('cut'),
                on_unfinished=lambda: events.append('unfinished'))
        return result, asked, events

    def test_the_text_received_before_the_error_is_the_reading(self):
        """2026-12-04, two handwritten notes: glm-ocr had read the WHOLE page, then did not stop;
        Ollama answered « token repeat limit reached » and the reading was thrown away."""
        reading = 'Réunion du mardi\n- prévoir la salle\n- relire le rapport'
        loop = 'Ollama HTTP 500: prediction aborted, token repeat limit reached'
        result, _, events = self._ask('glm-ocr:latest', None, loop,
                                      {'partial': reading + '\n```\n' * 30})
        self.assertEqual((reading, ['cut']), (result, events), 'kept, and said on the card')
        with self.assertRaisesRegex(RuntimeError, 'token repeat limit'):
            self._ask('glm-ocr:latest', None, loop,
                      {'partial': 'le ' * 400})
        # The advice is another engine for a model that cannot read the page, never for an outage.
        self.assertIn('essayer un autre moteur', self._failure(loop, 'le ' * 400))
        # An OUTAGE in the middle of the page is no reading (2026-12-27) : truncated, it passed for the page.
        import httpx

        from wama.common.utils.llm_utils import local_error_text
        for outage in (local_error_text('glm-ocr', httpx.ConnectError('Connection refused')),
                       local_error_text('glm-ocr', httpx.ReadTimeout('timed out')),
                       'Ollama HTTP 500: an error was encountered while running the model: CUDA error'):
            with self.subTest(outage):
                said = self._failure(outage, reading)
                self.assertIn('en échec', said)
                self.assertNotIn('autre moteur', said)

    def _failure(self, error, partial):
        with self.assertRaises(RuntimeError) as raised:
            self._ask('glm-ocr:latest', None, error, {'partial': partial})
        return str(raised.exception)

    def test_a_page_that_reaches_the_length_limit_is_said(self):
        self.assertEqual(['unfinished'], self._ask('glm-ocr:latest', outcome={'cut': True})[2])
        self.assertEqual([], self._ask('glm-ocr:latest')[2])
        looped = self._ask('glm-ocr:latest', 'Une ligne lue\n' + '```\n' * 40, outcome={'cut': True})
        self.assertEqual(('Une ligne lue', ['cut']), (looped[0], looped[2]),
                         'reached by looping, the limit took nothing from the page')

    def test_each_family_is_asked_in_its_own_words(self):
        """One prompt for every engine made PaddleOCR-VL loop (470 % errors, 37 % with its own)."""
        paddle = self._ask('hf.co/org/PaddleOCR-VL-1.6-GGUF:Q8_0')[1]
        light = self._ask('hf.co/org/LightOnOCR-3-4B-GGUF:Q6_K')[1]
        default = self._ask('glm-ocr:latest')[1]
        self.assertEqual(('OCR:', 0, 0.0), (paddle['prompt'], paddle['side'], paddle['temperature']))
        self.assertEqual(('', 2048, 0.2, 0.9), tuple(light[k] for k in ('prompt', 'side', 'temperature',
                                                                       'top_p')))
        self.assertIn('fr', default['prompt'])

    def test_only_a_family_that_reads_the_language_says_so(self):
        from wama.model_manager.services.model_registry import FAMILLES_OLLAMA
        for family, declared in FAMILLES_OLLAMA.items():
            if declared.get('task') == 'ocr':
                asked = self._ask(family + ':latest')[1]['prompt']
                with self.subTest(family=family):
                    self.assertEqual('fr' in asked.replace('from', ''),
                                     'language' in (declared.get('params') or ()))

    def test_a_page_rendered_as_html_becomes_markdown_with_its_struck_out_words(self):
        page = ('<div data-bbox="1 2 3 4" data-label="Title"><h2>Points</h2></div>\n'
                '<div data-label="Text"><p>le <del>lundi</del> mardi<br/>à <b>neuf</b> heures</p></div>\n'
                '<div data-label="List"><ul><li>un</li><li>deux<ul><li>bis</li></ul></li></ul></div>\n'
                '<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>x|y</td></tr></table>')
        self.assertEqual('## Points\n\nle ~~lundi~~ mardi\nà **neuf** heures\n\n- un\n- deux\n  - bis'
                         '\n\n| A | B |\n| --- | --- |\n| 1 | x\\|y |',
                         self._ask('chandra-ocr:latest', page)[0])
        mixed = 'Un titre\n<table><tr><td>1</td></tr></table>\nla suite'
        self.assertEqual(mixed, self._ask('chandra-ocr:latest', mixed)[0], 'a Markdown page is kept')

    def test_a_thumbnail_is_said_and_a_real_page_or_a_cropped_line_is_not(self):
        import tempfile

        from PIL import Image
        from wama.common.backends.ocr_base import reading_notices, small_image_size
        with tempfile.TemporaryDirectory() as folder:
            sizes = {}
            for size in ((355, 768), (1240, 1754), (900, 60)):
                path = str(Path(folder) / f'{size[0]}.png')
                Image.new('RGB', size, 'white').save(path)
                sizes[size] = small_image_size(path)
        self.assertEqual({(355, 768): (355, 768), (1240, 1754): None, (900, 60): None}, sizes)
        from types import SimpleNamespace
        notices = reading_notices(SimpleNamespace(cut_pages=[2], unfinished_pages=[3],
                                                  small_image=(355, 768)))
        self.assertEqual(['ocr_loop_cut', 'ocr_length_cut', 'ocr_small_image'],
                         [n['key'] for n in notices])

    def _remote_run(self, key, sends_as_is=True):
        """One page read by the remote engine of `key`'s source — what left, or what was refused."""
        from unittest import mock

        from wama.common.backends import glm_ocr_backend, remote_ocr_backend
        engine = {'albert': remote_ocr_backend.AlbertOcrBackend,
                  'anthropic': remote_ocr_backend.AnthropicOcrBackend,
                  'ollama': glm_ocr_backend.GlmOcrBackend}[key.split(':')[0]]()
        engine.catalogue_key = key
        engine.authorize('user-key', scope='user:3')
        engine.sends_as_is = sends_as_is
        asked = {}
        with mock.patch.object(glm_ocr_backend, '_image_to_b64',
                               side_effect=lambda path, side=0: asked.update(side=side) or 'AAAA'), \
                mock.patch('wama.common.utils.llm_utils.llm_chat',
                           side_effect=lambda messages, **kw: asked.update(kw) or ('page', None)):
            try:
                return engine.run('/x.jpg'), asked
            except RuntimeError as exc:
                return exc, asked

    def test_a_remote_engine_reads_with_the_users_key_in_the_words_of_the_family(self):
        """2026-12-05: `albert:lightonocr-3-4b` was in the catalogue and no OCR backend served the
        `albert` engine. The reading is Ollama's; only the provider, its key and its count change —
        and a family is the model's whoever serves it (LightOnOCR asks for no prompt)."""
        text, asked = self._remote_run('albert:lightonocr-3-4b')
        self.assertEqual('page', text)
        self.assertEqual(('albert', 'lightonocr-3-4b', 'user-key', 'user:3', 2048),
                         tuple(asked.get(k) for k in ('provider', 'model', 'api_key',
                                                       'saturation_scope', 'side')))
        _, gemma = self._remote_run('albert:gemma-4-31b-it')
        self.assertEqual(glm_ocr_backend_remote_side(), gemma['side'],
                         'a remote image is brought down even when the family declares no size')
        _, local = self._remote_run('ollama:glm-ocr:latest')
        self.assertEqual(('ollama', 0), (local['provider'], local['side']))
        self.assertNotIn('api_key', local, 'nothing of a key goes to Ollama')

    def test_a_profile_that_protects_what_it_sends_keeps_the_page_at_home(self):
        """An image cannot be pseudonymised (the privacy gate reads text only): under « pseudonymise »
        or « occult » for that hosting, nothing leaves — and Ollama, which reads here, still reads."""
        refused, asked = self._remote_run('anthropic:claude-sonnet-4-6', sends_as_is=False)
        self.assertIsInstance(refused, RuntimeError)
        self.assertIn("n'a pas été envoyée", str(refused))
        self.assertNotIn('provider', asked, 'refused before any call')
        self.assertEqual('page', self._remote_run('ollama:glm-ocr:latest', sends_as_is=False)[0])

    def test_a_code_block_of_the_page_is_kept(self):
        """Contre-épreuve : un bloc de CODE annoncé peut rendre la structure d'une page imprimée."""
        page = "Exemple :\n```python\nprint('x')\n```\nFin."
        self.assertEqual(page, self._ocr([(page, None)])[0])


class UprightImageTests(SimpleTestCase):
    """`ocr_base.upright_image` — card #1335 : une note photographiée de côté, sans EXIF, que
    GLM-OCR ne lisait pas couchée. Le classifieur est bouchonné : ce qui se mesure ici est ce que
    la brique FAIT de sa prédiction (le classifieur réel est mesuré à part, cf. WAMA_LLM)."""

    def _upright(self, angle, confidence=0.95, exif_orientation=None, size=(40, 20)):
        import tempfile
        from unittest import mock

        from PIL import Image

        from wama.common.backends import ocr_base
        image = Image.new('RGB', size, 'white')
        exif = image.getexif()
        if exif_orientation:
            exif[0x0112] = exif_orientation
        work = Path(tempfile.mkdtemp(prefix='test_upright_'))
        source = work / 'photo.jpg'
        image.save(source, format='JPEG', exif=exif)
        orientation = mock.Mock()
        orientation.page_orientation.return_value = (angle, confidence)
        with mock.patch.object(ocr_base, '_orientation_backend', return_value=orientation):
            result = ocr_base.upright_image(str(source), str(work))
        return source, Path(result), Image.open(result).size

    def test_a_sideways_page_is_rotated_into_a_copy(self):
        source, result, size = self._upright(90)
        self.assertNotEqual(source, result, "l'original n'est jamais réécrit")
        self.assertEqual((20, 40), size)

    def test_an_upright_page_is_returned_untouched(self):
        source, result, _ = self._upright(0)
        self.assertEqual(source, result)

    def test_an_uncertain_prediction_is_not_followed(self):
        source, result, _ = self._upright(90, confidence=0.3)
        self.assertEqual(source, result)

    def test_the_exif_orientation_is_applied_even_when_the_page_is_upright(self):
        """Le décodeur d'Ollama ignore l'EXIF : une photo de téléphone tenue de côté partait
        couchée."""
        source, result, size = self._upright(0, exif_orientation=6)
        self.assertNotEqual(source, result)
        self.assertEqual((20, 40), size)


class UprightDocumentTests(SimpleTestCase):
    """`ocr_base.upright_document` (2026-11-10, Fabien : « on ne gère la remise d'aplomb que des
    images ? ») — a PDF page by page like a photo : it left as it was, GLM-OCR alone uprighting
    its pages, olmOCR, docTR and the score reading not ; and the leveling saw images only."""

    def _pdf(self, folder, images):
        from PIL import Image
        from wama.common.utils.pdf_pages import pages_to_pdf
        paths = []
        for index, image in enumerate(images):
            path = folder / f'p{index}.png'
            (image if hasattr(image, 'save') else Image.fromarray(image)).save(path)
            paths.append(path)
        return pages_to_pdf(paths, str(folder / 'doc.pdf'), dpi=100)

    def _sizes(self, path):
        import fitz
        with fitz.open(path) as pdf:
            return [(round(p.rect.width), round(p.rect.height)) for p in pdf]

    def _classifier(self):
        """A stand-in classifier : a page wider than tall lies on its side."""
        from unittest import mock
        orientation = mock.Mock()
        orientation.page_orientation.side_effect = lambda image: (
            (90, 0.95) if image.shape[1] > image.shape[0] else (0, 0.95))
        return orientation

    def test_a_page_on_its_side_is_turned_and_the_pdf_rebuilt(self):
        import tempfile
        from unittest import mock

        from PIL import Image
        from wama.common.backends import ocr_base
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source = self._pdf(tmp, [Image.new('RGB', (200, 300), 'white'),
                                     Image.new('RGB', (300, 200), 'white')])
            with mock.patch.object(ocr_base, '_orientation_backend', return_value=self._classifier()):
                result = ocr_base.upright_document(source, str(tmp), dpi=100)
                (tmp / 'straight').mkdir()
                straight = self._pdf(tmp / 'straight', [Image.new('RGB', (200, 300), 'white')])
                unchanged = ocr_base.upright_document(straight, str(tmp), dpi=100)
            self.assertNotEqual(source, result, 'the original is never rewritten')
            self.assertEqual([(144, 216), (144, 216)], self._sizes(result))
            self.assertEqual(straight, unchanged, 'a PDF whose pages stand is returned as it is')

    def test_a_tilted_score_page_of_a_pdf_is_leveled(self):
        import tempfile
        from unittest import mock

        import fitz
        import numpy as np
        from wama.common.backends import ocr_base
        from wama.common.tests.tests_score_reading import _photo
        from wama.common.utils.score_page import page_angle
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            source = self._pdf(tmp, [_photo(angle=6)])
            with mock.patch.object(ocr_base, '_orientation_backend', return_value=None):
                self.assertEqual(source, ocr_base.upright_document(source, str(tmp), dpi=100),
                                 'without `level`, a tilt is left to the engine')
                result = ocr_base.upright_document(source, str(tmp), level=True, dpi=100)
            with fitz.open(result) as pdf:
                pix = pdf[0].get_pixmap(dpi=100, colorspace=fitz.csGRAY, alpha=False)
            gray = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width)
            self.assertNotEqual(source, result)
            self.assertAlmostEqual(0, page_angle(gray), delta=0.5)


class TheOcrContractReadsUprightTests(TestCase):
    """2026-11-10, Fabien (« les apps générées : régénérer ou porter ? ») — the uprighting lived in
    the Reader's glue : a generated twin calls the engine through `run_contract`, without that
    glue, and read its photos lying down. It is the OCR CONTRACT's now (`ocr_base._reads_upright`),
    once per page whoever calls."""

    def _counting(self):
        from unittest import mock
        calls = []
        return calls, mock.patch('wama.common.backends.ocr_base.upright_image',
                                 side_effect=lambda path, folder, *a: calls.append(path) or path)

    def test_the_common_door_hands_any_engine_its_document_upright(self):
        from unittest import mock

        from wama.common.backends.manager import run_contract
        from wama.reader.tests_model_keys import _FakeOCR

        class Recorder(_FakeOCR):
            def run(self, work_file, mode='auto', language='', progress_callback=None,
                    on_partial=None):
                self.seen = (work_file, mode)
                return 'text'
        engine = Recorder()
        with mock.patch('wama.common.backends.ocr_base.upright_document',
                        side_effect=lambda path, folder, model_key=None: f'{path}.upright'):
            self.assertEqual('text', run_contract(engine, work_file='/scan.png', mode='printed',
                                                  not_an_argument='x'))
        self.assertEqual(('/scan.png.upright', 'printed'), engine.seen,
                         'upright, and the settings still chosen on the signature of the engine')

    def test_the_card_s_orientation_model_reaches_the_contract_not_the_engine(self):
        """`ROUTE §10.6` 5.5 (2026-12-14) : the classifier a card designates (`orientation_model`)
        arrives by its schema name, like any setting (`run_contract`) — the CONTRACT uprights
        with it, the engine never receives it."""
        from unittest import mock

        from wama.common.backends.manager import run_contract
        from wama.reader.tests_model_keys import _FakeOCR

        class Recorder(_FakeOCR):
            def run(self, work_file, mode='auto', language='', progress_callback=None,
                    on_partial=None, **kwargs):
                self.extra = kwargs
                return 'text'
        engine, used = Recorder(), []
        with mock.patch('wama.common.backends.ocr_base.upright_document',
                        side_effect=lambda path, folder, model_key=None: used.append(model_key)
                        or path):
            run_contract(engine, work_file='/scan.png', orientation_model='github:other:v1')
            run_contract(engine, work_file='/scan.png')
        self.assertEqual(['github:other:v1', None], used, 'the default: the contract\'s own')
        self.assertEqual({}, engine.extra, 'never handed to the engine')
        # Le nom que reçoit le contrat est celui que la card DÉCLARE (revérification du
        # 2026-12-15) : renommé d'un seul côté, le classifieur désigné serait perdu.
        from wama.common.backends.ocr_base import ORIENTATION_SETTING
        from wama.common.utils.param_schema import schema_for_app
        self.assertIn(ORIENTATION_SETTING, {p['name'] for p in schema_for_app('reader')})

    def test_glm_ocr_uprights_each_page_of_a_pdf_once(self):
        import tempfile
        from unittest import mock

        from PIL import Image
        from wama.common.backends import glm_ocr_backend
        engine = glm_ocr_backend.GlmOcrBackend()
        engine.catalogue_key = 'ollama:glm-ocr:latest'
        calls, counting = self._counting()
        with tempfile.TemporaryDirectory() as tmp:
            source = UprightDocumentTests()._pdf(Path(tmp), [Image.new('RGB', (200, 300), 'white')] * 2)
            with counting, mock.patch.object(glm_ocr_backend, '_ocr_image', return_value='page'):
                engine.run(source)
        self.assertEqual(2, len(calls), 'the contract uprights the pages, the engine no more')

    def _pdf_run(self, answers, pages=3):
        """Runs a PDF whose page readings come from `answers` ; `(text or error, waits said)`."""
        import tempfile
        from unittest import mock

        from PIL import Image
        from wama.common.backends import glm_ocr_backend
        engine, said, answers = glm_ocr_backend.GlmOcrBackend(), [], iter(answers)
        engine.catalogue_key = 'ollama:glm-ocr:latest'
        self.said, self.slept = said, []

        def read(*args, **kwargs):
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return answer
        with tempfile.TemporaryDirectory() as tmp:
            source = UprightDocumentTests()._pdf(Path(tmp), [Image.new('RGB', (200, 300), 'white')] * pages)
            with self._counting()[1], mock.patch.object(glm_ocr_backend, '_ocr_image', side_effect=read), \
                    mock.patch('wama.common.utils.network_retry.time.sleep', side_effect=self.slept.append), \
                    mock.patch('wama.common.utils.network_retry.failed_retries', return_value=2):
                try:
                    text = engine.run(source, progress_callback=lambda pct, message: said.append(message))
                except RuntimeError as exc:
                    text = exc
        return text, [one for one in said if 'reprise' in one]

    def test_an_outage_on_one_page_does_not_lose_the_pages_already_read(self):
        """2026-12-27, fresh reader: page 40 fell on an outage, the 39 pages read were lost."""
        outage = RuntimeError('OCR m en échec : Ollama HTTP 503: busy')
        text, waits = self._pdf_run(['one', 'two', outage, 'three'])
        self.assertEqual(('one\n\n---\n\ntwo\n\n---\n\nthree', 1), (text, len(waits)))
        # On the first page nothing is lost: the failure goes out at once, the next engine takes over.
        self.assertEqual((outage, []), self._pdf_run([outage, 'never asked']))
        # What the MODEL answered is not asked again ; an outage that lasts goes out as it is.
        loop = RuntimeError('OCR m en échec : Ollama HTTP 500: token repeat limit reached')
        self.assertEqual((loop, []), self._pdf_run(['one', loop, 'never asked']))
        self.assertEqual((outage, 2), (lambda got: (got[0], len(got[1])))(self._pdf_run(['one'] + [outage] * 3)))

    def test_the_retries_of_a_document_are_short_counted_once_and_say_when_they_start_again(self):
        """2026-12-27, second fresh reader : each page could hold the only worker of the card for minutes, and
        a stop asked during the wait was seen after the next reading only."""
        from wama.common.utils.network_retry import RETRY_WAITS_S
        outage = RuntimeError('OCR m en échec : Ollama HTTP 503: busy')
        failed, waits = self._pdf_run(['one', outage, 'two', outage, 'three', outage, 'never asked'], pages=4)
        self.assertEqual((outage, 2), (failed, len(waits)), 'two retries for the document, not for each page')
        self.assertLessEqual(max(self.slept), max(RETRY_WAITS_S))
        after = self.said[self.said.index(waits[0]) + 1]
        self.assertIn('page 2/4', after, 'the progress is told again before the reading')

    def test_the_reader_text_reading_uprights_its_image_once(self):
        from wama.reader import tasks
        from wama.reader.tests_model_keys import _Ctx, _FakeOCR
        from unittest import mock
        user = get_user_model().objects.create_user('reader_upright_once', password='x')
        item = ReadingItem.objects.create(user=user, backend='reader:doctr',
                                          input_file='reader/x/input/scan.png')
        calls, counting = self._counting()
        with counting, mock.patch('wama.common.backends.manager.backend_instance_for_key',
                                  return_value=_FakeOCR()), \
                mock.patch.object(tasks, '_format_as_markdown', side_effect=lambda t, l: t), \
                mock.patch('wama.common.utils.preview_utils.publish_partial_text'), \
                mock.patch('wama.common.utils.preview_utils.clear_partial'):
            tasks._read(item, _Ctx())
        self.assertEqual([item.input_file.path], calls,
                         'the glue hands the engine its file ; the contract uprights it')
