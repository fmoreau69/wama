"""
GLM-OCR backend — ZhipuAI GLM-OCR 0.9B via Ollama.

GLM-OCR is a 0.9B vision-language model specialized for OCR tasks.
It ranked #1 on OmniDocBench V1.5 (score 94.62) while being dramatically
smaller than olmOCR-7B (~2.2 GB vs ~14 GB).

Requirements:
    any OCR model held by Ollama (`ollama pull glm-ocr`, or a Hub GGUF `hf.co/<org>/<repo>`)

No local model files or VRAM management required — Ollama handles everything.
"""

import base64
import logging
import re
from pathlib import Path
from typing import Callable, Optional

from wama.common.backends.ocr_base import OCRBackend
from wama.common.utils.pdf_pages import pdf_page_images

logger = logging.getLogger(__name__)

def _image_to_b64(image_path: str, max_side: int = 0) -> str:
    """Read an image file and return its base64-encoded content — its longest side brought down to
    `max_side` when the model's family declares one (0 = the file as it is).

    ⚠ Le décodeur d'Ollama ignore l'EXIF : l'image doit arriver DÉJÀ droite — c'est le rôle du
    contrat OCR, qui redresse le document avant tout `run` (`ocr_base._reads_upright`)."""
    if max_side:
        import io

        from PIL import Image
        with Image.open(image_path) as source:
            if max(source.size) > max_side:
                image = source.convert('RGB')
                image.thumbnail((max_side, max_side), Image.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, format='JPEG', quality=95)
                return base64.b64encode(buffer.getvalue()).decode('utf-8')
    with open(image_path, 'rb') as fh:
        return base64.b64encode(fh.read()).decode('utf-8')


#: En deçà, ce qu'un modèle arrêté a rendu n'est pas une lecture.
MIN_KEPT_WORDS = 5
#: Plafond de la réponse pour UNE page ; l'atteindre se DIT (`unfinished_pages`).
PAGE_TOKENS = 4096


#: Le plus long silence admis sur une page (secondes) : le CHARGEMENT du modèle par Ollama en fait
#: partie. Mesuré le 2026-12-04, carte partagée : un modèle de 17 Go dépassait 180 s sur deux pages ;
#: à 600 s il en lit une en 216 s, et dépasse encore sur celle qui le charge.
PAGE_TIMEOUT = 600.0


