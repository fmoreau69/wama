#!/bin/bash
set -e

# ------------------------------------------------------
# MODE : full (défaut) ou fast (--fast)
# Usage :
#   ./start_wama_prod.sh          → démarrage complet (migrations + collectstatic + attente TTS)
#   ./start_wama_prod.sh --fast   → redémarrage rapide (skip collectstatic, AUCUN
#                                    préchargement TTS, TTS fire&forget)
# ------------------------------------------------------
FAST=0
for arg in "$@"; do
    [ "$arg" = "--fast" ] && FAST=1
done
[ $FAST -eq 1 ] && echo "=== Mode FAST activé (skip collectstatic, aucun préchargement TTS) ===" || true

# ------------------------------------------------------
# SERVICES LANCÉS AU DÉMARRAGE — la liste à ajuster
# ------------------------------------------------------
# Ceux-ci démarrent avec WAMA et la surveillance les relance s'ils tombent. Les autres services
# (`WAMA_SERVICES`, scripts/wama_services.sh) démarrent à la demande : au premier appelant, ou depuis
# le volet droit du model manager. Exporté : gunicorn et la surveillance en héritent.
export WAMA_SERVICES_AT_START="tts_service vector_service privacy_service"

# ------------------------------------------------------
# STOP DES PROCESS EXISTANTS
# ------------------------------------------------------
echo "=== Stopping old processes if any ==="
# La définition commune d'abord : l'arrêt lit les motifs des services qu'elle déclare.
PROJECT_DIR=/mnt/d/WAMA/web-app-for-media-automation
source $PROJECT_DIR/scripts/wama_services.sh
pkill -f "gunicorn wama.wsgi" || true
# La SURVEILLANCE des workers d'abord (scripts/worker_watchdog.sh) : laissée en vie, elle
# relancerait les workers que la ligne suivante arrête. Crochets : le motif ne se trouve pas
# lui-même.
pkill -f "scripts/[w]orker_watchdog.sh" || true
pkill -f "celery" || true
# Graceful stop: SIGTERM first, then wait, then SIGKILL
if pkill -f "$(wama_service_pattern tts_service)" 2>/dev/null; then
    sleep 3
    pkill -9 -f "$(wama_service_pattern tts_service)" 2>/dev/null || true
fi
# Les autres services : ceux que la définition commune DÉCLARE, quel que soit leur environnement
# (2026-11-11 — la liste écrite ici à la main n'aurait pas arrêté un service ajouté).
for s in $WAMA_SERVICES; do
    [ "$s" = tts_service ] || pkill -f "$(wama_service_pattern "$s")" || true
done
# Passerelle de canaux : on l'arrête ICI comme les autres, pour deux raisons —
#   • elle doit repartir sur le code du run courant (elle a l'ORM et les settings) ;
#   • la rotation des journaux plus bas exige les services ARRÊTÉS (renommer un fichier
#     encore ouvert ne détache pas le descripteur).
# Motif PRÉCIS (`manage.py run_gateway`) et pas `run_gateway` seul : le motif large tuerait
# n'importe quelle commande dont la ligne contient ce mot (un `pgrep -af run_gateway` de
# diagnostic, une session d'édition…).
pkill -f "manage.py run_gateway" || true
# Les deux serveurs MCP (surfaces « wama » et « wama-dev ») : MÊMES deux raisons que la
# passerelle. Ils n'étaient arrêtés par rien — la supervision plus bas ne les lance que s'ils
# n'existent pas. MESURÉ le 2026-10-23 : démarrés le 16/10, ils avaient survécu à toutes les
# relances et servaient encore les outils de jumelles retirées depuis (102 outils annoncés pour
# 90 au registre) — à Claude Code, aux IDE et à l'assistant. Crochets : le motif ne se trouve pas
# lui-même.
pkill -f "manage.py run_[m]cp_server" || true
pkill -f "redis-server" || true

sleep 2

# ------------------------------------------------------
# CONFIGURATION
# ------------------------------------------------------
VENV_DIR=$(wama_reference_venv)        # l'environnement de référence (scripts/wama_services.sh)
DJANGO_SETTINGS_MODULE=wama.settings
DJANGO_PORT=8000
GUNICORN_WORKERS=4
LOG_DIR=$PROJECT_DIR/logs

