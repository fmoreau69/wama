"""
Le PLAN D'EXÉCUTION d'un lot et son ORDONNANCEUR — `WAMA_APP_GENERATION_ROUTE §10.6` 4.5
(décisions de Fabien du 2026-12-10 au 2026-12-13).

D'OÙ ÇA VIENT. Un lot joue chaque card de bout en bout : transcription, locuteurs, résumé, puis la
card suivante. Sur une machine où les modèles ne tiennent pas ensemble, chaque card recharge ce que
la précédente a déchargé ; et un lot qui compare des modèles refait sur chaque fille ce qui ne varie
pas (nivellement, débruitage). Le plan répond à deux questions :
  • QUI tourne une fois et qui sur chaque fille — une règle DÉDUITE, pour tout pipeline
    (`WAMA_QUALITE §10.12.1`) : une étape ne varie pas si aucun réglage qui diffère entre les cards
    ne la périme (`watched_of`, et le modèle de la card pour ce qui l'emploie), ni elle ni ce
    qu'elle lit en amont — `compute`, une `LotStep` par étape, que montre la bande « Étapes du lot » ;
  • dans quel ORDRE — par CYCLES DE LOT (`Round`) : un modèle joue toutes les étapes qui lui
    reviennent dans le lot avant qu'un autre ne le remplace (priorité 1 : ne jamais décharger puis
    recharger un modèle qui sert plusieurs fois), et les étapes consécutives d'une card qui
    emploient le même modèle se jouent d'affilée (priorité 2) — `optimized`, à côté de l'ordre
    séquentiel d'aujourd'hui (`sequential`), et le gain de l'un sur l'autre (`gain`).

L'ORDONNANCEUR s'exécute DANS LE SQUELETTE (`task_skeleton.run_item_task`), jamais par une tâche
qui interroge l'état du lot. Deux points d'appel :
  • à la frontière de deux étapes d'une card (et avant sa première, à sa première livraison),
    `must_yield` : la card CÈDE-t-elle (l'étape suivante appartient à un cycle de lot dont le tour
    n'est pas venu) ? `yield_card` la met alors en attente, sans finir ;
  • à CHAQUE ISSUE d'une card (réussite, cession, attente, fin), `card_issue` : le passage suivant
    d'une répétition, puis le réveil des cards qui ont cédé et dont le tour est venu. Le réveil est
    le message même d'une re-livraison (`task.retry` : même tâche, compteur suivant) — la card
    reprend SON plan par le chemin commun, rien d'autre ne l'apprend.
Il ne garde AUCUN état à lui : il recalcule à chaque appel, depuis les lignes du plan de chaque
lancement (`ProcessRun`), l'état des cards et leur mémoire de lancement (`TaskContext.remember`).
Le gouverneur reste l'arbitre de la place en VRAM.

Le modèle d'une étape est celui que le lancement a RETENU (le modèle de la card, `model_key` ; celui
d'un select, `setting_model:<champ>`), sinon celui que la card DÉSIGNE. Sous « auto », l'ordonnanceur
le TIRE pour le lancement de la card (marche 3b) : le tirage même qu'elle fera, retenu dans sa
mémoire de lancement, qu'elle jouera (`task_skeleton.launch_fact`) — on ne devine pas le tirage,
on le fait une fois (le premier qui écrit gagne : `task_skeleton.change_launch`). Un select dont
« auto » ne se tranche qu'à l'appel (`auto_model.launch_key`) reste inconnu : l'étape reste à sa
place dans sa card, jamais regroupée — avec l'étape qui la précède (`segments`) ; une card dont la
PREMIÈRE étape restante est inconnue joue seule, après les cycles des modèles connus (`optimized`).
Le mode (séquentiel, optimisé) voyage avec le lancement (`MODE`, marche 4) : sans lui, séquentiel.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger(__name__)

#: Le nom par lequel le plan dit que c'est le MODÈLE de la card qui fait varier une étape.
MODEL = '@model'
#: … et qu'elle n'a lieu que sur une PARTIE des cards, sans que l'on sache par quel réglage.
PART = '@part'
_ABSENT = '\x00absent'


@dataclass(frozen=True)
class LotStep:
    """Une ÉTAPE DU LOT : UN process, sur les cards où il a lieu, rangées par modèle."""
    step: str
    label: str
    #: L'étape varie-t-elle d'une card à l'autre ? Non : commune.
    varies: bool
    #: Ce qui la fait varier : les réglages qui diffèrent et qu'elle surveille, ou que surveille ce
    #: qu'elle lit en amont — `MODEL` quand c'est le modèle de la card qu'elle emploie.
    because: tuple
    #: `((modèle, (id, …)), …)` — `None` pour une étape qui n'emploie pas le modèle de la card (elle
    #: nomme le sien au lancement).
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


def varies_because(pipeline, changed, model_varies: bool) -> dict:
    """`{étape: (ce qui la fait varier, …)}` — LA règle de ce qui varie (`WAMA_QUALITE §10.12.1`) :
    une étape varie quand elle surveille un réglage de `changed` (`watched_of`) ou en est
    l'interrupteur, quand elle emploie le modèle de la card et que celui-ci varie (`MODEL`), ou quand
    une étape dont elle dépend varie. () : commune. Lue par le plan d'un lot (`compute`) et par la
    source d'un plan d'essais (`variation_steps`)."""
    because = {}
    for spec in pipeline.ordered():
        inherited = [name for up in spec.depends_on for name in because.get(up, ())]
        because[spec.key] = tuple(dict.fromkeys(_varies_by(pipeline, spec, changed, model_varies)
                                                + inherited))
    return because


def _varies_by(pipeline, spec, changed, model_varies: bool) -> list:
    """Ce qui fait varier l'étape `spec` PAR ELLE-MÊME (sans son amont) — `varies_because`."""
    own = [name for name in pipeline.watched_of(spec) if name in changed]
    if spec.toggle and spec.toggle in changed:
        # Coché sur certaines cards seulement : « avec ou sans », c'est ce que le lot teste.
        own.append(spec.toggle)
    if model_varies and pipeline.employs_card_model(spec):
        own.append(MODEL)
    return own


def compute(pipeline, elements, values: list, models: list) -> list:
    """Les étapes du lot, en `LotStep` dans l'ordre du pipeline. `elements` : les cards ACTIVES du
    lot ; `values[i]` et `models[i]` : les réglages et le modèle demandé de `elements[i]`. Une étape
    qui n'a lieu pour aucune card n'y figure pas."""
    changed = varying(values)
    model_varies = len({str(m) for m in models}) > 1
    takes_place = [{spec.key for spec in pipeline.applicable(element, model)}
                   for element, model in zip(elements, models)]
    because, steps, loaded = {}, [], None
    for spec in pipeline.ordered():
        employs = pipeline.employs_card_model(spec)
        inherited = [name for up in spec.depends_on for name in because.get(up, ())]
        because[spec.key] = tuple(dict.fromkeys(_varies_by(pipeline, spec, changed, model_varies)
                                                + inherited))
        by_model = {}
        for element, model, keys in zip(elements, models, takes_place):
            if spec.key in keys:
                by_model.setdefault(model if employs else None, []).append(element.pk)
        if not by_model:
            continue
        if sum(len(ids) for ids in by_model.values()) < len(elements) and not because[spec.key]:
            # Elle a lieu sur une PARTIE des cards (son interrupteur, ou un réglage qui l'écarte par
            # `applies` — le nivellement sous `preprocess_audio`) : c'est encore une variation.
            because[spec.key] = (PART,)
        groups = list(by_model.items())
        if employs:
            # Le groupe qui garde le modèle chargé à la fin de l'étape d'avant passe en premier
            # (tri stable : les autres restent dans l'ordre du lot).
            groups.sort(key=lambda group: group[0] != loaded)
            loaded = groups[-1][0]
        steps.append(LotStep(step=spec.key, label=spec.label or spec.key,
                             varies=bool(because[spec.key]), because=because[spec.key],
                             groups=tuple((model, tuple(ids)) for model, ids in groups)))
    return steps


def plan_for(elements) -> list:
    """Les étapes d'un lot à partir de ses cards : le pipeline, les réglages (`settings_snapshot`,
    la règle de la révision) et le modèle demandé, lus des déclarations de leur app — `[]` pour une
    app sans pipeline ou un lot sans card active. Une card désactivée dans ce qui la contient — sa
    source qui la compose, ou son lot (`card_activity.active_only`, lue en masse) — n'y entre pas."""
    from wama.common.services.card_activity import active_only
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.services.revisions import settings_snapshot
    elements = active_only(elements)
    if not elements:
        return []
    pipeline = pipeline_of(elements[0])
    if pipeline is None:
        return []
    app = elements[0]._meta.app_label
    return compute(pipeline, elements,
                   [settings_snapshot(app, element) for element in elements],
                   [pipeline.requested_model(element) for element in elements])


def describe(step, app: str, element=None) -> str:
    """Ce que l'infobulle d'une étape du lot dit du plan : « commune aux cards », ou « varie :
    Modèle, Mode VAD — whisper (2), canary (1) ». Les réglages par leur libellé du schéma — celui du
    domaine des cards du lot quand `element` en est une (`app_modes.element_schema`), sinon le
    schéma principal de l'app."""
    if not step.varies:
        return 'commune aux cards du lot'
    from wama.common.app_about import short_name
    from wama.common.utils.app_modes import element_schema
    from wama.common.utils.param_schema import _pget, schema_for_app
    schema = element_schema(element) if element is not None else schema_for_app(app)
    labels = {_pget(p, 'name'): _pget(p, 'label') for p in schema or ()}
    labels.update({MODEL: 'modèle', PART: "a lieu sur une partie des cards"})
    why = ', '.join(dict.fromkeys(str(labels.get(name) or name) for name in step.because))
    models = [f'{short_name(str(model))} ({len(ids)})' for model, ids in step.groups if model]
    return f"varie : {why}" + (f" — {', '.join(models)}" if len(models) > 1 else '')


def summary(steps) -> str:
    """Les étapes du lot en une ligne, ce que la card du lot montre : « Nivellement → Transcription
    (whisper ×2, canary) → Résumé ». Les modèles par leur nom court (`app_about.short_name`)."""
    from wama.common.app_about import short_name
    parts = []
    for step in steps:
        named = [(short_name(str(model)), len(ids)) for model, ids in step.groups if model]
        if step.varies and len(named) > 1:
            shown = ', '.join(f'{name} ×{n}' if n > 1 else name for name, n in named)
            parts.append(f'{step.label} ({shown})')
        else:
            parts.append(step.label)
    return ' → '.join(parts)


# ── LES CYCLES DE LOT : l'ordre d'un lot et son gain (marche 3, 2026-12-13) ─────────────────────

#: Les deux ordres d'un lot (`ROUTE §10.6` 4.5) : chaque card de bout en bout, ou par cycles de lot.
SEQUENTIAL = 'sequential'
OPTIMIZED = 'optimized'
#: … et le troisième mode, AUTO (marche 4) : l'ordre optimisé quand son gain estimé atteint les
#: SEUILS du registre des limites (`accounts.limits`, part du lot ET minutes), sinon séquentiel.
AUTO = 'auto'
MODES = (AUTO, SEQUENTIAL, OPTIMIZED)
#: Le mode d'un lancement, retenu dans la mémoire de lancement de chaque card du lot — posé par le
#: geste qui lance (`note_gesture`, `retain_gesture`) ; sans lui, séquentiel.
MODE = 'batch_mode'
#: Le GESTE qui a lancé la card : `{'id', 'user'}` — un id par clic, partagé par les cards qu'il
#: lance (AUTO se tranche une fois pour elles), et le compte dont les seuils s'appliquent.
GESTURE = 'batch_gesture'
#: Ce qu'AUTO a décidé et pourquoi (`auto_decision`) : ce que l'état du lot DIRA (marche 6).
DECISION = 'batch_auto'
#: Ce que la mémoire de lancement retient du modèle de la card, et de celui d'un select
#: (`task_skeleton` : `ctx.remember('model_key')`, `TaskContext.setting_model`).
_CARD_MODEL = 'model_key'
_SETTING_MODEL = 'setting_model:'


