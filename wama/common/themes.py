"""Thèmes de WAMA — LA déclaration (chantier ouvert le 2026-10-17, demande de Fabien : « ça
fonctionnera aussi quand on aura mis en place plusieurs thèmes/modes (sombre/clair/UGE/etc) »).

Un thème, c'est :
  • une clé et un libellé, déclarés ICI — la page, le scénario de contraste et le choix du
    compte (carte « Apparence » du Profil) les lisent ici, jamais dans une liste recopiée ;
  • ses VALEURS, dans `common/css/wama-theme.css`, bloc `:root[data-wama-theme="<clé>"]` — un
    composant ne pose plus de couleur, il lit un token (`var(--wama-text-label)`) ;
  • le mode natif de Bootstrap 5.3 sur lequel il s'appuie (`data-bs-theme`).

Le sombre a été PEINT À LA MAIN sur un Bootstrap en mode CLAIR jusqu'au 2026-10-17 ; il repose
depuis sur le mode sombre NATIF (`ROADMAP §28`, étape 2). Mesuré avant de basculer, sur 166 états
(les 30 pages de `common.contrast`, leurs menus ouverts, chacune de leurs modales) : aucun texte
illisible dans aucun des deux modes ; liens, `code`, menus, onglets et croix de fermeture y
gagnent ; un seul défaut, les alertes, dont `app_modern.css` forçait le texte du mode clair
(1,9:1 sur leur fond sombre) — elles lisent désormais `--bs-alert-color`.

Tenu par `tests_theme` : chaque thème déclaré définit chaque token, base.html pose le thème, les
couleurs écrites en dur ne peuvent que diminuer."""
from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class Theme:
    key: str
    label: str
    #: Le mode natif de Bootstrap 5.3 sous ce thème : 'light' ou 'dark'.
    bootstrap: str
    #: Le thème dont il reçoit toutes les valeurs (liste de sélecteurs du bloc de ce thème dans
    #: `wama-theme.css`) ; son propre bloc ne redéfinit que ce que sa charte change. '' = complet.
    base: str = ''
    #: La charte (`CHARTERS`) d'où vient chaque couleur de son bloc — exigée d'un thème dérivé.
    charter: str = ''
    #: Le logo que la barre du haut montre sous ce thème (chemin de fichier statique), tel que sa
    #: charte le fournit ; '' = aucun.
    logo: str = ''
    #: Son bloc d'identité est GÉNÉRÉ, pour chaque compte, des graines qu'il a choisies
    #: (`theme_generator`, servi dans `#wama-theme-generated`) : pas de bloc ni de charte dans
    #: `wama-theme.css`, où il ne figure que dans la liste de sélecteurs de sa base.
    generated: bool = False

    def to_dict(self) -> dict:
        return asdict(self)


THEMES = (
    Theme('dark', 'Sombre', bootstrap='dark'),
    # Le miroir de luminance du sombre (contrastes conservés), sur le mode clair natif de
    # Bootstrap — étape 4, 2026-10-18 ; la règle et ses exceptions : en-tête de son bloc.
    Theme('light', 'Clair', bootstrap='light'),
    # La charte de l'université, claire : le clair, dont l'identité devient la sienne (2026-10-19,
    # Fabien : « on passe au thème UGE ») ; son logo dans la barre du haut (même jour, « oui pour
    # le logo UGE »).
    Theme('uge', 'Université Gustave Eiffel', bootstrap='light', base='light', charter='uge',
          logo='common/images/themes/logo-uge.svg'),
    # Le design system de La Suite numérique (Cunningham, MIT), en clair (2026-10-19, Fabien :
    # « j'aimerais aussi un thème la suite numérique ») …
    Theme('lasuite', 'La Suite numérique', bootstrap='light', base='light', charter='lasuite'),
    # … et en sombre, que Cunningham décline aussi — le clair reste La Suite « de base » (même
    # jour, Fabien : « La Suite en sombre, mais la suite de base en version claire »).
    Theme('lasuite-dark', 'La Suite numérique (sombre)', bootstrap='dark', base='dark',
          charter='lasuite'),
    # Le thème de CHACUN : une base et une couleur d'accent choisies au Profil, le bloc généré
    # (2026-10-20, `ROADMAP §28` étape 7, 1ʳᵉ voie — « cliquer sur des thèmes de couleurs »).
    Theme('custom-light', 'Personnalisé (clair)', bootstrap='light', base='light', generated=True),
    Theme('custom-dark', 'Personnalisé (sombre)', bootstrap='dark', base='dark', generated=True),
)

