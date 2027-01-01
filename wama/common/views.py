"""
WAMA Common - Views

Common views for system utilities.
"""

from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.http import JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.views.generic import RedirectView

from .services.system_monitor import SystemMonitor
from .utils.console_utils import get_console_lines
from .utils.volet import volet

_STATS_CACHE_KEY = 'wama_footer_stats'
_STATS_CACHE_TTL = 8  # secondes — subprocess wmic/nvidia-smi trop lents pour appel à chaque requête


@require_GET
def api_voices(request):
    """
    Options de voix COMMUNES (optgroups) pour l'utilisateur courant — source unique consommée par
    WamaParams (options_source='voices'). Centralise les voix (cf. common/utils/voice_options.py).
    """
    from wama.common.utils.voice_options import get_voice_groups
    from wama.accounts.views import get_or_create_anonymous_user
    from wama.common.utils.param_schema import sole_payload
    user = request.user if request.user.is_authenticated else get_or_create_anonymous_user()
    groups = get_voice_groups(user)
    # Une seule voix pour ce compte : la phrase au lieu du menu (`ROUTE §10.6` 5.5).
    return JsonResponse({'groups': groups, 'sole': sole_payload(groups)})


@require_GET
def api_styles(request):
    """GET : les styles qu'on peut donner à une consigne (source `styles` de WamaParams) — « Aucun »,
    ceux de WAMA, ceux du compte (`prompt_skills.style_groups`)."""
    from wama.common.utils.param_schema import sole_payload
    from wama.common.utils.prompt_skills import style_groups
    groups = style_groups(request.user)
    return JsonResponse({'groups': groups, 'sole': sole_payload(groups)})


@require_GET
def api_intent_effect(request, source):
    """Ce qu'écrit la position d'un curseur de source `source` (`Param.effect_source`) —
    `{effect}`, lu par la note sous le curseur (`WamaParams`). `position` : la position ; les autres
    paramètres sont les PORTEURS de l'élément (sa nature). La déclinaison est celle de l'app qui
    possède la source (`effect_sources`, 2026-11-26) ; une source inconnue rend `{}`."""
    from wama.common.utils.effect_sources import source_effect
    carriers = {k: v for k, v in request.GET.items() if k != 'position'}
    return JsonResponse({'effect': source_effect(source, carriers, request.GET.get('position'))})


@require_GET
def api_model_sizes(request):
    """Les TAILLES d'image que propose le modèle choisi — lues par la liaison `cap_from` de mode
    `sizes` (`WamaParams`, 2026-11-29), qui en remplit le choix de taille d'un couple de réglages
    largeur × hauteur, sur toute surface. `model` : la valeur du select de modèle (clé du
    catalogue ; un identifiant nu se lit dans l'espace de `app`) ; `ref=LxH` : l'image d'entrée qui
    guide l'élément, dont la taille vient en tête. Règle : `model_capabilities.recommended_sizes`,
    sur les capacités du catalogue ; « auto » ou un modèle inconnu → les bornes par défaut."""
    from wama.common.utils.model_capabilities import (catalog_capabilities, recommended_sizes,
                                                      size_config)
    from wama.common.utils.model_keys import resolve_catalog_key
    # LA lecture des capacités d'une clé (`catalog_capabilities`) — « auto » n'est la clé d'aucune
    # ligne : `{}`, les bornes par défaut.
    caps = catalog_capabilities(
        resolve_catalog_key(request.GET.get('model') or '', request.GET.get('app') or ''))
    ref_w, _, ref_h = (request.GET.get('ref') or '').partition('x')
    reference = (int(ref_w), int(ref_h)) if ref_w.isdigit() and ref_h.isdigit() else None
    return JsonResponse({'config': size_config(caps),
                         'sizes': recommended_sizes(caps, reference)})


@require_POST
def api_enrich_prompt(request):
    """Enrichissement de prompt À LA DEMANDE (bouton ✨ des apps, éditeur de nœud du studio) —
    endpoint GÉNÉRIQUE : {prompt, app, domain} → skill d'app ([[prompt_skills]]) + LLM local.
    `domain` explicite car avant exécution il n'y a pas d'instance (pas de domain_field) ;
    l'appelant (app ou nœud studio) connaît son app/mode par construction. Émission dans la
    langue de l'utilisateur (il doit pouvoir relire/éditer) — la traduction reste l'affaire de
    la pipeline au lancement de la tâche."""
    import json
    from .services.protection_context import scope
    from .utils.app_metadata import enrich_prompt_value, prompt_item

    # Un appel de LLM se paie (carte, ou clé d'instance) : jamais pour un visiteur sans compte.
    # La route est sous `/common/`, hors de toute garde d'app (audit de sécurité du 2026-11-06).
    if not request.user.is_authenticated:
        return JsonResponse({'error': "Connectez-vous pour enrichir un prompt.",
                             'login_required': True}, status=401)

    try:
        body = json.loads(request.body)
        prompt = (body.get('prompt') or '').strip()
        app = (body.get('app') or '').strip() or None
        # `mode` accepté en alias (vocabulaire des switch de mode côté apps)
        domain = (body.get('domain') or body.get('mode') or '').strip() or None
        # Mots-clés cliqués par l'utilisateur ([[wama-prompt-chips]]) : ce sont des termes
        # CHOISIS, pas de la prose — ils partent en glossaire pour être préservés VERBATIM par
        # l'enrichissement. Sans ça le LLM les reformule/absorbe et le chip s'éteint tout seul.
        keywords = [str(k).strip() for k in (body.get('keywords') or []) if str(k).strip()]
        target_model = (body.get('target_model') or '').strip()
        field = (body.get('field') or '').strip() or 'prompt'
    except Exception:
        return JsonResponse({'error': 'Invalid JSON'}, status=400)

    if not prompt:
        return JsonResponse({'error': 'Prompt vide'}, status=400)
    if len(prompt) > 2000:
        return JsonResponse({'error': 'Prompt trop long (max 2000 caractères)'}, status=400)

    # CONTRAT du modèle visé (2026-10-04) : `enrich_on_demand` savait le recevoir, la vue ne le
    # passait jamais — l'enrichi à la demande ignorait la forme qu'attend le modèle choisi (celle
    # de YuE2 : style + paroles balisées). Un « auto » ne désigne aucun modèle : pas de contrat.
    contract = None
    if target_model and not target_model.startswith('auto'):
        from wama.model_manager.models import AIModel
        contract = (AIModel.objects.filter(model_key=target_model)
                    .values_list('prompt_contract', flat=True).first()) or None

    # L'ÉLÉMENT, quand le ✨ est celui d'une card (2027-01-01) : l'image dont part sa vidéo est lue.
    item = prompt_item(app, field, body.get('item'), request.user)
    lang = (getattr(getattr(request.user, 'profile', None), 'preferred_language', None) or 'en')
    try:
        # Par la DÉCLARATION de la cible (2026-10-04) : des paroles balisées restent hors du LLM.
        with scope(item):
            enhanced = enrich_prompt_value(app, field, prompt, instance=item, domain=domain,
                                           language=lang, glossary=keywords or None, contract=contract,
                                           user=request.user)
        return JsonResponse({'original': prompt, 'enhanced': enhanced,
                             'keywords': keywords})
    except RuntimeError as e:
        return JsonResponse({'error': str(e)})


@require_POST
def api_write_lyrics(request):
    """« ✍️ Écrire les paroles » sous un champ qui le DÉCLARE (`Param.write_from`, 2026-11-08,
    décision de Fabien) : {app, target, description, duration, model, llm} → {lyrics}. La MÊME fonction
    que l'étape `write_lyrics` du pipeline (`app_metadata.write_lyrics_for`) : seule une cible de
    `PROMPT_TARGETS` qui déclare `lyrics` en reçoit ; la langue est celle que le modèle chante pour
    ce compte (`lyrics_language`). Le champ est rempli à l'écran — l'utilisateur relit, corrige,
    enregistre : rien n'est écrit en base ici."""
    import json
    from .utils.app_metadata import lyrics_language, write_lyrics_for

    if not request.user.is_authenticated:      # un appel de LLM ne se paie pas pour un visiteur
        return JsonResponse({'error': "Connectez-vous pour écrire des paroles.",
                             'login_required': True}, status=401)
    try:
        body = json.loads(request.body)
        app = str(body.get('app') or '').strip()
        target = str(body.get('target') or '').strip() or 'prompt'
        description = str(body.get('description') or '').strip()[:2000]
        model = str(body.get('model') or '').strip()
        llm = str(body.get('llm') or '').strip() or None     # le select de langage du volet
        duration = float(body.get('duration') or 0) or None
    except (ValueError, TypeError):
        return JsonResponse({'error': 'Requête illisible'}, status=400)
    lyrics = write_lyrics_for(app, target, description, language=lyrics_language(model, request.user),
                              user=request.user, duration=duration, llm=llm)
    if not lyrics:
        return JsonResponse({'error': "Paroles non écrites : LLM local indisponible, ou ce champ "
                                      "n'en reçoit pas."})
    return JsonResponse({'lyrics': lyrics})


@require_GET
def system_stats(request):
    """
    Return current system resource usage for footer display.

    Cached 8s in Redis — évite de lancer wmic/nvidia-smi subprocess à chaque poll JS.
    """
    stats = cache.get(_STATS_CACHE_KEY)
    if stats is None:
        stats = SystemMonitor.get_footer_stats()
        cache.set(_STATS_CACHE_KEY, stats, _STATS_CACHE_TTL)
    return JsonResponse(stats)


def _operations_admin(view):
    """Les vues de la page « Exploitation » : administrateurs seuls (`accounts.views.admin_required`)."""
    from wama.accounts.views import admin_required
    return admin_required(view)


@_operations_admin
def operations_page(request):
    """La page « EXPLOITATION » (2026-11-14, `ROADMAP §31.1`) : ce qui fait TOURNER WAMA et ce qui le
    CONTRÔLE, au même endroit — les processus à relancer (ils alourdissaient la page des modèles,
    qu'ils ne concernent pas), les opérations déclarées (`common/operations.py`), les derniers
    rapports nocturnes. La page n'exécute rien : une relance est un ordre déposé pour la
    surveillance, une opération une tâche de fond du serveur de développement."""
    from django.urls import reverse

    from .operations import NATURES, operations
    from .services.journal import TRIS
    from .services.nightly_tests import recent_reports
    from .services.process_supervision import overview
    state = overview(request.user, with_running=False)      # le volet suit déjà les processus
    return render(request, 'common/operations.html', {
        # La SUPERVISION (2026-12-02) : tout ce qui attend la décision de ce compte, lu au registre
        # déclaratif (`common/supervision.py`) — aucune nature n'est nommée ici. Et depuis le
        # 2026-12-10, l'état des lieux des process (`process_supervision.overview`, `ROUTE §10.8`) :
        # les échecs récents classés, les processus qui servent un code plus ancien que le dépôt.
        'waiting': state['decisions'],
        'failures': state['failures'],
        'stale_served': [row for row in state['served'] if row['stale']],
        'supervision_api': reverse('common:api_supervision_decide'),
        'operations': operations(),
        'reports': recent_reports(),
        # La barre commune des pages de gestion : la NATURE d'une tuile en facette (déclarée —
        # la liste des opérations lancées est vide au montage), les tris aux libellés du journal.
        'natures': NATURES,
        'facets': [{'cle': 'nature', 'label': 'Nature', 'tous': 'Toutes',
                    'options': {label: label for label in NATURES.values()}}],
        'sort_options': [('order:asc', 'Ordre de la page'), ('name:asc', TRIS['name']),
                         ('since:desc', TRIS['recent'])],
        'placeholder': 'Rechercher (opération, rapport…)', 'live_list': True,
        # Ce que la page REMPLIT : les processus en tête du volet, la fiche de la tuile choisie.
        'volet': volet(tete=True, medias=False, actions=False),
        'services_api': reverse('model_manager:api_services'),
        'services_control_api': reverse('model_manager:api_service_control'),
    })


@_operations_admin
@require_POST
def api_supervision_decide(request):
    """Tranche un élément de la section « Supervision » — POST `kind`, `id`, `accept` (1|0). Le
    registre fait le reste (`supervision.decide`) : il refuse ce que la lecture de ce compte ne
    porte pas comme décidable, et délègue au geste du domaine."""
    from . import supervision
    report = supervision.decide(request.user, request.POST.get('kind') or '',
                                request.POST.get('id') or '',
                                request.POST.get('accept') in ('1', 'true'))
    return JsonResponse(report, status=200 if report.get('done') else 400)


@login_required
@require_GET
def role_output_view(request, name):
    """Ce qu'une SORTIE DE RÔLE ferait si on l'appliquait, et ce qu'elle contient — le lien
    « Inspecter » de sa ligne de supervision (2026-12-03). Lecture seule : ce que sa commande
    écrirait (`ROLES[…]['explains']`), les avertissements de ses contrôles, son code ou son diff.
    Administrateurs et développeurs, et qui fait évoluer par un partage l'app concernée — comme la file elle-même."""
    import json

    from django.http import Http404

    from wama.accounts.permissions import is_admin_tier, is_developer
    from pathlib import Path

    from wama.common.services.backend_proposals import outputs_dir

    from .supervision_builtin import role_output_reading
    # Jamais un chemin hors d'outputs/ : le seul NOM du fichier (`Path(...).name`, la règle de
    # `backend_proposals._load` et de `app_sandbox.decide_glue`).
    path = outputs_dir() / Path(str(name)).name
    if path.suffix != '.json' or not path.is_file():
        raise Http404
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except ValueError:
        raise Http404
    if not isinstance(data, dict):
        raise Http404
    plan, command, shown_path = role_output_reading(data, path.name)
    if not (is_admin_tier(request.user) or is_developer(request.user)):
        from wama.accounts.app_access import can_develop
        if not (plan.get('app') and can_develop(request.user, plan['app'])):
            raise Http404
    checks = data.get('checks') or data.get('mechanical_checks') or {}
    return render(request, 'common/role_output.html', {
        'name': path.name, 'shown_path': shown_path,
        'role': data.get('role') or '', 'status': data.get('status') or '',
        'model': ' / '.join(filter(None, (data.get('provider'), data.get('model')))),
        'plan': plan, 'command': command,
        'errors': (checks.get('errors') if isinstance(checks, dict) else None) or [],
        'warnings': (checks.get('warnings') if isinstance(checks, dict) else None) or [],
        'body': data.get('code') or data.get('diff') or '',
        'asked': data.get('task') or '',
        'verification': data.get('verification') or {},
        'volet': volet(tete=True, medias=False, parametres=False, actions=False),
    })


@_operations_admin
@require_POST
def api_operations_run(request):
    """Lance une opération déclarée — relayée au serveur de développement (`dev_run_operation`),
    qui seul possède les tâches de fond ; le serveur web n'importe jamais ses outils."""
    from .services import mcp_client
    result = mcp_client.call_dev_tool(request.user, 'dev_run_operation', {
        'operation': request.POST.get('operation') or '',
        'argument': request.POST.get('argument') or ''})
    return JsonResponse(result, status=400 if result.get('error') else 200)


@login_required
@require_http_methods(['GET', 'POST'])
def api_sandbox_create(request):
    """Créer une app au BAC À SABLE (2026-12-28, le « + » de son niveau dans l'explorateur et de son menu) : GET, d'où
    elle peut naître (`sandbox.creation_choices`) ; POST `app` ou `manifest`, l'outil `dev_sandbox` au serveur de
    développement — la même tâche de fond que l'assistant. Réservé à qui développe, comme l'outil. POST `fork` : SA
    version d'une app partagée en modification, développeur ou non (`app_access.can_fork`, 2026-12-30)."""
    from wama.accounts.app_access import can_fork
    from wama.accounts.permissions import is_developer
    from .services import mcp_client
    if request.method == 'POST' and request.POST.get('fork'):
        if not can_fork(request.user, request.POST['fork']):
            return JsonResponse({'error': "Cette application n'est pas partagée avec vous en modification."}, status=403)
        result = mcp_client.call_dev_tool(request.user, 'dev_sandbox', {'action': 'fork', 'app': request.POST['fork']})
        return JsonResponse(result, status=400 if result.get('error') else 200)
    if not is_developer(request.user):
        return JsonResponse({'error': 'Réservé aux développeurs et aux administrateurs.'}, status=403)
    if request.method == 'GET':
        from .sandbox import creation_choices
        return JsonResponse(creation_choices())
    source = {key: request.POST[key] for key in ('app', 'manifest') if request.POST.get(key)}
    if len(source) != 1:
        return JsonResponse({'error': "Choisissez une application ou un manifeste."}, status=400)
    result = mcp_client.call_dev_tool(request.user, 'dev_sandbox', {'action': 'create', **source})
    return JsonResponse(result, status=400 if result.get('error') else 200)


@_operations_admin
@require_GET
def api_operations_jobs(request):
    """Les opérations lancées, la plus récente d'abord — ou UNE, avec la fin de son journal
    (`?job=<id>`). Lues au serveur de développement (`dev_list_jobs`, `dev_job_status`)."""
    from .services import mcp_client
    job = request.GET.get('job')
    if job:
        return JsonResponse(mcp_client.call_dev_tool(request.user, 'dev_job_status', {'job_id': job}))
    listing = mcp_client.call_dev_tool(request.user, 'dev_list_jobs', {'limit': 60})
    if listing.get('error'):
        return JsonResponse(listing, status=503)
    # Le préfixe est celui de `dev_inspect.OPERATION_TOOL` — écrit ici parce que ce processus
    # n'importe pas les outils de développement (`tests_operations` tient les deux d'accord).
    from .operations import job_row
    prefix = 'operation:'
    jobs = [job_row(j, prefix) for j in listing.get('jobs') or []
            if str(j.get('tool', '')).startswith(prefix)]
    return JsonResponse({'jobs': jobs[:15]})


@login_required
@require_POST
def api_page_domain(request):
    """Retient le domaine d'une app pour le compte (`navigation.remember_page_domain`) — le geste
    de « Envoyer vers », qui ouvre ensuite la page sur le domaine qui a reçu le fichier."""
    from .services.navigation import remember_page_domain
    done = remember_page_domain(request.user, request.POST.get('app') or '',
                                request.POST.get('domain') or '')
    return JsonResponse({'done': done}, status=200 if done else 400)


@login_required
def api_pages(request):
    """Ce que cherchent les deux menus de l'en-tête (`common/js/wama-nav-search.js`) : les pages que ce compte
    peut ouvrir, la liste que lit l'assistant, et leurs domaines (`navigation.searched_pages`)."""
    from .services.navigation import searched_pages
    return JsonResponse({'pages': searched_pages(request.user)})


def api_app_modes(request, app):
    """
    Schéma déclaratif domaines→modes d'une app (clé de voûte UX, consommé par WamaModes JS).
    Retourne {app, has_domain_tabs, domains:[…], input_types:{…}}.
    """
    from wama.common.utils import app_modes as M
    return JsonResponse({
        'app': app,
        'has_domain_tabs': M.has_domain_tabs(app),
        'domains': M.get_domains(app),
        'input_types': M.INPUT_TYPES,
    })


def modes_demo(request):
    """Page de prévisualisation isolée du générateur WamaModes (outil de dev)."""
    from .utils.volet import VOLET_AUCUN
    return render(request, 'common/modes_demo.html', {'volet': VOLET_AUCUN})   # rien à y montrer


@require_GET
def system_stats_full(request):
    """
    Return full system stats including debug info.
    Also includes WSL detection info and which data source was used.
    """
    from .services.system_monitor import IS_WSL
    data = SystemMonitor.get_all_stats()
    data['_meta'] = {
        'is_wsl': IS_WSL,
        'wmic': bool(SystemMonitor._find_win_exe(SystemMonitor._WMIC_PATHS)),
        'powershell': bool(SystemMonitor._find_win_exe(SystemMonitor._PS_PATHS)),
    }
    return JsonResponse(data)


@require_GET
def console_content(request):
    """
    Centralized console endpoint with role-based filtering.

    Query params:
        levels: comma-separated log levels (info,warning,error,debug)
        app: app name to filter, or 'all' (admin only)

    Role-based access control:
        user  → forced levels=['info'], app= requested (never 'all')
        dev   → any levels, app= requested (never 'all')
        admin → any levels, any app including 'all'
    """
    from wama.accounts.views import get_user_role, get_or_create_anonymous_user

    user = request.user if request.user.is_authenticated else get_or_create_anonymous_user()
    role = get_user_role(user)

    # Parse query params
    levels_raw = request.GET.get('levels', '')
    app = request.GET.get('app', '')

    # Parse levels
    if levels_raw:
        levels = [l.strip() for l in levels_raw.split(',') if l.strip()]
    else:
        levels = None  # all levels

    # Role-based enforcement
    if role == 'user' or role == 'anonymous':
        levels = ['info']
        if app == 'all':
            app = ''
    elif role == 'dev':
        if app == 'all':
            app = ''
    # admin: no restrictions

    lines = get_console_lines(
        user_id=user.id,
        levels=levels,
        app=app if app else None,
        limit=200,
        # La page d'un domaine ne montre que ses lignes (et celles de l'app entière).
        domain=request.GET.get('domain') or None,
    )

    return JsonResponse({
        'output': lines,
        'role': role,
    })


# ---------------------------------------------------------------------------
# App Registry
# ---------------------------------------------------------------------------

@require_POST
def registre_refresh(request, cle):
    """Actualise N'IMPORTE QUEL registre catalogué — endpoint UNIQUE.

    C'est le pendant serveur de `wama-catalog-refresh.js` : la page ne déclare que la CLÉ de son
    registre et hérite de tout le reste (permission, chronométrage, compte-rendu uniforme). Écrire
    un endpoint par catalogue était la dérive à arrêter — il y en avait déjà deux, avec des
    réponses de formes différentes.
    """
    from .registries import execution_of, get, launch
    try:
        registre = get(cle)
    except KeyError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=404)
    charge = launch(cle, user=request.user)
    if not charge.get('ok') and 'réservé' in (charge.get('error') or ''):
        return JsonResponse(charge, status=403)
    charge['registre'] = {'key': registre.key, 'label': registre.label,
                          'nature': registre.nature, 'execution': execution_of(registre)}
    # ⚠ Une actualisation MISE EN FILE est un succès de mise en file, pas un succès d'exécution :
    # elle rend 202, et le client interroge `registre_tache`. Rendre 200 laisserait croire que le
    # travail est fait — or il commence à peine.
    if charge.get('async') and charge.get('ok'):
        return JsonResponse(charge, status=202)
    return JsonResponse(charge, status=200 if charge.get('ok') else 500)


def registre_tache(request, task_id):
    """État d'une actualisation lancée en arrière-plan. Générique, comme le reste."""
    from .registries import task_state
    return JsonResponse(task_state(task_id))


def registres_etat(request):
    """État de tous les registres — ce qui s'actualise, comment, et par quel moyen.

    Sert la page de supervision et rend le mécanisme LISIBLE : sans cette vue, savoir quels
    catalogues se tiennent à jour tout seuls exigeait de lire `CELERY_BEAT_SCHEDULE`.
    """
    from .registries import overview
    return JsonResponse({'registres': overview()})


@require_POST
def conformity_refresh(request):
    """Re-mesure la grille de conformité (bouton « Re-mesurer » de /apps/).

    Même mécanique que `manage.py check_app_conformity` — brique commune
    measure_and_write_conformity (domicile unique). Staff uniquement : la mesure
    est peu coûteuse (~1 s, greps de code) mais écrit le rapport global.
    """
    from wama.accounts.permissions import is_admin_tier
    if not is_admin_tier(request.user):
        return JsonResponse({'error': 'Réservé au staff'}, status=403)
    from wama.common.app_registry import measure_and_write_conformity
    report = measure_and_write_conformity()
    return JsonResponse({
        'success': True,
        'generated_at': report['generated_at'],
        'scores': {a: d['pct'] for a, d in report['apps'].items()},
    })


#: La fenêtre de l'usage des outils montré sous la grille des apps (jours) : assez pour voir un
#: outil qui bute, assez court pour qu'un défaut corrigé en sorte.
TOOL_USAGE_DAYS = 30

#: Les boutons attendus de toute file, colonnes de la grille de conformité : le critère mesuré, son signe.
CONFORMITY_COLUMNS = (('settings_btn', '⚙ Params'), ('start_btn', '▶ Start'), ('download_btn', '⬇ DL'),
                      ('duplicate_btn', '⧉ Dup.'), ('delete_btn', '🗑 Del.'), ('start_all', '▶▶ All'),
                      ('clear_all', '✕ Clear'), ('download_all', '⬇⬇ DL All'), ('drag_drop', '⬆ Drop'), ('batch', '≡ Batch'))


def _app_tiles(groups) -> list:
    """Les tuiles de la page des applications, dans l'ordre du menu : les apps du catalogue et les surfaces déclarées hors
    de lui, sous une même forme — la page n'a qu'une grille. `state` : dans mon menu, masquée, fermée ; vide pour une
    page publique. `toggle` : la clé de sa bascule, vide quand masquer ne changerait rien (`nav_hide`) ou n'est pas permis."""
    out = []
    for group in groups:
        section = group['meta']['label']
        for app in group['apps']:
            spec, conf = app['spec'], app['conformity'] or {}
            measured = bool(conf) and (not conf.get('sandbox') or bool(conf.get('measured')))
            pct = conf.get('pct') or 0
            out.append({
                'id': app['name'], 'label': spec['label'], 'icon': spec.get('icon') or 'fas fa-cube', 'color': spec.get('color', ''),
                'description': spec.get('description', ''), 'url': app['url'], 'section': section,
                'state': 'fermees' if not app['autorisee'] else 'mes' if app['abonne'] else 'masquees',
                'toggle': app['name'] if app['autorisee'] else '',
                'extensions': app['extensions'], 'outputs': spec.get('output_types') or [],
                'features': [label for key, label in (('has_batch', 'un lot'), ('has_url_import', 'une adresse web'),
                                                      ('has_youtube', 'YouTube')) if spec.get(key)],
                'conformity': conf, 'measured': measured, 'sandbox': conf.get('sandbox'),
                'tone': 'green' if pct >= 80 else 'ochre' if pct >= 50 else 'red',
                'generated_from': spec.get('generated_from', ''),
                'access_request': app['access_request'], 'can_grant': app['can_grant'],
                'share_modes': app['share_modes'], 'shared': app['shared']})
        for link in group['links']:
            icon = link['icon'] if ' ' in link['icon'] else f"fas {link['icon']}"
            out.append({
                'id': link['app'], 'label': link['label'], 'icon': icon, 'color': link.get('color', ''),
                'description': link.get('description', ''), 'url': link['url'], 'section': section,
                'state': ('' if not link['gate'] else 'fermees' if not link['autorisee']
                          else 'masquees' if link['abonnable'] and not link['abonne'] else 'mes'),
                'toggle': link['gate'] if link['abonnable'] and link['autorisee'] else '', 'conformity': {}})
    return out


