from django.urls import path, re_path, reverse_lazy
from django.views.generic.base import RedirectView

from . import views

app_name = 'accounts'

urlpatterns = [
    re_path(r'^logout/$', views.logout_view, name='logout'),
    re_path(r'^signup/$', views.signup_view, name='signup'),
    re_path(r'signin/$', views.login_view, name='login'),
    re_path(r'login/$', views.login_view, name='login'),
    path('users/<int:pk>/', views.UserPage.as_view(), name='user-page'),
    path('users/add/', RedirectView.as_view(url=reverse_lazy('accounts:signup')), name='insert'),
    path('user/edit', views.UserEdit.as_view(), name='user-edit'),

    # Profile
    path('profile/', views.profile_view, name='profile'),
    path('profile/language/', views.language_update, name='profile-language'),
    path('profile/units/', views.units_update, name='profile-units'),
    path('profile/theme/', views.theme_update, name='profile-theme'),
    # Thème tiré d'une CHARTE graphique (`ROADMAP §28` étape 7 voie 2) : lire, valider, gérer.
    path('profile/theme/charter/read/', views.theme_charter_read, name='profile-theme-charter-read'),
    path('profile/theme/charter/save/', views.theme_charter_save, name='profile-theme-charter-save'),
    path('profile/notifications/', views.notifications_update, name='profile-notifications'),
    path('profile/retention/', views.retention_update, name='profile-retention'),
    path('profile/layout/', views.layout_update, name='profile-layout'),
    path('profile/inspector-autoplay/', views.inspector_autoplay_update, name='profile-inspector-autoplay'),
    path('profile/cloud-policy/', views.cloud_policy_update, name='profile-cloud-policy'),
    # Moteur de recherche web de l'assistant (2026-09-26) — préférence sur le défaut d'instance.
    path('profile/search-engine/', views.search_engine_update, name='profile-search-engine'),
    # « Mes connexions » (2026-12-24) : clés, dossiers distants, canaux — une card par service.
    path('connections/', views.connections_view, name='connections'),
    # Clés d'API personnelles, toutes familles, chiffrées — ROADMAP §8d Phase 3, 4a.
    path('profile/api-keys/<slug:slug>/', views.api_key_save, name='profile-api-key-save'),
    path('manage/app-access/', views.app_access_matrix, name='app-access-matrix'),
    path('manage/limits/', views.usage_limits, name='usage-limits'),
    path('manage/limits/set/', views.usage_limit_set, name='usage-limit-set'),
    # L'accès aux apps du bac à sable (2026-11-02) : demande, page, réponse, accord, retrait.
    path('app-access/request/', views.app_access_request, name='app-access-request'),
    path('app-access/grant/', views.app_access_grant, name='app-access-grant'),
    path('app-access/<int:pk>/', views.app_access_request_page, name='app-access-page'),
    path('app-access/<int:pk>/answer/', views.app_access_answer, name='app-access-answer'),
    path('app-access/<int:pk>/revoke/', views.app_access_revoke, name='app-access-revoke'),
    path('manage/app-access/toggle/', views.app_access_toggle, name='app-access-toggle'),
    # Un rôle métier se DEMANDE (2026-11-25) : la page et la réponse sont celles d'`app-access`.
    path('role-request/', views.role_request, name='role-request'),
    # Mes données d'annuaire (2026-11-25) : les lire, choisir lesquelles WAMA garde.
    path('profile/directory-data/', views.directory_data, name='directory-consent'),
    path('profile/welcome/', views.welcome_done, name='welcome-done'),
    path('profile/token/regenerate/', views.token_regenerate, name='token-regenerate'),
    # Passerelle de canaux (ROADMAP §19) — l'écran qui SCELLE l'appariement : c'est cette
    # session authentifiée qui apporte la preuve d'identité, pas le canal.
    path('profile/channel/link/', views.channel_link_confirm, name='channel-link'),
    path('profile/channel/unlink/', views.channel_unlink, name='channel-unlink'),
    path('profile/password/', views.change_password, name='change-password'),

    # User Management (Admin only)
    path('users/', views.user_management, name='user-management'),
    path('users/constellation/', views.user_constellation, name='user-constellation'),
    path('users/constellation/data/', views.user_constellation_data, name='user-constellation-data'),
    path('users/new/', views.user_add, name='user-add'),
    # Sélection de comptes et annuaire (2026-11-25) : activer en lot, lire une unité, pré-inscrire.
    path('users/activate/', views.users_activate, name='users-activate'),
    # La fiche d'un compte, pour le volet droit de la page (2026-11-26).
    path('users/<int:user_id>/details/', views.user_details, name='user-details'),
    path('users/directory/', views.directory_lookup, name='directory-lookup'),
    path('users/directory/preregister/', views.directory_preregister, name='directory-preregister'),
    # Ce que contient un compte, puis sa suppression avec des choix (`closure`, 2026-12-29).
    path('users/<int:user_id>/contents/', views.user_contents, name='user-contents'),
    path('users/<int:user_id>/delete/', views.user_delete, name='user-delete'),
    # Ce que laisse un compte supprimé, à garder ou rejeter (`closure_review`, 2026-12-30).
    path('users/<int:user_id>/review/', views.account_review, name='account-review'),
    path('users/<int:user_id>/review/decide/', views.account_review_decide, name='account-review-decide'),
    path('users/<int:user_id>/role/', views.user_update_role, name='user-update-role'),
    path('users/<int:user_id>/edit/', views.user_edit, name='user-update-identity'),
    path('users/<int:user_id>/metier-role/', views.user_toggle_metier_role, name='user-toggle-metier-role'),
    path('users/<int:user_id>/toggle-active/', views.user_toggle_active, name='user-toggle-active'),
]
