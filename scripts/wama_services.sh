# shellcheck shell=bash
# ------------------------------------------------------------------------------------------
# WAMA — environnement d'exécution et lancement des workers Celery : UNE définition.
#
# Sourcé par `start_wama_prod.sh` (démarrage) et par `scripts/worker_watchdog.sh` (relance d'un
# worker mort). Avant le 2026-09-24, l'environnement vivait en ligne dans le script de
# démarrage : une relance à la main devait le recopier, et la copie du jour en avait oublié
# trois variables (OLLAMA_HOST, TZ, WAMA_MODEL_BACKUP_PATH). Une relance doit reproduire le
# démarrage À L'IDENTIQUE — d'où ce fichier.
#
# Suppose : PROJECT_DIR et LOG_DIR posés, répertoire courant = PROJECT_DIR, venv activé.
# Appelants : `start_wama_prod.sh`, `start_wama_dev.sh` (qui déclare WAMA_DEFAULT_WORKER_POOL=solo)
# et `scripts/worker_watchdog.sh` (qui hérite de cette variable du script qui l'a lancé).
# ------------------------------------------------------------------------------------------

#: Les processus Celery surveillés et relancés, dans l'ordre de lancement.
WAMA_CELERY_WORKERS="gpu default studio nightly beat"

# Configuration commune à tous les process (gunicorn compris).
wama_runtime_env() {
    # Ollama tourne sous Windows — WSL2 ne joint pas 127.0.0.1:11434 directement : on résout
    # l'IP de l'hôte au démarrage (surcharger par OLLAMA_HOST si besoin).
    export OLLAMA_HOST=${OLLAMA_HOST:-http://$(ip route show | awk '/^default/{print $3; exit}'):11434}
    # Fuseau : Paris — aligne les horodatages des journaux Python/Celery sur l'heure locale.
    export TZ=Europe/Paris
    # Sauvegarde distante des modèles (model_manager/remote_backup.py) : point de MONTAGE WSL.
    # Sûr même si non monté : is_available() voit l'absence du dossier et désactive proprement.
    export WAMA_MODEL_BACKUP_PATH=${WAMA_MODEL_BACKUP_PATH:-/mnt/shares/SAVES/DEEP_LEARNING/MODELS}
}

# Environnement des process qui chargent des modèles d'IA : les workers ET les services uvicorn
# (voix, vecteurs, confidentialité), que les scripts de démarrage lancent après lui (2026-11-04).
wama_worker_env() {
    # Limite de descripteurs relevée à la limite dure (le démarrage tente d'abord `prlimit`).
    ulimit -Sn "$(ulimit -Hn)" 2>/dev/null || true
    # `TTS_HOME` / `COQUI_TOS_AGREED` : posés par `settings.py` et l'amorce du service de voix
    # (2026-10-31). L'export qui vivait ici visait `AI-models/synthesizer/tts`, un dossier qui
    # n'existe plus — et, exporté, il aurait primé sur le `setdefault` de `settings.py`.
    export CUDA_LAUNCH_BLOCKING=0
    # WAMA est 100 % PyTorch : on EMPÊCHE transformers d'importer TensorFlow/Flax. TF saisirait
    # un contexte CUDA parallèle → « CUDA error: unknown error » (cudaErrorUnknown) en WSL2.
    export USE_TF=0
    export USE_FLAX=0
    # expandable_segments : mémoire virtuelle CUDA (cuMemMap), instable sous WSL2 → assert
    # « !handles_.at(i) » qui fait planter les grosses générations (VibeVoice ASR).
    # DÉSACTIVÉ en WSL, GARDÉ sur Linux natif (anti-fragmentation des gros modèles).
    if grep -qiE 'microsoft|wsl' /proc/version 2>/dev/null; then
        export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:False
    else
        export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
    fi
    # Higgs Audio (service de voix) : graphes CUDA désactivés (patch 4, `patches/apply_patches.py`).
    # Exporté par le seul `start_wama_prod.sh` jusqu'au 2026-12-19 : le démarrage de développement
    # lançait le service de voix sans lui.
    export HIGGS_DISABLE_CUDA_GRAPHS=1
    # Avertissements de frameworks bruyants mais inoffensifs.
    export TF_CPP_MIN_LOG_LEVEL=2
    export PYTHONWARNINGS="ignore::FutureWarning:keras,ignore::DeprecationWarning:keras"
}

# Motif `pgrep -f` d'un worker — les crochets l'empêchent de se trouver lui-même (un
# `pgrep -f "celery.*gpu@"` lancé par `bash -lc` matchait sa propre ligne : faux « vivant »).
celery_worker_pattern() {
    case "$1" in
        gpu)     echo 'celery.*--hostname=[g]pu@' ;;
        default) echo 'celery.*--hostname=[d]efault@' ;;
        studio)  echo 'celery.*--hostname=[s]tudio@' ;;
        nightly) echo 'celery.*--hostname=[n]ightly@' ;;
        beat)    echo 'celery -A wama [b]eat' ;;
        *)       return 1 ;;
    esac
}

