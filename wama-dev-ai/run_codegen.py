#!/usr/bin/env python3
"""
Rôle « codegen » — corps de GLU d'une tâche d'app depuis le MANIFESTE COMPOSÉ (marche B).

Pilote BORNÉ, sur le patron de `run_librarian.py` (tâche étroite, one-shot, jamais
d'auto-application) :
  1. rassemble la MATIÈRE : contrat de la brique `task_skeleton` (docstring = le contrat),
     fichier mince rendu par le gabarit A2b (le trou à remplir, nom imposé), manifeste de
     l'app + manifestes RÉSOLUS de ses `requires` (modèles + librairies), 2 glus RÉELLES en
     few-shot (converter `_convert`, reader `_read` — extraites par AST, jamais recopiées) ;
  2. un seul appel LLM (rôle `codegen` : chaîne de repli de config.py en local, ou
     `--provider albert`) ;
  3. la sortie est contrôlée MÉCANIQUEMENT : compile(), fonction au nom imposé de signature
     (item, ctx), drapeaux d'interdits (écriture de statut/progress, MUTATION du cache HF,
     imports lourds en tête de bloc) ;
  4. écrit dans `outputs/` avec PENDING_HUMAN_VALIDATION — n'écrit JAMAIS dans wama/.
     Le juge profond reste le harnais C (`app_regen_check`) dans le worktree, après
     application HUMAINE de la glu.

Usage (racine du repo) :
    python wama-dev-ai/run_codegen.py --app converter --task convert_media_task \
        --truth wama.converter.tasks:_convert          # banc : vérité terrain jointe
    python wama-dev-ai/run_codegen.py --app reader --task read_document_task --model qwen3.8:latest
    python wama-dev-ai/run_codegen.py --app reader --task read_document_task --provider albert
"""
import argparse
import ast
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django
django.setup()

# Helpers COMMUNS aux rôles — adoptés le 2026-09-07 (audit « la route est-elle unique ? »).
# Ce fichier portait sa PROPRE copie de `ollama_host`, `_OPENER_DIRECT`, `call_ollama` et de
# l'écriture de sortie : 4 rôles sur 5 adoptaient déjà `role_utils`, celui-ci non.
from role_utils import (  # noqa: E402
    LONG_WRITE_NUM_CTX, add_llm_arguments, call_llm, consigne_role, local_llm_guard, resolve_model,
    write_output)

# ⚠ Ce chemin était ÉCRIT EN DUR ici — la 3ᵉ lecture du même dossier, et la seule qui ne
# passait même pas par `config.PROMPTS_DIR`. Même défaut que les copies de `ollama_host` et
# `call_ollama` soldées le 07/09 : le fichier avait adopté `role_utils` pour tout SAUF ça.
PROMPT = consigne_role('codegen')
MAX_MATTER_CHARS = 60000   # tâche étroite : tronquer plutôt que faire dériver
FEWSHOT = (('converter', 'wama/converter/tasks.py', ('convert_media_task', '_convert')),
           ('reader', 'wama/reader/tasks.py', ('read_document_task', '_read')))


def _source_de(path: Path, noms: tuple) -> str:
    """Segments source des fonctions demandées, par AST (le code réel, jamais recopié)."""
    src = path.read_text(encoding='utf-8')
    morceaux = []
    for node in ast.parse(src).body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in noms:
            morceaux.append(ast.get_source_segment(src, node) or '')
    return '\n\n'.join(morceaux)


def inventaire_app(app_id: str) -> str:
    """Modules RÉELS importables de l'app (backends/utils/services…) — symboles top-level
    par AST. Banc 13/08 : sans cet inventaire, tous les modèles ré-implémentent inline ou
    INVENTENT des imports plausibles ; c'était le 1er trou de matière mesuré."""
    base = REPO_ROOT / 'wama' / app_id
    exclus_fichiers = {'__init__.py', 'admin.py', 'apps.py', 'urls.py', 'views.py',
                       'tasks.py', 'workers.py', 'models.py', 'tool_api.py', 'forms.py'}
    exclus_dossiers = {'migrations', 'tests', 'static', 'templates', 'management'}
    lignes = []
    for p in sorted(base.rglob('*.py')):
        rel = p.relative_to(REPO_ROOT)
        if p.name in exclus_fichiers or exclus_dossiers.intersection(rel.parts):
            continue
        try:
            arbre = ast.parse(p.read_text(encoding='utf-8'))
        except (SyntaxError, OSError):
            continue
        syms = []
        for n in arbre.body:
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.name.startswith('_'):
                syms.append(f"{n.name}({', '.join(a.arg for a in n.args.args)})")
            elif isinstance(n, ast.ClassDef) and not n.name.startswith('_'):
                # Méthodes publiques AVEC signature — delta 13/08 : sans elles, le modèle
                # invente le nom de méthode (`extract` au lieu de `run`).
                # `self` CONSERVÉ : delta v2 13/08 — sans lui, le modèle appelle les
                # méthodes d'instance comme des méthodes de classe (Backend.run(...)).
                meths = [f"{m.name}({', '.join(a.arg for a in m.args.args)})"
                         for m in n.body
                         if isinstance(m, (ast.FunctionDef, ast.AsyncFunctionDef))
                         and not m.name.startswith('_')]
                syms.append(f"{n.name}{{{'; '.join(meths)}}}" if meths else n.name)
        if syms:
            lignes.append(f"{'.'.join(rel.with_suffix('').parts)} : {', '.join(syms)}")
    return '\n'.join(lignes)[:8000]


def champs_item(item_model: str, app_id: str = '') -> tuple:
    """(champs concrets, propriétés) du modèle d'item — champs = seules clés licites de
    `fields` ; propriétés = attributs LISIBLES légitimes (ex. `filename` du reader — sa
    lecture sur un modèle qui ne l'a pas était un résidu du delta 13/08).
    ⚠ Le manifeste porte un nom de classe NU (`ReadingItem`) : préfixer par l'app."""
    if not item_model:
        return [], []
    from django.apps import apps as dj_apps
    model = None
    for ref in (item_model, f'{app_id}.{item_model}'):
        try:
            model = dj_apps.get_model(ref)
            break
        except Exception:
            continue
    if model is None:
        return [], []
    # Nom ET TYPE (2026-10-01) : sans le type, gpt-oss a pris le `FileField` `source_document`
    # pour une relation vers une autre card (`source_document_id`, `.result_text`) — le document
    # source était ignoré sans un mot.
    champs = sorted(f'{f.name} ({type(f).__name__})' for f in model._meta.get_fields()
                    if getattr(f, 'concrete', False) and not getattr(f, 'auto_created', False))
    props = sorted(n for n in vars(model) if isinstance(vars(model)[n], property)
                   and not n.startswith('_'))
    return champs, props


def property_bodies(item_model: str, app_id: str, props) -> str:
    """Le CORPS de chaque propriété du modèle d'item, pour la matière (2026-10-29) : son nom seul
    ne dit pas ce qu'elle rend. La glu du Translator testait `item.filename is None` pour choisir
    le mode texte — la propriété rend `''` sans document : le mode texte n'aurait jamais tourné."""
    import inspect
    import textwrap
    from django.apps import apps as dj_apps
    model = None
    for ref in (item_model, f'{app_id}.{item_model}'):
        try:
            model = dj_apps.get_model(ref)
            break
        except Exception:
            continue
    if model is None:
        return ''
    out = []
    for name in props:
        try:
            out.append(textwrap.dedent(inspect.getsource(vars(model)[name].fget)).strip())
        except (OSError, TypeError):
            continue
    return '\n\n'.join(out)


