"""
Le RÉGLAGE MESURÉ d'un moteur — la valeur d'un réglage que l'auteur d'un modèle ne publie pas, que
rien ne permet de déduire, et dont la qualité dépend : la durée des passages d'un audio, la première.

Demande de Fabien (2026-12-31) : *« trouver un mécanisme universel et uniforme pour le déterminer
automatiquement, sans avoir à le faire à la main […] Peut-on trouver une solution qui éviterait de faire
ces mesures et sinon, le prévoit-on systématiquement pour chaque modèles sur des échantillons raisonnables
et représentatifs »*. Le palier 1 de `WAMA_QUALITE §4.2` (« une variante de paramètre numérique peut
s'auto-ajuster dans des bornes déclarées, sur A/B objectif répété, avec journal »).

Ce qui se DÉDUIT ne se mesure pas : le réglage le dit (`Tuning.declared` rend None). Le reste se mesure une
fois par modèle, comme une entrée de plus dans les mesures (`catalog/measures._tuning_sets`) : à
l'installation, la nuit pour les modèles déjà là, au bouton « Mesurer… » ; en file `gpu`, derrière les
personnes, repris là où il s'est arrêté.

Les ESSAIS sont peu nombreux par construction (`next_trial`) : on part de la valeur DÉCLARÉE par le backend
et on n'avance d'un cran que tant que l'erreur baisse ; un essai qui perd sur chacun de ses premiers extraits
s'arrête là (`hopeless`). La DÉCISION est celle du tirage (`internal_quality` : intervalle apparié à 95 %) :
la valeur en place ne change que pour une autre SÛREMENT meilleure (`retained`).

Le relevé vit sur la ligne du modèle (`extra_info['tuning'][<réglage>]`, collant à la synchro), avec tous
ses essais : c'est son journal. Il cesse de valoir dès que le backend déclare autre chose ou que le banc
change (`_current`). Une app déclare son réglage (`register_tuning`) ; rien ici ne connaît la parole.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from importlib import import_module
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

#: Où la ligne du modèle garde ses réglages mesurés.
TUNING_KEY = 'tuning'
#: Un essai qui perd sur CHACUN de ses premiers extraits ne se finit pas.
HOPELESS_AFTER = 3

Pair = Tuple[float, float]


@dataclass(frozen=True)
class Tuning:
    """Un réglage de moteur que WAMA mesure. Les fonctions sont des chemins `module:nom`, importées au
    besoin : déclarer un réglage au démarrage ne charge rien."""
    key: str
    label: str
    #: La tâche des modèles concernés (`ModelTask`).
    task: str
    #: Le banc nommé (`benchmarks/<nom>/reference.json`) : ses `entries` portent `name` et `language`.
    benchmark: str
    #: Les valeurs essayées, croissantes. La dernière est aussi la plus grande jamais SERVIE : au-delà,
    #: rien n'a été mesuré.
    rungs: tuple
    #: Les valeurs du second réglage, essayées à la valeur retenue seulement.
    options: tuple
    #: `(ligne du catalogue) -> (valeur, option)` que son backend déclare, None quand elle se déduit.
    declared: str
    #: `(clé du modèle, extrait, valeur, option) -> {errors, words, size, seconds, growth_gb}`, JSON ;
    #: `size` dans l'`unit` où se compte la vitesse du modèle.
    measure: str
    unit: str
    #: `(valeur, option) -> str`, pour la fiche et la console.
    told: str
    #: `(card, avant, après) -> bool` : ce changement touche-t-il le résultat de cette card ?
    touches: str = ''


_TUNINGS: Dict[str, Tuning] = {}


def register_tuning(tuning: Tuning) -> None:
    _TUNINGS[tuning.key] = tuning


def tunings() -> Dict[str, Tuning]:
    return dict(_TUNINGS)


def _call(path: str, *args):
    module, _, name = path.partition(':')
    return getattr(import_module(module), name)(*args)


# ── la recherche et la décision (pures) ───────────────────────────────────────────────────────

def pair_of(trial: dict) -> Pair:
    return float(trial['value']), float(trial['option'])


def rate_of(trial: dict) -> float:
    """Le taux d'erreur d'un essai, extraits cumulés ; infini sans mot entendu ou en échec."""
    words = sum(row[1] for row in (trial.get('items') or {}).values())
    if trial.get('error') or not words:
        return float('inf')
    return sum(row[0] for row in trial['items'].values()) / words


def surely_better(one: dict, other: dict) -> bool:
    """`one` fait-il SÛREMENT moins d'erreurs que `other`, extrait par extrait ? La règle qui range deux
    modèles (`internal_quality`) : assez d'extraits communs, intervalle apparié sous zéro."""
    from wama_data.functions.uncertainty.resampling import paired_rate_difference

    from .internal_quality import MIN_PAIRED_ITEMS
    if one.get('error') or one.get('hopeless') or other.get('error'):
        return False
    names = sorted(set(one['items']) & set(other['items']))
    if len(names) < MIN_PAIRED_ITEMS:
        return False
    interval = paired_rate_difference([(*one['items'][n], *other['items'][n]) for n in names])
    return bool(interval) and interval[1] < 0


