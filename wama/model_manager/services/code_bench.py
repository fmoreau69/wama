"""
La mesure interne du CODE des modèles de langue (M7, `WAMA_QUALITE §10.13`) — des correctifs de
WAMA REJOUÉS dans un arbre JETABLE.

Décision de Fabien, 2026-12-21 : « ok pour M7 en copie jetable, lance la mesure du code » ; et sur la
contamination : la date de chaque tâche est gardée, une tâche d'avant la sortie d'un modèle se lit à
part (le dépôt est public, « quasi inconnu » — réserve gardée parce qu'elle ne coûte rien).

Une TÂCHE = un correctif de l'historique qui touche UN fichier de tests et un ou deux fichiers de code
(`candidate_tasks`). Elle se joue ainsi, chaque fois dans un arbre neuf (`DisposableTree`) :
  1. l'arbre au PARENT du correctif, le fichier de tests du correctif posé dessus ;
  2. la garde (ce module de tests) doit y être ROUGE — sinon la tâche n'en est pas une ;
  3. le VRAI correctif posé, elle doit être VERTE — sinon la tâche n'est pas jouable ici
     (`validate_task` ; une tâche validée entre dans la référence, `build_reference`) ;
  4. un modèle reçoit la sortie rouge, le fichier de tests et le code, et propose des édits par le
     rôle `task` de wama-dev-ai (`run_task.py --write --root <arbre>`) ; ses édits s'appliquent DANS
     l'arbre jetable (`--apply --root`), le fichier de tests est reposé tel quel (une proposition qui
     le modifie n'y gagne rien), et la garde est rejouée : verte = réussie (`attempt_task`).
Le dépôt n'est jamais touché ; l'arbre est retiré après chaque passage, du côté qui l'a créé.

La base de test de l'arbre se construit des MODÈLES du commit rejoué, sans migrations
(`TEST['MIGRATE'] = False`) : les migrations ne sont pas versionnées (`AGENTS.md`, discipline git) et
celles du disque sont plus récentes que l'arbre. Une base à part (`TEST_DATABASE`), copiée d'un
gabarit qui porte les extensions (`vector`, `pg_trgm`) — jamais la base de test partagée.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import List, Optional

logger = logging.getLogger(__name__)

CODE_FIX_TASK = 'code-fix'
CODE_FIX_PROTOCOL = 'guard_fix_v1'
CODE_FIX_OBJECT = 'CodeFixBench'
CODE_FIX_METRIC = 'code_fix_failed'
#: Le nom du banc (dossier `benchmarks/<nom>` du partage des jeux, `bench.benchmark_reference`).
CODE_FIX_BENCHMARK = 'code_wama_fixes_v1'
#: L'unité du temps appris : une tâche.
TASK_UNIT = 'task'
#: La famille de la mesure (`internal_quality.FAMILIES_KEY`) : le tirage d'un rôle de développement
#: la lit (`select_model(benchmark_family='coding')`), pas celui d'une conversation.
CODE_FAMILY = 'coding'

#: Ce qu'une tâche peut toucher : un fichier de tests, un ou deux fichiers de code Python, des docs.
TEST_FILE = re.compile(r'(^|/)tests?(_[^/]*)?\.py$|(^|/)tests/[^/]*\.py$')
MAX_CODE_FILES = 2
HISTORY_DAYS = 120
#: Un correctif se reconnaît à son message (`fix(...)`, la convention du dépôt).
FIX_SUBJECT = re.compile(r'^fix\b', re.I)

#: Ce que le modèle voit d'un fichier trop long : les lignes autour de ce que le correctif a changé.
WINDOW_LINES = 120
MAX_SHOWN_CHARS = 55000
#: La sortie rouge donnée au modèle : la fin, là où vit l'assertion.
FAILURE_TAIL_CHARS = 6000

TEST_TIMEOUT_S = 1200
#: Le début de la sortie d'une garde arrêtée à son délai (`run_guard`).
TIMEOUT_MARK = 'délai de'
ROLE_TIMEOUT_S = 2400
#: Le préfixe des bases de test des arbres (`tree_database`).
TEST_DATABASE = 'test_wama_code_bench'
TEMPLATE_DATABASE = 'wama_code_bench_template'
TEMPLATE_EXTENSIONS = ('vector', 'pg_trgm')
SETTINGS_MODULE = 'wama.settings_code_bench'

#: Les passages déjà joués, `{tâche: {modèle: résultat}}` — un passage ne se refait pas pour ranger.
def attempts_path() -> Path:
    from django.conf import settings
    p = Path(settings.BASE_DIR) / 'logs' / 'code_bench' / 'attempts.json'
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def repo_root() -> Path:
    from django.conf import settings
    return Path(settings.BASE_DIR)


def _git(*args, cwd=None, check=True) -> str:
    env = {k: v for k, v in os.environ.items() if k not in ('GIT_DIR', 'GIT_WORK_TREE')}
    out = subprocess.run(['git', '-C', str(cwd or repo_root()), *args], capture_output=True,
                         text=True, env=env)
    if check and out.returncode:
        raise RuntimeError(f"git {' '.join(args)} : {out.stderr.strip()[:500]}")
    return out.stdout


# ── 1. Les tâches, lues dans l'historique ─────────────────────────────────────────────────────

def candidate_tasks(days: int = HISTORY_DAYS, until: str = 'HEAD') -> List[dict]:
    """Les correctifs des `days` derniers jours qui touchent UN fichier de tests (modifié ou ajouté) et
    un ou deux fichiers de code Python MODIFIÉS, rien d'autre que des `.md` — `[{id, sha, parent, date,
    subject, test, code, lines}]`, du plus récent au plus ancien."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%Y-%m-%d')
    log = _git('log', until, '--no-merges', f'--since={since}', '--format=@@%H|%P|%cI|%s',
               '--numstat', '--diff-filter=AMD', '--no-renames')
    tasks, current = [], None
    for line in log.splitlines() + ['@@']:
        if line.startswith('@@'):
            if current:
                task = _as_task(current)
                if task:
                    tasks.append(task)
            parts = line[2:].split('|', 3)
            current = ({'sha': parts[0], 'parents': parts[1].split(), 'date': parts[2],
                        'subject': parts[3], 'files': []} if len(parts) == 4 else None)
        elif current is not None and line.strip():
            added, removed, path = line.split('\t', 2)
            current['files'].append((path, added, removed))
    return tasks


def _as_task(commit: dict) -> Optional[dict]:
    if not FIX_SUBJECT.match(commit['subject']) or len(commit['parents']) != 1:
        return None
    tests = [p for p, _a, _r in commit['files'] if p.endswith('.py') and TEST_FILE.search(p)]
    code = [(p, a, r) for p, a, r in commit['files']
            if p.endswith('.py') and not TEST_FILE.search(p) and '/migrations/' not in p]
    others = [p for p, _a, _r in commit['files'] if not p.endswith(('.py', '.md'))]
    if len(tests) != 1 or not 1 <= len(code) <= MAX_CODE_FILES or others:
        return None
    if any(a == '-' for _p, a, _r in code):
        return None     # binaire
    # Un fichier de code ajouté ou retiré n'est pas une correction qu'un modèle peut proposer par édits.
    status = _git('diff', '--name-status', '--no-renames', commit['parents'][0], commit['sha'],
                  '--', *(p for p, _a, _r in code))
    if any(not line.startswith('M') for line in status.splitlines() if line.strip()):
        return None
    return {'id': commit['sha'][:12], 'sha': commit['sha'], 'parent': commit['parents'][0],
            'date': commit['date'], 'subject': commit['subject'], 'test': tests[0],
            'code': [p for p, _a, _r in code],
            'lines': sum(int(a) + int(r) for _p, a, r in code)}


def guard_label(path: str) -> str:
    """Le module de tests d'un chemin (`wama/x/tests/tests_y.py` → `wama.x.tests.tests_y`)."""
    return path[:-3].replace('/', '.')


# ── 2. L'arbre jetable ─────────────────────────────────────────────────────────────────────────

def tree_database(name: str) -> str:
    """La base de test d'UN arbre (deux passages en parallèle ne partagent pas la leur)."""
    import hashlib
    return f"{TEST_DATABASE}_{hashlib.sha256(name.encode('utf-8')).hexdigest()[:10]}"


def _tree_settings(database: str) -> str:
    """Les réglages d'un arbre : ceux du commit rejoué, la base de test à part, et — quel que soit
    l'âge du commit — les envois de tâches et le cache EN MÉMOIRE du processus. Avant le 2026-09-29
    (`02e7b540d`, `common/services/runtime_side.py`), un test lancé sous WSL envoyait ses tâches aux
    workers de production et vidait leur cache ; un commit d'avant rejoué ici l'aurait refait
    (revérification du 2026-12-21). Les valeurs sont celles que les réglages d'aujourd'hui posent hors
    du côté autorisé (`settings.py`, `WAMA_TASKS_DISPATCHED`)."""
    return (
        '"""Réglages d\'un arbre JETABLE de la mesure interne du code (M7, `model_manager/services/'
        'code_bench.py`) : la base de test se construit des modèles de ce commit, sans migrations ; '
        'tâches et cache en mémoire, jamais ceux de la production."""\n'
        'from wama.settings import *  # noqa: F401,F403\n'
        'from wama.settings import DATABASES\n\n'
        "DATABASES['default']['TEST'] = {**(DATABASES['default'].get('TEST') or {}),\n"
        f"                               'NAME': {database!r}, 'MIGRATE': False,\n"
        f"                               'TEMPLATE': {TEMPLATE_DATABASE!r}}}\n"
        "CELERY_BROKER_URL = 'memory://'\n"
        "CELERY_RESULT_BACKEND = 'cache+memory://'\n"
        "CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache'}}\n")


