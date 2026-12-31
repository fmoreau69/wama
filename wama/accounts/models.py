from django.contrib.auth.forms import AuthenticationForm
from django.contrib.auth.models import User
from django.db import models
from django.db.models.signals import post_save
from django.dispatch import receiver
from django import forms

from wama.common.tts.constants import LANGUAGE_CHOICES
from wama.common.utils.secret_crypto import EncryptedPersonalField, EncryptedTextField
from wama.accounts.permissions import TIER_CHOICES

#: L'IDENTITÉ d'un compte : ce que modifient son titulaire (`UserEdit`, « Modifier mon profil »)
#: et un administrateur depuis la page des utilisateurs (`user_edit`), et ce que l'annuaire
#: remplit (`directory.person_attributes`, dans l'ordre du réglage `AUTH_LDAP_USER_ATTR_MAP`).
IDENTITY_FIELDS = ('first_name', 'last_name', 'email')


class UserProfile(models.Model):
    """
    WAMA-wide user preferences (cross-app).
    (L'anonymizer avait sa propre table `UserSettings`, retirée le 2026-09-27.)
    """
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile')
    preferred_language = models.CharField(
        max_length=10,
        choices=LANGUAGE_CHOICES,
        default='fr',
        verbose_name='Langue préférée',
    )
    # Système d'unités d'AFFICHAGE (D27, WAMA_DATA_WORLD §10) — la donnée reste dans SON unité ;
    # cette préférence ne pilote que la conversion à la PRÉSENTATION (common/utils/units.py :
    # `display_unit(unit, profile.unit_system)`), jamais le stockage ni l'export par défaut.
    unit_system = models.CharField(
        max_length=10,
        choices=[('metric', 'Métrique (km, °C)'), ('imperial', 'Impérial (miles, °F)')],
        default='metric',
        verbose_name="Système d'unités",
    )
    #: Les deux dispositions, des files comme des registres (une liste, lue aussi par la route
    #: `layout_update`).
    LAYOUTS = [('list', 'Ligne'), ('grid', 'Mosaïque')]
    # Géométrie d'affichage des files (ligne = 1/rangée ; mosaïque = grille de cards hautes).
    card_layout = models.CharField(
        max_length=8,
        choices=LAYOUTS,
        default='list',
        verbose_name="Disposition des cards",
    )
    # La même géométrie pour les tuiles des REGISTRES (CARD_DESIGN §4bis, décision de Fabien du
    # 2026-12-08) : un seul mécanisme (l'outil `disposition`, `wama-queue.js`), seul le DÉFAUT
    # diffère — la mosaïque, l'affichage des registres jusqu'ici. Une préférence à part : celle des
    # files vaut `list` pour presque tous les comptes, et la partager aurait fait passer leurs
    # registres en ligne au premier chargement.
    registry_layout = models.CharField(
        max_length=8,
        choices=LAYOUTS,
        default='grid',
        db_default='grid',
        verbose_name="Disposition des registres",
    )
    # DESIGN de card — trois densités coexistantes (CARD_DESIGN §11.4, décision 2026-08-01).
    # Ce n'est PAS la disposition de la file (card_layout) ni la pile : c'est l'anatomie d'une
    # card. Les trois lisent la même source générée (schéma → chips) et ne diffèrent que par
    # leur mise en page — d'où trois feuilles de style, jamais un branchement côté serveur.
    # Refonte du 2026-09-28 (décision de Fabien, CARD_DESIGN §11.6bis) : l'ancien « Détaillé »
    # (v1) est retiré, la v3 prend son nom, et « Affiné » devient la v3 SANS aperçu. Les valeurs
    # STOCKÉES ne se renomment pas (v3 reste v3) ; l'ordre de la liste est celui du menu.
    CARD_DESIGNS = [
        ('v3', 'Détaillé — sections alignées, aperçu compris'),
        ('v3np', 'Affiné — le même, sans aperçu'),
        ('v2', 'Compact — une ligne par élément'),
        ('auto', "Adaptatif — selon la place et l'imbrication"),
    ]
    card_design = models.CharField(
        max_length=4, choices=CARD_DESIGNS, default='v3',
        verbose_name="Design des cards",
    )
    # Pile : MODIFICATEUR de la géométrie ci-dessus, pas une 3e valeur (CARD_DESIGN §11 v3.5).
    # Les cards se compressent selon leur distance à la card focalisée (46 px → 28 px →
    # lamelles) ; seule celle qui a le focus reste entière. C'est orthogonal au layout, d'où un
    # booléen séparé et non un choix supplémentaire de card_layout.
    card_stacked = models.BooleanField(
        default=False,
        verbose_name="Empiler les cards autour de la sélection",
    )
    # Combien de voisines restent LISIBLES de chaque côté de la card de premier plan (2026-12-09,
    # décision de Fabien : « 0 à 3, défaut 2 », dans un petit menu du bouton de pile). La card de
    # premier plan se borne à la hauteur de l'écran qui les laisse voir, son bas (l'aperçu) se
    # replie. Un réglage d'utilisateur (`common.UserAppSetting`, app `common`), pas un champ :
    # aucune migration — comme l'onglet d'arrivée (`navigation.LANDING_TAB_SETTING`).
    PILE_NEIGHBOURS_SETTING = 'pile_neighbours'
    PILE_NEIGHBOURS = (0, 1, 2, 3)
    PILE_NEIGHBOURS_DEFAULT = 2

    def pile_neighbours(self) -> int:
        """Les voisines lisibles choisies, bornées à `PILE_NEIGHBOURS` (une valeur hors liste, ou
        illisible, rend le défaut)."""
        from wama.common.utils.user_settings import get_user_app_setting
        value = get_user_app_setting(self.user, 'common', self.PILE_NEIGHBOURS_SETTING,
                                     self.PILE_NEIGHBOURS_DEFAULT)
        try:
            value = int(value)
        except (TypeError, ValueError):
            return self.PILE_NEIGHBOURS_DEFAULT
        return value if value in self.PILE_NEIGHBOURS else self.PILE_NEIGHBOURS_DEFAULT
    # Lecture auto de l'aperçu (audio/vidéo) dans l'inspecteur au clic d'une card.
    # Défaut OFF (opt-in) le temps de valider l'absence de lag ; à basculer ON ensuite.
    inspector_autoplay = models.BooleanField(
        default=False,
        verbose_name="Lecture auto de l'aperçu dans l'inspecteur",
    )
    # Enrichissement automatique des prompts génératifs ([[prompt_enrichment]]).
    # L'utilisateur n'a pas à connaître la chaîne qui tourne derrière son prompt : c'est ON par
    # défaut, comme dans un environnement conversationnel. Il garde la main (préférence + retour
    # à son prompt d'origine sur chaque card). Kill switch plateforme : env WAMA_PROMPT_ENRICH=0.
    prompt_enrich = models.BooleanField(
        default=True,
        verbose_name="Enrichir automatiquement mes prompts de génération",
    )
    # Usage des modèles CLOUD (ROADMAP §8d Phase 3, décision de Fabien du 2026-09-15). 100 % local
    # par DÉFAUT : le cloud est un choix explicite. Le niveau gouverne le tirage AUTOMATIQUE
    # (jamais / quand WAMA est saturé / normalement) ; le choix manuel dans l'app s'ouvre dès le
    # 2ᵉ niveau. Sans clé d'API personnelle utilisable, les niveaux 2 et 3 n'ouvrent rien.
    CLOUD_POLICIES = [
        ('local_only', '100 % local'),
        ('cloud_when_saturated', 'Cloud si WAMA est saturé'),
        ('cloud_allowed', 'Cloud autorisé'),
    ]
    cloud_policy = models.CharField(
        max_length=24, choices=CLOUD_POLICIES, default='local_only',
        verbose_name="Usage des modèles cloud",
    )
    # SECOND AXE du cloud (décision de Fabien, 2026-10-03) : `cloud_policy` dit QUAND WAMA peut
    # sortir du local, ces deux champs disent JUSQU'OÙ et À QUEL PRIX.
    #   • `cloud_hosting_max` — PLAFOND d'hébergement, sur l'échelle ordonnée
    #     `external_sources.HOSTING_SCALE` (privé < souverain < commercial < commercial qui garde
    #     ou réutilise les données). Vaut pour le tirage automatique ET pour le choix manuel :
    #     au-delà du plafond, rien ne part. Le dernier cran décide aussi de la règle de collecte
    #     envoyée au fournisseur (`data_reuse_accepted`, 2026-10-12).
    #     ⚠ AUCUN `choices=` : l'échelle a UN domicile (`external_sources`), et la figer ici
    #     ferait une migration à chaque niveau ajouté (même raison que `search_engine`).
    #   • `cloud_metered_auto` — le tirage AUTOMATIQUE peut-il retenir un modèle FACTURÉ À
    #     L'USAGE (`cost_tier == 'metered'`) ? Non par défaut : mesuré le 03/10, « cloud
    #     autorisé » + une clé d'API Anthropic faisaient choisir un modèle facturé au jeton à
    #     CHAQUE tour d'assistant, quel que soit le curseur. Le choix MANUEL reste ouvert :
    #     nommer un modèle payant est un consentement, le laisser tirer n'en est pas un.
    # `db_default` : la base remplit seule ces colonnes, donc le code EN SERVICE (pas encore
    # rechargé) continue de créer des profils après la migration.
    cloud_hosting_max = models.CharField(
        max_length=16, default='sovereign', db_default='sovereign',
        verbose_name="Hébergement cloud le plus lointain accepté",
    )
    cloud_metered_auto = models.BooleanField(
        default=False, db_default=False,
        verbose_name="Le choix automatique peut retenir un modèle facturé à l'usage",
    )
    # « Cloud si WAMA est saturé » (décision de Fabien, 2026-10-14, branché le 2026-12-14) : le
    # local d'abord ; le distant quand le modèle tiré ne tient pas tout de suite en VRAM ET que la
    # carte ne se libère pas dans CE délai (`cloud_models.local_is_saturated`). Défaut 0 : qui a
    # choisi ce niveau a accepté que ses données sortent, on ne le fait pas attendre. `db_default` :
    # la colonne est créée avant ce champ (migration 0044 appliquée d'abord).
    cloud_saturation_wait_min = models.PositiveSmallIntegerField(
        default=0, db_default=0,
        verbose_name="Attente acceptée avant le cloud quand WAMA est saturé (minutes)",
    )
    # TROISIÈME AXE (décision de Fabien, 2026-10-28) : ce qui arrive aux DONNÉES PERSONNELLES d'un
    # échange avant qu'il parte, par niveau d'hébergement — `{niveau: geste}`, gestes et DÉFAUTS
    # déclarés par la porte (`common/privacy/gate.GESTURES`, `DEFAULT_GESTURES`). Vide = les
    # défauts. Même raison qu'au plafond pour l'absence de `choices=` : l'échelle a un domicile.
    cloud_privacy = models.JSONField(
        default=dict, blank=True, db_default={},
        verbose_name="Données personnelles envoyées à un modèle distant",
    )
    # ── Moteur de recherche web de l'assistant (décision de Fabien, 2026-09-26) ────────
    # DEUX étages, comme partout : un défaut d'INSTANCE (`settings.WAMA_SEARCH_ENGINE`) et
    # cette préférence, qui le surcharge. Vide = « celui de l'instance » — et non « aucun » :
    # un champ vide doit vouloir dire l'inertie, jamais un refus.
    # ⚠ AUCUN `choices=` : les moteurs sont les sources `kind='recherche'` du registre commun
    # qui ont un adaptateur (`common/search_engines`). Les figer ici ferait deux inventaires
    # qui divergent — et une MIGRATION à chaque moteur ajouté, pour un choix d'affichage.
    search_engine = models.CharField(
        max_length=32, blank=True, default='',
        verbose_name="Moteur de recherche web",
        help_text="Vide = celui de l'instance. Un moteur à clé n'est proposé que si vous "
                  "avez posé la vôtre ci-dessous.",
    )
    # ── Niveaux du RAG (jalon 14, WAMA_MEMORY.md §7ter) ─────────────────────────────────
    # Le niveau auquel MES ajouts partent se choisit au GESTE, privé sans choix
    # (`memory.index.gesture_level`) : son défaut de profil, `rag_niveau_defaut`, est retiré le
    # 2026-12-08 (Fabien : « ok pour Privé par défaut », `REMOVAL_LEDGER R292`, colonne en deux temps).
    # (L'unité CIBLE du partage au labo, `rag_unite_defaut`, et la liste des rattachements,
    # `org_affiliations`, sont RETIRÉES le 2026-11-26 : une personne n'a qu'une unité, sa
    # principale — `REMOVAL_LEDGER R251`.)
    # Lire : trois états, pas deux — et c'est la raison du `null=True`.
    #   NULL  = l'utilisateur n'a jamais choisi ⇒ tous les niveaux qu'il a le droit de voir
    #           (comportement historique : on ne prive personne de son RAG par défaut) ;
    #   []    = il a explicitement décoché TOUT ⇒ ne rien rappeler. Fabien a nommé ce choix
    #           comme légitime ; il doit donc être REPRÉSENTABLE ;
    #   [..]  = la sélection.
    # ⚠ Un `default=list` aurait confondu les deux premiers et coupé le RAG de tous les profils
    # existants au déploiement — le vide n'est significatif que s'il se distingue de l'absence.
    rag_niveaux_rappel = models.JSONField(
        null=True, blank=True, default=None,
        verbose_name="Niveaux de RAG rappelés par défaut",
        help_text="NULL = tous ceux qui me sont visibles. Liste vide = ne rien rappeler. "
                  "Valeurs : user, unit, project, public.",
    )
    # Axe A — profil de compte (tier). Les rôles métier (axe B) = Django Groups 'role:*'.
    account_tier = models.CharField(
        max_length=16,
        choices=TIER_CHOICES,
        default='utilisateur',
        db_index=True,
        verbose_name='Profil de compte',
    )
    # Axe C — APPARTENANCE ORGANISATIONNELLE (remontée du LDAP/SUPANN au login).
    # Colonne vertébrale : mêmes unités que l'héritage RAG + les scopes de partage
    # médiathèque (labo/service/département/université). Voir docs/construction/mondes/WAMA_VISION_COMPLET.md §Les quatre mondes.
    # Chiffrés au repos par la clé tournante des secrets (`EncryptedPersonalField`, décision de
    # Fabien du 2026-11-25) : l'établissement et la qualité de la personne. WAMA ne les cherche
    # jamais en SQL. L'unité principale, elle, reste en clair : le partage et le rapprochement
    # la filtrent.
    establishment = EncryptedPersonalField(
        blank=True, default='', verbose_name='Établissement',
        help_text='supannEtablissement (université). Chiffré au repos.')
    org_entity_code = models.CharField(
        max_length=64, blank=True, default='', db_index=True,
        verbose_name='Entité principale (code)',
        help_text='supannEntiteAffectationPrincipale (labo/service de rattachement).')
    org_entity_name = models.CharField(
        max_length=192, blank=True, default='',
        verbose_name='Entité principale', help_text='Nom lisible de l\'entité principale.')
    org_hierarchy = models.JSONField(
        default=list, blank=True,
        verbose_name='Hiérarchie organisationnelle',
        help_text='Chaîne institut→département→labo→équipe résolue depuis ou=structures '
                  '[{code, name, type}], du plus large au plus fin.')
    site = EncryptedPersonalField(
        blank=True, default='', db_default='', verbose_name='Site',
        help_text="Ville du site de la personne, d'après l'annuaire. Chiffré au repos.")
    building = EncryptedPersonalField(
        blank=True, default='', db_default='', verbose_name='Bâtiment',
        help_text="Bâtiment de la personne, d'après l'annuaire. Chiffré au repos.")
    office = EncryptedPersonalField(
        blank=True, default='', db_default='', verbose_name='Bureau',
        help_text="Bureau de la personne, d'après l'annuaire. Chiffré au repos.")
    ldap_affiliation = EncryptedPersonalField(
        blank=True, default='', verbose_name='Affiliation LDAP',
        help_text='eduPersonPrimaryAffiliation (researcher/faculty/staff/student…) — '
                  'aide au rôle. Chiffré au repos.')

    # Les données d'annuaire sont ajoutées AVEC la personne (décision de Fabien, 2026-11-25 —
    # `accounts/directory_consent.py`) : ce qu'elle a choisi, donnée par donnée, et quand.
    directory_consent = models.JSONField(
        blank=True, default=dict, null=True,
        verbose_name="Données d'annuaire : mes choix",
        help_text="Par donnée proposée par l'annuaire : true (ajoutée), false (retirée). "
                  "Une clé absente : la personne n'a pas encore choisi.")
    directory_consent_at = models.DateTimeField(
        blank=True, null=True,
        verbose_name="Données d'annuaire : dernier choix",
        help_text="Vide tant que la personne n'a pas répondu au panneau d'accueil.")

    # RESPONSABLE DE NIVEAU (marche M3 de `WAMA_COLLABORATION §4.8`, décisions de Fabien du
    # 2026-12-08 — « un ou plusieurs par niveau (unité, équipe, projet…), un attribut du COMPTE » — et
    # du 2026-12-23) : les unités dont ce compte répond, par CODE comme son unité principale. Il reçoit
    # les demandes faites au niveau (reprise d'un élément, retrait) à la place d'un administrateur
    # (`permissions.level_managers`). Codes QUALIFIÉS (`OrgUnit.qualified_code`), posés par un
    # administrateur (`views.user_edit`). Le responsable d'un PROJET se lit au projet (`Project.lead`,
    # rôle `lead`), qui le porte déjà. `null` : le code en service avant la migration écrit sans elle.
    managed_unit_codes = models.JSONField(
        default=list, blank=True, null=True,
        verbose_name="Responsable des unités",
        help_text="Codes des unités (laboratoire, équipe…) dont ce compte est responsable.")

    def org_entity_label(self):
        """L'unité principale telle qu'on la MONTRE : son nom, à défaut son code, sinon ''."""
        return self.org_entity_name or self.org_entity_code or ''

    def org_path(self):
        """Chaîne lisible institut → … → équipe (depuis org_hierarchy, sinon entité principale)."""
        if self.org_hierarchy:
            return ' → '.join(u.get('name') or u.get('code') for u in self.org_hierarchy)
        return self.org_entity_label()

    # Notifications email (fin/échec des traitements longs).
    notify_email = models.BooleanField(default=True, verbose_name='Notifications par email')
    notify_on = models.CharField(
        max_length=12,
        choices=[('both', 'Fin et échec'), ('completion', 'Fin seulement'),
                 ('failure', 'Échec seulement'), ('none', 'Aucune')],
        default='both',
        verbose_name='Quand notifier',
    )
    #: Un son quand une notification sonore arrive dans WAMA (fin d'un traitement : un son pour
    #: « terminé », un autre pour « échoué » — `notifications.SOUND_BY_KIND`). Actif par défaut
    #: (décision de Fabien, 2026-10-06 : un son actif nulle part ne serait jamais découvert).
    #: `db_default` : le code EN SERVICE crée encore des profils sans connaître la colonne.
    notify_sound = models.BooleanField(default=True, db_default=True,
                                       verbose_name='Son des notifications')
    #: Tout recevoir en UN RÉSUMÉ PAR JOUR au lieu d'un e-mail à chaque fois (2026-12-24, décision
    #: de Fabien — l'option `digest` prévue par `WAMA_COLLABORATION §5.1`) : ce que les familles
    #: enverraient aussitôt part dans le résumé du matin (`notifications.send_daily_digests`).
    #: `notify_email` reste au-dessus : sans e-mail, pas de résumé. `db_default` : le code en service.
    notify_digest = models.BooleanField(default=False, db_default=False,
                                        verbose_name='Résumé quotidien des e-mails')

    # Rétention des médias (purge automatique). 0 = illimité ; bornée par la règle imposée au compte.
    media_retention_days = models.PositiveIntegerField(
        default=0,
        verbose_name='Conservation des médias (jours)',
        help_text="0 = illimité. Au-delà, les sorties sont purgées automatiquement.",
    )

    # Rétention du DOSSIER TEMPORAIRE (`users/<id>/temp`, 2026-10-02 — MEDIA_STORAGE_TIERING D9).
    # Le second des DEUX réglages décidés par Fabien (le premier : les cards et leurs fichiers,
    # ci-dessus) ; la médiathèque n'en a PAS — y ranger un fichier, c'est le garder. Défaut 0 :
    # « dans mon utilisation, c'est plutôt un dossier de stockage personnel (médias de test, de
    # présentation) » — on verra à l'usage. Un fichier qu'une card ou un asset désigne n'est
    # jamais purgé (`retention.purge_expired_temp`).
    temp_retention_days = models.PositiveIntegerField(
        default=0,
        verbose_name='Conservation du dossier temporaire (jours)',
        help_text="0 = illimité. Au-delà, les fichiers du dossier temporaire que rien n'utilise "
                  "sont supprimés automatiquement.",
    )

    # Nombre de VERSIONS gardées d'une card (2026-12-02, décision de Fabien : « ajoute-le comme
    # paramètre dans le profil utilisateur à 0 par défaut (sans limite) »). `db_default` : le code
    # EN SERVICE crée encore des profils sans connaître la colonne.
    kept_versions = models.PositiveIntegerField(
        default=0, db_default=0,
        verbose_name="Versions gardées d'une card",
        help_text="0 = toutes. Au-delà, le contenu des versions les plus anciennes est supprimé.",
    )

    # Ce que ces limites valent VRAIMENT — le choix ci-dessus et la règle qu'un administrateur
    # impose (à tous, à un rôle, une entité, un projet, une personne) : `accounts.limits`.

    def wants_notification(self, success):
        """L'utilisateur veut-il être notifié PAR E-MAIL pour cet événement (succès/échec) ?"""
        return bool(self.notify_email) and self.wants_in_app_notification(success)

    def wants_in_app_notification(self, success):
        """…et DANS WAMA (cloche, pop-up, fil d'un canal relié) ? `notify_on` seul : l'e-mail est
        un canal, la notification dans WAMA en est un autre (`WAMA_COLLABORATION §5.2`, préférences
        type × canal) — couper l'e-mail ne coupe pas la cloche (2026-10-06)."""
        if success:
            return self.notify_on in ('both', 'completion')
        return self.notify_on in ('both', 'failure')

    def __str__(self):
        return f"Profile({self.user.username})"


