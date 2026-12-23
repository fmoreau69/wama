"""
Le SQUELETTE commun d'un service WAMA (FastAPI sous uvicorn, boucle locale, `--workers 1`).

Demande de Fabien, 2026-12-19 : « que tous les services aient un fonctionnement le plus proche et
commun possible ». Six services (voix, vectorisation, confidentialité, TensorFlow, traduction, service
d'un environnement) recopiaient le même amorçage, et divergeaient là où rien ne le justifiait :
  • l'état « loading » et son 503 : quatre écritures (un booléen sous verrou, trois `Event`) ;
  • « occupé » : un compteur dans quatre services, mais seul le service de voix le DISAIT au gouverneur
    (`mark_busy`) — `gpu_is_busy` ne voyait pas une détection de confidentialité en cours ;
  • le battement des réservations (`start_reservation_heartbeat`) : voix et environnements seuls —
    les détecteurs de confidentialité et les modèles TensorFlow, déclarés au gouverneur par leur
    contrat, sortaient du registre au bout du TTL (une heure) en restant sur la carte.

    state = ServiceState('privacy_service')
    state.start(app, warm_up=_warm_up,
                tenant=lambda: contract_tenant(PRIVACY_SERVICE, is_busy=state.is_busy))
    @app.get('/health')  → state.health(detectors=…)
    @app.post('/detect') → state.require_ready('…') ; with state.working(): …

Ce qui RESTE propre à un service, et s'y déclare : son préchauffage (`warm_up`), son tenant (absent
pour un service dont les poids sont à l'Ollama hôte — vectorisation, traduction : le gouverneur les
décharge lui-même, `resource_governor.release_ollama_host` —, le tenant du contrat sinon, ou le sien
quand libérer veut dire autre chose : la voix restaure ses temps réel, TensorFlow s'arrête), et un
état de plus quand il en a un (`stopping`, `misplaced`). La forme de `/health` est commune :
`{'status': …, <détails du service>}`.

Importable sans Django initialisé (le service de voix et celui de vectorisation n'en ont pas).
"""
from __future__ import annotations

import logging
import os
import threading
from contextlib import contextmanager

logger = logging.getLogger(__name__)


def service_logger(tag: str, name: str) -> logging.Logger:
    """Le journal d'un service : `<date> [TAG] NIVEAU message`, la forme que lisent les journaux de
    `logs/` et la surveillance."""
    logging.basicConfig(level=logging.INFO, format=f"%(asctime)s [{tag}] %(levelname)s %(message)s")
    return logging.getLogger(name)


def setup_django(**environ) -> None:
    """Initialise Django sur les réglages de WAMA (même base, même Redis, même gouverneur), après les
    variables d'amorce que le service exige (`USE_TF='0'` : transformers n'importe pas TensorFlow).
    Le plafond CUDA se pose alors au premier import de torch (`CommonConfig.ready`)."""
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'wama.settings')
    for name, value in environ.items():
        os.environ.setdefault(name, value)
    import django
    django.setup()


def relay_model_loads(app) -> None:
    """Chaque réponse du service dit les secondes de chargement de modèle VÉCUES pendant elle
    (`model_loads.LOAD_HEADER`) : l'appel commun les relaie au worker (`service_calls`), dont la durée
    max de l'étape ne les compte pas (décision de Fabien du 2026-12-22, « hors temps de chargement du
    modèle »). Une fenêtre par requête (`model_loads.window`) : celle qui a chargé, et celle qui
    attendait derrière le verrou du même chargement (2026-12-23). Posé par `ServiceState.start` :
    tous les services du squelette."""
    from wama.common.utils import model_loads

    @app.middleware('http')
    async def count_model_loads(request, call_next):
        with model_loads.window() as lived:
            response = await call_next(request)
        if lived.seconds:
            response.headers[model_loads.LOAD_HEADER] = f'{lived.seconds:.3f}'
        return response


