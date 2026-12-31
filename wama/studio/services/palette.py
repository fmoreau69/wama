"""
La PALETTE du studio pour un compte : les nœuds qu'il peut POSER — et donc les seuls qu'il peut
LANCER (2026-10-19, `ROADMAP §16.11` piste 4).

Extraite d'`api_nodes` le jour où le lancement en a eu besoin : la règle « ce qu'un compte voit
dans la palette » (accès à l'app, nœud d'app exécutable, fonction de l'app qui la porte) vivait
dans la vue seule. Un nœud gardé à l'ouverture d'un pipeline sans figurer dans la palette — app
fermée au compte, fonction disparue du catalogue — ne s'exécute pas ; le lancement le refuse en
le nommant, par CETTE règle, au lieu d'échouer au milieu d'un run.

La RAISON d'un nœud absent (`unavailable_reason`) se lit ici aussi, une fois : le lancement la
rend en refusant, et le canvas l'affiche SUR le nœud gardé dès l'ouverture (décision de Fabien,
2026-10-19) — sans attendre qu'on lance pour l'apprendre.
"""


_FUNCTION_ICONS = {
    'transform': 'fas fa-wand-magic-sparkles', 'enricher': 'fas fa-layer-group',
    'detector': 'fas fa-bolt', 'indicator': 'fas fa-gauge', 'resampler': 'fas fa-wave-square',
    'join': 'fas fa-code-merge', 'aggregate': 'fas fa-chart-column',
}


def palette_nodes(user) -> dict:
    """`{identifiant de palette: description du nœud}` offerts à `user` — label/icône/couleur,
    description, PORTS typés, `kind`. Nœuds intégrés, nœuds d'app, nœuds fonction (D13), nœuds
    pipeline (les pipelines enregistrés que le compte peut exécuter, 2026-11-02)."""
    # Nœuds PIPELINE (ROUTE §10.6 3.1, 2026-11-02) : leurs ports dérivés du sous-graphe — lus sur la
    # palette de base, donc APRÈS elle. Le canvas les pose depuis la section « Pipelines » ; leur
    # état est replié par le serveur (`pipeline_nodes.folded_states`).
    from .pipeline_nodes import pipeline_palette_nodes
    nodes = base_nodes(user)
    nodes.update(pipeline_palette_nodes(user, nodes))
    return nodes


