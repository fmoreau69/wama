"""
Reader — Celery tasks for OCR processing.
"""
import logging
import os
from celery import shared_task
from django.core.cache import cache
from django.db import close_old_connections

from wama.common.utils.param_schema import sampling_of
from wama.common.utils.task_skeleton import WAITS

logger = logging.getLogger(__name__)

PROGRESS_CACHE_TTL = 3600  # 1 hour

# (Le singleton olmOCR écrit ici à la main est devenu le cache COMMUN de la porte de lancement
#  — `manager.backend_instance_for_key`, 2026-10-07 : instance gardée PAR CLÉ de catalogue.)


def _set_progress(item, pct: int, msg: str = ''):
    """`progress_fn` déclaré à la brique task_skeleton : le front du reader polle un DICT
    {'pct','msg'} (messages d'étape), pas l'entier nu du défaut."""
    cache.set(f'reader_progress_{item.pk}', {'pct': pct, 'msg': msg}, PROGRESS_CACHE_TTL)


def _count_pdf_pages(file_path: str) -> int:
    """Le nombre de pages d'un PDF — la brique commune (`pdf_pages.pdf_page_count`, 2026-12-06)."""
    from wama.common.utils.pdf_pages import pdf_page_count
    return pdf_page_count(file_path)


def _select_best_backend(item=None, failed=(), ctx=None) -> str:
    """Choisit le moteur OCR — la CLÉ de catalogue — par la brique COMMUNE de tirage
    (`resolve_model_choice`, celle des autres apps), sur le domaine que le schéma DÉCLARE
    (`params.py`, `utils/model_config.OCR_SPEC`).

    ⚠ La sonde de disponibilité propre au reader (`_backend_is_available` : « GLM-OCR répond-il
    dans Ollama ? ») est retirée le 2026-10-07 : c'est le BACKEND qui dit s'il est exécutable
    (`GlmOcrBackend.is_available`), et le sélecteur écarte déjà un modèle dont le backend ne
    l'est pas (`backend_missing`) — pour toute app, pas pour le seul reader.

    `item` (chantier C, 2026-09-20) : d'où lire le curseur rapide/qualité —
    `quality_intent_of(item, 'reader')` : réglage d'app de l'utilisateur, sinon équilibré.
    Jusque-là la brique était appelée SANS intention : le curseur n'existait pas au reader.

    Cette fonction ré-implémentait la cascade que le sélecteur commun fait déjà :
    préférence au modèle résident, sonde de disponibilité, seuil de VRAM libre, repli.
    Elle re-mesurait même la VRAM à la main (nvidia-smi puis torch) alors que
    `get_free_vram_gb()` existe et gère précisément le cas du worker Celery forké où
    `torch.cuda` n'est pas initialisé. Un seuil de 10 Go était écrit ici en dur, sans lien
    avec le `vram_gb` déclaré par olmOCR au catalogue : les deux pouvaient diverger
    silencieusement.

    `failed` (2026-12-04) : les moteurs qui viennent d'échouer sur cette page, écartés du tirage.

    `ctx` (2026-12-07) : le contexte du lancement — le type des pages laissé à « auto » s'y tranche par
    le détecteur que le schéma déclare (`options_resolution.detected_by`, `auto_model.launch_family`),
    et le tirage classe sur la mesure WAMA de ce type ; sans lui, le `mode` déclaré seul.

    Le REPLI reste intégral : catalogue vide ou injoignable → docTR, sur CPU, toujours
    disponible (`OCR_FALLBACK`). Une app ne doit jamais devenir intraitable parce que le
    catalogue n'a pas été synchronisé.
    """
    from wama.common.utils.auto_model import AUTO, resolve_model_choice
    from wama.reader.utils.model_config import OCR_FALLBACK
    return resolve_model_choice(
        AUTO, app_id='reader', item=item,
        # `prefer_loaded` : réutiliser un moteur déjà RÉSIDENT (olmOCR, ~10 min de chargement).
        prefer_loaded=True, downloaded_only=True, exclude=list(failed) or None,
        fallback=OCR_FALLBACK, ctx=ctx) or OCR_FALLBACK


def _try_direct_extraction(file_path: str) -> str:
    """Extract native text from a digital PDF using PyMuPDF (fitz).

    Returns the extracted text if the PDF contains selectable text
    (i.e., it is a digital/vector PDF, not a scanned image).
    Returns an empty string if the PDF is image-only or has no readable text.

    Une page sans couche texte (`document_text.pages_without_text`, le test COMMUN au Translator
    et à l'Anonymizer, 2026-10-29) envoie tout le document à l'OCR : jusque-là, la seule moyenne
    du document décidait, et un PDF natif portant une annexe scannée perdait l'annexe en silence.

    Le texte de chaque page est celui de la couche commune (`document_text.read_pdf_pages`,
    2026-12-01 : titres en lettres espacées recollés) — il était relu ici, page par page.
    """
    from wama.common.utils.document_text import pages_without_text, read_pdf_pages
    try:
        if pages_without_text(file_path):
            return ''
    except Exception:
        pass
    try:
        pages_text = read_pdf_pages(file_path)
        full_text = '\n\n'.join(t for t in pages_text if t.strip()).strip()
        # Heuristic: >= 20 chars per page on average → digital PDF
        avg_chars = len(full_text) / max(len(pages_text), 1)
        return full_text if avg_chars >= 20 else ''
    except Exception:
        return ''


