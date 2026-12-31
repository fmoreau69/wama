"""
Lancement d'un graphe studio — brique PARTAGÉE vue ⟷ tool_api (assistant IA).

Extraite d'`api_run` (2026-08-11) au moment d'exposer le studio à l'assistant :
la validation (acyclicité, nœuds exécutables) et le dispatch doivent être LES MÊMES
quelle que soit la surface d'appel — les dupliquer aurait créé deux contrats divergents.
"""

from __future__ import annotations


def diagnostiquer_chainage(graph) -> list:
    """Diagnostic des LIENS d'un graphe : type ET champs, avec les champs ACCUMULÉS.

    Rend `[{lien, verdict, raison}]`, `verdict ∈ {'refus', 'abstention'}` — les liens sains ne
    sont pas rapportés. **Ne bloque RIEN** : c'est la passe de MESURE qui doit précéder toute
    mise en application (2026-09-09). `launch_graph` ne l'appelle pas encore ; le jour où on
    active, c'est une ligne ici et non un second contrôle ailleurs — la validation et le
    dispatch doivent rester LES MÊMES (cf. l'en-tête de ce module).

    CE QUE LE CANVAS FAIT DÉJÀ, ET CE QU'IL NE FAIT PAS : côté navigateur, un lien en cours de
    glissement est marqué compatible/incompatible par INTERSECTION DE TYPES. La satisfaction
    des CHAMPS (`required_fields`) n'est vérifiée nulle part — `can_connect` l'implémente
    depuis toujours et n'était appelée que par des tests.

    ⚠⚠ POURQUOI L'ACCUMULATION EST LA CONDITION, pas un raffinement : alimenter le contrôle
    avec les seuls `produced_fields` de l'amont REFUSE `calc_rolling → calc_per_segment`
    (« champs manquants : ['time'] ») — une connexion que la suite déclare VALIDE. Un
    enrichisseur ne « produit » pas les colonnes qu'il laisse passer. Mesuré le 2026-09-09.

    ⚠ INCONNU N'EST PAS VIDE. Un amont qui n'est pas un nœud fonction (app, source, sortie)
    ne déclare aucun `PortSpec` : ses champs sont INCONNUS. On s'ABSTIENT alors, on ne refuse
    pas — `can_connect(available_fields=None)` saute déjà le contrôle des champs, le contrat
    portait donc l'inconnu depuis le début. Même doctrine que `AIModel.gated` : le vide veut
    dire « jamais mesuré », jamais « libre ».
    """
    from wama.common.catalog import function_catalog as fc
    from wama.common.catalog.function_catalog import can_connect
    from wama.common.manifests.builtin.pipeline import node_kind, function_key
    from wama.studio.services.graph_flow import node_flows
    from wama.studio.tasks import topo_order

    graph = graph or {}
    liens = graph.get('links', []) or []
    par_id = {n.get('id'): n for n in (graph.get('nodes', []) or [])}
    fc.load_all()

    def _spec(nid):
        n = par_id.get(nid)
        if n is None or node_kind(n) != 'function':
            return None
        return fc.get(function_key(n))

    constats = []
    #: `champs[nid]` : jeu de champs disponible EN SORTIE du nœud. `None` = inconnu (non mesurable).
    #: Calculé par LE parcours du graphe (`graph_flow.node_flows`, 2026-10-18) — il vivait ici,
    #: seul ; il porte désormais aussi les types et le texte que lit l'inspecteur du Studio.
    champs = {nid: flow['fields'] for nid, flow in node_flows(graph).items()}
    # ⚠ `topo_order` rend les NŒUDS (dicts) en ordre topologique, pas leurs identifiants
    # (`return [nodes[nid] for nid in order]`) — vérifié, pas supposé.
    for noeud in topo_order(graph):
        nid = noeud.get('id')
        spec = _spec(nid)
        entrants = [l for l in liens if l.get('to') == nid]

        # ⚠⚠ LE CONTRÔLE NE VAUT QU'ENTRE NŒUDS QUI SE PASSENT UNE DONNÉE (mesuré 2026-09-09).
        # Une fonction `app`-bound est lancée par `_run_app_function(spec, node['params'], …)` :
        # l'exécuteur ne lui transmet AUCUNE frame amont. Ses liens sont donc de l'ORDRE
        # d'exécution, pas un flux typé. Appliquer le contrat de flux à ces arêtes rendait
        # 10 refus sur les 18 liens du SEUL pipeline réel du corpus (`cam_analyzer`, dont les
        # 13 nœuds sont app-bound) — un pipeline qui tourne. C'étaient des FAUX POSITIFS.
        # *Un lien ne dit pas toujours « ceci coule vers cela ».*
        pure = spec is not None and spec.binding == fc.Binding.PURE

        if spec is not None and not pure:
            for l in entrants:
                constats.append({'lien': l, 'verdict': 'abstention',
                                 'raison': f"aval « {spec.key} » est {spec.binding}-bound — le "
                                           f"lien ordonne, il ne transporte pas de donnée"})

        if pure:
            premier = spec.inputs[0].key if spec.inputs else None
            par_cle = {p.key: p for p in spec.inputs}
            for l in entrants:
                amont = _spec(l.get('from'))
                if amont is None or not amont.outputs:
                    constats.append({'lien': l, 'verdict': 'abstention',
                                     'raison': "amont sans ports déclarés (nœud app, source ou "
                                               "sortie) — champs inconnus, donc non vérifiables"})
                    continue
                if amont.binding != fc.Binding.PURE:
                    # L'exécuteur range la sortie d'un app-bound en TEXTE (`is_text`), pas en
                    # frame — et refuse déjà ce lien À L'EXÉCUTION (« l'amont ne produit pas une
                    # donnée typée »). Le dire STATIQUEMENT est un gain réel, pas un doublon.
                    constats.append({'lien': l, 'verdict': 'refus',
                                     'raison': f"amont « {amont.key} » est {amont.binding}-bound : "
                                               f"sa sortie n'est pas une donnée typée, or "
                                               f"« {spec.key} » est une fonction pure"})
                    continue
                cible = par_cle.get(l.get('to_port') or premier)
                if cible is None:
                    constats.append({'lien': l, 'verdict': 'refus',
                                     'raison': f"port d'entrée « {l.get('to_port') or premier} » "
                                               f"absent de « {spec.key} »"})
                    continue
                ok, raison = can_connect(amont.outputs[0], cible,
                                         available_fields=champs.get(l.get('from')))
                if not ok:
                    constats.append({'lien': l, 'verdict': 'refus', 'raison': raison})
        # Les champs en sortie de chaque nœud — accumulés si l'amont est connu, INCONNUS sinon
        # (l'inconnu se propage, il ne devient jamais un ensemble vide) — sont ceux du parcours
        # commun, calculés plus haut par la même règle.
    return constats


