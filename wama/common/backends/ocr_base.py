"""
Contrat des moteurs d'OCR — spécialisation de `BaseModelBackend` (2026-10-07).

POURQUOI UN CONTRAT. olmOCR, docTR et GLM-OCR avaient déjà la MÊME signature (`run(file_path,
mode, language, progress_cb, on_partial)`) sans qu'elle soit déclarée nulle part : rien ne la
disait au rôle `backend` qui écrit un nouveau moteur, et la résolution ne pouvait pas borner un
moteur partagé à sa tâche. Déclaré ici et dans `backend_inventory.TASK_CONTRACTS`, il sert trois
lecteurs, une seule table :
  • la RÉSOLUTION — un backend OCR sous un moteur qui sert plusieurs tâches (Ollama héberge le chat
    ET `glm-ocr`) n'y exécute que l'OCR ;
  • le rôle `backend` — la méthode à écrire pour un moteur OCR nouveau, lue par AST ;
  • la porte commune `manager.run_contract` — elle passe à `run` les valeurs de l'élément PAR
    LEUR NOM : les arguments portent les noms des paramètres du schéma (`mode`, `language`).

LES NOMS SUIVENT LES CONVENTIONS EXISTANTES (alignés le 2026-10-09, la veille ils étaient propres
au reader) : le fichier arrive sous le nom de son PORT (`work_file`, celui que les modèles d'OCR
déclarent en `inputs_required`) — la règle « un port arrive dans l'argument du MÊME NOM » de
l'outil `add_to_<app>` (`generic_runner.port_arguments`) ; la progression sous `progress_callback`,
le nom de tous les autres contrats et des routes par nature.

Ce que le contrat NE fait pas : choisir le modèle. La clé de catalogue choisie arrive par
`catalogue_key` (contrat commun) ; un moteur qui sert plusieurs modèles la lit.

Ce que le contrat FAIT avant tout moteur (2026-11-10) : le document lui arrive REDRESSÉ
(`upright_document`) — `__init_subclass__` enveloppe le `run` de chaque moteur, présent et à
venir, comme `BaseModelBackend` enveloppe `load`/`process`. Le redressement vivait dans la glu du
Reader : une jumelle générée, qui appelle le moteur par `run_contract` sans cette glu, lisait ses
photos couchées.
"""
import functools
import logging
import re
import zlib
from pathlib import Path
from abc import abstractmethod
from typing import Callable, Optional

from wama.common.backends.base import BaseModelBackend

logger = logging.getLogger(__name__)

#: Une sortie plus compressible que cela est une BOUCLE, pas un texte : le modèle répète le même
#: passage jusqu'au plafond de jetons. Même mesure que Whisper (`compression_ratio_threshold`),
#: seuil plus haut car une page d'OCR est longue : un texte réel se compresse d'un facteur 2 à 4.
DEGENERATE_COMPRESSION_RATIO = 8.0
#: En deçà, une page est trop courte pour qu'une répétition se distingue d'un texte bref.
DEGENERATE_MIN_CHARS = 1000


def is_degenerate_output(text: str) -> bool:
    """Le texte rendu par un moteur d'OCR VLM est-il une boucle de répétition ?

    Mesuré le 2026-10-12 (card reader #1335, note manuscrite de 1848×4000) : GLM-OCR rend soit
    une erreur d'Ollama (« token repeat limit reached »), soit — échantillonné, ou par bandes —
    12 535 caractères du MÊME paragraphe, ou une colonne de « 20 ». Rangé tel quel, c'est un
    SUCCÈS rempli de bruit que l'assistant aurait servi comme le texte du document."""
    if not text or len(text) < DEGENERATE_MIN_CHARS:
        return False
    raw = text.encode('utf-8')
    return len(raw) / len(zlib.compress(raw)) > DEGENERATE_COMPRESSION_RATIO


#: En deçà de cette confiance, le classifieur d'orientation n'est pas suivi : l'image part telle
#: quelle. Mesuré sur la card #1335 et ses trois rotations : 0,89 à 0,98.
ORIENTATION_MIN_CONFIDENCE = 0.6

