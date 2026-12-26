"""
WAMA — Document Export Utilities
Génération de fichiers PDF (fpdf2) et DOCX (python-docx) à partir des résultats
des applications Describer et Transcriber.
"""
import io
import re
import datetime
import os


# ──────────────────────────────────────────────────────────────────────────────
# Unicode font for PDF — DejaVuSans is bundled in the repo so French text
# (œ, —, curly quotes, …) renders correctly. Falls back to fpdf2's Latin-1 core
# Helvetica (with _sanitize_for_latin1) if the font files are unavailable.
# ──────────────────────────────────────────────────────────────────────────────
_FONT_DIR = os.path.join(os.path.dirname(__file__), os.pardir, 'assets', 'fonts')
_DEJAVU_STYLES = {
    '': 'DejaVuSans.ttf',
    'B': 'DejaVuSans-Bold.ttf',
    'I': 'DejaVuSans-Oblique.ttf',
    'BI': 'DejaVuSans-BoldOblique.ttf',
}


def _dejavu_paths():
    """Return {style: path} for bundled DejaVuSans, or None if any file is missing."""
    paths = {s: os.path.join(_FONT_DIR, name) for s, name in _DEJAVU_STYLES.items()}
    if all(os.path.exists(p) for p in paths.values()):
        return paths
    return None


_DEJAVU = _dejavu_paths()
_PDF_FONT = 'DejaVu' if _DEJAVU else 'Helvetica'


# ──────────────────────────────────────────────────────────────────────────────
# Helper — FPDF base class with header/footer
# ──────────────────────────────────────────────────────────────────────────────

def strip_markdown(text: str) -> str:
    """Le texte SANS sa mise en forme Markdown, paragraphes gardés — pour le PDF, le DOCX et, depuis
    le 2026-10-28, le fichier TXT d'un texte mis en forme (décision de Fabien : « le choix du fichier
    de sortie définit de lui-même si on retire la mise en forme »).

    Les marques d'emphase ne partent que lorsqu'elles ENCADRENT un texte (`**gras**`, `_italique_`) :
    elles partaient partout, et un `nom_de_fichier` lu par l'OCR sortait `nomdefichier`."""
    if not text:
        return text
    t = text
    # Remove heading markers
    t = re.sub(r'^#{1,6}\s+', '', t, flags=re.MULTILINE)
    # Remove bold/italic markers — paired, around a text, never inside a word
    t = re.sub(r'(\*{1,3})(?=\S)(.+?)(?<=\S)\1', r'\2', t)
    t = re.sub(r'(?<!\w)(_{1,3})(?=\S)(.+?)(?<=\S)\1(?!\w)', r'\2', t)
    # Remove table separator lines (|---|---|)
    t = re.sub(r'^\s*\|[-|: ]+\|\s*$', '', t, flags=re.MULTILINE)
    # Replace table pipes with spaces
    t = re.sub(r'\|', '  ', t)
    # Remove inline code backticks
    t = re.sub(r'`+', '', t)
    # Strip list bullet markers at line start
    t = re.sub(r'^\s*[-*+]\s+', '', t, flags=re.MULTILINE)
    # Collapse 3+ blank lines into 2
    t = re.sub(r'\n{3,}', '\n\n', t)
    # Strip trailing whitespace per line
    t = re.sub(r'[ \t]+$', '', t, flags=re.MULTILINE)
    return t.strip()


def _sanitize_for_latin1(text: str) -> str:
    """Replace characters outside Latin-1 with ASCII equivalents for fpdf2 built-in fonts.

    No-op when a Unicode font (DejaVu) is active — it renders these characters natively.
    """
    if not text:
        return text
    if _PDF_FONT != 'Helvetica':
        return text
    replacements = {
        '\u2014': '-', '\u2013': '-',        # em-dash, en-dash
        '\u2018': "'", '\u2019': "'",        # curly single quotes
        '\u201c': '"', '\u201d': '"',        # curly double quotes
        '\u2026': '...', '\u2022': '*',      # ellipsis, bullet
        '\u2192': '->', '\u2190': '<-',      # arrows
        '\u00b0': ' deg',                    # degree sign (already Latin-1 but safe)
    }
    for src, dst in replacements.items():
        text = text.replace(src, dst)
    # Encode to Latin-1, replacing any remaining non-Latin-1 chars with '?'
    return text.encode('latin-1', errors='replace').decode('latin-1')


