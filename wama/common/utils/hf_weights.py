"""
Poids d'un modèle rangés dans SON dossier — pour les libs qui n'acceptent pas `cache_dir=`.

LA RÈGLE (une seule, `ROADMAP §5b`) : **le modèle PRINCIPAL est routé explicitement vers son
dossier catégorisé (`models/<catégorie>/<famille>/`), et ses SOUS-DÉPENDANCES HF partagées
(t5, bert, tokenizers, backbones timm…) vont au CACHE PARTAGÉ** — celui que `settings.py` pose
une fois au démarrage. Les deux moitiés comptent : router le modèle sans laisser les
sous-dépendances au cache partagé, c'est éparpiller ; l'inverse, c'est décatégoriser.

QUATRE LEVIERS la tiennent, et le choix n'est PAS une préférence — il est imposé par la lib.
Il se vérifie dans sa SIGNATURE, jamais par habitude (la contrainte de sam3, « n'accepte pas
de `cache_dir=` », était vraie et a masqué pendant 3 semaines qu'il acceptait mieux) :

    A. la lib accepte `cache_dir=`     →  `from_pretrained(repo_id, cache_dir=<dossier>)`
                                          transformers, diffusers, pyannote… : la MAJORITÉ
    B. elle accepte un CHEMIN local    →  CE MODULE : on télécharge nous-mêmes DANS le
                                          dossier, on donne le chemin (sam3, kokoro,
                                          audiocraft depuis le 2026-11-02)
    C. elle a SA variable d'env        →  posée UNE FOIS dans `settings.py`, jamais ailleurs
                                          (`DEEPFACE_HOME`, `TTS_HOME`). ⚠ audiocraft a SA
                                          variable aussi, mais deux familles (MusicGen,
                                          AudioGen) : une variable de processus n'en sert
                                          qu'une — B les sert toutes deux.
                                          `USE_HUB_KERNELS=NO` est du même idiome : non pas OÙ
                                          la lib range, mais ce qu'elle n'a pas à tirer (du code
                                          d'accélération, à chaque chargement). Un processus sans
                                          Django la pose dans son amorce (`common/tts/service.py`).
    D. elle n'offre AUCUN levier       →  `common/utils/hf_cache.hf_cache_scope`, DERNIER
                                          RECOURS, à déclarer dans `RECOURS_ASSUMES`
                                          (`tests_hf_cache_routing`)

⚠ Pourquoi D est le dernier et pas l'uniforme : la bascule restaure l'environnement, **jamais
les fichiers**. Tout ce que la lib télécharge pendant la fenêtre — sous-dépendances comprises —
reste dans le dossier du modèle, ce qui casse la SECONDE moitié de la règle. C'est le mécanisme
exact qui a déposé `timm/resnet18` dans le dossier de table-transformer. D reste LÉGITIME quand
rien d'autre n'existe : ce qui est interdit, c'est d'y aller sans avoir vérifié A, B et C.

⚠ Pourquoi ce module ne remplace PAS `cache_dir=` là où il existe : `from_pretrained` gère la
révision, la reprise de téléchargement, le mode hors-ligne et la disposition de cache HF
(blobs/refs/snapshots). Le remplacer partout, ce serait réimplémenter moins bien ce que la
lib fait déjà. *Une règle, deux idiomes.*

⚠ Ce module REMPLACE la bascule d'environnement (`hf_cache_scope`) partout où la lib accepte
un chemin — mesuré le 2026-09-03 : c'est le cas de kokoro (`KModel(config=…, model=…)`) et de
sam3 (`build_sam3_image_model(checkpoint_path=…, load_from_HF=False)`), les deux seuls
adopteurs de la bascule. Différence décisive : le scope restaure l'environnement, **jamais les
fichiers** — il laisse donc les sous-dépendances dans le dossier du modèle. Ici, rien ne sort
de sa place, parce que rien n'est détourné.
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Optional, Sequence

logger = logging.getLogger(__name__)


def poids_locaux(repo_id: str, dossier: str | Path, *,
                 patterns: Optional[Sequence[str]] = None,
                 token: Optional[str] = None,
                 revision: Optional[str] = None) -> str:
    """Chemin LOCAL des poids de `repo_id`, garantis présents sous `dossier`.

    Args:
        repo_id  : dépôt HuggingFace (`bosonai/higgs-audio-v2-...`).
        dossier  : dossier de famille du modèle (`AI-models/models/speech/higgs`), celui-là
                   même qu'on passerait à `cache_dir=`.
        patterns : `allow_patterns` — ne tirer que ce dont on a besoin (un jeu cohérent,
                   jamais le dépôt entier ; même esprit que l'installeur).
        token    : jeton HF si le dépôt est privé/gated.
        revision : révision épinglée si on en veut une.

    Rend le chemin du snapshot. **Aucune variable d'environnement n'est touchée.**

    Hors-ligne d'abord : on tente une résolution PUREMENT locale, et on ne va au réseau que
    si les poids manquent. Sans cela, un modèle déjà présent ferait quand même un aller-retour
    HTTP à chaque chargement — et un incident réseau ferait échouer un chargement qui n'avait
    besoin de rien.

    ⚠ « Présent » se VÉRIFIE (2026-09-28) : `snapshot_download(local_files_only=True)` rend le
    dossier de la révision dès que sa référence existe, SANS regarder ce qu'il contient. Un
    chargement avorté laisse une config seule (cas Qwen3-ASR-1.7B, 4 Mo) : ce snapshot passait
    pour « les poids », et le chargement échouait sans jamais tirer le reste. Le résultat local
    n'est retenu que s'il porte ce qu'on a demandé (`_holds`).
    """
    from huggingface_hub import snapshot_download

    dossier = str(dossier)
    Path(dossier).mkdir(parents=True, exist_ok=True)
    commun = dict(repo_id=repo_id, cache_dir=dossier, revision=revision)
    if patterns:
        commun['allow_patterns'] = list(patterns)

    try:
        local = snapshot_download(local_files_only=True, **commun)
        if _holds(local, patterns):
            return local
        logger.info('[hf_weights] %s incomplet dans %s — téléchargement du reste', repo_id, dossier)
    except Exception:
        logger.info('[hf_weights] %s absent de %s — téléchargement', repo_id, dossier)
    path = snapshot_download(token=token, **commun)
    # Ce qui vient d'être tiré se vérifie comme par la route (2026-11-05) : contre l'empreinte que
    # le Hub publie pour la révision — la librairie ne contrôle que la taille.
    from wama.model_manager.services.model_installer import verify_hf_snapshot
    checked = verify_hf_snapshot(repo_id, path, token=token)
    if not checked['ok']:
        raise RuntimeError(checked['error'])
    return path


def _holds(snapshot: str | Path, patterns: Optional[Sequence[str]]) -> bool:
    """Le snapshot local porte-t-il ce qu'on a demandé ? Avec `patterns` : chacun désigne au
    moins un fichier. Sans : des POIDS complets, au sens du jugement commun de « téléchargé »
    (`prospector.installed_weights_complete` — le même que la découverte du catalogue)."""
    root = Path(snapshot)
    if patterns:
        return all(any(root.glob(p)) or any(root.rglob(p)) for p in patterns)
    from wama.model_manager.services.prospector import installed_weights_complete
    return installed_weights_complete(root)