class ServiceState:
    """L'état d'un service — prêt, en préchauffage, au travail — et ce qu'il en DIT : à `/health`, par
    un 503 tant qu'il n'est pas prêt, et au gouverneur (« occupé », `mark_busy`)."""

    def __init__(self, name: str, *, extra_status=None):
        #: Sa clé au registre des sources (`tts_service`, `privacy_service`…).
        self.name = name
        #: Posé quand le préchauffage est fini — réussi ou non : un échec se dit à chaque demande.
        self.ready = threading.Event()
        #: Posé pendant qu'il CHARGE (il est alors occupé : il ne se décharge pas sous lui-même).
        self.loading = threading.Event()
        self._extra_status = extra_status
        self._warm_up = self._tenant = self._on_startup = None
        self._working = 0
        self._lock = threading.Lock()

    # ── Ce qu'il dit ────────────────────────────────────────────────────────────────────────────

    def status(self) -> str:
        """`ok`, `loading`, ou l'état propre que le service déclare (`stopping`, `misplaced`)."""
        extra = self._extra_status() if self._extra_status else None
        if extra:
            return extra
        return 'ok' if self.ready.is_set() else 'loading'

    def health(self, **details) -> dict:
        return {'status': self.status(), **details}

    def refusal(self, message: str, status: str | None = None):
        """Le 503 commun : `{'detail': {'status', 'message'}}` — ce que `service_calls` lit."""
        from fastapi import HTTPException
        return HTTPException(status_code=503, detail={'status': status or self.status(),
                                                      'message': message})

    def require_ready(self, message: str) -> None:
        if self.status() != 'ok':
            raise self.refusal(message)

    # ── Au travail ──────────────────────────────────────────────────────────────────────────────

    def is_busy(self) -> bool:
        with self._lock:
            return self.loading.is_set() or self._working > 0

    def begin(self) -> None:
        """Un travail commence (une synthèse en flux le commence et le finit dans deux fonctions)."""
        with self._lock:
            self._working += 1
            first = self._working == 1
        if first:
            try:
                from wama.common.services.resource_governor import mark_busy
                mark_busy()
            except Exception:
                logger.debug('[%s] occupation non déclarée', self.name, exc_info=True)

    def end(self) -> None:
        with self._lock:
            self._working = max(0, self._working - 1)
            idle = self._working == 0
        if idle:
            try:
                from wama.common.services.resource_governor import clear_busy
                clear_busy()
            except Exception:
                logger.debug('[%s] fin d\'occupation non déclarée', self.name, exc_info=True)

    @contextmanager
    def working(self):
        self.begin()
        try:
            yield
        finally:
            self.end()

    # ── Démarrage ───────────────────────────────────────────────────────────────────────────────

    def run_warm_up(self, prepare) -> None:
        """`prepare()` ici même, puis prêt — réussi ou non. Il pose `self.loading` quand il charge
        vraiment (après avoir attendu la carte, s'il le faut)."""
        try:
            prepare()
        except Exception:
            logger.exception('[%s] préchauffage en échec — chaque demande dira ce qui manque',
                             self.name)
        finally:
            self.loading.clear()
            self.ready.set()

    def start(self, app, *, warm_up=None, tenant=None, on_startup=None) -> None:
        """Le démarrage commun, posé sur `app` (`startup`, au démarrage d'uvicorn) : `on_startup()` (ce
        qui doit précéder, ex. la carte de TensorFlow), le préchauffage en tâche de fond — uvicorn
        sert `/health` aussitôt, « loading » jusque-là —, puis, s'il tient des modèles (`tenant` :
        une fonction qui rend son `Tenant`), le battement de ses réservations et l'écoute des
        demandes de libération. Sans préchauffage, il est prêt dès sa déclaration."""
        self._warm_up, self._tenant, self._on_startup = warm_up, tenant, on_startup
        if warm_up is None:
            self.ready.set()
        app.on_event('startup')(self.startup)
        relay_model_loads(app)

    def startup(self) -> None:
        if self._on_startup is not None:
            self._on_startup()
        if self._warm_up is not None:
            threading.Thread(target=self.run_warm_up, args=(self._warm_up,), daemon=True,
                             name=f'{self.name}-warm-up').start()
        if self._tenant is not None:
            try:
                from wama.common.backends.base import start_reservation_heartbeat
                from wama.common.services.resource_governor import start_release_listener
                start_reservation_heartbeat()
                start_release_listener(self._tenant())
            except Exception:
                logger.warning('[%s] gouverneur de ressources non initialisé', self.name,
                               exc_info=True)