def apps_catalog_view(request):
    """Render the WAMA application catalog page."""
    from .app_registry import APP_CATALOG, extensions_by_nature, get_conformity_summary
    from .utils.detail_registry import props_icon_for
    conformity = get_conformity_summary()

    from django.urls import reverse, NoReverseMatch

    # ── ABONNEMENT (PROFILES_PERMISSIONS §8) : DROIT d'abord, PRÉFÉRENCE ensuite.
    # Le catalogue montre TOUT — c'est sa raison d'être : masquer ici priverait l'utilisateur du
    # seul endroit où retrouver ce qu'il a lui-même masqué (et, plus tard, où DEMANDER un accès
    # qu'il n'a pas). Chaque card porte donc son état, jamais son absence.
    from wama.accounts import app_access
    from wama.accounts.permissions import accessible, accessible_apps, is_developer
    from .services.sharing import SHARE_MODES
    from .services.subscriptions import masques as _masques, resume as _resume_abo
    apps_masquees = _masques(request.user, 'app')
    # Le BAC À SABLE (2026-11-02, décisions de Fabien) : un développeur y voit aussi les apps qu'il
    # n'a pas, avec « Demander l'accès » ; toute autre personne n'y voit que ce qui lui est ouvert — une app qu'on lui
    # partage, sa propre version (2026-12-30). L'auteur d'une app et les administrateurs la partagent.
    from .utils.volet import app_pages
    sandbox_owners = app_access.sandbox_owners()
    developer = is_developer(request.user)
    requestable = {r['app']: r for r in app_access.requestable_apps(request.user)}

    opened = set(accessible_apps(request.user, list(APP_CATALOG)))
    received = app_access.granted_apps(request.user)
    apps_list = []
    for name, spec in APP_CATALOG.items():
        autorisee = name in opened
        if name in sandbox_owners and not (developer or autorisee):
            continue
        try:
            url = reverse(spec['url_name']) if spec.get('url_name') else ''
        except NoReverseMatch:
            url = ''
        apps_list.append({
            'name':       name,
            'spec':       spec,
            # Ce que l'app prend, rangé par nature : la déclaration (`input_extensions`) lue par
            # `category_of_path`, l'icône de la nature (`props_icon_for`) — plus aucune liste au gabarit.
            'extensions': [dict(group, icon=props_icon_for(group['nature']))
                           for group in extensions_by_nature(name)],
            # None pour une jumelle bac à sable (estampillée, jamais notée) — le
            # template affiche alors le tampon sandbox à la place de la barre.
            'conformity': conformity.get(name),
            'url':        url,
            'autorisee':  autorisee,
            # `abonne` n'a de sens QUE si l'app est autorisée : sur une app fermée, la bascule
            # n'est pas « décochée », elle est absente — sinon elle laisserait croire qu'un clic
            # ouvre un droit (§8.1 : une préférence ne peut jamais élargir).
            'abonne':     autorisee and name not in apps_masquees,
            'access_request': requestable.get(name),
            'can_grant':  app_access.can_grant(request.user, name),
            'share_modes': ','.join(m['key'] for m in app_access.offered_modes(name)),
            # Ce qu'on lui en partage (mode, et sa version d'une app reçue en modification).
            'shared':     app_access.share_state(request.user, name) if name in received else None,
            # Ses PAGES, lues de ses déclarations (2026-11-15) : la file et ses domaines, ses
            # pages d'édition avec leur préréglage de touches — la fiche les montre.
            'pages':      app_pages(name),
            'convention_cells': [(spec.get('conventions') or {}).get(key) for key, _l in CONFORMITY_COLUMNS],
        })

    # ── Groupage par CATÉGORIE (APP_CATEGORIES, déclaratif + dérivable — décision 2026-07-05).
    # apps_list reste passé tel quel pour la table de conformité (ordre alphabétique).
    # Depuis le 2026-10-02 le groupage est celui de `get_app_groups` — par MONDE, puis par catégorie
    # dans un monde —, le même que le menu et l'accueil : cette vue le refaisait à la main.
    from .app_registry import get_app_groups
    by_name = {a['name']: a for a in apps_list}
    apps_grouped = []
    for group in get_app_groups():
        cid, meta = group['id'], group['meta']
        items = [by_name[n] for n, _spec in group['apps'] if n in by_name]
        links = []
        for link in group['links']:
            try:
                url = reverse(link['url_name'])
            except NoReverseMatch:
                continue  # surface pas encore installée → lien omis, pas d'erreur
            # Les surfaces TRANSVERSALES (studio, médiathèque, model_manager) et Lab se déclarent
            # hors catalogue (`register_surface`) — mais elles sont gardées par le MÊME
            # `accessible()` et doivent donc être masquables par le MÊME abonnement. La clé est
            # `gate` (= l'app_id) : c'est déjà celle du droit, en réutiliser une autre ferait
            # deux déclarations pour une seule chose. Sans `gate` → surface publique, ni gardée
            # ni masquable (et le template n'affiche alors ni bascule ni badge).
            #
            # ⚠ `nav_hide` : le lien n'est PAS dans le menu Applications (le model_manager a son
            # entrée dans la section Administration). Masquer une telle surface ne changerait
            # rien nulle part — donc pas de bascule : une bascule sans effet est exactement le
            # mécanisme muet que le dépôt traque. Le contrôle d'ACCÈS, lui, s'affiche quand même.
            gate = link.get('gate')
            autorisee = accessible(request.user, 'app', gate) if gate else True
            abonnable = bool(gate) and not link.get('nav_hide')
            links.append({**link, 'url': url, 'gate': gate,
                          'autorisee': autorisee,
                          'abonnable': abonnable,
                          'abonne': abonnable and autorisee and gate not in apps_masquees})
        if items or links:
            apps_grouped.append({'id': cid, 'meta': meta, 'apps': items, 'links': links})

    # Ce que l'API de l'assistant couvre des routes d'action, page par page (2026-11-16) — la
    # mesure de `tool_api.route_coverage`, montrée aux développeurs sous la grille.
    api_coverage = None
    if developer:
        from wama.tool_api import route_coverage, triad_coverage
        from .app_registry import app_identity
        api_coverage = route_coverage()
        # Les gestes COMMUNS (déposer, lancer, suivre) ne sont pas des routes `api/…` : sans leur
        # mesure à côté, une app à « 0 / 1 » se lisait comme une app sans outil (Fabien, 16/11).
        triads = triad_coverage()
        api_coverage['apps'] = {'total': len(triads),
                                'complete': sum(not missing for missing in triads.values())}
        for row in api_coverage['pages']:
            page = row['page'].rpartition(':')[2]
            row['label'] = (app_identity(page).get('label') if page else '') or row['page'] or 'WAMA'
            row['total'] = len(row['with_tool']) + len(row['without_tool'])
        # L'USAGE réel de ces outils, lu dans les fils (`tool_trace.usage`, `WAMA_HARNESS §9`
        # chantier 3) : la vue inverse — ce que l'assistant fait, et où il bute. Les comptes
        # seuls : un message d'erreur peut citer le fichier d'un autre compte, il reste au relevé
        # détaillé (`manage.py tool_usage`, opération « Outils de l'assistant »).
        from .services.tool_trace import FAMILIES, usage
        tool_usage = usage(days=TOOL_USAGE_DAYS)
        family_label = lambda key: (FAMILIES.get(key) or app_identity(key).get('label') or key)
        tool_usage['family_rows'] = sorted(
            ({'label': family_label(key), **total} for key, total in tool_usage['families'].items()),
            key=lambda row: -row['calls'])
        tool_usage['failing'] = [{**row, 'family_label': family_label(row['family'])}
                                 for row in tool_usage['tools'] if row['failures']]
        api_coverage['usage'] = tool_usage

    # Horodatage de la dernière MESURE (le plus récent des measured_at par app) —
    # affiché à côté du bouton « Re-mesurer » de la grille.
    measured_at = max(((a.get('conformity') or {}).get('measured_at') or ''
                       for a in apps_list), default='') or None
    if measured_at:
        measured_at = measured_at.replace('T', ' ')[:16]

    # Facette « catégorie » SANS options : en mode client la brique les dérive du DOM, et les
    # libellés y sont déjà lisibles (« Comprendre », « Créer »…). Rien à déclarer, donc rien qui
    # puisse diverger des catégories réellement présentes.
    facettes = [{'cle': 'categorie', 'label': 'Catégorie', 'tous': 'Toutes les catégories'}]

    # Facette d'ABONNEMENT — DÉCLARÉE (et non dérivée du DOM) : ses valeurs sont des clés
    # techniques derrière des libellés français, et surtout l'ordre compte (« mes applications »
    # d'abord, c'est la vue par défaut promise à l'utilisateur). Même motif que /licences/.
    facettes.append({'cle': 'abonnement', 'label': 'Abonnement', 'tous': 'Toutes',
                     'options': {'mes': 'Mes applications', 'masquees': 'Masquées',
                                 'fermees': 'Sans accès'}})

    # Périmètre de l'abonnement = TOUT ce qui est gardé ET autorisé ET a une surface sur cette
    # page — cards du catalogue *plus* liens transversaux/Lab. Avant le 27/08 ce périmètre était
    # les seules cards : le bandeau « N sur M » comptait donc autre chose que ce que le sélecteur
    # tout/rien touchait, et les 5 surfaces à extra_links n'étaient masquables par rien.
    autorisees = [a['name'] for a in apps_list if a['autorisee']]
    for groupe in apps_grouped:
        for link in groupe['links']:
            if link['abonnable'] and link['autorisee'] and link['gate'] not in autorisees:
                autorisees.append(link['gate'])

    # ── 2ᵉ grille : la FONCTIONNELLE (WAMA_VERIFICATION §2, décidée le 22/08, câblée le
    # 01/09). L'adoption ci-dessus dit « le code contient la brique » ; celle-ci dit « le
    # geste exécuté a produit l'effet » — dernier verdict de CHAQUE scénario nocturne,
    # jamais « le dernier run » (un run est souvent partiel). Les scénarios enregistrés
    # jamais exécutés y figurent : ne montrer que ce qui a tourné surestimerait la couverture.
    grille_droits = []
    try:
        # Le registre se remplit de lui-même à sa première lecture (`nightly_tests.add_registrar`).
        from .services.nightly_tests import functional_grid
        grille_fonctionnelle = functional_grid()
        # ── 3ᵉ grille : les DROITS (WAMA_VERIFICATION §3ter — branchée le 01/09). Orthogonale
        # aux deux autres, PAS un sous-cas : un geste peut marcher parfaitement pour quelqu'un
        # qui n'aurait pas dû l'atteindre. Les scénarios common.rights_* sont donc EXTRAITS de
        # la grille fonctionnelle (les compter deux fois brouillerait les deux lectures) et
        # rendus dans leur propre section, verdict et détail complets.
        commun = grille_fonctionnelle.get('common')
        if commun:
            grille_droits = [s for s in commun['scenarios'] if s['id'].startswith('common.rights')]
            for s in grille_droits:
                commun['scenarios'].remove(s)
                cle = 'never' if s['never_run'] else ('skip' if s['skipped']
                                                     else ('ok' if s['ok'] else 'ko'))
                commun[cle] -= 1
        # ── Le SUBSTRAT n'est pas une app (2026-09-19, remarque de Fabien). Le stage `suite`
        # a fait entrer 18 labels dans la grille, dont **10 hors du catalogue d'apps** :
        # `wama.common`, `wama_data`, `accounts`, `gateway`, `filemanager`, `model_manager`,
        # `studio`, `media_library` et les deux du Lab. Les afficher dans une table dont la
        # 1ʳᵉ colonne s'intitule « Application » ferait MENTIR la page — une grille par app
        # répond à « cette app est-elle conforme et fonctionne-t-elle ? », pas à « le dépôt
        # est-il sain ? ». Deux questions, deux tables ; même motif que l'extraction des
        # droits juste au-dessus. ⚠ Une page dédiée reste une DÉCISION différée (le critère
        # est écrit dans WAMA_VERIFICATION §2) : 18 lignes ne la remplissent pas encore.
        grille_substrat = {k: v for k, v in grille_fonctionnelle.items()
                           if k not in APP_CATALOG}
        for k in grille_substrat:
            grille_fonctionnelle.pop(k, None)
    except Exception:
        grille_fonctionnelle = {}   # la grille d'adoption reste servie même si celle-ci casse

    tiles = _app_tiles(apps_grouped)
    known = {a['name'] for a in apps_list}
    return render(request, 'common/apps.html',
                  {'apps_list': apps_list, 'apps_grouped': apps_grouped, 'tiles': tiles,
                   # Ce que le volet lit : la fiche de chaque app, et le peu qu'une surface hors catalogue déclare.
                   'tile_details': apps_list + [
                       {'name': t['id'], 'url': t['url'], 'pages': {}, 'spec': {'label': t['label'], 'description': t['description']}}
                       for t in tiles if t['id'] not in known],
                   'conformity_columns': CONFORMITY_COLUMNS,
                   'can_subscribe': request.user.is_authenticated and request.user.username != 'anonymous',
                   'sort_options': [('order:asc', 'Ordre du menu'), ('name:asc', 'Nom'),
                                    ('conformity:desc', 'Conformité (la plus haute)'),
                                    ('conformity:asc', 'Conformité (la plus basse)')],
                   'placeholder': 'Rechercher une application…',
                   'conformity_measured_at': measured_at, 'api_coverage': api_coverage,
                   'facets': facettes,
                   'grille_fonctionnelle': grille_fonctionnelle,
                   'grille_substrat': grille_substrat,
                   'grille_droits': grille_droits,
                   'abo': _resume_abo(request.user, 'app', autorisees),
                   'abo_ids': autorisees,
                   'app_share_modes': [{'key': m['key'], 'label': m['label'], 'may': app_access.MAY[m['key']]}
                                       for m in SHARE_MODES],
                   # Ce que la page REMPLIT : l'inspecteur de l'app et ses actions, pas de média.
                   'volet': volet(medias=False)})


@require_POST
@login_required
def api_subscription(request):
    """Bascule d'ABONNEMENT — la couche PRÉFÉRENCE (PROFILES_PERMISSIONS §8).

    `{kind, element_id, subscribed}` pour un élément, ou `{kind, all: true|false, ids: [...]}`
    pour le sélecteur tout/rien.

    ⚠ Cet endpoint ne peut RIEN OUVRIR : le service ne sait qu'écrire ou effacer un masquage, et
    aucune décision d'accès ne lit cette table. C'est ce qui autorise un simple `@login_required`
    là où un endpoint de DROITS exigerait la modération (§8.1). `@login_required` reste requis :
    sans utilisateur, il n'y a pas de préférence à écrire.
    """
    import json
    from .services.subscriptions import KINDS, definir, definir_lot, masques
    try:
        data = json.loads(request.body or '{}')
    except ValueError:
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    kind = data.get('kind') or ''
    if kind not in KINDS:
        return JsonResponse({'error': f'nature inconnue : {kind}'}, status=400)

    if 'all' in data:
        n = definir_lot(request.user, kind, data.get('ids') or [], bool(data['all']))
        return JsonResponse({'ok': True, 'kind': kind, 'changed': n,
                             'masques': sorted(masques(request.user, kind))})

    element_id = data.get('element_id') or ''
    if not element_id:
        return JsonResponse({'error': 'element_id manquant'}, status=400)
    etat = definir(request.user, kind, element_id, bool(data.get('subscribed')))
    return JsonResponse({'ok': True, 'kind': kind, 'element_id': element_id, 'subscribed': etat})


def registres_view(request):
    """
    Page des REGISTRES — la carte de ce qui se tient à jour, et comment.

    POURQUOI ELLE MANQUAIT. Le registre des registres a été construit pour que chaque page
    catalogue HÉRITE de son bouton d'actualisation ; l'endpoint `api/registres/` existait
    déjà et son docstring annonçait « sert la page de supervision » — mais aucune page ne le
    rendait. Résultat : savoir quels catalogues se rafraîchissent seuls exigeait de lire
    `CELERY_BEAT_SCHEDULE`, et le mécanisme restait invisible à qui ne lit pas le code.

    Elle DÉRIVE entièrement de `registries.overview()` : aucune donnée propre, donc aucune
    divergence possible avec le registre. Ajouter un registre l'y fait apparaître seul.

    ⚠ La NATURE est ce que la page montre en premier, parce que c'est elle qui dit si un
    bouton a du sens : un « Actualiser » sur un catalogue DÉRIVÉ (recalculé à chaque
    requête) serait un mensonge — il ne ferait rien et laisserait croire que le reste est
    périmé. Les dérivés affichent donc « toujours à jour », pas un bouton inerte.
    """
    from .registries import overview

    # `with_coverage` : la page dit AUSSI ce qui est eprouve. La couverture est MESUREE
    # (lecture des fichiers de test), jamais declaree -- un champ a tenir a jour aurait menti.
    registres = overview(with_coverage=True)

    # Facettes DÉCLARÉES (et non dérivées du DOM) : les valeurs brutes sont des clés
    # techniques (`scan`, `derive`…) alors que la page affiche des libellés français —
    # déclarer prime sur dériver dès que le libellé compte (même motif que /licences/).
    from .registries import NATURES
    facettes = [{
        'cle': 'nature', 'label': 'Nature', 'tous': 'Toutes les natures',
        'options': dict(NATURES),
    }]

    return render(request, 'common/registres.html', {
        'registres': registres,
        'total_entrees': sum(r['total'] for r in registres),
        'nb_actualisables': sum(1 for r in registres if r['refreshable']),
        'nb_periodiques': sum(1 for r in registres if r['periodic']),
        'facets': facettes, 'overview_scene': True, 'placeholder': 'Rechercher (nom, source, description…)',
        'peut_actualiser': request.user.is_authenticated,
        # Page de SUPERVISION : tout y est dans le corps (cf. WAMA_VOLETS §2 — elle figurait
        # parmi les 17 pages héritant de 3 cadres vides).
        'volet': volet(medias=False, actions=False),
    })


def licenses_catalog_view(request):
    """
    Catalogue des LICENCES — vue transversale, sans registre propre.

    Agrège `AIModel`, `Library`, `UserAsset`/`SystemAsset` et recoupe la composition déclarée
    par les `requires` des manifestes d'app. Rien n'est stocké ici : une page qui DÉRIVE ne peut
    pas diverger de ses sources, un cinquième registre l'aurait fait tôt ou tard.

    Les médias utilisateur sont filtrés sur le périmètre visible du demandeur — une page d'audit
    n'a pas à révéler la médiathèque des autres.
    """
    from .services.license_audit import FAMILLES, REGISTRES, synthese
    from .services.registry_pages import entries_context

    audit = synthese(request.user if request.user.is_authenticated else None)

    def badge(q, text=''):
        return (text or q['id'] or 'inconnue', f"li-r{q['rang']}", q['explication'])
    # Quatre lectures des mêmes éléments, chacune une NATURE de tuile (étape ③, 2026-12-30) : la page les donnait
    # en quatre sections, dont une seule se filtrait.
    LICENCE, APP, DEPENDENCY, ELEMENT = 'Licence', 'Application', 'Dépendance à examiner', 'Élément'
    rows = [{'id': f"licence:{e['id']}", 'name': e['id'], 'badges': [badge(e['q'], e['q']['famille'])],
             'text': e['q']['explication'],
             'lines': [('Éléments', [(REGISTRES.get(r, r), str(n)) for r, n in e['registres'].items()])],
             'meta': f"{e['n']} élément(s)" + (' · attribution requise' if e['q']['attribution'] else ''),
             'facets': {'nature': LICENCE, 'famille': e['q']['famille'],
                        'registre': [REGISTRES.get(r, r) for r in e['registres']]},
             'sorts': {'order': 0, 'rank': e['q']['rang']}} for e in audit['repartition']]
    rows += [{'id': f"app:{a['app']}", 'name': a['app'],
              'badges': [badge(a['pire'], a['pire']['famille'])] if a['pire'] else [('aucun composant', 'grey')],
              'text': 'Les licences que traverse un résultat de cette app.',
              'lines': [('Traversées', [(e['id'], f"×{e['n']}", f"li-r{e['q']['rang']}") for e in a['licences']])],
              'meta': f"{a['requires']} requis" + (f" · {a['hors_registre']} hors registre" if a['hors_registre'] else ''),
              'facets': {'nature': APP, 'famille': a['pire']['famille'] if a['pire'] else '', 'registre': ''},
              'sorts': {'order': 1, 'rank': a['pire']['rang'] if a['pire'] else -1}} for a in audit['apps']]
    rows += [{'id': f"dependency:{e['nom']}", 'name': e['nom'], 'code': e['version'], 'badges': [badge(e['q'], e['q']['famille'])],
              'text': 'Installée avec une librairie, sans ligne au registre.',
              'lines': [('Licence lue', [e['licence'] or '—']),
                        ('Tirée par', e['pulled_by'] or ['aucune librairie du registre'])],
              'facets': {'nature': DEPENDENCY, 'famille': e['q']['famille'], 'registre': ''},
              'sorts': {'order': 2, 'rank': e['q']['rang']}} for e in audit['transitives']['exceptions']]
    rows += [{'id': f"{l['registre']}:{l['nom']}", 'name': l['nom'], 'badges': [badge(l['q'])], 'text': l['detail'] or '',
              'lines': [('Auteur', [l['auteur']] if l['auteur'] else [])],
              'notes': [("Auteur à renseigner : cette licence impose de le citer.", 'warn')]
              if l['q']['attribution'] and l['q']['id'] and not l['auteur'] else [],
              'meta': REGISTRES.get(l['registre'], l['registre']),
              'link': (l['url'], 'Page de la source', 'fas fa-arrow-up-right-from-square', True) if l['url'] else None,
              'facets': {'nature': ELEMENT, 'famille': l['q']['famille'],
                         'registre': REGISTRES.get(l['registre'], l['registre'])},
              'sorts': {'order': 3, 'rank': l['q']['rang']}} for l in audit['lignes']]
    return render(request, 'common/licenses.html', {
        **entries_context(rows, shown=200, placeholder='Rechercher (nom, licence, auteur, app…)', facets=(
            ('nature', 'Nature', 'Tout', (ELEMENT, LICENCE, APP, DEPENDENCY)),
            ('famille', 'Famille', 'Toutes les familles', [name for name, _why in FAMILLES.values()]),
            ('registre', 'Registre', 'Tous les registres', list(REGISTRES.values()))),
            sorts=(('order:asc', "Vue d'ensemble d'abord"), ('rank:desc', 'La plus contraignante'), ('name:asc', 'Nom'))),
        'audit': audit, 'volet': volet(medias=False, actions=False)})


def media_formats_view(request):
    """
    Page du registre `media_formats` — tout ce que WAMA sait reconnaître, par nature.

    POURQUOI ELLE EXISTE (demande de Fabien, 2026-09-17). La carte des registres affichait
    « Formats d'entrée » et « Formats de sortie » pour le monde Data et RIEN pour les médias :
    on pouvait en conclure que le monde Médias ne gouverne pas ses formats. C'est faux — le
    vocabulaire est déclaré, à domicile unique et gardé mécaniquement — mais il n'était
    consultable nulle part.

    ⚠ Pas de colonne entrée/sortie : un fichier a la MÊME nature des deux côtés. Ce que le
    converter sait ÉCRIRE est montré comme une facette de la nature, pas comme un second
    vocabulaire.

    La page DÉRIVE du code à chaque affichage (natures + extensions lues à l'appel, donc les
    extensions poussées par un monde au démarrage y sont) : elle ne peut pas être périmée, et
    n'a donc pas de bouton d'actualisation — `refresh_button` le décide seul de la nature.
    """
    from .app_registry import (CONVERTER_OUTPUT_FORMATS, MEDIA_CATEGORIES, MEDIA_CATEGORY_LABELS,
                               media_extensions)
    from .services.registry_pages import entries_context

    by_nature, rows = media_extensions(), []
    for nature in MEDIA_CATEGORIES:
        extensions, outputs = by_nature.get(nature, []), sorted(CONVERTER_OUTPUT_FORMATS.get(nature, []))
        rows.append({
            'id': nature, 'name': MEDIA_CATEGORY_LABELS.get(nature, nature), 'code': nature,
            'badges': [(str(len(extensions)), 'accent')],
            'lines': [('Extensions', [f'.{e}' for e in extensions]),
                      ('Le converter sait écrire', [(o, '', 'blue') for o in outputs])],
            'notes': ([] if extensions else [("Aucune extension rattachée : la nature existe, rien ne l'outille encore.", 'quiet')])
            + ([] if outputs else [('Aucune conversion de sortie déclarée pour cette nature.', 'quiet')]),
            'facets': {'conversion': 'Le converter en produit' if outputs else 'Sans conversion'},
            'sorts': {'extensions': len(extensions)}})
    return render(request, 'common/media_formats.html', {
        **entries_context(rows, facets=(('conversion', 'Conversion', 'Toutes les natures'),), shown=200,
                          sorts=(('extensions:desc', "Le plus d'extensions"),),
                          placeholder='Rechercher (extension, nature…)'),
        'total_extensions': sum(len(by_nature.get(n, [])) for n in MEDIA_CATEGORIES),
        'without_output': sum(1 for n in MEDIA_CATEGORIES if not CONVERTER_OUTPUT_FORMATS.get(n)),
        'volet': volet(medias=False, actions=False),
    })


def input_ports_view(request):
    """
    Page du registre `input_ports` — ce qu'une card peut RECEVOIR (2026-12-02, décision de Fabien).

    Le vocabulaire des entrées (`app_modes.INPUT_TYPES`) n'était consultable nulle part : la carte
    des registres montrait les formats médias et les entrées du monde Data, pas les ports des
    cards. Chaque jeton est un RÔLE (ce que le fichier fait : travail, référence, consigne) × une
    NATURE (ce qu'il est) — la nature seule ne dit pas le port : un audio est le fichier à traiter
    ou une voix à imiter.

    Tout DÉRIVE à l'affichage : les jetons du vocabulaire, les apps dont la CARD les offre
    (`app_registry.studio_node_ports`, l'accesseur des ports d'une card : l'union des entrées de
    ses modèles, plus celles qu'une capacité d'app ouvre), les apps dont un PROCESS les reçoit
    (le catalogue de fonctions : `work_video`, `work_document`… ne sont les ports d'aucune card)
    et le nombre de modèles du catalogue qui les déclarent. Rien ne s'ajoute ici : un jeton neuf
    se déclare dans le code.
    """
    from wama.common.catalog import function_catalog
    from wama.common.catalog.function_catalog import INPUT_GROUPS

    from .app_registry import (APP_CATALOG, MEDIA_CATEGORY_LABELS, RESULT_CAPABILITY_TOKENS,
                               app_identity, studio_node_ports)
    from .sandbox import non_sandbox_apps
    from .utils.app_modes import INPUT_TYPES

    apps = non_sandbox_apps(APP_CATALOG)
    offered, received = {}, {}
    for app in apps:
        for port in (studio_node_ports(app) or {}).get('inputs') or []:
            offered.setdefault(port['id'], set()).add(app_identity(app)['label'])
    for spec in function_catalog.load_all().values():
        app = function_catalog.spec_app(spec)
        if app in apps:
            for port in spec.inputs or []:
                received.setdefault(port.key, set()).add(app_identity(app)['label'])
    declared = {}
    try:
        from wama.model_manager.models import AIModel
        # Les modèles qu'une app peut TIRER : ni un candidat de prospection, ni une ligne retirée.
        for caps in (AIModel.objects.catalogue_visible_to(None)
                     .filter(is_proposed=False, is_available=True)
                     .values_list('capabilities', flat=True)):
            for token in set((caps or {}).get('inputs_required') or []) | set(
                    (caps or {}).get('inputs_optional') or []):
                declared[token] = declared.get(token, 0) + 1
    except Exception:
        import logging
        logging.getLogger(__name__).debug('[input_ports] catalogue des modèles illisible',
                                          exc_info=True)

    # La nature d'un jeton : celle qu'il déclare (`accept`) ; sinon celle du RÉSULTAT de l'app pour
    # un jeton qu'une capacité ouvre (`RESULT_CAPABILITY_TOKENS`), celles de l'app pour un fichier
    # sans nature propre, aucune pour une saisie pure.
    result_tokens = {token for _capability, token in RESULT_CAPABILITY_TOKENS}

    def nature_of(token, spec):
        if spec.get('accept'):
            return MEDIA_CATEGORY_LABELS.get(spec['accept'], spec['accept'])
        if token in result_tokens:
            return "celle du résultat de l'app"
        return '' if spec.get('kind') == 'text' else "celles de l'app"

    from .services.registry_pages import entries_context

    # Le rôle d'une entrée, en mots (les clés sont celles d'`INPUT_GROUPS`).
    roles = {'travail': 'Fichier à traiter', 'prompt': 'Consigne', 'reference': 'Référence'}
    rows = []
    for token, spec in INPUT_TYPES.items():
        cards, count = sorted(offered.get(token, ())), declared.get(token, 0)
        steps, group = sorted(received.get(token, set()) - offered.get(token, set())), spec.get('port', '')
        nature = nature_of(token, spec)
        rows.append({
            'id': token, 'name': spec.get('label', token), 'code': token, 'text': spec.get('description', ''),
            'badges': [(roles.get(group, group), 'blue'), (f"{count} modèle{'s' if count > 1 else ''}", 'accent')],
            'lines': [('Forme', ['se saisit' if spec.get('kind') == 'text' else 'fichier']
                       + (['plusieurs = un lot'] if spec.get('multi') else [])),
                      ('Nature', [nature] if nature else []), ('Card de', cards), ('Reçue par les traitements de', steps)],
            'notes': [] if cards or steps else [("Aucune app ne l'offre aujourd'hui.", 'quiet')],
            'facets': {'role': roles.get(group, group), 'app': sorted({*cards, *steps})}, 'sorts': {'models': count}})
    return render(request, 'common/input_ports.html', {
        **entries_context(rows, sorts=(('models:desc', 'Le plus de modèles'),), shown=40,
                          facets=(('role', 'Rôle', 'Tous les rôles', [roles.get(g, g) for g in INPUT_GROUPS]),
                                  ('app', 'App', 'Toutes les apps')),
                          placeholder='Rechercher (entrée, app, nature…)'),
        'unused': sum(1 for r in rows if not r['facets']['app']),
        'volet': volet(medias=False, actions=False),
    })


def languages_view(request):
    """
    Page du registre `languages` — l'inventaire des langues de WAMA (2026-12-25, demande de Fabien :
    « une page dédiée aux langues […] l'inventaire des langues disponibles partout dans wama, avec
    tri/filtrage/recherche, […] quels process et modèles bénéficient de quelle langue, y compris la
    future traduction complète de wama […] le lien entre une langue et les modèles qui la portent »).

    Tout vient de `catalog.languages.entries()`, la lecture que le registre et l'outil de l'assistant
    font aussi : les modèles qui la déclarent (par tâche), les réglages de langue des apps et de leurs
    process, le choix d'un compte, les paires notées par le banc de traduction. Registre DÉRIVÉ, donc
    aucun bouton d'actualisation. La langue de l'INTERFACE n'est pas encore déclarée (`ROADMAP §10.A`) :
    la page le dit au lieu d'inventer une colonne.
    """
    from wama.model_manager.models import ModelTask, canonical_task

    from .app_registry import app_identity
    from .catalog.languages import entries, undeclared
    from .services.registry_pages import entries_context

    task_labels = dict(ModelTask.choices)
    rows, stats = [], {'with_models': 0, 'offered': 0, 'to_measure': 0}
    for code, card in entries(request.user).items():
        uses = [label for flag, label in ((card['models'], 'Modèles'), (card['settings'], 'Apps'),
                                          (card['account'], 'Compte'),
                                          (card['translation_measured'], 'Traduction notée'))
                if flag]
        tasks = [(task_labels.get(canonical_task(task), task), str(n)) for task, n in card['tasks'].items()]
        settings = [(app_identity(app)['label'], setting) for app, _, setting in
                    (s.partition('.') for s in card['settings'])]
        count, offered = card['models'], len(settings)
        said = [f"{count} modèle{'s' if count > 1 else ''} la déclare{'nt' if count > 1 else ''}" if count
                else 'Aucun modèle ne la déclare']
        if offered:
            said.append(f"{offered} réglage{'s' if offered > 1 else ''} d'app la propose{'nt' if offered > 1 else ''}")
        if card['account']:
            said.append('un compte peut la choisir')
        stats['with_models'] += bool(count)
        stats['offered'] += bool(offered)
        stats['to_measure'] += bool(card['to_measure'])
        native = card['native_name'] or ''
        rows.append({
            'id': code, 'name': card['name'], 'code': code, 'native': native if native.lower() != card['name'].lower() else '',
            'badges': [('À mesurer', 'ochre')] if card['to_measure'] else [('Traduction notée', 'green')] if card['pair_models'] else [],
            'text': ', '.join(said) + '.',
            # Les modèles au-delà des premiers se comptent ; la recherche les lit tous (`entries_context`).
            'lines': [('Tâches', tasks), ('Modèles', card['model_keys']), ('Apps', settings),
                      ('Paires notées', [(pair, f"{n} modèle{'s' if n > 1 else ''}") for pair, n in card['pair_models'].items()])],
            'meta': ' · '.join(uses) or 'Nommée par le banc seulement',
            'facets': {'usage': uses, 'tache': [label for label, _n in tasks],
                       'evaluation': ('À mesurer' if card['to_measure'] else
                                      'Traduction notée' if card['translation_measured'] else 'Sans paire notée')},
            'sorts': {'models': count, 'pairs': len(card['pair_models']), 'code': code}})
    # Le banc qui note la traduction : les références des notes rangées, jamais un nom écrit au gabarit.
    from wama.model_manager.services.bench import TRANSLATION_METRIC

    from .models import ResultEvaluation
    benches = sorted(set(ResultEvaluation.objects.filter(metric=TRANSLATION_METRIC)
                         .exclude(reference_name='').values_list('reference_name', flat=True)))
    return render(request, 'common/languages.html', {
        **entries_context(rows, placeholder='Rechercher (langue, code, modèle, app…)', facets=(
            ('usage', 'Servie par', 'Tout', ('Modèles', 'Apps', 'Compte', 'Traduction notée')),
            ('evaluation', 'Évaluation', 'Toutes', ('À mesurer', 'Traduction notée', 'Sans paire notée')),
            ('tache', 'Tâche', 'Toutes')),
            sorts=(('models:desc', 'Le plus de modèles'), ('pairs:desc', 'Le plus de paires notées'), ('code:asc', 'Code'))),
        'translation_bench': ', '.join(benches), 'stats': {**stats, 'undeclared': sum(undeclared().values())},
        'volet': volet(medias=False, actions=False),
    })


