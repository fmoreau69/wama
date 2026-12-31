"""
Lecture d'une transcription PRODUITE AILLEURS — SRT, VTT, ou document à tours de parole
(TXT, MD, DOCX, PDF ; exports Sonal compris).

Sert les deux ports du RÉSULTAT du transcriber (`app_registry.app_result_ports`) :
`reference_result` (la sortie lui est comparée) et `work_result` (il tient lieu de
transcription). Rendu : des segments à la forme de `segments_json`
(`speaker_id`, `start_time`, `end_time`, `text`), dont les temps valent `None` quand le
document n'en porte pas — c'est l'alignement forcé, plus tard, qui les placera.

LA RÈGLE DE LECTURE — ce qui est de la parole, et ce qui n'en est pas.
Un document de transcription mêle la parole et son habillage : titre, en-tête d'export,
métadonnées, thématiques, résumé, notes. Compter l'habillage comme de la parole fausserait
toute mesure (un WER contre un titre qu'on n'a jamais prononcé). D'où :
  • est de la parole ce qui suit un LABEL DE LOCUTEUR (`Speaker 1 :`, `SPEAKER_00:`,
    `[Nom]  0:12—0:40` des exports WAMA), jusqu'au label suivant ;
  • un SÉPARATEUR (`=====`, `*****`) ou un EN-TÊTE D'EXTRAIT Sonal clôt le tour en cours ;
  • ce qui n'est sous aucun label est HORS PAROLE : il est rendu (`outside_speech`), jamais
    compté ;
  • EXCEPTION — un document SANS AUCUN label est une transcription sans locuteurs : tout son
    texte est de la parole (sinon on perdrait tout).

⚠ Les labels reconnus sont VOLONTAIREMENT étroits : `Nom :` en général ne l'est pas. Un en-tête
Sonal porte « Caractéristiques : » et « Observations : », qu'un motif large prendrait pour des
locuteurs — et leur contenu compterait comme de la parole. Une convention de labels de plus
s'ajoute à `_SPEAKER_LABEL`, jamais par un motif « tout ce qui finit par deux-points ».

⚠ Un crochet seul (`[rires]`) n'est PAS un locuteur : c'est une annotation de verbatim. Le
label entre crochets n'est reconnu que suivi d'une plage de temps (la forme des exports WAMA).
"""
from __future__ import annotations

import html
import os
import re
from dataclasses import dataclass, field
from typing import List, Optional

from wama.transcriber.utils.speakers import display_speaker, normalize_speaker_label

#: Extensions lues. Les formats texte : les DOCUMENTS de la couche texte commune, lus par elle
#: (`document_text.SUPPORTED_EXTS`, `read_text`) — recopiés ici jusqu'au 2026-12-15 (R299).
from wama.common.utils.document_text import SUPPORTED_EXTS as TEXT_EXTENSIONS  # noqa: E402

TIMED_EXTENSIONS = ('.srt', '.vtt')
SUPPORTED_EXTENSIONS = TIMED_EXTENSIONS + TEXT_EXTENSIONS

_TIME = r'\d{1,2}(?::\d{2}){1,2}(?:[.,]\d{1,3})?'

#: La fin d'une réplique dont on ne sait pas l'heure (99:59:59).
_UNTIMED_END = 359999

_SEPARATOR = re.compile(r'^\s*([=*_~#-])\1{4,}\s*$')

# Sonal : « 1 - 00:00 > 10:56 [ Pas de thématique] » — un EXTRAIT, borné dans le temps.
_EXTRACT_HEADER = re.compile(
    rf'^\s*(\d+)\s*-\s*({_TIME})\s*>\s*({_TIME})\s*(?:\[\s*(.*?)\s*\])?\s*$')

# « Speaker 1 : texte », « SPEAKER_00: », « Locuteur 2 : », « Intervenant 3 : » — le texte peut
# suivre sur la même ligne ou sur les suivantes.
_SPEAKER_LABEL = re.compile(
    r'^\s*((?:speaker|locuteur|intervenant|spk)[\s_-]*\d+)\s*:\s*(.*)$', re.IGNORECASE)

# Exports WAMA (DOCX, TXT) : « [SPEAKER_00]  0:12—0:40 » — crochet SUIVI d'une plage de temps.
_BRACKET_LABEL = re.compile(
    rf'^\s*\[([^\]]{{1,60}})\]\s+({_TIME})\s*[—–-]\s*({_TIME})\s*(.*)$')