def hopeless(trial: dict, best: Optional[dict]) -> bool:
    """L'essai perd-il sur chacun de ses extraits, `HOPELESS_AFTER` au moins ?"""
    if best is None or len(trial['items']) < HOPELESS_AFTER:
        return False
    common = [(row, best['items'][name]) for name, row in trial['items'].items() if name in best['items']]
    return len(common) >= HOPELESS_AFTER and all(
        mine[0] / max(mine[1], 1) > its[0] / max(its[1], 1) for mine, its in common)


def starting_pair(tuning: Tuning, declared: Pair) -> Pair:
    """D'où partent les essais : la valeur déclarée, au plus le dernier cran du banc."""
    return min(float(declared[0]), float(max(tuning.rungs))), float(declared[1])


def retained(trials: List[dict], start: Pair) -> Optional[dict]:
    """L'essai retenu : celui de départ, sauf si d'autres sont SÛREMENT meilleurs ; parmi eux, la plus
    petite valeur que rien ne distingue du meilleur (moins de mémoire, des temps plus fins). None tant que
    le départ n'est pas mesuré."""
    base = next((t for t in trials if pair_of(t) == start), None)
    if base is None:
        return None
    better = [t for t in trials if t is not base and surely_better(t, base)]
    if not better:
        return base
    best = min(better, key=rate_of)
    return min((t for t in better if not surely_better(best, t)), key=lambda t: (t['value'], rate_of(t)))


def next_trial(trials: List[dict], start: Pair, rungs, options) -> Optional[Pair]:
    """Le prochain essai, None quand il n'en reste pas : le départ, puis chaque cran au-dessus et
    au-dessous tant que l'erreur baisse, puis l'autre option à la valeur retenue. `trials` : FINIS."""
    done = {pair_of(t): t for t in trials}
    if start not in done:
        return start
    ladder = sorted({*(float(r) for r in rungs), start[0]})
    for way in (1, -1):
        best, at = done[start], ladder.index(start[0]) + way
        while 0 <= at < len(ladder):
            pair = (ladder[at], start[1])
            if pair not in done:
                return pair
            if done[pair].get('hopeless') or rate_of(done[pair]) >= rate_of(best):
                break
            best, at = done[pair], at + way
    value = retained(trials, start)['value']
    return next(((value, float(o)) for o in options if (value, float(o)) not in done), None)


# ── le relevé, sur la ligne du modèle ─────────────────────────────────────────────────────────

def _current(row, tuning: Tuning, declared: Optional[Pair]) -> dict:
    """Le relevé de `row` s'il vaut ENCORE : même banc, et le backend déclare ce dont il est parti."""
    record = ((getattr(row, 'extra_info', None) or {}).get(TUNING_KEY) or {}).get(tuning.key) or {}
    if not record or declared is None or record.get('benchmark') != tuning.benchmark:
        return {}
    return record if [float(v) for v in record.get('declared') or ()] == [float(v) for v in declared] else {}


def settled(row, tuning: Tuning) -> dict:
    """Le relevé FINI et valable de `row`, {} sinon."""
    try:
        record = _current(row, tuning, _call(tuning.declared, row))
    except Exception:                        # backend illisible : ce qu'il déclare fait foi
        logger.warning('[tuning:%s] %s illisible', tuning.key, getattr(row, 'model_key', ''), exc_info=True)
        return {}
    return record if record.get('at') else {}


def tuned(model_key: str, key: str) -> Optional[Pair]:
    """`(valeur, option)` mesurées pour `model_key`, None s'il garde ce que son backend déclare. Une
    lecture qui échoue garde le déclaré : un réglage n'arrête jamais un traitement."""
    tuning = _TUNINGS.get(key)
    if tuning is None or not model_key:
        return None
    try:
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=model_key).first()
        record = settled(row, tuning) if row is not None else {}
    except Exception:
        logger.warning('[tuning:%s] relevé de %s illisible', key, model_key, exc_info=True)
        return None
    return (float(record['value']), float(record['option'])) if record else None


