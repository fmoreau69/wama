"""Les INTERFACES de page d'un compte (`WAMA_VOLETS §3-ter`, décidé le 2026-12-06 par Fabien : le
nom « interface », le niveau PAGE, tout compte propose, un administrateur valide) — les gestes de
la famille `page_interfaces` (`registries_builtin`), ceux de toute famille à auteur : partager,
retirer, rendre système (`ROADMAP §29`), et la PROPOSER, propre à elle.

Proposer = tirer une interface PRIVÉE de la disposition que le compte a donnée à la page, puis en
demander la promotion par la route commune (`access_requests.request_promotion`, les
administrateurs prévenus). Validée, elle devient le défaut de la page pour qui ne l'a pas disposée
(`volet.default_layout`) ; une page qu'un compte a disposée n'est jamais écrasée."""
from __future__ import annotations


class InterfaceRefused(Exception):
    """Un geste refusé, avec le code HTTP que la vue rend (le motif du `PronunciationRefused`)."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def visible_interfaces(user):
    from wama.common.models import PageInterface, catalogue_visible_q
    return PageInterface.objects.filter(catalogue_visible_q(user, owner_field='owner',
                                                            model=PageInterface))


def _row(user, pk):
    row = visible_interfaces(user).filter(pk=pk if str(pk).isdigit() else -1).first()
    if row is None:
        raise InterfaceRefused("Interface inconnue.", status=404)
    return row


def mine(user, page: str):
    """L'interface PRIVÉE que `user` a tirée de la page `page`, ou None."""
    from wama.common.models import PageInterface
    return PageInterface.objects.filter(owner=user, page=page).order_by('-updated_at').first()


def propose(user, page: str):
    """« Proposer comme disposition par défaut » : la disposition que `user` a donnée à la page
    `page` devient son interface (créée, ou mise à jour si elle existe — une demande en attente
    vise alors la disposition du moment), et sa promotion est demandée aux administrateurs. Rend
    `(interface, demande)`. Refusé pour une page que rien ne nomme, ou qu'il n'a pas disposée."""
    from wama.common.models import PageInterface
    from wama.common.services.access_requests import AccessRequestRefused, request_promotion
    from wama.common.utils.volet import arranged_pages, layout_home
    home = layout_home(page, user)
    if home is None:
        raise InterfaceRefused("Page inconnue.", status=404)
    row_of_page = next((row for row in arranged_pages(user) if row['page'] == page), None)
    if row_of_page is None:
        raise InterfaceRefused("Cette page garde sa disposition par défaut : rien à proposer.")
    layout = {k: v for k, v in home['layout']().items() if k not in ('stored', 'interface')}
    layout['frozen'] = True
    name = f"Interface de {row_of_page['label']}"
    row = mine(user, page)
    if row is None:
        row = PageInterface.objects.create(owner=user, page=page, name=name, layout=layout,
                                           source={'proposed_by': user.get_username()})
    else:
        row.name, row.layout = name, layout
        row.save(update_fields=['name', 'layout', 'updated_at'])
    try:
        return row, request_promotion(user, row)
    except AccessRequestRefused as exc:
        raise InterfaceRefused(str(exc))


def share(user, pk, scope: str):
    """La portée (`sharing.scope_choices`), par le service commun — qui revérifie l'auteur."""
    from wama.common.services.sharing import RefusDePartage, share_scope
    row = _row(user, pk)
    try:
        return share_scope(user, row, scope)
    except RefusDePartage as exc:
        raise InterfaceRefused(str(exc), status=403)


def delete(user, pk):
    """Son auteur, ou un administrateur (`ownership.may_remove`) — une interface SYSTÈME retirée,
    la page reprend la précédente validée, sinon sa disposition déclarée."""
    from wama.common.manifests.ownership import may_remove
    row = _row(user, pk)
    if not may_remove(user, row):
        raise InterfaceRefused("Seul son auteur, ou un administrateur, la retire.", status=403)
    row.delete()


def promote(user, pk):
    """La rend SYSTÈME — un administrateur seul (`ownership.promote_element`)."""
    from wama.common.manifests.ownership import promote_element
    row = _row(user, pk)
    try:
        return promote_element(user, row)
    except PermissionError as exc:
        raise InterfaceRefused(str(exc), status=403)
    except ValueError as exc:
        raise InterfaceRefused(str(exc))


def as_dict(row, user) -> dict:
    """Ce qu'une page montre d'une interface : sa provenance et ses gestes
    (`ownership.provenance_of`), sa page et si sa promotion attend un administrateur."""
    from wama.common.manifests.ownership import provenance_of
    from wama.common.services.access_requests import pending_promotion
    return {'pk': row.pk, 'page': row.page, 'name': row.name,
            'pending': pending_promotion(row) is not None, **provenance_of(row, user)}
