"""
Sonde vision via Ollama — décrire une image avec un modèle multimodal local (gemma4:12b, e4b…).
Sert au bench (d) : comparer des modèles candidats sur de vraies images WAMA, en français.

API LOCALE officielle Ollama `/api/chat` (champ `images` base64), par l'appel commun
`llm_utils.ollama_chat` depuis le 2026-10-21. Aucun scraping.
"""
from __future__ import annotations

import base64
import os


def vision_model(tier: str = 'default') -> str:
    """Le modèle de vision LOCAL d'un tier (`default` : ≤16 Go, triage et description ; `fast` :
    ≤8 Go, une question courte page par page — `common/services/page_kind.py`), '' quand aucun
    modèle installé ne voit les images. Le point de résolution de la SONDE (cf.
    `describe_image_ollama`) : un appelant qui veut un autre gabarit passe son tier, pas son nom.
    ⚠ Pas encore le seul de WAMA (relecture du 2026-12-07) : le Describer garde sa cascade
    (`describer/backends/image_backend._best_ollama_vision_model`, une priorité de noms) et
    `llm_utils.get_describer_model('image')` retombe sans exiger la vision — à ramener ici
    (`WAMA_QUALITE §0`)."""
    from wama.common.utils.llm_utils import modele_par_tier
    return modele_par_tier(tier, exige=['completion', 'vision'])


def describe_image_ollama(image_path: str, model: str = '',
                          prompt: str | None = None, timeout: int = 180,
                          keep_alive: str | None = None, num_predict: int | None = None,
                          temperature: float | None = None, seed: int | None = None,
                          top_p: float | None = None, context: str = '', think: bool = True):
    """Décrit une image via un modèle vision Ollama LOCAL. Retourne {'ok', 'description'|'error'}.

    Le seul client de vision de WAMA depuis le 2026-10-20 : le Describer y passe (images et
    images-clés de vidéo), au lieu de son propre appel. `num_predict` borne la longueur (le
    Describer : 1 024 jetons) ; None = le défaut d'Ollama. `temperature` : celle que la card a
    réglée ; None = celle du MODÈLE (son fichier de modèle, comme avant le portage). `seed`,
    `top_p` (2026-10-22) : même règle. `context` (2026-12-03) : les documents joints à la card, par
    la règle commune (`llm_utils.with_context`) ; vide, l'appel est celui d'avant. `think`
    (2026-12-06) : False pour une réponse COURTE — un modèle qui réfléchit d'abord épuise
    `num_predict` avant de répondre (mesuré : gemma4:12b, 12 jetons, réponse vide sur chaque page).

    L'appel est celui de toute conversation (`llm_utils.ollama_chat`, 2026-10-21) : adresse,
    contournement du proxy et MESURE de l'empreinte à la carte (`ollama_host.measured_load`) y
    vivent — cette sonde tenait sa propre copie des trois.

    `model` vide → RÉSOLU par la route commune (`modele_par_tier('default',
    exige=['completion','vision'])`) — plus de nom en dur : l'ancien défaut `'gemma4:12b'`
    aurait désigné un modèle absent à son remplacement par la prospection (même leçon que
    les six noms figés éradiqués de llm_utils le 04/08 ; audit Fabien du 19/08). Le tier
    `default` (≤16 Go) porte l'intention « triage/description rapide », pas « le meilleur ».
    ICI est le point de résolution de la sonde (`vision_model`, qui prend un tier) : les appelants passent
    un modèle explicite (bench), celui de `vision_model(<tier>)`, ou rien — jamais un littéral de repli.

    `keep_alive` : résidence VRAM après réponse (défaut Ollama : 5 min). Une valeur courte
    ('120s') laisse s'enchaîner un LOT d'images sans repayer le chargement des poids, puis
    libère ; '0' décharge tout de suite. Cf. [[llm_utils]], même réglage côté texte.
    """
    if not model:
        model = vision_model()
        if not model:
            return {'ok': False, 'error': "aucun modèle vision résoluble (catalogue et Ollama muets)"}
    if not os.path.exists(image_path):
        return {'ok': False, 'error': f"image introuvable : {image_path}"}
    try:
        with open(image_path, 'rb') as f:
            b64 = base64.b64encode(f.read()).decode()
    except OSError as e:
        return {'ok': False, 'error': f"lecture image : {e}"}

    from wama.common.utils.llm_utils import ollama_chat, with_context
    prompt = prompt or "Décris cette image en français, de façon précise et concise."
    text, error = ollama_chat(
        with_context([{'role': 'user', 'content': prompt, 'images': [b64]}], context), model=model,
        num_predict=int(num_predict) if num_predict is not None else None,
        timeout=timeout, keep_alive=keep_alive, temperature=temperature, seed=seed, top_p=top_p,
        think=think)
    if error:
        return {'ok': False, 'error': error}
    return {'ok': True, 'description': text}
