"""
Celery tasks for Model Manager.

Provides background sync capabilities and periodic tasks.
"""

import logging
from celery import shared_task

logger = logging.getLogger(__name__)

#: Verrou de la synchro complète du catalogue (une seule à la fois) et sa durée de vie maximale.
SYNC_RUNNING_KEY = 'model_manager_sync_running'
SYNC_RUNNING_TTL = 3600


@shared_task(bind=True, name='model_manager.sync_models')
def sync_models_task(self, clean: bool = False):
    """
    Background task to sync models.
    Can be scheduled via Celery Beat for periodic sync.

    Args:
        clean: If True, mark models not found as unavailable

    Returns:
        Dict with sync results

    UNE SEULE À LA FOIS (2026-10-11) : mesuré ce jour, jusqu'à quatre synchros simultanées sur le
    worker default (7 à 36 min chacune, disque saturé). Une synchro qui en trouve une autre en
    cours s'arrête — celle qui tourne rendra le même catalogue. Le verrou expire seul (1 h) si un
    worker meurt en pleine synchro.
    """
    from django.core.cache import cache

    from .services.model_sync import get_sync_service

    if not cache.add(SYNC_RUNNING_KEY, self.request.id or 'running', timeout=SYNC_RUNNING_TTL):
        logger.info("Model sync skipped: another sync is running")
        return {'success': True, 'skipped': 'running', 'added': 0, 'updated': 0, 'removed': 0,
                'errors': []}
    try:
        logger.info("Starting background model sync")
        result = get_sync_service().full_sync(remove_missing=clean)
    finally:
        cache.delete(SYNC_RUNNING_KEY)

    logger.info(
        f"Model sync complete: +{result.added}, ~{result.updated}, -{result.removed}"
    )

    return {
        'success': result.success,
        'added': result.added,
        'updated': result.updated,
        'removed': result.removed,
        'errors': result.errors[:10] if result.errors else [],
    }


@shared_task(name='model_manager.register_cloud_key')
def register_cloud_key_task(key_id: int, instance: bool = False):
    """Le catalogue suit les modèles qu'une clé d'API vient d'ouvrir (`cloud_models.
    register_open_models`) — la partie longue de l'enregistrement d'une clé au profil, sortie de
    la requête le 2026-10-02 (plus de deux minutes, page sans retour). `instance` : la clé est
    celle de l'instance (page Sources externes, 2026-10-07), pas celle d'un utilisateur."""
    from wama.accounts.models import InstanceApiKey, UserApiKey
    from .services.cloud_models import register_open_models
    row = (InstanceApiKey if instance else UserApiKey).objects.filter(pk=key_id).first()
    if row is None:                      # clé retirée entre-temps : rien à ranger
        return {'registered': False}
    register_open_models(row)
    return {'registered': True, 'source': row.source, 'open_models': len(row.open_models or [])}


@shared_task(name='model_manager.follow_apps_in_corpus')
def follow_apps_in_corpus_task(model_key: str):
    """Les manifestes d'app SUIVENT un modèle installé, désinstallé ou remplacé
    (`manifests.corpus.follow_apps`, 2026-11-02) — hors de la requête du geste."""
    from wama.common.manifests.corpus import follow_apps
    return {'model': model_key, 'apps': follow_apps(model_key)}


@shared_task(name='model_manager.refresh_cloud_keys')
def refresh_cloud_keys_task(source: str = ''):
    """Sonde NOCTURNE des fournisseurs cloud : relit les modèles ouverts à chaque clé d'API posée
    (`cloud_models.refresh_all_keys`). Sans elle, un modèle publié après l'enregistrement de la
    clé n'existait jamais pour WAMA (2026-10-04 : listes figées au 18/09, Claude Opus 5.5 absent).
    `source` : un seul fournisseur, quand l'un d'eux vient de répondre « modèle inconnu »
    (`cloud_models.note_unknown_model`, 2026-12-02)."""
    from .services.cloud_models import refresh_all_keys
    summary = refresh_all_keys(source)
    if summary['added'] or summary['removed'] or summary['errors']:
        logger.info("[cloud_models] sonde nocturne : %s", summary)
    return summary


@shared_task(name='model_manager.sync_ollama')
def sync_ollama_models():
    """
    Periodic task to check Ollama models status.
    Run this less frequently as it calls external service.

    Returns:
        Dict with sync count
    """
    from .models import AIModel, ModelSource, ModelType
    from .services.model_registry import ModelRegistry
    from django.utils import timezone

    logger.info("Checking Ollama models")

    try:
        # Use registry to discover Ollama models
        registry = ModelRegistry()
        registry._models.clear()
        registry._discover_ollama_models()

        ollama_models = {
            k: v for k, v in registry._models.items()
            if k.startswith('ollama:')
        }

        # Sync to database
        synced = 0
        for model_key, model_info in ollama_models.items():
            obj, created = AIModel.objects.update_or_create(
                model_key=model_key,
                defaults={
                    'name': model_info.name,
                    'model_type': ModelType.LLM,
                    'source': ModelSource.OLLAMA,
                    'description': model_info.description or '',
                    'ram_gb': model_info.ram_gb or 0,
                    'is_downloaded': True,
                    'is_available': True,
                    'last_synced_at': timezone.now(),
                    'extra_info': model_info.extra_info or {},
                }
            )
            synced += 1

        logger.info(f"Synced {synced} Ollama models")
        return {'synced': synced}

    except Exception as e:
        logger.error(f"Error syncing Ollama models: {e}")
        return {'error': str(e), 'synced': 0}


