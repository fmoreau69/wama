import re

from django.urls import path, include, re_path
from django.conf import settings
from django.contrib import admin
from django.views.generic.base import RedirectView
from django.contrib.staticfiles.storage import staticfiles_storage
from django.http import HttpResponse
from . import views
from wama.common.published_views import published_app

urlpatterns = [
    path('api/v1/', include(('wama.api.v1.urls', 'api_v1'), namespace='api_v1')),
    path('', views.home, name='home'),
    path('presentation/', views.presentation, name='presentation'),
    path('presentation/access-cases/', views.presentation_access_cases, name='presentation_access_cases'),
    path('presentation/archive/<slug:slug>/', views.presentation_archive, name='presentation_archive'),
    path('architecture/', views.architecture, name='architecture'),
    path('fiches/', views.fiches, name='fiches'),
    path('licensing/', views.licensing, name='licensing'),
    path('reports/<slug:slug>/', views.report, name='report'),
    # Export PDF (`views.PDF_PAGES`, `REPORTS`) : `pdf/` sous la page, lien relatif depuis la page,
    # et ses RÉGLAGES (`views.page_pdf_options`, 2026-11-19), lus par la modale commune. Une route
    # par présentation DÉCLARÉE (`common/reports.PRESENTATIONS`, 2026-12-16) — plus une liste à part.
    *[route for name in views.PDF_PAGES for route in (
        path(f'{name}/pdf/', views.page_pdf, {'page': name}, name=f'{name}_pdf'),
        path(f'{name}/pdf/options/', views.page_pdf_options, {'page': name},
             name=f'{name}_pdf_options'))],
    path('reports/<slug:slug>/pdf/', views.page_pdf, {'page': 'report'}, name='report_pdf'),
    path('reports/<slug:slug>/pdf/options/', views.page_pdf_options, {'page': 'report'},
         name='report_pdf_options'),
    path('api/ai-chat/', views.ai_chat, name='ai_chat'),
    path('api/ai-chat/clear/', views.ai_chat_clear, name='ai_chat_clear'),
    path('api/ai-chat/settings/', views.ai_chat_settings, name='ai_chat_settings'),
    path('api/ai-chat/follow-ups/', views.ai_chat_follow_ups, name='ai_chat_follow_ups'),
    path('api/ai-chat/jobs/', views.ai_chat_jobs, name='ai_chat_jobs'),
    path('api/ai-chat/thread/', views.ai_chat_thread, name='ai_chat_thread'),
    path('api/ai-chat/threads/', views.ai_chat_threads, name='ai_chat_threads'),
    path('api/ai-chat/stream/', views.ai_chat_stream, name='ai_chat_stream'),
    # Ce que la page a vu d'erreurs, pour l'assistant (T4, 2026-12-01) — `get_my_page_errors`.
    path('api/ai-chat/page-errors/', views.ai_chat_page_errors, name='ai_chat_page_errors'),
    # Le chat du visiteur sans compte : du texte, sans outil, sans fichier (`services/visitor_assistant.py`).
    path('api/visitor-chat/', views.visitor_chat, name='visitor_chat'),
    path('api/tts-kokoro/', views.kokoro_tts, name='kokoro_tts'),
    path('api/stt/', views.speech_to_text, name='speech_to_text'),
    path('api/end-of-turn/', views.end_of_turn, name='end_of_turn'),
    # Une app PUBLIÉE, seule à son adresse (`common/services/published_apps`, 2026-12-30).
    path('app/<slug:slug>/', published_app, name='published_app'),
    path('accounts/', include(('wama.accounts.urls', 'accounts'), namespace='accounts')),
    path('common/', include(('wama.common.urls', 'common'), namespace='common')),
    path('anonymizer/', include(('wama.anonymizer.urls', 'anonymizer'), namespace='anonymizer')),
    path('describer/', include(('wama.describer.urls', 'describer'), namespace='describer')),
    path('enhancer/', include(('wama.enhancer.urls', 'enhancer'), namespace='enhancer')),
    path('filemanager/', include(('wama.filemanager.urls', 'filemanager'), namespace='filemanager')),
    path('imager/', include(('wama.imager.urls', 'imager'), namespace='imager')),
    path('synthesizer/', include(('wama.synthesizer.urls', 'synthesizer'), namespace='synthesizer')),
    path('transcriber/', include(('wama.transcriber.urls', 'transcriber'), namespace='transcriber')),
    path('avatarizer/', include(('wama.avatarizer.urls', 'avatarizer'), namespace='avatarizer')),
    path('model-manager/', include(('wama.model_manager.urls', 'model_manager'), namespace='model_manager')),
    path('media-library/', include(('wama.media_library.urls', 'media_library'), namespace='media_library')),
    path('composer/', include(('wama.composer.urls', 'composer'), namespace='composer')),
    path('reader/', include(('wama.reader.urls', 'reader'), namespace='reader')),
    path('converter/', include(('wama.converter.urls', 'converter'), namespace='converter')),
    path('studio/', include(('wama.studio.urls', 'studio'), namespace='studio')),
    # WAMA Lab - Experimental/Research applications
    path('lab/', include(('wama_lab.urls', 'wama_lab'), namespace='wama_lab')),
    path('data/', include(('wama_data.urls', 'wama_data'), namespace='wama_data')),
    path('favicon.ico', RedirectView.as_view(url=staticfiles_storage.url('images/favicon.ico')), name='favicon'),
    path('ping/', lambda request: HttpResponse("Django OK via Apache"), name='ping'),
    path('admin/', admin.site.urls),
    # path('celery-progress/', include('celery_progress.urls')),
]

# ── Bac à sable (route §10.3 marche S) : URLconfs des jumelles `<app>_NN` ───────────────
# Préfixe = label à UNDERSCORE (`/converter_01/`) : le 1er segment résout le gating
# directement (piège du tiret mesuré sur model-manager, audit P2 17/08).
try:
    from wama.common.sandbox import sandbox_urlpatterns
    urlpatterns += sandbox_urlpatterns()
except Exception:
    pass

# Médias et statiques servis QUEL QUE SOIT `DEBUG` (2026-11-08, reste n°2 de l'audit de sécurité) :
# `/media/` sous la règle de lecture (session, propriétaire, partage, administrateur), par
# MORCEAUX ; `/static/` tel quel. Ils n'étaient servis qu'en `DEBUG`, sans aucun contrôle —
# d'où `DEBUG = True` en dur. Détail : `common/utils/media_serving.py`.
from wama.common.utils.media_serving import serve_media, serve_static
urlpatterns += [
    re_path(r'^%s(?P<path>.+)$' % re.escape(settings.MEDIA_URL.lstrip('/')), serve_media,
            name='media'),
    re_path(r'^%s(?P<path>.+)$' % re.escape(settings.STATIC_URL.lstrip('/')), serve_static,
            name='static'),
]