def datasets_view(request):
    """
    Page du registre `datasets` — tous les jeux que WAMA sait nommer, d'expérimentation,
    d'entraînement et d'évaluation (2026-12-04, décision de Fabien ; `WAMA_APPRENTISSAGE §8quater`).

    Tout vient de `services/datasets.cards()` (les manifestes) ; la PRÉSENCE d'un jeu sur le partage
    vient du dernier contrôle nocturne, daté à l'écran : un partage réseau muet ne doit pas bloquer
    l'affichage d'une page. Les facettes ne proposent que ce que les fiches portent, sous les libellés
    de leurs vocabulaires (`manifests/builtin/dataset.py`).

    Registre MIXTE (2026-12-05) : les jeux en base que le compte voit sont sur la MÊME liste, avec
    leur provenance et leurs gestes (`datasets_manage`) — comme les skills et les prononciations.
    """
    from django.urls import reverse
    from django.utils.dateparse import parse_datetime

    from .manifests.ownership import PROVENANCE_GROUPS, provenance_facet
    from .services.datasets import cards, read_report
    report = read_report()
    signed_in = request.user.is_authenticated
    found = cards(report, user=request.user if signed_in else None)
    for card in found:
        # La facette « Provenance » : celle de `ownership.provenance_group` — le nom de l'auteur se
        # lit sur la fiche, pas dans la liste des choix.
        card['provenance_facet'] = (card['account'] or {}).get('group') or PROVENANCE_GROUPS['system']

    def options(values):
        return {v: v for v in sorted({v for v in values if v}, key=str.lower)}

    # Les valeurs d'une facette sont ses LIBELLÉS : le volet les affiche telles quelles, et « · » sépare
    # les valeurs d'un jeu qui en porte plusieurs (`wama-filter-bar.js`, `facetHas`).
    return render(request, 'common/datasets.html', {
        'cards': found,
        'measured_at': parse_datetime(report.get('measured_at') or ''),
        'stats': {
            'total': len(found),
            'on_share': sum(1 for c in found if c['on_share']),
            'missing': sum(1 for c in found if c['present'] is False),
            'unlicensed': sum(1 for c in found if not c['q']['id'] or c['q']['famille'] == 'Inconnue'),
            'personal': sum(1 for c in found if c['personal_data'] == 'identifiable'),
            'unlisted': len(report.get('unlisted') or []),
        },
        # Une facette sans aucune valeur (personne n'a encore déclaré de nature de signal) ne se montre pas.
        'facets': [facet for facet in (
            {'cle': 'usage', 'label': 'Usage', 'tous': 'Tous les usages',
             'options': options(u for c in found for u in c['uses_label'])},
            {'cle': 'sujet', 'label': 'Sujet', 'tous': 'Tous les sujets',
             'options': options(s for c in found for s in c['subjects_label'])},
            {'cle': 'signal', 'label': 'Signal', 'tous': 'Tous les signaux',
             'options': options(n for c in found for n in c['natures_label'])},
            {'cle': 'licence', 'label': 'Licence', 'tous': 'Toutes les licences',
             'options': options(c['q']['famille'] for c in found)},
            {'cle': 'rangement', 'label': 'Rangement', 'tous': 'Tous les rangements',
             'options': options(c['area_label'] for c in found)},
            provenance_facet(c['provenance_facet'] for c in found),
        ) if facet['options']],
        'volet': volet(medias=False, actions=False),
        'placeholder': 'Rechercher (nom, sujet, classe, tâche…)', 'can_add': signed_in,
        **({'datasets_api': reverse('common:datasets_manage'),
            'promotion_api': reverse('common:api_promotion_request')} if signed_in else {}),
    })


@login_required
@require_POST
def datasets_manage(request):
    """AJAX — les gestes sur les jeux d'un compte, par la porte commune (`family_gestures`) : son
    geste PROPRE, `save` (le manifeste, texte JSON : un dépôt neuf naît privé, un redépôt montre ce
    qui change, puis met à jour avec `replace`), et les communs (`share`, `delete`, `promote`)."""
    from .services import user_datasets as ud
    return family_gestures(request, 'datasets', own={
        'save': lambda user, data: {'dataset': ud.as_dict(
            ud.save(user, data.get('manifest') or '', replace=data.get('replace') is True), user)}})


def ui_bricks_view(request):
    """
    Page du registre `ui_bricks` — les BRIQUES dont une page d'édition se compose (2026-10-16,
    demande de Fabien : la carte des registres la nommait, rien ne la montrait).

    Ce qu'elle montre, et d'où elle le lit — le registre `common/surfaces.py`, rien d'autre :
      • chaque brique : ce qu'elle LIT (`consumes`, dans les deux vocabulaires existants — natures
        de média, types de données), ce qu'elle PRODUIT (`emits`), ses mondes, son script et ses
        dépendances ;
      • les SURFACES des apps qui la composent : une brique qu'aucune surface ne monte se voit.
    C'est la liste que la palette du Studio lira — jamais une seconde liste.

    DES BRIQUES SEULES (2026-10-19, décision de Fabien, « trois niveaux » — `ROUTE §F3b`) : une
    brique est un TOUT, un mécanisme une PIÈCE. Chaque brique dit de quels mécanismes elle est
    COMPOSÉE (`UIBrick.mechanisms`, lu de son code) ; les mécanismes eux-mêmes restent sur leur
    carte (`WAMA_MECANISMES.md`). La famille « Système » du 18/10, qui les rangeait à côté des
    briques, est retirée. Une brique de PAGE (card d'entrée, inspecteur, visionneuse) dit le
    gabarit qui la monte, ce qu'elle lit des déclarations de l'app, et les apps qui la montent —
    l'adoption mesurée (`UIBrick.adoption`).

    La page DÉRIVE du code à chaque affichage : elle ne peut pas être périmée, donc aucun bouton
    d'actualisation (`refresh_button` le décide seul de la nature déclarée).
    """
    from .app_registry import MEDIA_CATEGORIES, app_identity
    from .catalog.data_types import known_types
    from .mecanismes import MECHANISMS
    from .surfaces import BRICKS, SURFACES, WORLDS, load_all, thumbnail

    load_all()
    data_types = known_types()

    def vocabulary(value):
        if value in MEDIA_CATEGORIES:
            return 'nature de média'
        return 'type de données' if value in data_types else ''

    # Une app se NOMME par son identité déclarée (`app_identity`), jamais par sa clé.
    used_by = {}
    for surface in SURFACES.values():
        for key in dict.fromkeys(slot.brick for slot in surface.slots):
            used_by.setdefault(key, []).append({'app': surface.app, 'label': surface.label,
                                                'app_label': app_identity(surface.app)['label']})

    # Une brique de PAGE lit une déclaration de l'app qui la monte : une facette de son manifeste
    # (`app.<facette>`) ou le manifeste d'un autre kind (`pipeline`).
    def declared_reading(value):
        kind, _, facet = value.partition('.')
        return {'value': facet or kind,
                'vocabulary': "facette de l'app" if facet else "manifeste de l'app"}

    # Les touches que CE compte a réglées (`WAMA_VOLETS §3-ter`, 2026-11-15) : la page montre les
    # touches résolues, et c'est ici qu'elles se règlent, brique par brique (`wama-key-settings.js`).
    from django.urls import reverse

    from .surfaces import BRICKS, keys_of
    from .utils import user_keys
    account_keys = user_keys.user_keymap(request.user)
    key_settings = None
    if request.user.is_authenticated:
        key_settings = {'url': reverse('common:brick_keys'),
                        'bricks': user_keys.key_settings(request.user)}

    mechanism_names = {m.key: m.name for m in MECHANISMS}
    bricks = []
    for brick in sorted(BRICKS.values(), key=lambda b: b.name.lower()):
        adoption = brick.adoption()
        bricks.append({
            'key': brick.key, 'name': brick.name, 'description': brick.description,
            'reads': ([declared_reading(v) for v in brick.declarations] if brick.is_page
                      else [{'value': v, 'vocabulary': vocabulary(v)} for v in brick.consumes]),
            'emits': list(brick.emits),
            'usage': 'Édite' if brick.emits else 'Montre',
            'mounted': 'Page' if brick.is_page else 'Surface',
            'page': brick.is_page, 'mount': brick.mount,
            'worlds': list(brick.worlds), 'all_worlds': set(brick.worlds) == set(WORLDS),
            'script': brick.script, 'requires': list(brick.requires),
            'surfaces': used_by.get(brick.key, []),
            # Les apps qui montent une brique de page : l'adoption MESURÉE, rouges écartés.
            'apps': [{'app': app, 'app_label': app_identity(app)['label'],
                      'partial': state == 'partial'}
                     for app, state in adoption['apps'].items() if state],
            'criteria': adoption['criteria'], 'measured_at': adoption['measured_at'],
            'mechanisms': sorted(({'key': key, 'name': mechanism_names[key]}
                                  for key in brick.mechanisms()), key=lambda m: m['name'].lower()),
            # Ses raccourcis clavier, tels qu'elle les déclare (`UIBrick.shortcuts`), et ceux
            # qu'elle hérite des briques qu'elle contient (`keys_of`, 2026-12-08 — `part`).
            'shortcuts': [s.to_dict() for s in keys_of(brick, account_keys)],
            'contains': [{'key': k, 'name': BRICKS[k].name if k in BRICKS else k}
                         for k in brick.contains],
            'remappable': bool(key_settings and brick.key in key_settings['bricks']),
            'thumbnail': thumbnail(brick.key),
        })

    return render(request, 'common/ui_bricks.html', {
        'bricks': bricks,
        'key_settings': key_settings,
        'surfaces_count': len(SURFACES),
        'page_count': sum(1 for b in bricks if b['page']),
        'unused_count': sum(1 for b in bricks if not b['page'] and not b['surfaces']),
        # La clé d'une facette nomme aussi sa ligne dans le volet (`_libelleDeCle`).
        'facets': [{'cle': 'usage', 'label': 'Usage', 'tous': 'Tous les usages',
                    'options': {u: u for u in sorted({b['usage'] for b in bricks})}},
                   {'cle': 'montage', 'label': 'Montée par', 'tous': 'Surfaces et pages',
                    'options': {m: m for m in sorted({b['mounted'] for b in bricks})}}],
        'placeholder': 'Rechercher (brique, nature lue, app, mécanisme…)',
        # Détail au clic dans le volet (l'inspecteur de registre) ; rien à prévisualiser.
        'volet': volet(medias=False, actions=False),
    })


def registry_entries_view(request, key):
    """La page d'un registre dont les éléments n'ont pas de geste à eux (`services/registry_pages.PAGES`, 2026-12-30) :
    mesures internes, nœuds de pipeline, outils de l'assistant, pistes de marques."""
    from .services.registry_pages import page_context
    return render(request, 'common/registry_entries.html',
                  {**page_context(key, request.user), 'volet': volet(medias=False, actions=False)})


def external_sources_view(request, kind=''):
    """
    Page du registre `sources_externes` — à quoi WAMA se connecte, et est-ce que ça répond.

    Deux couches, deux fraîcheurs, et la page les DISTINGUE au lieu de les fondre :
    - la DÉCLARATION (identité, adresse, portée, attribution) dérive du code à chaque
      affichage — elle ne peut pas être périmée ;
    - la SONDE (clé posée ? joignable ? latence ?) est le dernier rapport ÉCRIT, daté à
      l'écran. La page ne sonde jamais elle-même : quatorze requêtes réseau dans un rendu
      de page seraient le défaut des 31 s des anciens boutons, en pire (réseau externe).

    `kind` : la page s'ouvre filtrée sur cette famille (`/common/sources/mcp/`, « Serveurs MCP »).
    """
    from django.urls import reverse

    from wama.accounts.views import is_admin

    from .external_sources import (KINDS, LOCAL, address_origin, all_sources, api_key_origin,
                                   base_url, last_report, mcp_command)
    from .services.mcp_external import reported_tools

    rapport = last_report()
    sondes = {r['key']: r for r in (rapport or {}).get('results', [])}
    admin = is_admin(request.user)
    stored = _instance_key_rows()
    # La disponibilité OBSERVÉE d'un fournisseur de modèles (2026-12-26) : calculée ici de celle de ses
    # modèles, jamais rangée. Une lecture en échec n'ôte que sa ligne.
    try:
        from wama.model_manager.services.quality_facts import source_availability
        availability = source_availability()
    except Exception:
        import logging
        logging.getLogger(__name__).warning('[sources] disponibilité illisible', exc_info=True)
        availability = {}
    lignes = []
    for s in all_sources():
        origin = api_key_origin(s.key)
        lignes.append({
            'key': s.key, 'label': s.label, 'usage': s.usage, 'doc': s.doc,
            'kind': s.kind, 'kind_label': KINDS.get(s.kind, s.kind),
            'locale': s.scope == LOCAL, 'url': base_url(s.key),
            'setting': s.setting, 'env': s.env,
            # Adresse posée sur cette page par un admin (2026-10-10), pour une source qui le
            # déclare ; l'origine dit laquelle des surcharges vaut ('' = défaut déclaré).
            'address_editable': s.address_editable,
            'address_required': s.address_required,
            'address_origin': address_origin(s.key),
            'api_key_env': s.api_key_env,
            'cle_posee': bool(origin) if s.api_key_env else None,
            # Clé FACULTATIVE (2026-10-12) : absente, la source répond quand même — rien à poser.
            'api_key_optional': s.api_key_optional,
            # Clé posée par CHAQUE utilisateur, sur « Mes connexions » (22/09) — jamais « configurée » ici.
            'user_key': s.user_key,
            'api_key_label': s.api_key_label, 'api_key_help_url': s.api_key_help_url,
            'attribution': s.attribution,
            'terms_url': s.terms_url,
            'download_page': s.download_page,
            'sonde': sondes.get(s.key),
            'availability': availability.get(s.key),
            # Clé de l'INSTANCE (2026-10-07) : d'où elle vient ('stored' = posée sur cette page,
            # 'env' = `.env`), si elle est partagée, et — pour un admin seulement — qui l'a posée
            # et ce qu'elle ouvre. La clé elle-même ne quitte jamais le serveur.
            'key_origin': origin,
            'shareable': s.shareable,
            'shared': bool(stored.get(s.key) and stored[s.key]['shared']),
            'instance_key': stored.get(s.key) if admin else None,
            # Un programme piloté par MCP : comment il est lié, et ses outils au dernier relevé. La
            # commande elle-même (un chemin de la machine) ne s'affiche pas, seulement sa variable.
            'mcp': {'command_env': s.mcp_command_env, 'by_command': bool(mcp_command(s.key)),
                    'added': s.mcp_reads is not None,
                    'tools': reported_tools(s, rapport)} if s.kind == 'mcp' else None,
        })

    # Facette « Type » (2026-09-02, remarque de Fabien : « je ne peux filtrer que par
    # local/externe ») : options DÉRIVÉES des types réellement présents, dans l'ordre de
    # `KINDS` — une option sans carte derrière serait un filtre qui vide la page.
    presents = {l['kind'] for l in lignes}
    facettes = [
        {'cle': 'type', 'label': 'Type', 'tous': 'Tous les types', 'valeur': kind or 'all',
         'options': {k: v for k, v in KINDS.items() if k in presents}},
        {'cle': 'portee', 'label': 'Portée', 'tous': 'Toutes les portées',
         'options': {'locale': 'Service local', 'sortante': 'Internet (proxy UGE)'}},
    ]
    # Facette « Clé de l'instance » (2026-10-07) : retrouver d'un coup ce qui attend une clé.
    key_states = {'shared': 'Partagée avec tous les comptes', 'set': 'Posée',
                  'missing': 'À poser'}
    for l in lignes:
        l['key_state'] = ('shared' if l['shared'] else 'set' if l['key_origin']
                          else 'missing' if l['api_key_env'] and not l['api_key_optional']
                          else '')
    present_states = {l['key_state'] for l in lignes}
    facettes.append({'cle': 'cle', 'label': "Clé de l'instance", 'tous': 'Toutes',
                     'options': {k: v for k, v in key_states.items() if k in present_states}})

    return render(request, 'common/external_sources.html', {
        'lignes': lignes,
        'rapport_date': (rapport or {}).get('generated_at', ''),
        'compteurs': (rapport or {}).get('counts', {}),
        'nb_locales': sum(1 for l in lignes if l['locale']),
        'nb_a_cle': sum(1 for l in lignes if l['api_key_env'] or l['user_key']),
        'user_key_count': sum(1 for l in lignes if l['user_key']),
        'connections_url': reverse('accounts:connections'),
        'facets': facettes, 'can_add': admin, 'placeholder': 'Rechercher (nom, usage, adresse…)',
        # La page s'ouvre par deux adresses (« Serveurs MCP ») : la seconde ne désigne aucun registre.
        'registre': 'external_sources',
        'can_manage_keys': admin,
        # Inspecteur au clic sur une carte (volet droit : Paramètres = fiche, Actions =
        # boutons) — même câblage que `/apps/` (`WamaInspector` + `WamaDetails`). Pas de
        # section Médias : une source n'a rien à prévisualiser.
        'volet': volet(medias=False),
    })


def _instance_key_rows() -> dict:
    """{source: état} des clés d'instance POSÉES sur la page — jamais la clé elle-même."""
    from wama.accounts.models import InstanceApiKey
    rows = {}
    for row in InstanceApiKey.objects.exclude(api_key='').select_related('updated_by'):
        rows[row.source] = {
            'shared': row.shared,
            'updated_by': row.updated_by.get_username() if row.updated_by else '',
            'updated_at': row.updated_at.strftime('%d/%m/%Y %H:%M') if row.updated_at else '',
            'models_count': len(row.open_models or []),
            'discovery_error': row.discovery_error,
        }
    return rows


@login_required
@require_POST
def external_source_instance_key(request, key):
    """POST — la clé d'INSTANCE d'une source, posée par un admin (2026-10-07, décision de Fabien :
    « c'est la page Sources externes qui doit gérer les clés système »).

    `{api_key: "…"}` enregistre (chiffrée) ; `{api_key: ""}` retire ; `{shared: bool}` seul
    partage ou non la clé posée avec tous les comptes — refusé si la source ne se déclare pas
    `shareable`. Le geste d'enregistrement est CELUI du profil (`api_keys.store_key`).
    """
    import json

    from django.http import Http404

    from wama.accounts.api_keys import forget_opened_models, store_key
    from wama.accounts.models import InstanceApiKey
    from wama.accounts.views import is_admin

    from .external_sources import find

    if not is_admin(request.user):
        return JsonResponse({'error': 'Réservé aux administrateurs'}, status=403)
    source = find(key)
    if source is None or not source.api_key_env:
        raise Http404('Source sans clé d\'instance')
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, ValueError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    row = InstanceApiKey.objects.filter(source=key).first()
    if 'api_key' not in data:
        if 'shared' not in data:
            return JsonResponse({'error': 'Rien à enregistrer'}, status=400)
        if not source.shareable:
            return JsonResponse({'error': f"{source.label} ne délivre pas de clé partageable : "
                                          "chacun pose la sienne dans « Mes connexions »."}, status=400)
        if row is None or not row.api_key:
            return JsonResponse({'error': "Posez d'abord la clé de l'instance."}, status=400)
        row.shared, row.updated_by = bool(data['shared']), request.user
        row.save(update_fields=['shared', 'updated_by', 'updated_at'])
        return JsonResponse({'success': True, 'shared': row.shared})

    api_key = (data.get('api_key') or '').strip()
    if not api_key:
        if row is not None:
            # La même ligne peut porter l'ADRESSE posée sur la page (2026-10-10) : on ne la
            # retire pas avec la clé — mais tout ce que la clé avait OUVERT part avec elle
            # (`cloud_models` lit `open_models` sur toutes les lignes d'une source).
            if row.base_url:
                row.api_key, row.shared, row.updated_by = '', False, request.user
                row.open_models, row.remote_listing = [], []
                row.discovered_at, row.discovery_error = None, ''
                row.save()
            else:
                row.delete()
            forget_opened_models(key)
        return JsonResponse({'success': True, 'has_key': False})
    row = row or InstanceApiKey(source=key)
    row.updated_by = request.user
    result = store_key(row, api_key)
    return JsonResponse(result, status=result.pop('status'))


@login_required
@require_POST
def external_source_instance_address(request, key):
    """POST `{base_url: "…"}` — l'ADRESSE d'une source, posée par un admin (2026-10-10, demande de
    Fabien : « les champs à compléter directement dans l'interface du registre des sources »).

    Seulement pour une source déclarée `address_editable`. Vide = retirée : le réglage, le `.env`
    puis le défaut déclaré reprennent la main. Même ligne d'instance que la clé.
    """
    import json

    from django.http import Http404

    from wama.accounts.models import InstanceApiKey
    from wama.accounts.views import is_admin

    from .external_sources import address_origin, base_url, find, mcp_address_error, valid_address

    if not is_admin(request.user):
        return JsonResponse({'error': 'Réservé aux administrateurs'}, status=403)
    source = find(key)
    if source is None or not source.address_editable:
        raise Http404("Source dont l'adresse ne se pose pas ici")
    try:
        raw = (json.loads(request.body).get('base_url') or '').strip()
    except (json.JSONDecodeError, ValueError, AttributeError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)

    address = valid_address(raw)
    if raw and not address:
        return JsonResponse({'error': "Adresse invalide : attendue sous la forme "
                                      "https://serveur.exemple.fr"}, status=400)
    if address and source.kind == 'mcp' and (refusal := mcp_address_error(raw)):
        return JsonResponse({'error': refusal}, status=400)
    row = InstanceApiKey.objects.filter(source=key).first()
    if not address:
        if row is not None:
            if row.api_key:
                row.base_url, row.updated_by = '', request.user
                row.save(update_fields=['base_url', 'updated_by', 'updated_at'])
            else:
                row.delete()
    else:
        row = row or InstanceApiKey(source=key)
        row.base_url, row.updated_by = address, request.user
        row.save()
    return JsonResponse({'success': True, 'url': base_url(key), 'address_origin': address_origin(key)})


def backends_catalog_view(request):
    """
    Page du registre `backends` (12ᵉ) — le VIVIER des moteurs, DÉRIVÉ (demande Fabien 03/09).

    Deux besoins, une seule source : la vision d'ensemble depuis WAMA, et le VOISINAGE dont
    le LLM de la marche B a besoin pour « s'inspirer du plus approchant » (nature routée →
    saveur de sortie, paquets, VRAM, modèles servis). Rien n'est stocké : la page lit les
    déclarations `wama/<app>/backends/` et le catalogue `AIModel` à chaque affichage — même
    argument que les licences, *une page qui DÉRIVE ne peut pas diverger de ses sources*.

    Les facettes sont DÉRIVÉES du contenu réel (une option sans carte derrière serait un
    filtre qui vide la page — leçon des sources externes), sauf leurs libellés.
    """
    from .services.backend_inventory import FLAVORS, summary
    from .services.registry_pages import entries_context

    inv, rows = summary(), []
    kinds = {'route': 'Routé', 'classe': 'Classe'}
    for a in inv['apps']:
        for e in a.entries:
            nature = [(a.effective_nature, '' if a.declared_nature else 'défaut')] if e.natures else []
            # Rattachement de NIVEAU APP : on dit le nombre, on n'ÉTALE pas la liste sur chaque backend —
            # l'attribution fine n'existe pas encore (`backend_ref` = app).
            linked = (f"{len(a.models_app)} modèle(s) de l'app, rattachement non déclaré"
                      + (f" · moteurs de l'app : {', '.join(a.app_engines)}" if a.app_engines else ''))
            rows.append({
                'id': f'{e.app}:{e.name}', 'name': e.name, 'text': e.description,
                'badges': [(e.app, 'blue'), (kinds.get(e.kind, e.kind), 'green' if e.kind == 'route' else 'purple')]
                + ([('bac à sable', 'grey')] if a.generated_from else []),
                'lines': [('Entrée → sortie', [e.signature]), ('Nature', nature),
                          ('Moteur appelé', [(e.engine, '' if e.engine_installed else 'paquets absents de tout environnement')]
                           if e.engine else []),
                          ('Paquets', e.packages), ('VRAM', [f'{e.vram_gb} Go'] if e.vram_gb else []),
                          ('Modèles servis', e.models)],
                'notes': ([(linked, 'quiet')] if a.models_app and not e.models else [])
                + ([(f'⚠ {a.missing}', 'warn')] if a.missing else [])
                + ([(f"module(s) illisible(s) : {', '.join(a.unreadable)}", 'error')] if a.unreadable else []),
                'meta': e.path,
                'facets': {'app': e.app, 'sortie': FLAVORS.get(e.flavor, e.flavor), 'famille': kinds.get(e.kind, e.kind)}})

    return render(request, 'common/backends.html', {
        **entries_context(rows, facets=(('app', 'Application', 'Toutes les apps'), ('sortie', 'Sortie', 'Toutes les sorties'),
                                        ('famille', 'Famille', 'Toutes les familles')),
                          placeholder='Rechercher (app, moteur, nature, modèle…)', shown=60),
        'inv': inv,
        # Pas de section Médias (un backend n'a rien à prévisualiser) ni Actions (la page n'en porte aucune).
        'volet': volet(medias=False, actions=False),
    })


@login_required
def docs_catalog_view(request):
    """
    Page du registre `docs` (15ᵉ, 2026-09-11) — la doc de WAMA en lecture seule, depuis WAMA.

    DÉRIVÉE : la liste vient de `docs_catalog.py` (la déclaration que `check_docs` lit aussi),
    chaque fiche est relue sur le disque. QUI LIT QUOI (`docs_catalog.visible_to`) : la doc
    UTILISATEUR, tout compte connecté (Fabien, 2026-09-14) ; le reste, les administrateurs
    (11/09). Un compte ne voit que les fiches qu'il peut ouvrir — pas de carte vers un refus.
    """
    from wama.accounts.views import is_admin

    from django.urls import reverse

    from .docs_catalog import AUDIENCES, DOCS, FAMILIES, entry, visible_to
    from .services.registry_pages import entries_context

    admin = is_admin(request.user)
    docs, rows = [entry(d) for d in DOCS if visible_to(d, admin)], []
    for d in docs:
        read = reverse('common:doc_read', args=[d['key']]) if d['exists'] else ''
        told = [f"{d['lines']} lignes"] if admin else []
        if d['modified']:
            told.append(f"modifié le {d['modified']:%d/%m/%Y %H:%M}")
        if d['generated'] and admin:
            told.append('écrite par doc_facts depuis son plan')
        rows.append({
            'id': d['key'], 'name': d['label'], 'url': read, 'text': d['description'],
            'badges': [(d['family_label'], 'blue'), (d['audience_badge'], 'grey')]
            + ([('dérivée', 'green')] if d['generated'] else []) + ([('journal daté', 'ochre')] if d['journal'] else [])
            + ([] if d['exists'] else [('absent du disque', 'red')]),
            'notes': [(d['path'], 'quiet')] if admin else [], 'meta': ' · '.join(told) if d['exists'] else '',
            'link': (read, 'Lire', 'fas fa-book-open') if read else None,
            'facets': {'famille': d['family_label'], 'audience': d['audience_label']},
            'sorts': {'modified': f"{d['modified']:%Y%m%d%H%M}" if d['modified'] else ''}})

    return render(request, 'common/docs.html', {
        **entries_context(rows, placeholder='Rechercher (titre, domaine, chemin…)',
                          facets=(('famille', 'Famille', 'Toutes les familles', list(FAMILIES.values())),
                                  ('audience', 'Audience', 'Toutes les audiences', list(AUDIENCES.values()))),
                          sorts=(('modified:desc', 'Modifiée récemment'),)),
        'nb_familles': len({d['family'] for d in docs}),
        'nb_lignes': sum(d['lines'] or 0 for d in docs),
        'nb_generees': sum(1 for d in docs if d['generated']),
        'nb_absents': sum(1 for d in docs if not d['exists']),
        'volet': volet(medias=False, actions=False),
    })


@login_required
def doc_read_view(request, key):
    """Lecteur d'UN doc déclaré. La clé est cherchée dans le catalogue : ce qui n'y est pas
    n'existe pas pour cette vue (404), quel que soit le contenu du disque. Une doc que ce compte
    ne peut pas lire rend AUSSI 404 : un refus confirmerait qu'elle existe."""
    from django.http import Http404

    from wama.accounts.views import is_admin

    from .docs_catalog import entry, get, render_doc, visible_to

    admin = is_admin(request.user)
    doc = get(key)
    if doc is None or not visible_to(doc, admin):
        raise Http404("document non déclaré")
    try:
        rendu = render_doc(doc, admin=admin)
    except FileNotFoundError:
        raise Http404("document déclaré mais absent du disque")
    return render(request, 'common/doc_read.html', {
        'doc': entry(doc), 'rendu': rendu,
        # Le volet droit porte le SOMMAIRE (la brique `outline`, déclarée par la page) — rien d'autre.
        'volet': volet(tete=True, medias=False, parametres=False, actions=False),
    })


