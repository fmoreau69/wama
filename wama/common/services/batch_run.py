"""
L'EXÉCUTION d'un lot PAR ÉTAGES — la marche 2 du plan (`batch_plan`, `WAMA_APP_GENERATION_ROUTE
§10.6` 4.5, décision de Fabien du 2026-12-10).

Le ▶ d'un lot jouait chaque card de bout en bout, l'une après l'autre : sur une machine où les
modèles ne tiennent pas ensemble, chaque card rechargeait ce que la précédente avait déchargé
(lot #3871 : Whisper, pyannote, le modèle du résumé, celui de la cohérence, puis la card suivante).
Ici le lot joue son PLAN : un étage = un process sur toutes les cards où il a lieu, les cards d'un
même modèle à la suite ; l'étage suivant part quand le précédent est fini.

RIEN DE NEUF POUR LANCER. Un étage est le ▶ d'une ligne de « Étapes du lot »
(`process_views.start_on_batch`, `only=` : l'étape, et ses seuls amonts périmés), lancé carte par
carte dans l'ordre des groupes : la file d'un process est servie dans l'ordre d'arrivée, et le
gouverneur reste l'arbitre de la place en VRAM.

CE QU'UNE CARD JOUE. Ce qu'un ▶ normal lui aurait fait jouer (`steps_to_run` au lancement : ce qui
n'est pas à jour et son aval ; tout, si tout l'est) — jamais plus : un lot dont seul le résumé est
périmé ne retranscrit pas. Une card dont l'étape n'a pas réussi (échec, arrêt) sort de la suite du
plan : elle se relance comme toute card.

L'ENCHAÎNEMENT. L'état du lancement vit dans le cache (`RUN_KEY`), avec un jeton : relancer le lot
en pose un neuf, et l'ancien enchaînement s'arrête de lui-même. Une tâche légère (`common.
advance_batch_run`, file `default`) regarde l'étage en cours et lance le suivant quand plus aucune
de ses cards ne tourne — re-livrée tant qu'il tourne, sans tenir de worker.

QUAND LE LOT NE PASSE PAS PAR LÀ (`start` rend None, le ▶ garde son chemin d'avant) : moins de deux
cards ou de deux étages, une app sans pipeline ou sans lancement déclaré, des cards dont les
pipelines diffèrent (ce qu'une card ajoute au sien), plusieurs passages demandés.
"""
from __future__ import annotations

import logging
import uuid

logger = logging.getLogger(__name__)

RUN_KEY = 'batch_run:{model}:{pk}'
#: L'intervalle entre deux regards sur l'étage en cours.
POLL_SECONDS = 15
#: Durée de vie de l'état d'un lancement, rafraîchie à chaque regard.
RUN_TTL = 3 * 24 * 3600


def _key(model_label: str, pk) -> str:
    return RUN_KEY.format(model=model_label.lower(), pk=pk)


def state_of(work_model, batch_pk) -> dict | None:
    """L'état du lancement par étages d'un lot, ou None s'il n'y en a pas en cours."""
    from django.core.cache import cache
    return cache.get(_key(work_model._meta.label, batch_pk))


def stages_to_run(elements) -> list:
    """Les étages que le ▶ du lot jouera : `[{'step', 'ids'}]`, dans l'ordre du plan, chaque
    étage réduit aux cards qui ont réellement ce process à jouer. `[]` quand le lot ne passe pas
    par les étages (voir l'en-tête)."""
    from wama.common.services.batch_plan import plan_for
    from wama.common.services.process_pipeline import pipeline_of
    elements = list(elements or ())
    if len(elements) < 2:
        return []
    pipelines = [pipeline_of(element) for element in elements]
    if pipelines[0] is None or len({tuple(s.key for s in p.specs) if p else None
                                     for p in pipelines}) != 1:
        return []
    todo = {element.pk: {spec.key for spec in pipeline.steps_to_run(
                element, pipeline.requested_model(element))}
            for element, pipeline in zip(elements, pipelines)}
    stages = []
    for stage in plan_for(elements):
        ids = [pk for _model, ids in stage.groups for pk in ids if stage.step in todo.get(pk, ())]
        if ids:
            stages.append({'step': stage.step, 'ids': ids})
    return stages if len(stages) > 1 else []