#: Quelles briques COMMUNES la glu doit voir, selon ce que le manifeste COMPOSÉ déclare :
#: déclencheur → (clé du MÉCANISME, fonctions montrées). L'EMPLACEMENT vient du registre des
#: mécanismes (`wama/common/mecanismes.py` : domicile + annexes), jamais d'ici — une table de
#: chemins écrite ici était un second index des briques (relevé le 2026-10-01).
#: Pourquoi des briques dans la matière : sans elles, une app qui appelle un LLM ne pouvait
#: qu'inventer l'appel ou déclarer un trou (règle 6 du prompt), mesuré sur la 1ʳᵉ app de zéro.
BRICKS_BY_TRIGGER = {
    ('model_type', 'llm'): ('llm', ('chat_with_catalog_model',)),
    # Une facette `prompts` dit que la consigne passe par le pipeline de prompts (traduction,
    # fichiers de RÉFÉRENCE, RAG) : `process_prompt_for` est le point d'entrée d'une app.
    ('facet', 'prompts'): ('prompt_pipeline', ('process_prompt_for',)),
    # Un select de modèle avec « auto » (`options_auto`) : la valeur se TIRE au lancement par la
    # brique commune, avec le domaine, le curseur et les distants déclarés au schéma — le même
    # chemin que la prévision « Prévu : … » (2026-10-01 : la 1ʳᵉ glu du Writer passait `auto`
    # tel quel à la brique LLM, qui tirait par un autre chemin que la prévision).
    # Depuis le 2026-12-13 (`ROUTE §10.6` 4.5, marche 3b) : `launch_model_choice`, qui joue sous
    # « auto » le modèle que le LANCEMENT a retenu pour le select (celui sur lequel le squelette a
    # choisi la file et l'ordonnanceur de lot a groupé l'étape), et tire sinon.
    ('param_flag', 'options_auto'): ('auto_model', ('launch_model_choice',)),
    # Le process qu'une SURFACE rejoue après une correction à la main (`surfaces[].reruns`,
    # 2026-10-13 — la mise en forme du Writer) : il AJUSTE son résultat d'après ce qui a changé
    # au lieu de le refaire, et rend un document sans clôture de code. Seul ce process le reçoit.
    # API ÉTROITE (même jour) : la 1ʳᵉ glu générée sur `plan_layout_update` + `apply_plan` lisait
    # des attributs inexistants des objets qu'ils rendent (`basis.text`, `plan.kind`) — le rôle ne
    # voit que les fonctions montrées. `adjust_layout` fait le tout et rend du HTML ou None.
    # La mise en forme complète aussi rend ses MESSAGES (fond compris) : sur la seule règle
    # (`full_layout_instruction`), deux glus de suite n'envoyaient pas le fond au modèle.
    ('surface_rerun', None): ('document_layout', ('adjustment_basis', 'adjust_layout',
                                                  'full_layout_messages', 'finish_document')),
    # La TÂCHE que le select déclare au tirage (`options_query.task` ; jusqu'au 2026-12-20 la
    # spécialité `options_resolution.specialization`, 2026-10-28) dit le MÉTIER de l'app : une app de
    # traduction emploie la brique de traduction — document compris, forme conservée —, pas l'appel
    # LLM nu (la 1ʳᵉ glu du Translator, écrite à la main, relisait le document en texte brut et
    # rendait un `.md`).
    ('task', 'translation'): ('translator', ('translate_text', 'translate_document')),
    # Un réglage qui reprend de l'entrée la propriété `needs_ocr` (`Param.default_from`,
    # 2026-10-29) : l'app a un process « OCR des scans et des images », dont le process suivant relit
    # les lignes pour la couche texte (`ocr=`). La glu de l'OCR elle-même est APPELÉE, pas montrée :
    # son trou nomme la brique (`pipeline_decl.COMMON_PROCESSES`) — montrée en entier, `ocr_step`
    # a été recopiée deux fois de suite par le rôle (moteur écrit en dur, attribut inventé).
    ('input_property', 'needs_ocr'): ('ocr_process', ('read_ocr_file',)),
    # Une app qui déclare l'aperçu « pendant » (`capabilities.during_preview`) le PUBLIE au fil du
    # traitement (2026-10-30 : une glu du Translator envoyait la traduction partielle à la
    # console — la carte ne montrait plus rien pendant ; la glu convergée du 29/10 le faisait).
    ('capability', 'during_preview'): ('preview', ('publish_partial_text', 'clear_partial')),
}


def _brick_file(mechanism_key: str, names: tuple) -> Path:
    """Le fichier du mécanisme (domicile ou annexe) qui DÉFINIT les fonctions demandées."""
    from wama.common.mecanismes import by_key
    m = by_key()[mechanism_key]
    for rel_path in (m.home, *m.annexes):
        p = REPO_ROOT / rel_path
        if p.suffix == '.py' and p.exists():
            defined = {n.name for n in ast.parse(p.read_text(encoding='utf-8')).body
                       if isinstance(n, ast.FunctionDef)}
            if set(names) <= defined:
                return p
    raise SystemExit(f'brique {names} introuvable dans le mécanisme {mechanism_key}')


def _triggered(resolus: list, man: dict, process: str = None) -> list:
    model_types = {((m.get('body') or {}).get('identity') or {}).get('model_type')
                   for m in resolus if m.get('manifest_kind') == 'model'}
    body = (man or {}).get('body') or {}
    facets = set(body)
    fields = [field for schema in ((body.get('params') or {}).get('schemas') or {}).values()
              for field in schema or [] if isinstance(field, dict)]
    param_flags = {flag for field in fields for flag, on in field.items() if on is True}
    query_tasks = {task.strip() for field in fields
                   for task in str((field.get('options_query') or {}).get('task') or '').split(',')
                   if task.strip()}
    reruns = {s.get('reruns') for s in body.get('surfaces') or [] if isinstance(s, dict)}
    input_properties = {(field.get('default_from') or {}).get('property') for field in fields
                        if isinstance(field.get('default_from'), dict)}
    capabilities = {name for name, on in (body.get('capabilities') or {}).items() if on is True}
    # Une brique de MÉTIER appelle elle-même le LLM : la montrer avec l'appel nu inviterait la glu
    # à contourner la brique (et le juge réclamerait l'appel nu « non appelé »).
    if query_tasks & {value for kind, value in BRICKS_BY_TRIGGER if kind == 'task'}:
        model_types = model_types - {'llm'}
    return [v for (kind, value), v in BRICKS_BY_TRIGGER.items()
            if (kind == 'model_type' and value in model_types)
            or (kind == 'facet' and value in facets)
            or (kind == 'param_flag' and value in param_flags)
            or (kind == 'task' and value in query_tasks)
            or (kind == 'input_property' and value in input_properties)
            or (kind == 'capability' and value in capabilities)
            or (kind == 'surface_rerun' and process and process in reruns)]


def signatures_briques() -> dict:
    """{nom de brique : noms de paramètres acceptés} — pour JUGER les appels de la glu. Une
    brique à `**kwargs` n'est pas jugeable (tout passe) : c'est pourquoi les briques montrées
    ont une signature explicite (`chat_with_catalog_model`, 2026-10-01)."""
    import importlib
    import inspect
    out = {}
    for mechanism_key, names in BRICKS_BY_TRIGGER.values():
        rel_path = _brick_file(mechanism_key, names).relative_to(REPO_ROOT)
        module = importlib.import_module('.'.join(rel_path.with_suffix('').parts))
        for name in names:
            params = inspect.signature(getattr(module, name)).parameters
            if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
                out[name] = set(params)
    return out


def briques_communes(resolus: list, man: dict = None, process: str = None) -> str:
    """Source des briques communes DÉCLENCHÉES par le manifeste composé (par AST) — pour le
    process visé quand une brique ne vaut que pour lui (`surface_rerun`)."""
    blocks = []
    for mechanism_key, names in _triggered(resolus, man, process):
        p = _brick_file(mechanism_key, names)
        module = '.'.join(p.relative_to(REPO_ROOT).with_suffix('').parts)
        blocks.append(f'# from {module} import {", ".join(names)}   (mécanisme `{mechanism_key}`)\n'
                      + _source_de(p, names))
    return '\n\n'.join(blocks)