def skills_catalog_view(request):
    """
    Catalogue des SKILLS de prompt — la page qui manquait au registre `skills`.

    Le registre existait depuis le 22/08 avec son compteur et son rafraîchisseur, mais sans
    `url_name` : seul registre de la carte à ne désigner aucune page. Les skills étaient donc
    lisibles par l'assistant et par wama-dev-ai, et par personne d'autre.

    DÉRIVÉE, comme les licences : rien n'est stocké, la synthèse recalcule à chaque affichage
    depuis les fichiers, `PROMPT_TARGETS` et `DOMAINES`. Le bouton d'actualisation reste
    pertinent ici (nature REDECLARATION) — il vide le cache de lecture, pas la page.
    """
    from .manifests.ownership import PROVENANCE_GROUPS, provenance_facet
    from .services.skills_catalog import FAMILLES, family_label, synthese

    # Les skills d'un COMPTE (`common.PromptSkill`, `ROADMAP §29`, 2026-10-20) : les siens, ceux
    # qu'on lui partage, les systèmes promus — et les gestes, par `skills_manage`.
    from django.urls import reverse

    from .services.user_skills import as_dict, visible_skills
    account = {}
    if request.user.is_authenticated:
        account = {'skills_api': reverse('common:skills_manage'),
                   'promotion_api': reverse('common:api_promotion_request'),
                   'skills_account': [{**as_dict(r, request.user), 'family_label': family_label(r.name)}
                                      for r in visible_skills(request.user)]}
    # Une seule liste, les skills du compte et ceux du dépôt : la PROVENANCE est une facette, comme sur toute page à auteur.
    facettes = [provenance_facet([PROVENANCE_GROUPS['system'], *(row['group'] for row in account.get('skills_account', ()))]),
                {'cle': 'famille', 'label': 'Famille', 'tous': 'Toutes les familles',
                 'options': {label: label for label in FAMILLES.values()}}]
    return render(request, 'common/skills.html',
                  {'cat': synthese(), 'facets': facettes, 'system_group': PROVENANCE_GROUPS['system'],
                   'can_add': bool(account), 'placeholder': 'Rechercher (nom, app, consigne…)',
                   'volet': volet(medias=False, actions=False), **account})


@login_required
@require_POST
def skills_manage(request):
    """AJAX — les gestes sur les skills d'un compte, par la porte commune (`family_gestures`) : ses
    gestes PROPRES — `create` (nom, consigne), `update` (sa consigne), `copy` (un skill qu'il voit,
    `pk` ; ou un skill système, `name`), chacun rendant la ligne telle que la page la montre — et
    les communs (`share`, `delete`, `promote`)."""
    from .services import user_skills as us

    def reply(row, user):
        return {'skill': us.as_dict(row, user)}
    return family_gestures(request, 'skills', own={
        'create': lambda user, data: reply(us.create(user, data.get('name'), data.get('text')), user),
        'update': lambda user, data: reply(us.update(user, data.get('pk'), data.get('text')), user),
        'copy': lambda user, data: reply(us.copy(user, pk=data.get('pk'), name=data.get('name') or '',
                                                 as_name=data.get('as_name') or ''), user)})


def pronunciations_catalog_view(request):
    """
    Catalogue des PRONONCIATIONS — comment la voix dit un terme (registre `pronunciations`,
    2026-10-27). DÉRIVÉE, comme les skills : le fichier du dépôt (système) et les lignes
    `common.Pronunciation` vues par le compte, relus à chaque affichage. Gestes :
    `pronunciations_manage` ; écoute : la voix de l'assistant (`kokoro_tts`, `pronunciation=`).
    """
    from django.urls import reverse

    from .manifests.ownership import PROVENANCE_GROUPS, provenance_facet
    from .services import user_pronunciations as up
    from .tts.voices import voix_pour

    language_names = dict(up.languages())
    system = up.system_entries()
    for entry in system:
        entry['listen'] = up.listen_text(entry['term'], entry['language'])
        entry['language_label'] = language_names.get(entry['language'], entry['language'])
    context = {'system_entries': system, 'system_group': PROVENANCE_GROUPS['system'],
               'can_add': request.user.is_authenticated, 'placeholder': 'Rechercher (terme, orthographe, phonèmes…)',
               'volet': volet(medias=False, actions=False),
               'voices': {code: voix_pour(code) for code in language_names},
               'tts_api': reverse('kokoro_tts')}
    rows = []
    if request.user.is_authenticated:
        for row in up.visible_pronunciations(request.user):
            item = up.as_dict(row, request.user)
            item['listen'] = up.listen_text(row.term, row.language)
            item['language_label'] = language_names.get(row.language, row.language)
            rows.append(item)
        context.update({'pronunciations_api': reverse('common:pronunciations_manage'),
                        'promotion_api': reverse('common:api_promotion_request'),
                        'pronunciations_account': rows,
                        'languages': up.languages()})
    # Une seule liste, les siennes et celles du système ; les autres options se lisent des tuiles.
    context['facets'] = [provenance_facet([PROVENANCE_GROUPS['system'], *(row['group'] for row in rows)]),
                         {'cle': 'langue', 'label': 'Langue', 'tous': 'Toutes les langues'},
                         {'cle': 'forme', 'label': 'Forme', 'tous': 'Toutes les formes'}]
    return render(request, 'common/pronunciations.html', context)


@login_required
@require_POST
def pronunciations_manage(request):
    """AJAX — les gestes sur les prononciations d'un compte, par la porte commune
    (`family_gestures`) : ses gestes PROPRES — `create` (terme, langue, orthographe et/ou
    phonèmes), `update`, `copy` (une ligne vue, `pk` ; ou une entrée du fichier, `term` +
    `language`) — et les communs (`share`, `delete`, `promote`)."""
    from .services import user_pronunciations as up

    def reply(row, user):
        return {'pronunciation': up.as_dict(row, user)}
    return family_gestures(request, 'pronunciations', own={
        'create': lambda user, data: reply(up.create(
            user, data.get('term'), data.get('language') or 'fr', data.get('spelling'),
            data.get('phonemes')), user),
        'update': lambda user, data: reply(up.update(
            user, data.get('pk'), data.get('spelling'), data.get('phonemes')), user),
        'copy': lambda user, data: reply(up.copy(
            user, pk=data.get('pk'), term=data.get('term') or '',
            language=data.get('language') or 'fr', as_name=data.get('as_name') or ''), user)})


@login_required
def journal_view(request):
    """
    Journal de l'utilisateur — tout ce qu'il a lancé dans WAMA, toutes apps confondues.
    Doc : `WAMA_MEMORY.md §9bis`.

    Vue TRANSVERSALE qui DÉRIVE, comme le catalogue des licences : aucune table propre, aucune
    ligne dans les apps. Les sources viennent de `detail_registry` (que chaque app alimente déjà
    pour l'inspecteur), le tri/la pagination du service, les chips du schéma params.

    `@login_required` n'est pas décoratif : le journal est personnel par définition, et une page
    qui filtre sur `request.user` sans exiger l'authentification rendrait une page vide et
    trompeuse à un anonyme au lieu de l'envoyer se connecter.
    """
    from urllib.parse import urlencode

    from .services.journal import STATUTS, TRIS, compter_par_app, entrees

    try:
        offset = max(0, int(request.GET.get('offset', 0)))
    except (TypeError, ValueError):
        offset = 0
    limite = 25
    app = (request.GET.get('app') or '').strip()
    app = app if app != 'all' else ''

    # Préférences persistées en session, comme la barre d'outils des files. ⚠ Clés PROPRES au
    # journal (`journal_*`) et NON les `q_sort`/`q_filter` partagés : le vocabulaire diffère
    # (pas de batchs ici, donc pas de `batches_first` ni de `draft`), et écrire dans les clés
    # communes changerait silencieusement l'ordre des files de toutes les apps depuis une page
    # qui n'en est pas une.
    tri = request.GET.get('sort') or request.session.get('journal_tri') or 'recent'
    statut = request.GET.get('statut') or request.session.get('journal_statut') or 'all'
    tri = tri if tri in TRIS else 'recent'
    statut = statut if statut in STATUTS else 'all'
    request.session['journal_tri'] = tri
    request.session['journal_statut'] = statut
    # La recherche n'est PAS persistée : une recherche oubliée en session ferait revenir sur une
    # page filtrée sans qu'on comprenne pourquoi elle semble vide.
    q = (request.GET.get('q') or '').strip()
    from .utils.search_terms import also_asked
    also = also_asked(request.GET)

    page, total = entrees(request.user, apps=[app] if app else None,
                          limite=limite, offset=offset, tri=tri, statut=statut, q=q, also=also)

    # Facettes de la barre commune (`common/_filter_bar.html`). En mode `server` les options
    # DOIVENT être déclarées : le DOM ne porte qu'une page, la brique ne peut donc pas les
    # dériver comme elle le fait sur les catalogues.
    repartition = compter_par_app(request.user)
    facettes = [
        {'cle': 'app', 'label': 'Application', 'tous': 'Toutes',
         'options': {row['app']: f"{row['label'] or row['app']} ({row['total']})" for row in repartition}, 'valeur': app},
        {'cle': 'statut', 'label': 'État', 'tous': STATUTS['all'],
         'options': {c: l for c, l in STATUTS.items() if c != 'all'}, 'valeur': statut},
    ]

    def at(start):
        kept = [(name, value) for name, value in (('app', app), ('q', q), *(('also', text) for text in also)) if value]
        return '?' + urlencode([*kept, ('offset', start)])

    return render(request, 'common/journal.html', {
        'page': page,
        'total': total,
        'held': sum(row['total'] for row in repartition),
        'tri': tri,
        'q': q,
        'list_mode': 'server',
        'facets': facettes,
        'sort_options': list(TRIS.items()),
        'sort_value': tri,
        'placeholder': 'Rechercher dans mon journal…',
        # L'état et le tri sont retenus en session : « Réinitialiser » les redemande, sinon ils reviendraient.
        'url_reset': '?statut=all&sort=recent',
        'repartition': repartition,
        'debut': offset + 1 if page else 0,
        'fin': offset + len(page),
        'precedent': at(max(0, offset - limite)) if offset else '',
        'suivant': at(offset + limite) if offset + limite < total else '',
        # La card cliquée au volet (aperçu + fiche) ; son action vit sur la card (→) : ni
        # Paramètres ni Actions, qui restaient des cadres vides (2026-10-18).
        'volet': volet(parametres=False, actions=False),
    })


def _calendar_range(request, default_days_back=31, default_days_ahead=31, max_days=400):
    """Fenêtre `[start, end)` lue de la requête (FullCalendar envoie `start`/`end` en ISO 8601) —
    la décision est celle du service (`calendar.calendar_window`), que l'assistant lit aussi."""
    from .services.calendar import calendar_window
    return calendar_window(request.GET.get('start'), request.GET.get('end'),
                           days_back=default_days_back, days_ahead=default_days_ahead,
                           max_days=max_days)


@login_required
def calendar_view(request):
    """Calendrier de l'utilisateur — `WAMA_MEMORY.md §9bis.1`.

    La MÊME activité que le journal, sur l'axe du temps : la page ne porte aucune donnée, elle
    charge ses événements par `calendar_events` à chaque changement de fenêtre.
    """
    from .app_registry import app_identity
    from .services.calendar import MAINTENANCE_COLOR, nature_labels
    from .services.journal import STATUTS, compter_par_app

    legend = [{'app': row['app'], 'label': row['label'], 'color': app_identity(row['app'])['color']}
              for row in compter_par_app(request.user)]
    # Barre de filtrage COMMUNE (`common/_filter_bar.html`) en cible VIVANTE : le calendrier
    # redessine ses événements à chaque vue, les facettes sont donc DÉCLARÉES — les mêmes
    # valeurs que les `data-f-*` posés par `wama-calendar.js`. Les états sont ceux du journal.
    facets = [
        {'cle': 'app', 'label': 'Application', 'tous': 'Toutes les applications',
         'options': {row['app']: row['label'] for row in legend}},
        {'cle': 'nature', 'label': 'Nature', 'tous': 'Tout', 'options': nature_labels()},
        {'cle': 'statut', 'label': 'État', 'tous': STATUTS['all'],
         'options': {k: v for k, v in STATUTS.items() if k != 'all'}},
    ]
    return render(request, 'common/calendar.html', {
        'legend': legend,
        'facets': facets, 'sort_options': (), 'placeholder': 'Rechercher dans mon calendrier…',
        'list_target': '#wama-calendar .fc-event', 'list_scope': '#wama-calendar', 'live_list': True,
        'maintenance_color': MAINTENANCE_COLOR,
        # La card de l'élément cliqué (aperçu + fiche) et l'action « ouvrir dans l'app », comme
        # le journal ; aucun réglage ne s'édite ici (2026-10-18).
        'volet': volet(parametres=False),
    })


@login_required
@require_GET
def calendar_events(request):
    """Événements de `[start, end)` au format FullCalendar. `maintenance=0` masque la couche de
    l'instance (tâches planifiées de WAMA, dont les fenêtres réservées aux tests nocturnes)."""
    from .services.calendar import events_for

    start, end = _calendar_range(request)
    with_maintenance = request.GET.get('maintenance', '1') != '0'
    events = events_for(request.user, start, end, with_maintenance=with_maintenance)
    return JsonResponse([e.as_fullcalendar() for e in events], safe=False)


