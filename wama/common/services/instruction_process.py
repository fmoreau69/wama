"""Le process « Préparation de la consigne » d'une card — commun aux apps dont un champ est une
CONSIGNE déclarée (`app_metadata.PROMPT_TARGETS`) : ce que l'utilisateur a tapé devient ce que le
modèle de génération reçoit (2026-12-21, décision de Fabien : « un process Consigne, parfaitement
aligné sur l'existant, parfaitement schéma-driven, sans rien réinventer » ; l'Imager d'abord).
Renommé le 2026-12-22 (Fabien : « ça mélange l'entrée Prompt/consigne et le harnais qui s'y
applique ») : la CONSIGNE est l'entrée de la card ; ce process est le HARNAIS de prompt qui s'y
applique — toute la pipeline commune, dont la traduction n'est qu'une étape.

Le patron est celui des process communs « Sortie », « OCR » et « Traduction » : une brique, une
GLU au contrat du squelette, que l'app déclare comme un process de son pipeline, AVANT celui qui
génère.

    ProcessSpec(INSTRUCTION_KEY, …) = instruction_spec('imager')
    ProcessSpec('generate', depends_on=(INSTRUCTION_KEY,), …)
    PROCESSES = {INSTRUCTION_KEY: instruction_step(), 'generate': …}

Ce que la brique tient pour l'app — rien n'est réécrit, tout vient de la pipeline de prompts
commune (`app_metadata.process_prompt_for` → `prompt_pipeline.process_prompt`) :
  • les champs traités sont ceux que l'app DÉCLARE (`prompt_targets`), avec leur clause `when` ;
  • la langue de la consigne est DÉTECTÉE (`text_language`, profil à défaut) ; le modèle de
    génération de CE lancement (`ctx.model_key` : le choix de la card, ou le tirage d'un « auto »,
    fait UNE fois par le squelette et relu par la génération) dit s'il la comprend
    (`lang_routing`) — sinon le traducteur la rend dans une langue qu'il gère ;
  • le traducteur est celui du select de la card (`translation_model`, « auto » : le tirage de la
    tâche `translation` pour le compte, curseur rapide/qualité compris), tiré SEULEMENT quand une
    traduction est due, nommé à la ROUTE et à la LIGNE du process ;
  • l'enrichissement et les références suivent la déclaration, comme avant ; un enrichi gardé à
    l'ingestion (`<champ>_processed`) n'est plus qu'adapté au modèle ;
  • ce qui part au modèle est GARDÉ sur la card (`prompt_trace[<champ>]['sent']`, le champ de trace
    de la pipeline) et MONTRÉ sur la face du process (`instruction_result`) : traduite ou non, de
    quelle langue vers laquelle, par quel traducteur, pour quel modèle. Relancer la génération ne
    retraduit pas ; changer la consigne, le modèle ou le traducteur périme la Consigne.
"""
import logging

logger = logging.getLogger(__name__)

#: Clé du process dans le pipeline d'une app, et libellé de sa ligne sur la card. Le libellé nomme
#: le TRAITEMENT, pas l'entrée (2026-12-22, Fabien : « j'ai peur que ça mélange l'entrée
#: Prompt/consigne et le harnais qui s'y applique ») : la consigne est ce que l'utilisateur tape ;
#: ce process lui applique toute la pipeline de prompts — traduction, enrichissement, références.
#: La clé reste `instruction` : elle est rangée sur les cards déjà passées par le process.
INSTRUCTION_KEY = 'instruction'
INSTRUCTION_LABEL = 'Préparation de la consigne'
#: La clé, dans l'entrée d'un champ de `prompt_trace`, de ce qui est PARTI au modèle.
SENT = 'sent'
#: Le select du traducteur sur la card (le nom que le Describer a posé pour la Traduction).
TRANSLATOR_FIELD = 'translation_model'
#: Les étapes de la pipeline de prompts qu'une consigne a pu recevoir APRÈS la traduction, telles
#: que la face les dit : (clé de l'entrée gardée, mot affiché).
HARNESS_STEPS = (('enriched', 'enrichie'), ('styled', 'mise au style'),
                 ('style_missing', 'style introuvable'), ('references', 'références jointes'),
                 ('rag', 'documents rappelés'))


#: Le réglage du STYLE sur la card : un skill `style-<slug>` (`prompt_skills.load_style`).
STYLE_FIELD = 'style'


