"""
Les THÈMES DE CHARTE d'un compte — les gestes, un seul lieu (écart 3 de `WAMA_COLLABORATION §4.8`,
2026-12-07 : ils étaient écrits dans la vue du Profil, non déclarés au registre `themes`, que
l'assistant n'atteignait donc pas).

Même route que les skills de prompt (`services/user_skills`) et les prononciations : un thème tiré
d'une charte (`common.UserTheme`, `ROADMAP §28` étape 7) naît PRIVÉ à son auteur ; il se PARTAGE
par la modale commune (`sharing.partager`, personne comprise) ; son auteur, ou un administrateur, le
retire (`ownership.remove_row`) ; un ADMINISTRATEUR seul le rend SYSTÈME (`ownership.promote_element`).
Un thème qu'on voit se CHOISIT sans copie (`themes.charter_choices`) : le choix du compte passe
devant le défaut de l'instance (`themes.theme_choice`).
"""
from __future__ import annotations


class ThemeRefused(Exception):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def _row(user, pk):
    from wama.common.themes import charter_themes
    row = charter_themes(user).filter(pk=pk if str(pk).isdigit() else -1).first()
    if row is None:
        raise ThemeRefused('Thème inconnu.', status=404)
    return row


def share(user, pk, scope: str):
    """La portée, par le service commun — qui revérifie que `user` est le propriétaire."""
    from wama.common.services.sharing import RefusDePartage, share_scope
    row = _row(user, pk)
    try:
        return share_scope(user, row, scope)
    except RefusDePartage as exc:
        raise ThemeRefused(str(exc), status=403)


def delete(user, pk):
    """Son auteur, ou un administrateur — le retrait de toute famille (`ownership.remove_row`). Qui
    l'avait choisi retombe sur sa couleur d'accent (`themes.theme_charter`)."""
    from wama.common.manifests.ownership import remove_row
    try:
        remove_row(user, _row(user, pk))
    except PermissionError as exc:
        raise ThemeRefused(str(exc), status=403)


def promote(user, pk):
    """Le rend SYSTÈME — un administrateur seul (décision b du `ROADMAP §29`) : sans propriétaire,
    public, l'auteur gardé pour l'attribution ; la demande en attente est accordée."""
    from wama.common.manifests.ownership import promote_element
    row = _row(user, pk)
    try:
        return promote_element(user, row)
    except PermissionError as exc:
        raise ThemeRefused(str(exc), status=403)
    except ValueError as exc:
        raise ThemeRefused(str(exc))


def as_dict(row, user) -> dict:
    """Ce qu'une page montre d'un thème de charte : ses graines, la couleur qu'il donne réellement
    (le générateur l'ajuste au contraste), sa valeur de choix (`charter:<pk>`), sa provenance et
    ses gestes (`ownership.provenance_of`)."""
    from wama.common.manifests.ownership import provenance_of
    from wama.common.theme_generator import generate
    from wama.common.themes import CHARTER_PREFIX
    return {'value': f'{CHARTER_PREFIX}{row.pk}', 'pk': row.pk, 'name': row.name,
            'key': f'custom-{row.base}', 'base': row.base, 'accent': row.accent,
            'font': row.font, 'obtained': generate(row.base, row.accent)['--wama-accent-text'],
            **provenance_of(row, user)}
