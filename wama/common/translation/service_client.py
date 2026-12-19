"""
Client COMMUN du service de traduction (`service.py`, uvicorn 127.0.0.1:8005). Même patron que les
clients de voix, de vectorisation, de confidentialité et de TensorFlow : le traducteur LOCAL
(`translator.LOCAL_MODEL`) passe par ici.

    translate(<consigne>, temperature=…, timeout=…) → (texte, erreur) | None

None = « fais-le ici » : service éteint, en démarrage ou hors délai — l'appelant exécute le même
appel (`translator.local_chat`). Service éteint, ce processus le DEMANDE
(`service_supervision.ask_for_service`) : la surveillance le lance, il est hors de la liste de
démarrage (décision de Fabien du 2026-12-19 : « à la demande », il tient 7,5 Go de carte quand il
traduit). La consigne part TOUTE FAITE : le service ne connaît ni compte, ni glossaire, ni cache.
"""
from __future__ import annotations

import logging
from typing import Optional

logger = logging.getLogger(__name__)

#: Le nom du service : sa source déclarée, sa ligne dans `scripts/wama_services.sh`.
TRANSLATION_SERVICE = 'translation_service'


def service_url() -> str:
    from wama.common.external_sources import base_url
    return base_url(TRANSLATION_SERVICE)


def translate(prompt: str, *, temperature=None, timeout: float = 120) -> Optional[tuple]:
    """La réponse du traducteur local à `prompt` par le service, ou None (à faire ici)."""
    import requests

    from wama.common.external_sources import proxies_for
    from wama.common.services.runtime_side import running_tests
    from wama.common.utils.service_supervision import ask_for_service
    if running_tests():
        # Un processus de TEST n'atteint jamais le service réel (la règle de `runtime_side` pour le
        # broker) : il contournerait les simulations du moteur, et sa demande poserait le drapeau
        # dans le vrai `logs/` — la surveillance lancerait le service.
        return None
    try:
        response = requests.post(f'{service_url()}/translate',
                                 json={'prompt': prompt, 'temperature': temperature,
                                       'timeout': timeout},
                                 proxies=proxies_for(TRANSLATION_SERVICE), timeout=(2, timeout + 10))
    except requests.ConnectionError:
        logger.info('[translation] service injoignable à %s — traduction dans ce processus',
                    service_url())
        ask_for_service(TRANSLATION_SERVICE)
        return None
    except requests.Timeout:
        logger.warning('[translation] délai dépassé (%s s) — traduction dans ce processus', timeout)
        return None
    if response.status_code == 503:
        return None
    if response.status_code != 200:
        return None, f'service de traduction : HTTP {response.status_code} ({response.text[:200]})'
    answer = response.json()
    return answer.get('text'), answer.get('error')
