"""
Studio — canvas d'édition de PIPELINES (corrigé le 2026-09-15) : nœuds de tous types — entrées,
apps (ports typés depuis APP_CATALOG + app_modes), fonctions du catalogue (depuis le 2026-09-09),
sortie — les connexions étant validées par compatibilité de types (« typage par connexion »).
L'ancienne formule « chaque nœud = une app » est périmée. Vocabulaire process / pipeline / nœud /
card : WAMA_APP_GENERATION_ROUTE.md §10.6 ; vision : STUDIO_VISION.md.
"""
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render


@login_required
def index(request):
    """Canvas du studio. (Corrigé le 2026-09-15 : l'exécution réelle existe depuis le
    2026-07-11 — `api_run` → `services/launch.launch_graph` → `tasks.run_pipeline_task`.)

    Le volet déclare ce que la page remplit (l'inspecteur du nœud et ses actions) : la section
    Médias n'y portait que le texte par défaut (2026-10-20).

    Les runs EN COURS dont le worker est mort se soldent à l'ouverture (2026-11-06) — la
    réconciliation que chaque page d'app fait (`reconcile_queue_of`, LA brique commune)."""
    from wama.common.utils.process_control import reconcile_queue_of
    from wama.common.utils.volet import volet
    from .models import StudioRun
    reconcile_queue_of(StudioRun, request.user)
    return render(request, 'studio/index.html', {'volet': volet(medias=False)})


@login_required
def pipelines_catalog(request):
    """« Pipelines » — la page du registre `pipelines` (2026-12-08, étape 3 de l'ordre de travail de
    `WAMA_COLLABORATION §4.8` : une page des pipelines, alignée sur le Studio et sur tous les mondes).

    Les pipelines DÉCLARÉS par les apps que le compte peut ouvrir (`_declared_pipelines`, la règle
    de la palette — système), et ceux ENREGISTRÉS au Studio qu'il voit (`user_pipelines`, les siens
    et ceux qu'on lui partage), rangés par provenance comme toute famille à auteur, avec leurs gestes
    (`_owned_row_gestures.html`, `registry_gestures`). « Ouvrir au Studio » passe la valeur du
    sélecteur de la barre du Studio (`?pipeline=`), qui ouvre le même document."""
    from wama.common.manifests.builtin.pipeline import registered_pipeline_keys
    from wama.common.manifests.ownership import PROVENANCE_GROUPS, provenance_counts, provenance_facet
    from wama.common.utils.volet import volet
    from wama.common.app_registry import app_identity, world_label
    from .services.user_pipelines import as_dict, visible_pipelines
    saved = [as_dict(row, request.user) for row in visible_pipelines(request.user)]
    declared = []
    for key, manifest in _declared_pipelines(request.user, registered_pipeline_keys()).items():
        nodes = (manifest.get('body') or {}).get('nodes') or []
        apps = sorted({_node_app(n) for n in nodes if n.get('app')})
        declared.append({'key': key, 'name': manifest.get('name') or key,
                         'world': world_label(manifest.get('world') or '') if manifest.get('world') else '',
                         'description': manifest.get('description') or '', 'nodes': len(nodes),
                         'apps': [app_identity(app)['label'] for app in apps],
                         'open': f'declared:{key}'})
    return render(request, 'studio/pipelines.html', {
        'saved': saved, 'declared': sorted(declared, key=lambda d: d['name'].lower()),
        'counts': provenance_counts(saved),
        'system_group': PROVENANCE_GROUPS['system'],   # un pipeline déclaré est système
        'facets': [provenance_facet([*(row['group'] for row in saved), *([PROVENANCE_GROUPS['system']] if declared else ())])],
        'placeholder': 'Rechercher (nom, app, monde…)', 'volet': volet(medias=False, actions=False)})