@shared_task(name='model_manager.refresh_ollama_residency')
def refresh_ollama_residency_task():
    """
    Rafraîchit au gouverneur la résidence de l'OLLAMA HÔTE (`/api/ps` → registre VRAM).

    POURQUOI UNE TÂCHE À PART (2026-09-14) : cette résidence n'était actualisée que par la
    synchro du catalogue, planifiée toutes les 2 h, alors qu'une ligne du registre expire au
    bout d'1 h. Un modèle gardé par Ollama plus d'une heure redevenait invisible, et un modèle
    chargé entre deux synchros ne l'était jamais. Lecture HTTP seule — aucun chargement.
    """
    from .services.model_registry import ModelRegistry
    return {'residents': ModelRegistry.refresh_ollama_residency()}


@shared_task(name='model_manager.persist_measured_vram')
def persist_measured_vram_task():
    """
    Rend au CATALOGUE les empreintes VRAM MESURÉES au chargement (2026-09-14).

    Le gouverneur les recueille dans TOUS les process (`_wrap_load` →
    `resource_governor.record_measured_vram`), service TTS compris, qui n'a pas d'ORM. Cette
    tâche les résout vers leur clé catalogue et les écrit dans `AIModel.extra_info['vram_measured']`
    — SANS toucher `vram_gb`, déclarée ou estimée, que chaque synchro réécrit. Aucun chargement.
    """
    from .services.model_sync import get_sync_service
    return {'persistees': get_sync_service().persist_measured_vram()}


@shared_task(name='model_manager.persist_model_usage')
def persist_model_usage_task():
    """
    Rend au CATALOGUE le dernier USAGE de chaque modèle (`AIModel.last_used_at`, 2026-12-06).

    Le gouverneur note chaque détention et chaque usage dans tous les process
    (`resource_governor.seen_models`) ; cette tâche les résout vers leur clé catalogue. C'est le
    signal « sans usage depuis » de `unused_models`. Aucun chargement.
    """
    from .services.model_sync import get_sync_service
    return {'written': get_sync_service().persist_model_usage()}


@shared_task(name='model_manager.flag_unused_models')
def flag_unused_models_task():
    """
    Relève les modèles locaux que plus rien n'utilise dans WAMA et les PROPOSE à la désinstallation
    (`unused_models.flag`, 2026-12-06) — une proposition dans la supervision, qu'un administrateur
    valide ou refuse ; rien n'est désinstallé ici. Tirages simulés en lecture seule, aucun chargement.
    """
    from .services.unused_models import flag
    return flag()


@shared_task(name='model_manager.enroll_models')
def enroll_models_task(keys, retry: bool = False):
    """
    Fait ENTRER des modèles dans les mesures déjà en place de leur tâche (`WAMA_QUALITE §10.13`,
    M2) : une card de plus dans chaque lot d'évaluation, un passage de plus de chaque banc rangé
    (`services/model_evaluation.enroll`). Ne calcule rien lui-même : les cards partent dans la file de
    leur app, les bancs sur la file GPU (`replay_bench_task`) — d'où la file `default`.
    """
    from .services.model_evaluation import enroll
    return [enroll(key, retry=retry) for key in (keys or [])]


@shared_task(name='model_manager.resume_held_measures')
def resume_held_measures_task():
    """
    Reprend les mesures que la MACHINE a empêchées (carte occupée, worker coupé, service absent), sans attendre
    la nuit (`services/model_evaluation.resume_held`). Ne calcule rien lui-même — d'où la file `default`.
    """
    from .services.model_evaluation import resume_held
    return resume_held()