# Environnement d'exécution et lancement des workers : UNE définition, partagée avec la
# surveillance des workers (scripts/wama_services.sh — OLLAMA_HOST, TZ, sauvegarde distante).
wama_runtime_env
# Les demandes et les ordres sur un service datent du run précédent, dont les services viennent d'être arrêtés.
rm -f "$LOG_DIR"/service_wanted.* "$LOG_DIR"/service_stopped.* "$LOG_DIR"/service_held.* "$LOG_DIR"/service_launch.*
# De même la relance de WAMA demandée (c'est elle qui tourne) et les signes de vie des workers.
rm -f "$LOG_DIR"/wama_restart "$LOG_DIR"/worker_seen.*

# ------------------------------------------------------
# SUDO : `-n` en non-interactif, interactif quand il y a un TERMINAL
# ------------------------------------------------------
# `sudo -n` (jamais de prompt) est OBLIGATOIRE quand le script tourne sans terminal
# (session agent, cron) : un prompt invisible bloque la séquence — 16 min avant kill
# manuel le 2026-08-11. Mais ce même `-n` échoue dès que le cache sudo est vide, donc
# après CHAQUE redémarrage de WSL2 — précisément le moment où l'on relance la pile.
# Vécu le 2026-08-22 : PostgreSQL non démarré → `migrate` part en traceback psycopg de
# 60 lignes → pile morte, sans que la cause (« lance postgres ») soit lisible nulle part.
# On tranche donc sur la présence d'un terminal : lancé à la main → on a le DROIT de
# demander le mot de passe une fois ; sans terminal → on garde -n et on échoue proprement.
if [ -t 0 ]; then
    SUDO="sudo"
else
    SUDO="sudo -n"
fi

# Resync WSL2 clock (dérive après sleep/hibernate — source du "substantial drift" Celery)
# `-n` : sans credentials sudo en cache, échouer AU LIEU de demander un mot de passe — lancé
# en non-interactif (session Claude, cron), le prompt est invisible (2>/dev/null) et bloque
# la séquence de démarrage indéfiniment (vécu 2026-08-11 : 16 min avant kill manuel).
sudo -n hwclock -s 2>/dev/null || true

mkdir -p $LOG_DIR

# ------------------------------------------------------
# ACTIVER L'ENVIRONNEMENT VIRTUEL
# ------------------------------------------------------
cd $PROJECT_DIR
source $VENV_DIR/bin/activate

echo "=== Starting WAMA production script ==="

# ── WSL2 port forwarding fix ──────────────────────────────────────────────────
# WSL2's automatic port proxy Windows→WSL2 breaks silently after sleep/hibernate.
# Force-reset it via netsh so Apache (Windows) can always reach gunicorn at :8000.
# Boucle locale SEULE depuis le 2026-11-07 (audit de sécurité du 2026-11-06) : le seul client
# de cette règle est Apache (`ProxyPass … http://127.0.0.1:8000/`). Écoutée sur 0.0.0.0, elle
# ouvrait gunicorn au réseau sans passer par Apache. L'ancienne règle 0.0.0.0 est retirée au
# passage. Posée ici, gunicorn arrêté (plus haut) : `wslrelay` ne peut pas prendre le port avant elle.
WSL2_IP=$(hostname -I | awk '{print $1}')
if [ -n "$WSL2_IP" ]; then
    # Capture netsh output to detect elevation error (netsh writes it to stdout, not stderr)
    NETSH_OUT=$(cmd.exe /c "netsh interface portproxy delete v4tov4 listenport=8000 listenaddress=0.0.0.0 >nul 2>nul & netsh interface portproxy delete v4tov4 listenport=8000 listenaddress=127.0.0.1 >nul 2>nul & netsh interface portproxy add v4tov4 listenport=8000 listenaddress=127.0.0.1 connectport=8000 connectaddress=${WSL2_IP}" 2>/dev/null || true)
    if echo "$NETSH_OUT" | grep -qiE "lev|admin"; then
        echo "INFO: netsh portproxy requires admin rights — lance WSL2 en tant qu'administrateur"
        echo "      ou exécute une fois en admin : netsh interface portproxy delete v4tov4 listenport=8000 listenaddress=0.0.0.0"
        echo "      puis : netsh interface portproxy add v4tov4 listenport=8000 listenaddress=127.0.0.1 connectport=8000 connectaddress=${WSL2_IP}"
    else
        echo "WSL2 port proxy 127.0.0.1:8000 → ${WSL2_IP}:8000 configured"
    fi
fi
# ─────────────────────────────────────────────────────────────────────────────


