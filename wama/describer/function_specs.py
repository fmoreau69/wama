"""Le PIPELINE du describer — ses process internes, déclarés au catalogue commun.

`WAMA_APP_GENERATION_ROUTE.md §10.6`, décision n°11 (patron du transcriber et de l'avatarizer) :
un registre de process en code, chaque process un `FunctionSpec binding: app`, le registre exporté
en manifeste `pipeline`. `load_all()` importe ce module ; `workers.py` en lit `PIPELINE`.

Jusqu'au 2026-10-13 le describer passait pour une app « à un seul process » : sa tâche enchaînait
pourtant la transcription, les légendes des images-clés, la rédaction, puis le résumé et la
vérification de cohérence — dans une fonction, sans ligne d'exécution, les deux derniers en échec
AVALÉS (un avertissement en console sous une card « terminée »). Décision de Fabien : « toutes les
applications doivent fonctionner en pipeline ». SIX process depuis le 2026-12-21 (la traduction),
selon la nature de l'entrée :
  • `transcribe` — l'audio, ou la piste son d'une vidéo → le texte parlé. Audio et vidéo seulement.
    Modèle : `asr_model` (le domaine de transcription du transcriber ; « auto » = Whisper d'abord).
  • `frames`     — la vidéo → les légendes de ses images-clés. Vidéo seulement. Modèle :
    `vision_model` (« auto » = BLIP).
  • `describe`   — l'entrée et ce que les amonts ont rendu → la description, au style demandé.
    Toute card. Modèle : `vision_model` pour une image (« auto » = la cascade Ollama vision puis
    BLIP), `llm_model` pour le reste (« auto » = le tier du style, `get_describer_model`).
  • `translate`  — le process COMMUN « Traduction » (2026-12-21, `translation_process`) : la
    description rédigée (`draft_text`), rendue dans la langue de sortie (`result_text`) quand sa
    langue détectée en diffère. Modèle : `translation_model` (« auto » = le tirage de la tâche
    `translation` pour le compte). Jusque-là, les backends image et vidéo traduisaient eux-mêmes,
    en français seulement, sans ligne ni nom de modèle.
  • `summarize`  — un résumé (LLM), du TYPE de la card (`summary_type`) : structuré, depuis la
    description ; ou compte-rendu de réunion, depuis la parole entière ou le texte du document.
    OPTIONNEL, interrupteur `generate_summary`. (Jusqu'au 2026-10-13 le compte-rendu était un
    STYLE de description, rédigé par chaque backend à la place de la description : il est un type
    de résumé, comme au transcriber — migration 0016.)
  • `coherence`  — la description → score, remarques, passages à revoir (LLM). OPTIONNEL,
    interrupteur `verify_coherence`. Chaque passage s'accepte ou s'écarte dans la page « Corriger
    le texte » (`surfaces.py`, 2026-12-04).

Ce que la séparation apporte : changer le style ou le modèle de langage ne réécoute plus l'audio
ni ne relégende la vidéo ; un résumé ou une cohérence en échec se VOIT sur la card et se rejoue
seul (▶ de la bande) ; chaque process dit le modèle qu'il a employé.
"""
from wama.common.catalog.function_catalog import (Binding, FunctionCategory as FC, FunctionSpec,
                                                  PortSpec, register)
from wama.common.services.process_pipeline import ProcessSpec, register_app_pipeline
from wama.common.services.process_runs import OPTIONAL
from wama.common.services.translation_process import TRANSLATION_KEY, TRANSLATION_LABEL

_APP = 'describer'
_IMPL = 'describer.workers:describe_content'
_SELF = 'describer.function_specs'

#: Natures qui ont une parole à transcrire.
HEARD = ('audio', 'video')


def nature_of(d) -> str:
    """La nature de l'entrée de la card (image, video, audio, document — les valeurs historiques
    normalisées à la lecture) ; 'auto' tant qu'elle n'est pas détectée."""
    from .utils.content_analyzer import normalize_detected_type
    return normalize_detected_type(getattr(d, 'detected_type', '') or getattr(d, 'content_type', ''))


def _hears(d, model_key=None) -> bool:
    return nature_of(d) in HEARD


def _has_frames(d, model_key=None) -> bool:
    return nature_of(d) == 'video'


def describe_model(d) -> str:
    """Le modèle que la card demande pour sa DESCRIPTION — celui de vision pour une image, de
    langage sinon. « auto » compris : les process se montrent AVANT le premier lancement."""
    field = 'vision_model' if nature_of(d) == 'image' else 'llm_model'
    return getattr(d, field, '') or 'auto'


