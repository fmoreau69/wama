"""
WAMA Common — Les VUES DE PROGRESSION : fabrique commune (`make_progress_views`).

Deux vues par app, écrites à la main dans les dix jusqu'au 2026-10-03 (`ROUTE §11 #37`) :

  - `progress(request, pk)` — le suivi d'UNE card : même squelette partout (lecture par
    `visible_or_404`, progression du cache `<app>_progress_<id>` sinon de la base, statut, erreur,
    ETA par `eta_estimator.estimate`), autour duquel chaque app ajoutait ses clés propres ;
  - `global_progress(request)` — la barre de file : chacune recomptait total / en cours /
    terminés / échoués avec TROIS formules de progression d'ensemble et QUATRE vocabulaires de
    clés (`done`/`success`, `failed`/`failure`/`error`), que le JS commun
    `wama-global-progress.js` absorbait en acceptant toutes les graphies.

La fabrique rend UNE formule et un payload au vocabulaire COMPLET ; les spécificités d'app sont
des crochets (le modèle de `make_batch_views`, `ROUTE §11 #36`, dont elle reprend `progress_of`).

UNE FORMULE de progression d'ensemble — celle du CONTRAT de la barre commune, pas une neuve :
`wama-global-progress.js` dérive `done / total` quand l'endpoint ne la donne pas, et sa ligne de
stats sépare « terminé » et « échoué ». Un élément RÉUSSI compte 100, un élément EN COURS sa
progression vivante (cache puis base), tout autre élément 0 — un échec n'est pas terminé. C'est
la formule de l'app de référence (describer) ; les écarts mesurés le 2026-10-03 (un échec compté
100 par le composer, ou à sa progression par d'autres) étaient des dérives, pas des choix.

Usage (views.py de l'app) :
    from wama.common.utils.progress_views import make_progress_views
    _pv = make_progress_views(work_model=Description, get_user=get_user, app_id='describer',
                              eta_for=_eta_triplet, extra=_progress_extra)
    progress, global_progress = _pv['progress'], _pv['global_progress']
"""
from django.core.cache import cache
from django.http import JsonResponse

from wama.common.services.process_runs import OPEN_STATES

#: Ce qui reçoit une estimation de durée (un élément terminé n'a plus rien à estimer) : en attente, ou
#: EN VOL — l'ensemble du serveur (`OPEN_STATES`), attente de ressources comprise.
ESTIMATED = ('PENDING', *OPEN_STATES)


def _bounded(value) -> int:
    try:
        return max(0, min(100, int(value or 0)))
    except (TypeError, ValueError):
        return 0


#: Le statut que la barre de file donne à un élément RÉUSSI dont une étape est périmée (2026-11-08) :
#: il a un résultat (compté dans `success`, son ⬇ reste servi) mais il est à refaire — hors de
#: « terminé » à l'écran (`stale`) et compté 0 dans la progression d'ensemble.
SHOWN_STALE = 'STALE'


def queue_progress(rows) -> dict:
    """Les compteurs d'une file et sa progression d'ensemble, au vocabulaire COMPLET.
    `rows` : itérable de `(statut, progression vivante)` — `SHOWN_STALE` pour un réussi périmé."""
    total = pending = running = success = failure = stale = 0
    acc = 0
    for status, live in rows:
        total += 1
        if status == SHOWN_STALE:
            success += 1
            stale += 1
        elif status == 'SUCCESS':
            success += 1
            acc += 100
        elif status == 'FAILURE':
            failure += 1
        elif status in OPEN_STATES:
            running += 1
            acc += live
        else:
            pending += 1
    return {
        'total': total, 'pending': pending, 'running': running,
        'success': success, 'failure': failure,
        # Alias du contrat de `wama-global-progress.js` (`done`/`failed`) : les deux graphies
        # sont ÉMISES, le JS n'a plus à en deviner une.
        'done': success, 'failed': failure,
        # Les réussis PÉRIMÉS, parmi `success` (2026-11-08) : la barre les dit à part.
        'stale': stale,
        # Ce que lanceraient les périmètres du menu ▾ de « tout lancer » (`item_views.START_SCOPES`,
        # 2026-10-29) : la barre grise une entrée sans objet et en affiche le nombre.
        'unfinished': pending + failure, 'relaunchable': total - running,
        'overall_progress': int(acc / total) if total else 0,
    }


def request_user(request):
    """L'utilisateur d'une requête de file : le compte connecté, sinon le compte anonyme partagé
    — la règle des dix apps (chacune la réécrivait dans son `_get_user`) et du générateur."""
    if request.user.is_authenticated:
        return request.user
    from wama.accounts.views import get_or_create_anonymous_user
    return get_or_create_anonymous_user()


