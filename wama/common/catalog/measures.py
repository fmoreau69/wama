"""
LES MESURES DE WAMA, PAR TÂCHE — ce qui est déjà mesuré, sur quoi, et comment un modèle y ENTRE
(`WAMA_QUALITE.md §10.13`, marches M1-M2 ; décisions de Fabien du 2026-12-19).

UNE MESURE EST ATTACHÉE À UNE TÂCHE, JAMAIS À UNE APP — comme un modèle : une app tire ses modèles
par leurs capacités, et ses mesures par la tâche de ce qu'elle tire. Le producteur porte sa
capacité de mesure (décision du 2026-11-19, `§10.8`) ; ce module en est le catalogue, au domicile
décidé le 2026-11-29 (`common/catalog/`, montré comme registre `measures`).

DÉRIVÉ, JAMAIS RECOPIÉ. Un ENSEMBLE D'ÉVALUATION est ce que WAMA a DÉJÀ mesuré :
  • un LOT du compte d'évaluation (`EVALUATION_USERNAME`) d'une surface évaluable
    (`result_evaluation.register_evaluation`) : ses cards mesurées contre la référence qu'elles
    portent — posé par exemple par `asr_eval_corpus` depuis un manifeste `dataset` ;
  • un BANC nommé (`manage.py bench --record`) : ce que le banc a rangé et sait rejouer
    (`bench.REPLAY`), sur une référence `benchmarks/<nom>` que le manifeste `dataset` déclare.
La TÂCHE d'un ensemble est celle des modèles qu'il a mesurés (`capabilities['task']`) : aucune
liste « telle mesure pour tel modèle » n'est écrite, les deux se lisent.

UN MODÈLE ENTRE DANS LES MESURES EXISTANTES (`enroll`) — « un banc d'évaluation déjà en place
pourrait simplement faire entrer le nouveau modèle dans le(s) lot(s) d'évaluation déjà existant(s) » :
  • dans un lot : la CONFIGURATION DE RÉFÉRENCE du lot (celle que le plus de modèles ont passée,
    réglages `EvaluationSpec.config_params`) est dupliquée par le geste commun (⧉, qui la garde
    dans son lot), son select de modèle changé, puis lancée — par les outils de l'assistant, donc
    par les vues de l'app, comme un utilisateur ;
  • dans un banc : un passage du protocole sur la même référence, le même échantillon et le même
    seuil, pour ce seul modèle, sur la file GPU au palier bas (`model_manager.replay_bench`).
Seul son passage se paie : il gagne sa note ET sa vitesse apprise (`eta_estimator.record_run`,
écrit par chaque passage) — ce qui rend son lot de tirage chronométré, donc le curseur rapide/qualité
lisible en secondes (`eta_estimator.comparable_speeds`).

Lecture seule partout, sauf `enroll`. Best-effort : une entrée manquée se dit, ne lève pas.
"""
from __future__ import annotations

import logging
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

#: Le compte qui porte les lots d'évaluation (créé le 2026-10-01 ; il nourrit l'ETA, décision de
#: Fabien du 30/09 — `nightly_tests.TEST_USERNAMES` ne le compte pas).
EVALUATION_USERNAME = 'wama_evaluation'

LOTS, BENCH = 'lots', 'bench'

#: Modèles mesurés qu'il faut à un lot pour COMPARER une tâche — la règle du rang
#: (`internal_quality` : un rang ne se lit que parmi plusieurs modèles ; `model_selector` : l'étage
#: interne exige deux modèles sur la même échelle).
MIN_COMPARED = 2


@dataclass
class EvaluationSet:
    """Un ensemble déjà mesuré : où un modèle de même tâche peut ENTRER."""
    key: str
    runner: str
    tasks: frozenset
    #: Modèles déjà mesurés (ou en cours de l'être) dans l'ensemble.
    models: set = field(default_factory=set)
    label: str = ''
    #: Lot : la surface évaluable, le lot, la card de la configuration de référence.
    surface: str = ''
    batch_id: Optional[int] = None
    reference_card: Optional[int] = None
    #: Banc : le protocole qui rejoue, la référence nommée, l'échantillon et le seuil d'origine.
    protocol: str = ''
    benchmark: str = ''
    limit: int = 0
    threshold: Optional[float] = None
    #: Banc : les modèles que le protocole PREND sur cette référence (`bench.CANDIDATES` — un
    #: détecteur de plaques n'est pas un candidat du banc des visages), None = la tâche suffit.
    candidates: Optional[frozenset] = None
    #: Banc : le rangement et le protocole RANGÉS (`ResultEvaluation.object_type` / `.protocol`).
    object_type: str = ''
    recorded: str = ''
    #: Rejouable ? Sinon, pourquoi (une référence qui n'est pas un banc nommé…).
    reason: str = ''
    #: Banc joué la NUIT seulement (`bench.NIGHT_REPLAY`, décision C8 du 2026-12-21) : le
    #: rattrapage de la campagne y fait entrer un modèle, borné par son échéance ; l'installation et
    #: le bouton « Mesurer… » le laissent à la nuit, et le disent.
    night_only: str = ''
    #: La durée MESURÉE d'une entrée, en secondes, None quand rien ne la mesure : pour un lot, la
    #: médiane des durées réelles de ses cards (`processing_seconds`, la règle de
    #: `global_queue.typical_seconds` appliquée au lot — même entrée, autres modèles). Le rattrapage
    #: de la nuit n'admet que ce qui tient avant l'échéance (`EntryBudget`, 2026-12-21).
    entry_seconds: Optional[float] = None

    @property
    def replayable(self) -> bool:
        return not self.reason


