"""L'agencement des CARDS d'une file (`WAMA_VOLETS §3-ter`, marche 6 — 2026-12-24).

La card est une brique COMPOSÉE du registre (`surfaces.CARD_BRICK`) : ses parts — Entrée, Réglages,
Sortie, État, Actions, la bande des étapes, l'aperçu — s'arrangent comme les briques d'une page, au même
format (`nests`, `removed`, `collapsed`, `surfaces.clean_layout`) et par les mêmes gestes. Sa disposition se
garde sous la clé de page `CARD_PAGE` (`volet.layout_home`) : la garder, « Par défaut », partager, proposer,
choisir et l'outil de l'assistant sont ceux de toute page.

Contrainte décidée par Fabien (2026-12-14) : un agencement vaut pour TOUTES les cards d'une file et se rend en
CSS, jamais card par card en JS. `card_css` traduit donc l'arbre en UNE feuille de règles, au serveur : la page
la reçoit avec la file, un geste la reçoit en réponse. Aucun gabarit d'app ne sait qu'elle existe : chaque part
s'y désigne par la classe que toutes les cards portent déjà (`CARD_PARTS`).

Une DENSITÉ est un préréglage de cet agencement (même décision) : ce qu'elle ne montre pas est déclaré ici
(`DENSITY_HIDES`), sa feuille reste `wama-card-v3.css`. L'agencement du compte est un choix de plus du même
sélecteur (`OWN_DESIGN`).
"""
from __future__ import annotations

#: La clé de page sous laquelle se garde l'agencement des cards (`volet.layout_home`).
CARD_PAGE = 'card'
#: La valeur du sélecteur de densité pour l'agencement du compte. Pas une densité du profil
#: (`UserProfile.CARD_DESIGNS`) : elle ne s'y enregistre pas.
OWN_DESIGN = 'own'

#: Chaque part de la card et la classe qui la porte dans TOUS les gabarits de card.
CARD_PARTS = {
    'card_input': '.wcv3-sec--input',
    'card_settings': '.wcv3-sec--settings',
    'card_output': '.wcv3-sec--output',
    'card_state': '.wcv3-sec--state',
    'card_actions': '.wcv3-sec--actions',
    'card_pipeline': '.wcv3-processes',
    'card_preview': '.wama-card-preview',
}
#: Ce que chaque densité ne montre pas : le départ d'un agencement fait depuis elle.
DENSITY_HIDES = {'v3': (), 'v3np': ('card_preview',), 'v2': ('card_preview',)}
#: Les gestes qu'une card sait rendre : pas d'onglets ni d'épinglage — ses parts restent dans la card.
CARD_GESTURES = ('nest', 'unnest', 'shift', 'resize', 'collapse', 'expand')
#: px : au-delà, l'agencement s'applique ; en deçà la card garde ses paliers étroits (`wama-card-v3.css`).
WIDE_ABOVE = 760

_SCOPE = f'[data-card-design="{OWN_DESIGN}"] .wama-card'
_HOST = f'{_SCOPE} > :has(> .wcv3)'


def card_tree(layout: dict) -> dict:
    """L'arbre des parts d'une disposition gardée (`{'rows': [part, …]}`) : UNE card, donc une seule
    composition. Une part que le geste a sortie de tout (un panneau à elle) y est une ligne, à la place que la
    disposition lui donne ; un groupe d'onglets, que le CSS ne sait pas rendre, se lit l'un sous l'autre."""
    from wama.common.surfaces import nest_ids
    nests, slots = layout.get('nests') or {}, layout.get('slots') or {}
    order = list(CARD_PARTS)
    inside = {i for node in nests.values() for i in nest_ids(node)}
    panels = [*nests.values(), *({'brick': key, 'size': 1.0} for key in order if key not in inside)]

    def rank(node):
        head = nest_ids(node)[0]
        return (slots.get(head) or {}).get('y', order.index(head)), order.index(head)

    def plain(node):
        if 'brick' in node:
            return {'brick': node['brick'], 'size': node.get('size', 1.0)}
        way = 'columns' if 'columns' in node else 'rows'
        return {way: [plain(kid) for kid in node.get('tabs') or node[way]], 'size': node.get('size', 1.0)}

    parts = [plain(node) for node in sorted(panels, key=rank)]
    return {'rows': [kid for part in parts for kid in (part.get('rows') or [part])]}


