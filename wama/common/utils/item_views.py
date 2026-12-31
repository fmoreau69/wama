"""
WAMA Common — Les vues d'ÉLÉMENT et de FILE : ▶ d'une card, ▶ de la file, 🗑 de la file
(`make_item_views`, `WAMA_APP_GENERATION_ROUTE.md §11 #39`) ; puis les autres gestes d'une card,
⏹ ⬇ 🗑 ⧉ ⚙ (2026-11-01, `§11 #42` ④), lus à la déclaration que l'app donne déjà à sa fabrique
de lot (`batch_views.element_declaration`) — l'enhancer les écrivait deux fois, une par domaine.

Trois vues écrites à la main dans les dix apps jusqu'au 2026-10-29 — trente copies d'un même corps
(`begin_processing`, puis la tâche, puis `task_id`), quatre formes de refus, six vocabulaires de
réponse —, et un QUATRIÈME exemplaire du ▶ dans l'outil `start_<app>` de l'assistant
(`tool_api._triad_fns`), dont la sélection de « tout lancer » avait divergé du bouton dans cinq
apps. Elles sont ici UNE fois, sur le modèle de `make_batch_views` (#36) et de
`make_process_start_view` (#38), dont elles reprennent les crochets et leurs noms.

UN GESTE, DEUX PORTES (la règle du ▶ d'un process, 2026-10-14) : `start_one_item` et
`start_queue` sont le geste ; la vue le traduit en HTTP, l'outil de l'assistant en réponse
d'outil. La fabrique INSCRIT sa déclaration pour le modèle de l'élément (`declaration_for`) :
l'outil la lit au lieu de redire la tâche, la remise à zéro et la sélection — une jumelle générée
qui appelle la fabrique a donc son ▶ d'assistant sans rien déclarer de plus.

Usage (views.py de l'app) :
    from wama.common.utils.item_views import make_item_views
    _iv = make_item_views(work_model=ReadingItem, app_id='reader', task=read_document_task,
                          reset_on_start=_reset_for_relaunch, batch_model=BatchReadingItem)
    start = _iv['start']
    start_all = _iv['start_all']
    clear_all = _iv['clear_all']

L'accès à l'app n'est pas une affaire de vue : `accounts.middleware.AppAccessMiddleware` le
juge pour TOUTES ses routes (R215, garde `tests_access_points`).
"""
import logging
import sys
from copy import copy as shallow_copy
from dataclasses import dataclass

from django.core.cache import cache
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_POST

from wama.common.models import JOB_FAILURE, JOB_PENDING, JOB_RUNNING, JOB_SUCCESS
from wama.common.services.process_runs import OPEN_STATES
from wama.common.utils.progress_views import request_user

logger = logging.getLogger(__name__)

#: Ce que lance « tout lancer » quand l'app ne dit rien : les éléments en attente.
DEFAULT_PENDING = {'status': JOB_PENDING}

#: Les éléments EN VOL : en cours, ou déjà partis attendre leurs ressources. « Tout lancer » ne
#: les relance pas, « tout effacer » ne les retire pas (on ne retire pas sous une tâche qui écrit).
IN_FLIGHT = tuple(sorted(OPEN_STATES))

#: Les PÉRIMÈTRES que l'utilisateur choisit au menu ▾ de « tout lancer » (Fabien, 2026-10-29 :
#: « un menu déroulant pour que l'utilisateur précise son choix »). Le clic principal garde la
#: règle que l'app DÉCLARE (`pending` / `pending_exclude`). Clé → (libellé, filtre, exclusion,
#: compteur de la barre de file qui dit combien il en lance — `progress_views.queue_progress`).
#: Les clés parlent le vocabulaire du FILTRE de la barre (`queue_view`, `failure`, `success`).
#: Un filtre est un dict de colonnes, ou une fonction `(queryset) -> queryset` quand ce qu'il juge
#: ne vit pas sur l'élément (les PÉRIMÉS, 2026-11-08 : sur ses lignes de process).


def stale_only(queryset):
    """Les éléments PÉRIMÉS de `queryset` — réussis dont une ligne de process est périmée : la
    MÊME lecture que le compteur de la barre de file (`process_runs.stale_ids`, une requête), pour
    que « Périmés » lance ou efface exactement ce que la barre compte (Fabien, 2026-11-08 : « ajouter
    la modalité périmés aux boutons lancer et effacer »)."""
    from wama.common.services.process_runs import stale_ids
    ids = stale_ids(queryset.model, queryset.filter(status=JOB_SUCCESS).values_list('pk', flat=True))
    return queryset.filter(pk__in=list(ids))


def narrowed(queryset, scope_filter):
    """`queryset` borné par le filtre d'un périmètre — colonnes (dict) ou fonction."""
    return scope_filter(queryset) if callable(scope_filter) else queryset.filter(**scope_filter)


#: Ordre (Fabien, 2026-11-08, celui de la barre) : ce qui attend, ce qui est à refaire, l'échec.
START_SCOPES = {
    'pending': ('En attente', {'status': JOB_PENDING}, {}, 'pending'),
    'stale': ('Périmés', stale_only, {}, 'stale'),
    'failure': ('Échecs', {'status': JOB_FAILURE}, {}, 'failure'),
    'unfinished': ('Non réussis', {}, {'status': JOB_SUCCESS}, 'unfinished'),
    'all': ('Tout relancer', {}, {}, 'relaunchable'),
}
#: Les périmètres du menu ▾ de « tout effacer » — le clic principal efface toute la file (hors vol).
CLEAR_SCOPES = {
    'success': ('Terminés', {'status': JOB_SUCCESS}, 'success'),
    'stale': ('Périmés', stale_only, 'stale'),
    'failure': ('Échecs', {'status': JOB_FAILURE}, 'failure'),
    'pending': ('En attente', {'status': JOB_PENDING}, 'pending'),
}


#: Le champ que la page joint à « lancer / effacer la file » quand un filtre la réduit (classeur, statut,
#: recherche) : les cards qu'elle MONTRE (Fabien, 2026-12-24 : ces deux gestes n'agissent que sur ce qu'on voit). La page le
#: dit, le serveur ne refait pas la règle du filtre (`wama-binders.js`, `paint`).
SHOWN = 'shown'


