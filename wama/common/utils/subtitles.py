"""Des lignes DATÉES rendues en sous-titres, SRT ou WebVTT — une écriture pour tout WAMA (2026-12-04,
décision de Fabien : « est-ce qu'il y aurait du sens à exporter les paroles en srt pour sous-titrer un
clip musical », puis « ok » pour un seul rendu commun, que le Transcriber prend aussi).

Le Transcriber l'écrivait en trois endroits (son téléchargement, le fichier qu'il range, l'outil des
corpus de référence), et déclarait produire du VTT sans rien qui l'écrive. Trois choses ici, sans modèle
ni base :

  `render_subtitles`  des répliques `{start, end, text, speaker?, language?}` en SRT ou en VTT — la forme
                      que relit `transcript_documents.parse_cues` ;
  `word_lines`        des MOTS horodatés en lignes lisibles (ce que montre aussi la face d'une étape) ;
  `lyric_cues`        des mots ENTENDUS et le texte CORRIGÉ de la même chanson en répliques : les mots
                      de l'utilisateur, aux heures de l'écoute.

Un fichier de mots horodatés (`{words: [{word, start, end}]}`, `ProcessSpec.result_format='timed_words'`)
s'emporte dans les formats de `TIMED_WORDS_FORMATS` : ce qu'est `SCORE_FORMATS` à une partition.
"""
from __future__ import annotations

import html
import json
import logging
import re

from wama.common.utils.durations import srt_timestamp

logger = logging.getLogger(__name__)

SUBTITLE_FORMATS = ('srt', 'vtt')
#: Le menu d'un fichier de mots horodatés : les sous-titres, puis le fichier tel quel.
TIMED_WORDS_FORMATS = (*SUBTITLE_FORMATS, 'json')

#: La ressemblance (part des mots communs) à partir de laquelle un passage entendu EST une ligne écrite,
#: aux mots près que l'utilisateur a corrigés : un mot sur quatre, jamais un mot sur deux.
SAME_LINE = 0.6
#: De combien de mots un passage peut être plus court ou plus long que la ligne écrite.
SLACK = 3
#: Ce que coûte au découpage un mot sans correspondance (un mot commun rapporte 2).
LEFT_OUT = 0.5
#: … et ce que coûte un mot entendu que la ligne effacerait, ou un morceau de ligne entendue laissé seul :
#: « Put your », écrit sur sa ligne, ne coupe pas chaque « Put your hands up » (mesuré sur une vraie
#: chanson : 104 répliques pour 78 lignes entendues, 79 depuis).
CUT = 12
#: Le silence (secondes) qu'une ligne écrite n'enjambe pas : elle resterait à l'écran tout ce temps. Elle
#: revient avec la voix.
SILENCE = 5.0

#: Une balise de section (`[Chorus]`), seule sur sa ligne ou devant ses mots : elle n'est pas chantée.
_TAG = re.compile(r'\[[^\]\n]*\]')
#: Les écritures SANS espaces (chinois, japonais) : un mot y est un signe, avec la ponctuation qui le suit.
_SIGN = r'[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]'
_UNIT = re.compile(rf'{_SIGN}[^\w\s]*|(?:(?!{_SIGN}).)+', re.DOTALL)
_SIGN_AT_END = re.compile(rf'{_SIGN}[^\w\s]*$')


def render_subtitles(cues, fmt: str) -> str:
    """Le fichier `fmt` (`SUBTITLE_FORMATS`) des répliques `cues`, numérotées dans leur ordre. Le
    locuteur s'écrit `[Nom] ` en SRT (qui n'a rien pour lui) et `<v Nom>` en VTT, la langue d'une
    réplique `<lang xx>` en VTT seulement. Lève `ValueError` pour un autre format."""
    if fmt not in SUBTITLE_FORMATS:
        raise ValueError(f'format de sous-titres inconnu : {fmt}')
    vtt = fmt == 'vtt'
    blocks = ['WEBVTT\n'] if vtt else []
    for rank, cue in enumerate(cues, 1):
        # Une ligne vide FERME une réplique : le reste de son texte serait perdu à la relecture.
        text = re.sub(r'\n\s*\n', '\n', str(cue.get('text') or ''))
        times = f"{srt_timestamp(cue['start'])} --> {srt_timestamp(cue['end'])}"
        speaker = cue.get('speaker') or ''
        if vtt:
            times, text = times.replace(',', '.'), html.escape(text, quote=False)
            if cue.get('language'):
                text = f"<lang {cue['language']}>{text}</lang>"
            if speaker:
                text = f'<v {html.escape(speaker, quote=False)}>{text}</v>'
        elif speaker:
            text = f'[{speaker}] {text}'
        blocks.append(f'{rank}\n{times}\n{text}\n')
    return '\n'.join(blocks)


