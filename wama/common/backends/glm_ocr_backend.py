"""
OCR par un modèle qui VOIT, servi hors du processus WAMA — Ollama ici, un fournisseur distant dans
`remote_ocr_backend` (2026-12-05), par la même lecture (`_ocr_image`).

Né pour GLM-OCR 0.9B (d'où son nom) ; sert tout modèle OCR tenu par Ollama (`ollama pull glm-ocr`,
ou un GGUF du Hub `hf.co/<org>/<dépôt>`) et, sous le contrat OCR, un modèle de langage qui voit (le
second lecteur du Reader). Aucun poids local, aucune VRAM réservée ici : le service les tient.
"""

import logging
import re
from pathlib import Path
from typing import Callable, Optional

from wama.common.backends.ocr_base import OCRBackend
from wama.common.utils.llm_utils import REMOTE_MAX_SIDE, image_to_b64 as _image_to_b64
from wama.common.utils.pdf_pages import pdf_page_images

logger = logging.getLogger(__name__)

#: En deçà, ce qu'un modèle arrêté a rendu n'est pas une lecture.
MIN_KEPT_WORDS = 5
#: Plafond de la réponse pour UNE page ; l'atteindre se DIT (`unfinished_pages`).
PAGE_TOKENS = 4096


#: Le plus long silence admis sur une page (secondes) : le CHARGEMENT du modèle par Ollama en fait
#: partie. Mesuré le 2026-12-04, carte partagée : un modèle de 17 Go dépassait 180 s sur deux pages ;
#: à 600 s il en lit une en 216 s, et dépasse encore sur celle qui le charge.
PAGE_TIMEOUT = 600.0


def is_remote_provider(source: str) -> bool:
    """La source sert-elle hors de cette machine ? Un fournisseur LLM DÉCLARÉ (`kind='llm'` du registre
    des sources) ; Ollama est un service de l'hôte. Jamais un nom de source écrit ici."""
    from wama.common import external_sources
    return getattr(external_sources.by_key().get(source or ''), 'kind', '') == 'llm'


