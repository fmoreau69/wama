"""
BACKENDS PROPOSÉS par le rôle `backend` (marche B2) — contrôles, résolution simulée, smoke,
puis le geste « Valider » qui ÉCRIT le module dans `wama/common/backends/`.

POURQUOI UN MODULE COMMUN. Les contrôles servent deux fois : au RÔLE, qui juge sa propre sortie
avant de la rendre, et au GESTE, qui les REFAIT au moment d'écrire — un fichier d'`outputs/`
peut avoir été modifié entre-temps, et un contrôle qui ne vit que dans le rôle ne protège pas
l'écriture. *Une garde qui vit dans une vue ne protège que cette vue* (leçon du 19/09).

LA RÈGLE LEVÉE (décision de Fabien, 2026-09-29) : « l'agent n'écrit jamais dans `wama/` »
(surface dev, 15/09) est levée POUR CE GESTE-CI, et pour lui seul : un backend validé par un
humain s'écrit dans `wama/common/backends/`. C'est l'essai d'autonomie sur l'intégration de
modèles — hors des apps média. Garde-fous qui restent :
  • un humain décide (le bouton), un compte admin/dev ;
  • les contrôles sont REFAITS à l'écriture ;
  • on n'écrase JAMAIS un module existant ;
  • rien n'est commité : le dépôt reste l'affaire d'un humain.

CE QUE LES CONTRÔLES DISENT, ET CE QU'ILS NE DISENT PAS. Ils attestent la FORME (contrat, moteur,
déclaration, interdits) et la RÉSOLUTION (l'inventaire choisira bien ce backend). Le smoke, un par
contrat (`SMOKES`), atteste qu'une exécution CPU aboutit : génération d'images, ou transcription
d'un extrait de parole réelle (depuis le 2026-10-02) avec un garde-fou contre l'absurde. AUCUN ne
juge la QUALITÉ : c'est à l'humain de regarder, et à la campagne d'évaluation de mesurer.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import logging
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings

logger = logging.getLogger(__name__)

#: Contrat à implémenter selon la TÂCHE du modèle : la table vit dans `backend_inventory`
#: (`TASK_CONTRACTS`), là où elle filtre aussi la résolution — une seule table, deux usages.
#: Le reste se DÉRIVE du contrat (méthodes abstraites, lues par AST).
DEFAULT_CONTRACT = ('base', 'BaseModelBackend')

#: Mutation du cache HF dans l'environnement — interdite (AGENTS.md, 2026-09-03).
HF_ENV_MUTATION = re.compile(
    r"os\.(environ\s*\[\s*['\"]|environ\.setdefault\(\s*['\"]|putenv\(\s*['\"])"
    r"(HF_HUB_CACHE|HUGGINGFACE_HUB_CACHE|HF_HOME)")
#: Téléchargement au chargement — interdit : les poids sont INSTALLÉS (`component_paths`).
NETWORK_FETCH = re.compile(r'\b(snapshot_download|hf_hub_download)\s*\(')
#: Nom de module autorisé pour un backend écrit dans le paquet.
MODULE_NAME = re.compile(r'^[a-z][a-z0-9_]{2,60}_backend$')


def backends_dir() -> Path:
    return Path(settings.BASE_DIR) / 'wama' / 'common' / 'backends'


def outputs_dir() -> Path:
    return Path(settings.BASE_DIR) / 'wama-dev-ai' / 'outputs'


def contract_for_task(task: str) -> tuple:
    """(module, classe) du contrat qu'un backend écrit pour `task` doit implémenter."""
    from .backend_inventory import TASK_CONTRACTS
    spec = TASK_CONTRACTS.get(task or '')
    return spec[:2] if spec else DEFAULT_CONTRACT


def required_methods(contract: tuple) -> set:
    """Méthodes abstraites que le contrat laisse à implémenter — lues par AST, jamais importées
    (même lecture que l'inventaire, `backend_inventory._file_classes`)."""
    from .backend_inventory import _contract_abstract_methods, _file_classes
    module, cls = contract
    classes, _ = _file_classes(backends_dir() / f'{module}.py')
    info = classes.get(cls)
    base_abstract = set(_contract_abstract_methods())
    if info is None:                                   # le contrat commun lui-même
        return base_abstract
    return (set(info['propres_abstraites']) | base_abstract) - set(info['definies'])


def contract_must_read(contract: tuple, declaration: str = 'MUST_READ') -> dict:
    """`{méthode: (paramètres…)}` que le CONTRAT déclare impossibles à ignorer (`MUST_READ`, lu par
    AST dans son module, jamais importé — même lecture que `required_methods`). `declaration` :
    `READ_WHEN_DECLARED`, `{méthode: {capacité: paramètre}}`, dus par qui déclare la capacité."""
    module, cls = contract
    try:
        tree = ast.parse((backends_dir() / f'{module}.py').read_text(encoding='utf-8'))
    except (OSError, SyntaxError):
        return {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == cls:
            for s in node.body:
                if isinstance(s, ast.Assign) and any(getattr(t, 'id', '') == declaration
                                                     for t in s.targets):
                    value = _literal(s.value)
                    return value if isinstance(value, dict) else {}
    return {}


def _working_statements(body: list) -> list:
    """`body` sans ce qui n'agit pas : une ligne de journal, une condition qui ne fait que journaliser, une
    variable que plus rien ne lit ensuite. Un réglage seulement journalisé n'est pas honoré (Parakeet Ultra,
    2026-12-30 : `if vad_filter: logger.info(…)`, et le Transcriber offrait un filtre de voix sans effet)."""
    def idle(node):
        if isinstance(node, ast.Pass):
            return True
        if isinstance(node, ast.If):
            return all(map(idle, node.body + node.orelse))
        call = node.value if isinstance(node, ast.Expr) else None
        return (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                and getattr(call.func.value, 'id', '') in ('logger', 'logging'))

    class Trim(ast.NodeTransformer):
        def visit(self, node):
            return None if idle(node) else super().generic_visit(node)

    import copy
    tree = Trim().visit(ast.Module(body=copy.deepcopy(body), type_ignores=[]))
    loaded = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}

    class Forget(ast.NodeTransformer):
        def visit_Assign(self, node):
            names = [getattr(target, 'id', None) for target in node.targets]
            return node if None in names or loaded.intersection(names) else None

    return Forget().visit(tree).body


def declared_unread(cls, attrs: dict, supported, contract: tuple) -> dict:
    """`{capacité: paramètre}` que la classe DÉCLARE (attribut, ou `capabilities` d'un modèle servi) sans
    jamais lire le réglage qui la porte (`READ_WHEN_DECLARED` du contrat), par son nom ou dans `kwargs`."""
    entries = [e for e in (supported or {}).values() if isinstance(e, dict)]
    flags = {flag for told in [attrs, *(e.get('capabilities') or {} for e in entries)]
             for flag, value in told.items() if value is True}
    unread = {}
    for method, settings_of in contract_must_read(contract, 'READ_WHEN_DECLARED').items():
        node = next((s for s in cls.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and s.name == method), None)
        read = {getattr(n, 'id', getattr(n, 'value', None))
                for statement in _working_statements(node.body if node else [])
                for n in ast.walk(statement)
                if isinstance(n, ast.Name) or (isinstance(n, ast.Constant) and isinstance(n.value, str))}
        unread.update({flag: name for flag, name in settings_of.items()
                       if node is not None and flag in flags and name not in read})
    return unread


def model_id_of(model_key: str) -> str:
    """Identifiant que `SUPPORTED_MODELS` doit déclarer — la règle de `backend_for_model`,
    désormais commune (`model_keys.backend_model_id`, 2026-10-07)."""
    from wama.common.utils.model_keys import backend_model_id
    return backend_model_id(model_key)


def _literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


def _is_vendored_engine(engine: str) -> bool:
    """Le moteur est-il celui d'une librairie VENDORISÉE du registre (route library, voie vendor) ?"""
    try:
        from wama.common.models import Library
        return any((lib.vendor or {}).get('engine') == engine
                   for lib in Library.objects.exclude(vendor={}))
    except Exception:
        return False


def pip_engine_roots(engine: str, environment: str = '') -> dict:
    """`{module d'import: dossier installé}` de la librairie PIP du moteur (route library, canal
    pip) ; vide pour un moteur vendorisé ou sans librairie au registre. Ce que la matière du rôle
    lui montre (`run_backend.pip_engine_material`) et ce que `check_source` y cherche : le même code.
    `environment` : celui où le modèle tourne, quand ce n'est pas celui de ce processus."""
    try:
        import importlib.metadata as im

        from wama.common.models import Library
        from wama.common.services.library_index import distribution_modules, environment_distribution
        lib = Library.objects.filter(key=engine).first()
        spec = (getattr(lib, 'pip_spec', '') or '').strip()
        if lib is None or getattr(lib, 'vendor', None) or not spec:
            return {}
        dist = spec.partition('==')[0].split('[', 1)[0].strip()
        found = environment_distribution(dist, environment) if environment else im.distribution(dist)
        roots = {module: Path(found.locate_file(module))
                 for module in sorted(distribution_modules(dist, environment))}
    except Exception:  # noqa: BLE001 — registre ou distribution illisibles : rien à lire
        return {}
    return {module: root for module, root in roots.items() if root.is_dir()}


def engine_code_roots(engine: str, environment: str = '') -> list:
    """Les dossiers du CODE du moteur : son clone s'il est vendorisé, sinon les paquets installés
    de sa librairie pip — où se lit la fonction qui a levé l'erreur d'un essai
    (`run_backend.raised_material`). Ce qui y télécharge ne se lit qu'au clone (`check_source`)."""
    if _is_vendored_engine(engine):
        from wama.model_manager.services.vendor_installer import vendor_dir
        return [Path(vendor_dir(engine))]
    return list(pip_engine_roots(engine, environment).values())


def _vendored_code_caps_process_vram(engine: str) -> bool:
    """Le code vendorisé pose-t-il un plafond de VRAM à l'échelle du PROCESSUS ? (YuE2 : ~92 %,
    réglage qui survit au déchargement — mesuré au constructeur de `YuE2Pipeline`, 2026-10-01)."""
    from django.conf import settings
    root = Path(settings.BACKEND_VENDOR_DIR) / engine
    for path in root.rglob('*.py'):
        if 'tests' in path.parts:
            continue
        try:
            if 'set_per_process_memory_fraction' in path.read_text(encoding='utf-8', errors='ignore'):
                return True
        except OSError:
            continue
    return False


def _vendored_top_packages(engine: str) -> set:
    """Paquets de premier niveau du clone (racine ou `src/`) — des noms d'import ABSENTS du venv."""
    from django.conf import settings

    from wama.common.utils.download_calls import code_packages
    return code_packages(Path(settings.BACKEND_VENDOR_DIR) / engine, modules=False)


def _vendored_import_errors(tree, engine: str) -> list:
    """Chaque `import_vendored('<module>', subdir=…)` désigne-t-il un module IMPORTABLE du clone ?

    Mesuré le 2026-10-01 (YuE2) : le rôle avait écrit `import_vendored('pipeline',
    subdir='src/yue2')` — le fichier existe, mais c'est un module d'un PAQUET (`yue2/__init__.py`,
    imports relatifs) : importé seul, il échoue au premier `from .storage import …`. La règle :
    un module situé dans un paquet s'importe par son nom COMPLET depuis la racine du paquet."""
    from django.conf import settings
    root = Path(settings.BACKEND_VENDOR_DIR) / engine
    errors = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.Call) and getattr(node.func, 'attr', '') == 'import_vendored'
                and node.args and isinstance(node.args[0], ast.Constant)):
            continue
        module = str(node.args[0].value)
        subdir = next((str(k.value.value) for k in node.keywords
                       if k.arg == 'subdir' and isinstance(k.value, ast.Constant)), '')
        base = root / subdir if subdir else root
        target = base.joinpath(*module.split('.'))
        if not (target.with_suffix('.py').is_file() or (target / '__init__.py').is_file()):
            errors.append(f"import_vendored({module!r}, subdir={subdir!r}) : aucun module à "
                          f"{target.relative_to(root)} dans le clone")
        elif (base / '__init__.py').is_file():
            errors.append(f"import_vendored({module!r}, subdir={subdir!r}) : « {subdir} » est un "
                          f"PAQUET — importer par le nom complet depuis sa racine "
                          f"(ex. subdir={str(Path(subdir).parent)!r}, "
                          f"module='{Path(subdir).name}.{module}')")
    return errors


#: Ce qu'une entrée `SUPPORTED_MODELS` d'un modèle INSTALLÉ porte toujours sans justification : le
#: nom de sa ligne de catalogue (le champ de `pyannote_diarizer`). Toute AUTRE valeur doit être LUE
#: par le module — un paramètre d'exécution (`multitask` de NeMo, `platform_ref` de pyannote) se garde ;
#: une valeur que personne ne lit est une seconde vérité. Vécu le 2026-10-06 : la consigne du rôle
#: exigeait `{'name', 'description', 'vram'}`, recopiés dans cinq backends (Supra2-IMG, FrWhisper,
#: SheetSage2, Kyutai, YuE2) et lus par PERSONNE — l'inventaire ne lit que les clés, les faits sont
#: au registre. Première version (le même jour) : `model_key` SEUL — trop stricte, elle aurait
#: refusé un vrai paramètre d'exécution ; la règle est « lue », pas « absente ».
SUPPORTED_ENTRY_KEYS = frozenset({'model_key'})