class AppAccessPolicy(models.Model):
    """
    Politique d'accès d'une app (mapping app→rôles éditable dans l'interface utilisateurs).
    Source de vérité runtime de `permissions.accessible()` ; seedée depuis DEFAULT_APP_ACCESS.
    """
    app_id = models.CharField(max_length=64, unique=True, verbose_name='Application')
    roles = models.ManyToManyField(
        'auth.Group', blank=True, related_name='app_policies',
        verbose_name='Rôles métier autorisés',
        help_text="Vide = app commune (tout compte authentifié).",
    )
    #: Ne décide plus rien (décision de Fabien, 2026-12-27) : une case cochée ouvrait l'app, ou l'assistant et ses
    #: outils, à n'importe qui. La colonne part à une migration suivante (le code en service la lit encore).
    public = models.BooleanField(default=False, editable=False, verbose_name='Visible aux anonymes (démo)')
    min_tier = models.CharField(
        max_length=16, blank=True, default='', choices=TIER_CHOICES,
        verbose_name='Tier minimal requis',
        help_text="Vide = aucun minimum (ex. model_manager → développeur).",
    )

    class Meta:
        verbose_name = "Politique d'accès app"
        verbose_name_plural = "Politiques d'accès apps"
        ordering = ['app_id']

    def __str__(self):
        return f"AppAccessPolicy({self.app_id})"