@shared_task(bind=True, name='model_manager.replay_bench')
def replay_bench_task(self, protocol: str, benchmark: str, model_key: str, limit: int = 0,
                      threshold=None, entry: str = '', deadline: str = '', remeasure: bool = False,
                      room_gb: float = 0.0):
    """
    Rejoue UN protocole du banc pour UN modèle, rangé (`bench.replay`) : l'entrée d'un modèle dans un
    banc déjà passé. Calcul GPU : file `gpu`, palier bas, derrière tout traitement d'utilisateur.
    Chaque passage apprend aussi la vitesse du modèle (`eta_estimator.record_run`). `entry` : la clé
    de l'ensemble où il entre — un échec y est TRACÉ (`model_evaluation.note_entry`), dit par la nuit.
    `deadline` (ISO) : l'échéance de la campagne qui l'a posé (C8, 2026-12-21) — passée, le passage
    ne part pas ; un banc qui sait s'arrêter (`bench.STOPS_AT_DEADLINE`) le fait avant elle. Dans les deux cas son entrée est oubliée
    (`model_evaluation.forget_entry`) : la nuit suivante le reprend. `remeasure` : le choix explicite de
    mesurer un modèle déjà mesuré chez un autre fournisseur (`bench.run_bench`). Une carte occupée n'est
    pas un échec du modèle (2026-12-28) : le passage attend sa place (`task_skeleton.wait_for_the_card`),
    et part dès qu'elle vient, après tout traitement d'une personne ; la carte épuisée en plein calcul, il repart une fois
    en demandant la place qui a manqué (`room_gb`). Commencé, il s'arrête entre deux éléments dès qu'une personne
    attend la carte, et se remet en file derrière elle (`task_skeleton.TurnToGive`, 2026-12-29).
    """
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    import time

    from wama.common.services.resource_governor import celery_priority_for, release_cached_vram
    from wama.common.utils.task_skeleton import (
        WAIT_RETRIES_UNLIMITED, TurnToGive, card_refusal, oom_room_gb, wait_for_the_card)

    from .services.bench import replay
    from .services.model_evaluation import forget_entry, note_entry
    until = parse_datetime(deadline) if deadline else None
    if until is not None and timezone.now() >= until:
        held = card_refusal(self)         # la carte ne pouvait toujours pas : dit, et dû dès la nuit suivante
        if entry and held:
            note_entry(model_key, entry, held)
        elif entry:
            forget_entry(model_key, entry)
        return [{'model': model_key, 'error': held or None, 'deferred': True}]
    wait_for_the_card(self, model_key, room_gb)
    started = time.monotonic()
    turn = None if self.request.called_directly else TurnToGive(until)
    try:
        measures = replay(protocol, benchmark, model_key, limit=limit, threshold=threshold,
                          deadline=turn or until, **({'remeasure': True} if remeasure else {}))
    except Exception as e:
        measures = [{'model': model_key, 'error': f'{type(e).__name__}: {e}'}]
    release_cached_vram()
    # Refusé parce que son jumeau a été mesuré entre-temps (deux entrés ensemble) : pas un échec.
    if entry and measures and all(m.get('measured_on') for m in measures):
        forget_entry(model_key, entry)
        return [{'model': m['model'], 'error': None, 'measured_on': m['measured_on']} for m in measures]
    if turn and turn.given and any(m.get('unfinished') for m in measures):
        raise self.retry(countdown=0, max_retries=WAIT_RETRIES_UNLIMITED,
                         priority=celery_priority_for('_measure_replay'))
    failed = '; '.join(str(m['error']) for m in measures if m.get('error'))
    missing = 0.0 if room_gb or self.request.called_directly else oom_room_gb(failed)
    if missing:
        raise self.retry(kwargs={**(self.request.kwargs or {}), 'room_gb': missing}, countdown=5,
                         max_retries=WAIT_RETRIES_UNLIMITED)
    if entry and (failed or not measures):
        note_entry(model_key, entry, failed or "le banc n'a rien rendu")
    elif entry and any(m.get('unfinished') for m in measures):
        forget_entry(model_key, entry)
    elif entry:
        # Fini : sa durée est la mesure d'une entrée dans ce banc, que lit le planificateur de la
        # nuit (`model_evaluation.queued_work`, 2026-12-22). Fini en plusieurs nuits, il vaut tout son
        # calcul (`inference_s`, réponses reprises comprises), pas sa dernière nuit.
        note_entry(model_key, entry, seconds=max(
            time.monotonic() - started, sum(float(m.get('inference_s') or 0) for m in measures)))
    # Le moteur réglé (ou son réglage en échec, dit), ses lots d'évaluation ne l'attendent plus.
    from .services.engine_tuning import tunings
    if entry and protocol in tunings() and not any(m.get('unfinished') for m in measures):
        from .services.model_evaluation import queue_enrollment
        queue_enrollment([model_key])
    return [{'model': m.get('model'), 'error': m.get('error'),
             'unfinished': m.get('unfinished') or 0} for m in measures]


@shared_task(name='model_manager.flag_unused_libraries')
def flag_unused_libraries_task():
    """
    Relève les librairies que plus rien n'exige dans un environnement et les PROPOSE au retrait
    (`unused_libraries.flag`, 2026-12-08), et SIGNALE les environnements dont plus aucun modèle n'a
    besoin — des lignes de la supervision, qu'un administrateur tranche ; rien n'est retiré ici.
    Lecture des venvs et du code, aucun chargement.
    """
    from .services.unused_libraries import flag
    return flag()


@shared_task(name='model_manager.check_library_updates')
def check_library_updates_task():
    """MISES À JOUR des librairies (multi-venv, étape 4 — accord de Fabien du 2026-12-08) : la version
    que PyPI publie, simulée dans chaque environnement où la librairie se déclare, PROPOSÉE à la
    supervision ; rien n'est installé sans un administrateur (`library_updates`)."""
    from .services.library_updates import check
    return check()


