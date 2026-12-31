"""
Gabarit `tasks.py` (palier A2b, route §10.3) — fichier MINCE : squelette commun + trou de glu.

Depuis A2a, le squelette conventionnel vit dans la brique `task_skeleton.run_item_task` : un
`tasks.py` conforme se réduit à « une tâche = 5 lignes + une fonction de glu ». Le gabarit
rend exactement cela, la glu étant un TROU marqué (`NotImplementedError`) que la marche B
(rôle LLM `codegen`) remplira — le juge complet de ce gabarit est donc le pilote B, pas le
harnais strip (un tasks.py existant est de la GLU réelle : jamais strippé, jamais comparé).

Deux rôles :
  - `app_tasks(app_id)` : tâches RÉELLES lues par AST de tasks.py/workers.py (fichier, pas
    import) — {function, task_name, file, lifecycle}. `lifecycle` distingue les tâches à
    cycle de vie d'item (adopteront `run_item_task`) des ENRICHISSEMENTS à la demande
    (transcriber `enrich` — hors contrat brique, cf. task_skeleton ; l'`analyze` du reader
    est un process de son pipeline depuis le 2026-10-13, joué par `run_item_task`).
    Heuristique : segment source contenant `run_item_task`, ou 'SUCCESS' ET 'FAILURE' — ou une
    fonction du MÊME module qu'elle appelle et qui atteint `run_item_task` (le transcriber passe
    par `_run_transcription`, 2026-10-20 : ses tâches se lisaient « non lifecycle », rien n'était
    généré et les vues générées importaient un module absent).
  - `render_tasks(manifest)` : rend le fichier mince pour les tâches lifecycle déclarées.
    Requiert `processing.tasks` + `processing.item_model` (extraits par la facette).
"""
from __future__ import annotations

import ast
from pathlib import Path


def tasks_file_path(app_id: str) -> Path:
    import wama
    return Path(wama.__file__).parent / app_id / 'tasks.py'


def app_tasks(app_id: str) -> list:
    """Tâches Celery réelles de l'app, par AST des fichiers (déterministe, jamais d'import)."""
    import wama
    base = Path(wama.__file__).parent / app_id
    out = []
    for fname in ('tasks.py', 'workers.py'):
        p = base / fname
        if not p.is_file():
            continue
        src = p.read_text(encoding='utf-8')
        tree = ast.parse(src)
        reaches_skeleton = _functions_reaching_skeleton(tree)
        for node in tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            decore, task_name = False, None
            for d in node.decorator_list:
                cible = d.func if isinstance(d, ast.Call) else d
                nom = getattr(cible, 'attr', None) or getattr(cible, 'id', None)
                if nom in ('shared_task', 'task'):
                    decore = True
                    if isinstance(d, ast.Call):
                        for kw in d.keywords:
                            if kw.arg == 'name' and isinstance(kw.value, ast.Constant):
                                task_name = kw.value.value
            if not decore:
                continue
            seg = ast.get_source_segment(src, node) or ''
            lifecycle = (node.name in reaches_skeleton
                         or ("'SUCCESS'" in seg and "'FAILURE'" in seg))
            entry = {'function': node.name, 'task_name': task_name,
                     'file': fname, 'lifecycle': lifecycle}
            # Le MODÈLE d'élément que la tâche passe au squelette (`run_item_task(model=<Nom>)`) :
            # une app à deux éléments (l'enhancer : image / vidéo, audio) a une tâche par élément,
            # et le générateur range chacune avec le sien (`views_gen.element_bodies`, 2026-11-16).
            model = _skeleton_model(node)
            if model:
                entry['model'] = model
            out.append(entry)
    return out


def _skeleton_model(node) -> str:
    """Le nom du modèle que la fonction passe au squelette commun (`run_item_task(model=X)`),
    '' s'il n'est pas un nom nu."""
    for call in ast.walk(node):
        name = getattr(getattr(call, 'func', None), 'id', None) or getattr(
            getattr(call, 'func', None), 'attr', None)
        if isinstance(call, ast.Call) and name == 'run_item_task':
            for kw in call.keywords:
                if kw.arg == 'model' and isinstance(kw.value, ast.Name):
                    return kw.value.id
    return ''


def _functions_reaching_skeleton(tree) -> set:
    """Les fonctions de niveau module qui appellent le squelette commun (`run_item_task`), ou une
    fonction du même module qui l'appelle — transitivement. Le seul signal propagé est la BRIQUE :
    une aide qui écrit 'SUCCESS' ne fait pas d'une tâche une tâche d'élément. Seuls comptent les
    appels par NOM NU (`_run_transcription(...)`) : un appel d'attribut homonyme
    (`backend.transcribe(...)`) n'est pas la fonction du module, ni une variable locale du même nom
    (`for transcribe, … in passes`, 2026-12-31 : l'écriture au fil de la lecture se lisait
    « lifecycle »)."""
    calls = {}
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            inner = list(ast.walk(node))
            local = ({n.arg for n in inner if isinstance(n, ast.arg)}
                     | {n.id for n in inner if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)})
            calls[node.name] = {n.func.id for n in inner if isinstance(n, ast.Call)
                                and isinstance(n.func, ast.Name)} - local
    reaching = {name for name, called in calls.items() if 'run_item_task' in called}
    grew = True
    while grew:
        grew = False
        for name, called in calls.items():
            if name not in reaching and called & reaching:
                reaching.add(name)
                grew = True
    return reaching