#: Les couleurs d'accent que le Profil propose d'un clic pour un thème personnalisé (la première
#: est celle d'un compte qui n'en a pas choisi) ; toute autre se choisit au sélecteur de couleur.
#: Ce sont des GRAINES : le générateur les ajuste au contraste de la base (un jaune devient ocre
#: sur le clair), d'où l'aperçu de la couleur obtenue à côté de chacune.
PALETTES = (
    ('Bleu', '#0d6efd'), ('Indigo', '#4f46e5'), ('Violet', '#7c3aed'), ('Rose', '#db2777'),
    ('Rouge', '#dc2626'), ('Orange', '#ea580c'), ('Ambre', '#d97706'), ('Vert', '#16a34a'),
    ('Sarcelle', '#0d9488'), ('Cyan', '#0891b2'), ('Ardoise', '#64748b'),
)
DEFAULT_ACCENT = PALETTES[0][1]

#: Les CHARTES graphiques dont un thème dérivé tire ses couleurs — chaque couleur écrite dans son
#: bloc en vient (`tests_theme` le vérifie) : une couleur de la charte, ou une teinte que Bootstrap
#: en calcule (`derived` : nom → (couleur de la charte, mélange, part de la couleur)).
CHARTERS = {
    'uge': {
        'source': 'claude/Charte_Gustave_Eiffel/Charte_Gustave_Eiffel_V2-4.pdf',
        'colors': {
            'principale (Pantone 2746C)': '#2f2a85',
            'bleu nuit': '#0f273b', 'rose': '#e83583', 'rouge': '#d2213c', 'vert': '#00936e',
            'vert clair': '#92c56e', 'cyan': '#1eafd0', 'bleu': '#0097d7', 'jaune': '#fbba00',
            'orange': '#ef7d00', 'violet': '#8b4a97',
            'fond de page (relevé sur ses pages)': '#f1f2f2',
            # Le texte posé sur ses bandes indigo et bleu nuit — relevé sur le site de l'université
            # (2026-10-20), comme les bandes elles-mêmes (`wama-theme.css`, bloc `uge`).
            'blanc (texte sur les bandes)': '#ffffff',
        },
        # p. 8 : TT Norms, sous licence commerciale — nommée, jamais servie (`LICENSED_FONTS`).
        'font': {'family': 'TT Norms Pro', 'stylesheet': ''},
        'derived': {
            '#131135': ('#2f2a85', '#000000', 0.40),   # `--bs-primary-text-emphasis`
            '#d5d4e7': ('#2f2a85', '#ffffff', 0.20),   # `--bs-primary-bg-subtle`
            '#acaace': ('#2f2a85', '#ffffff', 0.40),   # `--bs-primary-border-subtle`
        },
    },
    # Les valeurs de sa palette globale ; le RÔLE de chacune est celui que Cunningham lui donne,
    # en clair et en sombre (ses tokens « contextuels » : fond de marque = brand-550, texte de
    # marque = brand-700 en clair, brand-100 / brand-250 en sombre, page = gray-025 / gray-900…).
    'lasuite': {
        'source': 'github.com/suitenumerique/cunningham (MIT) — packages/react/src/cunningham-tokens.css',
        'colors': {
            'brand-100': '#d5e4f7', 'brand-250': '#96bcec', 'brand-300': '#80aee8',
            'brand-350': '#6ca0e4', 'brand-450': '#4085dc', 'brand-550': '#1167d4',
            'brand-600': '#0659c5', 'brand-700': '#20467f', 'brand-850': '#1a2638',
            'purple-550': '#8b43da', 'gray-025': '#f7f8f8', 'gray-900': '#1b1c1d',
        },
        'derived': {},
        # Roboto Flex (SIL OFL 1.1), le paquet Fontsource que Cunningham importe, vendorisé par
        # `tools/update_vendors.sh` (section `roboto-flex`) — 2026-10-20, Fabien : « ok pour
        # Roboto Flex par update_vendors ».
        'font': {'family': 'Roboto Flex Variable', 'stylesheet': 'vendors/roboto-flex-5.3.0/index.css'},
    },
}

