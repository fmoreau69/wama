"""
L'ÉTAT DES LIEUX DES PROCESS DE WAMA — ce qui tourne, ce qui a échoué et POURQUOI, ce qui sert un
code plus ancien que le dépôt, ce qui attend une décision (`WAMA_APP_GENERATION_ROUTE §10.8`, palier
S1, 2026-12-10).

LE BESOIN (Fabien, 2026-12-09) : *« un système de supervision complet des processus dans wama que
l'assistant peut consulter pour avoir l'état des lieux et pouvoir relever directement les erreurs »* —
et *« il ne faudrait pas construire à côté de ce qui existe déjà »*. Ce module n'a donc AUCUN magasin :
il COMPOSE ce que chaque brique tient déjà.

  • les ÉCHECS récents : les notifications de fin (`notify_job_end` → `job_failed`), que les cards,
    le Studio, les installations, les routes et les tâches de développement écrivent déjà, avec leur
    cause dans le corps et bornées à leur destinataire — le chemin commun de fin (§10.8.4 point 3) ;
    chacun est CLASSÉ (§10.8.5) ;
  • ce qui TOURNE : les familles suivies qui le déclarent (`job_families`, `running`), les process des
    cards, du Studio et du Lab (`ProcessRun`, leur ligne commune, §10.6 point 4), les tâches de
    développement (`dev_tools`) ;
  • le CODE SERVI : chaque processus Django note son démarrage (`note_started`, posé par
    `CommonConfig.ready`) ; un commit de code arrivé depuis signe un processus à relancer ;
  • les DÉCISIONS en attente : le registre de la supervision (`common/supervision.py`).

LES DROITS : un compte voit ses échecs et ses décisions ; ce qui tourne pour tous et les processus,
un administrateur seul (la page Exploitation leur est réservée).
Trois lecteurs : la section « Supervision » d'Exploitation, l'outil `get_supervision_state` de
l'assistant, et toute surface à venir.
"""
from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import time
from pathlib import Path

logger = logging.getLogger(__name__)

#: Les échecs montrés : ceux des dernières heures.
FAILURE_HOURS = 48
FAILURE_LIMIT = 50
#: Ce qu'une ligne d'échec cite de sa cause.
CAUSE_CHARS = 400

# ── Le classement d'un échec (§10.8.5) ─────────────────────────────────────────────────────────

#: Les classes de la table du §10.8.5 qu'un échec ÉCRIT peut signer — le code servi périmé se lit au
#: processus (`served_code`), une décision humaine dans la file des décisions.
TRANSIENT, ROUTE_GAP, UNKNOWN = 'transient', 'route', 'unknown'
#: classe → (libellé, geste proposé).
CLASSES = {
    TRANSIENT: ('passagère', "retenter : la source, le fournisseur ou la place GPU manquait à cet "
                             "instant"),
    ROUTE_GAP: ('défaut de route', "corriger : l'étape a refusé ce que la route lui envoyait — un "
                                   "bogue de la route, à corriger dans la route"),
    UNKNOWN: ('indéterminée', "lire la cause brute ; si elle ne dit rien, ouvrir le journal de la "
                              "tâche"),
}
#: Ce que WAMA écrit déjà quand une étape REFUSE ce que la route lui envoie.
ROUTE_GAP_SIGNATURES = (
    re.compile(r'\[(?!gpu\])[\w-]+\] REFUS\b'),   # un rôle de développement (`[backend] REFUS : …`)
    re.compile(r'non généré \(marche B\)'),       # une pièce que le générateur laisse à la glue (`codegen`)
    re.compile(r'» refusé : '),                   # une étape lancée par la route (`dev_routes._advance`)
)
#: Le refus du gouverneur de VRAM d'un rôle (`role_utils.local_llm_guard`) : la place manquait.
GPU_BUSY = re.compile(r'\[gpu\] REFUS\b')


