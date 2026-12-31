"""
Model Registry - Unified model discovery across all WAMA apps and external sources.
"""

import json
import logging
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Dict, List, Optional
from dataclasses import dataclass, field

from wama.common.external_sources import hf_platform_ref, hf_repo
from wama.common.utils.model_capabilities import (SEED, TEMPERATURE, TOP_P, ollama_parameter,
                                                  ollama_recommended_temperature)
from .model_quality import (
    active_params_b as _params_actifs,
    apriori_quality_index as _indice_qualite,
    params_in_billions as _params_b,
)
from enum import Enum

logger = logging.getLogger(__name__)


#: TÂCHE déclarée d'une famille Ollama : préfixe de famille → ce que WAMA ne peut pas lire d'Ollama.
#: Ollama rend `completion, vision` à `translategemma:12b` comme à un généraliste : la famille
#: DÉCLARE sa tâche (`translation`), déclaration HUMAINE, jamais devinée. La SPÉCIALITÉ, troisième
#: axe posé le 2026-08-19 pour le même cas, est RETIRÉE le 2026-12-21 (`REMOVAL_LEDGER`) : la tâche
#: la remplace depuis le 2026-12-20.
#: ⚠ REMPLACE `SPECIALISATIONS_OLLAMA` le 2026-09-16 : la spécialité ne suffisait pas, c'est la
#: TÂCHE qui manquait. La découverte écrivait `task='text-generation'` pour TOUT ce qui n'est pas
#: un embedding, et en déduisait `model_type='llm'` — mesuré : `glm-ocr` (OCR) déclarait donc
#: exactement la même chose que `qwen3.8` (chat), et il a été TIRÉ pour une conversation parce
#: qu'il était le plus léger du lot. Le même modèle est pourtant décrit PRÉCISÉMENT ailleurs dans
#: WAMA (`reader:glm-ocr`, tâche `ocr`) : c'est la règle de découverte qui était imprécise, pas la
#: taxonomie.
#: `task` : vocabulaire `ModelTask`. La CATÉGORIE s'en DÉRIVE (`model_type_for_task`) — jamais
#: posée à la main.
FAMILLES_OLLAMA = {
    # La TÂCHE `translation` (2026-12-20, décision de Fabien) : sa catégorie (`nlp`) le tient hors des
    # tirages de conversation, que la spécialité `translation` assurait jusque-là ; et l'app Translator
    # le tire par la tâche, où un généraliste noté pour elle peut aussi entrer.
    'translategemma': {'task': 'translation'},
    # `params` : le seul réglage que GLM-OCR LIT est la langue (`glm_ocr_backend._ocr_image`,
    # mesuré le 2026-09-29) — fait porté jusqu'au 2026-10-07 par une ligne en DOUBLE
    # `reader:glm-ocr`, retirée avec le select du reader par source : un modèle Ollama se déclare
    # UNE fois, ici, pour toutes les apps.
    'glm-ocr':        {'task': 'ocr', 'params': ['language']},
    # 2026-10-10 (décision de Fabien : « ajouter les meilleurs ») — OCR documentaires servis par
    # Ollama depuis leur GGUF du Hub (`hf.co/<org>/<dépôt>`, `prospector.spec_for_choice`) : la
    # famille se lit sur le NOM DU DÉPÔT (`_ollama_family`), quel que soit le publieur du GGUF.
    # `reading` (2026-12-04) : ce que la FICHE du modèle demande à qui l'appelle — sa consigne
    # (`prompt`, '' = aucune), le plus grand côté de l'image (`max_side`), l'échantillonnage. Lu par
    # `glm_ocr_backend._ocr_image`. Un modèle dont la consigne est figée ne lit PAS la langue.
    # `structured` : il rend la mise en page (titres, tableaux, ratures) — le Reader ne la refait pas.
    'paddleocr-vl':   {'task': 'ocr', 'params': [], 'reading': {'prompt': 'OCR:'}},
    'chandra-ocr':    {'task': 'ocr', 'params': ['language'], 'reading': {'structured': True}},
    'lightonocr':     {'task': 'ocr', 'params': [], 'reading': {
        'prompt': '', 'max_side': 2048, 'temperature': 0.2, 'top_p': 0.9, 'structured': True}},
    'dots.mocr':      {'task': 'ocr', 'params': ['language']},
}


def _engine_flags(config: dict, model_id: str, caps: dict) -> dict:
    """`caps` réalignées sur ce que le moteur d'un modèle DÉCLARE (`apply_engine_flags`) — la classe
    se dérive du moteur porté par la déclaration (`config['engine']` ou sa composition), par la porte
    commune, jamais importée par son chemin ; sans classe, rien n'est contesté. Née pour le composer,
    empruntée par toute découverte qui déclare sa ligne à côté de son moteur (Phonon, 2026-11-07)."""
    from wama.common.backends.manager import backend_for_engine
    from wama.common.utils.model_capabilities import apply_engine_flags
    engine = config.get('engine') or ((config.get('composition') or {}).get('runtime') or {}).get('engine')
    cls = backend_for_engine(engine, model_id) if engine else None
    return apply_engine_flags(caps, cls, model_id) if cls is not None else caps


def _ollama_family(name: str) -> str:
    """Nom de FAMILLE d'un modèle Ollama pour `FAMILLES_OLLAMA` : le tag sans sa variante
    (`glm-ocr:latest` → `glm-ocr`) ; pour un GGUF tiré du Hub, le nom du DÉPÔT
    (`hf.co/PaddlePaddle/PaddleOCR-VL-1.6-GGUF:Q4_K_M` → `paddleocr-vl-1.6-gguf`) — le publieur
    d'une quantification ne dit rien du modèle, son nom de dépôt si."""
    base = (name or '').split(':')[0].lower()
    return base.rsplit('/', 1)[-1] if base.startswith('hf.co/') else base


def ollama_declaration(name: str) -> dict:
    """Ce que `FAMILLES_OLLAMA` déclare du modèle `name`, {} hors de toute famille déclarée."""
    family = _ollama_family(name)
    return next((declared for prefix, declared in FAMILLES_OLLAMA.items()
                 if family and family.startswith(prefix)), {})


#: Ce que les métadonnées d'un GGUF (`model_info` de `/api/show`) disent de l'origine du modèle :
#: l'adresse du dépôt du modèle dont il dérive, une clé par modèle d'origine.
_GGUF_BASE_URL = re.compile(r'^general\.base_model\.\d+\.repo_url$')
_HUB_URL = re.compile(r'^https?://huggingface\.co/([^/\s]+/[^/\s?#]+)')


def ollama_languages(infos: dict, name: str = '') -> list:
    """Les langues d'un modèle servi par Ollama, d'après les métadonnées de son GGUF (`model_info`
    de `/api/show`) : celles qu'il déclare (`general.languages`), sinon celles de la carte du dépôt
    du Hub dont il dit dériver (`general.base_model.<n>.repo_url`), sinon — un GGUF tiré du Hub
    (`hf.co/<org>/<dépôt>:<variante>`) — celles de la carte de son propre dépôt ; les cartes par
    `provenance.card_languages`, la lecture que la synchronisation des fournisseurs fait aussi.
    `[]` quand rien ne les dit : jamais déduites d'un nom (2026-12-22)."""
    from .prospector import declared_languages
    infos = infos or {}
    languages = declared_languages(infos.get('general.languages'))
    if languages:
        return languages
    from .provenance import card_languages
    repos = [found.group(1) for key in sorted(k for k in infos if _GGUF_BASE_URL.match(str(k)))
             for found in [_HUB_URL.match(str(infos.get(key) or ''))] if found]
    if (name or '').lower().startswith('hf.co/'):
        repos.append(name[len('hf.co/'):].split(':', 1)[0])
    for repo in repos:
        languages = card_languages(repo)
        if languages:
            return languages
    return []


def transformers_class_known(class_name) -> bool:
    """Vrai si `class_name` est exporté par le `transformers` d'un ENVIRONNEMENT D'EXÉCUTION —
    lecture paresseuse (`dir()` d'un `_LazyModule` n'importe aucun sous-module ; `hasattr` l'aurait
    importé), posée dans chacun (`library_index.class_environments`). UNE lecture pour deux
    consommateurs (2026-11-17) : la dérivation du moteur ici, et la preuve du rôle `model`
    (`role_utils.ENGINE_PROOFS`), qui la tenait seul.

    Multi-venv (2026-12-07) : « installé » voulait dire « dans le venv de CE processus ». Une classe
    que porte le transformers d'un autre environnement (PP-DocLayoutV3, transformers 5 du venv
    `transformers`) prouve son moteur : le modèle s'exécutera là (`environment_runner
    .model_environments`), la dérivation ne le refuse plus."""
    from wama.common.services.library_index import class_environments
    return bool(class_name) and bool(class_environments('transformers', [str(class_name)]))


def _classes_known(config: dict) -> bool:
    """Une des `architectures` du `config.json` est exportée par le transformers d'un environnement
    d'exécution — UNE sonde par environnement pour toutes les classes nommées."""
    from wama.common.services.library_index import class_environments
    return bool(class_environments('transformers', config.get('architectures') or []))


def _remote_only(config: dict) -> bool:
    """Le `config.json` ne décrit QUE du code distant : `auto_map` déclaré et aucune de ses
    `architectures` dans un transformers d'exécution. La même preuve que celle du rôle `model`
    (`role_utils.ENGINE_PROOFS`) — appliquée ici à la dérivation, qui sinon posait le moteur
    qu'il réfute ensuite."""
    return bool(config.get('auto_map')) and not _classes_known(config)


def _classes_not_installed(config: dict) -> bool:
    """Le `config.json` nomme des classes dont AUCUNE n'est dans le transformers d'un environnement
    d'exécution — sans code distant (`_remote_only` couvre l'autre cas). Aucun transformers ne
    l'exécute : la signature ne prouve pas son moteur (2026-11-17, `fluid-speech-pro` :
    `ParakeetForTDT`, une classe de transformers 5.23 en développement, absente de la 4.57
    installée — dérivé `transformers`, le modèle n'avait aucun moteur qui l'exécute). C'est le trou
    que notait `PROSPECTION_PIPELINE` le 2026-10-01 : « l'installation devrait vérifier
    `library_name` contre la librairie réellement installée »."""
    return bool(config.get('architectures')) and not _classes_known(config)


def _weight_formats(snapshot: Path) -> set:
    from wama.model_manager.services.prospector import _WEIGHT_EXTS
    exts = {next((e for e in _WEIGHT_EXTS if p.name.lower().endswith(e)), None)
            for p in snapshot.rglob('*') if p.is_file() or p.is_symlink()}
    exts.discard(None)
    return exts


def _engine_proven_by_format(snapshot: Path):
    """Le moteur que PROUVE le format des poids du snapshot, quand ils sont TOUS d'un seul
    format de `prospector.WEIGHT_FORMAT_ENGINES` (la table des rôles) ; sinon None."""
    from wama.model_manager.services.prospector import WEIGHT_FORMAT_ENGINES
    exts = _weight_formats(snapshot)
    return WEIGHT_FORMAT_ENGINES.get(exts.pop()) if len(exts) == 1 else None


def _engine_of_a_proving_format(snapshot: Path):
    """Parmi des poids de PLUSIEURS formats, le moteur du seul format qui en prouve un
    (`prospector.WEIGHT_FORMAT_ENGINES`) — None si aucun ou plusieurs. Ne sert que quand la
    signature des fichiers de config ne prouve rien : un dépôt qui publie l'archive `.nemo` ET un
    portage transformers que le venv n'exécute pas est un modèle NeMo (fluid-speech-pro)."""
    from wama.model_manager.services.prospector import WEIGHT_FORMAT_ENGINES
    engines = {WEIGHT_FORMAT_ENGINES[e] for e in _weight_formats(snapshot) if e in WEIGHT_FORMAT_ENGINES}
    return engines.pop() if len(engines) == 1 else None


def _revisions(path) -> list:
    """Les révisions d'un snapshot : `snapshots/*` du cache HuggingFace, sinon le dossier lui-même."""
    if not path:
        return []
    root = Path(path)
    return sorted(root.glob('snapshots/*')) or ([root] if root.is_dir() else [])


def _signature(rev: Path, index: bool = True) -> tuple:
    """`(model_index.json, config.json)` d'une révision, lus (None : absent, ou non demandé —
    `index=False`). LÈVE sur un fichier illisible (`OSError`, `ValueError`) : l'appelant ne conclut
    pas."""
    import json as _json
    index_file, config = rev / 'model_index.json', rev / 'config.json'
    return (_json.loads(index_file.read_text(encoding='utf-8')) if index and index_file.is_file() else None,
            _json.loads(config.read_text(encoding='utf-8')) if config.is_file() else None)


def snapshot_classes(path) -> tuple:
    """`(librairie, [classes])` que nomme le snapshot pour son exécution — `diffusers` et le
    `_class_name` de son `model_index.json`, `transformers` et les `architectures` de son
    `config.json`, dans l'ordre de la convention HuggingFace de `snapshot_engine_verdict` —,
    `('', [])` sinon (aucun snapshot, rien de nommé, illisible). Une classe ne vaut BESOIN que pour
    le moteur qui l'exécute : c'est l'appelant qui la confronte au moteur du modèle (la dérivation de
    son environnement, `environment_runner.model_environments`) — le `config.json` d'un portage
    transformers ne dit rien de ce qu'exige un modèle que NeMo exécute (fluid-speech-pro)."""
    for rev in _revisions(path):
        try:
            index, config = _signature(rev)
        except (OSError, ValueError):
            return '', []
        if index is not None:
            name = index.get('_class_name')
            return ('diffusers', [name]) if name else ('', [])
        if config is not None:
            names = [a for a in (config.get('architectures') or []) if a]
            return ('transformers', names) if names else ('', [])
    return '', []


def snapshot_engine_verdict(path) -> Optional[tuple]:
    """Ce que le SNAPSHOT d'un modèle dit de son moteur : `(prouvé, classe lue, réfuté)`, ou None
    quand il ne porte aucune signature (chemin absent, aucun fichier de config, illisible).

      • `prouvé` — le moteur que le disque établit : le format des poids
        (`_engine_proven_by_format`), sinon la convention HuggingFace (`model_index.json` →
        diffusers, `config.json` → transformers) ;
      • `réfuté` — le moteur que la signature NOMME mais que sa preuve écarte : un `config.json`
        de code DISTANT seul (`_remote_only`), ou des classes qu'aucun environnement d'exécution ne
        porte (`_classes_not_installed`), nomme `transformers`, qu'aucun transformers n'exécute
        par ses classes.

    UNE lecture, deux consommateurs (2026-11-06) : la dérivation de la synchro
    (`_overlay_engines_derived_from_disk`) et la pose des faits de la CARTE à l'installation
    (`provenance.record_after_install`) — voir `refuted_engine`."""
    for rev in _revisions(path):
        try:
            proven_engine = _engine_proven_by_format(rev)
            index, config = _signature(rev, index=not proven_engine)
            if proven_engine:
                # Le FORMAT des poids prouve le moteur (2026-10-06, Swin2SR d'Optimum : le
                # `config.json` recopié du modèle d'origine faisait dériver `transformers`,
                # qui n'ouvre pas un `.onnx`). Prime sur la signature des fichiers de config.
                class_name = ','.join((config or {}).get('architectures') or [])
                return proven_engine, class_name, None
            if index is not None:
                return ('diffusers', index.get('_class_name') or '', None)
            if config is not None:
                data = config
                class_name = ','.join(data.get('architectures') or []) \
                    or data.get('model_type') or ''
                # Code DISTANT (`auto_map`) dont aucune classe n'est dans le transformers
                # installé : la signature ne PROUVE pas le moteur (2026-10-01, YuE2-3B
                # dérivé `transformers` alors que son moteur est le pipeline vendorisé
                # `yue`). Le vide reste un vide — une déclaration validée le comblera ; un
                # moteur faux, lui, aurait bloqué cette déclaration. De même des classes
                # NOMMÉES qu'aucun transformers installé ne porte (2026-11-17) — et alors, un
                # format de poids qui prouve un moteur le dit (`.nemo` à côté du portage).
                if _remote_only(data) or _classes_not_installed(data):
                    return _engine_of_a_proving_format(rev), class_name, 'transformers'
                return 'transformers', class_name, None
        except (OSError, ValueError) as e:          # illisible : on ne conclut pas
            logger.debug(f"[engines] signature illisible pour {rev} : {e}")
            return None
    return None


def installed_transformers_gap(path) -> str:
    """Pourquoi AUCUN moteur n'exécute ce snapshot, quand la cause est la VERSION de transformers,
    ou '' : son `config.json` nomme des classes (sans code distant) dont aucune n'est dans le
    transformers d'un environnement d'exécution, et le format de ses poids ne prouve aucun autre
    moteur. La même preuve que la dérivation (`snapshot_engine_verdict`, `_classes_not_installed`)
    et que le rôle `model` (`role_utils.ENGINE_PROOFS`) : le rôle ne peut rien déclarer de plus.

    POURQUOI (2026-12-06, PP-DocLayoutV3, demande de Fabien). La route disait « aucun moteur
    DÉCLARÉ » et relançait le rôle `model`, qui retirait `transformers` pour la même raison : la
    vraie cause, une classe que le transformers du venv (4.57) ne porte pas, n'était dite nulle
    part — et son remède n'est pas un manifeste mais une décision d'ENVIRONNEMENT. Depuis le
    2026-12-07 chaque environnement d'exécution est mesuré : un environnement dont le transformers
    porte la classe EXÉCUTE le modèle, et il n'y a plus de manque à dire."""
    verdict = snapshot_engine_verdict(path)
    if not verdict or verdict[0] or verdict[2] != 'transformers':
        return ''
    data = {}
    for rev in _revisions(path):
        try:
            data = _signature(rev, index=False)[1] or {}
        except (OSError, ValueError):
            return ''
        if data:
            break
    if data.get('auto_map') or not _classes_not_installed(data):
        return ''                          # code distant : le moteur `transformers-remote-code`
    from wama.common.services.library_index import environment_version
    from wama.common.utils.service_supervision import executing_environments
    measured = ', '.join(f"{environment_version('transformers', name) or 'absent'} dans « {name} »"
                         for name in executing_environments())
    # La CAUSE seule : le remède (une version publiée qui les porte, sinon un environnement ou un
    # backend) est le geste de la route, que `route_run.next_move` met à la suite — le dire ici le
    # faisait répéter (2026-12-09, cohere-transcribe-2.0).
    return (f"aucun transformers d'un environnement d'exécution ({measured}) ne porte les classes "
            f"que nomme le modèle ({', '.join(data['architectures'])})")


def refuted_engine(path, model_key: str, engine: str, task: str = '') -> str:
    """La RAISON pour laquelle `engine` n'est PAS un fait pour ce modèle, ou '' s'il en est un.

    Un moteur est réfuté quand le snapshot nomme ce moteur et que sa preuve l'écarte
    (`snapshot_engine_verdict`, code distant seul pour `transformers`) ET qu'aucun backend de ce
    moteur ne SERT le modèle (`backend_for_engine`, la résolution des consommateurs). La seconde
    condition est mesurée, pas supposée : `LocateAnythingBackend` exécute un code distant par
    `transformers` (`trust_remote_code`) et nomme son modèle — son moteur tient.

    POURQUOI (2026-11-06, ACE-Step 1.5, demande de Fabien : « corrige la source du moteur »). La
    dérivation du 2026-09-07 avait posé `transformers` sur ACE-Step (`dc48305c4`) : son
    `config.json` racine décrit le code d'ACE-Step (`auto_map`), aucune classe de transformers.
    La preuve du 01/10 (`_remote_only`) ne corrigeait que les dérivations SUIVANTES ; la valeur
    déjà écrite passait pour une déclaration (`deja_declares`) et barrait la proposition validée
    (`proposals.fill_empty` ne comble qu'un vide). La carte du Hub (`library_name:
    transformers`, `custom_code`) l'aurait reposée à chaque installation. Un fait que la mesure
    contredit ne se protège pas : c'est l'unique cas où une dérivation défait une valeur."""
    if not engine:
        return ''
    verdict = snapshot_engine_verdict(path)
    if not verdict or verdict[2] != engine:
        return ''
    from wama.common.backends.manager import backend_for_engine
    from wama.common.utils.model_keys import backend_model_id
    if backend_for_engine(engine, backend_model_id(model_key or ''), task=task) is not None:
        return ''
    return (f"aucun transformers d'un environnement d'exécution n'exécute la signature du snapshot "
            f"({verdict[1] or 'classe non nommée'} : code distant, ou classes absentes) et "
            f"aucun backend du moteur {engine!r} ne sert ce modèle")


def _type_ollama(task: str):
    """CATÉGORIE d'un modèle Ollama, DÉRIVÉE de sa tâche — membre `ModelType`, jamais une chaîne.

    `model_type_for_task` rend la valeur textuelle ; le contrat de `ModelInfo` est le membre
    (`model_sync` lit `.value`). ⚠ Mesuré le 2026-09-16 : sans cette conversion, deux modèles
    échouaient au sync avec « 'str' object has no attribute 'value' » — et la ligne restait telle
    quelle, donc l'erreur ne se voyait que dans le compte-rendu.
    Tâche inconnue ou absente → `LLM`, le comportement d'avant.
    """
    from ..models import model_type_for_task
    valeur = model_type_for_task(task) if task else None
    try:
        return ModelType(valeur) if valeur else ModelType.LLM
    except ValueError:
        return ModelType.LLM


#: Étiquette d'Ollama qui est une EMPREINTE sha256 complète, pas un tag tiré par quelqu'un.
_DIGEST_TAG_RE = re.compile(r'^[0-9a-f]{64}$')


def is_ollama_runner_alias(name: str) -> bool:
    """Ce nom Ollama désigne-t-il un manifeste INTERNE du démon plutôt qu'un modèle ?

    Ollama 0.40 écrit, à côté d'un modèle tiré, un manifeste propre à son moteur :
    `library/llamacpp/<empreinte>`, `"runner": "llamacpp"`, couches marquées `"from":
    "qwen3.5:4b"` — écrit à la même seconde que le modèle dont il dérive. Le 2026-10-07,
    `ollama list` l'a montré comme un modèle ; WAMA en a fait la ligne
    `ollama:llamacpp:96f38c…`, doublon de qwen3.5:4b, TIRÉE par le sélecteur (journal du
    11/10). Personne ne tire un tag de 64 caractères hexadécimaux : c'est une référence de
    contenu, jamais un nom de modèle. Le nom du moteur (`llamacpp`, `ggml`…) n'est pas lu —
    une autre exécution rendrait le même motif sous un autre nom."""
    _, sep, tag = (name or '').rpartition(':')
    return bool(sep) and bool(_DIGEST_TAG_RE.match(tag))


def _check_hf_model_downloaded(cache_dir: Path, repo_id: str, *, weights_required: bool = True) -> bool:
    """
    Check if a HuggingFace model is downloaded in the cache directory.

    HuggingFace cache structure: models--<org>--<model>/snapshots/<hash>/

    « Téléchargé » = des POIDS COMPLETS (`prospector.installed_weights_complete`), plus seulement un
    dossier muni de `snapshots/` ou `blobs/` (2026-09-28 : Qwen3-ASR-1.7B passait « ready » avec
    sa seule config). `weights_required=False` pour une RECETTE sans poids propres (pipeline
    pyannote) : le dossier suffit alors, comme avant.
    """
    if not cache_dir or not repo_id:
        return False

    def _complete(path: Path) -> bool:
        if not weights_required:
            return (path / "snapshots").exists() or (path / "blobs").exists()
        from .prospector import installed_weights_complete
        return installed_weights_complete(path)

    try:
        cache_dir = Path(cache_dir)
        if not cache_dir.exists():
            return False

        # Convert repo_id to cache folder name (e.g., "Wan-AI/Wan2.2-T2V" -> "models--Wan-AI--Wan2.2-T2V")
        folder_name = f"models--{repo_id.replace('/', '--')}"
        model_path = cache_dir / folder_name

        if model_path.exists() and model_path.is_dir() and _complete(model_path):
            return True

        # Scan cache dir for matching folders (handles nested/varied structures)
        try:
            for path in cache_dir.iterdir():
                if path.is_dir() and folder_name in path.name and _complete(path):
                    return True
        except (PermissionError, OSError):
            pass

    except Exception as e:
        logger.debug(f"Error checking HF model {repo_id}: {e}")

    return False


# Taxonomie UNIQUE : celle du modele Django. Elle etait REDECLAREE ici a l'identique, et les deux
# copies ont derive trois fois — 'music'/'ocr', puis 'composer'/'reader', puis 'embedding' (ecrit
# en base sans figurer dans aucune des deux). Les commentaires << alignees sur l'enum de decouverte >>
# cote models.py traitaient le symptome ; la cause etait le doublon. Reexporte pour que les imports
# existants (`from .model_registry import ModelType, ModelSource`) restent valides.
from ..models import ModelType, ModelSource  # noqa: F401,E402

#: YOLOPv2 (CAIC-AD, MIT) — consommé par le Lab (cam_analyzer), DÉCLARÉ ici (`_discover_road_models`)
#: : clé d'une version GitHub (`github:{dépôt}:{tag}`, la forme du balayage des versions), fichier
#: du pilote `files`, origine la version officielle. Taille et empreinte MESURÉES deux fois le
#: 2026-10-10 (téléchargement neuf et fichier en place) et revérifiées le 2026-10-16.
YOLOPV2_KEY = 'github:CAIC-AD/YOLOPv2:V0.0.1'
YOLOPV2_FILES = [
    {'path': 'yolopv2.pt', 'size': 156380200,
     'sha256': 'f2a8c8374203ae3e67ff9c184e931f763957de92a993b23269e4e721627f1f8c',
     'origin': {'source': 'github', 'release': 'CAIC-AD/YOLOPv2:V0.0.1', 'file': 'yolopv2.pt'}},
]


def yolopv2_folder() -> Path:
    """Le dossier de YOLOPv2 — celui que le profil du cam_analyzer lit depuis toujours
    (`vision/yolo/segment`)."""
    from django.conf import settings
    return Path(settings.MODEL_PATHS['vision']['yolo']) / 'segment'


def _declared_here() -> set:
    """Les fichiers que les lignes DÉCLARÉES par ce registre portent (chemins résolus) : un
    balayage de dossier ne les reprend pas sous une autre ligne (YOLOPv2 n'est pas un poids
    YOLO de l'anonymizer)."""
    try:
        return {(yolopv2_folder() / f['path']).resolve() for f in YOLOPV2_FILES}
    except Exception:
        return set()


#: Mode d'app (raccourci imager) -> NOTRE tache canonique. `i2i` n'y figure pas VOLONTAIREMENT :
#: accepter une image de reference (SD img2img) n'est pas le metier d'un modele d'EDITION, et la
#: table ci-dessous decide de metiers. C'est deja le jugement du code qui calcule `_task` — un
#: `t2i+i2i` reste texte->image.
MODE_VERS_TACHE = {'t2i': 'text-to-image', 't2v': 'text-to-video',
                   'i2v': 'image-to-video', 'edit': 'image-to-image'}


# (idem ModelType : la source vient de models.py, plus de copie ici.)


@dataclass
class ModelInfo:
    """Unified model information structure."""
    id: str
    name: str
    model_type: ModelType
    source: ModelSource
    description: str = ""
    description_short: str = ""   # une ligne pour l'aide sous le sélecteur (sinon dérivé du long)
    #: La découverte ne SAIT rien de ce que fait le modèle et l'a dit par un texte générique
    #: (« Snapshot HuggingFace installé… », « Ollama LLM (4.8 GB) », « … — modèle distant (…) ») —
    #: 2026-10-29, Fabien : « à l'installation des modèles on a pas forcément les descriptions ».
    #: La synchronisation ne remplace alors PAS une vraie description (`model_sync._sync_model`,
    #: la règle des capacités : on n'efface pas un fait sur une absence de savoir), et la ligne
    #: qui garde ce texte le porte marqué (`DESCRIPTION_PLACEHOLDER_KEY`) — c'est ce que
    #: `model_descriptions` vient combler.
    description_placeholder: bool = False
    #: D'où vient le modèle, sur SA plateforme (`huggingface:org/nom`, `github:…`) — le fait que la
    #: déclaration porte et que la synchro écrit sur `AIModel.platform_ref`. Remplace `hf_id`
    #: (2026-10-27) : le dépôt du Hub se DÉRIVE (`hf_repo`).
    platform_ref: Optional[str] = None
    vram_gb: float = 0
    #: D'OÙ vient `vram_gb` (décision A de Fabien, 16/09 — « provenance marquée chez les
    #: rédacteurs ») : `declared` (l'app ou son manifeste), `heuristic` (2 × la taille d'un poids
    #: YOLO, taille/500 d'un ONNX, taille GGUF pour Ollama), `estimated` (poids d'un snapshot
    #: × 1,2). `measured` et `components` ne viennent pas de la découverte : ils vivent dans
    #: `extra_info['vram_measured']` / `['weights']` (clés collantes) et la CASCADE du lecteur
    #: (mesuré → source → estimé) les préfère. Écrit en base par `model_sync._sync_model`.
    #: Défaut `declared` : 15 rédacteurs sur 19 déclarent ; seuls les 4 autres le disent.
    vram_provenance: str = 'declared'
    ram_gb: float = 0
    #: Indice de qualité a priori (cf. `model_quality.py`). None = inconnu, PAS zéro : le tri
    #: doit pouvoir distinguer « pas mesuré » de « mauvais ».
    quality_index: Optional[float] = None
    is_loaded: bool = False
    is_downloaded: bool = False
    backend_ref: Optional[str] = None
    extra_info: Dict = field(default_factory=dict)
    # Format policy fields
    format: str = ""  # Current format: 'pt', 'safetensors', 'onnx', 'bin', etc.
    can_convert_to: List[str] = field(default_factory=list)  # Available conversions
    capabilities: Dict = field(default_factory=dict)  # cloning/languages/classes/task… (cf. AIModel.capabilities)
    #: Anatomie déclarée du modèle — `{components, runtime}` (cf. `AIModel.composition`).
    #: La découverte ne la produisait pas : `composition` n'arrivait au catalogue QUE par le
    #: manifeste, si bien que les 4 moteurs TTS déclarés par une app (bark, kokoro, coqui-xtts,
    #: higgs-audio) sortaient avec `composition={}` — donc SANS `runtime.engine` — alors que les
    #: 3 modèles orphelins installés par la prospection en portaient un (mesuré 2026-09-01).
    #: Le dispatch cible (`composition.runtime.engine`) était ainsi à deux vitesses.
    #: ⚠ Ce champ ne REDÉCLARE rien : `_discover_synthesizer_models` le remplit depuis
    #: `SYNTHESIZER_MODELS[*]['engine']`, la déclaration d'app qui existe depuis toujours.
    composition: Dict = field(default_factory=dict)
    #: OÙ le modèle s'exécute (`AIModel.EXECUTION_*`) et ce qu'il COÛTE (`AIModel.cost_tier`) :
    #: un modèle distant (Albert, Anthropic) est découvert comme les autres depuis le 2026-09-18
    #: (`_discover_cloud_models`), il doit donc pouvoir le dire. Défaut : local, sans coût.
    execution: str = 'local'
    cost_tier: str = ''

    @property
    def hf_repo(self) -> str:
        """Le dépôt du Hub que `platform_ref` désigne, '' sinon (`external_sources.hf_repo`)."""
        return hf_repo(self.platform_ref)