def matiere_manifeste(app_id: str, manifest_path: str = '') -> tuple:
    """(manifeste app compacté, manifestes des requires résolus). Extraction LIVE de l'app, ou
    — app créée DE ZÉRO (`app_sandbox create --from-manifest`) — le manifeste AUTORÉ : c'est
    lui qui porte les `requires`, qu'une extraction de l'app générée ne retrouverait pas."""
    from wama.common.manifests.ingest import extract
    if manifest_path:
        path = Path(manifest_path)
        man = json.loads((path if path.is_absolute() else REPO_ROOT / path)
                         .read_text(encoding='utf-8'))
    else:
        man = extract('app', app_id)
    if not man:
        raise SystemExit(f"app inconnue : {app_id}")
    body = man.get('body') or {}
    # Compaction : la glu n'a pas besoin des facettes UI (modes/studio/inspector/tool_api).
    # `prompts` GARDÉE (2026-10-01) : elle dit que la consigne passe par le pipeline de prompts.
    # `surfaces` GARDÉE (2026-10-13) : elle dit quel process est rejoué après une correction à
    # la main du fichier qu'elle édite — celui qui reçoit les briques d'ajustement.
    garde = {k: body[k] for k in ('identity', 'params', 'processing', 'models',
                                  'capabilities', 'ports', 'prompts', 'surfaces') if k in body}
    compact = {k: v for k, v in man.items() if k != 'body'} | {'body': garde}
    resolus = []
    for r in man.get('requires') or []:
        try:
            m = extract(r.get('kind'), r.get('key'))
            if m:
                resolus.append(m)
        except Exception:
            continue
    return compact, resolus


#: Réglages PROPRES au codegen, conservés À L'IDENTIQUE lors de l'adoption du commun
#: (2026-09-07). Ils ne sont PAS cosmétiques : la matière servie va jusqu'à
#: `MAX_MATTER_CHARS` (60 000 caractères), illisible au num_ctx de 16384 du défaut commun —
#: et écrire du code prend plus longtemps qu'un verdict JSON.
CODEGEN_NUM_CTX, CODEGEN_TEMPERATURE, CODEGEN_TIMEOUT = LONG_WRITE_NUM_CTX, 0.2, 900


def extract_code(text: str) -> str:
    """Le bloc ```python de la réponse, de sa clôture OUVRANTE à la DERNIÈRE clôture ; à
    défaut, le texte brut (modèle discipliné).

    ⚠ Jusqu'au 2026-10-01 le bloc s'arrêtait à la PREMIÈRE clôture rencontrée : une glu qui
    encadre du Markdown dans une chaîne (```` ``` ```` dans son prompt — le process de mise en
    forme de l'Editor) était coupée en plein code, et le contrôle signalait une « f-string non
    terminée » que le modèle n'avait pas écrite."""
    opening = re.search(r'```(?:python|py)?[ \t]*\n', text)
    closing = text.rfind('```')
    if opening and closing > opening.end():
        return text[opening.end():closing].strip()
    return text.strip()


def _returned_field_keys(fn_node) -> set:
    """Clés littérales des dicts `'fields': {…}` construits dans la fonction (retours compris) —
    y compris quand `fields` est une VARIABLE (`fields = {…}` puis `{'fields': fields}`) : la 1ʳᵉ
    glu du Translator générée le 2026-10-28 passait ainsi ses clés inventées sous le contrôle."""
    assigned = {}
    for n in ast.walk(fn_node):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict):
            for target in n.targets:
                if isinstance(target, ast.Name):
                    assigned.setdefault(target.id, []).append(n.value)
    keys = set()
    for n in ast.walk(fn_node):
        if not isinstance(n, ast.Dict):
            continue
        for k, v in zip(n.keys, n.values):
            if not (isinstance(k, ast.Constant) and k.value == 'fields'):
                continue
            dicts = [v] if isinstance(v, ast.Dict) else assigned.get(getattr(v, 'id', None), [])
            for d in dicts:
                keys |= {kk.value for kk in d.keys if isinstance(kk, ast.Constant)}
    return keys


def _module_names(path: Path):
    """Les noms qu'un module définit au niveau supérieur (fonctions, classes, affectations,
    imports) — None s'il ne se lit pas (on ne juge pas alors)."""
    try:
        tree = ast.parse(path.read_text(encoding='utf-8'))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None
    names = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                names.update(t.id for t in ast.walk(target) if isinstance(t, ast.Name))
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((a.asname or a.name).split('.')[0] for a in node.names)
        elif isinstance(node, (ast.If, ast.Try)):
            for sub in ast.walk(node):
                if isinstance(sub, (ast.FunctionDef, ast.ClassDef)):
                    names.add(sub.name)
                elif isinstance(sub, (ast.Import, ast.ImportFrom)):
                    names.update((a.asname or a.name).split('.')[0] for a in sub.names)
                elif isinstance(sub, ast.Assign):
                    names.update(t.id for t in sub.targets if isinstance(t, ast.Name))
    return names


def context_call_warnings(tree) -> list:
    """Les appels `ctx.<méthode>(…)` qui ne tiennent pas sur `task_skeleton.TaskContext` : méthode
    absente, argument nommé qu'elle ne prend pas, et `output_place` déballé autrement qu'en DEUX
    valeurs (chemin relatif, chemin absolu)."""
    import inspect

    from wama.common.utils.task_skeleton import TaskContext
    warnings = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call):
            func = n.value.func
            if (isinstance(func, ast.Attribute) and func.attr == 'output_place'
                    and isinstance(getattr(func, 'value', None), ast.Name)
                    and func.value.id == 'ctx'):
                for target in n.targets:
                    if isinstance(target, ast.Tuple) and len(target.elts) != 2:
                        warnings.append(f'ctx.output_place rend DEUX valeurs (relatif, absolu), '
                                        f'déballées ici en {len(target.elts)}')
        if not (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name) and n.func.value.id == 'ctx'):
            continue
        member = getattr(TaskContext, n.func.attr, None)
        if member is None:
            warnings.append(f'ctx.{n.func.attr} n\'existe pas (TaskContext)')
            continue
        if not callable(member):
            continue
        params = inspect.signature(member).parameters
        if any(p.kind is p.VAR_KEYWORD for p in params.values()):
            continue
        unknown = sorted(k.arg for k in n.keywords if k.arg and k.arg not in params)
        if unknown:
            warnings.append(f'argument(s) inconnu(s) de ctx.{n.func.attr} : {unknown} '
                            f'(acceptés : {sorted(p for p in params if p != "self")})')
    return warnings


def _item_attributes_read(fn_node) -> set:
    """Les attributs lus sur `item` (`item.x`), hors noms privés (`item._meta`)."""
    return {n.attr for n in ast.walk(fn_node)
            if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
            and n.value.id == 'item' and not n.attr.startswith('_')}


def module_level_names(source: str) -> set:
    """Les noms que le fichier MINCE définit au niveau du module (imports, fonctions, affectations)
    — la glu y est insérée, elle peut les lire sans les importer."""
    names = set()
    try:
        tree = ast.parse(source or '')
    except SyntaxError:
        return names
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update((al.asname or al.name).split('.')[0] for al in node.names)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Assign):
            names.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            names.add(node.target.id)        # `_OPEN_BACKENDS: dict = {}` (composer)
    return names