def model_task(model) -> str:
    """La tâche PRINCIPALE d'un modèle du catalogue, '' sans elle."""
    return str((getattr(model, 'capabilities', None) or {}).get('task') or '')


#: L'échelle PRINCIPALE d'une tâche mesurée sur plusieurs (2026-12-20, décision ④ de
#: `WAMA_QUALITE §10.13` — Fabien : « on fait les 2 avec des scores dissociés ») : quand le tirage
#: trouve plusieurs échelles comparables d'une même tâche, celle-ci tranche ; les autres restent
#: dissociées, jamais additionnées. Un modèle meilleur sur toutes l'est aussi sur la principale :
#: classer sur elle respecte la dominance. Mesuré le jour même : seule la transcription en porte
#: deux sur les mêmes lots (WER et CER, neuf modèles) ; la diarisation deux, un seul modèle.
PRINCIPAL_METRICS = {'transcription': 'wer', 'diarization': 'der'}


def principal_metric(tasks) -> str:
    """L'échelle principale des tâches `tasks` (les modèles d'un lot), '' quand elles n'en déclarent
    pas une seule."""
    found = {PRINCIPAL_METRICS.get(str(t or '')) for t in tasks} - {None}
    return found.pop() if len(found) == 1 else ''


def dataset_of_reference(reference_name: str, corpus: Optional[dict] = None) -> str:
    """La clé du jeu (manifeste `dataset`) d'où vient une référence mesurée, '' sans jeu déclaré —
    M5, 2026-12-19. Un BANC nommé se rattache au jeu qui le déclare (`body.benchmarks`, la lecture
    de `datasets.seen_in_training`) ; les références préparées d'un jeu portent sa clé en tête de
    leur nom (`asr_eval_corpus.asset_name` : `<jeu>_<découpage>_<enregistrement>`), la plus longue
    clé qui préfixe le nom l'emporte. Un enregistrement du labo sans manifeste n'a pas de jeu."""
    from wama.common.services.datasets import manifests
    name = str(reference_name or '')
    keys = (corpus if corpus is not None else manifests())
    declared = [k for k, m in keys.items() if name in ((m.get('body') or {}).get('benchmarks') or [])]
    if declared:
        return sorted(declared)[0]
    found = [k for k in keys if name == k or name.startswith(f'{k}_')]
    return max(found, key=len) if found else ''


def usage_of(dataset_key: str, corpus: Optional[dict] = None) -> dict:
    """Les CONTRAINTES d'usage que le jeu déclare (`body.usage`, vocabulaire
    `manifests.builtin.dataset.USAGE_CONSTRAINTS`), {} sans elles."""
    from wama.common.services.datasets import manifests
    manifest = (corpus if corpus is not None else manifests()).get(dataset_key) or {}
    return dict((manifest.get('body') or {}).get('usage') or {})


def serves_usage(declared: dict, profile: str) -> bool:
    """Un jeu d'usage `declared` (`usage_of`) sert-il l'usage `profile` d'une card
    (`USAGE_PROFILES`) ? Pour chaque contrainte que l'usage pose, le jeu déclare au moins une des
    valeurs admises ; un jeu qui ne déclare pas la contrainte ne la sert pas. Usage inconnu : non."""
    from wama.common.manifests.builtin.dataset import USAGE_PROFILES
    constraints = (USAGE_PROFILES.get(profile) or {}).get('constraints')
    if not constraints:
        return False
    for name, allowed in constraints.items():
        value = declared.get(name)
        values = value if isinstance(value, list) else [value] if value else []
        if not set(values) & set(allowed):
            return False
    return True


def usage_datasets(profile: str, corpus: Optional[dict] = None) -> set:
    """Les jeux qui servent l'usage `profile` d'une card (`serves_usage`) — M5 marche 2."""
    from wama.common.services.datasets import manifests
    corpus = corpus if corpus is not None else manifests()
    return {key for key in corpus if serves_usage(usage_of(key, corpus), profile)}


def usage_label(dataset_key: str, corpus: Optional[dict] = None) -> str:
    """L'USAGE d'un jeu, en clair et stable : ses contraintes déclarées triées (« fidelity verbatim ·
    sound field… »), sinon le nom du jeu — un jeu qui ne déclare pas son usage ne se confond avec
    aucun autre ; '' sans jeu. Deux jeux de même usage rendent la même valeur."""
    if not dataset_key:
        return ''
    usage = usage_of(dataset_key, corpus)
    if not usage:
        return dataset_key
    return ' · '.join(f"{k} {'/'.join(v) if isinstance(v, list) else v}"
                      for k, v in sorted(usage.items()))


