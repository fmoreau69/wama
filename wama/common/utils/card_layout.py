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
    'card_inputs': '.wcv3-inputs',
    'card_preview': '.wama-card-preview',
}
#: Les deux parts qui partagent une place, en onglets (2026-12-31, `CARD_DESIGN` « La card d'entrée imbriquée ») :
#: le seul groupe d'onglets d'une card, et la boîte qui le porte dans le gabarit (`_card_preview.html`).
CARD_TABS = ('card_inputs', 'card_preview')
TABS_BOX = '.wcv3-view'
#: Ce que chaque densité ne montre pas : le départ d'un agencement fait depuis elle.
#: « Adaptatif » n'en cache aucune d'office : il choisit entre les trois autres, card par card.
DENSITY_HIDES = {'v3': (), 'v3np': CARD_TABS, 'v2': ('card_pipeline', *CARD_TABS), 'auto': ()}
#: Les gestes qu'une card sait rendre : pas d'épinglage — ses parts restent dans la card.
CARD_GESTURES = ('nest', 'unnest', 'shift', 'resize', 'collapse', 'expand')
#: px : au-delà, l'agencement s'applique ; en deçà la card garde ses paliers étroits (`wama-card-v3.css`).
WIDE_ABOVE = 760
#: px : en deçà ses parts sont l'une sous l'autre, dans l'ordre choisi (les mêmes paliers que la feuille).
NARROW_BELOW = 430

_SCOPE = f'[data-card-design="{OWN_DESIGN}"] .wama-card'
_HOST = f'{_SCOPE} > :has(> .wcv3)'
#: Le bas d'une card mère : ses étapes se placent comme celles de toute card, « Voir les N cards » reste au pied.
_LOT_TAIL = f'{_HOST} > .wama-batch-tail'


def card_tree(layout: dict) -> dict:
    """L'arbre des parts d'une disposition gardée (`{'rows': [part, …]}`) : UNE card, donc une seule
    composition. Une part que le geste a sortie de tout (un panneau à elle) y est une ligne, à la place que la
    disposition lui donne ; un groupe d'onglets autre que `CARD_TABS`, que la card ne porte pas, se lit l'un sous
    l'autre."""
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
        if set(nest_ids(node)) == set(CARD_TABS) and 'tabs' in node:
            return {'tabs': [{'brick': key, 'size': 1.0} for key in nest_ids(node)], 'size': node.get('size', 1.0),
                    'active': node.get('active') or CARD_TABS[-1]}
        way = 'columns' if 'columns' in node else 'rows'
        return {way: [plain(kid) for kid in node.get('tabs') or node[way]], 'size': node.get('size', 1.0)}

    parts = [plain(node) for node in sorted(panels, key=rank)]
    return {'rows': [kid for part in parts for kid in (part.get('rows') or [part])]}


def with_inputs(layout: dict) -> dict:
    """La disposition `layout`, avec la part « Éléments d'entrée » quand elle a été gardée AVANT qu'elle n'existe
    (2026-12-31) : en onglet de la prévisualisation, et retirée avec elle. Une disposition gardée depuis la nomme."""
    from wama.common.surfaces import nest_ids
    inputs, preview = CARD_TABS
    nests = layout.get('nests') or {}
    named = {i for node in nests.values() for i in nest_ids(node)}
    if preview not in named or inputs in named or inputs in (layout.get('slots') or {}):
        return layout

    def joined(node):
        if node.get('brick') == preview:
            return {'tabs': [{'brick': inputs, 'size': 1.0}, {'brick': preview, 'size': 1.0}], 'active': preview,
                    'size': node.get('size', 1.0)}
        way = next((d for d in ('rows', 'columns', 'tabs') if d in node), None)
        return {**node, way: [joined(kid) for kid in node[way]]} if way else node

    removed = list(layout.get('removed') or ())
    if preview in removed and inputs not in removed:
        removed.append(inputs)
    trees = {nest_ids(tree)[0]: tree for tree in map(joined, nests.values())}
    return {**layout, 'nests': trees, 'removed': removed}


