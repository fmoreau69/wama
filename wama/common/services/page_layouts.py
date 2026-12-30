"""Les AGENCEMENTS de page (`WAMA_VOLETS §3-ter`) — décidés le 2026-12-06 par Fabien : le niveau
PAGE, tout compte propose, un administrateur valide ; nommés « agencements » le même jour, après
l'avis du concile (le mot « interface » reste à l'interface d'une APPLICATION, non construite).
Les gestes de la famille `page_layouts` (`registries_builtin`) : ceux de toute famille à auteur —
partager, retirer, rendre système (`ROADMAP §29`) —, et ceux qui lui sont propres : PROPOSER et
ADOPTER.

L'agencement d'un compte pour une page est ce que SA page montre : la disposition qu'il garde
(`UserAppSetting`, `volet.keep_layout`). Il ne devient une LIGNE (`PageLayout`) que pour sortir de
son compte — partagé, ou proposé par défaut —, et cette ligne se tire alors de la page telle
qu'elle est (`_publish`) : on ne partage ni ne propose une copie oubliée. Validé, un agencement
devient le défaut de la page pour qui ne l'a pas disposée (`volet.default_layout`) ; une page
qu'un compte a disposée n'est jamais écrasée, et ce compte est prévenu (`after_promotion`)."""
from __future__ import annotations

from .owned_gestures import OwnedGestures, Refused


#: Ce qu'on dit à qui vient de proposer — la page (`panel_views.page_layout_propose`) comme
#: l'assistant (`tool_api.propose_page_layout`).
PROPOSED = ("Proposé : les administrateurs sont prévenus. Validé, il deviendra l'agencement par "
            "défaut de la page.")
#: … et à qui vient de CHOISIR un agencement (« Adopter » jusqu'au 2026-12-08).
ADOPTED = ("Agencement choisi : la page le montre à son prochain chargement, et le suit s'il "
           "change.")


class LayoutRefused(Refused):
    """Un geste refusé, avec le code HTTP que la vue rend (`owned_gestures.Refused`)."""


def visible_layouts(user):
    from wama.common.models import PageLayout, catalogue_visible_q
    return PageLayout.objects.filter(catalogue_visible_q(user, owner_field='owner',
                                                         model=PageLayout))


#: Les gestes communs (`owned_gestures`) : retirer — un agencement SYSTÈME retiré, la page reprend le
#: précédent validé, sinon sa disposition déclarée ; la page de son auteur garde ce qu'elle montre,
#: seule la ligne part —, rendre système (un administrateur). Partager tire d'abord la ligne (`share`).
GESTURES = OwnedGestures(visible_layouts, "Agencement inconnu.", LayoutRefused)
_row, delete, promote = GESTURES.row, GESTURES.delete, GESTURES.promote


def mine(user, page: str):
    """La ligne que `user` a tirée de la page `page` (partagée ou proposée), ou None."""
    from wama.common.models import PageLayout
    return PageLayout.objects.filter(owner=user, page=page).order_by('-updated_at').first()


def _home(page: str, user=None) -> dict:
    from wama.common.utils.volet import layout_home
    home = layout_home(page, user)
    if home is None:
        raise LayoutRefused("Page inconnue.", status=404)
    return home


def _live(user, page: str):
    """`(home, layout)` : l'agencement que `user` a donné à la page `page`, FIGÉ — `layout` None
    quand sa page garde le défaut (rien de disposé, ou rien qui change le défaut une fois figé : le
    cadenas ouvert compte pour une page disposée, pas pour un agencement)."""
    from wama.common.utils.volet import kept_unless_default
    home = _home(page, user)
    layout = {k: v for k, v in home['layout']().items() if k not in ('stored', 'validated')}
    if layout.pop('chosen', None):
        return home, None        # un agencement CHOISI est celui d'un autre : sa page n'en a pas
    layout['frozen'] = True
    return home, (layout if kept_unless_default(home['page'], home['declaration'], layout) else None)


def _publish(user, page: str):
    """La ligne de l'agencement de `user` pour la page `page`, telle que SA page le montre — créée
    ou mise à jour (une demande en attente vise alors l'agencement du moment) ; sa page rétablie,
    la ligne qu'il en avait tirée, telle qu'elle est. Refusé quand il n'y a ni l'un ni l'autre."""
    from wama.common.models import PageLayout
    from wama.common.utils.volet import page_identity
    home, layout = _live(user, page)
    page = home['page']
    row = mine(user, page)
    if layout is None:
        if row is None:
            if home['layout']().get('chosen'):
                raise LayoutRefused("Cette page suit un agencement choisi, qui n'est pas le vôtre : "
                                    "rien à partager ni à proposer.")
            raise LayoutRefused("Cette page garde son agencement par défaut : rien à partager ni à "
                                "proposer.")
        return row
    name = f"Agencement de {page_identity(home)['label']}"
    if row is None:
        return PageLayout.objects.create(owner=user, page=page, name=name, layout=layout)
    if (row.name, row.layout) != (name, layout):
        row.name, row.layout = name, layout
        row.save(update_fields=['name', 'layout', 'updated_at'])
    return row


