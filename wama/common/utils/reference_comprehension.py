"""
Compréhension de fichiers de référence (ROADMAP §10.B / §16.6, hook de la PromptPipeline).

Transforme un ou plusieurs fichiers fournis À LA VOLÉE (image, document, texte) en un RÉSUMÉ
textuel concis, destiné à être replié dans un prompt comme **contexte de grounding**. Multimodal :
- image    → description via `vision_probe.describe_image_ollama` (modèle vision Ollama local) ;
- doc/texte → texte extrait par le lecteur commun `document_text.read_text` (`READABLE_EXTS`).

C'est la « graine compréhension des fichiers d'entrée » de §10.B — DISTINCTE du RAG :
compréhension PONCTUELLE de l'entrée, AUCUNE persistance / store vectoriel.

DEUX LECTURES, déclarées par la cible de prompt (`PROMPT_TARGETS[…]['reference_reading']`,
2026-10-01 — la référence de MISE EN PAGE du Writer) :
- `content` (défaut) : ce que le fichier DIT — texte extrait, description d'image ;
- `form` : comment il est FAIT — pour un HTML, ses styles et son squelette (balises et classes,
  sans le texte) ; pour une image, sa mise en page, ses couleurs, sa typographie. Un format dont
  on ne sait pas lire la forme (PDF, DOCX…) est ÉCARTÉ et l'écran le dit : en extraire le texte
  ferait passer un contenu pour un style.
⚠ Le HTML n'était lu par AUCUNE des deux jusqu'au 2026-10-01 : un document de référence `.html`
donné au Writer était ignoré sans un message.

Garde-fous RESSOURCES (pas de cascade) :
- **Data-gated** : ne fait rien si aucun fichier n'est fourni (l'utilisateur a explicitement
  joint une référence → le coût est attendu). Pas besoin d'interrupteur maître.
- **Budget de caractères** par fichier + global → pas d'explosion du prompt.
- **Plafond du nombre d'images** (chaque image = 1 appel vision) pour borner le coût.
- **Fail-safe** : un fichier illisible est ignoré (jamais d'exception remontée à l'app).
"""
from __future__ import annotations

import hashlib
import logging
import os

from wama.common.utils.document_text import READABLE_EXTS, read_text

logger = logging.getLogger(__name__)

_IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif', '.tiff'}
_HTML_EXTS = {'.html', '.htm'}

#: Les documents dont le TEXTE se lit tel quel (`read_document_text`) — sans OCR ni modèle.
TEXT_DOCUMENT_EXTS = frozenset(READABLE_EXTS)

#: Les deux lectures d'une référence (voir l'en-tête).
READINGS = ('content', 'form')

#: Budgets par lecture : (caractères par fichier, budget global). Une FORME se lit en styles et en
#: squelette, plus longs qu'un résumé de contenu — un CSS tronqué à 1 200 caractères perd la
#: palette et la typographie, qui viennent souvent après les règles de mise en page.
_BUDGETS = {'content': (1200, 3000), 'form': (6000, 9000)}
_MAX_IMAGES = 2              # chaque image = 1 appel vision → borner

#: La question posée sur l'image dont part une vidéo (`describe_first_frame`).
_FIRST_FRAME_PROMPT = (
    "A video will start from this image. In two to four sentences, say only what it shows: who or what is "
    "there and where in the frame, what each is doing, the place, the light and the colours. Facts only, "
    "no interpretation, no list.")


def comprehend_files(paths, *, language: str = 'en', console=None, timeout: int = 120,
                     reading: str = 'content') -> str:
    """
    Comprend une liste de fichiers de référence → bloc de contexte texte concis (ou '' si rien).

    `language` : langue de description souhaitée (= langue du prompt après routing).
    `reading`  : `content` (ce que le fichier dit) ou `form` (comment il est fait) — cf. l'en-tête.
    """
    if not paths:
        return ''
    if isinstance(paths, (str, os.PathLike)):
        paths = [paths]
    if reading not in READINGS:
        reading = 'content'
    # Un document joint apporte sa propre protection : le modèle qui le lira en tient compte.
    from wama.common.services.protection import level_of_path
    from wama.common.services.protection_context import note
    for path in paths:
        note(level=level_of_path(path))
    per_file, total = _BUDGETS[reading]

    parts: list[str] = []
    skipped: list[str] = []
    used = 0
    images_done = 0
    for p in paths:
        p = str(p)
        if not p or not os.path.exists(p):
            continue
        ext = os.path.splitext(p)[1].lower()
        name = os.path.basename(p)
        try:
            if ext in _IMAGE_EXTS:
                if images_done >= _MAX_IMAGES:
                    continue
                chunk = _describe_image(p, language, timeout, reading)
                images_done += 1
            elif ext in _HTML_EXTS and reading == 'form':
                chunk = _html_form(p)
            elif ext in TEXT_DOCUMENT_EXTS and reading == 'content':
                chunk = read_document_text(p)
            else:
                if reading == 'form':
                    skipped.append(name)
                continue
        except Exception as e:  # fail-safe : un fichier ne doit jamais casser le run
            logger.debug(f"[reference_comprehension] {name}: {e}")
            continue

        chunk = (chunk or '').strip()
        if not chunk:
            continue
        chunk = chunk[:per_file]
        if used + len(chunk) > total:
            chunk = chunk[:max(0, total - used)]
        if not chunk:
            break
        parts.append(f"- {name} : {chunk}")
        used += len(chunk)
        if used >= total:
            break

    if console and skipped:
        console(f"⚠ Mise en page non lue pour {', '.join(skipped)} : seule celle d'un HTML ou d'une "
                f"image se lit aujourd'hui — en extraire le texte ferait passer un contenu pour un style.")
    if not parts:
        return ''
    if console:
        what = 'de mise en page' if reading == 'form' else 'de référence'
        console(f"📎 {len(parts)} fichier(s) {what} pris en compte ({used} caractères de contexte).")
    return "\n".join(parts)


