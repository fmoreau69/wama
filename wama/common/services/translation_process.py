"""Le process « Traduction » d'une card — commun aux apps qui rendent un TEXTE dans une langue
de sortie (2026-12-21, décision de Fabien : « on aligne » ; le traducteur du Describer en est le
premier adopteur).

Le patron est celui des process communs « Sortie » (`output_process`) et « OCR » (`ocr_process`) :
une brique, une GLU au contrat du squelette, que l'app déclare comme un process de son pipeline.
Un process À PART, pas un réglage de la « Sortie » : la Sortie convertit des FICHIERS (image,
vidéo, son) sans modèle, la traduction appelle un modèle de langage sur un texte — deux
ressources, deux relances indépendantes (le précédent du transcriber : nivellement et débruitage
sont deux process parce qu'ils ne tiennent pas les mêmes ressources).

    ProcessSpec(TRANSLATION_KEY, label=TRANSLATION_LABEL, depends_on=('describe',),
                eta='common.services.translation_process:translation_eta', …)
    PROCESSES = {…, TRANSLATION_KEY: translate_step('draft_text', 'result_text')}

Ce que la brique tient pour l'app :
  • le process amont RÉDIGE dans `source_field` (la langue que son modèle sait écrire) ; ce
    process écrit `output_field` dans la langue de sortie de la card (`language_field`) ;
  • la langue du texte rédigé est DÉTECTÉE (`text_language.detect_text_language`) : déjà dans la
    langue de sortie, il passe tel quel, sans appel ;
  • le traducteur est celui du select de la card (`model_field`) — sous « auto », tiré ICI pour la
    paire de langues que l'étape vient de lire (curseur rapide/qualité compris ; le select est
    `silent`, le lancement ne le tire pas — 2026-12-25), à défaut le tirage commun de la tâche
    `translation` pour le compte (`translator.drawn_translator`). Nommé à la ROUTE et à la
    LIGNE du process (`ctx.ensure_model`, `models`) : sa durée s'apprend sous lui ;
  • un échec fait échouer la ligne EN LE DISANT ; le texte rédigé reste, la traduction se rejoue
    seule.
"""
import logging

logger = logging.getLogger(__name__)

#: Clé du process dans le pipeline d'une app, et libellé de sa ligne sur la card.
TRANSLATION_KEY = 'translate'
TRANSLATION_LABEL = 'Traduction'


def translator_param(**overrides) -> dict:
    """Surcouche STANDARD du select du TRADUCTEUR d'une card (`derive_from_model`, le patron
    d'`auto_model.intent_param`) : les modèles de la tâche `translation` au catalogue, « auto » en
    tête (tiré à l'étape pour le compte et la paire, curseur compris), les distants que le profil ouvre.
    Deux process le lisent — la « Traduction » de sortie et la « Consigne » amont ; l'app passe ses
    `dom_id`, `stales` (le process qui l'emploie) et `help_source`.

    « auto » `silent` (2026-12-25, Fabien : « tout ça est appliqué par cards ? ») : le traducteur se
    tire pour la PAIRE de langues (`select_model(item_group=)`), et la langue du texte n'est lue
    qu'à l'étape (`detect_text_language`) — le lancement ne la connaît pas. Tiré au lancement
    (`launch_key`), il était retenu sans la paire et l'étape jouait ce tirage. Laissé à l'étape,
    il se tire pour la paire qu'elle a lue ; la prévision sous le select se tait, comme pour tout
    tirage qui dépend de ce que porte chaque élément (`auto_model.forecast_is_silent`)."""
    base = dict(
        type="select", label="Modèle de traduction", icon="fa-language", chip=True,
        options_source="catalog", options_query={"task": "translation"},
        options_auto="silent", options_cloud=True,
        help_fallback={"auto": "Choisi au moment de traduire, selon les notes du modèle sur la paire "
                               "de langues du texte : un modèle local, ou distant si votre profil "
                               "autorise le cloud."},
    )
    base.update(overrides)
    return base


def translation_eta(item):
    """L'ETA du process (`ProcessSpec.eta`) : une clé par app, la taille d'un élément — la durée
    d'une traduction tient au modèle, appris sous lui (premier modèle de la ligne)."""
    return f'{item._meta.app_label}:{TRANSLATION_KEY}', 1.0, 'item', None, 0.0


def translator_for(item, ctx, model_field: str, pair: str = '') -> str:
    """La clé du traducteur de CE lancement : celle que la card désigne, ou sous « auto » le tirage
    du select pour la paire (`launch_model_choice` : un select `silent` n'a rien retenu au lancement,
    il se tire ici avec `item_group`), à défaut le tirage commun de la tâche pour le compte. Tiré,
    il passe au suivant s'il ne répond pas ; désigné, il échoue en le
    disant (`translator_chosen`, `TranslatorService.relay` — la règle de tout modèle choisi) ; la
    ligne nomme celui qui a répondu. `pair` (2026-12-25) : la paire de la traduction
    (`measures.translation_group`) — le tirage classe sur ses phrases (`select_model(item_group=)`)."""
    from wama.common.utils.auto_model import is_auto, launch_model_choice
    from wama.common.utils.translator import drawn_translator, pair_fallback_said
    requested = (getattr(item, model_field, '') or 'auto') if model_field else 'auto'
    grouped = {'item_group': pair} if pair else {}
    key = (launch_model_choice(requested, app_id=ctx.app_id, field=model_field, item=item,
                               ctx=ctx, fallback='', **grouped) if model_field else '')
    if not key or is_auto(key):
        # Le tirage de la tâche, hors select : son repli de paire se DIT aussi à la console de la card
        # (décision 5 de Fabien, 2026-12-25 — le tirage du select le dit déjà, `resolve_model_choice`).
        heard = {}
        key = drawn_translator(getattr(item, 'user', None), report=heard,
                               **({'pair': pair} if pair else {}))
        said = pair_fallback_said(pair, heard)
        if said:
            ctx.console(said)
    return key