def propose(user, page: str):
    """« Proposer par défaut » : l'agencement que `user` a donné à la page `page` (`_publish`), et
    sa promotion demandée aux administrateurs par la route commune
    (`access_requests.request_promotion`). Rend `(ligne, demande)`."""
    from wama.common.services.access_requests import AccessRequestRefused, request_promotion
    row = _publish(user, page)
    try:
        return row, request_promotion(user, row)
    except AccessRequestRefused as exc:
        raise LayoutRefused(str(exc))


def share_page(user, page: str, scope: str):
    """« Partager » l'agencement que `user` a donné à la page `page` (`_publish`), à la portée
    `scope` (`sharing.scope_choices`) — l'outil de l'assistant (`tool_api.share_page_layout`)."""
    return share(user, _publish(user, page).pk, scope)


def prepare_share(user, key: str):
    """La ligne que la modale de partage commune vise (`wama-share.js`, `data-share-prepare`) :
    l'agencement que `user` a donné à la page `key`, tiré de ce qu'elle montre (`_publish`) — on ne
    partage pas une copie oubliée. La seule famille qui tire sa ligne avant de la partager."""
    return _publish(user, key)


def share(user, pk, scope: str):
    """La portée (`sharing.scope_choices`), par le service commun — qui revérifie l'auteur. Son
    auteur partage ce que sa page montre : la ligne en est d'abord tirée (`_publish`)."""
    row = _row(user, pk)
    if row.owner_id == getattr(user, 'pk', None):
        row = _publish(user, row.page)
    return GESTURES.share(user, pk, scope, row=row)


def adopt(user, pk):
    """« Choisir » l'agencement `pk` — partagé avec `user`, validé, ou le sien : sa page le SUIT
    (`volet.choose_layout`, lu par `volet.chosen_layout`). « Adopter » le recopiait dans la page
    (2026-12-06) ; depuis le 2026-12-08 (décision de Fabien, `WAMA_COLLABORATION §4.8`) c'est un
    CHOIX, comme celui d'un thème : modifiée, la source change pour lui ; retirée, la page reprend
    son défaut. L'agencement que `user` avait donné à la page est remplacé — la page le dit avant
    le geste. Rend la ligne."""
    from wama.common.surfaces import clean_layout
    from wama.common.utils.volet import choose_layout
    row = _row(user, pk)
    home = _home(row.page, user)
    try:
        clean_layout(home['declaration'], dict(row.layout or {}, frozen=True))
    except ValueError:
        raise LayoutRefused("Cet agencement ne correspond plus à la page, qui a changé depuis.")
    choose_layout(user, home, row.pk)
    return row


def after_promotion(row, by) -> None:
    """Un agencement vient d'être validé (`ownership.promote_element`, qui appelle ce crochet de la
    famille) : les comptes dont la page passe devant lui (`volet.arrangers_of`) sont PRÉVENUS — sans
    quoi ils ne le verraient jamais ; « Adopter » ou « Rétablir », sur la page « Agencements », le
    leur donne. Leur page n'est jamais touchée."""
    from django.urls import reverse

    from wama.common.utils.notifications import notify_in_app
    from wama.common.utils.volet import arrangers_of, layout_home, page_identity
    home = layout_home(row.page)
    if home is None:
        return
    label = page_identity(home)['label']
    readers = [user for user in arrangers_of(row.page) if user.pk != by.pk]
    if readers:
        notify_in_app(readers, 'page_layout_validated',
                      f"Nouvel agencement par défaut : {label}",
                      body="Votre agencement de cette page passe devant. « Choisir » ou « Rétablir », "
                           "sur la page « Agencements », vous donne le nouveau.",
                      url=reverse('common:page_layouts_catalog'))