@dataclass(frozen=True)
class CardStep:
    """Une étape qu'une card du lot doit encore jouer dans son lancement."""
    card: int
    step: str
    #: La clé de catalogue du modèle qu'elle charge — None quand il n'est pas connu avant qu'elle
    #: joue (« auto » que sa glu tire) ou qu'elle n'en déclare aucun : elle reste à sa place dans sa
    #: card, jamais regroupée.
    model: object
    #: Sa place dans l'ordre du pipeline : entre deux modèles à départager, le plus en amont d'abord.
    order: int = 0
    #: Sa durée estimée (`process_runs.step_eta_seconds`), chargement non compris : les
    #: changements de modèle se comptent à part (`switch_cost`).
    seconds: float = 0.0


@dataclass(frozen=True)
class Round:
    """Un CYCLE DE LOT : UN modèle sur toutes les étapes qui lui reviennent — pour chaque card, ses
    étapes consécutives de ce modèle (`parts` : `((card, (étape, …)), …)`, dans l'ordre du lot).
    `model` None : les étapes d'une card dont aucun modèle n'est connu, un cycle à elles seules."""
    model: object
    parts: tuple

    def cards(self) -> tuple:
        return tuple(card for card, _steps in self.parts)


def segments(steps) -> list:
    """Les étapes d'UNE card coupées là où le modèle change : `[(modèle, (CardStep, …)), …]`. Une
    étape dont le modèle n'est pas connu (ou sans modèle) reste avec celle qui la précède — en tête,
    avec la première dont le modèle est connu : elle joue à sa place dans la card (priorité 2 : les
    étapes consécutives d'un même modèle, résumé puis cohérence, restent ensemble)."""
    out = []
    for step in steps:
        if not out:
            out.append([step.model, [step]])
            continue
        model, part = out[-1]
        if step.model is None or step.model == model:
            part.append(step)
        elif model is None:
            out[-1][0] = step.model
            part.append(step)
        else:
            out.append([step.model, [step]])
    return [(model, tuple(part)) for model, part in out]


def _round(model, chosen) -> Round:
    return Round(model, tuple((card, tuple(step.step for step in part))
                              for card, (_model, part) in chosen))


def sequential(cards) -> list:
    """L'ordre SÉQUENTIEL — celui d'aujourd'hui : chaque card de bout en bout, dans l'ordre du lot.
    `cards` : `[(card, [CardStep, …]), …]`. En cycles d'une seule card, pour se mesurer comme
    l'ordre optimisé (`switch_cost`)."""
    return [_round(model, [(card, (model, part))])
            for card, steps in cards for model, part in segments(steps)]


def optimized(cards, loaded=None) -> list:
    """L'ordre par CYCLES DE LOT. `cards` : `[(card, [CardStep, …]), …]` dans l'ordre du lot ;
    `loaded` : le modèle chargé au départ. À chaque cycle, le modèle encore chargé s'il sert à une
    card ; sinon celui de l'étape la plus en amont du pipeline (à égalité, la première card du lot) ;
    il joue alors la tête de toutes les cards qui l'emploient. Une card dont la tête n'a aucun modèle
    connu joue seule, quand plus aucun modèle connu n'attend."""
    queue = {card: segments(steps) for card, steps in cards if steps}
    rank = {card: index for index, (card, _steps) in enumerate(cards)}
    rounds = []
    while queue:
        heads = [(card, parts[0]) for card, parts in queue.items()]
        known = [(head[1][0].order, rank[card], head[0]) for card, head in heads
                 if head[0] is not None]
        if not known:
            model, chosen = None, heads[:1]
        else:
            models = {model for _order, _rank, model in known}
            model = loaded if loaded in models else min(known, key=lambda k: k[:2])[2]
            chosen = [(card, head) for card, head in heads if head[0] == model]
        rounds.append(_round(model, chosen))
        for card, _head in chosen:
            queue[card].pop(0)
            if not queue[card]:
                del queue[card]
        if model is not None:
            loaded = model
    return rounds


def _switch_seconds(model) -> tuple:
    from wama.model_manager.services.eta_estimator import switch_seconds
    return switch_seconds(str(model))


def switch_cost(rounds, loaded=None, cost=None) -> float:
    """Ce que coûtent les changements de modèle d'un ordre, en secondes : à chaque cycle d'un AUTRE
    modèle que celui chargé, son chargement et le déchargement du précédent
    (`eta_estimator.switch_seconds`, mesurés à la marche 1). `cost(modèle)` → `(chargement,
    déchargement)` ; une étape sans modèle connu ne change rien."""
    cost = cost or _switch_seconds
    seen, total = {}, 0.0
    for current in rounds:
        if current.model is None or current.model == loaded:
            continue
        for model in (current.model, loaded):
            if model is not None and model not in seen:
                seen[model] = cost(model)
        total += seen[current.model][0] + (seen[loaded][1] if loaded is not None else 0.0)
        loaded = current.model
    return total


def gain(cards, loaded=None, cost=None) -> dict:
    """Les deux ordres d'un lot et le gain de l'un sur l'autre : `sequential_s` et `optimized_s`
    (la durée estimée des étapes, plus les changements de modèle de l'ordre), `gain_s`,
    `gain_share` (sur la durée de l'ordre séquentiel) et `rounds` (l'ordre optimisé). Les étapes
    sont les mêmes dans les deux ordres : seuls les chargements diffèrent."""
    work = sum(step.seconds for _card, steps in cards for step in steps)
    before = switch_cost(sequential(cards), loaded, cost)
    rounds = optimized(cards, loaded)
    after = switch_cost(rounds, loaded, cost)
    total = work + before
    return {'sequential_s': total, 'optimized_s': work + after, 'gain_s': before - after,
            'gain_share': (before - after) / total if total else 0.0, 'rounds': rounds}


# ── Ce que l'ordonnanceur lit d'un lot qui tourne ─────────────────────────────────────────────

def launch_facts(app_id: str, card) -> dict:
    """La mémoire du lancement EN COURS d'une card : ses faits quand elle appartient à la tâche
    que la card porte (`task_id`), sinon {} — la lecture du squelette (`task_skeleton.launch_facts`)."""
    from wama.common.utils.task_skeleton import launch_facts as facts_of
    return facts_of(app_id, card.pk, getattr(card, 'task_id', '') or '')


def step_model(pipeline, spec, card, facts: dict, *, app_id: str = '', card_model=None):
    """La clé de catalogue du modèle que l'étape `spec` charge pour `card`, CONNUE avant qu'elle
    joue : celle que le lancement a retenue (`facts`), sinon celle que la card désigne. None sous
    « auto » non encore tiré, ou pour une étape qui ne lit aucun select de modèle.

    `app_id` (marche 3b, 2026-12-13) : sous « auto », TIRER pour le lancement ouvert de la card —
    le tirage même qu'elle fera, retenu dans sa mémoire de lancement (`task_skeleton.launch_fact`) :
    son modèle par le résolveur que l'app déclare au squelette (`card_model`, le `model_key` de
    `run_item_task`), un select par le tirage déclaré (`auto_model.launch_key`). Un select dont
    « auto » ne se tranche qu'à l'appel reste inconnu : l'étape reste à sa place."""
    from wama.common.utils.auto_model import is_auto
    from wama.common.utils.model_keys import catalog_key

    def known(value):
        value = str(value or '')
        return value if value and not is_auto(value) else ''

    # Une app qui ne déclare AUCUN select du modèle de la card (le describer, l'avatarizer : chaque
    # étape lit le sien) : `employs_card_model` y vaut oui pour toute étape (la règle d'avant), mais
    # le modèle qu'une étape charge est celui du select qu'elle lit.
    from wama.common.utils.detail_registry import DetailRegistry
    selects_only = (DetailRegistry.engine_field(pipeline.app) is None
                    and bool(pipeline.model_settings(spec)))
    if pipeline.employs_card_model(spec) and not selects_only:
        engine = DetailRegistry.engine_field(pipeline.app)
        value = known(facts.get(_CARD_MODEL) or facts.get(f'{_SETTING_MODEL}{engine}')
                      or pipeline.requested_model(card))
        if not value and app_id:
            from wama.common.utils.task_skeleton import launch_fact, launch_model_key
            if card_model is not None:
                value = known(launch_fact(app_id, card, _CARD_MODEL,
                                          lambda: launch_model_key(card_model, card, app_id)))
            elif engine:
                # Sans résolveur déclaré au squelette (le synthesizer, une app générée) : le tirage
                # du select du modèle de la card, que sa glu lit par `ctx.setting_model`.
                from wama.common.utils.auto_model import launch_key
                value = known(launch_fact(app_id, card, f'{_SETTING_MODEL}{engine}',
                                          lambda: launch_key(card, app_id, engine)))
    else:
        value = ''
        for field in pipeline.model_settings(spec):
            value = known(facts.get(f'{_SETTING_MODEL}{field}') or getattr(card, field, ''))
            if not value and app_id:
                from wama.common.utils.auto_model import launch_key
                from wama.common.utils.task_skeleton import launch_fact
                value = known(launch_fact(app_id, card, f'{_SETTING_MODEL}{field}',
                                          lambda field=field: launch_key(card, app_id, field)))
            if value:
                break
    return catalog_key(value, pipeline.app) if value else None


def _left_states() -> frozenset:
    """Les états d'une ligne dont l'étape reste à JOUER dans son lancement."""
    from wama.common.models import JOB_AWAITING_RESOURCES, JOB_PENDING, JOB_RUNNING
    return frozenset({JOB_PENDING, JOB_RUNNING, JOB_AWAITING_RESOURCES})


def card_steps(pipeline, card, facts: dict, *, app_id: str = '', card_model=None) -> list:
    """Les étapes que `card` doit encore jouer dans son lancement en cours, dans l'ordre — celles
    de son plan (`process_runs.launch_steps`) que ce lancement n'a pas encore rendues —, avec leur
    modèle connu (tiré pour son lancement avec `app_id`, `step_model`) et leur durée estimée."""
    from wama.common.services import process_runs
    rows = pipeline.rows(card)
    task = getattr(card, 'task_id', '') or ''
    order = {spec.key: index for index, spec in enumerate(pipeline.ordered())}
    left, states = [], _left_states()
    for spec in process_runs.launch_steps(pipeline, card, rows):
        row = rows.get(spec.key)
        if row is not None and task and row.task_id == task and row.status not in states:
            continue                     # rendue (ou en échec) par ce lancement
        left.append(CardStep(card.pk, spec.key,
                             step_model(pipeline, spec, card, facts, app_id=app_id,
                                        card_model=card_model),
                             order.get(spec.key, 0),
                             process_runs.step_eta_seconds(spec, card, row, model_loaded=True)
                             or 0.0))
    return left


def lot_cards(item, *, light: bool = False) -> list:
    """Les cards du lot de `item` (lui compris ; une card sans lot est un lot d'un), fraîches —
    `light` : sans leurs champs lourds (`batch_elements`)."""
    from wama.common.utils.batch_common import batch_elements, batch_of
    lot = batch_of(item)
    return list(batch_elements(lot, type(item), light=light)) if lot is not None else [item]