@login_required
@require_GET
def calendar_ics(request):
    """Export iCalendar de SON calendrier (90 jours passés, 30 à venir par défaut).

    Authentifié par la SESSION : c'est un téléchargement, pas un abonnement. Un flux auquel un
    client (Outlook, Thunderbird) s'abonne ne porte pas de cookie — il lui faut un jeton propre à
    l'utilisateur et RÉVOCABLE, donc une table : il arrive avec l'étape 3 (§9bis.1).
    """
    from django.http import HttpResponse

    from .services.calendar import events_for, to_ics

    start, end = _calendar_range(request, default_days_back=90, default_days_ahead=30)
    events = events_for(request.user, start, end,
                        with_maintenance=request.GET.get('maintenance', '1') != '0')
    response = HttpResponse(to_ics(events, host=request.get_host() or 'wama'),
                            content_type='text/calendar; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="wama-calendrier.ics"'
    return response


def _json_body(request):
    import json
    try:
        return json.loads(request.body or b'{}')
    except ValueError:
        return {}


def _action_json(action):
    """Une programmation, avec ses valeurs NOMMÉES PAR LE SCHÉMA (`when`, `at`) : la fenêtre
    « Modifier » les rend telles quelles par `WamaParams.render`."""
    from django.utils import timezone

    from .services.scheduled_actions import FIELD_AT, FIELD_WHEN, _action_key
    # `key` : la FILE de l'élément (`enhancer.audio`) — l'outil sert toutes celles de l'app.
    return {'id': action.pk, 'tool': action.tool, 'app': action.app, 'key': _action_key(action),
            'objectId': action.object_id, 'title': action.title,
            'runAt': action.run_at.isoformat(),
            'values': {FIELD_WHEN: action.placement,
                       FIELD_AT: timezone.localtime(action.run_at).strftime('%Y-%m-%dT%H:%M')}}


def _conflict_json(window):
    return {'title': window.title, 'start': window.start.isoformat(),
            'end': window.end.isoformat(), 'suggested': window.end.isoformat()}


@login_required
@require_POST
def schedule_create(request):
    """Programme le lancement d'une ou plusieurs cards (menu « Programmer… », ROUTE §10.6 13).

    Corps JSON : `{tool, key?, domain?, ids, when, at?}` — les noms du SCHÉMA (`schedule_params`),
    ceux d'une ligne de fichier batch ; `key` / `domain` : la file d'un domaine à modèle propre. Un placement manuel qui tombe dans une plage réservée ne crée rien :
    la réponse porte `conflict` (la plage, et sa fin proposée)."""
    from .services.scheduled_actions import ScheduleError, read_schedule, schedule_items

    data = _json_body(request)
    try:
        placement, requested = read_schedule(data)
        result = schedule_items(request.user, data.get('tool', ''), data.get('ids') or [],
                                placement, requested, key=str(data.get('key') or ''),
                                domain=str(data.get('domain') or ''))
    except ScheduleError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    if result['conflict'] is not None:
        return JsonResponse({'ok': False, 'conflict': _conflict_json(result['conflict'])})
    return JsonResponse({'ok': True, 'actions': [_action_json(a) for a in result['actions']]})


@login_required
@require_POST
def schedule_update(request, pk):
    from .services.scheduled_actions import ScheduleError, read_schedule, reschedule

    data = _json_body(request)
    try:
        placement, requested = read_schedule(data)
        result = reschedule(request.user, pk, placement, requested)
    except ScheduleError as e:
        return JsonResponse({'ok': False, 'error': str(e)}, status=400)
    if result['conflict'] is not None:
        return JsonResponse({'ok': False, 'conflict': _conflict_json(result['conflict'])})
    return JsonResponse({'ok': True, 'actions': [_action_json(result['action'])]})


@login_required
@require_POST
def schedule_cancel(request, pk):
    from .services.scheduled_actions import cancel
    return JsonResponse({'ok': cancel(request.user, pk)})


@login_required
@require_GET
def schedule_active(request):
    """Programmations actives de l'utilisateur (les pastilles des cards se posent d'après elles)
    et le SCHÉMA de la fenêtre « Programmer… » — une seule requête au chargement de la file."""
    from .services.global_queue import for_user, snapshot
    from .services.scheduled_actions import active_for, schedule_params
    from .utils.param_schema import schema_to_dicts

    # « Où en est ma tâche ? » (étape 4) : la place de SES éléments dans la file GPU globale,
    # le nombre de tâches devant eux et les heures prévues — la même lecture que le calendrier.
    entries = snapshot()
    return JsonResponse({'actions': [_action_json(a) for a in active_for(request.user)],
                         'schema': schema_to_dicts(schedule_params()),
                         'queue': for_user(request.user, entries=entries),
                         'queueLength': len(entries)})


@login_required
@require_POST
def calendar_feed(request):
    """Crée — ou RÉGÉNÈRE (`regenerate=1`) — le jeton d'abonnement `.ics`. Régénérer tue l'ancien
    lien aussitôt : c'est la révocation."""
    import secrets

    from django.urls import reverse

    from .models import CalendarFeed

    feed = CalendarFeed.objects.filter(user=request.user).first()
    if feed is None or request.POST.get('regenerate') == '1':
        token = secrets.token_urlsafe(32)
        feed, _ = CalendarFeed.objects.update_or_create(user=request.user,
                                                        defaults={'token': token})
    url = request.build_absolute_uri(reverse('common:calendar_feed_ics', args=[feed.token]))
    return JsonResponse({'ok': True, 'url': url})


@require_GET
def calendar_feed_ics(request, token):
    """Le calendrier d'un utilisateur pour un client qui s'ABONNE : authentifié par le jeton, pas
    par la session. 90 jours passés, 60 à venir."""
    from datetime import timedelta

    from django.http import Http404, HttpResponse
    from django.utils import timezone

    from .models import CalendarFeed
    from .services.calendar import events_for, to_ics

    feed = CalendarFeed.objects.select_related('user').filter(token=token).first()
    if feed is None or not feed.user.is_active:
        raise Http404
    now = timezone.now()
    events = events_for(feed.user, now - timedelta(days=90), now + timedelta(days=60))
    return HttpResponse(to_ics(events, host=request.get_host() or 'wama'),
                        content_type='text/calendar; charset=utf-8')


@login_required
def notifications_view(request):
    """Les notifications DANS WAMA du compte connecté — `WAMA_COLLABORATION.md §2.3` et §5.3 :
    la liste, lu / non lu, ouverte depuis le badge de l'en-tête. Premier type d'événement posé
    le 2026-09-24 : l'arrêt d'un worker Celery et les traitements qu'il a interrompus."""
    from .models import Notification
    from .utils.notifications import FAMILY_OF_KIND
    items = list(Notification.objects.filter(recipient=request.user)[:200])
    for item in items:
        family = FAMILY_OF_KIND.get(item.kind)
        item.kind_label = family.label if family else 'Autres'
    return render(request, 'common/notifications.html', {
        'items': items,
        'unread_count': sum(1 for n in items if n.read_at is None),
        'facets': [{'cle': 'state', 'label': 'État', 'tous': 'Toutes'}, {'cle': 'kind', 'label': 'Nature', 'tous': 'Toutes'}],
        'sort_options': (('date:desc', 'Les plus récentes'), ('date:asc', 'Les plus anciennes')),
        'placeholder': 'Rechercher une notification…', 'volet': volet(medias=False, actions=False),
    })


@login_required
@require_POST
def notifications_mark_read(request):
    """Marque comme lues les notifications du compte (toutes, ou `id` si fourni), puis revient
    à la page — formulaire simple, aucune brique JS propre à cette page."""
    from django.shortcuts import redirect
    from django.utils import timezone

    from .models import Notification
    qs = Notification.objects.filter(recipient=request.user, read_at__isnull=True)
    ident = (request.POST.get('id') or '').strip()
    if ident.isdigit():
        qs = qs.filter(pk=int(ident))
    qs.update(read_at=timezone.now())
    return redirect('common:notifications')


@login_required
def notification_open(request, pk: int):
    """« Ouvrir » une notification (2026-10-07, remarque de Fabien : *« quand je clique sur
    Ouvrir, une notification devrait être marquée comme lue »*) — la marque lue, puis mène à son
    lien. Un lien qui sortirait de WAMA n'est pas suivi : retour à la page des notifications."""
    from django.shortcuts import get_object_or_404, redirect
    from django.utils import timezone
    from django.utils.http import url_has_allowed_host_and_scheme

    from .models import Notification
    note = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if note.read_at is None:
        note.read_at = timezone.now()
        note.save(update_fields=['read_at'])
    if note.url and url_has_allowed_host_and_scheme(note.url, allowed_hosts={request.get_host()},
                                                     require_https=request.is_secure()):
        return redirect(note.url)
    return redirect('common:notifications')


# ── RAG : les SURFACES du geste (jalon 14, WAMA_MEMORY.md §7ter) ─────────────────
# Rappel de la décision qui commande tout ce bloc (objection de Fabien, 2026-08-21) :
# l'entrée au RAG est un GESTE EXPLICITE de l'utilisateur, jamais un balayage. Le premier
# balayage a écrit 939 fragments sans que personne n'ait rien demandé ; il a été purgé.
# Ces vues sont donc les SEULES portes d'écriture, et chacune part d'un clic.
#
# ⚠ PLACEMENT (tranché ici, 2026-08-22) : le geste vit dans l'INSPECTEUR, pas sur les cards
# des apps. L'inspecteur est global depuis le 20/08 et déjà nourri par `detail_registry`, qui
# porte `result_text`/`source_text` — donc AUCUNE ligne par app, et une app future obtient le
# geste le jour où elle enregistre son adapter de détail. C'est la même dérivation que le
# journal ; l'alternative (un bouton dans chaque gabarit de card) aurait été 10 portages à
# maintenir pour le même geste.

@login_required
@require_POST
def rag_ajouter(request):
    """Ajoute au RAG — LA porte d'écriture des surfaces, pour trois désignations :

      • un ÉLÉMENT d'app (`app` + `pk`) — inspecteur, menu « … » des cards ;
      • un FICHIER (`path`, chemin du gestionnaire de fichiers) — menu de l'arbre, 2026-10-14 ;
      • une PAGE WEB (`url`) — « Mon RAG », 2026-11-26.

    La CARD d'entrée de « Mon RAG » en poste plusieurs d'un coup (`_rag_card_sources`). Les gestes
    vivent dans la brique (`memory.index.add_source_to_rag` / `add_sources_to_rag`), que le Studio
    appelle aussi — l'assistant a un outil par geste : cette vue ne fait que lire la requête et rendre
    le code HTTP du refus. `niveau` / `org_unit` / `project` sont optionnels — défauts du profil sinon.
    """
    from .memory.index import add_source_to_rag

    where = {'level': request.POST.get('niveau') or '', 'org_unit': request.POST.get('org_unit') or '',
             'project': request.POST.get('project') or ''}
    path = (request.POST.get('path') or '').strip()
    url = (request.POST.get('url') or '').strip()
    card = _rag_card_sources(request, url)
    if card is not None:
        return _rag_card_add(request.user, card, **where)
    if url:
        source = {'url': url}
    elif path:
        source = {'path': path}
    else:
        app_name = (request.POST.get('app') or '').strip()
        try:
            pk = int(request.POST.get('pk') or 0)
        except (TypeError, ValueError):
            pk = 0
        if not app_name or not pk:
            return JsonResponse({'erreur': 'app et pk requis (ou path, ou url)'}, status=400)
        source = {'item': (app_name, pk)}
    res = add_source_to_rag(request.user, source, **where)
    status = res.pop('status', 200)
    return JsonResponse(res, status=status)


def _rag_card_sources(request, url=''):
    """Ce que la CARD d'entrée de « Mon RAG » poste (2026-12-02) — sous l'id de son port, que
    déclare le nœud « Ajouter au RAG » (`BuiltinNode.card_ports`) : le texte saisi, les fichiers
    téléversés, les fichiers désignés (médiathèque, gestionnaire), et l'adresse `url` — la liste des
    SOURCES au vocabulaire de `memory.index.add_sources_to_rag`, ou None quand rien n'est posté sous
    ce port (les autres désignations : élément, chemin, page)."""
    from .manifests.builtin.pipeline import builtin_node
    from .utils.media_paths import ReceivedInput, designation_field

    node = builtin_node('rag_output')
    port = next((p['id'] for p in (node.card_ports() if node else [])), '')
    if not port:
        return None
    text = (request.POST.get(port) or '').strip()
    uploads = request.FILES.getlist(port)
    paths = [p.strip() for p in request.POST.getlist(designation_field(port)) if p.strip()]
    if not (text or uploads or paths) and port not in request.POST:
        return None
    return ([{'text': text}] if text else []) + [{'upload': ReceivedInput(f.name, f)} for f in uploads] \
        + [{'path': p} for p in paths] + ([{'url': url}] if url else [])


def _rag_card_add(user, sources, **where):
    """Chaque source de la card devient un document du RAG, par les gestes de `memory.index`
    (`add_sources_to_rag`) — ceux du menu, de l'arbre et du Studio. Réponse : `{'added': [...]}`
    (fragments, niveau, ce qui est entré), plus `error` quand rien n'est entré (le contrat de réponse de l'ajout d'une card,
    `WamaApp.addToQueue`) ; un refus partiel se dit dans `warning`."""
    from .memory.index import add_sources_to_rag

    if not sources:
        return JsonResponse({'error': "Rien à ajouter : saisissez un texte, déposez un document "
                                      "ou donnez l'adresse d'une page."}, status=400)
    res = add_sources_to_rag(user, sources, **where)
    if not res['added']:
        return JsonResponse({'error': ' ; '.join(res['rejected'])}, status=res['status'])
    body = {'added': res['added']}
    if res['rejected']:
        body['warning'] = 'Non ajouté — ' + ' ; '.join(res['rejected'])
    return JsonResponse(body)


@login_required
@require_GET
def rag_documents(request):
    """« Depuis mon RAG » (2026-12-02) : les documents que le compte peut choisir comme CONTEXTE
    d'une card (`index.pickable_rag` — les siens et ceux qu'on lui a partagés), ou, avec `pk`, le
    texte de l'un d'eux (`index.rag_document_text`) — que la card range dans son port de contexte
    comme un fichier `.txt` (`wama-rag-pick.js`). Un document que le compte ne voit pas rend 404,
    comme un absent."""
    from .memory.index import pickable_rag, rag_document_text

    pk = request.GET.get('pk')
    if pk is None:
        return JsonResponse({'documents': pickable_rag(request.user)})
    document = rag_document_text(request.user, pk)
    if document is None:
        return JsonResponse({'error': 'Document introuvable.'}, status=404)
    return JsonResponse(document)


@login_required
@require_POST
def document_text(request):
    """Le TEXTE d'un document, lu par le lecteur commun (`document_text.read_text`, ses formats
    `READABLE_EXTS`) — ce que la cellule de SAISIE d'une card y verse quand on y dépose un document
    (`wama-input-slots.js`, 2026-12-15) : une CONSIGNE, ou un contenu que l'app ne prend qu'en
    saisie (`app_registry.typed_only`). Un contenu qui se VERSE garde son document, sans passer ici.

    `file` : un fichier envoyé ; `media_path` : un fichier du serveur, par la désignation commune
    (`designated_source` : confinement, existence ET lisibilité pour CE compte). Monté de
    l'avatarizer (`avatarizer:extract_text`, son seul consommateur, `REMOVAL_LEDGER R300`)."""
    import os
    import tempfile
    from pathlib import Path

    from .utils.document_text import READABLE_EXTS, read_text
    from .utils.media_paths import InputRefused, designated_source

    def refused(name):
        ext = os.path.splitext(name or '')[1].lower()
        if ext in READABLE_EXTS:
            return None
        formats = ', '.join(e.lstrip('.') for e in READABLE_EXTS)
        return JsonResponse({'error': f"Format non lu comme texte : {ext or '(aucun)'} — {formats}"},
                            status=400)

    media_path = (request.POST.get('media_path') or '').strip()
    if media_path:
        try:
            target, _ = designated_source(media_path, request.user)
        except InputRefused:
            return JsonResponse({'error': 'Fichier introuvable ou accès refusé.'}, status=403)
        answer = refused(str(target))
        if answer:
            return answer
        try:
            return JsonResponse({'text': read_text(str(Path(target)))})
        except ValueError as exc:
            return JsonResponse({'error': str(exc)}, status=400)

    upload = request.FILES.get('file')
    if not upload:
        return JsonResponse({'error': 'Aucun fichier fourni.'}, status=400)
    answer = refused(upload.name)
    if answer:
        return answer
    with tempfile.NamedTemporaryFile(suffix=os.path.splitext(upload.name)[1].lower(), delete=False) as tmp:
        for chunk in upload.chunks():
            tmp.write(chunk)
        tmp_path = tmp.name
    try:
        return JsonResponse({'text': read_text(tmp_path)})
    except ValueError as exc:
        return JsonResponse({'error': str(exc)}, status=400)
    finally:
        os.unlink(tmp_path)


@login_required
@require_http_methods(['GET', 'POST'])
def rag_level(request):
    """Le NIVEAU d'un document du RAG — le lire et le changer à la même adresse.

    GET (2026-12-08) : les niveaux que le compte peut offrir et celui du document, s'il est déjà
    au RAG (`memory.index.rag_levels`) — ce que lit le sous-menu « Ajouter au RAG ▸ » du menu « … »,
    de l'arbre de fichiers et des lignes de « Mon RAG ». Le document se désigne comme à l'ajout :
    `source_id`, un élément (`app` + `pk`) ou un fichier (`path`).
    POST : change le niveau (`source_id`, `niveau`, `org_unit`, `project`). Le geste vit dans la
    brique (`memory.index.set_rag_level`), que l'outil de l'assistant appelle aussi."""
    from .memory.index import path_source_id, rag_levels, set_rag_level

    if request.method == 'GET':
        source_id = (request.GET.get('source_id') or '').strip()
        app_name, pk = (request.GET.get('app') or '').strip(), (request.GET.get('pk') or '').strip()
        if not source_id and app_name and pk:
            source_id = f'{app_name}:{pk}'
        elif not source_id and request.GET.get('path'):
            source_id = path_source_id(request.user, request.GET['path'])
        return JsonResponse(rag_levels(request.user, source_id))
    res = set_rag_level(request.user, request.POST.get('source_id') or '',
                        level=(request.POST.get('niveau') or '').strip(),
                        org_unit=request.POST.get('org_unit') or '',
                        project=request.POST.get('project') or '')
    status = res.pop('status', 200)
    return JsonResponse(res, status=status)


@login_required
@require_POST
def rag_retirer(request):
    """Retire un document du RAG. Le pendant du geste d'ajout — condition posée dès l'objection :
    ce qui entre par un geste doit pouvoir sortir par un geste. Plusieurs `source_id` d'un coup : la
    confirmation d'un retrait qui propose de les retirer aussi (2026-12-25). `retires` : les
    FRAGMENTS supprimés (`remove_from_rag`) ; `documents` : les documents du compte retirés — ce
    que la page annonce."""
    from .memory.index import remove_from_rag
    from .models import RagChunk, RagDocument

    sources = [s.strip() for s in request.POST.getlist('source_id') if s.strip()]
    if not sources:
        return JsonResponse({'erreur': 'source_id requis'}, status=400)
    owned = (set(RagDocument.objects.filter(user=request.user, source_id__in=sources)
                 .values_list('source_id', flat=True))
             | set(RagChunk.objects.filter(user=request.user, source_id__in=sources)
                   .values_list('source_id', flat=True).distinct()))
    return JsonResponse({'retires': sum(remove_from_rag(request.user, s) for s in sources),
                         'documents': len(owned)})


@login_required
@require_POST
def rag_reindex(request):
    """« Vectoriser maintenant » (2026-10-16, décision de Fabien) : les vecteurs qui manquent aux
    documents et souvenirs du COMPTE, calculés par la tâche commune (`common.reindex_memory`, file
    GPU, derrière tout traitement) — jamais dans la requête (`WAMA_MEMORY §5bis`). Revient à la
    page avec ce qui a été fait : formulaire simple, comme le marquage des notifications."""
    from django.contrib import messages
    from django.shortcuts import redirect

    from .tasks import reindex_memory_task

    reindex_memory_task.delay(user_id=request.user.pk)
    messages.info(request, "Vectorisation demandée : elle passe dès que la carte graphique est "
                           "libre. Rechargez la page dans quelques instants.")
    return redirect('common:rag')


@login_required
@require_POST
def rag_preference(request):
    """Enregistre les niveaux RAPPELÉS par défaut (le profil).

    Le rappel accepte l'ensemble VIDE — « ne rien utiliser » est un choix légitime, pas une valeur
    manquante (d'où le marqueur explicite plutôt qu'une liste absente, qu'on ne saurait pas
    distinguer d'un formulaire incomplet). Le niveau de mes AJOUTS ne se règle plus ici : il se
    choisit au geste, privé sans choix (2026-12-08, `index.gesture_level`, `REMOVAL_LEDGER R292`)."""
    from .memory.store import NIVEAUX_RAG

    prof = getattr(request.user, 'profile', None)
    if prof is None:
        return JsonResponse({'erreur': 'profil introuvable'}, status=400)

    champs = []
    if request.POST.get('rappel_soumis'):
        choisis = [n for n in request.POST.getlist('niveaux_rappel') if n in NIVEAUX_RAG]
        prof.rag_niveaux_rappel = choisis
        champs.append('rag_niveaux_rappel')

    # (L'unité CIBLE ne se règle plus : une personne n'a qu'une unité, sa principale —
    # `profile_org_codes`, `REMOVAL_LEDGER R251`.)
    if champs:
        prof.save(update_fields=champs)
    return JsonResponse({'niveaux_rappel': prof.rag_niveaux_rappel})


@login_required
def rag_view(request):
    """« Mon RAG » — page de gestion : ce que J'AI ajouté, à quel niveau, et le retrait.

    Sœur du journal, et volontairement à côté de lui dans le menu : le journal montre ce que
    l'utilisateur a FAIT, cette page ce qu'il a CONFIÉ à l'IA. Elle est la seule vue où l'on
    voit d'un coup l'étendue de ce partage — c'est ce qui rend le consentement vérifiable, et
    pas seulement demandé une fois au moment du clic.
    """
    from .app_registry import app_identity
    from .manifests.ownership import PROVENANCE_GROUPS, provenance_facet
    from .memory.index import SOURCE_ORIGINS, list_rag, list_received_rag, rag_levels
    from .memory.store import NIVEAUX_RAG
    from .models import RagDocument
    from .services.sharing import instance_registry
    from .services.calendar import next_occurrence
    from .services.journal import TRIS, app_queue_url
    from .utils.reference_comprehension import TEXT_DOCUMENT_EXTS

    LIBELLE = {'user': 'Mon RAG (privé)', 'unit': "RAG d'unité",
               'project': 'RAG du projet', 'public': 'Public'}

    docs, recus = list_rag(request.user), list_received_rag(request.user)

    for d in docs:
        # `source_id` = `<app>:<pk>` pour un élément d'app ; `file:…` pour un fichier (son chemin
        # est le `source_ref`, affiché tel quel) ; `adhoc:…` sinon.
        app_id, _, pk = (d['source_id'] or '').partition(':')
        # Le nom et la page de l'app : son identité commune. La page lisait une clé `name` qu'aucune
        # entrée du catalogue ne porte — elle affichait la CLÉ de toutes les apps (2026-10-16).
        identity = app_identity(app_id)
        d['app'] = app_id if identity['declared'] else ''
        d['app_libelle'] = identity['label']
        # Le niveau, et sa CIBLE telle que la dit le partage commun (« LESCOT », « Projet X »).
        d['niveau_libelle'] = LIBELLE.get(d['niveau'], d['niveau']) + (
            f" — {d['scope']}" if d['scope'] and d['niveau'] in ('unit', 'project') else '')
        # `vectorises < fragments` = un reindex reste dû : on l'AFFICHE au lieu de le taire,
        # sinon un document ajouté semble actif alors qu'aucun rappel sémantique ne le trouve.
        d['en_attente'] = d['vectorises'] < d['fragments']
        d['url_item'] = app_queue_url(app_id) if identity['declared'] else ''
        d['item_pk'] = pk
        # D'où vient le document — ce que le volet en dit (2026-11-26).
        d['origine'] = SOURCE_ORIGINS.get(app_id) or (identity['label'] if identity['declared'] else '')

    prof = getattr(request.user, 'profile', None)
    # Le NIVEAU de ce qui entre par la card : la liste du sous-menu du geste (`rag_levels`), le RAG
    # privé présélectionné — le niveau d'un geste qui n'en choisit pas (`gesture_level`, 2026-12-08).
    entry_levels = rag_levels(request.user)['levels']
    # NULL = jamais choisi ⇒ on présente TOUS les niveaux cochés, ce qui est le comportement
    # réel (rien n'est filtré). Cocher/décocher devient alors un choix explicite, et la liste
    # vide — « ne rien rappeler » — reste atteignable en décochant tout.
    brut = getattr(prof, 'rag_niveaux_rappel', None) if prof else None
    rappel = list(NIVEAUX_RAG) if brut is None else list(brut)
    # Le niveau et l'origine se lisent des tuiles : la liste se réécrit après un geste, leurs valeurs la suivent.
    held = [group for group, rows in (('mine', docs), ('shared', recus)) if rows]
    facets = [provenance_facet(PROVENANCE_GROUPS[group] for group in held),
              {'cle': 'niveau', 'label': 'Niveau', 'tous': 'Tous'}, {'cle': 'origine', 'label': 'Origine', 'tous': 'Toutes'}]

    return render(request, 'common/rag.html', {
        'docs': docs,
        'total': len(docs),
        'fragments': sum(d['fragments'] for d in docs),
        'en_attente': sum(1 for d in docs if d['en_attente']),
        # Quand passe le lot de vectorisation : lu du planificateur, jamais écrit au gabarit
        # (la page promettait « le prochain lot » alors qu'aucun n'était planifié).
        'next_reindex': next_occurrence('memory-reindex-nightly'),
        'mine_group': PROVENANCE_GROUPS['mine'], 'shared_group': PROVENANCE_GROUPS['shared'],
        'facets': facets, 'q': (request.GET.get('q') or '').strip(), 'live_list': True, 'can_add': True,
        'placeholder': 'Rechercher un document…',
        'sort_options': [('date:desc', TRIS['recent']), ('date:asc', TRIS['oldest']), ('name:asc', TRIS['name']),
                         ('fragments:desc', 'Le plus de fragments')],
        'entry_levels': entry_levels,
        'entry_level': 'private',
        'niveaux_rappel': [(n, LIBELLE[n], n in rappel) for n in NIVEAUX_RAG],
        # La surface de partage d'un document : la clé du registre qui le déclare (aucune modale
        # si le registre n'est pas chargé).
        'share_surface': getattr(instance_registry(RagDocument), 'key', ''),
        # Ce qu'on m'a partagé : un partage se CONSTATE aussi chez qui le reçoit.
        'recus': recus,
        # Les documents que la card prend : ceux dont le texte se lit tel quel, la règle de
        # l'ajout (`reference_comprehension.TEXT_DOCUMENT_EXTS`), jamais une liste écrite ici.
        'entry_formats': ' · '.join(sorted(ext.lstrip('.').upper() for ext in TEXT_DOCUMENT_EXTS)),
        # « Mon RAG » : liste de documents, tout est dans le corps (WAMA_VOLETS §2).
        'volet': volet(medias=False, actions=False),
    })


@login_required
def memories_view(request):
    """« Mes souvenirs » — la page JUMELLE de « Mon RAG » (13ᵉ registre, 2026-09-09).

    Le fragment (`RagChunk`) avait sa page ; le souvenir (`MemoryItem`) n'en avait aucune, alors
    qu'ils héritent des mêmes mixins et partagent un seul `recall()`. Son seul accès était
    `memory_recall` — l'assistant, en langage naturel : impossible de LISTER ce que WAMA retient.

    Deux listes, deux questions distinctes (cf. `store.list_memories`) :
      • ACTIFS — exactement ce que `recall()` rendrait, par réutilisation de `_visible_memory` ;
      • FILE DE REVUE — les non approuvés, que la gouvernance cache au rappel (`WAMA_MEMORY §6`) :
        ce que CE compte peut valider (`store.review_queue`) — ses souvenirs privés (2026-11-28),
        et pour un administrateur ce qui est partagé ou porté au commun, jamais le souvenir privé
        d'un autre compte (2026-12-01).

    La page ne CRÉE rien ; elle valide par `memories_approve`.
    """
    from .manifests.ownership import PROVENANCE_GROUPS, provenance_facet
    from .memory.store import list_memories
    from .services.journal import TRIS

    actifs = list_memories(request.user)
    from wama.accounts.permissions import is_admin_tier
    reviewer = is_admin_tier(request.user)     # LA définition d'administrateur (2026-10-21)
    attente = list_memories(request.user, en_attente=True)

    from .models import MemoryItem
    kinds = {MemoryItem.KIND_SEMANTIC: 'Fait', MemoryItem.KIND_EPISODIC: 'Événement',
             MemoryItem.KIND_PROCEDURAL: 'Procédure'}
    tones = {MemoryItem.KIND_SEMANTIC: 'blue', MemoryItem.KIND_EPISODIC: 'purple', MemoryItem.KIND_PROCEDURAL: 'green'}

    # Libellé résolu ICI : aucun filtre de gabarit n'est enregistré dans ce dépôt (vérifié —
    # `templatetags/` ne déclare que des tags), donc un `dict|lookup:clé` en gabarit n'existe
    # pas. Le résoudre côté vue est la voie du dépôt, pas un contournement.
    #
    # ⚠ PROPRIÉTAIRE ET PORTÉE dans la liste ACTIVE (ajoutés le 2026-09-09, relevé de Fabien).
    # La page s'appelle « Mes souvenirs » mais `_visible_memory` rend AUSSI ce qui est partagé
    # à mon unité ou publié par d'autres : taire à qui appartient une ligne laissait croire que
    # tout venait de moi. Et un souvenir de PLATEFORME n'a aucun propriétaire (`user=NULL`) —
    # c'est un état légitime, qui doit se lire comme tel et non comme une donnée manquante.
    # La portée se dit comme sur la pastille d'une card, par sa CIBLE (`store` : `scope_label`),
    # et « Privé » au libellé du partage commun (`sharing.PORTEES`) — des libellés recopiés ici
    # jusqu'au 2026-12-07.
    from .models import ScopedVisibility
    from .services.sharing import PORTEES
    active, waiting = 'Actif', 'À valider'
    souvenirs = [{**s, 'en_attente': pending, 'etat': waiting if pending else active}
                 for rows, pending in ((actifs, False), (attente, True)) for s in rows]
    for s in souvenirs:
        s['kind_libelle'] = kinds.get(s['kind'], s['kind'])
        s['tone'] = tones.get(s['kind'], 'grey')
        s['portee_libelle'] = s['portee'] or PORTEES[ScopedVisibility.VIS_PRIVATE]
        s['est_mien'] = bool(s['proprietaire']) and s['proprietaire'] == request.user.username
        s['proprietaire_libelle'] = (
            'moi' if s['est_mien']
            else (s['proprietaire'] or 'la plateforme (aucun propriétaire)'))
        s['group'] = PROVENANCE_GROUPS['mine' if s['est_mien'] else 'shared' if s['proprietaire'] else 'system']

    # Unités proposables comme PORTÉE à la validation. Toutes, pas celles du relecteur : il
    # arbitre pour des souvenirs de PLATEFORME (`user=NULL`), qui ne dépendent d'aucun profil.
    # ⚠ Le champ est `unit_type`, pas `type` (mesuré — un `u.type` lève).
    unites = []
    if reviewer:
        from .models import OrgUnit
        unites = [{'id': u.id, 'nom': u.name or u.code} for u in OrgUnit.objects.order_by('name')]

    return render(request, 'common/memories.html', {
        'souvenirs': souvenirs,
        'attente': attente,
        'unites': unites,
        'total': len(actifs),
        'sans_vecteur': sum(1 for s in actifs if s['sans_vecteur']),
        'facets': [{'cle': 'etat', 'label': 'État', 'tous': 'Tous',
                    'options': {state: state for state in (active, waiting) if any(s['etat'] == state for s in souvenirs)}},
                   {'cle': 'nature', 'label': 'Nature', 'tous': 'Toutes', 'options': {kind: kind for kind in kinds.values()}},
                   provenance_facet(s['group'] for s in souvenirs)],
        'q': (request.GET.get('q') or '').strip(), 'placeholder': 'Rechercher un souvenir…',
        'sort_options': [('order:asc', "Les actifs d'abord"), ('date:desc', TRIS['recent']), ('date:asc', TRIS['oldest']),
                         ('name:asc', TRIS['name'])],
        'est_staff': reviewer,
        # Même volet réduit que ses sœurs catalogues (`tests_inspecteur_registre`).
        'volet': volet(medias=False, actions=False),
    })


@login_required
@require_POST
def memories_approve(request):
    """Valide UN souvenir de la file de revue — le geste que `WAMA_MEMORY §6` exigeait.

    Un compte ne valide que ce que SA file porte (`store.review_queue`) : son souvenir PRIVÉ, qui
    reste privé, et pour un administrateur ce qui est partagé ou porté au commun — le souvenir
    privé d'un autre compte est introuvable pour tous, administrateur compris (2026-12-01), et
    le partage reste une validation d'administrateur (`store.approve` le refuse).

    ⚠ `visibility` est demandée DANS LE MÊME APPEL, jamais après : approuver un souvenir
    `user=NULL` + `private` (les 25 importés de `memory.json`) ne le rend visible à personne —
    le relecteur croirait avoir agi. Le geste est « je valide ET je décide de la portée ».
    """
    from .memory.store import approve, review_queue

    from wama.accounts.permissions import is_admin_tier

    try:
        pk = int(request.POST.get('id') or 0)
    except (TypeError, ValueError):
        return JsonResponse({'erreur': 'id invalide'}, status=400)

    item = review_queue(request.user).filter(pk=pk).first()
    if item is None:
        return JsonResponse({'erreur': 'souvenir introuvable ou déjà approuvé'}, status=404)

    visibilite = (request.POST.get('visibility') or '').strip() or None
    unite = None
    if visibilite == 'unit':
        from .models import OrgUnit
        unite = OrgUnit.objects.filter(pk=request.POST.get('org_unit') or 0).first()
        if unite is None:
            return JsonResponse({'erreur': "visibilité « unité » sans unité valide"}, status=400)

    resultat = approve(item, par=request.user, visibility=visibilite, scope_org_unit=unite)
    if resultat is None and not is_admin_tier(request.user):
        return JsonResponse({'erreur': "partager un souvenir se valide par un administrateur"},
                            status=403)
    if resultat is None:
        return JsonResponse({'erreur': 'approbation refusée'}, status=400)
    return JsonResponse({'approuve': resultat.pk, 'visibilite': resultat.visibility})


@login_required
@require_POST
def memories_reject(request):
    """REJETTE un souvenir de la file de revue (2026-12-01, E2 — `WAMA_HARNESS §9`) : sans ce
    geste, une proposition de fin d'échange dont on ne veut pas restait « À valider » pour
    toujours. La même file que la validation (`store.review_queue`) dit ce qu'un compte peut
    rejeter ; le souvenir est INVALIDÉ (`store.forget`), jamais effacé — il ne sera ni rappelé ni
    reproposé (`thread_proposals` montre au modèle aussi ce qui a été rejeté)."""
    from .memory.store import forget, review_queue

    try:
        pk = int(request.POST.get('id') or 0)
    except (TypeError, ValueError):
        return JsonResponse({'erreur': 'id invalide'}, status=400)
    item = review_queue(request.user).filter(pk=pk).first()
    if item is None:
        return JsonResponse({'erreur': 'souvenir introuvable ou déjà traité'}, status=404)
    forget(item, reason=f"rejeté par {request.user.get_username()}")
    return JsonResponse({'rejete': item.pk})


# ── Brique À-propos / Aide (2026-08-11) ──────────────────────────────────────────
# L'À-propos et l'Aide sont des ONGLETS du gabarit commun (`app_modern_base.html`,
# blocs `about_content`/`help_content` auto-remplis d'APP_CATALOG via le context
# processor). Les routes `/about/` et `/help/` de chaque app REDIRIGENT vers l'onglet
# (ancre ouverte par `wama-app-base.js`) : une page à part dupliquerait la page d'app.
# Avant cette brique, 12 CBV locales pointaient des templates INEXISTANTS (500 mesuré
# sur 9 apps / 10 le 2026-08-11 — seul converter, qui re-rendait sa base, répondait).
class AppTabRedirectView(RedirectView):
    """Redirige `/<app>/about|help/` vers l'index de l'app, ancré sur l'onglet.

    `app_id` : explicite via `as_view(app_id='imager')`, sinon dérivé du 1er segment
    du path (même convention que `app_id_for_path` / le context processor).
    """
    permanent = False
    tab = ''                 # l'onglet déclaré (`navigation.APP_PAGE_TABS`), posé par les sous-classes
    app_id = None

    def get_redirect_url(self, *args, **kwargs):
        from django.urls import reverse
        from .app_registry import app_identity
        app_id = self.app_id or (self.request.path.split('/') + [''])[1]
        url_name = app_identity(app_id)['url_name']
        if not url_name:
            return '/'
        from wama.common.services.navigation import page_tab, tab_url
        return tab_url(reverse(url_name), page_tab(self.tab))


class AppAboutView(AppTabRedirectView):
    tab = 'about'


class AppHelpView(AppTabRedirectView):
    tab = 'help'


@login_required
def app_about_models(request, app_id: str):
    """Fragment de l'onglet « À propos » : les modèles des selects de catalogue de l'app et les
    publications que leurs auteurs y rattachent (`services/model_publications`). Chargé par le
    gabarit commun à l'ouverture de l'onglet — pas au rendu de chaque page d'app."""
    from django.http import Http404
    from django.shortcuts import render

    from wama.model_manager.models import ModelSource

    from .app_registry import APP_CATALOG
    from .services.model_publications import app_models

    # Une app du catalogue, ou une app qui DÉCLARE des modèles sans y figurer (monde Lab).
    if app_id not in APP_CATALOG and app_id not in ModelSource.values:
        raise Http404
    return render(request, 'common/_about_models.html', {'groups': app_models(app_id)})


def _closed_app(user, app_id: str) -> bool:
    """L'app est-elle GARDÉE (catalogue, Lab, bac à sable) et fermée à `user` ?"""
    from wama.accounts.permissions import accessible, all_gated_apps
    from .app_registry import APP_CATALOG
    return (app_id in APP_CATALOG or app_id in all_gated_apps()) and not accessible(user, 'app', app_id)


@login_required
def app_about(request, app_id: str):
    """L'onglet « À propos » entier (2026-11-02, `common/app_about.py`) : ce que l'app DÉCLARE (ce
    qu'elle fait, ses pages propres) et ce qui se DÉRIVE — ses moteurs actuels, entrées, sorties,
    capacités, son origine (WAMA, ou le bac à sable et ses développeurs) — puis ses modèles et
    leurs publications. Chargé à l'ouverture de l'onglet, comme l'était la seule section des
    modèles : le rendu d'une page d'app n'interroge pas le catalogue pour un onglet caché."""
    from django.http import Http404
    from django.shortcuts import render

    from wama.model_manager.models import ModelSource

    from .app_about import ABOUT, about_facts
    from .app_registry import APP_CATALOG
    from .services.model_publications import app_models

    if app_id not in APP_CATALOG and app_id not in ModelSource.values and app_id not in ABOUT:
        raise Http404
    # Une app gardée garde son droit : l'« À propos » d'une app fermée n'est pas lisible.
    if _closed_app(request.user, app_id):
        raise Http404
    # La page d'une app à plusieurs domaines est celle d'UN domaine (`navigation.page_domain` :
    # l'adresse, sinon le compte) : son À propos ne montre que ce domaine.
    from .services.navigation import page_domain
    domain = (page_domain(request, app_id) or {}).get('current')
    groups = app_models(app_id, domain=domain)
    return render(request, 'common/_app_about.html',
                  {'about': about_facts(app_id, groups, domain=domain), 'groups': groups})


@login_required
def app_help(request, app_id: str):
    """L'onglet « Aide » (2026-11-02, `common/app_about.py`) : les gestes communs, ceux que les
    capacités déclarées ajoutent, et l'aide PROPRE que l'app déclare. Même garde que l'À-propos."""
    from django.http import Http404
    from django.shortcuts import render

    from .app_about import ABOUT, help_facts
    from .app_registry import APP_CATALOG

    if app_id not in APP_CATALOG and app_id not in ABOUT:
        raise Http404
    if _closed_app(request.user, app_id):
        raise Http404
    return render(request, 'common/_app_help.html', {'help': help_facts(app_id)})

@login_required
def api_partage(request, surface: str, nature: str, pk: int):
    """PARTAGE d'un élément ou d'un LOT de file — l'interface du mécanisme de visibilité (§7).

    GET  → les portées OFFRABLES par cet utilisateur + l'état courant de la cible.
    POST → applique la portée (`visibility`, `org_unit_id`, `project_id`).

    `surface` et non « app » : la clé est celle de `PreviewRegistry`, et l'enhancer en expose
    DEUX (`enhancer`, `enhancer.audio`) avec deux modèles distincts. Le front la lit sur la
    card elle-même (`data-preview-url` = `/common/preview/<surface>/<pk>/`, présent sur les 10
    gabarits de card du parc — mesuré) : c'est déjà l'idiome de l'inspecteur, qui en dérive
    l'URL de détail. Aucune déclaration nouvelle, et le cas de l'enhancer se distingue tout seul.

    `nature` ∈ {element, lot}. Le LOT est une cible de plein droit — « le batch est l'unité de
    partage » (imager/views.py:231) — et son partage DESCEND à ses éléments, là où le partage
    d'un élément REMONTE à son lot. Les deux sens sont des exigences, pas des commodités : le
    filtre de lecture s'applique aux deux niveaux, donc n'en écrire qu'un produit un partage
    qui ne montre rien.

    ⚠ La cible est cherchée DANS LE PÉRIMÈTRE DE L'UTILISATEUR (son champ propriétaire,
    `models.owner_field_of` : `user` d'une card, `owner` d'un élément de catalogue), donc un pk
    étranger rend 404 et non 403 : un 403 confirmerait l'existence de l'objet d'un autre. Le
    service revérifie la propriété — c'est son invariant, pas une redite : il est appelable
    ailleurs (commande de gestion prévue au §7.5).

    ⚠ Ce endpoint n'accorde AUCUN droit d'écriture (cf. `services/sharing`). Le partage est en
    lecture seule par construction ; l'escalade est le jalon S3 `AccessGrant`.
    """
    from django.shortcuts import get_object_or_404
    from wama.common.services.access_requests import AccessRequestRefused
    from wama.common.services.sharing import (ConsentRequired, RefusDePartage, etat, partager,
                                              partager_lot, shareable_model)
    from wama.common.utils.batch_common import batch_model_for_app

    if nature not in ('element', 'lot'):
        return JsonResponse({'error': f"nature inconnue : {nature}"}, status=404)

    # Une surface de file, ou une instance qui DÉCLARE la sienne — un document du RAG (`rag`,
    # 2026-12-01 : « le même geste de partage pour le RAG »).
    modele_element = shareable_model(surface)
    if modele_element is None:
        return JsonResponse({'error': f"surface inconnue : {surface}"}, status=404)

    if nature == 'lot':
        modele = batch_model_for_app(surface)
        if modele is None:
            return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
    else:
        modele = modele_element
    # Le propriétaire se lit au modèle (`owner_field_of` : `user` d'une card, `owner` d'un élément
    # de catalogue — cartographie du 2026-12-07, D1) ; une famille hors des files ne vise que SES
    # lignes (`family_rows` : plusieurs familles partagent le magasin des manifestes).
    from wama.common.models import owner_field_of
    from wama.common.registries import family_rows
    from wama.common.services.sharing import instance_registries
    family = instance_registries().get(surface) if nature == 'element' else None
    rows = family_rows(family) if family is not None else modele._default_manager.all()
    cible = get_object_or_404(rows, pk=pk, **{owner_field_of(modele): request.user})

    if request.method == 'GET':
        # `modes` (2026-10-03) : les modes DÉCLARÉS, la modale grise ceux qui n'existent pas encore.
        # Portées et modes : ceux que la famille déclare (`offered_scopes`, `offered_modes`, lus
        # sur l'élément pour un élément de famille) — toutes celles du compte pour une card.
        from wama.common.services.access_requests import _label
        from wama.common.services.sharing import offered_modes, offered_scopes
        declared = cible if family is not None else modele_element
        # `connected` (2026-12-22) : les entrées que le partage laisserait dans les dossiers connectés
        # du propriétaire — la modale propose alors de les copier dans WAMA.
        from wama.common.services.sharing import connected_inputs
        # `copies` (2026-12-24) : les copies faites par d'autres que « Effacer partout (RGPD)… »
        # emporterait, sa case cochée — la page les compte avant de demander.
        # `kept` (2026-12-27) : ce que son propriétaire en a tiré et garderait, à dire avant le geste.
        # `drawn` (même jour) : ces éléments-là, nommés — la case décochée qui les efface aussi.
        from wama.common.services.share_removal import erasure_copies, erasure_drawn, erasure_kept
        return JsonResponse({'ok': True, 'surface': surface, 'nature': nature, 'pk': pk,
                             'label': _label(cible), 'etat': etat(cible),
                             'connected': connected_inputs(cible, modele_element, nature),
                             'copies': erasure_copies(request.user, cible, modele_element),
                             'kept': erasure_kept(request.user, cible, modele_element),
                             'drawn': erasure_drawn(request.user, cible, modele_element),
                             'portees': offered_scopes(request.user, declared),
                             'modes': offered_modes(declared)})

    if request.method != 'POST':
        return JsonResponse({'error': 'méthode non autorisée'}, status=405)

    # `request.POST` et JAMAIS `request.body` : sur un POST multipart le flux est déjà consommé
    # par le middleware CSRF et `request.body` lève `RawPostDataException` — leçon payée deux
    # fois dans ce dépôt (`queue_manipulation.ids_from_request`).
    visibility = request.POST.get('visibility') or ''
    unite = request.POST.get('org_unit_id') or None
    projet = request.POST.get('project_id') or None
    # Le consentement VALIDÉ dans la modale (élément qui porte une personne, 2026-09-30).
    consent = request.POST.get('consent') == '1'
    # PARTAGE À UNE PERSONNE (2026-10-06) — mêmes coordonnées : `person` (identifiant ou e-mail,
    # résolu comme pour « Transférer à… ») + `mode` ; `revoke_person` (id) pour le retirer.
    from django.contrib.auth import get_user_model
    from wama.common.services.card_transfer import find_recipient
    from wama.common.services.sharing import (check_connected_copy, launch_connected_copy,
                                              share_with_person)
    copying = 0
    try:
        # La personne se trouve d'abord : une saisie fausse ne copie rien.
        recipient = (find_recipient(request.POST.get('person'), request.user)
                     if request.POST.get('person') else None)
        # COPIER DANS WAMA ce qui n'est que dans un dossier connecté, coché dans la modale (2026-12-22).
        # Chaque fichier doit se lire AVANT de partager (sinon le refus le nomme) ; la copie part en tâche
        # de fond une fois le partage fait (décision de Fabien du 2026-12-22) — un refus ne copie rien.
        if request.POST.get('copy_connected') == '1' and not request.POST.get('revoke_person'):
            copying = check_connected_copy(cible, modele_element, nature)
        if request.POST.get('cancel_request') == '1':
            # « ANNULER LA DEMANDE » (2026-12-23) : l'auteur reprend sa demande de retrait — toute,
            # ou celle faite à la personne d'UNE ligne de partage (`cancel_grant`, nom caché compris).
            from wama.common.services.share_removal import cancel_request
            who = None
            if request.POST.get('cancel_grant'):
                from wama.common.models import ObjectGrant
                line = get_object_or_404(ObjectGrant, pk=request.POST.get('cancel_grant'),
                                         object_type=cible._meta.label, object_id=cible.pk)
                who = line.beneficiary
            report = cancel_request(request.user, cible, modele_element, person=who)
            return JsonResponse({'ok': True, **report, 'persons': etat(cible)['persons']})
        if recipient is not None:
            from wama.common.services.sharing import share_until
            report = share_with_person(request.user, cible, modele_element, recipient,
                                       request.POST.get('mode') or 'read', nature=nature,
                                       surface=surface, consent=consent,
                                       until=share_until(request.POST.get('until')))
            if copying:
                launch_connected_copy(request.user, surface, nature, cible.pk)
            return JsonResponse({'ok': True, **report, 'persons': etat(cible)['persons'],
                                 'copying': copying})
        if request.POST.get('erase') == '1':
            # EFFACER PARTOUT (RGPD, 2026-12-24) : un administrateur le valide, sauf quand rien ne
            # l'exige (`share_removal.request_erasure`). `copies=0` : garder les copies faites par
            # d'autres (case décochée) ; absente, elles partent avec lui (cochée par défaut).
            # `drawn=1` : ce que l'auteur en a tiré aussi (case décochée par défaut, 2026-12-27).
            from wama.common.services.share_removal import request_erasure
            return JsonResponse({'ok': True, **request_erasure(
                request.user, cible, modele_element, copies=request.POST.get('copies') != '0',
                drawn=request.POST.get('drawn') == '1')})
        if request.POST.get('remove_for_all') == '1':
            # RETIRER POUR TOUS (2026-12-23, marche M2) : une demande d'accord par partage.
            from wama.common.services.share_removal import request_removal
            return JsonResponse({'ok': True, **request_removal(request.user, cible, modele_element)})
        # RETIRER UN PARTAGE (2026-12-23, décision de Fabien : « l'accord aussi pour Retirer le
        # partage ») : une proposition sans réponse se retire aussitôt, un partage en vigueur reçoit
        # une demande d'accord — d'une personne, ou du niveau quand la portée se resserre.
        from wama.common.services.share_removal import ASK_LEVEL_FIRST, drops_level, request_unshare
        if request.POST.get('revoke_person'):
            who = get_object_or_404(get_user_model(), pk=request.POST.get('revoke_person'))
            report = request_unshare(request.user, cible, modele_element, persons=[who])
            return JsonResponse({'ok': True, 'removed': report['withdrawn'], **report,
                                 'persons': etat(cible)['persons']})
        everyone = request.POST.get('unshare_persons') == '1'      # « Retirer le partage »
        # Une portée EXPLICITE seulement : un envoi sans portée reste refusé par `partager`.
        narrowing = bool(visibility) and drops_level(cible, visibility, unite, projet)
        if narrowing and not everyone and visibility != 'private':
            # D'un niveau à un AUTRE (unité → autre unité, projet, public → unité) : la nouvelle
            # portée ne peut attendre l'accord de l'ancienne — la demande ne porte que le retrait.
            raise RefusDePartage(ASK_LEVEL_FIRST)
        if everyone or narrowing:
            report = request_unshare(request.user, cible, modele_element,
                                     persons=None if everyone else [], level=True)
            return JsonResponse({'ok': True, **report, 'etat': etat(cible)})
        if nature == 'lot':
            compte_rendu = partager_lot(request.user, cible, modele_element,
                                        visibility, unite, projet, consent=consent)
        else:
            compte_rendu = partager(request.user, cible, visibility, unite, projet, consent=consent)
    except ConsentRequired as refus:
        # 409 et le TEXTE à valider : la modale le montre au lieu d'un refus sec.
        return JsonResponse({'ok': False, 'consent_required': True, 'reason': str(refus),
                             'statement': refus.statement}, status=409)
    except (RefusDePartage, AccessRequestRefused) as refus:
        return JsonResponse({'ok': False, 'reason': str(refus)}, status=400)
    if copying:
        launch_connected_copy(request.user, surface, nature, cible.pk)
    return JsonResponse({'ok': True, **compte_rendu, 'copying': copying})

@login_required
def api_released_files(request):
    """GET — les fichiers que des cards retirées ont LIBÉRÉS et que l'utilisateur n'a pas encore vus
    annoncés ; ils le sont désormais (une fois). `common/services/released_files.py`."""
    from wama.common.services.released_files import take_unannounced
    return JsonResponse({'files': take_unannounced(request.user)})


@login_required
@require_POST
def api_released_files_delete(request):
    """POST `ids` — LE geste explicite : supprimer des fichiers libérés. Chacun est revérifié
    (toujours inutilisé, à cet utilisateur) juste avant ; un fichier repris entre-temps est gardé."""
    from wama.common.services.released_files import delete_released
    ids = [int(i) for i in request.POST.getlist('ids') if str(i).isdigit()]
    return JsonResponse(delete_released(request.user, ids, request.POST.getlist('paths')))


@login_required
@require_POST
def api_transfer(request):
    """POST `surface`, `pk`, `to` (identifiant ou e-mail), `consent`, `nature` (element | lot) —
    « Transférer à… » : la card, ou le lot entier, change de propriétaire
    (`common/services/card_transfer.py`, 2026-10-01).

    Coordonnées = celles du partage (`api_partage`) : la SURFACE de `PreviewRegistry` et un pk
    cherché parmi les cards DE L'UTILISATEUR (404 sinon). Les refus PRÉVUS (destinataire inconnu,
    consentement à valider) répondent 200 avec un motif : un statut d'erreur pour un cas prévu rend
    le contrôle aveugle (leçon du gestionnaire de fichiers, `WAMA_VERIFICATION`). La réponse dit
    ce que devient le lot quitté (`batch`), pour que la file se mette à jour sans rechargement."""
    from django.shortcuts import get_object_or_404
    from wama.common.services.card_transfer import (TransferConsentRequired, find_recipient,
                                                    transfer_card, transfer_lot)
    from wama.common.services.sharing import RefusDePartage
    from wama.common.utils.batch_common import batch_model_for_app, batch_snapshot, batch_state
    from wama.common.utils.preview_registry import PreviewRegistry

    surface = request.POST.get('surface') or ''
    model = PreviewRegistry.get_model(surface)
    if model is None:
        return JsonResponse({'error': 'surface inconnue'}, status=404)
    consent = request.POST.get('consent') in ('1', 'true', 'on')
    # `nature=lot` (2026-10-01) : le LOT entier part, avec ses cards — mêmes coordonnées que le
    # partage d'un lot (`api_partage`) : la surface d'une card fille, le pk du lot.
    is_lot = request.POST.get('nature') == 'lot'
    if is_lot:
        batch_model = batch_model_for_app(surface)
        if batch_model is None:
            return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
        target = get_object_or_404(batch_model, pk=request.POST.get('pk'), user=request.user)
    else:
        target = get_object_or_404(model, pk=request.POST.get('pk'), user=request.user)
    try:
        recipient = find_recipient(request.POST.get('to'), request.user)
        if is_lot:
            return JsonResponse({'transferred': True, 'nature': 'lot',
                                 **transfer_lot(request.user, target, model, recipient, consent)})
        snapshot = batch_snapshot(target)
        report = transfer_card(request.user, target, recipient, consent=consent)
    except TransferConsentRequired as exc:
        return JsonResponse({'transferred': False, 'consent_required': True,
                             'statement': exc.statement})
    except RefusDePartage as exc:
        return JsonResponse({'transferred': False, 'reason': str(exc)})
    return JsonResponse({'transferred': True, **report, 'batch': batch_state(snapshot, model)})


@login_required
def api_people(request):
    """GET `q` — les PERSONNES à proposer pour un partage ou un transfert (complétion, 2026-10-07) :
    nom et identifiant, jamais l'adresse e-mail ; sans `q`, les personnes proches
    (`card_transfer.suggest_recipients`)."""
    from wama.common.services.card_transfer import suggest_recipients
    return JsonResponse({'people': suggest_recipients(request.user, request.GET.get('q') or '')})


@login_required
@require_POST
def api_reception(request):
    """POST `surface`, `pk`, `nature` (element | lot), `action` (hide | show) — RANGER une entrée
    REÇUE dans sa file (`common/services/reception.py`, 2026-10-02, `WAMA_COLLABORATION §3bis.2`).

    Mêmes coordonnées que le partage et le transfert. L'unité est l'ENTRÉE de file : désigner une
    card retire son lot entier (la file se construit à partir des lots), ou la card seule quand
    elle n'a pas de lot. L'élément n'est cherché qu'au pk : c'est le service qui revérifie qu'il est
    VISIBLE par l'utilisateur et qu'il n'est PAS à lui. Un refus prévu répond 200 avec son motif."""
    from wama.common.services.reception import NotReceived, hide, show
    from wama.common.services.sharing import shareable_model
    from wama.common.utils.batch_common import batch_model_for_app, batch_of

    surface = request.POST.get('surface') or ''
    # Une surface de file, ou une famille déclarée (un document du RAG reçu, 2026-12-01).
    model = shareable_model(surface)
    if model is None:
        return JsonResponse({'error': 'surface inconnue'}, status=404)
    pk = request.POST.get('pk')
    if not str(pk or '').isdigit():
        return JsonResponse({'error': 'pk manquant'}, status=400)
    if request.POST.get('nature') == 'lot':
        batch_model = batch_model_for_app(surface)
        entry = batch_model.objects.filter(pk=pk).first() if batch_model else None
    else:
        card = model.objects.filter(pk=pk).first()
        entry = (batch_of(card) or card) if card is not None else None
    if entry is None:
        return JsonResponse({'done': False, 'reason': 'élément introuvable'})
    gesture = show if request.POST.get('action') == 'show' else hide
    try:
        gesture(request.user, entry)
    except NotReceived as exc:
        return JsonResponse({'done': False, 'reason': str(exc)})
    return JsonResponse({'done': True, 'entry': f'{entry._meta.label}#{entry.pk}'})


@login_required
@require_POST
def api_replace_grant(request):
    """POST `surface`, `pk` — l'utilisateur a CONFIRMÉ qu'il arrête le traitement en cours de
    cette card pour la relancer (2026-10-22, décision de Fabien). L'accord, à usage unique, est
    consommé par le lancement ordinaire de l'app qui suit (`process_control.begin_processing`) ;
    la confirmation elle-même est posée par la brique des actions de card (`queue-actions.js`),
    pour toutes les apps. Seul qui peut MODIFIER la card l'obtient (propriétaire, collaborateur).

    `keep_upstreams=<étape>` (2026-12-24) : l'autre accord à usage unique d'un lancement — le ▶ de
    cette étape ne rejoue pas ses amonts périmés (`process_control.grant_kept_upstreams`), réponse
    à la question que la même brique pose (`AppPipeline.upstream_question`). `kept` le dit ; une
    étape que le pipeline de la card ne connaît pas n'obtient rien."""
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.process_control import grant_kept_upstreams, grant_replace
    from wama.common.utils.scoping import can_edit, changeable_or_404

    surface = request.POST.get('surface') or ''
    model = PreviewRegistry.get_model(surface)
    if model is None:
        return JsonResponse({'error': 'surface inconnue'}, status=404)
    pk = request.POST.get('pk')
    if not str(pk or '').isdigit():
        return JsonResponse({'error': 'pk manquant'}, status=400)
    process = str(request.POST.get('keep_upstreams') or '')
    card = changeable_or_404(model, request.user, pk=int(pk))
    # L'accord d'ARRÊT ne se donne qu'à sa propre confirmation : un POST qui porte la réponse
    # « ne pas rejouer » vient d'une card vue hors traitement — partie entre-temps, son ▶ est
    # refusé « déjà en cours », comme avant (relecteur neuf du 2026-12-24).
    # En « Modification », la version de la personne partira à côté : rien de l'originale ne s'arrête.
    running = getattr(card, 'status', None) == 'RUNNING' and not process and can_edit(request.user, card)
    if running:
        grant_replace(model, card.pk, request.user)
    kept = False
    if process:
        from wama.common.services.process_pipeline import pipeline_of
        pipeline = pipeline_of(card)
        kept = pipeline is not None and process in {spec.key for spec in pipeline.specs}
        if kept:
            grant_kept_upstreams(model, card.pk, request.user, process)
    return JsonResponse({'granted': running, 'kept': kept})


def _shared_target(surface, pk, nature):
    """La card (ou le lot, `nature=lot`) désignée par les coordonnées du partage — cherchée au seul
    pk : c'est le service appelé qui revérifie la visibilité et la propriété. None si introuvable."""
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.preview_registry import PreviewRegistry
    if not str(pk or '').isdigit():
        return None
    model = batch_model_for_app(surface) if nature == 'lot' else PreviewRegistry.get_model(surface)
    return model.objects.filter(pk=pk).first() if model is not None else None


@login_required
def api_access(request):
    """GET `surface`, `pk`, `nature` — « Mon accès » d'une card REÇUE : le mode courant, les modes
    déclarés (grisés s'ils n'existent pas), les demandes en attente (2026-10-03)."""
    from wama.common.services.access_requests import access_state
    from wama.common.services.reception import NotReceived, _check_received
    obj = _shared_target(request.GET.get('surface'), request.GET.get('pk'), request.GET.get('nature'))
    if obj is None:
        return JsonResponse({'error': 'élément introuvable'}, status=404)
    try:
        _check_received(request.user, obj)
    except NotReceived as exc:
        return JsonResponse({'error': str(exc)}, status=404)
    return JsonResponse(access_state(request.user, obj))


@login_required
def api_lineage(request):
    """GET `surface`, `pk` — la FILIATION d'une card (`ROUTE §10.7.17`) : d'où elle vient, ce qui en est
    issu (`services/lineage.of_card`). Le sous-menu « Filiation » de son « … » ; une card reçue aussi."""
    from wama.common.services.lineage import of_card
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import visible_or_404
    model, pk = PreviewRegistry.get_model(request.GET.get('surface') or ''), request.GET.get('pk') or ''
    if model is None or not pk.isdigit():
        return JsonResponse({'error': 'élément introuvable'}, status=404)
    return JsonResponse(of_card(visible_or_404(model, request.user, pk=pk), request.user))


@login_required
@require_POST
def api_access_request(request):
    """POST `surface`, `pk`, `nature`, `level` — DEMANDER un niveau sur une card reçue ; le
    propriétaire est prévenu dans WAMA. Un refus prévu répond 200 avec son motif."""
    from wama.common.services.access_requests import AccessRequestRefused, request_access
    surface, nature = request.POST.get('surface') or '', request.POST.get('nature') or 'element'
    obj = _shared_target(surface, request.POST.get('pk'), nature)
    if obj is None:
        return JsonResponse({'requested': False, 'reason': 'élément introuvable'})
    try:
        grant = request_access(request.user, obj, request.POST.get('level') or '', surface=surface)
    except AccessRequestRefused as exc:
        return JsonResponse({'requested': False, 'reason': str(exc)})
    return JsonResponse({'requested': True, 'id': grant.pk})


@login_required
@require_POST
def api_own_version(request):
    """POST `surface`, `pk` — « Créer ma version » d'une card reçue en mode « Modification » (`services/forks.py`,
    2026-12-28) : celle que son premier changement créerait, demandée d'avance. `{own}` : la sienne, neuve ou non."""
    from wama.common.services.forks import writable
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import changeable_or_404
    model, pk = PreviewRegistry.get_model(request.POST.get('surface') or ''), request.POST.get('pk') or ''
    if model is None or not pk.isdigit():
        return JsonResponse({'error': 'élément introuvable'}, status=404)
    own = writable(request.user, changeable_or_404(model, request.user, pk=pk))
    if own.pk == int(pk):
        return JsonResponse({'error': 'vous modifiez déjà cette card directement'}, status=409)
    return JsonResponse({'success': True, 'original': int(pk), 'own': own.pk})


def _erasure_copies_pending(grant, obj):
    """Les copies faites par d'autres qu'emporterait l'effacement en ATTENTE `grant` (case cochée),
    comptées pour son propriétaire (`share_removal.erasure_copies`) ; `None` hors de ce cas."""
    from wama.common.models import ObjectGrant
    if (obj is None or grant.level != getattr(ObjectGrant, 'LEVEL_ERASE', 'erase')
            or grant.state != ObjectGrant.STATE_REQUESTED or not getattr(grant, 'with_copies', False)):
        return None
    from wama.common.services.share_removal import _element_model, erasure_copies
    return erasure_copies(grant.granted_by, obj, _element_model(grant),
                          drawn=getattr(grant, 'with_drawn', False), before=grant.created_at)


def _erasure_drawn_pending(grant, obj):
    """Combien d'éléments que son propriétaire en avait tirés l'effacement en ATTENTE `grant` emporterait
    (case cochée, ce qui existait à la demande) ; `None` hors de ce cas."""
    from wama.common.models import ObjectGrant
    if obj is None or grant.state != ObjectGrant.STATE_REQUESTED or not getattr(grant, 'with_drawn', False):
        return None
    from wama.common.services.share_removal import _drawn, _element_model, _objects
    return len(_drawn(grant.granted_by, _objects(obj, _element_model(grant)), before=grant.created_at))


@login_required
def access_request_page(request, pk: int):
    """La DEMANDE, là où la notification renvoie : ce qui est demandé, par qui ; Accepter / Refuser
    pour le propriétaire, l'état pour le demandeur. Personne d'autre ne la voit.

    Une demande de PROMOTION (niveau `system`, 2026-10-20) se tranche par un ADMINISTRATEUR : c'est
    lui qui y répond (« Valider / Refuser »), et la page lui donne de quoi INSPECTER l'élément —
    sa famille, son auteur, sa portée, et le lien vers la page qui le montre."""
    from django.http import Http404
    from django.shortcuts import render
    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import ObjectGrant, Project
    from wama.common.services.access_requests import _label, promotion_family, target
    from .utils.volet import VOLET_AUCUN
    grant = ObjectGrant.objects.select_related('beneficiary', 'granted_by').filter(pk=pk).first()
    obj = target(grant) if grant is not None else None
    if grant is not None and grant.level == ObjectGrant.LEVEL_SYSTEM:
        decider = is_admin_tier(request.user)
        if not (decider or grant.beneficiary_id == request.user.pk):
            raise Http404
        registry = promotion_family(obj) if obj is not None else None
        from django.urls import NoReverseMatch, reverse
        try:
            inspect_url = reverse(registry.url_name) if registry and registry.url_name else ''
        except NoReverseMatch:
            inspect_url = ''
        from wama.common.manifests.ownership import provenance_of
        return render(request, 'common/access_request.html', {
            'grant': grant, 'is_owner': decider, 'promotion': True,
            'element_label': _label(obj) if obj is not None else '(élément supprimé)',
            'element_app': registry.label if registry else '',
            'family': registry.label if registry else '',
            'facts': provenance_of(obj, request.user) if obj is not None else {},
            'inspect_url': inspect_url,
            'volet': VOLET_AUCUN,
        })
    if grant is not None and getattr(grant, 'offered', False):
        # Une PROPOSITION de partage (2026-12-01) : son destinataire la tranche, son auteur la
        # voit en attente — personne d'autre.
        decider = grant.beneficiary_id == request.user.pk
        # Un RETRAIT : pour tous (M2) ou d'un partage (`unshare`, le même soir) — même page, le
        # gabarit dit lequel (`unshare`).
        removal = grant.level in getattr(ObjectGrant, 'REMOVAL_LEVELS', ('remove',))
        from wama.common.services import protection_requests
        from wama.common.services.share_removal import may_arbitrate
        unprotect = grant.level == protection_requests.LEVEL
        if (removal or unprotect) and grant.state == ObjectGrant.STATE_REQUESTED:
            # Un retrait en ARBITRAGE (2026-12-23, marche M2), ou une protection que plus aucun compte ne
            # tient (2026-12-29) : un autre administrateur que son auteur le tranche ; la personne
            # concernée suit l'état.
            decider = may_arbitrate(request.user, grant)
            if not (decider or grant.beneficiary_id == request.user.pk
                    or grant.granted_by_id == request.user.pk):
                raise Http404
        elif not (decider or grant.granted_by_id == request.user.pk or (
                removal and may_arbitrate(request.user, grant)) or (
                unprotect and protection_requests.was_asked(request.user, grant))):
            # Un retrait ou un effacement TRANCHÉ se relit par qui pouvait le trancher : l'arbitre
            # qui vient de refuser retrouve son motif (relecture du 2026-12-24 — la page lui
            # répondait 404 juste après son geste). Les boutons ne s'affichent qu'en attente.
            raise Http404
        from wama.accounts import limits
        from wama.common.services.share_removal import party_label
        from wama.common.services.sharing import _family_label
        return render(request, 'common/access_request.html', {
            'grant': grant, 'is_owner': decider, 'offer': True, 'removal': removal,
            'unprotect': unprotect,
            'protection': protection_requests.facts(grant, obj, request.user) if unprotect else {},
            'unshare': grant.level == getattr(ObjectGrant, 'LEVEL_UNSHARE', 'unshare'),
            'erase': grant.level == getattr(ObjectGrant, 'LEVEL_ERASE', 'erase'),
            'party': party_label(grant, obj, request.user) if removal else '',
            'element_label': _label(obj) if obj is not None else '(élément supprimé)',
            'element_app': _family_label(obj) if obj is not None else '',
            'project_offer': isinstance(obj, Project) and grant.level == ObjectGrant.LEVEL_OWN,
            # Les délais d'une reprise et d'un retrait (2026-12-23, `card_transfer.answer_deadlines`).
            'answer_days': limits.general_rule(limits.SHARE_ANSWER_DAYS),
            'arbitration_days': limits.general_rule(limits.SHARE_ARBITRATION_DAYS),
            'erasure_days': limits.general_rule(limits.ERASURE_ANSWER_DAYS),
            # Combien de copies d'autrui un effacement en attente emporterait : l'arbitre le lit
            # avant de valider (relecture du 2026-12-24) ; `None` hors de ce cas.
            'erase_copies': _erasure_copies_pending(grant, obj),
            'erase_drawn': _erasure_drawn_pending(grant, obj),
            'volet': VOLET_AUCUN,
        })
    is_owner = obj is not None and getattr(obj, 'user_id', None) == request.user.pk
    # Celui qui a RÉPONDU la voit encore : accepter la propriété lui a justement retiré la card
    # (mesuré par le geste du 2026-10-03 — la page lui répondait 404 juste après son « Accepter »).
    answered_by_me = grant is not None and grant.granted_by_id == request.user.pk
    if grant is None or not (is_owner or answered_by_me or grant.beneficiary_id == request.user.pk):
        raise Http404
    return render(request, 'common/access_request.html', {
        'grant': grant, 'is_owner': is_owner,
        'element_label': _label(obj) if obj is not None else '(élément supprimé)',
        'element_app': obj._meta.app_label if obj is not None else '',
        # La page n'a rien à mettre au volet : aucune section par défaut (2026-10-20).
        'volet': VOLET_AUCUN,
    })


@login_required
@require_POST
def api_access_request_answer(request, pk: int):
    """POST `accept` (1|0), `consent`, `reason` — le PROPRIÉTAIRE répond. Accepter la propriété cède
    l'élément (« Transférer à… ») ; un consentement manquant revient avec son texte à valider ; le
    refus d'un effacement RGPD exige son motif (`reason`)."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import AccessRequestRefused, answer_any
    from wama.common.services.card_transfer import TransferConsentRequired
    from wama.common.services.sharing import RefusDePartage
    grant = ObjectGrant.objects.filter(pk=pk).first()
    if grant is None:
        return JsonResponse({'done': False, 'reason': 'demande introuvable'}, status=404)
    try:
        # La MARQUE de la ligne décide du geste (partage proposé, promotion, demande d'accès) :
        # `access_requests.answer_any`, le service que lisent aussi la supervision et l'assistant.
        report = answer_any(request.user, grant, request.POST.get('accept') in ('1', 'true'),
                            consent=request.POST.get('consent') in ('1', 'true', 'on'),
                            reason=request.POST.get('reason') or '')
    except TransferConsentRequired as exc:
        return JsonResponse({'done': False, 'consent_required': True, 'statement': exc.statement})
    except (AccessRequestRefused, RefusDePartage) as exc:
        return JsonResponse({'done': False, 'reason': str(exc)})
    return JsonResponse({'done': True, **report})


@login_required
def shares_page(request):
    """La page « Partages » (`WAMA_COLLABORATION §5.3`, 2026-10-03) : ce que j'ai partagé — portée,
    collaborateurs, et c'est ICI qu'on retire un droit (E5) ou le partage — et ce qu'on m'a
    partagé, avec mon accès ; les demandes en attente dans les deux sens."""
    from django.shortcuts import render
    from wama.common.services.journal import TRIS
    from wama.common.services.sharing import CURRENT_SHARE_MODE, shares_overview
    data = shares_overview(request.user)
    # UNE liste, comme les autres pages du compte et des registres (2026-10-20, Fabien : « faire
    # converger avec toutes les autres pages ») : le SENS devient une facette de la barre
    # commune au lieu de deux onglets, et l'ordre de départ est celui du premier tri déclaré.
    items = [dict(s, direction="Partagé par moi") for s in data['shared']] + \
            [dict(s, direction="Partagé avec moi") for s in data['received']]
    items.sort(key=lambda s: s['scope_since'].timestamp() if s.get('scope_since') else 0,
               reverse=True)
    # Le libellé d'une facette est celui que la fiche du volet dérive de sa clé (`data-f-partage`
    # → « Partage ») : le filtre et la fiche disent le même mot.
    facettes = [{'cle': key, 'label': label, 'tous': tous} for key, label, tous in (
        ('sens', 'Sens', 'Tous les partages'), ('app', 'App', 'Toutes'),
        ('nature', 'Nature', 'Toutes'), ('partage', 'Partage', 'Tous'))]
    # Les libellés de tri du journal (`journal.TRIS`, alignés sur la barre des files).
    sort_options = [('since:desc', TRIS['recent']), ('since:asc', TRIS['oldest']),
                    ('name:asc', TRIS['name']), ('app:asc', 'App')]
    return render(request, 'common/shares.html', {
        **data, 'items': items, 'facets': facettes, 'sort_options': sort_options,
        # Des noms de PERSONNES : la recherche ne les envoie pas au service de traduction.
        'placeholder': 'Rechercher un partage (nom, app, personne…)', 'translate': '0',
        # Ce qu'une PORTÉE accorde, déclaré une fois (`SHARE_MODES`) : la lecture.
        'scope_mode': CURRENT_SHARE_MODE,
        # Ce que la page REMPLIT : l'aperçu et le détail d'un élément partagé (ceux de sa card,
        # par l'inspecteur commun) et la fiche de chaque partage ; pas d'actions dans le volet.
        'volet': volet(actions=False)})


@login_required
def page_layouts_view(request):
    """« Agencements » (Mon atelier, 2026-12-06, `WAMA_VOLETS §3-ter`) : UNE page pour l'agencement
    des pages — celles que ce compte a agencées, avec ce qu'il y a changé, à rétablir, partager ou
    proposer par défaut ; les agencements qu'on lui partage et ceux validés, à adopter
    (`page_layouts.cards`). « Mes pages » (Mon espace) et « Interfaces » (Mon atelier) l'étaient en
    deux, sur deux lectures de la même chose : fusionnées le jour même (décision de Fabien). Rangée
    par provenance comme les autres familles à auteur (`ownership.PROVENANCE_GROUPS`) ; les gestes
    d'auteur sont ceux de toute famille (`_owned_row_gestures.html`, `registry_gestures`). C'est la
    page du registre `page_layouts`."""
    from .manifests.ownership import provenance_counts, provenance_facet
    from .models import ScopedVisibility
    from .services import page_layouts
    from .services.sharing import PORTEES
    rows = page_layouts.cards(request.user)
    counts = provenance_counts(rows)
    return render(request, 'common/page_layouts.html', {
        'rows': rows, 'counts': counts,
        'arranged_count': sum(1 for row in rows if row['tile'] == 'arranged'),
        # Les facettes : la provenance (`PROVENANCE_GROUPS`, dans l'ordre de lecture), la nature de
        # la page et son app ; une par sorte de modification, dérivée des tuiles (`data-f-*`).
        'facets': [provenance_facet(row['group'] for row in rows),
                   {'cle': 'nature', 'label': 'Page', 'tous': 'Toutes les pages'},
                   {'cle': 'app', 'label': 'Application', 'tous': 'Toutes les apps'}],
        # La portée d'une ligne privée, au libellé du partage commun (`sharing.PORTEES`).
        'private_label': PORTEES[ScopedVisibility.VIS_PRIVATE],
        'placeholder': 'Rechercher (page, brique…)',
        # La fiche d'un agencement dans le volet (l'inspecteur de registre) ; rien à prévisualiser.
        'volet': volet(medias=False, actions=False)})


@login_required
def themes_catalog_view(request):
    """« Thèmes » (Mon atelier, registre `themes`, 2026-12-07) : les thèmes que WAMA déclare
    (`common/themes.py`, système) et les thèmes de CHARTE que le compte voit — les siens, ceux qu'on
    lui partage, ceux qu'un administrateur a rendus système —, rangés par provenance comme toute
    famille à auteur, avec leurs gestes (`_owned_row_gestures.html`, `registry_gestures`). Le
    registre n'avait pas de page, et ses gestes vivaient dans la vue du Profil (écart 3 de
    `WAMA_COLLABORATION §4.8`). On CHOISIT un thème au Profil, qui reste le lieu du réglage."""
    from django.urls import reverse

    from .manifests.ownership import PROVENANCE_GROUPS, provenance_counts, provenance_facet
    from .models import UserTheme
    from .themes import THEMES, charter_choices
    bases = dict(UserTheme.BASES)                # les bases déclarées, et leur libellé
    declared = [dict(t.to_dict(), base_label=bases.get(t.bootstrap, t.bootstrap)) for t in THEMES]
    charters = [dict(c, base_label=bases.get(c['base'], c['base'])) for c in charter_choices(request.user)]
    return render(request, 'common/themes.html', {
        'declared': declared, 'charters': charters,
        'counts': provenance_counts(charters),
        'facets': [provenance_facet([PROVENANCE_GROUPS['system'], *(c['group'] for c in charters)]),
                   {'cle': 'base', 'label': 'Base', 'tous': 'Toutes', 'options': bases}],
        'system_group': PROVENANCE_GROUPS['system'],   # les thèmes déclarés sont système
        'promotion_api': reverse('common:api_promotion_request'),
        'placeholder': 'Rechercher (nom, base, police…)', 'volet': volet(medias=False, actions=False)})


@login_required
def discussions_catalog_view(request):
    """« Discussions » — la page du registre `discussions` (décision de Fabien du 2026-12-23 : le
    menu des discussions du chat aligné sur les briques communes). Les discussions que le compte voit
    — les siennes, celles qu'on lui partage — en tuiles de la charte commune, barre de filtrage,
    volet, menu « … » et clic droit, avec les gestes de toute famille (`_owned_row_gestures.html`,
    `registry_gestures`) et les siens (`discussions_manage` : renommer, reprendre). Le menu du chat
    reste le sélecteur rapide ; il mène ici."""
    from django.urls import reverse

    from .manifests.ownership import provenance_counts, provenance_facet
    from .services.user_discussions import as_dict, visible_discussions, writable
    written = writable(request.user)
    rows = [as_dict(row, request.user, written=written) for row in visible_discussions(request.user)]
    return render(request, 'common/discussions.html', {
        'discussions': rows, 'export_entries': _discussion_export_entries(),
        'counts': provenance_counts(rows),
        'facets': [provenance_facet(row['group'] for row in rows),
                   {'cle': 'lieu', 'label': 'Née', 'tous': 'Partout',
                    'options': {row['surface_label']: row['surface_label'] for row in rows}}],
        'manage_api': reverse('common:discussions_manage'), 'home_url': reverse('home'),
        'placeholder': 'Rechercher (titre, numéro…)', 'volet': volet(medias=False, actions=False)})


@login_required
@require_POST
def discussions_manage(request):
    """AJAX — les gestes sur les discussions, par la porte commune (`family_gestures`) : les siens —
    `rename` (`title`) et `resume` (l'ouvre dans le chat, la clé ouverte en retour) — et les communs
    (`share`, `delete`)."""
    from .services import user_discussions as ud
    return family_gestures(request, 'discussions', own={
        'rename': lambda user, data: {'title': ud.rename(user, data.get('pk'), data.get('title'))},
        'resume': lambda user, data: {'thread': ud.resume(user, data.get('pk'))}})


@login_required
def discussion_read_view(request, pk):
    """Une discussion LUE — la sienne ou une qu'on lui partage (`user_discussions.transcript`) :
    ses messages, sans zone de saisie. Une discussion qu'on ne voit pas répond 404, sans confirmer
    qu'elle existe."""
    from django.http import Http404

    from .services import user_discussions as ud
    try:
        row = ud.readable_row(request.user, pk)
    except ud.DiscussionRefused:
        raise Http404("Discussion introuvable.")
    return render(request, 'common/discussion_read.html', {
        'discussion': ud.as_dict(row, request.user),
        'export_entries': _discussion_export_entries() if ud.exportable(request.user, pk) else [],
        'entries': ud.transcript(request.user, pk),
        'volet': volet(tete=True, medias=False, parametres=False, actions=False)})


def _discussion_export_entries() -> list:
    """Les entrées du bouton ⬇ d'une discussion (`_download_button.html`) : les formats du rendu
    commun, au vocabulaire des téléchargements."""
    from .services.user_discussions import export_formats
    from .utils.export_formats import entries
    return entries(export_formats())


@login_required
def discussion_export_view(request, pk):
    """Une discussion ENTIÈRE en fichier (`?format=` : `user_discussions.export_formats`) — la
    sienne ou une qu'on lui partage, la règle de `discussion_read_view` ; 404 pour une discussion
    qu'on ne voit pas, sans confirmer qu'elle existe."""
    from django.http import Http404, HttpResponse

    from .services import user_discussions as ud
    from .utils.document_export import DocumentTooLong
    from .utils.export_formats import attachment
    try:
        ext, data, stem = ud.export(request.user, pk, request.GET.get('format') or '')
    except ud.DiscussionRefused:
        raise Http404("Discussion introuvable.")
    except DocumentTooLong as exc:
        # Trop longue pour un format mis en page : dit en clair, avec les formats qui la rendent
        # entière — jamais un fichier coupé, ni une requête qui dure une minute.
        return HttpResponse(str(exc), status=413, content_type='text/plain; charset=utf-8')
    return attachment(data, ext, stem)


def family_gestures(request, registry, own=None, data=None):
    """LA porte des gestes sur une ligne d'une famille à auteur (écart 4 de `WAMA_COLLABORATION
    §4.8`, 2026-12-07 : la vue « gérer » existait cinq fois, plus une en générique, et les cinq ne
    vérifiaient pas l'accès). Aucune page n'en décide (gestes UNIVERSELS, Fabien, 2026-12-13) : ce
    que le compte voit et les règles de l'élément, les mêmes que l'outil `manage_registry_entry` —
    la vérification de la page du registre (`refused_app`, 2026-12-07) est retirée. Puis :

    - les gestes COMMUNS, par le module que le registre déclare (`Registry.gestures`) : partager
      (`scope`), retirer, rendre système (un ADMINISTRATEUR seul) la ligne `pk`, et `prepare_share`
      pour la famille qui TIRE sa ligne de ce que sa page montre (un agencement) — rend son `pk` ;
    - les gestes PROPRES de la famille (créer, modifier, copier…), qu'elle passe dans `own` :
      `{action: (user, data) -> dict}`, le dict joint à la réponse.

    Un refus de famille porte son code HTTP (`status`). Partager et rendre système rendent la ligne
    après le geste (`entry`, la forme de `as_dict` — la clé que rend aussi `manage_registry_entry`).
    `data` : le geste déjà lu, pour une route qui le porte dans son adresse (le retrait d'un mot-clé
    de la palette) — sans lui, le corps JSON. « Demander la promotion » passe par
    `api_promotion_request`."""
    import importlib
    import json

    from django.http import Http404

    from wama.common import registries
    reg = registries.REGISTRIES.get(registry)
    if reg is None or not reg.gestures:
        raise Http404("registre sans gestes d'auteur")
    if data is None:
        try:
            data = json.loads(request.body or '{}')
        except ValueError:
            return JsonResponse({'error': 'JSON invalide'}, status=400)
    action, pk = data.get('action'), data.get('pk')
    gestures = importlib.import_module(reg.gestures)
    prepare = getattr(gestures, 'prepare_share', None)
    own = own or {}
    if (action not in own and action not in ('share', 'delete', 'promote')
            and not (action == 'prepare_share' and prepare)):
        return JsonResponse({'error': f'Action inconnue : {action!r}'}, status=400)
    try:
        if action in own:
            return JsonResponse({'success': True, **own[action](request.user, data)})
        if action == 'prepare_share':
            return JsonResponse({'success': True,
                                 'pk': prepare(request.user, str(data.get('key') or '')).pk})
        if action == 'share':
            done = gestures.share(request.user, pk, str(data.get('scope') or 'private'))
        else:
            done = getattr(gestures, action)(request.user, pk)
    except Exception as exc:
        if not hasattr(exc, 'status'):           # le refus d'une famille porte son code HTTP
            raise
        # Une QUESTION (428) porte de quoi la poser ; le même geste repart avec la réponse.
        question = getattr(exc, 'question', None)
        return JsonResponse({'error': str(exc), **({'question': question} if question else {})},
                            status=exc.status)
    if action == 'delete':
        return JsonResponse({'success': True})
    row = registries.family_rows(reg).filter(pk=pk).first()
    # Un retrait qui ATTEND l'accord du niveau (`OwnedGestures.share`) le dit : la ligne n'a pas bougé.
    message = done.get('message') if isinstance(done, dict) else None
    return JsonResponse({'success': True, **({'message': message} if message else {}),
                         **({'entry': gestures.as_dict(row, request.user)} if row is not None else {})})


@login_required
@require_POST
def registry_gestures(request, registry):
    """AJAX — les gestes COMMUNS d'une famille à auteur (`family_gestures`), la route que la modale
    de partage et les pages emploient quand la famille n'a pas de geste propre (agencements,
    thèmes). Né le 2026-12-06 pour les agencements de page."""
    return family_gestures(request, registry)


@login_required
@require_POST
def api_promotion_request(request):
    """POST `registry` + `pk` (ou `key`, le champ d'identifiant que le registre nomme) — « Demander
    la promotion » d'un élément d'auteur, LA route de toutes les familles (skill, thème de charte,
    modèle…, `ROADMAP §29` 6a). Seul son auteur la trouve ; les administrateurs sont prévenus et la
    notification mène à la demande (`access_requests.request_promotion`)."""
    import json

    from wama.common.services.access_requests import (AccessRequestRefused, request_page_url,
                                                      request_promotion)
    from wama.common.registries import family_rows
    from wama.common.services.sharing import catalogue_owned_rows
    try:
        data = json.loads(request.body or '{}') if request.content_type == 'application/json' \
            else request.POST
    except ValueError:
        return JsonResponse({'requested': False, 'reason': 'JSON invalide'}, status=400)
    found = next(((r, m) for r, m in catalogue_owned_rows() if r.key == data.get('registry')), None)
    row = None
    if found is not None:
        registry, _model = found
        rows = family_rows(registry).filter(owner=request.user)
        if str(data.get('pk') or '').isdigit():
            row = rows.filter(pk=data.get('pk')).first()
        elif data.get('key') and registry.owner_key:
            row = rows.filter(**{registry.owner_key: data.get('key')}).first()
    if row is None:
        return JsonResponse({'requested': False, 'reason': 'élément introuvable'}, status=404)
    try:
        grant = request_promotion(request.user, row)
    except AccessRequestRefused as exc:
        return JsonResponse({'requested': False, 'reason': str(exc)}, status=400)
    return JsonResponse({'requested': True, 'url': request_page_url(grant)})


@login_required
@require_POST
def api_catalogue_unshare(request):
    """POST `registry`, `pk` — « Retirer le partage » d'un élément de CATALOGUE depuis la page
    « Partages » (skill de prompt, thème de charte…, `ROADMAP §29`) : il redevient privé quand le
    niveau qui l'a reçu y consent (`share_removal.request_unshare`). La famille se lit au registre
    (`sharing.catalogue_owned_rows`) ; seule une ligne de son auteur est trouvée, un pk étranger rend
    404."""
    from wama.common.registries import family_rows
    from wama.common.services.sharing import RefusDePartage, catalogue_owned_rows
    registry = next((r for r, _m in catalogue_owned_rows() if r.key == request.POST.get('registry')),
                    None)
    pk = request.POST.get('pk') or ''
    row = family_rows(registry).filter(pk=pk, owner=request.user).first() \
        if registry is not None and pk.isdigit() else None
    if row is None:
        return JsonResponse({'ok': False, 'reason': 'élément introuvable'}, status=404)
    # Sur l'accord du niveau et des personnes qui l'ont reçu, comme une card (2026-12-23, décision de
    # Fabien : « l'accord aussi pour Retirer le partage »).
    from wama.common.services.share_removal import request_unshare
    try:
        report = request_unshare(request.user, row, None, persons=None, level=True)
    except RefusDePartage as exc:
        return JsonResponse({'ok': False, 'reason': str(exc)}, status=400)
    return JsonResponse({'ok': True, **report})


@login_required
@require_POST
def api_grant_revoke(request, pk: int):
    """POST — le PROPRIÉTAIRE retire un droit : une proposition sans réponse aussitôt, un droit en
    vigueur sur l'accord de qui l'a reçu (2026-12-23, `share_removal.request_unshare` ; E5 en était
    l'effet immédiat). `done` : retiré à l'instant ; `requested` : la demande est partie."""
    from wama.common.models import ObjectGrant
    from wama.common.services.access_requests import AccessRequestRefused
    from wama.common.services.share_removal import request_unshare_of_grant
    from wama.common.services.sharing import RefusDePartage
    grant = ObjectGrant.objects.filter(pk=pk).first()
    if grant is None:
        return JsonResponse({'done': False, 'reason': 'droit introuvable'}, status=404)
    try:
        report = request_unshare_of_grant(request.user, grant)
    except (AccessRequestRefused, RefusDePartage) as exc:
        return JsonResponse({'done': False, 'reason': str(exc)})
    return JsonResponse({'done': bool(report['withdrawn']), 'requested': report['unshare_requested'],
                         'message': report['message']})


@login_required
@require_POST
def api_edit_lock(request):
    """POST `surface`, `pk`, `nature`, `action` (acquire | release) — le VERROU DOUX d'une card
    partagée en collaboration (E4, 2026-10-03) : rend qui d'autre a ses réglages ouverts. Réservé à
    qui peut éditer (`scoping.can_edit`) ; ne refuse jamais un enregistrement, il le DIT."""
    from wama.common.services import edit_lock
    from wama.common.utils.scoping import can_edit
    obj = _shared_target(request.POST.get('surface'), request.POST.get('pk'),
                         request.POST.get('nature') or 'element')
    if obj is None or not can_edit(request.user, obj):
        return JsonResponse({'error': 'élément introuvable'}, status=404)
    if request.POST.get('action') == 'release':
        edit_lock.release(request.user, obj)
        return JsonResponse({'released': True})
    return JsonResponse(edit_lock.acquire(request.user, obj))


@login_required
def api_notifications_recent(request):
    """GET `after` (id) — le nombre de non lues et les NOUVELLES non lues (id > `after`, 5 au plus) :
    ce que lit le JS commun pour tenir la cloche à jour et montrer chaque nouvelle notification en
    bas à droite (2026-10-03). Sans `after`, rend seulement le compte et le dernier id.

    `sound` (2026-10-06) : le son que la page JOUE pour chaque nouvelle notification — décidé ICI
    (type sonore + préférence du profil, `notifications.notification_sound`), jamais par le JS.

    `moved` (2026-12-28) : les versions de la personne où quelque chose est descendu de l'originale depuis
    `moved` (l'heure rendue à l'appel d'avant), ou depuis `age` secondes au premier appel d'une page — la page ouverte relit ces cards (`fork_follow.moved_since`)."""
    from wama.common.models import Notification
    from wama.common.services.notification_panel import shown_body
    from wama.common.utils.notifications import notification_sound
    unread = Notification.objects.filter(recipient=request.user, read_at__isnull=True)
    last = Notification.objects.filter(recipient=request.user).order_by('-pk').values_list(
        'pk', flat=True).first() or 0
    after = request.GET.get('after')
    items = []
    if str(after or '').isdigit():
        items = [{'id': n.pk, 'kind': n.kind, 'title': n.title, 'body': shown_body(n), 'url': n.url,
                  'sound': notification_sound(n, request.user)}
                 for n in unread.filter(pk__gt=int(after)).order_by('pk')[:5]]
    import time

    from wama.common.services.fork_follow import moved_since
    try:
        since = float(request.GET['moved']) if 'moved' in request.GET else time.time() - float(request.GET['age'])
    except (KeyError, ValueError):
        since = None
    return JsonResponse({'unread': unread.count(), 'last_id': last, 'items': items,
                         'moved': moved_since(request.user, since)})


@login_required
def api_notifications_list(request):
    """GET `filter` (`unread` | `all`, défaut), `limit` (défaut 20, au plus 50) — les
    notifications du PANNEAU de la cloche (`WAMA_COLLABORATION.md §2.3`, 2026-10-13) : les plus
    récentes d'abord, chacune avec son style et ses gestes (`services.notification_panel`)."""
    from wama.common.services.notification_panel import notification_list
    try:
        limit = int(request.GET.get('limit') or 20)
    except ValueError:
        limit = 20
    return JsonResponse(notification_list(request.user,
                                          unread_only=request.GET.get('filter') == 'unread',
                                          limit=limit))


@login_required
@require_POST
def api_notification_act(request, pk: int, action: str):
    """POST — `read`, `unread` ou `delete` sur UNE notification du compte (panneau de la cloche
    et page complète). Rend le nombre de non lues, pour la pastille."""
    from django.utils import timezone
    from wama.common.models import Notification
    note = Notification.objects.filter(pk=pk, recipient=request.user).first()
    if note is None:
        return JsonResponse({'done': False, 'reason': 'notification introuvable'}, status=404)
    if action == 'delete':
        note.delete()
    elif action in ('read', 'unread'):
        note.read_at = timezone.now() if action == 'read' else None
        note.save(update_fields=['read_at'])
    else:
        return JsonResponse({'done': False, 'reason': f'geste inconnu : {action}'}, status=400)
    unread = Notification.objects.filter(recipient=request.user, read_at__isnull=True).count()
    return JsonResponse({'done': True, 'unread': unread})


@login_required
@require_POST
def api_notifications_read_all(request):
    """POST — « Tout marquer comme lu » du panneau de la cloche."""
    from django.utils import timezone
    from wama.common.models import Notification
    n = Notification.objects.filter(recipient=request.user,
                                    read_at__isnull=True).update(read_at=timezone.now())
    return JsonResponse({'done': True, 'marked': n, 'unread': 0})


@login_required
def api_reception_hidden(request):
    """GET `app` — combien d'entrées reçues l'utilisateur a retirées de sa file dans cette app
    (la ligne « Réafficher » sous la barre de la file)."""
    from wama.common.services.reception import hidden_count
    return JsonResponse({'count': hidden_count(request.user, request.GET.get('app') or '')})


@login_required
@require_POST
def api_reception_show_all(request):
    """POST `app` — remet dans la file tout ce que l'utilisateur en avait retiré dans cette app."""
    from wama.common.services.reception import show_all
    return JsonResponse({'shown': show_all(request.user, request.POST.get('app') or '')})


@login_required
@require_POST
def api_released_files_renew(request):
    """POST `ids` — « Garder » un fichier inutilisé quand la rétention est FINIE : il repart pour
    une durée complète, et sera de nouveau annoncé avant son prochain terme."""
    from wama.common.services.released_files import renew_released
    ids = [int(i) for i in request.POST.getlist('ids') if str(i).isdigit()]
    return JsonResponse({'renewed': renew_released(request.user, ids)})


@login_required
def api_released_files_all(request):
    """GET — TOUS les fichiers inutilisés de l'utilisateur (onglet « Inutilisés » de la
    médiathèque), avec taille et ancienneté. Lecture seule : rien n'est marqué annoncé."""
    from wama.common.services.released_files import list_unused
    return JsonResponse(list_unused(request.user))


@login_required
@require_POST
def api_released_files_keep(request):
    """POST `ids` ou `paths` — l'utilisateur GARDE ces fichiers (case de la confirmation laissée
    décochée) : rien n'est supprimé, et ils ne seront plus annoncés."""
    from wama.common.services.released_files import keep_released
    ids = [int(i) for i in request.POST.getlist('ids') if str(i).isdigit()]
    return JsonResponse({'kept': keep_released(request.user, ids, request.POST.getlist('paths'))})


@login_required
def api_released_files_preview(request):
    """GET `surface`, `nature` ∈ {element, lot, queue}, `pk` — TOUT ce que la confirmation d'un retrait
    a à dire, lu d'avance ; la page et l'assistant (`preview_freed_files`) lisent la même réponse, et
    ne proposent un choix que s'il existe :
      * `files` : les fichiers que ce retrait LIBÉRERAIT (possédés, désignés par rien d'autre ensuite)
        — « Supprimer aussi le fichier » (décision de Fabien, 2026-10-01) ;
      * `rag` : les documents de son RAG qui en viennent — « l'en retirer aussi » (2026-12-25) ;
      * `drawn` : ce qu'il en a TIRÉ et qui reste — ses pistes, copies, extraits, assets, cards nées de
        son résultat (`lineage.left_to`) — « supprimer aussi » (2026-12-27) ;
      * `shared` : partagé, il est CÉDÉ et non supprimé (`card_transfer.removal_notice`) : `text` ce
        qui arrivera, `refused` pourquoi il ne peut pas l'être (2026-12-27).

    Mêmes coordonnées que le partage (`api_partage`) : la SURFACE de `PreviewRegistry` — l'enhancer
    en a deux — et un pk cherché DANS LE PÉRIMÈTRE DE L'UTILISATEUR (404 sinon) ; une app sans aperçu
    (le Lab, 2026-12-27) est lue par son modèle déclaré (`journal.element_model`). `queue` = toute la
    file de cette surface, ce que retire « Tout effacer » — ou, en POST, les seules cards que montre une
    page filtrée par un classeur (`item_views.SHOWN` : leur liste ne tient pas dans une adresse).
    """
    from django.shortcuts import get_object_or_404
    from wama.common.services.released_files import freed_by
    from wama.common.utils.batch_common import batch_elements, batch_model_for_app
    from wama.common.utils.preview_registry import PreviewRegistry

    surface = request.GET.get('surface') or ''
    nature = request.GET.get('nature') or 'element'
    from wama.common.services.journal import element_model
    from wama.common.utils.queue_duplication import removal_parts_of
    model = PreviewRegistry.get_model(surface) or element_model(surface)
    if model is None or nature not in ('element', 'lot', 'queue'):
        return JsonResponse({'error': 'cible inconnue'}, status=404)
    batch_model = batch_model_for_app(surface)
    entries = None                     # ce que le geste retire, une décision de partage chacune
    if nature == 'element':
        item = get_object_or_404(model, pk=request.GET.get('pk'), user=request.user)
        instances = [item, *removal_parts_of(item)]
    elif nature == 'lot':
        if batch_model is None:
            return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
        lot = get_object_or_404(batch_model, pk=request.GET.get('pk'), user=request.user)
        instances, entries = [lot, *batch_elements(lot, model)], [lot]
    else:
        # « Tout effacer » : la MÊME sélection que la vue (`item_views.ItemStart.to_clear` — hors
        # vol, et le périmètre `scope` choisi au menu ▾, 2026-10-29), et les lots qu'elle VIDE.
        # Une app hors fabrique garde l'ancienne lecture : toute la file de l'utilisateur.
        from wama.common.utils.item_views import CLEAR_SCOPES, declaration_for, shown_ids
        scope = request.GET.get('scope') or ''
        if scope and scope not in CLEAR_SCOPES:
            return JsonResponse({'error': f'périmètre inconnu : {scope}'}, status=400)
        try:
            shown = shown_ids(request) if request.method == 'POST' else None
        except ValueError as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
        declaration = declaration_for(model)
        if declaration is not None:
            instances = list(declaration.to_clear(request.user, scope, shown))
            cleared = {item.pk for item in instances}
            if batch_model is not None:
                for lot in batch_model.objects.filter(user=request.user):
                    members = batch_elements(lot, model)
                    if all(m.pk in cleared for m in members):
                        instances.append(lot)
        else:
            instances = list(model.objects.filter(user=request.user))
            if batch_model is not None:
                instances += list(batch_model.objects.filter(user=request.user))
    if entries is None:
        entries = [i for i in instances if type(i) is model]
    from wama.common.services.card_transfer import removal_notice
    from wama.common.services.lineage import left_to, removal_names
    notice = removal_notice(request.user, entries, model)
    # Ce qui est cédé garde ses fichiers : ils changent de propriétaire avec lui, rien à proposer.
    ceded = {(type(o), o.pk) for o in notice['ceded']}
    paths = freed_by([i for i in instances if (type(i), i.pk) not in ceded])
    # Les documents du RAG tirés de ce qui part : la confirmation demande s'il faut les retirer
    # aussi, case décochée (décision de Fabien du 2026-12-25 — un retrait ne les retire pas seul).
    from wama.common.memory.index import rag_documents_from
    return JsonResponse({'files': [{'path': p, 'name': p.rsplit('/', 1)[-1]} for p in paths],
                         'rag': rag_documents_from(request.user, instances, paths),
                         'drawn': removal_names(left_to(request.user, instances, staying=notice['stuck'])),
                         'shared': {k: notice[k] for k in ('text', 'refused', 'partial')}})


@login_required
def api_rag_from_files(request):
    """Ce que la confirmation d'une suppression HORS d'une file a à dire, lu d'avance — le
    gestionnaire de fichiers (un fichier, ou `folder=1` : tout ce que le dossier contient) et la
    médiathèque (un asset, et le fichier qui part avec lui). Les lectures de la confirmation d'un
    retrait de card (`api_released_files_preview`), sur des fichiers :
      * `rag` : les documents du RAG du compte qui en viennent — « l'en retirer aussi », case décochée
        (Q2 de `WAMA_MEMORY §7ter`, décision de Fabien du 2026-12-25) ;
      * `drawn` : ce que l'utilisateur en a TIRÉ et qui reste (`lineage.left_to`) — « supprimer aussi »
        (2026-12-27) ;
      * `shared` : un asset partagé est CÉDÉ, pas supprimé (`card_transfer.removal_notice`, même jour).
    `GET ?path=<chemin du gestionnaire>[&path=…][&folder=1]` ou `?asset=<id>` →
    `{'rag': [{'source_id', 'name', 'shared'}], 'drawn': [noms], 'shared': {'text', 'refused'}}`.
    Un chemin passe la garde du gestionnaire (`is_path_allowed` : SES fichiers et ses dossiers
    connectés, `..` refusé), celle des deux suppressions que cette lecture précède — jamais une copie.
    Un dossier s'énumère comme « vider le dossier » le vide (`api_delete_all` : les fichiers et les
    liens). Rien d'un dossier CONNECTÉ : le gestionnaire n'y supprime ni un fichier ni un dossier
    (`api_delete` et `api_delete_all` lisent sous `MEDIA_ROOT`) — sa lecture ne précéderait aucune
    suppression (branche inerte retirée le 2026-12-25). Un asset : le fichier que son retrait
    supprimera (`media_library.services.freed_file`) — aucun quand il est rendu à sa card ou gardé
    pour un autre porteur."""
    import os
    import posixpath

    from wama.common.memory.index import rag_documents_from, source_disk_path
    from wama.common.services.user_files import is_mount_path
    from wama.filemanager.views import is_path_allowed

    user = request.user
    instances, paths, shared = [], [], {}
    asset_id = request.GET.get('asset') or ''
    if asset_id:
        from wama.media_library.models import UserAsset
        from wama.media_library.services import leaving_files
        # L'accesseur de la route de suppression (`media_library.views.api_delete`).
        asset = (UserAsset.objects.owned_by(user).filter(pk=asset_id).first()
                 if asset_id.isdigit() else None)
        if asset is None:
            return JsonResponse({'error': 'asset introuvable'}, status=404)
        from wama.common.services.card_transfer import removal_notice
        notice = removal_notice(user, [asset], UserAsset)
        shared = {k: notice[k] for k in ('text', 'refused')}
        instances = [asset]
        paths = leaving_files(asset)
    folder = request.GET.get('folder') in ('1', 'true')
    for raw in request.GET.getlist('path'):
        rel = posixpath.normpath(str(raw or '').replace('\\', '/')).strip('/')
        if rel in ('', '.') or is_mount_path(rel) or not is_path_allowed(rel, user):
            continue
        if not folder:
            paths.append(rel)
            continue
        disk = source_disk_path(user, rel)
        for base, dirs, names in os.walk(disk or ''):
            links = [d for d in dirs if os.path.islink(os.path.join(base, d))]
            paths += [f"{rel}/{os.path.relpath(os.path.join(base, n), disk)}".replace('\\', '/')
                      for n in names + links]
    from wama.common.services.lineage import left_to, removal_names
    return JsonResponse({'rag': rag_documents_from(user, instances, paths),
                         'drawn': removal_names(left_to(user, instances, paths=paths)), 'shared': shared})


@login_required
def api_envoyer_vers(request, surface: str, pk: int):
    """ENVOYER VERS — quelles apps peuvent recevoir la sortie de cet élément, et par où.

    RÉSOLVEUR EN LECTURE SEULE. Il ne réalise PAS l'envoi : il rend les chemins de sortie et les
    destinations éligibles, et le client POSTe sur `filemanager:api_import` — l'endpoint qui
    reçoit déjà « Envoyer vers… » depuis le gestionnaire de fichiers (critère de grille
    `filemanager_import` 10/10, scénario nocturne `<app>.send_to`). Écrire ici un second chemin
    d'import aurait dupliqué ses gardes — dont `is_path_allowed`, qui est exactement le genre de
    garde qu'on ne recopie pas.

    Cadre (Fabien 2026-09-08) : « la sortie qu'on envoie en entrée d'une autre app, dans l'idée
    de faire du chaînage progressif, sans forcément devoir passer par le studio ».

    ⚠ Les destinations sont DÉRIVÉES de trois conditions (importeur, extension déclarée, accès),
    jamais listées : le menu du gestionnaire de fichiers a offert pendant des semaines trois apps
    que le serveur refusait (`WAMA_VERIFICATION §Geste 14`). Une liste vide est une RÉPONSE.
    """
    from django.urls import reverse
    from wama.common.services.send_to import (destinations, format_destinations, rendered_formats,
                                              sorties_de)
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import visible_or_404

    modele = PreviewRegistry.get_model(surface)
    if modele is None:
        return JsonResponse({'error': f"surface inconnue : {surface}"}, status=404)
    # Ce que le compte VOIT — le sien ou une card REÇUE (2026-10-16 : en mode lecture, le
    # destinataire peut « envoyer vers une autre app », `WAMA_COLLABORATION §3bis` ; le menu le lui
    # offrait, ce résolveur rendait 404 et le sous-menu « Indisponible »). Un pk qu'il ne voit pas
    # rend 404, pas 403 (cf. `api_partage`). L'import revalide le chemin (`readable_by`).
    element = visible_or_404(modele, request.user, pk=pk)

    chemins = sorties_de(surface, element)
    return JsonResponse({
        'ok': True, 'surface': surface, 'pk': pk,
        'chemins': chemins,
        'destinations': destinations(request.user, chemins),
        # Une card LATE-BINDING n'a pas de fichier : les formats qu'elle sait rendre, chacun avec
        # ses destinations (`api_send_rendered` les rend au clic, 2026-11-03).
        'formats': [] if chemins else format_destinations(request.user,
                                                          rendered_formats(surface, element)),
        # L'endpoint est RENDU et non écrit dans le JS : le front n'a pas à connaître les URLs
        # d'une autre app, et un changement de route ne casse pas la brique commune.
        'endpoint': reverse('filemanager:api_import'),
    })


@login_required
@require_POST
def api_process_on_selection(request, surface: str, process: str):
    """LANCER UN PROCESS DEPUIS UNE SÉLECTION (2026-11-16, demande de Fabien : sélectionner les
    pistes séparées à refusionner, clic droit) — POST `ids` (JSON ou champ répété) : des cards
    DÉRIVÉES d'une même card ; le process `process` de cette card d'origine se lance sur ce qu'il
    DÉCLARE prendre de la sélection (`ProcessSpec.from_selection`, `process_views.start_on_selection`).
    Même réponse que le ▶ d'une étape ; l'outil `start_process_on_items` de l'assistant appelle
    cette vue."""
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.process_views import start_on_selection
    from wama.common.utils.queue_manipulation import ids_from_request

    work_model = PreviewRegistry.get_model(surface)
    if work_model is None:
        return JsonResponse({'error': f"surface inconnue : {surface}"}, status=404)
    try:
        ids = [int(pk) for pk in ids_from_request(request)]
    except (TypeError, ValueError):
        return JsonResponse({'error': 'identifiants illisibles'}, status=400)
    origin, task, refused = start_on_selection(work_model, ids, process, user=request.user)
    if refused:
        status, message = refused
        return JsonResponse({'error': message}, status=status)
    return JsonResponse({'success': True, 'id': origin.pk, 'task_id': task.id,
                         'status': 'RUNNING', 'process': process})


@login_required
@require_POST
def api_process_on_batch(request, surface: str, pk: int, process: str):
    """LANCER UNE ÉTAPE SUR TOUTES LES CARDS D'UN LOT (2026-11-18, décision de Fabien : « le plus
    simple pour permettre de relancer un sous-process sur toutes les cards filles ») — le ▶ de
    l'étape de la bande d'une card, joué sur chaque fille (`process_views.start_on_batch`). Le lot
    se lit comme « Renommer » (`batch_model_for_app`, lot modifiable par le compte) ; ses éléments,
    dans l'ordre des lignes (`batch_elements`). Rend les cards lancées et celles passées, avec leur
    raison ; 400 quand aucune ne part. Champ `upstreams` (`replay` / `keep`) : la réponse à « rejouer
    un amont coûteux ? » — sans elle, quand la question se pose, RIEN n'est lancé et elle est rendue
    (428, `question` : `process_views.batch_upstream_question`, 2026-12-24). Champ `ask` : la porte
    n'a pas encore l'accord de l'utilisateur (l'outil de l'assistant) — la question est rendue même
    avec une réponse, qui n'est alors que proposée. `of=<card>` (adresse ou champ) : le ▶ du CADRE d'une card source
    (`AppPipeline.lot_steps`, 2026-12-29) — toutes ses variations, dans un ou plusieurs lots, jamais les
    autres cards rangées avec elles."""
    from wama.common.services.batch_plan import variations_of
    from wama.common.utils.batch_common import batch_elements, batch_model_for_app, batch_of, prefetch_batches
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.process_views import start_on_batch
    from wama.common.utils.scoping import editable_or_404

    work_model = PreviewRegistry.get_model(surface)
    batch_model = batch_model_for_app(surface)
    if work_model is None or batch_model is None:
        return JsonResponse({'error': f"{surface} n'a pas de lot"}, status=404)
    of = request.GET.get('of', request.POST.get('of'))
    if of is not None:           # le droit se juge sur la SOURCE, puis card par card ; le lot tient l'une d'elles
        if not of.isdecimal():
            return JsonResponse({'error': 'card source inconnue'}, status=404)
        elements = variations_of(editable_or_404(work_model, request.user, pk=of), active=False)
        prefetch_batches(elements)
        if not any(getattr(batch_of(card), 'pk', None) == pk for card in elements):
            return JsonResponse({'error': "ce lot n'a aucune variation de cette card"}, status=404)
    else:
        elements = batch_elements(editable_or_404(batch_model, request.user, pk=pk), work_model)
    result, refused = start_on_batch(work_model, elements, process,
                                     user=request.user, upstreams=request.POST.get('upstreams') or '',
                                     ask=True if request.POST.get('ask') else None)
    if refused:
        status, message = refused[:2]
        question = {'question': refused[2]} if len(refused) > 2 else {}
        return JsonResponse({'error': message, **question}, status=status)
    if not result['started']:
        reasons = sorted({s['reason'] for s in result['skipped']})
        return JsonResponse({'error': 'Aucune card lancée : ' + ' ; '.join(reasons), **result},
                            status=400)
    return JsonResponse({'success': True, 'process': process, **result})


@login_required
def api_setting_tracks(request, surface: str, pk: int):
    """Les RÉGLAGES DANS LE TEMPS d'une card (2026-12-06, `ROUTE §10.7.15` ①,
    `services/setting_tracks`).

    GET : les réglages qui PEUVENT varier dans cette app (déclarés au schéma ET honorés par un
    process : `trackable`), chacun avec son libellé, sa valeur de la card et comment il est honoré,
    les pistes posées, les formes de passage et les origines. POST (JSON `{name, keys}`) : la piste
    du réglage `name` devient `keys` (liste vide : retirée) — la card du compte ou celle sur laquelle
    il collabore. 400 en le disant pour un réglage qui ne varie pas ou une image clé illisible."""
    import json
    from wama.common.services import setting_tracks
    from wama.common.services.card_history import page_place
    from wama.common.utils import setting_tracks as brick
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import changeable_or_404, visible_or_404

    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'GET ou POST'}, status=405)
    element_model = PreviewRegistry.get_model(surface)
    if element_model is None:
        return JsonResponse({'error': f"surface inconnue : {surface}"}, status=404)
    if request.method == 'POST':
        from wama.common.services.forks import writing
        item = changeable_or_404(element_model, request.user, pk=pk)
        try:
            body = json.loads(request.body or b'{}')
        except ValueError:
            return JsonResponse({'error': 'corps JSON illisible'}, status=400)
        try:
            with writing(request.user, item) as own:   # en « Modification » : sa version, sauf piste refusée
                keys = setting_tracks.set_track(own, str(body.get('name') or ''),
                                                body.get('keys') or [], user=request.user,
                                                place=page_place(body.get('place'), default=''))
        except ValueError as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
        return JsonResponse({'success': True, 'name': body.get('name'), 'keys': keys})
    from wama.common.services.revisions import json_safe
    from wama.common.utils.param_schema import _pget
    item = visible_or_404(element_model, request.user, pk=pk)
    allowed = setting_tracks.trackable(item)
    settings_ = {}
    for name, how in allowed.items():
        label = _pget(setting_tracks.param_of(item._meta.app_label, name), 'label') or name
        settings_[name] = {'label': label, 'honoured': how,
                           'base': json_safe(setting_tracks.base_of(item, name))}
    from django.urls import reverse
    from wama.common.utils.scoping import can_change
    # Les LIGNES d'un éditeur de pistes (la page d'édition, `brick-item-settings.js`, 2026-12-06,
    # `ROUTE §10.7.15` ②) : celles que l'aperçu dit à sa zone temporelle (`face_entries`) — et, pour
    # qui peut modifier la card, où poser un geste : la route d'action des marques, la même.
    return JsonResponse({'settings': settings_,
                         'tracks': setting_tracks.tracks_of(item) if allowed else {},
                         'shapes': list(brick.SHAPES), 'origins': list(brick.ORIGINS),
                         'lanes': setting_tracks.face_entries(item),
                         **({'edit_url': reverse('common:api_marks_edit', args=[surface, pk]),
                             'history_url': reverse('common:api_card_history', args=[surface, pk])}
                            if allowed and can_change(request.user, item) else {})})