def style_param(**overrides) -> dict:
    """Surcouche STANDARD du réglage « Style » d'une card (`derive_from_model`, le patron de
    `translation_process.translator_param`) : les styles de WAMA et ceux du compte (source `styles`),
    « Aucun » par défaut. Le process « Préparation de la consigne » l'applique : il ne périme que lui
    et ce qui en dépend. L'app passe ses `dom_id` et son `group`, et déclare `style_field` sur la
    consigne visée (`app_metadata.PROMPT_TARGETS`)."""
    base = dict(
        type="select", label="Style", icon="fa-palette", chip=True, default="",
        options_source="styles", stales=(INSTRUCTION_KEY,),
        help="Une époque, un courant artistique, une technique : la consigne est réécrite dans ce "
             "style avant la génération, sans changer le sujet. Vos propres styles s'écrivent à la "
             "page Skills.",
    )
    base.update(overrides)
    return base


def instruction_eta(item):
    """L'ETA du process (`ProcessSpec.eta`) : une clé par app, la taille d'un élément."""
    return f'{item._meta.app_label}:{INSTRUCTION_KEY}', 1.0, 'item', None, 0.0


def instruction_watched(app: str) -> tuple:
    """Ce que la Consigne surveille HORS schéma : les champs-consigne déclarés de l'app, leur enrichi
    gardé (`<champ>_processed`) et les mots-clés conservés. Les réglages du schéma (le modèle, le
    traducteur, une consigne posée au volet) déclarent eux-mêmes ce qu'ils périment (`Param.stales`)."""
    from wama.common.utils.app_metadata import PROCESSED_SUFFIX, prompt_targets
    names = []
    for tgt in prompt_targets(app):
        # L'enrichi gardé n'existe que pour une cible qui s'ENRICHIT (`enrich`, l'ingestion l'écrit).
        names += [tgt['field']] + ([f"{tgt['field']}{PROCESSED_SUFFIX}"] if tgt.get('enrich') else [])
    # Un champ-consigne qui est un RÉGLAGE du schéma dit lui-même ce qu'il périme (`Param.stales`,
    # le prompt négatif de l'Imager) : `watched_of` l'y lit, il ne se redit pas ici (2026-12-31).
    from wama.common.services.process_pipeline import declared_stales
    said = declared_stales(app).get(INSTRUCTION_KEY, ())
    return tuple(n for n in dict.fromkeys(names + ['prompt_keywords']) if n not in said)


def instruction_spec(app: str, *, depends_on=(), share: int = 1, **spec):
    """Le `ProcessSpec` de la Consigne de `app` (le patron d'`output_spec`) : il surveille les
    champs-consigne que l'app déclare, appelle un modèle de langage quand une traduction ou un
    enrichissement est dû (`gpu`, comme tout process qui appelle un LLM), et montre ce qui est parti
    au modèle sur sa face. `split_from` : une génération rendue avant l'adoption de la Consigne
    traitait déjà la consigne en elle-même — elle vaut pour la Consigne tant que rien n'a changé."""
    from wama.common.services.process_pipeline import ProcessSpec
    return ProcessSpec(INSTRUCTION_KEY, label=INSTRUCTION_LABEL, depends_on=tuple(depends_on),
                       watched=instruction_watched(app), gpu=True, share=share,
                       eta='common.services.instruction_process:instruction_eta',
                       result='common.services.instruction_process:instruction_result',
                       result_format='markdown', **spec)


def _when_targets(app, item):
    from wama.common.utils.app_metadata import _when_ok, prompt_targets
    return [t for t in prompt_targets(app) if _when_ok(item, t)]


def _generation_model(item, ctx, tgt):
    """La clé du modèle que la cible vise pour CE lancement : la valeur que le lancement retient
    pour le select qu'elle nomme (`TaskContext.setting_model` — la clé du squelette pour le select
    de la card, le tirage retenu pour un autre), sinon la valeur du select."""
    field = tgt.get('model_field')
    if field and ctx is not None and callable(getattr(ctx, 'setting_model', None)):
        key = ctx.setting_model(field)
        if key:
            return key
    return (getattr(item, field, None) if field else None) or None