def lot_state(item, app_id: str, card_model=None, *, draw: bool = True) -> tuple:
    """`(cards, chargé)` : les cards du lot de `item` dont un lancement est OUVERT (actives),
    chacune avec les étapes qui lui restent — `[(card, [CardStep, …]), …]` dans l'ordre du lot — et
    le modèle CHARGÉ : celui de la dernière étape rendue dans le lot par ces lancements (la ligne
    dit le modèle EMPLOYÉ), None sans étape rendue. Le modèle d'une étape encore inconnu (« auto »)
    se TIRE pour le lancement de sa card (`step_model`) : `card_model`, le résolveur que l'app
    déclare au squelette — les cards d'un lot sont d'une même app. `draw=False` : ne rien tirer ni
    retenir — la lecture de qui AFFICHE (`lot_progress`), qui ne décide de rien."""
    from wama.common.models import JOB_SUCCESS
    from wama.common.services.card_activity import inactive_ids
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.services.process_runs import OPEN_STATES
    cards, last = [], None
    members = lot_cards(item)
    off = inactive_ids(members)
    for card in members:
        pipeline = pipeline_of(card)
        if pipeline is None:
            continue
        task = getattr(card, 'task_id', '') or ''
        for row in pipeline.rows(card).values():
            if (task and row.task_id == task and row.status == JOB_SUCCESS and row.finished_at
                    and (last is None or row.finished_at > last[0])):
                last = (row.finished_at, pipeline, row, card)
        if card.status in OPEN_STATES and str(card.pk) not in off:
            cards.append((card.pk, card_steps(pipeline, card, launch_facts(app_id, card),
                                              app_id=app_id if draw else '',
                                              card_model=card_model)))
    loaded = None
    if last is not None:
        _at, pipeline, row, card = last
        loaded = row.model_key or step_model(pipeline, pipeline.spec(row.node_id), card,
                                             launch_facts(app_id, card))
    return cards, loaded


#: Le début de ce que dit une card qui a cédé — écrit en base (`yield_card`) : ce qui reconnaît une
#: cession quand la mémoire du lancement a disparu (`wait_lost`).
WAITING_PREFIX = 'En attente dans le lot'


def waiting_message(rounds, position: int) -> str:
    """Ce que dit une card qui attend son cycle de lot : « En attente dans le lot : cycle de lot 2
    sur 3 — whisper »."""
    from wama.common.app_about import short_name
    current = rounds[position]
    name = short_name(str(current.model)) if current.model else 'ses étapes'
    return f"{WAITING_PREFIX} : cycle de lot {position + 1} sur {len(rounds)} — {name}"


# ── L'EXÉCUTION : la cession d'une card et son issue (marches 2 et 3, 2026-12-13) ─────────────

#: Ce que la mémoire de lancement d'une card qui a CÉDÉ garde pour son réveil
#: (`TaskContext.remember`) : le message de sa re-livraison.
YIELDED = 'batch_yielded'
#: Un réveil se RÉCLAME une fois (`cache.add`) : deux issues simultanées dans le lot n'envoient
#: qu'un message pour la même cession.
_WAKE_CLAIM_S = 300


def must_yield(item, app_id: str, next_step: str, card_model=None) -> str:
    """La card `item` doit-elle CÉDER avant son étape `next_step` — appartient-elle à un cycle de
    lot dont le tour n'est pas venu ? Rend le message à dire sur la card (« En attente dans le lot :
    … »), ou '' : elle continue. En mode SÉQUENTIEL (tout lancement hors du ▶ d'un lot), jamais :
    chaque card joue de bout en bout. En mode OPTIMISÉ, elle cède quand le premier cycle de l'ordre optimisé du reste du lot
    (`optimized`, depuis le modèle chargé) n'est pas le sien. En mode AUTO, le lot se tranche
    d'abord (`decide_auto`), une fois pour le geste. Ne lève jamais : dans le doute, la
    card continue — l'ordre d'aujourd'hui. `card_model` : le résolveur du modèle de la card que
    l'app déclare au squelette (`lot_state`)."""
    facts = launch_facts(app_id, item)
    mode = facts.get(MODE)
    try:
        if mode == AUTO:
            mode = decide_auto(item, app_id, card_model, facts)
        if mode != OPTIMIZED:
            return ''
        cards, loaded = lot_state(item, app_id, card_model)
        rounds = optimized(cards, loaded)
    except Exception:
        logger.exception("ordre du lot de %s #%s", app_id, item.pk)
        return ''
    if not rounds or item.pk in rounds[0].cards():
        return ''
    position = next((index for index, current in enumerate(rounds)
                     if item.pk in current.cards()), None)
    return '' if position is None else waiting_message(rounds, position)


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
        'priority': celery_priority_for(item._meta.app_label, getattr(item, 'user', None)),
    })
    fields = {'status': JOB_AWAITING_RESOURCES}
    if error_field in {f.name for f in item._meta.get_fields()}:
        fields[error_field] = message
    type(item).objects.filter(pk=item.pk).update(**fields)
    ctx.console(message, level='info')
    return True


def card_issue(item, app_id: str, outcome: str, card_model=None) -> str:
    """L'ISSUE d'une card — appelée par le squelette une fois par livraison qui s'achève :
    `success`, `yielded` (elle a cédé), `continues` (re-livrée : attente d'un modèle, de la VRAM,
    file suivante), `ended` (échec, arrêt, durée max, refus). Sur une réussite ou une fin, le lot
    répété (`repetition_issue`) : le passage se garde en version, et le suivant part quand toutes les
    cards de la répétition ont fini celui-ci — rend ce qu'il faut en dire, '' quand rien ne suit. Puis,
    quelle que soit l'issue, le réveil des cards du lot qui ont cédé et dont le tour est venu
    (`_wake_ready`). Ne lève jamais : la card a déjà son issue. `card_model` : comme pour
    `must_yield`. `STOPPED` (`card_left`) : une fin voulue par l'utilisateur — une fin pour le lot,
    dont la reprise ne relance rien."""
    said = ''
    stopped = outcome == STOPPED
    if stopped:
        outcome = 'ended'
    if outcome in ('success', 'ended'):
        try:
            said = repetition_issue(item, app_id, outcome)
        except Exception:
            logger.exception("passage suivant du lot de %s #%s", app_id, item.pk)
    try:
        _wake_ready(item, app_id, card_model)
    except Exception:
        logger.exception("réveil du lot de %s #%s", app_id, item.pk)
    if outcome in ('success', 'ended'):
        # La variation d'un plan d'essais a fini : sa source repart quand plus aucune n'est en cours.
        try:
            _wake_source(item, app_id)
        except Exception:
            logger.exception("réveil de la source de %s #%s", app_id, item.pk)
        # La passe du lot a fini : ses échecs PASSAGERS repartent (2026-12-25, `retake_failures`).
        try:
            retake_failures(item, app_id, STOPPED if stopped else outcome)
        except Exception:
            logger.exception("reprise des échecs du lot de %s #%s", app_id, item.pk)
    return said


#: L'issue d'une card ARRÊTÉE par l'utilisateur (`card_left(stopped=True)`) : une fin pour le lot.
STOPPED = 'stopped'


#: Les relances automatiques d'une card en échec passager, comptées par card (cache) — remises à
#: zéro quand la fin de passe les a DITES (rattrapée ou toujours en échec).
_RETAKE_TTL_S = 3 * 24 * 3600


def _retake_key(card) -> str:
    return f"wama:batch_retake:{type(card)._meta.label_lower}:{card.pk}"


def _said_key(card) -> str:
    """Le lancement dont la fin de passe a déjà été DITE pour cette card : une issue ultérieure du lot
    (une voisine arrêtée, supprimée) ne la relance ni ne la redit — un nouveau lancement (l'utilisateur
    la relance) rouvre la décision."""
    return f"wama:batch_retake_said:{type(card)._meta.label_lower}:{card.pk}"


def _failure_class_of(app_id: str, card):
    """La classe de l'échec du lancement EN COURS de `card` (`RunOutcome` `echec` écrit par le squelette,
    `task_skeleton._failure`, qui porte son lancement) — None quand ce lancement n'a écrit aucun échec :
    une card ARRÊTÉE (`stop_instance` efface sa tâche) ou refusée après un crash (« relancer
    manuellement ») n'est pas en échec passager, quel qu'ait été son échec d'avant (revérification du
    2026-12-25). Le fait est rangé sous l'APP de la surface (`run_outcome.record` → `surface_app`) :
    une card de domaine (`enhancer.audio`) se lit sous `enhancer` (seconde relecture à neuf). Toute
    card que le ▶ commun lance porte sa tâche (`process_control.begin_processing`, champ `task_id`)."""
    from wama.common.models import RunOutcome
    from wama.common.utils.app_modes import surface_app
    launch = getattr(card, 'task_id', '') or ''
    if not launch:
        return None
    fact = (RunOutcome.objects.filter(signal='echec', app=surface_app(app_id),
                                      object_type=type(card).__name__, object_id=card.pk,
                                      detail__lancement=launch)
            .order_by('-occurred_at').values_list('detail', flat=True).first())
    return None if fact is None else str(fact.get('classe') or '')


