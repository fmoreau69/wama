"""
Le PLAN D'EXÉCUTION d'un lot — `WAMA_APP_GENERATION_ROUTE §10.6`, bloc « le LOT par ÉTAGES »
(décision de Fabien, 2026-12-10).

D'OÙ ÇA VIENT. Un lot joue chaque card de bout en bout : transcription, locuteurs, résumé, puis la
card suivante. Sur une machine où les modèles ne tiennent pas ensemble, chaque card recharge ce que
la précédente a déchargé ; et un lot qui compare des modèles refait sur chaque fille ce qui ne varie
pas (nivellement, débruitage). Le plan répond à trois questions à la fois :
  • QUI tourne une fois et qui sur chaque fille — une règle DÉDUITE, pour tout pipeline : un process
    ne varie pas si aucun réglage qui diffère entre les cards ne le périme (`watched_of`, et le
    modèle de la card pour ce qui l'emploie), ni lui ni ce qu'il lit en amont ;
  • dans quel ORDRE — étage par étage (un process sur toutes les cards), dans l'ordre du pipeline ;
  • groupé par quel MODÈLE — dans un étage, les cards d'un même modèle se suivent, et le groupe qui
    garde le modèle de la fin de l'étage d'avant passe en premier : un modèle se charge une fois.

L'ORDONNANCEUR DE LOT (`ROUTE §10.6` 4.5, décidé du 2026-12-11 au 2026-12-13) vit ici : le calcul
ci-dessous, et son exécution DANS LE SQUELETTE (`task_skeleton.run_item_task`), jamais par une
tâche qui interroge l'état du lot. Deux points d'appel, plus bas :
  • à la frontière de deux étapes d'une card, `must_yield` : la card CÈDE-t-elle (son étape
    suivante appartient à un autre cycle de lot) ? `yield_card` la met alors en attente, sans finir ;
  • à CHAQUE ISSUE d'une card (réussite, cession, attente, fin), `card_issue` : le passage suivant
    d'une répétition, puis le réveil des cards qui ont cédé et dont le tour est venu. Le réveil est
    le message même d'une re-livraison (`task.retry` : même tâche, compteur suivant) — la card
    reprend SON plan par le chemin commun, rien d'autre ne l'apprend.
⏳ Marche (2), livrée le 2026-12-13 en mode SÉQUENTIEL : l'ordre d'aujourd'hui, aucune card ne cède.
Les cycles de lot (marche 3) et le mode optimisé (marche 4) se brancheront sur ces deux appels.
Le gouverneur reste l'arbitre de la place en VRAM. Un process commun ne se joue une seule fois,
sur la source, que quand la card source porte le lot (`ROUTE §10.7`, imbrication).

Le modèle d'une card est celui qu'elle DEMANDE (`AppPipeline.requested_model`) : « auto » reste
« auto », le plan ne devine pas le tirage.
"""
from __future__ import annotations

from dataclasses import dataclass

#: Le nom par lequel le plan dit que c'est le MODÈLE de la card qui fait varier un process.
MODEL = '@model'
#: … et qu'il n'a lieu que sur une PARTIE des cards, sans que l'on sache par quel réglage.
PART = '@part'
_ABSENT = '\x00absent'


@dataclass(frozen=True)
class Stage:
    """Un ÉTAGE du plan : UN process, sur les cards où il a lieu, rangées par modèle."""
    step: str
    label: str
    #: Le process varie-t-il d'une card à l'autre ? Non : commun.
    varies: bool
    #: Ce qui le fait varier : les réglages qui diffèrent et qu'il surveille, ou que surveille ce
    #: qu'il lit en amont — `MODEL` quand c'est le modèle de la card qu'il emploie.
    because: tuple
    #: `((modèle, (id, …)), …)` dans l'ordre d'exécution — `None` pour un process qui n'emploie pas
    #: le modèle de la card (il nomme le sien au lancement).
    groups: tuple

    def to_dict(self) -> dict:
        return {'step': self.step, 'label': self.label, 'varies': self.varies,
                'because': list(self.because),
                'groups': [{'model': model, 'ids': list(ids)} for model, ids in self.groups]}


def varying(values: list) -> set:
    """Les réglages dont la valeur DIFFÈRE entre les cards — `values` : un `{réglage: valeur}` par
    card. Comparés par leur texte, comme la promotion compare une fille au lot (`own_settings`) ;
    un réglage absent d'une card compte comme une valeur à part."""
    names = set().union(*values) if values else set()
    return {name for name in names
            if len({str(v[name]) if name in v else _ABSENT for v in values}) > 1}