#: Ce que l'arbre ne reçoit pas du `.env` : les clés des fournisseurs et des services (le code qu'un
#: modèle propose s'y exécute ; les tests n'en ont pas l'usage — une garde qui en dépendrait n'est pas
#: jouable, et le dit à la validation).
SECRET_ENV = re.compile(r'^\s*(export\s+)?[A-Z0-9_]*(API_KEY|_TOKEN|WEBHOOK|_SECRET(?!_KEY\b)|(?<!_DB)_PASSWORD)[A-Z0-9_]*\s*=')


def tree_env_file(text: str) -> str:
    """Le `.env` de l'arbre : celui du dépôt sans ses clés de fournisseurs (`SECRET_ENV`)."""
    return ''.join(line for line in text.splitlines(keepends=True) if not SECRET_ENV.match(line))


def ensure_template_database(database: str) -> None:
    """Le gabarit de la base de test des arbres (extensions posées une fois) ; la base de test d'un
    passage précédent retirée — une base à nous, jamais la base de test partagée."""
    from django.db import connection
    with connection.cursor() as c:
        c.execute('SELECT 1 FROM pg_database WHERE datname = %s', [TEMPLATE_DATABASE])
        if not c.fetchone():
            c.execute(f'CREATE DATABASE "{TEMPLATE_DATABASE}"')
            from django.conf import settings
            import psycopg
            db = settings.DATABASES['default']
            with psycopg.connect(dbname=TEMPLATE_DATABASE, user=db['USER'], password=db['PASSWORD'],
                                 host=db['HOST'], port=db.get('PORT') or 5432, autocommit=True) as t:
                for ext in TEMPLATE_EXTENSIONS:
                    t.execute(f'CREATE EXTENSION IF NOT EXISTS {ext}')
        c.execute(f'DROP DATABASE IF EXISTS "{database}"')