def undefined_names(func: ast.AST, allowed=()) -> list:
    """Les noms LUS dans `func` que rien ne définit : ni paramètre, ni affectation, ni import, ni
    fonction ou classe locale, ni boucle, ni `with … as`, ni `except … as`, ni nom de Python —
    ni `allowed` (ce que le fichier mince définit autour de la glu). Né le 2026-10-13 : la glu de
    mise en forme du Writer appelait `process_prompt_for` sans l'importer — `NameError` au premier
    lancement, et aucun contrôle ne le disait. Grossier par construction (une seule portée pour
    toute la fonction) : il rate un nom défini trop tard, jamais un nom défini nulle part."""
    import builtins
    bound, read = set(allowed) | set(dir(builtins)), set()
    for node in ast.walk(func):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            if not isinstance(node, ast.Lambda):
                bound.add(node.name)
            a = node.args
            bound.update(x.arg for x in a.posonlyargs + a.args + a.kwonlyargs)
            bound.update(x.arg for x in (a.vararg, a.kwarg) if x)
        elif isinstance(node, ast.ClassDef):
            bound.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            bound.update((al.asname or al.name).split('.')[0] for al in node.names)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.Name):
            (bound if isinstance(node.ctx, (ast.Store, ast.Del)) else read).add(node.id)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bound.update(node.names)
    return sorted(read - bound)


#: Les trous de glu qui ne sont pas un corps de tâche — fonction → arguments imposés. Le corps de
#: tâche (`_process_<tâche>`) prend `(item, ctx)` ; le résultat INSTANTANÉ de la saisie
#: (`tasks_gen._instant_hole`, 2026-10-28) prend l'élément seul, non enregistré.
OTHER_HOLES = {'instant_result': ('item',)}


def controles(code: str, nom_impose: str, app_id: str = None, item_fields=None,
              settings_fields=None, module_names=(), expected_args=('item', 'ctx'),
              item_properties=()) -> dict:
    """Contrôles mécaniques du bloc généré — le LLM propose, la chaîne juge. `item_fields` = les
    champs du modèle d'item : la règle 5 du prompt n'admet qu'eux comme clés de `fields`, et ce
    contrôle la rend mécanique (elle n'était qu'une consigne)."""
    out = {'compile_ok': False, 'signature_ok': False, 'warnings': []}
    try:
        arbre = ast.parse(code)
        out['compile_ok'] = True
    except SyntaxError as e:
        out['warnings'].append(f'SyntaxError: {e}')
        return out

    # Imports WAMA INVENTÉS (banc 13/08 : `run_ffmpeg_cmd`, `select_model_by_vram`…) —
    # tout module wama.* ou relatif doit exister sur le disque, sinon c'est une hallucination.
    if app_id:
        for n in ast.walk(arbre):
            if isinstance(n, ast.ImportFrom):
                if n.level:
                    mod = f"wama/{app_id}/{(n.module or '').replace('.', '/')}".rstrip('/')
                elif (n.module or '').startswith('wama.'):
                    mod = n.module.replace('.', '/')
                else:
                    continue
                base = REPO_ROOT / mod
                if not (base.with_suffix('.py').exists() or (base / '__init__.py').exists()):
                    out['warnings'].append(
                        f"import WAMA INEXISTANT : {'.' * n.level}{n.module or ''} (règle 6)")
                    continue
                # Le MODULE existe, le NOM aussi ? (2026-10-28 : `ensure_text_file` importé de
                # `document_text`, `ensure_local_file` de `backends.manager` — modules réels,
                # fonctions inventées : le contrôle ne regardait que le module.)
                defined = _module_names(base.with_suffix('.py') if base.with_suffix('.py').exists()
                                        else base / '__init__.py')
                missing = sorted(a.name for a in n.names
                                 if a.name != '*' and defined is not None and a.name not in defined
                                 and not (base / a.name).with_suffix('.py').exists()
                                 and not (base / a.name / '__init__.py').exists())
                if missing:
                    out['warnings'].append(
                        f"nom(s) INEXISTANT(S) dans {'.' * n.level}{n.module or ''} : {missing} "
                        "(règle 6)")

    fonctions = [n for n in arbre.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    cible = next((f for f in fonctions if f.name == nom_impose), None)
    if cible is None:
        out['warnings'].append(f"fonction imposée `{nom_impose}` absente "
                               f"(reçues : {[f.name for f in fonctions]})")
    else:
        args = [a.arg for a in cible.args.args]
        out['signature_ok'] = args[:len(expected_args)] == list(expected_args)
        if not out['signature_ok']:
            out['warnings'].append(f"signature {args} ≠ ({', '.join(expected_args)})")
        missing = undefined_names(cible, module_names)
        if missing:
            out['warnings'].append(f'nom(s) jamais défini(s) ni importé(s) dans la glu : {missing} '
                                   f'(NameError au premier lancement)')
        if item_fields:
            hors = sorted(_returned_field_keys(cible) - set(item_fields))
            if hors:
                out['warnings'].append(f'clés de fields hors des champs du modèle (règle 5) : {hors}')
            # Un attribut d'élément INVENTÉ (2026-10-28 : `item.options`) : la matière dit « tout
            # autre attribut d'item est INTERDIT », aucun contrôle ne le tenait. Licites : les
            # champs, leur `<nom>_id`, les propriétés du modèle, `pk`/`id`.
            known = (set(item_fields) | {f'{f}_id' for f in item_fields}
                     | set(item_properties or ()) | {'pk', 'id'})
            invented = sorted(_item_attributes_read(cible) - known)
            if invented:
                out['warnings'].append(f"attribut(s) d'élément inexistant(s) : {invented} "
                                       f"(champs : {sorted(item_fields)})")
        # Un RÉGLAGE réécrit au succès (2026-10-01 : `'model': <modèle tiré>` — le choix « auto »
        # de l'utilisateur perdu à la première génération). `fields` porte des résultats.
        overwritten = sorted(_returned_field_keys(cible) & set(settings_fields or ()))
        if overwritten:
            out['warnings'].append(f'fields réécrit un RÉGLAGE de l\'utilisateur : {overwritten} '
                                   f'(le modèle employé va dans `models`)')
    # Le CONTEXTE de tâche jugé sur sa classe réelle (2026-10-28 : `ctx.output_place(ext,
    # nature=…, model=…)` déballé en TROIS valeurs — il en rend deux —, et une méthode inventée
    # aurait levé `AttributeError` au premier lancement). Seule la glu d'une tâche a un `ctx`.
    if 'ctx' in expected_args:
        out['warnings'] += context_call_warnings(arbre)
    # Arguments DEVINÉS d'une brique commune (2026-10-01 : `max_tokens`, `max_new_tokens` passés
    # à la brique LLM — `TypeError` au premier lancement, invisible sans ce contrôle).
    signatures = signatures_briques()
    for n in ast.walk(arbre):
        if isinstance(n, ast.Call):
            nom = getattr(n.func, 'id', None) or getattr(n.func, 'attr', None)
            if nom in signatures:
                inconnus = sorted(k.arg for k in n.keywords
                                  if k.arg and k.arg not in signatures[nom])
                if inconnus:
                    out['warnings'].append(f'argument(s) inconnu(s) de la brique {nom} : '
                                           f'{inconnus} (acceptés : {sorted(signatures[nom])})')
    # Label d'app ÉCRIT EN DUR dans un appel (2026-10-01 : `process_prompt_for('writer', …)` dans
    # la jumelle `writer_01` — aucune cible trouvée, référence ignorée sans un message). Le label
    # qui exécute est `ctx.app_id` ; on compare au label ET à sa forme sans suffixe de jumelle.
    if app_id:
        labels = {app_id, re.sub(r'_\d{2}$', '', app_id)}
        hardcoded = sorted({a.value for n in ast.walk(arbre) if isinstance(n, ast.Call)
                            for a in (*n.args, *(k.value for k in n.keywords))
                            if isinstance(a, ast.Constant) and a.value in labels})
        if hardcoded:
            out['warnings'].append(f'label d\'app écrit en dur {hardcoded} : passer ctx.app_id')
    # Attribut INEXISTANT d'un module importé (2026-10-05 : `os.mkstemp` au lieu de
    # `tempfile.mkstemp` — compile, passe tous les contrôles, et lève au premier lancement).
    # Seuls les modules importés par `import x` sont jugés, et seulement s'ils s'importent ici.
    import importlib
    modules = {}
    for n in ast.walk(arbre):
        if isinstance(n, ast.Import):
            for a in n.names:
                if not a.name.startswith('wama'):
                    modules[a.asname or a.name.split('.')[0]] = a.name if a.asname else a.name.split('.')[0]
    for n in ast.walk(arbre):
        if (isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name)
                and n.value.id in modules):
            try:
                mod = importlib.import_module(modules[n.value.id])
            except Exception:
                continue
            if not hasattr(mod, n.attr):
                out['warnings'].append(f'attribut inexistant : {n.value.id}.{n.attr}')
    # Fichier temporaire hors du dossier de destination puis `replace`/`rename` : sous WSL,
    # `/tmp` et `/mnt/d` (MEDIA_ROOT) sont deux systèmes de fichiers — `EXDEV` au déplacement.
    temps = [n for n in ast.walk(arbre) if isinstance(n, ast.Call)
             and (getattr(n.func, 'attr', None) or getattr(n.func, 'id', None))
             in ('mkstemp', 'NamedTemporaryFile', 'mktemp')]
    moves = [n for n in ast.walk(arbre) if isinstance(n, ast.Call)
             and getattr(n.func, 'attr', None) in ('replace', 'rename')
             and getattr(n.func.value, 'id', None) == 'os']
    if moves and any(not any(k.arg == 'dir' for k in t.keywords) for t in temps):
        out['warnings'].append('fichier temporaire créé HORS du dossier de destination puis '
                               'déplacé (os.replace/rename) : échoue entre deux systèmes de '
                               'fichiers (WSL : /tmp ≠ MEDIA_ROOT) — passer dir=<dossier cible>')
    autres = [n for n in arbre.body
              if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Import,
                                    ast.ImportFrom))]
    if autres:
        out['warnings'].append(f'{len(autres)} nœud(s) top-level hors fonctions/imports')
    for n in arbre.body:
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            noms = [a.name for a in n.names] + [getattr(n, 'module', '') or '']
            lourds = [x for x in noms if any(h in (x or '') for h in
                      ('torch', 'transformers', 'diffusers', 'huggingface'))]
            if lourds:
                out['warnings'].append(f'import lourd en tête de bloc (règle 3) : {lourds}')

    # Interdits textuels (règle 2) — la glu ne pilote pas le cycle de vie.
    for motif, raison in ((r'item\.status\s*=', 'écrit item.status (règle 2)'),
                          (r'item\.progress\s*=', 'écrit item.progress (règle 2)'),
                          (r'\.update\(\s*status\s*=', 'update(status=…) (règle 2)'),
                          (r"['\"](RUNNING|SUCCESS|FAILURE)['\"]\s*\)?\s*$",
                           None)):   # lecture tolérée — pas de warning
        if raison and re.search(motif, code):
            out['warnings'].append(raison)
    # Mutation du cache HF (règle 3) — INTERDITE depuis le 2026-09-03 (AGENTS.md). Ce contrôle
    # exigeait l'INVERSE jusqu'au 2026-09-29 : il signalait « import avant HF_HUB_CACHE » quand
    # la glu ne mutait PAS l'environnement, donc il réclamait la faute que la doctrine interdit.
    if re.search(r"os\.(environ\s*\[\s*['\"]|environ\.setdefault\(\s*['\"]|putenv\(\s*['\"])"
                 r"(HF_HUB_CACHE|HUGGINGFACE_HUB_CACHE|HF_HOME)", code):
        out['warnings'].append('mutation du cache HF dans l\'environnement (règle 3)')
    return out