def model_route(manifest: dict):
    """Ce qu'il faut pour composer un corps routé par MODÈLE (saveur « modèle », 2026-10-08), ou
    None : le select de catalogue du schéma principal et sa TÂCHE, le contrat de cette tâche, le
    PORT de travail de l'app (`body.ports.inputs`, groupe `travail`) que la méthode du contrat
    reçoit sous son nom, le champ fichier d'entrée de l'élément et un champ de résultat TEXTE
    déclaré. Tout se lit dans le manifeste, dans `TASK_CONTRACTS` et sur la signature du contrat
    — rien d'écrit pour une app, rien de déclaré à côté.

    Une app SANS ENTRÉE (`views_gen.card_entry` : `settings_only`, 2026-12-26) se compose aussi quand
    le contrat CRÉE un fichier : il déclare le format qu'il écrit (`OUTPUT_FORMAT`) et reçoit
    `output_path` ; `port` est alors vide et `output_format` posé. Une app dont l'entrée est FACULTATIVE
    (`settings_suffice`, 2026-12-28 : « Modélisation », une photo ou rien) de même, et son select peut
    réunir PLUSIEURS tâches : chacune a son contrat, tous écrivent le même format, et le modèle joué dit
    laquelle. `files` : ses ports, `{id: libellé}`, chacun lu par un contrat au moins."""
    body = manifest.get('body') or {}
    params = body.get('params') or {}
    primary = params.get('primary') or ''
    schema = (params.get('schemas') or {}).get(primary) or []
    select = next((p for p in schema if isinstance(p, dict) and p.get('options_source') == 'catalog'
                   and ((p.get('options_query') or {}).get('task'))), None)
    if select is None:
        return None
    tasks = [t.strip() for t in str(select['options_query']['task']).split(',') if t.strip()]
    created = _created_file_route(body, schema, primary, select, tasks)
    if created is not None:
        return created
    if len(tasks) != 1:
        return None                     # plusieurs tâches = plusieurs contrats : pas un corps unique
    contract = _task_contract(tasks[0])
    if contract is None:
        return None
    port = next((p.get('id') for p in ((body.get('ports') or {}).get('inputs') or [])
                 if isinstance(p, dict) and p.get('group') == 'travail' and p.get('id')), '')
    from wama.common.backends.manager import work_method_accepts
    proc = body.get('processing') or {}
    from .models_gen import declared_result_fields
    if not port or not work_method_accepts(contract, port):
        return None
    item = ((proc.get('model_spec') or {}).get('item') or {})
    input_field = item.get('input_field') or ''
    text_field = next((n for n, kind in declared_result_fields(body, input_field)
                       if kind == 'text'), '')
    if not (input_field and text_field and primary):
        return None
    return {'param': select['name'], 'task': tasks[0], 'schema': primary,
            'domain': dict(select['options_query']), 'port': port,
            'input_field': input_field, 'result_field': text_field,
            'params_fields': list(item.get('params_fields') or [])}


def _task_contract(task: str):
    """La classe de CONTRAT de `task` (`backend_inventory.TASK_CONTRACTS`), None sans contrat."""
    import importlib
    from wama.common.services.backend_inventory import TASK_CONTRACTS
    spec = TASK_CONTRACTS.get(task)
    try:
        return getattr(importlib.import_module(f'wama.common.backends.{spec[0]}'), spec[1]) if spec else None
    except Exception:
        return None


def _created_file_route(body: dict, schema: list, primary: str, select: dict, tasks: list):
    """La route d'un process qui CRÉE un fichier (`model_route`), ou None : les réglages suffisent
    (`views_gen.card_entry`), le contrat de CHAQUE tâche écrit le même format à la place qu'on lui donne, et
    chaque port de l'app est lu par l'un d'eux — un fichier que rien ne lirait n'a pas de corps."""
    from wama.common.backends.manager import work_method_accepts
    from .models_gen import declared_result_fields
    from .views_gen import card_entry
    contracts = [_task_contract(task) for task in tasks]
    if not (card_entry(body)['settings_suffice'] and primary and tasks and all(contracts)):
        return None
    formats = {getattr(contract, 'OUTPUT_FORMAT', '') for contract in contracts}
    files = {p['id']: p.get('label') or p['id'] for p in ((body.get('ports') or {}).get('inputs') or [])
             if isinstance(p, dict) and p.get('id')}
    item = (((body.get('processing') or {}).get('model_spec') or {}).get('item') or {})
    input_field = item.get('input_field') or ('input_file' if files else '')
    file_field = next((n for n, kind in declared_result_fields(body, input_field) if kind == 'file'), '')
    if (len(formats) != 1 or not all(formats) or not file_field
            or not all(work_method_accepts(contract, 'output_path') for contract in contracts)
            or not all(any(work_method_accepts(contract, port) for contract in contracts) for port in files)):
        return None
    return {'param': select['name'], 'task': ','.join(tasks), 'tasks': tasks, 'schema': primary,
            'domain': dict(select['options_query']), 'port': '', 'files': files,
            'output_format': formats.pop(), 'result_field': file_field,
            'seeds': [p['name'] for p in schema if p.get('type') == 'seed'],
            'params_fields': list(item.get('params_fields') or [])}


def settings_and_draw_lines(params_fields, param: str = '', domain=None,
                            app_id_expr: str = 'ctx.app_id', missing: str = '') -> list:
    """Les lignes COMMUNES d'un corps de tâche qui lisent les réglages de l'élément et tirent son
    modèle : les colonnes posées → `effective_settings` (défauts du schéma ← réglages posés), puis
    le select de catalogue `param` tiré DANS SON DOMAINE déclaré (`launch_model_choice` : le tirage
    retenu par le lancement, sinon `resolve_model_choice` ; curseur et spécialité lus au schéma),
    installé par la route (`ctx.ensure_model`). La saveur MODÈLE les
    compose ; le rôle `codegen` les reçoit telles quelles (2026-10-29, demande de Fabien : « la
    gestion du domaine et des paramètres parfaitement alignée sur les autres apps » — deux glues
    du Translator lisaient les réglages et tiraient le modèle chacune à sa façon)."""
    lines = [
        '    given = {}',
        f'    for _n in {list(params_fields or ())!r}:',
        '        _v = getattr(item, _n, None)',
        "        if _v not in (None, ''):",
        '            given[_n] = _v',
        '    opts = effective_settings(_SCH, posees=given)',
    ]
    if param:
        lines += [
            # Le DOMAINE du select utilisé (`spec=`), comme l'enhancer et le composer : une app
            # à deux selects n'en tire jamais un dans le domaine de l'autre. Et ce que CE select
            # déclare au tirage (`field=` : affinages, distants, famille détectée au lancement par
            # `ctx` — 2026-12-07 : la jumelle n'en recevait rien, le `spec=` les écartait). Sous
            # « auto », le modèle que le LANCEMENT a retenu pour ce select (`launch_model_choice`,
            # 2026-12-13 : celui sur lequel le squelette a choisi la file et l'ordonnanceur de lot
            # a groupé l'étape).
            f"    key = launch_model_choice(opts.pop('{param}', ''), app_id={app_id_expr},",
            f"                              spec={dict(domain or {})!r}, field={param!r},",
            "                              item=item, ctx=ctx)",
            '    if not key:',
            f'        raise ValueError("{missing or "aucun modèle du domaine déclaré au catalogue"}")',
            '',
            '    ctx.console(f"Modèle : {key}")',
            # Absent : la ROUTE l'installe et la tâche attend (`ctx.ensure_model`, 2026-10-18).
            '    ctx.ensure_model(key)',
        ]
    return lines


