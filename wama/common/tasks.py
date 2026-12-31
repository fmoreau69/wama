"""
Tâches Celery transverses (app `common`).
"""
import logging

from celery import shared_task

logger = logging.getLogger(__name__)


#: Clé de cache partagée entre la tâche (écrit l'avancement) et la vue de progression
#: (le lit). Passer par le cache plutôt que par l'AsyncResult permet de retrouver une
#: sauvegarde en cours après un simple F5 — le navigateur n'a plus le task_id.
#: Même motif que `model_manager.tasks.BACKUP_ALL_CACHE_KEY`, clé DISTINCTE : les deux
#: sauvegardes peuvent tourner en même temps sans écraser mutuellement leur avancement.
BACKUP_MEDIA_CACHE_KEY = 'common:backup_media'
BACKUP_MEDIA_TTL = 24 * 3600


@shared_task(bind=True, name='common.backup_media')
def backup_media_task(self, overwrite: bool = False):
    """
    Miroir incrémental des médias utilisateurs vers l'espace distant. Quotidien (beat)
    et à la demande (bouton « Backup Médias »).

    SENS UNIQUE : rien n'est jamais supprimé à distance — le dossier `~Archives` du NAS,
    qui n'existe pas en local, est préservé par construction (voir `media_backup`).

    Enchaînée AVANT la purge de rétention (`beat_chain`) : les médias sur le point d'expirer
    sont ainsi archivés avant disparition, ce qui est précisément l'intérêt d'un distant
    cumulatif.
    """
    from wama.common.services.media_backup import backup_all_media
    from wama.common.services.mirror_sync import run_mirror_job

    return run_mirror_job(
        lambda progress_cb: backup_all_media(overwrite=overwrite, progress_cb=progress_cb),
        cache_key=BACKUP_MEDIA_CACHE_KEY,
        task_id=self.request.id,
        label='backup_media',
        ttl=BACKUP_MEDIA_TTL,
    )


@shared_task(name='common.backup_config')
def backup_config_task(keep: int = 10):
    """
    Sauvegarde des secrets d'installation (`.env`) vers le NAS. Quotidienne.

    Pas d'enveloppe `run_mirror_job` ici, et c'est volontaire : il s'agit d'un fichier de
    quelques kilo-octets, sans avancement à afficher — lui coller une barre de progression
    et une clé de cache serait de la cérémonie sans usage.

    Ne fait rien tant que le contenu n'a pas changé (comparaison SHA-256), donc la tâche est
    quasi gratuite les jours où `.env` est stable.
    """
    from wama.common.services.config_backup import backup_config

    result = backup_config(keep=keep)
    if result['errors']:
        logger.warning("[backup_config] %s", result['errors'])
    return {**result, 'success': not result['errors']}


#: Les sauvegardes qui gardent ce que la purge efface : des fichiers de `media/` et des lignes de la base.
#: Une copie de modèles ou de configuration incomplète ne la retient pas (relecture à neuf du 2026-12-28).
PURGE_NEEDS = ('backup-media-daily', 'backup-db-daily')


@shared_task(name='common.retry_backups')
def retry_backups_task():
    """Refait les sauvegardes de la nuit qui n'ont pas abouti, avant la purge (entrée beat
    `retry-backups-daily`, `beat_chain.redo_incomplete`). Ce qui manque encore après les relances se dit
    aux administrateurs ; la purge qui en dépend attend, et le dit elle-même (`PURGE_NEEDS`)."""
    from wama.common.services.beat_chain import redo_incomplete
    from wama.common.services.calendar import BEAT_WINDOWS

    result = redo_incomplete('retry-backups-daily')
    if result['redone']:
        logger.info("[retry_backups] rattrapées : %s", ', '.join(result['redone']))
    if result['missing']:
        from wama.common.utils.notifications import notify_admins
        lines = [f"{BEAT_WINDOWS[step]['label']} : {lack}" for step, lack in result['missing'].items()]
        logger.error("[retry_backups] toujours incomplètes : %s", ' | '.join(lines))
        notify_admins('backup_incomplete',
                      f"{len(lines)} sauvegarde(s) incomplète(s) cette nuit",
                      f"Après {result['rounds']} relance(s), il manque encore :\n" + '\n'.join(lines)
                      + "\n\nLe reste de la nuit continue. La sauvegarde repart d'elle-même la nuit suivante, ou "
                        "depuis le gestionnaire de modèles une fois la cause levée.")
    return result


