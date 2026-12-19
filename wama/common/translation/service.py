"""
WAMA — service de TRADUCTION (FastAPI) : le traducteur LOCAL, dans son processus.

Le moteur existe depuis 2026-07 (`common/utils/translator.py`, `TranslatorService`, couche LLM,
`WAMA_LLM.md §2bis`) ; l'app Translator, le pipeline de prompts, la recherche par contenu et
l'assistant s'en servent. Ce service lui donne ce que les autres services de WAMA ont (demande de
Fabien, 2026-12-19 : « un alignement parfait entre tous les services ») : une ligne dans la liste des
services du model manager, lancée, arrêtée et relancée à la main, une surveillance. Squelette commun
des services : `common/services/service_app.py`.

Ce qu'il exécute : la consigne DÉJÀ faite par le client (`translation/service_client.py`), par le
traducteur local (`translator.local_chat`, `LOCAL_MODEL`). Les poids sont à l'Ollama hôte, comme
pour le service de vectorisation : le service n'est le TENANT d'aucun modèle. La résidence suit le
`keep_alive` du gouverneur (`pipeline_keep_alive`), et c'est le gouverneur qui décharge l'Ollama hôte
quand une tâche réclame la carte (`resource_governor.release_ollama_host`) — un tenant ici en était
un second chemin (retiré le 2026-12-19). Un modèle distant ne passe jamais par ici : sa garde
(compte, clé, confidentialité) vit chez l'appelant.

HORS de la liste de démarrage (décision de Fabien, 2026-12-19 : « à la demande », 7,5 Go de carte
quand il traduit) : le premier appelant qui le trouve éteint le demande, la page le lance. Au
démarrage il préchauffe le modèle — si la carte en a la place et qu'aucune tâche ne la réclame.

Usage (depuis la racine du dépôt) :
    python -m uvicorn wama.common.translation.service:app --host 127.0.0.1 --port 8005 --workers 1

Boucle locale SEULE : aucune authentification, il voit les textes à traduire.
"""
import sys
import time
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))   # racine du dépôt

from wama.common.services.service_app import ServiceState, service_logger, setup_django  # noqa: E402

logger = service_logger('TRANSLATION', 'translation_service')
setup_django()

from fastapi import FastAPI  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from wama.common.translation.service_client import TRANSLATION_SERVICE  # noqa: E402
from wama.common.utils.translator import LOCAL_MODEL, local_chat  # noqa: E402

app = FastAPI(title="WAMA Translation Service", version="1.0")
state = ServiceState(TRANSLATION_SERVICE)

#: Attente entre deux regards sur la carte, quand une demande de libération la tient.
CARD_POLL_S = 5.0
#: Ce que le préchauffage traduit : le plus court qui charge le modèle.
WARM_UP_PROMPT = "Traduis le texte suivant dans la langue de code ISO 639-1 « en ».\n\nbonjour"


class TranslateRequest(BaseModel):
    prompt: str
    temperature: Optional[float] = None
    timeout: float = 120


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
    while _release_requested():
        time.sleep(CARD_POLL_S)
    if not _card_can_take():
        logger.info('Pas de place pour %s : prêt sans préchauffage', LOCAL_MODEL)
        return
    state.loading.set()
    _, error = local_chat(WARM_UP_PROMPT, temperature=None, timeout=300)
    if error:
        logger.warning('Préchauffage en échec : %s', error)
    else:
        logger.info('Préchauffage terminé — service prêt')


state.start(app, warm_up=_warm_up)


@app.get("/health")
def health():
    return state.health(model=LOCAL_MODEL)


@app.post("/translate")
def translate(req: TranslateRequest):
    """Une consigne toute faite → `{text, error}`. Fonction SYNCHRONE : uvicorn l'exécute dans son
    pool de threads. 503 = fais-le sans moi, l'appelant le fait chez lui."""
    state.require_ready('service de traduction en démarrage')
    with state.working():
        text, error = local_chat(req.prompt, temperature=req.temperature, timeout=req.timeout)
    return {'text': text, 'error': error}
