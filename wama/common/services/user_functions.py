"""
Les FONCTIONS D'UTILISATEUR — les gestes, un seul lieu (étape 3 de l'ordre de travail de
`WAMA_COLLABORATION §4.8`, 2026-12-08 : le registre `functions` était porté — un propriétaire et une
portée sur sa ligne, `common.UserFunction` — sans aucun geste, ni dans sa page ni pour l'assistant).

Même route que les jeux de données et les skills (`owned_gestures`) :

- une fonction d'utilisateur naît PRIVÉE à son auteur (le manifeste `function` projeté, `binding`
  `user`, `manifests/builtin/function.py`) ;
- elle se PARTAGE par la modale commune (`wama-share.js` : portée, personne nommée) ;
- son auteur, ou un administrateur, la RETIRE (`ownership.remove_row`) ;
- elle ne devient PAS système par une promotion : son propriétaire est obligatoire, une fonction
  système est une fonction du CODE (`FUNCTION_CATALOG`) — un geste de développement
  (`access_requests.promotion_family`, `ROADMAP §29` étape 4). Le geste commun le refuse en le
  disant, et la page ne l'offre pas (`provenance_of` : `can_promote` faux).

Une fonction du CODE n'a pas de ligne ici : elle suit l'app qui la porte (`function_catalog.spec_app`).
"""
from __future__ import annotations

from .owned_gestures import OwnedGestures, Refused


class FunctionRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


def visible_functions(user):
    """Les fonctions d'utilisateur que `user` voit — le filtre commun des catalogues."""
    from wama.common.models import UserFunction
    return UserFunction.objects.catalogue_visible_to(user).select_related(
        'owner', 'scope_org_unit', 'scope_project')


GESTURES = OwnedGestures(visible_functions, "Fonction inconnue.", FunctionRefused)
_row, share, delete, promote = GESTURES.row, GESTURES.share, GESTURES.delete, GESTURES.promote


def as_dict(row, user) -> dict:
    """La fonction telle que le catalogue la lit (`to_dict`, la forme d'un `FunctionSpec`), avec sa
    ligne (`pk`), sa provenance et ses gestes (`ownership.provenance_of`)."""
    from wama.common.manifests.ownership import provenance_of
    return {**row.to_dict(), 'pk': row.pk, **provenance_of(row, user)}
