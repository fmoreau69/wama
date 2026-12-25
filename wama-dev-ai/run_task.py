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
tels qu'ils sont À CET INSTANT et n'écrit rien si un seul échoue. Il ne commite pas. Depuis le
2026-12-25 (Fabien : « débloquer » les propositions de révision du code, « tenter le debug et le dev
léger depuis l'assistant ») un ADMINISTRATEUR le joue aussi depuis la supervision ou l'assistant,
après son accord (`dev_tools.decide_task_output`, qui lance cette même commande) ; le rôle, lui,
n'applique toujours rien.

Usage (racine du repo, venv_linux) :
    python wama-dev-ai/run_task.py --task "Où est calculée la VRAM d'un modèle ?" \
        --files wama/common/utils/auto_model.py --dry-run
    python wama-dev-ai/run_task.py --write --task "…" --files wama/x.py:100-220,wama/y.py
    python wama-dev-ai/run_task.py --apply wama-dev-ai/outputs/task_….json
"""
import argparse
import ast
import difflib
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import os  # noqa: E402
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
import django  # noqa: E402
django.setup()

from role_utils import (  # noqa: E402
    REPO_ROOT, add_llm_arguments, call_llm, consigne_role, extract_json, local_llm_guard,
    resolve_model, write_output)

PROMPT = consigne_role('task')

#: Plafonds du contexte : un fichier entier au-delà se demande par tranche (`chemin:début-fin`).
MAX_FILES = 8
MAX_FILE_CHARS = 60000
MAX_CONTEXT_CHARS = 160000

#: Jamais LU (secrets, poids, données) — le modèle peut être distant.
NEVER_READ = (re.compile(r'(^|/)\.env'), re.compile(r'(^|/)\.git/'), re.compile(r'^venv_'),
              re.compile(r'^AI-models/'), re.compile(r'^media/'),
              re.compile(r'\.(pem|key|p12|pfx|sqlite3|db)$'),
              re.compile(r'(^|/)(secrets?|credentials?)[^/]*$', re.I))
#: Lisible, jamais ÉCRIT par une proposition : une migration se génère, `staticfiles/` est une
#: COPIE servie (on corrige la source), les sorties des rôles ne s'éditent pas.
#: Ni ce qui GARDE la boucle elle-même (2026-12-25, relecture à neuf du dev léger depuis l'assistant :
#: une proposition acceptée sur son résumé ne réécrit pas qui décide, qui accorde, ce qui protège les
#: médias, ni les hooks de l'agent et de git) — ceux-là se changent par une session de développement.
NEVER_WRITE = (re.compile(r'(^|/)migrations/'), re.compile(r'^staticfiles/'),
               re.compile(r'^wama-dev-ai/outputs/'), re.compile(r'^patches/'),
               re.compile(r'^wama-dev-ai/run_task\.py$'), re.compile(r'^\.claude/'), re.compile(r'^\.git/'),
               re.compile(r'^scripts/git-hooks/'), re.compile(r'^wama/accounts/permissions\.py$'),
               re.compile(r'^wama/common/services/(pending_actions|mcp_external|dev_tools)\.py$'),
               re.compile(r'^wama/common/utils/media_guard\.py$'),
               # … ni ce qui DÉCLARE la garde (seconde relecture à neuf, même jour) : les noms risqués et
               # espaces d'un programme, le réglage « Accords », le plancher de développement, les rôles.
               re.compile(r'^wama/common/external_sources\.py$'), re.compile(r'^wama/assistant/params\.py$'),
               re.compile(r'^wama/settings\.py$'), re.compile(r'^wama-dev-ai/role_utils\.py$'),
               # … ni ce dont la garde DÉPEND (troisième relecture à neuf, même jour) : la lecture des
               # chaînes d'attributs qu'emprunte `code_risks`, le plancher et la déclaration du
               # développement, le registre des seuils qui les règle.
               re.compile(r'^wama/common/manifests/codegen/source_safety\.py$'),
               re.compile(r'^wama/common/services/development_models\.py$'),
               re.compile(r'^wama/accounts/limits\.py$'),
               # … ni ce qui fabrique ce qu'elle lit (quatrième relecture à neuf, même jour) : le résultat
               # d'un serveur (`mcp_client.result_dict`, d'où vient la copie qui rend un retrait
               # réversible), le serveur MCP, le dossier où une proposition se lit et sa file
               # (`backend_proposals`, `supervision_builtin`), la consigne du dev léger, et les tests qui
               # tiennent la garde. ⚠ `assistant_engine.py` et `tool_api.py` passent toutes leurs actions
               # par la garde mais restent écrivables : décision de Fabien attendue (`WAMA_HARNESS §9`).
               re.compile(r'^wama/common/services/(mcp_client|mcp_server|backend_proposals)\.py$'),
               re.compile(r'^wama/common/supervision_builtin\.py$'),
               re.compile(r'^wama/common/prompt_skills/assistant-dev\.md$'),
               re.compile(r'^wama/common/tests/tests_(mcp_client|dev_ai_task_role)\.py$'),
               # … ni ce qui POSE ou PORTE la garde (cinquième relecture à neuf, même jour) : l'app qui
               # installe `media_guard`, le lanceur de tests qui isole `media/`, le niveau d'un compte
               # (`account_tier`, que lit `is_admin_tier`), les `__init__` qui s'exécutent avant les
               # modules gardés, et la doctrine. ⚠ Une liste NOIRE : la liste blanche de ce qu'une
               # proposition PEUT écrire est une décision de Fabien (`WAMA_HARNESS §9`).
               re.compile(r'^wama/common/(apps|runners)\.py$'), re.compile(r'^wama/accounts/models\.py$'),
               re.compile(r'^wama/(common/(services/|utils/)?|accounts/)?__init__\.py$'),
               re.compile(r'^(AGENTS|CLAUDE)\.md$'))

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
        if not full.is_file():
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


def numbered(entry: dict) -> str:
    """Le fichier (ou sa tranche) numéroté — refuse un fichier entier trop long."""
    lines = read_text(entry['path']).splitlines()
    start = entry['start'] or 1
    end = min(entry['end'] or len(lines), len(lines))
    body = '\n'.join(f'{n:>5}| {lines[n - 1]}' for n in range(start, end + 1))
    if len(body) > MAX_FILE_CHARS:
        raise TaskRefused(f"[task] REFUS : {entry['path']} fait {len(body)} caractères numérotés "
                          f"(> {MAX_FILE_CHARS}) — nommer une tranche `chemin:début-fin`")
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


def check_edits(proposal: dict, scope: list) -> tuple:
    """`(concerns, {path: (avant, après)})` — les édits appliqués EN MÉMOIRE, dans l'ordre."""
    concerns, results, shown = [], {}, {e['path'] for e in scope}
    edits = proposal.get('edits') or []
    if not edits:
        concerns.append("aucun édit proposé")
    for i, edit in enumerate(edits, 1):
        path, old, new = edit.get('path'), edit.get('old') or '', edit.get('new')
        if path not in shown:
            concerns.append(f"édit {i} : fichier non montré {path!r}")
            continue
        if guarded(NEVER_WRITE, path):
            concerns.append(f"édit {i} : {path} ne s'écrit pas par proposition")
            continue
        if new is None or old == '':
            concerns.append(f"édit {i} : `old` vide ou `new` absent")
            continue
        before, current = results.get(path, (read_text(path),) * 2)
        count = current.count(old)
        if count == 0 and without_gutter(old) != old:
            # La gouttière recopiée : `old` et `new` se lisent sans elle (`without_gutter`).
            old, new = without_gutter(old), without_gutter(new)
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


def reprise_on_checks(ask, user_msg: str, proposal: dict, checks: list, scope: list) -> tuple:
    """UNE reprise quand les contrôles refusent des édits — comme le rôle `model` sur le verdict de
    « Valider » et le rôle `backend` sur ses contrôles : les refus rendus au modèle mot pour mot,
    la reprise gardée seulement si elle est MOINS refusée. Rend `(proposition, refus, résultats)`.

    Vécu le 2026-11-11 (backend ACE-Step, gemma-4-31b) : deux fois de suite, 7 édits justes sur 9
    et deux `old` mal recopiés (une guillemet de docstring perdue) — la proposition entière était
    inapplicable, et rien ne lui rendait ses refus."""
    results = check_edits(proposal, scope)[1]
    text = (f'{user_msg}\n\nTA PROPOSITION :\n{json.dumps(proposal, ensure_ascii=False)}\n\n'
            'Les contrôles de WAMA la REFUSENT :\n' + '\n'.join(f'- {c}' for c in checks)
            + '\n\nCorrige ce qui est refusé (un `old` se recopie EXACTEMENT, sans la gouttière '
              '`NN| `), garde le reste, et rends la proposition complète (JSON seul).')
    try:
        second = extract_json(ask(text))
    except (RuntimeError, ValueError) as e:
        print(f'[task] reprise sans proposition lisible ({e}) : la première est gardée')
        return proposal, checks, results
    second_checks, second_results = check_edits(second, scope)
    kept = len(second_checks) < len(checks)
    print(f'[task] reprise : {len(second_checks)} refus contre {len(checks)} — '
          + ('gardée' if kept else 'écartée'))
    return (second, second_checks, second_results) if kept else (proposal, checks, results)


def unified(results: dict) -> str:
    return ''.join(
        ''.join(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                     f'a/{path}', f'b/{path}'))
        for path, (before, after) in results.items())


