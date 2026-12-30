from django.urls import path

from . import views

app_name = 'wama_data'

urlpatterns = [
    path('window/', views.window, name='window'),
    path('formats/', views.formats, name='formats_catalog'),
    path('lsl/', views.lsl, name='lsl'),
    path('relay/<slug:software>/', views.relay_kit, name='relay_kit'),
]
