#!/usr/bin/env python3
"""
Rôle « backend » — le LLM de la MARCHE B2 (ROUTE §10.3) : écrit le backend WAMA d'un modèle
installé dont le moteur n'a pas encore d'exécutant.

La route le prévoyait depuis le 03/09 — « le LLM de la marche B doit piocher dans le vivier
pour s'inspirer du plus approchant » (`backend_inventory`, écrit pour lui) — sans que rien ne
l'implémente : les trois backends B2 livrés (Table Transformer, Audio8, Qwen3-TTS) ont été écrits
à la main. Premier essai d'autonomie décidé par Fabien le 2026-09-29, sur l'intégration de
modèles, avant les apps média.

Pilote BORNÉ (même discipline que les cinq autres rôles) :
  1. matière MÉCANIQUE : manifeste du modèle (anatomie + moteur — sans eux, REFUS), source du
     CONTRAT dérivé de la tâche, extrait du contrat commun, 1-2 VOISINS tirés du vivier (même
     contrat, même moteur), inventaire du snapshot et code d'inférence PUBLIÉ avec le modèle ;
  2. UN appel LLM (bridé au niveau développement, `role_utils.resolve_model`) ;
  3. contrôles MÉCANIQUES (`backend_proposals.check_source`), résolution SIMULÉE par
     l'inventaire, smoke CPU PAR CONTRAT (`backend_proposals.SMOKES` : génération d'images, ou
     transcription d'un extrait de parole réelle face à sa référence — 2026-10-02 —, génération
     d'un court morceau — 2026-11-10…) ; UNE reprise sur le verdict des contrôles, UNE sur celui
     de l'essai, chacun rendu mot pour mot ;
  4. écrit la proposition dans `outputs/` (PENDING_HUMAN_VALIDATION). L'ÉCRITURE dans
     `wama/common/backends/` est le geste « Valider » du model manager, jamais ce script.

Usage (racine du repo, venv_linux) :
    python wama-dev-ai/run_backend.py --catalog huggingface:Bartholomheow/Supra2-IMG-ONNX
    python wama-dev-ai/run_backend.py --catalog … --dry-run      # matière seule, aucun LLM
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django  # noqa: E402

django.setup()

from role_utils import (  # noqa: E402
    LONG_WRITE_NUM_CTX, add_llm_arguments, call_llm, local_llm_guard, resolve_model, write_output)

PROMPT = (Path(__file__).parent / 'prompts' / 'backend.txt').read_text(encoding='utf-8')
CONTRACT_CHARS = 9000
BASE_CHARS = 7000
NEIGHBOUR_CHARS = 7000
MODEL_CHARS = 16000
MAX_FILES = 60
#: Fichiers d'inférence qu'un dépôt publie à côté des poids — la recette à reproduire.
INFERENCE_FILES = ('example_inference.py', 'inference.py', 'pipeline_config.json',
                   'config.json', 'model_index.json', 'README.md')


def _read(path: Path, limit: int) -> str:
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    return text if len(text) <= limit else text[:limit] + '\n# … [tronqué]\n'


def base_excerpt() -> str:
    """La tête de la classe `BaseModelBackend` (les attributs déclaratifs — ENGINE,
    REQUIRED_PACKAGES… — et leur sens), PUIS ses méthodes abstraites, lues par l'AST : le contrat
    à implémenter. Mesuré le 2026-11-10 : elles commencent au 22 293ᵉ caractère de la classe, et
    l'extrait tronqué à 7 000 (3 500 en compact) ne les a jamais servies — trois modules d'ACE-Step
    ont écrit `load(...) -> None`, chargé tous les poids, et échoué à l'essai."""
    import ast

    from wama.common.services.backend_proposals import backends_dir
    text = (backends_dir() / 'base.py').read_text(encoding='utf-8')
    start = text.find('class BaseModelBackend')
    if start < 0:
        return ''
    head = text[start:start + BASE_CHARS]
    cls = next((n for n in ast.parse(text).body
                if isinstance(n, ast.ClassDef) and n.name == 'BaseModelBackend'), None)
    lines = text.splitlines()
    # Chaque méthode abstraite telle qu'ÉCRITE, décorateurs compris (`is_loaded` est une
    # `@property` abstraite : le perdre ferait écrire une méthode).
    abstract = ['\n'.join(lines[n.decorator_list[0].lineno - 1:n.end_lineno])
                for n in (cls.body if cls else [])
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and any(getattr(d, 'id', getattr(d, 'attr', '')) == 'abstractmethod'
                        for d in n.decorator_list)]
    return (head + '\n    # … [tronqué]\n\n    # ── Les méthodes ABSTRAITES du contrat commun '
            '(signatures exactes, à implémenter) ──\n' + '\n\n'.join(abstract))


