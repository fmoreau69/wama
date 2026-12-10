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

CE QUE LE PLAN NE FAIT PAS. Il ne lance rien : il DIT. L'exécution enchaînera le ▶ d'une ligne de
« Étapes du lot » (`process_views.start_on_batch`, `only=` : l'étape et ses seuls amonts périmés),
et le gouverneur reste l'arbitre de la place en VRAM. Un process commun est marqué tel ; il ne se
joue une seule fois, sur la source, que quand la card source porte le lot (`ROUTE §10.7`,
imbrication) — d'ici là, sur chaque card, à son étage.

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