# Nom de nœud Celery (celui qu'écrit le méta `STARTED` d'une tâche) ; beat n'en a pas.
celery_worker_node() {
    case "$1" in
        gpu|default|studio|nightly) echo "$1@$(hostname)" ;;
        *) echo "$1" ;;
    esac
}

# Le planning n'a rien envoyé depuis 10 min, lui qui envoie chaque minute : son processus vit, il ne
# lance plus rien (2026-12-28). Même délai que `service_supervision.BEAT_SILENCE_S`, compté dès son
# démarrage ; sans signe du tout, on ne conclut rien.
beat_is_silent() {
    [ -n "$(find "$LOG_DIR/beat_sent" -mmin +10 2>/dev/null)" ]
}

celery_worker_alive() {
    local pattern
    pattern=$(celery_worker_pattern "$1") || return 1   # un motif VIDE ferait tout matcher
    pgrep -f "$pattern" > /dev/null || return 1
    if [ "$1" = beat ] && beat_is_silent; then return 1; fi
}

start_celery_worker() {
    case "$1" in
        # GPU : tout ce qui est lourd en IA, UNE tâche à la fois (anonymizer, imager, enhancer,
        # synthesizer, transcriber, describer…). `--prefetch-multiplier=1` : aucun message
        # préchargé AU-DELÀ de celui qui s'exécute (boucle freeze-relance du 26/07). ⚠ Corrigé
        # le 2026-10-13 : « rien à redélivrer après un crash » était faux — en pool solo, le
        # message EN COURS reste non acquitté jusqu'à sa fin (mesuré) ; un crash le laisse dans
        # `unacked`, Redis le rend à l'échéance de visibilité (6 h). Un démarrage note son heure
        # (`global_queue.note_consumer_ready`) : la file globale y reconnaît les orphelins.
        gpu)
            celery -A wama worker --pool=solo --queues=gpu --hostname=gpu@%h \
                --prefetch-multiplier=1 --statedb="$LOG_DIR/celery-gpu.state" \
                --loglevel=INFO --detach --logfile "$LOG_DIR/celery-gpu.log" ;;
        # Default : tâches légères (model_manager, périodiques), élastique 1 → 4 process. Le
        # script de DEV le lance en pool solo (compatibilité WSL) : WAMA_DEFAULT_WORKER_POOL=solo.
        default)
            if [ "${WAMA_DEFAULT_WORKER_POOL:-prefork}" = solo ]; then
                celery -A wama worker --pool=solo --queues=default,celery --hostname=default@%h \
                    --statedb="$LOG_DIR/celery-default.state" \
                    --loglevel=INFO --detach --logfile "$LOG_DIR/celery-default.log"
            else
                celery -A wama worker --pool=prefork --queues=default,celery --hostname=default@%h \
                    --autoscale=4,1 --statedb="$LOG_DIR/celery-default.state" \
                    --loglevel=INFO --detach --logfile "$LOG_DIR/celery-default.log"
            fi ;;
        # Studio : ORCHESTRATEUR de pipelines (`run_pipeline_task` retient le worker pendant
        # tout le run). File DÉDIÉE : sur une file partagée, N runs studio peuvent occuper tous
        # les slots et affamer la tâche d'app qu'ils attendent (deadlock, smoke 03/08).
        studio)
            celery -A wama worker --pool=solo --queues=studio --hostname=studio@%h \
                --statedb="$LOG_DIR/celery-studio.state" \
                --loglevel=INFO --detach --logfile "$LOG_DIR/celery-studio.log" ;;
        # Nightly : ORCHESTRATEUR des tests nocturnes (`common.run_nightly_tests`, plusieurs heures
        # par campagne). File DÉDIÉE pour la même raison que le Studio : sur `gpu` (solo), les
        # traitements que ses gestes lancent n'étaient servis qu'après elle (2026-10-13).
        nightly)
            celery -A wama worker --pool=solo --queues=nightly --hostname=nightly@%h \
                --prefetch-multiplier=1 --statedb="$LOG_DIR/celery-nightly.state" \
                --loglevel=INFO --detach --logfile "$LOG_DIR/celery-nightly.log" ;;
        # Muet, il vit encore : deux plannings lanceraient tout en double. Son délai repart avec lui.
        beat)
            # `|| true` : rien à tuer est le cas NORMAL, et les scripts de démarrage sont en `set -e`.
            if pkill -f "$(celery_worker_pattern beat)" 2>/dev/null; then sleep 2; fi
            pkill -9 -f "$(celery_worker_pattern beat)" 2>/dev/null || true
            touch "$LOG_DIR/beat_sent"
            celery -A wama beat --loglevel=INFO --detach --logfile "$LOG_DIR/celery-beat.log" ;;
        *)
            echo "worker Celery inconnu : $1" >&2
            return 1 ;;
    esac
}

