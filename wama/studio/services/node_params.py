"""
Studio — le schéma de réglages d'un NŒUD, sous UNE forme (`Param`) quel que soit le nœud.

`WAMA_APP_GENERATION_ROUTE.md §10.6` point 3.3bis (marche R1, 2026-10-12). Jusque-là, un nœud du
Studio recevait ses réglages par TROIS projections vers un format propre au Studio
(`params_spec`), rendues par un TROISIÈME moteur de rendu (`renderNodeParams`) :
  • app      — `generic_runner._node_params_spec` : contexte `item` seul, un curseur devenait un
               champ texte, un interrupteur un select Oui/Non ; conditions, groupes, aides,
               bornes par capacité et formats d'affichage PERDUS ;
  • fonction — `studio/views.function_node_params_specs` : la description en guise de libellé,
               chaque nombre en champ texte, bornes ignorées à la coercition ;
  • intégré  — des listes écrites à la main dans `studio/views.api_run_options`.

Désormais un nœud EXPOSE son schéma `Param`, et le Studio le rend par `WamaParams` — la modale ⚙
d'une card, le volet et l'inspecteur du Studio rendent le MÊME champ, avec les mêmes bornes,
depuis la même déclaration :
  • app      — son schéma d'app ENTIER (`schema_for_app`, rendu au contexte `item` : un nœud est
               un élément) et ses groupes (`groups_for_app`), plus les réglages propres au nœud
               que l'app DÉCLARE au runner (`extra_params_spec`, déjà sous forme `Param`) ;
  • fonction — le pont `ParamSpec → Param` (`FunctionSpec.param_schema`) ; une fonction
               rattachée à une app reçoit en tête les arguments OBLIGATOIRES de sa tâche
               (`app_function_job_kwargs`, par introspection) ;
  • intégré  — le registre commun des nœuds intégrés (`manifests/builtin/pipeline.BuiltinNode`).

✅ R2 (même point, 2026-10-18) : un nœud intégré est déclaré UNE fois, par son monde — palette,
rôle, réglages et exécuteur lus au même registre. Ses réglages vivaient ici, et les nœuds du monde
Data y citaient `wama_data` (défaut daté du 2026-10-11) : ils sont partis chez leur monde.
"""
from __future__ import annotations

from wama.common.utils.param_schema import Param, schema_to_dicts


def builtin_node_ids() -> tuple:
    """Les nœuds INTÉGRÉS (cards d'entrée et de sortie) de tous les mondes — le registre commun
    (`manifests/builtin/pipeline.builtin_nodes`, R2 du 2026-10-18), plus aucune liste écrite ici."""
    from wama.common.manifests.builtin.pipeline import builtin_nodes
    return tuple(builtin_nodes())


def node_label(app: str) -> str:
    """Le nom d'un nœud tel que l'utilisateur le lit — libellé d'un nœud intégré, sinon son
    identifiant. Ce que dit un refus."""
    from wama.common.manifests.builtin.pipeline import builtin_node
    builtin = builtin_node(app)
    return builtin.label if builtin else app


def app_node_identity(key: str) -> dict:
    """`{label, icon, color, description}` du nœud d'app `key` — ce que la palette en montre :
    l'entrée de l'app (`APP_CATALOG`) ; le nœud d'un DOMAINE porte le nom de l'app suivi de celui
    du domaine (« Imager — Vidéo », la forme d'`app_registry.app_identity`), l'icône et la phrase
    que le domaine DÉCLARE (`app_modes`, lues aussi par le menu Applications et le titre de la
    page, `navigation.domain_links`).
    ⚠ `app_identity` ne le dit pas à sa place : elle nomme une SURFACE (le modèle d'élément), et
    deux domaines qui partagent leur modèle — l'image et la vidéo de l'imager — n'en ont qu'une
    (mesuré le 2026-12-24 : les deux nœuds de l'imager s'y appelaient « Imager »)."""
    from wama.common.app_registry import APP_CATALOG
    from wama.common.utils.app_modes import get_domain
    from .generic_runner import node_app, node_domain
    meta = APP_CATALOG.get(node_app(key)) or {}
    identity = {'label': meta.get('label', key), 'icon': meta.get('icon', 'fas fa-cube'),
                'color': meta.get('color', '#6ea8fe'),
                'description': meta.get('description', '') or meta.get('description_long', '')}
    domain = get_domain(node_app(key), node_domain(key)) if node_domain(key) else {}
    if domain:
        icon = domain.get('icon') or ''
        identity.update(label=f"{identity['label']} — {domain.get('label') or domain.get('id')}",
                        icon=(f'fas {icon}' if icon and ' ' not in icon else icon) or identity['icon'],
                        description=domain.get('description') or identity['description'])
    return identity


