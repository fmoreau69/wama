"""
Client COMMUN du service de traduction (`service.py`, uvicorn 127.0.0.1:8005). L'appel est celui de
tous les services (`common/services/service_calls.call_service`) : le traducteur LOCAL
(`translator.LOCAL_MODEL`) passe par ici.

    translate(<consigne>, temperature=…, timeout=…) → (texte, erreur) | None

None = « fais-le ici » : service éteint (sa demande de lancement faite par l'appel commun), en
démarrage, hors délai, ou processus de tests — l'appelant exécute le même appel
(`translator.local_chat`). Le service est hors de la liste de démarrage (décision de Fabien du
2026-12-19 : « à la demande », il tient 7,5 Go de carte quand il traduit). La consigne part TOUTE
FAITE : le service ne connaît ni compte, ni glossaire, ni cache.
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

#: Le nom du service : sa source déclarée, sa ligne dans `scripts/wama_services.sh`.
TRANSLATION_SERVICE = 'translation_service'


def translate(prompt: str, *, temperature=None, timeout: float = 120) -> Optional[tuple]:
    """La réponse du traducteur local à `prompt` par le service, ou None (à faire ici)."""
    from wama.common.services.service_calls import (ServiceAbsent, ServiceFailed, ServiceLoading,
                                                    ServiceTimeout, call_service)
    try:
        response = call_service(TRANSLATION_SERVICE, '/translate', timeout=timeout + 10,
                                json={'prompt': prompt, 'temperature': temperature,
                                      'timeout': timeout})
    except (ServiceAbsent, ServiceLoading, ServiceTimeout) as reason:
        logger.info('[translation] %s — traduction dans ce processus', reason)
        return None
    except ServiceFailed as failure:
        return None, str(failure)
    answer = response.json()
    return answer.get('text'), answer.get('error')
