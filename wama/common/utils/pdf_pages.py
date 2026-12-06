"""Les PAGES d'un PDF en images — une par page, écrites dans un dossier FOURNI par l'appelant ;
et l'inverse, des pages (images, PDF) en UN PDF (`pages_to_pdf`, 2026-11-10) ; et une VIDÉO
jouable posée dans une page (`embed_videos`, 2026-11-19 : l'export de la présentation).

Brique commune (2026-11-06) : la même conversion vivait en deux copies privées, dans les moteurs
d'OCR GLM-OCR (`glm_ocr_backend._pdf_to_images`, fichiers sur disque) et olmOCR
(`OlmOCRBackend._pdf_to_images`, images en mémoire) ; la lecture de partition (copisteria) en
demandait une troisième. PyMuPDF d'abord (sans poppler, absent de l'hôte), `pdf2image` en repli.

⚠ `dest_dir` est FOURNI par l'appelant depuis le 2026-08-25, et ce n'est pas cosmétique : la
fonction créait son propre `mkdtemp` et déléguait le nettoyage par un commentaire. Le contrat
FUYAIT dans trois situations muettes — une conversion qui échoue rendait `[]` alors que le dossier
existait déjà, un `pix.save()` qui lève n'était rattrapé par rien, et le repli `pdf2image` écrit
SES propres temporaires à côté des pages. Le dossier appartient au `with` de l'appelant
(`work_dir`), qui le supprime quoi qu'il advienne et sans se soucier de son contenu.
"""
import logging
import os

logger = logging.getLogger(__name__)


def pdf_page_count(pdf_path: str) -> int:
    """Le nombre de pages de `pdf_path`, 0 s'il ne s'ouvre pas — PyMuPDF, `pdf2image` en repli
    (2026-12-06 : sorti de `reader.tasks._count_pdf_pages`, qui y délègue, pour le type de page)."""
    try:
        try:
            import pymupdf as fitz      # PyMuPDF >= 1.24
        except ImportError:
            import fitz                 # ancien nom
        with fitz.open(pdf_path) as doc:
            return doc.page_count
    except ImportError:
        pass
    except Exception:
        return 0
    try:
        from pdf2image import pdfinfo_from_path
        return pdfinfo_from_path(pdf_path).get('Pages', 0)
    except Exception:
        return 0


def pdf_page_images(pdf_path: str, dest_dir: str, dpi: int = 200, prefix: str = 'page',
                    pages=None) -> list:
    """Les chemins des images (`<prefix>_0000.png`…, une par page, dans l'ordre) de `pdf_path`,
    rendues à `dpi` dans `dest_dir` — `[]` si aucune conversion n'aboutit (le dire reste à
    l'appelant). La rotation d'une page (`/Rotate`) est appliquée : la page est rendue telle
    qu'elle s'affiche. `pages` (2026-12-06) : les seuls numéros de page (0…) à rendre — un
    échantillon d'un long document ; None, toutes."""
    wanted = set(pages) if pages is not None else None
    paths = []
    try:
        try:
            import pymupdf as fitz      # PyMuPDF >= 1.24
        except ImportError:
            import fitz                 # ancien nom
        zoom = dpi / 72.0
        with fitz.open(pdf_path) as doc:
            for i, page in enumerate(doc):
                if wanted is not None and i not in wanted:
                    continue
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                path = os.path.join(dest_dir, f"{prefix}_{i:04d}.png")
                pix.save(path)
                paths.append(path)
        return paths
    except Exception as e:
        # ⚠ C'était `except ImportError` — le repli ne servait alors QUE si PyMuPDF était absent,
        # jamais s'il ÉCHOUAIT (PDF corrompu, protégé…). Trouvé le 2026-08-25 par un test.
        logger.warning("[pdf_pages] PyMuPDF indisponible ou en échec (%s) — repli pdf2image.", e)
        paths = []
    try:
        from pdf2image import convert_from_path
        images = convert_from_path(pdf_path, dpi=dpi, fmt='PNG', output_folder=dest_dir)
        for i, image in enumerate(images):
            if wanted is not None and i not in wanted:
                continue
            path = os.path.join(dest_dir, f"{prefix}_{i:04d}.png")
            image.save(path, 'PNG')
            paths.append(path)
        return paths
    except Exception as e:
        logger.error("[pdf_pages] conversion PDF → images impossible : %s", e)
        return []