def compute(pipeline, elements, values: list, models: list) -> list:
    """Le plan, en `Stage` dans l'ordre d'exécution. `elements` : les cards ACTIVES du lot ;
    `values[i]` et `models[i]` : les réglages et le modèle demandé de `elements[i]`. Un process
    qui n'a lieu pour aucune card n'a pas d'étage."""
    changed = varying(values)
    model_varies = len({str(m) for m in models}) > 1
    takes_place = [{spec.key for spec in pipeline.applicable(element, model)}
                   for element, model in zip(elements, models)]
    because, stages, loaded = {}, [], None
    for spec in pipeline.ordered():
        employs = pipeline.employs_card_model(spec)
        own = [name for name in pipeline.watched_of(spec) if name in changed]
        if spec.toggle and spec.toggle in changed:
            # Coché sur certaines cards seulement : « avec ou sans », c'est ce que le lot teste.
            own.append(spec.toggle)
        if model_varies and employs:
            own.append(MODEL)
        inherited = [name for up in spec.depends_on for name in because.get(up, ())]
        because[spec.key] = tuple(dict.fromkeys(own + inherited))
        by_model = {}
        for element, model, keys in zip(elements, models, takes_place):
            if spec.key in keys:
                by_model.setdefault(model if employs else None, []).append(element.pk)
        if not by_model:
            continue
        if sum(len(ids) for ids in by_model.values()) < len(elements) and not because[spec.key]:
            # Il a lieu sur une PARTIE des cards (son interrupteur, ou un réglage qui l'écarte par
            # `applies` — le nivellement sous `preprocess_audio`) : c'est encore une variation.
            because[spec.key] = (PART,)
        groups = list(by_model.items())
        if employs:
            # Le groupe qui garde le modèle chargé à la fin de l'étage d'avant passe en premier
            # (tri stable : les autres restent dans l'ordre du lot).
            groups.sort(key=lambda group: group[0] != loaded)
            loaded = groups[-1][0]
        stages.append(Stage(step=spec.key, label=spec.label or spec.key,
                            varies=bool(because[spec.key]), because=because[spec.key],
                            groups=tuple((model, tuple(ids)) for model, ids in groups)))
    return stages


def plan_for(elements) -> list:
    """Le plan d'un lot à partir de ses cards : le pipeline, les réglages (`settings_snapshot`, la
    règle de la révision) et le modèle demandé, lus des déclarations de leur app — `[]` pour une
    app sans pipeline ou un lot sans card active. Une card désactivée dans ce que sa source compose
    (`card_activity.is_active`) n'entre pas au plan."""
    from wama.common.services.card_activity import is_active
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.services.revisions import settings_snapshot
    elements = [e for e in elements or () if is_active(e)]
    if not elements:
        return []
    pipeline = pipeline_of(elements[0])
    if pipeline is None:
        return []
    app = elements[0]._meta.app_label
    return compute(pipeline, elements,
                   [settings_snapshot(app, element) for element in elements],
                   [pipeline.requested_model(element) for element in elements])


def describe(stage, app: str) -> str:
    """Ce que l'infobulle d'une étape du lot dit du plan : « commune aux cards », ou « varie :
    Modèle, Mode VAD — whisper (2), canary (1) ». Les réglages par leur libellé du schéma."""
    if not stage.varies:
        return 'commune aux cards du lot'
    from wama.common.app_about import short_name
    from wama.common.utils.param_schema import _pget, schema_for_app
    labels = {_pget(p, 'name'): _pget(p, 'label') for p in schema_for_app(app) or ()}
    labels.update({MODEL: 'modèle', PART: "a lieu sur une partie des cards"})
    why = ', '.join(dict.fromkeys(str(labels.get(name) or name) for name in stage.because))
    models = [f'{short_name(str(model))} ({len(ids)})' for model, ids in stage.groups if model]
    return f"varie : {why}" + (f" — {', '.join(models)}" if len(models) > 1 else '')


# ── L'EXÉCUTION : la cession d'une card et son issue (marche 2, 2026-12-13) ─────────────────────

#: Ce que la mémoire de lancement d'une card qui a CÉDÉ garde pour son réveil
#: (`TaskContext.remember`) : le message de sa re-livraison.
YIELDED = 'batch_yielded'
#: Un réveil se RÉCLAME une fois (`cache.add`) : deux issues simultanées dans le lot n'envoient
#: qu'un message pour la même cession.
_WAKE_CLAIM_S = 300


def must_yield(item, app_id: str, next_step: str) -> str:
    """La card `item` doit-elle CÉDER avant son étape `next_step` — l'étape suivante appartient-elle
    à un autre cycle de lot ? Rend le message à dire sur la card (« En attente dans le lot : … »),
    ou '' : elle continue. En mode SÉQUENTIEL, le seul livré à la marche (2), chaque card joue de
    bout en bout : jamais. Les cycles de lot (marche 3) répondront ici."""
    return ''


def _ready(card, app_id: str) -> bool:
    """Le tour de la card qui a cédé est-il venu ? En mode séquentiel tout est prêt : une card qui
    aurait cédé repart aussitôt. Les cycles de lot (marche 3) répondront ici."""
    return True