def shown_ids(request):
    """Les cards que la page montre (`SHOWN` : liste JSON, ou clés séparées par des virgules dans un
    formulaire) ; None quand elle ne le dit pas — la file n'est pas filtrée. Une liste VIDE ne vaut pas
    « tout » : rien n'est montré, rien n'est touché. Illisible : refusé (`ValueError`)."""
    import json
    if (request.content_type or '').startswith('application/json'):
        try:
            posted = json.loads(request.body or '{}')
        except ValueError:
            raise ValueError('requête illisible')
        found = posted.get(SHOWN) if isinstance(posted, dict) else None
        if found is not None and not isinstance(found, list):
            raise ValueError('liste des cards montrées illisible')
    else:
        found = request.POST.get(SHOWN)
        found = None if found is None else [i for i in found.split(',') if i]
    return None if found is None else [str(i) for i in found]


#: La case « supprimer aussi ce que vous en avez tiré » de la confirmation d'un retrait (2026-12-27).
DRAWN = 'drawn'


def drawn_too(request) -> bool:
    """Le geste emporte-t-il aussi ce que l'utilisateur a TIRÉ de ce qu'il retire (`DRAWN`) ? Jamais
    sans qu'il l'ait coché : un retrait seul ne touche pas à ses pistes, ses copies, ses assets."""
    return request.POST.get(DRAWN) == '1'


def drawn_answer(user, kept) -> dict:
    """Après le retrait : emporter `kept` (`lineage.left_to`, lu avant lui), et ce que la réponse en
    dit — `{}` quand il n'y a rien à emporter."""
    if not kept:
        return {}
    from wama.common.services.lineage import remove_left
    return {DRAWN: remove_left(user, kept)}


def only_shown(queryset, shown):
    """`queryset` borné aux cards montrées — inchangé quand la page ne dit rien (`None`)."""
    if shown is None:
        return queryset
    from django.core.exceptions import ValidationError
    keys = []
    for value in shown:
        try:
            keys.append(queryset.model._meta.pk.to_python(value))
        except (ValidationError, ValueError, TypeError):
            continue                                  # une clé qui n'en est pas une ne désigne rien
    return queryset.filter(pk__in=keys)


def queue_scopes(action: str) -> list:
    """Les entrées du menu ▾ d'une action de file (`start` | `clear`) : `{key, label, counter}` —
    lues par la barre de file commune (`_queue_actions.html`) ; `counter` est le compteur de la
    barre de progression qui grise une entrée sans objet (`wama-global-progress.js`)."""
    table = START_SCOPES if action == 'start' else CLEAR_SCOPES
    return [{'key': key, 'label': spec[0], 'counter': spec[-1]} for key, spec in table.items()]


@dataclass(frozen=True)
class ItemStart:
    """Ce qu'une app déclare de son ▶ — lu par les vues ET par l'outil de l'assistant."""
    work_model: object
    app_id: str
    task: object = None
    task_for: object = None
    reset_on_start: object = None
    startable: object = None
    unstartable_message: str = ''
    pending: dict = None
    pending_exclude: dict = None
    queryset: object = None
    progress_key: str = ''
    on_stop: object = None

    def task_of(self, item):
        return self.task_for(item) if self.task_for is not None else self.task

    def queue(self, user):
        """La FILE de `user` : ce que montre sa barre (`queryset`), sinon ses éléments — sans ceux
        dont il se DESSAISIT (2026-12-23, `card_transfer.relinquished_element_ids`) : ils ne sont
        plus dans sa file, « tout lancer » et « tout effacer » ne les touchent pas."""
        from wama.common.services.card_transfer import relinquished_element_ids
        found = (self.queryset(user) if self.queryset is not None
                 else self.work_model.objects.filter(user=user))
        gone = relinquished_element_ids(user, self.work_model)
        return found.exclude(pk__in=gone) if gone else found

    def to_start(self, user, scope: str = '', shown=None):
        """Ce que lance « tout lancer » : la file, bornée par `pending` / `pending_exclude` — ou par
        le PÉRIMÈTRE choisi au menu (`START_SCOPES`) —, et par ce que la page montre (`shown`). Jamais
        un élément en vol."""
        if scope:
            _label, pending, exclude, _counter = START_SCOPES[scope]
        else:
            pending = DEFAULT_PENDING if self.pending is None else self.pending
            exclude = self.pending_exclude or {}
        return (narrowed(only_shown(self.queue(user), shown), pending).exclude(**exclude)
                .exclude(status__in=IN_FLIGHT).order_by('pk'))

    def to_clear(self, user, scope: str = '', shown=None):
        """Ce que retire « tout effacer » : la file hors vol, ou le PÉRIMÈTRE choisi (`CLEAR_SCOPES`),
        parmi ce que la page montre (`shown`).
        La MÊME lecture sert la confirmation, qui annonce les fichiers libérés."""
        found = only_shown(self.queue(user), shown).exclude(status__in=IN_FLIGHT)
        if scope:
            found = narrowed(found, CLEAR_SCOPES[scope][1])
        return found.order_by('pk')

    def progress_cache_key(self, pk) -> str:
        return (self.progress_key or f'{self.app_id}_progress_{{pk}}').format(pk=pk)


#: Déclarations inscrites par la fabrique de l'APP, par modèle d'élément.
_DECLARATIONS: dict = {}


def declaration_for(work_model):
    """La déclaration du ▶ de `work_model`, ou None. Inscrite au chargement des vues de son app :
    un processus qui ne les a pas chargées (un worker qui sert l'assistant) les importe ici."""
    found = _DECLARATIONS.get(work_model)
    if found is None:
        import importlib
        try:
            importlib.import_module(f'{work_model._meta.app_config.name}.views')
        except Exception as exc:                  # vues absentes ou cassées : pas de déclaration
            logger.debug('[item_views] vues de %s non chargées : %s', work_model, exc)
        found = _DECLARATIONS.get(work_model)
    return found


def _purge_traces(declaration, pk):
    """Ce qu'un run précédent a laissé au cache : sa progression et son texte partiel — sans
    cette purge, une relance affichait la progression et l'aperçu du run PRÉCÉDENT jusqu'à la
    première écriture de la tâche (purge extraite de la triade du describer, 2026-09-03)."""
    cache.delete(declaration.progress_cache_key(pk))
    try:
        from wama.common.utils.preview_utils import clear_partial
        clear_partial(declaration.app_id, pk)
    except Exception:
        pass


