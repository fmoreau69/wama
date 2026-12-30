"""
L'ÉTAT DES LIEUX DES PROCESS DE WAMA — ce qui tourne, ce qui a échoué et POURQUOI, quel service sert
un code plus ancien que le disque, ce qui attend une décision (`WAMA_APP_GENERATION_ROUTE §10.8`,
palier S1, 2026-12-10).

LE BESOIN (Fabien, 2026-12-09) : *« un système de supervision complet des processus dans wama que
l'assistant peut consulter pour avoir l'état des lieux et pouvoir relever directement les erreurs »* —
et *« il ne faudrait pas construire à côté de ce qui existe déjà »*. Ce module n'a donc AUCUN magasin :
il COMPOSE ce que chaque brique tient déjà.

  • les ÉCHECS récents : les notifications de fin (`notify_job_end` → `job_failed`), que les cards,
    le Studio, les installations, les routes et les tâches de développement écrivent déjà, avec leur
    cause dans le corps et bornées à leur destinataire — le chemin commun de fin (§10.8.4 point 3) ;
    chacun est CLASSÉ (§10.8.5) ;
  • ce qui TOURNE : les familles suivies qui le déclarent (`job_families`, `running`), les lignes
    ouvertes des process des cards, du Studio et du Lab (`ProcessRun`, §10.6 point 4) que le compte
    a le droit de voir (`global_queue.visible_items`, la lecture de la file et du calendrier), les
    tâches de développement (`dev_tools.running_jobs`, administrateurs) ;
  • le CODE SERVI : chaque SERVICE déclaré par `scripts/wama_services.sh` — un worker, la passerelle,
    un serveur MCP, le serveur web, le service d'un environnement — note son démarrage sous la clé
    que `control_service` relance (`note_started`, posé par `CommonConfig.ready`) ; un fichier de
    code modifié sur le disque depuis le désigne à relancer ;
  • les DÉCISIONS en attente : le registre de la supervision (`common/supervision.py`).

LES DROITS : « chacun n'y voit que ce que ses droits lui ouvrent » (§10.8.4 point 4) — ses échecs,
ses décisions, ce qui tourne sur ce qu'il voit ; les processus et les tâches de développement, un
administrateur. Lecteurs : la section « Supervision » d'Exploitation, l'outil `get_supervision_state`
de l'assistant, le skill `/supervision`.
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

from wama.common.utils.process_control import start_ticks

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
#: Ce que WAMA écrit déjà quand une ÉTAPE d'une route refuse ce que la route lui envoie : le refus
#: d'un rôle de la chaîne (`[backend] REFUS : …`, `wama-dev-ai/run_*.py`) — sauf `task`, qui refuse
#: une DEMANDE en clair (chemin hors du dépôt, trop de fichiers : `run_task.py`), et `gpu`, le
#: gouverneur de VRAM (ci-dessous) ; et la pièce que le générateur laisse à la glue d'une app née
#: d'un manifeste (`codegen/tasks_gen.py`, « non généré (marche B) »).
ROUTE_GAP_SIGNATURES = (
    re.compile(r'\[(?!gpu\]|task\])[\w-]+\] REFUS\b'),
    re.compile(r'non généré \(marche B\)'),
)
#: Ce que WAMA écrit d'une card que la CARTE a empêchée, pas son modèle (2026-12-28) : la place tenue par
#: autre chose que des modèles (`task_skeleton._never_fits_message`), une attente qui ne se re-livre plus.
CARD_HELD_TEXT = "ce qu'une libération ne rend pas"
WAIT_CUT_TEXT = 'Attente de ressources interrompue'
#: La place manquait : le refus du gouverneur de VRAM d'un rôle (`role_utils.local_llm_guard`), et ces deux textes.
GPU_BUSY = re.compile(rf'\[gpu\] REFUS\b|{re.escape(CARD_HELD_TEXT)}|{re.escape(WAIT_CUT_TEXT)}')

#: Trois échecs dont l'écrit ne dit pas s'ils viennent du travail ou de la machine : coupé avec son worker
#: (`process_control` : WAMA relancé, ou un worker que ce travail a fait tomber) ; mémoire de la carte
#: épuisée (trop gros, ou un autre process venait de charger) ; « aucun backend… » sous toutes ses formes (il vient
#: d'être validé et le worker n'est pas relancé, ou il manque vraiment — 2026-12-30, seize mesures de Cohere
#: attendaient sept jours un moteur servi une heure après).
UNSETTLED = re.compile(r'Traitement interrompu\b|out of memory|\baucun (?:backend|moteur)\b', re.I)


def failure_class(text: str) -> str:
    """La classe de l'échec que DIT `text` (§10.8.5) : passagère (la règle de `network_retry`, ou la
    place GPU), défaut de route (une étape de la route a écrit son refus), sinon indéterminée."""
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


#: Un fichier du dépôt cité par une cause (une trace le donne en chemin absolu).
_CITED_FILE = re.compile(r'(?<![\w.-])((?:wama|wama_lab|wama_data|wama-dev-ai)/[\w/.-]+\.(?:py|js|html|css|md))\b')


def _changed_since(text: str, moment) -> list:
    """Les fichiers du dépôt que `text` cite et que le disque a vus changer depuis `moment`. Un échec est
    DATÉ, le code avance : 2026-12-26, l'assistant a présenté comme ouvert un défaut corrigé depuis cinq
    heures — rien, dans ce qu'il lisait, ne le disait. Une information, pas un verdict : le fichier a pu
    changer ailleurs."""
    from django.conf import settings
    changed = []
    for name in dict.fromkeys(_CITED_FILE.findall(text or '')):
        try:
            if '..' not in name and (Path(settings.BASE_DIR) / name).stat().st_mtime > moment.timestamp():
                changed.append(name)
        except OSError:
            continue
    return changed


#: Une étape de trace Python : le fichier du dépôt, puis la ligne de code qu'elle cite.
_TRACE_STEP = re.compile(r'File "(?:[^"\n]*/)?((?:wama|wama_lab|wama_data|wama-dev-ai)/[^"\n]+\.py)", line \d+[^\n]*\n'
                         r'[ \t]*([^\n]+)')
#: Les lignes montrées avant celle de l'erreur, et après.
CODE_BEFORE, CODE_AFTER = 8, 3


def _code_now(text: str) -> str:
    """La ligne de code où la trace de `text` s'arrête, telle que le dépôt la porte MAINTENANT, avec ce
    qui la précède — '' sans trace lisible. Dire « ce fichier a changé » n'a pas suffi (rejeu du
    2026-12-26 : deux modèles l'ont redit, l'un en proposant de corriger ce qui l'était déjà) ; montrer
    le code du moment, si."""
    from django.conf import settings
    steps = _TRACE_STEP.findall(text or '')
    if not steps or '..' in steps[-1][0]:
        return ''
    name, cited = steps[-1]
    try:
        lines = (Path(settings.BASE_DIR) / name).read_text(encoding='utf-8', errors='replace').splitlines()
    except OSError:
        return f"{name} n'existe plus."
    at = next((i for i, line in enumerate(lines) if line.strip() == cited.strip()), None)
    if at is None:
        return f"La ligne en cause n'est plus dans {name} : « {cited.strip()[:200]} »."
    return '\n'.join([f'{name}, tel qu\'il est maintenant :'] + [
        f"{'→' if i == at else ' '} {i + 1}| {lines[i][:200]}"
        for i in range(max(0, at - CODE_BEFORE), min(len(lines), at + CODE_AFTER + 1))])


def _asked_tests(job_id: str) -> list:
    """Les tests qu'une tâche de développement a lancés, lus de sa fiche ; [] pour toute autre."""
    from wama.common.services.dev_tools import jobs_dir
    from wama.common.services.dev_write_rules import TEST_LABEL
    try:
        state = json.loads((jobs_dir() / f'{Path(job_id).name}.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [str(word) for word in state.get('command') or []
            if state.get('tool') == 'operation:tests' and re.match(TEST_LABEL, str(word))]


def _overtaken(note, later: list, changed: list) -> str:
    """Pourquoi l'échec `note` n'est plus à traiter, '' s'il l'est encore. `later` : les fins RÉUSSIES
    d'après lui. Le même élément a réussi ; les mêmes tests sont repassés au vert ; ou, pour une autre
    tâche de développement tombée dans le code de WAMA, ce code a changé ET la même tâche a abouti."""
    from wama.common.services.dev_write_rules import _covers
    from wama.common.utils.notifications import DEV_JOB_TYPE
    if note.object_type != DEV_JOB_TYPE:
        done = next((d for d in later if note.object_id and (d.app, d.object_type, d.object_id)
                     == (note.app, note.object_type, note.object_id)), None)
        return 'le même élément a réussi depuis' if done else ''
    same = [d for d in later if d.object_type == DEV_JOB_TYPE and d.title.split('»')[0] == note.title.split('»')[0]]
    if not same:
        return ''
    if asked := _asked_tests(note.object_id):
        green = [label for d in same for label in _asked_tests(d.object_id)]
        return ('les mêmes tests sont repassés au vert depuis'
                if all(any(_covers(label, test) for label in green) for test in asked) else '')
    steps = _TRACE_STEP.findall(note.body or '')
    return ('le code en cause a changé et la même tâche a abouti depuis'
            if steps and steps[-1][0] in changed else '')


def failures(user, hours: int = FAILURE_HOURS) -> list:
    """Les fins EN ÉCHEC notifiées à `user` ces `hours` dernières heures, classées, chacune avec les
    fichiers qu'elle cite et qui ont changé depuis (`changed_since`) et, pour qui lit le code (un
    administrateur, comme `dev_read_code`), ce qu'est devenue la ligne en cause (`code_now`).
    `overtaken` dit pourquoi un échec n'est plus à traiter."""
    from datetime import timedelta

    from django.utils import timezone

    from wama.accounts.permissions import is_admin_tier
    from wama.common.models import Notification
    from wama.common.services.dev_tools import SUMMARY_CHARS
    from wama.common.utils.notifications import DEV_JOB_TYPE
    since = timezone.now() - timedelta(hours=hours)
    rows, reads_code = [], is_admin_tier(user)
    done = list(Notification.objects.filter(recipient=user, kind='job_done', created_at__gte=since)
                .only('app', 'object_type', 'object_id', 'title', 'created_at'))
    for note in (Notification.objects.filter(recipient=user, kind='job_failed', created_at__gte=since)
                 .order_by('-created_at')[:FAILURE_LIMIT]):
        # Le RAPPORT d'une tâche de développement est entier depuis le 2026-12-26 : ce dont il parle
        # plus loin (un « 429 », un refus) n'est pas ce qui l'a fait échouer. Même borne qu'avant.
        reason = (note.body or '')[:SUMMARY_CHARS] if note.object_type == DEV_JOB_TYPE else note.body
        found = failure_class(f'{note.title}\n{reason}')
        label, advice = CLASSES[found]
        changed = _changed_since(note.body, note.created_at)
        over = _overtaken(note, [d for d in done if d.created_at > note.created_at], changed)
        if over:
            advice = f'rien à faire : {over}'
        elif changed:
            advice = (f"vérifier d'abord que le défaut existe encore ({', '.join(changed)} a changé depuis "
                      f"cet échec) ; ensuite, {advice}")
        rows.append({'id': note.pk, 'title': note.title, 'cause': (note.body or '')[:CAUSE_CHARS],
                     'url': note.url, 'app': note.app, 'object_type': note.object_type,
                     'object_id': note.object_id, 'at': note.created_at, 'class': found,
                     'class_label': label, 'advice': advice, 'changed_since': changed, 'overtaken': over,
                     'code_now': _code_now(note.body) if changed and reads_code else ''})
    return rows


# ── Ce qui tourne ───────────────────────────────────────────────────────────────────────────────

def running(user) -> list:
    """Ce qui tourne que `user` voit : les familles suivies (`running`, chacune sous sa garde), les
    process ouverts des éléments qu'il voit, et pour un administrateur les tâches de développement."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common.services import job_families
    rows = []
    for family in job_families.families():
        try:
            rows += family.read_running(user)
        except Exception:  # noqa: BLE001 — une famille illisible n'arrête pas les autres
            logger.warning('[supervision] famille %s illisible', family.key, exc_info=True)
    admin = is_admin_tier(user)
    rows += _process_runs(user, admin)
    if admin:
        rows += _dev_jobs()
    return rows


def _process_runs(user, admin: bool) -> list:
    """Les process OUVERTS (`process_runs.OPEN_STATES`) des cards, du Studio et du Lab — tous pour un
    administrateur, sinon ceux des éléments que `user` voit (les siens et ceux qu'on lui partage)."""
    from wama.common.models import ProcessRun
    from wama.common.services.global_queue import visible_items
    from wama.common.services.job_families import line
    from wama.common.services.process_runs import OPEN_STATES
    runs = list(ProcessRun.objects.filter(status__in=OPEN_STATES).order_by('-started_at')[:FAILURE_LIMIT])
    if not admin:
        seen = visible_items(user, {(f'{run.app}.{run.object_type}', run.object_id) for run in runs})
        runs = [run for run in runs if (f'{run.app}.{run.object_type}', run.object_id) in seen]
    return [line('process', run.pk, label=f'{run.app} · {run.process_key}', status=run.status,
                 progress=None, started_at=run.started_at, app=run.app,
                 object_type=run.object_type, object_id=run.object_id) for run in runs]


def _dev_jobs() -> list:
    """Les tâches de développement en cours (rôles, bac à sable, Claude Code) — `running_jobs`."""
    from wama.common.models import JOB_RUNNING
    from wama.common.services.dev_tools import running_jobs
    from wama.common.services.job_families import line
    return [line('dev', state['id'], label=f"Tâche de développement · {state.get('tool', '')}",
                 status=JOB_RUNNING, progress=None, started_at=state.get('started_at'),
                 by=state.get('user', '')) for state in running_jobs()]


# ── Le code servi (§10.8.5, « code servi périmé ») ──────────────────────────────────────────────

#: Le relevé du code servi est relu au plus toutes ces secondes (un `git` sur `/mnt/d` par lecture).
SERVED_CACHE_S = 60
_SERVED_CACHE_KEY = 'process_supervision.served'
#: Ce qu'un service ne charge pas : les tests, les migrations (jouées une fois), l'agent de
#: développement (lancé à chaque tâche, `wama-dev-ai`).
_NOT_SERVED = re.compile(r'(^|/)(tests?(_[^/]*)?\.py|tests/|migrations/)|^wama-dev-ai/')


def _served_dir() -> Path:
    from django.conf import settings
    return Path(settings.BASE_DIR) / 'logs' / 'served_code'


def _companion_commands() -> dict:
    """`{compagnon: sa commande}` — la table de lancement du script (`wama_companion_command`), sa
    seule déclaration (« run_mcp_server --surface dev »…)."""
    from wama.common.utils.service_supervision import _services_script, declared_companions
    text = _services_script().read_text(encoding='utf-8')
    found = dict(re.findall(r'^\s+(\w+)\)\s+echo "\S+ ([^"]+)" ;;', text, re.M))
    return {key: command for key, command in found.items() if key in declared_companions()}


def service_key(argv) -> str:
    """La clé du SERVICE que ce processus est — celle que `control_service` relance et que
    `processes_overview` décrit —, '' pour tout le reste (une commande, un shell : il ne sert rien).
    Lue dans sa ligne de commande et confrontée aux listes du script : un worker par son nom d'hôte
    Celery, le planificateur, un compagnon par sa commande déclarée, le serveur web, le service de
    l'environnement où tourne ce processus."""
    from wama.common.utils import service_supervision as ss
    text = ' '.join(str(part) for part in argv)
    workers = ss.declared_workers()
    if 'celery' in text:
        found = re.search(r'--hostname=([\w.-]+)@', text)
        if found and found.group(1) in workers:
            return found.group(1)
        return 'beat' if re.search(r'\bbeat\b', text) and 'beat' in workers else ''
    for key, command in _companion_commands().items():
        if re.search(rf'{re.escape(command)}(\s|$)', text):
            return key
    if 'gunicorn' in text:
        return ss.WEB
    if 'uvicorn' in text:
        return ss.environment_service(ss.process_environment())
    return ''


def note_started(argv=None, pid=None) -> None:
    """Note que CE processus a chargé le code du disque maintenant — posé par `CommonConfig.ready`,
    donc par tout processus Django ; seul un SERVICE se note (`service_key`), et la note d'un service
    mort se retire à cette occasion (la lecture, elle, n'efface rien)."""
    argv = list(argv if argv is not None else sys.argv)
    key = service_key(argv)
    pid = pid or os.getpid()
    ticks = start_ticks(pid)
    if not key or ticks is None:
        return
    directory = _served_dir()
    directory.mkdir(parents=True, exist_ok=True)
    for old in directory.glob('*.json'):
        try:
            note = json.loads(old.read_text(encoding='utf-8'))
            if start_ticks(note['pid']) != note['ticks']:
                old.unlink(missing_ok=True)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    (directory / f'{key}.{pid}.json').write_text(json.dumps(
        {'key': key, 'pid': pid, 'ticks': ticks, 'started_at': time.time()}), encoding='utf-8')


def _changed_code(since: float) -> dict:
    """`{fichier: mtime}` du code qu'un service charge, modifié sur le disque depuis `since` : les
    fichiers des commits arrivés depuis ET ceux que l'arbre modifie encore — tous des fichiers
    SUIVIS, lus par leur date sur le disque, pas par celle du commit (une autre instance commite ce
    qu'elle a écrit des heures plus tôt, et laisse du travail non commité)."""
    from django.conf import settings
    base = Path(settings.BASE_DIR)
    names = set()
    # L'arbre contre HEAD par `diff-index`, jamais par `git diff` : celui-ci rafraîchit l'index et le
    # RÉÉCRIT sous verrou ; sous WSL, sur un index écrit par git Windows, ce rafraîchissement dépasse
    # le délai (41 s mesurés le 2026-12-13), git est tué et son `index.lock` vide reste — les commits
    # de toutes les instances sont refusés. `diff-index` nomme aussi les fichiers dont seules les
    # métadonnées diffèrent (Windows et WSL ne les lisent pas pareil) : la date lue ci-dessous
    # écarte ceux qui n'ont pas été écrits depuis `since`.
    # 2026-12-14 (Fabien : « la page Exploitation est très longue à charger ») : mesuré sous WSL,
    # `diff-index` nommait les 1 732 fichiers `.py` suivis — les métadonnées d'un index écrit par
    # git Windows ne concordent jamais — en 7,8 s, et le `git log` ne nommait qu'un sous-ensemble
    # des mêmes fichiers suivis. La DATE fait le tri : la liste des fichiers suivis (`ls-files` lit
    # l'index sans rien comparer ni écrire, 0,05 s) rend le même résultat — 81 fichiers sur 81 —
    # en 3 s au lieu de 10.
    try:
        proc = subprocess.run(['git', 'ls-files', '--', '*.py'], cwd=str(base),
                              capture_output=True, text=True, timeout=20)
        names.update(line.strip() for line in proc.stdout.splitlines() if line.strip())
    except (OSError, subprocess.SubprocessError):
        pass
    changed = {}
    for name in names:
        if _NOT_SERVED.search(name):
            continue
        try:
            mtime = (base / name).stat().st_mtime
        except OSError:
            continue
        if mtime > since:
            changed[name] = mtime
    return changed


def _served_rows() -> list:
    """Les services vivants et le code qu'ils servent : `[{key, label, pid, started_at, stale,
    changed}]`, le plus ancien processus de chaque service (le plus en retard). Lecture seule."""
    from datetime import datetime, timezone as tz

    from wama.common.utils.service_supervision import processes_overview
    directory = _served_dir()
    oldest = {}
    for path in directory.glob('*.json') if directory.is_dir() else []:
        try:
            note = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if start_ticks(note.get('pid')) != note.get('ticks'):
            continue                               # mort, ou son numéro porte un autre processus
        key = note.get('key')
        if key not in oldest or note['started_at'] < oldest[key]['started_at']:
            oldest[key] = note
    if not oldest:
        return []
    labels = {row['key']: row['label'] for row in processes_overview()}
    changed = _changed_code(min(note['started_at'] for note in oldest.values()))
    rows = []
    for key, note in sorted(oldest.items()):
        newer = sorted(name for name, mtime in changed.items() if mtime > note['started_at'])
        rows.append({'key': key, 'label': labels.get(key, key), 'pid': note['pid'],
                     'started_at': datetime.fromtimestamp(note['started_at'], tz.utc),
                     'stale': bool(newer), 'changed': newer})
    return rows


def served_code() -> list:
    """`_served_rows`, relu au plus toutes les `SERVED_CACHE_S` secondes."""
    from django.core.cache import cache
    rows = cache.get(_SERVED_CACHE_KEY)
    if rows is None:
        rows = _served_rows()
        cache.set(_SERVED_CACHE_KEY, rows, SERVED_CACHE_S)
    return rows


# ── L'état des lieux ────────────────────────────────────────────────────────────────────────────

def overview(user, *, with_running: bool = True) -> dict:
    """L'état des lieux pour `user` : `{failures, running, served, decisions}` — `served` pour un
    administrateur seulement. `with_running=False` : une surface qui ne montre pas ce qui tourne
    (la page Exploitation, dont le volet suit déjà les processus) ne le lit pas."""
    from wama.accounts.permissions import is_admin_tier
    from wama.common import supervision
    if not getattr(user, 'is_authenticated', False):
        return {'failures': [], 'running': [], 'served': [], 'decisions': []}
    admin = is_admin_tier(user)
    return {'failures': failures(user), 'running': running(user) if with_running else [],
            'served': served_code() if admin else [],
            'decisions': supervision.waiting(user)}