@shared_task(name='common.enrich_prompt_at_ingest')
def enrich_prompt_at_ingest_task(app_label, model_name, pk):
    """
    Enrichit le prompt d'un objet DÈS SON DÉPÔT — pour TOUTE app, sans code par app.

    Déclenchée par le récepteur générique ([[prompt_ingest]]) sur les modèles dont l'app déclare
    `enrich=True` dans `PROMPT_TARGETS`. Les champs traités viennent de la DÉCLARATION.

    ASYNCHRONE volontairement : la passe LLM coûte ~1,3 s à chaud mais ~12 s à froid — inacceptable
    dans la requête HTTP de dépôt. La card apparaît tout de suite, le prompt enrichi arrive juste
    après. Si la tâche de traitement démarre avant, la pipeline l'enrichit au lancement : il n'y a
    pas de fenêtre où un prompt non enrichi partirait.

    Tâche LÉGÈRE et SANS GPU (une passe Ollama, pas une génération) → ne prend pas le verrou de
    ressources et ne bloque pas la file.
    """
    from django.apps import apps as django_apps

    from wama.common.utils.app_metadata import enrich_instance_prompts

    try:
        model = django_apps.get_model(app_label, model_name)
        obj = model.objects.get(pk=pk)
    except Exception as exc:
        logger.debug(f"[prompt_ingest] {app_label}.{model_name}#{pk} introuvable ({exc})")
        return {'enriched': [], 'reason': 'introuvable'}

    # Course avec un lancement immédiat : si le traitement est parti, la pipeline s'en charge —
    # ne pas réécrire le prompt sous ses pieds.
    if getattr(obj, 'status', 'PENDING') not in ('PENDING', '', None):
        return {'enriched': [], 'reason': f"statut {getattr(obj, 'status', '?')}"}

    from wama.common.services.protection_context import scope
    with scope(obj):
        done = enrich_instance_prompts(app_label, obj, user=getattr(obj, 'user', None))
    return {'enriched': done}


@shared_task(name='common.make_playback_copy')
def make_playback_copy_task(rel):
    """Copie de LECTURE d'une vidéo que le navigateur ne lit pas (`video_compat`, 2026-10-06) ou,
    depuis le 2026-11-18, d'un audio qu'il ne positionne pas juste — l'original reste intact pour
    les traitements. Mise en file par le récepteur générique à l'import ; CPU seul (ffmpeg), jamais
    la file GPU. Idempotente : une copie à jour n'est pas refaite, un média lisible et
    positionnable n'en reçoit pas (`video_compat.copy_verdict`)."""
    from wama.common.utils.video_compat import make_playback_copy
    return make_playback_copy(rel)


@shared_task(name='common.propose_text_edits')
def propose_text_edits_task(surface_id, pk, field, instruction, start=None, end=None):
    """Une consigne donnée dans une page d'édition, devenue propositions (`text_proposals`,
    2026-12-04). Modèle de langage local : la file GPU, devant les passes de fond — l'utilisateur
    attend devant la page."""
    from wama.common.services import text_proposals
    return text_proposals.run_request(surface_id, pk, field, instruction, start, end)


@shared_task(name='common.place_outputs')
def place_outputs_task(app_label, model_name, pk):
    """Dépose les sorties d'une card auprès de son fichier d'entrée (`output_placement`, 2026-12-02).
    Demandée par le squelette commun à la réussite ; copie de fichiers, jamais la file GPU. Un dépôt
    en échec est DIT au propriétaire — la card, elle, reste réussie."""
    from django.apps import apps
    from wama.common.services.output_placement import place
    item = apps.get_model(app_label, model_name).objects.filter(pk=pk).first()
    if item is None or getattr(item, 'status', 'SUCCESS') != 'SUCCESS':
        return None                      # supprimée ou relancée entre-temps : la relance redemandera
    done = place(item)
    if done and done['error']:
        from wama.common.utils.batch_views import element_label
        from wama.common.utils.notifications import notify_in_app
        notify_in_app([item.user], 'outputs_not_placed',
                      f"Sorties non déposées : {element_label(item) or f'{app_label} #{pk}'}",
                      body=f"La copie vers votre dossier connecté a échoué ({done['error']}). Les "
                           f"résultats restent dans WAMA, au téléchargement de la card.",
                      app=app_label, item=item)
    return done


@shared_task(name='common.write_protected_files')
def write_protected_files_task():
    """Récrit la liste des fichiers protégés que lit le crochet des sessions de développement
    (`services/protected_files.py`). Lecture de la base, aucune card touchée."""
    from django.core.cache import cache

    from wama.common.services.protected_files import write_list
    from wama.common.services.protection import READING_LIST_ASKED, forget_the_dead
    cache.delete(READING_LIST_ASKED)              # une protection posée d'ici la fin en demande une autre
    forget_the_dead()
    return write_list()


@shared_task(name='common.copy_connected_inputs')
def copy_connected_inputs_task(surface, nature, pk, user_id):
    """Copie dans WAMA les fichiers de dossier connecté d'un élément ou d'un lot qu'on vient de partager,
    la case cochée dans la modale (`sharing.copy_in_background`, décision de Fabien du 2026-12-22 : en
    tâche de fond — un lot de plusieurs Go ne tient pas une requête). Copie de fichiers, jamais la file
    GPU ; le propriétaire est prévenu de la fin. Idempotente : ce qui est déjà copié n'est plus pointé."""
    from wama.common.services.sharing import copy_in_background
    return copy_in_background(surface, nature, pk, user_id)


