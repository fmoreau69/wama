from django.apps import AppConfig


class AccountsConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "wama.accounts"
    #: La criticité de SA suite de tests dans le planificateur des tests automatiques
    #: (`common/nightly_suite.register_scenarios`, `WAMA_VERIFICATION §12.4`, 2026-12-15) : elle garde
    #: les droits, les limites qui effacent et la modération des comptes — critique, chaque nuit.
    nightly_criticality = 'critical'

    def ready(self):
        import logging
        # Remontée de l'appartenance organisationnelle (SUPANN) du LDAP au profil.
        try:
            from . import ldap  # noqa: F401  (connecte les signaux)
        except Exception:
            logging.getLogger(__name__).warning('accounts.ldap non chargé', exc_info=True)
        # Modération des nouveaux comptes + journal d'accès.
        try:
            from . import moderation  # noqa: F401
        except Exception:
            logging.getLogger(__name__).warning('accounts.moderation non chargé', exc_info=True)
        # Ses pages du menu du compte (2026-10-14) : le menu en est GÉNÉRÉ et l'assistant y
        # emmène. `access` = le décorateur de la vue (`login_required`, `admin_required`).
        from wama.common.app_registry import register_account_page, register_opened_page
        from wama.common.utils.volet import CATALOG_BRICKS, catalog_bricks
        settings_page = ('catalog_header', 'catalog_intro', 'toolbar', 'settings_table')
        register_account_page('profile', section='mine', label='Mon profil', icon='fa-user-edit',
                              tone='primary', access='account', url_name='accounts:profile',
                              order=70, centre=(
                                  'catalog_header', 'profile_identity', 'profile_access', 'profile_directory',
                                  'profile_unit', 'profile_language', 'profile_measures', 'profile_look',
                                  'profile_preview', 'profile_notifications', 'profile_retention', 'profile_cloud',
                                  'profile_password'),
                              panel=('my_connections', 'api_token', 'search_engine'),
                              description="Votre compte : identité, langue, apparence (thème), "
                                          "usage des modèles distants, jeton d'API, rattachement.")
        register_account_page('connections', section='mine', label='Mes connexions', icon='fa-plug',
                              tone='info', access='account', url_name='accounts:connections',
                              order=65, adds=('folder', 'service'), centre=CATALOG_BRICKS,
                              description="Les services reliés à WAMA : clés d'API, dossiers "
                                          "distants, canaux de discussion.")
        from .connections import key_rows, register_family
        register_family('key', label="Clé d'API", order=10, rows=key_rows)
        register_account_page('users', section='admin', label='Utilisateurs', icon='fa-users-cog',
                              tone='warning', access='admin', url_name='accounts:user-management',
                              order=90, centre=catalog_bricks('bulk_actions'),
                              description="Gestion des comptes, de leurs profils et rôles, et "
                                          "des droits d'accès aux applications.")
        # Deux pages d'administration ouvertes depuis la gestion des comptes : l'assistant y emmène
        # et sait qu'on s'y trouve (2026-12-15, décision de Fabien). « Seuils et limites » a aussi
        # son entrée au sous-menu Admin depuis le 2026-12-23 (Fabien : elle porte de plus en plus de
        # réglages d'INSTANCE — tests automatiques, durée max d'un traitement —, la gestion des
        # comptes ne la justifiant plus que pour les limites par rôle, entité, projet et compte).
        # Libellés et icônes : ceux que l'utilisateur LIT (bouton de la gestion des comptes, titre de
        # la page) — « ouvre Seuils et limites » doit trouver la page (2026-12-16).
        register_account_page('app_access', section='admin', label='Accès aux applications',
                              icon='fa-table-cells-large', access='admin', menu=False,
                              url_name='accounts:app-access-matrix', order=91, centre=settings_page,
                              description="Le tableau app × rôle des droits d'accès, éditable.")
        register_account_page('usage_limits', section='admin', label='Seuils et limites',
                              icon='fa-gauge-high', access='admin',
                              url_name='accounts:usage-limits', order=92, centre=settings_page,
                              description="Les limites des comptes : la règle de tous, puis "
                                          "celles par rôle, entité, projet et compte ; et les "
                                          "réglages d'instance des tests automatiques.")
        # Ses pages hors menus, ouvertes depuis une autre (2026-12-30, `WAMA_VOLETS §3-ter`, étape ④).
        sheet = ('catalog_header', 'record_sheet')
        register_opened_page('accounts:user-page', label='Fiche de compte', access='account', icon='fa-user', centre=sheet)
        register_opened_page('accounts:user-edit', label='Modifier mon profil', access='account', icon='fa-user-edit',
                             parent='accounts:profile', centre=sheet)
        register_opened_page('accounts:app-access-page', label="Demande d'accès", access='account', icon='fa-hand',
                             parent='common:notifications', centre=sheet)
        register_opened_page('accounts:account-review', label="Revue d'un compte supprimé", access='account', icon='fa-box-archive',
                             parent='accounts:user-management', centre=catalog_bricks('bulk_actions'))
        register_opened_page('accounts:user-constellation', label='Constellation des utilisateurs', access='admin', icon='fa-circle-nodes',
                             parent='accounts:user-management')
        # Ce qui attend une décision dans son domaine (accès à une app, rôle métier) — poussé
        # au registre de la supervision (2026-12-02).
        from .supervision import register_kinds
        register_kinds()
        # Sa scène de proximité, montée par la brique commune des constellations.
        from .constellation import register_scene
        register_scene()