def retake_failures(item, app_id: str, outcome: str) -> list:
    """La REPRISE DES ÉCHECS en fin de passe d'un LOT (décision 3 de Fabien, 2026-12-25 : « à la fin,
    les échecs sont relancés automatiquement avec réglage du nombre de relances sur la page des
    réglages, seuils et limites, et l'information donnée à l'utilisateur à la fin de la passe ») — la
    règle de toute évaluation (`network_retry.retry_rounds`) : le même réglage (`failed_retries`) et la
    même lecture de ce qui est passager (`process_supervision.failure_class`, qui y ajoute la place GPU
    refusée), servie aux cards d'un lot. Une card repart AUSSITÔT : son tour revient derrière la file
    (le gouverneur l'y place), là où un banc attend entre ses tours (il appelle seul le fournisseur).

    Quand plus AUCUNE card du lot de `item` n'est en cours, chaque card dont le lancement EN COURS a
    échoué en PASSAGER (`_failure_class_of` — une card arrêtée par l'utilisateur ou refusée après un
    crash n'en est pas) repart par le ▶ commun (`item_views.start_one_item`), dans le mode du geste qui
    l'avait lancée (séquentiel, optimisé — sa NOTE, `_note_key`, que la fin du lancement n'efface pas),
    au plus `network_retry.failed_retries()` fois (défaut 3) ; un refus du modèle, une erreur de la
    route, ne repartent jamais, ni rien quand la passe finit par un ARRÊT de l'utilisateur (`outcome`
    `STOPPED`, `card_left`). Quand rien ne repart plus, la fin de passe est DITE au propriétaire (sa
    console) : ce qui reste en échec et pourquoi (relances épuisées, arrêt, refus de la relance avec
    sa raison), et ce que les relances ont rattrapé — une fois par lancement (`_said_key`). Une card
    sans lot n'est pas concernée. Rend les cards relancées."""
    from django.contrib.auth import get_user_model
    from django.core.cache import cache

    from wama.common.models import JOB_FAILURE, JOB_SUCCESS
    from wama.common.services.card_activity import inactive_ids
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.batch_common import batch_of
    from wama.common.utils.network_retry import failed_retries

    fresh = type(item).objects.filter(pk=item.pk).first()
    if fresh is None or batch_of(fresh) is None:
        return []
    cards = lot_cards(fresh)
    if any(card.status in OPEN_STATES for card in cards):
        return []                       # la passe continue : la dernière card qui finit décidera
    off = inactive_ids(cards)

    def launch_of(card):
        return str(getattr(card, 'task_id', '') or '')

    def unsaid(card):
        return cache.get(_said_key(card)) != f'{launch_of(card)}:{card.status}'

    failed = [card for card in cards
              if card.status == JOB_FAILURE and str(card.pk) not in off and unsaid(card)]
    recovered = [card for card in cards if card.status == JOB_SUCCESS and cache.get(_retake_key(card))]
    if not failed and not recovered:
        return []
    # Une seule décision par fin de passe : la clé nomme le LANCEMENT de chaque card, lu avec son
    # statut — deux issues qui ont lu le même état de la passe se la disputent, la seconde s'efface.
    claim = (f"wama:batch_retake_claim:{type(fresh)._meta.label_lower}:{batch_of(fresh).pk}:"
             + ','.join(f'{card.pk}:{launch_of(card)}' for card in failed + recovered))
    if not cache.add(claim, 1, _RETAKE_TTL_S):
        return []
    budget = failed_retries()
    retaken, lasting = [], []
    from wama.common.utils.item_views import declaration_for, start_one_item
    declared = declaration_for(type(fresh))
    users = get_user_model().objects
    gestures = {}
    for card in failed:
        played = cache.get(_retake_key(card)) or 0
        cause = _failure_class_of(app_id, card)
        owner = users.filter(pk=getattr(card, 'user_id', None)).first()
        if cause != 'transient' or played >= budget:
            lasting.append((card, played, cause, ''))
            continue
        if outcome == STOPPED:
            # La passe finit par un ARRÊT de l'utilisateur : rien ne repart dans son dos.
            lasting.append((card, played, cause, STOPPED))
            continue
        if declared is None or owner is None:
            lasting.append((card, played, cause, "aucune déclaration de lancement" if declared is None
                            else "propriétaire introuvable"))
            continue
        # Le MODE du geste qui avait lancé la card : sa NOTE (`note_gesture`, posée par le ▶ sous
        # son verrou), que la fin du lancement n'efface pas — la mémoire du lancement, elle, est
        # refermée avant que la fin de passe ne se décide (`task_skeleton._close_launch`).
        mode = (cache.get(_note_key(type(card), card.pk)) or {}).get('mode') or SEQUENTIAL
        key = (mode, owner.pk)
        if key not in gestures:
            gestures[key] = gesture(mode, owner)
        # Le compteur est posé AVANT l'envoi : une tâche qui échoue aussitôt le lit déjà.
        cache.set(_retake_key(card), played + 1, _RETAKE_TTL_S)
        _item, _task, denied = start_one_item(declared, card.pk, user=owner, batch_mode=gestures[key])
        if denied is None:
            retaken.append(card)
            _tell_requester(owner, app_id, card, f"Échec passager : relance automatique {played + 1} "
                                                 f"sur {budget} (fin de passe du lot).", level='info')
        else:
            cache.set(_retake_key(card), played, _RETAKE_TTL_S)
            lasting.append((card, played, cause, str(denied[1] or '')))
    for chosen in gestures.values():
        gesture_sent(chosen)
    if retaken:
        return retaken
    # La passe est FINIE : ce qu'elle laisse se dit, une fois par lancement, et les compteurs repartent
    # de zéro (un nouveau lancement par l'utilisateur rouvre la décision).
    for card in recovered:
        played = cache.get(_retake_key(card)) or 0
        cache.delete(_retake_key(card))
        cache.set(_said_key(card), f'{launch_of(card)}:{card.status}', _RETAKE_TTL_S)
        _tell_requester(users.filter(pk=getattr(card, 'user_id', None)).first(), app_id, card,
                        f"Fin de passe du lot : rattrapée après {played} relance{'s' if played > 1 else ''} "
                        f"automatique{'s' if played > 1 else ''}.", level='info')
    for card, played, cause, refused in lasting:
        cache.delete(_retake_key(card))
        cache.set(_said_key(card), f'{launch_of(card)}:{card.status}', _RETAKE_TTL_S)
        # Une card ARRÊTÉE n'a plus de tâche (`process_control.stop_instance` l'efface) ; une card
        # dont la tâche a fini sans écrire d'échec a été INTERROMPUE (place refusée pour de bon,
        # worker tué) — deux causes, deux phrases (troisième relecture à neuf, 2026-12-26).
        stopped_card = cause is None and not launch_of(card)
        relaunches = f"{played} relance{'s' if played > 1 else ''} automatique{'s' if played > 1 else ''}"
        why = ("échec passager, non relancé : le lot a été arrêté" if refused == STOPPED
               else f"échec passager, relance refusée : {refused}" if refused
               # Au-delà des relances, on le dit et on propose de relancer (Fabien, 2026-12-26).
               else f"toujours en échec après {relaunches} (panne passagère) : à relancer"
               if played and cause == 'transient'
               # Une relance qui échoue AUTREMENT ne se dit pas « panne passagère » (relecture à neuf du
               # 2026-12-26) : son dernier échec n'en est pas une, il ne se relance pas tout seul.
               else f"en échec non passager après {relaunches}, non relancé" if played
               else "arrêtée, non relancée" if stopped_card
               else "interrompue sans échec écrit (place refusée ou worker arrêté) : à relancer à la main"
               if cause is None
               else "échec passager, relances automatiques désactivées" if cause == 'transient' and not budget
               else "échec non passager, non relancé")
        # Une card arrêtée se dit sans alarme : le geste est voulu.
        _tell_requester(users.filter(pk=getattr(card, 'user_id', None)).first(), app_id, card,
                        f"Fin de passe du lot : {why}.",
                        **({'level': 'info'} if stopped_card or outcome == STOPPED else {}))
    return retaken


def _ready(card, app_id: str, facts: dict, first_round) -> bool:
    """Le tour de la card qui a cédé est-il venu ? En mode séquentiel, toujours : elle repart
    aussitôt. En mode optimisé, quand elle est du premier cycle de l'ordre du reste du lot —
    `first_round()`, calculé une fois par issue."""
    if facts.get(MODE) != OPTIMIZED:
        return True
    first = first_round()
    return first is None or card.pk in first.cards()


def _wake_ready(item, app_id: str, card_model=None) -> int:
    """Réveille les cards du lot de `item` (lui compris ; une card sans lot est un lot d'un) qui ont
    CÉDÉ et dont le tour est venu : le message gardé par `yield_card`, envoyé une fois (réclamé), le
    fait retiré de leur mémoire APRÈS l'envoi — un broker injoignable laisse la cession à la
    prochaine issue. Prolonge au passage la mémoire de lancement de chaque card du lot — un lot plus
    long que `LAUNCH_TTL_S` ne la perd pas. Rend le nombre de cards réveillées."""
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.utils.task_skeleton import open_launch, prolong_launch
    cards = lot_cards(item)
    waiting = set(type(item).objects.filter(pk__in=[card.pk for card in cards],
                                            status=JOB_AWAITING_RESOURCES)
                  .values_list('pk', flat=True))
    computed = []

    def first_round():
        # L'ordre du reste du lot, une fois par issue — seulement si une card optimisée attend.
        if not computed:
            cards_left, loaded = lot_state(item, app_id, card_model)
            rounds = optimized(cards_left, loaded)
            computed.append(rounds[0] if rounds else None)
        return computed[0]

    woken = 0
    for card in cards:
        launch, facts = open_launch(app_id, card.pk)
        if not launch:
            continue
        prolong_launch(app_id, card.pk)
        wake = facts.get(YIELDED)
        if (not wake or card.pk not in waiting or VARIATIONS in facts
                or not _ready(card, app_id, facts, first_round)):
            # Une source qui attend SES variations (`VARIATIONS`) ne repart que par leur issue
            # (`_wake_source`), jamais par celle d'une card de son lot.
            continue
        woken += _send_wake(app_id, card, launch, wake)
    return woken


def _send_wake(app_id: str, card, launch: str, wake: dict) -> int:
    """Envoie le message de re-livraison `wake` gardé par `yield_card` pour la card qui a cédé — une
    fois (réclamé) ; le fait retiré de sa mémoire APRÈS l'envoi : un broker injoignable laisse la
    cession à la prochaine issue. Rend 1 si le message est parti, 0 s'il l'était déjà."""
    from celery import current_app
    from django.core.cache import cache

    from wama.common.utils.task_skeleton import change_launch
    claim = f"wama:batch_wake:{app_id}:{card.pk}:{launch}:{wake.get('retries')}"
    if not cache.add(claim, 1, _WAKE_CLAIM_S):
        return 0
    try:
        current_app.send_task(wake['name'], args=wake['args'], kwargs=wake['kwargs'],
                              task_id=launch, queue=wake.get('queue') or None,
                              priority=wake.get('priority'), retries=wake['retries'])
    except Exception:
        cache.delete(claim)
        raise
    change_launch(app_id, card.pk, launch, lambda kept: kept.pop(YIELDED, None))
    return 1


# ── LES MODES : le geste, AUTO et ses seuils, la bascule (marche 4, 2026-12-14) ───────────────

#: Une note de geste qui n'a pas trouvé sa tâche (broker absent, card relancée autrement) s'oublie.
_NOTE_TTL_S = 3 * 24 * 3600


def mode_asked(value) -> str:
    """Le mode que demande `value` (un champ du geste qui lance) ; '' → AUTO, le défaut du ▶ d'un
    lot (`ROUTE §10.6` 4.5, « Deux modes, et l'auto ») depuis que le choix se montre à côté de lui
    et que le lot dit son ordre (marche 6, 2026-12-24 — séquentiel jusque-là). `ValueError`, et la
    raison, pour ce qui n'en est pas un."""
    if value in (None, ''):
        return AUTO
    if value not in MODES:
        raise ValueError(f"Mode du lot : {', '.join(MODES)}.")
    return value


def gesture(mode: str, user) -> dict:
    """Le GESTE d'un clic qui lance des cards : son mode, un id partagé par toutes, le compte qui
    l'a fait (ses seuils). None pour le mode séquentiel : rien à retenir, une card sans geste noté
    joue de bout en bout."""
    import uuid
    if mode == SEQUENTIAL:
        return None
    return {'mode': mode, 'id': uuid.uuid4().hex, 'user': getattr(user, 'pk', None)}


def _sent_key(chosen: dict) -> str:
    return f"wama:batch_gesture:{chosen.get('id')}"


def gesture_sent(chosen) -> None:
    """Le geste a lancé TOUTES ses cards (appelé par la vue après sa boucle) : AUTO peut trancher.
    Avant, la première card partie verrait un lot incomplet — elle joue séquentiel en attendant."""
    from django.core.cache import cache
    if chosen:
        cache.set(_sent_key(chosen), True, _NOTE_TTL_S)


def _note_key(model, pk) -> str:
    return f"wama:batch_mode:{model._meta.label_lower}:{pk}"


def note_gesture(model, pk, chosen) -> None:
    """Le geste qui lance la card, noté pour sa tâche (`process_control.begin_processing`, sous son
    verrou, comme le passage d'une répétition) ; sans geste, la note part : TOUT autre lancement
    joue séquentiel."""
    from django.core.cache import cache
    if chosen:
        cache.set(_note_key(model, pk), dict(chosen), _NOTE_TTL_S)
    else:
        cache.delete(_note_key(model, pk))


