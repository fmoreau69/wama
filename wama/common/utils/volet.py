"""
Déclaration du VOLET DROIT par la page — `WAMA_VOLETS.md §8 n°2`.

LE PROBLÈME. `base.html` rend les trois sections (Médias, Paramètres, Actions) pour TOUTE page
qui l'étend. Mesuré le 2026-08-22 : sur 35 pages, **17 n'en déclarent aucune** et héritent donc
de **51 cadres vides** — « Médias / Sélectionnez un fichier pour l'aperçu » sur la page de
connexion, « Actions » sans une seule action sur la matrice d'accès. Le volet y est un décor.

LE PRINCIPE. Une page DÉCLARE son volet ; sans déclaration, elle garde les trois sections.
Le défaut est donc l'état d'AVANT : les 10 apps n'ont rien à écrire et ne changent pas d'un
pixel (c'est la contrainte n°1 du chantier). Seules les pages transversales déclarent, et ce
qu'elles déclarent est un RETRAIT.
⚠ Depuis le 2026-10-20 (Fabien : « on met les champs en fonction du contenu de la page, pas de
champ par défaut ») une page du COMPTE (`app_registry.register_account_page`) n'a PLUS de
défaut : sans déclaration, AUCUNE section (`context_processors.volet_defaut`). Mesuré le jour
même : quatre pages du compte (Partages, Notifications, Formats médias, Apps) héritaient encore
des trois cadres vides ; Apps en remplit deux, elle les déclare.

POURQUOI UN DICT COMPLET, ET PAS `{% if volet.medias %}` SUR UN DICT PARTIEL. Une variable
absente vaut « faux » dans un `{% if %}` Django : un dict partiel masquerait donc les sections
non citées, exactement l'inverse du défaut voulu. Deux issues : un filtre maison
(`volet|section:'medias'`) ou un dict TOUJOURS complet. On prend le second — `_filter_bar.html`
a tranché la même question dans le même sens (« en ajouter un pour ça seul serait un mécanisme
de plus à connaître »). Le context processor `volet_defaut` garantit le dict complet ; une vue
qui déclare le remplace en entier, et `volet()` le construit pour elle.

USAGE (dans la vue) ::

    from wama.common.utils.volet import volet, VOLET_AUCUN

    context['volet'] = VOLET_AUCUN                       # page sans volet du tout
    context['volet'] = volet(medias=False)               # garde Paramètres + Actions
    context['volet'] = volet(tete=True, medias=False,    # accueil : avatar seul en tête
                             parametres=False, actions=False)

⚠ `tete` n'est PAS une section : c'est le bloc libre `right_panel_top`, sans cadre ni titre, ou les outils de la page
(`right_panel_tools`, `PANEL_TOOLS`). Il faut le déclarer parce qu'un gabarit ne peut pas dire si un bloc est vide, et
qu'un volet qui n'a que cela doit rester rendu (l'accueil et son avatar, le Profil et ses outils).

LES SECTIONS EN BRIQUES (2026-10-28, `WAMA_VOLETS §3-ter` étape ②) : chaque section du volet est
un panneau de la disposition commune (`WamaBrickLayout`, monté par `wama-panel-layout.js`) — on
la réordonne, on la retaille, on l'imbrique, on l'épingle à un bord de la zone centrale, et la
disposition se garde PAR COMPTE et par page (`layout_of`, route `common:panel_layout`). Le rendu
par défaut ne change pas : tant que le compte n'a rien disposé, le volet reste celui d'avant, et
la grille ne se monte qu'au geste « Modifier la disposition ». Une page dont le volet a sa
propre disposition (une surface) ou qui la fera brique par brique (le cam_analyzer, étape ③ :
« il déclare, il n'hérite pas ») le dit : `arrangeable=False`.

LE CENTRE AUSSI (2026-10-28, étape ④) : la card d'entrée, la progression globale, la barre de la
file et la file d'une page d'app sont des briques de la MÊME disposition — la grille du centre,
à côté de la colonne du volet, comme sur une surface. Les pièces communes qui les rendent les
marquent (`data-wama-brick`) ; une app à plusieurs domaines (onglets) en a un jeu par domaine
(`centre_slots`). Une seule disposition par page et par compte, donc une seule route.

UNE CLÉ PAR PAGE, UN CENTRE DÉCLARÉ (2026-12-30, `WAMA_VOLETS §3-ter`, portage des pages) : la brique
mère « Zone centrale » contient ce que la PAGE déclare (`centre_kinds`) — une page de file, les
briques de la file ; une page du menu, ce que dit sa déclaration (`register_account_page(centre=…)`) ;
une autre, rien. Et chaque page a sa clé (`page_key_of`), donc sa disposition.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from functools import lru_cache

# Clés = ce que `base.html` sait rendre. `actif` est DÉRIVÉE, jamais écrite à la main.
SECTIONS = ('tete', 'medias', 'parametres', 'actions')
#: Ce que WAMA met AUTOUR de la page et qu'elle peut masquer (2026-12-24, `WAMA_VOLETS §3-ter`, marche 5).
FRAME = ('header', 'left', 'footer')


def volet(*, tete: bool = False, medias: bool = True,
          parametres: bool = True, actions: bool = True, arrangeable: bool = True,
          header: bool = True, left: bool = True, footer: bool = True) -> dict:
    """Déclaration de volet, toujours COMPLÈTE (cf. le pourquoi dans l'en-tête du module) — et, depuis le
    2026-12-24, du CADRE entier de la page : `header`, `left` (l'explorateur) et `footer` à False, WAMA ne
    les rend pas et la page prend leur place. Une app publiée, une scène intégrée : aucun des trois."""
    d = {'tete': bool(tete), 'medias': bool(medias),
         'parametres': bool(parametres), 'actions': bool(actions)}
    # `actif` : le volet a-t-il quoi que ce soit à montrer ? Sinon `base.html` ne rend PAS
    # l'`<aside>` — et le corps récupère la largeur que le CSS lui réservait (classe
    # `wama-sans-volet`). Sans ce dernier point, retirer les cadres laisserait une bande
    # vide de 360 px : on aurait déplacé le décor au lieu de l'enlever.
    d['actif'] = any(d[k] for k in SECTIONS)
    d['arrangeable'] = bool(arrangeable)
    # Ce que la page MASQUE, et cela seul : un gabarit rendu sans déclaration garde le cadre entier.
    d['hides'] = {part: True for part, shown in zip(FRAME, (header, left, footer)) if not shown}
    return d


@dataclass(frozen=True)
class PanelSlot:
    """Une section du volet comme emplacement de la disposition commune : la COLONNE du volet
    (`zone='panel'`, une colonne), son ordre (`y`) et sa hauteur de départ (`h`, en rangées de la
    grille, 11,5 px depuis le 2026-12-21 — `surfaces.ROW_HEIGHT`) — dans la colonne du volet, une brique est à la hauteur de son contenu
    (2026-10-30 ; la règle vit dans la disposition commune, `wama-brick-layout.js`
    `followsContent`, selon la zone où la brique EST) : la colonne défile d'un seul tenant,
    jamais chaque brique. `element` : l'identifiant que `base.html` donne à la section, jamais
    renommé (l'inspecteur le lit)."""
    id: str
    element: str
    y: int
    h: int
    x: int = 0
    w: int = 1
    zone: str = 'panel'
    #: Une brique du CENTRE se trouve par sa marque (`data-wama-brick="<kind>"`) et son domaine,
    #: pas par un identifiant : les pièces communes la rendent une fois par domaine. Une brique du volet
    #: GAUCHE (`zone='left'`) aussi : tout ce que le gabarit marque de sa clé lui appartient.
    kind: str = ''
    domain: str = ''
    title: str = ''
    #: À la hauteur de son contenu (`wama-brick-layout.js`, `sized`) : on la déplace et on règle sa
    #: largeur, sa hauteur suit ce qu'elle montre.
    fit: bool = False
    #: La brique du REGISTRE (`surfaces.BRICKS`) que porte une section du volet (2026-10-29) : ce
    #: qui dit qu'elle est sur la page, pour l'aide de la page (`page_controls_config`).
    brick: str = ''
    #: Se replie-t-elle à son titre, disposition figée ? La déclaration de `surfaces.BrickSlot`.
    collapsed: bool | None = None
    #: Le VOLET (`surfaces.SIDE_PANELS`) dont elle est un ONGLET tant que le compte ne l'a pas mise ailleurs
    #: (2026-12-25, la palette) ; vide : elle est dans sa zone.
    dock: str = ''

    def to_dict(self) -> dict:
        from wama.common.surfaces import brick_height, brick_limits, brick_opacity_default, brick_sections
        return {'id': self.id, 'element': self.element, 'x': self.x, 'y': self.y, 'w': self.w,
                'h': self.h, 'zone': self.zone, 'kind': self.kind, 'domain': self.domain,
                'title': self.title, 'fit': self.fit, 'brick': self.brick,
                **({'collapsed': self.collapsed} if self.collapsed is not None else {}),
                **({'dock': self.dock} if self.dock else {}),
                # Sa nature de hauteur (`surfaces.brick_height`, 2026-12-19) et ce que la brique du
                # registre refuse (`surfaces.brick_limits`, 2026-12-16).
                'height': brick_height(self.brick or self.kind),
                **brick_opacity_default(self.brick or self.kind), **brick_sections(self.brick or self.kind),
                **brick_limits(self.brick or self.kind)}


def _stacked(*sections) -> tuple:
    """Les emplacements dans l'ordre donné, chacun sous le précédent : `(id, élément, hauteur)`,
    et la brique du registre qu'il porte en quatrième quand il en porte une."""
    out, y = [], 0
    for slot_id, element, h, *brick in sections:
        out.append(PanelSlot(slot_id, element, y, h, brick=(brick or [''])[0]))
        y += h
    return tuple(out)


#: Les sections du volet, dans l'ordre de `base.html`. Une section absente de la page (non
#: déclarée, ou l'assistant désactivé) n'a pas de panneau.
PANEL_SLOTS = _stacked(
    ('assistant', 'assistant-avatar-section', 36, 'assistant_panel'),
    ('top', 'right-panel-top', 16),             # propre à chaque page : pas une brique
    ('preview', 'media-section', 28, 'item_preview'),
    ('info', 'info-section', 24, 'item_details'),
    # Les VERSIONS et l'HISTORIQUE de la card cliquée (décision 6 du 2026-12-08,
    # `WAMA_COLLABORATION §7.0bis`) : les briques des pages d'édition, montées pour la card du volet
    # (`card_bricks`), et seulement quand elle en a — gardée pour l'une, un geste fait pour l'autre.
    ('versions', 'versions-section', 20, 'card_versions'),
    ('history', 'history-section', 20, 'card_history'),
    ('settings', 'settings-section', 40, 'settings_panel'),
    ('actions', 'actions-section', 16, 'inspector_panel'),
)


def card_bricks() -> dict:
    """Les briques de SURFACE que le volet monte pour la card qu'on y regarde, `{section: brique}` —
    celles des `PANEL_SLOTS` qui ne sont pas des briques de page (leur script s'inscrit au noyau des
    surfaces, `WamaSurface.view` les monte hors d'une page d'édition). Lu par le détail d'une card
    (`detail_registry.unified_detail`), qui dit leurs scripts, et par le volet (`wama-inspector.js`)."""
    from wama.common.surfaces import BRICKS
    return {slot.id: slot.brick for slot in PANEL_SLOTS
            if slot.brick in BRICKS and not BRICKS[slot.brick].is_page}


#: Les briques que le CENTRE d'une page peut contenir (étape ④), par leur clé au registre des briques
#: (`surfaces.BRICKS`, qui porte leur nom et le gabarit qui les monte), dans l'ordre où les pages
#: les rendent le plus souvent — le module les empile dans l'ordre de LA page — et leur hauteur de
#: départ en rangées. Lesquelles une page contient, c'est elle qui le déclare (`centre_kinds`).
#: Ce qui suit son contenu (`PanelSlot.fit`) se lit de la NATURE de hauteur de la
#: brique au registre (`UIBrick.height`, 2026-12-19) : la card, la progression et la barre suivent
#: leur contenu ; la file défile (elle a une hauteur qu'on règle, elle s'allonge sans fin). La pièce
#: commune qui monte chacune pose la marque `data-wama-brick="<clé>"`.
CENTRE_BRICKS = (
    ('entry_card', 12),
    ('global_progress', 4),
    ('toolbar', 4),
    ('queue', 48),
    ('catalog_header', 4),
    ('catalog_intro', 8),
    ('catalog_stats', 4),
    ('brick_opacity', 8),
    ('catalog_addition', 4),
    ('catalog_reports', 8),
    ('catalog_grid', 48),
    # Étape ④ (2026-12-30) : ce que portent les pages qui ne sont ni une file ni une liste.
    ('reading', 48),
    ('record_sheet', 24),
    ('settings_table', 48),
    ('bulk_actions', 4),
    ('calendar', 48),
    ('discussion', 40),
    ('app_launcher', 48),
    ('about_wama', 24),
    ('profile_identity', 16),
    ('profile_access', 16),
    ('profile_directory', 24),
    ('profile_unit', 24),
    ('profile_language', 8),
    ('profile_measures', 8),
    ('profile_look', 32),
    ('profile_preview', 8),
    ('profile_notifications', 24),
    ('profile_retention', 16),
    ('profile_cloud', 24),
    ('profile_password', 24),
)

#: Ce que contient le centre d'une page de FILE — toute app du catalogue —, un jeu par domaine.
QUEUE_BRICKS = ('entry_card', 'global_progress', 'toolbar', 'queue')

#: Ce que contient le centre d'un CATALOGUE du menu (`register_account_page(centre=…)`), dans l'ordre de
#: `common/catalog_page.html`, le même pour toutes. Ce qu'une page a de plus : `catalog_bricks`.
CATALOG_BRICKS = ('catalog_header', 'catalog_stats', 'catalog_intro', 'toolbar', 'catalog_grid')


def catalog_bricks(*extra: str) -> tuple:
    """Ce que contient une page de liste ou de registre qui a quelque chose EN PLUS (`extra` : un formulaire d'ajout, un
    réglage) : les cinq briques de toutes, dans leur ordre, et ce plus entre la présentation et la barre."""
    return CATALOG_BRICKS[:3] + extra + CATALOG_BRICKS[3:]


#: Les briques que la page « DIRECT » REÇOIT (2026-11-28, `CARD_DESIGN §11.8` exigence 6), par leur
#: clé au registre des briques (`surfaces.BRICKS`) : des briques DU CENTRE, marquées par leur pièce
#: commune (`data-wama-brick`), que Direct emprunte à la file le temps où il est montré — la même
#: brique, déplacée, jamais recopiée (`wama-direct.js`). Ajouter une brique à Direct = une clé ici.
DIRECT_BRICKS = ('entry_card',)


def direct_bricks() -> list:
    """Les briques de Direct, dans l'ordre déclaré — seulement des briques du CENTRE connues du
    registre (une clé inconnue, ou une section du volet, n'a pas de marque à suivre)."""
    from wama.common.surfaces import BRICKS
    centre = {kind for kind, _h in CENTRE_BRICKS}
    return [key for key in DIRECT_BRICKS if key in BRICKS and key in centre]


#: Ce que le volet droit d'une page peut porter EN PLUS de l'élément choisi (2026-12-31, demande de Fabien : « "Détail de
#: l'élément" est censé être pour un élément de la liste, pas la brique de gestion des modèles ») : ce qui règle ou
#: gère la PAGE, par leurs clés au registre des briques. Une brique MÈRE y vaut ses filles, rangées comme elle le
#: déclare. Une page dit lesquelles elle a (`register_account_page(panel=…)`), sous la fiche et ses actions.
PANEL_TOOLS = ('model_management', 'proposals', 'wama_processes', 'recall_levels', 'my_connections', 'api_token',
               'search_engine', 'outline')


def _page_kinds(page: str, field: str, user=None) -> tuple:
    """Les briques que la page `page` déclare sous `field` (`centre`, `panel`) ; avec `user`, sans celles qu'elle réserve
    à d'autres comptes (`brick_access`), jugées comme l'ouverture d'une page."""
    from django.urls import reverse

    from wama.accounts.permissions import can_open_page
    from wama.common.app_registry import page_entry
    entry = page_entry(view_of(page)) or {}
    kinds, reserved = entry.get(field) or (), entry.get('brick_access') or {}
    if user is None or not set(reserved) & set(kinds):
        return kinds
    path = reverse(entry['url_name'])
    return tuple(k for k in kinds if k not in reserved or can_open_page(user, reserved[k], path))


def tool_slots(page: str, user=None) -> tuple:
    """Les briques que le volet droit de `page` porte sous la fiche de l'élément (`PANEL_TOOLS`), l'une sous l'autre à la
    suite des sections communes ; une brique mère y est ses filles, que sa composition réunit (`declared_nests`)."""
    from wama.common.surfaces import BRICKS
    keys = [k for key in _page_kinds(page, 'panel', user) for k in BRICKS[key].contains or (key,)]
    start = PANEL_SLOTS[-1].y + PANEL_SLOTS[-1].h
    return tuple(PanelSlot(key, '', start + i * 24, 24, kind=key, brick=key, title=BRICKS[key].name)
                 for i, key in enumerate(keys))


def centre_kinds(page: str, user=None) -> tuple:
    """Ce que la brique mère « Zone centrale » CONTIENT sur la page `page`, par leurs clés au registre
    des briques (2026-12-30) : les briques de la file pour une app du catalogue ; pour une page du
    menu, ce qu'elle déclare (`app_registry.register_account_page(centre=…)`) ; rien pour une autre.
    Lu de la clé seule, sans requête : la page, sa palette et l'assistant disent la même chose. `user` : sans les
    briques que la page réserve à d'autres comptes (`_page_kinds`)."""
    from wama.common.app_registry import APP_CATALOG
    return QUEUE_BRICKS if page in APP_CATALOG else _page_kinds(page, 'centre', user)


def centre_slots(page: str, user=None) -> tuple:
    """Les emplacements du centre de la page `page`, un par brique qu'il contient (`centre_kinds`) : un
    jeu par domaine quand l'app en a plusieurs (onglets de l'imager, de l'enhancer —
    `<kind>-<domaine>`), sinon un seul. Toute la largeur de la grille, l'une sous l'autre."""
    from wama.common.surfaces import BRICKS, GRID_COLUMNS, brick_height
    from wama.common.utils.app_modes import get_domains, has_domain_tabs
    domains = get_domains(page) if page and has_domain_tabs(page) else [{}]
    kinds, heights = centre_kinds(page, user), dict(CENTRE_BRICKS)
    out, y = [], 0
    for domain in domains:
        key = domain.get('id', '')
        label = domain.get('label') or key
        for kind in kinds:
            title, h = BRICKS[kind].name, heights[kind]
            fit = brick_height(kind) == 'content'
            out.append(PanelSlot(f'{kind}-{key}' if key else kind, '', y, h, x=0, w=GRID_COLUMNS,
                                 zone='grid', kind=kind, domain=key, fit=fit,
                                 title=f'{title} — {label}' if key else title))
            y += h
    return tuple(out)


def left_slots() -> tuple:
    """Les briques du volet GAUCHE (2026-12-24, `WAMA_VOLETS §3-ter`, 4.4) : ce que CONTIENT la brique
    composée « Explorateur » (`surfaces.EXPLORER_BRICK`), dans son ordre, l'une sous l'autre — les mêmes sur
    toute page ; une brique mère y est ses filles, que `declared_nests` réunit. Une hauteur de départ : chacune suit
    son contenu. Et la PALETTE des briques (2026-12-25), en onglet de ce volet."""
    from wama.common.surfaces import BRICKS, EXPLORER_BRICK, PALETTE_BRICK
    keys = (*(k for key in BRICKS[EXPLORER_BRICK].contains for k in BRICKS[key].contains or (key,)), PALETTE_BRICK)
    return tuple(PanelSlot(key, '', i * 24, 24, zone='left', kind=key, brick=key, title=BRICKS[key].name,
                           dock='left_panel' if key == PALETTE_BRICK else '') for i, key in enumerate(keys))


def side_nests() -> dict:
    """Les compositions que les VOLETS portent d'origine (2026-12-28 le gauche, « Mes fichiers » ; 2026-12-31 le droit,
    « Gestion des modèles ») : leurs briques mères, `{tête: composition nommée}`, dans la forme d'une disposition gardée."""
    from wama.common.surfaces import BRICKS, EXPLORER_BRICK, named_nest
    return {BRICKS[key].contains[0]: named_nest(key)
            for key in (*BRICKS[EXPLORER_BRICK].contains, *PANEL_TOOLS) if BRICKS[key].composition}


def declared_nests(declared) -> dict:
    """Celles dont part la page `declared` — page d'app ou d'édition : les mères dont elle porte toutes les filles ; {}
    pour une autre (une card a la sienne, `_PanelDeclaration.nests`)."""
    from wama.common.surfaces import SIDE_ZONES, nest_ids, page_slots
    here = {slot.id for slot in page_slots(declared) if getattr(slot, 'zone', '') in SIDE_ZONES} if declared else set()
    return {head: node for head, node in side_nests().items() if here.issuperset(nest_ids(node))}


@dataclass(frozen=True)
class _PanelDeclaration:
    """Ce que `surfaces.clean_layout` lit d'une page de briques : ses emplacements ; et ce que la page
    laisse faire de ses briques (`surfaces.arranging`). Une brique COMPOSÉE qui s'arrange seule (la card,
    2026-12-24) y met la composition dont elle part (`nests`) et les seuls gestes qu'elle sait rendre
    (`gestures` ; vide : tous)."""
    slots: tuple
    arranging: str = 'all'
    nests: dict = field(default_factory=dict, hash=False, compare=False)
    gestures: tuple = ()


def declaration(page: str, user=None) -> _PanelDeclaration:
    """Les emplacements de la page `page` : les sections du volet droit, ce que la page y ajoute (`tool_slots`), les
    briques du centre, puis celles du volet gauche. Ce qu'une page d'app laisse faire de ses briques est la clé `arranging` de
    l'app (`APP_CATALOG`) ; toute autre page laisse tout faire. La clé `card_layout.CARD_PAGE` désigne les
    CARDS des files : leurs parts, dans la composition que la brique « Card » déclare. `user` : la page telle que CE
    compte la voit (`centre_kinds`) ; sa disposition, lue ou écrite, ne dit donc rien d'une brique qu'il n'a pas."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.card_layout import CARD_GESTURES, CARD_PAGE
    if page == CARD_PAGE:
        from wama.common.surfaces import BRICKS, CARD_BRICK, GRID_COLUMNS
        card = BRICKS[CARD_BRICK]
        return _PanelDeclaration(
            tuple(PanelSlot(key, '', i * 8, 8, x=0, w=GRID_COLUMNS, zone='grid', kind=key, brick=key,
                            title=BRICKS[key].name) for i, key in enumerate(card.contains)),
            nests={card.contains[0]: card.composition}, gestures=CARD_GESTURES)
    return _PanelDeclaration(PANEL_SLOTS + tool_slots(page, user) + centre_slots(page, user) + left_slots(),
                             (APP_CATALOG.get(page) or {}).get('arranging') or 'all')

#: Le nom du réglage utilisateur (`UserAppSetting`, sous la clé de la page) qui garde la disposition.
LAYOUT_SETTING = 'panel_layout'
#: Une clé de page : un espace de noms d'URL ou un nom de vue.
PAGE_KEY = re.compile(r'^[A-Za-z_][\w-]{0,63}$')
#: Le préfixe du réglage qui garde l'agencement CHOISI d'une page (le pk de sa ligne), sous l'app de
#: la page : `layout_choice.<page>`. À part des dispositions gardées (`panel_layout`,
#: `surface_layout.<clé>`) — un choix n'est pas une page disposée (`_stored_pages` ne le lit pas).
CHOICE_SETTING_PREFIX = 'layout_choice.'
#: Réglage du compte, sous la clé `card` : il a choisi une DENSITÉ après avoir agencé ses cards — elle passe
#: devant, son agencement reste gardé (`card_layout.card_state`). Agencer, ou choisir un agencement, le retire.
DENSITY_FIRST = 'density_first'
#: Réglage du compte (2026-12-26, décision de Fabien : « un cadre léger partout », modifiable à la main) :
#: l'opacité du cadre et du fond des briques, cadenas fermé, en pour cent — UNE valeur pour toutes les pages, lue par
#: `wama-brick-rest.css` (`--wama-account-opacity`). Une brique peut en DÉCLARER une (`UIBrick.opacity`), et un
#: agencement en donner une à chacune des siennes (`clean_layout`, `opacity`) : elles passent devant (2026-12-31).
OPACITY_SETTING, DEFAULT_OPACITY = 'brick_opacity', 35


def brick_opacity(user) -> int:
    """L'opacité des briques de ce compte, cadenas fermé (0 à 100) ; `DEFAULT_OPACITY` sans compte ou sans
    choix. Lue sur toute page : une panne du store rend le défaut, jamais une page en erreur."""
    if not getattr(user, 'is_authenticated', False):
        return DEFAULT_OPACITY
    try:
        from wama.common.utils.user_settings import get_user_app_setting
        value = get_user_app_setting(user, 'common', OPACITY_SETTING, DEFAULT_OPACITY)
        return value if isinstance(value, int) and 0 <= value <= 100 else DEFAULT_OPACITY
    except Exception:
        return DEFAULT_OPACITY


def declared_opacity_css() -> str:
    """Les opacités que DÉCLARENT les briques, en CSS : une page qui n'est pas montée en grille les lit de là
    (`base.html`), par la marque d'une brique du centre ou l'identifiant d'une section du volet droit. Montée, le moteur
    les pose lui-même, avec celles de l'agencement (`WamaLayout.paintOpacity`)."""
    from wama.common.surfaces import BRICKS
    marks = {}
    for key, brick in BRICKS.items():
        if brick.opacity is not None:
            marks.setdefault(brick.opacity, []).append(f'[data-wama-brick={key}]')
            marks[brick.opacity] += [f'#{slot.element}' for slot in PANEL_SLOTS if slot.brick == key]
    return ''.join(f"{','.join(names)}{{--wama-brick-opacity:{said}%}}" for said, names in sorted(marks.items()))


def opacity_percent(value) -> int:
    """`value` lu comme une opacité, de 0 à 100 ; `ValueError` sinon. UNE règle : le réglage du compte, l'assistant."""
    try:
        percent = round(float(value))
    except (TypeError, ValueError, OverflowError):
        percent = -1
    if isinstance(value, bool) or not 0 <= percent <= 100:
        raise ValueError("L'opacité des briques va de 0 à 100 %.")
    return percent


def save_brick_opacity(user, value) -> int:
    """Garde l'opacité choisie, `None` revient au défaut ; `ValueError` pour ce qui n'est pas de 0 à 100."""
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    if value is None:
        clear_user_app_settings(user, 'common', [OPACITY_SETTING])
        return DEFAULT_OPACITY
    percent = opacity_percent(value)
    save_user_app_settings(user, 'common', {OPACITY_SETTING: percent})
    return percent


def page_key_of(view: str) -> str:
    """La clé de la page que sert la route `view` (`common:journal`) — une clé par page (2026-12-30) : la
    page `index` d'un espace de noms a le nom de cet espace, le plus proche (`transcriber`,
    `cam_analyzer` sous `wama_lab`) ; toute autre y ajoute sa route (`common-journal`) ; sans espace de
    noms, le nom de la vue (`home`). '' si rien ne la nomme."""
    *spaces, name = (view or '').split(':')
    key = name if not spaces else spaces[-1] if name == 'index' else f'{spaces[-1]}-{name}' if name else ''
    return key if PAGE_KEY.match(key) else ''


def page_key(request) -> str:
    """La clé de la page demandée (`page_key_of`), sous laquelle se garde sa disposition ; '' si rien ne
    la nomme."""
    match = getattr(request, 'resolver_match', None)
    return page_key_of(':'.join((*match.namespaces, match.url_name or ''))) if match is not None else ''


@lru_cache(maxsize=2)
def _views_by_key(resolver) -> dict:
    """`{clé de page: route}` de toutes les routes nommées de `resolver` — lues une fois par processus."""
    out = {}

    def walk(patterns, spaces):
        for entry in patterns:
            if hasattr(entry, 'url_patterns'):
                walk(entry.url_patterns, (*spaces, entry.namespace) if entry.namespace else spaces)
            elif entry.name:
                view = ':'.join((*spaces, entry.name))
                out.setdefault(page_key_of(view), view)

    walk(resolver.url_patterns, ())
    out.pop('', None)
    return out


def view_of(page: str) -> str:
    """La route de la page de clé `page` — l'inverse de `page_key_of` ; '' si aucune ne la sert."""
    from django.urls import get_resolver
    return _views_by_key(get_resolver()).get(page, '')


def page_named(name: str) -> str:
    """La clé de la page que `name` désigne : une clé de page, ou celle que l'assistant connaît d'une page
    (`navigation.navigable_pages`, par `open_page` ou celle où se trouve le compte) — une entrée du menu
    (`journal`, `licenses`), une scène (`scene:licenses`). '' si aucune page servie ne porte ce nom : une
    disposition ne se garde que pour une page."""
    from wama.common.app_registry import APP_CATALOG, account_pages
    from wama.common.scenes import get_scene
    if name in APP_CATALOG or view_of(name):
        return name
    scene = get_scene(name[len('scene:'):]) if name.startswith('scene:') else None
    if scene is not None:
        return page_key_of(scene.page_url_name or 'common:scene')
    return next((page_key_of(p['url_name']) for p in account_pages() if p['key'] == name), '')


def layout_of(user, key: str, read: tuple | None = None) -> dict:
    """La disposition du volet que `user` a gardée pour la page `key` (`clean_layout`), `stored` à
    vrai ; à défaut, aucune — FIGÉE : le volet d'avant, tant que rien n'a été disposé. `read` : ce que
    `read_layout_settings` a déjà lu."""
    from wama.common.surfaces import clean_layout
    if not key:
        return declared_layout_of(None)
    declared = declaration(key, user)
    if not lets_arrange(declared, 'resize'):
        return default_layout(key, declared)
    stored, choice = read or read_layout_settings(user, key, LAYOUT_SETTING, key)
    if isinstance(stored, dict):
        try:
            kept = dict(clean_layout(declared, stored), stored=True)
        except ValueError:
            kept = None
        if kept is not None:
            return kept_or_default(key, declared, kept)
    # Rien de disposé : l'agencement qu'il a CHOISI, sinon la disposition par défaut — un agencement
    # validé, sinon la déclarée.
    return chosen_layout(user, key, declared, choice) or default_layout(key, declared)


def lets_arrange(declared, level: str) -> bool:
    """La page `declared` laisse-t-elle faire ce que demande le niveau `level` (`surfaces.ARRANGE_LEVELS`),
    disposition modifiable ? Une page qui ne laisse rien faire montre sa disposition par défaut à tous."""
    from wama.common.surfaces import ARRANGE_LEVELS, arranging
    levels = list(ARRANGE_LEVELS)
    return levels.index(arranging(declared)['open']) >= levels.index(level)


def _held(home: dict, level: str) -> str:
    """Pourquoi un geste de niveau `level` ne se fait pas sur la page `home` ; '' s'il se fait."""
    from wama.common.surfaces import ARRANGE_LEVELS
    declared = home['declaration']
    return '' if lets_arrange(declared, level) else (
        f"La page « {home['page']} » ne laisse que {ARRANGE_LEVELS[declared.arranging]} de sa disposition."
        if lets_arrange(declared, 'resize') else f"La disposition de la page « {home['page']} » ne se modifie pas.")


def beyond_level(page: str, declared, layout: dict) -> str:
    """Le niveau que demande la disposition `layout` et que la page ne laisse pas (`surfaces.ARRANGE_LEVELS`), dit
    contre son défaut ; '' quand elle s'y tient. Lue à l'ÉCRITURE (`keep_layout`) et à la LECTURE
    (`kept_or_default`) : une page qui ne laisse que redimensionner montre sa disposition, aux tailles du compte.
    L'ORDRE seul n'y est pas confronté : grandir une brique le change aussi, celles du dessous descendent."""
    from wama.common.surfaces import NEST_DIRECTIONS, inner_side_panel, side_panel_edge
    if lets_arrange(declared, 'all'):
        return ''

    def frame(node):
        way = next((d for d in NEST_DIRECTIONS if d in node), None)
        return node['brick'] if way is None else (way, *(frame(kid) for kid in node[way]))

    def carried(kept):
        return set(kept.get('removed') or []), set(kept.get('added') or [])

    def placed(kept):
        return (sorted(map(str, (frame(node) for node in (kept.get('nests') or {}).values()))),
                sorted(tuple(group['ids']) for group in (kept.get('tabs') or {}).values() if len(group['ids']) > 1),
                {edge: rows for edge, rows in (kept.get('docked') or {}).items() if rows},
                {i for i, on in (kept.get('collapsed') or {}).items() if on},
                {i: place['zone'] for i, place in (kept.get('slots') or {}).items()
                 if place.get('zone') and place['zone'] != declared_zone.get(i, place['zone'])},
                [side_panel_edge(kept.get('side_panels'), panel) for panel in ('left_panel', 'right_panel')],
                inner_side_panel(kept.get('side_panels'), kept.get('docked')))

    declared_zone = {slot.id: getattr(slot, 'zone', 'grid') for slot in declared.slots}
    base = default_layout(page, declared)
    if carried(layout) != carried(base):
        return 'all'
    return 'move' if not lets_arrange(declared, 'move') and placed(layout) != placed(base) else ''


def read_layout_settings(user, app: str, setting: str, page: str, *more: str) -> tuple:
    """`(disposition gardée, pk choisi, …)` de la page `page` pour `user` — et les réglages `more` — LUS ENSEMBLE : un réglage
    absent n'entre jamais au cache (`user_settings._read`), et une page sans agencement paierait sinon
    deux requêtes à chaque affichage au lieu d'une (relecture du 2026-12-09)."""
    from wama.common.utils.user_settings import get_user_app_settings
    if not getattr(user, 'is_authenticated', False):
        return (None, None, *(None for _name in more))
    choice_name = f'{CHOICE_SETTING_PREFIX}{page}'
    found = get_user_app_settings(user, app, {setting: None, choice_name: None, **dict.fromkeys(more)})
    return (found[setting], found[choice_name], *(found[name] for name in more))


def chosen_layout(user, page: str, declared, pk) -> dict | None:
    """L'agencement que `user` a CHOISI pour la page `page` (« Choisir », la page « Agencements »)
    — None sans choix. « Adopter » recopiait l'agencement dans la page ; un CHOIX le relit à chaque
    affichage, donc il SUIT sa source (décision de Fabien, `WAMA_COLLABORATION §4.8`, 2026-12-08 —
    comme un thème choisi, `charter:<pk>`) : modifiée, elle change pour lui ; retirée, ou plus
    partagée avec lui, la page reprend son défaut. Une page qu'il a disposée passe devant (le
    lecteur ne l'appelle qu'à défaut) : elle n'est jamais écrasée. FIGÉ, `stored` faux, `chosen` =
    le pk de la ligne. `pk` : son choix (`read_layout_settings`), None sans choix."""
    from wama.common.surfaces import clean_layout
    if not getattr(user, 'is_authenticated', False) or not isinstance(pk, int):
        return None
    from wama.common.services.page_layouts import visible_layouts
    row = visible_layouts(user).filter(pk=pk, page=page).first()
    if row is None:
        return None
    try:
        return dict(clean_layout(declared, dict(row.layout or {})), frozen=True, stored=False,
                    chosen=row.pk)
    except ValueError:
        return None


def choose_layout(user, home: dict, pk: int) -> None:
    """`user` CHOISIT l'agencement `pk` pour la page `home` (`layout_home`) : sa disposition gardée
    est retirée (la page le dit avant le geste) et le choix posé — la page le relit désormais
    (`chosen_layout`)."""
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    clear_user_app_settings(user, home['app'], [home['setting'], DENSITY_FIRST])
    save_user_app_settings(user, home['app'], {f"{CHOICE_SETTING_PREFIX}{home['page']}": int(pk)})


def choice_of(user, home: dict):
    """Le pk de l'agencement que `user` a choisi pour la page `home`, ou None."""
    from wama.common.utils.user_settings import get_user_app_setting
    pk = get_user_app_setting(user, home['app'], f"{CHOICE_SETTING_PREFIX}{home['page']}")
    return pk if isinstance(pk, int) else None


def kept_or_default(page: str, declared, kept: dict) -> dict:
    """La disposition gardée `kept`, sauf quand elle ne change RIEN à ce que la page déclare et
    qu'un agencement validé existe : le défaut validé passe alors (2026-12-06). Un cadenas ouvert
    puis refermé gardait une disposition (mesuré : six des treize d'un compte) — elle ne doit pas
    masquer le nouveau défaut, qu'aucun « Rétablir » ne lui offrirait : la page « Agencements » ne
    la liste pas. UNE règle pour les pages d'app et les surfaces (`surface_views._layout_of`).
    Depuis, un enregistrement qui ne change rien au défaut n'est plus gardé (`keep_layout`) ;
    comparer aussi aux agencements plus anciens masquerait la disposition de leur AUTEUR, qui l'a
    voulue. Le défaut passe aussi devant une disposition gardée AVANT que la page dise un niveau qui ne la
    permet plus (`beyond_level`) : rien, sur la page, ne permettrait de la défaire."""
    if beyond_level(page, declared, kept):
        return default_layout(page, declared)
    served = system_layouts(page, declared)
    if not served:
        return kept
    full = declared.with_added(kept.get('added') or []) if hasattr(declared, 'with_added') else declared
    return served[0] if not layout_changes(full, kept) else kept


def kept_unless_default(page: str, declared, kept: dict) -> bool:
    """Faut-il GARDER la disposition `kept` qu'un compte enregistre (`clean_layout` fait) ? Non
    quand elle ne change rien au défaut de la page (`default_layout`) : le compte retombe sur le
    défaut, et un défaut validé plus tard l'atteindra (2026-12-06). Lue par l'écriture commune
    (`keep_layout`) et par la proposition d'un agencement (`page_layouts.propose`)."""
    base = default_layout(page, declared)
    full = (declared.with_added([*(base.get('added') or []), *(kept.get('added') or [])])
            if hasattr(declared, 'with_added') else declared)
    return bool(layout_changes(full, kept, base))


def checked_layout(home: dict, raw: dict) -> dict:
    """La disposition `raw` de la page `home`, validée : lisible (`clean_layout`), et dans ce que la page laisse faire.
    Lue par ce qui la garde pour un compte (`keep_layout`) et sur une app publiée (`published_apps.keep_layout`)."""
    from wama.common.surfaces import clean_layout
    if _held(home, 'resize'):
        raise ValueError(_held(home, 'resize'))
    layout = clean_layout(home['declaration'], raw)
    if getattr(home['declaration'], 'nests', None):
        from wama.common.utils.card_layout import canonical
        layout = canonical(home['declaration'], layout)
    asked = beyond_level(home['page'], home['declaration'], layout)
    if asked:
        raise ValueError(_held(home, asked))
    return layout


def keep_layout(user, home: dict, raw: dict) -> dict:
    """GARDE pour `user` la disposition `raw` de la page `home` (`layout_home`) : validée par la
    règle commune (`clean_layout`, `ValueError` si elle est illisible), écrite à sa place — ou
    retirée quand elle ne change rien au défaut (`kept_unless_default` : le compte suit le défaut).
    Rend la disposition validée. UNE écriture (revérification du 2026-12-06) pour le volet d'une
    page, une surface, retirer ou poser une brique, et adopter un agencement — les deux routes
    d'enregistrement en portaient chacune une copie."""
    from wama.common.utils.card_layout import always_kept
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    layout = checked_layout(home, raw)
    if (kept_unless_default(home['page'], home['declaration'], layout)
            or (getattr(home['declaration'], 'nests', None) and always_kept(user))):
        save_user_app_settings(user, home['app'], {home['setting']: layout})
    else:
        clear_user_app_settings(user, home['app'], [home['setting']])
    # Disposer sa page quitte l'agencement CHOISI (`chosen_layout`) : c'est la sienne, désormais — et pour
    # les cards, la densité qui passait devant.
    clear_user_app_settings(user, home['app'], [f"{CHOICE_SETTING_PREFIX}{home['page']}", DENSITY_FIRST])
    return layout


def layout_mark(layout: dict) -> str:
    """L'EMPREINTE de la disposition qu'un compte garde, telle qu'on vient de la lire ; '' quand il n'en garde
    pas. La page la renvoie avec son enregistrement (`keep_sent`). L'onglet ouvert — d'un groupe, d'un volet — et
    le cadenas n'en sont pas :
    un état de lecture, qu'une autre page ouverte peut avoir changé sans rien ranger."""
    from wama.common.surfaces import nest_shape
    if not layout.get('stored'):
        return ''
    kept = {key: layout.get(key) or None for key in ('slots', 'docked', 'removed', 'added', 'collapsed', 'side_panels')}
    kept['side_panels'] = {panel: said for panel, said in (
        (panel, {k: v for k, v in said.items() if k != 'front'})
        for panel, said in (layout.get('side_panels') or {}).items()) if said} or None
    for own in ('opacity', 'sections'):   # dits seulement quand ils le sont : l'empreinte d'avant reste la même
        if layout.get(own):
            kept[own] = layout[own]
    kept['nests'] = [nest_shape(node) for node in (layout.get('nests') or {}).values()]
    kept['tabs'] = [group['ids'] for group in (layout.get('tabs') or {}).values()]
    return hashlib.sha1(json.dumps(kept, sort_keys=True).encode()).hexdigest()[:16]


def arranged_elsewhere(where: str, seen, now: str, sender: str = '') -> bool:
    """La disposition gardée à `where` (empreinte `now`) vient-elle d'AILLEURS que de la page ouverte `sender`, qui avait lu
    `seen` ? Non si c'est elle qui vient de l'écrire (`arranged_by`) : quittée dans la foulée de deux gestes, elle envoie le
    second avant d'avoir lu l'empreinte que rend le premier (2026-12-31). Un compte, une app publiée : la même question."""
    from django.core.cache import cache
    if seen is None or seen == now:
        return False
    return not (sender and cache.get(f'layout_sender:{where}') == [sender, now])


def arranged_by(where: str, sender: str, now: str) -> None:
    """Retient que la page ouverte `sender` vient d'écrire à `where` la disposition d'empreinte `now`."""
    from django.core.cache import cache

    from wama.common.utils.settings_order import KEPT_S
    if sender:
        cache.set(f'layout_sender:{where}', [sender, now], KEPT_S)


def keep_sent(user, home: dict, raw: dict, sender: str = '') -> dict:
    """L'enregistrement d'une PAGE ouverte (`home` lue pour `user`) : elle envoie sa disposition entière, qui
    écraserait en silence ce qu'un autre onglet, ou l'assistant, a gardé depuis qu'elle s'est ouverte. `raw['mark']`
    dit ce qu'elle avait lu (`layout_mark`) : autre chose est gardé → `{'error'}`, rien n'est écrit. Sinon `{'ok',
    'layout', 'mark'}` ; `ValueError` si elle est illisible (`keep_layout`). `sender` : la page ouverte qui envoie
    (`settings_order.page_of`)."""
    where = f"{user.pk}:{home['page']}"
    if arranged_elsewhere(where, raw.get('mark') if isinstance(raw, dict) else None, layout_mark(home['layout']()), sender):
        return {'ok': False, 'error': "cette page a été réorganisée ailleurs (un autre onglet, l'assistant) — "
                                      "rechargez-la pour repartir de là."}
    layout, mark = keep_layout(user, home, raw), layout_mark(home['layout']())
    arranged_by(where, sender, mark)
    return {'ok': True, 'layout': layout, 'mark': mark}


def reset_to(page: str, declared, layout: dict) -> dict | None:
    """Ce que « Par défaut » du bandeau du cadenas appelle quand le défaut de la page est un
    AGENCEMENT validé (2026-12-06) : « Rétablir » de la page « Agencements » (`reset_layout`), qui
    oublie la disposition du compte — la page, rechargée, sert l'agencement. None quand le défaut
    est la déclarée : la grille s'y remet d'elle-même (`wama-brick-layout.js`, `reset`)."""
    from django.urls import reverse
    if not (layout.get('validated') or layout.get('chosen')
            or (layout.get('stored') and system_layouts(page, declared))):
        return None
    return {'url': reverse('common:brick_layouts_reset'), 'page': page}


def declared_layout_of(declared) -> dict:
    """La disposition que la page `declared` DÉCLARE (`surfaces.declared_layout`), avec la composition dont
    elle part quand elle en a une (`_PanelDeclaration.nests`, la card)."""
    from wama.common.surfaces import clean_layout, declared_layout
    nests = getattr(declared, 'nests', None) or declared_nests(declared)
    return {**declared_layout(), **({'nests': clean_layout(declared, {'nests': nests})['nests']} if nests else {})}


def served_layout(declared, layout: dict) -> dict:
    """La disposition `layout` telle que la PAGE la reçoit : avec ce que la page laisse faire de ses briques, son
    empreinte, les compositions qu'elle déclare (« Disposition par défaut » les reforme) et le nom des briques
    mères. UNE écriture, page d'app et page d'édition."""
    from wama.common.surfaces import arranging, mother_names
    return {**layout, 'arranging': arranging(declared), 'mark': layout_mark(layout),
            'home': declared_layout_of(declared)['nests'], 'names': mother_names()}


def is_arranged(layout: dict) -> bool:
    """Le compte a-t-il disposé ce volet ? Sinon il reste celui d'avant, sans grille — une brique
    retirée compte : seule la grille sait la garer."""
    from wama.common.surfaces import PANEL_COLUMNS, SIDE_ZONES, nest_shape, panel_columns
    own = {head: nest_shape(node) for head, node in side_nests().items()}
    return not (layout.get('frozen') and not layout.get('slots')
                # Ce que la page range d'elle-même, le gabarit le montre déjà.
                and all(nest_shape(node) == own.get(head) for head, node in (layout.get('nests') or {}).items())
                and not layout.get('tabs') and not layout.get('docked') and not layout.get('removed')
                and not layout.get('added') and not layout.get('collapsed') and not layout.get('opacity')
                and not layout.get('sections')
                # Un volet en bande range ses sections côte à côte : c'est la grille qui le fait.
                and all(panel_columns(layout.get('side_panels'), zone) == PANEL_COLUMNS for zone in SIDE_ZONES))


def layout_config(request) -> dict | None:
    """Ce que `wama-panel-layout.js` lit (`base.html`) ; None sans compte ou sans page nommée. Dans une app PUBLIÉE,
    la disposition est celle de la publication (`published_apps`)."""
    from django.urls import reverse

    from wama.common.services.published_apps import current

    from wama.common.surfaces import DOCK_EDGES, GRID_COLUMNS, MAX_LAYOUT_ROWS, ROW_HEIGHT
    user = getattr(request, 'user', None)
    key = page_key(request)
    if user is None or not user.is_authenticated or not key:
        return None
    declared, shown = declaration(key, user), current(request)
    layout = shown.layout(key, declared) if shown else layout_of(user, key)
    return {'page': key, 'url': reverse('common:panel_layout', args=[key]),
            'palette_url': reverse('common:brick_palette', args=[key]),
            'propose': {'url': reverse('common:page_layout_propose'), 'page': key},
            'reset_to': reset_to(key, declared, layout),
            'key': f'wama.panel.{key}', 'layout': served_layout(declared, layout),
            'arranged': is_arranged(layout),
            'slots': [s.to_dict() for s in declared.slots], 'columns': GRID_COLUMNS,
            'row_height': ROW_HEIGHT, 'max_rows': MAX_LAYOUT_ROWS, 'dock_edges': list(DOCK_EDGES),
            **(shown.page_config(key, declared, layout) if shown else {})}


#: La bulle du premier passage des contrôles de page : montrée UNE fois par compte, gardée au
#: serveur (réglage utilisateur, sous la clé `common`).
HINT_APP = 'common'
HINT_SETTING = 'page_controls_hint_seen'


def always_there(brick) -> bool:
    """La brique de page est-elle sur TOUTES les pages ? Oui quand la page de base la charge — son
    montage est un script (la visionneuse, ouverte par l'aperçu d'une card). Une règle, lue par les
    contrôles de page, les briques d'une page (`page_bricks`) et la palette. Une brique que la page de
    base ne charge que sous condition dit où on la trouve (`found_by` : le lecteur de démonstrations)."""
    return brick.is_page and brick.mount.endswith('.js') and not brick.found_by


def own_pages(brick) -> tuple:
    """Les clés des pages d'une brique qui a SA page (`found_by`, 2026-12-08), lues des routes qu'elle
    déclare (`UIBrick.routes`) ; () pour une autre. Lues par l'assistant (`page_bricks`), qui sinon ne la
    voyait sur aucune page (revérification du 2026-12-08). Jusqu'au 2026-12-30 c'était le dossier de son
    gabarit : une page n'a plus la clé de son dossier."""
    return tuple(page_key_of(view) for view in brick.routes)


def page_groups() -> list:
    """Les PAGES où des briques de page se retrouvent ensemble, `[(où, [clés])]` (2026-12-08) — ce
    que lisent le contrôle des conflits (`BrickShortcutsTest`, le réglage d'un compte) et les
    priorités de l'aide : les pages d'application portent toutes les briques de page qui n'ont pas
    leur page à elles ; une brique qui a SA page (`found_by` : le Studio, une scène, un lecteur du
    Lab) y est avec celles que la page de base charge partout (`always_there`), pas avec les autres.
    Une règle : la recopier ferait juger un conflit sur une page qui n'existe pas. Une brique MÈRE
    (`MOTHER_BRICKS`) n'y est pas : ses touches sont celles des briques qu'elle contient, déjà là."""
    from wama.common.surfaces import BRICKS, MOTHER_BRICKS, load_all
    load_all()
    pages = [b for b in BRICKS.values() if b.is_page and b.key not in MOTHER_BRICKS.values()]
    everywhere = [b.key for b in pages if always_there(b)]
    groups = [("les pages d'application", [b.key for b in pages if not b.found_by])]
    groups += [(f"la page « {b.name} »", [b.key, *(k for k in everywhere if k != b.key)])
               for b in pages if b.found_by]
    return groups


def _overlay_config(user) -> dict:
    """Les couches de surcouche pour CE compte, et où enregistrer son choix (un visiteur : nulle
    part, son choix ne dure que la page)."""
    from django.urls import reverse

    from wama.common.utils.overlay_layers import overlay_config, user_layers
    signed_in = user is not None and getattr(user, 'is_authenticated', False)
    found = overlay_config(user, reverse('common:overlay_layers') if signed_in else '')
    found['set'] = user_layers(user)
    return found


def page_controls_config(request=None) -> dict:
    """Ce que les CONTRÔLES DE PAGE lisent (`wama-page-controls.js`, `base.html`, 2026-10-29) : les
    raccourcis des briques de PAGE, lus au registre (`UIBrick.shortcuts`), chacune avec ce qui dit
    qu'elle est sur la page (`present`) — `always` pour une brique que la page de base charge
    (son montage est un script), sinon un sélecteur dérivé de ce qui la déclare : la marque d'une
    brique du centre (`data-wama-brick`), l'élément d'une section du volet qui la porte. Une brique
    de page à raccourcis sans l'un ni l'autre n'est pas listée (garde : `PageControlsTest`) — une brique
    MÈRE (la zone centrale, un volet), dont chaque fille dit déjà les siennes."""
    from types import SimpleNamespace

    from wama.common.surfaces import (BRICKS, LAYOUT_CONTROLS, LAYOUT_HELP, LAYOUT_HINT, PAGE_HELP_SHORTCUT,
                                      key_priorities, keys_of, offered, shortcut_rows)
    from wama.common.utils.user_keys import user_keymap

    # Les touches que le compte a réglées (`WAMA_VOLETS §3-ter`, 2026-11-15) : l'aide dit les
    # touches RÉSOLUES, et la page les donne au clavier commun (`keys`).
    user = getattr(request, 'user', None)
    account_keys = user_keymap(user)
    selectors = {}
    for slot in PANEL_SLOTS:
        if slot.brick:
            selectors.setdefault(slot.brick, []).append(f'#{slot.element}')
    for kind, _h in CENTRE_BRICKS:
        selectors.setdefault(kind, []).append(f'[data-wama-brick="{kind}"]')
    for slot in left_slots():
        selectors.setdefault(slot.brick, []).append(f'[data-wama-brick="{slot.kind}"]')
    # Les touches d'une brique comprennent celles qu'elle hérite de ce qu'elle contient (l'aperçu,
    # le transport — 2026-12-08), et chacune dit sa priorité voulue (« sinon … », `key_priorities`).
    # Les priorités se lisent PAR PAGE (`page_groups`) : celles d'une brique qui a sa page ne
    # s'annoncent pas sur les pages d'application ; une brique de toutes les pages garde celles des
    # pages d'application.
    priorities = {}
    for _where, keys in page_groups():
        found = key_priorities([SimpleNamespace(brick=k, options={}) for k in keys], account_keys)
        for key in keys:
            priorities.setdefault(key, found)
    groups = []
    for brick in (b for b in BRICKS.values() if b.is_page or b.also_at):
        # Une brique de page ne reçoit aucune option : ses touches liées à une option n'y sont pas.
        shortcuts = offered(keys_of(brick, account_keys))
        if not shortcuts:
            continue
        present = ('always' if always_there(brick)
                   else ', '.join(selectors.get(brick.key, [])) or brick.found_by or brick.also_at)
        if present:
            groups.append({'brick': brick.key, 'title': brick.name, 'present': present,
                           'items': shortcut_rows(brick.key, shortcuts, priorities.get(brick.key, []))})
    config = {'shortcuts': groups, 'layout_help': LAYOUT_HELP, 'layout_controls': LAYOUT_CONTROLS,
              'layout_hint': LAYOUT_HINT,
              'help_shortcut': PAGE_HELP_SHORTCUT.to_dict(),
              # Le PRÉRÉGLAGE qu'une brique de toutes les pages donne à ce qu'elle contient
              # (`UIBrick.part_keys` — la visionneuse : ←/→ sautent pendant la lecture), lu par son
              # script au lieu d'y être recopié (revérification du 2026-12-08).
              'part_keys': {b.key: b.part_keys for b in BRICKS.values() if always_there(b) and b.part_keys}}
    # Celles des briques de PAGE et de ce qu'elles CONTIENNENT (2026-12-08 : l'aperçu et la
    # visionneuse lisent le magnéto sous le nom du transport — son réglage doit arriver au clavier
    # commun, comme l'aide le dit) ; une surface donne les siennes, son préréglage compris.
    on_pages = {key for b in BRICKS.values() if b.is_page or b.also_at for key in (b.key, *b.contained())}
    page_keys = {key: table for key, table in account_keys.items() if key in on_pages}
    if page_keys:
        config['keys'] = page_keys
    # Les COUCHES de surcouche (2026-12-19, `utils/overlay_layers.py`) : déclarées, et ce que le
    # compte montre — lues par tout dessin de la page (`WamaOverlayLayers`).
    config['overlay'] = _overlay_config(user)
    # La bulle du premier passage : pour un compte qui ne l'a jamais vue.
    if user is not None and user.is_authenticated:
        from django.urls import reverse

        from wama.common.utils.user_settings import get_user_app_setting
        config['hint'] = {'seen': bool(get_user_app_setting(user, HINT_APP, HINT_SETTING)),
                          'url': reverse('common:page_hint')}
    return config


def _brick_entry(brick, shortcuts=None) -> dict:
    """Une brique telle que l'assistant la présente : son nom, ce qu'elle fait, ses raccourcis —
    `shortcuts` : ceux que la page RÉSOUT (préréglage, réglage du compte), sinon ses défauts —
    ceux qu'elle hérite de ce qu'elle contient compris."""
    from wama.common.surfaces import keys_of
    return {'key': brick.key, 'name': brick.name, 'description': brick.description,
            # `names` : le NOM de l'action de chaque touche — ce par quoi une touche se règle
            # (`tool_api.set_brick_keys`) ; vide pour une touche que rien ne surcharge. `part` : la
            # brique FONDAMENTALE d'une touche héritée — c'est elle qui se règle (2026-12-08).
            'shortcuts': [{'keys': s.label, 'action': s.action, 'where': s.to_dict()['where'],
                           'names': list(s.names), 'part': s.part}
                          for s in (keys_of(brick) if shortcuts is None else shortcuts)]}


def page_bricks(page: str, user=None) -> dict | None:
    """Les BRIQUES d'une page, telles que l'assistant les dit (`tool_api.get_page_bricks`,
    2026-10-29 ; « l'interface d'une page » jusqu'au 2026-12-06, le mot étant gardé depuis pour
    l'interface d'une APPLICATION, choix de Fabien) : ses briques — nom, rôle, raccourcis, lus au
    registre — et comment on la réorganise (`surfaces.LAYOUT_CONTROLS`, `LAYOUT_HELP` : les textes
    que la page montre). `page` : la clé d'une page ou d'une entrée du menu (`page_named`), ou celle d'une
    surface (`<app>.<clé>`).
    None si rien ne la nomme. Les briques d'une page : celles que son centre CONTIENT (`centre_kinds`),
    les sections des volets qui en portent une et la visionneuse. Et celles dont c'est LA page
    (`own_pages`), marquées `own_page`."""
    from types import SimpleNamespace

    from wama.common.surfaces import (BRICKS, LAYOUT_CONTROLS, LAYOUT_HELP, PAGE_HELP_SHORTCUT,
                                      key_priorities, keys_of, offered, page_slots)
    from wama.common.utils.user_keys import user_keymap
    # Les raccourcis se disent tels que la page les RÉSOUT (2026-11-15) : le préréglage d'une
    # surface, puis le réglage de `user` — ce que montre l'aide « ? » de la page elle-même.
    account_keys = user_keymap(user)
    home = layout_home(page, user)
    if home is None:
        return None
    page, surface = home['page'], home['surface']
    signed_in = user is not None and getattr(user, 'is_authenticated', False)
    layout = home['layout']() if signed_in else {}
    if surface is not None:
        surface = surface.with_added(layout.get('added'))      # la page que CE compte a composée
        keys, kind, label = [slot.brick for slot in page_slots(surface)], 'surface', surface.label
        resolved = lambda k: surface.shortcuts_of(k, account_keys)                  # noqa: E731
    else:
        keys = [slot.brick for slot in home['declaration'].slots if home['declaration'].nests]     # une card
        if not keys:
            keys = list(centre_kinds(page, user))
            keys += [slot.brick for slot in home['declaration'].slots if slot.brick]
            keys += [key for key, brick in BRICKS.items() if always_there(brick)]
        kind, label = 'page', page_identity(home)['label']
        resolved = lambda k: offered(keys_of(k, account_keys))                      # noqa: E731
    # Les briques dont c'est LA page (`own_pages` : le canevas du Studio, un lecteur du Lab, une
    # scène) : sur cette page seulement, avec les briques de toutes les pages
    # (`page_groups`) — leurs priorités se lisent dans CE groupe, jamais contre les autres.
    own = [] if surface is not None else [k for k, b in BRICKS.items() if page in own_pages(b)]
    own_groups = [group for _where, group in page_groups() if group[0] in own]
    # Les emplacements que CE compte a retirés de la page (2026-12-01, `remove_brick`) : l'assistant
    # dit ce qui manque, et que la palette (`add_brick`) ou « Par défaut » le ramène ; et celles
    # qu'il peut AJOUTER (2026-12-05, `Surface.fit`) : aucune sur une page d'app.
    removed = layout.get('removed') or []
    addable = [key for key in BRICKS if surface is not None and not surface.fit(key, (), account_keys)[1]]
    present = [k for k in dict.fromkeys(keys) if k in BRICKS]
    slots = surface.slots if surface is not None else [SimpleNamespace(brick=k, options={}) for k in present]
    # Qui a la main sur une touche que deux niveaux déclarent (2026-12-08, `key_priorities`).
    said = [p['said'] for p in key_priorities(slots, account_keys)]
    for group in own_groups:
        said += [p['said'] for p in key_priorities([SimpleNamespace(brick=k, options={}) for k in group],
                                                   account_keys)]
    bricks = [_brick_entry(BRICKS[k], resolved(k)) for k in present]
    bricks += [dict(_brick_entry(BRICKS[k], offered(keys_of(k, account_keys))), own_page=True) for k in own]
    return {'page': page, 'kind': kind, 'label': label, 'removed': removed,
            'addable': [{'key': key, 'name': BRICKS[key].name} for key in addable],
            'bricks': bricks,
            'priorities': list(dict.fromkeys(said)),
            'layout': LAYOUT_CONTROLS, 'gestures': LAYOUT_HELP,
            'help': {'keys': PAGE_HELP_SHORTCUT.label, 'action': PAGE_HELP_SHORTCUT.action}}


def app_pages(app: str) -> dict:
    """Les PAGES d'une app, telles qu'elle les déclare (2026-11-15, décision de Fabien pour la
    fiche de la page des applications) : sa FILE et ses domaines (`app_modes`), puis ses pages
    D'ÉDITION (les surfaces, `surfaces.SURFACES`) — pour chacune ce à quoi elle se réserve
    (`Surface.only` : une page par nature de fichier), ses briques, et son PRÉRÉGLAGE de touches
    tel qu'il se lit (`keymap`, par brique : les raccourcis des actions qu'il déplace). La
    visionneuse n'y figure pas : elle est une brique de toutes les pages, réglée comme telle."""
    from wama.common.surfaces import BRICKS, SURFACES, load_all
    from wama.common.utils.app_modes import get_domains
    load_all()
    edit = []
    for surface in SURFACES.values():
        if surface.app != app:
            continue
        keys = []
        for brick, table in surface.keymap().items():
            moved = [f'{s.label} — {s.action}' for s in surface.shortcuts_of(brick)
                     if set(s.names) & set(table)]
            if moved:
                keys.append({'brick': BRICKS[brick].name, 'shortcuts': moved})
        reserved = [str(v) for wanted in (surface.only or {}).values()
                    for v in (wanted if isinstance(wanted, (list, tuple)) else (wanted,))]
        edit.append({'id': surface.id, 'label': surface.label, 'reserved': reserved,
                     'bricks': list(dict.fromkeys(BRICKS[s.brick].name for s in surface.slots
                                                  if s.brick in BRICKS)),
                     'keys': keys})
    return {'domains': [d.get('label') or d.get('id') for d in get_domains(app)], 'edit': edit}


def reset_layout(user, page: str) -> bool:
    """Remet la disposition de la page `page` (ou de la surface `<app>.<clé>`) à son DÉFAUT, pour
    `user` — l'agencement validé, sinon la déclarée (`default_layout`) : sa préférence est RETIRÉE
    (`clear_user_app_settings`). False si rien ne nomme cette page."""
    from wama.common.utils.user_settings import clear_user_app_settings
    home = layout_home(page)
    if home is None:
        return False
    # L'agencement CHOISI aussi (`chosen_layout`) : « Par défaut » rend le défaut de la page.
    clear_user_app_settings(user, home['app'], [home['setting'], f"{CHOICE_SETTING_PREFIX}{home['page']}", DENSITY_FIRST])
    return True


def arranged_pages(user) -> list:
    """Les pages que `user` a DISPOSÉES (2026-12-05, `WAMA_VOLETS §3-ter` marche ⑤) — celles dont
    la disposition qu'il garde CHANGE quelque chose au DÉFAUT de la page (`default_layout` : un
    agencement validé, sinon la déclarée), volet d'une page ou surface :
    `[{page, kind, label, app_label, changes, added, removed, url, default_validated, layout}]` —
    `changes` dit ce qu'elle change à la page d'ORIGINE, telle que WAMA la livre (`origin_changes`,
    la base de toute tuile de la page « Agencements »), `added`/`removed` les briques ajoutées et
    retirées, nommées par le registre ; `url` pour une page qui s'ouvre seule ('' pour une page
    d'édition, qu'on ouvre depuis sa card) ; `layout` la disposition elle-même. Lues où elles se
    gardent (`layout_home`), jamais d'une seconde liste. Une disposition gardée sans rien changer
    au défaut (le cadenas rouvert puis refermé) n'est pas une page disposée (mesuré le 2026-12-06 :
    six des treize d'un compte)."""
    out = []
    for _app, page in _stored_pages(user):
        home = layout_home(page, user)
        if home is None:
            continue
        differs, base = changes_to_default(home)
        if not differs:
            continue
        layout = home['layout']()
        changes = origin_changes(home, layout)
        named = {c['key']: c['names'] for c in changes}
        out.append({'page': page, **page_identity(home), 'changes': changes,
                    'added': named.get('added', []), 'removed': named.get('removed', []),
                    # Le défaut de la page est-il un agencement VALIDÉ (et non sa déclaration) ?
                    'default_validated': bool(base.get('validated')), 'layout': layout})
    return sorted(out, key=lambda row: row['label'].lower())


def changes_to_default(home: dict) -> tuple:
    """`(changes, défaut)` : ce que la disposition d'un compte (`home`, `layout_home(page, user)`)
    change au DÉFAUT de la page (`layout_changes` contre `default_layout`). UNE lecture pour « Mes
    pages disposées (`arranged_pages`) et pour qui prévenir d'un nouveau défaut (`arrangers_of`)."""
    surface, layout = home['surface'], home['layout']()
    base = home['default']()
    declared = (surface.with_added([*(base.get('added') or []), *(layout.get('added') or [])])
                if surface is not None else home['declaration'])
    return layout_changes(declared, layout, base), base


def page_identity(home: dict) -> dict:
    """Comment une page se NOMME, pour qui lit ses dispositions (la page « Agencements ») :
    `{kind, nature, label, app_label, url}` — l'identité de son app (`app_identity`) ; pour une page
    d'édition, sa surface et la nature de média qu'elle se réserve ; pour une page qui n'est pas celle
    d'une app, son entrée du menu et sa section (`_common_identity`) ; `url` pour une page qui s'ouvre
    seule ('' pour une page d'édition, qu'on ouvre depuis sa card). `home` : `layout_home`."""
    from django.urls import NoReverseMatch, reverse

    from wama.common.app_registry import app_identity
    from wama.common.utils.output_formats import NATURE_LABELS
    surface = home['surface']
    identity = app_identity(home['surface'].app if surface is not None else home['app'])
    label, app_label, view = identity['label'], identity['label'], identity['url_name']
    common = surface is None and not identity['declared']
    if common:
        view = view_of(home['page'])
        label, app_label = _common_identity(view, label)
    url = ''
    if surface is None and view:
        try:
            url = reverse(view)
        except NoReverseMatch:
            url = ''
    if surface is not None:
        # Deux pages d'édition d'une app peuvent porter le même nom, une par nature de média
        # (`Surface.only`) : la nature les départage, dite comme partout (`NATURE_LABELS`).
        natures = [NATURE_LABELS[v] for v in (surface.only or {}).values() if v in NATURE_LABELS]
        label = f"{label} · {surface.label}" + (f" ({', '.join(natures).lower()})"
                                                if natures else '')
    nature = "Page d'édition" if surface is not None else 'Page commune' if common else "Page d'app"
    return {'kind': 'surface' if surface is not None else 'page', 'nature': nature, 'label': label,
            'app_label': app_label, 'url': url}


def _common_identity(view: str, fallback: str) -> tuple:
    """`(nom, où la ranger)` d'une page qui n'est pas celle d'une app : son entrée du menu et la section
    de celle-ci, ou sa déclaration de page ouverte depuis une autre ; à défaut la brique dont c'est la page (une scène), sinon le nom de sa route — rangée sous
    l'app de son espace de noms, ou WAMA."""
    from wama.common.app_registry import ACCOUNT_SECTIONS, account_page_of, app_identity, opened_pages
    from wama.common.surfaces import BRICKS
    entry = account_page_of(view)
    if entry is not None:
        return entry['label'], ACCOUNT_SECTIONS[entry['section']]['label']
    opened = next((p for p in opened_pages() if p['url_name'] == view), None)
    if opened is not None:                                  # rangée avec la page d'où on l'ouvre
        origin = account_page_of(opened['parent'])
        return opened['label'], ACCOUNT_SECTIONS[origin['section']]['label'] if origin else 'WAMA'
    *spaces, name = view.split(':')
    owner = app_identity(spaces[-1]) if spaces else {'declared': False}
    brick = next((b.name for b in BRICKS.values() if view in b.routes), '')
    return (brick or (app_identity(name)['label'] if spaces else fallback),
            owner['label'] if owner['declared'] else 'WAMA')


def origin_changes(home: dict, raw: dict) -> list:
    """Ce que la disposition `raw` change à la page d'ORIGINE `home` (`layout_home`), telle que
    WAMA la livre — sa disposition DÉCLARÉE (`layout_changes` sans défaut validé). LA base de toute
    tuile de la page « Agencements » (revérification du 2026-12-06 : « Mes pages » comparait au
    défaut, la page des interfaces à la déclaration, sous les mêmes libellés) : un agencement, le
    sien comme celui d'un autre, se lit contre la même page. [] pour une disposition illisible."""
    from wama.common.surfaces import clean_layout
    surface = home['surface']
    # Relue contre la page telle qu'elle se DÉCLARE (les briques ajoutées s'y jugent), comparée à
    # la page qui les porte.
    try:
        layout = clean_layout(home['declaration'], raw or {})
    except ValueError:
        return []
    declared = (surface.with_added(layout.get('added') or []) if surface is not None
                else home['declaration'])
    return layout_changes(declared, layout)


def arrangers_of(page: str) -> list:
    """Les comptes dont la disposition de la page `page` passe DEVANT son défaut et en DIFFÈRE —
    pour qui un nouveau défaut validé ne change rien tant qu'ils ne la rétablissent pas. Une
    disposition qui ne change rien laisse passer le défaut (`kept_or_default`), une qui l'égale
    (son auteur) n'a rien à adopter : leurs comptes n'en sont pas."""
    from wama.common.utils.user_settings import setting_holders
    home = layout_home(page)
    if home is None:
        return []
    return [user for user in setting_holders(home['app'], home['setting'])
            if changes_to_default(layout_home(page, user))[0]]


def _common_order(before: list, after: list) -> set:
    """Les éléments de la plus longue suite commune aux deux ordres : ceux qui n'ont pas bougé."""
    best = [[()] * (len(after) + 1) for _ in range(len(before) + 1)]
    for i, a in enumerate(before):
        for j, b in enumerate(after):
            best[i + 1][j + 1] = (best[i][j] + (a,) if a == b else
                                  max(best[i][j + 1], best[i + 1][j], key=len))
    return set(best[-1][-1])


def layout_changes(declared, layout: dict, base: dict | None = None) -> list:
    """Ce qu'une disposition gardée CHANGE à une disposition de BASE de la page (2026-12-06,
    Fabien : voir le détail des modifications) : `base`, la déclarée à défaut — le défaut de la page
    (`default_layout`) pour dire si elle est disposée, l'origine pour une tuile (`origin_changes`). `[{key, label, names, facet}]`, dans
    cet ordre — briques ajoutées, retirées, remises, déplacées, redimensionnées, passées au volet ou
    au centre, épinglées, désépinglées, imbriquées (une forme neuve), séparées (une brique composée du
    défaut défaite), superposées en onglets, repliées à leur titre, dépliées, les volets déplacés ou
    retaillés, les opacités données à des briques, et le cadenas laissé ouvert. Vide : rien ne change, la page n'est pas disposée. Dans la colonne d'un volet, une brique suit son contenu : seul
    l'ORDRE y est une place, et seule une hauteur réglée à la main (`sized`) une taille."""
    from wama.common.surfaces import (ADDED_PREFIX, BRICKS, DOCK_EDGE_NAMES, SIDE_PANELS, SIDE_ZONES, ZONES, nest_ids,
                                      inner_side_panel, nest_label, nest_shape, page_slots, side_panel_edge,
                                      side_panel_host)
    base = base or declared_layout_of(declared)
    slots = {s.id: s for s in page_slots(declared)}

    def title(slot_id):
        slot = slots.get(slot_id)
        if slot is None:
            return slot_id
        brick = getattr(slot, 'brick', '')
        return BRICKS[brick].name if brick in BRICKS else (getattr(slot, 'title', '') or slot_id)

    def places_of(kept):
        """Chaque emplacement déclaré à sa place : la gardée, sinon la déclarée."""
        own = kept.get('slots') or {}
        return {i: own.get(i) or {'x': s.x, 'y': s.y, 'w': s.w, 'h': s.h,
                                  'zone': getattr(s, 'zone', 'grid')}
                for i, s in slots.items() if not i.startswith(ADDED_PREFIX)}

    def height(place):
        """La hauteur d'un panneau, celle qu'il a DÉPLIÉ quand il est replié à son titre."""
        return place.get('open') or place['h']

    now, was = places_of(layout), places_of(base)
    resized, sent = [], {zone: [] for zone in ZONES}
    for slot_id, place in now.items():
        zone, before = place.get('zone', 'grid'), was[slot_id]
        if zone != before.get('zone', 'grid'):
            sent[zone].append(title(slot_id))
        elif zone == 'grid' and (place['w'], height(place)) != (before['w'], height(before)):
            resized.append(title(slot_id))
        elif zone in SIDE_ZONES and place.get('sized') and height(place) != height(before):
            resized.append(title(slot_id))
    # DÉPLACÉE : une brique dont l'ORDRE a changé dans sa zone, pas une brique remontée parce
    # qu'une autre est partie (mesuré le 2026-12-06 : six « déplacées » sur une page où une seule
    # l'était) — celles hors de la plus longue suite d'ordre commune. Une brique épinglée à un
    # bord, ou rangée dans une brique composée sous sa tête, n'a plus de place à elle.
    pinned = {i for rows in (layout.get('docked') or {}).values() for row in rows for i in row}
    stacked_under = ({i for node in (layout.get('nests') or {}).values() for i in nest_ids(node)[1:]}
                     | {i for group in (layout.get('tabs') or {}).values() for i in group['ids'][1:]})
    moved = []
    for zone in ZONES:
        both = [i for i in now if now[i].get('zone', 'grid') == zone
                and was[i].get('zone', 'grid') == zone and i not in pinned | stacked_under]
        before = sorted(both, key=lambda i: (was[i]['y'], was[i]['x']))
        after = sorted(both, key=lambda i: (now[i]['y'], now[i]['x']))
        stayed = _common_order(before, after)
        moved += [title(i) for i in after if i not in stayed]

    def pins(kept):
        return {(edge, i) for edge, rows in (kept.get('docked') or {}).items()
                for row in rows for i in row if i not in SIDE_PANELS}

    def composed(kept):
        """Les briques composées : leur FORME (sens, sous-compositions, poids — une forme
        unique, `clean_layout`, sans l'onglet ouvert) vers le nom de leurs briques dans l'ordre de
        lecture. Comparer les seules briques laissait muet un passage côte à côte ↔ l'une sous l'autre face à un défaut qui
        compose les mêmes, et `keep_layout` effaçait alors la disposition (revérification du
        2026-12-21)."""
        return {json.dumps(nest_shape(node), sort_keys=True): nest_label(node, title)
                for node in (kept.get('nests') or {}).values()}

    def superposed(kept):
        """Les groupes d'onglets : leurs onglets, dans l'ordre (l'ouvert n'en est pas)."""
        return {tuple(group['ids']) for group in (kept.get('tabs') or {}).values()
                if len(group['ids']) > 1}

    def tab_name(tab):
        """Un onglet dit toutes ses briques : seule, ou celles de la composition qu'il porte."""
        node = (layout.get('nests') or {}).get(tab)
        return nest_label(node or {'brick': tab}, title)

    def folded(kept):
        """Les briques repliées à leur titre : ce que le compte en dit, sinon la page."""
        said = kept.get('collapsed') or {}
        return {i for i, s in slots.items() if said.get(i, getattr(s, 'collapsed', None) is True)}

    def said_pins(found):
        return [f"{title(i)} {DOCK_EDGE_NAMES.get(edge, edge)}" for edge, i in sorted(found)]

    def side_panel_said(panel, name):
        """Ce qui change d'un volet : sa place (son bord, contre l'autre du côté du centre, ou en onglet de
        l'autre), sa largeur, sa hauteur (en bande)."""
        def place(kept):
            sides, docked = kept.get('side_panels') or {}, kept.get('docked') or {}
            host = side_panel_host(docked, panel)
            return DOCK_EDGE_NAMES[host or side_panel_edge(sides, panel)] + (
                ", à côté de l'autre volet" if inner_side_panel(sides, docked) == panel else '')

        own, old = ((kept.get('side_panels') or {}) for kept in (layout, base))
        out = [place(layout)] if place(layout) != place(base) else []
        for field, unit in (('width', 'px'), ('height', 'px de haut')):
            size, was_size = ((kept.get(panel) or {}).get(field) for kept in (own, old))
            if size != was_size:
                out.append(f'{size} {unit}' if size else 'celle de la page' if field == 'width'
                           else 'la hauteur de la page')
        return [f"{name} : {', '.join(out)}"] if out else []

    def said(kept, slot_id):
        """L'opacité d'une brique : la sienne dans l'agencement, sinon celle qu'elle déclare, sinon le réglage du compte."""
        own = (kept.get('opacity') or {}).get(slot_id, slots[slot_id].to_dict().get('opacity'))
        return 'celle de votre compte' if own is None else f'{own} %'

    added_now, added_was = layout.get('added') or [], base.get('added') or []
    removed_now, removed_was = layout.get('removed') or [], base.get('removed') or []
    found = (('added', 'Ajoutées', [BRICKS[k].name for k in added_now
                                     if k in BRICKS and k not in added_was]),
             ('removed', 'Retirées', [title(i) for i in removed_now if i not in removed_was]),
             ('restored', 'Remises', [title(i) for i in removed_was if i not in removed_now]),
             ('moved', 'Déplacées', moved), ('resized', 'Redimensionnées', resized),
             ('to_panel', 'Passées au volet', sent['panel']),
             ('to_left', 'Passées au volet gauche', sent['left']), ('to_grid', 'Passées au centre', sent['grid']),
             ('docked', 'Épinglées', said_pins(pins(layout) - pins(base))),
             ('undocked', 'Désépinglées', said_pins(pins(base) - pins(layout))),
             ('nested', 'Imbriquées', sorted(
                 names for shape, names in composed(layout).items() if shape not in composed(base))),
             ('unnested', 'Séparées', sorted(set(composed(base).values()) - set(composed(layout).values()))),
             ('superposed', 'Superposées', [' | '.join(tab_name(i) for i in group)
                                            for group in sorted(superposed(layout) - superposed(base))]),
             ('collapsed', 'Repliées', [title(i) for i in slots if i in folded(layout) - folded(base)]),
             ('expanded', 'Dépliées', [title(i) for i in slots if i in folded(base) - folded(layout)]),
             ('side_panels', 'Volets', [
                 said for p, name in SIDE_PANELS.items() for said in side_panel_said(p, name)]),
             ('opacity', 'Opacité', [
                 f'{title(i)} : {said(layout, i)}' for i in slots if said(layout, i) != said(base, i)]),
             ('sections', 'Sections rangées', [
                 title(i) for i in slots
                 if (layout.get('sections') or {}).get(i) != (base.get('sections') or {}).get(i)]),
             ('unlocked', 'Cadenas', ['ouvert : la page reste modifiable']
              if layout.get('frozen') is False else []))
    # `facet` : la facette de la tuile (`data-f-<facet>`), dont l'inspecteur de registre redit le
    # libellé (`_libelleDeCle` : la clé, première lettre en capitale, `_` en espace).
    return [{'key': key, 'label': label, 'names': names,
             'facet': label.lower().replace(' ', '_')} for key, label, names in found if names]


def default_layout(page: str, declared) -> dict:
    """La disposition PAR DÉFAUT de la page `page` (2026-12-06, `WAMA_VOLETS §3-ter`, décision de
    Fabien) : l'AGENCEMENT système le plus récemment validé (`system_layouts`) ; à défaut, la
    déclarée. Toujours FIGÉE, `stored` faux ; `validated` = le pk de celui qui sert. UNE lecture
    pour un compte qui n'a rien disposé, « Par défaut », et la page « Agencements »."""
    served = system_layouts(page, declared)
    return served[0] if served else declared_layout_of(declared)


def system_layouts(page: str, declared) -> list:
    """Les agencements SYSTÈME de la page `page` (`PageLayout` sans propriétaire), le plus
    récemment validé d'abord (la promotion pose `updated_at`, `ownership.promote_owned_row`), chacun
    relu par la validation commune contre ce que la page `declared` déclare aujourd'hui — un que
    la page ne sait plus lire est sauté. FIGÉS, `stored` faux, `validated` = leur pk.

    Lues dans un point de sauvegarde : tant que la migration de la table n'est pas jouée (le code
    servi avant la relance), la page garde sa disposition déclarée au lieu d'échouer."""
    from django.db import DatabaseError, transaction

    from wama.common.surfaces import clean_layout
    try:
        from wama.common.models import PageLayout
        with transaction.atomic():
            rows = list(PageLayout.objects.filter(page=page, owner__isnull=True)
                        .order_by('-updated_at', '-pk').values_list('pk', 'layout'))
    except DatabaseError:
        rows = []
    out = []
    for pk, layout in rows:
        try:
            out.append(dict(clean_layout(declared, layout), frozen=True, stored=False,
                            validated=pk))
        except ValueError:
            continue
    return out


def _stored_pages(user) -> list:
    """`[(app, page)]` des dispositions que `user` garde — le volet d'une page (`LAYOUT_SETTING`,
    sous la clé de la page) ou une surface (`<app>.<clé>`, sous le préfixe de son réglage)."""
    from wama.common.surface_views import LAYOUT_SETTING_PREFIX as prefix
    from wama.common.utils.user_settings import posed_settings
    found = [(app, app) for app, _name, _value in posed_settings(user, name=LAYOUT_SETTING)]
    return found + [(app, f'{app}.{name[len(prefix):]}')
                    for app, name, _value in posed_settings(user, prefix=prefix)]


def added_bricks(user) -> dict:
    """`{surface: [clés]}` des briques que `user` a AJOUTÉES, page par page — ce que confronte
    le réglage de ses touches (`user_keys.account_conflicts`)."""
    out = {}
    for _app, page in _stored_pages(user):
        home = layout_home(page, user)
        if home is not None and home['surface'] is not None:
            added = home['layout']().get('added')
            if added:
                out[page] = list(added)
    return out


def reset_all_layouts(user) -> list:
    """« Tout rétablir » (marche ⑤) : chaque page que `user` a disposée reprend la disposition
    qu'elle déclare (`reset_layout`, le geste de « Par défaut », page par page). Rend les pages
    rétablies."""
    pages = [row['page'] for row in arranged_pages(user)]
    return [page for page in pages if reset_layout(user, page)]


def remove_brick(user, page: str, brick: str) -> dict:
    """RETIRE une brique de la page `page` (ou de la surface `<app>.<clé>`) pour `user` — le geste
    de la croix d'un panneau (2026-12-01, `WAMA_VOLETS §3-ter` marche ①) : ses emplacements
    rejoignent `removed` de SA disposition, validée par la règle commune (`clean_layout`) ; le
    reste de la disposition ne bouge pas. `brick` : la clé du registre (`get_page_bricks`) —
    toutes ses copies de la page (une par domaine) — ou un emplacement. Rend `{'removed': [ids]}`,
    les emplacements que CE geste retire (une brique ajoutée quitte `added`, pas seulement la page),
    ou `{'error'}` ; la palette (`add_brick`) les remet."""
    from wama.common.surfaces import ADDED_PREFIX, page_slots
    page, brick = (page or '').strip(), (brick or '').strip()
    home = layout_home(page, user)
    if home is None:
        return {'error': f"Page inconnue : « {page} »."}
    if _held(home, 'all'):
        return {'error': _held(home, 'all')}
    found, current = home['declaration'], home['layout']()
    if home['surface'] is not None:                 # une brique que le compte a ajoutée se retire aussi
        found = found.with_added(current.get('added'))
    targets = _slots_of(page_slots(found), brick)
    if not brick or not targets:
        return {'error': f"Aucune brique « {brick} » sur la page « {page} »."}
    layout = _keep_bricks(user, home, current,
                          removed=list(current.get('removed') or []) + targets)
    if 'error' in layout:
        return layout
    # Ce que la règle commune a gardé : une brique qui ne se retire pas (`UIBrick.removable`) est restée.
    gone = [i for i in targets if i in layout['removed'] or i.startswith(ADDED_PREFIX)]
    return {'removed': gone} if gone else {'error': f"« {brick} » ne se retire pas de « {page} »."}


def _keep_bricks(user, home, current, **changes) -> dict:
    """Garde pour `user` la disposition `current` dont seules les briques changent (`removed`,
    `added`), par l'écriture commune (`keep_layout`) ; rend la disposition gardée, ou `{'error'}`
    sans rien écrire. Pour retirer et pour poser."""
    # `columns` (2026-12-20) et `row_height` (2026-12-21) : l'unité des places — sans elles,
    # `clean_layout` les relirait en douzièmes et en rangées de 46 px.
    payload = {k: current.get(k) for k in ('slots', 'columns', 'row_height', 'frozen', 'docked', 'nests',
                                           'tabs', 'removed', 'added', 'collapsed', 'opacity', 'sections',
                                           'side_panels')}
    try:
        return keep_layout(user, home, {**payload, **changes})
    except ValueError as error:
        # Une disposition gardée devenue illisible (la page a changé) : rien n'est écrit, et le
        # remède se dit — « Par défaut » repart de la disposition déclarée.
        return {'error': f"Disposition illisible ({error}) : remettez-la par défaut d'abord."}


def add_brick(user, page: str, brick: str) -> dict:
    """POSE une brique sur la page `page` (ou la surface `<app>.<clé>`) pour `user` — le geste de la
    palette (2026-12-05, `WAMA_VOLETS §3-ter`, marches ② et ③) : une brique RETIRÉE revient à sa
    place ; sinon une brique du registre que la page peut porter s'y AJOUTE (`Surface.fit`), sous
    les autres. `brick` : la clé du registre, ou l'emplacement retiré. Rend `{'placed': [ids]}` ou
    `{'error'}` — la raison est celle que la palette affiche."""
    from wama.common.surfaces import ADDED_PREFIX, BRICKS, page_slots
    from wama.common.utils.user_keys import user_keymap
    page, brick = (page or '').strip(), (brick or '').strip()
    home = layout_home(page, user)
    if home is None:
        return {'error': f"Page inconnue : « {page} »."}
    if _held(home, 'all'):
        return {'error': _held(home, 'all')}
    current = home['layout']()
    removed = list(current.get('removed') or [])
    back = [i for i in _slots_of(page_slots(home['declaration']), brick) if i in removed]
    if back:
        layout = _keep_bricks(user, home, current, removed=[i for i in removed if i not in back])
        return layout if 'error' in layout else {'placed': back}
    if brick not in BRICKS:
        return {'error': f"Aucune brique « {brick} » à poser."}
    added = list(current.get('added') or [])
    beside = home['surface'].added_slots(added) if home['surface'] is not None else ()
    reason = ("Déjà sur cette page." if brick in added
              else _why_not(home['surface'], brick, beside, user_keymap(user)))
    if reason:
        return {'error': f"« {BRICKS[brick].name} » : {reason}"}
    layout = _keep_bricks(user, home, current, added=added + [brick])
    return layout if 'error' in layout else {'placed': [f'{ADDED_PREFIX}{brick}']}


def _slots_of(slots, brick: str) -> list:
    """Les emplacements que `brick` désigne parmi `slots` : la clé du registre — toutes ses copies de
    la page, une par domaine — ou un emplacement."""
    return [s.id for s in slots if brick in (s.id, getattr(s, 'brick', ''), getattr(s, 'kind', ''))]


#: Ce qu'un geste refusé (`arrange_brick`) veut dire, par geste : la condition qu'il demande.
GESTURE_NEEDS = {
    'move': "la brique doit être sur la page et pouvoir se déplacer",
    'insert': "il faut deux panneaux qui se touchent, dans l'ordre (le gauche puis le droit, ou celui du "
              "dessus puis celui du dessous), et la place entre eux",
    'nest': "il faut deux panneaux distincts",
    'unnest': "la brique doit être dans une composition ou dans un groupe d'onglets",
    'shift': "la brique doit être dans une composition, avec une voisine de ce côté",
    'superpose': "il faut deux panneaux distincts ; plusieurs briques visées doivent former une même partie ; un "
                 "volet n'est l'onglet que de l'autre volet",
    'showTab': "la brique doit être dans un onglet qui n'est pas déjà ouvert",
    'leaveTab': "la brique doit être dans un groupe d'onglets",
    'reorderTab': "la brique doit être dans un groupe d'onglets",
    'pin': "la brique doit pouvoir se déplacer ; la rendre à la page demande qu'elle soit épinglée, et un "
           "volet va là où il n'est pas déjà : un bord, contre l'autre volet, en onglet de lui",
    'resize': "la taille doit changer ; une brique qui suit son contenu ne se règle qu'en largeur, et un "
              "volet aussi (en pixels) — en onglet, il a la taille de celui qui le porte",
    'collapse': "la brique doit être sur la page, et dépliée",
    'expand': "la brique doit être sur la page, et repliée",
    'rename': "les briques doivent former un groupe imbriqué — pas des onglets, ni une brique qui a déjà son nom, "
              "comme « Mes fichiers » — et le nom doit changer",
    'orderSections': "la brique doit être faite de sections (`sections`, get_page_bricks) et leur ordre changer",
    'setOpacity': "l'opacité doit changer (`set_brick_opacity` la donne, avec la page et la brique)",
}


def _arranged_slots(home: dict, current: dict) -> list:
    """Les emplacements que le compte dispose sur la page `home` : ceux qu'elle déclare et ceux des
    briques qu'il a ajoutées. Le centre d'une page sans file (le journal) ne déclare que ce qu'il
    contient (`centre_kinds`)."""
    from wama.common.surfaces import page_slots
    found = home['declaration']
    if home['surface'] is not None:
        return list(page_slots(found.with_added(current.get('added'))))
    return list(found.slots)


def arrangement(page: str, user) -> dict:
    """Comment la page `page` est DISPOSÉE pour `user`, dite pour l'assistant (2026-12-23) : ses
    `panels` (l'id et le nom de chaque emplacement, `collapsed` quand il est replié à son titre, `opacity` quand la
    sienne n'est pas le réglage du compte), ses
    `side_panels` (les volets : leur bord, `tab_of` quand l'un est un onglet de l'autre, `inner` pour celui
    qui, au même bord, est du côté du centre, et leur taille quand le compte l'a réglée), ses `groups` (les briques
    imbriquées qui ont un titre à elles : leur nom, leurs briques) et l'`arrangement` par endroit (le centre, le volet, les bords), au vocabulaire de l'interface
    (`WamaLayout.show`). {} si rien ne la nomme."""
    from wama.common.surfaces import BRICKS, SIDE_PANELS, nest_groups, side_panel_edge, side_panel_host
    from wama.common.utils.layout_engine import play
    home = layout_home(page, user)
    if home is None:
        return {}
    current = home['layout']()
    slots = _arranged_slots(home, current)

    def name(slot):
        brick = BRICKS.get(getattr(slot, 'brick', ''))
        return getattr(slot, 'title', '') or (brick.name if brick else slot.id)

    played = play([s.to_dict() for s in slots], current)
    return {'panels': [{'id': s.id, 'name': name(s),
                        **({'collapsed': True} if s.id in played['collapsed'] else {}),
                        **({'opacity': own} if (own := (current.get('opacity') or {}).get(
                            s.id, s.to_dict().get('opacity'))) is not None else {}),
                        **({'sections': rows} if (rows := _sections_of(home, s, current)) else {})} for s in slots],
            'side_panels': [{'id': p, 'name': name, **((current.get('side_panels') or {}).get(p) or {}),
                             'edge': side_panel_edge(current.get('side_panels'), p, current.get('docked')),
                             **({'tab_of': host} if (host := side_panel_host(current.get('docked'), p)) else {})}
                            for p, name in SIDE_PANELS.items() if not getattr(home['declaration'], 'nests', None)],
            'groups': [{'name': title, 'bricks': ids} for node in (current.get('nests') or {}).values()
                       for title, ids in nest_groups(node)],
            'arrangement': played['said']}


def _sections_of(home: dict, slot, layout: dict) -> list:
    """Les SECTIONS de la brique de `slot`, `[{'key', 'name'}]`, dans l'ordre où la page les montre (`layout`) — pour
    l'assistant, qui les nomme pour les ranger (`orderSections`). Celles des réglages d'une app se lisent de ses
    déclarations : ses groupes et ses étapes. Les parts d'une fiche viennent de l'élément choisi : on n'en dit que
    celles que le compte a déjà rangées."""
    from wama.common.services.process_pipeline import app_pipeline
    from wama.common.utils.app_modes import get_domains
    from wama.common.utils.param_schema import groups_for_app
    if not slot.to_dict().get('sections'):
        return []
    said, app, named = (layout.get('sections') or {}).get(slot.id) or [], home.get('app') or '', {}
    if slot.brick in ('settings_panel', 'item_settings') and app:
        schemas = dict.fromkeys(d.get('params_schema') or '' for d in get_domains(app) or [{}])
        steps = app_pipeline(app)
        named = {**{g['key']: g['title'] for schema in schemas for g in groups_for_app(app, schema) if g.get('title')},
                 **{f'_process_{p.key}': p.label or p.key for p in (steps.ordered() if steps else ())}, '_advanced': 'Avancé'}
    keys = list(dict.fromkeys([*named, *said]))
    ranked = iter(sorted((k for k in keys if k in said), key=said.index))
    return [{'key': k, 'name': named.get(k, k)} for k in (next(ranked) if k in said else k for k in keys)]


def arrange_brick(user, page: str, gesture: str, brick: str, target: str = '', **how) -> dict:
    """JOUE un geste d'agencement sur la page `page` (ou la surface `<app>.<clé>`) pour `user`
    (2026-12-23, `WAMA_VOLETS §3-ter`, accord de Fabien) : celui de la page, par le moteur sans écran
    (`layout_engine`), gardé par l'écriture commune. Le cadenas se lève le temps du geste et se
    referme comme il était. `brick`, `target` : un emplacement, ou une clé du registre qui n'en a
    qu'un sur la page ; plusieurs, séparés par des virgules, désignent la composition ou l'onglet
    qu'ils forment (pour `insert`, `target` : les deux voisines) ; un volet (`SIDE_PANELS`) se retaille,
    s'épingle à un autre bord, à côté de l'autre volet (`target`) ou en onglet de lui, et passe devant ses
    onglets ; au bord `left_panel` ou `right_panel`, un panneau en devient un. `how` : `{side, index, zone, width, rows, title, opacity, sections}`. Rend
    `{'arrangement'}` ou `{'error'}`."""
    from wama.common.surfaces import SIDE_PANELS, arranging
    from wama.common.utils.layout_engine import GESTURES, play
    home = layout_home(page, user)
    if home is None:
        return {'error': f"Page inconnue : « {page} »."}
    if gesture not in GESTURES:
        return {'error': f"Geste inconnu : « {gesture} » ({', '.join(GESTURES)})."}
    if _held(home, 'resize'):
        return {'error': _held(home, 'resize')}
    known = getattr(home['declaration'], 'gestures', ())
    if known and gesture not in known:
        return {'error': f"« {gesture} » ne se fait pas dans une card : ses parts restent dans la card "
                         f"({', '.join(known)})."}
    current = home['layout']()
    slots = _arranged_slots(home, current)
    ids = {s.id for s in slots}

    def named(said):
        out = []
        for one in filter(None, (part.strip() for part in str(said or '').split(','))):
            found = [one] if one in ids else _slots_of(slots, one)
            if not found:
                raise ValueError(f"Aucune brique « {one} » sur la page « {home['page']} ».")
            if len(found) > 1:
                raise ValueError(f"« {one} » est plusieurs fois sur la page : {', '.join(found)}.")
            out += found
        return out

    try:
        side = gesture in ('resize', 'pin', 'showTab', 'superpose') and str(brick).strip() in SIDE_PANELS
        beside = gesture in ('pin', 'superpose') and str(target or '').strip() in SIDE_PANELS
        moving, aimed = [brick.strip()] if side else named(brick), [target.strip()] if beside else named(target)
    except ValueError as error:
        return {'error': str(error)}
    if not moving:
        return {'error': "Quelle brique ? (get_page_bricks les nomme.)"}
    if (gesture in ('nest', 'superpose') and not aimed) or (gesture == 'insert' and len(aimed) != 2):
        return {'error': f"« {gesture} » demande `target` : " + ("les deux voisines." if gesture == 'insert'
                                                                 else "la brique visée.")}
    how['target'] = aimed if gesture == 'insert' or len(aimed) > 1 else (aimed or [None])[0]
    played = play([s.to_dict() for s in slots],
                  {**current, 'frozen': False, 'arranging': arranging(home['declaration'])}, gesture,
                  moving if len(moving) > 1 else moving[0], how)
    if not played['done']:
        return {'error': _held(home, 'move') if gesture != 'resize' and _held(home, 'move')
                else f"Le geste « {gesture} » n'a pas eu lieu : {GESTURE_NEEDS[gesture]}."}
    kept = _keep_bricks(user, home, {**played['layout'], 'frozen': current.get('frozen')})
    if known and 'error' not in kept and all(kept[k] == current[k] for k in ('nests', 'collapsed')):
        return {'error': "La part est déjà à cette place."}
    return kept if 'error' in kept else {'arrangement': played['said']}


def _why_not(surface, key: str, beside=(), keys=None) -> str:
    """Pourquoi la brique `key` ne s'AJOUTE pas à une page — '' si elle le peut. Une page d'app
    (`surface` None) n'en reçoit pas : ses briques sont rendues par son gabarit ; on en retire, on
    en remet, on ne lui en invente pas. `beside` : ce que le compte y a déjà ajouté ; `keys` : les
    touches qu'il a réglées (`Surface.fit`)."""
    from wama.common.surfaces import BRICKS, CARD_BRICK, MOTHER_BRICKS
    if key in (CARD_BRICK, *BRICKS[CARD_BRICK].contains):
        return "Dans chaque card de la file : elle s'y range par « Organiser les cards »."
    if surface is not None:
        return surface.fit(key, beside, keys)[1]
    if not BRICKS[key].is_page:
        return "Se pose sur une page d'édition (le crayon d'une card)."
    if always_there(BRICKS[key]) or key in MOTHER_BRICKS.values():
        return "Toujours là, sur toutes les pages."
    return "Cette page ne la porte pas."


def palette(page: str, user) -> dict | None:
    """La PALETTE des briques d'une page (2026-12-05, `WAMA_VOLETS §3-ter`, décision du 2026-12-01 :
    « on a déjà le registre des briques UI, il faut s'appuyer dessus ») : TOUT le registre
    (`surfaces.BRICKS`), chaque brique avec son nom, son rôle, sa vignette et — pour celle qui n'est
    pas déclarée par la page — ce qu'il faut pour l'y poser à chaud (`add` : son emplacement, ses
    raccourcis et touches résolus, les scripts et feuilles que la page de base n'a pas déjà), ou la
    `reason` qui l'en empêche. Ce qui est SUR la page ou en a été retiré, la page le sait déjà
    (`wama-brick-layout.js`, `bricks()`) : rien n'en est redit ici. None si rien ne nomme la page."""
    from wama.common.surface_views import page_scripts
    from wama.common.surfaces import BRICKS, PALETTE_BRICK, resolve_shortcuts, thumbnail
    from wama.common.templatetags.wama_static import static_v
    from wama.common.utils.user_keys import user_keymap
    home = layout_home(page, user)
    if home is None:
        return None
    surface, account_keys, loaded = home['surface'], user_keymap(user), page_scripts()
    signed_in = user is not None and getattr(user, 'is_authenticated', False)
    beside = (surface.added_slots(home['layout']().get('added'))
              if surface is not None and signed_in else ())
    rows = []
    for brick in sorted(BRICKS.values(), key=lambda b: b.name.lower()):
        if brick.key == PALETTE_BRICK:                  # elle ne se propose pas elle-même
            continue
        shot = thumbnail(brick.key)
        row = {'key': brick.key, 'name': brick.name, 'description': brick.description,
               'thumbnail': shot['url'] if shot else '',
               'reason': _held(home, 'all') or _why_not(surface, brick.key, beside, account_keys), 'add': None}
        if not row['reason']:
            # Les touches : le réglage du compte seul — une brique ajoutée n'a pas de préréglage.
            own = account_keys.get(brick.key) or {}
            row['add'] = {
                'slot': surface.added_slots([brick.key])[0].to_dict(), 'keys': own,
                'brick': {**brick.to_dict(), 'shortcuts': [
                    s.to_dict() for s in resolve_shortcuts(brick.shortcuts, own)]},
                'scripts': [static_v(s) for s in brick.scripts() if s not in loaded],
                'styles': [static_v(s) for s in brick.styles()]}
        rows.append(row)
    return {'page': page, 'bricks': rows}


def layout_home(page: str, user=None) -> dict | None:
    """OÙ se garde la disposition d'une page de briques, désignée par sa clé — une page (`page_key`,
    ou la clé de son entrée du menu : `page_named`), les cards (`CARD_PAGE`) ou une surface
    (`<app>.<clé>`) : `{'page', 'declaration', 'surface', 'app',
    'setting', 'layout', 'default'}`, `page` sa clé, `layout()` lisant celle de `user`. None si aucune
    page servie ne porte ce nom : rien ne se garde pour une page qui n'existe pas.
    UNE aiguille pour les briques d'une page (`page_bricks`), son écriture (`keep_layout`),
    « Par défaut » (`reset_layout`), le
    retrait d'une brique (`remove_brick`), son ajout (`add_brick`) et la palette — revérification du 2026-12-01 : elle était écrite
    trois fois."""
    from wama.common.surfaces import SURFACES, load_all
    page = (page or '').strip()
    if '.' in page:
        from wama.common.surface_views import _layout_of, _layout_setting
        load_all()
        surface = SURFACES.get(page)
        if surface is None:
            return None
        return {'page': page, 'declaration': surface, 'surface': surface, 'app': surface.app,
                'setting': _layout_setting(surface), 'layout': lambda: _layout_of(surface, user),
                'default': lambda: default_layout(page, surface)}
    from wama.common.utils.card_layout import CARD_PAGE, starting_layout
    page = page if page == CARD_PAGE else page_named(page)
    if not page:
        return None
    declared = declaration(page, user)
    if declared.nests:                              # les cards : un geste part de ce que l'écran montre
        read = lambda: starting_layout(user)                                         # noqa: E731
    else:
        read = lambda: layout_of(user, page)                                         # noqa: E731
    return {'page': page, 'declaration': declared, 'surface': None, 'app': page,
            'setting': LAYOUT_SETTING, 'layout': read,
            'default': lambda: default_layout(page, declared)}


#: Défaut HISTORIQUE — les trois sections, aucun bloc de tête. C'est ce que rend une page qui
#: ne déclare rien, donc l'état d'avant le 2026-08-22 pour les 35 pages.
VOLET_DEFAUT = volet()

#: Aucun volet : ni sections, ni bloc de tête. Pour les pages où il n'a jamais rien porté.
VOLET_AUCUN = volet(medias=False, parametres=False, actions=False)