#: Les polices d'une charte sous licence COMMERCIALE ne sont jamais servies par WAMA (le dépôt est
#: public, et la licence fournie avec TT Norms — Monotype, poste unique — interdit de la
#: distribuer, de la poser sur un serveur ou de la convertir) : un thème la NOMME, et le
#: navigateur ne l'emploie que si elle est installée sur le poste ; sinon, le repli de sa charte.
#: `tests_theme` refuse un fichier de ces polices dans les dossiers statiques.
LICENSED_FONTS = ('TT Norms',)


def font_stylesheets() -> list[str]:
    """Les feuilles des polices que WAMA SERT (`CHARTERS[…]['font']['stylesheet']`), une fois
    chacune, pour les chartes d'un thème déclaré. `base.html` les charge sur toute page : une
    `@font-face` ne télécharge sa fonte que si un thème l'emploie, et le Profil change de thème
    sans recharger."""
    sheets = []
    for t in THEMES:
        sheet = CHARTERS.get(t.charter, {}).get('font', {}).get('stylesheet', '')
        if sheet and sheet not in sheets:
            sheets.append(sheet)
    return sheets

#: Le thème de qui n'a rien choisi — aussi celui que `wama-theme.css` pose sur `:root` seul.
DEFAULT = 'dark'

# ── Le thème CLAIR est le miroir du sombre (`theme_mirror.py`), sauf ce qui suit ─────────────
# Chaque exception est une DÉCISION de thème, avec sa raison ; `tests_theme` vérifie que tout le
# reste est le miroir exact (contraste conservé) et que chaque nom déclaré ici existe encore.

#: Surfaces de STRUCTURE, posées sur le Bootstrap clair (#fff, #f8f9fa, #e9ecef) : plus claires
#: que leur miroir, elles ne font que gagner du contraste sous un texte sombre (le test l'exige).
LIGHT_SURFACES = (
    '--wama-page-bg-start', '--wama-page-bg-end', '--wama-surface', '--wama-surface-modal',
    '--wama-surface-modal-rgb', '--wama-surface-raised', '--wama-surface-sunken',
    '--wama-surface-inset', '--wama-surface-wave', '--wama-footer-bg', '--wama-menu-bg',
    '--wama-night-surface', '--wama-night-surface-deep', '--wama-fm-field', '--wama-fm-field-focus',
)

#: Tokens qui ne sont pas des couleurs, posés à la main pour le clair, et pourquoi.
LIGHT_HAND = {
    '--wama-data-ink': "part d'une couleur de DONNÉE lue comme texte : assombrie de moitié sur fond clair",
    '--wama-tx-level-edge': "filet d'une marque de niveau : inutile sur fond sombre, il cerne la teinte sur fond clair",
}

_VIVID = "couleur vive : même identité dans tous les thèmes (lue comme texte, elle passe par `-text`)"
_VIVID_FILL = "couleur vive lue seulement comme fond, trait ou anneau"
_SHADOW = "une ombre est sombre dans tous les thèmes"
_OBJECT = "un objet, pas l'interface : il garde ses couleurs"
_ON_FILL = "texte posé sur un fond de palette, qui ne change pas : il le suit"
_BAND = "bande de la page (en-tête de volet, bouton plein de la barre) : sombre sous ses deux bases"

