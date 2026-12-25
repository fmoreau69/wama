"""Le PIPELINE du reader — ses process internes, déclarés au catalogue commun.

`WAMA_APP_GENERATION_ROUTE.md §10.6`, décision n°11 (patron du transcriber et du describer) : un
registre de process en code, chaque process un `FunctionSpec binding: app`, le registre exporté en
manifeste `pipeline`. `load_all()` importe ce module ; `tasks.py` en lit `PIPELINE`.

Jusqu'au 2026-10-13 le reader passait pour une app « à un seul process » : sa tâche lisait le
document PUIS le mettait en forme par un LLM, dont l'échec était AVALÉ (le texte brut rendu sous
une card « terminée », sans un mot) ; son analyse LLM vivait dans une tâche à part, que rien dans
l'interface n'appelait. Décision de Fabien : « toutes les applications doivent fonctionner en
pipeline ». TROIS process :
  • `read`    — le document ou l'image → son texte : texte natif d'un PDF numérique, sinon le
    moteur OCR de la card (`backend`, « auto » = le tirage commun). Toute card.
  • `format`  — le texte lu → le même texte en Markdown (LLM). OPTIONNEL, interrupteur
    `format_markdown`, COCHÉ par défaut (il avait toujours lieu) ; le texte natif d'un PDF reste
    tel quel, comme avant.
  • `analyze` — le texte → un résumé, ses points clés et ses actions (LLM). OPTIONNEL,
    interrupteur `generate_analysis`.
Les deux derniers emploient le modèle de langage de la card (`llm_model`, « auto » = leur
comportement d'avant).
  • `second_read` (2026-12-04) — la même page RELUE par un autre modèle, qui ne voit pas la première
    lecture ; leurs désaccords deviennent des propositions sur le texte (`text_proposals`, source
    `second_reading`), à trancher dans « Corriger le texte ». OPTIONNEL, interrupteur
    `second_reading`. Il n'écrit jamais `result_text` : deux systèmes indépendants montrent OÙ
    regarder, pas qui a raison (`TRANSCRIBER_CORRECTION §8.3`).

Ce que la séparation apporte : changer de modèle de langage ne relit plus le document (olmOCR,
~10 min de chargement) ; une mise en forme en échec se VOIT sur sa ligne, le texte lu reste.

LA PARTITION (2026-11-08, demande de Fabien : « l'utilisateur scanne une partition, la partition
est rendue typographiée et éditable ») — un quatrième process, ALTERNATIF à la lecture du texte :
  • `read_score` — la page → sa partition (MusicXML du moteur, ABC pour la page d'édition), par un
    modèle de la tâche `image-to-score` (`score_model`, « auto » = le tirage). OPTIONNEL, sa case
    `read_as_score` que le FICHIER propose (des portées sur la page, `has_staves`). Quand il a lieu,
    la lecture du texte et ses deux suites n'ont pas lieu : elles posent la question à leur rival
    (`reads_text`), le patron de `plan` / `extract_score` au composer.
"""
from wama.common.catalog.function_catalog import (Binding, FunctionCategory as FC, FunctionSpec,
                                                  PortSpec, register)
from wama.common.services.process_pipeline import ProcessSpec, register_app_pipeline
from wama.common.services.process_runs import OPTIONAL

_APP = 'reader'
_IMPL = 'reader.tasks:read_document_task'
_SELF = 'reader.function_specs'


def reads_score(item, model_key=None) -> bool:
    """La page se lit-elle comme une PARTITION ? — la réponse de `takes_place` pour `read_score`
    (sa case, la disponibilité d'un modèle de la tâche), que posent ses rivaux."""
    return PIPELINE.takes_place(PIPELINE.spec('read_score'), item, model_key)


def reads_text(item, model_key=None) -> bool:
    """Le texte se lit-il ? — sauf quand la page se lit comme une partition (`read`, `format`,
    `analyze` : ils ne liraient rien)."""
    return not reads_score(item, model_key)


def has_read_score(item) -> bool:
    """La card PORTE-t-elle une partition lue (sa sortie `score_file`) ? — ce qu'elle A, que
    lisent ses formats de téléchargement."""
    return bool(getattr(getattr(item, 'score_file', None), 'name', ''))


def holds_score(item) -> bool:
    """La card est-elle une PARTITION ? — sa partition lue, sinon ce que ses réglages liront
    (`reads_score` : la case ET un modèle installé ; sans modèle, la page se lit comme un texte).
    Une seule nature par card : la règle des deux pages d'édition (`surfaces.py`)."""
    return has_read_score(item) or reads_score(item)


def _score_reading_available() -> bool:
    """Un modèle de lecture de partition est-il installé ? (`ProcessSpec.available`)"""
    from wama.common.utils.auto_model import task_installed
    from wama.reader.utils.model_config import SCORE_READING_TASK
    return task_installed(SCORE_READING_TASK)


def reading_model(item) -> str:
    """Le moteur que la card demande — « auto » compris : les process se montrent AVANT le
    premier lancement."""
    return getattr(item, 'backend', '') or 'auto'


# ── Résultats LISIBLES des process (`ProcessSpec.result`) — ce que l'aperçu commun montre en face
# de chacun. Un optionnel DÉSACTIVÉ ne montre rien : il ne pèse plus sur la card (règle 4.4).

def read_text(item):
    from .tasks import _extract_natural_text
    return (_extract_natural_text(getattr(item, 'raw_result', '') or '') or '').strip() or None


def formatted_text(item):
    if not getattr(item, 'format_markdown', False):
        return None
    return (getattr(item, 'result_text', '') or '').strip() or None