# ── Résultats LISIBLES des process (`ProcessSpec.result`) — ce que l'aperçu commun montre en face
# de chacun. Un optionnel DÉSACTIVÉ ne montre rien : il ne pèse plus sur la card (règle 4.4).

def transcript_text(d):
    return (getattr(d, 'transcript', '') or '').strip() or None


def frames_text(d):
    lines = [f"[{c.get('time', 0)} s] {c.get('description', '')}".strip()
             for c in (getattr(d, 'frame_captions', None) or []) if isinstance(c, dict)]
    return '\n'.join(lines) or None


def draft_text(d):
    """La description RÉDIGÉE (process `describe`) — avant le process commun « Traduction »."""
    return (getattr(d, 'draft_text', '') or '').strip() or None


def description_text(d):
    return (getattr(d, 'result_text', '') or '').strip() or None


def summary_text(d):
    if not getattr(d, 'generate_summary', False):
        return None
    return (getattr(d, 'summary', '') or '').strip() or None


def coherence_report(d):
    """Le rapport de la brique commune, en regard de la DESCRIPTION qu'elle a vérifiée."""
    if not getattr(d, 'verify_coherence', False):
        return None
    from wama.common.utils.llm_utils import build_coherence_report
    return build_coherence_report(getattr(d, 'coherence_score', None), d.coherence_notes,
                                  d.coherence_suggestion, d.result_text)


register(FunctionSpec(
    key='describer.transcribe', name='Describer — transcrire la parole',
    description="Transcrit la parole d'un audio, ou de la piste son d'une vidéo, avec le modèle de "
                "transcription de la card ou le tirage automatique (Whisper d'abord).",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['audio', 'speech', 'gpu'],
    inputs=[PortSpec('work_audio', 'audio', optional=True, group='travail',
                     description="L'audio à transcrire."),
            PortSpec('work_video', 'video', optional=True, group='travail',
                     description="La vidéo dont la piste son est transcrite.")],
    outputs=[PortSpec('transcript', 'document', description="Le texte parlé.")]))

#: Le CONTEXTE de la card, l'entrée facultative des process qui le lisent (tous, sauf la transcription).
_CONTEXT = PortSpec('context_document', 'document', optional=True, cardinality='many', group='reference',
                    description="Le contexte joint à la card : les noms, sigles et faits à respecter.")

register(FunctionSpec(
    key='describer.frames', name='Describer — légender les images-clés',
    description="Extrait les images-clés d'une vidéo (une toutes les 10 s, 18 au plus) et légende "
                "chacune avec le modèle de vision de la card, ou le tirage automatique.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['video', 'vision', 'gpu'],
    inputs=[PortSpec('work_video', 'video', description="La vidéo à parcourir."), _CONTEXT],
    outputs=[PortSpec('frames', 'events', description="Les légendes, datées, des images-clés.")]))

register(FunctionSpec(
    key='describer.describe', name='Describer — décrire',
    description="Rédige la description de l'entrée au style et dans la langue de la card : une "
                "image par le modèle de vision, un document, un audio ou une vidéo par le modèle "
                "de langage, à partir de ce que la transcription et les légendes ont rendu.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['text', 'vision', 'llm'],
    inputs=[PortSpec('transcript', 'document', optional=True,
                     description="Le texte parlé (audio, vidéo)."),
            PortSpec('frames', 'events', optional=True,
                     description="Les légendes des images-clés (vidéo)."),
            PortSpec('work_image', 'image', optional=True, group='travail',
                     description="L'image à décrire."),
            PortSpec('work_document', 'document', optional=True, group='travail',
                     description="Le document à décrire."),
            _CONTEXT],
    outputs=[PortSpec('draft', 'document', description="La description rédigée.")]))

register(FunctionSpec(
    key='describer.translate', name='Describer — traduire la description',
    description="Rend la description rédigée dans la langue de sortie de la card : sa langue est "
                "détectée, un texte déjà dans la langue de sortie passe tel quel ; sinon le "
                "modèle de traduction de la card (ou le tirage automatique) la traduit.",
    category=FC.TRANSFORM, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['text', 'llm', 'translation'],
    inputs=[PortSpec('draft', 'document', description="La description rédigée.")],
    outputs=[PortSpec('description', 'document',
                      description="La description, dans la langue de sortie.")]))

