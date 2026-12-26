"""Les lignes OUVERTES de la doc (⏳, « à trancher », « reste »…) classées par leur ressemblance avec
un livrable : ce qu'un commit vient peut-être de SOLDER, et que personne n'a refermé.

POURQUOI (Fabien, 2026-12-26 : « améliorer le maintien à jour de la doc au fur et à mesure des
développements »). La confrontation de toute la doc au code a refermé ce jour-là plus de 400 restes et
décisions déjà soldés. `check_docs` n'en voyait aucun (0 référence cassée) : l'obsolescence était de
SENS. Cause la plus fréquente : le livrable est consigné là où il est CONSTRUIT, et la ligne qui
l'attendait, dans un autre document ou plus haut dans le même, reste ouverte.

CE QUE ÇA VAUT, mesuré le 2026-12-26 sur 103 commits passés, contre la doc telle qu'elle était JUSTE
AVANT chacun : des 136 lignes à refermer, 68 sont dans les 5 premières rendues, 98 dans les 20
premières, sur environ 2 200 énoncés ouverts. Les noms de symboles ou de fichiers touchés par le
commit, essayés d'abord, n'en retrouvaient que 22 et 33 sur 141.

⚠ C'est une AIDE À LA LECTURE, pas un verdict : plus d'une ligne sur quatre n'y est pas, et presque toutes les
lignes rendues sont légitimement ouvertes. D'où l'absence de code de sortie et de seuil nocturne.

La recherche dans la doc de l'assistant (`memory/docs_corpus`) ne convient pas ici : elle lit une base
resynchronisée chaque nuit, quand la doc vient de changer, et elle ne sait pas ce qui est ouvert.

L'IDENTIFIANT est la forme sûre, pour ce qui doit se retrouver à coup sûr (accord de Fabien, 2026-12-26) :
⏳ suivi de `decision:<nom>` ou de `reste:<nom>` entre accents graves, à UN seul endroit. Partout ailleurs
on le cite sans marque ; un message de commit qui le cite retrouve sa ligne sans classement.
"""
from __future__ import annotations

import math
import re
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Tuple

from .doc_sections import code_fence
from .docs_catalog import checked_paths, journal_paths
from .utils.text_fold import fold

#: Ce qui laisse une ligne OUVERTE. ⚠ Large exprès : une décision rendue ailleurs se cache aussi
#: souvent derrière « à trancher » ou « pas encore » que derrière une marque.
OPEN = re.compile(
    r"⏳|🔄|🔚|🔴|pas encore|à construire|rien de construit|n'existe pas|n'est PAS|à trancher"
    r"|[Dd]écisions? (?:de Fabien )?(?:attendue|demandée)|[Rr]este(?:nt)?\b.{0,3}:|à faire"
    r"|proposition|proposées")
_NAMED = r'(?:decision|reste):[a-z0-9]+(?:-[a-z0-9]+)*'
#: L'identifiant dans un document : entre accents graves, et DÉCLARÉ là où une marque le précède.
_IDENTIFIER = re.compile(rf'(?:(⏳|🔄|✅|❌)\s*)?`({_NAMED})`')
#: Un message de commit le cite nu ou entre accents graves.
_CITED = re.compile(rf'(?<![\w:-]){_NAMED}')
#: Un énoncé commence à une puce, un numéro, une ligne de table ou un titre, citation comprise.
_STARTS = re.compile(r'\s*(>\s*)?([-*|]|#{1,6}|\d+\.)\s')
#: Un bloc GÉNÉRÉ (`doc_facts`) : ses lignes se corrigent à leur source, jamais sur place.
#: ⚠ La balise OUVRE sa ligne : citée dans une phrase (ROADMAP §16.9), elle a caché à cette lecture les
#: 7 000 lignes qui la suivent, du jour de son écriture au 2026-12-26.
_GENERATED = re.compile(r'\s*<!-- (/?)WAMA:FAITS\(')
_WORD = re.compile(r'[a-z_][a-z_0-9]{3,}')
#: Un chiffre au moins : « effacee » (« effacée » sans accent) n'est fait que de lettres hexadécimales.
_SHA = re.compile(r'\b(?=[a-f]*\d)[0-9a-f]{7,40}\b')
#: Les mots que presque toutes les consignations portent : ils ne rapprochent rien.
_COMMON = frozenset(
    'avec dans pour cette leur leurs elle elles sont plus sans sous tout tous toute toutes mais encore '
    'depuis comme deux trois fait faire fabien wama docs feat reste restent etre meme quand dont aussi '
    'ainsi chaque entre apres avant'.split())
