"""
Contrôle de process COMMUN — brique transversale (cf. memory project_process_button_lifecycle).

Fournit l'action **Stop** (annulation d'un traitement en cours) de façon uniforme à toutes les apps,
support du bouton de cycle ▶/⏹/↻ : un item RUNNING peut être stoppé → il revient dans un état
**relançable** (le bouton repasse en ↻ Relancer).

`stop_instance()` révoque la tâche Celery et remet l'item au propre. C'est aussi le socle du « hard
reset » (débloquer un item coincé) : stopper un RUNNING fantôme le ramène à un état relançable.

Détection AUTOMATIQUE des items bloqués (heartbeat/timeout → bascule en échec) = Phase 2, volontairement
PAS ici : sans champ d'horodatage/heartbeat fiable, conclure « bloqué » risque de faire échouer à tort
des tâches légitimement EN FILE (Celery PENDING = en attente, pas mort). À concevoir avec un délai de
grâce + progression observée. Voir `reconcile_if_stuck` (signature posée, NON activée par défaut).

RÈGLE DE CONCEPTION de la réconciliation (`reconcile_orphaned_running`) : ne basculer un item en échec
que sur PREUVE POSITIVE de mort. L'absence d'information n'est pas une preuve — un worker qui ne répond
pas est le plus souvent un worker OCCUPÉ par la tâche qu'on s'apprête à déclarer morte (pool `solo`).
"""
from __future__ import annotations

import logging
import uuid

logger = logging.getLogger(__name__)


#: Durée d'une autorisation de REMPLACEMENT : le temps que la page enchaîne le lancement après
#: la confirmation (enregistrer, puis relancer) — jamais une autorisation durable.
REPLACE_GRANT_TTL_S = 120


def _replace_key(model, pk) -> str:
    return f"wama:replace:{model._meta.label_lower}:{pk}"


def grant_replace(model, pk, user) -> None:
    """L'utilisateur a CONFIRMÉ qu'il arrête le traitement en cours de cet élément pour le
    relancer (2026-10-22, décision de Fabien : « demander confirmation à l'utilisateur pour qu'il
    ne soit pas surpris que la tâche en cours s'arrête et se relance »). Autorisation à USAGE
    UNIQUE, au cache, sous l'élément et l'utilisateur ; `begin_processing` la consomme. Le geste
    qui suit est le lancement ordinaire de l'app (son ▶, son « Enregistrer et relancer », le ▶
    d'une étape) : aucune vue de lancement ni aucun `onSaved` d'app n'apprend rien. Même forme
    que l'accord « Libérer la carte et lancer » (`resource_governor.grant_release`)."""
    from django.core.cache import cache
    cache.set(_replace_key(model, pk), getattr(user, 'pk', None), REPLACE_GRANT_TTL_S)


def _take_replace_grant(model, pk, user) -> bool:
    """Consomme l'autorisation de remplacement — seulement celle de CET utilisateur."""
    from django.core.cache import cache
    key = _replace_key(model, pk)
    holder = cache.get(key)
    if holder is None or holder != getattr(user, 'pk', None):
        return False
    cache.delete(key)
    return True


# ── Plusieurs passages d'affilée (2026-12-04) ───────────────────────────────────────────
# « Répéter N fois » un lot (demande de Fabien) : mesurer un modèle qui ne rend jamais deux fois la même
# chose demande plusieurs passages aux mêmes réglages. Chaque passage laisse déjà sa trace et sa mesure
# (`ItemRevision`) ; il ne manquait que de les enchaîner. TOUT autre lancement, l'arrêt et l'échec mettent
# fin à la répétition — elle ne survit jamais à un geste de l'utilisateur.
# Depuis la marche 5 de l'ordonnanceur de lot (`ROUTE §10.6` 4.5, 2026-12-14), le passage est une unité DU
# LOT : le suivant part quand toutes les cards actives ont fini celui-ci (`batch_plan.repetition_issue`), et
# le COMPTE est durable — écrit, à chaque réussite, dans le fait `produit` auquel la révision se rattache.
# Ce qui reste au cache est la NOTE du passage EN VOL : posée par le lancement, elle dit le passage d'une
# card ouverte, et couvre l'instant entre sa réussite et l'appel de l'ordonnanceur.

#: Passages qu'un lancement peut enchaîner, au plus.
MAX_PASSES = 10
#: La note du passage en vol vit le temps d'un passage ; après sa réussite, celui qui la sépare de l'appel de
#: l'ordonnanceur (la mesure, la trace, la version gardée) — un worker tué entre les deux la laisse partir.
_PASSES_TTL_S = 3 * 24 * 3600
_BETWEEN_PASSES_TTL_S = 30 * 60


def _passes_key(model, pk) -> str:
    return f"wama:passes:{model._meta.label_lower}:{pk}"


def passes_asked(value) -> int:
    """Le nombre de passages que demande `value` (un champ de formulaire) ; 1 sans demande. `ValueError`, et
    la raison, pour ce qui n'en est pas un."""
    if value in (None, ''):
        return 1
    try:
        passes = int(value)
    except (TypeError, ValueError):
        passes = 0
    if not 1 <= passes <= MAX_PASSES:
        raise ValueError(f"Nombre de passages : un entier de 1 à {MAX_PASSES}.")
    return passes


def pass_note(item) -> dict:
    """La NOTE du passage en vol de `item` (`{id, number, total, user, keep, mode}`), posée par son
    lancement (`begin_processing`) ; `{}` sans elle."""
    from django.core.cache import cache
    return cache.get(_passes_key(type(item), item.pk)) or {}


def pass_notes(cards) -> dict:
    """`{pk: note}` des cards de `cards` dont un passage est en vol — une lecture du cache pour toutes."""
    from django.core.cache import cache
    keys = {_passes_key(type(card), card.pk): card.pk for card in cards}
    return {keys[key]: note for key, note in cache.get_many(list(keys)).items() if note}


def passes_of(item, app_id: str = '') -> dict:
    """`{id, number, total, user, keep, mode}` — le passage où en est `item` dans une répétition ; `{}` hors
    d'une répétition. Ouverte, la card est dans le passage de son lancement (sa note, ou la mémoire de ce
    lancement, `batch_plan.launch_pass`) ; réussie, dans celui que sa note dit encore (l'instant entre sa
    réussite et l'appel de l'ordonnanceur), sinon dans celui que sa dernière révision a COMPTÉ, tant que la
    répétition avance dans son lot (`batch_plan.waiting_pass`). `app_id` : son app (défaut : la surface qui
    déclare son modèle, sinon son étiquette — la convention des révisions)."""
    from wama.common.services import batch_plan
    from wama.common.services.process_runs import OPEN_STATES
    note = pass_note(item)
    if note and not note.get('settled'):     # réglée, elle ne dit plus que ce que le compte dit
        return note
    if not app_id:
        from wama.common.utils.detail_registry import DetailRegistry
        app_id = DetailRegistry.surface_or_label(type(item))
    status = getattr(item, 'status', None)
    if status in OPEN_STATES:
        return batch_plan.launch_pass(app_id, item, getattr(item, 'task_id', '') or '')
    return batch_plan.waiting_pass(item, app_id) if status == 'SUCCESS' else {}


def _note_passes(model, pk, passes) -> None:
    from django.core.cache import cache
    if passes and passes['number'] <= passes['total'] and passes['total'] > 1:
        # `id` : deux répétitions de la même card ne se confondent pas ; celui d'un lot est PARTAGÉ par
        # ses cards (le geste le pose) — le passage suivant attend toutes celles de la même répétition.
        cache.set(_passes_key(model, pk), {'id': uuid.uuid4().hex, **passes}, _PASSES_TTL_S)
    else:
        cache.delete(_passes_key(model, pk))


def _kept_upstreams_key(model, pk) -> str:
    return f"wama:kept_upstreams:{model._meta.label_lower}:{pk}"