def _extract_natural_text(text: str) -> str:
    """Extract natural_text from olmOCR JSON output, or return text as-is — a page rendered as HTML
    by its engine (a card read before 2026-12-04) becomes the Markdown it would be today — the
    common reading (`ocr_markup.read_text`, 2026-12-05), which the OCR bench measures too."""
    from wama.common.backends.ocr_markup import read_text
    return read_text(text)


def _format_as_markdown(text: str, language: str = '', model: str = '',
                        provider: str = None, sampling=None, user=None) -> str:
    """
    Use a local LLM (Ollama) to reformat raw OCR text as clean Markdown.
    Preserves all content — only applies structure (headings, lists, tables, bold…).

    `model` / `provider` : le modèle de langage de la card (`llm_model`), ou '' = le tier
    historique. Un échec LÈVE depuis le 2026-10-13 : il était avalé (texte brut rendu sans un mot)
    — c'est désormais le process `format` qui échoue, sur SA ligne, le texte lu restant en place.
    `sampling` : température, graine et top_p de la card (`sampling_of(item, 'llm_')`, 2026-10-22) ;
    un None = celui du modèle. `user` : le compte de la card, pour un modèle DISTANT (sa clé, sa porte
    de confidentialité — `llm_utils.chat_for_user`, 2026-12-10).
    """
    if not text or not text.strip():
        return text

    lang_hint = f" The document language is {language}." if language else ""
    system_prompt = (
        "You are a document formatting assistant.{hint} "
        "The following text was extracted by an OCR engine. "
        "Reformat it as clean, well-structured Markdown. "
        "Rules: preserve ALL content exactly — do not add, remove, translate, or summarise anything; "
        "use # / ## / ### for headings, - or * for bullet lists, | for tables, "
        "**bold** for labels or emphasis already present in the source; "
        "fix obvious OCR artefacts (run-on words, stray hyphens, broken line breaks). "
        "Return only the formatted Markdown, no preamble or explanation."
    ).format(hint=lang_hint)

    # `llm_chat` et non `ollama_chat` : dernier appelant direct porté le 2026-09-09 —
    # le contrat d'appel est documenté à `llm_utils.py::_APPEL_LLM` (dont le `model or None`).
    from wama.common.utils.llm_utils import chat_for_user, get_describer_model
    model = model or get_describer_model('text', 'markdown')

    result, error = chat_for_user(
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": text},
        ],
        model=model or None,
        provider=provider,
        user=user,
        num_predict=8192,
        num_ctx=8192,   # Cap KV cache — formatting needs no large context window
        think=False,
        timeout=30.0,  # Fast-fail when Ollama is unavailable
        temperature=(sampling or {}).get('temperature'),
        seed=(sampling or {}).get('seed'),
        top_p=(sampling or {}).get('top_p'),
    )

    if error or not result:
        raise RuntimeError(f"Mise en forme Markdown échouée : {error or 'réponse vide'}")

    return result.strip()


def reader_eta_key_size(item, backend: str = None) -> tuple[str, float, str]:
    """(clé, taille, unité) de l'ETA d'une lecture — temps ∝ nombre de pages, clé par moteur. UN
    lieu, partagé par la glu (moteur RÉSOLU) et la vue de progression (le moteur employé, sinon
    celui de la card : « auto » y est sa propre famille d'estimation) — ROUTE §11 #37.
    Sous l'IDENTIFIANT (2026-10-07) : la colonne porte une clé de catalogue depuis la route F4b
    ⑤ ; l'identifiant garde l'historique appris (`reader:olmocr`)."""
    from wama.common.utils.model_keys import model_id
    backend = model_id(backend or item.used_backend or item.backend)
    return f'reader:{backend}', max(int(item.page_count or 0), 1), 'page'


@shared_task(bind=True, name='wama.reader.tasks.read_document_task')
def read_document_task(self, item_id: int, process: str = None):
    """Squelette = brique commune task_skeleton (gardes, ingest, chrono, statuts, ETA,
    notifications) — olmOCR (~16 Go) et doctr chargent en VRAM depuis cette tâche : profil à
    risque exact de la garde anti-boucle-de-crash. Le front du reader pollant {'pct','msg'},
    l'écriture de progression est DÉCLARÉE (`progress_fn=_set_progress`).

    Depuis le 2026-10-13 la card porte un PIPELINE (`function_specs.PIPELINE` : lecture, mise en
    forme, analyse) : le squelette joue les process qu'un lancement retient, une ligne d'exécution
    chacun. `process` : lancement borné à ce process (▶ de la bande — ⚠ argument de tâche du
    2026-10-13 : workers à relancer)."""
    from wama.common.utils.task_skeleton import run_item_task
    from .function_specs import PIPELINE
    from .models import ReadingItem
    run_item_task(self, app_id='reader', model=ReadingItem, item_id=item_id,
                  pipeline=PIPELINE, processes=PROCESSES, notify_label='Reader',
                  progress_fn=_set_progress, only=process)


