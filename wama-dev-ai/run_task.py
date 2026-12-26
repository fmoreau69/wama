#!/usr/bin/env python3
"""
Rôle « task » — une tâche de DÉVELOPPEMENT en clair, bornée à des fichiers NOMMÉS : en lecture
seule (réponse dont chaque affirmation cite sa ligne) ou en ajustement de code (édits PROPOSÉS).

Décision de Fabien, 2026-10-15 : la règle « wama-dev-ai ne touche pas au code » tenait tant que
seuls de petits modèles locaux étaient branchés ; avec un modèle souverain de niveau
développement (ILaaS), on la lève PROGRESSIVEMENT — lecture seule, puis petits ajustements, sous
supervision. Ce rôle est la seconde voie de la surface de développement, à côté des rôles de
GÉNÉRATION et d'INTÉGRATION (codegen, backend, model…) : on ne les mélange pas.

Pilote BORNÉ, comme les autres rôles :
  1. contexte MÉCANIQUE : les seuls fichiers nommés (`chemin` ou `chemin:début-fin`), numérotés ;
     un chemin hors dépôt, un secret, un venv, une migration sont REFUSÉS avant tout appel ;
  2. un seul appel LLM (modèle tiré pour le compte par la surface, garde GPU commune) ;
  3. contrôles MÉCANIQUES : en lecture, chaque citation doit désigner une ligne réelle qui porte le
     texte cité ; en écriture, chaque `old` doit exister UNE fois, le fichier résultant doit se
     compiler (Python), se lire (JSON) ou se parser (JS, V8 embarqué) — et le diff est calculé ;
  4. écrit dans `outputs/` avec PENDING_HUMAN_VALIDATION — n'applique JAMAIS rien.

APPLIQUER est un geste SÉPARÉ (`--apply <sortie>`) : il refait tous les contrôles sur les fichiers
tels qu'ils sont À CET INSTANT, exige que ce qui change soit encore ce qui a été accepté, et n'écrit
rien si un seul échoue ; il garde le texte d'avant, que `--undo <sortie>` rend. Il ne commite pas.
Depuis le 2026-12-25 un ADMINISTRATEUR le joue aussi depuis la supervision ou l'assistant, après son
accord (`dev_tools.decide_task_output`, qui lance cette même commande puis les tests nommés) ; le rôle,
lui, n'applique toujours rien. Ce qu'une proposition peut écrire se lit à la ZONE de son fichier
(`dev_write_rules`, palier 1 du dev depuis l'assistant, décision de Fabien du 2026-12-26).

Usage (racine du repo, venv_linux) :
    python wama-dev-ai/run_task.py --task "Où est calculée la VRAM d'un modèle ?" \
        --files wama/common/utils/auto_model.py --dry-run
    python wama-dev-ai/run_task.py --write --task "…" --files wama/x.py:100-220,wama/y.py
    python wama-dev-ai/run_task.py --apply wama-dev-ai/outputs/task_….json
    python wama-dev-ai/run_task.py --undo wama-dev-ai/outputs/task_….json   # rend le texte d'avant

`--apply` et `--undo` ne chargent NI Django NI aucun module du dépôt hors de ce fichier et de la règle
(`dev_write_rules`, chargée seule) — deux fichiers profonds : un module chargé par `django.setup()`
pouvait remplacer la règle avant qu'elle juge (sixième relecture à neuf, 2026-12-25). Les options se lisent
AVANT de choisir (`writes_only`) : `--apply=<sortie>` ou une abréviation chargeait Django (septième).
"""
import argparse
import ast
import difflib
import json
import re
import shutil
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import importlib.util  # noqa: E402
import os  # noqa: E402
import time  # noqa: E402

# `role_utils` n'importe que la bibliothèque standard à son chargement : ses lectures qui touchent à
# WAMA (consigne, modèle, sortie) se font après `django_side()`, dans la seule voie qui appelle un modèle.
from role_utils import REPO_ROOT, extract_json  # noqa: E402