def make_progress_views(*, work_model, app_id: str, get_user=request_user,
                        progress_field: str = 'progress',
                        progress_of=None, error_field: str = 'error_message', eta_for=None,
                        eta_fallback=None, extra=None, pipeline_model=None, queryset=None,
                        domains=None, read_lookup=None):
    """Les vues de FILE d'une app : `{'progress': vue(request, pk), 'global_progress':
    vue(request), 'download_all': vue(request)}` — la troisième (2026-10-17) est le ZIP de la
    file que compte la deuxième, sur la même déclaration.

    Args:
        work_model     : le modèle de l'élément de file (porte `status`, la progression, l'erreur).
        get_user       : callable(request) -> utilisateur ; défaut `request_user` (connecté, sinon
                         anonyme). Le converter passe `request.user` (vues `@login_required`).
        app_id         : préfixe de la clé de cache publiée par le squelette de tâche
                         (`<app>_progress_<pk>`, `task_skeleton.TaskContext.progress`).
        progress_field : champ de progression ENREGISTRÉE (anonymizer : `blur_progress`).
        progress_of    : callable(élément) -> progression VIVANTE, quand elle n'est pas au cache
                         `<app>_progress_<pk>` sous forme d'entier — même crochet que
                         `make_batch_views` (reader : un dict `{'pct': …}` ; anonymizer : la clé
                         `media_progress_<pk>`). Reçoit l'élément, ou pour la barre de file une
                         ligne qui porte `pk`, `id` et le champ enregistré.
        error_field    : champ du message d'échec.
        eta_for        : callable(élément) -> `(clé, taille, unité)` ou `(clé, taille, unité,
                         modèle_chargé)` — le triplet que l'app passe à `eta_estimator.estimate`,
                         déclaré une fois. Absent ou `None` rendu : pas d'estimation.
                         ⚠ Une card à process dont les process déclarent leur ETA
                         (`ProcessSpec.eta`) est estimée par `process_runs.launch_eta` — la
                         somme de ce que joue le lancement ; `eta_for` ne sert plus qu'aux apps à
                         un seul process.
        eta_fallback   : callable(élément) -> secondes, quand l'estimation apprise est vide
                         (composer : durée × `gen_factor` du catalogue + surcoût).
        extra          : callable(élément) -> dict — les clés PROPRES que le JS de l'app lit
                         (URLs de résultat, texte partiel, réglages affichés…). Fusionnées en
                         dernier : elles complètent le payload commun.
        pipeline_model : à ne passer que pour s'ÉCARTER du modèle déclaré par le pipeline de
                         l'app (`register_app_pipeline(model_of=…)`, lu par défaut) :
                         callable(élément) -> clé de modèle passée à `card_view`. Sans pipeline,
                         ni `processes` ni `shown_state`.
        queryset       : callable(user) -> les éléments que compte la barre de file ; défaut :
                         ceux de l'utilisateur (`filter(user=user)`).
        domains        : dict `{nom: callable(queryset) -> queryset}` — barres PAR DOMAINE
                         (imager : image / vidéo). Le payload porte chaque domaine sous son nom,
                         et le PREMIER à plat (les clés historiques de la page). Absent : DÉRIVÉ
                         de la déclaration (2026-11-01, `app_modes.domain_filters`) quand plusieurs
                         domaines partagent la card de `work_model` — l'imager l'écrivait à la main.
        read_lookup    : callable(user, pk) -> élément, quand la lecture n'est pas
                         `visible_or_404(work_model, user, pk=pk)`.
    """

    def _domains():
        # Lu à la REQUÊTE, pas à l'appel de la fabrique : la spec de détail s'enregistre au
        # `ready()` de l'app, que l'import d'un module de vues peut précéder.
        if domains is not None:
            return domains
        from wama.common.utils.app_modes import domain_filters
        from wama.common.utils.detail_registry import DetailRegistry
        surface = DetailRegistry.surface_of(work_model)
        return domain_filters(work_model._meta.app_label, surface) if surface else {}

    def _live(item):
        if progress_of is not None:
            try:
                return _bounded(progress_of(item))
            except Exception:
                pass
        cached = cache.get(f'{app_id}_progress_{item.pk}')
        return _bounded(cached if cached is not None else getattr(item, progress_field, 0))

    def _estimate(item):
        # Une card à PROCESS dont les process déclarent leur ETA (`ProcessSpec.eta`) : la somme
        # de ceux que ce lancement joue (2026-10-05). Un seul triplet par app donnait au rendu
        # seul du composer la durée d'une partition + d'un rendu, et à une transcription
        # diarisée celle de la seule transcription.
        from wama.common.services.process_runs import launch_eta
        try:
            seconds = launch_eta(item) or 0.0
        except Exception:
            seconds = 0.0
        if seconds:
            return seconds
        if eta_for is not None:
            try:
                triplet = eta_for(item)
            except Exception:
                triplet = None
            if triplet:
                from wama.model_manager.services.eta_estimator import estimate
                key, size, unit = triplet[:3]
                # Sans 4ᵉ élément, l'app ne SAIT pas si le modèle est chargé : le gouverneur tranche
                # (`eta_estimator.pays_load`, 2026-10-27) — il le supposait chargé.
                loaded = triplet[3] if len(triplet) > 3 else None
                try:
                    seconds = float(estimate(key, size=size, unit=unit, model_loaded=loaded) or 0)
                except Exception:
                    seconds = 0.0
        if not seconds and eta_fallback is not None:
            try:
                seconds = float(eta_fallback(item) or 0)
            except Exception:
                seconds = 0.0
        return seconds if seconds > 0 else None

    def _pipeline(item):
        from wama.common.services.process_pipeline import card_view, pipeline_of
        if pipeline_of(item) is None:
            return None
        if pipeline_model is None:          # le modèle DÉCLARÉ par le pipeline de l'app
            return card_view(item, preloaded=True)
        try:
            model_key = pipeline_model(item)
        except Exception:
            model_key = None
        return card_view(item, model_key, preloaded=True)

    def _read(request, pk):
        user = get_user(request)
        if read_lookup is not None:
            return read_lookup(user, pk)
        from wama.common.utils.scoping import visible_or_404
        return visible_or_404(work_model, user, pk=pk)   # LECTURE : le sien, ou reçu (F7)

    def progress(request, pk):
        item = _read(request, pk)
        failed = item.status == 'FAILURE'
        message = (getattr(item, error_field, '') or '') if failed else ''
        data = {
            'id': item.pk,
            'status': item.status,
            'progress': _live(item),
            # Les deux graphies d'avant (`error` / `error_message`), toujours présentes, vides
            # hors échec : un message d'un échec PASSÉ ne se montre pas sur une card relancée.
            'error': message,
            'error_message': message,
        }
        # UNE fenêtre de lecture pour l'ETA et la bande des process (`preload` … `release`) :
        # lignes lues une fois, et `applies` — qui résout le backend du modèle — demandé une fois.
        from wama.common.services.process_pipeline import pipeline_of, preload, release
        if pipeline_of(item) is not None:
            preload([item])
        try:
            if item.status in ESTIMATED:
                seconds = _estimate(item)
                if seconds is not None:
                    data['estimated_seconds'] = seconds
            view = _pipeline(item)
        finally:
            release(item)
        if view is not None:
            # Les PROCESS bougent pendant le traitement (`WamaApp.updateProcessRows`) ; `status`
            # reste celui de l'ÉLÉMENT — c'est lui qui dit « en vol » au front.
            data['processes'], data['shown_state'] = view[0], view[1]
        # Le LOT de l'élément (2026-11-13, relevé par Fabien : une card devenue lot par ses pistes
        # séparées n'apparaissait en lot qu'après F5) : un traitement peut faire naître des cards
        # dans son lot (`derived_cards`). La brique de file (`queue-actions.js`) compare ce total à
        # ce que la page montre — la forme de `batch_state`, sans ses compteurs (relu à chaque tour).
        from wama.common.utils.batch_common import batch_of
        lot = batch_of(item)
        if lot is not None:
            data['batch'] = {'id': lot.pk, 'total': lot.total}
        # Ses cards DÉRIVÉES naissent dans LEUR lot (`derived_cards.family_lot`, 2026-11-23 ;
        # seule ou fille d'un lot, 2026-11-24) : le total de son lot ne bouge plus, c'est ce
        # compte que la file compare à ce qu'elle montre sous la card. Celles d'une famille
        # d'avant, restées dans le lot de leur source, sont déjà dans le total ci-dessus.
        # Dit AUSSI sans lot (2026-12-25) : une card ajoutée puis lancée sans recharger n'est rangée
        # dans son lot qu'à l'ouverture de la page là où l'app ne l'y range pas à l'ajout — ses
        # cards nées n'étaient annoncées par rien.
        derived = getattr(item, 'derived_cards', None)
        if derived is not None:
            count = derived.count()
            if count and lot is not None and lot.total > 1:
                from wama.common.utils.batch_common import batch_elements
                mates = {e.pk for e in batch_elements(lot, type(item))}
                count = sum(1 for pk in derived.values_list('pk', flat=True)
                            if pk not in mates)
            data['derived'] = count
        if extra is not None:
            data.update(extra(item) or {})
        # Une répétition (« plusieurs passages », 2026-12-04) : entre deux passages, la card réussie va
        # repartir — dite finie, la page cesserait de la suivre. Depuis la marche 5 de l'ordonnanceur de
        # lot, elle attend que toutes les cards du lot aient fini ce passage, le compte lu sur ses
        # révisions (`process_control.passes_of`).
        from wama.common.utils.process_control import passes_of
        passes = passes_of(item, app_id) if item.status != 'FAILURE' else {}
        if passes:
            data['passes'] = {'number': passes['number'], 'total': passes['total']}
            if item.status == 'SUCCESS' and passes['number'] < passes['total']:
                data['status'] = 'RUNNING'
        return JsonResponse(data)

    def _counts(qs):
        # UNE requête sur trois colonnes : la barre interroge toutes les 2 à 3 s, et charger
        # chaque élément entier a coûté jusqu'à 0,7 s par appel (transcriber, 2026-10-03).
        rows = list(qs.values_list('pk', 'status', progress_field))
        # Les réussis PÉRIMÉS (2026-11-08) : une requête de plus, sur les lignes de process — une
        # app sans pipeline n'en a pas.
        from wama.common.services.process_pipeline import app_pipeline
        from wama.common.services.process_runs import stale_ids
        stale = (stale_ids(work_model, [pk for pk, status, _ in rows if status == 'SUCCESS'])
                 if app_pipeline(work_model._meta.app_label) is not None else set())
        return queue_progress(
            (SHOWN_STALE if status == 'SUCCESS' and str(pk) in stale else status,
             _live(_Row(pk, stored, progress_field)) if status in OPEN_STATES else 0)
            for pk, status, stored in rows)

    def _queue(request):
        user = get_user(request)
        qs = queryset(user) if queryset is not None else work_model.objects.filter(user=user)
        # Une page de démonstration montre les cards du scénario : la file du compte ne s'y compte pas.
        from wama.common.services.demo_replay import comes_from_a_demo
        return qs.none() if comes_from_a_demo(request) else qs

    def global_progress(request):
        qs = _queue(request)
        by_domain = _domains()
        if not by_domain:
            return JsonResponse(_counts(qs))
        payload, first = {}, None
        for name, narrow in by_domain.items():
            payload[name] = _counts(narrow(qs))
            first = first or payload[name]
        return JsonResponse({**first, **payload})

    def download_all(request):
        """⬇ « Télécharger tout » de la barre de file (2026-10-17) : le ZIP des résultats de la
        file que compte `global_progress` — la MÊME déclaration (`queryset`, `domains`), donc le ⬇
        rendu prêt par la barre (au moins un terminé) a toujours quelque chose à servir. Les
        entrées s'écrivent par `batch_views.zip_elements`, l'écrivain du ZIP de lot. `?domain=`
        (imager) borne à une file de domaine ; `?format=` (apps late-binding) choisit le rendu."""
        import datetime

        from django.http import FileResponse
        from wama.common.utils.batch_views import zip_elements
        if request.method != 'GET':
            from django.http import HttpResponseNotAllowed
            return HttpResponseNotAllowed(['GET'])
        qs = _queue(request)
        domain = request.GET.get('domain') or ''
        if domain:
            by_domain = _domains()
            if domain not in by_domain:
                return JsonResponse({'error': f'file inconnue : {domain}'}, status=400)
            qs = by_domain[domain](qs)
        qs = qs.filter(status='SUCCESS').order_by('pk')
        if not qs.exists():
            return JsonResponse({'error': 'Aucun résultat à télécharger'}, status=404)
        buf, fmt = zip_elements(work_model, qs, request)
        parts = [app_id, 'all'] + [p for p in (domain, fmt) if p] + [str(datetime.date.today())]
        return FileResponse(buf, as_attachment=True, filename='_'.join(parts) + '.zip')

    progress.__name__, global_progress.__name__ = 'progress', 'global_progress'
    download_all.__name__ = 'download_all'
    # Chaque vue porte son modèle (2026-11-02) : on retrouve parmi les routes d'une app LA vue
    # qu'elle a câblée, avec SES réglages (`progress_field`, `progress_of`…) — une fabrique
    # reconstruite avec les défauts ne lit pas la progression de l'anonymizer (`blur_progress`).
    # Un décorateur (`require_GET`, `login_required`) recopie l'attribut (`functools.wraps`).
    for view in (progress, global_progress, download_all):
        view.work_model = work_model
    progress.element_model = work_model           # ce que désigne son numéro, pour la garde d'un élément REÇU
    return {'progress': progress, 'global_progress': global_progress, 'download_all': download_all}


class _Row:
    """Ce que la progression vivante lit d'un élément, pour une ligne de `values_list` (aucune
    instance chargée) : `pk`, `id` et le champ de progression enregistrée."""

    def __init__(self, pk, stored, field):
        self.pk = self.id = pk
        setattr(self, field, stored)