def _note_kept_upstreams(model, pk, process: str) -> None:
    """Le lancement de l'étape `process` REPREND ses amonts périmés au lieu de les rejouer — il part
    d'une sélection de cards qu'ils ont rendues (`process_views.start_on_selection`, 2026-12-24).
    Notée pour sa tâche sous le verrou de `begin_processing`, comme le geste d'un lot
    (`batch_plan.note_gesture`) ; tout autre lancement de la card (`process` vide) la retire."""
    from django.core.cache import cache
    if process:
        cache.set(_kept_upstreams_key(model, pk), process, _PASSES_TTL_S)
    else:
        cache.delete(_kept_upstreams_key(model, pk))


def _launch_settings_key(model, pk) -> str:
    return f"wama:launch_settings:{model._meta.label_lower}:{pk}"


def _note_launch_settings(model, pk, process: str, settings) -> None:
    """Les réglages que l'étape `process` prend pour CE lancement seul (une sélection de cards,
    `process_views.start_on_selection`) — notés pour sa tâche sous le verrou de `begin_processing`,
    comme l'amont gardé ; tout autre lancement de la card (`settings` vide) les retire."""
    from django.core.cache import cache
    if process and settings:
        cache.set(_launch_settings_key(model, pk), {'process': process, 'settings': dict(settings)},
                  _PASSES_TTL_S)
    else:
        cache.delete(_launch_settings_key(model, pk))


def launch_settings_of(item, process: str) -> dict:
    """Les réglages du seul lancement en cours de l'étape `process` de `item` ; {} sans. Lue par la
    tâche à CHAQUE livraison, jamais consommée (comme `keeps_upstreams`)."""
    from django.core.cache import cache
    held = cache.get(_launch_settings_key(type(item), item.pk)) if process else None
    return dict(held['settings']) if held and held['process'] == process else {}


def _keep_grant_key(model, pk) -> str:
    return f"wama:keep_upstreams_grant:{model._meta.label_lower}:{pk}"


def grant_kept_upstreams(model, pk, user, process: str) -> None:
    """L'utilisateur a RÉPONDU, avant de lancer l'étape `process`, qu'il ne rejoue pas ses amonts
    périmés (`AppPipeline.upstream_question`, décision de Fabien du 2026-11-19 : « le geste le
    DEMANDE avant »). Accord à USAGE UNIQUE, au cache, sous l'élément, l'utilisateur et l'étape —
    la forme de `grant_replace` : le lancement ordinaire de l'app qui suit le consomme
    (`process_views.start_one_process`, seul lanceur d'une étape), aucune vue d'app n'apprend rien."""
    from django.core.cache import cache
    cache.set(_keep_grant_key(model, pk), (getattr(user, 'pk', None), process), REPLACE_GRANT_TTL_S)


def take_keep_grant(model, pk, user, process: str) -> bool:
    """Consomme l'accord « ne pas rejouer les amonts » — il ne vaut que pour CET utilisateur et
    CETTE étape. Pris à l'ENTRÉE du lanceur d'étape, avant tout refus (étape sans objet, card déjà
    en cours, version non gardée) : il ne survit jamais au geste suivant, que celui-ci aboutisse ou
    non (relecteur neuf du 2026-12-24 : pris après les refus, il servait le ▶ d'après, contre la
    réponse donnée cette fois-là)."""
    from django.core.cache import cache
    key = _keep_grant_key(model, pk)
    held = cache.get(key)
    if held is None:
        return False
    cache.delete(key)
    return bool(process) and tuple(held) == (getattr(user, 'pk', None), process)


def keeps_upstreams(item, process: str) -> bool:
    """Le lancement en cours de `item` reprend-il les amonts périmés de l'étape `process` ? Lue par
    la tâche à CHAQUE livraison (jamais consommée : re-livrée, elle poursuit le même plan)."""
    from django.core.cache import cache
    return bool(process) and cache.get(_kept_upstreams_key(type(item), item.pk)) == process


def end_passes(item, *, durable: bool = True) -> None:
    """Met fin à la répétition de `item`, s'il y en a une : arrêt, échec, version reprise. La note du
    passage en vol part ; une card RÉUSSIE entre deux passages quitte aussi le compte durable — sa
    dernière révision nomme le lancement qui l'a produite, la card n'en porte plus aucun
    (`batch_plan.waiting_pass` ne la compte plus, l'ordonnanceur ne la relance pas). `durable=False` :
    la note seule (le dernier passage, que plus rien ne suit).
    Le lancement fini, l'accord de libération de la card part aussi (`withdraw_release_grant`)."""
    _note_passes(type(item), item.pk, None)
    withdraw_release_grant(item)
    if durable and any(f.name == 'task_id' for f in type(item)._meta.concrete_fields):
        type(item).objects.filter(pk=item.pk, status='SUCCESS').exclude(task_id='').update(task_id='')


def withdraw_release_grant(item) -> None:
    """Retire l'accord « libérer la carte pour cette card » (`resource_governor.grant_release`) : la
    card arrêtée, en échec ou retirée n'attend plus de place (2026-12-22, Fabien : « une card
    annulée est annulée, il n'y a rien à garder, il faut le retirer à l'annulation »). Il durait
    jusque-là son TTL : relancée dans l'heure, la card aurait déchargé la carte sur un accord donné
    pour un autre lancement. La clé est celle du squelette (`DetailRegistry.surface_or_label`)."""
    from wama.common.utils.detail_registry import DetailRegistry
    try:
        from wama.common.services.resource_governor import revoke_grant
        revoke_grant(DetailRegistry.surface_or_label(type(item)), item.pk)
    except Exception:
        logger.debug('[process_control] accord de libération non retiré', exc_info=True)


def hold_between_passes(item) -> None:
    """La card va être dite réussie : la note de son passage ne couvre plus que l'instant qui la sépare de
    l'appel de l'ordonnanceur — un worker tué entre les deux la laisse partir en une demi-heure (le compte,
    lui, s'écrit juste après dans sa révision : le fait `produit` du squelette)."""
    from django.core.cache import cache
    cache.touch(_passes_key(type(item), item.pk), _BETWEEN_PASSES_TTL_S)


def settle_pass(item) -> None:
    """L'ordonnanceur a pris l'issue RÉUSSIE de `item` (son passage gardé en version) : sa note le dit
    (`settled`). Jusque-là, la card réussie compte comme EN VOL pour les autres cards de son lot
    (`batch_plan._in_flight`) — une autre issue qui la relancerait avant ferait perdre la version de son
    passage et finirait la card en pleine répétition (relecture à neuf du 2026-12-14)."""
    from django.core.cache import cache
    note = pass_note(item)
    if note:
        cache.set(_passes_key(type(item), item.pk), {**note, 'settled': True}, _BETWEEN_PASSES_TTL_S)


#: Les deux refus ordinaires de `begin_processing` ; tout autre refus est un MOTIF à dire tel quel.
NOT_FOUND, ALREADY_RUNNING = 'not_found', 'already_running'


def launch_refusal(err) -> tuple:
    """Le refus de `begin_processing` en `(statut HTTP, message)` — la même traduction pour tous les
    lanceurs : introuvable (404), déjà en cours (409), sinon le motif tel quel (409 : la version
    présente n'a pas pu être gardée, `revisions.keep_before_relaunch`)."""
    if err == NOT_FOUND:
        return 404, 'Élément introuvable'
    if err == ALREADY_RUNNING:
        return 409, 'Traitement déjà en cours'
    return 409, str(err)