def _make_pdf():
    """Return a configured FPDF2 instance with header/footer."""
    try:
        from fpdf import FPDF
    except ImportError:
        raise ImportError("fpdf2 n'est pas installé. Exécutez : pip install fpdf2")

    class WamaPDF(FPDF):
        def header(self):
            self.set_font(_PDF_FONT, 'B', 8)
            self.set_text_color(140, 140, 140)
            self.cell(0, 5, 'WAMA - Export', align='R')
            self.ln(3)

        def footer(self):
            self.set_y(-12)
            self.set_font(_PDF_FONT, '', 8)
            self.set_text_color(160, 160, 160)
            self.cell(0, 8, f'Page {self.page_no()}', align='C')

    pdf = WamaPDF()
    if _DEJAVU:
        for style, path in _DEJAVU.items():
            pdf.add_font('DejaVu', style, path)
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(18, 18, 18)
    return pdf


def _section_title(pdf, text):
    """Print a section title line."""
    pdf.set_font(_PDF_FONT, 'B', 11)
    pdf.set_text_color(40, 120, 200)
    pdf.cell(0, 6, text, ln=True)
    pdf.set_draw_color(40, 120, 200)
    pdf.line(pdf.get_x(), pdf.get_y(), pdf.get_x() + pdf.epw, pdf.get_y())
    pdf.set_draw_color(0, 0, 0)
    pdf.ln(3)
    pdf.set_text_color(30, 30, 30)


def _meta_line(pdf, label, value):
    """Print a key: value metadata line."""
    pdf.set_font(_PDF_FONT, 'B', 9)
    pdf.set_text_color(80, 80, 80)
    pdf.cell(35, 5, _sanitize_for_latin1(label + ' :'), ln=False)
    pdf.set_font(_PDF_FONT, '', 9)
    pdf.set_text_color(30, 30, 30)
    # new_x=LMARGIN: fpdf2's default (LEFT) returns the cursor to where this
    # multi_cell started (after the label cell), making successive meta lines
    # creep rightwards until they overflow the page. Reset to the left margin.
    pdf.multi_cell(0, 5, _sanitize_for_latin1(str(value)), new_x="LMARGIN", new_y="NEXT")


def _body_text(pdf, text, font_size=10):
    """Print multi-line body text with word-wrap."""
    pdf.set_font(_PDF_FONT, '', font_size)
    pdf.set_text_color(30, 30, 30)
    # Core font is Latin-1 only → sanitize to avoid FPDF crashes on French text
    pdf.multi_cell(0, 5, _sanitize_for_latin1(text or ''))
    pdf.ln(2)


def _bullet_list(pdf, items):
    """Print a bulleted list from a Python list of strings."""
    pdf.set_font(_PDF_FONT, '', 10)
    pdf.set_text_color(30, 30, 30)
    for item in items:
        pdf.cell(6, 5, '*', ln=False)
        pdf.multi_cell(0, 5, _sanitize_for_latin1(str(item)), new_x="LMARGIN", new_y="NEXT")
    pdf.ln(2)


# ──────────────────────────────────────────────────────────────────────────────
# DOCUMENT DE TEXTE — un titre, un en-tête, des sections (2026-12-25)
# ──────────────────────────────────────────────────────────────────────────────

#: Les formats d'un document de texte COMPOSÉ par WAMA — une discussion exportée, le document que
#: l'assistant rend (`user_discussions`) —, clés du vocabulaire commun (`export_formats.VOCABULARY`).
TEXT_DOCUMENT_FORMATS = ('md', 'txt', 'pdf', 'docx')

