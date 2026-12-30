"""Fonctions du STUDIO déclarées au catalogue commun (`load_all` importe ce module).

`studio.image_to_3d` — ROADMAP §17ter trou 4, la chaîne « photo de véhicule → segmentation →
reconstruction 3D → médiathèque → virtualib », jouée le 2026-12-27 ; `studio.cut_out` en est la
segmentation (l'objet décrit, découpé par un modèle de la tâche `segment`). Capability-first (§16.6) : un nœud `function`
du studio, pas une app de file. `binding=APP` : l'implémentation est une tâche Celery GPU
(`studio.gpu_tasks:image_to_3d_task`) lancée puis pollée par l'exécuteur, comme les passes du
cam_analyzer — avec une différence que l'exécuteur porte depuis le 13/09 : le fichier de
l'AMONT (une image, sortie d'un nœud d'app ou d'un `media_import`) lui est passé par son port.

Les PORTS parlent le vocabulaire de CE QUI CIRCULE : l'entrée est une `image` et la sortie un
objet `3d` — deux NATURES média (`MEDIA_CATEGORIES`), parce qu'un maillage GLB est un fichier
média, pas une donnée tabulaire. C'est ce qui rend le nœud « Sortie » capable de ranger le GLB
en médiathèque avec ses attributs lus du fichier (la nature d'asset `object3d` a la catégorie
`3d`, et `category_of_path` rend `3d` pour un `.glb`).

⚠ La sortie a porté `DataType.OBJECT_3D` du 13/09 au 17/09. Ce type était un JUMEAU de la nature
média — la même chose nommée deux fois, une par monde. Retiré sur décision de Fabien : on ne crée
pas un type de donnée pour faire entrer un fichier média dans un port (cf. `data_types.py`).
"""
from wama.common.backends.image_to_3d_backend import FOREGROUND_RATIO, TASK as IMAGE_TO_3D_TASK
from wama.common.backends.mapanything_backend import TASK as PLACE_TASK
from wama.common.backends.place_reconstruction_base import PlaceReconstructionBackend
from wama.common.backends.skintokens_backend import TASK as RIGGING_TASK
from wama.common.catalog.function_catalog import (Binding, FunctionCategory as FC, FunctionSpec,
                                                  ParamSpec, PortSpec, register)
#: Les nœuds INTÉGRÉS du Studio (texte, médiathèque, jeu de données, sortie) s'inscrivent au
#: registre commun des nœuds à l'import de ce module déclarant (ROUTE §10.6 3.3bis, R2).
from wama.studio.services import builtin_nodes  # noqa: E402,F401

register(FunctionSpec(
    key='studio.cut_out',
    name='Détourer un objet',
    description="Découpe l'objet décrit (« la voiture blanche ») dans une image : PNG à fond transparent, cadré sur "
                "lui. Si plusieurs objets répondent, le plus grand est gardé. À placer avant « Image → objet 3D », "
                "ou pour poser un objet sur un autre décor.",
    category=FC.TRANSFORM,
    binding=Binding.APP, app='studio',
    impl='studio.gpu_tasks:cut_out_task',
    tags=['vision', 'gpu', 'segmentation'],
    inputs=[PortSpec('image', 'image', description="L'image où se trouve l'objet.")],
    outputs=[PortSpec('cutout', 'image', description="L'objet seul, en PNG à fond transparent, rangé chez "
                                                     "l’utilisateur (`users/<uid>/studio/output/`).")],
    params=[ParamSpec('subject', 'str', '', label='Objet à découper',
                      description="Ce qu'il faut garder, en quelques mots : « la voiture blanche »."),
            ParamSpec('model', 'str', 'auto', task='segment', label='Modèle de découpe',
                      description="Le modèle qui trouve et découpe l'objet décrit.")],
    cost={'vram_gb': 4, 'approx_s': 10},
))