@shared_task(name='model_manager.persist_weights')
def persist_weights_task():
    """
    Rend au CATALOGUE le POIDS PAR COMPOSANT des modèles installés (2026-09-19, décision A).

    Lu dans les fichiers du snapshot (`local_inventory` → `components_for_spec`), jamais en
    chargeant ; écrit dans `AIModel.extra_info['weights']` — SANS toucher `vram_gb`. Le geste
    suit déjà chaque synchro complète ; la tâche rattrape ce qu'une synchro n'a pas vu (un
    snapshot complété après coup) et ne refait rien tant que la signature ne bouge pas.
    Lecture disque + ORM, aucun GPU, aucune requête sauf pour un dépôt frère déclaré qui change.
    """
    from .services.model_sync import get_sync_service
    return {'written': get_sync_service().persist_weights()}


#: Clé de cache partagée entre la tâche (écrit l'avancement) et la vue de progression
#: (le lit). Passer par le cache plutôt que par l'AsyncResult permet de retrouver un
#: backup en cours après un simple F5 sur la page — le navigateur n'a plus le task_id.
BACKUP_ALL_CACHE_KEY = 'model_manager:backup_all_models'
BACKUP_ALL_TTL = 24 * 3600


@shared_task(bind=True, name='model_manager.backup_all_models')
def backup_all_models_task(self, overwrite: bool = False):
    """
    Sauvegarde globale AI-models/models/ → espace distant (incrémentale, sens unique).

    Ne supprime JAMAIS rien côté distant : celui-ci est une archive cumulative (il garde
    les formats d'origine que le local a pu retirer après conversion).

    Opération de plusieurs minutes à plusieurs heures selon le delta : d'où la tâche
    Celery. L'avancement est publié dans le cache Django (Redis) sous
    BACKUP_ALL_CACHE_KEY, lu par api_backup_models_progress.
    """
    from wama.common.services.mirror_sync import run_mirror_job

    from .services.remote_backup import get_backup_service

    # Publication de l'avancement, journalisation et gestion d'échec : `run_mirror_job`
    # (brique commune). Cette tâche ne décrit plus que CE qu'elle sauvegarde.
    return run_mirror_job(
        lambda progress_cb: get_backup_service().backup_all_models(
            overwrite=overwrite, progress_cb=progress_cb,
        ),
        cache_key=BACKUP_ALL_CACHE_KEY,
        task_id=self.request.id,
        label='backup_models',
        ttl=BACKUP_ALL_TTL,
    )


@shared_task(name='model_manager.backup_db')
def backup_db_task(keep: int = 10, dump: str = ''):
    """
    Sauvegarde quotidienne de la base (pg_dump) + copie NAS. Planifiée par Celery beat.

    Pendant PLANIFIÉ du bouton « Backup DB » (`api_backup_db`) et de
    `manage.py backup_db`, qui restent les entrées À LA DEMANDE. Toute la logique
    (dump, copie distante, rotation `keep` des deux côtés, vérification de taille)
    vit dans la commande : on l'APPELLE, on ne la réimplémente pas.

    Motif (2026-08-10) : la brique existait depuis le 27/07 mais n'était câblée à
    AUCUN ordonnanceur — ni cron, ni systemd, ni beat, ni tâche Windows. Résultat
    mesuré : un seul dump, celui du 29/07, alors que l'hôte a subi 7 coupures
    d'alimentation entre-temps.

    Queue `default` : pg_dump est CPU/IO pur, jamais de GPU — la règle « pas de job
    GPU nocturne » (crashs hôte) reste respectée.

    Une copie distante manquée rend le passage INCOMPLET (`success: False`) : le dump local est bon,
    et `redo` dit de le recopier (`dump`) — le refaire à chaque relance chasserait les plus anciens
    de la rotation.
    """
    from io import StringIO

    from django.core.management import call_command
    from django.core.management.base import CommandError

    from .management.commands.backup_db import Command

    out, command = StringIO(), Command()
    try:
        call_command(command, keep=keep, dump=dump, stdout=out, stderr=out)
    except CommandError as exc:
        # Une copie distante tronquée laisse un dump local valide : incomplet, pas en échec.
        # Sinon, pg_dump est absent ou en échec : aucune sauvegarde du tout → échec Celery.
        if not command.remote_error:
            logger.error("[backup_db] échec : %s", exc)
            raise

    report = out.getvalue().strip()
    logger.info("[backup_db] %s", report.replace("\n", " | "))
    if command.remote_error:
        return {'success': False, 'errors': [command.remote_error], 'report': report,
                'redo': {'dump': command.dump_name}}
    return {'success': True, 'report': report}


#: Avancement d'une installation de candidat de prospection — clé PAR modèle (deux
#: installations peuvent coexister), lue par `api_prospect_install_progress`. Même motif
#: que BACKUP_ALL_CACHE_KEY : le cache survit au F5 (le navigateur perd le task_id).
INSTALL_CACHE_PREFIX = 'model_manager:prospect_install:'
INSTALL_TTL = 6 * 3600

#: Avancement de la passe d'évaluation LLM des candidats (confiance).
ASSESS_CACHE_KEY = 'model_manager:assess_proposed'
ASSESS_TTL = 6 * 3600