#: Les poids de docTR sont publiés en versions GitHub de son dépôt (le serveur de Mindee y redirige).
DOCTR_RELEASES = 'mindee/doctr'


def doctr_folder() -> Path:
    """`MODEL_PATHS['ocr']['doctr']` — la valeur de `DOCTR_CACHE_DIR` que pose `settings.py` ;
    docTR range ses poids sous `<DOCTR_CACHE_DIR>/models`."""
    from django.conf import settings
    return Path(settings.MODEL_PATHS['ocr']['doctr'])


def doctr_release_file(tag: str, name: str, size: int, sha256: str) -> dict:
    """Un poids de docTR : l'asset `name` de la version `tag`, rangé là où la librairie le cherche."""
    return {'path': f'models/{name}', 'size': size, 'sha256': sha256,
            'origin': {'source': 'github', 'release': f'{DOCTR_RELEASES}:{tag}', 'file': name}}


#: Le classifieur d'orientation de PAGE — une ligne du catalogue à lui (`page-orientation`,
#: `model_registry._discover_page_orientation_models`) : il sert TOUS les moteurs d'OCR, docTR
#: absent compris (GLM-OCR redresse aussi les pages d'un PDF). Clé de la version GitHub qui le
#: publie (forme de YOLOPv2). Taille MESURÉE le 2026-11-02 = l'asset ; empreinte conforme au nom.
PAGE_ORIENTATION_KEY = f'github:{DOCTR_RELEASES}:v0.8.1'
#: La TÂCHE du redressement (`ModelTask.PAGE_ORIENTATION`, contrat `page_orientation_base`) : une
#: card qui la désigne (`orientation_model`, `ROUTE §10.6` 5.5) tire parmi ses modèles — un menu
#: s'il y en a plusieurs, son nom sinon ; `PAGE_ORIENTATION_KEY` reste celui du contrat par défaut.
PAGE_ORIENTATION_TASK = 'page-orientation'
#: Le NOM sous lequel une card passe ce modèle au contrat (`run_contract`, par le nom du schéma).
ORIENTATION_SETTING = 'orientation_model'
PAGE_ORIENTATION_FILES = [
    doctr_release_file('v0.8.1', 'mobilenet_v3_small_page_orientation-8e60325c.pt', 6233146,
                       '8e60325c099cf70ba4203923d8ec15546b11d33f0f18fdd9d526040d60337674'),
]


def page_orientation_installed() -> bool:
    from wama.model_manager.services.model_installer import declared_files_present
    return declared_files_present(doctr_folder(), PAGE_ORIENTATION_FILES)


def _orientation_backend(model_key: str = None):
    """Le backend du classifieur d'orientation de PAGE (`model_key`, celui que la card désigne ;
    `PAGE_ORIENTATION_KEY` par défaut — contrat `page-orientation`), chargé — par la porte commune
    (`backend_instance_for_key`, puis `load`, idempotent ; gardé chargé par le cache commun). Ses
    poids sont DÉCLARÉS (`PAGE_ORIENTATION_FILES`) et installés par la route — demandé avec tout
    moteur d'OCR, que le contrat le déclare (`OCRBackend.OPTIONAL_MODELS`). None s'il n'est pas
    installé ou s'il ne se charge pas : le redressement est un confort, et la librairie ne doit pas
    le télécharger d'elle-même.
    Jusqu'au 2026-11-07 ce module le chargeait lui-même (`page_orientation_predictor`)."""
    key = model_key or PAGE_ORIENTATION_KEY
    if key == PAGE_ORIENTATION_KEY and not page_orientation_installed():
        logger.warning("[OCR] classifieur d'orientation non installé (%s, ligne « %s ») — "
                       "images non redressées", doctr_folder(), PAGE_ORIENTATION_KEY)
        return None              # rien de retenu : installé plus tard, il servira
    try:
        from wama.common.backends.manager import backend_instance_for_key
        backend = backend_instance_for_key(key)
        backend.load(key)
        return backend
    except Exception:
        logger.warning("[OCR] classifieur d'orientation indisponible — images non redressées",
                       exc_info=True)
        return None