@shared_task(name='common.follow_original')
def follow_original_task(links):
    """Les versions de ces liens reçoivent ce que leur originale a de neuf (mode « Modification »,
    `fork_follow.changed`, 2026-12-28) : au-delà de la première, hors de la requête de qui l'a
    changée. Lectures et écritures en base, jamais la file GPU. Idempotente."""
    from wama.common.services.fork_follow import _caught_up
    for link in links:
        _caught_up(link)


@shared_task(name='common.make_dense_peaks')
def make_dense_peaks_task(rel):
    """PICS FINS de l'onde d'un média (`waveform.make_dense_peaks`, 2026-10-21) — ceux que lit
    l'onde zoomée d'une page, rangés au dossier caché comme la copie de lecture. CPU seul
    (ffmpeg), jamais la file GPU. Idempotente."""
    from wama.common.utils.waveform import make_dense_peaks
    return make_dense_peaks(rel)


@shared_task(name='common.make_media_marks')
def make_media_marks_task(rel, key):
    """PISTE AUTOMATIQUE `key` d'un média (`media_marks.make_media_marks`, 2026-11-25 — les plans
    d'une vidéo, `ROUTE §10.7.14 ⑲`) : le producteur inscrit l'analyse, ses marques sont rangées
    au dossier caché comme les pics fins. File CPU : un producteur qui demande la carte graphique
    passera par la file de son app. Idempotente."""
    from wama.common.utils.media_marks import make_media_marks
    return make_media_marks(rel, key)


@shared_task(name='common.make_file_survey')
def make_file_survey_task(rel, key):
    """RELEVÉ de fond `key` d'un fichier (`file_surveys.make_survey`, 2026-12-24 — le contenu d'une base
    de données : flux, effectifs, bornes, attributs) : la mesure est celle du monde qui la déclare, le
    rangement celui des pics fins. Lecture seule du fichier, jamais la file GPU. Idempotente."""
    from wama.common.utils.file_surveys import make_survey
    return make_survey(rel, key)


@shared_task(name='common.ingest_source')
def ingest_source_task(app_label, model_name, pk):
    """Télécharge l'entrée d'une card créée avec une URL (`source_ingest`, 2026-10-13 — décision
    de Fabien : à la création, hors requête, sans seuil de taille). Mise en file par le récepteur
    générique ; CPU et réseau seuls, jamais la file GPU. Idempotente et exclusive : une entrée
    déjà là n'est pas refaite, un téléchargement en cours n'est pas doublé."""
    from django.apps import apps as django_apps

    from wama.common.utils.source_ingest import ingest_now
    try:
        instance = django_apps.get_model(app_label, model_name).objects.get(pk=pk)
    except Exception as exc:
        logger.debug(f"[source_ingest] {app_label}.{model_name}#{pk} introuvable ({exc})")
        return None
    return ingest_now(instance)


@shared_task(name='common.fetch_card_input')
def fetch_card_input_task(app_label, model_name, pk, port, address, user_id):
    """Télécharge une ADRESSE pour une card qui existe déjà (`services/card_inputs.fetch_address`, 2026-12-31) :
    elle garde son fichier jusqu'à l'arrivée du neuf, la personne est prévenue. CPU et réseau, jamais la file GPU."""
    from django.apps import apps as django_apps
    from django.contrib.auth import get_user_model
    from wama.common.services.card_inputs import take_address
    card = django_apps.get_model(app_label, model_name).objects.filter(pk=pk).first()
    user = get_user_model().objects.filter(pk=user_id).first()
    return take_address(card, port, address, user=user) if card is not None and user is not None else None


@shared_task(name='common.download_to_sas')
def download_to_sas_task(user_id, url):
    """Télécharge une ADRESSE dans le sas d'un utilisateur, sans créer de card
    (`source_ingest.queue_sas_download`, 2026-12-15) — la page du gestionnaire de fichiers et
    l'assistant. CPU et réseau seuls ; l'utilisateur est prévenu à l'arrivée ou de l'échec."""
    from wama.common.utils.source_ingest import download_to_sas_now
    return download_to_sas_now(user_id, url)


@shared_task(name='common.refresh_registry')
def refresh_registry(key: str):
    """Actualise UN registre catalogué, hors du processus web.

    Générique par construction : la tâche ne connaît aucun catalogue, elle exécute celui que la
    clé désigne. Ajouter un catalogue n'ajoute donc pas de tâche — c'est tout l'intérêt du registre
    keyé, et la raison pour laquelle il n'y a pas ici de `sync_models_task` bis.

    ⚠ Ne convient QU'aux registres dont l'état est PARTAGÉ (base, fichier de rapport). Un registre
    en mémoire actualisé ici rechargerait les modules de CE worker, pas ceux des processus qui
    servent les pages — `registries.register()` refuse d'ailleurs cette combinaison.

    Mesuré le 2026-08-22, et c'est ce qui a motivé la tâche : en synchrone dans gunicorn, `apps`
    bloquait un worker 31,2 s et `modeles` 20,6 s, sur 8 requêtes concurrentes au total.
    """
    from .registries import refresh
    res = refresh(key)
    return res.as_dict()