class AccessGrant(models.Model):
    """Un DROIT sur un élément de CATALOGUE — et la DEMANDE de ce droit : la même ligne.

    La table dessinée à `PROFILES_PERMISSIONS §8.2` (étape S3) : *« une dérogation nominative,
    tracée, sans toucher au barème »*. ⚠ Pas `common.ObjectGrant`, qui porte les droits sur une
    INSTANCE (une card, un lot) ; celle-ci, sur un élément du catalogue (une app), qui n'est pas
    une ligne en base. Les deux partagent le vocabulaire `state / granted_by / expires_at`, pour
    que la demande et sa réponse soient le même geste des deux côtés.

    Premier usage (décisions de Fabien, 2026-11-02 puis 2026-12-30) : PARTAGER une app avec une
    personne, quel que soit son niveau de compte. `level` est un MODE de partage
    (`sharing.SHARE_MODES` : lecture, modification, collaboration), le vocabulaire des cards ; il dit
    ce que la personne peut faire de CETTE app (`accounts.app_access`). Seuls `subject_type='user'`,
    `kind='app'` et `effect='allow'` sont honorés aujourd'hui ; les autres valeurs du dessin (rôle,
    unité, projet ; refus) sont déclarées pour qu'une suite les ajoute sans migration.

    Second usage (2026-11-25) : la DEMANDE d'un rôle métier (`kind='role'`, `element_id` = la clé
    du rôle — `accounts.role_requests`). Ici la ligne garde la demande et sa réponse ; le droit
    lui-même reste l'appartenance au groupe `role:<clé>` (`permissions.user_roles`), et `kind`
    n'y est pas une famille d'`accessible()`.
    """
    SUBJECT_ROLE, SUBJECT_ORGUNIT, SUBJECT_PROJECT, SUBJECT_USER = 'role', 'orgunit', 'project', 'user'
    SUBJECT_CHOICES = [(SUBJECT_ROLE, 'Rôle'), (SUBJECT_ORGUNIT, 'Unité'),
                       (SUBJECT_PROJECT, 'Projet'), (SUBJECT_USER, 'Personne')]
    EFFECT_ALLOW, EFFECT_DENY = 'allow', 'deny'
    EFFECT_CHOICES = [(EFFECT_ALLOW, 'Autoriser'), (EFFECT_DENY, 'Refuser')]
    LEVEL_READ, LEVEL_FORK, LEVEL_COLLABORATE = 'read', 'fork', 'collaborate'
    #: Le mot d'avant le 2026-12-30 (« utiliser / tester ») : c'est la lecture. Il se lit encore (`mode`), rien ne
    #: l'écrit plus.
    LEVEL_USE = 'use'
    LEVEL_CHOICES = [(LEVEL_READ, 'Lecture seule'), (LEVEL_FORK, 'Modification'),
                     (LEVEL_COLLABORATE, 'Collaboration'), (LEVEL_USE, 'Lecture seule')]
    STATE_REQUESTED, STATE_GRANTED, STATE_REFUSED, STATE_REVOKED = (
        'requested', 'granted', 'refused', 'revoked')
    STATE_CHOICES = [(STATE_REQUESTED, 'Demandé'), (STATE_GRANTED, 'Accordé'),
                     (STATE_REFUSED, 'Refusé'), (STATE_REVOKED, 'Retiré')]

    subject_type = models.CharField(max_length=16, choices=SUBJECT_CHOICES, default=SUBJECT_USER)
    subject_id = models.PositiveBigIntegerField()
    kind = models.CharField(max_length=32)               # famille de `accessible()` : 'app'
    element_id = models.CharField(max_length=128)        # sa clé : le label de l'app
    effect = models.CharField(max_length=8, choices=EFFECT_CHOICES, default=EFFECT_ALLOW)
    level = models.CharField(max_length=16, choices=LEVEL_CHOICES, default=LEVEL_READ)
    state = models.CharField(max_length=12, choices=STATE_CHOICES, default=STATE_REQUESTED,
                             db_index=True)
    granted_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    reason = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    answered_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']
        indexes = [models.Index(fields=['kind', 'element_id']),
                   models.Index(fields=['subject_type', 'subject_id'])]
        verbose_name = "Droit sur un élément du catalogue (ou sa demande)"
        verbose_name_plural = "Droits sur des éléments du catalogue (et demandes)"

    @classmethod
    def in_force(cls):
        """Les droits EN VIGUEUR : accordés et non expirés — la seule lecture qui décide."""
        from django.db.models import Q
        from django.utils import timezone
        return cls.objects.filter(state=cls.STATE_GRANTED).filter(
            Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now()))

    @property
    def mode(self) -> str:
        """Le mode de partage que la ligne accorde (une clé de `sharing.SHARE_MODES`)."""
        return self.LEVEL_READ if self.level == self.LEVEL_USE else self.level

    def subject_user(self):
        """Le compte bénéficiaire d'une ligne `subject_type='user'`, ou None."""
        if self.subject_type != self.SUBJECT_USER:
            return None
        from django.contrib.auth import get_user_model
        return get_user_model().objects.filter(pk=self.subject_id).first()

    def __str__(self):
        return (f'{self.subject_type}#{self.subject_id} · {self.effect} {self.level} · '
                f'{self.kind}:{self.element_id} · {self.state}')