#: Au-delà, deux formes d'un même mot (« ordonnanceur », « ordonnancement ») se rejoignent.
_STEM = 9


@dataclass(frozen=True)
class OpenItem:
    """Un énoncé ouvert : son document, la ligne qui porte la marque, le titre au-dessus, le texte."""
    doc: str
    line: int
    title: str
    opening: str
    text: str


@dataclass(frozen=True)
class Named:
    """Un reste ou une décision qui porte un identifiant, à la ligne qui le DÉCLARE."""
    name: str
    mark: str
    doc: str
    line: int
    title: str
    #: Ce qui suit l'identifiant dans son paragraphe : la question elle-même.
    text: str

    @property
    def is_open(self) -> bool:
        return self.mark in '⏳🔄'


def words(text: str) -> List[str]:
    """Les mots COMPARABLES d'un texte. Un nom de code compte entier ET par ses morceaux
    (`batch_plan` rejoint « plan ») ; un sha ne rapproche rien ; moins de quatre lettres non plus
    (« lot », « OCR ») : trop fréquents ici."""
    out = []
    for word in _WORD.findall(_SHA.sub(' ', fold(text))):
        if word in _COMMON:
            continue
        if '_' in word:
            out.append(word)
            out += [part[:_STEM] for part in word.split('_') if len(part) > 3]
        else:
            out.append(word[:_STEM])
    return out


def _blank(line: str) -> bool:
    return not line.strip(' >\t')


def _written_lines(text: str) -> List[str]:
    """Les lignes, blocs de code et blocs générés vidés : ils bornent le paragraphe qui les touche."""
    lines, fence, generated = [], '', False
    for line in text.splitlines():
        is_fence, fence = code_fence(line, fence)
        mark = _GENERATED.match(line)
        generated = not mark.group(1) if mark else generated
        lines.append('' if is_fence or fence or generated or mark else line)
    return lines


def named_items(doc: str, text: str) -> Tuple[List[Named], List[Tuple[str, int]]]:
    """`(déclarations, citations)` des identifiants d'un document."""
    lines, title, declared, cited = _written_lines(text), '', [], []
    for i, line in enumerate(lines):
        if line.startswith('#'):
            title = line.lstrip('# ').strip()
        for found in _IDENTIFIER.finditer(line):
            mark, name = found.groups()
            if not mark:
                cited.append((name, i + 1))
                continue
            rest, end = [line[found.end():]], i + 1
            while end < len(lines) and not _blank(lines[end]) and not _STARTS.match(lines[end]):
                rest.append(lines[end].strip(' >'))
                end += 1
            declared.append(Named(name, mark, doc, i + 1, title, ' '.join(rest).strip()))
    return declared, cited


def named_in_docs(base: Path) -> Tuple[List[Named], List[Tuple[str, int, str]]]:
    """`(déclarations, défauts)` sur toute la doc de construction, journaux exclus : un bloc daté CITE ce
    qui était ouvert ce jour-là. Un défaut : `(document, ligne, message)`."""
    declared, cited, defects, first = [], [], [], {}
    for name, text in _live_docs(base):
        here, there = named_items(name, text)
        declared += here
        cited += [(name, line, identifier) for identifier, line in there]
    for item in declared:
        home = first.setdefault(item.name, item)
        if home is not item:
            defects.append((item.doc, item.line, f"`{item.name}` déjà déclaré à {home.doc}:{home.line} — "
                                                 f"une seule marque, ailleurs une citation sans marque"))
    defects += [(doc, line, f"`{identifier}` cité, déclaré nulle part")
                for doc, line, identifier in cited if identifier not in first]
    return declared, defects


def named_by(message: str, declared: Iterable[Named]) -> List[Named]:
    """Les restes et décisions encore OUVERTS que cite un message de commit."""
    names = set(_CITED.findall(message))
    return [item for item in declared if item.name in names and item.is_open]