def _unread_keys(entry: dict, code: str) -> list:
    """Clés de l'entrée que le module ne LIT nulle part hors de la table elle-même — `code` est le
    source du module, la table `SUPPORTED_MODELS` comprise (on l'en retire avant de chercher)."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return []
    rest = code
    for n in tree.body:
        if (isinstance(n, ast.Assign) and len(n.targets) == 1
                and getattr(n.targets[0], 'id', '') == 'SUPPORTED_MODELS'):
            rest = code.replace(ast.get_source_segment(code, n) or '', '', 1)
    return sorted(k for k in entry if k not in SUPPORTED_ENTRY_KEYS
                  and f"'{k}'" not in rest and f'"{k}"' not in rest)


def supported_entry_errors(model_id: str, entry, code: str = None) -> list:
    """Erreurs de l'entrée `SUPPORTED_MODELS[model_id]` d'un modèle installé : `model_key` (s'il
    est là) désigne CE modèle, et toute autre valeur est lue par le module (`code`)."""
    if not isinstance(entry, dict):
        return [f"SUPPORTED_MODELS[{model_id!r}] n'est pas un dict"]
    errors = []
    unread = _unread_keys(entry, code) if code is not None else []
    if unread:
        errors.append(f"SUPPORTED_MODELS[{model_id!r}] porte {unread}, que le module ne LIT pas : "
                      f"une seconde vérité (nom, description, VRAM sont au CATALOGUE) — ne garder "
                      f"que `model_key` et les paramètres d'exécution que le code emploie")
    key = entry.get('model_key')
    if key is not None and model_id_of(str(key)) != model_id:
        errors.append(f"SUPPORTED_MODELS[{model_id!r}]['model_key'] = {key!r} désigne un AUTRE "
                      f"modèle")
    return errors


def replacing_loaders(engine: str, entry: str, root=None) -> str:
    """Ce qu'un backend appelle À LA PLACE de `entry`, une fonction (ou une classe, par son
    constructeur) du code du moteur qui télécharge — dit en clair, pour le refus de `check_source`
    et la matière du rôle : ses chargeurs qui ne téléchargent ni n'écrivent, et les étapes qu'il
    laisse (`download_calls.entry_loaders`). `root` : le dossier de code où vit `entry` (le clone
    d'un moteur vendorisé par défaut). Vécu le 2026-11-09 : deux modèles, refusés sur « appeler les
    chargeurs qu'elles appellent », ont rappelé `initialize_service` faute de les connaître."""
    from wama.common.utils.download_calls import entry_loaders
    if root is None:
        from wama.model_manager.services.vendor_installer import vendor_dir
        root = vendor_dir(engine)
    parts = entry_loaders(root, entry)
    if not parts['loaders']:
        return (f"{entry} : reproduire ses étapes sans télécharger, sur les chemins installés "
                "(component_paths)")
    owners, classes = parts['owners'], set(parts.get('classes') or ())
    skipped = [f'{n} (télécharge)' for n in parts['downloads']] + \
              [f'{n} (écrit un fichier)' for n in parts['writes']]

    def named(name, where):
        if name in classes:
            return f'{name} (classe, {where})'
        return (f'{name} (méthode de {owners[name]}, {where})' if name in owners
                else f'{name} (fonction de module, {where})')
    # L'objet qui porte l'entrée (2026-11-10, ACE-Step : des méthodes de mixins appelées comme des
    # fonctions de leur module, `AttributeError` à l'essai).
    host = ''
    if entry in owners:
        heirs = ', '.join(f'{c} ({w})' for c, w in parts['heirs'].items())
        host = (f" ; {entry} est une méthode de {owners[entry]}"
                + (f", dont hérite {heirs}" if heirs else '')
                + " : ses chargeurs-méthodes s'appellent sur la MÊME instance "
                  "(`instance.<chargeur>(…)`), jamais sur le module qui les définit")
    return (f"à la place de {entry}, appeler sur les chemins installés (component_paths) ses "
            f"chargeurs qui ne téléchargent ni n'écrivent : "
            + ', '.join(named(n, where) for n, where in parts['loaders'].items())
            + (f" — sans {', '.join(skipped)}" if skipped else '') + host)


def import_name(name) -> bool:
    """`name` peut-il être un nom d'IMPORT (`paquet` ou `paquet.sous_module`) ? Un nom de
    distribution pip à tiret (`kokoro-onnx`) ou à version (`x==1.0`) ne l'est pas."""
    return bool(name) and isinstance(name, str) and all(
        part.isidentifier() for part in name.split('.'))


def check_source(code: str, *, engine: str, model_id: str, contract: tuple) -> dict:
    """Contrôles de FORME d'un module de backend proposé. `ok` = aucune erreur."""
    errors, warnings = [], []
    try:
        tree = ast.parse(code)
        compile(code, '<backend proposé>', 'exec')
    except SyntaxError as e:
        return {'ok': False, 'errors': [f'syntaxe : {e}'], 'warnings': [], 'class_name': None}

    supported = None
    for n in tree.body:
        if (isinstance(n, ast.Assign) and len(n.targets) == 1
                and getattr(n.targets[0], 'id', '') == 'SUPPORTED_MODELS'):
            supported = _literal(n.value)
    if not isinstance(supported, dict):
        errors.append('SUPPORTED_MODELS absent du NIVEAU MODULE, ou pas un dict littéral')
    elif model_id not in supported:
        errors.append(f"SUPPORTED_MODELS ne déclare pas « {model_id} » : l'inventaire ne "
                      "choisirait pas ce backend face à un autre du même moteur")
    else:
        errors += supported_entry_errors(model_id, supported[model_id], code)

    base_name = contract[1]
    classes = [n for n in tree.body if isinstance(n, ast.ClassDef)
               and any((b.id if isinstance(b, ast.Name) else getattr(b, 'attr', '')) == base_name
                       for b in n.bases)]
    if len(classes) != 1:
        errors.append(f'{len(classes)} classe(s) héritant de {base_name} (attendu : 1)')
        return {'ok': False, 'errors': errors, 'warnings': warnings, 'class_name': None}
    cls = classes[0]
    attrs, defined = {}, set()
    for s in cls.body:
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            attrs[s.targets[0].id] = _literal(s.value)
        elif (isinstance(s, ast.AnnAssign) and isinstance(s.target, ast.Name)
              and s.value is not None):
            # `REQUIRED_PACKAGES: list = []` — la forme ANNOTÉE, celle d'audiocpp_backend : la
            # lire comme absente refusait un backend juste (2026-10-01, YuE2).
            attrs[s.target.id] = _literal(s.value)
        elif isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)):
            defined.add(s.name)
    if attrs.get('ENGINE') != engine:
        errors.append(f"ENGINE = {attrs.get('ENGINE')!r}, attendu {engine!r} (moteur déclaré)")
    if not isinstance(attrs.get('REQUIRED_PACKAGES'), list):
        errors.append('REQUIRED_PACKAGES absent (liste littérale de noms d\'import)')
    else:
        # Des noms d'IMPORT, pas de distribution (2026-12-02) : le backend validé de Voice
        # Isolator déclarait `inworld-voice-isolation` (le nom sur PyPI) pour un paquet qui
        # s'importe `inworld` — `find_spec` ne le trouvait jamais, le moteur restait « sans
        # backend installé » librairie installée, relance faite. Un nom qui n'est pas un chemin
        # de module ne peut pas s'importer : vrai AVANT toute installation.
        not_modules = [p for p in attrs['REQUIRED_PACKAGES'] if not import_name(p)]
        if not_modules:
            errors.append(f"REQUIRED_PACKAGES nomme {not_modules} : ce ne sont pas des noms "
                          "d'IMPORT (le module que le code importe, `import x.y` → 'x') — un nom "
                          "de distribution pip se déclare dans PIP_PACKAGES")
    missing = sorted(required_methods(contract) - defined)
    if missing:
        errors.append(f'méthodes du contrat non implémentées : {missing}')
    for method, params in contract_must_read(contract).items():
        node = next((s for s in cls.body if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))
                     and s.name == method), None)
        if node is None:
            continue
        read = {n.id for statement in node.body for n in ast.walk(statement)
                if isinstance(n, ast.Name)}
        unread = [p for p in params if p not in read]
        if unread:
            errors.append(f"{method} ne lit jamais {unread} : le contrat veut qu'un moteur qui ne "
                          "les suit pas les REFUSE en le disant (ex. self.refuse_score), jamais en "
                          "les ignorant")
    for flag, setting in declared_unread(cls, attrs, supported if isinstance(supported, dict) else {},
                                         contract).items():
        errors.append(f"déclare {flag} sans jamais lire `{setting}`, le nom sous lequel WAMA passe ce réglage : "
                      "il serait offert et sans effet — le lire (kwargs.get) et le traduire dans "
                      "l'argument de la librairie, ou ne pas déclarer la capacité")
    if HF_ENV_MUTATION.search(code):
        errors.append("mutation du cache HF dans l'environnement (interdit, AGENTS.md)")
    if NETWORK_FETCH.search(code):
        errors.append('téléchargement au chargement (snapshot_download/hf_hub_download) : les '
                      'poids sont installés, ils se lisent par component_paths')
    if given := identifier_given_to_component_paths(cls):
        errors.append(f"load() passe son argument `{given}` à component_paths : `load()` reçoit "
                      f"l'IDENTIFIANT du modèle (« {model_id} »), pas sa clé de catalogue — "
                      f"« absent du catalogue » au premier chargement. Écrire "
                      f"component_paths(SUPPORTED_MODELS[{given}]['model_key'])")
    if _is_vendored_engine(engine):
        # Le code d'un moteur vendorisé n'est PAS dans le venv (2026-10-01 : le backend de YuE2
        # proposé importait `yue2` à nu — ImportError au premier chargement, invisible ici).
        if attrs.get('VENDORED') is not True:
            errors.append(f"moteur VENDORISÉ « {engine} » : déclarer VENDORED = True (le clone "
                          "absent entre alors dans missing_packages)")
        if 'import_vendored(' not in code:
            errors.append(f"moteur VENDORISÉ « {engine} » : importer son code par "
                          "self.import_vendored(...) — il n'est pas installé dans le venv")
        errors += _vendored_import_errors(tree, engine)
        own = _vendored_top_packages(engine) & set(attrs.get('REQUIRED_PACKAGES') or [])
        if own:
            errors.append(f"REQUIRED_PACKAGES nomme le code VENDORISÉ lui-même ({sorted(own)}) : "
                          "il n'est pas dans le venv, missing_packages() le déclarerait absent à "
                          "vie — VENDORED = True suffit à dire que le clone est requis")
        # Rendre le plafond du GOUVERNEUR, jamais 1.0 (2026-12-22) : ce contrôle exigeait 1.0, qui
        # retire la garde anti-débordement du worker GPU (`resource_governor.restore_cuda_cap`).
        # La règle qui vaut pour tout backend (aucun ne règle la fraction lui-même) est plus bas.
        if _vendored_code_caps_process_vram(engine) and 'restore_cuda_cap(' not in code:
            errors.append(f"le moteur VENDORISÉ « {engine} » plafonne la VRAM de TOUT le processus "
                          "(set_per_process_memory_fraction) : rendre le plafond du gouverneur dans "
                          "unload() par wama.common.services.resource_governor.restore_cuda_cap(), "
                          "sinon le worker GPU partagé reste bridé pour les modèles suivants")
        # Ce que le moteur télécharge LUI-MÊME (2026-11-08, ACE-Step : `initialize_service` y mène
        # par `_ensure_models_present`) : la lecture du contrôle de la route sur le code du CLONE.
        # Le contrôle par motif ci-dessus ne voit que les appels écrits dans le backend.
        #
        # Le code d'une librairie PIP n'est pas lu ici (revérification du 2026-12-16). Lu du
        # 2026-12-15 au 16 pour clearvoice, il refusait 27 des 35 backends EXISTANTS lus — Voice
        # Isolator validé, Whisper, Kokoro, tous ceux de diffusers et de transformers : une grande
        # librairie mène au Hub par `from_pretrained`, `load` ou `resize`, que le backend lui donne
        # un chemin installé ou non, et un nom appelé ne dit pas lequel. Ce que clearvoice faisait
        # se MESURE à l'essai, qui tourne dans un dossier courant vide (`_in_an_empty_folder`).
        from wama.common.utils.download_calls import called_name, functions_reaching_download
        called = {called_name(n) for n in ast.walk(tree) if isinstance(n, ast.Call)}
        for root in engine_code_roots(engine):
            reaching = functions_reaching_download(root)
            reached = sorted(called & set(reaching))
            if reached:
                errors.append(f"appelle {', '.join(f'{n} ({reaching[n]})' for n in reached)} : "
                              f"le code du moteur « {engine} » y télécharge lui-même — "
                              + '; '.join(replacing_loaders(engine, n, root) for n in reached))
    if any(isinstance(n, ast.Attribute) and n.attr == 'set_per_process_memory_fraction'
           for n in ast.walk(tree)):
        # La règle de `tests_vram_governance.CudaCapTest` (aucun backend ne règle la fraction
        # lui-même), appliquée AVANT l'écriture (relecteur neuf, 2026-12-22) : sinon un module qui
        # rend aussi 1.0 à côté de `restore_cuda_cap()` passait ce contrôle.
        errors.append("règle lui-même la fraction de VRAM du processus "
                      "(set_per_process_memory_fraction) : le plafond est au gouverneur — le rendre "
                      "par wama.common.services.resource_governor.restore_cuda_cap()")
    if 'component_paths' not in code:
        warnings.append("n'emploie pas component_paths : d'où viennent les poids ?")
    if contract[1] == 'SpeechToTextBackend' and (whole := unbounded_generation(tree, cls)):
        errors.append(f"donne tout l'enregistrement à generate() d'un coup (ligne {whole}) sans borner sa durée : même "
                      "découpé par la librairie, le lot grossit la mémoire avec la durée — déclarer "
                      "max_audio_seconds (la durée où sa mémoire est mesurée, 300 à défaut) : le worker découpe au-delà "
                      "et recolle les temps, et WAMA mesure ensuite de lui-même la durée qui convient à ce "
                      "modèle (`engine_tuning`)")
    elif contract[1] == 'SpeechToTextBackend' and not has_duration_bound(cls):
        warnings.append("max_audio_seconds = None (aucune borne) : un enregistrement de plusieurs heures passe d'un "
                        "seul tenant — juste si les morceaux se calculent l'un après l'autre, sinon la "
                        "mémoire croît avec la durée : à mesurer avant de valider")
    if 'NotImplementedError' in code:
        warnings.append('trou DÉCLARÉ (NotImplementedError) — à lire avant de valider')
    return {'ok': not errors, 'errors': errors, 'warnings': warnings, 'class_name': cls.name}


def has_duration_bound(cls) -> bool:
    """La classe borne-t-elle la durée de son entrée ? Une valeur calculée (`30 * 60`) borne aussi."""
    bound = next((s.value for s in cls.body if isinstance(s, (ast.Assign, ast.AnnAssign)) and s.value
                  and 'max_audio_seconds' in {getattr(t, 'id', '') for t in getattr(s, 'targets', None) or [s.target]}),
                 None)
    return bound is not None and not (isinstance(bound, ast.Constant) and bound.value is None)


def unbounded_generation(tree, cls) -> int:
    """La ligne d'un `generate()` appelé HORS de toute boucle par une transcription qui ne borne pas la
    durée de son entrée (`max_audio_seconds` absent ou None), ou 0. Un moteur qui passe ses fenêtres l'une
    après l'autre (FrWhisper) n'a rien à borner. Cohere Transcribe, 2026-12-29 : None proposé deux fois
    sous « la librairie découpe elle-même » ; une erreur, car un avertissement ne relance pas le rôle."""
    if has_duration_bound(cls):
        return 0
    looped = {id(n) for loop in ast.walk(tree)
              if isinstance(loop, (ast.For, ast.While, ast.ListComp, ast.GeneratorExp)) for n in ast.walk(loop)}
    return next((n.lineno for n in ast.walk(tree) if isinstance(n, ast.Call) and id(n) not in looped
                 and getattr(n.func, 'attr', '') == 'generate'), 0)