def _estimated_vram(size_bytes: int, incomplete: bool) -> float:
    """VRAM ESTIMÉE d'un modèle installé depuis ses poids sur disque (quick win acté Fabien,
    02/09). Sans elle, `vram_gb=0` valait « inconnu » et le score du curseur de qualité traitait
    ces modèles au PIRE coût (garde du même jour) : Audio8/Kokoro-ONNX/chatterbox, installés et
    corrects, ne gagnaient jamais « rapide ». Les poids fp16/onnx sont un PLANCHER de VRAM ;
    +20 % d'activations = l'ordre de grandeur honnête. C'est une ESTIMATION dérivée d'un fait
    MESURÉ (la taille des poids), marquée `vram_estimated` — une vraie mesure (banc) la
    remplacera. Plancher 0,1 : arrondir un petit modèle à 0.0 recréerait exactement
    l'« inconnu » pénalisé. Commune aux balayages des snapshots HF et des versions GitHub."""
    return max(0.1, round(size_bytes / 1e9 * 1.2, 1)) if (size_bytes and not incomplete) else 0


def _dominant_format(files) -> str:
    """Format dominant d'un jeu de fichiers installés (`Path`), ou ''. 'onnx' AVANT 'pt'/'bin'
    (2026-08-31, doctrine inférence-first) : un dépôt d'export ONNX embarque souvent des
    à-côtés .bin (les 40 voix de Kokoro-ONNX) qui faisaient étiqueter la card « bin » — le
    format dominant d'un export ONNX est l'ONNX. Commun aux deux balayages génériques."""
    extensions = {f.suffix.lstrip('.').lower() for f in files if f.suffix}
    return next((f for f in ('gguf', 'safetensors', 'onnx', 'pt', 'pth', 'bin')
                 if f in extensions), '')


def _designated(folder: Path, places: set) -> bool:
    """Un dossier de poids installé (snapshot, version GitHub) est-il DÉSIGNÉ par une entrée
    découverte — l'un de ses emplacements est ce dossier ou se trouve dedans ? Le dossier qui le
    CONTIENT (sa famille, souvent un `install_dir`) ne le désigne pas. Commun aux deux balayages
    génériques."""
    root = folder.resolve()
    return any(place == root or root in place.parents for place in places)


def designated_locations(infos) -> set:
    """Les emplacements (résolus) que des entrées découvertes déclarent pour leurs poids :
    `extra_info['path']`, l'emplacement que lit aussi `model_installer.weights_dir_of`
    (désinstallation, poids par composant). Pas `install_dir` : il dit où INSTALLER, et désigne
    le plus souvent la famille entière. Lu par la découverte (balayages génériques) et par la
    synchro (`ModelSyncService._drop_rows_superseded_by_location`)."""
    places = set()
    for info in infos:
        value = (getattr(info, 'extra_info', None) or {}).get('path')
        if value:
            try:
                places.add(Path(value).resolve())
            except (TypeError, OSError):
                pass
    return places