def describe_first_frame(path, *, keep_alive: str = '0', timeout: int = 120) -> str:
    """Ce que montre l'image dont PART une vidéo, pour l'enrichissement de sa consigne — '' si elle n'a
    pas pu être lue. Une image inchangée n'est lue qu'une fois par jour (cache) : l'ingestion, le lancement
    et « ré-enrichir » posent la même question. `keep_alive` : résidence du modèle de vision, nulle par
    défaut — au lancement, la génération charge la carte juste après."""
    from django.core.cache import cache
    from wama.common.services.protection import level_of_path
    from wama.common.services.protection_context import note
    from wama.model_manager.services.vision_probe import describe_image_ollama
    p = str(path or '')
    try:
        stat = os.stat(p)
    except OSError:
        return ''
    note(level=level_of_path(p))
    key = 'wama:first-frame:' + hashlib.sha256(
        f'{p}|{stat.st_mtime_ns}|{stat.st_size}|{_FIRST_FRAME_PROMPT}'.encode('utf-8')).hexdigest()
    seen = cache.get(key)
    if seen:
        return seen
    res = describe_image_ollama(p, prompt=_FIRST_FRAME_PROMPT, timeout=timeout, keep_alive=keep_alive,
                                num_predict=300, think=False)
    seen = (res.get('description') or '').strip() if res.get('ok') else ''
    if seen:
        cache.set(key, seen, 86400)
    else:
        logger.warning(f"[reference_comprehension] image de départ non lue : {res.get('error') or 'réponse vide'}")
    return seen


def read_document_text(path) -> str:
    """Le texte COMPLET d'un document déjà textuel (`TEXT_DOCUMENT_EXTS`), '' pour tout autre
    format. C'est la lecture `content` de `comprehend_files`, sans son budget.

    Second lecteur (2026-10-14) : le geste « Ajouter au RAG » d'un FICHIER
    (`memory.index.add_file_to_rag`, `WAMA_MEMORY §9quater`). Aucun OCR ni modèle ici : une image,
    un son ou un PDF scanné rendent '' — leur texte, c'est une app qui le produit (reader,
    transcriber, describer). Lève l'erreur de l'extracteur (dépendance manquante, fichier abîmé) :
    à l'appelant de dire pourquoi, `comprehend_files` l'ignore."""
    p = str(path)
    if os.path.splitext(p)[1].lower() not in TEXT_DOCUMENT_EXTS:
        return ''
    return read_text(p)


# ── interne ──────────────────────────────────────────────────────────────────────
def _describe_image(path: str, language: str, timeout: int, reading: str = 'content') -> str:
    # Le modèle : celui que la sonde résout (`vision_model`, appelé par `describe_image_ollama`
    # sur un modèle vide). Cette brique COMMUNE lisait jusqu'au 2026-12-07 la cascade privée du
    # Describer — le substrat qui importait une app.
    from wama.model_manager.services.vision_probe import describe_image_ollama
    model = None
    lang_name = 'en français' if (language or 'en').startswith('fr') else f"in {language}"
    if reading == 'form':
        prompt = (f"Describe only the VISUAL DESIGN of this page or slide ({lang_name}): layout and "
                  "grid, colours (with hex values if you can), typography (families, sizes, weights), "
                  "spacing, decorative elements. Do not describe or repeat its text content.")
    else:
        prompt = f"Describe this reference image precisely and concisely ({lang_name})."
    # Modèle vide → résolu par la route commune DANS describe_image_ollama (point unique,
    # audit 19/08) — l'ancien repli littéral 'gemma4:12b' aurait pourri à son remplacement.
    res = describe_image_ollama(path, model=model or '', prompt=prompt, timeout=timeout)
    return res.get('description', '') if res.get('ok') else ''


def _read_html(path: str):
    from bs4 import BeautifulSoup
    with open(path, encoding='utf-8', errors='replace') as fh:
        return BeautifulSoup(fh.read(), 'html.parser')


def _html_form(path: str) -> str:
    """FORME d'un HTML : ses styles, puis son squelette — balises, classes et ids, sans le texte
    (le texte d'une référence de forme n'est pas à reprendre : on ne l'expose même pas)."""
    soup = _read_html(path)
    styles = '\n'.join(s.get_text() for s in soup.find_all('style'))
    links = [l.get('href') for l in soup.find_all('link', rel='stylesheet') if l.get('href')]
    body = soup.body or soup
    for tag in body(['script', 'noscript', 'svg']):
        tag.decompose()

    def skeleton(node, depth, out, budget):
        for child in getattr(node, 'children', []):
            if not getattr(child, 'name', None) or budget[0] <= 0:
                continue
            budget[0] -= 1
            attrs = ''.join(f'.{c}' for c in (child.get('class') or []))
            attrs += f"#{child['id']}" if child.get('id') else ''
            out.append('  ' * depth + child.name + attrs)
            skeleton(child, depth + 1, out, budget)
        return out

    lines = skeleton(body, 0, [], [400])
    parts = []
    if styles.strip():
        # Plafonné pour laisser sa place au squelette dans le budget d'un fichier.
        parts.append('STYLES:\n' + ' '.join(styles.split())[:4000])
    if links:
        parts.append('FEUILLES EXTERNES: ' + ', '.join(links[:5]))
    if lines:
        parts.append('SQUELETTE:\n' + '\n'.join(lines))
    return '\n'.join(parts)