def identifier_given_to_component_paths(cls) -> str:
    """Le nom de l'argument de `load()` que la classe passe TEL QUEL à `component_paths`, ou ''.

    `load(model)` reçoit l'identifiant que `SUPPORTED_MODELS` déclare ; `component_paths` veut la
    clé de catalogue. L'erreur se lit sans rien exécuter, et le rôle la refaisait d'un passage à
    l'autre (2026-12-03, Voice Isolator : trois propositions sur sept) malgré la consigne — elle
    ne tombait qu'à l'essai, une reprise plus tard. Un argument RÉAFFECTÉ dans `load()` (remplacé
    par la clé) n'est pas relevé."""
    load = next((s for s in cls.body if isinstance(s, ast.FunctionDef) and s.name == 'load'), None)
    params = [a.arg for a in load.args.args if a.arg != 'self'] if load is not None else []
    if not params:
        return ''
    given = params[0]
    names = [n for n in ast.walk(load) if isinstance(n, ast.Name) and n.id == given]
    if any(isinstance(n.ctx, ast.Store) for n in names):
        return ''
    for node in ast.walk(load):
        if (isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Name)
                and node.args[0].id == given
                and getattr(node.func, 'id', getattr(node.func, 'attr', '')) == 'component_paths'):
            return given
    return ''


def simulate_resolution(code: str, *, module: str, engine: str, model_id: str,
                        task: str = '') -> dict:
    """La résolution que l'inventaire fera APRÈS écriture : le vivier réel + cette entrée.
    ⚠ L'entrée simulée n'existe pas sur disque : sa lignée est inconnue (`_class_lineage` →
    None), donc le filtre de contrat la GARDE — c'est `check_source` qui atteste son contrat."""
    from .backend_inventory import BackendEntry, resolvable_entries, resolve_entry
    tree = ast.parse(code)
    supported = []
    for n in tree.body:
        if (isinstance(n, ast.Assign) and len(n.targets) == 1
                and getattr(n.targets[0], 'id', '') == 'SUPPORTED_MODELS'):
            value = _literal(n.value)
            supported = list(value) if isinstance(value, dict) else []
    mine = BackendEntry(app='common', name=module, path=module, kind='classe', engine=engine,
                        supported_models=supported, module=f'wama.common.backends.{module}')
    # Le backend que cette proposition REMPLACERAIT (`route_written`) n'est pas son rival : il
    # ne sera plus là après « Valider » (2026-12-03 — la proposition corrigée de Voice Isolator
    # était dite « non choisie », son propre prédécesseur lui barrant la résolution).
    own = f'wama.common.backends.{module}'
    pool = [e for e in resolvable_entries()
            if not (e.module == own and route_written(module) is not None)]
    rivals = [e for e in pool if e.engine == engine]
    chosen = resolve_entry(engine, model_id, entries=pool + [mine], task=task)
    return {'resolved': chosen is mine,
            'rivals': [e.module or e.name for e in rivals],
            'chosen': (chosen.module if chosen is not None else None)}


#: Images demandées au smoke : DEUX, pour éprouver le contrat `num_images` (2026-09-30). Mesuré
#: sur Supra2-IMG le jour même : deux backends proposés passaient un smoke à UNE image alors que
#: l'un rendait une seule image pour quatre demandées (deepseek) et l'autre quatre images
#: IDENTIQUES (qwen3.8, graine non déclinée par image) — ce que la génération réelle a montré.
SMOKE_IMAGES = 2


def smoke(code: str, *, module: str, model_key: str, contract: tuple, out_dir: Path,
          here_only: bool = False) -> dict:
    """Exécute le backend proposé SUR CPU, sans l'écrire dans le paquet — un essai par CONTRAT
    (`SMOKES`) ; un contrat sans essai le DIT, et l'humain sait qu'il valide sans exécution.
    L'essai tourne dans l'environnement où le backend tournera une fois validé
    (`trial_environment`) ; `here_only` : on y est déjà (l'essai relancé là-bas)."""
    runner = SMOKES.get(contract[1])
    if runner is None:
        return {'ran': False, 'reason': f'pas de smoke pour le contrat {contract[1]}'}
    elsewhere = '' if here_only else trial_environment(code, module, model_key, contract)
    if elsewhere:
        return _host_fault(_smoke_elsewhere(elsewhere, code, module=module, model_key=model_key,
                                            contract=contract, out_dir=out_dir))
    return _host_fault(_in_an_empty_folder(lambda: runner(code, module=module, model_key=model_key,
                                                          out_dir=out_dir)))


def _host_fault(result: dict) -> dict:
    """Un essai que la MACHINE a fait échouer, faute de mémoire, ne dit rien du backend : il n'a pas eu lieu.
    Vécu le 2026-12-30 (Nemotron 3.5 ASR) : « [Errno 12] Cannot allocate memory » en important une librairie,
    d'autres calculs tenant la mémoire ; le rôle a passé deux de ses cinq reprises à corriger un module sain.
    Une allocation refusée AU backend (`DefaultCPUAllocator`) reste son échec."""
    error = (result or {}).get('error') or ''
    if '[Errno 12]' not in error:
        return result
    return {'ran': False, 'host_memory': True,
            'reason': f"la machine a manqué de mémoire pendant l'essai, à rejouer : {error[:300]}"}


#: Ce que dit le verdict d'un essai pendant lequel la librairie a déposé des fichiers là où personne
#: ne les attend — la reprise du rôle reçoit alors ce que la librairie télécharge
#: (`run_backend.self_download_material`).
WROTE_IN_FOLDER = "a écrit dans le dossier courant"


def _in_an_empty_folder(run):
    """`run()` dans un dossier courant VIDE, rendu ensuite : un fichier qui y apparaît fait échouer
    l'essai, en le nommant. Tout ce qu'un backend lit ou écrit a un chemin ABSOLU (poids par
    `component_paths`, sorties fournies par l'essai) ; une librairie qui dépose sous un chemin
    RELATIF télécharge ou écrit elle-même, à côté de la route.

    La MESURE de ce que la lecture du code par les noms ne distingue pas (revérification du
    2026-12-16) : clearvoice construisait `CLS_MossFormer2_SE_48K`, qui télécharge 212 Mo sous
    `checkpoints/` quand son fichier repère y manque (2026-12-15) ; `from_pretrained` d'une grande
    librairie mène aussi au Hub, et charge pourtant un chemin installé sans rien écrire."""
    import contextlib
    import tempfile
    with tempfile.TemporaryDirectory(prefix='wama_trial_folder_') as folder:
        with contextlib.chdir(folder):
            result = run()
        written = sorted(p for p in Path(folder).rglob('*') if p.is_file())
        if not written:
            return result
        size = sum(p.stat().st_size for p in written)
        names = [p.relative_to(folder).as_posix() for p in written]
    shown = ', '.join(names[:5]) + (f' … (+{len(names) - 5})' if len(names) > 5 else '')
    return {**(result or {}), 'ran': True, 'ok': False,
            'error': (f"l'essai {WROTE_IN_FOLDER} : {len(names)} fichier(s), "
                      f"{size / 1e6:.1f} Mo ({shown}) — la librairie télécharge ou dépose "
                      "elle-même sous un chemin relatif. Les poids sont installés : les lire par "
                      "component_paths, et appeler à la place ce que l'entrée appelée construit "
                      "sans télécharger")}


def _contract_class(contract: tuple):
    return getattr(importlib.import_module(f'wama.common.backends.{contract[0]}'), contract[1])


def trial_environment(code: str, module: str, model_key: str, contract: tuple) -> str:
    """L'environnement AUTRE où doit tourner l'essai du backend proposé ('' : ici) — celui que la
    porte commune lui donnera une fois validé (`environment_runner.model_environments`), dérivé de la
    classe PROPOSÉE : avant sa validation, aucun backend ne sert le modèle et `model_environment` dit
    « ici ». Vécu le 2026-12-09 (VibeVoice-ASR-HF) : sa classe n'existe que dans le transformers de
    l'environnement « transformers », l'essai la cherchait dans celui du rôle — « load() a rendu
    False » à chaque passage, et le rôle relancé n'y pouvait rien. Ce processus hors de tout
    environnement déclaré (un test, un shell Windows) essaie ici, comme `model_environment`."""
    import tempfile
    try:
        from wama.common.services.environment_runner import model_environments
        from wama.common.utils.service_supervision import process_environment
        here = process_environment()
        if not here:
            return ''
        from wama.model_manager.models import AIModel
        row = AIModel.objects.filter(model_key=model_key).first()
        if row is None:
            return ''
        try:
            with tempfile.TemporaryDirectory() as tmp:
                executor = _proposed_class(code, module, tmp, contract[1])
        except Exception:  # noqa: BLE001 — le module ne s'importe pas ICI : c'est l'indice même qu'il
            # vit ailleurs ; l'environnement se dérive alors de la ligne seule (2026-12-10, relecture)
            executor = None
        # Sans classe proposée, celle du CONTRAT, qui n'exige aucun module : sans aucune, la dérivation
        # rend toujours [] et l'essai revenait ici (2026-12-29 ; aussi la matière du rôle, AVANT son module).
        environments = model_environments(row, executor=executor or _contract_class(contract))
    except Exception:  # noqa: BLE001 — catalogue ou déclaration illisibles : l'essai tourne ici
        logger.debug('[backend] environnement de l\'essai de %s illisible', model_key, exc_info=True)
        return ''
    if not environments or here in environments:
        return ''
    return environments[0]


#: Ce qui précède, sur la sortie de l'essai relancé dans un autre environnement, la ligne qui porte
#: son verdict — le démarrage de Django y écrit d'autres lignes.
TRIAL_MARK = 'WAMA_BACKEND_TRIAL '
#: Le temps laissé à un essai relancé dans un autre environnement (démarrage de Django compris).
TRIAL_ELSEWHERE_TIMEOUT = 3600

ELSEWHERE_TRIAL = '''
import json, os, sys
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django
django.setup()
from pathlib import Path
from wama.common.services import backend_proposals
args = json.loads(sys.argv[1])
result = backend_proposals.smoke(
    Path(args['code']).read_text(encoding='utf-8'), module=args['module'],
    model_key=args['model_key'], contract=tuple(args['contract']), out_dir=Path(args['out_dir']),
    here_only=True)
print(backend_proposals.TRIAL_MARK + json.dumps(result, default=str))
'''


def _smoke_elsewhere(environment: str, code: str, *, module: str, model_key: str, contract: tuple,
                     out_dir: Path) -> dict:
    """Le MÊME essai, relancé dans `environment` par le lanceur commun
    (`service_supervision.run_in_environment`) : son verdict, ou ce qui l'a empêché."""
    import tempfile
    from wama.common.utils.service_supervision import environment_built, run_in_environment
    if not environment_built(environment):
        return {'ran': False, 'reason': f"l'environnement « {environment} », où ce backend "
                                        "tournera, n'est pas construit"}
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / f'{module}.py'
        source.write_text(code, encoding='utf-8')
        args = json.dumps({'code': str(source), 'module': module, 'model_key': model_key,
                           'contract': list(contract), 'out_dir': str(out_dir)})
        try:
            proc = run_in_environment(environment, ELSEWHERE_TRIAL, [args],
                                      timeout=TRIAL_ELSEWHERE_TIMEOUT)
        except Exception as e:  # noqa: BLE001 — délai, Python absent : dit tel quel
            return {'ran': True, 'ok': False, 'environment': environment,
                    'error': f"essai dans l'environnement « {environment} » : {e}"}
    for line in reversed(proc.stdout.splitlines()):
        if line.startswith(TRIAL_MARK):
            return {**json.loads(line[len(TRIAL_MARK):]), 'environment': environment}
    tail = ' | '.join((proc.stderr or proc.stdout).strip().splitlines()[-3:])
    return {'ran': True, 'ok': False, 'environment': environment,
            'error': f"essai dans l'environnement « {environment} » interrompu "
                     f"(code {proc.returncode}) : {tail}"}


def off_scale_progress(progress) -> list:
    """Les valeurs qu'un rappel de progression a reçues et qui ne sont PAS un pourcentage (0-100) —
    ce que trois essais relevaient chacun par la même expression."""
    return [p for p in progress if not isinstance(p, (int, float)) or not 0 <= p <= 100]


#: Les bibliothèques de CALCUL sur lesquelles reposent les moteurs : une erreur y naît souvent
#: (mémoire, forme de tenseur), elle n'y est presque jamais causée.
COMPUTE_LIBRARIES = ('torch', 'numpy')


def _in_compute_library(filename: str) -> bool:
    parts = Path(filename).parts
    return any(parts[i] in ('site-packages', 'dist-packages') and parts[i + 1] in COMPUTE_LIBRARIES
               for i in range(len(parts) - 1))


def failure_text(error, module: str = '', code: str = '') -> str:
    """Ce qu'un essai qui LÈVE rend au rôle : l'erreur, et OÙ dans le module proposé — sa ligne
    et son texte, puis la fonction appelée qui a levé. « TypeError: 'NoneType' object is not
    iterable » seul ne désignait rien : le rôle se reprenait à l'aveugle, et sa reprise changeait
    autre chose (2026-12-03, Voice Isolator)."""
    import traceback
    text = f'{type(error).__name__}: {error}'
    frames = traceback.extract_tb(getattr(error, '__traceback__', None))
    mine = [frame for frame in frames if module and Path(frame.filename).name == f'{module}.py']
    if not mine:
        return text
    frame, lines = mine[-1], (code or '').splitlines()
    source = (lines[frame.lineno - 1] if 0 < frame.lineno <= len(lines) else frame.line or '').strip()
    text += f' — {module}.py ligne {frame.lineno}' + (f' : `{source}`' if source else '')
    # Le cadre le plus profond HORS des bibliothèques de calcul : celui du moteur. Une erreur levée
    # au fond de torch (« can't allocate memory », `linear.py:134`) ne désignait rien que le rôle
    # puisse lire ; l'appel du moteur qui l'a provoquée, oui (2026-12-16, MossFormer2_SE_48K :
    # `decode_batch.py:442`, le décodage d'un seul bloc).
    below = frames[frames.index(frame) + 1:]
    last = next((f for f in reversed(below) if not _in_compute_library(f.filename)),
                frames[-1])
    if last is not frame:
        text += f' (levé par {last.name}, {Path(last.filename).name}:{last.lineno})'
    return text


