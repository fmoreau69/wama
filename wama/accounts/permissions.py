"""
Modèle d'accès WAMA à DEUX AXES (voir PROFILES_PERMISSIONS.md) :
  - PROFIL DE COMPTE (tier, unique, hiérarchique) : anonymous < utilisateur < developpeur < admin.
  - RÔLES MÉTIER (cumulatifs, = Django Groups préfixés 'role:') : communication / recherche / …

Le mapping app→rôles est **DB-backed et éditable** (modèle AppAccessPolicy, géré dans l'interface
utilisateurs). DEFAULT_APP_ACCESS ne sert que de **valeurs de seed**. Toute la résolution passe par
`accessible()` — point unique appliqué dans la nav, les vues et le studio.

Depuis S2 (2026-08-27) sa signature est GÉNÉRALE : `accessible(user, kind, element_id)`, où
`kind` désigne la FAMILLE d'élément (§8.2). Une seule famille est réellement gardée aujourd'hui
(`app`) ; les autres sont déclarées dans `KIND_DECISION` avec le mécanisme qui en décide. C'est
l'appelant qu'on ne veut pas réécrire deux fois : S3 branchera `AccessGrant` derrière cette même
signature sans toucher un seul site d'appel.

⚠️ Ce module ne doit PAS importer accounts.models au niveau module (cycle) — imports paresseux.
"""

# ── Profils de compte (tier) ───────────────────────────────────────────────
TIER_ORDER = ['anonymous', 'utilisateur', 'developpeur', 'admin']
TIER_CHOICES = [
    ('anonymous', 'Anonyme'),
    ('utilisateur', 'Utilisateur'),
    ('developpeur', 'Développeur'),
    ('admin', 'Admin'),
]
BYPASS_TIERS = {'developpeur', 'admin'}   # voient toutes les apps (gating d'apps contourné)

# ── Nature d'un compte (2026-10-01, demande de Fabien) ──────────────────────
#: Un compte qui n'est PAS une personne porte ce préfixe : tests nocturnes, smoke, droits,
#: évaluation. C'est le NOM qui le dit — un compte créé `wama_…` depuis la page rejoint seul la
#: section des comptes de test. ⚠ Ne pas confondre avec l'EXCLUSION des statistiques apprises
#: (`nightly_tests.TEST_USERNAMES`) : le compte d'évaluation est un compte de test au sens de
#: cette section, mais il NOURRIT l'ETA (décision de Fabien du 30/09). Tout compte exclu porte le
#: préfixe (garde `tests_account_kinds`), l'inverse n'est pas vrai.
TEST_ACCOUNT_PREFIX = 'wama_'
ANONYMOUS_USERNAME = 'anonymous'
ACCOUNT_KINDS = {
    'person': 'Utilisateurs',
    'test': 'Comptes de test et système',
}


#: Préfixe des identités de VISITEUR : un compte technique par session, quand le converter s'essayait sans
#: compte (2026-10-04 → 2026-12-27). Plus aucune ne naît ; les dernières s'éteignent (`accounts/visitors.py`).
VISITOR_ACCOUNT_PREFIX = 'wama_visitor_'


def is_guest_account(user) -> bool:
    """Ce compte est-il un compte de SERVICE pour visiteur non connecté — le compte `anonymous`
    partagé, ou l'identité éphémère d'une session ? Ce n'est pas une personne : il ne voit et ne
    liste que ce qu'il possède (`scoping.listable_by`), et rien ne se partage avec lui.

    Domicile UNIQUE du prédicat : il était écrit `username == 'anonymous'` en plusieurs endroits,
    ce qui aurait laissé une identité de visiteur hériter des éléments publics de tout le parc."""
    username = getattr(user, 'username', '') or ''
    return username == ANONYMOUS_USERNAME or username.startswith(VISITOR_ACCOUNT_PREFIX)


def account_kind(user) -> str:
    """'test' pour un compte de test (préfixe `wama_`) ou le compte système anonyme, 'person'
    sinon — c'est la section de la page de gestion des utilisateurs."""
    username = getattr(user, 'username', '') or ''
    if username.startswith(TEST_ACCOUNT_PREFIX) or username == ANONYMOUS_USERNAME:
        return 'test'
    return 'person'


def is_directory_account(user) -> bool:
    """Ce compte est-il celui d'une personne que l'ANNUAIRE authentifie ? Un compte de personne
    sans mot de passe local — celui que la première connexion ou la pré-inscription crée. LE
    prédicat de l'état « pré-inscrit » (`moderation.account_states`) et des données d'annuaire
    (`directory_consent.applies`)."""
    return bool(getattr(user, 'pk', None)) and account_kind(user) == 'person' \
        and not user.has_usable_password()

# ── Rôles métier ───────────────────────────────────────────────────────────
ROLES = {
    'communication': 'Communication',
    'recherche': 'Recherche',
    'ingenierie': 'Ingénierie',
    'administratif': 'Administratif',
}
ROLE_DESCRIPTIONS = {
    'communication': "Production de médias : génération d'images/vidéos/audio, montage, voix, avatars.",
    'recherche': "Analyse et connaissance : transcription, description, lecture de documents, anonymisation.",
    'ingenierie': "Outils techniques : gestion des modèles IA, conversion, analyse vidéo (lab).",
    'administratif': "Gestion documentaire, exports et anonymisation à des fins administratives.",
}
GROUP_PREFIX = 'role:'   # un rôle = un Group nommé 'role:<clé>'