def failure_class(text: str) -> str:
    """La classe de l'échec que DIT `text` (§10.8.5) : passagère (la règle de `network_retry`, ou la
    place GPU), défaut de route (une étape a écrit son refus), sinon indéterminée."""
    from wama.common.utils.network_retry import transient_text_reason
    text = text or ''
    if transient_text_reason(text) or GPU_BUSY.search(text):
        return TRANSIENT
    if any(signature.search(text) for signature in ROUTE_GAP_SIGNATURES):
        return ROUTE_GAP
    return UNKNOWN


def failure_advice(text: str) -> str:
    """La ligne qu'une fin en échec porte sur toutes les surfaces (`job_follow_ups.notice_text`) :
    sa classe et le geste proposé — proposé, jamais fait à la place de l'utilisateur."""
    label, advice = CLASSES[failure_class(text)]
    return f'→ Échec {label} : {advice}.'


def failures(user, hours: int = FAILURE_HOURS) -> list:
    """Les fins EN ÉCHEC notifiées à `user` ces `hours` dernières heures, classées."""
    from datetime import timedelta

    from django.utils import timezone

    from wama.common.models import Notification
    since = timezone.now() - timedelta(hours=hours)
    rows = []
    for note in (Notification.objects.filter(recipient=user, kind='job_failed', created_at__gte=since)
                 .order_by('-created_at')[:FAILURE_LIMIT]):
        found = failure_class(f'{note.title}\n{note.body}')
        label, advice = CLASSES[found]
        rows.append({'id': note.pk, 'title': note.title, 'cause': (note.body or '')[:CAUSE_CHARS],
                     'url': note.url, 'app': note.app, 'object_type': note.object_type,
                     'object_id': note.object_id, 'at': note.created_at, 'class': found,
                     'class_label': label, 'advice': advice})
    return rows


# ── Ce qui tourne ───────────────────────────────────────────────────────────────────────────────