def launch_graph(user, graph, *, pipeline_id=None, warnings=None):
    """Valide puis lance un graphe studio. Retourne (run, None) ou (None, message_d_erreur).
    La validation est `check_graph` — la même pour l'ÉBAUCHE que l'assistant montre avant
    d'enregistrer (`tool_api.check_studio_pipeline`, 2026-12-01, D2/T1) : ce qu'elle accepte se
    lance. `warnings` reçoit ce qui a été laissé de côté sans empêcher le lancement (un réglage de
    ligne de lot inconnu de l'app, comme dans l'app)."""
    from wama.studio.models import StudioRun
    from wama.studio.tasks import run_pipeline_task
    from .user_pipelines import audience, content_mark, mode_of, own_version, same_graph, unvouched, visible_pipelines

    asked = graph or {}
    graph, elements, err = check_graph(user, graph, pipeline_id=pipeline_id, warnings=warnings)
    if err:
        return None, err
    # Le run est celui du PIPELINE quand c'est lui qui tourne, tel qu'il est enregistré : sa sortie est alors commune à
    # ceux avec qui il est partagé. Un essai sur un graphe changé et pas enregistré n'est qu'à qui le lance. Reçu en
    # modification, on n'exécute que SA version : elle naît ici, comme au premier ▶ d'une card.
    row = visible_pipelines(user).filter(pk=pipeline_id).first() if pipeline_id else None
    if row is not None and mode_of(user, row) == 'fork':
        row = own_version(user, row, graph=asked)
    pipeline_id = row.pk if row is not None and same_graph(row.graph, asked) else None
    if pipeline_id:
        if refusal := unvouched(user, row, (graph, *elements)):
            return None, refusal
        marks = {SAVED_GRAPH: content_mark(row), SHARED_WITH: audience(row)}
        graph, elements = {**graph, **marks}, [{**element, **marks} for element in elements]
    run = StudioRun.objects.create(user=user, graph=graph, pipeline_id=pipeline_id)
    for element in elements:
        StudioRun.objects.create(user=user, graph=element, pipeline_id=pipeline_id, parent=run)
    task = run_pipeline_task.delay(run.pk)
    run.task_id = task.id
    run.save(update_fields=['task_id'])
    return run, None


