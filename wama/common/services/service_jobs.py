"""
Le CONTRAT LONG d'un service : un travail se SOUMET, son état se SONDE, ⏹ passe par un canal à part.

Multi-venv (plan du 2026-11-11, `INFRA_WSL_VS_WINDOWS §Plan multi-venv`, avis du concile) : un
modèle qui vit dans un autre environnement tourne dans un SERVICE de cet environnement, et le worker
`gpu` reste le seul ordonnanceur. Un traitement y dure des minutes : jamais une requête HTTP qui
dure (un délai, un proxy ou une relance du serveur la coupent, et ⏹ ne l'atteint pas). Les trois
services de 2026 (voix, confidentialité, TensorFlow) n'ont que des appels courts ; ce module est le
contrat des longs, le même pour tous.

    côté SERVICE  board = JobBoard({'generate': handler}) ; board.mount(app)
                  POST /jobs {kind, payload} → {id}   GET /jobs/<id> → état   DELETE /jobs/<id> → ⏹
                  handler(payload, job) : `job.progress(pct, message)` lève `JobCancelled` après ⏹
    côté WORKER   run_job(service, kind, payload, heartbeat=ctx.progress) → le résultat

`run_job` est `process_control.run_child` à travers le réseau, et en garde la règle : toutes les
`poll_s` secondes il sonde l'état et appelle `heartbeat(pct, message)` — la progression de la glu,
qui lève `LaunchSuperseded` quand l'élément a été arrêté ou relancé ; à TOUTE sortie anticipée
(arrêt, délai, limite de durée du squelette, signal), le travail est arrêté côté service avant que
l'exception ne remonte. Un service éteint est DEMANDÉ à la surveillance (`ask_for_service`) et la
tâche attend sans tenir son worker (`ServiceNotReady`, la politique du squelette) ; un service qui
tombe pendant le travail le perd, et le dit (`JobLost`).

Charge utile et résultat sont du JSON : les fichiers voyagent par leur CHEMIN (le service lit le
même disque, sur les mêmes réglages). Les travaux d'un service passent UN À LA FOIS, dans l'ordre :
il est le tenant de ses modèles sur la carte (`resource_governor`), comme un worker `gpu`.
"""
from __future__ import annotations

import logging
import queue
import threading
import time
import uuid

logger = logging.getLogger(__name__)

#: Le rythme de la sonde du worker — celui de `run_child` (`process_control.CHILD_POLL_S`).
JOB_POLL_S = 2.0
#: Combien de temps un service garde l'état d'un travail FINI, pour la sonde qui le lira.
JOB_KEEP_S = 3600
#: Délais d'une requête du contrat (connexion, réponse) : chacune est courte par construction.
REQUEST_TIMEOUT = (2, 30)

QUEUED, RUNNING, DONE, FAILED, CANCELLED = 'queued', 'running', 'done', 'failed', 'cancelled'
FINISHED = (DONE, FAILED, CANCELLED)


class JobCancelled(Exception):
    """⏹ est arrivé : levée par `Job.progress` dans le traitement, qui s'arrête là."""


class JobFailed(RuntimeError):
    """Le service a terminé le travail en ÉCHEC (ou l'a arrêté) : son message dit pourquoi."""


class JobLost(RuntimeError):
    """Le service ne connaît plus le travail — il est tombé ou a été relancé pendant le traitement."""


# ── Côté SERVICE ─────────────────────────────────────────────────────────────────────────────


