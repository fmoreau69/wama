"""
Tags d'inclusion des ACTIONS DE CARD — l'héritage du mécanisme, côté gabarit.

Calqué sur `wama_catalog.refresh_button` : la card nomme son app, et reçoit le rendu que la
DÉCLARATION impose. C'est ce qui empêche la treizième card de recopier le bouton de la douzième.

Pourquoi seul ⬇ y figure : les cinq autres actions de card (⚙ ▶ ⧉ 🗑 ✏) sont des BOUTONS à
comportement, donc leur domicile commun est le JS (`queue-actions.js`, `wama-cycle-button.js`) et
le gabarit n'a qu'à poser une classe. ⬇ est un LIEN — il n'a rien à déléguer, et sa divergence
vivait donc entièrement dans le markup. Elle ne pouvait se résorber que là.
"""
import logging

from django import template

logger = logging.getLogger(__name__)
register = template.Library()


@register.simple_tag
def lot_combined(app, url, batch_info):
    """Les sorties d'un lot pour le ⬇ unique de sa card mère (2026-11-10) : `{'menu'}`, les entrées
    du bouton (`export_formats.lot_menu`) — l'archive ZIP de `url`, et le fichier unique quand l'app
    sait combiner CE lot, montré quand tous ses éléments ont réussi : la vue ne combine qu'un lot
    entier."""
    from wama.common.utils.export_formats import lot_menu
    works = [getattr(it, 'elem', it) for it in (batch_info or {}).get('items') or ()]
    return {'menu': lot_menu(app, url, works, (batch_info or {}).get('success_count') == len(works))}


@register.inclusion_tag('common/_download_button.html', takes_context=True)
def download_button(context, app, url, ready, available=None, title=None, empty_title=None,
                    css_class=None, html_id=None, label=None, split=True, item=None, queue=False,
                    formats=None):
    """Rend le bouton ⬇ de l'app `app` selon `WAMA_APP_CONVENTIONS §6.3`.

    `url`       : URL de téléchargement SANS query (`{% url 'app:download' o.id %}`).
    `ready`     : y a-t-il un résultat ? (sinon → bouton désactivé, l'action reste VISIBLE).
    `available` : restriction au niveau de l'ITEM — un format déclaré que CET élément n'a pas
                  (ex. `json` de reader, qui suppose un `raw_result`) ne doit pas s'afficher.
                  `None` = tous les formats déclarés. Passer une liste VIDE n'aurait pas le même
                  sens (aucun format), d'où le défaut à `None` et non à `()`.
    `item`      : l'élément de la card — sans `available`, la restriction est celle que l'app
                  DÉCLARE (`export_formats.register_export_availability`), la même que lit la
                  visionneuse (2026-10-13 : la règle du reader vivait dans son seul gabarit).

    La forme — lien simple ou split ▾ — n'est PAS un paramètre : elle se déduit de
    `export_formats` déclaré au catalogue. Une app ne peut donc pas choisir sa forme au gabarit,
    ce qui est exactement ce qui avait laissé deux apps rendre un `<button>`+JS contraire à §6.3.

    ⚠ `split` n'est pas une exception à ce principe (2026-08-30) : il ne dit pas « avec ou sans
    formats », il dit à quel NIVEAU on est. `split=False` est la forme d'une action de BARRE DE
    FILE, où il n'existe pas de « format par défaut » cliquable sans ouvrir le menu — la barre
    télécharge TOUT, ou rien. Les formats offerts restent, eux, ceux de la DÉCLARATION.
    `html_id` / `label` existent pour la même raison (une barre porte un libellé là où une card
    n'a qu'une icône).

    `queue` (2026-10-17) : le bouton de la BARRE DE FILE. Son état « prêt » change pendant que la
    page est ouverte (une tâche finit) : il est donc rendu basculable — un LIEN même pas encore
    prêt (classe `disabled`), jamais un `<button>` sans adresse qu'aucun JS ne pourrait rendre
    utile — et marqué `data-queue-download`, que la barre de progression globale de la même file
    bascule (`wama-global-progress.js`, « prêt » = au moins un élément terminé). Avant, six apps
    rendaient un bouton désactivé PAR CONSTRUCTION et y accrochaient un clic qui ne partait jamais,
    et quatre recettes de bascule différentes vivaient dans les autres.

    ⚠ Renommé le 2026-08-30 (ex-`bouton_telecharger`, params `pret`/`disponibles`/`titre`/
    `titre_vide`/`classe`) : un tag est lu dans 12 gabarits, donc une API — anglais obligatoire.

    `formats` (2026-11-10) : les entrées OFFERTES quand ce ne sont pas celles que l'app déclare au
    téléchargement — le menu d'un lot (`lot_combined`), archive et fichier unique ensemble : le PDF
    des pages d'une app early-binding, qui ne déclare aucun format de téléchargement.

    `context` (2026-11-19) : la card qui rend le bouton y tient son élément (`elem`) — les FICHIERS que
    ses étapes ont écrits s'ajoutent au menu (`export_formats.step_output_entries`, décision de
    Fabien : « avec tous les médias que porte la card, comment gère-t-on le bouton de
    téléchargement ? »), pour toute app à pipeline, sans rien écrire dans son gabarit. Une barre de
    file (`queue`, `split=False`) n'en reçoit pas.
    """
    from django.utils.translation import gettext as _t
    from wama.common.utils.export_formats import (available_formats, card_content_entries, entries,
                                                  entries_for_app, step_output_entries)
    if available is None and item is not None:
        available = available_formats(app, item)
    shown = entries(formats) if formats is not None else entries_for_app(app, available)
    element = item if item is not None else context.get('elem')
    steps = (step_output_entries(element, url)
             if element is not None and split and not queue and formats is None else [])
    # Le CONTENU au choix (2026-12-02) : tout, ou les entrées — les mêmes que le menu d'un lot.
    # Seulement à côté d'un résultat ou d'une sortie d'étape : il ne rend pas ACTIF le bouton d'une
    # card qui n'a encore rien produit (`CARD_DESIGN` : sans résultat, le ⬇ reste désactivé).
    if (ready or steps) and element is not None and split and not queue and formats is None:
        steps = steps + card_content_entries(element, url)
    if steps:
        # Le premier format déclaré reste le geste du bouton ; sans format déclaré, le résultat
        # lui-même (l'adresse nue), quand il existe ; sinon la première sortie d'étape.
        result = [{'value': '', 'label': str(_t('Résultat')), 'icon': 'fas fa-download',
                   'url': url}] if ready else []
        head = shown if (shown and ready) else result
        if not head:                            # rien au-dessus : pas de trait de séparation
            steps = [{**steps[0], 'separator': False}] + steps[1:]
        shown = head + steps
    return {
        'url': url,
        'ready': bool(ready) or bool(steps),
        'formats': shown,
        'title': title,
        'empty_title': empty_title,
        'css_class': css_class,
        'id': html_id,
        'label': label,
        'split': bool(split),
        'queue': bool(queue),
    }


