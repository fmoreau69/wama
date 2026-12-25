"""
WAMA Describer — Celery Workers

Tâche principale : describe_content (nom de module HISTORIQUE `workers.py` conservé —
le nom de tâche Celery `wama.describer.workers.describe_content` est un jumeau par
CHAÎNE : routes, revokes et messages en vol le portent).

Squelette (gardes, progress, chrono, statuts, ETA, console, notifications) = brique
COMMUNE `common/utils/task_skeleton.run_item_task` (marche A2, route §10.3 — portage
2026-09-03). Depuis le 2026-10-13 la card porte un PIPELINE (`function_specs.PIPELINE` :
transcription, images-clés, description, résumé, cohérence) : ce fichier ne porte plus que la
GLU de chaque process — le squelette joue ceux qu'un lancement retient, tient une ligne
d'exécution par process, et un optionnel en échec ne fait plus échouer la card.
"""

import logging

from celery import shared_task

from .models import Description
from wama.common.utils.param_schema import sampling_of

logger = logging.getLogger(__name__)


@shared_task(bind=True)
def describe_content(self, description_id: int, process: str = None):
    """Description d'une card, process par process. `process` : lancement borné à ce process du
    pipeline (▶ de la bande — ⚠ argument de tâche du 2026-10-13 : workers à relancer)."""
    from wama.common.utils.task_skeleton import run_item_task
    from .function_specs import PIPELINE
    _settle_nature(description_id)
    run_item_task(self, app_id='describer', model=Description, item_id=description_id,
                  pipeline=PIPELINE, processes=PROCESSES,
                  notify_label='Describer', only=process)


def _derive_detected_type(inst, path, fname):
    """Hook `derive` de l'ingest URL, DÉCLARÉ dans `WAMA_INGEST` : renseigne detected_type au
    téléchargement (une page web gardée en `.html` est un document)."""
    from .utils.content_analyzer import file_nature
    inst.detected_type = file_nature(fname)
    return ['detected_type']


def _settle_nature(description_id: int) -> None:
    """La nature d'une card déposée en « auto » est DÉTECTÉE avant que le squelette ne choisisse
    les process — c'est elle qui dit si la transcription et les images-clés ont lieu. Une card
    dont le fichier n'est pas encore là (source URL) la reçoit à l'ingestion (`_derive_detected_type`)."""
    from .function_specs import nature_of
    d = Description.objects.filter(pk=description_id).only(
        'detected_type', 'content_type', 'input_file').first()
    if d is None or nature_of(d) != 'auto' or not d.input_file:
        return
    from .utils.content_analyzer import file_nature
    Description.objects.filter(pk=description_id).update(detected_type=file_nature(d.input_file.name))


def _options(item) -> dict:
    """Valeurs EFFECTIVES de la card : défauts du schéma ← colonnes POSÉES (modèle événementiel
    §23.2quater — la tâche lit les colonnes)."""
    from wama.common.utils.param_schema import effective_settings
    from .params import PARAMS_JSON
    posees = {p['name']: getattr(item, p['name'])
              for p in PARAMS_JSON if hasattr(item, p.get('name', ''))}
    return effective_settings(PARAMS_JSON, posees=posees)


def _language_options(item, ctx) -> dict:
    """`_options`, avec le modèle de LANGAGE que la card vaut pour CE lancement et le compte, que les
    backends passent aux aides de `llm_utils` (2026-12-10) — la lecture commune
    (`llm_utils.card_llm_choice`, 2026-12-13) : clé du lancement, un distant déclaré à la route de la
    tâche, un modèle Ollama qui n'attend pas la carte."""
    from wama.common.utils.llm_utils import card_llm_choice
    opts = _options(item)
    opts['llm_model'], _model, _provider = card_llm_choice(item, app_id='describer', ctx=ctx,
                                                           owner='Le Describer')
    opts['user'] = item.user
    return opts


def _fingerprint(value) -> str:
    """Empreinte d'une sortie qui n'est pas un fichier — ce qui périme l'aval quand elle change."""
    import json
    from wama.common.services.revisions import text_fingerprint
    return text_fingerprint(value if isinstance(value, str)
                            else json.dumps(value, ensure_ascii=False, sort_keys=True))


