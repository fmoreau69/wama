"""
WAMA Common — LLM utilities
Shared Ollama client for use in Celery workers (transcriber, describer, ...).
"""

import json
import logging
import re
from typing import Optional

logger = logging.getLogger(__name__)

#: Le fournisseur a répondu, mais sans texte. Un motif NOMMÉ, parce qu'un appelant le distingue
#: d'une panne : l'assistant le traite comme une réponse vide (un nouvel essai), pas comme une
#: erreur — gpt-oss sur Albert range parfois son appel d'outil NATIF dans le raisonnement et
#: rend un `content` vide (mesuré le 2026-10-10).
#: Le même fait chez OLLAMA depuis le 2026-12-21 (revérification) : il rendait son propre texte,
#: que ni l'assistant (`assistant_engine._llm_call`) ni `llm_gateway_check` ne reconnaissaient — une
#: réponse vide d'un modèle LOCAL y finissait en erreur 502 au lieu d'un nouvel essai sans
#: raisonnement. Mesuré le jour même : gemma4:12b raisonne jusqu'au bout de sa fenêtre
#: (`done_reason: length`) et n'écrit rien. Le banc du code le lit aussi (`code_bench.spent_budget`).
EMPTY_RESPONSE_ERROR = "LLM returned empty response"

#: La température des tâches SANS réglage — mise en forme, résumé, cohérence, traduction de
#: prompt, enrichissement : un résultat stable d'une fois sur l'autre. 0,3, la valeur qu'elles
#: recevaient toutes jusqu'au 2026-10-21 par le défaut d'`ollama_chat`. Ce défaut est devenu « celle
#: du modèle » (décision de Fabien : le modèle porte sa température, l'utilisateur la règle là où
#: il choisit le modèle) ; une tâche qui n'a pas de réglage la donne donc elle-même, ici nommée.
STEADY_TEMPERATURE = 0.3


def get_describer_model(content_type: str, output_style: str) -> str:
    """
    Return the Ollama model name to use for a given (content_type, output_style) pair.

    Le TIER exprime une INTENTION ; le modèle est résolu par le catalogue, jamais nommé ici :
      image   → exige `completion` + `vision`      (aucun plafond VRAM)
      heavy   → meeting, scientific, coherence     (aucun plafond)
      default → detailed, audio, video             (≤ 16 Go)
      fast    → summary, bullet_points             (≤ 8 Go)

    Ordre de résolution : réglage explicite (`settings.DESCRIBER_LLM_MODELS`, qui ÉPINGLE et
    court-circuite) → `select_model()` sur le catalogue (VRAM libre, préférence aux modèles
    déjà chargés) → repli Ollama direct. Aucun nom de modèle n'est codé en dur : les tables
    figées d'avant le 2026-08-04 auraient toutes désigné un modèle absent après le passage de
    qwen3.5 à qwen3.6.
    """
    from django.conf import settings
    models: dict = getattr(settings, 'DESCRIBER_LLM_MODELS', {})
    # `or`, PAS le défaut de `.get()` : depuis que les clés existent avec une valeur VIDE,
    # `models.get('default', '<nom>')` renvoie '' et le repli ne s'applique jamais — un nom de
    # modèle vide partirait jusqu'à l'appel Ollama.
    default = models.get('default') or ''

    # Le TIER reste déclaratif — classer la tâche est une décision métier légitime.
    # Ce qui change : le tier ne désigne plus un NOM figé, il exprime une INTENTION que le
    # catalogue résout selon les ressources réellement disponibles.
    # `completion` est exigé PARTOUT : sans lui, la sélection retenait bge-m3 — un modèle
    # d'EMBEDDING, incapable de générer du texte — parce que la découverte Ollama étiquette
    # embeddings et modèles de chat sous le même `ModelType.LLM`. Le drapeau vient désormais
    # des capacités déclarées par Ollama.
    if content_type == 'image':
        # Un modèle qui VOIT : celui de la sonde commune (2026-12-07, `vision_probe.vision_model`,
        # le seul point de résolution) — le repli « sans exigence » ci-dessous rendait ici un
        # modèle de texte quand aucun ne déclarait la vision. Un réglage explicite reste premier.
        if models.get('image'):
            return str(models['image'])
        from wama.model_manager.services.vision_probe import vision_model
        return vision_model('image')
    if output_style in ('meeting', 'scientific'):
        tier, exige = 'heavy', ['completion']
    elif output_style in ('summary', 'bullet_points'):
        tier, exige = 'fast', ['completion']
    else:
        tier, exige = 'default', ['completion']

    # Un réglage explicite (env/settings) reste PRIORITAIRE : une spécificité se déclare,
    # elle ne se devine pas. On ne consulte le catalogue que si l'exploitant n'a rien imposé.
    impose = models.get(tier)
    if impose:
        return str(impose)

    choisi = _llm_par_catalogue(tier, exige)
    if choisi is None and exige:
        # Dégradation HONNÊTE : aucun modèle du catalogue ne déclare la capacité demandée.
        # C'est le cas de `vision` — la découverte Ollama refuse volontairement de l'affirmer
        # (`/api/tags` ne dit pas si un modèle est multimodal). Plutôt que de rendre une chaîne
        # vide, on retombe sur une sélection sans exigence, en le TRAÇANT.
        # Correctif de fond : peupler la capacité `vision` via `model_manager/services/
        # vision_probe.py`, qui sait tester un modèle — non fait ici, hors périmètre.
        logger.info("[llm_utils] aucun modèle ne déclare %s ; repli sans exigence (tier %s)",
                    exige, tier)
        choisi = _llm_par_catalogue(tier, None)
    return str(choisi or default or _dernier_recours())


# ── Le modèle de langage qu'un select de CARD désigne (2026-10-13) ─────────────────────────────
# Le select `llm_model` d'une app (describer, reader) porte une clé de catalogue ou « auto ». Une
# clé désigne un modèle LOCAL (Ollama) : ces aides ne portent pas la clé d'un utilisateur, un
# distant posé par un autre chemin est donc REFUSÉ en le disant plutôt que parti avec la clé de
# l'instance ; et un modèle désigné qui ne répond pas est une erreur dite, jamais un repli muet
# (règle du transcriber). Sortie du describer (`backends/model_choice.py`) quand le reader en a eu
# besoin : une seule lecture pour toutes les apps.

def designated_local_model(key: str, role: str = 'langage', owner: str = 'Cette application') -> str:
    """Le nom Ollama d'une clé `ollama:<nom>` ; `ValueError` pour toute autre source."""
    from wama.common.utils.model_keys import split_key
    source, model_id = split_key(key)
    if source != 'ollama' or not model_id:
        raise ValueError(f"Modèle de {role} « {key} » : {owner} n'appelle que des modèles "
                         "locaux (Ollama) pour ce rôle.")
    return model_id


def card_llm(key: str, auto=None, owner: str = 'Cette application', *, app_id: str = None,
             field: str = 'llm_model'):
    """`(nom, fournisseur)` du modèle de langage qu'une card demande : sous « auto », `auto()`
    (le comportement propre à l'app — un tier, le défaut du funnel…) et le fournisseur du réglage
    global ; sinon le modèle désigné — chez Ollama, ou chez son fournisseur DISTANT quand le select
    `field` de `app_id` ouvre les distants (`options_cloud`, 2026-12-10). L'appel passe alors par le
    compte de la card (`user` des aides : sa clé, son plafond, la porte de confidentialité).
    Le tirage « auto » pour le compte se fait AVANT (`card_llm_key`)."""
    from wama.common.utils.auto_model import is_auto
    if is_auto(key):
        return (auto() if auto else ''), None
    if app_id and _opens_cloud(app_id, field):
        from wama.common.utils.model_keys import split_key
        source, model_id = split_key(key)
        if source and source != 'ollama' and model_id:
            return model_id, source
    return designated_local_model(key, 'langage', owner), 'ollama'


def _opens_cloud(app_id: str, field: str) -> bool:
    """Le select `field` de `app_id` propose-t-il les modèles distants (`options_cloud`) ?"""
    from wama.common.utils.auto_model import named_catalog_field
    return bool((named_catalog_field(app_id, field) or {}).get('options_cloud'))


def card_llm_key(key: str, *, app_id: str, item=None, user=None, field: str = 'llm_model',
                 relieve: bool = True) -> str:
    """La clé que le select de modèle de langage `field` d'une card vaut AU LANCEMENT : une clé
    désignée telle quelle ; sous « auto », le modèle que le tirage COMMUN du select retient pour le
    compte de la card — local, ou distant quand son profil l'ouvre (`drawn_llm`, aligné le
    2026-12-12) ; « auto » quand ce tirage ne rend rien, que la règle de l'app tranche (`card_llm`).
    `relieve=False` : le tirage d'une LECTURE, sans le relais « cloud si WAMA est saturé »
    (`auto_model.launch_key`, 2026-12-24)."""
    from wama.common.utils.auto_model import is_auto
    if not is_auto(key):
        return key
    owner = user if user is not None else getattr(item, 'user', None)
    return drawn_llm(owner, app_id=app_id, field=field, item=item, relieve=relieve) or key or 'auto'


def card_llm_choice(item, *, app_id: str, ctx=None, user=None, field: str = 'llm_model',
                    owner: str = 'Cette application', auto=None, requested=None) -> tuple:
    """`(clé, nom, fournisseur)` du modèle de langage d'une card — UNE lecture pour toutes les apps
    (2026-12-13 : le transcriber, le reader et le describer l'écrivaient chacun, le describer avec une
    autre règle d'attente). Dans un process (`ctx`), la clé du LANCEMENT (`ctx.setting_model` : tirée
    une fois pour toutes ses étapes, celle sur laquelle le squelette a choisi leur file) ; hors
    process (un geste de page), le tirage pour `user` (le compte de la card par défaut). Le modèle se
    nomme à la ligne du process et à la route (`ctx.ensure_model`) : un Ollama retiré fait échouer la
    tâche en le disant (2026-12-13) ; servi hors du worker, il n'attend pas la carte (`room=False`,
    ROUTE §10.6, bloc du 2026-12-12, point 6).
    `requested` (2026-12-15) : hors process, la valeur du select quand elle n'est pas encore sur une
    card — celle du volet, que le geste envoie (« ✍️ Écrire les paroles »)."""
    if ctx is not None:
        key = ctx.setting_model(field)
    else:
        key = card_llm_key(requested or getattr(item, field, '') or 'auto', app_id=app_id,
                           item=item, user=user, field=field)
    model, provider = card_llm(key, auto=auto, owner=owner, app_id=app_id, field=field)
    if ctx is not None and provider is not None:
        ctx.ensure_model(llm_catalog_key(model, provider), room=provider != 'ollama')
    return key, model, provider


def drawn_llm(user, *, app_id: str = None, field: str = 'llm_model', item=None,
              task: str = '', report: dict = None, exclude=(), relieve: bool = True,
              item_group: str = '') -> str:
    """La clé de catalogue du modèle de langage qu'un process tire sous « auto » POUR `user` — le
    tirage COMMUN (`resolve_model_choice`, celui de l'assistant et de la prévision) ; un distant quand
    son profil ouvre le tirage automatique au cloud (`allowed_cloud_keys(automatic=True)` : niveau, plafond
    d'hébergement, clés posées — la sienne, ou la clé d'instance PARTAGÉE). Dans une app dont un
    select choisit le modèle de langage (`app_id`, `field`), c'est ce select qui DÉCLARE l'ouverture
    (`declared_cloud_keys` : son `options_cloud`) — un seul lieu de vérité pour ce que le select
    propose et ce que « auto » tire. '' pour un visiteur non connecté ; sans select, aussi sans
    distant ouvert ou quand le tirage retient un modèle LOCAL (le funnel local décide) — sous un
    select, voir ci-dessous ; sans compte (`user=None`), voir la fin.

    POURQUOI (lot #3871, 2026-12-10) : le résumé et la cohérence du transcriber appelaient Ollama en
    local quel que soit le profil — l'option « cloud souverain » de l'utilisatrice n'était jamais lue,
    et la cohérence attendait la carte pour un modèle qui pouvait tourner ailleurs. Le reader et le
    describer (même jour) : leur « auto » restait local, distants jamais proposés.

    ALIGNÉ le 2026-12-12 (décision de Fabien, « il faut aligner ») : sous un select DÉCLARÉ
    (`app_id`), « auto » est le tirage commun de CE select — domaine, curseur de la card, distants
    que le profil ouvre —, qu'il retienne un modèle LOCAL ou distant : la règle de la glu générée
    (`codegen/tasks_gen.settings_and_draw_lines`) et de la prévision affichée sous le select. Avant,
    un tirage local était écarté au profit de la règle propre de l'app (un tier par style au
    describer, le modèle par défaut au reader et au transcriber) — une règle que ni la prévision
    ni une app générée ne connaissaient. Cette règle ne reste que le REPLI d'un tirage vide
    (catalogue muet). Sans select (`app_id` vide), rien ne change : un distant ou ''.
    Le tirage lit LUI-MÊME l'ouverture du select (2026-12-14) : la passer ici en était une copie, qui
    privait le modèle de langage d'une card de la bascule « cloud si WAMA est saturé »
    (`resolve_model_choice` ne la joue que pour l'ouverture qu'il lit).

    `task` (2026-12-20, décision de Fabien : « remplace DEFAULT_MODEL par le tirage commun ») : le
    modèle d'une TÂCHE de langage tiré pour `user` hors de tout select — le traducteur commun
    (`translator.TranslatorService`, tâche `translation`). Le même tirage, borné à la tâche, avec
    les distants que le profil ouvre (au niveau « cloud si WAMA est saturé », ceux qu'il ouvre quand
    le local tiré est saturé) ; un généraliste n'y entre qu'avec une note pour la tâche
    (`model_selector._secondary_task_readings`), et la mesure WAMA qui classe est celle de la tâche
    (sa famille, `measures.TASK_FAMILIES`, lue par `select_model`). Il rend le modèle retenu LOCAL compris — aucun
    funnel local ne décide d'une tâche —, '' quand le catalogue n'en propose aucun. `report` (le
    tirage d'une tâche) : rempli par le sélecteur — étage, phrase, modèles considérés —, ce que la
    photo des tirages lit (`draw_snapshot`, famille `service`) ; un tirage qui lève y laisse `error`.
    `exclude` (2026-12-22, tirage d'une tâche) : les clés déjà essayées, que le sélecteur écarte
    (`select_model(exclude=)`) — le RELAIS d'un service qui bascule jusqu'à un modèle qui répond,
    comme celui de l'assistant (`assistant_engine._failover_target`).
    `relieve=False` (2026-12-24, sous un select) : le tirage d'une LECTURE (`launch_key`) — sans le
    relais « cloud si WAMA est saturé », qui est la décision d'un lancement et se dit à la console
    de la card.
    `user=None` (2026-12-24, décision de Fabien : « ILaaS pour une utilisation par le système ») : le
    tirage du SYSTÈME — un service, une card sans propriétaire —, avec les distants qu'il ouvre
    (`cloud_models.allowed_cloud_keys(None)`, les clés d'instance partagées), sous un select comme
    hors select ; un visiteur non connecté, lui, ne tire rien.
    `item_group` (2026-12-25, tirage d'une tâche — décision de Fabien : « la comparaison devrait se
    faire par couple de langues ») : le groupe d'items de la note de la tâche sur lequel classer
    d'abord — la paire d'une traduction (`measures.translation_group`, `select_model(item_group=)`)."""
    if user is not None and not getattr(user, 'is_authenticated', False):
        return ''
    try:
        from wama.common.utils.auto_model import AUTO, is_auto, resolve_model_choice
        if app_id:
            # Les affinages (`requires: completion`) et les distants sont DÉCLARÉS au select
            # (`options_resolution`, `options_cloud`) : le tirage et la prévision les lisent au même lieu.
            key = resolve_model_choice(AUTO, app_id=app_id, field=field, item=item, user=user,
                                       **({} if relieve else {'saturation_keys': ()}))
            return '' if is_auto(key) else str(key)
        from wama.model_manager.services.cloud_models import allowed_cloud_keys
        cloud = allowed_cloud_keys(user, automatic=True)
        if task:
            # Le niveau « cloud si WAMA est saturé » : ses distants n'entrent que si le local tiré est
            # saturé (`relieved_by_cloud`) — passés ici, puisque le domaine n'est pas un select qui les
            # déclare (revérification du 2026-12-20).
            from wama.model_manager.services.cloud_models import saturation_cloud_keys
            key = resolve_model_choice(AUTO, spec={'task': task}, cloud_keys=list(cloud or []),
                                       saturation_keys=saturation_cloud_keys(user),
                                       user=user, fallback='',
                                       **({'report': report} if report is not None else {}),
                                       **({'exclude': list(exclude)} if exclude else {}),
                                       **({'item_group': item_group} if item_group else {}))
            return '' if is_auto(key) else str(key or '')
        if not cloud:
            return ''
        key = resolve_model_choice(AUTO, spec={'model_type': 'llm'}, requires=['completion'],
                                   cloud_keys=cloud, user=user)
        return key if key in set(cloud) else ''
    except Exception as exc:
        logger.debug('[llm_utils] tirage du modèle de langage indisponible', exc_info=True)
        if report is not None:
            # L'appelant retombe sur son repli ; la photo des tirages, elle, doit voir que le tirage a
            # levé (revérification du 2026-12-20 : il ressemblait à un repli voulu).
            report['error'] = f'{type(exc).__name__}: {exc}'
        return ''


