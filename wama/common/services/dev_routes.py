"""Les routes de modèles MENÉES : la ronde qui joue l'étape suivante (2026-12-04).

Dans le serveur de développement, et lui seul : il possède les tâches des rôles (`dev_tools`), que le
processus web ne lance jamais (`ROADMAP §16`). La demande et la décision sont au model manager
(`model_manager/services/route_run.py`) ; ici, on relit le plan, on lance, on note l'issue.

Une étape à la fois, TOUTES routes confondues : un rôle peut tenir la carte graphique.
"""
from __future__ import annotations

import logging
from datetime import timedelta

logger = logging.getLogger(__name__)

#: Une route qui attend un humain se relit à ce rythme (s) ; une étape qui vient de finir, aussitôt.
RECHECK_S = 45
#: La cause d'une étape en échec, telle que la fin de la route la cite (la dernière ligne utile du
#: journal du rôle) — bornée : le reste se lit dans le journal.
CAUSE_CHARS = 300


def advance_model_routes() -> int:
    """Une ronde : rend le nombre d'étapes lancées."""
    from django.utils import timezone

    from wama.model_manager.services import route_run
    runs = route_run.active()
    launched, busy = 0, any([_still_running(run) for run in runs]) or (bool(runs) and _role_running())
    for run in runs:
        recent = run.checked_at and timezone.now() - run.checked_at < timedelta(seconds=RECHECK_S)
        if run.current or (recent and not getattr(run, 'step_ended', False)):
            continue
        try:
            moved = _advance(run, busy)
        except Exception as exc:
            logger.exception('[dev_routes] route de %s en échec', run.model_key)
            _end(run, run.STATUS_STOPPED, f'erreur de WAMA : {type(exc).__name__}: {exc}')
            continue
        launched += moved
        busy = busy or moved
    return launched


def _role_running() -> bool:
    """Un rôle tourne-t-il déjà, lancé par qui que ce soit (l'assistant, un développeur) ?"""
    from wama.common.services.dev_tools import DevToolError, job_state, jobs_dir
    for path in jobs_dir().glob('*.json'):
        if path.with_suffix('.rc').exists():
            continue
        try:
            state = job_state(path.stem, with_log=False)
        except (DevToolError, OSError):
            continue                        # une fiche illisible n'arrête pas les routes
        if state['status'] == 'running' and str(state.get('tool', '')).startswith('role:'):
            return True
    return False


def _still_running(run) -> bool:
    """L'étape en cours de `run` tourne-t-elle encore ? Finie, son issue passe à l'historique."""
    from wama.model_manager.services import route_run as rr
    current = run.current
    if not current:
        return False
    if current.get('job_id'):
        from wama.common.services.dev_tools import DevToolError, job_state
        try:
            status = job_state(current['job_id'], with_log=False)['status']
        except (DevToolError, OSError, ValueError):
            status = 'interrupted'
        if status == 'running':
            return True
        outcome = {'done': 'terminé', 'failed': 'en échec'}.get(status, 'interrompu')
        outcome += f", tâche {current['job_id']}"
        if status != 'done':
            # La CAUSE, dite à la fin de la route (2026-12-09, VibeVoice-ASR-HF) : « en échec » seul
            # envoyait lire le journal du rôle, où elle tenait en une ligne.
            from wama.common.services.dev_tools import log_lines
            try:
                cause = log_lines(job_state(current['job_id']), 1)
            except (DevToolError, OSError, ValueError):
                cause = []
            if cause:
                outcome += f' — {cause[0][:CAUSE_CHARS]}'
    else:
        from wama.model_manager.services.model_installer import library_action_state
        state = library_action_state(current.get('library'))
        if state.get('state') == 'RUNNING':
            return True
        if state.get('action') not in (None, 'install'):
            # La demande a REJOINT un autre geste sur la même librairie (une simulation lancée de la
            # page) : fini, il n'a rien installé. L'étape repart, elle n'est pas « jouée ».
            run.current, run.step_ended = {}, True
            rr.keep(run, current={})
            return False
        outcome = 'terminée' if state.get('state') == 'SUCCESS' else (
            f"en échec : {state.get('error') or 'voir la page des librairies'}")
    run.history = [*run.history, {**current, 'outcome': outcome}]
    run.current, run.step_ended = {}, True
    rr.keep(run, history=run.history, current={})
    return False