def task_engines(task: str) -> set:
    """Moteurs des modèles du catalogue qui font la MÊME tâche — ceux dont l'app appelle déjà le
    backend avec la signature qu'elle attend (le composer : `generate(model_id, prompt, …)`)."""
    from wama.common.services.backend_inventory import resolvable_entries
    from wama.model_manager.models import AIModel
    if not task:
        return set()
    engines = {((m.composition or {}).get('runtime') or {}).get('engine')
               for m in AIModel.objects.filter(capabilities__task=task)} - {None, ''}
    # Un moteur PARTAGÉ ne dit rien de la tâche : `transformers` sert plusieurs backends
    # (profondeur, légendes…) — le compter donnait le bonus de tâche à tous, et les plus courts
    # gagnaient. Seul un moteur servi par UN module désigne le backend de la tâche.
    modules = {}
    for e in resolvable_entries():
        modules.setdefault(e.engine, set()).add(e.module)
    return {e for e in engines if len(modules.get(e) or ()) == 1}


def neighbours(engine: str, contract: tuple, task: str = '', limit: int = 2) -> list:
    """Backends du vivier les plus proches : même TÂCHE d'abord (l'app les appelle déjà, ils
    portent la signature qu'elle attend), puis même contrat ET même moteur — le plus court à
    lire en premier (un exemple long noie la consigne).

    ⚠ La tâche est entrée le 2026-10-01 (YuE2, text-to-music) : sur le contrat COMMUN, que
    presque tous les backends héritent, le classement rendait les deux fichiers les plus courts
    du vivier — profondeur et visages — au lieu des backends musicaux que le composer appelle."""
    from wama.common.services.backend_inventory import _file_classes, resolvable_entries
    from wama.common.services.backend_proposals import backends_dir
    same_task = task_engines(task)
    scored, seen = [], set()
    for e in resolvable_entries():
        if not e.module.startswith('wama.common.backends.') or e.module in seen:
            continue
        seen.add(e.module)
        path = backends_dir() / f"{e.module.rsplit('.', 1)[-1]}.py"
        classes, _ = _file_classes(path)
        same_contract = any(contract[1] in c['bases'] for c in classes.values())
        score = 4 * (e.engine in same_task) + 2 * same_contract + (e.engine == engine)
        if score:
            scored.append((-score, path.stat().st_size, path))
    return [p for _, _, p in sorted(scored)[:limit]]


#: Budget de la matière lue dans le code VENDORISÉ du moteur.
VENDOR_CHARS = 14000
#: Reprises accordées au rôle sur le verdict de l'essai réel (chacune : un appel au modèle et un
#: essai sur CPU). Aucune n'est gardée si son essai échoue : le premier module reste proposé.
TRIAL_REPRISES = 2
#: Le README du clone est-il servi ? (le profil compact s'en passe : l'usage est dans la doc
#: d'inférence et l'entrée documentée)
VENDOR_README = True

#: Le profil COMPACT (`--compact`, 2026-11-10, Fabien : « réduis la matière envoyée au rôle […]
#: si ça passe avec une matière réduite, on sait qu'on peut le lancer en distant dans certaines
#: limites de contenu de la requête »). Mesuré le jour même : ILaaS et Albert coupent la requête
#: complète du backend d'ACE-Step (~91 000 caractères, « Connection error ») et répondent aux
#: appels courts. Les mêmes sections, aux budgets resserrés ; un seul voisin, sans README.
COMPACT_BUDGETS = {'BASE_CHARS': 3500, 'NEIGHBOUR_CHARS': 5000, 'MODEL_CHARS': 4000,
                   'MAX_FILES': 20, 'VENDOR_CHARS': 8000, 'VENDOR_README': False,
                   'NEIGHBOURS': 1, 'MANIFEST_CHARS': 4000}
NEIGHBOURS = 2
MANIFEST_CHARS = 6000


