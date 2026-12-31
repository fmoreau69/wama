"""
SURFACES et BRIQUES UI — le registre (2026-10-10, ouverture du chantier SURFACES).

Une SURFACE (`ROUTE §10.6`) est une page ouverte depuis une card, où l'on regarde et où l'on fait
des gestes, sans état d'exécution : un geste qui modifie la donnée devient le changement d'un
champ SURVEILLÉ par un process de la card, qui passe `STALE` et se rejoue. La page de correction
de l'anonymizer en est le premier usage ; YuE2 (partition + paroles) et la retouche vidéo de
l'Imager attendent les mêmes briques.

Décisions de Fabien (2026-10-10) :
  • une page d'édition se COMPOSE de briques UI réutilisables, UNIVERSELLES — les mêmes dans les
    mondes Médias, Data, Lab et Studio (pas de brique « de l'anonymizer ») ;
  • chaque brique se DÉPLACE et se REDIMENSIONNE sur la page (gridstack, vendorisé) ;
  • les briques s'ajouteront dans le Studio sous forme de diagramme : ce registre est la palette
    qu'il lira, et le catalogue des briques (« ce qui existe ») le lira aussi — jamais une
    seconde liste ;
  • l'annuler/rétablir est celui de tout WAMA (`wama-history.js`).

CE QU'UNE BRIQUE DÉCLARE — c'est ce qui la rend composable sans code d'app :
  `consumes` : ce qu'elle lit, dans les vocabulaires EXISTANTS — natures de média
               (`app_registry.MEDIA_CATEGORIES`) ou types de données (`catalog.data_types`).
               Jamais un troisième vocabulaire (`tests_surfaces` le tient) ;
  `emits`    : ce qu'elle produit (une donnée éditée, un geste) ;
  `script`   : le module JS qui la monte (`WamaSurface.registerBrick(clé, …)`).

TROIS NIVEAUX (2026-10-19, décision de Fabien — `ROUTE §F3b`) : un MÉCANISME est une pièce,
adressée par le développeur et mesurée par son adoption (les boutons d'action, l'ETA) ; une BRIQUE
est un tout, posé par l'utilisateur ou le Studio, qui lit une donnée déclarée et a ses options —
elle est COMPOSÉE de mécanismes, lus du code (`UIBrick.mechanisms`), jamais redéclarés ; une PAGE
compose des briques (une surface, la page d'une app). Le catalogue ne montre donc que des briques.
Deux façons de monter une brique : sur la grille d'une SURFACE (son script), ou par une PAGE
d'app (`mount`, le gabarit qui la monte — card d'entrée, inspecteur, visionneuse) ; celle-ci lit
ce que l'app DÉCLARE (`declarations`), et les apps qui la montent se lisent de l'adoption mesurée
du mécanisme qui tient ce gabarit (`UIBrick.adoption`).

CE QU'UNE SURFACE DÉCLARE : ses emplacements (brique, position et taille par défaut sur la
grille), les champs de l'élément qu'elle LIT par rôle, le champ qu'elle ÉCRIT et sa validation,
le process que l'écriture périme. Les vues communes (`surface_views`) la servent sans une ligne
d'app : une app déclare, elle n'écrit pas de page.

LE CHAMP ÉCRIT a deux natures, DÉDUITES de son type — jamais déclarées (2026-10-13, 2ᵉ surface :
le fond du Writer) :
  • un champ de DONNÉE (JSON) : la valeur éditée est ce champ, validée par la fonction que la
    surface déclare (`validate`) — la couche de corrections de l'anonymizer ;
  • un champ FICHIER : la valeur éditée est le TEXTE de ce fichier, comme le texte saisi du
    synthesizer devient le fichier de travail de sa card. Validation, disponibilité et écriture
    sont alors communes (`text_value`) : une app n'a rien à écrire. Quand ce fichier est la
    SORTIE d'un process, le réécrire périme son aval par l'empreinte de sortie
    (`process_pipeline.output_fingerprint`) — sans une ligne de plus.

DES CHAMPS ALTERNATIFS (2026-10-15, 3ᵉ surface : la partition du composer) : `edits` peut nommer
plusieurs champs de même nature, sorties de process ALTERNATIFS — la partition écrite par `plan`
ou extraite par `extract_score`, exclusifs par `applies` (`ROUTE §10.6`, « deux amonts
alternatifs »). La page édite le premier qui est rempli (`edited`) ; une app ne déclare pas une
surface par champ.

L'AXE PARTAGÉ (2026-10-15, chantier « transport commun », `ROUTE §F3b`) : une surface qui monte
une brique temporelle a UN axe de temps (`wama-axis.js`, `ctx.axis()`). Le transport le PILOTE ;
les vues s'y ABONNENT — elles ne se parlent jamais (`WAMA_DATA_WORLD §5bis`). Depuis le
2026-10-21 (redécoupage décidé par Fabien), quatre niveaux distincts : l'axe, le transport
(`media_transport`, les commandes), les vues (`media_timeline`, `score_view`, `segment_list`) et
les outils de domaine (`playback_writing`).

LA CORRECTION DU TRANSCRIBER (2026-10-21, 4ᵉ surface, décisions de Fabien — `ROUTE §F3b`) : la
page la plus avancée de WAMA devient une surface, sans perte (parité geste par geste). Ce qu'elle
faisait seule se DÉCLARE ici pour toutes : valeur d'ouverture (`value`), enregistrement
automatique, geste « Terminer » et sa suite côté serveur (`saved`), RÉGLAGES de l'élément lus et
écrits par la route commune des réglages (`settings`), routes de geste de l'app (`routes`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, fields as dataclass_fields, replace
from typing import Callable, Optional

from wama.common.file_cache import FileCache
from wama.common.utils.overlay_layers import COMMON_KEYS as OVERLAY_COMMON_KEYS
from wama.common.utils.volet import CENTRE_BRICKS as _CENTRE_BRICKS, PANEL_SLOTS as _PANEL_SLOTS, PANEL_TOOLS as _PANEL_TOOLS, left_slots

#: Mondes où une brique se monte — par défaut TOUS : une brique est universelle (décision 10/10).
WORLDS = ('media', 'data', 'lab', 'studio')
#: Colonnes de la grille de mise en page (gridstack). 48 depuis le 2026-12-20 (décision de Fabien,
#: `WAMA_VOLETS §3-ter`, la bande en largeur : « il nous faut de la finesse ») — une colonne mesure
#: 13 à 26 px de 1 280 à 1 920 px de fenêtre, la place d'une barre de titre couchée, quand les 12
#: d'avant en mesuraient 51 à 105 et bornaient à 12 les briques côte à côte.
GRID_COLUMNS = 48
#: L'unité de toute place écrite AVANT le 2026-12-20 : une disposition gardée par un compte, un
#: agencement validé, un manifeste d'app, une disposition gardée par un navigateur. Une place qui ne
#: dit pas ses colonnes est en douzièmes, et se lit dans l'unité du jour (`grid_factor`) — rien n'est
#: réécrit en base, rien n'est perdu.
LEGACY_GRID_COLUMNS = 12


def grid_factor(columns) -> int:
    """Le facteur qui porte une place de la GRILLE écrite sur `columns` colonnes dans l'unité du jour
    (`GRID_COLUMNS`) : 4 pour une place en douzièmes, 1 pour une place à jour. `columns` absent (une
    place écrite avant le 2026-12-20, qui ne le disait pas) : des douzièmes. Une unité qui ne divise
    pas la grille lève `ValueError` — une place ne se lit jamais au jugé. UNE règle pour les
    dispositions (`clean_layout`) et les manifestes (`surfaces_gen`)."""
    try:
        columns = int(columns or LEGACY_GRID_COLUMNS)
    except (TypeError, ValueError):
        raise ValueError(f'unité de grille illisible : {columns!r}')
    if columns < 1 or GRID_COLUMNS % columns:
        raise ValueError(f'unité de grille inconnue : {columns} colonnes')
    return GRID_COLUMNS // columns
#: Hauteur d'une RANGÉE de la grille, en px (gridstack, `cellHeight`) : 11,5 depuis le 2026-12-21
#: (décision de Fabien, « il faut affiner comme on a fait pour la largeur ») — une brique qui suit son
#: contenu s'arrondit à la rangée au-dessus, et les rangées de 46 px laissaient jusqu'à 45 px vides
#: (le transport du composer : 155 px voulus, 184 donnés). Quatre rangées fines par rangée d'avant :
#: toute hauteur d'avant se lit à l'identique. La même pour la grille du centre et la colonne du volet,
#: que la page passe aux moteurs (`row_height`).
ROW_HEIGHT = 11.5
#: L'unité de toute hauteur et de tout rang écrits AVANT le 2026-12-21 (`y`, `h`, le poids d'une
#: brique imbriquée) : une disposition qui ne dit pas sa rangée est en rangées de 46 px
#: (`row_factor`) — rien n'est réécrit en base, rien n'est perdu.
LEGACY_ROW_HEIGHT = 46


def row_factor(row_height) -> int:
    """Le facteur qui porte un rang ou une hauteur écrits en rangées de `row_height` px dans l'unité
    du jour (`ROW_HEIGHT`) : 4 pour une disposition d'avant le 2026-12-21 (`row_height` absent, 46 px),
    1 pour une disposition à jour. Une rangée qui n'est pas un multiple entier de celle du jour lève
    `ValueError` — une hauteur ne se lit jamais au jugé. UNE règle pour les dispositions
    (`clean_layout`) et les manifestes (`surfaces_gen`), comme `grid_factor` pour les colonnes."""
    try:
        factor = float(row_height or LEGACY_ROW_HEIGHT) / ROW_HEIGHT
    except (TypeError, ValueError):
        raise ValueError(f'rangée illisible : {row_height!r}')
    if factor < 1 or factor != int(factor):
        raise ValueError(f'rangée inconnue : {row_height} px')
    return int(factor)
#: Les ZONES d'une page de briques (2026-10-21, décision de Fabien) : la grille du centre et la
#: COLONNE de chaque volet — une colonne, pas une seconde grille libre : on y réordonne et on y
#: règle la hauteur ; une brique passe de l'une à l'autre. Un volet a sa largeur à lui. Celle du volet
#: droit s'appelle `panel`, le nom que portent les dispositions gardées ; celle du volet GAUCHE, `left`,
#: depuis le 2026-12-24 (`WAMA_VOLETS §3-ter`, marche 4.4). `SIDE_ZONES` : le volet qui porte chacune.
SIDE_ZONES = {'panel': 'right_panel', 'left': 'left_panel'}
ZONES = ('grid', *SIDE_ZONES)
#: Colonnes de la zone du volet.
PANEL_COLUMNS = 1
#: Les bords de la fenêtre où un panneau s'ÉPINGLE (2026-10-26) : il ne défile plus avec la page.
#: Haut et bas pour une bande (le transport), gauche et droite pour une colonne fixe, le centre
#: défilant entre elles — le jour même, à la demande de Fabien.
DOCK_EDGES = ('top', 'bottom', 'left', 'right')
#: Le bord dit en français, pour qui lit une disposition (`volet.layout_changes`, « Agencements »).
DOCK_EDGE_NAMES = {'top': 'en haut', 'bottom': 'en bas', 'left': 'à gauche', 'right': 'à droite',
                   'left_panel': 'en onglet du volet gauche', 'right_panel': 'en onglet du volet droit'}
#: Les VOLETS de la page (2026-12-23, `WAMA_VOLETS §3-ter`, marche 4.3), briques mères comme la zone
#: centrale : leur nom, et les largeurs qu'un compte peut leur donner, en px (le plancher est le plus
#: étroit que la feuille leur donne ; l'écran borne le reste, `wama-panel-toggle.js`).
SIDE_PANELS = {'left_panel': 'volet gauche', 'right_panel': 'volet droit'}
SIDE_PANEL_WIDTHS = (200, 1600)
#: Leur bord tant que le compte ne les a pas déplacés (2026-12-24) : un volet s'épingle à tout bord de la
#: page, comme un panneau ; en haut ou en bas, il est une BANDE, dont se règle la hauteur, en px.
SIDE_PANEL_EDGES = {'left_panel': 'left', 'right_panel': 'right'}
SIDE_PANEL_HEIGHTS = (120, 1200)
#: Clé de la version « Entrée » d'un média lu (`Surface.sources_of`) — hors de l'espace des clés
#: de process (un identifiant), pour qu'aucun process ne la prenne.
INPUT_SOURCE = '_input'
#: Clé de la version « Card d'origine » (`Surface.sources_of`) : l'entrée du morceau dont une card
#: PARTIE est tirée, quand elle en tient encore le temps (`derived_cards.time_origin`).
ORIGIN_SOURCE = '_origin'
ORIGIN_FACE = "Card d'origine"


def _file_name(item, field: str) -> str:
    """Le nom du fichier que porte `item.<field>`, '' s'il est vide."""
    return getattr(getattr(item, field, None), 'name', '') or ''
#: Lignes au-delà desquelles une place gardée est refusée : une disposition postée reste une page.
#: En rangées du jour (`ROW_HEIGHT`). 1 600 jusqu'au 2026-12-30 : une page d'app. Un CATALOGUE va plus loin — sa
#: grille suit son contenu, et la page des outils de l'assistant fait 42 700 px en ligne (mesuré ce jour-là) :
#: au-delà du plafond, la brique défilerait en elle-même et aucun geste ne se garderait.
MAX_LAYOUT_ROWS = 16000
#: Plafond d'un texte édité sur une surface : un document qu'on relit et corrige, pas un flux.
MAX_TEXT_CHARS = 2_000_000
#: Dossier des VIGNETTES des briques sous `STATIC_ROOT` (2026-10-18, décision de Fabien) : une
#: capture par brique (`<clé>.png`), prise par le nocturne sur une vraie surface ouverte sur un
#: élément témoin, jamais versionnée (`.gitignore`) — la capture suivante la remplace.
THUMBNAILS_DIR = 'ui_bricks'


def thumbnail_path(key: str):
    """Le fichier de la vignette d'une brique (qu'il existe ou non)."""
    from pathlib import Path

    from django.conf import settings
    return Path(settings.STATIC_ROOT) / THUMBNAILS_DIR / f'{key}.png'


def thumbnail(key: str) -> Optional[dict]:
    """La vignette d'une brique — `{'url', 'taken_at'}`, ou None tant qu'aucune capture n'existe
    (la page le dit, elle n'invente rien). L'URL porte `?v=<mtime>` comme `static_v` : une capture
    refaite change d'adresse, le navigateur ne garde pas l'ancienne. `static_v` lui-même ne la
    trouverait pas — il cherche dans les dossiers statiques SOURCES, la capture n'est que servie."""
    from datetime import datetime, timezone

    from django.templatetags.static import static
    try:
        mtime = thumbnail_path(key).stat().st_mtime
    except OSError:
        return None
    return {'url': f"{static(f'{THUMBNAILS_DIR}/{key}.png')}?v={int(mtime)}",
            'taken_at': datetime.fromtimestamp(mtime, tz=timezone.utc)}


def validate_text(value) -> str:
    """Le texte d'un champ fichier édité, assaini : une chaîne, fins de ligne `\\n`, plafonnée."""
    if not isinstance(value, str):
        raise ValueError("texte : une chaîne est attendue")
    if len(value) > MAX_TEXT_CHARS:
        raise ValueError(f"texte : plus de {MAX_TEXT_CHARS} caractères")
    return value.replace('\r\n', '\n').replace('\r', '\n')


def source_file(path: str) -> Optional[str]:
    """Le fichier SOURCE d'un chemin nommé comme une page le nomme — un gabarit comme
    `{% include %}`, un statique comme `{% static %}` —, None s'il est introuvable."""
    if path.endswith('.html'):
        from django.template import TemplateDoesNotExist
        from django.template.loader import get_template
        try:
            return get_template(path).origin.name
        except TemplateDoesNotExist:
            return None
    from django.contrib.staticfiles import finders
    return finders.find(path)


def _mechanisms_consumed(found) -> frozenset:
    """Les mécanismes que le fichier `found` consomme, par la détection du balayage d'adoption
    (`mecanismes_scan.consumers`) sur son code sans sa prose (`code_only`)."""
    import os

    from django.conf import settings

    from wama.common.mecanismes import MECHANISMS
    from wama.common.services.mecanismes_scan import code_only, consumers
    rel = os.path.relpath(found, settings.BASE_DIR).replace(os.sep, '/')
    with open(found, encoding='utf-8', errors='ignore') as handle:
        sources = {rel: code_only(rel, handle.read())}
    return frozenset(m.key for m in MECHANISMS if consumers(m, sources))


#: La composition lue d'un fichier, gardée tant qu'il n'a pas changé (`FileCache`, 2026-12-12) : la
#: page des briques UI la relisait pour ses 36 briques à chaque affichage (11,6 s mesurés). Le
#: registre des mécanismes est du code : il ne change qu'à la relance, qui vide cette mémoire.
_FILE_MECHANISMS = FileCache()


#: Les GESTES de la disposition, tels que l'utilisateur les fait — une source : le bandeau de la
#: disposition modifiable et l'aide de la page les montrent (`wama-page-controls.js`, servis par
#: `volet.page_controls_config`), l'assistant les dit (`tool_api.get_page_bricks`). Ils vivaient
#: dans le JS de la disposition (`wama-brick-layout.js`) jusqu'au 2026-10-29, hors de portée du
#: serveur.
#: La grammaire de dépôt (2026-12-21, `WAMA_VOLETS §3-ter`) : le titre (l'onglet) d'un autre panneau
#: SUPERPOSE, la zone d'un bord y PLACE, le centre d'un panneau IMBRIQUE, une frontière jointe INSÈRE ;
#: depuis la marche 4 (2026-12-21), dans une brique de la page : près d'un de ses bords, de ce côté.
#: Une PART se tire comme un panneau, et la bande d'un bord se partage entre les niveaux
#: (2026-12-22) ; Maj décolle une frontière (`WamaLayout.DETACH_KEY`, 2026-12-19). Le titre d'une brique
#: imbriquée superpose à elle, dans sa composition, et son triangle la replie (2026-12-23).
LAYOUT_HELP = ("Glissez un panneau par son titre pour le déplacer — sur le titre d’un autre panneau "
               "pour les superposer en onglets, à la place que montre le trait, dans la zone d’un bord "
               "pour l’y placer (il ne défile plus), dans un autre panneau pour l’y imbriquer (près "
               "d’un de ses bords, de ce côté ; au centre, dessous — un groupe d’onglets le reçoit "
               "dans l’onglet ouvert), sur la frontière de deux "
               "panneaux, côte à côte ou l’un sous l’autre, pour l’insérer entre eux — dans le volet comme "
               "au centre. Là où plusieurs panneaux partagent un bord, le plus "
               "près du bord vise celui qui contient les autres. Un onglet tiré par son nom sort de "
               "son groupe, une brique imbriquée tirée par son titre sort de son panneau, et vont où "
               "vous les lâchez ; plusieurs briques imbriquées ensemble se tirent d’un bloc par la "
               "poignée du titre de la première, des onglets par le vide de leur barre. Le bouton « Nommer ce "
               "groupe » de ce titre leur donne un titre à elles, au-dessus ; le crayon de ce titre le change. Sur le titre "
               "d’une brique imbriquée, un panneau s’y superpose en onglet, dans la composition. Retaillez un panneau par son bord ou son coin : le "
               "voisin qui le touche suit, sauf si vous tenez Maj ; dans un panneau, tirez la frontière "
               "de deux briques. Un double-clic sur ce bord ou cette frontière rend la hauteur du "
               "contenu. Le triangle d’un titre replie la brique à ce titre, puis la rouvre à sa hauteur. L’épingle de son titre fait de même par un menu, même "
               "figée, ou l’ouvre dans une autre fenêtre. Sans souris, le bouton « Placer au clavier » "
               "d’un titre prend ce que ce titre porte et le mène d’une place à l’autre, les mêmes. "
               "Un volet entier se place de la même façon, tiré par son titre ou, au clavier aussi, par le "
               "menu de son épingle : à un autre bord de la page, contre l’autre volet (avant ou après "
               "lui), en onglet de lui ou dans une autre fenêtre ; tirez "
               "sa frontière pour régler sa taille.")
#: Ce que la page en dit À L'OUVERTURE du cadenas (2026-12-25, accord de Fabien : le texte entier couvrait la
#: page) : de quoi commencer ; chaque cible se nomme d'elle-même pendant le glisser, et tout est dans l'aide.
LAYOUT_HINT = ("Tirez un panneau par son titre : la place où il ira se montre. Retaillez-le par son bord. "
               "Tous les gestes sont dans l’aide de la page.")
#: …et comment on y entre : le cadenas de l'en-tête (contrôles de page), la même source.
LAYOUT_CONTROLS = ("Un panneau, un volet se retaillent à tout moment, par leur bord. Le cadenas de "
                   "l’en-tête rend la disposition modifiable : on y déplace les panneaux, la croix du titre d’un "
                   "panneau le retire de la page, la palette des briques l’y remet — et en ajoute "
                   "d’autres, quand la page a de quoi les remplir — d’un glisser ou d’un clic. Le "
                   "cadenas la fige ensuite ; elle est gardée pour votre compte, page par page, et "
                   "« Par défaut » la remet telle que la page la déclare.")

#: Ce qu'une page LAISSE faire de ses briques (décision de Fabien du 2026-12-24 : « différents niveaux de
#: manipulation des briques UI », pas « tout ou rien ») — une échelle, chaque niveau permet aussi ceux d'avant,
#: et ce que chacun permet, en clair. Déclaré par la page (`Surface.arranging`, `arranging` d'`APP_CATALOG`),
#: « tout » par défaut ; `none` : une application finie, dont personne ne range l'interface. La règle des gestes
#: vit dans l'interface d'agencement (`wama-layout.js`, `NEEDS`, `may`).
ARRANGE_LEVELS = {'none': "ne rien changer", 'resize': "redimensionner",
                  'move': "redimensionner et déplacer", 'all': "tout"}
#: Le niveau d'une disposition FIGÉE, au plus : dans WAMA on retaille sans ouvrir le cadenas, qui n'ouvre que le
#: reste. (Déplacer figé se juge à l'usage — Fabien, le même jour : ce mot est tout ce qu'il y a à changer.)
LOCKED_LEVEL = 'resize'


def arranging(declared) -> dict:
    """Ce que la page `declared` (une `Surface`, une page d'app) laisse faire de ses briques :
    `{'locked', 'open'}`, le niveau d'une disposition figée et celui d'une disposition modifiable — égaux, le
    cadenas n'ouvrirait rien et la page ne l'offre pas. Ce que les moteurs lisent (`WamaLayout.levelOf`)."""
    levels = list(ARRANGE_LEVELS)
    level = getattr(declared, 'arranging', 'all')
    if level not in ARRANGE_LEVELS:
        raise ValueError(f"niveau de manipulation inconnu : {level!r} ({', '.join(levels)})")
    return {'locked': min(level, LOCKED_LEVEL, key=levels.index), 'open': level}


#: Les PORTÉES d'un raccourci clavier (2026-10-29, décision de Fabien — `WAMA_VOLETS §3-ter`),
#: de la plus étroite à la plus large ; l'étroite l'emporte : un champ garde ses touches, la
#: brique qui a la main les siennes, et une brique PRIORITAIRE (le transport) reçoit les siennes
#: partout ailleurs sur la page.
SHORTCUT_SCOPES = {
    'field': 'en saisie',
    'brick': 'quand elle a la main',
    # Une COUCHE du clavier commun (2026-12-08, déclaration des derniers propriétaires) : ouverte,
    # elle seule reçoit les frappes — un menu, la touche qu'on attend d'un réglage, un encart.
    'layer': 'quand elle est ouverte',
    'page': 'partout sur la page',
}

#: Comment une touche se nomme à l'écran. Une touche se DÉCLARE par le nom que le code teste :
#: `KeyJ` (la place de la lettre), `Space`, `ArrowLeft`… ou le caractère lui-même (`+`, `7`) ;
#: un modificateur la précède (`Ctrl+`, `Shift+`, `Alt+`).
KEY_LABELS = {'Space': 'Espace', 'ArrowLeft': '←', 'ArrowRight': '→', 'ArrowUp': '↑',
              'ArrowDown': '↓', 'Enter': 'Entrée', 'Escape': 'Échap', 'Delete': 'Suppr',
              'Backspace': '⌫', 'Home': 'Début', 'End': 'Fin', '-': '−', 'Equal': '='}
MODIFIER_LABELS = {'Ctrl': 'Ctrl', 'Shift': 'Maj', 'Alt': 'Alt'}


def key_label(key: str) -> str:
    """`Shift+ArrowLeft` → `Maj+←`, `KeyJ` → `J`, `Ctrl+Space` → `Ctrl+Espace`, `Ctrl+a` → `Ctrl+A`
    (une lettre dite par son CARACTÈRE, quand sa place dépend de la disposition du clavier)."""
    *modifiers, name = key.split('+') if key != '+' else ['+']
    if not name:                                   # `Ctrl++`
        modifiers, name = modifiers[:-1], '+'
    shown = name[3:] if name.startswith('Key') and len(name) == 4 else KEY_LABELS.get(name, name)
    if len(shown) == 1 and shown.isalpha():
        shown = shown.upper()
    return '+'.join([*(MODIFIER_LABELS.get(m, m) for m in modifiers), shown])


@dataclass(frozen=True)
class Shortcut:
    """Un raccourci clavier DÉCLARÉ par une brique — la source unique de la liste que montrent la
    brique Actions d'une surface et le catalogue des briques (2026-10-29, `WAMA_VOLETS §3-ter`).
    `keys` : une ou plusieurs touches pour UNE action (`('KeyJ', 'KeyK', 'KeyL')`, « arrière /
    arrêt / avant ») ; `option` : l'option d'emplacement sans laquelle il n'existe pas (l'outil
    Bornes de la ligne de temps) ; `handled_by` : le module qui le traite quand ce n'est pas un
    script de la brique (l'historique commun, chargé par toute page de surface) ; `follows` : la
    brique ne PREND pas la touche, elle SUIT ce qu'en fait son propriétaire (un observateur du
    clavier commun, `wama-keys.js` — la pile de la file suit la card choisie).
    `targets` (2026-10-29) : le CONTRÔLE que chaque touche actionne, un sélecteur par touche, dans
    l'ordre de `keys` ('' : aucun) — l'infobulle de ce bouton dit alors sa touche, lue d'ici
    (`wama-page-controls.js`), au lieu de l'écrire à la main dans le code de la brique.
    `names` (2026-11-12, raccourcis surchargeables — `WAMA_VOLETS §3-ter`) : le NOM de l'action de
    chaque touche, dans l'ordre de `keys` (`('reverse', 'stop', 'forward')` pour J / K / L) — ce par
    quoi un préréglage d'application ou un réglage d'utilisateur redonne ses touches à une action
    (`WamaKeys.remap`), et ce que la brique lit d'une frappe (`WamaKeys.action`). Vide : la brique
    teste encore ses touches elle-même, rien ne les surcharge.
    `part` (2026-12-08, décision de Fabien : « l'aperçu n'a pas de particularité, il hérite de ce
    qu'il contient ») : la brique FONDAMENTALE d'où vient un raccourci HÉRITÉ par une brique qui la
    contient (`UIBrick.contains`, `keys_of`) — vide pour un raccourci que la brique déclare
    elle-même. Il n'est jamais écrit à la main : `keys_of` le pose."""
    keys: tuple
    action: str
    scope: str = 'brick'
    option: str = ''
    handled_by: str = ''
    follows: bool = False
    targets: tuple = ()
    names: tuple = ()
    part: str = ''

    @property
    def label(self) -> str:
        return ' / '.join(key_label(k) for k in self.keys)

    def to_dict(self) -> dict:
        return {'keys': list(self.keys), 'label': self.label, 'action': self.action,
                'scope': self.scope, 'where': SHORTCUT_SCOPES.get(self.scope, ''),
                'option': self.option, 'follows': self.follows, 'names': list(self.names),
                'part': self.part,
                # Son NOM, pour un texte affiché (la page des briques disait la clé, revérification
                # du 2026-12-08) ; la clé reste ce qui se règle.
                'part_name': BRICKS[self.part].name if self.part in BRICKS else '',
                'targets': [{'selector': t, 'label': key_label(k)}
                            for k, t in zip(self.keys, self.targets) if t]}