# ------------------------------------------------------
# PostgreSQL
# ------------------------------------------------------
if ! pgrep -x "postgres" > /dev/null; then
    echo "=== Starting PostgreSQL ==="
    # -n : en non-interactif un prompt sudo serait invisible et bloquerait ici — mieux vaut
    # échouer avec un message clair (les migrations le signaleront aussitôt).
    $SUDO service postgresql start || echo "ERREUR: sudo indisponible pour lancer PostgreSQL — lancer 'sudo service postgresql start' a la main"
    sleep 3
else
    echo "PostgreSQL is already running."
fi

# Extension pgvector — prérequis des tables mémoire/RAG (cf. WAMA_MEMORY.md §7).
# POURQUOI ICI ET PAS DANS UNE MIGRATION : `.gitignore` exclut `**/migrations/0*.py`, donc la
# migration qui porte `VectorExtension()` n'est PAS versionnée — sur une base neuve elle est
# régénérée par `makemigrations`, qui ne devine pas l'extension, et `migrate` échouerait sur
# « type "vector" does not exist ». Le poser ici est le seul endroit VERSIONNÉ qui précède migrate.
# Idempotent (IF NOT EXISTS) ; exige un superuser à la première pose seulement.
$SUDO -u postgres psql -d "${WAMA_DB_NAME:-wama_db}" -c 'CREATE EXTENSION IF NOT EXISTS vector;' >/dev/null 2>&1 \
    || echo "AVERTISSEMENT: extension pgvector non verifiee (sudo indisponible) — si migrate echoue sur 'type vector does not exist', lancer 'sudo -u postgres psql -d wama_db -c \"CREATE EXTENSION vector;\"'"

# ── Postgres RÉPOND-il vraiment ? ────────────────────────────────────────────
# Contrôle AVANT `migrate`, sinon l'échec se présente sous la forme d'un traceback
# psycopg de 60 lignes qui noie la seule information utile : la base n'est pas lancée.
# `set -e` ferait de toute façon mourir le script ici — autant qu'il meure en le DISANT.
if ! pg_isready -h 127.0.0.1 -p 5432 -q; then
    echo ""
    echo "ERREUR: PostgreSQL ne repond pas sur 127.0.0.1:5432 — la pile ne peut pas demarrer."
    echo "  Lancer :   sudo service postgresql start"
    echo "  Puis   :   ./start_wama_prod.sh"
    echo "  (Cause habituelle : apres un redemarrage de WSL2 le cache sudo est vide, et ce"
    echo "   script refuse de bloquer sur un prompt invisible quand il tourne sans terminal.)"
    exit 1
fi

# ------------------------------------------------------
# REDIS
# ------------------------------------------------------
if ! pgrep -x "redis-server" > /dev/null; then
    echo "=== Starting Redis ==="
    redis-server --daemonize yes
else
    echo "Redis is already running."
fi

# Un Redis qui vient de démarrer recharge son instantané (`dump.rdb`, lu depuis /mnt/d) : tant
# qu'il charge, `ping` répond « LOADING », pas PONG. On attend la fin du chargement (2026-12-15 :
# le démarrage s'arrêtait sur un Redis sain, prêt quelques secondes plus tard).
redis_ready=0
for _ in $(seq 1 60); do
    if redis-cli ping 2>/dev/null | grep -q PONG; then
        redis_ready=1
        break
    fi
    sleep 1
done
if [ "$redis_ready" != 1 ]; then
    echo "Redis is not responding after 60 s! Exiting..."
    redis-cli ping
    exit 1
fi

# ------------------------------------------------------
# MIGRATIONS
# ------------------------------------------------------
echo "=== Applying Django migrations ==="
python manage.py migrate --settings=$DJANGO_SETTINGS_MODULE

# Seeds idempotents (rôles + politiques d'accès, mots-clés de prompt). get_or_create → sûrs à chaque démarrage.
echo "=== Seeding access policies + prompt keywords ==="
python manage.py seed_access --settings=$DJANGO_SETTINGS_MODULE || true
python manage.py seed_prompt_keywords --settings=$DJANGO_SETTINGS_MODULE || true

# ------------------------------------------------------
# JOURNAUX — rotation, PAS écrasement
# ------------------------------------------------------
# On DÉCALE les journaux du run précédent (X.log → X.log.1 → …) au lieu de les
# vider : après un crash, la trace qui l'explique doit survivre au redémarrage
# qui suit, sinon il faut reproduire le bug pour l'étudier (vécu 29/07/2026 :
# c'est celery-gpu.log conservé qui a identifié la boucle de crash WSL2).
# IMPÉRATIF : ici, services ARRÊTÉS (kill plus haut) et AVANT de les relancer —
# renommer un fichier encore ouvert ne détacherait pas le descripteur.
echo "=== Rotating logs (9 runs conservés) ==="
python manage.py rotate_logs --settings=$DJANGO_SETTINGS_MODULE || true