def canonical(declared, layout: dict) -> dict:
    """La disposition `layout` de la card, sous sa forme unique : UNE composition, toutes ses parts dedans — une
    part n'a pas de panneau à elle, ni d'onglet, ni d'épingle. Ce que garde l'écriture (`volet.keep_layout`)."""
    from wama.common.surfaces import clean_layout, nest_ids
    tree = card_tree(layout)
    return clean_layout(declared, {**layout, 'slots': None, 'docked': {}, 'tabs': {}, 'side_panels': {},
                                   'nests': {nest_ids(tree)[0]: tree}})


def _without(node: dict, hidden) -> dict | None:
    """L'arbre sans les parts `hidden` ; None quand il n'en reste rien."""
    if 'brick' in node:
        return None if node['brick'] in hidden else node
    way = 'columns' if 'columns' in node else 'rows'
    kids = [kid for kid in (_without(child, hidden) for child in node[way]) if kid]
    return {way: kids, 'size': node.get('size', 1.0)} if kids else None


def _depth(node: dict) -> int:
    """Les rangées qu'une part demande : la somme de ses parts l'une sous l'autre, la plus haute de celles côte
    à côte."""
    if 'brick' in node:
        return 1
    if 'columns' in node:
        return max(_depth(kid) for kid in node['columns'])
    return sum(_depth(kid) for kid in node['rows'])


def _boxes(node: dict, left: float, right: float, top: int, height: int) -> list:
    """`[(part, gauche, droite, rangée, rangées)]` : les parts posées dans un rectangle, `left` et `right` en
    fractions de la largeur. La dernière d'une colonne prend les rangées qui restent."""
    if 'brick' in node:
        return [(node['brick'], left, right, top, height)]
    out = []
    if 'columns' in node:
        total = sum(kid['size'] for kid in node['columns'])
        edge = 0.0
        for kid in node['columns']:
            start, edge = edge, edge + kid['size'] / total
            out += _boxes(kid, left + (right - left) * start, left + (right - left) * edge, top, height)
        return out
    bottom = top + height
    for index, kid in enumerate(node['rows']):
        own = bottom - top if index == len(node['rows']) - 1 else _depth(kid)
        out += _boxes(kid, left, right, top, own)
        top += own
    return out


def card_css(layout: dict) -> str:
    """Les règles qui rendent l'agencement `layout` à toutes les cards d'une file. Large : une grille dont les
    colonnes sont les frontières de l'arbre — les mêmes pour toutes les cards, l'alignement qui fait la v3 —, le
    bandeau en tête, la barre de progression au pied. Étroite : les paliers de la card, dans l'ordre choisi.
    Une part retirée l'est à toute largeur ; repliée, il reste son nom."""
    from wama.common.surfaces import BRICKS, nest_ids
    tree, removed = card_tree(layout), [i for i in layout.get('removed') or [] if i in CARD_PARTS]
    folded = [i for i, on in (layout.get('collapsed') or {}).items() if on and i in CARD_PARTS]
    rules = [f'{_SCOPE} {CARD_PARTS[key]} {{ display: none !important; }}' for key in removed]
    for key in folded:
        rules.append(f'{_SCOPE} {CARD_PARTS[key]} > :not(.wcv3-lbl) {{ display: none !important; }}')
    if 'card_preview' in folded:                    # la seule part sans étiquette : son nom, tiré du registre
        rules.append(f'{_SCOPE} {CARD_PARTS["card_preview"]}::before {{ content: "{BRICKS["card_preview"].name}"; '
                     'font-size: .62rem; text-transform: uppercase; letter-spacing: .06em; '
                     'color: var(--wama-text-label); }')
    order = ' '.join(f'{_SCOPE} .wcv3 > {CARD_PARTS[key]} {{ order: {rank}; }}'
                     for rank, key in enumerate(nest_ids(tree), 1))
    rules.append(f'@container (max-width: 430px) {{ {order} {_SCOPE} .wcv3 > :is(.wcv3-bar, .wcv3-bar-cell) '
                 f'{{ order: {len(CARD_PARTS) + 1}; }} }}')
    shown = _without(tree, removed)
    boxes = [(key, round(left, 4), round(right, 4), row, rows)
             for key, left, right, row, rows in _boxes(shown, 0.0, 1.0, 0, _depth(shown))]
    cuts = sorted({edge for box in boxes for edge in box[1:3]})
    tracks = ' '.join(f'minmax(0, {round(b - a, 4)}fr)' for a, b in zip(cuts, cuts[1:]))
    first, last = 3, 3 + _depth(shown)              # 1 : le bandeau ; 2 : l'entrée qui se télécharge
    wide = [f'{_HOST} {{ display: grid; grid-template-columns: {tracks}; }}',
            f'{_HOST} > .wcv3 {{ display: contents; }}',
            f'{_HOST} > .wcv3-head {{ grid-area: 1 / 1 / 2 / -1; }}',
            f'{_HOST} .wcv3-ingest {{ grid-area: 2 / 1 / 3 / -1 !important; }}',
            f'{_HOST} > .wcv3 > :is(.wcv3-bar, .wcv3-bar-cell) {{ grid-area: {last} / 1 / {last + 1} / -1; '
            'margin-top: .45rem; }']
    for key, left, right, row, rows in boxes:
        a, b = cuts.index(left) + 1, cuts.index(right) + 1
        side = ('border-left: none; padding-left: 0;' if a == 1 else
                'border-left: 1px solid var(--wama-border-subtle); padding-left: .55rem;')
        wide.append(f'{_HOST} {CARD_PARTS[key]} {{ grid-area: {first + row} / {a} / {first + row + rows} / {b} '
                    f'!important; min-width: 0; margin-top: {".45rem" if row else "0"}; {side} '
                    f'padding-right: {"0" if b == len(cuts) else ".55rem"}; }}')
    rules.append(f'@container (width > {WIDE_ABOVE}px) {{ {" ".join(wide)} }}')
    return '\n'.join(rules)


