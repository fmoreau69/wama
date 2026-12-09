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

from .owned_gestures import OwnedGestures, Refused


class ThemeRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


def _charters(user):
    from wama.common.themes import charter_themes
    return charter_themes(user)


#: Les gestes communs (`owned_gestures`) : partager, retirer — qui l'avait choisi retombe sur sa
#: couleur d'accent (`themes.theme_charter`) —, rendre système (un administrateur, décision b du
#: `ROADMAP §29` : sans propriétaire, public, l'auteur gardé pour l'attribution).
GESTURES = OwnedGestures(_charters, 'Thème inconnu.', ThemeRefused)
_row, share, delete, promote = GESTURES.row, GESTURES.share, GESTURES.delete, GESTURES.promote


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