#: Les formats MIS EN PAGE, dont le rendu coûte : au-delà de `LAID_OUT_CHARS` caractères, ils ne
#: sont plus rendus dans une requête (`DocumentTooLong`) — le texte n'est jamais coupé, les formats
#: de texte le rendent entier. Mesuré le 2026-12-26 sur les discussions réelles : la plus longue
#: (600 000 caractères) coûte 7 s en PDF et 1 s en Word, dix fois plus 54 s et 9 s, Markdown et
#: texte restant sous la demi-seconde. La borne laisse une vingtaine de secondes au PDF.
LAID_OUT_FORMATS = ('pdf', 'docx')
LAID_OUT_CHARS = 2_000_000


class DocumentTooLong(ValueError):
    """Un texte trop long pour un format mis en page : le message dit sa taille, la borne et les
    formats qui le rendent entier."""

#: Ce qu'un fichier XML refuse (python-docx lève sur un caractère de contrôle).
_XML_UNSAFE = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f]')
#: Un intertitre tient sur UNE ligne du PDF (une cellule ne passe pas à la ligne).
_PDF_HEADING_CHARS = 90


def render_text_document(title: str, sections, fmt: str = 'md', meta=()) -> bytes:
    """UN document de texte rendu dans `fmt` (`TEXT_DOCUMENT_FORMATS`) : son titre, ses lignes
    d'en-tête (`meta` : `[(libellé, valeur)]`) et ses sections `[(intertitre, texte)]`, le texte en
    Markdown, l'intertitre vide pour un texte sans titre. Le Markdown le garde tel quel ; les trois
    autres formats en retirent la mise en forme (`strip_markdown`, la règle des exports de texte).

    Les trois rendus par app de ce module (description, transcription, lecture) composent chacun un
    document d'UN élément, avec ses champs ; celui-ci n'en connaît aucun — c'est le rendu de tout
    texte que WAMA assemble lui-même."""
    fmt = (fmt or 'md').lower().lstrip('.')
    if fmt not in TEXT_DOCUMENT_FORMATS:
        raise ValueError(f"format de document inconnu : {fmt!r} "
                         f"(connus : {', '.join(TEXT_DOCUMENT_FORMATS)})")
    title = _XML_UNSAFE.sub('', str(title or '').strip()) or 'Document'
    meta = [(str(k), _XML_UNSAFE.sub('', str(v))) for k, v in meta or () if str(v or '').strip()]
    sections = [(_XML_UNSAFE.sub('', str(h or '').strip()), _XML_UNSAFE.sub('', str(t or '').strip()))
                for h, t in sections or ()]
    sections = [(h, t) for h, t in sections if h or t]
    if fmt in LAID_OUT_FORMATS:
        chars = sum(len(t) for _h, t in sections)
        if chars > LAID_OUT_CHARS:
            whole = ', '.join(f for f in TEXT_DOCUMENT_FORMATS if f not in LAID_OUT_FORMATS)
            size, bound = (f'{n:,}'.replace(',', '\u202f') for n in (chars, LAID_OUT_CHARS))
            raise DocumentTooLong(
                f"Ce texte fait {size} caractères : au-delà de {bound}, il n'est pas mis en page "
                f"en {fmt}. Il se rend entier dans un format de texte ({whole}).")
    if fmt == 'md':
        lines = [f'# {title}', '']
        lines += [f'- **{k}** : {v}' for k, v in meta] + ([''] if meta else [])
        for heading, text in sections:
            lines += ([f'## {heading}', ''] if heading else []) + [text, '']
        return '\n'.join(lines).rstrip('\n').encode('utf-8') + b'\n'
    if fmt == 'txt':
        lines = [title, '=' * len(title)] + [f'{k} : {v}' for k, v in meta] + ['']
        for heading, text in sections:
            lines += ([heading, '-' * len(heading)] if heading else []) + [strip_markdown(text), '']
        return '\n'.join(lines).rstrip('\n').encode('utf-8') + b'\n'
    if fmt == 'pdf':
        pdf = _make_pdf()
        pdf.add_page()
        pdf.set_font(_PDF_FONT, 'B', 16)
        pdf.set_text_color(20, 20, 20)
        pdf.multi_cell(0, 9, _sanitize_for_latin1(title), align='C', new_x="LMARGIN", new_y="NEXT")
        pdf.ln(2)
        for label, value in meta:
            _meta_line(pdf, label, value)
        if meta:
            pdf.ln(4)
        for heading, text in sections:
            if heading:
                short = heading if len(heading) <= _PDF_HEADING_CHARS else (
                    heading[:_PDF_HEADING_CHARS - 1] + '…')
                _section_title(pdf, _sanitize_for_latin1(short))
            _body_text(pdf, strip_markdown(text))
        return bytes(pdf.output())
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx n'est pas installé. Exécutez : pip install python-docx")
    doc = Document()
    doc.add_heading(title, 0)
    if meta:
        table = doc.add_table(rows=len(meta), cols=2)
        table.style = 'Table Grid'
        for i, (label, value) in enumerate(meta):
            table.rows[i].cells[0].text = label
            table.rows[i].cells[1].text = value
        doc.add_paragraph()
    for heading, text in sections:
        if heading:
            doc.add_heading(heading, 1)
        for paragraph in re.split(r'\n\s*\n', strip_markdown(text)):
            if paragraph.strip():
                doc.add_paragraph(paragraph.strip())
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ──────────────────────────────────────────────────────────────────────────────
# DESCRIBER — PDF
# ──────────────────────────────────────────────────────────────────────────────