def retain_gesture(app_id: str, item, launch: str) -> None:
    """À la PREMIÈRE livraison d'une card (`run_item_task`), le geste noté entre dans la mémoire de
    SON lancement : son mode (`MODE`) et le geste (`GESTURE`) — le premier qui écrit gagne. Ne lève
    jamais : sans note, la card joue séquentiel."""
    from django.core.cache import cache

    from wama.common.utils.process_control import pass_note
    try:
        chosen = cache.get(_note_key(type(item), item.pk))
        # Le passage d'une répétition aussi (marche 5) : la mémoire du lancement, prolongée à chaque
        # issue du lot, survit à la note d'un passage plus long qu'elle.
        played = pass_note(item)
        if not (chosen or played) or not launch:
            return
        from wama.common.utils.task_skeleton import change_launch

        def keep(facts):
            if chosen:
                facts.setdefault(MODE, chosen.get('mode'))
                facts.setdefault(GESTURE, {'id': chosen.get('id'), 'user': chosen.get('user')})
            if played:
                facts.setdefault(PASS, played)
        change_launch(app_id, item.pk, launch, keep)
    except Exception:
        logger.exception("mode du lot de %s #%s", app_id, getattr(item, 'pk', None))


def thresholds(user_id) -> tuple:
    """`(part en %, minutes)` : les SEUILS de l'ordre optimisé qui valent pour ce compte — la règle
    la plus spécifique du registre des limites (`limits.effective`), la générale sans compte."""
    from django.contrib.auth import get_user_model

    from wama.accounts import limits
    user = (get_user_model().objects.filter(pk=user_id).select_related('profile').first()
            if user_id else None)
    keys, rules = (limits.BATCH_GAIN_SHARE, limits.BATCH_GAIN_MINUTES), limits.load_rules()
    if user is None:
        return tuple(limits.general_rule(key, rules) for key in keys)
    return tuple(limits.effective(user, key, rules) for key in keys)


def auto_decision(estimate: dict, share_pct: int, minutes: int) -> dict:
    """Ce qu'AUTO décide d'un gain estimé (`gain`) : l'ordre optimisé quand le gain atteint la part
    du lot ET les minutes (un seuil à 0 ne retient rien), sinon séquentiel — un lot sans modèle
    partagé n'a aucun gain : les deux ordres coïncident. Rend ce que l'état du lot dira."""
    gain_s, share = float(estimate.get('gain_s') or 0), float(estimate.get('gain_share') or 0)
    meets = (gain_s > 0 and (not share_pct or share * 100 >= share_pct)
             and (not minutes or gain_s >= minutes * 60))
    return {'mode': OPTIMIZED if meets else SEQUENTIAL, 'gain_s': round(gain_s, 1),
            'gain_share': round(share, 4),
            'sequential_s': round(float(estimate.get('sequential_s') or 0), 1),
            'optimized_s': round(float(estimate.get('optimized_s') or 0), 1),
            'share_pct': int(share_pct or 0), 'minutes': int(minutes or 0)}


def decide_auto(item, app_id: str, card_model=None, facts: dict = None) -> str:
    """AUTO tranché UNE fois pour le geste qui a lancé `item`, une fois toutes ses cards lancées
    (`gesture_sent`) : la première card qui le demande ensuite calcule le gain du lot (`lot_state` — le tirage retenu de chaque card —, `gain`) et le confronte
    aux seuils du compte du geste ; la décision, réclamée au cache (la première l'emporte), vaut
    pour toutes les cards du geste, chacune la retenant dans sa mémoire de lancement (`MODE`,
    `DECISION`). Rend le mode décidé."""
    from django.core.cache import cache

    from wama.common.utils.task_skeleton import LAUNCH_TTL_S, change_launch
    facts = launch_facts(app_id, item) if facts is None else facts
    chosen = facts.get(GESTURE) or {}
    key = f"wama:batch_auto:{app_id}:{chosen.get('id') or item.pk}"
    decision = cache.get(key)
    if decision is None and chosen.get('id') and not cache.get(_sent_key(chosen)):
        # Le geste lance encore ses cards : rien n'est tranché, la card joue séquentiel jusqu'à sa
        # prochaine frontière d'étapes, où la question se repose (la note perdue : séquentiel).
        return SEQUENTIAL
    if decision is None:
        cards, loaded = lot_state(item, app_id, card_model)
        decision = auto_decision(gain(cards, loaded), *thresholds(chosen.get('user')))
        cache.add(key, decision, LAUNCH_TTL_S)
        decision = cache.get(key) or decision
    launch = getattr(item, 'task_id', '') or ''
    if launch:
        def settle(kept):
            if kept.get(MODE) == AUTO:
                kept[MODE], kept[DECISION] = decision['mode'], decision
        change_launch(app_id, item.pk, launch, settle)
    return decision['mode']


def set_mode(item, app_id: str, mode: str) -> int:
    """BASCULE le mode d'un lot qui tourne — « se défait en un clic » : chaque card du lot dont un
    lancement est ouvert retient `mode` (séquentiel ou optimisé). En séquentiel, les cards qui
    avaient cédé repartent aussitôt (`_wake_ready`). Rend le nombre de cards basculées. Le geste
    qui l'appelle (bouton du lot, outil de l'assistant) vient aux marches 6 et 8."""
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.task_skeleton import change_launch, open_launch
    if mode not in (SEQUENTIAL, OPTIMIZED):
        raise ValueError(f"Mode du lot : {SEQUENTIAL} ou {OPTIMIZED}.")
    from django.core.cache import cache
    switched = 0
    for card in lot_cards(item):
        # La NOTE du geste suit le choix, pour TOUTES les cards du lot : la reprise de fin de passe y
        # lit le mode de ses relances (`retake_failures`) — une card déjà en échec comprise.
        noted = cache.get(_note_key(type(card), card.pk))
        note_gesture(type(card), card.pk, None if mode == SEQUENTIAL else {**(noted or {}), 'mode': mode})
        launch, _facts = open_launch(app_id, card.pk)
        if not launch or card.status not in OPEN_STATES:
            continue
        change_launch(app_id, card.pk, launch, lambda kept: kept.__setitem__(MODE, mode))
        switched += 1
    try:
        _wake_ready(item, app_id)
    except Exception:
        logger.exception("réveil du lot de %s #%s", app_id, item.pk)
    return switched


def card_left(item, stopped: bool = False) -> None:
    """Une card QUITTE son lancement hors de sa tâche — arrêtée (`process_control.stop_instance`),
    réconciliée (worker tué, attente perdue), ou supprimée (l'issue se dit alors sur une card qui
    reste, `item_views._lot_waits_on`) : c'est une issue pour le lot, dont les cards qui ont cédé — ou qui attendent
    leur passage suivant — l'attendaient peut-être. La card s'y désigne par la clé sous laquelle ses
    révisions et son lancement s'écrivent (`DetailRegistry.surface_or_label` : la surface de son
    domaine, sinon son app). `stopped` : l'utilisateur l'a ARRÊTÉE — la fin de passe qui en découle
    ne relance aucun échec (`retake_failures`). Ne lève jamais."""
    try:
        from wama.common.utils.detail_registry import DetailRegistry
        card_issue(item, DetailRegistry.surface_or_label(type(item)), STOPPED if stopped else 'ended')
    except Exception:
        logger.exception("issue hors tâche de #%s", getattr(item, 'pk', None))


def wait_lost(item, error_field: str = 'error_message') -> bool:
    """Une card qui a CÉDÉ dans son lot (`AWAITING_RESOURCES`, le message `WAITING_PREFIX` écrit en
    base par `yield_card`) dont la mémoire de lancement n'est plus celle de sa tâche : son réveil
    était dans cette mémoire, plus rien ne la reprendra — Redis relancé sans elle, ou un lot resté
    sans issue plus de `LAUNCH_TTL_S`. Les autres attentes (un service, la VRAM, une autre file)
    sont dans le broker : elles ne se jugent pas ici. Sans champ de message, rien ne se conclut. La
    mémoire se lit sous la clé où le squelette l'a écrite (`DetailRegistry.surface_or_label`) : sous
    l'étiquette, une card du domaine audio de l'enhancer lisait celle d'une autre card (revérification
    du 2026-12-14)."""
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.task_skeleton import open_launch
    task = getattr(item, 'task_id', '') or ''
    said = str(getattr(item, error_field, '') or '') if error_field else ''
    if (getattr(item, 'status', None) != JOB_AWAITING_RESOURCES or not task
            or not said.startswith(WAITING_PREFIX)):
        return False
    launch, _facts = open_launch(DetailRegistry.surface_or_label(type(item)), item.pk)
    return launch != task


# ── LE PLAN D'ESSAIS : une source et ses variations (marche 7, 2026-12-21) ─────────────────────
# `WAMA_QUALITE §10.12.1` points 5-6. Une card qui tient des réglages en PLUSIEURS valeurs (`Param.
# several`) ne joue pas les étapes qui varient : elle joue l'amont commun, dérive ses variations (une
# card par combinaison, `derived_cards.derive_variations`), leur PRÊTE ses sorties d'amont
# (`AppPipeline.lend_outputs`), les lance d'un geste du lot (AUTO : les cards d'un même modèle à la
# suite), puis CÈDE comme une card de lot (`yield_card`) — sans worker tenu. L'issue de la dernière
# variation la réveille (`card_issue` → `_wake_source`), le même message de re-livraison : elle
# reprend SON plan. Aucun état gardé hors de la mémoire de son lancement (`VARIATIONS`).

#: Ce que la mémoire du lancement d'une source garde de ses variations lancées : `{pk: tâche}`.
VARIATIONS = 'batch_variations'


def variation_steps(pipeline, item) -> set:
    """Les étapes que les VARIATIONS de `item` jouent à sa place : celles que la règle du lot fait
    varier (`varies_because`) quand les réglages que `item` tient en plusieurs valeurs diffèrent —
    le modèle de la card compris, quand c'est son sélecteur. Vide pour une card dont chaque réglage n'a
    qu'une valeur.

    La FUSION ferme ce qui varie (`ROUTE §10.6` 4.5, palier 4 du 2026-12-21) : un process qui fusionne
    les variations (`ProcessSpec.fuses_variations`) et son aval (`AppPipeline.from_fusion`) sont joués
    par la source, sur sa meilleure version — jamais par ses variations, même quand ils dépendent d'un
    process qui varie.

    Une étape qu'une autre IMPOSE quand elle est activée (`ProcessSpec.required_by_steps` : le
    débruitage impose le nivellement) varie avec l'interrupteur de celle-ci (2026-12-26, « avec ET
    sans » un prétraitement) : elle n'a lieu que dans les variations où l'étape qui l'impose est
    activée — sauf quand son propre interrupteur l'active déjà partout. Jouée par la source, sa
    sortie serait prêtée aux variations « sans ». Son aval varie avec elle."""
    from wama.common.utils.derived_cards import several_settings
    from wama.common.utils.detail_registry import DetailRegistry
    held = set(several_settings(item))
    if not held:
        return set()
    because = varies_because(pipeline, held, DetailRegistry.engine_field(pipeline.app) in held)
    varied = {key for key, why in because.items() if why}
    for spec in pipeline.ordered():
        if spec.key in varied:
            continue
        imposed_in_part = (any(pipeline.spec(key).toggle in held for key in spec.required_by_steps)
                           and not pipeline.enabled(spec, item))
        if imposed_in_part or any(up in varied for up in spec.depends_on):
            varied.add(spec.key)
    return varied - pipeline.from_fusion()