#: Même valeur que le sombre.
LIGHT_FIXED = {
    **dict.fromkeys(('--wama-shadow-rgb', '--wama-shadow', '--wama-shadow-strong', '--wama-ring-shadow'),
                    _SHADOW),
    **dict.fromkeys(('--wama-paper', '--wama-paper-text', '--wama-paper-band', '--wama-paper-rule',
                     '--wama-fade-end', '--wama-edit-paper-text', '--wama-edit-playing',
                     '--wama-video-bg', '--wama-map-control-text', '--wama-map-control-bg'), _OBJECT),
    **dict.fromkeys(('--wama-text-on-accent', '--wama-text-on-bright', '--wama-select-check'), _ON_FILL),
    **dict.fromkeys(('--wama-panel-head-bg', '--wama-header-action-bg', '--wama-header-action-hover'), _BAND),
    '--wama-tab-rule': "le trait de l'onglet actif suit l'accent de chaque thème (une charte peut en choisir un autre)",
    **dict.fromkeys(('--wama-state-running', '--wama-state-success', '--wama-state-success-edge',
                     '--wama-state-failure', '--wama-state-awaiting', '--wama-state-awaiting-rgb',
                     '--wama-state-stale', '--wama-accent', '--wama-accent-rgb', '--wama-accent-soft',
                     '--wama-cat-accent', '--wama-cat-accent-rgb', '--wama-cat-active', '--wama-cat-active-rgb',
                     '--wama-eval-best', '--wama-eval-warning', '--wama-tx-reviewed',
                     '--wama-viewer-done'), _VIVID),
    **dict.fromkeys(('--wama-accent-batch', '--wama-accent-filter', '--wama-scrollbar-thumb',
                     '--wama-scrollbar-thumb-hover', '--wama-table-head-end', '--wama-table-row-hover',
                     '--wama-diff-added-border', '--wama-eval-border', '--wama-eval-best-bg',
                     '--wama-eval-isolated-bg', '--wama-collab-mid-rgb', '--wama-param-track',
                     '--wama-param-capped', '--wama-pulse-warning', '--wama-notif-count',
                     '--wama-notif-ok-border', '--wama-notif-ok-bg', '--wama-notif-danger-bg',
                     '--wama-studio-work', '--wama-studio-work-rgb', '--wama-studio-prompt',
                     '--wama-studio-reference', '--wama-studio-stale', '--wama-studio-stale-rgb',
                     '--wama-tone-green-rgb', '--wama-home-info-border'),
                    _VIVID_FILL),
}
_PRESENTATION = ("les scènes AUTONOMES de présentation, sombres par dessein (elles ne passent pas "
                 "par `base.html`, donc ne reçoivent jamais le thème du compte)")
#: Familles de même valeur, par PRÉFIXE — une famille dont chaque membre se déclare par une clé
#: ne se recopie pas nom par nom ici (2026-11-08 : dix noms listés, le onzième type, `nlp`,
#: oublié). Les types de modèles (`--wama-mm-type-`) en sont sortis le 2026-11-09 : leurs couleurs
#: se DÉRIVENT de l'enum, hors des blocs de thème (`theme_generator.model_type_css`).
LIGHT_FIXED_PREFIXES = {
    '--wama-pres-': _PRESENTATION,
    '--wama-pres1-': _PRESENTATION,
}


def theme(key: str) -> Theme:
    """Le thème déclaré sous `key`, sinon le thème par défaut (jamais une page sans thème)."""
    return next((t for t in THEMES if t.key == key), None) or next(t for t in THEMES if t.key == DEFAULT)


# ── Le CHOIX du compte (étape 5, 2026-10-19 — Fabien : « ok pour le Profil avec Auto ») ──────
# Un réglage durable du compte (`user_settings`), comme l'avatar de l'assistant : une préférence
# de plus, pas un mécanisme. Il se règle au Profil (carte « Apparence ») et vaut sur toute page.

#: Le choix « Automatique » : le thème suit le mode clair ou sombre du système
#: (`prefers-color-scheme`), lu par `common/js/wama-theme.js` — le serveur ne le connaît pas.
AUTO = 'auto'
AUTO_LABEL = 'Automatique (suit le système)'
#: Le thème que prend « Automatique », par mode du système.
AUTO_THEMES = {'dark': 'dark', 'light': 'light'}
#: Le choix de qui n'a rien choisi, ou n'a pas de compte : le SOMBRE, pas « Automatique »
#: (Fabien, 2026-10-19 : « la plupart des gens ont leur système en clair, or le thème sombre est
#: plus agréable actuellement »). C'est aussi ce qui garde les captures nocturnes en sombre :
#: Playwright se présente comme un système clair, et le compte de test ne choisit rien.
DEFAULT_CHOICE = DEFAULT
#: Où vit le choix : `user_settings`, app `common` (les réglages du compte, hors de toute app).
SETTING_APP, SETTING_NAME = 'common', 'theme'
#: … et la couleur d'accent d'un thème personnalisé, à côté.
SETTING_ACCENT = 'theme_accent'
#: … et le thème de CHARTE choisi (`common.UserTheme`, étape 7 voie 2) : son pk. Le thème posé
#: reste le personnalisé de SA base ; ce sont ses graines qui changent.
SETTING_CHARTER = 'theme_charter'
#: Le choix d'un thème de charte, tel que le Profil le propose et l'enregistre : `charter:<pk>`.
CHARTER_PREFIX = 'charter:'


def choices() -> list[tuple[str, str]]:
    """Ce que propose le Profil : « Automatique », puis chaque thème déclaré."""
    return [(AUTO, AUTO_LABEL)] + [(t.key, t.label) for t in THEMES]