def _tasks_of(model_keys) -> frozenset:
    from wama.model_manager.models import AIModel
    return frozenset(t for t in (model_task(m) for m in AIModel.objects.filter(
        model_key__in=list(model_keys))) if t)


# ── les ensembles déjà mesurés ────────────────────────────────────────────────────────────────

def _bench_sets() -> List[EvaluationSet]:
    """Ce que le banc a rangé, groupé par (rangement, protocole, métrique, référence)."""
    from wama.common.models import ResultEvaluation
    from wama.model_manager.services.bench import (
        CANDIDATES, NIGHT_REPLAY, RECALL_APP, REPLAY, benchmark_reference, replay_options,
    )

    rows = (ResultEvaluation.objects.filter(app=RECALL_APP, object_type__in=list(REPLAY))
            .exclude(model_key='').only('object_type', 'protocol', 'metric', 'reference_name',
                                        'model_key', 'detail'))
    groups: Dict[tuple, list] = defaultdict(list)
    for r in rows:
        groups[(r.object_type, r.protocol, r.metric, r.reference_name)].append(r)
    durations = entry_durations()
    sets = []
    for (object_type, protocol, metric, reference), members in sorted(groups.items()):
        limit, threshold, reason = replay_options(REPLAY[object_type], reference,
                                                  [m.detail or {} for m in members])
        keys = {m.model_key for m in members}
        protocol_key = REPLAY[object_type]
        candidates = None
        if not reason and protocol_key in CANDIDATES:
            try:
                candidates = frozenset(m.model_key for m in CANDIDATES[protocol_key](
                    benchmark_reference(reference)))
            except Exception as e:
                reason = f"candidats illisibles : {type(e).__name__}: {e}"
        key = f'{BENCH}:{object_type}:{protocol}:{metric}:{reference}'
        seconds = durations.get(key)
        sets.append(EvaluationSet(
            key=key, runner=BENCH,
            tasks=_tasks_of(keys), models=keys,
            label=f'banc {REPLAY[object_type]} — {reference} ({metric}, {protocol})',
            protocol=REPLAY[object_type], benchmark=reference, limit=limit,
            threshold=threshold, reason=reason, candidates=candidates,
            object_type=object_type, recorded=protocol,
            night_only=NIGHT_REPLAY.get(protocol_key, ''),
            entry_seconds=statistics.median(seconds) if seconds else None))
    return sets


def entry_durations() -> Dict[str, list]:
    """`{clé d'ensemble: [secondes, …]}` : la durée MESURÉE des passages de banc finis, tracée par le
    passage lui-même (`note_entry(..., seconds=)`, `replay_bench_task`) — la mesure de l'entrée d'un
    banc, comme les durées de ses cards pour un lot (2026-12-21)."""
    from wama.model_manager.models import AIModel
    found: Dict[str, list] = defaultdict(list)
    for info in AIModel.objects.filter(extra_info__has_key=ENTRIES_KEY).values_list(
            'extra_info', flat=True):
        for set_key, entry in ((info or {}).get(ENTRIES_KEY) or {}).items():
            seconds = (entry or {}).get('seconds')
            if isinstance(seconds, (int, float)) and seconds > 0:
                found[set_key].append(float(seconds))
    return found


def _evaluation_user():
    from django.contrib.auth import get_user_model
    return get_user_model().objects.filter(username=EVALUATION_USERNAME).first()


def _hashable(value):
    """Une valeur de réglage comparable dans une clé : une liste devient un tuple, un objet ses couples."""
    if isinstance(value, (list, tuple)):
        return tuple(_hashable(v) for v in value)
    if isinstance(value, dict):
        return tuple(sorted((k, _hashable(v)) for k, v in value.items()))
    return value