def _translator(item, ctx, used: list, raised: list):
    """Le traducteur, tiré à la demande (`translation_process.translator_for`) : seulement quand
    la pipeline décide qu'une traduction est due. Installé par la route, nommé à la ligne.
    La pipeline de prompts avale ses erreurs (elle sert aussi hors du squelette) : ce que le tirage
    lève est gardé dans `raised`, que `process_instruction` relève après elle — l'attente d'une
    installation ou d'une file (`WAITS`) remonte au squelette, le reste se DIT sur la face.
    `relay` : le traducteur tiré passe au suivant s'il ne répond pas, celui que la card désigne non
    (`translation_process.translator_chosen`). `used` ne reçoit que celui qui a RÉPONDU
    (`process_instruction`) : le tiré qui a échoué se dit parmi les relais, pas comme traducteur."""
    from wama.common.services.translation_process import translator_chosen
    field = TRANSLATOR_FIELD if hasattr(item, TRANSLATOR_FIELD) else ''

    def draw(pair: str = ''):
        # `pair` : la paire de la traduction due (`prompt_pipeline`), sur laquelle le tirage classe.
        from wama.common.services.translation_process import translator_for
        try:
            key = translator_for(item, ctx, field, pair=pair)
            ctx.ensure_model(key, room=False)   # servi hors du worker : Ollama hôte ou distant
        except Exception as exc:
            raised.append(exc)
            raise
        return key
    draw.relay = not translator_chosen(item, field)
    return draw


def process_instruction(item, ctx, app: str = None, console=None) -> dict:
    """`({champ: entrée « sent »}, [traducteurs employés])` : chaque consigne déclarée de l'élément,
    traitée pour le modèle de ce lancement. Rien n'est écrit ici (`instruction_step` le garde)."""
    from wama.common.utils.app_metadata import effective_prompt, process_prompt_for
    from wama.common.utils.task_skeleton import WAITS
    app = app or ctx.app_id
    user = getattr(item, 'user', None)
    used, raised = [], []
    draw = _translator(item, ctx, used, raised)
    out = {}
    for tgt in _when_targets(app, item):
        field = tgt['field']
        already = bool((getattr(item, f'{field}_processed', '') or '').strip())
        value = effective_prompt(item, field)
        model = _generation_model(item, ctx, tgt)
        res = process_prompt_for(
            app, field, value, instance=item, user=user, console=console,
            model_id=model, enrich=False if already else None,
            glossary=list(getattr(item, 'prompt_keywords', None) or []) or None,
            full=True, translator=draw)
        waiting = next((exc for exc in raised if isinstance(exc, WAITS)), None)
        if waiting is not None:
            raise waiting                       # le traducteur s'installe, ou change de file : la tâche attend
        # Le traducteur qui a RÉPONDU — seul nommé : ceux qui n'ont pas répondu sont ses relais.
        if res.get('translator') and res['translator'] not in used:
            used.append(res['translator'])
        routing = res.get('routing') or {}
        reason = res.get('reason') or ''
        # Ce qui a empêché la pipeline d'aller au bout se dit — jamais « envoyée telle quelle ».
        error = (res.get('translation_error')
                 or (f'traducteur indisponible : {raised[-1]}' if raised else '')
                 or (reason if reason.startswith('pipeline ignorée') else ''))
        raised.clear()
        out[field] = {'text': res.get('prompt') if res.get('prompt') is not None else value,
                      'translated': bool(res.get('translated')),
                      'enriched': bool(res.get('enriched')),
                      'styled': bool(res.get('styled')),
                      'style_missing': bool(res.get('style_missing')),
                      'references': bool(res.get('reference_context')),
                      'rag': bool(res.get('rag')),
                      'from': res.get('input_lang') or '',
                      'to': routing.get('input_pivot') or '',
                      'reason': reason,
                      'error': error,
                      'model': model or '',
                      'translator': res.get('translator') or '',
                      # Les traducteurs passés avant celui qui a répondu (2026-12-22, la bascule).
                      'relays': [one['model'] for one in res.get('translation_relays') or []]}
    return out, used


def keep_sent(item, sent: dict) -> None:
    """Garde ce qui est parti au modèle dans `prompt_trace[<champ>]['sent']` — par une mise à jour
    ciblée, sans toucher ce que l'ingestion y a écrit (enrichi, mots-clés)."""
    from wama.common.utils.app_metadata import TRACE_FIELD
    if not hasattr(item, TRACE_FIELD):
        return
    trace = dict(getattr(item, TRACE_FIELD, None) or {})
    for field, entry in sent.items():
        trace[field] = {**(trace.get(field) or {}), SENT: entry}
    type(item).objects.filter(pk=item.pk).update(**{TRACE_FIELD: trace})
    setattr(item, TRACE_FIELD, trace)