def llm_catalog_key(model: str, provider) -> str:
    """La clé de catalogue d'un modèle de langage appelé — ce que la ligne d'exécution du process
    retient (`models`). '' quand le fournisseur n'est pas dit (le réglage global décide)."""
    if not model or not provider:
        return ''
    from wama.common.utils.model_keys import catalog_key
    return catalog_key(model, provider)


def llm_of_key(key: str) -> tuple:
    """`(nom, fournisseur)` d'une clé de catalogue de modèle de langage — `('', None)` pour une clé
    vide (le funnel décide, comme avant)."""
    from wama.common.utils.model_keys import split_key
    source, model_id = split_key(key or '')
    return (model_id or '', source or None) if key else ('', None)


def chat_for_user(messages: list, *, model=None, provider=None, user=None,
                  num_predict: Optional[int] = None, think: Optional[bool] = None,
                  timeout: Optional[float] = None, temperature: Optional[float] = None,
                  seed: Optional[int] = None, top_p: Optional[float] = None,
                  num_ctx: Optional[int] = None):
    """L'appel des aides de haut niveau (résumé, compte-rendu, cohérence, juge des lectures) et
    des apps qui tiennent un modèle de langage par `(nom, fournisseur)` (`card_llm`) : un modèle
    DISTANT et un utilisateur connu passent par `chat_with_catalog_model` — la voie des clés de
    catalogue (source déclarée `llm`, SA clé, son plafond, la porte de confidentialité ; jamais la
    clé de l'instance pour lui) ; le reste par `llm_chat`, le fournisseur vide laissant le réglage
    global décider, comme avant. Signature explicite (cf. `chat_with_catalog_model`) ; `num_ctx`
    (la fenêtre du cache KV) n'a de sens que pour Ollama."""
    call = {'num_predict': num_predict, 'think': think, 'timeout': timeout,
            'temperature': temperature, 'seed': seed, 'top_p': top_p}
    if user is not None and provider not in (None, 'ollama'):
        if model:
            return chat_with_catalog_model(llm_catalog_key(model, provider), messages, user=user,
                                           **call)
        from wama.model_manager.services.cloud_models import CloudAccessRefused
        try:                              # le modèle par défaut de la source, pour SON compte
            return chat_with_source(provider, None, messages, user=user, **call)
        except CloudAccessRefused as refused:
            return None, f'{refused} ({CALL_NOT_SENT_TEXT})'
    call['num_ctx'] = num_ctx
    return llm_chat(messages, model=model, provider=provider,
                    **{k: v for k, v in call.items() if v is not None})


def ollama_catalog_key(name: str) -> str:
    """La clé de catalogue d'un modèle Ollama nommé — ce qu'une ligne d'exécution retient."""
    return f'ollama:{name}' if name else ''


def modele_par_defaut() -> str:
    """
    Modèle LLM à utiliser quand l'appelant n'en impose aucun — résolu, jamais figé.

    C'est LE point unique de résolution : les fonctions de ce module prennent `model=''` par
    défaut et passent ici. Avant, chacune portait `model: str = 'qwen3.5:9b'` — six noms en dur
    qui auraient tous désigné un modèle absent dès l'installation de qwen3.6.
    """
    return _llm_par_catalogue('default', ['completion']) or _dernier_recours()


def _dernier_recours(required=None) -> str:
    """
    Repli quand le catalogue ne rend rien — **sans nom de modèle en dur**.

    Un nom figé ici pourrit : il désigne un modèle que la prospection remplacera (qwen3.5 →
    qwen3.6) et l'appel partira vers un modèle absent. On interroge donc Ollama directement,
    qui sait ce qui est réellement installé, et on prend le premier modèle capable de
    complétion.

    Si Ollama ne répond pas non plus, on retourne '' : l'appel échouera avec un message clair
    (« modèle vide ») au lieu de réclamer un modèle fantôme et de faire croire à une panne
    Ollama. Échouer lisiblement vaut mieux qu'échouer ailleurs.

    `required` (2026-12-06) : les capacités EXIGÉES au-delà de la complétion (`vision`) — le modèle
    rendu doit les avoir, lues dans la liste même (`/api/tags` porte `vision` — c'est `audio` qu'il
    tait, `model_registry._ollama_fiche`) ; aucun → ''. Un repli qui les ignorait envoyait des
    images à un modèle qui ne les voit pas. ⚠ Un dernier recours : le plafond de VRAM du tier n'y
    est pas appliqué (le catalogue, lui, l'applique).
    """
    extra = [c for c in (required or ()) if c != 'completion']
    try:
        import requests
        from .ollama_host import ollama_base, ollama_kwargs
        r = requests.get(f"{ollama_base()}/api/tags", **ollama_kwargs(timeout=5))
        r.raise_for_status()
        modeles = r.json().get('models', [])
        if extra:
            return next((m.get('name', '') for m in modeles
                         if set(extra) <= set(m.get('capabilities') or ())), '')
        for m in modeles:
            if 'embedding' not in (m.get('capabilities') or []):
                return m.get('name', '')
        return modeles[0].get('name', '') if modeles else ''
    except Exception:
        logger.warning("[llm_utils] ni catalogue ni Ollama : aucun modèle résoluble")
        return ''


#: Plafond VRAM indicatif par tier, en Go. `fast` doit rester petit pour la latence ;
#: `heavy` a droit à tout ce qui tient. Ce sont des bornes, pas des noms de modèles —
#: elles survivent au remplacement de qwen3.5 par qwen3.6 sans être modifiées.
_PLAFOND_TIER = {'fast': 8.0, 'default': 16.0, 'heavy': None, 'image': None}


def modele_par_tier(tier: str = 'default', exige=None, priority=None,
                    prefer_loaded: bool = True) -> str:
    """
    Résolution PUBLIQUE d'un tier (`heavy`/`default`/`fast`) — même mécanique que
    `modele_par_defaut`, avec exigences et préférences en plus. Adoptée par la surface
    CHAT de l'assistant (2026-08-12, rôles → tiers) en remplacement de sa table de tags
    `_OLLAMA_MODEL_MAP`, morte au remplacement qwen3.5→qwen3.6 :
      - `priority=['coder']` exprime « un modèle code de préférence » (rôle debug) sans
        épingler un tag ;
      - `prefer_loaded=False` exprime une intention de GABARIT explicite (le rôle 'dev'
        du chat veut le tier heavy, pas le petit modèle déjà chargé).
    """
    return (_llm_par_catalogue(tier, list(exige or ['completion']), priority=priority,
                               prefer_loaded=prefer_loaded)
            or _dernier_recours(exige))


def _llm_par_catalogue(tier: str, exige, priority=None, prefer_loaded: bool = True):
    """
    Résout un tier via `select_model()` — brique VRAM-aware du model_manager.

    `prefer_loaded=True` porte la demande centrale : à qualité comparable, privilégier un
    modèle DÉJÀ en mémoire plutôt que d'imposer un déchargement/rechargement. Le signal vient
    de `/api/ps`, remonté dans le catalogue par `model_registry._ollama_charges()`.
    `priority`/`prefer_loaded` : passe-plats déclaratifs de `modele_par_tier` (chat).

    Best-effort : toute panne (catalogue vide, model_manager indisponible) retourne None et
    l'appelant retombe sur le réglage déclaré. Un describer ne doit jamais échouer parce que
    la sélection intelligente est indisponible.
    """
    try:
        from wama.model_manager.services.model_selector import select_model
        m = select_model(
            'ollama',
            model_type='llm',
            requires=exige,
            prefer_loaded=prefer_loaded,
            vram_budget_gb=_PLAFOND_TIER.get(tier),
            priority=priority,
        )
        if m is None:
            return None
        # `model_key` = 'ollama:<nom:tag>' ; les appelants attendent le nom nu.
        return m.model_key.split(':', 1)[1] if ':' in m.model_key else m.name
    except Exception:
        logger.debug("[llm_utils] sélection catalogue indisponible pour le tier %s",
                     tier, exc_info=True)
        return None


def ollama_chat(
    messages: list,
    model: str = '',
    num_predict: int = 2048,
    num_ctx: Optional[int] = None,
    think: bool = True,
    timeout: float = 180.0,
    keep_alive: Optional[str] = None,
    temperature: Optional[float] = None,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    outcome: Optional[dict] = None,
    stream: bool = True,
) -> tuple[Optional[str], Optional[str]]:
    """
    Send a chat request to the local Ollama server.

    Args:
        messages:    List of {"role": ..., "content": ...} dicts.
        model:       Ollama model name.
        num_predict: Max tokens to generate (default 2048).
        num_ctx:     KV cache context window (tokens). If None, Ollama uses the
                     model's default (often 32K–128K), which can require 10–15 GB
                     of VRAM even for small models. Pass an explicit value (e.g.
                     8192) for formatting/short tasks to cap memory usage.
        think:       Enable Qwen3 thinking mode (default True). Set False for
                     deterministic formatting tasks to avoid consuming the
                     token budget on reasoning before the actual answer.
        timeout:     HTTP timeout in seconds (default 180). Use a shorter value
                     (e.g. 30) for non-critical tasks where fast-fail is preferred.
        keep_alive:  Résidence VRAM du modèle APRÈS la réponse (défaut Ollama : 5m).
                     Passer '0' pour décharger immédiatement — impératif pour les
                     passes courtes qui PRÉCÈDENT un gros chargement GPU (ex.
                     enrichissement de prompt avant une diffusion), sinon les
                     poids du LLM squattent la VRAM pendant toute la génération.
        temperature: None = celle du MODÈLE (son fichier de modèle, `recommended_temperature`
                     au catalogue) — rien n'est envoyé. Une tâche sans réglage passe
                     `STEADY_TEMPERATURE`.
        seed, top_p: la graine et le top_p de la card (2026-10-22) — None = rien n'est
                     envoyé (un tirage neuf ; celui du fichier de modèle).
        outcome:     Un dict que l'appel REMPLIT (même contrat que `llm_chat`) : `cut` quand la
                     réponse a atteint `num_predict`, `partial` = le texte DÉJÀ REÇU quand Ollama
                     rend une erreur en cours de route. L'appel se fait alors en FLUX : sans flux,
                     Ollama ne rend que l'erreur, et tout ce que le modèle avait écrit est perdu
                     (2026-12-04, glm-ocr arrêté APRÈS avoir lu la page entière). `timeout` mesure
                     alors un silence, pas la génération entière.
        stream:      Faux : `outcome` se remplit d'un appel D'UN BLOC — `cut`, jamais `partial` — et
                     `timeout` borne la génération ENTIÈRE. Pour qui n'a que faire d'un texte partiel
                     et dont l'appelant attend (la traduction locale, 2026-12-27).
        messages[i]['images']: images base64 d'un message (modèle qui voit) — la sonde de
                     vision passe par ici (`vision_probe`, 2026-10-21).

    Returns:
        (text, None)  on success
        (None, error) on failure
    """
    import httpx

    from .ollama_host import learn_load, measured_load, ollama_base

    # Résolution via la brique : sous WSL2, `127.0.0.1` désigne la VM et non l'hôte Windows où
    # tourne Ollama. Le contournement du proxy, lui, est déjà assuré plus bas par le
    # `trust_env=False` du client httpx (équivalent httpx de `ollama_proxies()`).
    url = f"{ollama_base()}/api/chat"

    # Funnel de résolution — `ollama_chat` est le point de passage de toutes les fonctions de ce
    # module (résumé, cohérence, noms de locuteurs…). Depuis que leurs défauts sont vides plutôt
    # que figés sur un nom, c'est ICI que le catalogue tranche ; sans cette ligne, un appelant
    # qui n'impose rien enverrait `"model": ""` à Ollama.
    model = model or modele_par_defaut()

    # `temperature` : None = celle du MODÈLE, rien n'est envoyé — la même règle que la branche
    # cloud de `llm_chat` (2026-10-21 ; c'était 0,3 imposé, contre l'éditeur de gemma4 et qwen3.5
    # qui publient 1). Un appel qui veut une sortie DÉTERMINISTE la pose (l'OCR à 0.0 —
    # `glm_ocr_backend`), une tâche sans réglage pose `STEADY_TEMPERATURE`.
    options: dict = {}
    if temperature is not None:
        options["temperature"] = temperature
    if seed is not None:
        options["seed"] = int(seed)
    if top_p is not None:
        options["top_p"] = top_p
    # `None` = pas de plafond (défaut d'Ollama) — même contrat que la branche cloud de
    # `llm_chat`, où `None` n'envoie pas `max_tokens`.
    if num_predict is not None:
        options["num_predict"] = num_predict
    if num_ctx is not None:
        options["num_ctx"] = num_ctx

    payload = {
        "model": model,
        "messages": messages,
        "options": options,
        "stream": False,
    }
    if not think:
        payload["think"] = False
    if keep_alive is not None:
        payload["keep_alive"] = keep_alive

    streamed = outcome is not None and stream

    def post():
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            if streamed:
                return _stream_chat(client, url, payload, outcome)
            return client.post(url, json=payload)

    try:
        # Un chargement que l'appel GARDE se mesure à la carte et rend son empreinte au catalogue
        # (`measure_ollama_load`, 2026-10-20) : `/api/ps` sous-compte, et le pilote vu de WSL ne
        # voit rien de l'hôte.
        resp = measured_load(model, post, keep_alive=keep_alive)
        if streamed:
            text, error = resp
            return (text, None) if not error else (None, error)
        if resp.status_code != 200:
            return None, f"Ollama HTTP {resp.status_code}: {resp.text[:200]}"
        reply = resp.json()
        learn_load(model, reply)
        _note_finish(outcome, reply.get('done_reason'))
        text = reply.get("message", {}).get("content", "") or ""
        if not text.strip():
            logger.warning(f"[llm_utils] Ollama returned empty content for model={model}")
            return None, EMPTY_RESPONSE_ERROR
        return text.strip(), None
    except Exception as e:
        logger.error(f"[llm_utils] Ollama error: {e}")
        note_provider_failure('ollama', e, 0.0, None, model)
        return None, local_error_text(model, e)