def cards(user) -> list:
    """Les tuiles de la page « Agencements » (Mon atelier) pour `user` — UNE liste, rangée par
    provenance comme les autres familles à auteur (`ownership.PROVENANCE_GROUPS`) :

    - « À moi » : chaque page qu'il a disposée (`volet.arranged_pages`), avec la ligne qu'il en a
      tirée s'il l'a partagée ou proposée (`outdated` : sa page a changé depuis) ; puis ses lignes
      dont la page a été rétablie (`applied` faux : « Adopter » la lui rend) ;
    - « Partagé avec moi » : les agencements qu'on lui partage ;
    - « Système » : les agencements validés, `serving` pour celui qui sert de défaut à sa page.

    Chaque tuile : la page nommée (`volet.page_identity`), ce qu'elle change à la page d'ORIGINE
    (`volet.origin_changes`, une base pour toutes), sa provenance et les gestes que le serveur dit
    permis (`as_dict`, `can_*`)."""
    from wama.common.surfaces import clean_layout
    from wama.common.utils.volet import (arranged_pages, choice_of, layout_home, origin_changes,
                                         page_identity, system_layouts)
    uid = getattr(user, 'pk', None)
    chosen = {}
    rows = list(visible_layouts(user).select_related('owner').order_by('page', '-updated_at'))
    own = {}
    for row in rows:
        if row.owner_id == uid:
            own.setdefault(row.page, row)
    homes, serving = {}, {}

    def home_of(page):
        if page not in homes:
            homes[page] = layout_home(page, user)
            if homes[page] is not None:
                served = system_layouts(page, homes[page]['declaration'])
                serving[page] = served[0]['validated'] if served else None
                chosen[page] = choice_of(user, homes[page])
        return homes[page]

    def same(home, raw, layout):
        try:
            return clean_layout(home['declaration'], dict(raw or {}, frozen=True)) == \
                clean_layout(home['declaration'], dict(layout, frozen=True))
        except ValueError:
            return False

    out = []
    arranged_list = arranged_pages(user)
    # Adopter un agencement REMPLACE celui que le compte a donné à la même page : la tuile le dit.
    arranged_set = {row['page'] for row in arranged_list}
    for arranged in arranged_list:
        page = arranged['page']
        home, row = home_of(page), own.pop(page, None)
        tile = {**arranged, **(as_dict(row, user) if row is not None else _unsaved(user, page)),
                'tile': 'arranged', 'applied': True, 'can_reset': True, 'can_propose': True,
                'can_adopt': False,
                'outdated': row is not None and not same(home, row.layout, arranged['layout'])}
        tile.pop('layout', None)
        out.append(tile)
    for row in rows:
        if row.owner_id == uid and own.get(row.page) is not row:
            continue                  # sa page disposée l'a déjà dite, ou une plus ancienne
        home = home_of(row.page)
        if home is None:
            continue
        own_row = row.owner_id == uid
        is_serving = row.owner_id is None and serving.get(row.page) == row.pk
        # Celui que sa page SUIT (`volet.chosen_layout`) — sauf si une page disposée passe devant.
        is_chosen = chosen.get(row.page) == row.pk and row.page not in arranged_set
        out.append({**as_dict(row, user), 'page': row.page, **page_identity(home),
                    'changes': origin_changes(home, row.layout),
                    'tile': 'saved' if own_row else 'system' if row.owner_id is None else 'shared',
                    'serving': is_serving, 'replaced': row.owner_id is None and not is_serving,
                    'applied': False, 'can_reset': is_chosen, 'can_propose': own_row,
                    'chosen': is_chosen,
                    # Le défaut d'une page que le compte n'a pas agencée, sa page le montre déjà ;
                    # celui qu'il a choisi aussi.
                    'can_adopt': not is_chosen and not (is_serving and row.page not in arranged_set
                                                        and chosen.get(row.page) is None),
                    'outdated': False, 'updated_at': row.updated_at,
                    # Un agencement validé garde son auteur (`ownership.promote_owned_row`).
                    'source_author': (row.source or {}).get('proposed_by', ''),
                    'replaces': row.page in arranged_set})
    return out


def _unsaved(user, page: str) -> dict:
    """Les faits d'une page disposée dont aucune ligne n'est tirée — ceux que la lecture commune
    (`ownership.provenance_of`) dit d'une ligne de son compte, pas encore enregistrée : à lui,
    privée, à partager (la ligne naît au partage) ; rien à supprimer. La forme d'`as_dict`."""
    from wama.common.manifests.ownership import provenance_of
    from wama.common.models import PageLayout
    return {'pk': None, 'name': '', 'pending': False,
            **provenance_of(PageLayout(owner=user, page=page), user), 'can_delete': False,
            'share_prepare': page}


def as_dict(row, user) -> dict:
    """Ce qu'une page montre d'un agencement : sa provenance et ses gestes
    (`ownership.provenance_of`), sa page et si sa promotion attend un administrateur."""
    from wama.common.manifests.ownership import provenance_of
    from wama.common.services.access_requests import pending_promotion
    mine = row.owner_id is not None and row.owner_id == getattr(user, 'pk', None)
    # Partager la sienne la tire d'abord de ce que sa page montre (`prepare_share`).
    return {'pk': row.pk, 'page': row.page, 'name': row.name,
            'pending': pending_promotion(row) is not None, **provenance_of(row, user),
            'share_prepare': row.page if mine else ''}