def base_nodes(user) -> dict:
    """La palette sans les pipelines enregistrés : ce dont un pipeline est fait."""
    from wama.common.app_registry import APP_CATALOG, app_identity, node_ports
    from wama.common.manifests.builtin.pipeline import builtin_nodes
    from wama.common.utils.app_modes import domain_names
    from .node_params import app_node_identity
    from .runners import runner_for
    try:
        from wama.accounts.permissions import accessible
    except Exception:
        accessible = None
    # Les nœuds INTÉGRÉS — cards d'entrée et de sortie — que les mondes déclarent au registre
    # commun (R2, 2026-10-18), sous la même forme qu'un nœud d'app. La palette les écrivait en
    # JavaScript (`BUILTINS`, avec un « Batch de prompts » que rien n'exécutait).
    # Leur MONDE (`world`, 2026-10-20) range les entrées par monde : les cards d'entrée médias et
    # données ne se mélangent pas.
    # Leur libellé de monde vient de la déclaration des mondes (`world_label`, `WORLD_SECTIONS`) ;
    # `compose` dit ce que la modale d'une card d'entrée montre de la card de l'app.
    # Dans l'ORDRE des mondes qu'ils déclarent (`WORLD_SECTIONS[…]['order']`), pas dans celui de
    # leur inscription : les sections de la palette suivent cet ordre.
    from wama.common.app_registry import WORLD_SECTIONS, world_label

    def world_order(item):
        return (WORLD_SECTIONS.get(item[1].world) or {}).get('order', len(WORLD_SECTIONS) + 1)
    nodes = {key: {'label': b.label, 'icon': b.icon, 'color': b.color,
                   'description': b.description, **b.ports(), 'kind': b.role, 'world': b.world,
                   'world_label': world_label(b.world) if b.world else '', 'compose': b.compose}
             for key, b in sorted(builtin_nodes().items(), key=world_order)}
    from .entries import card_port
    # UN NŒUD PAR DOMAINE (décision de Fabien du 2026-11-14, `ROUTE §10.6 4.5` étape ⑦) : une app
    # à plusieurs domaines offre un nœud par domaine (`app_modes.domain_names`, la règle qui nomme
    # aussi ses pages), chacun avec les ports, la sortie et le nom de CE domaine ; l'accès est
    # celui de l'app.
    for app_id in APP_CATALOG:
        if accessible and not accessible(user, 'app', app_id):
            continue
        for key in domain_names(app_id):
            ports = node_ports(key)
            if not ports or runner_for(key) is None:
                continue
            nodes[key] = {
                **app_node_identity(key),
                # Les ports du nœud, plus le port DÉRIVÉ « Entrée de card » (2026-10-20) : un nœud
                # qui crée une card reçoit aussi une card ENTIÈRE — la card d'entrée universelle,
                # un fichier de lot (`entries.card_port`). Il ne vit pas dans `studio_node_ports` :
                # la card v4 et les manifestes n'en ont pas l'usage.
                'inputs': ports['inputs'] + [card_port()],
                'output': ports['output'],
            }
    # D13 — nœuds FONCTION : le catalogue de fonctions par le MÊME accesseur de forme que les
    # apps (`function_node_ports` ≡ `studio_node_ports`). Le JS ne connaît qu'un identifiant
    # de palette : `function:<clé>` (lu par `pipeline.node_kind`/`function_key`, nulle part
    # ailleurs). Fonctions `pure` ET `app`-bound.
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import FUNCTION_NODE_PREFIX
    fc.load_all()
    # Une fonction suit l'accès de l'app qui la PORTE, comme le nœud de l'app ci-dessus
    # (2026-10-05 : les process d'une jumelle dev-only et ceux d'une app non ouverte au compte
    # s'affichaient à tous) — et c'est aussi sa provenance (`ROADMAP §29` étape 4) : la lecture
    # de `spec.visibility` qui la précédait est retirée avec le champ.
    for spec in sorted(fc.accessible_specs(user, fc.FUNCTION_CATALOG.values()),
                       key=lambda s: s.key):
        key = spec.key
        ports = fc.function_node_ports(key)
        nodes[f'{FUNCTION_NODE_PREFIX}{key}'] = {
            'label': spec.name or key,
            'icon': _FUNCTION_ICONS.get(spec.category, 'fas fa-square-root-variable'),
            'color': '#9ad0ec' if spec.binding == fc.Binding.PURE else '#c9b5e8',
            'description': spec.description,
            'inputs': ports['inputs'],
            'output': ports['output'],
            'kind': 'function',
            'binding': spec.binding,
            'app': spec.app,
            # Le NOM de l'app qui porte la fonction, lu à son domicile (`app_registry`) : le canvas
            # le lisait sur le nœud d'app de la palette, qu'une app du Lab ou le Studio n'ont pas
            # (le filtre affichait « App : cam_analyzer », 2026-12-16).
            'app_label': app_identity(spec.app)['label'] if spec.app else '',
            'category': spec.category,
        }
    return nodes


#: Pourquoi un nœud n'est pas dans la palette d'un compte — la raison COURTE que le canvas pose sur
#: le nœud ; la phrase entière (`message`) est celle que le lancement rend en le refusant.
REASONS = {
    'inaccessible': 'non accessible à ce compte',
    'not_executable': 'app non exécutable dans un pipeline',
    'per_domain': 'un nœud par domaine',
    'not_deployable': 'pipeline qui ne se déploie pas',
    'unknown': 'inconnu de WAMA',
}