def start(work_model, batch, elements, user) -> dict | None:
    """Lance le lot par étages : le premier étage tout de suite, la suite par
    `common.advance_batch_run`. Rend `{'started': [ids], 'stages': [process]}`, ou None quand le
    lot garde le ▶ d'avant."""
    from django.core.cache import cache

    from wama.common.utils.item_views import declaration_for
    if declaration_for(work_model) is None:
        return None
    stages = stages_to_run(elements)
    if not stages:
        return None
    state = {'model': work_model._meta.label, 'batch': batch.pk, 'user': user.pk,
             'token': uuid.uuid4().hex, 'stages': stages, 'index': 0, 'dropped': []}
    started = _launch(work_model, state, user)
    cache.set(_key(state['model'], batch.pk), state, RUN_TTL)
    _schedule(state)
    return {'started': started, 'stages': [stage['step'] for stage in stages]}


def _launch(work_model, state, user) -> list:
    """Lance l'étage courant sur ses cards encore dans le plan, dans l'ordre de ses groupes."""
    from wama.common.utils.process_views import start_on_batch
    stage = state['stages'][state['index']]
    ids = [pk for pk in stage['ids'] if pk not in state['dropped']]
    by_pk = work_model.objects.in_bulk(ids)
    outcome, refused = start_on_batch(work_model, [by_pk[pk] for pk in ids if pk in by_pk],
                                      stage['step'], user=user)
    if refused:
        logger.warning('[batch_run] étage %s refusé : %s', stage['step'], refused[1])
        return []
    for skipped in outcome['skipped']:
        logger.info('[batch_run] %s #%s passé : %s', stage['step'], skipped['id'], skipped['reason'])
    return outcome['started']


def _schedule(state) -> None:
    from wama.common.tasks import advance_batch_run
    advance_batch_run.apply_async(args=(state['model'], state['batch'], state['token']),
                                  countdown=POLL_SECONDS)


def advance(model_label: str, batch_pk, token: str) -> str:
    """Un regard sur l'étage en cours : `'waiting'` (une card tourne encore — re-livré),
    `'next'` (l'étage suivant est lancé), `'done'` (plan joué), `'stopped'` (un autre lancement a
    pris la main, ou l'état a disparu)."""
    from django.apps import apps
    from django.contrib.auth import get_user_model
    from django.core.cache import cache

    from wama.common.models import JOB_AWAITING_RESOURCES, JOB_RUNNING, JOB_SUCCESS
    from wama.common.services.process_pipeline import pipeline_of
    key = _key(model_label, batch_pk)
    state = cache.get(key)
    if not state or state.get('token') != token:
        return 'stopped'
    work_model = apps.get_model(model_label)
    stage = state['stages'][state['index']]
    cards = list(work_model.objects.filter(pk__in=stage['ids']).exclude(pk__in=state['dropped']))
    if any(getattr(card, 'status', '') in (JOB_RUNNING, JOB_AWAITING_RESOURCES) for card in cards):
        cache.set(key, state, RUN_TTL)
        _schedule(state)
        return 'waiting'
    present = {card.pk for card in cards}
    for card in cards:
        pipeline = pipeline_of(card)
        row = pipeline.rows(card).get(stage['step']) if pipeline is not None else None
        if row is None or row.status != JOB_SUCCESS:
            state['dropped'].append(card.pk)        # échec, arrêt : il quitte le plan
    state['dropped'].extend(pk for pk in stage['ids'] if pk not in present and pk not in state['dropped'])
    user = get_user_model().objects.filter(pk=state['user']).first()
    while True:
        state['index'] += 1
        if state['index'] >= len(state['stages']) or user is None:
            cache.delete(key)
            return 'done'
        if [pk for pk in state['stages'][state['index']]['ids'] if pk not in state['dropped']]:
            break
    _launch(work_model, state, user)
    cache.set(key, state, RUN_TTL)
    _schedule(state)
    return 'next'
