"""
WAMA Common — La vue « ▶ d'UN process » d'une card : fabrique commune (`make_process_start_view`).

`WAMA_APP_GENERATION_ROUTE.md §10.6` 5.1 : la bande des process d'une card porte un ▶ par
process, qui poste sur `start/<pk>/<process>/` — un lancement BORNÉ (ce process, précédé des
seuls amonts périmés, jamais son aval : `AppPipeline.steps_to_run(only=)`). La vue était écrite
à la main dans six apps (composer, transcriber, avatarizer, imager, synthesizer, anonymizer),
avec trois formes de refus et quatre formes de réponse ; elle est ici UNE fois, sur le modèle
de `make_batch_views` dont elle reprend les crochets (`task_for`, `reset_on_start`).

Ni le pipeline ni le modèle ne sont des arguments : le pipeline se lit de l'app de l'élément
(`pipeline_of`), et « le modèle que la card demande » de sa déclaration (`requested_model`).

Le geste lui-même est `start_one_process` : la vue le traduit en HTTP, l'outil `start_<app>` de
l'assistant (`tool_api._triad_fns`, argument `process`) en réponse d'outil — un seul ▶ d'étape,
deux portes (2026-10-14, décision de Fabien).

Usage (views.py de l'app) :
    from wama.common.utils.process_views import make_process_start_view
    start_process = make_process_start_view(
        work_model=Transcript, task_for=_task_for, reset_on_start=_reset_and_clear_progress)
"""
import logging
import sys

from django.http import JsonResponse
from django.views.decorators.http import require_POST

from wama.common.utils.progress_views import request_user

logger = logging.getLogger(__name__)

#: Remise à zéro PAR PROCESS inscrite par la fabrique de l'APP, par modèle d'élément (2026-10-29) :
#: l'outil `start_<app>` de l'assistant la lit au lieu de la renommer par son chemin.
_PROCESS_RESETS: dict = {}


def process_reset_for(work_model):
    """La remise à zéro par process que l'app de `work_model` déclare à sa fabrique, ou None.
    Ses vues se chargent ici quand le processus ne l'a pas encore fait (`item_views.declaration_for`)."""
    if work_model not in _PROCESS_RESETS:
        from wama.common.utils.item_views import declaration_for
        declaration_for(work_model)
    return _PROCESS_RESETS.get(work_model)


#: Les réponses à « rejouer les amonts périmés ? » qu'une porte SANS page donne en argument
#: (l'outil de l'assistant) : les rejouer, ou reprendre ce qu'ils ont rendu.
UPSTREAMS_REPLAY, UPSTREAMS_KEEP = 'replay', 'keep'
#: Le statut du refus qui est une QUESTION (« une réponse est requise d'abord », HTTP 428) : il se
#: distingue des refus ordinaires (400, 404, 409) sans lire leur texte.
NEEDS_ANSWER = 428