@shared_task(name='common.resume_beat_chain')
def resume_beat_chain_task():
    """Le filet de l'enchaînement de la nuit (toutes les 10 min) : une étape morte ou trop longue
    laisse partir la suivante (`beat_chain.resume`)."""
    from wama.common.services.beat_chain import resume
    return {'launched': resume()}


@shared_task(name='common.start_planned_tests')
def start_planned_tests_task():
    """Le battement de la campagne nocturne (entrée beat `nightly-tests`, à la fin de la purge puis
    toutes les 10 min) : il la démarre UNE fois par nuit, quand la plage réglée est ouverte (`nightly_plan.start_if_due`).
    Hors de la plage, il ne fait que lire l'heure."""
    from wama.common.services.nightly_plan import start_if_due
    return start_if_due()


@shared_task(bind=True, name='common.run_nightly_tests')
def run_nightly_tests_task(self, app=None, stage=None, cadence=None, night=None):
    """
    Joue la suite de tests fonctionnels nocturnes (sérialisée, VRAM-aware).
    `night` (le matin de la nuit, ISO) : la campagne PLANIFIÉE — le plan de cette nuit, dans sa
    plage (`nightly_plan.run_planned_night`), démarrée par `start_planned_tests` (2026-12-15).
    Sinon, filtrable par `app` / `stage` / `cadence` (`nightly_tests.select_scenarios`), comme une
    campagne lancée à la main. Retourne le résumé.

    ⚠ Une campagne RE-LIVRÉE ne se rejoue jamais (2026-10-13). Mesuré ce jour-là : la campagne de
    04:30 a duré 6 h 25, au-delà du délai de visibilité du broker (6 h) ; le worker relancé à
    10:56 a reçu le MÊME message et rejoué toute la campagne en pleine journée, sur la file `gpu`
    — les traitements des utilisateurs attendaient derrière. Une campagne a sa plage réservée ;
    la suivante viendra à son heure.
    """
    delivery = getattr(self.request, 'delivery_info', None) or {}
    if delivery.get('redelivered'):
        logger.warning("[nightly] campagne %s RE-LIVRÉE par le broker — non rejouée hors de sa "
                       "plage (la suivante partira à son heure)", self.request.id)
        return {'refused': 'redelivered'}
    if night:
        from datetime import date

        from wama.common.services.nightly_plan import run_planned_night
        report = run_planned_night(date.fromisoformat(night))
        logger.info("[nightly] %s", report.get('summary'))
        return report.get('summary')
    from wama.common.services.nightly_tests import run_all, select_scenarios

    scenarios = select_scenarios(app=app, stage=stage, cadence=cadence)
    report = run_all(scenarios, cadence=cadence)
    logger.info("[nightly] %s", report.get('summary'))
    return report.get('summary')


@shared_task(name='common.dispatch_scheduled_actions')
def dispatch_scheduled_actions_task():
    """Lance les actions PROGRAMMÉES dues (`services/scheduled_actions.py`). Planifiée par beat
    toutes les minutes ; ne charge aucun modèle — elle appelle l'outil de lancement, qui met la
    vraie tâche dans SA file (le gouverneur reste seul juge de l'admission)."""
    from wama.common.services.scheduled_actions import dispatch_due
    summary = dispatch_due()
    if any(summary.values()):
        logger.info("[schedule] %s", summary)
    return summary


@shared_task(name='common.purge_visitors')
def purge_visitors_task(dry_run=False):
    """Purge des identités de VISITEUR sans geste depuis leur durée de vie (`accounts/visitors.py`,
    2026-10-04) : le compte éphémère part avec ses éléments et ses fichiers. Battue chaque heure —
    la persistance d'un visiteur est celle de sa session, pas une rétention de membre."""
    from wama.accounts.visitors import purge_expired
    summary = purge_expired(dry_run=dry_run)
    if summary['purged']:
        logger.info("[visiteur] %s", summary)
    return summary


@shared_task(name='common.purge_access_log')
def purge_access_log_task(dry_run=False):
    """Purge quotidienne du journal des connexions au-delà de sa durée de conservation
    (`accounts/moderation.py`, six mois par défaut — décision de Fabien, 2026-10-05)."""
    from wama.accounts.moderation import purge_access_log
    summary = purge_access_log(dry_run=dry_run)
    if summary['purged']:
        logger.info("[accès] %s", summary)
    return summary