def running(user) -> list:
    """Ce qui tourne que `user` voit : les familles suivies (`running`), et pour un administrateur les
    process des cards, du Studio et du Lab (`ProcessRun`) et les tâches de développement."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.services import job_families
    rows = []
    for family in job_families.families():
        try:
            rows += family.read_running(user)
        except Exception:  # noqa: BLE001 — une famille illisible n'arrête pas les autres
            logger.warning('[supervision] famille %s illisible', family.key, exc_info=True)
    if is_admin_tier(user):
        rows += _process_runs() + _dev_jobs()
    return rows


def _process_runs() -> list:
    """Les process en cours des cards, du Studio et du Lab — leur ligne commune."""
    from wama.common.models import JOB_AWAITING_RESOURCES, JOB_RUNNING, ProcessRun
    from wama.common.services.job_families import line
    return [line('process', run.pk, label=f'{run.app} · {run.process_key}', status=run.status,
                 progress=None, started_at=run.started_at, app=run.app)
            for run in ProcessRun.objects.filter(status__in=(JOB_RUNNING, JOB_AWAITING_RESOURCES))
            .order_by('-started_at')[:FAILURE_LIMIT]]


def _dev_jobs() -> list:
    """Les tâches de développement en cours (rôles, bac à sable, Claude Code)."""
    from wama.common.models import JOB_RUNNING
    from wama.common.services.dev_tools import DevToolError, job_state, jobs_dir
    from wama.common.services.job_families import line
    rows = []
    for path in jobs_dir().glob('*.json'):
        if path.with_suffix('.rc').exists():
            continue
        try:
            state = job_state(path.stem, with_log=False)
        except (DevToolError, OSError):
            continue
        if state['status'] == 'running':
            rows.append(line('dev', state['id'], label=f"Tâche de développement · {state.get('tool', '')}",
                             status=JOB_RUNNING, progress=None, started_at=state.get('started_at'),
                             by=state.get('user', '')))
    return rows


# ── Le code servi (§10.8.5, « code servi périmé ») ──────────────────────────────────────────────

def _served_dir() -> Path:
    from django.conf import settings
    return Path(settings.BASE_DIR) / 'logs' / 'served_code'


def note_started(argv=None, pid=None) -> None:
    """Note que CE processus a chargé le code du dépôt maintenant — posé par `CommonConfig.ready`,
    donc par tout processus Django ; seul un SERVICE se note (`process_label`)."""
    argv = list(argv if argv is not None else sys.argv)
    if not process_label(argv):
        return
    directory = _served_dir()
    directory.mkdir(parents=True, exist_ok=True)
    pid = pid or os.getpid()
    (directory / f'{pid}.json').write_text(json.dumps(
        {'pid': pid, 'argv': argv, 'started_at': time.time()}), encoding='utf-8')


def _alive(pid: int, argv: list) -> bool:
    """Le processus `pid` vit-il encore, avec la MÊME ligne de commande (un pid se réemploie) ?"""
    try:
        cmdline = Path(f'/proc/{pid}/cmdline').read_bytes().split(b'\0')
    except OSError:
        return False
    return [part.decode('utf-8', 'replace') for part in cmdline if part][-len(argv):] == argv


def process_label(argv: list) -> str:
    """Le nom d'un SERVICE pour un humain — les formes de lancement de `scripts/wama_services.sh` : le
    worker par son nom d'hôte Celery, le planificateur, le serveur web, un serveur MCP par sa
    surface, une passerelle, un service uvicorn par son module et son port. '' pour tout le reste (une
    commande, un shell : elle ne sert rien, elle ne se note pas)."""
    text = ' '.join(argv)
    if found := re.search(r'--hostname=([\w.-]+)@', text):
        return f'Worker {found.group(1)}'
    if 'celery' in text and ' beat' in text:
        return 'Planificateur (beat)'
    if 'gunicorn' in text:
        return 'Serveur web'
    if found := re.search(r'--surface[= ](\w+)', text):
        return f'Serveur MCP ({found.group(1)})'
    if found := re.search(r'run_gateway (\w+)', text):
        return f'Passerelle {found.group(1)}'
    if found := re.search(r'uvicorn ([\w.]+):app\b.*--port (\d+)', text):
        return f"Service {found.group(1).split('.')[-2]} (port {found.group(2)})"
    return ''


def _commits_since(started_at: float) -> list:
    """Les commits de code Python arrivés au dépôt depuis `started_at` — `['<sha> <sujet>']`."""
    from django.conf import settings
    try:
        proc = subprocess.run(['git', 'log', f'--since=@{int(started_at)}', '--format=%h %s', '--',
                               '*.py'], cwd=str(settings.BASE_DIR), capture_output=True, text=True,
                              timeout=20)
    except (OSError, subprocess.SubprocessError):
        return []
    return [line for line in proc.stdout.splitlines() if line.strip()]


def served_code() -> list:
    """Les processus vivants et le code qu'ils servent : `[{label, pid, started_at, commits}]`, le
    plus ancien de chaque nom (le plus en retard). Les fiches des processus morts se retirent."""
    oldest = {}
    for path in _served_dir().glob('*.json') if _served_dir().is_dir() else []:
        try:
            note = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if not _alive(int(note.get('pid') or 0), note.get('argv') or []):
            path.unlink(missing_ok=True)
            continue
        label = process_label(note['argv'])
        if label not in oldest or note['started_at'] < oldest[label]['started_at']:
            oldest[label] = {'label': label, 'pid': note['pid'], 'started_at': note['started_at']}
    from datetime import datetime, timezone as tz
    rows = []
    for row in sorted(oldest.values(), key=lambda r: r['label']):
        commits = _commits_since(row['started_at'])
        rows.append({**row, 'started_at': datetime.fromtimestamp(row['started_at'], tz.utc),
                     'commits': commits, 'stale': bool(commits)})
    return rows


# ── L'état des lieux ────────────────────────────────────────────────────────────────────────────

def overview(user) -> dict:
    """L'état des lieux pour `user` : `{failures, running, served, decisions}` — `running` et `served`
    pour un administrateur seulement (ce qui tourne pour tous, les processus)."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common import supervision
    if not getattr(user, 'is_authenticated', False):
        return {'failures': [], 'running': [], 'served': [], 'decisions': []}
    admin = is_admin_tier(user)
    return {'failures': failures(user), 'running': running(user),
            'served': served_code() if admin else [],
            'decisions': supervision.waiting(user)}