def _read(item, ctx):
    """Process `read` (glu, contrat task_skeleton) : texte natif d'un PDF numérique (chemin
    court), sinon le moteur OCR de la card. Rend le texte LU — sa mise en forme est le process
    `format`. Le résultat d'avant n'est plus vidé au départ : il l'est quand CE process le
    réécrit (relancer la seule analyse ne relit pas le document)."""
    ctx.console(f"[Reader] Démarrage : {item.filename}")
    ctx.progress(2, "Démarrage…")
    try:
        _ensure_page_count(item)

        # For PDFs: try native text extraction first (digital/vector PDFs)
        if item.input_file.name.lower().endswith('.pdf'):
            # 3 puis 4 (type des pages) puis 5 (le moteur, qui repart de 5) : la barre ne recule pas.
            ctx.progress(3, "Extraction native (texte vectoriel)…")
            direct_text = _try_direct_extraction(item.input_file.path)
            if direct_text:
                ctx.progress(100, "Terminé")
                return {
                    'fields': {'result_text': direct_text, 'raw_result': direct_text,
                               'used_backend': 'fitz_direct'},
                    'eta': reader_eta_key_size(item, backend='fitz_direct'),
                    # Aucun modèle n'a lu : ce temps n'est pas la vitesse de l'OCR de la card.
                    'no_model': True,
                    'output_fingerprint': _fingerprint(direct_text),
                    'notices': [],            # rien de coupé : efface la remarque d'un rendu passé
                    'label': item.filename,
                    'console_success': f"[Reader] ✓ {item.filename} — "
                                       f"{len(direct_text)} caractères (PDF natif)",
                }

        # Le modèle : sa CLÉ de catalogue (route F4b ⑤, 2026-10-07), tirée si « auto ».
        # « auto » : si le moteur tiré échoue sur cette page, le SUIVANT la lit (2026-12-04) ; un
        # moteur choisi par l'utilisateur échoue en le disant.
        from wama.common.utils.auto_model import is_auto, play_drawn_model, quality_intent_of

        # Aperçu « PENDANT » (brique COMMUNE preview_utils, servi par `?side=during`) :
        # le texte OCR se CONSTRUIT page à page dans l'inspecteur (olmocr/glm). Best-effort.
        from wama.common.utils.preview_utils import clear_partial, publish_partial_text

        def _partial(txt):
            publish_partial_text('reader', item.pk, txt)

        # La PORTE COMMUNE (2026-10-07) : la clé désigne le backend (contrat OCR), l'instance
        # reste chargée d'un fichier au suivant (olmOCR ~10 min — l'ancien singleton du reader),
        # et les réglages arrivent PAR LEUR NOM de schéma, le fichier par celui de son PORT. Un
        # `if/elif` par moteur vivait ici : un OCR installé demain — Ollama, un fournisseur — n'aurait
        # pas eu sa branche.
        from wama.common.backends.manager import backend_instance_for_key, run_contract
        from wama.reader.utils.model_config import OCR_SPEC
        # Le document arrive redressé par le CONTRAT OCR (`ocr_base._reads_upright`), et le
        # classifieur qu'il charge a été demandé à la route avec le moteur, plus haut
        # (`OCRBackend.OPTIONAL_MODELS`, 2026-11-10 : la glu faisait les deux, une jumelle aucun).
        # Le TYPE des pages, en « auto » seulement (2026-12-06) : il choisit le lecteur et part au
        # moteur comme indice de lecture ; un moteur choisi par l'utilisateur lit le mode déclaré.
        # Le type laissé à « auto » se tranche par le détecteur DÉCLARÉ au schéma (`detected_by`,
        # 2026-12-07 — il vivait ici, `_page_kind`) ; gardé pour le lancement, le tirage le relit.
        from wama.common.utils.auto_model import launch_family
        drawn = not item.backend or is_auto(item.backend)
        kind = launch_family('reader', item, ctx) if drawn else ''

        def _play(key):
            ctx.progress(5, f"Backend : {key}")
            # Tiré après le tri des pages, un lecteur distant quitte la carte ; un local y revient.
            ctx.place_model('backend', key)
            ctx.ensure_model(key)          # absent : la route l'installe, la tâche attend
            # Sous le contrat de l'OCR, quel que soit le modèle (2026-12-18) : un modèle de
            # conversation qui VOIT est proposé au premier lecteur (`models.MODALITY_TASKS`) et LIT
            # quand on l'en charge — la porte de la seconde lecture, plus bas.
            engine = backend_instance_for_key(key, user=item.user, task=OCR_SPEC['task'])
            return key, engine, run_contract(
                engine, work_file=item.input_file.path, mode=kind or item.mode,
                language=item.language, progress_callback=ctx.progress, on_partial=_partial,
                orientation_model=_orientation_model(item, ctx, brought_by_contract=True))

        def _draw(failed):
            kept = '' if failed else ctx.setting_model('backend')     # retenu avant un changement de file
            key = kept if kept and not is_auto(kept) else _select_best_backend(item, failed, ctx)
            ctx.console(f"[Reader] Backend auto-sélectionné : {key} "
                        f"(curseur qualité {quality_intent_of(item, 'reader')}/100"
                        + (f", pages « {kind} »" if kind else '') + ")")
            return key

        if drawn:
            backend, engine, raw_text = play_drawn_model(_draw, _play, console=ctx.console)
        else:
            backend, engine, raw_text = _play(item.backend)

        result_text = _extract_natural_text(raw_text)
        # Ce que la lecture a à dire se DIT sur la card : coupée au premier passage (2026-10-29),
        # incomplète, ou faite sur une image trop petite (2026-12-04).
        from wama.common.backends.ocr_base import reading_notices
        notices = reading_notices(engine)

        # La mise en forme Markdown est le process `format` (2026-10-13) : ici, le texte LU.
        clear_partial('reader', item.pk)   # la face SORTIE prend le relais
        ctx.progress(100, "Terminé")
        return {
            'fields': {'result_text': result_text, 'raw_result': raw_text,
                       'used_backend': backend},
            'models': [backend],     # le modèle qui a TRIÉ les pages n'a pas produit le texte
            'eta': reader_eta_key_size(item, backend=backend),
            'output_fingerprint': _fingerprint(raw_text),
            'notices': notices,
            'label': item.filename,
            'console_success': f"[Reader] ✓ {item.filename} — "
                               f"{len(result_text)} caractères extraits",
        }
    except WAITS:
        raise                              # une ATTENTE, pas une erreur : la card la dit
    except Exception as exc:
        _show_failure(item, exc)
        raise