def await_variations(item, app_id: str, pipeline, launch: str) -> str:
    """La source `item` a joué son amont commun : ses VARIATIONS jouent le reste. À son premier appel
    dans ce lancement, les dérive, leur prête les sorties d'amont à jour, lance les ACTIVES au nom du
    propriétaire (`start_one_item`, geste AUTO : l'ordonnanceur groupe les cards d'un même modèle) et
    les retient dans la mémoire du lancement (`VARIATIONS`). Rend le message de l'attente tant qu'une
    variation retenue, toujours active, est en cours ; '' quand il n'y a rien (ou plus rien) à attendre.
    Une variation qui n'a pas pu partir est dite sur la source et n'est pas attendue."""
    from wama.common.services.card_activity import active_only
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.task_skeleton import change_launch, launch_facts
    aside = variation_steps(pipeline, item)
    if not aside or not launch:
        return ''
    sent = dict(launch_facts(app_id, item.pk, launch).get(VARIATIONS) or {})
    if not sent:
        sent = _launch_variations(item, app_id, pipeline, aside)
        if not sent:
            return ''
        change_launch(app_id, item.pk, launch, lambda kept: kept.setdefault(VARIATIONS, sent))
    cards = active_only(list(type(item).objects.filter(pk__in=[int(pk) for pk in sent])))
    left = [card for card in cards if card.status in OPEN_STATES]
    if not left:
        return ''
    return (f"{WAITING_PREFIX} de ses variations : {len(cards) - len(left)} sur {len(cards)} "
            f"terminée(s)")


def _already_rendered(pipeline, item, cards) -> list:
    """Les `cards` que la PREMIÈRE fusion de la source `item` prend telles quelles : réussies, plus rien à jouer, leurs sorties
    là. Un ancien lot devenu source et variations (`lot_alignment`, 2026-12-31) aurait sinon retranscrit ce qu'il avait déjà
    rendu : « tous à jour → tous » (`steps_to_run`). Une fois la fusion rendue, relancer la source redemande tout."""
    from wama.common.services import process_runs
    fused = pipeline.from_fusion()
    if not fused or any(row.status in process_runs.RENDERED_STATES
                        for key, row in pipeline.rows(item).items() if key in fused):
        return []
    return [card for card in cards if card.status == 'SUCCESS' and not pipeline.steps_to_run(card, resuming=True)
            and not any(process_runs.output_lost(row) for row in pipeline.up_to_date(card).values())]


def _launch_variations(item, app_id: str, pipeline, aside) -> dict:
    """Dérive, prête et lance les variations actives de la source `item` — `{pk: tâche}` de celles
    qui sont parties (ou déjà en cours). Le lancement d'une variation ne rejoue que ce qui n'est plus à jour, tout quand
    tout l'est, comme tout ▶ — sauf à la première fusion (`_already_rendered`)."""
    from wama.common.services.card_activity import active_only
    from wama.common.utils.derived_cards import derive_variations
    from wama.common.utils.item_views import declaration_for, start_one_item
    user = getattr(item, 'user', None)
    declared = declaration_for(type(item))
    cards = active_only(derive_variations(item, user=user))
    rendered = {card.pk for card in _already_rendered(pipeline, item, cards)}
    cards = [card for card in cards if card.pk not in rendered]
    if not cards or user is None or declared is None:
        return {}
    # L'amont COMMUN seul : ni ce que les variations jouent, ni la fusion et son aval — une ligne de
    # la meilleure version encore à jour (un lancement d'avant) prêtée à une variation y écrirait ses
    # champs de sortie (l'Anonymizer : son `detections_file` pointé sur l'union, 2026-12-21).
    beyond = aside | pipeline.from_fusion()
    common = [key for key in pipeline.up_to_date(item) if key not in beyond]
    chosen = gesture(AUTO, user)
    sent = {}
    try:
        for card in cards:
            pipeline.lend_outputs(item, card, common)
            _card, task, denied = start_one_item(declared, card.pk, user=user, batch_mode=chosen)
            if denied is None:
                sent[str(card.pk)] = getattr(task, 'id', '') or ''
            elif denied[0] == 409:              # déjà en cours : lancée par ailleurs, attendue
                sent[str(card.pk)] = getattr(card, 'task_id', '') or ''
            else:
                _tell_requester(user, app_id, card, f"Variation non lancée ({denied[1]}).")
    finally:
        gesture_sent(chosen)
    return sent


def _wake_source(item, app_id: str) -> int:
    """L'issue de la variation `item` : sa SOURCE, qui a cédé en attendant ses variations, repart
    quand plus aucune variation retenue et active n'est en cours (`await_variations`) — le message de
    re-livraison gardé par `yield_card`, envoyé une fois (`_send_wake`). Rend 1 si elle repart."""
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.utils.derived_cards import VARIATION, role_kind
    from wama.common.utils.task_skeleton import open_launch, prolong_launch
    if role_kind(getattr(item, 'derived_role', '')) != VARIATION:
        return 0
    source = type(item).objects.filter(pk=getattr(item, 'derived_from_id', None)).first()
    if source is None:
        return 0
    launch, facts = open_launch(app_id, source.pk)
    if not launch or VARIATIONS not in facts:
        return 0
    prolong_launch(app_id, source.pk)
    wake = facts.get(YIELDED)
    pipeline = pipeline_of(source)
    if (not wake or source.status != JOB_AWAITING_RESOURCES or pipeline is None
            or await_variations(source, app_id, pipeline, launch)):
        return 0
    return _send_wake(app_id, source, launch, wake)


def variations_of(source, *, active: bool = True, light: bool = False) -> list:
    """Les VARIATIONS ACTIVES de `source` (rôle `variation:`, `derived_cards.role_kind`), dans
    l'ordre de leur naissance — l'activation est celle du lot de la famille (`card_activity`) : une
    variation désactivée n'est plus membre de la fusion. [] pour une card sans variation. `active=False` :
    toutes, désactivées comprises. Celles d'un lot copié (⧉) en sont : `derived_cards.copy_role`. `light=True` :
    sans leurs champs lourds (`batch_common.without_heavy_fields`), pour ce que la FILE en dit."""
    from wama.common.services.card_activity import active_only
    from wama.common.utils.batch_common import without_heavy_fields
    from wama.common.utils.derived_cards import VARIATION, role_kind
    if not hasattr(type(source), 'derived_from') or getattr(source, 'pk', None) is None:
        return []
    born = type(source).objects.filter(derived_from=source).order_by('pk')
    cards = [card for card in (without_heavy_fields(born) if light else born)
             if role_kind(card.derived_role) == VARIATION]
    for card in cards:
        card.derived_from = source                       # déjà lue : chacune la relirait
    return active_only(cards) if active else cards


def fusion_members(source, surface: str) -> dict:
    """Ce que la FUSION de `source` lit (`WAMA_QUALITE §10.12.1` points 6-7, palier 4) : ses variations
    actives RÉUSSIES, la moins isolée d'abord (`result_evaluation.batch_agreement`, M6 — la médiane de
    ses désaccords deux à deux), moins celles qui divergent trop (`wama_data.functions.fusion.versions.
    set_aside` : au-delà de 2 écarts-types, mesuré). Écarter n'est pas désactiver : l'écartée reste
    active et lisible, son texte reste une alternative. Une variation dont le résultat vient d'un fichier REMPLACÉ
    depuis (elle n'a pas pu repartir) n'en rend aucun : elle manque. Rend `{'kept': [cards], 'set_aside': [cards],
    'isolation': {pk: isolement}, 'missing': [cards actives sans résultat]}`."""
    from wama.common.services.result_evaluation import batch_agreement
    from wama.common.services.revisions import results_of_another_file
    from wama_data.functions.fusion.versions import set_aside
    active = variations_of(source)
    done = [card for card in active if card.status == 'SUCCESS']
    former = results_of_another_file(surface, done)
    done = [card for card in done if card.pk not in former]
    agreement = batch_agreement(surface, done) or {}
    isolation = {engine['pk']: engine['isolation'] for group in agreement.get('groups') or ()
                 for engine in group['engines']}
    aside = set_aside(isolation)
    kept = sorted((card for card in done if card.pk not in aside),
                  key=lambda card: (isolation.get(card.pk) is None, isolation.get(card.pk) or 0,
                                    card.pk))
    return {'kept': kept, 'set_aside': [card for card in done if card.pk in aside],
            'isolation': isolation, 'missing': [card for card in active if card not in done]}


def stop_variations(source, **stop) -> int:
    """La source arrêtée arrête ses VARIATIONS en cours (`WAMA_QUALITE §10.12.1` point 6) — par le même
    geste (`process_control.stop_instance`, ses arguments `stop`). Rend le nombre de variations
    arrêtées ; une source supprimée laisse les siennes, orphelines et lisibles (`SET_NULL`)."""
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.derived_cards import VARIATION, role_kind
    from wama.common.utils.process_control import stop_instance
    if not hasattr(type(source), 'derived_from'):
        return 0
    stopped = 0
    for card in type(source).objects.filter(derived_from=source, status__in=OPEN_STATES):
        if role_kind(card.derived_role) == VARIATION:
            stop_instance(card, **stop)
            stopped += 1
    return stopped


# ── LE LOT RÉPÉTÉ : le passage, unité du lot (marche 5, 2026-12-14) ───────────────────────────────

#: Le passage d'une répétition (`{id, number, total, user, keep, mode}`), retenu dans la mémoire du
#: lancement (`retain_gesture`) ; à la réussite, il entre dans le fait `produit` du journal
#: (`RunOutcome.detail`, clé `pass`) auquel la révision du passage se rattache, avec le lancement qui
#: l'a joué (`launch`) : c'est le COMPTE durable de la répétition (`_counted_passes`).
PASS = 'batch_pass'
#: Ce qu'un passage retient de son geste ; `launch` dit en plus quel lancement l'a joué.
_PASS_KEYS = ('id', 'number', 'total', 'user', 'keep', 'mode')
#: Un passage suivant se lance UNE fois (`cache.add`) : deux cards qui finissent ensemble n'envoient pas
#: deux gestes.
_NEXT_CLAIM_S = 300


def repetition(passes: int, user, mode: str, keep: bool):
    """Le PREMIER passage d'une répétition que lance un geste (`passes` passages), ou None pour un seul :
    un id PARTAGÉ par toutes les cards du geste — le passage suivant les attend toutes —, le compte qui
    l'a demandée, le mode du lot et le choix de garder chaque passage comme version (`keep`)."""
    import uuid
    if passes <= 1:
        return None
    return {'id': uuid.uuid4().hex, 'number': 1, 'total': passes,
            'user': getattr(user, 'pk', None), 'keep': bool(keep), 'mode': mode}


def launch_pass(app_id: str, item, launch: str = '') -> dict:
    """Le passage que joue le lancement de `item` : la note que ce lancement a posée
    (`process_control.pass_note`), sinon la mémoire du lancement `launch` — qui survit à la note.
    `{}` hors d'une répétition."""
    from wama.common.utils.process_control import pass_note
    note = pass_note(item)
    if note or not launch:
        return note
    from wama.common.utils.task_skeleton import launch_facts as facts_of
    return dict(facts_of(app_id, item.pk, launch).get(PASS) or {})


def pass_detail(app_id: str, item, launch: str) -> dict:
    """Ce que le fait `produit` d'une réussite garde de son passage (`{'pass': {…, 'launch'}}`), {} hors
    d'une répétition — appelé par le squelette au moment d'écrire ce fait."""
    played = launch_pass(app_id, item, launch)
    if not played:
        return {}
    return {'pass': {**{key: played.get(key) for key in _PASS_KEYS}, 'launch': launch}}