def translator_chosen(item, model_field: str) -> bool:
    """La card DÉSIGNE-t-elle son traducteur (un modèle, pas « auto ») ? Ce que lit
    `TranslatorService(relay=…)` : un traducteur choisi ne passe pas seul au suivant."""
    from wama.common.utils.auto_model import is_auto
    value = (getattr(item, model_field, '') or '') if model_field else ''
    return bool(value) and not is_auto(value)


#: Part de la parole qu'une AUTRE langue doit tenir pour qu'un texte se traduise quand même (posée, pas
#: mesurée) : en deçà, c'est un mot étranger ou un passage trop court pour être bien reconnu.
OTHER_LANGUAGE_SHARE = 0.05


def _other_language(shares: dict, target: str) -> bool:
    """`shares` (`{langue: poids}`) porte-t-il une autre langue que `target`, assez pour compter ?"""
    from wama.common.utils.model_capabilities import language_base
    foreign = sum(weight for lang, weight in shares.items() if language_base(lang) != language_base(target))
    return foreign > OTHER_LANGUAGE_SHARE * (sum(shares.values()) or 1.0)


def translate_step(source_field: str, output_field: str, *, language_field: str = 'output_language',
                   model_field: str = 'translation_model', shares_of=None):
    """La GLU du process de traduction, au contrat du squelette (`glu(item, ctx) -> dict`).

    `source_field` : le champ texte que l'amont a RÉDIGÉ ; `output_field` : le champ texte rendu
    dans la langue de sortie ; `language_field` : le réglage de la langue de sortie ;
    `model_field` : le select du traducteur (« auto » par défaut) ; `shares_of(élément)` : la part de chaque
    langue du texte, quand l'app la connaît — lu d'un bloc, un texte qui en mêle deux n'en dit qu'une, et
    resterait à moitié non traduit. Un élément rédigé avant
    l'adoption du process n'a pas de texte rédigé : son texte rendu en tient lieu."""

    def step(item, ctx):
        from wama.common.services.revisions import text_fingerprint
        from wama.common.utils.model_capabilities import language_base
        from wama.common.utils.text_language import detect_text_language
        source = (getattr(item, source_field, '') or '').strip() or (
            getattr(item, output_field, '') or '').strip()
        if not source:
            return {'fields': {output_field: ''}, 'label': 'Rien à traduire',
                    'output_fingerprint': text_fingerprint('')}
        target = (getattr(item, language_field, '') or '').strip()
        found = detect_text_language(source)
        # `zh-cn` au select, `zh` à la détection : une même langue (`language_base`, 2026-12-31).
        same = bool(found) and language_base(found) == language_base(target)
        if same and target and shares_of is not None and _other_language(shares_of(item) or {}, target):
            same, found = False, ''
        if not target or target == 'auto' or same:
            ctx.console(f"Traduction : texte déjà en « {found or target or '?'} » — rien à traduire")
            return {'fields': {output_field: source},
                    'label': f"déjà en {found or target}" if (found or target) else 'langue gardée',
                    'output_fingerprint': text_fingerprint(source)}
        from wama.common.catalog.measures import translation_group
        key = translator_for(item, ctx, model_field, pair=translation_group(found, target))
        ctx.ensure_model(key, room=False)   # servi hors du worker : Ollama hôte ou distant
        ctx.console(f"Traduction {found or 'langue détectée par le modèle'} → {target} : {key}")
        ctx.progress(10)
        from wama.common.utils.preview_utils import publish_partial_text
        from wama.common.utils.translator import TranslatorService
        result = TranslatorService(model=key, user=getattr(item, 'user', None),
                                   relay=not translator_chosen(item, model_field)).translate(
            source, found or 'auto', target,
            on_chunk=lambda text: publish_partial_text(ctx.app_id, item.pk, text))
        if not result.get('ok'):
            raise RuntimeError(f"Traduction impossible : {result.get('error') or 'réponse vide'}")
        used = result.get('model') or key
        for one in result.get('relays') or []:
            ctx.console(f"↪ {one['model']} n'a pas répondu ({one['error']}) — traduit par {used}")
        ctx.progress(100, 'Terminé')
        return {'fields': {output_field: result['text']}, 'models': [used],
                'label': f"{found or '?'} → {target}",
                'output_fingerprint': text_fingerprint(result['text']),
                'eta': translation_eta(item)[:3]}

    return step