def _show_failure(item, exc) -> None:
    """Le front affiche le message d'étape : y refléter l'erreur avant le flux FAILURE standard
    de la brique (statut, console ✗, notification) — les deux lectures, texte et partition."""
    try:
        from wama.common.utils.preview_utils import clear_partial
        clear_partial('reader', item.pk)
    except Exception:
        pass
    _set_progress(item, 0, f"Erreur : {exc}")


def _orientation_model(item, ctx, *, brought_by_contract: bool = False) -> str:
    """Le classifieur qui REDRESSE les pages de cette card : celui qu'elle désigne
    (`orientation_model`, tâche `page-orientation` — 2026-12-14, `ROUTE §10.6` 5.5), sinon le tirage
    commun, sinon celui du contrat OCR (`PAGE_ORIENTATION_KEY`) ; demandé à la route comme le moteur
    (2026-11-02). Un REFUS ne fait pas échouer la lecture — le redressement est un confort, l'image
    part alors telle quelle. Le contrat OCR le reçoit par son nom (`ORIENTATION_SETTING`) ; la
    lecture de partition, que la GLU redresse (`_upright_work_file`), aussi.
    `brought_by_contract` : un moteur d'OCR vient d'être demandé, son contrat amène déjà le
    classifieur par défaut (`OCRBackend.OPTIONAL_MODELS`) — seul un AUTRE se demande ici."""
    from wama.common.backends.ocr_base import ORIENTATION_SETTING, PAGE_ORIENTATION_KEY
    from wama.common.utils.auto_model import model_for_task
    from wama.common.utils.model_readiness import ModelInstallRefused
    from wama.reader.utils.model_config import PAGE_ORIENTATION_TASK
    key = model_for_task(PAGE_ORIENTATION_TASK, getattr(item, ORIENTATION_SETTING, None),
                         item=item, ctx=ctx, field=ORIENTATION_SETTING) or PAGE_ORIENTATION_KEY
    if brought_by_contract and key == PAGE_ORIENTATION_KEY:
        return key
    try:
        ctx.ensure_model(key)
    except ModelInstallRefused as exc:
        ctx.console(f"[Reader] Redressement des pages indisponible ({exc}) — lecture sans.")
    return key


#: La résolution à laquelle les pages d'un PDF de PARTITION sont redressées : celle d'un scan,
#: et celle à laquelle le moteur rend une page de PDF (copisteria, 300 ppp).
SCORE_PAGE_DPI = 300


def _upright_work_file(item, folder: str, *, level: bool = False, dpi: int = None,
                       model_key: str = None) -> str:
    """Le fichier que lit le moteur de PARTITION : la page redressée (EXIF, puis classifieur
    d'orientation de docTR), un PDF page par page, et — `level` — mise d'aplomb et découpée sur sa
    feuille. L'original reste intact ; la copie droite vit dans `folder`, le temps de la lecture
    (`ocr_base.upright_document`). La lecture du TEXTE n'en a plus besoin depuis le 2026-11-10 :
    le contrat OCR redresse avant tout moteur."""
    from wama.common.backends.ocr_base import (PDF_UPRIGHT_DPI, designated_orientation,
                                               upright_document)
    return upright_document(item.input_file.path, folder, level=level, dpi=dpi or PDF_UPRIGHT_DPI,
                            **designated_orientation(model_key))