#: Glu RÉELLE d'un PROCESS (2026-10-05) : le composer est la 1ʳᵉ app à plusieurs process portée
#: sur le patron (décision n°11). `_plan` écrit sa sortie en FICHIER et la rend sous `fields` ET
#: `output_ref` — c'est ce geste que le modèle doit reproduire.
PROCESS_FEWSHOT = (('composer', 'wama/composer/tasks.py', ('_plan',)),)


def declared_pipeline_of(man: dict) -> tuple:
    """(manifeste `pipeline`, fonctions) déclarés pour l'app — par la CLÉ (`pipeline_decl`),
    jamais par une facette du manifeste `app`. Une jumelle (`writer_01`) se lit sous sa clé
    d'origine : c'est elle que portent le corpus et les brouillons."""
    from wama.common.manifests.codegen.pipeline_decl import declared_pipeline
    from wama.common.sandbox import LABEL_RE
    key = man.get('key') or ''
    pipeline, functions = declared_pipeline(key)
    twin = LABEL_RE.match(key)
    if not pipeline and twin:
        pipeline, functions = declared_pipeline(twin.group('base'))
    return pipeline, functions


def matiere_process(man: dict, pipeline: dict, functions: dict, spec: dict,
                    all_specs: list) -> str:
    """Ce que le modèle doit savoir du process qu'il écrit : sa place dans le pipeline (amonts
    et leurs SORTIES, à lire sur l'élément), ses sorties déclarées, son manifeste `function`
    (ports) et la ou les cibles de prompt qui le concernent (celles dont il SURVEILLE le champ)."""
    from wama.common.manifests.codegen.pipeline_decl import process_function
    by_key = {s['key']: s for s in all_specs}
    upstream = [f"  - `{k}` ({by_key[k]['label'] or k}) : a écrit {by_key[k]['outputs'] or '—'} "
                f"sur l'élément — CE PROCESS LES LIT (fichiers relatifs à MEDIA_ROOT)"
                for k in spec['depends_on'] if k in by_key]
    others = sorted({o for s in all_specs if s['key'] != spec['key'] for o in s['outputs']})
    targets = [t for t in ((man.get('body') or {}).get('prompts') or {}).get('targets') or []
               if t.get('field') in spec['watched']]
    function = process_function(spec, functions)
    lines = [
        f"PROCESS À ÉCRIRE : `{spec['key']}` ({spec['label'] or spec['key']}) — UN process du "
        f"pipeline de l'app, jamais la tâche entière. Les autres process ont leur propre glu.",
        f"Pipeline (ordre) : {' → '.join(s['key'] for s in all_specs)}.",
        "Amont(s) :" if upstream else "Amont(s) : aucun.", *upstream,
        f"Sortie(s) DÉCLARÉE(S) de ce process : {spec['outputs']} — chacune ÉCRITE comme FICHIER "
        f"(chemin relatif à MEDIA_ROOT) et rendue sous `fields` ; la principale aussi sous "
        f"`output_ref` (son empreinte périme l'aval).",
        f"Champs que ce process NE DOIT PAS écrire (sorties des AUTRES process) : {others or '—'}.",
        f"Réglages SURVEILLÉS (les seuls qui le concernent) : {spec['watched']} — chacun est LU "
        f"sur l'élément et EMPLOYÉ (consigne système du LLM : nature du document, langue, "
        f"format…) ; s'il change, ce process se rejoue : un réglage surveillé mais ignoré rejoue "
        f"le process pour rien. Les fichiers de référence passent par `process_prompt_for`, le "
        f"curseur rapide/qualité par `launch_model_choice(item=…, ctx=ctx, field=…)`.",
    ]
    if targets:
        lines.append("Cible(s) de prompt de CE process — passer par `process_prompt_for(ctx.app_id, "
                     "<champ>, <valeur>, instance=item, user=item.user, console=ctx.console)` ; "
                     "une valeur VIDE reste traitée quand une référence est jointe :")
        lines += [f"  - {json.dumps(t, ensure_ascii=False)}" for t in targets]
    if function:
        lines.append(f"Manifeste `function` du process :\n{json.dumps(function, ensure_ascii=False, indent=1)}")
    lines.append("⚠ L'exemple du composer (`_plan`) appelle des helpers PROPRES au composer "
                 "(`_backend`, `_model_key`…) : ils n'existent pas ici. Le fichier d'une sortie se "
                 "place par la brique COMMUNE `ctx.output_place(ext, nature=…, model=…)` → "
                 "(chemin relatif, chemin absolu).")
    return '\n'.join(lines)


