import re

from django.urls import path, include, re_path
from django.conf import settings
from django.contrib import admin
from django.views.generic.base import RedirectView
from django.contrib.staticfiles.storage import staticfiles_storage
from django.http import HttpResponse
from . import views
from . import tool_api as tool_views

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
    # Export PDF (`views.PDF_PAGES`, `REPORTS`) : `pdf/` sous la page, lien relatif depuis la page.
    path('presentation/pdf/', views.page_pdf, {'page': 'presentation'}, name='presentation_pdf'),
    path('architecture/pdf/', views.page_pdf, {'page': 'architecture'}, name='architecture_pdf'),
    path('fiches/pdf/', views.page_pdf, {'page': 'fiches'}, name='fiches_pdf'),
    path('licensing/pdf/', views.page_pdf, {'page': 'licensing'}, name='licensing_pdf'),
    path('reports/<slug:slug>/pdf/', views.page_pdf, {'page': 'report'}, name='report_pdf'),
    # Les RÉGLAGES d'un export (`views.page_pdf_options`, 2026-11-19) : lus par la modale commune.
    path('presentation/pdf/options/', views.page_pdf_options, {'page': 'presentation'},
         name='presentation_pdf_options'),
    path('architecture/pdf/options/', views.page_pdf_options, {'page': 'architecture'},
         name='architecture_pdf_options'),
    path('fiches/pdf/options/', views.page_pdf_options, {'page': 'fiches'}, name='fiches_pdf_options'),
    path('licensing/pdf/options/', views.page_pdf_options, {'page': 'licensing'},
         name='licensing_pdf_options'),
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
    path('api/tts-kokoro/', views.kokoro_tts, name='kokoro_tts'),
    path('api/stt/', views.speech_to_text, name='speech_to_text'),
    path('api/end-of-turn/', views.end_of_turn, name='end_of_turn'),
    # WAMA Tool API (agentic AI assistant)
    path('api/tools/list-files/',        tool_views.list_user_files_view,       name='tool_list_files'),
    path('api/tools/anonymizer/add/',    tool_views.add_to_anonymizer_view,     name='tool_anon_add'),
    path('api/tools/anonymizer/start/',  tool_views.start_anonymizer_view,      name='tool_anon_start'),
    path('api/tools/anonymizer/status/', tool_views.get_anonymizer_status_view, name='tool_anon_status'),
    path('api/tools/sam3-examples/',     tool_views.sam3_examples_view,         name='tool_sam3_examples'),
    path('api/tools/reader/add/',        tool_views.add_to_reader_view,         name='tool_reader_add'),
    path('api/tools/reader/start/',      tool_views.start_reader_view,          name='tool_reader_start'),
    path('api/tools/reader/status/',     tool_views.get_reader_status_view,     name='tool_reader_status'),
    path('api/tools/converter/convert/', tool_views.add_to_converter_view,      name='tool_converter_convert'),
    path('api/tools/converter/status/',  tool_views.get_converter_status_view,  name='tool_converter_status'),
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
    path('favicon.ico', RedirectView.as_view(url=staticfiles_storage.url('images/favicon.ico'))),
    path('ping/', lambda request: HttpResponse("Django OK via Apache")),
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