class Job:
    """Un travail soumis : ce que le traitement reçoit (`progress`, `cancelled`) et ce que la sonde lit."""

    def __init__(self, kind: str, payload: dict):
        self.id = uuid.uuid4().hex
        self.kind = kind
        self.payload = payload
        self.status = QUEUED
        self.pct = 0
        self.message = ''
        self.result = None
        self.error = ''
        self.finished_at = None
        #: Secondes de chargement de modèle vécues pendant le travail (`model_loads.window`) :
        #: le worker les sonde et en recule la durée max de son étape (2026-12-22).
        self.load_s = 0.0
        self._stop = threading.Event()

    @property
    def cancelled(self) -> bool:
        return self._stop.is_set()

    def progress(self, pct, message: str = None) -> None:
        """L'avancement du traitement (0–100) ; lève `JobCancelled` si ⏹ est arrivé — le traitement
        l'appelle à son rythme, comme une glu appelle `TaskContext.progress`."""
        if self._stop.is_set():
            raise JobCancelled()
        self.pct = max(0, min(100, int(pct)))
        if message is not None:
            self.message = str(message)

    def state(self) -> dict:
        return {'id': self.id, 'kind': self.kind, 'status': self.status, 'progress': self.pct,
                'message': self.message, 'result': self.result, 'error': self.error,
                'load_s': self.load_s}

    def _finish(self, status: str, **fields) -> None:
        for name, value in fields.items():
            setattr(self, name, value)
        self.status = status
        self.finished_at = time.monotonic()


class JobBoard:
    """Les travaux d'UN service : soumis, exécutés un à la fois dans l'ordre, sondés, arrêtés.
    `handlers` : `{kind: handler(payload, job) → résultat JSON}`."""

    def __init__(self, handlers: dict, *, keep_s: float = JOB_KEEP_S):
        self.handlers = dict(handlers)
        self.keep_s = keep_s
        self._jobs = {}
        self._lock = threading.Lock()
        self._pending = queue.Queue()
        self._runner = None

    def submit(self, kind: str, payload: dict) -> Job:
        """Met le travail en file. `KeyError` pour un `kind` que ce service ne sait pas traiter."""
        if kind not in self.handlers:
            raise KeyError(kind)
        job = Job(kind, payload or {})
        with self._lock:
            self._forget_old()
            self._jobs[job.id] = job
            if self._runner is None or not self._runner.is_alive():
                self._runner = threading.Thread(target=self._run_forever, daemon=True,
                                                name='service-jobs')
                self._runner.start()
        self._pending.put(job)
        return job

    def get(self, job_id: str):
        with self._lock:
            self._forget_old()
            return self._jobs.get(job_id)

    def cancel(self, job_id: str):
        """⏹ : un travail en file ne partira pas, un travail en cours s'arrête à sa prochaine
        progression. Rend le travail, ou None s'il est inconnu."""
        job = self.get(job_id)
        if job is None:
            return None
        job._stop.set()
        if job.status == QUEUED:
            job._finish(CANCELLED, message='arrêté avant de commencer')
        return job

    def busy(self) -> bool:
        """Un travail est-il en cours ou en file ? Le « je sers » du tenant
        (`resource_governor.Tenant.is_busy`) : le service ne rend pas ses modèles sous un travail."""
        with self._lock:
            return any(job.status in (QUEUED, RUNNING) for job in self._jobs.values())

    def _forget_old(self) -> None:
        now = time.monotonic()
        for job_id in [key for key, job in self._jobs.items()
                       if job.finished_at is not None and now - job.finished_at > self.keep_s]:
            del self._jobs[job_id]

    def _run_forever(self) -> None:
        while True:
            self.run_one(self._pending.get())

    def run_one(self, job: Job) -> None:
        """Exécute un travail et pose son état final — jamais une exception qui tuerait la file."""
        if job.status != QUEUED:
            return
        job.status = RUNNING
        try:
            result = self.handlers[job.kind](job.payload, job)
        except JobCancelled:
            job._finish(CANCELLED, message='arrêté')
        except Exception as exc:  # noqa: BLE001 — l'échec du travail se DIT dans son état
            logger.exception('[jobs] « %s » en échec', job.kind)
            job._finish(FAILED, error=f'{type(exc).__name__}: {exc}')
        else:
            if job.cancelled:
                job._finish(CANCELLED, message='arrêté')
            else:
                job._finish(DONE, result=result, pct=100)

    def mount(self, app) -> None:
        """Les trois routes du contrat sur l'application FastAPI du service."""
        from fastapi import Body, HTTPException

        @app.post('/jobs')
        def submit_job(body: dict = Body(...)):
            try:
                job = self.submit(str(body.get('kind') or ''), body.get('payload') or {})
            except KeyError:
                raise HTTPException(status_code=404,
                                    detail=f"traitement inconnu de ce service : {body.get('kind')!r}")
            return {'id': job.id}

        @app.get('/jobs/{job_id}')
        def job_state(job_id: str):
            job = self.get(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail='travail inconnu')
            return job.state()

        @app.delete('/jobs/{job_id}')
        def stop_job(job_id: str):
            job = self.cancel(job_id)
            if job is None:
                raise HTTPException(status_code=404, detail='travail inconnu')
            return job.state()