_FORMAT_TITLES = {  # wama:redondance-ok — titres PDF spécialisés par style (≠ labels du schéma)
    'summary':       'RÉSUMÉ',
    'detailed':      'DESCRIPTION DÉTAILLÉE',
    'scientific':    'SYNTHÈSE SCIENTIFIQUE',
    'bullet_points': 'POINTS CLÉS',
    'meeting':       'COMPTE-RENDU DE RÉUNION',
}


def generate_description_pdf(description) -> bytes:
    """
    Generate a PDF from a Description instance.
    Adapts layout to description.output_style.
    Returns raw PDF bytes.
    """
    pdf = _make_pdf()
    pdf.add_page()

    doc_title = _FORMAT_TITLES.get(description.output_style, 'DESCRIPTION')

    # ── Title block ──
    pdf.set_font(_PDF_FONT, 'B', 16)
    pdf.set_text_color(20, 20, 20)
    pdf.cell(0, 10, doc_title, align='C', ln=True)
    pdf.ln(2)

    # ── Metadata ──
    _section_title(pdf, 'Informations')
    _meta_line(pdf, 'Fichier source', description.filename or '—')
    _meta_line(pdf, 'Type', description.detected_type or description.content_type)
    _meta_line(pdf, 'Format sortie', doc_title.title())
    _meta_line(pdf, 'Langue', description.get_output_language_display())
    _meta_line(pdf, 'Date', description.created_at.strftime('%d/%m/%Y %H:%M'))
    pdf.ln(4)

    # ── Main result ──
    if description.output_style == 'bullet_points':
        _section_title(pdf, 'Points Clés')
        lines = [l.lstrip('•- ').strip() for l in (description.result_text or '').splitlines() if l.strip()]
        _bullet_list(pdf, lines)
    else:
        _section_title(pdf, doc_title.title())
        _body_text(pdf, description.result_text or '')

    # ── Optional summary ──
    if description.summary:
        pdf.ln(2)
        _section_title(pdf, 'Résumé')
        _body_text(pdf, description.summary)

    # ── Optional coherence ──
    if description.coherence_score is not None:
        pdf.ln(2)
        _section_title(pdf, f'Cohérence — Score {description.coherence_score}/10')
        if description.coherence_notes:
            _body_text(pdf, description.coherence_notes)
        if description.coherence_suggestion:
            pdf.set_font(_PDF_FONT, 'I', 9)
            pdf.set_text_color(100, 100, 100)
            pdf.multi_cell(0, 5, 'Suggestion : ' + description.coherence_suggestion)

    return bytes(pdf.output())