def start_one_process(work_model, pk, process, *, user, task_for,
                      reset_on_start=None, reset_for_process=None, keep_upstreams=None,
                      ask_upstreams=False, keep_answers=False, launch_settings=None):
    """Le ▶ d'UNE étape d'un élément : `(élément, tâche, None)`, ou `(None, None, (statut HTTP,
    message))` quand il est refusé. Arguments : ceux de `make_process_start_view` ;
    `keep_upstreams` : un amont périmé qui a rendu sa sortie est repris, pas rejoué
    (`begin_processing`) — vrai d'une sélection (`start_on_selection`) ; None (la page) : ce que dit
    l'accord à usage unique posé avant le clic, consommé ICI quoi qu'il advienne du lancement ; une
    porte qui porte sa réponse (l'assistant) la donne en clair, et l'accord d'une page ne compte pas ;
    `ask_upstreams` : la porte n'a PAS encore l'accord de l'UTILISATEUR à « rejouer un amont
    coûteux ? » (`AppPipeline.upstream_question`, décision de Fabien du 2026-11-19) — le lancement
    est alors refusé (`NEEDS_ANSWER`, `(statut, texte, question)`) avec la question, que l'appelant
    relaie ; quel que soit `keep_upstreams`, qui n'est alors que la réponse PROPOSÉE (un modèle de
    l'assistant la remplit, l'utilisateur l'accorde — 2026-12-24). La page, elle, la pose AVANT le
    clic (`queue-actions.js`) et sa réponse arrive par l'accord à usage unique
    (`process_control.grant_kept_upstreams`). `keep_answers` : `keep_upstreams` est la RÉPONSE à cette
    question (l'assistant, le ▶ d'un lot), pas une règle (une sélection) — sans question, il n'y a rien
    à quoi « garder » réponde : l'amont périmé, peu coûteux, est rejoué comme le fait le ▶ de la page
    (relecteur neuf du 2026-12-24 : un « garder » rempli par le modèle partait sans accord, et la bande
    disait l'étape à jour sur un amont périmé). `launch_settings` : ce que l'étape prend pour ce
    lancement SEUL (une sélection), les réglages de la card restant les siens.

    Refusé : étape inconnue — le message nomme celles du pipeline, c'est ce qui les apprend à
    l'assistant (400) ; étape qui n'a pas lieu pour cette card (400) ; élément déjà en cours
    (409). Un élément introuvable ou non modifiable par `user` LÈVE `Http404`
    (`changeable_or_404`), comme la vue l'a toujours fait ; l'outil le traduit."""
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.process_control import (begin_processing, launch_refusal,
                                                   take_keep_grant)
    from wama.common.utils.scoping import changeable_or_404

    item = changeable_or_404(work_model, user, pk=pk)
    granted = take_keep_grant(work_model, item.pk, user, process)
    if keep_upstreams is None:
        keep_upstreams = granted
    pipeline = pipeline_of(item)
    if pipeline is None or process not in {s.key for s in pipeline.specs}:
        known = ', '.join(f'{s.key} (« {s.label or s.key} »)'
                          for s in (pipeline.ordered() if pipeline else ()))
        return None, None, (400, f"process inconnu : {process}"
                                 + (f" — étapes : {known}" if known else ''))
    if process in pipeline.played_by_variations(item):
        # Sans ce refus la tâche partait et la card finissait en échec (`steps_to_run`).
        lot = (pipeline.lot_steps(item).get(process) or {}).get('lot')
        return None, None, (400, f"« {pipeline.spec(process).label or process} » est jouée par les cards du "
                                 f"lot{f' #{lot}' if lot else ''} de cette card (source_id {item.pk}) : lancez "
                                 "l'étape sur ce lot pour cette card, ou la card elle-même")
    key = pipeline.requested_model(item)
    if key is not None and process not in {s.key for s in pipeline.applicable(item, key)}:
        # La raison est celle que la bande donne (`step_state`, 2026-11-07) : une formulation.
        spec = pipeline.spec(process)
        state, reason = pipeline.step_state(spec, item, key)
        why = 'elle est désactivée' if state == 'off' else (reason[:1].lower() + reason[1:]
                                                            if reason else '')
        return None, None, (400, f"« {spec.label} » n'a pas lieu pour cette card"
                                 + (f" : {why}" if why else ''))

    if ask_upstreams or (keep_answers and keep_upstreams):
        question = pipeline.upstream_question(item, process, key)
        if question and ask_upstreams:
            return None, None, (NEEDS_ANSWER, question['text'], question)
        if keep_answers and not question:
            keep_upstreams = False
    reset = ((lambda element: reset_for_process(element, process))
             if reset_for_process is not None else reset_on_start)
    from wama.common.services.forks import ForkRefused, writable
    try:
        own = writable(user, item)                     # en « Modification » : sa version, née ici au besoin
    except ForkRefused as refusal:
        return None, None, (400, str(refusal))
    item, err = begin_processing(work_model, own.pk, user=user, reset=reset, process=process,
                                 keep_upstreams=keep_upstreams, launch_settings=launch_settings)
    if err:
        return None, None, launch_refusal(err)
    from wama.common.utils.task_skeleton import send_options
    task = task_for(item).apply_async(args=(item.pk,), kwargs={'process': process},
                                      **send_options(item, process))
    item.task_id = task.id
    item.save(update_fields=['task_id'])
    return item, task, None