register(FunctionSpec(
    key='studio.image_to_3d',
    name='Image → objet 3D',
    description="Reconstruit un maillage 3D texturé (GLB, pivot de la médiathèque) depuis UNE image "
                "— détourée d'abord (« Détourer un objet »), par le modèle choisi. "
                "⚠ PLAUSIBLE, pas métrique : les faces occultées sont hallucinées ; un prop de "
                "simulation, jamais une mesure (§17ter).",
    category=FC.TRANSFORM,
    binding=Binding.APP, app='studio',
    impl='studio.gpu_tasks:image_to_3d_task',
    tags=['vision', 'gpu', '3d', 'reconstruction', 'plausible'],
    inputs=[PortSpec('image', 'image', description="L'image source (RGB ou RGBA détourée).")],
    outputs=[PortSpec('object', '3d', produced_fields=['format', 'polygons'],
                      description='Maillage GLB coloré par sommet, rangé chez l’utilisateur '
                                  '(`users/<uid>/studio/output/`).')],
    params=[ParamSpec('resolution', 'int', None, min=64, max=1536, unit='voxels',
                      label='Résolution du maillage',
                      description='Le détail du volume (plus fin = plus de faces, plus lent). Vide : celui du modèle.'),
            ParamSpec('foreground_ratio', 'float', FOREGROUND_RATIO, min=0.5, max=1.0,
                      label="Place de l'objet dans le cadre",
                      description="Image détourée seulement. Plus bas : un objet profond vu de trois quarts "
                                  "garde sa longueur ; plus haut : un objet haut et fin garde ses pieds."),
            # Le modèle se tire par sa TÂCHE (2026-12-14, `ROUTE §10.6` 5.5) : un menu s'il y en a
            # plusieurs, son nom sinon — « auto » = le tirage commun parmi les installés.
            ParamSpec('model', 'str', 'auto', task=IMAGE_TO_3D_TASK, label='Modèle image → 3D',
                      description="Le modèle qui reconstruit l'objet 3D à partir de l'image.")],
    cost={'vram_gb': 6, 'approx_s': 5},
))

register(FunctionSpec(
    key='studio.add_skeleton',
    name='Donner un squelette',
    description="Pose un squelette dans un objet 3D immobile (personnage, animal, créature) : le même objet, prêt à être "
                "animé. Un objet qui a déjà un squelette ou une animation est refusé.",
    category=FC.TRANSFORM,
    binding=Binding.APP, app='studio',
    impl='studio.gpu_tasks:add_skeleton_task',
    tags=['gpu', '3d', 'animation'],
    inputs=[PortSpec('object', '3d', description="L'objet à articuler.")],
    outputs=[PortSpec('rigged', '3d', produced_fields=['format', 'polygons'],
                      description="Le même objet avec son squelette, en GLB, rangé chez l’utilisateur "
                                  "(`users/<uid>/studio/output/`).")],
    params=[ParamSpec('seed', 'int', 0, min=0, label='Graine',
                      description="Une autre graine donne un autre squelette au même objet."),
            ParamSpec('model', 'str', 'auto', task=RIGGING_TASK, label='Modèle de squelette',
                      description="Le modèle qui trouve les os et ce qu'ils tirent.")],
    cost={'vram_gb': 4, 'approx_s': 150},
))

register(FunctionSpec(
    key='studio.photos_to_place',
    name='Photos → lieu 3D',
    description="Reconstruit un lieu (une pièce, une rue, un carrefour) en 3D et en mètres, d'après plusieurs photos ou un film "
                "tourné en s'y déplaçant. Ce qu'aucune image ne montre reste vide. L'échelle est estimée par le modèle, à "
                "20 ou 30 % près : assez pour composer une scène, pas pour mesurer. Une rue avec des passants ou des "
                "plaques s'anonymise d'abord.",
    category=FC.TRANSFORM,
    binding=Binding.APP, app='studio',
    impl='studio.gpu_tasks:photos_to_place_task',
    tags=['vision', 'gpu', '3d', 'reconstruction', 'metric'],
    inputs=[PortSpec('photos', 'image', cardinality='many', optional=True,
                     description="Les photos du lieu (JPEG, PNG), qui se recouvrent ; la première donne l'avant."),
            PortSpec('film', 'video', optional=True, description="Ou un film tourné en se déplaçant dans le lieu.")],
    outputs=[PortSpec('place', '3d', produced_fields=['format', 'polygons'],
                      description="Le lieu en GLB, en mètres, une nappe texturée par image, rangé chez l’utilisateur "
                                  "(`users/<uid>/studio/output/`).")],
    params=[ParamSpec('frames', 'int', PlaceReconstructionBackend.MOST_VIEWS, min=2, max=PlaceReconstructionBackend.MOST_VIEWS,
                      label='Images tirées du film',
                      description="Réparties sur toute sa durée. En dessous de 40, les morceaux du lieu s'ajustent mal entre eux."),
            ParamSpec('model', 'str', 'auto', task=PLACE_TASK, label='Modèle de reconstruction',
                      description="Le modèle qui reconstruit le lieu à partir des images.")],
    cost={'vram_gb': 17, 'approx_s': 180},
))
