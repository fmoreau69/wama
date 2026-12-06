"""Le TYPE des pages d'un document — manuscrit, tableau, graphique… — demandé à un petit modèle de
vision, page par page, et celui du document par la majorité de ses pages.

Décision de Fabien, 2026-12-06 : *« On peut détecter la tâche et adapter la sélection automatique
du modèle en fonction de ce qu'il fait le mieux ? »* — puis *« par document pour commencer »* et
*« pour le manuscrit, on interroge un petit modèle à chaque page »*. Aucun lecteur ne gagne partout
(`WAMA_QUALITE §0`, banc fr-bench-pdf2md) : le type du document est la FAMILLE sur laquelle le tirage
classe les lecteurs (`select_model(benchmark_family=…)`, mesure WAMA restreinte à ces pages).

La brique ne connaît aucune app : l'appelant donne ses types (`{valeur: ce qu'elle désigne}` — le
mode de lecture du Reader) et le document ; elle rend le type retenu et la réponse de chaque page.
Le modèle est celui de la sonde vision commune (`vision_probe.describe_image_ollama`), résolu par
elle au tier rapide (`vision_probe.vision_model('fast')`) : un modèle LOCAL qui voit les images — les
pages ne quittent pas la machine pour être triées.
"""
from __future__ import annotations

import logging
import os
import re
from collections import Counter
from typing import Dict, List, Optional

logger = logging.getLogger(__name__)

#: Pages interrogées au plus par document : un échantillon RÉGULIER au-delà (la majorité d'un long
#: document ne demande pas chacune de ses pages, et chaque question coûte quelques secondes).
MAX_ASKED_PAGES = 30
#: Résolution à laquelle une page de PDF est montrée au modèle : de quoi voir une écriture, un
#: tableau ou un graphique, pas de quoi lire un petit texte — ce n'est pas la lecture.
PAGE_KIND_DPI = 100
#: Jetons de la réponse : un mot est attendu.
ANSWER_TOKENS = 12
#: Résidence du modèle entre deux pages, puis libéré pour le lecteur.
KEEP_ALIVE = '30s'


def asked_pages(count: int, limit: int = MAX_ASKED_PAGES) -> List[int]:
    """Les numéros de page (0…) à interroger parmi `count` : toutes jusqu'à `limit`, sinon un
    échantillon régulier et reproductible."""
    if count <= limit:
        return list(range(count))
    step = count / limit
    return sorted({int(k * step) for k in range(limit)})


def kind_question(kinds: Dict[str, str]) -> str:
    """La question posée pour chaque page : un seul mot parmi les valeurs de `kinds`."""
    choices = '\n'.join(f'- {value} : {meaning}' for value, meaning in kinds.items())
    return ("Regarde cette page de document. Quel est son contenu PRINCIPAL ? Réponds par UN SEUL "
            f"mot de la liste, sans rien d'autre :\n{choices}")


def read_answer(answer: str, kinds) -> Optional[str]:
    """La valeur de `kinds` que la réponse nomme en premier, None si elle n'en nomme aucune.
    Une valeur à tiret bas se reconnaît aussi écrite avec une espace (« small text »), et par le
    libellé que la question montre (« Tableaux », « Graphiques / schémas » : chacune de ses
    parties) — un modèle peut répondre dans la langue de la question."""
    text = (answer or '').lower()
    found = []
    for value in kinds:
        label = kinds.get(value, '') if isinstance(kinds, dict) else ''
        forms = {value.lower(), value.lower().replace('_', ' ')}
        forms |= {part.strip().lower() for part in str(label).split('/') if part.strip()}
        for form in forms:
            match = re.search(rf'(?<![\w]){re.escape(form)}(?![\w])', text)
            if match:
                found.append((match.start(), value))
    return min(found)[1] if found else None


def majority(answers: List[Optional[str]], kinds) -> Optional[str]:
    """Le type le plus fréquent des pages reconnues ; à égalité, le premier dans l'ordre de `kinds`
    (l'ordre de l'appelant), None si aucune page n'a été reconnue."""
    counts = Counter(a for a in answers if a)
    if not counts:
        return None
    best = max(counts.values())
    return next(value for value in kinds if counts.get(value) == best)


def document_kind(path: str, kinds: Dict[str, str], work_folder: str, *, model: str = '',
                  progress=None) -> dict:
    """Le type du document `path` (un PDF, ou une image : une page) parmi `kinds`.

    Rend `{'kind': valeur ou None, 'pages': [(n° de page, valeur ou None)], 'model': modèle,
    'error': raison quand rien n'a pu être demandé}`. Ne lève jamais : un tri impossible laisse le
    tirage classer sur la mesure entière. `work_folder` : dossier de l'appelant où les pages d'un
    PDF sont rendues (il le nettoie). `progress(fait, total)` : facultatif."""
    from wama.common.utils.pdf_pages import pdf_page_count, pdf_page_images
    from wama.model_manager.services.vision_probe import describe_image_ollama, vision_model

    out = {'kind': None, 'pages': [], 'model': '', 'error': ''}
    model = model or vision_model('fast')
    if not model:
        out['error'] = 'aucun modèle de vision local'
        return out
    out['model'] = model
    if path.lower().endswith('.pdf'):
        numbers = asked_pages(pdf_page_count(path))
        images = pdf_page_images(path, work_folder, dpi=PAGE_KIND_DPI, prefix='kind', pages=numbers)
        pages = list(zip(numbers, images)) if len(images) == len(numbers) else list(enumerate(images))
    else:
        pages = [(0, path)] if os.path.exists(path) else []
    if not pages:
        out['error'] = 'aucune page lisible'
        return out
    question = kind_question(kinds)
    for done, (number, image) in enumerate(pages, start=1):
        answer = describe_image_ollama(image, model=model, prompt=question, keep_alive=KEEP_ALIVE,
                                       num_predict=ANSWER_TOKENS, temperature=0.0, think=False)
        if not answer.get('ok'):
            logger.info('[page_kind] page %s : %s', number, answer.get('error'))
        out['pages'].append((number, read_answer(answer.get('description', ''), kinds)
                             if answer.get('ok') else None))
        if progress:
            progress(done, len(pages))
    out['kind'] = majority([kind for _n, kind in out['pages']], kinds)
    if out['kind'] is None:
        out['error'] = 'aucune page reconnue'
    return out