# ── Valeurs de SEED du mapping app→accès (éditable ensuite en base) ─────────
# {app_id: {'roles': [...], 'min_tier': str|None}}
# roles vide = app COMMUNE (tout compte authentifié). Apps hors APP_CATALOG (infra) tolérées.
DEFAULT_APP_ACCESS = {
    # Apps génératives / production
    'imager':       {'roles': ['communication']},
    'composer':     {'roles': ['communication']},
    'synthesizer':  {'roles': ['communication']},
    'avatarizer':   {'roles': ['communication']},
    'enhancer':     {'roles': ['communication']},
    'anonymizer':   {'roles': ['communication', 'recherche', 'administratif']},
    # Apps d'analyse / recherche
    'transcriber':  {'roles': ['recherche']},
    'describer':    {'roles': ['recherche']},
    'reader':       {'roles': ['recherche']},
    # Utilitaires / communs (aucun rôle = ouvert à tout compte authentifié)
    # Aucune app n'est ouverte sans compte (décision de Fabien, 2026-12-27) : ce qu'un visiteur ouvre se
    # nomme dans `middleware.VISITOR_ROUTES`, jamais ici.
    'converter':    {'roles': []},
    'media_library': {'roles': []},
    # Registres : entrés dans la politique le 2026-10-13 (décision de Fabien) — ils n'avaient
    # AUCUNE garde. Le model manager en est un (le registre des modèles) : ses pages se LISENT
    # sous ce droit. Lire : tout compte, jamais le visiteur, lecture comprise
    # (`middleware.VISITOR_CLOSED`). GÉRER — actualiser un registre, installer, supprimer,
    # prospecter, libérer la carte — : à partir du profil développeur (`can_manage_registries`),
    # une seule règle pour tous les registres. Il n'y a donc plus de droit `model_manager` : il
    # mêlait les deux (2026-10-13).
    'registries':   {'roles': []},
    # Outils SANS PAGE (2026-10-13, décision de Fabien) : un volet ou une conversation, pas une
    # page du catalogue `/apps/`. Déclarés par `app_registry.register_pageless_tool` (monde,
    # libellé, sonde) ; leurs routes se résolvent comme toute app (1er segment, sinon
    # `PATH_APP_MAP`). Tout compte, jamais le visiteur.
    'filemanager':  {'roles': []},
    'assistant':    {'roles': []},
    # Orchestration (méta-app)
    'studio':       {'roles': ['communication', 'ingenierie']},
    # WAMA-Lab (expérimental / recherche — accès restreint)
    'face_analyzer': {'roles': ['recherche', 'ingenierie']},
    'cam_analyzer':  {'roles': ['recherche', 'ingenierie']},
}

# ── Familles d'éléments gardés (§8.2) ──────────────────────────────────────
# `accessible()` prend un `kind` dès maintenant, alors qu'une seule famille est gardée. Ce n'est
# pas de l'anticipation gratuite : c'est la SIGNATURE des ~14 sites d'appel qu'on ne veut pas
# réécrire une seconde fois quand S3 ouvrira les autres familles.
#
# 🔴 Chaque famille déclare QUI décide pour elle. Une famille qu'aucun mécanisme ne garde le dit
# ('S3'), au lieu de renvoyer True par accident. Et un `kind` ABSENT de cette table LÈVE : un
# `accessible(u, 'aap', x)` mal orthographié qui autoriserait silencieusement serait exactement
# la panne muette que le dépôt traque (cf. feedback « ce qui ne plante pas ne se signale pas »).
KIND_DECISION = {
    'app':       'ici',                # DEFAULT_APP_ACCESS / AppAccessPolicy — `_app_accessible()`
    # À QUI c'est : la ligne de son registre (`ROADMAP §29` étape 3, `_provenance_accessible`).
    # « Qui a le DROIT » (criticité dérivée — vram_gb, licence — + AccessGrant, §8.3) viendra
    # s'y AJOUTER avec S3, sans remplacer la provenance.
    'model':     'provenance',
    'library':   'S3',
    # Étape 4 : la ligne d'une fonction d'UTILISATEUR, ou l'app qui porte une fonction du CODE.
    'function':  'provenance',
    # 2026-10-20 (piste 2 de Fabien) : la ligne `PromptSkill` d'un auteur, ou le fichier système.
    'skill':     'provenance',
    'rag_scope': 'ScopedVisibility',   # gardé AILLEURS (portée héritée) — ne PAS dupliquer ici
}

# Regroupement des apps pour l'affichage (matrice d'accès). Ordre = ordre des sections.
APP_GROUP_ORDER = ['Production', 'Recherche / Analyse', 'Utilitaires', 'Orchestration',
                   'Technique', 'WAMA Lab']
APP_GROUP = {
    'imager': 'Production', 'composer': 'Production', 'synthesizer': 'Production',
    'avatarizer': 'Production', 'enhancer': 'Production', 'anonymizer': 'Production',
    'transcriber': 'Recherche / Analyse', 'describer': 'Recherche / Analyse', 'reader': 'Recherche / Analyse',
    'converter': 'Utilitaires', 'media_library': 'Utilitaires',
    'studio': 'Orchestration',
    'registries': 'Technique', 'filemanager': 'Utilitaires', 'assistant': 'Utilitaires',
    'face_analyzer': 'WAMA Lab', 'cam_analyzer': 'WAMA Lab',
}


def app_group(app_id):
    return APP_GROUP.get(app_id, 'Autres')


# ── Bac à sable (route §10.3 marche S) : jumelles DEV-ONLY, groupe dédié ─────────────────
try:
    from wama.common.sandbox import inject_sandbox_access
    inject_sandbox_access(DEFAULT_APP_ACCESS, APP_GROUP)
except Exception:
    pass