def _result_reference_url(surface):
    """Route commune de la référence pour une surface ÉVALUABLE, None sinon."""
    from django.urls import reverse
    from wama.common.services.result_evaluation import evaluation_spec
    if evaluation_spec(surface) is None:
        return None
    return reverse('common:api_result_reference', args=[surface, 'element', 0])


def _result_import_url(surface):
    """Route commune du résultat existant pour une surface qui le REPREND, None sinon (pk 0)."""
    from django.urls import reverse
    from wama.common.services.result_evaluation import evaluation_spec
    spec = evaluation_spec(surface)
    if spec is None or spec.import_result is None:
        return None
    return reverse('common:api_result_import', args=[surface, 0])


def _card_active_url(surface):
    """Route commune « activer / désactiver une card » (pk 0) pour une surface dont l'aperçu existe
    ET dont une card peut être CONTENUE : un process qui compose ses cards dérivées
    (`ProcessSpec.composes_derived`), ou un LOT (2026-12-20 : l'activation portée par le lot, pour
    toute card) ; None sinon — le menu n'offre pas un geste que rien ne recevrait."""
    from django.urls import reverse
    from wama.common.services.process_pipeline import app_pipeline
    from wama.common.utils.batch_common import batch_model_for
    from wama.common.utils.preview_utils import PreviewRegistry
    if not PreviewRegistry.is_registered(surface):
        return None
    pipeline = app_pipeline(surface)
    composes = pipeline is not None and any(spec.composes_derived for spec in pipeline.specs)
    if not composes and batch_model_for(PreviewRegistry.get_model(surface)) is None:
        return None
    return reverse('common:api_card_active', args=[surface, 0])


def _card_versions_url(surface):
    """Route commune de l'interrupteur des versions (pk 0) pour une surface dont la card les porte
    (`KeptOutputsMixin.versions_enabled`) ; None sinon — le menu n'offre pas un geste sans effet."""
    from django.urls import reverse
    from wama.common.services.revisions import VERSIONS_FIELD
    from wama.common.utils.preview_utils import PreviewRegistry
    model = PreviewRegistry.get_model(surface) if PreviewRegistry.is_registered(surface) else None
    if model is None or not any(f.name == VERSIONS_FIELD for f in model._meta.get_fields()):
        return None
    return reverse('common:api_card_versions_switch', args=[surface, 0])


def _nature_label(nature):
    """Libellé AFFICHÉ d'une nature de la médiathèque (`object3d` → « Objet 3D ») ; la clé telle
    quelle si la nature est inconnue, '' sans nature."""
    if not nature:
        return ''
    from wama.media_library.natures import ASSET_NATURES
    found = ASSET_NATURES.get(nature)
    return found.label if found else nature


def _category_label(category):
    """Libellé AFFICHÉ d'une catégorie média (`3d` → « Objets 3D ») ; '' pour `all`."""
    from wama.common.app_registry import MEDIA_CATEGORY_LABELS
    if not category or category == 'all':
        return ''
    return MEDIA_CATEGORY_LABELS.get(category, category)


def _result_reference_accept(surface):
    """Les extensions que l'app sait LIRE comme référence (sa déclaration), pour le sélecteur."""
    from wama.common.services.result_evaluation import evaluation_spec
    spec = evaluation_spec(surface)
    return ','.join(spec.reference_extensions) if spec and spec.reference_extensions else None


