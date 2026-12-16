# Gunicorn configuration file
import logging

# Server socket
bind = "0.0.0.0:8000"

# Worker processes - 4 stable workers, always available
workers = 4
worker_class = "gthread"
# 4 workers x 4 threads = 16 concurrent requests. 2 fils jusqu'au 2026-11-08 : gunicorn sert
# désormais `/media/` (sous la règle de lecture, `common/utils/media_serving.py`), qu'Apache
# servait seul — une vidéo lue tient un fil pendant tout son envoi.
threads = 4

# Timeout
# 120s to allow for first-request model loading via lazy imports
timeout = 120
graceful_timeout = 30
keepalive = 5

# Logging
accesslog = "logs/gunicorn-access.log"
errorlog = "logs/gunicorn-error.log"
loglevel = "info"
access_log_format = '%(h)s %(l)s %(u)s %(t)s "%(r)s" %(s)s %(b)s "%(f)s" "%(a)s"'

# Process naming
proc_name = "wama"

# Server mechanics
daemon = True
pidfile = "logs/gunicorn.pid"

# `daemon = True` redirige stdout/stderr vers /dev/null (gunicorn/util.py:daemonize),
# et `errorlog` ne reçoit QUE les logs propres de gunicorn. Sans cette ligne, tout ce
# que l'application écrit sur stderr est perdu — mesuré le 2026-08-24 : 11 réponses 500
# en 36 h, ZÉRO traceback dans gunicorn-error.log (494 lignes, dont les 52 [ERROR] ne
# sont que des `Worker was sent SIGTERM` de recyclage `max_requests`).
capture_output = True

# Restart workers after handling N requests (prevents memory leaks)
# 5000 depuis le 2026-10-27 (décision de Fabien) : à ~50 requêtes/min, 1000 faisait renaître un
# worker toutes les ~20 min, et chaque naissance ouvre ~3 min de préchauffage pendant lesquelles
# la conversation vocale et le premier tour de l'assistant sont lents (`WAMA_LLM.md`, L'ÉCOUTE).
# La garde contre les fuites reste : surveiller la mémoire des workers.
max_requests = 5000
max_requests_jitter = 250


# Worker lifecycle hooks
def post_fork(server, worker):
    """Un worker né APRÈS la première fournée (recyclage `max_requests`, remplacement après un
    délai dépassé) le dit à Django avant que l'application se charge : sa réconciliation « de
    démarrage » n'a pas lieu d'être (`model_manager.apps._dispatch_startup_sync`, 2026-10-11).
    `worker.age` numérote les workers dans l'ordre de leur création : 1 à `workers` au lancement."""
    import os
    if worker.age > server.num_workers:
        os.environ['WAMA_RECYCLED_WORKER'] = '1'


def post_worker_init(worker):
    """Called just after a worker has been initialized."""
    logger = logging.getLogger('gunicorn.error')
    logger.info(f"[Worker {worker.pid}] Worker initialized")

    # Préchauffage de l'assistant, EN ARRIÈRE-PLAN (2026-10-04) : le premier tour d'un worker
    # payait ~20 s d'`import litellm` puis ~10 s de caches de processus — après chaque relance
    # et à chaque recyclage `max_requests`. Un fil démon : le worker sert tout de suite.
    # Dans le WORKER et non dans le maître : Django n'est chargé qu'ici (pas de `preload_app`),
    # et l'importer dans le maître retarderait de 20 s l'ouverture du port à chaque relance.
    import threading

    def _warm():
        # La CARTE DES URL d'abord (2026-12-16, Fabien : « il vaut mieux avoir des lenteurs à la
        # relance que pendant l'utilisation ») : Django ne la charge qu'à la première requête, et
        # elle importe TOUTES les vues — ~20 à 85 s mesurés selon les imports lourds de l'époque,
        # payés par le premier visiteur de chaque worker. Chargée ici, en tâche de fond ; une requête
        # qui arrive pendant ce temps attend le même import, rien de plus.
        try:
            import time
            started = time.monotonic()
            from django.urls import get_resolver
            get_resolver().url_patterns
            logger.info(f"[Worker {worker.pid}] carte des URL chargée en "
                        f"{time.monotonic() - started:.1f} s")
        except Exception as e:
            logger.warning(f"[Worker {worker.pid}] préchargement des URL impossible : {e}")
        try:
            from wama.common.services.assistant_engine import warm_up
            logger.info(f"[Worker {worker.pid}] assistant préchauffé : {warm_up()}")
        except Exception as e:
            logger.warning(f"[Worker {worker.pid}] préchauffage de l'assistant impossible : {e}")
        finally:
            # La connexion ouverte par CE fil (lecture du catalogue) : hors du cycle
            # requête/réponse, personne d'autre ne la rendrait.
            try:
                from django.db import connections
                connections.close_all()
            except Exception:
                pass

    threading.Thread(target=_warm, name='wama-assistant-warm-up', daemon=True).start()