def _load_refusal(backend, model_key: str):
    """Le verdict d'un essai dont le CHARGEMENT échoue, ou None. Le contrat commun
    (`BaseModelBackend.load -> bool`) veut True : le message dit ce que `load()` a VRAIMENT rendu —
    « a rendu False » se lisait pour un `None`, celui d'un `load(...) -> None` qui avait pourtant
    tout chargé (ACE-Step, 2026-11-10, trois passages), et le rôle ne pouvait pas s'en corriger."""
    from wama.common.utils.task_skeleton import ServiceNotReady
    # La clé posée sur l'instance, comme la porte commune le fait avant tout chargement
    # (`manager.backend_instance`) : l'essai charge dans les conditions du service.
    backend.catalogue_key = model_key
    # Ce que le chargement JOURNALISE en erreur est sa cause : un `load()` qui attrape son exception
    # et rend False ne disait rien d'autre que « False » (VibeVoice-ASR-HF, 2026-12-09 : l'import de
    # la classe du modèle échouait, le rôle s'est repris deux fois à l'aveugle).
    try:
        with _journaled(backend) as errors:
            loaded = backend.load(model_id_of(model_key))
            if loaded:
                return _reload_refusal(backend, model_id_of(model_key))
    except ServiceNotReady as wait:          # la carte, ou un service : rien n'est dit de ce backend
        return {'ran': False, 'reason': str(wait)}
    return {'ran': True, 'ok': False,
            'error': _with_cause(f'load() a rendu {loaded!r} — le contrat commun attend True '
                                 f'(BaseModelBackend.load -> bool, True une fois chargé)', errors)}


def _held_objects(backend) -> dict:
    """Ce que l'instance TIENT après un chargement (modèle, processeur, session…) : ses attributs
    d'instance, moins les valeurs simples."""
    plain = (str, bytes, int, float, bool, type(None), Path, list, tuple, dict, set)
    return {name: value for name, value in vars(backend).items() if not isinstance(value, plain)}


def _reload_refusal(backend, model_id: str):
    """Le verdict d'un essai dont un SECOND `load()` recharge ce qui est déjà là, ou None. Un worker
    garde le backend d'une card à la suivante et rappelle `load()` à chacune : recharger EMPILE une
    copie du modèle sur la précédente, jusqu'au manque de mémoire (FrWhisper et Kyutai, campagne du
    2026-10-02). Le contrat le disait (« idempotent si déjà chargé »), aucun essai ne le jouait :
    il ne chargeait qu'une fois (rappel de Fabien, 2026-12-29, route de Cohere)."""
    before = _held_objects(backend)
    again = backend.load(model_id)
    after = _held_objects(backend)
    replaced = [name for name, value in before.items()
                if after.get(name) is not value and type(after.get(name)) is type(value)
                and not _same(after[name], value)]
    if again and not replaced:
        return None
    what = (f"a remplacé {', '.join(f'`{name}`' for name in replaced)}" if replaced
            else f'a rendu {again!r}')
    return {'ran': True, 'ok': False,
            'error': f'un second load() du même modèle, déjà chargé, {what} : le worker garde le backend '
                     f"entre deux cards et le rappelle à chacune, chaque copie s'empile en mémoire — "
                     f'rendre True sans rien recharger quand le modèle demandé est déjà là'}


def _same(one, other) -> bool:
    """Deux objets ÉGAUX (un `torch.device` reposé), sans qu'une comparaison terme à terme lève."""
    try:
        return bool(one == other)
    except Exception:
        return False


@contextmanager
def _journaled(backend):
    """Ce que le module du backend journalise en ERREUR pendant le bloc, dans l'ordre."""
    errors = []
    handler = _ErrorCollector(errors)
    module_logger = logging.getLogger(type(backend).__module__)
    module_logger.addHandler(handler)
    try:
        yield errors
    finally:
        module_logger.removeHandler(handler)


def _with_cause(said: str, errors: list) -> str:
    """Le verdict, et la dernière erreur journalisée (`_journaled`) : un backend qui attrape son exception
    ne rend que son texte. « 'str' object cannot be interpreted as an integer », sans ligne ni fonction :
    deux passages du rôle ont buté dessus (Nemotron 3.5 ASR, 2026-12-30)."""
    return said + (f' ; journalisé : {errors[-1]}' if errors else '')


class _ErrorCollector(logging.Handler):
    """Recueille ce que le module du backend journalise en ERREUR : le message, et l'exception qui
    l'accompagne — où elle est née dans le module, et qui l'a levée (`failure_text`)."""

    def __init__(self, sink: list):
        super().__init__(level=logging.ERROR)
        self.sink = sink

    def emit(self, record):
        text = record.getMessage()
        if record.exc_info and record.exc_info[1] is not None:
            text += f" ({failure_text(record.exc_info[1], record.name.rpartition('.')[2])})"
        self.sink.append(text)


def _proposed_module(code: str, module: str, tmp: str):
    """Le module du backend proposé, chargé depuis `tmp` sous un nom DANS le paquet : les imports
    relatifs (`from .image_generation_base …`) résolvent, alors que le fichier n'y est pas —
    l'inventaire ne le voit donc pas pendant le smoke."""
    path = Path(tmp) / f'{module}.py'
    path.write_text(code, encoding='utf-8')
    spec = importlib.util.spec_from_file_location(f'wama.common.backends.{module}', path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _proposed_classes(mod) -> list:
    return [c for c in vars(mod).values() if isinstance(c, type) and c.__module__ == mod.__name__]


def _proposed_backend(code: str, module: str, tmp: str, method: str):
    """Instance du backend proposé (`_proposed_module`) : la classe est celle qui porte `method`."""
    mod = _proposed_module(code, module, tmp)
    return [c for c in _proposed_classes(mod) if hasattr(c, method)][0]()


def _proposed_class(code: str, module: str, tmp: str, contract_class: str):
    """La classe du backend proposé qui hérite du contrat `contract_class`, sans l'instancier — ou
    None."""
    mod = _proposed_module(code, module, tmp)
    return next((c for c in _proposed_classes(mod)
                 if contract_class in {base.__name__ for base in c.__mro__[1:]}), None)


def _smoke_image(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement puis une génération de `SMOKE_IMAGES` images, qui doivent être autant et
    DISTINCTES."""
    import tempfile
    from unittest import mock

    from wama.common.backends.image_generation_base import GenerationParams
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'generate')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            with mock.patch('wama.common.utils.onnx_utils.onnx_providers',
                            lambda *a, **k: ['CPUExecutionProvider']):
                if refused := _load_refusal(backend, model_key):
                    return refused
                # 10 pas : on éprouve un COMPORTEMENT (chargement, nombre, variété), pas une
                # qualité — deux images à 10 pas coûtent ce qu'une coûtait à 20.
                with _journaled(backend) as errors:
                    result = backend.generate(GenerationParams(
                        prompt='a red apple on a wooden table', model=model_id_of(model_key),
                        width=256, height=256, steps=10, guidance_scale=4.0, seed=0,
                        num_images=SMOKE_IMAGES))
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    if not getattr(result, 'success', False) or not result.images:
        return {'ran': True, 'ok': False,
                'error': _with_cause(getattr(result, 'error', None) or 'aucune image', errors),
                'seconds': round(time.time() - started, 1)}
    images = list(result.images)
    if len(images) != SMOKE_IMAGES:
        return {'ran': True, 'ok': False, 'seconds': round(time.time() - started, 1),
                'error': f'num_images={SMOKE_IMAGES} demandé, {len(images)} image(s) rendue(s) '
                         f'— le backend ignore num_images'}
    if len({img.tobytes() for img in images}) < len(images):
        return {'ran': True, 'ok': False, 'seconds': round(time.time() - started, 1),
                'error': f'{len(images)} images IDENTIQUES — la graine ne varie pas d\'une '
                         f'image à l\'autre'}
    out_dir.mkdir(parents=True, exist_ok=True)
    image_path = out_dir / f'backend_smoke_{module}.png'
    result.images[0].save(image_path)
    return {'ran': True, 'ok': True, 'seconds': round(time.time() - started, 1),
            'image': str(image_path.relative_to(settings.BASE_DIR)),
            'size': list(result.images[0].size)}


#: L'extrait que transcrit le smoke de PAROLE (2026-10-02) : `SMOKE_SPEECH_SECONDS` à partir de
#: `SMOKE_SPEECH_START` d'un enregistrement des corpus d'évaluation versés en médiathèque système
#: (`asr_eval_corpus`), celui du corpus `SMOKE_SPEECH_CORPUS` de préférence : de la parole réelle
#: AVEC sa référence, donc un taux d'erreur, pas seulement « du texte est sorti ».
#: Pourquoi il existe : le 01/10, deux backends de transcription proposés passaient les contrôles
#: et la résolution sans aucun essai — et échouaient à CHAQUE transcription (audio passé en
#: position au processeur ; `pipeline` qui importe torchcodec, cassé dans le venv).
SMOKE_SPEECH_CORPUS = 'summ-re'
SMOKE_SPEECH_START = 60.0
SMOKE_SPEECH_SECONDS = 30.0
#: Au-delà, la sortie n'a plus de rapport avec la parole (langue, audio mal lu, boucle) : c'est un
#: garde-fou contre l'absurde, pas un critère de qualité — le juger reste la campagne d'évaluation.
SMOKE_SPEECH_MAX_WER = 0.75


def smoke_speech_clip():
    """`(SystemAsset de parole, chemin de sa référence | None)` de l'extrait du smoke, ou
    `(None, None)` si aucun corpus n'est versé. Les VARIANTES (dégradées, nivelées, améliorées)
    sont écartées : le smoke juge le backend, pas un prétraitement."""
    from wama.media_library.models import SystemAsset
    variants = ('base', 'degradation', 'leveled', 'enhancement')
    clips = [a for a in SystemAsset.objects.filter(asset_type='speech').order_by('name')
             if (a.attributes or {}).get('corpus') and a.file
             and not any((a.attributes or {}).get(k) for k in variants)]
    if not clips:
        return None, None
    clips.sort(key=lambda a: ((a.attributes or {}).get('corpus') != SMOKE_SPEECH_CORPUS, a.name))
    clip = clips[0]
    # Même convention que le banc : `attributes['reference']`, sinon `<nom>_reference`.
    ref_name = (clip.attributes or {}).get('reference') or f'{clip.name}_reference'
    reference = SystemAsset.objects.filter(asset_type='document', name=ref_name).first()
    return clip, (reference.file.path if reference and reference.file else None)


def _reference_window(path, start: float, seconds: float):
    """`(début, fin, texte)` de l'extrait CALÉ sur des segments ENTIERS de la référence : ceux qui
    tiennent dans [start, start + seconds], l'extrait allant du premier au dernier. Une phrase
    coupée par le bord de l'extrait comptait comme erreur (calibration du 2026-10-02 : FrWhisper,
    juste, à 75 %). Lus par le lecteur que la surface `transcriber` déclare à l'évaluation — le
    registre, pas un import d'app. Sans référence lisible : l'extrait brut, sans texte."""
    raw = (start, start + seconds, '')
    from .result_evaluation import evaluation_spec
    spec = evaluation_spec('transcriber')
    if not path or spec is None or spec.read_reference_segments is None:
        return raw
    inside = [s for s in (spec.read_reference_segments(path) or [])
              if float(s.get('start_time') or 0) >= start
              and float(s.get('end_time') or 0) <= start + seconds]
    if not inside:
        return raw
    return (min(float(s['start_time']) for s in inside), max(float(s['end_time']) for s in inside),
            ' '.join(str(s.get('text') or '') for s in inside).strip())


def _smoke_speech(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis transcription d'un extrait de parole réelle : un texte, des segments
    ordonnés et DANS l'extrait, et un taux d'erreur qui ne soit pas absurde face à la référence."""
    import tempfile
    from unittest import mock

    import soundfile as sf

    from wama.common.utils.audio_decode import decode_window
    clip, reference = smoke_speech_clip()
    if clip is None:
        return {'ran': False, 'reason': 'aucun corpus de parole versé en médiathèque système '
                                        '(manage.py asr_eval_corpus)'}
    started = time.time()
    begin, end, expected = _reference_window(reference, SMOKE_SPEECH_START, SMOKE_SPEECH_SECONDS)
    # La langue que le corpus DÉCLARE pour l'enregistrement (une seule) ; sinon le moteur détecte.
    language = (clip.attributes or {}).get('language')
    language = language if isinstance(language, str) else None
    with tempfile.TemporaryDirectory() as tmp:
        # À une fréquence qu'aucun moteur de parole n'attend : le worker découpe un fichier à SA fréquence, c'est
        # au moteur de le ramener à la sienne (Parakeet Ultra, 2026-12-30 : refusé à 44,1 kHz, l'essai était à 16).
        audio, rate = decode_window(clip.file.path, SMOKE_SPEECH_RATE, begin, end - begin)
        extract = Path(tmp) / 'smoke_speech.wav'
        sf.write(str(extract), audio, rate)
        duration = len(audio) / float(rate)
        try:
            backend = _proposed_backend(code, module, tmp, 'transcribe')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            # CPU, comme le smoke image : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False):
                if refused := _load_refusal(backend, model_key):
                    return refused
                with _journaled(backend) as errors:
                    result = backend.transcribe(audio_path=str(extract), language=language)
                cut_short = (transcribed_long(backend, clip.file.path, reference, language, Path(tmp))
                             if getattr(result, 'success', False) else '')
                if getattr(result, 'success', False) and not cut_short:
                    cut_short = half_precision_refusal(backend, code, extract, language)
            backend.unload()
            backend.unload()     # plus rien de chargé : le gestionnaire décharge aussi après un chargement manqué
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    text = (getattr(result, 'text', '') or '').strip()
    if not getattr(result, 'success', False) or not text:
        return {'ran': True, 'ok': False, 'seconds': seconds,
                'error': _with_cause(getattr(result, 'error', None) or 'aucun texte', errors)}
    segments = list(result.segments or [])
    starts = [s.start_time for s in segments]
    if not segments or starts != sorted(starts) or any(
            s.end_time < s.start_time or s.end_time > duration + 1.0 for s in segments):
        return {'ran': True, 'ok': False, 'seconds': seconds,
                'error': f'segments hors de l\'extrait ou désordonnés ({len(segments)} segment(s), '
                         f'extrait de {duration:.1f} s)'}
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'clip': clip.name,
           'window': [round(begin, 2), round(end, 2)], 'segments': len(segments),
           'text': text[:200]}
    if marks := SPEECH_MODEL_TOKEN.findall(text):
        out.update(ok=False, error=f"le texte porte des jetons du modèle ({', '.join(sorted(set(marks))[:4])}) : les "
                                   'écarter au décodage, `skip_special_tokens=True`')
    elif expected:
        from .text_metrics import word_error_rate
        wer = word_error_rate(expected, text, language).rate
        out['wer'] = round(wer, 3) if wer is not None else None
        if wer is not None and wer > SMOKE_SPEECH_MAX_WER:
            out.update(ok=False, error=f'taux d\'erreur {wer:.0%} sur l\'extrait (> '
                                       f'{SMOKE_SPEECH_MAX_WER:.0%}) : la sortie n\'a pas de rapport '
                                       f'avec la parole')
    if out['ok'] and cut_short:
        out.update(ok=False, error=cut_short)
    if out['ok'] and (garbled := garbled_segments(text, segments, language)):
        out.update(ok=False, error=garbled)
    if out['ok'] and (squeezed := squeezed_times(segments, duration)):
        out.update(ok=False, error=squeezed)
    return out