def _install_meter(publier, row, install_id):
    """La mesure de l'avancement d'une installation (`InstallMeter`), publiée au cache de la clé
    avec son NOM et son ÉVÉNEMENT (`install_id`, ce que lisent la card du model manager et la ligne
    de l'échange) — sur le poids que la garde d'espace a compté (`install_weight_gb`)."""
    from .services.model_installer import InstallMeter, install_weight_gb
    try:
        expected_gb = install_weight_gb(row)
    except Exception:
        logger.debug("[install] poids attendu illisible pour %s", row.model_key, exc_info=True)
        expected_gb = None
    return InstallMeter(
        lambda state: publier('RUNNING', dict(state, name=row.name, install_id=install_id)),
        expected_bytes=expected_gb * 1024 ** 3 if expected_gb else None)


def _download_token(user_id):
    """Jeton du téléchargement : celui de la personne qui l'a lancé (`user_id`), l'instance
    sinon — `accounts.api_keys.download_token`. La clé est relue ici, jamais passée en argument
    d'une tâche (elle serait écrite en clair dans le courtier)."""
    from django.contrib.auth import get_user_model

    from wama.accounts.api_keys import download_token
    user = get_user_model().objects.filter(pk=user_id).first() if user_id else None
    return download_token(user, 'huggingface')


@shared_task(bind=True, name='model_manager.install_proposed')
def install_proposed_task(self, model_key: str, user_id=None):
    """
    Installe un candidat de prospection Ollama EN TÂCHE DE FOND — remplace le corps
    synchrone de `api_prospect_install` (2026-08-18). Motif : un pull de 18 Go dans la
    requête dépassait le timeout du proxy Apache → le navigateur recevait une page HTML
    d'erreur pendant que le worker continuait en aveugle, et un re-clic ouvrait une
    requête CONCURRENTE au lieu de rejoindre celle en cours.

    La garde d'espace disque reste dans la VUE (réponse immédiate 507/force) ; ici on
    n'exécute que la séquence longue (`install_candidate`), en publiant l'avancement
    du pull (avec %) dans le cache Redis.
    """
    from wama.common.utils.task_progress import publier_progression

    from .models import AIModel
    from .services.model_installer import install_candidate, install_owner

    cache_key = INSTALL_CACHE_PREFIX + model_key
    # L'identifiant de la tâche se LIT ICI, une fois : `self.request` ne vaut que dans le fil de la
    # tâche, et la mesure d'un téléchargement publie depuis le sien (`InstallMeter.measuring`). Relu à
    # chaque appel, il y valait None — la lecture de l'avancement (`progression_en_cours`) ne pouvait
    # plus confirmer la tâche vivante et rendait la card « en attente, 0 % » tout le téléchargement
    # (mesuré le 2026-12-09 sur VibeVoice-ASR-HF : 13 % publiés, 0 % lus).
    task_id = self.request.id

    def publier(state: str, payload: dict):
        publier_progression(cache_key, task_id, state, payload, INSTALL_TTL)

    from .services.install_history import notify_end, resumed

    # Journal DATÉ (calendrier, couche « Installations ») : l'événement ouvert à la DEMANDE, avec
    # sa voie, est repris ici — la tâche ne reçoit aucun argument de plus (`install_history`).
    with resumed('model', model_key) as outcome:
        install_id = outcome.event_id
        cand = AIModel.objects.filter(model_key=model_key, is_proposed=True).first()
        if not cand:
            publier('FAILURE', {'error': 'Candidat introuvable (déjà installé ou rejeté ?)',
                                'install_id': install_id})
            outcome.update({'ok': False, 'error': 'Candidat introuvable'})
            return {'ok': False, 'error': 'Candidat introuvable'}

        name = cand.name
        meter = _install_meter(publier, cand, install_id)
        meter.say('démarrage…')
        try:
            # `owner` : le modèle qui naît revient à qui l'installe, sauf un admin (ROADMAP §29).
            res = install_candidate(cand, meter=meter, token=_download_token(user_id),
                                    owner=install_owner(user_id))
        except Exception as exc:
            logger.exception("[install_proposed] échec inattendu pour %s", model_key)
            failure = {'ok': False, 'error': f"{type(exc).__name__}: {exc}"}
            publier('FAILURE', dict(failure, name=name, install_id=install_id))
            notify_end(user_id, install_id, name, failure)
            raise
        outcome.update(res)
    publier('SUCCESS' if res.get('ok') else 'FAILURE', dict(res, name=name, install_id=install_id))
    notify_end(user_id, install_id, name, res)
    logger.info("[install_proposed] %s → %s", model_key,
                'installé' if res.get('ok') else res.get('error'))
    return res