def django_side():
    """Django et les outils du rôle — la voie qui appelle un modèle, jamais `--apply` ni `--undo`."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
    import django
    django.setup()
    import role_utils
    return role_utils

#: Plafonds du contexte : un fichier entier au-delà se demande par tranche (`chemin:début-fin`).
MAX_FILES = 8
MAX_FILE_CHARS = 60000
MAX_CONTEXT_CHARS = 160000

#: Jamais LU (secrets, poids, données) — le modèle peut être distant.
NEVER_READ = (re.compile(r'(^|/)\.env'), re.compile(r'(^|/)\.git/'), re.compile(r'^venv_'),
              re.compile(r'^AI-models/'), re.compile(r'^media/'),
              re.compile(r'\.(pem|key|p12|pfx|sqlite3|db)$'),
              re.compile(r'(^|/)(secrets?|credentials?)[^/]*$', re.I))
#: Ce qu'une proposition ÉCRIT se décide par UNE règle, déclarée à part (`dev_write_rules` : une zone
#: par fichier — généré, route et profond refusés, jumelle du bac à sable et correctif écrits ; palier 1,
#: décision de Fabien du 2026-12-26). Chargée SEULE, par son fichier : ni `wama/__init__` ni les modules
#: qu'il importe ne s'exécutent avant elle, et un module qui la remplacerait dans `sys.modules` ne touche
#: pas cette copie.
_spec = importlib.util.spec_from_file_location(
    '_run_task_write_rules', REPO_ROOT / 'wama' / 'common' / 'services' / 'dev_write_rules.py')
_rules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_rules)
change_digest = _rules.change_digest


def guard_notes(results: dict) -> list:
    """`dev_write_rules.guard_notes` sur les textes entiers, les imports lus dans l'arbre où l'on écrit."""
    return _rules.guard_notes(results, tree_root())


def refusal(path: str) -> str:
    """Pourquoi `path` ne s'écrit pas — '' quand il s'écrit. Dans l'arbre JETABLE de la mesure du code
    (`--root`, M7), seul le généré est refusé : ce n'est pas le WAMA qui sert (décision du 2026-12-21)."""
    if TREE:
        return _rules.refusal(path) if _rules.rule_for(path) == 'generated' else ''
    return _rules.refusal(path, tree_root())


def guarded(patterns: tuple, rel: str) -> bool:
    """`rel` tombe-t-il sous une garde — casse ignorée : le disque du dépôt (`/mnt/d`, NTFS) ne la
    distingue pas, `WAMA/Settings.py` y est `wama/settings.py`."""
    return any(re.search(p.pattern, rel, re.I) for p in patterns)


_RANGE = re.compile(r'^(?P<path>.+?):(?P<start>\d+)-(?P<end>\d+)$')

#: L'arbre où les fichiers se LISENT et s'ÉCRIVENT : le dépôt, ou (`--root`) un arbre JETABLE — un
#: worktree enregistré de ce dépôt, jamais le dépôt lui-même (2026-12-21, mesure interne du code M7,
#: `WAMA_QUALITE §10.13` : décision de Fabien, « ok pour M7 en copie jetable » — les édits s'y
#: appliquent sans geste humain ; dans le dépôt, appliquer reste un geste du superviseur).
TREE = None


def tree_root() -> Path:
    """L'arbre de lecture et d'écriture : `--root` s'il est donné, sinon le dépôt."""
    return TREE or REPO_ROOT


def disposable_tree(path: str) -> Path:
    """`path` s'il est un worktree ENREGISTRÉ de ce dépôt et pas le dépôt lui-même ; refus sinon."""
    import subprocess
    tree = Path(path).resolve()
    if tree == REPO_ROOT.resolve():
        raise TaskRefused("[task] REFUS : --root désigne le dépôt lui-même, pas un arbre jetable")
    listed = subprocess.run(['git', '-C', str(REPO_ROOT), 'worktree', 'list', '--porcelain'],
                            capture_output=True, text=True).stdout
    trees = {Path(line[len('worktree '):]).resolve() for line in listed.splitlines()
             if line.startswith('worktree ')}
    if tree not in trees:
        raise TaskRefused(f"[task] REFUS : {path!r} n'est pas un worktree enregistré du dépôt")
    return tree


class TaskRefused(SystemExit):
    """Refus LISIBLE, avant tout appel au modèle."""


def parse_scope(spec: str) -> list:
    """`a.py,b.py:10-80` → `[{'path', 'start', 'end'}]` ; refuse ce qui sort du périmètre."""
    scope, spelled = [], {}
    for raw in [s.strip() for s in (spec or '').split(',') if s.strip()]:
        m = _RANGE.match(raw)
        path, start, end = (m['path'], int(m['start']), int(m['end'])) if m else (raw, None, None)
        full = (tree_root() / path.replace('\\', '/')).resolve()
        if tree_root().resolve() not in full.parents:
            raise TaskRefused(f"[task] REFUS : {path!r} sort du dépôt")
        # Le chemin CANONIQUE, celui que les gardes jugent : `wama//x`, `wama/./x`, `a/../x` désignent le
        # même fichier que `x` (seconde relecture à neuf, 2026-12-25 — ils passaient `NEVER_WRITE`).
        rel = full.relative_to(tree_root().resolve()).as_posix()
        # UNE graphie par fichier : sous WSL la casse n'est pas repliée, `WAMA/x.py` et `wama/x.py`
        # faisaient deux entrées du même fichier, chacune éditée sur l'original — la dernière écrite
        # effaçait l'autre (troisième relecture à neuf, 2026-12-25).
        rel = spelled.setdefault(rel.casefold(), rel)
        if guarded(NEVER_READ, rel):
            raise TaskRefused(f"[task] REFUS : {rel!r} n'est jamais lu (secret, poids ou données)")
        if not full.is_file() and not (_rules.is_test_file(rel) and full.parent.is_dir() and not full.exists()):
            # Seul un fichier de TESTS se crée : le test d'une app qui n'en a pas (les apps nées au bac à
            # sable) ne s'écrivait nulle part (huitième relecture à neuf, 2026-12-26).
            raise TaskRefused(f"[task] REFUS : {rel!r} n'est pas un fichier du dépôt")
        if start is not None and (start < 1 or end < start):
            raise TaskRefused(f"[task] REFUS : tranche {start}-{end} invalide pour {rel!r}")
        scope.append({'path': rel, 'start': start, 'end': end})
    if not scope:
        raise TaskRefused("[task] REFUS : aucun fichier nommé (--files)")
    if len(scope) > MAX_FILES:
        raise TaskRefused(f"[task] REFUS : {len(scope)} fichiers, {MAX_FILES} au plus")
    return scope