def upstreams_gesture(question: dict, answer: str = '') -> str:
    """Ce qu'une porte SANS page montre à l'utilisateur avant de lancer une étape dont un amont
    coûteux n'est plus à jour (`AppPipeline.upstream_question`, ou celle d'un lot) : le geste TEL
    QU'IL PARTIRA — rejouer l'amont (`UPSTREAMS_REPLAY`, le défaut : le « Lancer » de la page) ou
    reprendre ce qu'il a rendu (`UPSTREAMS_KEEP`, la case de la page). Un « oui » ne vaut que pour
    ce qui est écrit ; l'autre choix se demande à sa place, et il est dit."""
    def said(one):
        took = ('durée jamais mesurée' if one.get('duration_s') is None
                else f"environ {one['duration_text']}" if one.get('duration_text') else '')
        count = f"{one['cards']} card{'s' if one['cards'] > 1 else ''}" if one.get('cards') else ''
        detail = ', '.join(part for part in (took, count) if part)
        return f"« {one['label']} »" + (f" ({detail})" if detail else '')

    upstreams = question.get('upstreams') or []
    named = ', '.join(said(one) for one in upstreams)
    several = len(upstreams) > 1
    lot = f" sur le lot ({len(question['cards'])} card{'s' if len(question['cards']) > 1 else ''})" \
        if question.get('cards') else ''
    them, rendered = ('les', "qu'elles ont") if several else ('la', "qu'elle a")
    if answer == UPSTREAMS_KEEP:
        return (f"Lancer « {question['label']} »{lot} sans rejouer {named} : reprendre ce "
                f"{rendered} déjà rendu")
    return (f"Lancer « {question['label']} »{lot} en rejouant d'abord {named} (autre choix, à "
            f"demander à la place de « oui » : ne pas {them} rejouer, reprendre ce {rendered} "
            f"déjà rendu)")


def batch_upstream_question(elements, process, *, user) -> dict:
    """Ce que le ▶ de l'étape `process` d'un LOT doit DEMANDER avant de partir — la question d'UNE
    card (`AppPipeline.upstream_question`, décision de Fabien du 2026-11-19 : « un amont COÛTEUX
    n'est jamais rejoué en silence ») réunie sur les filles où elle se pose (2026-12-24, Fabien :
    « ce n'est pas normal » — le ▶ d'étape d'un lot rejouait ses amonts sans demander).

    `{}` : aucune fille n'a rien à demander. Sinon `{process, label, cards: [ids], total,
    upstreams: [{key, label, cards, duration_s, duration_text}], text, keep_label}` — par amont, le
    nombre de filles qui le rejoueraient et la somme de ce qu'il y durerait (None dès qu'une durée
    n'a jamais été mesurée). La réponse vaut pour tout le lot. Ne compte que les filles que `user`
    peut modifier et qui ne sont pas en cours : les autres ne partiraient pas."""
    from wama.common.models import JOB_RUNNING
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.durations import format_elapsed
    from wama.common.utils.scoping import can_edit

    elements = list(elements)
    cards, rows, label = [], {}, ''
    for element in elements:
        if getattr(element, 'status', None) == JOB_RUNNING or not can_edit(user, element):
            continue
        try:
            pipeline = pipeline_of(element)
            question = (pipeline.upstream_question(element, process, pipeline.requested_model(element))
                        if pipeline is not None else {})
        except Exception:
            logger.exception("question d'amont du lot : #%s", getattr(element, 'pk', None))
            question = {}
        if not question:
            continue
        cards.append(element.pk)
        label = question['label']
        for one in question['upstreams']:
            row = rows.setdefault(one['key'], {'key': one['key'], 'label': one['label'], 'cards': 0,
                                               'duration_s': 0})
            row['cards'] += 1
            row['duration_s'] = (None if row['duration_s'] is None or one['duration_s'] is None
                                 else row['duration_s'] + one['duration_s'])
    if not cards:
        return {}
    upstreams = list(rows.values())
    for row in upstreams:
        row['duration_text'] = format_elapsed(row['duration_s']) if row['duration_s'] is not None else ''
    def said(row):
        # « Séparation » (environ 7 min, 3 cards) — la durée comme le ▶ d'une card la dit.
        took = ('durée jamais mesurée' if row['duration_s'] is None
                else f"environ {row['duration_text']}" if row['duration_text'] else '')
        count = f"{row['cards']} card{'s' if row['cards'] > 1 else ''}"
        return f"« {row['label']} » ({', '.join(part for part in (took, count) if part)})"

    named = ', '.join(said(row) for row in upstreams)
    several = len(upstreams) > 1
    where = (f"sur {len(cards)} des {len(elements)} cards du lot" if len(cards) < len(elements)
             else f"sur les {len(cards)} cards du lot" if len(cards) > 1 else "sur la card du lot")
    return {
        'process': process, 'label': label, 'cards': cards, 'total': len(elements),
        'upstreams': upstreams,
        'text': (f"« {label} » dépend de {named}, qui "
                 + (f"ne sont plus à jour {where} : les lancer les rejoue d'abord."
                    if several else f"n'est plus à jour {where} : la lancer la rejoue d'abord.")),
        'keep_label': ("Ne pas les rejouer : reprendre ce qu'elles ont déjà rendu" if several
                       else "Ne pas la rejouer : reprendre ce qu'elle a déjà rendu"),
    }


