"""
L'APPEL COMMUN d'un service WAMA (uvicorn, boucle locale) — ce que chaque client faisait à sa façon.

Demande de Fabien, 2026-12-19 : « que tous les services aient un fonctionnement le plus proche et
commun possible ». Six clients (voix, vectorisation, confidentialité, TensorFlow, traduction, travaux
longs des environnements) recopiaient le même appel : adresse et proxy tirés du registre des sources
(`external_sources.base_url` / `proxies_for`), délai de connexion court, service éteint DEMANDÉ à la
surveillance (`service_supervision.ask_for_service`), 503 lu comme « pas maintenant », autre statut
comme une erreur. Un seul — celui de la traduction — tenait la règle du côté autorisé.

    response = call_service('vector_service', '/embed', json=…, timeout=60)

Ce que l'appel lève, UNE famille pour tous (`ServiceUnavailable`) :
  • `ServiceAbsent`  — injoignable : la surveillance est priée de le lancer (`asked`) ; ou processus
                       de TESTS : ni réseau ni demande ;
  • `ServiceLoading` — 503 : il démarre, il s'arrête, ou il n'a pas la place (`status` le dit) ;
  • `ServiceTimeout` — délai de lecture dépassé ;
  • `ServiceFailed`  — tout autre statut d'erreur (`status_code`, `detail`).
Ce que chaque client en FAIT reste sa politique, déclarée chez lui : le même moteur sur place (vecteurs,
confidentialité, TensorFlow, traduction), une erreur que l'appelant traite (voix), une tâche qui attend
(travaux longs). Ces politiques diffèrent pour une raison écrite dans chaque client ; l'appel, non.

UN PROCESSUS DE TESTS N'ATTEINT AUCUN SERVICE (la règle de `runtime_side` pour le broker, 2026-09-29,
étendue aux services — elle ne vivait que dans le client de traduction) : un test qui appelait un
client sans le simuler interrogeait le service en marche sur la machine, et un service éteint lui
faisait écrire une demande de lancement dans le vrai `logs/`. Un test qui SIMULE un service le dit
(`simulated_services`, ci-dessous), puis simule `requests.post` comme avant.

Importable sans Django initialisé : tout se résout à l'appel.
"""
from __future__ import annotations

import logging

logger = logging.getLogger(__name__)

#: Délai de CONNEXION d'un appel : la boucle locale répond en millisecondes, ou pas du tout.
CONNECT_TIMEOUT_S = 2


class ServiceUnavailable(RuntimeError):
    """Le service n'a pas rendu de réponse utilisable. `service` le nomme."""

    def __init__(self, service: str, message: str):
        super().__init__(message)
        self.service = service


class ServiceAbsent(ServiceUnavailable):
    """Injoignable. `asked` : la surveillance a été priée de le lancer (faux hors du côté autorisé)."""

    def __init__(self, service: str, message: str, *, asked: bool):
        super().__init__(service, message)
        self.asked = asked


class ServiceLoading(ServiceUnavailable):
    """503 : pas maintenant. `status` vient du service (`loading`, `stopping`, `no_room`…)."""

    def __init__(self, service: str, message: str, *, status: str = 'loading'):
        super().__init__(service, message)
        self.status = status


class ServiceTimeout(ServiceUnavailable):
    """Le délai de lecture est dépassé."""


class ServiceFailed(ServiceUnavailable):
    """Tout autre statut d'erreur : le service a refusé ou échoué (`detail` : ce qu'il en dit)."""

    def __init__(self, service: str, message: str, *, status_code: int, detail: str = ''):
        super().__init__(service, message)
        self.status_code = status_code
        self.detail = detail


def services_reachable() -> bool:
    """Ce processus atteint-il les VRAIS services ? Tout processus, sauf un processus de TESTS
    (`runtime_side.running_tests`, lu par les réglages : `WAMA_RUNNING_TESTS`). Un processus Windows
    les atteint comme avant : la boucle locale de WSL lui est ouverte."""
    try:
        from django.conf import settings
        if settings.configured:
            return not getattr(settings, 'WAMA_RUNNING_TESTS', False)
    except Exception:
        pass
    from wama.common.services.runtime_side import running_tests
    return not running_tests()