def tuned_growth_gb(row) -> float:
    """Ce que le travail ajoute à la mémoire du modèle chargé, au réglage retenu (le plus grand de ses
    relevés) — que la mesure au chargement ne voit pas (`memory_manager.measured_vram_gb`)."""
    kept = (getattr(row, 'extra_info', None) or {}).get(TUNING_KEY) or {}
    return max((float(r.get('growth_gb') or 0) for r in kept.values() if r.get('at')), default=0.0)


def _write(model_key: str, tuning: Tuning, record: dict) -> None:
    from django.db import transaction
    from wama.model_manager.models import AIModel
    with transaction.atomic():
        model = AIModel.objects.select_for_update().filter(model_key=model_key).first()
        if model is None:
            return
        info = dict(model.extra_info or {})
        info[TUNING_KEY] = {**(info.get(TUNING_KEY) or {}), tuning.key: record}
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)


# ── qui se mesure ─────────────────────────────────────────────────────────────────────────────

def read_extracts(path: str) -> list:
    import json
    with open(path, encoding='utf-8') as f:
        return json.load(f).get('entries') or []


def tunable_models(tuning: Tuning, sample: str) -> list:
    """Les modèles locaux installés dont ce réglage se mesure sur ce banc : leur backend ne le dit pas
    déductible, et ils parlent la langue de ses extraits."""
    from wama.common.utils.model_capabilities import get_languages, speaks_language

    from .unused_models import installed_local_models
    languages = {e.get('language') for e in read_extracts(sample)} - {None, ''}
    found = []
    for row in installed_local_models():
        caps = row.capabilities or {}
        if str(caps.get('task') or '') != tuning.task:
            continue
        spoken = get_languages(caps)
        if spoken and not all(speaks_language(spoken, code) for code in languages):
            continue
        try:
            if _call(tuning.declared, row) is not None:
                found.append(row)
        except Exception:
            logger.warning('[tuning:%s] %s illisible', tuning.key, row.model_key, exc_info=True)
    return found


# ── le passage de banc ────────────────────────────────────────────────────────────────────────

def tuning_protocol(tuning: Tuning):
    """La fonction de banc de ce réglage, au contrat de `bench.PROTOCOLS`."""
    def protocol(entry, sample: str, *, record: bool = False, deadline=None, **_) -> dict:
        return _settle(tuning, entry, sample, record=record, deadline=deadline)
    return protocol


def _settle(tuning: Tuning, entry, sample: str, *, record: bool, deadline=None) -> dict:
    """Mène les essais de `entry` jusqu'à sa valeur, ou jusqu'à l'échéance (`unfinished` : les extraits
    lus sont gardés, le passage suivant reprend). Un essai AUTRE que celui de départ qui échoue ne se
    retient pas (passage trop long pour la carte) ; au départ, ou sur une panne passagère, c'est le
    passage entier qui échoue et se rejouera."""
    from django.utils import timezone

    from wama.common.services.pass_conditions import conditions_of
    from wama.common.services.process_supervision import TRANSIENT, failure_class
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.common.utils.network_retry import ends_after

    if gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement du modèle refusé")
    declared = _call(tuning.declared, entry)
    if declared is None:
        raise ValueError(f"{tuning.label} : se déduit pour ce modèle, rien à mesurer")
    extracts, start = read_extracts(sample), starting_pair(tuning, declared)
    before = _current(entry, tuning, declared)
    state = before if before and not before.get('at') else {
        'benchmark': tuning.benchmark, 'declared': [float(v) for v in declared], 'trials': []}
    trials = state['trials'] = [dict(t) for t in state['trials']]

    def spent() -> float:
        return round(sum(t.get('seconds') or 0 for t in trials), 1)

    def answer(**more) -> dict:
        return {'outputs': sum(len(t['items']) for t in trials), 'mean_confidence': None, 'load_s': None,
                'inference_s': spent(), 'saturated': False, 'trials': len(trials), **more}

    while True:
        finished = [t for t in trials if t.get('done')]
        pair = next_trial(finished, start, tuning.rungs, tuning.options)
        if pair is None:
            break
        trial = next((t for t in trials if pair_of(t) == pair), None)
        if trial is None:
            trial = {'value': pair[0], 'option': pair[1], 'items': {}, 'size': 0.0, 'seconds': 0.0,
                     'growth_gb': 0.0}
            trials.append(trial)
        best = min(finished, key=rate_of) if finished else None
        for extract in extracts:
            if extract['name'] in trial['items']:
                continue
            read = len(trial['items'])
            if ends_after(deadline, (trial['seconds'] / read) if read else 0):
                return answer(unfinished=1)
            try:
                heard = _call(tuning.measure, entry.model_key, extract, *pair)
            except Exception as e:
                text = f'{type(e).__name__}: {e}'
                if pair == start or failure_class(text) == TRANSIENT:
                    raise
                trial['error'] = text[:300]
                break
            trial['items'][extract['name']] = [int(heard['errors']), int(heard['words'])]
            trial['seconds'] = round(trial['seconds'] + float(heard.get('seconds') or 0), 2)
            trial['size'] = round(trial.get('size', 0) + float(heard.get('size') or 0), 2)
            trial['growth_gb'] = max(trial['growth_gb'], round(float(heard.get('growth_gb') or 0), 3))
            if hopeless(trial, best):
                trial['hopeless'] = True
                break
            if record:
                _write(entry.model_key, tuning, state)
        trial['done'] = True
        logger.info('[tuning:%s] %s, %s : %s', tuning.key, entry.model_key, _call(tuning.told, *pair),
                    trial.get('error') or f"{rate_of(trial):.3f}")
        if record:
            _write(entry.model_key, tuning, state)
    kept = retained(trials, start)
    state.update(value=kept['value'], option=kept['option'], growth_gb=kept['growth_gb'],
                 at=timezone.now().isoformat(), conditions=conditions_of([entry.model_key]))
    replayed = 0
    if record:
        _write(entry.model_key, tuning, state)
        _relearn(entry.model_key, tuning, trials[0], kept)
        replayed = replay_cards(entry.model_key, tuning, tuple(declared), pair_of(kept))
    return answer(value=kept['value'], option=kept['option'], rate=round(rate_of(kept), 4),
                  started_from=round(rate_of(trials[0]), 4), told=_call(tuning.told, *pair_of(kept)),
                  replayed=replayed)