#: L'option d'emplacement qui porte le PRÉRÉGLAGE de touches d'une page (2026-11-14, décision de
#: Fabien du 12/11 — `WAMA_VOLETS §3-ter`) : `{action: [touches]}`, les actions étant celles que
#: la brique de l'emplacement NOMME (`Shortcut.names`). Ordre de résolution : défaut de la brique,
#: puis ce préréglage, puis (à venir) le réglage du compte.
KEYS_OPTION = 'keys'


def resolve_shortcuts(shortcuts, override) -> tuple:
    """Les raccourcis d'une brique, une SURCHARGE appliquée (`{action: [touches]}`) — la règle
    même de `WamaKeys.remap` (`wama-keys.js`, `tableOf`), pour que l'aide de la page dise les
    touches RÉSOLUES : une action surchargée prend ses touches de la surcharge (aucune : elle se
    tait), et une touche que la surcharge donne quitte l'action qui l'avait par défaut. Un
    raccourci sans nom d'action (Échap) ne se surcharge pas."""
    if not override:
        return tuple(shortcuts)
    taken = {key for keys in override.values() for key in keys}
    placed, resolved = set(), []
    for shortcut in shortcuts:
        if not shortcut.names:
            resolved.append(shortcut)
            continue
        rows = []
        for index, (key, name) in enumerate(zip(shortcut.keys, shortcut.names)):
            target = shortcut.targets[index] if index < len(shortcut.targets) else ''
            if name not in override:
                if key not in taken:
                    rows.append((key, name, target))
            elif name not in placed:
                placed.add(name)
                rows.extend((given, name, target) for given in override[name])
        if rows:
            keys, names, targets = zip(*rows)
            resolved.append(replace(shortcut, keys=keys, names=names,
                                    targets=targets if shortcut.targets else ()))
    return tuple(resolved)


def override_problems(brick: str, override) -> list:
    """Ce qui rend inapplicable une surcharge `{action: [touches]}` des touches de `brick` — []
    si elle est juste. LA validation, pour le préréglage d'une page (`Surface.keymap_problems`)
    comme pour le réglage d'un compte (`utils/user_keys.py`) : une action que la brique ne nomme
    pas, des touches qui ne sont pas une liste de noms, une touche donnée à deux actions."""
    if not isinstance(override, dict):
        return [f"`{KEYS_OPTION}` est une table « action → touches »"]
    known = {name for s in BRICKS[brick].shortcuts for name in s.names} if brick in BRICKS else set()
    problems, owner = [], {}
    for name, keys in override.items():
        if name not in known:
            problems.append(f"donne des touches à « {name} », que la brique {brick} ne nomme pas")
        if not isinstance(keys, (list, tuple)) or not all(isinstance(k, str) and k for k in keys):
            problems.append(f"les touches de « {name} » sont une liste de noms de touches")
            continue
        for key in keys:
            if owner.setdefault(key, name) != name:
                problems.append(f"donne {key} à « {owner[key]} » et à « {name} »")
    return problems


def merge_overrides(lower, upper) -> dict:
    """Deux surcharges d'une même brique en UNE, `upper` l'emportant (le réglage d'un compte sur
    le préréglage d'une page) : une action que `upper` nomme prend ses touches de lui, et une
    touche qu'il donne quitte l'action de `lower` qui l'avait — la règle de `resolve_shortcuts`,
    un étage plus haut."""
    lower, upper = lower or {}, upper or {}
    taken = {key for keys in upper.values() for key in keys}
    merged = {name: [k for k in keys if k not in taken]
              for name, keys in lower.items() if name not in upper}
    merged.update({name: list(keys) for name, keys in upper.items()})
    return merged


def offered(shortcuts, options=None) -> tuple:
    """Les raccourcis qui EXISTENT là où la brique reçoit `options` : un raccourci lié à une option
    d'emplacement absente n'existe pas. LA règle — lue par les conflits, les priorités, l'aide des
    pages et l'assistant (une brique de page n'y reçoit aucune option : 2026-12-17, Tab des repères
    de l'inspecteur, qui n'existe que dans une liste qui en a)."""
    options = options or {}
    return tuple(s for s in shortcuts if not s.option or options.get(s.option))


def key_conflicts(slots, account_keys=None) -> list:
    """Les CONFLITS de touches entre les briques d'une même page : `[(touche, brique, autre
    brique)]` — une touche de portée « page » que deux briques prennent, telles que la page les
    résout (préréglage de l'emplacement, puis réglage du compte). `slots` : ce qui porte `brick`
    et `options` (les emplacements d'une surface ; les briques de page d'une page d'app). Une
    brique qui SUIT une touche ne la prend pas ; un raccourci lié à une option absente n'existe
    pas. LA règle — celle que tient `BrickShortcutsTest` sur chaque surface déclarée, et que
    lit le réglage d'un compte (`utils/user_keys.account_conflicts`)."""
    owner, found = {}, []
    for slot in slots:
        if slot.brick not in BRICKS:
            continue
        options = slot.options or {}
        override = merge_overrides(options.get(KEYS_OPTION), (account_keys or {}).get(slot.brick))
        for shortcut in offered(resolve_shortcuts(BRICKS[slot.brick].shortcuts, override), options):
            if shortcut.scope != 'page' or shortcut.follows:
                continue
            for key in shortcut.keys:
                if owner.setdefault(key, slot.brick) != slot.brick:
                    found.append((key, owner[key], slot.brick))
    return found


def _composed(brick, keymap=None) -> tuple:
    """Les raccourcis d'une brique, ceux qu'elle HÉRITE de ce qu'elle contient compris, et les
    touches que deux niveaux de la composition déclarent : `(raccourcis, superposées)`. La règle
    (décision de Fabien du 2026-12-08, `WAMA_VOLETS §3-ter`) :
      - ses propres raccourcis, résolus par `keymap[sa clé]` ;
      - ceux de chaque brique contenue (`UIBrick.walk`, l'ordre de `contains`), résolus par le
        préréglage que la composée lui donne (`part_keys`) puis par `keymap[sa clé]` — le réglage
        d'un compte va à la brique FONDAMENTALE, et la suit partout où elle est montée ;
      - à la portée de la MAIN : une touche « partout sur la page » d'une brique contenue ne vaut,
        dans la composée, que quand celle-ci a la main (le clavier commun, `scope: 'brick'`) — ou,
        pour une COUCHE (la visionneuse), quand elle est ouverte (`layer`) ;
      - un raccourci lié à une option d'emplacement ou à une saisie ne s'hérite pas (la composée ne
        donne aucune option à ce qu'elle monte) ;
      - une touche que déclarent la composée et une brique qu'elle contient suit la CASCADE, comme
        le clavier commun (`wama-keys.js`, la brique la plus proche d'abord) : la contenue la
        prend, la composée sinon — la paire se dit (`superposées`, `key_priorities`). La
        visionneuse : ←/→ reculent ou avancent d'un saut quand son transport les prend (pendant
        la lecture), sinon changent de fichier.
    `keymap` : `{brique: {action: [touches]}}` (le réglage d'un compte, le préréglage d'une page)."""
    keymap = keymap or {}
    found = brick if isinstance(brick, UIBrick) else BRICKS[brick]
    own = resolve_shortcuts(found.shortcuts, keymap.get(found.key))
    members = list(found.walk())
    # La portée de la MAIN de la composée : une COUCHE (ses touches à elle sont `layer` — la
    # visionneuse, une modale) donne la sienne à ce qu'elle hérite, sinon « quand elle a la main ».
    hand = 'layer' if any(s.scope == 'layer' for s in found.shortcuts) else 'brick'
    # Le préréglage des parties : celui des composées intermédiaires, sous celui de la brique.
    presets = {}
    for holder in [*(BRICKS[m] for m, _a in members if m in BRICKS), found]:
        for part, override in holder.part_keys.items():
            presets[part] = merge_overrides(presets.get(part), override)
    takers = {found.key: {key: s for s in own for key in s.keys}}
    shortcuts, overlaps = list(own), []
    for member, ancestors in members:
        if member not in BRICKS:
            continue
        resolved = resolve_shortcuts(BRICKS[member].shortcuts,
                                     merge_overrides(presets.get(member), keymap.get(member)))
        mine = takers.setdefault(member, {})
        for shortcut in resolved:
            if shortcut.option or shortcut.scope == 'field':
                continue
            shortcut = replace(shortcut, part=member,
                               scope=hand if shortcut.scope == 'page' else shortcut.scope)
            for key in shortcut.keys:
                # La composée la plus proche qui déclare la même touche : celle que la contenue
                # précède (`ancestors` va de la brique à celle qui contient directement).
                holder = next((h for h in reversed(ancestors) if key in takers.get(h, {})), None)
                if holder is not None:
                    overlaps.append({'key': key, 'near': (member, shortcut.action),
                                     'far': (holder, takers[holder][key].action)})
            shortcuts.append(shortcut)
            mine.update({key: shortcut for key in shortcut.keys})
    return tuple(shortcuts), overlaps


def keys_of(brick, keymap=None) -> tuple:
    """LES raccourcis d'une brique tels qu'une page les lit : les siens et ceux qu'elle hérite des
    briques qu'elle contient (`_composed`). `brick` : sa clé, ou la brique elle-même."""
    return _composed(brick, keymap)[0]


def _priority(key, near, far, scope='brick', inside='') -> dict:
    """Une priorité VOULUE entre deux briques, `near` et `far` = `(brique, action)` : ce que dit
    l'aide (« Espace : lecture / pause quand l'aperçu a la main, sinon déplier la card »).
    `inside` : la composée où `near` est une brique contenue — elle la précède dans la cascade
    (la visionneuse et son transport)."""
    label = key_label(key)
    names = {side: (BRICKS[b].name if b in BRICKS else b) for side, (b, _a) in
             (('near', near), ('far', far))}
    if inside:
        said = (f"{label} : {near[1]} quand « {names['near']} » la prend, "
                f"sinon {far[1]} (« {names['far']} »)")
    else:
        when = 'est ouvert(e)' if scope == 'layer' else 'a la main'
        said = (f"{label} : {near[1]} quand « {names['near']} » {when}, "
                f"sinon {far[1]} (« {names['far']} »)")
    return {'key': key, 'label': label, 'inside': inside,
            'near': {'brick': near[0], 'name': names['near'], 'action': near[1]},
            'far': {'brick': far[0], 'name': names['far'], 'action': far[1]},
            'note': f"sinon {label} : {far[1]} — {names['far']}", 'said': said}


def shortcut_rows(brick: str, shortcuts, priorities) -> list:
    """Les raccourcis de `brick` tels que l'AIDE les dit (`Shortcut.to_dict`), chacun avec les
    priorités voulues de ses touches (`priorities`, les phrases entières) ; le « sinon » d'une
    touche que la brique prend quand elle a la main est ajouté à l'action (« lecture / pause
    (sinon Espace : déplier / replier la card choisie — Inspecteur) ») — l'aide de la page et
    celle d'une surface le montrent sans rien savoir de la cascade. Une touche héritée porte la
    priorité de sa brique fondamentale dans la composée (`part`, `inside`)."""
    rows = []
    for shortcut in shortcuts:
        row = shortcut.to_dict()
        notes = [p for p in priorities if p['key'] in shortcut.keys
                 and ((p['inside'] == brick and p['near']['brick'] == shortcut.part)
                      or (not p['inside'] and p['near']['brick'] == brick))]
        if notes:
            row['priorities'] = [p['said'] for p in notes]
            row['action'] = f"{row['action']} ({' ; '.join(p['note'] for p in notes)})"
        rows.append(row)
    return rows


def key_priorities(slots, account_keys=None) -> list:
    """Les PRIORITÉS VOULUES entre les briques d'une page (2026-12-08, décision de Fabien : la
    cascade de proche en proche, et le contrôle étendu aux briques imbriquées et aux couches) —
    une touche que deux niveaux déclarent n'est pas un conflit (`key_conflicts`), c'est une
    priorité, et elle se DIT : `[{key, label, near, far, said}]`.
      - dans une composée : une touche qu'elle déclare et qu'une brique contenue déclare aussi —
        la contenue d'abord, la composée sinon (la visionneuse : ←/→ font le saut de son
        transport quand il les prend, sinon changent de fichier) ;
      - entre deux briques de la page : une touche « quand elle a la main » d'une brique, prise
        « partout sur la page » par une autre — la première d'abord, la seconde sinon (Espace :
        l'aperçu de la card qui a la main, sinon l'inspecteur).
    `slots` : comme `key_conflicts` (`brick`, `options`)."""
    keymap = dict(account_keys or {})
    for slot in slots:
        if slot.brick in BRICKS:
            keymap[slot.brick] = merge_overrides((slot.options or {}).get(KEYS_OPTION),
                                                 (account_keys or {}).get(slot.brick))
    found, page, nearer = [], {}, []
    for slot in slots:
        if slot.brick not in BRICKS:
            continue
        options = slot.options or {}
        shortcuts, overlaps = _composed(slot.brick, keymap)
        found += [_priority(k['key'], k['near'], k['far'], inside=slot.brick) for k in overlaps]
        for shortcut in offered(shortcuts, options):
            if shortcut.follows:
                continue
            for key in shortcut.keys:
                if shortcut.scope == 'page':
                    page.setdefault(key, (slot.brick, shortcut.action))
                elif shortcut.scope in ('brick', 'layer'):
                    nearer.append((key, (slot.brick, shortcut.action), shortcut.scope))
    for key, near, scope in nearer:
        far = page.get(key)
        if far and far[0] != near[0]:
            found.append(_priority(key, near, far, scope=scope))
    return found


#: Le raccourci de la PAGE elle-même (2026-10-29, contrôles de page) : l'aide de la page. Déclaré
#: comme ceux des briques — la liste de l'aide, la bulle du premier passage, le module qui l'écoute
#: (`wama-page-controls.js`) et l'assistant le lisent d'ici, aucun ne l'écrit.
PAGE_HELP_SHORTCUT = Shortcut(('?',), "afficher l'aide de cette page et ses raccourcis", 'page')


def tempo_shortcuts(scope: str = 'brick', tap_target: str = '') -> tuple:
    """Les touches de la CONSIGNE DE TEMPO (2026-12-05, Fabien : « l'équivalent [de J/K/L] pour le
    contrôle du tempo », proposition A ; `ROUTE §10.7`) — traitées par l'axe (`WamaAxis.keys`)
    partout où il joue : par leur position, la même en AZERTY et QWERTY. Le transport et la
    visionneuse les déclarent par cette fonction, une seule écriture de leurs libellés
    (revérification du 2026-12-06 : deux copies, dont le texte avait déjà divergé). `tap_target` :
    le bouton « Tap » que T actionne, quand la brique en montre un (son infobulle dit alors la touche)."""
    return (
        Shortcut(('KeyU', 'KeyO'), 'tempo −1 / +1 bpm (−1 / +1 % de vitesse sans tempo connu)',
                 scope, names=('tempo_down', 'tempo_up')),
        Shortcut(('Shift+KeyU', 'Shift+KeyO'), 'tempo −5 / +5 bpm (−5 / +5 % sans tempo connu)',
                 scope, names=('tempo_down_more', 'tempo_up_more')),
        Shortcut(('KeyI', 'Alt+KeyI'), "retour au tempo d'origine (×1) / vitesse fixe "
                 'ou tempo fixe (tenu à chaque mesure)', scope, names=('tempo_reset', 'tempo_mode')),
        Shortcut(('KeyT',), 'taper le tempo', scope, targets=(tap_target,) if tap_target else (),
                 names=('tap_tempo',)),
    )


@dataclass(frozen=True)
class UIBrick:
    key: str
    name: str
    description: str
    #: Le module JS de la brique. Une brique de SURFACE s'y enregistre
    #: (`WamaSurface.registerBrick`) ; une brique de PAGE peut n'en avoir aucun à elle.
    script: str = ''
    consumes: tuple = ()
    emits: tuple = ()
    worlds: tuple = WORLDS
    #: Modules JS communs dont la brique a besoin, chargés AVANT son script (ordre gardé) — et
    #: les FEUILLES de style qu'elle demande (`.css`, 2026-10-29 : celle de uPlot), posées en tête.
    requires: tuple = ()
    #: Brique de PAGE (2026-10-19, décision de Fabien, `ROUTE §F3b`) : le fichier par lequel une
    #: page la monte — le gabarit qu'elle inclut, ou le script que la page de base charge pour
    #: toutes quand la brique n'a pas de gabarit à elle. Vide : une brique de SURFACE, posée sur
    #: la grille d'une surface.
    mount: str = ''
    #: Une brique de page qui a SA page (2026-12-08 — le Studio, une scène, un lecteur du Lab) : le
    #: sélecteur qui dit qu'elle est sur la page, quand ni le volet ni le centre d'une page d'app ne
    #: la portent. Elle partage sa page avec les briques que la page de base charge partout
    #: (`utils/volet.page_groups`), pas avec celles des pages d'application.
    found_by: str = ''
    #: … et les ROUTES de sa page (2026-12-30), par leur nom (`studio:index`) : ce qui dit sur quelle page
    #: l'assistant la trouve (`utils/volet.own_pages`). Vide pour une brique que n'importe quelle page
    #: peut montrer (le lecteur de démonstrations) : elle n'est alors la brique d'aucune page.
    routes: tuple = ()
    #: Une brique de SURFACE qu'un script de la page de base monte AUSSI hors des surfaces (2026-12-30 — la
    #: ligne de temps, dans la zone temporelle d'une card) : le sélecteur qui dit qu'elle y est. L'aide de la
    #: page et les infobulles disent alors ses touches (`utils/volet.page_controls_config`).
    also_at: str = ''
    #: Ce que LIT une brique de page : rien ne circule jusqu'à elle (`consumes` reste vide), elle
    #: lit ce que DÉCLARE l'app qui la monte — `'app.<facette>'` (`builtin.app.APP_FACETS`) ou le
    #: manifeste d'un autre kind de l'app (`'pipeline'`). Décision du 19/10 : pas de type
    #: « élément » dans `catalog.data_types`, qui nomme ce qui circule par les ports.
    declarations: tuple = ()
    #: Ses raccourcis clavier (`Shortcut`) : ce qu'elle fait au clavier, et à quelle portée — les
    #: SIENS ; ceux des briques qu'elle contient s'en lisent par `keys_of`, jamais recopiés ici.
    shortcuts: tuple = ()
    #: Les COUCHES de surcouche qu'elle sait dessiner par-dessus un média (clés du registre
    #: `utils/overlay_layers.LAYERS`, 2026-12-19) : ce qu'un compte y montre ou cache, comme il règle
    #: ses touches. Les siennes seules : une brique qui dessine les déclare toutes.
    layers: tuple = ()
    #: Les briques qu'elle CONTIENT (2026-12-08 — décision de Fabien : « l'aperçu n'a pas de
    #: particularité, il hérite de ce qu'il contient » ; champ commun avec la brique COMPOSÉE de la
    #: zone temporelle, `ROUTE §10.7`). ORDONNÉ : c'est aussi l'ordre d'empilement à l'écran (ligne
    #: de temps, segments, automation). Une composée peut en contenir une autre : `walk` /
    #: `contained` les parcourent en profondeur, sans doublon ni cycle. Ce que la composée en tire :
    #: leurs raccourcis (`keys_of`) ; leurs scripts (à venir, étape 2 de la zone temporelle).
    contains: tuple = ()
    #: … et COMMENT elle les range, quand elle ne les dessine pas elle-même (2026-12-23, `WAMA_VOLETS
    #: §3-ter`, préalable de la card universelle) : l'arbre des briques composées de la disposition
    #: (`{'rows'|'columns'|'tabs': [part, …]}`, une part `{'brick': clé, 'size'?}`), rendu sans moteur de
    #: grille par `WamaLayout.composed`. Une feuille peut naître repliée à son titre (`'collapsed': True`).
    #: Les mêmes clés que `contains`, dans le même ordre (`register_brick` le vérifie).
    composition: dict = field(default_factory=dict, hash=False, compare=False)
    #: Le PRÉRÉGLAGE de touches que la composée donne à une brique qu'elle contient, `{brique:
    #: {action: [touches]}}` — la forme du préréglage d'une page (`KEYS_OPTION`) : la visionneuse
    #: garde un saut sur ←/→ pendant la lecture. Le réglage d'un compte passe encore par-dessus.
    part_keys: dict = field(default_factory=dict, hash=False, compare=False)
    #: Ce que son TITRE offre en plus du repli (2026-12-27, `WAMA_VOLETS §3-ter`), dit une fois pour que tout
    #: titre se lise pareil (`{% brick_title_actions %}`) : ce que son « + » ajoute (clés d'`additions`), et la page où
    #: se gère ce qu'elle range, (nom de la route — `?…` compris —, ce que dit l'icône).
    adds: tuple = ()
    page: tuple = ()
    #: La teinte de son icône quand AUCUNE page n'est à elle (« Temporaires »), dans les teintes du menu.
    tone: str = ''

    @property
    def color(self) -> str:
        """La couleur de l'icône de son titre : celle que le MENU donne à sa page (2026-12-27, Fabien : « alignées
        avec leur couleur dans les menus ») — une page du compte ou une surface ; sans page, sa `tone`."""
        from wama.common.app_registry import page_entry
        route = self.page[0].partition('?')[0] if self.page else ''
        entry = page_entry(route) or {'tone': self.tone}
        return entry.get('color') or (f"rgb(var(--bs-{entry['tone']}-rgb))" if entry.get('tone') else '')

    #: Ce qu'il lui suffit de trouver pour se poser sur une surface qui ne la DÉCLARE pas — la
    #: palette des briques (2026-12-05, `WAMA_VOLETS §3-ter` marche ③), jugée par `Surface.fit` :
    #:   `fits_reads` : un média lu par la page, d'une de ces NATURES (l'option `role` le nomme) —
    #:                  celles de `consumes` que la brique montre sans rien d'autre ;
    #:   `fits_edits` : la valeur que la page édite, quelle qu'elle soit ;
    #:   `fits_kept`  : en plus, que la page en GARDE les versions (`Surface.keeps_revisions`) — une
    #:                  liste de versions sur une page qui n'en garde aucune resterait vide.
    #: Ni l'un ni l'autre : la brique a besoin d'options, de réglages ou de routes que seule la page
    #: qui la déclare donne (le mixeur ses niveaux, les intervenants leur réglage) — elle ne
    #: s'ajoute pas.
    fits_reads: tuple = ()
    fits_edits: bool = False
    fits_kept: bool = False
    #:   `fits_axis` : une LIGNE DE TEMPS — un axe qu'une brique de la page charge (`Surface.timed`) ;
    #:                 la brique n'a besoin que de lui (le métronome, 2026-12-06).
    fits_axis: bool = False
    #: La taille qu'elle prend une fois ajoutée (colonnes, rangées de la grille — des 48 colonnes
    #: depuis le 2026-12-20, `GRID_COLUMNS` ; des rangées de 11,5 px depuis le 2026-12-21, `ROW_HEIGHT`).
    size: tuple = (24, 24)
    #: Ce que l'utilisateur peut en faire sur une page (2026-12-16, proposé par Fabien le 15/12,
    #: `WAMA_VOLETS §3-ter`) : la RETIRER de la page (`removable`), la DÉPLACER — la placer,
    #: l'imbriquer, l'épingler, l'ouvrir dans une autre fenêtre (`movable`) —, la RETAILLER
    #: (`resizable`, à part depuis le 2026-12-24). Oui par défaut. L'interface d'agencement le fait
    #: respecter quel que soit le moteur (`wama-layout.js`, `allows`), et la disposition gardée aussi
    #: (`clean_layout`).
    removable: bool = True
    movable: bool = True
    resizable: bool = True
    #: Son ÉPINGLE (déclarée par son script jusqu'au 2026-12-24) : `True`, offerte figée aussi (le
    #: transport : il reste sous la main quand la partition défile) ; `False`, jamais ; `None`, quand la
    #: disposition est modifiable, comme toute brique.
    dockable: Optional[bool] = None
    #: Sa HAUTEUR, par nature (B17, `WAMA_VOLETS §3-ter` ; décidée le 2026-12-14, la règle confirmée
    #: par Fabien le 2026-12-19) — une des `BRICK_HEIGHTS` :
    #:   `content` : à la hauteur de son contenu, sans borne (un formulaire, des réglages) ;
    #:   `fill`    : elle REMPLIT la place qu'on lui donne (une scène, une ligne de temps, une
    #:               visionneuse) ;
    #:   `scroll`  : elle suit son contenu jusqu'à sa taille UTILE, au-delà son contenu défile en elle
    #:               (une file, une liste, un long texte).
    #: Dans une colonne qui défile d'un seul tenant (le volet), une brique `content` s'y déroule
    #: entière — pas de défilement dans un défilement (Fabien, 2026-10-31) ; une `fill` ou une
    #: `scroll` s'y borne à sa taille utile (Fabien, 2026-11-18 : « une brique qui contient
    #: énormément de texte se met en mode slide »). La règle vit dans l'interface d'agencement
    #: (`wama-layout.js`, `fitLimit`), quel que soit le moteur.
    height: str = 'content'
    #: L'OPACITÉ de son cadre et de son fond, cadenas fermé, quand elle en déclare une (2026-12-31, décision de
    #: Fabien : « opacité à 0 par défaut sur les pages de catalogues ») : 0 pour une brique dont le contenu dessine
    #: déjà le sien (un bandeau, des tuiles, une card). `None` : le réglage du compte (`volet.brick_opacity`). Un
    #: agencement passe devant, brique par brique (`clean_layout`, `opacity`).
    opacity: Optional[int] = None
    #: Son contenu est fait de SECTIONS qu'un compte range (2026-12-31, décision de Fabien : « les sections doivent être
    #: des sous-briques […] pour permettre leur réorganisation ») : les groupes d'un schéma, les étapes d'un pipeline, les
    #: parts d'une fiche. Elles viennent de la donnée montrée, pas du registre : chacune porte sa clé dans la page
    #: (`data-wama-section`), leur ordre se garde avec l'agencement (`clean_layout`, `sections`).
    sections: bool = False

    @property
    def is_page(self) -> bool:
        return bool(self.mount)

    def walk(self):
        """Les briques contenues, en profondeur dans l'ordre de `contains` : `(clé, ancêtres)` —
        `ancêtres` : de cette brique à celle qui la contient directement. Une brique déjà vue (un
        doublon, un cycle) ne se reparcourt pas ; une clé inconnue est rendue telle quelle (le
        registre la refuse, `BrickCompositionTest`)."""
        seen = {self.key}

        def down(brick, ancestors):
            for key in brick.contains:
                if key in seen:
                    continue
                seen.add(key)
                yield key, ancestors
                if key in BRICKS:
                    yield from down(BRICKS[key], (*ancestors, key))
        yield from down(self, (self.key,))

    def contained(self) -> tuple:
        """Les clés des briques qu'elle contient, en profondeur, dans l'ordre (`walk`)."""
        return tuple(key for key, _a in self.walk())

    def scripts(self) -> list:
        return [*(r for r in self.requires if not r.endswith('.css')),
                *([self.script] if self.script else [])]

    def styles(self) -> list:
        """Les feuilles de style que la brique demande (`requires` en `.css`)."""
        return [r for r in self.requires if r.endswith('.css')]

    def mechanisms(self) -> list:
        """Les mécanismes dont la brique est COMPOSÉE (2026-10-19, « trois niveaux » — une brique
        est un tout, un mécanisme une pièce) : ceux qui tiennent ce qu'elle charge (`requires`) et
        le fichier qui la monte (`mount`), et ceux que son script et ce fichier consomment, par la
        détection même du balayage d'adoption (`mecanismes_scan.consumers`, symbole ou nom de
        fichier) — un global de `base.html` (le lecteur audio commun) compte comme un module
        chargé. Rien ne se redéclare ici : la composition se lit du code, elle ne peut pas
        diverger de lui."""
        from wama.common.services.mecanismes_scan import owners_of_path
        keys = {key for path in (*self.requires, self.mount) if path
                for key in owners_of_path(path)}
        for path in dict.fromkeys(p for p in (self.script, self.mount) if p):
            found = source_file(path)
            if found:
                keys |= _FILE_MECHANISMS.get(found, _mechanisms_consumed)
        return sorted(keys)

    def adoption(self) -> dict:
        """Les apps qui montent une brique de PAGE : l'adoption MESURÉE du (des) mécanisme(s) qui
        tient son fichier de montage (`app_registry.measured_adoption`, le rapport de `/apps/`) —
        `{'apps': {app: True | 'partial' | False}, 'criteria': [...], 'measured_at'}`. Vide pour
        une brique de surface : ce sont ses surfaces qui la montent."""
        from wama.common.app_registry import combined_state, measured_adoption
        from wama.common.services.mecanismes_scan import owners_of_path
        merged = {'apps': {}, 'criteria': [], 'measured_at': None}
        if not self.mount:
            return merged
        states = {}
        for key in owners_of_path(self.mount):
            measure = measured_adoption(key)
            merged['criteria'] += measure['criteria']
            merged['measured_at'] = merged['measured_at'] or measure['measured_at']
            for app, state in measure['apps'].items():
                states.setdefault(app, []).append(state)
        merged['apps'] = {app: combined_state(found) for app, found in sorted(states.items())}
        return merged

    def to_dict(self) -> dict:
        return {'key': self.key, 'name': self.name, 'description': self.description,
                'script': self.script, 'requires': list(self.requires),
                'consumes': list(self.consumes),
                'emits': list(self.emits), 'worlds': list(self.worlds),
                'mount': self.mount, 'declarations': list(self.declarations),
                'fits_reads': list(self.fits_reads), 'fits_edits': self.fits_edits,
                'fits_kept': self.fits_kept, 'fits_axis': self.fits_axis,
                'contains': list(self.contains), 'composition': self.composition,
                'removable': self.removable, 'movable': self.movable, 'resizable': self.resizable,
                'dockable': self.dockable, 'height': self.height, 'opacity': self.opacity,
                'sections': self.sections,
                # Les siens ET ceux qu'elle hérite de ce qu'elle contient (`part` les distingue).
                'shortcuts': [s.to_dict() for s in keys_of(self)]}