class UsageLimit(models.Model):
    """La valeur qu'un administrateur IMPOSE à une limite (`accounts.limits.LIMITS`) pour un sujet :
    tout le monde, un rôle métier, une entité, un projet, une personne — le vocabulaire et la
    précédence d'`AccessGrant` (`PROFILES_PERMISSIONS §8.2`). SEULES LES EXCEPTIONS sont stockées :
    pas de ligne = la règle du niveau au-dessus ; 0 = sans limite, et lève celle du dessus.

    Ce n'est pas un `AccessGrant` : lui ouvre ou ferme un élément du catalogue, se demande et se
    répond ; une limite est un NOMBRE, posé par un administrateur."""
    SUBJECT_CHOICES = [('everyone', 'Tout le monde'), *AccessGrant.SUBJECT_CHOICES]

    subject_type = models.CharField(max_length=16, choices=SUBJECT_CHOICES)
    subject_id = models.PositiveBigIntegerField(default=0)      # 0 pour « tout le monde »
    key = models.CharField(max_length=48)
    value = models.PositiveIntegerField(default=0)
    set_by = models.ForeignKey('auth.User', on_delete=models.SET_NULL, null=True, blank=True,
                               related_name='+')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Limite imposée'
        verbose_name_plural = 'Limites imposées'
        ordering = ['key', 'subject_type', 'subject_id']
        constraints = [models.UniqueConstraint(fields=['subject_type', 'subject_id', 'key'],
                                               name='usage_limit_one_per_subject')]

    def __str__(self):
        return f'{self.key}={self.value} ({self.subject_type} #{self.subject_id})'


