"""
WAMA Anonymizer - URLs Configuration
"""

from django.urls import path
from wama.common.views import AppAboutView, AppHelpView
from . import views

app_name = 'wama.anonymizer'

urlpatterns = [
    # Pages principales
    path('', views.IndexView.as_view(), name='index'),
    path('upload/', views.IndexView.as_view(), name='upload'),  # Alias pour upload (même page que index)
    path('about/', AppAboutView.as_view(), name='about'),
    path('help/', AppHelpView.as_view(), name='help'),

    # Opérations
    path('queue_count/', views.queue_count, name='queue_count'),
    path('card/<int:pk>/html/', views.card_html, name='card_html'),
    path('start/<int:pk>/', views.start, name='start'),
    path('start/<int:pk>/<str:process>/', views.start_process, name='start_process'),
    # Suivre un objet désigné sur la page de correction (2026-11-16) : routes de geste des surfaces.
    path('track/<int:pk>/cursor/', views.track_cursor, name='track_cursor'),
    path('track/<int:pk>/results/', views.track_results, name='track_results'),
    path('stop/<int:pk>/', views.stop, name='stop'),
    path('start_all/', views.start_all, name='start_all'),
    # Réglages de l'UTILISATEUR (brique commune user_settings, 2026-09-27) — ex-`update_settings/`
    # (réglage par champ) et ex-`reset_media_settings/`, `expand_area/`, retirés avec les tables.
    path('user_settings/', views.get_user_anonymizer_settings, name='get_user_settings'),
    # Les choix du réglage « Objets à flouter » (source `detection_classes` de WamaParams, 2026-12-03).
    path('api/class-choices/', views.api_class_choices, name='api_class_choices'),
    path('user_settings/save/', views.save_user_anonymizer_settings, name='save_user_settings'),
    # Route au FORMAT COMMUN (2026-08-23) — les 9 autres apps exposent `delete/<pk>/` et
    # répondent l'état du lot (`batch`) ; c'est ce contrat que la brique `queue-actions.js` consomme.
    path('delete/<int:pk>/', views.delete, name='delete'),
    path('reset_user_settings/', views.reset_user_settings, name='reset_user_settings'),
    # Suivi d'UNE card au FORMAT COMMUN (2026-10-03, fabrique `make_progress_views`) — remplace
    # `process_progress/?media_id=` (REMOVAL_LEDGER R95), dont la branche « globale » n'avait
    # aucun appelant.
    path('progress/<int:pk>/', views.progress, name='progress'),
    # Route au FORMAT COMMUN (2026-08-23) — un téléchargement est un GET, et c'est ce que la
    # brique `_download_button.html` rend. Les anciennes formes `clear_media/` et `download_media/`
    # (POST + `media_id`), sans appelant, sont retirées le 2026-11-02 (REMOVAL_LEDGER R205).
    path('download/<int:pk>/', views.download, name='download'),
    path('stop_process/', views.stop_process_view, name='stop_process'),

    # Opérations groupées
    path("check_all_processed/", views.check_all_processed, name="check_all_processed"),
    path('clear_all_media/', views.clear_all_media, name='clear_all_media'),
    path('download_all_media/', views.download_all_media, name='download_all_media'),

    # Console & Progress
    path('console/', views.console_content, name='console'),
    path('global_progress/', views.global_progress, name='global_progress'),

    # Debug
    path('debug/media-status/', views.debug_media_status, name='debug_media_status'),

    # Duplication
    path('duplicate/<int:pk>/', views.duplicate, name='duplicate'),   # FORMAT COMMUN (2026-10-31)

    # Modern Modal-Based Settings
    path('get_media_settings/<int:media_id>/', views.get_media_settings, name='get_media_settings'),
    # Réglages d'UN élément au FORMAT COMMUN (`WAMA_APP_CONVENTIONS §3.1`, 2026-10-31) — remplace
    # `save_media_settings/`, où le `media_id` était posté.
    path('settings/<int:pk>/', views.update_settings, name='update_settings'),

    # SAM3 (Segment Anything Model 3) Endpoints
    path('sam3/status/', views.get_sam3_status_view, name='sam3_status'),
    path('sam3/validate-prompt/', views.validate_prompt_view, name='validate_prompt'),
    path('sam3/examples/', views.get_sam3_examples, name='sam3_examples'),

    # Batch operations (Type A: media_list)
    path('batch/template/', views.batch_template, name='batch_template'),
    path('batch/preview/', views.batch_preview, name='batch_preview'),
    path('batch/create/', views.batch_create, name='batch_create'),
    path('batch/consolidate/', views.consolidate, name='consolidate'),
    # Manipulation directe de la file (fabrique commune) — adoptée le 2026-09-04 avec l'UI drag&drop.
    path('reorder/', views.reorder, name='reorder'),
    path('reorder-queue/', views.reorder_queue, name='reorder_queue'),
    path('merge/', views.merge, name='merge'),
    path('move-to-batch/<int:pk>/', views.move_to_batch, name='move_to_batch'),
    path('remove-from-batch/<int:pk>/', views.remove_from_batch, name='remove_from_batch'),
    path('batch/<int:pk>/delete/', views.batch_delete, name='batch_delete'),
    path('batch/<int:pk>/duplicate/', views.batch_duplicate, name='batch_duplicate'),
    path('batch/<int:pk>/download/', views.batch_download, name='batch_download'),
    path('batch/<int:pk>/start/', views.batch_start, name='batch_start'),
    path('batch/<int:pk>/update/', views.batch_update, name='batch_update'),
    path('batch/<int:pk>/promote/', views.batch_promote, name='batch_promote'),
    path('batch/<int:pk>/realign/', views.batch_realign, name='batch_realign'),
]