def vendor_material(engine: str, repo_id: str) -> str:
    """La recette d'un moteur VENDORISÉ (route library, voie vendor) : le fichier qui charge le
    modèle par défaut (`from_pretrained`) et l'usage du README du clone. Sans elle, le rôle ne
    voyait que le snapshot des POIDS — et devait inventer l'API du moteur (2026-10-01, YuE2)."""
    from django.conf import settings
    from role_utils import vendor_loader_defaults
    root = Path(settings.BACKEND_VENDOR_DIR) / engine
    if not root.is_dir():
        return ''
    # Le GESTE d'import du contrat commun, dit en clair : le base.py servi au rôle est un extrait
    # tronqué qui n'atteint pas `import_vendored` (vécu le 2026-10-01 : `from yue2… import` nu).
    src = 'src' if (root / 'src').is_dir() else ''
    from wama.common.utils.download_calls import code_packages
    packages = sorted(code_packages(root, modules=False))
    from wama.common.services.backend_proposals import _vendored_code_caps_process_vram
    parts = [f"===== MOTEUR VENDORISÉ « {engine} » — À RESPECTER =====\n"
             f"Code cloné sous settings.BACKEND_VENDOR_DIR/{engine}/ (jamais installé dans le venv).\n"
             f"Déclarer `VENDORED = True` et `ENGINE = '{engine}'`, puis importer UNIQUEMENT par\n"
             f"`self.import_vendored('<paquet>.<module>'{', subdir=' + repr(src) if src else ''})` "
             f"(méthode de classe du contrat commun) — paquet(s) : {packages or '?'} ; un module "
             f"d'un paquet s'importe par son nom COMPLET (ses imports sont relatifs).\n"
             "Les poids se rangent sous le dossier DÉCLARÉ du modèle (catalogue) : passer "
             "`cache_dir=` à `from_pretrained`, ne jamais muter HF_HUB_CACHE/HF_HOME. Les "
             "composants « dépôt frère » (composition `repo`, absents de component_paths) se "
             "lisent par `wama.common.utils.model_components.component_repos(clé)` → "
             "{rôle: (dépôt HF, cache_dir)} : passer l'identifiant ET ce cache_dir."
             + ("\n⚠ Ce moteur plafonne la VRAM de TOUT le processus "
                "(`torch.cuda.set_per_process_memory_fraction`) : la rendre par "
                "`torch.cuda.set_per_process_memory_fraction(1.0)` dans unload()."
                if _vendored_code_caps_process_vram(engine) else '')]
    if vendor_loader_defaults(root, repo_id):
        for path in sorted(root.rglob('*.py')):
            if 'tests' in path.parts:
                continue
            text = _read(path, VENDOR_CHARS)
            if 'def from_pretrained' in text and repo_id in text:
                parts.append(f'===== CODE VENDORISÉ : {path.relative_to(root)} =====\n{text}')
                break
    readme = root / 'README.md'
    if VENDOR_README and readme.is_file():
        parts.append(f'===== README DU MOTEUR VENDORISÉ =====\n{_read(readme, VENDOR_CHARS // 2)}')
    # La DOCUMENTATION D'INFÉRENCE que le clone publie (2026-11-08, ACE-Step : ni son README ni
    # aucun `from_pretrained` ne montraient son API — `initialize_service`, `generate_music`,
    # `docs/en/INFERENCE.md`) : le pendant, côté moteur, des `INFERENCE_FILES` du snapshot.
    docs = sorted((p for p in root.rglob('*.md') if p.stem.lower() == 'inference'
                   and 'tests' not in p.parts),
                  key=lambda p: ('/en/' not in p.as_posix(), len(p.parts)))
    if docs:
        parts.append(f'===== DOCUMENTATION D\'INFÉRENCE DU MOTEUR : {docs[0].relative_to(root)} '
                     f'=====\n{_read(docs[0], VENDOR_CHARS)}')
    # Ce que le code du moteur TÉLÉCHARGE lui-même, et ce qui y mène — la lecture du contrôle de
    # la route (`download_calls`) : le backend n'en appelle aucune fonction, les poids sont là.
    from wama.common.utils.download_calls import functions_reaching_download
    reaching = functions_reaching_download(root)
    if reaching:
        parts.append(
            "===== FONCTIONS DU MOTEUR QUI TÉLÉCHARGENT, OU QUI Y MÈNENT — N'EN APPELER AUCUNE "
            "=====\nLes poids sont DÉJÀ installés par la route WAMA ; un chargement qui passe par "
            "l'une d'elles téléchargerait à côté. Appeler les chargeurs qu'elles appellent, sur les "
            "chemins de `component_paths` :\n"
            + '\n'.join(f'{name}  ({where})' for name, where in reaching.items()))
        # L'entrée DOCUMENTÉE qui y mène, en entier : c'est elle que le backend reproduit, ses
        # chargeurs appelés sur les chemins installés, sans le téléchargement ni rien qui écrive
        # dans le dossier des poids.
        documented = docs[0].read_text(encoding='utf-8', errors='replace') if docs else ''
        for name, where in reaching.items():
            if documented and re.search(rf'\b{re.escape(name)}\s*\(', documented):
                source = _function_source(root / where.rsplit(':', 1)[0], name)
                if source:
                    parts.append(f'===== CODE DE L\'ENTRÉE DOCUMENTÉE {name} ({where}) — à '
                                 f'reproduire SANS ses téléchargements =====\n'
                                 f'{source[:VENDOR_CHARS]}')
                    parts.append(entry_loaders_material(root, engine, name, source))
    return '\n\n'.join(parts)