@shared_task(name='common.reconcile_directory_accounts')
def reconcile_directory_accounts_task():
    """Rapprochement quotidien des comptes avec l'annuaire (2026-11-25), en deux temps :
    les comptes d'annuaire DÉJÀ en base sont remis à jour (`directory_consent.refresh_all` — ce
    que chaque personne garde, rien de plus ; ceux que l'annuaire ne connaît plus sont des
    départs), puis les unités que l'instance SUIT sont lues pour leurs arrivées
    (`directory.reconcile`). Arrivées et départs sont DITS aux administrateurs ; aucun compte
    n'est créé ni fermé. Annuaire muet ou non réglé : rien."""
    from django.conf import settings

    from wama.accounts import directory, directory_consent
    if not getattr(settings, 'AUTH_LDAP_SERVER_URI', ''):
        return {'units': 0}
    try:
        refreshed = directory_consent.refresh_all()
        report = directory.reconcile()
    except directory.DirectoryUnavailable as exc:
        logger.info("[annuaire] rapprochement impossible : %s", exc)
        return {'units': 0, 'unavailable': True}
    report['departures'] = sorted(set(report['departures']) | set(refreshed['unknown']))
    notified = directory.report_reconciliation(report)
    return {'units': len(report['units']), 'arrivals': len(report['arrivals']),
            'departures': len(report['departures']), 'updated': len(refreshed['updated']),
            'notified': notified}


@shared_task(name='common.clear_expired_sessions')
def clear_expired_sessions_task():
    """Purge quotidienne des sessions EXPIRÉES — le geste de `manage.py clearsessions`
    (`SessionStore.clear_expired`), qu'aucun ordonnanceur ne jouait : mesuré le 2026-11-11, 27 639
    expirées sur 30 599, surtout celles des comptes des tests nocturnes. Les comptes restent (décision
    de Fabien) ; une session valide n'est jamais touchée."""
    from importlib import import_module

    from django.conf import settings
    from django.contrib.sessions.models import Session
    from django.utils import timezone
    expired = Session.objects.filter(expire_date__lt=timezone.now()).count()
    import_module(settings.SESSION_ENGINE).SessionStore.clear_expired()
    if expired:
        logger.info("[sessions] %s session(s) expirée(s) purgée(s)", expired)
    return {'purged': expired}


@shared_task(name='common.forget_orphan_process_runs')
def forget_orphan_process_runs_task(dry_run=False):
    """Balayage quotidien des lignes de process dont l'ÉLÉMENT a disparu par un autre chemin que
    son retrait — cascade, nettoyage des témoins du nocturne, jumelle retirée
    (`process_runs.forget_orphans`, 2026-10-27)."""
    from wama.common.services.process_runs import forget_orphans
    summary = forget_orphans(dry_run=dry_run)
    if summary['orphans']:
        logger.info("[process_runs] lignes orphelines : %s", summary)
    return summary


@shared_task(name='common.share_answer_deadlines')
def share_answer_deadlines_task():
    """Chaque nuit : les propositions de REPRISE d'un élément dont le propriétaire se dessaisit,
    relancées une fois, puis passées au suivant faute de réponse (`card_transfer.answer_deadlines`,
    2026-12-23 — délais de la page « Seuils et limites »)."""
    from wama.common.services.card_transfer import answer_deadlines
    summary = answer_deadlines()
    if any(summary.values()):
        logger.info("[partage] délais des reprises : %s", summary)
    # Un compte en cours de suppression attendait peut-être l'une de ces réponses (2026-12-29).
    from wama.accounts.closure import advance_all
    closing = advance_all()
    if any(closing.values()):
        logger.info("[comptes] suppressions en cours : %s", closing)
    return summary


@shared_task(name='common.close_account')
def close_account_task(account_id):
    """La suppression d'un compte, demandée par un administrateur (`accounts.closure.close`) : céder ce qui est
    partagé, supprimer ou transférer le reste, puis le compte quand plus rien n'attend."""
    from django.contrib.auth import get_user_model

    from wama.accounts.closure import advance
    account = get_user_model().objects.filter(pk=account_id).first()
    return advance(account) if account is not None else {}


@shared_task(name='common.send_notification_digests')
def send_notification_digests_task():
    """Chaque heure : à l'heure réglée (« Seuils et limites »), le RÉSUMÉ DU JOUR des notifications
    non lues que leur famille ou le profil met au résumé (`notifications.send_daily_digests`,
    2026-12-24)."""
    from wama.common.utils.notifications import send_daily_digests
    summary = send_daily_digests()
    if summary['digests_sent']:
        logger.info("[notifications] résumés du jour : %s", summary)
    return summary


@shared_task(name='common.sync_docs_corpus')
def sync_docs_corpus_task(dry_run=False):
    """Projection nocturne de la doc DÉCLARÉE vers le corpus système de l'assistant
    (`common/memory/docs_corpus.py`, 2026-10-03). Mécanique : lecture des `.md`, découpage,
    écriture — AUCUN modèle chargé. Les vecteurs des fragments neufs sont calculés à part, par le
    lot nocturne qui suit (`memory-reindex-nightly`, 01:45, `common.reindex_memory` — règle GPU,
    `WAMA_MEMORY §5bis`) ; entre-temps ces fragments se retrouvent en lexical."""
    from wama.common.memory.docs_corpus import index_docs
    summary = index_docs(dry_run=dry_run)
    if summary['written'] or summary['removed']:
        logger.info("[docs] %s", {k: summary[k] for k in ('written', 'removed', 'fragments')})
    return summary


#: Verrou d'une passe de vectorisation : une seule à la fois (bouton cliqué deux fois, lot
#: nocturne pendant un clic). Sa durée borne une passe interrompue sans le relâcher.
REINDEX_LOCK = 'common.reindex_memory.lock'
REINDEX_LOCK_SECONDS = 3600


