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
TROIS DÉCLENCHEURS, UNE BRIQUE (décision de Fabien du 2026-12-19, n° 4) : l'installation fait
entrer le modèle AUSSITÔT (`queue_enrollment`), comme le bouton « Mesurer… » et l'outil de
l'assistant ; dans un lot, son select est posé à la main (un tirage manuel, jamais « auto »). La
nuit rattrape ce qui manque encore (`catch_up`) — une entrée en échec, un modèle installé avant :
chaque entrée due est DÉCLARÉE au planificateur des tests (`queued_work`), avec sa durée mesurée et
sa nuit d'échéance, et il lui donne sa place dans la nuit comme à un test (2026-12-22 ; jusque-là
une admission à part, `EntryBudget`, et une part fixe de plage). Un modèle évalué ne se réévalue
jamais : plus aucune case ne lui manque.

Best-effort : une entrée manquée se dit, ne lève pas.
"""
from __future__ import annotations

import logging
import statistics
from collections import defaultdict
from typing import Dict, List, Optional

from wama.common.catalog.measures import (
    LOTS, EvaluationSet, _evaluation_user, awaited_tuning, eligible, entry_task, evaluation_sets, field_for_task,
    missing_cells, model_task, noted_by_scale,
)

from .cloud_models import served_elsewhere

logger = logging.getLogger(__name__)

# ── le même modèle, déjà mesuré ailleurs ──────────────────────────────────────────────────────

#: Le refus AUTOMATIQUE de remesurer un modèle chez un second fournisseur, et ce qui le lève (Fabien,
#: 2026-12-27 : « un refus automatique, mais la possibilité de le faire par décision et choix explicite »).
#: Ce qu'un choix explicite change se dit avec lui : mesuré, le modèle ne lit plus que sa propre note.
MEASURED_ELSEWHERE_TEXT = ("déjà mesuré par « {holder} », le même modèle servi ailleurs : sa note "
                           "sert aussi ici. Le mesurer quand même se demande explicitement "
                           "(--remeasure) ; il ne lira plus alors que sa propre note")


def measured_elsewhere(model_key: str, measured, twins=None) -> str:
    """Parmi `measured` (les modèles qui ont une note sur une échelle, tous jeux compris), ceux qui sont LE
    MÊME modèle que `model_key` servi ailleurs (`cloud_models.served_elsewhere`), nommés ; ''
    sans jumeau mesuré, et pour un modèle qui a déjà SA note : la compléter n'en ajoute pas une seconde.
    `twins` : cette lecture déjà faite, par qui pose la question pour beaucoup de modèles."""
    measured = set(measured)
    if model_key in measured:
        return ''
    found = served_elsewhere([model_key], measured) if twins is None else twins
    return ', '.join(sorted(measured & set(found.get(model_key) or ())))


# ── l'entrée d'un modèle ──────────────────────────────────────────────────────────────────────

def _enter_lot(model, eval_set: EvaluationSet) -> dict:
    """Une card de plus dans le lot : la configuration de référence, ce modèle, lancée. Celle qu'il y
    a déjà et qui n'a rien mesuré (`EvaluationSet.broken`) est RELANCÉE, jamais doublée."""
    from wama import tool_api
    from wama.common.services.result_evaluation import evaluation_spec
    from wama.common.utils.preview_registry import PreviewRegistry

    user = _evaluation_user()
    surface = eval_set.surface
    start = getattr(tool_api, f'start_{surface}', None)
    if start is None:
        return {'error': f"aucun outil start_{surface}"}
    stopped = eval_set.broken.get(model.model_key)
    if stopped:
        # Tracée AVANT le ▶, comme un passage de banc : une card qui retombe sans rien écrire (worker
        # tué) serait relancée chaque nuit (relecture à neuf du 2026-12-27).
        note_entry(model.model_key, eval_set.key, after=stopped.get('error') or '')
        result = _started(start(user, stopped['card']), stopped['card'])
        if result.get('error'):
            note_entry(model.model_key, eval_set.key, result['error'])
        return result
    model_field = field_for_task(surface, entry_task(model, eval_set))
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
    return _started(start(user, new_id), new_id)