def begin_processing(model, pk, *, user=None, reset=None,
                     status_field: str = "status", task_field: str = "task_id",
                     running_value: str = "RUNNING", passes: dict | None = None,
                     batch_mode: dict | None = None, process: str = '',
                     keep_upstreams: bool = False, launch_settings: dict | None = None):
    """
    Démarrage ANTI-RACE d'un item (pattern obligatoire AGENTS.md — généralise describer
    ``start()``, seule implémentation conforme à l'audit 2026-07-06) : transaction +
    ``select_for_update`` (refuse le double-clic Start), révocation de l'éventuelle tâche
    Celery encore en file, resets d'app, passage à RUNNING.

    L'appelant complète le pattern APRÈS la transaction (lancement + persistance task_id) :

        obj, err = begin_processing(Transcript, pk, user=user,
                                    reset={'progress': 0, 'error_message': ''})
        if err:
            return JsonResponse({'error': err}, status=404 if err == 'not_found' else 400)
        task = my_task.delay(obj.id)
        obj.task_id = task.id
        obj.save(update_fields=[task_field])

    Args:
        user  : si fourni, l'élément doit être à lui OU il doit y COLLABORER (`scoping.can_edit`,
                2026-10-03, E1-E5 de `WAMA_COLLABORATION`) — sinon 'not_found'. Le traitement
                reste celui de la card (E3) ; le geste d'un collaborateur est noté au journal.
        reset : dict champ→valeur OU callable(instance) — remise à zéro spécifique d'app,
                appliquée SOUS le verrou.
        passes : le passage qu'ouvre ce lancement dans une répétition (`passes_of`) ; sans lui, une
                 répétition en cours s'arrête là.
        batch_mode : le GESTE d'un lot qui lance (`batch_plan.gesture` : son mode, AUTO ou
                 optimisé) ; sans lui, la card joue séquentiel — tout autre lancement efface la note.
        process : l'étape que relance un ▶ de process ; vide, la card entière.
        keep_upstreams : le ▶ de `process` part d'une sélection de cards que ses amonts ont
                 rendues — sa tâche les reprend même périmés (`_note_kept_upstreams`,
                 `AppPipeline.steps_to_run(keep_upstreams=)`) ; tout autre lancement efface la note.
                 L'accord posé par la page avant le ▶ d'une étape (`grant_kept_upstreams`) vaut
                 la même chose, pour ce lancement seul : le lanceur d'étape le consomme et le
                 passe ici (`process_views.start_one_process`).
        launch_settings : les réglages que l'étape `process` prend pour ce lancement SEUL, sans
                 toucher à ceux de la card (`_note_launch_settings`, `ctx.launch_settings`).

    Versions ACTIVÉES (décision 3 du 2026-12-08, `WAMA_COLLABORATION §7.0bis`) : une relance qui
    réécrit le résultat le garde d'abord comme version (`revisions.keep_before_relaunch`), avant que
    la card passe en cours et que la remise à zéro vide ses sorties. Un passage de répétition n'y
    passe pas : le lot répété a sa propre case, « garder chaque passage » (`batch_plan._keep_pass`).

    Returns:
        (instance, None) si OK ; (None, NOT_FOUND) ; (None, ALREADY_RUNNING) ; (None, motif) quand
        la version présente n'a pas pu être gardée — `launch_refusal` les traduit.
    """
    from django.db import transaction
    by_collaborator = False
    with transaction.atomic():
        try:
            qs = model.objects.select_for_update()
            instance = qs.get(pk=pk)
        except model.DoesNotExist:
            return None, NOT_FOUND
        if user is not None and getattr(instance, 'user_id', None) != getattr(user, 'pk', None):
            from wama.common.utils.scoping import can_edit
            if not can_edit(user, instance):
                return None, NOT_FOUND
            by_collaborator = True
        if getattr(instance, status_field, None) == running_value:
            if not _take_replace_grant(model, pk, user):
                return None, ALREADY_RUNNING
            # REMPLACEMENT confirmé (2026-10-22) : le lancement en cours s'arrête de lui-même —
            # sa tâche voit que l'élément ne porte plus la sienne et se retire sans rien écrire
            # (`task_skeleton.LaunchSuperseded`) ; un worker `--pool=solo` ne peut pas être tué en
            # cours de tâche, l'arrêt est donc COOPÉRATIF. Ses lignes ouvertes se referment ici,
            # comme à l'arrêt : le process interrompu sera rejoué par la relance.
            _close_process_lines(instance, 'FAILURE', 'Interrompu : relancé par l’utilisateur')
        # Un résultat antérieur au pipeline reçoit ses lignes AVANT le passage à RUNNING (après,
        # il n'est plus « réussi ») : un ▶ par process reprend alors ses amonts au lieu de tout
        # rejouer, même sur une card qu'aucune page n'a relue (`backfill_prior_runs`).
        from wama.common.services.process_pipeline import pipeline_of
        pipeline = pipeline_of(instance)
        if pipeline is not None:
            pipeline.backfill_prior_runs(instance)
        # Versions activées : le résultat présent se garde AVANT d'être réécrit, sous le même verrou
        # (aucun autre lancement ne passe entre la version gardée et « en cours ») ; une version qui
        # n'a pas pu être gardée arrête la relance (décision 3, `WAMA_COLLABORATION §7.0bis`).
        if passes is None:
            refused = _keep_before(model, instance, user, process)
            if refused:
                return None, refused
        old_task = getattr(instance, task_field, "") or ""
        if old_task:
            try:
                from celery import current_app
                # terminate=False : on empêche seulement une tâche EN FILE de démarrer après coup.
                current_app.control.revoke(old_task, terminate=False)
            except Exception:
                pass
        setattr(instance, status_field, running_value)
        setattr(instance, task_field, "")
        # Le motif d'un échec ANTÉRIEUR ne survit pas au lancement (2026-12-16) : il n'était effacé
        # que par les remises à zéro qui le nommaient (`DEFAULT_RESET`) — la card relancée du
        # transcriber restait « en cours » sous son ancien refus. Ici pour toute app, avant la
        # remise à zéro propre de l'app, qui reste libre d'y écrire.
        if any(f.name == 'error_message' for f in model._meta.concrete_fields):
            instance.error_message = ''
        if callable(reset):
            reset(instance)
        elif reset:
            for field, value in reset.items():
                setattr(instance, field, value)
        instance.save()
        _note_passes(model, pk, passes)
        from wama.common.services.batch_plan import note_gesture
        note_gesture(model, pk, batch_mode)
        _note_kept_upstreams(model, pk, process if keep_upstreams else '')
        _note_launch_settings(model, pk, process, launch_settings)
        # Un accord « ne pas rejouer » resté SANS son lancement (geste abandonné après la réponse)
        # ne sert aucun autre lancement de la card : celui d'une étape l'a déjà pris à son entrée.
        take_keep_grant(model, pk, user, '')
    # E3 (« le journal garde qui a relancé ») : déjà tenu — le middleware de capture note la
    # relance avec `request.user`, donc avec le collaborateur (`common/middleware.py`). L'écrire
    # ici la compterait deux fois dans la saillance.
    del by_collaborator
    return instance, None


def _keep_before(model, item, user, process: str) -> str:
    """La version que garde une relance, versions activées (`revisions.keep_before_relaunch`), sur
    la card déjà verrouillée et dont le droit de la modifier est déjà vérifié par `begin_processing`.
    Rend '' ou le motif du refus. Une card sans interrupteur de versions n'en garde aucune."""
    from wama.common.services import revisions
    if not hasattr(item, revisions.VERSIONS_FIELD):
        return ''
    from wama.common.utils.detail_registry import DetailRegistry
    return revisions.keep_before_relaunch(DetailRegistry.surface_or_label(model), item,
                                          user=user, process=process)