def start_on_batch(work_model, elements, process, *, user, upstreams='', ask=None):
    """Le ▶ d'UNE étape sur chaque élément d'un LOT (2026-11-18, décision de Fabien : « le plus
    simple pour permettre de relancer un sous-process sur toutes les cards filles ») — LE ▶ de la
    bande d'une card (`start_one_process`), fille par fille, avec le lancement que l'app DÉCLARE
    (`declaration_for`, comme le clic droit sur une sélection). Une fille où l'étape n'a pas lieu,
    déjà en cours, que `user` ne peut pas modifier, ou DÉSACTIVÉE dans ce qui la contient
    (`card_activity`, comme « Tout lancer » et le ▶ du lot — revérification du 2026-12-20) est
    sautée, et DITE.

    `upstreams` : la réponse à « rejouer un amont coûteux ? » pour TOUT le lot (`UPSTREAMS_REPLAY`,
    `UPSTREAMS_KEEP`). Sans réponse, dès qu'une fille aurait à la poser, RIEN n'est lancé
    (2026-12-24) : `(None, (NEEDS_ANSWER, texte, question))` — la question de
    `batch_upstream_question`, que la porte relaie (la page : la fenêtre du ▶ d'une card ;
    l'assistant : une demande d'accord tenue jusqu'à la réponse de l'utilisateur). `ask` : la
    porte n'a pas encore l'accord de l'utilisateur — la question est rendue même avec une réponse
    (alors seulement proposée, comme `start_one_process(ask_upstreams=)`) ; défaut : sans réponse.

    Rend `({'started': [ids], 'skipped': [{'id', 'reason'}], 'upstreams': ce qui a été FAIT des amonts
    périmés — `UPSTREAMS_KEEP` seulement si la réponse a été suivie, là où la question se posait —,
    'kept': [ids des filles lancées qui ont gardé]}, None)`, ou `(None, (statut, message,
    …))` pour un modèle sans lancement déclaré, une réponse inconnue, ou la question."""
    from django.http import Http404

    from wama.common.utils.item_views import declaration_for

    declaration = declaration_for(work_model)
    if declaration is None:
        return None, (400, f"{work_model.__name__} : aucun lancement déclaré")
    answer = str(upstreams or '').strip().lower()
    if answer not in ('', UPSTREAMS_REPLAY, UPSTREAMS_KEEP):
        return None, (400, f"upstreams : « {UPSTREAMS_REPLAY} » (rejouer les étapes précédentes "
                           f"périmées) ou « {UPSTREAMS_KEEP} » (reprendre ce qu'elles ont déjà rendu)")
    from wama.common.services.card_activity import inactive_ids

    elements = list(elements)
    off = inactive_ids(elements)
    asking, kept = (not answer if ask is None else ask), False
    if asking or answer == UPSTREAMS_KEEP:
        question = batch_upstream_question([e for e in elements if str(e.pk) not in off], process,
                                           user=user)
        if question and asking:
            return None, (NEEDS_ANSWER, question['text'], question)
        # « Garder » répond à la question DU LOT, et ne couvre que ce qu'elle a MONTRÉ : les filles où
        # elle se pose (leurs amonts coûteux, comptés et nommés). Une fille dont l'amont périmé est peu
        # coûteux n'a rien demandé : elle le rejoue, comme par son ▶ (`keep_answers`, plus bas). ⚠ Deux
        # relecteurs neufs l'ont lu en sens inverse le 2026-12-24 — « la réponse vaut pour tout le
        # lot », puis « l'accord couvrirait plus que ce qui a été montré » : à trancher par Fabien
        # (`ROUTE §10.6`), le sens retenu en attendant est celui qui ne rend aucun résultat périmé.
        kept = answer == UPSTREAMS_KEEP and bool(question)
    started, skipped = [], []
    for element in elements:
        if str(element.pk) in off:
            skipped.append({'id': element.pk, 'reason': 'card désactivée'})
            continue
        try:
            item, _task, refused = start_one_process(
                work_model, element.pk, process, user=user, task_for=declaration.task_of,
                reset_on_start=declaration.reset_on_start,
                reset_for_process=process_reset_for(work_model),
                # La réponse du LOT vaut pour chaque fille ; un accord posé depuis la bande d'UNE
                # fille ne le sert pas (il est consommé, pas suivi). Sans réponse, une fille dont
                # la question naîtrait entre la lecture du lot et son lancement est passée en le
                # disant (`ask_upstreams`), jamais rejouée en silence.
                keep_upstreams=kept, ask_upstreams=not answer, keep_answers=True)
        except Http404:
            skipped.append({'id': element.pk, 'reason': 'card que ce compte ne peut pas modifier'})
            continue
        if refused:
            skipped.append({'id': element.pk, 'reason': refused[1]})
        else:
            started.append(item.pk)
    # Ce qui a été FAIT se lit sur ce qui est PARTI : « keep » seulement si une fille où la question se
    # posait a été lancée (relecteur neuf sur `a81a64c26` — refusée entre la lecture du lot et son
    # lancement, la clé disait encore « keep »), et lesquelles.
    asked = set(question['cards']) if kept else set()
    kept_cards = [pk for pk in started if pk in asked]
    return {'started': started, 'skipped': skipped, 'kept': kept_cards,
            'upstreams': UPSTREAMS_KEEP if kept_cards else UPSTREAMS_REPLAY}, None