register(FunctionSpec(
    key='describer.summarize', name='Describer — résumer',
    description="Résume la card (LLM), selon son type de résumé : un résumé structuré de la "
                "description, ou un compte-rendu de réunion de la parole entière (ou du texte du "
                "document).",
    category=FC.ENRICHER, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['text', 'llm'],
    inputs=[PortSpec('description', 'document', description="La description à résumer."),
            PortSpec('transcript', 'document', optional=True,
                     description="La parole entière, source d'un compte-rendu de réunion."),
            _CONTEXT],
    outputs=[PortSpec('summary', 'document', description="Le résumé ou le compte-rendu.")]))

register(FunctionSpec(
    key='describer.coherence', name='Describer — vérifier la cohérence',
    description="Note la cohérence de la description, relève ses anomalies et propose des "
                "modifications, passage par passage (LLM).",
    category=FC.ENRICHER, binding=Binding.APP, app=_APP, impl=_IMPL,
    tags=['text', 'llm'],
    inputs=[PortSpec('description', 'document', description="La description à vérifier."), _CONTEXT],
    outputs=[PortSpec('report', 'document', description="Score, remarques et version proposée.")]))


#: Le CONTEXTE de la card (`context_document`, 2026-12-02) est surveillé par les process qui le
#: lisent : légendes des images-clés, description, résumé, cohérence (2026-12-03). Le surveiller ne périme aucune
#: card déjà rendue : seuls les réglages présents aux DEUX dates se comparent
#: (`process_runs._watched_changed`).
#: `watched` : les champs HORS schéma — le fichier d'entrée. Les RÉGLAGES déclarent eux-mêmes ce
#: qu'ils périment (`Param.stales`, params.py) ; `PIPELINE.watched_of(spec)` réunit les deux.
#: La description CORRIGÉE à la main (page « Corriger le texte », 2026-12-04) périme le résumé et la
#: cohérence, qui la lisent — sans les rejouer.
#: `gpu` : tous — la description, le résumé et la cohérence passent par un modèle de langage
#: (Ollama hôte, sur la carte), que la file GPU sérialise (`ProcessSpec.gpu`).
#: La COUPE (`cut_inputs`, `ROUTE §10.7.14 ⑱`, 2026-12-01) : la parole et les images-clés ne
#: viennent que des plages que la card garde (les légendes restent datées sur la source), et la
#: description dit la durée gardée.
PIPELINE = register_app_pipeline(_APP, (
    ProcessSpec('transcribe', label='Transcription', watched=('input_file',),
                applies=_hears, gpu=True, share=4, eta='describer.workers:transcribe_eta',
                result=f'{_SELF}:transcript_text', cut_inputs=('work_file',)),
    ProcessSpec('frames', label='Images-clés', watched=('input_file', 'context_document'),
                applies=_has_frames, gpu=True, share=3, eta='describer.workers:frames_eta',
                launch_models='describer.workers:frames_models',
                result=f'{_SELF}:frames_text', cut_inputs=('work_file',)),
    ProcessSpec('describe', label='Description', depends_on=('transcribe', 'frames'),
                watched=('input_file', 'context_document'), gpu=True, share=3,
                eta='describer.workers:describe_eta', launch_models='describer.workers:describe_models',
                result=f'{_SELF}:draft_text', cut_inputs=('work_file',)),
    # Le process COMMUN « Traduction » (2026-12-21) : la langue de sortie, le traducteur et le
    # curseur le périment (`params.py`, `stales`) — jamais la rédaction. Il compte comme GPU, comme
    # tout appel LLM dont le modèle n'est connu qu'à l'appel (`ProcessSpec.gpu`) : un traducteur
    # servi par l'Ollama hôte charge la carte (corrigé le 2026-12-21 — il était déclaré hors carte).
    ProcessSpec(TRANSLATION_KEY, label=TRANSLATION_LABEL, depends_on=('describe',), gpu=True, share=1,
                eta='common.services.translation_process:translation_eta',
                result=f'{_SELF}:description_text'),
    ProcessSpec('summarize', label='Résumé', depends_on=(TRANSLATION_KEY,), degree=OPTIONAL,
                toggle='generate_summary', watched=('context_document', 'result_text'), gpu=True, share=1,
                eta='describer.workers:summarize_eta', result=f'{_SELF}:summary_text',
                result_format='markdown'),
    ProcessSpec('coherence', label='Cohérence', depends_on=(TRANSLATION_KEY,), degree=OPTIONAL,
                toggle='verify_coherence', watched=('context_document', 'result_text'), gpu=True, share=1,
                eta='describer.workers:coherence_eta', result=f'{_SELF}:coherence_report', result_format='coherence'),
), label='Describer — transcription, images-clés, description, traduction, résumé, cohérence',
   source_ref='describer.function_specs:PIPELINE',
   model_of=describe_model)