def sent_entry(item, field: str):
    """L'entrée « sent » gardée pour `field`, ou None."""
    from wama.common.utils.app_metadata import TRACE_FIELD
    entry = ((getattr(item, TRACE_FIELD, None) or {}).get(field) or {}).get(SENT)
    return entry if isinstance(entry, dict) else None


def prompt_for_model(app: str, item, field: str, model_key: str, *, console=None, **kwargs):
    """Ce que la GÉNÉRATION envoie au modèle `model_key` pour `field` : la consigne que le process
    « Consigne » a traitée POUR CE MODÈLE ; sinon (élément sans ligne Consigne, modèle changé
    depuis, lancement borné à la génération) la pipeline commune, comme avant l'adoption — rien ne
    se perd. `kwargs` : ceux de `process_prompt_for` (glossaire…)."""
    entry = sent_entry(item, field)
    if entry and entry.get('model') and str(entry['model']) == str(model_key or ''):
        return entry.get('text')
    from wama.common.utils.app_metadata import effective_prompt, process_prompt_for
    already = bool((getattr(item, f'{field}_processed', '') or '').strip())
    return process_prompt_for(app, field, effective_prompt(item, field), instance=item,
                              user=getattr(item, 'user', None), console=console,
                              model_id=model_key or None,
                              enrich=False if already else None, **kwargs)


def instruction_step():
    """La GLU du process « Consigne », au contrat du squelette (`glu(item, ctx) -> dict`)."""

    def step(item, ctx):
        from wama.common.services.revisions import text_fingerprint
        sent, used = process_instruction(item, ctx, console=ctx.console)
        keep_sent(item, sent)
        if not sent:
            label = 'Aucune consigne'
        else:
            # Une étape du harnais se dit si UNE consigne l'a reçue ; la traduction, celle de la
            # première traduite (ou l'échec, qui prime : il ne doit pas passer inaperçu).
            entries = list(sent.values())
            failed = next((e for e in entries if e['error']), None)
            translated = next((e for e in entries if e['translated']), None)
            steps = (['non traduite (traduction impossible)'] if failed
                     else [f"traduite {translated['from'] or '?'} → {translated['to'] or '?'}"]
                     if translated else [])
            steps += [word for flag, word in HARNESS_STEPS if any(e.get(flag) for e in entries)]
            label = ', '.join(steps) if steps else 'envoyée telle quelle'
        ctx.progress(100, 'Terminé')
        return {'fields': {}, 'models': used, 'label': label,
                'output_fingerprint': text_fingerprint(
                    '\n'.join(f"{k}={e['text']}" for k, e in sorted(sent.items()))),
                'eta': instruction_eta(item)[:3]}

    return step


def instruction_result(item):
    """Le résultat LISIBLE de la Consigne (`ProcessSpec.result`, en markdown) : pour chaque consigne
    gardée, ce qui est parti au modèle et si elle a été traduite. None tant que rien n'est gardé."""
    from wama.common.utils.app_metadata import prompt_targets
    lines = []
    for tgt in prompt_targets(item._meta.app_label):
        entry = sent_entry(item, tgt['field'])
        if not entry:
            continue
        if entry.get('translated'):
            how = (f"traduite {entry.get('from') or '?'} → {entry.get('to') or '?'}"
                   + (f" par `{entry['translator']}`" if entry.get('translator') else '')
                   + (" (après " + ', '.join(f'`{key}`' for key in entry['relays'])
                      + ", qui n'ont pas répondu)" if entry.get('relays') else ''))
        elif entry.get('error'):
            how = f"non traduite — traduction impossible ({entry['error']})"
        else:
            how = 'non traduite (le modèle comprend sa langue)'
        how += ''.join(f', {word}' for flag, word in HARNESS_STEPS if entry.get(flag))
        lines.append(f"**{tgt['field']}** — {how}"
                     + (f" — pour `{entry['model']}`" if entry.get('model') else '')
                     + f"\n\n> {str(entry.get('text') or '').strip() or '—'}")
    return '\n\n'.join(lines) or None