def local_error_text(model: str, exc) -> str:
    """L'échec d'un appel à Ollama, écrit pour que la règle commune le reconnaisse
    (`network_retry.transient_text_reason`) : le service arrêté, un modèle qui dépasse son délai, sinon le
    type et le message. Jusqu'au 2026-12-27 le seul message partait (« timed out », « Connection
    refused ») : rien ne se relançait, et un Ollama arrêté se comptait au modèle."""
    from .network_retry import LOCAL_DOWN_TEXT, LOCAL_TIMEOUT_TEXT
    kind, detail = type(exc).__name__, str(exc).strip()[:200]
    said = f' ({detail})' if detail else ''
    if kind in ('ConnectError', 'ConnectTimeout'):
        return f'{LOCAL_DOWN_TEXT}{said}'
    if kind in ('ReadTimeout', 'WriteTimeout', 'PoolTimeout'):
        return f'{LOCAL_TIMEOUT_TEXT} ({model} : {detail or kind})'
    return f'{kind}: {detail}' if detail else kind


def _stream_chat(client, url: str, payload: dict, outcome: dict) -> tuple:
    """`(texte, erreur)` d'un appel à Ollama reçu au fil de l'eau ; remplit `outcome` (`ollama_chat`).
    Une erreur — du démon ou de la liaison — garde dans `outcome['partial']` ce qui était arrivé."""
    pieces, error, done = [], None, False
    try:
        with client.stream('POST', url, json={**payload, 'stream': True}) as resp:
            if resp.status_code != 200:
                resp.read()
                return None, f"Ollama HTTP {resp.status_code}: {resp.text[:200]}"
            for line in resp.iter_lines():
                if not line.strip():
                    continue
                data = json.loads(line)
                if data.get('error'):
                    # La même forme qu'hors flux : sans le statut, une panne de la carte en cours de
                    # réponse passait pour une réponse du modèle (relecture à neuf du 2026-12-27).
                    error = f"Ollama HTTP 500: {str(data['error'])[:200]}"
                    break
                pieces.append((data.get('message') or {}).get('content') or '')
                if data.get('done'):
                    done = True
                    _note_finish(outcome, data.get('done_reason'))
                    from .ollama_host import learn_load
                    learn_load(payload.get('model'), data)
        if not (done or error):
            # Clos sans le message de fin : Ollama s'est arrêté en route, ce qui est arrivé n'est pas la
            # réponse (relecture à neuf du 2026-12-27 : la page tronquée passait pour lue).
            from .network_retry import LOCAL_CUT_TEXT
            error = LOCAL_CUT_TEXT
    except Exception as exc:
        error = local_error_text(payload.get('model') or '', exc)
        note_provider_failure('ollama', exc, 0.0, None, payload.get('model') or '')
    text = ''.join(pieces).strip()
    if error:
        logger.error(f"[llm_utils] Ollama error after {len(text)} characters: {error}")
        outcome['partial'] = text
        return None, error
    return (text, None) if text else (None, EMPTY_RESPONSE_ERROR)


def declared_llm_source(provider: str):
    """La source `external_sources` d'un fournisseur DISTANT que `llm_chat` sait appeler, ou None.

    UN FOURNISSEUR EXISTE S'IL EST AU REGISTRE, POINT (chantier 5 de `WAMA_HARNESS.md`, soldé le
    2026-10-11). Jusque-là, `llm_chat` acceptait n'importe quel nom que LiteLLM connaît, avec sa
    table de modèles par défaut (`openai`, `mistral`, `groq`, `gemini`, `grok`, `deepseek`) :
    aucune n'avait de source, donc ni garde « 100 % local », ni clé personnelle, ni clé posée
    sur la page « Sources externes » — et aucune clé n'était configurée nulle part. Un fournisseur
    de plus se DÉCLARE (`ExternalSource`, famille `llm`) : il gagne tout cela d'un coup.
    L'abonnement Claude Code (`claude_cli`) est déclaré mais ne passe pas par LiteLLM."""
    from wama.common import external_sources
    source = external_sources.by_key().get(provider)
    if source is None or source.kind != 'llm' or source.protocol == 'claude_cli':
        return None
    return source


def openai_compatible_source(provider: str) -> str:
    """La source `external_sources` d'un fournisseur qui parle le protocole OpenAI depuis une
    AUTRE adresse que celle d'OpenAI (Albert, ILaaS), ou ''. Le nom du fournisseur EST celui
    de la source.

    DÉRIVÉ du registre (2026-10-07) : c'était une table à la main (`{'albert': 'albert'}`), qu'il
    aurait fallu compléter à chaque fournisseur — un fournisseur déclaré `llm` + `openai` mais
    oublié ici partait chez OpenAI avec sa clé."""
    from wama.common import external_sources
    source = external_sources.by_key().get(provider)
    if source is not None and source.kind == 'llm' and source.protocol == 'openai':
        return source.key
    return ''


#: Réglage Django qui surcharge le modèle par défaut d'un fournisseur.
_DEFAULT_MODEL_SETTINGS = {'albert': 'ALBERT_MODEL'}


def default_cloud_model(provider: str) -> str:
    """Modèle par défaut d'un fournisseur cloud : réglage déclaré, sinon celui de sa source
    (`ExternalSource.default_model`) ; '' pour un fournisseur non déclaré."""
    from django.conf import settings
    from wama.common import external_sources
    setting_name = _DEFAULT_MODEL_SETTINGS.get(provider)
    configured = getattr(settings, setting_name, '') if setting_name else ''
    source = external_sources.by_key().get(provider)
    return configured or (source.default_model if source is not None else '')


#: Limite de débit (HTTP 429) d'un fournisseur LLM : attendre et recommencer, plafonné. Albert
#: accorde 10 requêtes par minute et par clé ; un tour d'assistant à huit outils en fait neuf, et
#: le 429 finissait le tour par son message brut (mesuré le 2026-10-10, rejeu du fil web n° 37).
#: L'attente sans `Retry-After` est DÉCLARÉE par la source quand elle est mesurée
#: (`ExternalSource.rate_limit_wait_s`, Albert : une fenêtre entière) ; `RATE_LIMIT_WAIT_S` est
#: celle des autres — une minute, la fenêtre la plus courante d'une limite de débit.
RATE_LIMIT_RETRIES = 1
RATE_LIMIT_WAIT_S = 60.0
RATE_LIMIT_MAX_WAIT_S = 60.0

#: Motifs d'une note de saturation (`source_quota.note_saturation`) — affichés à l'utilisateur.
RATE_LIMITED = 'limite de débit'
UNAVAILABLE = 'indisponible'
#: Une PANNE du fournisseur, pas une faute de la requête : statut HTTP, ou type d'erreur LiteLLM.
_OUTAGE_STATUSES = (408, 500, 502, 503, 504)
_OUTAGE_TYPES = ('APIConnectionError', 'Timeout', 'ServiceUnavailableError',
                 'InternalServerError', 'BadGatewayError',
                 # Les mêmes pannes vues par httpx, le client d'Ollama local (2026-12-21) : un tour
                 # mort sur 180 s de silence d'Ollama ne notait rien, et ne relayait pas.
                 'ConnectError', 'ConnectTimeout', 'ReadTimeout', 'WriteTimeout', 'PoolTimeout')
#: Le fournisseur n'a PAS répondu (connexion refusée, hôte injoignable) : la panne vaut pour tous
#: ses modèles. Toute autre panne — il a répondu par une erreur de serveur, ou ce modèle n'a pas
#: répondu à temps — ne vise que le modèle appelé (2026-12-19, décision de Fabien : « essayer
#: jusqu'à retrouver un modèle qui tourne »).
_UNREACHABLE_TYPES = ('APIConnectionError', 'ConnectError', 'ConnectTimeout')


def _rate_limited(exc) -> bool:
    return getattr(exc, 'status_code', None) == 429 or type(exc).__name__ == 'RateLimitError'


def _retry_after(exc, wait_s: float) -> float:
    """L'attente que le fournisseur DEMANDE (`Retry-After`), sinon `wait_s`, plafonnée."""
    headers = getattr(getattr(exc, 'response', None), 'headers', None) or {}
    try:
        wait = float(headers.get('retry-after'))
    except (TypeError, ValueError):
        wait = wait_s
    return min(max(wait, 1.0), RATE_LIMIT_MAX_WAIT_S)


def provider_saturation(exc, wait_s: float = RATE_LIMIT_WAIT_S):
    """(portée, durée, motif) quand l'échec dit que le FOURNISSEUR est saturé ou en panne — None
    pour une faute de la requête (clé refusée, modèle inconnu), qu'un autre fournisseur ne règle
    pas. Portée `key` : la limite tient à la clé ; `all` : le fournisseur ne répond pas, la panne
    vaut pour tous ses modèles ; `model` : il a répondu, seul le modèle appelé est en panne.
    Reconnu par le statut ou le type LiteLLM, jamais par le texte du message."""
    if _rate_limited(exc):
        return 'key', _retry_after(exc, wait_s), RATE_LIMITED
    kind = type(exc).__name__
    if getattr(exc, 'status_code', None) in _OUTAGE_STATUSES or kind in _OUTAGE_TYPES:
        from wama.common.services.source_quota import OUTAGE_NOTE_S
        return ('all' if kind in _UNREACHABLE_TYPES else 'model'), OUTAGE_NOTE_S, UNAVAILABLE
    return None


#: Le préfixe que LiteLLM pose devant le message du fournisseur — il ne dit rien à l'utilisateur.
_LITELLM_PREFIX = re.compile(r'^(litellm\.\w+:\s*)?(\w+:\s*)?(OpenAIException|AnthropicException)?\s*-?\s*')


def _unknown_model(exc) -> bool:
    """Le fournisseur ne connaît pas (ou plus) le modèle appelé : HTTP 404, ou le type LiteLLM."""
    return getattr(exc, 'status_code', None) == 404 or type(exc).__name__ == 'NotFoundError'


#: Ce que `provider_error_text` dit d'un fournisseur SATURÉ ou EN PANNE — une panne passagère, que la
#: supervision reconnaît dans le texte d'un échec déjà écrit (`network_retry.transient_text_reason`).
PROVIDER_RATE_LIMITED_TEXT = "a atteint sa limite de débit pour votre clé"
PROVIDER_UNAVAILABLE_TEXT = "est indisponible pour le moment"
#: Ce qu'il dit d'un REFUS du fournisseur qui ne tient pas au modèle et ne passe pas tout seul : la clé
#: refusée, le modèle inconnu chez lui — un banc ne range pas ce qui n'a pas été traduit pour cette
#: raison (`network_retry.source_refused`, relecture à neuf du 2026-12-26).
PROVIDER_KEY_REFUSED_TEXT = "refuse la clé"
PROVIDER_KEY_MISSING_TEXT = "clé absente pour"
PROVIDER_UNKNOWN_MODEL_TEXT = "ne connaît pas ce modèle"
#: Ce que dit un refus de WAMA LUI-MÊME (profil « 100 % local », modèle que la clé n'ouvre pas, données
#: personnelles non vérifiées, image protégée) quand il devient un texte : l'exception et son nom sont
#: perdus, et ce n'est l'échec ni du modèle ni de sa source (`network_retry.held_back`, 2026-12-26).
CALL_NOT_SENT_TEXT = "aucun appel n'est parti"


def provider_error_text(label: str, model: str, exc) -> str:
    """L'échec d'un fournisseur distant DIT à l'utilisateur : qui, quoi, que faire (2026-10-30,
    fil Discord n° 43). Jusque-là la boucle rendait `str(exc)` — « litellm.APIError: APIError:
    OpenAIException - » : ILaaS avait refusé l'appel SANS message, et l'utilisateur ne savait ni
    quel service, ni si son message avait été traité, ni quoi faire.

    Lu par le STATUT et le TYPE LiteLLM (comme `provider_saturation`), jamais par le texte ; le
    message du fournisseur n'est cité que s'il en reste un une fois le préfixe LiteLLM retiré. Seule
    exception : un modèle qui tourne en boucle, que LiteLLM arrête en le disant dans une erreur 500 — le
    statut accuserait le fournisseur (`network_retry.model_answer`, 2026-12-27)."""
    from .network_retry import MODEL_ENDLESS_TEXT, model_answer
    status = getattr(exc, 'status_code', None)
    detail = _LITELLM_PREFIX.sub('', str(exc or '')).strip()[:200]
    who = f"{label} ({model})" if model else label
    if model_answer(str(exc or '')):
        what, detail = MODEL_ENDLESS_TEXT, 'il répète le même passage'
    elif _rate_limited(exc):
        what = PROVIDER_RATE_LIMITED_TEXT
    elif status in (401, 403) or type(exc).__name__ in ('AuthenticationError', 'PermissionDeniedError'):
        what = f"{PROVIDER_KEY_REFUSED_TEXT} : vérifiez-la dans « Mes connexions »"
    elif _unknown_model(exc):
        what = PROVIDER_UNKNOWN_MODEL_TEXT
    elif type(exc).__name__ == 'ContextWindowExceededError':
        what = "refuse une conversation trop longue pour ce modèle"
    elif provider_saturation(exc) is not None:
        what = PROVIDER_UNAVAILABLE_TEXT
    elif status:
        what = f"a refusé la requête (HTTP {status})"
    else:
        what = "a refusé la requête"
    reason = f" — « {detail} »" if detail else " sans dire pourquoi"
    return (f"{who} {what}{reason}. Votre message n'a pas été traité : renvoyez-le, ou choisissez "
            f"un autre modèle dans le sélecteur.")