def _lot_sets() -> List[EvaluationSet]:
    """Les lots du compte d'évaluation de chaque surface évaluable, avec leur configuration de
    référence : celle que le plus de modèles distincts ont passée."""
    from wama.common.models import JOB_SUCCESS, ResultEvaluation, normalize_job_status
    from wama.common.services.result_evaluation import evaluable_surfaces, evaluation_spec
    from wama.common.utils.auto_model import is_auto, several_values
    from wama.common.utils.batch_common import batch_elements, batch_of
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.model_manager.models import AIModel

    user = _evaluation_user()
    if user is None:
        return []
    sets = []
    for surface in evaluable_surfaces():
        spec = evaluation_spec(surface)
        element_model = PreviewRegistry.get_model(surface)
        if spec is None or element_model is None:
            continue
        # Lus UNE fois par surface : le schéma relu par card faisait l'essentiel des ~1 000
        # requêtes d'un relevé (revérification du 2026-12-19).
        model_fields = [f['name'] for f in _model_fields(surface)]
        measured: Dict[int, set] = defaultdict(set)
        for object_id, key in (ResultEvaluation.objects
                               .filter(user=user, app=surface, object_type=element_model.__name__)
                               .exclude(model_key='').values_list('object_id', 'model_key')):
            measured[object_id].add(key)
        lots: Dict[int, object] = {}
        for card in element_model.objects.filter(pk__in=list(measured)):
            lot = batch_of(card)
            if lot is not None:
                lots.setdefault(lot.pk, lot)
        for lot in lots.values():
            cards = list(batch_elements(lot, element_model))
            by_config: Dict[tuple, set] = defaultdict(set)
            first_card: Dict[tuple, int] = {}
            models, lot_measured = set(), set()
            for card in cards:
                # Une valeur MULTIPLE (une liste, 2026-12-21) se compare comme un tuple.
                config = tuple(_hashable(getattr(card, p, None)) for p in spec.config_params)
                keys = measured.get(card.pk) or set()
                models |= keys
                lot_measured |= keys
                by_config[config] |= keys
                if keys:
                    first_card.setdefault(config, card.pk)
                # Une card posée et pas encore mesurée compte : on ne la repose pas.
                for name in model_fields:
                    value = getattr(card, name, '')
                    # PLUSIEURS modèles demandés (2026-12-21) : chacun compte.
                    for one in several_values(value) or [value]:
                        if one and not is_auto(one):
                            models.add(str(one))
            # Un lot ne COMPARE une tâche qu'à partir de deux modèles mesurés (la règle du rang,
            # `internal_quality.internal_scores`) : un lot d'un seul modèle est un essai de
            # configurations (dégradations, modes de langue), pas une comparaison où entrer.
            per_task = Counter(model_task(m) for m in AIModel.objects.filter(
                model_key__in=list(lot_measured)))
            compared = frozenset(t for t, n in per_task.items() if t and n >= MIN_COMPARED)
            if not first_card or not compared:
                continue
            reference_config = max(first_card, key=lambda c: (len(by_config[c]), -first_card[c]))
            # Les cards RÉUSSIES seules : une copie qui échoue garde la durée de sa card d'origine
            # (mesuré le 2026-12-21, lots 498 et 499 : trois échecs à 248 s et 3 458 s recopiés).
            durations = [float(c.processing_seconds) for c in cards
                         if (getattr(c, 'processing_seconds', 0) or 0) > 0
                         and normalize_job_status(getattr(c, 'status', '')) == JOB_SUCCESS]
            sets.append(EvaluationSet(
                key=f'{LOTS}:{surface}:{lot.pk}', runner=LOTS,
                tasks=compared, models=models,
                label=f'lot d’évaluation {surface} #{lot.pk} ({len(cards)} cards)',
                surface=surface, batch_id=lot.pk, reference_card=first_card[reference_config],
                entry_seconds=statistics.median(durations) if durations else None))
    return sets


def evaluation_sets() -> List[EvaluationSet]:
    """Tous les ensembles déjà mesurés, lots et bancs."""
    return _lot_sets() + _bench_sets()


# ── les cases manquantes ──────────────────────────────────────────────────────────────────────

def _model_fields(surface: str) -> list:
    """Les selects de modèle de la surface, avec la liste de tâches qu'ils proposent."""
    from wama.common.utils.auto_model import catalog_fields
    from wama.common.utils.app_modes import surface_routes
    base, _prefix = surface_routes(surface)
    return list(catalog_fields(base) or [])


def field_for_task(surface: str, task: str) -> str:
    """Le select de modèle de la surface qui propose la tâche `task`, '' s'il n'y en a pas."""
    for f in _model_fields(surface):
        tasks = str((f.get('options_query') or {}).get('task') or '')
        if task and task in [t.strip() for t in tasks.split(',')]:
            return f['name']
    return ''


def eligible(model, eval_set: EvaluationSet) -> bool:
    """Le modèle peut-il entrer dans cet ensemble ? Sa tâche est la sienne, et pour un lot l'app
    a un select de modèle qui la propose."""
    task = model_task(model)
    if not task or task not in eval_set.tasks:
        return False
    if eval_set.candidates is not None and model.model_key not in eval_set.candidates:
        return False
    if eval_set.runner == BENCH:
        from wama.model_manager.services.bench import recorded_protocol
        recorded = recorded_protocol(model, eval_set.object_type)
        if recorded is not None and recorded != eval_set.recorded:
            return False
    return eval_set.runner != LOTS or bool(field_for_task(eval_set.surface, task))