# ------------------------------------------------------------------------------------------
# Les SERVICES uvicorn : mêmes règles que les workers, une définition (2026-11-09, service
# TensorFlow, `WAMA_MANIFEST_SPEC §7.1`). Chacun est aussi une source déclarée, sur le même port
# (`common/external_sources.py`, tenu par `tests_tensorflow_service`).
# ------------------------------------------------------------------------------------------

#: Les services que la surveillance connaît. Ceux qui démarrent avec WAMA : la section
#: `WAMA_SERVICES_AT_START` de `start_wama_prod.sh` et de `start_wama_dev.sh`.
WAMA_SERVICES="tts_service vector_service privacy_service tensorflow_service translation_service"

# Les ENVIRONNEMENTS d'exécution (multi-venv, 2026-11-11 — plan validé par Fabien : un service par
# environnement, un venv complet par environnement). `<nom>:<dossier du venv>`, relatif au dépôt ;
# le PREMIER est l'environnement de référence, celui des workers, du serveur web et de tout service
# qui n'en déclare pas d'autre. Un environnement de plus n'ajoute aucun chemin à part : ses services
# sont lancés, surveillés, arrêtés et relancés par les fonctions ci-dessous, et partagent la base,
# Redis et le gouverneur avec tout WAMA (ils font `django.setup()` sur les mêmes réglages).
# Lues aussi par le Python (`service_supervision.declared_environments`) : cette déclaration seule.
# La route des librairies y AJOUTE un environnement quand un administrateur valide une librairie qui
# ne peut pas vivre dans celui de référence (`service_supervision.add_environment`, venv rangé
# sous `venvs/<nom>`). `win:venv_win` (2026-12-06) : le venv Windows, que WAMA LIT (ses versions,
# ses écarts) et n'écrit jamais — sa gestion reste à décider (plugins, Unreal) ; aucun service n'y
# tourne.
WAMA_ENVIRONMENTS="main:venv_linux win:venv_win transformers:venvs/transformers"
#: `<service>:<environnement>` d'un service qui ne tourne pas dans l'environnement de référence.
WAMA_SERVICE_ENVIRONMENTS=""

# Le SERVICE d'un environnement secondaire (multi-venv, marche 7 — décision A de Fabien : un service
# par environnement, le worker `gpu` reste le seul ordonnanceur). Il exécute la glu d'un process dont
# le modèle s'exécute dans cet environnement (dérivé de ce qu'il exige, `environment_runner`). Rien ne
# le déclare à la main :
# clé `environment_<nom>`, port 8010 + rang de l'environnement dans WAMA_ENVIRONMENTS (la route n'y
# fait qu'ajouter), un module pour tous. La même règle côté Python :
# `service_supervision.environment_services`. Ni la référence (les workers y tournent), ni un venv à
# la disposition Windows (lu seulement) n'en ont. Le port de base est lu ICI par le Python
# (`service_supervision.environment_service_port`), seule déclaration ; le module ne sert qu'au
# lancement.
WAMA_ENVIRONMENT_SERVICE_BASE_PORT="8010"
WAMA_ENVIRONMENT_SERVICE_MODULE="wama.common.environment_service.service"

wama_environment_services() {
    local pair venv rank=0 found=""
    for pair in $WAMA_ENVIRONMENTS; do
        venv="$PROJECT_DIR/${pair#*:}"
        if [ "$rank" -gt 0 ] && ! { [ -e "$venv/Scripts/python.exe" ] && [ ! -e "$venv/bin" ]; }; then
            found="$found environment_${pair%%:*}"
        fi
        rank=$((rank + 1))
    done
    echo "${found# }"
}

