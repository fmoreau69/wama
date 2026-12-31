"""
Gabarit `function_specs.py` — le PIPELINE d'une app à plusieurs process (2026-10-05, session Writer).

Le patron est celui du pilote composer (`wama/composer/function_specs.py`, décision n°11 de
`WAMA_APP_GENERATION_ROUTE.md §10.6`) : chaque process un `FunctionSpec binding: app` du
catalogue, le registre déclaré par `register_app_pipeline`. Ce gabarit le REND depuis les
manifestes `pipeline` et `function` de l'app (`pipeline_decl`), au lieu de le faire écrire à la main.

Ce qui est rendu, et rien d'autre :
  • un `FunctionSpec` par process (nom, description, catégorie, ports — ceux du manifeste) ;
  • `PIPELINE = register_app_pipeline(...)` : un `ProcessSpec` par nœud (dépendances = liens,
    réglages surveillés, degré, part de barre, sorties déclarées, ETA et résultat lisible) ;
  • `model_of` — « le modèle que la card demande » — DÉRIVÉ du select de modèle du schéma
    (`options_source: catalog`) : `None` sous « auto », la tâche tranchera.
Ce qui n'est PAS rendu : `applies` / `available` (logique de moteur — un process qui n'a pas
toujours lieu s'écrit à la main, comme le `plan` du composer) ; le corps des process (la GLU,
`tasks.py`, marche B). Ce qui réserve un process à un DOMAINE de l'app, en revanche, est une
donnée du manifeste (`process.domains`) et se rend (2026-11-14).

Le LABEL de l'app n'est jamais écrit en dur : le module le lit de son propre nom de paquet. Une
jumelle (`writer_01`) déclare donc ses fonctions `writer_01.<process>` et son pipeline sous
`writer_01` — piège vécu par la 1ʳᵉ glu du Writer (`'writer'` en dur, cible de prompt perdue).
"""
from __future__ import annotations

from wama.common.manifests.codegen.pipeline_decl import (COMMON_PROCESSES, declared_pipeline,
                                                         process_specs, schema_stales)
from wama.common.manifests.codegen.tasks_gen import generated_task_path

def _declared_by_brick(spec: dict) -> bool:
    """Ce process est-il un process COMMUN que sa brique DÉCLARE (`COMMON_PROCESSES[…]['spec']`,
    la « Sortie ») ? Un process commun sans fabrique (l'OCR) se déclare au manifeste."""
    return bool((COMMON_PROCESSES.get(spec['key']) or {}).get('spec'))


def _category_names() -> set:
    """Les catégories du catalogue, DÉRIVÉES de `FunctionCategory` (une liste recopiée ici les
    doublait — revérification du 2026-10-05)."""
    from wama.common.catalog.function_catalog import FunctionCategory
    return {v for k, v in vars(FunctionCategory).items() if k.isupper() and isinstance(v, str)}


def _port(p: dict) -> str:
    args = [repr(p['key']), repr(p.get('data_type') or 'document')]
    if p.get('optional'):
        args.append('optional=True')
    if p.get('cardinality') and p.get('cardinality') != 'one':
        args.append(f"cardinality={p['cardinality']!r}")
    if p.get('group') and p.get('group') != 'travail':
        args.append(f"group={p['group']!r}")
    if p.get('description'):
        args.append(f"description={p['description']!r}")
    return f"PortSpec({', '.join(args)})"


def _model_field(manifest: dict) -> str:
    """Le select de modèle du schéma (`options_source: catalog`), ou ''."""
    params = (manifest.get('body') or {}).get('params') or {}
    schema = (params.get('schemas') or {}).get(params.get('primary') or '') or []
    return next((f.get('name') for f in schema
                 if isinstance(f, dict) and f.get('options_source') == 'catalog'), '') or ''


def _pipeline_task(manifest: dict, specs: list, functions: dict) -> tuple:
    """`(tâche, '')` qui porte le pipeline, ou `('', raison)`. C'est celle que les process
    DÉCLARENT (`impl` de leurs manifestes `function` : la même pour tous) ; elle doit être une
    tâche du cycle de vie d'un élément, la seule forme que le `tasks.py` généré émet. Sans `impl`
    déclaré, l'unique tâche lifecycle. Jusqu'au 2026-10-20, seule cette seconde règle existait :
    le reader et l'enhancer, deux tâches lifecycle chacun, n'avaient pas de `function_specs`."""
    from wama.common.manifests.codegen.tasks_gen import split_declared_path
    proc = (manifest.get('body') or {}).get('processing') or {}
    lifecycle = [t['function'] for t in proc.get('tasks') or [] if t.get('lifecycle')]
    declared = {split_declared_path((functions[s['function']].get('body') or {}).get('impl'))[1]
                for s in specs} - {''}
    if len(declared) > 1:
        return '', f"les process déclarent plusieurs tâches (`impl`) : {', '.join(sorted(declared))}"
    if declared:
        task = declared.pop()
        if task not in lifecycle:
            return '', (f"la tâche déclarée par les process (`{task}`) n'est pas une tâche lifecycle "
                        f"(déclarées : {lifecycle})")
        return task, ''
    if len(lifecycle) != 1:
        return '', f"une tâche lifecycle attendue pour porter le pipeline (déclarées : {lifecycle})"
    return lifecycle[0], ''


