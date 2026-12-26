"""Le journal de construction : les blocs DATÉS du point d'étape, rangés par mois (`ROADMAP §25.1bis`).

`PROJECT_STATUS.md` reste le seul endroit où une session écrit, en fin de fichier. Il ne garde que les
deux derniers jours travaillés ; `manage.py roll_status` déplace le reste, MOT POUR MOT, au fichier de
son mois. Deux seules choses changent au passage, et ce sont des adresses : un lien relatif descend
d'un dossier.

Sans Django : `docs_catalog` le lit au chargement, et `scripts/closes_reminder.py` avec lui.
"""
import datetime
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from .doc_sections import code_fence

STATUS_PATH = 'docs/construction/suivi/PROJECT_STATUS.md'
MONTHS_DIR = 'docs/construction/suivi/journal'

#: Jours gardés AVANT le dernier jour écrit. Compté depuis le dernier bloc, pas depuis aujourd'hui :
#: après une semaine d'arrêt, le point de reprise est encore là.
KEPT_DAYS = 1

_DATE = re.compile(r'20\d\d-\d\d-\d\d')
_MONTH_FILE = re.compile(r'^(20\d\d-\d\d)\.md$')
_NUMBERED = re.compile(r'^## (\d+)(?:bis)?\. ')
_RELATIVE_LINK = re.compile(r'(\]\()(?![a-zA-Z][a-zA-Z0-9+.\-]*:|/|#)([^)\s]+)')
_MONTHS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre',
           'octobre', 'novembre', 'décembre')


@dataclass(frozen=True)
class Block:
    title: str
    #: Date du titre, à défaut celle du bloc précédent ; vide si aucun n'en a.
    date: str
    #: Le texte exact, titre et fins de ligne compris.
    text: str


def month_label(month: str) -> str:
    return f"{_MONTHS[int(month[5:7]) - 1]} {month[:4]}"


def month_path(month: str) -> str:
    return f'{MONTHS_DIR}/{month}.md'


def month_header(month: str) -> str:
    return (f"# Journal de WAMA — {month_label(month)}\n\n"
            f"> Blocs datés déplacés mot pour mot de `PROJECT_STATUS.md` par `manage.py roll_status`.\n"
            f"> Une TRACE : ce qui est écrit ici était vrai à sa date, et ne se réécrit pas.\n\n")


def months(base: Path) -> List[str]:
    folder = Path(base) / MONTHS_DIR
    found = (_MONTH_FILE.match(p.name) for p in folder.glob('*.md')) if folder.is_dir() else ()
    return sorted(m.group(1) for m in found if m)


def split(text: str) -> Tuple[str, List[Block]]:
    """`(tête, blocs)` ; `tête + somme des textes` redonne le fichier à l'octet près."""
    starts, fence, offset = [], '', 0
    for line in text.splitlines(keepends=True):
        bare = line.rstrip('\r\n')
        is_fence, after = code_fence(bare, fence)
        if not fence and not is_fence and bare.startswith('## '):
            starts.append((offset, bare))
        fence, offset = after, offset + len(line)
    blocks, date = [], ''
    for i, (start, title) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        found = _DATE.search(title)
        date = found.group(0) if found else date
        blocks.append(Block(title, date, text[start:end]))
    return text[:starts[0][0]] if starts else text, blocks


def moved_down(text: str) -> str:
    """Les liens RELATIFS, vus d'un dossier plus bas. Rien d'autre ne change ; un lien déjà cité dans
    du code n'est pas distingué, son adresse reste juste depuis le journal."""
    return _RELATIVE_LINK.sub(lambda m: f'{m.group(1)}../{m.group(2)}', text)


def older_blocks(blocks: List[Block], kept_days: int = KEPT_DAYS) -> int:
    """Combien de blocs de tête partent au journal. Le fichier s'écrit par la fin : on coupe au premier
    bloc récent, et ce qui le suit reste — une clôture titrée « 20→26 » porte sa date de DÉBUT."""
    dates = [b.date for b in blocks if b.date]
    if not dates:
        return 0
    limit = (datetime.date.fromisoformat(max(dates)) - datetime.timedelta(days=kept_days)).isoformat()
    return next(i for i, b in enumerate(blocks) if b.date >= limit)


def roll(status: str, journals: Dict[str, str],
         kept_days: int = KEPT_DAYS) -> Tuple[str, Dict[str, str]]:
    """`(point d'étape allégé, {mois: texte})` pour les seuls mois qui changent. Un bloc déjà au journal
    n'y entre pas deux fois : une exécution coupée entre deux écritures se rejoue."""
    head, blocks = split(status)
    count = older_blocks(blocks, kept_days)
    changed: Dict[str, str] = {}
    kept = []
    for block in blocks[:count]:
        if not block.date:
            kept.append(block.text)          # rien ne dit son mois : il reste où il est
            continue
        month = block.date[:7]
        current = changed.get(month) or journals.get(month) or month_header(month)
        text = moved_down(block.text)
        if text not in current:
            changed[month] = current + ('' if current.endswith('\n') else '\n') + text
    return head + ''.join(kept) + ''.join(b.text for b in blocks[count:]), changed


def index_lines(base: Path) -> List[str]:
    """Une ligne par mois, le plus récent d'abord : où est passé un renvoi « PROJECT_STATUS §… »."""
    lines = []
    for month in reversed(months(base)):
        _head, blocks = split((Path(base) / month_path(month)).read_text(encoding='utf-8'))
        numbers = [int(m.group(1)) for m in (_NUMBERED.match(b.title) for b in blocks) if m]
        numbered = f", dont les sections numérotées §{min(numbers)} à §{max(numbers)}" if numbers else ''
        lines.append(f"- [{month_label(month)}](journal/{month}.md) — {len(blocks)} blocs{numbered}")
    return lines