_CUE_TIMING = re.compile(rf'^\s*({_TIME})\s*-->\s*({_TIME})')
_VTT_VOICE = re.compile(r'^<v(?:\.[^\s>]*)?\s+([^>]+)>(.*?)(?:</v>)?$')
_SRT_SPEAKER_PREFIX = re.compile(r'^\[([^\]]{1,60})\]\s*(.*)$')
_MARKUP = re.compile(r'<[^>]+>')
# Balise de LANGUE de WebVTT (`<lang fr>…</lang>`, standard) : la langue de la réplique.
_VTT_LANGUAGE = re.compile(r'<lang\s+([A-Za-z]{2,3})(?:-[\w-]+)?>')


@dataclass
class TranscriptDocument:
    """Une transcription lue : sa parole (segments), et ce qui n'en est pas."""

    format: str                                     # 'srt' | 'vtt' | 'text'
    segments: List[dict] = field(default_factory=list)
    #: Extraits Sonal : bornes GROSSIÈRES d'une portion d'audio, pas des temps de segments.
    windows: List[dict] = field(default_factory=list)
    #: Lignes hors parole (titre, en-tête, titres d'extraits) — rendues, jamais comptées.
    outside_speech: List[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """La parole seule, en un texte — ce que compare une métrique."""
        return ' '.join(s['text'] for s in self.segments if s['text']).strip()

    @property
    def is_timed(self) -> bool:
        """Chaque segment porte ses temps (SRT/VTT) — sinon il faudra les aligner."""
        return bool(self.segments) and all(s['start_time'] is not None for s in self.segments)

    @property
    def transcribed_windows(self) -> List[dict]:
        """Les extraits qui portent de la parole. Un export Sonal peut en laisser VIDES (mesuré le
        2026-09-30 : 4 extraits sur 21, ~8 min, dans un entretien de 2 h 22) — ce que le moteur
        y entend n'a alors rien en face, et ne doit pas compter comme un ajout."""
        spoken = {s.get('window') for s in self.segments if s.get('text')}
        return [w for position, w in enumerate(self.windows) if position in spoken]


def parse_timecode(value: str) -> Optional[float]:
    """« 01:02:03,500 », « 02:03.5 », « 10:56 » → secondes. None si illisible."""
    parts = (value or '').strip().replace(',', '.').split(':')
    try:
        numbers = [float(p) for p in parts]
    except ValueError:
        return None
    if not 2 <= len(numbers) <= 3:
        return None
    seconds = 0.0
    for n in numbers:
        seconds = seconds * 60 + n
    return seconds


def read_transcript_document(path: str) -> TranscriptDocument:
    """Lit une transcription externe. Lève ValueError sur une extension non prise en charge."""
    ext = os.path.splitext(path)[1].lower()
    if ext in TIMED_EXTENSIONS:
        return parse_cues(_read_text_file(path), 'vtt' if ext == '.vtt' else 'srt')
    if ext in TEXT_EXTENSIONS:
        # Le lecteur de documents COMMUN (txt/md/pdf/docx), celui que lit déjà
        # `reference_comprehension` pour les documents de référence — jamais un 4ᵉ. Pas celui
        # des fichiers de LOT (`extract_batch_file_text`), qu'une transcription n'est pas.
        from wama.common.utils.document_text import read_text
        return parse_speaker_turns(read_text(path))
    raise ValueError(f"Format de transcription non pris en charge : {ext or '(sans extension)'}")


def _read_text_file(path: str) -> str:
    with open(path, 'rb') as handle:
        raw = handle.read()
    for encoding in ('utf-8-sig', 'cp1252'):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode('utf-8', errors='replace')


def _segment(speaker, text, start=None, end=None, window=None) -> dict:
    seg = {'speaker_id': normalize_speaker_label(speaker), 'start_time': start,
           'end_time': end, 'text': ' '.join((text or '').split())}
    if window is not None:
        seg['window'] = window
    return seg


def parse_cues(content: str, fmt: str) -> TranscriptDocument:
    """SRT / VTT : un bloc par réplique, temps exacts. Locuteur : `[Nom] ` (export SRT de WAMA)
    ou balise de voix VTT `<v Nom>`."""
    doc = TranscriptDocument(format=fmt)
    for block in re.split(r'\n\s*\n', content.replace('\r\n', '\n').replace('\r', '\n')):
        lines = [l for l in block.split('\n') if l.strip()]
        timing_at = next((i for i, l in enumerate(lines) if _CUE_TIMING.match(l)), None)
        if timing_at is None:
            continue                                    # en-tête WEBVTT, NOTE, STYLE…
        match = _CUE_TIMING.match(lines[timing_at])
        body = ' '.join(lines[timing_at + 1:]).strip()
        speaker = ''
        voice = _VTT_VOICE.match(body)
        prefix = _SRT_SPEAKER_PREFIX.match(body)
        if voice:
            speaker, body = voice.group(1), voice.group(2)
        elif prefix:
            speaker, body = prefix.group(1), prefix.group(2)
        language = _VTT_LANGUAGE.search(body)
        body = _MARKUP.sub('', body).strip()
        if fmt == 'vtt':                                # WebVTT écrit « & » et « < » en entités
            speaker, body = html.unescape(speaker), html.unescape(body)
        if body:
            segment = _segment(speaker, body, parse_timecode(match.group(1)),
                               parse_timecode(match.group(2)))
            if language:        # une référence multilingue dit la langue de chaque réplique
                segment['language'] = language.group(1).lower()
            doc.segments.append(segment)
    return doc


def parse_speaker_turns(content: str) -> TranscriptDocument:
    """Document à tours de parole (TXT/MD/DOCX/PDF, exports Sonal compris) — règle en tête."""
    doc = TranscriptDocument(format='text')
    lines = content.replace('﻿', '').replace('\r\n', '\n').replace('\r', '\n').split('\n')

    has_labels = any(_SPEAKER_LABEL.match(l) or _BRACKET_LABEL.match(l) for l in lines)
    if not has_labels:
        text = ' '.join(l.strip() for l in lines if l.strip() and not _SEPARATOR.match(l))
        if text:
            doc.segments.append(_segment('', text))
        return doc

    turn = None                                         # {'speaker', 'lines', 'start', 'end'}
    window = None

    def close_turn():
        nonlocal turn
        if turn and ' '.join(turn['lines']).strip():
            doc.segments.append(_segment(turn['speaker'], ' '.join(turn['lines']),
                                         turn['start'], turn['end'], window))
        turn = None

    for line in lines:
        if not line.strip():
            continue
        if _SEPARATOR.match(line):
            close_turn()
            continue
        extract = _EXTRACT_HEADER.match(line)
        if extract:
            close_turn()
            doc.windows.append({'index': int(extract.group(1)),
                                'start': parse_timecode(extract.group(2)),
                                'end': parse_timecode(extract.group(3)),
                                'label': extract.group(4) or ''})
            window = len(doc.windows) - 1
            continue
        label = _SPEAKER_LABEL.match(line)
        if label:
            close_turn()
            turn = {'speaker': label.group(1), 'lines': [label.group(2)],
                    'start': None, 'end': None}
            continue
        bracket = _BRACKET_LABEL.match(line)
        if bracket:
            close_turn()
            turn = {'speaker': bracket.group(1), 'lines': [bracket.group(4)],
                    'start': parse_timecode(bracket.group(2)),
                    'end': parse_timecode(bracket.group(3))}
            continue
        if turn is not None:
            turn['lines'].append(line.strip())
        else:
            doc.outside_speech.append(line.strip())
    close_turn()
    return doc


def subtitle_cues(transcript) -> List[dict]:
    """Les répliques d'une transcription, pour `subtitles.render_subtitles` : ses tours, sous le nom que
    l'utilisateur a donné au locuteur — ce que `parse_cues` relit. Sans tour horodaté, son texte entier en
    une réplique (aucune heure n'est inventée)."""
    cues = [{'start': s.start_time, 'end': s.end_time, 'text': s.text,
             'speaker': display_speaker(s.speaker_id, transcript.speaker_map)}
            for s in transcript.segments.all()]
    if cues or not transcript.text:
        return cues
    return [{'start': 0, 'end': _UNTIMED_END, 'text': transcript.text}]


# ── L'export TXT ENRICHI de WAMA — l'écriture du format que `parse_speaker_turns` relit ─────────
# Une SECTION par process du pipeline (`function_specs.py`) : transcription, locuteurs, résumé,
# cohérence. Chaque section est AUSSI le résultat lisible de son process (`ProcessSpec.result`),
# que l'aperçu commun montre en face (`ROUTE §F3b`, faces du pipeline, 2026-10-12). Sorti de
# `workers._build_txt_content`, qui l'écrivait d'un bloc : l'export reste octet pour octet ce
# qu'il était (`tests_result_sections`, golden écrit contre l'ancien code).

_FRAME = '=' * 60


def _transcription_body(transcript) -> list:
    return [transcript.text or '']


def _diarization_body(transcript) -> list:
    from wama.common.services.process_pipeline import segments_text
    segments = diarization_segments(transcript)
    return segments_text(segments).split('\n') if segments else []


def _summary_body(transcript) -> list:
    if not transcript.summary:
        return []
    lines = [transcript.summary]
    if transcript.key_points:
        lines += ['', "Points clés :"] + [f"  • {point}" for point in transcript.key_points]
    if transcript.action_items:
        lines += ['', "Actions :"] + [f"  • {item}" for item in transcript.action_items]
    return lines


def _coherence_body(transcript) -> list:
    if transcript.coherence_score is None:
        return []
    lines = [f"Score : {transcript.coherence_score}/100"]
    if transcript.coherence_notes:
        lines += ['', "Problèmes détectés :"] + [
            f"  • {note.strip()}" for note in transcript.coherence_notes.splitlines() if note.strip()]
    if (transcript.coherence_suggestion
            and transcript.coherence_suggestion.strip() != transcript.text.strip()):
        lines += ['', "Version corrigée proposée :", '-' * 40, transcript.coherence_suggestion]
    return lines


def _summary_title(transcript) -> str:
    return "COMPTE-RENDU DE RÉUNION" if transcript.summary_type == 'meeting' else "RÉSUMÉ"


def _translation_body(transcript) -> list:
    return transcript.translated_text.split('\n') if (transcript.translated_text or '').strip() else []


def _translation_title(transcript) -> str:
    return f"TRADUCTION — {transcript.get_output_language_display()}".upper()


#: (titre — constant ou `callable(transcript)`, corps) de chaque section, dans l'ordre de l'export.
_SECTIONS = (
    ('TRANSCRIPTION', _transcription_body),
    ('DIARISATION — LOCUTEURS', _diarization_body),
    (_summary_title, _summary_body),
    ('VÉRIFICATION DE COHÉRENCE', _coherence_body),
    (_translation_title, _translation_body),
)


def enriched_text(transcript) -> str:
    """L'export TXT enrichi : chaque section non vide, encadrée de son titre. La transcription
    figure toujours, même vide."""
    parts = []
    for position, (title, body) in enumerate(_SECTIONS):
        lines = body(transcript)
        if lines or position == 0:
            heading = title(transcript) if callable(title) else title
            parts += [_FRAME, heading, _FRAME, *lines, '']
    return '\n'.join(parts)


def _text_or_none(lines) -> Optional[str]:
    """Les lignes jointes en un texte, ou None s'il n'y a rien à lire (convention des lecteurs de
    résultat : `None` = pas de résultat). Nommée `_readable` jusqu'au 2026-10-17 — homonyme
    trompeur de `media_paths.readable_by`, qui est un DROIT d'accès à un fichier."""
    text = '\n'.join(lines).strip('\n')
    return text if text.strip() else None


def transcription_text(transcript) -> Optional[str]:
    """Résultat lisible des process `transcribe` / `import` — le texte, ou None."""
    return _text_or_none(_transcription_body(transcript))


def diarization_segments(transcript) -> Optional[list]:
    """Résultat du process `diarize` (`result_format='segments'`) : les tours de parole, chacun
    avec son locuteur (« Inconnu » quand la diarisation n'en a pas attribué), sa plage et ses
    mots — ou None sans aucun locuteur nommé."""
    segments = list(transcript.segments.all())
    if not any(s.speaker_id for s in segments):
        return None
    return [{'speaker': seg.speaker_id or 'Inconnu', 'time_range': seg.format_time_range(),
             'text': seg.text} for seg in segments]


def summary_text(transcript) -> Optional[str]:
    """Résultat lisible du process `summarize`, en MARKDOWN (`result_format`) : le résumé tel que
    le modèle l'a rédigé, puis ses points clés et ses actions en listes titrées — comme les
    montrait la modale du transcriber. (L'export TXT garde ses puces, `_summary_body`.)"""
    if not (transcript.summary or '').strip():
        return None
    parts = [transcript.summary.strip()]
    for title, entries in (("Points clés", transcript.key_points),
                           ("Actions à mener", transcript.action_items)):
        if entries:
            parts += ['', f'### {title}', *[f'- {entry}' for entry in entries]]
    return '\n'.join(parts)


def translated_text(transcript) -> Optional[str]:
    """Résultat lisible du process `translate` — la transcription traduite, ou None."""
    return _text_or_none(_translation_body(transcript))


def coherence_report(transcript) -> Optional[dict]:
    """Résultat du process `coherence` : le rapport de la brique commune, en regard de la
    TRANSCRIPTION qu'elle a vérifiée — ou None."""
    from wama.common.utils.llm_utils import build_coherence_report
    return build_coherence_report(transcript.coherence_score, transcript.coherence_notes,
                                  transcript.coherence_suggestion, transcript.text)