class ProviderKey(models.Model):
    """Ce qu'une clé d'API porte, qu'elle soit d'un UTILISATEUR (`UserApiKey`) ou de l'INSTANCE
    (`InstanceApiKey`) : la clé chiffrée et ce que le fournisseur a répondu quand on l'a lue.

    Base ABSTRAITE (2026-10-07) : la découverte des modèles (`cloud_models.refresh_key`) lit
    les mêmes champs sur les deux, sans savoir à qui la clé appartient.
    """
    source = models.CharField(max_length=64, verbose_name='Source externe')
    api_key = EncryptedTextField(blank=True, default='', verbose_name="Clé d'API")
    updated_at = models.DateTimeField(auto_now=True)
    # DÉCOUVERTE par la clé (Fabien, 15/09) : les modèles que CETTE clé ouvre, lus chez le
    # fournisseur (`GET /models`). Le catalogue porte l'union ; chaque utilisateur ne choisit que
    # ce que sa clé ouvre (mesuré : un modèle fermé à un compte existe pour un autre).
    # ⚠ Pas `models` : dans le corps de la classe, ce nom masquerait le module `models`.
    open_models = models.JSONField(default=list, blank=True,
                                   verbose_name='Modèles ouverts à cette clé (model_key)')
    # La LISTE telle que le fournisseur la rend (`[{id, name, type, aliases}]`), gardée pour que
    # la découverte du registre (`ModelRegistry._discover_cloud_models`) reconstruise les lignes
    # de catalogue SANS requête réseau — comme la découverte Ollama relit `/api/tags`, celle-ci
    # relit ce que la dernière lecture chez le fournisseur a rapporté (2026-09-18). Avant, les
    # lignes distantes étaient écrites à part (`upsert_catalog`), hors de la synchronisation
    # commune : un identifiant renommé par le fournisseur laissait un doublon que rien ne retirait.
    remote_listing = models.JSONField(default=list, blank=True,
                                      verbose_name='Liste rendue par le fournisseur')
    discovered_at = models.DateTimeField(null=True, blank=True)
    discovery_error = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        abstract = True