#: Un jeton du modèle resté dans un texte transcrit (`<blank>`, `<fr-FR>`, `<|endoftext|>`) : personne ne le dit.
SPEECH_MODEL_TOKEN = re.compile(r'<[^<>\s]{1,30}>')
#: La fréquence de l'extrait de parole : celle d'un enregistrement courant, pas celle d'un modèle.
SMOKE_SPEECH_RATE = 44100
#: Ce que torch dit d'une entrée et de poids qui n'ont pas la même précision.
PRECISION_MISMATCH = re.compile(r'should be the same|same dtype|expected (?:m1 and m2|scalar type)|dtype mismatch', re.I)


def half_precision_refusal(backend, code: str, extract: Path, language) -> str:
    """Ce que l'essai reproche à un moteur qui charge ses poids en DEMI-précision sur la carte sans y ramener ses
    entrées, ou '' : l'essai tourne sur le processeur, en pleine précision, et passait (Parakeet Ultra, 2026-12-30 :
    « Input type (float) and bias type (c10::Half) should be the same » au premier audio joué sur la carte). Les
    poids chargés passent en demi-précision, et deux secondes sont rejouées ; seul ce désaccord-là est reproché."""
    if not re.search(r'float16|\.half\(', code):
        return ''
    import soundfile as sf
    import torch
    for name, value in list(vars(backend).items()):
        if isinstance(value, torch.nn.Module):
            value.to(torch.bfloat16)
        elif value is torch.float32:
            setattr(backend, name, torch.bfloat16)
    audio, rate = sf.read(str(extract), stop=2 * SMOKE_SPEECH_RATE, dtype='float32')
    short = extract.with_name('smoke_speech_half.wav')
    sf.write(str(short), audio, rate)
    try:
        said = str(getattr(backend.transcribe(audio_path=str(short), language=language), 'error', None) or '')
    except Exception as e:  # noqa: BLE001 -- une autre erreur tient au processeur, pas au moteur
        said = str(e)
    if not PRECISION_MISMATCH.search(said):
        return ''
    return (f'poids en demi-précision sur la carte, entrées restées en pleine précision (« {said[:120]} ») : les '
            'ramener à celle du modèle, `inputs.to(self._model.device, dtype=self._model.dtype)`')


#: Écart admis (WER) entre le texte rendu et celui de ses segments : les mêmes mots, à la découpe près.
SMOKE_SPEECH_SEGMENT_DRIFT = 0.05


def squeezed_times(segments, duration: float) -> str:
    """Ce que l'essai reproche aux TEMPS de l'extrait court, ou '' : l'extrait est calé sur des phrases entières, la
    parole va donc jusqu'à sa fin. Parakeet Ultra (2026-12-31) : instants déjà en secondes, reconvertis comme des
    trames, 26 s de parole tenaient en 2 ; sa borne de 30 s l'exemptait de l'extrait long. Aucun instant (0 partout)
    reste admis : le worker découpe et pose les temps."""
    last = max((s.end_time for s in segments), default=0.0)
    if not 0 < last < SMOKE_SPEECH_LONG_SHARE * duration:
        return ''
    return (f'le dernier segment finit à {last:.1f} s pour {duration:.0f} s de parole : les instants ne sont pas dans la '
            'bonne unité — lire dans le code de la librairie celle qu\'elle rend (souvent déjà des secondes) et ne pas '
            'les convertir une seconde fois')


def garbled_segments(text: str, segments, language) -> str:
    """Ce que l'essai reproche au texte des SEGMENTS, ou '' : c'est lui que lisent la page de correction, les
    sous-titres et la comparaison des moteurs. Nemotron 3.5 ASR (2026-12-30) rend l'instant de bouts de mots ;
    pris pour des mots, ses segments disaient « la person ne en », le texte de la card restant juste."""
    from .text_metrics import word_error_rate
    written = ' '.join(s.text or '' for s in segments)
    drift = word_error_rate(text, written, language).rate
    if drift is None or drift <= SMOKE_SPEECH_SEGMENT_DRIFT:
        return ''
    return (f'le texte des segments (« {" ".join(written.split())[:60]}… ») n\'est pas celui rendu (« {text[:60]}… ») — '
            'la librairie donne l\'instant de BOUTS de mots : les recoller par `words_from_pieces` du contrat avant '
            '`segments_from_words`')


#: L'extrait LONG que l'essai de transcription rejoue : au moins deux coupes d'une librairie qui découpe
#: vers 30 s. Et la part de la parole, ou de la durée, sous laquelle la suite est tenue pour perdue.
SMOKE_SPEECH_LONG_SECONDS = 75.0
#: Le plus long segment admis sur cet extrait : au-dessus des passages de 30 s que le worker découpe lui-même.
SMOKE_SPEECH_BLOCK_SECONDS = 40.0
SMOKE_SPEECH_LONG_SHARE = 0.6


def transcribed_long(backend, clip_path, reference, language, folder: Path) -> str:
    """Ce que l'essai reproche à la transcription d'un extrait LONG, ou '' : la SUITE y est-elle ? Cohere
    Transcribe (2026-12-29) rend un texte par morceau de 35 s ; un backend proposé ne gardait que le
    premier, sans erreur, et l'essai de 30 s passait. Un moteur dont la borne est plus courte ne reçoit
    jamais un tel extrait (le worker découpe) : rien à jouer.

    Et ses TEMPS : un seul segment posé de 0 à la fin passait l'essai (Nemotron 3.5 ASR, 2026-12-30, dont la
    librairie rend pourtant l'instant de chaque mot) — la card n'aurait eu qu'un bloc de cinq minutes, que
    rien ne réaligne ensuite (`workers._needs_acoustic_alignment` : son heure est connue)."""
    import soundfile as sf

    from wama.common.utils.audio_decode import decode_window
    cap = getattr(backend, 'max_audio_seconds', None)
    if cap and cap < SMOKE_SPEECH_LONG_SECONDS:
        return ''
    begin, end, expected = _reference_window(reference, SMOKE_SPEECH_START, SMOKE_SPEECH_LONG_SECONDS)
    audio, rate = decode_window(clip_path, 16000, begin, end - begin)
    extract = folder / 'smoke_speech_long.wav'
    sf.write(str(extract), audio, rate)
    duration = len(audio) / float(rate)
    with _journaled(backend) as errors:
        result = backend.transcribe(audio_path=str(extract), language=language)
    on = f'sur un extrait de {duration:.0f} s'
    if not getattr(result, 'success', False):
        return _with_cause(f"{on} : {getattr(result, 'error', None) or 'échec'}", errors)
    heard, spoken = len((result.text or '').split()), len(expected.split())
    if heard < SMOKE_SPEECH_LONG_SHARE * spoken:
        return (f'{on}, {heard} mots rendus pour {spoken} prononcés : la suite est perdue — une librairie qui '
                'découpe rend un texte par morceau, les recoller tous')
    last = max((s.end_time for s in result.segments or []), default=0.0)
    if last < SMOKE_SPEECH_LONG_SHARE * duration:
        return (f"{on}, le dernier segment finit à {last:.0f} s : les temps de la suite sont perdus — "
                'aligner le texte de tous les morceaux : les instants se demandent à la librairie (son décodage '
                'les rend), puis `segments_from_words` du contrat en fait des segments')
    longest = max(s.end_time - s.start_time for s in result.segments)
    if longest > SMOKE_SPEECH_BLOCK_SECONDS:
        return (f"{on}, un seul segment en couvre {longest:.0f} s : la card n'aurait qu'un bloc sans repère — "
                'demander les instants à la librairie (son décodage les rend souvent), puis '
                '`segments_from_words` du contrat ; si elle n\'en rend vraiment aucun, déclarer '
                '`max_audio_seconds` à 30 au plus : le worker découpe et pose les temps')
    return ''


#: Longueur de l'extrait que l'essai de RESTAURATION AUDIO traite, et l'écart de durée toléré
#: entre l'entrée et la sortie (un moteur peut arrondir à sa trame, pas rendre une autre durée).
SMOKE_RESTORE_SECONDS = 6.0
SMOKE_RESTORE_DURATION_TOLERANCE = 0.10
#: La COUPE que l'essai rejoue (`kept`, secondes de l'extrait) : deux plages, pour qu'un moteur
#: qui n'en traiterait qu'une, ou le fichier entier, rende une autre durée que leur somme.
SMOKE_RESTORE_CUT = ((1.0, 3.0), (4.0, 5.0))
#: L'entrée LONGUE que l'essai rejoue ensuite (2026-12-16), par le chemin de la porte
#: (`audio_enhancement_base.windowed` : par fenêtres quand le moteur déclare `WINDOW_SECONDS`) —
#: la recomposition doit rendre la durée de l'entrée. Vécu : MossFormer2_SE_48K passait l'essai de
#: 6 s et saturait les 24 Go de la carte en service sur 90 s, décodés d'un seul bloc (sa mémoire
#: croît avec la durée : 1,5 Go pour 5 s, 6,2 Go pour 20 s, 9,1 Go pour 30 s, mesuré sur CPU).
#: La mémoire est BORNÉE pendant cette passe (`SMOKE_RESTORE_LONG_BUDGET_GB` au-delà de ce que le
#: processus tient) : un GARDE-FOU pour la machine, qu'un moteur sans fenêtre qui décode une minute
#: d'un bloc dépasse — pas une mesure de la carte, la mémoire d'un moteur sur CPU n'étant pas la
#: sienne sur GPU (l'isolateur de voix : 6,3 Go pour 10 s sur CPU, 302 s tenus en service).
SMOKE_RESTORE_LONG_SECONDS = 60.0
SMOKE_RESTORE_LONG_BUDGET_GB = 12.0


@contextmanager
def bounded_memory(budget_gb: float):
    """Borne l'espace d'adresses du processus à ce qu'il tient + `budget_gb` le temps du bloc, puis
    rend la borne d'avant. Rend True quand la borne est posée, False là où elle ne peut pas l'être
    (pas de `RLIMIT_AS`, pas de `/proc`) — l'appelant le dit plutôt que de conclure."""
    try:
        import resource
        page = os.sysconf('SC_PAGE_SIZE')
        with open('/proc/self/statm') as statm:
            held = int(statm.read().split()[0]) * page
        soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    except (ImportError, OSError, ValueError, AttributeError):
        yield False
        return
    limit = held + int(budget_gb * 1024 ** 3)
    if hard != resource.RLIM_INFINITY:
        limit = min(limit, hard)
    resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    try:
        yield True
    finally:
        resource.setrlimit(resource.RLIMIT_AS, (soft, hard))


def restored_long(backend, clip_path, folder: Path, module: str = '', code: str = '') -> dict:
    """La restauration d'un extrait LONG (`SMOKE_RESTORE_LONG_SECONDS`) par le chemin de la porte
    (`windowed`), sous une mémoire bornée : le verdict de `restored_audio_verdict` pour sa durée,
    ou l'erreur levée, préfixés de ce qui a été joué. `bounded` dit si la borne a pu être posée."""
    import soundfile as sf

    from wama.common.backends.audio_enhancement_base import windowed
    from wama.common.utils.audio_decode import decode_window
    audio, rate = decode_window(str(clip_path), 48000, SMOKE_SPEECH_START, SMOKE_RESTORE_LONG_SECONDS)
    extract = folder / 'smoke_long_in.wav'
    wanted = folder / 'smoke_long_out.wav'
    sf.write(str(extract), audio, rate)
    duration = len(audio) / float(rate)
    bounded = False
    try:
        with bounded_memory(SMOKE_RESTORE_LONG_BUDGET_GB) as bounded:
            rendered = windowed(backend, backend.enhance, str(extract), str(wanted))
        verdict = restored_audio_verdict(rendered, wanted, duration)
    except Exception as e:                       # MemoryError comprise
        verdict = {'ok': False, 'error': failure_text(e, module, code)}
    verdict['bounded'] = bool(bounded)
    if not verdict['ok']:
        window = getattr(backend, 'WINDOW_SECONDS', None)
        played = (f"par fenêtres de {window:g} s (`WINDOW_SECONDS`)" if window else
                  "d'un seul bloc (aucune `WINDOW_SECONDS` déclarée : un moteur dont la mémoire "
                  "croît avec la durée la déclare, la porte découpe)")
        verdict['error'] = (f"sur une entrée de {duration:.0f} s jouée {played}, mémoire bornée à "
                            f"{SMOKE_RESTORE_LONG_BUDGET_GB:.0f} Go au-delà de ce que le processus "
                            f"tenait : {verdict['error']}")
    return verdict


def restored_audio_verdict(output_path, asked_path, duration: float) -> dict:
    """Ce qu'on peut DIRE d'un son restauré sans juger sa qualité (le smoke ne juge jamais une
    qualité) : le fichier rendu est celui demandé, il se lit, il n'est pas silencieux, et il dure
    ce que durait l'entrée. Rend `{ok, error?, rate, seconds_out, peak}`."""
    import numpy as np
    import soundfile as sf

    if not output_path or str(output_path) != str(asked_path):
        return {'ok': False, 'error': f'enhance() a rendu {output_path!r} : le contrat veut le '
                                      'chemin `output_path` qu\'il a reçu'}
    try:
        samples, rate = sf.read(str(asked_path), dtype='float32', always_2d=True)
    except Exception as exc:
        return {'ok': False, 'error': f'sortie illisible : {type(exc).__name__}: {exc}'}
    seconds = len(samples) / float(rate or 1)
    peak = float(np.abs(samples).max()) if len(samples) else 0.0
    out = {'ok': True, 'rate': int(rate), 'seconds_out': round(seconds, 2), 'peak': round(peak, 4)}
    out['silent'] = peak < 1e-4
    if out['silent']:
        out.update(ok=False, error='sortie silencieuse')
    elif off := duration_mismatch(seconds, duration):
        out.update(ok=False, error=off)
    return out


def duration_mismatch(seconds: float, duration: float) -> str:
    """Ce qu'il y a à dire d'une sortie qui ne dure pas ce que durait l'entrée — '' dans la
    tolérance de l'essai (un moteur peut arrondir à sa trame, pas rendre une autre durée)."""
    if abs(seconds - duration) > max(0.25, duration * SMOKE_RESTORE_DURATION_TOLERANCE):
        return f'sortie de {seconds:.1f} s pour une entrée de {duration:.1f} s'
    return ''