def _started(answer, card: int) -> dict:
    """L'issue du ▶ d'une card d'évaluation, telle que son outil la rend."""
    if isinstance(answer, dict) and answer.get('error'):
        return {'error': answer['error'], 'card': card}
    return {'card': card, 'started': True}


#: La trace d'une ENTRÉE posée dans un banc (revérification du 2026-12-19) : `extra_info` du modèle,
#: `{clé d'ensemble: {at, error}}`. Un passage de banc ne compte qu'une fois sa note rangée : sans
#: elle, une entrée en file ou en échec était remise en file à chaque nuit, à chaque installation
#: et à chaque clic, sans que rien ne dise l'échec.
ENTRIES_KEY = 'measure_entries'
#: Jours pendant lesquels une entrée posée n'est pas reposée (en file, ou en échec dit) — un échec du
#: MODÈLE ; ce que la machine a empêché se reprend sans délai (`held_by_the_machine`).
ENTRY_RETRY_DAYS = 7


def _unsettled(error) -> bool:
    """Ne dit pas s'il vient du modèle ou de la machine : `UNSETTLED`, et le délai d'un modèle local — carte
    chargée, ou modèle trop lent, qui se rejouait sans borne (relecture à neuf du 2026-12-28)."""
    from wama.common.services.process_supervision import UNSETTLED
    from wama.common.utils.network_retry import LOCAL_TIMEOUT_TEXT
    return bool(UNSETTLED.search(str(error or ''))) or LOCAL_TIMEOUT_TEXT in str(error or '')


def held_by_the_machine(entry: dict) -> bool:
    """L'échec de cette entrée vient-il d'ailleurs que du modèle (2026-12-28, Fabien : « pourquoi ne pas
    les faire passer dès que le GPU est disponible ») ? La carte occupée, une panne passagère
    (`process_supervision.failure_class`) : oui. Coupée avec son worker, mémoire de la carte épuisée,
    modèle local en délai, moteur pas encore servi : oui, une fois — reprise et retombée (`again`), c'est elle."""
    from wama.common.services.process_supervision import TRANSIENT, failure_class
    error = entry.get('own_error') or ''
    if _unsettled(error):
        return not entry.get('again')
    return bool(error) and failure_class(error) == TRANSIENT


def note_entry(model_key: str, set_key: str, error: str = '',
               seconds: Optional[float] = None, after: str = '') -> None:
    """Trace l'entrée de `model_key` dans `set_key` — posée (`error` vide) ou en échec ; `seconds` :
    la durée du passage FINI, que le budget de la nuit lit (`entry_durations`) ; `after` : l'échec de la
    card qu'on relance. Reprise après un échec qui ne dit pas d'où il vient, l'entrée le retient jusqu'à
    ce qu'elle finisse (`again`, `held_by_the_machine`)."""
    from django.db import transaction
    from django.utils import timezone
    from wama.model_manager.models import AIModel
    with transaction.atomic():
        model = AIModel.objects.select_for_update().filter(model_key=model_key).first()
        if model is None:
            return
        info = dict(model.extra_info or {})
        before = (info.get(ENTRIES_KEY) or {}).get(set_key) or {}
        trace = {'at': timezone.now().isoformat(), 'error': str(error or '')[:300]}
        if seconds:
            trace['seconds'] = round(float(seconds), 1)
        elif before.get('again') or _unsettled(before.get('error')) or _unsettled(after):
            trace['again'] = True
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


def entry_of(model, eval_set: EvaluationSet) -> dict:
    """L'entrée sans note de `model` dans `eval_set`, `{at, error, …}`, {} sans elle : la plus récente
    de la card échouée d'un lot (`EvaluationSet.broken`) et de la trace d'un passage de banc ou d'une
    card relancée (`note_entry`) ; muette, elle garde le dernier échec dit (`own_error` : le sien seul)."""
    stopped = eval_set.broken.get(model.model_key) or {}
    trace = ((getattr(model, 'extra_info', None) or {}).get(ENTRIES_KEY) or {}).get(eval_set.key) or {}
    latest = max(stopped, trace, key=lambda entry: str(entry.get('at') or ''))
    return dict(latest, error=latest.get('error') or stopped.get('error', ''),
                own_error=latest.get('error') or '', again=bool(trace.get('again'))) if latest else {}