def missing_cells(model_keys=None, *, sets: Optional[List[EvaluationSet]] = None) -> List[dict]:
    """Les cases (modèle, ensemble) que rien n'a encore mesurées : `[{model, set, label,
    replayable, reason}]`. Sans `model_keys` : les modèles LOCAUX installés (un distant se mesure
    à la demande, il coûte un quota)."""
    from wama.model_manager.models import AIModel
    sets = evaluation_sets() if sets is None else sets
    if model_keys is None:
        from wama.model_manager.services.unused_models import installed_local_models
        models = list(installed_local_models())
    else:
        models = list(AIModel.objects.filter(model_key__in=list(model_keys)))
    cells = []
    for m in models:
        for s in sets:
            if m.model_key in s.models or not eligible(m, s):
                continue
            entry = recent_entry(m, s.key)
            cells.append({'model': m.model_key, 'set': s.key, 'label': s.label,
                          'replayable': s.replayable, 'reason': s.reason,
                          'pending': entry is not None, 'failed': (entry or {}).get('error', '')})
    return cells


def coverage() -> dict:
    """`{tâche: {ensembles, mesurés, manquants}}` — la couverture des mesures, par tâche."""
    from wama.model_manager.models import AIModel
    sets = evaluation_sets()
    cells = missing_cells(sets=sets)
    measured = {k for s in sets for k in s.models}
    task_of = {m.model_key: model_task(m) for m in AIModel.objects.filter(
        model_key__in=list(measured | {c['model'] for c in cells}))}
    out: Dict[str, dict] = {}

    def row(task):
        return out.setdefault(task, {'sets': 0, 'measured': set(), 'missing': set()})

    for s in sets:
        for task in s.tasks:
            row(task)['sets'] += 1
        for key in s.models:
            if task_of.get(key) in s.tasks:
                row(task_of[key])['measured'].add(key)
    for c in cells:
        row(task_of[c['model']])['missing'].add(c['model'])
    # L'ETA (M4) : un modèle installé de la tâche SANS vitesse apprise à son lieu de calcul rend tout
    # lot de tirage qui le contient non chronométré (`eta_estimator.comparable_speeds`) — le curseur
    # rapide/qualité y retombe sur la VRAM. Son entrée dans les mesures l'apprend.
    from wama.model_manager.services.eta_estimator import learned_speed
    for model in AIModel.objects.filter(is_available=True, is_downloaded=True):
        task = model_task(model)
        if task in out and learned_speed(model.model_key) is None:
            out[task].setdefault('unclocked', set()).add(model.model_key)
    return {task: {'sets': r['sets'], 'measured': sorted(r['measured']),
                   'missing': sorted(r['missing']), 'unclocked': sorted(r.get('unclocked') or ())}
            for task, r in sorted(out.items())}


# ── l'entrée d'un modèle ──────────────────────────────────────────────────────────────────────

def _enter_lot(model, eval_set: EvaluationSet) -> dict:
    """Une card de plus dans le lot : la configuration de référence, ce modèle, lancée."""
    from wama import tool_api
    from wama.common.services.result_evaluation import evaluation_spec
    from wama.common.utils.preview_registry import PreviewRegistry

    user = _evaluation_user()
    surface = eval_set.surface
    model_field = field_for_task(surface, model_task(model))
    copied = tool_api.duplicate_item(user, surface, eval_set.reference_card)
    if copied.get('error') or not copied.get('new_id'):
        return {'error': copied.get('error') or 'duplication sans identifiant'}
    new_id = copied['new_id']
    updated = tool_api.update_item_settings(user, surface, new_id, {model_field: model.model_key})
    if updated.get('error'):
        return {'error': updated['error'], 'card': new_id}
    # La référence reste UN fichier partagé (règle d'`asr_eval_corpus`) : si le geste de copie l'a
    # vidée, elle se repose depuis la card d'origine — sans elle, la mesure ne serait pas prise.
    spec = evaluation_spec(surface)
    element_model = PreviewRegistry.get_model(surface)
    source = element_model.objects.get(pk=eval_set.reference_card)
    card = element_model.objects.get(pk=new_id)
    reference = getattr(source, spec.reference_field, None)
    if reference and not getattr(card, spec.reference_field, None):
        setattr(card, spec.reference_field, reference.name)
        card.save(update_fields=[spec.reference_field])
    start = getattr(tool_api, f'start_{surface}', None)
    if start is None:
        return {'error': f"aucun outil start_{surface}", 'card': new_id}
    started = start(user, new_id)
    if isinstance(started, dict) and started.get('error'):
        return {'error': started['error'], 'card': new_id}
    return {'card': new_id, 'started': True}


#: La trace d'une ENTRÉE posée dans un banc (revérification du 2026-12-19) : `extra_info` du modèle,
#: `{clé d'ensemble: {at, error}}`. Un passage de banc ne compte qu'une fois sa note rangée : sans
#: elle, une entrée en file ou en échec était remise en file à chaque nuit, à chaque installation
#: et à chaque clic, sans que rien ne dise l'échec.
ENTRIES_KEY = 'measure_entries'
#: Jours pendant lesquels une entrée posée n'est pas reposée (en file, ou en échec dit).
ENTRY_RETRY_DAYS = 7