# Le port du service de l'environnement $1 (son rang déclaré).
wama_environment_service_port() {
    local pair rank=0
    for pair in $WAMA_ENVIRONMENTS; do
        [ "${pair%%:*}" = "$1" ] && { echo $((WAMA_ENVIRONMENT_SERVICE_BASE_PORT + rank)); return 0; }
        rank=$((rank + 1))
    done
    return 1
}

# L'environnement dont $1 est le service ('' et échec sinon).
wama_environment_of_service() {
    case " $(wama_environment_services) " in
        *" $1 "*) echo "${1#environment_}" ;;
        *) return 1 ;;
    esac
}

# Les services connus : la liste ci-dessus, puis le service de chaque environnement secondaire.
# (Aucune seconde ligne `WAMA_SERVICES="…"` : le Python lit cette déclaration-là, seule.)
WAMA_DECLARED_SERVICES=$WAMA_SERVICES
_environment_services=$(wama_environment_services)
WAMA_SERVICES+=${_environment_services:+ $_environment_services}

# Relit la ligne WAMA_ENVIRONMENTS du script, dans CE shell : un environnement que la route ajoute
# pendant que WAMA tourne (`add_environment`) a son service dès le passage suivant de la
# surveillance, sans relance — lancé à la demande, quand une tâche l'appelle.
wama_reread_environments() {
    local line derived
    # La PREMIÈRE occurrence, comme le Python (`_script_list`, `add_environment`).
    line=$(sed -n 's/^WAMA_ENVIRONMENTS="\([^"]*\)".*$/\1/p' "$PROJECT_DIR/scripts/wama_services.sh" | head -1)
    [ -n "$line" ] || return 0
    WAMA_ENVIRONMENTS=$line
    derived=$(wama_environment_services)
    WAMA_SERVICES=$WAMA_DECLARED_SERVICES${derived:+ $derived}
}

# L'environnement d'un service : celui dont il est le service, celui qu'il déclare, sinon celui de
# référence.
wama_service_environment() {
    local pair
    wama_environment_of_service "$1" && return 0
    for pair in $WAMA_SERVICE_ENVIRONMENTS; do
        [ "${pair%%:*}" = "$1" ] && { echo "${pair#*:}"; return 0; }
    done
    echo "${WAMA_ENVIRONMENTS%%:*}"
}

# Le dossier du venv d'un environnement (absolu).
wama_environment_venv() {
    local pair
    for pair in $WAMA_ENVIRONMENTS; do
        [ "${pair%%:*}" = "$1" ] && { echo "$PROJECT_DIR/${pair#*:}"; return 0; }
    done
    echo "environnement inconnu : $1" >&2
    return 1
}

# Le venv de l'environnement de RÉFÉRENCE — celui qu'activent les scripts de démarrage et la
# surveillance (ils l'écrivaient chacun en dur avant le 2026-11-11).
wama_reference_venv() {
    wama_environment_venv "${WAMA_ENVIRONMENTS%%:*}"
}

# "<module> <port> <journal>".
wama_service_spec() {
    case "$1" in
        tts_service)        echo "wama.common.tts.service 8001 tts-service.log" ;;
        vector_service)     echo "wama.common.vectors.service 8002 vector-service.log" ;;
        privacy_service)    echo "wama.common.privacy.service 8003 privacy-service.log" ;;
        tensorflow_service) echo "wama.common.tensorflow_service.service 8004 tensorflow-service.log" ;;
        translation_service) echo "wama.common.translation.service 8005 translation-service.log" ;;
        *)
            local environment port
            environment=$(wama_environment_of_service "$1") || return 1
            port=$(wama_environment_service_port "$environment") || return 1
            echo "$WAMA_ENVIRONMENT_SERVICE_MODULE $port environment-$environment-service.log" ;;
    esac
}

wama_service_at_start() {
    case " ${WAMA_SERVICES_AT_START:-} " in *" $1 "*) return 0 ;; *) return 1 ;; esac
}

# Ce que la surveillance fait d'un service éteint. `always` = de la liste de démarrage, relancé dès
# qu'il meurt ; `on_demand` = relancé seulement quand un appelant l'a trouvé éteint (`service_wanted`)
# — un service hors de la liste n'occupe rien tant que personne n'en a besoin, et celui qui s'arrête
# pour rendre la carte ne la reprend pas aussitôt.
wama_service_policy() {
    if wama_service_at_start "$1"; then echo always; else echo on_demand; fi
}