@shared_task(bind=True, name='model_manager.install_catalog')
def install_catalog_task(self, model_key: str, user_id=None):
    """
    Installe un modèle DU CATALOGUE (non téléchargé, platform_ref + install_dir déclarés) — le
    pendant de `install_proposed_task` pour les modèles d'app (2026-08-27, cas
    musicgen-melody). Spec dérivé côté serveur (`spec_for_catalog_row`), même cache de
    progression que les candidats → l'UI réutilise le même suivi.
    """
    from wama.common.utils.task_progress import publier_progression

    from .models import AIModel
    from .services.model_installer import install_from_spec, spec_for_catalog_row

    cache_key = INSTALL_CACHE_PREFIX + model_key
    task_id = self.request.id       # lu dans le fil de la tâche (cf. `install_proposed_task`)

    def publier(state: str, payload: dict):
        publier_progression(cache_key, task_id, state, payload, INSTALL_TTL)

    from .services.install_history import notify_end, resumed

    with resumed('model', model_key) as outcome:        # cf. install_proposed_task
        install_id = outcome.event_id
        model = AIModel.objects.filter(model_key=model_key, is_proposed=False).first()
        if model is None:
            publier('FAILURE', {'error': 'Modèle introuvable au catalogue',
                                'install_id': install_id})
            outcome.update({'ok': False, 'error': 'Modèle introuvable'})
            return {'ok': False, 'error': 'Modèle introuvable'}
        spec = spec_for_catalog_row(model)
        if spec is None:
            publier('FAILURE', {'error': "Ce modèle ne déclare pas d'emplacement d'installation "
                                         "(platform_ref/install_dir) — installation au premier usage "
                                         "seulement.", 'name': model.name,
                                'install_id': install_id})
            outcome.update({'ok': False, 'error': 'spec non dérivable'})
            return {'ok': False, 'error': 'spec non dérivable'}

        name = model.name
        meter = _install_meter(publier, model, install_id)
        meter.say(f"téléchargement {spec['ref']}…")
        try:
            # Sans `owner` : un modèle DÉCLARÉ par une app est système, qui que soit l'installeur.
            res = install_from_spec(spec, token=_download_token(user_id), meter=meter)
        except Exception as exc:
            logger.exception("[install_catalog] échec inattendu pour %s", model_key)
            failure = {'ok': False, 'error': f"{type(exc).__name__}: {exc}"}
            publier('FAILURE', dict(failure, name=name, install_id=install_id))
            notify_end(user_id, install_id, name, failure)
            raise
        outcome.update(res)
    told = {k: v for k, v in res.items() if k != 'provenance'}
    publier('SUCCESS' if res.get('ok') else 'FAILURE', dict(told, name=name, install_id=install_id))
    notify_end(user_id, install_id, name, res)
    logger.info("[install_catalog] %s → %s", model_key,
                'installé' if res.get('ok') else res.get('error'))
    return told


#: L'état d'un geste sur une LIBRAIRIE (plan, installation, retrait), par clé du registre — publié
#: par `library_action_task`, relu par la page des librairies (2026-11-08).
LIBRARY_CACHE_PREFIX = 'model_manager:library_action:'

#: Ce que la tâche dit pendant qu'elle travaille, par geste.
LIBRARY_ACTION_STEPS = {
    'plan': 'simulation de l’installation (pip --dry-run)…',
    'install': 'installation par pip, puis patches du venv rejoués…',
    'reinstall': 'réinstallation par pip (reconstruite, sans cache), puis patches du venv rejoués…',
    'uninstall': 'retrait par pip, puis patches du venv rejoués…',
    'settle': 'mesure des contraintes de la mise à jour (librarian, pip --dry-run)…',
}


@shared_task(bind=True, name='model_manager.library_action')
def library_action_task(self, key: str, action: str, user_id=None, via: str = ''):
    """
    Un geste sur une librairie du registre, demandé par `model_installer.request_library_action`
    (bouton de la page des librairies, outil de l'assistant). Exécute des pilotes EXISTANTS, jamais
    un chemin à lui : ceux de la ligne de commande — `install_library` (plan ou installation) et
    `uninstall_library`, dont allowlist, pin exact, contraintes, journal daté et patches rejoués
    sont les gardes — et, pour « Chercher les contraintes » d'une mise à jour, la mesure du rôle
    `librarian` (`library_updates.settle`), qui simule sans rien installer.
    """
    from django.contrib.auth import get_user_model
    from django.core.cache import cache

    from wama.common.utils.task_progress import publier_progression

    from .services.library_updates import settle
    from .services.model_installer import install_library, uninstall_library

    # L'ENVIRONNEMENT visé (multi-venv, 2026-12-06) vient de la DEMANDE, qui l'a publié avec son « en
    # attente » : il n'entre pas dans le message de la file, qu'un worker pas encore relancé
    # refuserait (argument inconnu). Absent : l'environnement que la librairie déclare.
    environment = str((cache.get(LIBRARY_CACHE_PREFIX + key) or {}).get('environment') or '')

    task_id = self.request.id       # lu dans le fil de la tâche (cf. `install_proposed_task`)

    def publier(state: str, payload: dict):
        publier_progression(LIBRARY_CACHE_PREFIX + key, task_id, state,
                            dict(payload, library=key, action=action, environment=environment),
                            INSTALL_TTL)

    publier('RUNNING', {'status': LIBRARY_ACTION_STEPS.get(action, action)})
    try:
        if action == 'uninstall':
            res = uninstall_library(key, apply=True, via=via, environment=environment)
        elif action == 'settle':
            user = get_user_model().objects.filter(pk=user_id).first() if user_id else None
            res = settle(key, environment, user=user)
        else:
            # L'avancement d'une construction de venv (liens, pip, sonde) se publie en route.
            # « Réinstaller » : la même installation, réécrite (`--reinstall` de la ligne de commande).
            res = install_library(key, apply=action in ('install', 'reinstall'), via=via,
                                  environment=environment,
                                  progress=lambda status: publier('RUNNING', {'status': status}),
                                  **({'reinstall': True} if action == 'reinstall' else {}))
    except Exception as exc:
        logger.exception("[library_action] %s %s : échec inattendu", action, key)
        publier('FAILURE', {'ok': False, 'error': f"{type(exc).__name__}: {exc}"})
        raise
    publier('SUCCESS' if res.get('ok') else 'FAILURE', res)
    logger.info("[library_action] %s %s → %s", action, key,
                'ok' if res.get('ok') else res.get('error'))
    return res