def upright_image(image_path: str, dest_dir: str, model_key: str = None) -> str:
    """Le chemin d'une image DROITE : l'étiquette EXIF d'orientation appliquée, puis la rotation
    (0/90/180/270°) que prédit le classifieur de docTR. L'original n'est jamais modifié ; une
    copie redressée est écrite dans `dest_dir` (dossier de travail de l'appelant). Image déjà
    droite, prédiction incertaine ou classifieur absent : le chemin d'origine revient.

    POURQUOI AVANT TOUT MOTEUR (2026-10-12, card reader #1335) : une note photographiée de côté,
    sans étiquette EXIF. GLM-OCR n'y lisait rien et bouclait jusqu'au plafond de jetons ; la même
    image redressée de 90° était lue juste. La rotation est une propriété de la PHOTO, pas du
    moteur : un seul redressement sert glm-ocr, olmOCR et docTR."""
    from pathlib import Path

    try:
        import numpy as np
        from PIL import Image, ImageOps

        with Image.open(image_path) as source:
            exif_rotated = (source.getexif().get(0x0112) or 1) != 1   # 0x0112 = Orientation
            image = ImageOps.exif_transpose(source).convert('RGB')
        angle = 0
        orientation = _orientation_backend(model_key)
        if orientation is not None:
            predicted, confidence = orientation.page_orientation(image=np.array(image))
            if confidence >= ORIENTATION_MIN_CONFIDENCE:
                angle = predicted
        if not angle and not exif_rotated:
            return image_path
        if angle:
            # Le classifieur rend l'angle dont la page est TOURNÉE : la rotation de même angle la
            # redresse (vérifié sur les quatre rotations de la card #1335).
            image = image.rotate(angle, expand=True)
            logger.info(f"[OCR] image redressée de {angle}° : {Path(image_path).name}")
        upright = Path(dest_dir) / f"upright_{Path(image_path).stem}.jpg"
        image.save(upright, format='JPEG', quality=95)
        return str(upright)
    except Exception:
        logger.warning(f"[OCR] redressement impossible, image telle quelle : {image_path}",
                       exc_info=True)
        return image_path


#: La résolution à laquelle les pages d'un PDF sont redressées — celle à laquelle GLM-OCR les lit
#: (`glm_ocr_backend.run`, 200 ppp) ; une partition passe la sienne.
PDF_UPRIGHT_DPI = 200


def designated_orientation(model_key: str = None) -> dict:
    """L'argument `model_key` d'un redressement, quand un classifieur est DÉSIGNÉ — `{}` pour celui
    du contrat (`PAGE_ORIENTATION_KEY`) ou aucun : sous « auto », rien ne voyage, et l'appel reste
    celui d'avant le 2026-12-14 (`upright_document(path, dest)`), que tiennent aussi les jumelles."""
    return {'model_key': model_key} if model_key and model_key != PAGE_ORIENTATION_KEY else {}


def _upright_page(path: str, dest_dir: str, level: bool, model_key: str = None) -> str:
    path = upright_image(path, dest_dir, **designated_orientation(model_key))
    if level:
        from wama.common.utils.score_page import level_page
        path = level_page(path, dest_dir)
    return path


