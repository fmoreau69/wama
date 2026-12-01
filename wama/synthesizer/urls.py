"""
WAMA Synthesizer - URLs Configuration
"""

from django.urls import path
from wama.common.views import AppAboutView, AppHelpView
from . import views

app_name = 'synthesizer'

urlpatterns = [
    # Pages principales
    path('', views.IndexView.as_view(), name='index'),
    path('about/', AppAboutView.as_view(), name='about'),
    path('help/', AppHelpView.as_view(), name='help'),

    # Opérations sur les synthèses
    path('upload/', views.upload, name='upload'),
    path('consolidate/', views.consolidate, name='consolidate'),
    # Manipulation directe de la file (fabrique commune, variante liaison)
    path('reorder/', views.reorder, name='reorder'),
    path('reorder-queue/', views.reorder_queue, name='reorder_queue'),
    path('merge/', views.merge, name='merge'),
    path('move-to-batch/<int:pk>/', views.move_to_batch, name='move_to_batch'),
    path('remove-from-batch/<int:pk>/', views.remove_from_batch, name='remove_from_batch'),
    # `upload-text/` retirée le 2026-11-27 : le texte saisi se dépose par `upload/`, sous `work_text`.
    # `text-preview/<pk>/` retirée le 2026-10-12 : la face Entrée de l'aperçu unifié sert le
    # texte (saisi, ou extrait du fichier), ouverte par le geste commun de la card.
    # « Écouter » (2026-12-01) : le texte de la card dit EN FLUX, la route `instant` de la capacité
    # `instant_preview` ; elle remplace `voice-preview/` (les premiers mots en fichier, R266), qui
    # remplaçait le flux SSE `voice-preview-stream/` (retiré le 2026-09-28).
    path('instant/', views.instant, name='instant'),
    path('start/<int:pk>/', views.start, name='start'),
    path('start/<int:pk>/<str:process>/', views.start_process, name='start_process'),
    path('stop/<int:pk>/', views.stop, name='stop'),
    path('progress/<int:pk>/', views.progress, name='progress'),
    path('card/<int:pk>/html/', views.card_html, name='card_html'),
    path('global-progress/', views.global_progress, name='global_progress'),
    path('download/<int:pk>/', views.download, name='download'),
    path('delete/<int:pk>/', views.delete, name='delete'),
    path('duplicate/<int:pk>/', views.duplicate, name='duplicate'),
    path('settings/<int:pk>/', views.update_settings, name='update_settings'),

    # Opérations groupées
    path('start-all/', views.start_all, name='start_all'),
    path('clear-all/', views.clear_all, name='clear_all'),
    path('download-all/', views.download_all, name='download_all'),

    # Console
    path('console/', views.console_content, name='console'),

    # Import individual from server path (FileManager batch bypass)
    path('import-individual-from-path/', views.import_individual_from_path, name='import_individual_from_path'),

    # Batch synthesis
    path('batch/', views.batch_list, name='batch_list'),
    path('batch/template/', views.batch_template, name='batch_template'),
    path('batch/preview/', views.batch_preview, name='batch_preview'),
    path('batch/create/', views.batch_create, name='batch_create'),
    path('batch/<int:pk>/start/', views.batch_start, name='batch_start'),
    path('batch/<int:pk>/status/', views.batch_status, name='batch_status'),
    path('batch/<int:pk>/download/', views.batch_download, name='batch_download'),
    path('batch/<int:pk>/delete/', views.batch_delete, name='batch_delete'),
    path('batch/<int:pk>/update/', views.batch_update, name='batch_update'),
    path('batch/<int:pk>/duplicate/', views.batch_duplicate, name='batch_duplicate'),
    path('batch/<int:pk>/promote/', views.batch_promote, name='batch_promote'),
    path('batch/<int:pk>/realign/', views.batch_realign, name='batch_realign'),
]