def public_api(root: Path, budget: int) -> str:
    """Ce qu'une librairie EXPOSE, lu par AST sans l'importer : la signature et la docstring de
    chaque nom public — pour une classe, son constructeur et ses méthodes publiques. C'est ce
    qu'un appelant doit savoir ; le code interne n'y est pas.

    D'ABORD ce que le paquet RÉEXPORTE depuis son `__init__` (dans l'ordre de `__all__` s'il en
    a un) : c'est l'API qu'il annonce. Le reste suit tant que le budget le permet — servis par
    ordre de nom de fichier, la ligne de commande et le diagnostic d'un paquet passaient avant la
    classe à appeler, et sa méthode de travail tombait hors budget (mesuré le 2026-12-03)."""
    import ast

    def signature(node) -> str:
        try:
            return f"{node.name}({ast.unparse(node.args)})"
        except Exception:
            return f'{node.name}(…)'

    def doc(node, limit: int, indent: str = '    ') -> str:
        text = (ast.get_docstring(node) or '').strip()
        return (f'\n{indent}' + text[:limit].replace('\n', f'\n{indent}')) if text else ''

    def card(node) -> str:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return f'def {signature(node)}' + doc(node, 600)
        if isinstance(node, ast.ClassDef):
            lines = [f'class {node.name}:' + doc(node, 1400)]
            for member in node.body:
                if (isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef))
                        and (member.name == '__init__' or not member.name.startswith('_'))):
                    lines.append(f'    def {signature(member)}' + doc(member, 500, '        '))
            return '\n'.join(lines)
        try:
            return ast.unparse(node)[:200]
        except Exception:
            return ''

    def name_of(node) -> str:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return node.name
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)):
            return node.targets[0].id
        return ''

    files = [root] if root.is_file() else sorted(
        (p for p in root.rglob('*.py') if 'tests' not in p.parts),
        key=lambda p: (p.name != '__init__.py', len(p.parts), p.name))
    trees = {}
    for path in files:
        try:
            trees[path] = ast.parse(path.read_text(encoding='utf-8', errors='replace'))
        except (OSError, SyntaxError, ValueError):
            continue

    def shown(path) -> str:
        return path.name if root.is_file() else f'{root.name}/{path.relative_to(root).as_posix()}'

    # Ce que chaque `__init__` réexporte : nom → fichier d'où il vient (dernier segment du module).
    exported, order = {}, []
    for path, tree in trees.items():
        if path.name != '__init__.py':
            continue
        for node in tree.body:
            if isinstance(node, ast.ImportFrom) and node.module:
                source = path.parent / (node.module.rsplit('.', 1)[-1] + '.py')
                for alias in node.names:
                    if source in trees and not alias.name.startswith('_'):
                        exported.setdefault(alias.asname or alias.name, (source, alias.name))
            elif name_of(node) == '__all__':
                try:
                    order = [str(n) for n in ast.literal_eval(node.value)]
                except (ValueError, SyntaxError):
                    order = []
    # Fonctions et constantes avant les classes : leurs cartes sont courtes, et une classe
    # volumineuse placée avant elles dans `__all__` les faisait tomber hors budget.
    def is_class(public) -> bool:
        source, real = exported[public]
        return any(isinstance(n, ast.ClassDef) and n.name == real for n in trees[source].body)
    ranked = sorted(exported, key=lambda n: (is_class(n),
                                             order.index(n) if n in order else len(order), n))

    out, used, served = [], 0, set()

    def emit(text: str) -> bool:
        nonlocal used
        text = text[:max(0, budget - used)]
        if text:
            out.append(text)
            used += len(text) + 2
        return used < budget

    for path, tree in trees.items():
        if path.name == '__init__.py' and (ast.get_docstring(tree) or '').strip():
            emit(f'--- {shown(path)} ---\n"""' + ast.get_docstring(tree).strip()[:700] + '"""')
    for public in ranked:
        source, real = exported[public]
        node = next((n for n in trees[source].body if name_of(n) == real), None)
        text = card(node) if node is not None else ''
        if not text:
            continue
        served.add((source, real))
        if not emit(f'--- {shown(source)} — réexporté : `{public}` ---\n{text}'):
            return '\n\n'.join(out)
    for path, tree in trees.items():
        if path.name.startswith('_'):
            continue
        lines = [card(n) for n in tree.body
                 if name_of(n) and not name_of(n).startswith('_') and (path, name_of(n)) not in served
                 and (not isinstance(n, ast.Assign) or name_of(n).isupper())]
        lines = [line for line in lines if line]
        if lines and not emit(f'--- {shown(path)} ---\n' + '\n'.join(lines)):
            break
    return '\n\n'.join(out)


