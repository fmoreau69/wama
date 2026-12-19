"""
WAMA — service de TRADUCTION (FastAPI) : le traducteur LOCAL, dans son processus.

Le moteur existe depuis 2026-07 (`common/utils/translator.py`, `TranslatorService`, couche LLM,
`WAMA_LLM.md §2bis`) ; l'app Translator, le pipeline de prompts, la recherche par contenu et
l'assistant s'en servent. Ce service lui donne ce que les autres services de WAMA ont (demande de
Fabien, 2026-12-19 : « un alignement parfait entre tous les services ») : une ligne dans la liste des
services du model manager, lancée, arrêtée et relancée à la main, une surveillance, un tenant du
gouverneur. Patron : le service TensorFlow (`common/tensorflow_service/service.py`).

Ce qu'il exécute : la consigne DÉJÀ faite par le client (`translation/service_client.py`), par le
traducteur local (`translator.local_chat`, `LOCAL_MODEL`). Les poids sont à l'Ollama hôte, comme
pour le service de vectorisation : la résidence suit le `keep_alive` du gouverneur
(`pipeline_keep_alive`), le service ne fige rien sur la carte. Un modèle distant (le défaut,
Gemma 4 31B souverain) ne passe jamais par ici : sa garde (compte, clé, confidentialité) vit chez
l'appelant.

HORS de la liste de démarrage (décision de Fabien, 2026-12-19 : « à la demande », 7,5 Go de carte
quand il traduit) : le premier appelant qui le trouve éteint le demande, la page le lance. Au
démarrage il préchauffe le modèle — si la carte en a la place et qu'aucune tâche ne la réclame.
Quand le gouverneur demande la carte, il décharge le modèle et reste en marche (le rechargement
est celui d'Ollama, à la demande suivante).

Usage (depuis la racine du dépôt) :
    python -m uvicorn wama.common.translation.service:app --host 127.0.0.1 --port 8005 --workers 1

Boucle locale SEULE : aucune authentification, il voit les textes à traduire.
"""
import logging
import os
import sys
import threading
import time
from pathlib import Path
from typing import Optional

logging.basicConfig(level=logging.INFO, format="%(asctime)s [TRANSLATION] %(levelname)s %(message)s")
logger = logging.getLogger("translation_service")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))   # racine du dépôt
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')

import django  # noqa: E402

django.setup()

from fastapi import FastAPI, HTTPException  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from wama.common.translation.service_client import TRANSLATION_SERVICE  # noqa: E402
from wama.common.utils.translator import LOCAL_MODEL, local_chat  # noqa: E402

app = FastAPI(title="WAMA Translation Service", version="1.0")

#: Attente entre deux regards sur la carte, quand une demande de libération la tient.
CARD_POLL_S = 5.0
#: Ce que le préchauffage traduit : le plus court qui charge le modèle.
WARM_UP_PROMPT = "Traduis le texte suivant dans la langue de code ISO 639-1 « en ».\n\nbonjour"

_ready = threading.Event()
_loading = threading.Event()
_running = 0
_running_lock = threading.Lock()


class TranslateRequest(BaseModel):
    prompt: str
    temperature: Optional[float] = None
    timeout: float = 120


def _is_busy() -> bool:
    return _loading.is_set() or _running > 0


def _resident() -> bool:
    from wama.common.utils.model_keys import split_key
    from wama.common.utils.ollama_host import full_tag
    from wama.model_manager.services.model_registry import ModelRegistry
    name = full_tag(split_key(LOCAL_MODEL)[1])
    return any(row.get('name') == name for row in ModelRegistry.ollama_ps())


def _unload() -> int:
    """Le déchargement du tenant : le modèle quitte l'Ollama hôte, sa ligne de résidence avec lui
    (`MemoryManager.unload_model`). Le service reste en marche."""
    if not _resident():
        return 0
    from wama.model_manager.services.memory_manager import MemoryManager
    return 1 if MemoryManager.unload_model(LOCAL_MODEL) else 0


def _release_requested() -> bool:
    """Une tâche réclame-t-elle la carte en ce moment ? (Hors demandes ciblées sur un modèle.)"""
    from wama.common.services import resource_governor as gov
    return any(not line.get('models') for line in gov.pending_release_requests().values())


def _card_can_take() -> bool:
    """La place que le catalogue déclare au modèle (`vram_needed_gb`), libre au gouverneur ? Empreinte
    ou carte illisibles : on ne préchauffe pas (l'incertitude ne se résout jamais en occupant)."""
    from wama.common.services.resource_governor import effective_free_gb
    from wama.common.utils.auto_model import vram_needed_gb
    need = vram_needed_gb(LOCAL_MODEL)
    return bool(need) and effective_free_gb() >= need


def _warm_up() -> None:
    try:
        while _release_requested():
            time.sleep(CARD_POLL_S)
        if not _card_can_take():
            logger.info('Pas de place pour %s : prêt sans préchauffage', LOCAL_MODEL)
            return
        _loading.set()
        _, error = local_chat(WARM_UP_PROMPT, temperature=None, timeout=300)
        if error:
            logger.warning('Préchauffage en échec : %s', error)
        else:
            logger.info('Préchauffage terminé — service prêt')
    except Exception:
        logger.exception('Préchauffage en échec — chaque demande dira ce qui manque')
    finally:
        _loading.clear()
        _ready.set()


@app.on_event("startup")
def _startup() -> None:
    # En tâche de fond, pour qu'uvicorn serve /health aussitôt (« loading » jusque-là).
    threading.Thread(target=_warm_up, daemon=True, name='translation-warm-up').start()
    try:
        from wama.common.services.resource_governor import Tenant, start_release_listener
        start_release_listener(Tenant(TRANSLATION_SERVICE, unload=_unload, is_busy=_is_busy,
                                      unload_model=lambda key: key == LOCAL_MODEL and _unload() > 0))
    except Exception:
        logger.warning('gouverneur de ressources non initialisé', exc_info=True)


def _status() -> str:
    return 'ok' if _ready.is_set() else 'loading'


@app.get("/health")
def health():
    return {'status': _status(), 'model': LOCAL_MODEL}


@app.post("/translate")
def translate(req: TranslateRequest):
    """Une consigne toute faite → `{text, error}`. Fonction SYNCHRONE : uvicorn l'exécute dans son
    pool de threads. 503 = fais-le sans moi, l'appelant le fait chez lui."""
    global _running
    if _status() != 'ok':
        raise HTTPException(status_code=503, detail={'status': _status(),
                                                     'message': 'service de traduction en démarrage'})
    with _running_lock:
        _running += 1
    try:
        text, error = local_chat(req.prompt, temperature=req.temperature, timeout=req.timeout)
        return {'text': text, 'error': error}
    finally:
        with _running_lock:
            _running -= 1
