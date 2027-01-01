"""
PromptPipeline commune (ROADMAP §16.6) — UN point d'entrée pour tout prompt utilisateur de WAMA.

Au lieu d'une fonction de traduction dédiée par app (glu), chaque app appelle
`process_prompt(prompt, kind=..., model_capabilities=..., ...)` et la pipeline applique la chaîne :
  détection langue → routing+traduction si besoin → [enrichissement selon KIND] → [RAG] → [fichiers réf.].

Le **KIND** déclare la nature du prompt (l'enrichissement diffère) :
- 'generative' : prompt de génération (SDXL/Flux/Qwen-image…) → traduire selon les capacités du modèle.
- 'concept'    : concept(s) pour un modèle text-promptable EN (SAM3) → forcer l'anglais.
- 'intent'     : intention pour un LLM (assistant) → généralement direct (LLM multilingue).
- 'text'       : texte générique.

v0 = détection langue + routing ([[lang_routing]]) + traduction ([[translator]]). Les hooks
enrichissement / RAG / compréhension de fichiers de référence sont prévus (no-op pour l'instant).
Fail-safe : toute erreur → prompt original (aucune régression).
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

PROMPT_KINDS = ('generative', 'concept', 'intent', 'text')


def _user_lang(user):
    return getattr(getattr(user, 'profile', None), 'preferred_language', None) or 'en'


def _rappel_rag(prompt, user, *, k=3, semantic=False):
    """
    Rend `(extraits, sources)` tirés des fragments RAG visibles par `user`. Best-effort ABSOLU.

    Rend `([], [])` sur la moindre difficulté : un contexte manquant dégrade la réponse, une
    exception ici casserait la génération elle-même. Même précaution que le reste de la pipeline.

    ⚠ `semantic=False` PAR DÉFAUT — motif RÉVISÉ le 2026-08-21, après le réindex.

    L'ancienne justification invoquait deux raisons, dont l'une est devenue FAUSSE : « les 939
    fragments n'ont pas encore de vecteur ». Ils en ont désormais **939/939**. La laisser en place
    aurait fait lire au suivant une raison caduque et en tirer une mauvaise conclusion — c'est
    exactement la dérive que ce projet combat, et elle a été signalée par l'instance assistant.

    Le motif qui SUBSISTE est le seul vrai : la latence, **là où elle se voit**. Un rappel
    sémantique embarque la requête, donc charge l'embedder. Ici, ce coût s'ajouterait à **chaque
    génération**, en plein chemin navigateur — mesuré ~5 s sans résidence, ~300 ms avec (bge-m3,
    2026-08 ; l'embedder est plus lourd depuis la bascule vers qwen3-embedding:4b). C'est
    l'inverse de `tool_api.memory_recall`, passé en hybride le même jour : là-bas l'outil n'est
    appelé que si le LLM le décide et un tour LLM suit, donc l'attente s'y noie.

    À rebasculer si un jour ce hook sert un chemin non interactif (traitement par lot, tâche de
    fond), pas « quand ce sera prêt » : c'est prêt.
    """
    try:
        from ..memory import recall

        hits = recall(prompt, user=user, include_memory=False, semantic=semantic, k=k)
    except Exception:
        logger.debug('[prompt_pipeline] rappel RAG indisponible', exc_info=True)
        return [], []

    extraits, sources = [], []
    for h in hits:
        obj = h.obj
        # La source est CITÉE avec l'extrait : un contexte injecté sans provenance est
        # invérifiable par l'utilisateur, et c'est exactement ce qu'on reproche aux RAG opaques.
        sources.append(getattr(obj, 'source_id', '') or '')
        extraits.append(f"[{getattr(obj, 'source_id', '?')}] {obj.content}")
    return extraits, sources


#: Ce que dit au modèle le bloc replié, selon la LECTURE de la référence : un contexte de
#: contenu se reprend, une mise en page se reproduit sans que son texte soit repris.
_REFERENCE_BLOCKS = {
    'content': '[Reference context]',
    'form': ('[Layout reference — reproduce this LAYOUT and visual STYLE; '
             'never reuse its text]'),
}


def _fold_references(result, reference_files, reading, language, console, timeout, context_files=None):
    """Comprend les fichiers de référence et replie le bloc dans `result['prompt']` (en place) ; puis
    le CONTEXTE de la card, sous la règle commune de son emploi (`llm_utils.CONTEXT_RULE` : des noms et
    des faits, pas une matière à reprendre) et avec son propre budget (2026-12-03)."""
    from .llm_utils import CONTEXT_RULE
    from .reference_comprehension import comprehend_files
    for files, how, head in (
            (reference_files, reading, _REFERENCE_BLOCKS.get(reading, _REFERENCE_BLOCKS['content'])),
            (context_files, 'content', f'[{CONTEXT_RULE}]')):
        ctx = comprehend_files(files, language=language or 'en', console=console,
                               timeout=timeout, reading=how) if files else ''
        if ctx:
            base = str(result['prompt'] or '').strip()
            result['prompt'] = f"{base}\n\n{head}\n{ctx}" if base else f"{head}\n{ctx}"
            result['reference_context'] = True


def process_prompt(prompt, *, kind='generative', model_capabilities=None, model_type=None,
                   user=None, input_lang=None, glossary=None, enrich=False,
                   reference_files=None, console=None, timeout=120,
                   app=None, domain=None, rag=False, rag_k=3, rag_semantic=False,
                   prompt_contract=None, reference_reading='content', context_files=None,
                   translator=None, style=None, first_frame=None):
    """
    Traite un prompt selon les métadonnées (KIND + capacités du modèle cible).

    `enrich` : si True ET kind='generative', tente l'enrichissement (« upsampling »), si
    `enrichment_enabled(user)` le permet : la préférence `UserProfile.prompt_enrich` (défaut
    vrai) sous le kill switch plateforme `settings.WAMA_PROMPT_ENRICH` (défaut ON depuis le
    2026-07-30) — cf. [[prompt_enrichment]].

    `app`/`domain` : sélection du SKILL de consignes d'enrichissement ([[prompt_skills]],
    résolution `<app>-<domain>` → `<app>` → défaut). `domain` replie sur `model_type`.

    `prompt_contract` : contrat de SORTIE déclaré par le modèle CIBLE (`AIModel.prompt_contract`,
    porté par son manifeste — doctrine 2026-08-26 : le skill d'app = la méthode, le modèle = son
    contrat). Ajouté au system prompt d'enrichissement, il PRIME sur les règles de longueur/format
    du skill. Data-gated : None (aucun modèle ne déclare) = comportement d'avant, à l'octet.

    `style` : le style choisi sur la card (`prompt_skills.load_style`), pour une consigne
    'generative' : donné à l'enrichissement quand il a lieu ; sinon une passe met la consigne à ce
    style (`prompt_enrichment.restyle`) ; à défaut de modèle de langage, sa description courte
    s'ajoute à la consigne. Choisi, un style s'applique donc toujours.

    `first_frame` : la lecture de l'image dont part la génération (`app_metadata._first_frame`), donnée à
    l'enrichissement — qui s'y tient, ou s'abstient si elle n'a pas pu être lue.

    `reference_files` : chemin(s) de fichier(s) de référence fournis par l'utilisateur. S'ils
    existent, ils sont compris (image/doc/texte) et repliés dans le prompt comme contexte de
    grounding (cf. [[reference_comprehension]]). Data-gated : aucun coût si la liste est vide.
    `reference_reading` : `content` (ce que la référence dit) ou `form` (comment elle est faite —
    la référence de MISE EN PAGE, 2026-10-01), déclaré par la cible (`PROMPT_TARGETS`). Une
    consigne VIDE accompagnée d'une référence est traitée quand même : « fais comme ce document »
    se dit aussi sans un mot.
    `context_files` : les documents de CONTEXTE de la card — compris de même, repliés à part sous leur
    propre règle d'emploi ; seuls, ils n'ouvrent pas une consigne vide (un contexte n'est pas une demande).

    `rag` : si True ET `user` fourni, ajoute au prompt des extraits des documents de
    l'utilisateur (fragments `RagChunk` visibles par lui — cf. `WAMA_MEMORY.md`). OPT-IN et
    data-gated : sans rappel, le prompt sort inchangé. `rag_semantic=False` par défaut — voir
    `_rappel_rag` pour le pourquoi (coût GPU sur le chemin interactif + vecteurs pas encore
    calculés).

    `input_lang` : la langue de la consigne quand l'appelant la connaît ; sinon elle est DÉTECTÉE
    (`text_language.detect_text_language`, 2026-12-21), et celle du profil quand la détection n'est
    pas sûre (texte court, verdict faible). Mesuré avant d'écrire, sur les 146 consignes réelles des
    trois apps : 52 étaient tapées en anglais par un profil français, donc « traduites » vers
    l'anglais pour rien ; un seul verdict douteux (« piano ambiant, passe smoke handoff » → `it`).
    `translator` : le traducteur, quand l'appelant en tient un — sa clé de catalogue ou une fonction
    qui la rend (`pair=` : la paire de la traduction, 2026-12-25), appelée seulement si une
    traduction est due (le process « Préparation de la
    consigne » le tire alors, et le nomme à sa ligne) ; None = le tirage du service pour le compte.
    Tiré, il passe au suivant s'il ne répond pas ; une clé passée telle quelle est un CHOIX, qui
    échoue en le disant — une fonction dit le sien par son attribut `relay`
    (`instruction_process._translator`), `TranslatorService.relay`.

    Retourne {'prompt': traité, 'original': prompt, 'translated': bool, 'enriched': bool,
              'styled': bool,
              'reference_context': bool, 'rag': bool, 'rag_sources': list,
              'routing': dict|None, 'reason': str, 'input_lang': str, 'translator': str}.
    `console` : callback(msg) optionnel (transparence).
    """
    result = {'prompt': prompt, 'original': prompt, 'translated': False, 'enriched': False,
              'styled': False,
              'reference_context': False, 'rag': False, 'rag_sources': [],
              'routing': None, 'reason': 'direct'}
    if not prompt or not str(prompt).strip():
        # Rien à traduire ni à enrichir — mais une référence jointe se lit quand même.
        if reference_files and kind in ('generative', 'intent'):
            _fold_references(result, reference_files, reference_reading,
                             input_lang or _user_lang(user), console, timeout, context_files)
        return result

    try:
        from .lang_routing import routing_for_model, resolve_language_routing
        from .translator import TranslatorService

        from .text_language import detect_text_language
        lang = input_lang or detect_text_language(prompt) or _user_lang(user)
        result['input_lang'] = lang
        # 'concept' : le modèle attend des concepts en ANGLAIS (SAM3) → forcer EN-only.
        if kind == 'concept':
            routing = resolve_language_routing(['en'], input_lang=lang,
                                               has_text_input=True, has_text_output=False)
        else:
            routing = routing_for_model(model_capabilities, model_type, input_lang=lang,
                                        has_text_input=True, has_text_output=False)
        result['routing'] = routing
        result['reason'] = routing.get('reason', 'direct')

        # Des concepts DÉJÀ en anglais (compris au lancement précédent, ou tapés ainsi) ne se traduisent pas ; d'un
        # texte déjà compris (`enrich` faux) puis corrigé à la main, seuls ceux qui ne le sont pas.
        parts = [str(prompt)]
        if kind == 'concept' and routing.get('input_translate'):
            from wama.common.backends.detection_base import prompt_concepts
            from .detection_attributes import already_english
            concepts = prompt_concepts(prompt)
            if concepts and all(already_english(one) for one in concepts):
                parts = []
            elif not enrich:
                parts = concepts

        if routing.get('input_translate') and parts:
            # Le compte : le traducteur se tire pour lui (distants que son profil ouvre, sa garde) —
            # sauf quand l'appelant tient le sien (le select de la card, process « Consigne »).
            # La PAIRE de la traduction (2026-12-25) : la fonction de l'appelant tire sur ses phrases.
            from wama.common.catalog.measures import translation_group
            key = (translator(pair=translation_group(lang, routing.get('input_pivot')))
                   if callable(translator) else translator)
            service = TranslatorService(model=key or '', user=user,
                                        relay=getattr(translator, 'relay', None))
            done = [one if len(parts) > 1 and already_english(one) else
                    service.translate_input(routing, one, lang, glossary=glossary, timeout=timeout) for one in parts]
            said = [one if isinstance(one, str) else (one.get('text') if one.get('ok') else '') for one in done]
            if all(said):
                result['prompt'] = ', '.join(said)
                result['translated'] = True
                result['translator'] = service.model
                # Les traducteurs qui n'ont pas répondu avant celui-ci (la bascule du service).
                result['translation_relays'] = list(service.relays)
                if console and service.relays:
                    console("↪ Traduction : " + ' ; '.join(
                        f"{one['model']} n'a pas répondu ({one['error']})" for one in service.relays)
                        + f" — traduite par {service.model}.")
                if console:
                    pivot = routing['input_pivot']
                    why = ("ce modèle attend des concepts en anglais" if kind == 'concept'
                           else f"ce modèle ne gère pas « {lang} »")
                    console(f"🌐 Prompt traduit {lang}→{pivot} ({why}) — "
                            f"la génération utilise la version traduite.")
            else:
                # AUCUN traducteur n'a répondu — tiré, le service a déjà basculé de modèle en modèle
                # (`TranslatorService.translate`, 2026-12-22) ; choisi, il l'a dit : la consigne part
                # telle quelle, mais on le DIT — la face de la Consigne ne doit pas laisser croire
                # qu'il n'y avait rien à traduire.
                failed = next((one.get('error') for one in done
                               if isinstance(one, dict) and not one.get('ok')), '') or 'réponse vide'
                result['translation_error'] = f"{service.model} : {failed}"
                if console:
                    console(f"⚠ Traduction {lang}→{routing['input_pivot']} impossible "
                            f"({result['translation_error']}) — la consigne part telle quelle.")

        # ── Hook A : enrichissement génératif (§16.6), piloté par KIND + flag metadata ──
        # Actif par défaut, coupé par la préférence de l'utilisateur ou le kill switch plateforme
        # `WAMA_PROMPT_ENRICH` (`enrichment_enabled`). Enrichi dans la langue du prompt APRÈS routing (pivot si traduit,
        # sinon langue d'entrée que le modèle gère).
        if kind == 'generative' and enrich:
            from .prompt_enrichment import enrich_generative, enrichment_enabled
            # `user` transmis : la préférence utilisateur pilote (le réglage plateforme n'est
            # plus qu'un kill switch). Sans utilisateur résolu, seul le kill switch décide.
            if enrichment_enabled(user):
                from .prompt_skills import resolve_skill
                sk_name, sk_text = resolve_skill(app=app, domain=domain or model_type, kind=kind,
                                                 user=user)
                enr_lang = routing.get('input_pivot') if result['translated'] else lang
                enriched = enrich_generative(result['prompt'], language=enr_lang or 'en',
                                             glossary=glossary, console=console, timeout=timeout,
                                             skill_name=sk_name, skill_text=sk_text,
                                             contract=prompt_contract, said=str(prompt),
                                             style=(style or {}).get('text'), first_frame=first_frame)
                if enriched and enriched != result['prompt']:
                    result['prompt'] = enriched
                    result['enriched'] = True
                    result['styled'] = bool(style)

        # ── Le STYLE choisi, quand l'enrichissement ne l'a pas porté (2026-12-25) ──
        if kind == 'generative' and style:
            from .prompt_enrichment import enrichment_enabled, restyle, with_style_line
            if not result['styled'] and enrichment_enabled(user):
                spoken = routing.get('input_pivot') if result['translated'] else lang
                styled = restyle(result['prompt'], style, language=spoken or 'en',
                                 glossary=glossary, timeout=timeout, contract=prompt_contract)
                result['styled'] = bool(styled) and styled != result['prompt']
                result['prompt'] = styled or result['prompt']
            if not result['styled']:
                result['prompt'] = with_style_line(result['prompt'], style)
                result['styled'] = True
            if console:
                console(f"🎨 Consigne mise au style « {style['label']} ».")

        # ── Hook A bis : ADAPTATION « concept » — la phrase devient des CONCEPTS ──
        # ⚠⚠ CE HOOK MANQUAIT, et c'est ce qui rendait l'anonymisation SAM3 vide (mesuré le
        # 2026-09-23). Le skill `anonymizer-detection.md` existait depuis des semaines, il était
        # RÉSOLU par `resolve_skill`… et jamais appliqué : Hook A ci-dessus est gardé par
        # `kind == 'generative'`, donc un target `concept` ne pouvait PAS l'atteindre, même en
        # déclarant `enrich: True`. Le prompt partait donc tel quel au modèle de segmentation —
        # « Detect faces and license plates. » → 0 masque, aucune erreur, image inchangée.
        #
        # DEUX différences assumées avec l'enrichissement génératif :
        #   • `allow_shorter=True` : adapter un concept, c'est RACCOURCIR (voir `enrich_generative`) ;
        #   • PAS d'interrupteur maître `WAMA_PROMPT_ENRICH`. L'enrichissement génératif est un
        #     confort qu'on peut couper ; l'adaptation en concepts est ce SANS QUOI le modèle ne
        #     trouve rien. La couper rendrait la détection muette au lieu d'économiser.
        # Sans skill résolu, on ne fait RIEN (jamais le system prompt génératif sur un concept).
        if kind == 'concept' and enrich:
            from .prompt_enrichment import enrich_generative
            from .prompt_skills import resolve_skill
            sk_name, sk_text = resolve_skill(app=app, domain=domain or model_type, kind=kind,
                                             user=user)
            if sk_text:
                # `console` n'est PAS transmis : le message générique d'`enrich_generative`
                # dit « prompt enrichi … pour une meilleure génération », ce qui décrit
                # l'inverse de ce qui se passe ici (on réduit, et il s'agit de détection).
                adapted = enrich_generative(result['prompt'], language='en', glossary=glossary,
                                            timeout=timeout,
                                            skill_name=sk_name, skill_text=sk_text,
                                            allow_shorter=True, said=str(prompt))
                if adapted and adapted != result['prompt']:
                    if console:
                        console(f"🎯 Concepts de détection : « {adapted} » "
                                f"(le modèle n'ancre qu'un groupe nominal par concept).")
                    result['prompt'] = adapted
                    result['enriched'] = True

        # ── Hook : compréhension des fichiers de référence (§10.B) ──
        # Data-gated : ne fait rien si aucun fichier fourni (no-op tant qu'aucune app ne déclare
        # `reference_field` dans PROMPT_TARGETS). Replie un contexte de grounding dans le prompt.
        if (reference_files or context_files) and kind in ('generative', 'intent'):
            ref_lang = (routing.get('input_pivot') if result['translated'] else lang) or 'en'
            _fold_references(result, reference_files, reference_reading, ref_lang, console, timeout,
                             context_files)

        # ── Hook B : RAG — contexte tiré de ce que l'utilisateur POSSÈDE (WAMA_MEMORY.md) ──
        # OPT-IN (`rag=True`) et data-gated : sans rappel, le prompt sort INCHANGÉ. Aucune app ne
        # l'active à ce jour — le brancher ne change donc rien tant qu'un appelant ne le demande.
        #
        # ⚠ Le commentaire précédent annonçait ChromaDB : PÉRIMÉ. Le substrat est Postgres +
        # pgvector (`common/memory/`), décidé le 2026-08-20 — cf. WAMA_MEMORY.md §7.
        if rag and user is not None and kind in ('generative', 'intent'):
            extraits, sources = _rappel_rag(result['prompt'], user, k=rag_k,
                                            semantic=rag_semantic)
            if extraits:
                result['prompt'] = (f"{result['prompt']}\n\n[Contexte — vos documents]\n"
                                    + "\n\n".join(extraits))
                result['rag'] = True
                result['rag_sources'] = sources
                if console:
                    console(f"📚 {len(extraits)} extrait(s) de vos documents ajouté(s) au contexte.")
    except Exception as e:
        result['reason'] = f"pipeline ignorée ({e})"
        logger.debug(f"[prompt_pipeline] {e}")

    return result