def upright_document(path: str, dest_dir: str, *, level: bool = False,
                     dpi: int = PDF_UPRIGHT_DPI, model_key: str = None) -> str:
    """Le document `path` prêt pour un moteur : une IMAGE redressée (`upright_image`) — et, avec
    `level`, mise d'aplomb et découpée sur sa feuille (`score_page.level_page`, une partition) ;
    un PDF PAGE PAR PAGE de même (`pdf_pages.pdf_page_images` à `dpi`), ses pages réassemblées
    (`pdf_pages.pages_to_pdf`, à la même résolution : le moteur qui le rend à `dpi` retrouve ses
    pixels). Un PDF dont aucune page n'a bougé revient tel quel (rien n'est rastérisé pour rien).

    POURQUOI (2026-11-10, question de Fabien : « on ne gère la remise d'aplomb que des
    images ? ») : la règle est « un seul redressement sert tous les moteurs » (`upright_image`),
    mais un PDF partait tel quel — GLM-OCR seul en redressait les pages, olmOCR, docTR et la
    lecture de partition non ; et la mise d'aplomb ne voyait que les images.

    Appelé par le contrat OCR avant tout `run` (`_reads_upright`), et par la lecture de partition
    du Reader avec `level` (son moteur n'est pas un OCR). `model_key` : le classifieur que la card
    désigne (`orientation_model`), celui du contrat sinon."""
    from wama.common.utils.pdf_pages import pages_to_pdf, pdf_page_images
    source = Path(path)
    if source.suffix.lower() != '.pdf':
        return _upright_page(path, dest_dir, level, model_key)
    pages = pdf_page_images(path, dest_dir, dpi=dpi, prefix=f'{source.stem}_page')
    if not pages:
        return path
    fixed = [_upright_page(page, dest_dir, level, model_key) for page in pages]
    if fixed == pages:
        return path
    target = Path(dest_dir) / f'{source.stem}_upright.pdf'
    logger.info("[OCR] %s : %d page(s) redressée(s) ou mise(s) d'aplomb", source.name,
                sum(a != b for a, b in zip(fixed, pages)))
    return pages_to_pdf(fixed, str(target), dpi=dpi)


#: Lignes non vides consécutives dont le RETOUR, à l'identique, marque le début de la recopie.
LOOP_WINDOW_LINES = 4


def trim_repetition(text: str) -> tuple[str, bool]:
    """Coupe une sortie d'OCR au PREMIER RETOUR d'une suite de `LOOP_WINDOW_LINES` lignes non
    vides déjà lue. Rend `(texte, coupé ?)`. À n'appeler que sur une sortie déjà reconnue comme
    boucle (`is_degenerate_output`) : un vrai document peut répéter quatre lignes.

    Mesuré le 2026-10-12 (card #1335, image redressée) : GLM-OCR lit la note JUSTE une fois —
    « Personnalisation du pipeline par utilisation. Chaque utilisateur peut personnaliser / créer
    son propre pipeline… » — puis, faute de s'arrêter, la recopie jusqu'au plafond de jetons, en
    intercalant des en-têtes qui varient d'une copie à l'autre : une période EXACTE ne s'y voit
    que tard (deux copies et demie gardées, mesuré). Le premier passage est la lecture ; la suite
    n'ajoute rien. Lignes comparées sans les espaces de bord.
    ⚠ Corrigé le 2026-10-28 (question de Fabien, card #1485) : « I24 Rotation » n'est PAS un
    en-tête inventé — c'est le titre manuscrit « I24Motion », MAL LU, de la première ligne de la
    note, à côté de « WAMA ». Seule la balise « ```markdown » est inventée
    (`unwrap_format_fences`), et le modèle rend cette première ligne APRÈS le corps du texte."""
    lines = (text or '').splitlines()
    filled = [(index, line.strip()) for index, line in enumerate(lines) if line.strip()]
    seen = set()
    for position in range(len(filled) - LOOP_WINDOW_LINES + 1):
        window = tuple(t for _, t in filled[position:position + LOOP_WINDOW_LINES])
        if window in seen:
            return '\n'.join(lines[:filled[position][0]]).rstrip(), True
        seen.add(window)
    return text, False


def loop_cut_notice(pages) -> dict:
    """La REMARQUE d'une lecture coupée au premier passage (`trim_repetition`), telle qu'une glu la
    rend au squelette (`notices`) et que la card la montre en pastille près du nombre de mots
    (2026-10-29, décision de Fabien). La coupe peut se tromper dans les deux sens — un premier
    passage incomplet, une vraie répétition prise pour une boucle — : sans elle, rien ne dit de
    vérifier. `pages` : numéros de page (à partir de 1)."""
    pages = sorted({int(p) for p in pages or ()})
    where = (f" (page {pages[0]})" if len(pages) == 1
             else f" (pages {', '.join(map(str, pages))})" if pages else '')
    return {'key': 'ocr_loop_cut', 'label': 'Lecture coupée', 'icon': 'fa-scissors',
            'title': f"Le moteur répétait le même passage{where} : seule la première lecture est "
                     f"gardée. Si le texte semble incomplet, relancez avec un autre moteur."}