# Résolution URL → app_id pour les apps dont le préfixe d'URL diffère de l'app_id
# (le middleware gate aussi ces chemins). Le 1er match de préfixe gagne.
PATH_APP_MAP = [
    ('lab/face-analyzer', 'face_analyzer'),
    ('lab/cam-analyzer',  'cam_analyzer'),
    ('media-library',     'media_library'),
    # ⚠ Ajouté le 27/08 (S2, mesure « qui contourne `accessible()` »). `model_manager` était
    # déclaré dans DEFAULT_APP_ACCESS (rôle ingenierie, min_tier developpeur) mais monté sur
    # `/model-manager/` : le 1er segment ne résolvait AUCUN app_id, donc le middleware ne lui
    # appliquait JAMAIS sa propre politique. Une politique déclarée qu'aucun point d'application
    # ne lit ne garde rien — elle donne juste l'apparence d'un contrôle. Le piège du tiret était
    # connu (`wama/urls.py:57`, audit P2 du 17/08) : il avait été documenté, pas refermé.
    # Depuis le 2026-10-13, le model manager est une page des REGISTRES : il se lit sous leur
    # droit ; ses gestes restent aux développeurs (`model_manager.views.is_admin_or_dev`).
    ('model-manager',     'registries'),
    # La page des registres et son API d'état/actualisation vivent sous `/common/` (2026-10-13).
    ('common/registries',   'registries'),
    ('common/registres',    'registries'),
    ('common/api/registres', 'registries'),
    # Les scènes 3D des registres (licences, modèles — `common/scenes.py`, 2026-10-21) : une
    # LECTURE d'un registre, sous le droit des Registres comme le gestionnaire de modèles.
    ('common/scenes',       'registries'),
    # L'assistant, outil SANS PAGE (2026-10-13, `app_registry.register_pageless_tool`) : ses
    # routes web. Le gestionnaire de fichiers, autre outil sans page, se résout par son 1er
    # segment (`/filemanager/`), comme toute app.
    ('api/ai-chat',       'assistant'),
    # Les relevés complets de la machine (processeur, mémoire, carte, chemins des outils —
    # `system_stats_full`, 2026-11-08) : une lecture de l'outillage, sous le droit des Registres.
    ('common/api/system-stats/full', 'registries'),
    # 'studio' est désormais une vraie app montée sur /studio/ → résolu par le 1er segment.
]

#: Les PAGES que les registres déclarent (`Registry.url_name`), en chemins — calculées au premier
#: appel, le résolveur d'URL chargé. Voir `registry_page_prefixes`.
_REGISTRY_PAGES = None


def registry_page_prefixes() -> list:
    """Les chemins (sans `/` aux bords) des pages que les registres DÉCLARENT — elles se lisent
    sous le droit des Registres (tout compte, jamais le visiteur).

    Dérivés du registre des registres (2026-11-08, reste n°5 de l'audit de sécurité, décision de
    Fabien : « en lecture seule pour les comptes connectés, en écriture pour les administrateurs ») :
    seules quatre adresses étaient rattachées ici à la main, et `/common/sources/` (adresses et
    ports internes), `/common/backends/`, `/common/skills/`, `/common/licenses/`, `/common/apps/`…
    se lisaient sans compte. Un registre de demain est couvert sans ligne de plus. La page d'un
    registre qui est celle d'une APP (`/media-library/`) suit l'app : `PATH_APP_MAP` passe avant."""
    return _registry_pages()[0]


def account_page_prefixes() -> list:
    """Parmi elles, les pages où un compte règle ce qui est À LUI (`Registry.account_page` — la
    page des briques, où chacun règle ses touches, 2026-11-15) : tout compte CONNECTÉ les lit,
    quelle que soit la politique d'accès des Registres ; le visiteur jamais (`visitor_refusal`
    les juge comme les autres pages des registres)."""
    return _registry_pages()[1]


def _registry_pages() -> tuple:
    global _REGISTRY_PAGES
    if _REGISTRY_PAGES is None:
        from django.urls import NoReverseMatch, reverse
        from wama.common.registries import REGISTRIES
        pages, own = set(), set()
        for registry in REGISTRIES.values():
            if not registry.url_name:
                continue
            try:
                path = reverse(registry.url_name).strip('/')
            except NoReverseMatch:
                continue
            pages.add(path)
            if registry.account_page:
                own.add(path)
        if not pages:
            return [], []              # registres pas encore chargés : rien à retenir
        _REGISTRY_PAGES = (sorted(pages), sorted(own))
    return _REGISTRY_PAGES


# ── Services du SUBSTRAT logés sous le préfixe d'une app ────────────────────────────────
#
# Une app peut héberger des routes qui ne LUI appartiennent pas : le catalogue de modèles est
# monté sous `/model-manager/`, mais l'UI de SIX apps en dépend (descriptif sous le select,
# filtrage voix/langues, options tirées du catalogue — briques communes `wama-model-help.js`,
# `wama-model-caps.js`, `wama-params.js`). Les gater comme des pages du model_manager rendait
# ces mécanismes MUETS pour tout utilisateur n'ayant pas droit à cette app — c'est-à-dire pour
# tout le monde sauf les admins.
#
# ⚠ Mesuré le 2026-09-01 avant d'écrire cette exemption, et c'est ce qui la rend SÛRE : sur les
# **53 routes API** du model_manager, **zéro route mutante ne tient par la seule garde d'app** —
# installation, suppression, prospection, sauvegarde, nettoyage GPU portent TOUTES leur propre
# `is_admin_or_dev`. Exempter le préfixe API ne change donc l'accès effectif que des deux seules
# routes en « login seul », qui sont précisément les deux lectures du catalogue.
#
# 🔴 Le critère n'est PAS « c'est une API » — ce serait ouvrir les API des autres apps, dont la
# garde d'app est la seule protection. Le critère est : *cette route sert-elle l'UI d'AUTRES
# apps ?* Une entrée ici se justifie par ce test, et par l'audit des gardes propres ci-dessus.
#
# Décision de Fabien (2026-09-01) : « seul l'accès au TEMPLATE doit être restreint, pas le
# fonctionnement du model manager ». Un cadrillage complet des permissions reste à faire — la
# construction est là, les règles ne sont pas abouties.
ROUTES_SUBSTRAT = (
    'model-manager/api',
)


def _substrate_route(path) -> bool:
    """Le chemin est-il un service du substrat logé sous le préfixe d'une app (`ROUTES_SUBSTRAT`) ?"""
    p = path.strip('/')
    return any(p == prefix or p.startswith(prefix + '/') for prefix in ROUTES_SUBSTRAT)


def app_id_for_path(path):
    """app_id gardé correspondant à un chemin de requête, ou None.

    `None` signifie « ce chemin n'est pas gardé par l'accès à une app » — ce qui vaut pour un
    chemin hors app comme pour un service du substrat logé sous le préfixe d'une app
    (cf. `ROUTES_SUBSTRAT`).
    """
    if _substrate_route(path):
        return None
    p = path.strip('/')
    for prefix, app_id in PATH_APP_MAP:
        if p == prefix or p.startswith(prefix + '/'):
            return app_id
    for prefix in registry_page_prefixes():
        if p == prefix or p.startswith(prefix + '/'):
            return 'registries'
    seg = p.split('/', 1)[0]
    return seg if seg in DEFAULT_APP_ACCESS else None