def _ocr_image(model: str, image_path: str, language_hint: str = '', on_cut=None,
               on_unfinished=None) -> str:
    """Le texte d'UNE image, par le modèle Ollama `model` — appel par le client COMMUN
    (`llm_utils.llm_chat`, fournisseur `ollama`), qui porte l'adresse de l'hôte et le proxy.
    Jusqu'au 2026-10-07 ce module tenait son propre client HTTP vers `/api/chat`.
    `on_cut()` est appelé quand la lecture a été coupée au premier passage (pastille de la card),
    `on_unfinished()` quand la réponse a atteint sa limite de longueur.

    La CONSIGNE est celle de la FAMILLE (`model_registry.FAMILLES_OLLAMA[…]['reading']`, 2026-12-04) :
    un modèle d'OCR est entraîné sur la sienne, et la nôtre, commune, faisait boucler PaddleOCR-VL
    (470 % d'erreurs par caractère, 37 % avec `OCR:`, mesuré sur une note manuscrite). Sans
    déclaration, la consigne commune."""
    from wama.common.utils.llm_utils import llm_chat
    from wama.model_manager.services.model_registry import ollama_declaration
    reading = ollama_declaration(model).get('reading') or {}

    lang_note = f" The document language is {language_hint}." if language_hint else ""
    prompt = (
        "You are an expert OCR system. Extract ALL text from this image exactly as it appears, "
        "preserving the layout, paragraphs, lists, and tables."
        f"{lang_note} "
        "Output only the extracted text, nothing else."
    )
    outcome = {}
    text, error = llm_chat([{'role': 'user', 'content': reading.get('prompt', prompt),
                             'images': [_image_to_b64(image_path, reading.get('max_side') or 0)]}],
                           model=model, provider='ollama', num_predict=PAGE_TOKENS, think=False,
                           timeout=PAGE_TIMEOUT, temperature=reading.get('temperature', 0.0),
                           top_p=reading.get('top_p'), outcome=outcome)
    # ⚠⚠ L'ÉCHEC N'EST PLUS AVALÉ (2026-10-12, card reader #1335). L'erreur était journalisée
    # puis la page rendait '' : un OCR EN ÉCHEC devenait un SUCCÈS à 0 caractère, et l'assistant,
    # interrogé sur le texte, ne pouvait que dire qu'il n'y en avait pas — l'utilisateur y a lu
    # une lacune d'API. Mesuré : Ollama 500 « prediction aborted, token repeat limit reached » sur
    # une note manuscrite de 1848×4000. ⚠ PAS de nouvel essai : échantillonné (0,2) ou découpé en
    # bandes, le modèle ne lève plus d'erreur mais rend le même paragraphe en boucle (mesuré) —
    # un faux succès pire que l'échec. Le remède est un AUTRE moteur, et l'erreur le dit.
    from wama.common.backends.ocr_base import (is_degenerate_output, strip_stuck_tail,
                                               trim_repetition, unwrap_format_fences)
    from wama.common.backends.ocr_markup import markup_to_markdown
    if error:
        # Ce qui est PERDU n'est que la fin (2026-12-04) : Ollama arrête un modèle qui ne sait pas
        # s'arrêter, APRÈS qu'il a lu la page entière (mesuré sur glm-ocr, deux notes). Le texte déjà
        # reçu est la lecture ; la pastille dit de la vérifier. Rien de lisible reçu : l'échec, dit.
        kept = strip_stuck_tail(outcome.get('partial') or '')
        if len(re.findall(r'\w{2,}', kept)) < MIN_KEPT_WORDS:
            raise RuntimeError(f"OCR {model} en échec : {error} — essayer un autre moteur.")
        logger.warning(f"[GlmOcr] {error} — la lecture reçue est gardée ({len(kept)} caractères) : "
                       f"{image_path}")
        text = kept
    text, looped = (text or '').strip(), bool(error)
    if outcome.get('cut'):
        kept = strip_stuck_tail(text)
        looped, text = kept != text, kept
    if is_degenerate_output(text):
        # Une boucle APRÈS une lecture juste est le cas mesuré : on garde le premier passage, et
        # on ne déclare l'échec que si ce qui reste tourne encore en boucle.
        text, trimmed = trim_repetition(text)
        if trimmed:
            logger.warning(f"[GlmOcr] sortie en boucle coupée au premier passage "
                           f"({len(text)} caractères gardés) : {image_path}")
            looped = True
        if is_degenerate_output(text):
            raise RuntimeError(f"OCR {model} : la sortie tourne en boucle (le même passage "
                               f"répété) — le modèle ne lit pas ce document ; essayer un autre "
                               f"moteur.")
    # La limite de longueur atteinte par une BOUCLE n'a rien retranché de la page : c'est la coupe qui
    # se dit. Atteinte en lisant, elle a perdu la fin.
    if looped and on_cut:
        on_cut()
    elif outcome.get('cut') and not looped and on_unfinished:
        on_unfinished()
    return markup_to_markdown(unwrap_format_fences(text))