def is_function_node(node: dict) -> bool:
    """Un nœud fonction s'exécute ssi sa clé est au catalogue de fonctions (D13)."""
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import function_key, node_kind
    fc.load_all()
    return node_kind(node) == 'function' and fc.get(function_key(node)) is not None


def executable(node: dict) -> bool:
    """Le nœud sait-il s'exécuter, quel que soit le compte : app du runner, nœud intégré (card
    d'entrée ou de sortie du registre commun), fonction du catalogue, ou pipeline enregistré
    qu'un nœud `pipeline` référence (déployé au lancement)."""
    from wama.common.manifests.builtin.pipeline import builtin_nodes, node_kind, pipeline_key
    from .pipeline_nodes import pipeline_exists
    from .runners import runner_for
    app = node.get('app') or ''
    if node_kind(node) == 'pipeline':
        return pipeline_exists(pipeline_key(node))
    return runner_for(app) is not None or app in builtin_nodes() or is_function_node(node)


def unavailable_reason(user, node: dict, offered=None):
    """`None` si la palette de `user` offre le nœud ; sinon `{code, label, message}` — `code` une
    clé de `REASONS`, `label` sa forme courte, `message` la phrase du refus au lancement.

    `offered` : la palette déjà construite (`palette_nodes(user)`), pour ne pas la refaire à
    chaque nœud d'un graphe."""
    from wama.common.app_registry import APP_CATALOG, node_ports
    from wama.common.manifests.builtin.pipeline import function_key, node_kind, pipeline_key
    from wama.common.utils.app_modes import domain_names
    from .node_params import app_node_identity
    from .runners import runner_for
    if offered is None:
        offered = palette_nodes(user)
    app = node.get('app') or ''
    if app in offered:
        return None
    if executable(node) and node_kind(node) == 'pipeline':
        # Un pipeline enregistré absent de la palette : il ne se déploie pas pour ce compte
        # (non visible, cycle, port ou sortie ambigus — le motif EXACT du lancement), ou l'un de
        # ses nœuds ne lui est pas offert.
        from wama.common.manifests.builtin.pipeline import expand_pipeline_nodes
        from .pipeline_nodes import resolver
        key, resolve = pipeline_key(node), resolver(user)
        code, message = 'inaccessible', (f"Nœud pipeline « {key} » : un de ses nœuds n'est pas "
                                         f"accessible à ce compte.")
        try:
            _name, graph = resolve(key)
        except ValueError:
            message = f"Nœud pipeline « {key} » : non accessible à ce compte."
        else:
            try:
                expand_pipeline_nodes(graph, resolve, (key,))
            except ValueError as exc:
                code, message = 'not_deployable', f"Nœud pipeline « {key} » : {exc}"
    elif executable(node):
        code = 'inaccessible'
        what = f"fonction « {function_key(node)} »" if is_function_node(node) else f"« {app} »"
        message = f"Nœud {what} : non accessible à ce compte."
    elif node_kind(node) == 'app' and any(runner_for(key) for key in domain_names(app)):
        # L'app ENTIÈRE d'une app à plusieurs domaines n'est pas un nœud : chacun de ses domaines
        # en est un (étape ⑦, 2026-12-24) — on dit lesquels.
        code = 'per_domain'
        names = ', '.join(f"« {app_node_identity(key)['label']} »" for key in domain_names(app)
                          if runner_for(key))
        message = (f"Nœud « {app} » : cette app a un nœud par domaine ({names}) — "
                   f"remplacez-le par celui du domaine voulu.")
    elif node_kind(node) == 'app' and (app in APP_CATALOG or node_ports(app)):
        code = 'not_executable'
        message = (f"Nœud « {app} » : app non exécutable dans un pipeline — "
                   f"retirez-la du graphe pour lancer.")
    else:
        code = 'unknown'
        message = (f"Nœud « {function_key(node) or app} » : inconnu de WAMA (absent du "
                   f"catalogue) — retirez-le du graphe pour lancer.")
    return {'code': code, 'label': REASONS[code], 'message': message}