def unguarded_routes(app_id) -> list:
    """Les routes MONTÉES de l'app (son espace de noms, lu à son `url_name` du catalogue) que
    `AppAccessMiddleware` ne juge pas pour elle : `[(chemin d'exemple, app résolue)]`, vide quand
    toutes le sont. Un service du substrat exempté par déclaration (`ROUTES_SUBSTRAT`) n'y figure
    pas. C'est ce qui rend la garde centrale SUFFISANTE — et ce qui a retiré le décorateur de vue
    `app_access`, qui redisait la même décision sur une à sept vues par app (R215, 2026-11-05).
    `None` si l'app n'a pas de routes à elle (aucun espace de noms monté)."""
    import re
    from django.urls import URLResolver, get_resolver
    from wama.common.app_registry import APP_CATALOG
    url_name = (APP_CATALOG.get(app_id) or {}).get('url_name') or ''
    namespace = url_name.split(':', 1)[0] if ':' in url_name else None
    if not namespace:
        return None
    sample = {'int': '1', 'path': 'a/b', 'uuid': '00000000-0000-0000-0000-000000000000'}

    def walk(patterns, prefix, ns):
        for p in patterns:
            route = str(p.pattern).lstrip('^').rstrip('$')
            if isinstance(p, URLResolver):
                yield from walk(p.url_patterns, prefix + route, p.namespace or ns)
            elif ns == namespace:
                yield '/' + re.sub(r'<(?:(\w+):)?\w+>', lambda m: sample.get(m.group(1), 'x'),
                                   prefix + route)

    paths = list(walk(get_resolver().url_patterns, '', None))
    if not paths:
        return None
    return [(path, app_id_for_path(path)) for path in paths
            if app_id_for_path(path) != app_id and not _substrate_route(path)]


def _registry_gestures_route(path) -> bool:
    """`path` adresse-t-il les gestes COMMUNS d'une famille (`common:registry_gestures`) ? Logée
    sous `/common/registries/`, cette route serait jugée par la politique des Registres ; les
    gestes sont universels (Fabien, 2026-12-13) : aucune page n'en décide, comme pour les routes
    du retrait d'un partage et de la demande de promotion, qu'aucun droit d'app ne juge. Ce qui
    décide : ce que le compte voit et les règles de l'élément (`views.family_gestures`)."""
    from django.urls import Resolver404, resolve
    try:
        match = resolve('/' + path.strip('/') + '/')
    except Resolver404:
        return False
    return match.view_name == 'common:registry_gestures'


def refused_app(user, path, allowed_apps=None):
    """L'app gardée que `path` désigne et que `user` (connecté) n'a PAS le droit d'ouvrir, sinon
    None. Ce que `AppAccessMiddleware` refuse à un compte, dit une fois pour lui et pour
    l'assistant (`can_open_page`). `allowed_apps` : la lecture groupée `accessible_apps` déjà
    faite par l'appelant (le menu) — même décision, sans une requête par page."""
    app_id = app_id_for_path(path)
    if not app_id:
        return None
    # Une page des registres où le compte règle ce qui est à LUI : tout compte connecté la lit.
    if app_id == 'registries':
        p = path.strip('/')
        if any(p == prefix or p.startswith(prefix + '/') for prefix in account_page_prefixes()):
            return None
        # Les gestes communs d'une famille ne dépendent d'aucune page (2026-12-13). Le 2026-12-07,
        # ils se jugeaient sur la page de leur registre : Partager / Retirer rendaient 403 au compte
        # que la page « Agencements » acceptait, et l'assistant refusait les mêmes gestes.
        if _registry_gestures_route(path):
            return None
    allowed = (app_id in allowed_apps) if allowed_apps is not None else accessible(user, 'app', app_id)
    return None if allowed else app_id


def can_open_page(user, access, path, allowed_apps=None) -> bool:
    """`user` peut-il ouvrir la page servie à `path` ? La MÊME décision que la requête réelle,
    dans l'ordre où elle est prise (2026-10-14, pages du compte) :
      1. le middleware d'accès — chemin fermé au visiteur (`middleware.visitor_refusal`), puis,
         pour un compte, la politique de l'app du chemin (`refused_app`) ;
      2. le décorateur de la vue, que la page DÉCLARE (`app_registry.ACCOUNT_PAGE_ACCESS`) :
         `public`, `account` (`login_required`), `admin` (`accounts.views.is_admin`, le
         prédicat de `admin_required`).
    Une page peut montrer moins selon le rôle (la documentation, les sources) : c'est la page
    qui filtre, l'ouvrir reste permis. `tests_account_pages` confronte cette décision à la
    réponse de chaque vue déclarée."""
    from wama.accounts.middleware import visitor_refusal
    authenticated = bool(user is not None and getattr(user, 'is_authenticated', False))
    if visitor_refusal(user, path):
        return False
    if authenticated and refused_app(user, path, allowed_apps):
        return False
    if access == 'public':
        return True
    if access == 'account':
        return authenticated
    if access == 'developer':                 # une BRIQUE d'une page (`app_registry.BRICK_ACCESS`), jamais une page
        return is_developer(user)
    if access == 'admin':
        from wama.accounts.views import is_admin
        return authenticated and is_admin(user)
    raise ValueError(f"accès de page inconnu : {access!r}")


def tool_accessible(user, tool_name):
    """
    Un user peut-il exécuter cet outil `tool_api` ? MÊME décision que `accessible()` : la
    surface outils (assistant IA, API REST v1, runner studio) est gardée comme la navigation.

    Sans ce point d'application, un token d'API contourne intégralement tier + rôles : les
    vues d'app sont gardées par AppAccessMiddleware, mais `/api/v1/tools/run/` ne l'est pas
    (`app_id_for_path('/api/v1/…')` → None, et l'auth DRF par token arrive APRÈS le middleware).

    Outil transverse (app None) → autorisé : l'ownership reste porté par `tool_api` (filtres
    `user=user` sur les querysets), qui est une garantie orthogonale au gating d'app.

    La correspondance outil→app vit dans `tool_api` (le pivot possède sa convention de
    nommage) ; ce module ne garde que la DÉCISION.
    """
    from wama.tool_api import app_id_for_tool
    app_id = app_id_for_tool(tool_name)
    return not reserved_from(user, tool_name) and (app_id is None or accessible(user, 'app', app_id))


