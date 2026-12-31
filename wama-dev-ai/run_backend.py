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
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django  # noqa: E402

django.setup()

from role_utils import (  # noqa: E402
    LONG_WRITE_NUM_CTX, add_llm_arguments, call_llm, local_llm_guard, resolve_model, write_output)

from wama.common.utils.llm_utils import EMPTY_RESPONSE_ERROR  # noqa: E402

PROMPT = (Path(__file__).parent / 'prompts' / 'backend.txt').read_text(encoding='utf-8')
CONTRACT_CHARS = 11500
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


def abstract_methods(text: str, class_name: str, beyond: int = 0) -> str:
    """Les méthodes ABSTRAITES de `class_name` telles qu'ÉCRITES, décorateurs compris (`is_loaded` est
    une `@property` abstraite : le perdre ferait écrire une méthode) ; `beyond` : celles-là seules qui
    finissent après ce caractère — ce qu'un extrait coupé là ne montre pas en entier."""
    import ast
    cls = next((n for n in ast.parse(text).body
                if isinstance(n, ast.ClassDef) and n.name == class_name), None)
    lines = text.splitlines(keepends=True)
    return '\n\n'.join(
        ''.join(lines[n.decorator_list[0].lineno - 1:n.end_lineno]).rstrip('\n')
        for n in (cls.body if cls else [])
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
        and any(getattr(d, 'id', getattr(d, 'attr', '')) == 'abstractmethod' for d in n.decorator_list)
        and sum(map(len, lines[:n.end_lineno])) > beyond)


def contract_excerpt(contract: tuple) -> str:
    """Le module du CONTRAT de la tâche, coupé à `CONTRACT_CHARS`, PUIS ses méthodes abstraites que la
    coupe laisse dehors. Mesuré le 2026-12-29 (Cohere) : celles de trois contrats (transcription, images,
    OCR) finissaient après la coupe, et le rôle n'a jamais lu la consigne de `transcribe` — le défaut
    que `base_excerpt` corrigeait pour le seul contrat commun."""
    from wama.common.services.backend_proposals import backends_dir
    path = backends_dir() / f'{contract[0]}.py'
    head = _read(path, CONTRACT_CHARS)
    text = _read(path, sys.maxsize)
    left_out = abstract_methods(text, contract[1], beyond=CONTRACT_CHARS) if len(text) > CONTRACT_CHARS else ''
    return head + ('\n    # ── Ses méthodes ABSTRAITES (signatures exactes, à implémenter) ──\n' + left_out
                   if left_out else '')


def base_excerpt() -> str:
    """La tête de la classe `BaseModelBackend` (les attributs déclaratifs — ENGINE,
    REQUIRED_PACKAGES… — et leur sens), PUIS ses méthodes abstraites, lues par l'AST : le contrat
    à implémenter. Mesuré le 2026-11-10 : elles commencent au 22 293ᵉ caractère de la classe, et
    l'extrait tronqué à 7 000 (3 500 en compact) ne les a jamais servies — trois modules d'ACE-Step
    ont écrit `load(...) -> None`, chargé tous les poids, et échoué à l'essai."""
    from wama.common.services.backend_proposals import backends_dir
    text = (backends_dir() / 'base.py').read_text(encoding='utf-8')
    start = text.find('class BaseModelBackend')
    if start < 0:
        return ''
    head = text[start:start + BASE_CHARS]
    return (head + '\n    # … [tronqué]\n\n    # ── Les méthodes ABSTRAITES du contrat commun '
            '(signatures exactes, à implémenter) ──\n'
            + abstract_methods(text, 'BaseModelBackend'))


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


#: L'essai que la machine a empêché faute de mémoire (`backend_proposals._host_fault`) se rejoue tel quel.
HOST_REPLAYS, HOST_WAIT_SECONDS = 3, 120
#: Budget de la matière lue dans le code VENDORISÉ du moteur.
VENDOR_CHARS = 14000
#: Reprises accordées au rôle sur le verdict de l'essai réel (chacune : un appel au modèle et un
#: essai sur CPU) — un PLAFOND : elles continuent tant que chacune AVANCE (son essai échoue sur une
#: autre erreur que celle qu'on lui a rendue), et s'arrêtent sur la première qui retombe sur la
#: même. Aucune n'est gardée si son essai échoue : le premier module reste proposé. Deux, jusqu'au
#: 2026-12-15 (clearvoice) : chaque reprise corrigeait l'erreur dite et butait sur la suivante, et
#: la série s'arrêtait à la troisième (décision de Fabien : continuer tant que chacune avance).
TRIAL_REPRISES = 5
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
                "(`torch.cuda.set_per_process_memory_fraction`) : rendre le plafond du gouverneur "
                "dans unload() par `wama.common.services.resource_governor.restore_cuda_cap()` "
                "— jamais 1.0, qui retire la garde anti-débordement du processus."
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
        documented = docs[0].read_text(encoding='utf-8', errors='replace') if docs else ''
        parts += documented_entries_material(root, engine, documented, repo_id)
    return '\n\n'.join(parts)