@shared_task(name='common.reindex_memory')
def reindex_memory_task(user_id=None):
    """Calcule les vecteurs qui manquent au RAG et aux souvenirs (`store.reindex`, 2026-10-16) :
    ceux d'UN compte quand `user_id` est donné (bouton « Vectoriser maintenant » de « Mon RAG »),
    sinon tout ce qui attend (lot nocturne `memory-reindex-nightly`, 01:45).

    Le geste explicite que demande `WAMA_MEMORY §5bis` — jamais dans une requête : file GPU, au
    palier le plus bas (`_memory_reindex`), et le gouverneur décide si le modèle peut rester
    chargé le temps de la passe. Une passe déjà en cours ne s'en voit pas ajouter une seconde."""
    from django.contrib.auth import get_user_model
    from django.core.cache import cache

    from wama.common.memory.store import reindex

    if not cache.add(REINDEX_LOCK, 1, timeout=REINDEX_LOCK_SECONDS):
        logger.info("[memory] vectorisation déjà en cours : rien de plus lancé")
        return {'skipped': 'en cours'}
    try:
        user = get_user_model().objects.filter(pk=user_id).first() if user_id else None
        if user_id and user is None:
            return {'skipped': 'compte introuvable'}
        # Un vecteur d'un AUTRE embedder est un vecteur manquant (`embed.vectorized_q`) : après une
        # bascule de modèle (bge-m3 → qwen3-embedding, 2026-10-19), ce sont ces passes qui finissent
        # le réindex, au lieu de laisser des lignes invisibles à la recherche vectorielle.
        summary = reindex(user=user, modeles_obsoletes=True)
    finally:
        cache.delete(REINDEX_LOCK)
    if summary.get('traites') or summary.get('echecs'):
        logger.info("[memory] vectorisation : %s", summary)
    return summary


#: Fils RELUS au plus par passe (chacun un appel au modèle, borné par `CALL_TIMEOUT_S`) : une
#: passe ne tient pas le worker GPU plus de quelques minutes.
THREAD_PROPOSALS_PER_PASS = 5
#: Une passe à la fois ; sa durée borne une passe interrompue sans relâcher le verrou.
THREAD_PROPOSALS_LOCK = 'common.propose_thread_memories.lock'
THREAD_PROPOSALS_LOCK_SECONDS = 1800


@shared_task(name='common.propose_thread_memories')
def propose_thread_memories_task():
    """Propose des souvenirs pour les échanges RETOMBÉS depuis la passe précédente (`WAMA_HARNESS
    §9` E2, décision de Fabien du 2026-12-01 ; `common/memory/thread_proposals.py`). Passe
    `thread-memory-proposals`, toutes les `IDLE` ; file GPU au palier le plus bas, comme la
    vectorisation : le modèle de conversation du compte peut être local, la passe attend derrière
    tout traitement. Une passe en retard EXPIRE au lieu de s'empiler (`expires` du beat) ; la
    suivante reprend où la dernière s'est arrêtée (`read_through`), plafond compris. Les fils d'un compte qui n'en veut pas
    (réglage, compte de test) sont écartés AVANT le plafond. Un fil qui échoue n'arrête pas les
    autres."""
    from django.core.cache import cache
    from django.utils import timezone

    from wama.common.memory.thread_proposals import (
        IDLE, due_sessions, enabled_for, mark_read_through, propose)

    if not cache.add(THREAD_PROPOSALS_LOCK, 1, timeout=THREAD_PROPOSALS_LOCK_SECONDS):
        return {'skipped': 'en cours'}
    proposed = read = 0
    try:
        now = timezone.now()
        for conversation, until in due_sessions(now):
            if read >= THREAD_PROPOSALS_PER_PASS:
                break
            mark_read_through(until)        # avant la lecture : une passe coupée ne la refait pas
            if not enabled_for(conversation.user):
                continue
            read += 1
            try:
                proposed += len(propose(conversation, until=until))
            except Exception:
                logger.exception("[memory] propositions du fil #%s impossibles", conversation.pk)
        else:
            mark_read_through(now - IDLE)
    finally:
        cache.delete(THREAD_PROPOSALS_LOCK)
    if proposed:
        logger.info("[memory] %s souvenir(s) proposé(s) sur %s fil(s) relu(s)", proposed, read)
    return {'read': read, 'proposed': proposed}


#: Verrou de l'indexation des médias : une passe à la fois (deux recherches qui se suivent, le lot
#: de nuit pendant une recherche). Sa durée borne une passe interrompue sans le relâcher.
MEDIA_INDEX_LOCK = 'common.index_media.lock'
MEDIA_INDEX_LOCK_SECONDS = 3600