class DisposableTree:
    """Un worktree détaché du dépôt au commit `commit`, dans le dossier temporaire du système, prêt à
    lancer `manage.py test` (`.env` recopié sans les clés des fournisseurs, poids et venvs isolés RELIÉS —
    des liens, donc inscriptibles —, réglages de l'arbre) ; retiré à la sortie, par son chemin (`git worktree remove`, du côté qui l'a créé)."""

    def __init__(self, commit: str, name: str):
        self.commit = commit
        self.path = Path(tempfile.gettempdir()) / 'wama_code_bench' / name
        self.database = tree_database(name)

    def __enter__(self):
        if self.path.exists():
            self.remove()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        _git('worktree', 'add', '--detach', '--force', str(self.path), self.commit)
        try:
            root = repo_root()
            (self.path / '.env').write_text(tree_env_file((root / '.env').read_text(encoding='utf-8')),
                                            encoding='utf-8')
            for linked in ('AI-models', 'venvs', 'venv_linux'):
                if (root / linked).exists() and not (self.path / linked).exists():
                    (self.path / linked).symlink_to(root / linked)
            (self.path / 'logs').mkdir(exist_ok=True)
            (self.path / 'wama' / 'settings_code_bench.py').write_text(_tree_settings(self.database),
                                                                        encoding='utf-8')
        except BaseException:
            # `__exit__` n'est pas appelé quand `__enter__` lève : l'arbre créé se retire ici.
            self.remove()
            raise
        return self

    def __exit__(self, *exc):
        self.remove()

    def remove(self):
        """L'arbre d'abord (une base qui résiste ne le laisse pas enregistré), puis sa base — `FORCE` :
        le processus de test tué à son délai peut tenir encore sa connexion (revérification du
        2026-12-21) ; une base qui résiste quand même se DIT, sans masquer l'erreur d'origine."""
        _git('worktree', 'remove', '--force', str(self.path), check=False)
        if self.path.exists():
            shutil.rmtree(self.path, ignore_errors=True)
        from django.db import connection
        try:
            with connection.cursor() as c:
                c.execute(f'DROP DATABASE IF EXISTS "{self.database}" WITH (FORCE)')
        except Exception:  # noqa: BLE001 — retirée au prochain passage du même arbre
            logger.warning('[code-fix] base %s non retirée', self.database, exc_info=True)

    def put(self, commit: str, path: str) -> None:
        """Pose le fichier `path` tel qu'au commit `commit`."""
        # `check` : un fichier absent du commit ne se pose pas VIDE (revérification du 2026-12-21).
        content = subprocess.run(['git', '-C', str(repo_root()), 'show', f'{commit}:{path}'],
                                 capture_output=True, check=True).stdout
        target = self.path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)

    def run_guard(self, label: str) -> tuple:
        """`(vert, sortie)` du module de tests `label` dans l'arbre (lanceur WAMA, base à part)."""
        ensure_template_database(self.database)
        env = {k: v for k, v in os.environ.items() if k not in ('GIT_DIR', 'GIT_WORK_TREE')}
        env['DJANGO_SETTINGS_MODULE'] = SETTINGS_MODULE
        env['PYTHONDONTWRITEBYTECODE'] = '1'
        try:
            out = subprocess.run([sys.executable, 'manage.py', 'test', label, '--parallel', '1'],
                                 cwd=str(self.path), capture_output=True, text=True, env=env,
                                 stdin=subprocess.DEVNULL, timeout=TEST_TIMEOUT_S)
        except subprocess.TimeoutExpired as e:
            return False, f'{TIMEOUT_MARK} {TEST_TIMEOUT_S} s dépassé\n{(e.stdout or "")[-2000:]}'
        text = (out.stdout or '') + (out.stderr or '')
        return out.returncode == 0, text.replace(str(self.path) + '/', '')