def read_by_bricks(man: dict) -> set:
    """Réglages qu'une BRIQUE lit pour la glu, sans `item.<champ>` dans son code : les fichiers
    de référence des cibles de prompt (`process_prompt_for`) et le curseur de type `intent`
    (`launch_model_choice(item=…)`, qui tire par `resolve_model_choice`)."""
    body = (man or {}).get('body') or {}
    refs = set()
    for target in (body.get('prompts') or {}).get('targets') or []:
        named = target.get('reference_field')          # un champ, un port, ou une liste des deux
        refs |= {named} if isinstance(named, str) else set(named or [])
    intents = {f.get('name') for s in ((body.get('params') or {}).get('schemas') or {}).values()
               for f in s or [] if f.get('type') == 'intent'}
    return {n for n in refs | intents if n}


def process_checks(code: str, nom_impose: str, spec: dict, all_specs: list,
                   by_bricks: set = frozenset(), settings_fields=()) -> list:
    """Contrôles propres à une glu de PROCESS : ses sorties écrites et nommées (`output_ref`),
    aucune sortie d'un AUTRE process écrite, chaque sortie d'amont LUE, chaque réglage SURVEILLÉ
    lu (2026-10-05 : la 1ʳᵉ glu de `write` ignorait `document_kind` et `language`, qu'elle
    surveille — le process se rejouait à leur changement sans jamais en tenir compte)."""
    tree = ast.parse(code)
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == nom_impose),
              None)
    if fn is None:
        return []
    written = _returned_field_keys(fn)
    warnings = [f'sortie déclarée non écrite dans `fields` : {o}'
                for o in spec['outputs'] if o not in written]
    returns_ref = any(isinstance(n, ast.Dict) and any(
        isinstance(k, ast.Constant) and k.value == 'output_ref' for k in n.keys)
        for n in ast.walk(fn))
    if spec['outputs'] and not returns_ref:
        warnings.append('`output_ref` absent du retour : la sortie ne périmera pas l\'aval')
    others = {o for s in all_specs if s['key'] != spec['key'] for o in s['outputs']}
    warnings += [f'écrit la sortie d\'un AUTRE process : {o}' for o in sorted(written & others)]
    read = {n.attr for n in ast.walk(fn) if isinstance(n, ast.Attribute)
            and isinstance(n.value, ast.Name) and n.value.id == 'item'}
    # `getattr(item, 'champ', défaut)` LIT aussi le champ (2026-10-13 : la glu de mise en forme
    # du Writer lisait `document_kind` ainsi ; le contrôle le disait « jamais lu », et deux tours de
    # réparation n'ont rien pu y faire — le modèle avait raison, l'instrument tort).
    # Et toute brique qui lit un champ de l'élément par son NOM, `brique(item, 'champ')` — la sortie
    # de l'OCR relue par `read_ocr_file(item, 'ocr_file')` (2026-10-30 : même instrument en tort).
    read |= {n.args[1].value for n in ast.walk(fn) if isinstance(n, ast.Call)
             and isinstance(n.func, (ast.Name, ast.Attribute)) and len(n.args) >= 2
             and isinstance(n.args[0], ast.Name) and n.args[0].id == 'item'
             and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str)}
    by_key = {s['key']: s for s in all_specs}
    warnings += [f'sortie d\'amont jamais lue : item.{o}'
                 for k in spec['depends_on'] for o in by_key.get(k, {}).get('outputs', ())
                 if o not in read]
    warnings += [f'réglage surveillé jamais lu : item.{w}'
                 for w in spec['watched'] if w not in read and w not in by_bricks]
    # L'inverse, plus grave : un réglage LU mais pas SURVEILLÉ — la sortie en dépend, et ne se
    # périme pas quand il change (vécu le jour même : `write` lisait `style_instruction`, le
    # réglage de la MISE EN FORME — le fond aurait mêlé la forme sans jamais se rejouer).
    warnings += [f'lit un réglage qu\'il ne SURVEILLE pas : item.{s} (sa sortie ne se périmera '
                 f'pas quand il change — il appartient à un autre process)'
                 for s in sorted(read & set(settings_fields or ())) if s not in spec['watched']]
    return warnings


def result_checks(code: str, nom_impose: str, result_field: str = '',
                  input_field: str = '') -> list:
    """Contrôles d'une glu de tâche à process UNIQUE, le pendant de `process_checks` : CHAQUE
    retour écrit la sortie déclarée (`processing.backend_result.field`), et aucun n'écrit le champ
    d'ENTRÉE de l'élément (`model_spec.item.input_field`). 2026-10-28 : deux glues du Translator
    rendaient `'output_file': None` en mode texte (la traduction écrite nulle part) et
    `'source_document': None` en mode document (l'entrée remise à vide) — le contrôle des sorties
    ne valait que pour un pipeline à plusieurs process."""
    tree = ast.parse(code)
    fn = next((n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == nom_impose),
              None)
    if fn is None:
        return []
    assigned = {}
    for n in ast.walk(fn):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Dict):
            for target in n.targets:
                if isinstance(target, ast.Name):
                    assigned.setdefault(target.id, []).append(n.value)
    returned = []                       # un dict `fields` par retour (ses formes possibles)
    for n in ast.walk(fn):
        if isinstance(n, ast.Return) and isinstance(n.value, ast.Dict):
            for k, v in zip(n.value.keys, n.value.values):
                if isinstance(k, ast.Constant) and k.value == 'fields':
                    returned.append([v] if isinstance(v, ast.Dict)
                                    else assigned.get(getattr(v, 'id', None), []))
    warnings = []

    def written(d, name):
        return any(isinstance(k, ast.Constant) and k.value == name
                   and not (isinstance(val, ast.Constant) and val.value in (None, ''))
                   for k, val in zip(d.keys, d.values))
    if result_field and returned:
        silent = sum(1 for forms in returned if not any(written(d, result_field) for d in forms))
        if silent:
            warnings.append(f'{silent} retour(s) sur {len(returned)} n\'écrivent pas la sortie '
                            f'déclarée `{result_field}` (processing.backend_result) : ce chemin '
                            'ne rend rien à l\'utilisateur — un résultat TEXTE s\'écrit aussi dans '
                            'un fichier : `rel, path = ctx.output_place(<ext>, source_name=…)`, '
                            f'écrire `path`, rendre `{result_field}: rel`')
    # Le chemin ABSOLU d'`output_place` jeté (`rel, _ = ctx.output_place(…)`, 2026-10-29) : la
    # glu rend un chemin où rien n'a été écrit — le résultat était parti dans un fichier temporaire.
    for n in ast.walk(fn):
        if (isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
                and getattr(n.value.func, 'attr', None) == 'output_place'
                and isinstance(n.targets[0], ast.Tuple) and len(n.targets[0].elts) == 2
                and isinstance(n.targets[0].elts[1], ast.Name) and n.targets[0].elts[1].id == '_'):
            warnings.append('le chemin absolu d\'`ctx.output_place` est jeté : le fichier rendu '
                            'n\'est jamais écrit — écrire le résultat À CE CHEMIN')
    if input_field and any(isinstance(k, ast.Constant) and k.value == input_field
                           for forms in returned for d in forms for k in d.keys):
        warnings.append(f'fields réécrit l\'ENTRÉE de l\'élément : {input_field} '
                        '(model_spec.item.input_field — une entrée se lit, elle ne se rend pas)')
    return warnings