def second_text(item):
    if not getattr(item, 'second_reading', False):
        return None
    return (getattr(item, 'second_text', '') or '').strip() or None


def analysis_text(item):
    if not getattr(item, 'generate_analysis', False):
        return None
    return (getattr(item, 'analysis', '') or '').strip() or None


register(FunctionSpec(
    key='reader.read', name='Reader — lire',
    description="Lit le texte d'un document ou d'une image : texte natif d'un PDF numérique, "
                "sinon le moteur OCR de la card ou le tirage automatique.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['ocr', 'document', 'gpu'],
    inputs=[PortSpec('work_document', 'document', optional=True, group='travail',
                     description="Le document à lire (PDF…)."),
            PortSpec('work_image', 'image', optional=True, group='travail',
                     description="L'image à lire.")],
    outputs=[PortSpec('text', 'document', description="Le texte lu.")]))

register(FunctionSpec(
    key='reader.read_score', name='Reader — lire la partition',
    description="Lit une partition IMPRIMÉE (scan, photo, PDF) : un modèle de la tâche "
                "`image-to-score` rend son MusicXML, mis en ABC par la brique commune pour la page "
                "d'édition.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['omr', 'music', 'document', 'gpu'],
    inputs=[PortSpec('work_document', 'document', optional=True, group='travail',
                     description="La partition à lire (PDF…)."),
            PortSpec('work_image', 'image', optional=True, group='travail',
                     description="La photo ou le scan de la partition.")],
    outputs=[PortSpec('score', 'score', description="La partition lue (ABC, MusicXML).")]))

register(FunctionSpec(
    key='reader.format', name='Reader — mettre en forme',
    description="Remet le texte lu en Markdown (titres, listes, tableaux) sans rien en retrancher "
                "(LLM) ; le texte natif d'un PDF reste tel quel.",
    category=FC.ENRICHER, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['text', 'llm'],
    inputs=[PortSpec('text', 'document', description="Le texte lu.")],
    outputs=[PortSpec('markdown', 'document', description="Le texte en Markdown.")]))

register(FunctionSpec(
    key='reader.second_read', name='Reader — relire',
    description="Relit la page avec un second modèle, qui ne voit pas la première lecture ; là où les "
                "deux diffèrent, propose l'autre version, passage par passage.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['ocr', 'document', 'gpu', 'quality'],
    inputs=[PortSpec('work_document', 'document', optional=True, group='travail',
                     description="Le document à relire (PDF…)."),
            PortSpec('work_image', 'image', optional=True, group='travail',
                     description="L'image à relire."),
            PortSpec('text', 'document', description="Le texte de la première lecture.")],
    outputs=[PortSpec('second_text', 'document', description="Le texte de la seconde lecture.")]))

register(FunctionSpec(
    key='reader.analyze', name='Reader — analyser',
    description="Résume le texte lu, en relève les points clés et les actions (LLM).",
    category=FC.ENRICHER, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['text', 'llm'],
    inputs=[PortSpec('text', 'document', description="Le texte lu, mis en forme s'il l'a été.")],
    outputs=[PortSpec('analysis', 'document', description="Résumé, points clés, actions.")]))


#: `watched` : les champs HORS schéma — le fichier d'entrée. Les RÉGLAGES déclarent eux-mêmes ce
#: qu'ils périment (`Param.stales`, params.py) ; `PIPELINE.watched_of(spec)` réunit les deux.
#: `gpu` : tous — la mise en forme et l'analyse passent par un modèle de langage (Ollama hôte, sur
#: la carte), que la file GPU sérialise (`ProcessSpec.gpu`).
PIPELINE = register_app_pipeline(_APP, (
    ProcessSpec('read', label='Lecture', watched=('input_file',), gpu=True, share=8,
                applies=reads_text, eta='reader.tasks:read_eta', result=f'{_SELF}:read_text'),
    ProcessSpec('format', label='Mise en forme', depends_on=('read',), degree=OPTIONAL,
                toggle='format_markdown', gpu=True, share=1, applies=reads_text,
                eta='reader.tasks:format_eta', result=f'{_SELF}:formatted_text'),
    # Le texte corrigé ne périme pas la seconde lecture : elle lit l'image, et ses propositions se
    # retrouvent par leur passage (`text_proposals`).
    ProcessSpec('second_read', label='Seconde lecture', depends_on=('read', 'format'),
                degree=OPTIONAL, toggle='second_reading', watched=('input_file',), gpu=True, share=8,
                applies=reads_text, eta='reader.tasks:second_read_eta',
                launch_models='reader.tasks:second_read_models',
                result=f'{_SELF}:second_text'),
    # `watched` (2026-11-08) : le texte CORRIGÉ à la main (page « Corriger le texte ») périme
    # l'analyse qui le lit.
    ProcessSpec('analyze', label='Analyse', depends_on=('read', 'format'), degree=OPTIONAL,
                watched=('result_text',),
                toggle='generate_analysis', gpu=True, share=1, applies=reads_text,
                eta='reader.tasks:analyze_eta', result=f'{_SELF}:analysis_text'),
    # LA PARTITION (2026-11-08) : alternative à `read` — la page est lue par un modèle de partition,
    # ses deux sorties rangées sur la card (ABC éditée, MusicXML d'origine).
    ProcessSpec('read_score', label='Partition', watched=('input_file',), degree=OPTIONAL,
                toggle='read_as_score', gpu=True, share=8, available=_score_reading_available,
                outputs=('score_file', 'score_musicxml'), eta='reader.tasks:read_score_eta'),
), label='Reader — lecture, mise en forme, seconde lecture, analyse, partition',
   source_ref='reader.function_specs:PIPELINE',
   model_of=reading_model)