# Motif `pgrep -f` : crochets comme pour les workers. La voix et les vecteurs reconnaissent AUSSI
# leur ancienne ligne de commande (modules de la racine, avant le 2026-10-28) : sans elle, un
# service lancé avant le déplacement survivrait à l'arrêt et garderait son port.
wama_service_pattern() {
    case "$1" in
        tts_service)        echo '[u]vicorn (wama\.common\.tts\.service|tts_service):app' ;;
        vector_service)     echo '[u]vicorn (wama\.common\.vectors\.service|vector_service):app' ;;
        privacy_service)    echo '[u]vicorn wama\.common\.privacy\.service:app' ;;
        tensorflow_service) echo '[u]vicorn wama\.common\.tensorflow_service\.service:app' ;;
        translation_service) echo '[u]vicorn wama\.common\.translation\.service:app' ;;
        *)
            # Un module pour tous les environnements : le PORT distingue leurs processus.
            local environment port
            environment=$(wama_environment_of_service "$1") || return 1
            port=$(wama_environment_service_port "$environment") || return 1
            echo "[u]vicorn ${WAMA_ENVIRONMENT_SERVICE_MODULE//./\\.}:app --host 127\\.0\\.0\\.1 --port $port " ;;
    esac
}

wama_service_alive() {
    local pattern
    pattern=$(wama_service_pattern "$1") || return 1    # un motif VIDE ferait tout matcher
    pgrep -f "$pattern" > /dev/null
}

# Boucle locale SEULE, aucun service n'a d'authentification. `--workers 1` est structurant : N
# processus tiendraient N fois les modèles. `WAMA_SERVICE_ON_TERMINAL` (non exportée, posée par le
# script de développement) laisse la sortie au terminal : la surveillance, elle, écrit au journal.
#
# Le service tourne avec le Python de SON environnement (`wama_service_environment`), son venv en tête
# du PATH et dans VIRTUAL_ENV : un sous-processus qu'il lance (`python`, un outil du venv) reste dans
# cet environnement. Pour l'environnement de référence, c'est le venv déjà activé : rien ne change.
start_wama_service() {
    local spec module port log_file venv
    spec=$(wama_service_spec "$1") || { echo "service inconnu : $1" >&2; return 1; }
    read -r module port log_file <<< "$spec"
    venv=$(wama_environment_venv "$(wama_service_environment "$1")") || return 1
    [ -x "$venv/bin/python" ] || { echo "venv absent pour $1 : $venv" >&2; return 1; }
    if [ -n "${WAMA_SERVICE_ON_TERMINAL:-}" ]; then
        VIRTUAL_ENV="$venv" PATH="$venv/bin:$PATH" "$venv/bin/python" -m uvicorn "$module:app" \
            --host 127.0.0.1 --port "$port" --workers 1 --log-level "${WAMA_SERVICE_LOG_LEVEL:-info}" &
    else
        VIRTUAL_ENV="$venv" PATH="$venv/bin:$PATH" nohup "$venv/bin/python" -m uvicorn "$module:app" \
            --host 127.0.0.1 --port "$port" --workers 1 \
            --log-level "${WAMA_SERVICE_LOG_LEVEL:-warning}" >> "$LOG_DIR/$log_file" 2>&1 &
        disown $!
    fi
}

# Attend que le service $1 se DISE prêt (`/health` → "ok", un préchargement fini), $2 secondes au
# plus (600 par défaut) ; rend 1 sinon. Les deux scripts de démarrage l'appellent : jusqu'au
# 2026-12-19 chacun avait sa boucle, et celle de développement s'arrêtait à la première réponse,
# « loading » compris.
wama_wait_service_ready() {
    local port status waited=0 max=${2:-600}
    port=$(wama_service_spec "$1" | awk '{print $2}')
    [ -n "$port" ] || return 1
    while [ "$waited" -lt "$max" ]; do
        status=$(curl -s --noproxy '*' "http://127.0.0.1:$port/health" 2>/dev/null \
            | python3 -c "import sys,json; print(json.load(sys.stdin).get('status',''))" 2>/dev/null) || true
        case "$status" in
            ok)      printf "\r%s prêt (%ds)                    \n" "$1" "$waited"; return 0 ;;
            loading) printf "\r%s en chargement... (%ds)   " "$1" "$waited" ;;
            *)       printf "\r%s démarre... (%ds)  " "$1" "$waited" ;;
        esac
        sleep 2
        waited=$((waited + 2))
    done
    printf "\nAVERTISSEMENT : %s ne s'est pas dit prêt en %ss — voir son journal dans logs/\n" "$1" "$max"
    return 1
}