# ──────────────────────────────────────────────────────────────────────────────
# DESCRIBER — DOCX
# ──────────────────────────────────────────────────────────────────────────────

def generate_description_docx(description) -> bytes:
    """Generate a DOCX from a Description instance. Returns raw bytes."""
    try:
        from docx import Document
        from docx.shared import Pt, RGBColor
        from docx.enum.text import WD_ALIGN_PARAGRAPH
    except ImportError:
        raise ImportError("python-docx n'est pas installé. Exécutez : pip install python-docx")

    doc = Document()

    doc_title = _FORMAT_TITLES.get(description.output_style, 'DESCRIPTION')
    doc.add_heading(doc_title, 0)

    # Metadata table
    table = doc.add_table(rows=4, cols=2)
    table.style = 'Table Grid'
    rows_data = [
        ('Fichier source', description.filename or '—'),
        ('Type', description.detected_type or description.content_type),
        ('Langue', description.get_output_language_display()),
        ('Date', description.created_at.strftime('%d/%m/%Y %H:%M')),
    ]
    for i, (k, v) in enumerate(rows_data):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v
    doc.add_paragraph()

    # Main result
    doc.add_heading(doc_title.title(), 1)
    if description.output_style == 'bullet_points':
        for line in (description.result_text or '').splitlines():
            line = line.lstrip('•- ').strip()
            if line:
                doc.add_paragraph(line, style='List Bullet')
    else:
        doc.add_paragraph(description.result_text or '')

    # Optional summary
    if description.summary:
        doc.add_heading('Résumé', 1)
        doc.add_paragraph(description.summary)

    # Optional coherence
    if description.coherence_score is not None:
        doc.add_heading(f'Cohérence — {description.coherence_score}/10', 1)
        if description.coherence_notes:
            doc.add_paragraph(description.coherence_notes)

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()


# ──────────────────────────────────────────────────────────────────────────────
# TRANSCRIBER — PDF
# ──────────────────────────────────────────────────────────────────────────────

def _transcript_blocks(transcript):
    """Blocs de transcription compactés par locuteur (segments consécutifs d'un même
    locuteur fusionnés) pour un document de sortie lisible.

    Retourne une liste de dicts {speaker, start, end, text}. Les libellés sont déjà
    résolus via speaker_map (nom personnalisé si défini). Fallback : [] si pas de segments.
    """
    from wama.transcriber.utils.speakers import display_speaker
    spk_map = transcript.speaker_map or {}
    segs = list(transcript.segments.all())
    blocks = []
    for s in segs:
        spk = display_speaker(s.speaker_id, spk_map)
        txt = (s.text or '').strip()
        if not txt:
            continue
        if blocks and blocks[-1]['speaker'] == spk:
            # Même locuteur que le bloc précédent → on fusionne (compactage).
            blocks[-1]['text'] += ' ' + txt
            blocks[-1]['end'] = s.end_time
        else:
            blocks.append({'speaker': spk, 'start': s.start_time, 'end': s.end_time, 'text': txt})
    return blocks


def _transcript_speakers(transcript):
    """Liste ordonnée des intervenants (noms d'affichage) présents dans la transcription."""
    from wama.transcriber.utils.speakers import unique_speakers, display_speaker
    spk_map = transcript.speaker_map or {}
    rows = transcript.segments.all()
    canon = unique_speakers([{'speaker_id': r.speaker_id} for r in rows])
    return [display_speaker(c, spk_map) for c in canon]