@register.simple_tag
def queue_dnd_attrs(app, domain=None):
    """Attributs de MANIPULATION DIRECTE à poser sur le conteneur de file (CARD_DESIGN §3bis).

    Usage, sur le `<div class="wama-queue-…">` de l'app :
        <div id="…" class="wama-queue-{{ card_layout }}" {% queue_dnd_attrs 'reader' %}>
    ou, pour une file scopée par domaine :
        <div … {% queue_dnd_attrs 'enhancer' 'audio' %}>

    POURQUOI DES ATTRIBUTS ET PAS `APP.urls`. Les 12 apps exposent déjà leurs URLs au JS, mais
    chacune sous SON global (`READER_APP`, `IMAGER_APP`…) : une brique commune ne peut pas les
    lire sans connaître un nom d'app par app — exactement la « liste de graphies d'apps écrite
    dans le substrat » que `queue-actions.js` documente comme le symptôme d'une brique manquante.
    Le DOM, lui, est déjà le véhicule commun des URLs d'action (`data-batch-<action>-url`) : on
    suit ce contrat plutôt que d'en inventer un second.

    UNE ROUTE ABSENTE N'ÉMET PAS SON ATTRIBUT — `{% url %}` en mode `as` ne lève pas. La brique
    JS désactive alors le geste correspondant, au lieu de POSTer dans le vide. Même contrat de
    non-collision que les boutons de lot : ce qui n'est pas déclaré n'existe pas.

    `data-wama-dnd` marque la file comme manipulable : c'est LUI que la brique cherche, jamais
    une classe de conteneur. Une file qui n'en veut pas (page de démo, file en lecture seule)
    n'a rien à désactiver.
    """
    from django.urls import reverse
    from django.utils.html import format_html_join
    from wama.common.manifests.codegen.urls_gen import served_route
    from wama.common.utils.app_modes import route_prefix

    p = route_prefix(app, domain) if domain else ''
    pfx = f'{p}_' if p else ''

    def _url(nom, avec_pk=False):
        args = [0] if avec_pk else None
        name = served_route(app, nom, args, prefix=pfx)
        return reverse(f'{app}:{name}', args=args) if name else None

    paires = [
        ('data-dnd-reorder-url',      _url('reorder')),
        ('data-dnd-reorder-queue-url', _url('reorder_queue')),
        ('data-dnd-move-url',         _url('move_to_batch', avec_pk=True)),
        ('data-dnd-remove-url',       _url('remove_from_batch', avec_pk=True)),
        # ⚠ `merge`, PAS `consolidate` — deux opérations distinctes (cf. le bloc du même nom
        # dans `queue_manipulation.py`). `consolidate` est l'arrivée (`consolidate_arrival`) : il
        # RANGE par nature en plusieurs lots au lieu de refuser. Router le geste de fusion dessus
        # rendait « succès » après n'avoir rien fait de visible.
        ('data-dnd-merge-url',        _url('merge')),
        # Geste « Résultat de référence… » (port `reference_result`) : émis SEULEMENT pour une
        # surface qui a déclaré son évaluation — le menu de card n'offre pas un port que rien ne
        # lit. L'URL est celle d'un ÉLÉMENT au pk 0 ; la brique y substitue nature et pk.
        ('data-result-reference-url', _result_reference_url(app)),
        ('data-result-reference-accept', _result_reference_accept(app)),
        # « Résultat existant… » (port `work_result`) : seulement si l'app sait le reprendre.
        ('data-result-import-url', _result_import_url(app)),
        # « Désactiver / Réactiver » une card dérivée (2026-12-01, `card_activity`) : la route
        # commune adressée comme l'aperçu, au pk 0 — seulement pour une app dont l'aperçu existe.
        ('data-card-active-url', _card_active_url(app)),
        # « Versions ▸ Activer / Désactiver » (2026-12-13) : la route commune, au pk 0, seulement
        # pour une app dont la card porte l'interrupteur.
        ('data-card-versions-url', _card_versions_url(app)),
        # « Classer dans… », la pastille et le filtre des classeurs (2026-12-24) : la route commune, au
        # nom de la FILE — pour toute surface de cards, sans déclaration d'app.
        ('data-binders-url', _binders_url(app, domain)),
        # « Protection ▸ » et sa pastille (2026-12-29) : la route commune, pour toute surface de cards.
        ('data-card-protection-url', _binders_url(app, domain) and reverse('common:api_protection_set')),
    ]
    # « Programmer… » (calendrier, étape 3 — ROUTE §10.6 point 13) : seulement si la file a un
    # OUTIL de lancement dans `tool_api` — c'est lui que le distributeur appellera (dérivation
    # unique, partagée avec le fichier batch : `scheduled_actions.start_tool_for`).
    from wama.common.services.scheduled_actions import start_tool_for
    tool = start_tool_for(app, p)
    if tool:
        # La FILE (`enhancer.audio`) : l'outil sert toutes celles de l'app (D1 du 2026-12-14).
        from wama.common.utils.app_modes import domain_surface
        paires += [('data-schedule-url', reverse('common:schedule_create')),
                   ('data-schedule-tool', tool),
                   ('data-schedule-key', domain_surface(app, domain) if domain else app)]
    # Les process qui se lancent depuis une SÉLECTION de cards dérivées (`ProcessSpec.from_selection`,
    # 2026-11-16, la refusion des pistes choisies) : le clic droit sur N cards d'un lot les offre,
    # libellé et icône ceux de leur face, la route commune qui les lance.
    paires.append(('data-selection-processes', _selection_processes(app)))
    presents = [(k, v) for k, v in paires if v]
    if not presents:
        return ''
    presents.insert(0, ('data-wama-dnd', app))
    if domain:
        presents.append(('data-dnd-domain', domain))
    return format_html_join(' ', '{}="{}"', presents)


def _binders_url(app, domain=None) -> str:
    """L'état des classeurs pour cette file (`binder_views.state`) ; '' si rien ne s'y classe — et sur
    une démonstration, dont les cards ne se classent ni ne se filtrent."""
    from urllib.parse import quote

    from wama.common.services.demo_replay import is_replaying
    if is_replaying():
        return ''

    from django.urls import reverse
    from wama.common.services.binders import filing_family
    from wama.common.utils.app_modes import domain_surface
    surface = domain_surface(app, domain) if domain else app
    if filing_family(surface) is None:
        surface = app
    return (f"{reverse('common:api_binders')}?surface={quote(surface)}"
            if filing_family(surface) is not None else '')


def _selection_processes(app) -> str:
    """`[{key, label, icon, url}]` en JSON des process de l'app qui se lancent depuis une sélection
    de cards dérivées ; '' quand elle n'en déclare aucun (l'attribut n'est pas émis)."""
    import json
    from django.urls import reverse
    from wama.common.services.process_pipeline import app_pipeline
    from wama.common.utils.preview_utils import FACE_ICON_DEFAULT, FACE_ICONS
    from wama.common.utils.process_views import selection_specs
    pipeline = app_pipeline(app)
    offered = [{'key': s.key, 'label': s.label or s.key,
                'icon': FACE_ICONS.get(pipeline.output_type(s), FACE_ICON_DEFAULT),
                'url': reverse('common:api_process_on_selection', args=[app, s.key])}
               for s in selection_specs(pipeline)]
    return json.dumps(offered, ensure_ascii=False) if offered else ''