def length_cut_notice(pages) -> dict:
    """La REMARQUE d'une page que le modèle n'a pas finie : sa réponse a atteint la limite de longueur
    (2026-12-04). La suite de la page manque, et rien d'autre ne le dirait."""
    pages = sorted({int(p) for p in pages or ()})
    return {'key': 'ocr_length_cut', 'label': 'Lecture incomplète', 'icon': 'fa-scissors',
            'title': f"La réponse du moteur a atteint sa limite de longueur"
                     f" (page{'s' if len(pages) > 1 else ''} {', '.join(map(str, pages))}) : la fin "
                     f"de la page manque. Relancez avec un autre moteur."}


#: En deçà, une image de PAGE est une vignette : mesuré le 2026-12-04, deux photos de notes de
#: 4000×1848 arrivées en 355×768 — le moteur y lisait mal et bouclait, et rien ne le disait.
SMALL_PAGE_PIXELS = 600_000
#: Sous cette largeur ou cette hauteur, ce n'est pas une page mais une ligne découpée : rien à dire.
SMALL_PAGE_MIN_SIDE = 250


def small_image_size(path: str):
    """`(largeur, hauteur)` d'une image trop petite pour une page, None sinon (ou pour un PDF)."""
    if Path(path).suffix.lower() == '.pdf':
        return None
    try:
        from PIL import Image
        with Image.open(path) as image:
            width, height = image.size
    except Exception:
        return None
    small = width * height < SMALL_PAGE_PIXELS and min(width, height) >= SMALL_PAGE_MIN_SIDE
    return (width, height) if small else None


def small_image_notice(size) -> dict:
    return {'key': 'ocr_small_image', 'label': 'Image petite', 'icon': 'fa-compress',
            'title': f"Cette image ne fait que {size[0]}×{size[1]} pixels, sans doute une vignette : "
                     f"la lecture risque d'être mauvaise. Déposez la photo d'origine si vous l'avez."}


def reading_notices(engine) -> list:
    """TOUT ce que la dernière lecture d'un moteur a à dire sur la card — ce que sa glu rend au
    squelette (`notices`)."""
    cut, unfinished = (list(getattr(engine, name, None) or ())
                       for name in ('cut_pages', 'unfinished_pages'))
    small = getattr(engine, 'small_image', None)
    return ([loop_cut_notice(cut)] if cut else []) + (
        [length_cut_notice(unfinished)] if unfinished else []) + (
        [small_image_notice(small)] if small else [])


#: Un motif court répété jusqu'à la coupe, en FIN de sortie : ce sur quoi un modèle tourne quand il ne
#: sait pas s'arrêter (« ``` ``` ``` », « 20 20 20 »). Le texte d'avant est la lecture.
_STUCK_TAIL = re.compile(r'(\S{1,24}\s*?)(?:\s*\1){7,}\s*$')


def strip_stuck_tail(text: str) -> str:
    """La sortie sans le motif sur lequel le modèle est resté bloqué."""
    return _STUCK_TAIL.sub('', text or '').rstrip()


#: Une balise de bloc qui annonce du TEXTE (« ```markdown », « ```text ») : un modèle de vision
#: l'ajoute par habitude de format, aucune page ne la porte à l'encre. Un bloc de CODE annoncé
#: (« ```python ») est gardé — il peut rendre la structure d'une page imprimée.
_FORMAT_FENCE = re.compile(r'^\s*```\s*(markdown|md|text|plaintext|plain)\s*$', re.I)
_BARE_FENCE = re.compile(r'^\s*```\s*$')