def stop_instance(instance, *, status_field: str = "status", task_field: str = "task_id",
                  to_status: str = "FAILURE", error_field: str | None = None,
                  error_message: str = "Interrompu par l'utilisateur") -> str:
    """
    Stoppe le traitement d'un item : révoque la tâche Celery (SIGTERM) et le remet dans un état
    relançable. Idempotent (sans tâche → ne fait que normaliser le statut). Retourne le nouveau statut.
    Sur un worker `--pool=solo` (la file GPU), SIGTERM n'atteint pas la tâche en cours : c'est la
    tâche du squelette qui voit sa tâche effacée et se retire (`task_skeleton.LaunchSuperseded`).

    Args:
        instance      : l'objet modèle (Transcript, Conversion, …).
        status_field  : nom du champ statut (défaut 'status').
        task_field    : nom du champ task_id Celery (défaut 'task_id').
        to_status     : statut après stop (défaut 'FAILURE' → card rouge + bouton ↻ Relancer).
        error_field   : champ message d'erreur optionnel à renseigner (pour distinguer « interrompu »).
        error_message : message si error_field fourni.
    """
    from django.db import transaction
    task_id = getattr(instance, task_field, "") or ""
    if task_id:
        def revoke(task_id=task_id):
            try:
                from celery import current_app
                # terminate=True : tue le worker en cours d'exécution de CETTE tâche (interruption immédiate).
                current_app.control.revoke(task_id, terminate=True, signal="SIGTERM")
            except Exception:
                pass  # broker indisponible / tâche déjà finie : on normalise quand même le statut en base.
        # À la VALIDATION de ce qui arrête (relecture du 2026-12-24) : un arrêt fait dans une
        # transaction qui s'annule (l'effacement d'une copie qui résiste) ne tue pas une tâche dont la
        # card reste « en cours ». Hors transaction, c'est immédiat.
        transaction.on_commit(revoke)

    end_passes(instance)
    setattr(instance, status_field, to_status)
    setattr(instance, task_field, "")
    fields = [status_field, task_field]
    if error_field:
        setattr(instance, error_field, error_message)
        fields.append(error_field)
    try:
        instance.save(update_fields=fields)
    except Exception:
        instance.save()  # repli si update_fields incompatible
    _close_process_lines(instance, to_status, error_message)
    # Une card arrêtée quitte son lot : celles qui lui avaient cédé le tour repartent (`ROUTE §10.6`
    # 4.5, marche 4 — l'arrêt n'est pas une issue que sa tâche annonce elle-même). À la validation,
    # comme la révocation : l'issue réveille des cards (messages au broker), ce qu'un arrêt annulé —
    # l'effacement d'une copie qui résiste — ne doit pas faire (restes du 2026-12-25).
    # La card TELLE QU'ARRÊTÉE : effacée avant la validation (une copie), sa clé serait None.
    from copy import copy as shallow_copy

    from wama.common.services.batch_plan import card_left, stop_variations
    transaction.on_commit(lambda stopped=shallow_copy(instance): card_left(stopped, stopped=True),
                          robust=True)
    _versions_told(instance)
    # La SOURCE d'un plan d'essais arrêtée arrête ses variations en cours (`WAMA_QUALITE §10.12.1`).
    try:
        stop_variations(instance, status_field=status_field, task_field=task_field,
                        to_status=to_status, error_field=error_field, error_message=error_message)
    except Exception:
        import logging
        logging.getLogger(__name__).exception("arrêt des variations de #%s",
                                              getattr(instance, 'pk', None))
    return to_status


def _close_process_lines(instance, to_status, message):
    """Referme les LIGNES D'EXÉCUTION ouvertes de l'élément (ROUTE §10.6 4.1, marche P3) : tout
    écrivain qui sort un élément de « en cours » sans passer par sa tâche — arrêt, réconciliation
    — passe ici, sinon la ligne du process resterait `RUNNING` pour une tâche qui ne rendra plus
    rien. Sans effet pour un élément qui n'a pas de ligne ouverte ; ne lève jamais."""
    from wama.common.services import process_runs
    process_runs.safely(process_runs.close_open, instance, to_status, message)


def _versions_told(instance):
    """Une fin que la tâche n'annonce pas elle-même : une version (`fork_follow`) reçoit ce qui attendait pendant qu'elle
    tournait, et les siennes la suivent."""
    from wama.common.services import fork_follow, process_runs
    if instance.pk is not None:
        process_runs.safely(fork_follow.ended, instance)


def is_task_dead(task_id: str) -> bool:
    """
    True si la tâche Celery est dans un état terminal (finie/échouée/révoquée). NE classe PAS PENDING
    comme mort (PENDING = en file OU inconnu — ambigu). À utiliser avec un délai de grâce côté appelant.
    """
    if not task_id:
        return True
    try:
        from celery import current_app
        from celery.result import AsyncResult
        state = AsyncResult(task_id, app=current_app).state
    except Exception:
        return False  # incertitude → ne rien conclure
    return state in {"SUCCESS", "FAILURE", "REVOKED"}


def _mark_reconciled(instance, status_field, task_field, to_status, error_field, error_message):
    """Bascule un item vers `to_status` (relançable) + message optionnel. Save minimal.

    Un élément qui DÉCLARE sa clôture (`close_interrupted(motif)`, 2026-11-06) se clôt par elle :
    un journal daté (`InstallEvent`) a sa fin et son motif à écrire, par son seul écrivain."""
    end_passes(instance)
    close = getattr(instance, 'close_interrupted', None)
    if callable(close):
        close(error_message)
        _close_process_lines(instance, to_status, error_message)
        return
    setattr(instance, status_field, to_status)
    fields = [status_field]
    if error_field:
        setattr(instance, error_field, error_message)
        fields.append(error_field)
    try:
        instance.save(update_fields=fields)
    except Exception:
        instance.save()
    _close_process_lines(instance, to_status, error_message)
    # Un worker tué n'annonce pas l'issue de sa card : la réconciliation le fait pour lui, et les
    # cards du lot qui lui avaient cédé le tour repartent (marche 4).
    from wama.common.services.batch_plan import card_left
    card_left(instance)
    _versions_told(instance)


def reconcile_if_stuck(instance, *, status_field: str = "status", task_field: str = "task_id",
                       running_value: str = "RUNNING", to_status: str = "FAILURE",
                       error_field: str | None = None,
                       error_message: str = "Tâche interrompue") -> bool:
    """
    Si l'item est RUNNING mais que sa tâche Celery est dans un état TERMINAL
    (SUCCESS/FAILURE/REVOKED), le bascule en échec (relançable). NE traite PAS le cas
    PENDING (faux positifs sur la file). Retourne True si une réconciliation a eu lieu.

    Ne couvre PAS le crash worker (la tâche reste STARTED, jamais terminale) :
    pour ça, voir `reconcile_orphaned_running` (signal = absente des workers actifs).
    """
    if getattr(instance, status_field, None) != running_value:
        return False
    if not is_task_dead(getattr(instance, task_field, "") or ""):
        return False
    _mark_reconciled(instance, status_field, task_field, to_status, error_field, error_message)
    return True


def collect_worker_snapshot(timeout: float = 2.0):
    """
    Photo de la flotte Celery, en deux questions (`reserved`, puis `active`) :

        {'workers':  {noms des workers AYANT RÉPONDU AUX DEUX},
         'task_ids': {task_id actifs + réservés SUR CES workers}}

    Renvoie None si aucun worker ne répond (broker injoignable / flotte à l'arrêt) :
    incertitude totale → l'appelant NE réconcilie rien.

    ⚠ La photo est PARTIELLE par nature : `inspect()` est un broadcast, seuls les workers
    disponibles répondent dans le délai imparti. Un worker `--pool=solo` (chez nous : le
    worker `gpu`) exécute la tâche DANS son thread principal et ne peut donc PAS répondre
    tant qu'elle tourne — c'est-à-dire exactement quand sa tâche est bien vivante.

    Conséquence, à ne jamais oublier : **`task_ids` ne prouve JAMAIS une absence.** Seul
    `workers` dit de qui la photo est fiable. Voir `is_task_orphaned`.

    ⚠ Un worker qui n'a répondu qu'à UNE question n'y figure pas (2026-12-26, vécu : le second
    personnage d'un lot, tué 7 s après son départ). Les deux questions ont chacune leur délai :
    machine chargée, `active` restait sans réponse et `reserved` en avait une — SANS la tâche,
    puisqu'elle était en cours —, et le worker passait pour un témoin fiable. Mesuré sur un worker
    jetable au délai trop court : 14 lectures sur 52 dans ce cas. Et la file se demande d'ABORD :
    une tâche ne va que de la file vers « en cours », l'ordre inverse la manque des deux côtés.
    """
    try:
        from celery import current_app
        insp = current_app.control.inspect(timeout=timeout)
        reserved = insp.reserved()
        active = insp.active()
    except Exception:
        return None
    if active is None and reserved is None:
        return None
    workers = set(active or {}) & set(reserved or {})
    ids = set()
    for group in (active or {}, reserved or {}):
        for tasks in group.values():
            for t in (tasks or []):
                tid = t.get("id") if isinstance(t, dict) else None
                if tid:
                    ids.add(tid)
    # `busy` : les tâches EN COURS par worker ayant répondu (2026-11-11, la relance d'un worker
    # depuis WAMA demande le mot de passe s'il en a une — `service_supervision.needs_password`).
    busy = {worker: len(tasks or []) for worker, tasks in (active or {}).items()}
    return {'workers': workers, 'task_ids': ids, 'busy': busy}