def check_graph(user, graph, *, pipeline_id=None, warnings=None):
    """La VALIDATION d'un graphe studio, sans rien lancer : `(graphe déployé, éléments d'un lot,
    None)` ou `(None, [], message_d_erreur)` ; `warnings` reçoit ce qui est laissé de côté.

    Validation AVANT dispatch (contrat historique d'`api_run`, aligné sur le code le 2026-09-15) :
      - graphe non vide et ACYCLIQUE (`topo_order`) ;
      - tout nœud CONNECTÉ doit être exécutable (app du runner générique, fonction du
        catalogue, ou nœud intégré — card d'entrée ou de sortie — du registre commun) ;
      - tout nœud, relié ou non, doit figurer dans la PALETTE du compte (`palette.palette_nodes`,
        2026-10-19) : sinon il est refusé en le nommant — non accessible, app non exécutable, ou
        inconnu de WAMA (`palette.unavailable_reason`, la raison que le canvas affiche sur le nœud) ;
      - au moins un nœud app OU fonction exécutable dans le graphe — OU une entrée reliée à une
        sortie : ✅ depuis le 2026-10-11, un pipeline SANS process (entrée → sortie, export seul)
        est accepté, comme le modèle du 2026-09-15 le veut (WAMA_APP_GENERATION_ROUTE.md §10.6
        3.6, §11 #35) ;
      - les réglages de chaque nœud sont applicables (porte commune, 2026-10-12) ;
      - le LOT d'une card d'entrée se déplie en éléments, un run enfant chacun (2026-10-20).
    """
    from wama.studio.services.runners import runner_for
    from wama.studio.services.generic_runner import node_keys
    from wama.studio.tasks import topo_order
    from wama.common.manifests.builtin.pipeline import builtin_nodes, node_kind
    from wama.common.catalog import function_catalog as fc

    # Sa seule forme CANVAS : ce qu'un nœud montre est ce qu'il exécute, et ce que le serveur seul écrit au graphe d'un run
    # (`LENT_APPS`, `SAVED_GRAPH`, `SHARED_WITH`) ne se lit pas de celui qu'on envoie.
    from wama.common.manifests.builtin.pipeline import canvas_graph
    try:
        graph = canvas_graph(graph or {})
    except ValueError as exc:
        return None, [], str(exc)
    nodes = graph.get('nodes', [])
    if not nodes:
        return None, [], 'Graphe vide'
    # Les nœuds PIPELINE sont DÉPLOYÉS d'abord (ROUTE §10.6 3.1, 2026-11-02) : chaque
    # vérification ci-dessous porte ensuite sur le graphe déployé — l'accès à chaque nœud interne
    # est donc revérifié —, et c'est lui que le run fige (`StudioRun.graph`). Une référence morte
    # ou non visible du compte se refuse ici, en nommant le nœud et la clé.
    # Le pipeline ENREGISTRÉ dont on lance le graphe doit être visible du compte — le run le nomme
    # (`StudioRun.__str__`) — et partagé avec lui autrement qu'en lecture.
    from wama.common.manifests.builtin.pipeline import expand_pipeline_nodes
    from wama.studio.services.pipeline_nodes import resolver
    from wama.studio.services.user_pipelines import READ_ONLY, may_open, visible_pipelines
    row = None
    if pipeline_id:
        row = visible_pipelines(user).filter(pk=pipeline_id).first()
        if row is None:
            return None, [], 'Pipeline introuvable'
        if not may_open(user, row):
            return None, [], READ_ONLY[0].upper() + READ_ONLY[1:]
    folded = graph
    try:
        graph = expand_pipeline_nodes(graph, resolver(user, row),
                                      (str(pipeline_id),) if pipeline_id else ())
    except ValueError as exc:
        return None, [], str(exc)
    nodes = graph.get('nodes', [])
    try:
        topo_order(graph)
    except ValueError as exc:
        return None, [], str(exc)
    links = graph.get('links', [])
    fc.load_all()

    # D13 : un nœud fonction est exécutable ssi sa clé est au catalogue — et l'exécutabilité d'un
    # nœud se lit avec la palette (`palette.executable`), la règle de sa raison quand il manque.
    from wama.studio.services.palette import executable as _executable
    from wama.studio.services.palette import is_function_node as _is_function

    # Les nœuds INTÉGRÉS (cards d'entrée et de sortie) sont ceux que les mondes déclarent au
    # registre commun (R2, 2026-10-18) : exécutabilité ET libellés du refus s'y lisent — la
    # liste « Texte/Médiathèque/… » était recopiée ici.
    builtins = builtin_nodes()
    sources = {key for key, b in builtins.items() if b.role == 'source'}

    runnable = ', '.join(sorted(node_keys()))
    builtin_labels = '/'.join(b.label for b in builtins.values())
    for n in nodes:
        # Un nœud non exécutable ne peut être CONNECTÉ ni en amont ni en aval : il ne
        # produira aucune sortie et ne peut rien consommer (validation AVANT dispatch).
        if not _executable(n) and any(
                l['to'] == n['id'] or l['from'] == n['id'] for l in links):
            return None, [], (f"Nœud « {n['app']} » : non exécutable dans un pipeline "
                          f"(apps : {runnable} + fonctions du catalogue + nœuds "
                          f"{builtin_labels}).")
    # Ce que la PALETTE du compte n'offre pas ne se lance pas (`palette.palette_nodes`, la règle de
    # ce qu'il peut poser — 2026-10-19, `ROADMAP §16.11` piste 4). Une FONCTION y suit l'accès de
    # l'app qui la porte, et c'est aussi sa provenance (une jumelle est à son créateur — `ROADMAP
    # §29` étape 4) ; une APP fermée au compte n'était refusée qu'au run, par `execute_tool`, au
    # milieu de l'exécution. Le canvas GARDE désormais à l'ouverture le nœud qu'il ne connaît pas
    # (réglages et liens intacts, marqué indisponible) : c'est ici qu'il est refusé, en le nommant,
    # relié ou non. La raison est celle que le canvas affiche SUR le nœud (`unavailable_reason`).
    from wama.studio.services.palette import palette_nodes, unavailable_reason
    offered = palette_nodes(user)
    missing = [(n, reason) for n in nodes if (reason := unavailable_reason(user, n, offered))]
    lent_apps = set()
    if missing:
        # Fermé à ce compte, mais un pipeline REÇU le contient : il tourne avec lui, et avec lui seulement.
        opened = _lent_to(user, folded, row)
        for n, reason in missing:
            if reason['code'] != 'inaccessible' or not opened(n):
                return None, [], reason['message']
            lent_apps.add(_carrying_app(n))
    # Un pipeline SANS process est valide s'il relie une ENTRÉE à une SORTIE — l'export sans
    # traitement (« je connecte une base et j'en extrais les tables », ROUTE §10.6 3.6, §11 #35 ;
    # forme précisée par Fabien le 2026-09-15). Ce qui reste refusé : un graphe qui ne ferait RIEN.
    by_id = {n['id']: n for n in nodes}
    feeds_a_sink = any(node_kind(by_id.get(l['to'], {})) == 'sink'
                       and by_id.get(l['from'], {}).get('app') in sources for l in links)
    if not (any(runner_for(n['app']) or _is_function(n) for n in nodes) or feeds_a_sink):
        return None, [], (f'Rien à exécuter : aucun nœud-app ni nœud fonction, et aucune entrée '
                      f'reliée à une sortie (apps : {runnable}).')
    # Les RÉGLAGES de chaque nœud passent la porte commune AVANT le dispatch (2026-10-12) : un
    # choix hors liste, un nombre illisible ou hors de sa grille se refusent ici, en le nommant,
    # contre le schéma que l'inspecteur a rendu (`node_params.node_schema`) — au lieu d'échouer au
    # milieu d'un run, ou d'être remplacés en silence par un défaut.
    from wama.common.utils.param_schema import describe_refusals, schema_refusals
    from wama.studio.services.node_params import node_label, node_schema
    for n in nodes:
        schema = node_schema(n['app'])
        refusals = schema_refusals(schema['params'], n.get('params') or {}) if schema else {}
        if refusals:
            return None, [], (f"Nœud « {node_label(n['app'])} » : réglage(s) refusé(s) — "
                          f"{describe_refusals(refusals)}")
        if refused := _element_refused(user, n):
            return None, [], f"Nœud « {node_label(n['app'])} » : {refused}"

    # Le LOT (2026-10-20, `STUDIO_VISION §Entrées du Studio`) : plusieurs fichiers de travail ou un
    # fichier de lot = un lot, et le pipeline tourne une fois par élément. Déplié ICI, avant le
    # dispatch : un fichier de lot illisible, une colonne sans port ou deux lots dans un pipeline
    # se refusent en le nommant, sans rien lancer ; un réglage de ligne inconnu de l'app est laissé
    # de côté en le disant, comme dans l'app (2026-12-07). Chaque élément est un run enfant du run
    # lancé (une card mère et ses filles) ; un fichier de lot d'UNE ligne n'en fait qu'un, joué à
    # la place du graphe.
    from wama.studio.services.entries import lot_graphs
    try:
        elements = lot_graphs(user, graph, warnings)
    except ValueError as exc:
        return None, [], str(exc)
    if len(elements) == 1:
        graph, elements = elements[0], []
    # Une voix de médiathèque ne vient pas avec le pipeline qui la nomme : elle se partage pour elle-même, comme une card.
    from .designations import unopened, voices
    if found := unopened(user, set().union(*(voices(g) for g in elements or [graph]))):
        return None, [], (f"{found[0].upper()}{found[1:]} : cette voix est introuvable, ou n'est pas partagée avec ce compte. "
                          f"Un pipeline ne prête pas une voix : son propriétaire la partage, ou choisissez-en une autre.")
    # Ce que ce run emprunte : `run_pipeline_task` l'ouvre le temps de l'exécution.
    if lent_apps:
        graph[LENT_APPS] = sorted(lent_apps)
    return graph, elements, None