def asr_key(item, ctx=None) -> str:
    """Le modèle de transcription de CE lancement : celui de la card, ou le tirage « auto » de la
    brique commune — domaine, politique « Whisper d'abord » et curseur lus au schéma
    (`params.py`), comme la prévision du select. Dans un process (`ctx`), celui que le lancement a
    retenu pour le select (marche 3b de `ROUTE §10.6` 4.5, 2026-12-13). Le select est NOMMÉ : il
    n'était lu que parce qu'il est le premier du schéma."""
    from wama.common.utils.auto_model import launch_model_choice
    from wama.transcriber.backends.manager import DEFAULT_MODEL_KEY
    return launch_model_choice(item.asr_model, app_id='describer', field='asr_model', item=item,
                               ctx=ctx, fallback=DEFAULT_MODEL_KEY) or DEFAULT_MODEL_KEY


# ── ETA par process (`ProcessSpec.eta`) ───────────────────────────────────────────────────────
# Une clé de PROCESS n'a pas d'a priori de domaine : estimée apprise seulement, sauf `describe`,
# qui garde la clé par nature d'avant le pipeline (`describer:<nature>`, son historique appris).

def _duration(item) -> float:
    return float(getattr(item, 'duration_seconds', 0) or 0)


def transcribe_eta(item):
    return ('describer:transcribe', _duration(item), 'audio_sec', None, 0.0) if _duration(item) else None


def frames_eta(item):
    return ('describer:frames', _duration(item), 'video_sec', None, 0.0) if _duration(item) else None


def describe_eta(item):
    from .eta import eta_size_unit
    from .function_specs import nature_of
    nature = nature_of(item)
    size, unit = eta_size_unit(nature, item)
    return f'describer:{nature}', size, unit


def summarize_eta(item):
    # Un compte-rendu (modèle lourd, parole entière) n'a pas la durée d'un résumé structuré.
    kind = ':meeting' if getattr(item, 'summary_type', '') == 'meeting' else ''
    return f'describer:summarize{kind}', 1.0, 'item', None, 0.0


def coherence_eta(item):
    return 'describer:coherence', 1.0, 'item', None, 0.0


# ── LES GLUES : une par process (contrat `task_skeleton`) ─────────────────────────────────────

def _transcribe_step(item, ctx):
    """Process `transcribe` : le texte parlé de l'audio, ou de la piste son d'une vidéo. Un audio
    qu'aucun modèle ne transcrit fait échouer la card ; une vidéo sans piste son lisible se décrit
    sans le son, comme avant le pipeline."""
    from .function_specs import nature_of
    key = ctx.ensure_model(asr_key(item, ctx))  # absent : la route l'installe, la tâche attend
    ctx.progress(5)
    # Ce que la card GARDE de son média (`cut_inputs`) : la parole n'en est extraite que de ces
    # plages, bout à bout — un audio coupé passe par la même extraction que la piste d'une vidéo.
    kept = ctx.kept_ranges('work_file')
    if kept and nature_of(item) != 'video':
        # Un AUDIO coupé : ses plages écrites en un fichier (`write_kept`, 16 kHz mono), transcrites
        # par le même appel qu'un audio entier — un échec remonte comme sans coupe.
        import os

        from wama.common.utils.audio_decode import write_kept
        from wama.common.utils.intervals import total_length
        from wama.common.utils.work_dir import work_dir
        from .backends.audio_backend import transcribe_speech
        # Une copie de LECTURE (le moteur ne lit qu'un fichier), dans le dossier de travail commun.
        with work_dir('describer_kept') as folder:
            heard = write_kept(item.input_file.path, kept, os.path.join(folder, 'kept.wav'),
                               rate=16000, channels=1)
            text = transcribe_speech(heard, key, user=item.user, console=ctx.console,
                                     duration=total_length(kept))
    elif nature_of(item) == 'video':
        from .backends.video_backend import has_audio, transcribe_track
        if not has_audio(item.input_file.path):
            ctx.console("Vidéo sans piste son : rien à transcrire.")
            return {'fields': {'transcript': ''}, 'label': 'sans piste son',
                    'output_fingerprint': _fingerprint('')}
        text = transcribe_track(item.input_file.path, key, ctx.console, user=item.user,
                                **({'kept': kept} if kept else {}))
    else:
        from .backends.audio_backend import transcribe_speech
        text = transcribe_speech(item.input_file.path, key, user=item.user, console=ctx.console,
                                 duration=_duration(item))
    words = len((text or '').split())
    ctx.console(f"{words} mots transcrits")
    return {'fields': {'transcript': text or ''}, 'label': f'{words} mots', 'models': [key],
            'output_fingerprint': _fingerprint(text or ''),
            'eta': transcribe_eta(item) and transcribe_eta(item)[:3]}