def recent_entry(model, eval_set: EvaluationSet) -> Optional[dict]:
    """L'entrée de moins de `ENTRY_RETRY_DAYS` jours de `model` dans `eval_set`, ou None — None aussi
    quand la machine l'a empêchée (`held_by_the_machine`) : elle est due."""
    from datetime import timedelta
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime
    entry = entry_of(model, eval_set)
    at = parse_datetime(str(entry.get('at') or ''))
    if (at is None or timezone.now() - at > timedelta(days=ENTRY_RETRY_DAYS)
            or held_by_the_machine(entry)):
        return None
    return entry


def _enter_bench(model, eval_set: EvaluationSet, deadline=None, remeasure: bool = False) -> dict:
    """Un passage de banc en file ; `deadline` (l'échéance de la campagne de nuit) le BORNE : il ne
    part pas après elle, et un banc qui sait s'arrêter le fait avant elle (`bench.STOPS_AT_DEADLINE`)."""
    from wama.model_manager.tasks import replay_bench_task
    # L'échéance n'est passée que si elle existe : un worker qui sert encore le code d'avant reçoit
    # alors l'appel qu'il connaît (installation, bouton).
    bounded = {**({'deadline': deadline.isoformat()} if deadline else {}),
               **({'remeasure': True} if remeasure else {})}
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


#: Séparateur de l'identifiant d'une unité de travail (`work_id`) : ni une clé de modèle ni une clé
#: d'ensemble ne le portent (les deux portent des deux-points).
WORK_SEPARATOR = ' → '


def work_id(model_key: str, set_key: str) -> str:
    """L'identifiant d'une ENTRÉE à poser — l'unité de travail que le rattrapage déclare au
    planificateur des tests (`queued_work`) et qu'il reçoit, placée, de la campagne."""
    return f'{model_key}{WORK_SEPARATOR}{set_key}'


def queued_work(now=None) -> list:
    """Les entrées DUES, une `nightly_plan.Work` chacune — ce que le rattrapage met en file, dit au
    planificateur des tests (`Scenario.queued_work`), qui leur donne leur place dans la nuit comme
    à un test (2026-12-22, Fabien : « la plage de temps des tests d'évaluation doit être gérée
    automatiquement par le gestionnaire de l'ensemble des tests »).

    Sa durée : la durée MESURÉE d'une entrée de l'ensemble (`EvaluationSet.entry_seconds`), sinon
    rien — le planificateur prend alors la médiane des autres (`nightly_plan.queued_work`). Sa nuit
    d'échéance : l'installation du modèle, ou la fin du délai de reprise d'une entrée en échec
    (`ENTRY_RETRY_DAYS`, aucun délai pour ce que la machine a empêché). Un banc qui sait s'arrêter
    (`bench.STOPS_AT_DEADLINE`) se REPREND d'une nuit à l'autre : il prend ce qui reste (décision C8).
    Une case en attente (posée, ou en échec récent) n'est pas due ; une case non rejouable non plus."""
    from datetime import timedelta
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime
    from wama.common.services.nightly_plan import Work
    from wama.model_manager.models import AIModel
    from wama.model_manager.services.bench import stops_at_deadline
    sets = {s.key: s for s in evaluation_sets()}
    cells = [c for c in missing_cells(sets=list(sets.values()))
             if c['replayable'] and not c['pending']]
    models = {m.model_key: m for m in AIModel.objects.filter(
        model_key__in={c['model'] for c in cells})}
    today = timezone.localdate(now or timezone.now())
    units = []
    for cell in cells:
        model, eval_set = models.get(cell['model']), sets[cell['set']]
        since = timezone.localdate(model.created_at) if getattr(model, 'created_at', None) else today
        entry = entry_of(model, eval_set)
        failed_at = parse_datetime(str(entry.get('at') or ''))
        if failed_at is not None:
            wait = 0 if held_by_the_machine(entry) else ENTRY_RETRY_DAYS
            since = max(since, timezone.localdate(failed_at + timedelta(days=wait)))
        seconds = eval_set.entry_seconds
        units.append(Work(work_id(cell['model'], eval_set.key),
                          None if seconds is None else seconds / 60.0, min(since, today),
                          resumable=stops_at_deadline(eval_set.protocol), last=bool(eval_set.night_only)))
    return units