def _scope_of(scope) -> str:
    """La portée de la clé : telle quelle, ou calculée par la fonction qui la porte."""
    return scope() if callable(scope) else (scope or 'instance')


def note_provider_failure(provider: str, exc, wait_s: float, scope, model: str = '') -> None:
    """Note le fournisseur saturé quand l'échec le dit (`provider_saturation`) — le tirage
    automatique l'écarte alors le temps de la note (bascule, `ROADMAP §8d` étape 2). Un refus de
    DÉBIT apprend aussi le plafond de cette clé pour ce modèle (étape 3) : la fois suivante, le
    compte l'écarte avant le refus. `scope` : la portée de la clé, ou la fonction qui la calcule.

    Appelée aussi pour l'Ollama LOCAL depuis le 2026-12-21 (`ollama_chat`, le tour de l'assistant) :
    sa panne se note comme celle d'un distant, le relais de l'assistant la lit
    (`assistant_engine._failover_target`) et son lot écarte le modèle le temps de la note
    (`development_models.responsive_lot`)."""
    if _unknown_model(exc):
        # La liste du fournisseur a peut-être changé depuis la dernière relecture de ses clés : la
        # relire maintenant, pour que le tirage cesse de proposer ce modèle (2026-12-02).
        try:
            from wama.model_manager.services.cloud_models import note_unknown_model
            note_unknown_model(provider, model)
        except Exception:
            logger.debug('[llm_utils] relecture des clés impossible (%s)', provider, exc_info=True)
        return
    found = provider_saturation(exc, wait_s)
    if found is None:
        return
    reach, seconds, reason = found
    try:
        from wama.common.services import source_quota
        if reach != 'key':
            # Une panne vaut pour toutes les clés ; celle d'un modèle, pour lui seul (s'il est connu).
            source_quota.note_saturation(provider, scope=source_quota.ALL_KEYS, seconds=seconds,
                                         reason=reason, model=model if reach == 'model' else '')
            return
        source_quota.note_refusal(provider, _scope_of(scope), model, wait_s=seconds, reason=reason,
                                  retry_after_s=_retry_after_asked(exc), headers=_headers_of(exc))
    except Exception:
        logger.debug('[llm_utils] note de saturation impossible (%s)', provider, exc_info=True)


def _headers_of(answer) -> dict:
    """Les en-têtes du fournisseur, sur une réponse LiteLLM (`_response_headers`) ou sur l'échec qu'il
    lève (`litellm_response_headers`, sinon ceux de sa réponse) ; {} quand rien ne les porte."""
    for found in (getattr(answer, '_response_headers', None),
                  getattr(answer, 'litellm_response_headers', None),
                  getattr(getattr(answer, 'response', None), 'headers', None)):
        try:
            if found:
                return dict(found)
        except (TypeError, ValueError):
            continue
    return {}


def _retry_after_asked(exc) -> float:
    """L'attente que le fournisseur DEMANDE, NON plafonnée (0 s'il ne dit rien) : c'est elle qui
    dit si la limite heurtée est celle de la minute ou celle du jour."""
    headers = getattr(getattr(exc, 'response', None), 'headers', None) or {}
    try:
        return float(headers.get('retry-after'))
    except (TypeError, ValueError):
        return 0.0


def _record_served(provider: str, scope, model: str, response=None, usage=None) -> None:
    """Compte UN appel servi par le fournisseur (et ses jetons quand la réponse les dit : `usage`, lu à
    part pour un flux, qui les donne en dernier) — le compte commun des services externes
    (`source_quota`, étape 3)."""
    try:
        from wama.common.services.source_quota import learn_announced, record
        usage = usage or getattr(response, 'usage', None)
        scope = _scope_of(scope)
        record(provider, scope, model or '',
               tokens=int(getattr(usage, 'total_tokens', 0) or 0))
        learn_announced(provider, scope, model or '', _headers_of(response))
    except Exception:
        logger.debug('[llm_utils] appel non compté (%s)', provider, exc_info=True)


def _completion(litellm, wait_s: float = RATE_LIMIT_WAIT_S, retries: Optional[int] = None,
                **kwargs):
    """`litellm.completion`, avec l'attente sur 429 (`Retry-After` s'il est donné, sinon `wait_s`,
    plafonné). Reconnu par le statut ou le type LiteLLM, jamais par le texte du message.
    `retries=0` : aucune attente — l'appelant a un autre fournisseur sous la main."""
    import time
    retries = RATE_LIMIT_RETRIES if retries is None else retries
    for attempt in range(retries + 1):
        try:
            return litellm.completion(**kwargs)
        except Exception as e:
            if not _rate_limited(e) or attempt >= retries:
                raise
            wait = _retry_after(e, wait_s)
            logger.warning(f"[llm_utils] limite de débit ({kwargs.get('model')}) — "
                           f"nouvel essai dans {wait:.0f} s")
            time.sleep(wait)


def llm_chat(
    messages: list,
    model: str = None,
    provider: str = None,
    num_predict: int = 2048,
    num_ctx: Optional[int] = None,
    think: bool = True,
    timeout: float = 180.0,
    api_key: Optional[str] = None,
    api_base: Optional[str] = None,
    keep_alive: Optional[str] = None,
    temperature: Optional[float] = None,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    on_delta=None,
    tools: Optional[list] = None,
    data_reuse_ok: bool = False,
    rate_limit_wait: bool = True,
    saturation_scope='instance',
    outcome: Optional[dict] = None,
    stream: bool = True,
) -> tuple[Optional[str], Optional[str]]:
    """
    Unified LLM chat function — provider-agnostic entry point.

    Phase 1 (local only): provider defaults to 'ollama' → delegates to ollama_chat().
    Phase 2 (hybrid): provider is a source DECLARED in `external_sources` (kind `llm`: albert,
      ilaas, openrouter, anthropic) — any other name is refused (`declared_llm_source`).
      Routes via LiteLLM; the caller passes the key (per-user keys: `accounts.api_keys.key_for`),
      otherwise the instance key of the source is used.

    Args:
        messages:   List of {"role": ..., "content": ...} dicts.
        model:      Model name without provider prefix (e.g. 'qwen3.5:9b', 'gpt-oss-120b').
                    If None, falls back to the default declared by the source.
        provider:   'ollama' (default) | a declared `llm` source.
                    If None, reads settings.LITELLM_PROVIDER (default: 'ollama').
                    A source of protocol `openai` is routed as `openai/<model>` with the address
                    and key of `external_sources`.
        num_predict: Max tokens to generate (Ollama) / max_tokens (cloud). None = no cap.
        temperature: Sampling temperature. None = the MODEL's own (Ollama: its model file; cloud:
                    the provider's) — nothing is sent. A task with no setting passes
                    `STEADY_TEMPERATURE`.
        seed, top_p: the card's seed and top_p (2026-10-22). None = nothing is sent. Sent to
                    Ollama and to an OpenAI-compatible source; NOT to a native one (the
                    Anthropic API: no seed, and top_p with a temperature is refused) — its
                    fiche does not list them, so the setting is greyed under it.
        num_ctx:    KV cache size in tokens (Ollama only, ignored for cloud).
        think:      Qwen3 thinking mode (Ollama). Cloud: only an explicit False acts — it sends the
                    effort that cuts the model's reasoning when its source MEASURED one
                    (`ExternalSource.lowest_reasoning_effort`, 2026-11-02); otherwise nothing.
        keep_alive: Résidence VRAM après réponse (Ollama only, ignoré pour le cloud).
                    '0' = décharger tout de suite (cf. ollama_chat).
        timeout:    HTTP timeout in seconds.
        api_key:    Cloud API key (required for non-Ollama providers).
        api_base:   Override API base URL (e.g. custom Ollama host).
        on_delta:   Cloud only. Si fourni, la réponse est demandée EN FLUX et chaque fragment
                    de TEXTE part à `on_delta(fragment)` au fil de l'eau ; le retour reste le
                    texte entier. La réflexion d'un modèle de raisonnement arrive par un
                    autre champ et n'est jamais transmise. Ignoré sur le chemin Ollama, qui
                    a son propre flux côté assistant (`assistant_engine._ollama_stream`).
        tools:      Cloud only. Outils DÉCLARÉS au format standard OpenAI (`[{type: function,
                    function: {name, description, parameters}}]`). Un appel rendu par le
                    fournisseur revient comme TEXTE `{"tool": nom, "args": {…}}` — la forme que la
                    boucle de l'assistant lit déjà (`_parse_tool_call`) ; le premier seul s'il y en
                    a plusieurs, la boucle en exécute un par tour (2026-10-11, gpt-oss d'Albert).
        data_reuse_ok: Cloud only. L'utilisateur accepte qu'un hébergeur garde ou réutilise ses
                    requêtes (dernier cran de son plafond, `chat_with_source`) : la règle
                    `no_reuse_request_body` de la source n'est alors PAS envoyée. Faux par
                    défaut — un appel sans utilisateur reste strict (2026-10-12).
        rate_limit_wait: Cloud only. Faux : un 429 échoue TOUT DE SUITE, sans l'attente ni le
                    nouvel essai — l'appelant a un autre fournisseur (tirage rejoué, 2026-10-13).
        saturation_scope: Cloud only. Portée de la CLÉ employée (`source_quota.saturation_scope`),
                    ou la fonction sans argument qui la calcule. Chaque appel servi est COMPTÉ
                    pour elle (étape 3) ; un échec qui dit le fournisseur saturé le NOTE pour
                    elle, et le tirage automatique l'écarte le temps de la note (étape 2).
        outcome:    Un dict que l'appel REMPLIT de ce que le contrat (texte, erreur) ne dit pas —
                    chez Ollama aussi depuis le 2026-12-04, avec `partial` (`ollama_chat`) :
                    `{'cut': True}` quand le fournisseur a arrêté la réponse à la limite de
                    longueur (`finish_reason == 'length'` — `num_predict` atteint, réflexion
                    comprise). Mesuré le 2026-11-04 (council) : deux rapports coupés au plafond de
                    4 096 jetons de l'assistant passaient pour des avis complets.
        stream:     Ollama only (cf. `ollama_chat`) : Faux = `outcome` sans flux.

    Returns:
        (text, None) on success · (None, error_string) on failure
    """
    from django.conf import settings

    if provider is None:
        provider = getattr(settings, 'LITELLM_PROVIDER', 'ollama')

    # ── Phase 1: local Ollama (transparent, no change in behavior) ────────────
    if provider == 'ollama':
        return ollama_chat(
            messages=messages,
            # Funnel de résolution : un appelant qui n'impose rien obtient le modèle choisi par
            # le catalogue (VRAM libre + préférence aux modèles déjà chargés), jamais un nom figé.
            model=model or modele_par_defaut(),
            num_predict=num_predict,
            num_ctx=num_ctx,
            think=think,
            timeout=timeout,
            keep_alive=keep_alive,
            temperature=temperature,
            seed=seed,
            top_p=top_p,
            outcome=outcome,
            stream=stream,
        )

    # ── Phase 2: cloud provider via LiteLLM ───────────────────────────────────
    try:
        import litellm
    except ImportError:
        logger.error("[llm_utils] litellm not installed — pip install litellm")
        return None, "litellm not installed (pip install litellm)"

    from wama.common import external_sources
    from wama.common.services import protection_context
    # La dernière porte, pour un appel qui n'est pas passé par `cloud_access` (sans compte).
    if protected := protection_context.refusal(provider):
        return None, protected
    declared = declared_llm_source(provider)
    if declared is None:
        return None, (f"fournisseur « {provider} » non déclaré dans WAMA : un fournisseur distant "
                      "se déclare au registre des sources externes (famille llm)")
    model = model or default_cloud_model(provider)
    if not model:
        # Sans ce refus, LiteLLM recevrait `openai/` seul : une erreur DISTANTE qui accuse le
        # fournisseur au lieu du code.
        return None, f"aucun modèle demandé, et « {provider} » n'en déclare pas par défaut"
    # Sans clé de l'appelant (usage SANS utilisateur), celle de l'INSTANCE — posée sur la page
    # « Sources externes », sinon le `.env`. Pour TOUTE source déclarée : jusqu'au 2026-10-11 la
    # seule branche OpenAI-compatible la lisait, et l'API Anthropic ignorait la clé de la page.
    api_key = api_key or external_sources.api_key(provider)

    if openai_compatible_source(provider):
        # Fournisseur compatible OpenAI hébergé AILLEURS qu'OpenAI (Albert) : préfixe `openai/`
        # TOUJOURS posé — ses identifiants portent eux-mêmes un « / » (`mistralai/Mistral-…`),
        # que la règle `'/' in model` ci-dessous prendrait pour un préfixe de fournisseur.
        # Adresse et clé viennent du registre, jamais de `OPENAI_API_BASE` : global au
        # processus, il détournerait aussi les appels destinés à OpenAI.
        litellm_model = f"openai/{model}"
        api_base = api_base or external_sources.base_url(provider)
        if not api_key:
            return None, (f"{PROVIDER_KEY_MISSING_TEXT} « {provider} » : la poser sur la page « Sources "
                          f"externes » ou définir {declared.api_key_env} dans .env")
        # Règle DÉCLARÉE par la source (2026-10-10 — OpenRouter : aucun hébergeur qui garde ou
        # entraîne sur les données), sauf si l'utilisateur a accepté cette réutilisation au
        # plafond de son profil (2026-10-12).
        extra_body = (json.loads(declared.no_reuse_request_body)
                      if declared.no_reuse_request_body and not data_reuse_ok else None)
        # `think=False` DEMANDÉ (2026-11-02) : l'effort qui coupe la réflexion du modèle, quand la
        # source l'a mesuré pour lui (`lowest_reasoning_effort`) — un modèle de raisonnement
        # distant raisonnait jusque-là sur chaque sortie JSON. Rien pour un modèle non mesuré :
        # un effort envoyé à gemma-4-31b le fait raisonner.
        effort = declared.reasoning_effort_off(model) if think is False else ''
        if effort:
            extra_body = {**(extra_body or {}), 'reasoning_effort': effort}
    else:
        # Source au protocole natif de LiteLLM (API Anthropic) : son nom EST le préfixe.
        extra_body = None
        litellm_model = model if '/' in model else f"{provider}/{model}"

    kwargs: dict = {
        'model':      litellm_model,
        'messages':   with_image_parts(messages, max_bytes=declared.max_request_bytes,
                                       beside=tools),
        'timeout':    timeout,
    }
    # `None` = pas de plafond : un manifeste ou une glu de code dépassent vite 2 048 jetons, et
    # un modèle de raisonnement (gpt-oss) prend sa réflexion sur le même budget.
    if num_predict is not None:
        kwargs['max_tokens'] = num_predict
    if temperature is not None:
        kwargs['temperature'] = temperature
    # Graine et top_p : à un fournisseur compatible OpenAI seulement (Albert les propose) — la
    # fiche d'une source native ne les liste pas (2026-10-22).
    if openai_compatible_source(provider):
        if seed is not None:
            kwargs['seed'] = int(seed)
        if top_p is not None:
            kwargs['top_p'] = top_p
    if api_key:
        kwargs['api_key'] = api_key
    if api_base:
        kwargs['api_base'] = api_base
    if extra_body:
        kwargs['extra_body'] = extra_body
    if tools:
        kwargs['tools'] = tools
    # Attente sur 429 sans `Retry-After` : celle que la source a MESURÉE, sinon la commune.
    wait_s = declared.rate_limit_wait_s or RATE_LIMIT_WAIT_S
    retries = None if rate_limit_wait else 0

    # Un travail de FOND (banc) laisse aux échanges la dernière part du plafond de cette clé : il
    # attend la minute suivante, ou s'arrête là pour le jour — dit comme une limite de débit, que
    # l'appelant reconnaît (`network_retry.transient_text_reason`).
    from wama.common.services.source_quota import LEFT_TO_EXCHANGES, background_room
    if not background_room(provider, saturation_scope, model):
        return None, (f"{declared.label or provider} ({model}) {PROVIDER_RATE_LIMITED_TEXT} — "
                      f"{LEFT_TO_EXCHANGES}")

    try:
        if on_delta is not None:
            # FLUX (2026-10-04) : le fournisseur rend son premier texte en ~0,5 s et sa fin en
            # 1 à 2 s (mesuré sur Albert) — sans flux, l'écran et la voix attendaient la fin.
            pieces = []
            calls: dict = {}                 # appel d'outil reçu par morceaux, par `index`
            # Les JETONS d'un flux ne viennent que si on les demande (son dernier morceau) : sans eux, les
            # échanges ne comptaient pas sur le plafond en jetons d'Albert (2026-12-26).
            asked = {'stream_options': {'include_usage': True}} if openai_compatible_source(provider) else {}
            finish, usage = None, None
            stream = _completion(litellm, wait_s, retries, stream=True, **asked, **kwargs)
            for chunk in stream:
                usage = getattr(chunk, 'usage', None) or usage
                choices = getattr(chunk, 'choices', None) or []
                delta = getattr(choices[0], 'delta', None) if choices else None
                finish = (getattr(choices[0], 'finish_reason', None) if choices else None) or finish
                fragment = getattr(delta, 'content', None)
                if fragment:
                    pieces.append(fragment)
                    on_delta(fragment)
                for part in _listed(getattr(delta, 'tool_calls', None)):
                    slot = calls.setdefault(getattr(part, 'index', 0) or 0, ['', ''])
                    fn = getattr(part, 'function', None)
                    slot[0] += getattr(fn, 'name', None) or ''
                    slot[1] += getattr(fn, 'arguments', None) or ''
            _record_served(provider, saturation_scope, model, stream, usage)
            _note_finish(outcome, finish)
            if calls:
                return tool_call_text(*calls[min(calls)]), None
            text = ''.join(pieces)
            if not text.strip() and finish is None:
                # Un flux clos sans texte NI fin n'est pas une réponse vide (2026-12-25, fils 79 et 52 :
                # onze « Le modèle n'a rédigé aucune réponse » en un soir) : ILaaS refuse une
                # conversation trop longue par un HTTP 200 dont le corps est l'erreur, que le flux ne
                # sait pas lire. Redemandé UNE fois hors flux, le même refus est levé, et se dit.
                again = _completion(litellm, wait_s, retries, **kwargs)
                _record_served(provider, saturation_scope, model, again)
                message = again.choices[0].message
                for call in _listed(getattr(message, 'tool_calls', None))[:1]:
                    return tool_call_text(call.function.name, call.function.arguments), None
                text = message.content or ''
                _note_finish(outcome, getattr(again.choices[0], 'finish_reason', None))
                if text.strip():
                    on_delta(text)
            if not text.strip():
                return None, EMPTY_RESPONSE_ERROR
            return text.strip(), None
        response = _completion(litellm, wait_s, retries, **kwargs)
        _record_served(provider, saturation_scope, model, response)
        _note_finish(outcome, getattr(response.choices[0], 'finish_reason', None))
        message = response.choices[0].message
        for call in _listed(getattr(message, 'tool_calls', None))[:1]:
            return tool_call_text(call.function.name, call.function.arguments), None
        text = message.content or ''
        if not text.strip():
            return None, EMPTY_RESPONSE_ERROR
        return text.strip(), None
    except Exception as e:
        # Le statut et le type au JOURNAL : « APIError » vide ne disait pas ce qu'ILaaS avait rendu.
        logger.error(f"[llm_utils] LiteLLM error ({provider}/{model}) "
                     f"{type(e).__name__} status={getattr(e, 'status_code', None)}: {e}")
        from .network_retry import model_answer
        if model_answer(str(e)):          # une boucle a été SERVIE : elle compte au plafond de la clé
            _record_served(provider, saturation_scope, model)
        note_provider_failure(provider, e, wait_s, saturation_scope, model)
        _note_too_long(outcome, e)
        return None, provider_error_text(declared.label or provider, model, e)


