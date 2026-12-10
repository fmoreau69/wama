"""
Backend DOCUMENT/TEXTE du describer — le texte du document (lecteur commun
`document_text.read_text`, 2026-12-01 : ses quatre extracteurs vivaient ici) + résumé LLM.

Contrat commun « texte » (voir `image_backend`) :
    callable(input_path, options=dict, progress_callback=fn, partial_callback=fn,
             console=fn) -> str

Traduit de `utils/text_describer.py` (2026-09-03, marche B1) — mêmes moteurs, signature
ORM-free. Domicile UNIQUE de `translate_to_french` (l'ancienne copie d'image_describer
doublonnait celle-ci — résorbée par le portage).
"""

import logging

logger = logging.getLogger(__name__)


def _noop(*_a, **_k):
    return None


from wama.common.utils.document_text import read_text  # noqa: E402
from wama.common.utils.param_schema import sampling_of  # noqa: E402


def describe_text(input_path: str, options: dict = None,
                  progress_callback=None, partial_callback=None, console=None) -> str:
    """Résume un document texte — contrat commun « texte » (voir tête de module)."""
    options = options or {}
    progress = progress_callback or _noop
    partial = partial_callback or _noop
    console = console or _noop

    output_style = options.get('output_style') or 'detailed'
    output_language = options.get('output_language') or 'fr'
    max_length = int(options.get('max_length') or 500)

    console("Extracting text content...")
    progress(20)

    try:
        text = read_text(input_path)

        if not text or not text.strip():
            return "No text content found in the file."

        word_count = len(text.split())
        console(f"Extracted {word_count} words")

        progress(30)

        # If text is short, just format it
        if word_count <= max_length:
            console("Text is short, formatting directly...")
            from .model_choice import say_context_unread
            say_context_unread(options, console, "un texte court est rendu tel quel, sans modèle")
            result = format_text_result(text, output_style)
            partial(result[:500])
            return result

        # Use Ollama LLM for summarization (replaces BART pipeline)
        console("Génération du résumé LLM (Ollama)…")
        partial("Génération du résumé en cours…")
        progress(50)

        # Le modèle se lit HORS du `try` : un modèle désigné invalide est une erreur dite, pas un
        # « Ollama indisponible » suivi d'un texte tronqué.
        from .model_choice import llm_for
        _model, _provider = llm_for(options, 'text', output_style)
        try:
            from wama.common.utils.llm_utils import generate_structured_summary
            console(f"Modèle LLM : {_model}")
            summary_data = generate_structured_summary(
                text, content_hint='text', language=output_language or 'fr',
                model=_model, provider=_provider, context=options.get('context') or '',
                user=options.get('user'), **sampling_of(options, 'llm_'),
            )
            progress(85)

            if output_style == 'bullet_points' and summary_data['key_points']:
                lines = [f"- {p}" for p in summary_data['key_points']]
                if summary_data['action_items']:
                    lines += ['', 'Actions :'] + [f"- {a}" for a in summary_data['action_items']]
                result = '\n'.join(lines)
            elif output_style == 'scientific':
                parts = [summary_data['summary']]
                if summary_data['key_points']:
                    parts += ['', 'Key points:'] + [f"- {p}" for p in summary_data['key_points']]
                body = '\n'.join(parts)
                result = f"Summary:\n\n{body}\n\n---\nThis summary was generated automatically using AI-based text summarization."
            elif output_style == 'detailed':
                parts = [summary_data['summary']]
                if summary_data['key_points']:
                    parts += ['', 'Points clés :'] + [f"- {p}" for p in summary_data['key_points']]
                if summary_data['action_items']:
                    parts += ['', 'Actions :'] + [f"- {a}" for a in summary_data['action_items']]
                result = '\n'.join(parts)
            else:  # 'summary'
                result = summary_data['summary']

        except Exception as llm_err:
            console(f"Avertissement: Ollama indisponible ({llm_err}), texte tronqué")
            logger.warning(f"Ollama summarization failed: {llm_err}")
            words = text.split()[:max_length]
            result = ' '.join(words) + ('…' if len(text.split()) > max_length else '')

        partial(result[:500])
        console("Résumé généré avec succès")
        progress(90)

        return result

    except Exception as e:
        logger.exception(f"Error summarizing text: {e}")
        raise


def format_text_result(text: str, output_style: str) -> str:
    """Format the summary based on output format."""
    text = text.strip()

    if output_style == 'bullet_points':
        # Split into sentences and format as bullets
        import re
        sentences = re.split(r'(?<=[.!?])\s+', text)
        bullets = []
        for s in sentences:
            s = s.strip()
            if s:
                if not s.endswith('.'):
                    s += '.'
                bullets.append(f"- {s}")
        return '\n'.join(bullets)

    elif output_style == 'scientific':
        return f"Summary:\n\n{text}\n\n---\nThis summary was generated automatically using AI-based text summarization."

    elif output_style == 'summary':
        # Keep it concise
        if len(text) > 500:
            text = text[:497] + '...'
        return text

    else:  # detailed
        return text


def translate_to_french(text: str, console=None) -> str:
    """Translate text to French using deep-translator. Domicile UNIQUE (cf. tête de module)."""
    console = console or _noop
    try:
        from deep_translator import GoogleTranslator

        translator = GoogleTranslator(source='auto', target='fr')

        if len(text) > 4500:
            # Split into chunks for long texts
            chunks = [text[i:i+4500] for i in range(0, len(text), 4500)]
            translated_chunks = []
            for i, chunk in enumerate(chunks):
                translated_chunks.append(translator.translate(chunk))
                console(f"Translated chunk {i+1}/{len(chunks)}")
            result = ' '.join(translated_chunks)
        else:
            result = translator.translate(text)

        console("Translation completed successfully")
        return result

    except ImportError:
        console("Warning: deep-translator not installed, skipping translation")
        logger.warning("deep-translator not installed - install with: pip install deep-translator")
        return text
    except Exception as e:
        console(f"Warning: Translation failed - {str(e)}")
        logger.warning(f"Translation failed: {e}")
        return text