def read_text(rel: str) -> str:
    return (tree_root() / rel).read_text(encoding='utf-8')


_LINE = re.compile(r'[^\n]*\n|[^\n]+$')


def with_line_endings(raw: str, text: str) -> str:
    """`text` (fins de ligne repliées en `\\n`) avec les fins de ligne de `raw`, le fichier tel qu'il est
    sur le disque : une ligne inchangée garde LA SIENNE, une ligne écrite prend celle de la majorité.
    `read_text` replie les fins de ligne : sans ce geste un fichier en CRLF était réécrit ENTIER en LF
    (sixième relecture à neuf), puis un fichier MÊLÉ entier en CRLF (septième)."""
    raw_lines = _LINE.findall(raw)
    if '\r\n' not in raw:
        return text
    bodies = [line[:-2] if line.endswith('\r\n') else line.rstrip('\n') for line in raw_lines]
    endings = ['\r\n' if line.endswith('\r\n') else ('\n' if line.endswith('\n') else '') for line in raw_lines]
    majority = '\r\n' if endings.count('\r\n') * 2 >= len([e for e in endings if e]) else '\n'
    new_lines = _LINE.findall(text)
    new_bodies = [line.rstrip('\n') for line in new_lines]
    out = []
    matcher = difflib.SequenceMatcher(None, bodies, new_bodies, autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        for offset, j in enumerate(range(j1, j2)):
            kept = endings[i1 + offset] if op == 'equal' else ''
            out.append(new_bodies[j] + ((kept or majority) if new_lines[j].endswith('\n') else ''))
    return ''.join(out)


def _put(target: Path, data: bytes) -> None:
    """Pose `data` d'un seul geste : un processus tué pendant l'écriture laisse le fichier d'AVANT, jamais
    un fichier tronqué que `--undo` ne reconnaît plus (neuvième relecture à neuf, 2026-12-26)."""
    beside = target.with_name(f'.{target.name}.wama-tmp')
    try:
        beside.write_bytes(data)
        if target.exists():
            shutil.copymode(target, beside)
        os.replace(beside, target)
    finally:
        beside.unlink(missing_ok=True)


def write_text(rel: str, text: str) -> None:
    """Écrit `text` dans `rel` avec les fins de ligne du fichier tel qu'il est (`with_line_endings`)."""
    target = tree_root() / rel
    raw = target.read_bytes().decode('utf-8') if target.is_file() else ''
    _put(target, with_line_endings(raw, text).encode('utf-8'))
    refresh_served_copy(rel)


def refresh_served_copy(rel: str) -> None:
    """Recopie un fichier statique vers sa copie SERVIE (`staticfiles/`, « Static files » d'`AGENTS.md`) :
    `collectstatic` ne passe qu'au démarrage complet, un correctif de JS ou de CSS n'atteignait jamais la
    page (huitième relecture à neuf, 2026-12-26)."""
    found = re.search(r'(?:^|/)static/(.+)$', rel)
    if not found or TREE or not (tree_root() / 'staticfiles').is_dir():
        return
    served = tree_root() / 'staticfiles' / found.group(1)
    served.parent.mkdir(parents=True, exist_ok=True)
    _put(served, (tree_root() / rel).read_bytes())
    print(f'[task] copie servie : {served.relative_to(tree_root()).as_posix()}')


def enclosing_lines(path: str, text: str, start: int) -> list:
    """Les numéros des lignes d'en-tête des classes et fonctions Python dans lesquelles la ligne `start`
    tombe — la SIGNATURE que la tranche seule ne montre pas. Vécu le 2026-12-26 : montré à partir du
    milieu d'une fonction, le rôle l'a appelée dans son test sans son argument `ctx`, en disant ne pas
    pouvoir connaître son nom."""
    if not path.endswith('.py'):
        return []
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError):
        return []
    return sorted({n for node in ast.walk(tree)
                   if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                   and node.lineno < start <= node.end_lineno
                   for n in range(node.lineno, max(node.lineno + 1, node.body[0].lineno)) if n < start})