def pip_engine_material(engine: str) -> str:
    """La recette d'un moteur installé PAR PIP (route library, canal pip) — le pendant de
    `vendor_material` : ce que WAMA MESURE de la librairie du moteur, pour que le rôle n'ait rien
    à deviner (2026-12-02, Voice Isolator : le backend validé déclarait le nom de la DISTRIBUTION
    dans `REQUIRED_PACKAGES`, annonçait un moteur « vendorisé », et supposait l'API de la
    librairie — il n'avait reçu que le snapshot des poids).

    Dit : le nom sous lequel la distribution S'IMPORTE (`library_index.distribution_modules`, lu
    sur le paquet installé), l'usage que sa fiche publie, le code de tête de son paquet, et les
    fonctions qui téléchargent (`download_calls`, la lecture du contrôle de la route). Vide quand
    le moteur n'a pas de librairie pip au registre (vendorisé : `vendor_material`)."""
    import importlib.metadata as im

    from wama.common.models import Library
    from wama.common.services.library_index import distribution_modules
    lib = Library.objects.filter(key=engine).first()
    spec = (getattr(lib, 'pip_spec', '') or '').strip()
    if lib is None or getattr(lib, 'vendor', None) or not spec:
        return ''
    dist = spec.partition('==')[0].split('[', 1)[0].strip()
    modules = sorted(distribution_modules(dist))
    head = (f"===== LIBRAIRIE DU MOTEUR « {engine} » — À RESPECTER =====\n"
            f"Installée par pip (route library) : `{spec}`. Ce n'est PAS un moteur vendorisé : ni "
            "`VENDORED`, ni `import_vendored`, ni `BACKEND_VENDOR_DIR`.\n")
    if not modules:
        return (head + "Elle n'est PAS ENCORE installée dans ce venv : son nom d'import ne se "
                "mesure pas. REQUIRED_PACKAGES = les noms que ton code IMPORTE (jamais le nom "
                f"pip `{dist}`), PIP_PACKAGES = ['{spec}'].")
    parts = [head + f"Elle S'IMPORTE sous : {', '.join(modules)}.\n"
             f"REQUIRED_PACKAGES = {modules!r} (noms d'IMPORT — jamais `{dist}`, le nom pip, qui va "
             f"épinglé dans PIP_PACKAGES = ['{spec}']).\n"
             "Les poids sont DÉJÀ installés par la route WAMA : les charger depuis les chemins de "
             "`component_paths(clé)`, jamais par l'identifiant du dépôt (qui téléchargerait)."]
    try:
        found = im.distribution(dist)
        usage = (found.metadata.get_payload() or found.metadata.get('Description') or '').strip()
    except Exception:
        found, usage = None, ''
    if usage:
        parts.append(f'===== USAGE PUBLIÉ PAR LA LIBRAIRIE (sa fiche) =====\n{usage[:VENDOR_CHARS // 2]}')
    for module in modules:
        root = Path(found.locate_file(module)) if found is not None else None
        if root is None or not root.exists():
            continue
        # L'API PUBLIQUE, pas le début des fichiers (2026-12-03) : servi par tranches de fichier,
        # le rôle n'avait pas reçu le constructeur de la classe qu'il devait appeler (ligne 226
        # d'un fichier coupé à 2 600 caractères) — il a passé un DOSSIER là où elle veut le
        # fichier du point de contrôle.
        card = public_api(root, VENDOR_CHARS)
        if card:
            parts.append(f'===== API PUBLIQUE DE LA LIBRAIRIE `{module}` (signatures et '
                         f'docstrings, lues par AST) =====\n{card}')
        if root.is_dir():
            from wama.common.utils.download_calls import functions_reaching_download
            reaching = functions_reaching_download(root)
            if reaching:
                parts.append(
                    "===== FONCTIONS DE LA LIBRAIRIE QUI TÉLÉCHARGENT, OU QUI Y MÈNENT — N'EN "
                    "APPELER AUCUNE SANS CHEMIN LOCAL =====\n"
                    + '\n'.join(f'{name}  ({where})' for name, where in reaching.items()))
    return '\n\n'.join(parts)


def entry_loaders_material(root: Path, engine: str, entry: str, entry_source: str) -> str:
    """Les CHARGEURS à appeler à la place d'une entrée qui télécharge — la phrase même du refus
    de `check_source` (`backend_proposals.replacing_loaders`), puis leur code, dans l'ordre où
    l'entrée les appelle : leurs signatures et ce qu'ils attendent des chemins (2026-11-10 —
    deux modèles, à qui l'on disait seulement de ne pas appeler `initialize_service`, l'ont
    rappelé)."""
    from wama.common.services.backend_proposals import replacing_loaders
    from wama.common.utils.download_calls import entry_loaders
    loaders = entry_loaders(root, entry)['loaders']
    parts = [f'===== À LA PLACE DE {entry} =====\n{replacing_loaders(engine, entry)}']
    # Chaque chargeur a sa PART du budget : son code entier s'il y tient, sinon ce que le rôle doit
    # en savoir — sa signature et les lignes qui emploient ses paramètres. Le budget épuisé dans
    # l'ordre d'appel laissait les derniers DEHORS : au profil compact, `_load_vae_model` (qui
    # joint lui-même `vae` au dossier reçu) n'était pas servi, et le module passait `…/vae`
    # (2026-11-10, `…/vae/vae` à l'essai).
    budget = VENDOR_CHARS
    order = sorted(loaders, key=lambda n: (entry_source.find(n) % (len(entry_source) + 1), n))
    for index, name in enumerate(order):
        source = _function_source(root / loaders[name].rsplit(':', 1)[0], name)
        if not source:
            continue
        share = max(budget // (len(order) - index), 0)
        shown = source if len(source) <= share else parameter_uses(source)
        budget -= len(shown)
        parts.append(f'----- {name} ({loaders[name]})'
                     + ('' if shown is source else ' — signature et emplois de ses paramètres')
                     + f' -----\n{shown}')
    return '\n'.join(parts)


def parameter_uses(source: str) -> str:
    """La signature d'une fonction, puis chaque ligne de son corps qui emploie l'un de ses
    paramètres — ce qu'un appelant doit savoir pour lui passer les bons chemins, en quelques
    lignes au lieu du corps entier."""
    import ast
    try:
        node = ast.parse(source).body[0]
    except (SyntaxError, IndexError):
        return source[:600]
    params = {a.arg for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]}
    params -= {'self', 'cls'}
    lines = source.splitlines()
    # La docstring fait partie de la tête : c'est elle qui dit ce qu'un paramètre doit désigner
    # (`checkpoint_dir: Root checkpoint directory … = <checkpoint_dir>/vae`, ACE-Step).
    first = node.body[0] if node.body else None
    documented = (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                  and isinstance(first.value.value, str))
    end = (first.end_lineno if documented else first.lineno - 1) if first else 1
    head = lines[:end]
    used = [line for line in lines[len(head):]
            if any(re.search(rf'\b{re.escape(p)}\b', line) for p in params)]
    return '\n'.join(head + ['    # … lignes qui emploient ses paramètres :'] + used)