def note_entry(model_key: str, set_key: str, error: str = '',
               seconds: Optional[float] = None) -> None:
    """Trace l'entrée de `model_key` dans `set_key` — posée (`error` vide) ou en échec ; `seconds` :
    la durée du passage FINI, que le budget de la nuit lit (`entry_durations`)."""
    from django.db import transaction
    from django.utils import timezone
    from wama.model_manager.models import AIModel
    with transaction.atomic():
        model = AIModel.objects.select_for_update().filter(model_key=model_key).first()
        if model is None:
            return
        info = dict(model.extra_info or {})
        trace = {'at': timezone.now().isoformat(), 'error': str(error or '')[:300]}
        if seconds:
            trace['seconds'] = round(float(seconds), 1)
        info.setdefault(ENTRIES_KEY, {})[set_key] = trace
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)


def forget_entry(model_key: str, set_key: str) -> None:
    """Retire la trace d'entrée de `model_key` dans `set_key` : le passage n'a pas fini (l'échéance de
    la nuit l'a arrêté, ou il est parti trop tard) — le rattrapage de la nuit suivante le reprend là
    où il s'est arrêté, sans attendre `ENTRY_RETRY_DAYS`."""
    from django.db import transaction
    from wama.model_manager.models import AIModel
    with transaction.atomic():
        model = AIModel.objects.select_for_update().filter(model_key=model_key).first()
        if model is None:
            return
        info = dict(model.extra_info or {})
        if set_key not in (info.get(ENTRIES_KEY) or {}):
            return
        info[ENTRIES_KEY] = {k: v for k, v in info[ENTRIES_KEY].items() if k != set_key}
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)


def recent_entry(model, set_key: str) -> Optional[dict]:
    """L'entrée de moins de `ENTRY_RETRY_DAYS` jours de `model` dans `set_key`, ou None."""
    from datetime import timedelta
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime
    entry = ((getattr(model, 'extra_info', None) or {}).get(ENTRIES_KEY) or {}).get(set_key)
    at = parse_datetime(str((entry or {}).get('at') or ''))
    if at is None or timezone.now() - at > timedelta(days=ENTRY_RETRY_DAYS):
        return None
    return entry


def _enter_bench(model, eval_set: EvaluationSet, deadline=None) -> dict:
    """Un passage de banc en file ; `deadline` (l'échéance de la campagne de nuit) le BORNE : il ne
    part pas après elle, et un banc joué la nuit s'arrête avant elle (`replay_bench_task`)."""
    from wama.model_manager.tasks import replay_bench_task
    # L'échéance n'est passée que si elle existe : un worker qui sert encore le code d'avant reçoit
    # alors l'appel qu'il connaît (installation, bouton).
    bounded = {'deadline': deadline.isoformat()} if deadline else {}
    # La trace AVANT l'envoi : un passage qui finit aussitôt (échéance proche) l'oublie
    # (`forget_entry`) ; écrite après, elle le recouvrait et l'entrée attendait sept jours
    # (revérification du 2026-12-21). Un envoi refusé se trace en échec.
    note_entry(model.model_key, eval_set.key)
    try:
        result = replay_bench_task.delay(eval_set.protocol, eval_set.benchmark, model.model_key,
                                         eval_set.limit, eval_set.threshold, entry=eval_set.key,
                                         **bounded)
    except Exception as e:
        note_entry(model.model_key, eval_set.key, f'{type(e).__name__}: {e}')
        raise
    return {'queued': True, 'task_id': getattr(result, 'id', '')}


class EntryBudget:
    """Le TEMPS que la nuit laisse aux entrées, après ses tests (2026-12-21, demande de Fabien :
    « mener les évaluations petit à petit dans la durée », sans remplir le calendrier).

    Le rattrapage ferme la campagne (`Scenario.last`) : ce qu'il pose se joue ensuite, à la file,
    jusqu'à l'échéance de la campagne (`nightly_plan.campaign_deadline`). Une entrée n'est admise
    que si sa durée MESURÉE (`EvaluationSet.entry_seconds`) tient encore avant elle — la règle d'un
    test de la campagne (« il ne part que s'il finit avant l'échéance », `WAMA_VERIFICATION §12.6`).
    Une durée que rien ne mesure encore : `UNMEASURED_PER_NIGHT` entrée(s) par nuit, le temps
    qu'elle se mesure. Un banc joué la nuit seulement (`night_only`) se borne lui-même par
    l'échéance : il prend le reste de la nuit."""

    def __init__(self, deadline, now=None):
        from django.utils import timezone
        self.left = (deadline - (now or timezone.now())).total_seconds()
        self.unmeasured = UNMEASURED_PER_NIGHT

    def admit(self, eval_set: EvaluationSet) -> bool:
        if eval_set.night_only:
            return self.left > 0
        seconds = eval_set.entry_seconds
        if seconds is None:
            if self.unmeasured <= 0 or self.left <= 0:
                return False
            self.unmeasured -= 1
            return True
        if seconds > self.left:
            return False
        self.left -= seconds
        return True


#: Entrées de durée NON mesurée admises par nuit (`EntryBudget`) : la première se mesure, la
#: suivante est alors comptée comme les autres.
UNMEASURED_PER_NIGHT = 1


