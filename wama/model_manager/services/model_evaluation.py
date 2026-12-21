"""
LA POLITIQUE D'ÉVALUATION DES MODÈLES — qui ENTRE dans les mesures déjà en place, quand, dans quel
ordre et dans quel temps (`WAMA_QUALITE.md §10.13`, M2-M3 ; décisions de Fabien du 2026-12-19 et
du 2026-12-21).

Décision de Fabien du 2026-12-21 : *tout ce qui tient à l'évaluation des modèles va au model
manager* ; le CONTRAT des mesures — les ensembles déjà mesurés, leur tâche, les cases manquantes —
reste au catalogue commun (`common/catalog/measures.py`, domicile décidé le 2026-11-29 : le Lab et
Data en déclarent aussi). Ce module en est la politique, déplacée mot pour mot du catalogue :

UN MODÈLE ENTRE DANS LES MESURES EXISTANTES (`enroll`) — « un banc d'évaluation déjà en place
pourrait simplement faire entrer le nouveau modèle dans le(s) lot(s) d'évaluation déjà existant(s) » :
  • dans un lot : la configuration de référence du lot est dupliquée par le geste commun (⧉), son
    select de modèle changé, puis lancée — par les outils de l'assistant, comme un utilisateur ;
  • dans un banc : un passage du protocole pour ce seul modèle, file GPU au palier bas
    (`model_manager.replay_bench`).
ÉVALUER DANS LA DURÉE (2026-12-21) : seuls les modèles qui ENTRENT dans WAMA sont évalués
systématiquement — l'installation les marque (`request_measure`), la nuit les fait entrer en premier
(`entry_order`), autant que le temps mesuré de chaque entrée tient avant l'échéance de la campagne
(`EntryBudget`, `catch_up`). Un modèle évalué ne se réévalue jamais : plus aucune case ne lui manque.
Le bouton « Mesurer… » et l'outil de l'assistant restent immédiats (`queue_enrollment`).

Best-effort : une entrée manquée se dit, ne lève pas.
"""
from __future__ import annotations

import logging
from collections import defaultdict
from typing import Dict, List, Optional

from wama.common.catalog.measures import (
    LOTS, EvaluationSet, _evaluation_user, eligible, evaluation_sets, field_for_task,
    missing_cells, model_task,
)

logger = logging.getLogger(__name__)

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
