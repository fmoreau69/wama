"""
Model Manager Views - Dashboard and API endpoints.
"""

import json
import logging
from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.http import require_GET, require_http_methods, require_POST
from django.contrib.auth.decorators import login_required, user_passes_test

from .services.model_registry import ModelRegistry
from .services.memory_manager import MemoryManager
from .services.format_converter import FormatConverter
from .services.memory_monitor import WAMAMemoryMonitor
from .services.memory_diagnostics import MemoryDiagnostics
from .services.memory_cleaner import WAMAMemoryCleaner, get_memory_cleaner
from wama.common.services.protection_context import note, scoped
from wama.common.services.system_monitor import SystemMonitor
from wama.common.utils.format_policy import preferred_format
from wama.common.utils.volet import volet

logger = logging.getLogger(__name__)


def is_admin_or_dev(user):
    """
    Garde des 52 vues du model_manager — DÉLÈGUE au point unique de décision.

    ⚠ Elle décidait seule jusqu'au 27/08 (S2, mesure « qui contourne `accessible()` ») :
    `is_superuser or is_staff or groups in ('admin','dev')`. C'était un SECOND barème, hérité des
    Groups de la migration `accounts/0002`, antérieur aux tiers — et il ignorait
    `UserProfile.account_tier`. Conséquence mesurable : un compte au tier **développeur**, que la
    politique déclarée autorise explicitement (`min_tier='developpeur'`), était refusé ici. Deux
    barèmes pour une même question ne restent d'accord que par chance.

    La forme est conservée (52 décorateurs inchangés) ; seule la DÉCISION change de domicile.

    ⚠ Depuis le 2026-10-13 (décision de Fabien) le model manager est une page des REGISTRES : le
    LIRE relève de leur droit (tout compte), le GÉRER de leur règle unique —
    `can_manage_registries`, celle qui permet d'actualiser un registre. Le droit `model_manager`
    qu'elle lisait mêlait les deux.
    """
    from wama.accounts.permissions import can_manage_registries
    return can_manage_registries(user)


def _list_bar(request) -> dict:
    """Ce que la barre commune propose sur la page des modèles : ses facettes, ses tris, et ce que l'adresse demande —
    `?filter=<état>` (le mot des files) et `?model=<clé>`, par où la supervision mène à un modèle ou aux candidats.

    Aucun libellé n'est écrit ici quand il est déclaré ailleurs : les types (`ModelType`), les sources
    (`source_options`), l'échelle des anneaux et les coûts (`external_sources`)."""
    from wama.common import external_sources as xs

    from .models import AIModel, ModelType, source_options
    held = list(AIModel.objects.catalogue_visible_to(request.user).order_by().values_list('source', 'model_type').distinct())
    types = {kind for _source, kind in held}
    facets = [
        {'cle': 'type', 'label': 'Type', 'options': {t.value: t.label for t in ModelType if t.value in types}},
        {'cle': 'source', 'label': 'Source', 'tous': 'Toutes', 'groups': source_options(source for source, _kind in held)},
        {'cle': 'format', 'label': 'Format', 'options': {
            'safetensors': 'Safetensors', 'onnx': 'ONNX', 'pt': 'PyTorch (.pt, .pth)', 'bin': 'Binaire (.bin)',
            'gguf': 'GGUF (Ollama)', 'unknown': 'Inconnu'}},
        {'cle': 'origin', 'label': 'Origine', 'tous': 'Toutes', 'options': {
            xs.LOCAL_ORIGIN_KEY: xs.LOCAL_ORIGIN_LABEL,
            **{h: xs.CLOUD_ORIGIN_LABELS[h] for h in xs.HOSTING_SCALE if h in xs.CLOUD_ORIGIN_LABELS},
            'cloud': 'Tous les distants'}},
        # Un modèle local ne coûte rien : il ne porte pas la facette, il en sort.
        {'cle': 'cost', 'label': 'Coût', 'options': dict(xs.COST_TIERS)},
        # La règle d'admission commune (`allowed_cloud_keys`) : ce que mon profil ouvre, ce que le tirage peut prendre.
        {'cle': 'mine', 'label': 'Pour moi', 'options': {
            'open': 'Ouverts par mon profil', 'drawn': 'Tirables en automatique'}},
        # Les candidats de la prospection ne se montrent que demandés (`apart`) : le catalogue est ce dont on dispose.
        {'cle': 'state', 'label': 'État', 'apart': 'proposed', 'valeur': request.GET.get('filter', ''), 'options': {
            'loaded': 'En mémoire', 'downloaded': 'Téléchargés', 'not-downloaded': 'Non téléchargés',
            'needs-conversion': 'À convertir', 'proposed': '✨ Proposés par IA',
            'unused': 'Inutilisés ou dominés (désinstallation proposée)'}},
    ]
    return {'facets': facets, 'q': request.GET.get('model', ''), 'sort_options': [
        ('name:asc', 'Nom'), ('vram:asc', "VRAM (la plus faible d'abord)"), ('vram:desc', "VRAM (la plus forte d'abord)"),
        ('perf:desc', 'Performance (rang dans son banc)'), ('confidence:desc', 'Confiance (proposés)'),
        ('disk:asc', "Disque (le plus léger d'abord)"), ('origin:asc', "Origine (la plus proche d'abord)")]}