def declared_settings_and_draw(manifest: dict) -> str:
    """Le préambule COMMUN (imports compris) d'un corps de tâche de cette app, ou '' : le schéma
    principal, ses colonnes de réglage (`model_spec.item.params_fields`) et son select de
    catalogue s'il en a un. Ce que le rôle `codegen` doit recopier tel quel."""
    body = manifest.get('body') or {}
    params = body.get('params') or {}
    primary = params.get('primary') or ''
    if not primary:
        return ''
    schema = (params.get('schemas') or {}).get(primary) or []
    select = next((p for p in schema if isinstance(p, dict)
                   and p.get('options_source') == 'catalog' and p.get('options_query')), None)
    item = (((body.get('processing') or {}).get('model_spec') or {}).get('item') or {})
    imports = ['    from wama.common.utils.param_schema import effective_settings',
               f'    from .params import {primary} as _SCH']
    if select:
        imports.insert(0, '    from wama.common.utils.auto_model import launch_model_choice')
    return '\n'.join(imports + [''] + settings_and_draw_lines(
        item.get('params_fields') or (), param=(select or {}).get('name') or '',
        domain=(select or {}).get('options_query')))


def created_file_lines(route: dict, app_id: str) -> list:
    """Le corps d'un process qui CRÉE un fichier des réglages de l'élément (`model_route` sans
    port, 2026-12-26), et de l'entrée FACULTATIVE qu'il donne (`files`, 2026-12-28 : elle borne le tirage aux
    modèles qui la lisent, et un modèle nommé qui ne la lit pas se refuse avant tout calcul) : le modèle
    choisi ou tiré, la porte commune, la méthode de travail du contrat avec les réglages par leur nom et la place de sortie du squelette. La graine laissée vide est tirée
    ICI (`seed_for_launch`), et ce que le moteur a réellement joué revient par `employed` : la ligne
    d'exécution le garde, la card reste telle que l'utilisateur l'a réglée."""
    r = route
    files, several = r.get('files') or {}, len(r.get('tasks') or ()) > 1
    task = 'task' if several else repr(r['task'])
    auto_names = ', '.join(sorted([*(['entry_refusal'] if files else []), 'play_model_choice',
                                   *(['task_played'] if several else [])]))
    return [
        '    from wama.common.backends.manager import backend_instance_for_key, run_contract',
        f'    from wama.common.utils.auto_model import {auto_names}',
        '    from wama.common.utils.batch_views import own_name',
        '    from wama.common.utils.model_capabilities import catalog_capabilities',
        '    from wama.common.utils.output_naming import user_file_name',
        *(['    from wama.common.utils.generated_media import mark_as_synthetic']
          if r['output_format'] == 'glb' else []),
        ('    from wama.common.utils.param_schema import effective_settings'
         + (', seed_for_launch' if r['seeds'] else '') + ', unread_settings'),
        *(['    from pathlib import Path',
           '    from wama.common.utils.port_fields import port_files'] if files else []),
        f'    from .params import {r["schema"]} as _SCH',
        '',
        *settings_and_draw_lines(r['params_fields']),
        *[f"    opts['{n}'] = seed_for_launch(opts.get('{n}'))" for n in r['seeds']],
        f"    choice = opts.pop('{r['param']}', '')",
        *([f'    ports = {files!r}',
           '    files = {port: found[0].path for port in ports if (found := port_files(item, port))}',
           '    name = own_name(item) or next((Path(path).stem for path in files.values()), "")'] if files
          else ['    name = own_name(item)']),
        f"    source = f'{{user_file_name(name)}}.{r['output_format']}' if name else ''",
        '',
        '    def _play(key):',
        *([f'        task = task_played(key, {r["tasks"]!r})'] if several else []),
        *([f'        refusal = entry_refusal(key, files, ports, task={task})',
           '        if refusal:',
           '            raise ValueError(refusal)'] if files else []),
        '        ctx.console(f"Modèle : {key}")',
        '        ctx.ensure_model(key)',
        '        unread = unread_settings(_SCH, catalog_capabilities(key))',
        '        read = {name: value for name, value in opts.items() if name not in unread}',
        f'        engine = backend_instance_for_key(key, user=item.user, task={task})',
        f"        rel, path = ctx.output_place({r['output_format']!r}, source_name=source)",
        f"        made = run_contract(engine, output_path=path, progress_callback=ctx.progress, "
        f"{'**files, ' if files else ''}**read)",
        "        made['employed'] = {**read, **(made.get('employed') or {})}",
        # Un objet 3D créé garde la mention « synthétique » et les réglages qui le refont.
        *(['        mark_as_synthetic(path, app=ctx.app_id, model=key,',
           "                          settings=made['employed'])"] if r['output_format'] == 'glb' else []),
        '        return key, rel, made',
        '',
        f'    key, rel, made = play_model_choice(choice, _play, console=ctx.console, app_id={app_id!r},',
        f"                                       spec={dict(r['domain'] or {})!r}, field={r['param']!r},",
        '                                       item=item, ctx=ctx,'
        + (' available_inputs=list(files), consumes=list(files),' if files else ''),
        '                                       missing='
        + repr('aucun modèle installé ne part de ce que cet élément donne' if files
               else f'aucun modèle de la tâche « {r["task"]} » au catalogue') + ')',
        f"    return {{'fields': {{'{r['result_field']}': rel}}, 'output_ref': rel, 'models': [key],",
        "            'employed': made['employed'], 'label': made.get('label') or ''}",
    ]


def _instant_hole(manifest: dict, mark: str) -> list:
    """Le TROU DE GLU du résultat instantané, quand la route `instant` est déclarée (2026-10-16,
    capacité `instant_preview`) : la vue générée l'appelle sur un élément NON enregistré."""
    endpoints = (((manifest.get('body') or {}).get('processing') or {}).get('endpoints') or [])
    if 'instant' not in endpoints:
        return []
    return [
        '',
        '',
        'def instant_result(item) -> str:',
        f'    """TROU DE GLU {mark} — résultat INSTANTANÉ de la saisie, marche B.',
        '',
        '    `item` n\'est PAS enregistré (aucun id, aucun fichier) : rendre le texte du résultat à',
        '    partir de ses champs (la saisie, ses réglages), vite — la card l\'appelle pendant la',
        '    frappe. Une exception = son message affiché dans la zone de la card (502). Pas de',
        '    `ctx` ici : le label de l\'app est `item._meta.app_label`. Un résultat SONORE (nature de',
        '    sortie `audio`, la card l\'écoute au geste « Écouter ») rend la réponse EN FLUX —',
        '    `common/tts/streaming.speech_stream_response` —, que la vue passe telle quelle."""',
        f"    raise NotImplementedError('{mark} résultat instantané non généré (marche B)')",
    ]