def numbered(entry: dict) -> str:
    """Le fichier (ou sa tranche, sous l'en-tête de ce qui la contient) numéroté — refuse un fichier
    entier trop long."""
    if not (tree_root() / entry['path']).is_file():
        return f"=== {entry['path']} (n'existe pas encore : un édit, `old` vide, le crée) ==="
    text = read_text(entry['path'])
    if not text.strip():
        return f"=== {entry['path']} (vide : un édit, `old` vide, le remplit) ==="
    lines = text.splitlines()
    start = entry['start'] or 1
    end = min(entry['end'] or len(lines), len(lines))
    body = '\n'.join(f'{n:>5}| {lines[n - 1]}' for n in range(start, end + 1))
    if len(body) > MAX_FILE_CHARS:
        raise TaskRefused(f"[task] REFUS : {entry['path']} fait {len(body)} caractères numérotés "
                          f"(> {MAX_FILE_CHARS}) — nommer une tranche `chemin:début-fin`")
    if heads := enclosing_lines(entry['path'], text, start):
        body = '\n'.join([*(f'{n:>5}| {lines[n - 1]}' for n in heads), '     | …', body])
    span = f" (lignes {start}-{end} sur {len(lines)})" if entry['start'] else ''
    return f"=== {entry['path']}{span} ===\n{body}"


def check_citations(proposal: dict, scope: list) -> list:
    """Chaque citation désigne une ligne RÉELLE d'un fichier montré, qui porte le texte cité."""
    concerns, shown = [], {e['path'] for e in scope}
    for c in proposal.get('citations') or []:
        path, line, quote = c.get('path'), c.get('line'), (c.get('quote') or '').strip()
        if path not in shown:
            concerns.append(f"citation hors des fichiers montrés : {path!r}")
            continue
        lines = read_text(path).splitlines()
        if not isinstance(line, int) or not 1 <= line <= len(lines):
            concerns.append(f"{path}:{line} — ligne inexistante")
        elif quote and quote not in lines[line - 1]:
            concerns.append(f"{path}:{line} — la ligne ne porte pas le texte cité {quote[:60]!r}")
    if not proposal.get('citations'):
        concerns.append("aucune citation : la réponse n'est adossée à aucune ligne")
    return concerns


def syntax_error(path: str, text: str) -> str:
    """'' si le fichier résultant se lit dans son langage ; sinon l'erreur."""
    try:
        if path.endswith('.py'):
            compile(ast.parse(text), path, 'exec')
        elif path.endswith('.json'):
            json.loads(text)
        elif path.endswith('.js'):
            from py_mini_racer import MiniRacer
            # Parse SANS exécuter (AGENTS.md §JS) : vaut aussi pour un module qui touche au DOM.
            MiniRacer().eval('(function(){' + text + '\n})')
        elif path.endswith('.html') and 'django' in sys.modules:
            # Un gabarit se COMPILE par Django : à la proposition seulement (l'application ne le charge
            # pas, et n'écrit que le diff accepté).
            from django.template import engines
            engines['django'].from_string(text)
    except ImportError:
        return ''
    except Exception as e:
        return f"{type(e).__name__}: {e}"
    return ''


#: La gouttière de `numbered` (`   12| `) — ce que le modèle voit devant chaque ligne.
_GUTTER = re.compile(r'^ *\d+\| ?')


def without_gutter(text: str) -> str:
    """`text` sans la gouttière de `numbered`, quand TOUTES ses lignes non vides la portent ; sinon
    tel quel. Vécu le 2026-11-11 (backend ACE-Step, gemma-4-31b d'ILaaS) : les 9 édits recopiaient
    `    2| …` dans `old` — refusés à raison, `old` introuvable. Une ligne de code ne commence
    jamais par `12| ` : retirer la gouttière d'un texte qui la porte PARTOUT ne change pas le code."""
    lines = text.split('\n')
    if not any(line.strip() for line in lines) or not all(
            _GUTTER.match(line) for line in lines if line.strip()):
        return text
    return '\n'.join(_GUTTER.sub('', line, count=1) for line in lines)


#: Un caractère typographique et sa forme au clavier, UN pour UN (les positions ne bougent pas).
_KEYBOARD = str.maketrans({**dict.fromkeys('\u2018\u2019\u02bc', "'"), **dict.fromkeys('\u201c\u201d', '"'),
                           **dict.fromkeys('\u2010\u2011\u2012\u2013\u2014\u2212', '-'),
                           **dict.fromkeys('\u00a0\u2009\u202f', ' ')})


def as_written(current: str, old: str, new: str) -> tuple:
    """`(old, new)` avec les caractères du FICHIER, quand `old` n'en diffère que par la typographie
    (apostrophe, guillemet, tiret, espace insécable) et ne désigne qu'UN endroit ; sinon tels quels. Une
    ligne de `new` reprise de `old` garde elle aussi les caractères du fichier : le diff ne montre que le
    changement voulu. Vécu le 2026-12-26 (premier débogage mené par l'assistant) : un correctif juste et
    son test refusés pour une apostrophe courbe d'un commentaire, recopiée droite."""
    plain = old.translate(_KEYBOARD)
    if current.translate(_KEYBOARD).count(plain) != 1:
        return old, new
    start = current.translate(_KEYBOARD).index(plain)
    real = current[start:start + len(old)]
    kept = {line.translate(_KEYBOARD): line for line in real.split('\n')}
    return real, '\n'.join(kept.get(line.translate(_KEYBOARD), line) for line in new.split('\n'))