def step_schema(pipeline, process) -> list:
    """Le schéma de la ⚙ de l'étape `process` — celle que montre la card (`scoped_names`, jumeau
    serveur de `scopedSchema`). Lu par le nœud d'étape, par son contexte (`graph_flow`) et par
    son exécuteur (`tasks._run_app_process`, qui écrit sur l'élément ce que le nœud a décidé).
    Sa portée est celle de la ⚙ (`gear_settings`, l'interrupteur de l'étape compris) ; une commande
    hors d'elle est un porteur CACHÉ (`carried_names`, 2026-12-20) : lu sur l'élément désigné
    (`graph_flow._step_carriers`), jamais écrit par l'exécuteur, comme `media_type`."""
    from wama.common.utils.param_schema import carried_names, schema_for_app, scoped_names
    app_schema = schema_for_app(pipeline.app)
    names = pipeline.gear_settings(process)
    kept = set(scoped_names(app_schema, names))
    carried = set(carried_names(app_schema, names))
    return [dict(p, type='hidden', carried=True) if p.get('name') in carried else p
            for p in app_schema if p.get('name') in kept]


#: Le nom du champ qui désigne l'élément que traite un nœud fonction — l'étape d'une card et la
#: tâche à argument unique le portent toutes deux.
ELEMENT_LABEL = 'Élément'


def _asked_of(spec) -> tuple:
    """`(arguments que le nœud doit fournir à la tâche, étape de card)` d'une fonction rattachée à une app : ceux de sa
    signature que rien d'autre ne nourrit — ni le compte (`EXECUTOR_ARG`), ni un port d'entrée."""
    from wama.common.catalog import function_catalog as fc
    from wama.common.services.process_pipeline import process_of_function
    from wama.studio.tasks import EXECUTOR_ARG, app_function_job_kwargs
    if spec.binding != fc.Binding.APP or not spec.impl:
        return [], (None, None)
    try:
        required = app_function_job_kwargs(spec.impl)
    except ValueError:
        required = []
    pipeline, process = process_of_function(spec.key)
    if process is None:
        fed = {EXECUTOR_ARG} | {port.key for port in spec.inputs}
        required = [name for name in required if name not in fed]
    return required, (pipeline, process)


def element_argument(app: str) -> tuple:
    """`(nom du réglage, modèle)` de l'ÉLÉMENT que désigne ce nœud par son numéro — la card d'une étape, la session d'une
    passe du Lab : l'argument UNIQUE que rien d'autre ne nourrit (`_function_schema`) ; `('', None)` pour un nœud qui n'en
    désigne aucun."""
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import FUNCTION_NODE_PREFIX
    from wama.common.services.journal import sources
    from wama.common.utils.detail_registry import DetailRegistry
    if not app.startswith(FUNCTION_NODE_PREFIX):
        return '', None
    fc.load_all()
    spec = fc.get(app[len(FUNCTION_NODE_PREFIX):])
    asked, (pipeline, _process) = _asked_of(spec) if spec is not None else ([], (None, None))
    if len(asked) != 1:
        return '', None
    if pipeline is not None:
        return asked[0], DetailRegistry.get(pipeline.app)['model']
    return asked[0], next((source.model for source in sources() if source.app == spec.app), None)