#: Le marqueur de tout trou de glu : sa docstring commence par lui (le geste `app_sandbox glue` ne
#: remplace qu'une fonction qui le porte encore, `replace_glue_hole`).
GLUE_HOLE_MARK = 'TROU DE GLU'


def is_glue_hole(fn) -> bool:
    """`fn` est-elle encore un TROU DE GLU (marche B) — rien d'écrit à sa place ? Lu sur son marqueur,
    jamais en l'appelant : un passage qui écarte une page encore à écrire ne la déclenche pas."""
    return callable(fn) and (getattr(fn, '__doc__', None) or '').lstrip().startswith(GLUE_HOLE_MARK)


#: Les fonctions qu'une AUTRE déclaration désigne PAR CHAÎNE dans le module de tâches de l'app —
#: rôle → (signature, la déclaration qui la nomme, l'appelant dont la docstring FAIT le contrat).
#: Elles ne sont pas des tâches : rien ne les importe, un chemin pointé les résout à l'exécution.
#: Un `tasks.py` généré qui ne les porte pas laisse ces déclarations pointer dans le vide (vécu le
#: 2026-10-18 sur `converter_01`, `tests_source_ingest`). Le contrat n'est pas recopié ici : il vit
#: chez son appelant, et une copie dériverait de lui.
_DECLARED_GLUE = {
    'derive': ('inst, path, fname', "`WAMA_INGEST['derive']`",
               'wama.common.utils.source_ingest.ensure_local_input'),
    'eta': ('item', '`ProcessSpec.eta`', 'wama.common.services.process_runs.process_eta'),
    'result': ('item', '`ProcessSpec.result`',
               'wama.common.services.process_pipeline.AppPipeline.declared_result'),
    'from_selection': ('item, roles', '`ProcessSpec.from_selection`',
                       'wama.common.utils.process_views.start_on_selection'),
    'adds_parts': ('item, parts=None', '`ProcessSpec.adds_parts`', 'wama.common.services.added_parts.add'),
    'launch_models': ('item, ctx', '`ProcessSpec.launch_models`',
                      'wama.common.utils.task_skeleton._plays_remote'),
    # Les crochets d'une SURFACE (facette `surfaces`, 2026-11-10) : un chemin pointé comme les
    # autres — le trou se pose dans le module qu'il désigne (`surfaces.py` le plus souvent).
    'available': ('item', '`Surface.available`', 'wama.common.surfaces.Surface.can_open'),
    'validate': ('value', '`Surface.validate`', 'wama.common.surfaces.Surface.clean'),
}


def superseded_task_files(manifest: dict, fname: str = 'tasks.py') -> list:
    """Les modules de tâches COPIÉS que le `tasks.py` GÉNÉRÉ remplace, dans l'ordre du manifeste.

    Le manifeste déclare où vit chaque tâche de l'app (`processing.tasks[].file`) : quatre apps
    la logent dans `workers.py`, et `wama/celery.py` autodécouvre LES DEUX noms (`tasks` et
    `workers`). Une jumelle qui garde sa copie de `workers.py` à côté du `tasks.py` généré
    enregistre donc la MÊME tâche deux fois — et sa copie importe des symboles des vues
    COPIÉES (`detect_type_from_extension`) que les vues GÉNÉRÉES n'exposent pas. Mesuré le
    2026-09-22 sur `describer_01` : la substitution de `views` était refusée pour un import
    d'un module que plus rien n'appelait. Porter, c'est REMPLACER : le généré retire la copie
    (`app_sandbox substitute`), et les déclarations générées qui le désignaient le suivent
    (`generated_task_path`)."""
    proc = (manifest.get('body') or {}).get('processing') or {}
    seen, out = set(), []
    for t in (proc.get('tasks') or []):
        f = str((t or {}).get('file') or '').strip()
        if f and f != fname and f.endswith('.py') and f not in seen:
            seen.add(f)
            out.append(f)
    return out


def _task_modules(manifest: dict) -> set:
    """Les modules de tâches de l'app, au nom de module : `tasks` et ceux qu'il remplace."""
    return {'tasks'} | {f[:-3] for f in superseded_task_files(manifest)}


def split_declared_path(path: str) -> tuple:
    """`(module sans « wama. », nom, séparateur)` d'une déclaration par chaîne — chemin pointé
    (`wama.<app>.tasks._fn`, `WAMA_INGEST`) ou `module:attribut` (`<app>.tasks:fn`,
    `ProcessSpec.eta`). La seule lecture de ces deux formes côté génération : les générateurs
    et le juge de substitution d'`app_sandbox` la partagent."""
    path = str(path or '').strip()
    sep = ':' if ':' in path else '.'
    module, _, name = path.rpartition(sep)
    return (module[len('wama.'):] if module.startswith('wama.') else module), name, sep


def generated_task_path(manifest: dict, path):
    """`path` re-ciblé sur le `tasks.py` GÉNÉRÉ quand il désigne un module de tâches que le
    généré remplace (`<app>.workers:fn` → `<app>.tasks:fn`), tel quel sinon. La règle de
    `sandbox._retarget`, pour les déclarations que les GÉNÉRATEURS écrivent (`function_specs`,
    `models`) : un générateur n'émet jamais de `workers.py`."""
    if not isinstance(path, str):
        return path
    app_id = manifest.get('key') or ''
    module, name, sep = split_declared_path(path)
    old = {f'{app_id}.{m}' for m in _task_modules(manifest) - {'tasks'}}
    if module not in old:
        return path
    prefix = 'wama.' if path.strip().startswith('wama.') else ''
    return f'{prefix}{app_id}.tasks{sep}{name}'


def declared_glue(manifest: dict, steps: list, modules=None) -> list:
    """`[(nom, rôle)]` des fonctions que le manifeste et le pipeline déclarent dans le module de
    tâches de l'app : le `derive` de l'ingest, l'`eta` et le `result` de chaque process, et les
    crochets des surfaces (`surfaces_gen.SURFACE_HOOKS`, 2026-11-10).
    `modules` (noms de module de l'app) en vise un autre : `function_specs_gen` y lit les lectures
    de résultat qu'un pipeline loge dans `function_specs` (describer, reader — 2026-10-20),
    `surfaces_gen` les crochets que ses surfaces logent dans `surfaces`."""
    from .surfaces_gen import SURFACE_HOOKS, declared_surfaces
    app_id = manifest.get('key') or ''
    proc = (manifest.get('body') or {}).get('processing') or {}
    modules = {f'{app_id}.{m}' for m in (modules or _task_modules(manifest))}
    declared = [((proc.get('ingest') or {}).get('derive'), 'derive')]
    declared += [(s.get(role), role) for s in steps for role in ('eta', 'result', 'from_selection',
                                                              'adds_parts', 'launch_models')]
    declared += [(s.get(role), role) for s in declared_surfaces(manifest) if isinstance(s, dict)
                 for role in SURFACE_HOOKS]
    out = []
    for path, role in declared:
        module, name, _ = split_declared_path(path)
        if module in modules and name.isidentifier() and name not in {n for n, _ in out}:
            out.append((name, role))
    return out