def stop_element(item, declaration=None):
    """Le geste ⏹ d'une card EN ATTENTE ou EN VOL, hors requête : sa tâche arrêtée et la card remise
    relançable (`stop_instance`, la règle du bouton de cycle), sa progression oubliée et ce que l'app
    déclare oublier (`on_stop`). `declaration` : celle de son app (`declaration_for`, par défaut) — une
    app sans fabrique d'éléments n'a que l'arrêt. La vue ⏹ et l'effacement d'une copie en cours
    (`share_removal._erase_copies`) font ce même geste (relecture du 2026-12-24 : l'effacement n'en
    recopiait que l'arrêt). Rend le statut ; ne touche pas une card qui n'est ni en attente ni en vol.

    La purge et l'`on_stop` (le cache, hors de la base) se font à la VALIDATION de l'arrêt, comme la
    révocation de sa tâche (`stop_instance`) : hors transaction, c'est immédiat — la vue ⏹ ne change
    pas ; dans l'effacement d'une copie qui résiste, rien ne part (restes du 2026-12-25)."""
    from django.db import transaction

    from wama.common.utils.process_control import stop_instance
    if getattr(item, 'status', '') not in (JOB_PENDING, *IN_FLIGHT):
        return getattr(item, 'status', '')
    declaration = declaration if declaration is not None else declaration_for(type(item))
    status = stop_instance(item, error_field='error_message' if hasattr(item, 'error_message')
                           else None)
    if declaration is not None:
        # La card TELLE QU'ARRÊTÉE : l'effacement d'une copie la supprime avant la validation, et
        # Django remet alors sa clé à None — la purge et l'`on_stop` viseraient une autre card.
        stopped = shallow_copy(item)

        def forget(stopped=stopped, declaration=declaration):
            # La trace du run arrêté : sinon une valeur périmée (ex. 20 %) « collait » à la card et au
            # run suivant jusqu'à sa première écriture — la purge du transcriber, faite pour tous.
            _purge_traces(declaration, stopped.pk)
            if declaration.on_stop is not None:
                declaration.on_stop(stopped)
        transaction.on_commit(forget, robust=True)
    return status


#: Les colonnes que « Tout lancer » a changées sur une card, telles qu'elles étaient (`_reset_with`).
LAID = '_settings_laid'


def _reset_with(declaration, settings=None, apply_settings=None, on_queue_settings=None):
    """La remise à zéro du lancement : les réglages postés d'abord (la fonction de réglage de
    l'app, puis ses gestes à effets), puis la remise à zéro qu'elle déclare — sous le verrou de
    `begin_processing`."""
    base = declaration.reset_on_start
    if settings is None or apply_settings is None:
        return base
    from wama.common.utils.batch_views import columns_changed, columns_snapshot

    def reset(item):
        before = columns_snapshot(item)
        apply_settings(item, dict(settings))
        # Ce que le volet vient de changer sur cette card : un geste de son historique (`start_queue`).
        item.__dict__[LAID] = {name: before[name] for name in columns_changed(item, before) if name in before}
        if on_queue_settings is not None:
            on_queue_settings(item, dict(settings))
        if callable(base):
            base(item)
        elif base:
            for field, value in base.items():
                setattr(item, field, value)
    return reset


def _launch(declaration, item):
    """Envoie la tâche de l'élément verrouillé et retient son id. Un envoi qui échoue (broker
    absent) rend l'élément à l'attente au lieu de le laisser « en cours » sans tâche."""
    from wama.common.utils.task_skeleton import send_options
    try:
        # Le palier du DEMANDEUR (T3 (a)) : une card d'un compte de test ou d'évaluation part après
        # les tâches des personnes ; et sa file, quand un modèle distant peut la jouer ; sinon la route
        # de l'app décide.
        options = send_options(item)
        sender = declaration.task_of(item)
        task = sender.apply_async((item.pk,), **options) if options else sender.delay(item.pk)
    except Exception:
        item.status = JOB_PENDING
        item.save(update_fields=['status'])
        raise
    item.task_id = task.id
    item.save(update_fields=['task_id'])
    return task


def start_one_item(declaration, pk, *, user, reset=None, passes=None, batch_mode=None):
    """Le ▶ d'UN élément : `(élément, tâche, None)`, ou `(None, None, (statut HTTP, message))`.

    Refusé : élément introuvable ou non modifiable par `user` (404) ; non lançable en l'état
    (`startable`, 400, son message) ; déjà en cours (409, la règle du ▶ d'un process).
    `passes` : le passage d'une répétition, `batch_mode` : le geste du lot qui le lance — le passage
    suivant que l'ordonnanceur de lot lance pour toutes les cards d'une répétition
    (`batch_plan._next_pass`)."""
    from wama.common.utils.process_control import begin_processing, launch_refusal
    model = declaration.work_model
    from wama.common.services.forks import ForkRefused, writable
    from wama.common.utils.scoping import changeable_or_404
    from django.http import Http404
    try:
        current = changeable_or_404(model, user, pk=pk)
        if declaration.startable is not None and not declaration.startable(current):
            return None, None, (400, declaration.unstartable_message
                                or 'Élément non lançable en l’état')
        pk = writable(user, current).pk                # en « Modification » : sa version, née ici au besoin
    except Http404:
        return None, None, (404, 'Élément introuvable')
    except ForkRefused as refusal:
        return None, None, (400, str(refusal))         # 409 dit « déjà en cours »
    item, err = begin_processing(model, pk, user=user,
                                 reset=declaration.reset_on_start if reset is None else reset,
                                 **({'passes': passes} if passes else {}),
                                 **({'batch_mode': batch_mode} if batch_mode else {}))
    if err:
        return None, None, launch_refusal(err)
    _purge_traces(declaration, item.pk)
    try:
        task = _launch(declaration, item)
    except Exception as exc:
        logger.error('[%s] envoi de la tâche de #%s impossible : %s', declaration.app_id, pk, exc)
        return None, None, (503, 'Tâche non envoyée — le service de traitement est-il lancé ?')
    return item, task, None