def card_state(user) -> dict:
    """Ce que la page d'une file lit de ses cards : `design` — la densité du compte, ou `OWN_DESIGN` quand son
    agencement s'applique —, `arranged` (`stored`, `chosen`, `validated` ou '' : d'où vient l'agencement), sa
    feuille `css`, et dans `config` ce que lisent ses gestes (`wama-card-layout.js`)."""
    from django.urls import reverse

    from wama.common.surfaces import BRICKS, CARD_BRICK, brick_limits
    from wama.common.utils.user_settings import get_user_app_setting
    from wama.common.utils.volet import DENSITY_FIRST, layout_home
    signed_in = getattr(user, 'is_authenticated', False)
    profile = getattr(user, 'profile', None) if signed_in else None
    field = _density_field()
    density = getattr(profile, 'card_design', None) or field.default
    home = layout_home(CARD_PAGE, user)
    layout, default = home['layout'](), home['default']()
    arranged = next((source for source in ('stored', 'chosen', 'validated') if layout.get(source)), '')
    # Un défaut validé pour tous ne passe pas devant une densité que le compte a choisie.
    chosen_density = bool(signed_in and get_user_app_setting(user, CARD_PAGE, DENSITY_FIRST))
    own = bool(arranged) and not chosen_density and (arranged != 'validated' or density == field.default)
    config = {
        'design': OWN_DESIGN if own else density, 'density': density, 'arranged': arranged,
        'tree': card_tree(layout), 'removed': list(layout.get('removed') or []),
        'collapsed': dict(layout.get('collapsed') or {}),
        # « Par défaut » : un agencement validé se relit du serveur ; sinon la densité, et la card déclarée.
        'default_validated': bool(default.get('validated')), 'default_tree': card_tree(default),
        'hides': {key: list(parts) for key, parts in DENSITY_HIDES.items()}, 'wide_above': WIDE_ABOVE,
        'url': reverse('common:panel_layout', args=[CARD_PAGE]), 'reset_url': reverse('common:brick_layouts_reset'),
        'parts': [{'id': key, 'name': BRICKS[key].name, 'selector': CARD_PARTS[key], **brick_limits(key)}
                  for key in BRICKS[CARD_BRICK].contains]}
    return {'design': config['design'], 'arranged': arranged, 'css': card_css(layout) if arranged else '',
            'config': config}


def prefer_density(user, on: bool) -> None:
    """`user` choisit une DENSITÉ (`on`) ou son agencement, dans le sélecteur de la file. Rien ne se perd :
    l'agencement reste gardé, la densité passe devant (`DENSITY_FIRST`)."""
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    from wama.common.utils.volet import DENSITY_FIRST
    if on and card_state(user)['arranged']:
        save_user_app_settings(user, CARD_PAGE, {DENSITY_FIRST: True})
    else:
        clear_user_app_settings(user, CARD_PAGE, [DENSITY_FIRST])


def _density_field():
    from wama.accounts.models import UserProfile
    return UserProfile._meta.get_field('card_design')