def _function_source(path: Path, name: str) -> str:
    """Le source de la fonction `name` du module `path`, '' si introuvable."""
    import ast
    try:
        text = path.read_text(encoding='utf-8', errors='replace')
        tree = ast.parse(text)
    except (OSError, SyntaxError, ValueError):
        return ''
    node = next((n for n in ast.walk(tree)
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == name), None)
    return (ast.get_source_segment(text, node) or '') if node is not None else ''


def components_material(model_key: str, root: Path) -> str:
    """Ce que `component_paths(clé)` rend ICI, rôle par rôle — un FICHIER chacun — et l'expression
    qui en remonte à la racine des poids. Vécu le 2026-11-10 (ACE-Step) : ses chargeurs attendent
    des DOSSIERS (`checkpoint_dir`, `model_checkpoint_path`) ; deux propositions du même modèle ont
    remonté l'une de deux niveaux (juste), l'autre d'un seul (`…/vae/vae`, introuvable à l'essai)."""
    from wama.common.utils.model_components import ComponentsUnavailable, component_paths
    try:
        paths = component_paths(model_key)
    except ComponentsUnavailable as e:
        return f'===== component_paths =====\n{e}'
    lines = []
    for role, path in paths.items():
        try:
            depth = len(path.relative_to(root).parts)
        except ValueError:
            lines.append(f'paths[{role!r}] = {path}  (hors du snapshot)')
            continue
        to_root = 'parent' if depth == 1 else f'parents[{depth - 1}]'
        lines.append(f'paths[{role!r}] = <racine>/{path.relative_to(root).as_posix()}  — son '
                     f'dossier : paths[{role!r}].parent ; la racine des poids : '
                     f'paths[{role!r}].{to_root}')
    return (f"===== CE QUE component_paths('{model_key}') REND SUR CETTE MACHINE =====\n"
            "Un FICHIER par rôle. Un chargeur qui attend un DOSSIER reçoit le dossier du composant "
            "ou la racine des poids, selon ce que son code joint ensuite — jamais le fichier.\n"
            + '\n'.join(lines))


def model_material(row) -> str:
    """Inventaire du snapshot + fichiers d'inférence publiés (README en DERNIER : il déborde)."""
    from wama.common.utils.model_components import snapshot_dir
    root = snapshot_dir(row)
    if root is None:
        raise SystemExit(f"[backend] poids introuvables pour {row.model_key}")
    files = sorted((p for p in root.rglob('*') if p.is_file()),
                   key=lambda p: p.stat().st_size, reverse=True)[:MAX_FILES]
    parts = ['===== INVENTAIRE DU SNAPSHOT =====\n' + '\n'.join(
        f'{p.relative_to(root)}  ({p.stat().st_size / 1e6:.1f} Mo)' for p in files),
             components_material(row.model_key, root)]
    for name in INFERENCE_FILES:
        found = next(iter(sorted(root.rglob(name))), None)
        if found is not None:
            parts.append(f'===== {found.relative_to(root)} =====\n{_read(found, MODEL_CHARS)}')
    return '\n\n'.join(parts)[:MODEL_CHARS * 2]


def module_name(model_key: str) -> str:
    stem = re.sub(r'[^a-z0-9]+', '_', model_key.rsplit(':', 1)[-1].split('/')[-1].lower())
    return f"{stem.strip('_')}_backend"