def word_lines(words, gap: float = 1.2, longest: int = 14) -> list:
    """Des MOTS HORODATÉS (`[{word, start, end}]`) en lignes lisibles — des listes de mots : une ligne
    s'arrête à une ponctuation de fin de phrase, à un silence de plus de `gap` secondes, ou à `longest`
    mots. Les mots vides sont sautés ; un mot sans heure prend celle où le précédent finit."""
    lines, current = [], []
    for item in words or ():
        word = str((item or {}).get('word') or '').strip()
        if not word:
            continue
        before = current[-1]['end'] if current else lines[-1][-1]['end'] if lines else 0.0
        start = float(before if item.get('start') is None else item['start'])
        end = max(start, float(item.get('end') or start))
        if current and (start - current[-1]['end'] > gap or len(current) >= longest):
            lines.append(current)
            current = []
        current.append({'word': word, 'start': start, 'end': end,
                        **({'glued': True} if item.get('glued') else {})})
        if word[-1] in '.!?…。！？':
            lines.append(current)
            current = []
    return lines + [current] if current else lines


def _units(words) -> list:
    """Les mots `[{word, start?, end?}]`, ceux d'une écriture sans espaces coupés signe à signe (leur durée
    se partage, `glued` dit un signe du même mot) : une ligne chinoise se compare comme une autre."""
    units = []
    for item in words or ():
        parts = _UNIT.findall(str((item or {}).get('word') or '').strip())
        if len(parts) < 2:
            units.append(item)
            continue
        start, end = item.get('start'), item.get('end')
        step = (float(end) - float(start)) / len(parts) if start is not None and end is not None else 0.0
        units += [{'word': part, 'glued': rank > 0,
                   **({} if start is None else {'start': float(start) + rank * step,
                                                'end': float(start) + (rank + 1) * step})}
                  for rank, part in enumerate(parts)]
    return units


def unspaced(before: str, after: str) -> bool:
    """Deux bouts de texte se touchent sans espace : `before` finit et `after` commence par un signe d'une
    écriture qui n'en met pas."""
    return bool(_SIGN_AT_END.search(before) and re.match(_SIGN, after))


def _said(line: list) -> str:
    """Le texte d'une ligne de mots : une espace entre deux, sauf dans une écriture qui n'en met pas."""
    text = ''
    for w in line:
        joined = w.get('glued') or unspaced(text, w['word'])
        text += w['word'] if joined or not text else f" {w['word']}"
    return text


def _cue(line: list) -> dict:
    return {'start': line[0]['start'], 'end': line[-1]['end'], 'text': _said(line)}


def lyric_cues(words, text: str = '') -> list:
    """Les répliques des mots ENTENDUS `words`. `text` — le contenu que l'utilisateur a relu (le champ
    « Paroles ») — donne ses mots, partout où c'est bien ce qu'on entend : chaque passage entendu prend la
    ligne écrite qui lui ressemble (`SAME_LINE`), aux heures de l'écoute. Un refrain écrit une fois et
    chanté trois l'est donc trois fois, corrigé ; ce qui n'est écrit nulle part (un texte réécrit pour une
    reprise, une phrase ajoutée au chant) garde les mots de l'écoute : rien de chanté ne manque. Les
    balises de section (`[Chorus]`) ne sont pas chantées."""
    lines = word_lines(_units(words))
    heard = [w for line in lines for w in line]
    written = {_said(piece): [w['word'] for w in piece]
               for line in _TAG.sub(' ', str(text or '')).splitlines()
               for piece in word_lines(_units({'word': word} for word in line.split()))}
    cues, run = [], []
    for at, length, line in _passages(lines, written):
        if line is None:
            run.append(heard[at])
            continue
        cues += [_cue(part) for part in word_lines(run)]
        run = []
        cues.append({'start': heard[at]['start'], 'end': heard[at + length - 1]['end'], 'text': line})
    cues += [_cue(part) for part in word_lines(run)]
    return _one_at_a_time(cues)