#: La clé du graphe FIGÉ d'un run qui dit les apps, fermées à son compte, qu'un pipeline partagé lui prête.
LENT_APPS = 'lent_apps'
#: Et celle qui dit que c'est le pipeline tel qu'ENREGISTRÉ qui a tourné, par la marque de ce qu'il faisait alors
#: (`user_pipelines.content_mark`) : son résultat est à ceux qui l'ont reçu.
SAVED_GRAPH = 'saved_graph'
#: Et avec qui il était partagé à ce moment-là (`user_pipelines.audience`).
SHARED_WITH = 'shared_with'


def _element_refused(user, node) -> str:
    """Pourquoi un nœud FONCTION ne peut pas traiter ce que ses réglages désignent, ou '' : la card ou la session d'un autre (la
    tâche qu'il lance reçoit un numéro, elle ne demande pas à qui il est), un fichier écrit à la place de ce que le port
    reçoit."""
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import function_key, node_kind
    from .designations import elements, unopened
    from .entries import checked_ref
    if node_kind(node) != 'function':
        return ''
    if found := unopened(user, elements({'nodes': [node]})):
        return f"{found} est introuvable, ou n'est pas modifiable par ce compte."
    spec, params = fc.get(function_key(node)), node.get('params') or {}
    for port in (spec.inputs if spec is not None and spec.binding == fc.Binding.APP else ()):
        given = params.get(port.key)                 # un port qui en prend plusieurs reçoit une liste
        for value in given if isinstance(given, (list, tuple)) else [given]:
            if isinstance(value, str) and value.strip():
                try:
                    checked_ref(user, value, port.key)
                except ValueError as exc:
                    return str(exc)
    return ''