@login_required
@require_POST
def api_batch_label(request, surface: str, pk: int):
    """NOMMER UN LOT — POST `label` (vide = effacer le nom, le lot reprend son titre dérivé).

    Même adressage que « Envoyer le lot vers… » (`batch_model_for_app`), mais une ÉCRITURE : le
    lot du compte ou celui sur lequel il COLLABORE (`editable_or_404`, le geste tracé comme une
    modification du lot), jamais un lot seulement reçu en lecture. Rend l'identité recalculée
    (`batch_identity.identity_of`) : la card mère se met à jour sans rechargement de la page."""
    from wama.common.services import batch_identity
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.batch_views import read_settings_payload
    from wama.common.utils.scoping import editable_or_404

    batch_model = batch_model_for_app(surface)
    if batch_model is None:
        return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
    batch = editable_or_404(batch_model, request.user, trace='regle', pk=pk)
    batch_identity.rename(batch, read_settings_payload(request).get('label', ''))
    identity = batch_identity.identity_of(batch)
    return JsonResponse({'ok': True, 'surface': surface, 'pk': pk, 'identity': identity,
                         'title': batch_identity.display_title(identity)})


@login_required
def api_batch_own_settings(request, surface: str, pk: int):
    """Les VALEURS PROPRES des filles d'un lot (2026-11-05, décision de Fabien) — pour chaque
    réglage, les cards qui le tirent de LEUR fichier (`computed`) et celles où il a été réglé à la
    main (`personal`), et la référence du lot. Ce que la ⚙ de la mère et le volet DISENT sous une
    ligne touchée (« 5 gardent leur valeur — remplacer aussi ») ; les gestes eux-mêmes jugent la
    même règle (`batch_settings.own_settings`, `make_batch_views`). Même adressage et même lecture
    que les autres routes communes d'un lot ; un lot que le compte ne voit pas rend 404."""
    from django.shortcuts import get_object_or_404

    from wama.common.services import batch_settings
    from wama.common.utils.batch_common import batch_elements, batch_model_for_app, visible_members
    from wama.common.utils.batch_views import element_declaration
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import visible_or_404

    batch_model, work_model = batch_model_for_app(surface), PreviewRegistry.get_model(surface)
    if batch_model is None or work_model is None:
        return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
    # La lecture des lots de la fabrique (`make_batch_views._batch_read`) : le sien OU reçu ; un
    # modèle de lot non partageable garde le lot du propriétaire.
    batch = (visible_or_404(batch_model, request.user, pk=pk)
             if hasattr(batch_model.objects, 'visible_to')
             else get_object_or_404(batch_model, pk=pk, user=request.user))
    declared = (element_declaration(work_model) or {}).get('schema')
    reference = batch_settings.stored(batch)
    members = visible_members(request.user, batch, batch_elements(batch, work_model))
    own = {}
    for item in members:
        schema = (declared(item) if callable(declared) else declared) or []
        for name, kind in batch_settings.own_settings(item, schema, reference).items():
            own.setdefault(name, {batch_settings.COMPUTED: [], batch_settings.PERSONAL: []})[kind].append(item.pk)
    return JsonResponse({'surface': surface, 'pk': pk, 'total': len(members), 'own': own,
                         'has_reference': reference is not None})