# ── Côté WORKER ──────────────────────────────────────────────────────────────────────────────


def _request(service: str, method: str, path: str, **kwargs):
    """Une requête COURTE du contrat vers `service`, par l'appel commun des services
    (`service_calls.call_service` : adresse et proxy du registre des sources, aucun service atteint
    depuis un processus de tests). Elle rend la réponse quel que soit son statut : le contrat lit ses
    404 et 503 lui-même. Seule la SOUMISSION demande un service éteint à la surveillance ; une sonde
    qui ne l'atteint plus dit un travail perdu (`JobLost`)."""
    from wama.common.services.service_calls import call_service
    submit = method == 'POST' and path == '/jobs'
    # Le chargement fait là-bas arrive par le travail (`Job.load_s`, `run_job(loaded=…)`), une fois :
    # l'en-tête de la sonde, ouverte pendant ce chargement, le dirait aussi (2026-12-23).
    return call_service(service, path, method=method.lower(), timeout=REQUEST_TIMEOUT[1],
                        connect_timeout=REQUEST_TIMEOUT[0], check=False, ask=submit,
                        relay_loads=False, **kwargs)


def _service_off(service: str, why: str, *, ask: bool = True):
    from wama.common.utils.task_skeleton import ServiceNotReady
    if ask:
        from wama.common.utils.service_supervision import ask_for_service
        ask_for_service(service)
    return ServiceNotReady(f'le service « {service} » {why} : relancé à la demande, la tâche attend')