def _picture_refusing_keys(user) -> list:
    """Les modèles DISTANTS que « auto » pourrait tirer et auxquels le profil de `user` n'envoie pas
    d'image (`privacy.gate.picture_refusal` : ses données y sont pseudonymisées, et une image ne se
    pseudonymise pas). Le tirage les écarte : les retenir ferait échouer l'appel."""
    from wama.common.privacy.gate import picture_refusal
    from wama.common.utils.auto_model import declared_cloud_keys
    from wama.common.utils.model_keys import split_key
    keys = {key for saturated in (False, True)
            for key in declared_cloud_keys('describer', user, name='vision_model',
                                           when_saturated=saturated) or ()}
    refusing = {source for source in {split_key(key)[0] for key in keys}
                if picture_refusal(user, source)}
    return sorted(key for key in keys if split_key(key)[0] in refusing)


def _draw_vision(item, ctx, failed=()) -> str:
    """Le modèle de vision que « auto » vaut : le tirage commun de ce select, sans les distants à qui le
    profil n'envoie pas d'image ; BLIP, local, en dernier essai — et à la place d'un modèle LOCAL sous
    la garde GPU (`WAMA_GPU_SAFE_MODE`). '' quand BLIP aussi a échoué."""
    from wama.common.utils.auto_model import MAX_DRAWN_MODELS, is_auto, launch_model_choice
    from .backends.image_backend import _gpu_safe_mode
    from .backends.model_choice import BLIP_KEY, is_remote
    key = ''
    if len(failed) < MAX_DRAWN_MODELS - 1:
        # Le premier tirage est celui que le lancement a retenu (`frames_models`, `describe_models`) ;
        # après un échec, un tirage neuf, sans ce qui vient d'échouer.
        kept = None if failed else ctx
        key = launch_model_choice('auto', app_id='describer', field='vision_model', item=item, ctx=kept,
                                  exclude=[*_picture_refusing_keys(item.user), *failed])
    if not key or is_auto(key) or (_gpu_safe_mode() and not is_remote(key)):
        key = BLIP_KEY
    return '' if key in failed else key


def frames_models(item, ctx) -> list:
    """Le modèle de vision de CE lancement (`ProcessSpec.launch_models`) : celui de la card, ou le tirage
    « auto », fait UNE fois et retenu — le squelette choisit la file sur lui, l'étape le joue."""
    from wama.common.utils.auto_model import is_auto
    key = ctx.setting_model('vision_model')
    if is_auto(key):
        key = _draw_vision(item, ctx)
        ctx.replace_setting_model('vision_model', key)
    return [key]


def describe_models(item, ctx) -> list:
    """Le modèle de la DESCRIPTION : celui de vision pour une image, de langage sinon — le choix même
    de `function_specs.describe_model`."""
    from .function_specs import nature_of
    return (frames_models(item, ctx) if nature_of(item) == 'image'
            else [ctx.setting_model('llm_model')])


def _see(item, ctx, opts, play):
    """`(clé, résultat)` d'une étape qui VOIT (une image, les images-clés d'une vidéo), par le modèle
    de vision de la card — `play(options)` avec ce modèle désigné.

    « auto » est le tirage commun de ce select, pour les deux étapes (images-clés : 2026-12-14,
    `ROUTE §10.6` 5.5 ; image : 2026-12-24 — la marche 2 du chantier « voir », `PROSPECTION_PIPELINE` :
    le modèle par le sélecteur commun au lieu d'un gabarit local, distants compris quand le profil les
    ouvre). Un modèle tiré qui échoue passe au suivant en le disant (`play_drawn_model`) ; le dernier
    essai est BLIP, local, comme le repli d'avant. La garde GPU (`WAMA_GPU_SAFE_MODE`) y mène aussi
    quand le tirage retient un modèle LOCAL. Un modèle CHOISI ne passe qu'au même modèle servi
    ailleurs (`play_chosen_model`), puis échoue en le disant."""
    from wama.common.utils.auto_model import is_auto, play_chosen_model, play_drawn_model
    requested = opts.get('vision_model')

    def run(key):
        ctx.place_model('vision_model', key)    # un local qui remplace un distant attend la carte
        ctx.ensure_model(key)                   # absent : la route l'installe, la tâche attend
        return key, play({**opts, 'vision_model': key, 'user': item.user})

    if not is_auto(requested):
        return play_chosen_model(requested, run, user=item.user, console=ctx.console)
    return play_drawn_model(lambda failed: _draw_vision(item, ctx, failed), run, console=ctx.console)


