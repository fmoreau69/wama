"""Les lignes OUVERTES de la doc (⏳, « à trancher », « reste »…) classées par leur ressemblance avec
un livrable : ce qu'un commit vient peut-être de SOLDER, et que personne n'a refermé.

POURQUOI (Fabien, 2026-12-26 : « améliorer le maintien à jour de la doc au fur et à mesure des
développements »). La confrontation de toute la doc au code a refermé ce jour-là plus de 400 restes et
décisions déjà soldés. `check_docs` n'en voyait aucun (0 référence cassée) : l'obsolescence était de
SENS. Cause la plus fréquente : le livrable est consigné là où il est CONSTRUIT, et la ligne qui
l'attendait, dans un autre document ou plus haut dans le même, reste ouverte.

CE QUE ÇA VAUT, mesuré le 2026-12-26 sur 103 commits passés, contre la doc telle qu'elle était JUSTE
AVANT chacun : des 136 lignes à refermer, 68 sont dans les 5 premières rendues, 101 dans les 20
premières, sur environ 2 500 paragraphes ouverts. Les noms de symboles ou de fichiers touchés par le
commit, essayés d'abord, n'en retrouvaient que 22 et 33 sur 141.

⚠ C'est une AIDE À LA LECTURE, pas un verdict : une ligne sur quatre n'y est pas, et presque toutes les
lignes rendues sont légitimement ouvertes. D'où l'absence de code de sortie et de seuil nocturne.

La recherche par le SENS (`memory/docs_corpus`, corpus système de l'assistant) ne convient pas ici :
il lui faut le service de vecteurs et une base resynchronisée, et elle ne sait pas ce qui est ouvert.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from typing import Dict, Iterable, List, Tuple

from .doc_sections import code_fence
from .utils.text_fold import fold

#: Ce qui laisse une ligne OUVERTE. ⚠ Large exprès : une décision rendue ailleurs se cache aussi
#: souvent derrière « à trancher » ou « pas encore » que derrière une marque.
OPEN = re.compile(
    r"⏳|🔄|🔚|🔴|pas encore|à construire|rien de construit|n'existe pas|n'est PAS|à trancher"
    r"|[Dd]écisions? (?:de Fabien )?(?:attendue|demandée)|[Rr]este(?:nt)?\b.{0,3}:|à faire"
    r"|proposition|proposées")
#: Un énoncé commence à une puce, un numéro, une ligne de table ou un titre, citation comprise.
_STARTS = re.compile(r'\s*(>\s*)?([-*|#]|\d+\.)\s')
_WORD = re.compile(r'[a-z_][a-z_0-9]{3,}')
_SHA = re.compile(r'[0-9a-f]{8,40}')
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


def words(text: str) -> List[str]:
    """Les mots COMPARABLES d'un texte. Un nom de code compte entier ET par ses morceaux
    (`batch_plan` rejoint « plan ») ; un sha ne rapproche rien."""
    out = []
    for word in _WORD.findall(fold(text)):
        if word in _COMMON or _SHA.fullmatch(word):
            continue
        if '_' in word:
            out.append(word)
            out += [part[:_STEM] for part in word.split('_') if len(part) > 3]
        else:
            out.append(word[:_STEM])
    return out


def _blank(line: str) -> bool:
    return not line.strip(' >\t')


def open_items(doc: str, text: str) -> List[OpenItem]:
    """Les énoncés ouverts d'un document, un par paragraphe ou par puce, hors blocs de code."""
    lines, items, title, fence, last = text.splitlines(), [], '', '', -1
    for i, line in enumerate(lines):
        is_fence, fence = code_fence(line, fence)
        if is_fence or fence:
            continue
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

    def closest(self, delivered: str, limit: int = 20) -> List[Tuple[float, OpenItem]]:
        """Les énoncés ouverts les plus proches du texte d'un livrable, le plus proche d'abord."""
        query = {w: (1 + math.log(n)) * self._weight[w]
                 for w, n in Counter(words(delivered)).items() if w in self._weight}
        scored = [(sum(v * vector[w] for w, v in query.items() if w in vector), item)
                  for vector, item in zip(self._vectors, self.items)]
        scored = [pair for pair in scored if pair[0] > 0]
        return sorted(scored, key=lambda pair: (-pair[0], pair[1].doc, pair[1].line))[:limit]