def apply_output(output: str) -> None:
    """Applique une proposition VALIDÉE — contrôles refaits sur les fichiers d'aujourd'hui."""
    out_path = Path(output)
    if not out_path.is_absolute():
        out_path = REPO_ROOT / output
    data = json.loads(out_path.read_text(encoding='utf-8'))
    if data.get('role') != 'task' or data.get('mode') != 'write':
        raise TaskRefused(f"[task] REFUS : {output} n'est pas une proposition d'écriture du rôle task")
    if data.get('status') != 'PENDING_HUMAN_VALIDATION':
        raise TaskRefused(f"[task] REFUS : statut {data.get('status')!r} (déjà appliquée ?)")
    # Une proposition faite dans un arbre jetable ne s'applique qu'à LUI (revérification du
    # 2026-12-21 : sans ce contrôle, `--apply` sans `--root` l'aurait posée sur le dépôt).
    made_in = Path(data['root']).resolve() if data.get('root') else REPO_ROOT.resolve()
    if made_in != tree_root().resolve():
        raise TaskRefused(f"[task] REFUS : proposée pour l'arbre {str(made_in)!r}, pas pour celui-ci")
    scope = parse_scope(','.join(e['path'] for e in data['files']))
    concerns, results = check_edits(data['proposal'], scope)
    if concerns:
        raise TaskRefused("[task] REFUS d'appliquer — contrôles refaits :\n  " + '\n  '.join(concerns))
    # Marquée AVANT la première écriture : une application coupée en route (délai, plantage, processus
    # tué) laisse `APPLYING`, que rien ne rejoue — une insertion passerait deux fois (troisième
    # relecture à neuf, 2026-12-25 ; seul le délai dépassé la fermait).
    data['status'] = 'APPLYING'
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    for path, (_, after) in results.items():
        (tree_root() / path).write_text(after, encoding='utf-8')
        print(f'[task] écrit : {path}')
    data['status'] = 'APPLIED'
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    print('[task] appliquée — rien n\'est commité ; relancer les tests du périmètre.')


