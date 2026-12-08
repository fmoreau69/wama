"""
Le PLAN d'une card — les réglages qu'on y pose à PLUSIEURS valeurs, et les cards VARIATIONS qui en
naissent (`WAMA_QUALITE §10.12.1`, décisions de Fabien du 2026-12-08 ; domicile visé : `ROUTE §10.7`,
les familles de cards).

LE VOCABULAIRE, celui du plan d'expérience du monde Data (`WAMA_DATA_WORLD §13.3`) : un réglage
marqué FACTEUR peut prendre plusieurs valeurs — ses NIVEAUX — dans le plan d'une card ; chaque
combinaison de niveaux donne une card de relation `variation`, sous la card source. Un essai de labo
où un ou plusieurs paramètres changent d'un essai à l'autre est le même objet (Fabien). L'écran dit
« plusieurs valeurs », jamais le mot.

QUI PEUT ÊTRE UN FACTEUR. Un réglage que le schéma déclare `factor` (`Param.factor`) ET qu'un
process du pipeline de l'app accepte comme tel (`ProcessSpec.factors`) — les deux moitiés, sinon
aucun plan n'est proposé : on ne promet jamais une comparaison qu'aucun process ne jouerait. Pour UNE
card, seuls comptent les process de son DOMAINE (`ProcessSpec.domains`), comme pour les pistes de
réglages (`setting_tracks._honoured`, la même forme). Aucun nom d'app ni de réglage n'est écrit ici.

⏳ Marche 1, la suite : la table des niveaux par card (D-b), la naissance des variations, le
lancement d'une source qui porte un plan, la fin d'une famille.
"""
from __future__ import annotations


def _app_of(item_or_app) -> str:
    return item_or_app if isinstance(item_or_app, str) else item_or_app._meta.app_label


def factors(item_or_app) -> tuple:
    """Les réglages qui peuvent être des FACTEURS du plan — dans une app (son nom), ou sur une card
    (l'élément : seuls les process de son domaine comptent) : déclarés `factor` au schéma ET
    acceptés par un process du pipeline. Dans l'ordre du schéma (celui de la ⚙). `()` sans aucun."""
    from wama.common.services.process_pipeline import AppPipeline, app_pipeline
    from wama.common.utils.param_schema import _pget, declared_param_schemas
    app = _app_of(item_or_app)
    pipeline = app_pipeline(app)
    if pipeline is None:
        return ()
    item = None if isinstance(item_or_app, str) else item_or_app
    accepted = set()
    for spec in pipeline.specs:
        if spec.factors and (item is None or AppPipeline.in_domain(spec, item)):
            accepted.update(spec.factors)
    if not accepted:
        return ()
    out = []
    for schema in ((declared_param_schemas(app) or {}).get('schemas') or {}).values():
        for param in schema:
            name = _pget(param, 'name')
            if _pget(param, 'factor') and name in accepted and name not in out:
                out.append(name)
    return tuple(out)