def simulated_services():
    """Pour un test qui SIMULE les services (`requests.post` remplacé) : l'appel commun le laisse
    passer. Décorateur de classe ou de méthode, ou gestionnaire de contexte."""
    from unittest import mock
    # `new=` : en décorateur, aucun argument n'est ajouté à la méthode de test.
    return mock.patch(f'{__name__}.services_reachable', new=lambda: True)


def _detail(response) -> tuple[str, str]:
    """(statut, message) d'une réponse d'erreur — FastAPI enveloppe `{"detail": {...}}` ou un texte."""
    try:
        body = response.json()
    except Exception:
        return '', (response.text or '')[:200]
    detail = body.get('detail', body) if isinstance(body, dict) else body
    if isinstance(detail, dict):
        return str(detail.get('status') or ''), str(detail.get('message') or detail)
    return '', str(detail)[:200]


def _relay_model_loads(response) -> None:
    """Le service a chargé un modèle pour cette réponse (`service_app.relay_model_loads`) : ce
    temps-là ne compte pas dans la durée max de l'étape qui l'a demandé (décision de Fabien du
    2026-12-22). Une réponse simulée sans en-têtes n'a rien à dire."""
    try:
        from wama.common.utils import model_loads
        seconds = (getattr(response, 'headers', None) or {}).get(model_loads.LOAD_HEADER)
    except Exception:
        return
    if isinstance(seconds, str) and seconds:
        model_loads.note(seconds)


def call_service(service: str, path: str, *, timeout: float, method: str = 'post',
                 connect_timeout: float = CONNECT_TIMEOUT_S, ask: bool = True, check: bool = True,
                 relay_loads: bool = True, **kwargs):
    """UN appel à `service` (clé du registre des sources) sur `path` → la réponse `requests`.

    `check=False` rend la réponse quel que soit son statut (le contrat des travaux longs lit ses 404
    et 503 lui-même). `ask=False` : un service injoignable n'est PAS demandé (la sonde d'un travail
    en cours : un service tombé pendant le travail l'a perdu, `service_jobs.JobLost`).
    `relay_loads=False` : le chargement vécu par la réponse n'est PAS relayé (`_relay_model_loads`) —
    le contrat des travaux longs le relaie par le travail lui-même (`Job.load_s`) ; sa sonde, ouverte
    pendant le chargement du travail, le compterait une seconde fois (2026-12-23). Les autres
    arguments vont à `requests` (`json`, `data`, `params`, `headers`, `stream`).
    `requests.post` reste le point d'appel d'un POST : c'est lui que les tests simulent."""
    import requests

    if not services_reachable():
        raise ServiceAbsent(service, f'service « {service} » hors d\'atteinte d\'un processus de tests',
                            asked=False)
    from wama.common.external_sources import base_url, proxies_for
    url = f'{base_url(service)}{path}'
    send = requests.post if method == 'post' else (lambda *a, **k: requests.request(method, *a, **k))
    try:
        response = send(url, proxies=proxies_for(service), timeout=(connect_timeout, timeout),
                        **kwargs)
    except requests.ConnectionError:
        asked = False
        if ask:
            from wama.common.utils.service_supervision import ask_for_service
            ask_for_service(service)
            asked = True
        logger.info('[%s] injoignable à %s%s', service, url,
                    ' — lancement demandé à la surveillance' if asked else '')
        raise ServiceAbsent(service, f'service « {service} » injoignable à {url}'
                            + (' : lancement demandé' if asked else ''), asked=asked) from None
    except requests.Timeout:
        raise ServiceTimeout(service, f'service « {service} » : délai dépassé ({timeout} s)') from None
    if relay_loads:
        _relay_model_loads(response)
    if not check or response.status_code < 400:
        return response
    status, message = _detail(response)
    if response.status_code == 503:
        raise ServiceLoading(service, message or f'service « {service} » indisponible pour le moment',
                             status=status or 'loading')
    raise ServiceFailed(service, f'service « {service} » : HTTP {response.status_code} '
                                 f'({message or response.reason})',
                        status_code=response.status_code, detail=message)
