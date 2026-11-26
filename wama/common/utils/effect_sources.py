"""
Ce qu'un CURSEUR ÉCRIT dans les réglages d'un élément — `Param.effect_source`, côté serveur.

Un curseur d'intention (`type='intent'`) qui déclare `effect_source` ne fait pas que tracer une
position : il ÉCRIT des réglages (le converter : qualité JPEG, CRF, vitesse x264, débit…). La
déclinaison d'une position en réglages est propre à l'app qui la possède (sa table) ; tout le reste
est commun, et lit ce registre :
  • la NAISSANCE d'un élément (`user_settings.new_element_settings`) : la position de naissance
    s'étale dans la couche préréglage de la cascade, sous ce que l'auteur pose ou retient ;
  • la MÉMOIRE du volet (`user_settings.save_panel_settings`) : ce que le curseur a écrit n'est pas
    un geste, il n'est pas retenu ;
  • la NOTE sous le curseur (`WamaParams`, route `common:intent_effect`) : ce que la position pose.

Né le 2026-11-26 de la revérification du curseur à la naissance (`1f451d92c`) : tout cela vivait
dans les vues du converter, et la jumelle GÉNÉRÉE n'en recevait rien (`ROADMAP §31.7`). Une app
inscrit sa source dans son `AppConfig.ready()` ; le registre ne connaît jamais ses producteurs.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: `{clé: déclinaison}` — `déclinaison(porteurs, position) -> {réglage: valeur}`. `porteurs` : ce
#: que l'élément porte et dont l'effet dépend (sa nature, p. ex. `{'media_type': 'video'}`).
_SOURCES: dict = {}


def register_effect_source(key: str, resolve) -> None:
    """Inscrit la déclinaison de la source `key` (celle que déclare `Param.effect_source`)."""
    _SOURCES[key] = resolve


def source_effect(key: str, carriers: dict, position) -> dict:
    """Les réglages qu'écrit la position `position` d'un curseur de source `key` — `{}` pour une
    source inconnue, une position vide, ou des porteurs pour qui le curseur n'écrit rien. Une
    déclinaison en échec ne casse jamais une naissance : elle n'écrit rien, et le journal le dit."""
    resolve = _SOURCES.get(key or '')
    if resolve is None or position in (None, ''):
        return {}
    try:
        return dict(resolve(dict(carriers or {}), position) or {})
    except Exception:
        logger.warning('[effect_sources] déclinaison %r en échec', key, exc_info=True)
        return {}


def schema_effects(params, values: dict, carriers: dict = None) -> dict:
    """Ce qu'écrivent, ensemble, les curseurs de `params` qui déclarent une source, chacun à sa
    position dans `values` — `{}` quand aucun n'en déclare (le cas de toutes les apps sauf celles
    dont un curseur écrit). `carriers` : les porteurs, complétés par `values`."""
    from wama.common.utils.param_schema import _pget
    seen = {**(values or {}), **(carriers or {})}
    out = {}
    for p in params or ():
        source = _pget(p, 'effect_source')
        if source and _pget(p, 'type') == 'intent':
            out.update(source_effect(source, seen, (values or {}).get(_pget(p, 'name'))))
    return out