def declared_glue_holes(manifest: dict, steps: list, mark: str, emitted: set,
                        modules=None) -> list:
    """Le TROU DE GLU de chaque fonction déclarée par chaîne (`declared_glue`) que le fichier
    n'émet pas déjà — même marque que les autres trous : le geste `app_sandbox glue` le remplit."""
    lines = []
    for name, role in declared_glue(manifest, steps, modules):
        if name in emitted:
            continue
        params, declaration, caller = _DECLARED_GLUE[role]
        lines += [
            '',
            '',
            f'def {name}({params}):',
            f'    """{GLUE_HOLE_MARK} {mark} — fonction DÉCLARÉE par chaîne ({declaration}), marche B.',
            '',
            f'    Contrat : la docstring de son appelant, `{caller}`."""',
            f"    raise NotImplementedError('{mark} {role} `{name}` non généré (marche B)')",
        ]
    return lines


def _common_glue_call(common: dict, proc: dict, spec: dict, body: dict = None):
    """`(module, fabrique, appel)` de la glu d'un process COMMUN que le générateur sait RENDRE
    (`COMMON_PROCESSES[…]['renders']`) : chaque argument nommé est lu au manifeste —
    `input_field` (le champ d'entrée de l'élément), `output` (la sortie déclarée du process).
    None si l'entrée n'en déclare pas, ou si un argument manque : le trou reste au rôle."""
    declared = common.get('renders')
    if not declared:
        return None
    module, factory, names = declared
    known = {'input_field': ((proc.get('model_spec') or {}).get('item') or {}).get('input_field'),
             'output': (spec.get('outputs') or [None])[0]}
    if not known['output'] and body:
        # Un process qui transforme le rendu de son amont (la Sortie) n'en déclare pas : le champ
        # est le RÉSULTAT déclaré de l'élément — la règle du générateur de vues (`_donnees`).
        from .views_gen import _donnees
        known['output'] = _donnees({'key': '', 'body': body}).get('out_file') or None
    # Un argument NOMMÉ (`domain=nature`) prend une EXPRESSION : `nature` est la nature du média de
    # l'élément — celle que ses domaines acceptent quand il n'y en a qu'une (l'audio de l'enhancer),
    # sinon sa colonne de nature déclarée (2026-11-17, la glu de sortie de l'enhancer réel) ;
    # `ctx.…` est une expression du squelette, écrite telle quelle.
    # Les natures des domaines de CET élément (ceux à routes propres sont à d'autres éléments),
    # dans l'ordre de leur déclaration : la première est le repli d'un élément sans nature posée.
    natures = list(dict.fromkeys(
        t for d in ((body or {}).get('modes') or {}).get('domains') or [] if not d.get('route_prefix')
        for t in d.get('accepts') or []))
    nature_field = proc.get('backend_nature_field') or 'media_type'
    expressions = {'nature': (repr(natures[0]) if len(natures) == 1 else
                              f"(lambda item: getattr(item, {nature_field!r}, '') or {natures[0]!r})"
                              if natures else None)}
    args = []
    for name in names:
        keyword, _, source = name.partition('=')
        if source:
            value = source if source.startswith('ctx.') else expressions.get(source)
            if not value:
                return None
            args.append(f'{keyword}={value}')
        elif known.get(name):
            args.append(repr(known[name]))
        else:
            return None
    return module, factory, f"{factory}({', '.join(args)})"