def render_function_specs(manifest: dict) -> tuple:
    """(source, raison) — `function_specs.py` complet, ou (None, raison) sans pipeline déclaré."""
    from ..builtin.app import _GEN_MARK
    app_key = manifest.get('key') or ''
    pipeline, functions = declared_pipeline(app_key)
    if not pipeline:
        return None, f"aucun pipeline déclaré pour {app_key} (app à un seul process — le cas normal)"
    # Un pipeline d'UN process s'admet depuis le 2026-12-26 : c'est sa ligne d'exécution qui garde le
    # modèle et les réglages TIRÉS qu'un lancement a joués (`process_pipeline.applied_settings` — la
    # graine d'un personnage), et rien d'autre ne les retient. Une app qui n'a rien à retenir n'en
    # déclare toujours pas.
    specs = process_specs(pipeline)
    if not specs:
        return None, 'pipeline déclaré sans aucun process'
    missing = [s['key'] for s in specs if not s['function']]
    if missing:
        return None, f"nœud(s) sans fonction déclarée : {', '.join(missing)}"
    unknown = [s['function'] for s in specs if s['function'] not in functions]
    if unknown:
        return None, f"fonction(s) sans manifeste `function` : {', '.join(unknown)}"
    task, why = _pipeline_task(manifest, specs, functions)
    if not task:
        return None, why
    # La catégorie est le RÔLE du process (position commune du 05/10) : une catégorie absente ou
    # inconnue se refuse en le disant — elle devenait `transform` sans un mot.
    categories = _category_names()
    wrong = [f"{s['function']} ({((functions[s['function']].get('body') or {}).get('category'))!r})"
             for s in specs
             if str((functions[s['function']].get('body') or {}).get('category') or '').lower()
             not in categories]
    if wrong:
        return None, (f"catégorie absente ou inconnue : {', '.join(wrong)} "
                      f"(connues : {', '.join(sorted(categories))})")
    model_field = _model_field(manifest)
    mark = _GEN_MARK.format(app_id=app_key)

    lines = [
        '"""',
        f"{mark} — function_specs.py GÉNÉRÉ (gabarit function_specs_gen, patron composer).",
        '',
        f"Le PIPELINE de l'app : {len(specs)} process, chacun un `FunctionSpec binding: app` du catalogue",
        'commun, le registre déclaré par `register_app_pipeline` (décision n°11, ROUTE §10.6).',
        'Source : les manifestes `pipeline` et `function` de l\'app. Ne pas éditer : régénérer.',
        '"""',
        'from wama.common.catalog.function_catalog import (Binding, FunctionCategory as FC, FunctionSpec,',
        '                                                  PortSpec, register)',
        'from wama.common.services.process_pipeline import ProcessSpec, register_app_pipeline',
        *(['from wama.common.services.output_process import output_spec']
          if any(_declared_by_brick(s) for s in specs) else []),
        '',
        "#: Le LABEL réel de l'app (jumelle comprise), lu de son paquet — jamais écrit en dur.",
        "_APP = __name__.rsplit('.', 2)[-2]",
        f"_IMPL = f'{{_APP}}.tasks:{task}'",
        '',
    ]
    for s in specs:
        body = functions[s['function']].get('body') or {}
        f_manifest = functions[s['function']]
        category = str(body.get('category')).lower()
        tags = list(body.get('tags') or [])
        inputs = ', '.join(_port(p) for p in body.get('inputs') or [])
        outputs = ', '.join(_port(p) for p in body.get('outputs') or [])
        lines += [
            '',
            'register(FunctionSpec(',
            f"    key=f'{{_APP}}.{s['key']}', name={(f_manifest.get('name') or s['key'])!r},",
            f"    description={(f_manifest.get('description') or '')!r},",
            f"    category=FC.{category.upper()}, binding=Binding.APP, app=_APP, impl=_IMPL,",
            f"    tags={tags!r},",
            f"    inputs=[{inputs}],",
            f"    outputs=[{outputs}]))",
        ]
    if model_field:
        lines += [
            '',
            '',
            'def _requested_model(item):',
            '    """Le modèle que la card DEMANDE : `None` sous « auto » — connu au lancement seulement."""',
            '    from wama.common.utils.auto_model import is_auto',
            f"    value = getattr(item, {model_field!r}, '') or ''",
            '    return None if is_auto(value) else value',
        ]
    # Les fonctions que le pipeline DÉCLARE dans ce module même (le `result` du describer et du
    # reader, `<app>.function_specs:transcript_text`) : un trou de glu chacune, comme `tasks_gen`
    # pour les siennes — sans lui, la déclaration rendue pointait dans le vide (2026-10-20, ③).
    from wama.common.manifests.codegen.tasks_gen import declared_glue_holes
    lines += declared_glue_holes(manifest, specs, mark, {'_requested_model'},
                                 modules={'function_specs'})
    # `watched` ne garde que les champs HORS schéma : un réglage du schéma déclare lui-même les
    # process qu'il périme (`Param.stales`, 2026-10-05) et `AppPipeline.watched_of` réunit les
    # deux. Un pipeline EXPORTÉ porte l'union ; on en retire ce que le schéma dit déjà — la
    # lecture, côté manifeste, de `process_pipeline.declared_stales`.
    declared = schema_stales(manifest)
    for s in specs:
        s['watched'] = [w for w in s['watched'] if w not in declared.get(s['key'], ())]
    lines += ['', '', 'PIPELINE = register_app_pipeline(_APP, (']
    for s in specs:
        if _declared_by_brick(s):
            # Un process COMMUN déclaré par sa brique (la « Sortie » : réglages de sortie
            # surveillés, toujours joué) — jamais recopié champ par champ.
            share = f", share={s['share']}" if s['share'] != 1 else ''
            domains = f", domains={tuple(s['domains'])!r}" if s.get('domains') else ''
            lines.append(f"    output_spec(depends_on={tuple(s['depends_on'])!r}{share}{domains}),")
            continue
        args = [repr(s['key'])]
        if s['label']:
            args.append(f"label={s['label']!r}")
        if s['depends_on']:
            args.append(f"depends_on={tuple(s['depends_on'])!r}")
        if s['watched']:
            args.append(f"watched={tuple(s['watched'])!r}")
        if s['degree'] != 'required':
            args.append(f"degree={s['degree']!r}")
        if s['gpu']:
            args.append('gpu=True')
        if s.get('card_model'):
            args.append('card_model=True')
        if s['share'] != 1:
            args.append(f"share={s['share']}")
        if s['outputs']:
            args.append(f"outputs={tuple(s['outputs'])!r}")
        if s['toggle']:
            args.append(f"toggle={s['toggle']!r}")
        # Les étapes qui IMPOSENT celle-ci quand elles sont activées (2026-11-18) : des clés de
        # process du même manifeste — une donnée, rendue comme l'interrupteur.
        if s.get('required_by_steps'):
            args.append(f"required_by_steps={tuple(s['required_by_steps'])!r}")
        if s.get('domains'):
            args.append(f"domains={tuple(s['domains'])!r}")
        if s.get('upstream_switch'):
            args.append(f"upstream_switch={s['upstream_switch']!r}")
        # Les types qu'il aiguille (2026-11-18) — vide : tous ceux que l'étape consomme.
        if s.get('switched_types'):
            args.append(f"switched_types={tuple(s['switched_types'])!r}")
        # Une ETA ou un résultat logés dans un module de tâches que le `tasks.py` GÉNÉRÉ remplace
        # (`workers`) le suivent : sinon la déclaration pointe un module retiré.
        if s.get('eta'):
            args.append(f"eta={generated_task_path(manifest, s['eta'])!r}")
        if s.get('result'):
            args.append(f"result={generated_task_path(manifest, s['result'])!r}")
        if s.get('result_format'):
            args.append(f"result_format={s['result_format']!r}")
        if s.get('checks'):
            args.append(f"checks={tuple(s['checks'])!r}")
        if s.get('writes'):
            args.append(f"writes={tuple(s['writes'])!r}")
        # Ce que le process prend d'une SÉLECTION de cards dérivées (2026-11-16) : un chemin déclaré,
        # comme l'ETA — il suit le module de tâches généré.
        if s.get('from_selection'):
            args.append(f"from_selection={generated_task_path(manifest, s['from_selection'])!r}")
        # Les modèles que l'étape jouera, lus avant de choisir sa file (2026-12-25) : même chemin.
        if s.get('launch_models'):
            args.append(f"launch_models={generated_task_path(manifest, s['launch_models'])!r}")
        # Les ports que le process reçoit tels que la card les a COUPÉS (2026-11-29).
        if s.get('cut_inputs'):
            args.append(f"cut_inputs={tuple(s['cut_inputs'])!r}")
        # Le process compose les cards dérivées : le réglage qui dit leurs états (2026-12-02).
        if s.get('composes_derived'):
            args.append(f"composes_derived={str(s['composes_derived'])!r}")
        # … et reçoit celles que la personne ajoute (2026-12-31).
        if s.get('adds_parts'):
            args.append(f"adds_parts={generated_task_path(manifest, s['adds_parts'])!r}")
        # Les réglages qui VARIENT dans le temps et comment il les honore (2026-12-06).
        if s.get('over_time'):
            args.append(f"over_time={dict(s['over_time'])!r}")
        # Le process fusionne les variations de la card (2026-12-21).
        if s.get('fuses_variations'):
            args.append('fuses_variations=True')
        # Le process détaché d'un aval (2026-12-21, `ProcessSpec.split_from`).
        if s.get('split_from'):
            args.append(f"split_from={s['split_from']!r}")
        lines.append(f"    ProcessSpec({', '.join(args)}),")
    model_kw = ', model_of=_requested_model' if model_field else ''
    lines += [f"), label={(pipeline.get('name') or app_key)!r},",
              f"   source_ref=f'{{_APP}}.function_specs:PIPELINE'{model_kw})", '']
    return '\n'.join(lines), None