def _one_at_a_time(cues: list) -> list:
    """Jamais deux répliques à l'écran, et une fin toujours APRÈS le début (WebVTT l'exige) : deux
    répliques dites au même instant n'en font qu'une, à deux lignes."""
    out = []
    for cue in cues:
        if out and cue['start'] < out[-1]['start'] + 0.001:     # l'heure s'écrit à la milliseconde
            out[-1]['text'] += '\n' + cue['text']
            out[-1]['end'] = max(out[-1]['end'], cue['end'])
        else:
            out.append(cue)
    for cue, following in zip(out, [*out[1:], None]):
        if cue['end'] < cue['start'] + 0.001:                   # un mot sans durée se lit quand même
            cue['end'] = cue['start'] + 0.5
        if following:
            cue['end'] = min(cue['end'], following['start'])
    return out


def _passages(lines_heard: list, written: dict) -> list:
    """`[(rang, longueur, ligne)]` : les mots des lignes entendues découpés en passages qui sont une ligne
    de `written` (`{ligne: ses mots}`) — celle qui leur ressemble le plus —, ou mot à mot (`ligne` None) quand aucune ne l'est.
    Le meilleur découpage de l'ENSEMBLE (programmation dynamique, du dernier mot au premier) : choisir
    passage après passage prendrait la fin d'une ligne pour le début de la suivante."""
    from rapidfuzz.distance import Indel
    from wama.common.services.text_metrics import comparable_words
    signs: dict = {}

    def signed(words):                  # un signe par mot : deux suites de mots se comparent en chaînes
        return ''.join(signs.setdefault(''.join(comparable_words(word)), chr(0x4E00 + len(signs)))
                       for word in words)
    heard = [w for line in lines_heard for w in line]
    sound, total = signed(w['word'] for w in heard), len(heard)
    lines = [(line, signed(words)) for line, words in written.items()]
    unbroken = [1] * (total + 1)                # combien de mots à la suite sans enjamber un silence
    for at in range(total - 2, -1, -1):
        if heard[at + 1]['start'] - heard[at]['end'] <= SILENCE:
            unbroken[at] = unbroken[at + 1] + 1
    edges, rank = {0}, 0
    for line in lines_heard:
        rank += len(line)
        edges.add(rank)
    # Deux valeurs par rang : la suite commence par une ligne écrite, ou par un mot laissé tel quel.
    # Passer de l'une à l'autre AU MILIEU d'une ligne entendue en laisse un morceau seul à l'écran.
    nothing = float('-inf')
    by_line, by_word = [(nothing, 1, None)] * total + [(0.0, 0, None)], [nothing] * total + [0.0]
    for at in range(total - 1, -1, -1):
        by_word[at] = max(by_word[at + 1], by_line[at + 1][0] - (0 if at + 1 in edges else CUT)) - LEFT_OUT
        for line, signs_of_line in lines:
            size = len(signs_of_line)
            for length in range(max(1, size - SLACK), min(unbroken[at], size + SLACK) + 1):
                common = Indel.similarity(signs_of_line, sound[at:at + length]) / 2
                if 2 * common < SAME_LINE * (size + length):
                    continue
                # Un mot écrit À LA PLACE d'un mot entendu est une correction : elle ne coûte presque
                # rien. Un mot entendu que la ligne EFFACERAIT coûte autant qu'un morceau laissé seul.
                fewer, more = sorted((size - common, length - common))
                after = at + length
                value = (max(by_line[after][0], by_word[after] - (0 if after in edges else CUT))
                         + 2 * common - 0.3 * fewer - (more - fewer) * (LEFT_OUT if size > length else CUT))
                if value > by_line[at][0]:
                    by_line[at] = (value, length, line)
    out, at, written_before = [], 0, None
    while at < total:
        cut = 0 if at in edges else CUT
        if (by_line[at][0] - (cut if written_before is False else 0)
                > by_word[at] - (cut if written_before else 0)):
            _value, length, line = by_line[at]
        else:
            length, line = 1, None
        out.append((at, length, line))
        at, written_before = at + length, line is not None
    return out


def render_timed_words(path, fmt: str, text: str = ''):
    """`(extension, octets)` d'un fichier de mots horodatés au format `fmt` (`TIMED_WORDS_FORMATS`), ou
    None en le journalisant : un ⬇ ou une archive ne tombe pas en erreur pour UN fichier (l'idiome de
    `score_export.rendered_or_none`). `text` : le contenu relu de la card (`lyric_cues`)."""
    try:
        with open(path, 'rb') as handle:
            data = handle.read()
        if fmt == 'json':
            return fmt, data
        found = json.loads(data.decode('utf-8'))
        cues = lyric_cues(found.get('words') if isinstance(found, dict) else found, text)
        return (fmt, render_subtitles(cues, fmt).encode('utf-8')) if cues else None
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        logger.warning('[sous-titres] %s non rendu en %s : %s', path, fmt, error)
        return None
