"""
Les démonstrations rejouées du Converter (`wama/common/services/demo_replay.py`) : déclarées ici, jouées dans la
page, la nuit et en vidéo. Une étape désigne ce que lisent déjà les gestes nocturnes, jamais une position.
"""
from wama.common.services.demo_replay import DONE, Demo, DemoCard, DemoStep, register_demo

PHOTO = 'paysage.png'


def landscape_png() -> bytes:
    """Le média témoin : un paysage dessiné ici, donc libre de droits. Son grain le rend lourd en PNG, comme une
    photo : la conversion a quelque chose à gagner."""
    import io

    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    width, height = 2400, 1600
    down = np.linspace(0, 1, height)[:, None]
    sky = np.stack([70 + 170 * down, 120 + 80 * down, 200 - 60 * down], axis=-1).repeat(width, axis=1)
    picture = Image.fromarray(sky.astype('uint8'))
    draw = ImageDraw.Draw(picture)
    draw.ellipse((1650, 420, 1930, 700), fill=(255, 226, 150))
    across = np.arange(0, width + 40, 40)
    for level, swell, tint in ((900, 150, (96, 104, 140)), (1080, 110, (62, 92, 98)), (1270, 70, (38, 70, 56))):
        ridge = level + swell * (np.sin(across / 310 + level) + 0.5 * np.sin(across / 120 + level))
        draw.polygon([(0, height), *zip(across.tolist(), ridge.tolist()), (width, height)], fill=tint)
    picture = picture.filter(ImageFilter.GaussianBlur(1.2))
    grain = np.random.default_rng(7).normal(0, 6, (height, width, 3))
    out = io.BytesIO()
    Image.fromarray((np.asarray(picture) + grain).clip(0, 255).astype('uint8')).save(out, 'PNG')
    return out.getvalue()


def register_demos():
    witness = f'{__name__}:landscape_png'
    viewer = '#wamaMediaPreviewModal.show'
    section = '.modal.show details:has([name="output_format"]) > summary'
    register_demo(Demo(
        id='convert_image', app='converter', page='converter:index',
        title='Convertir une photo',
        summary="Du PNG au WebP : les réglages, le traitement, la comparaison avant et après.",
        cards=(
            DemoCard('arrived', PHOTO, witness, settings={'output_format': 'jpg'}),
            DemoCard('set', PHOTO, witness, settings={'output_format': 'webp'}),
            DemoCard('done', PHOTO, witness, state=DONE, settings={'output_format': 'webp'}),
        ),
        steps=(
            DemoStep("On dépose ici ses fichiers : images, vidéos, sons, documents ou objets 3D.",
                     '[data-wama-nic]'),
            DemoStep("Cette photo vient d'arriver. Elle attend dans la file : rien n'est encore lancé.",
                     '{arrived}'),
            DemoStep("La roue ouvre ses réglages, adaptés à la nature du fichier.",
                     '{arrived} .settings-btn', 'click', shows=section),
            DemoStep("Chaque étape du traitement a sa section : ici, la conversion.",
                     section, 'click', shows='.modal.show [name="output_format"]'),
            DemoStep("On choisit le format de sortie : WebP, plus léger à qualité égale.",
                     '.modal.show [name="output_format"]', 'choose', value='webp'),
            DemoStep("On enregistre.", '.modal.show .save-settings-btn', 'press'),
            DemoStep("La card montre le format demandé.",
                     '{set} .wcv3-sec--output', becomes=('arrived', 'set'), closes=True),
            DemoStep("Le bouton ▶ lance la conversion. La progression se suit sur la card.",
                     '{set} .wama-cycle-btn', 'process', becomes=('set', 'done'),
                     shows='{done} .wcv3-out-step', seconds=6),
            DemoStep("C'est fini. Un clic sur le nom ouvre l'aperçu.",
                     '{done} .preview-media-link', 'click', shows=f'{viewer} img'),
            DemoStep("Comparer superpose l'original et le résultat.",
                     f'{viewer} [data-side="compare"]', 'click', shows=f'{viewer} .wama-compare-range'),
            DemoStep("Le curseur passe de l'un à l'autre : la conversion ne se voit pas à l'œil.",
                     f'{viewer} .wama-compare-range', 'choose', value='25'),
            DemoStep("Le résultat se télécharge depuis la card, et le fichier d'origine reste intact.",
                     '{done} .wcv3-actions a[href*="download"]', 'press', closes=True),
        ),
    ))