# ------------------------------------------------------
# PLAYWRIGHT CHROMIUM  (converter HTML→PDF fidèle)
# ------------------------------------------------------
# Le binaire navigateur + ses libs OS ne sont PAS couverts par pip (requirements).
# On les provisionne ici. Navigateur = cache Playwright par défaut
# (~/.cache/ms-playwright, régénérable — PAS un modèle, donc PAS dans AI-models).
# Idempotent : `install chromium` = no-op si présent ; marqueur pour l'apt (`--with-deps`,
# sudo, lent). NON BLOQUANT : si échec (réseau/proxy/sudo), le converter retombe sur
# WeasyPrint puis pandoc.
if python -c "import playwright" 2>/dev/null; then
    PW_DEPS_MARKER="$HOME/.cache/ms-playwright/.wama-os-deps-ok"
    if [ ! -f "$PW_DEPS_MARKER" ]; then
        echo "=== Provisioning Playwright Chromium (one-time : navigateur + libs apt) ==="
        # `--with-deps` invoque sudo apt en interne → même piège de prompt invisible en
        # non-interactif : ne le tenter que si sudo a des credentials en cache (sudo -n true).
        if sudo -n true 2>/dev/null && python -m playwright install --with-deps chromium; then
            mkdir -p "$(dirname "$PW_DEPS_MARKER")" && touch "$PW_DEPS_MARKER"
        else
            echo "WARN: 'playwright install --with-deps' a échoué (sudo/réseau/proxy) — tentative sans apt"
            python -m playwright install chromium || echo "WARN: Chromium indisponible → converter HTML→PDF via WeasyPrint (fallback)"
        fi
    else
        python -m playwright install chromium >/dev/null 2>&1 || true  # garde le navigateur, no-op si présent
    fi
fi

# ------------------------------------------------------
# STATIC FILES  (skipped in --fast mode)
# ------------------------------------------------------
if [ $FAST -eq 0 ]; then
    echo "=== Collecting static files ==="
    python manage.py collectstatic --noinput --settings=$DJANGO_SETTINGS_MODULE
else
    echo "=== Static files: skipped (--fast) ==="
fi

# ------------------------------------------------------
# GUNICORN
# ------------------------------------------------------
# Par le fichier de PID (`gunicorn_conf.py`) et non par `pgrep -f` : ce motif trouvait aussi toute autre
# commande qui le citait, et le démarrage sautait alors gunicorn (vécu le 2026-11-10).
if ! { [ -f "$LOG_DIR/gunicorn.pid" ] && kill -0 "$(cat "$LOG_DIR/gunicorn.pid")" 2>/dev/null; }; then
    echo "=== Starting Gunicorn ==="
    gunicorn wama.wsgi:application \
        --config gunicorn_conf.py \
        --env DJANGO_SETTINGS_MODULE=$DJANGO_SETTINGS_MODULE
else
    echo "Gunicorn is already running."
fi

# ------------------------------------------------------
# GPU/CUDA CLEANUP  (skipped in --fast mode)
# ------------------------------------------------------
if [ $FAST -eq 0 ]; then
    echo "=== Clearing GPU memory and CUDA cache ==="
    python -c "
import torch
if torch.cuda.is_available():
    print(f'GPU detected: {torch.cuda.get_device_name(0)}')
    print(f'Memory before cleanup: {torch.cuda.memory_allocated()/1024**3:.2f}GB allocated')
    torch.cuda.empty_cache()
    torch.cuda.synchronize()
    print(f'Memory after cleanup: {torch.cuda.memory_allocated()/1024**3:.2f}GB allocated')
    print('CUDA cache cleared successfully')
else:
    print('No GPU detected, skipping CUDA cleanup')
" 2>/dev/null || echo "CUDA cleanup skipped (torch not available or no GPU)"
fi

# Environnement des process qui chargent des modèles — défini dans scripts/wama_services.sh,
# partagé avec la surveillance qui relance un worker mort. Posé AVANT les services (2026-11-04) :
# ils chargent eux aussi des modèles (voix, détecteurs de données personnelles), et lancés avant
# lui ils n'avaient pas `USE_TF=0` — TensorFlow est installé (DeepFace), transformers le voyait,
# et c'est le contexte CUDA parallèle du « CUDA error: unknown error » en WSL2.
wama_worker_env