# SIGTERM, le temps de finir, puis SIGKILL : un service en plein calcul ne rendrait jamais la main.
# Les deux scripts de démarrage arrêtent TOUS les services par elle (2026-12-19 : la production
# avait sa variante pour la voix, 3 s puis SIGKILL, et un `pkill` sans attente pour les autres ; le
# développement, un `pkill` seul).
stop_wama_service() {
    local pattern waited=0
    pattern=$(wama_service_pattern "$1") || return 1
    pkill -f "$pattern" 2>/dev/null || true
    while [ "$waited" -lt "${WAMA_SERVICE_STOP_WAIT_S:-10}" ] && pgrep -f "$pattern" > /dev/null; do
        sleep 1
        waited=$((waited + 1))
    done
    pkill -9 -f "$pattern" 2>/dev/null || true
}

# Le service $1 est-il sans travail ? Deux lectures de suite de son `/health`, un envoi pouvant croiser la
# première (la règle de `service_supervision.service_at_rest`). Sans réponse franche, il est au travail.
wama_service_idle() {
    local port pass
    port=$(wama_service_spec "$1" | awk '{print $2}')
    [ -n "$port" ] || return 1
    for pass in 1 2; do
        [ "$pass" = 1 ] || sleep 2
        curl -s --max-time 2 --noproxy '*' "http://127.0.0.1:$port/health" 2>/dev/null \
            | python3 -c "import sys,json; d=json.load(sys.stdin); sys.exit(d.get('status') in ('busy', 'loading') or bool(d.get('busy')))" \
            2>/dev/null || return 1
    done
}

