from django.urls import path

from . import views

app_name = 'wama_data'

urlpatterns = [
    path('window/', views.window, name='window'),
]