def _valid(value) -> bool:
    return value == AUTO or any(t.key == value for t in THEMES)


def theme_choice(user) -> str:
    """Le choix du compte : une clé de thème, ou `AUTO`. `DEFAULT_CHOICE` sans compte, sans
    choix posé, ou si le thème choisi n'est plus déclaré. Fail-safe : une panne du store rend le
    défaut, jamais une page en erreur."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return DEFAULT_CHOICE
    try:
        from wama.common.utils.user_settings import get_user_app_setting
        value = get_user_app_setting(user, SETTING_APP, SETTING_NAME, DEFAULT_CHOICE)
    except Exception:
        return DEFAULT_CHOICE
    return value if _valid(value) else DEFAULT_CHOICE


def save_theme_choice(user, value, accent=None) -> str:
    """Enregistre le choix du compte, et la couleur d'accent si elle est donnée ; `ValueError`
    pour un choix qui n'est pas proposé ou une couleur qui n'en est pas une. Un thème de charte
    (`charter:<pk>`) doit être VISIBLE du compte ; tout autre choix le quitte."""
    from wama.common.theme_generator import valid_seed
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    if isinstance(value, str) and value.startswith(CHARTER_PREFIX):
        row = _charter_row(user, value[len(CHARTER_PREFIX):])
        if row is None:
            raise ValueError(f"Thème de charte inconnu : '{value}'")
        save_user_app_settings(user, SETTING_APP, {SETTING_NAME: f'custom-{row.base}',
                                                   SETTING_CHARTER: row.pk})
        return value
    if not _valid(value):
        raise ValueError(f"Thème inconnu : '{value}'")
    if accent is not None and not valid_seed(accent):
        raise ValueError(f"Couleur invalide : '{accent}' (attendu : #rrggbb)")
    values = {SETTING_NAME: value}
    if accent is not None:
        values[SETTING_ACCENT] = accent.lower()
    save_user_app_settings(user, SETTING_APP, values)
    clear_user_app_settings(user, SETTING_APP, [SETTING_CHARTER])
    return value


def theme_accent(user) -> str:
    """La couleur d'accent du thème personnalisé du compte ; `DEFAULT_ACCENT` sans compte, sans
    couleur posée ou si elle n'est pas valide. Fail-safe comme `theme_choice`."""
    from wama.common.theme_generator import valid_seed
    if user is None or not getattr(user, 'is_authenticated', False):
        return DEFAULT_ACCENT
    try:
        from wama.common.utils.user_settings import get_user_app_setting
        value = get_user_app_setting(user, SETTING_APP, SETTING_ACCENT, DEFAULT_ACCENT)
    except Exception:
        return DEFAULT_ACCENT
    return value if valid_seed(value) else DEFAULT_ACCENT


def generated_css(choice: str, accent: str) -> str:
    """La règle que `base.html` pose pour un choix de thème GÉNÉRÉ ; '' pour tout autre choix."""
    t = next((t for t in THEMES if t.key == choice), None)
    if t is None or not t.generated:
        return ''
    from wama.common.theme_generator import css_block
    return css_block(t.key, t.base, accent)


# ── Les thèmes de CHARTE (`common.UserTheme`, étape 7 voie 2, 2026-10-20) ─────────────────
# Une charte lue au Profil (`theme_charter`) laisse des GRAINES sur une ligne qui a une provenance
# (`ROADMAP §29`) : privée à son auteur, partagée par une portée, système une fois promue par un
# admin. Le compte qui la choisit reçoit le thème personnalisé de sa base, avec ses graines.

def charter_themes(user):
    """Les thèmes de charte que `user` voit — le filtre des catalogues (l'administrateur voit tout,
    décision c du §29 ; sans compte, le système et le public seuls)."""
    from wama.common.models import UserTheme, catalogue_visible_q
    return UserTheme.objects.filter(catalogue_visible_q(user, owner_field='owner', model=UserTheme))


def _charter_row(user, pk):
    try:
        return charter_themes(user).filter(pk=int(pk)).first()
    except (TypeError, ValueError):
        return None


def theme_charter(user):
    """Le thème de charte choisi par le compte, s'il le voit encore ; None sinon. Fail-safe."""
    if user is None or not getattr(user, 'is_authenticated', False):
        return None
    try:
        from wama.common.utils.user_settings import get_user_app_setting
        pk = get_user_app_setting(user, SETTING_APP, SETTING_CHARTER, None)
        return _charter_row(user, pk) if pk else None
    except Exception:
        return None