#: L'emplacement d'une brique AJOUTÉE par un compte : ce préfixe, puis sa clé au registre — un
#: emplacement déclaré n'en porte jamais (`register_surface`).
ADDED_PREFIX = 'added-'

#: Les gestes qu'une brique peut REFUSER (`UIBrick.removable`, `movable`, `resizable`, `dockable`).
BRICK_LIMITS = ('removable', 'movable', 'resizable', 'dockable')


def brick_limits(key: str) -> dict:
    """Ce que la brique `key` du registre REFUSE (`{'movable': False}`…) — rien pour une brique
    qui permet tout, ou qu'aucune ligne du registre ne porte (le bloc de tête du volet) —, et l'épingle
    qu'elle offre toujours (`{'dockable': True}`). Ce que
    portent les emplacements envoyés à la page (`BrickSlot`, `volet.PanelSlot`) : la règle des
    gestes vit dans l'interface d'agencement (`wama-layout.js`, `allows`), la déclaration ici."""
    brick = BRICKS.get(key or '')
    if brick is None:
        return {}
    return {**{flag: False for flag in BRICK_LIMITS if getattr(brick, flag) is False},
            **({'dockable': True} if brick.dockable else {})}


#: Les natures de hauteur d'une brique (`UIBrick.height`) ; la première est celle par défaut.
BRICK_HEIGHTS = ('content', 'fill', 'scroll')


def brick_height(key: str) -> str:
    """La nature de hauteur de la brique `key` du registre (`UIBrick.height`) ; `content` pour une
    clé qu'aucune ligne ne porte (le bloc de tête du volet). Ce que portent les emplacements
    envoyés à la page, à côté de `brick_limits`."""
    brick = BRICKS.get(key or '')
    return brick.height if brick is not None else BRICK_HEIGHTS[0]


def brick_opacity_default(key: str) -> dict:
    """L'opacité que DÉCLARE la brique `key` (`{'opacity': 0}`, `UIBrick.opacity`) — rien quand elle suit le réglage du
    compte. Ce que portent les emplacements envoyés à la page, à côté de `brick_limits`."""
    brick = BRICKS.get(key or '')
    return {} if brick is None or brick.opacity is None else {'opacity': brick.opacity}


def brick_sections(key: str) -> dict:
    """`{'sections': True}` pour une brique faite de sections qu'on range (`UIBrick.sections`), rien pour une autre. Ce
    que portent les emplacements envoyés à la page, à côté de `brick_limits`."""
    brick = BRICKS.get(key or '')
    return {'sections': True} if brick is not None and brick.sections else {}


#: La brique qui montre les PROPOSITIONS faites sur le texte édité (`services/text_proposals`) : sa
#: présence ouvre leur route et leur suivi à l'enregistrement (`Surface.proposes`).
PROPOSALS_BRICK = 'text_proposals'

#: La brique qui liste des segments à corriger : sa présence ouvre la lecture de l'accord des versions sur
#: ces segments-là (`Surface.lists_segments`, 2026-12-28).
SEGMENTS_BRICK = 'segment_list'
#: L'option d'un emplacement qui COMPARE (2026-12-29) : la brique de la page posée une seconde fois, en
#: lecture, sur une autre version du même texte (`Surface.for_comparison`).
COMPARES_OPTION = 'compares'


@dataclass(frozen=True)
class BrickSlot:
    """Une brique placée sur une surface : position et taille PAR DÉFAUT (l'utilisateur les
    change sur la page), options propres à cet emplacement. `zone` : la grille du centre
    (`grid`) ou la colonne d'un volet (`SIDE_ZONES`, où `x` vaut 0 et `w` 1 — `y` est l'ordre et `h` la
    hauteur, en rangs de la même grille : 11,5 px depuis le 2026-12-21, `ROW_HEIGHT`).

    `face` (2026-11-19, décision de Fabien : « pas d'objection pour ouvrir la preview en écriture là
    où c'est justifié ») : l'ÉTAPE du pipeline dont l'onglet de l'aperçu monte AUSSI cette brique,
    avec le transport — et la laisse écrire les réglages de l'élément et lancer ses étapes, comme
    dans la page (`preview_utils._brick_face`, `WamaSurface.view` avec `edit`). Le mixeur des pistes
    séparées du composer, dans l'onglet « Pistes séparées ». Vide : la page seule.

    `added` (2026-12-05) : un emplacement que la page ne déclare pas, posé par un compte depuis la
    palette des briques (`Surface.with_added`).

    `collapsed` (2026-12-23, `WAMA_VOLETS §3-ter`) : la brique se REPLIE-t-elle à son titre sur la page
    finie, disposition figée ? `True`, repliée au départ ; `False`, dépliée, le triangle à portée ; `None`,
    la page n'en dit rien — elle se replie comme toute autre quand la disposition est modifiable. Le mot
    est celui des groupes de réglages (`param_schema.ParamGroup.collapsed`)."""
    id: str
    brick: str
    x: int
    y: int
    w: int
    h: int
    options: dict = field(default_factory=dict)
    zone: str = 'grid'
    face: str = ''
    added: bool = False
    collapsed: bool | None = None

    def to_dict(self) -> dict:
        return {'id': self.id, 'brick': self.brick, 'x': self.x, 'y': self.y, 'w': self.w,
                'h': self.h, 'options': dict(self.options), 'zone': self.zone,
                **({'face': self.face} if self.face else {}),
                **({'added': True} if self.added else {}),
                **({'collapsed': self.collapsed} if self.collapsed is not None else {}),
                'height': brick_height(self.brick), **brick_opacity_default(self.brick), **brick_sections(self.brick),
                **brick_limits(self.brick)}


#: Ce qu'un emplacement DÉCLARE — les champs de `BrickSlot`, ceux qu'un manifeste d'app écrit. Le
#: reste de `BrickSlot.to_dict()` (`height`, `removable`, `movable`) se LIT au registre des briques
#: pour la page : un manifeste ne le porte pas, le gabarit le refuse (revérification du 2026-12-20 —
#: un `"height"` écrit dans un manifeste ne changeait rien, sans erreur).
SLOT_FIELDS = tuple(f.name for f in dataclass_fields(BrickSlot))


#: Les contenus témoins qui sont une VARIANTE d'un type de données (2026-12-02) : `detections:qualified`
#: = les mêmes détections après la qualification (couleur, taille, distance). Deux champs d'un élément
#: peuvent porter le même type à deux étapes du pipeline (`detections_file`, puis `qualified_file`) :
#: un témoin qui leur donnait le même document cachait qu'une page lise le mauvais.
WITNESS_VARIANTS = ('detections:qualified',)


@dataclass(frozen=True)
class Surface:
    app: str
    key: str
    label: str
    #: Le modèle Django de l'élément (`'anonymizer.Media'`).
    model: str
    slots: tuple
    #: Rôle → champ de l'élément lu par la page (`{'image': 'file'}`). Un champ fichier est
    #: servi par son URL ; un document JSON (`detections_file`) est lu et rendu tel quel.
    reads: dict
    #: Champ ÉCRIT par la page et sa validation (rend la valeur assainie, lève `ValueError`).
    #: Un champ FICHIER est édité comme TEXTE et validé par la règle commune (`validate_text`) :
    #: `validate` ne se déclare que pour un champ de donnée. Un TUPLE nomme des champs
    #: ALTERNATIFS de même nature : la page édite le premier rempli (`edited`).
    #: `None` : une surface en LECTURE SEULE (2026-10-29, les vues d'analyse du face_analyzer —
    #: les premières briques d'interface du monde Data) : elle montre, rien ne s'y enregistre.
    edits: object
    #: Champs FICHIER qu'une brique peut éditer À LA PLACE du champ principal, un à la fois
    #: (2026-10-22, demande de Fabien : la partition complète du composer se corrige comme la
    #: réduite) — la page les ouvre par `ctx.retarget(champ)`, la route les lit et les écrit par
    #: `field`. Même nature que `edits` (texte d'un fichier) ; un champ vide ne s'édite pas.
    also_edits: tuple = ()
    validate: Optional[Callable] = None
    #: Process que l'écriture périme et que le ▶ de la BARRE de la page rejoue (`<app>:start_process`
    #: ; « Appliquer » de la brique d'historique jusqu'au 2026-12-21).
    reruns: str = ''
    #: L'élément peut-il s'ouvrir dans cette surface ? `(bool, raison)` — la raison s'affiche.
    #: Jugé AVANT la règle commune (un champ fichier vide nomme le process qui le produit).
    available: Optional[Callable] = None
    #: Rôles lus en JSON (document), les autres étant des fichiers servis par URL.
    documents: tuple = ()
    #: Rôles lus en TEXTE (2026-10-16 : la partition complète du composer, ABC en lecture seule à
    #: côté de celle qu'on édite) — le contenu du fichier, '' s'il n'y en a pas.
    texts: tuple = ()
    #: Valeurs de l'élément passées aux briques : nom de champ, ou fonction de l'élément quand la
    #: valeur se lit assainie (`{'classes': lambda media: sane_classes(media.classes2blur)}`).
    context: dict = field(default_factory=dict)
    #: L'élément TÉMOIN sur lequel le nocturne ouvre la surface pour capturer ses briques
    #: (2026-10-18, décision de Fabien : vignettes du catalogue des briques UI) — `{champ: valeur}`,
    #: une DONNÉE, donc aussi écrite au manifeste d'une app générée. Le sens d'une valeur se
    #: DÉDUIT du type du champ, comme `text_value` : pour un champ FICHIER elle nomme un CONTENU,
    #: dans les vocabulaires existants — une extension que `app_registry.media_extensions` range
    #: sous une nature (`.png`, `.md`, `.html`, `.abc`, `.wav`), ou un type de `catalog.data_types`
    #: (`detections`) ; pour un autre champ, c'est la valeur littérale (`media_type: image`). Le
    #: contenu se fabrique au harnais (`ui_smoke.witness_sample`). Vide : aucun témoin, aucune
    #: capture — la page le dit.
    witness: dict = field(default_factory=dict)
    # ── 2026-10-21, 4ᵉ surface : la page de correction du TRANSCRIBER (ROUTE §F3b, étape 2) ──
    # Ce qu'elle faisait seule et que toute surface peut désormais déclarer — chaque déclaration
    # est optionnelle, son absence garde le fonctionnement d'avant.
    #: La valeur ÉDITÉE telle que la page la reçoit, quand ce n'est pas le champ tel quel — une
    #: fonction de l'élément (la dernière correction, sinon la sortie ASR). Défaut : le champ.
    value: Optional[Callable] = None
    # (`autosave` RETIRÉ le 2026-12-21 : toute page enregistre d'elle-même après une pause — Fabien,
    # « tout s'ajoute dans l'historique, il n'y a rien à enregistrer » ; le Transcriber était seul à
    # le déclarer, et le bouton « Enregistrer » est parti.)
    #: Le geste « Terminer » — son libellé : un enregistrement marqué FINI, dont `saved` tire les
    #: conséquences ; dans la BARRE de la page (2026-12-21). Vide : pas de geste.
    finish: str = ''
    #: Appelée APRÈS l'écriture du champ : `saved(item, value, user, finished)` — les conséquences
    #: propres à l'app (texte de travail, lignes de segments, mesure de la correction).
    saved: Optional[Callable] = None
    #: RÉGLAGES de l'élément que la page lit et écrit par la route commune des réglages de l'app
    #: (`update_settings`, schéma de `params.py`) — titre, date, noms des intervenants.
    settings: tuple = ()
    #: Routes de GESTE de l'app qu'une brique appelle sans les connaître — `{geste: nom de route}`,
    #: résolues avec l'élément : un calcul que seul le serveur de l'app sait faire (recaler une
    #: borne sur les mots de la sortie ASR, transcrire une plage jouée, proposer des noms).
    routes: dict = field(default_factory=dict)
    #: Le RÉGLAGE de l'élément (type `mapping`, lu et écrit avec `settings` sans y être redit —
    #: `page_settings`) où la page GARDE la version
    #: écoutée de chaque média lu — `{rôle: clé de version}` (`sources_of`), l'original quand rien
    #: n'est noté (2026-10-22, demande de Fabien : « persister le choix de version de l'audio dans
    #: la card »). La page le lit à l'ouverture et l'écrit au choix, par la route commune des
    #: réglages ; une version qui n'existe plus (process décoché, sortie libérée) laisse l'original.
    #: Vide : le choix dure le temps de la page.
    sources_setting: str = ''
    #: L'ÉTAT du geste d'édition sur la card, quand l'élément le porte : `none | draft | done`
    #: (le bouton ✎ en contour pointillé ou plein, `edit-btn`) — une fonction de l'élément. Défaut :
    #: « corrigé » dès qu'une couche de corrections n'est pas vide.
    edit_state: Optional[Callable] = None
    #: La surface est RÉSERVÉE aux éléments dont ces champs ont ces valeurs — `{champ: valeur}`,
    #: ou `{champ: [valeurs]}` (2026-11-15, décision de Fabien : « la page d'édition suit
    #: simplement la nature du fichier traité », sans onglet). Une app déclare une surface par
    #: nature (l'image, la vidéo) ; la card n'en montre qu'UNE, celle de son élément
    #: (`concerns`, lu par `surface_button`) — une surface qui ne le concerne pas ne se propose
    #: pas, une surface qui le concerne et ne s'ouvre pas encore reste grisée avec sa raison.
    #: Une DONNÉE, comme `ProcessSpec.domains` : elle passe au manifeste. Vide : tout élément.
    only: dict = field(default_factory=dict)
    #: Des champs de l'élément dont la PRÉSENCE ouvre la page même quand ce qu'elle édite est encore
    #: vide (2026-11-17, le mixage en temps réel du composer : une card à pistes séparées s'ouvre pour
    #: les mixer avant d'avoir une partition) — la page montre alors ses autres briques, rien ne
    #: s'écrit dans le champ édité tant qu'on ne l'édite pas. Une DONNÉE (elle passe au manifeste).
    #: `added_parts` (`services/added_parts.PORT`) : les pistes ajoutées à la card, qui sont des cards et non un champ.
    opens_with: tuple = ()
    #: Des champs de `also_edits` que la page ouvre AVANT le principal quand ils sont remplis
    #: (2026-11-17, demande de Fabien : « si on a demandé la partition complète, c'est elle qu'on veut
    #: voir ») — dans l'ordre. La brique qui montre plusieurs versions ouvre sur le champ édité
    #: (`ctx.target`) : la déclaration suffit, aucune règle d'app dans le JS. Les autres restent à
    #: un choix. Une DONNÉE (elle passe au manifeste).
    edits_first: tuple = ()
    #: Ce que la page laisse faire de ses briques, au plus (`ARRANGE_LEVELS`, 2026-12-24).
    arranging: str = 'all'

    def concerns(self, item) -> bool:
        """L'élément est-il de ceux auxquels la surface se réserve (`only`) ?"""
        for name, wanted in (self.only or {}).items():
            allowed = wanted if isinstance(wanted, (list, tuple)) else (wanted,)
            if getattr(item, name, None) not in allowed:
                return False
        return True

    def page_settings(self) -> tuple:
        """Les réglages que la page lit et écrit : `settings`, puis `sources_setting` — déclaré
        une fois, à sa place (revérification du 2026-10-27 : la surface le redisait dans
        `settings`, et l'enregistrement l'exigeait)."""
        extra = (self.sources_setting,) if self.sources_setting else ()
        return tuple(dict.fromkeys(tuple(self.settings) + extra))

    def witness_problems(self) -> list:
        """Ce qui empêche de fabriquer le témoin déclaré — [] s'il se fabrique."""
        from django.db.models import FileField

        from wama.common.app_registry import media_extensions
        from wama.common.catalog.data_types import known_types
        extensions = {ext for exts in media_extensions().values() for ext in exts}
        problems = []
        try:
            meta = self.model_class()._meta
        except Exception as error:
            return [f"surface {self.id} : modèle {self.model} introuvable ({error})"]
        for name, value in (self.witness or {}).items():
            try:
                model_field = meta.get_field(name)
            except Exception:
                problems.append(f"surface {self.id} : témoin — champ inconnu « {name} »")
                continue
            if not isinstance(model_field, FileField):
                continue
            if not isinstance(value, str) or not (
                    value in known_types() or value in WITNESS_VARIANTS
                    or (value.startswith('.') and value[1:].lower() in extensions)):
                problems.append(f"surface {self.id} : témoin — « {name} » attend une extension "
                                f"connue ou un type de données, pas {value!r}")
        return problems

    def context_of(self, item) -> dict:
        return {name: (source(item) if callable(source) else getattr(item, source, None))
                for name, source in self.context.items()}

    @property
    def id(self) -> str:
        return f'{self.app}.{self.key}'

    def model_class(self):
        from django.apps import apps
        return apps.get_model(self.model)

    @property
    def fields(self) -> tuple:
        """Les champs que la page peut écrire — un seul, ou des ALTERNATIFS de même nature ;
        aucun pour une surface en lecture seule."""
        if not self.edits:
            return ()
        return tuple(self.edits) if isinstance(self.edits, (tuple, list)) else (self.edits,)

    @property
    def read_only(self) -> bool:
        """La surface MONTRE sans rien écrire (`edits=None`)."""
        return not self.fields

    def edited(self, item) -> str:
        """Le champ que la page écrit POUR CET élément : le premier alternatif rempli, sinon le
        premier déclaré (un champ de donnée vide s'édite ; un fichier vide se refuse à l'ouverture).
        '' pour une surface en lecture seule."""
        if self.read_only:
            return ''
        for name in self.fields:
            value = getattr(item, name, None)
            if (getattr(value, 'name', '') if self.text_value else value):
                return name
        return self.fields[0]

    def target(self, item, requested: str = '') -> str:
        """Le champ qu'une requête édite : `requested` s'il est l'un des `also_edits`, sinon le
        champ principal (`edited`). Lève `ValueError` pour un champ que la surface ne déclare pas —
        jamais un champ nommé par la page.

        Sans champ demandé, un principal VIDE cède au premier `also_edits` rempli (2026-11-13 : une
        card qui n'a que sa partition complète — une piste séparée, « partitions seules » — ne
        s'ouvrait pas, « rien à éditer », alors que la surface la déclare corrigeable).
        ⚠ Sans champ demandé, c'est le PRINCIPAL qu'on lit et qu'on écrit (le noyau de page n'envoie
        `field` que pour un autre champ) : le champ d'OUVERTURE se décide à part (`opening_field`)."""
        if not requested:
            main = self.edited(item)
            if self.text_value and not _file_name(item, main):
                return next((name for name in self.also_edits if _file_name(item, name)), main)
            return main
        if requested not in self.also_edits:
            raise ValueError(f"surface {self.id} : « {requested} » ne s'édite pas ici")
        return requested

    def opening_field(self, item) -> str:
        """Le champ sur lequel la page s'OUVRE quand l'adresse n'en demande aucun : le premier
        `edits_first` rempli (2026-11-17), '' sinon — la page ouvre alors sur `target`. Servi comme
        un champ demandé (`config.field`) : revenir au principal reste un choix de la page."""
        if not self.text_value:
            return ''
        return next((name for name in self.edits_first
                     if name in self.also_edits and _file_name(item, name)), '')

    @property
    def text_value(self) -> bool:
        """Les champs écrits sont-ils des FICHIERS, édités comme texte ? Lu du modèle, jamais
        déclaré ; des alternatifs de natures différentes ne sont pas une surface."""
        from django.db.models import FileField
        if self.read_only:
            return False
        try:
            meta = self.model_class()._meta
            return all(isinstance(meta.get_field(name), FileField)
                       for name in self.fields + tuple(self.also_edits))
        except Exception:
            return False

    def clean(self, value):
        """La valeur reçue de la page, assainie — lève `ValueError` si elle est refusée."""
        if self.read_only:
            raise ValueError(f"surface {self.id} : en lecture seule, rien ne s'y enregistre")
        if self.text_value:
            return validate_text(value)
        if self.validate is None:
            raise ValueError(f"surface {self.id} : aucune validation déclarée pour « {self.edits} »")
        return self.validate(value)

    def glue_pending(self) -> list:
        """Les crochets de code de la surface encore TROUS DE GLU (`tasks_gen.is_glue_hole`) : une
        app GÉNÉRÉE dont la glu n'est pas écrite (marche B, 2026-11-10). Sa page ne s'ouvre pas ;
        les passages qui ouvrent les surfaces sur leur témoin l'écartent EN LE DISANT — ce n'est
        pas une panne (`ui_smoke_surfaces.witness_surfaces`)."""
        import dataclasses
        from wama.common.manifests.codegen.tasks_gen import is_glue_hole
        return [f.name for f in dataclasses.fields(self)
                if 'Callable' in str(f.type) and is_glue_hole(getattr(self, f.name))]

    def can_open(self, item) -> tuple:
        """`(ouvrable, raison)` : l'élément s'ouvre-t-il dans cette surface ? La raison s'affiche
        sur le ✎ grisé et sur la page.

        Contrat de `available(item) -> (bool, raison)` (le trou de glu d'une app générée) : dire
        si la page s'ouvre sur CET élément et, sinon, pourquoi en une phrase pour l'utilisateur —
        une nature que la card n'a pas, un réglage à changer, un modèle à installer. Rien à dire
        d'un fichier édité encore vide : la règle commune nomme alors le process qui le produit.
        Lu à CHAQUE rendu d'une card : ni écriture, ni calcul long."""
        if not self.concerns(item):
            return False, "Cette page n'est pas celle de cet élément."
        from wama.common.services import added_parts
        if any(added_parts.parts_of(item) if name == added_parts.PORT else getattr(item, name, None)
               for name in self.opens_with):                                # un fichier vide est faux
            return True, ''
        if self.available is not None:
            try:
                ok, reason = self.available(item)
            except Exception as error:
                # Une disponibilité ILLISIBLE ferme la page en le disant, jamais la card qui porte
                # son ✎ (2026-11-10) — la règle des déclarations lues par chaîne (`process_eta`,
                # `declared_result`). Une app générée y a son trou de glu tant que la glu manque.
                import logging
                logging.getLogger(__name__).warning(
                    "[surfaces] disponibilité de %s illisible", self.id, exc_info=True)
                return False, f"Page indisponible : {error}"
            if not ok:
                return ok, reason
        if self.text_value and not _file_name(item, self.target(item)):
            return False, f"Rien à éditer : lancer d'abord {self._producer_label(item)}."
        return True, ''

    def _producer_label(self, item) -> str:
        """Le libellé du (des) process qui PRODUIT le fichier édité (sa sortie déclarée), lu du
        pipeline de l'élément — sinon le nom du champ. Des alternatifs se disent « ou »."""
        labels = []
        try:
            from wama.common.services.process_pipeline import pipeline_of
            pipeline = pipeline_of(item)
            for name in self.fields:
                for spec in (pipeline.specs if pipeline is not None else ()):
                    if name in (spec.outputs or ()):
                        labels.append(spec.label or spec.key)
        except Exception:
            pass
        return ' ou '.join(f'« {label} »' for label in (labels or self.fields))

    def sources_of(self, item, role: str, viewer=None) -> list:
        """Les VERSIONS d'un média lu entre lesquelles la page laisse choisir ce qu'on écoute
        (2026-10-21, demande de Fabien : « se rendre compte à l'oreille de l'amélioration ») :
        `[{key, label, name}]` — le champ du rôle d'abord (`key` vide ; « Original », ou le
        libellé du process qui l'écrit), puis chaque sortie de process du pipeline de l'élément
        du TYPE que consomment les briques qui lisent ce rôle (`UIBrick.consumes`, l'audio pour le
        transport et la ligne de temps), quand son process a lieu et l'a rendue (`output_of`).
        Et l'ENTRÉE de la card quand elle est de ce type et n'est pas déjà l'une d'elles
        (`preview_utils.work_input_name`, la déclaration de la face Entrée ; clé `INPUT_SOURCE`),
        en tête : le composer fait écouter le cover à côté du rendu (2026-10-26, Fabien :
        « comparer les audios et les partitions »). Le transcriber, dont le champ lu EST
        l'entrée, n'en gagne rien. Dérivées des déclarations, comme les faces de l'aperçu : aucune
        app ne les nomme. [] quand il n'y a rien à choisir : une seule version, ET c'est le champ
        lu, que la page joue déjà. ⚠ Le champ lu VIDE (2026-11-12, #1516, relevé par Fabien : un
        cover sans rendu ne laissait écouter que le MIDI) : depuis que le rendu est facultatif
        (`generate_audio`, 2026-11-07), l'Entrée peut être la SEULE version — elle n'a rien de
        superflu, c'est la seule chose à écouter.

        Une card PARTIE que rien ne coupe (une piste séparée) propose aussi l'entrée de sa CARD
        D'ORIGINE (clé `ORIGIN_SOURCE`, 2026-12-24, Fabien : « permettre le switch de source de
        lecture pour comparaison comme depuis la card source ») : elle en tient le temps
        (`derived_cards.time_origin`), ce que la version DIT (`axis_of` : la version dont elle
        partage l'axe — ce qui est calé sur l'une l'est sur l'autre). Seulement pour un compte qui
        VOIT cette origine (`viewer`, `scoping.can_view`) : une piste partagée seule ne livre pas
        son morceau.

        Une sortie de process n'est une version que si son FICHIER est du type lu (2026-12-24) :
        l'index des pistes d'une séparation (un JSON, déclaré du type de ses pistes) était proposé
        à l'écoute du transport."""
        field_name = self.reads.get(role)
        if not field_name or role in self.documents or role in self.texts:
            return []
        kinds = {kind for slot in self.slots if (slot.options or {}).get('role') == role
                 for kind in BRICKS[slot.brick].consumes}
        try:
            from wama.common.services.process_pipeline import pipeline_of
            pipeline = pipeline_of(item)
        except Exception:
            pipeline = None
        if pipeline is None or not kinds:
            return []
        own = getattr(getattr(item, field_name, None), 'name', '') or ''
        producer = next((spec for spec in pipeline.specs if field_name in spec.outputs), None)
        found = ([{'key': '', 'label': (producer.label or producer.key) if producer else 'Original',
                   'name': own}] if own else [])
        seen = {own}
        from wama.common.app_registry import category_of_path
        for spec in pipeline.ordered():
            if pipeline.output_type(spec) not in kinds:
                continue
            name = pipeline.output_of(item, spec.key)
            if name and name not in seen and category_of_path(name) in kinds:
                seen.add(name)
                found.append({'key': spec.key, 'label': spec.label or spec.key, 'name': name})
        from wama.common.utils.preview_utils import INPUT_FACE, work_input_name
        entry = work_input_name(self.app, item)
        if entry and entry not in seen and category_of_path(entry) in kinds:
            seen.add(entry)
            found.insert(0, {'key': INPUT_SOURCE, 'label': INPUT_FACE, 'name': entry})
        whole = self._origin_entry(item, viewer)
        if whole and whole not in seen and category_of_path(whole) in kinds:
            # Elle partage l'axe de l'ENTRÉE de la card : la version « Entrée », ou le champ lu quand
            # c'est lui l'entrée (clé vide).
            held = INPUT_SOURCE if any(v['key'] == INPUT_SOURCE for v in found) else ''
            found.append({'key': ORIGIN_SOURCE, 'label': ORIGIN_FACE, 'name': whole,
                          'axis_of': held})
        return found if len(found) > 1 or not own else []

    def _origin_entry(self, item, viewer) -> str:
        """L'entrée de la card d'origine dont `item` tient le temps (`derived_cards.time_origin`),
        pour un compte qui la voit ; '' sinon. Ne lève jamais : une version de plus à écouter."""
        if viewer is None:
            return ''
        try:
            from wama.common.utils.derived_cards import time_origin
            from wama.common.utils.preview_utils import work_input_name
            from wama.common.utils.scoping import can_view
            origin = time_origin(item)
            if origin is None or not can_view(origin, viewer):
                return ''
            return work_input_name(self.app, origin)
        except Exception:
            return ''

    def bricks(self) -> list:
        return [BRICKS[slot.brick] for slot in self.slots]

    @property
    def proposes(self) -> bool:
        """La page montre-t-elle les propositions faites sur son texte (`text_proposals`) ?"""
        return any(slot.brick == PROPOSALS_BRICK for slot in self.slots)

    @property
    def lists_segments(self) -> bool:
        """La page liste-t-elle des segments à corriger (`segment_list`) ?"""
        return any(slot.brick == SEGMENTS_BRICK for slot in self.slots)

    @property
    def compares(self) -> bool:
        """La page porte-t-elle une seconde liste, en lecture, à côté de celle qu'on corrige
        (`COMPARES_OPTION`) ?"""
        return any((slot.options or {}).get(COMPARES_OPTION) for slot in self.slots)

    def for_comparison(self, on: bool) -> 'Surface':
        """La page pour une card qui a, ou non, de quoi comparer (`result_evaluation.compared_sources`,
        2026-12-29) : sans autre version ni référence, la seconde liste ne se monte pas, et la brique posée à
        sa gauche sur le même rang reprend sa largeur."""
        if on or not self.compares:
            return self
        first, second = self._facing()
        return replace(self, slots=tuple(replace(s, w=s.w + second.w) if s is first else s
                                         for s in self.slots if s is not second))

    def _facing(self) -> tuple:
        """`(la liste qu'on corrige, celle qui la compare)` : la seconde et la brique à sa gauche, même rang."""
        second = next(s for s in self.slots if (s.options or {}).get(COMPARES_OPTION))
        first = next((s for s in self.slots if s.brick == second.brick and s is not second
                      and (s.zone, s.y, s.h) == (second.zone, second.y, second.h)), None)
        return first, second

    def layout_for_comparison(self, layout: dict, on: bool) -> dict:
        """Une disposition GARDÉE, pour une card qui a ou non de quoi comparer. Elle a pu l'être sur l'autre
        sorte de card, ou avant que la seconde liste existe (la validée pour tous donne toute la largeur à la
        première) : les deux listes se partagent alors la largeur de la première, et la lui rendent. Une seconde
        liste retirée, empilée ou mise à un bord reste où le compte l'a mise."""
        import json
        first, second = self._facing() if self.compares else (None, None)
        places = layout.get('slots') or {}
        elsewhere = json.dumps([layout.get(k) for k in ('removed', 'nests', 'tabs', 'docked')])
        if first is None or first.id not in places or f'"{second.id}"' in elsewhere:
            return layout
        left, right = dict(places[first.id]), places.get(second.id)
        end, moved = left['x'] + left['w'], {}
        same_row = right is not None and (right.get('zone'), right['y']) == (left.get('zone'), left['y'])
        if on and right is None:
            half = left['w'] // 2
            moved[second.id] = {**left, 'x': left['x'] + half, 'w': left['w'] - half}
            left['w'] = half
        elif on and same_row and left['x'] < right['x'] < end:
            left['w'] = right['x'] - left['x']
        elif not on and same_row and right['x'] == end:
            left['w'] += right['w']
        return {**layout, 'slots': {**places, first.id: left, **moved}}

    # ── La PALETTE des briques (2026-12-05, `WAMA_VOLETS §3-ter`, marche ③) ──────────────────
    def media_roles(self) -> dict:
        """`{rôle: nature}` des MÉDIAS que la page lit (`reads`, sans les rôles servis en texte ou en
        document) : la nature du contenu témoin déclaré pour leur champ (`witness` — une extension,
        rangée par `app_registry.media_extensions`), sinon celle que consomme la brique déclarée
        sur ce rôle quand elle n'en a qu'une. Une nature qu'on ne sait pas lire n'est pas devinée :
        le rôle n'y est pas."""
        from wama.common.app_registry import MEDIA_CATEGORIES, media_extensions
        by_extension = {ext: nature for nature, exts in media_extensions().items() for ext in exts}
        found = {}
        for role, field_name in self.reads.items():
            if role in self.texts or role in self.documents:
                continue
            sample = (self.witness or {}).get(field_name)
            nature = (by_extension.get(sample[1:].lower())
                      if isinstance(sample, str) and sample.startswith('.') else None)
            if nature is None:
                kinds = {kind for slot in self.slots if (slot.options or {}).get('role') == role
                         for kind in BRICKS[slot.brick].consumes if kind in MEDIA_CATEGORIES}
                nature = next(iter(kinds)) if len(kinds) == 1 else None
            if nature:
                found[role] = nature
        return found

    def fit(self, key: str, beside=(), keys=None) -> tuple:
        """La brique `key` peut-elle se poser sur cette page, qui ne la déclare pas ? `(options, '')`
        — les options de son emplacement, tirées de ce que la page DÉCLARE, jamais de la page
        ouverte — ou `(None, raison)`, dite telle quelle par la palette et par l'assistant.
        `beside` : les emplacements déjà ajoutés par le compte, dont les touches comptent aussi ;
        `keys` : les touches que le compte a réglées (`user_keys.user_keymap`), lues comme la page
        les résoudra pour lui — sans elles, celles des déclarations."""
        brick = BRICKS.get(key)
        if brick is None:
            return None, "Brique inconnue."
        if brick.is_page:
            return None, "Se pose sur la page d'une app, pas sur une page d'édition."
        if any(slot.brick == key for slot in self.slots):
            return None, "Déjà sur cette page."
        options = {}
        if brick.fits_reads:
            role = next((r for r, nature in self.media_roles().items() if nature in brick.fits_reads), '')
            if not role:
                return None, "Il lui faut un média que cette page ne lit pas : {}.".format(
                    ', '.join(brick.fits_reads))
            options = {'role': role}
        elif brick.fits_axis:
            if not self.timed():
                return None, "Il lui faut une page qui a une ligne de temps."
        elif brick.fits_edits:
            if self.read_only:
                return None, "Cette page montre sans rien modifier."
            if brick.fits_kept and not self.keeps_revisions():
                return None, "Cette page ne garde pas les versions de ce qu'elle modifie."
        else:
            return None, "Ne s'ajoute pas seule : il lui faut des réglages que cette page ne donne pas."
        placed = [*self.slots, *beside, BrickSlot(f'{ADDED_PREFIX}{key}', key, 0, 0, 1, 4, options)]
        clash = next((c for c in key_conflicts(placed, keys) if key in c[1:]), None)
        if clash:
            return None, f"Prend une touche déjà prise sur cette page ({key_label(clash[0])})."
        return options, ''

    def timed(self) -> bool:
        """La page a-t-elle une LIGNE DE TEMPS : un axe partagé, que charge une de ses briques
        (`AXIS_SCRIPT` dans ce qu'elle demande — `ctx.axis()` n'en crée un que pour elles) ? Lue par
        `fit` pour une brique qui n'a besoin que de lui (`fits_axis`)."""
        return any(AXIS_SCRIPT in BRICKS[slot.brick].requires for slot in self.slots if slot.brick in BRICKS)

    def keeps_revisions(self) -> bool:
        """La page garde-t-elle les versions de ce qu'elle édite ? Un fichier texte ne se garde que
        si l'app garde ses sorties (`revisions.keeps_outputs`) ; un champ de donnée, toujours (sa
        valeur vit dans la révision). Lue par la liste des versions et par `fit`."""
        if self.read_only:
            return False
        from wama.common.services.revisions import keeps_outputs
        return not self.text_value or keeps_outputs(self.app)

    def added_slots(self, added) -> tuple:
        """Les emplacements des briques qu'un compte a AJOUTÉES (`added`, des clés validées par
        `_clean_added`), l'une sous l'autre, sous la disposition déclarée."""
        row = max([s.y + s.h for s in self.slots if s.zone == 'grid'], default=0)
        out = []
        for key in added or ():
            options, reason = self.fit(key, beside=out)
            if reason:
                continue
            w, h = BRICKS[key].size
            out.append(BrickSlot(f'{ADDED_PREFIX}{key}', key, 0, row, w, h, options, added=True))
            row += h
        return tuple(out)

    def with_added(self, added) -> 'Surface':
        """La page telle que CE compte la compose : ses emplacements déclarés, puis ceux qu'il a
        ajoutés — scripts, feuilles de style, touches et raccourcis suivent, lus comme les autres."""
        extra = self.added_slots(added)
        return replace(self, slots=tuple(self.slots) + extra) if extra else self

    def for_versions(self, versions_on: bool) -> 'Surface':
        """La page pour une card dont les versions sont activées ou non (`revisions.versions_on`,
        2026-12-13) : désactivées, les briques qui servent les versions (`UIBrick.fits_kept`) ne se
        montent pas — les versions restent, on cesse seulement de les montrer."""
        if versions_on:
            return self
        kept = tuple(s for s in self.slots if not (s.brick in BRICKS and BRICKS[s.brick].fits_kept))
        return replace(self, slots=kept) if len(kept) != len(self.slots) else self

    def keymap(self) -> dict:
        """Le PRÉRÉGLAGE de touches de la page : `{brique: {action: [touches]}}`, lu des
        emplacements qui le déclarent (`KEYS_OPTION`). Le noyau de la surface le donne au clavier
        commun (`WamaKeys.remap`) avant de monter les briques."""
        found = {}
        for slot in self.slots:
            for name, keys in ((slot.options or {}).get(KEYS_OPTION) or {}).items():
                found.setdefault(slot.brick, {})[name] = list(keys)
        return found

    def keymap_for(self, account_keys=None) -> dict:
        """Le préréglage de la page, le réglage d'un COMPTE par-dessus (`{brique: {action:
        [touches]}}`, `utils/user_keys.user_keymap`) — pour les briques de cette page."""
        own = self.keymap()
        bricks = dict.fromkeys(slot.brick for slot in self.slots)
        merged = {b: merge_overrides(own.get(b), (account_keys or {}).get(b)) for b in bricks}
        return {b: table for b, table in merged.items() if table}

    def keymap_problems(self) -> list:
        """Ce qui rend le préréglage inapplicable — [] s'il est juste : une action que la brique
        ne nomme pas, une touche donnée à deux actions, deux emplacements d'une même brique qui
        se contredisent (le clavier commun surcharge par BRIQUE)."""
        problems, said = [], {}
        for slot in self.slots:
            declared = (slot.options or {}).get(KEYS_OPTION)
            if declared is None:
                continue
            problems.extend(f"surface {self.id} : « {slot.id} » — {problem}"
                            for problem in override_problems(slot.brick, declared))
            for name, keys in (declared.items() if isinstance(declared, dict) else ()):
                if isinstance(keys, (list, tuple)) and \
                        said.setdefault((slot.brick, name), list(keys)) != list(keys):
                    problems.append(f"surface {self.id} : deux emplacements de {slot.brick} "
                                    f"donnent des touches différentes à « {name} »")
        return problems

    def shortcuts_of(self, brick: str, account_keys=None) -> tuple:
        """Les raccourcis d'une brique TELS QUE CETTE PAGE les résout : son préréglage appliqué,
        puis le réglage du compte (`account_keys`, `{brique: {action: [touches]}}`) — et ceux
        qu'elle hérite des briques qu'elle contient (`keys_of`), réglés par le compte eux aussi.
        Seuls ceux qui EXISTENT ici (`offered`) : un raccourci lié à une option qu'aucun de ses
        emplacements ne donne n'est pas dit (revérification du 2026-12-17 : l'aide de cinq surfaces
        annonçait « Entrée : aller au temps tapé » pour un transport sans champ `goto`)."""
        options = {}
        for slot in self.slots:
            if slot.brick == brick:
                options.update({k: v for k, v in (slot.options or {}).items() if v})
        return offered(keys_of(brick, {**(account_keys or {}), **self.keymap_for(account_keys)}), options)

    def scripts(self) -> list:
        """Les scripts à charger, dépendances d'abord, sans doublon, dans l'ordre des briques."""
        return list(dict.fromkeys(path for b in self.bricks() for path in b.scripts()))

    def styles(self) -> list:
        """Les feuilles de style que demandent ses briques, sans doublon."""
        return list(dict.fromkeys(path for b in self.bricks() for path in b.styles()))

    def to_dict(self, account_keys=None) -> dict:
        """`account_keys` : le réglage de touches du compte qui ouvre la page (au-dessus du
        préréglage de la page) — sans lui, la page telle qu'elle se déclare."""
        priorities = key_priorities(self.slots, account_keys)
        return {'id': self.id, 'app': self.app, 'key': self.key, 'label': self.label,
                'slots': [s.to_dict() for s in self.slots], 'edits': self.edits,
                'read_only': self.read_only,
                'also_edits': list(self.also_edits),
                'reruns': self.reruns, 'columns': GRID_COLUMNS, 'row_height': ROW_HEIGHT,
                # Les bornes que `clean_layout` applique, lues par le noyau plutôt que recopiées.
                'max_rows': MAX_LAYOUT_ROWS, 'dock_edges': list(DOCK_EDGES),
                'finish': self.finish,
                'settings': list(self.page_settings()),
                'sources_setting': self.sources_setting,
                # Le préréglage de touches de la page, et les raccourcis qu'il RÉSOUT : l'aide et
                # les infobulles disent les touches de cette page, pas les défauts.
                'keys': self.keymap_for(account_keys),
                # … chacun avec sa priorité voulue (2026-12-08, `key_priorities`).
                'bricks': {b.key: {**b.to_dict(),
                                   'shortcuts': shortcut_rows(b.key, self.shortcuts_of(b.key, account_keys),
                                                              priorities)}
                           for b in self.bricks()}}