def canonical(declared, layout: dict) -> dict:
    """La disposition `layout` de la card, sous sa forme unique : UNE composition, toutes ses parts dedans — une
    part n'a pas de panneau à elle, ni d'épingle. Ce que garde l'écriture (`volet.keep_layout`)."""
    from wama.common.surfaces import clean_layout, nest_ids
    tree = card_tree(layout)
    return clean_layout(declared, {**layout, 'slots': None, 'docked': {}, 'tabs': {}, 'side_panels': {},
                                   'nests': {nest_ids(tree)[0]: tree}})


def _without(node: dict, hidden) -> dict | None:
    """L'arbre sans les parts `hidden` ; None quand il n'en reste rien."""
    if 'brick' in node:
        return None if node['brick'] in hidden else node
    way = next(d for d in ('columns', 'tabs', 'rows') if d in node)
    kids = [kid for kid in (_without(child, hidden) for child in node[way]) if kid]
    if way == 'tabs' and len(kids) == 1:                 # un onglet seul n'en est plus un
        return {**kids[0], 'size': node.get('size', 1.0)}
    return {way: kids, 'size': node.get('size', 1.0)} if kids else None


def _depth(node: dict) -> int:
    """Les rangées qu'une part demande : la somme de ses parts l'une sous l'autre, la plus haute de celles côte
    à côte."""
    if 'brick' in node or 'tabs' in node:
        return 1
    if 'columns' in node:
        return max(_depth(kid) for kid in node['columns'])
    return sum(_depth(kid) for kid in node['rows'])


def _boxes(node: dict, left: float, right: float, top: int, height: int) -> list:
    """`[(part, gauche, droite, rangée, rangées)]` : les parts posées dans un rectangle, `left` et `right` en
    fractions de la largeur ; `TABS_BOX` pour les deux qui partagent une place. La dernière d'une colonne prend les
    rangées qui restent."""
    if 'tabs' in node:
        return [(TABS_BOX, left, right, top, height)]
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
    shown = _without(tree, removed)
    together = _holds_tabs(shown)
    if not together:                                # chacune à sa place : plus de barre d'onglets, les deux se voient
        rules.append(f'{_HOST} > {TABS_BOX} {{ display: contents; }} {_SCOPE} .wcv3-tabs {{ display: none; }}')
        rules += [f'{_SCOPE} {CARD_PARTS[key]}:not(:empty) {{ display: block !important; }}'
                  for key in CARD_TABS if key not in removed]
        if 'card_inputs' not in removed:            # vide, il se remplit quand il vient à l'écran : il lui faut un corps
            rules.append(f'{_SCOPE} {CARD_PARTS["card_inputs"]} {{ display: block !important; min-height: 1.5rem; }}')
    for key in folded:
        rules.append(f'{_SCOPE} {CARD_PARTS[key]} > :not(.wcv3-lbl) {{ display: none !important; }}')
        if key in CARD_TABS and not together:       # les parts sans étiquette : leur nom, tiré du registre
            rules.append(f'{_SCOPE} {CARD_PARTS[key]}::before {{ content: "{BRICKS[key].name}"; '
                         'font-size: .62rem; text-transform: uppercase; letter-spacing: .06em; '
                         'color: var(--wama-text-label); }')
    order = ' '.join(f'{_HOST} {CARD_PARTS[key]} {{ order: {rank}; }}'
                     for rank, key in enumerate(nest_ids(tree), 1))
    if together:
        order += f' {_HOST} > {TABS_BOX} {{ order: {min(nest_ids(tree).index(key) for key in CARD_TABS) + 1}; }}'
    # Une seule colonne pour TOUTES les parts : l'aperçu vit à côté de `.wcv3`, pas dedans.
    rules.append(f'@container (max-width: {NARROW_BELOW}px) {{ {_HOST} {{ display: flex; flex-direction: column; '
                 f'row-gap: .35rem; }} {_HOST} > .wcv3 {{ display: contents; }} {order} '
                 f'{_HOST} > .wcv3 > :is(.wcv3-bar, .wcv3-bar-cell) {{ order: {len(CARD_PARTS) + 1}; }} '
                 f'{_LOT_TAIL} {{ display: contents; }} '
                 f'{_LOT_TAIL} > .wama-foot-toggle {{ order: {len(CARD_PARTS) + 1}; align-self: flex-end; }} }}')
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
            'margin-top: .45rem; }',
            f'{_LOT_TAIL} {{ display: contents; }}',
            f'{_LOT_TAIL} > .wama-foot-toggle {{ grid-area: {last} / 1 / {last + 1} / -1; justify-self: end; }}']
    for key, left, right, row, rows in boxes:
        a, b = cuts.index(left) + 1, cuts.index(right) + 1
        side = ('border-left: none; padding-left: 0;' if a == 1 else
                'border-left: 1px solid var(--wama-border-subtle); padding-left: .55rem;')
        wide.append(f'{_HOST} {CARD_PARTS.get(key, key)} {{ grid-area: {first + row} / {a} / {first + row + rows} / {b} '
                    f'!important; min-width: 0; margin-top: {".45rem" if row else "0"}; {side} '
                    f'padding-right: {"0" if b == len(cuts) else ".55rem"}; }}')
    rules.append(f'@container (width > {WIDE_ABOVE}px) {{ {" ".join(wide)} }}')
    return '\n'.join(rules)