#: Ce qu'un essai RÉUSSI du contrat consigne aujourd'hui, au-delà de `ok` — la marque de chaque
#: passe ajoutée à l'essai depuis sa première forme. Un essai consigné sans elle date d'avant :
#: il ne dit rien de ce que la passe éprouve (`trial_refusal`).
SMOKE_MARKS = {'AudioEnhancementBackend': ('cut_seconds_out', 'long_seconds_out')}


def trial_refusal(proposal: dict) -> str:
    """Pourquoi l'ESSAI de cette proposition interdit de la valider — '' quand il ne l'interdit pas.

    Décision de Fabien (2026-12-03) : un essai qui a TOURNÉ et ÉCHOUÉ refuse « Valider » ; un essai
    qui n'a pas pu tourner (contrat sans essai, corpus absent, paquets absents) laisse passer — la
    page le montre, l'humain valide en le sachant. S'y ajoute l'essai d'AVANT : réussi, mais sans
    une passe que l'essai du contrat joue aujourd'hui (`SMOKE_MARKS`).

    Vécu ce jour-là : trois propositions du même backend validées l'une après l'autre, de la plus
    récente à la plus ancienne — celle qui est restée en place avait réussi l'essai d'avant la
    coupe et levait sur une card coupée ; celle d'entre les deux avait un essai en échec."""
    trial = proposal.get('smoke') or {}
    if not trial.get('ran'):
        return ''
    if not trial.get('ok'):
        return (f"son essai a ÉCHOUÉ ({str(trial.get('error') or 'sans message')[:200]}) — "
                "relancer le rôle `backend`, qui en propose un autre")
    contract = (tuple(proposal.get('contract') or DEFAULT_CONTRACT))[1]
    missing = [mark for mark in SMOKE_MARKS.get(contract, ()) if mark not in trial]
    if missing:
        return ("son essai date d'avant ce que l'essai de ce contrat joue aujourd'hui "
                f"({', '.join(missing)} absent) — relancer le rôle `backend`, qui le rejoue")
    return ''


def restored_under_cut(backend, extract, wanted, module: str = '', code: str = '') -> dict:
    """La restauration de `extract` sous la coupe de l'essai (`SMOKE_RESTORE_CUT`) : le verdict de
    `restored_audio_verdict` pour la durée GARDÉE — un backend qui lève, qui ignore la coupe ou
    qui n'en traite qu'une plage est dit, avec la coupe jouée."""
    cut = [list(span) for span in SMOKE_RESTORE_CUT]
    try:
        rendered = backend.enhance(work_audio=str(extract), output_path=str(wanted), kept=cut)
        verdict = restored_audio_verdict(rendered, wanted, sum(high - low for low, high in cut))
    except Exception as e:
        verdict = {'ok': False, 'error': failure_text(e, module, code)}
    if not verdict['ok']:
        verdict['error'] = f"sous une coupe (`kept` = {cut}) : {verdict['error']}"
    return verdict


def _smoke_audio_enhancement(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis restauration d'un extrait de parole réelle (le corpus du smoke de parole) :
    un fichier, à l'endroit demandé, audible, de la durée de l'entrée — gardé pour l'écoute."""
    import tempfile
    from unittest import mock

    import soundfile as sf

    from wama.common.utils.audio_decode import decode_window
    clip, _reference = smoke_speech_clip()
    if clip is None:
        return {'ran': False, 'reason': 'aucun corpus de parole versé en médiathèque système '
                                        '(manage.py asr_eval_corpus)'}
    started = time.time()
    progress = []
    with tempfile.TemporaryDirectory() as tmp:
        audio, rate = decode_window(clip.file.path, 48000, SMOKE_SPEECH_START, SMOKE_RESTORE_SECONDS)
        extract = Path(tmp) / 'smoke_restore_in.wav'
        sf.write(str(extract), audio, rate)
        duration = len(audio) / float(rate)
        wanted = Path(tmp) / 'smoke_restore_out.wav'
        try:
            backend = _proposed_backend(code, module, tmp, 'enhance')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            # CPU, comme les autres essais : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False):
                if refused := _load_refusal(backend, model_key):
                    return refused
                rendered = backend.enhance(work_audio=str(extract), output_path=str(wanted),
                                           progress_callback=progress.append)
            verdict = restored_audio_verdict(rendered, wanted, duration)
            if verdict['ok']:
                # La coupe est dans le contrat (`kept`) : l'essai du fichier entier seul laissait
                # passer un backend qui LEVAIT dès qu'une card était coupée (2026-12-03, Voice
                # Isolator : un argument inventé à la brique de coupe, jamais exécuté).
                with mock.patch('torch.cuda.is_available', return_value=False):
                    under_cut = restored_under_cut(backend, extract, Path(tmp) / 'smoke_cut.wav',
                                                   module, code)
                verdict['cut_seconds_out'] = under_cut.get('seconds_out')
                if not under_cut['ok']:
                    verdict.update(ok=False, error=under_cut['error'])
            if verdict['ok']:
                # Une card dure des minutes, l'extrait 6 s : un moteur qui décode d'un seul bloc
                # passait, puis saturait la carte en service (2026-12-16, MossFormer2_SE_48K).
                with mock.patch('torch.cuda.is_available', return_value=False):
                    long = restored_long(backend, clip.file.path, Path(tmp), module, code)
                verdict['long_seconds_out'] = long.get('seconds_out')
                verdict['long_bounded'] = long['bounded']
                if not long['ok']:
                    verdict.update(ok=False, error=long['error'])
            backend.unload()
            if verdict['ok']:
                out_dir.mkdir(parents=True, exist_ok=True)
                kept = out_dir / f'{module}_smoke.wav'
                kept.write_bytes(wanted.read_bytes())
                verdict['audio'] = str(kept)
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    bad = off_scale_progress(progress)
    if verdict['ok'] and bad:
        verdict.update(ok=False, error=f'progress_callback a reçu {bad[:3]} : un pourcentage 0-100')
    return {'ran': True, 'seconds': round(time.time() - started, 1), 'clip': clip.name,
            'seconds_in': round(duration, 2), **verdict}


#: La mélodie dont le smoke de PARTITION extrait les notes (2026-10-03) : gamme de do majeur montante puis
#: descendante, deux fois, en noires à `SMOKE_SCORE_BPM` — SYNTHÉTISÉE ici, donc ses notes sont
#: connues sans aucun fichier versé (la médiathèque système n'a aucune musique). Mesuré sur
#: SheetSage2 : tempo 120 et tonalité C retrouvés, les 32 notes exactes plus une parasite en fin.
#: ⚠ Le silence final n'est pas décoratif : une note collée à la toute fin de l'audio fait lever
#: le moteur (« cannot be represented on the decoded subbeat grid », mesuré le même jour).
SMOKE_SCORE_MIDI = (60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60, 60) * 2
SMOKE_SCORE_BPM = 120
SMOKE_SCORE_TAIL_SECONDS = 2.0
#: En deçà, les notes rendues n'ont plus de rapport avec la mélodie jouée : garde-fou contre
#: l'absurde (audio mal lu, mauvais canal), pas critère de qualité.
SMOKE_SCORE_MIN_MATCH = 0.75
_NOTE_NAMES = 'C_D_EF_G_A_B'
_ABC_HEADER = re.compile(r'^\s*(?:[A-Za-z]:|%)')
_ABC_NOTE = re.compile(r'[_^=]*([A-Ga-g])[,\']*')


def smoke_score_clip(path, rate: int = 22050) -> str:
    """Écrit la mélodie du smoke dans `path` (WAV) et rend ses NOMS de notes attendus (`CDEF…`).

    Timbre à harmoniques et grosse caisse sur chaque temps : un extracteur de partition suit
    la pulsation, une sinusoïde nue n'en donne aucune."""
    import numpy as np
    import soundfile as sf
    beat = 60.0 / SMOKE_SCORE_BPM
    t = np.arange(int(rate * beat)) / rate
    kick = np.sin(2 * np.pi * (60 + 80 * np.exp(-30 * t)) * t) * np.exp(-12 * t)
    envelope = np.minimum(1, t / 0.01) * np.exp(-1.5 * t)
    notes = []
    for midi in SMOKE_SCORE_MIDI:
        f = 440.0 * 2 ** ((midi - 69) / 12)
        tone = sum(a * np.sin(2 * np.pi * f * k * t) for k, a in ((1, 1.0), (2, .5), (3, .3), (4, .15)))
        notes.append(0.25 * tone * envelope + 0.35 * kick)
    audio = np.concatenate(notes + [np.zeros(int(rate * SMOKE_SCORE_TAIL_SECONDS))])
    sf.write(str(path), (audio / np.abs(audio).max() * 0.8).astype('float32'), rate)
    return ''.join(_NOTE_NAMES[m % 12] for m in SMOKE_SCORE_MIDI)


def abc_note_names(abc: str) -> str:
    """Noms des notes d'un texte ABC, dans l'ordre et sans octave (`C4D4|c2` → `CDC`) — en-têtes,
    commentaires, annotations `"…"` et décorations `!…!` écartés ; les silences ne sont pas des
    notes. Lecture MINIMALE, à la mesure du smoke : elle ne juge pas les altérations."""
    names = []
    for line in (abc or '').splitlines():
        if _ABC_HEADER.match(line):
            continue
        line = re.sub(r'"[^"]*"|![^!]*!', '', line)
        names += [m.group(1).upper() for m in _ABC_NOTE.finditer(line)]
    return ''.join(names)


def _smoke_score(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis extraction de la partition de la mélodie connue : un ABC à tonalité (`K:`), dont la
    suite de notes ressemble à celle jouée."""
    import difflib
    import tempfile
    from unittest import mock
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / 'smoke_score.wav'
        expected = smoke_score_clip(clip)
        try:
            backend = _proposed_backend(code, module, tmp, 'extract_score')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            # CPU, comme les autres smokes : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False):
                if refused := _load_refusal(backend, model_key):
                    return refused
                abc = backend.extract_score(model_id=model_id_of(model_key),
                                               audio_path=str(clip),
                                               output_dir=str(Path(tmp) / 'out'),
                                               melody_only=True)
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    if not isinstance(abc, str) or not re.search(r'^\s*K:', abc, re.M):
        return {'ran': True, 'ok': False, 'seconds': seconds,
                'error': f'pas une partition ABC (aucun en-tête K:) : {str(abc)[:120]!r}'}
    found = abc_note_names(abc)
    match = difflib.SequenceMatcher(None, expected, found).ratio()
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'notes': len(found),
           'match': round(match, 3), 'abc': abc[:200]}
    if match < SMOKE_SCORE_MIN_MATCH:
        out.update(ok=False, error=f'{match:.0%} des notes de la mélodie retrouvées (< '
                                   f'{SMOKE_SCORE_MIN_MATCH:.0%}) : la partition n\'a pas de '
                                   f'rapport avec ce qui est joué')
    return out


def separated_verdict(stems, out_dir, duration: float) -> dict:
    """Ce qu'on peut DIRE de pistes séparées sans juger la séparation : un dictionnaire
    `{piste: chemin}` non vide, chaque fichier écrit DANS le dossier demandé, lisible, de la durée
    de l'entrée, et l'ensemble pas silencieux. Rend `{ok, error?, stems, peak}` — la lecture d'un
    son par `restored_audio_verdict`, qui juge déjà la sortie d'une restauration."""
    if not isinstance(stems, dict) or not stems:
        return {'ok': False, 'error': f'separate_sources() a rendu {str(stems)[:120]!r} : le contrat '
                                      'veut un dictionnaire {piste: chemin} non vide'}
    out = {'ok': True, 'stems': list(stems), 'peak': 0.0}
    for name, path in stems.items():
        if Path(str(path)).resolve().parent != Path(out_dir).resolve():
            return {**out, 'ok': False, 'error': f"la piste « {name} » est écrite hors du dossier "
                                                 f"demandé : {path}"}
        heard = restored_audio_verdict(path, path, duration)
        out['peak'] = max(out['peak'], heard.get('peak') or 0.0)
        # Une piste SILENCIEUSE n'est pas un échec (la voix d'un instrumental) ; sa durée se juge
        # quand même, comme celle des autres.
        said = (duration_mismatch(heard.get('seconds_out') or 0.0, duration)
                if heard.get('silent') else '' if heard['ok'] else heard['error'])
        if said:
            return {**out, 'ok': False, 'error': f"piste « {name} » : {said}"}
    if out['peak'] < 1e-4:
        out.update(ok=False, error='toutes les pistes sont silencieuses')
    return out


def _smoke_separation(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis séparation de la mélodie connue de l'essai de partition (un timbre à
    harmoniques et une grosse caisse sur chaque temps) : une piste par source, dans le dossier
    demandé, de la durée de l'entrée. Avant lui (2026-12-03), un backend de séparation proposé se
    validait sans aucune exécution (`smoke` : « pas de smoke pour le contrat »)."""
    import tempfile
    from unittest import mock

    import soundfile as sf
    started = time.time()
    progress = []
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / 'smoke_separation.wav'
        smoke_score_clip(clip)
        info = sf.info(str(clip))
        target = Path(tmp) / 'stems'
        target.mkdir()
        try:
            backend = _proposed_backend(code, module, tmp, 'separate_sources')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            # CPU, comme les autres essais : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False):
                if refused := _load_refusal(backend, model_key):
                    return refused
                stems = backend.separate_sources(model_id=model_id_of(model_key),
                                                 audio_path=str(clip), output_dir=str(target),
                                                 progress_callback=progress.append)
            backend.unload()
            verdict = separated_verdict(stems, target, info.frames / float(info.samplerate))
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    bad = off_scale_progress(progress)
    if verdict['ok'] and bad:
        verdict.update(ok=False, error=f'progress_callback a reçu {bad[:3]} : un pourcentage 0-100')
    return {'ran': True, 'seconds': round(time.time() - started, 1), **verdict}


#: Le smoke de MUSIQUE (2026-11-10, ACE-Step 1.5) : un instrumental court, demandé comme le
#: composer le demande. Avant lui, un backend `text-to-music` qui passait les contrôles se validait
#: sans aucune exécution (`smoke` : « pas de smoke pour le contrat »). 10 s : la durée minimale
#: qu'ACE-Step accepte (`acestep/constants.py`, `DURATION_MIN`), courte pour un essai sur CPU.
SMOKE_MUSIC_PROMPT = 'A calm acoustic guitar instrumental, slow tempo.'
SMOKE_MUSIC_SECONDS = 10.0
#: Sous ce niveau efficace (échantillons dans [-1, 1]), l'audio est du SILENCE — un garde-fou
#: contre l'absurde (latents nuls, décodage raté), pas un critère de qualité.
SMOKE_MUSIC_MIN_RMS = 1e-3


def _progress_misuse(misuse: list) -> str:
    """Ce que l'essai a vu de la forme d'appel du moteur sur le rappel du composer, '' sinon."""
    if not misuse:
        return ''
    # TOUTES les formes, une fois chacune (2026-11-10 : ACE-Step appelle sa progression en position
    # `(0.1, 'Phase 1…')` côté modèle de langage ET avec `desc=` côté DiT ; ne nommer que la
    # première a fait écrire un adaptateur à deux arguments positionnels, refusé par la seconde).
    shapes, seen = [], set()
    for args, kwargs in misuse:
        shape = (tuple(type(a).__name__ for a in args), tuple(sorted(kwargs)))
        if shape not in seen:
            seen.add(shape)
            shapes.append(f"args={args!r} kwargs={kwargs!r}")
    return (f" — le rappel de progression du composer (UN argument : un pourcentage de 0 à 100) a "
            f"reçu {len(shapes)} forme(s) d'appel : " + ' ; '.join(shapes[:4])
            + " — ce sont les formes du MOTEUR ; un adaptateur doit les accepter TOUTES (signature "
              "du moteur → pourcentage), jamais lui passer le rappel tel quel")


def _smoke_music(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis un court instrumental : le fichier écrit à `output_path` et ce chemin
    rendu (le contrat), lisible, d'une durée plausible (au plus le double de la demande — un moteur
    qui ne la maîtrise pas la traite en borne), fait de valeurs finies et non silencieux."""
    import shutil
    import tempfile
    from unittest import mock

    import numpy as np
    import soundfile as sf
    started, progress, misuse = time.time(), [], []

    def composer_progress(*args, **kwargs):
        """Le rappel du COMPOSER : un argument, un pourcentage. Un autre appel est ENREGISTRÉ —
        c'est une forme d'appel du MOTEUR, que le backend doit adapter (ACE-Step appelle
        `progress(0.51, desc='Preparing inputs...')`) — SANS lever : le moteur va au bout et livre
        toutes ses formes, que le verdict nomme (l'essai échoue quand même, `misuse`)."""
        if len(args) != 1 or kwargs:
            misuse.append((args, kwargs))
            return
        progress.append(args[0])
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / 'out' / 'smoke_music.wav'
        output.parent.mkdir()                          # le composer donne un dossier existant
        try:
            backend = _proposed_backend(code, module, tmp, 'generate')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            # CPU, comme les autres smokes : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False):
                if refused := _load_refusal(backend, model_key):
                    return refused
                # Le rappel de progression du COMPOSER : un argument, un pourcentage. Sans lui, le
                # backend d'ACE-Step passait l'essai en transmettant au moteur un rappel que ce
                # dernier appelle avec DEUX arguments — l'erreur du tout premier essai (2026-11-10).
                returned = backend.generate(model_id=model_id_of(model_key),
                                            prompt=SMOKE_MUSIC_PROMPT,
                                            duration=SMOKE_MUSIC_SECONDS,
                                            output_path=str(output), sampling={'seed': 0},
                                            progress_callback=composer_progress)
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code)
                    + _progress_misuse(misuse), 'seconds': round(time.time() - started, 1)}
        seconds = round(time.time() - started, 1)
        if misuse:
            return {'ran': True, 'ok': False, 'seconds': seconds,
                    'error': _progress_misuse(misuse).lstrip(' —')}
        if not output.is_file():
            return {'ran': True, 'ok': False, 'seconds': seconds,
                    'error': f'aucun fichier à output_path (rendu : {returned!r})'}
        if Path(str(returned)) != output:
            return {'ran': True, 'ok': False, 'seconds': seconds,
                    'error': f'rend {returned!r} au lieu de output_path (contrat : écrire à '
                             f'output_path et rendre ce chemin)'}
        try:
            audio, rate = sf.read(str(output), always_2d=True, dtype='float32')
        except Exception as e:
            return {'ran': True, 'ok': False, 'seconds': seconds,
                    'error': f'fichier audio illisible : {type(e).__name__}: {e}'}
        out_dir.mkdir(parents=True, exist_ok=True)
        kept = out_dir / f'backend_smoke_{module}.wav'
        shutil.copyfile(output, kept)
    length = len(audio) / rate if rate else 0.0
    finite = bool(audio.size) and bool(np.isfinite(audio).all())
    rms = float(np.sqrt(np.mean(np.square(audio)))) if finite else 0.0
    base = Path(settings.BASE_DIR)
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'duration': round(length, 2),
           'rate': rate, 'rms': round(rms, 4),
           'audio': str(kept.relative_to(base) if kept.is_relative_to(base) else kept)}
    off_scale = off_scale_progress(progress)
    # Jugée AVANT le 100 final : un module qui passait au composer `int(0.51)` envoyait 0 tout du
    # long, puis 100 — le dernier appel masquait la fraction (ACE-Step, 2026-11-10).
    during = progress[:-1] if progress and progress[-1] == 100 else progress
    if not finite:
        out.update(ok=False, error='audio vide ou fait de valeurs non finies (NaN, inf)')
    elif off_scale or (len(during) > 1 and max(during) <= 1):
        out.update(ok=False, error=f'progression hors contrat ({(off_scale or progress)[:5]}) : '
                                   f'progress_callback reçoit un pourcentage, de 0 à 100')
    elif not 1.0 <= length <= 2 * SMOKE_MUSIC_SECONDS:
        out.update(ok=False, error=f'{length:.1f} s pour {SMOKE_MUSIC_SECONDS:g} s demandées '
                                   f'(attendu entre 1 s et le double)')
    elif rms < SMOKE_MUSIC_MIN_RMS:
        out.update(ok=False, error=f'audio SILENCIEUX (niveau efficace {rms:.5f})')
    return out


