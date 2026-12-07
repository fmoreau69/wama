"""
WAMA — le service d'un ENVIRONNEMENT secondaire (FastAPI) : la glu des process dont le modèle
s'exécute dans cet environnement (dérivé de ce qu'il exige, `environment_runner.model_environment`),
exécutée avec le Python de son venv.

Un module pour TOUS les environnements (décision A de Fabien, 2026-11-11 : un service par
environnement, le worker `gpu` reste le seul ordonnanceur). La surveillance le lance avec le Python
de l'environnement (`scripts/wama_services.sh`, `wama_environment_services`) ; il se reconnaît à
son venv (`service_supervision.process_environment`). Rien ne le déclare à la main : sa clé, son
port et sa source se dérivent de `WAMA_ENVIRONMENTS`.

Il fait `django.setup()` sur les réglages de WAMA : même base, même Redis, même gouverneur, mêmes
médias — une glu s'y exécute comme dans un worker. Comme un worker `gpu` (`wama/celery.py`), il est
borné sur la carte (plafond posé au premier import de torch, `CommonConfig.ready`), il garde ses
réservations vivantes (`start_reservation_heartbeat`) et se déclare TENANT : il rend ses modèles
quand une autre tâche demande la carte, jamais pendant qu'il travaille. Ses travaux suivent le
contrat long (`common/services/service_jobs.py`), un à la fois.

Usage (depuis la racine du dépôt, avec le Python de l'environnement) :
    <venv>/bin/python -m uvicorn wama.common.environment_service.service:app \\
        --host 127.0.0.1 --port <8010 + rang> --workers 1

Boucle locale SEULE, aucune authentification. `--workers 1` : deux processus tiendraient deux fois
les modèles.
"""
import logging
import os
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s [ENVIRONMENT] %(levelname)s %(message)s")
logger = logging.getLogger("environment_service")

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))   # racine du dépôt
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')

import django  # noqa: E402

django.setup()

from fastapi import FastAPI  # noqa: E402

from wama.common.services.environment_runner import GLUE_JOB, glue_handler  # noqa: E402
from wama.common.services.service_jobs import JobBoard  # noqa: E402
from wama.common.utils.service_supervision import (environment_service,  # noqa: E402
                                                   process_environment)

#: L'environnement de CE processus, et la clé de son service — '' si le service tourne hors d'un
#: environnement secondaire déclaré (lancé à la main avec un autre Python) : `/health` le dit.
ENVIRONMENT = process_environment()
SERVICE = environment_service(ENVIRONMENT) if ENVIRONMENT else ''

app = FastAPI(title="WAMA Environment Service", version="1.0")
board = JobBoard({GLUE_JOB: glue_handler})
# Hors d'un environnement déclaré, AUCUN travail n'est accepté : une glu y tournerait avec le
# mauvais Python (`POST /jobs` répond 404, le worker le dit).
if SERVICE:
    board.mount(app)


@app.on_event("startup")
def _startup() -> None:
    if not SERVICE:
        logger.error("Ce Python (%s) n'est celui d'aucun environnement secondaire déclaré "
                     "(scripts/wama_services.sh, WAMA_ENVIRONMENTS)", sys.prefix)
        return
    logger.info("Service de l'environnement « %s » (%s)", ENVIRONMENT, sys.prefix)
    try:
        from wama.common.backends.base import start_reservation_heartbeat
        start_reservation_heartbeat()
    except Exception:
        logger.warning("battement des réservations non lancé", exc_info=True)
    try:
        from wama.common.services.resource_governor import contract_tenant, start_release_listener
        start_release_listener(contract_tenant(SERVICE, is_busy=board.busy))
    except Exception:
        logger.warning("gouverneur de ressources non initialisé", exc_info=True)


@app.get("/health")
def health():
    """`ok` quand il est le service d'un environnement déclaré ; `misplaced` sinon (la surveillance le
    lit comme un service qui répond : l'erreur est dans son journal)."""
    return {'status': 'ok' if SERVICE else 'misplaced', 'environment': ENVIRONMENT,
            'busy': board.busy()}