# ------------------------------------------------------
# TTS SERVICE (FastAPI) — précharge Kokoro seul
# ------------------------------------------------------
# TTS_PRELOAD=kokoro-onnx (2026-08-31) : MÊMES poids Kokoro, servis par onnxruntime.
# Il sert le TEMPS RÉEL (vocalisation AI-Assistant, preview Synthesizer) → 1re
# vocalisation chaude. XTTS v2 (plusieurs Go) reste chargé à la 1re demande explicite.
# ⚠ MESURE qui motive la bascule — le démarrage ATTEND ce préchargement (boucle sur
# /health ci-dessous) : le `.pt` a mis **87,9 s** le 2026-08-31 (journal du service :
# 15:39:49,918 → 15:41:17,844), alors que le commentaire d'origine ici et dans
# le service TTS (alors `tts_service.py`) affirmait « quasi instantané, sans allonger le démarrage » — jamais
# mesuré. Chargement ONNX mesuré : **3,3 s** (session + voix, imports compris).
# Revenir au .pt = `export TTS_PRELOAD=kokoro` (et WAMA_ASSISTANT_TTS_ENGINE=kokoro
# pour la vocalisation de l'assistant, cf. common/tts/constants.py).
# Auparavant TTS_SKIP_PRELOAD=1 : le drapeau, documenté « useful in development »,
# faisait un return AVANT tout préchargement → Kokoro n'était JAMAIS chaud en prod,
# et le warm écrit dans le service TTS était du code mort.
#
# Boucle locale SEULE (127.0.0.1, 2026-11-06, audit de sécurité) : comme ses jumeaux vecteurs et
# confidentialité, le service n'a pas d'authentification — il écoutait sur toutes les interfaces,
# joignable de l'hôte Windows (`/end-of-turn?model_path=`, `/load-model`). Ses clients visent
# `localhost:8001` (`TTS_SERVICE_URL`, source `tts_service`).
# ⚠ --workers 1 est STRUCTURANT, pas un réglage de performance (raisons re-vérifiées
# le 2026-09-14, cf. wama/common/tts/service.py, bloc « Préchargement SÉLECTIF ») : le « moteur
# courant » et sa bascule n'existent qu'à l'intérieur d'UN process — N workers
# pourraient tenir N moteurs lourds sur la même carte ; Kokoro serait préchargé N fois ;
# et les verrous de bascule/génération ne sérialisent rien entre process. La cause
# autrefois citée ici (mutation concurrente de HF_HUB_CACHE) n'existe plus.
#
# --fast = redémarrage de développement : on ne veut RIEN charger sur le GPU.
# ATTENTION : --fast ne rendait le TTS que « fire & forget » (il sautait l'ATTENTE
# de disponibilité, pas le chargement). C'est ce que TTS_SKIP_PRELOAD=1 compensait
# en désactivant le préchargement pour tout le monde, prod comprise.
# Exportés HORS du `if` : la surveillance, lancée plus bas, en hérite pour relancer le service.
if [ $FAST -eq 1 ]; then
    export TTS_PRELOAD=none
else
    export TTS_PRELOAD=kokoro-onnx
fi
export HIGGS_DISABLE_CUDA_GRAPHS=1
if ! wama_service_at_start tts_service; then
    echo "TTS Service : à la demande (hors de WAMA_SERVICES_AT_START)"
elif ! wama_service_alive tts_service; then
    echo "=== Starting TTS Service (port 8001) ==="
    [ $FAST -eq 1 ] && echo "  (--fast : aucun préchargement TTS, les modèles se chargeront à la demande)"
    start_wama_service tts_service
    if [ $FAST -eq 1 ]; then
        echo "TTS Service started — fire & forget (--fast)"
    else
        echo "TTS Service started, waiting for service to be ready..."
        TTS_READY=0
        # Wait up to 10 minutes (300 × 2s). First pass: wait for uvicorn to respond at all,
        # then wait for status=="ok" (background model loading complete).
        for i in $(seq 1 300); do
            STATUS=$(curl -s http://localhost:8001/health 2>/dev/null \
                | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))" 2>/dev/null) || true
            if [ "$STATUS" = "ok" ]; then
                echo -e "\rTTS Service ready! ($((i*2))s)                    "
                TTS_READY=1
                break
            elif [ "$STATUS" = "loading" ]; then
                printf "\rTTS Service loading... (%ds)   " $((i*2))
            else
                printf "\rTTS Service starting... (%ds)  " $((i*2))
            fi
            sleep 2
        done
        if [ $TTS_READY -eq 0 ]; then
            echo "WARNING: TTS Service did not become ready after 600s - check $LOG_DIR/tts-service.log"
        fi
    fi