def page_slots(declared) -> tuple:
    """Tous les emplacements que porte la page de `declared` : les siens, et sur une page d'ÉDITION ceux du
    volet gauche (2026-12-24, `WAMA_VOLETS §3-ter`, marche 5) — l'explorateur y est, comme sur toute page ;
    une surface ne le déclare pas, elle ne dit que ses briques. La lecture commune de tout ce qui DISPOSE."""
    own = tuple(declared.slots)
    return own + left_slots() if isinstance(declared, Surface) else own


def clean_layout(surface: Surface, payload) -> dict:
    """La DISPOSITION d'un utilisateur pour une surface, validée (2026-10-21, demande de Fabien :
    chacun dispose ses panneaux puis FIGE sa disposition) : `{'slots': {id: {x, y, w, h, zone}}
    | None, 'frozen': bool, 'docked': {bord: [[id, …]]}, 'nests': {tête: composition},
    'tabs': {tête: {ids, active}}, 'removed': [id, …], 'added': [brique, …], 'collapsed': {id: bool},
    'opacity': {id: 0 à 100}, 'sections': {id: [clé, …]},
    'side_panels': {volet: {width, height, edge, inner, front}}}` (`side_panels` le 2026-12-23, `_clean_side_panels`)
    (`collapsed` le 2026-12-23, `_clean_collapsed` ; `opacity` et `sections` le 2026-12-31, `_clean_opacity`, `_clean_sections` ; `docked` le
    2026-10-26, `_clean_docked` ; `removed` le 2026-12-01, `_clean_removed` ; `added` le 2026-12-05,
    `_clean_added` ; `tabs` le 2026-12-21, `_clean_tabs` ; `nests` le même soir, `_clean_nests`, à la
    place des piles `stacks` du 2026-10-26, relues dans la même forme).
    `slots` à None = la disposition DÉCLARÉE, qui suit donc la surface si elle change. `columns`
    (2026-12-20) : l'unité des places de la grille, `GRID_COLUMNS` à la sortie ; absente à l'entrée,
    des douzièmes (`grid_factor`). Seuls les
    emplacements déclarés — et ceux des briques ajoutées — sont gardés (un emplacement retiré depuis
    est oublié) ; une place hors de sa zone lève `ValueError`. Une place sans `zone` est dans la
    grille — là où toute place était gardée avant la colonne du volet."""
    if not isinstance(payload, dict):
        raise ValueError('disposition illisible')
    added = _clean_added(payload.get('added'), payload.get('removed'), surface)
    slots_here = page_slots(surface)
    declared = {s.id for s in slots_here} | {f'{ADDED_PREFIX}{key}' for key in added}
    # Ce qu'une brique REFUSE (`brick_limits`, 2026-12-16) : non déplaçable, elle garde sa place
    # déclarée, n'entre dans aucune composition et ne s'épingle pas ; non retaillable, elle garde sa
    # taille ; non retirable, elle reste sur la page. Une disposition gardée d'avant la déclaration s'y
    # plie à la lecture, sans être refusée.
    brick_of = {s.id: getattr(s, 'brick', '') or getattr(s, 'kind', '') for s in slots_here}
    brick_of.update({f'{ADDED_PREFIX}{key}': key for key in added})
    movable = {i for i in declared if 'movable' not in brick_limits(brick_of.get(i))}
    removable = {i for i in declared if 'removable' not in brick_limits(brick_of.get(i))}
    resizable = {i for i in declared if 'resizable' not in brick_limits(brick_of.get(i))}
    dockable = {i for i in movable if brick_limits(brick_of.get(i)).get('dockable') is not False}
    slot_of = {s.id: s for s in slots_here}
    # Les PANNEAUX d'abord : quand leur tête n'est plus de la page (une brique ajoutée puis retirée),
    # `renamed` dit la brique qui la remplace, et la place, le groupe et l'épinglage du panneau la
    # suivent (2026-12-22 — ils se perdaient au rechargement).
    renamed: dict = {}
    lone_groups: dict = {}
    nests = _clean_nests(payload.get('nests'), payload.get('stacks'), movable,
                         row_factor(payload.get('row_height')), renamed, lone_groups)
    tabs = _clean_tabs(payload.get('tabs'), movable, {i for node in nests.values() for i in nest_ids(node)[1:]},
                       renamed, lone_groups)
    # Chaque PANNEAU à plusieurs briques, sous sa tête : un groupe d'onglets avec les briques des
    # compositions qu'il porte (2026-12-22), une composition qui n'est pas un onglet.
    bricks_in = {head: nest_ids(node) for head, node in nests.items()}
    tabbed = {i for group in tabs.values() for i in group['ids']}
    groups = {**{head: ids for head, ids in bricks_in.items() if head not in tabbed},
              **{head: [i for tab in group['ids'] for i in bricks_in.get(tab, [tab])]
                 for head, group in tabs.items()}}
    members = {i for ids in groups.values() for i in ids[1:]}
    # Les bords AVANT les places : un volet en onglet de l'autre a le bord — donc les colonnes — de l'autre.
    docked = _clean_docked(payload.get('docked'), dockable, members, renamed)
    side_panels = _clean_side_panels(payload.get('side_panels'), declared, docked)
    raw = payload.get('slots')
    slots = None
    if raw is not None:
        if not isinstance(raw, dict):
            raise ValueError('disposition illisible')
        raw = {**{k: v for k, v in raw.items() if k not in renamed},
               **{renamed[k]: v for k, v in raw.items() if k in renamed}}
        slots = {}
        # L'UNITÉ des places (2026-12-20, la grille passe de 12 à 48 colonnes) : celle que la
        # disposition dit, des douzièmes sinon — une disposition gardée avant, ou envoyée par une page
        # ouverte avant, se lit à la même place (`grid_factor`).
        factor = grid_factor(payload.get('columns'))
        # Et l'unité de ses RANGÉES (2026-12-21, 46 → 11,5 px) : celle que la disposition dit, des
        # rangées de 46 px sinon (`row_factor`) — dans les deux zones.
        rows = row_factor(payload.get('row_height'))
        columns_of = {'grid': GRID_COLUMNS, **{zone: panel_columns(side_panels, zone, docked) for zone in SIDE_ZONES}}
        for slot_id, place in raw.items():
            if slot_id not in movable and slot_id not in resizable:
                continue
            try:
                x, y, w, h = (int(place[k]) for k in ('x', 'y', 'w', 'h'))
                zone = place.get('zone') or 'grid'
            except (KeyError, TypeError, ValueError, AttributeError):
                raise ValueError(f'place illisible : {slot_id}')
            if zone not in ZONES:
                raise ValueError(f'zone inconnue : {slot_id}')
            columns = columns_of[zone]
            if columns == GRID_COLUMNS:            # en douzièmes si la disposition ne dit pas son unité
                x, w = x * factor, w * factor
            y, h = y * rows, h * rows
            own = slot_of.get(slot_id)
            if own is not None and slot_id not in movable:             # sa place, à la taille réglée
                x, y, zone, columns = own.x, own.y, own.zone, columns_of[own.zone]
                w = min(w, columns - x)
            elif own is not None and slot_id not in resizable:         # sa taille, là où elle est mise
                h = own.h
                w = own.w if own.zone == zone else w
            if x < 0 or w < 1 or x + w > columns or y < 0 or h < 1 or y + h > MAX_LAYOUT_ROWS:
                raise ValueError(f'place hors de sa zone : {slot_id}')
            slots[slot_id] = {'x': x, 'y': y, 'w': w, 'h': h, 'zone': zone}
            # Une hauteur réglée À LA MAIN (2026-11-18 dans le volet, 2026-12-19 au centre) : la
            # brique ne suit plus son contenu (`wama-brick-layout.js`, `sizedByHand`).
            if place.get('sized') is True and slot_id in resizable:
                slots[slot_id]['sized'] = True
            # Un panneau REPLIÉ occupe la hauteur de son titre ; celle qu'il a DÉPLIÉ se garde à part
            # (2026-12-23) : la page se remonte à l'identique, et il la retrouve.
            if place.get('open') is not None:
                try:
                    opened = int(place['open']) * rows
                except (TypeError, ValueError):
                    raise ValueError(f'place illisible : {slot_id}')
                if not 1 <= opened <= MAX_LAYOUT_ROWS:
                    raise ValueError(f'place hors de sa zone : {slot_id}')
                slots[slot_id]['open'] = opened
        slots = slots or None
    removed = _clean_removed(payload.get('removed'), removable)
    # Un panneau dont TOUTES les briques sont retirées n'a plus rien à épingler (la règle du noyau,
    # `wama-brick-layout.js` `undockEmpty`) ; la tête d'une brique composée — ou d'un groupe
    # d'onglets — garde l'épinglage du panneau tant que le groupe montre une autre brique.
    # Un onglet que la page DÉCLARE dans un volet (`dock`) y garde sa place, même retiré : il y revient.
    lone = (set(removed) - set(groups)) | {
        head for head, ids in groups.items() if all(i in removed for i in ids)}
    homes = {s.id: s.dock for s in slots_here if getattr(s, 'dock', '')}
    docked = {edge: kept for edge, kept in (
        (edge, [r for r in ([i for i in row if i not in lone or homes.get(i) == edge] for row in rows) if r])
        for edge, rows in docked.items()) if kept}
    # Une forme unique : les onglets d'un volet tels que la page les déclare ne se disent pas.
    for panel in set(homes.values()):
        own = [i for i, dock in homes.items() if dock == panel]
        if [i for row in docked.get(panel, ()) for i in row] == own and not set(own) & (set(groups) | members):
            del docked[panel]
            slots = {i: place for i, place in (slots or {}).items() if i not in own} or None
    # Ce que la page range d'elle-même en brique composée (`volet.side_nests`, 2026-12-28) vaut tant que la
    # disposition n'en a rien rangé : celle d'avant la reçoit (`_before_nest`), celle qui les range la garde.
    from wama.common.utils.volet import declared_nests
    composed = {*(i for node in nests.values() for i in nest_ids(node)), *(i for group in tabs.values() for i in group['ids']),
                *(i for rows in docked.values() for r in rows for i in r)}
    for head, node in declared_nests(surface).items():
        _name_nest(nests, node)
        if composed & set(nest_ids(node)):
            continue
        given = _before_nest(slots or {}, node, slot_of[head].zone)
        if given is not None:
            slots, nests[head] = given[0] or None, given[1]
    return {'slots': slots, 'columns': GRID_COLUMNS, 'row_height': ROW_HEIGHT,
            'frozen': payload.get('frozen') is True,
            'docked': docked, 'nests': nests, 'tabs': tabs, 'removed': removed, 'added': added,
            'side_panels': side_panels,
            'collapsed': _clean_collapsed(payload.get('collapsed'), {
                **{s.id: getattr(s, 'collapsed', None) is True for s in slots_here},
                **{f'{ADDED_PREFIX}{key}': False for key in added}}),
            'opacity': _clean_opacity(payload.get('opacity'), {
                i: brick_opacity_default(brick_of.get(i)).get('opacity') for i in declared}),
            'sections': _clean_sections(payload.get('sections'), {i for i in declared if brick_sections(brick_of.get(i))})}