#: À qui un outil se RÉSERVE (`tool_declarations.reserved_to`) : le prédicat, et la phrase du refus.
RESERVED_TO = {
    'administrator': (lambda user: is_admin_tier(user), "Outil réservé aux administrateurs."),
    'developer': (lambda user: is_developer(user), "Outil réservé aux développeurs et administrateurs."),
    'registries': (lambda user: can_manage_registries(user), "Gérer les modèles et les librairies est réservé aux développeurs."),
}


def reserved_from(user, tool_name) -> str:
    """Pourquoi cet outil est fermé au NIVEAU de `user`, '' s'il ne l'est pas — quelle que soit l'app qui le garde."""
    from wama.tool_api import TOOL_REGISTRY
    allows, refusal = RESERVED_TO.get(getattr(TOOL_REGISTRY.get(tool_name), 'wama_reserved_to', ''), (None, ''))
    return '' if allows is None or allows(user) else refusal


def open_by_received(user, app_id, change: bool, kwargs, model=None) -> bool:
    """Cette requête, vers une app FERMÉE à `user`, vise-t-elle ce qu'on y a partagé avec lui ? (2026-12-30, *« la
    surcharge des droits sur le cas spécifique que le partage permet »*.) Une adresse qui porte un numéro : celui d'un
    élément reçu, que le mode du partage permet de changer si la requête le fait (`change`). Une lecture sans numéro :
    la page de l'app, qui ne montre que ce qu'il peut voir. Une écriture sans numéro (déposer, tout lancer) : jamais,
    l'app elle-même lui reste fermée."""
    from wama.accounts.app_access import opens_received
    kwargs = kwargs or {}
    # L'élément se dit `pk` ; ce qui l'accompagne (un rang, un numéro de version) est à la vue de le juger.
    named = [kwargs['pk']] if str(kwargs.get('pk', '')).isdigit() else kwargs.values()
    ids = {int(v) for v in named if str(v).isdigit()}
    return opens_received(user, app_id, ids or None, change=change, model=model if ids else None)


# ── LE RÔLE DU COMPTE : UNE source, le NIVEAU du profil (décision de Fabien, 2026-10-21) ─────────
# Trois sources décidaient d'« administrateur » ou de « développeur » : le niveau du profil
# (`UserProfile.account_tier`), les drapeaux Django (`is_superuser`, `is_staff`) et les groupes
# hérités `admin` / `dev` / `user` de la migration `accounts/0002`. Rien ne les tenait d'accord
# (mesuré : un compte du groupe `dev` au niveau « utilisateur », deux développeurs sans groupe).
# Désormais :
#   • le NIVEAU décide, lu par `user_tier` (un superutilisateur y est compté administrateur : un
#     compte créé par `createsuperuser` n'a pas encore de profil) ;
#   • les DRAPEAUX en sont la conséquence, posés par le seul écrivain du niveau
#     (`set_account_tier` : administrateur ⇒ `is_staff` + `is_superuser`, sinon ni l'un ni
#     l'autre) — ils n'ouvrent plus que le site d'administration Django, rien dans WAMA ;
#   • les groupes `admin` / `dev` / `user` sont retirés (`manage.py align_account_tiers`) ; ils
#     ne portaient aucune permission. Les rôles MÉTIER `role:*` (axe B) ne sont pas concernés.
# Deux prédicats, deux gestes : `is_admin_tier` (valider, modérer, gérer les comptes) et
# `is_developer` (gérer les registres, les outils de développement).


def can_manage_registries(user):
    """GÉRER un registre — l'actualiser, et pour le registre des modèles : installer, supprimer,
    prospecter, libérer la carte. DOMICILE UNIQUE (2026-10-13, décision de Fabien : le model
    manager est un registre, aligné sur les autres). Les LIRE relève du droit d'accès `registries`.

    Le PROFIL décide (développeur ou administrateur, superutilisateur compris), jamais les
    Groups hérités 'dev'/'admin' de la migration `accounts/0002` : c'était le second barème
    retiré du model manager le 27/08 (`tests_access_points.ModelManagerGardeUniqueTests`).
    Même décision que `is_developer` depuis le 2026-10-21 : ce nom dit le GESTE gardé.
    """
    return is_developer(user)


def is_developer(user):
    """
    Développeur ou administrateur — DOMICILE UNIQUE du prédicat (2026-09-15).

    Le NIVEAU du profil seul décide (`BYPASS_TIERS`, lu par `user_tier`, superutilisateur
    compris) — décision de Fabien du 2026-10-21. Il réunissait jusque-là le niveau et les GROUPES
    Django `dev` / `admin` / `developpeur`, qui sont retirés (`align_account_tiers`).
    Consommateurs : l'abonnement Claude Code (`claude_code.subscription_allowed`), les outils MCP
    de développement (`common/services/dev_tools.py`), la gestion des registres.

    ⚠ DÉFAUT CORRIGÉ en l'extrayant de `subscription_allowed` : sa branche tier lisait
    `profile.tier`, un attribut qui N'EXISTE PAS — le champ est `account_tier`
    (`accounts/models.py:116`). Un compte promu développeur PAR SON TIER, sans groupe, était donc
    refusé en silence, et aucun test ne le voyait : ils ne construisaient que des groupes.
    """
    if user is None or not getattr(user, 'is_authenticated', False):
        return False
    return user_tier(user) in BYPASS_TIERS


def all_gated_apps():
    """Ensemble des app_ids soumis au contrôle d'accès (pour calculer accessible_apps)."""
    return set(DEFAULT_APP_ACCESS.keys())


def tier_rank(tier):
    try:
        return TIER_ORDER.index(tier)
    except ValueError:
        return 0


