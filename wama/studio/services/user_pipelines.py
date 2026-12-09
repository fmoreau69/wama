"""
Les PIPELINES d'un compte — les gestes, un seul lieu (étape 3 de l'ordre de travail de
`WAMA_COLLABORATION §4.8`, 2026-12-08 : `StudioPipeline` disait se partager « par le mécanisme
commun » et n'avait aucun geste de partage ; il n'était dans aucun registre).

Un pipeline enregistré est un objet de TRAVAIL, comme une card (décision de Fabien du 2026-10-19,
`ROADMAP §29` étape 4) : son propriétaire est `user`, il se LIT par `listable_by` — l'administrateur
n'y voit pas tout. Un pipeline SYSTÈME est un pipeline déclaré en code (`register_pipeline_source`),
sans ligne ici. Même route que les autres familles à auteur (`common/services/owned_gestures`) :

- il naît PRIVÉ à son auteur, au Studio (« Sauvegarder ») ; enregistrer un pipeline qu'on vous a
  partagé en fait votre copie (`WAMA_COLLABORATION §3.5`) ;
- il se PARTAGE par la modale commune (`wama-share.js` : portée, personne nommée) ;
- son auteur, ou un administrateur (D4, la règle de toute famille), le RETIRE (`ownership.remove_row` :
  ce qui le visait se clôt, les personnes prévenues) ;
- il ne devient PAS système par une promotion : un pipeline système est déclaré en code.
"""
from __future__ import annotations

from wama.common.services.owned_gestures import OwnedGestures, Refused


class PipelineRefused(Refused):
    """Refus MOTIVÉ — le motif est destiné à l'utilisateur."""


def visible_pipelines(user):
    """Les pipelines enregistrés que `user` peut lister : les siens et ceux qu'on lui partage
    (`listable_by`, la lecture du Studio)."""
    from wama.common.utils.scoping import listable_by

    from ..models import StudioPipeline
    return listable_by(StudioPipeline.objects.select_related('user', 'scope_org_unit', 'scope_project'),
                       user)


GESTURES = OwnedGestures(visible_pipelines, "Pipeline introuvable.", PipelineRefused)
_row, share, delete, promote = GESTURES.row, GESTURES.share, GESTURES.delete, GESTURES.promote


def as_dict(row, user) -> dict:
    """Ce que la page montre d'un pipeline enregistré : son nom, son nombre de nœuds, sa date, ce
    qui l'ouvre au Studio (`?pipeline=<pk>`, la valeur du sélecteur de la barre), sa provenance et
    ses gestes (`ownership.provenance_of`)."""
    from wama.common.manifests.ownership import provenance_of
    return {'pk': row.pk, 'name': row.name, 'nodes': len((row.graph or {}).get('nodes') or []),
            'updated_at': row.updated_at, 'open': str(row.pk), **provenance_of(row, user)}