def trial_error(smoke: dict) -> str:
    """Ce qui distingue l'échec d'un essai : l'exception et l'appel qui l'a levée, lus dans la
    première ligne du verdict (`backend_proposals.failure_text`) — SANS la ligne du module proposé,
    qui bouge d'une reprise à l'autre pour la même erreur (2026-12-16, clearvoice :
    « `Fbank_Processor() takes no arguments` » aux lignes 248 puis 249, compté comme un progrès)."""
    first = ((smoke or {}).get('error') or '').strip().split('\n', 1)[0]
    return re.sub(r' — [\w.\-]+\.py ligne \d+(?: : `.*?`)?', '', first)


def trial_advanced(met: set, after: dict) -> bool:
    """La reprise a-t-elle AVANCÉ ? Son essai échoue sur une erreur JAMAIS rencontrée dans la série
    (`met`). Comparée à la seule précédente, une série qui oscillait entre deux erreurs « avançait »
    à chaque tour (2026-12-16, clearvoice : un signal à une dimension, puis un tuple, puis de
    nouveau le signal — cinq reprises pour rien)."""
    return trial_error(after) not in met


#: Le verdict d'un essai nomme la fonction appelée qui a levé (`failure_text`).
RAISED_BY = re.compile(r'\(levé par ([A-Za-z_]\w*), ([\w.\-]+\.py):(\d+)\)')


def raised_material(engine: str, error: str, environment: str = '') -> str:
    """Le CODE de la fonction du moteur qui a levé l'erreur de l'essai, quand le verdict la nomme
    (« levé par decode_one_audio_mossformer2_se_48k, decode_batch.py:422 ») et qu'elle vit dans le
    code du moteur (clone ou paquet installé). Le rôle ne recevait que le nom : cinq reprises de
    clearvoice ont oscillé entre deux formes d'entrée sans jamais voir ce que la fonction attend
    (2026-12-16)."""
    found = RAISED_BY.search(error or '')
    if not found:
        return ''
    name, filename, line = found.groups()
    from wama.common.services.backend_proposals import engine_code_roots
    from wama.common.utils.download_calls import key_source
    # Le fichier que le verdict nomme, pas la première définition du nom : un moteur en définit
    # parfois plusieurs (clearvoice : `decode_one_audio_mossformer2_se_48k` dans `decode.py` ET
    # `decode_batch.py`, celle de l'erreur étant la seconde).
    for root in engine_code_roots(engine, environment):
        for path in sorted(Path(root).rglob(filename)):
            where = f'{path.relative_to(root).as_posix()}:{line}'
            code = key_source(root, name, where)
            if code:
                return (f"Le code du moteur qui a levé — {name} ({where}), l'erreur à la ligne "
                        f"{line} du fichier — ce qu'il attend de ce que ton module lui passe :\n"
                        f"```python\n{code if len(code) <= VENDOR_CHARS // 2 else parameter_uses(code)}"
                        f"\n```")
    return ''


