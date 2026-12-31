"""
WAMA Common - URL patterns

Shared URL patterns for common functionality across apps.
"""

from django.urls import path
from django.views.generic import RedirectView

from .utils import preview_utils
from .utils import detail_registry
from . import scene_views
from . import surface_views
from . import input_views
from . import version_views
from . import history_views
from . import binder_views
from . import protection_views
from . import take_views
from . import mcp_views
from . import oauth_views
from . import views
from . import panel_views
from . import published_views
from .vectors import views as vector_views
from . import url_converters  # noqa: F401 — enregistre `<item:…>` (un numéro OU un UUID)

app_name = 'common'

# `<item:pk>` : la clé d'un ÉLÉMENT d'app, un numéro ou un UUID (2026-10-31, `url_converters`) —
# les apps du monde Lab ont des clés UUID. Les objets propres au substrat (demandes, droits,
# notifications, planification) gardent `<int:…>`.
urlpatterns = [
    # Unified preview endpoint: /common/preview/<app_name>/<pk>/
    path('preview/<str:app_name>/<item:pk>/', preview_utils.unified_preview, name='unified_preview'),
    # Les PISTES de marques d'un élément, pour la zone temporelle sous son aperçu (2026-11-28) :
    # le jumeau de l'outil `get_item_marks`, adressé comme l'aperçu.
    path('marks/<str:app_name>/<item:pk>/', preview_utils.unified_marks, name='unified_marks'),
    # …et un GESTE de la card sur l'une d'elles (masquer, scinder, étiqueter ; défaire) — rangé dans
    # la ligne d'emploi de son port (2026-11-29), jumeau de l'outil `edit_item_marks`.
    path('api/marks/<str:app_name>/<item:pk>/edit/', preview_utils.unified_marks_edit,
         name='api_marks_edit'),
    # ACTIVER / DÉSACTIVER une card dans ce qui la compose (2026-12-01) — jumeau de l'outil
    # `set_card_active`, adressé comme l'aperçu.
    path('api/card/<str:app_name>/<item:pk>/active/', preview_utils.card_active,
         name='api_card_active'),
    # Les FICHIERS d'une card : les voir, les remplacer, en ajouter, en retirer (2026-12-31, `services/card_inputs`)
    # — jumeau des outils `get_item_files` et `change_item_files`.
    path('api/card/<str:app_name>/<item:pk>/inputs/', input_views.card_inputs, name='api_card_inputs'),
    path('api/batch/<str:surface>/<int:pk>/inputs/', input_views.lot_inputs, name='api_lot_inputs'),
    # Les VERSIONS d'une card (2026-12-03, `WAMA_COLLABORATION §7.0`) : garder son résultat, supprimer
    # une version ; on les regarde par l'aperçu et les infos (`?version=N`).
    path('api/card/<str:app_name>/<item:pk>/versions/', version_views.keep_card_version,
         name='api_card_version_keep'),
    path('api/card/<str:app_name>/<item:pk>/versions/compare/', version_views.compare_card_versions,
         name='api_card_versions_compare'),
    # Reprendre la version d'une autre personne (mode « Modification », `services/fork_review.py`, 2026-12-28).
    path('api/card/<str:app_name>/<item:pk>/versions/take/', version_views.take_card_version,
         name='api_card_version_take'),
    # Activer / désactiver les versions d'une card ; `?ids=` au pk 0 : celles d'une file qui les ont.
    path('api/card/<str:app_name>/<item:pk>/versions/switch/', version_views.switch_card_versions,
         name='api_card_versions_switch'),
    path('api/card/<str:app_name>/<item:pk>/versions/<int:number>/delete/',
         version_views.delete_card_version, name='api_card_version_delete'),
    path('api/card/<str:app_name>/<item:pk>/versions/<int:number>/restore/',
         version_views.restore_card_version, name='api_card_version_restore'),
    path('api/batch/<str:surface>/<int:pk>/versions/', version_views.keep_batch_versions,
         name='api_batch_versions_keep'),
    # L'HISTORIQUE d'une card (2026-12-09, `WAMA_COLLABORATION §7.0bis`) : ses gestes, défaire et
    # rétablir — sur toute la card ou sur une piste. Jumeau des outils `get_item_history` et
    # `undo_item_gestures`. Ce ne sont pas les versions.
    path('api/card/<str:app_name>/<item:pk>/history/', history_views.card_history,
         name='api_card_history'),
    # Les CLASSEURS (2026-12-24, `WAMA_COLLABORATION §4.9`) : leur page, l'état d'une file, les coches de
    # « Classer dans… », les gestes. Jumeaux des outils `list_my_binders`, `read_binder`,
    # `manage_my_binder`, `file_in_binder` et `launch_binder`.
    # Une PRISE en direct, écrite par paquets pendant qu'elle a lieu (2026-12-28, `services/live_takes.py`).
    path('api/takes/', take_views.takes, name='api_takes'),
    path('api/takes/<slug:take>/<int:rank>/', take_views.take_packet, name='api_take_packet'),
    path('api/takes/<slug:take>/finish/', take_views.take_finish, name='api_take_finish'),
    path('api/takes/computers/<int:pk>/stop/', take_views.sending_computer, {'gesture': 'stop'}, name='api_sending_computer_stop'),
    path('api/takes/computers/<int:pk>/forget/', take_views.sending_computer, {'gesture': 'forget'}, name='api_sending_computer_forget'),
    path('api/takes/<slug:take>/discard/', take_views.take_discard, name='api_take_discard'),
    path('binders/', binder_views.binders_page, name='binders'),
    path('binders/<int:pk>/', binder_views.binders_page, name='binder'),
    path('api/binders/', binder_views.state, name='api_binders'),
    # La PROTECTION d'un élément (`ROADMAP §16.4bis`) — jumelles de `read_item_protection` et `set_item_protection`.
    path('api/protection/read/', protection_views.read, name='api_protection_read'),
    path('api/protection/set/', protection_views.write, name='api_protection_set'),
    path('api/protection/ask/', protection_views.ask, name='api_protection_ask'),
    path('api/binders/kinds/', binder_views.kinds, name='api_binders_kinds'),
    path('api/binders/filed/', binder_views.filed, name='api_binders_filed'),
    path('api/binders/act/', binder_views.act, name='api_binders_act'),
    path('api/projects/members/', binder_views.project_members, name='api_project_members'),
    path('api/projects/update/', binder_views.project_update, name='api_project_update'),
    path('api/projects/transfer/', binder_views.project_transfer, name='api_project_transfer'),
    path('projects/', binder_views.projects_page, name='projects'),
    path('projects/<int:pk>/', binder_views.projects_page, name='project'),
    path('api/binders/<int:pk>/launch/', binder_views.launch, name='api_binder_launch'),
    # Unified detail (infos inspecteur) : /common/detail/<app_name>/<pk>/
    path('detail/<str:app_name>/<item:pk>/', detail_registry.unified_detail, name='unified_detail'),
    # SURFACES (2026-10-10) : page d'édition COMPOSÉE de briques, déclarée par l'app
    # (`common/surfaces.py`) — page, lecture des données, enregistrement du champ édité.
    path('surface/<str:app>/<str:key>/<item:pk>/', surface_views.surface_page, name='surface'),
    path('surface/<str:app>/<str:key>/<item:pk>/data/', surface_views.surface_data,
         name='surface_data'),
    path('surface/<str:app>/<str:key>/<item:pk>/save/', surface_views.surface_save,
         name='surface_save'),
    # L'export audio d'une partition, rendu par FluidSynth (2026-11-08) — lecture seule.
    path('surface/<str:app>/<str:key>/<item:pk>/audio/', surface_views.surface_score_audio,
         name='surface_score_audio'),
    # Les VERSIONS gardées du fichier édité (2026-10-13, `WAMA_COLLABORATION §7.2`).
    path('surface/<str:app>/<str:key>/<item:pk>/revisions/', surface_views.surface_revisions,
         name='surface_revisions'),
    path('surface/<str:app>/<str:key>/<item:pk>/revisions/<int:number>/',
         surface_views.surface_revision_value, name='surface_revision_value'),
    # QUI A ÉCRIT QUOI, accepter, remettre l'ancien (2026-12-31, `services/edit_authors`).
    path('surface/<str:app>/<str:key>/<item:pk>/authors/', surface_views.surface_authors,
         name='surface_authors'),
    # Les PROPOSITIONS faites sur le texte édité (2026-12-04, `services/text_proposals`).
    path('surface/<str:app>/<str:key>/<item:pk>/agreement/', surface_views.surface_agreement,
         name='surface_agreement'),
    # Une autre version du même texte, à côté de celui qu'on corrige (2026-12-29).
    path('surface/<str:app>/<str:key>/<item:pk>/compared/', surface_views.surface_compared,
         name='surface_compared'),
    path('surface/<str:app>/<str:key>/<item:pk>/proposals/', surface_views.surface_proposals,
         name='surface_proposals'),
    # La DISPOSITION de chacun (2026-10-21) : places des panneaux et état figé, par compte.
    path('surface/<str:app>/<str:key>/layout/', surface_views.surface_layout,
         name='surface_layout'),
    # La disposition du VOLET d'une page (2026-10-28) : ses sections en briques, par compte.
    path('panel/layout/<str:page>/', panel_views.panel_layout, name='panel_layout'),
    # La PALETTE des briques d'une page ou d'une surface (2026-12-05), lue du registre.
    path('bricks/palette/<str:page>/', panel_views.brick_palette, name='brick_palette'),
    path('panel/hint/', panel_views.page_hint_seen, name='page_hint'),
    path('bricks/keys/', panel_views.brick_keys, name='brick_keys'),
    # Les COUCHES de surcouche qu'un compte montre (2026-12-19, `utils/overlay_layers.py`).
    path('bricks/overlay/', panel_views.overlay_layers, name='overlay_layers'),
    path('bricks/opacity/', panel_views.brick_opacity, name='brick_opacity'),
    path('bricks/layouts/reset/', panel_views.brick_layouts_reset, name='brick_layouts_reset'),
    path('bricks/layouts/propose/', panel_views.page_layout_propose, name='page_layout_propose'),
    path('bricks/layouts/adopt/', panel_views.page_layout_adopt, name='page_layout_adopt'),

    # Enrichissement de prompt à la demande (✨) — générique {prompt, app, domain}, cf. WAMA_LLM.md §Skills
    path('api/enrich-prompt/', views.api_enrich_prompt, name='enrich_prompt'),
    path('api/write-lyrics/', views.api_write_lyrics, name='write_lyrics'),

    # System stats endpoints
    path('api/system-stats/', views.system_stats, name='system_stats'),
    path('api/system-stats/full/', views.system_stats_full, name='system_stats_full'),

    # Centralized console endpoint (role-based filtering)
    path('api/console/', views.console_content, name='console'),

    # Options de voix communes (optgroups) — consommé par WamaParams options_source='voices'
    path('api/voices/', views.api_voices, name='api_voices'),
    path('api/styles/', views.api_styles, name='api_styles'),
    # Ce qu'écrit un curseur (`Param.effect_source`) — la note sous lui (`WamaParams`).
    path('api/intent-effect/<str:source>/', views.api_intent_effect, name='intent_effect'),
    # Les tailles d'image du modèle choisi (`cap_from` de mode `sizes`) — le choix de taille.
    path('api/model-sizes/', views.api_model_sizes, name='api_model_sizes'),

    # App registry
    path('apps/', views.apps_catalog_view, name='apps_catalog'),
    # Actualisation UNIVERSELLE des catalogues : une route pour tous les registres.
    # La PAGE de supervision dérive du même `overview()` que l'API : ce que l'endpoint
    # annonçait servir existe enfin.
    # ⚠ Norme des pages registres (Fabien, 01/09) : chemins et noms en ANGLAIS pluriel,
    # alignés — `registres/` et `licences/` étaient les deux seuls chemins français sur 9.
    # L'ancien chemin REDIRIGE en permanent : aucun favori ni doc historique ne casse.
    # Les endpoints `api/registres/…` restent volontairement tels quels (internes, cohérents
    # entre eux, câblés dans wama-catalog-refresh.js — périmètre tranché : pages seules).
    path('registries/', views.registres_view, name='registries'),
    path('registres/', RedirectView.as_view(pattern_name='common:registries', permanent=True)),
    path('api/registres/', views.registres_etat, name='registres_etat'),
    path('api/registres/<str:cle>/refresh/', views.registre_refresh, name='registre_refresh'),
    path('api/registres/tache/<str:task_id>/', views.registre_tache, name='registre_tache'),
    # ⚠ Conservée comme ALIAS : des pages et des scripts l'appellent. Équivaut désormais à
    # `registre_refresh('apps')` — ne PAS en créer d'autres de ce genre.
    path('api/conformity/refresh/', views.conformity_refresh, name='conformity_refresh'),

    # Licences : vue TRANSVERSALE (modèles + librairies + médias + traversée par app).
    # Domiciliée dans `common` et non `model_manager` : elle recoupe quatre registres,
    # aucun ne la contient.
    # Formats médias : la contrepartie des registres de formats du monde Data (2026-09-17).
    # Chemin ANGLAIS pluriel, comme la norme posée plus haut pour les pages de registres.
    path('media-formats/', views.media_formats_view, name='media_formats_catalog'),
    path('input-ports/', views.input_ports_view, name='input_ports_catalog'),
    path('languages/', views.languages_view, name='languages_catalog'),
    path('datasets/', views.datasets_view, name='datasets_catalog'),
    path('datasets/manage/', views.datasets_manage, name='datasets_manage'),
    path('ui-bricks/', views.ui_bricks_view, name='ui_bricks_catalog'),
    # Une vue pour les registres sans geste ni vignette (`services/registry_pages.PAGES`).
    path('devices/', views.registry_entries_view, {'key': 'devices'}, name='devices_catalog'),
    path('measures/', views.registry_entries_view, {'key': 'measures'}, name='measures_catalog'),
    path('pipeline-nodes/', views.registry_entries_view, {'key': 'pipeline_nodes'}, name='pipeline_nodes_catalog'),
    path('tools/', views.registry_entries_view, {'key': 'tools'}, name='tools_catalog'),
    path('tracks/', views.registry_entries_view, {'key': 'tracks'}, name='tracks_catalog'),

    path('licenses/', views.licenses_catalog_view, name='licenses_catalog'),
    path('licences/', RedirectView.as_view(pattern_name='common:licenses_catalog', permanent=True)),

    # Scènes de PROXIMITÉ (constellations 3D, 2026-10-21) : une page et une route de données pour
    # toute scène déclarée (`common/scenes.py`) — licences, modèles… (WAMA_SCENES_3D.md).
    # Le modèle des gestes, servi au navigateur qui pilote une scène à la main (`hand_gestures.py`).
    path('scenes/hands/model/', scene_views.hand_model_view, name='hand_model'),
    path('scenes/<slug:key>/', scene_views.scene_page, name='scene'),
    path('scenes/<slug:key>/data/', scene_views.scene_data_view, name='scene_data'),

    # ABONNEMENT aux éléments de catalogue — la couche PRÉFÉRENCE (PROFILES_PERMISSIONS §8).
    # UNE route pour toutes les natures (`kind` dans le corps) : c'est ce qui fera hériter les
    # autres catalogues sans nouvel endpoint. Elle ne peut RIEN ouvrir — un droit passe par
    # une modération, pas par ce bouton.
    path('api/abonnement/', views.api_subscription, name='api_subscription'),
    # PARTAGE (PROFILES_PERMISSIONS §7) — GET : portées offrables + état, POST : applique.
    # La clé est la SURFACE de `PreviewRegistry` (l'enhancer en a deux), lue par le front sur
    # `data-preview-url` de la card. `nature` ∈ {element, lot} : le LOT est une cible de plein
    # droit — « le batch est l'unité de partage » (imager/views.py:231) — et le partager DESCEND
    # à ses éléments, sinon le destinataire verrait un lot vide.
    # UNE route pour les 12 files × 2 natures.
    path('api/partage/<str:surface>/<str:nature>/<int:pk>/', views.api_partage,
         name='api_partage'),
    # FICHIERS LIBÉRÉS (2026-09-30, décision de Fabien) : retirer une card ne supprime plus son
    # fichier — la page suivante l'ANNONCE (une fois) et offre de le supprimer, geste explicite.
    path('api/released-files/', views.api_released_files, name='api_released_files'),
    path('api/released-files/delete/', views.api_released_files_delete,
         name='api_released_files_delete'),
    # …et (2026-10-01) la confirmation de suppression le DEMANDE d'avance : aperçu de ce que le
    # retrait libérerait, puis « supprimer aussi » ou « garder » sur ces chemins.
    path('api/released-files/preview/', views.api_released_files_preview,
         name='api_released_files_preview'),
    # …et, pour une suppression de FICHIER (gestionnaire, médiathèque), les documents du RAG qui en
    # viennent (2026-12-25, `WAMA_MEMORY §7ter`).
    path('api/rag/from-files/', views.api_rag_from_files, name='api_rag_from_files'),
    path('api/released-files/keep/', views.api_released_files_keep,
         name='api_released_files_keep'),
    # …et la LISTE complète, où l'utilisateur les gère (onglet « Inutilisés » de la médiathèque).
    path('api/released-files/all/', views.api_released_files_all,
         name='api_released_files_all'),
    # « Garder » quand la rétention est finie : une durée complète de plus (2026-10-01).
    path('api/released-files/renew/', views.api_released_files_renew,
         name='api_released_files_renew'),
    # « Transférer à… » (2026-10-01) : une card change de propriétaire, ses fichiers la suivent.
    path('api/transfer/', views.api_transfer, name='api_transfer'),
    # RANGEMENT d'une entrée reçue dans SA file (2026-10-02, `WAMA_COLLABORATION §3bis.2`).
    path('api/reception/', views.api_reception, name='api_reception'),
    path('api/reception/show-all/', views.api_reception_show_all, name='api_reception_show_all'),
    path('api/reception/hidden/', views.api_reception_hidden, name='api_reception_hidden'),
    # Relancer une card EN COURS, après confirmation : l'accord que consomme son lancement.
    path('api/replace-grant/', views.api_replace_grant, name='api_replace_grant'),
    # DEMANDES d'accès sur une card reçue (2026-10-03, `ObjectGrant`) — et la page où l'on répond.
    path('api/access/', views.api_access, name='api_access'),
    path('api/lineage/', views.api_lineage, name='api_lineage'),
    path('api/access/request/', views.api_access_request, name='api_access_request'),
    # « Créer ma version » d'une card reçue en « Modification » (`services/forks.py`, 2026-12-28).
    path('api/own-version/', views.api_own_version, name='api_own_version'),
    path('requests/<int:pk>/', views.access_request_page, name='access_request'),
    path('requests/<int:pk>/answer/', views.api_access_request_answer, name='access_request_answer'),
    # VERROU DOUX d'une card en collaboration (E4, 2026-10-03).
    path('api/edit-lock/', views.api_edit_lock, name='api_edit_lock'),
    path('api/people/', views.api_people, name='api_people'),
    # La page « Partages » (§5.3) et le retrait d'un droit (E5), 2026-10-03.
    path('shares/', views.shares_page, name='shares'),
    # « Retirer le partage » d'un élément de CATALOGUE (skill, thème de charte… — §29).
    path('shares/catalogue/unshare/', views.api_catalogue_unshare, name='api_catalogue_unshare'),
    # « Demander la promotion » d'un élément d'auteur — toutes familles (§29 6a). La demande se
    # tranche sur sa page, `requests/<pk>/`, celle des demandes d'accès.
    path('api/promotion/request/', views.api_promotion_request, name='api_promotion_request'),
    path('api/grants/<int:pk>/revoke/', views.api_grant_revoke, name='api_grant_revoke'),
    # Les NOUVELLES notifications, pour la cloche et la fenêtre en bas à droite (2026-10-03).
    path('api/notifications/recent/', views.api_notifications_recent,
         name='api_notifications_recent'),
    # Le PANNEAU de la cloche (2026-10-13) : la liste, puis lu / non lu / supprimer, tout lire.
    path('api/notifications/', views.api_notifications_list, name='api_notifications_list'),
    path('api/notifications/read-all/', views.api_notifications_read_all,
         name='api_notifications_read_all'),
    path('api/notifications/<int:pk>/<str:action>/', views.api_notification_act,
         name='api_notification_act'),
    # ENVOYER VERS — résolveur en LECTURE SEULE : sorties de l'élément + apps éligibles +
    # l'endpoint qui reçoit. L'envoi lui-même passe par `filemanager:api_import`, celui qui
    # sert déjà « Envoyer vers… » — on ne duplique pas ses gardes.
    path('api/envoyer-vers/chemins/', views.api_envoyer_vers_chemins,
         name='api_envoyer_vers_chemins'),
    path('api/envoyer-vers/<str:surface>/<item:pk>/', views.api_envoyer_vers,
         name='api_envoyer_vers'),
    # …et pour un LOT (card mère) : les sorties de tous ses éléments, même envoi (2026-10-14).
    path('api/envoyer-vers/<str:surface>/lot/<int:pk>/', views.api_send_batch_to,
         name='api_send_batch_to'),
    # …et le RENDU d'une card ou d'un lot LATE-BINDING dans les formats choisis (2026-11-03) :
    # le fichier n'existe qu'une fois rendu ; l'envoi passe ensuite par le même import.
    path('api/envoyer-vers/<str:surface>/<item:pk>/rendu/', views.api_send_rendered,
         name='api_send_rendered'),
    path('api/envoyer-vers/<str:surface>/lot/<int:pk>/rendu/', views.api_send_rendered,
         {'nature': 'lot'}, name='api_send_batch_rendered'),
    # NOM d'un lot (card mère, 2026-10-19) : le donner, l'effacer — même adressage, une route pour
    # toutes les surfaces (`common/services/batch_identity.py`).
    path('api/batch/<str:surface>/<int:pk>/label/', views.api_batch_label, name='api_batch_label'),
    # Les valeurs PROPRES des filles (tirées de leur fichier, réglées à la main) — 2026-11-05.
    path('api/batch/<str:surface>/<int:pk>/own-settings/', views.api_batch_own_settings,
         name='api_batch_own_settings'),
    # L'ordre d'un lot qui tourne : ce que l'ordonnanceur en dit, et la bascule de son mode
    # (`ROUTE §10.6` 4.5, marche 6).
    path('api/batch/<str:surface>/<int:pk>/order/', views.api_batch_order, name='api_batch_order'),
    # Un process de la card d'ORIGINE lancé depuis une SÉLECTION de ses cards dérivées (2026-11-16,
    # la refusion des pistes choisies) : une route pour toutes les surfaces.
    path('api/selection/<str:surface>/<str:process>/', views.api_process_on_selection,
         name='api_process_on_selection'),
    # UNE ÉTAPE lancée sur toutes les cards d'un LOT (2026-11-18, décision de Fabien) : le ▶ de
    # l'étape de chaque fille, depuis la bande de la card mère.
    path('api/batch/<str:surface>/<int:pk>/process/<str:process>/', views.api_process_on_batch,
         name='api_process_on_batch'),
    # Les RÉGLAGES DANS LE TEMPS d'une card (2026-12-06, `ROUTE §10.7.15` ①) : lire et poser les
    # images clés d'un réglage — une route pour toutes les surfaces, les réglages permis DÉCLARÉS.
    path('api/setting-tracks/<str:surface>/<item:pk>/', views.api_setting_tracks,
         name='api_setting_tracks'),
    # LE moteur de recherche (2026-12-29) : la traduction du mot tapé, pour toute liste ; et ce que les deux
    # menus de l'en-tête cherchent, les pages que ce compte peut ouvrir.
    path('api/search-terms/', vector_views.api_search_terms, name='api_search_terms'),
    path('api/pages/', views.api_pages, name='api_pages'),
    # RECHERCHE DE LA FILE PAR CONTENU (2026-10-19, `WAMA_MEMORY §7sexies`) : les cards d'une file,
    # celles dont une image répond à la requête — la barre de file commune l'appelle.
    path('api/queue/content-search/', vector_views.api_queue_content_search,
         name='api_queue_content_search'),
    # RÉSULTAT DE RÉFÉRENCE (port `reference_result`) — même forme que le partage : un élément
    # ou un lot, une route pour toutes les surfaces qui DÉCLARENT leur évaluation.
    path('api/result-reference/<str:surface>/<str:nature>/<item:pk>/',
         views.api_result_reference, name='api_result_reference'),
    # RÉSULTAT EXISTANT (port `work_result`) — un élément seulement.
    path('api/result-import/<str:surface>/<item:pk>/', views.api_result_import,
         name='api_result_import'),
    # L'INVERSE : de quel élément un fichier de l'arbre est-il la SORTIE ? Rend les coordonnées
    # `(surface, pk)` — celles qu'une card porte — pour que l'arbre offre les MÊMES gestes
    # d'élément que le menu « … » (partager, médiathèque, RAG), par les MÊMES endpoints (2026-09-18).
    path('api/element-pour-chemin/', views.api_item_for_path, name='api_item_for_path'),
    # Propriétés d'un fichier DÉSIGNÉ (durée…) : un réglage de card qui en dérive (`default_from`).
    path('api/media-probe/', views.api_media_probe, name='api_media_probe'),

    # Skills de prompt : la PAGE du registre `skills`, qui existait sans elle (seul registre
    # de la carte sans `url_name`). Elle DÉRIVE des fichiers + PROMPT_TARGETS + DOMAINES, et
    # dit surtout QUI consomme quoi — un skill que rien ne résout est un fichier inerte.
    path('skills/', views.skills_catalog_view, name='skills_catalog'),
    # Les skills d'un COMPTE : créer, modifier, partager, copier, retirer, promouvoir (§29).
    path('skills/manage/', views.skills_manage, name='skills_manage'),
    # Les agencements de page (2026-12-06, `WAMA_VOLETS §3-ter`) : ceux de ses pages, ceux qu'on
    # lui partage, ceux validés — et les gestes d'auteur de toute famille qui les déclare (§29).
    path('page-layouts/', views.page_layouts_view, name='page_layouts_catalog'),
    # Les THÈMES (registre `themes`, 2026-12-07 — écart 3 de `WAMA_COLLABORATION §4.8`).
    path('themes/', views.themes_catalog_view, name='themes_catalog'),
    # Les apps PUBLIÉES (registre `published_apps`, 2026-12-30) ; leur adresse est à la racine (`/app/<adresse>/`).
    path('published/', published_views.published_apps_catalog, name='published_apps_catalog'),
    path('api/published/manage/', published_views.published_manage, name='published_manage'),
    path('api/published/<slug:slug>/layout/<str:page>/', published_views.published_layout, name='published_layout'),
    # Les DISCUSSIONS avec l'assistant (registre `discussions`, 2026-12-23) : la page, leurs gestes
    # propres (renommer, reprendre) et la lecture d'une discussion — la sienne ou une partagée.
    path('discussions/', views.discussions_catalog_view, name='discussions_catalog'),
    path('discussions/manage/', views.discussions_manage, name='discussions_manage'),
    path('discussions/<int:pk>/', views.discussion_read_view, name='discussion_read'),
    # La discussion ENTIÈRE en fichier (2026-12-25) : `?format=` md, txt, pdf, docx.
    path('discussions/<int:pk>/export/', views.discussion_export_view, name='discussion_export'),
    path('registries/<slug:registry>/gestures/', views.registry_gestures,
         name='registry_gestures'),
    # Prononciations (2026-10-27) : comment la voix dit un terme — le fichier système et les
    # lignes d'un compte, mêmes gestes que les skills (§29).
    path('pronunciations/', views.pronunciations_catalog_view, name='pronunciations_catalog'),
    path('pronunciations/manage/', views.pronunciations_manage, name='pronunciations_manage'),
    path('backends/', views.backends_catalog_view, name='backends_catalog'),
    # Documentation (15ᵉ registre, 2026-09-11) : la doc de construction en LECTURE SEULE. Le
    # lecteur prend une CLÉ déclarée dans `docs_catalog.py`, jamais un chemin — il n'existe
    # aucune URL par laquelle demander un fichier non déclaré.
    path('docs/', views.docs_catalog_view, name='docs_catalog'),
    path('docs/<slug:key>/', views.doc_read_view, name='doc_read'),
    # Onglet « À propos » d'une app : ses modèles et leurs publications (2026-10-10), chargés à
    # l'ouverture de l'onglet. ⚠ Le gabarit commun cite cette adresse en LITTÉRAL, jamais par
    # `{% url %}` : il est relu à chaud par la prod, la route ne l'est qu'au rechargement.
    path('about/models/<slug:app_id>/', views.app_about_models, name='app_about_models'),
    path('about/<slug:app_id>/', views.app_about, name='app_about'),
    path('help/<slug:app_id>/', views.app_help, name='app_help'),

    # Sources externes : la PAGE du registre `sources_externes` (8ᵉ registre, 2026-09-01).
    # La déclaration dérive du code ; la sonde (clé, joignabilité) est le rapport écrit par
    # le bouton hérité — en Celery, jamais dans le rendu.
    path('sources/', views.external_sources_view, name='sources_catalog'),
    # Le retour d'un fournisseur OAuth, UNE adresse pour tous les usages (2026-12-24).
    path('oauth/callback/', oauth_views.oauth_callback, name='oauth_callback'),
    # La même page, filtrée sur les programmes pilotés par MCP (son entrée de menu), et les gestes d'un
    # administrateur sur un serveur (2026-12-24).
    path('sources/mcp/', views.external_sources_view, {'kind': 'mcp'}, name='mcp_servers'),
    path('sources/mcp/add/', mcp_views.mcp_server_add, name='mcp_server_add'),
    path('sources/<slug:key>/mcp-tools/', mcp_views.mcp_server_tools, name='mcp_server_tools'),
    path('sources/<slug:key>/mcp-remove/', mcp_views.mcp_server_remove, name='mcp_server_remove'),
    # Clé de l'INSTANCE d'une source, posée par un admin depuis la page (2026-10-07).
    path('sources/<slug:key>/instance-key/', views.external_source_instance_key,
         name='sources_instance_key'),
    path('sources/<slug:key>/instance-address/', views.external_source_instance_address,
         name='sources_instance_address'),

    # Journal transversal de l'utilisateur (WAMA_MEMORY.md §9bis) — dérive de detail_registry,
    # aucune ligne dans les apps.
    path('journal/', views.journal_view, name='journal'),
    # Calendrier (WAMA_MEMORY.md §9bis.1) — la même activité que le journal, sur l'axe du temps,
    # plus la maintenance planifiée de l'instance (fenêtres réservées des tests nocturnes).
    path('calendar/', views.calendar_view, name='calendar'),
    path('calendar/events/', views.calendar_events, name='calendar_events'),
    path('calendar/export.ics', views.calendar_ics, name='calendar_ics'),
    path('calendar/feed/', views.calendar_feed, name='calendar_feed'),
    path('calendar/feed/<str:token>.ics', views.calendar_feed_ics, name='calendar_feed_ics'),
    # Actions PROGRAMMÉES (étape 3, ROUTE §10.6 point 13) — menu « Programmer… » des cards.
    path('schedule/', views.schedule_create, name='schedule_create'),
    path('schedule/active/', views.schedule_active, name='schedule_active'),
    path('schedule/<int:pk>/', views.schedule_update, name='schedule_update'),
    path('schedule/<int:pk>/cancel/', views.schedule_cancel, name='schedule_cancel'),

    # Notifications DANS WAMA (WAMA_COLLABORATION.md §2.3, §5.3) — badge de l'en-tête.
    path('notifications/', views.notifications_view, name='notifications'),
    path('notifications/read/', views.notifications_mark_read, name='notifications_mark_read'),
    path('notifications/<int:pk>/open/', views.notification_open, name='notification_open'),

    # RAG — SURFACES du geste (jalon 14, WAMA_MEMORY.md §7ter). `rag_ajouter` est la SEULE
    # porte d'écriture offerte à l'UI : il n'existe pas de route de balayage, par décision.
    path('rag/', views.rag_view, name='rag'),
    # SOUVENIRS — la jumelle du RAG (2026-09-09). Le fragment avait sa page, le souvenir non :
    # son seul accès était `memory_recall` (assistant, langage naturel). Voisine du journal et
    # du RAG dans le menu, comme eux : ce que j'ai FAIT · ce que j'ai CONFIÉ · ce qu'on RETIENT.
    path('memories/', views.memories_view, name='memories'),
    # Le geste de VALIDATION (WAMA_MEMORY §6). Il n'existait nulle part avant le 2026-09-09 :
    # la règle était écrite, la file se remplissait, et rien ne permettait de la vider.
    path('api/memories/approve/', views.memories_approve, name='memories_approve'),
    # …et son contraire (2026-12-01, E2) : une proposition dont on ne veut pas s'INVALIDE
    # (`store.forget`), elle ne reste pas « À valider » pour toujours.
    path('api/memories/reject/', views.memories_reject, name='memories_reject'),
    path('api/rag/ajouter/', views.rag_ajouter, name='rag_ajouter'),
    path('api/rag/retirer/', views.rag_retirer, name='rag_retirer'),
    # « Depuis mon RAG » (2026-12-02) : les documents à choisir comme contexte d'une card, et le
    # texte de l'un d'eux (`?pk=`), que la card range dans son port de contexte.
    path('api/rag/documents/', views.rag_documents, name='rag_documents'),
    path('api/document-text/', views.document_text, name='document_text'),
    # Le NIVEAU d'un document déjà au RAG (2026-11-26) : privé ↔ labo, sans relire ni réindexer.
    path('api/rag/niveau/', views.rag_level, name='rag_level'),
    path('rag/reindex/', views.rag_reindex, name='rag_reindex'),
    path('api/rag/preference/', views.rag_preference, name='rag_preference'),

    # Schéma domaines→modes d'une app (clé de voûte UX, consommé par WamaModes JS)
    path('api/app-modes/<str:app>/', views.api_app_modes, name='api_app_modes'),
    path('api/page-domain/', views.api_page_domain, name='api_page_domain'),
    # La page « Exploitation » (2026-11-14) : processus à relancer, opérations déclarées, rapports.
    path('operations/', views.operations_page, name='operations'),
    path('api/supervision/decide/', views.api_supervision_decide, name='api_supervision_decide'),
    # Ce qu'une sortie de rôle ferait, et son code : le lien « Inspecter » de sa ligne (2026-12-03).
    path('supervision/role-output/<str:name>/', views.role_output_view, name='role_output'),
    path('api/sandbox/create/', views.api_sandbox_create, name='api_sandbox_create'),
    path('api/operations/run/', views.api_operations_run, name='api_operations_run'),
    path('api/operations/jobs/', views.api_operations_jobs, name='api_operations_jobs'),
    path('modes-demo/', views.modes_demo, name='modes_demo'),

]