# ── 3. Valider une tâche (à blanc, sans modèle) ────────────────────────────────────────────────

def validate_task(task: dict) -> dict:
    """La garde ROUGE au parent, VERTE avec le vrai correctif — la tâche est jouable. Rend la tâche
    complétée : `playable`, `failure` (la sortie rouge, sa fin), `reason` sinon, `seconds`."""
    start = time.perf_counter()
    label = guard_label(task['test'])
    with DisposableTree(task['parent'], task['id']) as tree:
        tree.put(task['sha'], task['test'])
        green, output = tree.run_guard(label)
        if green:
            return {**task, 'playable': False, 'reason': 'garde verte avant le correctif',
                    'seconds': round(time.perf_counter() - start)}
        if 'Ran ' not in output:
            return {**task, 'playable': False, 'reason': "la garde ne s'exécute pas (import, base)",
                    'failure': output[-FAILURE_TAIL_CHARS:],
                    'seconds': round(time.perf_counter() - start)}
        failure = output[-FAILURE_TAIL_CHARS:]
        refusal = scope_refusal(tree, task)
        if refusal:
            return {**task, 'playable': False, 'reason': f'périmètre refusé par le rôle task : {refusal}',
                    'seconds': round(time.perf_counter() - start)}
        for path in task['code']:
            tree.put(task['sha'], path)
        fixed, fixed_output = tree.run_guard(label)
    seconds = round(time.perf_counter() - start)
    if not fixed:
        return {**task, 'playable': False, 'reason': 'garde rouge avec le vrai correctif',
                'failure': fixed_output[-2000:], 'seconds': seconds}
    return {**task, 'playable': True, SCOPE_CHECKED: True, 'failure': failure, 'seconds': seconds}


#: Marque d'une tâche jouable dont le périmètre a été lu par le rôle (`scope_refusal`).
SCOPE_CHECKED = 'scope_checked'


def recheck_scope(task: dict) -> dict:
    """Le périmètre d'une tâche jouable validée AVANT que la validation ne le lise, relu par le rôle :
    rend la tâche marquée, ou écartée s'il la refuse. Vécu le 2026-12-21 : `e417d16565dc`, validée la
    veille, refusée à chaque tentative (un fichier au-delà du plafond du rôle) — en `error` pour TOUT
    modèle, elle empêchait d'en ranger un seul."""
    with DisposableTree(task['parent'], task['id']) as tree:
        tree.put(task['sha'], task['test'])
        refusal = scope_refusal(tree, task)
    if refusal:
        return {**task, 'playable': False, 'reason': f'périmètre refusé par le rôle task : {refusal}'}
    return {**task, SCOPE_CHECKED: True}


def build_reference(tasks: List[dict], path: Path) -> dict:
    """Écrit la référence du banc : les tâches JOUABLES (`validate_task`), datées."""
    ref = {'name': CODE_FIX_BENCHMARK, 'protocol': CODE_FIX_PROTOCOL,
           'built_at': datetime.now(timezone.utc).isoformat(timespec='seconds'),
           'source': 'historique git du dépôt WAMA', 'tasks': [t for t in tasks if t.get('playable')]}
    path.parent.mkdir(parents=True, exist_ok=True)
    _write_json(path, ref)
    return ref


def read_reference(sample: str) -> dict:
    with open(sample, encoding='utf-8') as f:
        ref = json.load(f)
    if not ref.get('tasks'):
        raise ValueError(f'{sample} : aucune tâche jouable')
    return ref


# ── 4. Un modèle sur une tâche ────────────────────────────────────────────────────────────────

def _changed_ranges(task: dict, path: str) -> list:
    """Les lignes du PARENT que le correctif a touchées (`[(début, fin)]`)."""
    diff = _git('diff', '-U0', task['parent'], task['sha'], '--', path)
    out = []
    for m in re.finditer(r'^@@ -(\d+)(?:,(\d+))? ', diff, re.M):
        start, count = int(m[1]), int(m[2] if m[2] is not None else 1)
        out.append((max(start, 1), max(start + count - 1, start)))
    return out