else
    echo "TTS Service is already running."
fi

# ------------------------------------------------------
# LES AUTRES SERVICES DE LA LISTE (FastAPI, boucle locale seule)
# ------------------------------------------------------
# Vectorisation (WAMA_MEMORY.md §7sexies) : rien à précharger, les modèles vivent dans Ollama.
# Confidentialité (ROADMAP §16.4bis) : le premier appel paie le chargement des détecteurs.
# TensorFlow (WAMA_MANIFEST_SPEC §7.1) : hors de la liste depuis le 2026-11-10, à la demande.
# Éteints, rien ne casse : le client exécute le même moteur dans son propre processus.
for s in $WAMA_SERVICES_AT_START; do
    [ "$s" = tts_service ] && continue       # plus haut : il a son attente de préchargement
    if ! wama_service_alive "$s"; then
        echo "=== Starting $s ==="
        start_wama_service "$s"
    else
        echo "$s is already running."
    fi
done

# ------------------------------------------------------
# REMONTAGE DES PARTAGES CIFS WAMA (partages réseau invités uniquement)
# ------------------------------------------------------
echo "=== Remounting WAMA CIFS shares (guest) ==="
# Par une COMMANDE (2026-11-06) : le `curl` sans session qui était ici recevait 403 de la garde
# du gestionnaire de fichiers depuis le 2026-10-12, et la route croyait l'adresse 127.0.0.1.
python manage.py remount_shares --settings=$DJANGO_SETTINGS_MODULE 2>/dev/null \
    || echo "Remount skipped (no share to remount, or the command failed — see the log)"

# ------------------------------------------------------
# CELERY WORKERS (gpu + default with autoscale)
# ------------------------------------------------------
# File descriptor limit — large ML models (20B+) open many shards/mmaps simultaneously.
# Write a persistent limits.d config (takes effect on next login; sudo required once).
LIMITS_FILE=/etc/security/limits.d/wama.conf
if [ ! -f "$LIMITS_FILE" ] || ! grep -q "nofile 65536" "$LIMITS_FILE" 2>/dev/null; then
    echo "=== Setting system file descriptor limits (requires sudo) ==="
    printf "* soft nofile 65536\n* hard nofile 65536\n" | sudo -n tee "$LIMITS_FILE" > /dev/null \
        || echo "WARN: sudo indisponible — limits.d non écrit (le prlimit ci-dessous suffit pour cette session)"
fi
# Apply immediately to this shell (and all child processes, including Celery workers).
# prlimit can raise both soft+hard limits as root; fallback to hard limit if sudo fails.
# -n obligatoire : sans lui, le prompt sudo (masqué par 2>/dev/null) a bloqué la séquence
# 8 min en non-interactif le 2026-08-11 — celery n'était jamais lancé.
sudo -n prlimit --nofile=65536:65536 --pid $$ 2>/dev/null \
    || ulimit -Sn "$(ulimit -Hn)" 2>/dev/null \
    || true
echo "File descriptor limit: $(ulimit -n)"

# L'environnement des workers est posé plus haut, avant les services (`wama_worker_env`).
# Workers Celery (gpu, default, studio) et Celery Beat — lancements dans scripts/wama_services.sh
# (commentaires de chaque worker là-bas : pool, files, préchargement).
for w in $WAMA_CELERY_WORKERS; do
    if ! celery_worker_alive "$w"; then
        echo "=== Starting Celery $w ==="
        start_celery_worker "$w"
    else
        echo "Celery $w is already running."
    fi
done

