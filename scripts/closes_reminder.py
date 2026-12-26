"""Le rappel d'après commit : les lignes ouvertes de la doc qu'un commit a peut-être soldées.

    python scripts/closes_reminder.py [<commit> | <a..b>]      (défaut : le dernier commit)

Lancé par les hooks `post-commit` et `reference-transaction` (`scripts/closes_reminder.sh`), donc par le Python du poste, SANS Django ni
venv : `manage.py check_docs --closes` rend la même liste en huit secondes, dont six à démarrer
Django. Les paquets `wama*` sont donc posés vides (leur `__init__` importe Celery et les
utilitaires d'images) ; ce qu'il lit — `doc_open_items`, `docs_catalog` — n'a pas de dépendance.
"""
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
#: Cinq : la ligne à refermer y est une fois sur deux (`doc_open_items`), et on les lit.
SHOWN = 5


def main(designated: str) -> None:
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    for name in ('wama', 'wama.common', 'wama.common.utils'):
        package = types.ModuleType(name)
        package.__path__ = [str(ROOT.joinpath(*name.split('.')))]
        sys.modules[name] = package
    from wama.common.doc_open_items import deliverables, named_by, named_in_docs, open_ranking

    ranking, (declared, _defects) = open_ranking(ROOT), named_in_docs(ROOT)
    for label, text, written in deliverables(ROOT, designated):
        print(f"[doc] {label[:90]}\n      a-t-il soldé une de ces lignes ? Si oui, changer SA marque (date, sha) :")
        for item in named_by(text, declared):
            print(f"      {item.doc}:{item.line}  CITÉ par ce commit, encore ouvert : {item.name}")
        for _score, item in ranking.closest(text, SHOWN, written):
            print(f"      {item.doc}:{item.line}  {item.opening[:100]}")


if __name__ == '__main__':
    main(sys.argv[1] if len(sys.argv) > 1 else 'HEAD')