def generate_transcript_txt(transcript) -> bytes:
    """Génère un .txt mis en forme : avant-propos (titre/date/intervenants) + blocs
    compactés par locuteur. Fallback sur transcript.text brut si pas de segments."""
    lines = []
    title = (transcript.title or '').strip() or (getattr(transcript, 'filename', '') or 'Transcription')
    lines.append(title)
    lines.append('=' * len(title))
    if transcript.meeting_date:
        lines.append(f"Date : {transcript.meeting_date.strftime('%d/%m/%Y')}")
    stem = getattr(transcript, 'filename', None) or '—'
    lines.append(f"Fichier source : {stem}")
    if transcript.duration_display:
        lines.append(f"Durée : {transcript.duration_display}")
    speakers = _transcript_speakers(transcript)
    if speakers:
        lines.append("Intervenants : " + ', '.join(speakers))
    lines.append('')

    blocks = _transcript_blocks(transcript)
    show_speakers = any(b['speaker'] for b in blocks)
    if blocks:
        for b in blocks:
            ts = f"[{_fmt_time(b['start'])} — {_fmt_time(b['end'])}]"
            lines.append(f"[{b['speaker']}] {ts}" if (show_speakers and b['speaker']) else ts)
            lines.append(b['text'])
            lines.append('')
    else:
        lines.append(transcript.text or '')
    return ('\n'.join(lines)).encode('utf-8')


def generate_transcript_pdf(transcript) -> bytes:
    """Generate a PDF from a Transcript instance. Returns raw PDF bytes."""
    pdf = _make_pdf()
    pdf.add_page()

    # Detect if meeting report format
    is_meeting = (transcript.summary_type == 'meeting') if transcript.summary_type else False
    custom_title = (transcript.title or '').strip()
    doc_title = custom_title or ('COMPTE-RENDU DE RÉUNION' if is_meeting else 'TRANSCRIPTION')

    # ── Title ──
    pdf.set_font(_PDF_FONT, 'B', 16)
    pdf.set_text_color(20, 20, 20)
    pdf.cell(0, 10, _sanitize_for_latin1(doc_title), align='C', ln=True)
    pdf.ln(2)

    # ── Metadata / avant-propos ──
    _section_title(pdf, 'Informations')
    stem = getattr(transcript, 'filename', None) or (
        transcript.audio.name.split('/')[-1] if transcript.audio else '—'
    )
    if transcript.meeting_date:
        _meta_line(pdf, 'Date', transcript.meeting_date.strftime('%d/%m/%Y'))
    _meta_line(pdf, 'Fichier source', stem)
    _meta_line(pdf, 'Durée', transcript.duration_display or '—')
    _meta_line(pdf, 'Backend', transcript.used_backend or transcript.backend or 'auto')
    _meta_line(pdf, 'Langue', transcript.language or 'auto')
    speakers = _transcript_speakers(transcript)
    if speakers:
        _meta_line(pdf, 'Intervenants', _sanitize_for_latin1(', '.join(speakers)))
    pdf.ln(4)

    # ── Summary / key points (if meeting) ──
    if is_meeting and transcript.summary:
        _section_title(pdf, 'Résumé')
        _body_text(pdf, transcript.summary)
        pdf.ln(2)

    if transcript.key_points:
        kp = transcript.key_points
        if isinstance(kp, list) and kp:
            _section_title(pdf, 'Points Clés')
            _bullet_list(pdf, kp)
            pdf.ln(2)

    if transcript.action_items:
        ai = transcript.action_items
        if isinstance(ai, list) and ai:
            _section_title(pdf, 'Actions')
            _bullet_list(pdf, ai)
            pdf.ln(2)

    # ── Full transcript (compacté par locuteur) ──
    _section_title(pdf, 'Transcription Complète')

    try:
        blocks = _transcript_blocks(transcript)
        show_speakers = any(b['speaker'] for b in blocks)
        if blocks:
            for b in blocks:
                pdf.set_font(_PDF_FONT, 'B', 9)
                pdf.set_text_color(40, 120, 200)
                time_str = f"{_fmt_time(b['start'])} — {_fmt_time(b['end'])}"
                header = f"[{b['speaker']}]  {time_str}" if (show_speakers and b['speaker']) else time_str
                pdf.cell(0, 5, _sanitize_for_latin1(header), ln=True)
                pdf.set_font(_PDF_FONT, '', 10)
                pdf.set_text_color(30, 30, 30)
                pdf.multi_cell(0, 5, _sanitize_for_latin1(b['text']))
                pdf.ln(1)
        else:
            _body_text(pdf, transcript.text or '')
    except Exception:
        _body_text(pdf, transcript.text or '')

    return bytes(pdf.output())


