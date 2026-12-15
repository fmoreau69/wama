"""
WAMA Converter — Image Backend (Pillow)

Supported conversions: jpg, jpeg, png, webp, tiff, bmp, gif, avif → jpg, png, webp, tiff, bmp, gif, avif, pdf
"""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)

# Pillow format identifiers (for Image.save())
_PIL_FORMAT = {
    'jpg':  'JPEG',
    'jpeg': 'JPEG',
    'png':  'PNG',
    'webp': 'WEBP',
    'tiff': 'TIFF',
    'tif':  'TIFF',
    'bmp':  'BMP',
    'gif':  'GIF',
    'avif': 'AVIF',
    'pdf':  'PDF',
}

# Formats that require RGB (no alpha channel)
_REQUIRES_RGB = {'jpg', 'jpeg', 'bmp', 'pdf'}

# Formats that support animation (preserve if source is animated)
_SUPPORTS_ANIMATION = {'gif', 'webp'}


def convert_image(input_path: str, output_path: str, output_format: str,
                  quality: int = 85, options: dict = None,
                  progress_callback=None) -> None:
    # `progress_callback` accepté et ignoré (conversion image quasi instantanée) : c'est le
    # CONTRAT COMMUN des backends (B1, 02/09) — un composeur généré appelle les cinq de la
    # même façon. `quality` reste un kwarg à part pour les appelants historiques, mais le
    # contrat le sert via `options['quality']` (lu ci-dessous s'il y est).
    """
    Convert an image file to another format using Pillow.

    Args:
        input_path: Absolute path to the source image file.
        output_path: Absolute path for the output file.
        output_format: Target format key (e.g. 'jpg', 'png', 'webp', …).
        quality: JPEG/WEBP/AVIF quality (1–100). Ignored for lossless formats.
        options: Optional dict with extra params:
            - resize_w / resize_h: target width/height (px); 0 = keep aspect ratio
            - strip_metadata: bool (default False) — remove EXIF / XMP (kept otherwise ; the
              colour profile is always kept, `_carried_info`)
            - lossless: bool — WebP without loss
            - subsampling: '444' / '422' / '420' — JPEG (absent : the source JPEG's)
            - png_compress: 0-9 ; pdf_dpi: resolution of a PDF page
    """
    from PIL import Image, ImageSequence

    if options is None:
        options = {}

    fmt_key   = output_format.lower()
    pil_fmt   = _PIL_FORMAT.get(fmt_key)
    if pil_fmt is None:
        raise ValueError(f"Format de sortie non supporté : {output_format}")

    if options.get('quality') is not None:
        try:
            quality = int(options['quality'])   # contrat commun : la qualité voyage dans options
        except (TypeError, ValueError):
            pass
    resize_w  = int(options.get('resize_w', 0) or 0)
    resize_h  = int(options.get('resize_h', 0) or 0)

    img = Image.open(input_path)
    # L'image LUE, avant toute transformation : son profil de couleur et ses métadonnées
    # (`img.info`) ne suivent pas un redimensionnement ni une rotation.
    source = img

    # --- Handle animated GIFs / WebPs ---
    if hasattr(img, 'n_frames') and img.n_frames > 1 and fmt_key in _SUPPORTS_ANIMATION:
        frames = []
        for frame in ImageSequence.Iterator(img):
            frame = frame.copy()
            if resize_w or resize_h:
                frame = _resize_frame(frame, resize_w, resize_h)
            if fmt_key in _REQUIRES_RGB:
                frame = frame.convert('RGB')
            frames.append(frame)

        save_kwargs = _build_save_kwargs(fmt_key, quality, options, source)
        save_kwargs.update(_carried_info(source, fmt_key, options))
        save_kwargs['save_all'] = True
        save_kwargs['append_images'] = frames[1:]
        if hasattr(img, 'info') and 'duration' in img.info:
            save_kwargs['duration'] = img.info['duration']
        save_kwargs['loop'] = 0
        # Apply transforms (rotation, flips) to first frame and reapply to others
        # Note: for animated sequences we transform each frame independently above
        # would be ideal, but for simplicity we transform the resulting sequence post-save
        # — kept here to be picked up if rotation/flip options are present.
        first = _apply_transforms(frames[0], options)
        rest = [_apply_transforms(f, options) for f in frames[1:]]
        save_kwargs['append_images'] = rest
        first.save(output_path, pil_fmt, **save_kwargs)
        return

    # --- Single frame ---
    if resize_w or resize_h:
        img = _resize_frame(img, resize_w, resize_h)

    img = _apply_transforms(img, options)

    if fmt_key in _REQUIRES_RGB and img.mode not in ('RGB', 'L'):
        img = img.convert('RGB')

    save_kwargs = _build_save_kwargs(fmt_key, quality, options, source)
    save_kwargs.update(_carried_info(source, fmt_key, options))

    img.save(output_path, pil_fmt, **save_kwargs)
    logger.info(f"Image convertie : {input_path} → {output_path} [{fmt_key.upper()}]")