def _counted_passes(app_id: str, cards) -> dict:
    """`{pk: passage}` — le COMPTE durable : le passage que la DERNIÈRE révision de chaque card a gardé
    dans son fait `produit`, quand il nomme le lancement que la card porte encore (`task_id`). Une
    relance (une autre tâche), une version reprise (une révision de plus) ou l'arrêt d'une card entre
    deux passages (`process_control.end_passes`, qui lui retire sa tâche) la sortent du compte ; un
    passage de plus de trois jours aussi (`_PASSES_TTL_S`, la vie de la note d'un passage) — une
    répétition dont on n'a plus de nouvelles ne reprend pas au premier geste venu. Une lecture pour
    toutes les cards."""
    held = {card.pk: card for card in cards if getattr(card, 'task_id', '')}
    return {pk: played for pk, played in _last_passes(app_id, list(held.values())).items()
            if played.get('launch') == held[pk].task_id}


def _last_passes(app_id: str, cards) -> dict:
    """`{pk: passage}` — le passage que la DERNIÈRE révision de chaque card a gardé dans son fait
    `produit`, de moins de trois jours, que la card porte encore ou non le lancement qui l'a joué :
    `_counted_passes` n'en compte que celles qui le portent ; les autres ont QUITTÉ leur répétition
    (`lot_progress` le dit). Une lecture pour toutes les cards."""
    from datetime import timedelta

    from django.utils import timezone

    from wama.common.services.revisions import current_revisions
    from wama.common.utils.process_control import _PASSES_TTL_S
    if not cards:
        return {}
    since = timezone.now() - timedelta(seconds=_PASSES_TTL_S)
    found = {}
    for revision in current_revisions(app_id, list(cards), only=('created_at', 'outcome__detail')):
        played = ((revision.outcome.detail or {}).get('pass') if revision.outcome_id else None) or {}
        if played.get('id') and revision.created_at >= since:
            found[revision.object_id] = played
    return found


def waiting_pass(item, app_id: str) -> dict:
    """Le passage qu'une card RÉUSSIE a fini dans une répétition qui n'est pas finie — ce qui la montre
    « en cours » entre deux passages. `{}` hors d'une répétition, après son dernier passage, ou quand plus
    rien n'avance dans son lot (aucune card ouverte, aucune note pas encore réglée : un worker tué entre
    une réussite et l'appel de l'ordonnanceur) — la page de la file (`resume_repetitions`) ou la
    prochaine issue du lot recalcule et reprend."""
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.process_control import pass_notes
    played = _counted_passes(app_id, [item]).get(item.pk) or {}
    if not played or played['number'] >= played['total']:
        return {}
    cards = lot_cards(item)
    # Une note RÉGLÉE (`settled`) ne dit plus rien en vol : c'est celle d'une card qui attend, elle aussi.
    if (any(card.status in OPEN_STATES for card in cards)
            or any(not note.get('settled') for note in pass_notes(cards).values())):
        return {key: played.get(key) for key in _PASS_KEYS}
    return {}


def _keep_pass(app_id: str, item, played: dict) -> None:
    """Le passage se garde comme VERSION quand le geste l'a demandé (`keep`, case cochée par défaut) et
    que la card garde ses versions (`revisions.versions_on` : désactivées entre deux passages, plus aucun
    ne se garde). Un refus (rien à garder) se dit au journal. Ne lève jamais : la card a réussi."""
    if not played.get('keep'):
        return
    from django.contrib.auth import get_user_model

    from wama.common.services import revisions
    try:
        if revisions.versions_on(app_id, item):
            revisions.keep_version(app_id, item, user=get_user_model().objects.filter(
                pk=played.get('user')).first())
    except ValueError as reason:
        logger.info("passage %s de %s #%s non gardé en version : %s",
                    played.get('number'), app_id, item.pk, reason)
    except Exception:
        logger.exception("passage de %s #%s non gardé en version", app_id, item.pk)


def _in_flight(app_id: str, cards) -> set:
    """Les répétitions qu'une card joue ENCORE : ouverte (sa note, ou la mémoire de son lancement), ou
    réussie sans que l'ordonnanceur ait encore pris son issue — sa note n'est pas `settled`
    (`process_control.settle_pass`). Deux cards qui finissent ensemble : la première ne relance pas la
    seconde avant que celle-ci ait gardé sa version ; la dernière des deux à passer relance."""
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.process_control import pass_notes
    notes = pass_notes(cards)
    busy = set()
    for card in cards:
        note = notes.get(card.pk) or {}
        if card.status in OPEN_STATES:
            played = note or launch_pass(app_id, card, getattr(card, 'task_id', '') or '')
        elif note and not note.get('settled'):
            played = note
        else:
            continue
        if played.get('id'):
            busy.add(played['id'])
    return busy


def _next_pass(app_id: str, members, own=None) -> dict:
    """Lance le passage suivant pour les cards `members` (`[(card, passage)]`, une répétition, dans
    l'ordre du lot) — d'UN geste, celui de qui l'a demandée, dans son mode (AUTO se retranche sur ce
    passage) ; réclamé une fois. Rend `{pk: ce qu'il faut dire}`. Une card qui ne part pas (envoi
    refusé, compte disparu) quitte la répétition, en le disant — sur elle, et dans la console de qui a
    demandé la répétition (la console est par compte, pas par card ; `own`, la card de l'issue, le dit
    déjà par le squelette). Une erreur imprévue rend la
    réclamation : la prochaine issue du lot retente."""
    from django.contrib.auth import get_user_model
    from django.core.cache import cache

    from wama.common.utils.item_views import declaration_for, start_one_item
    from wama.common.utils.process_control import end_passes
    first = members[0][1]
    claim = f"wama:batch_pass:{app_id}:{first['id']}:{min(p['number'] for _c, p in members)}"
    if not cache.add(claim, 1, _NEXT_CLAIM_S):
        return {}
    user = get_user_model().objects.filter(pk=first.get('user')).first()
    declared = declaration_for(type(members[0][0]))
    chosen = gesture(first.get('mode') or SEQUENTIAL, user) if user is not None else None
    from wama.common.services.card_activity import inactive_ids
    off = inactive_ids([card for card, _played in members])
    told = {}
    try:
        for card, played in members:
            following = {**{key: played.get(key) for key in _PASS_KEYS},
                         'number': played['number'] + 1}
            denied = (404, 'compte ou application introuvable')
            if str(card.pk) in off:
                # Désactivée pendant la répétition : elle la quitte, comme une card que « Tout
                # lancer » saute (revérification du 2026-12-20) — ce n'est pas une erreur.
                end_passes(card)
                told[card.pk] = (f"Card désactivée : passage {following['number']} sur "
                                 f"{following['total']} non lancé, la répétition s'arrête pour elle.")
                continue
            if user is not None and declared is not None:
                _item, _task, denied = start_one_item(declared, card.pk, user=user,
                                                      passes=following, batch_mode=chosen)
            if denied is None:
                told[card.pk] = f"Passage {following['number']} sur {following['total']} lancé."
            elif denied[0] != 409:           # 409 : déjà en cours — lancé par ailleurs
                end_passes(card)
                told[card.pk] = (f"Erreur : passage {following['number']} sur {following['total']} "
                                 f"non envoyé ({denied[1]}) — relancer la card.")
                if card.pk != own:
                    _tell_requester(user, app_id, card, told[card.pk])
    except Exception:
        cache.delete(claim)
        raise
    finally:
        gesture_sent(chosen)
    return told


def _tell_requester(user, app_id: str, card, message: str, level: str = 'error') -> None:
    """Une ligne dans la console de qui a demandé la répétition (ou du propriétaire du lot, la reprise
    des échecs — `retake_failures`), qui nomme la card — à l'adresse de la card
    (`console_utils.line_address` : son app et son domaine). Ne lève jamais."""
    if user is None:
        return
    try:
        from wama.common.utils.batch_views import element_label
        from wama.common.utils.console_utils import line_address, push_console_line
        app, domain = line_address(app_id, card)
        push_console_line(user.pk, f"« {element_label(card) or f'#{card.pk}'} » : {message}",
                          level=level, app=app, domain=domain)
    except Exception:
        logger.debug("console du lot répété indisponible", exc_info=True)


def repetition_issue(item, app_id: str, outcome: str) -> str:
    """Le LOT RÉPÉTÉ à l'issue d'une card (`card_issue` : réussite ou fin) — le passage est une unité DU
    LOT (`ROUTE §10.6` 4.5, marche 5) : une card qui finit le passage n ne relance pas seule le n+1 (un
    Whisper se rechargerait entre deux cycles du modèle de langage des autres cards). Sur une réussite,
    le passage se garde d'abord comme VERSION (`_keep_pass`). Puis chaque répétition du lot dont plus
    aucune card n'est OUVERTE lance le passage suivant de toutes ses cards réussies (`_next_pass`) : avec
    un GPU, le n+1 attend que toutes les cards actives aient fini le n ; une card en échec ou arrêtée
    quitte la répétition, les autres continuent. Rend ce qu'il faut dire sur `item` : '' quand rien ne
    suit pour elle (dernier passage, hors répétition, fin) — le squelette la finit alors."""
    from wama.common.models import JOB_SUCCESS
    fresh = type(item).objects.filter(pk=item.pk).first()
    if fresh is None:
        return ''
    cards = [fresh if card.pk == fresh.pk else card for card in lot_cards(fresh)]
    counted = _counted_passes(app_id, [card for card in cards if card.status == JOB_SUCCESS])
    own = None
    if outcome == 'success' and fresh.status == JOB_SUCCESS:
        own = counted.get(fresh.pk)
        if own is None:
            # Sa révision n'a pas gardé le compte (écriture best-effort) : la note de son passage le dit.
            played = launch_pass(app_id, fresh, fresh.task_id)
            if played:
                own = counted[fresh.pk] = {**played, 'launch': fresh.task_id}
        if own:
            _keep_pass(app_id, fresh, own)
            # Pris en compte, version gardée : les autres cards du lot peuvent désormais la relancer.
            from wama.common.utils.process_control import settle_pass
            settle_pass(fresh)
    groups = {}
    for card in cards:
        played = counted.get(card.pk)
        if card.status == JOB_SUCCESS and played and played['number'] < played['total']:
            groups.setdefault(played['id'], []).append((card, played))
    busy = _in_flight(app_id, cards) if groups else set()
    told = {}
    for current, members in groups.items():
        if current not in busy:
            # Le passage le plus en retard part d'abord : une card en avance attend les autres.
            low = min(played['number'] for _card, played in members)
            told.update(_next_pass(app_id, [m for m in members if m[1]['number'] == low], own=fresh.pk))
    if not own:
        return ''
    if own['number'] >= own['total']:
        from wama.common.utils.process_control import end_passes
        end_passes(fresh, durable=False)        # le dernier passage : la card finit
        return ''
    return told.get(fresh.pk) or (
        f"Passage {own['number']} sur {own['total']} terminé — le suivant partira quand toutes les "
        f"cards du lot auront fini celui-ci.")


