"""
Sonde vision — décrire une image avec un modèle multimodal : local par Ollama (gemma4:12b, e4b…),
ou distant par sa clé de catalogue (`describe_image`, 2026-12-24).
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
    modèle installé ne voit les images. LE point de résolution d'un modèle de vision dans WAMA
    (cf. `describe_image_ollama`) : un appelant qui veut un autre gabarit passe son tier, pas son
    nom. Depuis le 2026-12-07 la cascade du Describer (`image_backend._best_ollama_vision_model`,
    une priorité de noms), `llm_utils.get_describer_model('image')` (qui retombait sans exiger la
    vision) et la compréhension des références passent ici (`WAMA_QUALITE §0`)."""
    from wama.common.utils.llm_utils import modele_par_tier
    return modele_par_tier(tier, exige=['completion', 'vision'])


def remote_vision_model(user) -> str:
    """La clé d'un modèle de vision DISTANT pour une question courte posée au nom de `user`, '' quand son
    profil n'en ouvre aucun au tirage automatique — d'emblée, sinon quand WAMA est saturé — ou n'envoie
    d'image à aucun (`privacy.gate`). Le tirage commun, curseur à la vitesse : un mot est attendu.
    2026-12-25 : le tri des pages d'une lecture qu'un distant fera (`page_kind`)."""
    from wama.common.privacy.gate import picture_refusing_keys
    from wama.common.utils.auto_model import AUTO, cloud_keys_for, resolve_model_choice
    opened = (cloud_keys_for('captioning', user, automatic=True)
              or cloud_keys_for('captioning', user, automatic=True, when_saturated=True) or [])
    keys = sorted(set(opened) - set(picture_refusing_keys(user, opened)))
    if not keys:
        return ''
    return resolve_model_choice(
        AUTO, spec={'task': 'captioning,text-generation', 'modality': 'image'}, user=user, fallback='',
        quality_intent=0, cloud_keys=keys, candidates=keys) or ''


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


def describe_image(image_path: str, model_key: str, prompt: str | None = None, *, user=None,
                   timeout: int = 180, num_predict: int | None = None,
                   temperature: float | None = None, seed: int | None = None,
                   top_p: float | None = None, context: str = ''):
    """Décrit une image avec le modèle d'une CLÉ DE CATALOGUE — local (`ollama:<nom>` :
    `describe_image_ollama`) ou DISTANT, pour le compte `user`. `{'ok', 'description'|'error'}`.

    La marche 2 du chantier « voir » (Fabien, 2026-12-19, `PROSPECTION_PIPELINE` : « les VLM DISTANTS
    derrière la porte de confidentialité du compte, comme la couche de conversation »), prise le
    2026-12-24 par le Describer. L'appel distant est celui de toute conversation
    (`llm_utils.chat_with_catalog_model` : la clé du compte, son plafond, les quotas) ; l'image n'y
    part que si le profil envoie « tel quel » à cet hébergement (`privacy.gate.picture_refusal`),
    réduite à la borne commune (`REMOTE_MAX_SIDE`).

    La RÉFLEXION est coupée chez un distant : elle compte dans `num_predict`, et une description
    n'en a pas besoin."""
    from wama.common.utils.model_keys import split_key
    call = {'num_predict': num_predict, 'timeout': timeout, 'temperature': temperature,
            'seed': seed, 'top_p': top_p}
    source, model_id = split_key(model_key)
    if source == 'ollama' and model_id:
        return describe_image_ollama(image_path, model=model_id, prompt=prompt, context=context, **call)
    from wama.common.utils.llm_utils import (REMOTE_MAX_SIDE, chat_with_catalog_model,
                                             declared_llm_source, image_to_b64, with_context)
    if not model_id or declared_llm_source(source) is None:
        return {'ok': False, 'error': f"« {model_key} » n'est ni un modèle d'Ollama ni un modèle distant"}
    from wama.common.privacy.gate import picture_refusal
    refusal = picture_refusal(user, source)
    if refusal:
        return {'ok': False, 'error': refusal}
    try:
        encoded = image_to_b64(image_path, REMOTE_MAX_SIDE)
    except OSError as e:                      # absente, ou illisible (`UnidentifiedImageError`)
        return {'ok': False, 'error': f"lecture image : {e}"}
    prompt = prompt or "Décris cette image en français, de façon précise et concise."
    text, error = chat_with_catalog_model(
        model_key, with_context([{'role': 'user', 'content': prompt, 'images': [encoded]}], context),
        user=user, think=False, **call)
    if error or not text:
        return {'ok': False, 'error': error or 'réponse vide'}
    return {'ok': True, 'description': text}