#: Le plus grand côté d'une image envoyée à un fournisseur DISTANT dont la famille n'en déclare pas :
#: une photo de téléphone (4000 px, 2 Mo) n'y gagne rien — le fournisseur la réduit lui-même — et
#: alourdit chaque envoi. La valeur que LightOnOCR déclare pour lui-même. (Née au backend d'OCR ;
#: commune depuis le 2026-12-24, avec `image_to_b64` : la description d'image envoie aussi.)
REMOTE_MAX_SIDE = 2048

#: Les formats qu'un fournisseur distant sait lire (`_IMAGE_SIGNATURES`) ; un autre se réécrit.
_REMOTE_FORMATS = ('JPEG', 'PNG', 'WEBP', 'GIF')


def image_to_b64(image_path: str, max_side: int = 0) -> str:
    """Une image du disque, encodée en base64 pour un appel de modèle. `max_side` : son plus grand
    côté est ramené à cette borne (0 = le fichier tel quel, ce que lit Ollama) ; un format qu'aucun
    fournisseur ne lit (TIFF, BMP) est alors réécrit en JPEG.

    ⚠ Le décodeur d'Ollama ignore l'EXIF : l'image doit lui arriver DÉJÀ droite — c'est le rôle du
    contrat OCR, qui redresse le document avant tout `run` (`ocr_base._reads_upright`). Une image
    réécrite ici est redressée d'abord : la réécriture perd l'EXIF."""
    import base64
    if max_side:
        import io

        from PIL import Image, ImageOps
        with Image.open(image_path) as source:
            if max(source.size) > max_side or source.format not in _REMOTE_FORMATS:
                image = ImageOps.exif_transpose(source).convert('RGB')
                image.thumbnail((max_side, max_side), Image.LANCZOS)
                buffer = io.BytesIO()
                image.save(buffer, format='JPEG', quality=95)
                return base64.b64encode(buffer.getvalue()).decode('utf-8')
    with open(image_path, 'rb') as fh:
        return base64.b64encode(fh.read()).decode('utf-8')


#: Début d'un base64 → type de l'image (les octets de tête de chaque format, encodés).
_IMAGE_SIGNATURES = (('/9j/', 'image/jpeg'), ('iVBOR', 'image/png'), ('UklGR', 'image/webp'),
                     ('R0lGOD', 'image/gif'))


#: Ce que lit le modèle à la place d'une image retirée d'un envoi trop lourd.
PICTURE_LEFT_OUT = (" [WAMA] An earlier picture is no longer attached: this conversation holds more pictures "
                    "than the provider accepts. Look again if you need it.")


def _lighter(image: str) -> str:
    """Une image base64 réécrite en JPEG, bornée à `REMOTE_MAX_SIDE` ; telle quelle si elle ne se lit pas
    ou n'y gagne rien."""
    import base64
    import io

    from PIL import Image
    try:
        with Image.open(io.BytesIO(base64.b64decode(image))) as source:
            picture = source.convert('RGB')
        picture.thumbnail((REMOTE_MAX_SIDE, REMOTE_MAX_SIDE), Image.LANCZOS)
        buffer = io.BytesIO()
        picture.save(buffer, format='JPEG', quality=90)
    except Exception:
        return image
    return min(image, base64.b64encode(buffer.getvalue()).decode('utf-8'), key=len)


def _pictures_within(messages: list, max_bytes: int, beside=None) -> list:
    """Les messages dont les images tiennent dans `max_bytes` avec le texte et `beside` (les outils
    déclarés) : réécrites en JPEG d'abord, puis les plus ANCIENNES retirées, en le disant à leur place
    (2026-12-25 : trois vues de Blender dans un tour, « 413 Request Entity Too Large »). La dernière
    image reste toujours : c'est elle qu'on demande de regarder. Les messages reçus ne changent pas."""
    def weight():
        return sum(len(image) for m in out for image in m.get('images') or ())

    out = [dict(m) if isinstance(m, dict) else {'content': m} for m in messages]
    text = json.dumps([[m.get('content') for m in out], beside], ensure_ascii=False, default=str)
    room = max_bytes - len(text.encode('utf-8'))
    if weight() <= room:
        return messages
    for m in out:
        if m.get('images'):
            m['images'] = [_lighter(image) for image in m['images']]
    holders = [m for m in out if m.get('images')]
    for m in holders:
        while m['images'] and weight() > room and (m is not holders[-1] or len(m['images']) > 1):
            m['images'] = m['images'][1:]
            if PICTURE_LEFT_OUT not in str(m.get('content')):
                m['content'] = f"{m.get('content') or ''}{PICTURE_LEFT_OUT}"
    return out


def with_image_parts(messages: list, max_bytes: int = 0, beside=None) -> list:
    """Les messages au format d'un fournisseur DISTANT : les images d'un message (`images`, la clé
    d'Ollama, base64 brut) deviennent des parties `image_url` de son contenu, après son texte.

    La forme que WAMA écrit est celle d'Ollama ; LiteLLM ne la traduit pas — jusqu'au 2026-12-05, une
    image envoyée chez Albert partait sans erreur et n'arrivait pas : le modèle répondait sans
    l'avoir vue. Un message sans image est rendu tel quel. `max_bytes` : la plus grosse requête que le
    fournisseur accepte (`ExternalSource.max_request_bytes`, 0 = inconnue) — `_pictures_within`."""
    if max_bytes and any(isinstance(m, dict) and m.get('images') for m in messages or []):
        messages = _pictures_within(messages, max_bytes, beside)
    out = []
    for message in messages or []:
        images = message.get('images') if isinstance(message, dict) else None
        if not images:
            out.append(message)
            continue
        text = message.get('content')
        parts = list(text) if isinstance(text, list) else ([{'type': 'text', 'text': text}]
                                                           if text else [])
        for image in images:
            mime = next((m for head, m in _IMAGE_SIGNATURES if image.startswith(head)), 'image/jpeg')
            parts.append({'type': 'image_url', 'image_url': {'url': f'data:{mime};base64,{image}'}})
        out.append({k: v for k, v in message.items() if k != 'images'} | {'content': parts})
    return out


def _note_too_long(outcome: Optional[dict], exc) -> None:
    """Remplit `outcome` (`llm_chat`) quand le fournisseur a refusé la requête elle-même : `too_long` quand
    il le dit, `bad_request` pour un refus HTTP 400 qui ne dit rien (en flux, ILaaS rend un 400 VIDE là
    où il écrit « maximum context length » hors flux, mesuré le 2026-12-25). L'appelant, qui connaît la
    taille envoyée, tranche."""
    if outcome is None:
        return
    if type(exc).__name__ == 'ContextWindowExceededError':
        outcome['too_long'] = True
    elif getattr(exc, 'status_code', None) == 400:
        outcome['bad_request'] = True


def _note_finish(outcome: Optional[dict], finish_reason) -> None:
    """Remplit `outcome` (`llm_chat`) quand la réponse s'est arrêtée à la limite de longueur."""
    if outcome is not None and finish_reason == 'length':
        outcome['cut'] = True


def _listed(value) -> list:
    """`tool_calls` d'une réponse LiteLLM : une liste, ou rien (None, ou tout autre objet)."""
    return list(value) if isinstance(value, (list, tuple)) else []


def tool_call_text(name: str, arguments) -> str:
    """Un appel d'outil NATIF (nom + arguments JSON du fournisseur) rendu dans la forme texte de
    l'assistant, `{"tool": nom, "args": {…}}`. Des arguments illisibles restent visibles dans
    `args` sous `_raw` : l'outil les refusera avec son message, plutôt qu'un appel muet."""
    try:
        args = json.loads(arguments) if isinstance(arguments, str) else dict(arguments or {})
    except (TypeError, ValueError):
        args = {'_raw': arguments}
    return json.dumps({'tool': name or '', 'args': args if isinstance(args, dict) else {}},
                      ensure_ascii=False)