def _relearn(model_key: str, tuning: Tuning, before: dict, kept: dict) -> None:
    """La vitesse apprise à l'ANCIEN réglage se déplace de l'écart que les deux essais mesurent. Elle ne se
    remplace pas par celle de l'essai : une card compte aussi ce qui entoure le moteur (filtre de parole,
    langue, enregistrement), que l'essai ne joue pas — mesuré le 2026-12-31 : 0,02 à l'essai, 0,14 sur les
    cards. Un modèle jamais chronométré l'apprend de ses premières cards, qui suivent."""
    from .eta_estimator import shift_speed
    if kept is not before and before.get('size') and kept.get('size'):
        now = kept['seconds'] / kept['size']
        shift_speed(model_key, now - before['seconds'] / before['size'], tuning.unit, floor=now)


def replay_cards(model_key: str, tuning: Tuning, before: Pair, after: Pair) -> int:
    """Relance les cards d'évaluation que ce modèle a passées à l'ANCIEN réglage : leur note décrirait un
    moteur que WAMA ne sert plus. Seules celles que le changement touche ; leur ancien résultat reste à
    l'historique de la card. Rend leur nombre."""
    if tuple(before) == tuple(after) or not tuning.touches:
        return 0
    from wama import tool_api
    from wama.common.catalog.measures import _evaluation_user
    from wama.common.models import JOB_SUCCESS, ResultEvaluation, normalize_job_status
    from wama.common.services.result_evaluation import evaluable_surfaces
    from wama.common.utils.preview_registry import PreviewRegistry
    user, count = _evaluation_user(), 0
    for surface in evaluable_surfaces() if user is not None else ():
        element_model, start = PreviewRegistry.get_model(surface), getattr(tool_api, f'start_{surface}', None)
        if element_model is None or start is None:
            continue
        ids = ResultEvaluation.objects.filter(
            user=user, app=surface, object_type=element_model.__name__, model_key=model_key).values('object_id')
        for card in element_model.objects.filter(pk__in=ids):
            if (normalize_job_status(getattr(card, 'status', '')) == JOB_SUCCESS
                    and _call(tuning.touches, card, before, after)):
                result = start(user, card.pk)
                if isinstance(result, dict) and result.get('error'):
                    logger.warning('[tuning:%s] card %s non relancée : %s', tuning.key, card.pk, result['error'])
                else:
                    count += 1
    return count


def tuning_reference(tuning: Tuning) -> Tuple[str, str]:
    """`(chemin du banc, refus)` : le refus dit pourquoi il ne se lit pas, '' sinon."""
    from .bench import benchmark_reference
    try:
        path = benchmark_reference(tuning.benchmark)
    except Exception as e:
        return '', f"racine des jeux de données illisible : {e}"
    return path, '' if os.path.isfile(path) else f"banc « {tuning.benchmark} » absent ({path})"