def start_queue(declaration, user, *, settings=None, apply_settings=None, on_queue_settings=None,
                scope: str = '', shown=None):
    """« Tout lancer » : chaque élément que la déclaration retient, par le geste du ▶.
    `settings` (les réglages postés, posés par `apply_settings`) sont VÉRIFIÉS sur tous les
    éléments avant d'en lancer un seul : un refus (`ValueError`) lève, et rien n'est parti.
    `apply_settings` doit donc rester SANS effet hors de l'élément ; un geste à effets (un fichier
    libéré) passe par `on_queue_settings`, appelé sous le verrou seulement.
    `scope` : le périmètre choisi au menu (`START_SCOPES`) ; vide = la règle que l'app déclare.
    `shown` : les cards que montre une page filtrée ; None = toute la file.
    Rend `(lancés, erreurs, sautés)` — sautés : non lançables en l'état (`startable`), ou
    DÉSACTIVÉES dans ce qui les contient (`card_activity`, 2026-12-20 : une card désactivée garde sa
    place et ne part pas)."""
    from wama.common.services.card_activity import active_only
    from wama.common.utils.process_control import ALREADY_RUNNING, NOT_FOUND, begin_processing
    listed = list(declaration.to_start(user, scope, shown))
    candidates = active_only(listed)
    kept = {item.pk for item in candidates}
    skipped = [item.pk for item in listed if item.pk not in kept]
    if declaration.startable is not None:
        skipped += [item.pk for item in candidates if not declaration.startable(item)]
        candidates = [item for item in candidates if item.pk not in skipped]
    if settings is not None and apply_settings is not None:
        for item in candidates:                       # sur des copies : rien n'est sauvé ici
            apply_settings(item, dict(settings))
    reset = _reset_with(declaration, settings, apply_settings, on_queue_settings)
    started, errors = [], []
    for candidate in candidates:
        item, err = begin_processing(declaration.work_model, candidate.pk, user=user, reset=reset)
        if err in (NOT_FOUND, ALREADY_RUNNING):
            continue                                  # déjà en cours, ou parti entre-temps
        if err:                                       # sa version n'a pas pu être gardée : dit
            errors.append({'id': candidate.pk, 'error': err})
            continue
        laid = item.__dict__.pop(LAID, None)
        if laid:                                      # avant l'envoi : le résultat prendra ces valeurs
            from wama.common.services import setting_changes
            setting_changes.record(item, laid, user=user)
            from wama.common.services import fork_follow
            fork_follow.changed(item)
            from wama.common.utils.derived_cards import settings_follow
            settings_follow(item, laid, user=user)
        _purge_traces(declaration, item.pk)
        try:
            _launch(declaration, item)
        except Exception as exc:
            errors.append({'id': item.pk, 'error': str(exc)})
            continue
        started.append(item.pk)
    return started, errors, skipped


#: Les cards rendues par UNE demande de `card_html` (`?also=`) — une réponse courte, pas une page.
CARDS_PER_REQUEST = 24


def make_card_view(*, work_model, template: str, decorate=None, get_user=request_user):
    """La vue `card_html(request, pk)` d'une app : la card d'UN élément rendue par le serveur
    (le partial de la file, source unique de son markup), que le JS redemande au lieu de
    recharger la page. Une lecture : l'élément du compte OU reçu (`visible_or_404`).

    Le gabarit reçoit les clés que la FILE lui donne (`common/_queue_entry.html`) : `elem`,
    `in_batch` (sa position), `card_label` (le nom de sortie que porte sa ligne de lot) — et
    `domain`, le domaine de l'élément (`app_modes.element_domain_or_first`).
    Une card redemandée se rendait autrement que dans la file : `card_label` n'était passé que
    par le composer (le synthesizer, qui le porte aussi, le perdait au premier rafraîchissement),
    `domain` que par l'imager.

    Args:
        template : le partial de card de l'app (`<app>/_<élément>_card.html`).
        decorate : callable(élément) — ce que l'app pose sur l'élément avant le rendu (chips du
                   schéma, process de la card) : celle qu'appelle aussi sa file.

    PLUSIEURS cards en une demande (2026-12-25, chargement progressif) : `?also=12,13` rend aussi
    celles-là, à la suite, dans l'ordre demandé — au plus `CARDS_PER_REQUEST`. Une card que le compte
    ne voit pas, ou retirée entre-temps, manque à la réponse ; 404 quand il n'en reste aucune.

    Onze vues écrites à la main dans les dix apps jusqu'au 2026-11-02 (deux formes de réponse,
    deux noms d'argument de route, l'imager en `generation_id`, des clés mortes) — la forme que
    le générateur émettait déjà pour les jumelles."""
    from django.http import Http404, HttpResponse
    from django.template.loader import render_to_string

    @require_GET
    def card_html(request, pk):
        from wama.common.utils.app_modes import element_domain_or_first
        from wama.common.utils.batch_common import card_label_of, is_batch_child
        from wama.common.utils.scoping import listable_by, visible_or_404

        def shown(elem):
            if decorate is not None:
                decorate(elem)
            return {'elem': elem, 'in_batch': is_batch_child(elem),
                    # Le nom que la file lui donne (`card_label_of` : sa ligne, ou son rôle pour une
                    # card dérivée rangée sous sa source) — la même règle, la card ne change pas de
                    # nom en se rafraîchissant.
                    'card_label': card_label_of(elem),
                    'domain': element_domain_or_first(elem)}

        also = [int(x) for x in request.GET.get('also', '').split(',') if x.isdecimal()]
        if not also:
            elem = visible_or_404(work_model, get_user(request), pk=pk)    # LECTURE
            return HttpResponse(render_to_string(template, shown(elem), request=request))
        asked = list(dict.fromkeys([pk, *also]))[:CARDS_PER_REQUEST]
        found = {e.pk: e for e in listable_by(work_model.objects.all(), get_user(request)).filter(pk__in=asked)}
        if not found:
            raise Http404
        # UN rendu pour le groupe : le contexte de page (droits, thème, menus) se calcule une fois —
        # une fois par card, il faisait la moitié du temps (mesuré : 12 cards du composer, 0,9 s).
        return HttpResponse(render_to_string('common/_cards.html', {
            'card_template': template, 'cards': [shown(found[k]) for k in asked if k in found]},
            request=request))
    card_html.element_model = work_model
    return card_html