def _holds_tabs(node: dict) -> bool:
    return 'tabs' in node or any(_holds_tabs(kid) for way in ('rows', 'columns') for kid in node.get(way) or ())


def reading(user) -> dict:
    """Ce qui décide des cards de `user` : `density` (celle de son profil), `layout` (l'agencement lu), `arranged`
    (`stored`, `chosen`, `validated` ou '' : d'où il vient) et `own`, vrai quand c'est lui qui se montre — ni un
    défaut validé pour tous, ni un agencement gardé, ne passe devant une densité choisie."""
    from wama.common.utils.volet import DENSITY_FIRST, LAYOUT_SETTING, layout_of, read_layout_settings
    default = _density_field().default
    density = getattr(getattr(user, 'profile', None), 'card_design', None) or default
    stored, choice, first = read_layout_settings(user, CARD_PAGE, LAYOUT_SETTING, CARD_PAGE, DENSITY_FIRST)
    layout = layout_of(user, CARD_PAGE, read=(stored, choice))
    arranged = next((source for source in ('stored', 'chosen', 'validated') if layout.get(source)), '')
    return {'density': density, 'layout': layout, 'arranged': arranged,
            'own': bool(arranged) and not first and (arranged != 'validated' or density == default)}


def default_density() -> str:
    return _density_field().default


def starting_layout(user) -> dict:
    """D'où part un geste sur les cards de `user`, à l'écran (`starting`, `wama-card-layout.js`) comme par
    l'assistant : l'agencement qu'il garde ou qu'il a choisi ; à défaut la card de sa DENSITÉ, ses parts masquées
    dites retirées — sinon le premier geste les ferait réapparaître."""
    from wama.common.utils.volet import declaration, declared_layout_of
    found = reading(user)
    if found['own'] or found['arranged'] in ('stored', 'chosen'):
        return with_inputs(found['layout'])
    return {**declared_layout_of(declaration(CARD_PAGE)), 'removed': list(DENSITY_HIDES.get(found['density'], ()))}


def always_kept(user) -> bool:
    """Un agencement de cards égal au défaut se garde-t-il ? Oui pour un compte d'une autre densité que celle par
    défaut : oublié, sa densité reviendrait, pas ce qu'il vient de ranger."""
    return getattr(getattr(user, 'profile', None), 'card_design', None) not in (None, _density_field().default)