def _function_schema(spec) -> list:
    """Schéma d'un nœud FONCTION, en dicts : arguments obligatoires de sa tâche (fonction rattachée
    à une app), puis — pour une ÉTAPE de card (process d'un pipeline d'app) — les réglages de la ⚙
    de cette étape, puis ses `ParamSpec` par le pont.

    Les réglages d'une étape sont ceux que la card montre à sa ⚙ (D2, 2026-10-18) : les réglages
    de l'app qui la PÉRIMENT (`AppPipeline.watched_of`, lus au schéma de l'app — la même
    déclaration, au même endroit). L'exécuteur les écrit sur l'élément avant de lancer l'étape
    (`tasks._run_app_process`)."""
    from wama.common.catalog import function_catalog as fc
    params = []
    watched = []
    if spec.binding == fc.Binding.APP and spec.impl:
        asked, (pipeline, process) = _asked_of(spec)
        if process is not None:
            step = process.label or process.key
            params += [Param(name=n, type='text', label=ELEMENT_LABEL,
                             help=f'Le numéro de la card dont lancer l’étape « {step} ».')
                       for n in asked]
            # La ⚙ de l'étape, par la règle de la card (`param_schema.scoped_names`, jumeau de
            # `wama-params.js::scopedSchema`) : ce qu'elle surveille et son interrupteur
            # (`gear_settings` — celui du résumé, sans lequel le type de résumé restait masqué pour
            # toujours), et les porteurs cachés que l'élément désigné porte
            # (`graph_flow._step_carriers`) : `media_type`, et le champ qui ne fait que COMMANDER la
            # condition d'un réglage retenu (2026-12-20).
            watched = step_schema(pipeline, process)
        else:
            # Ce que le nœud n'a pas à DEMANDER (2026-12-15, vu au navigateur sur l'image → 3D,
            # qui offrait deux champs « image » et « user_id ») : le compte, que l'exécuteur passe
            # (`EXECUTOR_ARG`), et ce que les PORTS d'entrée reçoivent de l'amont
            # (`_run_app_function(inputs=…)`).
            if len(asked) == 1:
                # L'argument UNIQUE que rien ne nourrit désigne l'élément que la tâche traite. C'est
                # une DÉRIVATION de la signature, comme `tool_api.primary_arg_name` (« le nom est
                # DÉRIVÉ de la signature, jamais déclaré ») — pas une règle imposée : seule l'étape
                # d'une card l'exige (`tasks._run_app_process`), et la branche ci-dessus la nomme de
                # même. Vu au navigateur le 2026-12-15 : les 29 passes du cam_analyzer affichaient
                # leur clé, `session_id` ou `session`.
                from wama.common.app_registry import app_identity
                params.append(Param(name=asked[0], type='text', label=ELEMENT_LABEL,
                                    help=f'L’élément de {app_identity(spec.app)["label"]} que '
                                         f'traite « {spec.name} ».'))
            else:
                # Plusieurs : rien ne dit ce que chacun désigne — la clé, et la garde du Studio le
                # dit (`tests_function_nodes`, « un réglage montre un nom »).
                params += [Param(name=n, type='text', label=n, help=f'Requis par « {spec.name} ».')
                           for n in asked]
    return schema_to_dicts(params) + watched + schema_to_dicts(spec.param_schema())


def node_schema(app: str):
    """`{'params': [Param en dict], 'groups': [ParamGroup en dict]}` du nœud `app` (identifiant de
    palette : une app, `function:<clé>`, ou un nœud intégré), ou `None` s'il n'a pas de réglages
    connus. LE lieu où le Studio apprend les réglages d'un nœud — l'inspecteur, la validation au
    lancement et l'exécution le lisent."""
    from wama.common.manifests.builtin.pipeline import FUNCTION_NODE_PREFIX
    if app.startswith(FUNCTION_NODE_PREFIX):
        from wama.common.catalog import function_catalog as fc
        fc.load_all()
        spec = fc.get(app[len(FUNCTION_NODE_PREFIX):])
        return None if spec is None else {'params': _function_schema(spec), 'groups': []}
    from wama.common.manifests.builtin.pipeline import builtin_node
    builtin = builtin_node(app)
    if builtin is not None:
        return {'params': schema_to_dicts(builtin.params()), 'groups': []}
    from wama.studio.services.generic_runner import node_app, node_conf, node_domain, node_keys
    if app in node_keys():
        from wama.common.utils.param_schema import groups_for_app, schema_for_app
        # Les réglages propres au nœud sont des `Param` réduits à leurs champs déclarés (le
        # registre est un littéral écrit par le manifeste) : complétés ici de leurs défauts.
        extras = [Param(**entry) for entry in node_conf(app).get('extra_params_spec') or []]
        # Le nœud d'un DOMAINE porte le schéma de ce domaine (`app_modes.domain_schema` : celui
        # qu'il nomme, sinon le principal) — la ⚙ d'une card de ce domaine, pas celle du premier.
        # Ses groupes sont ceux de CE schéma (`VIDEO_GROUPS_JSON` pour `VIDEO_PARAMS_JSON`).
        if node_domain(app):
            from wama.common.utils.app_modes import domain_schema, domain_schema_name
            schema = domain_schema(node_app(app), node_domain(app))
            groups = groups_for_app(node_app(app), domain_schema_name(node_app(app), node_domain(app)))
        else:
            schema, groups = schema_for_app(app), groups_for_app(app)
        return {'params': list(schema) + schema_to_dicts(extras), 'groups': groups}
    return None


def offered_node_schemas() -> dict:
    """Le schéma de chaque nœud que le Studio sait exécuter — servi à l'inspecteur."""
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import FUNCTION_NODE_PREFIX
    from wama.studio.services.generic_runner import node_keys
    fc.load_all()
    ids = (node_keys() + list(builtin_node_ids())
           + [f'{FUNCTION_NODE_PREFIX}{key}' for key in sorted(fc.FUNCTION_CATALOG)])
    return {app: schema for app in ids if (schema := node_schema(app)) is not None}