# UN passage de la surveillance sur UN processus ($1 = nom, $2 = celery|service). Ici et pas dans
# `worker_watchdog.sh` pour s'exécuter sous test. L'appelant fournit `log`, `report`, `RESTARTS`,
# `GAVE_UP`, `MAX_RESTARTS`, `WINDOW_S` et `READY_WAIT_S`.
# Drapeaux d'un service (`common/utils/service_supervision.py`) : `service_wanted` = un appelant
# l'a trouvé éteint ; `service_stopped` = arrêt VOULU, sa relance est hors budget et sans rapport ;
# `service_held` = arrêté par un administrateur, il le reste ; `service_launch` = un administrateur
# veut le (re)lancer. Ces deux ordres viennent du model manager, qui ne touche à aucun processus.
# `service_renew` (2026-12-29) = le code du jour l'attend : le service d'un environnement exécute la
# glu comme un worker, « Tous les workers » le renouvelle donc aussi — son travail FINI, jamais coupé
# (`service_launch`, lui, coupe). Éteint, il ne sert plus rien d'ancien : la prochaine tâche le démarre.
supervise_one() {
    local w=$1 kind=$2 alive=celery_worker_alive start=start_celery_worker policy=always
    local wanted="$LOG_DIR/service_wanted.$1" stopped="$LOG_DIR/service_stopped.$1"
    local held="$LOG_DIR/service_held.$1" launch="$LOG_DIR/service_launch.$1"
    local renew="$LOG_DIR/service_renew.$1"
    if [ "$kind" = service ]; then
        alive=wama_service_alive
        start=start_wama_service
        policy=$(wama_service_policy "$w")

        if [ -f "$held" ]; then
            if "$alive" "$w"; then
                log "$w : arrêté par un administrateur"
                stop_wama_service "$w"
            fi
            rm -f "$wanted" "$stopped" "$renew"
            return 0
        fi
        if [ -f "$renew" ] && [ ! -f "$launch" ]; then
            if ! "$alive" "$w"; then
                rm -f "$renew"
            elif wama_service_idle "$w"; then
                rm -f "$renew"
                log "$w : au repos, arrêté pour servir le code du jour"
                stop_wama_service "$w"
                touch "$stopped"
            fi
        fi
        if [ -f "$launch" ]; then
            rm -f "$launch" "$renew"
            log "$w : (re)lancé par un administrateur"
            if "$alive" "$w"; then stop_wama_service "$w"; fi
            GAVE_UP[$w]=''
            touch "$wanted" "$stopped"    # la suite le relance : hors budget et sans rapport
        fi
    fi
    # Un WORKER que l'administrateur relance (2026-11-11, `service_supervision.control_process`) :
    # arrêt À CHAUD — TERM au seul processus principal (`pgrep -o`), Celery finit la tâche en cours
    # puis s'arrête. Le passage suivant qui le trouve éteint le relance, hors budget et sans rapport.
    if [ "$kind" = celery ] && [ -f "$launch" ]; then
        rm -f "$launch"
        touch "$stopped"
        GAVE_UP[$w]=''
        if "$alive" "$w"; then
            log "$w : relance demandée par un administrateur — arrêt à chaud (fin de la tâche en cours)"
            kill -TERM "$(pgrep -o -f "$(celery_worker_pattern "$w")")" 2>/dev/null || true
        fi
    fi

    if "$alive" "$w"; then
        GAVE_UP[$w]=''            # relancé à la main après une suspension : on reprend
        [ "$kind" = service ] && rm -f "$wanted" "$stopped"
        # Le signe de vie d'un worker, que lit la page ; en arrêt à chaud, il n'en pose plus.
        [ "$kind" = celery ] && [ ! -f "$stopped" ] && touch "$LOG_DIR/worker_seen.$w"
        return 0
    fi
    # Personne n'en a besoin : un service arrêté pour rendre la carte reste arrêté.
    [ "$policy" = on_demand ] && [ ! -f "$wanted" ] && return 0
    [ -n "${GAVE_UP[$w]}" ] && return 0

    local on_purpose='' expected='' now recent='' n=0 t outcome=restart_failed waited=0
    [ -f "$stopped" ] && on_purpose=1
    # Un service hors de la liste de démarrage qu'un appelant réclame : ce n'est pas une mort, on ne
    # prévient personne. Son démarrage compte au budget : un service qui tombe à chaque appel s'arrêtera.
    [ "$policy" = on_demand ] && expected=1
    now=$(date +%s)
    for t in ${RESTARTS[$w]}; do
        if [ $((now - t)) -lt "$WINDOW_S" ]; then recent="$recent $t"; n=$((n + 1)); fi
    done
    RESTARTS[$w]=$recent

    if [ -z "$on_purpose" ] && [ "$n" -ge "$MAX_RESTARTS" ]; then
        GAVE_UP[$w]=1
        log "$w MORT — $n relances en ${WINDOW_S}s : relances SUSPENDUES"
        report "$w" gave_up "$n" "$kind"
        return 0
    fi

    if [ -n "$on_purpose" ]; then
        log "$w : arrêt voulu, relance à la demande"
    else
        if [ -n "$expected" ]; then
            log "$w : démarrage à la demande ($((n + 1))/$MAX_RESTARTS dans la fenêtre)"
        else
            log "$w MORT — relance ($((n + 1))/$MAX_RESTARTS dans la fenêtre)"
        fi
        RESTARTS[$w]="${RESTARTS[$w]} $now"
    fi
    "$start" "$w"
    while [ "$waited" -lt "$READY_WAIT_S" ]; do
        sleep 2
        waited=$((waited + 2))
        if "$alive" "$w"; then outcome=restarted; break; fi
    done
    log "$w : $outcome"
    rm -f "$stopped"
    # Une relance voulue et réussie n'est pas un incident : on ne prévient personne.
    if { [ -z "$on_purpose" ] && [ -z "$expected" ]; } || [ "$outcome" != restarted ]; then
        report "$w" "$outcome" "$((n + 1))" "$kind"
    fi
}

# ------------------------------------------------------------------------------------------
# Les COMPAGNONS (2026-11-12) : la passerelle Discord et les deux serveurs MCP — des processus de
# longue durée que le script de démarrage de PRODUCTION lance, et qu'aucun geste de WAMA ne savait
# relancer (ils gardent le code de leur démarrage). Déclarés ICI, une fois : le démarrage et la
# surveillance lisent la même commande. Lue aussi par le Python
# (`service_supervision.declared_companions`).
# ------------------------------------------------------------------------------------------
# Un serveur MCP porte la clé de sa SOURCE déclarée (`common/external_sources.py`) : son libellé
# et ce que coupe son arrêt s'y lisent, comme pour un service.
WAMA_COMPANIONS="gateway_discord wama_mcp wama_mcp_dev"

# "<journal> <arguments de manage.py…>".
wama_companion_spec() {
    case "$1" in
        gateway_discord) echo "gateway-discord.log run_gateway discord" ;;
        wama_mcp)        echo "mcp.log run_mcp_server --surface wama" ;;
        wama_mcp_dev)    echo "mcp-dev.log run_mcp_server --surface dev" ;;
        *) return 1 ;;
    esac
}