def extract_code(text: str) -> str:
    m = re.search(r'```(?:python)?\s*\n(.*?)```', text, re.S)
    return (m.group(1) if m else text).strip() + '\n'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--catalog', required=True, help="Clé AIModel du modèle INSTALLÉ")
    ap.add_argument('--dry-run', action='store_true', help='Matière seule, aucun appel LLM')
    ap.add_argument('--no-smoke', action='store_true', help='Sauter le smoke CPU')
    ap.add_argument('--compact', action='store_true',
                    help='Matière réduite (COMPACT_BUDGETS) : une requête plus courte')
    add_llm_arguments(ap, role='dev')
    args = ap.parse_args()
    if args.compact:
        globals().update(COMPACT_BUDGETS)

    from wama.common.manifests.builtin.model import extract_model
    import wama.common.services.backend_proposals as bp
    from wama.model_manager.models import AIModel

    row = AIModel.objects.filter(model_key=args.catalog).first()
    if row is None:
        raise SystemExit(f"[backend] {args.catalog!r} absent du catalogue")
    manifest = extract_model(args.catalog)
    compo = (manifest.get('body') or {}).get('composition') or {}
    engine = (compo.get('runtime') or {}).get('engine') or ''
    if not engine or not compo.get('components'):
        raise SystemExit(
            f"[backend] REFUS : {args.catalog} ne déclare pas son anatomie et son moteur "
            "(composition.components + runtime.engine). Rôle `model` d'abord, puis Valider au "
            "model manager — un backend ne s'écrit pas sur une anatomie devinée.")
    task = (row.capabilities or {}).get('task') or ''
    contract = bp.contract_for_task(task)
    model_id = bp.model_id_of(args.catalog)
    module = module_name(args.catalog)
    # Le module que cette proposition REMPLACERAIT n'est pas un voisin (2026-12-02) : le backend
    # fautif de Voice Isolator était servi au rôle comme exemple à suivre.
    near = [p for p in neighbours(engine, contract, task, limit=NEIGHBOURS + 1)
            if p.stem != module][:NEIGHBOURS]
    print(f'[backend] {args.catalog} | tâche {task or "?"} | moteur {engine} | contrat '
          f'{contract[1]} | module {module} | voisins {[p.name for p in near]}')

    material = model_material(row)
    vendored = vendor_material(engine, row.hf_repo)
    if vendored:
        print(f'[backend] moteur VENDORISÉ : {len(vendored)} caractères de code/README du clone')
    piped = pip_engine_material(engine)
    if piped:
        print(f'[backend] librairie pip du moteur : {len(piped)} caractères (nom d\'import, usage, code)')
    user_msg = '\n\n'.join([
        f"CLÉ CATALOGUE : {args.catalog}\nIDENTIFIANT DU MODÈLE (clé de SUPPORTED_MODELS) : "
        f"{model_id}\n⚠ `load(model)` REÇOIT CET IDENTIFIANT (`{model_id}`), jamais la clé "
        f"catalogue : les poids se lisent par `component_paths('{args.catalog}')` — la clé "
        f"catalogue écrite en clair, ou `SUPPORTED_MODELS[model]['model_key']` —, JAMAIS par "
        f"`component_paths(model)` (refusé au contrôle), et un "
        f"composant est un FICHIER (`paths['<rôle>']` est le chemin du fichier de poids).\n"
        f"MOTEUR (ENGINE) : {engine}\nCONTRAT : {contract[1]} "
        f"(from .{contract[0]} import {contract[1]})\nMÉTHODES À IMPLÉMENTER : "
        f"{sorted(bp.required_methods(contract))}",
        f"===== MANIFESTE DU MODÈLE =====\n{json.dumps(manifest.get('body'), ensure_ascii=False, indent=1)[:MANIFEST_CHARS]}",
        f"===== CONTRAT : {contract[0]}.py =====\n{_read(bp.backends_dir() / f'{contract[0]}.py', CONTRACT_CHARS)}",
        f"===== CONTRAT COMMUN (extrait de base.py) =====\n{base_excerpt()}",
        *[f"===== VOISIN : {p.name} =====\n{_read(p, NEIGHBOUR_CHARS)}" for p in near],
        f"===== SOURCES DU MODÈLE =====\n{material}",
        *([vendored] if vendored else []),
        *([piped] if piped else []),
        "Écris le module de backend (un seul bloc ```python).",
    ])
    print(f'[backend] matière : {len(user_msg)} caractères'
          + (' (profil compact)' if args.compact else ''))
    if args.dry_run:
        print('[backend] --dry-run : aucun appel LLM')
        return

    model = resolve_model(args.provider, 'dev', args.model)
    print(f'[backend] {args.provider} / {model}')
    # La garde GPU COMMUNE des rôles (2026-10-13) : ce rôle ne posait que le keep_alive.
    keep_alive = local_llm_guard(args.provider, model, force=args.force, wait_max=args.wait_max,
                                 log=lambda m: print(f'[backend] {m}'))
    reply = call_llm(args.provider, model, PROMPT, user_msg, num_ctx=LONG_WRITE_NUM_CTX,
                     keep_alive=keep_alive, timeout=1800)
    code = extract_code(reply)

    def reprise(code, heading, defects):
        """La réponse du modèle à son module rendu avec un VERDICT mécanique, mot pour mot ; None
        s'il ne répond pas."""
        request = (f"{user_msg}\n\nTON MODULE :\n```python\n{code}```\n\n{heading}\n"
                   + '\n'.join(f'- {e}' for e in defects)
                   + "\n\nCorrige ce qui est refusé, garde le reste, et rends le module complet "
                     "(un seul bloc ```python).")
        try:
            return extract_code(call_llm(args.provider, model, PROMPT, request,
                                         num_ctx=LONG_WRITE_NUM_CTX, keep_alive=keep_alive,
                                         timeout=1800))
        except (RuntimeError, ValueError) as e:
            print(f'[backend] reprise sans réponse ({e}) : la première est gardée')
            return None

    def check(code):
        return bp.check_source(code, engine=engine, model_id=model_id, contract=contract)

    def run_smoke(code):
        return bp.smoke(code, module=module, model_key=args.catalog, contract=contract,
                        out_dir=REPO_ROOT / 'wama-dev-ai' / 'outputs')

    checks = check(code)
    # UNE reprise sur le verdict des contrôles, comme le rôle `model` sur celui de « Valider »
    # (2026-11-08, ACE-Step par l'assistant) : refusé pour trois défauts mécaniques
    # (`SUPPORTED_MODELS` dans la classe, `initialize_service` qui télécharge, le clone nommé en
    # paquet requis), le backend restait dans la file sans que le rôle puisse se corriger. Les
    # refus sont rendus au modèle mot pour mot ; la reprise n'est gardée que moins refusée.
    if not checks['ok']:
        print(f"[backend] contrôles refusent : {checks['errors']} — une reprise")
        second = reprise(code, 'Les contrôles de WAMA le REFUSENT :', checks['errors'])
        if second:
            second_checks = check(second)
            kept = len(second_checks['errors']) < len(checks['errors'])
            print(f"[backend] reprise : {len(second_checks['errors'])} refus contre "
                  f"{len(checks['errors'])} — " + ('gardée' if kept else 'écartée'))
            if kept:
                code, checks = second, second_checks
    smoke = None
    if checks['ok'] and not args.no_smoke:
        smoke = run_smoke(code)
        # Et des reprises sur le verdict de l'ESSAI RÉEL (2026-11-10, ACE-Step) : le module passait
        # les contrôles, chargeait le modèle, puis la génération échouait sur une erreur que l'essai
        # nomme exactement (un rappel de progression à un argument, le moteur en passe deux) —
        # le rôle ne la recevait jamais. Gardée seulement si son essai réussit.
        # `TRIAL_REPRISES` (2026-12-03) : chaque reprise part du DERNIER module et de son erreur.
        # Une seule reprise jetait un module qui avait corrigé l'erreur dite et échouait PLUS LOIN
        # (Voice Isolator : un import manquant corrigé, puis le chargement) — et le rôle rendait le
        # premier, celui qui ne s'importait même pas.
        attempt, attempt_smoke = code, smoke
        for turn in range(TRIAL_REPRISES):
            if not attempt_smoke.get('ran') or attempt_smoke.get('ok'):
                break
            print(f"[backend] l'essai échoue : {attempt_smoke.get('error')} — "
                  f"reprise {turn + 1}/{TRIAL_REPRISES}")
            second = reprise(attempt, "L'ESSAI RÉEL de WAMA (chargement, puis une exécution sur "
                                      "CPU) ÉCHOUE :", [attempt_smoke.get('error') or '?'])
            second_checks = check(second) if second else None
            second_smoke = run_smoke(second) if second_checks and second_checks['ok'] else None
            kept = bool(second_smoke and second_smoke.get('ok'))
            print(f"[backend] reprise de l'essai : "
                  + (str(second_smoke) if second_smoke else 'refusée aux contrôles' if second
                     else 'sans réponse') + (' — gardée' if kept else ' — écartée'))
            if kept:
                code, checks, smoke = second, second_checks, second_smoke
            if kept or not second_smoke:
                break                # réussie ; ou rien d'exécuté à reprendre
            attempt, attempt_smoke = second, second_smoke
    resolution = (bp.simulate_resolution(code, module=module, engine=engine, model_id=model_id,
                                         task=task)
                  if checks['ok'] else None)
    out = write_output('backend', args.catalog, {
        'model_key': args.catalog, 'module': module, 'engine': engine,
        'contract': list(contract), 'provider': args.provider, 'model': model,
        'neighbours': [p.name for p in near], 'checks': checks, 'resolution': resolution,
        'smoke': smoke, 'code': code})
    print(f'[backend] → {out.relative_to(REPO_ROOT)}')
    print(f"[backend] contrôles : {'OK' if checks['ok'] else checks['errors']}"
          + (f" | avertissements : {checks['warnings']}" if checks['warnings'] else ''))
    if resolution:
        print(f"[backend] résolution simulée : {'CE backend' if resolution['resolved'] else resolution}")
    if smoke:
        print(f'[backend] smoke : {smoke}')
    print('[backend] à valider au model manager (section « Propositions »)')
    # Les administrateurs sont prévenus, comme pour un manifeste proposé (2026-11-13).
    from wama.common.manifests.proposals import announce
    announce('backend', args.catalog, str(out.relative_to(REPO_ROOT)))


if __name__ == '__main__':
    main()