def profile_choice(user) -> str:
    """Ce que le Profil montre choisi : `charter:<pk>` sous un thème de charte, sinon le choix."""
    choice, row = theme_choice(user), theme_charter(user)
    if row is not None and choice == f'custom-{row.base}':
        return f'{CHARTER_PREFIX}{row.pk}'
    return choice


def account_generated_css(user, choice: str) -> str:
    """Le bloc GÉNÉRÉ que `base.html` pose pour le compte : les graines de sa charte s'il en a
    choisi une, sinon sa couleur d'accent ; '' sous un thème qui n'est pas généré."""
    t = next((t for t in THEMES if t.key == choice), None)
    if t is None or not t.generated:
        return ''
    row = theme_charter(user)
    if row is not None and row.base == t.base:
        from wama.common.theme_generator import css_block
        return css_block(t.key, t.base, row.accent, row.font)
    return generated_css(choice, theme_accent(user))


def frozen_theme(user, choice: str | None = None) -> dict:
    """Le thème `choice` (celui de `user` par défaut), RÉSOLU : ses graines avec lui, pour ce qui le montre à d'autres
    (une app publiée) — changer ou retirer la charte ensuite n'y change rien. `ValueError` s'il n'est pas proposé."""
    value = profile_choice(user) if choice is None else choice
    if value.startswith(CHARTER_PREFIX):
        row = _charter_row(user, value[len(CHARTER_PREFIX):])
        if row is None:
            raise ValueError(f"Thème de charte inconnu : '{value}'")
        return {'value': value, 'label': row.name, 'choice': f'custom-{row.base}', 'accent': row.accent, 'font': row.font}
    if not _valid(value):
        raise ValueError(f"Thème inconnu : '{value}'")
    return {'value': value, 'label': dict(choices())[value], 'choice': value, 'accent': theme_accent(user), 'font': ''}


def frozen_choice(frozen: dict) -> tuple[str, str]:
    """`(choix, bloc généré)` d'un thème figé — ce que la page de base pose à la place de ceux du compte."""
    choice = frozen.get('choice') if _valid(frozen.get('choice')) else DEFAULT_CHOICE
    t = next((t for t in THEMES if t.key == choice), None)
    if t is None or not t.generated:
        return choice, ''
    if not frozen.get('font'):
        return choice, generated_css(choice, frozen.get('accent') or DEFAULT_ACCENT)
    from wama.common.theme_generator import css_block
    return choice, css_block(t.key, t.base, frozen['accent'], frozen['font'])


def charter_choices(user) -> list[dict]:
    """Les thèmes de charte que le Profil propose, avec leur provenance comme partout dans WAMA
    (« Système », « à moi », « partagé par X ») et ce que le compte peut en faire — la ligne telle
    que la famille la dit (`services/user_themes.as_dict`)."""
    from wama.common.services.user_themes import as_dict
    return [as_dict(row, user) for row in
            charter_themes(user).select_related('owner', 'scope_org_unit', 'scope_project')]


def palette_previews() -> list[dict]:
    """Ce que montre le Profil pour chaque couleur proposée : la graine, et l'accent qu'elle
    donne réellement dans chaque base (le générateur l'ajuste au contraste)."""
    from wama.common.theme_generator import generate
    return [{'label': label, 'seed': seed,
             'obtained': {t.key: generate(t.base, seed)['--wama-accent-text'] for t in THEMES if t.generated}}
            for label, seed in PALETTES]


def resolve(choice: str) -> Theme:
    """Le thème que le SERVEUR pose pour un choix. « Automatique » rend le défaut : le script de
    `base.html` le corrige avant le premier rendu, selon le mode du système."""
    return theme(DEFAULT if choice == AUTO else choice)


def declared_for_pages(choice: str) -> dict:
    """Ce que lit `wama-theme.js` : le choix, le mode de Bootstrap de chaque thème, et le thème que
    prend « Automatique » par mode du système — lus ICI, jamais recopiés dans le script."""
    return {'choice': choice, 'auto': AUTO, 'fallback': DEFAULT,
            'modes': {t.key: t.bootstrap for t in THEMES}, 'system': dict(AUTO_THEMES)}


def theme_for(request) -> Theme:
    """Le thème que le serveur pose pour une requête (le choix du compte connecté)."""
    return resolve(theme_choice(getattr(request, 'user', None)))
