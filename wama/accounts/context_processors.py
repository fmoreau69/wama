"""
Context processors for the accounts app.
"""
import json as _json


def _cards_shown(request, user) -> dict:
    """Les cards de la page : celles du compte ; dans une app PUBLIÉE, celles de la publication."""
    from wama.common.services.published_apps import current
    from wama.common.utils.card_layout import card_state
    from wama.common.utils.volet import page_key
    shown = current(request)
    return shown.card_state(user, page_key(request)) if shown else card_state(user, page_key(request))


def _app_page_tabs() -> tuple:
    """Les onglets déclarés d'une page d'app (`navigation.APP_PAGE_TABS`)."""
    from wama.common.services.navigation import APP_PAGE_TABS
    return APP_PAGE_TABS


def user_role(request):
    """Add user role and preferences to template context."""
    from .views import is_admin, is_dev, get_user_role

    user = request.user

    # Preferred language + display preferences (defaults for unauthenticated users)
    preferred_language = 'fr'
    card_layout = 'list'
    registry_layout = 'grid'
    card_stacked = False
    inspector_autoplay = False
    from django.utils.functional import SimpleLazyObject

    from wama.common.utils.card_layout import card_state
    from wama.common.utils.volet import page_key

    from .models import UserProfile
    pile_neighbours = UserProfile.PILE_NEIGHBOURS_DEFAULT
    if user.is_authenticated:
        try:
            preferred_language = user.profile.preferred_language
            card_layout = user.profile.card_layout
            registry_layout = user.profile.registry_layout
            card_stacked = user.profile.card_stacked
            inspector_autoplay = user.profile.inspector_autoplay
            pile_neighbours = user.profile.pile_neighbours()
        except Exception:
            pass

    def _visible_twins(u, labels):
        """Les jumelles de bac à sable que CE compte a le droit de voir au catalogue JS.

        Constat Fabien (2026-09-03) : « le bac à sable a des permissions utilisateur (admin +
        utilisateur propriétaire) » — or `window.WAMA_APP_CATALOG` listait TOUTES les jumelles
        pour tout le monde (mesuré : `describer_01` visible d'un compte standard). Les pages
        restaient gardées, mais l'EXISTENCE fuitait, ce que la décision interdit.
        On repasse par le point de décision UNIQUE, en lecture GROUPÉE (`accessible_apps`, la
        décision d'`accessible` pour une liste) — jamais une seconde politique ici. Indéterminé
        (erreur) → on masque : un bac à sable est privé par défaut. Une décision par jumelle
        relisait les apps accordées à chaque fois : 12 requêtes sur CHAQUE page d'un développeur
        (audit des lenteurs du 2026-12-16).
        """
        try:
            from wama.accounts.permissions import accessible_apps
            return set(accessible_apps(u, labels)) if u and u.is_authenticated else set()
        except Exception:
            return set()

    # App catalog JSON — injected into base.html for FileManager JS
    # Computed once per request; small enough that caching isn't necessary
    try:
        from wama.common.app_registry import get_app_extensions_for_filemanager, APP_CATALOG
        _ext = get_app_extensions_for_filemanager()
        _twins = _visible_twins(user, [n for n, s in APP_CATALOG.items() if s.get('sandbox')])
        _catalog_for_js = {
            name: {
                'label': spec['label'],
                'icon':  spec['icon'],
                'color': spec.get('color', ''),
                'input_extensions': _ext[name],
                'has_batch':      spec['has_batch'],
                'has_url_import': spec['has_url_import'],
                # Catégorie + couleur d'identité dérivée (APP_CATEGORIES / CARD_DESIGN §9) :
                # la nav, le studio et le filemanager peuvent grouper/teinter (2026-07-05).
                'category':       spec.get('category', ''),
                'color':          spec.get('color', ''),
            }
            for name, spec in APP_CATALOG.items()
            if not spec.get('sandbox') or name in _twins
        }
        app_catalog_json = _json.dumps(_catalog_for_js)
    except Exception:
        app_catalog_json = '{}'

    try:
        from wama.converter.utils.format_router import CONVERTER_OUTPUT_FORMATS, SUPPORTED_CONVERSIONS
        converter_output_formats_json = _json.dumps(CONVERTER_OUTPUT_FORMATS)
        # Les extensions que le converter ACCEPTE, par nature (`detect_media_type` les lit) : la
        # conversion rapide du gestionnaire de fichiers en recopiait la table (2026-11-19).
        converter_input_extensions_json = _json.dumps(
            {nature: [ext.lstrip('.') for ext in spec['input']]
             for nature, spec in SUPPORTED_CONVERSIONS.items()})
    except Exception:
        converter_output_formats_json = converter_input_extensions_json = '{}'

    # États + APPARENCE + table d'alias, poussés au client (2026-09-18). Même source que les
    # gabarits (`common/utils/state_presentation.py`) : il n'y a donc rien à resynchroniser entre
    # le serveur et le JS. Avant cette ligne, chaque app recopiait sa table de badges — 5
    # écritures mesurées, dont une DANS le commun (`wama-inspector.js`).
    try:
        from wama.common.utils.state_presentation import js_payload as _states_payload
        wama_states_json = _json.dumps(_states_payload())
    except Exception:
        wama_states_json = '{}'

    # Les formats d'un fichier de LOT, poussés au client depuis la déclaration du mécanisme `batch`
    # (2026-12-15) : la détection au dépôt (`batch-import.js`) en lisait une liste écrite dans la
    # brique, que six pages remplaçaient par la leur (`REMOVAL_LEDGER R299`).
    from wama.common.utils.batch_parsers import SUPPORTED_BATCH_EXTENSIONS
    lot_formats_json = _json.dumps(list(SUPPORTED_BATCH_EXTENSIONS))

    # Accès par profil/rôles (axe A tier + axe B rôles métier) — exposé pour filtrer la nav.
    # Non bloquant ici : c'est la nav/les vues qui décideront d'utiliser `accessible_apps`.
    try:
        from wama.accounts.permissions import (user_tier, user_roles as _roles, all_gated_apps,
                                               accessible_apps as _accessible_apps)
        account_tier = user_tier(user)
        roles_set = sorted(_roles(user))
        # Lecture GROUPÉE (2026-10-02) : même décision, deux requêtes au lieu de deux par app.
        accessible_apps = set(_accessible_apps(user, all_gated_apps()))
    except Exception:
        account_tier, roles_set, accessible_apps = 'utilisateur', [], set()

    # ABONNEMENT (PROFILES_PERMISSIONS §8) — la PRÉFÉRENCE, appliquée APRÈS le droit et
    # seulement à l'affichage. Elle ne peut qu'enlever : `masques` est un ensemble d'apps que
    # l'utilisateur a lui-même masquées parmi celles auxquelles il a DÉJÀ droit. Le menu montre
    # « mes applications » ; le catalogue `/apps/` continue de montrer TOUT, avec la bascule.
    try:
        from wama.common.services.subscriptions import masques as _masques
        apps_masquees = _masques(user, 'app') & accessible_apps
    except Exception:
        apps_masquees = set()

    # Menu « Applications » GROUPÉ par MONDE, puis par catégorie dans un monde (`get_app_groups`)
    # — GÉNÉRÉ des déclarations, filtré par accessible_apps ; les surfaces hors catalogue (Lab,
    # Studio, Médiathèque) se déclarent elles-mêmes (`register_surface`) et portent gate/nav_hide.
    # L'accueil lit la MÊME liste : il n'a plus de bloc Studio ni Lab écrit en dur.
    try:
        from django.urls import reverse as _reverse
        from wama.common.app_registry import get_app_groups
        nav_apps_grouped = []
        _sandbox_entries = []
        for _group in get_app_groups():
            _cid, _meta, _apps = _group['id'], _group['meta'], _group['apps']
            _entries = []
            for _name, _spec in _apps:
                if _name not in accessible_apps or _name in apps_masquees:
                    continue
                try:
                    _entry = {'name': _name, 'label': _spec['label'], 'icon': _spec['icon'],
                              'color': _spec.get('color', ''), 'url': _reverse(_spec['url_name']),
                              'description': _spec.get('description', '')}
                except Exception:
                    continue
                # Jumelles de bac à sable → groupe DÉDIÉ en queue de menu (demande Fabien
                # 03/09 : à un bac à sable par app portée, les catégories deviendraient
                # illisibles). Libellé = source + identifiant (le badge « ⚠ BAC À SABLE »
                # du catalogue serait redondant sous cet en-tête de groupe).
                if _spec.get('sandbox'):
                    from wama.common.sandbox import SANDBOX_BADGE
                    _base = _spec['label'].replace(SANDBOX_BADGE, '').strip()
                    _entry['label'] = f"{_base} ({_name})"
                    _sandbox_entries.append(_entry)
                    continue
                # Une app à plusieurs domaines offre ses domaines en sous-menu (2026-11-12) : on
                # arrive directement au bon — les liens du titre de sa page, de la même déclaration.
                from wama.common.services.navigation import domain_links as _domain_links
                _entry['domains'] = _domain_links(_name, _entry['url'])
                _entries.append(_entry)
            _links = []
            for _link in _group['links']:
                if _link.get('nav_hide'):
                    continue
                _gate = _link.get('gate')
                if _gate and _gate not in accessible_apps:
                    continue
                # …puis la PRÉFÉRENCE, dans le même ordre que pour les cards : une surface
                # transversale (studio, médiathèque) ou Lab se masque comme une app, par la même
                # clé `gate`. Elle reste retrouvable au catalogue, avec sa bascule.
                if _gate and _gate in apps_masquees:
                    continue
                try:
                    _links.append({**_link, 'url': _reverse(_link['url_name'])})
                except Exception:
                    # JAMAIS d'omission silencieuse (leçon WAMA Lab disparu, 2026-07-05) :
                    # un lien déclaré qui ne résout pas = un warning visible dans les logs.
                    import logging
                    logging.getLogger('wama.nav').warning(
                        "Menu : lien '%s' (%s) omis — URL irrésolvable",
                        _link.get('label'), _link.get('url_name'))
                    continue
            if _entries or _links:
                nav_apps_grouped.append({'id': _cid, 'world': _group['world'], 'meta': _meta,
                                         'apps': _entries, 'links': _links})
        from wama.accounts.permissions import is_developer as _is_developer
        _creates = _is_developer(user)            # qui développe crée (2026-12-28), même sans app encore
        if _sandbox_entries or _creates:
            # `submenu` : rendu en SOUS-MENU EN CASCADE par le gabarit (demande Fabien 03/09,
            # accordéon remplacé le 14/09) — à une jumelle par app portée, un groupe à plat
            # doublerait la hauteur du menu. Le drapeau est
            # porté par la DONNÉE : le gabarit ne connaît aucun nom de groupe en dur.
            nav_apps_grouped.append({'id': 'sandbox', 'submenu': True,
                                     'meta': {'label': 'Bac à sable', 'icon': '🧪'},
                                     'apps': _sandbox_entries, 'links': [], 'creates': _creates})
    except Exception:
        nav_apps_grouped = []

    # Menu du COMPTE (2026-10-14) — GÉNÉRÉ des pages déclarées (`register_account_page`) et
    # filtré par la décision de la requête réelle (`permissions.can_open_page`), avec la lecture
    # groupée des droits ci-dessus. L'assistant lit la MÊME liste (`navigation.navigable_pages`).
    try:
        from wama.common.services.navigation import account_menu as _account_menu
        account_menu = _account_menu(user, accessible_apps) if user.is_authenticated else []
    except Exception:
        import logging
        logging.getLogger('wama.nav').warning('Menu du compte non construit', exc_info=True)
        account_menu = []

    # Couleur d'IDENTITÉ de l'app courante (liseré des cards — CARD_DESIGN §9) : dérivée du
    # 1er segment du path si c'est une app du catalogue. Identité ≠ état (jamais sur les barres).
    # `current_app` : l'ID d'app était DÉJÀ dérivé ici pour la couleur, mais jeté après usage —
    # chaque app le re-codait en dur dans son JS (listener wama:fileimported ×7). On l'expose.
    current_app_color, current_app, current_app_spec = '', '', None
    try:
        from wama.common.app_registry import APP_CATALOG as _AC
        _seg = (request.path.split('/') + [''])[1]
        if _seg in _AC:
            current_app = _seg
            current_app_color = _AC[_seg].get('color', '')
            # Spec CATALOGUE de l'app courante — nourrit les blocs par défaut du gabarit
            # commun (onglets À-propos/Aide auto-générés des métadonnées, brique 2026-08-11).
            current_app_spec = _AC[_seg]
    except Exception:
        pass

    # Le DOMAINE de la page (2026-11-12) : une app à plusieurs domaines le reçoit du socle — lu de
    # l'adresse, sinon retenu par compte (`navigation.page_domain`). None pour un seul domaine.
    current_page_domain = None
    if current_app:
        try:
            from wama.common.services.navigation import page_domain as _page_domain
            current_page_domain = _page_domain(request, current_app)
        except Exception:
            logging.getLogger('wama.nav').warning('Domaine de la page non résolu', exc_info=True)

    # L'ONGLET D'ARRIVÉE d'une page d'app (2026-11-28, `navigation.landing_tab`) : celui que l'adresse
    # ou le compte nomme, sinon la file d'attente (2026-12-13, Fabien : Direct n'est pas prête).
    # Absent (erreur, page hors app) : le socle ouvre la file.
    landing_tab = 'queue'
    direct_bricks = []
    if current_app:
        try:
            from wama.common.services.navigation import landing_tab as _landing_tab
            landing_tab = _landing_tab(request)
            # Les briques que Direct reçoit, DÉCLARÉES (`volet.DIRECT_BRICKS`).
            from wama.common.utils.volet import direct_bricks as _direct_bricks
            direct_bricks = _direct_bricks()
        except Exception:
            logging.getLogger('wama.nav').warning('Onglet d\'arrivée non résolu', exc_info=True)

    # Les PROCESS de l'app courante, dans l'ordre de son pipeline (2026-10-26, demande de Fabien :
    # « des sections automatiques en accordéon par sous-process » dans la modale et le volet) —
    # `WamaParams.render` y range chaque réglage d'après les process qu'il périme (`stales`).
    current_app_processes_json = '[]'
    if current_app:
        try:
            from wama.common.services.process_pipeline import app_pipeline
            from wama.common.services.process_runs import OPTIONAL
            pipeline = app_pipeline(current_app)
            if pipeline is not None:
                # Ce qu'un process EXIGE du modèle de la card (`ProcessSpec.needs`, 2026-11-05) et
                # le réglage qui CHOISIT ce modèle — le premier select du catalogue, la règle du
                # serveur (`auto_model.catalog_field`) : la page cache la section d'un process que
                # le modèle choisi ne sert pas.
                # `watched` (2026-11-07) : ce que le process SURVEILLE (`watched_of` — ses
                # `stales` et ce qu'il déclare, la sortie ses réglages communs) : la page range
                # chaque réglage dans la section du process qui le surveille, l'interrupteur dans
                # l'en-tête de la sienne. `required_by` : ce qui, chez le modèle choisi, IMPOSE
                # l'étape (l'interrupteur se coche et se verrouille). `required_by_steps`
                # (2026-11-18) : les étapes qui l'imposent quand elles sont activées, chacune par
                # son interrupteur et son nom — la page coche et verrouille de même, en la nommant.
                # `reads` : les interrupteurs de lecture sans lesquels l'imposante ne LIT pas cette
                # étape, donc ne l'impose pas (`reading_switches`, la règle d'`imposing_step`).
                from wama.common.utils.auto_model import catalog_field
                model_field = (catalog_field(current_app) or {}).get('name') or ''
                current_app_processes_json = _json.dumps([
                    {'key': spec.key, 'label': spec.label or spec.key, 'toggle': spec.toggle or '',
                     'optional': spec.degree == OPTIONAL,
                     # Ses amonts (2026-12-15) : un réglage qui ne sert que des étapes de TÊTE se
                     # range avec la première (le redressement du reader, sous « Lecture »).
                     'depends_on': list(spec.depends_on),
                     'watched': list(pipeline.watched_of(spec)),
                     **({'needs': spec.needs, 'model_field': model_field}
                        if spec.needs and model_field else {}),
                     **({'required_by': spec.required_by, 'model_field': model_field}
                        if spec.required_by and model_field else {}),
                     **({'required_by_steps': [
                         {'toggle': pipeline.spec(key).toggle,
                          'label': pipeline.spec(key).label or key,
                          **({'reads': list(reads)} if reads else {})}
                         for key in spec.required_by_steps
                         for reads in (pipeline.reading_switches(pipeline.spec(key), spec.key),)]}
                        if spec.required_by_steps else {})}
                    for spec in pipeline.ordered()])
        except Exception:
            current_app_processes_json = '[]'

    return {
        'current_app_processes_json': current_app_processes_json,
        'is_admin': is_admin(user),
        'is_dev': is_dev(user),
        'user_role': get_user_role(user),
        'preferred_language': preferred_language,
        'card_layout': card_layout,
        'registry_layout': registry_layout,
        'card_stacked': card_stacked,
        'pile_neighbours': pile_neighbours,
        'pile_neighbour_choices': UserProfile.PILE_NEIGHBOURS,
        # La densité des cards ou l'agencement du compte (2026-12-24) : lu quand un gabarit le demande.
        'card_state': SimpleLazyObject(lambda: _cards_shown(request, user)),
        'inspector_autoplay': inspector_autoplay,
        'app_catalog_json': app_catalog_json,
        'nav_apps_grouped': nav_apps_grouped,
        'account_menu': account_menu,
        'current_app': current_app,
        'page_domain': current_page_domain,
        'landing_tab': landing_tab,
        # Les onglets d'une page d'app, DÉCLARÉS (`navigation.APP_PAGE_TABS`, 2026-12-16).
        'app_page_tabs': _app_page_tabs(),
        'direct_bricks': direct_bricks,
        'current_app_color': current_app_color,
        'current_app_spec': current_app_spec,
        'converter_output_formats_json': converter_output_formats_json,
        'converter_input_extensions_json': converter_input_extensions_json,
        'wama_states_json': wama_states_json,
        'lot_formats_json': lot_formats_json,
        'account_tier': account_tier,
        'user_roles_set': roles_set,
        'accessible_apps': accessible_apps,
        # Nombre d'apps que l'utilisateur s'est lui-même masquées : le menu l'affiche pour que
        # « il en manque » ne devienne jamais « c'est cassé » — un filtrage silencieux serait
        # exactement la panne muette que le dépôt traque.
        'apps_masquees_count': len(apps_masquees),
    }
