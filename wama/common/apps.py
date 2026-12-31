from django.apps import AppConfig


class CommonConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'wama.common'

    def ready(self):
        # GARDE-FOU DES MÉDIAS, posé AVANT tout le reste : aucun `shutil.rmtree` de ce processus
        # n'efface plus `media/` en bloc (perte totale du 2026-10-27, `utils/media_guard.py`), et
        # aucun test de Django n'y démarre sur les vrais médias ni la vraie base (hors du lanceur).
        # Pas de `try` : une garde qui ne se pose pas doit se voir au démarrage.
        from django.conf import settings
        from wama.common.utils.media_guard import install as install_media_guard
        install_media_guard(settings.MEDIA_ROOT, settings.DATABASES['default'].get('NAME', ''))

        # LE CODE SERVI (2026-12-10, `ROUTE §10.8`) : ce processus note qu'il a chargé le code du
        # dépôt maintenant — la supervision dit ensuite qui sert un code plus ancien que le dépôt (le
        # serveur de développement rejouait un plan corrigé depuis, VibeVoice-ASR-HF, 2026-12-09).
        # Pas pour une suite de tests : elle ne sert rien.
        try:
            from wama.common.services.runtime_side import running_tests
            if not running_tests():
                from wama.common.services.process_supervision import note_started
                note_started()
        except Exception:  # noqa: BLE001 — une note qui ne s'écrit pas n'arrête pas le démarrage
            import logging
            logging.getLogger(__name__).debug('[supervision] démarrage non noté', exc_info=True)

        # Un projet supprimé emporte son manifeste, un membre retiré en sort (`services/projects.py`).
        from wama.common.services.projects import connect_signals
        connect_signals()
        # Un document du RAG qui part emporte ses liens de filiation (`services/lineage.py`).
        from wama.common.services.lineage import connect_signals as connect_lineage_signals
        connect_lineage_signals()
        # Un élément protégé qui disparaît laisse sa protection à ce qu'il contenait (`services/protection.py`).
        from wama.common.services.protection import connect_signals as connect_protection_signals
        connect_protection_signals()

        # INVENTAIRE DES MOTEURS, dérivé des déclarations `ENGINE` des backends (2026-09-04).
        # ⚠ Pourquoi c'est nécessaire, mesuré : `known_engines()` n'agrégeait que les 2
        # inventaires enregistrés à la main (composer, synthesizer) alors que 18 moteurs sont
        # déclarés. Un modèle exigeant `pyannote` était donc jugé « moteur sans backend
        # installé » — verdict FAUX, masqué aujourd'hui par `backend_ref`. Brancher l'inventaire
        # dérivé est donc le PRÉALABLE au retrait de `backend_ref` (ROADMAP §5b).
        # Enregistrement PARESSEUX : le balayage (statique, ~0,15 s) n'a lieu qu'au premier
        # appel, et il ne consulte JAMAIS `known_engines()` — un producteur ne lit pas le
        # registre qu'il alimente (cycle mesuré à 47 s le 03/09).
        try:
            from wama.common.backends.manager import register_engine_inventory
            from wama.common.services.backend_inventory import declared_engines
            register_engine_inventory(declared_engines)
            # Le DÉMON Ollama est un moteur au même titre qu'une librairie : 29 modèles le
            # nomment, et son mode de panne le plus courant (démon éteint) est mesurable.
            # Il ne peut pas venir de `declared_engines`, qui dérive des classes de backend —
            # Ollama n'en a pas, et n'en aura pas : ce n'est pas du code Python qu'on charge.
            from wama.common.utils.ollama_host import ollama_engine_inventory
            register_engine_inventory(ollama_engine_inventory)
            # Fournisseurs LLM DISTANTS (Albert…) : leurs modèles nomment leur moteur comme les
            # autres ; sans cet inventaire, ils seraient jugés « moteur sans backend installé ».
            from wama.common.external_sources import llm_engine_inventory
            register_engine_inventory(llm_engine_inventory)
        except Exception:
            pass

        # Journal APPLICATIF global `logs/wama.log` — comble le trou mesuré le 2026-08-18 :
        # `settings.LOGGING` n'existe que dans la branche LDAP (django_auth_ldap→console),
        # donc les loggers `wama.*` n'avaient AUCUN handler et le `logger.exception` de
        # l'install de modèle partait dans le vide (seul le toast navigateur portait l'erreur).
        # `propagate=True` — à l'INVERSE de model-sync.log : couper la propagation priverait
        # les `celery-*.log` des traces de tâches (c'est celery-gpu.log qui a permis
        # d'identifier la tâche imager responsable des kernel panics du 29/07).
        # Les loggers déjà cloisonnés (model-sync, console_utils) gardent leur quarantaine :
        # leur `propagate=False` est posé sur un logger PLUS PROFOND que 'wama'.
        try:
            from wama.common.utils.log_rotation import attach_dedicated_log
            attach_dedicated_log(
                'wama', 'wama.log', propagate=True,
                fmt='%(asctime)s [%(levelname)s] [%(name)s] %(message)s')
        except Exception:
            import logging
            logging.getLogger(__name__).debug('Journal wama.log non attaché', exc_info=True)

        # `logs/django-errors.log` — MÊME trou que ci-dessus, un cran plus haut : c'est
        # Django lui-même (`django.request`) qui n'avait aucun handler. Mesuré le
        # 2026-08-24 : 11 réponses 500 en 36 h, aucune trace nulle part. La chaîne était
        # `django.request` (0 handler) → `django` → StreamHandler(stderr), que le
        # `daemon = True` de gunicorn envoyait dans /dev/null (corrigé en parallèle par
        # `capture_output`). L'AdminEmailHandler, lui, est filtré par RequireDebugFalse
        # et `ADMINS` est vide : les deux sorties par défaut étaient donc mortes.
        # `propagate=False` — À L'INVERSE de 'wama' juste au-dessus : avec capture_output
        # la propagation dupliquerait chaque traceback dans gunicorn-error.log. Ici on
        # veut UN endroit. `level=ERROR` : les 4xx que `django.request` émet en WARNING
        # n'ont pas de traceback et sont déjà lisibles dans les access logs.
        try:
            import logging as _logging
            from wama.common.utils.log_rotation import attach_dedicated_log
            attach_dedicated_log(
                'django.request', 'django-errors.log',
                level=_logging.ERROR, propagate=False,
                fmt='%(asctime)s [%(levelname)s] [%(name)s] %(message)s')
        except Exception:
            import logging
            logging.getLogger(__name__).debug(
                'Journal django-errors.log non attaché', exc_info=True)

        # Scénarios nocturnes `consistency` (AVANT le guard RUN_MAIN, comme l'enhancer :
        # ils doivent exister aussi pour les management commands, run_nightly_tests inclus).
        # Et `suite` : la suite Django entre dans la grille fonctionnelle (2026-09-19), dérivés des
        # apps installées qui ont des tests — voir nightly_suite.py. DÉCLARÉS, joués au premier
        # usage du registre (`nightly_tests.add_registrar`, 2026-10-20) : les jouer ici coûtait à
        # chaque démarrage le chargement de toute la configuration d'URL.
        from .services.nightly_tests import add_registrar
        add_registrar('wama.common.nightly_scenarios:register_scenarios')
        add_registrar('wama.common.nightly_suite:register_scenarios')

        # Gouverneur de ressources : plafonne l'allocateur CUDA de CE process.
        # Couvre les process Django (workers gunicorn) ; les workers Celery sont
        # couverts par le signal `worker_process_init` (wama/celery.py) et le
        # service TTS par son `startup`. Idempotent — un process déjà configuré
        # ne refait rien. Point d'entrée unique : common/services/resource_governor.py
        # Posé au PREMIER IMPORT de torch (2026-10-20) : un processus qui n'y touche jamais ne
        # paie plus son import (≈ 10–13 s sous WSL).
        try:
            from wama.common.services.resource_governor import configure_cuda_process_when_torch_loads
            configure_cuda_process_when_torch_loads()
        except Exception:
            import logging
            logging.getLogger(__name__).debug(
                'Gouverneur de ressources non initialisé', exc_info=True)

        # Branche l'enrichissement de prompt à l'INGESTION sur tout modèle DÉCLARÉ
        # enrichissable (PROMPT_TARGETS). Générique : aucune app n'écrit de récepteur.
        try:
            from wama.common.prompt_ingest import register_prompt_ingest_receivers
            register_prompt_ingest_receivers()
        except Exception:
            import logging
            logging.getLogger(__name__).debug(
                'Récepteurs prompt_ingest non enregistrés', exc_info=True)

        # COPIE DE LECTURE (2026-10-06, décision de Fabien) : toute vidéo qu'une card porte et
        # que le navigateur ne lit pas en reçoit une dès son import, quelle que soit la voie.
        # Même forme que ci-dessus : un récepteur générique, aucune app n'écrit rien.
        try:
            from wama.common.utils.video_compat import register_playback_copy_receivers
            register_playback_copy_receivers()
        except Exception:
            import logging
            logging.getLogger(__name__).debug(
                'Récepteurs de copie de lecture non enregistrés', exc_info=True)

        # ENTRÉE PAR URL (2026-10-13, décision de Fabien) : toute card créée avec une URL voit son
        # entrée téléchargée dès sa création, hors requête — sur tout modèle qui déclare
        # `WAMA_INGEST`. Même forme que ci-dessus : un récepteur générique, aucune app n'écrit rien.
        try:
            from wama.common.utils.source_ingest import register_source_ingest_receivers
            register_source_ingest_receivers()
        except Exception:
            import logging
            logging.getLogger(__name__).debug(
                "Récepteurs d'ingest d'URL non enregistrés", exc_info=True)

        # Registres catalogués : l'import DÉCLARE, il n'actualise rien (voir `registries.py`).
        # C'est ce qui donne aux pages catalogue leur bouton sans une ligne d'UI par page.
        try:
            from . import registries_builtin  # noqa: F401
            # Ce qui attend une décision dans le substrat, poussé au registre de la supervision
            # (2026-12-02) — les autres domaines poussent les leurs depuis leur `ready()`.
            from . import supervision_builtin  # noqa: F401
            from .registries import run_startup
            run_startup()
            # Les Registres sont un OUTIL gardé par la politique d'accès (2026-10-13) : comme tout
            # outil gardé, ils se déclarent en SURFACE (monde, page) — masquables par
            # l'abonnement, relevés par la scène des droits. `nav_hide` : leur entrée reste
            # celle du menu du compte.
            from .app_registry import register_pageless_tool, register_surface
            register_surface('registries', world='transverse', label='Registres',
                             url_name='common:registries', icon='fa-layer-group',
                             description="La carte de ce que WAMA sait nommer, et de la façon "
                                         "dont chaque catalogue se tient à jour.",
                             nav_hide=True, order=40)
            # L'assistant est une APPLICATION sans page (une conversation : web, API,
            # connecteurs, conversation vocale) — outil sans page, gardé sur ses routes web
            # (`permissions.PATH_APP_MAP`) ET dans `conversation_turn`, le tour commun à toutes
            # ses surfaces (2026-10-13).
            # Il reçoit des fichiers DÉSIGNÉS (son chat, cible de l'arbre) : « Envoyer vers »
            # l'offre comme destination (2026-11-17).
            register_pageless_tool('assistant', world='transverse', label='Assistant',
                                   icon='fa-robot', probe='/api/ai-chat/thread/',
                                   description="La conversation avec WAMA : web, API, connecteurs, "
                                               "conversation vocale.",
                                   receives_designations=True)
        except Exception:
            import logging
            logging.getLogger(__name__).warning(
                'registres catalogués non déclarés', exc_info=True)

        self._register_account_pages()

        # La scène 3D des licences (brique commune des constellations, `scenes.py`, 2026-10-21) :
        # la vue des licences vit dans le substrat, sa scène aussi.
        from .services.license_scene import register_scene
        register_scene()
        # … et la vue d'ENSEMBLE de ce qui entre dans WAMA : tous les registres, leurs niveaux de partage (2026-12-29).
        from .services.entry_scene import register_scene as register_entry_scene
        register_entry_scene()

        # La FUSION des détections (2026-12-21, `WAMA_QUALITE §10.12.1` palier 4 bis) : l'UNION est la
        # sous-fonction du type « détections » — le substrat porte ce type (`common/utils/detections`),
        # il inscrit donc lui-même sa fusion, comme le monde Data celle d'un texte horodaté. L'ensemble
        # de détecteurs (`DetectorSet`) et l'étape « Meilleure version » la tirent du même registre.
        # Pas de `try` : sans elle, aucune détection à plusieurs modèles ne se ferait — ça doit se voir.
        from wama.common.catalog.data_types import DataType
        from wama.common.services.detection_ensemble import UNION, union_of_versions
        from wama.common.services.fusion_process import register_fusion
        register_fusion(DataType.DETECTIONS, UNION, union_of_versions)

        # ⚠ Le substrat n'enregistre PLUS les fonctions du monde Data (déport du 2026-08-22) :
        # chaque monde se déclare dans son propre `ready()` — `wama_data/apps.py`,
        # `wama_lab/cam_analyzer/apps.py`. Le substrat ne doit connaître aucun monde par son nom.

    @staticmethod
    def _register_account_pages():
        """Les pages du menu du COMPTE que porte le substrat (2026-10-14, demande de Fabien) : le
        menu en est GÉNÉRÉ et l'assistant y emmène (`app_registry.register_account_page`).

        `access` = le décorateur de la vue, et lui seul : `account` pour `login_required`,
        `public` pour une vue sans décorateur. Une page catalogue sans `description` prend celle
        de son registre (même route). L'ordre est celui du menu tel qu'arbitré le 01/09 — le
        trio journal · RAG · souvenirs se lit dans cet ordre, le calendrier le précède.
        """
        from .app_registry import register_account_page as page, register_opened_page as opened
        from .utils.volet import CATALOG_BRICKS, catalog_bricks
        try:
            # Les pages HORS menus (2026-12-30, `WAMA_VOLETS §3-ter`, étape ④) : l'accueil, et celles qu'on ouvre
            # depuis une autre — leur nom, d'où l'on y vient, ce que contient leur zone centrale.
            reading, sheet = ('catalog_header', 'catalog_stats', 'reading'), ('catalog_header', 'record_sheet')
            opened('home', label='Accueil', access='public', icon='fa-robot',
                   centre=('catalog_header', 'catalog_intro', 'discussion', 'app_launcher', 'about_wama'))
            opened('common:doc_read', label="Lecture d'un document", access='account', icon='fa-file-lines', parent='common:docs_catalog', centre=reading,
                   panel=('outline',))
            opened('common:discussion_read', label="Lecture d'une discussion", access='account', icon='fa-comments',
                   parent='common:discussions_catalog', centre=reading)
            opened('common:role_output', label='Sortie de rôle', access='account', icon='fa-puzzle-piece', parent='common:operations',
                   centre=('catalog_header', 'catalog_stats', 'catalog_intro', 'reading'))
            opened('common:project', label="Fiche d'un projet", access='admin', icon='fa-diagram-project', parent='common:projects', centre=sheet)
            opened('common:access_request', label="Demande d'accès", access='account', icon='fa-hand', parent='common:notifications', centre=sheet)
            opened('common:binder', label='Classeur ouvert', access='account', icon='fa-folder-open', parent='common:binders',
                   centre=('catalog_header', 'catalog_stats', 'record_sheet', 'toolbar', 'catalog_grid'))
            # Une scène couvre la fenêtre, ses panneaux par-dessus : rien à ranger dans sa zone centrale.
            opened('common:scene', label='Constellation', access='account', icon='fa-circle-nodes')
            page('calendar', section='mine', label='Mon calendrier', icon='fa-calendar-days',
                 tone='primary', access='account', url_name='common:calendar', order=20,
                 centre=('catalog_header', 'catalog_intro', 'toolbar', 'calendar'),
                 description="Votre activité sur l'axe du temps : traitements réalisés, prévus "
                             "et programmés, et les fenêtres de maintenance de WAMA.")
            page('journal', section='mine', label='Mon journal', icon='fa-clock-rotate-left',
                 tone='info', access='account', url_name='common:journal', order=30, centre=CATALOG_BRICKS,
                 description="Tout ce que vous avez produit, dans toutes les applications.")
            page('rag', section='mine', label='Mon RAG', icon='fa-book-open-reader',
                 tone='success', access='account', url_name='common:rag', order=40,
                 centre=catalog_bricks('catalog_addition'), panel=('recall_levels',))
            page('memories', section='mine', label='Mes souvenirs', icon='fa-brain',
                 tone='warning', access='account', url_name='common:memories', order=50,
                 centre=CATALOG_BRICKS)
            # Les DISCUSSIONS avec l'assistant (registre `discussions`, 2026-12-23) : celles du menu
            # du chat, à renommer, reprendre, supprimer et partager en lecture.
            page('discussions', section='mine', label='Mes discussions', icon='fa-comments',
                 tone='info', access='account', url_name='common:discussions_catalog', order=55,
                 centre=CATALOG_BRICKS)
            # Les CLASSEURS (registre `binders`, 2026-12-24) : ranger sans déplacer.
            page('binders', section='mine', label='Mes classeurs', icon='fa-folder-tree',
                 tone='success', access='account', url_name='common:binders', order=57, centre=CATALOG_BRICKS)
            page('shares', section='mine', label='Mes partages', icon='fa-share-nodes',
                 color='#c4b5fd', access='account', url_name='common:shares', order=60, centre=CATALOG_BRICKS,
                 description="Ce que vous avez partagé et ce qu'on vous a partagé, avec les "
                             "demandes d'accès en attente.")
            page('skills', section='workshop', label='Skills', icon='fa-wand-magic-sparkles',
                 tone='info', access='public', url_name='common:skills_catalog', order=80,
                 centre=catalog_bricks('catalog_addition'))
            # Comment la voix dit un terme (registre `pronunciations`, 2026-10-27) : comme les
            # skills, des entrées système et les siennes.
            page('pronunciations', section='workshop', label='Prononciations', icon='fa-volume-high',
                 tone='success', access='public', url_name='common:pronunciations_catalog',
                 order=85, centre=catalog_bricks('catalog_addition'))
            # Les AGENCEMENTS de page (registre `page_layouts`, 2026-12-06) : UNE page pour les
            # pages qu'on a agencées, les agencements qu'on nous partage et ceux qu'un administrateur
            # a validés — « Mes pages » (Mon espace) et « Interfaces » fusionnées le même jour, dans
            # Mon atelier (décisions de Fabien : ce qui se personnalise et peut être partagé).
            page('page_layouts', section='workshop', label='Agencements', icon='fa-table-columns',
                 tone='primary', access='account', url_name='common:page_layouts_catalog', order=88,
                 centre=catalog_bricks('brick_opacity'),
                 description="L'agencement de vos pages — briques déplacées, redimensionnées, "
                             "ajoutées ou retirées —, à rétablir, partager ou proposer par défaut ; "
                             "ceux qu'on vous partage et ceux validés, à adopter.")
            # Les THÈMES (registre `themes`, 2026-12-07) : ceux que WAMA déclare et ceux tirés d'une
            # charte — à soi, partagés, rendus système. Même critère que les agencements : ce qui se
            # personnalise et peut être partagé ; le choix se fait au Profil.
            page('themes', section='workshop', label='Thèmes', icon='fa-palette',
                 tone='primary', access='account', url_name='common:themes_catalog', order=89,
                 centre=CATALOG_BRICKS,
                 description="Les thèmes de WAMA et ceux tirés d'une charte graphique — les vôtres, "
                             "ceux qu'on vous partage et ceux rendus système, à partager.")
            # Les apps PUBLIÉES (registre `published_apps`, 2026-12-30) : une app finalisée, seule à son adresse.
            page('published_apps', section='workshop', label='Applications publiées', icon='fa-window-maximize',
                 tone='success', access='account', url_name='common:published_apps_catalog', order=90,
                 centre=catalog_bricks('catalog_addition'),
                 description="Les applications que vous avez publiées, et celles qu'on vous partage : chacune s'ouvre "
                             "seule, à son adresse, agencement et thème figés.")
            page('notifications', section='mine', label='Mes notifications', icon='fa-bell',
                 access='account', url_name='common:notifications', menu=False, centre=CATALOG_BRICKS,
                 description="Vos notifications dans WAMA, lues et non lues.")
            page('operations', section='admin', label='Exploitation', icon='fa-gears', tone='warning',
                 access='admin', url_name='common:operations', order=20, centre=CATALOG_BRICKS, panel=('wama_processes',),
                 description="Relancer les processus de WAMA, lancer ses contrôles "
                             "(documentation, manifestes, conformité, tests ciblés) et lire les "
                             "derniers rapports nocturnes")
            page('projects', section='admin', label='Projets', icon='fa-diagram-project',
                 access='admin', url_name='common:projects', order=93,
                 centre=CATALOG_BRICKS,
                 description="Tous les projets : leurs membres, leurs rôles et leur propriétaire, pour "
                             "débloquer un projet. Ce qui y est partagé reste à ses membres.")
            page('apps', section='wama', label='Apps', icon='fa-th-large', tone='primary',
                 access='public', url_name='common:apps_catalog', order=10,
                 centre=catalog_bricks('catalog_reports'))
            page('docs', section='wama', label='Documentation', icon='fa-file-lines',
                 tone='success', access='account', url_name='common:docs_catalog', order=20, centre=CATALOG_BRICKS)
            page('licenses', section='wama', label='Licences', icon='fa-scale-balanced',
                 tone='success', access='public', url_name='common:licenses_catalog', order=40, centre=CATALOG_BRICKS)
            page('backends', section='wama', label='Backends', icon='fa-gears', tone='info',
                 access='public', url_name='common:backends_catalog', order=60, centre=CATALOG_BRICKS)
            page('media_formats', section='wama', label='Formats médias', icon='fa-photo-film',
                 tone='primary', access='public', url_name='common:media_formats_catalog',
                 order=70, centre=CATALOG_BRICKS)
            page('input_ports', section='wama', label='Entrées des cards',
                 icon='fa-right-to-bracket', tone='primary', access='public',
                 url_name='common:input_ports_catalog', order=72, centre=CATALOG_BRICKS)
            page('datasets', section='wama', label='Jeux de données', icon='fa-database',
                 tone='success', access='public', url_name='common:datasets_catalog', order=73,
                 centre=catalog_bricks('catalog_addition'))
            # Les LANGUES (registre `languages`, 2026-12-25, demande de Fabien) : l'inventaire de
            # toutes les langues de WAMA, et le lien d'une langue aux modèles et apps qui la portent.
            page('languages', section='wama', label='Langues', icon='fa-language',
                 tone='info', access='public', url_name='common:languages_catalog', order=74, centre=CATALOG_BRICKS,
                 description="Les langues que WAMA sert : les modèles qui les déclarent, les apps "
                             "qui les proposent, et les paires de traduction notées.")
            page('ui_bricks', section='wama', label='Briques UI', icon='fa-puzzle-piece',
                 tone='info', access='public', url_name='common:ui_bricks_catalog', order=75, centre=CATALOG_BRICKS)
            # Les registres dont la page est commune (`services/registry_pages`, 2026-12-30).
            page('pipeline_nodes', section='wama', label='Nœuds de pipeline', icon='fa-circle-nodes',
                 tone='primary', access='public', url_name='common:pipeline_nodes_catalog', order=76,
                 centre=CATALOG_BRICKS)
            page('tools', section='wama', label="Outils de l'assistant", icon='fa-screwdriver-wrench',
                 tone='warning', access='public', url_name='common:tools_catalog', order=77, centre=CATALOG_BRICKS)
            page('tracks', section='wama', label='Pistes de marques', icon='fa-timeline',
                 tone='info', access='public', url_name='common:tracks_catalog', order=78, centre=CATALOG_BRICKS)
            page('measures', section='wama', label='Mesures internes', icon='fa-gauge-high',
                 tone='success', access='public', url_name='common:measures_catalog', order=79, centre=CATALOG_BRICKS)
            page('devices', section='wama', label='Périphériques', icon='fa-plug-circle-bolt',
                 tone='primary', access='public', url_name='common:devices_catalog', order=71, centre=CATALOG_BRICKS,
                 description="Ce que WAMA enregistre ou laisse commander, et par quelle voie ses données arrivent")
            from .utils.tool_declarations import register_tool
            register_tool('wama.common.devices:list_devices')
            # Les Registres : une SURFACE (outil gardé, 2026-10-13), dont la page est aussi le
            # hub de cette section. Sa vue n'a pas de décorateur : le middleware la ferme au
            # visiteur et la garde par la politique `registries`.
            page('registries', section='wama', label='Registres', icon='fa-layer-group',
                 tone='warning', access='public', surface='registries', order=80, centre=CATALOG_BRICKS)
            page('sources', section='wama', label='Sources', icon='fa-satellite-dish',
                 tone='danger', access='public', url_name='common:sources_catalog', order=90,
                 centre=catalog_bricks('catalog_addition'),
                 brick_access={'catalog_addition': 'admin'})
            page('mcp_servers', section='wama', label='Serveurs MCP', icon='fa-plug',
                 tone='danger', access='public', url_name='common:mcp_servers', order=91,
                 centre=catalog_bricks('catalog_addition'),
                 brick_access={'catalog_addition': 'admin'},
                 description="Les programmes externes que l'assistant pilote par MCP, et leurs outils")
        except Exception:
            import logging
            logging.getLogger(__name__).warning('pages du compte non déclarées', exc_info=True)