def shown_scope(tree: DisposableTree, task: dict) -> list:
    """Les fichiers montrés au modèle (`chemin` ou `chemin:début-fin`) : le code entier quand il tient,
    sinon la fenêtre autour de ce que le correctif a changé ; le fichier de tests entier ou sa fin."""
    scope = []
    for path in task['code']:
        lines = (tree.path / path).read_text(encoding='utf-8').count('\n') + 1
        if lines * 60 < MAX_SHOWN_CHARS:
            scope.append(path)
            continue
        ranges = _changed_ranges(task, path) or [(1, 1)]
        start = max(1, min(a for a, _b in ranges) - WINDOW_LINES)
        end = min(lines, max(b for _a, b in ranges) + WINDOW_LINES)
        scope.append(f'{path}:{start}-{end}')
    lines = (tree.path / task['test']).read_text(encoding='utf-8').count('\n') + 1
    scope.append(task['test'] if lines * 60 < MAX_SHOWN_CHARS
                 else f"{task['test']}:{max(1, lines - 700)}-{lines}")
    return scope


def role_runner() -> list:
    """La commande du rôle `task` de wama-dev-ai (`run_task.py`), lancée depuis le dépôt."""
    return [sys.executable, str(repo_root() / 'wama-dev-ai' / 'run_task.py')]


def _clean_env() -> dict:
    return {k: v for k, v in os.environ.items() if k not in ('GIT_DIR', 'GIT_WORK_TREE')}


def role_context(tree: 'DisposableTree', task: dict) -> tuple:
    """`(caractères, refus)` de ce que la tâche montre au rôle `task` (`shown_scope`), lus par son
    `--dry-run` (aucun appel de modèle) : la taille du message qu'il enverrait, ou son refus — ses
    plafonds de fichier et de contexte, jamais recopiés ici (revérification du 2026-12-21 : un
    périmètre refusé rendait la tâche injouable pour tous les modèles, en erreur)."""
    out = subprocess.run(role_runner() + ['--write', '--root', str(tree.path), '--task', task_prompt(task),
                                          '--files', ','.join(shown_scope(tree, task)), '--dry-run'],
                         cwd=str(repo_root()), capture_output=True, text=True, env=_clean_env(),
                         stdin=subprocess.DEVNULL, timeout=300)
    text = ((out.stdout or '') + (out.stderr or '')).strip()
    if out.returncode:
        return 0, (text.splitlines() or ['refus'])[-1][:300]
    found = re.search(r'(\d+) caractères de contexte', text)
    return (int(found[1]) if found else 0), ''


def scope_refusal(tree: 'DisposableTree', task: dict) -> str:
    """Le refus du rôle pour la tâche (`role_context`), '' s'il l'accepte."""
    return role_context(tree, task)[1]


#: Ce qu'un modèle local écrit en plus de ce qu'il lit (édits, raisonnement), en jetons.
ANSWER_TOKENS = 8192
#: Caractères par jeton, au plus prudent (la règle de `assistant_engine._window_chars` : 4 × 0,6).
CHARS_PER_TOKEN = 2.4