@shared_task(name='common.index_media', bind=True)
def index_media_task(self, addresses=None):
    """Vectorise les images des éléments de file dans l'espace `media` (`WAMA_MEMORY §7sexies`,
    `common/vectors/media_index.py`) : celles des éléments nommés (`addresses` = `[[surface, pk]…]`,
    posées par une recherche dans une file), sinon tout ce qui attend (lot `media-index-nightly`).

    File GPU, palier le plus bas (`_media_index`) ; le modèle de l'espace s'installe par la route
    s'il manque (`ensure_installed` : la tâche rend son worker et revient). Une passe déjà en cours
    ne s'en voit pas ajouter une seconde — les éléments restants seront pris au geste suivant."""
    from django.core.cache import cache

    from wama.common.utils.model_readiness import ensure_installed
    from wama.common.utils.task_skeleton import ServiceNotReady, redeliver_later
    from wama.common.vectors import media_index
    from wama.common.vectors.spaces import MEDIA

    try:
        ensure_installed(MEDIA.model_key, redelivered=bool(self.request.retries))
    except ServiceNotReady as wait:
        redeliver_later(self, wait)
    if not cache.add(MEDIA_INDEX_LOCK, 1, timeout=MEDIA_INDEX_LOCK_SECONDS):
        logger.info("[media_index] indexation déjà en cours : rien de plus lancé")
        return {'skipped': 'en cours'}
    try:
        summary = media_index.index(
            None if addresses is None else [tuple(a) for a in addresses])
    finally:
        cache.delete(MEDIA_INDEX_LOCK)
    if summary.get('indexed') or summary.get('failed') or summary.get('purged'):
        logger.info("[media_index] %s", summary)
    return summary


@shared_task(bind=True, name='common.purge_expired_media')
def purge_expired_media_task(self, dry_run=False):
    """
    Purge des médias expirés selon la rétention par utilisateur. Planifiée par Celery beat (quotidien).
    Avant la purge, envoie un pré-avis aux utilisateurs dont des médias expirent sous peu.

    REPORTÉE à la nuit suivante, et dite aux administrateurs, quand rien ne prouve que la sauvegarde des
    médias et de la base (`PURGE_NEEDS`) a abouti cette nuit (2026-12-28, décision de Fabien) : elle effacerait ce qui n'est archivé nulle part. Les préavis
    partent, rien n'est supprimé ni cédé, et la suite de la nuit continue.
    """
    from wama.common.services.beat_chain import unproven
    from wama.common.services.retention import purge_expired_media, upcoming_expirations
    from django.conf import settings

    unsaved = unproven(self.request, PURGE_NEEDS)
    if unsaved:
        from wama.common.services.calendar import BEAT_WINDOWS
        from wama.common.utils.notifications import notify_admins
        logger.warning("[retention] purge reportée à la nuit suivante, sauvegardes incomplètes : %s", unsaved)
        notify_admins('backup_incomplete', "Purge des médias reportée à la nuit suivante",
                      "Rien n'est effacé tant que ces sauvegardes n'ont pas abouti :\n"
                      + '\n'.join(f"{BEAT_WINDOWS[step]['label']} : {lack}" for step, lack in unsaved.items()))

    # LIMITES IMPOSÉES (2026-12-02) : les règles posées par un administrateur avancent leur préavis
    # AVANT toute purge — aucune ne supprime rien qu'elle n'ait annoncé. Si ce passage échoue, la
    # purge continue sur ce qui était déjà en vigueur (`limits.applied`).
    if not dry_run:
        try:
            from wama.accounts.limits import settle
            settle()
        except Exception as e:  # pragma: no cover
            logger.warning("préavis des limites imposées a échoué : %s", e)

    # Pré-avis (J-N) — réutilise la brique notifications.
    rag_told = set()
    try:
        notice_days = int(getattr(settings, 'WAMA_RETENTION_NOTICE_DAYS', 3) or 0)
        if notice_days > 0 and not dry_run:
            rag_told = _send_retention_notices(upcoming_expirations(notice_days), notice_days)
    except Exception as e:  # pragma: no cover
        logger.debug("retention notice a échoué : %s", e)

    res = purge_expired_media(dry_run=dry_run or bool(unsaved))
    if unsaved:
        res.update(success=False, deleted=0, postponed=res.get('deleted', 0),
                   errors=[f"reportée, {step} : {lack}" for step, lack in unsaved.items()])
    logger.info("[retention] %s", res)
    # DOSSIER TEMPORAIRE (2026-10-02, D9) : le second réglage du profil, même plafond admin. Défaut
    # illimité ; un fichier qu'une card ou un asset désigne n'est jamais supprimé. Pré-avis d'abord.
    try:
        from wama.common.services.retention import purge_expired_temp, upcoming_temp_expirations
        notice_days = int(getattr(settings, 'WAMA_RETENTION_NOTICE_DAYS', 3) or 0)
        if notice_days > 0 and not dry_run:
            _send_temp_notices(upcoming_temp_expirations(notice_days), notice_days, rag_told)
        res['temp'] = purge_expired_temp(dry_run=dry_run or bool(unsaved))
    except Exception as e:  # pragma: no cover
        logger.warning("purge du dossier temporaire a échoué : %s", e)
    # COPIES DE LECTURE orphelines (2026-10-06) : l'original parti par n'importe quel geste, sa
    # copie ne sert plus — elle n'était déjà plus servie, on rend la place.
    try:
        from wama.common.utils.video_compat import sweep_orphan_playback_copies
        res['playback_copies'] = sweep_orphan_playback_copies(dry_run=dry_run)
    except Exception as e:  # pragma: no cover
        logger.warning("balayage des copies de lecture a échoué : %s", e)
    # Fichiers INUTILISÉS (2026-10-01, décisions de Fabien) : rétention FINIE → ceux qui ont passé
    # leur terme ET ont été annoncés sont supprimés (puis l'utilisateur reçoit la liste) ; ensuite
    # UNE notification par utilisateur pour les nouveaux (« bientôt supprimés » si rétention finie,
    # « inutilisés depuis… » sinon). L'ordre compte : ce qui vient d'être supprimé n'est pas annoncé.
    if not dry_run:
        try:
            from wama.common.services.released_files import (notify_long_unused,
                                                             purge_expired_released)
            res['unused_files_deleted'] = 0 if unsaved else purge_expired_released()['deleted']
            res['unused_files_notified'] = notify_long_unused()
        except Exception as e:  # pragma: no cover
            logger.warning("traitement des fichiers inutilisés a échoué : %s", e)
    return res