#: La résolution d'une image posée en page de PDF : celle du converter pour une image → PDF
#: (`converter/backends/image_backend._build_save_kwargs`, option `pdf_dpi`), la même règle.
PAGE_DPI = 150
#: Les formats d'image posés TELS QUELS dans une page (PyMuPDF les lit) ; les autres sont
#: réencodés en JPEG.
_AS_IS = ('JPEG', 'PNG')


def pages_to_pdf(paths, output_path: str, dpi: int = PAGE_DPI) -> str:
    """UN PDF fait de `paths`, dans l'ordre (2026-11-10, décision de Fabien : « fusionner tous
    les éléments du lot en un seul fichier pdf ») — une IMAGE devient une page à sa taille lue à
    `dpi` (une photo de 1848 px à 150 ppp : 12,3 pouces), un PDF apporte toutes ses pages. Écrit
    `output_path` et le rend ; lève `ValueError` sur un fichier qui n'est ni l'un ni l'autre, ou
    sans aucune page. L'EXIF d'orientation d'une photo est appliqué : la page est la photo telle
    qu'elle s'affiche.

    Le pendant de `pdf_page_images`, et la conversion image → PDF du converter passée d'un
    fichier à N (§6.4 : reformater est le métier du converter) ; PyMuPDF, déjà au venv."""
    import io
    from pathlib import Path

    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    from PIL import Image, ImageOps

    from wama.common.app_registry import category_of_path
    out = fitz.open()
    for path in paths:
        path = Path(path)
        if path.suffix.lower() == '.pdf':
            with fitz.open(str(path)) as source:
                out.insert_pdf(source)
            continue
        if category_of_path(path) != 'image':
            raise ValueError(f"{path.name} : ni une image ni un PDF, pas une page")
        with Image.open(path) as image:
            turned = (image.getexif().get(0x0112) or 1) != 1          # 0x0112 = Orientation
            if not turned and image.format in _AS_IS:
                # Les octets d'origine : une photo JPEG n'est pas réencodée (ni perte, ni poids).
                data, (width, height) = path.read_bytes(), image.size
            else:
                upright = ImageOps.exif_transpose(image)
                upright = upright.convert('RGB') if upright.mode not in ('RGB', 'L') else upright
                buffer = io.BytesIO()
                upright.save(buffer, 'JPEG', quality=95)
                data, (width, height) = buffer.getvalue(), upright.size
        page = out.new_page(width=width * 72.0 / dpi, height=height * 72.0 / dpi)
        page.insert_image(page.rect, stream=data)
    if not out.page_count:
        raise ValueError('aucune page à assembler')
    out.save(str(output_path), garbage=3, deflate=True)
    out.close()
    return str(output_path)


# ── Une VIDÉO jouable dans une page de PDF (2026-11-19, demande de Fabien : « exporter le pdf de la
# présentation et que la vidéo soit lisible dans cet export ») ──────────────────────────────────
# Le multimédia NORMALISÉ du PDF (ISO 32000-1 §12.5.6.18 annotation Screen, §12.6.4.13 action
# Rendition, §13.2 rendus) : le fichier est EMBARQUÉ dans le PDF (un seul fichier à transmettre),
# l'annotation couvre la place de la vidéo dans la page et la joue à l'affichage de la page et au
# clic, contrôles du lecteur affichés. Elle n'a pas d'apparence : ce qui est DESSOUS — l'image de la
# page, donc l'affiche de la vidéo — reste ce que montre un lecteur qui ne joue pas les vidéos.
# Annoncé lu par les lecteurs de bureau (Acrobat, Foxit, PDF-XChange, Okular) ; les lecteurs des
# navigateurs, Aperçu et les téléphones montrent l'image (constat consigné le 2026-11-12,
# PROJECT_STATUS). ⚠ La lecture n'est pas mesurée par un test : aucun de ces lecteurs n'y est pilotable.