def user_tier(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return 'anonymous'
    if getattr(user, 'is_superuser', False):
        return 'admin'
    prof = getattr(user, 'profile', None)
    return getattr(prof, 'account_tier', 'utilisateur') or 'utilisateur'


def is_admin_tier(user):
    """Le compte est-il ADMINISTRATEUR ? Le NIVEAU du profil, superutilisateur compris.

    LA définition de WAMA depuis le 2026-10-21 (décision de Fabien). Les trois définitions qui
    coexistaient (groupe `admin`, drapeau `is_staff`, niveau) n'en font plus qu'une : les vues de
    gestion des comptes, la modération, la validation, la promotion, les contournements « admin »
    et les registres réservés lisent ce prédicat."""
    return user_tier(user) == 'admin'


def administrators(like=None) -> list:
    """Les comptes ACTIFS administrateurs, ceux qu'on prévient d'une demande à trancher.

    Eux seuls la tranchent (un compte à valider, une promotion). Une lecture, pour toutes les
    demandes. `like` : l'auteur de la demande — seuls les administrateurs de la MÊME sorte de compte
    (`account_kind`) sont rendus : la demande d'un compte de test (un geste nocturne) ne dérange pas
    une personne, et inversement (2026-12-24, le scénario `converter.erase_shared` prévenait les vrais
    administrateurs)."""
    from django.contrib.auth import get_user_model
    kind = account_kind(like) if like is not None else None
    return [u for u in get_user_model().objects.filter(is_active=True).select_related('profile')
            if is_admin_tier(u) and (kind is None or account_kind(u) == kind)]


def unit_managers(unit, but=None) -> list:
    """Les responsables ACTIFS de `unit` (`OrgUnit`) — les comptes qui la déclarent
    (`UserProfile.managed_unit_codes`), sinon ceux de l'unité parente la plus proche : un laboratoire
    répond pour une équipe qui n'a pas de responsable. `but` : un compte qui ne répond plus (il part)."""
    from django.contrib.auth import get_user_model
    for node in reversed(unit.ancestors(include_self=True)):
        found = list(get_user_model().objects.filter(
            is_active=True, profile__managed_unit_codes__contains=[node.qualified_code])
            .exclude(pk=getattr(but, 'pk', None)).order_by('username'))
        if found:
            return found
    return []


def set_managed_units(account, values) -> list:
    """Pose les unités dont `account` est RESPONSABLE (marche M3) : `values`, des codes qualifiés ou
    nus (`OrgUnit.resolve_qualified`). Rend les codes qualifiés posés ; lève `ValueError` sur une unité
    inconnue, sans rien écrire. LE seul écrivain : la modale de la gestion des comptes
    (`views.user_edit`) et l'outil de l'assistant (`tool_api.set_account_managed_units`)."""
    from wama.common.models import OrgUnit
    from .models import UserProfile
    codes = []
    for value in values or []:
        unit = OrgUnit.resolve_qualified(str(value).strip())
        if unit is None:
            raise ValueError(f"unité inconnue : {value}")
        if unit.qualified_code not in codes:
            codes.append(unit.qualified_code)
    profile, _created = UserProfile.objects.get_or_create(user=account)
    profile.managed_unit_codes = codes
    profile.save(update_fields=['managed_unit_codes'])
    return codes


def project_managers(project) -> list:
    """Les responsables ACTIFS d'un projet : son responsable (`Project.lead`) et ses membres de rôle
    `lead` (`ProjectMembership`) — ce que le projet porte déjà."""
    people = ([project.lead] if project.lead_id else []) + [
        m.user for m in project.memberships.filter(role='lead').select_related('user')]
    seen, out = set(), []
    for person in people:
        if person.is_active and person.pk not in seen:
            seen.add(person.pk)
            out.append(person)
    return out


def level_managers(obj, like=None) -> tuple[list, bool]:
    """Ceux qui répondent AU NOM DU NIVEAU auquel `obj` est partagé (marche M3, 2026-12-23) : ses
    responsables — d'une unité (et, à défaut, de ses parentes), d'un projet —, sinon les
    administrateurs (un partage public n'a pas d'autre responsable). Rend `(comptes, responsables)`,
    le booléen vrai quand ce sont des responsables du niveau. `like` : l'auteur de la demande — les
    administrateurs de repli sont de sa sorte de compte (`administrators(like=…)`, 2026-12-24)."""
    from wama.common.models import OrgUnit, Project, ScopedVisibility, scope_ids
    visibility = getattr(obj, 'visibility', ScopedVisibility.VIS_PRIVATE)
    unit_id, project_id = scope_ids(obj)
    managers = []
    if visibility == ScopedVisibility.VIS_UNIT and unit_id:
        unit = OrgUnit.objects.filter(pk=unit_id).first()
        managers = unit_managers(unit) if unit is not None else []
    elif visibility == ScopedVisibility.VIS_PROJECT and project_id:
        project = Project.objects.filter(pk=project_id).first()
        managers = project_managers(project) if project is not None else []
    return (managers, True) if managers else (administrators(like=like), False)


def set_account_tier(user, tier: str):
    """Le SEUL écrivain du niveau d'un compte, drapeaux Django compris ; rend le niveau posé.

    Pose le profil, puis les drapeaux qui en découlent (administrateur ⇒ `is_staff` +
    `is_superuser`, sinon ni l'un ni l'autre) — ils n'ouvrent que le site d'administration
    Django."""
    from .models import UserProfile
    if tier not in dict(TIER_CHOICES):
        raise ValueError(f"niveau inconnu : {tier!r}")
    # Le profil DÉJÀ chargé sur le compte, s'il l'est : l'objet que tient l'appelant suit alors
    # le niveau posé (une copie relue à part le laisserait sur l'ancien).
    try:
        profile = user.profile
    except UserProfile.DoesNotExist:
        profile = UserProfile.objects.create(user=user)
    if profile.account_tier != tier:
        profile.account_tier = tier
        profile.save(update_fields=['account_tier'])
    admin = tier == 'admin'
    if (user.is_staff, user.is_superuser) != (admin, admin):
        user.is_staff = user.is_superuser = admin
        user.save(update_fields=['is_staff', 'is_superuser'])
    return tier


def user_roles(user):
    """Ensemble des clés de rôles métier d'un user (depuis ses Groups 'role:*')."""
    if not user or not getattr(user, 'is_authenticated', False):
        return set()
    out = set()
    for g in user.groups.all():
        if g.name.startswith(GROUP_PREFIX):
            out.add(g.name[len(GROUP_PREFIX):])
    return out


def _all_policies():
    """Toutes les politiques en base, {app_id: AppAccessPolicy} — DEUX requêtes pour une liste
    d'apps, au lieu de deux PAR app (le menu en évaluait 26 par page, 2026-10-02). None si la
    base ne répond pas : chaque app retombe alors sur sa lecture unitaire."""
    try:
        from wama.accounts.models import AppAccessPolicy
        return {p.app_id: p for p in AppAccessPolicy.objects.prefetch_related('roles')}
    except Exception:
        return None


def _policy_for(app_id, policies=None):
    """Politique effective d'une app : DB (AppAccessPolicy) sinon DEFAULT_APP_ACCESS sinon commune.
    `policies` : lecture groupée (`_all_policies`) déjà faite par l'appelant."""
    if policies is not None:
        p = policies.get(app_id)
    else:
        try:
            from wama.accounts.models import AppAccessPolicy
            p = AppAccessPolicy.objects.filter(app_id=app_id).prefetch_related('roles').first()
        except Exception:
            p = None
    if p is not None:
        return {
            'roles': {g.name[len(GROUP_PREFIX):] for g in p.roles.all() if g.name.startswith(GROUP_PREFIX)},
            'min_tier': p.min_tier or None,
        }
    d = DEFAULT_APP_ACCESS.get(app_id, {})
    return {'roles': set(d.get('roles', [])), 'min_tier': d.get('min_tier')}


def accessible(user, kind, element_id):
    """
    Un user peut-il accéder à cet élément ? Point UNIQUE de décision (nav, vues, studio, outils).

    `kind` ∈ `KIND_DECISION` (app | model | library | function | skill | rag_scope). La famille
    `app` se décide ici par sa politique ; une famille « provenance » (`model`, `function`,
    `skill`) par la
    portée de l'élément sur la ligne de son registre, ou par l'app qui déclare un élément du
    code ; les autres déclarent leur mécanisme et renvoient
    True. Un `kind` inconnu LÈVE — cf. le commentaire de `KIND_DECISION`.
    """
    decideur = KIND_DECISION.get(kind)
    if decideur is None:
        raise ValueError(
            f"accessible() : famille d'élément inconnue « {kind} ». "
            f"Familles déclarées : {', '.join(sorted(KIND_DECISION))}. "
            f"(Signature depuis S2 : accessible(user, kind, element_id).)"
        )
    if decideur == 'provenance':
        return _provenance_accessible(user, kind, element_id)
    if decideur != 'ici':
        return True
    return _app_accessible(user, element_id)


def _provenance_accessible(user, kind, element_id):
    """L'élément est-il VISIBLE de `user` ? Lu sur la ligne qui le porte, celle que son registre
    déclare (`owner_model`, nommée par `owner_key`), avec le filtre commun des catalogues
    (`catalogue_visible_q` : système, publics, les siens, sa portée ; tout pour l'admin).

    Un élément SANS ligne est du code : il n'a pas d'auteur à lui, il suit l'app qui le déclare
    (`Registry.element_app` — système dans une app réelle, à son créateur dans une jumelle), et
    rien ne le restreint quand le registre n'en nomme aucune. Un élément privé d'utilisateur a
    toujours sa ligne, puisque c'est elle qui porte son auteur."""
    from wama.common.models import catalogue_visible_q
    from wama.common.registries import carried_rows, declared_in_code, declaring_app
    rows = carried_rows(element_id, access_kind=kind)
    if rows is None:
        raise ValueError(f"accessible() : la famille « {kind} » se décide par la provenance, "
                         f"mais aucun registre ne nomme la ligne qui la porte")
    if rows.exists():
        if rows.filter(catalogue_visible_q(user, model=rows.model)).exists():
            return True
        # Le skill privé d'un autre compte porte le nom du fichier système qu'il remplace pour
        # son auteur : il ne retire pas ce fichier aux autres (`Registry.in_code`).
        if not declared_in_code(element_id, access_kind=kind):
            return False
    app = declaring_app(element_id, access_kind=kind)
    return not app or accessible(user, 'app', app)


def _app_accessible(user, app_id, policies=None, sandbox=None):
    """
    Décision pour la famille `app` : ce que la politique ouvre, OU ce qu'un PARTAGE ouvre.

    Un partage (`AccessGrant`, dans un des modes de `sharing.SHARE_MODES`) ouvre CETTE app à la personne qui le
    reçoit, quel que soit son niveau ou son métier (décision de Fabien, 2026-12-30 : *« la surcharge des droits sur le cas
    spécifique que le partage permet »* ; c'est l'« accès sans rôle » de `PROFILES_PERMISSIONS §8.7`). Ce qu'elle
    peut y faire se lit au mode (`app_access.can_develop`, `can_fork`).
    `policies` / `sandbox` : lectures GROUPÉES faites par `accessible_apps` (même décision) —
    `sandbox` = `(propriétaires, apps partagées)` d'`app_access.sandbox_facts`.
    """
    from wama.accounts import app_access
    owners, granted = sandbox if sandbox is not None else (app_access.sandbox_owners(), None)
    if _app_open_by_policy(user, app_id, policies, owners):
        return True
    return app_id in (app_access.granted_apps(user) if granted is None else granted)


def _app_open_by_policy(user, app_id, policies, owners) -> bool:
    """L'app sans aucun partage : bac à sable → min_tier → bypass dev/admin → visiteur (jamais) → app commune
    → intersection rôles."""
    # Le BAC À SABLE a UNE règle, partout — pages, menu, assistant, API, MCP, Studio (décisions de
    # Fabien, 2026-11-02) : un administrateur voit toutes ses apps ; un DÉVELOPPEUR, celles qu'il
    # a créées ; toute personne, sa propre version d'une app partagée en modification. Avant
    # la politique de l'app : une politique éditée en base ne l'élargit pas. Remplace la
    # dérogation du 2026-09-03 (le créateur y entrait quel que soit son niveau, R202).
    from wama.accounts import app_access
    if app_id in owners:
        return app_access.sandbox_decision(user, app_id, owners, {})
    pol = _policy_for(app_id, policies)
    tier = user_tier(user)
    if pol['min_tier'] and tier_rank(tier) < tier_rank(pol['min_tier']):
        return False
    if tier in BYPASS_TIERS:
        return True
    if tier == 'anonymous':
        return False
    if not pol['roles']:           # app commune
        return True
    return bool(pol['roles'] & user_roles(user))


def accessible_apps(user, app_ids):
    """Sous-ensemble d'app_ids accessibles à user (préserve l'ordre).

    MÊME décision que `accessible(user, 'app', …)` app par app, mais les politiques et les
    faits du bac à sable se lisent UNE fois pour la liste (2026-10-02 : le menu de chaque
    page faisait 52 requêtes et 26 lectures du registre des bacs à sable)."""
    from wama.accounts import app_access
    app_ids = list(app_ids)
    if KIND_DECISION.get('app') != 'ici':
        return [a for a in app_ids if accessible(user, 'app', a)]
    policies = _all_policies()
    owners = app_access.sandbox_owners()
    allowed = {a for a in dict.fromkeys(app_ids) if _app_open_by_policy(user, a, policies, owners)}
    if set(app_ids) - allowed:                  # les partages ne se lisent que s'il reste une app fermée
        allowed |= set(app_access.granted_apps(user))
    return [a for a in app_ids if a in allowed]


def accessible_tools(user, tool_names):
    """Sous-ensemble des outils `tool_api` que `user` peut exécuter (préserve l'ordre) — la
    décision de `tool_accessible`, outil par outil, mais les apps qui les gardent se décident UNE
    fois pour la liste (`accessible_apps`).

    LA lecture de tout ce qui ANNONCE des outils (2026-11-18, `WAMA_HARNESS §9`, B0) : le tour de
    l'assistant, le serveur MCP, `/api/v1/tools/`. Un outil que la porte refuserait n'est pas
    annoncé — un administrateur a tout, un compte n'a que ses apps. Avant, le MCP et l'API v1
    filtraient chacun par leur boucle, et la liste du prompt de l'assistant ne filtrait rien."""
    from wama.tool_api import app_id_for_tool
    names = list(tool_names)
    gates = {name: app_id_for_tool(name) for name in names}
    allowed = set(accessible_apps(user, sorted({g for g in gates.values() if g})))
    return [name for name in names if (gates[name] is None or gates[name] in allowed) and not reserved_from(user, name)]


class _CaseUser:
    """Compte FICTIF (tier + rôles) passé à `accessible()` pour énumérer les cas d'accès.

    Il n'offre que ce que lisent `user_tier()`/`user_roles()` : décider à sa place recopierait
    `_app_accessible()`, et deux barèmes pour une même question ne restent d'accord que par chance.
    """
    is_authenticated = True
    is_superuser = False
    username = ''

    class _Groups:
        def __init__(self, names):
            self._names = names

        def all(self):
            from types import SimpleNamespace
            return [SimpleNamespace(name=n) for n in self._names]

    def __init__(self, tier, roles):
        from types import SimpleNamespace
        self.profile = SimpleNamespace(account_tier=tier)
        self.groups = self._Groups([GROUP_PREFIX + r for r in roles])


def presented_apps():
    """Les outils que MONTRENT les vues des droits (scène de la présentation, constellation des
    utilisateurs) : ceux que décide le contrôle d'accès, sans les jumelles de bac à sable —
    dev-only par contrat, elles doubleraient leur app source. Rangés par MONDE déclaré, dans
    l'ordre des sections du menu (2026-10-13), puis par groupe."""
    from wama.common.app_registry import WORLD_SECTIONS, app_world

    def world_rank(a):
        return (WORLD_SECTIONS.get(app_world(a)) or {}).get('order', 99)
    return sorted((a for a in all_gated_apps() if app_group(a) != 'Bac à sable'),
                  key=lambda a: (world_rank(a), APP_GROUP_ORDER.index(app_group(a))
                                 if app_group(a) in APP_GROUP_ORDER else 99, a))


def access_cases():
    """Tous les cas du modèle d'accès : chaque tier × chaque combinaison de rôles × chaque app.

    Décision rendue par `accessible()` sur la politique EFFECTIVE (base, sinon seed) — c'est ce
    que montre la présentation (visualisation 3D des droits). Renvoie aussi le nombre de
    comportements DISTINCTS : les tiers qui contournent le gating rendent la même ligne quelles
    que soient les rôles, si bien que les configurations se replient sur bien moins de cas réels.
    """
    from itertools import combinations
    role_keys = list(ROLES)
    role_sets = [list(c) for n in range(len(role_keys) + 1) for c in combinations(role_keys, n)]
    from wama.common.app_registry import WORLD_SECTIONS, app_identity, app_world
    apps = presented_apps()
    policies = {a: _policy_for(a) for a in apps}
    matrix, distinct = [], set()
    for tier in TIER_ORDER:
        rows = []
        for roles in role_sets:
            row = [accessible(_CaseUser(tier, roles), 'app', a) for a in apps]
            rows.append(row)
            distinct.add(tuple(row))
        matrix.append(rows)
    return {
        'tiers': [{'key': k, 'label': l} for k, l in TIER_CHOICES],
        'roles': [{'key': k, 'label': ROLES[k], 'help': ROLE_DESCRIPTIONS.get(k, '')} for k in role_keys],
        'role_sets': role_sets,
        # `label` : l'identité commune d'une app (catalogue, surface ou outil sans page).
        'apps': [{'id': a, 'label': app_identity(a)['label'], 'group': app_group(a), 'world': app_world(a),
                  'roles': sorted(policies[a]['roles']), 'min_tier': policies[a]['min_tier']} for a in apps],
        'matrix': matrix,
        # Libellé de chaque monde : celui des sections du menu, jamais redit côté scène.
        'worlds': {w: s['label'] for w, s in WORLD_SECTIONS.items()},
        'configurations': len(TIER_ORDER) * len(role_sets),
        'distinct_rows': len(distinct),
    }