def discard_element(item, *, progress_key='', on_delete=None):
    """Retirer UN élément de la file : révoquer sa tâche en file, ce que l'app sait de lui
    (`on_delete`), son cache de progression, LIBÉRER ses fichiers, puis la ligne — le geste de
    `batch_delete`, et celui de « tout effacer ». Son accord de libération part avec elle
    (`process_control.withdraw_release_grant`).

    Un élément PARTAGÉ ne part pas (2026-12-23, marche M1 de `WAMA_COLLABORATION §4.8`) : son
    propriétaire s'en DESSAISIT (`card_transfer.relinquish_element`) — il quitte sa file et continue
    de vivre chez ceux qui l'ont reçu, un héritier pouvant le reprendre. Rend alors ce compte-rendu
    (None quand l'élément est retiré) ; lève `RefusDePartage` quand il ne peut changer de main.

    Un élément qui n'est pas une card DÉCLARE son retrait (`discard`, un asset de la médiathèque) : même
    décision de partage, puis son propre geste."""
    from wama.common.services.card_transfer import relinquish_element
    from wama.common.utils.process_control import withdraw_release_grant
    from wama.common.utils.queue_duplication import release_card_files
    relinquished = relinquish_element(item)
    if relinquished is not None:
        return relinquished
    if hasattr(type(item), 'discard'):
        item.discard()
        return None
    withdraw_release_grant(item)
    task_id = getattr(item, 'task_id', '') or ''
    if task_id:
        try:
            from celery import current_app
            current_app.control.revoke(task_id, terminate=False)
        except Exception:
            pass
    if on_delete is not None:
        on_delete(item)
    if progress_key:
        cache.delete(progress_key.format(pk=item.pk))
    release_card_files(item)
    item.delete()
    from wama.common.services import added_parts
    added_parts.gone(item)


def _lot_waits_on(item):
    """Une autre card du lot de `item` quand le lot peut l'attendre — `item` ouverte, ou dans une
    répétition (`process_control.passes_of`) — sinon None : retirer une card hors de tout cela ne
    réveille rien. Lu AVANT le retrait (la liaison au lot part avec la card)."""
    from wama.common.services.batch_plan import lot_cards
    from wama.common.services.process_runs import OPEN_STATES
    from wama.common.utils.process_control import passes_of
    if getattr(item, 'status', None) not in OPEN_STATES and not passes_of(item):
        return None
    return next((card for card in lot_cards(item) if card.pk != item.pk), None)


def wake_lot_of(item):
    """À appeler AVANT de retirer `item` : rend le geste à faire APRÈS — le lot attendait peut-être cette
    card (un passage suivant, une cession) : son issue se dit sur une card qui reste, comme une fin
    (`batch_plan.card_left`)."""
    survivor = _lot_waits_on(item)

    def wake():
        if survivor is not None:
            from wama.common.services.batch_plan import card_left
            card_left(survivor)
    return wake