# ------------------------------------------------------
# SURVEILLANCE DES WORKERS (2026-09-24)
# ------------------------------------------------------
# Un worker mort n'était relancé par personne : le 24/09, le worker gpu est tombé à 13:35
# (dump WSL après un OOM vidéo) et toute la file gpu a attendu des heures. La surveillance
# vérifie toutes les 30 s que chaque process vit (`pgrep`, jamais `inspect ping` : le worker
# gpu, en pool solo, ne répond pas pendant une tâche) ; mort → relance par la MÊME fonction
# que ci-dessus, budget de 3 relances en 30 min, puis `manage.py worker_died` (traitements
# interrompus soldés, administrateurs prévenus dans WAMA et par e-mail).
# Pause pour une maintenance : `touch logs/worker_watchdog.pause` (supprimer pour reprendre).
if ! pgrep -f "scripts/[w]orker_watchdog.sh" > /dev/null; then
    echo "=== Starting worker watchdog ==="
    # Le script que la surveillance relance quand un administrateur relance WAMA depuis WAMA.
    export WAMA_START_SCRIPT="$PROJECT_DIR/start_wama_prod.sh"
    nohup bash $PROJECT_DIR/scripts/worker_watchdog.sh >> $LOG_DIR/worker-watchdog.log 2>&1 &
    WATCHDOG_PID=$!
    disown $WATCHDOG_PID
    echo "  Worker watchdog started (PID $WATCHDOG_PID) → $LOG_DIR/worker-watchdog.log"
else
    echo "Worker watchdog is already running."
fi

# ------------------------------------------------------
# PASSERELLE DE CANAUX — bot Discord (ROADMAP §19)
# ------------------------------------------------------
# Un bot est un CLIENT À SOCKET PERSISTANT : ni une requête (gunicorn), ni une tâche qui
# commence et finit (Celery) — l'arbitrage est en tête de
# `wama/gateway/management/commands/run_gateway.py`. Il se supervise donc ICI, avec les
# autres process du démarrage.
#
# POURQUOI CE BLOC EXISTE : jusqu'au 2026-08-22 la passerelle était lancée À LA MAIN. Le
# crash de l'hôte l'a emportée et RIEN ne l'a relancée — or *une passerelle morte ne se
# voit pas* : aucune erreur nulle part, les messages restent simplement sans réponse
# (vécu ce jour-là). L'appariement, lui, survit à tout : il vit en base (`ChannelLink`),
# ce n'est JAMAIS lui qu'il faut refaire — seulement ce process.
#
# `--check` D'ABORD, lancement seulement s'il passe. `run_gateway` refuse de démarrer sans
# jeton, sans la dépendance `discord.py`, ou si WAMA_DISCORD_ALLOWED_CHANNELS porte des
# NOMS de salon au lieu d'identifiants numériques. Sans ce filtre, `nohup` enverrait
# l'échec dans un fichier que personne ne lit et le démarrage annoncerait un bot qui
# n'existe pas — soit exactement la panne muette qu'on ferme ici. Une instance non
# configurée saute donc le bloc EN LE DISANT.
# La commande est celle de `scripts/wama_services.sh` (`start_wama_companion`, 2026-11-12) : la
# surveillance relance le même processus quand un administrateur le demande depuis WAMA.
if ! wama_companion_alive gateway_discord; then
    if start_wama_companion gateway_discord; then
        echo "=== Starting Discord gateway ==="
        echo "  Discord gateway started (PID $!) → $LOG_DIR/gateway-discord.log"
    else
        echo "  Discord gateway NOT started — configuration incomplete."
        echo "  Détail : tail -n 20 $LOG_DIR/gateway-discord.log"
        echo "  (jeton WAMA_DISCORD_TOKEN dans .env ? ids de salon numériques ? discord.py installé ?)"
    fi
else
    # ⚠ NE JAMAIS en lancer un second : deux process connectés au MÊME jeton traitent
    # chaque message DEUX FOIS. Invisible côté serveur, criant côté Discord.
    echo "Discord gateway is already running."
fi

# ------------------------------------------------------
# SERVEUR MCP « wama-dev » — outils de DÉVELOPPEMENT (ROADMAP §8d Phase 3, étapes 3 et 5)
# ------------------------------------------------------
# MÊME NATURE que la passerelle ci-dessus, et MÊME panne muette — c'est pour cela qu'il se
# supervise ici. Lancé à la main le 2026-09-22, il était MORT au 26/09 : et l'assistant,
# lui, répondait normalement. Sans ce serveur il n'ANNONCE tout simplement plus aucun outil
# `dev_*` — `common/services/mcp_client.py` rend une liste vide quand la surface est
# injoignable, DÉLIBÉRÉMENT (un assistant muet parce qu'un service optionnel dort serait le
# pire des deux maux). *Une fonction absente ne se voit pas ; une panne, si.*
#
# ⚠ LA RÈGLE §16 EST TENUE PAR CE BLOC, PAS CONTOURNÉE : « les outils de dev/admin ne sont
# JAMAIS chargés dans le process de PRODUCTION ». C'est précisément un process SÉPARÉ, sur
# son propre port ; gunicorn n'importe toujours pas `dev_tools` (gardé par un test qui le
# vérifie dans un process neuf). La garde d'accès, elle, reste `is_developer`, vérifiée par
# le serveur à CHAQUE appel — la liste d'outils n'est qu'un confort.
#
# Ports DÉCLARÉS par `external_sources['wama_mcp']` / `['wama_mcp_dev']` ; repris ici pour la
# seule sonde de disponibilité, comme le 8001 du service TTS plus haut.
#
# 2026-10-12 : la surface « wama » (8770) n'était lancée par RIEN — la page des sources
# externes la déclarait « injoignable » depuis le 15/09, sans qu'aucune panne ait eu lieu.
# Les deux surfaces passent désormais par la même supervision : deux process, deux ports, la
# règle §16 inchangée (la surface prod n'importe jamais `dev_tools`).

