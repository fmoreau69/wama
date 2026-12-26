"""
Ce qu'une proposition de développement du rôle `task` ÉCRIT dans le dépôt — le PALIER 1 du dev depuis
l'assistant (décision de Fabien, 2026-12-26).

*« Ce que j'imagine, c'est avancer par paliers. Par exemple, commencer par ne permettre du dev depuis
l'assistant qu'en bac à sable, diagnostique + debug, dev prévu dans la route (app, lib, models). Donc du
dev plutôt d'intégration, d'ajouts et de debug. Pas du dev profond de WAMA comme on fait ici. […] Pas de
relecture systématique de Claude. Je le demanderai explicitement en cas de doute. »* Puis, le même jour :
*« je voulais au contraire permettre le débug par wama sans forcément passer par Claude […] on lui permet
de faire les modifications lui-même sur proposition et après explications. »*

Une ZONE par fichier, la même règle pour tous :

- **généré** (`GENERATED`) — personne ne l'écrit à la main : une migration se génère, `staticfiles/`
  est une copie servie, les sorties des rôles sont des traces, le registre des jumelles est écrit par
  `app_sandbox`. Refusé, avec la route à suivre.
- **route** (`ROUTE`) — ce qu'un RÔLE de la route écrit (manifestes, backends) : refusé à la main, le
  rôle se relance (recommandation retenue par Fabien le 2026-12-26).
- **profond** (`DEEP`) — ce qui pose, porte ou déclare les gardes (accords, droits, médias, hooks,
  doctrine, harnais, cette déclaration elle-même). Refusé au palier 1 : c'est le dev profond, celui
  d'une session de développement.
- **bac à sable** — le code d'une JUMELLE déclarée (`wama/<label>/`, registre `wama/sandbox_apps.json`) :
  écrit, l'app d'origine n'est jamais touchée.
- **correctif** — tout le reste : écrit sur proposition, après l'explication et le « oui » de
  l'administrateur ; le débogage de WAMA par WAMA.

Les listes se PRÉCISENT l'une l'autre et s'ÉCHANGENT d'un palier à l'autre (deux listes complémentaires,
décision du 2026-12-25) : le motif le plus précis l'emporte (un chemin exact sur tout motif, puis le motif
le plus long), une égalité va à la zone la plus fermée ; `WRITABLE` sort nommément un fichier d'une zone
refusée. Changer une liste, c'est écrire ce fichier : profond, donc.

Une écriture se PROUVE : une modification de CODE (`.py`, `.js`) vient avec le test qui la tient —
un test modifié ou ajouté dans la même proposition, ou un test EXISTANT que WAMA a vu ROUGE (le défaut
reproduit, `red_labels`) — et les tests à lancer, nommés (`proof_problems`) ; WAMA les lance après
l'application, et l'application s'annule.

Ce qui reste du doute de la règle du 2026-12-25 est une INFORMATION (`guard_notes`) : une ligne changée
qui nomme une garde (un accord, un droit, un effacement, une exécution, ou un nom importé d'un fichier
profond), ou l'en-tête d'un `.md` qui configure le harnais. L'administrateur la lit avant son « oui » ;
la relecture de Claude Code n'a lieu qu'à la demande (`dev_claude_code`).

Ce que la règle NE PEUT PAS : rendre inoffensif un fichier Python d'une zone écrite. Tout code chargé
par WAMA s'exécute avec ses droits ; un détour écrit pour ne nommer aucune garde n'est vu que par
l'administrateur qui lit le diff. Rien n'est commité, l'application s'annule, et les tests se lancent.
`run_task.py` charge ce module SEUL, sans Django ni aucun module d'une zone écrite (sixième relecture à
neuf du 2026-12-25 : un module chargé par `django.setup()` pouvait la remplacer avant qu'elle juge).

Le dialecte des motifs n'est pas celui de `dev_inspect._pattern_hit` (outils de recherche, `*` y
traverse les dossiers) : ici `*` s'arrête au `/` ; et ce module ne dépend d'aucun autre (chargé seul).
"""
from __future__ import annotations