def enroll(model_key: str, *, dry_run: bool = False, limit: int = 0,
           sets: Optional[List[EvaluationSet]] = None, deadline=None,
           remeasure: bool = False, retry: bool = False) -> dict:
    """Fait ENTRER `model_key` dans chaque ensemble de sa tâche qui ne l'a pas encore mesuré.
    Rend `{model, entered: [...], skipped: [...]}` ; `dry_run` : ce qui serait fait, sans geste ;
    `limit` : au plus autant d'entrées, 0 = toutes ; `deadline` : l'échéance de la campagne de
    nuit — sans elle, un banc joué la nuit seulement (`night_only`) est laissé à la nuit, et dit
    (`at_night`). Un modèle déjà noté là où il est servi ailleurs est écarté, et dit
    (`measured_on`, `measured_elsewhere`) — sauf `remeasure`, le choix explicite. `retry` : une
    personne le DEMANDE — ce qui a échoué se rejoue sans attendre `ENTRY_RETRY_DAYS` (sa cause a pu
    être corrigée) ; une entrée en file, jamais."""
    from wama.model_manager.models import AIModel
    model = AIModel.objects.filter(model_key=model_key).first()
    if model is None:
        return {'model': model_key, 'error': 'modèle inconnu du catalogue'}
    entered, skipped = [], []
    from wama.common.backends.manager import backend_missing
    no_engine = backend_missing(model) or ''
    sets = evaluation_sets() if sets is None else sets
    noted = noted_by_scale(sets)
    for s in sets:
        if model_key in s.models or not eligible(model, s):
            continue
        if limit and len(entered) >= limit:
            break
        holder = '' if remeasure else measured_elsewhere(model_key, noted[s.scale])
        if holder:
            skipped.append({'set': s.key, 'label': s.label, 'measured_on': holder,
                            'reason': MEASURED_ELSEWHERE_TEXT.format(holder=holder)})
            continue
        if no_engine or not s.replayable:
            skipped.append({'set': s.key, 'label': s.label, 'reason': no_engine or s.reason})
            continue
        if s.night_only and deadline is None:
            skipped.append({'set': s.key, 'label': s.label, 'at_night': True,
                            'reason': s.night_only})
            continue
        entry = recent_entry(model, s)
        if entry is not None and not (retry and entry.get('error')):
            skipped.append({'set': s.key, 'label': s.label, 'pending': True,
                            'reason': (f"échec du {entry['at'][:10]} : {entry['error']}"
                                       if entry.get('error')
                                       else f"entrée posée le {entry['at'][:10]}, en attente")})
            continue
        awaited = awaited_tuning(model, s, sets)
        if awaited:
            skipped.append({'set': s.key, 'label': s.label, 'pending': True,
                            'reason': f'attend le {awaited}'})
            continue
        if dry_run:
            entered.append({'set': s.key, 'label': s.label, 'dry_run': True})
            continue
        try:
            outcome = (_enter_lot(model, s) if s.runner == LOTS
                       else _enter_bench(model, s, deadline, remeasure))
        except Exception as e:
            logger.warning('[measures] entrée de %s dans %s : %s', model_key, s.key, e,
                           exc_info=True)
            outcome = {'error': f'{type(e).__name__}: {e}'}
        target = skipped if outcome.get('error') else entered
        target.append({'set': s.key, 'label': s.label, **outcome})
    return {'model': model_key, 'task': model_task(model), 'entered': entered, 'skipped': skipped}