def _fmt_time(seconds):
    """Une position en horloge commune (« 1:35 », « 1:02:30 » — `durations.format_clock`,
    2026-11-19 : écrite ici « MM:SS », sans les heures) ; « ?:?? » quand elle est inconnue."""
    from wama.common.utils.durations import format_clock
    return format_clock(seconds) or '?:??'


# ──────────────────────────────────────────────────────────────────────────────
# READER — PDF
# ──────────────────────────────────────────────────────────────────────────────

def generate_reader_pdf(item) -> bytes:
    """Generate a PDF from a ReadingItem instance. Returns raw PDF bytes."""
    pdf = _make_pdf()
    pdf.add_page()

    # ── Title ──
    pdf.set_font(_PDF_FONT, 'B', 16)
    pdf.set_text_color(20, 20, 20)
    pdf.cell(0, 10, 'DOCUMENT OCR', align='C', ln=True)
    pdf.ln(2)

    # ── Metadata ──
    _section_title(pdf, 'Informations')
    _meta_line(pdf, 'Fichier source', _sanitize_for_latin1(item.filename or '-'))
    _meta_line(pdf, 'Pages', str(item.page_count) if item.page_count else '-')
    _meta_line(pdf, 'Backend', item.used_backend or item.backend or 'auto')
    _meta_line(pdf, 'Mode', item.mode or 'auto')
    if item.language:
        _meta_line(pdf, 'Langue', item.language)
    _meta_line(pdf, 'Date', item.created_at.strftime('%d/%m/%Y %H:%M'))
    pdf.ln(4)

    # ── OCR Text ──
    _section_title(pdf, 'Texte Extrait')
    _body_text(pdf, _sanitize_for_latin1(strip_markdown(item.result_text or '')))

    # ── Analysis (if any) — process optionnel du reader : décoché, il ne s'exporte pas ──
    if item.analysis and getattr(item, 'generate_analysis', True):
        pdf.ln(2)
        _section_title(pdf, 'Analyse')
        _body_text(pdf, _sanitize_for_latin1(strip_markdown(item.analysis)))

    return bytes(pdf.output())


# ──────────────────────────────────────────────────────────────────────────────
# READER — DOCX
# ──────────────────────────────────────────────────────────────────────────────

def generate_reader_docx(item) -> bytes:
    """Generate a DOCX from a ReadingItem instance. Returns raw bytes."""
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx n'est pas installé. Exécutez : pip install python-docx")

    doc = Document()
    doc.add_heading('Document OCR', 0)

    # Metadata table
    rows_data = [
        ('Fichier source', item.filename or '—'),
        ('Pages', str(item.page_count) if item.page_count else '—'),
        ('Backend', item.used_backend or item.backend or 'auto'),
        ('Mode', item.mode or 'auto'),
        ('Date', item.created_at.strftime('%d/%m/%Y %H:%M')),
    ]
    if item.language:
        rows_data.insert(3, ('Langue', item.language))

    table = doc.add_table(rows=len(rows_data), cols=2)
    table.style = 'Table Grid'
    for i, (k, v) in enumerate(rows_data):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v
    doc.add_paragraph()

    # OCR text
    doc.add_heading('Texte Extrait', 1)
    doc.add_paragraph(strip_markdown(item.result_text or ''))

    # Analysis — process optionnel du reader : décoché, il ne s'exporte pas
    if item.analysis and getattr(item, 'generate_analysis', True):
        doc.add_heading('Analyse', 1)
        doc.add_paragraph(strip_markdown(item.analysis))

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()