def _ocr_image(model: str, image_path: str, language_hint: str = '', on_cut=None,
               on_unfinished=None, provider: str = 'ollama', api_key: str = '',
               scope='instance') -> str:
    """Le texte d'UNE image, par le modèle `model` de `provider` — appel par le client COMMUN
    (`llm_utils.llm_chat`), qui porte l'adresse de l'hôte, le proxy, et pour un fournisseur distant
    la clé (`api_key`), le compte de ses appels (`scope`) et ses limites de débit.
    Jusqu'au 2026-10-07 ce module tenait son propre client HTTP vers `/api/chat`.
    `on_cut()` est appelé quand la lecture a été coupée au premier passage (pastille de la card),
    `on_unfinished()` quand la réponse a atteint sa limite de longueur.

    La CONSIGNE est celle de la FAMILLE (`model_registry.FAMILLES_OLLAMA[…]['reading']`, 2026-12-04) :
    un modèle d'OCR est entraîné sur la sienne, et la nôtre, commune, faisait boucler PaddleOCR-VL
    (470 % d'erreurs par caractère, 37 % avec `OCR:`, mesuré sur une note manuscrite). Sans
    déclaration, la consigne commune. La famille se lit sur le NOM du modèle, quel que soit qui le
    sert : `albert:lightonocr-3-4b` reçoit la consigne de LightOnOCR comme son GGUF chez Ollama."""
    from wama.common.utils.llm_utils import llm_chat
    from wama.model_manager.services.model_registry import ollama_declaration
    reading = ollama_declaration(model).get('reading') or {}
    remote = is_remote_provider(provider)
    max_side = reading.get('max_side') or (REMOTE_MAX_SIDE if remote else 0)

    lang_note = f" The document language is {language_hint}." if language_hint else ""
    prompt = (
        "You are an expert OCR system. Extract ALL text from this image exactly as it appears, "
        "preserving the layout, paragraphs, lists, and tables."
        f"{lang_note} "
        "Output only the extracted text, nothing else."
    )
    outcome = {}
    access = {'api_key': api_key or None, 'saturation_scope': scope} if remote else {}
    text, error = llm_chat([{'role': 'user', 'content': reading.get('prompt', prompt),
                             'images': [_image_to_b64(image_path, max_side)]}],
                           model=model, provider=provider, num_predict=PAGE_TOKENS, think=False,
                           timeout=PAGE_TIMEOUT, temperature=reading.get('temperature', 0.0),
                           top_p=reading.get('top_p'), outcome=outcome, **access)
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
        # Seul l'arrêt d'un modèle laisse une lecture ; une PANNE au milieu d'une page (Ollama arrêté ou muet,
        # carte en erreur) laisse une page tronquée, que rien ne relançait (2026-12-27).
        from wama.common.utils.network_retry import model_answer, replied
        kept = strip_stuck_tail(outcome.get('partial') or '')
        if not model_answer(error) or len(re.findall(r'\w{2,}', kept)) < MIN_KEPT_WORDS:
            # Un autre moteur est le remède d'un modèle qui ne sait pas lire la page ; une panne se relance.
            advice = ' — essayer un autre moteur.' if replied(error) else ''
            raise RuntimeError(f"OCR {model} en échec : {error}{advice}")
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

    #: Le nom dit à la progression de la card.
    reader_label = 'OCR (Ollama)'

    def _refuse_unprotected_send(self) -> None:
        """Un fournisseur DISTANT ne reçoit la page que si le profil de l'utilisateur laisse partir
        tel quel ce qu'il envoie à cet hébergement (`sends_as_is`, posé par la porte commune).
        Une image ne se pseudonymise pas (`privacy.gate` ne lit que du texte) : sous « pseudonymiser »
        ou « occulter », rien ne part — la règle de la porte, « détection impossible = rien ne
        part ». Ollama lit sur cette machine : rien à refuser."""
        if not is_remote_provider(self.ENGINE) or getattr(self, 'sends_as_is', True):
            return
        from wama.common.privacy.gate import picture_refused_text
        raise RuntimeError(picture_refused_text(self.ENGINE, 'la page'))

    def _model_tag(self) -> str:
        """L'identifiant du modèle chez son service (`ollama:glm-ocr:latest` → `glm-ocr:latest`,
        `albert:lightonocr-3-4b` → `lightonocr-3-4b`)."""
        from wama.common.utils.model_keys import model_id
        tag = model_id(self.catalogue_key) if self.catalogue_key else ''
        if not tag:
            raise ValueError(f"{self.reader_label} : aucun modèle désigné — la porte commune pose sa "
                             "clé de catalogue (`backend_instance_for_key`).")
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
        self._refuse_unprotected_send()

        if progress_callback:
            progress_callback(5, f"{self.reader_label} : initialisation…")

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
            failures = {}

            def read(page):
                failures.pop(page, None)
                try:
                    texts[page:] = [_ocr_image(
                        model, tmp_images[page], language,
                        on_cut=lambda: self.cut_pages.append(page + 1),
                        on_unfinished=lambda: self.unfinished_pages.append(page + 1),
                        provider=self.ENGINE, api_key=getattr(self, '_api_key', ''),
                        scope=getattr(self, '_scope', 'instance'))]
                except RuntimeError as exc:
                    failures[page] = exc

            left = None                     # les reprises qui restent au DOCUMENT, comptées à la première
            for i in range(n_pages):
                pct_start = 15 + int(i / n_pages * 75)
                msg = (f"{self.reader_label} : page {i + 1}/{n_pages}…" if n_pages > 1
                       else f"{self.reader_label} : lecture…")
                if progress_callback:
                    progress_callback(pct_start, msg)

                read(i)
                if i and i in failures:
                    # Une panne PASSAGÈRE après des pages lues les perdait toutes : la page se reprend, par la
                    # règle commune (2026-12-27). À la première page rien n'est perdu : l'échec sort tout de
                    # suite, et le relais du moteur prend la main. Attentes COURTES et reprises comptées pour
                    # le document entier : la file de la carte n'a qu'un worker, tous attendent avec lui.
                    from wama.common.utils import network_retry
                    if left is None:
                        left = network_retry.failed_retries()

                    def waiting(turn, turns, _count, wait, page=i + 1, at=pct_start):
                        if progress_callback:
                            progress_callback(at, f"Page {page}/{n_pages} : lecteur indisponible, reprise "
                                                  f"{turn}/{turns} dans {wait:g} s")

                    def again(page, at=pct_start, said=msg):
                        if progress_callback:
                            progress_callback(at, said)     # un arrêt demandé pendant l'attente se voit ici
                        read(page)
                    left -= network_retry.retry_rounds(
                        [i], again, lambda page: str(failures.get(page, '')), rounds=left,
                        waits=network_retry.RETRY_WAITS_S, label=f'{self.reader_label}, page {i + 1}',
                        on_round=waiting)['rounds']
                if i in failures:
                    raise failures[i]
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
            logger.info(f"[{self.ENGINE} OCR] {model} : {len(full_text)} caractères lus dans "
                        f"{path.name} ({n_pages} page(s))")
            return full_text
            # ⚠ Plus de bloc de nettoyage ici : il est porté par le `with work_dir(...)`.
            # L'ancien retirait les images une à une puis le dossier « s'il est vide » —
            # deux conditions qui le faisaient échouer précisément quand il restait quelque
            # chose à nettoyer. Le fichier d'origine n'a jamais été concerné : il vit dans
            # `media/`, pas dans le dossier de travail.