def text_now(rel: str) -> str | None:
    """Le texte de `rel`, None quand le fichier n'existe pas (un fichier de tests à créer)."""
    return read_text(rel) if (tree_root() / rel).is_file() else None


def check_edits(proposal: dict, scope: list) -> tuple:
    """`(concerns, {path: (avant, après)})` — les édits appliqués EN MÉMOIRE, dans l'ordre ; `avant` vaut
    None pour un fichier de tests que la proposition CRÉE (`parse_scope` n'en admet pas d'autre)."""
    concerns, results, shown = [], {}, {e['path'] for e in scope}
    edits = proposal.get('edits') or []
    if not edits:
        concerns.append("aucun édit proposé")
    for i, edit in enumerate(edits, 1):
        path, old, new = edit.get('path'), edit.get('old') or '', edit.get('new')
        if path not in shown:
            concerns.append(f"édit {i} : fichier non montré {path!r}")
            continue
        if why := refusal(path):
            concerns.append(f"édit {i} : {why}")
            continue
        before, current = results.get(path) or (text_now(path),) * 2
        if old == '' and new and not (current or '').strip():      # à créer, ou vide
            results[path] = (before, new)
            continue
        if new is None or old == '' or current is None:
            concerns.append(f"édit {i} : `old` vide ou `new` absent"
                            + (f" — {path} n'existe pas encore : un seul édit, `old` vide, le crée"
                               if current is None else ''))
            continue
        count = current.count(old)
        if count == 0 and without_gutter(old) != old:
            # La gouttière recopiée : `old` et `new` se lisent sans elle (`without_gutter`).
            old, new = without_gutter(old), without_gutter(new)
            count = current.count(old)
        if count == 0:
            old, new = as_written(current, old, new)
            count = current.count(old)
        if count != 1:
            concerns.append(f"édit {i} ({path}) : `old` trouvé {count} fois, il faut exactement 1")
            continue
        results[path] = (before, current.replace(old, new, 1))
    for path, (before, after) in results.items():
        err = syntax_error(path, after)
        if err:
            concerns.append(f"{path} ne se lit plus après les édits : {err}")
    return concerns, results


def write_checks(proposal: dict, scope: list) -> tuple:
    """Tout ce qu'une proposition d'écriture passe : ses édits (`check_edits`) et sa PREUVE — le test qui
    la tient et ce qu'il faut lancer (`dev_write_rules.proof_problems`, décision de Fabien du 2026-12-26 :
    « ajouter systématiquement les tests nécessaires »). La mesure du code (M7) juge ses tâches à sa
    façon, dans son arbre jetable."""
    concerns, results = check_edits(proposal, scope)
    if not TREE:
        concerns += _rules.proof_problems(results, proposal.get('tests'), tree_root(),
                                          red=_rules.red_labels(JOBS_DIR, time.time()))
    return concerns, results


def reprise_on_checks(ask, user_msg: str, proposal: dict, checks: list, scope: list) -> tuple:
    """UNE reprise quand les contrôles refusent des édits — comme le rôle `model` sur le verdict de
    « Valider » et le rôle `backend` sur ses contrôles : les refus rendus au modèle mot pour mot,
    la reprise gardée seulement si elle est MOINS refusée. Rend `(proposition, refus, résultats)`.

    Vécu le 2026-11-11 (backend ACE-Step, gemma-4-31b) : deux fois de suite, 7 édits justes sur 9
    et deux `old` mal recopiés (une guillemet de docstring perdue) — la proposition entière était
    inapplicable, et rien ne lui rendait ses refus."""
    results = write_checks(proposal, scope)[1]
    text = (f'{user_msg}\n\nTA PROPOSITION :\n{json.dumps(proposal, ensure_ascii=False)}\n\n'
            'Les contrôles de WAMA la REFUSENT :\n' + '\n'.join(f'- {c}' for c in checks)
            + '\n\nCorrige ce qui est refusé (un `old` se recopie EXACTEMENT, sans la gouttière '
              '`NN| `), garde le reste, et rends la proposition complète (JSON seul).')
    try:
        second = extract_json(ask(text))
    except (RuntimeError, ValueError) as e:
        print(f'[task] reprise sans proposition lisible ({e}) : la première est gardée')
        return proposal, checks, results
    second_checks, second_results = write_checks(second, scope)
    kept = len(second_checks) < len(checks)
    print(f'[task] reprise : {len(second_checks)} refus contre {len(checks)} — '
          + ('gardée' if kept else 'écartée'))
    return (second, second_checks, second_results) if kept else (proposal, checks, results)


def unified(results: dict) -> str:
    return ''.join(
        ''.join(difflib.unified_diff((before or '').splitlines(True), after.splitlines(True),
                                     '/dev/null' if before is None else f'a/{path}', f'b/{path}'))
        for path, (before, after) in results.items())