def render_tasks(manifest: dict) -> tuple:
    """(source, raison) — fichier mince complet, ou (None, raison) si la facette ne porte pas
    de quoi le rendre (tasks lifecycle + item_model). Jamais de fichier partiel."""
    from ..builtin.app import _GEN_MARK
    from .views_gen import element_bodies
    app_id = manifest.get('key')
    # UN ÉLÉMENT PAR DOMAINE À ROUTES PROPRES (`ROUTE §11 #42`, reste ii, 2026-11-16) : chaque
    # élément a sa tâche, sur SON modèle, sous SA surface (`enhancer.audio` dans l'enhancer réel) —
    # le reste du gabarit est le même, lu sur le corps de l'élément (`views_gen.element_bodies`).
    elements = element_bodies(manifest.get('body') or {}, app_id)
    proc = elements[0][2].get('processing') or {}
    item_model = proc.get('item_model')
    taches = [t for t in (proc.get('tasks') or []) if t.get('lifecycle')]
    if not item_model:
        return None, 'processing.item_model absent (DetailRegistry non renseigné ?)'
    if not taches:
        return None, 'aucune tâche lifecycle déclarée (processing.tasks)'

    mark = _GEN_MARK.format(app_id=app_id)
    label = manifest.get('name') or app_id.title()
    lignes = [
        '"""',
        f"{mark} — tasks.py GÉNÉRÉ par write_back_app (facette processing, gabarit A2b).",
        '',
        'Fichier MINCE : le squelette (gardes, progress, chrono, statuts, ETA, console,',
        'notifications) vient de la brique commune task_skeleton ; la GLU de chaque tâche est',
        'un TROU à remplir (marche B — corps de backend depuis le manifeste composé).',
        'Ne pas éditer le squelette à la main : rejouer write_back après modification du',
        'manifeste ; remplir uniquement les corps `_process_*`.',
        '"""',
        'from celery import shared_task',
        '',
        'from .models import ' + ', '.join(dict.fromkeys(
            (b.get('processing') or {}).get('item_model') for _s, _p, b in elements
            if (b.get('processing') or {}).get('item_model'))),
        '',
    ]
    # ── Marche B1 (2026-09-02) : le corps se COMPOSE quand le manifeste route ─────────────
    # `processing.backend_routes` (déclaré `backends/__init__.ROUTES` de l'app source) donne
    # nature → chemin du callable au CONTRAT COMMUN. Le corps généré n'écrit RIEN à la main :
    # résolution du backend par la nature de l'item, valeurs effectives par la brique commune
    # (modèle événementiel §23.2quater : la tâche lit les COLONNES). Sans routes déclarées,
    # le stub NotImplementedError demeure (marche B non applicable à cette app — un trou
    # marqué vaut mieux qu'une invention).
    #
    # DEUX SAVEURS depuis le 2026-09-03 (2ᵉ app routée : describer), déclarées par
    # `processing.backend_result` (← `backends/__init__.RESULT` de l'app source) :
    #   'file' (défaut — pilote converter) : le backend ÉCRIT output_path, la tâche range le
    #        chemin dans output_file, sortie au domicile de l'utilisateur (`app_media_dir`) ;
    #   'text' (describer) : le backend REND le texte, la tâche le persiste dans la colonne
    #        `field` déclarée, et publie l'aperçu PARTIEL (during_preview) au fil de l'eau.
    from wama.common.manifests.codegen.pipeline_decl import declared_pipeline, process_specs
    _pipeline, _functions = declared_pipeline(app_id)
    _steps = process_specs(_pipeline) if _pipeline else []
    emitted = set()
    for _surface, _prefix, _body in elements:
        # Les valeurs de L'ÉLÉMENT (son modèle, ses tâches, son schéma, son modèle de données) ;
        # la clé de l'app reste celle du pipeline et des modules.
        proc = _body.get('processing') or {}
        item_model = proc.get('item_model')
        element_tasks = [t for t in (proc.get('tasks') or []) if t.get('lifecycle')]
        run_id = _surface or app_id
        manifest_element = {**manifest, 'body': _body}
        routes = (proc.get('backend_routes') or {})
        schema_symbole = ((manifest_element.get('body') or {}).get('params') or {}).get('primary') or ''
        spec_item = ((proc.get('model_spec') or {}).get('item') or {})
        params_fields = list(spec_item.get('params_fields') or [])
        result_decl = proc.get('backend_result') or {'kind': 'file'}
        result_kind = result_decl.get('kind') or 'file'
        result_field = result_decl.get('field') or ''
        nature_champ = (proc.get('backend_nature_field')
                        or ('media_type' if 'media_type' in params_fields else ''))
        compose = bool(routes and schema_symbole and nature_champ
                       and (result_kind == 'file' or result_field))
        # Saveur « MODÈLE » (2026-10-08) : sans ROUTES, une app dont le schéma choisit un modèle du
        # catalogue PAR TÂCHE (`options_query.task`) se compose sur la porte commune — tirage « auto »
        # dans le domaine déclaré, backend dérivé de la clé (`backend_instance_for_key`, modèles
        # distants compris), méthode de travail du contrat (`run_contract`). Sa glu n'est plus que
        # le backend lui-même.
        by_model = None if routes else model_route(manifest_element)

        # ── App à PLUSIEURS process (2026-10-05, patron composer — décision n°11, ROUTE §10.6) ──
        # Le pipeline se lit par la CLÉ de l'app (`pipeline_decl`, jamais une facette du manifeste
        # `app`). Une tâche, des glus : `run_item_task(pipeline=, processes=, only=)` joue les process
        # retenus, `process=` borne le lancement (▶ d'un process, `steps_to_run(only=)`) — défaut
        # `None` : un worker en service qui ne connaît pas l'argument reste compatible.
        # Un pipeline d'UN process passe par ici aussi (2026-12-26) : sa ligne d'exécution garde ce qu'il a joué.
        if _steps and len(element_tasks) == 1:
            fn = element_tasks[0]['function']
            name_kw = f", name='{element_tasks[0]['task_name']}'" if element_tasks[0].get('task_name') else ''
            glus = ', '.join(f"'{s['key']}': _process_{fn}_{s['key']}" for s in _steps)
            lignes += [
                '',
                f'@shared_task(bind=True{name_kw})',
                f'def {fn}(self, item_id: int, process: str | None = None):',
                '    """Tâche de la card : joue son PIPELINE (`function_specs.PIPELINE`). `process` : ▶ d\'UN',
                '    process — lui et ses seuls amonts périmés (`steps_to_run(only=)`)."""',
                '    from wama.common.utils.task_skeleton import run_item_task',
                '    from .function_specs import PIPELINE',
                f"    run_item_task(self, app_id='{run_id}', model={item_model}, item_id=item_id,",
                f'                  pipeline=PIPELINE, processes={{{glus}}},',
                f"                  only=process, notify_label='{label}')",
            ]
            from wama.common.manifests.codegen.pipeline_decl import COMMON_PROCESSES
            for s in _steps:
                if len(_steps) == 1 and by_model and by_model.get('output_format'):
                    # Le seul process d'une app dont les RÉGLAGES SUFFISENT et dont le contrat crée un fichier : son corps
                    # se compose en entier, aucune glu à écrire.
                    lignes.extend([
                        '',
                        '',
                        f'def _process_{fn}_{s["key"]}(item, ctx):',
                        f'    """CORPS COMPOSÉ {mark} — process `{s["key"]}` ({s["label"] or s["key"]}) : le',
                        f'    select `{by_model["param"]}` choisit un modèle de la tâche `{by_model["task"]}`, le',
                        '    CONTRAT de cette tâche crée le fichier à partir des réglages de l\'élément ('
                        + ('et de' if by_model.get('files') else 'aucune'),
                        ('    son entrée facultative' if by_model.get('files') else '    entrée')
                        + '). La tâche lit les COLONNES (modèle événementiel §23.2quater)."""',
                        *created_file_lines(by_model, app_id),
                    ])
                    continue
                outputs = ', '.join(s['outputs']) or '(aucune déclarée)'
                ups = ', '.join(s['depends_on']) or 'aucun'
                common = COMMON_PROCESSES.get(s['key'])
                rendered = (_common_glue_call(common, proc, s, manifest_element.get('body'))
                            if common else None)
                if rendered:
                    # Process COMMUN dont la brique ne demande que des noms du manifeste : sa glu est
                    # RENDUE ici, pas laissée au rôle `codegen` (`COMMON_PROCESSES[…]['renders']`).
                    module, factory, call = rendered
                    lignes.extend([
                        '',
                        '',
                        f'def _process_{fn}_{s["key"]}(item, ctx):',
                        f'    """Process COMMUN « {common["label"]} » (amont : {ups}) — glu RENDUE par le '
                        'générateur',
                        f'    (`pipeline_decl.COMMON_PROCESSES`) : {common["does"]}."""',
                        f'    from {module} import {factory}',
                        f'    return {call}(item, ctx)',
                    ])
                    continue
                if common:
                    # Process COMMUN (`pipeline_decl.COMMON_PROCESSES`) : sa glu est la brique — le
                    # trou ne demande que ses arguments, jamais un traitement réécrit.
                    lignes += [
                        '',
                        '',
                        f'def _process_{fn}_{s["key"]}(item, ctx):',
                        f'    """TROU DE GLU {mark} — process COMMUN « {common["label"]} » (amont : {ups}), '
                        'marche B.',
                        '',
                        f'    Sa glu est la brique `{common["glue"]}`',
                        f'    — {common["does"]}. Sortie(s) DÉCLARÉE(S) : {outputs}. Rien d\'autre."""',
                        f"    raise NotImplementedError('{mark} process {s['key']} non généré (marche B)')",
                    ]
                    continue
                lignes += [
                    '',
                    '',
                    f'def _process_{fn}_{s["key"]}(item, ctx):',
                    f'    """TROU DE GLU {mark} — process `{s["key"]}` ({s["label"] or s["key"]}), marche B.',
                    '',
                    f'    Amont(s) : {ups}. Sortie(s) DÉCLARÉE(S) : {outputs} — un FICHIER de la card,',
                    '    rendu sous `fields` ET sous `output_ref` (le chemin relatif) : c\'est son empreinte',
                    '    qui périme l\'aval quand cette sortie est remplacée. Contrat `task_skeleton` :',
                    '    ctx.progress/ctx.console/ctx.app_id ; retour {fields, output_ref, label, models} ;',
                    # Une entrée déclarée reçue COUPÉE (`cut_inputs`, 2026-11-29) : ses plages
                    # gardées se lisent par le squelette et vont au moteur (aucun fichier coupé).
                    *([f"    les plages gardées de {', '.join(repr(p) for p in s['cut_inputs'])} se "
                       f"lisent par `ctx.kept_ranges(port)` et vont au moteur (`kept=`) ;"]
                      if s.get('cut_inputs') else []),
                    # Un réglage joué DANS LE TEMPS (`over_time`, 2026-12-06) : sa valeur à l'instant
                    # (image par image) ou ses tranches se lisent par le squelette, jamais sur la card.
                    *([f"    {', '.join(repr(n) for n in s['over_time'])} varie(nt) dans le temps : "
                       f"`ctx.setting_at(nom, t)` (image par image) ou `ctx.setting_slices(nom, "
                       f"début, fin)` (par tranches), `ctx.tracked_settings()` ;"]
                      if s.get('over_time') else []),
                    '    une exception = FAILURE de la card."""',
                    f"    raise NotImplementedError('{mark} process {s['key']} non généré (marche B)')",
                ]
            emitted |= {fn} | {f'_process_{fn}_{s["key"]}' for s in _steps}
            continue

        for t in element_tasks:
            fn = t['function']
            name_kw = f", name='{t['task_name']}'" if t.get('task_name') else ''
            lignes += [
                '',
                f'@shared_task(bind=True{name_kw})',
                f'def {fn}(self, item_id: int):',
                '    from wama.common.utils.task_skeleton import run_item_task',
                f"    run_item_task(self, app_id='{run_id}', model={item_model}, item_id=item_id,",
                f"                  process=_process_{fn}, notify_label='{label}')",
                '',
                '',
            ]
            if compose and result_kind == 'text':
                lignes += [
                    f'def _process_{fn}(item, ctx):',
                    f'    """CORPS COMPOSÉ {mark} — marche B1, saveur TEXTE : routage nature→backend',
                    '    du MANIFESTE (processing.backend_routes ← backends/__init__.ROUTES), appel au',
                    '    CONTRAT COMMUN « texte » — le backend REND le texte, la tâche le persiste',
                    '    dans la colonne déclarée (processing.backend_result). Import RELATIF AU',
                    '    PAQUET : la jumelle résout SES copies de backends/ sans citer aucun nom',
                    '    d\'app. La tâche lit les COLONNES (modèle événementiel §23.2quater)."""',
                    '    from wama.common.backends.manager import route_for_nature',
                    '    from wama.common.utils.param_schema import effective_settings',
                    '    from wama.common.utils.preview_utils import publish_partial_text',
                    f'    from .params import {schema_symbole} as _SCH',
                    '',
                    f'    routes = {routes!r}',
                    f"    nature = (getattr(item, '{nature_champ}', '') or '').strip()",
                    '    backend = route_for_nature(__package__, nature, routes=routes)',
                    '    fonc = backend.__name__',
                    '',
                    '    posees = {}',
                    f'    for _n in {params_fields!r}:',
                    '        _v = getattr(item, _n, None)',
                    "        if _v not in (None, ''):",
                    '            posees[_n] = _v',
                    f"    opts = effective_settings(_SCH, posees=posees, contexte={{'{nature_champ}': nature}})",
                    '',
                    f'    ctx.console(f"Traitement ({{fonc}}) : {{nature}}")',
                    '    texte = backend(item.input_file.path, options=opts,',
                    '                    progress_callback=ctx.progress,',
                    f"                    partial_callback=lambda t: publish_partial_text('{run_id}', item.pk, t),",
                    '                    console=ctx.console)',
                    f"    return {{'fields': {{'{result_field}': texte}}}}",
                ]
            elif by_model and by_model.get('output_format'):
                lignes.extend([
                    f'def _process_{fn}(item, ctx):',
                    f'    """CORPS COMPOSÉ {mark} — marche B1, saveur MODÈLE SANS ENTRÉE : le contrat de la',
                    f'    tâche `{by_model["task"]}` crée le fichier à partir des réglages de l\'élément."""',
                    *created_file_lines(by_model, app_id),
                ])
            elif by_model:
                r = by_model
                lignes += [
                    f'def _process_{fn}(item, ctx):',
                    f'    """CORPS COMPOSÉ {mark} — marche B1, saveur MODÈLE : le select `{r["param"]}`',
                    f'    choisit un modèle du catalogue pour la tâche `{r["task"]}` ; « auto » tire dans ce',
                    '    domaine déclaré et passe au suivant si le tiré échoue (`play_model_choice`), la porte',
                    '    commune dérive le backend de la clé (modèles distants compris) et appelle la méthode',
                    '    de travail de son CONTRAT avec les réglages de',
                    f'    l\'élément par leur nom, et son fichier par celui de son PORT (`{r["port"]}`). La',
                    '    tâche lit les COLONNES (modèle événementiel §23.2quater)."""',
                    '    from wama.common.backends.manager import backend_instance_for_key, run_contract',
                    '    from wama.common.utils.auto_model import play_model_choice',
                    '    from wama.common.utils.param_schema import effective_settings',
                    '    from wama.common.utils.preview_utils import publish_partial_text',
                    f'    from .params import {r["schema"]} as _SCH',
                    '',
                    *settings_and_draw_lines(r['params_fields']),
                    f"    choice = opts.pop('{r['param']}', '')",
                    '',
                    '    def _play(key):',
                    '        ctx.console(f"Modèle : {key}")',
                    # Absent : la ROUTE l'installe et la tâche attend — une attente n'est pas un échec.
                    '        ctx.ensure_model(key)',
                    # Sous le CONTRAT de la tâche du select (2026-12-18) : un modèle qui l'exerce en
                    # SECONDAIRE (un modèle de conversation qui voit, pour lire) y est proposé, et
                    # n'a pas cette tâche pour principale — sans elle, la porte prendrait la sienne.
                    f'        engine = backend_instance_for_key(key, user=item.user, task={r["task"]!r})',
                    f'        text = run_contract(engine, {r["port"]}=item.{r["input_field"]}.path,',
                    '                            progress_callback=ctx.progress,',
                    f"                            on_partial=lambda t: publish_partial_text('{run_id}', item.pk, t),",
                    '                            **opts)',
                    '        if not isinstance(text, str):',
                    '            raise TypeError(f"{type(engine).__name__} ne rend pas de texte")',
                    '        return key, text',
                    '',
                    # Le DOMAINE du select utilisé (`spec=`) : une app à deux selects n'en tire jamais un
                    # dans le domaine de l'autre. Et ce que CE select déclare au tirage (`field=` :
                    # affinages, distants, famille détectée au lancement par `ctx` — 2026-12-07).
                    f'    key, text = play_model_choice(choice, _play, console=ctx.console, app_id={app_id!r},',
                    f"                                  spec={dict(r['domain'] or {})!r}, field={r['param']!r},",
                    '                                  item=item, ctx=ctx,',
                    '                                  missing='
                    + repr(f'aucun modèle de la tâche « {r["task"]} » au catalogue') + ')',
                    f"    return {{'fields': {{'{r['result_field']}': text}}, 'models': [key]}}",
                ]
            elif compose:
                from .views_gen import _donnees
                _shape = _donnees(manifest_element)
                source_field = _shape.get('input_field') or 'input_file'
                source_name_expr = (f'item.{_shape["name_field"]}' if _shape.get('name_field')
                                    else f"(item.{source_field}.name or '').rsplit('/', 1)[-1]")
                lignes += [
                    f'def _process_{fn}(item, ctx):',
                    f'    """CORPS COMPOSÉ {mark} — marche B1 : routage nature→backend du MANIFESTE',
                    '    (processing.backend_routes ← backends/__init__.ROUTES), appel au CONTRAT',
                    '    COMMUN des backends. Import RELATIF AU PAQUET : la jumelle résout SES',
                    '    copies de backends/ sans citer aucun nom d\'app. La tâche lit les COLONNES',
                    '    (modèle événementiel §23.2quater) — le preset s\'écrit au clic, pas ici."""',
                    '    from wama.common.backends.manager import route_for_nature',
                    '    from wama.common.utils.param_schema import effective_settings',
                    f'    from .params import {schema_symbole} as _SCH',
                    '',
                    f'    routes = {routes!r}',
                    f"    nature = (getattr(item, '{nature_champ}', '') or '').strip()",
                    '    backend = route_for_nature(__package__, nature, routes=routes)',
                    '    fonc = backend.__name__',
                    "    fmt = (getattr(item, 'output_format', '') or '').strip().lower()",
                    '    if not fmt:',
                    '        raise ValueError("format de sortie manquant — régler la card avant de lancer")',
                    '',
                    '    posees = {}',
                    f'    for _n in {params_fields!r}:',
                    '        _v = getattr(item, _n, None)',
                    "        if _v not in (None, ''):",
                    '            posees[_n] = _v',
                    f"    opts = effective_settings(_SCH, posees=posees, contexte={{'{nature_champ}': nature}})",
                    '',
                    # La PLACE et le NOM de la sortie viennent de la brique du squelette
                    # (`ctx.output_place` : domicile de l'app, règle commune de nommage), comme dans
                    # les glues des apps réelles (2026-10-22). Ce gabarit émettait d'abord
                    # `f"<app>/{item.user_id}/output/"` (l'ancien domicile, relevé le 2026-09-22), puis
                    # `app_media_dir` + `compose_output_name` à la main (relevé le 2026-10-07).
                    # Le NOM de la source : la règle du générateur de vues (`views_gen._donnees` :
                    # la colonne de nom déclarée, sinon le nom du fichier d'entrée) — ce gabarit
                    # supposait la colonne `input_filename` de son pilote (le converter), absente
                    # de l'enhancer (relevé le 2026-11-17 au geste `enhancer_01.processing`).
                    f'    source_name = {source_name_expr}',
                    '    rel, path = ctx.output_place(fmt, source_name=source_name)',
                    '',
                    '    ctx.console(f"Conversion : {source_name} → .{fmt} ({fonc})")',
                    f'    said = backend(item.{source_field}.path, path, fmt,',
                    '                   options=opts, progress_callback=ctx.progress)',
                    '    if isinstance(said, str):      # ce que le moteur a fait et mesuré',
                    '        ctx.console(said)',
                    "    return {'fields': {'output_file': rel},",
                    '            \'label\': f".{fmt}"}',
                ]
            else:
                lignes += [
                    f'def _process_{fn}(item, ctx):',
                    f'    """TROU DE GLU {mark} — corps de backend à générer (marche B).',
                    '',
                    '    Contrat (task_skeleton) : ctx.progress/ctx.console ; retour {fields, eta,',
                    '    label} ; une exception = FAILURE ; nettoyage d\'échec ici.',
                    '',
                    '    ⚠ Les VALEURS de réglage se lisent par la brique commune (2026-09-01) :',
                    '        from wama.common.utils.param_schema import effective_settings',
                    '        opts = effective_settings(PARAMS_JSON, posees=…, preset=…, contexte=…)',
                    '    — défauts du schéma ← preset ← réglages POSÉS. Ne PAS relire un défaut en dur',
                    '    dans le corps (`opts.get(\'x\', 12)`) : c\'est la 3ᵉ copie du même défaut, et',
                    '    c\'est exactement ce que cette brique vient de résorber (ROADMAP §23.2bis)."""',
                    f"    raise NotImplementedError('{mark} corps de backend non généré (marche B)')",
                ]
        emitted |= {n for t in element_tasks for n in (t['function'], f"_process_{t['function']}")}
    lignes.extend(declared_glue_holes(manifest, _steps, mark, emitted))
    lignes.extend(_instant_hole(manifest, mark))
    lignes.append('')
    return '\n'.join(lignes), None