import ast
import collections
import difflib
import functools
import hashlib
import json
import re
from pathlib import Path

#: Jamais écrit par une proposition : la route le produit.
GENERATED = ('**/migrations/**', 'staticfiles/**', 'wama-dev-ai/outputs/**', '.git/**', 'venv_*/**',
             'media/**', 'AI-models/**', 'wama/sandbox_apps.json',
             'logs/**')          # les fiches de tâche y PROUVENT un test rouge (`red_labels`)

#: Écrit par un RÔLE de la route — `{motif: ce qui l'écrit}`.
ROUTE = {
    'manifests/**': ("un rôle de la route l'écrit (`model`, `librarian`, `app`) et « Valider » le pose ; "
                     "un manifeste en place se régénère de son registre (`manifest_export`)"),
    'wama/common/backends/**': "le rôle `backend` l'écrit et « Valider » le pose",
    **dict.fromkeys(('**/requirements*.txt', '**/requirements/**'),
                    "une librairie s'installe par sa route (rôle `librarian`, puis `install_library`)"),
}

#: Le dev PROFOND de WAMA — refusé au palier 1 (une session de développement). Ce qui était relu par
#: Claude du 2026-12-25 au 2026-12-26 (`REVIEWED`), moins le généré.
DEEP = (
    # Qui décide, qui accorde, ce qui protège — et l'outil qui applique.
    'wama-dev-ai/run_task.py', 'wama-dev-ai/role_utils.py', 'wama/common/services/dev_write_rules.py',
    'wama/common/services/pending_actions.py', 'wama/common/services/mcp_external.py',
    'wama/common/services/dev_tools.py', 'wama/common/services/dev_inspect.py',
    'wama/common/utils/media_guard.py', 'wama/common/operations.py', 'wama/common/supervision.py',
    'wama/accounts/permissions.py', 'wama/accounts/models.py', 'wama/accounts/limits.py',
    'wama/accounts/app_access.py', 'wama/accounts/role_requests.py', 'wama/accounts/supervision.py',
    # Ce qui lance, relance, installe ou fait naître (huitième relecture à neuf, 2026-12-26).
    'wama/common/utils/service_supervision.py', 'wama/common/services/dev_routes.py',
    'wama/common/management/commands/app_sandbox.py', 'wama/model_manager/services/model_installer.py',
    'scripts/wama_services.sh', 'start_wama_*.sh', 'gunicorn_conf.py', 'manage.py',
    # Ce qui déclare les gardes : noms risqués d'un programme, réglage « Accords », plancher, rôles.
    'wama/common/external_sources.py', 'wama/assistant/params.py', 'wama/settings.py',
    'wama/common/manifests/codegen/source_safety.py', 'wama/common/services/development_models.py',
    # Ce qui fabrique ce qu'elles lisent, ce qui les pose, et les tests qui les tiennent.
    'wama/common/services/mcp_client.py', 'wama/common/services/mcp_server.py',
    'wama/common/services/backend_proposals.py', 'wama/common/supervision_builtin.py',
    'wama/common/prompt_skills/assistant-dev.md', 'wama-dev-ai/prompts/task.txt',
    'wama/common/apps.py', 'wama/common/runners.py', 'wama/common/sandbox.py',
    'wama/__init__.py', 'wama/common/__init__.py', 'wama/common/services/__init__.py',
    'wama/common/utils/__init__.py', 'wama/accounts/__init__.py',
    'wama/common/tests/tests_mcp_client.py', 'wama/common/tests/tests_dev_ai_task_role.py',
    # Ce qui exécute sans accord, ce qui filtre l'accès, la confidentialité, les secrets, l'isolation
    # des tests — et les gardes qui tiennent la route d'installation, les médias, le cache, la langue.
    'wama/common/services/claude_code.py', 'wama/common/program_scripts/**',
    'wama/common/utils/tool_declarations.py', 'wama/accounts/middleware.py', 'wama/accounts/api_keys.py',
    'wama/common/privacy/**', 'wama/model_manager/services/cloud_models.py',
    'wama/common/utils/url_guard.py', 'wama/common/utils/secret_crypto.py',
    'wama/common/services/runtime_side.py', 'wama/common/services/child_boot/**',
    '.gitleaks.toml', 'scripts/fetch_security_tools.py',
    'wama/common/management/commands/check_secret_leaks.py',
    'wama/common/management/commands/check_identifier_language.py',
    'wama/common/tests/tests_install_route.py', 'wama/common/tests/tests_media_tests_hygiene.py',
    'wama/common/tests/tests_hf_cache_routing.py', 'wama/common/tests/tests_identifier_language.py',
    'wama/common/tests/tests_claude_subscription.py', 'wama/common/tests/tests_tool_access.py',
    'wama/common/tests/tests_tool_api_coverage.py', 'wama/common/tests/tests_operations.py',
    'wama/common/tests/tests_mcp_dev_tools.py', 'wama/common/tests/tests_tool_effects.py',
    'wama/common/tests/tests_supervision.py', 'wama/common/tests/tests_dev_inspect.py',
    'wama/common/tests/tests_dev_job_follow_up.py',
    # Le harnais des agents (skills compris), les hooks de git, les correctifs de venv, la doctrine.
    '.claude/**', 'scripts/git-hooks/**', 'scripts/git-hooks-read-only/**', 'patches/**', 'AGENTS.md', 'CLAUDE.md',
)