#: Entrées posées au plus par un rattrapage lancé HORS d'une nuit planifiée (`catch_up` sans
#: `work`, à la main) : un plafond de sûreté — un modèle de transcription entre dans une vingtaine
#: de lots de réunions ; la première nuit en aurait posé environ 150 (mesuré le 2026-12-19). Une
#: nuit planifiée pose ce que le plan a placé (`work`) : c'est son temps qui borne.
NIGHTLY_ENTRIES = 20


def settle_lots() -> None:
    """Réconcilie les cards « en cours » du compte d'évaluation (`process_control.reconcile_queue_of`) :
    chaque compte le fait en ouvrant sa file, celui-ci n'en ouvre aucune. Appelée au DÉPART de la
    campagne (`nightly_plan.start_if_due`), jamais depuis elle : la preuve demande que tous les workers
    répondent, et le sien se tait pendant qu'il la joue ; et le plan compte alors ce qu'elle libère."""
    from wama.common.services.result_evaluation import evaluable_surfaces
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.process_control import reconcile_queue_of
    user = _evaluation_user()
    for surface in evaluable_surfaces() if user is not None else ():
        element_model = PreviewRegistry.get_model(surface)
        if element_model is not None:
            reconcile_queue_of(element_model, user, wait=True)


def catch_up(budget: int = NIGHTLY_ENTRIES, deadline=None, work=None) -> dict:
    """Le RATTRAPAGE : fait entrer les modèles locaux installés dans les ensembles rejouables où ils
    manquent. `work` : les entrées que le planificateur des tests a placées cette nuit
    (`queued_work`, reçues de la campagne, `ctx['work']`) — elles seules sont posées, dans l'ordre
    du plan ; sans plan, un ordre stable (clé de modèle), au plus `budget` entrées, les bancs joués
    la nuit seulement en dernier. `deadline` : l'échéance de la campagne — elle borne les passages,
    et ouvre ceux qui ne se jouent que la nuit (`EvaluationSet.night_only`).
    Rend `{entered, models, errors, not_replayable, no_engine, failed, left, later}` ; `no_engine` : les
    modèles que WAMA ne sait pas exécuter ; `later` : les entrées dues que le plan n'a pas placées,
    laissées aux nuits suivantes."""
    sets = evaluation_sets()
    cells = missing_cells(sets=sets)
    open_cells = [c for c in cells if c['replayable'] and not c['pending']]
    entered, errors, touched = 0, [], []

    def enter(key, group, limit=0):
        nonlocal entered, errors
        result = enroll(key, limit=limit, sets=group, deadline=deadline)
        if result.get('entered'):
            touched.append(key)
        entered += len(result.get('entered') or [])
        errors += [f"{key}{WORK_SEPARATOR}{s['label']} : {s['error']}"
                   for s in result.get('skipped') or [] if s.get('error')]

    if work is not None:
        by_key = {s.key: s for s in sets}
        for unit in work:
            key, _sep, set_key = str(unit).partition(WORK_SEPARATOR)
            if set_key in by_key:
                enter(key, [by_key[set_key]])
        later = max(len(open_cells) - len(work), 0)
    else:
        keys = sorted({c['model'] for c in open_cells})
        # Les ensembles joués la nuit seulement (`night_only`, le banc du code) en DERNIER : un
        # passage y tient le worker GPU jusqu'à l'échéance (revérification du 2026-12-21).
        for group in ([s for s in sets if not s.night_only], [s for s in sets if s.night_only]):
            for key in keys:
                if entered >= budget or not group:
                    break
                enter(key, group, budget - entered)
        later = 0
    touched = list(dict.fromkeys(touched))
    return {'entered': entered, 'models': touched, 'errors': errors,
            'not_replayable': sorted({c['label'] for c in cells
                                      if not c['replayable'] and not c['no_engine']}),
            'no_engine': sorted({c['model'] for c in cells if c['no_engine']}),
            # Les entrées des jours passés en ÉCHEC : dites chaque nuit, reposées après le délai.
            'failed': sorted(f"{c['model']} → {c['label']} : {c['failed']}"
                             for c in cells if c['failed']),
            'left': max(len(open_cells) - entered, 0),
            # Laissées à la nuit suivante faute de temps avant l'échéance.
            'later': later}