@register.simple_tag
def batch_process_rows(app, domain, batch_info):
    """Les étapes d'un LOT pour la bande de sa card mère (`_batch_processes.html`, 2026-11-18,
    décision de Fabien : relancer un sous-process sur toutes les cards filles). Lues sur les lignes
    que chaque fille porte déjà (`elem.processes`, `process_pipeline.decorate_cards`), dans l'ordre
    du pipeline : `[{key, label, status, active, done, url}]` — `active` : les filles où l'étape a
    lieu, `done` : celles où elle est à jour, `status` : l'état commun (en cours, échec, périmé, à
    jour, à faire). Une étape qui n'a lieu sur aucune fille n'est pas rendue ; rien à moins de DEUX
    étapes, la règle de la bande d'une card."""
    from django.urls import NoReverseMatch, reverse
    from wama.common.services.process_pipeline import pipeline_of
    from wama.common.services.process_runs import batch_step_status
    from wama.common.utils.app_modes import domain_surface as _surface

    elems = [getattr(it, 'elem', it) for it in (batch_info or {}).get('items', ())]
    elems = [e for e in elems if e is not None and getattr(e, 'processes', None)]
    pipeline = pipeline_of(elems[0]) if elems else None
    if pipeline is None:
        return []
    surface = _surface(app, domain) if domain else app
    by_key = {}
    for elem in elems:
        for row in elem.processes:
            by_key.setdefault(row['key'], []).append(row)
    # Le plan d'exécution du lot (`batch_plan`, 2026-12-10) : ce qui est commun aux filles et ce
    # qui varie, dit par étape, avec ses cards groupées par modèle.
    try:
        from wama.common.services import batch_plan
        plan = {lot_step.step: lot_step for lot_step in batch_plan.plan_for(elems)}
    except Exception:
        logger.warning('[batch_process_rows] plan du lot illisible', exc_info=True)
        plan = {}
    rows = []
    for spec in pipeline.ordered():
        active = [r for r in by_key.get(spec.key, ()) if r.get('state') == 'active']
        if not active:
            continue
        statuses = [r.get('status') for r in active]
        done = statuses.count('SUCCESS')
        status = batch_step_status(statuses)
        try:
            url = reverse('common:api_process_on_batch',
                          args=[surface, batch_info['obj'].pk, spec.key])
        except NoReverseMatch:
            url = ''
        lot_step = plan.get(spec.key)
        rows.append({'key': spec.key, 'label': spec.label or spec.key, 'status': status,
                     'active': len(active), 'done': done, 'url': url,
                     'varies': lot_step.varies if lot_step else None,
                     'plan': batch_plan.describe(lot_step, app, elems[0]) if lot_step else ''})
    return rows if len(rows) > 1 else []


@register.simple_tag
def lot_step_plan(source, key):
    """`{varies, said}` d'une étape que le lot joue à la place de `source` : le repère « = » ou « ⑂ » du plan et son
    infobulle, que portait la bande de ce lot (`batch_process_rows`) ; None sans plan. Lu une fois par card RENDUE,
    jamais au suivi."""
    from wama.common.services import batch_plan
    if getattr(source, 'pk', None) is None:
        return None
    if not hasattr(source, '_lot_plan'):
        source._lot_plan = {}
        try:
            cards = getattr(source, '_lot_cards', None)          # posées par `AppPipeline.lot_steps`
            if cards is None:
                cards = batch_plan.variations_of(source, light=True)
            source._lot_plan = {step.step: {'varies': step.varies,
                                            'said': batch_plan.describe(step, source._meta.app_label, cards[0])}
                                for step in (batch_plan.plan_for(cards) if cards else ())}
        except Exception:
            logger.warning('[lot_step_plan] plan du lot illisible', exc_info=True)
    return source._lot_plan.get(key)


@register.simple_tag
def lot_foot(batch_info):
    """Ce que dit le PIED d'un lot rangé sous sa card source (`batch_identity.foot_of`), `{}` pour un autre lot —
    au rendu, donc sur les cards décorées (`shown_state`)."""
    from wama.common.services.batch_identity import foot_of
    return foot_of(batch_info)


@register.simple_tag
def lot_inputs_url(app, domain, pk) -> str:
    """L'onglet « Éléments d'entrée » d'un lot (`input_views.lot_inputs`) ; '' pour une app sans lot adressable."""
    from django.urls import reverse
    from wama.common.utils.app_modes import domain_surface
    from wama.common.utils.batch_common import batch_model_for_app
    surface = (domain_surface(app, domain) if domain else '') or app
    return reverse('common:api_lot_inputs', args=[surface, pk]) if surface and batch_model_for_app(surface) else ''


@register.simple_tag
def lot_state(batch_info) -> str:
    """L'état commun d'un lot, lu sur ses compteurs — la règle des étapes d'un lot (`process_runs.
    batch_step_status`), celle que `queue-actions.js::updateBatchHeader` rejoue."""
    from wama.common.services.process_runs import batch_step_status
    done, running, failed = (int(batch_info.get(f'{key}_count') or 0) for key in ('success', 'running', 'failure'))
    rest = max(0, int(getattr(batch_info.get('obj'), 'total', 0) or 0) - done - running - failed)
    return batch_step_status(['SUCCESS'] * done + ['RUNNING'] * running + ['FAILURE'] * failed + ['PENDING'] * rest)


@register.simple_tag
def lot_order_modes():
    """Les modes du ▶ d'un lot (`batch_plan.mode_choices` : automatique, card après card, modèle
    après modèle), pour le menu accolé au ▶ de la card mère — les mots et le défaut viennent de
    l'ordonnanceur, le gabarit n'en écrit aucun (`ROUTE §10.6` 4.5, marche 6)."""
    from wama.common.services.batch_plan import mode_choices
    return mode_choices()


@register.simple_tag
def domain_route_prefix(app, domain=None):
    """Préfixe des routes de ce domaine, LU dans la déclaration (`app_modes.route_prefix`).

    Remplace le paramètre `batch_ns` que la card mère de lot recevait à la main (2026-08-23).
    La différence n'est pas cosmétique : `batch_ns='enhancer:audio_batch'` était un namespace
    d'app écrit dans un gabarit d'app — donc une rustine qui ne se propageait pas. Ici le
    gabarit ne connaît que SON nom et SON domaine ; c'est la déclaration qui sait le reste, et
    une future app à trois domaines n'aura rien à passer de plus.
    """
    if not domain:
        return ''
    from wama.common.utils.app_modes import route_prefix
    p = route_prefix(app, domain)
    return f'{p}_' if p else ''


@register.simple_tag
def domain_surface(app, domain):
    """La SURFACE de ce domaine (`app_modes.domain_surface` : `enhancer.audio`), la clé sous
    laquelle l'app enregistre son élément (aperçu, détail). Une card l'écrivait en dur ; copiée
    dans une jumelle, elle visait l'élément de la SOURCE (2026-11-17)."""
    from wama.common.utils.app_modes import domain_surface as _surface
    return _surface(app, domain)