#: Le texte du smoke des DONNÉES PERSONNELLES (2026-10-28) : une phrase française et une anglaise,
#: chacune avec une personne et une adresse électronique — ce qu'un détecteur multilingue doit
#: voir au minimum. Garde-fou contre l'absurde, pas un critère de qualité : la mesure est la
#: campagne d'évaluation (`WAMA_QUALITE`).
SMOKE_PII_TEXT = ("Bonjour, je suis Marie Dubois, joignable à marie.dubois@exemple.fr. "
                  "Hello, I am John Smith and my email is john.smith@example.com.")
SMOKE_PII_EXPECTED = ('Marie Dubois', 'marie.dubois@exemple.fr', 'John Smith',
                      'john.smith@example.com')


def _smoke_pii(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis détection sur un texte connu : des passages DANS le texte, au vocabulaire
    commun, qui couvrent au moins la moitié des données personnelles qu'il contient."""
    import tempfile
    from unittest import mock

    from wama.common.privacy.entities import ENTITY_TYPES
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'detect_entities')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            # CPU, comme les autres smokes : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False), \
                    mock.patch('wama.common.utils.onnx_utils.onnx_providers',
                               lambda *a, **k: ['CPUExecutionProvider']):
                if refused := _load_refusal(backend, model_key):
                    return refused
                found = backend.detect_entities(model_id=model_id_of(model_key),
                                                text=SMOKE_PII_TEXT, language='fr')
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    bad = [f for f in found or [] if not (0 <= f.get('start', -1) < f.get('end', -1)
                                          <= len(SMOKE_PII_TEXT))
           or f.get('entity') not in ENTITY_TYPES]
    if bad:
        return {'ran': True, 'ok': False, 'seconds': seconds,
                'error': f'passages hors du texte ou hors vocabulaire : {bad[:3]}'}
    spans = [SMOKE_PII_TEXT[f['start']:f['end']] for f in found]
    covered = [e for e in SMOKE_PII_EXPECTED if any(e in s or s in e and len(s) > 3
                                                     for s in spans)]
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'found': len(found),
           'covered': covered}
    if len(covered) * 2 < len(SMOKE_PII_EXPECTED):
        out.update(ok=False, error=f'{len(covered)}/{len(SMOKE_PII_EXPECTED)} données '
                                   f'personnelles du texte connu retrouvées')
    return out


def _smoke_language(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis la langue d'un extrait de parole réelle (celui du smoke de PAROLE) : un code
    ISO 639-1, une probabilité dans [0, 1], et la langue que le corpus DÉCLARE quand il en déclare
    une (2026-11-06, contrat `language-identification`)."""
    import tempfile
    from unittest import mock

    from wama.common.utils.audio_decode import decode_window
    clip, _reference = smoke_speech_clip()
    if clip is None:
        return {'ran': False, 'reason': 'aucun corpus de parole versé en médiathèque système '
                                        '(manage.py asr_eval_corpus)'}
    declared = (clip.attributes or {}).get('language')
    declared = declared if isinstance(declared, str) else None
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'identify_language')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            audio, _rate = decode_window(clip.file.path, backend.sample_rate, SMOKE_SPEECH_START,
                                         SMOKE_SPEECH_SECONDS)
            # CPU, comme les autres smokes : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False):
                if refused := _load_refusal(backend, model_key):
                    return refused
                language, probability = backend.identify_language(audio=audio)
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'language': language,
           'probability': probability}
    if not (isinstance(language, str) and len(language) == 2 and 0.0 <= float(probability) <= 1.0):
        out.update(ok=False, error=f'réponse hors contrat : ({language!r}, {probability!r})')
    elif declared and language != declared.split('-')[0].lower():
        out.update(ok=False, error=f'langue « {language} » pour un extrait déclaré « {declared} »')
    return out


def _smoke_end_of_turn(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis l'avis sur un extrait de parole réelle (celui du smoke de PAROLE) : une
    probabilité finie dans [0, 1] (2026-11-08, contrat `end-of-turn`). Le seuil qui en fait un
    verdict n'est pas au contrat : l'essai ne juge pas l'avis, seulement sa forme."""
    import math
    import tempfile
    from unittest import mock

    from wama.common.utils.audio_decode import decode_window
    clip, _reference = smoke_speech_clip()
    if clip is None:
        return {'ran': False, 'reason': 'aucun corpus de parole versé en médiathèque système '
                                        '(manage.py asr_eval_corpus)'}
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'turn_end_probability')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            audio, _rate = decode_window(clip.file.path, backend.sample_rate, SMOKE_SPEECH_START,
                                         SMOKE_SPEECH_SECONDS)
            # CPU, comme les autres smokes : le rôle ne dispute jamais le GPU au worker.
            with mock.patch('torch.cuda.is_available', return_value=False), \
                    mock.patch('wama.common.utils.onnx_utils.onnx_providers',
                               lambda *a, **k: ['CPUExecutionProvider']):
                if refused := _load_refusal(backend, model_key):
                    return refused
                probability = backend.turn_end_probability(audio=audio)
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'probability': probability}
    if not (isinstance(probability, float) and math.isfinite(probability)
            and 0.0 <= probability <= 1.0):
        out.update(ok=False, error=f'réponse hors contrat : {probability!r}')
    return out


def smoke_face_image():
    """Le chemin d'un PORTRAIT de la médiathèque système (`SystemAsset`, type `avatar` — ceux de
    l'avatarizer), ou None si aucun n'est versé : le visage du smoke des REPÈRES."""
    from wama.media_library.models import SystemAsset
    portrait = next((a for a in SystemAsset.objects.filter(asset_type='avatar').order_by('name')
                     if a.file), None)
    return portrait.file.path if portrait else None


def _smoke_face_landmarks(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis les repères d'un portrait et d'une image unie : au moins un visage sur le
    portrait, chacun en (N, 3) dans le cadre de l'image ; aucun sur l'image unie (2026-11-08,
    contrat `face-landmark-detection`)."""
    import tempfile

    import numpy as np
    from PIL import Image
    path = smoke_face_image()
    if path is None:
        return {'ran': False, 'reason': 'aucun portrait versé en médiathèque système (type avatar)'}
    with Image.open(path) as source:
        portrait = np.asarray(source.convert('RGB'))
    blank = np.full_like(portrait, 128)
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'detect_face_landmarks')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            if refused := _load_refusal(backend, model_key):
                return refused
            faces = backend.detect_face_landmarks(image=portrait)
            none = backend.detect_face_landmarks(image=blank)
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    h, w = portrait.shape[:2]
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'faces': len(faces or []),
           'landmarks': [len(f) for f in faces or []]}
    shaped = all(isinstance(f, np.ndarray) and f.ndim == 2 and f.shape[1] == 3 and len(f)
                 for f in faces or [])
    if not isinstance(faces, list) or not shaped:
        out.update(ok=False, error=f'réponse hors contrat : {type(faces).__name__}')
    elif not faces:
        out.update(ok=False, error='aucun visage sur le portrait')
    elif not all((f[:, 0] >= 0).all() and (f[:, 0] <= w).all() and (f[:, 1] >= 0).all()
                 and (f[:, 1] <= h).all() for f in faces):
        out.update(ok=False, error='des repères hors du cadre (coordonnées non ramenées en pixels ?)')
    elif none:
        out.update(ok=False, error=f'{len(none)} visage(s) sur une image unie')
    return out


def _smoke_face_analysis(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis un portrait : une réponse aux clés du contrat, ou None si le modèle n'y voit
    pas de visage — ce qui ne se confond pas avec une erreur (2026-11-09, contrat `face-analysis`)."""
    import tempfile

    import numpy as np
    from PIL import Image
    path = smoke_face_image()
    if path is None:
        return {'ran': False, 'reason': 'aucun portrait versé en médiathèque système (type avatar)'}
    with Image.open(path) as source:
        portrait = np.asarray(source.convert('RGB'))[:, :, ::-1].copy()     # le contrat lit du BGR
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'analyze_face')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            if refused := _load_refusal(backend, model_key):
                return refused
            answer = backend.analyze_face(image=portrait)
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    out = {'ran': True, 'ok': True, 'seconds': round(time.time() - started, 1),
           'attributes': sorted(answer or [])}
    if answer is not None and (not isinstance(answer, dict)
                               or not set(answer) <= {'emotions', 'age', 'gender', 'gender_confidence'}):
        out.update(ok=False, error=f'réponse hors contrat : {answer!r:.120}')
    elif not answer:
        out.update(ok=False, error='aucun attribut lu sur le portrait')
    return out


#: La page que redresse le smoke d'ORIENTATION : des lignes de texte, tournée de ce quart de tour.
SMOKE_ORIENTATION_TURN = 90


def smoke_orientation_page():
    """(page droite, page tournée de `SMOKE_ORIENTATION_TURN`) — des lignes de texte dessinées, la
    forme d'une page de document. Mesuré le 2026-11-07 avec le classifieur de docTR : les quatre
    quarts de tour redressés, confiance ≥ 0,98."""
    from PIL import Image, ImageDraw, ImageFont
    page = Image.new('RGB', (900, 1200), 'white')
    draw = ImageDraw.Draw(page)
    try:
        font = ImageFont.truetype('DejaVuSans.ttf', 36)
    except OSError:
        font = ImageFont.load_default(size=36)
    for i in range(14):
        draw.text((60, 60 + i * 75), f"Ligne {i + 1} : le reader redresse la page.", fill='black',
                  font=font)
    return page, page.rotate(SMOKE_ORIENTATION_TURN, expand=True)