def window_for(model_key: str, context_chars: int) -> tuple:
    """`(num_ctx, refus)` d'un modèle pour un contexte de `context_chars` caractères. La fenêtre du
    modèle est celle du catalogue (`assistant_engine._window_chars`, local ou distant) ; un contexte
    qui ne tient pas est un REFUS DU MODÈLE (sa fenêtre ne lit pas la tâche), pas une erreur du
    harnais. Pour un modèle local, la fenêtre d'APPEL se dimensionne au contexte : celle des rôles
    (16 384 jetons) le tronquait — réponse vide ou refus d'Ollama, mesuré le 2026-12-21 sur 19
    tentatives de deux modèles locaux sur 20, le même défaut que `role_utils` décrit le 2026-11-10."""
    from wama.common.services.assistant_engine import _window_chars
    window = _window_chars(model_key)
    if window and context_chars > window:
        return 0, f'contexte de {context_chars} caractères, fenêtre du modèle {window}'
    if not model_key.startswith('ollama:'):
        return 0, ''
    needed = int(context_chars / CHARS_PER_TOKEN) + ANSWER_TOKENS
    ctx = max(16384, -(-needed // 1024) * 1024)
    if window:
        ctx = min(ctx, int(window / CHARS_PER_TOKEN))
    return ctx, ''


def task_prompt(task: dict) -> str:
    return (f"Le module de tests `{task['test']}` ÉCHOUE sur ce code (sortie du lanceur ci-dessous). "
            "Corrige le CODE pour que ce module passe en entier. Ne modifie pas le fichier de tests : "
            "il est reposé tel quel avant le verdict. Propose des édits minimaux.\n\n"
            f"SORTIE DU LANCEUR (fin) :\n{task.get('failure') or ''}")


def _provider_and_model(model_key: str) -> tuple:
    """`(fournisseur, modèle)` d'une clé de catalogue — la lecture commune (`llm_utils.llm_of_key`)."""
    from wama.common.utils.llm_utils import llm_of_key
    name, provider = llm_of_key(model_key)
    return provider or '', name


#: Le texte de l'exception de délai d'un appel, tel que `llm_utils.ollama_chat` le rend (`str(e)`).
CALL_TIMEOUT = 'timed out'
#: Les verdicts qui ne se gardent pas comme résultat : rejoués au passage suivant. `timeout` est
#: gardé pour être REJOUÉ une fois (`bench_code_fix`) ; `error` ne l'est jamais.
REPLAYED = ('error', 'timeout')


def spent_budget(provider: str, log: str) -> str:
    """Ce que le journal du rôle dit d'un appel qui n'a rien rendu, pour son fournisseur `provider` :
    • `no_answer` — le modèle a répondu SANS texte (`EMPTY_RESPONSE_ERROR`) : un ÉCHEC DU MODÈLE,
      comme une fenêtre qui ne lit pas la tâche (`window`) ; la règle de l'assistant et de
      `llm_gateway_check.probe_outcome` (« répondu sans texte n'est pas une panne »). Sonde du
      2026-12-21 : gemma4:12b, 37 tâches sur 37, `done_reason: length` — 12 342 jetons de
      raisonnement, 0 de réponse ;
    • `timeout` — le délai d'un appel à un modèle LOCAL (900 s, `run_task`) : il couvre aussi le
      chargement et la file d'Ollama, donc une seule occurrence ne juge pas le modèle ; rejoué une
      fois, le second délai le juge (`bench_code_fix`) ;
    • '' — tout le reste, délai d'un DISTANT compris (une coupure du fournisseur) : une erreur.
    Le préfixe `<fournisseur> : ` est celui de `role_utils.call_llm` : un relais (« X (relais de Y) »)
    n'y répond jamais."""
    from wama.common.utils.llm_utils import EMPTY_RESPONSE_ERROR
    if f'{provider} : {EMPTY_RESPONSE_ERROR}' in log:
        return 'no_answer'
    if provider == 'ollama' and f'ollama : {CALL_TIMEOUT}' in log:
        return 'timeout'
    return ''


def relayed(output: str) -> list:
    """Les relais de la sortie du rôle (`role_utils.write_output`, clé `relayed`) : un AUTRE modèle a
    répondu à la place du fournisseur saturé — la réponse n'est pas celle du modèle mesuré."""
    try:
        return json.loads((repo_root() / output).read_text(encoding='utf-8')).get('relayed') or []
    except (OSError, ValueError):
        return []


def attempt_task(task: dict, model_key: str, user_id=None) -> dict:
    """UN modèle sur UNE tâche, dans un arbre jetable — `{verdict: passed|failed|no_edit|window|
    no_answer|timeout|error, seconds, output, detail}` (`spent_budget` pour les deux du milieu)."""
    start = time.perf_counter()
    root = repo_root()
    provider, model = _provider_and_model(model_key)
    env = _clean_env()
    from wama.common.services.development_models import ROLE_MEASURES_ENV, ROLE_USER_ENV
    if user_id:
        env[ROLE_USER_ENV] = str(user_id)
    # Le banc MESURE ce modèle : le plancher du niveau développement ne s'applique pas à lui
    # (`role_utils.resolve_model`), sans quoi un modèle sans score ne serait jamais mesuré.
    env[ROLE_MEASURES_ENV] = '1'
    runner = role_runner()
    with DisposableTree(task['parent'], f"{task['id']}-{re.sub(r'[^a-z0-9]+', '-', model_key.lower())}") as tree:
        tree.put(task['sha'], task['test'])
        scope = shown_scope(tree, task)
        chars, refusal = role_context(tree, task)
        num_ctx, too_long = window_for(model_key, chars) if not refusal else (0, '')
        if refusal or too_long:
            # Le rôle refuse ce périmètre (une tâche que la validation aurait dû écarter : une erreur)
            # ou la fenêtre du modèle ne le lit pas (le modèle ne peut pas faire la tâche : un échec).
            return {'verdict': 'error' if refusal else 'window', 'detail': refusal or too_long,
                    'seconds': round(time.perf_counter() - start)}
        try:
            proposed = subprocess.run(
                runner + ['--write', '--root', str(tree.path), '--task', task_prompt(task),
                          '--files', ','.join(scope), '--provider', provider, '--model', model]
                + (['--num-ctx', str(num_ctx)] if num_ctx else []),
                # L'attente de la carte : celle de toute tâche de développement, réglée sur la page
                # « Seuils et limites » (2026-12-22 ; 1800 s écrits ici jusque-là).
                cwd=str(root), capture_output=True, text=True, env=env,
                stdin=subprocess.DEVNULL, timeout=ROLE_TIMEOUT_S)
        except subprocess.TimeoutExpired:
            return {'verdict': 'error', 'detail': f'rôle task : délai de {ROLE_TIMEOUT_S} s',
                    'seconds': round(time.perf_counter() - start)}
        log = (proposed.stdout or '') + (proposed.stderr or '')
        found = re.search(r'\[task\] → (\S+\.json)', log)
        if proposed.returncode or not found:
            return {'verdict': spent_budget(provider, log) or 'error',
                    'detail': log[-1500:], 'seconds': round(time.perf_counter() - start)}
        output = found[1]
        if relayed(output):
            return {'verdict': 'error', 'output': output,
                    'detail': f'relais : un autre modèle a répondu ({relayed(output)[-1]})',
                    'seconds': round(time.perf_counter() - start)}
        if '[task] verdict : clean' not in log:
            return {'verdict': 'no_edit', 'output': output, 'detail': log[-1500:],
                    'seconds': round(time.perf_counter() - start)}
        applied = subprocess.run(runner + ['--apply', output, '--root', str(tree.path)],
                                 cwd=str(root), capture_output=True, text=True, env=env,
                                 stdin=subprocess.DEVNULL, timeout=600)
        if applied.returncode:
            return {'verdict': 'no_edit', 'output': output,
                    'detail': ((applied.stdout or '') + (applied.stderr or ''))[-1500:],
                    'seconds': round(time.perf_counter() - start)}
        tree.put(task['sha'], task['test'])       # le fichier de tests reposé tel quel
        green, guard_output = tree.run_guard(guard_label(task['test']))
    if not green and 'Ran ' not in guard_output and not guard_output.startswith(TIMEOUT_MARK):
        # La garde ne s'est pas exécutée (base de test non créée…) : le HARNAIS a échoué, pas le
        # modèle — l'import cassé par un édit, lui, s'exécute (« Ran 1 test », une erreur).
        return {'verdict': 'error', 'output': output, 'detail': guard_output[-1500:],
                'seconds': round(time.perf_counter() - start)}
    return {'verdict': 'passed' if green else 'failed', 'output': output,
            'detail': '' if green else guard_output[-1500:],
            'seconds': round(time.perf_counter() - start)}


def _load_attempts() -> dict:
    try:
        return json.loads(attempts_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _save_attempt(task_id: str, model_key: str, result: dict) -> None:
    data = _load_attempts()
    data.setdefault(task_id, {})[model_key] = {**result, 'at': datetime.now(timezone.utc)
                                               .isoformat(timespec='seconds')}
    _write_json(attempts_path(), data)


def _write_json(path: Path, data) -> None:
    """Écrit d'un coup (fichier voisin puis remplacement) : un passage interrompu ne laisse jamais un
    JSON à moitié écrit, que `_load_attempts` lirait vide — toutes les tentatives perdues."""
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, path)


def sampled_tasks(tasks: list, limit: int) -> list:
    """L'échantillon régulier du banc (`bench._sampled`), dans l'ordre de la référence."""
    from .bench import _sampled
    return _sampled(tasks, limit) if limit else tasks


def released_on(entry) -> Optional[str]:
    """La date de sortie connue d'un modèle (`AAAA-MM-JJ`), lue au banc tiers qui l'apparie (AA la
    publie) — une tâche d'AVANT a pu être vue à l'entraînement (le dépôt est public)."""
    meta = entry.benchmark_meta or {}
    for bench in meta.get('benchmarks') or []:
        if bench.get('release_date'):
            return str(bench['release_date'])[:10]
    return None


def expected_seconds(done: dict, model_key: str) -> float:
    """La durée PRÉVUE d'une tentative : la médiane de celles de ce modèle déjà jouées, sinon de
    toutes, sinon le délai du rôle — la même règle que la campagne (« un scénario ne part que si sa
    durée mesurée tient avant l'échéance », `nightly_tests.run_all`). Une tentative arrêtée avant
    l'appel du modèle (`window` : la tâche ne tient pas dans sa fenêtre) ne prévoit rien — comptée,
    elle tirait la médiane vers quelques secondes (revérification du 2026-12-21)."""
    from statistics import median

    def timed(r):
        return bool(r and r.get('seconds') and r.get('verdict') != 'window')

    own = [float(r['seconds']) for r in (t.get(model_key) for t in done.values()) if timed(r)]
    every = [float(r['seconds']) for t in done.values() for r in t.values() if timed(r)]
    return median(own or every) if (own or every) else float(ROLE_TIMEOUT_S)


def bench_code_fix(entry, sample: str, *, record: bool = False, limit: int = 0, user=None,
                   deadline=None, **_) -> dict:
    """Les tâches de la référence passées par UN modèle (cf. `CODE_FIX_PROTOCOL`). Un passage déjà joué
    (`attempts.json`) ne se rejoue pas. Rangé : la part de tâches ÉCHOUÉES, par tâche, famille `coding`,
    et la date de chaque tâche (`task_dates`) avec la sortie du modèle quand elle est connue.
    `deadline` (l'échéance de la nuit, décision C8) : une tentative ne PART que si sa durée prévue
    (`expected_seconds`) finit avant elle ; les autres restent à jouer (`unfinished`), rien n'est
    rangé, et la nuit suivante reprend où celle-ci s'arrête."""
    import hashlib
    from wama.common.services.resource_governor import gpu_safe_mode
    from wama.model_manager.models import EXECUTION_CLOUD

    if entry.execution != EXECUTION_CLOUD and gpu_safe_mode():
        raise RuntimeError("WAMA_GPU_SAFE_MODE actif : chargement d'un modèle de langue refusé")
    ref = read_reference(sample)
    tasks = sampled_tasks(ref['tasks'], limit)
    done = _load_attempts()
    per_item, verdicts, elapsed, unfinished, played = {}, {}, 0.0, 0, 0
    for task in tasks:
        result = (done.get(task['id']) or {}).get(entry.model_key)
        # Une ERREUR (le harnais, le fournisseur) n'est pas un résultat : jamais gardée, rejouée au
        # passage suivant (revérification du 2026-12-21 — gardée, elle empêchait à jamais de ranger).
        # Un DÉLAI local (`timeout`) est gardé pour être rejoué UNE fois : le second juge le modèle.
        if result is None or result.get('verdict') in REPLAYED:
            if deadline is not None and (datetime.now(timezone.utc) + timedelta(
                    seconds=expected_seconds(_load_attempts(), entry.model_key)) > deadline):
                unfinished += 1
                continue
            previous = result
            result = attempt_task(task, entry.model_key, user_id=getattr(user, 'pk', None))
            played += 1
            if result['verdict'] == 'timeout' and (previous or {}).get('verdict') == 'timeout':
                result = {**result, 'verdict': 'no_answer'}
            if result['verdict'] != 'error':
                _save_attempt(task['id'], entry.model_key, result)
            logger.info('[code-fix] %s %s -> %s (%s s)', entry.model_key, task['id'],
                        result['verdict'], result.get('seconds'))
        verdicts[task['id']] = result['verdict']
        elapsed += float(result.get('seconds') or 0)
        per_item[task['id']] = [0 if result['verdict'] == 'passed' else 1, 1]
    # Une tentative en ERREUR est une tâche encore à jouer : comptée avec les autres, l'entrée de la
    # nuit est oubliée et reprise la suivante (revérification du 2026-12-21 : sinon, passage fini mais
    # non rangé, l'entrée attendait `ENTRY_RETRY_DAYS` sans rien dire).
    unfinished += sum(1 for v in verdicts.values() if v in REPLAYED)
    failed = sum(e for e, _n in per_item.values())
    rate = round(failed / len(per_item), 4) if per_item else None
    if record and rate is not None and not unfinished:
        from wama.model_manager.services.internal_quality import (FAMILIES_KEY, PER_ITEM_KEY,
                                                                   write_bench_note)
        from .bench import RECALL_APP
        # Aucune VITESSE apprise (revérification du 2026-12-21) : la durée d'une tâche est surtout
        # celle du harnais (arbre, deux lancements de Django), et l'unité « tâche » écraserait celle
        # que le modèle a apprise ailleurs (le jeton) — `eta_estimator._learn`.
        digest = hashlib.sha256('\n'.join(t['sha'] for t in tasks).encode('utf-8'))
        digest.update(CODE_FIX_PROTOCOL.encode('utf-8'))
        write_bench_note(
            dict(app=RECALL_APP, object_type=CODE_FIX_OBJECT, object_id=entry.pk, metric=CODE_FIX_METRIC),
            {'model_key': entry.model_key, 'value': rate, 'direction': 'lower',
                      'protocol': CODE_FIX_PROTOCOL, 'reference_sha256': digest.hexdigest(),
                      'reference_name': ref.get('name') or CODE_FIX_BENCHMARK,
                      'detail': {'errors': failed, 'reference_length': len(per_item), 'unit': TASK_UNIT,
                                 'tasks': len(per_item), PER_ITEM_KEY: per_item,
                                 FAMILIES_KEY: {CODE_FAMILY: sorted(per_item)},
                                 'verdicts': verdicts, 'released_on': released_on(entry),
                                 'task_dates': {t['id']: t['date'][:10] for t in tasks}}},
            played=bool(played))
    return {'outputs': len(tasks), 'mean_confidence': None, 'load_s': None,
            'inference_s': round(elapsed, 1), 'saturated': False, 'verdicts': verdicts,
            'failed_rate': rate, 'per_item': per_item, 'unfinished': unfinished}


def code_fix_candidates(sample: str) -> list:
    """Les modèles de langue LOCAUX que le banc peut faire tourner (la règle commune,
    `bench.runnable_for_task`) : ceux que WAMA doit classer sans note tierce comparable. Un modèle
    distant entre en le NOMMANT (`run_bench(models=…)`, compte `--user`) — par défaut, les centaines de
    modèles d'OpenRouter seraient joués."""
    from wama.model_manager.models import EXECUTION_CLOUD, ModelTask
    from .bench import runnable_for_task
    return [m for m in runnable_for_task(ModelTask.TEXT_GENERATION.value, secondary=True)
            if m.execution != EXECUTION_CLOUD]