def _score_page_texts(item, ctx, work_file: str, folder: str):
    """`(fichier, page_texts)` d'une page de partition : son TEXTE lu avec sa place par un OCR qui la
    rend (`ocr_process.positioned_ocr_backend`, le choix du process OCR commun), chaque ligne munie
    de son rôle (`score_page.text_roles`) — titre, compositeur, numéro de page, « x3 ».

    Une IMAGE se lit dans ses DEUX SENS et garde le meilleur (`score_page.text_quality`) : le
    classifieur d'orientation, appris sur du texte, retourne une partition droite (mesuré le
    2026-11-08, page 2 de « Nothing Else Matters ») ; c'est alors la page tournée qui part au moteur.
    Le titre est un confort : sans OCR installé, ou s'il échoue, la page se lit sans texte."""
    from wama.common.services.ocr_process import positioned_ocr_backend
    from wama.common.utils.model_readiness import ModelInstallRefused
    from wama.common.utils.score_page import half_turned, text_quality, text_roles
    try:
        key, engine = positioned_ocr_backend(item, ctx)
    except ModelInstallRefused as exc:
        ctx.console(f"[Reader] Texte de la partition non lu ({exc}).")
        return work_file, None
    if not key:
        ctx.console("[Reader] Aucun OCR ne rend la place du texte : la partition se lit sans titre.")
        return work_file, None
    try:
        pages = engine.read_lines(work_file)
        if not work_file.lower().endswith('.pdf') and pages:
            turned = half_turned(work_file, folder)
            turned_pages = engine.read_lines(turned)
            if turned_pages and text_quality(turned_pages[0]) > text_quality(pages[0]):
                ctx.console("[Reader] La page était à l'envers : elle se lit retournée.")
                work_file, pages = turned, turned_pages
    except Exception as exc:
        logger.warning("[Reader] texte de la partition #%s illisible : %s", item.pk, exc)
        ctx.console(f"[Reader] Texte de la partition non lu ({exc}).")
        return work_file, None
    return work_file, [text_roles(page) for page in pages]


def _order_lot_by_read_pages(item, fields: dict, ctx) -> None:
    """Les pages du lot de `item` rangées par le numéro de page LU (décision de Fabien,
    2026-11-08 : « réordonner seul ») — `batch_identity.order_by_read_pages`, la card qui vient
    d'être lue y entrant avec ce qu'elle vient de lire (`fields`, pas encore écrits). Un confort :
    un échec se dit à la console, la lecture reste réussie."""
    from wama.common.services.batch_identity import order_by_read_pages
    from wama.common.utils.batch_common import batch_of
    from wama.reader.models import ReadingItem
    try:
        lot = batch_of(item)
        if lot is None or getattr(lot, 'total', 0) < 2:
            return
        for name, value in fields.items():
            setattr(item, name, value)
        if order_by_read_pages(lot, ReadingItem, current=item):
            ctx.console("[Reader] Les pages du lot sont rangées par le numéro de page lu.")
    except Exception as exc:
        logger.warning("[Reader] lot de #%s non rangé : %s", item.pk, exc)
        ctx.console(f"[Reader] Pages du lot non rangées ({exc}).")


def _ingested_pages(inst, path, fname) -> list:
    """`derive` de l'ingest commun (`WAMA_INGEST`) : le document vient d'arriver — ses pages se comptent, comme au
    dépôt. 0 pour ce qui n'en a pas : le compte du fichier qu'il remplace ne vaut plus."""
    inst.page_count = (_count_pdf_pages(path) or 0) if fname.lower().endswith('.pdf') else 0
    return ['page_count']


def _ensure_page_count(item) -> None:
    """Le nombre de pages d'un PDF, compté une fois — l'ETA des deux lectures en dépend."""
    if item.page_count == 0 and item.input_file.name.lower().endswith('.pdf'):
        n = _count_pdf_pages(item.input_file.path)
        if n:
            item.page_count = n
            item.save(update_fields=['page_count'])