def task_owner(task_id: str) -> str | None:
    """
    Nom du worker qui exécute la tâche (ex. ``'gpu@fbro-20-026'``), ou None si inconnu.

    Celery écrit ``{'pid', 'hostname'}`` dans le meta de l'état ``STARTED`` (nécessite
    ``CELERY_TASK_TRACK_STARTED = True``, cf. settings). Les noms de nœud sont STABLES
    entre redémarrages (``--hostname=gpu@%h``), ce qui permet de savoir si le worker
    propriétaire a répondu à `collect_worker_snapshot`.
    """
    try:
        from celery import current_app
        from celery.result import AsyncResult
        meta = AsyncResult(task_id, app=current_app).result
    except Exception:
        return None
    return meta.get('hostname') if isinstance(meta, dict) else None


def is_task_orphaned(task_id: str, snapshot) -> bool:
    """
    True SEULEMENT si l'on a une PREUVE POSITIVE que la tâche est morte : elle a démarré
    (`STARTED`), son worker propriétaire A RÉPONDU, et il ne l'a ni active ni réservée
    → il a redémarré sans elle (crash worker / machine).

    Ne conclut RIEN (False) dans tous les autres cas — notamment quand le propriétaire
    n'a pas répondu (worker solo occupé PAR cette tâche, ou pas encore relancé après un
    crash). Asymétrie VOULUE : laisser une card zombie en RUNNING coûte un rechargement,
    tuer une transcription de 2 h vivante coûte 2 h.

    Historique — régression du 2026-07-25 : la version initiale concluait « orpheline »
    dès que la tâche était absente de la photo, sans vérifier QUI avait répondu. Le worker
    `gpu` (solo) ne répondant pas pendant qu'il travaille, toute tâche longue était
    déclarée morte ~5 s après son lancement, alors qu'elle tournait (item basculé en
    FAILURE, polling arrêté côté front, card rouge figée).
    """
    if not task_id or not snapshot:
        return False
    if task_id in snapshot.get('task_ids', ()):
        return False
    try:
        from celery import current_app
        from celery.result import AsyncResult
        state = AsyncResult(task_id, app=current_app).state
    except Exception:
        return False
    if state != "STARTED":
        return False           # PENDING = en file légitime ; terminal = is_task_dead
    owner = task_owner(task_id)
    # Propriétaire inconnu ou muet → aucune preuve de mort → on ne touche à rien.
    return bool(owner) and owner in snapshot.get('workers', ())


#: Au-delà, on ne lit pas une file du broker en entier : incertitude → aucune conclusion.
_BROKER_SCAN_MAX = 10000


def _broker_channel():
    """Canal kombu du broker Redis (client + `sep` + clé `unacked`), ou None."""
    from celery import current_app
    conn = current_app.connection_for_read()
    try:
        ch = conn.default_channel
        return conn, ch
    except Exception:
        conn.release()
        raise


def _known_worker_nodes(client, sep: str) -> set | None:
    """Noms de nœud des workers ENREGISTRÉS auprès du broker (liaisons `pidbox`).

    Chaque worker lie sa file de contrôle `<nœud>.celery.pidbox` : la liste survit à un crash
    et les noms sont stables (`--hostname=gpu@%h`). Une liaison écrite sous un AUTRE séparateur
    (configuration antérieure à `sep=':'`) est ignorée — elle ne désigne aucun worker actuel.
    Une liaison périmée au séparateur courant (hôte renommé) empêche toute conclusion : c'est le
    sens sûr.
    """
    members = client.smembers('_kombu.binding.celery.pidbox')
    nodes = set()
    for raw in members or ():
        value = raw.decode() if isinstance(raw, bytes) else str(raw)
        parts = value.split(sep)
        if len(parts) == 3 and parts[2].endswith('.celery.pidbox'):
            nodes.add(parts[2][:-len('.celery.pidbox')])
    return nodes or None


def _broker_holds(task_id: str):
    """Le broker détient-il un message de cette tâche ? True / False, ou None si on ne sait pas.

    Parcourt les files (listes Redis, paliers de priorité compris : `gpu`, `gpu:3`…) et la
    table `unacked` (messages délivrés à un worker : réservés, à échéance différée, et — en pool
    `solo` — EN COURS d'exécution, mesuré le 2026-10-13 ; cf. `global_queue.held_messages`).
    """
    try:
        conn, ch = _broker_channel()
    except Exception:
        return None
    try:
        client = ch.client
        needle = task_id.encode()
        for key in client.scan_iter(_type='list', count=500):
            if client.llen(key) > _BROKER_SCAN_MAX:
                return None
            if any(needle in m for m in client.lrange(key, 0, -1)):
                return True
        unacked_key = getattr(ch, 'unacked_key', 'unacked')
        for _field, m in client.hscan_iter(unacked_key, count=500):
            if needle in m:
                return True
        return False
    except Exception:
        return None
    finally:
        conn.release()


def is_task_lost(task_id: str, snapshot) -> bool:
    """
    True SEULEMENT si la tâche n'est PLUS NULLE PART : état Celery `PENDING`, aucun message
    dans le broker (files + `unacked`), et TOUS les workers enregistrés ont répondu à la photo
    sans l'avoir active ni réservée.

    Le cas couvert — trou consigné le 2026-08-28, vécu le 2026-09-21 (transcription #525) :
    après un crash de l'HÔTE ENTIER, Redis repart de son dernier instantané et la méta `STARTED`
    est perdue → l'état retombe `PENDING`, et `is_task_orphaned` (qui exige `STARTED`) ne peut
    structurellement plus rien prouver. La card restait RUNNING à vie.

    Pourquoi chaque condition est nécessaire :
      - `PENDING` + absent du broker SEUL serait le signal inversé du 2026-07-25 : un worker
        `--pool=solo` occupé ne répond pas. D'où l'exigence que TOUS les nœuds connus aient
        répondu : un worker muet est le plus souvent un worker occupé — par cette tâche peut-être.
        ⚠ Corrigé le 2026-10-13 sur MESURE : cette ligne ajoutait « une tâche qu'il exécute a été
        acquittée (donc hors broker) ». C'est faux en pool `solo` — l'accusé de réception passe
        par la boucle d'événements que la tâche bloque, le message reste dans `unacked` jusqu'à
        la fin (worker jetable, celery 5.5.3 : STARTED et tenu à 5, 10, 15, 20 s, retiré à la
        fin). La conclusion ne change pas — `_broker_holds` le voit, donc rien n'est déclaré
        perdu à tort ; c'est même une garde de plus.
      - une tâche en file (non préchargée) est `PENDING` aussi : elle est dans une liste du
        broker, on la voit.
      - l'état est relu APRÈS le parcours du broker : une tâche prise entre-temps par un worker
        est passée `STARTED` (`CELERY_TASK_TRACK_STARTED`).
    """
    if not task_id or not snapshot:
        return False
    if task_id in snapshot.get('task_ids', ()):
        return False
    try:
        from celery import current_app
        from celery.result import AsyncResult
        if AsyncResult(task_id, app=current_app).state != "PENDING":
            return False
        conn, ch = _broker_channel()
        try:
            nodes = _known_worker_nodes(ch.client, getattr(ch, 'sep', ':'))
        finally:
            conn.release()
    except Exception:
        return False
    if not nodes or not nodes <= set(snapshot.get('workers', ())):
        return False           # un nœud muet → aucune preuve
    if _broker_holds(task_id) is not False:
        return False           # présent, ou broker illisible
    try:
        return AsyncResult(task_id, app=current_app).state == "PENDING"
    except Exception:
        return False


