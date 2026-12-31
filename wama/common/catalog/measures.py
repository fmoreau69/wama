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

UN MODÈLE ENTRE DANS LES MESURES EXISTANTES — la POLITIQUE (qui entre, quand, dans quel ordre et
dans quel temps : `enroll`, `catch_up`) vit au model manager depuis le 2026-12-21
(`model_manager/services/model_evaluation.py`, décision de Fabien : « tout ce qui tient à
l'évaluation des modèles va au model manager »). Ici, le CONTRAT : la configuration de référence
d'un lot (celle que le plus de modèles ont passée, réglages `EvaluationSpec.config_params`), ce
qu'un banc sait rejouer, la durée mesurée d'une entrée, les cases manquantes. Seul le passage d'un
modèle se paie : il gagne sa note ET sa vitesse apprise (`eta_estimator.record_run`) — ce qui rend
son lot de tirage chronométré, donc le curseur rapide/qualité lisible en secondes
(`eta_estimator.comparable_speeds`).

Lecture seule partout.
"""
from __future__ import annotations

import logging
import statistics
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

#: Le compte qui porte les lots d'évaluation (créé le 2026-10-01 ; il nourrit l'ETA, décision de
#: Fabien du 30/09 — `nightly_tests.TEST_USERNAMES` ne le compte pas).
EVALUATION_USERNAME = 'wama_evaluation'



def is_evaluation_account(user) -> bool:
    """Le compte qui mesure les modèles : personne n'attend ses cards, elles passent après tout le monde
    (`resource_governor.requester_tier`) et patientent (`task_skeleton._never_fits`)."""
    return getattr(user, 'username', None) == EVALUATION_USERNAME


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
    #: Lot : ceux dont une card est réellement MESURÉE (une card en file ou en cours compte dans `models`,
    #: pas ici ; une card échouée n'est ni dans l'un ni dans l'autre, `broken`) ; None = tous ceux de
    #: `models`, un banc ne range que ses mesures.
    measured: Optional[frozenset] = None
    #: Lot : les entrées qui n'ont rien mesuré et ne tournent plus — `{modèle: {card, at, error}}`, la forme
    #: d'une trace de banc (`model_evaluation.ENTRIES_KEY`). `at` vide : aucun échec
    #: daté (jamais lancée, ou sans trace), rien ne fait attendre sa reprise.
    broken: Dict[str, dict] = field(default_factory=dict)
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
    #: `global_queue.typical_seconds` appliquée au lot — même entrée, autres modèles). C'est la durée
    #: qu'une entrée due déclare au planificateur de la nuit (`model_evaluation.queued_work`).
    entry_seconds: Optional[float] = None
    #: Banc qui RÈGLE le moteur au lieu de le noter (`engine_tuning`, 2026-12-31) : `models` y sont les
    #: modèles réglés, et leurs lots attendent ce passage (`awaited_tuning`) — une note prise avant
    #: décrirait un moteur que WAMA ne servira plus.
    tuning: bool = False

    @property
    def replayable(self) -> bool:
        return not self.reason

    @property
    def scale(self) -> tuple:
        """Ce sur quoi une note se lit d'un jeu à l'autre : le rangement et le protocole d'un banc, la
        surface d'un lot."""
        return self.runner, self.object_type or self.surface, self.recorded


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


#: La FAMILLE d'items (`internal_quality.FAMILIES_KEY`) dans laquelle la mesure WAMA d'une tâche range
#: sa note — une note d'une SEULE famille, qui ne classe que les tirages de cette famille (décision B1
#: du 2026-12-21, celle du banc du code). Le banc qui écrit la note la lit ici (`bench.TRANSLATION_FAMILY`)
#: et le tirage de la tâche la demande (`model_selector.select_model`, 2026-12-25, revérification à
#: neuf : le select d'une app et le service tiraient la traduction sur deux familles différentes).
#: Fabien, 2026-12-25 : « les notes sont par tâche, pas globales à un modèle ».
TASK_FAMILIES = {'translation': 'translation'}


def task_family(tasks) -> str:
    """La famille que les tâches `tasks` (canoniques) déclarent ensemble (`TASK_FAMILIES`), '' quand
    l'une d'elles n'en déclare pas ou qu'elles en déclarent deux."""
    found = [TASK_FAMILIES.get(str(t or '').strip()) for t in tasks]
    return found[0] if found and found[0] and all(f == found[0] for f in found) else ''


def translation_group(source, target) -> str:
    """Le GROUPE d'items d'une traduction de `source` vers `target` : `'<source>-<cible>'`, chaque
    langue par sa base (`model_capabilities.language_base` : `pt-BR` → `pt`) — le nom sous lequel la
    note de traduction range ses phrases (`<groupe>/<id>`, `bench.read_translation_reference`) et
    celui que le tirage d'une traduction demande (`internal_quality.group_family`, décision de Fabien
    du 2026-12-25 : « la comparaison devrait se faire par couple de langues »). '' quand l'une des deux
    langues est inconnue (« auto », vide) ou qu'elles sont les mêmes."""
    from wama.common.utils.model_capabilities import language_base
    src, tgt = language_base(source), language_base(target)
    if not src or not tgt or 'auto' in (src, tgt) or src == tgt:
        return ''
    return f'{src}-{tgt}'


#: Le groupe qui vaut « n'importe quelle langue source » dans un repli (`group_fallbacks`) — un MOTIF
#: de groupe (`fnmatch`), que la mesure interne lit comme tel (`internal_quality._family_items`).
ANY_SOURCE = '*'


def group_fallbacks(group: str) -> list:
    """Les groupes, du plus proche au plus large, sur lesquels le tirage d'une traduction se rabat
    quand trop peu de modèles sont notés sur la paire `group` (`<source>-<cible>`) : les paires de la
    MÊME LANGUE CIBLE (`*-<cible>`), avant la note entière (décision 5 de Fabien, 2026-12-25 :
    traduire vers le polonais se juge d'abord sur ce que le modèle écrit en polonais). [] pour un
    groupe qui n'est pas une paire."""
    source, sep, target = str(group or '').partition('-')
    if not sep or not source or not target or ANY_SOURCE in group:
        return []
    return [f'{ANY_SOURCE}-{target}']


def group_label(group: str) -> str:
    """Le groupe d'items en clair : une paire telle quelle (`en-pl`), un repli sur la langue cible en
    toutes lettres (« vers pl, même langue cible ») — la prévision et la console le disent."""
    group = str(group or '')
    if group.startswith(f'{ANY_SOURCE}-'):
        return f'vers {group[len(ANY_SOURCE) + 1:]}, même langue cible'
    return group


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


def entry_task(model, eval_set: 'EvaluationSet') -> str:
    """La tâche sous laquelle `model` entre dans `eval_set`, '' s'il n'y entre par aucune : sa
    principale si l'ensemble la mesure, sinon la première tâche SECONDAIRE qu'il mesure (2026-12-24,
    `model_tasks` — un modèle de conversation qui traduit entre dans le banc de traduction)."""
    from wama.model_manager.models import canonical_task, model_tasks
    primary = model_task(model)
    if primary and primary in eval_set.tasks:
        return primary
    wanted = {canonical_task(t) for t in eval_set.tasks}
    return next((t for t in model_tasks(getattr(model, 'capabilities', None)) if t in wanted), '')


def _tasks_of(model_keys) -> frozenset:
    from wama.model_manager.models import AIModel
    return frozenset(t for t in (model_task(m) for m in AIModel.objects.filter(
        model_key__in=list(model_keys))) if t)


# ── les ensembles déjà mesurés ────────────────────────────────────────────────────────────────

def _bench_sets() -> List[EvaluationSet]:
    """Ce que le banc a rangé, groupé par (rangement, protocole, métrique, référence)."""
    from wama.common.models import ResultEvaluation
    from wama.common.services.model_coverage import MISS_METRIC_PREFIX
    from wama.model_manager.services.bench import (
        CANDIDATES, ENTRY_CANDIDATES, NIGHT_REPLAY, RECALL_APP, REPLAY, _class_candidates,
        benchmark_reference, protocol_task, replay_options,
    )

    rows = (ResultEvaluation.objects.filter(app=RECALL_APP, object_type__in=list(REPLAY))
            .exclude(model_key='').only('object_type', 'protocol', 'metric', 'reference_name',
                                        'model_key', 'detail'))
    groups: Dict[tuple, list] = defaultdict(list)
    for r in rows:
        groups[(r.object_type, r.protocol, r.metric, r.reference_name)].append(r)
    from wama.model_manager.services.model_evaluation import entry_durations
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
                candidates = frozenset(m.model_key for m in ENTRY_CANDIDATES.get(
                    protocol_key, CANDIDATES[protocol_key])(benchmark_reference(reference)))
            except Exception as e:
                reason = f"candidats illisibles : {type(e).__name__}: {e}"
        elif metric.startswith(MISS_METRIC_PREFIX):
            # La référence n'est plus lisible, mais la mesure dit la CLASSE qu'elle cherchait : sans elle, le
            # banc des plaques disait « manquants » les détecteurs de visages (2026-12-27).
            candidates = frozenset(m.model_key for m in _class_candidates(
                metric[len(MISS_METRIC_PREFIX):]))
        key = f'{BENCH}:{object_type}:{protocol}:{metric}:{reference}'
        seconds = durations.get(key)
        # La tâche d'un ensemble de banc est celle que son PROTOCOLE mesure quand il en nomme une
        # (2026-12-24) : celle des modèles mesurés disait « génération de texte » pour le banc de
        # traduction, dès qu'un modèle de conversation y avait été mesuré.
        task = protocol_task(protocol_key)
        sets.append(EvaluationSet(
            key=key, runner=BENCH,
            tasks=frozenset({task}) if task else _tasks_of(keys), models=keys,
            label=f'banc {REPLAY[object_type]} — {reference} ({metric}, {protocol})',
            protocol=REPLAY[object_type], benchmark=reference, limit=limit,
            threshold=threshold, reason=reason, candidates=candidates,
            object_type=object_type, recorded=protocol,
            night_only=NIGHT_REPLAY.get(protocol_key, ''),
            entry_seconds=statistics.median(seconds) if seconds else None))
    return sets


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


def _stopped_entry(surface: str, card) -> dict:
    """L'entrée d'une card qui n'a rien mesuré et ne tourne plus : son dernier échec DATÉ, lu du fait
    que le squelette écrit (`RunOutcome` `echec`) et de sa ligne d'exécution — un worker tombé n'écrit
    que la seconde. Ni l'un ni l'autre : elle n'est jamais partie, ou n'a laissé aucune trace."""
    from wama.common.models import JOB_FAILURE, RunOutcome
    from wama.common.services import process_runs
    from wama.common.utils.app_modes import surface_app
    fact = (RunOutcome.objects.filter(signal='echec', app=surface_app(surface),
                                      object_type=type(card).__name__, object_id=card.pk)
            .order_by('-occurred_at').values('occurred_at', 'detail').first())
    line = (process_runs.lines(card).filter(status=JOB_FAILURE, finished_at__isnull=False)
            .order_by('-finished_at').values('finished_at', 'error_message').first())
    told = []
    if fact:
        told.append((fact['occurred_at'], str((fact['detail'] or {}).get('erreur') or '')))
    if line:
        told.append((line['finished_at'], line['error_message']))
    told.sort(reverse=True)
    if not told:
        return {'card': card.pk, 'at': '', 'error': ''}
    return {'card': card.pk, 'at': told[0][0].isoformat(),
            'error': next((error for _at, error in told if error), 'échec')[:300]}


def _lot_sets() -> List[EvaluationSet]:
    """Les lots du compte d'évaluation de chaque surface évaluable, avec leur configuration de
    référence : celle que le plus de modèles distincts ont passée."""
    from django.db.models import JSONField, TextField

    from wama.common.models import (
        JOB_AWAITING_RESOURCES, JOB_FAILURE, JOB_PENDING, JOB_RUNNING, JOB_SUCCESS, ResultEvaluation,
        normalize_job_status,
    )
    from wama.common.services.result_evaluation import evaluable_surfaces, evaluation_spec
    from wama.common.utils.auto_model import is_auto, several_values
    from wama.common.utils.batch_common import batch_elements, batch_of, prefetch_batches, prefetch_elements
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.internal_quality import distinct_models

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
        model_of = distinct_models(set().union(*measured.values()))
        lots: Dict[int, object] = {}
        # Le lot de chaque card, puis les cards de chaque lot, en deux lectures par surface et sans leurs
        # résultats (2026-12-30) : lues une à une et entières, elles coûtaient 6,7 s à la page des mesures.
        attached = ('batch',) if any(f.name == 'batch' for f in element_model._meta.concrete_fields) else ()
        found = list(element_model.objects.filter(pk__in=list(measured)).only('pk', *attached))
        prefetch_batches(found)
        for card in found:
            lot = batch_of(card)
            if lot is not None:
                lots.setdefault(lot.pk, lot)
        prefetch_elements(lots.values(), element_model, skip=[
            f.name for f in element_model._meta.concrete_fields
            if isinstance(f, (JSONField, TextField)) and f.name not in (*spec.config_params, *model_fields)])
        for lot in lots.values():
            cards = list(batch_elements(lot, element_model))
            by_config: Dict[tuple, set] = defaultdict(set)
            first_card: Dict[tuple, int] = {}
            models, lot_measured, stopped = set(), set(), []
            # Une card EN ATTENTE attend son tour tant qu'une autre du lot avance (un lot lancé l'une
            # après l'autre) ; plus rien n'avance : elle n'est jamais partie.
            moving = any(normalize_job_status(getattr(c, 'status', '')) in
                         (JOB_RUNNING, JOB_AWAITING_RESOURCES) for c in cards)
            for card in cards:
                # Une valeur MULTIPLE (une liste, 2026-12-21) se compare comme un tuple.
                config = tuple(_hashable(getattr(card, p, None)) for p in spec.config_params)
                keys = measured.get(card.pk) or set()
                models |= keys
                lot_measured |= keys
                by_config[config] |= keys
                if keys:
                    first_card.setdefault(config, card.pk)
                # Une card posée et pas encore mesurée compte : on ne la repose pas. Échouée, ou jamais
                # partie, elle n'attend plus rien (2026-12-27 : 41 cards du compte d'évaluation tenaient
                # la place de leur modèle, que plus rien ne mesurait ni ne disait).
                asked = {str(one) for name in model_fields
                         # PLUSIEURS modèles demandés (2026-12-21) : chacun compte.
                         for one in (several_values(getattr(card, name, ''))
                                     or [getattr(card, name, '')])
                         if one and not is_auto(one)}
                status = normalize_job_status(getattr(card, 'status', JOB_SUCCESS))
                if keys or not (status == JOB_FAILURE or (status == JOB_PENDING and not moving)):
                    models |= asked
                else:
                    stopped.append((card, config, asked))
            # Un lot ne COMPARE une tâche qu'à partir de deux modèles mesurés (la règle du rang,
            # `internal_quality.internal_scores`) : un lot d'un seul modèle est un essai de
            # configurations (dégradations, modes de langue), pas une comparaison où entrer.
            per_task: Dict[str, set] = defaultdict(set)
            for m in AIModel.objects.filter(model_key__in=lot_measured):
                per_task[model_task(m)].add(model_of[m.model_key])
            compared = frozenset(t for t, seen in per_task.items() if t and len(seen) >= MIN_COMPARED)
            if not first_card or not compared:
                continue
            reference_config = max(first_card, key=lambda c: (len(by_config[c]), -first_card[c]))
            # Celles de la configuration de référence se RELANCENT ; une autre était un essai.
            broken = {name: _stopped_entry(surface, card) for card, config, asked in stopped
                      if config == reference_config for name in asked - models}
            # Les cards RÉUSSIES seules : une copie qui échoue garde la durée de sa card d'origine
            # (mesuré le 2026-12-21, lots 498 et 499 : trois échecs à 248 s et 3 458 s recopiés).
            durations = [float(c.processing_seconds) for c in cards
                         if (getattr(c, 'processing_seconds', 0) or 0) > 0
                         and normalize_job_status(getattr(c, 'status', '')) == JOB_SUCCESS]
            sets.append(EvaluationSet(
                key=f'{LOTS}:{surface}:{lot.pk}', runner=LOTS,
                tasks=compared, models=models, measured=frozenset(lot_measured), broken=broken,
                label=f'lot d’évaluation {surface} #{lot.pk} ({len(cards)} cards)',
                surface=surface, batch_id=lot.pk, reference_card=first_card[reference_config],
                entry_seconds=statistics.median(durations) if durations else None))
    return sets


def _tuning_sets() -> List[EvaluationSet]:
    """Un ensemble par réglage de moteur que WAMA mesure (`engine_tuning.register_tuning`) : y entre tout
    modèle installé dont ce réglage ne se déduit pas ; en est sorti celui dont le relevé vaut encore."""
    from wama.model_manager.services.engine_tuning import (settled, tunable_models, tuning_reference,
                                                           tunings)
    from wama.model_manager.services.model_evaluation import entry_durations
    sets = []
    for key, tuning in sorted(tunings().items()):
        path, reason = tuning_reference(tuning)
        rows = []
        if not reason:
            try:
                rows = tunable_models(tuning, path)
            except Exception as e:
                reason = f"candidats illisibles : {type(e).__name__}: {e}"
        set_key = f'{BENCH}:{key}:{tuning.benchmark}'
        seconds = entry_durations().get(set_key)
        sets.append(EvaluationSet(
            key=set_key, runner=BENCH, tasks=frozenset({tuning.task}),
            models={m.model_key for m in rows if settled(m, tuning)},
            label=f'réglage « {tuning.label} » — {tuning.benchmark}', protocol=key,
            benchmark=tuning.benchmark, object_type=key, recorded=tuning.benchmark, reason=reason,
            candidates=frozenset(m.model_key for m in rows), tuning=True,
            entry_seconds=statistics.median(seconds) if seconds else None))
    return sets


def awaited_tuning(model, eval_set: EvaluationSet, sets) -> str:
    """Le réglage que `model` attend avant d'entrer dans le lot `eval_set`, '' s'il n'en attend pas : celui
    d'un moteur de cette tâche, dû et rejouable. Un réglage en échec n'attend plus rien : le modèle se
    mesure à ce que son backend déclare."""
    if eval_set.runner != LOTS:
        return ''
    from wama.model_manager.services.model_evaluation import entry_of, held_by_the_machine
    for s in sets:
        if (s.tuning and s.replayable and s.tasks & eval_set.tasks
                and model.model_key in (s.candidates or ()) and model.model_key not in s.models):
            entry = entry_of(model, s)
            if not entry.get('error') or held_by_the_machine(entry):
                return s.label
    return ''


def evaluation_sets() -> List[EvaluationSet]:
    """Tous les ensembles déjà mesurés, lots et bancs, et les réglages de moteur à mesurer."""
    return _lot_sets() + _bench_sets() + _tuning_sets()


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
    """Le modèle peut-il entrer dans cet ensemble ? Il EXERCE une tâche que l'ensemble mesure
    (`entry_task`, principale ou secondaire depuis le 2026-12-24), et pour un lot l'app a un select
    de modèle qui la propose."""
    task = entry_task(model, eval_set)
    if not task:
        return False
    if eval_set.candidates is not None and model.model_key not in eval_set.candidates:
        return False
    if eval_set.runner == BENCH:
        from wama.model_manager.services.bench import recorded_protocol
        recorded = recorded_protocol(model, eval_set.object_type)
        if recorded is not None and recorded != eval_set.recorded:
            return False
    return eval_set.runner != LOTS or bool(field_for_task(eval_set.surface, task))


def noted_by_scale(sets) -> Dict[tuple, set]:
    """`{échelle d'un ensemble (`EvaluationSet.scale`): les modèles qui y ont une note, tous jeux compris}` —
    de quoi refuser une seconde mesure du même modèle (`model_evaluation.measured_elsewhere`). `sets` : TOUS
    les ensembles, un sous-ensemble ne verrait que ses notes. L'échelle d'un lot est sa surface, plus large
    que celle où la note se lit (métrique, protocole)."""
    noted: Dict[tuple, set] = defaultdict(set)
    for s in sets:
        noted[s.scale] |= s.models if s.measured is None else s.measured
    return noted


def missing_cells(model_keys=None, *, sets: Optional[List[EvaluationSet]] = None) -> List[dict]:
    """Les cases (modèle, ensemble) que rien n'a encore mesurées : `[{model, set, label,
    replayable, reason, no_engine}]`. `no_engine` : pourquoi WAMA ne sait pas exécuter ce modèle
    (`backends.manager.backend_missing`), '' s'il le sait — la case attend un moteur, pas une nuit.
    Sans `model_keys` : les modèles LOCAUX installés (un distant se mesure à la demande, il coûte un
    quota). Un modèle déjà noté là où il est servi ailleurs n'y manque pas : il lit cette note
    (`model_evaluation.measured_elsewhere`, 2026-12-27)."""
    from wama.common.backends.manager import backend_missing
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.cloud_models import served_elsewhere
    from wama.model_manager.services.model_evaluation import measured_elsewhere, recent_entry
    sets = evaluation_sets() if sets is None else sets
    if model_keys is None:
        from wama.model_manager.services.unused_models import installed_local_models
        models = list(installed_local_models())
    else:
        models = list(AIModel.objects.filter(model_key__in=list(model_keys)))
    noted = noted_by_scale(sets)
    twins = served_elsewhere([m.model_key for m in models], set().union(*noted.values()))
    cells = []
    for m in models:
        told = {scale: measured_elsewhere(m.model_key, keys, twins) for scale, keys in noted.items()}
        no_engine = None
        for s in sets:
            if m.model_key in s.models or told.get(s.scale) or not eligible(m, s):
                continue
            if no_engine is None:
                no_engine = backend_missing(m) or ''
            entry = recent_entry(m, s)
            awaited = awaited_tuning(m, s, sets)
            cells.append({'model': m.model_key, 'set': s.key, 'label': s.label,
                          'task': entry_task(m, s), 'no_engine': no_engine,
                          'replayable': s.replayable and not no_engine, 'reason': s.reason or no_engine or awaited,
                          'pending': entry is not None or bool(awaited), 'failed': (entry or {}).get('error', '')})
    return cells


def coverage() -> dict:
    """`{tâche: {ensembles, mesurés, manquants}}` — la couverture des mesures, par tâche."""
    from wama.model_manager.models import AIModel
    sets = evaluation_sets()
    cells = missing_cells(sets=sets)
    measured = {k for s in sets for k in s.models}
    rows = {m.model_key: m for m in AIModel.objects.filter(
        model_key__in=list(measured | {c['model'] for c in cells}))}
    out: Dict[str, dict] = {}

    def row(task):
        return out.setdefault(task, {'sets': 0, 'measured': set(), 'missing': set()})

    for s in sets:
        for task in s.tasks:
            row(task)['sets'] += 1
        if s.tuning:                      # un moteur réglé n'est pas un modèle noté
            continue
        # Sous la tâche par laquelle le modèle y est entré (`entry_task`) : un modèle de conversation
        # mesuré au banc de traduction compte pour la traduction (2026-12-24).
        for key in s.models:
            task = entry_task(rows[key], s) if key in rows else ''
            if task:
                row(task)['measured'].add(key)
    for c in cells:
        row(c['task'])['missing'].add(c['model'])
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


def entries() -> dict:
    """Les ensembles par clé — les fiches du registre `measures`."""
    return {s.key: {'runner': s.runner, 'tasks': sorted(s.tasks), 'models': len(s.models),
                    'label': s.label, 'replayable': s.replayable, 'reason': s.reason}
            for s in evaluation_sets()}