def join_docx(documents) -> bytes:
    """UN DOCX fait de `documents` (octets), dans l'ordre, chacun à partir d'une nouvelle page — le
    fichier unique d'un lot de textes (`export_formats._joined_texts`, 2026-11-10). Les DOCX de ce
    module ne portent ni image ni style propre : leurs paragraphes et tableaux se recopient tels
    quels, sans relation à reporter."""
    from copy import deepcopy

    from docx import Document

    joined = Document(io.BytesIO(documents[0]))
    for data in documents[1:]:
        joined.add_page_break()
        end = joined.element.body.sectPr
        source = Document(io.BytesIO(data)).element.body
        for node in source:
            if node is not source.sectPr:
                end.addprevious(deepcopy(node))
    buf = io.BytesIO()
    joined.save(buf)
    return buf.getvalue()


# ──────────────────────────────────────────────────────────────────────────────
# TRANSCRIBER — DOCX
# ──────────────────────────────────────────────────────────────────────────────

def generate_transcript_docx(transcript) -> bytes:
    """Generate a DOCX from a Transcript instance. Returns raw bytes."""
    try:
        from docx import Document
    except ImportError:
        raise ImportError("python-docx n'est pas installé. Exécutez : pip install python-docx")

    doc = Document()
    is_meeting = (transcript.summary_type == 'meeting') if transcript.summary_type else False
    custom_title = (transcript.title or '').strip()
    doc_title = custom_title or ('Compte-Rendu de Réunion' if is_meeting else 'Transcription')
    doc.add_heading(doc_title, 0)

    stem = getattr(transcript, 'filename', None) or (
        transcript.audio.name.split('/')[-1] if transcript.audio else '—'
    )

    # Metadata table / avant-propos
    rows_data = []
    if transcript.meeting_date:
        rows_data.append(('Date', transcript.meeting_date.strftime('%d/%m/%Y')))
    rows_data += [
        ('Fichier source', stem),
        ('Durée', transcript.duration_display or '—'),
        ('Backend', transcript.used_backend or 'auto'),
    ]
    speakers = _transcript_speakers(transcript)
    if speakers:
        rows_data.append(('Intervenants', ', '.join(speakers)))
    table = doc.add_table(rows=len(rows_data), cols=2)
    table.style = 'Table Grid'
    for i, (k, v) in enumerate(rows_data):
        table.rows[i].cells[0].text = k
        table.rows[i].cells[1].text = v
    doc.add_paragraph()

    # Summary
    if is_meeting and transcript.summary:
        doc.add_heading('Résumé', 1)
        doc.add_paragraph(transcript.summary)

    # Key points
    if transcript.key_points and isinstance(transcript.key_points, list):
        doc.add_heading('Points Clés', 1)
        for kp in transcript.key_points:
            doc.add_paragraph(str(kp), style='List Bullet')

    # Action items
    if transcript.action_items and isinstance(transcript.action_items, list):
        doc.add_heading('Actions', 1)
        for ai in transcript.action_items:
            doc.add_paragraph(str(ai), style='List Bullet')

    # Full transcript (compacté par locuteur)
    doc.add_heading('Transcription Complète', 1)
    try:
        blocks = _transcript_blocks(transcript)
        show_speakers = any(b['speaker'] for b in blocks)
        if blocks:
            for b in blocks:
                p = doc.add_paragraph()
                hdr = f"[{b['speaker']}]  " if (show_speakers and b['speaker']) else ""
                run = p.add_run(f"{hdr}{_fmt_time(b['start'])}—{_fmt_time(b['end'])}\n")
                run.bold = True
                p.add_run(b['text'])
        else:
            doc.add_paragraph(transcript.text or '')
    except Exception:
        doc.add_paragraph(transcript.text or '')

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.read()