def _before_nest(slots: dict, node: dict, zone: str):
    """La composition `node` que la page déclare, donnée à des places gardées AVANT qu'elle n'existe : `(places,
    composition)`, None quand le compte a rangé ses briques. Une disposition gardée nomme TOUTES les briques de la page
    au premier geste, même celles qu'il n'a pas touchées : qu'une seule de la composition y manque dit qu'elle est
    d'avant (2026-12-29 — « Mes fichiers » ne se montrait pas sur une page disposée la veille). Celles qui y sont doivent
    être dans leur volet (`zone`), à la suite et dans leur ordre ; sinon le compte les a déplacées, et rien ne bouge. La
    composition prend la place de la première, et une hauteur réglée à la main reste à sa brique (`h`)."""
    ids = nest_ids(node)
    said = [i for i in ids if i in slots]
    if not said:
        return slots, node
    column = sorted((i for i, place in slots.items() if place['zone'] == zone), key=lambda i: slots[i]['y'])
    if len(said) == len(ids) or not set(said) <= set(column):
        return None
    first = column.index(said[0])
    if column[first:first + len(said)] != said or any('brick' not in part for part in node['rows']):
        return None
    rows = [{**part, 'h': slots[part['brick']].get('open') or slots[part['brick']]['h']}
            if slots.get(part['brick'], {}).get('sized') else part for part in node['rows']]
    place = {k: slots[said[0]][k] for k in ('x', 'y', 'w', 'zone')}
    return ({**{i: kept for i, kept in slots.items() if i not in said},
             ids[0]: {**place, 'h': min(MAX_LAYOUT_ROWS, sum(slots[i]['h'] for i in said))}}, {**node, 'rows': rows})


def _name_nest(nests: dict, node: dict) -> None:
    """Une composition de `nests` faite des briques de la brique mère `node`, toutes et elles seules, EST cette mère :
    elle en prend le nom, donc le titre (2026-12-29, Fabien l'avait refaite à la main : quatre briques l'une sous
    l'autre, sans rien au-dessus). L'ordre et les tailles restent les siens, un titre choisi aussi. La règle de
    `wama-layout.js`, `nestNamed`."""
    name, ids = node.get('name'), set(nest_ids(node))

    def walk(part):
        if 'brick' in part or part.get('name') == name:
            return part
        if set(nest_ids(part)) == ids and 'rows' in part and not nest_titled(part):
            return {**part, 'name': name}
        inner = _nest_dir(part)
        return {**part, inner: [walk(child) for child in part[inner]]}

    if name:
        nests.update({head: walk(tree) for head, tree in nests.items()})


def declared_layout() -> dict:
    """La disposition d'un compte qui n'a rien disposé : la DÉCLARÉE, FIGÉE (décision de Fabien du
    2026-10-21) — la forme que rend `clean_layout`, plus `stored` faux. UNE écriture pour le volet
    d'une page (`volet.layout_of`) et une surface (`surface_views._layout_of`)."""
    return {'slots': None, 'columns': GRID_COLUMNS, 'row_height': ROW_HEIGHT, 'frozen': True,
            'docked': {}, 'nests': {}, 'tabs': {}, 'removed': [], 'added': [], 'collapsed': {},
            'opacity': {}, 'sections': {}, 'side_panels': {}, 'stored': False}


def _clean_added(raw, removed, surface) -> list:
    """Les briques que le compte a AJOUTÉES à la page (2026-12-05, `WAMA_VOLETS §3-ter` marche ③ :
    « il faut qu'il puisse en supprimer et en rajouter ») : des CLÉS du registre, dans l'ordre du
    geste, une fois chacune, seulement celles que la page peut porter (`Surface.fit`). Rien d'autre
    ne vient du navigateur : l'emplacement et ses options se relisent de la déclaration à chaque
    ouverture. Une brique ajoutée puis RETIRÉE ne l'est plus ; une brique que la page déclare
    depuis, ou ne peut plus porter, est oubliée. Une page d'app n'en reçoit pas : ses briques se
    montent par son gabarit."""
    if not raw:
        return []
    if not isinstance(raw, list):
        raise ValueError('ajouts illisibles')
    fit = getattr(surface, 'fit', None)
    if fit is None:
        return []
    # Une brique qui ne se retire pas (`brick_limits`) reste, même retirée (revérification du
    # 2026-12-16 : la règle de `clean_layout` valait pour les déclarées, pas pour les ajoutées).
    gone = removed if isinstance(removed, list) else []
    return list(dict.fromkeys(key for key in raw if isinstance(key, str) and not fit(key)[1]
                              and (f'{ADDED_PREFIX}{key}' not in gone
                                   or 'removable' in brick_limits(key))))


def _clean_removed(raw, declared: set) -> list:
    """Les briques que le compte a RETIRÉES de la page (2026-12-01, `WAMA_VOLETS §3-ter` marche ①,
    demande de Fabien : « il faut aussi prévoir qu'il puisse en supprimer et en rajouter ») : des
    emplacements déclarés, dans l'ordre du geste, sans doublon. Un retrait est une préférence
    d'AFFICHAGE, comme la disposition : la brique reste montée (garée hors des zones), « Par
    défaut » la ramène, et un emplacement que la page ne déclare plus est oublié."""
    if not raw:
        return []
    if not isinstance(raw, list):
        raise ValueError('retraits illisibles')
    return list(dict.fromkeys(slot_id for slot_id in raw
                              if isinstance(slot_id, str) and slot_id in declared))


def _clean_collapsed(raw, declared: dict) -> dict:
    """Les briques que le compte a REPLIÉES à leur titre, ou dépliées (2026-12-23, `WAMA_VOLETS
    §3-ter`, premier usage visé : les parts d'une card) : `{emplacement: replié ?}`, seulement là où il
    s'écarte de ce que la page déclare (`declared`, `{emplacement: replié au départ ?}`) — une forme
    unique, et une déclaration qui change atteint le compte qui n'a rien dit. Une préférence de LECTURE,
    comme l'épinglage ; un emplacement que la page ne porte plus est oublié."""
    if not raw:
        return {}
    if not isinstance(raw, dict) or not all(isinstance(on, bool) for on in raw.values()):
        raise ValueError('replis illisibles')
    return {i: on for i, on in raw.items() if i in declared and on != declared[i]}


def _clean_opacity(raw, declared: dict) -> dict:
    """L'OPACITÉ que le compte a donnée à des briques de CETTE page (2026-12-31, décision de Fabien : « permettre une
    surcharge par brique UI dans son agencement […] qui s'applique à toutes les sous-briques ») : `{emplacement: 0 à
    100}`, seulement là où elle s'écarte de ce que la brique déclare (`declared`, None : elle suit le réglage du compte).
    Régler une brique MÈRE règle ses filles, chacune sur sa ligne : une fille qui en sort garde ce qu'on lui a donné. Un
    emplacement que la page ne porte plus est oublié."""
    if not raw:
        return {}
    if not isinstance(raw, dict) or not all(type(said) is int and 0 <= said <= 100 for said in raw.values()):
        raise ValueError('opacités illisibles')
    return {i: said for i, said in raw.items() if i in declared and said != declared[i]}


#: La clé d'une section (`data-wama-section`) : un groupe de réglages, une étape, une part de fiche. Et combien une
#: brique en garde : un compte n'écrit pas une liste sans fin.
_SECTION_KEY = re.compile(r'[\w.:-]{1,80}')
MAX_SECTIONS = 80


def _clean_sections(raw, declared: set) -> dict:
    """L'ORDRE que le compte a donné aux SECTIONS de briques de cette page (2026-12-31) : `{emplacement: [clé, …]}`, pour
    les seules briques qui en ont (`declared`, `brick_sections`). Une clé que la page ne montre pas en ce moment est
    gardée : les sections d'une fiche ou d'un domaine viennent avec l'élément choisi. Celle que la liste ne nomme pas
    reste à sa place (`WamaLayout.sectionOrder`)."""
    if not raw:
        return {}
    if not isinstance(raw, dict) or not all(
            isinstance(keys, list) and all(isinstance(k, str) and _SECTION_KEY.fullmatch(k) for k in keys)
            for keys in raw.values()):
        raise ValueError('sections illisibles')
    return {i: list(dict.fromkeys(keys))[:MAX_SECTIONS] for i, keys in raw.items() if i in declared and keys}


def _clean_side_panels(raw, declared=(), docked=None) -> dict:
    """Les VOLETS réglés par le compte (2026-12-23, `WAMA_VOLETS §3-ter`, marche 4.3 ; Fabien : « les
    volets étant étroits par défaut, mais ajustables à volonté ») : `{volet: {'width', 'height', 'edge', 'inner'}}`,
    les seuls `SIDE_PANELS` — la largeur qu'il a à gauche ou à droite, la hauteur qu'il a en haut ou en bas
    (entières, en px, dans `SIDE_PANEL_WIDTHS` et `SIDE_PANEL_HEIGHTS`), et le bord où il est épinglé
    (2026-12-24). Absent : ce que la page en dit, son bord à lui compris. Au MÊME bord (2026-12-25, GO de
    Fabien ; ils y échangeaient leurs places), ils se rangent côte à côte : `inner`, celui qui est du côté
    du centre. En ONGLET de l'autre (`docked`, `_clean_docked`), un volet n'a pas de bord à lui. `front`
    (même jour) : le panneau posé en onglet du volet qu'il montre, un des emplacements `declared` ou
    l'autre volet ; absent, le volet lui-même. Un état de LECTURE, comme l'onglet ouvert d'un groupe."""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise ValueError('volets illisibles')
    out = {}
    for panel, said in raw.items():
        if panel not in SIDE_PANELS:
            continue
        kept = {}
        for field, (low, high) in (('width', SIDE_PANEL_WIDTHS), ('height', SIDE_PANEL_HEIGHTS)):
            if isinstance(said, dict) and field in said:
                if type(said[field]) is not int or not low <= said[field] <= high:
                    raise ValueError(f'volet illisible : {panel}')
                kept[field] = said[field]
        if isinstance(said, dict) and 'edge' in said:
            if said['edge'] not in DOCK_EDGES:
                raise ValueError(f'volet illisible : {panel}')
            kept['edge'] = said['edge']
        if isinstance(said, dict) and 'inner' in said:
            if said['inner'] is not True:
                raise ValueError(f'volet illisible : {panel}')
            kept['inner'] = True
        front = said.get('front') if isinstance(said, dict) else None
        if front is not None and (not isinstance(front, str) or not (
                side_panel_host(docked, front) == panel if front in SIDE_PANELS else front in declared)):
            front = None                              # un onglet que la page ne porte plus : le volet lui-même
            if not kept:
                continue
        if front is not None:
            kept['front'] = front
        if not kept:
            raise ValueError(f'volet illisible : {panel}')
        out[panel] = kept
    # Une forme unique : ni son bord à lui, ni celui d'un onglet ; `inner` au seul des deux qui l'est.
    inner = inner_side_panel(out, docked)
    for panel in SIDE_PANELS:
        kept = {k: v for k, v in out.pop(panel, {}).items() if k != 'inner'}
        if kept.get('edge') == SIDE_PANEL_EDGES[panel] or side_panel_host(docked, panel):
            kept.pop('edge', None)
        if panel == inner:
            kept['inner'] = True
        if kept:
            out[panel] = kept
    return out


def side_panel_host(docked: dict, panel: str) -> str:
    """Le volet dont le volet `panel` est un ONGLET (2026-12-25), '' s'il se tient seul — la jumelle de
    `WamaLayout.sideHost`."""
    return next((host for host in SIDE_PANELS if panel in SIDE_PANELS
                 and any(panel in row for row in (docked or {}).get(host, ()))), '')


def inner_side_panel(side_panels: dict, docked: dict = None) -> str:
    """Les deux volets au même bord : celui qui est du côté du centre ; '' quand ils n'y sont pas — la
    jumelle de `WamaLayout.innerSidePanel`."""
    if (any(side_panel_host(docked, panel) for panel in SIDE_PANELS)
            or len({side_panel_edge(side_panels, panel) for panel in SIDE_PANELS}) > 1):
        return ''
    return next((panel for panel in SIDE_PANELS if ((side_panels or {}).get(panel) or {}).get('inner')),
                next(iter(SIDE_PANELS)))


def side_panel_edge(side_panels: dict, panel: str, docked: dict = None) -> str:
    """Le bord où est épinglé le volet `panel` : celui que le compte a choisi, sinon le sien ; en onglet
    de l'autre (`docked`), le bord de l'autre."""
    panel = side_panel_host(docked, panel) or panel
    return ((side_panels or {}).get(panel) or {}).get('edge') or SIDE_PANEL_EDGES[panel]


def panel_columns(side_panels: dict, zone: str = 'panel', docked: dict = None) -> int:
    """Les colonnes de la zone `zone` d'un volet (celle du droit à défaut) : une, à gauche ou à droite ;
    celles de la GRILLE quand ce volet est une bande en haut ou en bas (2026-12-24) — ses sections s'y
    rangent côte à côte et s'y retaillent, aux mêmes gestes qu'au centre."""
    banded = side_panel_edge(side_panels, SIDE_ZONES[zone], docked) in ('top', 'bottom')
    return GRID_COLUMNS if banded else PANEL_COLUMNS


def _clean_docked(raw, declared: set, members: set, renamed: dict) -> dict:
    """Les panneaux ÉPINGLÉS (2026-10-26, demande de Fabien : « locker le transport en bas ou en
    haut de page pour qu'il ne défile pas »), un réglage de LECTURE comme la disposition :
    `{bord: [[id, …], …]}`, un des `DOCK_EDGES`. Depuis le 2026-10-27 (Fabien : un petit élément
    « se placerait à côté, collé au transport »), chaque bord porte des LIGNES ORDONNÉES — en haut
    et en bas, des panneaux côte à côte ; à gauche et à droite, des colonnes. Une liste, pas l'ordre
    des clés d'un objet : le stockage (jsonb) ne garde pas cet ordre-là.
    L'ancienne forme `{id: bord}` est relue (une ligne par panneau). Seuls les emplacements
    déclarés. Depuis le 2026-12-25 (Fabien : la palette « en onglet avec l'explorateur ») la clé peut
    aussi être un VOLET (`SIDE_PANELS`) : ses panneaux y sont des onglets, dans l'ordre, à côté du sien —
    l'AUTRE volet peut en être un, ses propres onglets le suivent alors dans la même ligne ; deux volets en
    onglet l'un de l'autre sont refusés.
    Une brique COMPOSÉE suit son groupe — c'est sa tête qui s'épingle, celle qui la
    remplace quand elle a quitté la page (`renamed`, `clean_layout`) ; un bord inconnu
    ou un panneau épinglé deux fois est refusé."""
    if not raw:
        return {}
    if not isinstance(raw, dict):
        raise ValueError('épinglage illisible')
    if all(isinstance(edge, str) for edge in raw.values()):
        legacy, raw = raw, {}
        for slot_id, edge in legacy.items():
            raw.setdefault(edge, []).append([slot_id])
    docked, seen = {}, set()
    for edge, rows in raw.items():
        if edge not in DOCK_EDGES and edge not in SIDE_PANELS:
            raise ValueError(f'bord inconnu : {edge}')
        if not isinstance(rows, list) or not all(isinstance(row, list) for row in rows):
            raise ValueError(f'épinglage illisible : {edge}')
        kept_rows = []
        for row in rows:
            kept = []
            for slot_id in row:
                if not isinstance(slot_id, str):
                    raise ValueError(f'épinglage illisible : {edge}')
                slot_id = renamed.get(slot_id, slot_id)
                is_tab = slot_id in SIDE_PANELS and edge in SIDE_PANELS and slot_id != edge
                if not is_tab and (slot_id not in declared or slot_id in members):
                    continue
                if slot_id in seen:
                    raise ValueError(f'panneau épinglé deux fois : {slot_id}')
                seen.add(slot_id)
                kept.append(slot_id)
            if kept:
                kept_rows.append(kept)
        if kept_rows:
            docked[edge] = kept_rows
    # Un volet en onglet de l'autre n'a pas de ligne à lui : ses onglets suivent le sien.
    for panel in SIDE_PANELS:
        host = side_panel_host(docked, panel)
        if host and side_panel_host(docked, host):
            raise ValueError('deux volets en onglet l’un de l’autre')
        if host and panel in docked:
            own = [i for row in docked.pop(panel) for i in row]
            docked[host] = [[i for tab in row for i in ([tab, *own] if tab == panel else [tab])]
                            for row in docked[host]]
    return docked


#: Comment une brique COMPOSÉE range ses parts : l'une SOUS l'autre, CÔTE À CÔTE, ou SUPERPOSÉES en
#: onglets, une seule visible (2026-12-23 : ce qu'on fait hors d'une composition se fait dedans) — les
#: mots du vocabulaire de l'interface d'agencement (`wama-layout.js`).
NEST_DIRECTIONS = ('rows', 'columns', 'tabs')
#: Le plus grand poids d'une part (une part RELATIVE de sa mère, pas une taille).
NEST_SIZE_MAX = 10_000
#: Garde contre un arbre envoyé sans fin (un texte JSON, pas une disposition) — pas une limite du
#: produit : une composition qui a un sens n'a jamais plus de niveaux que la page n'a de briques.
NEST_DEPTH_MAX = 64
#: Le plus petit poids gardé : un arrondi à quatre décimales ne rend jamais un zéro, que la
#: validation refuserait à l'enregistrement suivant (`_weight`, `round4` de `wama-layout.js`).
NEST_WEIGHT_MIN = 0.0001


def nest_ids(node: dict) -> list:
    """Les briques d'une composition, dans l'ordre de lecture."""
    if 'brick' in node:
        return [node['brick']]
    return [i for child in node[_nest_dir(node)] for i in nest_ids(child)]


def nest_titled(node: dict) -> bool:
    """La composition a-t-elle un titre à elle : le nom d'une brique mère (`name`), ou celui que le compte lui a
    donné (`title`) ?"""
    return bool(node.get('name') or node.get('title'))


def nest_groups(node: dict) -> list:
    """Les groupes TITRÉS d'une composition, `[(titre, [briques])]`, le plus extérieur d'abord."""
    if 'brick' in node:
        return []
    own = [(nest_label(node, str), nest_ids(node))] if nest_titled(node) else []
    return own + [found for child in node[_nest_dir(node)] for found in nest_groups(child)]


#: Le plus long nom qu'un compte donne à un groupe de briques imbriquées, en caractères.
NEST_TITLE_MAX = 40


def nest_title(raw) -> str:
    """Le nom qu'un compte donne à un groupe : une ligne, au plus `NEST_TITLE_MAX` caractères ('' : aucun). La règle
    de `wama-layout.js`, `cleanTitle`."""
    return ' '.join(str(raw or '').split())[:NEST_TITLE_MAX].rstrip()


def _nest_dir(node: dict) -> str:
    return next(d for d in NEST_DIRECTIONS if d in node)


def nest_shape(node: dict) -> dict:
    """La composition sans l'onglet OUVERT de ses groupes : un état de lecture, pas une disposition."""
    if 'brick' in node:
        return node
    return {**{k: v for k, v in node.items() if k != 'active'},
            _nest_dir(node): [nest_shape(child) for child in node[_nest_dir(node)]]}


def nest_label(node: dict, title) -> str:
    """Les briques d'une composition en une ligne, `title(id)` leur nom : « a + b », et « a | b » pour des
    onglets ; un groupe TITRÉ dit son titre."""
    if 'brick' in node:
        return title(node['brick'])
    if node.get('title') or node.get('name') in BRICKS:
        return node.get('title') or BRICKS[node['name']].name
    names = [nest_label(child, title) for child in node[_nest_dir(node)]]
    return '(' + ' | '.join(names) + ')' if 'tabs' in node else ' + '.join(names)


def _legacy_nests(raw, rows: int = 1) -> dict:
    """Une ancienne PILE (`stacks`, 2026-10-26 → 2026-12-21 : `{tête: [{id, h}, …]}`, des briques
    l'une sous l'autre, `h` leur poids dans la hauteur du panneau) dans la forme de la brique
    composée : `{tête: {'rows': [{'brick', 'size'}, …]}}` — le même rendu (Fabien, 2026-12-21 :
    « la pile n'existe plus, elle est remplacée par l'imbrication »). `rows` : le facteur de l'unité
    des rangées (`row_factor`), qui portait les poids dans l'unité du jour."""
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError('empilement illisible')
    out = {}
    for head, group in raw.items():
        if not isinstance(group, list):
            raise ValueError(f'empilement illisible : {head}')
        parts = []
        for entry in group:
            try:
                slot_id, h = entry['id'], int(entry['h']) * rows
            except (KeyError, TypeError, ValueError):
                raise ValueError(f'empilement illisible : {head}')
            if not isinstance(slot_id, str) or h < 1 or h > MAX_LAYOUT_ROWS:
                raise ValueError(f'empilement illisible : {head}')
            parts.append({'brick': slot_id, 'size': h})
        out[head] = {'rows': parts}
    return out


def _weight(value: float) -> float:
    """Un poids de composition à quatre décimales, jamais nul : un zéro, né d'un arrondi après
    des partages successifs, rendrait la disposition illisible à l'enregistrement suivant
    (revérification du 2026-12-21). La règle de `wama-layout.js`, `round4`."""
    return max(NEST_WEIGHT_MIN, round(float(value), 4))


def _clean_nest_node(node, declared: set, seen: set, depth: int = 0, rows: int = 1):
    """Une part d'une composition, validée et ramenée à sa forme UNIQUE (la règle de
    `wama-layout.js`, `nestTidy`) : une brique `{'brick', 'size'}` ou une composition
    `{'rows'|'columns': [part, …], 'size'}`. Une brique non déclarée s'oublie ; une composition qui
    n'a plus qu'une part EST cette part (son poids gardé) ; une part dans le même sens que sa mère
    s'y fond, ses poids répartis dans le sien. Un groupe d'ONGLETS (`{'tabs': [part, …], 'active'}`,
    2026-12-23) est une part comme une autre : `active` nomme l'onglet ouvert par sa tête, et ses onglets
    n'ont ni poids ni hauteur, la place est celle du groupe. `h` (2026-12-23) : la hauteur qu'une part a
    reçue à la main, en rangées (`rows` : le facteur de leur unité), comme `sized` pour un panneau ;
    absente, la part prend celle de sa nature. `name` (2026-12-28) : des `rows` qui SONT une brique mère du
    registre (`mother_names`, « Mes fichiers ») portent son nom, donc un titre à elles ; elles ne se fondent pas
    dans une mère du même sens, et ne sont plus elles quand il n'y reste qu'une brique ; la seconde du même nom le
    perd. `title` (2026-12-29) : le nom que le compte a donné à des `rows` qui n'en ont pas du registre — mêmes règles.
    Rend la part, ou None si elle est vide."""
    if depth > NEST_DEPTH_MAX or not isinstance(node, dict):
        raise ValueError('composition illisible')
    size = node.get('size', 1)
    if isinstance(size, bool) or not isinstance(size, (int, float)) or not 0 < size <= NEST_SIZE_MAX:
        raise ValueError('composition illisible')
    size, held = _weight(size), {}
    if 'h' in node:
        h = node['h']
        if isinstance(h, bool) or not isinstance(h, int) or not 1 <= h * rows <= MAX_LAYOUT_ROWS:
            raise ValueError('composition illisible')
        held = {'h': h * rows}
    if 'brick' in node:
        slot_id = node['brick']
        if not isinstance(slot_id, str):
            raise ValueError('composition illisible')
        if slot_id not in declared:
            return None
        if slot_id in seen:
            raise ValueError(f'brique dans deux panneaux : {slot_id}')
        seen.add(slot_id)
        return {'brick': slot_id, 'size': size, **held}
    dirs = [d for d in NEST_DIRECTIONS if d in node]
    if len(dirs) != 1 or not isinstance(node[dirs[0]], list):
        raise ValueError('composition illisible')
    direction, parts = dirs[0], []
    opened, active = node.get('active'), None
    name = node.get('name')
    if not (name is None or isinstance(name, str)):
        raise ValueError('composition illisible')
    if name is not None and (direction != 'rows' or name not in mother_names() or ('name', name) in seen):
        name = None
    if name:
        seen.add(('name', name))
    title = node.get('title')
    if not (title is None or isinstance(title, str)):
        raise ValueError('composition illisible')
    title = nest_title(title) if direction == 'rows' and not name else ''
    if not (opened is None or isinstance(opened, str)):
        raise ValueError('composition illisible')
    for child in node[direction]:
        kept = _clean_nest_node(child, declared, seen, depth + 1, rows)
        if kept is None:
            continue
        if direction == 'tabs':
            if opened in nest_ids(child):           # sa tête a pu quitter la page : l'onglet reste ouvert
                active = kept.get('active') or nest_ids(kept)[0]
            parts += [{**{k: v for k, v in p.items() if k != 'h'}, 'size': 1.0} for p in kept.get('tabs', [kept])]
        elif direction in kept and not nest_titled(kept):          # même sens : ses parts se fondent dans la mère
            inner = sum(p['size'] for p in kept[direction])
            parts += [dict(p, size=_weight(kept['size'] * p['size'] / inner)) for p in kept[direction]]
        else:
            parts.append(kept)
    if not parts:
        return None
    if len(parts) == 1 and (not (name or title) or 'brick' in parts[0]):
        return {**parts[0], 'size': size, **held}
    if name:
        held['name'] = name
    if title:
        held['title'] = title
    if direction == 'tabs':
        held['active'] = active or nest_ids(parts[0])[0]
    return {direction: parts, 'size': size, **held}


def _clean_nests(raw, legacy, declared: set, rows: int = 1, renamed: dict | None = None,
                 groups: dict | None = None) -> dict:
    """Les briques COMPOSÉES (marche 4 de l'interface d'agencement, `WAMA_VOLETS §3-ter`, décision
    de Fabien du 2026-12-21 : « la pile n'existe plus, elle est remplacée par l'imbrication »).
    `{tête: composition}` : une composition `{'rows'|'columns': [part, …]}` dont chaque part est une
    brique `{'brick': id, 'size': poids}` ou une composition, avec son poids — sans limite de
    niveaux. La tête est sa PREMIÈRE brique : elle donne au panneau sa place (`slots`) et son
    épinglage (`docked`). Le poids d'une part est relatif à ses sœurs : sa part de la hauteur (des
    `rows`) ou de la largeur (des `columns`). Rien n'est remonté : chaque brique garde son code et
    son état, seul son cadre change. Une ancienne pile (`legacy`, la forme `stacks`) se lit dans la
    même forme (`_legacy_nests`). Un emplacement retiré depuis est oublié ; une brique dans deux
    panneaux, ou une tête qui n'est pas la première brique, est refusée ; une composition d'une
    seule brique n'en est pas une. Une tête qui n'est plus de la page laisse sa place à la première
    qui reste : `renamed` (`{ancienne: neuve}`) la reçoit. Une composition dont il ne reste qu'un groupe
    d'onglets EST ce groupe : `groups` (`{tête: {'ids', 'active'}}`) le reçoit, la forme d'un panneau en
    onglets (`_clean_tabs`)."""
    if raw is not None and not isinstance(raw, dict):
        raise ValueError('composition illisible')
    nests, seen = {}, set()
    for head, node in [*_legacy_nests(legacy, rows).items(), *(raw or {}).items()]:
        kept = _clean_nest_node(node, declared, seen, rows=rows)
        if kept is None:
            continue
        kept.pop('size', None)
        kept.pop('h', None)                         # la hauteur d'un panneau est à sa place (`sized`)
        ids = nest_ids(kept)
        if ids[0] != head and head in declared:
            raise ValueError(f'tête de panneau incohérente : {head}')
        if ids[0] != head and renamed is not None:
            renamed[head] = ids[0]
        contents = kept.get('tabs')
        if contents and groups is not None:
            groups[ids[0]] = {'ids': [nest_ids(c)[0] for c in contents], 'active': kept['active']}
        for content in contents or [kept]:
            content.pop('size', None)
            if 'brick' not in content:
                nests[nest_ids(content)[0]] = content
    return nests