class ModelRegistry:
    """Central registry for all WAMA models."""

    _instance = None

    #: Échecs rencontrés pendant la découverte — une découverte INCOMPLÈTE doit se savoir.
    #:
    #: ⚠ Ce champ existe à cause d'une perte de données RÉELLE (2026-08-22, 18:38). La déclaration
    #: de SAM3 est enveloppée dans un `except Exception: pass` ; elle a levé dans le processus qui
    #: faisait le sync, SAM3 est donc sorti de la découverte SANS UN MOT, puis `delete_missing` l'a
    #: rangé parmi les « modèles absents du disque » et a EFFACÉ sa ligne du catalogue. Le modèle
    #: était pourtant installé, en cache et `ready`. Seule trace : `-1` dans un journal de sync, et
    #: une référence de manifeste devenue pendante 4 heures plus tard.
    #:
    #: Défaut de conception derrière l'incident : l'absence à la découverte était traitée comme une
    #: PREUVE de disparition, alors qu'elle peut n'être qu'un échec de lecture. Désormais on
    #: distingue les deux — voir `ModelSyncService.full_sync`.
    #: Déclaré au niveau CLASSE parce que `__init__` sort tôt sur le singleton déjà initialisé :
    #: un attribut posé après ce garde n'existerait jamais sur l'instance vivante.
    discovery_errors: List[str] = []
    #: Noms que le DÉMON Ollama a listés à cette passe (`ollama list` sorti en 0), ou None s'il
    #: n'a pas répondu (absent, délai, erreur) — repli par dossier compris, qui n'est pas une
    #: autorité. Seule une réponse du démon prouve qu'un modèle a été retiré (`ollama rm` hors
    #: de WAMA) : `ModelSyncService._mark_ollama_removed_outside` ne lit que ce relevé.
    ollama_listed: Optional[set] = None

    def __new__(cls):
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self):
        if self._initialized:
            return
        self._models: Dict[str, ModelInfo] = {}
        self._initialized = True

    def discover_all_models(self) -> Dict[str, ModelInfo]:
        """Discover models from all sources."""
        self._models.clear()
        # Liste NEUVE (jamais une mutation du défaut de classe) : une passe ne doit pas hériter
        # des échecs de la précédente, sinon la première panne gèlerait les suppressions à jamais.
        self.discovery_errors = []
        self.ollama_listed = None

        logger.info("[ModelRegistry] Starting model discovery...")

        # Ollama D'ABORD : c'est un listing EXTERNE, sans dépendance sur les autres.
        self._discover_ollama_models()

        self._discover_imager_models()
        self._discover_describer_models()
        self._discover_anonymizer_models()
        self._discover_transcriber_models()
        self._discover_synthesizer_models()
        self._discover_enhancer_models()
        self._discover_avatarizer_models()
        self._discover_composer_models()
        self._discover_reader_models()
        self._discover_depth_models()
        self._discover_road_models()
        self._discover_quality_metric_models()
        self._discover_precision_weights_models()
        self._discover_midi_extraction_models()
        self._discover_source_separation_models()
        self._discover_score_reading_models()
        self._discover_image_to_3d_models()
        self._discover_character_creation_models()
        self._discover_rigging_models()
        self._discover_place_reconstruction_models()
        self._discover_face_analyzer_models()
        self._discover_hand_gesture_models()
        self._discover_turn_end_models()
        self._discover_language_identification_models()
        self._discover_page_orientation_models()
        self._discover_phonon_models()
        self._discover_pii_models()

        # EN DERNIER, après toutes les découvertes d'app : le balayage générique ne
        # couvre que ce qu'AUCUNE app ne déclare (dédup par `platform_ref`) — l'entrée déclarée
        # reste toujours l'autorité.
        self._discover_installed_hf_snapshots()

        # APRÈS le balayage des snapshots : celui-ci dédoublonne par `platform_ref`, et un modèle
        # distant porte celui du dépôt que le fournisseur sert — passé avant, il aurait fait
        # taire le snapshot local du même modèle.
        self._discover_cloud_models()

        self._overlay_declared_engines()
        self._overlay_residency()

        # Log summary
        formats_found = {}
        for model in self._models.values():
            fmt = model.format or 'EMPTY'
            formats_found[fmt] = formats_found.get(fmt, 0) + 1

        logger.info(
            f"[ModelRegistry] Discovery complete. Total: {len(self._models)} models. "
            f"Formats: {formats_found}"
        )

        return self._models

    def discover_cloud_models(self) -> Dict[str, ModelInfo]:
        """La SEULE découverte des modèles distants (clés d'API des utilisateurs) — ni disque, ni
        Ollama, ni apps. Pour la synchronisation qui suit l'enregistrement d'une clé : la
        découverte complète prenait près de cinq minutes (mesuré le 2026-10-02), pour un
        changement qui ne touche QUE des modèles distants."""
        self._models.clear()
        self.discovery_errors = []
        self.ollama_listed = None
        self._discover_cloud_models()
        return self._models

    @staticmethod
    def refresh_ollama_residency(rows=None) -> int:
        """
        DÉCLARE au gouverneur les modèles résidents dans l'OLLAMA HÔTE (`/api/ps`, ou `rows` déjà
        lues), et retire ceux qui n'y sont plus. Retourne le nombre de résidents déclarés.

        TROU COMBLÉ LE 2026-08-19 (question Fabien : « le LLM est resté chargé mais je vois
        *No idle models detected* »). Le gouverneur ne connaissait la résidence que par les
        enveloppes de `BaseModelBackend` (in-process) et `vram_reservation` (sous-process) :
        Ollama, service SÉPARÉ, n'y a jamais eu de ligne. `AIModel.is_loaded` disait vrai
        (il vient d'ici, `/api/ps`) mais `resident_models()`/`idle_models()` — donc la vue
        « modèles inactifs » et le nettoyeur — étaient AVEUGLES à plusieurs Go occupés.

        Owner `ollama-host#ollama:<nom>` (`resource_governor.ollama_host_owner`) : le préfixe
        identifie le détenteur (le service), le suffixe porte la clé catalogue (cf.
        `model_key_of`) pour que le modèle apparaisse nommément dans `resident_models()`.
        Réservation RAFRAÎCHIE à chaque passage, retirée dès qu'Ollama a déchargé.
        ⚠ Rafraîchie par la tâche `model_manager.refresh_ollama_residency` (toutes les 10 min)
        depuis le 2026-09-14 : la synchro du catalogue seule tournait toutes les 2 h, au-delà
        du TTL d'1 h — une ligne expirait alors que le modèle restait chargé.

        UNE ligne par résidence (2026-10-20) : le client des vecteurs annonce sous ce même
        détenteur, au lieu d'une seconde ligne `vectors-<espace>#…` qui comptait deux fois le même
        modèle — dans la VRAM libre, les résidents et les inactifs.
        Ce qu'elle pèse : au moins le besoin du CATALOGUE (`auto_model.vram_needed_gb`, la mesure
        quand elle existe). `/api/ps` sous-compte — embeddinggemma-2 annonce 0,45 Go pour 1,5 à
        2,2 pris par la carte, ses projecteurs n'y sont pas. La ligne est marquée PRISE : `/api/ps`
        dit que le modèle est là, donc la carte le voit déjà (`card_free_gb`) ; la sonde d'un
        process, elle, ne voit pas l'hôte (`unseen_reserved_gb('process')` la retranche).
        Une ligne ABSENTE de `/api/ps` posée il y a moins de `ANNOUNCE_GRACE_S` est l'annonce d'un
        chargement en cours (le client l'écrit AVANT d'appeler) : elle reste ; son auteur la libère.

        Deux écarts corrigés le 2026-12-22 (Fabien : « tu es sûr pour les modèles qu'Ollama
        charge ? ») — `resident_row` :
          • un modèle chargé EN PARTIE (Ollama a versé des couches en RAM, `size_vram` < `size`) ne
            tient sur la carte que `size_vram` : la ligne pèse cela, pas le besoin du catalogue — le
            squelette en retranche la part résidente et ne décharge pas pour une place déjà prise.
            Mesuré ce jour-là dans les journaux d'Ollama : 0 chargement partiel sur 429 depuis le
            17/12, le cas reste possible pour un modèle plus gros que la carte libre ;
          • la ligne EXPIRE avec la résidence qu'Ollama annonce (`expires_at`) : un modèle qu'il
            rend au bout de son `keep_alive` ne paraît plus chargé jusqu'au relevé suivant (10 min,
            plus la grâce des annonces).
        """
        from wama.common.services.resource_governor import (OLLAMA_HOST_OWNER_PREFIX,
                                                            OUTSIDE_TORCH,
                                                            line_age_s, ollama_host_owner,
                                                            release_reservation,
                                                            reservations, reserve_vram)
        prefixe = OLLAMA_HOST_OWNER_PREFIX
        vivants = set()
        if rows is None:
            rows = ModelRegistry.ollama_ps(strict=True)
        if rows is None:
            # Relevé ILLISIBLE (Ollama injoignable, occupé au-delà du délai) : rien n'est retiré —
            # le lire comme « tout est déchargé » libérait toutes les lignes, au moment même où un
            # chargement long rend `/api/ps` lent (relecteur neuf, 2026-12-22). Les lignes vivent
            # jusqu'au relevé suivant, ou à leur expiration.
            return 0
        for row in rows:
            nom = row.get('name') or ''
            if not nom:
                continue
            owner = ollama_host_owner(nom)
            vivants.add(owner)
            gb, expires_in_s = ModelRegistry.resident_row(row)
            reserve_vram(owner, gb, allocated=OUTSIDE_TORCH, expires_in_s=expires_in_s)
        # Ollama a déchargé (keep_alive écoulé) → la ligne doit disparaître TOUT DE SUITE :
        # laisser expirer au TTL ferait croire le GPU occupé pendant une heure.
        for owner in reservations():
            if owner.startswith(prefixe) and owner not in vivants:
                age = line_age_s(owner)
                if age is not None and age < ModelRegistry.ANNOUNCE_GRACE_S:
                    continue
                release_reservation(owner)
        return len(vivants)

    @staticmethod
    def resident_row(row: dict) -> tuple:
        """`(Go, secondes avant expiration | None)` d'une ligne de `/api/ps` : ce que le modèle
        tient SUR LA CARTE — au moins le besoin du catalogue quand il y est entier (`/api/ps`
        sous-compte ses projecteurs), sa seule part GPU (`size_vram`) quand Ollama en a versé en
        RAM — et le temps que sa résidence durera (`expires_at`)."""
        from datetime import datetime, timezone

        from wama.common.utils.auto_model import vram_needed_gb
        size = int(row.get('size') or 0)
        on_card = row.get('size_vram')
        on_card = size if on_card is None else int(on_card)
        if on_card < size:
            gb = on_card / 1024 ** 3
        else:
            gb = max(size / 1024 ** 3, vram_needed_gb(f"ollama:{row.get('name')}") or 0.0)
        expires_in_s = None
        try:
            expires = datetime.fromisoformat(str(row.get('expires_at') or '').replace('Z', '+00:00'))
            if expires.tzinfo is None:
                expires = expires.replace(tzinfo=timezone.utc)
            expires_in_s = max(0.0, (expires - datetime.now(timezone.utc)).total_seconds())
        except ValueError:
            pass
        return round(gb, 3), expires_in_s

    @staticmethod
    def announce_ollama_load(name: str) -> bool:
        """AVANT un appel à l'Ollama hôte qui peut charger `name` : sa ligne en ANNONCE (le besoin
        du catalogue, non pris), s'il n'en a pas encore — comme le contrat d'un backend annonce
        avant de charger (`_wrap_load`). Rend True si elle a été posée : l'appel la RÉCONCILIE
        ensuite (`publish_ollama_load(announced=True)`).

        2026-12-22 (Fabien : « pourquoi ce fonctionnement divergeant ? ») : la ligne n'arrivait
        qu'APRÈS l'appel. Ollama charge dans un autre processus, dans la même requête HTTP que la
        génération — un premier appel long (un rôle de développement, plusieurs minutes) laissait
        le modèle invisible du gouverneur pendant tout ce temps : le tirage, la libération et le
        « déjà chargé » du squelette ne le voyaient pas. Sans besoin connu au catalogue, rien."""
        from django.conf import settings
        if not getattr(settings, 'WAMA_TASKS_DISPATCHED', True):
            return False
        try:
            from wama.common.services.resource_governor import (ollama_host_owner, reservations,
                                                                reserve_vram)
            from wama.common.utils.auto_model import vram_needed_gb
            from wama.common.utils.ollama_host import full_tag
            owner = ollama_host_owner(full_tag(name))
            if owner in reservations():
                return False
            need = vram_needed_gb(f'ollama:{full_tag(name)}')
            return bool(need) and reserve_vram(owner, float(need))
        except Exception:
            logger.debug("[ModelRegistry] chargement de %s non annoncé", name, exc_info=True)
            return False

    @staticmethod
    def publish_ollama_load(name: str, *, keep_alive=None, announced: bool = False) -> bool:
        """Après un appel à l'Ollama hôte : la ligne de résidence de `name` RÉCONCILIÉE avec
        `/api/ps` (`refresh_ollama_residency`) — son poids sur la carte, son expiration, qu'Ollama
        prolonge à chaque appel. Rend True si le relevé a eu lieu. `announced` : l'appel avait posé
        l'annonce (`announce_ollama_load`) — un modèle absent après lui (`keep_alive` à 0, refus
        d'Ollama) la voit partir, sans attendre la grâce des annonces.

        Jusqu'au 2026-11-02 un chargement de conversation, de vision ou de l'assistant n'écrivait
        que sa MESURE (`measure_ollama_load`) : la ligne n'arrivait qu'au relevé périodique (10 min).
        Jusqu'au 2026-12-22 une ligne déjà posée n'était pas relue : son expiration ne suivait pas
        celle qu'Ollama prolonge. Hors du côté autorisé, rien. Un relevé ILLISIBLE ne retire rien,
        l'annonce comprise : rien ne dit alors que le modèle n'est pas chargé (False). Le relevé coûte
        4 à 6 ms (mesuré le 2026-12-22, dix lectures), au regard d'un appel de plusieurs secondes."""
        from django.conf import settings
        if str(keep_alive).strip() in ('0', '0s', '0m') and not announced:
            return False
        if not getattr(settings, 'WAMA_TASKS_DISPATCHED', True):
            return False
        try:
            from wama.common.services.resource_governor import (ollama_host_owner,
                                                                release_reservation)
            from wama.common.utils.ollama_host import full_tag
            rows = ModelRegistry.ollama_ps(strict=True)
            if rows is None:
                return False
            ModelRegistry.refresh_ollama_residency(rows)
            if announced and full_tag(name) not in {r.get('name') for r in rows}:
                release_reservation(ollama_host_owner(full_tag(name)))
            return True
        except Exception:
            logger.debug("[ModelRegistry] résidence de %s non déclarée", name, exc_info=True)
            return False

    #: Âge sous lequel une ligne de résidence absente de `/api/ps` est une ANNONCE (le chargement
    #: n'a pas encore abouti) et non un modèle déchargé. Un modèle d'espace se charge en quelques
    #: secondes ; la marge couvre un disque lent.
    ANNOUNCE_GRACE_S = 120

    def _overlay_declared_engines(self):
        """Reporte le MOTEUR déclaré par chaque app sur les modèles qu'elle possède.

        UNE passe, au lieu d'une ligne dans chacune des ~11 découvertes — et surtout : elle
        LIT la déclaration au lieu de la recopier. C'est le défaut mesuré le 05/09 sur
        CodeFormer, déclaré depuis toujours dans `AVATARIZER_MODELS` et jamais découvert
        parce que sa découverte codait ses valeurs en dur. *Une déclaration que personne ne
        lit ne vaut rien.*

        Convention exploitée (vérifiée sur les 8 apps porteuses de modèles) :
        `<app>/utils/model_config.py` expose `<APP>_MODELS`, dont les clés sont les
        `model_id` qui composent `model_key` (`<source>:<model_id>`). Une app qui ne suit pas
        la convention est simplement ignorée — on ne devine rien. Lue par le passe-plat commun
        (`common/utils/model_declarations.declaration`), qui trouve l'app dans tous les mondes :
        cette passe la relisait elle-même jusqu'au 2026-11-08, `wama.` écrit en dur.

        ⚠ N'ÉCRASE JAMAIS une composition existante : une app qui déclare son anatomie
        complète (composants + moteur, cf. transcriber/diarisation) reste l'autorité. Cette
        passe ne fait que COMBLER.
        """
        from wama.common.utils.model_declarations import declaration
        for cle, info in list(self._models.items()):
            if (getattr(info, 'composition', None) or {}).get('runtime', {}).get('engine'):
                continue                                   # déjà déclaré : on ne touche pas
            source, _, model_id = cle.partition(':')
            if not model_id:
                continue
            moteur = (declaration(source, model_id) or {}).get('engine')
            if not moteur:
                continue
            composition = dict(getattr(info, 'composition', None) or {})
            composition['runtime'] = {**(composition.get('runtime') or {}), 'engine': moteur}
            info.composition = composition

        self._overlay_engines_named_by_backends()
        self._overlay_engines_derived_from_disk()
        self._overlay_components_derived_from_disk()

    def _overlay_engines_named_by_backends(self):
        """Le moteur d'une ligne que son BACKEND nomme par sa clé de catalogue (2026-10-31).

        L'autre moitié du lien « le modèle porte son moteur, le backend s'en dérive » : un backend
        qui écrit `{'model_key': '<clé>'}` dans son `SUPPORTED_MODELS` DÉCLARE servir cette ligne
        (`backend_inventory.BackendEntry.served_keys`, lu par AST, sans import). Mesuré le jour de
        l'inventaire des modèles installés sans backend : `huggingface:pyannote/speaker-diarization-
        community-1`, arrivée par la prospection sans moteur, était CONDAMNÉE par `backend_missing`
        alors que `PyannoteDiarizerBackend` la nomme depuis le 2026-09-30. Ne comble que le vide,
        comme la passe des apps : une ligne qui déclare son moteur reste l'autorité."""
        try:
            from wama.common.services.backend_inventory import resolvable_entries
            entries = resolvable_entries()
        except Exception as e:
            logger.debug(f"[engines] inventaire des backends illisible : {e}")
            return
        for entry in entries:
            if not entry.engine:
                continue
            for key in entry.served_keys:
                info = self._models.get(key)
                if info is None or ((getattr(info, 'composition', None) or {})
                                    .get('runtime') or {}).get('engine'):
                    continue
                composition = dict(getattr(info, 'composition', None) or {})
                composition['runtime'] = {**(composition.get('runtime') or {}),
                                          'engine': entry.engine}
                info.composition = composition

    def _overlay_components_derived_from_disk(self):
        """Complète les COMPOSANTS d'un modèle composé — depuis son snapshot, sans réseau.

        POURQUOI (2026-09-20, demande de Fabien : « il faut que ce soit fonctionnel sans passer
        par Claude, a minima avec un petit LLM local »). L'anatomie était écrite À LA MAIN — 28
        déclarations posées le 19/09 dans les `model_config` des apps. Pour un pipeline diffusers
        elle est entièrement DÉRIVABLE, et la passe voisine ouvrait déjà le fichier qui la porte
        (`model_index.json`) pour n'y prendre que `_class_name`.
        *Une déclaration manuelle qu'une mesure peut produire est une dette, pas une information.*

        Passe SÉPARÉE de la dérivation du moteur, et non un ajout dans sa boucle : celle-ci saute
        toute ligne dont le moteur est déjà connu (`deja_declares`, `runtime.engine`), ce qui est
        juste POUR LE MOTEUR et faux pour les composants — une ligne peut avoir son moteur et pas
        son anatomie. Deux questions, deux gardes.

        ⚠ NE COMBLE QUE LE VIDE : une composition qui porte déjà des `components` est l'AUTORITÉ.
        Elle seule peut trancher ce que les fichiers ne disent pas — deux jeux de shards
        concurrents sous le même nom (cas `genmo/mochi-1-preview`, dont l'`index.json` désigne le
        jeu `-of-00004`), ou le choix d'une variante de précision.
        """
        from wama.common.utils.model_anatomy import components_from_snapshot
        from wama.common.utils.model_locations import installed_snapshots

        # ⚠ `extra_info['path']` n'existe QUE sur les lignes nées du balayage générique
        # (`_snapshot_to_model`) : une ligne déclarée par une app n'en porte pas. Mesuré le
        # 2026-09-20 — sans l'index `dépôt → snapshot`, la dérivation ne couvrait que 1 modèle
        # sur les 81 installés. C'est le même mur que `model_sync.persist_weights`, et la même
        # brique qui le franchit : on ne réécrit pas une seconde résolution.
        try:
            index = installed_snapshots()
        except Exception as e:
            logger.debug('[anatomie] index des snapshots indisponible : %s', e)
            index = {}
        # Le vide RÉEL, pas celui de la découverte (2026-11-03) — la garde `deja_declares` de la
        # passe du moteur, ci-dessous : une anatomie que le CATALOGUE tient de son manifeste (un
        # composant `repo`, un jeu de shards choisi) n'est pas remplacée par ce que le disque dit.
        try:
            from wama.model_manager.models import AIModel
            catalogued = {m.model_key for m in AIModel.objects.only('model_key', 'composition')
                          if (m.composition or {}).get('components')}
        except Exception as e:
            logger.debug('[anatomie] catalogue illisible, dérivation sur la seule découverte : %s', e)
            catalogued = set()

        for key, info in list(self._models.items()):
            compo = getattr(info, 'composition', None) or {}
            if compo.get('components') or key in catalogued:
                continue                                  # déjà déclaré : on ne touche pas
            path = (getattr(info, 'extra_info', None) or {}).get('path') or ''
            if not path:
                root = index.get(info.hf_repo.lower())
                path = str(root) if root else ''
            if not path:
                continue
            parts = components_from_snapshot(path)
            if not parts:
                continue                                  # monobloc, ou rien de pesable : on se tait
            info.composition = {**compo, 'components': parts}
            logger.info("[anatomie] %s : %d composant(s) dérivé(s) du snapshot (%s)", key,
                        len(parts), ', '.join(c['role'] for c in parts))

    def _overlay_engines_derived_from_disk(self):
        """Complète le moteur des modèles qu'AUCUNE app ne déclare — depuis leur SNAPSHOT.

        POURQUOI (2026-09-07, question de Fabien : « les modèles étant censés connaître leur
        backend, pourquoi ce n'est pas fait automatiquement ? »). Le lien est automatique côté
        CONSOMMATION (`backend_for_model`) mais rien ne le posait côté PRODUCTION : un modèle
        déclaré par une app reçoit son moteur de son `model_config` (passe ci-dessus) ; un
        modèle arrivé par PROSPECTION n'en recevait aucun. Mesuré ce jour-là : 8 modèles sans
        moteur, donc irrésolubles — dont les deux `table-transformer` qui ont pourtant un
        backend écrit.

        La matière est sur le disque, et c'est la méthode employée partout ailleurs (CONSTATER,
        ne pas deviner) : la convention HuggingFace veut qu'un dépôt porte
          • `model_index.json` → c'est un pipeline **diffusers** (son `_class_name` dit lequel) ;
          • `config.json` → c'est un modèle **transformers** (ses `architectures` disent lequel).

        ⚠ NE COMBLE QUE LE VIDE — la déclaration d'app reste l'autorité, comme la passe ci-dessus.
        ⚠ Dériver le moteur ne suffit PAS à résoudre un backend quand le moteur est PARTAGÉ
        (`transformers` est piloté par 5 backends) : il faut alors que l'un d'eux nomme le modèle
        dans son `SUPPORTED_MODELS`. Les deux déclarations sont les deux moitiés d'UN lien, pas
        deux chemins — la résolution rend `None` plutôt que de deviner (`resolve_backend`).
        ⚠ La classe de pipeline lue est CONSIGNÉE (`extra_info['pipeline_class']`) sans être
        interprétée : `WanDMDPipeline` (FastWan) n'existe pas dans diffusers 0.37. On dit ce
        qu'on lit, pas ce qu'on espère — FastWan n'est devenu servable (2026-09-15) que par une
        DÉCLARATION (imager + `SUPPORTED_MODELS` du backend Wan), jamais par cette dérivation.

        ⚠⚠ **UNE DÉRIVATION N'ÉCRASE JAMAIS UNE DÉCLARATION** — et le risque a été MESURÉ avant
        d'être écrit (mise en garde de Fabien : « attention à ne pas créer deux chemins parallèles
        et conflictuels »). La signature du disque est GROSSIÈRE : elle dit `transformers` là où
        le catalogue sait `transformers-remote-code` (Audio8), `qwen3-tts` ou `kokoro-onnx` — et
        `model_sync` écrit toute composition non vide (`if _compo: defaults['composition'] = …`).
        Sans cette garde, chaque synchro dégradait le moteur de ces trois modèles, donc leur
        résolution de backend. On saute donc ce que le CATALOGUE sait déjà : c'est le même
        principe que la passe ci-dessus (« ne comble que le vide ») étendu au vide RÉEL, pas au
        vide de cette passe.

        ⚠ SAUF UN FAIT QUE LA MESURE CONTREDIT (2026-11-06, `refuted_engine`) : un moteur du
        catalogue que le snapshot réfute et qu'aucun backend de ce moteur ne sert est RETIRÉ — la
        découverte émet `engine: None`, que `model_sync.merged_composition` lit comme un retrait.
        C'était une dérivation d'AVANT la preuve du code distant (ACE-Step, `dc48305c4`) que cette
        garde protégeait comme une déclaration.
        """
        try:                                   # le catalogue peut être absent (script, install)
            from wama.model_manager.models import AIModel
            deja_declares = {
                m.model_key: m.composition['runtime']['engine']
                for m in AIModel.objects.only('model_key', 'composition')
                if ((m.composition or {}).get('runtime') or {}).get('engine')
            }
        except Exception as e:
            logger.debug(f"[engines] catalogue illisible, dérivation sur la seule découverte : {e}")
            deja_declares = {}

        for cle, info in list(self._models.items()):
            runtime = (getattr(info, 'composition', None) or {}).get('runtime', {})
            # `loaded_by` (2026-10-31) : son exécutant est DÉCLARÉ — un moteur deviné du disque
            # (`onnxruntime` pour un `.onnx`) dirait une route qui n'est pas la sienne.
            if runtime.get('engine') or runtime.get('loaded_by'):
                continue
            chemin = (getattr(info, 'extra_info', None) or {}).get('path') or ''
            if cle in deja_declares:           # le catalogue sait mieux : on ne dégrade pas…
                reason = refuted_engine(chemin, cle, deja_declares[cle],
                                        (getattr(info, 'capabilities', None) or {}).get('task') or '')
                if reason:                     # … sauf ce que la mesure contredit
                    # Retiré, et remplacé par ce que le disque PROUVE quand il prouve quelque
                    # chose (2026-11-17 : le `.nemo` de fluid-speech-pro) — sinon le vide.
                    proven = (snapshot_engine_verdict(chemin) or (None,))[0]
                    composition = dict(getattr(info, 'composition', None) or {})
                    composition['runtime'] = {**(composition.get('runtime') or {}), 'engine': proven}
                    info.composition = composition
                    logger.info(f"[engines] {cle} : moteur « {deja_declares[cle]} » RETIRÉ — {reason}"
                                + (f" ; « {proven} » prouvé par le disque" if proven else ''))
                continue
            verdict = snapshot_engine_verdict(chemin)
            moteur, classe = (verdict or (None, '', None))[:2]
            if not moteur:
                continue
            composition = dict(getattr(info, 'composition', None) or {})
            composition['runtime'] = {**(composition.get('runtime') or {}), 'engine': moteur}
            info.composition = composition
            if classe:
                info.extra_info = {**(getattr(info, 'extra_info', None) or {}),
                                   'pipeline_class': classe}
            logger.info(f"[engines] {cle} : moteur « {moteur} » dérivé du snapshot ({classe})")

    def _overlay_residency(self):
        """Rabat la résidence RÉELLE (registre VRAM partagé) sur `is_loaded`.

        EN UN SEUL ENDROIT, après toutes les découvertes, et non dans chacune des
        douze `_discover_*` : sur ces douze, neuf ne calculaient pas `is_loaded` du
        tout (valeur par défaut False) et deux le déduisaient d'un singleton du
        process COURANT — or la découverte tourne dans le worker gunicorn tandis que
        les modèles sont chargés par les workers Celery et le service TTS. Le
        compteur « Loaded » du model_manager ne pouvait donc qu'afficher 0.

        On n'écrase jamais un `is_loaded` déjà vrai : Ollama le tient d'une source
        inter-process légitime (`/api/ps`) et n'apparaît pas au registre VRAM.
        """
        try:
            # Déclarer d'abord la résidence Ollama (service séparé) : sans ce passage, le
            # registre partagé ignore plusieurs Go réellement occupés (2026-08-19).
            self.refresh_ollama_residency()
            from wama.common.services.resource_governor import resident_models
            residents = resident_models()
        except Exception as e:
            logger.debug(f"[ModelRegistry] résidence indisponible : {e}")
            return
        if not residents:
            return
        touches = 0
        for model in self._models.values():
            cle = f"{model.source.value}:{model.id}"
            if cle in residents and not model.is_loaded:
                model.is_loaded = True
                touches += 1
        if touches:
            logger.info(f"[ModelRegistry] résidence réelle : {touches} modèle(s) chargé(s)")

    def get_models_by_type(self, model_type: ModelType) -> List[ModelInfo]:
        """Get all models of a specific type."""
        return [m for m in self._models.values() if m.model_type == model_type]

    def get_loaded_models(self) -> List[ModelInfo]:
        """Get all currently loaded models."""
        return [m for m in self._models.values() if m.is_loaded]

    def _discover_imager_models(self):
        """Discover Imager app models (HunyuanImage, SD, CogVideoX, LTX, Mochi, QwenImage)."""
        try:
            from wama.imager.utils.model_config import (
                IMAGER_MODELS, HUNYUAN_MODELS,
                COGVIDEOX_MODELS, LTX_MODELS, MOCHI_MODELS,
                QWEN_IMAGE_MODELS, LOGO_MODELS,
                HUNYUAN_DIR, STABLE_DIFFUSION_DIR,
                COGVIDEOX_DIR, LTX_DIR, MOCHI_DIR,
                QWEN_IMAGE_DIR, FLUX_DIR, LOGO_DIR,
                get_model_info,
            )
            from django.conf import settings

            # HuggingFace cache directory (fallback check only)
            hf_cache = settings.MODEL_PATHS.get('cache', {}).get('huggingface')

            for model_id, config in IMAGER_MODELS.items():
                platform_ref = config.get('platform_ref') or ''
                repo_id = hf_repo(platform_ref)

                # Determine cache directory using centralized get_model_info()
                try:
                    model_info = get_model_info(model_id)
                    cache_dir = Path(model_info['cache_dir'])
                except Exception:
                    cache_dir = Path(STABLE_DIFFUSION_DIR)

                # Check if model is downloaded
                is_downloaded = _check_hf_model_downloaded(cache_dir, repo_id)

                # Also check main HF cache if not found
                if not is_downloaded and hf_cache:
                    is_downloaded = _check_hf_model_downloaded(Path(hf_cache), repo_id)

                name = config.get('description', model_id)

                # Detect format from HuggingFace cache directory
                model_format = ''
                if is_downloaded and repo_id:
                    # Try to detect format from the model's specific cache folder
                    hf_folder_name = f"models--{repo_id.replace('/', '--')}"
                    specific_cache = cache_dir / hf_folder_name
                    if specific_cache.exists():
                        model_format = self._detect_model_format(str(specific_cache))
                        logger.debug(f"[ModelRegistry] {model_id}: Detected format from specific cache: {model_format}")
                    # Fallback to parent directory
                    if not model_format:
                        model_format = self._detect_model_format(str(cache_dir))
                        if model_format:
                            logger.debug(f"[ModelRegistry] {model_id}: Detected format from parent dir: {model_format}")
                    # Default for diffusion models if nothing found
                    if not model_format:
                        model_format = 'safetensors'  # Most HF models use safetensors now
                        logger.debug(f"[ModelRegistry] {model_id}: Using default format: safetensors")
                else:
                    # For non-downloaded models, we assume safetensors as that's the HuggingFace standard
                    model_format = 'safetensors'
                    logger.debug(f"[ModelRegistry] {model_id}: Not downloaded, assuming format: safetensors")

                convert_options = self._get_conversion_options(model_format, ModelType.DIFFUSION)

                # Get VRAM from config
                vram_gb = config.get('vram_gb', 0)
                if not vram_gb:
                    vram_gb = config.get('vram', 0)  # Alternative key name

                logger.info(
                    f"[ModelRegistry] Discovered imager model: {model_id}, "
                    f"format={model_format or 'EMPTY'}, "
                    f"vram_gb={vram_gb}, downloaded={is_downloaded}"
                )

                # Capacités : LUES sur le manifeste (`type` + `mode`), jamais devinées.
                # ⚠️ Une version précédente reniflait le NOM du modèle
                # (`any(k in model_id for k in ('video','cogvideo','ltx','mochi','wan'))`) :
                # tout nouveau modèle vidéo au nom imprévu était classé « image », et surtout
                # la distinction t2v/i2v — pourtant DÉCLARÉE au manifeste — était perdue, si
                # bien qu'aucun filtrage par capacité n'était possible en aval.
                _img_type = (config.get('type') or '').lower()
                _is_video = _img_type == 'video'
                # Clé `tasks` (ex-`mode`, renommée le 2026-09-01) : 't2i' | 't2v' | 'i2v' |
                # 't2v+i2v' | 'edit' | 'i2i'. Le mot « mode » est RÉSERVÉ au switch d'UI
                # (`app_modes.py` — anonymizer yolo/sam3), doctrine `MODES_QUEUE_UX §2bis` :
                # « NE PAS CONFONDRE MODE D'UI ET WORKFLOW DE BACKEND — txt2img/img2vid sont
                # des décisions de moteur prises d'après les entrées, pas des switches. »
                #
                # ⚠ DEUX PRÉCISIONS que le nom ne dit pas, et qu'il faut donc écrire ici :
                #  • la valeur est le RACCOURCI d'app (une chaîne « t2v+i2v »), pas la liste
                #    canonique — celle-ci est `capabilities['tasks']`, produite plus bas. Même
                #    mot, deux formes, de part et d'autre de cette traduction ;
                #  • 'i2i' n'est PAS un métier : c'est une image de référence acceptée pour une
                #    sortie image (SD img2img). Il ne devient jamais une tâche canonique (un
                #    `t2i+i2i` reste texte→image) mais il décide des ENTRÉES plus bas. C'est
                #    pour lui que cette clé ne peut pas être une simple liste de tâches.
                # ('edit' = modèle DÉDIÉ à l'édition, la tâche canonique devient image-to-image.)
                # Quelques entrées historiques écrivent encore les libellés longs.
                _mode = (config.get('tasks') or '').lower()
                for _long, _short in (('text-to-image', 't2i'), ('text-to-video', 't2v'),
                                      ('image-to-video', 'i2v'), ('image-to-image', 'edit')):
                    _mode = _mode.replace(_long, _short)
                # ⚠ La RÈGLE vit dans `model_capabilities.derive_inputs_from_tasks` depuis le
                # 2026-09-11 — extraite au moment où le jeton `style` y a été ajouté. Elle
                # vivait ICI, au milieu d'une boucle de découverte de 400 lignes : la seule
                # façon de la tester était d'en RECOPIER la logique dans le test, et une copie
                # dérive de sa source sans rien dire. `style` est ce qui manquait au vocabulaire
                # pour qu'un modèle puisse déclarer « cette image GUIDE » au lieu de « cette
                # image est éditée » — le pourquoi est dans la docstring de la brique.
                # Traduction en vocabulaire CANONIQUE (`CANONICAL_CAPABILITIES`) : `task` au
                # format HF + entrées consommées en ids d'`INPUT_TYPES`. Le `mode` du manifeste
                # est un raccourci d'app ; il ne doit pas fuiter tel quel dans le catalogue.
                from wama.common.utils.model_capabilities import (
                    derive_inputs_from_tasks, resolution_caps_from_declaration,
                    sampling_caps_from_declaration, video_caps_from_declaration)
                _derive = derive_inputs_from_tasks(_mode, is_video=_is_video)
                _task = _derive['task']
                _inputs_required = _derive['inputs_required']
                _inputs_optional = _derive['inputs_optional']
                self._models[f"imager:{model_id}"] = ModelInfo(
                    id=f"imager:{model_id}",
                    name=name,
                    model_type=ModelType.DIFFUSION,
                    source=ModelSource.WAMA_IMAGER,
                    # Deux champs SÉPARÉS (format transcriber) : court sous le select,
                    # long autonome en overlay ⓘ (cf. model_config 'description_long').
                    description=config.get('description_long') or config.get('description', ''),
                    description_short=config.get('description', ''),
                    platform_ref=platform_ref or None,
                    vram_gb=vram_gb,
                    is_downloaded=is_downloaded,
                    backend_ref='imager',
                    format=model_format,
                    can_convert_to=convert_options,
                    # Anatomie DÉCLARÉE par l'app (`IMAGER_MODELS[*]['composition']`, posée le
                    # 2026-09-19). Sans cette ligne, la déclaration restait lettre morte : la
                    # découverte construisait un `ModelInfo` sans `composition`, l'overlay
                    # `_overlay_engines_from_app_declarations` n'y remettait que `runtime.engine`,
                    # et les COMPOSANTS n'atteignaient jamais le catalogue. C'est d'eux que se
                    # dérivent les deux empreintes de la décision A (somme / plus gros composant,
                    # `model_installer.components_for_spec`).
                    composition=config.get('composition') or {},
                    # QUANTIFICATION et DORSALE déclarées par l'app (2026-09-20/21) — `quantization`
                    # réutilise la clé d'`extra_info` qu'Ollama pose déjà (`model_registry.py:2062`),
                    # pas une seconde.
                    # Aucune des deux ne quittait le `model_config`, et chaque fois le symptôme était
                    # un chiffre plausible et FAUX : sans `quantization`,
                    # `imager:ltx-…-distilled-fp8` héritait du pic pleine précision (24,3 Go) de la
                    # ligne qui partage son dépôt — celui qu'elle existe pour éviter ; sans
                    # `base_model`, la LoRA logo annonçait 0,04 Go alors qu'elle exige les 22,2 Go de
                    # sa dorsale FLUX.1-dev. ⚠ `base_model` est le dépôt du Hub de la dorsale, pas une clé
                    # de catalogue : c'est au lecteur de la résoudre (l'empreinte d'un adaptateur est
                    # une décision en attente, cf. `ROADMAP §Gouvernance` item 5).
                    # `install_dir` (2026-10-18) : le dossier que l'imager lit (`cache_dir=`) rend la
                    # ligne installable PAR LA ROUTE (`spec_for_catalog_row`) — un modèle absent au
                    # moment d'une génération s'installait jusque-là au chargement, à côté du
                    # catalogue. Mesuré : les 13 dossiers sont ceux où `pull_hf_model` installe.
                    extra_info={
                        **({'install_dir': str(cache_dir)} if repo_id else {}),
                        **({'quantization': config['quantization']} if config.get('quantization') else {}),
                        **({'base_model': config['base_model']} if config.get('base_model') else {}),
                        **({'model_type': config['model_type']} if config.get('model_type') else {}),
                    },
                    capabilities={
                        'modalities': ['video'] if _is_video else ['image'],
                        'task': _task,
                        # TOUS les metiers declares, le principal d'abord. Les JETONS
                        # ('t2v+i2v' pour LTX) etaient ECRASES ici en une tache unique : les
                        # autres metiers disparaissaient sans un mot, et `sync_benchmarks` ne
                        # cherchait LTX que dans le leaderboard texte->video alors qu'AA le
                        # classe aussi en image->video (releve le 2026-09-01). `task` reste le
                        # metier principal — rien de ce qui le lit ne change.
                        #
                        # ⚠ Les jetons viennent de la BRIQUE (`_derive['tokens']`). Jusqu'au
                        # 2026-09-12 cette ligne lisait `_tasks`, une locale que l'extraction
                        # de `derive_inputs_from_tasks` (11/09) avait emportee : NameError a
                        # CHAQUE synchro du catalogue — 40 echecs mesures sur la journee, le
                        # catalogue fige. La garde textuelle voisine ne pouvait pas le voir ;
                        # seule une garde qui EXECUTE cette decouverte le peut (tests_catalogues).
                        'tasks': [_task] + sorted(
                            {MODE_VERS_TACHE[t] for t in _derive['tokens'] if t in MODE_VERS_TACHE}
                            - {_task}),
                        # Entrées consommées, en ids d'INPUT_TYPES — c'est ce qui permet
                        # l'appariement entrée↔modèle (`matches_inputs`) SANS drapeau ad hoc :
                        # un modèle image→vidéo EXIGE une image de travail, un modèle
                        # texte→vidéo ne l'exige pas, un modèle qui sait faire les deux la
                        # déclare OPTIONNELLE. La distinction t2v/i2v tombe donc du vocabulaire
                        # canonique, sans inventer de clé.
                        'inputs_required': _inputs_required,
                        'inputs_optional': _inputs_optional,
                        # Catégorie de spécialisation déclarée au manifeste (ex. 'logo') —
                        # sert au groupement du <select> (optgroup), jamais à un onglet.
                        **({'category': config['category']} if config.get('category') else {}),
                        # Limites NATIVES d'un modèle vidéo (fps, max_frames, durée, résolution,
                        # prolongation) — lues par l'écran (`cap_from`) et par la tâche.
                        **(video_caps_from_declaration(config, _derive['tokens'])
                           if _is_video else {}),
                        # Bornes de TAILLE d'un modèle image (2026-09-30) — la même traduction
                        # que la vidéo ; l'écran propose ses tailles depuis elles.
                        **(resolution_caps_from_declaration(config) if not _is_video else {}),
                        # Réglages recommandés par l'éditeur (pas, guidage) — rappelés à l'écran.
                        **sampling_caps_from_declaration(config),
                    },
                )
        except ImportError as e:
            logger.debug(f"Could not import Imager models: {e}")

    def _discover_describer_models(self):
        """Discover Describer app models (BLIP, Whisper)."""
        try:
            from wama.describer.utils.model_config import DESCRIBER_MODELS
            from django.conf import settings

            # Get all possible model directories
            model_paths = settings.MODEL_PATHS

            for model_id, config in DESCRIBER_MODELS.items():
                model_type = ModelType.VLM
                if config.get('type') == 'speech-to-text':
                    model_type = ModelType.SPEECH

                platform_ref = config.get('platform_ref') or ''
                repo_id = hf_repo(platform_ref)

                # Check if model is downloaded
                is_downloaded = False
                model_format = ''
                cache_dirs = []

                # Son dossier de famille, DÉCLARÉ par l'app. La branche « Whisper en .pt » est partie
                # avec `describer:whisper` le 2026-10-01 : le describer transcrit par
                # `transcriber:whisper`, il ne déclare plus de modèle de parole (R28).
                if config.get('local_dir'):
                    cache_dirs.append(Path(config['local_dir']))

                # Add generic directories as fallback
                vlm_root = model_paths.get('vlm', {}).get('root')
                if vlm_root:
                    cache_dirs.append(Path(vlm_root))
                hf_cache = model_paths.get('cache', {}).get('huggingface')
                if hf_cache:
                    cache_dirs.append(Path(hf_cache))

                # Check if model is downloaded in any of the directories
                for cache_dir in cache_dirs:
                    if cache_dir and cache_dir.exists():
                        if _check_hf_model_downloaded(cache_dir, repo_id):
                            is_downloaded = True
                            break

                # Detect format (for HF models it's typically safetensors or bin)
                if is_downloaded and not model_format:
                    # Try specific HF cache folder first
                    if repo_id:
                        hf_folder_name = f"models--{repo_id.replace('/', '--')}"
                        for cache_dir in cache_dirs:
                            specific_cache = cache_dir / hf_folder_name
                            if specific_cache.exists():
                                model_format = self._detect_model_format(str(specific_cache))
                                if model_format:
                                    break
                    # Fallback to scanning cache directories
                    if not model_format and cache_dirs:
                        for cache_dir in cache_dirs:
                            if cache_dir and cache_dir.exists():
                                model_format = self._detect_model_format(str(cache_dir))
                                if model_format:
                                    break

                # Default based on model type if not found (even for non-downloaded models)
                if not model_format:
                    if model_type == ModelType.SPEECH:
                        model_format = 'pt'  # Whisper-style models
                    else:
                        model_format = 'safetensors'  # Default for HF models

                logger.debug(f"[ModelRegistry] Describer {model_id}: format={model_format}")
                convert_options = self._get_conversion_options(model_format, model_type)

                self._models[f"describer:{model_id}"] = ModelInfo(
                    id=f"describer:{model_id}",
                    name=repo_id or model_id,
                    model_type=model_type,
                    source=ModelSource.WAMA_DESCRIBER,
                    # Court/long séparés (format transcriber), cf. model_config 'description_long'.
                    description=config.get('description_long') or config.get('description', ''),
                    description_short=config.get('description', ''),
                    platform_ref=platform_ref or None,
                    vram_gb=config.get('size_gb', 2),
                    # La résidence est rabattue pour TOUTES les apps (`_overlay_residency`) : celle
                    # d'un singleton de CE processus ne disait jamais celle des workers.
                    is_downloaded=is_downloaded,
                    backend_ref='describer',
                    format=model_format,
                    can_convert_to=convert_options,
                    # Capacités CANONIQUES : modalité d'entrée déduite du type de modèle.
                    # `task` + `inputs_required` complètent le tronc commun (2026-07-31) :
                    # sans eux, l'appariement entrée↔modèle (INPUT_MODEL_MATCHING.md) n'avait
                    # rien à comparer pour cette app et ne pouvait griser aucun moteur.
                    # Un décrypteur de texte (LLM) travaille sur le prompt, pas sur un fichier.
                    capabilities={
                        'modalities': (
                            ['image'] if model_type in (ModelType.VLM, ModelType.VISION)
                            else ['audio'] if model_type == ModelType.SPEECH
                            else ['text']),
                        'task': (
                            'captioning' if model_type in (ModelType.VLM, ModelType.VISION)
                            else 'transcription' if model_type == ModelType.SPEECH
                            else 'text-generation'),
                        'inputs_required': (
                            ['prompt'] if model_type not in (
                                ModelType.VLM, ModelType.VISION, ModelType.SPEECH)
                            else ['work_file']),
                        # Réglages que le moteur LIT : BLIP cherche en faisceau, il ne tire
                        # pas — la température du describer se grise sous lui (2026-10-21).
                        **({'params': list(config['params'])} if 'params' in config else {}),
                        **({'reproducible': bool(config['reproducible'])}
                           if 'reproducible' in config else {}),
                    },
                )
        except ImportError as e:
            logger.debug(f"Could not import Describer models: {e}")

    def _discover_anonymizer_models(self):
        """Discover Anonymizer app models (YOLO, SAM3)."""
        try:
            from wama.anonymizer.utils.model_config import (
                platform_ref_for_yolo_weight, list_available_yolo_models,
            )
            from wama.common.utils.model_anatomy import model_composition

            yolo_models = list_available_yolo_models()
            declared_here = _declared_here()
            for model_type, models in yolo_models.items():
                for model in models:
                    if model.get('path') and Path(model['path']).resolve() in declared_here:
                        continue      # déclaré par sa propre ligne (YOLOPv2, 2026-10-16)
                    model_name = model['name']
                    specialty = model.get('specialty', '')
                    desc = f"YOLO {model_type}"
                    if specialty:
                        desc += f" ({specialty})"

                    # Size in MB to GB
                    size_gb = model.get('size', 0) / (1024 * 1024 * 1024)

                    # Detect format from path
                    model_path = model.get('path', '')
                    model_format = self._detect_model_format(model_path) if model_path else ''

                    # Default format for YOLO models
                    if not model_format:
                        model_format = 'pt'  # YOLO models are typically .pt files

                    logger.debug(f"[ModelRegistry] YOLO {model_name}: format={model_format}")
                    convert_options = self._get_conversion_options(model_format, ModelType.VISION)

                    # Build model identifier matching the Anonymizer's model_selector format
                    # Format: {type}/{specialty}/{name} or {type}/{name}
                    if specialty:
                        model_id = f"{model_type}/{specialty}/{model_name}"
                    else:
                        model_id = f"{model_type}/{model_name}"

                    # Extra info with all details needed by Anonymizer's model_selector
                    extra_info = {
                        'path': model_path,
                        'yolo_type': model_type,  # detect, segment, pose, etc.
                        'specialty': specialty or None,  # faces, plates, faces&plates, or None
                        'size_bytes': model.get('size', 0),
                        'model_id': model_id,  # Anonymizer-style model identifier
                    }

                    # Try to get class list for the model (cached for performance)
                    class_list = self._get_yolo_model_classes(model_path, specialty)
                    if class_list:
                        extra_info['class_list'] = class_list

                    self._models[f"anonymizer:yolo:{model_name}"] = ModelInfo(
                        id=f"anonymizer:yolo:{model_name}",
                        name=model_name,
                        model_type=ModelType.VISION,
                        source=ModelSource.WAMA_ANONYMIZER,
                        description=desc,
                        # Provenance DÉCLARÉE (YOLO_WEIGHTS_PLATFORM_REF) — '' pour un poids dont
                        # l'origine n'est pas établie, et None vaut mieux qu'une inférence.
                        platform_ref=platform_ref_for_yolo_weight(model_name) or None,
                        vram_gb=round(size_gb * 2, 1),  # Estimate VRAM as 2x model size
                        vram_provenance='heuristic',
                        is_downloaded=True,
                        extra_info=extra_info,
                        backend_ref='anonymizer',
                        # Moteur : `ultralytics`, lu dans `Anonymize.ENGINE` — la classe
                        # qui charge REELLEMENT ces poids (`YOLO(chemin)`). Les poids sont
                        # balayes sur le disque, pas declares dans un dict : la passe
                        # generique `_overlay_declared_engines` ne peut pas les couvrir.
                        #
                        # Anatomie DÉRIVÉE, pas écrite à la main (2026-09-19) : un poids YOLO est
                        # UN fichier, et son nom de fichier EST son motif. Ces lignes n'ont donc
                        # pas besoin de 7 déclarations manuelles — le balayage qui les découvre
                        # sait déjà tout ce qu'il faut. Le composant n'est posé que si un DÉPÔT
                        # est déclaré : sans dépôt (les ~40 poids ultralytics standards, tirés
                        # d'une release GitHub), un motif ne désignerait rien.
                        # ⚠ Ce que ça répare : 5 lignes de catalogue partagent le dépôt
                        # `morsetechlab/yolov11-license-plate-detection`, qui porte les 5 tailles
                        # n/s/m/l/x — sans motif, chacune « pesait » le dépôt entier et une
                        # installation aurait tiré les 5. Vérifié le 19/09 : pour ces 5 plus
                        # `face_yolov8m-seg_60.pt`, le nom local existe À L'IDENTIQUE dans le
                        # dépôt, à la MÊME taille.
                        # Le nom local doit donc ÊTRE le nom publié : un poids renommé à la main
                        # ne désigne plus rien de son dépôt — la confrontation de l'anatomie le
                        # dit (`anatomy_gaps` → `claims_nothing`). Vécu sur
                        # `yolo11l_face_plate_signs.pt`, publié `yolo11l_panoramax.pt` (même
                        # sha256) : renommé le 2026-11-06, sa clé suivie par `succession.rekey`.
                        # Et les AUTRES poids de ces dépôts sont d'autres modèles (les tailles
                        # n/s/m/l/x, les détecteurs voisins de jags/…) : ÉCARTÉS, par la même
                        # dérivation qui pose le composant — un poids YOLO est un modèle entier.
                        composition=model_composition(
                            'ultralytics',
                            [{'role': 'model', 'pattern': model_name}]
                            if platform_ref_for_yolo_weight(model_name) else [],
                            {'*': "un poids YOLO est un modèle ENTIER : les autres poids de ce "
                                  "dépôt sont d'autres modèles"}),
                        format=model_format,
                        can_convert_to=convert_options,
                        # Capacités : tâche YOLO + classes détectables (→ sélection par classe,
                        # filtrage UI : ne proposer qu'un modèle gérant les classes demandées).
                        # `inputs_required` : YOLO travaille sur le média déposé (image/vidéo),
                        # jamais sur un prompt — c'est ce qui l'oppose à SAM3 ci-dessous.
                        capabilities={'task': model_type, 'classes': class_list or [],
                                      'modalities': ['image', 'video'],
                                      'inputs_required': ['work_file']},
                    )

            # Détecteurs image par image HORS ultralytics (2026-10-10) : déclarés par l'app
            # (`FRAME_DETECTORS`), servis par leur backend commun (`FrameDetectionBackend`).
            self._discover_anonymizer_frame_detectors()

            # Add SAM3 if available
            try:
                from wama.anonymizer.utils.sam3_manager import SAM3_PLATFORM_REF, get_sam3_status
                # Description = source unique dans le model_config de l'app (R9) — plus de hardcode.
                from wama.anonymizer.utils.model_config import REGISTRY_MODEL_DESCRIPTIONS as _ANON_DESC
                status = get_sam3_status()

                self._models["anonymizer:sam3"] = ModelInfo(
                    id="anonymizer:sam3",
                    name="SAM3 (Segment Anything)",
                    model_type=ModelType.VISION,
                    source=ModelSource.WAMA_ANONYMIZER,
                    description=_ANON_DESC.get('sam3', {}).get('long', ''),
                    description_short=_ANON_DESC.get('sam3', {}).get('short', ''),
                    # Le dépôt d'origine est déclaré par sam3_manager (SAM3_PLATFORM_REF) —
                    # on le LIT, on ne le redéclare pas.
                    platform_ref=SAM3_PLATFORM_REF,
                    vram_gb=3.0,
                    is_downloaded=status.get('models_cached', False),
                    extra_info=status,
                    backend_ref='anonymizer',
                    # Moteur : la lib `sam3` elle-meme (cf. `SAM3Processor.ENGINE`).
                    # Anatomie : `sam3.pt` — et ce n'est pas une supposition, c'est la
                    # restriction que le backend s'impose DÉJÀ
                    # (`sam3_processor.py:198-199`, `poids_locaux(..., patterns=['sam3.pt',
                    # 'config.json'])`) puis charge (`:200-202`, `checkpoint_path=…/sam3.pt`).
                    # Le dépôt porte AUSSI `model.safetensors` (3,204 Go), la même chose au
                    # format transformers, qu'aucun chemin de code ne lit : sans ce motif, le
                    # poids par composant additionnait les deux.
                    composition={'components': [{'role': 'model', 'pattern': 'sam3.pt'}],
                                 'runtime': {'engine': 'sam3'}},
                    format='safetensors',
                    can_convert_to=['onnx'],
                    # SAM3 : segmentation pilotée par prompt texte (open-vocabulary) — il exige
                    # DONC le média ET le prompt, là où YOLO se contente du média. C'est
                    # exactement la distinction que l'appariement doit rendre visible dans l'UI
                    # (INPUT_MODEL_MATCHING.md), au lieu de la laisser échouer au lancement.
                    capabilities={'task': 'segment', 'text_promptable': True,
                                  'modalities': ['image', 'video'],
                                  'inputs_required': ['work_file', 'prompt']},
                )
            except Exception as e:
                # ⚠ NE JAMAIS repasser ce bloc en `pass` muet. C'est ce silence qui a fait
                # EFFACER SAM3 du catalogue le 2026-08-22 : l'exception avalée le retirait de la
                # découverte, et la réconciliation le prenait pour un modèle disparu du disque.
                self.discovery_errors.append(f"anonymizer:sam3 : {type(e).__name__}: {e}")
                logger.warning("[ModelRegistry] SAM3 non déclaré (%s: %s) — le catalogue sera "
                               "INCOMPLET, la réconciliation ne supprimera rien",
                               type(e).__name__, e)

        except ImportError as e:
            logger.debug(f"Could not import Anonymizer models: {e}")

    def _discover_anonymizer_frame_detectors(self):
        """Les détecteurs `FRAME_DETECTORS` de l'anonymizer (EgoBlur, RT-DETR…) : une ligne par
        déclaration, TÉLÉCHARGÉE quand ses poids sont sur le disque. Un poids posé à la main
        (EgoBlur) est un fichier ; un dépôt HF est un snapshot sous son dossier de famille, et
        `install_dir` rend la ligne installable d'un geste (`spec_for_catalog_row`)."""
        try:
            from wama.anonymizer.utils.model_config import FRAME_DETECTORS, frame_detector_dir
            from .prospector import installed_weights_complete
            for key, spec in FRAME_DETECTORS.items():
                folder = frame_detector_dir(spec)
                repo_id = hf_repo(spec.get('platform_ref'))
                if repo_id:
                    path = folder / f"models--{repo_id.replace('/', '--')}"
                    downloaded = path.is_dir() and installed_weights_complete(path)
                else:
                    path = folder / spec['file']
                    downloaded = path.is_file()
                self._models[f"anonymizer:{key}"] = ModelInfo(
                    id=f"anonymizer:{key}",
                    name=spec['name'],
                    model_type=ModelType.VISION,
                    source=ModelSource.WAMA_ANONYMIZER,
                    description=spec.get('long', ''),
                    description_short=spec.get('short', ''),
                    platform_ref=spec.get('platform_ref') or None,
                    vram_gb=spec.get('vram_gb', 0),
                    is_downloaded=downloaded,
                    backend_ref='anonymizer',
                    extra_info={
                        'path': str(path), 'model_id': key,
                        **({'install_dir': str(folder)} if repo_id else {}),
                        **({'repo': spec['repo']} if spec.get('repo') else {}),
                        **({'license': spec['license']} if spec.get('license') else {}),
                    },
                    composition={'runtime': {'engine': spec['engine']}},
                    capabilities={'task': 'detect', 'classes': list(spec['classes']),
                                  'modalities': ['image', 'video'],
                                  'inputs_required': ['work_file']},
                )
        except Exception as e:
            # Même règle que SAM3 : une découverte en échec se DIT (la réconciliation ne doit
            # pas prendre une absence de déclaration pour un modèle disparu).
            self.discovery_errors.append(f"anonymizer frame detectors : {type(e).__name__}: {e}")
            logger.warning("[ModelRegistry] détecteurs hors ultralytics non déclarés (%s: %s)",
                           type(e).__name__, e)

    def _discover_face_analyzer_models(self):
        """Poids DeepFace du Face Analyzer (WAMA Lab) — des fichiers `.h5`, pas des snapshots HF.

        ⚠ Ils étaient INVISIBLES du catalogue jusqu'au 2026-09-05 : 1,1 Go dormaient dans
        `$HOME/.deepface`, hors d'`AI-models`. Ni le balayage HF générique ni
        `check_model_layout` ne pouvaient les voir — DeepFace ne passe pas par HuggingFace, il
        télécharge depuis les GitHub Releases de `serengil/deepface_models` (source `github` du
        registre des sources externes, famille « poids »). Aucun dépôt du Hub n'est donc posé : une
        provenance non établie sur HF vaut mieux qu'une inférence.

        ⚠ MODÈLE ≠ LIBRAIRIE. `deepface`, `fer` et `mediapipe` sont des LIBRAIRIES (registre
        `Library`, semées par `manifest_export --kind library`). Seuls les POIDS sont ici. FER
        embarque les siens dans sa roue pip : il n'a AUCUNE entrée au catalogue, et c'est
        volontaire — cataloguer un poids qu'on ne peut ni installer ni supprimer séparément
        inventerait un objet que personne ne peut manipuler. MediaPipe, si : son API « tasks »
        lit un `face_landmarker.task` publié à part (corrigé le 2026-11-08 — cette ligne le
        disait embarqué, ce qu'est seule l'API LEGACY, absente de la version installée).

        UNE boucle sur la déclaration de l'app (`FACE_ANALYZER_MODELS`, la convention commune) :
        chaque entrée dit sa tâche, son dossier, son fichier, son moteur, et sa provenance par
        l'ORIGINE de ses fichiers déclarés. Jusqu'au 2026-11-08 le Face Landmarker avait son bloc
        à part, qui recopiait la forme de celui-ci.

        Scan FILESYSTEM, comme `_discover_depth_models` : la découverte n'importe qu'une
        DÉCLARATION de l'app (son `model_config`), jamais son runtime.
        """
        try:
            from wama.model_manager.services.model_installer import declared_files_present
            from wama_lab.face_analyzer.utils.model_config import FACE_ANALYZER_MODELS, chemin_local
        except Exception as e:
            logger.debug(f"Could not import face_analyzer model_config: {e}")
            return

        for model_id, config in FACE_ANALYZER_MODELS.items():
            try:
                chemin = chemin_local(model_id)
                files = config['files']
                # La PROVENANCE des poids en identifiant de dépôt, jamais en URL construite : la
                # version GitHub que déclare l'origine de chaque fichier (DeepFace).
                repos = sorted({f['origin']['release'].split(':', 1)[0] for f in files
                                if f['origin'].get('source') == 'github' and f['origin'].get('release')})
                self._models[f'face_analyzer:{model_id}'] = ModelInfo(
                    id=f'face_analyzer:{model_id}',
                    name=config.get('name') or model_id,
                    model_type=ModelType.VISION,
                    source=ModelSource.WAMA_FACE_ANALYZER,
                    description=config['description'],
                    vram_gb=config.get('vram_gb'),
                    is_downloaded=declared_files_present(config['install_dir'], files),
                    backend_ref='face_analyzer',
                    format=Path(config['fichier']).suffix.lstrip('.'),
                    extra_info={'path': str(chemin),
                                'size_bytes': sum(f['size'] for f in files),
                                'model_id': model_id,
                                # Un poids OPTIONNEL absent n'est pas une app cassée : `age` et
                                # `gender` (1 Go) ne se chargent que si « Âge & Genre » est
                                # activé. Sans ce drapeau, l'UI lirait « modèle manquant ».
                                'optional': bool(config.get('optional')),
                                # Poids DÉCLARÉS (2026-10-12) : installables et désinstallables
                                # par la route (pilote `files`), un fichier par ligne.
                                'install_dir': str(config['install_dir']),
                                'declared_files': files},
                    capabilities={'task': config['task'], 'modalities': ['image', 'video'],
                                  'inputs_required': ['work_file']},
                    # Le moteur — l'autre moitié du lien étant `ENGINE` côté backend (au substrat :
                    # `DeepFaceBackend`, `MediaPipeFaceLandmarkerBackend`). `None` RETIRE de la
                    # ligne en base (`model_sync.merged_composition`) ce que la déclaration ne dit
                    # pas : le chargeur hors backend que le Face Landmarker nommait jusqu'au
                    # 2026-11-08, et une anatomie qu'aucune provenance ne fonde.
                    composition={'runtime': {'engine': config['engine'], 'loaded_by': None},
                                 'components': [{'repo': repo, 'role': config['fichier']}
                                                for repo in repos] or None},
                )
            except Exception as e:
                self.discovery_errors.append(f'face_analyzer:{model_id}: {e}')

    def _discover_depth_models(self):
        """Modèles de profondeur monoculaire (task=depth-estimation) installés par la route du
        catalogue (`install_dir` déclaré) dans `models/vision/depth-pro/` et `…/zoedepth/`.

        Scan FILESYSTEM volontaire : la découverte reste dans la couche model_manager et n'importe
        AUCUNE app. Le consommateur est le lab cam_analyzer (re-calage plan de sol, §[E]) — importer
        une app lab depuis le core serait une inversion de couche. `is_downloaded` se dérive donc de
        la présence réelle des poids, pas d'un statut d'app.
        """
        try:
            from django.conf import settings
            from pathlib import Path
            depth_cfg = (settings.MODEL_PATHS.get('vision', {}) or {}).get('depth')
            if not depth_cfg:
                return
            depth_root = Path(depth_cfg)
            cached = depth_root.exists() and any(depth_root.rglob('*.safetensors'))
            # Mesure-t-il en MÈTRES ? Le fait vit au moteur (`depth_engine.DEPTH_MODELS`,
            # `metric_scale`) ; la capacité `metric_depth` le porte au catalogue, où le tirage le
            # lit (`requires`, anonymizer, 2026-12-01). Le moteur est commun : aucune app importée.
            from wama.common.backends.depth_engine import DEPTH_MODELS, METRIC_CAPABILITY
            metric = {key: bool(spec['metric_scale']) for key, spec in DEPTH_MODELS.items()}
            # Candidat retenu §[E] : Apple Depth Pro (métrique + focale estimée, natif transformers).
            # Retenu vs DA3 (2026-08-05) car intégration `AutoModelForDepthEstimation` sans package
            # custom, et l'intrinsèque estimé sert directement le re-calage du plan de sol. Une seule
            # entrée connue ; en ajouter d'autres = une ligne ModelInfo de plus ici.
            self._models['huggingface:depthpro'] = ModelInfo(
                id='huggingface:depthpro',
                name='Apple Depth Pro',
                model_type=ModelType.VISION,
                source=ModelSource.HUGGINGFACE,
                description='Metric monocular depth + estimated focal length, native to transformers '
                            '(Apache-2.0). cam_analyzer candidate (ground-plane recalibration, §[E]).',
                platform_ref='huggingface:apple/DepthPro-hf',
                # Moteur : `transformers` — la description ci-dessus le dit déjà
                # (« natif transformers », AutoModelForDepthEstimation).
                composition={'runtime': {'engine': 'transformers'}},
                # MESURÉ le 2026-12-01 : pic 3,7 Go en demi-précision (`depth_engine`,
                # `fp16_on_cuda`), 23 images de 580×326 à 2320×1304 — la déclaration disait 8 Go,
                # ce qui l'écartait du budget d'une carte à moitié pleine.
                vram_gb=4.0,
                is_downloaded=cached,
                # `install_dir` (2026-10-10) : le dossier que le moteur lit (`depth_engine`,
                # `cache_dir=`) — ce qui rend la ligne installable par la route (bouton,
                # `pull_model <clé>`). Sans lui, le Lab renvoyait à un `pull_model <org/dépôt>` nu.
                extra_info={'install_dir': str(depth_root)},
                # Vocabulaire canonique (model_capabilities) : tâche + entrées + modalités, comme
                # SAM3/YOLO — pas de flag ad hoc, pour que select_model/matches_inputs filtrent.
                capabilities={'task': 'depth-estimation', 'modalities': ['image', 'video'],
                              'inputs_required': ['work_file'],
                              METRIC_CAPABILITY: metric['depthpro']},
            )
            # ZoeDepth KITTI — défaut de la chaîne profondeur depuis le 2026-09-28 (banc sur les
            # images ENA : forme juste, échelle constante à ancrer ; Depth Pro aberrant sur ce rig).
            zoe_cfg = (settings.MODEL_PATHS.get('vision', {}) or {}).get('zoedepth')
            if zoe_cfg:
                zoe_root = Path(zoe_cfg)
                self._models['huggingface:zoedepth-kitti'] = ModelInfo(
                    id='huggingface:zoedepth-kitti',
                    name='ZoeDepth (KITTI)',
                    model_type=ModelType.VISION,
                    source=ModelSource.HUGGINGFACE,
                    description='Monocular depth trained on driving scenes (KITTI), native to '
                                'transformers (MIT). The scale is anchored by the caller (camera '
                                'height); cam_analyzer §[E] default since 2026-09-28.',
                    platform_ref='huggingface:Intel/zoedepth-kitti',
                    composition={'runtime': {'engine': 'transformers'}},
                    vram_gb=2.0,
                    is_downloaded=zoe_root.exists() and any(zoe_root.rglob('*.safetensors')),
                    extra_info={'install_dir': str(zoe_root)},     # cf. Depth Pro ci-dessus
                    capabilities={'task': 'depth-estimation', 'modalities': ['image', 'video'],
                                  'inputs_required': ['work_file'],
                                  METRIC_CAPABILITY: metric['zoedepth-kitti']},
                )
        except Exception as e:
            logger.debug(f"Could not discover depth models: {e}")

    def _discover_road_models(self):
        """Segmentation de la ROUTE (task=road-segmentation, 2026-10-16) — YOLOPv2, consommé par
        le Lab (cam_analyzer : zone roulable et voies). Patron `_discover_depth_models` : déclaré
        ICI, sans importer l'app du Lab (inversion de couche). Fichier DÉCLARÉ, pilote `files`,
        origine la version GitHub officielle : la vue du cam_analyzer DEMANDE l'installation
        (`request_install`) au lieu de télécharger elle-même (`road_model_downloader`, retiré)."""
        try:
            from wama.model_manager.services.model_installer import declared_files_present
            root = yolopv2_folder()
            self._models[YOLOPV2_KEY] = ModelInfo(
                id='CAIC-AD/YOLOPv2:V0.0.1',
                name='YOLOPv2',
                model_type=ModelType.VISION,
                source=ModelSource.GITHUB,
                description="YOLOPv2 (CAIC-AD, MIT): one-pass driving perception — drivable area "
                            "and lane lines (and detection) from a dashcam. Multi-head TorchScript: "
                            "NOT an Ultralytics model.",
                description_short="Drivable area + lanes (dashcam)",
                vram_gb=1.0,
                format='pt',
                is_downloaded=declared_files_present(root, YOLOPV2_FILES),
                extra_info={'path': str(root / YOLOPV2_FILES[0]['path']),
                            'install_dir': str(root), 'declared_files': YOLOPV2_FILES,
                            'size_bytes': YOLOPV2_FILES[0]['size']},
                # Aucun backend commun ne le charge — le Lab le lit par son segmenteur
                # (`torch.jit`). DÉCLARÉ en chaîne (`loaded_by`, 2026-10-31) : la ligne vit ici pour
                # ne pas importer le Lab, le nom de son module ne crée aucune dépendance. Son moteur
                # (2026-11-06) est celui d'EgoBlur, `torch.jit.load` aussi : la librairie que
                # requiert son manifeste en dérive (`library_index.engine_libraries`).
                composition={'runtime': {'engine': 'torchscript',
                                         'loaded_by': 'wama_lab.cam_analyzer.utils.yolopv2_segmenter'}},
                capabilities={'task': 'road-segmentation', 'modalities': ['image', 'video'],
                              'inputs_required': ['work_file']},
            )
        except Exception as e:
            self.discovery_errors.append(f'road-segmentation: {e}')

    def _discover_quality_metric_models(self):
        """Métriques de QUALITÉ (task=quality-metric, 2026-10-16) — LPIPS (AlexNet) du banc
        d'agrandissement. Une ligne pour que la route installe, vérifie et désinstalle la dorsale
        que `torch.hub` tirait au premier banc ; aucune sélection d'app ne tire cette tâche. La
        déclaration vit à côté de l'instrument (`bench.LPIPS_FILES`)."""
        try:
            from wama.model_manager.services.bench import LPIPS_FILES, LPIPS_KEY, lpips_folder
            from wama.common.utils.model_keys import split_key
            from wama.model_manager.services.model_installer import declared_files_present
            root = lpips_folder()
            self._models[LPIPS_KEY] = ModelInfo(
                id='lpips-alexnet',
                name='LPIPS (AlexNet)',
                model_type=ModelType.VISION,
                source=ModelSource(split_key(LPIPS_KEY)[0]),   # la clé dit la source
                description="LPIPS: perceptual distance between two images (lower = closer), on "
                            "torchvision's AlexNet backbone. A MEASURING instrument of the upscaling "
                            "benchmark (`WAMA_QUALITE §4`); it produces nothing.",
                description_short="Perceptual distance (upscaling benchmark)",
                vram_gb=0.5,
                format='pth',
                is_downloaded=declared_files_present(root, LPIPS_FILES),
                extra_info={'path': str(root / LPIPS_FILES[0]['path']),
                            'install_dir': str(root), 'declared_files': LPIPS_FILES,
                            'size_bytes': LPIPS_FILES[0]['size']},
                # Sur la librairie `lpips` ; celui qui l'EXÉCUTE est le backend du contrat
                # `quality-metric` (`LPIPSBackend`, 2026-11-07), résolu par le moteur et la tâche
                # comme tout modèle — le banc le chargeait lui-même jusque-là (`loaded_by`, émis à
                # None : un RETRAIT pour la synchro, `model_sync.merged_composition`).
                composition={'runtime': {'engine': 'lpips', 'loaded_by': None}},
                capabilities={'task': 'quality-metric', 'modalities': ['image'],
                              'inputs_required': ['work_file']},
            )
        except Exception as e:
            self.discovery_errors.append(f'quality-metric: {e}')

    def _discover_precision_weights_models(self):
        """Poids d'une PRÉCISION publiés à part (2026-11-06) — le GGUF Q8_0 du transformeur de
        FLUX.1-dev, qu'une précision du moteur diffusers lit (`LoadPrecision.weights`). Une ligne
        pour que la route l'installe, le vérifie et le retire (pilote `files`) ; elle n'est pas un
        modèle à choisir — elle EST FLUX.1-dev quantifié (relation `quantized` du Hub), et aucune
        tâche ne la tire : c'est le gouverneur qui retient sa précision au lancement de FLUX.1-dev.
        Tout se DÉRIVE : fichiers, dossier, étiquette et composant de la précision déclarée à côté
        du moteur (`diffusers_backend.FLUX_GGUF_PRECISION`) ; dépôt et licence du modèle qu'elle
        quantifie (`FLUX_GGUF_QUANTIZES`, sa ligne de l'imager)."""
        try:
            from wama.common.backends.diffusers_backend import (
                FLUX_GGUF_KEY, FLUX_GGUF_PRECISION, FLUX_GGUF_QUANTIZES, FLUX_GGUF_REPO,
            )
            from wama.imager.utils.model_config import IMAGER_MODELS
            from wama.model_manager.models import BASE_RELATION_QUANTIZED
            from wama.model_manager.services.model_installer import declared_files_present
            precision, base = FLUX_GGUF_PRECISION, IMAGER_MODELS[FLUX_GGUF_QUANTIZES]
            root, files = Path(precision.weights_dir), list(precision.weights)
            self._models[FLUX_GGUF_KEY] = ModelInfo(
                id=FLUX_GGUF_KEY,
                name='FLUX.1-dev Q8_0 (GGUF)',
                model_type=ModelType.DIFFUSION,
                source=ModelSource.HUGGINGFACE,
                description="The FLUX.1-dev transformer quantised to Q8_0 (GGUF, city96): the "
                            "eight-bit precision the diffusers engine loads when the full weights do "
                            "not fit on the card. The encoders and the VAE stay those of FLUX.1-dev. "
                            "FLUX.1-dev's non-commercial licence.",
                description_short="Q8_0 precision of FLUX.1-dev (GGUF)",
                platform_ref=hf_platform_ref(FLUX_GGUF_REPO),
                format='gguf',
                is_downloaded=declared_files_present(root, files),
                extra_info={'path': precision.weights_path(),
                            'size_bytes': sum(f['size'] for f in files),
                            'install_dir': str(root), 'declared_files': files,
                            'base_model': hf_repo(base['platform_ref']),
                            'base_model_relation': BASE_RELATION_QUANTIZED,
                            'quantization': precision.label,
                            'license': base['license']},
                composition={'runtime': {'engine': 'diffusers'},
                             'components': [{'role': precision.quantized[0],
                                             'pattern': files[0]['path'], 'format': 'gguf'}]},
            )
        except Exception as e:
            self.discovery_errors.append(f'precision-weights: {e}')

    def _discover_hand_gesture_models(self):
        """Gestes de la main (task=hand-gesture, 2026-10-22) — MediaPipe Gesture Recognizer, que les
        scènes 3D chargent DANS LE NAVIGATEUR pour se piloter à la webcam (`wama-hands.js`). Même
        patron que LPIPS : le consommateur est une brique commune, la déclaration vit à côté d'elle
        (`common/hand_gestures.py`) ; la ligne existe absente, installable par le pilote `files`
        depuis l'origine officielle (`mediapipe_models`, comme le Face Landmarker)."""
        try:
            from wama.common.utils.model_keys import split_key
            from wama.common.hand_gestures import (
                GESTURE_FILES, GESTURE_KEY, gesture_folder, gesture_model_installed, gesture_model_path,
            )
            self._models[GESTURE_KEY] = ModelInfo(
                id=GESTURE_KEY,
                name='MediaPipe Gesture Recognizer',
                model_type=ModelType.VISION,
                source=ModelSource(split_key(GESTURE_KEY)[0]),   # la clé dit la source
                description="Hand gesture recognition (21 landmarks per hand, up to two hands; "
                            "closed fist, open palm, pointing up…) — run in the browser, no image "
                            "leaves for the server. Drives the 3D scenes from the webcam: a fist to "
                            "turn, two fists to zoom.",
                description_short="Hand gestures from the webcam (3D scenes)",
                vram_gb=0.0,
                format='task',
                is_downloaded=gesture_model_installed(),
                extra_info={'path': str(gesture_model_path()),
                            'size_bytes': sum(f['size'] for f in GESTURE_FILES),
                            'install_dir': str(gesture_folder()),
                            'declared_files': GESTURE_FILES},
                # Aucun moteur Python ne le charge, le navigateur oui : `loaded_by` nomme le module
                # qui OUVRE le fichier pour le lui servir (`scene_views.hand_model_view`). Sans
                # moteur, délibérément : celui qui l'exécute est la version NAVIGATEUR de MediaPipe,
                # que le serveur sert sans l'importer — nommer `mediapipe` ferait requérir au
                # manifeste la librairie Python, dont ce modèle n'a pas besoin.
                composition={'runtime': {'loaded_by': 'wama.common.scene_views'}},
                capabilities={'task': 'hand-gesture', 'modalities': ['image', 'video'],
                              'inputs_required': ['work_file']},
            )
        except Exception as e:
            self.discovery_errors.append(f'hand-gesture: {e}')

    def _discover_turn_end_models(self):
        """Fin de tour de parole (task=end-of-turn, 2026-10-28) — Smart Turn, que l'écoute de
        l'assistant consulte après une pause courte (`common/tts/end_of_turn.py`). Même patron que
        les gestes de la main : le consommateur est une brique commune, la déclaration vit à côté
        d'elle ; la ligne existe absente, installable par le pilote `files` depuis le Hub à un
        commit figé."""
        try:
            from wama.common.tts.end_of_turn import (
                HF_REPO, MODEL_KEY, TURN_FILES, model_folder, model_installed, model_path,
            )
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='Smart Turn v3.2',
                model_type=ModelType.SPEECH,
                source=ModelSource.HUGGINGFACE,
                description="Smart Turn (pipecat-ai, BSD-2): judges from the sound alone — "
                            "intonation, word endings — whether the speaker has finished their "
                            "sentence or is taking a breath. The assistant's listening asks it after "
                            "a short pause: the answer starts sooner, and a pause in the middle of a "
                            "thought no longer cuts the sentence. 23 languages including French; "
                            "processor, no VRAM.",
                description_short="End of a speaking turn (voice conversation)",
                platform_ref=hf_platform_ref(HF_REPO),
                vram_gb=0.0,
                format='onnx',
                is_downloaded=model_installed(),
                extra_info={'path': str(model_path()),
                            'size_bytes': sum(f['size'] for f in TURN_FILES),
                            'install_dir': str(model_folder()),
                            'declared_files': TURN_FILES},
                # Son moteur, ONNX Runtime ; son backend, celui du contrat `end-of-turn`
                # (`SmartTurnBackend`, que le service vocal tient). `loaded_by: None` RETIRE de la
                # ligne en base le chargeur hors backend qu'elle nommait jusqu'au 2026-11-08.
                composition={'runtime': {'engine': 'onnxruntime', 'loaded_by': None}},
                capabilities={'task': 'end-of-turn', 'modalities': ['audio'],
                              'inputs_required': ['work_audio'],
                              # Les 23 langues du banc de l'éditeur (v3.2, 2026-01-07).
                              'languages': ['ar', 'bn', 'da', 'de', 'en', 'es', 'fi', 'fr', 'hi',
                                            'id', 'it', 'ja', 'ko', 'mr', 'nl', 'no', 'pl', 'pt',
                                            'ru', 'tr', 'uk', 'vi', 'zh']},
            )
        except Exception as e:
            self.discovery_errors.append(f'end-of-turn: {e}')

    def _discover_language_identification_models(self):
        """Langue PARLÉE (task=language-identification, 2026-11-02) — le petit Whisper qu'écoute la
        sonde des langues du transcriber avant un moteur qui transcrit par passages
        (`common/utils/spoken_language.py`). Patron de Smart Turn : le consommateur est une brique
        commune, la déclaration vit à côté d'elle ; la ligne existe absente, installable depuis le
        Hub par le pilote `hf` dans le dossier de famille de Whisper, comme large-v3 (2026-11-05).
        Il se tirait au premier usage, sans ligne (le balayage générique l'écarte : le dossier de
        famille de Whisper appartient au transcriber, qui ne le déclarait pas)."""
        try:
            from wama.common.backends.whisper_backend import whisper_base_model, whisper_folder
            from wama.common.utils.spoken_language import HF_REPO, MODEL_KEY, SIZE, model_folder
            installed = _check_hf_model_downloaded(whisper_folder(), HF_REPO)
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='Whisper tiny (spoken language)',
                model_type=ModelType.SPEECH,
                source=ModelSource.HUGGINGFACE,
                description="Whisper tiny (OpenAI, converted to CTranslate2 by Systran): tells which "
                            "language is spoken, window by window. The transcriber listens to it "
                            "before an engine that transcribes by passages (Canary, Parakeet, "
                            "Qwen3-ASR) — one imposed language, or each passage in its own. "
                            "Processor, no VRAM.",
                description_short="Spoken language (the transcriber's probe)",
                platform_ref=hf_platform_ref(HF_REPO),
                vram_gb=0.0,
                format='pt',
                is_downloaded=installed,
                extra_info={'path': str(model_folder()) if installed else '',
                            'install_dir': str(whisper_folder()),
                            **whisper_base_model(SIZE)},
                # Le modèle porte son moteur — celui de large-v3, la classe ne s'importe pas par son
                # chemin (`tests_backend_adoption`) ; l'accord est tenu par
                # `tests_spoken_language.TheEngineDeclarationsAgreeTest`. Celui qui l'EXÉCUTE est le
                # backend du contrat `language-identification` (`WhisperLanguageBackend`, 2026-11-06),
                # résolu par le moteur et la tâche comme tout modèle — la sonde le chargeait
                # elle-même jusque-là (`loaded_by`, émis à None : un RETRAIT pour la synchro,
                # `model_sync.merged_composition` — son silence le laisserait au catalogue).
                composition={'runtime': {'engine': 'faster-whisper', 'loaded_by': None}},
                capabilities={'task': 'language-identification', 'modalities': ['audio'],
                              'inputs_required': ['work_audio'], 'languages': ['*']},
            )
        except Exception as e:
            self.discovery_errors.append(f'language-identification: {e}')

    def _discover_page_orientation_models(self):
        """Orientation de PAGE (task=page-orientation, 2026-11-02) — le classifieur de docTR qui
        redresse une photo avant TOUT moteur d'OCR (`common/backends/ocr_base.upright_image`).
        Même patron : sa déclaration vit à côté de la brique qui le charge ; la ligne existe
        absente, installable par le pilote `files` depuis la version GitHub qui le publie. La
        librairie le tirait au premier usage."""
        try:
            from wama.common.backends.ocr_base import (
                DOCTR_RELEASES, PAGE_ORIENTATION_FILES, PAGE_ORIENTATION_KEY, doctr_folder,
                page_orientation_installed,
            )
            from wama.common.external_sources import github_platform_ref
            self._models[PAGE_ORIENTATION_KEY] = ModelInfo(
                id=PAGE_ORIENTATION_KEY,
                name="Page orientation (docTR)",
                model_type=ModelType.VISION,
                source=ModelSource.GITHUB,
                description="docTR's page-orientation classifier (Mindee, Apache-2.0, MobileNet v3): "
                            "tells how far a photographed page is rotated (0, 90, 180, 270°). The "
                            "reader thus straightens an image before any OCR engine — a note shot "
                            "sideways is unreadable lying down. Processor, 6 MB.",
                description_short="Straightens pages before OCR",
                platform_ref=github_platform_ref(PAGE_ORIENTATION_KEY.split(':', 1)[1]),
                vram_gb=0.0,
                format='pt',
                is_downloaded=page_orientation_installed(),
                extra_info={'path': str(doctr_folder() / PAGE_ORIENTATION_FILES[0]['path']),
                            'size_bytes': sum(f['size'] for f in PAGE_ORIENTATION_FILES),
                            'install_dir': str(doctr_folder()),
                            'declared_files': PAGE_ORIENTATION_FILES},
                # Sur le moteur docTR ; celui qui l'EXÉCUTE est le backend du contrat
                # `page-orientation` (`DocTROrientationBackend`, 2026-11-07), résolu par le moteur et
                # la tâche comme tout modèle — `ocr_base` le chargeait lui-même jusque-là
                # (`loaded_by`, émis à None : un RETRAIT pour la synchro, `merged_composition`).
                composition={'runtime': {'engine': 'doctr', 'loaded_by': None},
                             'components': [{'repo': DOCTR_RELEASES, 'role': 'page_orientation'}]},
                capabilities={'task': 'page-orientation', 'modalities': ['image', 'document'],
                              'inputs_required': ['work_file']},
            )
        except Exception as e:
            self.discovery_errors.append(f'page-orientation: {e}')

    def _discover_phonon_models(self):
        """Phonon 40m fr (Gradium, 2026-10-28, adopté par Fabien après écoute contre Kokoro). Ligne
        à fichiers déclarés (`common/backends/phonon_backend.py`), installée par le pilote `files`,
        exécutée par `PhononBackend` (`composition.runtime.engine`). Patron de MuScriptor : un
        modèle qu'aucune app ne déclare se déclare à côté de son moteur — c'est aussi le cas de
        Kokoro ONNX. Ses capacités sont celles que le moteur DÉCLARE (`apply_engine_flags` : voix
        propres, temps réel, température, graine)."""
        try:
            from wama.common.backends.phonon_backend import (
                HF_REPO, MODEL_KEY, PHONON_FILES, model_folder, model_installed,
            )
            from wama.common.utils.model_anatomy import model_composition
            from wama.common.utils.model_keys import backend_model_id
            from wama.model_manager.models import default_inputs_for
            # Le modèle porte son moteur ; la classe s'en DÉRIVE par la porte commune
            # (`_engine_flags`) — jamais importée par son chemin (`tests_backend_adoption`, 2026-11-07).
            engine = 'phonon'
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='Phonon 40m (French)',
                model_type=ModelType.SPEECH,
                source=ModelSource.HUGGINGFACE,
                description="Phonon (Gradium, on Kyutai's Pocket TTS): French speech synthesis at "
                            "24 kHz, 40 M parameters, on the PROCESSOR — no VRAM. Four voices "
                            "(Noémie, Tiphaine, Augustin, Lucien). CC BY-NC 4.0 weights "
                            "(non-commercial use).",
                description_short="French speech synthesis on the processor, four voices",
                platform_ref=hf_platform_ref(HF_REPO),
                vram_gb=0.0,
                format='gguf',
                is_downloaded=model_installed(),
                extra_info={'path': str(model_folder()),
                            'size_bytes': sum(f['size'] for f in PHONON_FILES),
                            'install_dir': str(model_folder()),
                            'declared_files': PHONON_FILES,
                            'license': 'cc-by-nc-4.0'},
                capabilities=_engine_flags(
                    {'engine': engine}, backend_model_id(MODEL_KEY),
                    # Modalités et entrées : celles que la tâche implique (`TASK_DEFAULT_INPUTS`).
                    {'task': 'text-to-speech', **default_inputs_for('text-to-speech'),
                     'languages': ['fr']}),
                # La voix par défaut et les voix rangées sous `voices/` sont lues par `ptts`
                # (`PHONON_FILES`) : des composants, que l'anatomie oubliait (2026-11-06).
                composition=model_composition(engine, [
                    {'role': 'model', 'pattern': 'model.q8.gguf', 'format': 'gguf'},
                    {'role': 'default_voice', 'pattern': 'default-voice.safetensors'},
                    {'role': 'voices', 'pattern': 'voices/*.safetensors'}]),
            )
        except Exception as e:
            self.discovery_errors.append(f'phonon: {e}')

    def _discover_pii_models(self):
        """Détecteurs de DONNÉES PERSONNELLES (task=pii-detection, 2026-10-28, ROADMAP §16.4bis)
        — l'union que Presidio orchestre dans `common/privacy`. Même patron que MuScriptor : le
        consommateur est une brique COMMUNE, la déclaration (fichiers figés à un commit, langues)
        vit à côté de chaque backend ; la ligne existe absente, installable et désinstallable par
        le pilote `files`. Langues = celles que la carte du modèle DÉCLARE pour ses données."""
        from wama.model_manager.services.model_installer import declared_files_present
        detectors = (
            ('bardsai_pii_backend', 'BARDSAI_FILES', 'bardsai EU PII v3',
             "Personal-data detector for the 24 EU languages (bardsai, ModernBERT mmBERT-base, "
             "307 M): 37 types — people, contacts, addresses, identifiers, accounts, secrets, and "
             "the GDPR's special categories. Served in ONNX (FP32 on the card, INT8 on the "
             "processor) with the author's per-word decoder. Publisher's figures (strict F1 0.980 "
             "on 455 real passages) — a WAMA measure will settle it.",
             "Personal data, 24 EU languages (ONNX)",
             'onnxruntime', 'onnx', 1.5,
             [{'role': 'model', 'pattern': 'onnx/model.onnx', 'format': 'onnx'},
              {'role': 'model_cpu', 'pattern': 'onnx/model_quantized.onnx', 'format': 'onnx'}]),
            ('gliner2_pii_backend', 'GLINER2_FILES', 'GLiNER2-PII (multilingual)',
             "OPEN-vocabulary personal-data detector (Fastino, GLiNER2 205 M): 42 types named to "
             "it, 7 languages (en, fr, es, de, it, pt, nl). High recall, low precision according "
             "to the publisher (it over-detects names): it complements the other detectors of the "
             "union. Trained on synthetic texts.",
             "Personal data with open types, 7 languages",
             'gliner2', 'safetensors', 1.5,
             [{'role': 'model', 'pattern': 'model.safetensors', 'format': 'safetensors'}]),
        )
        for module, files_attr, name, description, short, engine, fmt, vram, components in detectors:
            try:
                backend = __import__(f'wama.common.backends.{module}', fromlist=['x'])
                files = getattr(backend, files_attr)
                root = backend.model_folder()
                self._models[backend.MODEL_KEY] = ModelInfo(
                    id=backend.MODEL_KEY,
                    name=name,
                    model_type=ModelType.NLP,
                    source=ModelSource.HUGGINGFACE,
                    description=description,
                    description_short=short,
                    platform_ref=hf_platform_ref(backend.HF_REPO),
                    vram_gb=vram,
                    format=fmt,
                    is_downloaded=declared_files_present(root, files),
                    extra_info={'path': str(root),
                                'size_bytes': sum(f['size'] for f in files),
                                'install_dir': str(root),
                                'declared_files': files,
                                'license': 'apache-2.0'},
                    capabilities={'task': 'pii-detection', 'modalities': ['text', 'document'],
                                  'inputs_required': ['work_file'],
                                  'languages': list(backend.LANGUAGES)},
                    composition={'runtime': {'engine': engine}, 'components': components},
                )
            except Exception as e:
                self.discovery_errors.append(f'pii-detection ({module}): {e}')

    def _discover_midi_extraction_models(self):
        """Transcription audio → MIDI multi-instrument (task=audio-to-midi, 2026-10-16) — la
        « Partition complète » du composer, tirée par tâche par le sélecteur commun.

        Même patron que `_discover_depth_models` (le consommateur est un backend COMMUN, aucune
        app n'en est propriétaire), avec les fichiers DÉCLARÉS de MediaPipe et MuseTalk : la ligne
        existe même absente, installable et désinstallable par le pilote `files` — trois
        fichiers, deux du Hub et le point de contrôle de Beat This! depuis sa source déclarée.
        La déclaration vit à côté du moteur (`muscriptor_backend.MUSCRIPTOR_FILES`)."""
        try:
            from wama.common.backends.muscriptor_backend import (
                HF_REPO, MODEL_KEY, MUSCRIPTOR_FILES, model_folder,
            )
            from wama.model_manager.services.model_installer import declared_files_present
            root = model_folder()
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='MuScriptor large',
                model_type=ModelType.MUSIC,
                source=ModelSource.HUGGINGFACE,
                description="MuScriptor large (Kyutai + Mirelo, 1.4 B parameters): one audio → one "
                            "MIDI per instrument heard (voice and drums included), aligned on Beat "
                            "This!'s time grid. CC BY-NC 4.0 weights, gated repository.",
                description_short="Multi-instrument transcription audio → MIDI",
                platform_ref=hf_platform_ref(HF_REPO),
                # Pic MESURÉ le 2026-10-16 sur #754 (210 s, RTX 4090) : 9,77 Go ; 13,34 Go le
                # 2026-10-22 sur #880 (215 s) depuis le passage de DÉTECTION des instruments, par
                # lots de quatre tranches (`muscriptor_backend.DETECTION_BATCH`).
                vram_gb=13.4,
                format='safetensors',
                is_downloaded=declared_files_present(root, MUSCRIPTOR_FILES),
                extra_info={'path': str(root),
                            'size_bytes': sum(f['size'] for f in MUSCRIPTOR_FILES),
                            'install_dir': str(root),
                            'declared_files': MUSCRIPTOR_FILES},
                capabilities={'task': 'audio-to-midi', 'modalities': ['audio'],
                              'inputs_required': ['work_audio']},
                composition={'runtime': {'engine': 'muscriptor'},
                             'components': [{'role': 'model', 'pattern': 'model.safetensors',
                                             'format': 'safetensors'}]},
            )
        except Exception as e:
            self.discovery_errors.append(f'audio-to-midi: {e}')

    def _discover_source_separation_models(self):
        """Séparation de sources, un audio → une piste par source (task=audio-source-separation,
        2026-11-12) — les « Pistes séparées » du composer, tirées par tâche par le sélecteur commun.

        Patron de `_discover_quality_metric_models` : backend COMMUN, aucune app propriétaire, la
        ligne rangée sous la source de ses fichiers DÉCLARÉS (`demucs`, le serveur de ses auteurs) ;
        elle existe même absente, installable et désinstallable par le pilote `files`. Les PISTES
        rendues sont une capacité (`stems`), que la page et le composer lisent."""
        try:
            from wama.common.backends.demucs_backend import (
                DEMUCS_FILES, STEMS, SUPPORTED_MODELS, model_folder,
            )
            from wama.common.utils.model_keys import split_key
            from wama.model_manager.services.model_installer import declared_files_present
            root = model_folder()
            described = {
                'htdemucs_6s': ("Demucs v4 — 6 stems",
                                "Demucs v4 hybrid transformer, six-stem model (Meta): vocals, "
                                "drums, bass, guitar, piano and other. The piano stem leaks the "
                                "most (authors' note). MIT license (the README names no separate "
                                "license for the weights).",
                                "Six stems: vocals, drums, bass, guitar, piano, other"),
                'htdemucs_ft': ("Demucs v4 — 4 stems (fine-tuned)",
                                "Demucs v4 hybrid transformer, fine-tuned bag of four models, one "
                                "per stem (Meta): vocals, drums, bass and other — the best Demucs "
                                "on MUSDB18-HQ (about 9.2 dB SDR), four times slower than a single "
                                "model. MIT license (the README names no separate license for "
                                "the weights).",
                                "Four stems, best quality: vocals, drums, bass, other"),
            }
            for name, (label, description, short) in described.items():
                key = SUPPORTED_MODELS[name]['model_key']
                files = DEMUCS_FILES[name]
                self._models[key] = ModelInfo(
                    id=name,
                    name=label,
                    model_type=ModelType.MUSIC,
                    source=ModelSource(split_key(key)[0]),        # la clé dit la source
                    description=description,
                    description_short=short,
                    platform_ref='github:facebookresearch/demucs',
                    # Pic MESURÉ le 2026-11-12 (RTX 4090, `max_memory_allocated`, morceau de 30 s) :
                    # 0,61 Go (6 pistes), 0,54 Go (sac affiné) — par tranches de 7,8 s, il ne croît
                    # pas avec la durée ; arrondi au-dessus.
                    vram_gb=1.0,
                    format='th',
                    is_downloaded=declared_files_present(root, files),
                    extra_info={'path': str(root),
                                'size_bytes': sum(f['size'] for f in files),
                                'install_dir': str(root),
                                'declared_files': files,
                                'license': 'mit'},
                    # `stems_by_query: False` DIT qu'il ne lit pas la liste des pistes demandées :
                    # le réglage se grise (une capacité absente le laisserait actif, 2026-11-13).
                    capabilities={'task': 'audio-source-separation', 'modalities': ['audio'],
                                  'inputs_required': ['work_audio'], 'stems': list(STEMS[name]),
                                  'stems_by_query': False},
                    composition={'runtime': {'engine': 'demucs'},
                                 'components': [{'role': 'model', 'pattern': '*.th',
                                                 'format': 'th'}]},
                )
        except Exception as e:
            self.discovery_errors.append(f'audio-source-separation: {e}')
        # SAM Audio (2026-11-13) : la séparation PAR REQUÊTE — la même tâche, des fichiers du Hub
        # DÉCLARÉS à côté du moteur (`sam_audio_backend.SAM_AUDIO_FILES`, accès contrôlé) ; ses
        # pistes ne sont pas une liste fixe mais celles qu'on lui nomme (`stems_by_query`), `stems`
        # étant sa proposition par défaut.
        try:
            from wama.common.backends.sam_audio_backend import (
                DEFAULT_STEMS, SAM_AUDIO_FILES, SUPPORTED_MODELS, folder_name, model_folder,
            )
            from wama.model_manager.services.model_installer import declared_files_present
            root = model_folder()
            for repo, files in SAM_AUDIO_FILES.items():
                key = SUPPORTED_MODELS[repo]['model_key']
                folder = root / folder_name(repo)
                self._models[key] = ModelInfo(
                    id=key,
                    name='SAM Audio — small',
                    model_type=ModelType.MUSIC,
                    source=ModelSource.HUGGINGFACE,
                    description="SAM Audio (Meta, Segment Anything Audio): separates the source a "
                                "text query names (« piano », « drums », « string ensemble »…), one "
                                "pass per source — beyond the fixed stems of Demucs. SAM License "
                                "(code and weights), gated repository.",
                    description_short="Stems by text query: one track per instrument named",
                    platform_ref=hf_platform_ref(repo),
                    # Pic MESURÉ le 2026-11-13 (RTX 4090, `max_memory_allocated`, « Keep Hope »,
                    # 223 s, quatre sources) : 11,49 Go dont 5,56 de poids — par tranches de 20 s
                    # (`sam_audio_backend.CHUNK_SECONDS`), il ne croît pas avec la durée.
                    vram_gb=11.5,
                    format='pt',
                    is_downloaded=declared_files_present(root, files),
                    extra_info={'path': str(folder),
                                'size_bytes': sum(f['size'] for f in files),
                                'install_dir': str(root),
                                'declared_files': files,
                                'license': 'SAM License'},
                    capabilities={'task': 'audio-source-separation', 'modalities': ['audio'],
                                  'inputs_required': ['work_audio'], 'stems': list(DEFAULT_STEMS),
                                  'stems_by_query': True},
                    composition={'runtime': {'engine': 'sam_audio'},
                                 'components': [{'role': 'model', 'pattern': '*/checkpoint.pt',
                                                 'format': 'pt'}]},
                )
        except Exception as e:
            self.discovery_errors.append(f'audio-source-separation (SAM Audio): {e}')

    def _discover_score_reading_models(self):
        """Lecture optique de partition, une page imprimée → son MusicXML (task=image-to-score,
        2026-11-06) — la partition scannée du Reader, tirée par tâche par le sélecteur commun.

        Patron de `_discover_midi_extraction_models` : backend COMMUN, fichiers DÉCLARÉS à côté du
        moteur (`copisteria_backend.COPISTERIA_FILES`, Hub à un commit) — la ligne existe même
        absente, installable et désinstallable par le pilote `files`. Le code de la librairie vient
        de la route `library` vendorisée (`manifests/libraries/copisteria.json`)."""
        try:
            from wama.common.backends.copisteria_backend import (
                COPISTERIA_FILES, HF_REPO, MODEL_KEY, model_folder,
            )
            from wama.model_manager.services.model_installer import declared_files_present
            root = model_folder()
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='copisteria (copista-28m)',
                model_type=ModelType.MUSIC,
                source=ModelSource.HUGGINGFACE,
                description="copisteria (KobiMusic, 2026): a PRINTED score page (scan, photo, PDF) "
                            "→ its MusicXML — a 28.7 M-parameter symbol detector, corrected by a "
                            "2 M evidence model. Does not write the lyrics; handwriting is not "
                            "read. Apache-2.0 code and weights.",
                description_short="Printed score reading → MusicXML",
                platform_ref=hf_platform_ref(HF_REPO),
                # Pic MESURÉ le 2026-11-07 (RTX 4090, `max_memory_allocated`) : 0,3 Go sur une gamme,
                # 0,68 Go sur une page dense de six systèmes (145 notes) ; arrondi au-dessus.
                vram_gb=1.0,
                format='pt',
                is_downloaded=declared_files_present(root, COPISTERIA_FILES),
                extra_info={'path': str(root),
                            'size_bytes': sum(f['size'] for f in COPISTERIA_FILES),
                            'install_dir': str(root),
                            'declared_files': COPISTERIA_FILES,
                            'license': 'apache-2.0'},
                capabilities={'task': 'image-to-score', 'modalities': ['image', 'document'],
                              'inputs_required': ['work_file']},
                composition={'runtime': {'engine': 'copisteria'},
                             'components': [{'role': 'model', 'pattern': '*.pt',
                                             'format': 'pt'}]},
            )
        except Exception as e:
            self.discovery_errors.append(f'image-to-score: {e}')

    def _discover_image_to_3d_models(self):
        """Reconstruction image → objet 3D (task=image-to-3d) — ROADMAP §17ter trou 4.

        Même patron que `_discover_depth_models` : une entrée CONNUE par ligne, scan disque pour
        `is_downloaded`, aucune app importée (le consommateur est la fonction studio
        `studio.image_to_3d`, substrat — pas une app de file). TripoSR (Stability + Tripo, MIT),
        retenu le 2026-09-13 parce que SEUL sans extension CUDA à compiler ; TRELLIS.2 (Microsoft,
        MIT) le 2026-12-30, la route sachant désormais les construire. En ajouter un = une ligne
        ModelInfo ici + un backend qui déclare son moteur.
        """
        try:
            from wama.common.backends.image_to_3d_backend import (
                FOREGROUND_RATIO, MODEL_DIR, RESOLUTION, TRIPOSR_FILES)
            from wama.model_manager.services.model_installer import declared_files_present
            root = MODEL_DIR
            self._models['huggingface:triposr'] = ModelInfo(
                id='huggingface:triposr',
                name='TripoSR',
                model_type=ModelType.VISION,
                source=ModelSource.HUGGINGFACE,
                description='Single-image → textured 3D mesh reconstruction (LRM, ~0.5 s per object '
                            'on GPU), MIT. ⚠ A PLAUSIBLE reconstruction, not a metric one: hidden '
                            'faces are hallucinated (§17ter) — simulation props, never a measure.',
                platform_ref='huggingface:stabilityai/TripoSR',
                # Moteur : le code TripoSR vendorisé (`common/backends/vendor/triposr`, comme
                # MuseTalk/CodeFormer) — la moitié backend est `TripoSRBackend.ENGINE`.
                composition={'runtime': {'engine': 'triposr'},
                             'components': [{'repo': 'https://github.com/VAST-AI-Research/TripoSR',
                                             'role': 'code', 'pin': '107cefdc'}]},
                vram_gb=6.0,
                # Fichiers DÉCLARÉS (2026-10-16) : installables et désinstallables par le pilote
                # `files` — le backend les tirait lui-même au premier chargement.
                is_downloaded=declared_files_present(root, TRIPOSR_FILES),
                extra_info={'install_dir': str(root), 'declared_files': TRIPOSR_FILES,
                            'size_bytes': sum(f['size'] for f in TRIPOSR_FILES)},
                capabilities={'task': 'image-to-3d', 'modalities': ['image'],
                              'inputs_required': ['work_image'],
                              # Les réglages qu'il LIT (`param_schema.cap_from`, mode `reads`).
                              'params': ['resolution', 'foreground_ratio'],
                              'recommended_foreground_ratio': FOREGROUND_RATIO,
                              'recommended_mesh_resolution': RESOLUTION, 'max_mesh_resolution': 512,
                              # Déclaré en MÉTADONNÉE, pas en mémoire humaine (§17ter) :
                              'reconstruction': 'plausible'},
            )
            from wama.common.backends import pixal3d_backend, trellis2_backend
            # La ligne PORTE son moteur (ROUTE §10.3) : le module donne ses fichiers et ses bornes, jamais sa classe.
            for module, name, engine, vram, files, code, pin, said in (
                (trellis2_backend, 'TRELLIS.2', 'trellis2', 14.0, trellis2_backend.TRELLIS2_FILES, 'microsoft/TRELLIS.2', '75fbf018',
                 'Single cut-out photo → 3D object with physically based materials (4B flow transformers, sparse '
                 'voxels), MIT.'),
                (pixal3d_backend, 'Pixal3D', 'pixal3d', 18.0, pixal3d_backend.PIXAL3D_FILES, 'TencentARC/Pixal3D', 'f7cf3842',
                 'Single cut-out photo → 3D object with physically based materials, each voxel reading the pixel it '
                 'projects onto (built on TRELLIS.2), MIT.'),
            ):
                self._models[module.MODEL_KEY] = ModelInfo(
                    id=module.MODEL_KEY,
                    name=name,
                    model_type=ModelType.VISION,
                    source=ModelSource.HUGGINGFACE,
                    description=said + ' Its texture is baked by nvdiffrast (NVIDIA licence: research and evaluation '
                                       'only). ⚠ A PLAUSIBLE reconstruction, not a metric one: hidden faces are '
                                       'hallucinated (§17ter).',
                    platform_ref=f'huggingface:{module.HF_REPO}',
                    composition={'runtime': {'engine': engine},
                                 'components': [{'repo': f'https://github.com/{code}', 'role': 'code', 'pin': pin}]},
                    vram_gb=vram,
                    is_downloaded=declared_files_present(module.MODEL_DIR, files),
                    extra_info={'install_dir': str(module.MODEL_DIR), 'declared_files': files,
                                'size_bytes': sum(f['size'] for f in files)},
                    capabilities={'task': 'image-to-3d', 'modalities': ['image'],
                                  'inputs_required': ['work_image'],
                                  'params': ['resolution', 'seed'],
                                  'recommended_mesh_resolution': module.RESOLUTION,
                                  'min_mesh_resolution': min(module.PIPELINES),
                                  'max_mesh_resolution': max(module.PIPELINES),
                                  'reconstruction': 'plausible'},
                )
        except Exception as e:
            self.discovery_errors.append(f'image-to-3d: {e}')

    def _discover_rigging_models(self):
        """Squelette d'un objet 3D (task=rigging, 2026-12-30) — même patron que les autres tâches 3D : une entrée connue
        par ligne, consommée par la fonction `studio.add_skeleton`."""
        try:
            from wama.common.backends.skintokens_backend import (
                CODE_COMMIT, HF_REPO, MODEL_DIR, MODEL_KEY, SKINTOKENS_FILES)
            from wama.model_manager.services.model_installer import declared_files_present
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='SkinTokens',
                model_type=ModelType.VISION,
                source=ModelSource.HUGGINGFACE,
                description='Static 3D object → the same object with a skeleton and skinning weights (characters, animals, '
                            'creatures): an autoregressive transformer that writes the bones, then each bone\'s hold on the '
                            'skin. MIT.',
                platform_ref=f'huggingface:{HF_REPO}',
                composition={'runtime': {'engine': 'skintokens'},
                             'components': [{'repo': 'https://github.com/VAST-AI-Research/SkinTokens', 'role': 'code',
                                             'pin': CODE_COMMIT[:8]}]},
                vram_gb=4.0,
                is_downloaded=declared_files_present(MODEL_DIR, SKINTOKENS_FILES),
                extra_info={'install_dir': str(MODEL_DIR), 'declared_files': SKINTOKENS_FILES,
                            'size_bytes': sum(f['size'] for f in SKINTOKENS_FILES)},
                capabilities={'task': 'rigging', 'modalities': ['3d'], 'inputs_required': ['work_object3d'],
                              'params': ['seed']},
            )
        except Exception as e:
            self.discovery_errors.append(f'rigging: {e}')

    def _discover_place_reconstruction_models(self):
        """Lieu 3D d'après photos (task=place-reconstruction, 2026-12-30) — même patron que les autres tâches 3D : une entrée
        connue par ligne, consommée par la fonction `studio.photos_to_place`."""
        try:
            from wama.common.backends.mapanything_backend import (
                CODE_COMMIT, HF_REPO, MAPANYTHING_FILES, MODEL_DIR, MODEL_KEY)
            from wama.model_manager.services.model_installer import declared_files_present
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='MapAnything (Apache)',
                model_type=ModelType.VISION,
                source=ModelSource.HUGGINGFACE,
                description='Photos of a place → its 3D shape in metres and where each camera stood, in one pass (feed-forward '
                            'metric reconstruction). Nothing is invented: what no photo shows stays empty. Apache-2.0 weights.',
                platform_ref=f'huggingface:{HF_REPO}',
                composition={'runtime': {'engine': 'mapanything'},
                             'components': [{'repo': 'https://github.com/facebookresearch/map-anything', 'role': 'code',
                                             'pin': CODE_COMMIT[:8]}]},
                vram_gb=16.5,
                is_downloaded=declared_files_present(MODEL_DIR, MAPANYTHING_FILES),
                extra_info={'install_dir': str(MODEL_DIR), 'declared_files': MAPANYTHING_FILES,
                            'size_bytes': sum(f['size'] for f in MAPANYTHING_FILES)},
                capabilities={'task': 'place-reconstruction', 'modalities': ['image'], 'inputs_required': ['work_image'],
                              'params': [], 'reconstruction': 'metric'},
            )
        except Exception as e:
            self.discovery_errors.append(f'place-reconstruction: {e}')

    def _discover_character_creation_models(self):
        """Création de personnage 3D (task=character-creation, 2026-12-26) — MakeHuman, des ÉLÉMENTS (peaux,
        vêtements, formes du visage) que le moteur `mpfb` assemble selon des réglages. Même patron que
        Demucs : backend commun, ligne rangée sous la source de ses fichiers DÉCLARÉS, présente même
        absente du disque, installable et désinstallable par le pilote `files`."""
        try:
            from wama.common.backends.mpfb_backend import MAKEHUMAN_FILES, MODEL_KEY, model_folder
            from wama.common.utils.model_keys import split_key
            from wama.model_manager.services.model_installer import declared_files_present
            root = model_folder()
            self._models[MODEL_KEY] = ModelInfo(
                id=MODEL_KEY,
                name='MakeHuman',
                model_type=ModelType.VISION,
                source=ModelSource(split_key(MODEL_KEY)[0]),   # la clé dit la source
                description="Parametric 3D characters (MakeHuman community elements, CC0; TalkingHead "
                            "skeleton, MIT): body, expressive face with visemes and ARKit shapes, clothes "
                            "and rig, assembled from settings — not a learned model, no GPU. Always an "
                            "adult, always dressed. Output: a GLB the avatar engine can animate.",
                description_short="3D characters from settings (body, face, clothes, rig)",
                platform_ref='github:makehumancommunity/mpfb2',
                composition={'runtime': {'engine': 'mpfb'}},
                vram_gb=0.0,
                format='zip',
                is_downloaded=declared_files_present(root, MAKEHUMAN_FILES),
                extra_info={'install_dir': str(root), 'declared_files': MAKEHUMAN_FILES,
                            'size_bytes': sum(f['size'] for f in MAKEHUMAN_FILES),
                            'license': 'cc0-1.0'},
                # `params` : les réglages qu'il LIT — ce qui n'est pas réglé est tiré de la graine.
                # `inputs_required` vide est une DÉCLARATION (« il part de rien »), pas un oubli : c'est
                # elle qui dit, dans une app dont un autre modèle part d'une photo, que l'entrée est
                # facultative (`app_registry.app_input_ports`, 2026-12-28).
                capabilities={'task': 'character-creation', 'modalities': ['3d'], 'inputs_required': [],
                              'params': ['seed', 'gender', 'origin', 'age', 'height', 'weight', 'muscle',
                                         'hair', 'outfit']},
            )
        except Exception as e:
            self.discovery_errors.append(f'character-creation: {e}')

    def _discover_transcriber_models(self):
        """Discover the models the Transcriber DECLARES (`transcriber/utils/model_config.py`)."""
        try:
            from wama.transcriber.utils.model_config import (
                TRANSCRIBER_MODELS,
            )
            # Descriptions = SOURCE UNIQUE : les CLASSES backend (contrat BaseModelBackend,
            # attributs `description`/`description_long` — c'est ce que l'app AFFICHE via
            # get_backends_info/WamaModelHelp). Le catalogue en devient le MIROIR (R10).
            # La classe se RÉSOUT depuis le moteur que la DÉCLARATION d'app porte déjà
            # (`engine` / `composition.runtime.engine`) — plus d'import par chemin ni de
            # correspondance par préfixe de nom (2026-09-07). Import CIBLÉ et tardif, sûr au sync.
            from wama.common.backends.manager import backend_for_engine

            for model_id, config in TRANSCRIBER_MODELS.items():
                platform_ref = config.get('platform_ref') or ''
                repo_id = hf_repo(platform_ref)
                size_gb = config.get('size_gb', 0.5)
                vram_gb = config.get('vram_gb', size_gb)

                # Descriptions : COURT + LONG séparés, depuis la classe backend (= ce qui
                # s'affiche). Qwen = 2 modèles pour UN moteur → le COURT par-modèle vient de
                # la config (différencie 0.6B/1.7B), le LONG (paragraphe moteur) de la classe.
                _moteur = (config.get('engine')
                           or ((config.get('composition') or {}).get('runtime') or {}).get('engine')
                           or '')
                _cls = backend_for_engine(_moteur, model_id)   # None = description de repli
                description_short = (config.get('description')
                                     or getattr(_cls, 'description', '') or model_id)
                description_long = getattr(_cls, 'description_long', '') or description_short

                # Dossier, nom, format : DÉCLARÉS par le modèle (2026-12-03) — cinq branches sur le
                # préfixe de son nom ou sur son moteur jusque-là. `install_dir` (2026-09-28) est ce
                # que `spec_for_catalog_row` exige pour le geste « Installer ».
                folder = Path(config['dir'])
                is_downloaded = _check_hf_model_downloaded(
                    folder, repo_id, weights_required=config.get('weights_required', True))
                name = config.get('name') or repo_id.split('/')[-1]
                fmt = config.get('format') or 'safetensors'
                weights_path = config.get('weights_path')
                extra = {'path': (str(folder) if weights_path is None
                                  else str(weights_path) if is_downloaded else ''),
                         'install_dir': str(folder), **(config.get('extra_info') or {})}

                # Capacités CANONIQUES — LUES sur `_cls` (lot 4b, 2026-08-20), la même classe
                # backend qui sert déjà de « SOURCE UNIQUE » aux descriptions 60 lignes plus haut.
                # Elles étaient ÉCRITES EN DUR ici, sous un avertissement « ⚠️ DOIVENT rester
                # alignées sur les attributs de classe backend » : un commentaire qui demandait à
                # l'humain de tenir à la main ce que le code avait déjà sous la main. Le même
                # bloc lisait la classe pour le texte affiché et l'ignorait pour les capacités.
                # Sémantique INCHANGÉE : `supports_diarization` = diarisation NATIVE (vibevoice
                # seul) ; whisper/qwen restent False, l'app fournissant pyannote en
                # post-traitement. hotwords : les 3 l'exposent (whisper = param NATIF
                # faster-whisper). languages ['*'] = multilingue.
                # `task`/`modalities`/`inputs_required` = tronc commun (2026-07-31) : un ASR
                # consomme la piste audio du média de travail, jamais un prompt.
                caps = {'languages': ['*'],
                        'supports_timestamps': _cls.supports_timestamps,
                        'supports_hotwords': _cls.supports_hotwords,
                        'supports_diarization': _cls.supports_diarization,
                        'task': 'transcription', 'modalities': ['audio'],
                        'inputs_required': ['work_audio']}
                if config.get('languages') and isinstance(config['languages'], (list, tuple)):
                    # Langues DÉCLARÉES par l'app (NeMo : les 25 européennes de la carte) — la
                    # sélection automatique filtre par elles ; « * » les aurait dits universels.
                    caps['languages'] = list(config['languages'])
                # Sa TÂCHE, quand ce n'est pas la transcription (diarisation : QUI parle et QUAND ;
                # alignement : l'heure des mots d'un texte donné) : ni l'une ni l'autre ne produit de
                # texte — déclarées « transcription », elles remonteraient dans les sélecteurs d'ASR.
                # C'est par sa tâche et ses langues que l'appelant la choisit (`select_model`) ;
                # modalités et entrées : celles que la tâche implique (`TASK_DEFAULT_INPUTS`).
                if config.get('type') != 'speech-to-text':
                    from wama.model_manager.models import default_inputs_for
                    caps.update({'task': config['type'], **default_inputs_for(config['type'])})

                self._models[f"transcriber:{model_id}"] = ModelInfo(
                    id=f"transcriber:{model_id}",
                    name=name,
                    model_type=ModelType.SPEECH,
                    source=ModelSource.WAMA_TRANSCRIBER,
                    description=description_long,
                    description_short=description_short,
                    platform_ref=platform_ref or None,
                    vram_gb=vram_gb,
                    is_downloaded=is_downloaded,
                    backend_ref='transcriber',
                    format=fmt,
                    can_convert_to=[],
                    extra_info=extra,
                    capabilities=caps,
                    # Anatomie DÉCLARÉE par l'app (composants + moteur) — c'est elle que
                    # `check_model_layout` consomme pour ne pas compter les dépôts de poids
                    # comme étrangers, et le manifeste de modèle pour son `requires`.
                    composition=config.get('composition', {}) or {},
                )
                logger.debug(f"[ModelRegistry] Transcriber {model_id}: downloaded={is_downloaded}")

        except ImportError as e:
            logger.debug(f"Could not import Transcriber models: {e}")

    def _discover_synthesizer_models(self):
        """Discover Synthesizer app models (Coqui, Bark, Higgs Audio, Kokoro)."""
        try:
            from django.conf import settings
            # Descriptions = source unique dans le model_config de l'app (R9) — plus de hardcode ici.
            # Même règle pour la provenance : `platform_ref` est DÉCLARÉ par SYNTHESIZER_MODELS,
            # plus aucun dépôt écrit en dur dans cette découverte.
            from wama.synthesizer.utils.model_config import (
                REGISTRY_MODEL_DESCRIPTIONS as _SYNTH_DESC,
                SYNTHESIZER_MODELS as _SYNTH_MODELS,
            )

            def _synth_ref(key):
                return _SYNTH_MODELS.get(key, {}).get('platform_ref') or None

            def _synth_languages(key):
                """Langues DÉCLARÉES par l'app, plus jamais réécrites ici (2026-08-29).

                Les 4 listes vivaient en dur dans cette découverte alors que
                `SYNTHESIZER_MODELS[*]['languages']` en portait déjà une copie — et les deux
                avaient divergé sur 2 moteurs (bark : `nl`/`cs` ici absents, `hi` là-bas absent ;
                coqui-xtts : `hi`). Seule celle d'ici atteignait le catalogue : l'autre était
                fausse SANS CONSOMMATEUR pour s'en apercevoir. Même geste que `platform_ref` — le
                registre DÉCOUVRE, il ne redéclare pas.
                """
                return list(_SYNTH_MODELS.get(key, {}).get('languages') or [])

            # Les FLAGS de capacité viennent du MOTEUR (lot 4, 2026-08-20) : c'est lui qui sait
            # ce qu'il sait faire. Ils étaient écrits ici À SA PLACE, en dur, alors qu'aucun
            # backend TTS ne pouvait les déclarer (le contrat commun ne portait pas de
            # `supports_*` avant le lot 1). Import TOLÉRANT + trace explicite : sans les
            # classes on ne peut PAS deviner les capacités, et une absence silencieuse de
            # `supports_cloning` ferait disparaître les voix clonées de l'UI (voice_options
            # filtre dessus) — panne invisible, donc on la rend bruyante.
            # Coût nul : ces 4 modules n'importent rien de lourd (torch/TTS sont paresseux).
            # Le MODÈLE (déclaration d'app, `SYNTHESIZER_MODELS[*]['engine']`) porte son
            # moteur ; la classe s'en DÉRIVE (2026-09-07) — plus de table de classes importées
            # par chemin. Import CIBLÉ et tardif, coût nul (torch/TTS restent paresseux).
            from wama.common.backends.manager import backend_for_engine

            def _tts_backend_class(engine_key):
                moteur = (_SYNTH_MODELS.get(engine_key) or {}).get('engine')
                cls = backend_for_engine(moteur, engine_key) if moteur else None
                if cls is None:
                    logger.error("[ModelRegistry] backend TTS non résolu pour %s (moteur %r) — "
                                 "capacités de clonage/horodatage ABSENTES du catalogue ce cycle",
                                 engine_key, moteur)
                return cls

            def _tts_caps(engine_key=None, **caps):
                """Complète les capacités d'un moteur TTS avec le tronc CANONIQUE.

                `supports_cloning` était déjà déclaré par les 4 moteurs, mais dans un
                vocabulaire propre à l'app : rien ne le reliait à l'appariement
                entrée↔modèle. C'est exactement `inputs_optional: ['reference_voice']`
                (INPUT_MODEL_MATCHING.md) — une voix de référence ACCEPTÉE, jamais exigée
                (sans elle le moteur parle avec sa voix par défaut).

                `engine_key` → la classe de backend dont on LIT les flags. On ne pose que
                ce qui est significatif : `supports_cloning` toujours (le catalogue le porte
                déjà, en True comme en False, et l'UI filtre dessus), les autres seulement
                s'ils sont vrais — sinon on noierait chaque modèle sous des False sans objet.
                """
                cls = _tts_backend_class(engine_key)
                if cls is not None:
                    # `supports_cloning` (+ `reference_voice`) : par la RÈGLE COMMUNE
                    # `apply_engine_flags`, en fin de fonction — la même que la synchro
                    # applique aux lignes prospectées. Un `setdefault` vivait ici : il
                    # laissait une valeur déjà écrite contredire le moteur (2026-09-12).
                    if cls.supports_timestamps:
                        caps.setdefault('supports_timestamps', True)
                        if cls.timestamp_languages:
                            caps.setdefault('timestamp_languages', list(cls.timestamp_languages))
                    # Repli de langue : posé seulement s'il existe (cf. vocabulaire commun).
                    if getattr(cls, 'fallback_languages', None):
                        caps.setdefault('fallback_languages', list(cls.fallback_languages))
                caps.setdefault('task', 'text-to-speech')
                # Modalités et entrées : celles que la tâche implique (`TASK_DEFAULT_INPUTS` — le
                # texte à DIRE est un CONTENU, `work_text`, saisi ou versé sous le même port :
                # décision de Fabien, 2026-11-26, `INPUT_MODEL_MATCHING §6.13`). Une seule
                # déclaration, que lisent aussi les moteurs installés hors de l'app.
                from wama.model_manager.models import default_inputs_for
                for implied, value in default_inputs_for(caps['task']).items():
                    caps.setdefault(implied, value)
                if cls is not None:
                    # Le moteur fait autorité sur ce qu'il DÉCLARE (règle commune, une seule
                    # pour la découverte ET la synchro des lignes prospectées).
                    from wama.common.utils.model_capabilities import apply_engine_flags
                    return apply_engine_flags(caps, cls)
                # Sans classe résolue, le manifeste est la seule connaissance : on ne conteste
                # rien, on complète seulement l'entrée optionnelle qu'un clonage annoncé implique.
                if caps.get('supports_cloning'):
                    caps.setdefault('inputs_optional', ['reference_voice'])
                return caps

            def _tts_composition(engine_key):
                """`composition` d'un modèle TTS — ses COMPOSANTS et le moteur qui les exécute.

                Lu sur `SYNTHESIZER_MODELS[*]['engine']`, la déclaration d'app qui porte déjà
                cette information (`coqui`, `bark`, `higgs`, `kokoro`) et que `ENGINE_BACKENDS`
                consomme pour instancier la classe. On ne la RECOPIE pas : un 5ᵉ lieu de
                déclaration serait précisément la maladie que la route F4b soigne.

                Motif (2026-09-01) : les 3 modèles TTS installés par la prospection portaient un
                `runtime.engine` (venu de leur manifeste) là où les 4 déclarés par l'app n'en
                avaient aucun — le dispatch par `runtime.engine` ne pouvait donc pas être la
                règle générale. Il l'est à partir d'ici.

                ⚠ Ne rendait QUE le `runtime` jusqu'au 2026-09-19 : les COMPOSANTS déclarés par
                l'app (`SYNTHESIZER_MODELS[*]['composition']`, posés le même jour) restaient au
                seuil. C'est le même trou que côté imager — une déclaration que personne ne
                transporte ne décide de rien. Le moteur reste dérivé de `['engine']` ; on ne le
                recopie pas dans la composition de l'app.
                """
                config = _SYNTH_MODELS.get(engine_key) or {}
                compo = dict(config.get('composition') or {})
                moteur = config.get('engine')
                if moteur:
                    compo['runtime'] = {**(compo.get('runtime') or {}), 'engine': moteur}
                return compo

            # Get speech models directory
            speech_dir = settings.MODEL_PATHS.get('speech', {}).get('root')
            if not speech_dir:
                speech_dir = getattr(settings, 'AI_MODELS_DIR', Path('.')) / 'models' / 'speech'
            speech_dir = Path(speech_dir)

            # Coqui XTTS v2 : ses fichiers DÉCLARÉS (2026-11-02), que la route installe et que le
            # moteur lit par dossier — la présence se devinait jusque-là parmi trois emplacements,
            # et le fichier venait de la librairie, au premier usage.
            from wama.common.backends.coqui_backend import (
                COQUI_FILES, coqui_folder, coqui_installed, coqui_model_dir,
            )
            coqui_files = COQUI_FILES['coqui-xtts']
            coqui_downloaded = coqui_installed('coqui-xtts')
            coqui_format = 'pth'
            coqui_model_path = (coqui_model_dir('coqui-xtts') / 'model.pth'
                                if coqui_downloaded else None)

            self._models["synthesizer:coqui-xtts"] = ModelInfo(
                id="synthesizer:coqui-xtts",
                name="Coqui XTTS v2",
                model_type=ModelType.SPEECH,
                source=ModelSource.WAMA_SYNTHESIZER,
                description=_SYNTH_DESC.get('coqui-xtts', {}).get('long', ''),
                description_short=_SYNTH_DESC.get('coqui-xtts', {}).get('short', ''),
                platform_ref=_synth_ref('coqui-xtts'),
                vram_gb=2.0,
                ram_gb=4.0,
                is_downloaded=coqui_downloaded,
                backend_ref='synthesizer',
                format=coqui_format,
                # 'onnx' RETIRÉ (2026-08-31) : la route générique pt→ONNX exige un
                # `input_shape` que l'UI n'envoie jamais, et un pipeline TTS multi-composants
                # ne s'exporte pas d'un bloc — le bouton promettait un geste qui échouait
                # toujours. L'ONNX d'un TTS s'INSTALLE (export officiel), il ne se fabrique
                # pas ici.
                can_convert_to=['safetensors'],
                extra_info={'path': str(coqui_model_path) if coqui_model_path else '',
                            'install_dir': str(coqui_folder()), 'declared_files': coqui_files,
                            'size_bytes': sum(f['size'] for f in coqui_files)},
                capabilities=_tts_caps(
                    engine_key='coqui-xtts',   # clonage LU sur CoquiBackend
                    languages=_synth_languages('coqui-xtts'),
                ),
                composition=_tts_composition('coqui-xtts'),
            )

            # Bark TTS : ses trois fichiers DÉCLARÉS (2026-10-18), que la route installe — la
            # présence d'UN seul suffisait ici à le dire téléchargé.
            from wama.common.backends.bark_backend import BARK_FILES, bark_weights_dir
            from wama.model_manager.services.model_installer import declared_files_present
            bark_root = bark_weights_dir()
            bark_downloaded = declared_files_present(bark_root, BARK_FILES)
            bark_model_path = bark_root if bark_downloaded else None
            bark_format = 'pt'

            self._models["synthesizer:bark"] = ModelInfo(
                id="synthesizer:bark",
                name="Bark TTS",
                model_type=ModelType.SPEECH,
                source=ModelSource.WAMA_SYNTHESIZER,
                description=_SYNTH_DESC.get('bark', {}).get('long', ''),
                description_short=_SYNTH_DESC.get('bark', {}).get('short', ''),
                platform_ref=_synth_ref('bark'),
                vram_gb=4.0,
                ram_gb=8.0,
                is_downloaded=bark_downloaded,
                backend_ref='synthesizer',
                format=bark_format,
                # 'onnx' retiré — même raison que coqui ci-dessus (2026-08-31).
                can_convert_to=['safetensors'],
                extra_info={'path': str(bark_model_path) if bark_model_path else '',
                            'install_dir': str(bark_root), 'declared_files': BARK_FILES,
                            'size_bytes': sum(f['size'] for f in BARK_FILES)},
                capabilities=_tts_caps(
                    engine_key='bark',         # clonage LU sur BarkBackend
                    languages=_synth_languages('bark'),
                ),
                composition=_tts_composition('bark'),
            )

            # Check for Higgs Audio v2
            higgs_dir = settings.MODEL_PATHS.get('speech', {}).get('higgs', speech_dir / 'higgs')
            higgs_dir = Path(higgs_dir)
            higgs_downloaded = _check_hf_model_downloaded(
                higgs_dir, hf_repo(_synth_ref('higgs-audio')))

            self._models["synthesizer:higgs-audio"] = ModelInfo(
                id="synthesizer:higgs-audio",
                name="Higgs Audio v2",
                model_type=ModelType.SPEECH,
                source=ModelSource.WAMA_SYNTHESIZER,
                description=_SYNTH_DESC.get('higgs-audio', {}).get('long', ''),
                description_short=_SYNTH_DESC.get('higgs-audio', {}).get('short', ''),
                platform_ref=_synth_ref('higgs-audio'),
                vram_gb=24.0,
                ram_gb=8.0,
                is_downloaded=higgs_downloaded,
                backend_ref='synthesizer',
                format='safetensors',
                can_convert_to=[],
                extra_info={'path': str(higgs_dir)},
                capabilities=_tts_caps(
                    engine_key='higgs-audio',  # clonage LU sur HiggsAudioBackend
                    languages=_synth_languages('higgs-audio'),
                ),
                composition=_tts_composition('higgs-audio'),
            )

            # Check for Kokoro 82M
            kokoro_dir = settings.MODEL_PATHS.get('speech', {}).get('kokoro', speech_dir / 'kokoro')
            kokoro_dir = Path(kokoro_dir)
            kokoro_downloaded = _check_hf_model_downloaded(
                kokoro_dir, hf_repo(_synth_ref('kokoro')))

            self._models["synthesizer:kokoro"] = ModelInfo(
                id="synthesizer:kokoro",
                name="Kokoro 82M",
                model_type=ModelType.SPEECH,
                source=ModelSource.WAMA_SYNTHESIZER,
                description=_SYNTH_DESC.get('kokoro', {}).get('long', ''),
                description_short=_SYNTH_DESC.get('kokoro', {}).get('short', ''),
                platform_ref=_synth_ref('kokoro'),
                vram_gb=0.5,
                ram_gb=1.0,
                is_downloaded=kokoro_downloaded,
                backend_ref='synthesizer',
                format='pt',
                # ['safetensors'] (2026-08-31) : le .pth du snapshot se convertit (la vue
                # résout dossier → fichier de poids). L'ONNX, lui, ne se FABRIQUE pas ici :
                # il s'INSTALLE — onnx-community/Kokoro-82M-v1.0-ONNX via la prospection
                # (l'export local d'un KPipeline n'est pas un geste générique).
                can_convert_to=['safetensors'],
                extra_info={'path': str(kokoro_dir)},
                capabilities=_tts_caps(
                    engine_key='kokoro',       # clonage + HORODATAGE lus sur KokoroBackend
                    languages=_synth_languages('kokoro'),
                ),
                composition=_tts_composition('kokoro'),
            )

            logger.info(
                f"[ModelRegistry] Synthesizer: Coqui={coqui_downloaded}, "
                f"Bark={bark_downloaded}, Higgs={higgs_downloaded}, Kokoro={kokoro_downloaded}"
            )

        except Exception as e:
            logger.error(f"Could not discover Synthesizer models: {e}")
            import traceback
            logger.debug(traceback.format_exc())

    def _discover_enhancer_models(self):
        """Discover Enhancer app models (ONNX upscalers)."""
        try:
            from django.conf import settings
            # Descriptions = source unique dans le model_config de l'app (R9).
            from wama.enhancer.utils.model_config import REGISTRY_MODEL_DESCRIPTIONS as _ENH_DESC

            # ALIGNEMENT 18/08 (route : clés canoniques = catalogue, SPEC §356) : la clé était
            # frappée sur le STEM DU FICHIER (RealESR_Gx4_fp16) — un artefact : `_fp16` est le
            # FORMAT (champ dédié du registre), pas l'identité. On résout stem → id canonique
            # de l'app via ENHANCER_MODELS (id → file) ; repli stem pour un ONNX inconnu.
            from wama.enhancer.utils.model_config import ENHANCER_MODELS as _ENH_MODELS
            _stem_to_id = {Path(cfg.get('file', '')).stem: mid
                           for mid, cfg in _ENH_MODELS.items() if cfg.get('file')}

            from wama.model_manager.services.model_installer import declared_files_present

            def _onnx_row(model_name, onnx_file, size_mb, is_downloaded, install=None):
                # Capacités : tâche (débruitage IRCNN vs upscaling) + facteur d'échelle.
                _n = model_name.lower()
                _caps = {
                    'task': 'denoise' if 'ircnn' in _n else 'upscale',
                    'modalities': ['image', 'video'],
                    # Appariement entrée↔modèle (INPUT_MODEL_MATCHING.md) : un upscaler
                    # exige le fichier de travail. Sans cette clé, WamaInputMatch n'a rien
                    # à comparer et ne peut pas griser les moteurs incompatibles.
                    'inputs_required': ['work_file'],
                }
                if 'x4' in _n:
                    _caps['scale'] = 4
                elif 'x2' in _n:
                    _caps['scale'] = 2

                # These models are already in ONNX format
                self._models[f"enhancer:{model_name}"] = ModelInfo(
                    id=f"enhancer:{model_name}",
                    name=model_name,
                    model_type=ModelType.UPSCALING,
                    source=ModelSource.WAMA_ENHANCER,
                    # Descriptions déclarées dans enhancer/utils/model_config.py (R9,
                    # court/long séparés) ; repli générique si fichier ONNX inconnu.
                    description=_ENH_DESC.get(model_name, {}).get(
                        'long', f"ONNX upscaling model ({size_mb:.1f}MB)"),
                    description_short=_ENH_DESC.get(model_name, {}).get(
                        'short', f"ONNX upscaling model ({size_mb:.1f}MB)"),
                    vram_gb=round(size_mb / 500, 1),  # Estimate
                    vram_provenance='heuristic',
                    is_downloaded=is_downloaded,
                    extra_info={'path': str(onnx_file), 'size_mb': size_mb, **(install or {})},
                    backend_ref='enhancer',
                    format='onnx',
                    can_convert_to=[],  # Already optimal format
                    capabilities=_caps,
                )

            onnx_dir = settings.MODEL_PATHS.get('upscaling', {}).get('onnx')
            if onnx_dir:
                # Les modèles DÉCLARÉS par l'app, présents OU NON (2026-10-11) : un absent est une
                # ligne INSTALLABLE (ses fichiers et leur origine sont déclarés — pilote `files`),
                # plus un téléchargement au démarrage de `runserver`. Avant, un fichier absent
                # n'avait pas de ligne : rien à installer, rien à dire.
                declared_names = set()
                for model_id, cfg in _ENH_MODELS.items():
                    files = cfg.get('files') or []
                    if not cfg.get('file') or not files:
                        continue
                    declared_names.add(cfg['file'])
                    _onnx_row(model_id, Path(onnx_dir) / cfg['file'],
                              sum(f['size'] for f in files) / (1024 * 1024),
                              declared_files_present(onnx_dir, files),
                              {'install_dir': str(onnx_dir), 'declared_files': files})
                # Un ONNX posé à la main, que l'app ne déclare pas : catalogué tel qu'il est.
                if Path(onnx_dir).exists():
                    for onnx_file in Path(onnx_dir).glob('*.onnx'):
                        if onnx_file.name in declared_names:
                            continue
                        _onnx_row(_stem_to_id.get(onnx_file.stem, onnx_file.stem), onnx_file,
                                  onnx_file.stat().st_size / (1024 * 1024), True)
        except Exception as e:
            logger.debug(f"Could not discover Enhancer models: {e}")

        # ── Moteurs de restauration AUDIO (backends pip, hors fichiers) : déclarés au catalogue avec
        # leurs CAPACITÉS (params supportés) → l'UI s'adapte via WamaModelCaps, PAS de show_if hardcodé. ──
        _audio_engines = {
            'resemble': {
                'name': 'Resemble Enhance',
                'short': 'Diffusion restoration — denoising + bandwidth extension, best quality',
                'long': ('Resemble Enhance: a generative (diffusion) model that denoises AND restores '
                         'the high frequencies (audio super-resolution). Higher quality but slower; '
                         'the Mode / Strength / Quality (NFE) settings apply.'),
                'vram': 4.0,
                # Les NOMS des réglages que le moteur lit — ceux du schéma audio (`cap_from`
                # « reads »). `strength` → `denoising_strength` le 2026-10-28, quand le réglage a
                # pris le nom de sa colonne.
                'params': ['mode', 'denoising_strength', 'quality'],
                # Moteur PILOTE — meme graphie que `ResembleEnhanceBackend.ENGINE`.
                'engine': 'resemble-enhance',
            },
            'deepfilternet': {
                'name': 'DeepFilterNet 3',
                'short': 'Real-time denoising — fast, small footprint',
                'long': ('DeepFilterNet 3: real-time discriminative denoising (48 kHz), very fast and '
                         'light, no bandwidth extension. Recommended to preprocess before '
                         'transcription; the Mode / Strength / Quality settings do not apply.'),
                'vram': 1.0,
                'params': [],
                'engine': 'deepfilternet',   # cf. `DeepFilterNetBackend.ENGINE`
            },
        }
        # Leurs fichiers sont DÉCLARÉS à côté des moteurs (2026-11-02 — DeepFilterNet 3, puis Resemble
        # Enhance) : chaque ligne est présente, mesurée, ou INSTALLABLE par le pilote `files`, comme
        # Phonon. Avant, `is_downloaded=True` était écrit : les deux moteurs tiraient leurs poids
        # eux-mêmes au premier usage.
        from wama.common.backends.audio_enhancer_files import (
            engine_files, engine_folder, engine_installed,
        )
        for _eng_id, _eng in _audio_engines.items():
            _key = f'enhancer:{_eng_id}'
            _files = engine_files(_key)
            self._models[_key] = ModelInfo(
                id=_key,
                name=_eng['name'],
                model_type=ModelType.SPEECH,
                source=ModelSource.WAMA_ENHANCER,
                description=_eng['long'],
                description_short=_eng['short'],
                vram_gb=_eng['vram'],
                is_downloaded=engine_installed(_key),
                extra_info={'install_dir': str(engine_folder(_key)), 'declared_files': _files,
                            'size_bytes': sum(f['size'] for f in _files)},
                backend_ref='enhancer',
                # Lien modele<->moteur, LU dans la declaration `_audio_engines`.
                composition={'runtime': {'engine': _eng['engine']}},
                # kebab-case comme tout le vocabulaire (ModelTask) : 'audio_enhance' etait la
                # seule valeur en snake_case, donc hors taxonomie declaree.
                capabilities={'task': 'audio-enhance', 'modalities': ['audio'], 'params': _eng['params'],
                              # Moteurs AUDIO : c'est ce qui les distingue des upscalers
                              # image/vidéo de la même app (eux exigent 'work_file').
                              'inputs_required': ['work_audio']},
            )

    def _discover_composer_models(self):
        """Discover Composer app models (MusicGen + AudioGen)."""
        try:
            from wama.composer.utils.model_config import COMPOSER_MODELS, MUSICGEN_DIR, AUDIOGEN_DIR
            from wama.common.utils.model_capabilities import duration_caps_from_declaration
            from wama.model_manager.models import add_flagged_inputs

            for model_id, config in COMPOSER_MODELS.items():
                cache_dir = config['cache_dir']
                platform_ref = config['platform_ref']
                is_downloaded = _check_hf_model_downloaded(cache_dir, hf_repo(platform_ref))

                model_info = ModelInfo(
                    id=model_id,
                    name=config['description'],
                    model_type=ModelType.MUSIC,
                    source=ModelSource.WAMA_COMPOSER,
                    # Deux champs SÉPARÉS (format transcriber) : court sous le select,
                    # long autonome en overlay ⓘ (cf. model_config 'description_long').
                    description=config.get('description_long') or config['description'],
                    description_short=config['description'],
                    platform_ref=platform_ref,
                    vram_gb=config['vram_gb'],
                    is_downloaded=is_downloaded,
                    extra_info={
                        'type': config['type'],
                        'max_duration': config['max_duration'],
                        'sample_rate': config['sample_rate'],
                        # Emplacement d'installation DÉCLARÉ par l'app (2026-08-27) : c'est
                        # lui qui rend un modèle du catalogue INSTALLABLE explicitement
                        # (spec_for_catalog_row) — sans lui, seul le téléchargement au
                        # premier usage existe (musicgen-melody « Not downloaded » sans
                        # bouton, constaté par Fabien).
                        'install_dir': str(config['cache_dir']),
                    },
                    # Capacités CANONIQUES (tronc commun, cf. common/utils/model_capabilities.py) :
                    #   modalities = sortie audio ; task dérivé du type (music vs sfx) ;
                    #   languages=['en'] car l'encodeur texte AudioCraft (T5) est anglais → lang_routing
                    #   traduit FR→EN en entrée (fait établi, pas une invention).
                    #   inputs_optional : appariement card↔modèles (INPUT_MODEL_MATCHING.md), déclaré.
                    # Ce que le MOTEUR déclare (la température, 2026-10-21) : la règle commune
                    # `apply_engine_flags`, celle des voix et des lignes prospectées.
                    # Un modèle qui chante prend des PAROLES (`add_flagged_inputs`, 2026-12-01).
                    capabilities=_engine_flags(config, model_id, add_flagged_inputs({
                        'modalities': ['audio'],
                        'task': 'text-to-music' if config.get('type') == 'music' else 'text-to-audio',
                        'languages': ['en'],
                        # Requis pour TOUS (AudioCraft part d'une description textuelle) ;
                        # la mélodie n'est OPTIONNELLE que pour melody — c'est cette
                        # distinction requis/optionnel que l'appariement exploite.
                        'inputs_required': ['prompt'],
                        # Un fichier de travail OPTIONNEL : déclaré par le modèle qui en prend un.
                        **({'inputs_optional': list(config['inputs_optional'])}
                           if config.get('inputs_optional') else {}),
                        # Le modèle chante-t-il ? DÉCLARÉ par l'app pour chacun (2026-11-05).
                        'supports_vocals': bool(config.get('supports_vocals')),
                        # Durée maximale d'une sortie — lue par l'écran (`cap_from` du réglage
                        # Durée) et par la tâche, depuis la même déclaration.
                        **duration_caps_from_declaration(config),
                    })),
                    # Anatomie DÉCLARÉE par l'app (`COMPOSER_MODELS[*]['composition']`) : la forme
                    # AUDIOCRAFT (`state_dict.bin` + `compression_state_dict.bin`), seule chargée,
                    # là où les dépôts `facebook/musicgen-*` portent aussi la forme transformers.
                    # Sans cette ligne, la déclaration ne quittait pas l'app — `minimax-music3`
                    # n'avait la sienne que parce qu'elle vient de son MANIFESTE, pas d'ici.
                    composition=config.get('composition') or {},
                )
                # Clé de registre = `{source}:{id}` (convention des 7 autres apps) → devient model_key
                # en base. Sans le préfixe, `_resolve_model` (pilier traduction) ne retrouve pas les
                # capacités et retombe en repli type ['en']. Cf. REMOVAL_LEDGER F4.
                self._models[f"composer:{model_id}"] = model_info

        except Exception as e:
            logger.debug(f"Could not discover Composer models: {e}")

    def _discover_installed_hf_snapshots(self):
        """
        Balayage GÉNÉRIQUE des snapshots HuggingFace installés dans l'arborescence canonique
        (`AI-models/models/<categorie>/<famille>/models--org--nom/`) — le filet qui referme le
        trou « téléchargé mais jamais catalogué » (vécu 2026-08-26 : MiniMax-Music3, 54 Go
        installés par `install_from_spec`, invisibles au catalogue parce que la découverte est
        déclarative par app et qu'aucune app ne le déclarait).

        Règles :
          • DÉDUP par DÉPÔT (`platform_ref`) : un dépôt déjà déclaré par une app (composer, imager…) est
            IGNORÉ ici — l'entrée d'app porte backend, VRAM et capacités, elle fait autorité.
            Le balayage tourne donc EN DERNIER dans `discover_all_models`.
          • DÉDUP par EMPLACEMENT : un snapshot (ou une version GitHub) qu'une entrée déjà
            découverte DÉSIGNE — son `path` est ce dossier ou un fichier dedans —
            est à elle, même sous un autre nom de dépôt. Et rien d'autre : un dossier de famille
            déclaré dans `settings.MODEL_PATHS` dit OÙ ranger, pas QUI découvre. Jusqu'au
            2026-11-05 une famille déclarée était sautée entière (« elle appartient à son app ») ;
            mesuré ce jour-là, 29 de ses 31 snapshots étaient déjà portés par leur dépôt, et les
            deux autres — LocateAnything-3B (poids du PoC, famille déclarée pour son backend),
            BART (retiré du describer, famille restée) — étaient installés, invisibles du
            catalogue et indésinstallables. Un modèle que la route installerait dans une famille
            déclarée sans app pour le découvrir y serait tombé pareillement.
          • La catégorie du dossier doit être un `ModelType` valide, sinon le dossier est
            ignoré (un dossier inconnu n'invente pas de taxonomie).
          • Un snapshot avec blobs `*.incomplete`, ou SANS AUCUN POIDS (config seule, laissée
            par un chargement avorté — cas Qwen3-ASR, 2026-09-28), n'est PAS « téléchargé » :
            il est catalogué `is_downloaded=False` avec `extra_info['incomplete']=True`.
            Jugement commun : `prospector.installed_weights_complete`.
          • `backend_ref` reste vide : catalogué ≠ utilisable. L'entrée dit au model_manager
            que les poids existent (désinstallables, pesables) ; l'usage par une app reste
            conditionné à sa déclaration + un backend (chaîne d'intégration, étape séparée).
        """
        try:
            from wama.common.utils.model_locations import models_root
            root = models_root()
            if not root.exists():
                return
            deja_declares = {m.hf_repo for m in self._models.values() if m.hf_repo}
            # Un dépôt déclaré COMPOSANT d'un autre modèle (VAE, encodeur parent) n'est pas un
            # modèle : il se range à côté de son parent, qui le porte (2026-10-03).
            from wama.common.utils.model_locations import declared_component_repos
            deja_declares |= declared_component_repos()
            designated = self._designated_locations()
            for cat_dir in sorted(root.iterdir()):
                if not cat_dir.is_dir():
                    continue
                try:
                    mtype = ModelType(cat_dir.name)
                except ValueError:
                    continue
                for fam_dir in sorted(cat_dir.iterdir()):
                    if not fam_dir.is_dir():
                        continue
                    for snap in sorted(fam_dir.glob('models--*')):
                        if not snap.is_dir() or _designated(snap, designated):
                            continue
                        try:
                            self._snapshot_to_model(snap, mtype, fam_dir, deja_declares)
                        except Exception as e:
                            logger.debug(f"[hf_snapshots] {snap.name} illisible : {e}")
                    # Versions GITHUB (2026-10-07, pilote `github`) : la disposition est calquée
                    # sur celle de HF (`github--owner--repo/<tag>/` ↔ `models--org--nom/
                    # snapshots/<rév.>/`), le balayage aussi — même passe, mêmes règles
                    # (ce qu'une entrée désigne exclu, catégorie `ModelType`, faits seuls).
                    from wama.common.utils.model_locations import GITHUB_FOLDER_PREFIX
                    for repo_dir in sorted(fam_dir.glob(f'{GITHUB_FOLDER_PREFIX}*')):
                        if not repo_dir.is_dir():
                            continue
                        for release in sorted(d for d in repo_dir.iterdir() if d.is_dir()):
                            if _designated(release, designated):
                                continue
                            try:
                                self._github_release_to_model(release, repo_dir, mtype, fam_dir)
                            except Exception as e:
                                logger.debug(f"[hf_snapshots] {repo_dir.name}/{release.name} "
                                             f"illisible : {e}")
        except Exception as e:
            # Un balayage entier en échec = découverte INCOMPLÈTE : la réconciliation doit
            # le savoir (même règle que SAM3, cf. `discovery_errors`).
            self.discovery_errors.append(f"hf_snapshots : {type(e).__name__}: {e}")
            logger.warning(f"[hf_snapshots] balayage en échec : {e}")

    def _designated_locations(self) -> set:
        """Les emplacements que les entrées DÉJÀ découvertes déclarent (`designated_locations`)."""
        return designated_locations(self._models.values())

    def _snapshot_to_model(self, snap, mtype, fam_dir, deja_declares):
        """Fabrique l'entrée `ModelInfo` d'UN snapshot HF (sous-fonction du balayage générique)."""
        # `models--org--nom` : le séparateur est le DOUBLE tiret (convention huggingface_hub,
        # `repo_id.replace('/', '--')`) — les tirets simples des noms restent intacts.
        parts = snap.name[len('models--'):].split('--')
        if len(parts) < 2:
            return
        repo_id = f"{parts[0]}/{'--'.join(parts[1:])}"
        if repo_id in deja_declares:
            return

        blobs, snapshots = snap / 'blobs', snap / 'snapshots'
        if not snapshots.is_dir():
            return
        # « Incomplet » = le jugement COMMUN (2026-09-28) : blob `.incomplete` OU aucun poids —
        # le même que la découverte des apps, sinon deux « téléchargé » divergent.
        from .prospector import installed_weights_complete
        incomplets = not installed_weights_complete(snap)
        from wama.common.utils.disk_utils import tree_bytes
        taille = tree_bytes(blobs)
        # VRAM ESTIMÉE depuis la taille des blobs (règle et raisons : `_estimated_vram`).
        vram_estimee = _estimated_vram(taille, incomplets)

        # Format dominant, lu sur les fichiers du snapshot (liens symboliques compris).
        fmt = _dominant_format(f for rev in snapshots.iterdir() if rev.is_dir()
                               for f in rev.rglob('*'))

        nom_court = repo_id.split('/')[-1]
        self._models[f"huggingface:{repo_id}"] = ModelInfo(
            id=repo_id,
            name=nom_court,
            model_type=mtype,
            source=ModelSource.HUGGINGFACE,
            # Des FAITS qui ne vieillissent pas (2026-10-06) : le texte disait « aucune app ne le
            # déclare encore : backend à intégrer » / « en attente d'intégration », réécrit à
            # chaque balayage — donc FAUX dès l'intégration (FrWhisper, Supra2-IMG, Swin2SR le
            # portaient servis par leur backend). Qu'un backend le serve se CALCULE
            # (`backend_missing`, grisage des selects) ; un texte généré ne l'affirme pas.
            description=(f"Installed HuggingFace snapshot ({mtype.value}/{fam_dir.name}), "
                         "catalogued by the generic scan of installed models."),
            description_short=f"Snapshot HF {nom_court}",
            description_placeholder=True,
            platform_ref=hf_platform_ref(repo_id),
            is_downloaded=not incomplets,
            format=fmt,
            vram_gb=vram_estimee,
            vram_provenance='estimated',
            extra_info={
                'path': str(snap),
                'size_bytes': taille,
                'hf_snapshot': True,
                'category': mtype.value,
                'family': fam_dir.name,
                **({'vram_estimated': True} if vram_estimee else {}),
                **({'incomplete': True} if incomplets else {}),
            },
        )

    def _github_release_to_model(self, release, repo_dir, mtype, fam_dir):
        """Fabrique l'entrée `ModelInfo` d'UNE version GitHub installée — `_snapshot_to_model`
        reproduit et adapté (pilote `github`, 2026-10-07).

        La VERSION est le modèle (un dépôt comme `Phhofm/models` en publie des centaines) :
        clé `github:owner/repo:tag`. Les mêmes FAITS que pour un snapshot, rien de deviné — ni
        tâche, ni échelle : elles arrivent par le spec d'installation et le manifeste
        (`record_after_install`), qui ne comblent qu'un vide. Deviner ici les ferait perdre.
        Un `.part` laissé par un téléchargement interrompu, ou aucun fichier, = incomplet (le
        pendant du blob `.incomplete`).
        """
        from wama.common.utils.model_locations import github_repo_of_folder
        repo = github_repo_of_folder(repo_dir.name)
        if not repo:
            return
        tag = release.name
        if f"github:{repo}:{tag}" in self._models:
            return      # une entrée DÉCLARÉE sous la même clé fait autorité (la dédup par dépôt)
        files = [f for f in release.iterdir() if f.is_file()]
        weights = [f for f in files if not f.name.endswith('.part')]
        incomplete = len(weights) < len(files) or not weights
        size = sum(f.stat().st_size for f in weights)
        vram = _estimated_vram(size, incomplete)
        ident = f"{repo}:{tag}"
        self._models[f"github:{ident}"] = ModelInfo(
            id=ident,
            name=tag,
            model_type=mtype,
            source=ModelSource.GITHUB,
            description=(f"Installed GitHub release ({mtype.value}/{fam_dir.name}), "
                         "catalogued by the generic scan of installed models."),
            description_short=f"GitHub release {tag}",
            description_placeholder=True,
            is_downloaded=not incomplete,
            format=_dominant_format(weights),
            vram_gb=vram,
            vram_provenance='estimated',
            extra_info={
                # Le DOSSIER de la version (pas le fichier) : c'est ce que `weights_dir_of` sait
                # désinstaller et ce que `component_paths` parcourt.
                'path': str(release),
                'size_bytes': size,
                'github_release': True,
                'category': mtype.value,
                'family': fam_dir.name,
                **({'vram_estimated': True} if vram else {}),
                **({'incomplete': True} if incomplete else {}),
            },
        )

    def _discover_reader_models(self):
        """Discover Reader app OCR models (docTR — olmOCR v1 retired on 2026-10-29, R190)."""
        try:
            from wama.reader.utils.model_config import READER_MODELS, DOCTR_DIR

            cache_dirs = {'doctr': DOCTR_DIR}

            for model_id, config in READER_MODELS.items():
                platform_ref = config.get('platform_ref') or ''
                repo_id = hf_repo(platform_ref)
                cache_dir = cache_dirs.get(model_id)

                # Un moteur SERVI par Ollama n'a pas de ligne ici : il est découvert sous sa
                # source (`ollama:glm-ocr:latest`, `FAMILLES_OLLAMA`) — la branche qui en faisait
                # une seconde ligne `reader:` est partie avec ce doublon (2026-10-07).
                declared = {}
                if repo_id:
                    is_downloaded = _check_hf_model_downloaded(str(cache_dir), repo_id)
                else:
                    # docTR : ses deux fichiers DÉCLARÉS à côté de son moteur (2026-11-02), que la
                    # route installe sous `DOCTR_CACHE_DIR/models`. Jusque-là, un `.pt` quelconque
                    # du dossier — ou, à défaut, l'import du PAQUET, propriété du venv et pas du
                    # modèle — le disait installé, et la librairie tirait ses poids au premier usage.
                    from wama.common.backends.doctr_backend import DOCTR_FILES, doctr_installed
                    from wama.common.backends.ocr_base import doctr_folder
                    is_downloaded = doctr_installed()
                    declared = {'install_dir': str(doctr_folder()), 'declared_files': DOCTR_FILES,
                                'size_bytes': sum(f['size'] for f in DOCTR_FILES)}

                model_info = ModelInfo(
                    id=model_id,
                    name=config['description'],
                    model_type=ModelType.OCR,
                    source=ModelSource.WAMA_READER,
                    # Court/long séparés (format transcriber), cf. model_config 'description_long'.
                    description=config.get('description_long') or config['description'],
                    description_short=config['description'],
                    platform_ref=platform_ref or None,
                    vram_gb=config['vram_gb'],
                    is_downloaded=is_downloaded,
                    extra_info={'type': config['type'], **declared},
                    # Capacités CANONIQUES : OCR sur images/documents. Langues non déclarées
                    # (olmOCR/docTR sont multi-écritures ; ne pas sur-affirmer un jeu de langues).
                    capabilities={
                        'modalities': ['image', 'document'],
                        'task': 'ocr',
                        'inputs_required': ['work_file'],
                        # Réglages que le moteur LIT (déclarés dans READER_MODELS, 2026-09-29) :
                        # l'UI grise les autres (WamaModelCaps). Absent = rien d'affirmé.
                        **({'params': list(config['params'])} if 'params' in config else {}),
                    },
                )
                # Clé de registre = `{source}:{id}` (convention). Cf. REMOVAL_LEDGER F4.
                self._models[f"reader:{model_id}"] = model_info

        except Exception as e:
            logger.debug(f"Could not discover Reader models: {e}")

    @staticmethod
    def _ollama_charges() -> dict:
        """
        Modèles Ollama actuellement EN MÉMOIRE : `{nom: empreinte_Go}` (`/api/ps`).

        ⚠ Rend un DICT depuis le 2026-08-19 (auparavant un `set` de noms) : l'empreinte est
        nécessaire pour DÉCLARER cette résidence au gouverneur (`refresh_ollama_residency`).
        Le test d'appartenance (`nom in charges`) est identique sur un dict — l'unique
        appelant historique n'a pas eu à changer.

        Sans ce signal, `select_model(prefer_loaded=True)` ne peut rien privilégier côté LLM :
        `is_loaded` restait à False pour les 11 modèles Ollama du catalogue, donc l'arbitrage
        « éviter un déchargement/rechargement » ne s'appliquait qu'aux modèles non-Ollama.
        `/api/ps` était déjà interrogé par `reader/backends/olmocr_backend.py` — jamais par la
        synchro du catalogue.

        Best-effort : Ollama injoignable → ensemble vide (aucun modèle privilégié), jamais
        d'exception, la découverte ne doit pas échouer pour ça.
        """
        return {m.get('name', ''): round((m.get('size') or 0) / (1024 ** 3), 2)
                for m in ModelRegistry.ollama_ps()}

    @staticmethod
    def ollama_ps(*, strict: bool = False) -> list | None:
        """Les lignes BRUTES de `/api/ps` (`name`, `size`, `size_vram`, `context_length`…) — le
        seul lecteur de la résidence de l'Ollama hôte, `[]` s'il est injoignable. `_ollama_charges`
        en dérive ; la mesure d'un chargement (`measure_ollama_load`) y lit aussi `size_vram`, et
        olmOCR la liste de ce qu'il décharge avant de charger (il tenait son propre lecteur).
        `strict` : None quand le relevé ne se lit pas — pour qui RETIRE des lignes sur sa foi
        (`refresh_ollama_residency`), « illisible » n'est pas « rien de chargé » (2026-12-22)."""
        try:
            import requests
            from wama.common.utils.ollama_host import ollama_base, ollama_kwargs
            r = requests.get(f"{ollama_base()}/api/ps", **ollama_kwargs(timeout=3))
            r.raise_for_status()
            return list(r.json().get('models') or [])
        except Exception as exc:
            logger.debug("[ModelRegistry] /api/ps indisponible : %s", exc)
            return None if strict else []

    #: Écart toléré entre deux relevés de la carte pour la dire STABLE, et marge sous l'annonce
    #: d'Ollama — en Mio. Un relevé nvidia-smi bouge de quelques Mio au repos (bureau Windows,
    #: navigateur) ; un chargement concurrent, de centaines.
    CARD_STABLE_MIB = 64
    #: Délai entre les deux relevés de la carte qui suivent un chargement.
    CARD_SETTLE_S = 0.25

    @staticmethod
    def measure_ollama_load(name: str, load, *, keep_alive=None):
        """Exécute `load()` — l'appel qui CHARGE le modèle Ollama `name` — et rend son résultat ;
        quand l'observation est PROPRE, consigne au gouverneur l'empreinte que la CARTE a prise
        (`record_measured_vram`, détenteur `ollama_host_owner`). La voie de `_wrap_load` ensuite :
        `persist_measured_vram` la rend au catalogue (`extra_info['vram_measured']`), où
        `model_footprint_gb` la lit.

        POURQUOI (2026-10-20, `WAMA_MEMORY §7sexies.1`) : un modèle Ollama se charge dans un AUTRE
        processus (l'hôte Windows), hors de portée de l'allocateur torch qui mesure `_wrap_load` ;
        la carte ne dit pas la mémoire par processus (WDDM : `[N/A]`, des deux côtés) ; et
        `/api/ps` sous-compte — mesuré le jour même, à `num_ctx` 2048 : qwen3-embedding:4b annonce
        2,91 Go pour 3,24 pris par la carte, embeddinggemma-2 0,45 Go pour 2,14 (ses projecteurs
        vision et audio n'y sont pas). Le catalogue gardait donc l'heuristique de la découverte
        (taille du fichier : 2,5 et 1,3 Go), et les espaces de vecteurs portaient leur chiffre à côté.

        Ce qui se mesure est l'ÉCART de la carte (`SystemMonitor.get_gpu_info`, nvidia-smi, sans
        ouvrir de contexte CUDA) autour de l'appel, retenu seulement si rien d'autre n'a pu y
        entrer — sinon `load()` s'exécute pareil, sans mesure :
          • le modèle n'était PAS résident avant (sinon rien ne se charge) ;
          • il l'est après, et ENTIER sur la carte (`size_vram` = `size` : un modèle dont Ollama a
            versé des couches en RAM prendrait moins que son besoin) ;
          • les autres modèles d'Ollama et le registre du gouverneur sont inchangés, et deux
            relevés de la carte après l'appel concordent (`CARD_STABLE_MIB`) ;
          • l'écart vaut au moins ce qu'Ollama annonce (la carte tient au minimum cela ; moins, un
            autre processus a libéré pendant l'appel).
        La mesure comprend le contexte du runner et les tampons de calcul du lot servi : le coût
        réel de ce modèle, à la fenêtre de contexte de l'appel. Un écart de bruit hors WAMA pèse
        vers le haut — le sens prudent du maximum gardé au catalogue.

        Seul un appel qui GARDE le modèle après sa réponse se mesure : `keep_alive` est celui que
        l'appel envoie (None = le défaut d'Ollama, 5 min) ; à '0', Ollama l'a déjà rendu quand on
        relève, et rien n'est lu. La règle vit ici, une fois, pour tous les appelants : les espaces
        de vecteurs, `llm_utils.ollama_chat`, le tour de l'assistant, le client de vision
        (`vision_probe`, le Describer compris), la chauffe du banc.
        Toute panne de la mesure est avalée — elle ne fait jamais échouer l'appel.

        Un modèle de CONVERSATION se mesure à la fenêtre de contexte de l'appel qui l'a chargé ; le
        catalogue garde le maximum des relevés, donc l'empreinte de la plus grande fenêtre vue —
        le sens prudent pour l'admission.
        """
        import time

        from django.conf import settings

        from wama.common.utils.ollama_host import full_tag
        if str(keep_alive).strip() in ('0', '0s', '0m'):
            return load()
        # Hors du côté AUTORISÉ (`runtime_side` : tests, processus Windows), le registre du
        # gouverneur n'est pas le vrai (courtier `memory://`) : une mesure n'aurait nulle part où
        # aller, et la relever lirait quand même l'Ollama hôte et la carte — un test qui simule
        # son appel interrogeait la machine réelle.
        if not getattr(settings, 'WAMA_TASKS_DISPATCHED', True):
            return load()
        wanted = {name, full_tag(name)}

        def resident():
            return {m.get('name', ''): m for m in ModelRegistry.ollama_ps()}

        def card_mib():
            from wama.common.services.system_monitor import SystemMonitor
            gpus = SystemMonitor.get_gpu_info() or []
            return sum(int(g.get('memory_used') or 0) for g in gpus) if gpus else None

        try:
            from wama.common.services.resource_governor import reservations
            before = resident()
            ledger = reservations()
            card_before = None if wanted & set(before) else card_mib()
        except Exception:
            logger.debug("[ModelRegistry] mesure de %s : relevé initial impossible", name,
                         exc_info=True)
            card_before = None
        result = load()
        if card_before is None:
            return result
        try:
            after = resident()
            card_first = card_mib()
            time.sleep(ModelRegistry.CARD_SETTLE_S)
            card_second = card_mib()
            loaded = next((after[n] for n in wanted if n in after), None)
            others_before = {n: m.get('size') for n, m in before.items()}
            others_after = {n: m.get('size') for n, m in after.items() if n not in wanted}
            size = int((loaded or {}).get('size') or 0)
            why = (
                'absent après l\'appel' if loaded is None else
                'couches versées en RAM' if int(loaded.get('size_vram') or 0) < size else
                'un autre modèle Ollama a bougé' if others_after != others_before else
                'le registre du gouverneur a bougé' if reservations() != ledger else
                'carte illisible' if card_first is None or card_second is None else
                'carte instable' if abs(card_second - card_first) > ModelRegistry.CARD_STABLE_MIB
                else None)
            if why is None:
                delta_mib = card_second - card_before
                if delta_mib * 1024 ** 2 < size - ModelRegistry.CARD_STABLE_MIB * 1024 ** 2:
                    why = 'écart sous l\'annonce d\'Ollama'
            if why:
                logger.info("[ModelRegistry] chargement de %s non mesuré : %s", name, why)
                return result
            from wama.common.services.resource_governor import (ollama_host_owner,
                                                                record_measured_vram)
            gb = delta_mib / 1024
            record_measured_vram(ollama_host_owner(loaded.get('name') or name), gb)
            logger.info("[ModelRegistry] %s : %.2f Go pris par la carte (Ollama en annonce %.2f)",
                        name, gb, size / 1024 ** 3)
        except Exception:
            logger.debug("[ModelRegistry] mesure de %s abandonnée", name, exc_info=True)
        return result

    @staticmethod
    def _ollama_capacites() -> dict:
        """
        Capacités DÉCLARÉES PAR OLLAMA, par modèle : `/api/tags` → `{nom: {'vision', 'tools', …}}`.

        Ollama publie `capabilities` pour chaque modèle — `completion`, `embedding`, `vision`,
        `tools`, `thinking`. Ce champ n'était lu nulle part, alors qu'il résout deux problèmes
        que le catalogue avait :
          • les modèles d'EMBEDDING (bge-m3, nomic, mxbai) étaient étiquetés `ModelType.LLM`
            comme les modèles de chat, donc sélectionnables comme describer — ils ne peuvent
            pourtant pas générer de texte ;
          • la MULTIMODALITÉ était réputée inconnaissable ici (« la liste Ollama ne dit pas si
            un modèle est multimodal »), ce qui est faux : `vision` y figure.

        La découverte passe par `ollama list` (subprocess), qui ne porte pas cette information —
        d'où cet appel HTTP séparé. Best-effort : indisponible → dict vide, aucune capacité
        affirmée (on retombe sur `text`/`text-generation`, comme avant).
        """
        try:
            import requests
            from wama.common.utils.ollama_host import ollama_base, ollama_kwargs
            r = requests.get(f"{ollama_base()}/api/tags", **ollama_kwargs(timeout=5))
            r.raise_for_status()
            return {m.get('name', ''): set(m.get('capabilities') or [])
                    for m in r.json().get('models', [])}
        except Exception as exc:
            logger.debug("[ModelRegistry] capacités Ollama indisponibles : %s", exc)
            return {}

    @staticmethod
    def _ollama_last_measured(nom: str) -> set:
        """Les capacités BRUTES qu'Ollama a déclarées pour ce modèle au dernier passage où il a
        répondu — `capabilities['abilities']` de sa ligne, l'ensemble que la découverte garde
        tel quel —, ou un ensemble vide pour un modèle jamais mesuré.

        POURQUOI (2026-10-16) : démon injoignable, la découverte retombait sur `set()`, et
        `_capacites_canoniques` en faisait un modèle de COMPLÉTION. Vécu à 00:45:58, quand le
        réseau de WSL est tombé : les 11 lignes Ollama réécrites `text-generation` +
        `completion=True`, dont bge-m3 et qwen3-embedding — et l'assistant a tiré bge-m3 comme
        modèle de conversation (« does not support chat »). Une panne ne change pas la nature d'un
        modèle : on recalcule depuis le dernier FAIT mesuré au lieu de supposer."""
        from wama.model_manager.models import AIModel
        # Le repli par répertoire nomme un tag `latest` SANS suffixe (`bge-m3`), la ligne s'appelle
        # `ollama:bge-m3:latest` : les deux formes désignent le même modèle.
        from wama.common.utils.ollama_host import full_tag
        keys = sorted({f'ollama:{nom}', f'ollama:{full_tag(nom)}'})
        for caps in AIModel.objects.filter(model_key__in=keys).values_list('capabilities',
                                                                          flat=True):
            if (caps or {}).get('abilities'):
                return set(caps['abilities'])
        return set()

    @staticmethod
    def _ollama_fiche(nom: str) -> dict:
        """
        Métadonnées RICHES d'un modèle Ollama (`/api/show`) — bien au-delà de `/api/tags`.

        Rend `{params_b, quantization, context_length, experts_total, experts_actifs, arch}`,
        ou `{}` si indisponible. Ce que ça débloque, et qu'aucune autre source ne donnait :
          • le nombre de paramètres EXACT (`details.parameter_size`), là où la découverte
            parsait un libellé de tag — parsing qui échouait justement sur `35b-a3b`, laissant
            `vram_gb=0.0` et faisant paraître le modèle gratuit au sélecteur ;
          • le ratio d'experts d'un MoE (`<arch>.expert_used_count` / `expert_count`), donc la
            séparation entre qualité (params totaux) et coût (params actifs) ;
          • la fenêtre de contexte, capacité canonique jamais renseignée jusqu'ici ;
          • les capacités COMPLÈTES : `/api/tags` en rend un sous-ensemble — mesuré le
            2026-08-19, gemma4:12b y annonce [completion, tools, thinking, vision] quand
            `/api/show` ajoute `audio`. L'entrée audio native du parc était donc invisible.
            Récupérées ICI, sans requête supplémentaire (l'appel est déjà fait).

        ⚠ UN APPEL PAR MODÈLE. Acceptable à la synchro (périodique, ~12 modèles) ; à ne pas
        mettre dans un chemin de requête.
        """
        try:
            import requests
            from wama.common.utils.ollama_host import ollama_base, ollama_kwargs
            r = requests.post(f"{ollama_base()}/api/show", json={'model': nom},
                              **ollama_kwargs(timeout=15))
            r.raise_for_status()
            d = r.json()
            details, infos = d.get('details') or {}, d.get('model_info') or {}
            arch = infos.get('general.architecture') or ''
            return {
                'params_b': details.get('parameter_size') or '',
                'quantization': details.get('quantization_level') or '',
                'context_length': infos.get(f'{arch}.context_length'),
                'experts_total': infos.get(f'{arch}.expert_count'),
                'experts_actifs': infos.get(f'{arch}.expert_used_count'),
                'arch': arch,
                'capabilities': set(d.get('capabilities') or []),
                # Le fichier de modèle du publieur (« temperature 1 », « top_k 64 »…) : ce que
                # le moteur applique quand l'appel ne demande rien (2026-10-21).
                'parameters': d.get('parameters') or '',
                # Les LANGUES (2026-12-22) : celles que les métadonnées du GGUF déclarent
                # (`general.languages`), sinon celles de la carte du dépôt dont il dit venir
                # (`general.base_model.0.repo_url`, sur le Hub) — mesuré ce jour : 2 modèles sur 14
                # sans langue les portent, 3 nomment leur dépôt d'origine.
                'languages': ollama_languages(infos, nom),
            }
        except Exception as exc:
            logger.debug("[ModelRegistry] /api/show %s indisponible : %s", nom, exc)
            return {}

    @staticmethod
    def _capacites_canoniques(brutes: set, nom_modele: str = '') -> dict:
        """Capacités Ollama → vocabulaire CANONIQUE (`model_capabilities.CANONICAL_CAPABILITIES`).

        `requires=` de `select_model()` teste des clés TRUTHY : on expose donc des drapeaux
        positifs (`completion`, `vision`, `audio`, `tools`, `embedding`) plutôt qu'une
        négation, qu'il ne saurait pas exprimer. `nom_modele` sert à la SPÉCIALISATION
        déclarée (cf. `FAMILLES_OLLAMA`), que la découverte ne peut pas deviner.
        """
        from wama.model_manager.models import add_flagged_modalities, default_inputs_for
        embarque = 'embedding' in brutes
        task = 'feature-extraction' if embarque else 'text-generation'
        # TÂCHE et SPÉCIALITÉ déclarées (humaines) : elles ne se découvrent pas — Ollama rend
        # `completion, tools, vision` pour glm-ocr comme pour un généraliste. Déclarées ICI
        # parce que la découverte réécrit `capabilities` EN ENTIER à chaque sync (une valeur
        # posée en base serait effacée au passage suivant — leçon `audio_enhance`, 05/08).
        # ⚠ Lue AVANT les entrées depuis le 2026-10-07 : elle était appliquée APRÈS, si bien que
        # `glm-ocr` devenait `ocr` en gardant les entrées d'un modèle de CHAT
        # (`inputs_required: ['prompt']`, modalité `text`) — un OCR qui ne prend pas de page.
        declaration = ollama_declaration(nom_modele)
        task = declaration.get('task') or task
        # Modalités et entrées : ce que la tâche IMPLIQUE (`TASK_DEFAULT_INPUTS`, la table
        # commune à toutes les découvertes depuis le 2026-09-19), puis ce que le modèle
        # déclare en plus. `audio` (ENTRÉE audio native) était JETÉ : absent de la liste
        # blanche et des modalités, alors que gemma4:12b et gemma4:e4b le déclarent (mesuré
        # 2026-08-19). Une capacité réelle du parc restait invisible à `select_model(requires=...)`.
        caps = {**default_inputs_for(task), 'task': task}
        # L'ENTRÉE qui va avec la modalité ajoutée (2026-10-13) : un modèle de conversation qui
        # voit ACCEPTE une image, en option — il converse aussi sans. La ligne disait `image` dans
        # ses modalités et `['prompt']` seul dans ses entrées : `matches_inputs(consumes=…)` ne le
        # retenait pas pour une image, et l'appariement de la card le grisait. La règle est
        # commune aux découvertes (`add_flagged_modalities`, modèles distants compris), écrite à
        # chaque passe où Ollama a répondu.
        caps['modalities'] = list(caps.get('modalities') or ['text'])
        if brutes:
            add_flagged_modalities(caps, {flag: flag in brutes for flag in ('vision', 'audio')})
        # Les SIX drapeaux sont écrits, vrais ou faux, dès qu'Ollama a répondu (2026-09-18) : la
        # synchronisation fusionne désormais `capabilities` clé par clé, et un drapeau absent
        # laisserait survivre une valeur d'un sync antérieur — un modèle qui perd `vision` à une
        # mise à jour resterait « voyant ». Écrire `False` est un fait ; ne rien écrire n'en est pas un.
        if brutes:
            for drapeau in ('completion', 'vision', 'audio', 'tools', 'thinking', 'embedding'):
                caps[drapeau] = drapeau in brutes
        # (La SPÉCIALITÉ n'est plus écrite : retirée le 2026-12-21, la tâche la remplace ; la clé
        # restée en base sur six lignes part par la migration `model_manager` 0037.)
        # Réglages que le MOTEUR lit (`params`, capacité canonique — l'UI grise les autres).
        if declaration.get('params') is not None:
            caps['params'] = list(declaration['params'])
        # Un modèle sans capacité déclarée (Ollama ancien, ou API injoignable) est traité comme
        # un modèle de complétion : c'est le comportement d'avant, on ne régresse pas.
        if not brutes:
            caps['completion'] = True
        # La TEMPÉRATURE (2026-10-21) : un modèle qui génère la lit — c'est Ollama qui l'applique
        # (`options.temperature`), pour tout modèle qu'il sert. Une famille qui DÉCLARE ses
        # réglages garde sa déclaration : un OCR ne la lit pas, son moteur la fixe à 0. La GRAINE et
        # le TOP P (2026-10-22) : Ollama les applique de même (`options.seed`, `options.top_p`).
        if 'params' not in caps and caps.get('completion'):
            caps['params'] = [TEMPERATURE, SEED, TOP_P]
        return caps

    def _discover_cloud_models(self):
        """Modèles DISTANTS (Albert, Anthropic, abonnement Claude Code) ouverts par les clés d'API
        des utilisateurs — la liste rendue par le fournisseur est GARDÉE sur la clé
        (`accounts.UserApiKey.remote_listing`, relue par `cloud_models.refresh_key`) : ici on lit
        la base, jamais le réseau. Une source de découverte comme Ollama, avec les mêmes règles
        de fusion au sync ; avant le 2026-09-18 ces lignes étaient écrites à part, hors de la
        synchronisation commune.
        """
        try:
            from .cloud_models import cloud_model_infos
            infos = cloud_model_infos()
        except Exception as e:
            logger.warning("[ModelRegistry] découverte cloud en échec : %s", e, exc_info=True)
            self.discovery_errors.append(f"cloud : {type(e).__name__}: {e}")
            return
        self._models.update(infos)
        if infos:
            logger.info("[ModelRegistry] Found %d cloud model(s)", len(infos))

    def _discover_ollama_models(self):
        """Discover Ollama models (with short timeout to avoid blocking)."""
        # Try multiple methods to discover Ollama models
        models_found = False
        charges = self._ollama_charges()
        capacites = self._ollama_capacites()

        # Method 1: Try ollama command (works on native Windows/Linux)
        for cmd in ['ollama', 'ollama.exe']:
            if models_found:
                break
            try:
                result = subprocess.run(
                    [cmd, 'list'],
                    capture_output=True,
                    text=True,
                    timeout=3,
                    creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, 'CREATE_NO_WINDOW') else 0
                )

                if result.returncode == 0:
                    lines = result.stdout.strip().split('\n')[1:]  # Skip header
                    # Le démon a RÉPONDU : son relevé fait foi, liste vide comprise (`ollama rm`
                    # du dernier modèle). Posé AVANT la boucle — une ligne illisible n'en fait pas
                    # une absence de réponse.
                    self.ollama_listed = {ln.split()[0] for ln in lines
                                          if ln.split() and not is_ollama_runner_alias(ln.split()[0])}
                    for line in lines:
                        if not line.strip():
                            continue
                        parts = line.split()
                        if len(parts) >= 2 and is_ollama_runner_alias(parts[0]):
                            continue
                        if len(parts) >= 2:
                            model_name = parts[0]
                            model_id_hash = parts[1]  # colonne ID d'`ollama list` (≠ taille)

                            # Taille : repérée par regex où qu'elle soit sur la ligne
                            # (format `NAME ID SIZE MODIFIED`, ex. "18 GB" ou "669 MB"),
                            # au lieu de supposer parts[1] = taille (qui est l'ID).
                            ram_gb = 0.0
                            size_display = 'taille inconnue'
                            sm = re.search(r'(\d+(?:[.,]\d+)?)\s*(GB|MB|TB)', line, re.IGNORECASE)
                            if sm:
                                num = float(sm.group(1).replace(',', '.'))
                                unit = sm.group(2).upper()
                                ram_gb = num if unit == 'GB' else (num / 1024 if unit == 'MB' else num * 1024)
                                size_display = f"{sm.group(1)} {unit}"

                            # Métadonnées structurelles → indice de qualité + axe de coût.
                            # `params_b` vient de `/api/show`, PAS du libellé de tag : ce
                            # dernier laissait `vram_gb=0.0` sur les noms composés (`35b-a3b`).
                            fiche = self._ollama_fiche(model_name)
                            pb = _params_b(fiche.get('params_b'))
                            # Actifs AVANT l'indice : depuis la révision 2026-08-19, l'axe
                            # qualité retient les paramètres EFFECTIFS √(totaux × actifs)
                            # (un MoE 8/256 ne vaut plus ses totaux — cf. model_quality.py).
                            actifs = _params_actifs(pb, fiche.get('experts_total'),
                                                    fiche.get('experts_actifs'))
                            # Les actifs que le TAG publie (« 35b-a3b ») passent devant le ratio
                            # d'experts, qui ignore les couches partagées (une borne basse) —
                            # fiche structurelle, décision de Fabien du 2026-12-23.
                            from .benchmark_sync import name_params as _name_params
                            _declared_active = (_name_params(model_name)[1]
                                                if actifs and pb and actifs < pb else None)
                            if _declared_active and _declared_active < pb:
                                actifs = _declared_active
                            qualite = _indice_qualite(
                                params_b=pb,
                                context_length=fiche.get('context_length'),
                                quantization=fiche.get('quantization', ''),
                                params_active_b=actifs,
                            )

                            # ⚠ TYPE DÉRIVÉ DES CAPACITÉS, plus posé en dur. Le docstring de
                            # `_ollama_capacites` annonçait ce problème comme RÉSOLU (« les
                            # modèles d'EMBEDDING étaient étiquetés ModelType.LLM ») : les
                            # capacités ont bien été enregistrées, mais le `model_type` est resté
                            # `LLM` sans condition. Conséquence MESURÉE le 2026-08-21 :
                            # `select_model('ollama', model_type='llm', vram_budget_gb=2.0)`
                            # rendait `ollama:bge-m3:latest` — un modèle d'embedding servi comme
                            # modèle de chat. Latent aux budgets courants (8/16 Go → gemma4),
                            # il se déclenche quand la VRAM manque, donc au pire moment.
                            _caps_ollama = ((capacites.get(model_name, set())
                                             | (fiche.get('capabilities') or set()))
                                            or self._ollama_last_measured(model_name))
                            # ⭐ CATÉGORIE DÉRIVÉE DE LA TÂCHE (2026-09-16), par la table commune
                            # `model_type_for_task` — celle que tout WAMA utilise déjà. Avant, elle
                            # était posée ici à la main : « embedding, sinon llm ». Un modèle d'OCR
                            # servi par Ollama devenait donc un `llm` de génération de texte, et
                            # entrait dans le tirage d'une conversation.
                            # ⚠ `model_type_for_task` rend une CHAÎNE ; le contrat de `ModelInfo`
                            # est un membre `ModelType` (le sync lit `.value`). Mesuré le 16/09 :
                            # sans cette conversion, 2 modèles ont échoué au sync en silence.
                            from ..models import model_type_for_task
                            _caps_declarees = self._capacites_canoniques(_caps_ollama, model_name)
                            _type = _type_ollama(_caps_declarees.get('task'))

                            self._models[f"ollama:{model_name}"] = ModelInfo(
                                id=f"ollama:{model_name}",
                                name=model_name,
                                model_type=_type,
                                source=ModelSource.OLLAMA,
                                description=f"Ollama LLM ({size_display})",
                                description_placeholder=True,
                                ram_gb=ram_gb,
                                # APPROXIMATION ASSUMÉE : pour un GGUF servi par Ollama, l'empreinte
                                # VRAM est de l'ordre de la taille du fichier (le KV cache s'y
                                # ajoute, variable selon le contexte). Sans cette valeur, `vram_gb`
                                # restait à 0.0 pour TOUS les LLM et le budget VRAM de
                                # `select_model()` ne pouvait pas les départager — un 4b et un 35b
                                # se valaient. Approcher vaut mieux qu'un zéro qui ment.
                                vram_gb=ram_gb,
                                vram_provenance='heuristic',
                                is_loaded=(model_name in charges),
                                is_downloaded=True,
                                backend_ref='ollama',
                                # Le MOTEUR est le démon lui-même (inventaire
                                # `ollama_host.ollama_engine_inventory`) : ces modèles
                                # n'échappent plus au verdict d'exécutabilité, et un
                                # démon éteint les grise pour la bonne raison.
                                composition={'runtime': {'engine': 'ollama'}},
                                format='gguf',
                                can_convert_to=[],  # Managed by Ollama
                                extra_info={'disk_gb': ram_gb, 'ollama_id': model_id_hash,
                                            # La PRÉCISION des poids (`Q4_K_M`, `Q8_0`, `BF16`…),
                                            # lue dans la même fiche que l'indice a priori qui en
                                            # tient compte — gardée pour être DITE au tirage
                                            # (`AIModel.quantization`, 2026-10-29).
                                            **({'quantization': fiche['quantization']}
                                               if fiche.get('quantization') else {})},
                                # Capacités CANONIQUES, dérivées de ce qu'OLLAMA DÉCLARE
                                # (`/api/tags` → `capabilities`), plus de ce qu'on suppose.
                                # Corrige deux angles morts : les modèles d'embedding ne sont
                                # plus confondus avec des modèles de chat, et `vision` est
                                # renseigné là où le commentaire précédent le disait — à tort —
                                # hors de portée.
                                quality_index=qualite,
                                capabilities=dict(
                                    # UNION tags ∪ show : `/api/tags` rend un SOUS-ENSEMBLE
                                    # (pas d'`audio`), `/api/show` la liste complète — la
                                    # fiche est déjà chargée, donc gratuit (mesuré 19/08).
                                    # Calculées UNE fois plus haut : la CATÉGORIE en dérive, et
                                    # deux calculs pourraient diverger.
                                    _caps_declarees,
                                    # L'ensemble BRUT d'Ollama, conservé tel quel : `tools` et
                                    # `thinking` n'ont d'équivalent dans aucune autre taxonomie, et
                                    # ce sont eux qui disent si un modèle peut servir l'assistant.
                                    # Écrit ICI et pas par une commande de rattrapage : la
                                    # découverte réécrit `capabilities` en entier à chaque sync et
                                    # effacerait toute valeur posée en dehors d'elle (constaté le
                                    # 2026-08-05 — 11 modèles renseignés, puis 0 après un sync).
                                    # Démon muet : le DERNIER relevé (`_ollama_last_measured`).
                                    **({'abilities': sorted(_caps_ollama)} if _caps_ollama else {}),
                                    # `context_length` est au vocabulaire canonique et n'était
                                    # jamais rempli ; `params_*_b` séparent explicitement la
                                    # QUALITÉ (totaux) du COÛT (actifs) — voir model_quality.py.
                                    **({'context_length': fiche['context_length']}
                                       if fiche.get('context_length') else {}),
                                    **({'languages': fiche['languages']}
                                       if fiche.get('languages') else {}),
                                    # La température de l'ÉDITEUR, lue dans son fichier de
                                    # modèle (même appel `/api/show`). Écrite nulle quand il
                                    # n'en publie pas : la synchronisation fusionne clé par clé,
                                    # une valeur retirée ne doit pas survivre.
                                    **({'recommended_temperature': ollama_recommended_temperature(
                                        fiche.get('parameters'))} if fiche else {}),
                                    # …et son top_p (2026-10-22), même règle.
                                    **({'recommended_top_p': ollama_parameter(
                                        fiche.get('parameters'), TOP_P)} if fiche else {}),
                                    **({'params_total_b': pb} if pb else {}),
                                    **({'params_active_b': actifs} if actifs else {}),
                                    # La FICHE STRUCTURELLE entière (2026-12-23, décision de
                                    # Fabien : « garde la fiche structurelle ») : les experts et
                                    # l'architecture étaient lus ici puis perdus — l'indice a priori
                                    # ne se vérifiait plus après la découverte
                                    # (`model_quality.structural_fiche`).
                                    **({'params_active_declared': True}
                                       if _declared_active and actifs == _declared_active else {}),
                                    **({'experts_total': int(fiche['experts_total'])}
                                       if fiche.get('experts_total') else {}),
                                    **({'experts_active': int(fiche['experts_actifs'])}
                                       if fiche.get('experts_actifs') else {}),
                                    **({'architecture': fiche['arch']} if fiche.get('arch') else {}),
                                ),
                            )
                            models_found = True
            except (FileNotFoundError, subprocess.TimeoutExpired):
                continue
            except Exception as e:
                logger.debug(f"Ollama command '{cmd}' failed: {e}")

        # Method 2: If command failed, scan Ollama models directory directly.
        # Pas quand le démon a répondu « aucun modèle » : des manifestes restés sur disque ne
        # contredisent pas son relevé (ils feraient revenir un modèle retiré par `ollama rm`).
        if not models_found and self.ollama_listed is None:
            self._discover_ollama_from_directory()

    def _discover_ollama_from_directory(self):
        """Scan Ollama models directory directly (useful for WSL)."""
        # Possible Ollama model directories
        ollama_dirs = []

        # Check if running in WSL
        is_wsl = sys.platform == 'linux' and 'microsoft' in os.uname().release.lower() if hasattr(os, 'uname') else False

        if is_wsl:
            # WSL: Check Windows user's .ollama directory
            # Common locations: D:\.ollama, C:\Users\<user>\.ollama
            for drive in ['d', 'c']:
                ollama_dirs.append(Path(f"/mnt/{drive}/.ollama/models"))
            # Also check Windows user profile
            try:
                result = subprocess.run(
                    ['cmd.exe', '/c', 'echo', '%USERPROFILE%'],
                    capture_output=True, text=True, timeout=2
                )
                if result.returncode == 0:
                    userprofile = result.stdout.strip()
                    if userprofile and not userprofile.startswith('%'):
                        # Convert Windows path to WSL path
                        userprofile = userprofile.replace('\\', '/').replace('C:', '/mnt/c').replace('D:', '/mnt/d')
                        ollama_dirs.append(Path(userprofile) / ".ollama" / "models")
            except Exception:
                pass
        else:
            # Native Windows
            ollama_dirs.append(Path(os.path.expanduser("~")) / ".ollama" / "models")
            ollama_dirs.append(Path("D:/.ollama/models"))
            ollama_dirs.append(Path("C:/.ollama/models"))

        for ollama_dir in ollama_dirs:
            if not ollama_dir.exists():
                continue

            # Ollama stores models in manifests/registry.ollama.ai/library/<model>/<tag>
            manifests_dir = ollama_dir / "manifests" / "registry.ollama.ai" / "library"
            if manifests_dir.exists():
                try:
                    for model_dir in manifests_dir.iterdir():
                        if model_dir.is_dir():
                            model_name = model_dir.name
                            # Check for tags
                            for tag_file in model_dir.iterdir():
                                if tag_file.is_file():
                                    tag = tag_file.name
                                    full_name = f"{model_name}:{tag}" if tag != "latest" else model_name
                                    if is_ollama_runner_alias(full_name):
                                        continue      # manifeste interne du démon (même règle)

                                    # Try to get size from blob
                                    size_gb = 0
                                    try:
                                        manifest = json.loads(tag_file.read_text())
                                        for layer in manifest.get('layers', []):
                                            size_gb += layer.get('size', 0) / (1024**3)
                                    except Exception:
                                        pass

                                    # Même dérivation que le chemin principal : ce repli
                                    # (manifestes sur disque) ne doit pas réintroduire le typage
                                    # en dur qu'on vient de retirer. `capacites` est dans la
                                    # portée — la seule différence est qu'elle peut être vide si
                                    # `/api/tags` n'a pas répondu, auquel cas on retombe sur LLM
                                    # comme avant.
                                    # Démon muet (c'est le cas de ce repli) : le DERNIER relevé
                                    # mesuré, jamais « un modèle de complétion » supposé.
                                    _raw_caps = (capacites.get(full_name, set())
                                                 or self._ollama_last_measured(full_name))
                                    _caps_repli = self._capacites_canoniques(_raw_caps, full_name)
                                    if _raw_caps:
                                        _caps_repli['abilities'] = sorted(_raw_caps)
                                    self._models[f"ollama:{full_name}"] = ModelInfo(
                                        id=f"ollama:{full_name}",
                                        name=full_name,
                                        model_type=_type_ollama(_caps_repli.get('task')),
                                        capabilities=_caps_repli,
                                        source=ModelSource.OLLAMA,
                                        description=f"Ollama LLM ({size_gb:.1f}GB)" if size_gb > 0 else "Ollama LLM",
                                        description_placeholder=True,
                                        ram_gb=round(size_gb, 1),
                                        is_downloaded=True,
                                        backend_ref='ollama',
                                        # Moteur = le démon (cf. site principal ci-dessus).
                                        composition={'runtime': {'engine': 'ollama'}},
                                        format='gguf',
                                        can_convert_to=[],  # Managed by Ollama
                                    )
                except Exception as e:
                    logger.debug(f"Error scanning Ollama directory {ollama_dir}: {e}")
                break  # Found models, stop searching

    # =========================================================================
    # Format Policy Methods
    # =========================================================================

    def get_format_stats(self) -> Dict[str, int]:
        """
        Get statistics of model formats.

        Returns:
            Dict mapping format names to counts
        """
        from wama.common.utils.format_policy import get_format_stats_template

        stats = get_format_stats_template()
        for model in self._models.values():
            if model.format:
                stats[model.format] = stats.get(model.format, 0) + 1
        return stats

    # Cache for YOLO model classes to avoid reloading models
    _yolo_classes_cache: Dict[str, List[str]] = {}

    # Known classes for specialty models (when YOLO loading is slow/unavailable)
    SPECIALTY_KNOWN_CLASSES = {
        'faces': ['face'],
        'plates': ['plate', 'license_plate'],
        'faces&plates': ['face', 'plate'],
    }

    def _get_yolo_model_classes(self, model_path: str, specialty: str = None) -> List[str]:
        """
        Get the class list for a YOLO model.

        Uses a cache to avoid repeatedly loading models. For specialty models,
        uses known class mappings when available.

        Args:
            model_path: Path to the YOLO model file
            specialty: Specialty directory name (faces, plates, etc.)

        Returns:
            List of class names the model supports, or empty list if unknown
        """
        if not model_path:
            return []

        # Check cache first
        if model_path in self._yolo_classes_cache:
            return self._yolo_classes_cache[model_path]

        # ── LE FICHIER D'ABORD, la table de repli ENSUITE ────────────────────────────────────
        # L'ancien ordre partait de `SPECIALTY_KNOWN_CLASSES` et RENDAIT SANS OUVRIR le fichier
        # dès que le modèle vivait dans un dossier de spécialité. Trois conséquences mesurées le
        # 2026-08-12 :
        #   • ordre FAUX  — `faces&plates` y vaut ['face','plate'] quand les poids déclarent
        #     ['plate','face'] ; or l'ordre EST l'index de classe passé à `predict(classes=…)` ;
        #   • classe PERDUE — `yolo11l_face_plate_signs.pt` porte ['sign','plate','face'] : la
        #     classe `sign` n'existait nulle part au catalogue, donc la demander rendait
        #     « aucun modèle ne couvre cette classe » alors que le seul qui sait le faire est
        #     installé (sélection auto mesurée à 0 % de couverture pour ['sign']) ;
        #   • table à tenir à la main pour une information que chaque fichier porte déjà.
        # Lecture via `weights_metadata` (métadonnées ONNX / checkpoint ultralytics) : moins
        # coûteux que l'instanciation `YOLO()` du repli ci-dessous, et sans effet de bord.
        from wama.model_manager.services.weights_metadata import classes_from_weights

        noms = classes_from_weights(model_path)
        if noms:
            classes = [str(c).lower() for c in noms]
            self._yolo_classes_cache[model_path] = classes
            return classes

        # Le fichier n'a rien déclaré → repli sur la table, qui reste utile pour les exports
        # ONNX dépourvus de métadonnées `names`.
        if specialty and specialty in self.SPECIALTY_KNOWN_CLASSES:
            classes = self.SPECIALTY_KNOWN_CLASSES[specialty]
            self._yolo_classes_cache[model_path] = classes
            return classes

        # Try to load classes from model (slower, but accurate)
        try:
            # For ONNX models, try to get classes from path-based inference
            if model_path.lower().endswith('.onnx'):
                # Check specialty from path
                path_lower = model_path.lower().replace('\\', '/')
                for spec, classes in self.SPECIALTY_KNOWN_CLASSES.items():
                    if f'/{spec}/' in path_lower:
                        self._yolo_classes_cache[model_path] = classes
                        return classes
                # Unknown ONNX model, return empty (will be filled by Anonymizer)
                return []

            # For PyTorch models, load via YOLO
            from ultralytics import YOLO
            model = YOLO(model_path)

            # Get class names
            if hasattr(model, 'names') and model.names:
                classes = [str(v).lower() for v in model.names.values()]
            elif hasattr(model.model, 'names'):
                classes = [str(v).lower() for v in model.model.names.values()]
            else:
                classes = []

            self._yolo_classes_cache[model_path] = classes
            logger.debug(f"[ModelRegistry] Loaded {len(classes)} classes from {Path(model_path).name}")
            return classes

        except Exception as e:
            logger.debug(f"[ModelRegistry] Could not load classes from {model_path}: {e}")
            return []

    def _detect_model_format(self, model_path: Optional[str]) -> str:
        """
        Detect the format of a model from its path.

        Args:
            model_path: Path to the model file or directory

        Returns:
            Format string ('pt', 'safetensors', 'onnx', etc.) or empty string
        """
        if not model_path:
            logger.debug("[_detect_model_format] No model_path provided")
            return ''

        path = Path(model_path)

        # Check if path exists
        if not path.exists():
            logger.debug(f"[_detect_model_format] Path does not exist: {model_path}")
            # Try to infer from extension anyway
            suffix = path.suffix.lower()
            if suffix:
                format_map = {
                    '.pt': 'pt',
                    '.pth': 'pth',
                    '.safetensors': 'safetensors',
                    '.onnx': 'onnx',
                    '.bin': 'bin',
                    '.gguf': 'gguf',
                }
                fmt = format_map.get(suffix, '')
                if fmt:
                    logger.debug(f"[_detect_model_format] Inferred from extension: {fmt}")
                    return fmt
            return ''

        # Direct file
        if path.is_file():
            suffix = path.suffix.lower()
            format_map = {
                '.pt': 'pt',
                '.pth': 'pth',
                '.safetensors': 'safetensors',
                '.onnx': 'onnx',
                '.bin': 'bin',
                '.gguf': 'gguf',
            }
            fmt = format_map.get(suffix, 'unknown')
            logger.debug(f"[_detect_model_format] File format: {fmt} from {suffix}")
            return fmt

        # HuggingFace cache directory - check for safetensors or bin
        if path.is_dir():
            # Check snapshots for model files
            for pattern in ['**/*.safetensors', '**/*.bin', '**/*.pt']:
                files = list(path.glob(pattern))
                if files:
                    # Prefer safetensors if found
                    if 'safetensors' in pattern:
                        return 'safetensors'
                    elif 'bin' in pattern:
                        return 'bin'
                    else:
                        return 'pt'

        return ''

    def _get_conversion_options(self, current_format: str, model_type: ModelType) -> List[str]:
        """
        Get available conversion options for a model.

        Args:
            current_format: Current format of the model
            model_type: Type of the model

        Returns:
            List of formats the model can be converted to
        """
        options = []

        if current_format in ['pt', 'pth']:
            options.extend(['safetensors', 'onnx'])
        elif current_format == 'bin':
            options.append('safetensors')
        elif current_format == 'ckpt':
            options.extend(['safetensors', 'onnx'])

        return options

    def _discover_avatarizer_models(self):
        """Discover Avatarizer app models (MuseTalk lip-sync pipeline)."""
        try:
            from django.conf import settings

            from wama.avatarizer.utils.model_config import (
                AVATARIZER_MODELS, CODEFORMER_MODELS_DIR, MUSETALK_MODELS_DIR,
            )
            from wama.common.utils.model_anatomy import model_composition
            from wama.model_manager.services.model_installer import declared_files_present

            # MuseTalk V1.5 — lu dans la DÉCLARATION de l'app (2026-10-11) : ses fichiers, leur
            # origine et son dossier. Présent = TOUS les fichiers que l'inférence lit : l'unet seul
            # ne l'attestait pas (le détecteur S3FD n'était pas dans AI-models), et un dossier
            # `lipsync` absent masquait la ligne au lieu de la rendre installable.
            # La v1.0 est RETIRÉE (2026-09-30, REMOVAL_LEDGER) : son moteur exécutait toujours la
            # v1.5 (`--version v15`) — une ligne que rien n'exécutait, et 3,2 Go de poids.
            mt = AVATARIZER_MODELS.get('musetalk-v1.5') or {}
            for model_id, files in ([('musetalk-v1.5', mt.get('files') or [])] if mt else []):
                self._models[f"avatarizer:{model_id}"] = ModelInfo(
                    id=f"avatarizer:{model_id}",
                    name='MuseTalk v1.5',
                    model_type=ModelType.LIPSYNC,
                    source=ModelSource.WAMA_AVATARIZER,
                    description='Lip-sync pipeline v1.5 (UNet + Whisper + SD-VAE + DWPose + '
                                'S3FD + BiSeNet)',
                    platform_ref=mt.get('platform_ref') or None,
                    vram_gb=4.0,
                    is_downloaded=declared_files_present(MUSETALK_MODELS_DIR, files),
                    extra_info={
                        'path': str(MUSETALK_MODELS_DIR / 'musetalkV15'),
                        'pipeline': 'musetalk',
                        'install_dir': str(MUSETALK_MODELS_DIR),
                        'declared_files': files,
                    },
                    # Capacités CANONIQUES : lip-sync = image (avatar) + audio (voix) → vidéo.
                    # DEUX entrées requises : c'est le seul modèle du catalogue dans ce cas,
                    # et c'est précisément ce que l'appariement doit dire à l'utilisateur
                    # AVANT le lancement plutôt que de le laisser échouer (INPUT_MODEL_MATCHING.md).
                    capabilities={
                        'modalities': ['image', 'audio', 'video'],
                        'task': 'lip-sync',
                        'inputs_required': ['work_image', 'work_audio'],
                    },
                    backend_ref='avatarizer',
                    format='pth',
                    can_convert_to=[],
                )

            # ── CodeFormer — restauration de visage (option `use_enhancer` du pipeline) ──
            # ⚠ Il était DÉCLARÉ dans `AVATARIZER_MODELS` depuis toujours et n'a JAMAIS été
            # découvert : la boucle ci-dessus code en dur les deux MuseTalk et ne lit pas la
            # déclaration de l'app. Une déclaration que personne ne lit ne vaut rien — c'est
            # le même défaut de famille que les poids DeepFace hors catalogue (05/09).
            # On lit donc la DÉCLARATION plutôt que de re-coder ses valeurs ici.
            cf = AVATARIZER_MODELS.get('codeformer') or {}
            if cf:
                self._models['avatarizer:codeformer'] = ModelInfo(
                    id='avatarizer:codeformer',
                    name='CodeFormer',
                    model_type=ModelType.VISION,
                    source=ModelSource.WAMA_AVATARIZER,
                    description=cf.get('description', ''),
                    platform_ref=cf.get('platform_ref') or None,
                    vram_gb=cf.get('vram_gb'),
                    # Présent = ses QUATRE fichiers déclarés (`facelib`/`realesrgan` sont ses
                    # composants, déclarés comme tels, pas des modèles à part).
                    is_downloaded=declared_files_present(CODEFORMER_MODELS_DIR,
                                                         cf.get('files') or []),
                    extra_info={'path': str(CODEFORMER_MODELS_DIR),
                                'pipeline': 'codeformer',
                                'model_id': 'codeformer',
                                # OÙ et QUOI installer (2026-10-10) : le dossier de l'app et les
                                # fichiers qu'elle DÉCLARE, chacun avec son origine — c'est ce
                                # qui rend la ligne installable (`spec_for_catalog_row`).
                                **({'install_dir': str(CODEFORMER_MODELS_DIR),
                                    'declared_files': cf['files']}
                                   if cf.get('files') else {})},
                    # `pipeline_stage` (2026-09-29) : il restaure les images que MuseTalk produit —
                    # une étape de la chaîne, pas une porte d'entrée de l'avatarizer. Son entrée
                    # reste déclarée (elle est vraie pour le modèle), elle n'ouvre plus de port.
                    capabilities={'task': 'face-restoration', 'modalities': ['image', 'video'],
                                  'inputs_required': ['work_file'], 'pipeline_stage': True},
                    backend_ref='avatarizer',
                    format='pth',
                    # Lien modèle↔moteur (l'autre moitié est `ENGINE = 'codeformer'` sur
                    # `avatarizer/backends/codeformer_backend.py`) + anatomie DÉCLARÉE : les
                    # trois sous-dossiers de poids sont des COMPOSANTS, ce qui évite que
                    # `check_model_layout` les compte comme des dépôts étrangers.
                    # (2026-11-06) Leurs motifs désignent les FICHIERS déclarés de ces dossiers :
                    # `facelib` seul ne désignait aucun fichier, et le restaurateur, rangé sous
                    # `CodeFormer/` depuis ses fichiers déclarés, n'est plus un dépôt frère.
                    composition=model_composition('codeformer', [
                        {'pattern': 'CodeFormer/*', 'role': 'CodeFormer'},
                        {'pattern': 'facelib/*', 'role': 'détection + parsing'},
                        {'pattern': 'realesrgan/*', 'role': 'upscaler optionnel'}]),
                )

            # ── TalkingHead — avatar 3D riggé (moteur `talkinghead`, 2026-09-30) ──
            # Lu dans la DÉCLARATION de l'app, comme CodeFormer. Pas de poids : il est « présent »
            # quand son backend peut tourner (Playwright + bibliothèque vendorisée).
            th = AVATARIZER_MODELS.get('talkinghead') or {}
            if th:
                # Le backend se RÉSOUT par son moteur, jamais par son chemin (garde
                # `tests_backend_adoption`, budget 0) — il n'a pas de poids : il est « présent »
                # quand il peut tourner.
                from wama.common.backends.manager import backend_for_engine
                engine_cls = backend_for_engine(th.get('engine') or 'talkinghead')
                self._models['avatarizer:talkinghead'] = ModelInfo(
                    id='avatarizer:talkinghead',
                    name='TalkingHead (3D avatar)',
                    model_type=ModelType.LIPSYNC,
                    source=ModelSource.WAMA_AVATARIZER,
                    description=th.get('description', ''),
                    vram_gb=th.get('vram_gb'),
                    is_downloaded=bool(engine_cls and engine_cls.is_available()),
                    extra_info={'repo': th.get('repo'), 'license': th.get('license'),
                                'model_id': 'talkinghead'},
                    # Le RÔLE (`work_object3d`) et les ATTRIBUTS exigés de l'objet (nature A′) :
                    # un maillage TripoSR a le bon rôle mais ni squelette ni visage — il est
                    # refusé AVEC sa raison, jamais accepté pour sortir une bouche immobile.
                    # Le texte à dire (`work_text`, un CONTENU — le jeton des moteurs de voix ; c'était
                    # `prompt` jusqu'au 2026-11-29, `INPUT_MODEL_MATCHING §6.13`) donne les mots, donc
                    # les lèvres ; il est optionnel : sans lui, l'audio est transcrit (brique commune
                    # `whisper_utils`). Basculé APRÈS la relance qui sert le code qui le lit (la
                    # découverte écrit en base sans attendre la relance, leçon du 26/11).
                    capabilities={
                        'task': 'lip-sync',
                        'modalities': ['3d', 'audio', 'video'],
                        'inputs_required': ['work_object3d', 'work_audio'],
                        'inputs_optional': ['work_text'],
                        'input_attributes': {'work_object3d': {
                            'require': {'rigged': True, 'face_rig': 'arkit'},
                            'prefer': {'visemes': 'oculus'}}},
                        'languages': list(th.get('languages') or []),
                    },
                    backend_ref='avatarizer',
                    format='glb',
                    can_convert_to=[],
                    composition={'runtime': {'engine': 'talkinghead'}},
                )

        except Exception as e:
            logger.debug(f"Could not discover Avatarizer models: {e}")