def card_state(user, page: str | None = None, seen: dict | None = None) -> dict:
    """Ce que la page d'une file lit de ses cards : `design` — la densité du compte, ou `OWN_DESIGN` quand son
    agencement s'applique —, `arranged`, sa feuille `css`, et dans `config` ce que lisent ses gestes
    (`wama-card-layout.js`). `page` : la page qui les montre, dont le niveau (`volet.lets_arrange`) dit ce qu'elle
    laisse faire de ses cards (`may`). `seen` : une autre lecture que celle du compte (la forme de `reading`), celle
    d'une app publiée. Un visiteur n'a que sa densité : il ne range rien."""
    from django.urls import reverse

    from wama.common.surfaces import BRICKS, CARD_BRICK, brick_limits
    from wama.common.utils.volet import declaration, declared_layout_of, layout_mark, lets_arrange
    if not getattr(user, 'is_authenticated', False):
        return {'design': _density_field().default, 'arranged': '', 'css': '', 'config': {}}
    found = seen or reading(user)
    layout, arranged = with_inputs(found['layout']), found['arranged']
    config = {
        'design': OWN_DESIGN if found['own'] else found['density'], 'density': found['density'], 'arranged': arranged,
        'mark': layout_mark(found['layout']),              # de ce qui est GARDÉ, tel quel
        'tabs': list(CARD_TABS), 'tree': card_tree(layout), 'removed': list(layout.get('removed') or []),
        'collapsed': dict(layout.get('collapsed') or {}),
        'declared_tree': card_tree(declared_layout_of(declaration(CARD_PAGE))),
        'hides': {key: list(parts) for key, parts in DENSITY_HIDES.items()},
        'wide_above': WIDE_ABOVE, 'narrow_below': NARROW_BELOW,
        'url': reverse('common:panel_layout', args=[CARD_PAGE]), 'reset_url': reverse('common:brick_layouts_reset'),
        'parts': [{'id': key, 'name': BRICKS[key].name, 'selector': CARD_PARTS[key], **brick_limits(key)}
                  for key in BRICKS[CARD_BRICK].contains]}
    if page is not None:
        shows = declaration(page)
        config['may'] = {level: lets_arrange(shows, level) for level in ('resize', 'move', 'all')}
    return {'design': config['design'], 'arranged': arranged, 'css': card_css(layout) if arranged else '',
            'config': config}


def prefer_density(user, on: bool) -> None:
    """`user` choisit une DENSITÉ (`on`) ou son agencement, dans le sélecteur de la file. Rien ne se perd :
    l'agencement reste gardé, la densité passe devant (`DENSITY_FIRST`)."""
    from wama.common.utils.user_settings import clear_user_app_settings, save_user_app_settings
    from wama.common.utils.volet import DENSITY_FIRST
    if on and reading(user)['arranged']:
        save_user_app_settings(user, CARD_PAGE, {DENSITY_FIRST: True})
    else:
        clear_user_app_settings(user, CARD_PAGE, [DENSITY_FIRST])


def save_density(profile, value: str) -> str:
    """La densité que `profile` choisit pour ses files, ou `OWN_DESIGN` (son agencement passe devant) : le geste du
    menu et l'outil de l'assistant. Lève `ValueError` sur une valeur non déclarée ; rend la densité du profil."""
    if value not in (*dict(type(profile).CARD_DESIGNS), OWN_DESIGN):
        raise ValueError(f"Design inconnu : '{value}'")
    prefer_density(profile.user, value != OWN_DESIGN)
    if value != OWN_DESIGN and profile.card_design != value:
        profile.card_design = value
        profile.save(update_fields=['card_design'])
    return profile.card_design


def _density_field():
    from wama.accounts.models import UserProfile
    return UserProfile._meta.get_field('card_design')
