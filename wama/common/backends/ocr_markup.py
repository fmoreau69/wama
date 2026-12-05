"""Le BALISAGE qu'un modèle d'OCR rend (HTML de mise en page) → le Markdown que WAMA lit et édite.

Chandra rend chaque page en HTML : des blocs `<div data-bbox=… data-label=…>`, des titres, des
tableaux, `<del>` pour un mot RATURÉ. Jusqu'au 2026-12-04 ce HTML partait tel quel au process de mise
en forme, un modèle de langage qui ne voit pas la page : les mots barrés de la note revenaient en
**gras**. La conversion est une règle, pas un jugement — aucun modèle ici.

Un mot raturé reste LU et marqué raturé (`~~mot~~`) : l'effacer serait décider à la place de qui relit.
"""
import re

#: Une sortie est du balisage quand elle COMMENCE par une balise de bloc et finit par une balise : un
#: Markdown qui porte un `<table>` au milieu (olmOCR) n'en est pas.
_MARKUP = re.compile(r'^\s*<(div|p|h[1-6]|table|ul|ol|br|hr|section|header|footer)\b.*>\s*$', re.S | re.I)

_BLOCKS = {'div', 'p', 'section', 'header', 'footer', 'article', 'main', 'form', 'figure',
           'figcaption', 'blockquote', 'table', 'ul', 'ol', 'hr', 'pre',
           'h1', 'h2', 'h3', 'h4', 'h5', 'h6'}
_MARKS = {'b': '**', 'strong': '**', 'i': '*', 'em': '*', 'del': '~~', 's': '~~', 'strike': '~~'}


def is_markup(text: str) -> bool:
    return bool(_MARKUP.match(text or ''))


def _spaced(mark: str, text: str) -> str:
    """`mark` autour de `text`, ses espaces de bord dehors (Markdown ne lit pas `** mot**`)."""
    core = text.strip()
    if not core:
        return text
    lead = text[:len(text) - len(text.lstrip())]
    return f"{lead}{mark}{core}{mark}{text[len(text.rstrip()):]}"


def _inline(node) -> str:
    """Le texte d'un nœud en ligne : les marques de Markdown, `<br>` en saut de ligne."""
    name = getattr(node, 'name', None)
    if name is None:
        return re.sub(r'\s+', ' ', str(node))
    if name == 'br':
        return '\n'
    if name == 'input':
        return '[x] ' if node.has_attr('checked') else '[ ] '
    if name == 'img':
        return f"[{node.get('alt')}]" if node.get('alt') else ''
    inner = ''.join(_inline(child) for child in node.children)
    if name == 'math':
        sign = '$$' if node.get('display') == 'block' else '$'
        return _spaced(sign, inner)
    if name in _MARKS:
        return '\n'.join(_spaced(_MARKS[name], line) for line in inner.split('\n'))
    if name in ('sup', 'sub') and inner.strip():
        return f'<{name}>{inner.strip()}</{name}>'
    return inner


def _tidy(text: str) -> str:
    return '\n'.join(re.sub(r'[ \t]+', ' ', line).strip() for line in text.split('\n')).strip('\n')


def _table(node) -> str:
    """Un tableau simple en Markdown ; un tableau à cellules fusionnées reste en HTML, sans ses
    attributs de mise en page — le Markdown ne sait pas le dire."""
    rows = [row.find_all(['td', 'th']) for row in node.find_all('tr')]
    rows = [cells for cells in rows if cells]
    if not rows:
        return ''
    if any(cell.has_attr('colspan') or cell.has_attr('rowspan') for cells in rows for cell in cells):
        for tag in [node, *node.find_all(True)]:
            tag.attrs = {k: v for k, v in tag.attrs.items() if k in ('colspan', 'rowspan')}
        return str(node)
    lines = [[_tidy(_inline(cell)).replace('\n', '<br>').replace('|', '\\|') for cell in cells]
             for cells in rows]
    width = max(map(len, lines))
    lines = [line + [''] * (width - len(line)) for line in lines]
    out = ['| ' + ' | '.join(line) + ' |' for line in lines]
    out.insert(1, '|' + ' --- |' * width)
    return '\n'.join(out)


def _list(node, depth: int = 0) -> str:
    out = []
    for rank, entry in enumerate(node.find_all('li', recursive=False), start=1):
        nested = [c for c in entry.children if getattr(c, 'name', None) in ('ul', 'ol')]
        text = _tidy(''.join(_inline(c) for c in entry.children if c not in nested))
        bullet = f'{rank}. ' if node.name == 'ol' else '- '
        pad = '  ' * depth
        out.append(pad + bullet + text.replace('\n', f"\n{pad}{' ' * len(bullet)}"))
        out += [_list(c, depth + 1) for c in nested]
    return '\n'.join(out)


def _blocks(node) -> list:
    """Les blocs Markdown d'un conteneur, dans l'ordre ; le texte en ligne entre deux blocs en est un."""
    out, line = [], ''

    def flush():
        nonlocal line
        if _tidy(line).strip():
            out.append(_tidy(line))
        line = ''

    for child in node.children:
        name = getattr(child, 'name', None)
        if name not in _BLOCKS:
            line += _inline(child)
            continue
        flush()
        if name == 'hr':
            out.append('---')
        elif name == 'table':
            out.append(_table(child))
        elif name in ('ul', 'ol'):
            out.append(_list(child))
        elif name == 'pre':
            out.append(f"```\n{child.get_text().strip()}\n```")
        elif re.fullmatch(r'h[1-6]', name):
            out.append('#' * int(name[1]) + ' ' + _tidy(_inline(child)).replace('\n', ' '))
        else:
            out += _blocks(child)
    flush()
    return [block for block in out if block.strip()]


def markup_to_markdown(text: str) -> str:
    """Le Markdown d'une sortie de balisage (`is_markup`) ; tout autre texte revient tel quel."""
    if not is_markup(text):
        return text
    from bs4 import BeautifulSoup
    return '\n\n'.join(_blocks(BeautifulSoup(text, 'html.parser'))).strip()


def read_text(raw: str) -> str:
    """Le TEXTE LU d'une sortie de moteur d'OCR, tel que le Reader le garde : le `natural_text` du
    JSON d'olmOCR, une page rendue en balisage devenue Markdown, tout autre texte tel quel.

    Sorti de `reader/tasks.py` le 2026-12-05 : le banc OCR (`bench`, protocole `ocr`) mesure ce que
    le Reader garde, il ne doit pas en tenir une seconde copie."""
    if not raw:
        return raw
    stripped = raw.strip()
    if stripped.startswith('{'):
        import json
        try:
            data = json.loads(stripped)
            if isinstance(data, dict) and 'natural_text' in data:
                return data['natural_text']
        except Exception:
            pass
    return markup_to_markdown(raw)