@login_required
def api_batch_order(request, surface: str, pk: int):
    """L'ORDRE D'UN LOT QUI TOURNE (`ROUTE §10.6` 4.5, marche 6) — ce que l'ordonnanceur de lot en
    dit (`batch_plan.lot_progress` : le mode, le cycle en cours, les cards qui attendent, le passage
    d'une répétition), recalculé à chaque lecture, et la BASCULE de son mode.

    GET : l'état, pour qui voit le lot (le sien ou reçu). POST `mode` (`sequential`, `optimized`) :
    `batch_plan.set_mode` sur ses cards ouvertes — le lot du compte ou celui sur lequel il
    collabore ; 400 en le disant pour un mode inconnu ; rend l'état d'après la bascule. Même
    adressage que les autres routes communes d'un lot ; l'outil `set_batch_order` de l'assistant
    appelle cette vue."""
    from django.shortcuts import get_object_or_404

    from wama.common.services import batch_plan
    from wama.common.utils.batch_common import batch_elements, batch_model_for_app
    from wama.common.utils.detail_registry import DetailRegistry
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import editable_or_404, visible_or_404

    if request.method not in ('GET', 'POST'):
        return JsonResponse({'error': 'GET ou POST'}, status=405)
    batch_model, work_model = batch_model_for_app(surface), PreviewRegistry.get_model(surface)
    if batch_model is None or work_model is None:
        return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
    if request.method == 'POST':
        batch = editable_or_404(batch_model, request.user, pk=pk)
    else:
        batch = (visible_or_404(batch_model, request.user, pk=pk)
                 if hasattr(batch_model.objects, 'visible_to')
                 else get_object_or_404(batch_model, pk=pk, user=request.user))
    first = next(iter(batch_elements(batch, work_model)), None)
    if first is None:
        return JsonResponse({'surface': surface, 'pk': pk, 'mode': '', 'decision': {}, 'open': 0,
                             'lines': [], 'switch': {}})
    app_id = DetailRegistry.surface_or_label(work_model)
    switched = None
    if request.method == 'POST':
        from wama.common.utils.batch_views import read_settings_payload
        try:
            switched = batch_plan.set_mode(first, app_id,
                                           str(read_settings_payload(request).get('mode') or ''))
        except ValueError as refusal:
            return JsonResponse({'error': str(refusal)}, status=400)
    return JsonResponse({'surface': surface, 'pk': pk, **batch_plan.lot_progress(first, app_id),
                         **({'success': True, 'switched': switched} if switched is not None else {})})