def unwrap_format_fences(text: str) -> str:
    """Retire d'une lecture d'OCR les balises de format qu'un modèle de vision y glisse, en gardant
    ce qu'elles entourent : l'ouvrante « ```markdown » (ou `md`, `text`…) et la clôture nue qui lui
    répond, s'il y en a une — une boucle coupée (`trim_repetition`) la laisse souvent sans clôture.

    Card reader #1485 (2026-10-28, relevé par Fabien) : GLM-OCR a rendu la première ligne de la
    note (« I24Motion », lu « I24 Rotation », et « WAMA ») dans un bloc « ```markdown » ; la mise en
    forme l'a refermé, et la page de lecture montrait un bloc de code là où la feuille porte deux
    titres soulignés."""
    lines, kept, open_wrapper = (text or '').split('\n'), [], False
    for line in lines:
        if _FORMAT_FENCE.match(line):
            open_wrapper = True
            continue
        if open_wrapper and _BARE_FENCE.match(line):
            open_wrapper = False
            continue
        kept.append(line)
    return '\n'.join(kept).strip() if len(kept) != len(lines) else text


def page_scale(page: dict, width: float, height: float) -> tuple:
    """`(sx, sy)` : des coordonnées d'une page de `OCRBackend.read_lines` (dans SON unité, points ou
    pixels) à celles d'une page de `width` × `height` — la page d'un PDF qu'on réécrit
    (`document_text`), l'image qu'un moteur de partition lit (copisteria). Une page sans taille
    déclarée est prise à l'échelle 1."""
    return (width / float(page.get('width') or width), height / float(page.get('height') or height))


def _reads_upright(run):
    """Le `run` d'un moteur, qui reçoit son document REDRESSÉ (`upright_document`) : une copie dans
    un dossier de travail tenu le temps de la lecture, l'original intact. La SIGNATURE reste celle
    du moteur (`functools.wraps`) : `run_contract` y lit les valeurs qu'il accepte — plus
    `orientation_model` (2026-12-14), le classifieur que la card désigne, que le CONTRAT reçoit par
    le nom du schéma comme tout réglage (`ORIENTATION_SETTING`) et ne transmet pas au moteur."""
    import inspect

    @functools.wraps(run)
    def wrapper(self, work_file, *args, orientation_model=None, **kwargs):
        from wama.common.utils.work_dir import work_dir
        self.unfinished_pages, self.small_image = [], small_image_size(work_file)
        with work_dir('ocr_upright') as folder:
            upright = upright_document(work_file, str(folder),
                                       **designated_orientation(orientation_model))
            return run(self, upright, *args, **kwargs)

    signature = inspect.signature(run)
    params = list(signature.parameters.values())
    if ORIENTATION_SETTING not in signature.parameters:
        at = next((i for i, p in enumerate(params) if p.kind is p.VAR_KEYWORD), len(params))
        params.insert(at, inspect.Parameter(ORIENTATION_SETTING, inspect.Parameter.KEYWORD_ONLY,
                                            default=None))
    wrapper.__signature__ = signature.replace(parameters=params)
    return wrapper