@register.simple_tag
def queue_context(app, domain=None):
    """Ce que la FILE commune (`common/_queue.html`, 2026-10-20) lit de la déclaration de l'app :
    les URLs de ses trois actions globales et l'icône de son état vide.

    Les routes se LISENT sous chaque orthographe admise (`urls_gen.route_variants` — l'anonymizer
    dit `clear_all_media`), préfixées par le domaine qui a ses propres routes (`route_prefix` :
    l'audio de l'enhancer). Une route absente rend '' : le partial des actions retombe alors sur
    son bouton désactivé, comme avant. Quand plusieurs domaines PARTAGENT les mêmes routes
    (l'imager : image et vidéo), le ⬇ se borne au sien par `?domain=` — la lecture de
    `progress_views.download_all`.

    La BARRE DE PROGRESSION de la file (`common/_global_progress.html`, 2026-11-01) lit ici son
    adresse et sa clé, par la même règle : la route `global_progress` du domaine, et quand les
    domaines partagent leurs routes, la clé du domaine dans la réponse imbriquée
    (`progress_views.global_progress`, `{image: {…}, video: {…}}`).

    L'icône est celle du domaine, sinon celle de l'app (`app_registry.app_identity`)."""
    from django.urls import reverse
    from wama.common.app_registry import app_identity
    from wama.common.manifests.codegen.urls_gen import served_route
    from wama.common.utils.app_modes import get_domain, get_domains, route_prefix

    p = route_prefix(app, domain) if domain else ''
    pfx = f'{p}_' if p else ''

    def _url(canonical):
        name = served_route(app, canonical, prefix=pfx)
        return reverse(f'{app}:{name}') if name else ''

    download = _url('download_all')
    shared = sum(1 for d in get_domains(app) if not d.get('route_prefix')) > 1
    narrowed = bool(domain and not p and shared)
    if download and narrowed:
        download += f'?domain={domain}'
    icon = (get_domain(app, domain).get('icon') if domain else '') or ''
    if icon and ' ' not in icon:        # le domaine la déclare courte (`fa-image`)
        icon = f'fas {icon}'
    # La route des RÉGLAGES d'un élément, id factice `/0/` (2026-11-18) : `update` sous ses
    # orthographes admises, derrière le préfixe du domaine (`audio_update` de l'enhancer) — le volet
    # enregistre un élément par elle (`WamaInspector.initFromSchema`, l'entrée `data-settings-url`).
    item_settings = served_route(app, 'update', [0], prefix=pfx)
    return {'start_url': _url('start_all'), 'clear_url': _url('clear_all'),
            'download_url': download,
            'progress_url': _url('global_progress'),
            'progress_key': domain if narrowed else '',
            'settings_url': reverse(f'{app}:{item_settings}', args=[0]) if item_settings else '',
            'empty_icon': icon or app_identity(app).get('icon') or 'fas fa-inbox'}


@register.simple_tag
def queue_scopes(action):
    """Les entrées du menu ▾ de « tout lancer » (`start`) ou de « tout effacer » (`clear`) de la
    barre de file — la table de la fabrique (`item_views.START_SCOPES` / `CLEAR_SCOPES`), jamais
    une liste écrite dans le gabarit (2026-10-29)."""
    from wama.common.utils.item_views import queue_scopes as scopes
    return scopes(action)


@register.simple_tag
def live_input_declared(app):
    """L'app déclare-t-elle la capture EN DIRECT (`has_live_input`) ? — pour la card v3, qui
    affichait le bouton Speak sur le seul littéral `show_live` de la page (2026-09-28)."""
    from wama.common.app_registry import app_has_live_input
    return app_has_live_input(app)


@register.simple_tag
def instant_result_url(app):
    """L'adresse du résultat INSTANTANÉ de l'app (route `instant`), ou '' si elle ne déclare pas
    `instant_preview` — la card d'entrée n'affiche sa zone de résultat que sur cette lecture
    (2026-10-16, `CARD_DESIGN §11.11 D bis`). Une capacité déclarée sans route se tait au lieu de
    rendre une zone morte."""
    from django.urls import NoReverseMatch, reverse
    from wama.common.app_registry import app_instant_preview
    if not app_instant_preview(app):
        return ''
    try:
        return reverse(f'{app}:instant')
    except NoReverseMatch:
        return ''


class CardSlots(list):
    """Les slot-rows d'une card d'entrée, plus sa FORME D'ENTRÉE (`entry`, `app_registry.entry_form`)
    — calculée sur les MÊMES ports et la MÊME obligation que les onglets, en une lecture : le gabarit
    lit `ports.entry.work_suffices` (ex-`drop_creates`) et `ports.entry.prompt` au lieu des littéraux de page
    `depot_cree` / `show_prompt` (2026-10-19). `needs_json` (2026-11-25) : l'obligation de la forme
    (`entry['needs']`) en JSON, posée sur la card (`data-wama-needs`) pour que ses boutons « Ajouter
    à la file » et « Lancer » ne s'activent qu'une fois remplie."""
    entry = {'creating': [], 'work_suffices': True, 'prompt': '', 'needs': [], 'settings_only': False,
             'settings_suffice': False}

    @property
    def needs_json(self):
        import json
        return json.dumps((self.entry or {}).get('needs') or [])


