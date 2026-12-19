"""
Client COMMUN du service TensorFlow (`service.py`, uvicorn 127.0.0.1:8004). Même patron que les
clients de voix, de vectorisation et de confidentialité : tout le monde passe par ici.

    run('face-analysis', engine='deepface', models=[…], image=<ndarray>, options={…}) → dict | None

Service éteint, en démarrage, ou sans place sur la carte ⇒ le MÊME moteur s'exécute dans ce processus,
TensorFlow tenu HORS de la carte (`runtime`, décision du 2026-11-08) : on perd la vitesse, pas le
résultat. Service éteint, ce processus le DEMANDE (l'appel commun des services,
`common/services/service_calls.call_service`) : la surveillance le relance, et les images suivantes
repartent vers lui.

L'image part en `.npy`, sans perte : c'est le tableau que le moteur recevait quand il tournait dans
l'appelant. Un JPEG aurait changé les résultats.
"""
from __future__ import annotations

import io
import json
import logging
from typing import Iterable, Optional

from . import engine as local_engine

logger = logging.getLogger(__name__)

#: Le délai d'UNE demande. Il couvre le premier chargement de l'âge ou du genre, à la demande.
TIMEOUT_S = 180


class TensorFlowServiceError(RuntimeError):
    """Le service a répondu par une erreur : l'analyse a échoué, ce n'est pas « rien trouvé »."""


def run(task: str, *, engine: str, models: Iterable[str], image, options: Optional[dict] = None,
        timeout: float = TIMEOUT_S) -> Optional[dict]:
    """La réponse fusionnée des `models` sur `image`, par le service ou par le moteur en processus."""
    import numpy as np

    from wama.common.backends.tensorflow_base import TENSORFLOW_SERVICE
    from wama.common.services.service_calls import (ServiceAbsent, ServiceFailed, ServiceLoading,
                                                    ServiceTimeout, call_service)

    models = list(models)
    buffer = io.BytesIO()
    np.save(buffer, image, allow_pickle=False)
    params = json.dumps({'task': task, 'engine': engine, 'models': models, 'options': options or {}})
    try:
        response = call_service(TENSORFLOW_SERVICE, '/run', timeout=timeout,
                                params={'params': params}, data=buffer.getvalue(),
                                headers={'Content-Type': 'application/octet-stream'})
    except (ServiceAbsent, ServiceLoading, ServiceTimeout) as reason:
        logger.info('[tensorflow] %s — moteur exécuté dans ce processus', reason)
        return local_engine.run(task, engine, models, image, options)
    except ServiceFailed as failure:
        raise TensorFlowServiceError(str(failure)) from None
    return response.json()['result']