def _apply_transforms(img, options):
    """Apply rotation (CCW degrees) and horizontal/vertical flips to a PIL image.

    Recognised keys in `options`:
        rotation  : int in {0, 90, 180, 270} — counter-clockwise degrees
        flip_h    : bool — horizontal flip (left/right mirror)
        flip_v    : bool — vertical flip (top/bottom mirror)
    """
    from PIL import Image

    try:
        rotation = int(options.get('rotation', 0) or 0) % 360
    except (TypeError, ValueError):
        rotation = 0

    if rotation == 90:
        img = img.transpose(Image.Transpose.ROTATE_90)
    elif rotation == 180:
        img = img.transpose(Image.Transpose.ROTATE_180)
    elif rotation == 270:
        img = img.transpose(Image.Transpose.ROTATE_270)

    if options.get('flip_h'):
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if options.get('flip_v'):
        img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)

    return img


def _resize_frame(img, target_w: int, target_h: int):
    """Resize preserving aspect ratio when only one dimension is given."""
    from PIL import Image
    orig_w, orig_h = img.size
    if target_w and target_h:
        new_size = (target_w, target_h)
    elif target_w:
        ratio   = target_w / orig_w
        new_size = (target_w, max(1, int(orig_h * ratio)))
    else:
        ratio   = target_h / orig_h
        new_size = (max(1, int(orig_w * ratio)), target_h)
    return img.resize(new_size, Image.LANCZOS)


#: Le sous-échantillonnage des couleurs d'un JPEG (`subsampling`, 2026-12-15) → la valeur de Pillow.
_SUBSAMPLING = {'444': 0, '422': 1, '420': 2}

#: Les formats qui portent un PROFIL DE COULEUR (ICC) et des métadonnées EXIF / XMP, au sens de
#: Pillow (`Image.save`, mots `icc_profile`, `exif`, `xmp`).
_ICC_FORMATS = ('jpg', 'jpeg', 'png', 'webp', 'tiff', 'tif', 'avif', 'pdf')
_EXIF_FORMATS = ('jpg', 'jpeg', 'png', 'webp', 'tiff', 'tif', 'avif')
_XMP_FORMATS = ('jpg', 'jpeg', 'png', 'webp', 'tiff', 'tif', 'avif')


def _carried_info(source, fmt_key: str, options: dict) -> dict:
    """Ce que la conversion GARDE de l'image source (2026-12-15, Fabien : métadonnées gardées) :
      • le PROFIL DE COULEUR, toujours — sans lui, une image qui n'est pas en sRGB change de
        couleurs ; il était perdu à chaque conversion ;
      • les métadonnées EXIF et XMP (date, appareil, position GPS…), sauf si `strip_metadata`
        les retire ; elles étaient retirées par défaut, et aucun réglage ne les gardait."""
    info = getattr(source, 'info', None) or {}
    out = {}
    if info.get('icc_profile') and fmt_key in _ICC_FORMATS:
        out['icc_profile'] = info['icc_profile']
    if not options.get('strip_metadata'):
        exif = source.getexif() if hasattr(source, 'getexif') else None
        if exif and fmt_key in _EXIF_FORMATS:
            out['exif'] = exif.tobytes()
        xmp = info.get('xmp') or info.get('XML:com.adobe.xmp')
        if xmp and fmt_key in _XMP_FORMATS:
            out['xmp'] = xmp.encode('utf-8') if isinstance(xmp, str) else xmp
    return out


def _build_save_kwargs(fmt_key: str, quality: int, options: dict, source=None) -> dict:
    """Build Pillow save() keyword arguments for a given format."""
    kwargs = {}
    if fmt_key in ('jpg', 'jpeg'):
        kwargs['quality']   = quality
        kwargs['optimize']  = True
        kwargs['progressive'] = True
        sub = str(options.get('subsampling') or '')
        if sub in _SUBSAMPLING:
            kwargs['subsampling'] = _SUBSAMPLING[sub]
        elif getattr(source, 'format', '') == 'JPEG':
            # « Auto » : celui de la source JPEG ; sinon celui de l'encodeur (4:2:0). Lu sur la
            # source (Pillow refuse `'keep'` pour une image redimensionnée ou tournée).
            from PIL.JpegImagePlugin import get_sampling
            if get_sampling(source) in (0, 1, 2):
                kwargs['subsampling'] = get_sampling(source)
    elif fmt_key == 'webp':
        kwargs['quality']   = quality
        kwargs['method']    = 4
        if options.get('lossless'):
            kwargs['lossless'] = True
    elif fmt_key == 'avif':
        kwargs['quality']   = quality
    elif fmt_key == 'png':
        compress = options.get('png_compress', 6)
        kwargs['compress_level'] = int(compress)
    elif fmt_key == 'pdf':
        kwargs['resolution'] = float(options.get('pdf_dpi', 150))
    return kwargs