class OCRBackend(BaseModelBackend):
    """Un moteur d'OCR : un document (PDF ou image) → son texte, lu DROIT."""

    #: Pages (à partir de 1) dont la lecture tournait en boucle et a été COUPÉE au premier passage
    #: lors du DERNIER `run` — remis à vide au début de chaque `run` d'un moteur qui coupe, lu par l'appelant après lui
    #: (`loop_cut_notice`). Un moteur qui ne coupe jamais n'a rien à faire.
    cut_pages: tuple = ()

    @classmethod
    def renders_structure(cls, key: str) -> bool:
        """Le modèle `key` rend-il la MISE EN PAGE (titres, tableaux, ratures) et pas le seul texte ?
        Sa lecture n'a alors pas à être remise en forme par un modèle qui ne voit pas la page."""
        return False

    #: Pages dont la réponse a atteint la limite de longueur : la fin manque (`length_cut_notice`).
    unfinished_pages: tuple = ()
    #: La taille de l'image lue quand c'est une vignette (`small_image_size`), posée par le contrat.
    small_image: Optional[tuple] = None

    #: Le classifieur que le redressement charge (`_orientation_backend`) : demandé à la route
    #: avec le moteur, quel que soit l'appelant (2026-11-10 — la glu du Reader le demandait seule).
    OPTIONAL_MODELS = (PAGE_ORIENTATION_KEY,)

    def __init_subclass__(cls, **kwargs):
        """Chaque moteur lit son document redressé (`_reads_upright`) — la rotation est une
        propriété de la PHOTO, pas du moteur. Seul le `run` que la classe DÉFINIT est enveloppé
        (le garde de `BaseModelBackend` : une sous-classe ne redresse pas deux fois).
        ⚠ `read_lines` ne l'est PAS : ses boîtes se rapportent à la page que l'appelant lui donne
        (il les reporte sur SON document — caviardage, partition lue dans ses deux sens)."""
        super().__init_subclass__(**kwargs)
        if 'run' in cls.__dict__:
            cls.run = _reads_upright(cls.__dict__['run'])

    @abstractmethod
    def run(
        self,
        work_file: str,
        mode: str = 'auto',
        language: str = '',
        progress_callback: Optional[Callable[[int, str], None]] = None,
        on_partial: Optional[Callable[[str], None]] = None,
    ) -> str:
        """Texte du document `work_file`.

        work_file         : le fichier du port `work_file` ;
        mode              : le TYPE des pages — 'auto' | 'printed' | 'handwritten' | 'form' |
                            'table' | 'chart' | 'small_text' (2026-12-06 ; déclaré, ou reconnu au
                            lancement, `services/page_kind`) — indication, que le moteur peut
                            ignorer (la capacité `params`
                            du catalogue dit ceux qu'il LIT) ;
        language          : code de langue indicatif ('' = détection) ;
        progress_callback : `(pourcentage, message)` ;
        on_partial        : `(texte cumulé)` après chaque page — aperçu « pendant » (preview_utils).
        """

    def read_lines(
        self,
        work_file: str,
        language: str = '',
        progress_callback: Optional[Callable[[int, str], None]] = None,
    ) -> list:
        """Le texte du document AVEC SA PLACE — une entrée par page, dans l'ordre :

            {'width': W, 'height': H, 'unit': 'pt' | 'px',
             'lines': [{'bbox': [x0, y0, x1, y1], 'text': '…', 'conf': 0.97,
                        'words': [{'bbox': [...], 'text': '…', 'conf': 0.99}]}]}

        Coordonnées dans l'unité de la PAGE, origine en haut à gauche : en points pour un PDF (celles
        que `document_text` lit sur un PDF natif, `get_text('dict')`), en pixels de l'image d'origine
        pour une image ; `conf` entre 0 et 1. Les mots `{'text', 'bbox'}` sont ceux qu'attend la
        structure des tableaux (`table_transformer_backend.extract_tables`).

        Des LIGNES, pas des paragraphes : réunir les lignes en blocs est le travail de qui réécrit
        la page. Mesuré le 2026-10-29 (scan à 150 dpi de deux pages d'article, lignes natives pour
        vérité) : docTR retrouve 44/46 et 54/57 lignes, texte identique en médiane ; son propre
        regroupement en blocs (`resolve_blocks`) mêle deux paragraphes dans 3 blocs sur 9 et 4 sur 8.

        Réservé aux moteurs qui DÉCLARENT `supports_text_positions` (2026-10-29) ; les autres ne
        rendent que le texte (`run`) et le disent ici plutôt que de rendre une page vide. Méthode
        concrète, pas abstraite : le contrat n'a qu'UNE méthode de travail (`manager._work_method`),
        comme `MusicGenerationBackend.plan_score`."""
        raise NotImplementedError(
            f"{type(self).__name__} ne rend pas la place du texte (`supports_text_positions` non déclaré).")

    def process(self, **kwargs) -> str:
        """Point d'entrée métier générique (contrat commun) → délègue à `run()`."""
        return self.run(**kwargs)