@register.simple_tag
def input_slots(app, domain=None):
    """Les SLOT-ROWS de la card d'entrée v4 — une par PORT déclaré, avec ses modalités.

    Le gabarit ne reçoit plus des littéraux par app (`show_url`, `show_media_library`,
    `reference_accept`…) mais la LISTE de ce que l'app déclare : `studio_node_ports(app)`
    en est la seule source. Ajouter un port à une app lui donne son slot, sans toucher au
    gabarit — c'est la règle « métadonnée-driven » appliquée à la zone de preview
    (`CARD_DESIGN §11.11 B`).

    Ce que le tag DÉRIVE, et pourquoi chaque dérivation est légitime :
      - `accept`  : des `types` du port (jamais de l'app) — c'est ce qui donne enfin à la
                    médiathèque un filtre PAR RÔLE (exigence 5 du §11.8, aujourd'hui globale
                    à la card et donc parfois fausse) ;
      - `folder`  : seulement si le port est `multi` — importer un dossier dans un slot qui
                    n'accepte qu'un fichier n'a aucun sens ;
      - `url`     : sur le port de travail PRINCIPAL quand le modèle du domaine déclare l'ingest
                    distant à sa nature (`source_ingest.port_url_source`, 2026-11-23) — une
                    référence garde son champ URL, lu à l'ajout (`[data-port-url]`) ;
      - `live`    : la CAPACITÉ d'app `has_live_input` (`app_registry.app_has_live_input`,
                    2026-09-28) — déclarée au catalogue, lue ici ; plus de littéral `show_live`
                    passé par la page.

    Le port `prompt` est EXCLU : ce n'est pas un slot de la zone de preview, c'est la cellule
    primaire au-dessus (§11.9 C — le seul élément autorisé à grandir). Qu'elle soit rendue, et
    qu'un dépôt crée ou joigne, c'est la forme d'entrée de la liste rendue (`CardSlots.entry`).
    """
    from wama.common.app_registry import app_own_input_ports, card_input_ports

    # UN inventaire pour la card et le nœud du Studio (`studio_node_ports`), qui porte EN TÊTE les
    # ports que l'app consomme elle-même (le fichier de travail du synthesizer) ; moins les ports
    # qu'un RÉGLAGE porte (la voix de référence du synthesizer, choisie dans `voice_preset`) — LA
    # lecture de la card, `card_input_ports` (2026-12-15 : l'arrivée d'un fichier la lit aussi).
    # `card_ports` ne sert plus qu'à leurs OBLIGATIONS (`known` ci-dessous). 2026-09-30.
    card_ports = app_own_input_ports(app)
    ports = card_input_ports(app)
    # Une page qui ALIMENTE un nœud intégré hors du Studio (« Mon RAG » → `rag_output`, 2026-12-02)
    # nomme le nœud, pas une app : ses ports sont ceux qu'il déclare, au vocabulaire de la card
    # (`BuiltinNode.card_ports`). Il n'a ni modèle, ni lot, ni route ▶ : l'ajout est câblé par la
    # page (`primary_btn_id`), et son URL se lit à l'ajout (`url` du port, jamais un lot d'une ligne).
    node = None
    if not ports:
        from wama.common.app_registry import APP_CATALOG
        from wama.common.manifests.builtin.pipeline import builtin_node
        node = None if app in APP_CATALOG else builtin_node(app)
        ports = node.card_ports() if node is not None else []
    # Card d'un DOMAINE (imager image/vidéo, enhancer image-vidéo/audio — deux cards par page) :
    # seulement les ports dont le domaine accepte les natures (`ports_for_domain`, 2026-09-30).
    domain = domain or None
    if domain:
        from wama.common.app_registry import ports_for_domain
        ports = ports_for_domain(app, domain, ports)

    # ── L'OBLIGATION VIENT DES MODÈLES, pas du groupe (2026-09-11) ──────────────────────
    # `required` valait `group == 'travail'` : tout port de travail était donc annoncé
    # « requis ». Mesuré au navigateur sur la card v4 de l'imager, elle affichait « Image de
    # travail REQUIS » alors que `work_image` n'est exigé que par 2 de ses 12 modèles (les 10
    # autres génèrent depuis le seul prompt). C'est un mensonge d'interface : l'utilisateur
    # d'un modèle texte→image se serait cru bloqué faute d'image.
    # L'union sait la vérité (`app_input_ports` : requis = exigé par TOUS les modèles retenus),
    # et c'est ce que dit `matches_inputs` côté serveur. Repli sur l'ancien critère quand
    # l'union est vide (app sans moteur IA) — le comportement d'avant, exactement.
    # Les ports du RÉSULTAT (`app_result_ports`) portent leur propre obligation — jamais requis :
    # sans eux ici, le repli par groupe annoncerait « requis » le `work_result` (groupe travail).
    from wama.common.app_registry import app_input_ports, app_result_ports
    result_ports = app_result_ports(app)
    known = (app_input_ports(app, domain) or []) + result_ports + card_ports
    oblig = {p['id']: p['required'] for p in known}
    # « L'un OU l'autre » (2026-09-30, `app_input_ports`) : l'avatarizer exige une image OU un
    # objet 3D. Le PREMIER port du groupe (ordre des onglets) est celui que le geste nocturne
    # remplit (`ui_smoke._fill_required_ports`) — il en faut un, pas deux.
    alternatives = {p['id']: p.get('one_of') or [] for p in known}
    port_labels = {p['id']: p.get('label', p['id']) for p in known}
    # Le prompt n'est jamais un onglet : dans « requis · ou … » il se dit comme on le voit.
    port_labels['prompt'] = 'le texte saisi'
    seen_groups = set()
    textes = {p['id']: p.get('description', '') for p in known}
    # Un port du RÉSULTAT n'entre pas par l'upload mais par l'ÉVALUATION : ses formats sont
    # ceux qu'elle déclare savoir lire (`reference_extensions`), pas `input_extensions`.
    result_ids = {p['id'] for p in result_ports}

    from wama.common.app_registry import entry_form, port_accept
    from wama.common.utils.app_modes import library_nature_for
    from wama.common.utils.gathered_files import gathering, one_card_default
    from wama.common.utils.source_ingest import port_url_source
    slots = CardSlots()
    # La forme d'entrée se lit sur les ports de CETTE card, avec l'obligation de son domaine — celle
    # que les onglets affichent ; un port que l'union du domaine ne nomme pas garde la sienne.
    slots.entry = entry_form([
        dict(p, required=oblig.get(p.get('id'), p.get('required')),
             one_of=alternatives.get(p.get('id'), p.get('one_of')))
        if p.get('id') in oblig else p for p in ports])
    primary_seen = reference_seen = False
    from wama.common.app_registry import holds_several, is_context_token, typed_only
    for port in ports:
        # Une consigne, ou un contenu que l'app ne prend qu'en SAISIE (le texte à dire de
        # l'avatarizer, 2026-11-29) : la cellule de saisie le porte, il n'a pas d'onglet.
        if typed_only(port):
            continue
        types = port.get('types') or []
        # Les natures que l'onglet prend en FICHIER : un contenu texte (`work_text`) porte aussi le
        # type `prompt`, celui de sa saisie — la médiathèque s'ouvrait alors non filtrée (2026-12-01).
        from wama.common.app_registry import file_natures
        file_types = file_natures(port)
        # Ce que l'app DÉCLARE pour les natures du port — la liste que l'upload vérifie ; pour
        # un port du résultat, celle que l'évaluation lit.
        accept = ((port.get('id') in result_ids and _result_reference_accept(app))
                  or port_accept(app, types))
        travail = port.get('group') == 'travail'
        # IMPORT = UN SEUL GESTE (décision Fabien 05/09) : fichier(s) ET dossier(s), dépôt ET
        # clic — `drop` et `folder` ne sont plus deux modalités. Le sélecteur de dossier reste
        # une affordance DANS la tuile Importer (contrainte de l'<input> natif), sur les ports
        # `multi` seulement.
        mods = ['import', 'library', 'url']
        # Le PREMIER port de travail est le port PRINCIPAL : il porte les ids historiques de la
        # card (dropzone, input, dossier, URL, gabarit de lot) — ceux que lisent `WamaImport` et
        # les gestes nocturnes. Les ports de travail suivants (l'avatarizer : audio ET image)
        # reçoivent des ids dérivés de leur port (2026-09-29) : sans cela la v4 rendait N
        # dropzones au même id.
        primary = travail and not primary_seen
        primary_seen = primary_seen or primary
        # Même règle pour les RÉFÉRENCES (2026-10-01) : la première garde les ids historiques que
        # l'app déclare (`reference_input_id` — composer `melodyInput`, imager) ; les suivantes
        # (la partition de YuE2 à côté de la mélodie) reçoivent des ids dérivés de leur port.
        # Sans cela, deux onglets de référence rendaient deux `<input>` au même id.
        reference = port.get('group') == 'reference'
        secondary_reference = reference and reference_seen
        reference_seen = reference_seen or reference
        others = alternatives.get(port.get('id')) or []
        one_of_group = frozenset(others + [port.get('id')]) if others else None
        one_of_first = bool(one_of_group) and one_of_group not in seen_groups
        if one_of_group:
            seen_groups.add(one_of_group)
        slots.append({
            'id': port.get('id'),
            'kind': 'file',
            'label': port.get('label') or port.get('id'),
            'group': port.get('group'),
            'accept': accept,
            'primary': primary,
            'secondary_reference': secondary_reference,
            # `media_library_type` n'accepte qu'UNE valeur : un port multi-nature (converter)
            # ouvre la médiathèque non filtrée plutôt que sur une nature arbitraire.
            'library_type': file_types[0] if len(file_types) == 1 else 'all',
            # Son LIBELLÉ (« Objets 3D », pas la clé `3d`) — table déclarée avec les catégories.
            'library_type_label': _category_label(file_types[0] if len(file_types) == 1 else 'all'),
            # L'ONGLET d'ouverture de la médiathèque, quand l'app le déclare (`library_natures`).
            'library_prefer': library_nature_for(app, port.get('id')),
            # Son LIBELLÉ, celui de la nature (« Objet 3D », pas la clé `object3d`).
            'library_prefer_label': _nature_label(library_nature_for(app, port.get('id'))),
            'multi': bool(port.get('multi')),
            'required': oblig.get(port.get('id'), travail),
            # Requis « ou » ces autres ports (libellés, pour être affichés tels quels) — et le
            # premier du groupe, celui qu'un geste automatique remplit.
            'one_of': [port_labels.get(a, a) for a in others],
            'one_of_first': one_of_first,
            # Texte qui dit À QUOI sert cette entrée (demande Fabien 10/09) : deux onglets
            # « Image » ne se distinguent pas par leur type — il faut dire lequel sera ÉDITÉ et
            # lequel GUIDERA. Vide tant que le gabarit ne l'affiche pas : ajout additif.
            'description': textes.get(port.get('id'), '') or port.get('description', ''),
            'modalities': mods,
            # L'import par URL du port PRINCIPAL suit la déclaration `WAMA_INGEST` du modèle de ce
            # domaine (`source_ingest.port_url_source`, `WAMA_APP_CONVENTIONS §URL`) — plus le
            # littéral `url_input_id` d'une page, que trois cards réelles ne passaient pas
            # (2026-11-23). La valeur est le champ qui GARDE l'URL ('' : pas d'URL ici).
            'url': (port.get('url', '') if node is not None
                    else port_url_source(app, domain, types)) if primary else '',
            # La card d'un NŒUD n'a pas de voie d'import (`WamaImport` est celle d'une app) : sa
            # tuile Importer se câble comme celle d'une référence (`data-port-import-self`), et la
            # médiathèque y DÉSIGNE le fichier.
            'import_self': node is not None,
            # Un port de CONTEXTE (`app_registry.is_context_token`, 2026-12-02) : ses modalités
            # propres (« Depuis mon RAG », « garder aussi dans mon RAG ») à la place de l'URL.
            'context': is_context_token(port.get('id')),
            # Plusieurs fichiers POUR l'élément (`app_registry.holds_several`) : ils partent ensemble
            # avec lui, jamais en lot (`data-port-several`, lu par `WamaApp.addToQueue`).
            'holds_several': holds_several(port),
            # « Une seule card » (2026-12-28) : comment ce port réunit plusieurs fichiers de travail,
            # déduit de l'app (`gathered_files.gathering`, vide = pas d'interrupteur).
            'gathering': gathering(app, port, domain or '') if node is None else {},
            'one_card': one_card_default(app, domain or '') if node is None else False,
        })
    if node is not None:
        slots.entry = dict(slots.entry, work_suffices=False)
    # La NATURE du résultat de l'app (2026-12-01) — sa première nature de sortie DÉCLARÉE, lue à sa
    # source unique (`_result_natures`, celle des ports du résultat) : la zone du résultat en direct
    # la lit. Un TEXTE suit la frappe ; un SON se demande au geste « Écouter » (`wama-instant.js`,
    # mode `listen`) — redire un son à chaque touche serait une cacophonie, et un calcul de plus à
    # chaque lettre.
    from wama.common.app_registry import _result_natures
    natures = _result_natures(app)
    slots.entry = dict(slots.entry, result=natures[0] if natures else '')
    from wama.common.app_registry import app_has_live_input
    if app_has_live_input(app):
        # LE LIVE EST UN PORT, pas une modalité (décision Fabien 05/09, CARD_DESIGN §11.11 D) :
        # « en direct » est une SOURCE alternative au fichier de travail, pas une façon de le
        # fournir. Sa modalité unique ARME ; ▶ démarre (deux temps, §11.9 A).
        slots.append({
            'id': 'live', 'kind': 'live', 'label': 'En direct', 'group': 'live',
            'accept': '', 'library_type': 'all', 'multi': False, 'required': False,
            'description': "Capture en direct au lieu d'un fichier. Le clic ARME, ▶ démarre.",
            'modalities': ['arm'],
        })
        # Une SOURCE ALTERNATIVE au fichier de travail : elle remplit la même obligation (2026-11-29,
        # le geste explicite — l'enregistrement remplit la card, « Ajouter à la file » la crée).
        work = slots.entry.get('work')
        if work:
            slots.entry = dict(slots.entry, needs=[group + ['live'] if work in group else group
                                                   for group in slots.entry.get('needs') or []])
    # LES SOURCES qu'on enregistre ici (`live_sources`, 2026-12-28, le Recorder) — le premier geste d'une
    # app qui les déclare. L'onglet ne tient rien : la prise arrive sur le port de TRAVAIL, désignée,
    # donc aucune obligation ne change.
    from wama.common.app_registry import app_live_sources
    kinds = app_live_sources(app) if node is None else ()
    if kinds:
        from django.urls import reverse

        from wama.common.app_registry import APP_CATALOG
        from wama.common.devices import connections
        from wama.common.services.live_takes import KINDS
        # Les appareils que le navigateur ne tient pas (2026-12-30) : à une app dont une card porte des données.
        ways = connections() if 'dataset' in (APP_CATALOG.get(app, {}).get('input_types') or ()) else ()
        slots.insert(0, {
            'id': 'sources', 'kind': 'sources', 'label': 'En direct', 'group': 'sources',
            'accept': '', 'library_type': 'all', 'multi': False, 'required': False,
            'description': "Choisissez vos sources, réglez-les, enregistrez : la prise remplit la card.",
            'sources': [{'kind': k, 'label': KINDS[k]['label'], 'icon': KINDS[k]['icon']} for k in kinds],
            'ways': [{'key': w.key, 'label': w.label, 'how': w.how, 'connect': reverse(w.connect) if w.connect else '',
                      'download': reverse(w.download[0], args=[w.download[1]]) if w.download else ''} for w in ways],
        })
    return slots