def preamble_checks(code: str, nom_impose: str, preamble: str) -> list:
    """Le préambule COMMUN (réglages lus des colonnes, modèle tiré dans le domaine déclaré —
    `tasks_gen.declared_settings_and_draw`, celui que compose la saveur MODÈLE) est repris TEL QUEL
    en tête du corps : chacune de ses instructions, hors imports, est une instruction de la glu
    (2026-10-29, demande de Fabien : la gestion du domaine et des paramètres « parfaitement
    alignée sur le fonctionnement des autres apps »)."""
    if not preamble:
        return []
    fn = next((n for n in ast.parse(code).body
               if isinstance(n, ast.FunctionDef) and n.name == nom_impose), None)
    if fn is None:
        return []
    expected = [s for s in ast.parse('def _f(item, ctx):\n' + preamble).body[0].body
                if not isinstance(s, (ast.Import, ast.ImportFrom))]
    present = {ast.dump(s) for s in fn.body}
    missing = [ast.unparse(s).splitlines()[0] for s in expected if ast.dump(s) not in present]
    if not missing:
        return []
    return [f'préambule COMMUN (réglages et tirage du modèle) non repris tel quel : {missing} — '
            'le recopier en tête du corps, puis employer `opts` et `key`']


def draw_domain_checks(code: str, man: dict) -> list:
    """Le DOMAINE passé au tirage (`resolve_model_choice(spec=…)`) est celui qu'un sélecteur de
    catalogue DÉCLARE (`options_query`), comme le compose la saveur MODÈLE de `tasks_gen`
    (2026-10-29 : deux glues du Translator inventaient `{'source': 'catalog', 'specialization':
    …}` — la spécialité se lit déjà au schéma, `options_resolution`, et `source` n'est pas une clé
    de domaine)."""
    schemas = (((man or {}).get('body') or {}).get('params') or {}).get('schemas') or {}
    declared = [p.get('options_query') for s in schemas.values() for p in s or []
                if isinstance(p, dict) and p.get('options_source') == 'catalog'
                and p.get('options_query')]
    if not declared:
        return []
    warnings = []
    for n in ast.walk(ast.parse(code)):
        if not (isinstance(n, ast.Call) and (getattr(n.func, 'id', None)
                                             or getattr(n.func, 'attr', None))
                in ('resolve_model_choice', 'launch_model_choice')):
            continue
        for kw in n.keywords:
            if kw.arg != 'spec':
                continue
            try:
                given = ast.literal_eval(kw.value)
            except ValueError:
                continue                # une variable : son contenu ne se juge pas ici
            if given not in declared:
                warnings.append(f'spec={given} n\'est pas un domaine déclaré au schéma '
                                f'(options_query : {declared}) — passer le domaine du sélecteur '
                                'tel quel ; la spécialité se lit au schéma (options_resolution)')
    return warnings


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--app', required=True, help="App cible (ex. converter, ou le label d'une "
                                                  "app de zéro : editor_01).")
    ap.add_argument('--manifest', default='',
                    help="Manifeste AUTORÉ d'une app créée de zéro (ex. "
                         "manifests/app_drafts/editor.json) — remplace l'extraction live.")
    ap.add_argument('--task', default=None,
                    help='Fonction de tâche lifecycle (défaut : la seule déclarée).')
    ap.add_argument('--process', default=None,
                    help="Process du PIPELINE de l'app (app à plusieurs process, décision n°11) : "
                         "vise le trou `_process_<tâche>_<process>`.")
    ap.add_argument('--function', default=None, choices=sorted(OTHER_HOLES),
                    help="Un trou qui n'est pas un corps de tâche : `instant_result` (le résultat "
                         "instantané de la saisie, route `instant`).")
    add_llm_arguments(ap, role='codegen')
    ap.add_argument('--repair-rounds', type=int, default=1,
                    help="Tours de réparation quand les contrôles relèvent un défaut (0 = aucun).")
    ap.add_argument('--truth', default=None,
                    help="Vérité terrain jointe à la revue : 'module.dotted:fonction'.")
    args = ap.parse_args()

    man, resolus = matiere_manifeste(args.app, args.manifest)
    proc = (man.get('body') or {}).get('processing') or {}
    lifecycle = [t['function'] for t in (proc.get('tasks') or []) if t.get('lifecycle')]
    task = args.task or (lifecycle[0] if len(lifecycle) == 1 else None)
    if not task:
        raise SystemExit(f"--task requis (lifecycle déclarées : {lifecycle})")
    nom_impose = f'_process_{task}'
    process_matter, process_spec, all_specs = '', None, []
    pipeline, functions = declared_pipeline_of(man)
    if pipeline:
        from wama.common.manifests.codegen.pipeline_decl import process_specs, watched_of
        # Ce qu'un process surveille = les réglages qui le nomment (`stales`) + ses champs hors
        # schéma : c'est l'union que la matière montre et que les contrôles jugent.
        all_specs = [{**s, 'watched': watched_of(man, s)} for s in process_specs(pipeline)]
    if len(all_specs) >= 2:
        keys = [s['key'] for s in all_specs]
        if args.process not in keys:
            raise SystemExit(f"--process requis : l'app déclare un pipeline de process {keys}")
        process_spec = next(s for s in all_specs if s['key'] == args.process)
        nom_impose = f'_process_{task}_{args.process}'
        process_matter = matiere_process(man, pipeline, functions, process_spec, all_specs)
    elif args.process:
        raise SystemExit(f"--process {args.process} : aucun pipeline à plusieurs process déclaré")
    expected_args = ('item', 'ctx')
    if args.function:
        if args.process:
            raise SystemExit('--function et --process visent deux trous différents : un seul')
        if args.function == 'instant_result' and 'instant' not in (proc.get('endpoints') or []):
            raise SystemExit("--function instant_result : le manifeste ne déclare pas la route "
                             "`instant`")
        nom_impose, expected_args = args.function, OTHER_HOLES[args.function]
    signature = ', '.join(expected_args)

    # Fichier mince du gabarit A2b : montre au modèle le wrapper et le trou EXACTS.
    from wama.common.manifests.codegen.tasks_gen import render_tasks
    mince, raison = render_tasks({**man, 'body': {**man['body'],
                                  'processing': {**proc, 'tasks': [
                                      t for t in proc.get('tasks') or []
                                      if t.get('function') == task]}}})
    if mince is None:
        raise SystemExit(f'gabarit tasks non rendable : {raison}')

    contrat = ast.get_docstring(ast.parse(
        (REPO_ROOT / 'wama/common/utils/task_skeleton.py').read_text(encoding='utf-8')))
    fewshot = '\n\n'.join(
        f'===== GLU RÉELLE ({app}) =====\n{_source_de(REPO_ROOT / chemin, noms)}'
        for app, chemin, noms in (FEWSHOT + (PROCESS_FEWSHOT if process_spec else ()))
        if app != args.app)

    corps = json.dumps(man, ensure_ascii=False, indent=1)
    jambes = '\n'.join(json.dumps(m, ensure_ascii=False) for m in resolus)
    inventaire = inventaire_app(args.app)
    briques = briques_communes(resolus, man, args.process)
    champs, props = champs_item(proc.get('item_model') or '', args.app)
    prop_code = property_bodies(proc.get('item_model') or '', args.app, props)
    from wama.common.manifests.codegen.tasks_gen import declared_settings_and_draw
    # Tâche à process UNIQUE seulement : un process de pipeline ne lit que les réglages qu'il
    # surveille (`process_checks`), le préambule complet les lirait tous.
    preamble = '' if (args.function or process_spec) else declared_settings_and_draw(man)
    user_msg = (
        f'CONTRAT de la brique run_item_task (docstring de task_skeleton.py) :\n{contrat}\n\n'
        f'EXEMPLES — glus réelles d\'apps WAMA existantes :\n{fewshot}\n\n'
        f'MANIFESTE de l\'app `{args.app}` :\n{corps}\n\n'
        f'MANIFESTES RÉSOLUS de ses requires (modèles + librairies) :\n{jambes}\n\n'
        f'MODULES RÉELS de l\'app (les SEULS imports d\'app autorisés ; les méthodes entre '
        f'{{}} sont les SEULES méthodes des classes) :\n'
        f'{inventaire or "(aucun module métier — pas d\'import d\'app)"}\n\n'
        + (f'BRIQUES COMMUNES à employer pour les modèles requis (imports AUTORISÉS, à '
           f'utiliser plutôt que tout appel direct à un fournisseur) :\n{briques}\n\n'
           if briques else '') +
        f'CHAMPS DU MODÈLE D\'ITEM `{proc.get("item_model") or "?"}` (les clés de `fields` '
        f'du retour DOIVENT en faire partie) :\n{", ".join(champs) or "(inconnus)"}\n'
        f'Propriétés lisibles en plus : {", ".join(props) or "(aucune)"} — tout autre '
        f'attribut d\'item est INTERDIT.\n'
        + (f'Ce qu\'elles rendent (leur code) :\n{prop_code}\n' if prop_code else '') + '\n'
        f'FICHIER MINCE généré (le wrapper appelle ta glu) :\n{mince}\n\n'
        + (f'PRÉAMBULE COMMUN — la lecture des réglages et le tirage du modèle, tels que WAMA les '
           f'compose pour toutes ses apps : le RECOPIER TEL QUEL en tête du corps, puis employer '
           f'`opts` (réglages) et `key` (modèle tiré) — ne relire aucun réglage ni tirer aucun '
           f'modèle autrement :\n{preamble}\n\n' if preamble else '')
        + (f'{process_matter}\n\n' if process_matter else '') +
        f'Écris la fonction `{nom_impose}({signature})` qui remplit ce trou — et lui SEUL '
        f'(bloc ```python seul).')[:MAX_MATTER_CHARS]

    model = resolve_model(args.provider, 'codegen', args.model)
    print(f'[codegen] {args.provider} / {model} | app : {args.app} | glu : {nom_impose}')
    # La garde GPU COMMUNE des rôles (2026-10-13) ; elle vaut pour l'appel ET pour les réparations.
    keep_alive = local_llm_guard(args.provider, model, force=args.force, wait_max=args.wait_max,
                                 log=lambda m: print(f'[codegen] {m}'))
    def judge(code: str) -> dict:
        verif = controles(code, nom_impose, args.app,
                          item_fields=[c.split(' (')[0] for c in champs],
                          settings_fields=((proc.get('model_spec') or {}).get('item') or {})
                          .get('params_fields'),
                          module_names=module_level_names(mince), expected_args=expected_args,
                          item_properties=props)
        if process_spec and verif['compile_ok']:
            verif['warnings'] += process_checks(
                code, nom_impose, process_spec, all_specs, read_by_bricks(man),
                ((proc.get('model_spec') or {}).get('item') or {}).get('params_fields'))
        if verif['compile_ok']:
            verif['warnings'] += draw_domain_checks(code, man)
            if not args.function:
                verif['warnings'] += preamble_checks(code, nom_impose, preamble)
        if verif['compile_ok'] and not process_spec and not args.function:
            verif['warnings'] += result_checks(
                code, nom_impose, (proc.get('backend_result') or {}).get('field') or '',
                ((proc.get('model_spec') or {}).get('item') or {}).get('input_field') or '')
        # Une brique que le manifeste DÉCLENCHE et que la glu n'appelle pas (2026-10-01 : `auto`
        # passé tel quel à la brique LLM au lieu d'être tiré par `resolve_model_choice`) — la
        # montrer dans la matière ne suffit pas, l'oubli doit se voir.
        if verif['compile_ok']:
            called = {getattr(n.func, 'id', None) or getattr(n.func, 'attr', None)
                      for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Call)}
            for _key, names in _triggered(resolus, man, args.process):
                # Un trou qui n'est pas un corps de tâche (`instant_result` : la SAISIE seule) n'a
                # qu'une part du métier : une fonction de la brique suffit.
                if args.function and called & set(names):
                    continue
                verif['warnings'] += [f'brique déclenchée par le manifeste non appelée : {name}'
                                      for name in names if name not in called]
        return verif

    response = call_llm(args.provider, model, PROMPT, user_msg, num_ctx=CODEGEN_NUM_CTX,
                       temperature=CODEGEN_TEMPERATURE, timeout=CODEGEN_TIMEOUT,
                       keep_alive=keep_alive)
    code = extract_code(response)
    verif = judge(code)
    # Tour de RÉPARATION (2026-10-05) : les contrôles mécaniques relevaient un défaut que le
    # modèle ne voyait jamais — l'humain le corrigeait à l'application, ou relançait au hasard
    # (vécu : le label `'writer'` écrit en dur, deux tirages de suite). Le modèle relit sa
    # proposition et les avertissements, une fois ; la chaîne juge encore la réponse, et les
    # deux essais restent dans la sortie. Toujours rien d'appliqué.
    attempts = []
    for _round in range(args.repair_rounds):
        if verif['compile_ok'] and verif['signature_ok'] and not verif['warnings']:
            break
        attempts.append({'code': code, 'checks': verif})
        print(f"[codegen] réparation {_round + 1} — {len(verif['warnings'])} avertissement(s)")
        tail = (f"\n\nTA PROPOSITION PRÉCÉDENTE :\n```python\n{code}\n```\n\n"
                f"Les CONTRÔLES MÉCANIQUES y ont relevé :\n"
                + '\n'.join(f'- {w}' for w in verif['warnings'] or ['(ne compile pas)'])
                + f"\n\nRends la fonction `{nom_impose}({signature})` corrigée, ENTIÈRE "
                  f"(bloc ```python seul).")
        repair_msg = user_msg[:max(0, MAX_MATTER_CHARS - len(tail))] + tail
        response = call_llm(args.provider, model, PROMPT, repair_msg, num_ctx=CODEGEN_NUM_CTX,
                           temperature=CODEGEN_TEMPERATURE, timeout=CODEGEN_TIMEOUT,
                           keep_alive=keep_alive)
        code = extract_code(response)
        verif = judge(code)

    verite = None
    if args.truth:
        module, _, fn = args.truth.partition(':')
        chemin = REPO_ROOT.joinpath(*module.split('.')).with_suffix('.py')
        verite = {'ref': args.truth, 'source': _source_de(chemin, (fn,))}

    # `write_output` produit EXACTEMENT le même fichier qu'avant : le nom se compose
    # `{role}_{slug}_{horodatage}.json`, donc `codegen_{app}_{task}_{horodatage}.json` avec
    # ce slug, et l'enveloppe pose les mêmes `status`/`role` en tête. Vérifié avant bascule.
    sortie = write_output('codegen', f'{args.app}_{task}' + (f'_{args.process}' if process_spec
                                                              else '')
                          + (f'_{args.function}' if args.function else ''), {
        'provider': args.provider,
        'model': model,
        'app': args.app, 'task': task, 'function': nom_impose,
        **({'process': args.process} if process_spec else {}),
        **({'repaired_from': attempts} if attempts else {}),
        'checks': verif,
        'code': code,
        # La réponse BRUTE (2026-10-01) : un code mal extrait ne se diagnostique qu'en la relisant.
        'raw_response': response,
        'truth': verite,
        'matter_chars': len(user_msg),
    })

    print(f'[codegen] → {sortie.relative_to(REPO_ROOT)}')
    print(f"[codegen] compile={verif['compile_ok']} signature={verif['signature_ok']} "
          f"warnings={len(verif['warnings'])}"
          + (f' — {verif["warnings"][:3]}' if verif['warnings'] else ''))
    print('[codegen] juge profond = harnais C après application HUMAINE (worktree).')


if __name__ == '__main__':
    main()