def chat_with_catalog_model(catalog_key: str, messages: list, *, user=None,
                            num_predict: Optional[int] = None, think: Optional[bool] = None,
                            timeout: Optional[float] = None,
                            temperature: Optional[float] = None,
                            seed: Optional[int] = None,
                            top_p: Optional[float] = None,
                            on_delta=None, outcome: Optional[dict] = None,
                            ) -> tuple[Optional[str], Optional[str]]:
    """
    Un appel LLM désigné par une CLÉ DE CATALOGUE (`ollama:qwen3.8:latest`,
    `albert:gpt-oss-120b`, `anthropic:claude-opus-5`, ou `auto`) — `(texte, None)` ou
    `(None, erreur)`, le contrat de `llm_chat`.

    POURQUOI (2026-09-30, route « app de zéro ») : une app dont le réglage « Modèle » tire ses
    options du catalogue (route F4b, `options_source: catalog`) stocke une CLÉ, et `llm_chat`
    attend un fournisseur + un nom. Le geste qui passe de l'un à l'autre n'existait qu'en privé,
    dans l'assistant (`assistant_engine._llm_call`) : la 1ʳᵉ app à en avoir besoin (l'Editor)
    l'aurait recopié.

    Règles :
      - `auto` (ou vide) → REFUSÉ, avec le geste à faire : « auto » n'est pas une clé, il se
        TIRE avant l'appel — par `auto_model.resolve_model_choice(item.model, app_id=…,
        item=item)` dans une app (domaine, curseur et distants de SON schéma : le chemin de la
        prévision « Prévu : … »), par `modele_par_defaut()` hors app. ⚠ Jusqu'au 2026-10-01 cette
        branche partait d'elle-même au funnel `modele_par_defaut` : une app qui oubliait de tirer
        passait par un AUTRE chemin que sa prévision — l'écran annonçait un modèle, le lancement en
        prenait un autre (relevé par Fabien sur le Writer). Refuser rend l'oubli visible ;
      - `ollama:<nom>` → Ollama, en local ;
      - `<source>:<modèle>` d'une source déclarée de type `llm` (`external_sources`) → le nom du
        fournisseur EST le nom de la source (albert, anthropic) ; la clé est celle de
        l'UTILISATEUR, par la garde commune `cloud_access` (profil « 100 % local », modèle ouvert
        par sa clé, clé posée) — jamais la clé d'instance pour un utilisateur connecté ;
      - l'abonnement Claude Code (`claude_code:*`) n'est pas un appel LiteLLM : refusé ici.
    `num_predict` (jetons max) : `None` par défaut = sans plafond — même raison que `timeout`
    ci-dessous : un document entier (le HTML d'une dizaine de diapositives) dépasse vite un plafond
    écrit d'avance, et la glu RECOPIE le défaut qu'elle lit ici. `think`, `temperature`, `seed`,
    `top_p` : ceux de `llm_chat`. `think=None` (défaut) : la réflexion reste coupée chez Ollama,
    comme avant, et un distant garde la sienne — seul un `False` EXPLICITE la coupe chez lui
    (2026-11-02), pour qu'une glu qui n'en dit rien ne perde pas la réflexion qu'elle avait.
    `timeout` : `None` par défaut, et c'est voulu — dans une tâche, la borne est la DURÉE MAX du
    squelette (`task_skeleton._time_guard`, calculée sur la durée prévue de l'étape et réglée sur la
    page « Seuils et limites » — décision de Fabien du 2026-12-22). Un délai plus court
    posé ici ajoute un échec arbitraire : mesuré le 2026-10-01, la 1ʳᵉ génération réelle de
    l'Editor (HTML d'une dizaine de diapositives, qwen3.8 local) est tombée sur un `300` que la glu
    avait RECOPIÉ du défaut de cette signature. Ne le fixer que pour un appel interactif.
    `on_delta`, `outcome` : ceux de `llm_chat` — la réponse d'un distant reçue EN FLUX (un modèle local
    l'ignore), et ce que le contrat ne dit pas (`{'cut': True}`, arrêtée à `num_predict`).
    ⚠ Signature EXPLICITE, pas de `**kwargs` qui relaie (2026-10-01) : un relais cache la vraie
    signature au modèle QUI ÉCRIT l'appel et au contrôle qui le juge — le rôle `codegen` avait
    passé `max_tokens` et `max_new_tokens`, `TypeError` assuré au premier lancement.
    """
    from wama.common.utils.model_keys import split_key
    llm_kwargs = {'num_predict': num_predict, 'think': think, 'timeout': timeout,
                  'temperature': temperature, 'seed': seed, 'top_p': top_p}
    key = (catalog_key or '').strip()
    from wama.common.utils.auto_model import is_auto
    if is_auto(key):
        return None, ("« auto » n'est pas une clé de catalogue : le tirer avant l'appel — "
                      "`resolve_model_choice` dans une app (le chemin de la prévision), "
                      "`modele_par_defaut()` hors app")
    # La lecture UNIQUE de `<source>:<identifiant>` (brique `model_keys`, ralliée le 2026-10-01 :
    # un `partition(':')` maison en était la 13ᵉ copie). Une valeur sans source connue n'est pas
    # une clé de catalogue.
    source, model_id = split_key(key)
    if not source or not model_id:
        return None, f"clé de catalogue invalide : {catalog_key!r} (attendu <source>:<modèle>)"
    if source == 'ollama':
        return llm_chat(messages, model=model_id, provider='ollama',
                        outcome=outcome, **{**llm_kwargs, 'think': bool(think)})
    if source == 'claude_code':
        return None, ("l'abonnement Claude Code n'est pas un fournisseur d'app : il est réservé "
                      "à l'assistant")
    from wama.common import external_sources
    declared = external_sources.by_key().get(source)
    if declared is None or declared.kind != 'llm':
        return None, f"« {source} » n'est pas un fournisseur LLM déclaré dans WAMA"
    from wama.model_manager.services.cloud_models import CloudAccessRefused
    try:
        return chat_with_source(source, model_id, messages, user=user, on_delta=on_delta,
                                outcome=outcome, **llm_kwargs)
    except CloudAccessRefused as refused:
        return None, f'{refused} ({CALL_NOT_SENT_TEXT})'


def chat_with_source(source: str, model_id: Optional[str], messages: list, *, user=None,
                     num_predict: Optional[int] = None, think: Optional[bool] = None,
                     timeout: Optional[float] = None, temperature: Optional[float] = None,
                     seed: Optional[int] = None, top_p: Optional[float] = None,
                     on_delta=None, tools: Optional[list] = None,
                     rate_limit_wait: bool = True, outcome: Optional[dict] = None,
                     ) -> tuple[Optional[str], Optional[str]]:
    """Un appel à un fournisseur LLM DÉCLARÉ (`external_sources`, type `llm` : Albert, API
    Anthropic…), avec la clé de l'UTILISATEUR quand il est connecté — `(texte, None)` ou
    `(None, erreur)` de `llm_chat`. Le nom du fournisseur EST le nom de la source.
    Un échec qui dit le fournisseur saturé le NOTE pour la clé employée (`rate_limit_wait` : celui
    de `llm_chat`). `think=None` (défaut) : la réflexion du modèle ; `False` explicite la coupe
    quand la source a mesuré comment (`llm_chat`, 2026-11-02) — l'assistant n'en dit rien.

    ⚠ LÈVE `CloudAccessRefused` (motif + statut HTTP) quand la garde commune refuse (profil
    « 100 % local », modèle non ouvert par la clé, clé absente) ou quand la porte de
    confidentialité n'a pas pu détecter les données personnelles (503) : l'appelant choisit sa
    forme de refus — `chat_with_catalog_model` la rend en message, l'assistant en statut.

    POURQUOI une brique (2026-10-01) : ces lignes vivaient EN PRIVÉ dans l'assistant
    (`assistant_engine._llm_call`) ; la 1ʳᵉ app à appeler un LLM par une clé de catalogue (le
    Writer) les aurait recopiées. Sans utilisateur (rôles en ligne de commande), aucune clé n'est
    passée : `llm_chat` prend celle de l'instance, comme avant.
    """
    api_key = None
    data_reuse_ok = False
    scope = 'instance'
    if user is not None and getattr(user, 'is_authenticated', False):
        from wama.common.services.source_quota import saturation_scope
        from wama.model_manager.services.cloud_models import cloud_access, data_reuse_accepted
        api_key = cloud_access(user, source, model_id or '')
        # La règle de collecte suit le PLAFOND du profil (Fabien, 2026-10-12).
        data_reuse_ok = data_reuse_accepted(user)
        # La portée de la clé se calcule quand on en a besoin : au compte, ou à l'échec.
        scope = lambda: saturation_scope(user, source)  # noqa: E731
    # LA PORTE DE CONFIDENTIALITÉ (2026-10-28, `ROADMAP §16.4bis`) : le geste choisi au profil
    # pour l'hébergement de cette source — pseudonymiser par défaut chez un cloud commercial. Une
    # détection impossible LÈVE `CloudAccessRefused` : rien ne part.
    from wama.common.privacy.gate import privacy_gate
    gate = privacy_gate(user, source)
    if gate is not None:
        messages = gate.outgoing(messages)
        on_delta = gate.stream(on_delta)
    text, err = llm_chat(messages, model=model_id or None, provider=source, api_key=api_key,
                         num_predict=num_predict, think=think, timeout=timeout,
                         temperature=temperature, seed=seed, top_p=top_p,
                         on_delta=on_delta, tools=tools,
                         data_reuse_ok=data_reuse_ok, rate_limit_wait=rate_limit_wait,
                         saturation_scope=scope, outcome=outcome)
    if gate is not None:
        gate.flush()
        text = gate.incoming(text)
    return text, err


def extract_json_from_llm(text: str) -> Optional[dict]:
    """
    Extract the first valid JSON object from an LLM response.
    Handles reasoning tags (<think>...</think>), markdown code blocks, and
    surrounding prose. Uses raw_decode to find the first parseable object.
    """
    # Strip thinking blocks
    clean = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()

    # Strip markdown code fences: ```json { ... } ```
    clean = re.sub(r'```(?:json)?\s*', '', clean)
    clean = re.sub(r'```', '', clean).strip()

    # Walk the string looking for a valid JSON object starting at each '{'
    decoder = json.JSONDecoder()
    idx = 0
    while idx < len(clean):
        start = clean.find('{', idx)
        if start == -1:
            break
        try:
            obj, _ = decoder.raw_decode(clean, start)
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            pass
        idx = start + 1

    logger.debug(f"[llm_utils] extract_json_from_llm: no valid JSON found in: {text[:300]!r}")
    return None


# ─────────────────────────────────────────────────────────────────────────────
# Les 5 aides de haut niveau ci-dessous (transcriber + describer + reader).
#
# `_APPEL_LLM` — LE CONTRAT, écrit une fois ici plutôt que redécouvert 10 fois.
#
# Elles appelaient `ollama_chat()` EN DIRECT jusqu'au 2026-09-09 : elles étaient donc
# LOCAL-ONLY par construction — ni routage cloud, ni clé API d'utilisateur, alors que
# `llm_chat()` (LiteLLM, ROADMAP §8d) était déjà adopté par 5 autres consommateurs
# (assistant_engine, prompt_enrichment, qc, translator, prospect_agents).
#
# Deux règles, et elles ne sont pas cosmétiques :
#
# 1. **`model or None`, jamais `model`.** Le défaut de ces signatures est `''`, et la
#    branche cloud de `llm_chat` teste `if model is None` pour appliquer le défaut du
#    fournisseur. Une chaîne VIDE passe ce test, et produit le modèle `"openai/"` —
#    une erreur distante, pas une exception locale.
# 2. **`provider` remonte à l'appelant.** Aucun des 5 consommateurs déjà adoptés ne se
#    repose sur `settings.LITELLM_PROVIDER` : tous passent un `provider` explicite,
#    résolu AVEC leur modèle. Le laisser implicite ici marierait un modèle résolu
#    localement (`gemma4:e4b`) à un fournisseur global cloud — le seul appariement que
#    `llm_chat` ne peut pas rattraper. `None` = « le réglage global décide », ce qui
#    reproduit à l'octet le comportement d'avant tant que `LITELLM_PROVIDER='ollama'`
#    (sa valeur par défaut, `settings.py:845`).
# 3. **`temperature` remonte aussi** (2026-10-21) : `STEADY_TEMPERATURE` par défaut — l'appelant
#    sans réglage (le transcriber) garde ses 0,3 ; une app dont la card porte le réglage
#    (`temperature_param`) passe SA valeur, `None` voulant dire « celle du modèle ».
#    Graine et top_p (2026-10-22) : `None` par défaut — rien d'envoyé ; l'app dont la card les
#    porte passe les siens (`**param_schema.sampling_of(item, 'llm_')`).
# ─────────────────────────────────────────────────────────────────────────────

#: LA règle d'emploi du contexte d'une card, dite au modèle : ici, et par la pipeline de prompts
#: (`prompt_pipeline`, une consigne qu'un contexte accompagne).
CONTEXT_RULE = ("Contexte fourni par l'utilisateur pour cette tâche (documents de référence). Sers-t'en "
                "pour les noms propres, les sigles, les termes et les faits ; ne le résume pas et ne le "
                "recopie pas.")


def with_context(messages: list, context: str) -> list:
    """Les `messages` d'un appel, avec le CONTEXTE de la card (`common/utils/card_context`,
    2026-12-02) : des documents que l'utilisateur a joints à CETTE card (ou choisis dans son RAG),
    ajoutés au message SYSTÈME — pour les noms, sigles et faits, jamais comme un texte à résumer ou
    à recopier. Dans le premier message système, jamais un second : certains gabarits de
    conversation n'en acceptent qu'un, en tête. Sans contexte, les messages inchangés. LA règle,
    que lisent les fonctions de résumé et de cohérence (`context=`)."""
    context = (context or '').strip()
    if not context:
        return messages
    block = f"{CONTEXT_RULE}\n\n{context}"
    if messages and messages[0].get('role') == 'system':
        head = dict(messages[0], content=f"{messages[0].get('content') or ''}\n\n{block}".strip())
        return [head] + list(messages[1:])
    return [{'role': 'system', 'content': block}] + list(messages)