def load_output(output: str) -> tuple:
    """`(chemin, données)` d'une proposition d'écriture du rôle task faite pour l'arbre de ce processus."""
    out_path = Path(output)
    if not out_path.is_absolute():
        out_path = REPO_ROOT / output
    data = json.loads(out_path.read_text(encoding='utf-8'))
    if data.get('role') != 'task' or data.get('mode') != 'write':
        raise TaskRefused(f"[task] REFUS : {output} n'est pas une proposition d'écriture du rôle task")
    made_in = Path(data['root']).resolve() if data.get('root') else REPO_ROOT.resolve()
    if made_in != tree_root().resolve():
        raise TaskRefused(f"[task] REFUS : proposée pour l'arbre {str(made_in)!r}, pas pour celui-ci")
    return out_path, data


def _digest(text: str) -> str:
    import hashlib
    return hashlib.sha256((text or '').encode('utf-8')).hexdigest()


#: Où vivent les verrous d'application (un par arbre) et le texte d'avant de chaque application.
LOCK_DIR = REPO_ROOT / 'wama-dev-ai' / 'outputs'
UNDO_DIR = LOCK_DIR / 'undo'
#: Les fiches des tâches de fond (`dev_tools.jobs_dir`) : où se lit un test vu rouge.
JOBS_DIR = REPO_ROOT / 'logs' / 'dev_jobs'
#: Ce qui s'annule : une application faite, ou coupée en route — le texte d'avant est écrit avant elle.
UNDOABLE = ('APPLIED', 'APPLYING', 'APPLY_INTERRUPTED', 'UNDOING')


def _lock_name() -> str:
    """Le nom du verrou de l'arbre — le même vu de WSL (`/mnt/d/…`) et de Windows (`D:/…`)."""
    path = re.sub(r'^/mnt/([a-z])/', r'\1:/', tree_root().resolve().as_posix().lower())
    return f'apply_{_digest(path)[:12]}.lock'


def _take_lock():
    """LE verrou des écritures dans cet arbre — une application ou une annulation à la fois, d'où qu'elle
    vienne et quelle que soit la proposition (sixième relecture à neuf). Un verrou du NOYAU (`flock`,
    `msvcrt.locking` sous Windows), rendu par le système quand le processus meurt : il n'a ni âge ni
    reprise — reprendre un verrou « périmé » laissait deux processus le croire à eux, et la fin de l'un
    effaçait celui de l'autre (septième relecture à neuf). Mesuré le 2026-12-26 sous WSL, sur `/mnt/d` :
    exclusif entre processus, rendu à la mort du détenteur. ⚠ Un processus Windows et un processus WSL ne
    se voient pas : l'assistant et la supervision appliquent depuis WSL."""
    LOCK_DIR.mkdir(parents=True, exist_ok=True)
    handle = open(LOCK_DIR / _lock_name(), 'a+')
    try:
        try:
            import fcntl
        except ImportError:                          # Windows
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        raise TaskRefused("[task] REFUS : une autre application est en cours dans cet arbre — "
                          "réessayer après elle")
    return handle


def undo_path(out_path: Path) -> Path:
    """Le texte d'avant d'une application — rangé à part : ni les listes des sorties ni leur lecture par
    l'assistant n'en portent la taille."""
    return UNDO_DIR / out_path.name