def open_items(doc: str, text: str) -> List[OpenItem]:
    """Les énoncés ouverts d'un document, un par paragraphe ou par puce."""
    lines, items, title, last = _written_lines(text), [], '', -1
    for i, line in enumerate(lines):
        if line.startswith('#'):
            title = line.lstrip('# ').strip()
        if i <= last or not OPEN.search(line):
            continue
        start = i
        while start and not _blank(lines[start - 1]) and not _STARTS.match(lines[start]):
            start -= 1
        last = i
        while last + 1 < len(lines) and not _blank(lines[last + 1]) and not _STARTS.match(lines[last + 1]):
            last += 1
        items.append(OpenItem(doc, i + 1, title, line.strip(), ' '.join(lines[start:last + 1])))
    return items


class Ranking:
    """Le classement, préparé une fois pour N livrables (une plage de commits)."""

    def __init__(self, items: Iterable[OpenItem]):
        self.items = list(items)
        counts = [Counter(words(f'{i.title} {i.text}')) for i in self.items]
        seen = Counter(word for count in counts for word in count)
        self._weight = {w: math.log(len(counts) / n) for w, n in seen.items()}
        self._vectors: List[Dict[str, float]] = []
        for count in counts:
            vector = {w: (1 + math.log(n)) * self._weight[w] for w, n in count.items()}
            size = math.sqrt(sum(v * v for v in vector.values())) or 1.0
            self._vectors.append({w: v / size for w, v in vector.items()})

    def closest(self, delivered: str, limit: int = 20,
                written: Iterable[str] = ()) -> List[Tuple[float, OpenItem]]:
        """Les énoncés ouverts les plus proches du texte d'un livrable, le plus proche d'abord — sauf
        ceux que le livrable vient d'écrire (`written`) : ils lui ressemblent par construction."""
        own = set(written)
        query = {w: (1 + math.log(n)) * self._weight[w]
                 for w, n in Counter(words(delivered)).items() if w in self._weight}
        scored = [(sum(v * vector[w] for w, v in query.items() if w in vector), item)
                  for vector, item in zip(self._vectors, self.items) if item.opening not in own]
        scored = [pair for pair in scored if pair[0] > 0]
        return sorted(scored, key=lambda pair: (-pair[0], pair[1].doc, pair[1].line))[:limit]


def _live_docs(base: Path) -> Iterable[Tuple[str, str]]:
    """La doc de construction, sans les journaux : leurs blocs datés ne se réécrivent pas."""
    journals = journal_paths()
    for name in checked_paths():
        doc = base / name
        if name not in journals and doc.is_file():
            yield name, doc.read_text(encoding='utf-8', errors='replace')


def open_ranking(base: Path) -> Ranking:
    """Le classement sur toute la doc de construction."""
    return Ranking(item for name, text in _live_docs(base) for item in open_items(name, text))


def _git(base: Path, *args) -> str:
    done = subprocess.run(['git', *args], cwd=str(base), capture_output=True)
    if done.returncode:
        raise ValueError("ni un commit, ni une plage, ni un fichier — "
                         + done.stderr.decode('utf-8', 'replace').strip()[:200])
    return done.stdout.decode('utf-8', 'replace')


def deliverables(base: Path, designated: str) -> List[Tuple[str, str, Iterable[str]]]:
    """(nom, texte, lignes de doc qu'il a écrites) de chaque livrable : un message pas encore commité
    (un fichier), un commit, une plage. `ValueError` si ce n'est rien de tout cela."""
    message = Path(designated) if Path(designated).is_absolute() else base / designated
    if designated and message.is_file():
        return [(message.name, message.read_text(encoding='utf-8', errors='replace'), ())]
    if not designated or designated.startswith('-'):
        raise ValueError(f"« {designated} » n'est ni un commit ni un fichier")
    one, found = [] if '..' in designated else ['-1'], []
    for commit in _git(base, 'log', *one, '--format=%h %s%n%b%x00', designated, '--').split('\0'):
        if commit.strip():
            sha, text = commit.strip().split(' ', 1)
            diff = _git(base, 'show', '--format=', '-U0', sha, '--', '*.md')
            found.append((commit.strip().splitlines()[0], text,
                          {line[1:].strip() for line in diff.splitlines() if line[:1] == '+'}))
    return found