def yield_card(task, ctx, item, *, error_field: str, message: str, queue: str = '') -> bool:
    """La card CÈDE à la frontière de deux étapes : en attente (`AWAITING_RESOURCES`), le message
    dit, sans finir — ni notification, ni révision, ni sorties placées ; la ligne de son étape
    suivante reste `PENDING` (« son tour n'est pas venu », le plan l'a posée). Sa mémoire de
    lancement garde le message de sa re-livraison (`YIELDED`), celui que `task.retry` enverrait :
    même tâche, compteur suivant, sur la file d'où elle vient (la reprise change de file d'elle-même,
    `_hand_over_to`), à la priorité de son app. Rend False sans rien écrire quand la card ne peut
    pas être réveillée (hors worker : aucune mémoire de lancement) — elle continue alors."""
    if not ctx.launch:
        return False
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.services.resource_governor import celery_priority_for
    request = getattr(task, 'request', None)
    ctx.remember(YIELDED, {
        'name': task.name,
        'args': list(getattr(request, 'args', None) or ()),
        'kwargs': dict(getattr(request, 'kwargs', None) or {}),
        'retries': int(getattr(request, 'retries', 0) or 0) + 1,
        'queue': queue or '',
        'priority': celery_priority_for(item._meta.app_label),
    })
    fields = {'status': JOB_AWAITING_RESOURCES}
    if error_field in {f.name for f in item._meta.get_fields()}:
        fields[error_field] = message
    type(item).objects.filter(pk=item.pk).update(**fields)
    ctx.console(message, level='info')
    return True


def card_issue(item, app_id: str, outcome: str) -> str:
    """L'ISSUE d'une card — appelée par le squelette une fois par livraison qui s'achève :
    `success`, `yielded` (elle a cédé), `continues` (re-livrée : attente d'un modèle, de la VRAM,
    file suivante), `ended` (échec, arrêt, durée max, refus). Sur une réussite, le passage suivant
    d'une répétition (`process_control.launch_next_pass` : rend ce qu'il faut en dire, '' quand rien
    ne suit). Puis, quelle que soit l'issue, le réveil des cards du lot qui ont cédé et dont le tour
    est venu (`_wake_ready`). Ne lève jamais : la card a déjà son issue."""
    import logging
    said = ''
    if outcome == 'success':
        from wama.common.utils.process_control import launch_next_pass
        said = launch_next_pass(item)
    try:
        _wake_ready(item, app_id)
    except Exception:
        logging.getLogger(__name__).exception("réveil du lot de %s #%s", app_id, item.pk)
    return said


def _wake_ready(item, app_id: str) -> int:
    """Réveille les cards du lot de `item` (lui compris ; une card sans lot est un lot d'un) qui ont
    CÉDÉ et dont le tour est venu : le message gardé par `yield_card`, envoyé une fois (réclamé), le
    fait retiré de leur mémoire. Prolonge au passage la mémoire de lancement de chaque card du lot —
    un lot plus long que `LAUNCH_TTL_S` ne la perd pas. Rend le nombre de cards réveillées."""
    from celery import current_app
    from django.core.cache import cache
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.utils.batch_common import batch_elements, batch_of
    from wama.common.utils.task_skeleton import LAUNCH_TTL_S, _launch_key
    lot = batch_of(item)
    cards = list(batch_elements(lot, type(item))) if lot is not None else [item]
    waiting = set(type(item).objects.filter(pk__in=[card.pk for card in cards],
                                            status=JOB_AWAITING_RESOURCES)
                  .values_list('pk', flat=True))
    woken = 0
    for card in cards:
        key = _launch_key(app_id, card.pk)
        entry = cache.get(key) or {}
        if not entry:
            continue
        cache.touch(key, LAUNCH_TTL_S)
        wake = (entry.get('facts') or {}).get(YIELDED)
        if not wake or card.pk not in waiting or not _ready(card, app_id):
            continue
        claim = f"wama:batch_wake:{app_id}:{card.pk}:{entry.get('task')}:{wake.get('retries')}"
        if not cache.add(claim, 1, _WAKE_CLAIM_S):
            continue
        facts = {name: value for name, value in entry['facts'].items() if name != YIELDED}
        cache.set(key, {**entry, 'facts': facts}, LAUNCH_TTL_S)
        current_app.send_task(wake['name'], args=wake['args'], kwargs=wake['kwargs'],
                              task_id=entry.get('task'), queue=wake.get('queue') or None,
                              priority=wake.get('priority'), retries=wake['retries'])
        woken += 1
    return woken


def summary(stages) -> str:
    """Le plan en une ligne, ce que la card du lot montre : « Nivellement → Transcription
    (whisper ×2, canary) → Résumé ». Les modèles par leur nom court (`app_about.short_name`)."""
    from wama.common.app_about import short_name
    parts = []
    for stage in stages:
        named = [(short_name(str(model)), len(ids)) for model, ids in stage.groups if model]
        if stage.varies and len(named) > 1:
            shown = ', '.join(f'{name} ×{n}' if n > 1 else name for name, n in named)
            parts.append(f'{stage.label} ({shown})')
        else:
            parts.append(stage.label)
    return ' → '.join(parts)