@login_required
def api_nodes(request):
    """
    Catalogue des nœuds du studio (métadonnée-driven) : label/icône/couleur + description + PORTS
    typés (entrée travail/prompt/référence, sortie) — nœuds APP dérivés d'APP_CATALOG + app_modes,
    et nœuds FONCTION du catalogue de fonctions (depuis le 2026-09-09, bloc D13 de
    `services/palette.py`, où la construction vit depuis le 2026-10-19).
    Vocabulaire unifié en catégories média → « typage par connexion » cohérent côté JS. Filtré par
    accès. ⚠ (précisé le 2026-09-15 → WAMA_APP_GENERATION_ROUTE.md §10.6 5.4) : les pipelines
    SAUVEGARDÉS n'y figurent pas (ils passent par `api_pipelines`) ; la cible d'alors — un
    « Catalogue » en sections qui les inclut — est la palette de la page (`studio/index.html:55`,
    section Pipelines de `wama-studio.js:213-224` : les miens et ceux déclarés par les apps ;
    précisé le 2026-10-31).

    RÉGLAGES servis avec le catalogue (`schemas`, ROUTE §10.6 3.3bis, R2 — 2026-10-18) : le schéma
    `Param` de chaque nœud servi ici (`node_params.node_schema`), sous le MÊME filtre d'accès. Ils
    vivaient sur une route à part (`api_run_options`, REMOVAL_LEDGER R143), arrivée 10 à 15 s
    après le catalogue : tant qu'elle n'était pas là, un nœud sélectionné ne montrait AUCUN
    réglage, sans rien dire — et elle servait les nœuds de toutes les apps, accès ou non.

    Seul un nœud d'app EXÉCUTABLE est offert (`runners.runner_for`, la règle du lancement) : une
    jumelle sans outil de création (`generic_runner._twin_can_create`) apparaissait à la palette,
    sans réglages, et le lancement la refusait dès qu'on la reliait.
    """
    from wama.common.catalog.data_types import known_types      # accesseur unique (2026-09-16)
    from .services.node_params import node_schema
    from .services.palette import palette_nodes
    # La palette du compte — la MÊME règle que le lancement (`services/palette.py`, 2026-10-19) :
    # ce qu'on ne peut pas poser ne se lance pas.
    nodes = palette_nodes(request.user)
    schemas = {node: schema for node in nodes if (schema := node_schema(node)) is not None}
    return JsonResponse({'nodes': nodes, 'schemas': schemas, 'data_types': sorted(known_types())})


@login_required
def api_unavailable_nodes(request):
    """POURQUOI des nœuds d'un graphe ouvert ne sont pas dans la palette du compte (2026-10-19,
    décision de Fabien : la raison s'affiche SUR le nœud gardé, pas seulement au lancement).

    GET `?key=<identifiant de palette>` répété → `{reasons: {clé: {code, label, message}}}` ; une
    clé que la palette offre n'y figure pas. La raison est celle du refus au lancement
    (`palette.unavailable_reason`) — une seule règle, lue des deux côtés."""
    from .services.palette import palette_nodes, unavailable_reason
    keys = [k for k in dict.fromkeys(request.GET.getlist('key')) if k][:200]
    offered = palette_nodes(request.user)
    reasons = {key: reason for key in keys
               if (reason := unavailable_reason(request.user, {'app': key}, offered))}
    return JsonResponse({'reasons': reasons})


# ─────────────────────────────────────────────────────────────────────────────
# Persistance + exécution (2026-07-11 — PROJECT_STATUS §15 : les 2 ⏳ du studio)
# ─────────────────────────────────────────────────────────────────────────────

def _json_body(request):
    import json
    try:
        return json.loads(request.body or b'{}')
    except (ValueError, TypeError):
        return {}


@login_required
def api_pipelines(request):
    """GET : liste des pipelines sauvegardés — les siens et ceux qu'on lui partage (`listable_by`,
    `ROADMAP §29` étape 4) pour les exécuter. POST : sauvegarde (upsert par nom) — toujours le SIEN : un pipeline
    partagé s'enregistre par son adresse (`api_pipeline_detail`), sous un autre nom il devient une copie."""
    from .models import StudioPipeline
    from .services import user_pipelines
    if request.method == 'POST':
        data = _json_body(request)
        name = (data.get('name') or '').strip()[:120]
        if not name:
            return JsonResponse({'error': 'Nom de pipeline requis'}, status=400)
        existing = StudioPipeline.objects.filter(user=request.user, name=name).first()
        try:
            graph = user_pipelines.graph_to_save(request.user, data.get('graph'), existing)
        except user_pipelines.PipelineRefused as refused:
            return JsonResponse({'error': str(refused)}, status=refused.status)
        pipe, created = StudioPipeline.objects.update_or_create(
            user=request.user, name=name, defaults={'graph': graph})
        return JsonResponse({'id': pipe.pk, 'name': pipe.name, 'created': created, 'mode': 'own'})
    return JsonResponse({'pipelines': [
        {'id': p.pk, 'name': p.name, 'updated_at': p.updated_at.strftime('%d/%m %H:%M'),
         'nodes': len(p.graph.get('nodes', [])), 'mode': user_pipelines.mode_of(request.user, p),
         'owner': '' if p.user_id == request.user.pk else p.user.get_username()}
        for p in user_pipelines.openable(request.user)
    ]})