def reconcile_orphaned_running(instances, *, snapshot=None,
                               status_field: str = "status", task_field: str = "task_id",
                               running_value: str = "RUNNING", to_status: str = "FAILURE",
                               error_field: str | None = None,
                               error_message: str = "Traitement interrompu (worker arrêté)") -> int:
    """
    Réconcilie une liste d'items RUNNING dont la tâche Celery est TERMINÉE (is_task_dead)
    OU ORPHELINE (worker propriétaire relancé sans elle). Chaque item concerné bascule en
    échec RELANÇABLE. Renvoie le nombre d'items réconciliés.

    Un SEUL `inspect()` par appel (via `snapshot`). Ne touche à rien si aucun worker ne
    répond, ni si la preuve de mort n'est pas positive (cf. `is_task_orphaned`). Ignore
    les items sans task_id (peut-être tout juste démarrés — task_id pas encore persisté,
    cf. begin_processing).

    ⚠ SANS `snapshot` (l'appel des pages d'index des 10 apps), la réconciliation part EN TÂCHE
    DE FOND et l'appel rend 0 tout de suite. Mesuré le 2026-10-13 : la photo de la flotte
    (`collect_worker_snapshot`, deux interrogations de 2 s) attend un worker `--pool=solo` qui
    ne répond jamais pendant qu'il travaille — chaque page d'une app dont un élément tournait
    payait **4,2 s** (11,9 s pour la page du Transcriber). Rien n'attend le verdict dans la
    page : la card réconciliée passe en échec en base, et son poller (`WamaApp.Poller`, qui
    suit toute card non terminale) la rafraîchit. Avec `snapshot`, l'appel reste SYNCHRONE.
    """
    # Une card qui a CÉDÉ dans son lot et dont la mémoire de lancement a disparu (Redis relancé :
    # son réveil était dedans) ne serait plus jamais reprise — `batch_plan.wait_lost`, marche 4.
    # Ni photo des workers ni délai : la preuve est en base (le message de la cession) et dans la
    # mémoire, le statut relu avant d'écrire.
    from wama.common.models import JOB_AWAITING_RESOURCES
    from wama.common.services.batch_plan import wait_lost
    lost = 0
    for inst in instances:
        if (status_field == 'status' and task_field == 'task_id' and wait_lost(inst, error_field)
                and _statut_inchange(inst, status_field, JOB_AWAITING_RESOURCES)):
            _mark_reconciled(inst, status_field, task_field, to_status, error_field,
                             "Attente dans le lot interrompue : la mémoire de son lancement a "
                             "disparu (redémarrage du service) — relancer la card.")
            lost += 1
    running = [i for i in instances if getattr(i, status_field, None) == running_value]
    if not running:
        return lost
    if snapshot is None:
        _reconcile_in_background(running, status_field=status_field, task_field=task_field,
                                 running_value=running_value, to_status=to_status,
                                 error_field=error_field, error_message=error_message)
        return lost
    n = 0
    for inst in running:
        tid = getattr(inst, task_field, "") or ""
        if not tid:
            continue
        if not (is_task_dead(tid) or is_task_orphaned(tid, snapshot)
                or is_task_lost(tid, snapshot)):
            continue
        # ⚠⚠ UNE TÂCHE QUI A RÉUSSI N'EST PAS UNE TÂCHE MORTE — défaut RÉEL, trouvé le
        # 2026-09-07 par le scénario nocturne `<app>.batch_processing`.
        #
        # `is_task_dead()` répond True pour l'état Celery `SUCCESS` (son nom dit « terminal »,
        # pas « morte » — et sa docstring PRÉVIENT : « à utiliser avec un délai de grâce côté
        # appelant »). Ici il n'y avait aucun délai. Conséquence mesurée sur le converter : un
        # lot de deux conversions de 0,3 s partait en « Traitement interrompu (worker arrêté) »
        # alors que le journal du worker disait « ✓ Terminé » pour les DEUX. L'utilisateur
        # voyait deux cards ROUGES et des fichiers parfaitement convertis à côté.
        #
        # La course : la tâche publie son état `SUCCESS` au broker et écrit le statut de son
        # item — deux écritures, deux instants. Un rechargement de page tombé entre les deux
        # (et « Démarrer tout » RECHARGE, par contrat) lisait l'item encore RUNNING et la tâche
        # déjà terminée, puis ÉCRASAIT le succès en échec.
        #
        # Deux gardes, et aucune n'est de trop :
        #   1. l'état `SUCCESS` ne justifie JAMAIS un échec — le travail a été fait ; seuls
        #      `FAILURE`/`REVOKED` (is_task_dead) et l'orphelinat prouvé le justifient ;
        #   2. on RELIT la ligne avant d'écrire : si le statut a bougé depuis la photo, la
        #      tâche a fini son travail entre-temps et nous n'avons rien à dire.
        if _tache_reussie(tid):
            continue
        if not _statut_inchange(inst, status_field, running_value):
            continue
        _mark_reconciled(inst, status_field, task_field, to_status, error_field, error_message)
        n += 1
    return n + lost


def reconcile_queue_of(work_model, user, wait: bool = False) -> None:
    """La réconciliation des éléments RUNNING orphelins de la file de `user` — ce que la page
    d'index de chaque app fait à son chargement (`reconcile_orphaned_running`, en tâche de fond).
    Le motif d'échec s'écrit dans `error_message` quand le modèle l'a. Ne lève jamais : une page ne
    tombe pas parce que la flotte ne répond pas. Écrite une fois le 2026-10-30 : les dix pages
    d'index recopiaient ce bloc (avec un compteur toujours nul, l'appel de fond rendant 0), et le
    générateur ne l'émettait pas — les jumelles ne réconciliaient rien.
    Un modèle SANS propriétaire (un journal de l'instance : `InstallEvent`, 2026-11-06) se
    réconcilie en entier, quel que soit le compte qui ouvre la page qui le montre.
    `wait` : réconcilie AVANT de rendre la main, pour un compte qui n'ouvre jamais sa page — celui des
    évaluations (`model_evaluation.catch_up`, 2026-12-27) : ses cards perdues restaient « en cours »."""
    try:
        fields = {f.name for f in work_model._meta.concrete_fields}
        owned = {'user': user} if 'user' in fields else {}
        # Seuls le statut et la tâche sont lus : un élément lourd (les segments d'une
        # transcription) ne se charge pas pour être réconcilié — la règle que le transcriber
        # appliquait seul (`without_heavy_fields`).
        running = list(work_model.objects.filter(status='RUNNING', **owned)
                       .only(*[f for f in ('pk', 'status', 'task_id') if f == 'pk' or f in fields]))
        snapshot = collect_worker_snapshot() if wait and running else None
        if snapshot is not None or not wait:
            reconcile_orphaned_running(running, snapshot=snapshot,
                                       error_field='error_message' if 'error_message' in fields else None)
    except Exception:
        import logging
        logging.getLogger(__name__).debug('[reconcile] %s : réconciliation ignorée',
                                          work_model.__name__, exc_info=True)
    # Et les répétitions de lot restées sans issue (un worker tué entre la réussite d'une card et
    # l'ordonnanceur) : le passage suivant reprend (`batch_plan.resume_repetitions`, 2026-12-14).
    from wama.common.services.batch_plan import resume_repetitions
    resume_repetitions(work_model, user)