# Motif EXACT de la ligne de commande, crochets pour que `pgrep -f` ne se trouve pas lui-même :
# `--surface wama` ne doit pas être pris pour `--surface dev`.
wama_companion_pattern() {
    local spec
    spec=$(wama_companion_spec "$1") || return 1
    echo "[m]anage.py ${spec#* }"
}

wama_companion_alive() {
    local pattern
    pattern=$(wama_companion_pattern "$1") || return 1    # un motif VIDE ferait tout matcher
    pgrep -f -- "$pattern" > /dev/null
}

# La passerelle se vérifie AVANT de se lancer (`--check` : jeton, salons, dépendance) — sans quoi
# `nohup` enverrait l'échec dans un journal que personne ne lit. 1 = vérification refusée.
start_wama_companion() {
    local spec log_file settings=${DJANGO_SETTINGS_MODULE:-wama.settings}
    spec=$(wama_companion_spec "$1") || { echo "compagnon inconnu : $1" >&2; return 1; }
    log_file=${spec%% *}
    # shellcheck disable=SC2086 — les arguments sont une liste, découpée exprès.
    set -- "$1" ${spec#* }
    if [ "$1" = gateway_discord ]; then
        python manage.py "${@:2}" --check --settings="$settings" >> "$LOG_DIR/$log_file" 2>&1 || return 1
    fi
    nohup python manage.py "${@:2}" --settings="$settings" >> "$LOG_DIR/$log_file" 2>&1 &
    disown $!
}

stop_wama_companion() {
    local pattern waited=0
    pattern=$(wama_companion_pattern "$1") || return 1
    pkill -f -- "$pattern" 2>/dev/null || true
    while [ "$waited" -lt "${WAMA_SERVICE_STOP_WAIT_S:-10}" ] && pgrep -f -- "$pattern" > /dev/null; do
        sleep 1
        waited=$((waited + 1))
    done
    pkill -9 -f -- "$pattern" 2>/dev/null || true
}

# UN passage de la surveillance sur UN compagnon : son signe de vie, et l'ordre de relance d'un
# administrateur (`service_launch.<nom>`, `service_supervision.control_process`). Un compagnon
# éteint n'est PAS relancé de lui-même : le script de développement ne les lance pas, exprès.
supervise_companion() {
    local c=$1 order="$LOG_DIR/service_launch.$1"
    if [ -f "$order" ]; then
        rm -f "$order"
        log "$c : (re)lancé par un administrateur"
        if wama_companion_alive "$c"; then stop_wama_companion "$c"; fi
        if (cd "$PROJECT_DIR" && start_wama_companion "$c"); then
            log "$c : relancé"
        else
            log "$c : NON relancé — vérification refusée, voir son journal"
        fi
        return 0
    fi
    if wama_companion_alive "$c"; then touch "$LOG_DIR/companion_seen.$c"; fi
}

# Le SERVEUR WEB que l'administrateur recharge (2026-11-11) : `HUP` au maître gunicorn, lu dans son
# fichier de PID (jamais par `pgrep`, cf. le démarrage) — ses workers relisent le code, le port reste
# ouvert. Appelant : la surveillance, à chaque passage.
supervise_web() {
    local order="$LOG_DIR/service_launch.web" pid_file="$LOG_DIR/gunicorn.pid"
    [ -f "$order" ] || return 0
    rm -f "$order"
    if [ -f "$pid_file" ] && kill -HUP "$(cat "$pid_file")" 2>/dev/null; then
        log "serveur web : rechargé à chaud par un administrateur"
    else
        log "serveur web : rechargement impossible (pas de maître gunicorn dans $pid_file)"
    fi
}

# WAMA ENTIER que l'administrateur relance (2026-11-11) : le script de démarrage, DÉTACHÉ (`setsid`) —
# il arrête la surveillance elle-même en route. `WAMA_START_SCRIPT` : posé par le script qui l'a lancée.
supervise_wama_restart() {
    local order="$LOG_DIR/wama_restart"
    [ -f "$order" ] || return 0
    rm -f "$order"
    local script=${WAMA_START_SCRIPT:-$PROJECT_DIR/start_wama_prod.sh}
    log "WAMA : relance complète demandée par un administrateur ($script)"
    setsid nohup bash "$script" >> "$LOG_DIR/wama-restart.log" 2>&1 < /dev/null &
}