@register.simple_tag
def ports_have_group(ports, group):
    """Un des ports de la card appartient-il à ce groupe (`reference`, `travail`…) ? — pour qu'un
    gabarit décide sur la LISTE qu'il a reçue, sans reboucler dessus."""
    return any((p or {}).get('group') == group for p in (ports or []))


@register.simple_tag
def source_ingest_state(elem):
    """L'entrée de la card se télécharge-t-elle encore ? — `ingest_state` de `source_ingest`
    (`{'url', 'state', 'error'}` ou None). Lu par la bande commune `_card_processes.html`, qui
    pose le marqueur que `wama-app-base.js` suit pour redemander la card à l'arrivée du fichier."""
    from wama.common.utils.source_ingest import ingest_state
    try:
        return ingest_state(elem) if elem is not None and getattr(elem, 'pk', None) else None
    except Exception:
        return None                      # un rendu de card n'échoue jamais pour ce marqueur


@register.simple_tag
def lot_slot(app):
    """L'onglet « Fichier de lot » de la card v4 (« Lot » jusqu'au 2026-10-20 : le LOT, une card mère
    et ses filles, vient aussi de plusieurs fichiers de travail) — `None` si l'app ne déclare pas le
    lot (`has_batch`).

    Ce n'est PAS un port (décision de Fabien, 2026-09-29) : un port est une entrée d'un nœud
    Studio (`studio_node_ports`), qui passe dans les manifestes et les pipelines. Un fichier de
    lot n'est l'entrée d'aucun nœud : chacune de ses lignes remplit une card ENTIÈRE — fichier de
    travail, prompt, référence, sortie, réglages, programmation (`BATCH_FORMAT.md`). D'où un
    onglet de la card, rendu comme les ports, jamais déclaré parmi eux.

    Il donne à la règle 1 de BATCH_FORMAT (« l'intention déclarée prime ») son geste : posé
    ici, un fichier EST un lot ; posé sur le port de travail, c'est toujours sa STRUCTURE qui
    décide (règle 2 — `WamaImport` tente la détection, puis retombe sur le contenu). Et une app
    SANS port de travail (composer, synthesizer) garde son import de lot.
    """
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS
    if not (APP_CATALOG.get(app) or {}).get('has_batch'):
        return None
    return {'accept': ','.join('.' + e for e in SUPPORTED_BATCH_EXTENSIONS),
            'formats': ' · '.join(e.upper() for e in SUPPORTED_BATCH_EXTENSIONS)}