#: Une réconciliation de fond des MÊMES items, lancée par n'importe quel processus, couvre les
#: pages chargées pendant ce délai : sans ce verrou, chaque rechargement (et « Démarrer tout »
#: recharge) relançait la photo de la flotte.
RECONCILE_LOCK_S = 30


def _reconcile_in_background(running, **opts) -> None:
    """La réconciliation de `running`, hors de la requête : un fil d'exécution relit les items
    (leur statut a pu bouger), prend la photo de la flotte et réconcilie. Rien si la même
    réconciliation tourne déjà (verrou du cache partagé, tous processus)."""
    import hashlib
    import logging
    import threading

    model = type(running[0])
    pks = sorted(i.pk for i in running)
    digest = hashlib.md5(','.join(map(str, pks)).encode()).hexdigest()
    try:
        from django.core.cache import cache
        if not cache.add(f'wama:reconcile:{model._meta.label_lower}:{digest}', 1,
                         RECONCILE_LOCK_S):
            return
    except Exception:
        pass                    # cache injoignable : on réconcilie quand même, sans verrou

    def run():
        from django.db import connection
        try:
            from wama.common.utils.batch_common import without_heavy_fields
            fresh = list(without_heavy_fields(model.objects.filter(
                pk__in=pks, **{opts['status_field']: opts['running_value']})))
            snapshot = collect_worker_snapshot() if fresh else None
            if snapshot is not None:
                n = reconcile_orphaned_running(fresh, snapshot=snapshot, **opts)
                if n:
                    logging.getLogger(__name__).info(
                        "[process_control] %s : %d tâche(s) RUNNING orpheline(s) réconciliée(s) "
                        "→ échec relançable", model._meta.label_lower, n)
        except Exception as e:
            logging.getLogger(__name__).debug("[process_control] réconciliation de fond : %s", e)
        finally:
            connection.close()          # la connexion de CE fil, jamais celle de la requête

    threading.Thread(target=run, daemon=True, name='wama-reconcile').start()


#: Intervalle de veille d'un sous-processus de calcul : le battement (`heartbeat`) qui laisse la
#: tâche voir un ⏹ pendant qu'un enfant travaille.
CHILD_POLL_S = 5.0
#: Délai de grâce entre SIGTERM et SIGKILL quand un groupe d'enfants est arrêté.
CHILD_GRACE_S = 10.0


def run_child(cmd, *, cwd=None, env=None, timeout=None, heartbeat=None,
              poll_s: float = CHILD_POLL_S):
    """Lance un SOUS-PROCESSUS de calcul (moteur vendorisé : MuseTalk, CodeFormer) que l'arrêt de
    la tâche atteint — rend un `subprocess.CompletedProcess` (sorties en texte), comme
    `subprocess.run(capture_output=True, text=True)`.

    Jusqu'au 2026-11-04 ces moteurs passaient par `subprocess.run` : ⏹ ne les atteignait pas (la
    tâche ne voit l'arrêt que par sa progression, `TaskContext.check_current`, et rien ne
    progressait pendant l'attente), et une limite de durée ne tuait que l'enfant direct, pas ses
    propres enfants (ffmpeg). Ici l'enfant ouvre son GROUPE de processus ; toutes les `poll_s`
    secondes, `heartbeat()` est appelé — la progression de la glu, qui lève `LaunchSuperseded` si
    l'élément a été arrêté ou relancé ; et à toute sortie anticipée (arrêt, `timeout`, limite de
    durée du squelette, signal), le groupe entier est arrêté avant que l'exception ne remonte.
    `timeout` dépassé : `subprocess.TimeoutExpired`, comme `subprocess.run`."""
    import subprocess
    import tempfile
    import time
    deadline = time.monotonic() + timeout if timeout else None
    # Des fichiers plutôt que des tubes : un enfant bavard ne bloque jamais sur un tube plein
    # pendant qu'on attend sa fin.
    with tempfile.TemporaryFile(mode='w+') as out, tempfile.TemporaryFile(mode='w+') as err:
        child = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=out, stderr=err, text=True,
                                 start_new_session=True)
        try:
            while True:
                try:
                    child.wait(timeout=poll_s)
                    break
                except subprocess.TimeoutExpired:
                    if deadline is not None and time.monotonic() >= deadline:
                        raise subprocess.TimeoutExpired(cmd, timeout) from None
                    if heartbeat is not None:
                        heartbeat()
        finally:
            if child.poll() is None:
                _stop_child_group(child)
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(cmd, child.returncode, out.read(), err.read())


def _stop_child_group(child) -> None:
    """SIGTERM au groupe de l'enfant, SIGKILL après `CHILD_GRACE_S` ; l'enfant seul là où les
    groupes n'existent pas (Windows)."""
    import os
    import signal
    import subprocess
    if not hasattr(os, 'killpg'):
        child.kill()
        child.wait()
        return
    try:
        os.killpg(child.pid, signal.SIGTERM)
        child.wait(timeout=CHILD_GRACE_S)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.wait()
    except ProcessLookupError:
        pass
    # Le meneur parti, des membres du groupe peuvent lui survivre : le groupe est vidé.
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def _pid_alive(pid) -> bool:
    """Le processus `pid` existe-t-il sur CETTE machine ? En cas de doute (droits), oui."""
    import os
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (PermissionError, ValueError, TypeError, OSError):
        return True
    return True


def dies_with_us() -> dict:
    """Les arguments de `subprocess.run` d'un programme que le noyau tue avec le processus qui l'attend
    (`PR_SET_PDEATHSIG`) : un pip qui survivrait à son worker écrirait encore dans un environnement dont
    le verrou est tombé avec lui (`environment_builder.environment_written`). Rien sous Windows."""
    import os
    import signal
    if os.name == 'nt':
        return {}
    import ctypes
    prctl = ctypes.CDLL(None).prctl                     # lu ici : après le fork, plus aucun import
    return {'preexec_fn': lambda: prctl(1, signal.SIGKILL)}


def start_ticks(pid) -> int | None:
    """L'instant de démarrage du processus `pid` selon le noyau (`/proc/<pid>/stat`, champ 22) —
    None s'il n'existe pas, ou ne se lit pas. Deux processus qui se succèdent sous le même numéro n'ont
    pas le même : c'est la seule identité d'un processus qui survive à un `exec` (Celery `--detach`,
    `python -m`)."""
    try:
        with open(f'/proc/{int(pid)}/stat') as stat:
            # Le nom du programme (2ᵉ champ) peut porter des espaces : on lit après sa parenthèse.
            return int(stat.read().rsplit(')', 1)[1].split()[19])
    except (OSError, ValueError, TypeError, IndexError):
        return None


def process_identity(pid) -> str | None:
    """Ce qui distingue CE processus de tout autre qui porterait un jour son numéro : l'espace de pid où
    il vit (`resource_governor._pid_space`, démarrage de la machine compris) et l'instant où il est né
    (`start_ticks`). Un numéro se réattribue (après `wsl --shutdown` ils repartent de bas) ; à retenir
    avec le `pid` quand la preuve de sa mort doit tenir au-delà. '' : il n'existe pas. None : on ne SAIT
    pas (hors Linux, lecture refusée) — ce n'est jamais une preuve de mort (la règle de `_pid_alive`)."""
    from wama.common.services.resource_governor import _pid_space
    space = _pid_space()
    if space is None:
        return None
    ticks = start_ticks(pid)
    if ticks is None:
        return None if _pid_alive(pid) else ''
    return f'{space}:{ticks}'