def _clean_tabs(raw, declared: set, taken: set, renamed: dict, groups: dict | None = None) -> dict:
    """Les briques SUPERPOSÉES en onglets (2026-12-21, marche 3 de l'interface d'agencement,
    `WAMA_VOLETS §3-ter` : la grammaire de dépôt décidée par Fabien — lâcher une brique sur
    l'onglet d'une autre les superpose, une seule visible). `{tête: {'ids': [id, …], 'active': id}}` :
    les onglets dans leur ordre, la tête en premier — elle donne au panneau sa place (`slots`) et son
    épinglage (`docked`), comme la tête d'une brique composée —, et l'onglet ouvert, une
    préférence de LECTURE gardée avec la disposition. Superposer n'est pas imbriquer (Fabien,
    2026-12-15), mais un onglet peut PORTER une composition (Fabien, 2026-12-22 : « une brique
    d'onglet doit pouvoir comporter des sous-briques, sinon ça ne sert à rien ») : il se nomme par
    sa tête, l'arbre reste dans `nests`. Une brique rangée SOUS la tête de sa composition (`taken`)
    ou dans deux groupes est refusée. Un emplacement retiré depuis
    est oublié ; un groupe d'une brique n'en est pas un ; un onglet ouvert inconnu revient au
    premier. `renamed` (`_clean_nests`) : un onglet dont la composition a perdu sa tête porte le nom de
    la neuve, et la tête d'un groupe qui a quitté la page y laisse la sienne. `groups` (`_clean_nests`) :
    ce qui n'est plus qu'un groupe d'onglets en est un de la page, ou ses onglets ceux du groupe qui le
    portait."""
    if raw and not isinstance(raw, dict):
        raise ValueError('superposition illisible')
    tabs, seen, left = {}, set(), dict(groups or {})
    for head, group in (raw or {}).items():
        ids = group.get('ids') if isinstance(group, dict) else None
        active = group.get('active') if isinstance(group, dict) else None
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) \
                or not (active is None or isinstance(active, str)):
            raise ValueError(f'superposition illisible : {head}')
        active, kept = renamed.get(active, active), []
        ids = [renamed.get(i, i) for i in ids]
        melted = {i: left.pop(i) for i in ids if i in left}
        active = melted[active]['active'] if active in melted else active
        for slot_id in (tab for i in ids for tab in melted.get(i, {'ids': [i]})['ids']):
            if slot_id not in declared:
                continue
            if slot_id in seen or slot_id in taken:
                raise ValueError(f'brique dans deux panneaux : {slot_id}')
            seen.add(slot_id)
            kept.append(slot_id)
        if not kept:
            continue
        if kept[0] != head and head in declared:
            raise ValueError(f'tête de panneau incohérente : {head}')
        if kept[0] != head:
            renamed[head] = kept[0]
        if len(kept) > 1:
            tabs[kept[0]] = {'ids': kept, 'active': active if active in kept else kept[0]}
    twice = seen & {tab for group in left.values() for tab in group['ids']}
    if twice:
        raise ValueError(f'brique dans deux panneaux : {sorted(twice)[0]}')
    return {**tabs, **left}


BRICKS: dict = {}

#: La feuille de style de TOUTE page de surface (le gabarit `common/surface.html` la charge) : la
#: disposition, et les styles des briques qui ne déclarent pas la leur (le transport). Lue aussi
#: par la visionneuse quand elle monte des briques hors d'une surface (la face « Partition »,
#: `preview_utils._score_face`, 2026-11-15). Tenue égale au gabarit par `tests_pipeline_faces`.
SURFACE_STYLESHEET = 'common/css/wama-surface.css'
#: L'axe de temps partagé : une brique qui le demande donne à sa page une ligne de temps.
AXIS_SCRIPT = 'common/js/wama-axis.js'
#: Le NOYAU des surfaces (le gabarit le charge avant les briques) : il monte aussi des briques HORS
#: d'une page (`WamaSurface.view`, la face « Partition » de la visionneuse, 2026-11-16). Tenu égal
#: au gabarit par le même test.
SURFACE_SCRIPT = 'common/js/surfaces/wama-surface.js'
SURFACES: dict = {}


def _composition_ids(node) -> list:
    """Les briques d'une composition DÉCLARÉE (`UIBrick.composition`), dans l'ordre. Une déclaration se
    refuse là où une disposition gardée se répare : une clé inconnue y est une faute de frappe."""
    if not isinstance(node, dict):
        raise ValueError('composition illisible')
    inner = next((d for d in NEST_DIRECTIONS if d in node), '')
    unknown = set(node) - ({inner, 'size', 'active'} if inner == 'tabs' else {inner, 'size', 'name'} if inner == 'rows'
                           else {inner, 'size'} if inner
                           else {'brick', 'size', 'collapsed'})
    if unknown or not isinstance(node.get('collapsed', False), bool) \
            or not (isinstance(node[inner], list) if inner else isinstance(node.get('brick'), str)):
        raise ValueError(f'composition illisible : {sorted(unknown) or node}')
    return [i for part in node[inner] for i in _composition_ids(part)] if inner else [node['brick']]


def mother_names() -> dict:
    """Les briques MÈRES qui se rangent en une composition nommée, `{clé: nom}` : celles du registre qui déclarent
    leurs parts l'une sous l'autre (`UIBrick.composition`). Le nom d'une composition s'y lit, jamais recopié."""
    return {key: brick.name for key, brick in BRICKS.items() if 'rows' in (brick.composition or {})}


def named_nest(key: str) -> dict:
    """La composition que déclare la brique mère `key`, à son nom, dans la forme d'une disposition gardée :
    `{'rows': [part, …], 'name': clé}`."""
    node = _clean_nest_node({**BRICKS[key].composition, 'name': key}, set(BRICKS[key].contains), set())
    return {field: value for field, value in node.items() if field != 'size'}


def register_brick(brick: UIBrick) -> UIBrick:
    if brick.height not in BRICK_HEIGHTS:
        raise ValueError(f"brique {brick.key} : hauteur « {brick.height} » — une de {BRICK_HEIGHTS}")
    if brick.composition:
        try:
            arranged = _composition_ids(brick.composition)
            _clean_nest_node(brick.composition, set(arranged), set())
        except ValueError as problem:
            raise ValueError(f"brique {brick.key} : {problem}")
        if arranged != list(brick.contains):
            raise ValueError(f"brique {brick.key} : elle contient {list(brick.contains)} et range {arranged}")
    BRICKS[brick.key] = brick
    return brick


def register_surface(surface: Surface) -> Surface:
    unknown = [s.brick for s in surface.slots if s.brick not in BRICKS]
    if unknown:
        raise ValueError(f"surface {surface.id} : brique(s) inconnue(s) {unknown}")
    page = [s.brick for s in surface.slots if BRICKS[s.brick].is_page]
    if page:
        raise ValueError(f"surface {surface.id} : {page} se monte(nt) par une page, pas sur une "
                         "surface")
    for slot in surface.slots:
        columns = PANEL_COLUMNS if slot.zone in SIDE_ZONES else GRID_COLUMNS
        if slot.zone not in ZONES or slot.x < 0 or slot.w < 1 or slot.x + slot.w > columns:
            raise ValueError(f"surface {surface.id} : emplacement « {slot.id} » hors de sa zone "
                             f"({slot.zone}, x={slot.x}, w={slot.w})")
        if slot.id.startswith(ADDED_PREFIX):
            raise ValueError(f"surface {surface.id} : « {slot.id} » — « {ADDED_PREFIX} » nomme les "
                             "briques qu'un compte ajoute")
    problems = surface.keymap_problems()
    if problems:
        raise ValueError(' ; '.join(problems))
    if not isinstance(surface.only, dict) or not all(isinstance(k, str) for k in surface.only):
        raise ValueError(f"surface {surface.id} : `only` est une table « champ → valeur(s) »")
    SURFACES[surface.id] = surface
    return surface


def surface(app: str, key: str) -> Optional[Surface]:
    load_all()
    return SURFACES.get(f'{app}.{key}')


def surfaces_of(app: str) -> list:
    load_all()
    return [s for s in SURFACES.values() if s.app == app]


def text_fields(app: str) -> set:
    """Les champs fichier qu'une surface de l'app MONTRE COMME TEXTE (`Surface.texts` → `reads`) :
    un contenu que l'utilisateur lit — une partition ABC, des paroles horodatées — à la différence
    d'un `documents` (un JSON que la page lit comme donnée : des détections, des segments). Lu par
    le ⬇ d'une card, qui offre une sortie d'étape de cette sorte quelle que soit son extension
    (`export_formats.step_outputs`, 2026-12-02)."""
    return {found.reads[role] for found in surfaces_of(app) for role in found.texts
            if found.reads.get(role)}


#: Module déclarant d'une app — même règle que le catalogue de fonctions : le registre ne
#: connaît pas ses producteurs, il importe `<app>.surfaces` s'il existe.
DECLARING_MODULE = 'surfaces'


#: Les déclarations sont importées UNE fois par processus, comme celles des pipelines
#: (`process_pipeline._load_declarations`). Mesuré le 2026-10-13 : `surface_button` (une fois par
#: card) relançait le balayage — un `import_module` RATÉ par app sans surfaces, donc une recherche
#: sur tout `sys.path` à travers /mnt/d : 0,15 s l'appel, **4,5 s** pour la page de l'anonymizer.
_loaded = False


def load_all() -> dict:
    """Importe les déclarations de surfaces des apps installées (une fois par processus)."""
    global _loaded
    if _loaded:
        return SURFACES
    import importlib
    import logging
    try:
        from django.apps import apps as django_apps
        names = [c.name for c in django_apps.get_app_configs()]
    except Exception:
        return SURFACES
    _loaded = True
    for name in names:
        if name == 'wama.common':
            continue
        try:
            importlib.import_module(f'{name}.{DECLARING_MODULE}')
        except ModuleNotFoundError as error:
            if error.name != f'{name}.{DECLARING_MODULE}':
                logging.getLogger(__name__).warning('[surfaces] %s : %s', name, error)
        except Exception as error:      # une déclaration cassée se DIT, elle ne tait pas le reste
            logging.getLogger(__name__).warning('[surfaces] %s : %s', name, error)
    return SURFACES


# ── Briques COMMUNES ─────────────────────────────────────────────────────────────────────────
# Déclarées ici parce qu'elles sont communes : aucune ne connaît une app. Leur JS vit sous
# `common/static/common/js/surfaces/`.

register_brick(UIBrick(
    key='image_boxes', name='Image et zones',
    height='fill',
    description="Une image et ses zones (boîtes) : zoom à la molette, déplacement, tracé d'une "
                "zone neuve, sélection, suppression, déplacement et redimensionnement d'une "
                "zone. Écrit des CORRECTIONS (ajouts, retraits), jamais le document d'origine. "
                "Sur une VIDÉO (`options.video`), elle la pose sur l'axe partagé, qu'elle suit, et "
                "montre les zones de l'image PRÉSENTÉE (la règle de la visionneuse) ; un geste "
                "d'édition arrête la lecture et corrige cette image-là.",
    script='common/js/surfaces/brick-image-boxes.js',
    # L'axe et le suivi de l'image présentée : des scripts de la page de base, dits ici parce que
    # la brique en DÉPEND quand elle montre une vidéo.
    requires=('common/js/wama-detections.js', 'common/js/wama-axis.js',
              'common/js/wama-overlay-layers.js', 'common/js/wama-preview-overlay.js'),
    consumes=('image', 'video', 'detections'), emits=('detection_corrections',),
    # Ce qu'elle dessine par-dessus l'image (2026-12-19) : la zone de la card — ses boîtes, elle les
    # ÉDITE, elles ne se cachent pas.
    layers=('zone',),
    # « A la main » : après un clic dans l'image (`active`), jamais ailleurs.
    shortcuts=(Shortcut(('Delete', 'Backspace'), 'retirer la zone choisie',
                        names=('remove', 'remove')),
               Shortcut(('KeyR',), 'rétablir la zone retirée', names=('restore',)),
               Shortcut(('KeyN',), 'tracer une zone neuve',
                        targets=('.wama-image-tools [data-tool="add"]',), names=('add',)),
               Shortcut(('KeyF',), "voir l'image entière",
                        targets=('.wama-image-tools [data-act="fit"]',), names=('fit',)),
               Shortcut(('Escape',), 'revenir à la sélection, plus rien de choisi',
                        targets=('.wama-image-tools [data-tool="select"]',)))))

register_brick(UIBrick(
    key='object_list', name='Liste des objets',
    height='scroll',
    description="Les objets de la donnée éditée, comptés par classe, détectés ou ajoutés à la "
                "main ; un clic sélectionne l'objet dans les autres briques. Sur une vidéo, ceux "
                "de l'image montrée.",
    script='common/js/surfaces/brick-object-list.js',
    requires=('common/js/wama-detections.js',),
    consumes=('detections',)))

register_brick(UIBrick(
    key='text_sections', name='Texte en sections',
    height='scroll',
    description="Un texte structuré (Markdown) découpé en sections à ses titres, chacune éditable "
                "à la main ; l'annuler/rétablir est celui de WAMA (une rafale de frappe = un cran). "
                "Aucune barre de mise en forme : on corrige le FOND, la forme se demande à part "
                "(ROADMAP §21.5, décision n°2).",
    script='common/js/surfaces/brick-text-sections.js',
    consumes=('document',), emits=('document',)))

register_brick(UIBrick(
    key='html_preview', name='Aperçu du document',
    height='fill',
    description="Le document rendu (HTML) en lecture seule, dans un cadre isolé — sans script ni "
                "navigation, la règle de l'aperçu de l'inspecteur. On ne l'édite jamais : il se "
                "recharge quand le process qui le produit a été rejoué.",
    script='common/js/surfaces/brick-html-preview.js',
    consumes=('document',)))

register_brick(UIBrick(
    key='source_view', name='Document source',
    height='fill',
    description="Le fichier d'où vient ce que la page édite (option `role`, « source » par défaut), en "
                "LECTURE : une image se grossit (boutons, Ctrl + molette) et se déplace à la souris, "
                "un PDF s'ouvre dans la visionneuse du navigateur. Pour corriger un texte lu, ou "
                "trancher entre deux lectures, en regardant la page.",
    script='common/js/surfaces/brick-source-view.js',
    consumes=('image', 'document'), fits_reads=('image',), size=(24, 40)))

#: Les deux briques de la card ÉDITÉE et de la card cliquée au volet (décision 6 du 2026-12-08) —
#: renommées le 2026-12-21 (Fabien : `surface_actions` disait des boutons d'action, `revision_history`
#: faisait penser à l'historique plutôt qu'aux versions).
HISTORY_BRICK, VERSIONS_BRICK = 'card_history', 'card_versions'

register_brick(UIBrick(
    key=VERSIONS_BRICK, name='Versions',
    height='scroll',
    description="Les VERSIONS gardées de l'élément (`WAMA_COLLABORATION §7.0bis`), la plus "
                "récente d'abord : qui, quand. « Reprendre » charge le texte d'une version dans la "
                "page — un geste d'édition comme un autre, annulable : restaurer ne détruit rien "
                "(§7.1). Montée seulement quand les versions de la card sont activées "
                "(`Surface.for_versions`, 2026-12-13).",
    script='common/js/surfaces/brick-card-versions.js',
    consumes=('document',), emits=('document',), fits_edits=True, fits_kept=True, size=(16, 24)))

register_brick(UIBrick(
    key=PROPOSALS_BRICK, name='Propositions',
    height='scroll',
    description="Les modifications proposées sur le texte édité, passage par passage : ce qui change, "
                "pourquoi, qui le propose (contrôle de cohérence, seconde lecture, consigne donnée "
                "ici). ✓ l'applique — un geste d'édition, annulable —, ✗ l'écarte, un clic montre le "
                "passage ; un passage seulement SIGNALÉ se corrige à la main. Le champ « Demander » "
                "en fait naître d'autres, sur tout le texte ou sur la section choisie. Un texte ou "
                "une suite de segments ; l'original n'est jamais touché.",
    script='common/js/surfaces/brick-text-proposals.js',
    requires=('common/js/wama-text-proposals.js', 'common/js/wama-timeline.js', 'common/js/wama-agreement.js'),
    consumes=('document', 'segments'), emits=('document', 'segments')))

# ── Le TEMPS d'une surface, en quatre niveaux (2026-10-21, redécoupage décidé par Fabien —
# `ROUTE §F3b`) : l'AXE est le temps (`wama-axis.js`, `ctx.axis()`) ; le TRANSPORT lui envoie des
# commandes ; les VUES le regardent (ligne de temps, partition, segments) ; les OUTILS DE DOMAINE
# agissent sur la donnée pendant la lecture. Aucun ne connaît les autres.
register_brick(UIBrick(
    key='media_transport', name='Transport média',
    description="Le magnéto de la surface : un média attaché à l'AXE partagé (`wama-axis.js`), "
                "qu'il SUIT — l'axe est la seule horloge —, joué par le lecteur commun (son onde, pics serveur pour "
                "un long fichier — qu'une surface à ligne de temps tait), et les COMMANDES du temps "
                "(le transport commun `wama-transport.js`, aussi celui de l'aperçu et du monde "
                "Data) : lecture / pause, début, sauts, vitesse (liste, par pas, ou curseur continu de −32 à +32), aller à, shuttle "
                "J/K/L dont l'arrière silencieux — et, par OPTIONS de l'emplacement (2026-11-15, ce "
                "que d'autres lecteurs avaient) : pas précédent / suivant (`step`), arrêt (`stop`), "
                "lecture arrière (`reverse`), curseur de position (`position`), temps restant "
                "(`remaining`), volume et muet (`volume`), position gardée par élément "
                "(`remember`), bande fine sur une ligne (`strip`) ; et sur TOUT transport la "
                "lecture en boucle (2026-11-26, `loop: false` la retire) — de la SÉLECTION de "
                "l'axe (les segments choisis sur une vue), sinon de tout l'axe ; et le MÉTRONOME "
                "(2026-12-05, `metronome: false` le retire ; MONTRÉ pour la musique seulement depuis "
                "le 2026-12-09 — une grille de temps posée sur l'axe, partition ou mesures "
                "analysées, ou tant qu'il bat : `WamaMetronome.offered`) — les temps que l'axe "
                "connaît, sinon un tempo réglé, au champ ou en tapant le rythme ; avec lui "
                "la CONSIGNE DE TEMPO (2026-12-05) — la vitesse réglée en bpm au clavier, à "
                "vitesse fixe ou à tempo fixe (tenu à chaque mesure). Il PILOTE l'axe, jamais une vue (`WAMA_DATA_WORLD "
                "§5bis`) ; il dit si le média est périmé par une modification et le recharge quand "
                "le process qui le produit a été rejoué.",
    script='common/js/surfaces/brick-media-transport.js',
    requires=('common/js/wama-axis.js', 'common/js/wama-shuttle.js', 'common/js/wama-metronome.js',
              'common/js/wama-transport.js'),
    consumes=('audio',),
    dockable=True,                  # sous la main pendant que la partition défile (2026-10-26)
    # Brique PRIORITAIRE (Fabien, 2026-10-29) : ses touches agissent partout sur la page, hors
    # d'un champ où l'on écrit ; un bouton cliqué ne les garde pas (`wama-axis.js`).
    shortcuts=(Shortcut(('Space',), 'lecture / pause', 'page', targets=('[data-transport="play"]',),
                        names=('toggle',)),
               Shortcut(('Ctrl+Space',), 'lecture / pause, même pendant la frappe', 'page',
                        names=('toggle_always',)),
               Shortcut(('KeyJ', 'KeyK', 'KeyL'), 'lecture arrière / pause / lecture avant, par crans '
                        'de vitesse', 'page', targets=('[data-transport="reverse"]', '', ''),
                        names=('reverse', 'stop', 'forward')),
               # Les flèches sont en TEMPS, du plus fin au plus large (défauts validés par Fabien
               # le 2026-11-12, posés le 15) ; une page garde les siennes par son préréglage
               # (`KEYS_OPTION` — la page de correction du transcriber : ←/→ un saut).
               Shortcut(('ArrowLeft', 'ArrowRight'), "reculer / avancer d'un pas de l'axe "
                        "(1/30 s), la lecture arrêtée", 'page',
                        names=('nudge_back', 'nudge_forward')),
               Shortcut(('Ctrl+ArrowLeft', 'Ctrl+ArrowRight'), "reculer / avancer d'une seconde",
                        'page', names=('jump_back_short', 'jump_forward_short')),
               Shortcut(('Shift+ArrowLeft', 'Shift+ArrowRight'), "reculer / avancer d'un saut", 'page',
                        targets=('[data-transport="skip-back"]', '[data-transport="skip-fwd"]'),
                        names=('jump_back', 'jump_forward')),
               Shortcut(('Alt+ArrowLeft', 'Alt+ArrowRight'), 'reculer / avancer de six sauts',
                        'page', names=('jump_back_far', 'jump_forward_far')),
               # Le pas en MUSIQUE (2026-12-06, décision de Fabien) : un temps dès qu'une vue a posé
               # ceux de ce qu'on joue, Alt une mesure ; les parties restent à Alt+↑/↓ de la liste de
               # segments. Deux TOUCHES voisines sans Maj (Fabien, le même jour : « je parle des
               # touches, pas des symboles ») : `,` `.` en QWERTY, `,` `;` en AZERTY.
               Shortcut((',', '.', ';'), "reculer / avancer d'un pas (avancer : le point en QWERTY, "
                        'le point-virgule en AZERTY), la lecture arrêtée : un temps quand une '
                        'partition ou une analyse a posé les siens, sinon une image',
                        'page', targets=('[data-transport="step-back"]', '[data-transport="step-fwd"]',
                                         '[data-transport="step-fwd"]'),
                        names=('step_back', 'step_forward', 'step_forward')),
               Shortcut(('Alt+,', 'Alt+.', 'Alt+;'), "reculer / avancer d'une mesure, la lecture "
                        'arrêtée (quand une partition ou une analyse a posé ses temps)', 'page',
                        names=('bar_back', 'bar_forward', 'bar_forward')),
               Shortcut(('Home', 'End'), 'aller au début / à la fin', 'page',
                        targets=('[data-transport="start"]', ''), names=('start', 'end')),
               # La lecture EN BOUCLE (2026-11-26) : la sélection de l'axe, sinon tout l'axe.
               Shortcut(('Shift+KeyL',), 'lecture en boucle : les segments choisis, sinon toute la '
                        'ligne de temps', 'page', targets=('[data-transport="loop"]',),
                        names=('loop',)),
               # Le MÉTRONOME (2026-12-05) : dit par son caractère, la place de M change d'un clavier à l'autre.
               Shortcut(('Shift+m',), 'métronome : les temps de la partition, sinon le tempo réglé',
                        'page', targets=('[data-transport="metronome"]',), names=('metronome',)),
               # La CONSIGNE DE TEMPO (2026-12-05) : ses touches, écrites une fois (`tempo_shortcuts`).
               *tempo_shortcuts('page', '[data-transport="tap"]'),
               Shortcut(('Enter',), 'aller au temps tapé', 'field', option='goto'),
               Shortcut(('Escape',), 'rendre le clavier au transport', 'field', option='goto'))))

register_brick(UIBrick(
    key='media_timeline', name='Ligne de temps',
    height='fill',
    description="Une VUE du temps, abonnée à l'axe partagé (le module commun `wama-timeline.js`) : "
                "l'onde FENÊTRÉE d'un média lu sur ses pics fins — zoom de 4 s à la durée, molette, "
                "glisser, pincer ; un clic y amène la lecture — et, par options, les couches d'une "
                "suite de segments (repères, silences hachurés), la bande de qualité (un clic "
                "écoute le segment), la minimap et l'outil Bornes (déplacer une jonction, couper, "
                "créer dans un silence). Les plages que d'autres briques MARQUENT (écriture à la "
                "lecture) s'y dessinent. Le module commun sait aussi, hors surface, dessiner UNE "
                "LIGNE PAR PISTE de marques et la ligne complète de l'axe (2026-11-28 : la zone "
                "temporelle sous l'aperçu d'une card, `wama-time-zone.js`), et y offrir les gestes "
                "que la piste d'une ligne permet (2026-11-29, `cfg.act` : la page les pose) — dont "
                "COPIER et COLLER une automation (2026-12-13, `cfg.copy` : le presse-papier commun, "
                "`wama-clipboard.js`).",
    script='common/js/surfaces/brick-media-timeline.js', also_at='[data-time-zone]',
    requires=('common/js/wama-axis.js', 'common/js/wama-segments.js', 'common/js/wama-timeline.js'),
    consumes=('audio', 'segments'), emits=('segments',), fits_reads=('audio',), size=(48, 16),
    shortcuts=(Shortcut(('KeyC',), "prendre / quitter l'outil Bornes", 'page', option='boundaries',
                        targets=('[data-timeline="boundaries"]',), names=('boundaries',)),
               Shortcut(('Escape',), "quitter l'outil Bornes", 'page', option='boundaries',
                        targets=('[data-timeline="boundaries"]',)),
               # L'HISTORIQUE de la card (`WAMA_COLLABORATION §7.0bis`, Fabien, 2026-12-09) : quand la
               # vue a la main, là où la page lui dit où est l'historique (la zone temporelle d'une
               # card, `cfg.step`). Dites par leur CARACTÈRE (azerty : Z n'est pas à `KeyZ`).
               Shortcut(('Ctrl+z',), 'défaire le dernier geste de la card', 'brick', names=('card_undo',)),
               Shortcut(('Ctrl+Shift+z', 'Ctrl+y'), 'rétablir le dernier geste défait de la card', 'brick',
                        names=('card_redo', 'card_redo')),
               Shortcut(('Alt+z',), 'défaire le dernier geste de la piste en main', 'brick',
                        names=('lane_undo',)),
               Shortcut(('Alt+Shift+z', 'Alt+y'), 'rétablir le dernier geste défait de la piste en main',
                        'brick', names=('lane_redo', 'lane_redo')),
               # COPIER / COLLER les automations (2026-12-13, décisions de Fabien du jour) — la même
               # règle que l'historique : Ctrl pour la card, Alt pour la piste en main ; Maj colle à
               # la tête de lecture, sans Maj au même instant que la copie.
               Shortcut(('Ctrl+c',), 'copier les automations de la card (la plage choisie, sinon tout)',
                        'brick', targets=('[data-timeline="card-copy"]',), names=('card_copy',)),
               Shortcut(('Ctrl+v', 'Ctrl+Shift+v'), 'coller les automations copiées : au même instant / à '
                        'la tête de lecture', 'brick', targets=('[data-timeline="card-paste"]', ''),
                        names=('card_paste', 'card_paste_head')),
               Shortcut(('Alt+c',), "copier l'automation de la piste en main", 'brick',
                        targets=('[data-lane-tool="copy"]',), names=('lane_copy',)),
               Shortcut(('Alt+v', 'Alt+Shift+v'), "coller sur la piste en main : au même instant / à la "
                        "tête de lecture", 'brick', targets=('[data-lane-tool="paste"]', ''),
                        names=('lane_paste', 'lane_paste_head')))))

register_brick(UIBrick(
    key='playback_writing', name='Écriture à la lecture',
    description="Un OUTIL abonné à l'axe partagé : la lecture transcrit une suite de segments. "
                "Complément comble les blancs devant la tête de lecture ; Touch (R maintenu), "
                "Latch (R jusqu'à l'arrêt) et Write (toute la lecture) enregistrent des plages et "
                "PROPOSENT un texte qu'on écoute, accepte ou refuse. Pose le curseur que suit la "
                "boucle serveur commune (`playhead_follow`) par les routes de geste que la surface "
                "déclare ; marque ses plages sur les vues du temps.",
    script='common/js/surfaces/brick-playback-writing.js',
    requires=('common/js/wama-axis.js', 'common/js/wama-segments.js', 'common/js/wama-write-modes.js'),
    consumes=('segments',), emits=('segments',),
    shortcuts=(Shortcut(('KeyR',), "enregistrer (Touch : tant que R est maintenu ; Latch : "
                                   "jusqu'à l'arrêt)", 'page', names=('record',)),
               Shortcut(('Escape',), 'rendre le clavier', 'field'))))