def _save(out_path: Path, data: dict) -> None:
    _put(out_path, json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8'))


def apply_output(output: str) -> None:
    """Applique une proposition ACCEPTÉE — contrôles refaits sur les fichiers d'aujourd'hui."""
    out_path, data = load_output(output)
    if data.get('status') != 'PENDING_HUMAN_VALIDATION':
        raise TaskRefused(f"[task] REFUS : statut {data.get('status')!r} (déjà appliquée ?)")
    # Une proposition faite dans un arbre jetable ne s'applique qu'à LUI (revérification du
    # 2026-12-21 : sans ce contrôle, `--apply` sans `--root` l'aurait posée sur le dépôt) — `load_output`.
    lock = _take_lock()
    try:
        _apply_locked(out_path)
    finally:
        lock.close()


def _apply_locked(out_path: Path) -> None:
    """`apply_output`, son verrou pris."""
    data = json.loads(out_path.read_text(encoding='utf-8'))      # relue sous le verrou
    if data.get('status') != 'PENDING_HUMAN_VALIDATION':
        raise TaskRefused(f"[task] REFUS : statut {data.get('status')!r} (déjà appliquée ?)")
    scope = parse_scope(','.join(e['path'] for e in data['files']))
    concerns, results = write_checks(data['proposal'], scope)
    if concerns:
        raise TaskRefused("[task] REFUS d'appliquer — contrôles refaits :\n  " + '\n  '.join(concerns))
    # Ce que l'administrateur a ACCEPTÉ est le diff de la proposition : un fichier qui a bougé de façon à
    # changer ce qui s'écrirait fait refaire la proposition (septième relecture à neuf : l'accord portait
    # sur le diff stocké, l'écriture sur celui du moment). Un fichier qui a bougé AILLEURS ne compte pas.
    if change_digest(unified(results)) != change_digest(data.get('diff') or ''):
        raise TaskRefused("[task] REFUS d'appliquer — ce qui s'écrirait maintenant n'est plus le diff "
                          "accepté (un fichier a bougé depuis la proposition) : relancer le rôle")
    if not TREE:
        # Le texte d'avant, à l'octet (fins de ligne comprises), et l'empreinte de ce qui sera écrit :
        # `--undo` ne rend un fichier que s'il est encore tel que l'application l'a laissé.
        UNDO_DIR.mkdir(parents=True, exist_ok=True)
        undo_path(out_path).write_text(json.dumps(
            {path: {'before': None if before is None else (tree_root() / path).read_bytes().decode('utf-8'),
                    'after_sha': _digest(after)}
             for path, (before, after) in results.items()}, ensure_ascii=False), encoding='utf-8')
    # Marquée AVANT la première écriture : une application coupée en route (délai, plantage, processus
    # tué) laisse `APPLYING`, que rien ne rejoue — une insertion passerait deux fois (troisième
    # relecture à neuf, 2026-12-25 ; seul le délai dépassé la fermait).
    data['status'] = 'APPLYING'
    _save(out_path, data)
    for path, (_, after) in results.items():
        write_text(path, after)
        print(f'[task] écrit : {path}')
    data['status'] = 'APPLIED'
    _save(out_path, data)
    print("[task] appliquée — rien n'est commité ; lancer les tests nommés"
          + ('' if TREE else f" ; `--undo {out_path.name}` rend le texte d'avant") + '.')


def undo_output(output: str) -> None:
    """Rend le texte d'avant d'une proposition APPLIQUÉE, ou dont l'application (l'annulation) a été coupée
    en route — si chaque fichier est encore tel que l'application l'a laissé, ou déjà tel qu'avant ; rien
    sinon (un fichier repris depuis se relit à son `git diff`)."""
    out_path, data = load_output(output)
    if data.get('status') not in UNDOABLE:
        raise TaskRefused(f"[task] REFUS : statut {data.get('status')!r} — seule une proposition "
                          "appliquée s'annule")
    lock = _take_lock()
    try:
        _undo_locked(out_path)
    finally:
        lock.close()


def _undo_locked(out_path: Path) -> None:
    """`undo_output`, son verrou pris."""
    data = json.loads(out_path.read_text(encoding='utf-8'))
    if data.get('status') not in UNDOABLE:      # `APPLYING` sous le verrou : son application est morte
        raise TaskRefused(f"[task] REFUS : statut {data.get('status')!r} — seule une proposition "
                          "appliquée s'annule")
    try:
        record = json.loads(undo_path(out_path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        raise TaskRefused("[task] REFUS : aucun texte d'avant gardé pour cette application")
    # Les chemins se relisent par la même porte que les fichiers montrés : dans l'arbre, jamais un secret.
    paths = [e['path'] for e in parse_scope(','.join(record))]

    def as_left(path: str) -> bool:
        now, before = text_now(path), record[path]['before']
        return now == (before.replace('\r\n', '\n') if before is not None else None) or (
            now is not None and _digest(now) == record[path]['after_sha'])
    moved = [path for path in paths if not as_left(path)]
    if moved:
        raise TaskRefused("[task] REFUS d'annuler — modifié depuis l'application : " + ', '.join(moved)
                          + " ; rien n'est rendu (relire leur `git diff` ; leur texte d'avant est dans "
                          + f"{undo_path(out_path).name}, dossier `{UNDO_DIR.name}` des sorties)")
    data['status'] = 'UNDOING'
    _save(out_path, data)
    for path in paths:
        if record[path]['before'] is None:
            (tree_root() / path).unlink(missing_ok=True)     # un fichier de tests que l'application a créé
        else:
            _put(tree_root() / path, record[path]['before'].encode('utf-8'))
            refresh_served_copy(path)
        print(f'[task] rendu : {path}')
    data['status'] = 'UNDONE'
    _save(out_path, data)
    print("[task] annulée — les fichiers sont revenus au texte d'avant l'application.")


def slug_of(task: str) -> str:
    words = re.findall(r'[a-z0-9]+', task.lower().encode('ascii', 'ignore').decode())
    return '-'.join(words[:6]) or 'task'


def writes_only(argv: list) -> bool:
    """`--apply` ou `--undo` est-il demandé — lu par argparse lui-même, sans abréviation, AVANT de charger
    Django : un test sur le texte de `sys.argv` laissait `--apply=<sortie>` charger Django puis appliquer
    (septième relecture à neuf), et l'analyseur principal ne prend pas d'abréviation non plus."""
    pre = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    pre.add_argument('--apply')
    pre.add_argument('--undo')
    known, _ = pre.parse_known_args(argv)
    return bool(known.apply or known.undo)


def main():
    ap = argparse.ArgumentParser(allow_abbrev=False)
    ap.add_argument('--task', help='La tâche de développement, en clair')
    ap.add_argument('--files', help='Fichiers montrés au modèle : chemin ou chemin:début-fin, '
                                    'séparés par des virgules')
    ap.add_argument('--write', action='store_true',
                    help='Proposer des édits (sinon : lecture seule, réponse citée)')
    ap.add_argument('--apply', metavar='SORTIE',
                    help="Appliquer une proposition validée (l'assistant y passe par decide_pending, "
                         "après l'accord d'un administrateur)")
    ap.add_argument('--undo', metavar='SORTIE',
                    help="Rendre le texte d'avant d'une proposition appliquée (fichiers inchangés depuis)")
    tools = None if writes_only(sys.argv[1:]) else django_side()
    if tools:
        tools.add_llm_arguments(ap, role='dev')
    ap.add_argument('--dry-run', action='store_true',
                    help='Contexte seulement, AUCUN appel LLM')
    ap.add_argument('--root', metavar='ARBRE',
                    help="Lire et écrire dans un arbre JETABLE (worktree enregistré du dépôt) au lieu "
                         "du dépôt — la mesure interne du code (M7)")
    args = ap.parse_args()

    if args.root:
        global TREE
        TREE = disposable_tree(args.root)
    if args.apply:
        return apply_output(args.apply)
    if args.undo:
        return undo_output(args.undo)
    if not args.task:
        raise TaskRefused("[task] REFUS : --task vide")
    scope = parse_scope(args.files)
    mode = 'write' if args.write else 'read'
    if absent := [e['path'] for e in scope if mode == 'read' and text_now(e['path']) is None]:
        raise TaskRefused(f"[task] REFUS : {', '.join(absent)} n'existe pas — rien à lire")
    context = '\n\n'.join(numbered(e) for e in scope)
    if len(context) > MAX_CONTEXT_CHARS:
        raise TaskRefused(f"[task] REFUS : contexte de {len(context)} caractères "
                          f"(> {MAX_CONTEXT_CHARS}) — nommer des tranches")
    user_msg = f"MODE {mode}\n\nTASK:\n{args.task}\n\nFILES:\n{context}\n"

    if args.dry_run:
        print(f'[task] DRY-RUN — mode {mode}, {len(scope)} fichier(s), '
              f'{len(user_msg)} caractères de contexte')
        print(user_msg[:3000])
        return

    prompt = tools.consigne_role('task')
    model = tools.resolve_model(args.provider, 'dev', args.model)
    print(f'[task] {args.provider} / {model} | mode {mode} | {", ".join(e["path"] for e in scope)}')
    keep_alive = tools.local_llm_guard(args.provider, model, force=args.force, wait_max=args.wait_max,
                                       log=lambda m: print(f'[task] {m}'))
    raw = tools.call_llm(args.provider, model, prompt, user_msg, keep_alive=keep_alive, timeout=900)
    try:
        proposal = extract_json(raw)
    except ValueError as e:
        proposal, checks = {'raw': raw[:20000]}, [f"réponse illisible : {e}"]
    else:
        if mode == 'read':
            checks = check_citations(proposal, scope)
            diff = ''
        else:
            checks, results = write_checks(proposal, scope)
            if checks:
                print(f'[task] contrôles refusent : {checks} — une reprise')
                proposal, checks, results = reprise_on_checks(
                    lambda text: tools.call_llm(args.provider, model, prompt, text,
                                                keep_alive=keep_alive, timeout=900),
                    user_msg, proposal, checks, scope)
            diff = unified(results)

    payload = {'mode': mode, 'task': args.task, 'files': scope,
               'provider': args.provider, 'model': model,
               'mechanical_checks': checks,
               'verdict': 'clean' if not checks else 'concerns',
               'proposal': proposal,
               # L'arbre jetable où la proposition s'applique (`--root`) — jamais le dépôt.
               **({'root': str(TREE)} if TREE else {})}
    if mode == 'write' and 'raw' not in proposal:
        payload['diff'] = diff
        # Ce que l'administrateur lit avant son « oui » : les lignes qui touchent une garde.
        payload['guard_notes'] = guard_notes(results) if not checks else []
    out = tools.write_output('task', slug_of(args.task), payload)
    print(f'[task] → {out.relative_to(REPO_ROOT)}')
    print(f"[task] verdict : {payload['verdict']}")
    for c in checks:
        print(f'[task] ⚠ {c}')
    if mode == 'read' and 'answer' in proposal:
        print(f"[task] réponse : {proposal['answer'][:1500]}")
    elif payload.get('diff'):
        # Le NOMBRE d'édits d'abord, et la troncature DITE : le 2026-10-15, un superviseur a lu
        # ce journal coupé à 4000 caractères et conclu à 5 oublis qui n'en étaient pas.
        print(f"[task] {len(proposal.get('edits') or [])} édit(s) — diff complet dans {out.name}")
        print(payload['diff'][:4000])
        if len(payload['diff']) > 4000:
            print(f"[task] … diff TRONQUÉ ici ({len(payload['diff'])} caractères) : lire la sortie")


if __name__ == '__main__':
    main()