def _read_score(item, ctx):
    """Process `read_score` (2026-11-08) : la page — une partition IMPRIMÉE — lue par un modèle de
    la tâche `image-to-score` (`score_model`, sinon le tirage commun), par la PORTE COMMUNE (clé →
    backend, contrat `ScoreReadingBackend`). Deux sorties de la card : le MusicXML du moteur, tel
    quel, et l'ABC qu'en fait la brique commune (`musicxml_score`) — la notation que la page
    « Éditer la partition » et le composer lisent. Une image — ou chaque page d'un PDF, depuis le
    2026-11-10 — est redressée et mise d'aplomb avant le moteur, son classifieur demandé à la
    route, comme pour le texte (`_upright_work_file`)."""
    from wama.common.backends.manager import backend_instance_for_key, run_contract
    from wama.common.utils.auto_model import model_for_task
    from wama.common.utils.model_keys import model_id
    from wama.common.utils.musicxml_score import (apply_repeat_counts, drum_instruments,
                                                  musicxml_to_abc, work_title)
    from wama.common.utils.score_page import page_identity
    from wama.common.utils.work_dir import work_dir
    from wama.reader.models import SCORE_TITLE_MAX
    from wama.reader.utils.model_config import SCORE_READING_TASK

    ctx.console(f"[Reader] Partition : {item.filename}")
    ctx.progress(2, "Démarrage…")
    try:
        _ensure_page_count(item)
        key = model_for_task(SCORE_READING_TASK, item.score_model, item=item, ctx=ctx,
                             field='score_model')
        if not key:
            raise RuntimeError("Aucun modèle de lecture de partition n'est installé "
                               "(tâche « image-to-score »).")
        ctx.console(f"[Reader] Modèle de partition : {key}")
        ctx.ensure_model(key)              # absent : la route l'installe, la tâche attend
        engine = backend_instance_for_key(key, user=item.user)
        with work_dir('reader_score') as travail:
            orientation = _orientation_model(item, ctx)
            # Chaque page — une PHOTO, ou chaque page d'un PDF depuis le 2026-11-10 — redressée,
            # mise d'aplomb (quelques degrés suffisent à tout perdre) et recadrée sur sa feuille :
            # le moteur ne redresse rien (`score_page`, 2026-11-08 ; `ocr_base.upright_document`).
            work_file = _upright_work_file(item, str(travail), level=True, dpi=SCORE_PAGE_DPI,
                                           model_key=orientation)
            work_file, page_texts = _score_page_texts(item, ctx, work_file, str(travail))
            musicxml = run_contract(engine, model_id=model_id(key), work_file=work_file,
                                    output_dir=str(travail), progress_callback=ctx.progress,
                                    page_texts=page_texts)
        musicxml = apply_repeat_counts(musicxml)
        # Les instruments que la LÉGENDE de la page nomme (« Drum Key », 2026-11-09).
        instruments = drum_instruments(musicxml)
        if instruments:
            ctx.console(f"[Reader] Légende de batterie lue : {', '.join(instruments)}.")
        # Le TITRE et le numéro de page LUS (2026-11-08) : ils nomment la card et son lot
        # (`batch_identity`, spec `content_title`) ; sans titre lu, le nom du fichier.
        identities = [page_identity(page) for page in page_texts or []]
        read_title = next((i['title'] for i in identities if i['title']), '') or work_title(musicxml)
        page_number = next((i['page_number'] for i in identities if i['page_number']), None)
        abc = musicxml_to_abc(musicxml, title=read_title or os.path.splitext(item.filename)[0])
        xml_rel, xml_abs = ctx.output_place('.musicxml', nature='score', model=model_id(key))
        with open(xml_abs, 'w', encoding='utf-8') as handle:
            handle.write(musicxml)
        abc_rel, abc_abs = ctx.output_place('.abc', nature='score', model=model_id(key))
        with open(abc_abs, 'w', encoding='utf-8') as handle:
            handle.write(abc)
    except WAITS:
        raise                              # une ATTENTE, pas une erreur : la card la dit
    except Exception as exc:
        _show_failure(item, exc)
        raise
    name = os.path.basename(abc_rel)
    fields = {'score_file': abc_rel, 'score_musicxml': xml_rel, 'used_backend': key,
              'score_title': read_title[:SCORE_TITLE_MAX], 'score_page': page_number}
    _order_lot_by_read_pages(item, fields, ctx)
    ctx.progress(100, "Terminé")
    return {
        'fields': fields,
        'output_ref': abc_rel,
        'models': [key],
        'eta': reader_eta_key_size(item, backend=key),
        'label': name,
        'console_success': f"[Reader] ✓ Partition : {name}",
    }


def _fingerprint(text) -> str:
    """Empreinte d'une sortie qui n'est pas un fichier — ce qui périme l'aval quand elle change."""
    from wama.common.services.revisions import text_fingerprint
    return text_fingerprint(text or '')


def _llm(item, ctx=None, auto=None):
    """`(nom, fournisseur)` du modèle de langage de la card (`llm_model`) — la lecture COMMUNE
    (`llm_utils.card_llm_choice`) : la clé du lancement dans un process, un distant déclaré à la route
    de la tâche, l'appel passé par le compte de la card (`user=item.user`)."""
    from wama.common.utils.llm_utils import card_llm_choice
    _key, model, provider = card_llm_choice(item, app_id='reader', ctx=ctx, auto=auto,
                                            owner='le Reader')
    return model, provider


# ── ETA par process (`ProcessSpec.eta`) — `read` garde sa clé par moteur (son historique appris) ;
# les deux process LLM sont estimés appris seulement. Aucune ne dit si le modèle est chargé : le
# gouverneur le sait (`eta_estimator.pays_load`) — `read` le supposait chargé (2026-10-27).

def read_eta(item):
    return reader_eta_key_size(item)


def read_score_eta(item):
    """L'ETA de la lecture de partition — par page, sous la clé du modèle employé (sinon celle de
    la card), comme la lecture du texte."""
    return reader_eta_key_size(item, backend=item.used_backend or item.score_model)


def format_eta(item):
    return 'reader:format', max(int(item.page_count or 0), 1), 'page', None, 0.0


def second_read_eta(item):
    """Par page, sous la clé du second modèle demandé (« auto » est sa propre famille)."""
    from wama.common.utils.model_keys import model_id
    return (f"reader:second:{model_id(item.second_model or 'auto')}",
            max(int(item.page_count or 0), 1), 'page')


def analyze_eta(item):
    return 'reader:analyze', 1.0, 'item', None, 0.0