register_brick(UIBrick(
    key='metronome', name='Métronome',
    description="Le MÉTRONOME en outil à part entière (2026-12-06, Fabien : « une brique "
                "fonctionnelle autonome dans le commun […] flexible et paramétrable ») — une vue "
                "de l'axe partagé (`wama-metronome.js`) qui fait entendre ses temps : la grille "
                "qu'une vue y pose (une partition, les mesures d'un audio analysé), une grille "
                "choisie nommément, ou un tempo réglé (au champ, en tapant le rythme) ; un son "
                "déclaré (clic, bois, bip, cœur) ou un son de la médiathèque ; chaque temps "
                "divisé (×2, ×3, ×4) ou un temps sur 2, sur 4, compté depuis le premier de la "
                "mesure ; son volume. Le son, la division et le volume se gardent d'une page à "
                "l'autre. Le même panneau s'ouvre depuis le bouton du métronome de tout transport ; "
                "Maj+M reste la touche du transport.",
    script='common/js/surfaces/brick-metronome.js',
    requires=('common/css/wama-transport.css', AXIS_SCRIPT, 'common/js/wama-metronome.js'),
    fits_axis=True, size=(16, 16)))

register_brick(UIBrick(
    key='object_tracking', name="Suivi d'objet",
    description="Un OUTIL : désigner d'un clic un objet que la détection n'a pas vu. La brique "
                "qui montre le média rend le point cliqué (bus `pick`) ; la boucle serveur commune "
                "(`playhead_follow`) le suit tranche par tranche par les routes de geste que la "
                "surface déclare (`track_cursor`, `track_results`) — sur toute la séquence d'une "
                "vidéo, sur la seule image sinon — et PROPOSE ses zones, dessinées sur le média "
                "(bus `overlay`). Acceptées, elles entrent dans la couche de corrections en un "
                "geste annulable ; refusées, elles sont oubliées. Le serveur n'écrit rien.",
    script='common/js/surfaces/brick-object-tracking.js',
    requires=('common/js/wama-detections.js',),
    consumes=('detections',), emits=('detection_corrections',)))

# ── 2026-10-21 : la page de correction du transcriber devenue surface (ROUTE §F3b, étape 2) ──
register_brick(UIBrick(
    key='segment_list', name='Segments',
    height='scroll',
    description="Une suite de segments (début, fin, texte, locuteur), éditable, abonnée à l'axe : "
                "le segment joué se surligne et la liste le suit ; deux modes — Navigation (↑/↓, "
                "Tab = segment suivant, Entrée, Ctrl+Entrée = couper à la tête de lecture) et "
                "Édition (frappe, scinder au curseur, fusionner) ; ▶ par segment, fusion d'une "
                "plage au glisser, compactage par locuteur, relecture (✓ et progression), verrou "
                "« suivre la lecture », noms des intervenants, reprise d'une version lue. Posée "
                "deux fois, elle COMPARE : chaque liste choisit sa source (le texte à corriger, une "
                "autre version, la référence), seul le texte à corriger s'édite, et le passage "
                "choisi dans l'une se montre dans l'autre.",
    script='common/js/surfaces/brick-segment-list.js',
    requires=('common/js/wama-axis.js', 'common/js/wama-segments.js', 'common/js/wama-follow.js',
              'common/js/wama-timeline.js', 'common/js/wama-agreement.js'),
    consumes=('segments',), emits=('segments',),
    # La Navigation écoute toute la page (hors saisie) : sa portée DIT ce qui est ; l'ordre de
    # passage d'une brique qui a la main est l'étape suivante (`WAMA_VOLETS §3-ter`).
    shortcuts=(Shortcut(('ArrowUp', 'ArrowDown', 'Ctrl+ArrowUp', 'Ctrl+ArrowDown'),
                        'choisir le segment précédent / suivant', 'page',
                        names=('select_previous', 'select_next', 'select_previous', 'select_next')),
               Shortcut(('Tab', 'Shift+Tab'), 'aller au début du segment suivant / précédent',
                        'page', names=('seek_next', 'seek_previous')),
               Shortcut(('Enter', 'Alt+Enter'), 'éditer le segment choisi', 'page',
                        names=('edit', 'edit')),
               Shortcut(('Ctrl+Enter', 'Ctrl+Alt+Enter'), 'couper à la tête de lecture', 'page',
                        names=('cut', 'cut')),
               Shortcut(('Alt+ArrowUp', 'Alt+ArrowDown', 'Ctrl+Alt+ArrowUp', 'Ctrl+Alt+ArrowDown'),
                        'segment précédent / suivant, même en édition', 'page',
                        names=('step_previous', 'step_next', 'step_previous', 'step_next')),
               Shortcut(('Alt+KeyL',), 'suivre la lecture : verrouiller / libérer', 'page',
                        targets=('[data-segments="follow"]',), names=('toggle_follow',)),
               Shortcut(('KeyN', 'Shift+KeyN', 'Alt+KeyN', 'Alt+Shift+KeyN'),
                        'passage suivant / précédent à revoir (Alt : même en édition)', 'page',
                        targets=('[data-segments="review-next"]',),
                        names=('review_next', 'review_previous', 'review_next', 'review_previous')),
               Shortcut(('Tab', 'Shift+Tab'), 'champ suivant / précédent', 'field'),
               Shortcut(('Ctrl+Enter',), 'scinder au curseur', 'field'),
               Shortcut(('Delete',), 'en fin de texte : fusionner avec le suivant', 'field'),
               Shortcut(('Backspace',), 'en début de texte : fusionner avec le précédent', 'field'),
               Shortcut(('Escape',), 'revenir en Navigation', 'field'))))

register_brick(UIBrick(
    key='item_settings', name="Réglages de l'élément", sections=True,
    description="Des réglages de l'élément sur la page — ceux que l'emplacement nomme parmi ceux que "
                "la surface déclare —, rendus par le moteur commun des réglages et écrits par la "
                "route commune de l'app (la même que la modale ⚙) ; des faits en lecture seule. Un "
                "réglage qui peut VARIER dans le temps (2026-12-06, images clés) porte un chronomètre : "
                "allumé, son champ suit sa courbe pendant la lecture, une valeur réglée devient l'image "
                "clé de l'instant montré, et ses images clés se reprennent sur la ligne de temps commune, "
                "dessous. Pendant la lecture, une passe s'ENREGISTRE (2026-12-07) dans les modes "
                "communs Touch, Latch et Write : ce que le réglage a valu remplace sa courbe dans la "
                "plage jouée.",
    script='common/js/surfaces/brick-item-settings.js',
    requires=('common/js/wama-params.js', 'common/js/wama-setting-track.js',
              'common/js/wama-timeline.js', 'common/js/wama-write-modes.js')))

register_brick(UIBrick(
    key='speaker_names', name='Intervenants',
    description="Un nom par locuteur présent dans les segments, appliqué en un geste — un réglage de "
                "l'élément, montré par les briques qui affichent les locuteurs et repris dans le "
                "document de sortie ; « Identifier automatiquement » pré-remplit les champs vides.",
    script='common/js/surfaces/brick-speaker-names.js',
    requires=('common/js/wama-segments.js', 'common/js/wama-params.js'),
    consumes=('segments',)))

register_brick(UIBrick(
    key='stem_mixer', name='Mixage',
    description="Le MIXAGE EN TEMPS RÉEL des pistes séparées d'un morceau (2026-11-17) : un curseur "
                "par piste (de 0 à 200 %) et un muet, entendus aussitôt — le mixage est une version "
                "de plus du média lu, que le transport joue sur l'axe partagé (`wama-stem-mix.js`, "
                "WebAudio, pistes calées à l'échantillon). La règle est celle de la refusion : "
                "l'original, plus chaque piste pondérée de (niveau − 1) — tout à 100 %, l'original "
                "exact. Seules les pistes qu'on bouge sont décodées. Les niveaux s'écrivent dans les "
                "réglages de l'élément que l'emplacement nomme (`levels`, `without` : celles à 0) par "
                "la route commune des réglages ; « Rendre le mixage » lance le process qui écrit le "
                "fichier (`process`).",
    script='common/js/surfaces/brick-stem-mixer.js',
    requires=('common/js/wama-axis.js', 'common/js/wama-stem-mix.js'),
    consumes=('audio',)))

register_brick(UIBrick(
    key='score_view', name='Partition',
    height='scroll',
    description="Une partition ABC gravée (abcjs, vendorisé), abonnée à l'axe partagé : les notes "
                "JOUÉES se colorent, voix par voix, et la partition défile avec elles (la page aussi, "
                "quand c'est elle qui défile ; verrou « suivre la lecture » commun, `WamaFollow`, "
                "pour suivre même avec une note choisie) ; un clic sur "
                "une note y amène la lecture. Ctrl+clic sur une note ajoute SA MESURE à la boucle ou "
                "l'en retire, Maj+clic prend les mesures depuis la dernière choisie ; elles s'ajoutent "
                "aux segments choisis sur la frise, et leurs notes sont teintées (2026-12-07, "
                "`axis.barSpan`, `axis.editSelection`). Glisser une note vers le haut ou le bas la transpose "
                "d'un degré par cran — un geste d'édition annulable. Calée sur l'audio lu "
                "(`options.media`) par les REPÈRES qu'y note l'extraction (l'instant d'audio de "
                "chaque mesure, `score_timing`) quand on écoute l'audio dont elle est tirée "
                "(`options.follows` : la version du transport, '' = l'audio du rôle) ou sa propre "
                "lecture MIDI ; une partition fournie, sans repères, par ses "
                "notes extrêmes sur la première et la dernière attaque de l'audio (`audio_rhythm`, "
                "servies par `data/?only=rhythm`) ; le tempo écrit sinon. Sa lecture MIDI suit le "
                "même calage (`WamaMidiPlayer.render`). Plusieurs "
                "partitions d'un même élément (`options.versions` : l'éditée et des rôles lus en "
                "texte) se montrent dans la MÊME vue, un choix « Partition » passant de l'une à "
                "l'autre ; une partition lue ne s'édite pas. Des versions qui DÉCLARENT leur "
                "`origin` et leur `form` (2026-11-19, décision de Fabien : une brique Partition "
                "générique) donnent deux choix, « Origine » puis « Forme » ; `options.origin` : "
                "l'origine montrée d'abord ; une version `edits` se corrige quand la page l'édite et "
                "se LIT sinon, ce qui permet deux vues de la même page sur deux partitions. Un clic "
                "sur une tête d'ACCORD choisit cette note seule (`WamaScore.chordNotes`, du grave à "
                "l'aigu) : ↑ ↓ et le glisser la déplacent, les gestes de temps valent pour l'accord "
                "(2026-11-19, Fabien : « on ne sélectionne qu'un accord entier »). SUR UNE LIGNE "
                "(2026-12-05, interrupteur ⇆ de la poignée ; `options.line` : la disposition que "
                "l'emplacement choisit, sinon le dernier choix du lecteur) : une seule portée à sa "
                "taille, un trait de tête de lecture que la partition garde au tiers de la largeur en "
                "glissant sous lui (`WamaFollow.along`) — deux vues l'une au-dessus de l'autre sur un "
                "même axe s'y lisent alignées sur le temps (la comparaison de deux versions). CALÉE "
                "MESURE PAR MESURE (2026-12-05) : une partition que rien ne cale sur ce qu'on écoute "
                "pose sa mesure n où tombe la mesure n d'une autre vue de l'axe qui l'est "
                "(`axis.measures`, `WamaScore.timingFor`) ; changer de lecture garde la place "
                "musicale (la mesure entendue, relevée avant le changement).",
    script='common/js/surfaces/brick-score-view.js',
    requires=('vendors/abcjs-6.4.4/abcjs-basic-min.js', 'common/js/wama-axis.js',
              'common/js/wama-score.js',
              # Graver, lire le temps, allumer les notes : le module commun (la visionneuse monte
              # cette brique, `WamaSurface.view`).
              'common/js/wama-score-player.js',
              # La LECTURE MIDI de la partition (2026-11-08) : des versions de plus au transport.
              'common/js/wama-midi-player.js',
              # Suivre la lecture (2026-11-12) : le verrou de la liste des segments, mis en commun.
              'common/js/wama-follow.js'),
    consumes=('score',), emits=('score',),
    # « A la main » : le clavier dans la partition (son cadre a le focus), une note choisie.
    # Chaque touche NOMME son action (2026-11-13, `WamaKeys.action`) : la table `SCORE_KEYS` de la
    # brique dit la même chose, touche par touche (`BrickShortcutsTest`).
    shortcuts=(Shortcut(('ArrowUp', 'ArrowDown'), "monter / descendre la note choisie d'un degré",
                        names=('note_up', 'note_down')),
               Shortcut(('ArrowLeft', 'ArrowRight'), "la décaler d'un pas, la mesure s'ajuste",
                        names=('note_earlier', 'note_later')),
               Shortcut(('+', 'Equal'), "l'allonger d'un pas", names=('note_longer', 'note_longer')),
               Shortcut(('-',), "la raccourcir d'un pas", names=('note_shorter',)),
               Shortcut(('2', '3', '4', '5', '6', '7'), 'le pas : une figure, comme MuseScore',
                        names=('step_32', 'step_16', 'step_8', 'step_4', 'step_2', 'step_1')),
               Shortcut(('0',), 'le pas : automatique', names=('step_auto',)),
               Shortcut(('Escape',), 'ne plus choisir de note'),
               Shortcut(('Alt+KeyL',), 'suivre la lecture : verrouiller / libérer',
                        targets=('[data-score="follow"]',), names=('toggle_follow',)))))

# ── 2026-10-29 : les premières BRIQUES D'INTERFACE du monde Data (`WAMA_DATA_WORLD §8.4`, marche F),
# écrits sur le face_analyzer — des briques universelles, abonnées à l'axe partagé.
register_brick(UIBrick(
    key='timeseries_chart', name='Courbes dans le temps',
    height='fill',
    description="Des courbes d'une série temporelle (`timeseries`), abonnées à l'axe partagé : un "
                "trait marque l'instant joué et la légende dit l'échantillon le PLUS PROCHE de cet "
                "instant (jamais interpolé ; sous le pointeur, celui du pointeur) ; un clic dans le "
                "graphe y amène la lecture ; la cadence de la donnée entre au pas de l'axe. "
                "L'emplacement choisit ses colonnes ; libellés et unités sont ceux que la donnée "
                "déclare. Plusieurs FLUX sur un graphe (`{tracks: {flux: donnée}}`), chacun à sa cadence, "
                "une échelle par unité. Un enregistrement trop long pour être servi entier se donne par sa "
                "FENÊTRE (`{window_url, path, view}`, `wama_data/view.py`) : lue à la résolution du dessin, "
                "en bande minimum-maximum si elle est trop dense, relue quand on zoome (molette, pincer) ou "
                "qu'on glisse ; elle suit la tête de lecture. Dessinées par uPlot (vendorisé).",
    script='common/js/surfaces/brick-timeseries-chart.js',
    requires=('vendors/uplot-1.6.32/uPlot.iife.min.js', 'vendors/uplot-1.6.32/uPlot.min.css',
              'common/js/wama-axis.js'),
    consumes=('timeseries',)))

register_brick(UIBrick(
    key='video_view', name='Vidéo',
    height='fill',
    description="Une vidéo lue, qui SUIT l'axe partagé comme tout média : l'axe est la seule "
                "horloge et la recale ; les autres vues (courbes, segments) suivent l'axe, jamais "
                "elle. Ses commandes sont celles du transport commun, posé sans média ; un clic sur "
                "l'image lance ou arrête la lecture ; sa cadence (`fps`) entre au pas de l'axe.",
    script='common/js/surfaces/brick-video-view.js',
    requires=('common/js/wama-axis.js',),
    consumes=('video',)))

register_brick(UIBrick(
    key=HISTORY_BRICK, name='Historique',
    height='scroll',
    description="L'HISTORIQUE de la card (`WAMA_COLLABORATION §7.0bis`) : la liste unique de ses "
                "gestes, chacun avec son lieu et sa cible, qui, quand ; ↶ ↷ sur le dernier geste, "
                "« ⋯ » pour plusieurs (par 5, tout) ; un clic sur une ligne ramène la card à l'état "
                "juste après ce geste.",
    script='common/js/surfaces/brick-card-history.js', fits_edits=True, size=(12, 24),
    # Ses icônes et la règle de son « ⋯ » sont celles de la ligne de temps (`historySteps`).
    requires=('common/js/wama-timeline.js',),
    # Dites par leur CARACTÈRE : en azerty, Z n'est pas à la place de `KeyZ` (`wama-history.js`).
    shortcuts=(Shortcut(('Ctrl+z',), 'annuler', 'page', handled_by='common/js/wama-history.js',
                        targets=('.wama-brick-history .wama-undo',), names=('undo',)),
               Shortcut(('Ctrl+Shift+z', 'Ctrl+y'), 'rétablir', 'page',
                        handled_by='common/js/wama-history.js',
                        targets=('.wama-brick-history .wama-redo', ''), names=('redo', 'redo')))))


# ── Briques de PAGE (2026-10-19, `ROUTE §F3b`, étape 3) ──────────────────────────────────────
# Une page d'app les monte par un gabarit (ou par la page de base, pour toutes) : elles ne se
# posent pas sur une surface. Elles lisent ce que l'app qui les monte DÉCLARE. La FILE les a
# rejointes le 2026-10-20, le jour où elle est devenue une pièce unique.

register_brick(UIBrick(
    key='queue', name='File',
    height='scroll',
    description="La file d'attente d'une page : les entrées — card seule ou lot replié avec sa "
                "card mère —, la manipulation directe (glisser-déposer, sélection multiple) et "
                "l'état vide, sous sa barre d'outils (la brique « Barre d'outils », que la file "
                "pose avant elle). Ses routes, ses formats de téléchargement et l'icône de son état "
                "vide se lisent de ce que l'app déclare ; une file par domaine quand l'app en a "
                "plusieurs.",
    mount='common/_queue.html',
    declarations=('app.modes', 'pipeline'),
    contains=('card',),
    # Au clavier commun (`wama-keys.js`, 2026-10-29) : Ctrl+A est à elle ; ↑/↓ et Échap sont à
    # l'inspecteur, qu'elle SUIT (la pile, la sélection multiple).
    shortcuts=(Shortcut(('Ctrl+a',), 'sélectionner toutes les cards de la file', 'page',
                        handled_by='common/js/wama-queue-dnd.js', names=('select_all',)),
               Shortcut(('Escape',), 'relâcher la sélection multiple, avec la card choisie', 'page',
                        handled_by='common/js/wama-queue-dnd.js', follows=True),
               Shortcut(('ArrowUp', 'ArrowDown'), 'en pile : la card de premier plan suit la card '
                                                  'choisie', 'page',
                        handled_by='common/js/wama-queue.js', follows=True))))

# 2026-10-28 (étape ④, `WAMA_VOLETS §3-ter`) : la barre et la progression deviennent des briques à
# part dans le centre d'une page d'app — Fabien : « c'est déjà une brique commune qui sert aussi
# les pages de registres ». Leur nom est celui que porte leur panneau (`volet.centre_slots`).
register_brick(UIBrick(
    key='toolbar', name="Barre d'outils",
    description="La barre générale : tri, filtre par statut, recherche, disposition ligne ou "
                "mosaïque, densité, pile et les actions globales (démarrer, télécharger, effacer), "
                "tirés d'un registre d'outils par PROFIL (`common/toolbar.py`) — la barre d'une "
                "file, celle des registres et des catalogues. Au-dessus d'une file, ses actions "
                "suivent les routes que l'app déclare et sa recherche ne filtre que SA file.",
    mount='common/_toolbar.html',
    opacity=0,
    declarations=('app.processing',)))

register_brick(UIBrick(
    key='global_progress', name='Progression globale',
    description="L'avancement de toute la file : éléments terminés sur le total, pourcentage et "
                "temps restant estimé, toujours visible ; lu de la route de progression que l'app "
                "déclare.",
    mount='common/_global_progress.html',
    declarations=('app.processing',)))

register_brick(UIBrick(
    key='entry_card', name="Card d'entrée",
    description="La card « Nouvel élément » en tête de file : un onglet par PORT d'entrée que "
                "l'app déclare (travail, prompt, référence, en direct), et dans sa zone d'aperçu "
                "les modalités du port actif — importer, URL, médiathèque —, qui bascule sur les "
                "fichiers attachés.",
    mount='common/_new_item_card_v4.html',
    opacity=0,                                      # la card dessine son cadre
    declarations=('app.ports', 'app.modes', 'app.capabilities')))

# 2026-12-30 (`WAMA_VOLETS §3-ter`, portage des pages, étape ①) : les deux pièces d'un CATALOGUE que
# les pages rendent déjà au-dessus et au-dessous du filtre — qui est, lui, la brique `toolbar`.
register_brick(UIBrick(
    key='catalog_header', name='En-tête de catalogue',
    description="Le titre et l'icône de la page, ceux de son entrée du menu, son « + » quand elle ajoute "
                "quelque chose, et, pour un registre, son actualisation et sa constellation.",
    mount='common/_catalog_header.html',
    opacity=0,
    declarations=('app',)))

# Étape ② du portage, le même jour : UNE BRIQUE PAR PARTIE (décision de Fabien, 2026-12-26), pas de brique
# « contenu ». Une page contient celles que son entrée du menu déclare (`register_account_page(centre=…)`).
register_brick(UIBrick(
    key='catalog_intro', name='Présentation',
    description="Le bandeau d'une page catalogue : ce qu'elle montre, d'où cela vient et comment s'en servir.",
    mount='common/_catalog_intro.html',
    opacity=0,
    declarations=('app',)))

register_brick(UIBrick(
    key='catalog_stats', name='Compteurs',
    description="Les totaux d'une page catalogue : combien d'éléments, de quelle provenance, dans quel état.",
    mount='common/_catalog_stats.html',
    opacity=0,
    declarations=('app',)))

register_brick(UIBrick(
    key='catalog_addition', name="Formulaire d'ajout",
    description="Le formulaire par lequel une page catalogue ajoute un élément (un serveur MCP…). Il n'est sur "
                "la page que pour un compte qui a le droit d'ajouter.",
    mount='common/_catalog_addition.html',
    opacity=0,
    declarations=('app',)))

register_brick(UIBrick(
    key='catalog_reports', name='Relevés',
    description="Les mesures faites sur les éléments d'une page catalogue (conformité, essais, droits), en tableaux "
                "repliés sous leur titre.",
    mount='common/_catalog_reports.html',
    opacity=0,
    declarations=('app',)))

register_brick(UIBrick(
    key='brick_opacity', name='Cadre des briques',
    description="Le curseur de l'opacité des briques, cadenas fermé : le réglage du compte, pour toutes ses pages. Une "
                "brique qui déclare la sienne, ou à qui un agencement en donne une, garde la sienne.",
    mount='common/_brick_opacity.html',
    opacity=0,
    declarations=('app',)))

# Sa hauteur suit son contenu, comme la card d'entrée : c'est la page qui défile. Celle de la file
# (`scroll`) mettrait un défilement dans le défilement.
register_brick(UIBrick(
    key='catalog_grid', name='Catalogue',
    description="Les tuiles d'une page catalogue, en mosaïque ou en ligne selon le réglage du compte ; un "
                "clic montre la fiche de la tuile dans le volet droit.",
    mount='common/_catalog_grid.html',
    opacity=0,
    declarations=('app',)))

# Étape ④ (2026-12-30) — ce que portent les pages qui ne sont ni une file ni une liste. Une brique par NATURE de
# contenu quand plusieurs pages l'ont (lire, une fiche, un tableau de réglages), une par partie pour les deux pages qui
# n'ont pas de semblable : l'accueil et le profil.
_OWN_FRAME = ('record_sheet', 'settings_table', 'bulk_actions')
for _key, _name, _mount, _what in (
        ('reading', 'Lecture', 'common/_reading.html',
         "Ce qu'une page donne à lire en entier : un document, une discussion, ce qu'un rôle a écrit."),
        ('record_sheet', 'Fiche', 'common/_record_sheet.html',
         "Ce qu'on sait d'UNE chose et ce qu'on y répond : un projet, une expérimentation, un compte, une demande "
         "d'accès."),
        ('settings_table', 'Tableau de réglages', 'common/_settings_table.html',
         "Des réglages à deux entrées, à comparer d'une colonne à l'autre : les droits d'accès par rôle, les limites par "
         "sujet. Une case s'enregistre dès qu'on la change."),
        ('bulk_actions', "Gestes d'ensemble", 'common/_brick_mark.html',
         "Ce qu'on fait d'un coup sur les éléments affichés ou cochés d'une liste : activer des comptes, garder ou "
         "rejeter ce que laisse un compte supprimé."),
        ('calendar', 'Calendrier', 'common/calendar.html',
         "L'activité du compte et les tâches planifiées de WAMA sur l'axe du temps, avec leur légende, l'export et "
         "l'abonnement."),
        ('discussion', "Discussion avec l'assistant", 'home.html',
         "L'échange avec l'assistant en pleine page : le fil, la saisie, la voix, les fichiers joints."),
        ('app_launcher', "Lanceur d'applications", 'home.html',
         "Les applications que le compte peut ouvrir, rangées par monde et par famille, chacune avec ce qu'elle fait."),
        ('about_wama', 'Découvrir WAMA', 'home.html',
         "Les présentations, les rapports, les annexes, et où suivre le projet."),
        ('profile_identity', 'Informations du compte', 'accounts/profile.html',
         "L'identifiant, le nom, l'adresse et la date d'inscription ; le bouton qui les modifie."),
        ('profile_access', 'Derniers accès au compte', 'accounts/profile.html',
         "Les dernières connexions au compte, refus compris."),
        ('profile_directory', "Données d'annuaire", 'accounts/profile.html',
         "Ce que l'annuaire de l'établissement propose d'ajouter au compte, donnée par donnée, et le métier demandé."),
        ('profile_unit', 'Rattachement', 'accounts/profile.html',
         "L'unité du compte, et ce qu'elle lui ouvre."),
        ('profile_language', 'Langue par défaut', 'accounts/profile.html',
         "La langue dans laquelle WAMA rend ses résultats au compte."),
        ('profile_measures', "Système d'unités", 'accounts/profile.html',
         "Les unités dans lesquelles les mesures s'affichent."),
        ('profile_look', 'Apparence', 'accounts/profile.html',
         "Le thème, sa couleur, la charte graphique importée, et le cadre des briques."),
        ('profile_preview', "Aperçu dans l'inspecteur", 'accounts/profile.html',
         "Ce que le volet montre d'abord d'une card choisie."),
        ('profile_notifications', 'Préférences de notification', 'accounts/profile.html',
         "Ce dont le compte est prévenu, et par quel canal."),
        ('profile_retention', 'Conservation', 'accounts/profile.html',
         "Combien de temps WAMA garde les fichiers et les versions du compte."),
        ('profile_cloud', 'Modèles distants', 'accounts/profile.html',
         "Quand WAMA peut employer un modèle distant, et ce qui en a été consommé."),
        ('profile_password', 'Mot de passe', 'accounts/profile.html',
         "Changer le mot de passe d'un compte propre à WAMA ; celui de l'établissement se change là-bas.")):
    # Une fiche du Profil est déjà une card, les autres pièces de liste ont leur cadre : le leur suffit.
    register_brick(UIBrick(key=_key, name=_name, description=_what, mount=_mount, declarations=('app',),
                           opacity=0 if _key.startswith('profile_') or _key in _OWN_FRAME else None))