# Sonde SANS jeton : un **401** prouve que le serveur écoute ET authentifie. C'est la seule
# vérification possible sans clé, et elle distingue « démarré » d'un port pris par autre
# chose, qui ne répondrait pas 401 ; `000` = rien n'écoute encore. $1 = port.
mcp_repond() {
    [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 -X POST \
        "http://127.0.0.1:$1/mcp" -H 'Content-Type: application/json' \
        -d '{}' 2>/dev/null)" = "401" ]
}
# $1 = port, $2 = secondes d'attente maximales. ⚠ MESURÉ le 2026-09-26 : **61 s** entre le
# lancement et le premier 401 — le serveur importe Django et torch depuis `/mnt/d` (drvfs,
# lent ; 60 s remesurées le 12/10 pour la surface « wama »). Une première version attendait
# 45 s et aurait donc crié au défaut sur un démarrage SAIN.
mcp_attend() {
    for _ in $(seq 1 $(( $2 / 2 ))); do
        mcp_repond "$1" && return 0
        sleep 2
    done
    return 1
}

# $1 = surface (wama|dev), $2 = port, $3 = journal, $4 = ce qui manque s'il ne répond pas.
supervise_mcp() {
    local surface=$1 port=$2 log=$3 missing=$4 companion=wama_mcp
    [ "$surface" = dev ] && companion=wama_mcp_dev      # la clé de sa source déclarée
    # Motif EXACT de la ligne de commande : `run_mcp_server --surface wama` ne serait pas
    # trouvé par `--surface dev`, et inversement — d'où l'option toujours explicite.
    # (`wama_companion_pattern` le porte ; la commande est celle de `start_wama_companion`.)
    if ! wama_companion_alive "$companion"; then
        echo "=== Starting MCP $surface server (port $port) ==="
        start_wama_companion "$companion"
        local pid=$!
        if [ $FAST -eq 1 ]; then
            echo "  MCP $surface server started (PID $pid) — fire & forget (--fast)"
        elif mcp_attend "$port" 150; then
            echo "  MCP $surface server ready (PID $pid)"
        else
            echo "  WARNING: MCP $surface server n'a pas répondu 401 après 150s — $LOG_DIR/$log"
            echo "  ($missing)"
        fi
    # ⚠⚠ UN PROCESS N'EST PAS UN SERVICE, et c'est tout l'objet de ce bloc : `pgrep` a trouvé
    # un process le 26/09 alors que RIEN n'écoutait — il démarrait encore. Un process PLANTÉ
    # resterait visible de la même façon, et un « already running » nu rendrait muette
    # exactement la panne qu'on ferme ici. On sonde donc AUSSI dans cette branche,
    # brièvement : s'il devait écouter, il écouterait déjà.
    elif mcp_attend "$port" 40; then
        echo "MCP $surface server is already running and answering."
    else
        echo "WARNING: un process MCP $surface existe mais n'écoute pas sur $port."
        echo "  Le relancer : pkill -f 'manage.py run_[m]cp_server --surface $surface' puis ce script."
        echo "  Détail : tail -n 20 $LOG_DIR/$log"
    fi
}

supervise_mcp wama 8770 mcp.log \
    "aucun client MCP externe (Claude Code, IDE) ne joindra les outils tool_api"
supervise_mcp dev 8771 mcp-dev.log \
    "l'assistant répondra normalement, mais SANS outil de développement"

# ------------------------------------------------------
# FIN
# ------------------------------------------------------
echo "=== WAMA production stack started successfully ==="
[ $FAST -eq 1 ] && echo "(fast mode — collectstatic skipped, TTS loading in background)"
echo "Django: http://localhost:$DJANGO_PORT"
echo "Logs: $LOG_DIR"
date
hostname -I
