"""
Model Manager URL patterns.
"""

from django.urls import path
from . import views

app_name = 'model_manager'

urlpatterns = [
    # Dashboard
    path('', views.index, name='index'),

    # API endpoints - Models
    path('api/models/', views.api_models_list, name='api_models_list'),
    path('api/memory/', views.api_memory_stats, name='api_memory_stats'),
    path('api/unload/', views.api_unload_model, name='api_unload_model'),
    path('api/clear-gpu/', views.api_clear_gpu, name='api_clear_gpu'),
    path('api/debug/', views.api_debug_stats, name='api_debug_stats'),

    # API endpoints - Format Conversion
    path('api/formats/', views.api_format_stats, name='api_format_stats'),
    path('api/convert/', views.api_convert_model, name='api_convert_model'),
    path('api/convert/batch/', views.api_batch_convert, name='api_batch_convert'),
    path('api/convert/options/', views.api_conversion_options, name='api_conversion_options'),
    path('api/convert/suggestions/', views.api_conversion_suggestions, name='api_conversion_suggestions'),

    # API endpoints - Memory Management
    path('api/memory/detailed/', views.api_memory_detailed, name='api_memory_detailed'),
    path('api/memory/tracked/', views.api_tracked_models, name='api_tracked_models'),
    path('api/memory/idle/', views.api_idle_models, name='api_idle_models'),
    path('api/services/', views.api_services, name='api_services'),
    path('api/services/control/', views.api_service_control, name='api_service_control'),
    # Accord EXPLICITE de l'utilisateur pour libérer toute la carte au profit d'UN item en
    # attente de ressources (B1, 2026-09-20) — le gouverneur ne décharge jamais d'office.
    path('api/vram/grant/', views.api_vram_grant, name='api_vram_grant'),
    path('api/memory/large-objects/', views.api_large_objects, name='api_large_objects'),
    path('api/memory/snapshot/', views.api_memory_snapshot, name='api_memory_snapshot'),

    # API endpoints - Memory Cleanup
    path('api/cleanup/idle/', views.api_cleanup_idle, name='api_cleanup_idle'),
    path('api/cleanup/aggressive/', views.api_aggressive_cleanup, name='api_aggressive_cleanup'),
    path('api/backup-db/', views.api_backup_db, name='api_backup_db'),
    path('api/cleanup/gpu-cache/', views.api_clear_gpu_cache, name='api_clear_gpu_cache'),
    path('api/cleanup/gc/', views.api_force_gc, name='api_force_gc'),
    path('api/cleanup/unload/', views.api_unload_model_by_id, name='api_unload_model_by_id'),

    # API endpoints - Memory Cleaner Control
    path('api/cleaner/status/', views.api_cleaner_status, name='api_cleaner_status'),
    path('api/cleaner/configure/', views.api_cleaner_configure, name='api_cleaner_configure'),
    path('api/cleaner/start/', views.api_cleaner_start, name='api_cleaner_start'),
    path('api/cleaner/stop/', views.api_cleaner_stop, name='api_cleaner_stop'),

    # API endpoints - Remote Backup
    path('api/backup/status/', views.api_backup_status, name='api_backup_status'),
    path('api/backup/list/', views.api_backup_list, name='api_backup_list'),
    path('api/backup/model/', views.api_backup_model, name='api_backup_model'),
    path('api/backup/models/start/', views.api_backup_models_start, name='api_backup_models_start'),
    path('api/backup/models/progress/', views.api_backup_models_progress, name='api_backup_models_progress'),
    path('api/backup/media/start/', views.api_backup_media_start, name='api_backup_media_start'),
    path('api/backup/media/progress/', views.api_backup_media_progress, name='api_backup_media_progress'),
    path('api/convert-and-backup/', views.api_convert_and_backup, name='api_convert_and_backup'),

    # API endpoints - Database Catalog (fast)
    path('api/models/db/', views.api_models_db, name='api_models_db'),
    # Options d'un select, tirées du catalogue (source `catalog` de WamaParams) — la
    # dernière jambe de la route F4b. Liste par DOMAINE ; le grisage reste au client.
    path('api/models/options/', views.api_model_options, name='api_model_options'),
    path('api/sync/', views.api_sync_models, name='api_sync_models'),
    path('api/catalog/stats/', views.api_catalog_stats, name='api_catalog_stats'),
    path('api/sync/logs/', views.api_sync_logs, name='api_sync_logs'),

    # API endpoints - File Watcher
    path('api/watcher/status/', views.api_watcher_status, name='api_watcher_status'),
    path('api/watcher/control/', views.api_watcher_control, name='api_watcher_control'),

    # API endpoints - Disk Space
    path('api/disk/', views.api_disk_space, name='api_disk_space'),
    path('api/disk/check/', views.api_check_disk_space, name='api_check_disk_space'),

    # API endpoints - Diagnostics
    path('api/diagnose/', views.api_diagnose_models, name='api_diagnose_models'),

    # API endpoints - Prospection (proposés par IA, Ollama-first)
    path('api/prospect/ollama/', views.api_prospect_ollama, name='api_prospect_ollama'),
    path('api/prospect/install/', views.api_prospect_install, name='api_prospect_install'),
    path('api/prospect/install/progress/', views.api_prospect_install_progress,
         name='api_prospect_install_progress'),
    path('api/prospect/install/options/', views.api_prospect_install_options,
         name='api_prospect_install_options'),
    # La route d'un modèle (étapes, ce qui reste), lue par sa fiche (2026-12-03).
    path('api/model/route/', views.api_model_route, name='api_model_route'),
    path('api/prospect/assess/', views.api_prospect_assess, name='api_prospect_assess'),
    path('api/prospect/assess/progress/', views.api_prospect_assess_progress,
         name='api_prospect_assess_progress'),
    path('api/prospect/reject/', views.api_prospect_reject, name='api_prospect_reject'),
    # Propositions de MANIFESTES (rôles wama-dev-ai) : plan, puis Valider / Rejeter (2026-09-29).
    path('api/manifest-proposals/', views.api_manifest_proposals, name='api_manifest_proposals'),
    path('api/manifest-proposals/decide/', views.api_manifest_proposal_decide,
         name='api_manifest_proposal_decide'),
    # Performance par bancs TIERS — indicateur DISTINCT de la confiance de prospection
    # (réseau seul, aucun GPU). Cf. WAMA_APP_GENERATION_ROUTE §F4b.
    path('api/benchmarks/sync/', views.api_sync_benchmarks, name='api_sync_benchmarks'),
    path('api/benchmarks/progress/', views.api_sync_benchmarks_progress,
         name='api_sync_benchmarks_progress'),
    path('api/model/uninstall/', views.api_model_uninstall, name='api_model_uninstall'),
    path('api/model/task-limit/', views.api_model_task_limit, name='api_model_task_limit'),
    path('api/model/measure/', views.api_model_measure, name='api_model_measure'),
    # ⚠ Noms au PLURIEL, alignés sur leurs chemins — norme des pages registres (Fabien,
    # 01/09) : `<pluriel-anglais>_catalog`. Les vues gardent leur nom (module ≠ URL).
    path('functions/', views.function_catalog, name='functions_catalog'),
    path('libraries/', views.library_catalog, name='libraries_catalog'),
    # Les gestes d'une librairie (simuler, installer, retirer) et l'état de leur tâche (2026-11-08).
    path('api/library/action/', views.api_library_action, name='api_library_action'),
    path('api/library/action/state/', views.api_library_action_state,
         name='api_library_action_state'),
]