def selection_specs(pipeline) -> list:
    """Les process de `pipeline` qui se lancent depuis une SÉLECTION de cards dérivées
    (`ProcessSpec.from_selection`), dans l'ordre du graphe — ce que le menu de card offre."""
    return [s for s in (pipeline.ordered() if pipeline else ()) if s.from_selection]


def start_on_selection(work_model, ids, process, *, user):
    """Le process `process` de la card d'ORIGINE, lancé depuis une SÉLECTION de ses cards DÉRIVÉES
    (2026-11-16, demande de Fabien : sélectionner les pistes séparées à refusionner, clic droit).
    Le process DÉCLARE ce qu'il prend de la sélection (`ProcessSpec.from_selection` :
    `(origine, rôles) -> {réglage: valeur}`), des réglages qui ne valent que pour CE lancement
    (`ctx.launch_settings`, gardés sur la ligne de l'étape) : choisir des cards ne change ni les
    réglages de la card d'origine ni l'activation des autres cards (décision de Fabien du
    2026-12-24 — ils s'écrivaient, et « refusionner deux pistes » désactivait les autres). Seule la
    CASE d'une étape optionnelle se coche (`write_element_settings`, l'écrivain de sa ⚙), comme au ▶
    d'une page ; puis le ▶ est celui de la bande (`start_one_process`). Rend `(origine, tâche, None)`
    ou `(None, None, (statut, message))`.

    Les cards choisies EXISTENT : l'étape les reprend telles qu'elles sont, même quand l'amont qui
    les a rendues n'est plus à jour (`keep_upstreams`, 2026-12-24 — sur #1632, la refusion de deux
    pistes choisies relançait la séparation avec un autre modèle, puis échouait sur des pistes qui
    n'étaient plus celles de la sélection). La tâche le dit dans la console de la card.

    Refusé : des cards qui ne sont pas toutes dérivées d'une MÊME card ; un process qui ne se
    lance pas depuis une sélection ; une sélection que l'app refuse (`ValueError`, dite) ; la card
    d'origine en cours (409, AVANT d'écrire ses réglages). Une card que `user` ne peut pas
    modifier LÈVE `Http404` (`editable_or_404`), comme le ▶."""
    from wama.common.catalog.function_catalog import resolve_impl
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.batch_views import write_element_settings
    from wama.common.utils.item_views import declaration_for
    from wama.common.utils.scoping import editable_or_404

    cards = [editable_or_404(work_model, user, pk=pk) for pk in dict.fromkeys(ids or ())]
    if not cards:
        return None, None, (400, "aucune card choisie")
    sources = {getattr(card, 'derived_from_id', None) for card in cards}
    if (None in sources or len(sources) != 1
            or not all(getattr(card, 'derived_role', '') for card in cards)):
        return None, None, (400, "ces cards ne sont pas toutes tirées d'une même card "
                                 "(les pistes séparées d'un même morceau, par exemple)")
    origin = editable_or_404(work_model, user, pk=sources.pop())
    pipeline = pipeline_of(origin)
    spec = next((s for s in selection_specs(pipeline) if s.key == process), None)
    if spec is None:
        offered = ', '.join(f'{s.key} (« {s.label or s.key} »)' for s in selection_specs(pipeline))
        return None, None, (400, f"« {process} » ne se lance pas depuis une sélection"
                                 + (f" — process proposés : {offered}" if offered else ''))
    from wama.common.models import JOB_RUNNING
    if getattr(origin, 'status', None) == JOB_RUNNING:
        return None, None, (409, 'Traitement déjà en cours sur la card d’origine')
    declaration = declaration_for(work_model)
    if declaration is None:
        return None, None, (400, f"{work_model.__name__} : aucun lancement déclaré")
    try:
        chosen = (resolve_impl(spec.from_selection) if isinstance(spec.from_selection, str)
                  else spec.from_selection)
        taken = chosen(origin, [card.derived_role for card in cards])
        if spec.toggle and not getattr(origin, spec.toggle, True):
            write_element_settings(origin, {spec.toggle: True}, user=user)
    except (ValueError, LookupError) as error:
        return None, None, (400, str(error))
    return start_one_process(work_model, origin.pk, process, user=user,
                             task_for=declaration.task_of,
                             reset_on_start=declaration.reset_on_start,
                             reset_for_process=process_reset_for(work_model),
                             keep_upstreams=True, launch_settings=taken)