@login_required
def index(request):
    """Main Model Manager dashboard - fast initial load, models loaded via AJAX.

    Lisible par tout compte (le middleware la garde sous le droit des Registres) ; `can_manage`
    ôte de la page les gestes et les relevés d'infrastructure, que leurs routes refusent de
    toute façon à un non-développeur."""
    can_manage = is_admin_or_dev(request.user)
    # Les installations EN COURS dont le worker est mort se closent (2026-11-06) — la
    # réconciliation que chaque page d'app fait à son ouverture, LA brique commune ; en tâche de
    # fond, la page n'attend rien.
    from wama.common.utils.process_control import reconcile_queue_of
    from .models import InstallEvent
    reconcile_queue_of(InstallEvent, request.user)
    # Get memory stats from centralized SystemMonitor
    stats = SystemMonitor.get_model_manager_stats() if can_manage else {
        'cpu_info': None, 'gpu_info': None, 'system_info': None}

    from django.urls import reverse

    context = {
        **_list_bar(request),
        # Les tuiles naissent dans le navigateur, de `api_models_db` : une liste VIVANTE.
        'live_list': True, 'placeholder': 'Rechercher (nom, description, origine…)',
        'can_manage': can_manage,
        # Par le contexte et non par `{% url %}` : un gabarit relu avant le rechargement des workers
        # citerait des routes encore inconnues (500) ; sans ces clés, la section ne s'affiche pas.
        'services_api': reverse('model_manager:api_services'),
        'services_control_api': reverse('model_manager:api_service_control'),
        'cpu_info': stats['cpu_info'],
        'gpu_info': stats['gpu_info'],
        'system_info': stats['system_info'],
        # « Demander la promotion » d'un modèle d'auteur : la route commune (`ROADMAP §29` 6a).
        'promotion_api': reverse('common:api_promotion_request'),
        # Le volet DÉCLARE ce que la page remplit (une page du compte n'a plus de défaut,
        # 2026-10-20) : l'inspecteur et la file des propositions (Paramètres), les actions du
        # modèle, et les ressources système pour qui gère — la section Médias n'a rien d'autre.
        # Sans cette déclaration, la page perdait TOUT son volet (relevé le jour même).
        'volet': volet(medias=can_manage),
    }

    return render(request, 'model_manager/index.html', context)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_models_list(request):
    """API: Get all models with their status."""
    registry = ModelRegistry()
    models = registry.discover_all_models()

    return JsonResponse({
        'success': True,
        'models': [
            {
                'id': m.id,
                'name': m.name,
                'type': m.model_type.value,
                'source': m.source.value,
                'description': m.description,
                'platform_ref': m.platform_ref,
                'vram_gb': m.vram_gb,
                'ram_gb': m.ram_gb,
                'is_loaded': m.is_loaded,
                'is_downloaded': m.is_downloaded,
                # Format : le recommandé se DÉRIVE du moteur déclaré (`format_policy`)
                'format': m.format,
                'preferred_format': preferred_format(m.composition),
                'can_convert_to': m.can_convert_to,
            }
            for m in models.values()
        ],
        'count': len(models),
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_memory_stats(request):
    """API: Get current memory statistics from centralized SystemMonitor."""
    stats = SystemMonitor.get_model_manager_stats()
    return JsonResponse({
        'success': True,
        'cpu': stats['cpu_info'],
        'gpu': stats['gpu_info'],
        'system': stats['system_info'],
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_unload_model(request):
    """API: Unload a specific model."""
    try:
        data = json.loads(request.body)
        model_id = data.get('model_id')

        if not model_id:
            return JsonResponse({'success': False, 'error': 'model_id required'}, status=400)

        # Où qu'il vive : un modèle est dans le process qui l'a chargé, rarement gunicorn.
        from wama.common.services.resource_governor import unload_resident
        success, message = unload_resident(model_id)

        # Get updated memory stats from centralized monitor
        stats = SystemMonitor.get_model_manager_stats()

        return JsonResponse({
            'success': success,
            'model_id': model_id,
            'message': message,
            'memory': stats['gpu_info'],
        })
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_unload_model: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_clear_gpu(request):
    """API: Clear all GPU memory — in every process (a human gesture, `clear_gpu_memory`)."""
    success = MemoryManager.clear_gpu_memory(everywhere=True)

    # Get updated stats from centralized monitor
    stats = SystemMonitor.get_model_manager_stats()

    return JsonResponse({
        'success': success,
        'message': 'GPU memory cleared' if success else 'Failed to clear GPU memory',
        'memory': stats['gpu_info'],
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_debug_stats(request):
    """API: Debug endpoint showing raw system stats."""
    import psutil
    import os
    import sys
    from wama.common.services.system_monitor import IS_WSL

    # Raw psutil values (WSL/Linux VM values)
    mem = psutil.virtual_memory()

    # Check all disk partitions visible to psutil
    disk_info = []
    try:
        for partition in psutil.disk_partitions():
            try:
                usage = psutil.disk_usage(partition.mountpoint)
                disk_info.append({
                    'device': partition.device,
                    'mountpoint': partition.mountpoint,
                    'fstype': partition.fstype,
                    'total_gb': round(usage.total / (1024**3), 1),
                    'used_gb': round(usage.used / (1024**3), 1),
                    'free_gb': round(usage.free / (1024**3), 1),
                })
            except (PermissionError, OSError):
                disk_info.append({
                    'device': partition.device,
                    'mountpoint': partition.mountpoint,
                    'error': 'Cannot access',
                })
    except Exception as e:
        disk_info = [{'error': str(e)}]

    # All stats from SystemMonitor (will use Windows host stats if in WSL)
    all_stats = SystemMonitor.get_all_stats()

    return JsonResponse({
        'environment': {
            'python_executable': sys.executable,
            'cwd': os.getcwd(),
            'platform': sys.platform,
            'pid': os.getpid(),
            'is_wsl': IS_WSL,
        },
        'psutil_raw_wsl': {
            'note': 'These are WSL VM values, not Windows host values',
            'total_bytes': mem.total,
            'total_gb': round(mem.total / (1024**3), 2),
            'available_bytes': mem.available,
            'available_gb': round(mem.available / (1024**3), 2),
            'used_bytes': mem.used,
            'used_gb': round(mem.used / (1024**3), 2),
            'percent': mem.percent,
        },
        'wsl_disks': disk_info,
        'system_monitor': all_stats,
    })


# =============================================================================
# Format Conversion API Endpoints
# =============================================================================

@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_format_stats(request):
    """API: Get format statistics and policy compliance."""
    converter = FormatConverter()
    stats = converter.get_format_stats()

    return JsonResponse({
        'success': True,
        'formats': stats['formats'],
        'compliance': stats['compliance'],
        'by_engine': stats['by_engine'],
        'total_models': stats['total_models'],
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_conversion_suggestions(request):
    """API: Get suggested format conversions based on policy."""
    from dataclasses import asdict
    suggestions = [asdict(s) for s in FormatConverter().scan_and_suggest()]
    return JsonResponse({'success': True, 'suggestions': suggestions, 'count': len(suggestions)})


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_convert_model(request):
    """API: Convert a model to a different format."""
    try:
        data = json.loads(request.body)
        model_path = data.get('model_path')
        target_format = data.get('target_format')
        model_type = data.get('model_type')
        keep_original = data.get('keep_original', True)

        if not model_path:
            return JsonResponse({'success': False, 'error': 'model_path required'}, status=400)
        if not target_format:
            return JsonResponse({'success': False, 'error': 'target_format required'}, status=400)

        converter = FormatConverter()
        result = converter.convert_model(
            model_path,
            target_format,
            model_type=model_type,
            keep_original=keep_original,
        )

        return JsonResponse({
            'success': result.success,
            'message': result.message,
            'source_path': result.source_path,
            'target_path': result.target_path,
            'source_format': result.source_format,
            'target_format': result.target_format,
            'size_before_mb': result.size_before_mb,
            'size_after_mb': result.size_after_mb,
        })

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_convert_model: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_batch_convert(request):
    """API: Batch convert multiple models."""
    try:
        data = json.loads(request.body)
        model_paths = data.get('model_paths', [])
        target_format = data.get('target_format')
        model_type = data.get('model_type')
        keep_originals = data.get('keep_originals', True)

        if not model_paths:
            return JsonResponse({'success': False, 'error': 'model_paths required'}, status=400)
        if not target_format:
            return JsonResponse({'success': False, 'error': 'target_format required'}, status=400)

        converter = FormatConverter()
        results = converter.batch_convert(
            model_paths,
            target_format,
            model_type=model_type,
            keep_originals=keep_originals,
        )

        # Summarize results
        success_count = sum(1 for r in results.values() if r.success)
        failed_count = len(results) - success_count

        return JsonResponse({
            'success': True,
            'total': len(results),
            'success_count': success_count,
            'failed_count': failed_count,
            'results': {
                path: {
                    'success': r.success,
                    'message': r.message,
                    'target_path': r.target_path,
                }
                for path, r in results.items()
            },
        })

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_batch_convert: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_conversion_options(request):
    """API: Get available conversion options for a model — a weight file, a folder or a catalogue
    key (`format_converter.conversion_options`, shared with `tool_api.get_model_formats`)."""
    from .services.format_converter import conversion_options

    model_path = request.GET.get('model_path')
    if not model_path:
        return JsonResponse({'success': False, 'error': 'model_path required'}, status=400)
    options = conversion_options(model_path)
    if options is None:
        return JsonResponse({'success': False,
                             'error': f"no convertible weight file for « {model_path} »"},
                            status=404)
    return JsonResponse({'success': True, **options})


# =============================================================================
# Memory Management API Endpoints
# =============================================================================

@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_memory_detailed(request):
    """API: Get detailed memory usage (RAM + GPU + Process)."""
    monitor = WAMAMemoryMonitor()
    summary = monitor.get_summary()

    return JsonResponse({
        'success': True,
        **summary,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_tracked_models(request):
    """API: modèles RÉSIDENTS en VRAM, LUS DANS LE REGISTRE PARTAGÉ.

    Lisait `WAMAMemoryTracker.get_summary()`, un registre de process que personne
    n'alimentait : le panneau « modèles suivis » de `/model_manager/` affichait 0 en
    permanence. Même remède que `api_idle_models` — le gouverneur voit tous les
    process (workers Celery, service TTS, web).
    """
    from wama.common.services.resource_governor import (
        idle_models as idle_partages, other_holders, resident_models,
    )

    residents = resident_models()
    inactifs = {m['model_key'] for m in idle_partages(300)}
    # Les détenteurs sans modèle du catalogue (sous-processus…) comptent dans le total : le
    # panneau les taisait (2026-11-02).
    others = other_holders()

    return JsonResponse({
        'success': True,
        'total_tracked_mb': round((sum(residents.values()) + sum(others.values())) * 1024, 1),
        'other_holders': {name: round(gb, 2) for name, gb in others.items()},
        'total_registered': len(residents),
        'active_count': len(residents) - len(inactifs & set(residents)),
        'idle_count': len(inactifs & set(residents)),
        'models': {
            cle: {
                'model_id': cle,
                'size_mb': round(gb * 1024, 1),
                'vram_gb': gb,
                'source': cle.split(':', 1)[0],
                'status': 'idle' if cle in inactifs else 'active',
            }
            for cle, gb in residents.items()
        },
    })


@login_required
@require_POST
def api_vram_grant(request):
    """L'utilisateur ACCEPTE que toute la carte soit libérée pour un item qui attend des
    ressources (B1, 2026-09-20 — reformulation de Fabien : la saturation PROPOSE, elle
    n'autorise plus ; jamais de déchargement d'office).

    Corps JSON : `{"app": "imager", "item": 7}`. L'accord est enregistré au gouverneur avec
    l'utilisateur qui l'a donné ; c'est le squelette — qui connaît l'item — qui l'honore
    seulement s'il vient du propriétaire ou d'un admin. La re-livraison suivante de l'item
    (≤ 45 s) demande alors aux services de se décharger et lance dès que la sonde le permet.
    """
    import json as _json

    from wama.common.services.resource_governor import grant_release

    try:
        data = _json.loads(request.body or '{}')
    except ValueError:
        return JsonResponse({'success': False, 'error': 'JSON invalide'}, status=400)
    app_id = str(data.get('app') or '').strip()
    item_id = data.get('item')
    if not app_id or item_id in (None, ''):
        return JsonResponse({'success': False, 'error': 'app et item requis'}, status=400)
    # Garde PROPRE de la route (2026-09-27) : on n'accorde que pour un élément qu'on POSSÈDE
    # (`owned_or_404`, la règle commune des mutations), ou en admin. Le squelette refait le
    # contrôle au moment d'honorer l'accord (`task_skeleton._grant_honoured`) ; sans celui-ci,
    # n'importe qui pouvait déposer un accord sur l'élément d'un autre (sans effet, mais écrit).
    from wama.accounts.permissions import is_admin_tier
    if not is_admin_tier(request.user):
        from wama.common.utils.detail_registry import DetailRegistry
        from wama.common.utils.scoping import owned_or_404
        entry = DetailRegistry.get(app_id)
        if not entry:
            return JsonResponse({'success': False, 'error': f'app inconnue : {app_id}'},
                                status=404)
        owned_or_404(entry['model'], request.user, pk=item_id)
    ok = grant_release(app_id, item_id, user_id=request.user.pk)
    return JsonResponse({'success': bool(ok),
                         'message': ("Accord enregistré : la carte sera libérée pour cet élément "
                                     "à sa prochaine tentative (moins d'une minute) ; un service "
                                     "au travail finit d'abord sa tâche, l'accord l'attend.") if ok
                         else "Gouverneur indisponible (Redis) — accord non enregistré."},
                        status=200 if ok else 503)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_idle_models(request):
    """API: modèles résidents inactifs, LUS DANS LE REGISTRE PARTAGÉ.

    Lisait `WAMAMemoryTracker`, un singleton de process qui n'est alimenté par
    personne (aucun appel à `register_model` dans le dépôt) ET qui, même alimenté,
    ne verrait que le process courant — or cette vue tourne dans gunicorn tandis que
    les modèles vivent dans les workers Celery et le service TTS. La liste était donc
    vide en toutes circonstances.
    """
    from wama.common.services.resource_governor import idle_models as idle_partages

    idle_threshold = int(request.GET.get('threshold', 300))  # Default 5 min
    inactifs = idle_partages(idle_threshold)

    return JsonResponse({
        'success': True,
        'threshold_seconds': idle_threshold,
        'idle_models': [
            {
                'model_id': m['model_key'],
                'idle_time_seconds': m['idle_seconds'],
                'idle_time_minutes': m['idle_minutes'],
                'size_mb': round(m['vram_gb'] * 1024, 1),
                'vram_gb': m['vram_gb'],
                'never_used': m['jamais_utilise'],
                'owner': m['owner'],
                'source': m['model_key'].split(':', 1)[0],
            }
            for m in inactifs
        ],
        'count': len(inactifs),
        'total_size_mb': round(sum(m['vram_gb'] for m in inactifs) * 1024, 1),
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_services(request):
    """API: l'état des services uvicorn et de la surveillance qui exécute les ordres — et, pour un
    administrateur, celui des workers, du serveur web et de WAMA entier (`processes`)."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.utils.service_supervision import services_overview
    overview = services_overview()
    if not is_admin_tier(request.user):
        overview.pop('processes', None)
    return JsonResponse({'success': True, **overview})


def _reconfirmed(request, password: str, *, window: bool = True) -> bool:
    """Le mot de passe WAMA de l'administrateur, revérifié par l'authentification de Django (LDAP
    compris) ; une reconfirmation vaut `REAUTH_WINDOW_S` pour la session. Jamais le mot de passe
    système : ce qui l'exigerait n'est pas relançable d'ici (`service_supervision`, en-tête).
    `window=False` : le mot de passe est redemandé quoi qu'il en soit — WAMA entier (décision de
    Fabien, 2026-11-11 : « à chaque fois », sa relance dure plus que la fenêtre)."""
    import time

    from django.contrib.auth import authenticate

    from wama.common.utils.service_supervision import REAUTH_WINDOW_S
    if window and time.time() < float(request.session.get('process_reauth_until') or 0):
        return True
    if not password:
        return False
    if authenticate(request, username=request.user.get_username(), password=password) is None:
        return False
    request.session['process_reauth_until'] = time.time() + REAUTH_WINDOW_S
    return True


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_service_control(request):
    """API: dépose un ordre, exécuté par la surveillance — un service (`start`, `stop`, `restart`),
    ou, pour un ADMINISTRATEUR, la relance d'un worker, de tous les workers, de la passerelle, d'un
    serveur MCP, du serveur web ou de WAMA entier (2026-11-11, 2026-11-12).
    Un geste qui coupe un travail (`needs_password`) exige le mot de passe WAMA (`password`)."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.utils import service_supervision as supervision
    try:
        data = json.loads(request.body or b'{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'JSON invalide.'}, status=400)
    key, action = str(data.get('service') or ''), str(data.get('action') or '')
    if key in supervision.declared_services():
        accepted, message = supervision.control_service(key, action)
    else:
        if not is_admin_tier(request.user):
            return JsonResponse({'success': False, 'error': "Relancer un processus de WAMA est "
                                 "réservé à un administrateur."}, status=403)
        cuts = supervision.needs_password(key, action)
        if cuts and not _reconfirmed(request, str(data.get('password') or ''),
                                     window=key != supervision.WAMA):
            return JsonResponse({'success': False, 'needs_password': True,
                                 'error': "Ce geste coupe un travail en cours : confirmez avec votre "
                                          "mot de passe WAMA."}, status=403)
        accepted, message = supervision.control_process(key, action)
        if accepted:
            logger.warning("[processus] %s : %s demandé par %s", key, action, request.user)
            if cuts:
                from wama.common.utils.notifications import notify_admins
                # « Ouvrir » mène à la page d'où la relance se suit (2026-11-12 : ces 16
                # notifications n'avaient rien à ouvrir).
                from django.urls import reverse
                notify_admins('process_restart', f"Relance demandée : {key}",
                              f"{request.user} a demandé : {message}",
                              url=reverse('model_manager:index'))
    if not accepted:
        return JsonResponse({'success': False, 'error': message}, status=409)
    return JsonResponse({'success': True, 'message': message})


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_large_objects(request):
    """API: Get large objects in memory."""
    min_size_mb = float(request.GET.get('min_size_mb', 10))

    large_objects = MemoryDiagnostics().find_large_objects(min_size_mb)

    return JsonResponse({
        'success': True,
        'min_size_mb': min_size_mb,
        'large_objects': [
            {
                'type': obj.obj_type,
                'size_mb': round(obj.size_mb, 2),
                'ref_count': obj.ref_count,
            }
            for obj in large_objects[:20]  # Limit to 20
        ],
        'count': len(large_objects),
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_cleanup_idle(request):
    """API: Clean up idle models — in every process (a human gesture, `_unload_model`)."""
    cleaner = get_memory_cleaner()
    result = cleaner.cleanup_idle_models(everywhere=True)

    return JsonResponse({
        'success': result.success,
        'models_unloaded': result.models_unloaded,
        'memory_freed_mb': result.memory_freed_mb,
        'gc_collected': result.gc_collected,
        'ram_before_percent': result.ram_before_percent,
        'ram_after_percent': result.ram_after_percent,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_aggressive_cleanup(request):
    """API: Aggressive cleanup of all memory — in every process (a human gesture)."""
    cleaner = get_memory_cleaner()
    result = cleaner.aggressive_cleanup(everywhere=True)

    return JsonResponse({
        'success': result.success,
        'models_unloaded': result.models_unloaded,
        'memory_freed_mb': result.memory_freed_mb,
        'gc_collected': result.gc_collected,
        'gpu_cache_cleared': result.gpu_cache_cleared,
        'ram_before_percent': result.ram_before_percent,
        'ram_after_percent': result.ram_after_percent,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_backup_db(request):
    """API: sauvegarde la base (pg_dump) + copie sur l'espace distant.

    Synchrone : suffisant tant que le dump reste de l'ordre de la dizaine de secondes.
    À basculer sur Celery si la base grossit au point de dépasser le timeout HTTP.
    """
    from io import StringIO
    from django.core.management import call_command
    from django.core.management.base import CommandError

    out = StringIO()
    try:
        call_command('backup_db', stdout=out, stderr=out)
    except CommandError as exc:
        return JsonResponse({'success': False, 'error': str(exc)}, status=500)

    lines = [l for l in out.getvalue().splitlines() if l.strip()]
    return JsonResponse({'success': True, 'lines': lines})


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_clear_gpu_cache(request):
    """API: Clear GPU VRAM cache only."""
    cleaner = get_memory_cleaner()
    success = cleaner.clear_gpu_cache()

    monitor = WAMAMemoryMonitor()
    gpus = monitor.get_gpu_usage()

    return JsonResponse({
        'success': success,
        'message': 'GPU cache cleared' if success else 'Failed to clear GPU cache',
        'gpus': [
            {
                'device': gpu.device,
                'allocated_gb': gpu.allocated_gb,
                'free_gb': gpu.free_gb,
                'utilization_percent': gpu.utilization_percent,
            }
            for gpu in gpus
        ],
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_force_gc(request):
    """API: Force Python garbage collection."""
    cleaner = get_memory_cleaner()
    collected = cleaner.force_gc()

    monitor = WAMAMemoryMonitor()
    ram = monitor.get_ram_usage()

    return JsonResponse({
        'success': True,
        'gc_collected': collected,
        'ram_percent': ram.percent,
        'ram_available_gb': ram.available_gb,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_unload_model_by_id(request):
    """API: Unload a specific tracked model."""
    try:
        data = json.loads(request.body)
        model_id = data.get('model_id')

        if not model_id:
            return JsonResponse({'success': False, 'error': 'model_id required'}, status=400)

        # Où qu'il vive : un modèle est dans le process qui l'a chargé, rarement gunicorn.
        from wama.common.services.resource_governor import unload_resident
        success, message = unload_resident(model_id)

        return JsonResponse({
            'success': success,
            'model_id': model_id,
            'message': message,
        })

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_unload_model_by_id: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_cleaner_status(request):
    """API: Get memory cleaner status and history."""
    cleaner = get_memory_cleaner()
    status = cleaner.get_status()
    history = cleaner.get_history(limit=10)

    return JsonResponse({
        'success': True,
        'status': status,
        'history': history,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_cleaner_configure(request):
    """API: Configure the memory cleaner."""
    try:
        data = json.loads(request.body)

        cleaner = get_memory_cleaner()
        cleaner.configure(
            check_interval=data.get('check_interval'),
            idle_threshold=data.get('idle_threshold'),
            ram_warning_threshold=data.get('ram_warning_threshold'),
            ram_critical_threshold=data.get('ram_critical_threshold'),
        )

        return JsonResponse({
            'success': True,
            'status': cleaner.get_status(),
        })

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_cleaner_configure: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_cleaner_start(request):
    """API: Start the automatic memory cleaner."""
    cleaner = get_memory_cleaner()
    cleaner.start()

    return JsonResponse({
        'success': True,
        'message': 'Memory cleaner started',
        'status': cleaner.get_status(),
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_cleaner_stop(request):
    """API: Stop the automatic memory cleaner."""
    cleaner = get_memory_cleaner()
    cleaner.stop()

    return JsonResponse({
        'success': True,
        'message': 'Memory cleaner stopped',
        'status': cleaner.get_status(),
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_memory_snapshot(request):
    """API: Take a memory snapshot for tracking."""
    label = request.GET.get('label', '')

    monitor = WAMAMemoryMonitor()
    snapshot = monitor.take_snapshot(label)

    return JsonResponse({
        'success': True,
        'snapshot': snapshot.to_dict(),
    })


# =============================================================================
# Remote Backup API Endpoints
# =============================================================================

@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_backup_status(request):
    """API: Get remote backup service status."""
    from .services.remote_backup import get_backup_service

    service = get_backup_service()
    status = service.get_status()

    return JsonResponse({
        'success': True,
        **status,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_backup_list(request):
    """API: List existing backups on remote storage."""
    from .services.remote_backup import get_backup_service

    format_type = request.GET.get('format')
    model_type = request.GET.get('type')

    service = get_backup_service()

    if not service.is_available():
        return JsonResponse({
            'success': False,
            'error': 'Remote backup path not accessible',
            'remote_path': str(service.remote_path),
        })

    backups = service.list_backups(format_type, model_type)

    return JsonResponse({
        'success': True,
        'backups': backups,
        'count': len(backups),
        'total_size_mb': sum(b['size_mb'] for b in backups),
    })


def _mirror_job_start(request, task, cache_key):
    """
    Démarrage d'un miroir long (modèles, médias…) — corps COMMUN des vues `*_start`.

    Sens unique : rien n'est jamais supprimé côté distant (archive cumulative).
    Idempotent : si une passe tourne déjà, on renvoie son état au lieu d'en lancer une
    seconde (deux passes concurrentes se marcheraient dessus sur le même arbre distant).
    """
    from wama.common.utils.task_progress import progression_en_cours

    current = progression_en_cours(cache_key)   # brique commune : cache + vérif Celery
    if current:
        return JsonResponse({
            'success': True, 'already_running': True, 'progress': current,
        })

    overwrite = bool(json.loads(request.body or '{}').get('overwrite', False))
    started = task.delay(overwrite=overwrite)
    return JsonResponse({'success': True, 'already_running': False, 'task_id': started.id})


def _mirror_job_progress(cache_key):
    """Avancement d'un miroir long — corps COMMUN des vues `*_progress`. `last` = bilan de la
    dernière exécution terminée, sans expiration (l'avancement, lui, vit 24 h)."""
    from django.core.cache import cache

    from wama.common.services.mirror_sync import last_mirror_run

    progress = cache.get(cache_key)
    return JsonResponse({'success': True, 'running': bool(progress), 'progress': progress,
                         'last': last_mirror_run(cache_key)})


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_backup_models_start(request):
    """API: lance la sauvegarde globale AI-models/models/ → espace distant (tâche Celery)."""
    from .tasks import backup_all_models_task, BACKUP_ALL_CACHE_KEY

    return _mirror_job_start(request, backup_all_models_task, BACKUP_ALL_CACHE_KEY)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_backup_models_progress(request):
    """API: avancement du miroir global des modèles (lu depuis le cache Redis)."""
    from .tasks import BACKUP_ALL_CACHE_KEY

    return _mirror_job_progress(BACKUP_ALL_CACHE_KEY)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_backup_media_start(request):
    """API: lance le miroir des médias `media/` → espace distant (tâche Celery)."""
    from wama.common.tasks import backup_media_task, BACKUP_MEDIA_CACHE_KEY

    return _mirror_job_start(request, backup_media_task, BACKUP_MEDIA_CACHE_KEY)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_backup_media_progress(request):
    """API: avancement du miroir des médias (lu depuis le cache Redis)."""
    from wama.common.tasks import BACKUP_MEDIA_CACHE_KEY

    return _mirror_job_progress(BACKUP_MEDIA_CACHE_KEY)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_backup_model(request):
    """API: Backup a model to remote storage — `source_path` is a path or the model's catalogue
    key, which the page sends. Its body is `remote_backup.backup_model`, shared with the
    assistant's tool (`tool_api.start_backup`) since 2026-11-09."""
    from .services.remote_backup import backup_model

    try:
        data = json.loads(request.body)
        if not data.get('source_path'):
            return JsonResponse({'success': False, 'error': 'source_path required'}, status=400)
        res = backup_model(data['source_path'], model_type=data.get('model_type', 'unknown'),
                           model_name=data.get('model_name') or '',
                           format_type=data.get('format_type', 'safetensors'),
                           overwrite=bool(data.get('overwrite', False)))
        missing = res.pop('not_found', False)
        return JsonResponse(res, status=404 if missing else 200)

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_backup_model: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_convert_and_backup(request):
    """API: Convert a model and backup to remote storage — the page's « Convertir » gesture.
    Its body is `format_converter.convert_and_backup`, shared with the assistant's tool
    (`tool_api.convert_model_format`) since 2026-11-08."""
    from .services.format_converter import convert_and_backup

    try:
        data = json.loads(request.body)
        if not data.get('model_path'):
            return JsonResponse({'success': False, 'error': 'model_path required'}, status=400)
        # Offload destructif du fichier SOURCE (ex. .pt) après conversion : OPT-IN explicite.
        response = convert_and_backup(
            data['model_path'], data.get('target_format', 'safetensors'),
            model_type=data.get('model_type', 'unknown'), model_name=data.get('model_name'),
            backup_after=data.get('backup_after', True),
            delete_source_after_backup=data.get('delete_source_after_backup', False))
        if response.pop('not_found', False):
            return JsonResponse(response, status=404)
        return JsonResponse(response)

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_convert_and_backup: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


# =============================================================================
# Database-Backed Model Catalog API Endpoints
# =============================================================================

@login_required
@require_GET
def api_models_db(request):
    """
    API: Get all models from database (fast).
    This replaces api_models_list for production use.

    LECTURE ouverte à tout utilisateur AUTHENTIFIÉ (2026-08-17) : WamaModelHelp et
    WamaModelCaps se nourrissent d'ici depuis les selects de TOUTES les apps — le gate
    admin/dev rendait ces briques silencieusement INERTES pour un non-dev (302 avalé par
    le fetch ; constat P2, ROUTE §11 #18 ; même décision d'ouverture que list_ai_models
    côté tool_api). Les champs d'EXPLOITATION (local_path, extra_info, backend_ref)
    restent réservés admin/dev ; toute action d'ÉCRITURE reste gardée (api_sync_models…).
    """
    from .models import AIModel, EXECUTION_CLOUD

    # Optional filters
    source = request.GET.get('source')
    # `model_type`, le nom du champ et celui de l'API des options (`api_model_options`) : les
    # capacités d'un select se lisent ICI avec la requête de ses options (`wama-params.js`,
    # `_catalogCaps`). Seul `type` était lu : `?model_type=llm` rendait le catalogue ENTIER —
    # 1,9 Mo, ~60 s par appel, trois appels par page du describer, des workers gunicorn tenus et
    # les pages voisines en attente (mesuré le 2026-11-18). `type` reste lu.
    model_type = request.GET.get('model_type') or request.GET.get('type')
    downloaded_only = request.GET.get('downloaded') == 'true'
    format_filter = request.GET.get('format')
    # `task` (2026-09-01, route F4b ②) : borne le domaine par CAPACITÉ, comme le select.
    # Sans lui, `WamaModelCaps` ne pouvait interroger que par `source` — donc ne connaissait
    # les capacités que des modèles d'UNE app, alors que les options viennent désormais d'une
    # requête par capacité (7 moteurs TTS, 3 d'une autre source). Résultat : `caps = null`
    # pour ces 3, et le filtrage voix/langues **s'absentait sans rien dire** (dégradation
    # douce). Les deux requêtes doivent border le MÊME domaine, sinon l'une filtre sur une
    # liste que l'autre ne connaît pas.
    task = request.GET.get('task')

    # Inclure les candidats de prospection (is_proposed) bien qu'ils ne soient
    # pas "available" — ils s'affichent comme cards sous le filtre « Proposés par IA ».
    # Et les lignes RETIRÉES DES CHOIX par leur désinstallation (2026-10-29) : hors des listes des
    # applications, mais c'est ici qu'on les voit et qu'on les réinstalle.
    from django.db.models import Q
    from .models import withdrawn_q
    # Ceux que ce compte VOIT (`ROADMAP §29` étape 3) : système, publics, les siens, sa portée.
    queryset = AIModel.objects.catalogue_visible_to(request.user).filter(
        Q(is_available=True) | Q(is_proposed=True) | withdrawn_q())

    if task:
        # On réutilise la MÊME résolution de domaine que l'endpoint d'options, plutôt que de
        # réécrire un filtre par capacités : deux domaines calculés séparément divergent.
        from .services import get_registry_models
        _choices, _info = get_registry_models(None, task=task, user=request.user)
        queryset = queryset.filter(model_key__in=[c[0] for c in _choices])
    if source:
        queryset = queryset.filter(source=source)
    if model_type:
        queryset = queryset.filter(model_type=model_type)
    if downloaded_only:
        queryset = queryset.filter(is_downloaded=True)
    if format_filter:
        queryset = queryset.filter(format=format_filter)

    # Résidence rabattue à la LECTURE, jamais écrite en base. `AIModel.is_loaded` n'est
    # écrit nulle part dans le dépôt (mesuré) et ne POURRAIT pas l'être sainement : un
    # booléen en base ne se répare pas seul si un worker meurt en tenant un modèle, il
    # resterait bloqué à True. Le registre VRAM partagé, lui, expire ses lignes.
    try:
        from wama.common.services.resource_governor import resident_models
        residents = resident_models()
    except Exception:
        residents = {}

    # Mesure INTERNE (étage 3), rabattue à la lecture comme la résidence ci-dessus : calculée
    # depuis les évaluations, jamais écrite au catalogue — donc hors de tout tri (Q3).
    queryset = list(queryset)
    # Un reconditionnement d'un modèle PROPOSÉ n'est pas une proposition à part : il est l'une des
    # options de son original (2026-12-08, décision de Fabien — regroupé à la LECTURE, rien
    # d'effacé ; `prospector.repack_proposals`). L'original dit ses variantes proposées.
    from .services.prospector import fold_repacks
    queryset, proposed_variants = fold_repacks(queryset)
    # Et le RAPPORT qui présente chaque échelle (2026-11-05, demande de Fabien) : lu dans les pages
    # des rapports (`common.reports`), qui disent ce qu'elles évaluent — jamais une liste écrite ici.
    # La FICHE DE QUALITÉ de chaque modèle (2026-12-20) : la déclaration `quality_facts.QUALITY_FACTS`,
    # rendue par le volet (`facts`) — la page n'écrit plus aucune ligne de qualité.
    from .services.quality_facts import internal_readings, quality_facts_for
    internal = internal_readings(m.model_key for m in queryset)
    try:
        facts = quality_facts_for(queryset, internal=internal)
    except Exception:
        logger.debug('[api_models_db] fiche de qualité illisible', exc_info=True)
        facts = {}

    # Ce que le profil de CET utilisateur ouvre, rabattu à la lecture (filtre « Pour moi »,
    # 2026-10-16) — la règle d'admission commune, jamais recopiée : `chosen` = ce qu'il peut
    # nommer à la main, `drawn` = ce que le tirage automatique peut prendre en ce moment (sans les
    # payants non consentis ni les sources saturées). Un modèle local est toujours ouvert.
    # Seulement si la liste porte un distant : les sélecteurs des apps lisent cette API à chaque
    # page (`?source=`, `?task=`), et la règle y coûte ~10 ms à chaud (mesuré le 16/10).
    chosen = drawn = set()
    if any(m.execution == EXECUTION_CLOUD for m in queryset):
        try:
            from .services.cloud_models import allowed_cloud_keys
            chosen = allowed_cloud_keys(request.user, automatic=False)
            drawn = allowed_cloud_keys(request.user, automatic=True)
        except Exception:
            chosen = drawn = set()

    models = []
    full = is_admin_or_dev(request.user)
    from wama.common.backends.manager import backend_missing
    for model in queryset:
        data = model.to_dict()
        if not data.get('is_loaded') and model.model_key in residents:
            data['is_loaded'] = True
        remote = model.execution == EXECUTION_CLOUD
        data['open_to_me'] = not remote or model.model_key in chosen
        data['drawn_for_me'] = not remote or model.model_key in drawn
        data['internal_quality'] = internal.get(model.model_key) or []
        data['quality_facts'] = facts.get(model.model_key) or []
        # Exécutable ? Le verdict des selects d'app et de l'assistant (`backend_missing`), rabattu
        # à la lecture comme la résidence (2026-11-08) : la carte disait « téléchargé, disponible »
        # d'ACE-Step 1.5 alors que le Composer le grisait « backend absent » — « disponible » ne dit
        # que l'appartenance aux choix, jamais qu'un backend sait l'exécuter.
        data['backend_missing'] = '' if model.is_proposed else (backend_missing(model) or '')
        if model.model_key in proposed_variants:
            data['proposed_variants'] = sorted(proposed_variants[model.model_key], key=str.lower)
        if model.owner_id:
            # Un modèle d'AUTEUR (`ROADMAP §29`) : sa provenance pour CE compte, et les gestes
            # de promotion (« Demander la promotion », « Voir la demande ») — la lecture commune
            # des lignes portées. Un modèle système n'en a pas : la liste des apps reste légère.
            from wama.common.manifests.ownership import provenance_of
            facts = provenance_of(model, request.user)
            data.update({k: facts[k] for k in ('provenance', 'mine', 'promotion_pending',
                                               'can_request_promotion', 'promotion_request_url')})
        if not full:
            # Expurgé hors admin/dev : chemins locaux et détails d'exploitation.
            for k in ('local_path', 'extra_info', 'backend_ref'):
                data.pop(k, None)
        models.append(data)

    # Log a sample for debugging
    if models:
        sample = models[0]
        logger.info(
            f"[api_models_db] Sample model: {sample.get('name')}, "
            f"format={sample.get('format')!r}, "
            f"preferred_format={sample.get('preferred_format')!r}, "
            f"vram_gb={sample.get('vram_gb')}"
        )

    return JsonResponse({
        'success': True,
        'models': models,
        'count': len(models),
    })


def _groups_by_origin(groups: list, info: list) -> list:
    """Range les options sous l'ORIGINE de leur modèle — « WAMA local », « Cloud souverain ·
    Albert API (DINUM) · gratuit (quota) », « Cloud commercial · Claude Code · abonnement ».
    Depuis le 2026-10-10 l'origine dit aussi le COÛT, celui du modèle : un fournisseur qui mêle
    modèles gratuits et facturés (OpenRouter) donne deux groupes.

    POURQUOI (Fabien, 2026-10-05) : « dans les sélecteurs de modèles, il manque l'information de
    localité d'inférence… on ne sait pas si on choisit un modèle local ou distant ». L'origine
    n'était dite que SOUS le sélecteur, une fois le modèle choisi. Elle devient l'intitulé du
    groupe dans la liste elle-même : lisible avant de choisir, et dans un volet étroit où un
    suffixe de libellé serait coupé.

    UNE règle pour toutes les listes, donc pour toutes les apps et l'assistant : chaque groupe
    reçu est scindé par origine. Un groupe déjà nommé (tâche, catégorie) garde son nom, suivi
    de l'origine (« Chansons — WAMA local ») ; un groupe anonyme prend l'origine pour nom.
    Local d'abord, puis l'échelle des hébergements (`external_sources.model_origin`).
    `task` reste sur le PREMIER groupe d'une tâche : c'est lui que l'« auto » de groupe nomme.
    """
    from wama.common.external_sources import model_origin
    execution_of = {d['id']: d.get('execution') or '' for d in info}
    cost_of = {d['id']: d.get('cost_tier') or '' for d in info}
    out = []
    for group in groups:
        by_origin = {}
        for option in group.get('options') or []:
            value = option['value'] if isinstance(option, dict) else option[0]
            key, label, rank = model_origin(value, execution_of.get(value, ''),
                                            cost_of.get(value, ''))
            by_origin.setdefault((rank, label, key), []).append(option)
        first = True
        for (rank, label, key), options in sorted(by_origin.items()):
            named = dict(group, options=options, key=key, origin=key,
                         group=f"{group['group']} — {label}" if group.get('group') else label)
            if not first:
                named.pop('task', None)
            first = False
            out.append(named)
    # Un domaine VIDE garde sa forme d'origine (un groupe sans option) : rien à dire d'une
    # origine quand il n'y a aucun modèle.
    return out or groups


@login_required
@require_GET
@scoped
def api_model_options(request):
    """
    OPTIONS d'un select de modèle, tirées du CATALOGUE — source `catalog` de `WamaParams`.

    C'est la dernière jambe de la route F4b (`WAMA_APP_GENERATION_ROUTE §F4b`) : jusqu'ici
    une seule app sur dix dérivait sa liste du catalogue, les autres la portaient en dur —
    donc un modèle installé n'apparaissait nulle part sans édition de code.

    Paramètres de DOMAINE (querystring) : `task` (une, ou plusieurs « a,b »), `model_type`,
    `modality`, `source`, et un MODE DÉCLARÉ — `app` + `domain` + `mode` (2026-09-27).
    Réponse : `{groups: [{group?, options: [[valeur, libellé]]}]}` — le contrat que
    `_bindOptionSources` attend déjà (même forme que `/common/api/voices/`). `group=task`
    (drapeau d'UI, comme `auto`) : un groupe par tâche, libellé de `ModelTask`.

    Le MODE est une borne de domaine, pas une entrée fournie : c'est le switch de l'app qui dit
    QUEL travail l'élément fera (désigner par des classes, ou par une description). Ce qu'il
    impose au modèle se DÉRIVE de sa déclaration (`app_modes.mode_model_filter`) — l'appelant
    nomme un mode déclaré, jamais des entrées ; l'invariant ci-dessous tient donc.

    ⚠⚠ INVARIANT — LISTER N'EST PAS POUVOIR CHOISIR (`INPUT_MODEL_MATCHING §2`, rappelé par
    Fabien le 2026-08-31). Cet endpoint ne prend VOLONTAIREMENT ni `requires` ni
    `available_inputs` : il rend TOUT le domaine. Restreindre ici transformerait en
    **exclusion serveur** ce qui doit rester un **grisage expliqué** côté client
    (`WamaInputMatch`/`WamaModelCaps`) — l'utilisateur perdrait l'information « ce modèle
    existe mais votre voix de référence l'écarte », et la réversibilité par le ✕ de la chip.
    Le domaine (catégorie + tâche) borne ; les entrées fournies GRISENT. Jamais l'inverse.
    """
    from .services import get_registry_models

    task = request.GET.get('task') or None
    model_type = request.GET.get('model_type') or None
    modality = request.GET.get('modality') or None
    source = request.GET.get('source') or None
    if not (task or model_type or source):
        return JsonResponse(
            {'success': False,
             'error': "préciser au moins `task`, `model_type` ou `source` — "
                      "un select sans domaine listerait tout le catalogue"},
            status=400)
    # `cloud=1` (drapeau d'UI déclaré au schéma, comme `auto`) : le select propose AUSSI les
    # modèles DISTANTS que la clé de CET utilisateur ouvre, selon son niveau cloud. Sans le
    # drapeau, aucun distant — une app dont le backend est local ne doit pas en proposer.
    # `cloud=<tâche>` (2026-12-05) : le modèle choisi s'exécute sous le contrat de cette tâche — seuls
    # les distants qu'un backend de ce contrat sert (`auto_model.cloud_keys_for`, la lecture commune).
    from wama.common.utils.auto_model import cloud_keys_for
    opening = request.GET.get('cloud') or ''
    opening = True if opening in ('1', 'true') else opening
    cloud_keys = cloud_keys_for(opening, request.user, automatic=False) if opening else None
    if opening and cloud_keys is None:
        cloud_keys = []                 # ouvert, mais rien d'ouvert à ce compte
    # `protection=<niveau>` : le select règle un élément PROTÉGÉ (`common/services/protection`). Les distants qu'il
    # ferme restent affichés, grisés avec leur raison ; la prévision tire ensuite sous la même borne.
    from wama.common.services.protection import RANK
    held, closed = request.GET.get('protection') or '', set()
    if held in RANK and held:
        note(level=held)
        closed = set(cloud_keys or ()) - set(cloud_keys_for(opening, request.user, automatic=False) or ())
    # Le PROFIL n'envoie pas un fichier entier à certains hébergements : la règle du tirage, montrée ici.
    from wama.common.privacy.gate import refusing_keys
    from wama.common.utils.auto_model import executed_task
    kept_home = refusing_keys(request.user, cloud_keys or (), executed_task(opening, task))
    mode_filter = {}
    if request.GET.get('mode'):
        from wama.common.utils.app_modes import mode_model_filter
        mode_filter = mode_model_filter(request.GET.get('app') or '',
                                        request.GET.get('domain') or '', request.GET['mode'])
    try:
        choices, info = get_registry_models(
            source, task=task, model_type=model_type, modality=modality, cloud_keys=cloud_keys,
            user=request.user, **mode_filter)
    except Exception as e:
        logger.warning("api_model_options: %s", e, exc_info=True)
        return JsonResponse({'success': False, 'error': str(e)}, status=500)

    # `downloaded` accompagne le libellé : un modèle catalogué mais pas encore tiré reste
    # PROPOSÉ (découvrabilité — décision du 27/08 sur musicgen-melody), il est seulement dit.
    # `backend_missing` (grisage automatique, 02/09) : un modèle POSITIVEMENT inlançable
    # reste AFFICHÉ — grisé, avec la raison en title — jamais retiré de la liste (lister
    # n'est pas pouvoir choisir). Le verdict étant relu à chaque service, un backend qui
    # apparaît ré-autorise l'option sans aucun geste.
    # `abilities=1` (drapeau d'UI déclaré au schéma, comme `auto` et `cloud`) : le libellé porte
    # les capacités DÉCLARÉES du modèle — « qwen3.8 (Vision, Outils, Raisonnement) ». C'est ce que
    # les rôles de l'assistant disaient en épinglant des noms de modèles qui vieillissaient.
    with_abilities = request.GET.get('abilities') in ('1', 'true')
    par_id = {d['id']: d for d in info}
    # Un modèle ABSENT reste CHOISISSABLE, et le choisir pose la question (Fabien, 2026-12-26) :
    # l'option porte ce qu'il faut pour la poser (`install`, `model_selector.install_offer`) et si ce
    # compte a le droit d'installer — le menu ne lit jamais « (à télécharger) » dans un libellé.
    from wama.accounts.permissions import can_manage_registries
    can_install = can_manage_registries(request.user)
    options = []
    for mid, nom in choices:
        d = par_id.get(mid) or {}
        if with_abilities and d.get('abilities'):
            nom = f"{nom} ({', '.join(d['abilities'])})"
        # « à télécharger » ne vaut que pour des POIDS LOCAUX : un modèle distant n'en a pas
        # (mesuré au smoke du 17/09 : « Claude Code (abonnement) (à télécharger) »).
        a_tirer = not d.get('downloaded', True) and d.get('execution') != 'cloud'
        libelle = f"{nom} (à télécharger)" if a_tirer else nom
        raison = d.get('backend_missing') or ''
        if raison:
            options.append({'value': mid, 'label': f"{libelle} — backend absent",
                            'disabled': True, 'title': raison})
        elif mid in closed or d.get('model_key') in closed:
            options.append({'value': mid, 'label': f"{libelle} — hébergement non souverain", 'disabled': True,
                            'title': "Cet élément porte des données marquées « Données sensibles » : aucun modèle "
                                     "au-delà d'un hébergement souverain ne les traite."})
        elif mid in kept_home or d.get('model_key') in kept_home:
            options.append({'value': mid, 'label': f"{libelle} — refusé par vos réglages", 'disabled': True,
                            'title': kept_home.get(mid) or kept_home[d['model_key']]})
        elif d.get('defect'):
            # Un défaut MESURÉ et validé (`model_quality.declared_defect`, 2026-10-28) : même
            # grisage, SA raison — le libellé court au select, l'explication au survol.
            short, why = d['defect']
            options.append({'value': mid, 'label': f"{libelle} — {short}",
                            'disabled': True, 'title': why})
        elif d.get('install'):
            options.append({'value': mid, 'label': libelle,
                            'install': {**d['install'], 'can_install': can_install}})
        else:
            options.append([mid, libelle])

    groups = [{'options': options}]
    if request.GET.get('group') == 'task':
        # Un groupe par TÂCHE, dans l'ordre de la demande — le libellé est celui du catalogue.
        from .models import ModelTask
        labels = dict(ModelTask.choices)
        task_of = {d['id']: (d.get('capabilities') or {}).get('task') or '' for d in info}
        order = [x.strip() for x in (task or '').split(',') if x.strip()]
        by_task = {}
        for opt in options:
            value = opt['value'] if isinstance(opt, dict) else opt[0]
            by_task.setdefault(task_of.get(value, ''), []).append(opt)
        keys = [k for k in order if k in by_task] + [k for k in by_task if k not in order]
        # `task` voyage avec le groupe (le JS l'ignore) : c'est lui que l'« auto » de GROUPE nomme.
        groups = [{'group': labels.get(k, k or 'Autres'), 'task': k, 'options': by_task[k]}
                  for k in keys]
    elif request.GET.get('group') == 'category':
        # Un groupe par CATÉGORIE de présentation (capacité canonique `category`, 2026-09-29 —
        # 1ᵉʳ consommateur : les logos de l'imager). Les modèles SANS catégorie restent HORS
        # groupe, en tête : la catégorie DISTINGUE quelques modèles, elle ne range pas les autres.
        # Libellé : vocabulaire fermé `CATEGORY_LABELS` ; une valeur inconnue s'affiche telle quelle.
        from wama.common.utils.model_capabilities import CATEGORY_LABELS
        category_of = {d['id']: (d.get('capabilities') or {}).get('category') or '' for d in info}
        by_category = {}
        for opt in options:
            value = opt['value'] if isinstance(opt, dict) else opt[0]
            by_category.setdefault(category_of.get(value, ''), []).append(opt)
        groups = ([{'options': by_category.pop('')}] if '' in by_category else []) + [
            {'group': CATEGORY_LABELS.get(k, k), 'options': v}
            for k, v in sorted(by_category.items())] or [{'options': options}]
    groups = _groups_by_origin(groups, info)
    reponse = {'success': True, 'groups': groups}
    # UN SEUL MOYEN pour CE compte (Fabien, 2026-12-14, `ROUTE §10.6` 5.5) : le menu se tait et le
    # navigateur dit le modèle qui servira (`wama-params.js::_showSoleMeans`). Décidé ICI, sur la
    # liste du compte qui demande (distants de ses clés, modèles privés), AVANT que « auto » n'y
    # entre ; la valeur enregistrée ne change pas. `held` (ci-dessous) dit quelles valeurs tenues y
    # mènent : le navigateur ne dit la phrase que pour elles, le menu reste pour toute autre.
    from wama.common.utils.param_schema import sole_payload
    sole = sole_payload(groups)
    preview = None
    # « auto » en 1ʳᵉ option + PRÉVISION du modèle retenu (brique commune auto_model,
    # décision Fabien 2026-09-01). OPT-IN par le schéma (`options_auto`) : seule une app
    # dont le lancement résout « auto » le demande — l'ajouter d'office enverrait une
    # valeur brute au dispatch des apps pas encore branchées. La prévision emprunte le
    # MÊME chemin que le tirage réel (VRAM libre du moment) ; elle est une photo, le
    # lancement réévalue.
    # `auto=group` (2026-10-01) : un « auto » PAR GROUPE de tâche, `auto:<tâche>` — la décision
    # « composer : remettre les 2 modes ? → non, grouper côté serveur + un auto par groupe »
    # (PROJECT_STATUS, palier du 08/09). Le tirage le borne à sa tâche (`resolve_model_choice`).
    if request.GET.get('auto') == 'group' and any(g.get('task') for g in groups):
        from wama.common.utils.auto_model import AUTO_LABEL
        from wama.common.utils.model_keys import AUTO_TASK_PREFIX
        for g in groups:
            if g.get('task'):
                g['options'].insert(0, [f"{AUTO_TASK_PREFIX}{g['task']}", AUTO_LABEL])
    elif request.GET.get('auto') in ('1', 'true', 'group', 'silent'):
        from wama.common.utils.auto_model import AUTO, AUTO_LABEL, predict_model_choice
        # « auto » en tête de la LISTE, jamais DANS un groupe nommé : il rejoint le premier
        # groupe s'il est anonyme (liste plate, ou modèles sans catégorie), sinon il ouvre le
        # sien (liste groupée par tâche). Inséré dans le GROUPE et non dans `options` : un
        # regroupement construit ses propres listes (2026-09-29).
        # Un domaine VIDE regroupé par tâche ne rend aucun groupe : « auto » ouvre alors le sien.
        if not groups or groups[0].get('group'):
            groups.insert(0, {'options': [[AUTO, AUTO_LABEL]]})
        else:
            groups[0]['options'].insert(0, [AUTO, AUTO_LABEL])
        # `quality_intent` (curseur de qualité 0-100) : la prévision arbitre comme le
        # tirage réel arbitrera — valeur inconnue repliée sur équilibré par le sélecteur.
        quality_intent = request.GET.get('quality_intent') or None
        # Affinages du tirage DÉCLARÉS au schéma de l'app (`options_resolution`), transmis par
        # le navigateur : sans eux la prévision ignorait la politique de l'app (2026-10-01 :
        # « Qwen3-ASR » annoncé, Whisper tiré au lancement). `needs` arrive en paires
        # `capacité:valeur` lues dans le formulaire (2026-10-14).
        # `voice` (2026-10-28) : la voix choisie, qui borne le tirage aux modèles qui la disent.
        from wama.common.utils.auto_model import RESOLUTION_KEYS, read_refinement
        refine = {k: read_refinement(k, request.GET[k])
                  for k in RESOLUTION_KEYS if request.GET.get(k)}
        # Pas de PRÉVISION pour une liste qui réunit plusieurs tâches (2026-09-27) : l'app y
        # tranche « auto » au lancement avec ce que le domaine ne dit pas (anonymizer : les
        # classes de l'élément × le curseur). Une prévision par capacité seule annoncerait un
        # autre modèle que celui du lancement — la prévision doit dire la vérité ou se taire.
        # SAUF quand ce que le domaine ne dit pas ARRIVE avec la requête : les besoins de
        # l'élément (`needs`, 2026-10-14 — enhancer : le facteur ×2/×4 borne le lot aux seuls
        # agrandisseurs, la liste « agrandir, débruiter » n'est plus ambiguë pour le tirage).
        # `auto=silent` (2026-10-03) : le SCHÉMA déclare que la prévision ne peut pas dire vrai
        # — le tirage dépend des entrées de CHAQUE élément, que cet appel ne connaît pas
        # (avatarizer : une photo → MuseTalk, un GLB → TalkingHead). Même règle que la liste
        # multi-tâches, déclarée par l'app au lieu d'être déduite. La règle vit une fois
        # (`auto_model.forecast_is_silent`, 2026-12-06) : la simulation des modèles inutilisés la lit.
        from wama.common.utils.auto_model import forecast_is_silent
        try:
            # La famille n'entre que DÉTECTÉE au lancement (`detected_by`, que le navigateur tient
            # du schéma) : sans détecteur, « auto » classe sur la mesure entière, que la prévision dit.
            if forecast_is_silent(request.GET.get('auto'), task, refine.get('needs'),
                                  request.GET.get('benchmark_family')
                                  if request.GET.get('detected_by') else None):
                raise LookupError('pas de prévision : liste multi-tâches ou « auto » silencieux')
            # La prévision arbitre sur le lot du TIRAGE AUTOMATIQUE : les distants que le profil
            # ouvre à « auto » (`automatic=True`), pas ceux du choix manuel que le select liste.
            # Jusqu'au 2026-09-30 elle recevait ces derniers : pour un profil « cloud si
            # saturé », elle annonçait un distant que le tirage réel n'aurait jamais retenu.
            auto_cloud = None
            if cloud_keys is not None:
                auto_cloud = cloud_keys_for(opening, request.user, automatic=True, task=task or '')
            preview = predict_model_choice(
                {'task': task, 'model_type': model_type,
                 'modality': modality, 'source': source, **refine,
                 'user': request.user,       # le lot de CE compte (ROADMAP §29)
                 **({'cloud_keys': list(auto_cloud)} if auto_cloud else {}),
                 **({'quality_intent': quality_intent} if quality_intent else {})})
        except Exception as e:                      # la prévision ne casse jamais la liste
            logger.debug("api_model_options: prévision indisponible (%s)", e)
            preview = None
        if preview:
            reponse['auto_preview'] = preview
    if sole:
        # « auto » ne mène à ce moyen que si le TIRAGE le retient : la prévision suit le chemin du
        # lancement, sur le lot automatique — qui n'est pas toujours la liste montrée (un distant du
        # seul choix manuel, revérification à neuf du 2026-12-14). Une prévision muette (liste
        # multi-tâches, « auto » silencieux, l'« auto » d'un groupe) ne l'établit pas : le menu reste.
        if preview and str(preview.get('id')) == sole['value']:
            from wama.common.utils.auto_model import AUTO
            sole['held'].append(AUTO)
        reponse['sole'] = sole
    return JsonResponse(reponse)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_sync_models(request):
    """
    API: Trigger a manual model sync.

    Request body options:
        clean: bool - Mark missing models as unavailable (legacy)
        delete_missing: bool - Delete models that no longer exist on disk (default: True)
    """
    from .services.model_sync import get_sync_service

    try:
        data = json.loads(request.body) if request.body else {}
        clean = data.get('clean', False)
        # Delete missing models by default to avoid orphaned entries after rename/delete
        delete_missing = data.get('delete_missing', True)

        sync_service = get_sync_service()
        result = sync_service.full_sync(remove_missing=clean, delete_missing=delete_missing)

        return JsonResponse({
            'success': result.success,
            'added': result.added,
            'updated': result.updated,
            'removed': result.removed,
            'errors': result.errors[:10] if result.errors else [],
        })

    except Exception as e:
        logger.error(f"Error in api_sync_models: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_catalog_stats(request):
    """
    API: Get catalog statistics.
    """
    from .services.model_sync import get_sync_service

    sync_service = get_sync_service()
    stats = sync_service.get_stats()

    return JsonResponse({
        'success': True,
        **stats,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_watcher_status(request):
    """
    API: Get file watcher status.
    """
    from .services.file_watcher import get_file_watcher, is_watchdog_available

    if not is_watchdog_available():
        return JsonResponse({
            'success': True,
            'available': False,
            'running': False,
            'message': 'watchdog not installed'
        })

    watcher = get_file_watcher()
    status = watcher.get_status()

    return JsonResponse({
        'success': True,
        **status,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_watcher_control(request):
    """
    API: Start/stop the file watcher.
    """
    from .services.file_watcher import get_file_watcher, is_watchdog_available

    if not is_watchdog_available():
        return JsonResponse({
            'success': False,
            'error': 'watchdog not installed'
        }, status=400)

    try:
        data = json.loads(request.body)
        action = data.get('action')

        watcher = get_file_watcher()

        if action == 'start':
            success = watcher.start()
            return JsonResponse({
                'success': success,
                'running': watcher.is_running(),
            })
        elif action == 'stop':
            watcher.stop()
            return JsonResponse({
                'success': True,
                'running': watcher.is_running(),
            })
        else:
            return JsonResponse({
                'success': False,
                'error': 'Invalid action. Use "start" or "stop".'
            }, status=400)

    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.error(f"Error in api_watcher_control: {e}")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_sync_logs(request):
    """
    API: Get recent sync logs.
    """
    from .models import ModelSyncLog

    limit = int(request.GET.get('limit', 20))
    logs = ModelSyncLog.objects.order_by('-started_at')[:limit]

    return JsonResponse({
        'success': True,
        'logs': [
            {
                'id': log.id,
                'sync_type': log.sync_type,
                'status': log.status,
                'models_added': log.models_added,
                'models_updated': log.models_updated,
                'models_removed': log.models_removed,
                'started_at': log.started_at.isoformat() if log.started_at else None,
                'completed_at': log.completed_at.isoformat() if log.completed_at else None,
                'duration_seconds': log.duration_seconds,
                'error_message': log.error_message,
            }
            for log in logs
        ],
        'count': len(logs),
    })


# =============================================================================
# Disk Space Check API Endpoints
# =============================================================================

@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_disk_space(request):
    """
    API: Get current disk space information.
    Returns disk space for the model storage drives.
    """
    disk_info = SystemMonitor.get_disk_info()

    if not disk_info:
        return JsonResponse({
            'success': False,
            'error': 'Could not get disk information',
        })

    return JsonResponse({
        'success': True,
        'disk': disk_info,
    })


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_diagnose_models(request):
    """
    API: Diagnostic endpoint to check what's happening with model data.
    Shows both registry discovery and database state.
    """
    from .models import AIModel

    result = {
        'success': True,
        'diagnosis': {},
    }

    # 1. Le format recommandé se dérive du MOTEUR déclaré (`format_policy`, 2026-11-08) : la
    # table des moteurs qui lisent un seul format.
    try:
        from wama.model_manager.services.prospector import WEIGHT_FORMAT_ENGINES
        result['diagnosis']['format_policy'] = {
            engine: ext.lstrip('.') for ext, engine in WEIGHT_FORMAT_ENGINES.items()}
    except Exception as e:
        result['diagnosis']['format_policy_error'] = str(e)

    # 2. Check registry discovery (fresh)
    try:
        registry = ModelRegistry()
        registry._models.clear()
        discovered = registry.discover_all_models()

        sample_models = []
        for key, model in list(discovered.items())[:5]:
            sample_models.append({
                'key': key,
                'name': model.name,
                'format': model.format,
                'preferred_format': preferred_format(model.composition),
                'vram_gb': model.vram_gb,
                'is_downloaded': model.is_downloaded,
            })
        result['diagnosis']['registry'] = {
            'total_discovered': len(discovered),
            'sample_models': sample_models,
        }
    except Exception as e:
        result['diagnosis']['registry_error'] = str(e)
        import traceback
        result['diagnosis']['registry_traceback'] = traceback.format_exc()

    # 3. Check database state
    try:
        db_models = AIModel.objects.filter(is_available=True)[:5]
        db_sample = []
        for model in db_models:
            db_sample.append({
                'key': model.model_key,
                'name': model.name,
                'format': model.format,
                'preferred_format': model.preferred_format,
                'vram_gb': model.vram_gb,
                'is_downloaded': model.is_downloaded,
            })
        result['diagnosis']['database'] = {
            'total_in_db': AIModel.objects.filter(is_available=True).count(),
            'sample_models': db_sample,
            'formats_in_db': list(AIModel.objects.values_list('format', flat=True).distinct()),
            'preferred_formats_in_db': sorted({m.preferred_format
                                               for m in AIModel.objects.only('composition')}),
        }
    except Exception as e:
        result['diagnosis']['database_error'] = str(e)

    # 4. Check if a sync would fix the data
    result['diagnosis']['recommendation'] = (
        "If format is empty in database but correct in registry, "
        "a sync is needed. Call POST /model-manager/api/sync/ to sync."
    )

    return JsonResponse(result)


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_check_disk_space(request):
    """
    API: Check if there's enough disk space for a model download.

    Query params:
        required_gb: Required space in GB (float)
        safety_margin: Additional safety margin in GB (default: 5)

    Returns:
        has_space: Boolean indicating if enough space is available
        required_gb: Space required
        available_gb: Space available
        safety_margin_gb: Safety margin used
        message: Human-readable status message
    """
    try:
        required_gb = float(request.GET.get('required_gb', 0))
        safety_margin_gb = float(request.GET.get('safety_margin', 5))
    except ValueError:
        return JsonResponse({
            'success': False,
            'error': 'Invalid required_gb or safety_margin value',
        }, status=400)

    if required_gb <= 0:
        return JsonResponse({
            'success': False,
            'error': 'required_gb must be greater than 0',
        }, status=400)

    disk_info = SystemMonitor.get_disk_info()

    if not disk_info:
        return JsonResponse({
            'success': False,
            'error': 'Could not get disk information',
            'has_space': False,
        })

    available_gb = disk_info.get('free_gb', 0)
    total_required = required_gb + safety_margin_gb
    has_space = available_gb >= total_required

    if has_space:
        message = f"Sufficient space: {available_gb:.1f} GB available, {required_gb:.1f} GB required"
    else:
        message = (
            f"Insufficient disk space! "
            f"Available: {available_gb:.1f} GB, "
            f"Required: {required_gb:.1f} GB + {safety_margin_gb:.1f} GB safety margin = {total_required:.1f} GB"
        )

    return JsonResponse({
        'success': True,
        'has_space': has_space,
        'required_gb': required_gb,
        'available_gb': available_gb,
        'safety_margin_gb': safety_margin_gb,
        'total_required_gb': total_required,
        'message': message,
        'disk_percent': disk_info.get('percent', 0),
    })


# ── Prospection (proposés par IA) — Ollama-first ─────────────────────────────

# `_modele_remplace` a déménagé dans `services/model_installer.py::replaced_model`
# (2026-08-18) : la tâche Celery d'installation en a besoin autant que la garde d'espace.
# `MARGE_DISQUE_GO` et `_garde_espace_disque` l'ont suivi le 2026-09-19 sous les noms
# `DISK_MARGIN_GB` et `disk_space_guard` : la garde est partagée par le bouton « Installer »
# et l'outil de l'AI-Assistant, et une garde qui vit dans une vue ne protège que cette vue.


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_prospect_ollama(request):
    """On-demand : la prospection complète (`prospector.run_prospection` — Ollama, Hugging Face,
    classements, puis bancs tiers → jury LLM en file), ou la recherche NOMMÉE (`seed_named_search`).
    Le corps est un service depuis le 2026-10-10 : l'outil `prospect_models` de l'assistant
    appelle le MÊME (« l'assistant prend les mêmes verbes que le bouton »)."""
    try:
        try:
            corps = json.loads(request.body or b'{}') or {}
        except (json.JSONDecodeError, TypeError):
            corps = {}
        recherche = (corps.get('search') or '').strip()
        if recherche:
            # ── Prospection CIBLÉE (champ « Rechercher un modèle », 2026-08-31) : une
            # requête nommée n'a besoin ni du balayage Ollama ni des tops par tâche —
            # et elle ne purge rien (elle AJOUTE des candidats). Voir seed_named_search.
            from .services.prospector import seed_named_search
            res = seed_named_search(recherche)
            if not res.get('ok'):
                return JsonResponse({'success': False, 'error': res.get('error')}, status=502)
            return JsonResponse({'success': True,
                                 'summary': {'search': res, 'total': res.get('total', 0),
                                             'assess_enqueued': False}})
        from .services.prospector import run_prospection
        return JsonResponse({'success': True, 'summary': run_prospection()})
    except Exception as e:
        logger.exception("api_prospect_ollama failed")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_prospect_install(request):
    """Installe un modèle par sa CLÉ — candidat de prospection (`model_id`) ou ligne de
    catalogue non téléchargée (`catalog_key`). Accepte aussi un nom de poids YOLO officiels
    (`{'source': 'yolo', 'name': 'yolo26s-seg'}`) : il devient un CANDIDAT, puis suit la
    même route que les autres.

    Le corps du geste vit dans `model_installer.request_install` — choix de variante, garde
    d'espace disque, idempotence, dispatch Celery —, partagé avec l'outil de l'AI-Assistant.
    Cette vue ne fait plus que traduire le verdict en HTTP.

    ⚠ L'entrée `{'spec': …}` est RETIRÉE (2026-09-19, alignement des routes) : elle installait
    en SYNCHRONE, sans candidat et sans garde d'espace. Mesuré avant retrait : aucun appelant
    (les trois `fetch` de la page envoient `model_id`, `model_id+force` ou `catalog_key`).
    `install_from_spec` reste le pilote INTERNE des deux tâches Celery.
    """
    #: Pourquoi l'installation est refusée → code HTTP. Le 507 porte le dialogue de forçage.
    CODES = {'not_found': 404, 'already_downloaded': 400, 'not_installable': 400,
             'unknown_variant': 400, 'variant_required': 400, 'no_install_location': 400,
             'insufficient_storage': 507}
    from .services.model_installer import request_install

    try:
        data = json.loads(request.body or '{}')
        if data.get('spec'):
            return JsonResponse(
                {'success': False,
                 'error': "Un descripteur d'installation ne s'exécute plus directement : la "
                          "route passe par un candidat de prospection, puis par l'installation "
                          "de ce candidat (garde d'espace et tâche de fond comprises)."},
                status=400)

        if data.get('source') == 'yolo':
            # Poids YOLO demandés par leur nom : la proposition d'abord (elle valide le nom,
            # pose la tâche et relève le poids), l'installation ensuite — par la route commune.
            from .services.prospector import seed_yolo_candidate
            propose = seed_yolo_candidate(data.get('name') or '')
            if not propose.get('ok'):
                return JsonResponse({'success': False, 'error': propose['error']}, status=400)
            key = propose['model_key']
        else:
            key = (data.get('model_id') or data.get('catalog_key') or '').strip()

        res = request_install(key, force=bool(data.get('force')),
                              variant_ref=data.get('variant_ref') or '',
                              variant_file=data.get('variant_file') or '',
                              user=request.user, via='model_manager')
        if not res.get('ok'):
            if res.get('reason') == 'insufficient_storage':
                return JsonResponse(res['blocked'], status=507)   # 507 Insufficient Storage
            return JsonResponse({'success': False, 'error': res.get('error', 'échec'),
                                 'reason': res.get('reason', '')},
                                status=CODES.get(res.get('reason'), 500))
        if res.get('restored'):
            # Ses poids étaient là : il est seulement rendu aux choix (`AIModel.is_restorable`).
            return JsonResponse({'success': True, 'model_id': res['model_key'], 'restored': True,
                                 'note': res.get('note', '')})
        follow = {}
        if data.get('follow'):        # « mener jusqu'à l'usage » : la route part des poids posés
            from .services import route_run
            try:
                led = route_run.follow(res['model_key'], request.user, via='model_manager')
            except Exception as e:    # l'installation, elle, est partie : elle ne se dit pas en échec
                logger.exception("route de %s non menée", res['model_key'])
                led = {'ok': False, 'error': f'{type(e).__name__}: {e}'}
            if not led['ok']:
                follow = {'follow_error': led['error']}
        return JsonResponse({'success': True, 'model_id': res['model_key'], **follow,
                             **({'already_running': True, 'progress': res['progress']}
                                if res.get('already_running')
                                else {'started': True, 'task_id': res['task_id']})})
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.exception("api_prospect_install failed")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
def api_prospect_install_options(request):
    """Options d'installation d'un candidat HF (poids pleins + variantes quantisées, tailles
    disque/VRAM) — à montrer AVANT d'installer. `?model_id=<model_key>`. Relevés réseau payés
    une fois (persistés au candidat). Candidat de la bibliothèque Ollama : les quantifications
    qu'elle publie du même modèle (2026-12-24). `refusal` : rien d'installable, et pourquoi.
    Une ligne du CATALOGUE non téléchargée aussi (2026-12-04) : ses poids sont déclarés, sans choix ;
    ce que la route demandera ensuite se MESURE (souvent rien : son moteur est déjà là), et sa taille
    est dite (`pulls`, 2026-12-26 : la modale s'ouvre aussi depuis un sélecteur de modèle)."""
    from .models import AIModel
    from .services.prospector import install_options
    model_id = request.GET.get('model_id') or ''
    cand = AIModel.objects.filter(model_key=model_id).first()
    if not cand:
        return JsonResponse({'success': False, 'error': 'Modèle introuvable'}, status=404)
    if not cand.is_proposed:
        from wama.tool_api import plan_model_integration

        from .services.model_installer import pull_estimate
        pulls = pull_estimate(cand)
        due = [step['label'] for step in plan_model_integration(request.user, model_id)['route']
               if step['done'] is False and step['key'] != 'weights']
        return JsonResponse({'success': True, 'choice': False, 'options': [],
                             'can_follow': bool(due), 'after_install': due,
                             **({'pulls': pulls} if pulls else {})})
    try:
        # Ce que le téléchargement NE fait pas, dit AVANT le clic (2026-12-02) : les étapes de la
        # route après les poids (`tool_api.MODEL_ROUTE`, la table que le plan mesure ensuite).
        from wama.tool_api import MODEL_ROUTE
        return JsonResponse({'success': True, **install_options(cand), 'can_follow': True,
                             'after_install': [label for key, label in MODEL_ROUTE
                                               if key != 'weights']})
    except Exception as e:
        logger.exception("api_prospect_install_options failed")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_http_methods(['GET', 'POST'])
def api_model_route(request):
    """La ROUTE d'un modèle du catalogue — chaque étape et son état, ce qui reste, le geste suivant
    (`tool_api.plan_model_integration`, la seule lecture) : `?model_id=<model_key>`. Lue par la
    fiche du modèle quand on l'ouvre (2026-12-03) : ce qui restait à faire n'était dit qu'à la fin
    d'une installation et après un « Valider », puis disparaissait de l'écran.

    POST (`{"model_id", "follow": true|false}`, 2026-12-04) : WAMA MÈNE la route jusqu'à ce que le
    modèle serve, ou cesse de la mener (`services/route_run`). La page n'enregistre que la demande ;
    le serveur de développement la joue."""
    if request.method == 'POST':
        from .services import route_run
        try:
            data = json.loads(request.body or '{}')
        except ValueError:
            return JsonResponse({'success': False, 'error': 'JSON invalide'}, status=400)
        key = data.get('model_id') or ''
        res = (route_run.follow(key, request.user, via='model_manager') if data.get('follow')
               else route_run.stop(key, request.user))
        return JsonResponse({'success': res.pop('ok'), **res},
                            status=200 if res.get('followed') else 400)
    from wama.tool_api import plan_model_integration
    plan = plan_model_integration(request.user, request.GET.get('model_id') or '')
    return JsonResponse({'success': True, **{k: plan.get(k) for k in (
        'model', 'route', 'remaining', 'next_step', 'human_gesture', 'action', 'followed')}})


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_manifest_proposals(request):
    """Propositions de manifestes EN ATTENTE (bac à sable du magasin), chacune avec son PLAN :
    champs comblés, divergences non appliquées, erreurs. Rien n'est écrit (`proposals.plan`)."""
    # Manifestes ET backends proposés (marche B2 : du CODE, que « Valider » écrit dans
    # wama/common/backends/) — UNE lecture, celle que la supervision lit aussi
    # (`supervision.waiting_proposals`, 2026-12-02).
    from wama.accounts.permissions import is_admin_tier
    from .supervision import waiting_proposals
    # Un développeur LIT la file (il y propose) ; seul un administrateur la décide — la page
    # masque alors Valider/Rejeter (`api_manifest_proposal_decide`).
    items, backends = waiting_proposals(request.GET.get('kind') or None)
    return JsonResponse({'success': True, 'proposals': items, 'backends': backends,
                         'can_decide': is_admin_tier(request.user)})


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_manifest_proposal_decide(request):
    """VALIDER ou REJETER une proposition — le geste humain du cycle sandbox → promu
    (`WAMA_MANIFEST_ARCHITECTURE §4`). Corps JSON : `{"id": <pk>, "decision": "apply"|"reject"}`, ou
    `{"file": "backend_….json", …}` pour un backend. Le geste, et qui peut le faire :
    `supervision.decide_proposal`, celui de la section « Supervision » et de l'assistant."""
    import json as _json

    from .supervision import decide_proposal
    try:
        data = _json.loads(request.body or '{}')
    except ValueError:
        return JsonResponse({'success': False, 'error': 'JSON invalide'}, status=400)
    report, status = decide_proposal(request.user, data.get('decision'), data.get('id'),
                                     data.get('file') or '')
    return JsonResponse(report, status=status)


def _integration_next_step(model_key) -> dict:
    """L'étape suivante de la route d'intégration après une validation (2026-11-08) — celle que
    dit `tool_api.plan_model_integration`, la seule qui la dise : le manifeste d'ACE-Step validé,
    rien n'annonçait qu'il restait à faire écrire son backend. La même lecture que la fin d'une
    installation (`model_installer.integration_steps`, 2026-11-17)."""
    from .services.model_installer import integration_steps
    step = next(iter(integration_steps([model_key] if model_key else [])), None)
    # `route_remaining` : TOUT ce qui reste de la route, pas la seule prochaine étape (2026-12-03).
    return ({'next_step': step['next_step'], 'human_gesture': step['human_gesture'],
             'route_remaining': step.get('remaining') or []} if step else {})


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_prospect_assess(request):
    """Déclenchement EXPLICITE de la passe de confiance LLM — jamais auto depuis le
    crash hôte du 2026-08-19 (« Ollama hôte enchaîné »). La tâche est routée file
    `gpu` --pool=solo palier `basse` (sérialisée derrière tout traitement) et la passe
    est GOUVERNÉE (garde `effective_free_gb` + `vram_reservation`). Idempotent : une
    passe déjà vivante est rejointe au lieu d'être doublée."""
    from wama.common.utils.task_progress import progression_en_cours

    from .tasks import ASSESS_CACHE_KEY, assess_proposed_task
    en_cours = progression_en_cours(ASSESS_CACHE_KEY)
    if en_cours:
        return JsonResponse({'success': True, 'already_running': True, 'progress': en_cours})
    from django.core.cache import cache
    cache.delete(ASSESS_CACHE_KEY)   # pas d'état TERMINÉ d'une passe précédente au 1er suivi
    started = assess_proposed_task.delay()
    return JsonResponse({'success': True, 'started': True, 'task_id': started.id})


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_sync_benchmarks(request):
    """Mesure de PERFORMANCE par bancs tiers — bouton distinct de « Évaluer la confiance ».

    ⚠ Ce sont DEUX indicateurs différents, et les confondre a bloqué Fabien des semaines
    (2026-08-31) : le jury LLM charge un modèle sur l'Ollama hôte (crash connu), alors que
    cette mesure-ci est **purement réseau** (Artificial Analysis + Arena) et ne touche pas
    le GPU. Elle n'avait simplement jamais eu de déclencheur d'écran. File `default`.
    """
    from wama.common.utils.task_progress import progression_en_cours

    from .tasks import BENCH_CACHE_KEY, sync_benchmarks_task
    en_cours = progression_en_cours(BENCH_CACHE_KEY)
    if en_cours:
        return JsonResponse({'success': True, 'already_running': True, 'progress': en_cours})
    started = sync_benchmarks_task.delay()
    return JsonResponse({'success': True, 'started': True, 'task_id': started.id})


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_sync_benchmarks_progress(request):
    """Avancement de la mesure de performance (cache Redis, écrit par la tâche)."""
    from django.core.cache import cache

    from .tasks import BENCH_CACHE_KEY
    progress = cache.get(BENCH_CACHE_KEY)
    return JsonResponse({'success': True, 'running': bool(progress), 'progress': progress})


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_prospect_assess_progress(request):
    """Avancement de la passe de confiance (cache Redis, écrit par la tâche)."""
    from django.core.cache import cache

    from .tasks import ASSESS_CACHE_KEY
    progress = cache.get(ASSESS_CACHE_KEY)
    return JsonResponse({'success': True, 'running': bool(progress), 'progress': progress})


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_prospect_install_progress(request):
    """Les installations EN COURS ou en attente, et celles finies depuis `?since=<instant ISO>` (le
    `now` de la réponse précédente : l'horloge est celle du serveur), chacune dans la ligne de
    suivi commune (`install_history.install_rows`, 2026-11-06) — la page les reprend à son
    ouverture, celles qu'elle n'a pas lancées comprises (l'assistant, une app qui attend son
    modèle), et dit l'issue de celles qu'elle suivait. F5-proof : l'état vit au journal et au
    cache, pas dans le navigateur. (La forme `?model_id=<clé>`, qui rendait le cache d'UNE clé à
    `mmProspectPoll`, est retirée avec lui — R220.)"""
    from django.utils import timezone
    from django.utils.dateparse import parse_datetime

    from .services.install_history import install_rows
    now = timezone.now()
    since = parse_datetime(request.GET.get('since') or '')
    return JsonResponse({'success': True, 'now': now.isoformat(),
                         'installs': install_rows(since=since, now=now)})


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_prospect_reject(request):
    """Rejette (supprime) un candidat proposé."""
    from .models import AIModel
    try:
        data = json.loads(request.body or '{}')
        model_id = data.get('model_id')
        n, _ = AIModel.objects.filter(model_key=model_id, is_proposed=True).delete()
        return JsonResponse({'success': bool(n)})
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.exception("api_prospect_reject failed")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_model_uninstall(request):
    """Désinstalle un modèle INSTALLÉ : retrait des poids (Ollama ou snapshot HF), catalogue
    recalé, backend jamais touché. Miroir de l'installation — corps dans
    `model_installer.uninstall_model` (gardes : chargé → refus, candidat → refus ; poids
    PARTAGÉS avec d'autres lignes → 409 `needs_confirmation`, repris avec `include_shared`)."""
    from .services.model_installer import uninstall_model
    try:
        data = json.loads(request.body or '{}')
        model_id = data.get('model_id')
        if not model_id:
            return JsonResponse({'success': False, 'error': 'model_id required'}, status=400)
        # `withdraw` : retirer aussi des choix des applications — l'option COCHÉE par défaut
        # (2026-10-29) ; une requête qui ne la dit pas la prend donc.
        res = uninstall_model(model_id, include_shared=bool(data.get('include_shared')),
                              via='model_manager', withdraw=bool(data.get('withdraw', True)))
        if not res.get('ok'):
            if res.get('needs_confirmation'):
                return JsonResponse({'success': False, 'needs_confirmation': True,
                                     'error': res.get('error'), 'sharing': res.get('sharing'),
                                     'dependents': res.get('dependents')}, status=409)
            return JsonResponse({'success': False, 'error': res.get('error')}, status=400)
        return JsonResponse({'success': True, 'freed_gb': res.get('freed_gb'),
                             'name': res.get('name'), 'kind': res.get('kind'),
                             'also_marked': res.get('also_marked') or [],
                             'affected': res.get('affected') or [],
                             'withdrawn': res.get('withdrawn') or []})
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    except Exception as e:
        logger.exception("api_model_uninstall failed")
        return JsonResponse({'success': False, 'error': str(e)}, status=500)


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_model_measure(request):
    """« Mesurer » : le modèle ENTRE dans les mesures déjà en place pour sa tâche
    (`common/catalog/measures.py`, `WAMA_QUALITE §10.13`). `dry_run` : ce qu'il ferait, lu tout
    de suite ; sinon l'entrée part en tâche de fond par la file de l'installation
    (`queue_enrollment`) — elle pose des cards et des passages de banc, le calcul vient après."""
    from .services.model_evaluation import enroll, queue_enrollment
    from .models import AIModel
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    ident = str(data.get('model_id') or '').strip()
    model = (AIModel.objects.filter(pk=int(ident)).first() if ident.isdigit()
             else AIModel.objects.filter(model_key=ident).first())
    if model is None:
        return JsonResponse({'success': False, 'error': 'modèle introuvable'}, status=404)
    if not model.is_downloaded:
        return JsonResponse({'success': False, 'error': "modèle non installé : rien à mesurer"},
                            status=400)
    if data.get('dry_run'):
        return JsonResponse({'success': True, 'dry_run': True,
                             **enroll(model.model_key, dry_run=True, retry=True)})
    return JsonResponse({'success': True, 'model': model.model_key,
                         'queued': bool(queue_enrollment([model.model_key], retry=True))})


@login_required
def function_catalog(request):
    """Catalogue des FONCTIONS de traitement WAMA Data (card-style, tri/filtre côté client).
    Lit `FUNCTION_CATALOG` (fonctions pures + app-bound déclarées par capacités).

    Ce que le compte voit (`ROADMAP §29` étape 4) : une fonction du code suit l'accès de l'app qui
    la porte (`accessible_specs`, la règle de la palette du Studio — la page listait les process
    des jumelles à tous) ; une fonction d'utilisateur passe le filtre des catalogues."""
    from wama.common.catalog.function_catalog import FUNCTION_CATALOG, accessible_specs, load_all
    from wama.common.services.registry_pages import entries_context
    from wama.common.services.user_functions import as_dict, visible_functions
    load_all()
    # + fonctions UTILISATEUR (BDD) que ce compte voit : les siennes, sa portée, les publiques — avec leur provenance et
    # leurs gestes (`services/user_functions`, 2026-12-08), ceux de toute ligne à auteur.
    funcs = ([spec.to_dict() for spec in accessible_specs(request.user, FUNCTION_CATALOG.values())]
             + [as_dict(uf, request.user) for uf in visible_functions(request.user)])
    pure = {True: 'Pure', False: 'Liée à une app'}

    def ports(declared):
        return [(p['data_type'], 'facultatif' if p.get('optional') else '') for p in declared or ()]
    rows = []
    for f in funcs:
        alone, owned = f['binding'] == 'pure', f if f.get('pk') else None
        rows.append({
            'id': f['key'], 'name': f['name'], 'text': f['description'], 'owned': owned, 'filed': f['key'], 'search': ' '.join(f.get('tags') or ()),
            'badges': [(pure[alone] if alone else f"app · {f['app']}", 'green' if alone else 'grey'), (f['category'], 'accent')]
                      + ([(label, 'purple') for label in (f['provenance'], f['scope_label']) if label] if owned else []),
            'lines': [('Reçoit', ports(f.get('inputs'))), ('Rend', ports(f.get('outputs'))),
                      ('Projets', [(p, '') for p in f.get('projects') or ()]), ('Mots-clés', [(t, '') for t in f.get('tags') or ()])],
            'facets': {'liaison': pure[alone], 'categorie': f['category'], 'projet': f.get('projects') or [], 'app': f.get('app') or ''},
            'sorts': {'category': f['category'], 'app': f.get('app') or ''}})
    # Volet = le détail de la fonction cliquée (inspecteur de registre, 2026-11-07) ; il ne portait
    # que 3 cadres vides jusque-là (WAMA_VOLETS §2) — on ne rouvre que ce qu'on remplit.
    return render(request, 'model_manager/function_catalog.html', {
        **entries_context(rows, facets=(('liaison', 'Liaison', 'Toutes'), ('categorie', 'Catégorie', 'Toutes'),
                                        ('projet', 'Projet', 'Tous'), ('app', 'App', 'Toutes')),
                          sorts=(('category:asc', 'Catégorie'), ('app:asc', 'App')),
                          placeholder='Rechercher (nom, description, mot-clé…)'),
        'owned_registry': 'functions', 'delete_confirm': 'Supprimer cette fonction ?',
        'stats': {'pure': sum(1 for f in funcs if f['binding'] == 'pure'), 'app': sum(1 for f in funcs if f['binding'] == 'app'),
                  'categories': len({f['category'] for f in funcs}), 'projects': len({p for f in funcs for p in f.get('projects') or ()})},
        'volet': volet(medias=False, actions=False)})


@login_required
def library_catalog(request):
    """Catalogue des LIBRAIRIES externes — page de gestion du registre `common.models.Library`
    (né de la projection `write_back_library`, jamais édité main). La page LIT le registre et
    MESURE l'installation live (`importlib.metadata`). Elle n'écrit rien elle-même : ses gestes
    (simuler, installer, retirer — 2026-11-08) passent par `api_library_action`, donc par
    `request_library_action` et les pilotes de la ligne de commande ; `is_allowed` n'est posé que
    par la demande d'installation d'un administrateur (verrou n°2 : jamais par le write-back).
    Demandée par Fabien le 2026-08-11 (le registre existait sans surface).

    MULTI-VENV (2026-12-06) : UNE ligne par librairie, et sa version MESURÉE dans CHAQUE
    environnement déclaré (`scripts/wama_services.sh`) — un venv Windows compris, lu sans y rien
    exécuter. La facette « Environnement » filtre par venv : la même distribution de deux venvs
    n'est jamais confondue. La version « live » d'une carte est celle de l'environnement où la
    librairie VIT (`Library.home_environment` : la référence, sauf une librairie qui ne vit
    qu'ailleurs)."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.app_registry import world_label
    from wama.common.manifests.builtin.library import LIBRARY_ROLES, vendor_ref
    from wama.common.models import Library
    from wama.common.services.library_index import _normalise, installed_distributions
    from wama.common.utils.service_supervision import declared_environments

    from .services.library_updates import (SIMULATION_ONLY_LABEL, UPDATE_KEY, UPDATE_STATE_LABELS,
                                           applicable, mark_note, state_label)
    from .services.library_updates import item_id as update_item

    environments = declared_environments()
    measured = {name: installed_distributions(name) for name in environments}
    rows, details = [], []
    for lib in Library.objects.all():
        role = LIBRARY_ROLES.get(lib.role, '')
        world = world_label(lib.world or 'transverse')
        targets = lib.targets()
        versions = {}
        for name in environments:
            version = (measured[name].get(_normalise(lib.key)) or {}).get('version')
            if not version and lib.vendor:
                # Une librairie VENDORISÉE n'est pas une distribution pip : son installation est celle
                # que son installeur a constatée (`vendor_installer`), pas une métadonnée du venv.
                version = lib.installed_in(name)
            if version:
                versions[name] = version
        # La version « live » est celle de l'environnement où la librairie VIT (`home_environment`,
        # le même que visent « Installer » et « Retirer ») : une librairie qui ne vit que dans un
        # environnement à part s'affiche installée, comme en mono-venv.
        home = lib.home_environment()
        live = versions.get(home)
        spec = targets.get(home) or lib.pip_spec or ''
        declared = spec.split('==', 1)[1] if '==' in spec else lib.version or ''
        drift = bool(live and declared and live != declared)
        # La dérive d'un AUTRE environnement se lit contre ce qu'il déclare.
        drifts = sorted(name for name, spec_env in targets.items()
                        if name != home and '==' in spec_env and versions.get(name)
                        and versions[name] != spec_env.split('==', 1)[1])
        others = {name: version for name, version in versions.items() if name != home}
        # Les MISES À JOUR relevées (`library_updates`) vivent aussi sur la page de leur registre
        # (décision de Fabien du 2026-12-09) : la tuile les montre, la facette les filtre, la fiche les
        # décide — par la décision de la supervision (`supervision.decide`, type `library_update`).
        updates = [{'id': update_item(lib.key, name), 'environment': name,
                    'from': mark.get('from', ''), 'to': mark.get('to', ''),
                    'verdict': mark.get('verdict', ''), 'note': mark_note(mark),
                    'state': state_label(mark), 'can_accept': applicable(mark),
                    'settled': (mark.get('settled') or {}).get('note', '')}
                   for name, mark in sorted(((lib.extra_info or {}).get(UPDATE_KEY) or {}).items())
                   if isinstance(mark, dict)]
        rows.append({'lib': lib, 'live_version': live, 'drift': drift or bool(drifts),
                     'role': role, 'world': world, 'others': others,
                     'environments': ' · '.join(sorted(versions)), 'updates': updates,
                     'update_facet': ' · '.join(sorted({u['state'] for u in updates})) or 'aucune'})
        # La FICHE du volet (2026-11-08, `WAMA_VOLETS §2` point 2) : les champs du registre tels
        # qu'ils sont, plus ce que la page MESURE — rendue par `WamaDetails` d'après le schéma de
        # la page, comme la fiche d'un modèle. Rien n'y est recalculé côté navigateur.
        vendor = lib.vendor or {}
        details.append({
            'key': lib.key, 'name': lib.name, 'summary': lib.summary,
            'declared_version': declared, 'live_version': live or '', 'drift': drift, 'home': home,
            'route': 'vendor' if vendor else 'pip', 'role': role, 'world': world,
            'pip_spec': lib.pip_spec, 'requires_python': lib.requires_python,
            'license': lib.license, 'author': lib.author, 'repository': lib.repository,
            'vendor': vendor_ref(vendor, digits=12) if vendor else '',
            'dependencies': list(lib.dependencies or []),
            'constraints_pip': list((lib.constraints or {}).get('pip') or []),
            'no_deps': bool((lib.constraints or {}).get('no_deps')),
            'is_allowed': lib.is_allowed,
            # Par environnement : la version MESURÉE, le spécificateur DÉCLARÉ (`install.environments`)
            # et l'ORIGINE d'une installation hors index (`library_index.distribution_origin` : un
            # commit git, un dossier, une archive, une version locale — ce que la route n'installe pas).
            'environments': [{'environment': name, 'version': versions.get(name, ''),
                              'declared': targets.get(name, ''),
                              'origin': (measured[name].get(_normalise(lib.key)) or {}).get('origin', '')}
                             for name in environments if name in versions or name in targets],
            # Les MISES À JOUR relevées (`library_updates`) : « Mettre à jour » sur celles qui entrent
            # seules, « Chercher les contraintes (librarian) » sur celles qui déplaceraient des paquets.
            'updates': updates,
        })
    stats = {
        'total': len(rows),
        'installed': sum(1 for r in rows if r['live_version']),
        'allowed': sum(1 for r in rows if r['lib'].is_allowed),
        'drift': sum(1 for r in rows if r['drift']),
        'updates': sum(1 for r in rows if r['updates']),
    }
    # Facettes SANS options : en mode client la brique les dérive du DOM, et les valeurs y sont
    # déjà les libellés affichés (« installée »/« absente »…). Rien à déclarer, donc rien qui
    # puisse lister un état absent de la page. Sauf « Environnement », MULTIPLE (une librairie
    # peut vivre dans plusieurs venvs) : ses options se DÉCLARENT, ce sont les environnements
    # déclarés (`wama-filter-bar.js`, `MULTIPLE`).
    facettes = [
        {'cle': 'installee', 'label': 'Installation', 'tous': 'Toutes'},
        {'cle': 'environment', 'label': 'Environnement', 'tous': 'Tous',
         'options': {name: name for name in environments}},
        {'cle': 'allowlist', 'label': 'Allowlist', 'tous': 'Toutes'},
        # MULTIPLE aussi : une librairie relevée dans deux environnements porte deux états.
        {'cle': 'update', 'label': 'Mise à jour', 'tous': 'Toutes',
         'options': {label: label for label in ('aucune', *UPDATE_STATE_LABELS.values(),
                                                SIMULATION_ONLY_LABEL)}},
        {'cle': 'role', 'label': 'Rôle', 'tous': 'Tous'},
        {'cle': 'world', 'label': 'Monde', 'tous': 'Tous'},
    ]

    # Volet = la fiche de la librairie cliquée, et ses ACTIONS (2026-11-08, `WAMA_VOLETS §2`
    # point 2) : simuler l'installation pour un développeur, installer ou retirer pour un
    # administrateur — les gestes de `request_library_action`. Un compte ordinaire lit la fiche
    # sans section Actions : on ne rouvre que ce qu'on remplit.
    # La file des propositions de LIBRAIRIES (rôle `librarian`) se lit ici, sur la page de son
    # registre (décision de Fabien, 2026-11-07) — par les comptes qui lisent la file.
    can_plan = is_admin_or_dev(request.user)
    return render(request, 'model_manager/library_catalog.html',
                  {'rows': rows, 'stats': stats, 'facets': facettes, 'placeholder': 'Rechercher une librairie…',
                   'library_details': details,
                   'volet': volet(medias=False, actions=can_plan),
                   'can_read_proposals': can_plan,
                   'can_plan_libraries': can_plan,
                   'can_install_libraries': is_admin_tier(request.user)})


#: Pourquoi une demande de geste sur une librairie est refusée → code HTTP.
_LIBRARY_ACTION_CODES = {'unknown_action': 400, 'unknown_environment': 400, 'not_found': 404,
                         'forbidden': 403, 'nothing_to_settle': 409}


@login_required
@user_passes_test(is_admin_or_dev)
@require_POST
def api_library_action(request):
    """Demande un geste sur une librairie — `{key, action, environment?}`, `action` ∈ plan / install /
    reinstall / uninstall / settle (`model_installer.LIBRARY_ACTIONS`).
    Le corps vit dans `model_installer.request_library_action`, partagé avec l'outil de
    l'assistant (droit d'administrateur pour écrire le venv compris) ; cette vue ne fait que
    traduire son verdict en HTTP."""
    from .services.model_installer import request_library_action
    try:
        data = json.loads(request.body or '{}')
    except json.JSONDecodeError:
        return JsonResponse({'success': False, 'error': 'Invalid JSON'}, status=400)
    res = request_library_action(str(data.get('key') or ''), str(data.get('action') or ''),
                                 user=request.user, via='model_manager',
                                 environment=str(data.get('environment') or ''))
    if not res.get('ok'):
        return JsonResponse({'success': False, 'error': res.get('error', 'refusé')},
                            status=_LIBRARY_ACTION_CODES.get(res.get('reason'), 500))
    return JsonResponse({'success': True, **{k: v for k, v in res.items() if k != 'ok'}})


@login_required
@user_passes_test(is_admin_or_dev)
@require_GET
def api_library_action_state(request):
    """Où en est le dernier geste sur la librairie `?key=` (`model_installer.library_action_state`,
    la lecture que l'outil `get_library_action` fait aussi)."""
    from .services.model_installer import library_action_state
    return JsonResponse({'success': True,
                         'state': library_action_state(request.GET.get('key') or '')})
