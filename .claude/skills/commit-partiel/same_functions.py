"""Après un commit partiel : quelles fonctions de HEAD diffèrent encore de l'arbre TESTÉ, et quels noms y sont indéfinis.

    python .claude/skills/commit-partiel/same_functions.py <sha d'avant> [<sha après>]

Attendu : seules diffèrent les fonctions qu'une AUTRE session modifie dans l'arbre, et aucun nom indéfini.
`py_compile` ne voit pas un nom manquant : une signature laissée dans l'arbre lève `NameError` à l'usage.
"""
import ast
import builtins
import subprocess
import symtable
import sys

sys.stdout.reconfigure(errors='replace')
before, after = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else 'HEAD')


def git(*args):
    return subprocess.run(['git', *args], capture_output=True, check=True).stdout.decode('utf-8')


def functions(source):
    out = {}
    for node in ast.parse(source).body:
        for item in ([node, *node.body] if isinstance(node, ast.ClassDef) else [node]):
            if hasattr(item, 'name'):
                out[f"{getattr(node, 'name', '')}.{item.name}"] = ast.dump(item)
    return out


def undefined(source, path):
    top = symtable.symtable(source, path, 'exec')
    known = {s.get_name() for s in top.get_symbols()} | set(dir(builtins)) | {'__file__', '__name__', '__doc__'}
    found, tables = [], [top]
    while tables:
        table = tables.pop()
        tables += table.get_children()
        found += [f'{table.get_name()}:{s.get_name()}' for s in table.get_symbols()
                  if s.is_global() and s.is_referenced() and s.get_name() not in known]
    return found


for path in git('diff', '--name-only', before, after, '--', '*.py').split():
    committed, tree = git('show', f'{after}:{path}'), open(path, encoding='utf-8').read()
    head, here = functions(committed), functions(tree)
    print(path, '| diffèrent :', [k for k in here if head.get(k) != here[k]], '| indéfinis :', undefined(committed, path))