def enroll(model_key: str, *, dry_run: bool = False, limit: int = 0,
           sets: Optional[List[EvaluationSet]] = None, deadline=None,
           time_budget: Optional[EntryBudget] = None) -> dict:
    """Fait ENTRER `model_key` dans chaque ensemble de sa tâche qui ne l'a pas encore mesuré.
    Rend `{model, entered: [...], skipped: [...]}` ; `dry_run` : ce qui serait fait, sans geste ;
    `limit` : au plus autant d'entrées (le budget d'une nuit), 0 = toutes ; `deadline` : l'échéance
    de la campagne de nuit — sans elle, un banc joué la nuit seulement (`night_only`) est laissé à
    la nuit, et dit (`at_night`) ; `time_budget` : le temps de la nuit (`EntryBudget`) — une entrée
    qui n'y tient pas est laissée à la nuit suivante (`later`)."""
    from wama.model_manager.models import AIModel
    model = AIModel.objects.filter(model_key=model_key).first()
    if model is None:
        return {'model': model_key, 'error': 'modèle inconnu du catalogue'}
    entered, skipped = [], []
    for s in (evaluation_sets() if sets is None else sets):
        if model_key in s.models or not eligible(model, s):
            continue
        if limit and len(entered) >= limit:
            break
        if not s.replayable:
            skipped.append({'set': s.key, 'label': s.label, 'reason': s.reason})
            continue
        if s.night_only and deadline is None:
            skipped.append({'set': s.key, 'label': s.label, 'at_night': True,
                            'reason': s.night_only})
            continue
        entry = recent_entry(model, s.key)
        if entry is not None:
            skipped.append({'set': s.key, 'label': s.label, 'pending': True,
                            'reason': (f"échec du {entry['at'][:10]} : {entry['error']}"
                                       if entry.get('error')
                                       else f"entrée posée le {entry['at'][:10]}, en attente")})
            continue
        if dry_run:
            entered.append({'set': s.key, 'label': s.label, 'dry_run': True})
            continue
        if time_budget is not None and not time_budget.admit(s):
            skipped.append({'set': s.key, 'label': s.label, 'later': True,
                            'reason': "ne tient plus avant l'échéance de la nuit"})
            continue
        try:
            outcome = (_enter_lot(model, s) if s.runner == LOTS
                       else _enter_bench(model, s, deadline))
        except Exception as e:
            logger.warning('[measures] entrée de %s dans %s : %s', model_key, s.key, e,
                           exc_info=True)
            outcome = {'error': f'{type(e).__name__}: {e}'}
        target = skipped if outcome.get('error') else entered
        target.append({'set': s.key, 'label': s.label, **outcome})
    return {'model': model_key, 'task': model_task(model), 'entered': entered, 'skipped': skipped}


#: Entrées posées au plus par NUIT (`catch_up`), en plus du temps (`EntryBudget`) : un plafond de
#: sûreté — un modèle de transcription entre dans une vingtaine de lots de réunions ; la première
#: nuit en aurait posé environ 150 (mesuré le 2026-12-19).
NIGHTLY_ENTRIES = 20

#: La marque « à mesurer » d'un modèle INSTALLÉ (`extra_info`, date ISO) : l'installation ne lance
#: plus rien, elle le met EN TÊTE du rattrapage de la nuit suivante (2026-12-21).
REQUESTED_KEY = 'measure_requested'


def request_measure(keys) -> list:
    """Marque les modèles `keys` « à mesurer » : la nuit les fait entrer AVANT le reste du
    rattrapage (`catch_up`). Décision de Fabien du 2026-12-21 : les évaluations ne remplissent pas
    le calendrier — elles se mènent la nuit, et on ne les systématise que pour les modèles qui
    ENTRENT dans WAMA. Rend les clés marquées."""
    from django.db import transaction
    from django.utils import timezone
    from wama.model_manager.models import AIModel
    marked = []
    for key in [k for k in (keys or []) if k]:
        try:
            with transaction.atomic():
                model = AIModel.objects.select_for_update().filter(model_key=key).first()
                if model is None:
                    continue
                info = dict(model.extra_info or {})
                info.setdefault(REQUESTED_KEY, timezone.now().isoformat())
                AIModel.objects.filter(pk=model.pk).update(extra_info=info)
                marked.append(key)
        except Exception as e:
            logger.warning('[measures] %s non marqué à mesurer : %s', key, e, exc_info=True)
    return marked


def _clear_request(model_key: str) -> None:
    from django.db import transaction
    from wama.model_manager.models import AIModel
    with transaction.atomic():
        model = AIModel.objects.select_for_update().filter(model_key=model_key).first()
        if model is None or REQUESTED_KEY not in (model.extra_info or {}):
            return
        info = {k: v for k, v in model.extra_info.items() if k != REQUESTED_KEY}
        AIModel.objects.filter(pk=model.pk).update(extra_info=info)