#: Sorti NOMMÉMENT d'une zone refusée : un correctif. Vide au palier 1 — la liste qui s'échange.
WRITABLE = ()

#: Une ligne AJOUTÉE ou RETIRÉE qui nomme l'un d'eux se SIGNALE à l'administrateur, quel que soit le
#: fichier — en plus des noms DÉRIVÉS des imports d'un fichier profond (`guard_names_of`). Les espaces
#: autour de `=` et `.` ne comptent pas (`shell = True`).
GUARD_NAMES = ('approved', 'approval_reasons', 'code_risks', 'approvals_mode', '_unconfirmed', 'confirm',
               'is_admin_tier', 'account_tier', 'media_guard', 'rmtree', 'MEDIA_ROOT', 'shell=True',
               'os.system', 'os.popen', 'subprocess', 'exec', 'eval', '__import__', 'importlib',
               'sys.modules', 'tool_accessible', 'tool_effect', 'held_args', 'takes_confirm', 'model_call',
               'privacy_gate', 'cloud_refusal', 'subscription_allowed', 'login_required',
               # Septième relecture à neuf (2026-12-26) : ce qui EFFACE n'était pas nommé.
               'unlink', 'os.remove', 'rmdir', 'delete',
               # Huitième : ce qui FERME une vue ou une card n'était pas nommé.
               'admin_only', 'require_POST', 'is_staff', 'is_superuser', 'card_readable', 'user=request.user',
               'GENERATED', 'ROUTE', 'DEEP', 'WRITABLE', 'GUARD_NAMES')

#: Noms qui, précédés d'un point, sont la méthode d'un OBJET et non la fonction intégrée :
#: `model.eval()` (torch) n'exécute aucun texte (septième relecture à neuf).
METHOD_LOOKALIKES = frozenset({'eval', 'exec'})

#: Gestes ordinaires d'une page, pas des gardes du serveur (`formData.delete(…)`, `confirm(…)`).
JS_ORDINARY = frozenset({'delete', 'confirm'})

#: Un label de test que WAMA sait lancer — le motif de l'opération `tests` (`common/operations.py`),
#: recopié parce que ce module se charge SEUL ; `tests_dev_ai_task_role` exige qu'ils restent égaux.
TEST_LABEL = r'^(wama|wama_lab|wama_data)(\.\w+)+$'