def run_job(service: str, kind: str, payload: dict, *, heartbeat=None,
            poll_s: float = JOB_POLL_S, timeout: float = None, stuck=None, loaded=None):
    """Soumet le travail `kind` au service `service`, le suit jusqu'à sa fin et rend son résultat.

    `heartbeat(pct, message)` est appelé à chaque sonde (la progression de la glu, `ctx.progress`) —
    une sonde LENTE (le service occupé répond tard) le rappelle avec la dernière progression connue :
    ⏹ et le délai se voient quand même ; ce qu'il lève (⏹ : `LaunchSuperseded`) remonte après
    l'arrêt du travail côté service, comme toute sortie anticipée. Un travail qui ne s'arrête pas en
    `STOP_WAIT_S` est remis à `stuck(service, job_id)` (le service d'un environnement se relance),
    puis attendu de nouveau. `timeout` dépassé : `TimeoutError`. Service injoignable ou qui démarre :
    `ServiceNotReady` (le squelette re-livre la tâche). Échec ou arrêt côté service : `JobFailed` ;
    service tombé pendant le travail : `JobLost`. `loaded(secondes)` reçoit chaque chargement de
    modèle fait là-bas depuis la sonde précédente (`Job.load_s`) : le squelette en recule la durée
    max de l'étape, comme pour un chargement fait ici."""
    from wama.common.services.service_calls import ServiceAbsent, ServiceTimeout
    try:
        answer = _request(service, 'POST', '/jobs', json={'kind': kind, 'payload': payload})
    except ServiceAbsent:
        # L'appel commun l'a déjà demandé à la surveillance (hors d'un processus de tests).
        raise _service_off(service, 'est éteint', ask=False) from None
    if answer.status_code == 503:
        raise _service_off(service, 'démarre')
    if answer.status_code != 200:
        raise JobFailed(f'service « {service} » : HTTP {answer.status_code} ({answer.text[:200]})')
    job_id = answer.json()['id']
    deadline = time.monotonic() + timeout if timeout else None
    finished = False
    last = (0.0, None)
    seen_load_s = 0.0
    try:
        while True:
            time.sleep(poll_s)
            try:
                answer = _request(service, 'GET', f'/jobs/{job_id}')
            except ServiceAbsent:
                raise JobLost(f'le service « {service} » ne répond plus : travail perdu') from None
            except ServiceTimeout:
                # Un service OCCUPÉ répond lentement (`_health` le dit « occupé ») : rien de neuf,
                # mais le délai et ⏹ se lisent quand même (la dernière progression connue).
                answer = None
            if answer is not None:
                if answer.status_code == 404:
                    raise JobLost(f'le service « {service} » ne connaît plus ce travail '
                                  f'(relancé pendant le traitement ?)')
                state = answer.json()
                # Avant la fin : un chargement fait depuis la sonde précédente compte aussi quand le
                # travail finit dans l'intervalle (2026-12-23, relecteur au contexte neuf).
                load_s = float(state.get('load_s') or 0.0)
                if loaded is not None and load_s > seen_load_s:
                    loaded(load_s - seen_load_s)
                seen_load_s = max(seen_load_s, load_s)
                if state['status'] in FINISHED:
                    finished = True
                    if state['status'] == DONE:
                        return state['result']
                    raise JobFailed(state['error'] or state['message'] or state['status'])
                last = (state['progress'], state['message'] or None)
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError(f'« {kind} » sur « {service} » : délai de {timeout} s dépassé')
            if heartbeat is not None:
                heartbeat(*last)
    finally:
        if not finished:
            try:
                _request(service, 'DELETE', f'/jobs/{job_id}')
                if not _await_stop(service, job_id, poll_s) and stuck is not None:
                    stuck(service, job_id)
                    _await_stop(service, job_id, poll_s)
            except Exception:  # noqa: BLE001 — l'arrêt est tenté ; l'exception d'origine remonte
                logger.warning('[jobs] arrêt de %s sur « %s » non transmis', job_id, service,
                               exc_info=True)


#: Après un arrêt demandé, combien de temps le worker attend que le travail CESSE : la tâche ne rend
#: la carte (`task_finished`) et n'écrit son échec qu'une fois le traitement arrêté là-bas — qui ne
#: le voit qu'à sa PROCHAINE progression (d'où plus que la grâce d'un processus enfant,
#: `process_control.CHILD_GRACE_S`, qui reçoit un signal). Au-delà : `run_job(stuck=…)`.
STOP_WAIT_S = 60.0


def _await_stop(service: str, job_id: str, poll_s: float) -> bool:
    """Attend que le travail soit fini (ou oublié : service relancé). `True` s'il l'est."""
    from wama.common.services.service_calls import ServiceAbsent, ServiceTimeout
    deadline = time.monotonic() + STOP_WAIT_S
    while time.monotonic() < deadline:
        try:
            answer = _request(service, 'GET', f'/jobs/{job_id}')
        except ServiceTimeout:
            answer = None               # occupé : on sonde encore
        except ServiceAbsent:
            return True                 # plus personne n'écoute : plus rien ne calcule
        if answer is not None and (answer.status_code == 404
                                   or answer.json().get('status') in FINISHED):
            return True
        time.sleep(poll_s)
    logger.warning("[jobs] %s sur « %s » ne s'est pas arrêté en %d s", job_id, service, STOP_WAIT_S)
    return False