def embed_videos(pdf_path: str, videos) -> int:
    """Embarque chaque vidéo de `videos` dans `pdf_path` (réécrit en place) et rend leur nombre.

    `videos` : `[{'page': n° de page (0…), 'box': (x, y, largeur, hauteur) en FRACTIONS de la page,
    origine en haut à gauche — ce que mesure un navigateur —, 'data': octets, 'name': nom de
    fichier, 'mime': type}]`."""
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz

    videos = [v for v in videos or [] if v.get('data')]
    if not videos:
        return 0
    doc = fitz.open(pdf_path)
    try:
        for video in videos:
            page = doc[video['page']]
            box = page.mediabox
            x, y, w, h = video['box']
            rect = (box.x0 + x * box.width, box.y1 - (y + h) * box.height,
                    box.x0 + (x + w) * box.width, box.y1 - y * box.height)
            name = fitz.get_pdf_str(video['name'])
            mime = video.get('mime') or 'video/mp4'

            data_xref = doc.get_new_xref()
            doc.update_object(data_xref, f"<< /Type /EmbeddedFile /Subtype /{mime.replace('/', '#2F')}"
                                         f" /Params << /Size {len(video['data'])} >> >>")
            doc.update_stream(data_xref, video['data'], new=True, compress=False)
            file_xref = doc.get_new_xref()
            doc.update_object(file_xref, f"<< /Type /Filespec /F {name} /UF {name} "
                                         f"/EF << /F {data_xref} 0 R >> >>")
            clip_xref = doc.get_new_xref()
            doc.update_object(clip_xref, f"<< /Type /MediaClip /S /MCD /N {name} "
                                         f"/CT {fitz.get_pdf_str(mime)} /D {file_xref} 0 R "
                                         f"/P << /TF (TEMPACCESS) >> >>")
            rendition_xref = doc.get_new_xref()
            doc.update_object(rendition_xref, f"<< /Type /Rendition /S /MR /N {name} "
                                              f"/C {clip_xref} 0 R /P << /BE << /C true >> >> >>")
            # Une apparence VIDE (transparente) : l'image de la page reste visible dessous, et un
            # lecteur qui exige une apparence en trouve une (MuPDF ne sait pas en créer pour Screen).
            look_xref = doc.get_new_xref()
            doc.update_object(look_xref, f"<< /Type /XObject /Subtype /Form "
                                         f"/BBox [0 0 {rect[2] - rect[0]:.2f} {rect[3] - rect[1]:.2f}] "
                                         f"/Resources << >> >>")
            doc.update_stream(look_xref, b'', new=True)
            annot_xref = doc.get_new_xref()
            play = f"<< /Type /Action /S /Rendition /OP 0 /R {rendition_xref} 0 R /AN {annot_xref} 0 R >>"
            doc.update_object(annot_xref, (
                f"<< /Type /Annot /Subtype /Screen /Rect [{' '.join(f'{c:.2f}' for c in rect)}] "
                f"/P {page.xref} 0 R /T {name} /F 4 /Border [0 0 0] /AP << /N {look_xref} 0 R >> "
                f"/A {play} /AA << /PV {play} >> >>"))
            kind, value = doc.xref_get_key(page.xref, 'Annots')
            refs = value.strip('[]').strip() if kind == 'array' else ''
            doc.xref_set_key(page.xref, 'Annots', f"[{refs} {annot_xref} 0 R]".replace('[ ', '['))
        partial = f'{pdf_path}.video.pdf'
        doc.save(partial, garbage=0)
    finally:
        doc.close()
    os.replace(partial, pdf_path)
    return len(videos)