@login_required
def api_pipeline_detail(request, pk):
    """GET : ouvre un pipeline qu'on voit (`visible_or_404`) — SA version s'il en a une —, avec les nœuds que son partage
    lui prête (`lent`) ; reçu en lecture, il ne s'ouvre pas : ses résultats se lisent sur la page « Pipelines ». POST
    `{graph}` : l'y enregistre, selon le mode du partage (`user_pipelines.save_into`). DELETE : le retrait de toute
    famille (`user_pipelines.delete` → `ownership.remove_row`, 2026-12-08 : ses partages se closent, les personnes sont
    prévenues) — son auteur, ou un administrateur (D4 du §4.8)."""
    from django.http import Http404
    from wama.common.utils.scoping import visible_or_404
    from .models import StudioPipeline
    from .services import user_pipelines
    try:
        if request.method == 'DELETE':
            user_pipelines.delete(request.user, pk)
            return JsonResponse({'deleted': pk})
        pipe = user_pipelines.working_row(request.user, visible_or_404(StudioPipeline, request.user, pk=pk))
        if request.method == 'POST':
            graph = _json_body(request).get('graph') or {}
            asked, pipe = pipe, user_pipelines.save_into(request.user, pipe, graph)
            return JsonResponse({'id': pipe.pk, 'name': pipe.name, 'mode': user_pipelines.mode_of(request.user, pipe),
                                 'version_of': asked.name if asked.pk != pipe.pk else '',
                                 # Des fichiers copiés chez son auteur : le canvas prend leurs nouvelles adresses.
                                 **({'graph': pipe.graph} if pipe.graph != graph else {})})
        if not user_pipelines.may_open(request.user, pipe):
            raise user_pipelines.PipelineRefused(user_pipelines.READ_ONLY[0].upper() + user_pipelines.READ_ONLY[1:], status=403)
    except user_pipelines.PipelineRefused as refused:
        return JsonResponse({'error': str(refused)}, status=refused.status)
    except Http404:
        return JsonResponse({'error': 'Pipeline introuvable'}, status=404)
    return JsonResponse({'id': pipe.pk, 'name': pipe.name, 'graph': pipe.graph,
                         'mode': user_pipelines.mode_of(request.user, pipe),
                         'lent': user_pipelines.lent_nodes(request.user, pipe)})


# ── Pipelines DÉCLARÉS par les apps (registre de code) — les ouvrir au studio ─────────
# ROUTE §10.6 2.2 : « tout ce qui s'exécute dans une file doit pouvoir s'ouvrir au studio ».
# Source : les pipelines inscrits par `register_pipeline_source` (le kind ne connaît pas ses
# producteurs), rendus sous la forme canvas par `body_to_graph`. Lecture seule côté code : les
# modifier au studio puis sauvegarder en fait un pipeline PERSONNEL (StudioPipeline).

def _declared_pipelines(user, keys):
    """Les pipelines déclarés que `user` peut ouvrir, `{clé: manifeste}`.

    Un pipeline du code n'a pas d'auteur à lui : il suit ce qu'il fait tourner (`ROADMAP §29`
    étape 4). Chacun de ses nœuds — fonction, ou app — doit être accessible au compte, par les
    règles de la palette (`accessible_specs`, `accessible_apps`) : le pipeline d'une jumelle est
    donc à son créateur, comme ses process. La lecture de `visibility` dans le manifeste, qui
    disait « public » pour tous, est retirée."""
    from wama.accounts.permissions import accessible_apps
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import (PIPELINE_SOURCES, function_key,
                                                        node_kind, registered_pipeline_keys)
    known = set(registered_pipeline_keys())
    manifests = {key: m for key in keys if key in known and (m := PIPELINE_SOURCES[key]())}
    nodes = [n for m in manifests.values() for n in (m.get('body') or {}).get('nodes') or []]
    fc.load_all()
    specs = [s for n in nodes if node_kind(n) == 'function' and (s := fc.get(function_key(n)))]
    # Une fonction que le catalogue ne connaît pas n'a pas d'app : rien ne la restreint (la même
    # règle que `accessible`) — c'est le lancement qui la refusera, en la nommant.
    closed = {s.key for s in specs} - {s.key for s in fc.accessible_specs(user, specs)}
    app_ids = sorted({_node_app(n) for n in nodes if node_kind(n) == 'app' and n.get('app')})
    closed_apps = set(app_ids) - set(accessible_apps(user, app_ids))

    def opens(node):
        kind = node_kind(node)
        if kind == 'function':
            return function_key(node) not in closed
        return kind != 'app' or _node_app(node) not in closed_apps
    return {key: m for key, m in manifests.items()
            if all(opens(n) for n in (m.get('body') or {}).get('nodes') or [])}