def _rag_notice(user, days) -> str:
    """Le paragraphe d'un préavis qui NOMME les documents du RAG tirés de ce qui va partir
    (`retention.expiring_rag_documents`) — '' s'il n'y en a pas. La purge ne les retire pas : le
    préavis le dit, et dit où les retirer (Q2 de `WAMA_MEMORY §7ter`, décision de Fabien du
    2026-12-25). Un échec de cette lecture ne prive pas l'utilisateur du préavis."""
    from wama.common.services.retention import expiring_rag_documents
    try:
        rag = expiring_rag_documents(user, days)
    except Exception:  # pragma: no cover
        logger.exception("[retention] documents du RAG du préavis de %s illisibles", user.pk)
        return ''
    if not rag:
        return ''
    names = ', '.join(f"« {d['name']} »" + (f" (partagé : {d['shared']})" if d['shared'] else '')
                      for d in rag)
    return (f"{len(rag)} document(s) de votre RAG en viennent : {names}. La suppression ne les retire "
            "pas de votre RAG : retirez-les de la page « Mon RAG » si vous ne voulez plus que l'IA "
            "s'en serve.\n\n")


def _send_retention_notices(upcoming, days) -> set:
    """Rend les comptes prévenus : leurs documents du RAG y sont nommés, le préavis du dossier
    temporaire ne les répète pas."""
    from django.contrib.auth.models import User
    from wama.accounts.limits import MEDIA_DAYS, effective, raise_hint
    from wama.common.utils.notifications import notify_user
    told = set()
    for user_id, items in (upcoming or {}).items():
        try:
            user = User.objects.get(pk=user_id)
            prof = getattr(user, 'profile', None)
            if prof is None or not prof.notify_email:
                continue
            total = sum(n for _, n in items)
            if not total:
                continue
            body = (
                f"Bonjour {user.username},\n\n"
                f"{total} de vos médias seront supprimés dans {days} jour(s) (rétention de "
                f"{effective(user, MEDIA_DAYS)} j).\n\n"
                + _rag_notice(user, days) +
                f"Téléchargez ce que vous souhaitez conserver{raise_hint(user, MEDIA_DAYS)}."
                "\n\n— WAMA"
            )
            notify_user(user, "[WAMA] Médias bientôt supprimés", body)
            told.add(user_id)
        except Exception:  # pragma: no cover
            continue
    return told


def _send_temp_notices(upcoming, days, rag_told=()):
    """Pré-avis du DOSSIER TEMPORAIRE — même canal que celui des cards (`notify_user`). `rag_told` :
    les comptes dont le préavis des cards a déjà nommé les documents du RAG."""
    from django.contrib.auth.models import User
    from wama.accounts.limits import TEMP_DAYS, effective, raise_hint
    from wama.common.utils.notifications import notify_user
    for user_id, count in (upcoming or {}).items():
        try:
            user = User.objects.get(pk=user_id)
            prof = getattr(user, 'profile', None)
            if prof is None or not prof.notify_email or not count:
                continue
            body = (
                f"Bonjour {user.username},\n\n"
                f"{count} fichier(s) de votre dossier temporaire seront supprimés dans {days} "
                f"jour(s) (conservation de {effective(user, TEMP_DAYS)} j). Ceux qu'une "
                "card ou la médiathèque utilise sont épargnés.\n\n"
                + ('' if user_id in rag_told else _rag_notice(user, days)) +
                "Rangez dans la médiathèque ce que vous souhaitez garder (elle n'est jamais purgée)"
                f"{raise_hint(user, TEMP_DAYS)}.\n\n— WAMA"
            )
            notify_user(user, "[WAMA] Fichiers temporaires bientôt supprimés", body)
        except Exception:  # pragma: no cover
            continue