def generate_meeting_summary(
    text: str,
    language: str = 'fr',
    speakers: Optional[list] = None,
    model: str = '',
    provider: Optional[str] = None,
    temperature: Optional[float] = STEADY_TEMPERATURE,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    context: str = '',
    user=None,
) -> str:
    """
    Generate a structured meeting summary (compte-rendu de réunion).

    Args:
        text:     Transcript or meeting text (truncated to ~8000 chars).
        language: 'fr' | 'en'
        speakers: Optional list of speaker IDs from diarization.
        model:    Model name. `''` ⇒ résolu par le funnel (cf. `_APPEL_LLM`).
        provider: Fournisseur LiteLLM. `None` ⇒ `settings.LITELLM_PROVIDER`.
        user:     Le compte pour qui l'appel part : un fournisseur DISTANT reçoit SA clé, son plafond
                  et sa porte de confidentialité (`chat_for_user`, 2026-12-10). None : la clé de l'instance.

    Returns:
        Formatted meeting summary as a markdown string.
        Falls back to truncated input on failure.
    """
    lang_label = "en français" if language == 'fr' else "in English"
    participants_hint = (
        f"\nParticipants identifiés par la diarisation : {', '.join(speakers)}"
        if speakers else ""
    )

    truncated = text[:8000] + ('…' if len(text) > 8000 else '')

    messages = [
        {
            "role": "system",
            "content": (
                "Tu es un assistant spécialisé dans la rédaction de comptes-rendus de réunion. "
                f"Réponds toujours {lang_label} avec un JSON valide et rien d'autre."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Génère un compte-rendu structuré de cette réunion.{participants_hint}\n\n"
                "Retourne un JSON avec ces clés :\n"
                '- "summary": résumé exécutif en 2-4 phrases\n'
                '- "topics": liste des sujets abordés (strings)\n'
                '- "decisions": liste des décisions prises (strings, peut être vide)\n'
                '- "action_items": liste des actions à mener avec responsable si identifiable (strings)\n'
                '- "participants": liste des participants identifiés (strings, peut être vide)\n\n'
                f"Transcription :\n{truncated}\n\n"
                "Réponds UNIQUEMENT avec le JSON."
            ),
        },
    ]
    messages = with_context(messages, context)

    # think=False + budget suffisant + retry (cf. generate_structured_summary).
    result_text, error = chat_for_user(messages, model=model or None, provider=provider, user=user, temperature=temperature, seed=seed, top_p=top_p,
                                  think=False, num_predict=4096)
    if not result_text:
        result_text, error = chat_for_user(messages, model=model or None, provider=provider, user=user, temperature=temperature, seed=seed, top_p=top_p,
                                      think=False, num_predict=4096)

    if error or not result_text:
        logger.warning(f"[llm_utils] generate_meeting_summary failed: {error}")
        return truncated

    data = extract_json_from_llm(result_text)
    if not data:
        logger.warning(f"[llm_utils] Could not parse JSON from meeting summary. Raw: {result_text[:400]!r}")
        return truncated

    # Render as structured markdown
    lines: list[str] = []
    if language == 'fr':
        lines.append("## Compte-rendu de réunion\n")
        if data.get("summary"):
            lines += ["### Résumé exécutif", data["summary"], ""]
        if data.get("participants"):
            lines += ["### Participants"] + [f"- {p}" for p in data["participants"]] + [""]
        if data.get("topics"):
            lines += ["### Points abordés"] + [f"- {t}" for t in data["topics"]] + [""]
        if data.get("decisions"):
            lines += ["### Décisions prises"] + [f"- {d}" for d in data["decisions"]] + [""]
        if data.get("action_items"):
            lines += ["### Actions à mener"] + [f"- {a}" for a in data["action_items"]]
    else:
        lines.append("## Meeting Summary\n")
        if data.get("summary"):
            lines += ["### Executive Summary", data["summary"], ""]
        if data.get("participants"):
            lines += ["### Participants"] + [f"- {p}" for p in data["participants"]] + [""]
        if data.get("topics"):
            lines += ["### Topics Discussed"] + [f"- {t}" for t in data["topics"]] + [""]
        if data.get("decisions"):
            lines += ["### Decisions Made"] + [f"- {d}" for d in data["decisions"]] + [""]
        if data.get("action_items"):
            lines += ["### Action Items"] + [f"- {a}" for a in data["action_items"]]

    return '\n'.join(lines)


#: Combien de caractères une relecture donne au modèle à la fois — le texte ENTIER est lu, morceau
#: après morceau (jusqu'au 2026-12-04 il était coupé à 6 000 caractères, et le score d'un long
#: entretien ne jugeait que son début).
REVIEW_CHUNK = 4000
#: Ce que le modèle voit du morceau précédent, pour ne pas prendre une phrase coupée pour un défaut.
REVIEW_OVERLAP = 400
#: Remarques générales gardées sur un texte entier : au-delà, ce sont les passages qui disent tout.
MAX_REVIEW_NOTES = 12

#: CE QUI EST UN DÉFAUT, selon qu'on peut reformuler ou non (`TRANSCRIBER_CORRECTION §8.4`). Un
#: verbatim garde ses hésitations, répétitions et phrases inachevées : ce sont des données.
_REWORDING_RULE = (
    "Pour chaque passage à corriger (mot manifestement faux, répétition, phrase tronquée, "
    "incohérence, changement de langue inattendu), propose la correction la PLUS COURTE possible : "
    "seulement les mots à changer, jamais une phrase déjà correcte.")
_VERBATIM_RULE = (
    "C'est un VERBATIM : les hésitations, répétitions, phrases inachevées et maladresses sont de la "
    "vraie parole, elles ne sont PAS des défauts. N'en signale aucune et ne propose AUCUNE "
    "reformulation. Signale SEULEMENT les passages probablement mal entendus : un mot qui n'a aucun "
    "sens à cet endroit, un nom ou un sigle douteux, un changement de langue inattendu, les mêmes "
    "mots répétés en boucle sans fin.")


def review_chunks(text: str, size: int = REVIEW_CHUNK) -> list:
    """`[(place, morceau)]` : le texte entier, coupé entre deux lignes — une ligne plus longue que
    `size` l'est après une phrase, à défaut après un mot. Rien ne se perd : mis bout à bout, les
    morceaux SONT le texte."""
    chunks, place = [], 0
    while place < len(text):
        end = min(len(text), place + size)
        if end < len(text):
            window = text[place:end]
            cut = max(window.rfind('\n') + 1, 0)
            if cut < size // 4:
                cut = max((m.end() for m in re.finditer(r'[.!?…]\s+|[。！？]\s*', window)), default=0)
            if cut < size // 4:
                cut = window.rfind(' ') + 1
            end = place + (cut or len(window))
        chunks.append((place, text[place:end]))
        place = end
    return chunks


def _json_answer(messages, what: str, **call):
    """Le JSON que rend le modèle, `{}` s'il n'en rend pas — un nouvel essai sur une réponse vide ou
    illisible (intermittence d'Ollama). `think=False` : une sortie JSON n'a pas de raisonnement à
    payer sur son budget (réponses vides des modèles « thinking »). Rend `(données, erreur)`."""
    error = None
    for _ in range(2):
        answer, error = chat_for_user(messages, think=False, num_predict=4096, **call)
        if answer:
            data = extract_json_from_llm(answer)
            if data:
                return data, None
            error = 'réponse illisible'
    logger.warning(f"[llm_utils] {what}: {error or 'réponse vide'}")
    return {}, error or 'réponse vide'


def verify_text_coherence(
    text: str,
    content_hint: str = 'transcription',
    language: str = 'fr',
    model: str = '',
    provider: Optional[str] = None,
    temperature: Optional[float] = STEADY_TEMPERATURE,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    context: str = '',
    rewording: bool = True,
    on_part=None,
    user=None,
) -> dict:
    """
    Relit un texte ENTIER et propose des corrections PASSAGE PAR PASSAGE.

    Args:
        text:         Le texte, sans limite de longueur : il est lu par morceaux (`review_chunks`).
        content_hint: 'transcription' | 'description' | 'audio' | 'video' | 'image' | 'text' | 'meeting'
        language:     'fr' | 'en'
        model:        Model name. `''` ⇒ résolu par le funnel (cf. `_APPEL_LLM`).
        provider:     Fournisseur LiteLLM. `None` ⇒ `settings.LITELLM_PROVIDER`.
        rewording:    `False` : un verbatim — les passages douteux sont SIGNALÉS, aucun remplacement
                      n'est proposé.
        on_part:      `on_part(lus, total)` après chaque morceau.
        user:         Le compte pour qui l'appel part (cf. `generate_meeting_summary`).

    Returns:
        {
            "score":      int (0-100),  # moyenne des morceaux, pondérée par leur longueur
            "notes":      [str, ...],   # remarques générales (empty list if none)
            "proposals":  [dict, ...],  # `text_proposals.proposal`, `at` = place dans `text`
            "suggestion": str,          # le texte entier, propositions appliquées
        }
    Lève `RuntimeError` si AUCUN morceau n'a pu être relu ; un morceau perdu est dit dans les notes.
    """
    from wama.common.services import text_proposals
    content_labels = {
        'transcription': 'transcription audio',
        'description':   'description de contenu',
        'audio':         'contenu audio',
        'video':         'contenu vidéo',
        'image':         "description d'image",
        'text':          'texte',
        'meeting':       'compte-rendu de réunion',
    }
    label = content_labels.get(content_hint, 'texte')
    lang_label = "en français" if language == 'fr' else "in English"
    replacement_key = ('"replacement": ce qui remplace ce passage, ' if rewording else '')
    chunks = [(place, part) for place, part in review_chunks(text or '') if part.strip()]
    scored, notes, proposals, lost, error = [], [], [], 0, None
    for rank, (place, part) in enumerate(chunks):
        before = text[max(0, place - REVIEW_OVERLAP):place].strip()
        messages = with_context([
            {"role": "system", "content": (
                "Tu es un expert en contrôle qualité de textes issus de l'IA. "
                f"Réponds toujours {lang_label} avec un JSON valide et rien d'autre.")},
            {"role": "user", "content": (
                f"Relis cette {label}"
                + (f" (partie {rank + 1} sur {len(chunks)})" if len(chunks) > 1 else '') + ".\n\n"
                + (_REWORDING_RULE if rewording else _VERBATIM_RULE) + "\n\n"
                "Retourne un JSON avec ces clés :\n"
                '- "score": note de qualité de 0 à 100 (100 = parfait, sans aucun défaut)\n'
                '- "notes": au plus 3 remarques générales sur cette partie (liste de strings, vide '
                "si tout va bien)\n"
                '- "passages": liste des passages concernés, vide si aucun. Chacun : {"passage": les '
                "mots EXACTS du texte, recopiés sans rien changer, sur une seule ligne, "
                f'{replacement_key}"severity": "error" (à corriger) ou "warn" (à vérifier), '
                '"reason": le problème en quelques mots}\n\n'
                + (f"Juste avant (à ne pas relire) :\n…{before}\n\n" if before else '')
                + f"Texte à relire :\n{part}\n\nRéponds UNIQUEMENT avec le JSON.")},
        ], context)
        data, failed = _json_answer(messages, 'verify_text_coherence', model=model or None,
                                    provider=provider, user=user, temperature=temperature,
                                    seed=seed, top_p=top_p)
        if failed:
            lost, error = lost + 1, failed
        else:
            try:
                scored.append((max(0, min(100, int(float(data.get('score') or 0)))), len(part)))
            except (TypeError, ValueError):
                pass
            notes += [str(n).strip() for n in (data.get('notes') or []) if str(n).strip()]
            for remark in data.get('passages') or []:
                found = text_proposals.from_remark(part, remark, place, rewording)
                if found and not any(p['at'] == found['at'] and p['passage'] == found['passage']
                                     for p in proposals):
                    proposals.append(found)
        if on_part:
            on_part(rank + 1, len(chunks))
    if not scored:
        raise RuntimeError(error or "Aucune réponse exploitable du modèle")
    notes = list(dict.fromkeys(notes))
    if len(notes) > MAX_REVIEW_NOTES:
        notes = notes[:MAX_REVIEW_NOTES] + [f"… et {len(notes) - MAX_REVIEW_NOTES} autres remarques."]
    if lost:
        notes.insert(0, f"{lost} partie(s) sur {len(chunks)} n'ont pas pu être relues : le score ne "
                        "les compte pas.")
    weight = sum(size for _, size in scored)
    proposals.sort(key=lambda p: p['at'])
    return {
        "score":      round(sum(score * size for score, size in scored) / weight),
        "notes":      notes,
        "proposals":  proposals,
        "suggestion": text_proposals.applied(text, proposals),
    }


#: Lecture d'un score de cohérence : (plancher, niveau) — la couleur que lui donne l'aperçu
#: commun (celle des modales de résultat du describer et du transcriber, 2026-10-13).
COHERENCE_LEVELS = ((80, 'success'), (50, 'warning'), (0, 'danger'))


def build_coherence_report(score, notes, suggestion, original) -> Optional[dict]:
    """Le rapport de `verify_text_coherence` tel qu'un élément l'a GARDÉ, sous la forme que
    l'aperçu commun montre (`ProcessSpec.result_format='coherence'`) : `{score, level, notes,
    suggestion, original}` — `original` est le texte VÉRIFIÉ, que la face met en regard de la
    version proposée. Les notes gardées en un texte (une par ligne) redeviennent une liste.
    None : pas de score, rien n'a été vérifié."""
    if score is None:
        return None
    score = int(score)
    if isinstance(notes, str):
        notes = notes.splitlines()
    return {'score': score,
            'level': next((level for floor, level in COHERENCE_LEVELS if score >= floor),
                          COHERENCE_LEVELS[-1][1]),
            'notes': [str(n).strip() for n in (notes or []) if str(n).strip()],
            'suggestion': (suggestion or '').strip(),
            'original': (original or '').strip()}


def coherence_report_text(report: dict) -> str:
    """Le rapport en TEXTE — ce que Copier emporte et ce qui identifie la face."""
    parts = [f"Score : {report['score']}/100"]
    if report.get('notes'):
        parts += ['', 'Remarques :'] + [f"• {note}" for note in report['notes']]
    if report.get('suggestion'):
        parts += ['', 'Version proposée :', report['suggestion']]
    return '\n'.join(parts)


#: Combien d'unités (paragraphes, segments) une demande donne au modèle à la fois — borné aussi par
#: `REVIEW_CHUNK` caractères.
EDIT_UNITS = 60