@shared_task(name='model_manager.recover_updates')
def recover_updates_task():
    """Les environnements qu'une mise à jour TUÉE a laissés à moitié écrits, remis à leurs versions d'avant ;
    les administrateurs en sont prévenus. Envoyée au démarrage d'un worker (`celery.py`)."""
    from .services.environment_builder import recover_updates
    done = recover_updates()
    if done:
        from wama.common.utils.notifications import notify_admins
        notify_admins(
            'environment_update_interrupted', "Mise à jour d'un environnement interrompue",
            '\n'.join(f"« {environment} » : " + (f"⚠ n'a pas pu être remis à ses versions d'avant ({left}) ; ses "
                                                 "tâches attendent" if left else "revenu à ses versions d'avant ; "
                                                 "l'installation est à redemander")
                      for environment, left in done.items()))
    return done


@shared_task(name='model_manager.measure_release_classes')
def measure_release_classes_task(key: str, names):
    """La mesure de la version publiée de la librairie `key` qui porterait les classes `names` d'un
    modèle (`library_updates.update_for_classes` : sa roue lue, puis sa simulation) — demandée par la
    route d'un modèle (`request_classes_measure`), qui la relit ensuite sans réseau. Rend le verrou."""
    from django.core.cache import cache

    from .services.library_updates import CLASSES_MEASURE_PREFIX, update_for_classes
    try:
        res = update_for_classes(key, names)
    finally:
        cache.delete(CLASSES_MEASURE_PREFIX + key)
    logger.info("[release_classes] %s %s → %s", key, names,
                {k: res.get(k) for k in ('release', 'defines')} | {'marks': sorted(res.get('marks') or {})})
    return {'release': res.get('release'), 'defines': res.get('defines'),
            'environments': sorted(res.get('marks') or {})}


#: Avancement de la mesure de PERFORMANCE (bancs tiers) — pendant de ASSESS_CACHE_KEY.
BENCH_CACHE_KEY = 'model_manager:sync_benchmarks'
BENCH_TTL = 6 * 3600


@shared_task(bind=True, name='model_manager.sync_benchmarks')
def sync_benchmarks_task(self, keys=None, cache: str = 'refresh'):
    """
    Mesure de PERFORMANCE du catalogue par bancs TIERS (Artificial Analysis + Arena).

    `keys` (2026-10-10) : les seuls modèles qu'on vient d'INSTALLER (`queue_benchmarks`), lus
    sur le cache des sources (`cache='read'`) ; sans `keys`, tout le catalogue, sources relues et
    cache rafraîchi (bouton, prospection, synchro planifiée). Seule une synchro COMPLÈTE publie
    son avancement à l'écran : celle d'une installation n'écrase pas celle du bouton.

    ⚠ À NE PAS CONFONDRE avec `assess_proposed_task` — c'est la confusion qui a coûté à
    Fabien des semaines de blocage (2026-08-31) : le seul bouton de l'écran, « Évaluer la
    confiance », déclenche le JURY LLM, qui charge un modèle sur l'Ollama hôte et fait
    tomber la machine (montée VRAM, cf. `INFRA_WSL_VS_WINDOWS`). La mesure de performance,
    elle, n'avait **aucun déclencheur d'écran** — d'où « je n'ai jamais pu compléter une
    recherche benchmark ». Or elle est **purement RÉSEAU** : API Artificial Analysis + jeu
    Arena sur HuggingFace, aucun GPU, aucun modèle chargé. D'où la file `default`.

    Les trois indicateurs restent DISTINCTS (cf. `WAMA_APP_GENERATION_ROUTE §F4b`) :
    confiance de la PROPOSITION (jury), complexité d'INTÉGRATION, performance TIERCE (ici).
    """
    from wama.common.utils.task_progress import publier_progression

    from .services.benchmark_sync import SourceUnavailable, synchronize

    task_id = self.request.id       # lu dans le fil de la tâche (cf. `install_proposed_task`)

    def publier(state: str, payload: dict):
        if keys is None:
            publier_progression(BENCH_CACHE_KEY, task_id, state, payload, BENCH_TTL)

    publier('RUNNING', {'status': 'interrogation des bancs tiers…'})
    try:
        r = synchronize(dry_run=False, keys=keys, cache=cache)
    except SourceUnavailable as exc:
        # Pas un échec : aucune source joignable (clé absente / réseau) — même sémantique
        # que le code retour 3 de la commande, qui vaut SKIP côté nocturne.
        publier('SUCCESS', {'status': 'aucune source joignable', 'skipped': True,
                            'reason': str(exc)})
        return {'ok': True, 'skipped': True, 'reason': str(exc)}
    except Exception as exc:
        logger.exception("[sync_benchmarks] échec")
        publier('FAILURE', {'error': f"{type(exc).__name__}: {exc}"})
        raise

    summary = {'ok': True, 'matched': len(r['matched']),
              'unmatched': len(r['unmatched']),
              'without_identity': len(r['without_identity']),
              'inversions': len(r['inversions']),
              'unavailable': sorted(r['unavailable']),
              'without_category': r['without_category']}
    publier('SUCCESS', summary)
    logger.info("[sync_benchmarks] %s", summary)
    return summary