def entry_order(keys, sets: List[EvaluationSet]) -> list:
    """L'ordre du rattrapage : d'abord les modèles qui ENTRENT dans WAMA (marqués à l'installation,
    les plus anciens d'abord), puis ceux qui n'ont encore AUCUNE note (une première note dit plus
    qu'une cinquième), puis les autres ; la clé départage."""
    from wama.model_manager.models import AIModel
    requested = {m.model_key: str((m.extra_info or {}).get(REQUESTED_KEY) or '')
                 for m in AIModel.objects.filter(model_key__in=list(keys)).only('model_key',
                                                                              'extra_info')}
    measured = {k for s in sets for k in s.models}
    return sorted(keys, key=lambda k: (not requested.get(k), requested.get(k) or '',
                                       k in measured, k))


def catch_up(budget: int = NIGHTLY_ENTRIES, deadline=None, now=None) -> dict:
    """Le RATTRAPAGE d'une nuit : fait entrer les modèles locaux installés dans les ensembles
    rejouables où ils manquent, dans l'ordre `entry_order` (les modèles qui entrent dans WAMA
    d'abord), au plus `budget` entrées et, avec une échéance, au plus le TEMPS qu'elle laisse
    (`EntryBudget`). Les nuits suivantes reprennent où celle-ci s'arrête : une card posée compte
    déjà pour son lot. `deadline` : l'échéance de la campagne (`nightly_tests.run_all`) — elle borne
    les passages, et ouvre ceux qui ne se jouent que la nuit (`EvaluationSet.night_only`).
    Un modèle marqué à mesurer dont plus aucune case n'attend perd sa marque.
    Rend `{entered, models, errors, not_replayable, left, later, requested}`."""
    sets = evaluation_sets()
    cells = missing_cells(sets=sets)
    open_cells = [c for c in cells if c['replayable'] and not c['pending']]
    keys = entry_order({c['model'] for c in open_cells}, sets)
    time_budget = EntryBudget(deadline, now) if deadline is not None else None
    entered, later, errors, touched = 0, 0, [], []
    # Les ensembles joués la nuit seulement (`night_only`, le banc du code) en DERNIER : un passage y
    # tient le worker GPU jusqu'à l'échéance, et les passages courts mis en file après lui partiraient
    # trop tard, reportés nuit après nuit (revérification du 2026-12-21).
    for group in ([s for s in sets if not s.night_only], [s for s in sets if s.night_only]):
        for key in keys:
            if entered >= budget or not group:
                break
            result = enroll(key, limit=budget - entered, sets=group, deadline=deadline,
                            time_budget=time_budget)
            if result.get('entered'):
                touched.append(key)
            entered += len(result.get('entered') or [])
            later += sum(1 for s in result.get('skipped') or [] if s.get('later'))
            errors += [f"{key} → {s['label']} : {s['error']}"
                       for s in result.get('skipped') or [] if s.get('error')]
    from wama.model_manager.models import AIModel
    # Une entrée en file ou en échec garde la marque : reposée, elle repasse en tête.
    waiting = {c['model'] for c in cells if c['replayable']}
    requested = []
    for model in AIModel.objects.filter(extra_info__has_key=REQUESTED_KEY).only('model_key'):
        if model.model_key in waiting:
            requested.append(model.model_key)
        else:
            _clear_request(model.model_key)
    touched = list(dict.fromkeys(touched))
    return {'entered': entered, 'models': touched, 'errors': errors,
            'not_replayable': sorted({c['label'] for c in cells if not c['replayable']}),
            # Les entrées des jours passés en ÉCHEC : dites chaque nuit, reposées après le délai.
            'failed': sorted(f"{c['model']} → {c['label']} : {c['failed']}"
                             for c in cells if c['failed']),
            'left': max(len(open_cells) - entered, 0),
            # Laissées à la nuit suivante faute de temps avant l'échéance.
            'later': later,
            # Les modèles entrés dans WAMA qui attendent encore des mesures.
            'requested': sorted(requested)}


def queue_enrollment(keys) -> list:
    """Met en file l'entrée IMMÉDIATE des modèles `keys` — le geste explicite d'un administrateur
    (bouton « Mesurer… », outil de l'assistant). L'installation ne l'appelle plus : elle marque le
    modèle à mesurer (`request_measure`), la nuit le place (2026-12-21). Best-effort."""
    keys = [k for k in (keys or []) if k]
    if not keys:
        return []
    try:
        from wama.model_manager.tasks import enroll_models_task
        enroll_models_task.delay(keys)
        return keys
    except Exception as e:
        logger.warning('[measures] entrée non mise en file après installation : %s', e,
                       exc_info=True)
        return []


def entries() -> dict:
    """Les ensembles par clé — les fiches du registre `measures`."""
    return {s.key: {'runner': s.runner, 'tasks': sorted(s.tasks), 'models': len(s.models),
                    'label': s.label, 'replayable': s.replayable, 'reason': s.reason}
            for s in evaluation_sets()}