def slug_of(task: str) -> str:
    words = re.findall(r'[a-z0-9]+', task.lower().encode('ascii', 'ignore').decode())
    return '-'.join(words[:6]) or 'task'


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--task', help='La tâche de développement, en clair')
    ap.add_argument('--files', help='Fichiers montrés au modèle : chemin ou chemin:début-fin, '
                                    'séparés par des virgules')
    ap.add_argument('--write', action='store_true',
                    help='Proposer des édits (sinon : lecture seule, réponse citée)')
    ap.add_argument('--apply', metavar='SORTIE',
                    help="Appliquer une proposition validée (l'assistant y passe par decide_pending, "
                         "après l'accord d'un administrateur)")
    add_llm_arguments(ap, role='dev')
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
    if not args.task:
        raise TaskRefused("[task] REFUS : --task vide")
    scope = parse_scope(args.files)
    mode = 'write' if args.write else 'read'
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

    model = resolve_model(args.provider, 'dev', args.model)
    print(f'[task] {args.provider} / {model} | mode {mode} | {", ".join(e["path"] for e in scope)}')
    keep_alive = local_llm_guard(args.provider, model, force=args.force, wait_max=args.wait_max,
                                 log=lambda m: print(f'[task] {m}'))
    raw = call_llm(args.provider, model, PROMPT, user_msg, keep_alive=keep_alive, timeout=900)
    try:
        proposal = extract_json(raw)
    except ValueError as e:
        proposal, checks = {'raw': raw[:20000]}, [f"réponse illisible : {e}"]
    else:
        if mode == 'read':
            checks = check_citations(proposal, scope)
            diff = ''
        else:
            checks, results = check_edits(proposal, scope)
            if checks:
                print(f'[task] contrôles refusent : {checks} — une reprise')
                proposal, checks, results = reprise_on_checks(
                    lambda text: call_llm(args.provider, model, PROMPT, text,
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
    out = write_output('task', slug_of(args.task), payload)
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