class UserApiKey(ProviderKey):
    """Clé d'API PERSONNELLE d'un utilisateur pour une source externe (fournisseur LLM…).

    `source` est une clé d'`external_sources` : adresse, variable d'instance et page d'aide vivent
    là-bas, rien n'est recopié ici. Chiffrée au repos (`secret_crypto.EncryptedTextField`).

    Pourquoi par utilisateur (Fabien, 2026-09-15) : les quotas se RÉPARTISSENT — une clé partagée
    (10 requêtes/min chez Albert sur certains modèles) serait épuisée par quelques personnes d'un
    même labo. La clé d'instance ne sert qu'aux usages SANS utilisateur — sauf chez une source
    qui se déclare `shareable` et dont l'admin a partagé la clé (`InstanceApiKey.shared`).
    Les clés des connecteurs de la médiathèque y sont aussi depuis le 2026-12-24 (elles avaient
    leur table).
    """
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='api_keys')

    class Meta:
        verbose_name = "Clé d'API utilisateur"
        verbose_name_plural = "Clés d'API utilisateurs"
        unique_together = [['user', 'source']]

    def __str__(self):
        return f"{self.user.username} — {self.source}"


class InstanceApiKey(ProviderKey):
    """Clé d'API de l'INSTANCE pour une source externe — posée par un admin depuis la page
    « Sources externes » (2026-10-07, décision de Fabien), au lieu du seul `.env`.

    Résolution (`external_sources.api_key`) : cette ligne d'abord, la variable `.env` ensuite —
    le `.env` reste le repli du démarrage et de la ligne de commande.

    `shared` : la clé sert aussi à TOUT compte qui n'a pas posé la sienne (`api_keys.key_for`).
    Refusé si la source ne se déclare pas `shareable` : c'est la source qui sait si ses clés
    sont faites pour une application (ILaaS) ou pour une personne (Albert, quotas par compte).

    `base_url` (2026-10-10, demande de Fabien) : l'ADRESSE de la source, posée sur la même page
    par un admin, pour une source qui se déclare `address_editable` — même ligne d'instance que
    sa clé, même résolution (`external_sources.base_url` : cette ligne, puis réglage, puis
    `.env`, puis défaut déclaré). Une ligne peut ne porter que l'adresse (clé vide).
    """
    source = models.CharField(max_length=64, unique=True, verbose_name='Source externe')
    shared = models.BooleanField(default=False, verbose_name='Partagée avec tous les comptes')
    base_url = models.CharField(max_length=500, blank=True, default='', db_default='',
                                verbose_name='Adresse posée sur la page')
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name='+', verbose_name='Posée par')

    class Meta:
        verbose_name = "Clé d'API de l'instance"
        verbose_name_plural = "Clés d'API de l'instance"

    def __str__(self):
        return f"instance — {self.source}"