def _format(item, ctx):
    """Process `format` (optionnel, coché par défaut) : le texte lu remis en Markdown. Le texte
    NATIF d'un PDF reste tel quel (il ne l'a jamais été). Lit le texte LU (`raw_result`), jamais
    une mise en forme d'avant : la rejouer ne reformate pas un texte déjà reformaté."""
    if item.used_backend == 'fitz_direct':
        return {'label': 'texte natif, gardé tel quel'}
    text = _extract_natural_text(item.raw_result or '')
    if not (text or '').strip():
        return {'label': 'rien à mettre en forme'}
    if _renders_structure(item.used_backend):
        # Le moteur a rendu la mise en page qu'il VOIT ; un modèle qui ne voit que le texte ne peut
        # que l'abîmer (2026-12-04 : les mots RATURÉS d'une note devenus du **gras**).
        return {'fields': {'result_text': text}, 'label': 'mise en page du moteur, gardée',
                'output_fingerprint': _fingerprint(text)}
    from wama.common.utils.llm_utils import llm_catalog_key
    model, provider = _llm(item, ctx)
    ctx.progress(10, "Mise en forme…")
    ctx.console(f"[Reader] Mise en forme via LLM{f' — modèle : {model}' if model else ''}…")
    result = _format_as_markdown(text, item.language, model=model, provider=provider,
                                 sampling=sampling_of(item, 'llm_'), user=item.user)
    return {'fields': {'result_text': result}, 'label': 'Markdown',
            'models': [key for key in [llm_catalog_key(model, provider)] if key],
            'output_fingerprint': _fingerprint(result), 'eta': format_eta(item)[:3]}


def _renders_structure(key: str) -> bool:
    """Le moteur `key` rend-il lui-même la mise en page (`OCRBackend.renders_structure`) ?"""
    from wama.common.backends.manager import backend_for_key
    try:
        return bool(backend_for_key(key).renders_structure(key))
    except Exception:
        return False


#: Au-delà de cette part de mots différents, deux lectures ne parlent plus du même texte : l'une a
#: dérivé, et ses « désaccords » seraient la page entière à relire.
MAX_READINGS_GAP = 0.85


def _draw_second_reader(item, failed=(), family: str = '') -> str:
    """La clé du second lecteur sous « auto » : un AUTRE OCR, sinon un modèle de langage qui voit —
    jamais le premier lecteur (`model_config.SECOND_READER_SPEC` dit pourquoi). Les distants que son
    select ouvre et que le profil laisse au tirage automatique y entrent (2026-12-05) — et le même
    modèle servi ailleurs en sort (`same_model_keys` : LightOnOCR chez Ollama, puis chez Albert).
    `family` (relecture du 2026-12-07) : le type des pages, le même que celui du premier tirage.
    Sans distant ouvert au tirage automatique, ceux que le profil « cloud si WAMA est saturé » ouvre
    quand le lecteur local tiré l'est (`saturation_keys`, 2026-12-14 — la bascule commune,
    `auto_model.relieved_by_cloud`)."""
    from wama.common.utils.auto_model import AUTO, resolve_model_choice, same_model_keys
    from wama.reader.utils.model_config import OCR_SPEC, VISION_SPEC
    first = same_model_keys(item.used_backend)
    for spec in (OCR_SPEC, VISION_SPEC):
        # Le select NOMMÉ (`field`) : ses distants — et ceux que « cloud si saturé » ouvre — se lisent
        # à la brique, comme pour le premier lecteur (revérification du 2026-12-15 : ils étaient
        # recalculés ici) ; le curseur aussi, par la même cascade (`quality_intent_of`, `app_id`).
        key = resolve_model_choice(AUTO, app_id='reader', field='second_model', spec=spec,
                                   fallback='', item=item, downloaded_only=True,
                                   exclude=[*first, *failed],
                                   **({'benchmark_family': family} if family else {}))
        if key:
            return key
    return ''


def second_read_models(item, ctx) -> list:
    """Le second lecteur de CE lancement (`ProcessSpec.launch_models`) : celui que la card désigne, ou le
    tirage « auto » (`_draw_second_reader`), fait UNE fois et retenu — le squelette choisit la file sur
    lui, l'étape le joue. Un PDF au texte natif n'a rien à relire : aucun modèle."""
    from wama.common.utils.auto_model import is_auto, launch_family
    if item.used_backend == 'fitz_direct':
        return []
    key = ctx.setting_model('second_model')
    if is_auto(key):
        key = _draw_second_reader(item, family=launch_family('reader', item, ctx, detect=False))
        ctx.replace_setting_model('second_model', key)
    return [key]


#: Ce que le juge des deux lectures sait de la source (`text_proposals.judged`) — les mots du Reader.
JUDGED_SOURCE = 'page (souvent manuscrite, parfois des notes abrégées)'


def _judged(item, first, found, ctx, reader_key=''):
    """Les désaccords des deux lectures triés par le modèle de langage de la card — la brique
    commune `text_proposals.judged` (2026-12-05, piste C de Fabien ; mesure `WAMA_QUALITE §0`)."""
    from wama.common.services import text_proposals
    if found:
        ctx.progress(95, "Le modèle de langage trie les désaccords")
    model, provider = _llm(item, ctx)
    return text_proposals.judged(item, first, found, model=model, provider=provider,
                                 sampling=sampling_of(item, 'llm_'), reader_key=reader_key,
                                 source=JUDGED_SOURCE)