@shared_task(bind=True, name='model_manager.assess_proposed')
def assess_proposed_task(self, max_assess: int = 10, chainer: bool = True):
    """
    Passe d'évaluation LLM des candidats de prospection `new` (confiance) — déclenchée
    sur ACTION EXPLICITE uniquement (bouton « Évaluer la confiance » / CLI
    `assess_models --proposed`), JAMAIS auto depuis le 2026-08-19 (crash hôte, pattern
    « Ollama hôte enchaîné »). Gouvernée : routée file `gpu` --pool=solo palier `basse`
    (settings.CELERY_TASK_ROUTES) → sérialisée derrière les traitements utilisateur ;
    la passe elle-même passe par le gouverneur (garde `effective_free_gb` + réservation,
    cf. `assess_proposed`). Incrémentale : `max_assess` candidats par passe.

    CHAÎNAGE AUTOMATIQUE (2026-08-19, demande Fabien) : tant qu'il reste des candidats sans
    confiance, la passe suivante est RÉ-ENFILÉE. Un seul clic suffit donc à traiter la file
    entière, sans revenir aux 6 clics qu'imposait le lot de 10.

    ⚠ POURQUOI RÉ-ENFILER PLUTÔT QUE BOUCLER DANS LA TÂCHE. Fabien a raison sur la VRAM :
    la passe est séquentielle, un seul modèle chargé, boucler n'en consommerait pas plus.
    Le vrai enjeu est la FILE : le worker `gpu` est en `--pool=solo`, donc une tâche qui
    tourne 30 min immobilise le seul exécutant GPU et un traitement utilisateur (palier
    supérieur) attend la fin. En ré-enfilant, le worker se libère entre deux lots : la file
    reprend la main, la garde de ressources est réévaluée, et un échec ne perd qu'un lot.

    Arrêts du chaînage — jamais de boucle folle :
      • plus de candidat sans confiance (`remaining == 0`) ;
      • aucun verdict obtenu (`assessed == 0`, agents injoignables) — sinon on ré-enfilerait
        indéfiniment une passe qui n'avance pas ;
      • passe REPORTÉE par le gouverneur (GPU occupé) : on s'arrête et on le dit.
    """
    from wama.common.utils.task_progress import publier_progression

    from .services.prospect_agents import assess_proposed

    task_id = self.request.id       # lu dans le fil de la tâche (cf. `install_proposed_task`)

    def publier(p, state='RUNNING'):
        publier_progression(ASSESS_CACHE_KEY, task_id, state, p, ASSESS_TTL)

    try:
        res = assess_proposed(max_assess=max_assess, progress=publier)
    except Exception as exc:
        logger.exception("[assess_proposed] échec de la passe")
        publier({'error': str(exc)}, state='FAILURE')
        raise

    restants = res.get('remaining') or 0
    suite = bool(chainer and restants and res.get('assessed') and not res.get('deferred'))
    if suite:
        # L'état RESTE `RUNNING` : l'UI ne doit pas annoncer « terminé » alors que le lot
        # suivant est déjà en file (le poller s'arrêterait au premier lot).
        publier(dict(res, chained=True), state='RUNNING')
        assess_proposed_task.apply_async(
            kwargs={'max_assess': max_assess, 'chainer': True}, countdown=5)
        logger.info("[assess_proposed] lot terminé (%s évalué(s)), %s restant(s) — "
                    "passe suivante enfilée", res.get('assessed'), restants)
    else:
        publier(res, state='SUCCESS')
    return res


@shared_task(name='model_manager.update_loaded_status')
def update_loaded_status_task(model_key: str, is_loaded: bool):
    """
    Update the loaded status of a model.
    Called when models are loaded/unloaded.

    Args:
        model_key: The model identifier
        is_loaded: Whether the model is loaded

    Returns:
        Dict with success status
    """
    from .services.model_sync import get_sync_service

    sync_service = get_sync_service()
    success = sync_service.update_loaded_status(model_key, is_loaded)

    return {'success': success, 'model_key': model_key, 'is_loaded': is_loaded}