def documented_entries_material(root: Path, engine: str, documented: str, model: str = '') -> list:
    """L'entrée DOCUMENTÉE qui télécharge (citée par la doc d'inférence d'un clone, ou par l'usage
    que publie une librairie pip), en entier, puis chaque étape de son code jusqu'au téléchargement
    (`download_calls.download_chain`, la branche du modèle demandé d'abord) : c'est ce que le backend
    reproduit, ses chargeurs appelés sur les chemins installés, sans le téléchargement ni rien qui
    écrive dans le dossier des poids. Vécu le 2026-12-15 (clearvoice, librairie pip) : le rôle ne
    recevait que des NOMS, et trois reprises ont buté l'une après l'autre sur ce que le code de la
    librairie dit en clair — `network_wrapper.__call__` pose `model_name` avant `load_args_se()`,
    `CLS_MossFormer2_SE_48K` charge les poids dans `MossFormer2_SE_48K(args).model`."""
    from wama.common.utils.download_calls import (download_chain, entry_loaders,
                                                  functions_reaching_download, key_source)
    parts, shown = [], set()
    if not documented:
        return parts
    for name, where in functions_reaching_download(root).items():
        if '.' in name or name in shown \
                or not re.search(rf'\b{re.escape(name)}\s*\(', documented):
            continue
        source = key_source(root, name, where)
        if not source:
            continue
        shown.add(name)
        parts.append(f'===== CODE DE L\'ENTRÉE DOCUMENTÉE {name} ({where}) — à reproduire SANS '
                     f'ses téléchargements =====\n{source[:VENDOR_CHARS]}')
        parts.append(entry_loaders_material(root, engine, name, source))
        shown.update(entry_loaders(root, name)['loaders'])   # déjà servis juste au-dessus
        steps, chain = [], download_chain(root, name, model)
        for index, (step, step_where) in enumerate(chain):
            if index == len(chain) - 1 and index:
                # Le dernier pas est celui qui télécharge : son nom suffit, il ne s'appelle pas.
                steps.append((f'{step} ({step_where}) TÉLÉCHARGE : ne pas l\'appeler — les poids '
                              f'sont sous component_paths', ''))
                break
            if index and step not in shown:
                shown.add(step)
                steps.append((f'ce que {name} appelle ensuite pour bâtir le modèle : {step} '
                              f'({step_where}) — à reproduire jusqu\'au téléchargement, exclu',
                              key_source(root, step, step_where)))
            # Ce que ce pas appelle et qui ne télécharge pas : les chargeurs du backend (la
            # configuration du modèle, la construction du réseau, la lecture du point de contrôle).
            for loader, where in entry_loaders(root, step)['loaders'].items():
                if loader not in shown:
                    shown.add(loader)
                    steps.append((f'chargeur appelé par {step} : {loader} ({where})',
                                  key_source(root, loader, where)))
        # Ce que l'usage publié appelle pour TRAITER (l'instance appelée, `Classe.__call__`) :
        # la forme d'entrée et de sortie que la librairie attend (clearvoice : un signal à deux
        # dimensions — la troisième reprise du 2026-12-15 lui passait un signal à une seule).
        call = f'{name}.__call__'
        if call not in shown and key_source(root, call):
            shown.add(call)
            steps.append((f'ce que l\'usage publié appelle pour TRAITER : {call}',
                          key_source(root, call)))
            for helper, where in entry_loaders(root, call)['loaders'].items():
                if helper not in shown:
                    shown.add(helper)
                    steps.append((f'appelé par {call} : {helper} ({where})',
                                  key_source(root, helper, where)))
        # Chaque pas a sa PART du budget, comme les chargeurs de l'entrée : son code entier s'il y
        # tient, sinon sa signature et les lignes qui emploient ses paramètres.
        budget, coded = VENDOR_CHARS, [s for s in steps if s[1]]
        for title, code in steps:
            if code:
                share = max(budget // max(len(coded), 1), 0)
                code = code if len(code) <= share else parameter_uses(code)
                budget -= len(code)
                coded.remove(next(s for s in coded if s[0] == title))
            parts.append(f'----- {title} -----' + (f'\n{code}' if code else ''))
    return parts


def public_api(root: Path, budget: int, only=()) -> str:
    """Ce qu'une librairie EXPOSE à qui doit l'APPELER : signature et docstring de chaque nom
    public — pour une classe, son constructeur et ses méthodes publiques. Lu par AST, sans
    l'importer, par le lecteur commun de la carte des briques en mode détail
    (`dev_docs.module_api(detail=True)`, `dev_docs.package_exports`) : ce rôle n'y ajoute que
    l'ORDRE et le BUDGET.

    D'ABORD ce que le paquet RÉEXPORTE depuis son `__init__` (l'API qu'il annonce), fonctions et
    constantes avant les classes — leurs cartes sont courtes ; le reste suit tant que le budget le
    permet. Servis par ordre de nom de fichier, la ligne de commande et le diagnostic d'un paquet
    passaient avant la classe à appeler, et sa méthode de travail tombait hors budget (mesuré le
    2026-12-03). `only` : ces noms-là seuls."""
    from wama.common.dev_docs import module_api, package_exports

    def card(item: dict) -> str:
        if item.get('kind') == 'constant':
            return item['sig']
        doc = ('\n    ' + item['doc'].replace('\n', '\n    ')) if item['doc'] else ''
        if item.get('kind') != 'class':
            return f"def {item['sig']}{doc}"
        lines = [f"{item['sig']}:{doc}"]
        for member in item.get('members') or []:
            said = ('\n        ' + member['doc'].replace('\n', '\n        ')) if member['doc'] else ''
            lines.append(f"    def {member['sig']}{said}")
        return '\n'.join(lines)

    files = [root] if root.is_file() else sorted(
        (p for p in root.rglob('*.py') if 'tests' not in p.parts),
        key=lambda p: (p.name != '__init__.py', len(p.parts), p.name))
    apis = {path: module_api(path, detail=True) for path in files}

    def shown(path) -> str:
        return path.name if root.is_file() else f'{root.name}/{path.relative_to(root).as_posix()}'

    out, used, served = [], 0, set()

    def emit(text: str) -> bool:
        nonlocal used
        text = text[:max(0, budget - used)]
        if text:
            out.append(text)
            used += len(text) + 2
        return used < budget

    exported = []
    for path in files:
        if path.name != '__init__.py':
            continue
        if apis[path]['doc']:
            emit(f'--- {shown(path)} ---\n"""' + apis[path]['doc'] + '"""')
        for public, module, real in package_exports(path):
            source = path.parent / f'{module}.py'
            item = next((i for i in apis.get(source, {}).get('items', ()) if i['name'] == real), None)
            if item is not None:
                exported.append((item.get('kind') == 'class', len(exported), public, source, item))
    for _is_class, _rank, public, source, item in sorted(exported, key=lambda e: e[:2]):
        served.add((source, item['name']))
        if not emit(f'--- {shown(source)} — réexporté : `{public}` ---\n{card(item)}'):
            return '\n\n'.join(out)
    for path in files:
        if path.name.startswith('_'):
            continue
        rest = [card(item) for item in apis[path]['items'] if (path, item['name']) not in served
                and (not only or item['name'] in only)]
        if rest and not emit(f'--- {shown(path)} ---\n' + '\n'.join(rest)):
            break
    return '\n\n'.join(out)


def model_api(root: Path, snapshot, budget: int) -> str:
    """L'API du MODÈLE dans une librairie qui en porte des centaines (`transformers/models/<model_type>`,
    le type que nomme son `config.json`) : son processeur, puis la classe que son snapshot nomme. '' sans
    ce dossier. Servie entière, transformers épuisait le budget avant : le rôle n'a pas lu que
    `decode(audio_chunk_index=…)` recolle les morceaux d'un long audio (Cohere, 2026-12-29)."""
    try:
        config = json.loads((Path(snapshot) / 'config.json').read_text(encoding='utf-8'))
    except (OSError, ValueError, TypeError):
        return ''
    folder = model_folder(root, str(config.get('model_type') or ''))
    if folder is None:
        return ''
    named = tuple(config.get('architectures') or ())
    parts = [public_api(path, budget // 2) for path in sorted(folder.glob('processing_*.py'))]
    parts += [public_api(path, budget // 2, only=named) for path in sorted(folder.glob('modeling_*.py')) if named]
    api = '\n\n'.join(filter(None, parts))[:budget]
    return '\n\n'.join(filter(None, [unpublished_material(folder, Path(snapshot)), api, returned_material(folder)]))


def model_folder(root: Path, kind: str):
    """Le dossier du modèle dans sa librairie, ou None : celui de son type, sinon celui dont une configuration
    DÉCLARE ce type — une famille en range plusieurs (« parakeet_tdt » vit dans `models/parakeet`, 2026-12-30 :
    le rôle recevait l'API générale de transformers, sans une ligne de son modèle)."""
    name = kind.replace('-', '_')
    if not name:
        return None
    if (root / 'models' / name).is_dir():
        return root / 'models' / name
    typed = re.compile(rf"""model_type\s*(?::\s*\w+\s*)?=\s*['"]{re.escape(kind)}['"]""")
    # Les dossiers qui portent le début du nom d'abord : la famille se trouve sans lire les centaines d'autres.
    folders = sorted((p for p in (root / 'models').glob('*') if p.is_dir()),
                     key=lambda p: (not name.startswith(p.name), -len(p.name), p.name))
    return next((folder for folder in folders for path in sorted(folder.glob('configuration_*.py'))
                 if typed.search(_read(path, sys.maxsize))), None)


#: Ce qu'un dépôt publie d'ordinaire à côté de ses poids, et ce qui manque sans lui.
PROCESSOR_FILES = ('processor_config.json', 'preprocessor_config.json')


def same_model_settings(snapshot: Path) -> str:
    """Les réglages que `snapshot` ne publie pas, lus chez un modèle INSTALLÉ dont le `config.json` est le même à
    l'octet — donc la même architecture : ses valeurs sont les bonnes, rien n'est deviné. Parakeet Ultra porte
    celui de Parakeet v3, dont `generation_config.json` écarte cinq jetons sans lesquels `generate` lève."""
    from wama.common.utils.model_locations import installed_snapshots
    names = [name for name in (*PROCESSOR_FILES, 'generation_config.json', 'tokenizer_config.json')
             if not (snapshot / name).is_file()]
    config = _read(snapshot / 'config.json', sys.maxsize)
    if not config or not names:
        return ''
    for repo, folder in installed_snapshots().items():
        for other in sorted(folder.glob('snapshots/*')):
            if other == snapshot or _read(other / 'config.json', sys.maxsize) != config:
                continue
            found = [f'# {name}\n{_read(other / name, 2000)}' for name in names if (other / name).is_file()]
            if found:
                return (f'« {repo} », installé ici, a EXACTEMENT le même config.json et publie ces réglages. Écrire leurs '
                        "VALEURS dans ton module (jamais le chemin de son dossier : il peut être désinstallé), pour "
                        "construire l'extracteur et le processeur, et les passer à `generate` (jeton de départ, "
                        'jetons à écarter) :\n' + '\n\n'.join(found))
    return ''


def _import_path(path: Path) -> str:
    """Le nom d'import d'un fichier de librairie : du paquet le plus haut (le dernier dossier à `__init__.py`)."""
    parts, folder = [path.stem], path.parent
    while (folder / '__init__.py').is_file():
        parts.insert(0, folder.name)
        folder = folder.parent
    return '.'.join(parts)


def unpublished_material(folder: Path, snapshot: Path) -> str:
    """Ce que le dépôt NE PUBLIE PAS et que le module doit donc construire : le traitement de l'entrée et les
    réglages de génération. Parakeet Ultra (2026-12-30) ne porte que sa configuration, ses poids et son
    vocabulaire : `AutoProcessor.from_pretrained` y échoue, deux passages du rôle ont rendu cette même erreur."""
    import ast
    said = []
    if not any((snapshot / name).is_file() for name in PROCESSOR_FILES):
        built = []
        for pattern in ('feature_extraction_*.py', 'image_processing_*.py', 'processing_*.py'):
            for path in sorted(folder.glob(pattern)):
                text = _read(path, sys.maxsize)
                built += [f'# from {_import_path(path)} import {cls.name}\n{ast.get_source_segment(text, node)}'
                          for cls in ast.parse(text).body if isinstance(cls, ast.ClassDef)
                          for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == '__init__']
        if built:
            said.append(
                f"Ni {' ni '.join(PROCESSOR_FILES)} : `AutoProcessor`, `AutoFeatureExtractor` et le `from_pretrained` "
                'du processeur ÉCHOUENT sur ce dossier. CONSTRUIRE : le vocabulaire par `AutoTokenizer.from_pretrained'
                "(<dossier>)`, l'extracteur par sa classe avec les valeurs que `config.json` porte (nombre de bandes "
                'mel : `num_mel_bins`) et ses défauts pour le reste, puis le processeur avec les deux. Ces classes '
                "EXISTENT dans la librairie : les IMPORTER par la ligne dite, ne jamais les réécrire ni recalculer leur "
                "travail (spectrogramme, filtres). Leur `__init__` n'est montré que pour ses arguments :\n"
                + '\n\n'.join(built))
    if not (snapshot / 'generation_config.json').is_file():
        said.append("Pas de generation_config.json : aucun jeton de départ n'est déclaré. Si `generate` demande "
                    '`decoder_start_token_id`, le lui passer : un transducteur (TDT, RNN-T) part du jeton BLANC, '
                    '`model.config.blank_token_id`.')
    if said and (known := same_model_settings(snapshot)):
        said.append(known)
    return ('===== CE QUE LE DÉPÔT DU MODÈLE NE PUBLIE PAS =====\n' + '\n\n'.join(said)) if said else ''


#: Budget de ce que la génération REND et de ce que le décodage en fait (`returned_material`).
RETURNED_CHARS = 6000


def returned_material(folder: Path) -> str:
    """Ce que `generate` REND — les classes de sortie, suivies d'un modèle à celui dont il hérite — et le code
    du `decode` de son processeur. L'API disait « timestamps (if `durations` are provided) » sans dire que la
    sortie porte `durations`, ni que `decode` rend alors un couple : le rôle rendait un texte sans temps, puis
    aucun texte (Nemotron 3.5 ASR, 2026-12-30)."""
    import ast
    parts, queue, seen = [], sorted(folder.glob('generation_*.py')), set()
    while queue:
        path = queue.pop(0)
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        text = path.read_text(encoding='utf-8', errors='replace')
        for node in ast.parse(text).body:
            # `..parakeet.generation_parakeet` ou `...models.parakeet.generation_parakeet` : les deux se lisent.
            where = (node.module or '').split('.')[-2:] if isinstance(node, ast.ImportFrom) and node.level else []
            if len(where) == 2 and where[1].startswith('generation_'):
                queue.append(folder.parent / where[0] / f'{where[1]}.py')
            elif (isinstance(node, ast.ClassDef) and node.name.endswith('Output')
                    and any(isinstance(n, ast.AnnAssign) for n in node.body)):
                parts.append(f'# {path.name} — ce que `generate` rend\n{ast.get_source_segment(text, node)}')
    for path in sorted(folder.glob('processing_*.py')):
        text = path.read_text(encoding='utf-8', errors='replace')
        parts += [f'# {path.name}\n{ast.get_source_segment(text, node)}'
                  for cls in ast.parse(text).body if isinstance(cls, ast.ClassDef)
                  for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == 'decode']
    return '\n\n'.join(parts)[:RETURNED_CHARS]


def pip_engine_material(engine: str, model: str = '', environment: str = '', snapshot=None) -> str:
    """La recette d'un moteur installé PAR PIP (route library, canal pip) — le pendant de
    `vendor_material` : ce que WAMA MESURE de la librairie du moteur, pour que le rôle n'ait rien
    à deviner (2026-12-02, Voice Isolator : le backend validé déclarait le nom de la DISTRIBUTION
    dans `REQUIRED_PACKAGES`, annonçait un moteur « vendorisé », et supposait l'API de la
    librairie — il n'avait reçu que le snapshot des poids).

    Dit : le nom sous lequel la distribution S'IMPORTE (`library_index.distribution_modules`, lu
    sur le paquet installé), l'usage que sa fiche publie, le code de tête de son paquet, et les
    fonctions qui téléchargent (`download_calls`, la lecture du contrôle de la route). Vide quand
    le moteur n'a pas de librairie pip au registre (vendorisé : `vendor_material`).

    `environment` : celui où le modèle TOURNERA ('' : ici) — c'est SA version qui se lit. Cohere
    (2026-12-29) vit dans le transformers 5 d'un environnement à part ; le rôle recevait l'API du 4.57,
    qui n'a pas sa classe, et l'épinglait."""
    import importlib.metadata as im

    from wama.common.models import Library
    from wama.common.services.library_index import distribution_modules, environment_distribution
    lib = Library.objects.filter(key=engine).first()
    spec = (getattr(lib, 'pip_spec', '') or '').strip()
    if lib is None or getattr(lib, 'vendor', None) or not spec:
        return ''
    dist = spec.partition('==')[0].split('[', 1)[0].strip()
    modules = sorted(distribution_modules(dist, environment))
    elsewhere = environment_distribution(dist, environment) if environment else None
    if elsewhere is not None:
        spec = f'{dist}=={elsewhere.version}'
    head = (f"===== LIBRAIRIE DU MOTEUR « {engine} » — À RESPECTER =====\n"
            f"Installée par pip (route library) : `{spec}`. Ce n'est PAS un moteur vendorisé : ni "
            "`VENDORED`, ni `import_vendored`, ni `BACKEND_VENDOR_DIR`.\n"
            + (f"Le modèle tourne dans l'environnement « {environment} » : c'est SA version, lue ici.\n"
               if elsewhere is not None else ''))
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
        found = elsewhere or im.distribution(dist)
        usage = (found.metadata.get_payload() or found.metadata.get('Description') or '').strip()
    except Exception:
        found, usage = None, ''
    if usage:
        parts.append(f'===== USAGE PUBLIÉ PAR LA LIBRAIRIE (sa fiche) =====\n{usage[:VENDOR_CHARS // 2]}')
    from wama.common.services.backend_proposals import pip_engine_roots
    for module, root in pip_engine_roots(engine, environment).items():
        # L'API PUBLIQUE, pas le début des fichiers (2026-12-03) : servi par tranches de fichier,
        # le rôle n'avait pas reçu le constructeur de la classe qu'il devait appeler (ligne 226
        # d'un fichier coupé à 2 600 caractères) — il a passé un DOSSIER là où elle veut le
        # fichier du point de contrôle.
        card = model_api(root, snapshot, VENDOR_CHARS) or public_api(root, VENDOR_CHARS)
        if card:
            parts.append(f'===== API PUBLIQUE DE LA LIBRAIRIE `{module}` (signatures et '
                         f'docstrings, lues par AST) =====\n{card}')
    return '\n\n'.join(parts)


def self_download_material(engine: str, model: str = '') -> str:
    """Quand l'ESSAI a mesuré que la librairie PIP du moteur dépose elle-même des fichiers
    (`backend_proposals.WROTE_IN_FOLDER`) : ses fonctions qui téléchargent ou y mènent, et le code
    de l'entrée que son usage publié appelle, jusqu'au téléchargement — ce que le backend reproduit
    sur les chemins installés (2026-12-15, clearvoice : `CLS_MossFormer2_SE_48K` téléchargeait par
    `load_model`).

    Servi à la reprise qui suit cette mesure, jamais d'emblée (revérification du 2026-12-16) : lu
    par les NOMS, le code d'une grande librairie mène au Hub par `from_pretrained`, `load` ou
    `resize` — pour transformers 7 784 noms « à ne pas appeler », dont le chargeur d'un chemin
    installé lui-même."""
    import importlib.metadata as im

    from wama.common.models import Library
    from wama.common.services.backend_proposals import pip_engine_roots
    from wama.common.utils.download_calls import functions_reaching_download
    lib = Library.objects.filter(key=engine).first()
    dist = ((getattr(lib, 'pip_spec', '') or '').partition('==')[0].split('[', 1)[0].strip())
    try:
        found = im.distribution(dist) if dist else None
        usage = ((found.metadata.get_payload() or found.metadata.get('Description') or '').strip()
                 if found else '')
    except Exception:
        usage = ''
    parts = []
    for root in pip_engine_roots(engine).values():
        reaching = functions_reaching_download(root)
        if reaching:
            parts.append(
                "===== FONCTIONS (ET CLASSES, PAR LEUR CONSTRUCTEUR) DE LA LIBRAIRIE QUI "
                "TÉLÉCHARGENT, OU QUI Y MÈNENT — l'essai a mesuré qu'elle dépose elle-même ; "
                "appeler leurs chargeurs sur les chemins de component_paths =====\n"
                + '\n'.join(f'{name}  ({where})' for name, where in reaching.items()))
        # L'entrée que l'usage publié appelle, et son chemin jusqu'au téléchargement : la façon
        # dont la librairie bâtit CE modèle, l'exemple le plus proche de ce que le backend écrit.
        parts += documented_entries_material(root, engine, usage, model)
    return '\n\n'.join(parts)


def entry_loaders_material(root: Path, engine: str, entry: str, entry_source: str) -> str:
    """Les CHARGEURS à appeler à la place d'une entrée qui télécharge — la phrase même du refus
    de `check_source` (`backend_proposals.replacing_loaders`), puis leur code, dans l'ordre où
    l'entrée les appelle : leurs signatures et ce qu'ils attendent des chemins (2026-11-10 —
    deux modèles, à qui l'on disait seulement de ne pas appeler `initialize_service`, l'ont
    rappelé)."""
    from wama.common.services.backend_proposals import replacing_loaders
    from wama.common.utils.download_calls import entry_loaders, key_source
    loaders = entry_loaders(root, entry)['loaders']
    parts = [f'===== À LA PLACE DE {entry} =====\n{replacing_loaders(engine, entry, root)}']
    # Chaque chargeur a sa PART du budget : son code entier s'il y tient, sinon ce que le rôle doit
    # en savoir — sa signature et les lignes qui emploient ses paramètres. Le budget épuisé dans
    # l'ordre d'appel laissait les derniers DEHORS : au profil compact, `_load_vae_model` (qui
    # joint lui-même `vae` au dossier reçu) n'était pas servi, et le module passait `…/vae`
    # (2026-11-10, `…/vae/vae` à l'essai).
    budget = VENDOR_CHARS
    order = sorted(loaders, key=lambda n: (entry_source.find(n) % (len(entry_source) + 1), n))
    for index, name in enumerate(order):
        source = key_source(root, name, loaders[name])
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
    if isinstance(node, ast.ClassDef):      # une classe, servie par son constructeur
        node = next((s for s in node.body
                     if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))), None)
        if node is None:
            return source[:600]
    params ={a.arg for a in [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]}
    # Une méthode sans paramètre travaille sur son instance : ce sont ses lignes en `self.` qui
    # disent ce qu'elle attend d'être posé avant elle (`load_args_se` lit `self.model_name`).
    params = (params - {'self', 'cls'}) or (params & {'self', 'cls'})
    lines = source.splitlines()
    # La docstring fait partie de la tête : c'est elle qui dit ce qu'un paramètre doit désigner
    # (`checkpoint_dir: Root checkpoint directory … = <checkpoint_dir>/vae`, ACE-Step).
    first = node.body[0] if node.body else None
    documented = (isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant)
                  and isinstance(first.value.value, str))
    end = (first.end_lineno if documented else first.lineno - 1) if first else 1
    head = lines[:end]
    # Et les VARIABLES LOCALES qu'emploient ces lignes, avec tout ce qui les construit : sans elles,
    # `load_args_se` se résumait à `parser.parse_args(…)` sans `parser = yamlargparse.ArgumentParser`
    # ni ses `add_argument` — le rôle a pris l'argparse standard (clearvoice, 2026-12-16).
    body = lines[len(head):]

    def uses(line, names):
        return any(re.search(rf'\b{re.escape(n)}\b', line) for n in names)

    kept = [line for line in body if uses(line, params)]
    local = {m.group(1) for line in body if (m := re.match(r'\s*([A-Za-z_]\w*)\s*=[^=]', line))}
    params = params | {n for n in local - params if uses('\n'.join(kept), {n})}
    used = [line for line in body if uses(line, params)]
    return '\n'.join(head + ['    # … lignes qui emploient ses paramètres :'] + used)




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


def card_excerpt(text: str, limit: int, engine: str = '') -> str:
    """La fiche d'un modèle ramenée à `limit` caractères, l'USAGE d'abord : les sections dont le code
    importe `engine` (à défaut, celles qui montrent du Python), puis le début de la fiche.

    Coupée par le bas, elle perdait son exemple (2026-12-30, Nemotron 3.5 ASR : usage au 17 020ᵉ caractère
    pour 16 000 gardés ; Parakeet, Canary 1B v2 et LocateAnything de même) — le rôle devinait l'appel, une
    erreur par reprise."""
    if len(text) <= limit:
        return text
    from wama.common.doc_sections import sections
    found = sections(text)[0]
    imports = re.compile(rf"(?m)^\s*(?:from|import)\s+{re.escape(engine.replace('-', '_'))}\b") if engine else None
    usage = ([s for s in found if imports and imports.search(s.body)]
             or [s for s in found if re.search(r'(?m)^\s*```py', s.body)])
    shown = '\n\n'.join(f"{'#' * s.level} {s.title}\n{s.body}" for s in usage)[:limit * 3 // 4]
    head = text[:limit - len(shown)]
    return (f'{shown}\n\n# … [le DÉBUT de la fiche]\n{head}' if shown else head) + '\n# … [tronqué]\n'


def model_material(row, engine: str = '') -> str:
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
            text = (card_excerpt(_read(found, sys.maxsize), MODEL_CHARS, engine)
                    if name == 'README.md' else _read(found, MODEL_CHARS))
            parts.append(f'===== {found.relative_to(root)} =====\n{text}')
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

    material = model_material(row, engine)
    vendored = vendor_material(engine, row.hf_repo)
    if vendored:
        print(f'[backend] moteur VENDORISÉ : {len(vendored)} caractères de code/README du clone')
    from wama.common.utils.model_components import snapshot_dir
    environment = bp.trial_environment('', module, args.catalog, contract)
    piped = pip_engine_material(engine, model_id, environment, snapshot_dir(row) if not vendored else None)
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
        f"===== CONTRAT : {contract[0]}.py =====\n{contract_excerpt(contract)}",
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
    def ask(request):
        """La réponse du modèle. Une réponse VIDE se redemande une fois : elle ne dit rien du module, et elle mettait
        fin au rôle, ou à ses cinq reprises (Parakeet Ultra, 2026-12-31)."""
        for last in (False, True):
            try:
                return call_llm(args.provider, model, PROMPT, request, num_ctx=LONG_WRITE_NUM_CTX,
                                keep_alive=keep_alive, timeout=1800)
            except RuntimeError as e:
                if last or EMPTY_RESPONSE_ERROR not in str(e):
                    raise
                print(f'[backend] {e} — redemandé une fois')

    code = extract_code(ask(user_msg))

    def reprise(code, heading, defects):
        """La réponse du modèle à son module rendu avec un VERDICT mécanique, mot pour mot ; None
        s'il ne répond pas."""
        request = (f"{user_msg}\n\nTON MODULE :\n```python\n{code}```\n\n{heading}\n"
                   + '\n'.join(f'- {e}' for e in defects)
                   + "\n\nCorrige ce qui est refusé, garde le reste, et rends le module complet "
                     "(un seul bloc ```python).")
        try:
            return extract_code(ask(request))
        except (RuntimeError, ValueError) as e:
            print(f'[backend] reprise sans réponse ({e}) : la première est gardée')
            return None

    def check(code):
        return bp.check_source(code, engine=engine, model_id=model_id, contract=contract)

    def run_smoke(code):
        for turn in range(HOST_REPLAYS + 1):
            result = bp.smoke(code, module=module, model_key=args.catalog, contract=contract,
                              out_dir=REPO_ROOT / 'wama-dev-ai' / 'outputs')
            if not result.get('host_memory') or turn == HOST_REPLAYS:
                return result
            print(f"[backend] {result['reason']} — essai rejoué dans {HOST_WAIT_SECONDS} s")
            time.sleep(HOST_WAIT_SECONDS)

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
        attempt, attempt_smoke, met = code, smoke, {trial_error(smoke)}
        for turn in range(TRIAL_REPRISES):
            if not attempt_smoke.get('ran') or attempt_smoke.get('ok'):
                break
            print(f"[backend] l'essai échoue : {attempt_smoke.get('error')} — "
                  f"reprise {turn + 1}/{TRIAL_REPRISES}")
            raised = raised_material(engine, attempt_smoke.get('error') or '', environment)
            if bp.WROTE_IN_FOLDER in (attempt_smoke.get('error') or ''):
                raised = '\n\n'.join(filter(None, [raised, self_download_material(engine, model_id)]))
            second = reprise(attempt, "L'ESSAI RÉEL de WAMA (chargement, puis une exécution sur "
                                      "CPU) ÉCHOUE :",
                             [attempt_smoke.get('error') or '?'] + ([raised] if raised else []))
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
            if not trial_advanced(met, second_smoke):
                print("[backend] la reprise retombe sur une erreur déjà rencontrée : fin des "
                      "reprises")
                break
            met.add(trial_error(second_smoke))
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