def _frames_step(item, ctx):
    """Process `frames` : les légendes des images-clés de la vidéo, par le modèle de vision de la
    card (`_see`)."""
    from .backends.video_backend import caption_frames
    opts = _options(item)
    # Ce que la card GARDE de sa vidéo (`cut_inputs`) : les images se tirent dans ces plages, et
    # chaque légende reste datée sur la source (l'axe de l'aperçu).
    kept = ctx.kept_ranges('work_file')
    opts['context'] = _context_of(item, ctx, opts)
    key, captions = _see(item, ctx, opts, lambda options: caption_frames(
        item.input_file.path, options, progress_callback=ctx.progress,
        console=ctx.console, **({'kept': kept} if kept else {})))
    return {'fields': {'frame_captions': captions}, 'label': f'{len(captions)} images',
            'models': [key],
            'output_fingerprint': _fingerprint(captions),
            'eta': frames_eta(item) and frames_eta(item)[:3]}


def _describe_step(item, ctx):
    """Process `describe` : le backend de la nature (contrat commun « texte », `backends.ROUTES`)
    rédige la description — à partir de ce que la transcription et les images-clés ont rendu,
    qu'il reprend sans les refaire."""
    from wama.common.utils.preview_utils import publish_partial_text
    from .function_specs import HEARD, nature_of

    ctx.progress(5)
    nature = nature_of(item)
    ctx.console(f"Content type: {nature}")
    ctx.progress(10)

    # Backend au contrat commun « texte » — résolution par la nature (porte COMMUNE, import
    # RELATIF AU PAQUET : la jumelle résout ses copies de backends/). Une nature sans route lève.
    from wama.common.backends.manager import route_for_nature
    backend = route_for_nature(__package__, nature)

    opts = _language_options(item, ctx) if nature != 'image' else _options(item)
    # Le compte, pour la traduction de la description aussi (traducteur commun : sa garde cloud).
    opts['user'] = item.user
    if nature in HEARD:
        opts['transcript'] = item.transcript or ''
    if nature == 'video':
        opts['frame_captions'] = list(item.frame_captions or [])
    # Sous une coupe de la card (`cut_inputs`), la description dit la durée qu'elle GARDE — le
    # texte et les images qu'elle reprend n'en viennent déjà que de là.
    kept = ctx.kept_ranges('work_file')
    if kept:
        from wama.common.utils.intervals import total_length
        opts['duration'] = total_length(kept)
    # Le CONTEXTE de la card guide aussi la DESCRIPTION (2026-12-03, `WAMA_LLM` « CONTEXTE JETABLE »
    # point 4 : « un document de domaine guide la description ») — chaque backend le donne au modèle
    # qui rédige, ou dit qu'il n'en appelle aucun (`model_choice.say_context_unread`).
    opts['context'] = _context_of(item, ctx, opts)
    from wama.common.utils.auto_model import is_auto
    designated = '' if nature == 'image' else opts.get('llm_model')
    if designated and not is_auto(designated):
        ctx.ensure_model(designated)            # absent : la route l'installe, la tâche attend
    # La description se RÉDIGE ici, dans la langue que son modèle sait écrire (un légendeur d'image
    # écrit en anglais) ; la langue de sortie, c'est le process commun « Traduction » qui la rend
    # (2026-12-21, `translation_process`) — le traducteur n'est plus un modèle de cette ligne.

    def write(options):
        return backend(
            item.input_file.path,
            options=options,
            progress_callback=ctx.progress,
            partial_callback=lambda t: publish_partial_text('describer', item.id, t),
            console=ctx.console,
        )
    if nature == 'image':
        designated, result = _see(item, ctx, opts, write)    # le modèle de vision, tiré ou choisi
    else:
        result = write(opts)
    # Le modèle qui a rédigé : pour une image, celui que `_see` a joué ; sinon le modèle DÉSIGNÉ
    # (jamais remplacé en silence) — sous « auto », le backend le tire lui-même et ne le rend pas : la
    # ligne ne nomme alors aucun modèle plutôt que d'en deviner un.
    eta = describe_eta(item)
    drafter = [] if is_auto(designated) else [designated]
    return {'fields': {'draft_text': result},
            'models': drafter,
            'output_fingerprint': _fingerprint(result or ''),
            'eta': eta[:3],
            'label': item.filename or f"description #{item.id}"}


def _context_of(item, ctx, opts) -> str:
    """Le CONTEXTE de la card (documents joints, ou choisis dans le RAG), lu par la brique commune —
    donné au modèle pour les noms, sigles et faits (`llm_utils.with_context`). '' sans contexte."""
    from wama.common.utils.card_context import card_context
    return card_context(item, console=ctx.console, language=opts.get('output_language') or 'fr')


def _meeting_source(item, nature) -> str:
    """Ce qu'un compte-rendu de réunion lit : la parole ENTIÈRE (audio, vidéo — jamais la
    description, qui la condense), le texte du document, ou à défaut la description."""
    if nature in ('audio', 'video'):
        return item.transcript or ''
    if nature == 'document':
        from wama.common.utils.document_text import read_text
        return read_text(item.input_file.path) or ''
    return item.result_text or ''