def _advance(run, busy: bool) -> int:
    from django.utils import timezone

    from wama.accounts.permissions import is_developer
    from wama.model_manager.services import route_run as rr

    run.checked_at = timezone.now()
    if run.requested_by is None or not is_developer(run.requested_by):
        _end(run, run.STATUS_STOPPED, "le compte qui l'a demandée n'est plus développeur")
        return 0
    move, text = rr.settle_key(run)
    plan = {}
    if not move:
        plan = _read_plan(run)
        move, text = rr.next_move(run, plan)
        if move in (rr.LAUNCH, rr.STOP):
            # Ce processus garde une minute ce qu'il sait des moteurs : un backend validé il y a dix
            # secondes s'y lit encore absent. Lancer un rôle ou s'arrêter se décide sur du NEUF.
            plan = _read_plan(run, fresh=True)
            move, text = rr.next_move(run, plan)
    if move == rr.DONE:
        _end(run, run.STATUS_DONE, text)
        return 0
    if move == rr.STOP:
        _end(run, run.STATUS_STOPPED, text)
        return 0
    if move == rr.LAUNCH and busy:
        move, text = rr.WAIT, f"{text} : attend la fin d'un rôle déjà en cours"
    if move == rr.LAUNCH and not rr.keep(run, checked_at=run.checked_at):
        return 0                    # « Ne plus mener » demandé pendant qu'on lisait le plan
    if move == rr.LAUNCH:
        started = _launch(run, plan['action'])
        if started.get('error'):
            _end(run, run.STATUS_STOPPED, f"{text} refusé : {started.get('detail') or started['error']}")
            return 0
        run.current = {'signature': rr.signature(plan['action']), 'label': text,
                       'at': run.checked_at.isoformat(), **started}
    step = f'{text} en cours' if move == rr.LAUNCH else text
    if move == rr.WAIT and plan.get('action') and step != run.step:
        rr.call_administrators(run, plan['action'], step)
    run.step = step
    rr.keep(run, checked_at=run.checked_at, step=step, current=run.current)
    return int(move == rr.LAUNCH)


def _read_plan(run, fresh: bool = False) -> dict:
    from wama.tool_api import plan_model_integration
    if fresh:
        import importlib

        from wama.common.backends.manager import invalidate_engine_cache
        importlib.invalidate_caches()            # une librairie installée par un autre processus
        invalidate_engine_cache()
    return plan_model_integration(run.requested_by, run.model_key)


def _launch(run, action: dict) -> dict:
    """Lance l'étape machine par la porte de TOUT le monde (`dev_run_role`, `request_library_action`),
    pour le compte qui a demandé la route : son tirage de modèle, ses droits. `{'job_id'}`,
    `{'library'}` ou `{'error'}`."""
    if action['do'] == 'role':
        from wama.common.services.dev_tools import DevToolError, dev_run_role
        try:
            job = dev_run_role(run.requested_by, action['role'], dict(action['args']))
        except DevToolError as exc:
            return {'error': str(exc)}
        return {'job_id': job['job_id']} if job.get('job_id') else {'error': 'rôle non lancé', **job}
    from wama.model_manager.services.model_installer import request_library_action
    res = request_library_action(action['library'], 'install', user=run.requested_by, via='route')
    return {'library': action['library']} if res.get('ok') else {'error': res.get('error') or 'refusé'}


def _end(run, status: str, text: str) -> None:
    """Clôt la route et le DIT à qui l'a demandée, avec ce qui reste à relancer — par LA fin commune
    des traitements (`notify_job_end`), qui désigne l'élément : l'assistant la raconte au fil d'où la
    route a été demandée. Une route que son demandeur vient d'arrêter n'est pas close à sa place."""
    from django.utils import timezone

    from wama.common.utils.notifications import notify_job_end
    from wama.model_manager.services import route_run as rr
    run.step, run.current, run.checked_at = text, {}, timezone.now()
    if not rr.keep(run, status=status, step=text, current={}, checked_at=run.checked_at):
        return
    run.status = status
    done = status == run.STATUS_DONE
    played = [f"{entry.get('label')} : {entry.get('outcome')}" for entry in run.history]
    body = '\n'.join([text, *played, *([rr.RELOAD_NOTE] if done and played else [])])
    notify_job_end(run, rr.FAMILY, rr.FAMILY_LABEL, run.model_key, done, detail=body,
                   user=run.requested_by)