def resume_repetitions(work_model, user=None) -> int:
    """REPREND les répétitions restées sans issue — ce que la page de la file fait à son chargement, à côté
    de la réconciliation des cards orphelines (`process_control.reconcile_queue_of`). Le passage suivant
    part à l'issue d'une card ; quand aucune n'arrive (le worker de la dernière tué entre sa réussite et
    l'appel de l'ordonnanceur), les cards restent réussies au passage n < N. Les cards réussies de `user`
    dont la dernière révision compte un tel passage (`_counted_passes`), une par répétition, rejouent
    l'issue de leur lot (`repetition_issue`) : rien ne part tant qu'une card est en vol, et la réclamation
    de `_next_pass` dédoublonne. Une lecture du journal des faits (les passages des trois derniers jours,
    index `app`/`signal`), au plus une fois par minute et par compte. Rend le nombre de répétitions
    examinées. Ne lève jamais : une page ne tombe pas pour une reprise."""
    from datetime import timedelta

    from django.core.cache import cache
    from django.utils import timezone

    from wama.common.models import JOB_SUCCESS, RunOutcome
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.process_control import _PASSES_TTL_S
    try:
        fields = {f.name for f in work_model._meta.concrete_fields}
        if 'task_id' not in fields or 'status' not in fields:
            return 0
        from wama.common.utils.app_modes import surface_app
        app_id = DetailRegistry.surface_or_label(work_model)
        owner = getattr(user, 'pk', None)
        if not cache.add(f'wama:batch_resume:{work_model._meta.label_lower}:{owner}', 1, _RESUME_EVERY_S):
            return 0
        facts = RunOutcome.objects.filter(
            app=surface_app(app_id), signal='produit', object_type=work_model.__name__,
            occurred_at__gte=timezone.now() - timedelta(seconds=_PASSES_TTL_S), detail__has_key='pass')
        if owner is not None:
            facts = facts.filter(user_id=owner)
        marked = set(facts.values_list('object_id', flat=True))
        if not marked:
            return 0
        owned = {'user_id': owner} if owner is not None and 'user' in fields else {}
        cards = list(work_model.objects.filter(pk__in=marked, status=JOB_SUCCESS, **owned)
                     .exclude(task_id='').only('pk', 'status', 'task_id'))
        played = _counted_passes(app_id, cards)
        seen = set()
        for card in cards:
            current = played.get(card.pk)
            if not current or current['number'] >= current['total'] or current['id'] in seen:
                continue
            seen.add(current['id'])
            repetition_issue(card, app_id, 'ended')
        return len(seen)
    except Exception:
        logger.exception("reprise des répétitions de %s", work_model.__name__)
        return 0


#: Au plus une reprise par minute et par compte : la page de la file se recharge souvent.
_RESUME_EVERY_S = 60


# ── CE QUE LE LOT DIT de son avancement (marche 6, 2026-12-24) ────────────────────────────────

#: Ce que l'utilisateur lit pour chaque mode — le menu du ▶ du lot et son état disent les mêmes mots.
MODE_LABELS = {AUTO: 'Automatique', SEQUENTIAL: 'Card après card', OPTIMIZED: 'Modèle après modèle'}
#: Ce que chaque mode FAIT, dit à qui hésite (l'infobulle de son entrée de menu).
MODE_HINTS = {
    AUTO: "WAMA choisit : modèle après modèle quand le temps gagné en vaut la peine, sinon card "
          "après card.",
    SEQUENTIAL: "Chaque card est traitée de bout en bout, l'une après l'autre.",
    OPTIMIZED: "Chaque modèle traite toutes les cards qui l'emploient avant de céder la place : "
               "moins de chargements de modèles.",
}


def mode_choices() -> list:
    """Les modes qu'offre le ▶ d'un lot, dans l'ordre du menu : `[{value, label, hint, default}]` —
    `default` : celui que joue le ▶ quand rien n'est choisi (`mode_asked('')`)."""
    return [{'value': mode, 'label': MODE_LABELS[mode], 'hint': MODE_HINTS[mode],
             'default': mode == mode_asked('')} for mode in MODES]


def card_mode(app_id: str, card, facts: dict = None) -> str:
    """Le mode que joue le lancement OUVERT de `card` : celui que sa mémoire de lancement a retenu,
    sinon celui du geste noté pour sa tâche (elle attend encore sa première livraison), sinon
    séquentiel — un lancement sans geste de lot joue card après card."""
    from django.core.cache import cache
    facts = launch_facts(app_id, card) if facts is None else facts
    return (facts.get(MODE) or (cache.get(_note_key(type(card), card.pk)) or {}).get('mode')
            or SEQUENTIAL)


def _plural(count: int, one: str, many: str) -> str:
    return f"{count} {one if count == 1 else many}"


def _order_told(mode: str, decision: dict) -> str:
    """La phrase du MODE du lot : ce qu'AUTO a décidé et pourquoi (son estimation, ses seuils), ou
    le mode choisi au lancement."""
    from wama.common.utils.durations import format_elapsed
    label = MODE_LABELS[mode].lower()
    if mode == AUTO:
        return "Ordre automatique : il se décide au premier changement d'étape."
    if not decision:
        return f"Ordre « {label} »."
    if decision.get('mode') != mode:
        # AUTO avait tranché autrement : la bascule (`set_mode`) est passée par là.
        return f"Ordre « {label} », choisi à la main."
    gain_s = float(decision.get('gain_s') or 0)
    share = round(float(decision.get('gain_share') or 0) * 100)
    if mode == OPTIMIZED:
        return (f"Ordre « {label} », choisi automatiquement : environ {format_elapsed(gain_s)} "
                f"de moins ({share} % du lot).")
    if gain_s <= 0:
        return f"Ordre « {label} » : regrouper les modèles ne ferait rien gagner."
    return (f"Ordre « {label} » : le gain estimé ({format_elapsed(gain_s)}, {share} % du lot) "
            f"reste sous le seuil ({int(decision.get('share_pct') or 0)} % et "
            f"{int(decision.get('minutes') or 0)} min).")


def _round_told(rounds) -> str:
    """La phrase du CYCLE DE LOT en cours : son modèle, ses cards, et ce qui reste après lui. Les
    cycles déjà joués ne se comptent pas — l'ordonnanceur ne garde rien, il recalcule ce qui reste."""
    from wama.common.app_about import short_name
    current = rounds[0]
    name = short_name(str(current.model)) if current.model else 'des étapes sans modèle connu'
    left = len(rounds) - 1
    after = f" ; encore {_plural(left, 'cycle', 'cycles')} ensuite" if left else ' ; le dernier'
    return f"Cycle en cours : {name}, {_plural(len(current.cards()), 'card', 'cards')}{after}."


def _passes_told(app_id: str, cards, facts: dict) -> list:
    """Les phrases de la RÉPÉTITION du lot : « Passage 2 sur 3 : 4 cards sur 6 l'ont fini », et les
    cards réussies qui l'ont QUITTÉE avant la fin (arrêtées entre deux passages, désactivées, ou
    dont le passage suivant n'a pas pu être envoyé) — elles ne repartiront pas seules."""
    from wama.common.models import JOB_SUCCESS
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.process_control import pass_notes
    notes = pass_notes(cards)
    last = _last_passes(app_id, [card for card in cards if card.status == JOB_SUCCESS])
    playing, finished, gone = {}, {}, []
    for card in cards:
        note = notes.get(card.pk) or {}
        if card.status in OPEN_STATES:
            played = note or (facts.get(card.pk) or {}).get(PASS) or {}
            if played.get('id'):
                playing[card.pk] = played
        elif card.status == JOB_SUCCESS:
            played = last.get(card.pk) or {}
            if not played:
                continue
            kept = played.get('launch') == (getattr(card, 'task_id', '') or '')
            if kept or (note and not note.get('settled')):
                finished[card.pk] = played
            elif played['number'] < played['total']:
                gone.append(played)
    told = []
    current = next(iter(playing.values()), None) or next(
        (played for played in finished.values() if played['number'] < played['total']), None)
    if current:
        members = [played for played in (*playing.values(), *finished.values())
                   if played.get('id') == current['id']]
        number = min((played['number'] for played in playing.values()
                      if played.get('id') == current['id']),
                     default=min(played['number'] for played in members))
        done = sum(1 for played in finished.values()
                   if played.get('id') == current['id'] and played['number'] >= number)
        told.append({'level': 'info', 'text': (
            f"Passage {number} sur {current['total']} : "
            f"{_plural(done, 'card', 'cards')} sur {len(members)} "
            f"{'l’a' if done == 1 else 'l’ont'} fini.")})
    if gone:
        where = sorted({(played['number'], played['total']) for played in gone})
        at = ', '.join(f"{number} sur {total}" for number, total in where)
        told.append({'level': 'warning', 'text': (
            f"{_plural(len(gone), 'card a quitté', 'cards ont quitté')} la répétition au passage "
            f"{at} : {'la' if len(gone) == 1 else 'les'} relancer pour la reprendre.")})
    return told


def lot_progress(item, app_id: str) -> dict:
    """CE QUE LE LOT DIT de son avancement — pour la card mère, le volet et l'assistant (`ROUTE
    §10.6` 4.5, marche 6). RECALCULÉ à chaque lecture depuis ce qui est déjà porté (l'état des
    cards, la mémoire de leur lancement, la note de leur passage, leur dernière révision) : rien
    n'est gardé, et rien n'est tiré (`lot_state(draw=False)`) — lire l'état d'un lot ne change rien
    à ce qu'il joue.

    Rend `{'mode', 'decision', 'open', 'lines': [{'level', 'text'}, …], 'switch'}` :
    - `mode` : celui que jouent ses cards ouvertes (le plus contraignant : optimisé, sinon AUTO pas
      encore tranché, sinon séquentiel) ; '' quand aucune n'est ouverte ;
    - `decision` : ce qu'AUTO a décidé (`auto_decision`), {} pour un mode choisi au lancement ;
    - `lines` : ce qu'il faut DIRE, dans l'ordre — le mode et son pourquoi, le cycle de lot en
      cours, les cards qui attendent, le passage de la répétition, les cards qui l'ont quittée ;
    - `switch` : le mode vers lequel la BASCULE est offerte (`set_mode`) et son libellé, {} quand
      il n'y a rien à réordonner (moins de deux cards ouvertes, AUTO pas encore tranché)."""
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.services.process_runs import OPEN_STATES
    cards = lot_cards(item)
    opened = [card for card in cards if card.status in OPEN_STATES]
    facts = {card.pk: launch_facts(app_id, card) for card in opened}
    modes = {card_mode(app_id, card, facts[card.pk]) for card in opened}
    mode = next((known for known in (OPTIMIZED, AUTO, SEQUENTIAL) if known in modes), '')
    decision = next((dict(kept[DECISION]) for kept in facts.values() if kept.get(DECISION)), {})
    if mode == AUTO and decision:
        # AUTO est tranché pour le geste ; les cards qui n'ont pas encore atteint une frontière
        # d'étapes le retiendront à la leur (`decide_auto`).
        mode = decision.get('mode') or mode
    lines = []
    if opened:
        lines.append({'level': 'info', 'text': _order_told(mode, decision)})
    if mode == OPTIMIZED:
        left, loaded = lot_state(item, app_id, draw=False)
        rounds = optimized(left, loaded)
        if rounds:
            lines.append({'level': 'info', 'text': _round_told(rounds)})
    waiting = [card for card in opened if card.status == JOB_AWAITING_RESOURCES]
    yielded = sum(1 for card in waiting if YIELDED in facts[card.pk])
    if yielded:
        lines.append({'level': 'info', 'text': (
            f"{_plural(yielded, 'card attend', 'cards attendent')} "
            f"{'son' if yielded == 1 else 'leur'} cycle.")})
    if len(waiting) > yielded:
        other = len(waiting) - yielded
        lines.append({'level': 'info', 'text': (
            f"{_plural(other, 'card attend', 'cards attendent')} une ressource (un modèle à "
            f"installer, un service, ou de la place sur la carte graphique).")})
    lines.extend(_passes_told(app_id, cards, facts))
    switch = {}
    if len(opened) >= 2 and mode in (SEQUENTIAL, OPTIMIZED):
        other = SEQUENTIAL if mode == OPTIMIZED else OPTIMIZED
        switch = {'mode': other, 'label': (
            'Revenir à « card après card »' if other == SEQUENTIAL
            else 'Passer à « modèle après modèle »')}
    return {'mode': mode, 'decision': decision, 'open': len(opened), 'lines': lines,
            'switch': switch}