@login_required
def api_send_batch_to(request, surface: str, pk: int):
    """ENVOYER LE LOT VERS — le résolveur d'`api_envoyer_vers`, pour la card MÈRE (2026-10-14).

    Mêmes trois pièces, aucune nouvelle : les sorties de CHAQUE élément du lot
    (`send_to.batch_outputs`), les destinations dérivées (`send_to.destinations`), et l'endpoint
    qui reçoit (`filemanager:api_import`). Les fichiers partent dans UNE requête : l'import les
    range alors en lot chez la destination (regroupement « par arrivée »), comme une sélection
    de l'arbre de fichiers.

    En PARTIEL ANNONCÉ, comme une sélection (`destinations(partiel=True)`) : un lot peut mêler
    des formats (images et vidéos d'un imager), et chaque destination dit quels fichiers elle
    prend. Les éléments SANS résultat sont comptés (`without_output`) : le menu le dit.
    Même périmètre que l'élément : un lot que le compte VOIT (le sien ou un lot REÇU), dont
    seuls les éléments qu'il voit partent ; un lot qu'il ne voit pas rend 404.
    """
    from django.urls import reverse
    from wama.common.services.send_to import batch_outputs, destinations, format_destinations
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.scoping import visible_or_404

    batch_model = batch_model_for_app(surface)
    if batch_model is None:
        return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
    batch = visible_or_404(batch_model, request.user, pk=pk)

    paths, elements, without_output = batch_outputs(surface, batch, viewer=request.user)
    formats = []
    if not paths:
        # Un lot LATE-BINDING (2026-11-03) : les formats de ses éléments qui ont un résultat ;
        # ceux qui n'en ont pas sont comptés, comme les éléments sans sortie.
        rendered = _rendered_elements(surface, batch, request.user)
        if rendered:
            formats = format_destinations(request.user, rendered[0][1])
            without_output = elements - len(rendered)
    return JsonResponse({
        'ok': True, 'surface': surface, 'pk': pk, 'nature': 'lot',
        # Mêmes clés que le résolveur d'un élément : le client les lit avec le même code.
        'chemins': paths,
        'destinations': destinations(request.user, paths, partiel=True),
        'formats': formats,
        'endpoint': reverse('filemanager:api_import'),
        'elements': elements,
        'without_output': without_output,
    })


def _rendered_elements(surface, batch, user) -> list:
    """`[(élément, formats)]` des éléments d'un lot que `user` voit et qui savent se rendre."""
    from wama.common.services.send_to import rendered_formats
    from wama.common.utils.batch_common import batch_elements
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import listable_by

    model = PreviewRegistry.get_model(surface)
    elements = list(batch_elements(batch, model))
    seen = set(listable_by(model._default_manager.filter(pk__in=[e.pk for e in elements]),
                           user).values_list('pk', flat=True))
    pairs = [(e, rendered_formats(surface, e)) for e in elements if e.pk in seen]
    return [(e, formats) for e, formats in pairs if formats]


@login_required
@require_POST
def api_send_rendered(request, surface: str, pk: int, nature: str = 'element'):
    """ENVOYER VERS, card LATE-BINDING (2026-11-03) — rend les FORMATS choisis (POST JSON
    `{formats: [...]}`) et rend leurs chemins ; le client les POSTe ensuite sur l'import de
    toujours (`filemanager:api_import`), qui les pointe. Mêmes portes que le résolveur : l'élément
    ou le lot que le compte VOIT (404 sinon), et seuls les formats qu'il sait rendre."""
    import json as _json
    from django.urls import reverse
    from wama.common.services.send_to import render_for_sending, rendered_formats
    from wama.common.utils.batch_common import batch_model_for_app
    from wama.common.utils.preview_registry import PreviewRegistry
    from wama.common.utils.scoping import visible_or_404

    try:
        asked = [str(f).lower().lstrip('.') for f in
                 (_json.loads(request.body or b'{}').get('formats') or [])]
    except (ValueError, AttributeError):
        return JsonResponse({'error': 'corps JSON attendu : {"formats": [...]}'}, status=400)
    if nature == 'lot':
        batch_model = batch_model_for_app(surface)
        if batch_model is None:
            return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
        pairs = _rendered_elements(surface, visible_or_404(batch_model, request.user, pk=pk),
                                   request.user)
    else:
        model = PreviewRegistry.get_model(surface)
        if model is None:
            return JsonResponse({'error': f"surface inconnue : {surface}"}, status=404)
        element = visible_or_404(model, request.user, pk=pk)
        pairs = [(element, rendered_formats(surface, element))]
    offered = {entry['format'] for _e, formats in pairs for entry in formats}
    unknown = [f for f in asked if f not in offered]
    if not asked or unknown:
        return JsonResponse({'error': f"format non offert : {', '.join(unknown) or '(aucun)'}",
                             'offered': sorted(offered)}, status=400)
    paths = render_for_sending(surface, [e for e, _f in pairs], asked, request.user)
    if not paths:
        return JsonResponse({'error': "rien n'a pu être rendu"}, status=400)
    return JsonResponse({'ok': True, 'chemins': paths, 'endpoint': reverse('filemanager:api_import')})


@login_required
def api_result_reference(request, surface: str, nature: str, pk: int):
    """RÉSULTAT DE RÉFÉRENCE d'un élément ou d'un lot — le port `reference_result`.

    GET  → la référence posée et la mesure (élément : sa mesure ; lot : la comparaison des
           modèles, `result_evaluation.batch_evaluation`).
    POST → `file` : pose la référence (sur le lot = sur TOUS ses éléments, un seul fichier) ;
           `action=remove` : la retire.

    Même forme que `api_partage` (surface de `PreviewRegistry`, `nature` ∈ {element, lot},
    périmètre de l'utilisateur → 404 sur un pk étranger), parce que c'est le même besoin :
    un geste sur un élément OU sur un lot, que la card et la card mère portent pareil.
    Une surface qui n'a pas déclaré son évaluation (`register_evaluation`) rend 404 : on ne
    reçoit pas une référence que rien ne saurait lire.
    """
    from django.shortcuts import get_object_or_404
    from wama.common.services import result_evaluation as evaluation
    from wama.common.utils.batch_common import batch_elements, batch_model_for_app, lot_measures
    from wama.common.utils.preview_registry import PreviewRegistry

    if nature not in ('element', 'lot'):
        return JsonResponse({'error': f"nature inconnue : {nature}"}, status=404)
    if evaluation.evaluation_spec(surface) is None:
        return JsonResponse({'error': f"{surface} n'évalue pas ses résultats"}, status=404)
    element_model = PreviewRegistry.get_model(surface)
    if element_model is None:
        return JsonResponse({'error': f"surface inconnue : {surface}"}, status=404)

    if nature == 'lot':
        batch_model = batch_model_for_app(surface)
        if batch_model is None:
            return JsonResponse({'error': f"{surface} n'a pas de modèle de lot"}, status=404)
        batch = get_object_or_404(batch_model, pk=pk, user=request.user)
        targets = list(batch_elements(batch, element_model))
    else:
        targets = [get_object_or_404(element_model, pk=pk, user=request.user)]

    def state():
        if nature == 'lot':
            return {'batch': lot_measures(targets)[0]}           # ce que dit sa card mère
        return {'item': evaluation.item_evaluation(surface, targets[0])}

    if request.method == 'GET':
        return JsonResponse({'ok': True, 'surface': surface, 'nature': nature, 'pk': pk,
                             **state()})
    if request.method != 'POST':
        return JsonResponse({'error': 'méthode non autorisée'}, status=405)

    # `request.POST`/`FILES`, jamais `request.body` (multipart consommé par le middleware CSRF).
    if request.POST.get('action') == 'remove':
        removed = evaluation.detach_reference(surface, targets)
        return JsonResponse({'ok': True, 'removed': removed, **state()})
    uploaded = request.FILES.get('file')
    if uploaded is None:
        return JsonResponse({'ok': False, 'reason': 'aucun fichier reçu'}, status=400)
    try:
        report = evaluation.attach_reference(surface, targets, uploaded)
    except evaluation.ReferenceRefused as refusal:
        return JsonResponse({'ok': False, 'reason': str(refusal)}, status=400)
    return JsonResponse({'ok': True, **report, **state()})


@login_required
def api_result_import(request, surface: str, pk: int):
    """RÉSULTAT EXISTANT d'un élément — le port `work_result` : un résultat produit AILLEURS
    (autre outil, version antérieure) qui tient lieu de traitement.

    POST `file` : l'app en fait le résultat de l'élément (`import_result` déclaré), puis il est
    mesuré s'il porte une référence ; `action=remove` : retire le fichier (le résultat reste
    jusqu'à la prochaine relance). Un ÉLÉMENT seulement — un résultat appartient à une entrée.
    Même garde que `api_result_reference` : 404 hors surface qui le déclare, ou pk étranger.
    """
    from django.shortcuts import get_object_or_404
    from wama.common.services import result_evaluation as evaluation
    from wama.common.utils.preview_registry import PreviewRegistry

    spec = evaluation.evaluation_spec(surface)
    if spec is None or spec.import_result is None:
        return JsonResponse({'error': f"{surface} ne reprend pas de résultat existant"}, status=404)
    element_model = PreviewRegistry.get_model(surface)
    if element_model is None:
        return JsonResponse({'error': f"surface inconnue : {surface}"}, status=404)
    item = get_object_or_404(element_model, pk=pk, user=request.user)
    if request.method != 'POST':
        return JsonResponse({'error': 'méthode non autorisée'}, status=405)

    if request.POST.get('action') == 'remove':
        return JsonResponse({'ok': True, 'removed': evaluation.detach_result(surface, item)})
    uploaded = request.FILES.get('file')
    if uploaded is None:
        return JsonResponse({'ok': False, 'reason': 'aucun fichier reçu'}, status=400)
    try:
        report = evaluation.attach_result(surface, item, uploaded)
    except evaluation.ReferenceRefused as refusal:
        return JsonResponse({'ok': False, 'reason': str(refusal)}, status=400)
    return JsonResponse({'ok': True, **report, 'item': evaluation.item_evaluation(surface, item)})


@login_required
def api_item_for_path(request):
    """L'ÉLÉMENT dont un fichier de `media/` est la SORTIE — pour le menu de l'arbre (2026-09-18).

    GET `?path=<relatif à MEDIA_ROOT>` → `{ok, surface, pk}` ; `surface` et `pk` sont `null`
    quand le fichier n'est la sortie déclarée d'aucun élément de l'utilisateur (dépôt
    temporaire, entrée d'app, montage). Lecture seule : les gestes eux-mêmes (partage,
    médiathèque, RAG) passent ensuite par LEURS endpoints, ceux que le menu d'une card appelle
    déjà — ce résolveur ne fait que rendre les coordonnées qu'une card porte dans son HTML.

    La garde de CHEMIN est celle de l'import (`is_path_readable`), pas une copie — même règle
    que `api_envoyer_vers_chemins`.
    """
    from wama.common.services.send_to import item_for_output_path
    from wama.filemanager.views import is_path_readable

    chemin = (request.GET.get('path') or '').replace('\\', '/').lstrip('/')
    if not chemin:
        return JsonResponse({'error': 'Aucun chemin fourni'}, status=400)
    if not is_path_readable(chemin, request.user):
        return JsonResponse({'error': 'Access denied'}, status=403)
    surface, element = item_for_output_path(request.user, chemin)
    return JsonResponse({'ok': True, 'path': chemin, 'surface': surface,
                         'pk': element.pk if element is not None else None})


@login_required
def api_media_probe(request):
    """Les PROPRIÉTÉS d'un fichier DÉSIGNÉ (durée, codec…) — pour une card qui en dérive un
    réglage avant de créer quoi que ce soit (2026-10-04 : la durée du composer reprend celle de
    la chanson à reprendre). Un fichier téléversé se lit chez le client ; un fichier désigné
    (médiathèque, arbre) n'a que son chemin — d'où cette sonde.

    GET `?path=<relatif à MEDIA_ROOT>` → `{ok, media_type, duration, duration_display,
    properties, attributes, proposals}`. Garde = celle de la DÉSIGNATION (`media_paths.designate` :
    confinement puis `readable_by`) : on ne sonde que ce que l'utilisateur pourrait désigner. Sonde
    mise en cache par fichier (`probe_media_cached`).

    POST `file` (2026-10-29) : un fichier TÉLÉVERSÉ, que le navigateur ne sait pas lire (la couche
    texte d'un PDF) — sondé dans un fichier jetable (`ReceivedInput.readable_path`), rien n'est
    gardé. `properties=a,b` : les propriétés d'entrée demandées (`media_probe.INPUT_PROPERTIES`,
    celles de `Param.default_from`) → `proposals: {propriété: {value, note}}`."""
    from wama.common.utils.media_paths import (OutsideMediaRoot, ReceivedInput, readable_by,
                                               resolve_media_file)
    from wama.common.utils.media_probe import input_property, probe_media, probe_media_cached

    asked = [p for p in (request.POST.get('properties') or request.GET.get('properties') or ''
                         ).split(',') if p]
    uploaded = request.FILES.get('file') if request.method == 'POST' else None

    def read_proposals(info, path):
        # Pendant que le fichier est lisible : `has_staves` (2026-11-08) le lit lui-même.
        return {name: proposal for name in asked
                for proposal in [input_property(info, name, path)] if proposal is not None}

    if uploaded is not None:
        try:
            with ReceivedInput(uploaded.name, uploaded).readable_path() as path:
                info = probe_media(path)
                proposals = read_proposals(info, path)
        except Exception:
            info, proposals = {}, {}
    else:
        try:
            abs_path, rel = resolve_media_file(request.GET.get('path') or '')
        except (OutsideMediaRoot, FileNotFoundError, ValueError):
            return JsonResponse({'error': 'Fichier introuvable'}, status=404)
        if not readable_by(rel, request.user):
            return JsonResponse({'error': 'Access denied'}, status=403)
        info = probe_media_cached(abs_path)
        proposals = read_proposals(info, abs_path)
    return JsonResponse({'ok': True, 'proposals': proposals, **{k: info.get(k) for k in (
        'media_type', 'duration', 'duration_display', 'properties', 'attributes')}})


@login_required
def api_envoyer_vers_chemins(request):
    """ENVOYER VERS depuis le GESTIONNAIRE DE FICHIERS — le MÊME résolveur, entré par des CHEMINS.

    Unifié le 2026-09-14 (demande de Fabien). L'arbre calculait ses destinations CHEZ LE CLIENT
    (`WAMA_APP_CATALOG` × `WAMA_FILEMANAGER_IMPORTERS`) quand la card les demandait AU SERVEUR :
    deux dérivations des mêmes conditions, qui divergeaient déjà — l'arbre ne vérifiait pas
    l'ACCÈS à l'app. Une seule source désormais : `send_to.destinations`.

    POST, corps JSON : `{"paths": [...]}` (un fichier ou une sélection) ou `{"folder": "..."}`
    (dossier entier). Lecture seule — l'envoi reste `filemanager:api_import`, rendu en `endpoint`.
    """
    import json

    from django.urls import reverse
    from wama.common.services.send_to import destinations, destinations_dossier
    from wama.filemanager.views import is_path_allowed, is_path_readable

    if request.method != 'POST':
        return JsonResponse({'error': 'POST attendu'}, status=405)
    try:
        data = json.loads(request.body or b'{}')
    except (ValueError, TypeError):
        return JsonResponse({'error': 'JSON invalide'}, status=400)
    endpoint = reverse('filemanager:api_import')

    # La garde de CHEMIN est celle de l'import, pas une copie : un chemin que l'import refuserait
    # n'obtient pas non plus de menu (même mot, même porte).
    dossier = (data.get('folder') or '').strip() if isinstance(data, dict) else ''
    if dossier:
        if not is_path_allowed(dossier, request.user):
            return JsonResponse({'error': 'Access denied'}, status=403)
        return JsonResponse({'ok': True, 'folder': dossier, 'chemins': [],
                             'destinations': destinations_dossier(request.user, dossier),
                             'endpoint': endpoint})

    chemins = [c for c in (data.get('paths') or []) if isinstance(c, str) and c] \
        if isinstance(data, dict) else []
    if not chemins:
        return JsonResponse({'error': 'Aucun chemin fourni'}, status=400)
    if not all(is_path_readable(c, request.user) for c in chemins):
        return JsonResponse({'error': 'Access denied'}, status=403)
    return JsonResponse({'ok': True, 'chemins': chemins,
                         'destinations': destinations(request.user, chemins,
                                                      partiel=len(chemins) > 1),
                         'endpoint': endpoint})