#: Minutes entre un empêchement de la machine et sa reprise : la carte ou le service ont le temps de revenir,
#: et une panne qui dure ne relance pas la même entrée à chaque battement.
HELD_RETRY_MIN = 60


def resume_held(now=None) -> dict:
    """Remet en file, DE JOUR COMME DE NUIT, ce que la machine a empêché (`held_by_the_machine`) il y a plus de
    `HELD_RETRY_MIN` minutes : sans elle, une entrée due attendait la campagne de la nuit suivante (2026-12-28,
    Fabien : « pourquoi ne pas les faire passer dès que le GPU est disponible »). Au palier des mesures, après
    toute personne. Le reste — un modèle neuf, un échec du modèle — garde sa place à la nuit.
    Battement `resume-held-measures`. Rend `{entered: [identifiants], errors}`."""
    from datetime import timedelta
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime
    from wama.model_manager.models import AIModel
    settle_lots()                       # une card coupée avec son worker est « en cours » jusque-là
    latest = (now or timezone.now()) - timedelta(minutes=HELD_RETRY_MIN)
    sets = {s.key: s for s in evaluation_sets()}
    cells = [c for c in missing_cells(sets=list(sets.values())) if c['replayable'] and not c['pending']]
    models = {m.model_key: m for m in AIModel.objects.filter(model_key__in={c['model'] for c in cells})}
    entered, errors = [], []
    for cell in cells:
        entry = entry_of(models[cell['model']], sets[cell['set']])
        at = parse_datetime(str(entry.get('at') or ''))
        if at is None or at > latest or not held_by_the_machine(entry):
            continue
        result = enroll(cell['model'], sets=[sets[cell['set']]])
        entered += [work_id(cell['model'], e['set']) for e in result.get('entered') or []]
        errors += [f"{work_id(cell['model'], s['set'])} : {s['error']}"
                   for s in result.get('skipped') or [] if s.get('error')]
    if entered or errors:
        logger.info('[measures] reprises : %s ; en erreur : %s', entered, errors)
    return {'entered': entered, 'errors': errors}


def queue_enrollment(keys, retry: bool = False) -> list:
    """Met en file l'entrée IMMÉDIATE des modèles `keys` — l'installation, le bouton « Mesurer… »,
    l'outil de l'assistant ; `retry` : ces deux-là, une demande explicite (`enroll`). Best-effort,
    comme le banc tiers."""
    keys = [k for k in (keys or []) if k]
    if not keys:
        return []
    try:
        from wama.model_manager.tasks import enroll_models_task
        enroll_models_task.delay(keys, **({'retry': True} if retry else {}))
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


#: Combien de temps la file globale garde les durées mesurées des bancs : elle se relit à chaque sondage.
DURATIONS_CACHE_S = 300


def bench_queue_entry(protocol, benchmark, model_key, *_, entry: str = '', deadline: str = '', **__) -> tuple:
    """`(titre, secondes ou None, arrêt ou None)` d'une mesure dans la file (`global_queue.register_system_task`) : le
    modèle, ce qu'il passe, et la durée MESURÉE d'une entrée de ce banc quand il y en a une."""
    from django.core.cache import cache
    from django.utils.dateparse import parse_datetime
    from wama.model_manager.models import AIModel, ModelTask
    from wama.model_manager.services.bench import stops_at_deadline
    from wama.model_manager.services.code_bench import CODE_FIX_TASK
    from wama.model_manager.services.engine_tuning import tunings
    durations = cache.get_or_set('model_manager:entry_durations', lambda: dict(entry_durations()),
                                 DURATIONS_CACHE_S)
    seconds = durations.get(entry)
    name = (AIModel.objects.filter(model_key=model_key).values_list('name', flat=True).first()
            or model_key)
    task = {**dict(ModelTask.choices), CODE_FIX_TASK: 'correction de code',
            **{key: tuning.label.lower() for key, tuning in tunings().items()}}.get(protocol, protocol)
    return (f'Mesure de {name} : {task} ({benchmark})', statistics.median(seconds) if seconds else None,
            parse_datetime(deadline) if deadline and stops_at_deadline(protocol) else None)