def propose_edits(
    units: list,
    instruction: str,
    model: str = '',
    provider: Optional[str] = None,
    temperature: Optional[float] = STEADY_TEMPERATURE,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    context: str = '',
    inserting: bool = False,
    on_part=None,
) -> list:
    """Applique une CONSIGNE à un texte découpé en `units` (paragraphes ou segments), et ne rend que
    ce qui change : `[(rang, nouveau texte, raison)]`.

    `inserting` : le modèle peut ajouter des paragraphes — rendus à la suite de celui qu'ils suivent
    (`rang`, texte du paragraphe + ajout). Les unités non citées restent telles quelles : c'est ce qui
    permet de rédiger une section sans récrire le document (ROADMAP §21.5). Le texte garde SA langue,
    sauf si la consigne en demande une autre. Lève `RuntimeError` si aucun morceau n'a rendu de
    réponse."""
    batches, size = [[]], 0
    for rank, unit in enumerate(units):
        if not (unit or '').strip():
            continue
        if batches[-1] and (size + len(unit) > REVIEW_CHUNK or len(batches[-1]) >= EDIT_UNITS):
            batches.append([])
            size = 0
        batches[-1].append(rank)
        size += len(unit)
    batches = [batch for batch in batches if batch]
    added = ('Pour AJOUTER un paragraphe après le numéro N : {"after": N, "text": "<le paragraphe '
             'ajouté>", "reason": "…"}. Une ligne qui commence par « # » est un TITRE : il reste tel '
             "quel, et ce que sa section doit contenir s'ajoute après lui. " if inserting else '')
    edits, answered, error = {}, False, None
    for done, batch in enumerate(batches):
        numbered = '\n\n'.join(f"[{rank}] {units[rank].strip()}" for rank in batch)
        messages = with_context([
            {"role": "system", "content": (
                "Tu modifies un texte selon la consigne de son auteur, sans rien inventer que la "
                "consigne ou le contexte ne donne. Écris dans la langue du texte, sauf si la consigne "
                "en demande une autre. Réponds avec un JSON valide et rien d'autre.")},
            {"role": "user", "content": (
                f"CONSIGNE : {instruction.strip()}\n\n"
                "Voici le texte, en parties numérotées. Retourne un JSON "
                '{"edits": [{"i": <numéro>, "text": "<la partie entière, modifiée>", "reason": '
                '"<ce qui change, en quelques mots>"}]}. '
                f"{added}Ne cite QUE les parties qui changent ; garde leur mise en forme. Liste vide "
                "si la consigne ne demande rien ici.\n\n"
                f"{numbered}\n\nRéponds UNIQUEMENT avec le JSON.")},
        ], context)
        data, failed = _json_answer(messages, 'propose_edits', model=model or None, provider=provider,
                                    temperature=temperature, seed=seed, top_p=top_p)
        error = failed or error
        answered = answered or not failed
        for edit in data.get('edits') or []:
            if not isinstance(edit, dict):
                continue
            new, reason = str(edit.get('text') or '').strip(), str(edit.get('reason') or '').strip()
            try:
                follows = 'i' not in edit and 'after' in edit
                rank = int(edit['after'] if follows else edit['i'])
            except (KeyError, TypeError, ValueError):
                continue
            if rank not in batch or not new or (follows and not inserting):
                continue
            unit = units[rank].strip()
            # Un titre de section n'est pas réécrit : ce qu'on demande d'y mettre le SUIT.
            if inserting and not follows and unit.startswith('#') and not new.startswith('#'):
                follows = True
            kept = edits.setdefault(rank, {'text': unit, 'added': [], 'reasons': []})
            if follows:
                kept['added'].append(new)
            else:
                kept['text'] = new
            kept['reasons'] += [reason] if reason else []
        if on_part:
            on_part(done + 1, len(batches))
    if batches and not answered:
        raise RuntimeError(error or "Aucune réponse exploitable du modèle")
    out = [(rank, '\n\n'.join([kept['text'], *kept['added']]), ' · '.join(dict.fromkeys(kept['reasons'])))
           for rank, kept in sorted(edits.items())]
    return [(rank, text, reason) for rank, text, reason in out if text != units[rank].strip()]


#: Ce que le juge voit du texte de part et d'autre d'un désaccord (caractères).
JUDGE_CONTEXT = 220
#: Désaccords jugés par appel : au-delà, la réponse s'allonge et se perd.
JUDGE_BATCH = 25


def judge_readings(
    text: str,
    proposals: list,
    model: str = '',
    provider: Optional[str] = None,
    temperature: Optional[float] = STEADY_TEMPERATURE,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    context: str = '',
    source: str = 'source',
    unanswered: Optional[list] = None,
    user=None,
) -> list:
    """Le JUGE des désaccords entre deux lectures indépendantes d'une même source (2026-12-05,
    décision de Fabien, piste C du concile) : pour chaque proposition `{at, passage, replacement}`
    faite sur `text`, laquelle des deux versions est la plus vraisemblable À CET ENDROIT du texte —
    orthographe, sens, accord, sigle cohérent avec le reste. Rend une liste parallèle : True (le
    remplacement), False (le passage), None (indécis, signalement sans remplacement, ou pas de
    réponse).

    Le modèle ne voit que du TEXTE, jamais la page : il départage deux lectures, il ne relit pas (une
    révision s'ancre sur ce qu'on lui montre, mesuré le 2026-12-04). Les deux versions s'affichent dans
    un ordre qui ALTERNE d'un désaccord à l'autre, pour qu'une préférence de position ne passe pas pour
    un jugement. `source` dit ce qui a été lu deux fois, dans les mots de l'app (« page, souvent
    manuscrite… » pour le Reader). `unanswered` (une liste) reçoit les rangs restés SANS réponse —
    un lot en échec, un numéro oublié —, que « None » confondrait avec un « ? » du modèle (mesuré le
    2026-12-06 : 32 appels en échec sur un juge, 1 642 désaccords « indécis » sur 2 008). `user` : le
    compte de la card, pour un juge DISTANT (sa clé, sa porte de confidentialité, `chat_for_user`). Lève
    `RuntimeError` si aucun appel n'a rendu de réponse."""
    verdicts = [None] * len(proposals)
    judged = [rank for rank, p in enumerate(proposals)
              if (p.get('replacement') or '').strip() and (p.get('passage') or '').strip()]
    answered, error = not judged, None
    for start in range(0, len(judged), JUDGE_BATCH):
        batch, lines = judged[start:start + JUDGE_BATCH], []
        for rank in batch:
            item = proposals[rank]
            at = int(item.get('at') or 0)
            end = at + len(item['passage'])
            around = (text[max(0, at - JUDGE_CONTEXT):at] + '⟦' + text[at:end] + '⟧'
                      + text[end:end + JUDGE_CONTEXT])
            pair = (item['passage'], item['replacement'])
            one, two = pair if rank % 2 == 0 else pair[::-1]
            lines.append(f"[{rank}] contexte : …{' '.join(around.split())}…\n"
                         f"    version 1 : {' '.join(one.split())}\n"
                         f"    version 2 : {' '.join(two.split())}")
        messages = with_context([
            {"role": "system", "content": (
                f"Deux lectures INDÉPENDANTES d'une même {source} diffèrent aux endroits numérotés. "
                "Tu ne vois pas l'original : tu juges laquelle "
                "des deux versions est la plus vraisemblable à cet endroit du texte — orthographe, "
                "sens, accord, sigle ou nom cohérent avec le reste. Une abréviation peut être juste. "
                "Si aucune ne l'emporte nettement, réponds \"?\". Réponds avec un JSON valide et rien "
                "d'autre.")},
            {"role": "user", "content": (
                "Le passage en désaccord est entre ⟦ ⟧ dans le contexte de la première lecture.\n\n"
                + '\n\n'.join(lines)
                + '\n\nRetourne {"picks": [{"i": <numéro>, "pick": "1" | "2" | "?"}]}, un par '
                  "numéro. Réponds UNIQUEMENT avec le JSON.")},
        ], context)
        data, failed = _json_answer(messages, 'judge_readings', model=model or None, provider=provider,
                                    user=user, temperature=temperature, seed=seed, top_p=top_p)
        error = failed or error
        answered = answered or not failed
        heard = set()
        for pick in data.get('picks') or []:
            if not isinstance(pick, dict):
                continue
            try:
                rank = int(pick.get('i'))
            except (TypeError, ValueError):
                continue
            choice = str(pick.get('pick') or '').strip()
            if rank not in batch:
                continue
            heard.add(rank)
            if choice not in ('1', '2'):
                continue
            second_shown = (choice == '2')
            # Rang pair : version 1 = le passage ; rang impair : version 1 = le remplacement.
            verdicts[rank] = second_shown if rank % 2 == 0 else not second_shown
        if unanswered is not None:
            unanswered.extend(rank for rank in batch if rank not in heard)
    if not answered:
        raise RuntimeError(error or "Aucune réponse exploitable du modèle")
    return verdicts


def suggest_speaker_names(
    segments: list,
    language: str = 'fr',
    model: str = '',
    provider: Optional[str] = None,
    temperature: Optional[float] = STEADY_TEMPERATURE,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    user=None,
) -> dict:
    """Propose des noms d'intervenants à partir des présentations dans la transcription.

    Cherche les indices d'identité (« je suis X », « bonjour, ici Y », « je passe la
    parole à Z ») pour associer un nom à chaque libellé de locuteur (SPEAKER_NN).

    Args:
        segments: liste de dicts {'speaker_id': str, 'text': str} (libellés canoniques).
        language: 'fr' | 'en'.
        model:    Model name. `''` ⇒ résolu par le funnel (cf. `_APPEL_LLM`).
        provider: Fournisseur LiteLLM. `None` ⇒ `settings.LITELLM_PROVIDER`.
        user:     Le compte pour qui l'appel part (cf. `generate_meeting_summary`) — un distant
                  passe par SA clé (`chat_for_user`, 2026-12-12 ; avant, `llm_chat` sans compte).

    Returns:
        {SPEAKER_NN: "Nom proposé"} — uniquement les locuteurs pour lesquels un nom
        plausible est trouvé. **Ne lève jamais** : renvoie {} en cas d'échec.
    """
    from wama.transcriber.utils.speakers import normalize_speaker_label
    items = []
    for s in segments:
        spk = normalize_speaker_label(s.get('speaker_id'))
        txt = (s.get('text') or '').strip()
        if spk and txt:
            items.append((spk, txt))
    if not items:
        return {}
    speakers = []
    for spk, _ in items:
        if spk not in speakers:
            speakers.append(spk)
    lang_label = "en français" if language == 'fr' else "in English"
    # On limite le contexte : début de réunion = là où on se présente le plus souvent.
    lines = [f"{spk}: {txt[:200]}" for spk, txt in items[:120]]
    messages = [
        {"role": "system", "content": (
            "Tu es un assistant qui identifie le nom des intervenants d'une transcription "
            f"à partir de leurs présentations. Réponds toujours {lang_label} avec un JSON "
            "valide et rien d'autre.")},
        {"role": "user", "content": (
            "Voici une transcription : chaque ligne commence par l'identifiant du locuteur "
            "puis son texte. À partir des présentations (« je suis … », « ici … », « je passe "
            "la parole à … », appels par le prénom, etc.), associe un NOM à chaque identifiant. "
            "N'invente aucun nom : si tu n'as pas d'indice fiable pour un locuteur, ne l'inclus pas.\n\n"
            f"Identifiants présents : {', '.join(speakers)}\n\n"
            f"Transcription :\n{chr(10).join(lines)}\n\n"
            'Retourne UNIQUEMENT un JSON : {"speakers": [{"id": "SPEAKER_00", "name": "Prénom Nom"}, ...]}.')},
    ]
    try:
        result_text, error = chat_for_user(messages, model=model or None, provider=provider, user=user,
                                           temperature=temperature, seed=seed, top_p=top_p,
                                           think=False, num_predict=1024)
        if not result_text:
            result_text, error = chat_for_user(messages, model=model or None, provider=provider,
                                               user=user, temperature=temperature, seed=seed,
                                               top_p=top_p, think=False, num_predict=1024)
        if error or not result_text:
            logger.warning(f"[llm_utils] suggest_speaker_names: {error or 'réponse vide'}")
            return {}
        data = extract_json_from_llm(result_text)
        if not data:
            return {}
        out = {}
        for it in (data.get("speakers") or []):
            sid = normalize_speaker_label(it.get("id"))
            name = str(it.get("name", "")).strip()
            if sid and name and sid in speakers:
                out[sid] = name[:120]
        return out
    except Exception as e:
        logger.warning(f"[llm_utils] suggest_speaker_names failed: {e}")
        return {}


def generate_structured_summary(
    text: str,
    content_hint: str = 'transcription',
    language: str = 'fr',
    model: str = '',
    provider: Optional[str] = None,
    temperature: Optional[float] = STEADY_TEMPERATURE,
    seed: Optional[int] = None,
    top_p: Optional[float] = None,
    context: str = '',
    user=None,
) -> dict:
    """
    Generate a structured summary (summary, key_points, action_items).

    Args:
        text:         Source text to summarize (will be truncated to ~8000 chars).
        content_hint: 'transcription' | 'description' | 'audio' | 'video'
        language:     'fr' | 'en'
        model:        Model name. `''` ⇒ résolu par le funnel (cf. `_APPEL_LLM`).
        provider:     Fournisseur LiteLLM. `None` ⇒ `settings.LITELLM_PROVIDER`.
        user:         Le compte pour qui l'appel part (cf. `generate_meeting_summary`).

    Returns:
        {
            "summary":      str,
            "key_points":   [str, ...],
            "action_items": [str, ...],
        }
        Empty strings / lists on failure.
    """
    lang_label = "en français" if language == 'fr' else "in English"
    content_type_label = {
        'transcription': 'réunion ou entretien',
        'description':   'document ou média',
        'audio':         'contenu audio',
        'video':         'contenu vidéo',
    }.get(content_hint, 'document')

    truncated = text[:8000] + ('…' if len(text) > 8000 else '')

    messages = [
        {
            "role": "system",
            "content": (
                f"Tu es un assistant d'analyse documentaire. "
                f"Réponds toujours {lang_label} avec un JSON valide et rien d'autre."
            ),
        },
        {
            "role": "user",
            "content": (
                f"Analyse ce contenu ({content_type_label}) et retourne un JSON avec ces clés :\n"
                f'- "summary": résumé en 2-3 phrases\n'
                f'- "key_points": liste de 3-5 points clés (strings)\n'
                f'- "action_items": liste d\'actions identifiées (strings, peut être vide)\n\n'
                f"Contenu :\n{truncated}\n\n"
                f"Réponds UNIQUEMENT avec le JSON, sans texte avant ou après."
            ),
        },
    ]
    messages = with_context(messages, context)

    # think=False (sortie JSON) + num_predict suffisant + 1 retry : sans ça, un texte long
    # fait que le modèle « thinking » épuise son budget en raisonnement → JSON vide.
    result_text, error = chat_for_user(messages, model=model or None, provider=provider, user=user, temperature=temperature, seed=seed, top_p=top_p,
                                  think=False, num_predict=4096)
    if not result_text:
        result_text, error = chat_for_user(messages, model=model or None, provider=provider, user=user, temperature=temperature, seed=seed, top_p=top_p,
                                      think=False, num_predict=4096)

    if error or not result_text:
        logger.warning(f"[llm_utils] generate_structured_summary failed: {error}")
        raise RuntimeError(error or "No response from Ollama")

    data = extract_json_from_llm(result_text)
    if not data:
        logger.warning(f"[llm_utils] Could not parse JSON from structured summary. Raw: {result_text[:400]!r}")
        raise RuntimeError("Could not parse JSON response from Ollama")

    return {
        "summary":      str(data.get("summary", "")),
        "key_points":   [str(p) for p in data.get("key_points", []) if p],
        "action_items": [str(a) for a in data.get("action_items", []) if a],
    }
