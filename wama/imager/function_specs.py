"""Le PIPELINE de l'imager — ses process internes, déclarés au catalogue commun.

`WAMA_APP_GENERATION_ROUTE.md §10.6`, marche P6 (2026-10-03) : décision n°11 — un registre de
process en code, chaque process un `FunctionSpec binding: app`, le registre exporté en manifeste
`pipeline`. `load_all()` importe ce module ; `tasks.py` en lit `PIPELINE`.

TROIS process, pour une image comme pour une vidéo :
  • `instruction` — la « Consigne » commune (2026-12-21, `instruction_process`) : le prompt et le
    prompt négatif rendus pour le modèle de CE lancement (langue détectée, traduits s'il ne la
    comprend pas, enrichis selon la déclaration) ; ce qui part au modèle est gardé et montré.
  • `generate` — la consigne (et l'image de référence) → ce que le MODÈLE écrit : les images
    PNG, ou la vidéo MP4. C'est le process coûteux (GPU, de quelques secondes à plus d'une heure).
  • `output`   — les réglages de SORTIE appliqués à ce que le modèle a écrit : agrandissement
    (image) puis format et qualité (brique commune `output_formats.render_outputs`). Le fichier
    d'origine est GARDÉ tant que ces réglages le transforment.

Ce que la séparation apporte : changer le format, la qualité ou l'agrandissement ne REGÉNÈRE
plus — avant, tout relancement repassait par le modèle pour un réglage qui ne touche que la
sortie. Un agrandissement qui échoue se relance sans refaire l'image.

`output` a TOUJOURS lieu, même au format d'origine : c'est lui qui pose le rendu de la card, et
c'est en revenant au format d'origine qu'il rend le fichier natif tel quel — un process qui
n'aurait lieu que « quand il y a quelque chose à faire » laisserait la card périmée sans rien
pour la remettre à jour.
"""
from wama.common.catalog.function_catalog import (Binding, FunctionCategory as FC, FunctionSpec,
                                                  PortSpec, register)
from wama.common.services.instruction_process import INSTRUCTION_KEY, instruction_spec
from wama.common.services.output_process import output_spec
from wama.common.services.process_pipeline import ProcessSpec, register_app_pipeline

_APP = 'imager'
_IMPL = 'imager.tasks:generate_image_task'

# La CONSIGNE (2026-12-21, décision de Fabien : un process « Consigne » commun, l'Imager d'abord) :
# le prompt et le prompt négatif rendus pour le modèle de ce lancement — langue détectée, traduits
# quand le modèle ne la comprend pas, enrichis selon la déclaration (`instruction_process`).
register(FunctionSpec(
    key='imager.instruction', name='Imager — consigne',
    description="Prépare la consigne pour le modèle de génération du lancement : sa langue est "
                "détectée ; si le modèle ne la comprend pas, le traducteur de la card la rend dans "
                "une langue qu'il comprend ; l'enrichissement suit la déclaration. Ce qui part au "
                "modèle est gardé sur la card et montré.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['text', 'llm', 'translation'],
    inputs=[PortSpec('prompt', 'prompt', description="La consigne tapée.")],
    outputs=[PortSpec('sent_prompt', 'prompt',
                      description="La consigne telle que le modèle la reçoit.")]))

register(FunctionSpec(
    key='imager.generate', name='Imager — générer',
    description="Génère des images ou une vidéo à partir d'une consigne (et d'une image de "
                "référence quand le mode en prend une), avec le modèle de la card ou le tirage "
                "automatique. Rend ce que le modèle écrit, avant tout réglage de sortie.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['image', 'video', 'gpu'],
    inputs=[PortSpec('prompt', 'prompt', description="La consigne."),
            # `work_image` (2026-11-25, alignement des vocabulaires) : l'image d'où PART le rendu
            # (img2img, image → vidéo) — le rôle que ses modèles déclarent (`inputs_*`) et que sa
            # card offre ; le port disait `reference_image` (une image qui guide sans être
            # transformée), qu'aucun de ses modèles ne déclare. Sa valeur reste dans la colonne
            # `reference_image` (`register_port_fields`, `imager/apps.py`).
            PortSpec('work_image', 'image', optional=True,
                     description="L'image de départ (img2img, image → vidéo).")],
    outputs=[PortSpec('native', 'image', description="Les images (ou la vidéo) d'origine.")]))

register(FunctionSpec(
    key='imager.output', name='Imager — réglages de sortie',
    description="Applique les réglages de sortie de la card à ce que le modèle a écrit : "
                "agrandissement (image), format et qualité. Garde le fichier d'origine tant que "
                "ces réglages le transforment, pour se rejouer sans regénérer.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['image', 'video', 'format'],
    inputs=[PortSpec('native', 'image', description="Ce que le modèle a écrit.")],
    outputs=[PortSpec('result', 'image', description="Le rendu de la card.")]))


#: Ce que la GÉNÉRATION surveille HORS schéma : le prompt et ses mots-clés, le mode, l'image de
#: référence. Les RÉGLAGES déclarent eux-mêmes ce qu'ils périment (`Param.stales`, params.py,
#: 2026-10-05) — la taille de l'image compris, au schéma depuis le 2026-11-29 ; la vidéo dérive la
#: sienne de `video_resolution`, qui périme elle aussi. `PIPELINE.watched_of(spec)` réunit les deux.
#: Les réglages de sortie n'y sont pas — c'est le sens du découpage.
GENERATE_WATCHED = ('prompt', 'prompt_keywords', 'generation_mode', 'reference_image')

PIPELINE = register_app_pipeline(_APP, (
    instruction_spec(_APP, split_from='generate'),
    ProcessSpec('generate', label='Génération', depends_on=(INSTRUCTION_KEY,),
                watched=GENERATE_WATCHED, gpu=True, share=9, eta='imager.tasks:generate_eta'),
    output_spec(depends_on=('generate',)),
), label='Imager — génération puis réglages de sortie',
   source_ref='imager.function_specs:PIPELINE',
   model_of=lambda generation: generation.model or 'auto')