def is_task_on_dead_process(task_id: str, hostname: str, born: str = '') -> bool:
    """PREUVE POSITIVE de mort (2026-09-24) : la tâche a démarré (`STARTED`) sur le worker
    `hostname` — donc sur cette machine —, dans un processus qui n'existe plus.

    C'est la preuve que le worker RELANCÉ détient à son démarrage : il sait son nom, il voit les
    processus de la machine. Elle ne dépend d'aucun `inspect()` (le worker `gpu`, en pool `solo`,
    ne répond pas pendant une tâche — le signal inversé du 25/07). Un pid RÉUTILISÉ par un autre
    processus se lit « vivant » : on ne conclut pas, c'est le côté sûr de l'asymétrie — sauf si
    l'appelant a retenu l'identité du processus à l'entrée de la tâche (`born`, `process_identity`).
    """
    if not task_id or not hostname:
        return False
    try:
        import os
        from celery import current_app
        from celery.result import AsyncResult
        res = AsyncResult(task_id, app=current_app)
        if res.state != 'STARTED':
            return False
        meta = res.result
    except Exception:
        return False
    if not isinstance(meta, dict) or meta.get('hostname') != hostname:
        return False
    pid = meta.get('pid')
    if not pid or int(pid) == os.getpid():
        return False
    if born:
        now = process_identity(pid)
        return now is not None and now != born
    return not _pid_alive(pid)


def work_models():
    """Les modèles qu'un worker Celery peut traiter : ceux des apps WAMA qui portent la paire
    conventionnelle `status` + `task_id` (les défauts de cette brique). Lue sur la FORME, pas
    sur un registre : un worker exécute aussi les apps sans adaptateur d'aperçu (Lab, jumelles)."""
    from django.apps import apps
    found = []
    for m in apps.get_models():
        if m.__module__.split('.')[0] not in ('wama', 'wama_lab', 'wama_data'):
            continue
        names = {f.name for f in m._meta.get_fields()}
        if {'status', 'task_id'} <= names:
            found.append(m)
    return found


def reconcile_dead_worker_tasks(hostname: str, *,
                                error_message: str = ("Traitement interrompu : le worker "
                                                      "s'est arrêté. Relancer l'élément.")) -> list:
    """Bascule en échec RELANÇABLE chaque élément RUNNING dont la tâche a démarré sur le worker
    `hostname` dans un processus mort (`is_task_on_dead_process`). Rend [(app_label, modèle,
    pk)]. Appelée au démarrage d'un worker (`wama/celery.py`, `worker_ready`) et par
    `manage.py worker_died` ; idempotente. Mêmes gardes que `reconcile_orphaned_running` : un
    succès n'est jamais écrasé, une ligne qui a bougé n'est pas réécrite. La card le voit à son
    prochain rafraîchissement : son polling lit le statut, aucun rechargement de page."""
    done = []
    for model in work_models():
        error_field = 'error_message' if any(
            f.name == 'error_message' for f in model._meta.get_fields()) else None
        try:
            rows = list(model.objects.filter(status='RUNNING').exclude(task_id='')
                        .exclude(task_id__isnull=True))
        except Exception:
            continue
        for inst in rows:
            tid = inst.task_id or ''
            if not is_task_on_dead_process(tid, hostname):
                continue
            if _tache_reussie(tid) or not _statut_inchange(inst, 'status', 'RUNNING'):
                continue
            _mark_reconciled(inst, 'status', 'task_id', 'FAILURE', error_field, error_message)
            done.append((model._meta.app_label, model.__name__, inst.pk))
    return done


def _tache_reussie(task_id: str) -> bool:
    """La tâche s'est-elle terminée en SUCCÈS ? (≠ « morte » — cf. `reconcile_orphaned_running`)"""
    try:
        from celery import current_app
        from celery.result import AsyncResult
        return AsyncResult(task_id, app=current_app).state == "SUCCESS"
    except Exception:
        return False        # incertitude → on ne protège pas, les autres gardes jouent


def _statut_inchange(instance, status_field: str, running_value: str) -> bool:
    """Relit la ligne : le statut est-il TOUJOURS celui de la photo ?

    Ferme la fenêtre entre la lecture et l'écriture — c'est elle qui laissait un `FAILURE`
    écraser un `SUCCESS` écrit une fraction de seconde plus tôt par la tâche elle-même.
    """
    try:
        frais = type(instance).objects.filter(pk=instance.pk).values_list(
            status_field, flat=True).first()
    except Exception:
        return True         # pas de relecture possible → comportement d'avant
    return frais == running_value


def refuse_crash_redelivery(task, instance, *,
                            status_field: str = "status", task_field: str = "task_id",
                            to_status: str = "FAILURE", error_field: str | None = None,
                            error_message: str = ("Interrompu par un arrêt brutal du worker "
                                                  "(crash machine) — relancer manuellement.")) -> bool:
    """
    Garde ANTI-BOUCLE-DE-CRASH pour les tâches lourdes (GPU) — à appeler EN TÊTE
    d'une tâche ``bind=True``.

    Si le message broker de l'exécution courante est marqué ``redelivered`` — worker
    mort SANS acquitter (freeze machine, kill -9) —, ne PAS ré-exécuter aveuglément :
    c'est précisément cette exécution qui a tué le worker. Sans cette garde, Redis
    re-livre le message à CHAQUE démarrage du worker et la machine re-gèle en boucle
    (vécu 23-25/07/2026 : diarisation pyannote du transcriber).

    Les messages en file jamais préchargés ne portent pas le flag ``redelivered`` :
    un batch en attente survit normalement à un restart. Seul cas de faux positif :
    message préchargé puis requeué par un arrêt propre (rare avec
    ``--prefetch-multiplier=1``) → l'item passe en échec relançable, pas de perte.

    Renvoie True si l'exécution doit être abandonnée (l'item est déjà basculé en
    échec relançable) ; l'appelant fait simplement ``return``.
    """
    try:
        info = getattr(getattr(task, "request", None), "delivery_info", None) or {}
        redelivered = bool(info.get("redelivered"))
    except Exception:
        redelivered = False
    if not redelivered:
        return False
    # Une ATTENTE de ressources n'a rien exécuté : la re-livraison n'est pas un crash. Son message
    # est un `retry` à échéance, que le worker tient sans l'acquitter jusqu'à l'heure ; à l'arrêt du
    # worker, kombu le rend à la file marqué `redelivered` (`kombu/transport/redis.py`,
    # `_do_restore_message`). Vécu le 2026-12-15 : à la relance de WAMA, les trois cards
    # VibeVoice-ASR-HF qui attendaient la carte ont été basculées « crash machine ».
    from wama.common.models import JOB_AWAITING_RESOURCES
    if getattr(instance, status_field, None) == JOB_AWAITING_RESOURCES:
        return False
    # Message PÉRIMÉ : l'élément a été relancé depuis sous une AUTRE tâche. On abandonne ce message
    # sans toucher l'élément — le marquer en échec écraserait le résultat de la relance. Vécu le
    # 2026-09-29 (card #741) : une 1ʳᵉ exécution tombée pendant une relance de WAMA (Redis coupé),
    # la card relancée et RÉUSSIE à 02:21, puis l'ancien message re-livré à 09:57 (délai de
    # visibilité écoulé) l'a basculée en « crash machine ». Seul le cas re-livré est concerné :
    # comparer les identifiants de TOUT message renverrait une tâche légitime d'une app qui ne
    # tient pas son `task_id` à jour.
    current = getattr(instance, task_field, '') or ''
    own = getattr(getattr(task, "request", None), "id", None)
    if current and own and current != own:
        import logging
        logging.getLogger(__name__).info(
            "message re-livré périmé pour %s #%s (tâche %s, courante %s) : abandonné",
            type(instance).__name__, getattr(instance, 'pk', None), own, current)
        return True
    _mark_reconciled(instance, status_field, task_field, to_status, error_field, error_message)
    return True