def _carrying_app(node) -> str:
    """L'app dont l'accès ouvre ce nœud : la sienne, ou celle qui porte la fonction."""
    from wama.common.catalog import function_catalog as fc
    from wama.common.manifests.builtin.pipeline import function_key, node_kind
    from wama.studio.services.generic_runner import node_app
    if node_kind(node) == 'function':
        return getattr(fc.get(function_key(node)), 'app', '') or ''
    return node_app(node.get('app') or '')


def _lent_to(user, folded, row):
    """`ouvert(nœud déployé)` — ce nœud, fermé à `user`, lui vient-il d'un pipeline partagé ? De celui qu'il lance
    (`row`), ou du nœud `pipeline` qui l'a apporté."""
    from wama.common.manifests.builtin.pipeline import EXPANDED_ID_SEP, node_kind, pipeline_key
    from wama.studio.models import StudioPipeline
    from wama.studio.services.user_pipelines import lent_keys
    launched = lent_keys(user, row) if row is not None else set()
    brought = {}
    for node in (folded or {}).get('nodes') or []:
        if node_kind(node) == 'pipeline' and str(pipeline_key(node)).isdecimal():
            referenced = StudioPipeline.objects.filter(pk=int(pipeline_key(node))).first()
            brought[str(node.get('id'))] = lent_keys(user, referenced) if referenced is not None else set()

    def opened(node):
        top, inner, _rest = str(node.get('id')).partition(EXPANDED_ID_SEP)
        return node.get('app') in launched or bool(inner) and node.get('app') in brought.get(top, ())
    return opened