class GlmOcrBackend(OCRBackend):
    """
    OCR par GLM-OCR 0.9B, servi par OLLAMA — au contrat OCR depuis le 2026-10-07.

    Le patron d'`AlbertTranscriptionBackend` : un modèle hors processus qui fait une TÂCHE a un
    backend au contrat de cette tâche, dont le moteur est la source qui le sert (`ollama`).
    La résolution le lie aux modèles OCR d'Ollama (contrat LIANT) et à eux seuls — le chat
    d'Ollama n'a pas de contrat, Ollama est déclaré multi-tâches au registre des sources.
    Le modèle se REÇOIT (`catalogue_key`, posée par la porte commune), il ne se devine plus.

    Works on both images and PDFs (converts PDF pages to images first).
    Much lighter than olmOCR-7B: ~2.2 GB RAM/VRAM managed by Ollama.
    """

    #: Moteur piloté : la SOURCE qui sert le modèle, comme le déclare sa ligne de catalogue.
    ENGINE = 'ollama'
    #: Le modèle se charge dans l'Ollama hôte, pour tous (le même nom que son porteur d'inventaire).
    SERVED_BY = 'ollama'
    name = 'glm_ocr'
    description = "GLM-OCR — OCR de documents, servi par Ollama."
    REQUIRED_PACKAGES = ['httpx']
    #: La mémoire est tenue par Ollama, hors du processus : rien à réserver ici.
    recommended_vram_gb = 0

    def __init__(self):
        self._ready = False

    @classmethod
    def is_available(cls) -> bool:
        """Exécutable = le démon Ollama répond. C'est ce que le sélecteur commun lit
        (`backend_missing`, verdict mémorisé une minute) : un Ollama éteint écarte ses modèles OCR
        du tirage « auto » de TOUTE app.

        ⚠ Jusqu'au 2026-10-10 : « Ollama répond ET sert GLM-OCR ». Ce backend sert TOUT modèle
        OCR tenu par Ollama (le modèle arrive par sa clé, la consigne est celle de sa famille) — PaddleOCR-VL,
        Chandra, LightOnOCR… tirés du Hub en GGUF : sans GLM-OCR, tous auraient été grisés. La
        présence d'UN modèle est son `is_downloaded`, pas une propriété du backend. Sonde commune
        du démon : `ollama_host._MoteurOllama` (refus de connexion = éteint ; tout autre échec ne
        condamne pas)."""
        from wama.common.utils.ollama_host import _MoteurOllama
        return not _MoteurOllama.missing_packages()

    @classmethod
    def renders_structure(cls, key: str) -> bool:
        from wama.common.utils.model_keys import model_id
        from wama.model_manager.services.model_registry import ollama_declaration
        return bool((ollama_declaration(model_id(key)).get('reading') or {}).get('structured'))

    def load(self, model: Optional[str] = None) -> bool:
        """Rien à charger ici : Ollama tient le modèle."""
        self._ready = True
        return True

    @property
    def is_loaded(self) -> bool:
        return self._ready

    def unload(self) -> None:
        self._ready = False

    def _model_tag(self) -> str:
        """Le tag Ollama du modèle désigné (`ollama:glm-ocr:latest` → `glm-ocr:latest`)."""
        from wama.common.utils.model_keys import model_id
        tag = model_id(self.catalogue_key) if self.catalogue_key else ''
        if not tag:
            raise ValueError("GLM-OCR : aucun modèle désigné — la porte commune pose sa clé de "
                             "catalogue (`backend_instance_for_key`).")
        return tag

    def run(
        self,
        work_file: str,
        mode: str = 'auto',
        language: str = '',
        progress_callback: Optional[Callable[[int, str], None]] = None,
        on_partial: Optional[Callable[[str], None]] = None,
    ) -> str:
        """
        Extract text from a document or image.

        Args:
            work_file:   Path to the input file (PDF, PNG, JPG, …)
            mode:        'auto' | 'printed' | 'handwritten' (hint only — GLM-OCR handles both)
            language:    ISO language code hint (e.g. 'fr', 'en')
            progress_callback: Optional callable(pct: int, msg: str)
            on_partial:  callback(texte_cumulé) après chaque page — aperçu « PENDANT »
                         (contrat commun preview_utils).

        Returns:
            Extracted text as a string.
        """
        model = self._model_tag()
        self.cut_pages = []

        if progress_callback:
            progress_callback(5, "GLM-OCR : initialisation…")

        path = Path(work_file)
        ext  = path.suffix.lower()
        tmp_images: list[str] = []

        # Le dossier de travail appartient DÉSORMAIS à cette fonction (brique commune) : il
        # est supprimé quoi qu'il advienne — succès, exception, ou conversion qui rend [].
        from wama.common.utils.work_dir import work_dir
        with work_dir('glmocr') as travail:
            if ext == '.pdf':
                if progress_callback:
                    progress_callback(10, "Conversion PDF → images…")
                # Les pages arrivent déjà droites : le contrat OCR redresse le document avant
                # `run` (`ocr_base._reads_upright`) ; jusqu'au 2026-11-10 ce moteur redressait
                # lui-même les pages d'un PDF — une seconde passe du classifieur sous le Reader.
                tmp_images = pdf_page_images(work_file, str(travail), dpi=200)
                if not tmp_images:
                    raise RuntimeError("Impossible de convertir le PDF en images")
            else:
                # Single image file — use directly
                tmp_images = [work_file]

            n_pages  = len(tmp_images)
            texts    = []

            for i, img_path in enumerate(tmp_images):
                pct_start = 15 + int(i / n_pages * 75)
                msg = f"GLM-OCR : page {i + 1}/{n_pages}…" if n_pages > 1 else "GLM-OCR : extraction…"
                if progress_callback:
                    progress_callback(pct_start, msg)

                text = _ocr_image(model, img_path, language,
                                  on_cut=lambda page=i + 1: self.cut_pages.append(page),
                                  on_unfinished=lambda page=i + 1: self.unfinished_pages.append(page))
                texts.append(text)
                if on_partial:
                    try:
                        on_partial('\n\n---\n\n'.join(t for t in texts if t).strip())
                    except Exception:
                        pass  # best-effort : un tick d'aperçu raté n'arrête pas l'OCR

                if progress_callback:
                    progress_callback(pct_start + int(75 / n_pages), f"Page {i + 1}/{n_pages} terminée")

            if progress_callback:
                progress_callback(92, "Assemblage des pages…")

            # Join pages with a clear separator
            full_text = '\n\n---\n\n'.join(t for t in texts if t).strip()
            logger.info(f"[GlmOcr] Extracted {len(full_text)} chars from {path.name} ({n_pages} page(s))")
            return full_text
            # ⚠ Plus de bloc de nettoyage ici : il est porté par le `with work_dir(...)`.
            # L'ancien retirait les images une à une puis le dossier « s'il est vide » —
            # deux conditions qui le faisaient échouer précisément quand il restait quelque
            # chose à nettoyer. Le fichier d'origine n'a jamais été concerné : il vit dans
            # `media/`, pas dans le dossier de travail.