def make_item_views(*, work_model, app_id: str, task=None, task_for=None,
                    get_user=request_user, reset_on_start=None, startable=None,
                    unstartable_message: str = '', pending=None, pending_exclude=None,
                    queryset=None, progress_key: str = '', queue_settings=None,
                    apply_settings=None, on_queue_settings=None, on_delete=None,
                    batch_model=None, items_related: str = 'items', on_stop=None,
                    item_settings=None, settings_file: str = ''):
    """Les vues `start(request, pk)`, `start_all(request)` et `clear_all(request)` d'une app.

    Args:
        work_model      : le modèle de l'élément de file.
        app_id          : préfixe de la clé de cache de progression publiée par le squelette de
                          tâche (`<app>_progress_<pk>`), purgée au lancement et au retrait.
        task / task_for : la tâche Celery de l'élément (`.delay(pk)`), ou callable(élément) ->
                          tâche quand elle dépend de l'élément (imager : image ou vidéo) — les
                          crochets de `make_batch_views`.
        get_user        : callable(request) -> utilisateur ; défaut : connecté, sinon anonyme.
        reset_on_start  : dict champ→valeur ou callable(élément) — la remise à zéro du ▶,
                          appliquée SOUS le verrou (`begin_processing`).
        startable       : callable(élément) -> bool — un élément non lançable en l'état
                          (converter : sans format de sortie) ; le ▶ le refuse en 400 avec
                          `unstartable_message`, « tout lancer » le saute.
        pending / pending_exclude : ce que lance « tout lancer » — les noms de `TRIAD_SPECS`.
                          Défaut : les éléments EN ATTENTE. `{}` = toute la file.
        queryset        : callable(user) -> la FILE (converter : sans ses jobs éphémères) — le
                          crochet de `make_progress_views` ; « tout lancer » et « tout effacer »
                          portent sur elle.
        progress_key    : gabarit de la clé de progression quand ce n'est pas
                          `<app>_progress_{pk}` (anonymizer : `media_progress_{pk}`).
        queue_settings  : callable(request, user) -> dict — les réglages que « tout lancer »
                          POSTE et applique à chaque élément lancé (enhancer, synthesizer :
                          « démarrer tout vaut appliquer à tout »), posés par `apply_settings`,
                          LA fonction de réglage de l'élément (celle de `make_batch_views`). Une
                          `ValueError` de l'un ou de l'autre = 400, rien n'est lancé.
                          ⚠ `apply_settings` sert aussi à la VÉRIFICATION préalable : il ne
                          doit rien toucher hors de l'élément.
        on_queue_settings : callable(élément, réglages) — le geste À EFFETS qui accompagne ces
                          réglages (synthesizer : la voix de référence remplacée, l'ancienne
                          LIBÉRÉE), fait sous le verrou seulement, jamais à la vérification.
        on_delete       : callable(élément) appelé avant le retrait (verrous, fichiers hors
                          champ). Absent : le nettoyage déclaré à `make_batch_views` pour le même
                          modèle (2026-11-01) — trois apps le redisaient ici, à retirer au portage.
        batch_model     : le modèle de lot : « tout effacer » retire aussi les lots devenus vides.
        on_stop         : callable(élément) — ce que l'app OUBLIE d'un élément qu'on arrête, hors
                          de sa progression que la fabrique purge (anonymizer : ses verrous de
                          lancement ; transcriber : son message d'état).
        item_settings   : callable(élément, réglages)->champs touchés | None — l'écrivain de la
                          route d'UN élément quand elle pose PLUS que la ⚙ de lot (transcriber :
                          titre, date, intervenants, propres à une card). Défaut : celui du lot.
        settings_file   : le champ FICHIER qu'un enregistrement de réglages peut recevoir, téléversé
                          ou désigné (synthesizer : `voice_reference`) — refusé, rien n'est écrit ;
                          reçu, il remplace l'ancien, qui est LIBÉRÉ.

    « Tout effacer » retire la FILE, sauf les éléments EN VOL (`IN_FLIGHT`) : on ne retire pas sous
    une tâche qui écrit encore (elle se stoppe d'abord, ⏹) — la règle du composer, qui la seule
    tenait. Les deux actions de file acceptent un PÉRIMÈTRE (`?scope=`, menu ▾ de la barre
    commune, `START_SCOPES` / `CLEAR_SCOPES`) ; sans lui, la règle de l'app.

    LES AUTRES GESTES D'UNE CARD (2026-11-01) — `stop`, `delete`, `duplicate`, `download`,
    `update_settings` : ils lisent ce que l'app déclare à `make_batch_views` pour le même modèle
    (`batch_views.element_declaration`), plus les quatre crochets ci-dessus (2026-11-02) :
      ⏹ arrête ce qui tourne ou attend (`stop_instance` : relançable, la règle du bouton de cycle),
         sa progression oubliée (une relance ne l'affiche plus) et ce que l'app déclare (`on_stop`) ;
      🗑 retire la card de son propriétaire par le geste de « tout effacer » (`discard_element`) et
         dit ce que devient son lot (`batch_state`) ;
      ⧉ copie la card (`reset_on_duplicate`, `output_fields`) pour celui qui duplique, rangée par
         `batch_common.place_copy` ;
      ⬇ sert son résultat comme son ZIP l'écrit (`ResultArchive` : format rendu, texte, sorties de
         la spec, champ servi) — une entrée telle quelle, plusieurs en ZIP ;
      ⚙ pose les réglages postés par l'écrivain de l'app (le même que la ⚙ de lot), seules les
         colonnes changées s'écrivant (une card en cours garde son statut et ses sorties).
    """
    declaration = ItemStart(
        work_model=work_model, app_id=app_id, task=task, task_for=task_for,
        reset_on_start=reset_on_start, startable=startable,
        unstartable_message=unstartable_message, pending=pending,
        pending_exclude=pending_exclude, queryset=queryset, progress_key=progress_key,
        on_stop=on_stop)
    # Seule la fabrique de l'APP inscrit sa déclaration (appelée depuis un module de l'app qui
    # porte le modèle, hors tests) — la règle de `make_batch_views` pour le nommage des ZIP.
    caller = sys._getframe(1).f_globals.get('__name__', '')
    owner = work_model._meta.app_config.name
    if (caller == owner or caller.startswith(owner + '.')) and '.tests' not in caller:
        _DECLARATIONS[work_model] = declaration

    def _cleanup():
        """Ce que l'app sait d'un élément qu'elle retire : celui passé ici, sinon le nettoyage
        DÉCLARÉ à sa fabrique de lot (`on_delete`, celui de ses lots)."""
        if on_delete is not None:
            return on_delete
        from wama.common.utils.batch_views import element_declaration
        return (element_declaration(work_model) or {}).get('on_delete')

    def _state(item):
        """L'élément tel que la card le relit (`id`, `status`, `progress`) — les clés communes de
        sa vue de progression : le front d'une app re-rend la card avec (reader : `upsertCard`)."""
        return {'id': item.pk, 'status': getattr(item, 'status', ''),
                'progress': getattr(item, 'progress', 0) or 0}

    def _refusal(refused):
        status, message = refused
        return JsonResponse({'error': message}, status=status)

    @require_POST
    def start(request, pk):
        item, task_sent, refused = start_one_item(declaration, pk, user=get_user(request))
        if refused:
            return _refusal(refused)
        return JsonResponse({'success': True, 'id': item.pk, 'task_id': task_sent.id,
                             'status': JOB_RUNNING})

    def _scope(request, table):
        """Le périmètre choisi au menu ▾ (`?scope=`), '' pour le clic principal ; un périmètre
        inconnu est REFUSÉ (400) plutôt que de retomber en silence sur toute la file."""
        scope = (request.GET.get('scope') or '').strip()
        if scope and scope not in table:
            raise ValueError(f"périmètre inconnu : {scope} — attendus : {', '.join(table)}")
        return scope

    @require_POST
    def start_all(request):
        user = get_user(request)
        settings = None
        try:
            scope = _scope(request, START_SCOPES)
            shown = shown_ids(request)
            if queue_settings is not None:
                settings = queue_settings(request, user)
                if settings and SHOWN in settings:        # un champ de GESTE, jamais un réglage
                    settings = {k: v for k, v in settings.items() if k != SHOWN} or None
            started, errors, skipped = start_queue(declaration, user, settings=settings,
                                                   apply_settings=apply_settings,
                                                   on_queue_settings=on_queue_settings,
                                                   scope=scope, shown=shown)
        except ValueError as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
        why = ''
        if skipped and not started and not errors:
            # Rien n'est parti : si c'est parce que TOUT est désactivé, le bouton le dit.
            from wama.common.services.card_activity import nothing_to_launch
            why = nothing_to_launch(work_model.objects.filter(pk__in=skipped))
        return JsonResponse({'success': True, 'started': started, 'count': len(started),
                             'errors': errors, 'skipped': skipped,
                             **({'nothing': why} if why else {})})

    @require_POST
    def clear_all(request):
        user = get_user(request)
        try:
            scope, shown = _scope(request, CLEAR_SCOPES), shown_ids(request)
        except ValueError as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
        key = progress_key or f'{app_id}_progress_{{pk}}'
        cleanup = _cleanup()
        from wama.common.services.sharing import RefusDePartage
        from wama.common.services.lineage import left_to
        removed = relinquished = 0
        stuck = []
        leaving = list(declaration.to_clear(user, scope, shown))
        drawn, expected = [], set()
        if drawn_too(request):
            # Ce qui vient d'une card qui va RESTER (partagée, sans reprise possible) reste avec elle :
            # lu avant tout retrait, un maillon parti emporterait ses liens.
            from wama.common.services.card_transfer import removal_notice
            staying = removal_notice(user, leaving, work_model)['stuck']
            expected = {e.pk for e in staying}
            drawn = left_to(user, leaving, staying=staying)
        for item in leaving:
            try:
                report = discard_element(item, progress_key=key, on_delete=cleanup)
            except RefusDePartage as refusal:   # partagé, et il ne peut changer de main : il reste
                stuck.append({'id': item.pk, 'error': str(refusal)})
                continue
            if report is None:
                removed += 1
            elif not report.get('already'):
                relinquished += 1
        if batch_model is not None:
            # Les lots VIDÉS par ce retrait sont purgés par le signal du lot ; restent ceux qui
            # n'avaient aucun élément — retirés comme `batch_delete` retire un lot, fichier compris.
            # Ses états (réglages, nom, cards laissées de côté) partent par `BatchMixin.delete`.
            from wama.common.utils.queue_duplication import release_card_files
            for empty in batch_model.objects.filter(user=user, **{f'{items_related}__isnull': True}):
                release_card_files(empty)
                empty.delete()
        told = {}
        if drawn and {s['id'] for s in stuck} - expected:   # une card est restée sans qu'on l'ait prévu
            drawn, told = [], {DRAWN: {'removed': [], 'message': (
                "une card est restée : ce que vous aviez tiré de vos cards n'a pas été supprimé")}}
        return JsonResponse({'success': True, 'deleted': removed, 'relinquished': relinquished,
                             'errors': stuck, **told, **drawn_answer(user, drawn),
                             **({'message': f"{relinquished} élément(s) partagé(s) : vous vous en "
                                            "dessaisissez, ils restent chez ceux qui les ont reçus."}
                                if relinquished else {})})

    def _element():
        """La déclaration d'élément du modèle — lue à la requête : la fabrique de lot de l'app
        l'inscrit, souvent APRÈS celle-ci dans le module de vues."""
        from django.core.exceptions import ImproperlyConfigured
        from wama.common.utils.batch_views import element_declaration
        found = element_declaration(work_model)
        if found is None:
            raise ImproperlyConfigured(f'{work_model.__name__} : aucune fabrique de lot ne déclare '
                                       "l'élément (`make_batch_views` dans les vues de son app)")
        return found

    @require_POST
    def stop(request, pk):
        from wama.common.utils.scoping import editable_or_404
        item = editable_or_404(work_model, get_user(request), pk=pk)   # le sien, ou en collaboration
        if item.status not in (JOB_PENDING, *IN_FLIGHT):     # en attente, en cours, ou attend ses ressources
            # Entre deux passages d'une répétition, la card réussie se montre en cours : ⏹ retient le suivant
            # — elle quitte le compte durable de la répétition (`end_passes`), les autres continuent.
            from wama.common.utils.process_control import end_passes, passes_of
            end_passes(item, durable=bool(passes_of(item)))
            return JsonResponse({'id': item.pk, 'status': item.status})
        status = stop_element(item, declaration)
        return JsonResponse({'success': True, 'id': item.pk, 'status': status})

    @require_POST
    def delete(request, pk):
        from django.shortcuts import get_object_or_404
        from wama.common.utils.batch_common import batch_snapshot, batch_state
        item = get_object_or_404(work_model, pk=pk, user=get_user(request))   # son propriétaire
        snapshot = batch_snapshot(item)               # avant : la liaison part avec l'élément
        wake = wake_lot_of(item)
        from wama.common.services.lineage import left_to
        from wama.common.services.sharing import RefusDePartage
        drawn = left_to(get_user(request), [item]) if drawn_too(request) else []     # avant : ses liens
        try:
            # PARTAGÉ (2026-12-23) : il quitte la file de son propriétaire sans être retiré, et le
            # compte-rendu du dessaisissement accompagne la réponse (`discard_element`).
            relinquished = discard_element(
                item, progress_key=progress_key or f'{app_id}_progress_{{pk}}', on_delete=_cleanup())
        except RefusDePartage as refusal:
            return JsonResponse({'error': str(refusal)}, status=409)
        wake()
        return JsonResponse({'success': True, 'deleted': pk, 'id': pk,
                             'batch': batch_state(snapshot, work_model), **(relinquished or {}),
                             **drawn_answer(get_user(request), drawn)})

    @require_POST
    def duplicate(request, pk):
        from wama.common.services.light_inputs import InputUnreachable
        from wama.common.utils.batch_common import place_copy
        from wama.common.utils.queue_duplication import duplicate_instance
        from wama.common.utils.scoping import duplicable_or_404
        user = get_user(request)
        item = duplicable_or_404(work_model, user, pk=pk)   # le sien OU reçu : la copie est à soi
        found = _element()
        try:
            copy = duplicate_instance(item, for_user=user, reset_fields=dict(found['reset_on_duplicate']),
                                      clear_fields=list(found['output_fields']))
        except InputUnreachable as exc:             # reçue, et son entrée n'est plus que chez son propriétaire
            return JsonResponse({'error': str(exc)}, status=409)
        place_copy(copy, item, batch_model=found['batch_model'], item_extra=found['item_extra'],
                   batch_extra=found['batch_extra'], **found['link'])
        # `duplicated` : la copie que `queue-actions.js` met en avant.
        return JsonResponse({'success': True, 'duplicated': copy.pk, **_state(copy)})

    @require_GET
    def download(request, pk):
        import mimetypes
        from pathlib import Path

        from django.http import FileResponse, HttpResponse
        from django.utils.http import content_disposition_header
        from wama.common.utils.batch_views import ResultArchive, export_stem
        from wama.common.utils.scoping import visible_or_404
        from wama.common.utils.batch_common import link_row_of
        item = visible_or_404(work_model, get_user(request), pk=pk)        # LECTURE
        # `?version=N` : ce que la card donnait à cette version, par la même vue (2026-12-04).
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.preview_utils import at_version
        item, absent = at_version(request, DetailRegistry.surface_of(work_model) or app_id, item)
        if absent is not None:
            return absent
        version = getattr(item, 'version_shown', None)

        def served_as(name):
            """Le nom du fichier servi : celui de la card, `_vN` quand on en télécharge une version."""
            if version is None:
                return name
            path = Path(name)
            return f'{path.stem}_v{version.number}{path.suffix}'
        # Une SORTIE D'ÉTAPE (`?output=<champ>`, 2026-11-19 — le menu ⬇ de la card) : seulement un
        # champ que le pipeline de l'élément déclare comme sortie et que le disque porte
        # (`export_formats.step_outputs`) — jamais un champ que l'adresse nommerait.
        wanted = request.GET.get('output') or ''
        if wanted:
            from wama.common.utils.export_formats import attachment, step_output_file, step_outputs
            found = next((o for o in step_outputs(item) if o['field'] == wanted), None)
            if found is None:
                return JsonResponse({'error': "Cette sortie n'existe pas pour cet élément"}, status=404)
            # `?format=` (2026-12-02) : une partition dans un format qu'on peut emporter.
            fmt = request.GET.get('format') or ''
            from wama.common.utils.batch_common import card_label_of
            served = step_output_file(found, fmt, title=card_label_of(item) if fmt else '')
            if served is None:
                return JsonResponse({'error': f"Ce fichier ne se rend pas en « {fmt} »"}, status=422)
            name, data = served
            if isinstance(data, bytes):
                return attachment(data, Path(name).suffix.lstrip('.'), Path(served_as(name)).stem)
            return FileResponse(open(data, 'rb'), as_attachment=True, filename=served_as(name))
        # Sa ligne de lot, comme un élément lu par `batch_elements` : le nom déclaré d'une entrée
        # peut s'y lire (synthesizer, composer : `output_filename` de la ligne).
        item.batch_link = link_row_of(item)
        declared = _element()['zip']
        # Le CONTENU au choix (`?content=all|inputs`, 2026-12-02) : la même archive que celle d'un
        # lot (`ResultArchive.add_contents`), pour une card.
        content = request.GET.get('content') or ''
        if content:
            if content not in ('all', 'inputs'):
                return JsonResponse({'error': f'contenu inconnu : {content}'}, status=400)
            from wama.common.utils.batch_common import card_label_of
            archive = ResultArchive()
            archive.add_contents(work_model, [item], request, content, declared,
                                 folder_of=card_label_of)
            if not archive.entries:
                return JsonResponse({'error': 'Rien à télécharger'}, status=404)
            return FileResponse(archive.zip(), as_attachment=True,
                                filename=served_as(f'{export_stem(work_model, item, declared)}_{content}.zip'))
        archive = ResultArchive()
        archive.add_elements(work_model, [item], request, declared)
        if not archive.entries:
            return JsonResponse({'error': 'Aucun résultat à télécharger'}, status=404)
        if len(archive.entries) > 1:
            return FileResponse(archive.zip(), as_attachment=True,
                                filename=served_as(f'{export_stem(work_model, item, declared)}.zip'))
        name, data = archive.entries[0]
        name = served_as(name)
        if isinstance(data, Path):
            return FileResponse(open(data, 'rb'), as_attachment=True, filename=name)
        response = HttpResponse(data, content_type=mimetypes.guess_type(name)[0]
                                or 'application/octet-stream')
        response['Content-Disposition'] = content_disposition_header(True, name)
        return response

    @require_POST
    def update_settings(request, pk):
        from wama.common.utils.batch_views import (columns_changed, columns_snapshot, held_settings,
                                                   read_settings_payload)
        from wama.common.services.forks import writable
        from wama.common.utils.scoping import changeable_or_404
        user = get_user(request)
        item = changeable_or_404(work_model, user, pk=pk)   # le sien, en collaboration, ou en « Modification »
        found = _element()
        schema = found['schema'](item) if callable(found['schema']) else found['schema']
        names = [p['name'] for p in (schema or []) if isinstance(p, dict) and p.get('name')]
        received = None
        if settings_file:
            # Lu AVANT d'écrire quoi que ce soit : une désignation refusée refuse l'enregistrement
            # entier, au lieu de garder l'ancien fichier sans le dire (synthesizer, 2026-10-13).
            from wama.common.utils.media_paths import received_inputs
            received = received_inputs(request, user, app_id, field=settings_file)
            if not received and received.refusal:
                return JsonResponse({'error': received.refusal}, status=400)
        before = columns_snapshot(item)               # en cours compris : seules les colonnes changées
        try:
            # Une valeur illisible est refusée (400) ; celle que la card tient déjà, jamais rejugée.
            data = read_settings_payload(request, schema, names, held=held_settings([item], schema))
            data.pop(settings_file, None)             # le fichier passe par `received_inputs` seul
            (item_settings or found['write'])(item, data)
        except ValueError as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
        updated = columns_changed(item, before)
        if updated or received:
            own = writable(user, item)                # en « Modification » : sa version, née de CE changement
            if own is not item:
                for name in updated:
                    setattr(own, name, getattr(item, name))
                item = own
        if received:
            # Le fichier reçu remplace l'ancien, LIBÉRÉ — comme « tout lancer » (`on_queue_settings`).
            from wama.common.utils.queue_duplication import release_card_file
            release_card_file(item, settings_file)
            setattr(item, settings_file, received[0].value)
            updated = list(dict.fromkeys([*updated, settings_file]))
        if updated:
            item.save(update_fields=updated)
            # Ce qu'un réglage enregistré entraîne hors de l'élément (le fichier d'un contenu texte).
            from wama.common.utils import batch_views
            saved_hook = getattr(batch_views, 'settings_saved', None)   # un service lancé avant elle
            if saved_hook is not None:
                saved_hook(item, updated, before=before, user=user,
                           place=getattr(request, 'gesture_place', 'settings'))
        if received:
            received[0].record(item, settings_file)
        # Les réglages tels qu'ENREGISTRÉS, lus au schéma de l'élément (le contrat du describer).
        from wama.common.services.revisions import json_safe
        saved = {name: json_safe(getattr(item, name)) for name in names if hasattr(item, name)}
        return JsonResponse({**saved, 'success': True, 'updated': updated, **_state(item)})

    from wama.common.utils.settings_order import in_order
    update_settings = in_order(update_settings)
    # Ce que lit la garde des apps d'un élément REÇU (`accounts.middleware`) : son modèle, et le geste qui ne se sert pas de
    # l'app.
    for view in (start, stop, delete, duplicate, download, update_settings):
        view.element_model, view.needs_only_read = work_model, ()
    delete.needs_only_read = duplicate.needs_only_read = ('POST',)
    return {'start': start, 'start_all': start_all, 'clear_all': clear_all,
            'stop': stop, 'delete': delete, 'duplicate': duplicate, 'download': download,
            'update_settings': update_settings}