def _smoke_orientation(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis l'angle d'une page de texte tournée d'un quart de tour : un angle du
    contrat (0, 90, 180, 270), une confiance dans [0, 1], et la page REDRESSÉE par cet angle —
    comparée pixel à pixel à la page droite (2026-11-07, contrat `page-orientation`)."""
    import tempfile

    import numpy as np
    upright, turned = smoke_orientation_page()
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'page_orientation')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            if refused := _load_refusal(backend, model_key):
                return refused
            angle, confidence = backend.page_orientation(image=np.asarray(turned))
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'angle': angle, 'confidence': confidence}
    if angle not in (0, 90, 180, 270) or not 0.0 <= float(confidence) <= 1.0:
        out.update(ok=False, error=f'réponse hors contrat : ({angle!r}, {confidence!r})')
        return out
    reference = np.asarray(upright.convert('L'), dtype=np.int16)
    back = np.asarray(turned.rotate(angle, expand=True).convert('L'), dtype=np.int16)
    if back.shape != reference.shape or float(np.abs(back - reference).mean()) >= 1.0:
        out.update(ok=False, error=f'angle {angle}° : la page tournée de {SMOKE_ORIENTATION_TURN}° '
                                   'ne revient pas droite')
    return out


def _smoke_quality_metric(code: str, *, module: str, model_key: str, out_dir: Path) -> dict:
    """Chargement, puis la note d'une image face à ELLE-MÊME et face à une version bruitée : deux
    nombres finis, un sens déclaré du vocabulaire des mesures (`lower` / `higher`), et l'image
    intacte MIEUX notée que la bruitée dans ce sens (2026-11-07, contrat `quality-metric`)."""
    import math
    import tempfile

    import numpy as np
    rng = np.random.default_rng(0)
    reference = rng.integers(0, 255, (128, 128, 3), dtype=np.uint8)
    noisy = np.clip(reference.astype(np.int16) + rng.integers(-60, 60, reference.shape),
                    0, 255).astype(np.uint8)
    started = time.time()
    with tempfile.TemporaryDirectory() as tmp:
        try:
            backend = _proposed_backend(code, module, tmp, 'score')
            if not type(backend).is_available():
                return {'ran': False, 'reason': 'is_available() = False (paquets absents ?)'}
            if refused := _load_refusal(backend, model_key):
                return refused
            same = backend.score(image=reference, reference=reference)
            degraded = backend.score(image=noisy, reference=reference)
            direction = getattr(backend, 'direction', '')
            backend.unload()
        except Exception as e:
            return {'ran': True, 'ok': False, 'error': failure_text(e, module, code),
                    'seconds': round(time.time() - started, 1)}
    seconds = round(time.time() - started, 1)
    out = {'ran': True, 'ok': True, 'seconds': seconds, 'same': same, 'degraded': degraded,
           'direction': direction}
    if direction not in ('lower', 'higher') or not all(
            isinstance(v, float) and math.isfinite(v) for v in (same, degraded)):
        out.update(ok=False, error=f'réponse hors contrat : sens {direction!r}, notes '
                                   f'({same!r}, {degraded!r})')
    elif (same >= degraded) if direction == 'lower' else (same <= degraded):
        out.update(ok=False, error=f"l'image intacte n'est pas mieux notée que la bruitée "
                                   f"({same:.4f} / {degraded:.4f}, sens {direction})")
    return out


#: Un essai par CONTRAT — un contrat sans entrée le dit (`smoke`).
SMOKES = {'ImageGenerationBackend': _smoke_image, 'SpeechToTextBackend': _smoke_speech,
          'ScoreExtractionBackend': _smoke_score, 'PIIDetectionBackend': _smoke_pii,
          'MusicGenerationBackend': _smoke_music,
          'LanguageIdentificationBackend': _smoke_language,
          'EndOfTurnBackend': _smoke_end_of_turn,
          'PageOrientationBackend': _smoke_orientation,
          'FaceLandmarkDetectionBackend': _smoke_face_landmarks,
          'FaceAnalysisBackend': _smoke_face_analysis,
          'QualityMetricBackend': _smoke_quality_metric,
          'AudioEnhancementBackend': _smoke_audio_enhancement,
          'SourceSeparationBackend': _smoke_separation}


# ── Le geste : lister, valider (ÉCRIRE), rejeter ─────────────────────────────────────────────

def proposals_by_recency() -> list:
    """Chaque sortie `backend_*.json` LISIBLE, de la plus récente à la plus ancienne :
    `[(horodatage, fichier, contenu)]`. UN ordre pour toutes les lectures — la file (`pending`),
    la validée d'un modèle (`applied`), celle qui a écrit un module (`route_written`) : celui de
    l'horodatage du nom. Trié par nom de fichier, « la plus récente » dépendait du préfixe, et
    deux formes de nom coexistent (revérification du 2026-12-03)."""
    read = []
    for f in outputs_dir().glob('backend_*.json'):
        try:
            data = json.loads(f.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            read.append((written_at(f.name), f, data))
    read.sort(key=lambda entry: (entry[0], entry[1].name), reverse=True)
    return read


def pending(read=None) -> list:
    """Propositions de backend en attente : `outputs/backend_*.json` au statut PENDING — UNE par
    module, la plus récente. Une proposition redéposée REMPLACE celle qui attendait, comme un
    manifeste redéposé (`proposals.propose`) : le rôle relancé trois fois pour Voice Isolator
    laissait trois propositions du même module à la file, dont deux à l'essai échoué ou au défaut
    connu (2026-12-03).

    Et jamais une proposition plus ANCIENNE que celle qui est validée (Fabien, le même jour : « si
    le dernier backend a été validé, il ne faudrait pas reproposer une proposition plus ancienne »)
    — la bonne validée, celle d'avant, à l'essai échoué, remontait à sa place dans la file.
    `read` : le dossier déjà lu (`proposals_by_recency`), pour qui enchaîne plusieurs lectures."""
    read = proposals_by_recency() if read is None else read
    validated = {}
    for stamp, _f, data in read:
        if data.get('status') == 'APPLIED':
            validated.setdefault(data.get('module'), stamp)
    items, seen = [], set()
    for stamp, f, data in read:
        if data.get('status') == 'PENDING_HUMAN_VALIDATION' and data.get('code'):
            if data.get('module') in seen or stamp < validated.get(data.get('module'), ''):
                continue
            seen.add(data.get('module'))
            items.append({'file': f.name, **{k: data.get(k) for k in (
                'model_key', 'module', 'engine', 'contract', 'checks', 'resolution', 'smoke',
                'model')},
                # Le backend validé que « Valider » REMPLACERAIT (la proposition qui l'a écrit),
                # ou None : la page le dit avant la décision.
                'replaces': route_written(data.get('module') or '', read)})
    return items


_WRITTEN_AT = re.compile(r'_(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}(?:-\d{2})?)(?:_[A-Za-z0-9-]+)?\.json$')


def written_at(name: str) -> str:
    """L'horodatage qu'une sortie de rôle porte dans son nom (`…_2026-12-03_12-17.json`, ou suivi
    d'un suffixe : `…_2026-10-01_05-40_revue.json`), '' sans lui — ce qui ordonne les propositions
    d'un même module, quel que soit leur préfixe (deux formes de nom coexistent pour une même
    famille de clés)."""
    found = _WRITTEN_AT.search(name or '')
    return found.group(1) if found else ''


def applied(model_key: str):
    """La proposition de backend VALIDÉE la plus récente pour `model_key` (son contenu), ou None :
    ce que la route sait du backend qu'elle a écrit — son essai (`smoke`), ses contrôles."""
    for _stamp, _f, data in proposals_by_recency():
        if data.get('status') == 'APPLIED' and data.get('model_key') == model_key:
            return data
    return None


def route_written(module: str, read=None):
    """La proposition VALIDÉE qui a écrit `wama/common/backends/<module>.py` (son nom de fichier),
    ou None — le module n'existe pas, ou personne de la route ne l'a écrit (un backend écrit à la
    main), ou il a été RETOUCHÉ depuis sa validation (son texte n'est plus celui de la proposition).

    C'est ce qui borne le remplacement (2026-12-02, décision de Fabien : « aucune correction
    manuelle […] tu corriges, tu lances et tu supervises ») : la route corrige ce qu'ELLE a écrit —
    le backend validé de Voice Isolator déclarait un nom de distribution, et rien ne permettait de
    le remplacer que de l'éditer à la main, hors de tout contrôle. Un module écrit ou retouché par
    un humain n'est jamais écrasé : la doctrine du 2026-09-29 tient pour lui."""
    target = backends_dir() / f'{module}.py'
    if not module or not target.is_file():
        return None
    try:
        current = target.read_text(encoding='utf-8').replace('\r\n', '\n').strip()
    except OSError:
        return None
    for _stamp, f, data in (proposals_by_recency() if read is None else read):
        if data.get('status') != 'APPLIED' or data.get('module') != module:
            continue
        written = (data.get('code') or '').replace('\r\n', '\n').strip()
        return f.name if written == current else None      # la plus récente fait foi
    return None


def refusals(name: str) -> list:
    """Ce que « Valider » refuserait de ce backend proposé MAINTENANT — les contrôles qu'`apply`
    refait, sans rien écrire (le pendant de `proposals.plan` pour un manifeste, 2026-11-08)."""
    f, data = _load(name)
    module = data.get('module') or ''
    if not MODULE_NAME.match(module):
        return [f'nom de module refusé : {module!r}']
    # Seule une proposition EN ATTENTE se valide (revérification du 2026-12-03) : `apply` ne
    # regardait pas le statut, et une proposition remplacée ou rejetée, nommée par son fichier,
    # repassait par-dessus la validée — les deux gardes ci-dessous ne valaient que pour la file.
    if data.get('status') != 'PENDING_HUMAN_VALIDATION':
        return [f"proposition {data.get('status') or 'sans statut'} : seule une proposition en "
                "attente se valide — relancer le rôle `backend` pour en proposer une autre"]
    read = proposals_by_recency()
    newer = next((item['file'] for item in pending(read) if item.get('module') == module), None)
    if newer and newer != f.name:
        return [f"remplacée par une proposition plus récente du même module : {newer}"]
    in_place = route_written(module, read)
    if in_place and written_at(f.name) < written_at(in_place):
        return [f"plus ancienne que la proposition validée en place ({in_place}) : pour la "
                "remplacer, relancer le rôle `backend`"]
    if refused := trial_refusal(data):
        return [refused]
    if (backends_dir() / f'{module}.py').exists() and in_place is None:
        return [f"{module}.py existe déjà et n'est pas un backend que la route a écrit (ou il a "
                "été retouché depuis sa validation) — jamais écrasé"]
    return check_source(data.get('code') or '', engine=data.get('engine') or '',
                        model_id=model_id_of(data.get('model_key') or ''),
                        contract=tuple(data.get('contract') or DEFAULT_CONTRACT))['errors']


def _load(name: str) -> tuple:
    f = outputs_dir() / Path(name).name          # jamais un chemin hors d'outputs/
    if not f.is_file() or not f.name.startswith('backend_'):
        raise FileNotFoundError(name)
    return f, json.loads(f.read_text(encoding='utf-8'))


def apply(name: str, user=None) -> dict:
    """ÉCRIT le backend validé dans `wama/common/backends/<module>.py` — contrôles REFAITS,
    jamais par-dessus un module écrit ou retouché à la main ; un backend que la route avait
    écrit est remplacé (`route_written`). L'inventaire le découvre seul (AST, `ENGINE`)."""
    f, data = _load(name)
    errors = refusals(name)
    if errors:
        return {'applied': False, 'errors': errors}
    module, code = data['module'], data.get('code') or ''
    target = backends_dir() / f'{module}.py'
    try:
        written = str(target.relative_to(settings.BASE_DIR))
    except ValueError:
        written = str(target)
    # Un backend que la route avait écrit est REMPLACÉ (`route_written`) : la proposition d'avant
    # le dit (`SUPERSEDED`), pour qu'on retrouve ce qui a été servi et quand.
    replaced = route_written(module)
    if replaced:
        try:
            previous_file, previous = _load(replaced)
            previous.update(status='SUPERSEDED', superseded_by=f.name,
                            superseded_at=time.strftime('%Y-%m-%dT%H:%M:%S'))
            previous_file.write_text(json.dumps(previous, ensure_ascii=False, indent=2),
                                     encoding='utf-8')
        except (OSError, ValueError):
            logger.warning("[backend_proposals] proposition remplacée %s non marquée", replaced,
                           exc_info=True)
    target.write_text(code, encoding='utf-8')
    # Ce qui attendait encore pour ce module et que la file ne montre plus (plus ancien que la
    # validée) est MARQUÉ remplacé : en attente sur le disque, invisible et non rejetable depuis la
    # page, il serait resté là pour toujours (revérification du 2026-12-03).
    for stamp, other_file, other in proposals_by_recency():
        if (other_file != f and other.get('module') == module
                and other.get('status') == 'PENDING_HUMAN_VALIDATION'
                and stamp < written_at(f.name)):
            other.update(status='SUPERSEDED', superseded_by=f.name,
                         superseded_at=time.strftime('%Y-%m-%dT%H:%M:%S'))
            try:
                other_file.write_text(json.dumps(other, ensure_ascii=False, indent=2),
                                      encoding='utf-8')
            except OSError:
                logger.warning("[backend_proposals] proposition dépassée %s non marquée",
                               other_file.name, exc_info=True)
    # Le vivier de résolution est mémorisé une minute : le backend écrit doit y entrer TOUT DE
    # SUITE, comme après une installation de librairie.
    from wama.common.backends.manager import invalidate_engine_cache
    invalidate_engine_cache()
    data.update(status='APPLIED', applied_by=getattr(user, 'username', None),
                applied_at=time.strftime('%Y-%m-%dT%H:%M:%S'), written=written)
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    logger.warning("[backend_proposals] %s écrit par %s (proposition %s) — à relire et commiter",
                   target.name, getattr(user, 'username', '?'), f.name)
    return {'applied': True, 'written': data['written'], 'model_key': data.get('model_key') or '',
            'replaced': replaced or '',
            'note': ("ce backend REMPLACE celui de " + replaced + " : relancez les workers et le "
                     "service web, un module déjà importé ne change pas sans relance"
                     if replaced else
                     "rechargez les workers pour qu'ils importent le nouveau backend")}


def reject(name: str, user=None) -> bool:
    f, data = _load(name)
    if data.get('status') != 'PENDING_HUMAN_VALIDATION':
        return False
    data.update(status='REJECTED', rejected_by=getattr(user, 'username', None))
    f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return True