class McpServer(models.Model):
    """Un serveur MCP AJOUTÉ par un administrateur sur la page « Sources externes » (2026-12-24,
    décision de Fabien) : un programme que l'assistant pilote, joint par une ADRESSE. Lu par
    `external_sources.added_mcp_servers`, qui en fait une source comme les autres ; son adresse et sa
    clé vivent donc dans `InstanceApiKey`. Une COMMANDE à lancer n'a pas de champ ici : elle reste dans
    le `.env`.

    `reads` : `{outil: empreinte}` — ce que l'administrateur a validé comme de simples lectures.
    L'empreinte porte l'adresse, la description et les arguments : si le serveur change l'outil, sa
    validation tombe et l'accord est redemandé.
    """
    key = models.SlugField(max_length=32, unique=True)
    label = models.CharField(max_length=60, verbose_name='Nom')
    reads = models.JSONField(default=dict, blank=True, verbose_name='Outils validés comme lectures')
    added_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                                 related_name='+', verbose_name='Ajouté par')
    added_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Serveur MCP ajouté'
        verbose_name_plural = 'Serveurs MCP ajoutés'

    def __str__(self):
        return self.label


class SendingComputer(models.Model):
    """Un poste qui ENVOIE des prises au nom d'un compte (`common/services/sending_computers.py`, 2026-12-30) : l'empreinte
    de sa clé, qui ne sait qu'envoyer, et la dernière étape qu'il a dite. `here` : c'est WAMA qui écoute."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sending_computers')
    name = models.CharField(max_length=80, verbose_name='Nom')
    software = models.CharField(max_length=32, verbose_name='Logiciel')
    here = models.BooleanField(default=False, verbose_name='WAMA écoute lui-même')
    key_hash = models.CharField(max_length=64, unique=True)
    report = models.JSONField(default=dict, blank=True, verbose_name='Dernière étape dite')
    stop_asked = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Poste d'acquisition"
        verbose_name_plural = "Postes d'acquisition"

    def __str__(self):
        return f'{self.user.username} — {self.name}'


@receiver(post_save, sender=User)
def create_user_profile_signal(sender, instance, created, **kwargs):
    if created:
        UserProfile.objects.get_or_create(user=instance)


class AccessLog(models.Model):
    """Journal d'accès : trace les connexions (traçabilité recherche + responsabilité RGPD).
    Complète `User.date_joined` (inscription) et `User.last_login` déjà fournis par Django."""
    EVENT_CHOICES = [('login', 'Connexion'), ('logout', 'Déconnexion'),
                     ('login_denied', 'Connexion refusée')]
    #: QUI s'est connecté, au sens de « est-ce une personne ? » (décision de Fabien, 2026-10-05 :
    #: MARQUER plutôt qu'exclure). Mesuré ce jour-là : sur 1 087 lignes, 24 venaient de
    #: personnes — le reste, de scripts et de tests, dont beaucoup sous des comptes réels. Un
    #: journal d'accès sert à retrouver ce qu'on n'attendait pas : on garde tout, on le dit.
    KIND_PERSON, KIND_VISITOR, KIND_SCRIPT, KIND_TEST = 'person', 'visitor', 'script', 'test'
    KIND_CHOICES = [(KIND_PERSON, 'Personne'), (KIND_VISITOR, 'Visiteur sans compte'),
                    (KIND_SCRIPT, 'Script (sans navigateur)'), (KIND_TEST, 'Compte de test')]
    #: POURQUOI une connexion a été refusée — jamais le mot de passe tenté.
    REASON_CHOICES = [('unknown_account', 'Compte inconnu de WAMA'),
                      ('inactive', 'Compte en attente de validation ou désactivé'),
                      ('bad_credentials', 'Identifiants refusés')]
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name='access_logs')
    username = models.CharField(max_length=150, blank=True, default='')   # conservé si user supprimé
    event = models.CharField(max_length=16, choices=EVENT_CHOICES, default='login')
    ip = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=256, blank=True, default='')
    kind = models.CharField(max_length=12, choices=KIND_CHOICES, default=KIND_PERSON,
                            db_default=KIND_PERSON, db_index=True)
    reason = models.CharField(max_length=24, choices=REASON_CHOICES, blank=True, default='',
                              db_default='')
    #: Par où l'identité a été vérifiée (annuaire, compte local) — vide pour un refus.
    auth_backend = models.CharField(max_length=32, blank=True, default='', db_default='')
    timestamp = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        ordering = ['-timestamp']
        verbose_name = "Journal d'accès"

    def __str__(self):
        return f'{self.username or self.user_id} · {self.event} · {self.timestamp:%Y-%m-%d %H:%M}'


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(attrs={'class': 'form-control', 'placeholder': "User ID (forname.name)"})
    )
    password = forms.CharField(
        widget=forms.PasswordInput(attrs={'class': 'form-control', 'placeholder': "Password",
                                          'autocomplete': 'current-password'})
    )

    def confirm_login_allowed(self, user):
        """Un compte INACTIF ici a prouvé son identité : seul le moteur LDAP rend un compte
        inactif (`ModelBackend` le refuse avant, et l'utilisateur lit « mauvais identifiants »).
        C'est le compte créé à la première connexion, en attente de modération : il l'apprend,
        au lieu d'une erreur d'identifiants qui l'envoyait chercher une faute qu'il n'avait pas
        faite (vécu le 2026-10-20) — et la demande est reposée si elle s'était perdue."""
        if not user.is_active:
            from .moderation import PENDING_MESSAGE, pending_login
            pending_login(user, self.request)
            raise forms.ValidationError(PENDING_MESSAGE, code='inactive')
        super().confirm_login_allowed(user)

    def is_pending(self) -> bool:
        """Le formulaire a refusé un compte en attente de modération (et non des identifiants)."""
        return any(e.code == 'inactive' for e in self.non_field_errors().as_data())