def _second_read(item, ctx):
    """Process `second_read` (optionnel) : la page relue par un AUTRE modèle, sans lui montrer la
    première lecture (il la garderait : réviser un texte ne corrige rien, mesuré le 2026-12-04) ; les
    désaccords deviennent des propositions sur le texte de la card, qui n'est pas touché."""
    from wama.common.backends.manager import backend_instance_for_key, run_contract
    from wama.common.backends.ocr_base import reading_notices
    from wama.common.services import text_proposals
    from wama.common.services.text_metrics import word_error_rate
    from wama.common.utils.auto_model import is_auto, play_drawn_model
    if item.used_backend == 'fitz_direct':
        text_proposals.replace(item, 'second_reading', [])
        return {'fields': {'second_text': ''}, 'label': 'texte natif, rien à relire'}
    first = item.result_text or ''
    if not first.strip():
        return {'label': 'rien à comparer'}
    # Le type des pages : déclaré par l'élément, ou trouvé par la lecture de CE lancement
    # (`launch_family` le garde) — jamais redemandé ici, un process joué seul relit le mode déclaré.
    from wama.common.utils.auto_model import launch_family
    kind = launch_family('reader', item, ctx, detect=False)

    def _play(key):
        ctx.progress(5, f"Second lecteur : {key}")
        ctx.place_model('second_model', key)
        ctx.ensure_model(key)
        engine = backend_instance_for_key(key, user=item.user, task='ocr')
        return key, engine, run_contract(
            engine, work_file=item.input_file.path, mode=kind or item.mode, language=item.language,
            progress_callback=ctx.progress,
            orientation_model=_orientation_model(item, ctx, brought_by_contract=True))

    if not item.second_model or is_auto(item.second_model):
        key, engine, raw = play_drawn_model(lambda failed: (_draw_second_reader(item, failed, kind)
                                                            if failed else second_read_models(item, ctx)[0]),
                                            _play, console=ctx.console)
    else:
        key, engine, raw = _play(item.second_model)
    second = _extract_natural_text(raw)
    notices = reading_notices(engine)
    gap = word_error_rate(first, second).rate
    if gap is not None and gap > MAX_READINGS_GAP:
        found = []
        notices = [*notices, {
            'key': 'readings_apart', 'label': 'Lectures sans rapport', 'icon': 'fa-not-equal',
            'title': f"La seconde lecture diffère de la première sur {round(100 * min(gap, 1))} % des "
                     "mots : l'une des deux n'a pas lu la page. Aucune proposition n'en est tirée — "
                     "comparer les deux textes dans l'aperçu, ou choisir un autre modèle."}]
    else:
        found = text_proposals.changes(first, second, reason='Lu autrement par le second modèle')
    found, judged, judge_notice = _judged(item, first, found, ctx, reader_key=key)
    notices = [*notices, *judge_notice]
    kept = text_proposals.replace(item, 'second_reading', found, model_key=key)
    return {'fields': {'second_text': second}, 'models': [key], 'notices': notices,
            'label': f"{kept} passage(s) lu(s) autrement" + judged,
            'output_fingerprint': _fingerprint(second), 'eta': second_read_eta(item),
            'console_success': f"[Reader] ✓ Seconde lecture : {item.filename} — "
                               f"{kept} passage(s) à trancher dans « Corriger le texte »"}


def _analyze(item, ctx):
    """Process `analyze` (optionnel) : résumé, points clés et actions du texte — mis en forme
    s'il l'a été."""
    if not (item.result_text or '').strip():
        return {'label': 'rien à analyser'}
    from wama.common.utils.llm_utils import generate_structured_summary, llm_catalog_key
    model, provider = _llm(item, ctx)
    ctx.console(f"[Reader] Analyse LLM : {item.filename}{f' — modèle : {model}' if model else ''}…")
    data = generate_structured_summary(item.result_text, content_hint='description',
                                       language='fr', model=model, provider=provider,
                                       user=item.user, **sampling_of(item, 'llm_'))
    lines = [data['summary']]
    if data['key_points']:
        lines.append('\nPoints clés :')
        lines.extend(f'• {p}' for p in data['key_points'])
    if data['action_items']:
        lines.append('\nActions :')
        lines.extend(f'• {a}' for a in data['action_items'])
    analysis = '\n'.join(lines)
    return {'fields': {'analysis': analysis}, 'label': 'analyse',
            'models': [key for key in [llm_catalog_key(model, provider)] if key],
            'output_fingerprint': _fingerprint(analysis), 'eta': analyze_eta(item)[:3]}


#: La glu de chaque process du pipeline (`function_specs.PIPELINE`).
PROCESSES = {'read': _read, 'format': _format, 'second_read': _second_read, 'analyze': _analyze,
             'read_score': _read_score}


@shared_task(bind=True, name='wama.reader.tasks.analyze_document_task')
def analyze_document_task(self, item_id: int):
    """L'analyse « à la demande » d'avant le pipeline (2026-10-13) — gardée pour un message encore
    en vol (nom de tâche = jumeau par chaîne) : elle active l'interrupteur et joue le seul process
    `analyze`. La route `analyze/` passe désormais par le ▶ de ce process (`views.analyze`)."""
    close_old_connections()
    from wama.common.utils.task_skeleton import run_item_task
    from .function_specs import PIPELINE
    from .models import ReadingItem
    ReadingItem.objects.filter(pk=item_id).update(generate_analysis=True)
    run_item_task(self, app_id='reader', model=ReadingItem, item_id=item_id,
                  pipeline=PIPELINE, processes=PROCESSES, notify_label='Reader',
                  progress_fn=_set_progress, only='analyze')