def make_process_start_view(*, work_model, task_for, get_user=request_user,
                            reset_on_start=None, reset_for_process=None):
    """La vue `start_process(request, pk, process)` d'une app à pipeline.

    Args:
        work_model        : le modèle de l'élément de file.
        task_for          : callable(élément) -> tâche Celery (le crochet de `make_batch_views`) ;
                            elle reçoit `(pk,)` et `process=<clé>`.
        get_user          : callable(request) -> utilisateur ; défaut : connecté, sinon anonyme.
        reset_on_start    : dict champ→valeur ou callable(élément) — la remise à zéro du ▶ de
                            la card, appliquée SOUS le verrou (`begin_processing`).
        reset_for_process : callable(élément, process) — à la place de `reset_on_start` quand
                            la remise à zéro dépend du process lancé (composer : seules les
                            sorties DÉCLARÉES de ce process sont remplacées).

    Un process que le modèle demandé ne sert pas est refusé (`AppPipeline.applicable`). Quand
    ce modèle n'est connu qu'AU LANCEMENT (`requested_model` rend `None` : « auto » tiré par la
    tâche), la vue ne tranche pas — la tâche le fera (`steps_to_run` refuse en le disant).
    """
    caller = sys._getframe(1).f_globals.get('__name__', '')
    owner = work_model._meta.app_config.name
    if (reset_for_process is not None and '.tests' not in caller
            and (caller == owner or caller.startswith(owner + '.'))):
        _PROCESS_RESETS[work_model] = reset_for_process

    @require_POST
    def start_process(request, pk, process):
        item, task, refused = start_one_process(
            work_model, pk, process, user=get_user(request), task_for=task_for,
            reset_on_start=reset_on_start, reset_for_process=reset_for_process)
        if refused:
            status, message = refused[:2]
            return JsonResponse({'error': message}, status=status)
        return JsonResponse({'success': True, 'id': item.pk, 'task_id': task.id,
                             'status': 'RUNNING', 'process': process})

    start_process.element_model = work_model
    return start_process