register_brick(UIBrick(
    key='inspector_panel', name='Inspecteur',
    description="La sélection d'une card (clic, clavier) et, dans le volet, les ACTIONS de "
                "l'élément ou du lot. Il remplit aussi les panneaux de la card choisie — aperçu, "
                "infos, paramètres —, chacun sa brique. Une page d'app le monte par ses actions ; "
                "le volet lui-même est l'ossature de la page de base.",
    script='common/js/wama-inspector.js',
    mount='common/_inspector_actions.html',
    declarations=('app.inspector', 'app.params'),
    # 2026-12-13 (Fabien) : les flèches vont dans la GRILLE — en mosaïque, la card au-dessus, en
    # dessous, à gauche, à droite ; en ligne, ←/→ font comme ↑/↓, comme dans la visionneuse.
    shortcuts=(Shortcut(('ArrowUp', 'ArrowDown'),
                        'choisir la card au-dessus / en dessous (en ligne : précédente / suivante)',
                        'page', names=('previous_card', 'next_card')),
               Shortcut(('ArrowLeft', 'ArrowRight'),
                        'choisir la card à gauche / à droite (en ligne : précédente / suivante)',
                        'page', names=('card_left', 'card_right')),
               # 2026-12-12, accord de Fabien : aller vite dans une longue file ou un registre.
               Shortcut(('Ctrl+ArrowUp', 'Ctrl+ArrowDown'),
                        'sauter 5 cards vers le haut / vers le bas (en mosaïque : dans la colonne)',
                        'page', names=('back_five_cards', 'forward_five_cards')),
               Shortcut(('Ctrl+ArrowLeft', 'Ctrl+ArrowRight'),
                        'sauter 5 cards à gauche / à droite (en mosaïque : jusqu\'au bord de la rangée)',
                        'page', names=('five_cards_left', 'five_cards_right')),
               Shortcut(('Ctrl+Home', 'Ctrl+End'), 'choisir la première / la dernière card', 'page',
                        names=('first_card', 'last_card')),
               Shortcut(('Enter', 'Space'), 'déplier / replier la card choisie', 'page',
                        names=('toggle_card', 'toggle_card')),
               # 2026-12-17 (Fabien) : les ÉVÉNEMENTS d'une même card (t0, t1, t2…) par un combo, pas
               # par un balayage qui traverserait cards et événements ; Tab comme le segment suivant
               # de la liste des segments. Seulement là où la liste a des repères (option `marks`) :
               # ailleurs, Tab reste la tabulation.
               Shortcut(('Tab', 'Shift+Tab'),
                        'aller au repère suivant / précédent de la card choisie (t0, t1, t2…)', 'page',
                        option='marks', names=('next_mark', 'previous_mark')),
               Shortcut(('Escape',), 'ne plus choisir de card', 'page'))))

# 2026-10-29 (`WAMA_VOLETS §3-ter`, demande de Fabien : « finir la mise en briques, notamment de
# l'inspecteur ») — les SECTIONS du volet sont des panneaux de la disposition depuis le 28/10 ; elles
# deviennent des briques du registre. L'inspecteur les REMPLIT (son script), chacune lit la facette
# de l'app qui la concerne ; le titre de leur panneau reste celui que la page leur donne (une app
# peut renommer « Paramètres »). Le bloc de tête n'est pas une brique : son contenu est propre à
# chaque page.
register_brick(UIBrick(
    key='item_preview', name="Aperçu de l'élément",
    height='fill',
    description="Dans le volet, l'aperçu de la card choisie — ses fichiers, et sa sortie en cours "
                "pendant le traitement —, par la brique commune de l'aperçu ; un double-clic "
                "l'ouvre dans la visionneuse. Se retire tant que rien n'est choisi.",
    mount='common/js/wama-inspector.js',
    declarations=('app.inspector', 'pipeline'),
    # Ce que sa surcouche dessine (`WamaPreviewOverlay`, 2026-12-19) — le choix du compte. Les deux
    # scripts sont de la page de base : dits ici parce que la brique en DÉPEND.
    requires=('common/js/wama-overlay-layers.js', 'common/js/wama-preview-overlay.js'),
    layers=OVERLAY_COMMON_KEYS,
    # Elle CONTIENT le transport (2026-12-08, décision de Fabien) : ses touches sont les siennes
    # quand l'aperçu a la main (`media-preview.js`, `_previewKeys`), le transport de la page sinon.
    contains=('media_transport',)))

register_brick(UIBrick(
    key='item_details', name="Infos de l'élément", sections=True,
    description="Dans le volet, les champs de détail de la card choisie, tels que l'app les "
                "déclare (spec de détail) : formats, durée, modèle tiré, mesures. Se retire tant "
                "que rien n'est choisi.",
    mount='common/js/wama-inspector.js',
    declarations=('app.inspector',)))

register_brick(UIBrick(
    key='settings_panel', name='Paramètres du volet', sections=True,
    description="Dans le volet, les paramètres de l'app rendus du schéma qu'elle déclare : ceux "
                "des éléments à venir, puis ceux de la card choisie. Même nature que « Réglages de "
                "l'élément », la brique d'une surface.",
    mount='common/js/wama-inspector.js',
    declarations=('app.params',)))

# 2026-12-31 (demande de Fabien : « "Détail de l'élément" est censé être pour un élément de la liste, pas la brique de
# gestion des modèles ») — ce que le volet droit d'une page porte SOUS la fiche de l'élément (`volet.PANEL_TOOLS`) :
# régler ou gérer la page. Une brique par pièce ; la gestion des modèles, qui en a sept, est leur MÈRE.
_MODELS_PAGE = 'model_manager/index.html'
for _key, _name, _mount, _what in (
        ('model_resources', 'Ressources système', _MODELS_PAGE,
         "Ce qui reste du processeur, de la mémoire, de la carte graphique et du disque de la machine."),
        ('model_prospecting', 'Prospection', _MODELS_PAGE,
         "Chercher des modèles neufs ou une mise à jour, dans l'ensemble ou par un nom, juger la confiance des propositions et "
         "relever leurs performances."),
        ('proposals', 'Propositions à valider', 'common/_proposals_queue.html',
         "Ce qu'un rôle a proposé pour la page (un manifeste, un moteur) et qu'une personne valide ou rejette ; absente "
         "tant que rien n'attend."),
        ('model_memory', 'Mémoire', _MODELS_PAGE,
         "Décharger les modèles inactifs, tous les modèles ou la mémoire de la carte, et le nettoyage automatique."),
        ('model_backups', 'Sauvegardes', _MODELS_PAGE,
         "Sauvegarder la base, les modèles et les médias vers l'espace distant, et où en est chaque copie."),
        ('idle_models', 'Modèles inactifs', _MODELS_PAGE,
         "Les modèles gardés en mémoire que rien n'emploie, chacun avec le geste qui le décharge."),
        ('model_services', 'Services', _MODELS_PAGE,
         "Les services de modèles que WAMA tient en marche (la voix, les moteurs) : leur état, les arrêter, les relancer."),
        ('wama_processes', 'Processus de WAMA', 'common/operations.html',
         "Les processus qui font tourner WAMA et l'ordre qui les relance."),
        ('recall_levels', 'Niveaux rappelés par défaut', 'common/rag.html',
         "Les niveaux de partage que l'IA consulte quand elle cherche dans les documents du compte."),
        ('my_connections', 'Mes connexions', 'accounts/profile.html',
         "Le chemin vers les clés d'API, les dossiers distants et les canaux de discussion du compte."),
        ('api_token', "Jeton d'API WAMA", 'accounts/profile.html',
         "Le secret par lequel un script du compte appelle WAMA : le copier, le renouveler."),
        ('search_engine', 'Moteur de recherche', 'accounts/profile.html',
         "Le moteur que l'assistant emploie pour chercher sur le web au nom du compte."),
        ('outline', 'Sommaire', 'common/doc_read.html',
         "Les titres du document qu'on lit ; un clic y mène.")):
    register_brick(UIBrick(key=_key, name=_name, description=_what, mount=_mount, declarations=('app',)))
_MODEL_TOOLS = ('model_resources', 'model_prospecting', 'proposals', 'model_memory', 'model_backups', 'idle_models',
                'model_services')
register_brick(UIBrick(
    key='model_management', name='Gestion des modèles',
    description="Ce qui tient le catalogue des modèles et la machine qui les porte, pour qui les gère. Chaque fille se "
                "déplace seule ; le titre de la mère les tire ensemble.",
    mount=_MODELS_PAGE, declarations=('app',),
    contains=_MODEL_TOOLS, composition={'rows': [{'brick': key} for key in _MODEL_TOOLS]}))

register_brick(UIBrick(
    key='assistant_panel', name='Assistant',
    description="En tête du volet de toute page : l'avatar et le mini-chat de l'assistant, qui "
                "agit dans l'app par les outils qu'elle déclare ; repliable, masquable.",
    mount='common/_assistant_avatar.html',
    declarations=('app.tool_api',),
    # 2026-12-26 (Fabien : « comme dans Claude ») : dans la zone de saisie, curseur au bord du texte.
    shortcuts=(Shortcut(('ArrowUp', 'ArrowDown'),
                        'dans le message : rappeler le message envoyé précédent / suivant (un début '
                        'tapé filtre)', names=('previous_sent', 'next_sent'),
                        handled_by='common/js/wama-assistant-chat.js'),)))

register_brick(UIBrick(
    key='demo_player', name='Démonstration',
    description="Sur une page ouverte en démonstration (`?demo=`), joue le scénario que l'app "
                "déclare (`demos.py`) : pointeur, légende, vrais clics, cards déjà traitées. Rien "
                "n'est lancé ni enregistré ; le transport commun mène la lecture, étape par étape.",
    mount='common/js/wama-demo.js', found_by='.wama-demo',
    requires=('common/js/wama-axis.js', 'common/js/wama-shuttle.js', 'common/js/wama-transport.js',
              'common/css/wama-demo.css'),
    contains=('media_transport',),
    shortcuts=(Shortcut(('Escape',), 'quitter la démonstration', 'layer'),)))

register_brick(UIBrick(
    key='media_viewer', name='Visionneuse',
    height='fill',
    description="L'élément en grand : ses faces — Entrée, une par process du pipeline de la "
                "card, Sortie —, la comparaison et les surcouches de détection ; aussi la galerie "
                "sans élément (les vignettes de ce catalogue). La page de base la charge pour "
                "toutes les pages. Ses vidéos SUIVENT l'axe de temps commun (2026-11-05) — la "
                "vidéo seule comme les deux de Comparer —, et la surcouche suit l'image présentée ; "
                "sous une vidéo seule, la bande fine du transport commun remplace ses contrôles "
                "natifs (2026-11-16).",
    mount='common/js/media-preview.js',
    # Ce dont elle dépend (2026-11-05) : l'axe et son shuttle, scripts de la page de base — la
    # visionneuse se lit « synchronisable » comme les briques du temps.
    # Le 2026-11-16 : la bande fine du transport commun sous ses vidéos, à la place de leurs
    # contrôles natifs — le transport est lui aussi de la page de base.
    requires=('common/js/wama-axis.js', 'common/js/wama-shuttle.js', 'common/js/wama-metronome.js',
              'common/js/wama-transport.js', 'common/js/wama-overlay-layers.js',
              'common/js/wama-preview-overlay.js'),
    declarations=('app.inspector', 'pipeline'),
    layers=OVERLAY_COMMON_KEYS,
    # Une COUCHE (une modale) : le clavier commun ne distribue rien tant qu'elle est ouverte, elle
    # garde le sien — et passe à l'axe de ce qu'elle montre les touches du magnéto (`WamaAxis.keys`).
    # Elle CONTIENT le transport (2026-12-08, décision de Fabien : « l'aperçu n'a pas de
    # particularité, il hérite de ce qu'il contient ») : ses touches se lisent de lui (`keys_of`),
    # elles ne se recopient plus ici — la copie avait déjà oublié Maj+L, Maj+M et Ctrl+←/→, que la
    # visionneuse prenait sans les dire. Son PRÉRÉGLAGE (décision du 2026-11-15) : pendant la
    # lecture, ←/→ gardent un saut et Maj six — un pas de 1/30 s n'y sert à rien. Son script le LIT
    # (servi par la page, `volet.page_controls_config['part_keys']`) : il n'est écrit qu'ici.
    contains=('media_transport',),
    part_keys={'media_transport': {'jump_back': ['ArrowLeft'], 'jump_forward': ['ArrowRight'],
                                   'jump_back_far': ['Shift+ArrowLeft'],
                                   'jump_forward_far': ['Shift+ArrowRight']}},
    # ←/→ : la cascade dit le reste — pendant la lecture, son transport les prend d'abord pour son
    # saut (`part_keys`), et l'aide l'écrit d'elle-même (« sinon … », `key_priorities`).
    # Portée `layer` (2026-12-12) : la portée de son inscription au clavier commun — elle disait
    # « quand elle a la main » d'une couche (`EveryKeyOwnerIsDeclaredTest`, la portée inscrite).
    shortcuts=(Shortcut(('ArrowLeft', 'ArrowRight'), "fichier précédent / suivant de l'élément", 'layer',
                        handled_by='common/js/media-preview.js',
                        targets=('.wama-preview-nav-prev', '.wama-preview-nav-next'),
                        names=('previous_file', 'next_file')),
               Shortcut(('ArrowUp', 'ArrowDown'), 'card précédente / suivante', 'layer',
                        handled_by='common/js/media-preview.js', names=('previous_card', 'next_card'),
                        targets=('#wamaMediaPreviewModal .wama-preview-nav-prev',
                                 '#wamaMediaPreviewModal .wama-preview-nav-next')),
               Shortcut(('Escape',), 'quitter le plein écran', 'layer',
                        handled_by='common/js/media-preview.js',
                        targets=('#wamaMediaPreviewModal [data-bs-dismiss="modal"], .fullscreen-close-btn',)))))

# 2026-12-24 (`WAMA_VOLETS §3-ter`, marche 4.4 ; décision de Fabien du 17/12) — le volet GAUCHE est une
# brique COMPOSÉE : chaque section de l'explorateur est une brique « à part entière », rangeable, réductible,
# placée comme les autres. `contains` dit lesquelles et dans quel ordre ; les emplacements du volet s'en
# déduisent (`volet.left_slots`). Une section neuve = une brique ici, sa marque dans le gabarit.
EXPLORER_MOUNT = 'filemanager/sidebar.html'
EXPLORER_BRICK, CENTRE_BRICK, PANEL_BRICK = 'file_explorer', 'page_centre', 'side_panel'
#: Les briques MÈRES d'une page (2026-12-21, décision de Fabien : « les briques mères sont les volets et la
#: zone centrale »), par zone de la disposition : chacune contient ce que sa zone porte par défaut.
MOTHER_BRICKS = {'grid': CENTRE_BRICK, 'panel': PANEL_BRICK, 'left': EXPLORER_BRICK}
for _key, _name, _adds, _page, _what in (
        # Leurs noms (2026-12-28, Fabien) : une brique MÈRE du volet dit « Mes … », comme les pages de ce qui est à la
        # personne ; une fille n'a que son intitulé. La section affichée porte ce nom-là.
        ('my_files', 'Temporaires', ('my_files',), (),
         "Le dossier temporaire du compte, où l'on dépose des fichiers, un dossier ou une adresse avant de les "
         "envoyer : le « + » de son titre ouvre le dépôt, un fichier se lâche aussi sur la section. Rien n'y entre "
         "dans la médiathèque."),
        ('binders', 'Mes classeurs', ('binder', 'project'), ('common:binders', 'Ouvrir la page des classeurs'),
         "Les classeurs du compte : un clic filtre la file, une card ou un classeur s'y dépose."),
        ('mounted_folders', 'Dossiers connectés', ('folder',),
         ('accounts:connections?family=folder', 'Ouvrir la page des connexions'),
         "Les dossiers distants ou du réseau que le compte a connectés, lus à leur place sans copie ; le « + » de "
         "son titre en connecte un."),
        ('app_files', 'Applications', ('access',),
         ('common:apps_catalog', 'Ouvrir la page des applications'),
         "Les entrées et les sorties de chaque application, rangées comme leur file, celles du bac à sable à part. "
         "Le « + » de son titre demande un accès ; il n'est là que s'il en reste à demander."),
        ('media_files', 'Médiathèque', ('media',), ('media_library:index', 'Ouvrir la médiathèque'),
         "Les fichiers gardés du compte, par nature. Un fichier se glisse vers une card ou s'y dépose ; le « + » de "
         "son titre ouvre l'ajout sans quitter la page.")):
    register_brick(UIBrick(key=_key, name=_name, description=_what, adds=_adds, page=_page, tone='' if _page else 'warning',
                           mount=EXPLORER_MOUNT, declarations=('app',)))

# 2026-12-28 (accord de Fabien : « on retrouverait la cohérence de tout ce qui concerne les fichiers, regroupé ») —
# les fichiers, d'où qu'ils viennent, sont les filles d'UNE brique composée.
FILES_BRICK = 'user_files'
_FILE_BRICKS = ('my_files', 'mounted_folders', 'app_files', 'media_files')
register_brick(UIBrick(
    key=FILES_BRICK, name='Mes fichiers',
    description="Tout ce qui range les fichiers du compte : les temporaires, les dossiers connectés, ceux des "
                "applications, la médiathèque. Chaque fille se déplace seule ; le titre de la mère les tire ensemble.",
    mount=EXPLORER_MOUNT, declarations=('app',),
    contains=_FILE_BRICKS, composition={'rows': [{'brick': key} for key in _FILE_BRICKS]}))

register_brick(UIBrick(
    key=EXPLORER_BRICK, name='Explorateur',
    description="Le volet gauche de toute page : les classeurs et les fichiers du compte, une brique par "
                "section. La recherche, en tête, porte sur toutes ; c'est lui qui défile, jamais une section.",
    mount=EXPLORER_MOUNT, declarations=('app',), contains=('binders', FILES_BRICK)))

# 2026-12-25 (accord de Fabien : « une vraie brique, en onglet avec l'explorateur par défaut et déplaçable ») :
# la PALETTE est une brique comme les autres — déplacée, imbriquée, épinglée, mise dans sa fenêtre par les mêmes
# gestes. Elle n'est là que disposition modifiable ; sa place de départ est `volet.left_slots`.
PALETTE_BRICK = 'brick_palette'
register_brick(UIBrick(
    key=PALETTE_BRICK, name='Briques', height='scroll',
    description="La palette des briques : celles qu'on peut poser sur la page, celles qu'on en a retirées, celles "
                "qui y sont. Un clic pose ou retrouve une brique, un glisser la met où l'on veut. Elle s'ouvre avec "
                "la disposition modifiable, en onglet du volet gauche.",
    mount=EXPLORER_MOUNT, declarations=('app',)))

# Les deux autres mères (4.5, 2026-12-24) contiennent ce que `volet.py` range dans leur zone : lu, jamais redit.
register_brick(UIBrick(
    key=CENTRE_BRICK, name='Zone centrale',
    description="Ce que la page porte entre ses volets, l'en-tête et le pied : c'est elle qui défile. Elle prend "
                "la place que les volets lui laissent ; les déplacer ou tirer leur frontière la déplace et la "
                "retaille.",
    mount='base.html', declarations=('app',), contains=tuple(kind for kind, _h in _CENTRE_BRICKS)))

register_brick(UIBrick(
    key=PANEL_BRICK, name='Panneau',
    description="Le volet droit : l'assistant, l'aperçu, les infos, les versions et l'historique de la card "
                "choisie, ses réglages et ses actions, puis ce que la page y ajoute pour se gérer, une brique par "
                "section. C'est lui qui défile.",
    mount='base.html', declarations=('app',), contains=(*(s.brick for s in _PANEL_SLOTS if s.brick), *_PANEL_TOOLS)))

# 2026-12-24 (`WAMA_VOLETS §3-ter`, marche 6 ; décisions de Fabien des 10, 13 et 14/12, `CARD_DESIGN §11.8`)
# — la CARD est une brique COMPOSÉE de ses parts. Une disposition vaut pour toutes les cards d'une file et se
# rend en CSS (`utils/card_layout`, qui dit aussi la classe portant chaque part). Ce qui dit l'élément, son
# état et ses gestes ne se retire pas.
CARD_BRICK = 'card'
for _key, _name, _mount, _kept, _what in (
        ('card_input', 'Entrée', 'common/_queue_entry.html', True,
         "Ce que l'élément reçoit : son nom, sa vignette, les propriétés de son fichier."),
        ('card_settings', 'Réglages', 'common/_card_chips.html', False,
         "Les réglages de l'élément, en pastilles."),
        ('card_output', 'Sortie', 'common/_queue_entry.html', False,
         "Ce que l'élément rend : son résultat, qui grandit au fil du traitement."),
        ('card_state', 'État', 'common/_card_state.html', True,
         "Où en est l'élément : son statut, le temps écoulé et le temps restant."),
        ('card_actions', 'Actions', 'common/_cycle_button.html', True,
         "Les gestes de l'élément : régler, lancer, télécharger, dupliquer, supprimer."),
        ('card_pipeline', 'Étapes', 'common/_card_processes.html', False,
         "Les étapes de l'élément, sur une ligne : chacune se choisit, se règle et se lance."),
        ('card_inputs', "Éléments d'entrée", 'common/_card_preview.html', False,
         "Les fichiers que l'élément a reçus : les revoir, les remplacer, en ajouter, en retirer."),
        ('card_preview', 'Prévisualisation', 'common/_card_preview.html', False,
         "L'aperçu du résultat, ou de l'entrée tant qu'il n'y en a pas.")):
    register_brick(UIBrick(key=_key, name=_name, description=_what, mount=_mount,
                           declarations=('pipeline',) if _key == 'card_pipeline' else ('app',),
                           removable=not _kept))

register_brick(UIBrick(
    key=CARD_BRICK, name='Card',
    description="Un élément de la file, en parts qui s'arrangent comme les briques d'une page : on organise UNE "
                "card, toutes celles de la file suivent. Les densités (Détaillé, Affiné, Compact) sont ses "
                "préréglages.",
    mount='common/_queue_entry.html', declarations=('app',),
    contains=('card_input', 'card_settings', 'card_output', 'card_state', 'card_actions', 'card_pipeline',
              'card_inputs', 'card_preview'),
    # Les poids des sections : ceux de la grille de la card (`wama-card-v3.css`).
    composition={'rows': [{'columns': [{'brick': 'card_input', 'size': 1.25}, {'brick': 'card_settings', 'size': 1.15},
                                       {'brick': 'card_output', 'size': 1.2}, {'brick': 'card_state', 'size': 0.6},
                                       {'brick': 'card_actions', 'size': 1.2}]},
                          {'brick': 'card_pipeline'},
                          {'tabs': [{'brick': 'card_inputs'}, {'brick': 'card_preview'}], 'active': 'card_preview'}]}))

# 2026-12-08 (décision de Fabien : « tout doit être déclaré ») — les derniers propriétaires du
# clavier commun qui prenaient des touches sans les déclarer (`EveryKeyOwnerIsDeclaredTest`). Ceux
# d'une app se déclarent chez elle (le Studio, les lecteurs du Lab : leur `surfaces.py`).
CARD_MENU_SCRIPT = 'common/js/wama-card-menu.js'
register_brick(UIBrick(
    key='card_menu', name='Menu de card',
    description="Le menu d'une card ou d'un lot (clic droit, « … » de la rangée), ses sous-menus, "
                "et l'encart « lecture seule » d'une card reçue : les gestes de l'élément, lus de "
                "ce que l'app déclare. La page de base le charge pour toutes les pages ; au "
                "clavier, une COUCHE : ouvert et le focus dedans, lui seul reçoit les frappes.",
    mount=CARD_MENU_SCRIPT, declarations=('app.processing', 'app.capabilities'),
    shortcuts=(Shortcut(('ArrowUp', 'ArrowDown'), 'entrée précédente / suivante du menu', 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('previous_entry', 'next_entry')),
               Shortcut(('Home', 'End'), 'première / dernière entrée', 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('first_entry', 'last_entry')),
               Shortcut(('ArrowRight',), "ouvrir le sous-menu de l'entrée", 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('open_submenu',)),
               Shortcut(('Enter', 'Space'), "choisir l'entrée", 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('choose', 'choose')),
               Shortcut(('ArrowLeft',), 'refermer le sous-menu', 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('back',)),
               Shortcut(('Escape',), "refermer le sous-menu, sinon le menu — et l'encart « lecture "
                        "seule » d'une card reçue", 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('close',)),
               Shortcut(('Tab',), 'refermer le menu ; la tabulation suit son cours', 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('leave',)),
               Shortcut(('PageUp', 'PageDown'), 'refermer le menu ; la page défile', 'layer',
                        handled_by=CARD_MENU_SCRIPT, names=('scroll_away', 'scroll_away')))))

# 2026-12-23 (proposition acceptée par Fabien) — la disposition SANS souris : une couche, donc aucune
# touche de plus sur la page. Le module commun (`WamaLayout.edges`) l'inscrit pour tout moteur.
LAYOUT_SCRIPT = 'common/js/wama-layout.js'
PLACE_BUTTON = '.wama-brick-place'
register_brick(UIBrick(
    key='layout_placing', name='Placer une brique au clavier',
    description="Disposition modifiable, le bouton « Placer au clavier » d'un titre prend sa brique, son "
                "bloc, son onglet ou son panneau : les flèches sautent d'une place à la suivante — celles "
                "qu'offre la souris, la pastille les nomme. Une COUCHE du clavier commun, le temps du geste.",
    mount=LAYOUT_SCRIPT, declarations=('app',),
    shortcuts=(Shortcut(('ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'),
                        'viser la place suivante de ce côté (la page défile au besoin)', 'layer',
                        handled_by=LAYOUT_SCRIPT, targets=(PLACE_BUTTON,) * 4,
                        names=('aim_left', 'aim_right', 'aim_up', 'aim_down')),
               Shortcut(('Enter',), 'poser ce qu’on a pris', 'layer',
                        handled_by=LAYOUT_SCRIPT, targets=(PLACE_BUTTON,), names=('place',)),
               Shortcut(('Escape',), 'annuler : rien ne bouge', 'layer',
                        handled_by=LAYOUT_SCRIPT, targets=(PLACE_BUTTON,), names=('cancel',)))))

register_brick(UIBrick(
    key='constellation', name='Constellation',
    height='fill',
    description="Une scène de PROXIMITÉ en 3D (`WAMA_SCENES_3D`) — utilisateurs, licences, "
                "modèles : des étoiles qu'on choisit, filtre et cherche. Sa page à elle.",
    mount='common/constellation.html', found_by='.wc-stage',
    # Celle de toute scène, et celle de la scène qui garde son adresse (`Scene.page_url_name`).
    routes=('common:scene', 'accounts:user-constellation'),
    shortcuts=(Shortcut(('Escape',), "ne plus choisir d'étoile (même dans la recherche)", 'page',
                        handled_by='common/js/wama-constellation.js'),)))

register_brick(UIBrick(
    key='key_settings', name='Réglage des touches',
    description="Sur la page des briques, la touche qu'un compte donne à une action : une COUCHE du "
                "clavier commun, ouverte tant qu'une touche est attendue — la frappe suivante "
                "devient la touche, aucune brique n'est actionnée.",
    mount='common/ui_bricks.html', found_by='[data-key-settings]', routes=('common:ui_bricks_catalog',),
    shortcuts=(Shortcut(('Escape',), "annuler : l'action garde sa touche", 'layer',
                        handled_by='common/js/wama-key-settings.js'),)))