#: Ce qui est du CODE : une modification vient avec son test.
CODE_SUFFIXES = ('.py', '.js')

#: Une jumelle du bac à sable — le motif de `common/sandbox.LABEL_RE`, recopié pour la même raison.
SANDBOX_LABEL = re.compile(r'^[a-z_]+_\d{2}$')


@functools.lru_cache(maxsize=None)
def _regex(pattern: str):
    """Un motif de chemin : `**` traverse les dossiers, `*` non ; casse ignorée (le disque du dépôt,
    NTFS, ne la distingue pas — `WAMA/Settings.py` y est `wama/settings.py`)."""
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith('**/', i):
            out.append('(?:.*/)?')
            i += 3
        elif pattern.startswith('**', i):
            out.append('.*')
            i += 2
        elif pattern[i] == '*':
            out.append('[^/]*')
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile('^' + ''.join(out) + '$', re.I)


def _specificity(pattern: str) -> tuple:
    """Un chemin exact passe avant tout motif ; puis le motif aux plus de caractères écrits."""
    return ('*' not in pattern, len(pattern.replace('*', '')))


def sandbox_labels(root: Path | None) -> set:
    """Les jumelles DÉCLARÉES au registre du bac à sable de l'arbre `root` (vide sans arbre ni registre).
    Lu ici, pas par `common/sandbox` : ce module se charge seul."""
    if root is None:
        return set()
    try:
        entries = json.loads((Path(root) / 'wama' / 'sandbox_apps.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return set()
    return {str(e.get('label')) for e in entries if isinstance(e, dict)
            and SANDBOX_LABEL.match(str(e.get('label') or ''))} if isinstance(entries, list) else set()


#: L'ordre des zones à égalité de précision : la plus fermée l'emporte.
_CLOSED_FIRST = ('deep', 'route', 'fix')


def rule_for(path: str, root: Path | None = None) -> str:
    """La zone de `path` (relatif au dépôt, canonique) : `'generated'`, `'route'`, `'deep'`,
    `'sandbox'` ou `'fix'` — `root`, l'arbre où l'on écrit, dit les jumelles déclarées."""
    path = (path or '').replace('\\', '/')
    if any(_regex(p).match(path) for p in GENERATED):
        return 'generated'
    parts = path.split('/')
    if len(parts) > 2 and parts[0] == 'wama' and parts[1] in sandbox_labels(root):
        return 'sandbox'
    matched = [(_specificity(p), zone) for zone, patterns in (('deep', DEEP), ('route', tuple(ROUTE)),
                                                              ('fix', WRITABLE))
               for p in patterns if _regex(p).match(path)]
    if not matched:
        return 'fix'
    best = max(key for key, _ in matched)
    return next(zone for zone in _CLOSED_FIRST if (best, zone) in matched)


def refusal(path: str, root: Path | None = None) -> str:
    """Pourquoi `path` ne s'écrit pas par proposition — '' quand il s'écrit."""
    zone = rule_for(path, root)
    if zone == 'generated':
        return (f"{path} est généré — il ne s'écrit pas par proposition, la route le produit (une "
                "migration se génère, `staticfiles/` se recopie de la source)")
    if zone == 'route':
        pattern = max((p for p in ROUTE if _regex(p).match(path)), key=_specificity)
        return f"{path} appartient à la route : {ROUTE[pattern]}"
    if zone == 'deep':
        return (f"{path} est du dev PROFOND de WAMA (gardes, harnais, doctrine) — fermé au dev depuis "
                "l'assistant au palier 1 : une session de développement s'en charge")
    return ''


def is_test_file(path: str) -> bool:
    """Un fichier de tests Python de WAMA — la règle de `common/sandbox.is_test_module`, recopiée parce
    que ce module se charge SEUL ; `tests_dev_ai_task_role` exige qu'elles restent d'accord."""
    *folders, name = path.replace('\\', '/').split('/')
    return name.endswith('.py') and ('tests' in folders or name == 'tests.py'
                                     or name.startswith(('tests_', 'test_')))


def _module_of(path: str) -> str:
    """`wama/x/tests/tests_y.py` → `wama.x.tests.tests_y`."""
    return path.replace('\\', '/')[:-len('.py')].replace('/', '.')


def _label_exists(label: str, root: Path, changes: dict) -> bool:
    """Le label désigne-t-il un paquet, un module de TESTS, ou une classe ou une méthode de ce module — tel
    que la proposition le laisse ? Un nom sous un PAQUET qui n'en est pas un module n'existe pas
    (`wama/__init__.py` ferait passer `wama.n_importe_quoi`), ni un nom que le module n'écrit nulle part ;
    une méthode absente du module n'est admise que d'une classe qui peut en HÉRITER (une base autre que
    les `TestCase`)."""
    parts = label.split('.')
    for end in range(len(parts), 0, -1):
        base = Path(root, *parts[:end])
        rel = '/'.join(parts[:end]) + '.py'
        if rel in changes or base.with_suffix('.py').is_file():
            text = changes[rel][1] if rel in changes else base.with_suffix('.py').read_text(encoding='utf-8')
            names = parts[end:]
            if not is_test_file(rel) or len(names) > 2:
                return False
            if names and not re.search(rf'\b{re.escape(names[0])}\b', text):
                return False
            if len(names) < 2 or re.search(rf'\bdef {re.escape(names[1])}\b', text):
                return True
            bases = re.search(rf'^class {re.escape(names[0])}\(([^)]*)\)', text, re.M)
            return bases is None or any(not base.strip().endswith('TestCase')
                                        for base in bases.group(1).split(',') if base.strip())
        if end == len(parts) and (base / '__init__.py').is_file():
            return True
    return False


def _covers(label: str, other: str) -> bool:
    """Lancer `label` lance-t-il `other`, ou une partie de `other` ?"""
    return label == other or other.startswith(label + '.') or label.startswith(other + '.')


def _does_something(node) -> bool:
    """Une instruction qui compte : ni `pass`, ni une docstring, ni un `…`, ni l'en-tête d'une fonction ou
    d'une classe sans base (une coquille ne joue rien)."""
    if isinstance(node, (ast.Pass, ast.FunctionDef, ast.AsyncFunctionDef)):
        return False
    if isinstance(node, ast.ClassDef):
        return bool(node.bases)
    return isinstance(node, ast.stmt) and not (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant))


def _statements(text: str | None) -> collections.Counter:
    """Les instructions de `text`, chacune sans son corps : ce qu'un test FAIT."""
    def shown(value):
        return [ast.dump(v) if isinstance(v, ast.AST) else v
                for v in (value if isinstance(value, list) else [value])]
    return collections.Counter(
        repr([type(node).__name__, *((name, shown(value)) for name, value in ast.iter_fields(node)
                                     if name not in ('body', 'orelse', 'finalbody', 'handlers', 'cases'))])
        for node in ast.walk(ast.parse(text or '')) if _does_something(node))


def _adds_test(before: str | None, after: str) -> bool:
    """Le fichier de tests fait-il quelque chose de PLUS ? Un commentaire ajouté, un test retiré ou vidé ne
    prouvent rien (neuvième relecture à neuf, 2026-12-26 : `def test_x` remplacé par `pass` suffisait)."""
    try:
        return bool(_statements(after) - _statements(before))
    except (SyntaxError, ValueError):
        return True             # illisible : `run_task.syntax_error` le refuse déjà, avec sa raison


def _live_tests(text: str | None) -> set:
    """Les tests de `text` qui font quelque chose et que rien ne saute : `Classe.test_x`."""
    try:
        tree = ast.parse(text or '')
    except (SyntaxError, ValueError):
        return set()
    return {f'{owner.name}.{node.name}' for owner in ast.walk(tree) if isinstance(owner, ast.ClassDef)
            for node in owner.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and node.name.startswith('test') and any(_does_something(n) for n in ast.walk(node))
            and not any('skip' in ast.dump(d) for d in (*node.decorator_list, *owner.decorator_list))}


def lost_tests(before: str | None, after: str) -> list:
    """Les tests que la proposition retire, vide ou fait sauter — l'administrateur les lit."""
    return sorted(_live_tests(before) - _live_tests(after))


#: Un test rouge de WAMA, nommé par le bilan de Django (`FAIL: test_x (wama.a.tests.T.test_x)`).
_RED_NAME = re.compile(r'^(?:ERROR|FAIL): \S+ \(((?:wama|wama_lab|wama_data)\.[\w.]+)\)', re.M)


def parse_test_run(output: str) -> dict:
    """{ran, failures, errors, skipped} lus dans la sortie de `manage.py test`. `ran` vaut None
    quand rien n'a tourné : le code de sortie de `manage.py test` ne le dit pas (il sort à 0
    sans rien lancer), seule la ligne « Ran N tests » le dit."""
    m = re.search(r'^Ran (\d+) tests? in ', output or '', re.M)
    out = {'ran': int(m.group(1)) if m else None, 'failures': 0, 'errors': 0, 'skipped': 0}
    status = re.search(r'^(?:OK|FAILED)(?: \((.*?)\))?\s*$', output or '', re.M)
    if status and status.group(1):
        for key, n in re.findall(r'(failures|errors|skipped)=(\d+)', status.group(1)):
            out[key] = int(n)
    return out


def test_verdict(log: str, returncode) -> str:
    """Ce que dit le journal d'une suite : `'red'`, `'green'`, ou `'unplayed'` — le lanceur s'est arrêté avant
    les tests (base prise, contrôle de Django), ou n'en a joué aucun. Le code de retour seul rendait
    « VERTS » une suite de zéro test et « ROUGES » une base occupée (neuvième relecture à neuf)."""
    if re.search(r'^FAILED \(', log, re.M):
        return 'red'
    run = parse_test_run(log)
    return 'green' if str(returncode).strip() == '0' and (run['ran'] or 0) > run['skipped'] else 'unplayed'


#: Un rouge plus ancien ne reproduit plus rien : le code a pu bouger.
RED_WITHIN_S = 24 * 3600


def red_labels(jobs: Path, now: float) -> set:
    """Les TESTS que l'opération `tests` de WAMA a vus rouges depuis `RED_WITHIN_S` — la preuve qu'un
    défaut est reproduit par un test existant. Lus par leur nom dans le journal de la tâche, jamais du
    label demandé : `a.tests b.tests` dont seul `a` échoue comptait `b` rouge (neuvième relecture à neuf,
    2026-12-26). Un lancement qui n'a pas joué ses tests ne dit rien ; le DERNIER verdict compte — ce
    qu'une suite plus récente a rejoué sans le nommer n'est plus rouge."""
    seen = set()
    for card in sorted(Path(jobs).glob('*.json')):
        code = card.with_suffix('.rc')
        try:
            if now - code.stat().st_mtime > RED_WITHIN_S:
                continue
            state = json.loads(card.read_text(encoding='utf-8'))
            if state.get('tool') != 'operation:tests':
                continue
            text = card.with_suffix('.log').read_text(encoding='utf-8', errors='replace')
        except (OSError, ValueError):
            continue
        if test_verdict(text, code.read_text(encoding='utf-8')) == 'unplayed':
            continue
        labels = [str(word) for word in state.get('command') or [] if re.match(TEST_LABEL, str(word))]
        seen = {test for test in seen if not any(_covers(label, test) for label in labels)}
        seen |= set(_RED_NAME.findall(text))
    return seen


def proof_problems(changes: dict, labels, root: Path, red=()) -> list:
    """Ce qui manque pour que la proposition se PROUVE — `[]` quand rien ne manque. Une modification de
    code vient avec un test qui change dans la même proposition, ou avec un test existant vu ROUGE
    (`red` : `red_labels`), et les labels des tests à lancer, couvrant les fichiers de test modifiés ; un
    label se lance par l'opération `tests` (module, classe ou méthode)."""
    labels = [str(label).strip() for label in (labels or []) if str(label).strip()]
    problems = [f"test {label!r} : ce n'est pas un module, une classe ni une méthode de tests que WAMA sait lancer"
                for label in labels if not re.match(TEST_LABEL, label) or not _label_exists(label, root, changes)]
    code = [p for p in changes if p.endswith(CODE_SUFFIXES) and not is_test_file(p)]
    tests = [p for p in changes if is_test_file(p)]
    proving = [p for p in tests if _adds_test(*changes[p])]
    if code and not proving and not any(_covers(label, seen) for label in labels for seen in red):
        problems.append("une modification de code sans test : étendre ou ajouter le test qui la tient, dans "
                        "un fichier de tests montré — ou nommer un test existant que WAMA a vu rouge "
                        f"(opération `tests`) depuis 24 h ({', '.join(code)})")
    if (code or tests) and not labels:
        problems.append("aucun test à lancer : nommer dans `tests` le module ou la classe qui la prouve")
    for path in tests:
        module = _module_of(path)
        if labels and not any(_covers(label, module) for label in labels):
            problems.append(f"{path} est modifié mais aucun test nommé ne le lance")
    return problems


def _names_regex(names):
    """Les noms `names`, entiers — une lettre ou un chiffre voisin les coupe, pas un `_` : `subprocess`
    se lit dans `asyncio.create_subprocess_exec` (sixième relecture à neuf)."""
    ordered = sorted(set(names), key=len, reverse=True)
    return re.compile(r'(?<![A-Za-z0-9])(' + '|'.join(re.escape(n) for n in ordered) + r')(?![A-Za-z0-9])')


_NAMES = _names_regex(GUARD_NAMES)
_SPACED = re.compile(r'\s*([=.])\s*')


def _module_paths(module: str) -> list:
    """Les fichiers que le module pointé `module` peut désigner, relatifs au dépôt."""
    base = module.replace('.', '/')
    return [f'{base}.py', f'{base}/__init__.py']


def _resolve(path: str, node, root: Path | None) -> list:
    """`[(nom lié, fichier visé)]` pour l'import `node` du fichier `path` : le module, ou le sous-module
    quand le nom importé en est un (`from wama.common.services import dev_write_rules`)."""
    folder = str(Path(path).parent).replace('\\', '/')
    bound = []
    if isinstance(node, ast.Import):
        for a in node.names:
            if a.asname or '.' not in a.name:
                bound += [(a.asname or a.name, p) for p in _module_paths(a.name)]
            else:
                # `import wama.common.services.dev_write_rules` lie `wama`, mais l'usage nomme le module
                # entier : c'est son DERNIER nom qui se lit sur les lignes, pas la racine du paquet.
                bound += [(a.name.split('.')[-1], p) for p in _module_paths(a.name)]
        return bound
    package = node.module or ''
    if node.level:
        parts = folder.split('/') if folder not in ('', '.') else []
        parts = parts[:len(parts) - (node.level - 1)] if node.level > 1 else parts
        package = '.'.join([*parts, *(package.split('.') if package else [])])
    for a in node.names:
        name = a.asname or a.name
        sub = _module_paths(f'{package}.{a.name}')
        if root is None:
            bound += [(name, p) for p in (*sub, *_module_paths(package))]
        else:
            sub = [p for p in sub if (root / p).is_file()]
            bound += [(name, p) for p in (sub or _module_paths(package))]
    # Un module à côté du fichier (`from role_utils import …` dans `wama-dev-ai/`).
    if not node.level and node.module and folder not in ('', '.'):
        bound += [(a.asname or a.name, p) for a in node.names
                  for p in _module_paths(f"{folder.replace('/', '.')}.{node.module}")]
    return bound


def guard_names_of(path: str, text: str, root: Path | None = None) -> set:
    """Les noms que le fichier `path` lie à un fichier PROFOND — les noms qu'il en importe et le module
    lui-même, sous leurs alias. Dérivés de `DEEP` : un fichier qui y entre fait suivre ses noms dans tout
    fichier qui les importe. Un fichier qui ne se lit pas (Python seul) n'en rend aucun."""
    if not path.endswith('.py'):
        return set()
    try:
        tree = ast.parse(text or '')
    except (SyntaxError, ValueError):
        return set()
    return {name for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
            for name, target in _resolve(path, node, root)
            if name != '*' and rule_for(target) == 'deep'}


def _front_matter(text: str) -> str:
    """L'en-tête `---`…`---` d'un `.md`, '' s'il n'en a pas."""
    match = re.match(r'---\r?\n.*?\r?\n---\s*(?:\n|$)', text or '', re.S)
    return match.group(0) if match else ''


def _named(pattern, line: str) -> list:
    """Les noms de `pattern` sur `line` — sauf `eval`/`exec` appelés comme méthode d'un objet."""
    return [m.group(1) for m in pattern.finditer(line)
            if not (m.group(1) in METHOD_LOOKALIKES and line[:m.start()].rstrip().endswith('.'))]


def guard_notes(changes: dict, root: Path | None = None) -> list:
    """Ce que l'administrateur lit avant son « oui » : les lignes changées qui nomment une garde, et
    l'en-tête d'un `.md` qui change. Une INFORMATION, jamais un refus (décision du 2026-12-26).
    `changes` : `{chemin: (avant, après)}`, les textes ENTIERS (`run_task.check_edits`) — les lignes
    changées se lisent de leur comparaison, jamais en relisant le texte d'un diff (une ligne retirée
    `-- confirm…` y passait pour un en-tête, sixième relecture)."""
    found, named = [], []
    for path, (before, after) in changes.items():
        before = before or ''            # un fichier de tests que la proposition crée
        derived = guard_names_of(path, before, root) | guard_names_of(path, after, root)
        pattern = _names_regex([*GUARD_NAMES, *derived])
        ordinary = JS_ORDINARY if path.endswith('.js') else frozenset()
        # Les deux lignes d'en-tête du diff d'UN fichier se sautent par leur RANG, jamais par leur forme.
        changed = [line[1:] for line in list(difflib.unified_diff(before.splitlines(), after.splitlines(),
                                                                  lineterm='', n=0))[2:]
                   if line[:1] in '+-']
        for line in changed:
            named += [name for name in _named(pattern, line) + _named(_NAMES, _SPACED.sub(r'\1', line))
                      if name not in ordinary]
        if is_test_file(path):
            found += [f"le test {name} de {path} est retiré, vidé ou sauté" for name in lost_tests(before, after)]
        if path.lower().endswith('.md') and _front_matter(before) != _front_matter(after):
            found.append(f"l'en-tête de {path} change (il configure le harnais : outils, hooks)")
    found += [f"une ligne changée nomme {name}" for name in dict.fromkeys(named)]
    return found


def change_digest(diff: str) -> str:
    """L'empreinte de ce que le diff CHANGE — ses lignes, sans les numéros des en-têtes `@@` : un fichier
    qui a bougé AILLEURS ne change pas ce que l'administrateur a accepté ; un changement différent, si."""
    kept = [line for line in (diff or '').splitlines() if not line.startswith('@@')]
    return hashlib.sha256('\n'.join(kept).encode('utf-8')).hexdigest()