@login_required
def api_declared_pipelines(request):
    """GET : les pipelines déclarés par les apps (clé, nom, monde, nombre de nœuds)."""
    from wama.common.manifests.builtin.pipeline import registered_pipeline_keys
    out = []
    for key, m in _declared_pipelines(request.user, registered_pipeline_keys()).items():
        if m:
            out.append({'key': key, 'name': m.get('name') or key, 'world': m.get('world'),
                        'nodes': len((m.get('body') or {}).get('nodes') or [])})
    return JsonResponse({'pipelines': out})


@login_required
def api_declared_pipeline_detail(request, key):
    """GET : le graphe CANVAS d'un pipeline déclaré (disposition automatique s'il n'en a pas)."""
    from wama.common.manifests.builtin.pipeline import body_to_graph
    m = _declared_pipelines(request.user, [key]).get(key)
    if not m:
        return JsonResponse({'error': 'Pipeline déclaré introuvable'}, status=404)
    return JsonResponse({'key': key, 'name': m.get('name') or key, 'declared': True,
                         'description': m.get('description', ''),
                         'graph': body_to_graph(m.get('body') or {})})


@login_required
def api_node_context(request):
    """POST `{graph, node}` : ce que REÇOIT le nœud — la nature de ce qui lui est branché, le texte
    d'une saisie, les valeurs que porte l'élément d'une étape (`services/graph_flow.node_context`,
    ROUTE §10.6 3.3bis règle 5 — 2026-10-18). L'inspecteur les pose SOUS les réglages du nœud :
    conditions d'affichage, listes d'options et champs fournis par un lien s'en déduisent, comme
    sur une card. Rien n'est enregistré."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requis'}, status=405)
    from .services.graph_flow import node_context
    data = _json_body(request)
    return JsonResponse(node_context(data.get('graph') or {}, data.get('node'), request.user))


#: Les ids de la card d'entrée rendue dans la modale du Studio — une seule à la fois sur la page.
ENTRY_CARD_IDS = {
    'card_id': 'studioEntryCard', 'drop_zone_id': 'studioEntryDrop',
    'file_input_id': 'studioEntryFiles', 'folder_input_id': 'studioEntryFolder',
    'url_input_id': 'studioEntryUrl', 'reference_input_id': 'studioEntryRef',
    'prompt_input_id': 'studioEntryPrompt', 'batch_bid': 'studioEntryLot',
    'match_status_id': 'studioEntryMatch',
}
#: L'élément qui porte ces ids dans le fragment servi — le seul nom que la modale connaît.
ENTRY_CARD_IDS_ELEMENT = 'studioEntryIds'


def _node_app(node) -> str:
    """L'app d'un nœud d'APP (`enhancer.audio` → `enhancer` : un nœud par domaine, étape ⑦) ; la
    clé telle quelle pour tout autre nœud (un intégré n'a pas de domaine)."""
    from wama.common.manifests.builtin.pipeline import node_kind
    from .services.generic_runner import node_app
    key = node.get('app') or ''
    return node_app(key) if node_kind(node) == 'app' else key


def _offered_app(request, app, pipeline=None):
    """Le nœud d'app que la palette du compte offre (la règle du lancement,
    `palette.palette_nodes`) et qui crée une card — une app, ou l'un de ses domaines
    (`<app>.<domaine>`) —, ou None. `pipeline` : le pipeline ouvert, dont le partage prête ses nœuds."""
    from .services.palette import palette_nodes
    node = palette_nodes(request.user).get(app or '')
    if node is None and str(pipeline or '').isdecimal():
        from .services.user_pipelines import lent_nodes, visible_pipelines
        row = visible_pipelines(request.user).filter(pk=int(pipeline)).first()
        node = lent_nodes(request.user, row)['nodes'].get(app or '') if row is not None else None
    return app if node is not None and node.get('kind') is None else None


@login_required
def api_entry_card(request):
    """GET `?app=<app>` : la CARD D'ENTRÉE v4 de l'app, rendue pour la modale d'une card d'entrée
    du Studio (décision de Fabien, 2026-10-20 — `STUDIO_VISION §Entrées du Studio`) : ses onglets
    de port, leurs modalités, son fichier de lot — le gabarit des dix apps, sans rien de propre au
    Studio. `compose_only` : elle désigne et retient sans rien créer (le lot se déplie au
    lancement)."""
    from django.http import HttpResponse
    from django.template.loader import render_to_string
    from django.urls import NoReverseMatch, reverse
    key = _offered_app(request, request.GET.get('app'), request.GET.get('pipeline'))
    if key is None:
        return JsonResponse({'error': 'App inconnue ou non accessible'}, status=404)
    # Le nœud d'un DOMAINE montre la card de ce domaine (`card_domain`, ses ports restreints, la
    # famille de routes qu'il déclare) — la card de sa page, pas celle du premier domaine.
    from wama.common.templatetags.wama_actions import domain_route_prefix
    from .services.generic_runner import node_app, node_domain
    app, domain = node_app(key), node_domain(key)
    try:
        template_url = reverse(f'{app}:{domain_route_prefix(app, domain)}batch_template')
    except NoReverseMatch:
        template_url = ''
    from django.utils.html import json_script
    from wama.common.app_registry import node_ports
    from wama.common.utils.input_match import card_match
    html = render_to_string('common/_new_item_card_v4.html', {
        **ENTRY_CARD_IDS, 'app_id': app, 'card_domain': domain or '', 'compose_only': True,
        'prompt_rows': 3,
        'url_hint': 'téléchargée au lancement — un fichier joint prime',
        'batch_template_url': template_url,
    }, request=request)
    # Les ids de la card, joints au fragment : la modale les LIT ici au lieu de les recopier. Avec
    # eux, l'appariement entrée ↔ modèle de la card (`input_match.card_match`, 2026-10-21) : le
    # select de modèle du volet et les ports qu'il juge, lus du schéma et du catalogue.
    match = card_match(app, (node_ports(key) or {}).get('inputs') or [], domain=domain)
    return HttpResponse(html + json_script({**ENTRY_CARD_IDS, 'match': match},
                                           ENTRY_CARD_IDS_ELEMENT))


@login_required
def api_entry_lot(request):
    """POST `{app, lot}` : ce qu'un fichier de lot DÉSIGNÉ donnera à l'app — `{count, warnings}`,
    ou `{error}` — lu par la règle du lancement (`entries.lot_lines`, `entries.element_settings`) :
    la modale dit tout de suite combien d'éléments le pipeline jouera et ce qui sera laissé de
    côté, ou pourquoi le fichier est refusé."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requis'}, status=405)
    from wama.common.app_registry import node_ports
    from .services.entries import element_settings, lot_lines
    from .services.node_params import node_schema
    data = _json_body(request)
    app = _offered_app(request, data.get('app'), data.get('pipeline'))
    if app is None:
        return JsonResponse({'error': 'App inconnue ou non accessible'}, status=404)
    ports = (node_ports(app) or {}).get('inputs') or []
    try:
        lines = lot_lines(request.user, data.get('lot') or '', ports, 'Fichier de lot')
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    params, warnings = (node_schema(app) or {}).get('params') or [], []
    kept = sum(element_settings(params, index, given, warnings) is not None
               for index, (_ports, given, _output) in enumerate(lines, start=1))
    if lines and not kept:                   # la règle du lancement : aucune ligne qui tienne, refusé
        from wama.common.utils.batch_parsers import NoLineRetained
        return JsonResponse({'error': str(NoLineRetained(warnings))}, status=400)
    return JsonResponse({'count': kept, 'warnings': warnings})


# Deux LECTURES envoyées en POST (le graphe ne tient pas dans une adresse) : qui n'ouvre du Studio qu'un pipeline
# partagé les garde (`AppAccessMiddleware`).
api_node_context.only_reads = api_entry_lot.only_reads = True


@login_required
def api_run(request, pk=None):
    """POST : lance l'exécution du graphe (Celery). Validation + dispatch = brique PARTAGÉE
    `services.launch.launch_graph` (même contrat que l'outil assistant `run_studio_pipeline`). `pk` : le pipeline
    enregistré qu'on a ouvert — reçu en modification, c'est SA version qui tourne, et la réponse la nomme."""
    if request.method != 'POST':
        return JsonResponse({'error': 'POST requis'}, status=405)
    from .services.launch import launch_graph
    data = _json_body(request)
    warnings = []
    run, err = launch_graph(request.user, data.get('graph') or {},
                            pipeline_id=pk or data.get('pipeline_id') or None, warnings=warnings)
    if err:
        return JsonResponse({'error': err}, status=400)
    pipe = run.pipeline
    return JsonResponse({'run_id': run.pk, 'warnings': warnings,
                         **({'pipeline': {'id': pipe.pk, 'name': pipe.name}} if pipe is not None else {})})


@login_required
def api_run_status(request, pk):
    """GET : état d'un run (statuts par nœud pour colorer le canvas) — le sien, ou celui d'un pipeline partagé
    (`user_pipelines.readable_run`) ; reçu en lecture, ses résultats seuls."""
    from .services.user_pipelines import may_open, readable_run, run_outcome, states_for
    run = readable_run(request.user, pk)
    if run is None:
        return JsonResponse({'error': 'Run introuvable'}, status=404)
    if run.user_id != request.user.pk and not may_open(request.user, run.pipeline):
        results, missing = run_outcome(run, request.user)
        return JsonResponse({'id': run.pk, 'status': run.status, 'processing_display': run.processing_display,
                             'results': {'count': len(results), 'missing': missing}})
    payload = {
        'id': run.pk,
        'status': run.status,
        'node_states': states_for(run, request.user),
        'error': run.error_message,
        'processing_display': run.processing_display,
    }
    # Un run de LOT (2026-10-20) : chaque nœud résume ses N éléments, et le lot dit où il en est.
    from .services.entries import lot_progress
    lot = lot_progress(run)
    if lot is not None:
        payload.update(lot)
    # Un nœud PIPELINE déployé au lancement (ROUTE §10.6 3.1) : le canvas montre le nœud REPLIÉ,
    # son état déduit de ses nœuds internes par la règle des cards (`folded_states`).
    from .services.pipeline_nodes import folded_states
    payload['node_states'] = {**(payload['node_states'] or {}),
                              **folded_states(run.graph, payload['node_states'], run.status)}
    from wama.common.models import JOB_STATUS_TERMINAL
    if run.status in JOB_STATUS_TERMINAL:
        # Ce que le ⬇ du run servira (`services/run_results.py`) — lu une fois le run terminé.
        results, missing = run_outcome(run, request.user)
        payload['results'] = {'count': len(results), 'missing': missing}
    return JsonResponse(payload)


@login_required
def api_run_download(request, pk):
    """GET : ⬇ les résultats d'un run en ZIP — le bout de chaque branche, chaque card écrite par
    l'écrivain du « ⬇ Télécharger tout » de la file (`services/run_results.run_archive`).
    `?format=` choisit le rendu d'une app late-binding, comme dans la file."""
    import datetime

    from django.http import FileResponse
    from .services.run_results import run_archive
    from .services.user_pipelines import readable_run, run_outcome
    if request.method != 'GET':
        from django.http import HttpResponseNotAllowed
        return HttpResponseNotAllowed(['GET'])
    run = readable_run(request.user, pk)
    if run is None:
        return JsonResponse({'error': 'Run introuvable'}, status=404)
    archive, missing = run_archive(run_outcome(run, request.user), request)
    if not archive.entries:
        return JsonResponse({'error': 'Aucun résultat à télécharger', 'missing': missing},
                            status=404)
    name = '_'.join(['studio', f'run{run.pk}', str(datetime.date.today())]) + '.zip'
    return FileResponse(archive.zip(), as_attachment=True, filename=name)


def _aimed_by_number() -> None:
    """Ce que désigne le numéro de chaque adresse, pour la garde d'un élément REÇU (`AppAccessMiddleware`) ; retirer sa version
    d'un pipeline ne se sert pas du Studio."""
    from .models import StudioPipeline, StudioRun
    api_pipeline_detail.element_model = api_run.element_model = StudioPipeline
    api_run_status.element_model = api_run_download.element_model = StudioRun
    api_pipeline_detail.needs_only_read = ('DELETE',)


_aimed_by_number()