@register.inclusion_tag('common/_surface_button.html')
def surface_button(app, key, item):
    """Le bouton ÉDITER (`edit-btn`, nom canonique du 2026-08-23) qui ouvre la SURFACE `key` de
    l'élément (chantier SURFACES, 2026-10-10). Il se DÉDUIT de la déclaration (`<app>/surfaces.py`) :
    rendu seulement si la surface existe, ACTIF seulement si elle s'ouvre sur cet élément — sinon
    grisé, avec la raison en info-bulle (une action qui n'a pas lieu reste visible, comme ⬇)."""
    from django.urls import reverse
    from wama.common.surfaces import surface
    found = surface(app, key)
    # Une surface RÉSERVÉE à une autre nature d'élément (`Surface.only`, 2026-11-15) ne se propose
    # pas : la card d'une app qui en déclare une par nature ne montre que la sienne.
    if found is None or not found.concerns(item):
        return {'shown': False}
    ok, reason = found.can_open(item)
    if found.edit_state is not None:
        # L'état que l'élément PORTE (`Surface.edit_state` : la correction du transcriber est un
        # brouillon ou terminée, 2026-10-21).
        state = found.edit_state(item) or 'none'
    else:
        # « Corrigé » se lit d'une couche de corrections non vide ; un fichier texte édité est
        # TOUJOURS rempli (c'est la sortie du process) et ne dit donc rien de tel.
        # Une surface sans couche de corrections déclarée (`edits` vide : le Lab) n'en a aucune.
        corrections = (not found.text_value and found.edits
                       and (getattr(item, found.edits, None) or {}))
        state = 'done' if corrections else 'none'
    suffix = {'draft': ' — brouillon en cours', 'done': ' — corrigé'}.get(state, '')
    return {
        'shown': True, 'ok': ok,
        'url': reverse('common:surface', args=[app, key, item.pk]),
        'title': (found.label + suffix) if ok else reason,
        # État du geste, rendu par le CSS commun de `edit-btn` (contour plein = corrigé).
        'state': state,
    }