def _summarize_step(item, ctx):
    """Process `summarize` (optionnel) : un résumé du TYPE de la card — structuré (depuis la
    description) ou compte-rendu de réunion (`_meeting_source`). Son échec se lit sur SA ligne ;
    avant le pipeline, c'était un avertissement sous une card « terminée »."""
    from .backends.model_choice import llm_for, llm_key_of
    from .function_specs import nature_of
    opts = _language_options(item, ctx)
    nature = nature_of(item)
    language = opts.get('output_language') or 'fr'
    context = _context_of(item, ctx, opts)
    if opts.get('summary_type') == 'meeting':
        source = _meeting_source(item, nature)
        if not source.strip():
            return {'label': 'rien à résumer'}
        from wama.common.utils.llm_utils import generate_meeting_summary
        model, provider = llm_for(opts, nature, 'meeting')   # heavy tier sous « auto »
        ctx.console(f"Rédaction du compte-rendu de réunion — modèle : {model}")
        summary, label = generate_meeting_summary(source, language=language, model=model,
                                                  provider=provider, context=context,
                                                  user=item.user, **sampling_of(opts, 'llm_')), \
            'compte-rendu'
    else:
        if not (item.result_text or '').strip():
            return {'label': 'rien à résumer'}
        from wama.common.utils.llm_utils import generate_structured_summary
        model, provider = llm_for(opts, nature, opts.get('output_style') or 'detailed')
        ctx.console(f"Génération du résumé LLM — modèle : {model}")
        summary = generate_structured_summary(item.result_text, content_hint=nature,
                                              language=language, model=model,
                                              provider=provider, context=context,
                                              user=item.user,
                                              **sampling_of(opts, 'llm_'))['summary']
        label = 'résumé'
    ctx.console(f"{label.capitalize()} généré ✓")
    return {'fields': {'summary': summary}, 'label': label,
            'models': [llm_key_of(model, provider)], 'output_fingerprint': _fingerprint(summary),
            'eta': summarize_eta(item)[:3]}


def _coherence_step(item, ctx):
    """Process `coherence` (optionnel) : score, remarques, et les passages à revoir de TOUTE la
    description, rangés comme propositions à accepter ou écarter une à une dans la page « Corriger le
    texte » (`text_proposals`, 2026-12-04) — toujours le modèle lourd sous « auto » (analyse soignée)."""
    if not (item.result_text or '').strip():
        return {'label': 'rien à vérifier'}
    from wama.common.services import text_proposals
    from wama.common.utils.llm_utils import verify_text_coherence
    from .backends.model_choice import llm_for, llm_key_of
    from .function_specs import nature_of
    opts = _language_options(item, ctx)
    nature = nature_of(item)
    model, provider = llm_for(opts, nature, 'scientific')   # heavy tier sous « auto »
    ctx.console(f"Vérification de cohérence — modèle : {model}")
    coherence = verify_text_coherence(item.result_text, content_hint=nature,
                                      language=opts.get('output_language') or 'fr',
                                      model=model, provider=provider, user=item.user,
                                      context=_context_of(item, ctx, opts),
                                      on_part=lambda done, total: ctx.progress(round(90 * done / total)),
                                      **sampling_of(opts, 'llm_'))
    kept = text_proposals.replace(item, 'coherence', coherence.get('proposals') or [],
                                  model_key=llm_key_of(model, provider))
    ctx.console(f"Cohérence vérifiée — score: {coherence['score']}/100, {kept} passage(s) à revoir ✓")
    notes = '\n'.join(coherence['notes'])
    return {'fields': {'coherence_score': coherence['score'], 'coherence_notes': notes,
                       'coherence_suggestion': coherence['suggestion']},
            'label': f"cohérence {coherence['score']}/100", 'models': [llm_key_of(model, provider)],
            'output_fingerprint': _fingerprint([coherence['score'], notes, coherence['suggestion']]),
            'eta': coherence_eta(item)[:3]}


from wama.common.services.translation_process import TRANSLATION_KEY, translate_step  # noqa: E402

#: La glu de chaque process du pipeline (`function_specs.PIPELINE`) — la traduction est la brique
#: commune (`translation_process`), du texte rédigé vers le texte rendu.
PROCESSES = {'transcribe': _transcribe_step, 'frames': _frames_step, 'describe': _describe_step,
             TRANSLATION_KEY: translate_step('draft_text', 'result_text'),
             'summarize': _summarize_step, 'coherence': _coherence_step}
